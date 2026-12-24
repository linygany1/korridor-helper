"""KORRIDOR build helper engine (no UI). Read-only: catalog.json + save file + rules.

Score model is a hand-tuned heuristic (see config/build_rules.json), not the game's real formula.
"""
import csv
import io
import json
import math
import re
import os
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from paths import ROOT  # noqa: E402
from i18n import T as _T  # noqa: E402
SAVE_PATH = os.path.join(os.environ.get('USERPROFILE', ''), 'AppData', 'LocalLow', 'TinyToad', 'KORRIDOR',
                         'SaveFile.data')
CITIES = ['rome', 'lisbon', 'naples', 'lyon', 'carcassonne', 'constantinople']
CITY_RU = {'rome': _T('Рим'), 'lisbon': _T('Лиссабон'), 'naples': _T('Неаполь'), 'lyon': _T('Лион'),
           'carcassonne': _T('Каркассон'), 'constantinople': _T('Константинополь'),
           'mercs': _T('Наёмники'), 'mephisto': _T('Мефисто')}
SHOP_ALIAS = {'carcassonne': 'mercs'}   # save calls it Carcassonne, ShopConfig calls it mercs (same items)


class Catalog:
    def __init__(self, root=ROOT, lang_col=None):
        if lang_col is None:
            import i18n
            lang_col = i18n.TEXT_COLUMN.get(i18n.LANG, 1)
        c = json.load(open(os.path.join(root, 'data', 'catalog.json'), encoding='utf-8'))
        self.items = {}
        for i in c['items']:
            self.items.setdefault(i['id'], i)
        self.shops = {s['shopName']: [x for x in s['offeredItems'] if x] for s in c['shops']}
        self.shop_slots = {s['shopName']: (s.get('tail') or [0, 0, 3])[2] or 3 for s in c['shops']}
        self.catacombs = c.get('catacombs') or {}
        self.enums = c['enums']
        self.rules = json.load(open(os.path.join(root, 'config', 'build_rules.json'), encoding='utf-8'))
        ps = json.load(open(os.path.join(root, 'data', 'player_settings.json'), encoding='utf-8'))
        self.settings = {k: v['value'] for k, v in ps.items()}
        self.enemies = {k: v['baseHpPerStage'] for k, v in c.get('enemies', {}).items() if v['baseHpPerStage']}
        self.text = {}
        p = os.path.join(root, 'data', 'text_KORRIDOR_Textual_Content.csv')
        if os.path.exists(p):
            for row in csv.reader(io.StringIO(open(p, encoding='utf-8').read())):
                if len(row) > lang_col:
                    self.text[row[0]] = (row[lang_col] or row[1]).rstrip()
                    self.text.setdefault(row[0].lower(), self.text[row[0]])

    def name(self, iid):
        it = self.items.get(iid)
        if not it:
            return iid
        if it['typeName'] == 'rune':
            for k in ('RuneName_' + it['itemName'], 'RuneName_' + it['itemName'].replace(' ', '')):
                if k in self.text:
                    return self.text[k].strip()
        if it['typeName'] == 'gem':
            for k in ('GemName_' + iid.split('_', 1)[1].capitalize(), iid + '_name'):
                if k in self.text:
                    return self.text[k]
            return {'gem_armor': _T('Камень брони'), 'gem_damage': _T('Камень урона'), 'gem_regen': _T('Камень регена'),
                    'gem_reload': _T('Камень скорострельности'), 'gem_holy': _T('Священный камень')}.get(iid, iid)
        if it['typeName'] == 'trinket' and iid in self.text:
            return self.text[iid].strip()
        return it['itemName']

    def bonus_text(self, b):
        suf = self.text.get(b['type']) or self.text.get(b['type'].lower())
        a = b['amount']
        num = ('%+g' % a) if a != int(a) else ('%+d' % a)
        if suf is None:
            return '%s %s' % (b['type'], num)
        if not suf.startswith((' ', '%')):
            return suf          # a full phrase ("Воскреснуть 1 раз"), the number is not shown in game
        return num + suf


def bonus_family(rules, btype):
    for fam, keys in rules['families'].items():
        if any(btype.lower().startswith(k.lower()) or k.lower() in btype.lower() for k in keys):
            return fam
    return None


def item_families(cat, iid):
    it = cat.items.get(iid)
    if not it:
        return set()
    fams = {bonus_family(cat.rules, b['type']) for b in it['bonuses']}
    if it['requirementName'] == 'holy':
        fams.add('holy')
    if it['requirementName'] == 'blood':
        fams.add('blood')
    fams.discard(None)
    return fams


def norm_id(iid):
    """Live/save ids carry suffixes: 'rune_burst-permanent', 'trinket_armordamage-rome1'."""
    return iid.split('-', 1)[0] if iid else iid


def totals(cat, ids):
    s = defaultdict(float)
    for iid in ids:
        it = cat.items.get(iid)
        if it:
            for b in it['bonuses']:
                s[b['type']] += b['amount']
    return s


# Player.HasHoly() = HasHolyFervor() or HasHolyAttack(): the holy effect exists only if one of these is in the build
# (read from GameAssembly.dll). Without it every other holy bonus (cooldown, duration, holy gem buff...) does nothing.
HOLY_ON = {'holyFervorReloadSpeedMultiplier', 'holyRegen', 'holySideCannonsPairBonus', 'holyDamage', 'goldToHolyDamage',
           'holyPierce', 'holyBulletPierce', 'holyArmor', 'holyHammer', 'holyLaser', 'holyMovespeed', 'holyBulletDamage',
           'holyBashAmount', 'holyCollapseDamageMultiplier'}
# Player.HasBloodEffect(): bloodlust stacks start only with one of these
BLOOD_ON = {'bloodlustReloadSpeedMultiplier', 'bloodlustRegenMultiplier', 'bloodlustSideCannonsPairBonus',
            'bloodbileDamage', 'bloodbileDuration', 'bloodbileSlow', 'bloodbat'}
BLOOD_NEEDS = {'bloodlustDuration', 'bloodlustMaxStacks', 'bloodbatDamage', 'bloodlustRangeDamageMultiplier',
               'holyHammerSizeIsBloodlustSize'}


