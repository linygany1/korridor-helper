"""Decode PlayerSettings (serialized values + in-memory field offsets). Read-only."""
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import unity_assets as U  # noqa: E402

REFS = ('bulletMaterial', 'bulletTemplate')
VEC2 = ('percentHealthOffset',)
ARRAYS = ('epiphanyBonusRegenPerEpiphany', 'epiphanyHolyCooldownReductionPerStage')


def decode(data_dir, types_json):
    js = json.load(open(types_json, encoding='utf-8'))
    fields = [t for t in js if t['type'] == 'PlayerSettings'][0]['fields']
    files = U.load_dir(data_dir)
    sc = U.script_names(files)
    for f, o, cls, name, r in U.monobehaviours(files, sc):
        if cls == 'PlayerSettings':
            break
    mem, out = 0x18, {}
    for fn in fields:
        if fn.startswith(REFS) or fn == 'auraCurve' or fn in ARRAYS:
            mem = (mem + 7) // 8 * 8
            if fn == 'auraCurve':
                n = r.u('i')
                v = [tuple(round(x, 4) for x in struct.unpack_from('<4f', r.b, r.p + 28 * k)[:2]) for k in range(n)]
                r.p += 28 * n + 12
            elif fn in ARRAYS:
                v = [round(r.u('f'), 4) for _ in range(r.u('i'))]
            else:
                r.pptr()
                v = 'ref'
            out[fn] = dict(off=mem, value=v)
            mem += 8
        elif fn in VEC2:
            out[fn] = dict(off=mem, value=[round(r.u('f'), 4), round(r.u('f'), 4)])
            mem += 8
        else:
            out[fn] = dict(off=mem, value=round(r.u('f'), 4))
            mem += 4
    assert r.p == o['start'] + o['size'], r.p - (o['start'] + o['size'])
    return out


if __name__ == '__main__':
    res = decode(sys.argv[1], sys.argv[2])
    json.dump(res, open(sys.argv[3], 'w', encoding='utf-8'), indent=1)
    for k, v in res.items():
        print(hex(v['off']), k, v['value'])
