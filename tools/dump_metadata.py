"""Read-only dumper for IL2CPP global-metadata.dat (version 31, KORRIDOR / Unity 6000.2).

Writes a text dump of every type: namespace, name, parent, fields, methods.
It only reads the file; it never touches the game process.

Usage: python -I dump_metadata.py <global-metadata.dat> <out_dir>
"""
import json
import os
import struct
import sys

def main(path, out_dir):
    d = open(path, 'rb').read()
    magic, version = struct.unpack_from('<II', d, 0)
    assert magic == 0xFAB11BAF, 'metadata is encrypted or not IL2CPP'
    print('metadata version', version)
    h = struct.unpack_from('<64I', d, 0)

    def sec(i):  # header pair index -> (offset, size)
        return h[i], h[i + 1]

    str_off, _ = sec(6)

    def s(idx):
        e = d.index(b'\0', str_off + idx)
        return d[str_off + idx:e].decode('utf-8', 'replace')

    # fields: nameIndex, typeIndex, token
    f_off, f_size = sec(24)
    fields = [struct.unpack_from('<IiI', d, f_off + i * 12) for i in range(f_size // 12)]
    # methods: name, declType, retType, retParamToken, paramStart, genericContainer, token, flags, iflags, slot, paramCount
    m_off, m_size = sec(12)
    msz = 36
    methods = [struct.unpack_from('<IiiiiiIHHHH', d, m_off + i * msz) for i in range(m_size // msz)]
    # parameters: nameIndex, token, typeIndex
    p_off, p_size = sec(22)
    params = [struct.unpack_from('<IIi', d, p_off + i * 12) for i in range(p_size // 12)]
    # images: name, assembly, typeStart, typeCount, ...
    i_off, i_size = sec(42)
    images = [struct.unpack_from('<IiiI', d, i_off + i * 40) for i in range(i_size // 40)]

    t_off, t_size = sec(40)
    tsz = 88
    n = t_size // tsz
    types = []
    for i in range(n):
        v = struct.unpack_from('<IIiiiiiIiiiiiiii8HII', d, t_off + i * tsz)
        types.append(dict(name=s(v[0]), ns=s(v[1]), byval=v[2], decl=v[3], parent=v[4],
                          elem=v[5], gc=v[6], flags=v[7], fieldStart=v[8], methodStart=v[9],
                          methodCount=v[16], propCount=v[17], fieldCount=v[18]))
    img_of = {}
    for nm, _, ts, tc in images:
        for t in range(ts, ts + tc):
            img_of[t] = s(nm)

    def full(t):
        ty = types[t]
        name = ty['name']
        if ty['decl'] >= 0 and ty['decl'] in byval_to_def:
            return full(byval_to_def[ty['decl']]) + '/' + name
        return (ty['ns'] + '.' if ty['ns'] else '') + name

    # byval type index -> typedef index (only for plain class types, good enough for parent names)
    byval_to_def = {ty['byval']: k for k, ty in enumerate(types)}

    # enum constant values: fieldDefaultValues (fieldIndex, typeIndex, dataIndex) -> compressed ints
    dv_off, dv_size = sec(16)
    data_off, _ = sec(18)

    def cuint(p):
        b0 = d[p]
        if b0 & 0x80 == 0:
            return b0
        if b0 & 0xC0 == 0x80:
            return ((b0 & 0x3F) << 8) | d[p + 1]
        if b0 & 0xE0 == 0xC0:
            return ((b0 & 0x1F) << 24) | (d[p + 1] << 16) | (d[p + 2] << 8) | d[p + 3]
        if b0 == 0xF0:
            return struct.unpack_from('<I', d, p + 1)[0]
        return 0xFFFFFFFE if b0 == 0xFE else 0xFFFFFFFF

    def cint(p):
        u = cuint(p)
        if u == 0xFFFFFFFF:
            return -2 ** 31
        return -(u >> 1) - 1 if u & 1 else u >> 1

    defaults = {}
    for i in range(dv_size // 12):
        fi, ti, di = struct.unpack_from('<iii', d, dv_off + i * 12)
        if di >= 0:
            defaults[fi] = cint(data_off + di)

    os.makedirs(out_dir, exist_ok=True)
    out = []
    js = []
    for k, ty in enumerate(types):
        img = img_of.get(k, '?')
        par = byval_to_def.get(ty['parent'])
        pname = full(par) if par is not None else ''
        fl = []
        consts = {}
        for fi in range(ty['fieldStart'], ty['fieldStart'] + ty['fieldCount']):
            if 0 <= fi < len(fields):
                fl.append(s(fields[fi][0]))
                if fi in defaults:
                    consts[s(fields[fi][0])] = defaults[fi]
        ml = []
        for mi in range(ty['methodStart'], ty['methodStart'] + ty['methodCount']):
            if 0 <= mi < len(methods):
                m = methods[mi]
                pn = [s(params[m[4] + j][0]) for j in range(m[10]) if 0 <= m[4] + j < len(params)]
                ml.append('%s(%s)' % (s(m[0]), ', '.join(pn)))
        js.append(dict(id=k, image=img, type=full(k), parent=pname, fields=fl, consts=consts, methods=ml))
        out.append('[%s] %s : %s' % (img, full(k), pname))
        for f in fl:
            out.append('    .%s' % f)
        for m in ml:
            out.append('    %s' % m)
    open(os.path.join(out_dir, 'types.txt'), 'w', encoding='utf-8').write('\n'.join(out))
    json.dump(js, open(os.path.join(out_dir, 'types.json'), 'w', encoding='utf-8'), ensure_ascii=False)
    print('types', n, 'fields', len(fields), 'methods', len(methods), 'images', len(images))
    print('field_count sum', sum(t['fieldCount'] for t in types))


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
