"""Short-horizon combat simulation for choosing where to stand (read-only model, no game access).

Geometry from GameAssembly.dll:
  - main gun fires straight ahead (+z); side cannon pair k fires at +-k * SideCannonSpread() degrees,
    SideCannonSpread() = max(minCannonSpread, 66 + sideCannonsSpread) / (1.9 * pairs); side bullets deal 50%.
  - bullet width = BulletSize() (0.48 + bulletSize); enemy half width ~ 0.45 * OpponentConfig.size.
  - a bullet passes through `pierce` enemies without losing damage.
  - an enemy that reaches you deals (HP left - Armor()) and dies; it still drops gold / marks.
  - a troll dying explodes (TrollExplosion.range ~3): nearby enemies die too.
Hazards (fire on the floor, telegraphed arrows / instant attacks) cost HP while you stand in them.
"""
import math
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from i18n import T as _T  # noqa: E402

LANE_X = [-2.92, -1.75, -0.58, 0.58, 1.75, 2.92]
POSITIONS = sorted(LANE_X + [(a + b) / 2 for a, b in zip(LANE_X, LANE_X[1:])])   # 11 spots
PLAYER_HALF = 0.4
ENEMY_HALF = 0.45
TROLL_RADIUS = 3.0
MOVE_COST = 0.05          # score per unit of sideways travel (the player moves constantly)
DETOUR_MAX = 2.2          # how far a side trip for body kills may go
CHAIN3 = True             # plan chains of three key targets
LETHAL_WINDOW = 3.0       # 'deadly here' looks only this far ahead (later threats you will dodge; they still cost score)
HP_W_SAFE, HP_W_DANGER = 4.0, 14.0
RESERVE, RESERVE_W = 0.35, 60.0
HP_CAP = 15000.0     # HP costs are counted against at most this much HP: with 200 000 HP a 5 000 hit still matters
BOSS_DMG_W = 10.0    # score for taking a boss's whole max HP ("hit the boss from here"; e['dv'] = this / max HP)      # experimental advisor: HP reserve (share of max HP) and the price of using it   # HP cost weight when healthy / near death (see hp_cost)
REACTION = 0.3            # seconds before you react to a new advice
DANGER_SIDE = 0.35        # extra margin around enemies whose touch would cost half your HP or more
DANGER_FRONT = 0.8
CONTACT_FRONT = 1.4        # body contact happens this far in front of the player (measured in recordings: 1.1-2.0)
BLOOD_RANGE = 3.2          # Player.BloodlustRange(): an enemy dying this close starts a bloodlust stack
BLOOD_KILL_VALUE = 0.6
# enemies worth killing EARLY: (bonus, seconds over which the bonus fades)
# (priests are ordinary enemies that drop a gem: their priority comes from the gem value, not from urgency)
BULLET_SIZE_MAX = 2.6      # BulletBehavior.Setup caps the bullet size (was 4 before the update of 24 Dec 2026)


def bullet_size(P, st):
    return min(P['baseBulletSize'] + st['S'].get('bulletSize', 0), BULLET_SIZE_MAX)


URGENT = {'Centaur': (4.0, 3.0), 'Grunt_FireCharge': (4.0, 3.0), 'Grunt_Lance': (3.0, 3.0), 'Gargoyle': (2.0, 3.0)}


KEY_NAMES = ('GoldenImp', 'MarkImp')


def is_key(e):
    """Targets worth running for: priests (gem), golden imps (gold), mark imps (+HP)."""
    return bool(e.get('item')) or e['name'] in KEY_NAMES or e['name'].startswith('Priest')


def heal_of(e, st, P):
    """HP restored when this enemy is taken (from the game code):
    - regen priest gem: Player.GetItem -> GainHP(min(5 * Regen() after the gem, missing HP)), x2 with the
      regen gem buff trinket, two gems with priestsGive2Gems_Regen; other gems do not heal;
    - mark imp: GainMark -> GainHP(HPPerMark * HPMultiplier) (max HP grows by the same amount)."""
    S = st['S']
    if e.get('item') == 'gem_regen':
        mult = (1 + S.get('regenMultiplier', 0) / 100) / (1 + S.get('regenSlow', 0) / 100)
        n = 2 if S.get('priestsGive2Gems_Regen', 0) > 0 else 1
        h, regen = 0.0, st['regen']
        for _ in range(n):
            regen += 6.0 * mult
            h += 5.0 * regen * (2 if S.get('regenGemBuff', 0) > 0 else 1)
        return h, 0.0
    if e['name'] == 'MarkImp':
        hpm = max(1.0, P.get('baseHPPerMark', 10) + S.get('hpPerMark', 0)) \
            * max(1e-5, 1 + S.get('healthMultiplier', 0) / 100)
        return hpm, hpm
    return 0.0, 0.0


def bullet_hp(hp, st):
    """HP an enemy really soaks up: it dies only to whole bullets, so the last bullet's excess is wasted
    (a 59-damage bullet on a 22-HP imp loses 37). Rounded up to whole main-gun bullets."""
    d = st.get('damage', 0)
    return math.ceil(hp / d - 1e-9) * d if d > 0 and hp > 0 else hp


def shot_hp(e, st, exe):
    """Damage the guns must deal to take this enemy down: whole bullets down to its execute floor.
    Its real HP left at any moment = shot_hp left - (shot_hp at the start - HP at the start)."""
    floor = 0.0 if e.get('boss') else exe * e.get('maxhp', e['hp'])
    return bullet_hp(max(0.0, e['hp'] - floor), st)


def execute_share(st):
    """OpponentHealth.ExtraDamageEffect: an enemy dies at once when its HP <= ExecuteThreshold() * max HP,
    ExecuteThreshold() = total 'execute' bonus / 100 (Lead Nail: 20)."""
    return max(0.0, min(1.0, st['S'].get('execute', 0) / 100.0))


