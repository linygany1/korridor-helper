"""Replay a helper log through the build engine: what it would advise at every gate/rune choice.

python -I tools/replay.py logs/helper_XXXX.jsonl
"""
import json
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import builder as B  # noqa: E402


def next_gate(st):
    seg = st.get('segment') or 0
    cand = [g for g in st.get('gates') or [] if not g.get('entered') and (g.get('segment') or 0) > seg]
    return min(cand, key=lambda g: g['segment']) if cand else None


def main(path):
    sys.stdout.reconfigure(encoding='utf-8')
    cat = B.Catalog()
    rows = [json.loads(line) for line in open(path, encoding='utf-8')]
    prev = Counter()
    pending = None
    agree = total = 0
    for st in rows:
        ids = [B.norm_id(i) for i in st.get('items') or [] if i]
        ctx = dict(gold=st.get('gold', 0), marks=st.get('marks', 0) or 0, stage=st.get('stage', 0) or 0,
                   teeth=st.get('teeth', 0) or 0)
        now = Counter(ids)
        gained = now - prev
        if pending and gained:
            took = [i for i in gained if i in pending['opts']]
            if took:
                total += 1
                agree += took[0] == pending['best']
                s = B.stats(cat, ids, ctx)
                print('  seg %2d stage %d: %-34s взял %-18s совет %-18s | урон %d, выстр/с %.1f, импу (%d ОЗ) %.1f пуль, '
                      'тело %.0f/мин, броня %d, реген %.0f' % (
                          pending['seg'], ctx['stage'], ' / '.join(cat.name(o) for o in pending['opts']),
                          cat.name(took[0]), cat.name(pending['best']), s['damage'], s['rate'], s['ehp'],
                          s['bullets_per_kill'], s['body'], s['armor'], s['regen']))
                pending = None
        prev = now
        g = next_gate(st)
        if g and g.get('left') and g.get('right'):
            opts = [B.norm_id(g['left']), B.norm_id(g['right'])]
            rows_ = B.choose(cat, ids, ctx, opts)
            pending = dict(opts=opts, best=rows_[0]['id'], seg=g['segment'])
    print('совпало с советом: %d из %d' % (agree, total))


if __name__ == '__main__':
    main(sys.argv[1])
