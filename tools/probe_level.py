"""One-shot probe of a live KORRIDOR level (read-only): enemies, player, gates, camera, clickables.

python tools/probe_level.py   -> prints a summary, writes logs/probe_<time>.json
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import live as L  # noqa: E402
import overlay as O  # noqa: E402
import unitynative as U  # noqa: E402


def main():
    sys.stdout.reconfigure(encoding='utf-8')
    lv = L.Live()
    st = lv.read()
    g = lv.g
    out = dict(state={k: v for k, v in st.items() if k != 'items'})
    nat = U.Native(g)
    om = lv.singleton('OpponentsManager')
    ops = [p for p in g.list_ptrs(g.ptr(om, 'OpponentsManager', 'activeOpponents')) if p]
    lay = None
    for p in ops:
        lay = nat.discover(p)
        if lay:
            break
    pm = lv.singleton('PlayerMovement')
    if not lay and pm:
        lay = nat.discover(pm)
    out['layout'] = lay
    print('native layout:', lay)
    enemies = []
    for p in ops:
        g.learn(p)
        h = g.ptr(p, 'OpponentBehavior', 'health')
        if h:
            g.learn(h)
        pool = g.ptr(p, 'OpponentBehavior', 'pool')
        cfg = g.ptr(pool, 'OpponentPool', 'config') if pool else 0
        if cfg:
            g.learn(cfg)
        e = dict(cls=g.learn(p), name=g.mstr(g.ptr(cfg, 'OpponentConfig', 'opponentName')) if cfg else None,
                 slot=g.num(p, 'OpponentBehavior', 'slotID'), seg=g.num(p, 'OpponentBehavior', 'segmentID'),
                 inc=g.num(p, 'OpponentBehavior', 'incrementID'), dead=g.num(p, 'OpponentBehavior', 'dead', 'b'),
                 hp=g.num(h, 'OpponentHealth', 'hp', 'f') if h else None,
                 maxhp=g.num(h, 'OpponentHealth', 'maxHp', 'f') if h else None,
                 pos=nat.position(p) if lay else None)
        enemies.append(e)
    out['enemies'] = enemies
    print('enemies:', len(enemies))
    for e in enemies[:15]:
        print('  %-16s slot %s seg %s inc %s hp %s/%s pos %s' % (e['name'], e['slot'], e['seg'], e['inc'], e['hp'],
                                                                 e['maxhp'], e['pos'] and tuple(round(c, 2) for c in e['pos'])))
    if pm:
        g.learn(pm)
        out['player'] = dict(pos=nat.position(pm) if lay else None,
                             fields={k: v[0] for k, v in g.fields('PlayerMovement').items()})
        sp = g.ptr(pm, 'PlayerMovement', 'slotPoses')
        out['player']['slotPoses_class'] = g.learn(sp) if sp else None
        print('player pos', out['player']['pos'])
    cm = lv.singleton('CameraMovement')
    if cm:
        cam = g.ptr(cm, 'CameraMovement', 'camera')
        mode = g.ptr(cm, 'CameraMovement', 'currentMode')
        if mode:
            g.learn(mode)
        tr = nat.transform_of(cam) if lay and cam else 0
        w = nat.world(tr) if tr else None
        out['camera'] = dict(pos=w and w[0], rot=w and w[1],
                             mode_fov=g.num(mode, 'CameraMode', 'fov', 'f') if mode else None)
        print('camera', out['camera'])
    lm = lv.singleton('LevelManager')
    gates = []
    if lm:
        for p in g.list_ptrs(g.ptr(lm, 'LevelManager', 'activeSegmentGates')):
            if p:
                g.learn(p)
                gates.append(dict(left=g.mstr(g.ptr(p, 'SegmentGate', 'leftItemID')),
                                  right=g.mstr(g.ptr(p, 'SegmentGate', 'rightItemID')),
                                  seg=g.num(p, 'SegmentGate', 'segment'), pos=nat.position(p) if lay else None))
    out['gates'] = gates
    print('gates', gates[:4])
    out['game_rect'] = O.game_rect()
    path = os.path.join(L.M.ROOT, 'logs', time.strftime('probe_%Y%m%d_%H%M%S.json'))
    json.dump(out, open(path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1, default=str)
    print('saved', path)


if __name__ == '__main__':
    main()
