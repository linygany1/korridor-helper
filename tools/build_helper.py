"""KORRIDOR build helper window. Read-only: reads game memory (gates, rune choice, items) and SaveFile.data.
Never writes to the game.

Run:  python build_helper.py          (watch the real save file)
      python build_helper.py --demo   (sample build, for testing without the game)
"""
import json
import os
import sys
import threading
import time
import tkinter as tk
from collections import Counter
from tkinter import ttk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from i18n import T as _T  # noqa: E402


def _add_user_site():
    """Packages installed with `pip install --user` (capstone) live in %APPDATA%/Python/PythonXY/site-packages.
    A launch from the .bat / Explorer does not always have that folder on sys.path: add it explicitly."""
    import site
    ver = 'Python%d%d' % sys.version_info[:2]
    cands = []
    try:
        cands.append(site.getusersitepackages())
    except Exception:
        pass
    for base in (os.environ.get('APPDATA'),
                 os.path.join(os.environ.get('USERPROFILE') or os.path.expanduser('~'), 'AppData', 'Roaming')):
        if base:
            cands.append(os.path.join(base, 'Python', ver, 'site-packages'))
    for p in cands:
        if p and os.path.isdir(p) and p not in sys.path:
            site.addsitedir(p)


_add_user_site()
import builder as B  # noqa: E402
import runlog as RL  # noqa: E402
try:
    import live as L  # noqa: E402  (needs pymem; without it the helper works from the save file only)
except Exception:  # pragma: no cover
    L = None

BG, FG, DIM, GOOD, BAD, ACC = '#16161a', '#e6e6e6', '#8a8a94', '#7bd88f', '#ff6b6b', '#ffcc66'
TYPE_RU = {'rune': _T('Руны'), 'trinket': _T('Тринкеты'), 'gem': _T('Камни')}

DEMO_IDS = (['rune_strength', 'rune_burst', 'rune_sidecannons'] + ['gem_damage'] * 8 + ['gem_reload'] * 10
            + ['gem_armor'] * 3 + ['trinket_armordamage'])
DEMO_CTX = dict(gold=4200, marks=12, level=2, stage=2, started=True, visited=['CatacombScene_Rome'])


CFG_PATH = os.path.join(B.ROOT, 'config', 'overlay.json')
STARTUP_NOTICE = []          # [text, 'bad'|'warn'] from the self-check after a game update
# (key, checkbox text, hint). Defaults live in esp.DEFAULT_OPTS.
SETTINGS = [
    (_T('Коридор'), [
        ('advice', _T('Совет, где стоять'), _T('зелёная рамка, «уйди», пояснение')),
        ('between', _T('Вставать между линиями'), _T('выкл: советует только центры шести линий')),
        ('targets', _T('Ключевые цели'), _T('рамки жрецов, золотых импов и импов метки')),
        ('rays', _T('Лучи к целям'), _T('линия от героя и номер линии цели')),
        ('lanes', _T('Линии и где стою'), _T('разметка шести линий, ваша линия, кольцо под героем')),
        ('hazards', _T('Опасности'), _T('огонь на полу, стрелы, взрыв тролля')),
        ('gates', _T('Советы на воротах'), ''),
        ('nextrunes', _T('Следующие руны'), _T('названия и картинки рун ближайших рунных ворот, как только игра их выбрала')),
        ('epiphany', _T('Прозрение'), _T('сколько ещё длится ускорение')),
        ('detail', _T('Подробный режим'), _T('всё сразу: что убивать телом, цена линий')),
    ]),
    (_T('Боссы'), [
        ('boss', _T('Атаки боссов'), _T('где ударит, отсчёт, кто выйдет')),
        ('bossdps', _T('Бить босса'), _T('совет ищет место, откуда пули попадают в босса, но не ценой большого урона')),
    ]),
    (_T('Катакомбы'), [
        ('shop', _T('Магазин'), _T('оценки товаров, наперстки, какой камень отдать')),
        ('runes', _T('Выбор и бан рун'), _T('ситуативно, по умолчанию выключено')),
        ('route', _T('Маршрут по катакомбам'), _T('куда ведут двери, нужные ключи, тратить или копить на следующий магазин')),
        ('story', _T('Путь прохождения'), _T('Клюни → Инаб → Тулуза → Ананьи → Марсель: какой уровень следующий и дорога к нему; в конце — свитки на полки в Неаполе')),
        ('secrets', _T('Секреты и клады'), _T('поиск тайников в комнате, список кладов')),
    ]),
    (_T('Запись'), [
        ('record', _T('Записывать уровни'), _T('recordings/: кадры и снимки экрана для разбора')),
        ('journal', _T('Журнал забегов'), 'runs/journal.json'),
    ]),
    (_T('Обновления'), [
        ('update', _T('Проверять обновления при запуске'), _T('спрашивает GitHub, есть ли новая версия')),
    ]),
]
try:
    from esp import DEFAULT_OPTS as E_DEFAULTS
except Exception:  # pragma: no cover
    E_DEFAULTS = {'detail': False, 'record': False}


def enemy_label(n):
    """The game's internal enemy name with its family in the interface language."""
    for pre, fam in ENEMY_FAMILY:
        if n == pre or n.startswith(pre + '_'):
            return '%s  (%s)' % (n, fam)
    return n


ENEMY_FAMILY = [('GoldenImp', _T('золотой имп')), ('MarkImp', _T('имп метки')), ('Imp_Mercenary', _T('наёмник')),
                ('Imp', _T('имп')), ('Priest', _T('жрец')), ('Grunt', _T('громила')), ('Troll', _T('тролль')),
                ('Centaur', _T('кентавр')), ('Gargoyle', _T('горгулья')), ('Flea', _T('блоха')),
                ('Sloth', _T('ленивец')), ('Abomination', _T('мерзость')), ('Undertaker', _T('гробовщик')),
                ('Pot', _T('горшок')), ('Wheelbarrow', _T('тачка'))]
_BOSSISH = ('Bernard', 'Hugh', 'Philip', 'Simon', 'Gatekeeper', 'Cluny', 'RollingJoan', 'Imp_Joan', 'Imp_Amaury')
ENEMY_GROUPS = [
    (_T('Ключевые цели'), _T('золото, лечение и камни жрецов'),
     lambda n: n in ('GoldenImp', 'MarkImp') or n.startswith('Priest')),
    (_T('Опасные'), _T('бьют сильно или с разгона'),
     lambda n: n in ('Centaur', 'Grunt_FireCharge', 'Grunt_Lance', 'Gargoyle') or n.startswith('Troll')),
    (_T('Обычные'), _T('ценность помощника 0.15 + золото'),
     lambda n: ' ' not in n and not any(b in n for b in _BOSSISH)),
    (_T('Боссы и их свита'), _T('обычно на них нет смысла менять приоритет'), lambda n: True),
]

LANE_MODE_TEXT = {        # sim.LANE_MODES: (name, what it does)
    'balanced': (_T('Сбалансированный'), _T('как раньше: ключевые цели, золото и ОЗ в обычной пропорции')),
    'safe': (_T('Самый безопасный'), _T('ОЗ дороже втрое, за целями рискует вдвое меньше')),
    'gold': (_T('Приоритет золота'), _T('золото втрое важнее, золотые импы ×2.5')),
    'heal': (_T('Приоритет ОЗ (лечение)'), _T('импы метки (лечат) ×2.5, ОЗ в 1.5 раза дороже')),
    'priests': (_T('Приоритет жрецов'), _T('жрецы (камни) ×2.5')),
    'kills': (_T('Больше убийств'), _T('обычные враги ×4: встать туда, где больше убьёте')),
}

VISUAL = ('advice', 'targets', 'rays', 'lanes', 'hazards', 'gates', 'nextrunes', 'epiphany', 'boss', 'shop', 'runes', 'route',
          'secrets')                 # overlay parts with their own size / opacity (esp.VISUAL_GROUPS)


class ScrollFrame(tk.Frame):
    """A frame whose content scrolls (scrollbar and mouse wheel) when the window is too small for it.
    Put widgets into .body."""
    def __init__(self, master, bg):
        super().__init__(master, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0)
        sb = tk.Scrollbar(self, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=sb.set)
        sb.pack(side='right', fill='y')
        self.canvas.pack(side='left', fill='both', expand=True)
        self.body = tk.Frame(self.canvas, bg=bg)
        win = self.canvas.create_window(0, 0, window=self.body, anchor='nw')
        self.body.bind('<Configure>', lambda e: self.canvas.configure(scrollregion=self.canvas.bbox('all')))
        self.canvas.bind('<Configure>', lambda e: self.canvas.itemconfigure(win, width=e.width))
        # the wheel scrolls this frame while the pointer is over it
        self.bind('<Enter>', lambda e: self.bind_all('<MouseWheel>', self._wheel))
        self.bind('<Leave>', lambda e: self.unbind_all('<MouseWheel>'))

    def _wheel(self, e):
        if self.canvas.yview() != (0.0, 1.0):
            self.canvas.yview_scroll(int(-e.delta / 120) or (-1 if e.delta > 0 else 1), 'units')


def _vtuple(v):
    import updater                 # one version order everywhere: '1.1.0b1' < '1.1.0'
    return updater.vtuple(str(v))


def build_is_test():
    """This build is a test (beta) one: the experimental lane advisor can be switched on."""
    try:
        import updater
        from version import __version__
        return updater.is_test(__version__)
    except Exception:
        return False


def whats_new(seen, current, lang='ru', path=None, limit=5):
    """CHANGELOG.md sections newer than `seen` up to `current`, lines in the interface language
    (the file has each change in English and in Russian). Returns [(version, [lines])], newest first."""
    path = path or os.path.join(B.ROOT, 'CHANGELOG.md')
    try:
        text = open(path, encoding='utf-8').read()
    except OSError:
        return []
    out, cur = [], None
    for line in text.splitlines():
        if line.startswith('## '):
            v = line[3:].strip()
            cur = (v, []) if _vtuple(seen) < _vtuple(v) <= _vtuple(current) else None
            if cur:
                out.append(cur)
        elif cur and line.startswith('- '):
            ru = any('а' <= ch.lower() <= 'я' for ch in line)
            if ru == (lang == 'ru'):
                cur[1].append(line[2:])
    for v, lines in out:                       # an old section with one language only: show what is there
        if not lines:
            lines += [ln[2:] for ln in text.split('## ' + v, 1)[1].split('\n## ', 1)[0].splitlines()
                      if ln.startswith('- ')]
    return [o for o in sorted(out, key=lambda o: _vtuple(o[0]), reverse=True) if o[1]][:limit]


