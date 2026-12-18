"""Backtest of the standing-spot model on recordings (offline, no game access).

For a sample of frames: replay the player's REAL path through sim.simulate and compare what the model predicted
for the next W seconds (HP lost to bodies, kills) with what actually happened in the recording.
Also: how often the player stood where the advice said, and what the model thinks that cost.

python -I tools/dev/backtest.py [W=3] [recordings/<dir> ...]
"""
import glob
import gzip
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import builder as B  # noqa: E402
import sim as SIM  # noqa: E402


def load(d):
    rows = []
    try:
        with gzip.open(os.path.join(d, 'frames.jsonl.gz'), 'rt', encoding='utf-8') as f:
            for line in f:
                rows.append(json.loads(line))
    except (EOFError, OSError, json.JSONDecodeError):
        pass                                     # recordings cut off when the helper was closed
    return rows


try:
    with open(os.path.join(ROOT, 'data', 'opponent_extra.json'), encoding='utf-8') as _f:
        SIZE = {k: v.get('size', 1) for k, v in json.load(_f).items()}
except OSError:
    SIZE = {}
BOSS_HP = 8000                   # recordings have no boss flag: a single huge-HP enemy in 'play' is a boss


USE_PEND = False                 # --pend: the experimental advisor's view (SIM.apply_pending)


def enemies_of(r, ids=None):
    out = []
    pend = r.get('pend') if USE_PEND else None          # queued bullet damage (recordings since 1.0.10)
    for i, e in enumerate(r.get('enemies') or []):
        name, x, z, hp, mx, slot, vz = e
        if pend and i < len(pend) and pend[i]:
            hp = max(0.5, hp - pend[i])
        out.append(dict(name=name, pos=(x, 0.0, z), hp=hp, maxhp=mx, vz=vz, ptr=ids[i] if ids else i,
                        size=SIZE.get(name, 1) if 0 < SIZE.get(name, 1) < 6 else 1,
                        boss=mx >= BOSS_HP and ' ' in name, troll=name.startswith('Troll'), value=1.0))
    return out


class Tracker:
    """Recordings have no object ids: give each enemy a stable id by matching it to the previous frame
    (same name, a little closer, at most 0.7 m sideways)."""
    def __init__(self):
        self.prev, self.next = [], 0

    def ids(self, r):
        out, used = [], set()
        for e in r.get('enemies') or []:
            best = None
            for k, (pid, f) in enumerate(self.prev):
                if k in used or f[0] != e[0] or not -0.05 <= f[2] - e[2] <= 1.5 or abs(f[1] - e[1]) > 0.7:
                    continue
                d = abs(f[1] - e[1]) + abs(f[2] - e[2]) * 0.2
                if best is None or d < best[0]:
                    best = (d, k, pid)
            if best:
                used.add(best[1])
                out.append(best[2])
            else:
                self.next += 1
                out.append(self.next)
        self.prev = list(zip(out, r.get('enemies') or []))
        return out


CAT = None


def stats_of(r):
    """Stats of the frame: the full build when the recording has the item list (since 1.0.8), else the few
    numbers older recordings kept."""
    global CAT
    if r.get('ids') is not None:
        if CAT is None:
            CAT = B.Catalog()
        st = B.stats(CAT, r['ids'], dict(gold=r.get('gold') or 0, marks=r.get('marks') or 0, stage=r.get('stage') or 0))
        return dict(st, armor=r['stats']['armor'], damage=r['stats']['dmg'], rate=r['stats']['rate'])
    s = r['stats']
    return dict(damage=s['dmg'], rate=s['rate'], shots=s['shots'], armor=s['armor'], speed=4.0,
                regen=0.0, hp=r['hp'], S=dict(pierce=s.get('pierce', 0)))


