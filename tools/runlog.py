"""Run journal (read-only): one record per run - build, how far it got, what ended it.

Fed with the live state the helper already reads every tick (live.Live.read()). Never writes to the game.
Stored in runs/journal.json. On first start it is filled from the helper logs (logs/helper_*.jsonl).

python tools/runlog.py            print the journal and the "what works" summary
python tools/runlog.py --rebuild  rebuild from the helper logs (runs recorded live keep their extra details)
"""
import glob
import json
import os
import sys
import time
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import builder as B  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import ROOT  # noqa: E402
from i18n import T as _T  # noqa: E402
PATH = os.path.join(ROOT, 'runs', 'journal.json')
BOSS_SEGMENT = 31
RESULT_RU = {'defeat': _T('смерть'), 'quit': _T('выход'), 'unknown': '?', 'active': _T('идёт')}


def progress(run):
    """Floors cleared + how far into the current floor (0.9 = reached the boss, 0.95+ = boss half dead)."""
    p = run.get('stage_max', 0) or 0
    if run.get('in_boss'):
        return p + 0.9
    return p + 0.85 * min(run.get('seg', 0) or 0, BOSS_SEGMENT) / BOSS_SEGMENT


def where_text(run):
    s = _T('этаж %d') % ((run.get('stage_max') or 0) + 1)
    if run.get('in_boss'):
        return s + _T(', босс') + (' (%s)' % run['boss_name'] if run.get('boss_name') else '')
    return s + _T(', отрезок %d/%d') % (min(run.get('seg') or 0, BOSS_SEGMENT), BOSS_SEGMENT)


def _counts(lst):
    return {e.get('str'): e.get('n', 0) for e in lst or [] if isinstance(e, dict)}


def read_save_counters():
    try:
        s = json.load(open(B.SAVE_PATH, encoding='utf-8'))
    except Exception:
        return None
    return dict(killed_by=_counts(s.get('KilledByEnemyListString')), killed=_counts(s.get('KilledEnemyListString')))


