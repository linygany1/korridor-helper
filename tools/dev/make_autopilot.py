"""Build the autopilot test exe for other players (NOT a release: never published to GitHub releases).

    python tools/dev/make_autopilot.py      ->  dist/KORRIDOR_Autopilot-<version>-win64.zip

The same helper as the exe release (PyInstaller one-folder, nothing to install) with the autopilot on top:
F9 in the game turns it on / off. It never updates itself (an update would turn it into the plain helper).
"""
import os
import shutil
import subprocess
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = os.path.dirname(HERE)
ROOT = os.path.dirname(TOOLS)
sys.path.insert(0, TOOLS)
import make_release as MR  # noqa: E402
from version import __version__  # noqa: E402

NAME = 'KORRIDOR Autopilot'

README = """KORRIDOR Autopilot {v} — тестовая сборка
=========================================

Это помощник KORRIDOR с автопилотом: он сам водит героя влево-вправо к месту, которое советует помощник.
Ничего устанавливать не нужно.

Как запустить
  1. Распакуйте архив в любую папку (не в Program Files).
  2. Запустите игру, потом "{name}.exe".
     Windows может предупредить о неизвестной программе: "Подробнее" -> "Выполнить в любом случае".
  3. В игре нажмите F9 — автопилот включится. Ещё раз F9 — выключится. Сначала он выключен.
  4. Хотите подвинуть героя сами — просто жмите A / D или стрелки: управление сразу ваше, автопилот
     при этом не выключается. Через полсекунды после того, как отпустите клавиши, он снова ведёт сам.

Что он делает
  - Нажимает только A и D, как игрок. В память игры ничего не пишет.
  - Работает только в коридоре и на боссах. Руны, магазины, катакомбы, пауза — выбираете вы сами.
  - Если переключиться из игры в другое окно (Alt+Tab), сразу отпускает клавиши.

Что прислать после теста
  - Папку logs (там autopilot_*.txt — когда включали, насколько точно держался совета).
  - Если включить в настройках "Записывать уровни" — ещё папку recordings: по ней видно каждое решение.

Эта сборка не обновляется сама. Новую версию пришлют отдельно.
"""


def build():
    work = os.path.join(ROOT, 'build', 'autopilot')
    dist = os.path.join(work, 'dist')
    index = os.path.join(work, 'selfcheck_index.json')
    os.makedirs(work, exist_ok=True)
    subprocess.run([sys.executable, os.path.join(TOOLS, 'selfcheck.py'), '--index', index], check=True)
    cmd = [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--windowed', '--name', NAME,
           '--paths', TOOLS, '--distpath', dist, '--workpath', os.path.join(work, 'tmp'),
           '--specpath', work, '--add-data', index + os.pathsep + '.', '--collect-all', 'capstone',
           '--exclude-module', 'matplotlib', '--exclude-module', 'pytest', '--hidden-import', 'build_helper']
    for h in MR.HIDDEN:
        cmd += ['--hidden-import', h]
    cmd.append(os.path.join(HERE, 'autopilot.py'))
    subprocess.run(cmd, check=True, cwd=work)
    app = os.path.join(dist, NAME)
    for rel in MR.DOCS + MR.CONFIG:
        os.makedirs(os.path.dirname(os.path.join(app, rel)) or app, exist_ok=True)
        shutil.copyfile(os.path.join(ROOT, rel), os.path.join(app, rel))
    with open(os.path.join(app, 'version.txt'), 'w', encoding='utf-8') as f:
        f.write(__version__ + '-autopilot\n')
    with open(os.path.join(app, 'README_AUTOPILOT_RU.txt'), 'w', encoding='utf-8-sig') as f:
        f.write(README.format(v=__version__, name=NAME))
    name = 'KORRIDOR_Autopilot-%s-win64' % __version__
    os.makedirs(os.path.join(ROOT, 'dist'), exist_ok=True)
    out = os.path.join(ROOT, 'dist', name + '.zip')
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for dirpath, _, fns in os.walk(app):
            for fn in fns:
                src = os.path.join(dirpath, fn)
                z.write(src, '%s/%s' % (name, os.path.relpath(src, app).replace(os.sep, '/')))
        for d in MR.EMPTY_DIRS:
            z.writestr('%s/%s/' % (name, d), '')
    print(out, '%.1f MB' % (os.path.getsize(out) / 1e6))
    return app, out


if __name__ == '__main__':
    build()
