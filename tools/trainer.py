"""Boss / level trainer: replays recordings (recordings/<time>/) without touching the game.

Top-down corridor view of every recorded frame, the advice recomputed with the CURRENT logic (sim.py, boss lanes),
HP timeline with losses and F8 marks, and the real screenshot of the same moment.

python tools/trainer.py            (or trainer.bat)
"""
import glob
import gzip
import json
import os
import sys
import tkinter as tk
from tkinter import ttk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boss as BS  # noqa: E402
import builder as B  # noqa: E402
import sim as SIM  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LANES = SIM.LANE_X
BG, FG, DIM, GREEN, RED, YEL, CYAN, GOLD = '#16161a', '#e6e6e6', '#8a8a94', '#7bd88f', '#ff5c5c', '#ffcc66', '#7fe3ff', '#ffd84a'
BOSS_CONFIG = {'Philip the Fair': 'BossPatternConfig_Philip', 'Hugh of Semur': 'BossPatternConfig_Hugh',
               'Bernard of Clairvaux': 'BossPatternConfig_Bernard', 'Philip and Joan': 'BossPatternConfig_PhilipAndJoan',
               'Simon and Amaury': 'BossPatternConfig_SimonAndAmaury_2', 'Sloth': 'BossPatternConfig_Sloth_New'}
ABILITY_RU = {'philipstrike_left': 'булава слева', 'philipstrike_center': 'булава по центру',
              'philipstrike_right': 'булава справа', 'simonStrike': 'удар Симона', 'simonFire': 'огонь Симона',
              'joanVomit': 'рвота Жанны', 'hughCloseWalls': 'стены Гуго', 'slothBlackHole': 'чёрная дыра'}
Z_AHEAD, Z_BEHIND = 16.0, 2.0


def load(path):
    rows = []
    try:
        with gzip.open(os.path.join(path, 'frames.jsonl.gz'), 'rt', encoding='utf-8') as f:
            for line in f:
                rows.append(json.loads(line))
    except (EOFError, OSError):
        pass                      # an unfinished file: keep what was flushed
    return [r for r in rows if r.get('player')]


def danger_lanes(boss, patterns):
    """{lane: seconds} for the next real attack (same rules as the overlay)."""
    if not boss:
        return {}
    out = {}
    eta = boss.get('eta', 99)
    phase = boss.get('phase', 0)
    lst = (patterns or {}).get(('patterns', 'patterns_phase2', 'patterns_phase3')[max(0, min(phase, 2))], [])
    if lst and boss.get('next') is not None:
        # the whole predicted sequence (same as the overlay): pattern order and delays from the config
        at, idx = eta, boss['next']
        for j in range(min(len(lst), 12)):
            p = lst[(idx + j) % len(lst)]
            if at > 6.0:
                break
            pat = dict(ability=p['bossAbility'], slots=p['slots'])
            for k, s in enumerate(BS.attack_lanes(pat)):
                tt = at + (k * p['delayBetweenSlots'] if p['slots'] else 0.0)
                out[s] = min(out.get(s, 99), tt)
            at += max(0.0, p['delayBeforeNextWave'])
    run = boss.get('running')
    if run and patterns:
        phase = boss.get('phase', 0)
        lst = patterns.get(('patterns', 'patterns_phase2', 'patterns_phase3')[max(0, min(phase, 2))], [])
        if 0 <= run[0] < len(lst):
            pat = lst[run[0]]
            if pat['bossAbility'] != 'none':
                el = run[1]
                for i, s in enumerate(pat['slots']):
                    for k in range(max(1, pat['launchAmount'])):
                        at = i * pat['delayBetweenSlots'] + k * pat['delayBetweenLaunchOnSameSlot'] - el
                        if -0.2 <= at <= 2.5 and 0 <= s < 6:
                            out[s] = min(out.get(s, 99), max(0.0, at))
    return out