class Journal:
    def __init__(self, path=PATH, use_save=True):
        self.path, self.use_save = path, use_save
        self.runs, self.cur = [], None
        self.dirty_t = 0.0
        self.changed = 0                     # bumps on every visible change (the window re-renders on it)
        if path and os.path.exists(path):
            d = self._read()
            if d is None:
                # unreadable: keep it aside instead of overwriting it with an empty journal
                try:
                    os.replace(path, path + '.bad-%d' % int(time.time()))
                except OSError:
                    pass
            else:
                self.runs, self.cur = d.get('runs', []), d.get('current')

    # ------------------------------------------------------------------ storage
    def _read(self):
        try:
            return json.load(open(self.path, encoding='utf-8'))
        except (OSError, ValueError):
            return None

    def save(self):
        """Merge with what is on disk (by run id) before writing: another helper window may have added runs."""
        if not self.path:
            self.dirty_t = 0.0
            return
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        disk = self._read() if os.path.exists(self.path) else None
        if disk:
            mine = {r['id'] for r in self.runs}
            cur_id = self.cur['id'] if self.cur else None
            extra = [r for r in disk.get('runs', []) if r.get('id') not in mine and r.get('id') != cur_id]
            if extra:
                self.runs = sorted(self.runs + extra, key=lambda r: r.get('t0', 0))
        seen, uniq = set(), []
        for r in reversed(self.runs):                  # one record per run id (the newest copy wins)
            if r.get('id') not in seen:
                seen.add(r.get('id'))
                uniq.append(r)
        self.runs = uniq[::-1]
        tmp = '%s.%d.tmp' % (self.path, os.getpid())
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(dict(runs=self.runs, current=self.cur), f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)
        self.dirty_t = 0.0

    def _touch(self, now, important=False):
        self.changed += 1
        if important:
            self.save()
        elif not self.dirty_t:
            self.dirty_t = now

    # ------------------------------------------------------------------ run lifecycle
    def _start(self, st, now):
        base = read_save_counters() if self.use_save else None
        self.cur = dict(id=time.strftime('%Y%m%d_%H%M%S', time.localtime(now)), t0=now, t_last=now, play_s=0.0,
                        result='active', stage_max=st.get('stage') or 0, level_max=st.get('level') or 0, seg=0,
                        in_boss=False, boss_name=None, bosses=[], items=[], items_peak=[], gold_max=0.0,
                        hp_max=0.0, killer=None, tests=False, recs=[], state=None,
                        seg_first=(st.get('segment') or 0) if st.get('in_level') else 0,   # from the menu = fresh
                        base=base, source='live' if self.use_save else 'logs')
        self._touch(now, True)

    def _finish(self, result, now):
        r = self.cur
        r['result'], r['t1'] = result, r.get('t_last', now)
        if r.get('play_s', 0) < 60 and len(r.get('items_peak') or []) < 3 and not r.get('fights'):
            self.cur = None                    # started and dropped at once: not a run worth keeping
            self._touch(now, True)
            return
        r['pending_killer'] = result == 'defeat' and r.get('base') is not None and self.use_save
        r['pending_t'] = now
        if not r['pending_killer']:
            r.pop('base', None)
        self.runs.append(r)
        self.cur = None
        self._touch(now, True)

    def _resolve_pending(self, now):
        """The game writes who killed you into the save a moment after the death: diff it with the run start."""
        for r in self.runs[-3:]:
            if not r.get('pending_killer'):
                continue
            c = read_save_counters()
            base = r.get('base') or {}
            if c:
                kb = {k: n - base.get('killed_by', {}).get(k, 0) for k, n in c['killed_by'].items()}
                hit = [k for k, n in kb.items() if n > 0]
                if hit:
                    r['killer'] = hit[0]
                    kd = {k: n - base.get('killed', {}).get(k, 0) for k, n in c['killed'].items()}
                    named = [b.get('name') for b in r['bosses']]
                    if not any(named):
                        bosses = [k for k, n in kd.items() if n > 0 and k in KNOWN_BOSSES]
                        for b, name in zip(r['bosses'], bosses):
                            b['name'] = name
            if r.get('killer') or now - r.get('pending_t', now) > 60:
                r.pop('pending_killer', None)
                r.pop('base', None)
                r.pop('pending_t', None)
                self._touch(now, True)

    # ------------------------------------------------------------------ feed
    def feed(self, st, extra=None, now=None):
        """st = live.Live.read() result. extra: boss_name (seen on screen), tests (F6/F9/F10 used), rec (dir)."""
        now = now or st.get('t') or time.time()
        extra = extra or {}
        if self.use_save and self.runs and self.runs[-1].get('pending_killer'):
            self._resolve_pending(now)
        started, state = st.get('started'), st.get('state')
        if started is None and not st.get('in_level'):
            return                                   # nothing readable (game loading / closed)
        r = self.cur
        items = [B.norm_id(i) for i in st.get('items') or [] if i]
        stage = st.get('stage') or 0
        if r and state == 'defeat':
            self._finish('defeat', now)
            return
        if r and not started:
            self._finish('defeat' if r.get('state') == 'defeat' else 'quit', now)
            return
        if not started:
            return
        if r:
            gap = now - r['t_last']
            restarted = (stage < r['stage_max'] or gap > 12 * 3600
                         or (not items and len(r['items']) >= 3 and stage == 0 and r['stage_max'] == 0
                             and state not in ('choosePermanentRune', 'win')))
            if restarted:
                self._finish('quit' if gap < 12 * 3600 else 'unknown', now)
                r = None
        if r is None:
            if state == 'defeat':
                return
            self._start(st, now)
            r = self.cur
        # ---- update
        dt = now - r['t_last']
        if 0 < dt < 60 and state in ('play', 'boss'):
            r['play_s'] += dt
        r['t_last'] = now
        important = False
        if stage > r['stage_max']:
            r['stage_max'], r['seg'], r['in_boss'], r['boss_name'] = stage, 0, False, None
            important = True
        r['level_max'] = max(r['level_max'], st.get('level') or 0)
        seg = st.get('segment')
        if seg is not None and st.get('in_level') and stage == r['stage_max'] and state not in ('choosePermanentRune',):
            if seg > r['seg'] or (seg < r['seg'] and not r['in_boss']):
                r['seg'] = seg
        if st.get('boss') and state in ('boss', 'cinematic', 'pause') and stage == r['stage_max']:
            if not r['in_boss']:
                important = True
                r.setdefault('fights', []).append(dict(stage=stage, items=items or r['items'], won=False,
                                                       t=round(r['play_s'])))
                if r['play_s'] < 90 and stage == 0 and r.get('seg_first') is not None and r['seg_first'] <= 1:
                    r['tests'] = True          # boss half a minute after a FRESH start = F9 test jump
                    # (a helper opened in the middle of a run sees only its end: that is not a test)
            r['in_boss'] = True
        if extra.get('boss_name') and r['in_boss']:
            r['boss_name'] = extra['boss_name']
        if state == 'win' and not any(b['stage'] == stage for b in r['bosses']):
            r['bosses'].append(dict(stage=stage, name=r.get('boss_name'), t=round(r['play_s'])))
            for f in r.get('fights', []):
                if f['stage'] == stage:
                    f['won'] = True
            important = True
        if items:
            if items != r['items']:
                r['items'] = items
                self.changed += 1
            if len(items) >= len(r['items_peak']):
                r['items_peak'] = items
        r['gold_max'] = max(r['gold_max'], st.get('gold') or 0)
        r['hp_max'] = max(r['hp_max'], st.get('hp') or 0)
        if extra.get('tests') and not r['tests']:
            r['tests'] = important = True
        rec = extra.get('rec')
        if rec and rec not in r['recs']:
            r['recs'].append(rec)
            important = True
        if state != r['state']:
            r['state'] = state
        self._touch(now, important)
        if self.dirty_t and now - self.dirty_t > 15:
            self.save()

    # ------------------------------------------------------------------ analysis
    def all_runs(self, tests=False):
        rs = list(self.runs) + ([self.cur] if self.cur else [])
        return [r for r in rs if tests or not r.get('tests')]