def has_holy(S):
    return any(S.get(t, 0) > 0 for t in HOLY_ON)


def has_blood(S):
    return any(S.get(t, 0) > 0 for t in BLOOD_ON)


def dead_bonuses(S):
    """Bonus types that do nothing in this build: holy extras without a holy effect, bloodlust extras without one."""
    dead = set()
    if not has_holy(S):
        dead |= {t for t in S if ('holy' in t.lower() and t not in HOLY_ON)}
    if not has_blood(S):
        dead |= BLOOD_NEEDS
    return dead


def stats(cat, ids, ctx):
    """Player stats with the formulas read from GameAssembly.dll (see FORMULAS.md).

    Conditional bonuses ("at full HP") are weighted by R['fullHPUptime']; temporary holy/bloodlust
    effects are left to the special-effects score.
    """
    R = cat.rules
    P = cat.settings
    S = totals(cat, ids)
    gold_k = ctx.get('gold', 0) / 1000.0            # goldTo*: per 1000 gold (Player.*Per1000Gold)
    up = R.get('fullHPUptime', 0.5)
    rint = lambda x: int(math.floor(x + 0.5))       # noqa: E731  Mathf.RoundToInt (close enough)
    # Armor() = round((armor + gold/1000*goldToArmor) * (1 + armorMultiplier/100))
    armor = rint((S['armor'] + S['goldToArmor'] * gold_k) * (1 + S['armorMultiplier'] / 100))
    # Damage() = round((base + baseDamage + round(weight/10*weightDamage) + round(Armor/perArmor)) * DamageMultiplier
    #                  + gold/1000*goldToDamage), at least 1
    weight = max(0.0, S['weight'])                   # Weight() = max(0, weight)
    flat = P['baseDamage'] + S['baseDamage'] + rint(weight / 10 * S['weightDamage'])
    if S['baseDamagePerArmor'] > 0:
        flat += rint(armor / S['baseDamagePerArmor'])
    # DamageMultiplier() = 1 + (damageMultiplier + [HP full] maxHPDamageMultiplier) / 100
    mult = 1 + (S['damageMultiplier'] + up * S['maxHPDamageMultiplier']) / 100
    dmg = max(1, rint(flat * mult + S['goldToDamage'] * gold_k))
    # WeightDivider() = 1 + weight/100 (1 for a negative weight); it divides FIRE RATE
    wdiv = 1 + weight / 100
    # ReloadSpeedMultiplier() = 1 + (fireRate + gold/1000*goldToFireRate + [HP full] maxHPFireRateMultiplier)/100
    # Negative weight (game update of 24 Dec 2026): -weight% is ADDED here, next to the other fire rate bonuses
    rsm = 1 + (S['fireRate'] + S['goldToFireRate'] * gold_k + up * S['maxHPFireRateMultiplier']
               + max(0.0, -S['weight'])) / 100
    # Bloodlust: an enemy dying within BloodlustRange() (3.2) of you starts a stack lasting
    # 1.2s * (1 + bloodlustDuration/100); each stack adds bloodlustReloadSpeedMultiplier% fire rate.
    # Uptime = 1 - exp(-rate_of_kills_in_range * duration) (Poisson), kill rate measured in recordings.
    bl_dur = P['baseBloodlustDuration'] * (1 + S['bloodlustDuration'] / 100)
    bl_up = 1 - math.exp(-R.get('bloodlustKillsInRange', 0.8) * bl_dur) if S['bloodlustReloadSpeedMultiplier'] > 0 else 0
    rsm += bl_up * S['bloodlustReloadSpeedMultiplier'] / 100
    # ReloadSpeed() = baseReloadSpeed * RSM * (1 + fireRateMultiplier/100) / WeightDivider
    reload_speed = P['baseReloadSpeed'] * max(rsm, 0.05) * (1 + S['fireRateMultiplier'] / 100) / wdiv
    rate = reload_speed / P['baseReloadTime']        # shots per second = 1 / ReloadTime()
    shots = 1 + rint(S['burst'])                     # Burst() = round(burst)
    pairs = int(S['sideCannonsPairAmount'])
    cannons = 1 + 2 * pairs * P['baseSideCannonMultiplier']   # each side cannon: Damage * 0.5
    pierce = 1 + R['pierceValue'] * S['pierce']      # pierce: no damage loss (PierceDamage() = 1)
    # Enemy mix at this floor (OpponentConfig.baseHpPerStage, mix weights in rules). Bullets needed per kill is
    # a step function (ceil), averaged over the HP the enemy still has when you shoot it.
    stage = ctx.get('stage', 0) or 0
    mix = []
    for name, w in R['enemyMix'].items():
        tab = cat.enemies.get(name)
        if tab:
            mix.append((name, w, tab[min(stage, len(tab) - 1)]))
    wsum = sum(w for _, w, _ in mix) or 1
    fr = [0.55 + 0.45 * k / 7 for k in range(8)]
    bullets_per_kill = sum(w * sum(math.ceil(e * f / dmg) for f in fr) / len(fr) for _, w, e in mix) / wsum
    ehp = sum(w * e for _, w, e in mix) / wsum
    kills = rate * shots * cannons * pierce / bullets_per_kill        # kills per second, straight line
    offense = dmg * rate * shots * cannons * pierce
    # MaxHP() = (baseHP + maxHPPerLevel*(stage+1) + HPPerMark*marks + teeth*10) * max(1e-5, 1 + healthMultiplier/100)
    hp_per_mark = max(1, P['baseHPPerMark'] + S['hpPerMark'])
    hp = (P['baseHP'] + S['maxHPPerLevel'] * (ctx.get('stage', 0) + 1) + hp_per_mark * ctx.get('marks', 0)
          + 10 * ctx.get('teeth', 0)) * max(1e-5, 1 + S['healthMultiplier'] / 100)
    # Regen() = max(0, baseRegen + regen + gold/1000*goldToRegen) * (1 + regenMultiplier/100) / (1 + regenSlow/100)
    regen = max(0.0, P['baseRegen'] + S['regen'] + S['goldToRegen'] * gold_k) \
        * (1 + S['regenMultiplier'] / 100) / (1 + S['regenSlow'] / 100)
    # Body kills: an enemy that reaches you deals (its HP left - Armor()) and dies (HandlePlayerCollision,
    # TakeDamage). HP left is taken as uniform in [0, enemy HP]: expected loss per contact
    # L = (E - A)^2 / (2E) for A < E, else 0. Small armor barely helps; armor close to E makes contacts free.
    # Tougher enemies reach you with more HP left: the share that arrives alive falls with your kill speed
    # (time to kill vs their walk time, R['approachTime'] seconds).
    a = max(armor, 0)
    loss = 0.0
    for name, w, e in mix:
        ttk = sum(math.ceil(e * f / dmg) for f in fr) / len(fr) / max(rate * shots * pierce, 1e-6)
        left = min(1.0, ttk / R['approachTime'])            # average HP share still on it at contact
        hit_e = e * left * 2                                  # uniform [0, 2*mean] -> top of the range
        l_e = (hit_e - a) ** 2 / (2 * hit_e) if a < hit_e else 0.0
        loss += w / wsum * max(l_e, R['minContactLoss'] * e)
    hit = ehp
    red = 0.0
    body = (hp * R['hpBufferShare'] + regen * 60) / max(loss, 1e-6)   # body kills you can afford per minute
    defense = body
    # Speed() = baseSpeed * (1 + moveSpeed/100) / (1 + (WeightDivider-1)*weightSpeedDividerFactor)
    speed = P['baseSpeed'] * (1 + S['moveSpeed'] / 100)
    if S['weightDoesntAffectMovement'] <= 0:
        speed /= 1 + (wdiv - 1) * P['weightSpeedDividerFactor']
    special = 0.0
    dead = dead_bonuses(S)
    for t, v in S.items():
        w = R['special'].get(t)
        if w and t not in dead:
            if t in R['gemBuffTarget']:
                v *= Counter(ids).get(R['gemBuffTarget'][t], 0)
            special += w * v
    return dict(S=S, damage=dmg, mult=mult, rate=rate, shots=shots, cannons=cannons, pierce=pierce,
                offense=offense, hp=hp, regen=regen, armor=armor, reduction=red, defense=defense,
                speed=speed, weight=S['weight'], wdiv=wdiv, hit=hit, special=special,
                ehp=ehp, kills=kills, bullets_per_kill=bullets_per_kill, loss=loss, body=body,
                bl_uptime=bl_up, bl_duration=bl_dur)


