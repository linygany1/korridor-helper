"""Update from GitHub releases: check at start, download the release zip, replace the program files, restart.

The repository is set in config/update.json: {"repo": "owner/name"}. Each GitHub release must have a tag like
"v1.0.1" and the archive made by tools/make_release.py attached (KORRIDOR-Helper-<version>.zip).
Kept on update: personal settings, game path, journal, recordings, logs. Only GitHub is contacted, and only the
public release info and the archive are requested.
"""
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import ROOT, FROZEN  # noqa: E402
from i18n import T as _T  # noqa: E402
CFG = os.path.join(ROOT, 'config', 'update.json')
KEEP = ('config/overlay.json', 'config/game_path.txt', 'config/update.json', 'runs/', 'recordings/', 'logs/')
UA = {'User-Agent': 'KORRIDOR-Helper-updater', 'Accept': 'application/vnd.github+json'}


def current_version():
    sys.path.insert(0, os.path.join(ROOT, 'tools'))
    from version import __version__
    return __version__


def is_checkout():
    """Running from the git working copy: an update would overwrite the sources (and unfinished edits)."""
    return not FROZEN and os.path.exists(os.path.join(ROOT, '.git'))


def vtuple(v):
    """'1.0.9' -> (1, 0, 9, 1, 0); a test build '1.1.0b2' -> (1, 1, 0, 0, 2): older than '1.1.0' itself."""
    m = re.match(r'\s*v?(\d+)(?:\.(\d+))?(?:\.(\d+))?\s*(?:-?(?:b|beta)\.?(\d+))?', v or '', re.I)
    if not m:
        return (0,)
    a, b, c, beta = m.groups()
    return (int(a), int(b or 0), int(c or 0), 0 if beta else 1, int(beta or 0))


def is_test(v):
    """A test (beta) build: published as a GitHub pre-release, offered only on the test channel."""
    return vtuple(v)[3:4] == (0,)


def repo():
    try:
        r = json.load(open(CFG, encoding='utf-8')).get('repo', '').strip()
        return r if re.fullmatch(r'[\w.-]+/[\w.-]+', r) else None
    except (OSError, ValueError):
        return None


def pick(releases, channel, current):
    """The release to offer, or None.
    stable: the newest stable release when it is newer - or, from a test build, the newest stable one even if it is
            older (going back to stable is the point of switching the channel);
    test:   the newest release of any kind (pre-releases included) when it is newer."""
    rels = [r for r in releases if not r.get('draft') and (r.get('tag_name') or '').strip()]
    if channel != 'test':
        rels = [r for r in rels if not r.get('prerelease') and not is_test(r['tag_name'])]
    if not rels:
        return None
    rel = max(rels, key=lambda r: vtuple(r['tag_name']))
    ver = rel['tag_name'].strip().lstrip('vV')
    cur = vtuple(current)
    if vtuple(ver) > cur or (channel != 'test' and is_test(current) and vtuple(ver) != cur):
        return rel
    return None


