"""Read-only check of the hazard reader on the RUNNING game, without playing to a fire.

Takes one live FX object from every FXManager pool (pooled = real game objects with real settings) and runs
esp.fx_hazards on them: sizes, timings and damage per stage must match the game's pool data.
Usage (game running, any screen): python tools/dev/fx_check.py [stage]
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
import memreader as M  # noqa: E402
import unitynative as U  # noqa: E402
import esp  # noqa: E402


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    stage = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    g = M.Game()
    g.find_klasses()
    if not g.klass('FXManager'):
        print('FXManager not found: start a run once (the class initialises in a level)')
        return
    nat = U.Native(g)
    data, n = g.array(g.q(g.static('FXManager', 'fxPools')))
    fxs = []
    for i in range(n):
        pool = g.q(data + 8 * i)
        g.learn(pool)
        fxs += g.list_ptrs(g.ptr(pool, 'FXPool', 'allFXs'))[:1]
    for f in fxs:
        if nat.discover(f):
            break
    active = g.list_ptrs(g.q(g.static('FXManager', 'activeFXs')))
    print('pools %d, active FX now %d' % (n, len(active)))
    for h in esp.fx_hazards(g, nat, fxs, 0.0, stage):
        print('%-34s %-6s %-14s half %.2f  %s' % (h['fx'], h['kind'], h['label'], (h['x1'] - h['x0']) / 2,
              {k: round(h[k], 2) for k in ('dps', 'start', 'end', 'at', 'damage') if k in h}))


if __name__ == '__main__':
    main()
