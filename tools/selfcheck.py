"""Self-check after a game update: is everything the helper relies on still there?

Automatic, no game files leave the machine:
  1. every (Class, field) the code reads from memory still exists in the game metadata (scanned from tools/*.py);
  2. catalog sanity: items, shops, boss patterns, catacomb map;
  3. what changed against the previous catalog (items added / removed / repriced / rebalanced);
  4. NEW things the helper has no model for: bonus types without a value, boss abilities without a warning;
  5. (optional) the running game: memory reading works (state, save, a level when you are in one).
Result: logs/selfcheck.txt + a short summary for the helper's status line. `python tools/selfcheck.py [--live]`
"""
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import ROOT  # noqa: E402
TOOLS = os.path.join(ROOT, 'tools')
sys.path.insert(0, TOOLS)
from i18n import T as _T  # noqa: E402

FIELD_RE = [re.compile(r"\b(?:num|ptr|off|static|fields)\(\s*[^,()]*,?\s*'(\w+)',\s*'(\w+)'"),
            re.compile(r"\b(?:off|static)\(\s*'(\w+)',\s*'(\w+)'")]
SKIP_CLASSES = {'ItemConfig'}            # read through learned subclasses as well; checked via the catalog


def _index():
    """Packed with the exe (no .py sources there): fields and bonus names scanned at build time."""
    from paths import BUNDLE
    try:
        return json.load(open(os.path.join(BUNDLE, 'selfcheck_index.json'), encoding='utf-8'))
    except (OSError, ValueError):
        return None


def _sources(names):
    return ''.join(open(os.path.join(TOOLS, n), encoding='utf-8').read() for n in names
                   if os.path.exists(os.path.join(TOOLS, n)))


def _bonus_from_source(src):
    return set(re.findall(r"S\[\s*'(\w+)'\s*\]", src)) | set(re.findall(r"S\.get\(\s*'(\w+)'", src))


def write_index(path):
    """Build step: save what the checks would scan from the sources."""
    json.dump(dict(fields=sorted(used_fields(force_source=True)),
                   bonus=sorted(_bonus_from_source(_sources(('builder.py', 'sim.py'))))),
              open(path, 'w', encoding='utf-8'))


def used_fields(force_source=False):
    """(Class, field) pairs the runtime code reads, scanned from the source (dev tools excluded)."""
    if not force_source and not glob.glob(os.path.join(TOOLS, '*.py')):
        idx = _index()
        return {tuple(p) for p in idx['fields']} if idx else set()
    pairs = set()
    for p in glob.glob(os.path.join(TOOLS, '*.py')):
        src = open(p, encoding='utf-8').read()
        for rx in FIELD_RE:
            for cls, field in rx.findall(src):
                if cls[0].isupper() and cls not in SKIP_CLASSES:
                    pairs.add((cls, field))
    return pairs


def metadata_fields():
    js = json.load(open(os.path.join(ROOT, 'dump', 'types.json'), encoding='utf-8'))
    types = {}
    for t in js:
        if t['image'] == 'Assembly-CSharp.dll':
            types[t['type']] = t
    return types


def has_field(types, cls, field):
    seen = 0
    while cls in types and seen < 10:
        if field in types[cls]['fields']:
            return True
        cls = types[cls]['parent']
        seen += 1
    return False


def known_bonus_types(cat):
    """Bonus types the scoring understands: read in stats()/sim, valued as special effects, or linked by rules."""
    src = _sources(('builder.py', 'sim.py'))
    known = _bonus_from_source(src) if src else set((_index() or {}).get('bonus', []))
    R = cat.rules
    known |= set(R.get('special', {})) | set(R.get('needs', {})) | set(R.get('gemBuffTarget', {}))
    import builder as B
    known |= B.HOLY_ON | B.BLOOD_ON | B.BLOOD_NEEDS
    return known