def score(cat, ids, ctx):
    W = cat.rules['weights']
    st = stats(cat, ids, ctx)
    sc = (W['offense'] * math.log(st['kills']) + W['defense'] * math.log(st['defense'])
          + W['mobility'] * math.log(max(st['speed'], 0.2)) + W['special'] * st['special'] / 10)
    return sc, st


def synergies(cat, ids):
    """Human-readable synergy lines for the current build."""
    R = cat.rules
    owned = Counter(ids)
    S = totals(cat, ids)
    out = []
    runes = [i for i in owned if cat.items.get(i, {}).get('typeName') == 'rune']
    for iid in owned:
        it = cat.items.get(iid)
        if not it:
            continue
        ar = it['associatedRune']
        if ar and ar != iid:
            if ar in owned:
                out.append(('good', _T('%s усиливает вашу руну «%s»') % (cat.name(iid), cat.name(ar))))
            else:
                out.append(('bad', _T('%s без руны «%s» почти бесполезен') % (cat.name(iid), cat.name(ar))))
        for b in it['bonuses']:
            need = R['needs'].get(b['type'])
            if need and S.get(need, 0) <= 0:
                out.append(('bad', _T('%s: «%s» не работает без %s') % (cat.name(iid), cat.bonus_text(b),
                                                                     cat.text.get(need, need).strip())))
    fams = Counter()
    for iid, n in owned.items():
        for f in item_families(cat, iid):
            fams[f] += n
    for f, n in fams.most_common():
        if n >= 2:
            out.append(('info', _T('Ветка «%s»: %d предм.') % (_T(R['familyNames'].get(f, f)), n)))
    for r in runes:
        exts = [i for i, it in cat.items.items() if it['associatedRune'] == r and i != r]
        miss = [e for e in exts if e not in owned]
        if miss:
            out.append(('tip', _T('Для руны «%s» есть камень: %s') % (cat.name(r), ', '.join(cat.name(m) for m in miss))))
    return out


def after_purchase(cat, ctx, iid):
    """ctx after paying for iid: goldTo* bonuses scale with the gold you still hold, so a gold purchase you can
    afford is compared with its price already spent. Marks are left alone (they are not spent on HP-per-mark)."""
    it = cat.items[iid]
    price = it['price'] or 0
    if it['currencyName'] == 'gold' and 0 < price <= ctx.get('gold', 0):
        return dict(ctx, gold=ctx['gold'] - price)
    return ctx


