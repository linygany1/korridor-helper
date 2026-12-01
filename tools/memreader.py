"""Read-only memory reader for KORRIDOR (IL2CPP). Never writes to the game process.

How it finds things (no hardcoded addresses, survives ASLR and restarts):
  1. Offline: every `mov reg, [rip+X]` in game code that points to a global slot (cached in data/klass_slots.json).
  2. Runtime: read those slots; a slot holding an Il2CppClass* whose name (+0x10) is a known class -> klass.
  3. Field offsets come from the live Il2CppClass: fields (+0x80) -> FieldInfo{name, type, parent, offset}.
  4. Static fields: klass->static_fields (+0xb8) + FieldInfo.offset.
"""
import json
import os
import re
import struct
import sys

import ctypes
import ctypes.wintypes as _wt
import threading

import pymem
import pymem.process

_RPM = ctypes.windll.kernel32.ReadProcessMemory
_RPM.argtypes = [_wt.HANDLE, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
_RPM.restype = _wt.BOOL
_TLS = threading.local()   # small reusable read buffers, one set per thread (the secret scan runs in a thread)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import ROOT  # noqa: E402
SLOTS_CACHE = os.path.join(ROOT, 'data', 'klass_slots.json')
KLASS_NAME, KLASS_NS, KLASS_PARENT, KLASS_FIELDS, KLASS_STATICS = 0x10, 0x18, 0x58, 0x80, 0xb8
FI_SIZE = 0x20
TYPE_ATTR_STATIC = 0x10


def build_slot_cache():
    """Offline: collect global slots referenced by code of every Assembly-CSharp method."""
    import il2cpp_code as C
    meta, code, idx = C.build_index(extra=())
    rip = re.compile(r'^r[a-z0-9]+, (?:qword ptr )?\[rip ([+-]) (0x[0-9a-f]+)\]$')
    slots = set()
    for cls, ms in idx.items():
        for n, (va, _) in ms.items():
            for ins in code.disasm(va, 0x600):
                # mov reg, [rip+X]  (class/static slot)  and  lea rcx, [rip+X] before InitializeRuntimeMetadata
                if ins.mnemonic in ('mov', 'lea'):
                    m = rip.match(ins.op_str)
                    if m:
                        slots.add(ins.address + ins.size + int(m.group(2), 16) * (1 if m.group(1) == '+' else -1))
    # field counts per class (own fields only) from metadata dump
    js = json.load(open(os.path.join(ROOT, 'dump', 'types.json'), encoding='utf-8'))
    fields = {t['type']: t['fields'] for t in js if t['image'] == 'Assembly-CSharp.dll'}
    data = dict(dll_size=os.path.getsize(C.DLL), image_base=code.base, slots=sorted(slots), fields=fields)
    json.dump(data, open(SLOTS_CACHE, 'w'))
    return data


class Game:
    def __init__(self, process='KORRIDOR.exe'):
        self.pm = pymem.Pymem(process)
        mod = pymem.process.module_from_name(self.pm.process_handle, 'GameAssembly.dll')
        self.base = mod.lpBaseOfDll
        self.size = mod.SizeOfImage
        if not os.path.exists(SLOTS_CACHE):
            build_slot_cache()
        c = json.load(open(SLOTS_CACHE))
        self.delta = self.base - c['image_base']
        self.slots = [s + self.delta for s in c['slots']]
        self.meta_fields = c['fields']
        self.klasses = {}
        self.field_cache = {}

    # ------------------------------------------------------------ primitives
    def bytes(self, a, n):
        """Direct ReadProcessMemory (pymem's wrapper costs ~3x more per call; a frame does thousands)."""
        if not a:
            return None
        if n > 256:
            buf = ctypes.create_string_buffer(n)
        else:
            bufs = getattr(_TLS, 'bufs', None)
            if bufs is None:
                bufs = _TLS.bufs = {}
            buf = bufs.get(n)
            if buf is None:
                buf = bufs[n] = ctypes.create_string_buffer(n)
        if not _RPM(self.pm.process_handle, ctypes.c_void_p(a), buf, n, None):
            return None
        return buf.raw

    def q(self, a):
        b = self.bytes(a, 8)
        return struct.unpack('<Q', b)[0] if b else 0

    def i32(self, a):
        b = self.bytes(a, 4)
        return struct.unpack('<i', b)[0] if b else 0

    def f32(self, a):
        b = self.bytes(a, 4)
        return struct.unpack('<f', b)[0] if b else 0.0

    def u8(self, a):
        b = self.bytes(a, 1)
        return b[0] if b else 0

    def cstr(self, a, n=96):
        b = self.bytes(a, n) if a else None
        return b.split(b'\0')[0].decode('utf-8', 'replace') if b else None

    def mstr(self, a):
        """System.String: length +0x10, UTF-16 chars +0x14"""
        if not a:
            return None
        n = self.i32(a + 0x10)
        if not 0 <= n < 4096:
            return None
        b = self.bytes(a + 0x14, n * 2)
        return b.decode('utf-16-le', 'replace') if b else None

    def array(self, a):
        """managed array of pointers/ints: length +0x18, data +0x20 -> (data_addr, length)"""
        if not a:
            return 0, 0
        n = self.q(a + 0x18)
        return a + 0x20, (n if n < 1_000_000 else 0)

    def list_ptrs(self, a):
        """List<T> of references: _items +0x10, _size +0x18"""
        if not a:
            return []
        items, n = self.q(a + 0x10), self.i32(a + 0x18)
        data, cap = self.array(items)
        n = max(0, min(n, cap))
        b = self.bytes(data, 8 * n) if n else b''
        return list(struct.unpack('<%dQ' % n, b)) if b else []

    def list_i32(self, a):
        if not a:
            return []
        items, n = self.q(a + 0x10), self.i32(a + 0x18)
        data, cap = self.array(items)
        n = max(0, min(n, cap))
        b = self.bytes(data, 4 * n) if n else b''
        return list(struct.unpack('<%di' % n, b)) if b else []

    def list_str(self, a):
        return [self.mstr(p) for p in self.list_ptrs(a)]

    # ------------------------------------------------------------ classes
    def find_klasses(self):
        """(Re)scan slots for initialised classes. Cheap enough to call every few seconds until all found."""
        lo, hi = self.base, self.base + self.size
        # read slot values in page-sized chunks
        vals = {}
        slots = sorted(self.slots)
        i = 0
        while i < len(slots):
            start = slots[i]
            j = i
            while j + 1 < len(slots) and slots[j + 1] - start < 0x10000:
                j += 1
            blob = self.bytes(start, slots[j] - start + 8)
            if blob:
                for s in slots[i:j + 1]:
                    vals[s] = struct.unpack_from('<Q', blob, s - start)[0]
            i = j + 1
        wanted = set(self.meta_fields)
        for s, k in vals.items():
            if k < 0x10000 or lo <= k < hi or k in self.klasses.values():
                continue
            name = self.cstr(self.q(k + KLASS_NAME), 64)
            if name in wanted and name not in self.klasses:
                ns = self.cstr(self.q(k + KLASS_NS), 64)
                if ns == '':
                    self.klasses[name] = k
        return self.klasses

    def klass(self, name):
        if name not in self.klasses:
            self.find_klasses()
        return self.klasses.get(name)

    def find_klasses_by_name(self, names, full_scan=False, namespaces=None):
        namespaces = namespaces or {}
        """Classes never referenced from code we disassembled: Il2CppClass.name (+0x10) points into the
        global-metadata string table mapped in the process. Find that mapping, compute each name's address,
        then scan private memory for an Il2CppClass whose +0x10 holds it."""
        import heapscan as HS
        import ctypes
        names = [n for n in names if n not in self.klasses]
        if not names:
            return self.klasses
        meta = getattr(self, '_meta_base', None)
        if meta is None:
            k32 = ctypes.windll.kernel32
            mbi = HS.MBI()
            addr = 0x10000
            while addr < 0x7FFFFFFF0000 and meta is None:
                if not k32.VirtualQueryEx(self.pm.process_handle, ctypes.c_void_p(addr), ctypes.byref(mbi),
                                          ctypes.sizeof(mbi)):
                    break
                base, size = mbi.BaseAddress or 0, mbi.RegionSize
                if mbi.State == 0x1000 and mbi.Type in (0x40000, 0x1000000) and \
                        self.bytes(base, 4) == b'\xaf\x1b\xb1\xfa':
                    meta = base
                addr = base + size
            self._meta_base = meta
            if meta:
                h = struct.unpack('<64I', self.bytes(meta, 256))
                self._meta_str = (meta + h[6], h[7])
        if not meta:
            return self.klasses
        s_addr, s_size = self._meta_str
        table = self.bytes(s_addr, s_size) or b''
        want = {}
        for n in names:
            key = b'\0' + n.encode() + b'\0'
            i = table.find(key)
            while i >= 0:                                   # the same string can occur several times
                want[s_addr + i + 1] = n
                i = table.find(key, i + 1)
        pats = {a: struct.pack('<Q', a) for a in want}
        # Il2CppClass structs live in the same arena as classes we already know: scan only those regions first
        known = sorted(self.klasses.values())
        allr = list(HS.regions(self.pm.process_handle))
        arena = [(b, s) for b, s in allr if any(b <= k < b + s for k in known)]
        import time
        chunk = 4 << 20
        for regs in (arena, [r for r in allr if r not in arena] if full_scan else []):
            for base, size in regs:
                off = 0
                while off < size and pats:
                    n = min(size - off, chunk)
                    blob = self.bytes(base + off, n)
                    for i, a in (HS.aligned_hits(blob, want) if blob else ()):
                        if want[a] in self.klasses:
                            continue
                        k = base + off + i - KLASS_NAME
                        ns = self.cstr(self.q(k + KLASS_NS), 64)
                        if ns == namespaces.get(want[a], '') and self.q(k):   # image pointer set
                            self.klasses[want[a]] = k
                    off += n
                    if full_scan:
                        time.sleep(0.002)             # background use: do not starve the overlay thread
                if all(n in self.klasses for n in names):
                    break
            if all(n in self.klasses for n in names):
                break
        return self.klasses

    def learn(self, obj):
        """Register the class of a live object (object header +0 = Il2CppClass*). Returns its name."""
        k = self.q(obj) if obj else 0
        name = self.cstr(self.q(k + KLASS_NAME), 64) if k else None
        if name and name not in self.klasses:
            self.klasses[name] = k
        return name

    def fields(self, name):
        """{field: (offset, is_static)} for class `name` including parents' fields."""
        if name in self.field_cache:
            return self.field_cache[name]
        k = self.klass(name)
        out = {}
        while k:
            kname = self.cstr(self.q(k + KLASS_NAME), 64)
            arr = self.q(k + KLASS_FIELDS)
            n = len(self.meta_fields.get(kname, [])) if kname in self.meta_fields else 64
            for i in range(n):
                fi = arr + i * FI_SIZE
                fname = self.cstr(self.q(fi), 96)
                if not fname:
                    break
                tptr = self.q(fi + 8)
                attrs = struct.unpack('<I', self.bytes(tptr + 8, 4) or b'\0\0\0\0')[0]
                out.setdefault(fname, (self.i32(fi + 0x18), bool(attrs & TYPE_ATTR_STATIC)))
            k = self.q(k + KLASS_PARENT)
            if kname in ('MonoBehaviour', 'ScriptableObject', 'Object') or not kname:
                break
        if out:
            self.field_cache[name] = out
        return out

    def static(self, cls, field):
        k = self.klass(cls)
        if not k:
            return 0
        f = self.fields(cls).get(field)
        if not f:
            return 0
        st = self.q(k + KLASS_STATICS)
        return st + f[0] if st else 0

    def off(self, cls, field):
        f = self.fields(cls).get(field)
        return f[0] if f else None

    def ptr(self, obj, cls, field):
        o = self.off(cls, field)
        return self.q(obj + o) if obj and o is not None else 0

    def num(self, obj, cls, field, kind='i'):
        o = self.off(cls, field)
        if not obj or o is None:
            return None
        return {'i': self.i32, 'f': self.f32, 'b': self.u8}[kind](obj + o)


if __name__ == '__main__':
    if '--rebuild' in sys.argv or '--rebuild-only' in sys.argv or not os.path.exists(SLOTS_CACHE):
        d = build_slot_cache()
        print('slots', len(d['slots']))
        if '--rebuild-only' in sys.argv:
            sys.exit(0)
    g = Game()
    ks = g.find_klasses()
    print('classes found:', len(ks))
    for n in ('Player', 'MainManager', 'LevelManager', 'Data', 'PermanentRuneChoiceManager', 'ItemPool', 'R'):
        print(' ', n, hex(ks[n]) if n in ks else '-')
