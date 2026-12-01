# KORRIDOR: где лежат данные (разбор, только чтение)

Игра: Unity 6000.2.14f1, IL2CPP, metadata v31, без шифрования.
Путь: `D:\SteamLibrary\steamapps\common\KORRIDOR\KORRIDOR\`

## 1. Статические данные (файлы игры, неизменны во время забега)

Всё лежит в `KORRIDOR_Data\sharedassets0.assets` в виде ScriptableObject-ов.
Их извлекает `tools\extract_catalog.py`, результат: `data\catalog.json`.

| Класс | Сколько | Что внутри |
|---|---|---|
| `ItemConfig` | 164 (5 gem, 35 rune, 124 trinket) | `id` (например `rune_burst`, `trinket_armordamage`), `bonuses[]` = список (BonusType, amount), `type`, `requirement` (none/holy/blood), `associatedRune`, `associatedLevel`, `price`, `sellPrice`, `currency` (gold/marks), `unlockable`, `rare` |
| `ShopConfig` | 7 (rome, lisbon, naples, lyon, constantinople, mercs, mephisto) | `offeredItems[]` (ссылки на ItemConfig), валюта, сколько предлагать |
| `ItemPool` | 2 (Gems, Runes) | пул, из которого выпадают руны и камни на воротах |
| `BonusTypeConfig` | 117 | как показывать каждый бонус (скрыть значение, знак и т.д.) |
| `BossPatternConfig` | 8 (Philip, Hugh, Bernard, PhilipAndJoan, SimonAndAmaury, Sloth, Sloth2, Tutorial) | волны по фазам 1/2/3: `bossAbility`, `slots` (дорожки 0..5), задержки, `delayBeforeNextWave` |
| `OpponentConfig` | 60 | враги: HP по стадиям, золото, размер |
| `PlayerSettings` | 1 | базовые статы игрока (HP, урон, скорострельность, кулдаун holy и т.д.) |
| TextAsset `KORRIDOR Textual Content` | 827 строк | локализация, есть русский столбец: имя и описание каждого предмета по его `id` → `data\text_KORRIDOR_Textual_Content.csv` |

Синергии читаются из данных напрямую:
* 35 тринкетов-«камней расширения» (`trinket_extension*`) имеют `associatedRune` = руна, которую они усиливают.
* Предметы с `requirement = holy/blood` работают только при holy/bloodlust сборке.
* Общие `BonusType` (135 видов: fireRate, baseDamage, damageMultiplier, pierce, burst, armor, regen ...) связывают руны и тринкеты: например `rune_burst` даёт burst+baseDamage, тринкеты на damageMultiplier его усиливают.

Опасные атаки боссов (`BossAbility`): philipstrike_left/center/right, simonStrike, simonFire, joanVomit, hughCloseWalls, slothBlackHole. Для каждой в паттерне есть дорожки и тайминг, значит предупреждение можно считать заранее.

## 2. Сохранение (диск, обычный JSON)

`%USERPROFILE%\AppData\LocalLow\TinyToad\KORRIDOR\SaveFile.data` — не зашифрован, читается как JSON.

* `currentGameSave` — текущий забег: `itemIDs` (что собрано), `gold`, `marks`, `hp`, `rerolls`, `currentLevel`, `currentStage`, `bannedItems`, `favoredItems`, `totalDistance`.
* Итоговая статистика: `bestGold`, `bestDistanceTraveled`, `totalBossesKilled`, `KilledByEnemyListString`, `Runes`/`Gates` (сколько раз брали), `PurchasedIn_<город>`.

Для журнала забегов: следить за файлом (он перезаписывается между уровнями), фиксировать `itemIDs` и результат при окончании забега. Ничего в игре не меняется.

## 3. Живые данные (память процесса, только чтение)

Классы из `Assembly-CSharp` (полный список полей: `dump\types.txt`):

* `MainManager.I` (singleton): `gameState` (play/boss/pause/defeat/...), `currentBoss`, `bossT`, `phaseCount`, `distanceTraveled`, `currentSegment`.
* `Data.saveFile.currentGameSave.itemIDs` — инвентарь прямо во время забега.
* `Player.bonusTypeAmounts` — итоговые суммы всех бонусов (готовые статы сборки).
* `BossSpawner`: `patternConfig`, `phaseCount`, `patternCount`, `currentDelay`, `t` — какая волна следующая и сколько до неё. Это основа предупреждений.
* `LevelManager.I.currentRolledRunes` — руны на текущих воротах.
* `CatacombsManager` / `ShopOfferingDisplay.currentItem` — что сейчас лежит в магазине.

Смещения полей в памяти ещё не сняты: их нужно читать из структур IL2CPP (Il2CppClass → FieldInfo.offset) у запущенной игры.

## Инструменты

* `tools\dump_metadata.py` — читает `global-metadata.dat`, выдаёт все классы, поля, методы, значения enum.
* `tools\unity_assets.py` — минимальный парсер `.assets` (Unity 6, без type tree).
* `tools\extract_catalog.py` — собирает `data\catalog.json`.
