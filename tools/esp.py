"""KORRIDOR in-game overlay (read-only).

Level: enemy outcome on your lane, lane cost and best lane (kills / key targets / safety), lethal-lane warning
with an arrow, bloodlust radius, troll blasts, gate choice over the gate, boss attack lanes.
Catacombs: shop advice (what to buy, which gem to give), ban wall advice, secret objects.
Also records every level (recordings/<time>/) for offline analysis.
"""
import math
import os
import sys
import threading
import struct
import time
import tkinter as tk
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import boss as BS  # noqa: E402
import builder as B  # noqa: E402
import heapscan as HS  # noqa: E402
import live as L  # noqa: E402
import overlay as O  # noqa: E402
import recorder as RC  # noqa: E402
import rune_icons as RI  # noqa: E402
import sim as SIM  # noqa: E402
import unitynative as U  # noqa: E402
from i18n import T as _T  # noqa: E402

CAM_FOV_OFF = 0x170                 # native Camera fieldOfView (Unity 6000.2, checked against screenshots)
LANES = [-2.92, -1.75, -0.58, 0.58, 1.75, 2.92]
# values of key targets (priests: see priest_value - a permanent stat gem outranks a pack of marks)
SPECIAL = {'GoldenImp': (_T('ЗОЛОТО'), '#ffd84a', 3.0), 'MarkImp': (_T('МЕТКА +ОЗ'), '#7fe3ff', 3.0)}
KILL_VALUE = {'Priest': 2.0, 'Priest_Monk': 2.0, 'Priest_Preacher': 2.0, 'Priest_Teleport': 2.0}
BOSS_HIT = 0.3                      # boss strike damage as a share of max HP (estimate; it hurts, it does not one-shot)
TROLL_RADIUS = 3.0                  # TrollExplosion.range is 2.0-4.5 depending on the troll (approximate)
LANE_EDGE, LANE_NUM, LANE_ME = '#8a8a94', '#b0b0b8', '#3fa7c4'
GREEN, RED, YEL, WHITE, DIM, CYAN = '#7bd88f', '#ff5c5c', '#ffcc66', '#f0f0f0', '#a0a0a8', '#7fe3ff'
# feature switches: name -> default (the helper window's Settings tab, saved in config/overlay.json)
DEFAULT_OPTS = dict(advisor='stable', advisor_both=False, lane_mode='balanced', enemy_w={}, detail=False, between=True, lanes=True, rays=True, advice=True, targets=True, hazards=True, boss=True,
                    gates=True, nextrunes=True, bossdps=True, story=True, epiphany=True, runes=False, shop=True, route=True, secrets=True, record=False, journal=True, update=True)
# overlay parts with their own size / opacity (the Settings tab; each is drawn in its own layer window)
VISUAL_GROUPS = ('advice', 'targets', 'rays', 'lanes', 'hazards', 'gates', 'nextrunes', 'epiphany', 'boss',
                 'shop', 'runes', 'route', 'secrets')
HOTKEY_VK = 0x76                    # F7: show / hide the overlay in game
CUP_RU = {0: _T('урон'), 1: _T('скорострельность'), 2: _T('реген'), 3: _T('броня'), 4: _T('священный')}
SECRET_CLASSES = {'CatacombsSecretTrivia': (_T('тайна'), '#ff9cf0'), 'CatacombsUniqueObject': (_T('предмет'), '#ffd84a'),
                  'CatacombsTreasureSpot': (_T('клад'), '#7bd88f'), 'CatacombsPathUnlocker': (_T('рычаг'), '#7fe3ff'),
                  'CatacombsDoor': (_T('дверь'), '#ff9f43')}
TREASURE_RU = {0: _T('пусто'), 1: _T('камень урона'), 2: _T('камень скорострельности'), 3: _T('камень регена'), 4: _T('камень брони'),
               5: _T('священный камень'), 6: _T('метка (+10 ОЗ)'), 7: _T('+1 переброс'), 8: _T('страница лора'), 9: _T('золотой бонус')}
UNIQUE_RU = {1: _T('ключ: дверь Рим → Лион'), 2: _T('ключ: дверь Клермон → Париж'), 3: _T('ключ: дверь в Лиссабон'),
             4: _T('огонь: сжигает дверь в Авиньон'), 5: _T('ключ: проход на Мальту'), 6: _T('ключ: дверь в Константинополь'),
             7: _T('глаз'), 8: _T('чаша: +1 переброс на старте'), 9: _T('чаша: +1 переброс на старте'),
             10: _T('чаша: +1 переброс на старте'), 11: _T('кровать: «ключ — во сне»'), 12: _T('водный путь')}


def _num_list(g, ptr, idx):
    """element idx of an int[] / List<int> / float[] (damagePerStage-like fields)"""
    if not ptr:
        return 0
    cls = g.learn(ptr) or ''
    if cls.startswith('List'):
        vals = g.list_i32(ptr)
        return vals[min(idx, len(vals) - 1)] if vals else 0
    data, n = g.array(ptr)
    if not n:
        return 0
    v = g.i32(data + 4 * min(idx, n - 1))
    if cls.startswith('Single'):
        v = g.f32(data + 4 * min(idx, n - 1))
    return v


def w_center(r):
    return r[2] / 2


def lane_of(x):
    return min(range(len(LANES)), key=lambda i: abs(LANES[i] - x))


# ------------------------------------------------------------------------------------------------ reading
NEXT_RUNES_POS = (0.62, 0.30)     # default top-left of the "next runes" panel, share of the game window
PANEL_BG, PANEL_EDGE = '#17171d', '#3a3a48'


def next_runes_panel(runes, x, y, scale=1.0, dist=None):
    """The "next runes" panel: [(rune_id, name, icon_png or None)] at top-left (x, y). Positions are laid out
    for `scale`; text and picture sizes are the base ones (overlay.styled multiplies them by the same scale).
    Returns (shapes, width, height)."""
    pad, icon, row = 10 * scale, 40, 46 * scale
    title = _T('Следующие руны') + (_T(' · через %d м') % dist if dist is not None else '') + ':'
    w = max(len(title) * 8.4, max((len(n) for _, n, _ in runes), default=0) * 9.0 + icon + 12) * scale + 2 * pad
    h = 2 * pad + 22 * scale + row * len(runes)
    out = [('box', x, y, x + w, y + h, PANEL_BG, PANEL_EDGE), ('textl', x + pad, y + pad + 9 * scale, title, YEL, 11)]
    cy = y + pad + 22 * scale + row / 2
    for rid, name, png in runes:
        if png:
            out.append(('image', x + pad, cy, png, icon, PANEL_BG))
        out.append(('textl', x + pad + (icon + 10) * scale, cy, name, WHITE, 13))
        cy += row
    return out, w, h


class Scene:
    """Reads one frame of the level from memory."""

    want_pending = False             # set each frame: the experimental advisor or a recording needs it

    def pending_damage(self, p):
        """Sum of queued bullet damage on an enemy (OpponentBehavior.bulletDamageQueue): see SIM.apply_pending."""
        g = self.g
        try:
            q = g.ptr(p, 'OpponentBehavior', 'bulletDamageQueue')
            if not q:
                return 0.0
            tot = 0.0
            for x in g.list_ptrs(q)[:64]:
                if x:
                    if 'BulletDamageData' not in g.klasses:
                        g.learn(x)
                    d = g.num(x, 'BulletDamageData', 'damage', 'f') or 0.0
                    if 0 < d < 1e7:
                        tot += d
            return tot
        except Exception:
            return 0.0

    def __init__(self, live, boss_names):
        self.lv = live
        self.g = live.g
        self.nat = U.Native(self.g)
        self.names = {}             # config ptr -> name
        self.extra = {}             # config ptr -> (gold, size)
        self.cls = {}               # enemy ptr -> class name
        self.blocks = {}            # (class, fields) -> block layout
        self.pool_cfg = {}          # OpponentPool ptr -> OpponentConfig ptr
        self.hist = {}              # enemy ptr -> (t, z)
        self.boss_names = boss_names
        self.fxcls = {}
        self.stage = 0

    def extra_by_name(self, name):
        for cfg, n in self.names.items():
            if n == name:
                return self.extra.get(cfg, (0.0, 1))
        return (0.0, 1)

    def camera(self, cam):
        g, nat = self.g, self.nat
        cw = nat.world(nat.transform_of(cam)) if cam else None
        camnat = g.q(cam + 0x10) if cam else 0
        fov = g.f32(camnat + CAM_FOV_OFF) if camnat else 60.0
        return (cw, fov) if cw and 10 < fov < 120 else (None, None)

    def block_layout(self, cls, fields):
        """[(name, offset, struct fmt)], start, size: read several fields of one object in a single call."""
        key = (cls, tuple(fields))
        lay = self.blocks.get(key)
        if lay is None:
            offs = [(f, self.g.off(cls, f), fmt) for f, fmt in fields.items()]
            if any(o is None for _, o, _ in offs):
                return None                     # class not learned yet
            lo = min(o for _, o, _ in offs)
            hi = max(o + struct.calcsize('<' + fmt) for _, o, fmt in offs)
            lay = self.blocks[key] = ([(f, o - lo, '<' + fmt) for f, o, fmt in offs], lo, hi - lo)
        return lay

    def read_block(self, obj, lay):
        if not obj or lay is None:
            return None
        fields, lo, size = lay
        b = self.g.bytes(obj + lo, size)
        if not b:
            return None
        return {f: struct.unpack_from(fmt, b, o)[0] for f, o, fmt in fields}

    def read(self):
        g, lv, nat = self.g, self.lv, self.nat
        om = lv.singleton('OpponentsManager')
        cm = lv.singleton('CameraMovement')
        pm = lv.singleton('PlayerMovement')
        if not (om and cm and pm):
            return None
        ops = [p for p in g.list_ptrs(g.ptr(om, 'OpponentsManager', 'activeOpponents')) if p]
        if not nat.lay:
            for p in ops + [pm]:
                if nat.discover(p):
                    break
            if not nat.lay:
                return None
        cw, fov = self.camera(g.ptr(cm, 'CameraMovement', 'camera'))
        if not cw:
            return None
        ppos = nat.position(pm)
        now = time.time()
        enemies = []
        for p in ops:
            if 'OpponentBehavior' not in g.klasses:
                g.learn(p)
            ob = self.block_layout('OpponentBehavior', dict(dead='B', health='Q', pool='Q', slotID='i'))
            v = self.read_block(p, ob)
            if v is None or v['dead']:
                continue
            h, pool = v['health'], v['pool']
            if h and 'OpponentHealth' not in g.klasses:
                g.learn(h)
            if pool and 'OpponentPool' not in g.klasses:
                g.learn(pool)
            cfg = self.pool_cfg.get(pool) if pool else 0
            if cfg is None:
                cfg = self.pool_cfg[pool] = g.ptr(pool, 'OpponentPool', 'config')   # a pool keeps its config
            if cfg not in self.names:
                if cfg and 'OpponentConfig' not in g.klasses:
                    g.learn(cfg)
                self.names[cfg] = g.mstr(g.ptr(cfg, 'OpponentConfig', 'opponentName')) if cfg else '?'
                # gold per kill and width (OpponentConfig.moneyGiven / size)
                self.extra[cfg] = (g.num(cfg, 'OpponentConfig', 'moneyGiven', 'f') or 0.0,
                                   g.num(cfg, 'OpponentConfig', 'size') or 1) if cfg else (0.0, 1)
            hv = self.read_block(h, self.block_layout('OpponentHealth', dict(hp='f', maxHp='f'))) if h else None
            hp = hv['hp'] if hv else 0
            if hp is None or not hp > 0:
                continue
            pos = nat.position(p)
            if not pos:
                continue
            prev = self.hist.get(p)
            vz = (pos[2] - prev[1]) / (now - prev[0]) if prev and now - prev[0] > 1e-3 else None
            vx = (pos[0] - prev[2]) / (now - prev[0]) if prev and len(prev) > 2 and now - prev[0] > 1e-3 else 0.0
            # sideways speed, smoothed (a hop or a teleport is one big step: ignored by the cap)
            vx = 0.0 if abs(vx) > 4.0 else 0.7 * (prev[3] if prev and len(prev) > 3 else 0.0) + 0.3 * vx
            self.hist[p] = (now, pos[2], pos[0], vx)
            name = self.names.get(cfg) or '?'
            money, size = self.extra.get(cfg, (0.0, 1))
            cls = self.cls.get(p) or g.learn(p) or ''
            self.cls[p] = cls
            item = None
            if cls.startswith('OpponentBehavior_Priest') or name.startswith('Priest'):   # drops a gem
                if 'OpponentBehavior_Priest' not in g.klasses and cls == 'OpponentBehavior_Priest':
                    g.learn(p)
                item = B.norm_id(g.mstr(g.ptr(p, 'OpponentBehavior_Priest', 'itemID'))) or 'gem_damage'
            pend = self.pending_damage(p) if self.want_pending else 0.0
            enemies.append(dict(ptr=p, name=name, pos=pos, hp=hp, maxhp=hv['maxHp'] or hp, pend=pend, vx=vx,
                                slot=v['slotID'], vz=vz, boss=name in self.boss_names,
                                cls=cls, money=money if 0 <= money < 1e4 else 0.0,
                                size=size if 0 < size < 6 else 1, item=item, troll=name.startswith('Troll'),
                                blocks=name.endswith('Shield') and False))
        if len(self.hist) > 400:
            alive = {e['ptr'] for e in enemies}
            self.hist = {k: v for k, v in self.hist.items() if k in alive}
        # gates ahead with their world position
        gates = []
        mm = lv.singleton('MainManager')
        boss_up = any(e['boss'] for e in enemies) or bool(mm and g.ptr(mm, 'MainManager', 'currentBoss'))
        lm = lv.singleton('LevelManager')
        if lm:
            for p in g.list_ptrs(g.ptr(lm, 'LevelManager', 'activeSegmentGates')):
                if not p:
                    continue
                if 'SegmentGate' not in g.klasses:
                    g.learn(p)
                if g.num(p, 'SegmentGate', 'entered', 'b'):
                    continue
                # phantom gates: segment 0 comes after segment 32 at the end of a floor and is never reached
                # (the boss stops the corridor; in recordings it froze 43 m ahead), and once the boss is out
                # no gate ahead is reached any more
                if g.num(p, 'SegmentGate', 'segment') == 0 or boss_up:
                    continue
                # empty gates (SegmentGate.SetupEmpty: epiphany segments and others): the panels are hidden and
                # type = SegmentRewardType.empty, but the pooled gate keeps the item ids of its last use
                if g.num(p, 'SegmentGate', 'type') == 0:
                    continue
                gp = nat.position(p)
                gates.append(dict(left=B.norm_id(g.mstr(g.ptr(p, 'SegmentGate', 'leftItemID'))),
                                  right=B.norm_id(g.mstr(g.ptr(p, 'SegmentGate', 'rightItemID'))),
                                  seg=g.num(p, 'SegmentGate', 'segment'), pos=gp))
        hazards = self.read_hazards(pz=ppos[2] if ppos else 0)
        bl = g.q(g.static('Player', 'activeBloodlusts'))
        bl_stacks = g.i32(bl + 0x18) if bl else 0
        return dict(t=now, cam=cw, fov=fov, player=ppos, enemies=enemies, gates=gates, hazards=hazards,
                    bl_stacks=bl_stacks if 0 <= bl_stacks < 50 else 0)