class DamageMeter:
    """Measures in the fight how much damage the hero REALLY deals, against what the model's guns would deal.

    Many damage sources are not in the model (fire, plague, chain lightning, aura, holy attacks, echo, bats...),
    and they differ from build to build. So: every frame, HP the enemies lost (drops only; an enemy that vanished
    ahead of you counts down to its execute floor) is split into
      - damage to enemies in the line of fire  -> compared with the model's ray damage  -> `scale` for the rays,
      - damage to enemies outside it            -> spread over them                    -> `ambient` dps per enemy.
    Both are sums over the last WINDOW seconds; with too little shooting in the window the values stay neutral.
    """
    WINDOW = 3.0
    MIN_MODEL = 1.5            # seconds of main-gun damage the window must hold before `scale` is trusted
    SCALE_MIN, SCALE_MAX = 0.25, 6.0
    REACH = 16.0               # enemies farther ahead than this are not counted (off screen / not shot yet)

    def __init__(self):
        self.prev = {}         # id -> (hp, z, floor, in_ray)
        self.rows = []         # (t, obs_ray, model_ray, obs_off, off_count_dt)
        self.t = None

    def _in_rays(self, enemies, st, P, px, pz):
        """{id: model dps on it} for the current position, and the set of ids crossed by any ray."""
        rays = [(math.tan(math.radians(a)), d) for a, d in weapon_rays(st, P)]
        k_hit = 1 + int(st['S'].get('pierce', 0))
        bhalf = bullet_size(P, st) / 2
        dps, crossed = {}, set()
        for tg, d in rays:
            hits = []
            for e in enemies:
                dz = e['pos'][2] - pz
                if 0.2 < dz <= self.REACH and abs(e['pos'][0] - (px + tg * dz)) <= bhalf + ENEMY_HALF * e.get('size', 1):
                    hits.append((dz, e))
                    crossed.add(e['ptr'])
            hits.sort(key=lambda h: h[0])
            for _, e in hits[:k_hit]:
                if not e.get('blocks'):
                    dps[e['ptr']] = dps.get(e['ptr'], 0.0) + d
        return dps, crossed

    def update(self, now, enemies, st, P, px, pz):
        enemies = [e for e in enemies if not e.get('boss') and e['pos'][2] > pz - 0.5]
        exe = execute_share(st)
        cur = {e['ptr']: e for e in enemies}
        dt = 0.0 if self.t is None else now - self.t
        if self.t is not None and 0.0 < dt < 0.5:
            obs_ray = obs_off = 0.0
            for pid, (hp0, z0, floor0, in_ray) in self.prev.items():
                e = cur.get(pid)
                if e is not None:
                    lost = max(0.0, hp0 - e['hp'])
                elif z0 > pz + CONTACT_FRONT + 0.6:          # vanished ahead of you: shot down
                    lost = bullet_hp(max(0.0, hp0 - floor0), st)     # whole bullets, as the model counts
                else:
                    continue                                 # reached you or walked past
                if in_ray:
                    obs_ray += lost
                else:
                    obs_off += lost
            model = sum(self.dps.values()) * dt
            n_off = sum(1 for pid, v in self.prev.items() if not v[3])
            self.rows.append((now, obs_ray, model, obs_off, n_off * dt))
        elif dt >= 0.5:
            self.rows = []                                   # pause / gap: start over
        self.rows = [r for r in self.rows if now - r[0] <= self.WINDOW]
        self.t = now
        self.dps, crossed = self._in_rays(enemies, st, P, px, pz)
        self.prev = {e['ptr']: (e['hp'], e['pos'][2], exe * e.get('maxhp', e['hp']),
                                e['ptr'] in self.dps or e['ptr'] in crossed)
                     for e in enemies if e['pos'][2] - pz <= self.REACH}
        return self.values(st)

    def values(self, st):
        """(scale for the model's ray damage, extra dps every enemy ahead takes from other sources)."""
        obs = sum(r[1] for r in self.rows)
        model = sum(r[2] for r in self.rows)
        main = st['damage'] * st['shots'] * st['rate']
        scale = 1.0
        if model >= self.MIN_MODEL * main and model > 0:
            scale = max(self.SCALE_MIN, min(self.SCALE_MAX, obs / model))
        off_n = sum(r[4] for r in self.rows)
        ambient = sum(r[3] for r in self.rows) / off_n if off_n >= 1.0 else 0.0
        return scale, ambient


# Lane hoppers: OpponentMovement_Swarm dashes to a free ADJACENT slot on a random timer (RandomDash /
# OpponentsManager.NearestSwarmDashSlot) - not toward you. Rate of lane changes per second while approaching,
# measured in recordings (Imp_Swarm changed lane in 77% of approaches from 8.5 m to 2.2 m, others 5-10%).
HOP_RATE = {'Imp_Swarm': 0.77, 'Imp_Rat': 0.055, 'Imp_Scarce': 0.038, 'Flea': 0.027}
HOP_MIN = 0.05
HOP_WINDOW = 0.8     # a hop earlier than this before contact you see and dodge (the plan is redone every 0.1 s and
                     # the dash itself takes 0.5 s): only a last-moment hop is a real risk


def expand_hoppers(enemies, pz, v_default=6.0):
    """An imp that may hop to the next lane before it reaches you becomes three weighted copies (its lane and the
    lanes on both sides, weights = chances), so a spot is charged the EXPECTED contact, not a coin flip."""
    out = []
    for e in enemies:
        rate = HOP_RATE.get(e['name'])
        if not rate or e.get('boss') or 'w' in e:
            out.append(e)
            continue
        v = -e['vz'] if e['vz'] is not None and e['vz'] < -0.2 else v_default
        t = max(0.0, (e['pos'][2] - pz - CONTACT_FRONT) / v)
        p = 1.0 - math.exp(-rate * min(t, HOP_WINDOW))
        li = min(range(len(LANE_X)), key=lambda i: abs(LANE_X[i] - e['pos'][0]))
        sides = [j for j in (li - 1, li + 1) if 0 <= j < len(LANE_X)]
        if p < HOP_MIN or not sides:
            out.append(e)
            continue
        out.append(dict(e, w=1.0 - p))
        for j in sides:
            x = e['pos'][0] + LANE_X[j] - LANE_X[li]
            out.append(dict(e, pos=(x, e['pos'][1], e['pos'][2]), w=p / len(sides), ptr=('hop', e['ptr'], j)))
    return out


def with_meter(st, scale, ambient):
    """Stats for the simulation with the measured damage (see DamageMeter)."""
    return dict(st, dmg_scale=scale, ambient_dps=ambient)


def snap(x, lanes_only=False):
    return min(LANE_X if lanes_only else POSITIONS, key=lambda p: abs(p - x))


def weapon_rays(st, P):
    """[(angle_deg, damage_per_second)] for the current build."""
    S = st['S']
    per_shot = st['damage'] * st['shots']
    rays = [(0.0, per_shot * st['rate'])]
    pairs = int(S.get('sideCannonsPairAmount', 0))
    if pairs > 0:
        spread = max(P.get('minCannonSpread', -3), P['baseSideCannonSpread'] + S.get('sideCannonsSpread', 0))
        step = spread / (1.9 * pairs)
        for k in range(1, pairs + 1):
            for sgn in (-1, 1):
                rays.append((sgn * k * step, per_shot * st['rate'] * P['baseSideCannonMultiplier']))
    return rays


