"""Replay recordings through both lane advisors and compare what they would advise (no game needed).

    python tools/dev/replay_advice.py [recording dirs...]      default: all recordings

Per advisor: how often its plan takes HP below the reserve line (35% of max HP), the predicted HP lost
and the value gained over 3 s, and how often the two advisors disagree.
Enemy values are approximate (recordings keep no item of a priest): priests 25, golden / mark imps 3, others 0.15.
"""
import glob
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
import backtest as BT  # noqa: E402
import builder as B  # noqa: E402
import sim as SIM  # noqa: E402

VALUE = {'GoldenImp': 3.0, 'MarkImp': 3.0}


def value_of(name):
    return 25.0 if name.startswith('Priest') else VALUE.get(name, 0.15)


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    dirs = sys.argv[1:] or sorted(glob.glob(os.path.join(BT.ROOT, 'recordings', '*')))
    P = B.Catalog().settings
    tot = {k: dict(n=0, below=0, loss=0.0, value=0.0) for k in ('stable', 'test')}
    differ, examples = 0, []
    for d in dirs:
        BT.USE_PEND = True
        rows = [r for r in BT.load(d) if r.get('state') == 'play' and r.get('player') and r.get('enemies')
                and r.get('stats') and r.get('hp')]
        t0 = rows[0]['t'] if rows else 0
        for r in rows[::15]:
            st = BT.stats_of(r)
            hp_max = max(st.get('hp', r['hp']), r['hp'])
            en = BT.enemies_of(r)
            if any(e['boss'] for e in en):
                continue
            for e in en:
                e['value'] = value_of(e['name'])
                e['pend'] = 0.0
            # pending damage: recordings since 1.0.10
            pend = r.get('pend') or []
            raw = [dict(e) for e in en]
            for i, e in enumerate(raw):
                e['hp'] = r['enemies'][i][3]
                e['pend'] = pend[i] if i < len(pend) else 0.0
            px, pz = r['player'][0], r['player'][2]
            (sb, _), (tb, _) = SIM.choose_dual(raw, [], st, P, r['hp'], px, pz, both=True)[0], \
                SIM.choose_dual(raw, [], st, P, r['hp'], px, pz, advisor='test')[0]
            for k, b in (('stable', sb), ('test', tb)):
                t = tot[k]
                t['n'] += 1
                t['below'] += b['hp_min'] < SIM.RESERVE * hp_max
                t['loss'] += b['net']
                t['value'] += b['value']
            if abs(sb['x'] - tb['x']) > 0.3:
                differ += 1
                if sb['hp_min'] < SIM.RESERVE * hp_max <= tb['hp_min']:
                    examples.append((os.path.basename(d), round(r['t'] - t0, 1), round(r['hp']), round(sb['x'], 2),
                                     round(sb['hp_min']), round(tb['x'], 2), round(tb['hp_min'])))
    for k, t in tot.items():
        n = max(t['n'], 1)
        print('%-7s проб %4d  ниже запаса %4.1f%%  потеря ОЗ на пробу %5.0f  ценность на пробу %5.2f'
              % (k, t['n'], 100 * t['below'] / n, t['loss'] / n, t['value'] / n))
    print('советы расходятся: %.1f%%' % (100 * differ / max(tot['test']['n'], 1)))
    print('примеры «стабильный ниже запаса, тестовый нет» (запись, сек, ОЗ, стаб.x, стаб.минОЗ, тест.x, тест.минОЗ):')
    for e in examples[:12]:
        print('  ', e)


if __name__ == '__main__':
    main()