KNOWN_BOSSES = {'Philip the Fair', 'Hugh of Semur', 'Simon and Amaury', 'Philip and Joan', 'Bernard of Clairvaux',
                'Sloth'}


def build_items(cat, run):
    """The build as it stood at its biggest (the game removes some items at the permanent-rune choice)."""
    return run.get('items_peak') or run.get('items') or []


def runes_of(cat, run):
    ids = set(build_items(cat, run)) | set(run.get('items') or [])
    return sorted(i for i in ids if cat.items.get(i, {}).get('typeName') == 'rune')


GEM_RU = {'gem_damage': _T('урон'), 'gem_reload': _T('скорострельность'), 'gem_armor': _T('броня'), 'gem_regen': _T('реген'),
          'gem_holy': _T('святость')}


def what_works(cat, runs, min_fights=2):
    """Boss fights are the checkpoints: what the build held when the boss came, and did the run get past it.
    Comparing at the same checkpoint avoids "long runs simply collect more items"."""
    done = [r for r in runs if r.get('result') != 'active']
    fights = [(r, f) for r in runs for f in r.get('fights', []) if f['won'] or r.get('result') != 'active']
    out = dict(n=len(done), fights=len(fights), rows=[], stages=[], gems=[],
               killers=Counter(r['killer'] for r in done if r.get('killer')),
               where=Counter((_T('босс этажа %d') % (r['stage_max'] + 1)) if r.get('in_boss') else
                             (_T('этаж %d до босса') % (r['stage_max'] + 1)) for r in done if r.get('result') == 'defeat'),
               best=max(done, key=progress) if done else None)
    if not fights:
        return out
    base = sum(f['won'] for _, f in fights) / len(fights)
    out['base'] = base
    for stg in sorted({f['stage'] for _, f in fights}):
        fs = [f for _, f in fights if f['stage'] == stg]
        out['stages'].append((stg, sum(f['won'] for f in fs), len(fs)))
    # stage-adjusted: a win against the first boss means less than against the third
    rate = {stg: w / n for stg, w, n in out['stages']}
    per = defaultdict(list)
    for _, f in fights:
        for i in set(f['items']):
            if cat.items.get(i, {}).get('typeName') in ('rune', 'trinket'):
                per[i].append(f)
    for i, fs in per.items():
        if len(fs) < min_fights:
            continue
        won = sum(f['won'] for f in fs)
        exp = sum(rate[f['stage']] for f in fs)
        out['rows'].append(dict(id=i, name=cat.name(i), type=cat.items[i]['typeName'], n=len(fs), won=won,
                                edge=(won - exp) / len(fs)))
    out['rows'].sort(key=lambda x: (-x['edge'] * min(x['n'], 4), -x['n']))
    # gem mix at the boss: won vs lost fights, same stage only (gems pile up with every floor)
    for stg, w, n in out['stages']:
        if not 0 < w < n:
            continue
        mix = {}
        for won in (True, False):
            fs = [f for _, f in fights if f['stage'] == stg and f['won'] == won]
            c = Counter()
            for f in fs:
                c.update(i for i in f['items'] if i in GEM_RU)
            mix[won] = {g: c[g] / len(fs) for g in GEM_RU}
        out['gems'].append((stg, mix))
    return out