def rate_offer(cat, ids, ctx, iid, base=None, pay=False):
    """Score delta for adding iid to the build, with reasons. pay=True: it is bought (price leaves the purse)."""
    R = cat.rules
    if base is None:
        base = score(cat, ids, ctx)[0]
    new, st = score(cat, list(ids) + [iid], after_purchase(cat, ctx, iid) if pay else ctx)
    delta = new - base
    reasons = []
    it = cat.items[iid]
    owned = Counter(ids)
    ar = it['associatedRune']
    if ar and ar != iid:
        if ar in owned:
            delta += 0.6
            reasons.append(_T('усиливает вашу руну «%s»') % cat.name(ar))
        else:
            delta -= 0.4
            reasons.append(_T('нет руны «%s»') % cat.name(ar))
    S = totals(cat, ids)
    dead_after = dead_bonuses(totals(cat, list(ids) + [iid]))
    useless = [b for b in it['bonuses'] if b['type'] in dead_after]
    if useless:
        kind = _T('священного') if any('holy' in b['type'].lower() for b in useless) else _T('кровавого')
        reasons.append(_T('не работает без %s эффекта: %s') % (kind, ', '.join(cat.bonus_text(b) for b in useless)))
    if any(b['type'] in R['special'] and b['type'] not in dead_after for b in it['bonuses']):
        reasons.append(_T('особый эффект: ценность примерная'))
    for b in it['bonuses']:
        need = R['needs'].get(b['type'])
        if need:
            if S.get(need, 0) > 0:
                reasons.append(_T('работает с вашим «%s»') % (cat.text.get(need, need).strip()))
            else:
                delta -= 0.15
                reasons.append(_T('нужно «%s»') % (cat.text.get(need, need).strip()))
    fam_bonus = 0
    S_after = totals(cat, list(ids) + [iid])
    for f in item_families(cat, iid):
        if (f == 'holy' and not has_holy(S_after)) or (f == 'blood' and not has_blood(S_after)):
            continue                                  # a branch without its effect is no branch at all
        n = sum(c for i, c in owned.items() if f in item_families(cat, i))
        if n:
            fam_bonus += R['weights']['family'] * min(n, 4)
            reasons.append(_T('%s (%d в сборке)') % (_T(R['familyNames'].get(f, f)), n))
    delta += fam_bonus
    price = it['price'] or 0
    gold_eq = price * (R.get('markGoldValue', 60) if it['currencyName'] == 'marks' else 1)
    return dict(id=iid, name=cat.name(iid), delta=delta * 100, price=price, currency=it['currencyName'],
                per1000=(delta * 100 / gold_eq * 1000) if gold_eq else None, reasons=reasons,
                bonuses=[cat.bonus_text(b) for b in it['bonuses']], rare=it['rare'])


def rune_order(cat):
    """The player's own rune order (Settings, "My rune order"): list of rune ids, best first; None = off."""
    return getattr(cat, 'rune_order', None) or None


def apply_rune_order(cat, rows):
    """If the player set a rune order and every row is a rune, put the rows in that order (the helper's
    score stays in each row for display). Runes missing from the order go last, by score. Adds r['my_rank']."""
    order = rune_order(cat)
    if not order or not rows or any(item_kind(cat, r['id']) != 'rune' for r in rows):
        return rows
    rank = {iid: i for i, iid in enumerate(order)}
    for r in rows:
        r['my_rank'] = rank[r['id']] + 1 if r['id'] in rank else None
        note = _T('ваш порядок рун: №%d') % r['my_rank'] if r['my_rank'] else None
        if note and note not in (r.get('reasons') or []):
            r['reasons'] = [note] + list(r.get('reasons') or [])
    rows.sort(key=lambda r: (rank.get(r['id'], len(rank)), -(r.get('value', r['delta']) or 0)))
    return rows


def rune_scores(cat, ids=(), ctx=None):
    """The helper's own score of every rune (ignoring the player's order), best first: [(id, delta)]."""
    runes = [i for i, it in cat.items.items() if it['typeName'] == 'rune']
    saved, cat.rune_order = getattr(cat, 'rune_order', None), None
    try:
        rows = choose(cat, list(ids), ctx or dict(stage=0, gold=0, marks=0), runes)
    finally:
        cat.rune_order = saved
    return [(r['id'], r['delta']) for r in rows]


def default_rune_order(cat):
    """Starting order for the Runes tab: by the helper's score for an empty build on floor 1."""
    return [i for i, _ in rune_scores(cat)]


def choose(cat, ids, ctx, options):
    """Rank free choices (gate gems, runes): best first. Unknown ids are kept with delta None."""
    base = score(cat, ids, ctx)[0]
    rows = []
    for iid in options:
        if iid in cat.items:
            r = rate_offer(cat, ids, ctx, iid, base)
            r['stats'] = stat_change(cat, ids, ctx, iid)
        else:
            r = dict(id=iid, name=iid, delta=None, bonuses=[], reasons=[_T('нет в каталоге')], stats='')
        rows.append(r)
    rows.sort(key=lambda r: -(r['delta'] if r['delta'] is not None else -1e9))
    return apply_rune_order(cat, rows)


def need_text(cat, ids, ctx):
    """What the build lacks most right now: compare +10% kill speed vs +10% body capacity in score terms."""
    W = cat.rules['weights']
    s = stats(cat, ids, ctx)
    off_gain = W['offense'] * math.log(1.1)
    def_gain = W['defense'] * math.log(1.1)
    # a weak side counts more: below ~1 kill/s or ~30 body kills/min the run starts to stall
    off_need = off_gain * max(1.0, 1.0 / max(s['kills'], 0.05))
    def_need = def_gain * max(1.0, 30.0 / max(s['body'], 0.5))
    if s['wdiv'] >= 2:
        return _T('Сейчас нужнее: снизить вес (скорострельность делится на %.1f)') % s['wdiv']
    if off_need > def_need * 1.2:
        return _T('Сейчас нужнее: урон и скорострельность (врагов убиваете медленно)')
    if def_need > off_need * 1.2:
        return _T('Сейчас нужнее: реген%s (столкновения дорого стоят)') % (
            _T(' и броня') if s['armor'] > s['ehp'] * 0.5 else _T('; броня пока мала против ОЗ врагов'))
    return _T('Баланс атаки и живучести ровный')


def stat_change(cat, ids, ctx, iid, pay=False):
    """Short text: how the main stats change if iid is taken (pay=True: bought, its price spent)."""
    a = stats(cat, ids, ctx)
    b = stats(cat, list(ids) + [iid], after_purchase(cat, ctx, iid) if pay else ctx)
    parts = []
    for key, label, fmt in (('damage', _T('урон'), '%d'), ('rate', _T('выстр/с'), '%.2f'), ('shots', _T('пуль'), '%d'),
                            ('cannons', _T('пушки'), '%.0f'), ('hp', _T('ОЗ'), '%.0f'), ('regen', _T('реген'), '%.1f'),
                            ('armor', _T('броня'), '%d'), ('speed', _T('скорость'), '%.2f'),
                            ('body', _T('телом/мин'), '%.0f')):
        if abs(b[key] - a[key]) > 1e-6:
            parts.append('%s %s→%s' % (label, fmt % a[key], fmt % b[key]))
    for key, label in (('offense', _T('атака')), ('defense', _T('живучесть'))):
        if a[key] and abs(b[key] / a[key] - 1) > 0.001:
            parts.append('%s %+.1f%%' % (label, (b[key] / a[key] - 1) * 100))
    return ', '.join(parts)


