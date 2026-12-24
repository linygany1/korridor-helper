# Изменения

## 1.1.0b6
- Test version: everything from 1.0.14 plus the experimental advisor of 1.1.0b2.
- Тестовая версия: всё из 1.0.14 и экспериментальный советник из 1.1.0b2.

## 1.0.14
- Game update of 24 December: new rune numbers, bullet size cap, Sloth's HP in endless.
- Negative weight now counts: it is added to the other fire rate bonuses, as in the updated game. Before, the helper treated it as zero and undervalued the Glass Nail.
- Busts: with Saint Elizabeth there are no more warnings about fire and plague, with Saint Francis about boss strikes and arrows. A black hole still pulls, so its warning stays.
- Обновление игры от 24 декабря: новые числа рун, предел размера пули, ОЗ Лени в бесконечном режиме.
- Отрицательный вес теперь учитывается: он складывается с остальными прибавками к скорострельности, как в обновлённой игре. Раньше помощник считал его нулём и недооценивал Стеклянный гвоздь.
- Бюсты: с Елизаветой больше нет предупреждений об огне и чуме, с Франциском — об ударах боссов и стрелах. Чёрная дыра всё равно тянет, поэтому её предупреждение осталось.

## 1.1.0b5
- Test version: everything from 1.0.13 plus the experimental advisor of 1.1.0b2.
- Тестовая версия: всё из 1.0.13 и экспериментальный советник из 1.1.0b2.