def simulate(enemies, hazards, st, P, hp_now, px0, pz, target_x, horizon=8.0, dt=0.05, v_default=6.0,
             move_speed=4.0, back=None, snaps=()):
    """Stand at target_x (moving there from px0); with back=(t, x) go to x at time t (a detour: step aside to take
    enemies with the body, then return to the shooting spot). Returns dict(loss, value, gold, kills, events, ...)."""
    scale, ambient = st.get('dmg_scale', 1.0), st.get('ambient_dps', 0.0)
    rays = [(math.tan(math.radians(a)), d * scale) for a, d in weapon_rays(st, P)]
    k_hit = 1 + int(st['S'].get('pierce', 0))
    bhalf = bullet_size(P, st) / 2
    armor = st['armor']
    exe = execute_share(st)
    es = [dict(e, hp=shot_hp(e, st, exe), x=e['pos'][0], z=e['pos'][2], alive=True,
               waste=shot_hp(e, st, exe) - e['hp'], floor=0.0,
               v=(v_default if e['vz'] is None and not e.get('boss') else
                  -e['vz'] if e['vz'] is not None and e['vz'] < -0.05 else 0.0))
          for e in enemies]
    loss = value = gold = heal = boss_dmg = 0.0
    kills, events, verdict = 0, [], {}
    hp, hp_max = hp_now, max(st.get('hp', hp_now), hp_now)
    hp_min = hp_min_near = hp_now
    regen = max(st.get('regen', 0.0), 0.0)
    heals = {}

    keys_taken = [0]

    def take(e, t_take):
        w = e.get('w', 1.0)
        if is_key(e) and w >= 0.5:
            keys_taken[0] += 1
        # heal when the gem / mark is picked up: at once when taken with the body, later after a shot kill
        h, dmax = heal_of(e, st, P)
        if h > 0:
            heals.setdefault(round(t_take, 2), []).append((h * w, dmax * w))
    blood = st['S'].get('bloodlustReloadSpeedMultiplier', 0) > 0

    def kill_bonus(e, t_kill, px_now):
        b = 0.0
        u = e.get('urgent')
        if u:                                   # priests buff/summon, ranged enemies shoot: earlier is better
            b += u[0] * max(0.0, 1.0 - t_kill / u[1])
        if blood and (e['x'] - px_now) ** 2 + (e['z'] - pz) ** 2 <= BLOOD_RANGE ** 2:
            b += BLOOD_KILL_VALUE               # a kill inside 3.2 starts a bloodlust stack
        return b
    px = px0
    t = 0.0
    snap_at = {}
    while t < horizon:
        for tm in snaps:                        # score so far at given moments (for two-step routes)
            if tm not in snap_at and t >= tm - 1e-9:
                snap_at[tm] = (loss, value, gold)
        # move toward the chosen spot (or back to the shooting spot after a detour)
        tx = target_x
        for bt, bx in (back if isinstance(back, list) else [back] if back else []):
            if t >= bt:
                tx = bx
        if abs(tx - px) > 1e-3 and t >= REACTION:      # you start moving after a reaction delay
            step = math.copysign(min(abs(tx - px), move_speed * dt), tx - px)
            px += step
        alive = [e for e in es if e['alive']]
        if not alive and not hazards:
            break
        # shooting: each ray hits the first k_hit enemies it crosses (by distance)
        for tg, dps in rays:
            hits = []
            for e in alive:
                dz = e['z'] - pz
                if dz <= 0.2:
                    continue
                if abs(e['x'] - (px + tg * dz)) <= bhalf + ENEMY_HALF * e.get('size', 1):
                    hits.append((dz, e))
            hits.sort(key=lambda h: h[0])
            for _, e in hits[:k_hit]:
                if not e.get('blocks'):
                    e['hp'] -= dps * dt
                    if e.get('dv'):                  # damage on the boss is worth something by itself
                        value += e['dv'] * dps * dt
                        boss_dmg += dps * dt
        if ambient > 0:                             # measured damage from sources outside the model
            for e in alive:
                if not e.get('boss') and 0.2 < e['z'] - pz <= DamageMeter.REACH:
                    e['hp'] -= ambient * dt
        # deaths, troll blasts, contacts, movement
        for e in alive:
            if e['hp'] <= e['floor'] and e['alive']:          # dead, or executed (Lead Nail)
                e['alive'] = False
                w = e.get('w', 1.0)                  # < 1: one of the places a lane-hopping imp may be
                kills += w
                value += w * (e.get('value', 1.0) + kill_bonus(e, t, px))
                if e.get('item'):                    # the priest's gem stays on the floor until you take it
                    events.append(('gem', e.get('value', 1.0), e['name']))
                take(e, t + max(0.0, (e['z'] - pz) / max(e['v'], 1.0)))
                gold += w * e.get('money', 0.0)
                verdict[e['ptr']] = ('kill', 0, t)
                if e.get('troll'):
                    n = 0
                    for o in es:
                        if o['alive'] and (o['x'] - e['x']) ** 2 + (o['z'] - e['z']) ** 2 <= TROLL_RADIUS ** 2:
                            o['alive'] = False
                            wo = o.get('w', 1.0)
                            kills += wo
                            n += 1
                            value += wo * o.get('value', 1.0)
                            if o.get('item'):
                                events.append(('gem', o.get('value', 1.0), o['name']))
                            take(o, t + max(0.0, (o['z'] - pz) / max(o['v'], 1.0)))
                            gold += wo * o.get('money', 0.0)
                            verdict[o['ptr']] = ('blast', 0, t)
                    if n:
                        events.append(('blast', n, t))
                continue
            e['z'] -= e['v'] * dt
            # enemies whose touch costs half your HP or more get a safety margin (you are not pixel-perfect)
            big = e['hp'] - e['waste'] - armor >= 0.5 * hp_now
            front = CONTACT_FRONT + (DANGER_FRONT if big else 0.0)
            side = PLAYER_HALF + ENEMY_HALF * e.get('size', 1) + (DANGER_SIDE if big else 0.0)
            if e['z'] <= pz + front and e['z'] > pz - 0.6 and abs(e['x'] - px) <= side:
                w = e.get('w', 1.0)
                cost = w * max(0.0, e['hp'] - e['waste'] - armor)     # its real HP left (expected, for hoppers)
                loss += cost
                hp -= cost
                take(e, t)
                e['alive'] = False
                value += w * (e.get('value', 1.0) + kill_bonus(e, t, px))
                gold += w * e.get('money', 0.0)
                verdict[e['ptr']] = ('body', cost, t)
                if e.get('item'):
                    events.append(('gem', e.get('value', 1.0), e['name']))
                events.append(('body', cost, e['name']))
            elif e['z'] < pz - 0.6:
                e['alive'] = False                     # walked past
        # hazards: fire on the floor, telegraphed strikes
        for hz in hazards:
            if hz['x0'] <= px <= hz['x1'] and hz['z0'] <= pz <= hz['z1']:
                if hz['kind'] == 'zone' and hz.get('start', 0) <= t <= hz.get('end', 1e9):
                    loss += hz['dps'] * dt
                    hp -= hz['dps'] * dt
                    if not events or events[-1][0] != 'fire':
                        events.append(('fire', hz['dps'], t, hz.get('label')))
                elif hz['kind'] == 'strike' and abs(t - hz['at']) < dt / 2 + 1e-6:
                    loss += hz['damage']
                    hp -= hz['damage']
                    events.append(('strike', hz['damage'], t))
        hp_min = min(hp_min, hp)
        if t <= LETHAL_WINDOW:
            hp_min_near = hp_min
        for tk in [k for k in heals if k <= t + 1e-6]:
            for h, dmax in heals.pop(tk):
                hp_max += dmax
                got = max(0.0, min(h, hp_max - hp))
                hp += got
                heal += got
                events.append(('heal', got, t))
        hp = min(hp_max, hp + regen * dt)
        t += dt
    for lst in heals.values():                 # pickups after the horizon still count (capped by max HP)
        for h, dmax in lst:
            got = max(0.0, min(h, hp_max + dmax - hp))
            hp += got
            heal += got
    return dict(loss=loss, value=value, gold=gold, kills=kills, events=events, verdict=verdict, x=target_x,
                back=back, heal=heal, net=max(0.0, loss - heal), hp_min=hp_min, hp_min_near=hp_min_near,
                keys=keys_taken[0], snaps=snap_at, boss_dmg=boss_dmg)