def rank_shop(cat, ids, ctx, offer_ids):
    base = score(cat, ids, ctx)[0]
    rows = [rate_offer(cat, ids, ctx, i, base, pay=True) for i in offer_ids if i in cat.items]
    gold, marks = ctx.get('gold', 0), ctx.get('marks', 0)
    for r in rows:
        have = marks if r['currency'] == 'marks' else gold
        r['affordable'] = r['price'] <= have
    rows.sort(key=lambda r: (-(r['per1000'] if r['per1000'] is not None else r['delta']), -r['delta']))
    return rows


def load_save(path=SAVE_PATH):
    s = json.load(open(path, encoding='utf-8'))
    g = s.get('currentGameSave') or {}
    purchased = {}
    for city in CITIES:
        for e in s.get('PurchasedIn_' + city.capitalize(), []) or []:
            if e.get('n'):
                purchased[e['str']] = city
    ids = [norm_id(x) for x in (g.get('itemIDs') or []) if isinstance(x, str)]
    ctx = dict(gold=g.get('gold', 0) or 0, marks=g.get('marks', 0) or 0, level=g.get('currentLevel', 0) or 0,
               stage=g.get('currentStage', 0) or 0, hp=g.get('hp', 0), rerolls=g.get('rerolls', 0),
               teeth=s.get('teeth', 0) or 0,
               started=g.get('started', False), menu=g.get('currentCatacombsMenu', -1),
               visited=s.get('visitedCatacombRooms', []), banned=g.get('bannedItems', []),
               favored=g.get('favoredItems', []), raw_ids=g.get('itemIDs'))
    return ids, ctx, purchased, s


def guess_city(ctx):
    """Shop city of the room the player is in (ctx['room'], read live from memory); None if unknown.
    The save's visitedCatacombRooms lists rooms in order of first discovery ever, not this run's route."""
    room = ctx.get('room') or ''
    low = room.lower()
    for c in CITIES:
        if c in low and room.startswith('CatacombScene'):
            return c
    return None


def shop_items(cat, city):
    return cat.shops.get(SHOP_ALIAS.get(city, city), [])


# ---------------------------------------------------------------------------------------------------
# Choices that look ahead (gates, gem sacrifice in shops, rune ban/favor)
# ---------------------------------------------------------------------------------------------------
SEGMENTS_PER_FLOOR = 32


def item_kind(cat, iid):
    it = cat.items.get(iid)
    return it['typeName'] if it else None


def gate_choice(cat, ids, ctx, options, segment=0, next_options=None):
    """Rank gate options looking ahead: gems stay for the whole run, floor runes are lost after the boss.

    gem value  = (1-f) * delta(this floor) + f * delta(next floor),  f = rules.gemFutureWeight
    rune value = delta(this floor) * share of the floor still ahead (+ boss fight)
    """
    f = cat.rules.get('gemFutureWeight', 0.6)
    stage = ctx.get('stage', 0) or 0
    nxt = dict(ctx, stage=stage + 1)
    now_rows = {r['id']: r for r in choose(cat, ids, ctx, options)}
    next_rows = {r['id']: r for r in choose(cat, ids, nxt, options)}
    left = max(0.15, 1 - (segment or 0) / SEGMENTS_PER_FLOOR)
    out = []
    for iid in options:
        r = dict(now_rows.get(iid) or dict(id=iid, name=iid, delta=None, bonuses=[], reasons=[], stats=''))
        if r['delta'] is None:
            out.append(r)
            continue
        kind = item_kind(cat, iid)
        if kind == 'rune':
            r['value'] = r['delta'] * (left + 0.25)            # + boss fight on this floor
            r['horizon'] = _T('до конца этажа (%.0f%% осталось)') % (left * 100)
        else:
            r['value'] = (1 - f) * r['delta'] + f * next_rows[iid]['delta']
            r['horizon'] = _T('до конца забега (этаж %d: %+.0f)') % (stage + 2, next_rows[iid]['delta'])
        out.append(r)
    # look one gate ahead (the game shows two gates): an option is worth its own value plus the best
    # follow-up it makes possible on the next gate (e.g. a rune now and its gem on the next gate)
    if next_options and all(o in cat.items for o in next_options):
        for r in out:
            if r.get('value') is None:
                continue
            nxt_rows = gate_choice(cat, ids + [r['id']], ctx, next_options, segment=(segment or 0) + 1)
            follow = nxt_rows[0] if nxt_rows and nxt_rows[0].get('value') is not None else None
            if follow:
                r['follow'] = follow['name']
                r['value_now'] = r['value']
                r['value'] = r['value'] + 0.5 * follow['value']
    out.sort(key=lambda r: -(r.get('value') if r.get('value') is not None else -1e9))
    return apply_rune_order(cat, out)


def gem_to_give(cat, ids, ctx, amount=1, candidates=None):
    """Shop offerings cost gems: which gem type hurts least to give away (judged on the next floor)."""
    nxt = dict(ctx, stage=(ctx.get('stage', 0) or 0) + 1)
    base = score(cat, ids, nxt)[0]
    have = Counter(ids)
    out = []
    for gem in candidates or [i for i in have if item_kind(cat, i) == 'gem']:
        if have.get(gem, 0) < amount:
            continue
        rest = list(ids)
        for _ in range(amount):
            rest.remove(gem)
        loss = (base - score(cat, rest, nxt)[0]) * 100
        txt = stat_change(cat, rest, nxt, gem)          # "a→b" = without → with; show as losing it
        txt = re.sub(r'(\S+)→(\S+)', lambda m: '%s→%s' % (m.group(2), m.group(1)), txt)
        txt = re.sub(r'([+-])(\d+\.\d+%)', lambda m: ('-' if m.group(1) == '+' else '+') + m.group(2), txt)
        out.append(dict(id=gem, name=cat.name(gem), have=have[gem], loss=loss, stats=txt))
    out.sort(key=lambda r: r['loss'])
    return out


