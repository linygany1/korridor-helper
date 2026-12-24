# Формулы KORRIDOR (прочитаны из GameAssembly.dll)

Источник: машинный код методов класса `Player` (IL2CPP → x64), дизассемблер `tools\il2cpp_code.py`.
`T(x)` = `Player.TotalAmountFromBonusType(x)`, сумма бонуса `x` по всем предметам.
Базовые числа — из `PlayerSettings` (`data\player_settings.json`).
Состояние забега (`GameSave` в памяти): `currentStage` +0x1c, `hp` +0x20, `gold` +0x24, `marks` +0x2c.

## Урон
```
Damage() = max(1, round( (baseDamage 6 + T(baseDamage) + round(Weight/10 * T(weightDamage))
                           + [T(baseDamagePerArmor) > 0] round(Armor() / T(baseDamagePerArmor)))
                         * DamageMultiplier()
                         + gold/1000 * T(goldToDamage)
                         + [holy активен] HolyDamage() * число активных holy ))
DamageMultiplier() = 1 + (T(damageMultiplier) + [ОЗ полные] T(maxHPDamageMultiplier)) / 100
SideCannonDamage() = Damage() * 0.5        (каждая боковая пушка)
PierceDamage() = 1                          (пробитие не уменьшает урон)
Burst() = round(T(burst))                   (доп. пули в очереди)
```

## Скорострельность
```
Weight()        = max(0, T(weight))
Обновление 24.12.2026: отрицательный вес больше не множитель (было ÷ 1/(1+|вес|/100)), а слагаемое ниже
WeightDivider() = 1 + (Weight + [holy активен] T(holyWeight)) / 100
ReloadSpeedMultiplier() = 1 + ( T(fireRate) + gold/1000 * T(goldToFireRate)
                              + [holy] T(holyFervorReloadSpeedMultiplier) * активных holy
                              + [кровожадность] T(bloodlustReloadSpeedMultiplier) * стаков
                              + [ОЗ полные] T(maxHPFireRateMultiplier) + временные баффы + max(0, -T(weight)) ) / 100
ReloadSpeed() = 1 * ReloadSpeedMultiplier() * (1 + T(fireRateMultiplier)/100) / WeightDivider()
                * [туториал 1.3] * [бой с боссом 3.5]
ReloadTime()  = 0.2 / ReloadSpeed()         (выстрелов в секунду = 1 / ReloadTime)
```
**Вес делит скорострельность**: вес +100% = стреляете вдвое реже.

## Живучесть
```
Armor() = round( (T(armor) + gold/1000 * T(goldToArmor)) * (1 + T(armorMultiplier)/100) )
MaxHP() = ( 600 + T(maxHPPerLevel) * (currentStage+1) + HPPerMark() * marks + teeth*10 )
          * max(0.00001, 1 + T(healthMultiplier)/100)
HPPerMark() = max(1, 10 + T(hpPerMark))     (каждая метка = +10 ОЗ)
Regen() = max(0, 12 + T(regen) + gold/1000 * T(goldToRegen)) * множитель уровня
          * (1 + T(bloodlustRegenMultiplier)/100 * стаки + T(holyRegen)/100 * holy)
          * (1 + T(regenMultiplier)/100) / (1 + T(regenSlow)/100)
```
Получение урона (`TakeDamage`, `OpponentBehavior.HandlePlayerCollision`):
враг, дошедший до игрока, наносит урон = **его оставшиеся ОЗ − Armor()**.
Если броня ≥ удара, удар поглощается полностью. Если удар ≥ ОЗ + броня, игрок погибает (или срабатывает воскрешение).

## Скорость передвижения
```
Speed() = 4 * (ускорение) * (1 + T(moveSpeed)/100 ...)
          / (1 + (WeightDivider() - 1) * 0.085)    (если нет weightDoesntAffectMovement)
```
Вес почти не замедляет движение (коэффициент 0.085), но сильно режет темп стрельбы.