simulate_py = simulate          # reference version (pure Python), kept for checks


def simulate_np(enemies, hazards, st, P, hp_now, px0, pz, target_x, horizon=8.0, dt=0.05, v_default=6.0,
                move_speed=4.0, back=None, snaps=()):
    """Same model as simulate_py with the per-enemy work in numpy arrays (5-10x faster with hundreds of enemies).
    One deliberate difference: an enemy blown up by a troll this step no longer moves on and touches you."""
    import numpy as np
    n = len(enemies)
    if n == 0:
        return simulate_py(enemies, hazards, st, P, hp_now, px0, pz, target_x, horizon, dt, v_default,
                           move_speed, back)
    scale, ambient = st.get('dmg_scale', 1.0), st.get('ambient_dps', 0.0)
    rays = [(math.tan(math.radians(a)), d * scale) for a, d in weapon_rays(st, P)]
    k_hit = 1 + int(st['S'].get('pierce', 0))
    bhalf = bullet_size(P, st) / 2
    armor = st['armor']
    X = np.array([e['pos'][0] for e in enemies], dtype=float)
    Z = np.array([e['pos'][2] for e in enemies], dtype=float)
    exe = execute_share(st)
    HP = np.array([shot_hp(e, st, exe) for e in enemies], dtype=float)
    WASTE = HP - np.array([e['hp'] for e in enemies], dtype=float)
    FLOOR = np.zeros(n)
    V = np.array([v_default if e['vz'] is None and not e.get('boss') else
                  -e['vz'] if e['vz'] is not None and e['vz'] < -0.05 else 0.0 for e in enemies], dtype=float)
    SIZE = np.array([e.get('size', 1) for e in enemies], dtype=float)
    BLOCKS = np.array([bool(e.get('blocks')) for e in enemies])
    DV = np.array([float(e.get('dv', 0.0)) for e in enemies])
    DV_ANY = bool(DV.any())
    boss_dmg = 0.0
    BOSS = np.array([bool(e.get('boss')) for e in enemies])
    ALIVE = np.ones(n, dtype=bool)
    HW = bhalf + ENEMY_HALF * SIZE
    SIDE = PLAYER_HALF + ENEMY_HALF * SIZE
    VAL = [e.get('value', 1.0) for e in enemies]
    WT = [e.get('w', 1.0) for e in enemies]           # < 1: one of the places a lane-hopping imp may be
    loss = value = gold = heal = 0.0
    kills, events, verdict = 0, [], {}
    hp, hp_max = hp_now, max(st.get('hp', hp_now), hp_now)
    hp_min = hp_min_near = hp_now
    regen = max(st.get('regen', 0.0), 0.0)
    heals = {}
    keys_taken = 0
    blood = st['S'].get('bloodlustReloadSpeedMultiplier', 0) > 0
    backs = back if isinstance(back, list) else [back] if back else []

    def take(e, t_take):
        nonlocal keys_taken
        w = e.get('w', 1.0)
        if is_key(e) and w >= 0.5:
            keys_taken += 1
        h, dmax = heal_of(e, st, P)
        if h > 0:
            heals.setdefault(round(t_take, 2), []).append((h * w, dmax * w))

    def kill_bonus(i, t_kill, px_now):
        b = 0.0
        u = enemies[i].get('urgent')
        if u:
            b += u[0] * max(0.0, 1.0 - t_kill / u[1])
        if blood and (X[i] - px_now) ** 2 + (Z[i] - pz) ** 2 <= BLOOD_RANGE ** 2:
            b += BLOOD_KILL_VALUE
        return b

    def eta(i, t):
        return t + max(0.0, (Z[i] - pz) / max(V[i], 1.0))
    px = px0
    t = 0.0
    snap_at = {}
    while t < horizon:
        for tm in snaps:
            if tm not in snap_at and t >= tm - 1e-9:
                snap_at[tm] = (float(loss), float(value), float(gold))
        tx = target_x
        for bt, bx in backs:
            if t >= bt:
                tx = bx
        if abs(tx - px) > 1e-3 and t >= REACTION:
            px += math.copysign(min(abs(tx - px), move_speed * dt), tx - px)
        ai = np.flatnonzero(ALIVE)
        if ai.size == 0 and not hazards:
            break
        if ai.size:
            # shooting: each ray hits the first k_hit enemies it crosses (by distance, ties in list order)
            dz = Z[ai] - pz
            xa = X[ai]
            hwa = HW[ai]
            front_ok = dz > 0.2
            for tg, dps in rays:
                m = front_ok & (np.abs(xa - (px + tg * dz)) <= hwa)
                c = ai[m]
                if c.size > k_hit:
                    c = c[np.argsort(dz[m], kind='stable')[:k_hit]]
                if c.size:
                    c = c[~BLOCKS[c]]
                    HP[c] -= dps * dt
                    if DV_ANY:
                        dvs = float(DV[c].sum())
                        if dvs:
                            value += dvs * dps * dt
                            boss_dmg += float(np.count_nonzero(DV[c])) * dps * dt
            if ambient > 0:
                amb = ai[front_ok & (dz <= DamageMeter.REACH) & ~BOSS[ai]]
                HP[amb] -= ambient * dt
            # deaths and troll blasts
            for i in ai[HP[ai] <= FLOOR[ai]].tolist():
                if not ALIVE[i]:
                    continue                                   # already blown up this step
                e = enemies[i]
                ALIVE[i] = False
                kills += WT[i]
                value += WT[i] * (VAL[i] + kill_bonus(i, t, px))
                if e.get('item'):
                    events.append(('gem', VAL[i], e['name']))
                take(e, eta(i, t))
                gold += WT[i] * e.get('money', 0.0)
                verdict[e['ptr']] = ('kill', 0, t)
                if e.get('troll'):
                    near = np.flatnonzero(ALIVE & ((X - X[i]) ** 2 + (Z - Z[i]) ** 2 <= TROLL_RADIUS ** 2)).tolist()
                    for j in near:
                        o = enemies[j]
                        ALIVE[j] = False
                        kills += WT[j]
                        value += WT[j] * VAL[j]
                        if o.get('item'):
                            events.append(('gem', VAL[j], o['name']))
                        take(o, eta(j, t))
                        gold += WT[j] * o.get('money', 0.0)
                        verdict[o['ptr']] = ('blast', 0, t)
                    if near:
                        events.append(('blast', len(near), t))
            # movement and contacts
            mv = ai[ALIVE[ai]]
            if mv.size:
                Z[mv] -= V[mv] * dt
                zc = Z[mv]
                big = (HP[mv] - WASTE[mv] - armor) >= 0.5 * hp_now
                front = CONTACT_FRONT + np.where(big, DANGER_FRONT, 0.0)
                side = SIDE[mv] + np.where(big, DANGER_SIDE, 0.0)
                contact = (zc <= pz + front) & (zc > pz - 0.6) & (np.abs(X[mv] - px) <= side)
                for i in mv[contact].tolist():
                    e = enemies[i]
                    cost = WT[i] * max(0.0, HP[i] - WASTE[i] - armor)
                    loss += cost
                    hp -= cost
                    take(e, t)
                    ALIVE[i] = False
                    value += WT[i] * (VAL[i] + kill_bonus(i, t, px))
                    gold += WT[i] * e.get('money', 0.0)
                    verdict[e['ptr']] = ('body', cost, t)
                    if e.get('item'):
                        events.append(('gem', VAL[i], e['name']))
                    events.append(('body', cost, e['name']))
                ALIVE[mv[~contact & (zc < pz - 0.6)]] = False        # walked past
        for hz in hazards:
            if hz['x0'] <= px <= hz['x1'] and hz['z0'] <= pz <= hz['z1']:
                if hz['kind'] == 'zone' and hz.get('start', 0) <= t <= hz.get('end', 1e9):
                    loss += hz['dps'] * dt
                    hp -= hz['dps'] * dt
                    if not events or events[-1][0] != 'fire':
                        events.append(('fire', hz['dps'], t, hz.get('label')))
                elif hz['kind'] == 'strike' and abs(t - hz['at']) < dt / 2 + 1e-6:
                    loss += hz['damage']
                    hp -= hz['damage']
                    events.append(('strike', hz['damage'], t))
        hp_min = min(hp_min, hp)
        if t <= LETHAL_WINDOW:
            hp_min_near = hp_min
        for tk in [k for k in heals if k <= t + 1e-6]:
            for h, dmax in heals.pop(tk):
                hp_max += dmax
                got = max(0.0, min(h, hp_max - hp))
                hp += got
                heal += got
                events.append(('heal', got, t))
        hp = min(hp_max, hp + regen * dt)
        t += dt
    for lst in heals.values():
        for h, dmax in lst:
            got = max(0.0, min(h, hp_max + dmax - hp))
            hp += got
            heal += got
    return dict(loss=float(loss), value=float(value), gold=float(gold), kills=kills, events=events, verdict=verdict,
                x=target_x, back=back, heal=float(heal), net=float(max(0.0, loss - heal)), hp_min=float(hp_min),
                hp_min_near=float(hp_min_near), keys=keys_taken, snaps=snap_at, boss_dmg=boss_dmg)


