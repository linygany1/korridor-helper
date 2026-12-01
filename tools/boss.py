"""Boss attack prediction from live BossSpawner state (read-only). Logic read from GameAssembly.dll:

BossSpawner.SpawnUpdate(): t += dt * Acceleration; when t >= currentDelay:
    start SpawnPatternCoroutine(patternCount); t = 0;
    currentDelay = patterns[patternCount].delayBeforeNextWave; patternCount = (patternCount + 1) % len(patterns)
CurrentPatterns(): phaseCount 0 -> config.patterns, 1 -> patterns_phase2, 2 -> patterns_phase3
Coroutine: slot i starts after i * delayBetweenSlots, each slot fires launchAmount times every
delayBetweenLaunchOnSameSlot.
"""
import struct
import time
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
from i18n import T as _T  # noqa: E402

PATTERN_SIZE = 0x58
# BossSpawnPattern struct layout (value type, 0x58 bytes)
P_ABILITY, P_OPP, P_SLOTS, P_DBS, P_LAUNCH, P_DLS, P_Z, P_NEXT = 0x28, 0x30, 0x38, 0x40, 0x44, 0x48, 0x4c, 0x50
P_PLAYS_FX, P_FX = 0x10, 0x18           # bool playsFX, string fxName (live offsets 0x20/0x28 minus the box header)
ABILITY_RU = {
    'none': None, 'philipstrike_left': _T('Удар Филиппа'), 'philipstrike_center': _T('Удар Филиппа'),
    'philipstrike_right': _T('Удар Филиппа'), 'simonStrike': _T('Удар Симона'), 'simonFire': _T('Огонь Симона'),
    'joanVomit': _T('Рвота Жанны'), 'hughCloseWalls': _T('Стены Гуго'), 'tutorialstrike_left': _T('Удар'),
    'tutorialstrike_center': _T('Удар'), 'tutorialstrike_right': _T('Удар'), 'slothBlackHole': _T('Чёрная дыра')}


class BossTracker:
    def __init__(self, game, ability_names):
        self.g = game
        self.abil = ability_names            # enum int -> name
        self.cache = {}                      # list ptr -> parsed patterns
        self.names = {}
        self.last_idx = None
        self.running = None                  # (pattern dict, start time)
        self.runs = []                       # [(pattern, start time, player x at start)] started in the last seconds

    def _slots(self, ptr):
        g = self.g
        if not ptr:
            return []
        cls = g.learn(ptr)
        if cls and cls.startswith('List'):
            return g.list_i32(ptr)
        data, n = g.array(ptr)              # int[]
        b = g.bytes(data, 4 * n) if n else b''
        return list(struct.unpack('<%di' % n, b)) if b else []

    def _opp_name(self, cfg):
        g = self.g
        if not cfg:
            return None
        if cfg not in self.names:
            if 'OpponentConfig' not in g.klasses:
                g.learn(cfg)
            self.names[cfg] = g.mstr(g.ptr(cfg, 'OpponentConfig', 'opponentName'))
        return self.names[cfg]

    def patterns(self, lst):
        if lst in self.cache:
            return self.cache[lst]
        g = self.g
        if not lst:
            return []
        cls = g.learn(lst) or ''
        if cls.endswith('[]'):                       # BossSpawnPattern[] (struct array, 0x58 per element)
            data, n = g.array(lst)
        else:                                        # List<BossSpawnPattern>
            items, n = g.q(lst + 0x10), g.i32(lst + 0x18)
            data, cap = g.array(items)
            n = min(n, cap)
        out = []
        for i in range(max(0, min(n, 200))):
            b = data + i * PATTERN_SIZE
            ab = g.i32(b + P_ABILITY)
            out.append(dict(i=i, ability=self.abil.get(ab, str(ab)), opponent=self._opp_name(g.q(b + P_OPP)),
                            slots=self._slots(g.q(b + P_SLOTS)), dbs=g.f32(b + P_DBS), launch=g.i32(b + P_LAUNCH),
                            dls=g.f32(b + P_DLS), z=g.f32(b + P_Z), next=g.f32(b + P_NEXT),
                            fx=(g.mstr(g.q(b + P_FX)) if g.bytes(b + P_PLAYS_FX, 1) == b'\x01' else None)))
        self.cache[lst] = out
        return out

    def read(self, spawner, px=None):
        """-> dict(next=pattern, eta=seconds, running=(pattern, elapsed), phase, valid) or None"""
        g = self.g
        if not spawner:
            return None
        if 'BossSpawner' not in g.klasses:
            g.learn(spawner)
        cfg = g.ptr(spawner, 'BossSpawner', 'patternConfig')
        if not cfg:
            return None
        if 'BossPatternConfig' not in g.klasses:
            g.learn(cfg)
        phase = g.num(spawner, 'BossSpawner', 'phaseCount') or 0
        field = ('patterns', 'patterns_phase2', 'patterns_phase3')[max(0, min(phase, 2))]
        pats = self.patterns(g.ptr(cfg, 'BossPatternConfig', field))
        if not pats:
            return None
        idx = g.num(spawner, 'BossSpawner', 'patternCount') or 0
        t = g.num(spawner, 'BossSpawner', 't', 'f') or 0.0
        delay = g.num(spawner, 'BossSpawner', 'currentDelay', 'f') or 0.0
        now = time.time()
        if self.last_idx is not None and idx != self.last_idx:
            # every pattern between the last seen index and now has started (several start together when
            # delayBeforeNextWave is 0, e.g. imps + Simon's strike)
            j = self.last_idx
            for _ in range(len(pats)):
                self.runs.append((pats[j % len(pats)], now, px))
                self.running = (pats[j % len(pats)], now)
                j += 1
                if j % len(pats) == idx % len(pats):
                    break
        self.last_idx = idx
        self.runs = [r for r in self.runs if now - r[1] < 6.0]
        nxt = pats[idx % len(pats)]
        prev = pats[(idx - 1) % len(pats)]
        # check: currentDelay was taken from the previous pattern (validates the struct layout)
        valid = abs(prev['next'] - delay) < 1e-3 or t > 100
        # the pattern order and the delays are known: predict the whole sequence ahead, not only the next one
        upcoming, at = [], max(0.0, delay - t)
        for j in range(min(len(pats), 12)):
            pat = pats[(idx + j) % len(pats)]
            if at > 6.0:
                break
            upcoming.append((pat, at))
            at += max(0.0, pat['next'])
        return dict(next=nxt, eta=max(0.0, delay - t), phase=phase, valid=valid, t=t, delay=delay, upcoming=upcoming,
                    running=self.running and (self.running[0], now - self.running[1]),
                    runs=[(p, now - s, x) for p, s, x in self.runs])