## Что осталось оценкой
* Сколько ОЗ у врага остаётся при контакте (`typicalHit` в `config\build_rules.json`): от этого зависит ценность брони.
* Ценность особых эффектов (молния, аура, порталы и т.д.): у них своя логика в других классах.
* Доля времени на полном здоровье для бонусов «при полном ОЗ».

## Лечение при подборе (Player.GetItem / GainMark)

- Камень жреца регена (`gem_regen`, +6 regen): сразу `GainHP(min(5 * Regen(), MaxHP - hp))`, где Regen() уже с этим камнем.
  С тринкетом `trinket_gembuffregen` (regenGemBuff) лечение ×2; с `trinket_priestsgive2gemsregen` камней два (лечат оба).
- Остальные камни (урон, броня, скорость стрельбы, holy) не лечат.
- Метка (имп метки): `GainHP(HPPerMark * HPMultiplier)` и на столько же растёт MaxHP.
- maxHPPerLevel (руны «гигант», «holy collapse», тринкеты): `GainHP(amount)` — лечат на прибавку.
- healthMultiplier: текущее ОЗ масштабируется пропорционально новому MaxHP.
- hpPerMark (тринкеты): `GainHP(marks * amount)` — лечит за все уже собранные метки.

## Прозрение (статуя-алтарь) и бонусы на боссе (Player.ReloadSpeed / Player.Regen)

- Алтари на сегментах 10 и 21 (LevelSettings.altarSegments); волны мобов прозрения — сегменты 11 и 22.
- Player.StartEpiphany: epiphanyT = LevelConfig.epiphanyDuration / Acceleration (14.7–15 с), EpiphanyUpdate отсчитывает до 0.
- Пока epiphanyT > 0: скорострельность × LevelConfig.epiphanyValues[0] (до 2-го алтаря) или [1] (после):
  Philip the Fair ×7.5 / ×6; Hugh, Simon, Philip & Joan, Bernard ×7 / ×5; Sloth ×4 / ×3.
- Враги в прозрении бегут быстрее: epiphanyChargeMultiplier = 1.6.
- Во время боя с боссом: скорострельность × bossBonusFireRate (3.5), реген × bossBonusRegen (3).

## Советник по линиям: что проверено по коду и по записям
- **Добивание** (`OpponentHealth.ExtraDamageEffect`): если `ExecuteThreshold() > 0` и ОЗ врага ≤
  `ExecuteThreshold() × макс. ОЗ`, враг умирает сразу. `ExecuteThreshold() = сумма бонуса execute / 100`
  (Lead Nail даёт 20). На боссов не распространяется.
- **Очередь** (`Player.Burst` / `BurstDelay`): `Burst() = round(burst)`, пули очереди летят в ту же линию с паузой
  `baseBurstDelay (0.066) / ReloadSpeed()`. Веера нет.
- **Перебой**: враг гибнет только от целых пуль, остаток последней пропадает (пуля в 59 по бесу с 22 ОЗ теряет 37).
  В модели ОЗ «под пули» = целое число пуль до порога добивания, а касание стоит реальные ОЗ − броня.
- **Рой** (`OpponentMovement_Swarm` → `RandomDash` / `OpponentsManager.NearestSwarmDashSlot` → `LateralDash` 0.5 с):
  бес по таймеру `Random.Range` прыгает на свободный СОСЕДНИЙ слот, а не к герою. По записям Imp_Swarm меняет линию
  в 77% подходов (с 8.5 до 2.2 м), Imp_Rat в 10%, Imp_Scarce в 7%, Flea в 5%.
- Остальные источники урона героя (огонь, чума, молния, аура, святые атаки, эхо, мыши…) не моделируются
  по отдельности: `sim.DamageMeter` меряет в бою, сколько ОЗ враги реально теряют, против расчёта стволов.
- Проверка модели по записям: `python -I tools/dev/backtest.py 3` (средняя ошибка, промахи, ложные тревоги).
