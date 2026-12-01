"""Gameplay recorder (read-only): frames from memory + small screenshots, for offline analysis.

Records automatically while a level is played. F8 adds a bookmark ("something looked wrong here").
Output: recordings/<time>/frames.jsonl.gz + shot_<sec>.jpg
"""
import ctypes
import gzip
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import ROOT  # noqa: E402
VK_F8 = 0x77


class Recorder:
    def __init__(self, fps=10, shot_every=1.0, shot_width=640):
        self.fps, self.shot_every, self.shot_width = fps, shot_every, shot_width
        self.dir = None
        self.f = None
        self.t_frame = 0
        self.t_shot = 0
        self.f8_down = False
        self.bookmarks = 0
        self.frames = 0

    def start(self):
        self.dir = os.path.join(ROOT, 'recordings', time.strftime('%Y%m%d_%H%M%S'))
        os.makedirs(self.dir, exist_ok=True)
        self.f = gzip.open(os.path.join(self.dir, 'frames.jsonl.gz'), 'at', encoding='utf-8')
        self.frames = 0

    def stop(self):
        if self.f:
            self.f.close()
        self.f = None

    @property
    def active(self):
        return self.f is not None

    def poll_bookmark(self):
        down = bool(ctypes.windll.user32.GetAsyncKeyState(VK_F8) & 0x8000)
        hit = down and not self.f8_down
        self.f8_down = down
        return hit

    def frame(self, state, fr, lanes, boss, st, rect, extra=None):
        """Called every overlay tick; writes at most `fps` frames per second."""
        now = time.time()
        bookmark = self.poll_bookmark()
        if not self.f:
            return
        if now - self.t_frame < 1.0 / self.fps and not bookmark:
            return
        self.t_frame = now
        rec = dict(t=round(now, 3), state=state.get('state'), stage=state.get('stage'), seg=state.get('segment'),
                   hp=state.get('hp'), gold=state.get('gold'), marks=state.get('marks'),
                   items=len(state.get('items') or []))
        if extra:
            rec.update(extra)
        if bookmark:
            rec['bookmark'] = True
            self.bookmarks += 1
        if fr:
            rec['cam'] = [list(map(lambda v: round(v, 4), fr['cam'][0])), list(map(lambda v: round(v, 5), fr['cam'][1]))]
            rec['fov'] = round(fr['fov'], 2)
            rec['player'] = [round(v, 3) for v in fr['player']]
            rec['enemies'] = [[e['name'], round(e['pos'][0], 2), round(e['pos'][2], 2), round(e['hp']),
                               round(e['maxhp']), e['slot'], None if e['vz'] is None else round(e['vz'], 2)]
                              for e in fr['enemies']]
        if lanes:
            rec['lanes'] = [round(l['loss']) for l in lanes]
            rec['lethal'] = [int(l['lethal']) for l in lanes]
        if fr and fr.get('gates'):
            rec['gates'] = [[g_['left'], g_['right'], g_['seg'], g_['pos'] and round(g_['pos'][2], 1)] for g_ in fr['gates']]
        if st:
            rec['stats'] = dict(dmg=st['damage'], rate=round(st['rate'], 2), shots=st['shots'], armor=st['armor'],
                                pierce=st['S'].get('pierce', 0))
        if boss:
            rec['boss'] = dict(next=boss['next']['i'], ability=boss['next']['ability'],
                               slots=boss['next']['slots'], eta=round(boss['eta'], 2), phase=boss['phase'],
                               valid=boss['valid'], t=round(boss['t'], 2), delay=round(boss['delay'], 2),
                               running=boss['running'] and [boss['running'][0]['i'], round(boss['running'][1], 2)])
        self.f.write(json.dumps(rec, ensure_ascii=False) + '\n')
        self.frames += 1
        if self.frames % 20 == 0 or bookmark:
            self.f.flush()           # sync-flush the gzip stream: nothing is lost if the helper is closed
        if rect and (now - self.t_shot >= self.shot_every or bookmark):
            self.t_shot = now
            try:
                from PIL import ImageGrab
                x, y, w, h = rect
                img = ImageGrab.grab((x, y, x + w, y + h))
                img = img.resize((self.shot_width, int(h * self.shot_width / w)))
                img.save(os.path.join(self.dir, 'shot_%.1f%s.jpg' % (now, '_F8' if bookmark else '')), quality=70)
            except Exception:
                pass
