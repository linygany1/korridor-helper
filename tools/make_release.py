"""Build the release archives:
  dist/KORRIDOR-Helper-<version>-win64.zip  - the exe build (PyInstaller): nothing to install, for most players
  dist/KORRIDOR-Helper-<version>.zip        - the source build: needs Python, for those who prefer to read the code

Only what a player needs. No recordings, logs, journal, personal settings, developer tools or game data (catalog,
texts and address cache are extracted from the player's own game on first run).
python tools/make_release.py [--no-exe] [--publish]
"""
import os
import shutil
import subprocess
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
from version import __version__  # noqa: E402

TOOLS = ['build_helper', 'builder', 'runlog', 'esp', 'live', 'memreader', 'unitynative', 'overlay', 'recorder', 'sim',
         'boss', 'heapscan', 'update_data', 'gamepath', 'selfcheck', 'updater', 'il2cpp_code', 'dump_metadata',
         'extract_catalog', 'extract_text', 'player_settings', 'unity_assets', 'version', 'paths', 'i18n', 'lang_en', 'rune_icons']
DOCS = ['README.md', 'README.ru.md', 'CHANGELOG.md']
CONFIG = ['config/build_rules.json', 'config/update.json']
FILES = ['KORRIDOR Helper.bat', 'install.bat', 'requirements.txt'] + DOCS + CONFIG
EMPTY_DIRS = ['logs', 'runs', 'recordings', 'dump', 'data']
EXE_NAME = 'KORRIDOR Helper'
# imported inside functions or by name: listed so PyInstaller packs them for sure
HIDDEN = ['esp', 'updater', 'selfcheck', 'update_data', 'dump_metadata', 'extract_catalog', 'player_settings',
          'extract_text', 'memreader', 'il2cpp_code', 'gamepath', 'heapscan', 'version', 'paths', 'runlog', 'live',
          'unitynative', 'overlay', 'recorder', 'sim', 'boss', 'unity_assets', 'i18n', 'lang_en', 'numpy', 'PIL.ImageGrab', 'pefile',
          'rune_icons', 'PIL.Image', 'PIL.ImageTk',
          'concurrent.futures.process']


def source_zip():
    name = 'KORRIDOR-Helper-%s' % __version__
    out = os.path.join(ROOT, 'dist', name + '.zip')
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
    return out


def exe_zip():
    """PyInstaller one-folder build (one-file exes unpack to %TEMP% on every start and trip antiviruses more)."""
    work = os.path.join(ROOT, 'build')
    dist = os.path.join(work, 'dist')
    index = os.path.join(work, 'selfcheck_index.json')
    os.makedirs(work, exist_ok=True)
    subprocess.run([sys.executable, os.path.join(ROOT, 'tools', 'selfcheck.py'), '--index', index], check=True)
    cmd = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--windowed', '--name', EXE_NAME,
           '--paths', os.path.join(ROOT, 'tools'), '--distpath', dist, '--workpath', os.path.join(work, 'tmp'),
           '--specpath', work, '--add-data', index + os.pathsep + '.', '--collect-all', 'capstone',
           '--exclude-module', 'matplotlib', '--exclude-module', 'pytest']
    for h in HIDDEN:
        cmd += ['--hidden-import', h]
    cmd.append(os.path.join(ROOT, 'tools', 'build_helper.py'))
    subprocess.run(cmd, check=True, cwd=work)
    app = os.path.join(dist, EXE_NAME)
    for rel in DOCS + CONFIG:
        os.makedirs(os.path.dirname(os.path.join(app, rel)) or app, exist_ok=True)
        shutil.copyfile(os.path.join(ROOT, rel), os.path.join(app, rel))
    with open(os.path.join(app, 'version.txt'), 'w', encoding='utf-8') as f:
        f.write(__version__ + '\n')
    name = 'KORRIDOR_Helper-%s-win64' % __version__     # underscore: see updater.check()
    out = os.path.join(ROOT, 'dist', name + '.zip')
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for dirpath, _, fns in os.walk(app):
            for fn in fns:
                src = os.path.join(dirpath, fn)
                z.write(src, '%s/%s' % (name, os.path.relpath(src, app).replace(os.sep, '/')))
        for d in EMPTY_DIRS:
            z.writestr('%s/%s/' % (name, d), '')
    return out


def main():
    import selfcheck
    res = selfcheck.run()
    selfcheck.save(res)
    print(selfcheck.report(res))
    if res['errors']:
        print('Self-check failed: no release.')
        sys.exit(1)
    os.makedirs(os.path.join(ROOT, 'dist'), exist_ok=True)
    outs = [source_zip()]
    if '--no-exe' not in sys.argv:
        outs.append(exe_zip())
    for o in outs:
        print(o, '%.1f MB' % (os.path.getsize(o) / 1e6))
    if '--publish' in sys.argv:
        publish(outs)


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


def publish(zips):
    """GitHub release via the gh CLI: tag v<version>, the archives attached, notes from CHANGELOG.md.
    Old (1.0.0-1.0.1) updaters only match 'korridor-helper': the exe archive's underscore keeps them on the source one.
    Needs `gh auth login` once and config/update.json -> {"repo": "owner/name"}."""
    import json
    repo = json.load(open(os.path.join(ROOT, 'config', 'update.json'), encoding='utf-8')).get('repo')
    if not repo:
        print('config/update.json: укажите "repo": "owner/name"')
        sys.exit(1)
    notes = notes_for(__version__)
    if not notes:
        print('CHANGELOG.md: нет раздела "## %s"' % __version__)
        sys.exit(1)
    gh = shutil.which('gh') or r'C:\Program Files\GitHub CLI\gh.exe'
    cmd = [gh, 'release', 'create', 'v' + __version__] + list(zips) + [
        '--repo', repo, '--title', 'KORRIDOR Helper ' + __version__, '--notes', notes]
    import updater
    if updater.is_test(__version__):
        # a test build: a GitHub pre-release, never "latest" - stable helpers (releases/latest) do not see it,
        # the test channel (updater.pick) does
        cmd[cmd.index('--title') + 1] += ' (test)'
        cmd += ['--prerelease', '--latest=false']
    print('gh release create v%s ...' % __version__)
    subprocess.run(cmd, check=True)


if __name__ == '__main__':
    main()
