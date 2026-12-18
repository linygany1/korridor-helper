"""Short report on the bad moments of a recording: who hit the hero, what the advice was, did the hero follow it,
did the advisor see it coming. Made to replace long frame dumps (cheap to read).

    python tools/dev/moment.py                     latest recording: every big hit and every F8 bookmark
    python tools/dev/moment.py REC                 the same for one recording (folder or its name, e.g. 20261218_024308)
    python tools/dev/moment.py REC 365.5           one moment (seconds from the start of the recording)
    options: --min 0.15   a hit is a drop of at least this share of max HP in one frame (default 0.15)
             --window 2   seconds shown before the moment (default 2)
             --nosim      skip re-running the advisor (faster)
"""
import glob
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import backtest as BT  # noqa: E402
import sim as SIM  # noqa: E402

FOLLOW = 0.35          # m: the hero counts as "at the advice" this close to it


def arg(name, default):
    if name in sys.argv:
        i = sys.argv.index(name)
        v = sys.argv[i + 1]
        del sys.argv[i:i + 2]
        return type(default)(v)
    return default


def find_rec(name):
    root = os.path.join(BT.ROOT, 'recordings')
    if not name:
        return sorted(glob.glob(os.path.join(root, '*')))[-1]
    return name if os.path.isdir(name) else os.path.join(root, name)


def reach(name):
    return SIM.PLAYER_HALF + SIM.ENEMY_HALF * BT.SIZE.get(name, 1)


def hitters(prev, cur, loss, armor):
    """Enemies that were beside the hero and are gone now: the likely bodies that hit him (best match first)."""
    now = {(e[0], round(e[1], 1), int(e[4])) for e in cur['enemies']}
    px = cur['player'][0]
    out = []
    for e in prev['enemies']:
        if (e[0], round(e[1], 1), int(e[4])) in now:
            continue
        dz = e[2] - prev['player'][2]
        dx = abs(e[1] - px)
        if dz < 4.5 and dx <= reach(e[0]) + 0.6:
            out.append((abs((e[3] - armor) - loss), e[0], e[1], dz, e[3]))
    return [o[1:] for o in sorted(out)]


def threats(f):
    """Enemies close in front whose body reaches the hero's spot or the advised spot."""
    px, pz, bx = f['player'][0], f['player'][2], f.get('best_x')
    out = []
    for e in f['enemies']:
        dz = e[2] - pz
        if -0.6 < dz < 3.5:
            r = reach(e[0])
            tag = ('ТУТ' if abs(e[1] - px) <= r else '') + ('/СОВЕТ' if bx is not None and abs(e[1] - bx) <= r else '')
            if tag or e[3] >= 1500:
                out.append('%s x%.2f dz%.1f %d%s' % (e[0][:12], e[1], dz, e[3], ' ' + tag if tag else ''))
    return out[:5]


def recheck(f, x_hero):
    """Re-run the advisor on frame f: its pick, and what it expected at the hero's spot."""
    try:
        BT.USE_PEND = f.get('advisor') == 'test'
        st = BT.stats_of(f)
        en = BT.enemies_of(f)
        P = BT.CAT.settings if BT.CAT else __import__('builder').Catalog().settings
        best, res = SIM.choose_dual(en, [], st, P, f['hp'], f['player'][0], f['player'][2],
                                    advisor=f.get('advisor') or 'stable')[0]
        spot = min((r for r in res if not r.get('route')), key=lambda r: abs(r['x'] - x_hero))
        body = [(n, int(c)) for k, c, n in [ev for ev in spot['events'] if ev[0] == 'body']][:3]
        return ('советник: лучшее %.2f (ждёт −%d ОЗ); на месте героя %.2f ждал −%d ОЗ%s%s'
                % (best['x'], best['net'], spot['x'], spot['net'], ' СМЕРТЬ' if spot['lethal'] else '',
                   ', удары: %s' % body if body else ''))
    except Exception as ex:                        # old recordings without the build: say so, go on
        return 'советник: не пересчитать (%r)' % ex


