"""Build the release archive: dist/KORRIDOR-Helper-<version>.zip

Only what a player needs: the helper, its runtime modules, the extracted game data and default config.
No recordings, logs, journal, personal settings or developer tools.
python tools/make_release.py
"""
import os
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from version import __version__  # noqa: E402

TOOLS = ['build_helper', 'builder', 'runlog', 'esp', 'live', 'memreader', 'unitynative', 'overlay', 'recorder', 'sim',
         'boss', 'heapscan', 'update_data', 'gamepath', 'selfcheck', 'updater', 'il2cpp_code', 'dump_metadata', 'extract_catalog', 'extract_text',
         'player_settings', 'unity_assets', 'version']
FILES = ['KORRIDOR Helper.bat', 'install.bat', 'README.md', 'README.ru.md', 'CHANGELOG.md', 'requirements.txt', 'config/build_rules.json',
         'config/update.json']
# no game data in the release: catalog, texts and address cache are extracted from the player's own game on first run
EMPTY_DIRS = ['logs', 'runs', 'recordings', 'dump', 'data']


def main():
    import selfcheck
    res = selfcheck.run()
    selfcheck.save(res)
    print(selfcheck.report(res))
    if res['errors']:
        print('Self-check failed: no release.')
        sys.exit(1)
    name = 'KORRIDOR-Helper-%s' % __version__
    out = os.path.join(ROOT, 'dist', name + '.zip')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    missing = []
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for rel in FILES + ['tools/%s.py' % t for t in TOOLS]:
            src = os.path.join(ROOT, rel)
            if not os.path.exists(src):
                missing.append(rel)
                continue
            z.write(src, '%s/%s' % (name, rel))
        for d in EMPTY_DIRS:
            z.writestr('%s/%s/' % (name, d), '')
    if missing:
        print('MISSING:', missing)
        sys.exit(1)
    print(out, '%.1f MB' % (os.path.getsize(out) / 1e6))
    if '--publish' in sys.argv:
        publish(out)


def notes_for(version):
    """The CHANGELOG.md section of this version: it becomes the release text users see before updating."""
    try:
        text = open(os.path.join(ROOT, 'CHANGELOG.md'), encoding='utf-8').read()
    except OSError:
        return ''
    parts = text.split('\n## ')
    for p in parts[1:]:
        head, _, body = p.partition('\n')
        if head.strip() == version:
            return body.strip()
    return ''


def publish(zip_path):
    """GitHub release via the gh CLI: tag v<version>, the archive attached, notes from CHANGELOG.md.
    Needs `gh auth login` once and config/update.json -> {"repo": "owner/name"}."""
    import json
    import subprocess
    repo = json.load(open(os.path.join(ROOT, 'config', 'update.json'), encoding='utf-8')).get('repo')
    if not repo:
        print('config/update.json: укажите "repo": "owner/name"')
        sys.exit(1)
    notes = notes_for(__version__)
    if not notes:
        print('CHANGELOG.md: нет раздела "## %s"' % __version__)
        sys.exit(1)
    import shutil
    gh = shutil.which('gh') or r'C:\Program Files\GitHub CLI\gh.exe'
    cmd = [gh, 'release', 'create', 'v' + __version__, zip_path, '--repo', repo,
           '--title', 'KORRIDOR Helper ' + __version__, '--notes', notes]
    print(' '.join(cmd[:6]), '...')
    subprocess.run(cmd, check=True)


if __name__ == '__main__':
    main()