NP_FROM = 80                    # numpy pays off from ~80 enemies (fixed per-step cost below that)


def simulate_auto(enemies, *a, **kw):
    if len(enemies) >= NP_FROM and _HAVE_NP:
        return simulate_np(enemies, *a, **kw)
    return simulate_py(enemies, *a, **kw)


try:
    import numpy  # noqa: F401
    _HAVE_NP = True
except Exception:  # pragma: no cover
    _HAVE_NP = False
simulate = simulate_auto


# advisor modes (the Settings tab): how much HP spent costs (hp), gold counts (gold), and value multipliers per kind
# of target (golden imps, mark imps, priests, everything else)
LANE_MODES = {
    'balanced': dict(hp=1.0, gold=0.02, golden=1.0, mark=1.0, priest=1.0, other=1.0),
    'safe':     dict(hp=3.0, gold=0.01, golden=0.5, mark=0.5, priest=0.5, other=0.5),
    'gold':     dict(hp=1.0, gold=0.06, golden=2.5, mark=1.0, priest=1.0, other=1.0),
    'heal':     dict(hp=1.5, gold=0.02, golden=1.0, mark=2.5, priest=1.0, other=1.0),
    'priests':  dict(hp=1.0, gold=0.02, golden=1.0, mark=1.0, priest=2.5, other=1.0),
    'kills':    dict(hp=1.0, gold=0.02, golden=1.0, mark=1.0, priest=1.0, other=4.0),
}


def kind_of(name):
    """Target kind for LANE_MODES: golden / mark / priest / other."""
    if name == 'GoldenImp':
        return 'golden'
    if name == 'MarkImp':
        return 'mark'
    return 'priest' if name.startswith('Priest') else 'other'


def hp_cost(r, st, hp_now):
    """Score penalty for the HP a plan spends. HP comes back with regen, so spending it is cheap while you stay
    healthy and gets steep as the lowest point of the plan nears death:
    weight 4 per (net loss / current HP) when you never drop below 60% of max HP, up to 14 near zero."""
    hp_max = max(st.get('hp', hp_now), hp_now, 1)
    low = max(0.0, r['hp_min']) / hp_max
    w = HP_W_SAFE + (HP_W_DANGER - HP_W_SAFE) * max(0.0, 0.6 - low) / 0.6
    cost = st.get('hp_scale', 1.0) * w * r['net'] / max(min(hp_now, HP_CAP), 1)   # hp_scale: the advisor mode
    if st.get('reserve'):
        # experimental advisor: keep a reserve of HP. A plan that takes you below RESERVE of max HP pays a price
        # bigger than any priest is worth (an autopilot run went from 2750 to 429 HP for a priest and five fleas);
        # it is chosen only when every other plan is worse.
        R = st['reserve']
        eaten = max(0.0, R - low) - max(0.0, R - hp_now / hp_max)      # reserve this plan uses up (not what is
        cost += RESERVE_W * max(0.0, eaten) / R                         # already gone before it)
    return cost


def ahead_of_time(enemies, hazards, lag):
    """The plan is made from a frame that is `lag` seconds old by the time it is shown (it runs in another
    process): move enemies on by their speed and bring hazard timers forward, so the advice fits the moment
    it is on screen."""
    if lag <= 0:
        return enemies, hazards
    en = [dict(e, pos=(e['pos'][0], e['pos'][1], e['pos'][2] + e['vz'] * lag)) if e.get('vz') and e['vz'] < -0.2
          and not e.get('boss') else e for e in enemies]
    hz = []
    for h in hazards:
        h = dict(h)
        for k in ('start', 'end', 'at'):
            if k in h:
                h[k] = h[k] - lag
        if h.get('end', 1.0) > 0 and h.get('at', 1.0) > -0.1:
            hz.append(h)
    return en, hz


ROUTE_T = (1.0, 2.0)    # moments to switch spots in a two-step route
ROUTE_TOP = 4           # routes simulated exactly (the best by the estimate below)