def hits_soon(pattern, elapsed, horizon=2.5):
    """Lanes hit by a running pattern within the next `horizon` seconds: {slot: seconds_until_hit}"""
    out = {}
    for i, s in enumerate(pattern['slots']):
        for k in range(max(1, pattern['launch'])):
            at = i * pattern['dbs'] + k * pattern['dls'] - elapsed
            if -0.2 <= at <= horizon:
                out[s] = min(out.get(s, 99), max(0.0, at))
    return out


def describe(pattern):
    name = ABILITY_RU.get(pattern['ability'], pattern['ability'])
    if name:
        return name
    return _T('волна: %s ×%d') % (pattern['opponent'] or '?', max(1, pattern['launch']))


SIDE_LANES = {'left': (0, 1, 2), 'center': (2, 3), 'right': (3, 4, 5)}


# Impact delay after the pattern starts (seconds). Mace: measured in recordings (hits 0.6-0.73 s after the
# pattern start). Simon's strike: SimonStrikeCoroutine marks the spot, waits 0.5 s, then swings (~0.7 s).
IMPACT = {'philipstrike': 0.7, 'tutorialstrike': 0.7, 'simonStrike': 0.7}
# Damage per hit at stage 0, grows with the stage (measured: mace 900 at stage 0, ~3700 at stage 3;
# Simon's strike ~540 at stage 2). The overlay also learns the real value from your HP drops.
# simonStrike: 688 and 716 measured at stage 1 (recordings 20261201_123319, 20261202_003115, armor 50).
DAMAGE = {'philipstrike': 900, 'tutorialstrike': 300, 'simonStrike': 360, 'simonFire': 300, 'slothBlackHole': 600,
          'joanVomit': 150}