# ------------------------------------------------------------------------------------------------ planning
# Simon's strike (BossSpawner.SimonStrikeCoroutine): the blow lands, 0.5 s later a cloud, 0.5 s after that the
# floor under the blow burns (FireGround_SmallSimon: |dx| and |dz| < 1.3, 2.4 s, dps per stage).
SIMON_FIRE_DELAY = 1.0
SIMON_FIRE = dict(half=1.3, dur=2.4, dps=[750, 1500, 3000, 4500, 6000, 7500, 1300, 1500])


def fx_name(g, f, cls, cache):
    """Pool name of a live FX (FX.pool -> FXPool.data -> FXConfig.fxName), e.g. 'FireGround_SmallSimon'."""
    pool = g.ptr(f, cls, 'pool')
    if not pool:
        return ''
    if pool not in cache:
        if 'FXPool' not in g.klasses:
            g.learn(pool)
        data = g.ptr(pool, 'FXPool', 'data')
        if data and 'FXConfig' not in g.klasses:
            g.learn(data)
        cache[pool] = (g.mstr(g.ptr(data, 'FXConfig', 'fxName')) if data else None) or ''
    return cache[pool]


def fx_hazards(g, nat, fxs, pz, stage, cls_cache=None, name_cache=None, seen=None):
    """Hazards for the simulation from live FX objects (logic from GameAssembly.dll):

    DamageZone: hurts while the player's position is inside InRange (|dx| < actualSize and, unless
      checkOnlyWidth, |dz| < actualSize); no damage while `telegraph` is set (it lasts telegraphDuration - t),
      then every 0.25 s for `count` seconds (FX.count runs down to 0, then the zone is repooled);
      dps = damagePerSecondPerStage[stage]; bile zones never hurt the player, oil zones only slow.
    FX_InstantAttack: one hit at telegraphDuration - t inside |dx| < size / 2.
    FX_ArcherArrow: one hit at strikeTime - t inside strikeRange.
    FX positions are world positions and do not move (the player stands at a fixed z)."""
    cls_cache = {} if cls_cache is None else cls_cache
    name_cache = {} if name_cache is None else name_cache
    out = []
    for f in fxs:
        if not f or not g.q(f + 0x10):
            continue
        cls = cls_cache.get(f) or g.learn(f) or ''
        cls_cache[f] = cls
        if cls not in ('DamageZone', 'FX_ArcherArrow', 'FX_InstantAttack'):
            continue
        pos = nat.position(f)
        if not pos:
            continue
        name = fx_name(g, f, cls, name_cache)
        if seen is not None and len(seen) < 24 and -3 < pos[2] - pz < 12:      # for the recording: what hit you?
            seen.append([name or cls, round(pos[0], 2), round(pos[2] - pz, 2)])
        if cls == 'DamageZone':
            def flag(n, f=f, cls=cls):
                o = g.off(cls, n)
                return o is not None and g.u8(f + o) == 1
            if flag('bile') or flag('oil'):
                continue                                                    # never damage the player
            hole = flag('blackhole')
            half = g.num(f, cls, 'actualSize', 'f') or g.num(f, cls, 'size', 'f') or 0.75
            half = half if 0.1 < half < 20 else 0.75
            lane = flag('checkOnlyWidth')
            dps = _num_list(g, g.ptr(f, cls, 'damagePerSecondPerStage'), stage) or 0
            if hole and dps <= 0:
                dps = 100                                                   # pulls you in: keep away a little
            if dps <= 0:
                continue
            start = 0.0
            if flag('telegraph'):
                start = max(0.0, (g.num(f, cls, 'telegraphDuration', 'f') or 0) - (g.num(f, cls, 't', 'f') or 0))
            left = g.num(f, cls, 'count', 'f') or 0.0
            left = left if 0 < left < 60 else 3.0
            if name == 'FireGround_SmallSimon' or (not lane and name.startswith('FireGround')):
                label = _T('огонь')
            elif lane:
                label = _T('огонь по линии')
            elif hole:
                label = _T('чёрная дыра')
            elif flag('plague'):
                label = _T('чума')
            else:
                label = _T('огонь')
            out.append(dict(kind='zone', x0=pos[0] - half, x1=pos[0] + half,
                            z0=pz - 2 if lane else pos[2] - half, z1=pz + 40 if lane else pos[2] + half,
                            dps=dps, start=start, end=start + left, label=label, pos=pos, r=half, fx=name))
        elif cls == 'FX_ArcherArrow':
            at = (g.num(f, cls, 'strikeTime', 'f') or 0) - (g.num(f, cls, 't', 'f') or 0)
            rng = g.num(f, cls, 'strikeRange', 'f') or 0.8
            if at >= 0:
                out.append(dict(kind='strike', x0=pos[0] - rng, x1=pos[0] + rng, z0=pz - 1, z1=pz + 1, at=at,
                                damage=_num_list(g, g.ptr(f, cls, 'damagePerStage'), stage) or 100,
                                label=_T('стрела'), pos=pos, r=rng, fx=name))
        else:
            el = g.num(f, cls, 't', 'f') or 0
            at = (g.num(f, cls, 'telegraphDuration', 'f') or 0) - el
            size = g.num(f, cls, 'size', 'f') or 1.0
            length = g.num(f, cls, 'length', 'f') or 2.0
            if at >= 0:
                z0, z1 = strike_z(pos[2], length)
                out.append(dict(kind='strike', x0=pos[0] - size / 2, x1=pos[0] + size / 2, z0=z0, z1=z1, at=at,
                                damage=_num_list(g, g.ptr(f, cls, 'damagePerStage'), stage) or 100,
                                label=_T('удар'), pos=pos, r=size / 2, fx=name))
            if name == 'InstantAttack_Simon' and 0 <= el < SIMON_FIRE_DELAY:
                # the floor under Simon's blow catches fire a second after the blow starts
                st0 = SIMON_FIRE_DELAY - el
                h = SIMON_FIRE['half']
                out.append(dict(kind='zone', x0=pos[0] - h, x1=pos[0] + h, z0=pos[2] - h, z1=pos[2] + h,
                                dps=SIMON_FIRE['dps'][min(max(0, stage), len(SIMON_FIRE['dps']) - 1)],
                                start=st0, end=st0 + SIMON_FIRE['dur'], label=_T('огонь'), pos=pos, r=h,
                                fx='FireGround_SmallSimon?', predicted=True))
    return out


def strike_z(z, length):
    """Depth an instant attack hits (FX_InstantAttack.DealDamage, from the game code): the hero is hit when
    fx.z - hero.z < length and |fx.x - hero.x| < size / 2. So it reaches `length` back from where it lands
    (Bernard's falling cross lands ~6 m ahead and still hits you), not +-length/2 around it."""
    return z - length, z + 1.0


def _scene_read_hazards(self, pz):
    """Fire on the floor, telegraphed arrows and instant attacks: FXManager.activeFXs is a STATIC list
    (FXManager.FXUpdate reads klass->static_fields + 8). R.fx is FXSettings, not the manager."""
    g, nat = self.g, self.nat
    seen = self.fx_seen = []
    try:
        if not g.klass('FXManager'):
            return []
        fxs = g.list_ptrs(g.q(g.static('FXManager', 'activeFXs')))
        if not hasattr(self, 'fxname'):
            self.fxname = {}
        return fx_hazards(g, nat, fxs, pz, self.stage or 0, self.fxcls, self.fxname, seen)
    except Exception:
        return []


Scene.read_hazards = _scene_read_hazards


def _hz_mid(h):
    return (h['x0'] + h['x1']) / 2


def merge_hazards(live, model):
    """Live hazards (read from the game) win over the boss model: a modelled strike / floor zone is dropped when
    the game already shows the same one (same place, about the same time), so it is not counted twice."""
    out = list(live)
    for m in model:
        if m['kind'] == 'strike' and m.get('ability'):
            dup = any(h['kind'] == 'strike' and abs(_hz_mid(h) - _hz_mid(m)) < 1.0 and abs(h['at'] - m['at']) < 0.4
                      for h in live)
        elif m['kind'] == 'zone' and (m.get('ability') or m.get('predicted')):
            dup = any(h['kind'] == 'zone' and abs(_hz_mid(h) - _hz_mid(m)) < 1.0
                      and abs(h.get('start', 0) - m.get('start', 0)) < 0.6 for h in live)
        else:
            dup = False
        if not dup:
            out.append(m)
    return out


def immunities(S):
    """What the hero's busts switch off (from the game code, update of 24 Dec 2026):
    'zones'   cantTakeDamageZone (St Elizabeth): Player.DamageZoneUpdate - fire, plague and other floor zones;
    'strikes' cantTakeStrikes (St Francis): FX_InstantAttack.DealDamage and FX_ArcherArrow.Strike."""
    return {k for k, bonus in (('zones', 'cantTakeDamageZone'), ('strikes', 'cantTakeStrikes')) if S.get(bonus, 0) > 0}


def harmless(h, immune):
    """A hazard or boss event the hero is immune to. A black hole still pulls; Hugh's walls are no damage zone."""
    if h.get('kind', 'zone' if h.get('zone') else 'strike') == 'strike':
        return 'strikes' in immune
    if 'slothBlackHole' in (h.get('ability'), h.get('zone'), h.get('fx')) or h.get('label') in (_T('чёрная дыра'), _T('стена')):
        return False
    return 'zones' in immune


def zone_kind(zone):
    """'plague' / 'hole' / 'fire' for the warnings: the zone under you is not always fire."""
    lab = (zone or {}).get('label')
    if lab == _T('чума'):
        return 'plague'
    if lab == _T('чёрная дыра'):
        return 'hole'
    return 'fire'


def get_out_text(zone, kind='short'):
    """'get out of the fire / plague / black hole' in the three sizes the overlay uses."""
    k = zone_kind(zone)
    if kind == 'why':
        return {'plague': _T('уйти из чумы'), 'hole': _T('уйти от чёрной дыры')}.get(k, _T('уйти из огня'))
    if kind == 'boss':
        return {'plague': _T('%s УЙДИ ИЗ ЧУМЫ %s'), 'hole': _T('%s УЙДИ ОТ ЧЁРНОЙ ДЫРЫ %s')}.get(
            k, _T('%s УЙДИ ИЗ ОГНЯ %s'))
    if kind == 'stuck':
        return {'plague': _T('ЧУМА ПОД ТОБОЙ — безопасного места нет'),
                'hole': _T('ЧЁРНАЯ ДЫРА РЯДОМ — безопасного места нет')}.get(
            k, _T('ОГОНЬ ПОД ТОБОЙ — безопасного места нет'))
    return {'plague': _T('%s  УЙДИ ИЗ ЧУМЫ  %s'), 'hole': _T('%s  УЙДИ ОТ ЧЁРНОЙ ДЫРЫ  %s')}.get(
        k, _T('%s  УЙДИ ИЗ ОГНЯ  %s'))


def zone_at(hazards, x, z, t0=0.0, t1=0.6):
    """The most damaging floor zone that covers (x, z) at any moment between t0 and t1 seconds from now."""
    best = None
    for h in hazards:
        if h['kind'] != 'zone' or h.get('dps', 0) <= 0:
            continue
        if not (h['x0'] <= x <= h['x1'] and h['z0'] <= z <= h['z1']):
            continue
        if h.get('start', 0) <= t1 and h.get('end', 1e9) >= t0:
            if best is None or h['dps'] > best['dps']:
                best = h
    return best


def safe_spot(hazards, px, pz, horizon=3.0, lanes_only=False):
    """Nearest standing spot no floor zone covers within the next `horizon` seconds (None if there is none)."""
    free = [x for x in (SIM.LANE_X if lanes_only else SIM.POSITIONS) if not zone_at(hazards, x, pz, 0.0, horizon)]
    return min(free, key=lambda x: abs(x - px)) if free else None


def fire_guard(best, hazards, px, pz, lanes_only=False):
    """Hard rule over the simulation: never advise standing in fire or a spot that will burn soon.
    Returns (target_x, zone burning under the player now or None)."""
    now = zone_at(hazards, px, pz, 0.0, 0.5)
    tx = best['x']
    if zone_at(hazards, tx, pz, 0.0, 1.5):
        alt = safe_spot(hazards, px, pz, lanes_only=lanes_only)
        if alt is not None:
            tx = alt
    return tx, now