def rune_plan(cat, ids, ctx, pool=None, banned=(), favored=()):
    """Rank runes for the NEXT floor with the items that persist (gems, trinkets, permanent runes).

    Ban the runes that would hurt or barely help (they would otherwise take gate slots),
    favor the ones that help most.
    """
    keep = [i for i in ids if item_kind(cat, i) != 'rune' or i in ctx.get('permanent', ())]
    nxt = dict(ctx, stage=(ctx.get('stage', 0) or 0) + 1)
    pool = pool or [i for i, it in cat.items.items() if it['typeName'] == 'rune']
    rows = choose(cat, keep, nxt, pool)
    for r in rows:
        r['banned'] = r['id'] in banned
        r['favored'] = r['id'] in favored
    return rows


# ---------------------------------------------------------------------------------------------------
# Rune pool (R.RandomItemIDsFromPool): unlocked (or not unlockable), not banned, requirement met
# (holy needs a holy effect, blood needs a blood effect), rare runes pass an extra random roll.
# A rune gate shows 2 different runes from the pool.
# ---------------------------------------------------------------------------------------------------
RUNE_GATES_PER_FLOOR = 6          # segments 4, 9, 14, 20, 25, 30 in the logs


def rune_pool(cat, ids, unlocked=(), banned=()):
    S = totals(cat, ids)
    has_holy = any(k.startswith('holy') and v > 0 for k, v in S.items())
    has_blood = any(k.startswith(('bloodlust', 'bloodbile', 'bloodbat')) and v > 0 for k, v in S.items())
    pool = {}
    for iid, it in cat.items.items():
        if it['typeName'] != 'rune' or iid in banned:
            continue
        if it['unlockable'] and iid not in unlocked:
            continue
        if it['requirementName'] == 'holy' and not has_holy or it['requirementName'] == 'blood' and not has_blood:
            continue
        pool[iid] = 0.5 if it['rare'] else 1.0
    return pool


def expected_gate_best(values, pool):
    """E[max(value)] of one rune gate = 2 different runes drawn from the weighted pool."""
    ids = list(pool)
    tot = sum(pool.values())
    if len(ids) < 2:
        return max((values.get(i, 0) for i in ids), default=0)
    e = 0.0
    for a in ids:
        pa = pool[a] / tot
        rest = tot - pool[a]
        for b in ids:
            if b != a:
                e += pa * pool[b] / rest * max(values.get(a, 0), values.get(b, 0))
    return e


def ban_advice(cat, ids, ctx, unlocked=(), banned=(), candidates=None, gates=RUNE_GATES_PER_FLOOR):
    """For each rune you could ban: how much the expected value of next floor's rune gates rises."""
    keep = [i for i in ids if item_kind(cat, i) != 'rune']
    nxt = dict(ctx, stage=(ctx.get('stage', 0) or 0) + 1)
    pool = rune_pool(cat, keep, unlocked, banned)
    rows = {r['id']: r for r in choose(cat, keep, nxt, list(pool))}
    values = {i: max(0.0, rows[i]['delta'] or 0) for i in pool}
    base = expected_gate_best(values, pool)
    out = []
    for c in candidates or list(pool):
        if c not in pool:
            continue
        p2 = {k: v for k, v in pool.items() if k != c}
        gain = (expected_gate_best(values, p2) - base) * gates
        out.append(dict(id=c, name=cat.name(c), value=values.get(c, 0), ban_gain=gain, pool=len(pool)))
    out.sort(key=lambda r: -r['ban_gain'])
    return out, base


# ---------------------------------------------------------------------------------------------------
# Catacombs: route between floors and "save gold for the next shop"
# ---------------------------------------------------------------------------------------------------
ROOM_CITY = {'CatacombScene_Rome': 'rome', 'CatacombScene_Lisbon': 'lisbon', 'CatacombScene_Naples': 'naples',
             'CatacombScene_Lyon': 'lyon', 'CatacombScene_Constantinople': 'constantinople',
             'CatacombScene_Carcassonne': 'mercs', 'CatacombScene_Paris': 'mephisto'}
# CatacombsUniqueObjectName: what opens each locked door and where to get it (community map, Steam guide 3846167145)
KEY_RU = {1: _T('рычаг в Лионе'), 2: _T('ключ от Парижа из Неаполя'), 3: _T('рычаг в Лиссабоне или ключ из Антиохии'),
          4: _T('огненный шар из Парижа'), 5: _T('труба из Константинополя'), 6: _T('лестница из Авиньона')}
# which door of the room leads where (same guide)
DOOR_RU = {
    ('CatacombScene_Rome', 'CatacombScene_Bologna'): _T('дверь рядом с торговцем'),
    ('CatacombScene_Rome', 'CatacombScene_Lyon'): _T('проход в стене слева'),
    ('CatacombScene_Clermont', 'CatacombScene_Lyon'): _T('решётка справа'),
    ('CatacombScene_Clermont', 'CatacombScene_Paris'): _T('большие ворота слева'),
    ('CatacombScene_Lyon', 'LevelDoor_Toulouse'): _T('дверь справа'),
    ('CatacombScene_Lyon', 'CatacombScene_Avignon'): _T('люк в полу слева'),
    ('CatacombScene_Carcassonne', 'LevelDoor_Marseille'): _T('решётка справа'),
    ('CatacombScene_Carcassonne', 'CatacombScene_Lisbon'): _T('лестница слева'),
    ('CatacombScene_Avignon', 'LevelDoor_Marseille'): _T('дверь справа'),
    ('CatacombScene_Paris', 'CatacombScene_Lisbon'): _T('решётка слева от торговца'),
    ('CatacombScene_Lisbon', 'LevelDoor_Inab'): _T('деревянная дверь'),
    ('CatacombScene_Lisbon', 'CatacombScene_Malta'): _T('проход справа у водопада'),
    ('CatacombScene_Antioch', 'CatacombScene_Naples'): _T('дверь слева'),
    ('CatacombScene_Antioch', 'CatacombScene_Constantinople'): _T('люк наверху справа'),
    ('CatacombScene_Constantinople', 'CatacombScene_Rome'): _T('решётка справа'),
    ('CatacombScene_Malta', 'LevelDoor_Anagni'): _T('дверь ближе к центру'),
    ('CatacombScene_Naples', 'LevelDoor_Anagni'): _T('дверь слева'),
}
# The game's story run (R.InHistoricalSequence, from the game code): GameSave.playedLevels must be, in order,
# Cluny, Inab, Toulouse, Anagni, Marseille. playedLevels holds indexes into LevelSettings.levels:
LEVEL_DOOR = {0: 'LevelDoor_Anagni', 1: 'LevelDoor_Cluny', 2: 'LevelDoor_Toulouse', 3: 'LevelDoor_Marseille',
              4: 'LevelDoor_Inab', 5: 'LevelDoor_Sorbonne'}
