"""Rebuild everything derived from the game files when the game was updated (read-only on the game).

Checks GameAssembly.dll size against data/klass_slots.json; on mismatch re-dumps metadata, catalog,
PlayerSettings and the class-slot cache. Usage: python tools/update_data.py [--force]
"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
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
    py = sys.executable
    tools = os.path.join(ROOT, 'tools')
    steps = [
        [py, '-I', os.path.join(tools, 'dump_metadata.py'),
         os.path.join(DATA, 'il2cpp_data', 'Metadata', 'global-metadata.dat'), os.path.join(ROOT, 'dump')],
        [py, '-I', os.path.join(tools, 'extract_catalog.py'), DATA, os.path.join(ROOT, 'dump', 'types.json'),
         os.path.join(ROOT, 'data', 'catalog.json')],
        [py, '-I', os.path.join(tools, 'player_settings.py'), DATA, os.path.join(ROOT, 'dump', 'types.json'),
         os.path.join(ROOT, 'data', 'player_settings.json')],
        [py, '-I', os.path.join(tools, 'extract_text.py'), DATA,
         os.path.join(ROOT, 'data', 'text_KORRIDOR_Textual_Content.csv')],
        [py, os.path.join(tools, 'memreader.py'), '--rebuild-only'],
    ]
    os.makedirs(os.path.join(ROOT, 'data'), exist_ok=True)
    # the address-cache step disassembles with capstone, which may live in the user site-packages: pass the
    # folders this process can import from (a .bat launch does not always add the user site by itself)
    env = dict(os.environ)
    env['PYTHONPATH'] = os.pathsep.join(p for p in sys.path if p and 'site-packages' in p)
    for s in steps:
        r = subprocess.run(s, cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                           text=True, errors='replace')
        if r.returncode:
            name = os.path.basename(s[2] if s[1] == '-I' else s[1])
            raise RuntimeError('%s failed: %s' % (name, (r.stderr or '').strip()[-800:]))


if __name__ == '__main__':
    if '--force' in sys.argv or outdated():
        rebuild()
        print('rebuilt for the new game version')
    else:
        print('up to date')
