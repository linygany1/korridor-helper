"""Map IL2CPP method names -> native code in GameAssembly.dll and disassemble them. Read-only.

Usage: python -I il2cpp_code.py <Class> [Method ...]      e.g.  Player Damage Armor
"""
import os
import struct
import sys

import capstone
import pefile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gamepath  # noqa: E402
GAME = gamepath.find() or ''
META = os.path.join(GAME, r'KORRIDOR_Data\il2cpp_data\Metadata\global-metadata.dat')
DLL = os.path.join(GAME, 'GameAssembly.dll')


class Meta:
    def __init__(self, path=META):
        d = self.d = open(path, 'rb').read()
        h = struct.unpack_from('<64I', d, 0)
        self.str_off = h[6]
        m_off, m_size = h[12], h[13]
        self.methods = [struct.unpack_from('<IiiiiiIHHHH', d, m_off + i * 36) for i in range(m_size // 36)]
        p_off, p_size = h[22], h[23]
        self.params = [struct.unpack_from('<IIi', d, p_off + i * 12) for i in range(p_size // 12)]
        t_off, t_size = h[40], h[41]
        self.types = []
        for i in range(t_size // 88):
            v = struct.unpack_from('<IIiiiiiIiiiiiiii8HII', d, t_off + i * 88)
            self.types.append(dict(name=self.s(v[0]), ns=self.s(v[1]), methodStart=v[9], methodCount=v[16]))
        i_off, i_size = h[42], h[43]
        self.images = {}
        for i in range(i_size // 40):
            nm, _, ts, tc = struct.unpack_from('<IiiI', d, i_off + i * 40)
            self.images[self.s(nm)] = (ts, tc)

    def s(self, idx):
        e = self.d.index(b'\0', self.str_off + idx)
        return self.d[self.str_off + idx:e].decode('utf-8', 'replace')

    def image_methods(self, image):
        """name -> list of (method name, param names, token) for every type in image"""
        ts, tc = self.images[image]
        out = {}
        for t in range(ts, ts + tc):
            ty = self.types[t]
            lst = []
            for mi in range(ty['methodStart'], ty['methodStart'] + ty['methodCount']):
                m = self.methods[mi]
                pn = [self.s(self.params[m[4] + j][0]) for j in range(m[10])]
                lst.append((self.s(m[0]), pn, m[6]))
            out.setdefault(ty['name'], []).extend(lst)
        return out


class Code:
    def __init__(self, path=DLL):
        self.pe = pefile.PE(path, fast_load=True)
        self.base = self.pe.OPTIONAL_HEADER.ImageBase
        self.img = self.pe.get_memory_mapped_image()
        self.cs = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
        self.cs.detail = False

    def q(self, va):
        return struct.unpack_from('<Q', self.img, va - self.base)[0]

    def cstr_va(self, s):
        """VAs where the ASCII string s (null terminated) is stored"""
        out, b, i = [], s.encode() + b'\0', -1
        while True:
            i = self.img.find(b, i + 1)
            if i < 0:
                return out
            out.append(self.base + i)

    def find_module(self, image_name):
        """Il2CppCodeGenModule for image: {moduleName*, methodPointerCount, methodPointers*, ...}"""
        for sva in self.cstr_va(image_name):
            needle = struct.pack('<Q', sva)
            i = -1
            while True:
                i = self.img.find(needle, i + 1)
                if i < 0:
                    break
                if i % 8:
                    continue
                cnt, ptrs = struct.unpack_from('<QQ', self.img, i + 8)
                if 0 < cnt < 500000 and self.base < ptrs < self.base + len(self.img):
                    return cnt, ptrs
        raise RuntimeError('module not found: ' + image_name)

    def disasm(self, va, max_len=0x600):
        max_len = int(__import__("os").environ.get("DIS_LEN", max_len))
        off = va - self.base
        code = self.img[off:off + max_len]
        out = []
        for ins in self.cs.disasm(code, va):
            out.append(ins)
            if (ins.mnemonic in ('ret', 'int3') and not __import__('os').environ.get('DIS_ALL')) or (ins.mnemonic == 'jmp' and len(out) > 1 and
                                                   not ins.op_str.startswith('0x') and False):
                break
        return out


def build_index(image='Assembly-CSharp.dll', extra=('UnityEngine.CoreModule.dll', 'mscorlib.dll')):
    meta, code = Meta(), Code()
    idx = {}
    for img in (image,) + tuple(extra):
        _index_image(meta, code, img, idx)
    return meta, code, idx


def _index_image(meta, code, image, idx):
    cnt, ptrs = code.find_module(image)
    for cls, lst in meta.image_methods(image).items():
        for name, pn, token in lst:
            rid = (token & 0xFFFFFF) - 1
            if 0 <= rid < cnt:
                va = code.q(ptrs + rid * 8)
                if va:
                    idx.setdefault(cls, {}).setdefault(name, (va, pn))


import re  # noqa: E402

RIP = re.compile(r'\[rip ([+-]) (0x[0-9a-f]+)\]')


def annotate(code, ins, names):
    note = ''
    if ins.mnemonic in ('call', 'jmp') and ins.op_str.startswith('0x'):
        note = names.get(int(ins.op_str, 16), '')
    m = RIP.search(ins.op_str)
    if m:
        tgt = ins.address + ins.size + (int(m.group(2), 16) * (1 if m.group(1) == '+' else -1))
        off = tgt - code.base
        sec = code.pe.get_section_by_rva(off)
        if sec and sec.Name.startswith(b'.rdata') and ins.mnemonic not in ('lea', 'mov'):
            f = struct.unpack_from('<f', code.img, off)[0]
            dd = struct.unpack_from('<d', code.img, off)[0]
            note = 'const f=%g' % f + ('  d=%g' % dd if 'sd' in ins.mnemonic else '')
    m = MEMOFF.search(ins.op_str)
    if m and not note and SETTINGS and ins.mnemonic.endswith('ss'):
        off = int(m.group(1), 16)
        if off in SETTINGS:
            note = 'PlayerSettings.%s=%s' % SETTINGS[off]
    return note


MEMOFF = re.compile(r'\[r[a-z0-9]+ \+ (0x[0-9a-f]+)\]')
SETTINGS = {}
BONUS = {}
_cat = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'catalog.json')
if os.path.exists(_cat):
    import json as _j
    BONUS = {int(k): v for k, v in _j.load(open(_cat, encoding='utf-8'))['enums']['BonusType'].items()}
_ps = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'player_settings.json')
if os.path.exists(_ps):
    import json
    SETTINGS = {v['off']: (k, v['value']) for k, v in json.load(open(_ps, encoding='utf-8')).items()}


def dump(code, idx, cls, names_wanted, out=sys.stdout):
    names = {va: '%s::%s' % (c, n) for c, ms in idx.items() for n, (va, _) in ms.items()}
    for n in names_wanted:
        if n not in idx.get(cls, {}):
            print('?? no method', cls, n, file=out)
            continue
        va, pn = idx[cls][n]
        print('=== %s::%s(%s)  @ %#x' % (cls, n, ', '.join(pn), va), file=out)
        last_ecx = None
        for ins in code.disasm(va):
            note = annotate(code, ins, names)
            if ins.mnemonic == 'mov' and ins.op_str.startswith('ecx, ') and not ins.op_str.endswith(']'):
                try:
                    last_ecx = int(ins.op_str[5:], 16) if ins.op_str[5:].startswith('0x') else int(ins.op_str[5:])
                except ValueError:
                    last_ecx = None
            if note.endswith('TotalAmountFromBonusType') and last_ecx is not None and BONUS:
                note += '(%s)' % BONUS.get(last_ecx, last_ecx)
            if note.startswith('PlayerSettings'):
                note = 'PS? ' + note
            print('  %x: %-8s %-44s %s' % (ins.address, ins.mnemonic, ins.op_str, ('; ' + note) if note else ''),
                  file=out)


def main():
    meta, code, idx = build_index()
    cls = sys.argv[1]
    dump(code, idx, cls, sys.argv[2:] or sorted(idx.get(cls, {})))


if __name__ == '__main__':
    main()
