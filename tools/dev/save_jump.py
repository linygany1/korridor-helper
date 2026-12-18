"""Put the current run of the KORRIDOR save at a chosen level - for tests (NOT part of the releases).

The game keeps everything in a plain JSON file: %USERPROFILE%/AppData/LocalLow/TinyToad/KORRIDOR/SaveFile.data
(Data.Load: Application.persistentDataPath + File.ReadAllText). The run is "currentGameSave":
started, currentCatacombsMenu (-1 = not in the catacombs), currentLevel (index into LevelSettings.levels),
currentStage, hp, gold, marks, rerolls, itemIDs, playedLevels, ...
currentStage counts the levels already WON (0 on the first level): MainManager.GoToCatacombs adds 1 after a win.
playedLevels gets a level when it STARTS (a new game in Anagni: playedLevels [0], stage 0 - checked 19.12).
The menu door always starts a NEW run (Player.StartNewGame resets the save): a run is resumed through the
catacombs. currentCatacombsMenu = the level door you stand at (CatacombsManager.StartMenuMode(doorID), index into
CatacombsManager.doors = Anagni, Cluny, Toulouse, Marseille, Inab, Sorbonne - the same numbers as the levels).
So "jump" puts you in the catacombs at the door of the chosen level: walk in and the game starts it as usual.
Checked 19.12: jump marseille -> the game started Marseille, stage 4, playedLevels [1, 4, 2, 0, 3]. The HP is reset
by the game on the level start (900 with no items): --hp does not stick, items and gold do.

    python tools/dev/save_jump.py show
    python tools/dev/save_jump.py jump inab                 # the story run up to Inab (Cluny won, stage 1)
    python tools/dev/save_jump.py jump marseille --hp 6000 --gold 3000
    python tools/dev/save_jump.py jump toulouse --stage 2 --items rune_fire,gem_damage,gem_damage
    python tools/dev/save_jump.py restore                    # put the last backup back

Only with the game CLOSED (it rewrites the file on quit). Every change first copies the save to save_backups/.
Steam Cloud may bring the old save back: if the game starts with the old run, turn Steam Cloud off for KORRIDOR.
"""
import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
SAVE = os.path.join(os.path.expanduser('~'), 'AppData', 'LocalLow', 'TinyToad', 'KORRIDOR', 'SaveFile.data')
BACKUPS = os.path.join(ROOT, 'save_backups')

# LevelSettings.levels (from the game files): the numbers in currentLevel / playedLevels
LEVELS = {'anagni': 0, 'cluny': 1, 'toulouse': 2, 'marseille': 3, 'inab': 4, 'sorbonne': 5}
LEVEL_NAME = {v: k for k, v in LEVELS.items()}
STORY = [1, 4, 2, 0, 3]        # R.InHistoricalSequence: Cluny, Inab, Toulouse, Anagni, Marseille


def game_running():
    try:
        out = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq KORRIDOR.exe', '/NH'], capture_output=True,
                             text=True, timeout=10).stdout
        return 'KORRIDOR.exe' in out
    except Exception:
        return False


def load():
    with open(SAVE, encoding='utf-8') as f:
        return json.load(f)


def backup():
    os.makedirs(BACKUPS, exist_ok=True)
    dst = os.path.join(BACKUPS, time.strftime('SaveFile_%Y%m%d_%H%M%S.data'))
    shutil.copy2(SAVE, dst)
    return dst


def save(d):
    tmp = SAVE + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(d, f, indent=4, ensure_ascii=False)
    os.replace(tmp, SAVE)


def show(d=None):
    d = d or load()
    g = d['currentGameSave']
    print('run started: %s   level: %s   stage: %s   catacomb room: %s' % (
        g['started'], LEVEL_NAME.get(g['currentLevel'], g['currentLevel']), g['currentStage'],
        g['currentCatacombsMenu']))
    print('played: %s' % ' -> '.join(LEVEL_NAME.get(x, str(x)) for x in g['playedLevels']) or '-')
    print('hp %.0f  gold %.0f  marks %s  rerolls %s' % (g['hp'], g['gold'], g['marks'], g['rerolls']))
    print('items: %s' % (', '.join(g['itemIDs']) or '-'))


def jump(args):
    d = load()
    g = d['currentGameSave']
    lv = LEVELS[args.level]
    if args.played is not None:
        played = [LEVELS[x] for x in args.played.split(',') if x]
    elif lv in STORY:
        played = STORY[:STORY.index(lv)]          # the story run up to this level
    else:
        played = [x for x in STORY if x != lv][:max(0, args.stage or 0)]
    stage = args.stage if args.stage is not None else len(played)
    g.update(started=True, currentCatacombsMenu=lv, currentLevel=lv, currentStage=stage, playedLevels=played,
             sleeping=False)
    if args.hp is not None:
        g['hp'] = float(args.hp)
    elif not g.get('hp'):
        g['hp'] = 3000.0
    if args.gold is not None:
        g['gold'] = float(args.gold)
    if args.items is not None:
        g['itemIDs'] = [x.strip() for x in args.items.split(',') if x.strip()]
    d['latestLevelSave'] = json.loads(json.dumps(g))
    print('backup:', backup())
    save(d)
    print('written:')
    show(d)


def restore(args):
    files = sorted(glob.glob(os.path.join(BACKUPS, 'SaveFile_*.data')))
    src = args.file or (files[-1] if files else None)
    if not src:
        print('no backups in', BACKUPS)
        return 1
    shutil.copy2(SAVE, SAVE + '.before_restore')
    shutil.copy2(src, SAVE)
    print('restored', src)
    show()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('show')
    j = sub.add_parser('jump')
    j.add_argument('level', choices=sorted(LEVELS))
    j.add_argument('--stage', type=int, help='levels already won, 0 = first level (default: len(played))')
    j.add_argument('--played', help='levels already played, comma separated (default: the story order)')
    j.add_argument('--hp', type=float)
    j.add_argument('--gold', type=float)
    j.add_argument('--items', help='item ids, comma separated (replaces the inventory)')
    r = sub.add_parser('restore')
    r.add_argument('file', nargs='?')
    a = ap.parse_args()
    if a.cmd == 'show':
        show()
        return 0
    if game_running():
        print('KORRIDOR is running: close it first (it rewrites the save on quit).')
        return 1
    return (jump if a.cmd == 'jump' else restore)(a) or 0


if __name__ == '__main__':
    sys.exit(main())