def plan_lanes(fr, st, hp_now, boss_danger=None, gate_bonus=None, approach_default=6.0):
    """Stand on lane L from now on: simulate main gun on L (with pierce), side cannons on L±1 (50% damage each),
    enemies walking at their measured speed. Contacts on L cost (HP left - armor). Returns one row per lane."""
    pz, px = fr['player'][2], fr['player'][0]
    if not any(e['vz'] is not None and e['vz'] < -0.2 for e in fr['enemies']):
        fr = dict(fr, enemies=[dict(e, vz=None) for e in fr['enemies']])     # paused: nothing moves, use default
    movers = [e for e in fr['enemies'] if not e['boss'] and e['pos'][2] > pz - 0.3 and
              (e['vz'] is None or e['vz'] < -0.2)]
    speeds = sorted(-e['vz'] for e in movers if e['vz'] is not None)
    v_def = speeds[len(speeds) // 2] if speeds else approach_default
    bullets = st['damage'] * st['rate'] * st['shots']
    pairs = int(st['S'].get('sideCannonsPairAmount', 0))
    side = 0.5 * bullets * pairs
    k_hit = 1 + int(st['S'].get('pierce', 0))
    armor = st['armor']
    move_speed = max(st['speed'], 1.0)
    by_lane = [[] for _ in LANES]
    for e in movers:
        by_lane[lane_of(e['pos'][0])].append(e)
    out = []
    for li, lx in enumerate(LANES):
        arrive = abs(lx - px) / move_speed
        loss, kills_val, verdict = 0.0, 0.0, {}
        targets = []
        for lj in (li - 1, li, li + 1):
            if not 0 <= lj < len(LANES):
                continue
            dps = bullets if lj == li else side
            sim = []
            for e in by_lane[lj]:
                v = -e['vz'] if e['vz'] is not None and e['vz'] < -0.2 else v_def
                sim.append(dict(e=e, hp=e['hp'], t=max(0.0, (e['pos'][2] - pz) / v)))
            sim.sort(key=lambda s: s['t'])
            alive, t, dt = list(sim), 0.0, 0.05
            while alive and t < 12:
                if t >= arrive and dps > 0:
                    for s in alive[:k_hit]:
                        s['hp'] -= dps * dt
                for s in list(alive):
                    name = s['e']['name']
                    val = SPECIAL[name][2] if name in SPECIAL else KILL_VALUE.get(name, 1.0)
                    if s['hp'] <= 0:
                        verdict[s['e']['ptr']] = ('kill', 0)
                        kills_val += val
                        if name in SPECIAL:
                            targets.append(name)
                        alive.remove(s)
                    elif s['t'] <= t:
                        if lj == li:                        # it walks into you
                            cost = max(0.0, s['hp'] - armor)
                            loss += cost
                            verdict[s['e']['ptr']] = ('body', cost)
                            kills_val += val                # body kill still collects it
                            if name in SPECIAL:
                                targets.append(name)
                        alive.remove(s)
                t += dt
        boss_hit = None
        if boss_danger and li in boss_danger and boss_danger[li][0] < 2.0:
            boss_hit = boss_danger[li]
        lethal = loss >= hp_now * 0.9 or boss_hit is not None
        bonus = (gate_bonus or {}).get(li, 0.0)
        score = kills_val + bonus - 12.0 * loss / max(hp_now, 1) - (1e6 if lethal else 0) - 0.3 * abs(li - lane_of(px))
        out.append(dict(lane=li, x=lx, loss=loss, verdict=verdict, kills=kills_val, targets=targets,
                        lethal=lethal, boss=boss_hit, score=score, bonus=bonus, safe=loss < hp_now * 0.5))
    return out


def boss_events(info, px, horizon=6.0):
    """Coming boss attacks that can hurt the hero (info['immune']: see immunities)."""
    immune = info.get('immune') or ()
    return [ev for ev in all_boss_events(info, px, horizon) if not harmless(ev, immune)]


def boss_lanes(info, horizon=6.0, px=0.0):
    """{slot: (seconds to impact, label)}: the earliest coming boss hit on each lane."""
    danger = {}
    for ev in boss_events(info, px, horizon):
        for s in ev['lanes']:
            if s not in danger or ev['at'] < danger[s][0]:
                danger[s] = (ev['at'], ev['name'])
    return danger


def all_boss_events(info, px, horizon=6.0):
    """Coming boss IMPACTS in time order: [{'at', 'lanes', 'name', 'ability'}] (see boss.events: running
    strikes stay until they land; the mace lands ~0.7 s after its pattern starts)."""
    out = []
    for ev in BS.events(info, px, horizon):
        ev = dict(ev, name=short_name(ev['pattern']))
        out.append(ev)
    return out


def short_name(pat):
    ab = pat['ability']
    if ab.startswith(('philipstrike', 'tutorialstrike')):
        return _T('булава ') + {'left': _T('слева'), 'center': _T('по центру'), 'right': _T('справа')}.get(ab.rsplit('_', 1)[-1], '')
    if ab == 'simonStrike':
        return _T('удар по твоей линии')
    if pat.get('fx') in BS.ZONES:
        return BS.ZONES[pat['fx']]['ru']
    if ab in BS.ZONES:
        return BS.ZONES[ab]['ru']
    return BS.describe(pat)


# boss spawns: short names, and speeds measured in recordings (relative to the player; walls barely move)
SPAWN_RU = {'Philip Shield': _T('щит'), 'Grunt_Lance': _T('копейщик'), 'Troll_Buff': _T('тролль'), 'Troll_Sick': _T('тролль'),
            'Troll_Sidewalk': _T('тролль'), 'Grunt_Eater': _T('пожиратель'), 'Abomination': _T('мерзость'),
            'RollingJoan': _T('шар Жанны'), 'Cluny Wall': _T('стена'), 'Undertaker': _T('могильщик'), 'Grunt': _T('громила'),
            'Grunt_FireCharge': _T('огненный'), 'Bernard Cross': _T('крест')}
SPAWN_SPEED = {'Cluny Wall': 0.27, 'RollingJoan': 1.15, 'Undertaker': 2.8, 'Grunt_Lance': 4.8, 'Grunt_Eater': 5.6,
               'Philip Shield': 4.3}
SPAWN_Z = -5.0                      # spawns appear 5 m in front of the boss (+ the pattern's zOffset), measured
WALL_HALF = 3.51                    # Hugh's closing wall: size 6 = six lanes of 1.17 m


def spans(lanes):
    """[0,1,2,4] -> [(0,2),(4,4)]"""
    out = []
    for s in sorted(lanes):
        if out and s == out[-1][1] + 1:
            out[-1] = (out[-1][0], s)
        else:
            out.append((s, s))
    return out


def boss_sequence_text(info, horizon=6.0):
    """'булава слева через 1.2 → справа 1.9' for the next attacks."""
    parts = []
    for pat, start in info.get('upcoming') or []:
        if start > horizon:
            break
        if pat['ability'] != 'none':
            side = pat['ability'].rsplit('_', 1)[-1] if pat['ability'].startswith('philipstrike') else ''
            name = {'left': _T('слева'), 'center': _T('центр'), 'right': _T('справа')}.get(side, BS.describe(pat))
            parts.append('%s %.1f' % (name, start))
    return ' → '.join(parts[:4])


# ------------------------------------------------------------------------------------------------ overlay
class Esp:
    def __init__(self, root, cat=None):
        self.root = root
        self.cat = cat or B.Catalog()
        self.ov = O.Overlay(root)
        self.lv = L.Live()
        self.scene = None
        self.burning = None             # floor zone under the player (fire_guard), drives 'get out of the fire'
        self.enabled = True
        self.state = {}
        self.last_state_read = 0
        self.rec = RC.Recorder()
        self.boss = None
        self.abil = {int(k): v for k, v in self.cat.enums['BossAbility'].items()}
        self.boss_names = {n for n, hp in self.cat.enemies.items() if hp and hp[0] >= 10000} | {'Bernard Cross'}
        self.gate_cache = {}
        self.priest_cache = {}
        self.sim_t, self.sim_last, self.sim_alt = 0.0, None, None
        self.planner, self.plan_future, self.plan_sent, self.plan_ms = None, None, 0.0, 0.0
        self.detail = False            # minimal overlay by default; the helper window toggles details
        self.hold = {}                 # advice hysteresis state
        self.boss_learned = {}         # ability -> real damage seen this session
        self.secrets = []              # [(label, color, obj)] found by a background heap scan
        self.secret_scan = None        # thread
        self.secret_scene = None
        self.boss_name = None          # boss seen on screen (the run journal reads it)
        self.placing = False            # the Settings tab is placing the "next runes" panel: do not draw it
        self.opts = dict(DEFAULT_OPTS)  # feature switches (the helper's Settings tab fills them)
        self.key_down = False          # in-game hotkey (F7) shows / hides the overlay
        self.tick()

    def opt(self, name):
        return self.opts.get(name, DEFAULT_OPTS.get(name, True))

    def styles(self):
        """{group: (size scale, opacity)} from the Settings tab (size_<group> / alpha_<group>, in percent)."""
        out = {}
        for g in VISUAL_GROUPS:
            try:
                out[g] = (max(0.5, min(2.5, float(self.opts.get('size_' + g, 100)) / 100)),
                          max(0.1, min(1.0, float(self.opts.get('alpha_' + g, 100)) / 100)))
            except (TypeError, ValueError):
                out[g] = (1.0, 1.0)
        return out

    @property
    def show_lanes(self):
        return self.opt('lanes')

    @property
    def show_rays(self):
        return self.opt('rays')

    def poll_hotkey(self):
        import ctypes
        down = bool(ctypes.windll.user32.GetAsyncKeyState(HOTKEY_VK) & 0x8000)
        if down and not self.key_down and O.game_is_foreground():
            self.enabled = not self.enabled
        self.key_down = down

    def tick(self):
        try:
            self.poll_hotkey()
        except Exception:
            pass
        try:
            self.frame_once()
        except Exception as ex:  # game restarting etc.
            try:                 # keep the reason: the text on screen is easy to miss
                import traceback
                tb = traceback.format_exc()
                if tb != getattr(self, '_last_tb', None):
                    self._last_tb = tb
                    with open(os.path.join(B.ROOT, 'logs', 'overlay_errors.txt'), 'a', encoding='utf-8') as f:
                        f.write(time.strftime('%Y-%m-%d %H:%M:%S ') + tb + '\n')
            except Exception:
                pass
            self.scene = None
            self.lv = L.Live()
            try:
                self.ov.draw([('text', 300, 20, _T('оверлей: %s') % ex, RED, 10)])
            except Exception:
                pass
        self.root.after(50, self.tick)

    # ---------------------------------------------------------------- main loop
    def frame_once(self):
        if not self.enabled:
            self.ov.show(False)
            return
        r = self.ov.follow_game()
        if not r or not O.game_is_foreground():
            self.ov.show(False)
            return
        if self.scene is None:
            self.lv.attach()
            self.scene = Scene(self.lv, self.boss_names)
            self.boss = BS.BossTracker(self.lv.g, self.abil)
        now = time.time()
        if now - self.last_state_read > 0.25:
            self.state = self.lv.read()
            self.last_state_read = now
        st_ = self.state
        playing = st_.get('in_level') and st_.get('started') and st_.get('state') in ('play', 'boss', 'pause')
        want_rec = playing and self.opt('record')
        if want_rec and not self.rec.active:
            self.rec.start()
        elif not want_rec and self.rec.active:
            self.rec.stop()
        ids = [B.norm_id(i) for i in st_.get('items') or [] if i]
        ctx = dict(gold=st_.get('gold', 0), marks=st_.get('marks', 0) or 0, stage=st_.get('stage', 0) or 0,
                   teeth=st_.get('teeth', 0) or 0)
        if st_.get('state') == 'pause' and st_.get('in_level'):
            self.ov.show(False)                    # the pause menu sits on top of the corridor: keep it clean
            return
        self.ov.styles = self.styles()
        if not playing:
            shapes = self.catacombs_shapes(ids, ctx, r[2], r[3])
            self.ov.show(bool(shapes))
            if shapes:
                self.ov.draw(shapes)
            return
        self.scene.want_pending = self.opt('advisor') == 'test' or bool(self.opt('advisor_both')) or self.rec.active
        fr = self.scene.read()
        if not fr:
            self.ov.show(False)
            return
        self.ov.show(True)
        self.boss_name = next((e['name'] for e in fr['enemies'] if e.get('boss')), None)
        self.scene.stage = ctx['stage']
        st = B.stats(self.cat, ids, ctx)
        # temporary game multipliers (Player.ReloadSpeed / Regen): Epiphany (altar statue) and the boss fight
        try:
            self.mult = self.game_multipliers(st_)
        except Exception:
            self.mult = (1.0, 1.0, 0.0, 1.0)
        rate_m, regen_m, epi_left, epi_m = self.mult
        if rate_m != 1.0 or regen_m != 1.0:
            st = dict(st, rate=st['rate'] * rate_m, regen=st['regen'] * regen_m)
        hp_now = st_.get('hp') or st['hp']
        bossinfo, bossdbg = self.read_boss()
        immune = immunities(st['S'])
        if bossinfo:
            bossinfo['immune'] = immune
        danger = boss_lanes(bossinfo, px=fr['player'][0]) if bossinfo else None
        self.last_px = fr['player'][0]
        if bossinfo:
            try:
                self.learn_boss_damage(bossinfo, fr['player'][0], st_.get('hp') or 0)
            except Exception:
                pass
        gate, gate_rows, _ = self.gate_advice(fr, ids, ctx, st_.get('segment') or 0)
        # value of each enemy: gold (OpponentConfig.moneyGiven), marks, gems of priests
        mode = SIM.LANE_MODES.get(self.opt('lane_mode'), SIM.LANE_MODES['balanced'])
        weights = self.opts.get('enemy_w') or {}
        for e in fr['enemies']:
            if e['name'] in SPECIAL:
                e['value'] = SPECIAL[e['name']][2]
            elif e.get('item'):
                e['value'] = self.priest_value(ids, ctx, e['item'])
            else:
                e['value'] = KILL_VALUE.get(e['name'], 0.15)   # ordinary enemies: key targets decide
            # the player's own priorities: the advisor mode and the Enemies tab (percent per enemy)
            e['value'] *= mode.get(SIM.kind_of(e['name']), 1.0) * weights.get(e['name'], 100) / 100.0
        # "hit the boss from here": damage on the boss itself is worth something (not on Bernard's crosses)
        boss_dps = bool(bossinfo) and self.opt('bossdps')
        for e in fr['enemies']:
            e['urgent'] = SIM.URGENT.get(e['name'])
            if boss_dps and e['boss'] and not e['name'].endswith('Cross'):
                e['dv'] = SIM.BOSS_DMG_W / max(e.get('maxhp') or e['hp'], 1.0)
            else:
                e.pop('dv', None)
        hazards = merge_hazards(fr.get('hazards') or [], self.boss_hazards(fr, bossinfo, danger, hp_now, st['hp']))
        hazards = [h_ for h_ in hazards if not harmless(h_, immune)]
        spawns = self.predicted_spawns(fr, bossinfo, ctx['stage'])
        fr['spawns'] = spawns
        px, pz = fr['player'][0], fr['player'][2]
        # the hero's real damage in this fight (fire, lightning, aura... are not in the model): see SIM.DamageMeter
        if not hasattr(self, 'meter'):
            self.meter = SIM.DamageMeter()
        try:
            self.dmg_meter = self.meter.update(now, fr['enemies'], st, self.cat.settings, px, pz)
        except Exception:
            self.dmg_meter = (1.0, 0.0)
        st = SIM.with_meter(st, *self.dmg_meter)
        self.plan(fr['enemies'] + fr.get('spawns', []), hazards, st, hp_now, px, pz)
        best, res = self.sim_last
        alt = getattr(self, 'sim_alt', None)
        best = SIM.stabilize(self.hold, best, res, time.time())
        here = min(res, key=lambda r_: abs(r_['x'] - px))
        tx, self.burning = fire_guard(best, hazards, px, pz, lanes_only=not self.opt('between'))
        if abs(tx - best['x']) > 1e-6:
            best = dict(min(res, key=lambda r_: abs(r_['x'] - tx)), x=tx, back=None, route=None, chain=None)
            self.hold.update(x=tx, back=None, since=time.time(), t_back=None)   # do not drift back into it
        lanes = [min(res, key=lambda r_: abs(r_['x'] - lx)) for lx in LANES]
        # where the advice says to stand, for tools/dev/autopilot.py (an experiment outside the releases)
        side = None
        if gate is not None and gate_rows and gate_rows[0].get('value') is not None and gate['left'] != gate['right']:
            side = (-1 if gate_rows[0]['id'] == gate['left'] else 1, gate['pos'][2] - fr['player'][2])
        self.drive = dict(t=time.time(), x=best['x'], px=px, gate=side, boss=bool(bossinfo))
        guides = self.guide_shapes(fr, r[2], r[3])
        if self.detail:
            shapes = O.tag(self.level_shapes2(fr, best, here, lanes, hazards, st, hp_now, r[2], r[3]), 'advice')
        else:
            shapes = self.minimal_shapes(fr, best, here, hazards, st, hp_now, bossinfo, danger, r[2], r[3])
        shapes = guides + shapes                 # guides go underneath the advice
        if not bossinfo and self.opt('gates'):
            shapes += self.gate_shapes(fr, gate, gate_rows, r[2], r[3])
        if bossinfo and self.detail and self.opt('boss'):
            shapes += self.boss_shapes(fr, bossinfo, danger, r[2], r[3])
        self.last_fr = fr                       # for the Settings tab: the runes the panel shows right now
        if self.opt('nextrunes') and not self.placing:
            shapes += self.next_runes_shapes(fr, r[2], r[3])
        if self.rec.active:
            shapes.append(('text', 70, 20, _T('● REC  F8 = отметка'), RED, 10))
        self.ov.draw(shapes)
        lane_rows = [dict(loss=l.get('net', l['loss']), lethal=l['lethal']) for l in lanes]
        self.rec.frame(st_, fr, lane_rows, bossinfo, st, r,
                       extra=dict(boss_dbg=bossdbg, bl=fr['bl_stacks'], best_x=round(best['x'], 2),
                                  lethal_here=int(here['lethal']),
                                  hazards=[[h_['label'], round(h_['x0'], 1), round(h_['x1'], 1)] for h_ in hazards][:12],
                                  why=SIM.explain(best, here),
                                  fx=getattr(self.scene, 'fx_seen', None) or None,
                                  ids=ids, meter=[round(v, 2) for v in getattr(self, 'dmg_meter', (1.0, 0.0))],
                                  advisor=self.opt('advisor') or 'stable',
                                  alt_x=round(alt[0]['x'], 2) if alt else None,
                                  raw_x=round(self.sim_last[0]['x'], 2),     # before holding: compare with alt_x
                                  pend=[round(e.get('pend') or 0) for e in fr['enemies']]))

    def plan(self, enemies, hazards, st, hp_now, px, pz):
        """Where to stand. The simulation takes 0.3-1 s with hundreds of enemies, so it runs in a separate
        process: the overlay keeps drawing every frame and uses the newest finished plan."""
        now = time.time()
        if self.planner:                     # worker process: its answer arrives plan_ms later (at most 0.6 s)
            enemies, hazards = SIM.ahead_of_time(enemies, hazards, min(0.6, getattr(self, 'plan_ms', 0) / 1000.0))
        mode = SIM.LANE_MODES.get(self.opt('lane_mode'), SIM.LANE_MODES['balanced'])
        st = dict(st, hp_scale=mode['hp'])
        both = bool(self.opt('advisor_both')) or self.rec.active
        job = (enemies, hazards, st, self.cat.settings, hp_now, px, pz, mode['gold'], not self.opt('between'),
               self.opt('advisor') or 'stable', both)
        fut = self.plan_future
        if fut is not None and fut.done():
            try:
                self.sim_last, self.sim_alt = fut.result()
                self.plan_ms = (now - self.plan_sent) * 1000
            except Exception:
                # worker died: try a fresh one, and after repeated failures plan inline for good
                self.plan_fail = getattr(self, 'plan_fail', 0) + 1
                self.planner = None if self.plan_fail < 3 else False
            fut = self.plan_future = None
        if self.sim_last is None or self.planner is False:
            self.sim_last, self.sim_alt = SIM.choose_dual(*job)   # first frame, or no worker process available
            self.sim_t = now
            return
        if fut is None and now - self.sim_t >= 0.1:
            try:
                if self.planner is None:
                    import concurrent.futures as CF
                    import multiprocessing as MP
                    self.planner = CF.ProcessPoolExecutor(max_workers=1, mp_context=MP.get_context('spawn'))
                self.plan_future = self.planner.submit(SIM.choose_dual, *job)
                self.plan_sent = self.sim_t = now
            except Exception:
                self.planner = False

    def priest_value(self, ids, ctx, item):
        """A priest drops a gem: its value is what the gem adds to the build (gate valuation, whole run)."""
        key = (item, len(ids), ctx['stage'])
        if key not in self.priest_cache:
            rows = B.gate_choice(self.cat, ids, ctx, [item])
            v = rows[0].get('value') if rows else None
            self.priest_cache = {key: max(20.0, 20.0 + (v or 0) / 2.0)}    # priests: top priority
        return self.priest_cache[key]

    def boss_hazards(self, fr, info, danger, hp_now, hp_max=None):
        """Boss attacks for the simulation. They HURT but do not one-shot (taking a strike that leaves you alive
        beats running into a shield): damage = BOSS_HIT share of max HP."""
        if not info:
            return []
        pz, px = fr['player'][2], fr['player'][0]
        out = []
        stage = self.scene.stage if self.scene else 0
        for ev in all_boss_events(info, px):          # what the hero is immune to is dropped later (harmless)
            if ev.get('zone'):
                z = BS.ZONES[ev['zone']]
                dps = BS.zone_dps(ev['zone'], stage)
                if ev['zone'] == 'slothBlackHole':
                    dps = 0.1 * max(hp_max or 0, hp_now)      # no damage, but it pulls you: keep away a little
                for s in ev['lanes']:
                    out.append(dict(kind='zone', x0=LANES[s] - z['half'], x1=LANES[s] + z['half'],
                                    z0=pz - 2 if z['lane'] else pz - z['half'], z1=pz + 40 if z['lane'] else pz + z['half'],
                                    start=ev['at'], end=ev['at'] + ev['dur'], dps=dps, label=ev['name'],
                                    ability=ev['ability'], fx=ev['zone']))
                continue
            dmg = BS.strike_damage(ev['ability'], stage, self.boss_learned)
            for s in ev['lanes']:
                out.append(dict(kind='strike', x0=LANES[s] - 0.6, x1=LANES[s] + 0.6, z0=pz - 2, z1=pz + 2,
                                at=max(0.05, ev['at']), damage=dmg, label=ev['name'], ability=ev['ability']))
                if ev['ability'] == 'simonStrike':
                    # the floor under the blow burns 0.3 s after it lands, for 2.4 s (SimonStrikeCoroutine)
                    h = SIMON_FIRE['half']
                    st0 = max(0.0, ev['at'] + SIMON_FIRE_DELAY - BS.IMPACT['simonStrike'])
                    out.append(dict(kind='zone', x0=LANES[s] - h, x1=LANES[s] + h, z0=pz - h, z1=pz + h,
                                    start=st0, end=st0 + SIMON_FIRE['dur'], label=_T('огонь'), predicted=True,
                                    dps=SIMON_FIRE['dps'][min(max(0, stage), len(SIMON_FIRE['dps']) - 1)]))
        # Hugh's closing walls: everything outside their inner edges (and where the edges will be soon)
        for e in fr['enemies']:
            if e['name'] == 'Cluny Closing Wall' and abs(e['pos'][0]) > 0.5:
                edge = abs(e['pos'][0]) - WALL_HALF - 0.26          # 1 s ahead at 0.26 m/s
                sgn = 1 if e['pos'][0] > 0 else -1
                x0, x1 = (edge, 9.0) if sgn > 0 else (-9.0, -edge)
                out.append(dict(kind='zone', x0=x0, x1=x1, z0=pz - 2, z1=pz + 2, dps=max(hp_now, 1000), start=0,
                                label=_T('стена')))
        return out

    def game_multipliers(self, st_):
        """(fire-rate mult, regen mult, Epiphany seconds left, Epiphany mult) from the game code:
        Player.ReloadSpeed: x LevelConfig.epiphanyValues[0 before altar 2 / 1 after] while Player.epiphanyT > 0,
        x PlayerSettings.bossBonusFireRate (3.5) during a boss fight; Player.Regen: x bossBonusRegen (3)."""
        g = self.lv.g
        P = self.cat.settings
        rate_m = regen_m = 1.0
        epi_left, epi_m = 0.0, 1.0
        a = g.static('Player', 'epiphanyT')
        epi_t = g.f32(a) if a else 0.0
        if epi_t and 0 < epi_t < 60:
            if not getattr(self, 'epi_cfg', None):
                ls = g.q(g.static('R', 'ls'))
                g.learn(ls)
                arr = g.ptr(ls, 'LevelSettings', 'levels')
                data, n = g.array(arr)
                cfg = []
                for i in range(min(n, 16)):
                    lc = g.q(data + 8 * i)
                    if lc:
                        g.learn(lc)
                        vp = g.ptr(lc, 'LevelConfig', 'epiphanyValues')
                        d2, n2 = g.array(vp) if vp else (0, 0)
                        dur = g.num(lc, 'LevelConfig', 'epiphanyDuration', 'f') or 15.0
                        cfg.append(([g.f32(d2 + 4 * k) for k in range(n2)], dur))
                    else:
                        cfg.append(([], 15.0))
                sp = g.ptr(ls, 'LevelSettings', 'altarSegments')
                d3, n3 = g.array(sp) if sp else (0, 0)
                altars = [g.i32(d3 + 4 * k) for k in range(n3)]
                self.epi_cfg = (cfg, altars)
            cfg, altars = self.epi_cfg
            lvl = st_.get('level') or 0
            vals, dur = cfg[lvl] if 0 <= lvl < len(cfg) else ([7.0, 5.0], 15.0)
            seg = st_.get('segment') or 0
            idx = 0 if len(altars) < 2 or seg < altars[1] else 1
            if vals:
                epi_m = vals[min(idx, len(vals) - 1)]
            # Player.StartEpiphany: epiphanyT = epiphanyDuration / Acceleration, EpiphanyUpdate counts it down to 0
            epi_left = epi_t
            # the sim looks ~8 s ahead: weight the bonus by how much of that window it still covers
            rate_m *= 1.0 + (epi_m - 1.0) * min(1.0, epi_left / 4.0)
        if st_.get('boss'):
            rate_m *= P.get('bossBonusFireRate', 3.5)
            regen_m *= P.get('bossBonusRegen', 3.0)
        return rate_m, regen_m, epi_left, epi_m

    def learn_boss_damage(self, info, px, hp_now):
        """When HP drops right as a predicted strike lands on your lane, remember the real damage of that ability."""
        prev = getattr(self, 'boss_prev', None)
        self.boss_prev = (time.time(), hp_now, [(ev['ability'], ev['at'], ev['lanes']) for ev in boss_events(info, px)])
        if not prev:
            return
        t0, hp0, evs = prev
        drop = hp0 - hp_now
        if drop <= 0.03 * max(hp0, 1):
            return
        dt = time.time() - t0
        for ab, at, lanes in evs:
            if abs(at - dt) < 0.35 and lane_of(px) in lanes:
                self.boss_learned[BS.ability_key(ab)] = drop
                break

    def predicted_spawns(self, fr, info, stage):
        """Enemies the boss WILL spawn (spawn waves in the known pattern sequence): virtual enemies placed so that
        they reach you when the real ones will. Shields are two lanes wide (size 2: between slot and slot+1)."""
        if not info:
            return []
        boss = next((e for e in fr['enemies'] if e['boss'] and 'Wall' not in e['name']), None)
        if not boss:
            return []
        pz = fr['player'][2]
        z_sp = boss['pos'][2] + SPAWN_Z
        speeds = {}
        for e in fr['enemies']:
            if e['vz'] is not None and e['vz'] < -0.1 and not e['boss']:
                speeds.setdefault(e['name'], []).append(-e['vz'])
        waves = [(pat, -el) for pat, el, _ in info.get('runs') or []]
        waves += list(info.get('upcoming') or [])
        out = []
        for pat, start in waves:
            name = pat.get('opponent')
            if pat['ability'] != 'none' or not name or start > 6.0:
                continue
            tab = self.cat.enemies.get(name) or [400]
            hp = tab[min(stage, len(tab) - 1)]
            ex = self.scene.extra_by_name(name) if self.scene else (0.0, 1)
            size = ex[1] or 1
            obs = sorted(speeds.get(name, []))
            v = obs[len(obs) // 2] if obs else SPAWN_SPEED.get(name, 4.3 if size > 1 else 6.0)
            for i, s in enumerate(pat['slots']):
                if not 0 <= s < len(LANES):
                    continue
                x = (LANES[s] + LANES[min(s + 1, len(LANES) - 1)]) / 2 if size > 1 else LANES[s]
                for k in range(max(1, pat['launch'])):
                    t_sp = start + i * pat['dbs'] + k * pat['dls']
                    if t_sp < 0:
                        continue                          # already spawned: it is a real enemy now
                    out.append(dict(ptr=('spawn', name, i, k, round(start, 1)), name=name,
                                    pos=(x, 0, z_sp + (pat.get('z') or 0.0) + v * t_sp), hp=hp, maxhp=hp, slot=s, vz=-v, boss=False,
                                    cls='', money=0.0, size=size, item=None, troll=False, blocks=False,
                                    value=0.0, urgent=None, virtual=True, t_spawn=t_sp))
        return out

    def minimal_shapes(self, fr, best, here, hazards, st, hp_now, bossinfo, danger, w, h):
        """Calm overlay: one place to stand, key targets, hazards and (on bosses) only the real attacks."""
        P = self.projector(fr, w, h)
        out = []
        px, pz = fr['player'][0], fr['player'][2]
        # boss: the next strike as a filled zone with ONE big countdown, the one after as an outline,
        # and a single clear instruction at the player
        hot = {}
        boss_cmd = None
        events = boss_events(bossinfo, px) if bossinfo else []
        if bossinfo and self.opt('boss'):
            nxt_ev = events[0] if events else None
            after = events[1] if len(events) > 1 else None
            if nxt_ev:
                for s in nxt_ev['lanes']:
                    hot[s] = (nxt_ev['at'], nxt_ev['name'])
                col = RED if nxt_ev['at'] < 1.5 else YEL
                half = BS.ZONES[nxt_ev['zone']]['half'] if nxt_ev.get('zone') else 0.58
                for lo, hi in spans(nxt_ev['lanes']):
                    out += self.zone(P, LANES[lo] - half, LANES[hi] + half, pz - 0.6, pz + 9, col, fill=True)
                    c = P(((LANES[lo] + LANES[hi]) / 2, 0, pz + 3.5))
                    if c:
                        out.append(('text', c[0], c[1], '%.1f' % nxt_ev['at'], WHITE, 30))
                # the next strikes of the sequence: outlines with their own (smaller) timers
                for ev in events[1:3]:
                    if ev['at'] - nxt_ev['at'] > 2.5:
                        break
                    for lo, hi in spans(ev['lanes']):
                        out += self.zone(P, LANES[lo] - 0.58, LANES[hi] + 0.58, pz - 0.6, pz + 9, YEL, fill=False)
                        c = P(((LANES[lo] + LANES[hi]) / 2, 0, pz + 7.0))
                        if c:
                            out.append(('text', c[0], c[1], '%.1f' % ev['at'], YEL, 15))
                # header: the whole coming sequence, e.g. "БУЛАВА СЛЕВА 0.2 → по центру 0.7 → справа 1.5"
                head = '%s %.1f' % (nxt_ev['name'].upper(), nxt_ev['at'])
                prev_kind = nxt_ev['name'].split(' ')[0]
                for ev in events[1:3]:
                    if ev['at'] - nxt_ev['at'] > 3.0:
                        break
                    nm = ev['name']
                    if nm.split(' ')[0] == prev_kind and ' ' in nm:
                        nm = nm.split(' ', 1)[1]                 # "булава справа" -> "справа"
                    head += '  →  %s %.1f' % (nm, ev['at'])
                out.append(('text', w / 2, 70, head, col, 20))
            if not nxt_ev:
                hint = None
                for pat, start in bossinfo.get('upcoming') or []:
                    if start > 4.0:
                        break
                    if pat['ability'] == 'joanVomit' and 'zones' not in bossinfo.get('immune', ()):
                        hint = _T('рвота через %.1f с — лужи появятся на случайных линиях') % start
                    elif pat['ability'] == 'hughCloseWalls':
                        hint = _T('стены начнут сжиматься через %.1f с — держись ближе к центру') % start
                    if hint:
                        break
                if hint:
                    out.append(('text', w / 2, 70, hint, YEL, 16))
            # the ONE instruction comes from the simulation: it sees shields, spawns and strikes together
            # going INTO a lane that is struck before you can get there: say it is after that strike
            after_txt = ''
            if events and abs(best['x'] - px) > 0.35:
                travel = SIM.REACTION + abs(best['x'] - px) / max(st.get('speed', 4.0), 1.0)
                first = events[0]
                if lane_of(best['x']) in first['lanes'] and first['at'] < travel + 0.2:
                    after_txt = _T(' после удара')
            burning = getattr(self, 'burning', None)
            if burning and abs(best['x'] - px) > 0.05:
                arrow = '◀◀' if best['x'] < px else '▶▶'
                boss_cmd = (get_out_text(burning, 'boss') % (arrow, arrow), RED)
            elif burning:
                boss_cmd = (get_out_text(burning, 'stuck'), RED)
            elif here['lethal']:
                arrow = '◀◀' if best['x'] < px else '▶▶'
                boss_cmd = (_T('%s УЙДИ %s%s') % (arrow, _T('ВЛЕВО') if best['x'] < px else _T('ВПРАВО'), after_txt.upper()), RED)
            elif abs(best['x'] - px) > 0.35:
                arrow = '◀' if best['x'] < px else '▶'
                boss_cmd = (_T('%s сюда%s %s') % (arrow, after_txt, arrow), YEL)
            else:
                boss_cmd = (_T('✓ стой тут'), GREEN)
            # upcoming shields: outline where they will come out, with seconds
            shown = set()
            for sp in sorted(fr.get('spawns', []), key=lambda s: s['t_spawn']):
                big = sp['size'] > 1 or sp['hp'] - st['armor'] >= 0.25 * hp_now
                key = (sp['name'], round(sp['pos'][0], 1))
                if sp['t_spawn'] >= 3.0 or not big or key in shown:
                    continue
                shown.add(key)                               # one label per lane, the nearest in time
                half = SIM.ENEMY_HALF * sp['size']
                out += self.zone(P, sp['pos'][0] - half, sp['pos'][0] + half, pz + 6, pz + 9, '#c070ff', fill=False)
                c = P((sp['pos'][0], 0, pz + 7.5))
                if c:
                    out.append(('text', c[0], c[1], '%s %.1f' % (SPAWN_RU.get(sp['name'], sp['name']), sp['t_spawn']),
                                '#c070ff', 13))
            for e in fr['enemies']:                          # Hugh's closing walls: where their inner edge is
                if e['name'] == 'Cluny Closing Wall' and abs(e['pos'][0]) > 0.5:
                    edge = (abs(e['pos'][0]) - WALL_HALF) * (1 if e['pos'][0] > 0 else -1)
                    a_, b_ = P((edge, 0, pz - 0.5)), P((edge, 0, pz + 9))
                    if a_ and b_:
                        out.append(('line', a_[0], a_[1], b_[0], b_[1], RED, 4))
                        out.append(('text', b_[0], b_[1] - 14, _T('стена'), RED, 12))
        O.tag(out, 'boss')
        if boss_cmd and self.opt('advice'):
            out.append(('text', w / 2, h * 0.80, boss_cmd[0], boss_cmd[1], 24 if boss_cmd[1] == RED else 16, '@advice'))
        mult = getattr(self, 'mult', None)
        if mult and mult[2] > 0 and self.opt('epiphany'):
            out.append(('text', w / 2, 100, _T('ПРОЗРЕНИЕ: скорострельность ×%.1f ещё %.0f с') % (mult[3], mult[2]),
                        '#ffd84a', 15, '@epiphany'))
        # key targets only
        for e in (fr['enemies'] if self.opt('targets') else []):
            if not SIM.is_key(e) or e['boss']:
                continue
            x, y, z = e['pos']
            if z < pz - 0.5 or z > pz + 30:
                continue
            base, top = P((x, y, z)), P((x, y + 1.1, z))
            if not base or not top:
                continue
            ww = max(8, base[1] - top[1]) * 0.6
            if e['name'] in SPECIAL:
                tag, col, _ = SPECIAL[e['name']]
            else:
                tag, col = self.cat.name(e['item']) if e.get('item') else _T('жрец'), '#ffd84a'
            out.append(('rect', base[0] - ww, top[1] - 4, base[0] + ww, base[1] + 2, col, 2))
            out.append(('text', base[0], top[1] - 12, tag, col, 9))
        O.tag(out, 'targets')
        # hazards: outline only (fire on the floor; telegraphed strikes with seconds)
        for hz in (hazards if self.opt('hazards') else []):
            if hz.get('ability') or hz.get('label') == _T('стена'):
                continue                                         # boss attacks / walls are drawn above
            a, b = P((hz['x0'], 0, max(hz['z0'], pz - 1))), P((hz['x1'], 0, min(hz['z1'], pz + 20)))
            if a and b:
                col = '#ff7a00' if hz['kind'] == 'zone' else RED
                out.append(('rect', min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]), col,
                            4 if hz['kind'] == 'zone' and hz.get('start', 0) <= 0 else 2))
                if hz['kind'] != 'zone':
                    tag = '%.1f' % hz.get('at', 0)
                elif hz.get('start', 0) > 0.05:
                    tag = _T('%s через %.1f') % (hz['label'], hz['start'])
                else:
                    tag = hz['label']
                out.append(('text', (a[0] + b[0]) / 2, min(a[1], b[1]) - 8, tag, col, 11))
        # troll blast: only if key targets are inside
        for e in (fr['enemies'] if self.opt('hazards') else []):
            if e.get('troll'):
                x, z = e['pos'][0], e['pos'][2]
                if any(SIM.is_key(o) and (o['pos'][0] - x) ** 2 + (o['pos'][2] - z) ** 2 <= SIM.TROLL_RADIUS ** 2
                       for o in fr['enemies'] if o is not e):
                    out += self.circle(P, x, z, SIM.TROLL_RADIUS, YEL, 2)
        O.tag(out, 'hazards')
        # where to stand: one green marker (two for a "first here, then there" plan)
        if not self.opt('advice'):
            return out
        soon = {s for s, (at, _) in hot.items() if at < 2.5}
        if bossinfo:
            soon = set()                               # on the boss the marker follows the simulation
        if soon:
            my = lane_of(px)
            safe = [i for i in range(len(LANES)) if i not in soon]
            target_x = LANES[min(safe, key=lambda i: abs(i - my))] if safe else px
            label = None                            # the boss instruction at the bottom says it
        else:
            target_x, label = best['x'], None
        hot_lanes = soon
        if getattr(self, 'drive', None):
            self.drive['x'] = target_x               # boss: the lane that stays clear of the next strike
        a, b = P((target_x - 0.45, 0, pz - 0.2)), P((target_x + 0.45, 0, pz + 0.6))
        if a and b:
            out.append(('rect', min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]), GREEN, 4))
            if label:
                out.append(('text', (a[0] + b[0]) / 2, min(a[1], b[1]) - 16, label, GREEN, 16))
        alt = getattr(self, 'sim_alt', None)
        if alt and self.opt('advisor_both') and abs(alt[0]['x'] - target_x) > 0.3:
            c, d = P((alt[0]['x'] - 0.4, 0, pz - 0.15)), P((alt[0]['x'] + 0.4, 0, pz + 0.55))
            if c and d:                    # the other advisor's spot (test builds: compare the two)
                out.append(('rect', min(c[0], d[0]), min(c[1], d[1]), max(c[0], d[0]), max(c[1], d[1]), '#9a9aa4', 2))
                out.append(('text', (c[0] + d[0]) / 2, max(c[1], d[1]) + 12,
                            _T('стаб.') if self.opt('advisor') == 'test' else _T('тест'), '#9a9aa4', 9))
        if not hot and best.get('back'):
            nx = best['back'][1]
            c, d = P((nx - 0.45, 0, pz - 0.2)), P((nx + 0.45, 0, pz + 0.6))
            if c and d:
                out.append(('rect', min(c[0], d[0]), min(c[1], d[1]), max(c[0], d[0]), max(c[1], d[1]), GREEN, 1))
                out.append(('text', (c[0] + d[0]) / 2, max(c[1], d[1]) + 14, _T('потом'), GREEN, 10))
        # real danger only
        if getattr(self, 'burning', None) and not bossinfo:
            arrow = '▶▶' if target_x > px else '◀◀'
            out.append(('text', w / 2, h * 0.38, get_out_text(self.burning) % (arrow, arrow), RED, 26))
        elif here['lethal'] and abs(target_x - px) > 0.3 and not bossinfo:
            arrow = '▶▶' if target_x > px else '◀◀'
            out.append(('text', w / 2, h * 0.38, _T('%s  УЙДИ  %s') % (arrow, arrow), RED, 26))
        elif not hot and not bossinfo:
            why = SIM.explain(best, here) if abs(best['x'] - px) > 0.3 else ''
            if why and why != _T('чуть выгоднее'):
                out.append(('text', w / 2, h - 28, why[:60], WHITE, 11))
        return O.tag(out, 'advice')

    def level_shapes2(self, fr, best, here, lanes, hazards, st, hp_now, w, h):
        P = self.projector(fr, w, h)
        out = []
        px, pz = fr['player'][0], fr['player'][2]
        verdict = best['verdict']
        # body kills: decided from current HP, regen, what the chosen spot will cost and the next big hit
        budget_fn, budget, budget_why = SIM.tank_budget(hp_now, st, best, hazards)
        res_all = self.sim_last[1] if self.sim_last else []
        group = SIM.body_group(best, res_all, budget_fn, hp_now, px,
                               enemies_by_ptr={e['ptr']: e for e in fr['enemies']})
        key_ptrs = {e['ptr'] for e in fr['enemies'] if SIM.is_key(e)}
        if group and not set(group['ptrs']) & key_ptrs:
            group = None                                   # body groups only matter for key targets
        group_ptrs = (set(group['ptrs']) & key_ptrs) if group else set()
        for e in fr['enemies']:
            x, y, z = e['pos']
            if z < pz - 0.5 or z > pz + 40:
                continue
            base, top = P((x, y, z)), P((x, y + 1.1, z))
            if not base or not top:
                continue
            hh = max(8, base[1] - top[1])
            ww = hh * 0.6 * e.get('size', 1)
            v = verdict.get(e['ptr'])
            col, label = None, None
            if v and not e['boss']:
                if v[0] in ('kill', 'blast'):
                    col = GREEN if v[0] == 'kill' else YEL
                elif len(v) > 2 and v[2] > 3.0 or not SIM.is_key(e):
                    col, label = None, None                 # far ahead, or an ordinary enemy: no body hint
                elif v[1] < 1:
                    col, label = CYAN, _T('телом')              # armor eats the whole hit
                elif v[1] <= max(budget, 0.0):
                    col, label = CYAN, _T('телом −%d') % v[1]   # affordable now
                else:
                    col, label = RED, ('−%d' % v[1]) if v[1] < hp_now else _T('✖ смерть')
            elif e['ptr'] in group_ptrs and not e['boss']:
                col, label = CYAN, _T('забрать телом')
            if e['name'] in SPECIAL:
                tag, scol, _ = SPECIAL[e['name']]
                out.append(('rect', base[0] - ww, top[1] - 4, base[0] + ww, base[1] + 2, scol, 3))
                out.append(('text', base[0], top[1] - 14, tag, scol, 10))
            elif e.get('item'):
                name = self.cat.name(e['item'])
                out.append(('rect', base[0] - ww, top[1] - 4, base[0] + ww, base[1] + 2, '#ffd84a', 3))
                out.append(('text', base[0], top[1] - 14, _T('жрец: %s') % name, '#ffd84a', 10))
            elif col:
                out.append(('rect', base[0] - ww / 2, top[1], base[0] + ww / 2, base[1], col, 2))
            if label:
                out.append(('text', base[0], top[1] - 10, label, col, 10))
            if e.get('troll'):
                out += self.circle(P, x, z, SIM.TROLL_RADIUS, YEL, 2)
                n = sum(1 for o in fr['enemies'] if o is not e and
                        (o['pos'][0] - x) ** 2 + (o['pos'][2] - z) ** 2 <= SIM.TROLL_RADIUS ** 2)
                good = sum(1 for o in fr['enemies'] if o is not e and (o['name'] in SPECIAL or o.get('item')) and
                           (o['pos'][0] - x) ** 2 + (o['pos'][2] - z) ** 2 <= SIM.TROLL_RADIUS ** 2)
                out.append(('text', base[0], top[1] - 26, _T('взрыв: %d врагов%s') % (n, _T(', есть цели!') if good else ''),
                            YEL, 11))
        # hazards: fire on the floor, telegraphed strikes
        for hz in hazards:
            a, b = P((hz['x0'], 0, max(hz['z0'], pz - 1))), P((hz['x1'], 0, min(hz['z1'], pz + 25)))
            if a and b:
                col = '#ff7a00' if hz['kind'] == 'zone' else RED
                out.append(('rect', min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]), col, 3))
                tag = hz['label'] + ('' if hz['kind'] == 'zone' else ' %.1f' % hz.get('at', 0))
                out.append(('text', (a[0] + b[0]) / 2, min(a[1], b[1]) - 10, tag, col, 11))
        # bloodlust radius (an enemy dying inside starts a stack)
        if st['S'].get('bloodlustReloadSpeedMultiplier', 0) > 0 or st['S'].get('bloodlustDuration', 0) > 0:
            rng = 3.2
            inside = sum(1 for o in fr['enemies'] if (o['pos'][0] - px) ** 2 + (o['pos'][2] - pz) ** 2 <= rng ** 2)
            out += self.circle(P, px, pz, rng, '#ff4d6d', 2)
            p = P((px - rng, 0, pz))
            if p:
                out.append(('text', p[0] - 10, p[1], _T('кровь: %d в круге · стаков %d') % (inside, fr['bl_stacks']),
                            '#ff4d6d', 10))
        # lane costs
        for ln, lx in zip(lanes, LANES):
            p = P((lx, 0, pz + 1.5))
            if not p:
                continue
            if ln['lethal']:
                txt, c = '✖', RED
            elif ln['loss'] <= 0.5:
                txt, c = '0', GREEN
            else:
                txt, c = '−%d' % ln['loss'], (YEL if ln['loss'] < hp_now * 0.5 else RED)
            out.append(('text', p[0], p[1], txt, c, 10))
        # detour plan: step aside, take the enemies there with the body, come back to keep shooting
        if best.get('back'):
            group = None
            ta, tb = P((best['x'] - 0.45, 0, pz)), P((best['x'] + 0.45, 0, pz + 0.8))
            ra, rb = P((best['back'][1] - 0.45, 0, pz)), P((best['back'][1] + 0.45, 0, pz + 0.8))
            if ta and tb:
                out.append(('rect', min(ta[0], tb[0]), min(ta[1], tb[1]), max(ta[0], tb[0]), max(ta[1], tb[1]), CYAN, 4))
                out.append(('text', (ta[0] + tb[0]) / 2, min(ta[1], tb[1]) - 14,
                            _T('1: сначала тут') if best.get('chain') or best.get('route2')
                            else _T('телом: %d') % best.get('bodies', 0), CYAN, 13))
            if ra and rb:
                out.append(('rect', min(ra[0], rb[0]), min(ra[1], rb[1]), max(ra[0], rb[0]), max(ra[1], rb[1]), GREEN, 2))
                out.append(('text', (ra[0] + rb[0]) / 2, max(ra[1], rb[1]) + 16,
                            (_T('2: потом сюда через %.1f с') if best.get('chain') or best.get('route2')
                             else _T('назад через %.1f с'))
                            % max(0.0, best['back'][0] - (time.time() - self.hold.get('since', time.time())))
                            if self.hold.get('back') else _T('2: потом сюда'), GREEN, 12))
        # best group to take with the body (one side, all of it)
        if group:
            ga, gb = P((group['x'] - 0.45, 0, pz)), P((group['x'] + 0.45, 0, pz + 0.8))
            if ga and gb:
                out.append(('rect', min(ga[0], gb[0]), min(ga[1], gb[1]), max(ga[0], gb[0]), max(ga[1], gb[1]), CYAN, 3))
                arrow = '▶' if group['x'] > px else '◀'
                out.append(('text', (ga[0] + gb[0]) / 2, max(ga[1], gb[1]) + 16,
                            _T('%s телом: %d шт, −%d ОЗ') % (arrow, group['n'], group['cost']), CYAN, 12))
        # advised spot + reason
        a, b = P((best['x'] - 0.45, 0, pz)), P((best['x'] + 0.45, 0, pz + 0.8))
        move = abs(best['x'] - px) > 0.3
        if best.get('back'):
            a = b = None                     # detour markers are drawn above
        if a and b:
            out.append(('rect', min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]),
                        GREEN, 4 if move else 2))
            if move:
                out.append(('text', (a[0] + b[0]) / 2, min(a[1], b[1]) - 14, _T('СТОП'), GREEN, 14))
        why = SIM.explain(best, here) if move else _T('стой тут')
        if getattr(self, 'burning', None):
            arrow = '▶▶' if best['x'] > px else '◀◀'
            why = get_out_text(self.burning, 'why')
            out.append(('text', w / 2, h * 0.36, get_out_text(self.burning) % (arrow, arrow), RED, 22))
        elif here['lethal']:
            arrow = '▶▶' if best['x'] > px else '◀◀'
            out.append(('text', w / 2, h * 0.36, _T('⚠ ЗДЕСЬ СМЕРТЬ (%s)') % ('; '.join(
                '%s' % ev[0] for ev in here['events'][:3]) or _T('урон')), RED, 22))
            out.append(('text', w / 2, h * 0.36 + 38, _T('%s  к зелёной рамке  %s') % (arrow, arrow), RED, 22))
        elif move:
            arrow = '▶' if best['x'] > px else '◀'
            out.append(('text', w / 2, h * 0.42, _T('%s сюда: %s %s') % (arrow, why, arrow), YEL, 15))
        out.append(('text', w / 2, h - 30, _T('ОЗ %d · броня %d · урон/с %.0f%s · %s') % (
            hp_now, st['armor'], st['damage'] * st['rate'] * st['shots'],
            _T(' · кровь %d%%') % (st['bl_uptime'] * 100) if st['bl_uptime'] else '', why), WHITE, 11))
        out.append(('text', w / 2, h - 12, _T('на тело можно потратить: %s   (%s)') % (
            (_T('%d ОЗ') % budget) if budget > 0 else _T('нельзя'), budget_why), CYAN if budget > 0 else RED, 9))
        return out

    def read_boss(self):
        """BossSpawner = MainManager.currentBossImpSpawner, or OpponentBehavior_Boss.impSpawner as a fallback."""
        g = self.lv.g
        if not self.state.get('boss'):
            return None, None
        mm = self.lv.singleton('MainManager')
        dbg = {}
        spawner = g.ptr(mm, 'MainManager', 'currentBossImpSpawner') if mm else 0
        dbg['mm_spawner'] = hex(spawner)
        if not spawner:
            boss = g.ptr(mm, 'MainManager', 'currentBoss') if mm else 0
            cls = g.learn(boss) if boss else None
            dbg['boss_cls'] = cls
            if cls and cls.startswith('OpponentBehavior_Boss'):
                spawner = g.ptr(boss, 'OpponentBehavior_Boss', 'impSpawner')
                dbg['boss_spawner'] = hex(spawner)
        if not spawner:
            return None, dbg
        dbg['spawner_cls'] = g.learn(spawner)
        info = self.boss.read(spawner, px=getattr(self, 'last_px', None))
        if info is None:
            cfg = g.ptr(spawner, 'BossSpawner', 'patternConfig')
            dbg['cfg'] = hex(cfg)
            dbg['cfg_cls'] = g.learn(cfg) if cfg else None
        else:
            dbg['ok'] = True
        return info, dbg

    # ---------------------------------------------------------------- gates
    def gate_advice(self, fr, ids, ctx, seg):
        pz = fr['player'][2]
        ahead = [x for x in fr['gates'] if x['pos'] and x['pos'][2] > pz and x['left'] and x['right']]
        if not ahead:
            return None, None, None
        ahead.sort(key=lambda x: x['pos'][2])
        gate = ahead[0]
        nxt = [ahead[1]['left'], ahead[1]['right']] if len(ahead) > 1 else None
        key = (gate['left'], gate['right'], tuple(nxt or ()), tuple(sorted(Counter(ids).items())), ctx['stage'],
               tuple(B.rune_order(self.cat) or ()))
        if key not in self.gate_cache:
            self.gate_cache = {key: B.gate_choice(self.cat, ids, ctx, [gate['left'], gate['right']], segment=seg,
                                                  next_options=nxt)}
        rows = self.gate_cache[key]
        best = rows[0]['id'] if rows and rows[0].get('value') is not None else None
        bonus = {}
        if best and gate['left'] != gate['right'] and gate['pos'][2] - pz < 14:
            lanes = (0, 1, 2) if best == gate['left'] else (3, 4, 5)
            for li in lanes:
                bonus[li] = 3.0                      # pull the lane choice toward the better half of the gate
        return gate, rows, bonus

    # ---------------------------------------------------------------- drawing: level
    def guide_shapes(self, fr, w, h):
        """Lane markings on the floor with the player's lane lit, and rays to the key targets."""
        out = []
        if not (self.show_lanes or self.show_rays):
            return out
        P = self.projector(fr, w, h)
        px, py, pz = fr['player']
        me = lane_of(px)
        if self.show_lanes:
            half = (LANES[1] - LANES[0]) / 2
            edges = [LANES[0] - half] + [(a + b) / 2 for a, b in zip(LANES, LANES[1:])] + [LANES[-1] + half]
            z0, z1 = pz - 1.0, pz + 30.0
            # the player's lane: translucent strip
            out += self.zone(P, edges[me], edges[me + 1], z0, z1, LANE_ME, fill=True)
            for i, x in enumerate(edges):
                a, b = P((x, 0, z0)), P((x, 0, z1))
                if a and b:
                    outer = i in (0, len(edges) - 1)
                    out.append(('line', a[0], a[1], b[0], b[1], LANE_EDGE, 2 if outer else 1))
            for i, x in enumerate(LANES):
                c = P((x, 0, pz + 3.0))
                if c:
                    out.append(('text', c[0], c[1], str(i + 1), CYAN if i == me else LANE_NUM, 14 if i == me else 11))
            # "you are here": a ring at the player's feet
            out += self.circle(P, px, pz, 0.45, CYAN, 3)
            O.tag(out, 'lanes')
        if self.show_rays:
            src = P((px, 0.3, pz))
            if src:
                for e in fr['enemies']:
                    if e.get('boss') or not (e['name'] in SPECIAL or e.get('item')):
                        continue
                    x, y, z = e['pos']
                    if z < pz - 0.5 or z > pz + 40:
                        continue
                    dst = P((x, y + 0.5, z))
                    if not dst:
                        continue
                    col = SPECIAL[e['name']][1] if e['name'] in SPECIAL else '#ffd84a'
                    out.append(('line', src[0], src[1], dst[0], dst[1], col, 2))
                    ln = lane_of(x)
                    tag = _T('линия %d · %.0f м') % (ln + 1, z - pz) if ln != me else _T('ваша линия · %.0f м') % (z - pz)
                    out.append(('text', dst[0], dst[1] + 14, tag, col, 9))
        return O.tag(out, 'rays')

    def projector(self, fr, w, h):
        cpos, crot = fr['cam']
        return lambda p: U.project(cpos, crot, fr['fov'], w, h, p)

    def level_shapes(self, fr, lanes, st, hp_now, w, h):
        P = self.projector(fr, w, h)
        out = []
        my = lane_of(fr['player'][0])
        verdict = lanes[my]['verdict']
        pz, px = fr['player'][2], fr['player'][0]
        for e in fr['enemies']:
            x, y, z = e['pos']
            if z < pz - 0.5 or z > pz + 40:
                continue
            base, top = P((x, y, z)), P((x, y + 1.1, z))
            if not base or not top:
                continue
            hh = max(8, base[1] - top[1])
            ww = hh * 0.6
            v = verdict.get(e['ptr'])
            col, label = DIM, None
            if lane_of(x) == my and v and not e['boss']:
                if v[0] == 'kill':
                    col = GREEN
                else:
                    col, label = RED, ('−%d' % v[1]) if v[1] < hp_now else _T('✖ смерть')
            if e['name'] in SPECIAL:
                tag, col, _ = SPECIAL[e['name']]
                out.append(('rect', base[0] - ww, top[1] - 4, base[0] + ww, base[1] + 2, col, 3))
                out.append(('text', base[0], top[1] - 14, tag, col, 10))
                pp = P(fr['player'])
                if pp:
                    out.append(('line', pp[0], pp[1], base[0], base[1], col, 1))
            elif col != DIM:
                out.append(('rect', base[0] - ww / 2, top[1], base[0] + ww / 2, base[1], col, 2))
            if label:
                out.append(('text', base[0], top[1] - 10, label, RED, 10))
            if e['name'].startswith('Troll'):
                out += self.circle(P, x, z, TROLL_RADIUS, YEL, 2)
                n = sum(1 for o in fr['enemies'] if o is not e and
                        (o['pos'][0] - x) ** 2 + (o['pos'][2] - z) ** 2 <= TROLL_RADIUS ** 2)
                out.append(('text', base[0], top[1] - 26, _T('взрыв: %d врагов') % n, YEL, 11))
        # bloodlust radius around the player (an enemy dying inside starts a stack)
        if st['S'].get('bloodlustReloadSpeedMultiplier', 0) > 0 or st['S'].get('bloodlustDuration', 0) > 0:
            rng = 3.2
            inside = sum(1 for o in fr['enemies'] if (o['pos'][0] - px) ** 2 + (o['pos'][2] - pz) ** 2 <= rng ** 2)
            out += self.circle(P, px, pz, rng, '#ff4d6d', 2)
            p = P((px - rng, 0, pz))
            if p:
                out.append(('text', p[0] - 10, p[1], _T('кровь: %d в круге · стаков %d') % (inside, fr['bl_stacks']),
                            '#ff4d6d', 10))
        # lane costs and the advised lane
        best = max(lanes, key=lambda l: l['score'])
        for ln in lanes:
            p = P((ln['x'], 0, pz + 1.5))
            if not p:
                continue
            if ln['lethal']:
                txt, col = '✖', RED
            elif ln['loss'] <= 0.5:
                txt, col = '0', GREEN
            else:
                txt, col = '−%d' % ln['loss'], (YEL if ln['safe'] else RED)
            if ln is best:
                txt = '★ ' + txt
            out.append(('text', p[0], p[1], txt, col, 13 if ln is best else 10))
        cur = lanes[my]
        if cur['lethal'] or (best is not cur and best['score'] - cur['score'] > 4):
            out += self.move_hint(P, fr, cur, best, w, h)
        why = []
        if best['targets']:
            why.append(', '.join(SPECIAL[t][0] for t in sorted(set(best['targets']))))
        if best['bonus']:
            why.append(_T('ворота'))
        out.append(('text', w / 2, h - 30, _T('ОЗ %d · броня %d · урон/с %.0f%s · совет: дорожка %d%s') % (
            hp_now, st['armor'], st['damage'] * st['rate'] * st['shots'],
            _T(' · кровь %d%%') % (st['bl_uptime'] * 100) if st['bl_uptime'] else '', best['lane'] + 1,
            (' (' + '; '.join(why) + ')') if why else ''), WHITE, 11))
        return out

    def move_hint(self, P, fr, cur, best, w, h):
        out = []
        steps = best['lane'] - cur['lane']
        arrow = ('▶' * min(abs(steps), 3)) if steps > 0 else ('◀' * min(abs(steps), 3))
        if cur['lethal']:
            reason = _T('атака босса') if cur['boss'] else _T('потеряешь %d ОЗ') % cur['loss']
            out.append(('text', w / 2, h * 0.38, _T('⚠ СМЕРТЬ НА ЭТОЙ ДОРОЖКЕ (%s)') % reason, RED, 22))
            out.append(('text', w / 2, h * 0.38 + 40, '%s  %d %s  %s' % (
                arrow, abs(steps), _T('дорожку') if abs(steps) == 1 else _T('дорожки'), arrow), RED, 26))
        else:
            out.append(('text', w / 2, h * 0.42, _T('%s лучше дорожка %d %s') % (arrow, best['lane'] + 1, arrow), YEL, 16))
        # STOP marker on the target lane
        pz = fr['player'][2]
        a, b = P((best['x'] - 0.5, 0, pz)), P((best['x'] + 0.5, 0, pz + 0.8))
        if a and b:
            out.append(('rect', min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]), GREEN, 4))
            out.append(('text', (a[0] + b[0]) / 2, min(a[1], b[1]) - 14, _T('СТОП'), GREEN, 14))
        return out

    def zone(self, P, x0, x1, z0, z1, col, fill=True):
        """A floor area as a polygon: translucent fill (stipple) or outline only."""
        pts = [P((x0, 0, z0)), P((x1, 0, z0)), P((x1, 0, z1)), P((x0, 0, z1))]
        if not all(pts):
            return []
        flat = [c for p_ in pts for c in p_]
        return [('poly', flat, col if fill else '', col, 4 if fill else 3, 'gray25' if fill else '')]

    def circle(self, P, x, z, r, col, width):
        pts = [P((x + r * math.cos(a), 0, z + r * math.sin(a))) for a in [i * math.pi / 12 for i in range(25)]]
        pts = [p for p in pts if p]
        return [('line', a[0], a[1], b[0], b[1], col, width) for a, b in zip(pts, pts[1:])]

    def next_runes(self, fr):
        """The nearest gate ahead that offers runes (the game rolls them when the gate appears, ~85 m ahead):
        ([(id, name, icon)], distance in m) or (None, None)."""
        pz = fr['player'][2] if fr.get('player') else 0.0
        ahead = sorted((g_ for g_ in fr.get('gates') or [] if g_['pos'] and g_['pos'][2] > pz
                        and str(g_['left']).startswith('rune_') and str(g_['right']).startswith('rune_')),
                       key=lambda g_: g_['pos'][2])
        if not ahead:
            return None, None
        g_ = ahead[0]
        out = []
        for rid in dict.fromkeys((g_['left'], g_['right'])):
            it = self.cat.items.get(rid) or {}
            out.append((rid, self.cat.name(rid), RI.icon_path(rid, it.get('itemName', rid))))
        return out, int(g_['pos'][2] - pz)

    def next_runes_shapes(self, fr, w, h):
        runes, dist = self.next_runes(fr)
        if not runes:
            return []
        fx, fy = self.opts.get('nextrunes_pos') or NEXT_RUNES_POS
        scale = self.styles().get('nextrunes', (1.0, 1.0))[0]
        shapes, _, _ = next_runes_panel(runes, fx * w, fy * h, scale, dist)
        return O.tag(shapes, 'nextrunes')

    def gate_shapes(self, fr, gate, rows, w, h):
        if not gate or not rows:
            return []
        P = self.projector(fr, w, h)
        by_id = {r['id']: r for r in rows}
        best = rows[0]['id'] if rows[0].get('value') is not None else None
        out = []
        gz = gate['pos'][2]
        for iid, x in ((gate['left'], -1.75), (gate['right'], 1.75)):
            r = by_id.get(iid)
            p = P((x, 2.2, gz))
            if not r or not p:
                continue
            good = iid == best and gate['left'] != gate['right']
            txt = '%s%s %+.0f' % ('★ ' if good else '', r['name'], r.get('value') or 0)
            out.append(('text', p[0], p[1], txt, GREEN if good else DIM, 14 if good else 11))
            if good and r.get('stats'):
                out.append(('text', p[0], p[1] + 20, r['stats'][:60], GREEN, 9))
            if good and r.get('follow'):
                out.append(('text', p[0], p[1] + 36, _T('дальше лучше взять: %s') % r['follow'], GREEN, 9))
        return O.tag(out, 'gates')

    def boss_shapes(self, fr, info, danger, w, h):
        P = self.projector(fr, w, h)
        out = []
        pz = fr['player'][2]
        for s, (at, label) in (danger or {}).items():
            if not 0 <= s < len(LANES):
                continue
            x = LANES[s]
            col = RED if at < 1.5 else YEL
            a = P((x, 0, pz - 0.5))
            for dx in (-0.45, 0.45):          # two rails marking the lane
                a2, b2 = P((x + dx, 0, pz - 0.5)), P((x + dx, 0, pz + 10))
                if a2 and b2:
                    out.append(('line', a2[0], a2[1], b2[0], b2[1], col, 4))
            if a:
                out.append(('text', a[0], a[1] - 30, '%.1f' % at, col, 16))
        nxt = info['next']
        head = _T('Босс: %s через %.1f с') % (BS.describe(nxt), info['eta'])
        if not info['valid']:
            head += ' (?)'
        out.append(('text', w / 2, 70, head, YEL if info['eta'] > 1.5 else RED, 16))
        return O.tag(out, 'boss')

    # ---------------------------------------------------------------- catacombs
    def catacombs_shapes(self, ids, ctx, w, h):
        g = self.lv.g
        rc = self.state.get('rune_choice') or {}
        if self.state.get('state') == 'choosePermanentRune' and rc.get('items') and not rc.get('picked'):
            if not self.opt('runes'):
                return []
            opts = [B.norm_id(i) for i in rc['items'] if i]
            rows = B.choose(self.cat, ids, dict(ctx, stage=ctx['stage'] + 1), opts)   # it is for the NEXT floor
            out = [('text', w / 2, 120, _T('Постоянная руна на следующий этаж'), YEL, 16)]
            for i, r in enumerate(rows):
                out.append(('text', w / 2, 155 + i * 26, '%s%s%s  %+.0f   %s' % (
                    '★ ' if i == 0 else '', '№%d ' % r['my_rank'] if r.get('my_rank') else '', r['name'],
                    r['delta'] or 0, (r.get('stats') or '')[:60]),
                    GREEN if i == 0 else WHITE, 14 if i == 0 else 12))
            out += self.rune_picker_labels(rows, w, h)
            return O.tag(out, 'runes')
        cm = self.lv.singleton('CatacombsManager')
        if not cm:
            self.secrets, self.secret_scene = [], None
            return []
        out, y = [], 90
        cur = g.ptr(cm, 'CatacombsManager', 'currentInteractionManager')
        cls = g.learn(cur) if cur else None
        lines = []
        here_offers = None
        if cls == 'CatacombsInteractionManager_Shop':
            here_offers = [B.norm_id(g.mstr(g.ptr(c, 'ItemConfig', 'ItemId'))) for c in
                           g.list_ptrs(g.ptr(cur, 'CatacombsInteractionManager_Shop', 'currentOfferings')) if c
                           and (g.learn(c) or True)]
        def mark(lst, n0, group):              # lines of a section belong to its group (own size / opacity)
            for i in range(n0, len(lst)):
                if len(lst[i]) == 3:
                    lst[i] = lst[i] + (group,)
        if cls == 'CatacombsInteractionManager_Shop' and self.opt('shop'):
            offers = [B.norm_id(g.mstr(g.ptr(c, 'ItemConfig', 'ItemId'))) for c in
                      g.list_ptrs(g.ptr(cur, 'CatacombsInteractionManager_Shop', 'currentOfferings')) if c
                      and (g.learn(c) or True)]
            offers = [o for o in offers if o]
            if offers:
                rows = B.rank_shop(self.cat, ids, ctx, offers)
                lines.append((_T('Магазин: что брать'), YEL, 14))
                for i, r in enumerate(rows[:6]):
                    col = GREEN if i == 0 and r['affordable'] and r['delta'] > 0 else (WHITE if r['affordable'] else DIM)
                    lines.append(('%s%s  %d %s  %+.0f' % ('★ ' if col == GREEN else '', r['name'], r['price'],
                                                         _T('м') if r['currency'] == 'marks' else _T('з'), r['delta']), col, 12))
            need = g.num(cur, 'CatacombsInteractionManager_Shop', 'requirementCount') or 1
            gems = B.gem_to_give(self.cat, ids, ctx, amount=max(1, need))
            out += self.hud_gem_labels(gems, w, h, ids)
            out += self.shop_object_shapes(cur, ids, ctx, w, h, lines)
            if gems:
                lines.append((_T('Отдать камень (меньше всего потерь):'), YEL, 13))
                for i, r in enumerate(gems[:3]):
                    lines.append(('%s%s ×%d  −%.1f  (%s)' % ('★ ' if i == 0 else '', r['name'], r['have'], r['loss'],
                                                           r['stats'][:50]), GREEN if i == 0 else DIM, 11))
            O.tag(out, 'shop')
            mark(lines, 0, 'shop')
        elif cls == 'CatacombsInteractionManager_BanWall' and self.opt('runes'):
            out += self.banwall_shapes(cur, ids, ctx, w, h, lines)
            O.tag(out, 'runes')
            mark(lines, 0, 'runes')
        n0 = len(lines)
        try:
            self.map_state = self.read_map_state(ids, ctx, here_offers, cur)    # the helper's Map tab
        except Exception:
            pass
        if self.opt('route') or self.opt('story'):
            lines += self.route_lines(ids, ctx, here_offers, cur)
        if self.opt('story'):
            out += self.shelf_shapes(w, h)
        mark(lines, n0, 'route')
        n0 = len(lines)
        # treasures of the whole run are generated once (CatacombsManager.GenerateTreasures) and stored in the save
        by_city = {}
        for name, (kind, taken) in (self.treasure_data().items() if self.opt('secrets') else []):
            if name and kind and not taken:
                city = name.replace('CatacombsTreasureSpot_', '').rsplit('_', 1)[0]
                by_city.setdefault(city, []).append(TREASURE_RU.get(kind, str(kind)))
        if by_city:
            lines.append((_T('Клады забега (не забраны):'), YEL, 12))
            for city, items in sorted(by_city.items(), key=lambda kv: -len(kv[1]))[:8]:
                c = Counter(items)
                lines.append(('  %s: %s' % (city, ', '.join('%s×%d' % (k, v) if v > 1 else k for k, v in c.items())),
                              DIM, 10))
        mark(lines, n0, 'secrets')
        y = max(170, int(h * 0.27))                   # below the game's level / gold / dice HUD (scales with height)
        panel = []
        styles = self.styles()
        for text, col, size, group in lines:
            panel.append(('textl', 20, y, text, col, size, '@' + group))
            y += int(size * styles.get(group, (1.0, 1.0))[0]) + 10       # bigger text pushes the next line down
        if self.opt('secrets'):
            out += O.tag(self.secret_shapes(w, h), 'secrets')
        return panel + self.declutter(out, [self.text_box(t) for t in panel])

    def text_box(self, s):
        """Screen box (x0, y0, x1, y1) of a 'text' (centred) or 'textl' (left-aligned) shape."""
        import tkinter.font as tkfont
        fonts = self.__dict__.setdefault('_fonts', {})
        f = fonts.get(s[5])
        if f is None:
            f = fonts[s[5]] = tkfont.Font(root=self.root, family='Segoe UI', size=s[5], weight='bold')
        wd, ht = f.measure(s[3]), f.metrics('linespace')
        x0 = s[1] if s[0] == 'textl' else s[1] - wd / 2
        return (x0 - 2, s[2] - ht / 2, x0 + wd + 2, s[2] + ht / 2)

    def declutter(self, shapes, taken=()):
        """Move labels that would overlap other labels (or the side panel) up or down, with a thin line back to
        the object they belong to. Larger / starred labels keep their place first."""
        taken = list(taken)
        texts = [s for s in shapes if s[0] == 'text']
        rest = [s for s in shapes if s[0] != 'text']
        out = []

        def hits(b):
            return any(b[0] < o[2] and o[0] < b[2] and b[1] < o[3] and o[1] < b[3] for o in taken)
        for s in sorted(texts, key=lambda t: (-t[5], t[2])):
            box = self.text_box(s)
            ht = box[3] - box[1] + 2
            for k in (0, -1, 1, -2, 2, -3, 3, -4, 4, -5, -6):
                b = (box[0], box[1] + k * ht, box[2], box[3] + k * ht)
                if not hits(b):
                    break
            taken.append(b)
            if k:
                y = s[2] + k * ht
                ln = ('line', s[1], s[2], s[1], y + (ht / 2 if k < 0 else -ht / 2), s[4], 1)
                g = O.group_of(s)
                out.append(ln + ('@' + g,) if g else ln)
                s = (s[0], s[1], y) + tuple(s[3:])
            out.append(s)
        return rest + out

    def read_map_state(self, ids, ctx, here_offers, cur):
        """Where the player is in the catacombs and what is open: room (CatacombsManager.currentInteractionManager),
        keys from the save, all paths to an exit, the spend / save verdict. Kept for the helper's Map tab."""
        g = self.lv.g
        room = B.current_room(self.cat, HS.go_name(g, cur) if cur else None)
        keys = set()
        sf = g.q(g.static('Data', 'saveFile'))
        if sf:
            g.learn(sf)
            for f in ('obtainedUniqueObjects', 'usedUniqueObjects'):
                try:
                    keys |= set(g.list_i32(g.ptr(sf, 'SaveFile', f)) or [])
                except Exception:
                    pass
        plan = B.catacomb_plan(self.cat, ids, ctx, room, keys, here_offers) if room and sf else ([], None)
        played, scrolls = [], None
        gs = g.ptr(sf, 'SaveFile', 'currentGameSave') if sf else 0
        if gs:
            try:
                played = list(g.list_i32(g.ptr(gs, 'GameSave', 'playedLevels')) or [])
                scrolls = g.num(gs, 'GameSave', 'bossScrolls')
            except Exception:
                pass
        scrolls = scrolls if isinstance(scrolls, int) and 0 < scrolls < 100 else None
        story = B.story_lines(self.cat, room, played, keys, scrolls)
        return dict(room=room, keys=sorted(keys), lines=plan[0], verdict=plan[1], t=time.time(), story=story,
                    played=played,
                    stage=ctx.get('stage') or 0, ids=list(ids), ctx=dict(ctx))

    def route_lines(self, ids, ctx, here_offers, cur):
        """Catacomb route from the current room (map from the game files, keys from the save) and spend / save."""
        ms = getattr(self, 'map_state', None) or self.read_map_state(ids, ctx, here_offers, cur)
        room = ms['room']
        if not room:
            return [(_T('Маршрут: комната не определена'), DIM, 11)]
        paths, verdict = ms['lines'], ms['verdict']
        out = []
        if self.opt('story'):
            col = {'head': YEL, 'path': GREEN, 'locked': DIM, 'tip': CYAN, 'dim': DIM}
            out += [(txt, col.get(kind, WHITE), 12 if kind == 'head' else 11) for txt, kind in ms.get('story') or []]
        if not paths or not self.opt('route'):
            return out
        out.append((_T('Маршрут из %s:') % B.room_ru(self.cat, room), YEL, 12))
        for txt, open_ in paths:
            out.append(('  ' + txt, WHITE if open_ else DIM, 10))
        if verdict:
            out.append((verdict[0], GREEN if verdict[1] is None else CYAN, 11))
            if verdict[1] and verdict[1]['top']:
                out.append((_T('  там: ') + ', '.join('%s %+.0f' % (r['name'], r['delta']) for r in verdict[1]['top']),
                            CYAN, 10))
        return out

    def shelf_shapes(self, w, h):
        """Naples: after the story run, the scrolls go on the shelves (NaplesShelf). A label over the shelf."""
        ms = getattr(self, 'map_state', None) or {}
        if ms.get('room') != 'CatacombScene_Naples' or B.story_step(ms.get('played'))[0] != 'done':
            return []
        g = self.lv.g
        try:
            shelf = g.q(g.static('NaplesShelf', 'I'))
        except Exception:
            shelf = 0
        if not shelf:
            return []
        g.learn(shelf)
        out = self.obj_label(shelf, _T('▼ положите свитки на полки ▼'), CYAN, 16, w, h, dy=1.6)
        O.tag(out, 'route')
        return out

    def obj_label(self, obj, text, col, size, w, h, cam=None, dy=1.2):
        """Text above a world object (managed component) using the given or the catacomb camera."""
        nat = self.scene.nat
        if not nat.lay:
            nat.discover(obj)
        cam = cam or self.find_camera()
        if not cam:
            return []
        cw, fov = self.scene.camera(cam)
        pos = nat.position(obj) if cw else None
        s = U.project(cw[0], cw[1], fov, w, h, (pos[0], pos[1] + dy, pos[2])) if pos else None
        return [('text', s[0], s[1], text, col, size)] if s else []

    def obj_array(self, ptr):
        g = self.lv.g
        if not ptr:
            return []
        cls = g.learn(ptr) or ''
        if cls.startswith('List'):
            return g.list_ptrs(ptr)
        data, n = g.array(ptr)
        return [g.q(data + 8 * i) for i in range(min(n, 32))]

    def rune_picker_labels(self, rows, w, h):
        g = self.lv.g
        rc = self.lv.singleton('PermanentRuneChoiceManager')
        cm = self.lv.singleton('CameraMovement')
        cam = g.ptr(cm, 'CameraMovement', 'camera') if cm else 0
        if not rc or not cam:
            return []
        ids_ = [B.norm_id(i) for i in g.list_str(g.ptr(rc, 'PermanentRuneChoiceManager', 'itemIDs'))]
        pickers = self.obj_array(g.ptr(rc, 'PermanentRuneChoiceManager', 'pickerDisplays'))
        by = {r['id']: (i, r) for i, r in enumerate(rows)}
        out = []
        for iid, obj in zip(ids_, pickers):
            if not obj or iid not in by:
                continue
            i, r = by[iid]
            out += self.obj_label(obj, '%s%s %+.0f' % ('★ ' if i == 0 else '', r['name'], r['delta'] or 0),
                                  GREEN if i == 0 else WHITE, 14 if i == 0 else 11, w, h, cam=cam, dy=0.8)
        return out

    def hud_gem_labels(self, gems, w, h, ids=None):
        """Which gem to give, written under the gem counters in the top-right HUD. The HUD shows only the gems
        you have, right-aligned in the order holy, armor, regen, fire rate, damage (~65 px apart at 1920 wide):
        with a holy gem there are five and every counter moves one place left."""
        order = ['gem_holy', 'gem_armor', 'gem_regen', 'gem_reload', 'gem_damage']
        have = Counter(ids or [])
        shown = [g_ for g_ in order if have.get(g_, 0) > 0] if ids is not None else order[1:]
        sx, sy = w / 1920.0, h / 1017.0
        best = gems[0]['id'] if gems else None
        loss = {r['id']: r['loss'] for r in gems}
        out = []
        for k, gid in enumerate(reversed(shown)):
            if gid not in loss:
                continue
            x, y = w - (52 + 65.3 * k) * sx, 178 * sy
            good = gid == best
            out.append(('text', x, y, (_T('★ отдать') if good else '-%.1f' % loss[gid]), GREEN if good else DIM,
                        11 if good else 9))
        return out

    def shop_object_shapes(self, cur, ids, ctx, w, h, lines):
        """Labels on the shop offerings, the cups game and the hidden second shop (Turks deal)."""
        g = self.lv.g
        out = []
        disp = g.ptr(cur, 'CatacombsInteractionManager_Shop', 'shopDisplay')
        if disp:
            g.learn(disp)
            items = []
            for d in self.obj_array(g.ptr(disp, 'CatacombsShopDisplay', 'displays')):
                if not d:
                    continue
                dcls = g.learn(d) or 'ShopOfferingDisplay'       # per-city subclass, e.g. ShopOfferingDisplay_Rome
                cfg = g.ptr(d, dcls, 'currentItem')
                if cfg:
                    g.learn(cfg)
                    iid = B.norm_id(g.mstr(g.ptr(cfg, 'ItemConfig', 'ItemId')))
                    if iid:
                        items.append((d, iid))
            if items:
                rows = {r['id']: r for r in B.rank_shop(self.cat, ids, ctx, [i for _, i in items])}
                top = max(rows.values(), key=lambda r: (r['affordable'], r['per1000'] or -1e9))
                for d, iid in items:
                    r = rows.get(iid)
                    if not r:
                        continue
                    good = r is top and r['delta'] > 0
                    col = GREEN if good else (WHITE if r['affordable'] else DIM)
                    out += self.obj_label(d, '%s%+.0f  (%+.1f/1000)' % ('★ ' if good else '', r['delta'],
                                                                       r['per1000'] or 0), col, 13 if good else 10,
                                          w, h, dy=0.9)
        for deal in self.obj_array(g.ptr(cur, 'CatacombsInteractionManager_Shop', 'deals')):
            if not deal or not g.q(deal + 0x10):
                continue
            dc = g.learn(deal) or ''
            if dc == 'CatacombsDeal_Cups':
                cups = []
                for cup in self.obj_array(g.ptr(deal, dc, 'cups')):
                    if not cup:
                        continue
                    ccls = g.learn(cup) or 'CatacombsCup'
                    gid = g.num(cup, ccls, 'currentGemID')
                    cups.append((cup, gid))
                if cups:
                    gem_ids = {0: 'gem_damage', 1: 'gem_reload', 2: 'gem_regen', 3: 'gem_armor', 4: 'gem_holy'}
                    opts = sorted({gem_ids[gid] for _, gid in cups if gid in gem_ids})
                    val = {r['id']: r.get('value') or 0 for r in B.gate_choice(self.cat, ids, ctx, opts)} if opts else {}
                    best = max(val, key=val.get) if val else None
                    for cup, gid in cups:
                        gem = gem_ids.get(gid)
                        name = CUP_RU.get(gid, str(gid))
                        good = gem is not None and gem == best and len(val) > 1
                        txt = '%s%s %+.1f' % ('★ ' if good else '', name, val.get(gem, 0)) if gem else name
                        out += self.obj_label(cup, txt, GREEN if good else CYAN, 13 if good else 11, w, h, dy=0.6)
            elif dc == 'CatacombsDeal_Turks':
                dm = g.ptr(deal, dc, 'dealMaker')
                dmc = (g.learn(dm) or 'CatacombsDealMaker') if dm else None
                need = (g.num(dm, dmc, 'offerAmount') or 1) if dm else 1
                gem_idx = g.num(dm, dmc, 'gemID') if dm else None
                gems = ['gem_damage', 'gem_reload', 'gem_regen', 'gem_armor', 'gem_holy']
                gem = gems[gem_idx] if gem_idx is not None and 0 <= gem_idx < 5 else None
                cost = B.gem_to_give(self.cat, ids, ctx, amount=need, candidates=[gem]) if gem else []
                cost_v = cost[0]['loss'] if cost else None
                for disp_ in self.obj_array(g.ptr(deal, dc, 'itemDisplays')):
                    if not disp_:
                        continue
                    dic = g.learn(disp_) or 'DiegeticItemDisplay'
                    cfg = g.ptr(disp_, dic, 'itemConfig')
                    if not cfg:
                        continue
                    g.learn(cfg)
                    iid = B.norm_id(g.mstr(g.ptr(cfg, 'ItemConfig', 'ItemId')))
                    if not iid or iid not in self.cat.items:
                        continue
                    gain = B.gate_choice(self.cat, ids, ctx, [iid])[0].get('value') or 0
                    if cost_v is None:
                        txt, col = '%s %+.0f' % (self.cat.name(iid), gain), WHITE
                    elif gain > cost_v:
                        txt, col = _T('★ выгодно: %+.0f против -%.0f (%dx %s)') % (gain, cost_v, need,
                                                                             self.cat.name(gem)), GREEN
                    else:
                        txt, col = _T('не стоит: %+.0f против -%.0f') % (gain, cost_v), RED
                    out += self.obj_label(disp_, txt, col, 12, w, h, dy=0.8)
        return out

    def banwall_shapes(self, cur, ids, ctx, w, h, lines):
        """Ban/favor advice above each uncovered page: favor the best rune for the next floor, ban the weakest."""
        g = self.lv.g
        pk = g.ptr(cur, 'CatacombsInteractionManager_BanWall', 'pickers')
        if not pk:
            return []
        cls = g.learn(pk) or ''
        if cls.startswith('List'):
            pages = g.list_ptrs(pk)
        else:
            data, n = g.array(pk)
            pages = [g.q(data + 8 * i) for i in range(min(n, 32))]
        found = []
        for p in pages:
            if not p:
                continue
            pc = g.learn(p)
            cfg = g.ptr(p, pc, 'currentConfig') if pc else 0
            if cfg:
                g.learn(cfg)
                iid = B.norm_id(g.mstr(g.ptr(cfg, 'ItemConfig', 'ItemId')))
                if iid:
                    found.append((p, iid))
        if not found:
            return []
        # pool model (R.RandomItemIDsFromPool): banning a weak rune raises the chance of strong ones on gates
        sf = g.q(g.static('Data', 'saveFile'))
        unlocked = g.list_str(g.ptr(sf, 'SaveFile', 'unlockedItems')) if sf else []
        gs = g.ptr(sf, 'SaveFile', 'currentGameSave') if sf else 0
        banned = [B.norm_id(x) for x in g.list_str(g.ptr(gs, 'GameSave', 'bannedItems'))] if gs else []
        adv, base = B.ban_advice(self.cat, ids, ctx, unlocked, banned, candidates=[i for _, i in found])
        adv = {r['id']: r for r in adv}
        rows = {r['id']: r for r in B.rune_plan(self.cat, ids, ctx, pool=[i for _, i in found])}
        mine = B.rune_order(self.cat)
        if mine:            # the player's own order (Settings): favor their top rune here, ban their lowest
            rank = {iid: i for i, iid in enumerate(mine)}
            order = sorted(found, key=lambda f: (rank.get(f[1], len(rank)), -(rows[f[1]]['delta'] or 0)))
            ban = order[-1][1] if len(order) > 1 else None
        else:
            order = sorted(found, key=lambda f: -(rows[f[1]]['delta'] or 0))
            ban = max((i for _, i in found if i in adv), key=lambda i: adv[i]['ban_gain'], default=None)
            if ban and (adv[ban]['ban_gain'] <= 1 or ban == order[0][1]):
                ban = None
        verdict = {order[0][1]: (_T('★ ПРЕДПОЧЕСТЬ'), GREEN)}
        if ban:
            verdict[ban] = (_T('✖ ЗАПРЕТИТЬ'), RED)
        lines.append((_T('Руны на следующий этаж (пул: %d рун, ожидаемо лучшее на воротах %+.0f)') % (
            len(B.rune_pool(self.cat, [i for i in ids if B.item_kind(self.cat, i) != 'rune'], unlocked, banned)),
            base), YEL, 13))
        for _, iid in order:
            v = verdict.get(iid, (_T('оставить'), DIM))
            gain = adv.get(iid, {}).get('ban_gain')
            pos = '№%d ' % (mine.index(iid) + 1) if mine and iid in mine else ''
            lines.append(('%s  %s%s %+.0f%s' % (v[0], pos, rows[iid]['name'], rows[iid]['delta'] or 0,
                                              _T('  (запрет: %+.0f за этаж)') % gain if gain is not None else ''),
                          v[1], 12))
        # labels above the pages in the world
        out = []
        cam = self.find_camera()
        if cam:
            nat = self.scene.nat
            if not nat.lay:
                nat.discover(cam)
            cw, fov = self.scene.camera(cam)
            for p, iid in found:
                pos = nat.position(p) if cw else None
                s = U.project(cw[0], cw[1], fov, w, h, (pos[0], pos[1] + 1.0, pos[2])) if pos else None
                if s:
                    v = verdict.get(iid, (_T('оставить'), DIM))
                    out.append(('text', s[0], s[1], '%s %+.0f' % (v[0], rows[iid]['delta'] or 0), v[1], 14))
        return out

    def secret_shapes(self, w, h):
        """Secret objects in the catacombs, found by a one-time background heap scan per visit."""
        g = self.lv.g
        scene_key = self.lv.singleton('CatacombsManager')
        if scene_key != self.secret_scene and (self.secret_scan is None or not self.secret_scan.is_alive()):
            self.secret_scene = scene_key
            self.secret_scan = threading.Thread(target=self.scan_secrets, daemon=True)
            self.secret_scan.start()
        if not self.secrets:
            return [('text', 140, 60, _T('ищу секреты…') if self.secret_scan and self.secret_scan.is_alive() else '',
                     DIM, 10)]
        cam = self.find_camera()
        if not cam:
            return []
        nat = self.scene.nat
        if not nat.lay:
            nat.discover(cam)
        cw, fov = self.scene.camera(cam)
        if not cw:
            return []
        out = []
        # all catacomb rooms are loaded at once in the same place: keep objects under the current room's root
        cm = self.lv.singleton('CatacombsManager')
        cur = g.ptr(cm, 'CatacombsManager', 'currentInteractionManager') if cm else 0
        if cur and not nat.lay:
            nat.discover(cur)
        room_tr = nat.transform_of(cur) if cur else 0       # the room manager is the root of the room hierarchy
        for cls, col, obj in self.secrets:
            if not g.q(obj + 0x10):
                continue
            label = self.secret_label(cls, obj)
            if not label:
                continue
            tr = nat.transform_of(obj)
            if room_tr and not U.is_descendant(nat, tr, room_tr):
                continue
            pos = nat.position(obj)
            p = U.project(cw[0], cw[1], fov, w, h, pos) if pos else None
            if p and 0 <= p[0] <= w and 0 <= p[1] <= h:
                out.append(('circle', p[0], p[1], 14, col, 3))
                out.append(('text', p[0], p[1] - 24, label, col, 11))
        return out

    def secret_label(self, cls, obj):
        """What a secret object gives/does; None = hide it (already taken, open door)."""
        g = self.lv.g
        if cls == 'CatacombsTreasureSpot':
            name = HS.go_name(g, obj) or ''
            data = self.treasure_data().get(name)
            if data is None:
                return _T('клад: ?')
            kind, taken = data
            if taken or kind == 0:              # already collected or nothing inside
                return None
            req = g.mstr(g.ptr(obj, cls, 'requiredTrivia'))
            sf = g.q(g.static('Data', 'saveFile'))
            known = set(g.list_str(g.ptr(sf, 'SaveFile', 'unlockedTrivia'))) if sf else set()
            note = ''
            if req and req not in known:
                note = _T(' — сначала тайна %s') % req
            if kind == 5:                                   # TryObtain: holy gem only if you have a holy effect
                ids = [B.norm_id(i) for i in self.state.get('items') or [] if i]
                S = B.totals(self.cat, ids)
                if not any(k.startswith('holy') and v > 0 for k, v in S.items()):
                    note += _T(' — не дастся без священного эффекта')
            return _T('клад: %s%s') % (TREASURE_RU.get(kind, kind), note)
        if cls == 'CatacombsSecretTrivia':
            tid = g.mstr(g.ptr(obj, cls, 'triviaID')) or '?'
            items = [self.cat.name(i) for i, it in self.cat.items.items() if it['requiredTrivia'] == tid]
            return _T('тайна %s: %s') % (tid, (_T('открывает ') + ', '.join(items)) if items else _T('страница книги, кликни'))
        if cls == 'CatacombsUniqueObject':
            kind = g.num(obj, cls, 'objectName')
            used = self.state_save_ints('usedUniqueObjects') | self.state_save_ints('obtainedUniqueObjects')
            txt = UNIQUE_RU.get(kind, _T('предмет %s') % kind)
            return txt + (_T(' (уже взят)') if kind in used else '')
        if cls == 'CatacombsPathUnlocker':
            return None if g.num(obj, cls, 'open', 'b') else _T('рычаг: открывает проход')
        if cls == 'CatacombsDoor':
            if not g.num(obj, cls, 'locked', 'b'):
                return None
            need = g.num(obj, cls, 'requiredObject')
            return _T('заперто: нужен %s') % UNIQUE_RU.get(need, _T('предмет %s') % need).split(':')[0]
        return cls

    def treasure_data(self):
        """GameSave.treasureSpotData: spot GameObject name -> (treasure kind, obtained). Refreshed every 2 s."""
        now = time.time()
        if now - getattr(self, '_td_t', 0) > 2:
            g = self.lv.g
            sf = g.q(g.static('Data', 'saveFile'))
            gs = g.ptr(sf, 'SaveFile', 'currentGameSave') if sf else 0
            out = {}
            for p in g.list_ptrs(g.ptr(gs, 'GameSave', 'treasureSpotData')) if gs else []:
                c = g.learn(p)
                out[g.mstr(g.ptr(p, c, 'uniqueID'))] = (g.num(p, c, 'treasure'), bool(g.num(p, c, 'obtained', 'b')))
            self._td, self._td_t = out, now
        return self._td

    def state_save_ints(self, field):
        g = self.lv.g
        sf = g.q(g.static('Data', 'saveFile'))
        return set(g.list_i32(g.ptr(sf, 'SaveFile', field))) if sf else set()

    def scan_secrets(self):
        try:
            g = self.lv.g
            g.find_klasses_by_name(list(SECRET_CLASSES) + ['Camera'], full_scan=True, namespaces={'Camera': 'UnityEngine'})
            if 'Camera' in g.klasses:
                self.cameras = HS.live_components(g, [g.klasses['Camera']]).get(g.klasses['Camera'], [])
            ks = {g.klasses[n]: n for n in SECRET_CLASSES if n in g.klasses}
            res = HS.live_components(g, list(ks))
            found = []
            for k, objs in res.items():
                _, col = SECRET_CLASSES[ks[k]]
                for o in objs:
                    g.learn(o)
                    found.append((ks[k], col, o))
            self.secrets = found
        except Exception:
            self.secrets = []

    def find_camera(self):
        g = self.lv.g
        # the game camera is reachable directly (no heap scan needed): CameraMovement.camera
        cm = self.lv.singleton('CameraMovement')
        c = g.ptr(cm, 'CameraMovement', 'camera') if cm else 0
        n = g.q(c + 0x10) if c else 0
        if n and 10 < g.f32(n + CAM_FOV_OFF) < 120:
            return c
        for c in getattr(self, 'cameras', []):
            n = g.q(c + 0x10)
            if n and 10 < g.f32(n + CAM_FOV_OFF) < 120:
                return c
        return None


def main():
    root = tk.Tk()
    root.withdraw()
    Esp(root)
    root.mainloop()


if __name__ == '__main__':
    main()