def actual(rows, i, W):
    """HP actually lost (drops only) and enemies that vanished in front of the player (shot) / at it (body)."""
    r0 = rows[i]
    t0, pz = r0['t'], r0['player'][2]
    lost, j = 0.0, i
    while j + 1 < len(rows) and rows[j + 1]['t'] - t0 <= W:
        a, b = rows[j], rows[j + 1]
        if a.get('hp') and b.get('hp') and b['hp'] < a['hp']:
            lost += a['hp'] - b['hp']
        j += 1
    path = [(rows[k]['t'] - t0, rows[k]['player'][0]) for k in range(i, j + 1) if rows[k].get('player')]
    return lost, path, j


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    args = sys.argv[1:]
    W = float(args.pop(0)) if args and args[0].replace('.', '').isdigit() else 3.0
    use_meter = '--no-meter' not in args
    use_hop = '--no-hop' not in args
    global USE_PEND
    USE_PEND = '--pend' in args
    args = [a for a in args if not a.startswith('--')]
    dirs = args or sorted(glob.glob(os.path.join(ROOT, 'recordings', '*')))
    P = B.Catalog().settings
    SIM.REACTION = 0.0                           # we replay the real path: no reaction delay
    tot = dict(n=0, pred=0.0, act=0.0, both0=0, miss=0, false=0, near_best=0, adv_pred=0.0, here_pred=0.0)
    big_err = []
    for d in dirs:
        rows = [r for r in load(d) if r.get('state') == 'play' and r.get('player') and r.get('enemies') is not None
                and r.get('stats') and r.get('hp')]
        tr, meter, mv = Tracker(), SIM.DamageMeter(), {}
        for k, r in enumerate(rows):                 # the meter sees only the past of each sampled frame
            ids = tr.ids(r)
            st = stats_of(r)
            mv[k] = meter.update(r['t'], enemies_of(r, ids), st, P, r['player'][0], r['player'][2])
            r['_ids'] = ids
        for i in range(0, len(rows), 10):
            r = rows[i]
            lost, path, j = actual(rows, i, W)
            if not path or path[-1][0] < W - 0.3:
                continue
            if any(e[4] >= BOSS_HP and ' ' in e[0] for e in r['enemies']):
                continue                          # a boss walking in a normal level (tutorial): not modelled
            if max(rows[k]['hp'] for k in range(i, j + 1)) > 1.5 * r['hp'] + 100:
                continue                          # revive / big heal: the fight is reset
            if any(b['t'] - a['t'] > 0.5 for a, b in zip(rows[i:j], rows[i + 1:j + 1])):
                continue                          # gap (pause) inside the window
            st = stats_of(r)
            if use_meter:
                st = SIM.with_meter(st, *mv[i])
                tot.setdefault('scales', []).append(mv[i][0])
                tot.setdefault('amb', []).append(mv[i][1] / max(1.0, st['damage'] * st['shots'] * st['rate']))
            en = enemies_of(r)
            pz = r['player'][2]
            back = [(t, x) for t, x in path[1:]]
            if USE_PEND:                          # the experimental advisor's view (1.1.0b2): teleport priests
                en = SIM.expand_teleport(en, pz)
            if use_hop:
                en = SIM.expand_hoppers(en, pz)
            res = SIM.simulate_py(en, [], st, P, r['hp'], path[0][1], pz, path[0][1], horizon=W,
                                  move_speed=50.0, back=back)
            pred = res['loss']
            tot['n'] += 1
            tot['pred'] += pred
            tot['act'] += lost
            if pred < 1 and lost < 1:
                tot['both0'] += 1
            elif pred < 1 <= lost:
                tot['miss'] += 1
            elif lost < 1 <= pred:
                tot['false'] += 1
            big_err.append((abs(pred - lost), os.path.basename(d), round(r['t'] - rows[0]['t'], 1), round(pred),
                            round(lost), round(path[0][1], 2)))
            if r.get('best_x') is not None:
                if abs(r['best_x'] - path[0][1]) < 0.35:
                    tot['near_best'] += 1
                adv = SIM.simulate_py(en, [], st, P, r['hp'], path[0][1], pz, r['best_x'], horizon=W,
                                      move_speed=4.0)
                tot['adv_pred'] += adv['loss']
                tot['here_pred'] += pred
    n = max(tot['n'], 1)
    print('окно %.1f с, проб: %d' % (W, tot['n']))
    print('потери ОЗ: модель %.0f, на деле %.0f (отношение %.2f)' % (tot['pred'], tot['act'], tot['pred'] / max(tot['act'], 1)))
    print('оба 0: %.0f%%   модель 0, а урон был: %.0f%%   модель ждала урон, а его не было: %.0f%%' % (
        100 * tot['both0'] / n, 100 * tot['miss'] / n, 100 * tot['false'] / n))
    print('игрок стоял у совета: %.0f%%;  по модели: путь игрока %.0f ОЗ, совет %.0f ОЗ' % (
        100 * tot['near_best'] / n, tot['here_pred'], tot['adv_pred']))
    if tot.get('scales'):
        sc = sorted(tot['scales'])
        print('множитель урона: медиана %.2f, 10%%..90%%: %.2f..%.2f' % (sc[len(sc) // 2], sc[len(sc) // 10],
                                                                       sc[9 * len(sc) // 10]))
    if tot.get('amb'):
        a = sorted(tot['amb'])
        print('сторонний урон на врага (доля урона ствола): медиана %.2f, 90%%: %.2f' % (a[len(a) // 2], a[9 * len(a) // 10]))
    errs = sorted(e[0] for e in big_err)
    big_miss = sum(1 for e in big_err if e[4] >= 100 and e[3] < 0.3 * e[4])
    big_false = sum(1 for e in big_err if e[3] >= 100 and e[4] < 0.3 * e[3])
    print('средняя ошибка %.0f ОЗ;  серьёзный урон прозевала: %.1f%%;  серьёзный урон зря ждала: %.1f%%' % (
        sum(errs) / max(len(errs), 1), 100 * big_miss / n, 100 * big_false / n))
    print('ошибка на пробу: медиана %.0f, 90%%: %.0f' % (errs[len(errs) // 2], errs[9 * len(errs) // 10]))
    big_err.sort(reverse=True)
    print('\nсамые большие расхождения (|ошибка|, запись, сек, модель, на деле, x):')
    for row in big_err[:15]:
        print('  ', row)


if __name__ == '__main__':
    main()