STORY = [1, 4, 2, 0, 3]


def story_step(played):
    """Where the story run stands: ('next', level index) / ('done', None) / ('broken', index that broke it)."""
    played = list(played or [])
    for i, lv in enumerate(played[:len(STORY)]):
        if lv != STORY[i]:
            return 'broken', i
    if len(played) >= len(STORY):
        return 'done', None
    return 'next', STORY[len(played)]


def story_lines(cat, room, played, keys=(), scrolls=None):
    """Lines for the route panel: the next level of the story run and the way to it from `room`.
    [(text, kind)] with kind 'head' / 'path' / 'locked' / 'tip' / 'dim'."""
    state, arg = story_step(played)
    names = [room_ru(cat, LEVEL_DOOR[i]).replace(_T('выход '), '') for i in STORY]
    out = []
    if state == 'broken':
        out.append((_T('Прохождение: в этом забеге порядок уже другой (этап %d) — нужен новый забег') % (arg + 1), 'dim'))
        out.append(('  ' + ' → '.join(names), 'dim'))
        return out
    if state == 'done':
        out.append((_T('Прохождение: все 5 уровней по порядку пройдены'), 'head'))
        out.append((_T('  положите свитки на полки (Неаполь)') +
                    (_T(' — у вас %d') % scrolls if scrolls else ''), 'tip'))
        return out
    k = len(played or [])
    trail = ' → '.join(('[%s]' % n) if i == k else n for i, n in enumerate(names))
    out.append((_T('Прохождение, этап %d из 5: %s') % (k + 1, trail), 'head'))
    target = LEVEL_DOOR[arg]
    if not room:
        return out
    if k == 0:
        out.append((_T('  первый уровень забега — Клюни'), 'path'))
        return out
    ways = [p for p in routes(cat, room, keys) if p['path'][-1] == target]
    if not ways:
        out.append((_T('  отсюда к выходу %s дороги нет') % names[k], 'dim'))
        return out
    for p in ways[:2]:
        txt = ' → '.join(room_ru(cat, r) for r in p['path'][1:])
        door = DOOR_RU.get((room, p['path'][1])) if len(p['path']) > 1 else None
        if door:
            txt = '[%s] ' % door + txt
        if p['need']:
            out.append(('  ' + txt + _T('  (нужно: %s)') % ', '.join(KEY_RU.get(x, str(x)) for x in p['need']),
                        'locked'))
        else:
            out.append(('  ' + txt, 'path'))
    return out


SORBONNE_AFTER = 5      # after five combat stages in a run, the next combat exit leads to the Sorbonne


def room_ru(cat, room):
    if not room:
        return '?'
    city = room.split('_', 1)[-1]
    if room.startswith('LevelDoor_'):
        return _T('выход ') + {'Cluny': _T('Клюни'), 'Toulouse': _T('Тулуза'), 'Marseille': _T('Марсель'), 'Anagni': _T('Ананьи'),
                           'Inab': _T('Инаб'), 'Sorbonne': _T('Сорбонна')}.get(city, city)
    return {'Rome': _T('Рим'), 'Lisbon': _T('Лиссабон'), 'Naples': _T('Неаполь'), 'Lyon': _T('Лион'), 'Constantinople': _T('Константинополь'),
            'Carcassonne': _T('Каркассон (наёмники)'), 'Paris': _T('Париж (Мефисто)'),
            'Bologna': _T('Болонья (бан рун)'), 'Clermont': _T('Клермон'), 'Avignon': _T('Авиньон'), 'Malta': _T('Мальта'),
            'Antioch': _T('Антиохия')}.get(city, city)
    return {'Bologna': _T('Болонья (бан рун)'), 'Clermont': _T('Клермон'), 'Avignon': _T('Авиньон'), 'Malta': _T('Мальта'),
            'Antioch': _T('Антиохия'), 'Paris': _T('Париж')}.get(city, city)


def current_room(cat, room):
    """The room the player stands in: the name of CatacombsManager.currentInteractionManager read from memory.
    SaveFile.visitedCatacombRooms is NOT a route: the game adds a room there only the first time it is ever
    discovered (Analytics.CheckHasDiscoveredAllRooms, achievement at 18), so it cannot tell where you are."""
    return room if room in (cat.catacombs.get('rooms') or {}) else None


def routes(cat, room, keys=()):
    """All forward paths from `room` to an exit: [{'path': [rooms], 'need': [keys missing]}], open ones first."""
    doors = cat.catacombs.get('doors', [])
    out = []

    def walk(r, path, need):
        if (cat.catacombs.get('rooms') or {}).get(r) == 'exit':
            out.append(dict(path=path, need=need))
            return
        for d in doors:
            if d['from'] == r and d['to'] not in path:
                walk(d['to'], path + [d['to']], need + ([d['key']] if d['key'] and d['key'] not in keys else []))
    if room:
        walk(room, [room], [])
    out.sort(key=lambda x: (len(x['need']), len(x['path'])))
    return out


