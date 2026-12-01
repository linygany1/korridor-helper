"""Summarise a gameplay recording (read-only): HP losses vs lane forecast, boss patterns, bookmarks.

python -I tools/analyze_rec.py [recordings/<dir>]   (default: newest)
"""
import glob
import gzip
import json
import os
import sys
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LANES = [-2.92, -1.75, -0.58, 0.58, 1.75, 2.92]


def lane_of(x):
    return min(range(6), key=lambda i: abs(LANES[i] - x))


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    d = sys.argv[1] if len(sys.argv) > 1 else max(glob.glob(os.path.join(ROOT, 'recordings', '*')), key=os.path.getmtime)
    rows = [json.loads(l) for l in gzip.open(os.path.join(d, 'frames.jsonl.gz'), 'rt', encoding='utf-8')]
    if not rows:
        print('empty'); return
    t0 = rows[0]['t']
    shots = sorted(glob.glob(os.path.join(d, '*.jpg')))
    print('%s: %d кадров, %.0f с, %d скриншотов' % (os.path.basename(d), len(rows), rows[-1]['t'] - t0, len(shots)))
    # HP drops: compare with forecast for the player's lane 1-3 s earlier
    print('\n-- потери ОЗ (>30) и прогноз дорожки за 2 с до них')
    for i in range(1, len(rows)):
        a, b = rows[i - 1], rows[i]
        if a.get('hp') and b.get('hp') and a['hp'] - b['hp'] > 30 and b.get('player'):
            lane = lane_of(b['player'][0])
            past = [r for r in rows[max(0, i - 40):i] if r.get('lanes') and b['t'] - r['t'] >= 1.5]
            fc = past[-1]['lanes'][lane] if past else None
            boss = b.get('boss')
            in_danger = boss and lane in (boss.get('slots') or []) and boss.get('eta', 9) < 1
            print('  %6.1f c  ОЗ %d→%d (−%d)  дорожка %d  прогноз было −%s%s' % (
                b['t'] - t0, a['hp'], b['hp'], a['hp'] - b['hp'], lane, fc,
                '  [атака босса по дорожке]' if in_danger else ''))
    # boss
    bs = [r for r in rows if r.get('boss')]
    if bs:
        print('\n-- босс: %d кадров, паттерн валиден в %d%%' % (len(bs), 100 * sum(r['boss']['valid'] for r in bs) // len(bs)))
        seen = []
        for r in bs:
            k = (r['boss']['phase'], r['boss']['next'])
            if not seen or seen[-1][0] != k:
                seen.append((k, r))
        for (ph, nx), r in seen[:40]:
            print('  %6.1f c фаза %d следующий #%d %s дорожки %s через %.1f' % (
                r['t'] - t0, ph, nx, r['boss']['ability'], r['boss']['slots'], r['boss']['eta']))
    # bloodlust: uptime and kills inside the 3.2 radius (enemy vanished close to the player)
    play = [r for r in rows if r.get('state') in ('play', 'boss') and 'bl' in r]
    if play:
        up = sum(1 for r in play if r['bl']) / len(play)
        kills, dur = 0, play[-1]['t'] - play[0]['t']
        for a, b in zip(play, play[1:]):
            if not a.get('player') or not b.get('enemies'):
                continue
            px, pz = a['player'][0], a['player'][2]
            near_a = Counter((e[0], round(e[1], 1)) for e in a.get('enemies', [])
                             if (e[1] - px) ** 2 + (e[2] - pz) ** 2 <= 3.2 ** 2)
            near_b = Counter((e[0], round(e[1], 1)) for e in b.get('enemies', []))
            kills += sum(max(0, n - near_b.get(k, 0)) for k, n in near_a.items())
        print('\n-- кровожадность: аптайм %.0f%%, врагов исчезло в радиусе 3.2: %.2f/с '
              '(параметр bloodlustKillsInRange)' % (up * 100, kills / max(dur, 1)))
    dbg = [r['boss_dbg'] for r in rows if r.get('boss_dbg')]
    if dbg:
        print('\n-- отладка босса (последнее):', dbg[-1], ' успешных кадров:', sum(1 for d in dbg if d.get('ok')))
    leth = [r for r in rows if r.get('lethal') and r.get('player') and r['lethal'][lane_of(r['player'][0])]]
    print('\n-- кадров с предупреждением «смерть на дорожке»: %d' % len(leth))
    bm = [r for r in rows if r.get('bookmark')]
    if bm:
        print('\n-- отметки F8:')
        for r in bm:
            print('  %6.1f c  ОЗ %s  дорожки %s  босс %s' % (r['t'] - t0, r.get('hp'), r.get('lanes'), r.get('boss')))


if __name__ == '__main__':
    main()