def run(live=False):
    errors, warns, notes = [], [], []
    import builder as B
    import boss as BS
    try:
        cat = B.Catalog()
    except Exception as ex:
        return dict(errors=[_T('каталог не читается: %s') % ex], warns=[], notes=[])
    # 1. fields
    try:
        types = metadata_fields()
        missing = sorted('%s.%s' % p for p in used_fields() if p[0] in types and not has_field(types, *p))
        gone = sorted({p[0] for p in used_fields() if p[0] not in types and not p[0].startswith(('List', 'System'))})
        if missing:
            errors.append(_T('в игре больше нет полей: ') + ', '.join(missing))
        if gone:
            warns.append(_T('классы не найдены в метаданных (может быть Unity/не Assembly-CSharp): ') + ', '.join(gone))
    except FileNotFoundError:
        warns.append(_T('нет dump/types.json: проверка полей пропущена (запустите update_data.py --force)'))
    # 2. catalog sanity
    if len(cat.items) < 100:
        errors.append(_T('в каталоге мало предметов: %d') % len(cat.items))
    bad = [i for i, it in cat.items.items() if it['price'] < 0 or it['price'] > 1e6]
    if bad:
        errors.append(_T('странные цены: %s') % ', '.join(bad[:8]))
    if len(cat.shops) < 5:
        warns.append(_T('магазинов в каталоге: %d') % len(cat.shops))
    cata = cat.catacombs or {}
    if not cata.get('doors') or not cata.get('starts'):
        warns.append(_T('карта катакомб не извлеклась: маршрут не будет работать'))
    # 3. changes against the previous catalog
    prev_p = os.path.join(ROOT, 'data', 'catalog_prev.json')
    if os.path.exists(prev_p):
        try:
            prev = {i['id']: i for i in json.load(open(prev_p, encoding='utf-8'))['items']}
            cur = {i['id']: i for i in json.load(open(os.path.join(ROOT, 'data', 'catalog.json'),
                                                     encoding='utf-8'))['items']}
            added, removed = sorted(set(cur) - set(prev)), sorted(set(prev) - set(cur))
            changed = sorted(k for k in set(cur) & set(prev)
                             if (cur[k]['price'], cur[k]['bonuses'], cur[k]['currency']) !=
                             (prev[k]['price'], prev[k]['bonuses'], prev[k]['currency']))
            if added:
                notes.append(_T('новые предметы: ') + ', '.join(cat.name(i) for i in added))
            if removed:
                notes.append(_T('убраны предметы: ') + ', '.join(removed))
            if changed:
                notes.append(_T('изменены (цена/бонусы): ') + ', '.join(cat.name(i) for i in changed))
        except Exception as ex:
            warns.append(_T('сравнение с прошлым каталогом не удалось: %s') % ex)
    # 4. new mechanics without a model
    known = known_bonus_types(cat)
    used = {}
    for i, it in cat.items.items():
        for b in it['bonuses']:
            used.setdefault(b['type'], []).append(i)
    unknown = {t: ids for t, ids in used.items() if t not in known and not str(t).isdigit()}
    if unknown:
        warns.append(_T('бонусы без оценки (помощник считает их нулём): ') + '; '.join(
            '%s (%s)' % (t, ', '.join(cat.name(i) for i in ids[:3])) for t, ids in sorted(unknown.items())))
    abilities = set(cat.enums.get('BossAbility', {}).values())
    handled = {'none', 'hughCloseWalls', 'joanVomit'} | set(BS.ZONES) | {BS.ability_key(a) for a in abilities
                                                                          if BS.ability_key(a) in BS.DAMAGE}
    new_ab = sorted(a for a in abilities if a not in handled and BS.ability_key(a) not in handled)
    if new_ab:
        warns.append(_T('атаки боссов без предупреждения: ') + ', '.join(new_ab))
    # 5. the running game
    if live:
        try:
            import live as L
            lv = L.Live()
            lv.attach()
            st = lv.read()
            if st.get('started') is None:
                errors.append(_T('игра запущена, но сохранение в памяти не читается (Data.saveFile)'))
            else:
                notes.append(_T('память игры читается: забег %s') % (_T('идёт') if st.get('started') else _T('не идёт')))
            if st.get('in_level') and st.get('state') is None:
                errors.append(_T('уровень идёт, но MainManager не читается'))
        except Exception as ex:
            notes.append(_T('игра не запущена: живая проверка пропущена (%s)') % str(ex)[:60])
    return dict(errors=errors, warns=warns, notes=notes)


def report(res):
    lines = []
    for k, title in (('errors', _T('ОШИБКИ')), ('warns', _T('Предупреждения')), ('notes', _T('Изменения'))):
        if res[k]:
            lines.append(title + ':')
            lines += ['  - ' + x for x in res[k]]
    return '\n'.join(lines) or _T('Всё в порядке.')


def summary(res):
    if res['errors']:
        return _T('после обновления игры есть ошибки: подробности в logs\\selfcheck.txt'), 'bad'
    if res['warns']:
        return _T('игра обновилась: есть новое без оценки (logs\\selfcheck.txt)'), 'warn'
    return None, 'ok'


def save(res):
    os.makedirs(os.path.join(ROOT, 'logs'), exist_ok=True)
    import time
    with open(os.path.join(ROOT, 'logs', 'selfcheck.txt'), 'w', encoding='utf-8') as f:
        f.write(time.strftime('%Y-%m-%d %H:%M:%S\n') + report(res) + '\n')


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    if '--index' in sys.argv:
        write_index(sys.argv[sys.argv.index('--index') + 1])
        sys.exit(0)
    r = run(live='--live' in sys.argv)
    save(r)
    print(report(r))
    sys.exit(1 if r['errors'] else 0)