def report(rows, i, title, window, nosim):
    t0 = rows[0]['t']
    f = rows[i]
    T = f['t'] - t0
    print('\n=== %.1f с: %s' % (T, title))
    if f.get('state'):
        print('состояние %s, этаж %s, советник %s' % (f['state'], f.get('stage'), f.get('advisor') or 'stable'))
    shown = -1.0
    near = 0
    seen = 0
    for j in range(len(rows)):
        g = rows[j]
        dt = g['t'] - f['t']
        if dt < -window or dt > 0.4 or not g.get('player'):
            continue
        seen += 1
        bx = g.get('best_x')
        on = bx is not None and abs(g['player'][0] - bx) <= FOLLOW
        near += on
        if g['t'] - shown < 0.3 and j != i:
            continue
        shown = g['t']
        d = g['hp'] - rows[j - 1]['hp'] if j else 0
        extra = ''
        if g.get('raw_x') is not None and abs(g['raw_x'] - (bx or 0)) > 0.3:
            extra += ' сырой %.2f' % g['raw_x']
        if g.get('alt_x') is not None and abs(g['alt_x'] - (bx or 0)) > 0.3:
            extra += ' другой %.2f' % g['alt_x']
        print('%6.1f ОЗ %5d%s  герой %5.2f  совет %5s%s%s | %s | %s'
              % (g['t'] - t0, g['hp'], (' %+d' % d) if abs(d) > 30 else '', g['player'][0],
                 '%.2f' % bx if bx is not None else '-', ' ✓' if on else ' ✗', extra,
                 (g.get('why') or '')[:34], '; '.join(threats(g))))
    if seen:
        print('герой у совета %d%% кадров' % (100 * near / seen))
    if i:
        loss = rows[i - 1]['hp'] - f['hp']
        if loss > 0:
            armor = (f.get('stats') or {}).get('armor', 0)
            # HP can change a frame or two after the body is gone: compare with the frame ~0.4 s earlier
            k = i - 1
            while k > 0 and f['t'] - rows[k]['t'] < 0.4:
                k -= 1
            h = hitters(rows[k], f, loss, armor)
            print('кто ударил: %s' % ('; '.join('%s x%.2f dz%.1f ОЗ %d' % o for o in h[:3]) if h else
                                      'не враг рядом (удар босса, огонь, выстрел?)'))
            hz = [z[0] for z in (f.get('hazards') or []) if z[1] <= f['player'][0] <= z[2]]
            if hz:
                print('под героем: %s' % ', '.join(sorted(set(hz))))
    if not nosim:
        k = max(0, i - 1)
        while k > 0 and f['t'] - rows[k]['t'] < 0.5:
            k -= 1
        print('за %.1f с до: %s' % (f['t'] - rows[k]['t'], recheck(rows[k], f['player'][0])))


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    share = arg('--min', 0.15)
    window = arg('--window', 2.0)
    nosim = '--nosim' in sys.argv
    if nosim:
        sys.argv.remove('--nosim')
    args = sys.argv[1:]
    rec = find_rec(args[0] if args and not args[0].replace('.', '').isdigit() else None)
    at = next((float(a) for a in args if a.replace('.', '').isdigit()), None)
    rows = [r for r in BT.load(rec) if r.get('player') and r.get('hp') is not None]
    if not rows:
        print('пустая запись', rec)
        return
    t0 = rows[0]['t']
    hp_max = max(r['hp'] for r in rows)
    print('запись %s: %.0f с, ОЗ мин %d из %d' % (os.path.basename(rec), rows[-1]['t'] - t0,
                                                 min(r['hp'] for r in rows), hp_max))
    if at is not None:
        i = min(range(len(rows)), key=lambda j: abs(rows[j]['t'] - t0 - at))
        report(rows, i, 'выбранный момент', window, nosim)
        return
    moments = []
    for j in range(1, len(rows)):
        loss = rows[j - 1]['hp'] - rows[j]['hp']
        if loss >= share * hp_max:
            moments.append((j, 'удар −%d ОЗ (%d → %d)' % (loss, rows[j - 1]['hp'], rows[j]['hp'])))
        if rows[j].get('bookmark'):
            moments.append((j, 'метка F8'))
    if not moments:
        print('больших ударов (≥%d%% ОЗ) и меток нет' % (100 * share))
    for j, title in moments[:12]:
        report(rows, j, title, window, nosim)
    if len(moments) > 12:
        print('\n… ещё %d моментов: укажи время' % (len(moments) - 12))


if __name__ == '__main__':
    main()