def rebuild_from_logs(journal, log_dir=os.path.join(ROOT, 'logs')):
    """Replay the helper's state logs (every change of state) into a journal without live extras."""
    tmp = Journal(path=None, use_save=False)          # in memory only
    tmp.runs, tmp.cur = [], None
    for p in sorted(glob.glob(os.path.join(log_dir, 'helper_*.jsonl'))):
        for line in open(p, encoding='utf-8'):
            try:
                st = json.loads(line)
            except Exception:
                continue
            if 't' in st and 'error' not in st:
                tmp.feed(st, now=st['t'])
    # a run still "active" at the end of the logs is only active if the live journal agrees
    log_runs = tmp.runs + ([tmp.cur] if tmp.cur else [])
    live = [r for r in journal.runs if r.get('source') == 'live']
    if journal.cur and journal.cur.get('source') == 'live':
        live.append(journal.cur)

    def overlaps(r):
        a0, a1 = r['t0'], r.get('t1', r['t_last'])
        return any(a0 <= l_.get('t1', l_['t_last']) and l_['t0'] <= a1 for l_ in live)
    merged = [r for r in log_runs if not overlaps(r)]
    for r in merged:
        if r is tmp.cur:
            r['result'] = 'unknown'
            r['t1'] = r['t_last']
    journal.runs = sorted(merged + [r for r in journal.runs if r.get('source') == 'live'], key=lambda r: r['t0'])
    journal.save()
    return journal


def load():
    j = Journal()
    if not os.path.exists(PATH):
        rebuild_from_logs(j)
    return j


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    j = Journal()
    if '--rebuild' in sys.argv or not os.path.exists(PATH):
        rebuild_from_logs(j)
    cat = B.Catalog()
    tests = '--tests' in sys.argv
    for r in j.all_runs(tests=True):
        print(_T('%s  %-6s %-30s %3d мин  %2d предм.  боссы %d  %s%s  руны: %s') % (
            time.strftime('%d.%m %H:%M', time.localtime(r['t0'])), RESULT_RU.get(r['result'], r['result']),
            where_text(r), r.get('play_s', 0) / 60, len(build_items(cat, r)), len(r.get('bosses', [])),
            r.get('killer') or '', _T(' [тест]') if r.get('tests') else '',
            ', '.join(cat.name(i) for i in runes_of(cat, r))))
    w = what_works(cat, j.all_runs(tests=tests))
    print(_T('\nзабегов %d, встреч с боссом %d') % (w['n'], w['fights']))
    for stg, won, n in w['stages']:
        print(_T('  босс этажа %d: прошли %d из %d') % (stg + 1, won, n))
    for x in w['rows'][:20]:
        print(_T('  %-28s у босса %d раз, прошли %d, %+.0f%% к обычному') % (x['name'], x['n'], x['won'], 100 * x['edge']))
    for stg, mix in w['gems']:
        print(_T('  камни у босса этажа %d (прошли / нет):') % (stg + 1),
              ', '.join('%s %.0f/%.0f' % (GEM_RU[g], mix[True][g], mix[False][g]) for g in GEM_RU))
    print(_T('где умирали:'), dict(w['where']))
    print(_T('кто убивал:'), dict(w['killers']))


if __name__ == '__main__':
    main()