# Floor zones played by boss patterns / abilities (DamageZone prefabs, values read from sharedassets0):
# half = hit half-width around the zone centre (InRange: |dx| < actualSize), lane = checkOnlyWidth (the whole
# lane length), tele = telegraphDuration (no damage before it), dps per stage (damage ticks every 0.25 s).
ZONES = {
    'SlothKillZone': dict(half=1.0, lane=True, tele=0.5, dps=[1000, 2500, 3500, 2000, 3000, 4000, 5000, 6000],
                          dur=1.4, ru=_T('зона смерти')),
    'SlothPermanentKillZone': dict(half=1.0, lane=True, tele=0.5, dps=[1000, 2500, 3500, 2000, 3000, 4000, 5000, 6000],
                                   dur=99.0, ru=_T('зона смерти (навсегда)')),
    'simonFire': dict(half=1.15, lane=True, tele=0.75, dps=[750, 1500, 3000, 4500, 6000, 7500, 1300, 1500],
                      dur=2.0, ru=_T('огонь по линии')),
    'slothBlackHole': dict(half=1.0, lane=False, tele=0.0, dps=[0] * 8, dur=3.5, ru=_T('чёрная дыра (тянет)')),
}


def zone_dps(name, stage):
    z = ZONES.get(name)
    if not z:
        return 0.0
    return z['dps'][min(max(0, stage or 0), len(z['dps']) - 1)]


def ability_key(ab):
    return ab.rsplit('_', 1)[0] if ab.startswith(('philipstrike', 'tutorialstrike')) else ab


def strike_damage(ab, stage, learned=None):
    k = ability_key(ab)
    if learned and k in learned:
        return learned[k]
    return DAMAGE.get(k, 500) * (1 + max(0, stage or 0))


def attack_lanes(pattern):
    """Lanes an ATTACK pattern hits (spawn waves return nothing). The mace side comes from its NAME (some
    patterns carry unrelated slots, e.g. Philip & Joan 'philipstrike_right' with slots [1, 4])."""
    ab = pattern['ability']
    if ab == 'none':
        return []
    if ab.startswith(('philipstrike', 'tutorialstrike')):
        return list(SIDE_LANES.get(ab.rsplit('_', 1)[-1], (2, 3)))
    if pattern['slots']:
        return [s for s in pattern['slots'] if 0 <= s < 6]
    return []


def lane_of_x(x, lane_x=(-2.92, -1.75, -0.58, 0.58, 1.75, 2.92)):
    return min(range(len(lane_x)), key=lambda i: abs(lane_x[i] - x))


def events(info, px, horizon=6.0):
    """Coming IMPACTS in time order: [{'at', 'lanes', 'ability', 'pattern'}] from the patterns already running
    (until they land) and the predicted sequence. Simon's strike hits the lane you stood in when it started."""
    out = []

    def add(pat, start, x_at_start):
        ab = pat['ability']
        zname = pat.get('fx') if pat.get('fx') in ZONES else (ab if ab in ZONES else None)
        if zname:                              # floor zones: lane per slot, telegraph, then they burn for a while
            z = ZONES[zname]
            for i, s in enumerate(pat['slots']):
                if not 0 <= s < 6:
                    continue
                for k in range(max(1, pat['launch'])):
                    at = start + i * pat['dbs'] + k * pat['dls'] + z['tele']
                    if at + z['dur'] >= -0.15 and at <= horizon:
                        out.append(dict(at=max(0.0, at), lanes=[s], ability=zname, pattern=pat, zone=zname,
                                        dur=z['dur'] + min(0.0, at)))
            return
        if ab in ('none', 'hughCloseWalls', 'joanVomit'):
            return
        if ab == 'simonStrike':
            lanes = [lane_of_x(x_at_start if x_at_start is not None else px)]
            hits = [(start + IMPACT['simonStrike'], lanes)]
        elif ab.startswith(('philipstrike', 'tutorialstrike')):
            hits = [(start + IMPACT[ability_key(ab)], attack_lanes(pat))]
        else:                                   # slot abilities (Simon's fire, Sloth's black holes): per slot
            hits = []
            for i, s in enumerate(attack_lanes(pat)):
                for k in range(max(1, pat['launch'])):
                    hits.append((start + i * pat['dbs'] + k * pat['dls'], [s]))
        for at, lanes in hits:
            if -0.15 <= at <= horizon and lanes:
                out.append(dict(at=max(0.0, at), lanes=sorted(set(lanes)), ability=ab, pattern=pat))
    for pat, el, x0 in info.get('runs') or []:
        add(pat, -el, x0)
    for pat, start in info.get('upcoming') or []:
        add(pat, start, None)
    out.sort(key=lambda e: e['at'])
    # merge the per-slot hits of one pattern that land together
    merged = []
    for e in out:
        if merged and merged[-1]['pattern'] is e['pattern'] and abs(merged[-1]['at'] - e['at']) < 0.05:
            merged[-1]['lanes'] = sorted(set(merged[-1]['lanes']) | set(e['lanes']))
        else:
            merged.append(e)
    return merged
