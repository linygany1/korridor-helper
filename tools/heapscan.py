"""Find live instances of IL2CPP classes by scanning the game's private RW memory for their class pointer.

Read-only. Every managed object starts with its Il2CppClass*; a hit is accepted only if the object also has a
live native counterpart (UnityEngine.Object.m_CachedPtr at +0x10 != 0) when `unity=True`.
"""
import ctypes
import ctypes.wintypes as wt
import struct

MEM_COMMIT, MEM_PRIVATE, PAGE_READWRITE = 0x1000, 0x20000, 0x04


class MBI(ctypes.Structure):
    _fields_ = [('BaseAddress', ctypes.c_void_p), ('AllocationBase', ctypes.c_void_p),
                ('AllocationProtect', wt.DWORD), ('PartitionId', wt.WORD), ('RegionSize', ctypes.c_size_t),
                ('State', wt.DWORD), ('Protect', wt.DWORD), ('Type', wt.DWORD)]


def regions(handle, max_region=256 << 20):
    k32 = ctypes.windll.kernel32
    k32.VirtualQueryEx.argtypes = [wt.HANDLE, ctypes.c_void_p, ctypes.POINTER(MBI), ctypes.c_size_t]
    addr, mbi = 0x10000, MBI()
    while addr < 0x7FFFFFFF0000:
        if not k32.VirtualQueryEx(handle, ctypes.c_void_p(addr), ctypes.byref(mbi), ctypes.sizeof(mbi)):
            break
        base, size = mbi.BaseAddress or 0, mbi.RegionSize
        if mbi.State == MEM_COMMIT and mbi.Type == MEM_PRIVATE and mbi.Protect == PAGE_READWRITE \
                and size <= max_region:
            yield base, size
        addr = base + size


def aligned_hits(blob, values):
    """Offsets (multiples of 8) in blob where an 8-byte little-endian word equals one of `values`
    -> [(offset, value)]. numpy: vectorized compare of aligned words (fast, releases the GIL in chunks)."""
    import numpy as np
    n = len(blob) // 8
    if not n:
        return []
    arr = np.frombuffer(blob, dtype='<u8', count=n)
    idx = np.nonzero(np.isin(arr, np.array(list(values), dtype=np.uint64)))[0]
    return [(int(i) * 8, int(arr[i])) for i in idx]


def find_instances(game, klass_ptrs, unity=True, limit=2000, chunk=4 << 20, pause=0.002):
    """{klass_ptr: [object addresses]} (object header +0 = klass). Reads in small chunks and sleeps a little
    after each one so a background scan does not starve the overlay thread."""
    import time
    ks = {k for k in klass_ptrs if k}
    out = {k: [] for k in ks}
    if not ks:
        return out
    for base, size in regions(game.pm.process_handle):
        off = 0
        while off < size:
            n = min(size - off, chunk)
            blob = game.bytes(base + off, n)
            if blob:
                for i, k in aligned_hits(blob, ks):
                    if len(out[k]) < limit:
                        obj = base + off + i
                        if not unity or game.q(obj + 0x10):
                            out[k].append(obj)
            off += n
            if pause:
                time.sleep(pause)
    return out


def live_components(game, klass_ptrs, limit=2000):
    """Instances whose native object is really attached to a GameObject (filters stale/false hits).
    Unity 6000.2 layout: native component +0x20 -> GameObject; GameObject +0x20 component list (16-byte
    entries, pointer at +8), +0x30 count."""
    raw = find_instances(game, klass_ptrs, unity=True, limit=limit)
    out = {}
    for k, objs in raw.items():
        good = []
        for o in objs:
            nat = game.q(o + 0x10)
            go = game.q(nat + 0x20) if nat else 0
            arr, cnt = (game.q(go + 0x20), game.i32(go + 0x30)) if go else (0, 0)
            if arr and 0 < cnt < 64:
                b = game.bytes(arr, cnt * 16) or b''
                comps = [struct.unpack_from('<Q', b, i * 16 + 8)[0] for i in range(len(b) // 16)]
                if nat in comps and game.q(nat + 0x18) == o or nat in comps:
                    good.append(o)
        out[k] = good
    return out


def go_name(game, obj):
    nat = game.q(obj + 0x10)
    go = game.q(nat + 0x20) if nat else 0
    return game.cstr(game.q(go + 0x50), 80) if go else None