def two_step_routes(res, enemies, hazards, st, P, hp_now, px, pz, gold_weight):
    """'Stand at A, after T seconds go to B'. Standing on one spot for the whole 8 s blames A for threats that come
    late (you will have moved by then) and misses spots that are good now but not later. Each pair (A, T, B) is
    first estimated from the one-spot runs (A's score until T + B's score after T), then the best few are
    simulated exactly. Returns the simulated routes (scored like choose_spot's spots)."""
    def part(r, tm):
        return r.get('snaps', {}).get(tm, (r['loss'], r['value'], r['gold']))

    def lin(loss, value, gold):
        return value + gold_weight * gold - st.get('hp_scale', 1.0) * HP_W_SAFE * loss / max(min(hp_now, HP_CAP), 1)
    ok = [r for r in res if not r['lethal']]
    floor = max((lin(r['loss'], r['value'], r['gold']) - MOVE_COST * abs(r['x'] - px) for r in ok), default=-1e9)
    est = []
    for a in res:
        for tm in ROUTE_T:
            la, va, ga = part(a, tm)
            for b in res:
                if abs(b['x'] - a['x']) < 0.5:
                    continue
                lb, vb, gb = part(b, tm)
                e = (lin(la, va, ga) + lin(b['loss'] - lb, b['value'] - vb, b['gold'] - gb)
                     - MOVE_COST * (abs(a['x'] - px) + abs(b['x'] - a['x'])))
                if e > floor + 0.1:
                    est.append((e, a['x'], tm, b['x']))
    est.sort(reverse=True)
    out = []
    for _, xa, tm, xb in est[:ROUTE_TOP]:
        r = simulate(enemies, hazards, st, P, hp_now, px, pz, xa, move_speed=max(st['speed'], 1.0), back=(tm, xb))
        r['lethal'] = r['hp_min_near'] <= hp_now * 0.1
        r['score'] = (r['value'] + gold_weight * r['gold'] - hp_cost(r, st, hp_now)
                      - MOVE_COST * (abs(xa - px) + abs(xb - xa)) - 0.05 - (1e6 if r['lethal'] else 0))
        r['route2'] = True
        r['bodies'] = sum(1 for ev in r['events'] if ev[0] == 'body')
        out.append(r)
    return out


def choose_spot(enemies, hazards, st, P, hp_now, px, pz, gold_weight=0.02, lanes_only=False):
    """Evaluate the 11 standing spots (6 lane centres with lanes_only: the 'stand between lanes' setting is off);
    returns (best, all results). Lethal spots are excluded."""
    enemies = expand_hoppers(enemies, pz)
    spots = LANE_X if lanes_only else POSITIONS

    def fit(x):                               # a run-under-the-target spot: its lane when between lanes is off
        return min(LANE_X, key=lambda l: abs(l - x)) if lanes_only else x
    res = []
    for x in spots:
        r = simulate(enemies, hazards, st, P, hp_now, px, pz, x, move_speed=max(st['speed'], 1.0), snaps=ROUTE_T)
        r['lethal'] = r['hp_min_near'] <= hp_now * 0.1
        r['score'] = (r['value'] + gold_weight * r['gold'] - hp_cost(r, st, hp_now)
                      - MOVE_COST * abs(x - px) - (1e6 if r['lethal'] else 0))
        res.append(r)
    res += two_step_routes(res, enemies, hazards, st, P, hp_now, px, pz, gold_weight)
    best = max(res, key=lambda r: r['score'])
    if best['lethal']:
        # nowhere is safe: take the spot where the deadly contact comes LATEST (escape first, loot never)
        big = [e for e in enemies if not e.get('boss') and e['hp'] - st['armor'] >= 0.5 * hp_now
               and e['pos'][2] > pz - 0.6]

        def clearance(x):
            # distance outside the reach of the nearest deadly enemy (negative = inside its path)
            if not big:
                return 9.0
            return min(abs(x - e['pos'][0]) - (PLAYER_HALF + ENEMY_HALF * e.get('size', 1)) for e in big)
        best = max(res, key=lambda r: (round(clearance(r['x']), 2), -r['loss']))
        return best, res
    ms = max(st['speed'], 1.0)
    base = best

    def score_of(r, x):
        r['lethal'] = r['hp_min_near'] <= hp_now * 0.1
        r['score'] = (r['value'] + gold_weight * r['gold'] - hp_cost(r, st, hp_now)
                      - MOVE_COST * abs(x - px) - 0.05 - (1e6 if r['lethal'] else 0))
        r['bodies'] = sum(1 for ev in r['events'] if ev[0] == 'body')
        return r

    # chains of KEY targets (priests, golden / mark imps): stand under the first one until it reaches you
    # (shot or taken with the body), then run under the next one - e.g. two priests on lanes 2 and 4
    keys = []
    for e in enemies:
        if e.get('boss') or not is_key(e):
            continue
        v = -e['vz'] if e['vz'] is not None and e['vz'] < -0.2 else 6.0
        th = (e['pos'][2] - pz - CONTACT_FRONT) / v
        if 0 < th <= 6.0:
            keys.append((th, e))
    keys.sort(key=lambda k: k[0])
    reach = PLAYER_HALF + ENEMY_HALF - 0.05
    # grab and return: run under ONE key target (edge of its contact zone nearest to the shooting spot),
    # take it, then go straight back to shooting - the usual "dash for the priest / imp" move
    for ta, a in keys[:5]:
        if abs(a['pos'][0] - base['x']) < 0.5:
            continue                          # the shooting spot already takes it
        sgn = 1.0 if base['x'] > a['pos'][0] else -1.0
        xa = fit(a['pos'][0] + sgn * reach * a.get('size', 1))
        r = score_of(simulate(enemies, hazards, st, P, hp_now, px, pz, xa, move_speed=ms,
                              back=(ta + 0.1, base['x'])), xa)
        r['chain'] = [a['name']]
        res.append(r)
        if r['score'] > best['score']:
            best = r
    for i, (ta, a) in enumerate(keys[:4]):
        for tb, b in keys[i + 1:5]:
            # stand at the edge of A's contact zone nearest to B, then run to the near edge of B's zone
            reach = PLAYER_HALF + ENEMY_HALF - 0.05
            sgn = 1.0 if b['pos'][0] > a['pos'][0] else -1.0
            xa = fit(a['pos'][0] + sgn * reach * a.get('size', 1))
            xb = fit(b['pos'][0] - sgn * reach * b.get('size', 1))
            if abs(a['pos'][0] - b['pos'][0]) < 0.3:
                continue
            r = score_of(simulate(enemies, hazards, st, P, hp_now, px, pz, xa, move_speed=ms,
                                  back=(ta + 0.05, xb)), xa)
            r['chain'] = [a['name'], b['name']]
            res.append(r)
            if r['score'] > best['score']:
                best = r
            if abs(b['pos'][0] - base['x']) >= 0.5:      # ... and back to shooting after the second one
                r = score_of(simulate(enemies, hazards, st, P, hp_now, px, pz, xa, move_speed=ms,
                                      back=[(ta + 0.05, xb), (tb + 0.1, base['x'])]), xa)
                r['route'], r['back'] = r['back'], r['back'][0]
                r['chain'] = [a['name'], b['name']]
                res.append(r)
                if r['score'] > best['score']:
                    best = r
            # and on to a third one (A -> B -> C)
            jb = next(j for j, k in enumerate(keys) if k[1] is b)
            for tc, c in (keys[jb + 1:5] if CHAIN3 else []):
                if abs(c['pos'][0] - b['pos'][0]) < 0.3:
                    continue
                sg2 = 1.0 if c['pos'][0] > b['pos'][0] else -1.0
                xb2 = fit(b['pos'][0] + sg2 * reach * b.get('size', 1))
                xc = fit(c['pos'][0] - sg2 * reach * c.get('size', 1))
                r = score_of(simulate(enemies, hazards, st, P, hp_now, px, pz, xa, move_speed=ms,
                                      back=[(ta + 0.05, xb2), (tb + 0.05, xc)]), xa)
                r['route'], r['back'] = r['back'], r['back'][0]      # first step drives the UI / hysteresis
                r['chain'] = [a['name'], b['name'], c['name']]
                res.append(r)
                if r['score'] > best['score']:
                    best = r
    # detours: step to a side spot while enemies there arrive (take them with the body), then come back
    for x in spots:
        if not 0.3 < abs(x - base['x']) <= DETOUR_MAX:
            continue
        arr = []
        for e in enemies:
            if e.get('boss') or abs(e['pos'][0] - x) > 0.75:
                continue
            v = -e['vz'] if e['vz'] is not None and e['vz'] < -0.2 else 6.0
            th = (e['pos'][2] - pz - CONTACT_FRONT) / v
            if 0 < th <= 3.5:
                arr.append(th)
        if not arr:
            continue
        t_back = max(arr) + 0.15
        r = score_of(simulate(enemies, hazards, st, P, hp_now, px, pz, x, move_speed=ms, back=(t_back, base['x'])), x)
        if r['bodies'] == 0:
            continue                          # a detour only makes sense if it takes something with the body
        res.append(r)
        if r['score'] > best['score']:
            best = r
    return best, res