class Trainer:
    def __init__(self, root):
        self.root = root
        self.cat = B.Catalog()
        self.extra = json.load(open(os.path.join(ROOT, 'data', 'opponent_extra.json'), encoding='utf-8'))
        cat_raw = json.load(open(os.path.join(ROOT, 'data', 'catalog.json'), encoding='utf-8'))
        self.boss_patterns = {b['asset']: b for b in cat_raw['bossPatterns']}
        self.rows, self.i, self.playing, self.speed = [], 0, False, 1.0
        self.hold, self.advice = {}, {}
        self.shots = []
        self.photo = None
        root.title('KORRIDOR: тренажёр по записям')
        root.configure(bg=BG)
        root.geometry('1500x900')
        left = tk.Frame(root, bg=BG)
        left.pack(side='left', fill='y')
        tk.Label(left, text='Записи (★ = есть босс)', bg=BG, fg=FG).pack(anchor='w', padx=6, pady=4)
        self.lst = tk.Listbox(left, width=34, bg='#1e1e24', fg=FG, selectbackground='#3a3a48')
        self.lst.pack(fill='y', expand=True, padx=6)
        self.lst.bind('<<ListboxSelect>>', self.pick)
        self.dirs = []
        for d in sorted(glob.glob(os.path.join(ROOT, 'recordings', '*')), reverse=True):
            rows = load(d)
            if len(rows) < 20:
                continue
            boss = sum(1 for r in rows if r.get('state') == 'boss')
            dur = rows[-1]['t'] - rows[0]['t']
            self.dirs.append(d)
            self.lst.insert('end', '%s %s  %4.0f с%s' % ('★' if boss else ' ', os.path.basename(d), dur,
                                                         '  босс %d с' % (boss / 8) if boss else ''))
        mid = tk.Frame(root, bg=BG)
        mid.pack(side='left', fill='both', expand=True)
        self.cv = tk.Canvas(mid, bg='#101014', highlightthickness=0, width=560, height=700)
        self.cv.pack(fill='both', expand=True, padx=6, pady=6)
        self.info = tk.Label(mid, text='', bg=BG, fg=FG, justify='left', anchor='w', font=('Consolas', 10))
        self.info.pack(fill='x', padx=6)
        right = tk.Frame(root, bg=BG)
        right.pack(side='left', fill='both')
        self.shot = tk.Label(right, bg=BG)
        self.shot.pack(padx=6, pady=6)
        self.shot_t = tk.Label(right, text='', bg=BG, fg=DIM)
        self.shot_t.pack()
        bot = tk.Frame(root, bg=BG)
        bot.place(relx=0, rely=1.0, anchor='sw', relwidth=1.0, height=110)
        self.tl = tk.Canvas(bot, bg='#1e1e24', height=60, highlightthickness=0)
        self.tl.pack(fill='x', padx=6, pady=(4, 2))
        self.tl.bind('<Button-1>', self.seek)
        self.tl.bind('<B1-Motion>', self.seek)
        ctr = tk.Frame(bot, bg=BG)
        ctr.pack(fill='x', padx=6)
        for txt, cmd in (('⏮ −5с', lambda: self.jump(-5)), ('◀ кадр', lambda: self.step(-1)),
                         ('▶ / ⏸', self.toggle), ('кадр ▶', lambda: self.step(1)), ('+5с ⏭', lambda: self.jump(5)),
                         ('к потере ОЗ ▶', self.next_drop), ('к боссу ▶', self.to_boss)):
            tk.Button(ctr, text=txt, command=cmd, bg='#2a2a32', fg=FG, relief='flat', padx=8).pack(side='left', padx=2)
        tk.Label(ctr, text='скорость', bg=BG, fg=DIM).pack(side='left', padx=(16, 2))
        self.spd = tk.StringVar(value='1×')
        ttk.Combobox(ctr, textvariable=self.spd, values=['0.25×', '0.5×', '1×', '2×'], width=6,
                     state='readonly').pack(side='left')
        root.bind('<space>', lambda e: self.toggle())
        root.bind('<Left>', lambda e: self.step(-1))
        root.bind('<Right>', lambda e: self.step(1))
        if self.dirs:
            self.lst.selection_set(0)
            self.pick()
        self.tick()

    # ------------------------------------------------------------ data
    def pick(self, _e=None):
        sel = self.lst.curselection()
        if not sel:
            return
        d = self.dirs[sel[0]]
        self.rows = load(d)
        self.shots = sorted((float(os.path.basename(p)[5:].split('_')[0].replace('.jpg', '')), p)
                            for p in glob.glob(os.path.join(d, 'shot_*.jpg')))
        self.i, self.hold, self.advice = 0, {}, {}
        boss_names = [e[0] for r in self.rows for e in r.get('enemies', []) if e[0] in BOSS_CONFIG]
        self.patterns = self.boss_patterns.get(BOSS_CONFIG.get(boss_names[0])) if boss_names else None
        self.draw_timeline()
        self.render()

    def enemies(self, r):
        out = []
        for k, e in enumerate(r.get('enemies', [])):
            x = self.extra.get(e[0], {})
            size, money = x.get('size', 1), x.get('money', 0)
            pri = e[0].startswith('Priest')
            out.append(dict(ptr=(e[0], k), name=e[0], pos=(e[1], 0, e[2]), hp=e[3], maxhp=e[4], slot=e[5], vz=e[6],
                            boss=e[0] in BOSS_CONFIG, size=size if 0 < size < 6 else 1,
                            money=money if 0 <= money < 1e4 else 0, troll=e[0].startswith('Troll'),
                            item='gem_damage' if pri else None,
                            value=21.5 if pri else {'GoldenImp': 3.0, 'MarkImp': 3.0}.get(e[0], 0.15),
                            urgent=SIM.URGENT.get(e[0])))
        return out

    def stats(self, r):
        s = r.get('stats') or {}
        st = B.stats(self.cat, [], dict(stage=r.get('stage') or 0))
        st['damage'], st['rate'], st['shots'] = s.get('dmg', st['damage']), s.get('rate', st['rate']), s.get('shots', 1)
        st['armor'] = s.get('armor', st['armor'])
        st['S']['pierce'] = s.get('pierce', 0)
        st['hp'] = max(st['hp'], r.get('hp') or 0)
        return st

    def compute(self, idx):
        """Advice for frame idx with the current logic (with hysteresis replayed from the start of the run)."""
        if idx in self.advice:
            return self.advice[idx]
        start = max([k for k in self.advice if k < idx], default=-1)
        if start < idx - 400:
            start, self.hold = idx - 1, {}
        for k in range(start + 1, idx + 1):
            r = self.rows[k]
            en = self.enemies(r)
            hz = [dict(kind='strike', x0=LANES[s] - 0.6, x1=LANES[s] + 0.6, z0=r['player'][2] - 2,
                       z1=r['player'][2] + 2, at=max(0.05, at), damage=r.get('hp') or 1000, label='босс')
                  for s, at in danger_lanes(r.get('boss'), self.patterns).items()]
            best, res = SIM.choose_spot(en, hz, self.stats(r), self.cat.settings, r.get('hp') or 1000,
                                        r['player'][0], r['player'][2])
            best = SIM.stabilize(self.hold, best, res, r['t'])
            here = min((q for q in res if not q.get('back')), key=lambda q: abs(q['x'] - r['player'][0]))
            self.advice[k] = (best, here)
        return self.advice[idx]

    # ------------------------------------------------------------ drawing
    def X(self, x):
        w = self.cv.winfo_width() or 560
        return w / 2 + x / 3.6 * (w / 2 - 20)

    def Z(self, dz):
        h = self.cv.winfo_height() or 700
        return h - 40 - (dz + Z_BEHIND) / (Z_AHEAD + Z_BEHIND) * (h - 60)

    def render(self):
        if not self.rows:
            return
        r = self.rows[self.i]
        cv = self.cv
        cv.delete('all')
        px, pz = r['player'][0], r['player'][2]
        danger = danger_lanes(r.get('boss'), self.patterns)
        for k, lx in enumerate(LANES):
            x0, x1 = self.X(lx - 0.55), self.X(lx + 0.55)
            col = '#3a1414' if k in danger else '#18181e'
            cv.create_rectangle(x0, self.Z(Z_AHEAD), x1, self.Z(-Z_BEHIND), fill=col, outline='#26262e')
            if k in danger:
                cv.create_text((x0 + x1) / 2, self.Z(3), text='%.1f' % danger[k], fill=RED, font=('Segoe UI', 18, 'bold'))
        cv.create_line(self.X(-3.6), self.Z(SIM.CONTACT_FRONT), self.X(3.6), self.Z(SIM.CONTACT_FRONT),
                       fill='#333340', dash=(4, 4))
        for e in self.enemies(r):
            dz = e['pos'][2] - pz
            if not -Z_BEHIND <= dz <= Z_AHEAD:
                continue
            half = SIM.ENEMY_HALF * e['size']
            key = SIM.is_key(e)
            big = e['hp'] - self.stats(r)['armor'] >= 0.5 * (r.get('hp') or 1000)
            col = GOLD if key else (RED if big else ('#a070ff' if e['boss'] else DIM))
            cv.create_rectangle(self.X(e['pos'][0] - half), self.Z(dz + 0.35), self.X(e['pos'][0] + half),
                                self.Z(dz - 0.35), outline=col, width=2 if key or big else 1)
            if key or big or e['boss']:
                cv.create_text(self.X(e['pos'][0]), self.Z(dz + 0.6), fill=col, font=('Segoe UI', 8),
                               text='%s %d' % (e['name'].replace('Imp_', '').replace('Philip ', '')[:10], e['hp']))
        best, here = self.compute(self.i)
        for x, col, w in ((best['x'], GREEN, 3),) + (((best['back'][1], GREEN, 1),) if best.get('back') else ()):
            cv.create_rectangle(self.X(x - 0.45), self.Z(0.6), self.X(x + 0.45), self.Z(-0.2), outline=col, width=w)
        cv.create_oval(self.X(px) - 9, self.Z(0) - 9, self.X(px) + 9, self.Z(0) + 9, fill=CYAN, outline='')
        b = r.get('boss') or {}
        t0 = self.rows[0]['t']
        self.info.config(text=('🛡 БЕССМЕРТИЕ (урон не проходит)  ' if r.get('inv') else '') +
                         't %6.1f с   %-6s   ОЗ %5s   броня %s\nсовет: x %.2f %s  %s\nбосс: %s через %s с' % (
            r['t'] - t0, r.get('state'), r.get('hp'), (r.get('stats') or {}).get('armor'),
            best['x'], ('→ потом %.2f' % best['back'][1]) if best.get('back') else '',
            ('⚠ ЗДЕСЬ СМЕРТЬ ' if here['lethal'] else '') + SIM.explain(best, here),
            ABILITY_RU.get(b.get('ability'), b.get('ability') or '—'), b.get('eta', '—')))
        self.show_shot(r['t'])
        self.draw_cursor()

    def show_shot(self, t):
        if not self.shots:
            return
        ts, path = min(self.shots, key=lambda s: abs(s[0] - t))
        if getattr(self, 'shot_path', None) == path:
            return
        self.shot_path = path
        try:
            from PIL import Image, ImageTk
            img = Image.open(path)
            img = img.resize((480, int(img.height * 480 / img.width)))
            self.photo = ImageTk.PhotoImage(img)
            self.shot.config(image=self.photo)
            self.shot_t.config(text='скриншот игры (%.1f с от кадра)%s' % (ts - t, '  F8' if '_F8' in path else ''))
        except Exception as ex:
            self.shot_t.config(text='скриншот: %s' % ex)

    def draw_timeline(self):
        tl = self.tl
        tl.delete('all')
        if not self.rows:
            return
        w = tl.winfo_width() or 1400
        n = len(self.rows)
        hp_max = max((r.get('hp') or 0) for r in self.rows) or 1
        pts = []
        for k, r in enumerate(self.rows):
            x = 4 + k / max(n - 1, 1) * (w - 8)
            pts += [x, 56 - (r.get('hp') or 0) / hp_max * 50]
            if r.get('state') == 'boss':
                tl.create_line(x, 0, x, 6, fill='#a070ff')
            if r.get('bookmark'):
                tl.create_line(x, 0, x, 60, fill=YEL)
            if k and (self.rows[k - 1].get('hp') or 0) - (r.get('hp') or 0) > 30:
                tl.create_line(x, 40, x, 60, fill=RED, width=2)
        if len(pts) >= 4:
            tl.create_line(*pts, fill=GREEN)

    def draw_cursor(self):
        self.tl.delete('cur')
        w = self.tl.winfo_width() or 1400
        x = 4 + self.i / max(len(self.rows) - 1, 1) * (w - 8)
        self.tl.create_line(x, 0, x, 60, fill=FG, tags='cur')

    # ------------------------------------------------------------ controls
    def seek(self, e):
        if self.rows:
            w = self.tl.winfo_width() or 1400
            self.i = int(max(0, min(1, (e.x - 4) / (w - 8))) * (len(self.rows) - 1))
            self.render()

    def step(self, d):
        if self.rows:
            self.i = max(0, min(len(self.rows) - 1, self.i + d))
            self.render()

    def jump(self, sec):
        if self.rows:
            t = self.rows[self.i]['t'] + sec
            self.i = min(range(len(self.rows)), key=lambda k: abs(self.rows[k]['t'] - t))
            self.render()

    def next_drop(self):
        for k in range(self.i + 1, len(self.rows)):
            if (self.rows[k - 1].get('hp') or 0) - (self.rows[k].get('hp') or 0) > 30:
                self.i = max(0, k - 15)              # 1.5 s before the hit
                self.render()
                return

    def to_boss(self):
        for k in range(self.i + 1, len(self.rows)):
            if self.rows[k].get('state') == 'boss':
                self.i = k
                self.render()
                return

    def toggle(self):
        self.playing = not self.playing

    def tick(self):
        if self.playing and self.rows and self.i < len(self.rows) - 1:
            self.i += 1
            self.render()
            dt = (self.rows[self.i]['t'] - self.rows[self.i - 1]['t']) if self.i else 0.1
            spd = float(self.spd.get().rstrip('×'))
            self.root.after(max(10, int(dt / spd * 1000)), self.tick)
        else:
            self.root.after(100, self.tick)


def main():
    root = tk.Tk()
    Trainer(root)
    root.mainloop()


if __name__ == '__main__':
    main()
