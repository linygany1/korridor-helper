"""Live game state for KORRIDOR, read-only.

python tools/live.py           print state once
python tools/live.py --watch   log every change to logs/live_YYYYmmdd_HHMMSS.jsonl (Ctrl+C to stop)
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import memreader as M  # noqa: E402

GAME_STATES = {0: 'play', 1: 'boss', 2: 'pause', 3: 'defeat', 4: 'cinematic', 5: 'choosePermanentRune',
               6: 'win', 7: 'forgive'}


class Live:
    def __init__(self):
        self.g = None
        self.last_scan = 0

    def attach(self):
        if self.g is None:
            self.g = M.Game()
        return self.g

    def singleton(self, cls):
        g = self.g
        if time.time() - self.last_scan > 3 and cls not in g.klasses:
            g.find_klasses()
            self.last_scan = time.time()
        obj = g.q(g.static(cls, 'I')) if g.klass(cls) else 0
        if obj and not g.q(obj + 0x10):
            return 0                 # static still points to an object of an unloaded scene (no native object)
        if obj:
            g.learn(obj)
        return obj

    def read(self):
        g = self.attach()
        st = dict(t=round(time.time(), 2))
        sf = g.q(g.static('Data', 'saveFile'))
        if sf:
            g.learn(sf)
            st['teeth'] = g.num(sf, 'SaveFile', 'teeth')
            gs = g.ptr(sf, 'SaveFile', 'currentGameSave')
            if gs:
                g.learn(gs)
                st.update(started=bool(g.num(gs, 'GameSave', 'started', 'b')),
                          level=g.num(gs, 'GameSave', 'currentLevel'), stage=g.num(gs, 'GameSave', 'currentStage'),
                          hp=round(g.num(gs, 'GameSave', 'hp', 'f') or 0, 1),
                          gold=round(g.num(gs, 'GameSave', 'gold', 'f') or 0, 1),
                          marks=g.num(gs, 'GameSave', 'marks'), rerolls=g.num(gs, 'GameSave', 'rerolls'),
                          items=g.list_str(g.ptr(gs, 'GameSave', 'itemIDs')))
        mm = self.singleton('MainManager')
        st['in_level'] = bool(mm)
        if mm:
            gsv = g.num(mm, 'MainManager', 'gameState')
            st['state'] = GAME_STATES.get(gsv, gsv)
            st['segment'] = g.num(mm, 'MainManager', 'currentSegment')
            st['distance'] = round(g.num(mm, 'MainManager', 'distanceTraveled', 'f') or 0, 1)
            st['boss'] = bool(g.ptr(mm, 'MainManager', 'currentBoss'))
        cm = self.singleton('CatacombsManager')
        if cm:            # the room you stand in: GameObject name of the current interaction manager
            cur = g.ptr(cm, 'CatacombsManager', 'currentInteractionManager')
            nat = g.q(cur + 0x10) if cur else 0
            go = g.q(nat + 0x20) if nat else 0
            st['room'] = g.cstr(g.q(go + 0x50), 80) if go else None
        lm = self.singleton('LevelManager')
        if lm:
            gates = []
            for p in g.list_ptrs(g.ptr(lm, 'LevelManager', 'activeSegmentGates')):
                if not p:
                    continue
                g.learn(p)
                gates.append(dict(left=g.mstr(g.ptr(p, 'SegmentGate', 'leftItemID')),
                                  right=g.mstr(g.ptr(p, 'SegmentGate', 'rightItemID')),
                                  type=g.num(p, 'SegmentGate', 'type'),
                                  entered=bool(g.num(p, 'SegmentGate', 'entered', 'b')),
                                  segment=g.num(p, 'SegmentGate', 'segment')))
            st['gates'] = gates
            st['rolled_runes'] = g.list_str(g.ptr(lm, 'LevelManager', 'currentRolledRunes'))
        rc = self.singleton('PermanentRuneChoiceManager')
        if rc:
            st['rune_choice'] = dict(items=g.list_str(g.ptr(rc, 'PermanentRuneChoiceManager', 'itemIDs')),
                                     can_choose=bool(g.num(rc, 'PermanentRuneChoiceManager', 'canChoose', 'b')),
                                     picked=bool(g.num(rc, 'PermanentRuneChoiceManager', 'picked', 'b')))
        return st


def main():
    lv = Live()
    if '--watch' not in sys.argv:
        print(json.dumps(lv.read(), ensure_ascii=False, indent=1))
        print('field types:', {k: v for k, v in lv.g.fields('SegmentGate').items()} if lv.g.klass('SegmentGate') else '')
        return
    os.makedirs(os.path.join(M.ROOT, 'logs'), exist_ok=True)
    path = os.path.join(M.ROOT, 'logs', time.strftime('live_%Y%m%d_%H%M%S.jsonl'))
    last = None
    print('logging to', path)
    with open(path, 'a', encoding='utf-8') as f:
        while True:
            try:
                st = lv.read()
            except Exception as ex:  # game closed / restarting
                st = dict(t=round(time.time(), 2), error=str(ex))
                lv.g = None
                time.sleep(2)
            key = {k: v for k, v in st.items() if k not in ('t', 'distance', 'hp', 'gold')}
            if key != last:
                f.write(json.dumps(st, ensure_ascii=False) + '\n')
                f.flush()
                last = key
            time.sleep(0.3)


if __name__ == '__main__':
    main()