## 1.0.13
- No more phantom gates during an epiphany: empty gates (hidden panels) kept the runes of their previous use and the overlay showed them.
- Больше нет фантомных ворот во время прозрения: пустые ворота (со скрытыми панелями) хранили руны прошлых ворот, и оверлей их показывал.
- Thanks to oegwipari for testing and suggestions (Bernard's crosses, hitting the boss, the story path).
- Спасибо oegwipari за тесты и предложения (кресты Бернара, урон по боссу, путь прохождения).

## 1.1.0b4
- Test version: everything from 1.0.12 plus the experimental advisor of 1.1.0b2.
- Тестовая версия: всё из 1.0.12 и экспериментальный советник из 1.1.0b2.

## 1.0.12
- "Story path" (Settings, on by default): the order the game checks for the story run (Cluny → Inab → Toulouse → Anagni → Marseille), which level is next this run and the way to its exit from the room you are in, with the keys it needs. Also in the Map tab. After the fifth level: "put the scrolls on the shelves" over the shelf in Naples. If the run already went another way, it says so.
- «Путь прохождения» (Настройки, включено по умолчанию): порядок уровней, который игра проверяет для прохождения (Клюни → Инаб → Тулуза → Ананьи → Марсель), какой уровень следующий в этом забеге и дорога к его выходу из текущей комнаты с нужными ключами. Также во вкладке «Карта». После пятого уровня — «положите свитки на полки» над полкой в Неаполе. Если забег уже пошёл другим путём, так и пишет.
- "Get out of the fire" now names what is under you: plague, black hole or fire (it said fire for every floor zone).
- «Уйди из огня» теперь называет то, что под вами: чума, чёрная дыра или огонь (раньше для любой зоны на полу писалось «огонь»).
- Shop: "give this gem" marks under the gem counters are back when you have a holy gem (the HUD then shows five gems and every counter moves one place left; the marks stayed at the old places or were missing).
- Магазин: пометки «отдать» под счётчиками камней снова на месте, когда есть священный камень (тогда в углу пять камней и все сдвигаются на одно место влево; пометки оставались на старых местах или пропадали).
- "Hit the boss" (Settings → Bosses, on by default): on bosses the advice also values the damage your bullets deal to the boss and says "you hit the boss" when that is why it moves you. Never at the cost of a big hit.
- Huge HP (hundreds of thousands): hits are now counted against at most 15 000 HP, so a 5 000 strike still moves the advice. Before, it barely mattered and the advice could stay under Bernard's cross.
- «Бить босса» (Настройки → Боссы, включено по умолчанию): на боссах совет ценит и урон пуль по самому боссу и пишет «бьёшь босса», когда переводит из-за этого. Не ценой большого урона.
- Огромные ОЗ (сотни тысяч): урон теперь оценивается относительно не больше 15 000 ОЗ, поэтому удар на 5 000 всё равно сдвигает совет. Раньше он почти ничего не значил, и совет мог стоять под крестом Бернара.
- Bernard's falling cross (and every instant attack): from the game code it hits you when you are within its length behind where it lands, not only right under it. The advisor used to see the cross land 6 m ahead as harmless and could tell you to stand there.
- Падающий крест Бернара (и все мгновенные удары): по коду игры он попадает, если вы ближе к нему, чем его длина, а не только прямо под местом падения. Раньше советник считал крест, падающий в 6 м впереди, безопасным и мог советовать стоять там.
- "Next runes" panel: as soon as the game has rolled the runes of the next rune gate (about 85 m ahead), the overlay shows their names and pictures (taken from your game files). Settings: on/off, size and opacity, and "Place the panel" - drag it anywhere, Enter saves the spot, Esc cancels.
- Надпись «Следующие руны»: как только игра выбрала руны ближайших рунных ворот (примерно за 85 м), оверлей показывает их названия и картинки (берутся из файлов вашей игры). В настройках: вкл/выкл, размер и прозрачность и «Настроить надпись» — перетащите её куда удобно, Enter сохраняет место, Esc отменяет.

## 1.1.0b3
- Test version: everything from 1.0.11 plus the experimental advisor of 1.1.0b2.
- Тестовая версия: всё из 1.0.11 и экспериментальный советник из 1.1.0b2.
- Phantom gates are gone: the overlay no longer shows gate advice for the "segment 0" gate at the end of a floor (it is never reached) or for any gate once the boss is out.
- Пропали фантомные ворота: оверлей больше не показывает совет для ворот «сегмента 0» в конце этажа (до них не доходят) и для любых ворот, когда вышел босс.

## 1.0.11
- Phantom gates are gone: the overlay no longer shows gate advice for the "segment 0" gate at the end of a floor (it is never reached) or for any gate once the boss is out.
- Пропали фантомные ворота: оверлей больше не показывает совет для ворот «сегмента 0» в конце этажа (до них не доходят) и для любых ворот, когда вышел босс.

## 1.1.0b2
- Test version. The experimental "where to stand" advisor keeps an HP reserve: a plan that takes you below 35% of max HP is chosen only when everything else is worse (an autopilot run went from 2750 to 429 HP for a priest and five fleas). On recordings: plans that dip below the reserve 9.2% -> 2.9% of the time, HP spent -14%, loot -8%.
- Teleport priests: from the game code, a far one jumps to a lane that is neither its own nor next to it each time it takes enough damage, so it rarely reaches you in your lane. Sideways trolls (Troll_Sidewalk) are expected where they will be when they reach you.
- Recordings keep the raw advice of both advisors, for a fair comparison.
- Тестовая версия. Экспериментальный советник «где стоять» держит запас ОЗ: план, после которого ОЗ падают ниже 35% максимума, выбирается, только если всё остальное хуже (автопилот однажды опустился с 2750 до 429 ОЗ ради жреца и пяти блох). По записям: планов ниже запаса 9,2% → 2,9%, потеря ОЗ −14%, добыча −8%.
- Жрец-телепорт: по коду игры дальний жрец после каждой порции урона прыгает на линию не свою и не соседнюю, поэтому редко доходит до вас по вашей линии. Тролль, который идёт вбок (Troll_Sidewalk), ожидается там, где он будет, когда дойдёт.
- В запись пишутся сырые советы обоих советников, чтобы сравнивать честно.

## 1.1.0b1
- Test version. The experimental "where to stand" advisor sees the damage of bullets that already hit an enemy but have not landed yet (the game applies them a moment later, and all at once when the enemy touches you). The released advisor counted that enemy as still at full HP, so it overrated contact damage about twice and was too afraid of priests, trolls and grunts.
- Settings, "Test version": choose the advisor (experimental / stable) and show the other one's spot as a grey frame. Recordings keep both.
- Тестовая версия. Экспериментальный советник «где стоять» видит урон пуль, которые уже попали во врага, но ещё не сработали (игра применяет их чуть позже, а при касании героя — все сразу). Обычный советник считал такого врага целым, поэтому вдвое переоценивал урон от касания и слишком боялся жрецов, троллей и громил.
- «Настройки» → «Тестовая версия»: выбор советника (экспериментальный / стабильный) и серая рамка второго совета. В запись пишутся оба.

## 1.0.10
- Settings: "Updates: stable / test". Test versions are trial builds (GitHub pre-releases) with the new advisor; switching back to stable installs the latest stable version.
- Recordings now include the damage still on its way to each enemy (for checking the advisor).
- «Настройки»: «Обновления: стабильные / тестовые». Тестовые — пробные версии с новым советником (пред-релизы на GitHub); при возврате на стабильные ставится последняя стабильная версия.
- В записи теперь есть урон, который ещё «в пути» к каждому врагу (для проверки советника).

## 1.0.9
- The window's panels can be resized: drag the bar between the choice panel and the tabs, and on the Map tab between the map and the text below it (the text now scrolls). Sizes are remembered.
- New "Enemies" tab: set how much the "where to stand" advice wants each enemy, in % (0 - never go for it, up to 500).
- "Lane advisor" mode in Settings: balanced, safest, gold first, HP (healing) first, priests first, more kills.
- Панели окна теперь растягиваются: перетащите полосу между панелью выбора и вкладками, а во вкладке «Карта» — между картой и текстом под ней (текст прокручивается). Размеры запоминаются.
- Новая вкладка «Противники»: приоритет каждого врага для совета «где стоять» в % (0 — не гнаться вовсе, до 500).
- «Советник линий» в «Настройках»: сбалансированный, самый безопасный, приоритет золота, приоритет ОЗ (лечение), приоритет жрецов, больше убийств.

## 1.0.8
- Fire on the floor: the helper did not see floor fire, arrows or telegraphed strikes at all (it read the game's effect list from the wrong place). Now it does, predicts Simon's fire before it appears, never advises standing in fire, and shows "GET OUT OF THE FIRE" with a frame on the nearest safe spot.
- Where to stand: the model now knows execute (Lead Nail), wasted damage of the last bullet, measures your real damage in the fight (fire, lightning, aura...), allows for swarm imps hopping to the next lane, can advise a two-step plan ("stand here, then move to the thin frame") and corrects for its own planning delay.
- Settings: size and opacity for every part of the overlay; "Stand between lanes" on/off; the Settings tab scrolls with the mouse wheel.
- New "Map" tab: the whole catacomb map, where you are, open and locked doors, and the best path for your build.
- After an update a "What's new" window lists the changes.
- Огонь на полу: помощник вообще не видел огня на полу, стрел и ударов с предупреждением (читал список эффектов игры не оттуда). Теперь видит, заранее предсказывает огонь Симона, никогда не советует стоять в огне и показывает «УЙДИ ИЗ ОГНЯ» с рамкой на ближайшем безопасном месте.
- Где стоять: модель знает добивание (Lead Nail) и потерю урона последней пулей, меряет ваш реальный урон в бою (огонь, молнии, аура...), учитывает прыжки беса-роя на соседнюю линию, может советовать план из двух шагов («встань тут, потом на тонкую рамку») и делает поправку на задержку своего расчёта.
- Настройки: размер и прозрачность для каждой части оверлея; «Вставать между линиями» вкл/выкл; вкладка «Настройки» прокручивается колесиком.
- Новая вкладка «Карта»: вся карта катакомб, где вы, открытые и запертые двери, лучший путь под вашу сборку.
- После обновления появляется окно «Что нового».

## 1.0.7
- Fix for the latest game update: it added a field to every item, and the helper read prices one field off (e.g. a 2250-gold trinket looked like 1125 marks), so shop ratings were wrong. The helper now takes the field order from the game itself, and rebuilds its data once after this update.
- Исправление под последнее обновление игры: в предметах появилось новое поле, и помощник читал цены со сдвигом (например, тринкет за 2250 золота выглядел как 1125 меток), поэтому оценки в магазине были неверными. Теперь порядок полей берётся из самой игры, а данные один раз пересоберутся после этого обновления.

## 1.0.6
- New "Runes" tab: put all 35 runes in your own order. With "Advise by my rune order" on, rune gates, the permanent rune pick and the Bologna ban wall follow your order (top rune favored, lowest shown rune banned); the helper's own score is shown next to each rune. Off by default.
- Новая вкладка «Руны»: расставьте все 35 рун в свой порядок. Если включить «Советовать по моему порядку рун», руны на воротах, выбор постоянной руны и бан-стена в Болонье идут по вашему порядку (в избранное верхняя, в запрет нижняя из показанных); оценка помощника видна рядом. По умолчанию выключено.

## 1.0.5
- Catacomb route: the helper now reads the room you are in straight from the game. Before, it guessed from the save's list of rooms you have ever discovered, so after a few runs it showed the route (and the shop city) from the wrong room.
- Route lines name the door to take ("right grate", "door beside the merchant") and where to get what opens a locked one (Lyon lever, fireball from Paris...), after the community map by Monsieur Muh and 2n2n sahur. After five combat stages a line reminds that any combat exit leads to the Sorbonne.
- Level recording is now off by default (Settings, "Record levels").
- Маршрут по катакомбам: помощник читает комнату, в которой вы стоите, прямо из игры. Раньше он угадывал её по списку всех когда-либо открытых комнат из сохранения и через несколько забегов показывал маршрут (и город магазина) не от той комнаты.
- В маршруте написано, в какую дверь идти («решётка справа», «дверь рядом с торговцем») и где взять то, что открывает запертую (рычаг в Лионе, огненный шар из Парижа...), по карте сообщества от Monsieur Muh и 2n2n sahur. После пяти боевых этапов строка напоминает, что любой боевой выход ведёт в Сорбонну.
- Запись уровней теперь по умолчанию выключена («Настройки», «Записывать уровни»).

## 1.0.4
- Shop: a gold purchase is now rated with its price already spent, so items no longer look better than they are when your build has "per 1000 gold" bonuses (GitHub issue #1).
- Магазин: покупка за золото оценивается уже с вычетом цены. Если в сборке есть бонусы «за каждые 1000 золота», товары больше не выглядят выгоднее, чем есть.

## 1.0.3
- Interface in English by default; Russian in Settings (Language / Язык). Item names come from the game's own texts.
- Интерфейс по умолчанию на английском, русский включается в «Настройках». Названия предметов берутся из текстов игры.
- Журнал забегов больше не теряет записи, если открыто несколько окон помощника.

## 1.0.2
- Версия-exe (KORRIDOR_Helper-<версия>-win64.zip): Python ставить не нужно, просто распакуйте и запустите KORRIDOR Helper.exe.
- exe обновляется с GitHub так же, как версия с исходниками.
- `KORRIDOR Helper.exe --selftest` проверяет программу и пишет результат в logs\selftest.txt.

## 1.0.1
- README на английском, русская версия в README.ru.md, с таблицей надёжности функций.
- Выбор и бан рун в оверлее выключены по умолчанию: это ситуативная подсказка (включается в «Настройках»).

## 1.0.0
- Первый релиз: окно сборки и магазина, оверлей в игре, журнал забегов.
- Вкладка «Настройки»: каждая функция оверлея включается отдельно, F7 прячет оверлей.
- Маршрут по катакомбам: куда ведут двери, нужные ключи, тратить или копить на следующий магазин.
- Самопроверка после обновления игры (logs\selfcheck.txt) и обновление помощника с GitHub при запуске.