def explain(best, here):
    """Short reason why `best` beats the current spot `here`."""
    why = []
    if here['lethal'] and not best['lethal']:
        why.append(_T('здесь смерть'))
    dl = here.get('net', here['loss']) - best.get('net', best['loss'])
    if dl > 20:
        why.append(_T('на %d ОЗ меньше урона') % dl)
    dv = best['value'] - here['value']
    if dv > 0.9:
        why.append(_T('+%.0f к добыче') % dv)
    dg = best['gold'] - here['gold']
    if dg >= 3:
        why.append(_T('+%d золота') % dg)
    if any(e[0] == 'blast' for e in best['events']) and not any(e[0] == 'blast' for e in here['events']):
        why.append(_T('взрыв тролля заденет врагов'))
    gb = sum(1 for e in best['events'] if e[0] == 'gem')
    gh = sum(1 for e in here['events'] if e[0] == 'gem')
    if gb > gh:
        why.append(_T('убить жреца (камень)'))
    if best.get('urgent_kills', 0) > here.get('urgent_kills', 0):
        why.append(_T('быстрее убить опасного'))
    if best.get('boss_dmg', 0) - here.get('boss_dmg', 0) >= 0.15 * max(best.get('boss_dmg', 0), 1) \
            and best.get('boss_dmg', 0) > 50:
        why.append(_T('бьёшь босса'))
    if best.get('heal', 0) - here.get('heal', 0) >= 30:
        why.append(_T('лечит +%d ОЗ') % (best['heal'] - here.get('heal', 0)))
    if any(e[0] == 'fire' for e in here['events']) and not any(e[0] == 'fire' for e in best['events']):
        lab = next(e[3] for e in here['events'] if e[0] == 'fire') if all(
            len(e) > 3 for e in here['events'] if e[0] == 'fire') else None
        why.append(_T('уйти из чумы') if lab == _T('чума') else
                   _T('уйти от чёрной дыры') if lab == _T('чёрная дыра') else _T('уйти из огня'))
    if best.get('chain'):
        names = {'GoldenImp': _T('золотой имп'), 'MarkImp': _T('имп метки')}
        ch = [names.get(n, _T('жрец') if n.startswith('Priest') else n) for n in best['chain']]
        why.insert(0, (_T('забрать подряд: %s') % ' → '.join(ch)) if len(ch) > 1 else _T('забрать %s и назад') % ch[0])
    elif best.get('route2'):
        why.insert(0, _T('встань тут, через %.0f с перейди на тонкую рамку') % best['back'][0])
    elif best.get('back'):
        why.insert(0, _T('сбоку телом %d и назад стрелять') % best.get('bodies', 0))
    return ', '.join(why) or _T('чуть выгоднее')


def tank_budget(hp_now, st, plan, hazards, horizon=8.0):
    """HP you can afford to spend on body kills, as a function of WHEN the contact happens.

    budget(t) = min(max HP, current HP + regen * t) - losses predicted for the chosen spot - reserve,
    reserve = 30% of max HP + the biggest single hit coming soon (boss / telegraphed strike / worst contact).
    Returns (budget_fn, budget_now, explanation).
    """
    max_hp = max(st['hp'], hp_now, 1.0)           # the game's own HP wins if my formula is lower
    regen = max(st['regen'], 0.0)
    spikes = [h['damage'] for h in hazards if h['kind'] == 'strike' and h.get('at', 99) < 4.0]
    contacts = [ev[1] for ev in plan['events'] if ev[0] == 'body']
    spike = max(spikes + [max(contacts) if contacts else 0.0])
    reserve = 0.30 * max_hp + spike

    def budget(t):
        return min(max_hp, hp_now + regen * max(t, 0.0)) - plan.get('net', plan['loss']) - reserve

    why = _T('ОЗ %d/%d, реген %d/с, ждёт урона %d, запас %d') % (hp_now, max_hp, regen, plan.get('net', plan['loss']), reserve)
    return budget, budget(0.0), why


def tank_options(enemies, st, P, plan, budget, px, pz, lanes_away=1, v_default=6.0):
    """Enemies that will walk past within one lane: cost of stepping in to take them with the body
    (HP left - armor) and whether the budget at their arrival time allows it."""
    out = []
    armor = st['armor']
    used = 0.0
    seen = set(plan['verdict'])
    cands = []
    for e in enemies:
        if e.get('boss') or e['ptr'] in seen or e['pos'][2] <= pz:
            continue
        if abs(e['pos'][0] - px) > 1.25 * lanes_away + 0.3:
            continue
        v = -e['vz'] if e['vz'] is not None and e['vz'] < -0.2 else v_default
        t_hit = (e['pos'][2] - pz) / v
        cands.append((e, max(0.0, e['hp'] - armor), t_hit))
    cands.sort(key=lambda c: c[2])                       # in the order they arrive
    for e, cost, t_hit in cands:
        ok = used + cost <= budget(t_hit)
        if ok:
            used += cost
        out.append(dict(ptr=e['ptr'], cost=cost, ok=ok, t=t_hit))
    return out