def check(timeout=6, channel='stable'):
    """Release to install for this channel: dict(version, notes, url, size, sha256, back) or None
    (back = it is older than this build: going back from a test build to stable)."""
    rp = repo()
    if not rp:
        return None
    req = urllib.request.Request('https://api.github.com/repos/%s/releases?per_page=30' % rp, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        rel = pick(json.load(r), channel, current_version())
    if rel is None:
        return None
    ver = (rel.get('tag_name') or '').strip().lstrip('vV')
    # the exe build updates from the -win64 archive, the source install from the plain one
    # (the exe archive is named KORRIDOR_Helper-...: the 1.0.0-1.0.1 updaters only know "korridor-helper" and must
    # not pick it; GitHub lists assets by name, so their order cannot be relied on)
    def norm(n):
        return n.lower().replace('_', '-')
    asset = next((a for a in rel.get('assets', []) if norm(a['name']).endswith('.zip')
                  and 'korridor-helper' in norm(a['name'])
                  and (('-win64' in norm(a['name'])) == FROZEN)), None)
    if not asset:
        return None
    dig = asset.get('digest') or ''
    return dict(version=ver, back=vtuple(ver) < vtuple(current_version()), test=is_test(ver),
                notes=(rel.get('body') or '').strip(), url=asset['browser_download_url'],
                size=asset.get('size', 0), sha256=dig.split(':', 1)[1] if dig.startswith('sha256:') else None,
                name=asset['name'])


def _kept(rel):
    rel = rel.replace('\\', '/')
    return any(rel == k or (k.endswith('/') and rel.startswith(k)) for k in KEEP)


def apply(info, progress=None):
    """Download, verify and install. Returns the list of replaced files. Raises on any problem (nothing changed)."""
    if is_checkout():
        raise RuntimeError(_T('это папка разработки (git): обновляйте её через git'))
    req = urllib.request.Request(info['url'], headers={'User-Agent': UA['User-Agent']})
    buf = io.BytesIO()
    with urllib.request.urlopen(req, timeout=60) as r:
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            buf.write(chunk)
            if progress:
                progress(buf.tell(), info.get('size') or 0)
    data = buf.getvalue()
    if info.get('sha256') and hashlib.sha256(data).hexdigest() != info['sha256']:
        raise RuntimeError(_T('архив повреждён (контрольная сумма не совпала)'))
    z = zipfile.ZipFile(io.BytesIO(data))
    names = [n for n in z.namelist() if not n.endswith('/')]
    top = os.path.commonprefix([n.split('/', 1)[0] + '/' for n in names]) if names else ''
    files = {n[len(top):]: n for n in names if n.startswith(top)} if top.endswith('/') else {n: n for n in names}
    main_file, ver_file = (('KORRIDOR Helper.exe', 'version.txt') if FROZEN else
                           ('tools/build_helper.py', 'tools/version.py'))
    if main_file not in files or ver_file not in files:
        raise RuntimeError(_T('в архиве нет помощника'))
    ver_src = z.read(files[ver_file]).decode('utf-8', 'replace')
    if info['version'] not in ver_src:
        raise RuntimeError(_T('версия в архиве не совпадает с релизом'))
    # stage everything first, then swap in: a failed download never leaves a half-updated program
    stage = tempfile.mkdtemp(prefix='korridor_update_')
    try:
        for rel, name in files.items():
            if _kept(rel) or '..' in rel.split('/'):
                continue
            dst = os.path.join(stage, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            with open(dst, 'wb') as f:
                f.write(z.read(name))
        replaced = []
        rules = os.path.join(ROOT, 'config', 'build_rules.json')
        new_rules = os.path.join(stage, 'config', 'build_rules.json')
        if os.path.exists(rules) and os.path.exists(new_rules) and \
                open(rules, 'rb').read() != open(new_rules, 'rb').read():
            shutil.copyfile(rules, rules + '.bak')         # the user may have tuned the weights
        for dirpath, _, fns in os.walk(stage):
            for fn in fns:
                src = os.path.join(dirpath, fn)
                rel = os.path.relpath(src, stage)
                dst = os.path.join(ROOT, rel)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                try:
                    shutil.copyfile(src, dst)
                except PermissionError:
                    # the running exe and its loaded DLLs cannot be overwritten, but they can be renamed:
                    # the old copy is moved aside and deleted at the next start (cleanup())
                    old = dst + '.old'
                    if os.path.exists(old):
                        os.remove(old)
                    os.replace(dst, old)
                    shutil.copyfile(src, dst)
                replaced.append(rel)
        return replaced
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def cleanup():
    """Remove files moved aside by an update (they were in use then). Called at start."""
    for dirpath, _, fns in os.walk(ROOT):
        if any(part in dirpath for part in ('recordings', 'runs', 'logs')):
            continue
        for fn in fns:
            if fn.endswith('.old'):
                try:
                    os.remove(os.path.join(dirpath, fn))
                except OSError:
                    pass


def restart():
    """Start the helper again (detached) - the caller then closes itself."""
    if FROZEN:
        subprocess.Popen([sys.executable], cwd=ROOT, creationflags=0x00000008 | 0x00000200)
        return
    exe = sys.executable
    if exe.lower().endswith('python.exe') and os.path.exists(exe[:-10] + 'pythonw.exe'):
        exe = exe[:-10] + 'pythonw.exe'
    subprocess.Popen([exe, os.path.join(ROOT, 'tools', 'build_helper.py')], cwd=ROOT,
                     creationflags=0x00000008 | 0x00000200)      # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP


if __name__ == '__main__':
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    print('repo:', repo(), 'version:', current_version())
    print('update (stable):', check())
    print('update (test):', check(channel='test'))