def shop_outlook(cat, ids, ctx, city):
    """Expected value of a visit to `city`'s shop: the shop shows `slots` random items of its pool; the expected
    best per-1000 among them (order statistics over the ranked pool). Gold is not limited here (it is a plan)."""
    pool = shop_items(cat, city)
    if not pool:
        return None
    rows = rank_shop(cat, ids, dict(ctx, gold=1e9, marks=1e9), pool)
    vals = sorted((((r['per1000'] or 0.0), r) for r in rows), key=lambda x: x[0])
    n, k = len(vals), min(cat.shop_slots.get(city, 3), len(vals))
    from math import comb
    exp = 0.0
    for i, (v, _) in enumerate(vals):        # P(item i is the best of k drawn) = C(i, k-1) / C(n, k)
        if i >= k - 1:
            exp += max(v, 0.0) * comb(i, k - 1) / comb(n, k)
    top = [r for _, r in sorted(vals, key=lambda x: -x[0])[:3] if (r['delta'] or 0) > 0]
    return dict(city=city, expected=exp, top=top, slots=k, currency=top[0]['currency'] if top else 'gold')


def catacomb_plan(cat, ids, ctx, room, keys=(), here_offers=()):
    """Route advice for the catacomb panel: open paths with their shops, and whether to spend here or save."""
    lines = []
    paths = routes(cat, room, keys)
    if not paths:
        return lines, None
    seen = set()
    for p in paths[:4]:
        names = [room_ru(cat, r) + (' $' if ROOM_CITY.get(r) else '') for r in p['path'][1:]]
        txt = ' → '.join(names)
        if txt in seen:
            continue
        seen.add(txt)
        door = DOOR_RU.get((room, p['path'][1])) if len(p['path']) > 1 else None
        if door:
            txt = '[%s] ' % door + txt
        if p['need']:
            txt += _T('  (нужно: %s)') % ', '.join(KEY_RU.get(k, str(k)) for k in p['need'])
        lines.append((txt, not p['need']))
    if (ctx.get('stage') or 0) >= SORBONNE_AFTER:
        lines.append((_T('После %d боевых этапов любой боевой выход ведёт в Сорбонну') % SORBONNE_AFTER, True))
    # shops still ahead on OPEN paths
    ahead = []
    for p in paths:
        if p['need']:
            continue
        for r in p['path'][1:]:
            c = ROOM_CITY.get(r)
            if c and c not in [a['city'] for a in ahead]:
                o = shop_outlook(cat, ids, ctx, c)
                if o:
                    ahead.append(o)
    verdict = None
    gold_ahead = [a for a in ahead if a['currency'] == 'gold']
    if here_offers is not None and gold_ahead:
        here = [r for r in rank_shop(cat, ids, ctx, list(here_offers)) if r['currency'] == 'gold' and (r['delta'] or 0) > 0]
        here_best = max((r['per1000'] or 0) for r in here) if here else 0.0
        best_next = max(gold_ahead, key=lambda a: a['expected'])
        if best_next['expected'] > 1.25 * here_best + 0.5:
            verdict = (_T('Копите: дальше магазин %s, там в среднем %+.1f на 1000 против %+.1f здесь') % (
                CITY_RU.get(best_next['city'], best_next['city']), best_next['expected'], here_best),
                best_next)
        elif here:
            verdict = (_T('Тратьте здесь: дальше по пути не лучше (%s %+.1f на 1000)') % (
                CITY_RU.get(best_next['city'], best_next['city']), best_next['expected']), None)
    return lines, verdict


def route_values(cat, ids, ctx, room, keys=()):
    """Every path from `room` to an exit with what it offers, best open path first.

    A path is worth the shops on it: for each shop, the expected best 'per 1000' among the items it will show
    (shop_outlook: the shop draws `slots` random items from its pool, ranked for YOUR build). The banwall room
    (Bologna) adds nothing here (it is a rune choice, not a purchase). Ties: fewer rooms first.
    Returns [{'path', 'need', 'shops': [(city, expected)], 'score', 'open'}]."""
    out = []
    cache = {}
    for p in routes(cat, room, keys):
        shops = []
        for r in p['path'][1:]:
            c = ROOM_CITY.get(r)
            if c:
                if c not in cache:
                    cache[c] = shop_outlook(cat, ids, ctx, c)
                if cache[c]:
                    shops.append((c, cache[c]['expected']))
        out.append(dict(path=p['path'], need=p['need'], shops=shops, open=not p['need'],
                        score=sum(max(0.0, v) for _, v in shops)))
    out.sort(key=lambda x: (not x['open'], -x['score'], len(x['path'])))
    return out


def map_layout(cat):
    """Columns for drawing the catacomb map: depth = longest chain of doors from a starting room; exits last.
    Returns {room: (column, row)}."""
    rooms = cat.catacombs.get('rooms') or {}
    doors = cat.catacombs.get('doors') or []
    depth = {}

    def d(r, seen=()):
        if r in depth:
            return depth[r]
        prev = [x['from'] for x in doors if x['to'] == r and x['from'] not in seen]
        depth[r] = 0 if not prev else 1 + max(d(p, seen + (r,)) for p in prev)
        return depth[r]
    for r in rooms:
        d(r)
    last = max([depth[r] for r in rooms if rooms[r] != 'exit'] + [0]) + 1
    cols = {}
    for r in rooms:
        cols.setdefault(last if rooms[r] == 'exit' else depth[r], []).append(r)
    # order rooms in a column by where their neighbours are (fewer crossing doors), a few sweeps both ways
    frac = {}
    for c, lst in cols.items():
        lst.sort()
        for i, r in enumerate(lst):
            frac[r] = (i + 0.5) / len(lst)
    for _ in range(4):
        for c in sorted(cols):
            def key(r):
                nb = [frac[x['from']] for x in doors if x['to'] == r and x['from'] in frac] + \
                     [frac[x['to']] for x in doors if x['from'] == r and x['to'] in frac]
                return (sum(nb) / len(nb)) if nb else frac[r]
            cols[c].sort(key=key)
            for i, r in enumerate(cols[c]):
                frac[r] = (i + 0.5) / len(cols[c])
    out = {}
    for c, lst in cols.items():
        for i, r in enumerate(lst):
            out[r] = (c, i)
    return out
