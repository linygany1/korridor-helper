# KORRIDOR Helper

**English** | [Русский](README.ru.md)

<img width="1213" height="1007" alt="Безымянный" src="https://github.com/user-attachments/assets/42771097-89b0-44fa-ba86-ecc157812b9a" />


THIS IN EARLY VERSION of this helper, Im kinda bored with this game atm, and  enhancing this software require a lot of self runs to test and fix thing, and i dont know will I work more on this, maybe if someone will be using it and will say directly wha they want \ what to fix.

Anyway, main function that I want - markers on key enemies is working great, other else is just testing for curiosity


A companion for KORRIDOR: a build and shop window plus an overlay on top of the game.
It marks key enemies, finds catacomb secrets, rates gate and shop choices, suggests where to stand and shows where a boss is about to strike.
It also keeps a journal of your runs.

**The helper only reads** the game's memory and files. It never changes anything in the game or in your save.

The interface is in English by default; Russian is one click away in the Settings tab.

## How much to trust it

| Feature | Reliability |
|---|---|
| **Key enemy markers** (priests and the gem they drop, golden imps, mark imps) | Works 100%: the data comes straight from the game |
| **Secret search** in the catacombs (hidden spots, treasures, levers, doors) | Works 100% |
| **Gate choice** | Works 100% |
| **Lane choice** ("where to stand", the green frame) | A good hint, but not always the optimal one. Use your own judgement |
| **Rune choice** (permanent rune, rune bans) | Situational: the rating cannot see everything that matters in a run. **Off by default**; turn it on in the Settings tab only if you want a hint |
| Everything else (boss attacks, shop, catacomb route) | Estimates based on a model of the game: useful, but can be wrong |

## Requirements

* Windows 10 or 11 (64-bit).
* KORRIDOR on Steam.

Nothing else: the exe build carries everything it needs.

## Install

1. Download `KORRIDOR_Helper-<version>-win64.zip` from [Releases](https://github.com/linygany1/korridor-helper/releases).
2. Unpack it into any folder (not inside the game folder).

**Antivirus.** The exe is not code-signed and it reads another program's memory (the game's), which some antiviruses
dislike. If yours blocks it, add the helper's folder to its exceptions, or use the source build below.

**Source build** (for those who prefer to read the code): download `KORRIDOR-Helper-<version>.zip` (without `-win64`),
install Python 3.11+ from [python.org](https://www.python.org/downloads/) with "Add python.exe to PATH" ticked, run
`install.bat` once, then start `KORRIDOR Helper.bat` instead of the exe.

## Run

1. Start the game in **windowed** or **borderless window** mode. Windows does not show other windows on top of an
   exclusive fullscreen game.
2. Run `KORRIDOR Helper.exe`.
3. On the first start the helper finds the game and extracts the data it needs (item catalog, texts) from the game
   files. A small window says so; it takes up to a minute and happens again after each game update.

If the game runs as administrator, run the helper as administrator too.

## Updates

* **The helper**: on start it checks GitHub for a newer version. If there is one, a line at the top says "Version X is available". Click it: the helper shows what is new, downloads and verifies the update, and restarts. Your settings, journal and recordings are kept. You can turn the check off in the Settings tab. The helper only contacts GitHub and sends nothing about you.
* **The game**: after a KORRIDOR update the helper re-extracts its data and checks itself. If the game gained something the helper cannot rate yet (new bonuses, new boss attacks), a warning appears at the top with details in `logs\selfcheck.txt`.

## Keys in game

| Key | Action |
|---|---|
| F7 | Hide or show the overlay |
| F8 | Put a bookmark into the recording ("something is wrong here") so the moment is easy to find later |

## The helper window

* **Top**: build summary (damage, shots per second, HP, regen, armor, weight) and what the build needs most right now.
* **Choice**: gates and runes with a rating and how your stats would change. The best option is marked ★.
* **Shop**: the city's items sorted by value per 1000 gold. Holy and blood bonuses are rated zero when your build has no holy or blood effect.
* **Build** and **Synergies**: what you have and what works with what.
* **Runes**: put the runes in your own order; with "Advise by my rune order" on, rune advice follows it.
* **Journal**: all runs. "What works" shows which runes and trinkets got past bosses more often.
* **Settings**: the interface language (English / Русский) and every overlay feature on or off (see below). Your choice is remembered.

## The in-game overlay

Each part can be switched off in the Settings tab:

| Setting | What it shows |
|---|---|
| Where to stand | green frame on the floor; "MOVE" when your current lane is deadly |
| Key targets | frames on priests (with the gem they drop), golden imps and mark imps |
| Rays to targets | a line from the hero to each key target, with its lane and distance |
| Lanes | the six lanes on the floor, your lane highlighted, a ring under the hero |
| Hazards | fire on the floor, arrows, troll blast radius |
| Gate advice | which gate to take |
| Epiphany | how long the statue's fire-rate boost still lasts |
| Detailed mode | everything at once: who you can take with your body, the cost of every lane |
| Boss attacks | where and when the boss strikes, who comes out of the boss, closing walls |
| Shop | ratings on the counter, what is under the cups, which gem to give away |
| Rune choice and bans | permanent rune for the next floor, which rune to ban (off by default) |
| Catacomb route | where the doors lead, which keys you need, spend here or save for the next shop |
| Secrets and treasures | hidden spots in the current room and the run's treasures |
| Record levels | frames and screenshots in `recordings\` for analysing mistakes (off by default) |
| Run journal | `runs\journal.json` |

The overlay hides while the game is paused.

## Files

* `config\overlay.json`: your settings.
* `config\build_rules.json`: the weights used to rate builds; you can tune them.
* `config\game_path.txt` (create it if needed): the game folder, the one with `GameAssembly.dll`. Only needed if the helper does not find the game by itself.
* `runs\journal.json`: the run journal.
* `recordings\`: level recordings. Safe to delete.
* `logs\`: what the helper read from the game, and errors. Send this folder if something does not work.

## Troubleshooting

* **The window opens but says "no run in progress" while you are in a level**: the game was updated. Close the helper and start it again, it will rebuild its data. Details in `logs\helper_crash.txt`.
* **No overlay**: the game must be windowed and in focus. Check the "in-game overlay (F7)" box and `logs\overlay_errors.txt`.
* **The game was not found**: put the path to its folder into `config\game_path.txt`.
* **Something else**: run `KORRIDOR Helper.exe --selftest`. It checks the helper's parts and writes the result to
  `logs\selftest.txt`; send that file together with the `logs` folder.

## Thanks

* **oegwipari** — for testing and suggestions (Bernard's crosses, hitting the boss, the story path).