def body_group(best, res, budget_fn, hp_now, px, window=3.0, gold_weight=0.02, enemies_by_ptr=None):
    """Compare taking enemies with the body on each side (simulated spots next to the advised one).

    For every candidate spot: the enemies it takes with the body within `window` seconds, their total value
    (kills, gold, marks, gems) and total HP cost. A side is allowed only if its cost fits the budget at the time
    of the last contact. Returns the best group (or None):
    dict(x, ptrs, n, cost, value, t_last)
    """
    groups = []
    for r in res:
        if r['lethal'] or abs(r['x'] - best['x']) < 0.3 or abs(r['x'] - px) > 1.9:
            continue
        bodies = [(p, v[1], v[2]) for p, v in r['verdict'].items()
                  if v[0] == 'body' and len(v) > 2 and v[2] <= window]
        if not bodies:
            continue
        cost = sum(b[1] for b in bodies)
        t_last = max(b[2] for b in bodies)
        if cost > budget_fn(t_last):
            continue
        value = 0.0
        for p, c, tt in bodies:
            e = (enemies_by_ptr or {}).get(p, {})
            value += e.get('value', 0.5) + gold_weight * e.get('money', 0.0)
        net = value - 12.0 * cost / max(hp_now, 1)
        if net <= 0:
            continue
        groups.append(dict(x=r['x'], ptrs=[b[0] for b in bodies], n=len(bodies), cost=cost, value=value,
                           t_last=t_last, net=net))
    return max(groups, key=lambda g: g['net']) if groups else None


HOLD_MIN = 2.0          # seconds an advised spot is kept at least
SWITCH_GAIN = 0.35      # a new spot must be this much better (relative) ...
SWITCH_MIN = 2.5        # ... and at least this much (absolute score)


def stabilize(hold, best, res, now):
    """Hysteresis: keep the advised spot unless it became lethal or a clearly better one has existed for a while.
    `hold` is a dict kept between calls: x, back, since."""
    def same(r):
        if hold.get('back'):            # the same two-step plan (its timing shifts a little every update)
            return bool(r.get('back')) and abs(r['x'] - hold['x']) < 0.3 and abs(r['back'][1] - hold['back'][1]) < 0.3
        return not r.get('back') and abs(r['x'] - hold['x']) < 0.2
    if not hold:
        hold.update(x=best['x'], back=best.get('back'), since=now, t_back=now + best['back'][0] if best.get('back') else None)
        return best
    if hold.get('t_back') and now >= hold['t_back']:          # detour finished: hold the return spot
        hold.update(x=snap(hold['back'][1]), back=None, since=now, t_back=None)
    cur = max((r for r in res if same(r)), key=lambda r: r['score'], default=None)
    if cur is None:                      # the held plan does not exist any more: take the new best
        hold.update(x=best['x'], back=best.get('back'), since=now,
                    t_back=now + best['back'][0] if best.get('back') else None)
        return best
    better = best['score'] - cur['score'] > max(SWITCH_MIN, SWITCH_GAIN * abs(cur['score']))
    # a plan that takes MORE key targets (priest / imp just appeared or became reachable) is adopted at once:
    # that is a real change, not flicker
    more_keys = best.get('keys', 0) > cur.get('keys', 0) and best['score'] - cur['score'] > 1.0
    if cur['lethal'] or more_keys or (better and now - hold['since'] >= HOLD_MIN):
        hold.update(x=best['x'], back=best.get('back'), since=now,
                    t_back=now + best['back'][0] if best.get('back') else None)
        return best
    return cur


# ---------------------------------------------------------------- experimental advisor (test builds)
def apply_pending(enemies):
    """Damage already dealt but not applied yet (from the game code): a bullet that hits is queued on the enemy
    (OpponentBehavior.bulletDamageQueue, BulletDamageData.damage) and lands only after the enemy walks on by its
    'distance' - up to ~10 m. When the enemy touches the hero, OpponentBehavior.HandlePlayerCollision first applies
    the whole queue and the hero takes only what is left. So the HP that matters is hp - pending.
    Enemies without e['pend'] are left as they are."""
    out = []
    for e in enemies:
        p = e.get('pend') or 0.0
        out.append(dict(e, hp=max(0.5, e['hp'] - p)) if p > 0 else e)
    return out


TELEPORT_MIN_Z = 8.0     # Priest_Teleport jumps only while farther than this (world z; 48 jumps in recordings: >= 8.0)
TELEPORT_P = 0.8         # chance it jumps away before that when it stands in front of your guns
WALL_X = 3.2             # side walls of the corridor (outermost enemies seen at +-3.21)


def expand_teleport(enemies, pz):
    """Priest_Teleport (OpponentHealth_Priest_Teleport.ExtraDamageEffect / Teleport, from the game code): every
    time the damage it took reaches threshold x max HP while it is still far (z > minDistance), it jumps to a random
    lane that is neither its own nor next to it, and leaves imps behind. So a far teleport priest in your lane will
    most likely not reach you there: weighted copies in the lanes it can jump to (like expand_hoppers)."""
    out = []
    for e in enemies:
        if e['name'] != 'Priest_Teleport' or e.get('boss') or 'w' in e or e['pos'][2] <= TELEPORT_MIN_Z:
            out.append(e)
            continue
        li = min(range(len(LANE_X)), key=lambda i: abs(LANE_X[i] - e['pos'][0]))
        far = [j for j in range(len(LANE_X)) if abs(j - li) >= 2]
        p = TELEPORT_P * min(1.0, (e['pos'][2] - TELEPORT_MIN_Z) / 3.0)
        if not far or p < HOP_MIN:
            out.append(e)
            continue
        out.append(dict(e, w=1.0 - p))
        for j in far:
            out.append(dict(e, pos=(LANE_X[j], e['pos'][1], e['pos'][2]), w=p / len(far), ptr=('tp', e['ptr'], j)))
    return out


def predict_lateral(enemies, pz, v_default=6.0):
    """Enemies that walk sideways (Troll_Sidewalk crosses the corridor at ~1 m/s, bouncing off the walls): place
    them where they will be when they reach you, from the sideways speed the overlay measured (e['vx'])."""
    out = []
    for e in enemies:
        vx = e.get('vx') or 0.0
        if abs(vx) < 0.3 or e.get('boss'):
            out.append(e)
            continue
        v = -e['vz'] if e['vz'] is not None and e['vz'] < -0.2 else v_default
        t = max(0.0, (e['pos'][2] - pz - CONTACT_FRONT) / v)
        x = e['pos'][0] + vx * t
        span = 2 * WALL_X
        k = (x + WALL_X) % (2 * span)                 # bounce off the walls
        x = (k if k <= span else 2 * span - k) - WALL_X
        out.append(dict(e, pos=(x, e['pos'][1], e['pos'][2])))
    return out


def choose_dual(enemies, hazards, st, P, hp_now, px, pz, gold_weight=0.02, lanes_only=False, advisor='stable',
                both=False):
    """The plan of the chosen advisor, and the other one's when both are wanted (shown grey, recorded).
    'test' = the experimental advisor; 'stable' = the released one. Returns (main, other or None)."""
    def run(kind):
        if kind == 'test':
            en = expand_teleport(predict_lateral(apply_pending(enemies), pz), pz)
            return choose_spot(en, hazards, dict(st, reserve=RESERVE), P, hp_now, px, pz, gold_weight, lanes_only)
        return choose_spot(enemies, hazards, st, P, hp_now, px, pz, gold_weight, lanes_only)
    main = run(advisor)
    other = run('stable' if advisor == 'test' else 'test') if both else None
    return main, other