def load_overlay_cfg():
    try:
        return json.load(open(CFG_PATH, encoding='utf-8'))
    except Exception:
        return {}


def save_overlay_cfg(d):
    try:
        with open(CFG_PATH, 'w', encoding='utf-8') as f:
            json.dump(d, f, ensure_ascii=False)
    except Exception:
        pass


class App:
    def __init__(self, root, demo=False):
        self.root, self.demo = root, demo
        self.cat = B.Catalog()
        self.mtime = None
        self.ids, self.ctx, self.purchased = [], {}, {}
        self.live, self.live_retry, self.live_key = None, 0.0, None
        self.log_path, self.log_last = None, None
        self.journal, self.journal_seen = None, None
        if not demo:
            try:
                self.journal = RL.load()
                import atexit
                atexit.register(self.journal.save)
            except Exception as ex:
                print('run journal disabled:', ex)
        if L is None:
            self.live_retry = float('inf')
        try:
            from version import __version__ as ver
        except Exception:
            ver = ''
        root.title(_T('KORRIDOR: помощник сборки %s') % ver)
        root.configure(bg=BG)
        root.geometry('560x820')
        root.attributes('-topmost', True)
        st = ttk.Style(root)
        st.theme_use('clam')
        st.configure('.', background=BG, foreground=FG, fieldbackground=BG, font=('Segoe UI', 10))
        st.configure('Treeview', background='#1e1e24', fieldbackground='#1e1e24', foreground=FG, rowheight=22)
        st.configure('Treeview.Heading', background='#2a2a32', foreground=FG)
        st.map('Treeview', background=[('selected', '#3a3a48')])
        st.configure('TNotebook.Tab', background='#2a2a32', foreground=FG, padding=(6, 4))
        st.map('TNotebook.Tab', background=[('selected', '#3a3a48')])
        st.map('TCombobox', fieldbackground=[('readonly', '#2a2a32')], foreground=[('readonly', FG)],
               selectbackground=[('readonly', '#2a2a32')], selectforeground=[('readonly', FG)])
        root.option_add('*TCombobox*Listbox.background', '#2a2a32')
        root.option_add('*TCombobox*Listbox.foreground', FG)

        top = tk.Frame(root, bg=BG)
        top.pack(fill='x', padx=8, pady=(8, 2))
        self.status = tk.Label(top, text='', bg=BG, fg=DIM, anchor='w', justify='left')
        self.status.pack(side='left', fill='x', expand=True)
        self.topmost = tk.BooleanVar(value=True)
        tk.Checkbutton(top, text=_T('поверх окон'), variable=self.topmost, bg=BG, fg=DIM, selectcolor=BG,
                       activebackground=BG, command=lambda: root.attributes('-topmost', self.topmost.get())
                       ).pack(side='right')
        # in-game row overlay (enemies, lane cost, special imps, troll blasts)
        self.esp = None
        self.cfg = load_overlay_cfg()
        self.apply_rune_order()
        self.esp_on = tk.BooleanVar(value=self.cfg.get('overlay', True))
        self.opt_vars = {}
        self.num_vars = {}
        self.enemy_w = {k: int(v) for k, v in (self.cfg.get('enemy_w') or {}).items() if int(v) != 100}
        if not demo and L is not None:
            try:
                import esp as E
                self.esp = E.Esp(root, self.cat)
            except Exception as ex:  # overlay is optional
                self.esp = None
                import traceback
                try:
                    with open(os.path.join(B.ROOT, 'logs', 'overlay_errors.txt'), 'a', encoding='utf-8') as f:
                        f.write(time.strftime('%Y-%m-%d %H:%M:%S overlay disabled\n') + traceback.format_exc() + '\n')
                except Exception:
                    pass
                self.overlay_error = str(ex)
            tk.Checkbutton(top, text=_T('оверлей в игре (F7)'), variable=self.esp_on, bg=BG, fg=DIM, selectcolor=BG,
                           activebackground=BG, command=self.toggle_esp).pack(side='right')

        self.notice = tk.Label(root, text='', bg=BG, fg=ACC, anchor='w', justify='left', cursor='hand2')
        self.notice.pack(fill='x', padx=8)
        self.notice.bind('<Button-1>', lambda e: self.open_log(self.notice_file))
        self.notice_file = None
        if STARTUP_NOTICE and STARTUP_NOTICE[0]:
            self.show_notice(STARTUP_NOTICE[0], BAD if STARTUP_NOTICE[1] == 'bad' else ACC,
                             os.path.join(B.ROOT, 'logs', 'selfcheck.txt'))
        self.summary = tk.Label(root, text='', bg=BG, fg=FG, anchor='w', justify='left', font=('Consolas', 10))
        self.summary.pack(fill='x', padx=8, pady=2)

        # --- live choice panel (gates / rune choice)
        # the choice panel and the tabs share the window: drag the bar between them to resize
        self.panes = tk.PanedWindow(root, orient='vertical', bg='#3a3a48', sashwidth=6, sashrelief='flat', bd=0,
                                    showhandle=False, opaqueresize=True)
        self.panes.pack(fill='both', expand=True)
        self.choice = tk.Frame(self.panes, bg='#202028', highlightthickness=1, highlightbackground='#3a3a48')
        self.choice_title = tk.Label(self.choice, text=_T('Выбор: ждём ворота или руны'), bg='#202028', fg=DIM,
                                     anchor='w', font=('Segoe UI', 10, 'bold'))
        self.choice_title.pack(fill='x', padx=6, pady=(4, 0))
        self.choice_rows = tk.Frame(self.choice, bg='#202028')
        self.choice_rows.pack(fill='x', padx=6, pady=(0, 6))
        self.choice_sig = None

        nb = ttk.Notebook(self.panes)
        pane_cfg = self.cfg.get('panes') or {}
        self.panes.add(self.choice, minsize=40, height=int(pane_cfg.get('choice', 220)), stretch='never',
                       padx=8, pady=4)
        self.panes.add(nb, minsize=150, stretch='always', padx=6, pady=4)
        self.panes.bind('<ButtonRelease-1>', lambda e: self.remember_panes())
        # --- shop tab
        shop = tk.Frame(nb, bg=BG)
        nb.add(shop, text=_T('Магазин'))
        bar = tk.Frame(shop, bg=BG)
        bar.pack(fill='x', pady=4)
        tk.Label(bar, text=_T('Город:'), bg=BG, fg=FG).pack(side='left')
        self.city = tk.StringVar(value=_T('авто'))
        names = [_T('авто')] + [B.CITY_RU[c] for c in B.CITIES]
        cb = ttk.Combobox(bar, textvariable=self.city, values=names, state='readonly', width=18)
        cb.pack(side='left', padx=4)
        cb.bind('<<ComboboxSelected>>', lambda e: self.render())
        self.only_afford = tk.BooleanVar(value=False)
        tk.Checkbutton(bar, text=_T('только по карману'), variable=self.only_afford, bg=BG, fg=FG, selectcolor=BG,
                       activebackground=BG, command=self.render).pack(side='left', padx=8)
        self.shop_tree = ttk.Treeview(shop, columns=('price', 'delta', 'per'), show='tree headings', height=14)
        self.shop_tree.heading('#0', text=_T('Предмет'))
        self.shop_tree.heading('price', text=_T('Цена'))
        self.shop_tree.heading('delta', text=_T('Прирост'))
        self.shop_tree.heading('per', text=_T('на 1000'))
        self.shop_tree.column('#0', width=250)
        for c, w in (('price', 80), ('delta', 70), ('per', 70)):
            self.shop_tree.column(c, width=w, anchor='e')
        self.shop_tree.pack(fill='both', expand=True)
        self.shop_tree.tag_configure('poor', foreground=DIM)
        self.shop_tree.tag_configure('top', foreground=GOOD)
        self.shop_tree.tag_configure('neg', foreground=BAD)
        self.shop_tree.bind('<<TreeviewSelect>>', self.show_offer)
        self.offer_info = tk.Label(shop, text=_T('Выберите предмет, чтобы увидеть детали'), bg=BG, fg=DIM,
                                   anchor='nw', justify='left', wraplength=520, height=5)
        self.offer_info.pack(fill='x', pady=4)
        # --- build tab
        build = tk.Frame(nb, bg=BG)
        nb.add(build, text=_T('Сборка'))
        self.build_tree = ttk.Treeview(build, columns=('n', 'bon'), show='tree headings')
        self.build_tree.heading('#0', text=_T('Предмет'))
        self.build_tree.heading('n', text='×')
        self.build_tree.heading('bon', text=_T('Бонусы'))
        self.build_tree.column('#0', width=190)
        self.build_tree.column('n', width=36, anchor='center')
        self.build_tree.column('bon', width=300)
        self.build_tree.pack(fill='both', expand=True)
        # --- synergy tab
        syn = tk.Frame(nb, bg=BG)
        nb.add(syn, text=_T('Синергии'))
        self.syn_text = tk.Text(syn, bg='#1e1e24', fg=FG, wrap='word', relief='flat', font=('Segoe UI', 10))
        self.syn_text.pack(fill='both', expand=True)
        for tag, col in (('good', GOOD), ('bad', BAD), ('tip', ACC), ('info', FG)):
            self.syn_text.tag_configure(tag, foreground=col)
        # --- run journal tab
        jt = tk.Frame(nb, bg=BG)
        nb.add(jt, text=_T('Журнал'))
        jbar = tk.Frame(jt, bg=BG)
        jbar.pack(fill='x', pady=4)
        self.j_tests = tk.BooleanVar(value=False)
        tk.Checkbutton(jbar, text=_T('с тестовыми'), variable=self.j_tests, bg=BG, fg=FG, selectcolor=BG,
                       activebackground=BG, command=lambda: self.render_journal(True)).pack(side='left')
        tk.Button(jbar, text=_T('Что работает'), bg='#2a2a32', fg=FG, relief='flat', activebackground='#3a3a48',
                  command=self.show_analysis).pack(side='right')
        self.j_tree = ttk.Treeview(jt, columns=('res', 'where', 'min', 'boss', 'runes'), show='tree headings',
                                   height=8)
        for c, t_, w in (('#0', _T('Дата'), 82), ('res', _T('Итог'), 58), ('where', _T('Докуда дошёл'), 150),
                         ('min', _T('Мин'), 36), ('boss', _T('Боссов'), 50), ('runes', _T('Руны'), 200)):
            self.j_tree.heading(c, text=t_)
            self.j_tree.column(c, width=w, anchor='w' if c in ('#0', 'where', 'runes', 'res') else 'center')
        self.j_tree.tag_configure('best', foreground=GOOD)
        self.j_tree.tag_configure('test', foreground=DIM)
        self.j_tree.tag_configure('active', foreground=ACC)
        self.j_tree.pack(fill='x')
        self.j_tree.bind('<<TreeviewSelect>>', self.show_run)
        self.j_text = tk.Text(jt, bg='#1e1e24', fg=FG, wrap='word', relief='flat', font=('Segoe UI', 10))
        self.j_text.pack(fill='both', expand=True, pady=(4, 0))
        for tag, col in (('good', GOOD), ('bad', BAD), ('tip', ACC), ('info', FG), ('dim', DIM)):
            self.j_text.tag_configure(tag, foreground=col)
        self.j_text.tag_configure('h', font=('Segoe UI', 10, 'bold'))
        self.j_runs, self.j_render_t, self.j_view = {}, 0.0, 'analysis'
        self.build_map_tab(nb)
        self.build_enemies_tab(nb)
        self.build_settings_tab(nb)
        self.build_runes_tab(nb)
        self.nb = nb
        if not demo and self.options().get('update', True):
            threading.Thread(target=self.check_update, daemon=True).start()
        self.rows = {}
        self.render_journal(True)
        if not demo:
            root.after(800, self.show_whats_new)
        self.tick()

    def show_whats_new(self):
        """After an update: a window with what changed since the version this helper last ran."""
        try:
            from version import __version__ as ver
        except Exception:
            return
        seen = self.cfg.get('seen_version')
        if seen is None:
            # first start of a helper that has this window: an existing user (settings saved) sees this version's
            # notes once, a fresh install sees nothing
            seen = '0' if self.cfg else ver
            if self.cfg:
                prev = [v for v, _ in whats_new('0', ver, limit=99)]
                seen = prev[1] if len(prev) > 1 else '0'
        if _vtuple(seen) >= _vtuple(ver):
            self.remember_version(ver)
            return
        import i18n
        notes = whats_new(seen, ver, i18n.LANG)
        self.remember_version(ver)
        if not notes:
            return
        win = tk.Toplevel(self.root)
        win.title(_T('Что нового в %s') % ver)
        win.configure(bg=BG)
        win.attributes('-topmost', True)
        win.geometry('560x420')
        tk.Button(win, text=_T('Понятно'), bg='#2a2a32', fg=FG, relief='flat', activebackground='#3a3a48',
                  command=win.destroy).pack(side='bottom', pady=(0, 8))
        txt = tk.Text(win, bg='#1e1e24', fg=FG, wrap='word', relief='flat', font=('Segoe UI', 10))
        txt.pack(fill='both', expand=True, padx=8, pady=8)
        txt.tag_configure('h', font=('Segoe UI', 11, 'bold'), foreground=ACC)
        for v, lines in notes:
            txt.insert('end', _T('Версия %s\n') % v, 'h')
            for ln in lines:
                txt.insert('end', '• ' + ln + '\n\n')
        txt.configure(state='disabled')

    def remember_version(self, ver):
        if self.cfg.get('seen_version') != ver:
            self.cfg['seen_version'] = ver
            cfg = load_overlay_cfg()
            cfg['seen_version'] = ver
            save_overlay_cfg(cfg)

    # ---------------------------------------------------------------- data
    def tick(self):
        try:
            if self.demo:
                if self.mtime is None:
                    self.ids, self.ctx, self.purchased, self.mtime = list(DEMO_IDS), dict(DEMO_CTX), {}, 1
                    self.render()
                    self.render_choice(dict(gates=[dict(left='gem_damage', right='gem_reload', entered=False,
                                                        segment=1)],
                                            rune_choice=dict(items=['rune_pierce', 'rune_lightning', 'rune_reload'],
                                                             can_choose=True, picked=False)))
            elif self.poll_live():
                pass
            else:
                m = os.path.getmtime(B.SAVE_PATH)
                if m != self.mtime:
                    time.sleep(0.15)        # let the game finish writing
                    self.ids, self.ctx, self.purchased, _ = B.load_save()
                    self.mtime = m
                    self.render()
        except FileNotFoundError:
            self.status.config(text=_T('Не найден файл сохранения:\n') + B.SAVE_PATH, fg=BAD)
        except Exception as ex:  # half-written file etc.: try again next tick
            self.status.config(text=_T('Ошибка чтения сохранения: %s') % ex, fg=BAD)
        self.render_journal()
        try:
            self.render_map()
        except Exception:
            pass
        if self.esp is not None and self.esp.enabled != self.esp_on.get():
            self.esp_on.set(self.esp.enabled)
            self.toggle_esp()
        self.root.after(300 if self.live else 1000, self.tick)

    # ---------------------------------------------------------------- updates from GitHub
    def check_update(self, channel=None):
        try:
            import updater
            if updater.is_checkout():
                return                               # the project folder: never overwrite the sources
            info = updater.check(channel=channel or self.cfg.get('channel', 'stable'))
        except Exception:
            return                                   # offline / GitHub unavailable: say nothing
        if info:
            self.root.after(0, lambda: self.offer_update(info))
        elif channel:                                # the player switched the channel: say there is nothing new
            self.root.after(0, lambda: self.notice.config(text=_T('Обновлений нет: у вас последняя версия.'), fg=DIM))

    def offer_update(self, info):
        self.update_info = info
        self.notice_file = None
        if info.get('back'):
            text = _T('⬇ Вернуться на стабильную версию %s. Нажмите, чтобы установить.')
        elif info.get('test'):
            text = _T('⬇ Доступна тестовая версия %s. Нажмите, чтобы обновить.')
        else:
            text = _T('⬇ Доступна версия %s. Нажмите, чтобы обновить.')
        self.notice.config(text=text % info['version'], fg=GOOD)
        self.notice.unbind('<Button-1>')
        self.notice.bind('<Button-1>', lambda e: self.do_update())

    def do_update(self):
        from tkinter import messagebox
        info = self.update_info
        notes = info['notes'][:900] or _T('без описания')
        if not messagebox.askyesno(_T('Обновление помощника'), _T('Обновить до версии %s?') % info['version'] + chr(10) * 2
                                   + notes + chr(10) * 2 + _T('Настройки, журнал и записи сохранятся. '
                                   'Помощник перезапустится.')):
            return
        self.notice.config(text=_T('Скачиваю обновление…'), fg=ACC)

        def work():
            import updater
            try:
                def prog(done, total):
                    if total:
                        self.root.after(0, lambda: self.notice.config(
                            text=_T('Скачиваю обновление… %d%%') % (100 * done // total), fg=ACC))
                updater.apply(info, prog)
            except Exception as ex:
                msg = str(ex)
                self.root.after(0, lambda: self.notice.config(text=_T('Обновить не удалось: %s') % msg, fg=BAD))
                return
            self.root.after(0, self.restart_after_update)
        threading.Thread(target=work, daemon=True).start()

    def restart_after_update(self):
        import updater
        try:
            if self.journal:
                self.journal.save()
        except Exception:
            pass
        updater.restart()
        self.root.destroy()

    def show_notice(self, text, color=ACC, file=None):
        self.notice_file = file
        self.notice.config(text=('⚠ ' + text) + (_T('  (нажмите, чтобы открыть)') if file else ''), fg=color)

    def open_log(self, path):
        try:
            if path and os.path.exists(path):
                os.startfile(path)
        except Exception:
            pass

    def build_settings_tab(self, nb):
        tab = tk.Frame(nb, bg=BG)
        nb.add(tab, text=_T('Настройки'))
        sf = ScrollFrame(tab, BG)
        sf.pack(fill='both', expand=True, padx=6, pady=4)
        canvas_ = sf.body
        import i18n
        lrow = tk.Frame(canvas_, bg=BG)
        lrow.pack(fill='x', pady=(4, 0))
        tk.Label(lrow, text='Language / Язык:', bg=BG, fg=ACC, font=('Segoe UI', 10, 'bold')).pack(side='left')
        self.lang = tk.StringVar(value=i18n.LANG)
        for code, label in i18n.LANGS.items():
            tk.Radiobutton(lrow, text=label, value=code, variable=self.lang, bg=BG, fg=FG, selectcolor=BG,
                           activebackground=BG, command=self.change_lang).pack(side='left', padx=4)
        self.lang_note = tk.Label(lrow, text='', bg=BG, fg=DIM, cursor='hand2')
        self.lang_note.pack(side='left', padx=6)
        self.lang_note.bind('<Button-1>', lambda e: self.restart_now())
        # update channel: stable releases, or test builds (GitHub pre-releases) with the experimental advisor
        crow = tk.Frame(canvas_, bg=BG)
        crow.pack(fill='x', pady=(4, 0))
        tk.Label(crow, text=_T('Обновления:'), bg=BG, fg=ACC, font=('Segoe UI', 10, 'bold')).pack(side='left')
        self.channel = tk.StringVar(value=self.cfg.get('channel', 'stable'))
        for code, label in (('stable', _T('стабильные')), ('test', _T('тестовые'))):
            tk.Radiobutton(crow, text=label, value=code, variable=self.channel, bg=BG, fg=FG, selectcolor=BG,
                           activebackground=BG, command=self.change_channel).pack(side='left', padx=4)
        tk.Label(canvas_, text='      ' + _T('тестовые — пробные версии с новым советником, назад можно в любой момент'), bg=BG, fg=DIM, anchor='w').pack(fill='x')
        if build_is_test():
            self.build_experiment_rows(canvas_)
        for title, items in SETTINGS:
            tk.Label(canvas_, text=title, bg=BG, fg=ACC, anchor='w', font=('Segoe UI', 10, 'bold')
                     ).pack(fill='x', pady=(8, 0))
            for key, text, hint in items:
                default = E_DEFAULTS.get(key, True)
                v = self.opt_vars[key] = tk.BooleanVar(value=self.cfg.get(key, default))
                row = tk.Frame(canvas_, bg=BG)
                row.pack(fill='x')
                tk.Checkbutton(row, text=text, variable=v, bg=BG, fg=FG, selectcolor=BG, activebackground=BG,
                               anchor='w', command=self.toggle_esp).pack(side='left')
                if key == 'nextrunes':
                    tk.Button(row, text=_T('Настроить надпись'), bg='#2a2a32', fg=FG, relief='flat',
                              activebackground='#3a3a48', command=self.place_next_runes).pack(side='left', padx=6)
                if key in VISUAL:                  # size and opacity of this part of the overlay
                    for pre, lo, hi, tip in (('alpha_', 10, 100, _T('непрозр. %')), ('size_', 50, 250, _T('размер %'))):
                        nv = self.num_vars[pre + key] = tk.IntVar(value=int(self.cfg.get(pre + key, 100)))
                        sp = tk.Spinbox(row, from_=lo, to=hi, increment=10, width=4, textvariable=nv,
                                        command=self.toggle_esp, bg='#2a2a32', fg=FG, buttonbackground='#2a2a32',
                                        insertbackground=FG, relief='flat', justify='right')
                        sp.pack(side='right', padx=(0, 4))
                        sp.bind('<Return>', lambda e: self.toggle_esp())
                        sp.bind('<FocusOut>', lambda e: self.toggle_esp())
                        tk.Label(row, text=tip, bg=BG, fg=DIM).pack(side='right')
                if hint:
                    tk.Label(canvas_, text='      ' + hint, bg=BG, fg=DIM, anchor='w').pack(fill='x')
                if key == 'between':
                    self.build_mode_row(canvas_)
        bar = tk.Frame(canvas_, bg=BG)
        bar.pack(fill='x', pady=(12, 0))
        tk.Button(bar, text=_T('Всё включить'), bg='#2a2a32', fg=FG, relief='flat', activebackground='#3a3a48',
                  command=lambda: self.set_all(True)).pack(side='left')
        tk.Button(bar, text=_T('По умолчанию'), bg='#2a2a32', fg=FG, relief='flat', activebackground='#3a3a48',
                  command=lambda: self.set_all(None)).pack(side='left', padx=6)
        tk.Label(canvas_, text=_T('F7 в игре прячет и показывает оверлей. F8 ставит отметку в записи.\n'
                               'Помощник только читает память игры и ничего в ней не меняет.'),
                 bg=BG, fg=DIM, anchor='w', justify='left').pack(fill='x', pady=(12, 0))
        self.toggle_esp(save=False)

    # ---------------------------------------------------------------- "next runes" panel: put it where you like
    def place_next_runes(self):
        """Show the panel over the game as a window you can drag; Enter saves the spot, Esc cancels."""
        import esp as E
        import overlay as O
        import rune_icons as RI
        if getattr(self, 'placer', None):
            self.placer.lift()
            return
        runes = None
        if self.esp and getattr(self.esp, 'last_fr', None):
            runes = self.esp.next_runes(self.esp.last_fr)[0]
        if not runes:
            runes = [(i, self.cat.name(i), RI.icon_path(i, (self.cat.items.get(i) or {}).get('itemName', i)))
                     for i in ('rune_fire', 'rune_burst') if i in self.cat.items]
        opts = self.options()
        scale = max(0.5, min(2.5, opts.get('size_nextrunes', 100) / 100))
        alpha = max(0.1, min(1.0, opts.get('alpha_nextrunes', 100) / 100))
        shapes, w, h = E.next_runes_panel(runes, 0, 0, scale, 40)
        hint_h = 26
        g = O.game_rect() or (0, 0, self.root.winfo_screenwidth(), self.root.winfo_screenheight())
        fx, fy = self.cfg.get('nextrunes_pos') or E.NEXT_RUNES_POS
        win = self.placer = tk.Toplevel(self.root)
        win.overrideredirect(True)
        win.attributes('-topmost', True)
        win.attributes('-alpha', max(0.35, alpha))
        win.geometry('%dx%d+%d+%d' % (int(w) + 1, int(h) + hint_h, g[0] + fx * g[2], g[1] + fy * g[3]))
        c = tk.Canvas(win, bg=E.PANEL_BG, highlightthickness=2, highlightbackground='#ffcc66', cursor='fleur')
        c.pack(fill='both', expand=True)
        O.render(c, [O.styled(s_, scale) for s_ in shapes])
        c.create_text(w / 2, h + hint_h / 2, text=_T('тащите мышью · Enter — сохранить · Esc — отмена'),
                      fill='#ffcc66', font=('Segoe UI', 9))
        if self.esp:
            self.esp.placing = True
        drag = {}

        def press(e):
            drag.update(x=e.x_root - win.winfo_x(), y=e.y_root - win.winfo_y())

        def move(e):
            win.geometry('+%d+%d' % (e.x_root - drag['x'], e.y_root - drag['y']))

        def close(save):
            if save:
                gr = O.game_rect() or g
                self.cfg['nextrunes_pos'] = [round(min(0.98, max(0.0, (win.winfo_x() - gr[0]) / gr[2])), 4),
                                             round(min(0.98, max(0.0, (win.winfo_y() - gr[1]) / gr[3])), 4)]
                self.toggle_esp()
            if self.esp:
                self.esp.placing = False
            self.placer = None
            win.destroy()
        c.bind('<ButtonPress-1>', press)
        c.bind('<B1-Motion>', move)
        win.bind('<Return>', lambda e: close(True))
        win.bind('<KP_Enter>', lambda e: close(True))
        win.bind('<Escape>', lambda e: close(False))
        win.after(50, win.focus_force)
        # Enter / Esc also work when the game keeps the keyboard focus (the window may not get it)
        import ctypes
        keys = ctypes.windll.user32.GetAsyncKeyState
        was = {0x0D: True, 0x1B: True}             # ignore a key already held when the window opened

        def poll():
            if self.placer is not win:
                return
            for vk, save in ((0x0D, True), (0x1B, False)):
                down = bool(keys(vk) & 0x8000)
                if down and not was[vk]:
                    close(save)
                    return
                was[vk] = down
            win.after(40, poll)
        win.after(40, poll)

    # ---------------------------------------------------------------- enemies: the player's own priorities
    def build_enemies_tab(self, nb):
        """Priority of every enemy for the 'where to stand' advisor, in percent of the helper's own value
        (0 = not a target at all, 300 = three times as wanted). Saved as enemy_w in config/overlay.json."""
        tab = tk.Frame(nb, bg=BG)
        nb.add(tab, text=_T('Противники'))
        tk.Label(tab, text=_T('Приоритет врага для совета «где стоять», в % от оценки помощника: 0 — не гнаться '
                              'за ним вовсе, 100 — как считает помощник, 300 — втрое важнее. Действует вместе с '
                              'режимом советника во вкладке «Настройки». Опасность врага (урон при касании) '
                              'помощник считает всегда, её этим не отключить.'),
                 bg=BG, fg=DIM, anchor='w', justify='left', wraplength=520).pack(fill='x', padx=8, pady=(6, 2))
        tab.bind('<Configure>', lambda e: tab.winfo_children()[0].config(wraplength=max(200, e.width - 20)))
        bar = tk.Frame(tab, bg=BG)
        bar.pack(fill='x', padx=8)
        tk.Button(bar, text=_T('Сбросить всё на 100%'), bg='#2a2a32', fg=FG, relief='flat',
                  activebackground='#3a3a48', command=self.reset_enemy_w).pack(side='left')
        sf = ScrollFrame(tab, BG)
        sf.pack(fill='both', expand=True, padx=6, pady=4)
        self.enemy_vars, self.enemy_labs = {}, {}
        names = sorted(n for n in self.enemy_names() if n)
        for title, hint, test in ENEMY_GROUPS:
            group = [n for n in names if test(n)]
            names = [n for n in names if n not in group]
            if not group:
                continue
            tk.Label(sf.body, text=title, bg=BG, fg=ACC, anchor='w', font=('Segoe UI', 10, 'bold')).pack(fill='x', pady=(8, 0))
            tk.Label(sf.body, text='  ' + hint, bg=BG, fg=DIM, anchor='w').pack(fill='x')
            for n in group:
                row = tk.Frame(sf.body, bg=BG)
                row.pack(fill='x')
                v = self.enemy_vars[n] = tk.IntVar(value=self.enemy_w.get(n, 100))
                lab = tk.Label(row, text=enemy_label(n), bg=BG, fg=FG if v.get() == 100 else GOOD, anchor='w')
                lab.pack(side='left', padx=(8, 0))
                self.enemy_labs[n] = lab
                sp = tk.Spinbox(row, from_=0, to=500, increment=25, width=5, textvariable=v, bg='#2a2a32', fg=FG,
                                buttonbackground='#2a2a32', insertbackground=FG, relief='flat', justify='right',
                                command=lambda n=n, lab=lab: self.set_enemy_w(n, lab))
                sp.pack(side='right', padx=(0, 6))
                sp.bind('<Return>', lambda e, n=n, lab=lab: self.set_enemy_w(n, lab))
                sp.bind('<FocusOut>', lambda e, n=n, lab=lab: self.set_enemy_w(n, lab))
                tk.Label(row, text='%', bg=BG, fg=DIM).pack(side='right')

    def enemy_names(self):
        try:
            import json as _j
            return list(_j.load(open(os.path.join(B.ROOT, 'data', 'opponent_extra.json'), encoding='utf-8')))
        except Exception:
            return list((getattr(self.cat, 'raw', {}) or {}).get('enemies') or [])

    def set_enemy_w(self, name, lab):
        try:
            v = max(0, min(500, int(self.enemy_vars[name].get())))
        except (tk.TclError, ValueError):
            return
        if v == 100:
            self.enemy_w.pop(name, None)
        else:
            self.enemy_w[name] = v
        lab.config(fg=FG if v == 100 else GOOD)
        self.toggle_esp()

    def reset_enemy_w(self):
        self.enemy_w.clear()
        for v in self.enemy_vars.values():
            v.set(100)
        for lab in self.enemy_labs.values():
            lab.config(fg=FG)
        self.toggle_esp()

    # ---------------------------------------------------------------- catacomb map
    MAP_COL = {'shop': '#ffcc66', 'banwall': '#c070ff', 'room': '#8a8a94', 'exit': '#ff6b6b'}

    def remember_panes(self):
        """Keep the sizes the player dragged the panels to (config/overlay.json, 'panes')."""
        try:
            p = dict(self.cfg.get('panes') or {})
            p['choice'] = max(40, self.panes.sash_coord(0)[1] - 8)
            if hasattr(self, 'map_panes'):
                p['map'] = max(80, self.map_panes.sash_coord(0)[1])
            self.cfg['panes'] = p
            cfg = load_overlay_cfg()
            cfg['panes'] = p
            save_overlay_cfg(cfg)
        except Exception:
            pass

    def build_map_tab(self, nb):
        """The whole catacomb map from the game files: rooms, doors, keys, where you are, the open paths
        and the best one for your build (shops ahead, see builder.route_values)."""
        tab = tk.Frame(nb, bg=BG)
        nb.add(tab, text=_T('Карта'))
        self.map_tab = tab
        # map above, paths and explanations below: drag the bar between them
        mp = self.map_panes = tk.PanedWindow(tab, orient='vertical', bg='#3a3a48', sashwidth=6, sashrelief='flat', bd=0,
                                             opaqueresize=True)
        mp.pack(fill='both', expand=True)
        self.map_canvas = tk.Canvas(mp, bg='#1e1e24', highlightthickness=0)
        self.map_canvas.bind('<Configure>', lambda e: self.render_map(force=True))
        tf = tk.Frame(mp, bg=BG)
        sb = tk.Scrollbar(tf)
        sb.pack(side='right', fill='y')
        self.map_text = tk.Text(tf, bg='#1e1e24', fg=FG, wrap='word', relief='flat', font=('Segoe UI', 10), height=6,
                                yscrollcommand=sb.set)
        self.map_text.pack(side='left', fill='both', expand=True)
        sb.config(command=self.map_text.yview)
        mp.add(self.map_canvas, minsize=120, height=int((self.cfg.get('panes') or {}).get('map', 330)),
               stretch='always', padx=4, pady=4)
        mp.add(tf, minsize=60, stretch='always', padx=4, pady=2)
        mp.bind('<ButtonRelease-1>', lambda e: self.remember_panes())
        for tag_, col in (('good', GOOD), ('bad', BAD), ('tip', ACC), ('info', FG), ('dim', DIM)):
            self.map_text.tag_configure(tag_, foreground=col)
        self.map_text.tag_configure('h', font=('Segoe UI', 10, 'bold'))
        self.map_sig = None

    def map_state(self):
        ms = getattr(self.esp, 'map_state', None) if self.esp is not None else None
        if ms:
            return ms
        return dict(room=None, keys=[], ids=list(self.ids), ctx=dict(self.ctx), stage=self.ctx.get('stage') or 0)

    def render_map(self, force=False):
        if not hasattr(self, 'map_canvas') or (not force and self.nb.select() != str(self.map_tab)):
            return
        ms = self.map_state()
        sig = (ms.get('room'), tuple(ms.get('keys') or ()), tuple(ms.get('played') or ()), len(ms.get('ids') or ()), ms.get('stage'),
               self.map_canvas.winfo_width(), self.map_canvas.winfo_height())
        if sig == self.map_sig and not force:
            return
        self.map_sig = sig
        cat = self.cat
        rooms = cat.catacombs.get('rooms') or {}
        doors = cat.catacombs.get('doors') or []
        lay = B.map_layout(cat)
        room, keys = ms.get('room'), set(ms.get('keys') or ())
        vals = B.route_values(cat, ms.get('ids') or [], ms.get('ctx') or {}, room, keys) if room else []
        best = vals[0] if vals and vals[0]['open'] else None
        on_open = {(a, b) for v in vals if v['open'] for a, b in zip(v['path'], v['path'][1:])}
        on_best = set(zip(best['path'], best['path'][1:])) if best else set()
        c = self.map_canvas
        c.delete('all')
        W, H = max(c.winfo_width(), 300), max(c.winfo_height(), 200)
        ncol = max(col for col, _ in lay.values()) + 1
        rows_in = {}
        for col, row in lay.values():
            rows_in[col] = max(rows_in.get(col, 0), row + 1)
        bw, bh = min(118, W / ncol - 12), 30

        def pos(r):
            col, row = lay[r]
            n = rows_in[col]
            return 10 + bw / 2 + col * (W - 20 - bw) / max(ncol - 1, 1), (row + 0.5) * H / n
        for d in doors:
            if d['from'] not in lay or d['to'] not in lay:
                continue
            (x0, y0), (x1, y1) = pos(d['from']), pos(d['to'])
            locked = d['key'] and d['key'] not in keys
            e = (d['from'], d['to'])
            col = GOOD if e in on_best else (FG if e in on_open else ('#55555f' if locked else DIM))
            c.create_line(x0 + bw / 2, y0, x1 - bw / 2, y1, fill=col, width=3 if e in on_best else 1,
                          dash=(4, 3) if locked else None, arrow='last')
            if d['key']:
                c.create_text((x0 + x1) / 2, (y0 + y1) / 2 - 8, text='🔑%d' % d['key'],
                              fill=DIM if locked else GOOD, font=('Segoe UI', 8))
        for r, kind in rooms.items():
            if r not in lay:
                continue
            x, y = pos(r)
            here = r == room
            c.create_rectangle(x - bw / 2, y - bh / 2, x + bw / 2, y + bh / 2, fill='#2a2a32',
                               outline='#7fe3ff' if here else self.MAP_COL.get(kind, DIM), width=3 if here else 1)
            name = B.room_ru(cat, r).replace(_T('выход '), '⇥ ')
            c.create_text(x, y, text=name[:18], fill=self.MAP_COL.get(kind, FG), font=('Segoe UI', 8, 'bold'),
                          width=bw - 4)
            if here:
                c.create_text(x, y - bh / 2 - 8, text=_T('вы здесь'), fill='#7fe3ff', font=('Segoe UI', 8, 'bold'))
        # text: paths and why
        t = self.map_text
        t.delete('1.0', 'end')
        t.insert('end', _T('Обозначения: жёлтые — магазины, фиолетовая — бан рун, серые — пустые комнаты, '
                           'красные — выходы на уровни. Пунктир — дверь закрыта (нужен ключ 🔑).\n'), 'dim')
        if not room:
            t.insert('end', _T('\nГде вы, видно только в катакомбах при запущенной игре и включённом оверлее.\n'), 'tip')
        else:
            t.insert('end', _T('\nВы в: %s\n') % B.room_ru(cat, room), 'h')
            if best:
                t.insert('end', _T('Лучший путь (зелёный): ') + ' → '.join(B.room_ru(cat, r) for r in best['path'][1:])
                         + '\n', 'good')
            for v in vals:
                shops = ', '.join('%s %+.1f' % (B.CITY_RU.get(cty, cty), val) for cty, val in v['shops']) or _T('без магазинов')
                line = '  ' + ' → '.join(B.room_ru(cat, r) for r in v['path'][1:]) + '   [' + shops + ']'
                if v['need']:
                    line += _T('  нужно: ') + ', '.join(B.KEY_RU.get(k, str(k)) for k in v['need'])
                t.insert('end', line + '\n', 'info' if v['open'] else 'dim')
            verdict = ms.get('verdict')
            if verdict:
                t.insert('end', '\n' + verdict[0] + '\n', 'tip')
        story = ms.get('story') or []
        if story:
            t.insert('end', '\n')
            for txt, kind in story:
                t.insert('end', txt + '\n', {'head': 'h', 'path': 'good', 'tip': 'tip'}.get(kind, 'dim'))
        if (ms.get('stage') or 0) >= B.SORBONNE_AFTER:
            t.insert('end', _T('\nПосле %d боевых этапов любой боевой выход ведёт в Сорбонну.\n') % B.SORBONNE_AFTER, 'tip')
        t.insert('end', _T('\nКак выбирается лучший путь: каждый магазин на пути оценивается под вашу сборку — '
                           'сколько в среднем даст лучший из товаров, которые он покажет (на 1000 золота). Путь '
                           'стоит сумму своих магазинов; из открытых путей лучший — с наибольшей суммой, при '
                           'равенстве короче. Сложность уровня за выходом и клады не учитываются.\n'), 'dim')

    # ---------------------------------------------------------------- my rune order
    def build_runes_tab(self, nb):
        """The player's own rune order: when on, every rune advice (gates, permanent rune, ban wall) follows it."""
        tab = tk.Frame(nb, bg=BG)
        nb.add(tab, text=_T('Руны'))
        self.rune_on = tk.BooleanVar(value=bool(self.cfg.get('rune_order_on')))
        tk.Checkbutton(tab, text=_T('Советовать по моему порядку рун'), variable=self.rune_on, bg=BG, fg=FG,
                       selectcolor=BG, activebackground=BG, anchor='w', font=('Segoe UI', 10, 'bold'),
                       command=self.save_rune_order).pack(fill='x', padx=6, pady=(8, 0))
        tk.Label(tab, text=_T('Вверху то, что вы хотите брать первым. На воротах и при выборе постоянной руны '
                              'советуется руна выше в списке, в Болонье: в избранное самая верхняя, '
                              'в запрет самая нижняя из показанных. Рядом оценка помощника (пустая сборка, 1-й этаж).\n'
                              'Подсказки по рунам в игре включаются в «Настройках» («Выбор и бан рун»).'),
                 bg=BG, fg=DIM, anchor='w', justify='left', wraplength=520).pack(fill='x', padx=6, pady=(2, 6))
        body = tk.Frame(tab, bg=BG)
        body.pack(fill='both', expand=True, padx=6)
        sb = tk.Scrollbar(body)
        sb.pack(side='right', fill='y')
        self.rune_list = tk.Listbox(body, bg='#1e1e24', fg=FG, selectbackground='#3a3a48', activestyle='none',
                                    font=('Segoe UI', 10), yscrollcommand=sb.set, exportselection=False)
        self.rune_list.pack(side='left', fill='both', expand=True)
        sb.config(command=self.rune_list.yview)
        bar = tk.Frame(tab, bg=BG)
        bar.pack(fill='x', padx=6, pady=6)
        for text, cmd in ((_T('▲ Выше'), lambda: self.move_rune(-1)), (_T('▼ Ниже'), lambda: self.move_rune(1)),
                          (_T('В начало'), lambda: self.move_rune(-999)), (_T('В конец'), lambda: self.move_rune(999))):
            tk.Button(bar, text=text, bg='#2a2a32', fg=FG, relief='flat', activebackground='#3a3a48',
                      command=cmd).pack(side='left', padx=(0, 6))
        tk.Button(bar, text=_T('Сбросить по оценке помощника'), bg='#2a2a32', fg=FG, relief='flat',
                  activebackground='#3a3a48', command=self.reset_rune_order).pack(side='right')
        self.rune_list.bind('<Alt-Up>', lambda e: self.move_rune(-1))
        self.rune_list.bind('<Alt-Down>', lambda e: self.move_rune(1))
        self.fill_rune_list()

    def current_rune_order(self):
        """Saved order, completed with runes it misses (new game versions) in the helper's order."""
        runes = [i for i, it in self.cat.items.items() if it['typeName'] == 'rune']
        saved = [i for i in (self.cfg.get('rune_order') or []) if i in runes]
        if len(saved) == len(runes):
            return saved
        return saved + [i for i in B.default_rune_order(self.cat) if i not in saved]

    def fill_rune_list(self, select=None):
        self.rune_ids = self.current_rune_order()
        if not getattr(self, 'rune_score', None):
            self.rune_score = dict(B.rune_scores(self.cat))
        self.rune_list.delete(0, 'end')
        for n, iid in enumerate(self.rune_ids, 1):
            sc = self.rune_score.get(iid)
            self.rune_list.insert('end', '%2d.  %s%s' % (n, self.cat.name(iid),
                                                       _T('   (оценка помощника %+.0f)') % sc if sc is not None else ''))
        if select is not None:
            self.rune_list.selection_set(select)
            self.rune_list.see(select)

    def move_rune(self, step):
        sel = self.rune_list.curselection()
        if not sel:
            return 'break'
        i = sel[0]
        j = max(0, min(len(self.rune_ids) - 1, i + step))
        if i != j:
            ids = list(self.rune_ids)
            ids.insert(j, ids.pop(i))
            self.cfg['rune_order'] = ids
            self.fill_rune_list(select=j)
            self.save_rune_order()
        return 'break'

    def reset_rune_order(self):
        self.cfg['rune_order'] = B.default_rune_order(self.cat)
        self.fill_rune_list()
        self.save_rune_order()

    def save_rune_order(self):
        self.cfg['rune_order_on'] = self.rune_on.get()
        self.cfg['rune_order'] = list(self.rune_ids)
        self.apply_rune_order()
        self.toggle_esp()
        self.render()

    def apply_rune_order(self):
        on = self.cfg.get('rune_order_on') and self.cfg.get('rune_order')
        self.cat.rune_order = list(self.cfg['rune_order']) if on else None

    def change_lang(self):
        import i18n
        self.toggle_esp()                                  # saves "lang" with the other settings
        changed = self.lang.get() != i18n.LANG
        note = {'en': 'Applies after a restart. Click to restart now.',
                'ru': 'Применится после перезапуска. Нажмите, чтобы перезапустить.'}[self.lang.get()]
        self.lang_note.config(text=note if changed else '', fg=ACC)

    def restart_now(self):
        if not self.lang_note.cget('text'):
            return
        try:
            if self.journal:
                self.journal.save()
        except Exception:
            pass
        import updater
        updater.restart()
        self.root.destroy()

    def change_channel(self):
        ch = self.channel.get()
        self.cfg['channel'] = ch
        self.toggle_esp()
        self.notice.config(text=_T('Проверяю обновления…'), fg=DIM)
        threading.Thread(target=lambda: self.check_update(ch), daemon=True).start()

    def build_experiment_rows(self, parent):
        """Test builds only: which lane advisor gives the advice, and whether the other one is shown too."""
        tk.Label(parent, text=_T('Тестовая версия'), bg=BG, fg=ACC, anchor='w', font=('Segoe UI', 10, 'bold')
                 ).pack(fill='x', pady=(8, 0))
        row = tk.Frame(parent, bg=BG)
        row.pack(fill='x')
        tk.Label(row, text=_T('Советник «где стоять»:'), bg=BG, fg=FG).pack(side='left', padx=(4, 6))
        self.advisor = tk.StringVar(value=self.cfg.get('advisor', 'test'))
        for code, label in (('test', _T('экспериментальный')), ('stable', _T('стабильный'))):
            tk.Radiobutton(row, text=label, value=code, variable=self.advisor, bg=BG, fg=FG, selectcolor=BG,
                           activebackground=BG, command=self.toggle_esp).pack(side='left', padx=4)
        v = self.opt_vars['advisor_both'] = tk.BooleanVar(value=self.cfg.get('advisor_both', True))
        tk.Checkbutton(parent, text=_T('Показывать и второй совет (серая рамка)'), variable=v, bg=BG, fg=FG,
                       selectcolor=BG, activebackground=BG, anchor='w', command=self.toggle_esp).pack(fill='x')
        tk.Label(parent, text='      ' + _T('в запись пишутся оба совета, чтобы сравнить их по забегам'),
                 bg=BG, fg=DIM, anchor='w').pack(fill='x')

    def build_mode_row(self, parent):
        """What the 'where to stand' advisor goes for (sim.LANE_MODES)."""
        row = tk.Frame(parent, bg=BG)
        row.pack(fill='x', pady=(2, 0))
        tk.Label(row, text=_T('Советник линий:'), bg=BG, fg=FG).pack(side='left', padx=(4, 6))
        names = [(k, LANE_MODE_TEXT[k][0]) for k in LANE_MODE_TEXT]
        self.mode_key = self.cfg.get('lane_mode', 'balanced')
        if self.mode_key not in LANE_MODE_TEXT:
            self.mode_key = 'balanced'
        self.mode_var = tk.StringVar(value=LANE_MODE_TEXT[self.mode_key][0])
        cb = ttk.Combobox(row, textvariable=self.mode_var, values=[n for _, n in names], state='readonly', width=24)
        cb.pack(side='left')
        hint = tk.Label(parent, text='      ' + LANE_MODE_TEXT[self.mode_key][1], bg=BG, fg=DIM, anchor='w',
                        justify='left')
        hint.pack(fill='x')

        def picked(_e=None):
            self.mode_key = next(k for k, n in names if n == self.mode_var.get())
            hint.config(text='      ' + LANE_MODE_TEXT[self.mode_key][1])
            self.toggle_esp()
        cb.bind('<<ComboboxSelected>>', picked)

    def set_all(self, value):
        for k, v in self.opt_vars.items():
            v.set(E_DEFAULTS.get(k, True) if value is None else (value if k != 'detail' else v.get()))
        if value is None:                          # 'defaults' also resets sizes and opacity
            for v in self.num_vars.values():
                v.set(100)
            if hasattr(self, 'mode_var'):
                self.mode_key = 'balanced'
                self.mode_var.set(LANE_MODE_TEXT['balanced'][0])
        self.toggle_esp()

    def options(self):
        out = {k: v.get() for k, v in self.opt_vars.items()}
        for k, v in self.num_vars.items():
            try:
                lo, hi = (10, 100) if k.startswith('alpha_') else (50, 250)
                out[k] = max(lo, min(hi, int(v.get())))
            except (tk.TclError, ValueError):
                out[k] = 100                           # half-typed number
        out['lane_mode'] = getattr(self, 'mode_key', None) or self.cfg.get('lane_mode', 'balanced')
        out['enemy_w'] = dict(self.enemy_w)
        if self.cfg.get('nextrunes_pos'):
            out['nextrunes_pos'] = list(self.cfg['nextrunes_pos'])
        out['channel'] = self.channel.get() if hasattr(self, 'channel') else self.cfg.get('channel', 'stable')
        # the experimental advisor exists only in test builds
        out['advisor'] = (self.advisor.get() if hasattr(self, 'advisor') else self.cfg.get('advisor', 'test')) \
            if build_is_test() else 'stable'
        if not build_is_test():
            out['advisor_both'] = False
        return out

    def toggle_esp(self, save=True):
        opts = self.options()
        if self.esp:
            self.esp.enabled = self.esp_on.get()
            self.esp.detail = opts.get('detail', False)
            self.esp.opts.update(opts)
        if save:
            cfg = dict(opts, overlay=self.esp_on.get())
            for k in ('rune_order', 'rune_order_on', 'seen_version', 'panes'):   # Runes tab / what's new / layout
                if k in self.cfg:
                    cfg[k] = self.cfg[k]
            if hasattr(self, 'lang'):
                cfg['lang'] = self.lang.get()
            else:
                cfg['lang'] = self.cfg.get('lang', 'en')
            save_overlay_cfg(cfg)

    # ---------------------------------------------------------------- live memory
    def poll_live(self):
        """Read the running game (read-only). Returns True if live data was used this tick."""
        now = time.time()
        if self.live is None:
            if now - self.live_retry < 5:
                return False
            self.live_retry = now
            try:
                self.live = L.Live()
                self.live.attach()
            except Exception:
                self.live = None
                return False
        try:
            st = self.live.read()
        except Exception:
            self.live = None
            return False
        self.log(st)
        self.feed_journal(st)
        if not st.get('started') and not st.get('in_level'):
            self.status.config(text=_T('Игра найдена, забег не идёт'), fg=DIM)
            return False      # fall back to the save file view (shop planning in menus)
        ids = [B.norm_id(i) for i in (st.get('items') or []) if i]
        ctx = dict(gold=st.get('gold', 0), marks=st.get('marks', 0) or 0, level=st.get('level', 0) or 0,
                   stage=st.get('stage', 0) or 0, hp=st.get('hp', 0), teeth=st.get('teeth', 0) or 0,
                   started=True, visited=self.ctx.get('visited', []), room=st.get('room'))
        key = (tuple(ids), ctx['stage'], int(ctx['gold'] // 50), ctx['marks'], ctx['room'])
        if key != self.live_key:
            self.ids, self.ctx, self.live_key = ids, ctx, key
            self.mtime = now
            self.render()
            self.status.config(text=_T('ПАМЯТЬ ИГРЫ · стадия %d · золото %d · метки %d · ОЗ %.0f') % (
                ctx['stage'] + 1, ctx['gold'], ctx['marks'], ctx['hp']), fg=GOOD)
        self.render_choice(st)
        return True

    def feed_journal(self, st):
        if not self.journal or not self.options().get('journal', True):
            return
        extra = {}
        if self.esp is not None:
            extra['boss_name'] = getattr(self.esp, 'boss_name', None)
            rec = getattr(self.esp, 'rec', None)
            if rec is not None and rec.active and rec.dir:
                extra['rec'] = os.path.basename(rec.dir)
        try:
            self.journal.feed(st, extra)
        except Exception as ex:
            print('journal:', ex)

    def log(self, st):
        key = {k: v for k, v in st.items() if k not in ('t', 'distance', 'hp', 'gold')}
        if key == self.log_last:
            return
        self.log_last = key
        try:
            if self.log_path is None:
                d = os.path.join(B.ROOT, 'logs')
                os.makedirs(d, exist_ok=True)
                self.log_path = os.path.join(d, time.strftime('helper_%Y%m%d_%H%M%S.jsonl'))
            with open(self.log_path, 'a', encoding='utf-8') as f:
                f.write(json.dumps(st, ensure_ascii=False) + '\n')
        except Exception:
            pass

    def render_choice(self, st):
        opts, title = None, None
        rc = st.get('rune_choice') or {}
        if rc.get('items') and rc.get('can_choose') and not rc.get('picked'):
            opts = [B.norm_id(i) for i in rc['items'] if i]
            title = _T('Выбор постоянной руны (руны этажа уже сброшены)')
        else:
            # only gates AHEAD of the player: pooled gates keep stale items with segment 0
            seg = st.get('segment') or 0
            gates = [x for x in (st.get('gates') or []) if not x.get('entered') and (x.get('left') or x.get('right'))
                     and (x.get('segment') or 0) > seg]
            if gates:
                gate = min(gates, key=lambda x: x.get('segment') or 0)
                opts = [B.norm_id(gate.get('left')), B.norm_id(gate.get('right'))]
                title = _T('Ворота %d: левые / правые') % gate.get('segment', 0)
        sig = (title, tuple(opts or ()), tuple(self.ids), self.ctx.get('stage'))
        if sig == self.choice_sig:
            return
        self.choice_sig = sig
        for w in self.choice_rows.winfo_children():
            w.destroy()
        if not opts:
            self.choice_title.config(text=_T('Выбор: ждём ворота или руны'), fg=DIM)
            return
        ctx = dict(self.ctx)
        if title.startswith(_T('Выбор постоянной')):
            ctx['stage'] = (ctx.get('stage') or 0) + 1      # the rune is for the NEXT floor
        if title.startswith(_T('Ворота')):
            # gems stay for the whole run, gate runes only until the boss
            rows = B.gate_choice(self.cat, self.ids, ctx, [o for o in opts if o], segment=st.get('segment') or 0)
            for r in rows:
                if r.get('value') is not None:
                    r['delta'] = r['value']
                    r['reasons'] = list(r.get('reasons') or []) + [r.get('horizon', '')]
        else:
            rows = B.choose(self.cat, self.ids, ctx, [o for o in opts if o])
        self.choice_title.config(text=title, fg=ACC)
        side = {}
        if title.startswith(_T('Ворота')) and opts[0] != opts[1]:
            side = {opts[0]: _T('◀ ЛЕВЫЕ'), opts[1]: _T('ПРАВЫЕ ▶')}
        for n, r in enumerate(rows):
            best = n == 0 and r['delta'] is not None and len(rows) > 1
            fg = GOOD if best else FG
            head = '%s%s  %s' % ('★ ' if best else '   ', side.get(r['id'], ''), r['name'])
            delta = '' if r['delta'] is None else '  %+.0f' % r['delta']
            tk.Label(self.choice_rows, text=head + delta, bg='#202028', fg=fg, anchor='w',
                     font=('Segoe UI', 11, 'bold' if best else 'normal')).pack(fill='x')
            detail = ', '.join(r['bonuses'])
            if r.get('stats'):
                detail += '  →  ' + r['stats']
            if r['reasons']:
                detail += '  (' + '; '.join(r['reasons']) + ')'
            tk.Label(self.choice_rows, text='      ' + detail, bg='#202028', fg=DIM, anchor='w', justify='left',
                     wraplength=520).pack(fill='x')

    # ---------------------------------------------------------------- run journal
    def render_journal(self, force=False):
        j = self.journal
        if not j:
            return
        now = time.time()
        if not force and (j.changed == self.journal_seen or now - self.j_render_t < 3):
            return
        self.journal_seen, self.j_render_t = j.changed, now
        sel = self.j_tree.selection()
        sel_id = self.j_runs[sel[0]]['id'] if sel and sel[0] in self.j_runs else None
        self.j_rendering = True
        self.j_tree.delete(*self.j_tree.get_children())
        self.j_runs = {}
        runs = j.all_runs(tests=self.j_tests.get())
        best = max((r for r in runs if r['result'] != 'active'), key=RL.progress, default=None)
        for r in reversed(runs):
            tag = 'active' if r['result'] == 'active' else 'test' if r.get('tests') else 'best' if r is best else ''
            res = RL.RESULT_RU.get(r['result'], r['result']) + (_T(' (тест)') if r.get('tests') else '')
            iid = self.j_tree.insert('', 'end', text=time.strftime('%d.%m %H:%M', time.localtime(r['t0'])),
                                     tags=(tag,), values=(
                res, RL.where_text(r), '%d' % (r.get('play_s', 0) // 60), len(r.get('bosses', [])),
                ', '.join(self.cat.name(i) for i in RL.runes_of(self.cat, r))))
            self.j_runs[iid] = r
            if r['id'] == sel_id and self.j_view == sel_id:
                self.j_tree.selection_set(iid)
        self.j_rendering = False
        if self.j_view == 'analysis':
            self.show_analysis()
        else:
            self.show_run()

    def show_analysis(self):
        self.j_view = 'analysis'
        T = self.j_text
        T.config(state='normal')
        T.delete('1.0', 'end')
        w = RL.what_works(self.cat, self.journal.all_runs(tests=self.j_tests.get()))
        T.insert('end', _T('Забегов %d, встреч с боссом %d. ') % (w['n'], w['fights']), 'h')
        T.insert('end', _T('Сравнение идёт по моменту встречи с боссом: что было в сборке, когда он появился, '
                        'и прошёл ли забег дальше.\n'), 'dim')
        if w.get('best'):
            b = w['best']
            T.insert('end', _T('Лучший: %s, %s, руны: %s\n') % (
                time.strftime('%d.%m', time.localtime(b['t0'])), RL.where_text(b),
                ', '.join(self.cat.name(i) for i in RL.runes_of(self.cat, b)) or '—'), 'good')
        if w['stages']:
            T.insert('end', _T('\nБоссы\n'), 'h')
            for stg, won, n in w['stages']:
                T.insert('end', _T('  этаж %d: прошли %d из %d\n') % (stg + 1, won, n), 'good' if won * 2 >= n else 'bad')
        if w['rows']:
            T.insert('end', _T('\nРуны и тринкеты у босса (от 2 встреч)\n'), 'h')
            for x in w['rows']:
                tag = 'good' if x['edge'] >= 0.1 else 'bad' if x['edge'] <= -0.1 else 'info'
                T.insert('end', _T('  %s %s: %d из %d, %+.0f%% к обычному\n') % (
                    '✔' if tag == 'good' else '✖' if tag == 'bad' else '•', x['name'], x['won'], x['n'],
                    100 * x['edge']), tag)
            if w['fights'] < 20:
                T.insert('end', _T('  Встреч пока мало: это подсказка, а не вывод.\n'), 'dim')
        for stg, mix in w['gems']:
            T.insert('end', _T('\nКамни у босса этажа %d: прошли / не прошли (в среднем)\n') % (stg + 1), 'h')
            for g, ru in RL.GEM_RU.items():
                a, b = mix[True][g], mix[False][g]
                if a or b:
                    T.insert('end', '  %s: %.0f / %.0f\n' % (ru, a, b),
                             'good' if a > b * 1.2 + 1 else 'bad' if b > a * 1.2 + 1 else 'info')
        if w['where']:
            T.insert('end', _T('\nГде умирали: '), 'h')
            T.insert('end', ', '.join('%s ×%d' % kv for kv in w['where'].most_common()) + '\n', 'info')
        if w['killers']:
            T.insert('end', _T('Кто убивал: '), 'h')
            T.insert('end', ', '.join('%s ×%d' % kv for kv in w['killers'].most_common()) + '\n', 'info')
        T.config(state='disabled')

    def show_run(self, _e=None):
        if getattr(self, 'j_rendering', False):
            return
        sel = self.j_tree.selection()
        if not sel or sel[0] not in self.j_runs:
            return
        r = self.j_runs[sel[0]]
        self.j_view = r['id']
        cat = self.cat
        T = self.j_text
        T.config(state='normal')
        T.delete('1.0', 'end')
        T.insert('end', '%s · %s · %s\n' % (time.strftime('%d.%m.%Y %H:%M', time.localtime(r['t0'])),
                                          RL.RESULT_RU.get(r['result'], r['result']), RL.where_text(r)), 'h')
        T.insert('end', _T('В игре %d мин · золото до %d · ОЗ до %.0f%s\n') % (
            r.get('play_s', 0) // 60, r.get('gold_max', 0), r.get('hp_max', 0),
            _T(' · убил: %s') % r['killer'] if r.get('killer') else ''), 'info')
        for f in r.get('fights', []):
            name = next((b['name'] for b in r.get('bosses', []) if b['stage'] == f['stage'] and b.get('name')), None)
            T.insert('end', _T('  босс этажа %d%s: %s\n') % (f['stage'] + 1, ' (%s)' % name if name else '',
                                                         _T('пройден') if f['won'] else _T('не пройден')),
                     'good' if f['won'] else 'bad')
        if r.get('tests'):
            T.insert('end', _T('Тестовый забег: в анализ не входит.\n'), 'dim')
        cnt = Counter(RL.build_items(cat, r))
        for typ in ('rune', 'trinket', 'gem'):
            group = sorted(((i, n) for i, n in cnt.items() if cat.items.get(i, {}).get('typeName') == typ),
                           key=lambda x: -x[1])
            if group:
                T.insert('end', '\n%s (%d)\n' % (TYPE_RU[typ], sum(n for _, n in group)), 'h')
                T.insert('end', '  ' + ', '.join(cat.name(i) + (' ×%d' % n if n > 1 else '') for i, n in group)
                         + '\n', 'info')
        if r.get('recs'):
            T.insert('end', _T('\nЗаписи: ') + ', '.join(r['recs']) + '\n', 'dim')
        T.config(state='disabled')

    def current_city(self):
        v = self.city.get()
        for c, ru in B.CITY_RU.items():
            if ru == v:
                return c
        return B.guess_city(self.ctx) or 'rome'

    # ---------------------------------------------------------------- render
    def render(self):
        cat, ids, ctx = self.cat, self.ids, self.ctx
        when = _T('демо') if self.demo else time.strftime('%H:%M:%S', time.localtime(self.mtime or 0))
        if not ctx.get('started') and not ids:
            self.status.config(text=_T('Забег не идёт (сохранение %s). Показан пустой билд.') % when, fg=DIM)
        else:
            self.status.config(text=_T('Уровень %d · золото %d · метки %d · сохранение %s') % (
                ctx.get('level', 0) + 1, ctx.get('gold', 0), ctx.get('marks', 0), when), fg=FG)
        sc, s = B.score(cat, ids, ctx)
        self.summary.config(text=(
            _T('Урон %d (×%.2f)  выстр/с %.1f  пуль %d  пушки %.0f  пробит. %+d\n'
            'ОЗ %.0f  реген %.1f  броня %d  скорость %.2f\n'
            'Вес %+.0f%% → скорострельность %s\n'
            'Этаж %d: враги ~%d ОЗ · пуль на убийство %.1f · убийств/с %.2f · телом %.0f/мин\n'
            '%s')) % (
            s['damage'], s['mult'], s['rate'], s['shots'], s['cannons'], s['S']['pierce'],
            s['hp'], s['regen'], s['armor'], s['speed'],
            s['weight'], '%+.0f%%' % -s['weight'] if s['weight'] < 0 else '÷%.2f' % s['wdiv'], (ctx.get('stage') or 0) + 1, s['ehp'], s['bullets_per_kill'], s['kills'],
            s['body'], B.need_text(cat, ids, ctx)))
        # build
        self.build_tree.delete(*self.build_tree.get_children())
        cnt = Counter(ids)
        for typ in ('rune', 'trinket', 'gem'):
            group = [(i, n) for i, n in cnt.items() if cat.items.get(i, {}).get('typeName') == typ]
            if not group:
                continue
            g = self.build_tree.insert('', 'end', text='%s (%d)' % (TYPE_RU[typ], sum(n for _, n in group)),
                                       open=True)
            for i, n in sorted(group, key=lambda x: cat.name(x[0])):
                bon = ', '.join(cat.bonus_text(b) for b in cat.items[i]['bonuses'])
                self.build_tree.insert(g, 'end', text=cat.name(i), values=(n, bon))
        unknown = [i for i in cnt if i not in cat.items]
        if unknown:
            self.build_tree.insert('', 'end', text=_T('Неизвестно: ') + ', '.join(unknown))
        # synergies
        self.syn_text.config(state='normal')
        self.syn_text.delete('1.0', 'end')
        lines = B.synergies(cat, ids)
        if not lines:
            self.syn_text.insert('end', _T('Пока нечего показать: соберите хотя бы пару предметов.\n'), 'info')
        icon = {'good': '✔ ', 'bad': '✖ ', 'tip': '➜ ', 'info': '• '}
        for kind in ('good', 'bad', 'tip', 'info'):
            for k, line in lines:
                if k == kind:
                    self.syn_text.insert('end', icon[k] + line + '\n', k)
        self.syn_text.config(state='disabled')
        # shop
        city = self.current_city()
        rows = B.rank_shop(cat, ids, ctx, B.shop_items(cat, city))
        self.shop_tree.heading('#0', text=_T('Предмет (%s)') % B.CITY_RU.get(city, city))
        self.shop_tree.delete(*self.shop_tree.get_children())
        self.rows = {}
        rank = 0
        for r in rows:
            if self.only_afford.get() and not r['affordable']:
                continue
            tag = 'neg' if r['delta'] < 0 else ('top' if rank < 3 and r['affordable'] else '')
            if not r['affordable']:
                tag = 'poor'
            name = r['name'] + ('  ★' if r['rare'] else '') + (_T('  (куплено раньше)') if self.purchased.get(r['id']) else '')
            cur = _T('м') if r['currency'] == 'marks' else _T('з')
            iid = self.shop_tree.insert('', 'end', text=name, tags=(tag,), values=(
                '%d %s' % (r['price'], cur), '%+.0f' % r['delta'], '%+.1f' % (r['per1000'] or 0)))
            self.rows[iid] = r
            if r['affordable'] and r['delta'] > 0:
                rank += 1

    def show_offer(self, _e=None):
        sel = self.shop_tree.selection()
        if not sel or sel[0] not in self.rows:
            return
        r = self.rows[sel[0]]
        txt = _T('%s — %s\nБонусы: %s') % (r['name'], _T('по карману') if r['affordable'] else _T('не хватает'),
                                         ', '.join(r['bonuses']) or '—')
        if r['reasons']:
            txt += _T('\nПочему: ') + '; '.join(r['reasons'])
        self.offer_info.config(text=txt, fg=FG)


def selftest():
    """`KORRIDOR Helper.exe --selftest`: check the parts an exe build can lose (worker process, numpy, capstone,
    screenshots, game path) and write logs/selftest.txt. For diagnosing a player's machine."""
    import traceback
    out = []

    def step(name, fn):
        try:
            out.append('OK   %s: %s' % (name, fn()))
        except Exception as ex:
            out.append('FAIL %s: %s' % (name, ''.join(traceback.format_exception_only(type(ex), ex)).strip()))
    step('version', lambda: __import__('version').__version__)
    step('numpy', lambda: __import__('numpy').__version__)
    step('capstone', lambda: __import__('capstone').__version__)
    step('screenshot', lambda: 'size %s' % (__import__('PIL.ImageGrab', fromlist=['x']).grab((0, 0, 8, 8)).size,))

    def data():
        import update_data
        if update_data.outdated():
            update_data.rebuild()
            return 'extracted from the game'
        return 'up to date'
    step('game data', data)

    def planner():
        import concurrent.futures as CF
        import multiprocessing as MP
        import sim as SIM
        st = B.stats(B.Catalog(), [], dict(stage=0))
        en = [dict(ptr=i, name='Imp', pos=(SIM.LANE_X[i % 6], 0.0, 10.0 + i), hp=30, maxhp=30, slot=i % 6, vz=-6.0,
                   boss=False, size=1, money=0, troll=False, item=None, value=0.15, urgent=None) for i in range(120)]
        with CF.ProcessPoolExecutor(max_workers=1, mp_context=MP.get_context('spawn')) as ex:
            best, res = ex.submit(SIM.choose_spot, en, [], st, B.Catalog().settings, 900, 0.0, 0.0).result(timeout=60)
        return 'worker process answered, best x=%.2f' % best['x']
    step('planner worker', planner)
    step('game folder', lambda: __import__('gamepath').find())
    d = os.path.join(B.ROOT, 'logs')
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, 'selftest.txt'), 'w', encoding='utf-8') as f:
        f.write(time.strftime('%Y-%m-%d %H:%M:%S\n') + '\n'.join(out) + '\n')


def main():
    # log every kind of crash: Python errors in callbacks/threads and hard native crashes
    import faulthandler
    import threading
    import traceback
    d = os.path.join(B.ROOT, 'logs')
    os.makedirs(d, exist_ok=True)
    crash = open(os.path.join(d, 'helper_crash.txt'), 'a', encoding='utf-8')
    crash.write('\n=== start %s\n' % time.strftime('%Y-%m-%d %H:%M:%S'))
    crash.flush()
    faulthandler.enable(crash)

    def log_exc(*a):
        crash.write(time.strftime('%H:%M:%S ') + ''.join(traceback.format_exception(*a)) + '\n')
        crash.flush()
    sys.excepthook = log_exc
    threading.excepthook = lambda args: log_exc(args.exc_type, args.exc_value, args.exc_traceback)
    tk.Tk.report_callback_exception = lambda self, *a: log_exc(*a)
    try:
        # the game was patched? rebuild catalog / metadata / address cache before reading memory
        root = tk.Tk()
        root.withdraw()
        try:
            import update_data
            if update_data.outdated():
                splash = tk.Toplevel(root)
                splash.title('KORRIDOR Helper')
                splash.configure(bg=BG)
                splash.attributes('-topmost', True)
                tk.Label(splash, text=_T('Готовлю данные из файлов игры (около минуты).\n'
                                      'Это нужно при первом запуске и после обновлений KORRIDOR.'),
                         bg=BG, fg=FG, padx=24, pady=18, justify='left').pack()
                splash.update()
                crash.write('game updated: rebuilding data...\n')
                crash.flush()
                update_data.rebuild()
                crash.write('rebuilt data for a new game version\n')
                try:
                    import selfcheck
                    res = selfcheck.run()
                    selfcheck.save(res)
                    STARTUP_NOTICE[:] = list(selfcheck.summary(res))
                    crash.write('selfcheck: %d errors, %d warnings\n' % (len(res['errors']), len(res['warns'])))
                except Exception as ex:
                    crash.write('selfcheck failed: %s\n' % ex)
        except Exception as ex:
            crash.write('update check failed: %s\n' % ex)
        crash.flush()
        for w in root.winfo_children():
            w.destroy()                              # the splash
        if not os.path.exists(os.path.join(B.ROOT, 'data', 'catalog.json')):
            from tkinter import messagebox
            messagebox.showerror('KORRIDOR Helper', _T('Не нашёл игру KORRIDOR и не смог подготовить данные.\n\n'
                                 'Запустите игру и откройте помощник снова или впишите путь к папке игры '
                                 '(где лежит GameAssembly.dll) в config\\game_path.txt.\n\n'
                                 'Подробности: logs\\helper_crash.txt'))
            return
        root.deiconify()
        App(root, demo='--demo' in sys.argv)
        root.lift()
        root.focus_force()
        root.mainloop()
    except Exception:
        # pythonw has no console: keep the error where the user (and we) can find it
        import traceback
        d = os.path.join(B.ROOT, 'logs')
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, 'helper_error.txt'), 'a', encoding='utf-8') as f:
            f.write(time.strftime('%Y-%m-%d %H:%M:%S\n') + traceback.format_exc() + '\n')
        raise


if __name__ == '__main__':
    import multiprocessing
    multiprocessing.freeze_support()      # the exe build: worker processes (planner) start through this same exe
    try:
        import updater
        updater.cleanup()                 # files moved aside by the last update
    except Exception:
        pass
    if '--selftest' in sys.argv:
        selftest()
    else:
        main()
