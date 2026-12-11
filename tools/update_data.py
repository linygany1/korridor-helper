"""Rebuild everything derived from the game files when the game was updated (read-only on the game).

Checks GameAssembly.dll size against data/klass_slots.json; on mismatch re-dumps metadata, catalog,
PlayerSettings and the class-slot cache. Usage: python tools/update_data.py [--force]
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import ROOT  # noqa: E402
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gamepath  # noqa: E402
GAME = gamepath.find() or ''
DATA = os.path.join(GAME, 'KORRIDOR_Data')


def outdated():
    if not GAME:
        return False                  # game folder not found: keep the data we ship / have
    for need in ('catalog.json', 'player_settings.json', 'text_KORRIDOR_Textual_Content.csv'):
        if not os.path.exists(os.path.join(ROOT, 'data', need)):
            return True               # first run of a fresh install: the data is made from the player's own game
    try:                              # catalog made by an older parser (e.g. before 1.0.7 read prices shifted)
        import extract_catalog
        with open(os.path.join(ROOT, 'data', 'catalog.json'), encoding='utf-8') as f:
            if json.load(f).get('format', 1) < extract_catalog.CATALOG_FORMAT:
                return True
    except Exception:
        return True
    try:
        cached = json.load(open(os.path.join(ROOT, 'data', 'klass_slots.json')))['dll_size']
    except Exception:
        return True
    return cached != os.path.getsize(os.path.join(GAME, 'GameAssembly.dll'))


def rebuild():
    # keep the previous catalog: selfcheck.py reports what the update changed
    cur = os.path.join(ROOT, 'data', 'catalog.json')
    if os.path.exists(cur):
        import shutil
        shutil.copyfile(cur, os.path.join(ROOT, 'data', 'catalog_prev.json'))
    # every step runs inside this process: an exe build has no separate python.exe to start scripts with
    import contextlib
    import io
    import json as _json
    import traceback
    dump_dir = os.path.join(ROOT, 'dump')
    data_dir = os.path.join(ROOT, 'data')
    types_json = os.path.join(dump_dir, 'types.json')
    os.makedirs(data_dir, exist_ok=True)

    def metadata():
        import dump_metadata
        dump_metadata.main(os.path.join(DATA, 'il2cpp_data', 'Metadata', 'global-metadata.dat'), dump_dir)

    def catalog():
        import extract_catalog
        extract_catalog.main(DATA, types_json, os.path.join(data_dir, 'catalog.json'))

    def settings():
        import player_settings
        res = player_settings.decode(DATA, types_json)
        with open(os.path.join(data_dir, 'player_settings.json'), 'w', encoding='utf-8') as f:
            _json.dump(res, f, indent=1)

    def text():
        import extract_text
        extract_text.main(DATA, os.path.join(data_dir, 'text_KORRIDOR_Textual_Content.csv'))

    def slots():
        import memreader
        memreader.build_slot_cache()

    for name, step in (('dump_metadata', metadata), ('extract_catalog', catalog), ('player_settings', settings),
                       ('extract_text', text), ('memreader slots', slots)):
        try:
            with contextlib.redirect_stdout(io.StringIO()):          # the steps print progress for the console
                step()
        except BaseException as ex:                                   # SystemExit included
            raise RuntimeError('%s failed: %s' % (name, ''.join(traceback.format_exception_only(type(ex), ex)).strip()))

if __name__ == '__main__':
    if '--force' in sys.argv or outdated():
        rebuild()
        print('rebuilt for the new game version')
    else:
        print('up to date')
