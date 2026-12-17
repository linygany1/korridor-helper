"""Fire on the floor: reading DamageZone / strikes from the game, and the advice never says 'stay' in fire.

Field values and timings come from the game code (DamageZone.UpdateFX / PlayerUpdate / InRange,
BossSpawner.SimonStrikeCoroutine) and from the live FX pools (FireGround_SmallSimon: size 1.3, 2.4 s,
dps per stage 750, 1500, 3000, ...).
"""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
os.environ.setdefault('KORRIDOR_LANG', 'ru')
import esp as E  # noqa: E402
import sim as SIM  # noqa: E402

PZ = 2.85
SIMON_DPS = [750.0, 1500.0, 3000.0, 4500.0, 6000.0, 7500.0, 1300.0, 1500.0]


class FakeGame:
    """Just enough of memreader.Game for esp.fx_hazards: objects are dicts of field -> value."""
    FIELDS = ['pool', 'data', 'fxName', 'count', 'telegraph', 'telegraphDuration', 't', 'bile', 'oil', 'plague',
              'size', 'actualSize', 'checkOnlyWidth', 'blackhole', 'damagePerSecondPerStage', 'damagePerStage',
              'strikeTime', 'strikeRange', 'length']

    def __init__(self):
        self.objs = {}
        self.klasses = {'FXPool': 1, 'FXConfig': 1}
        self.next = 0x1000

    def new(self, cls, **fields):
        a = self.next
        self.next += 0x1000
        self.objs[a] = dict(cls=cls, **fields)
        return a

    def fx(self, cls, name, pos, **fields):
        cfg = self.new('FXConfig', fxName=name)
        pool = self.new('FXPool', data=cfg)
        return self.new(cls, pool=pool, pos=pos, **fields)

    def floats(self, vals):
        return self.new('Single[]', vals=list(vals))

    # memreader API
    def q(self, a):
        return 1                                    # native object present
    def learn(self, a):
        return self.objs[a]['cls'] if a in self.objs else None
    def off(self, cls, name):
        return 8 * self.FIELDS.index(name)
    def _field(self, a):
        for base, o in self.objs.items():
            if base <= a < base + 0x1000:
                return o.get(self.FIELDS[(a - base) // 8])
        return None
    def u8(self, a):
        return int(bool(self._field(a)))
    def num(self, obj, cls, field, kind='i'):
        return self.objs[obj].get(field)
    def ptr(self, obj, cls, field):
        return self.objs.get(obj, {}).get(field) or 0
    def mstr(self, a):
        return a if isinstance(a, str) else None
    def array(self, a):
        return a + 0x20, len(self.objs[a]['vals'])
    def i32(self, a):
        return int(self.f32(a))
    def f32(self, a):
        for base, o in self.objs.items():
            if o['cls'] == 'Single[]' and base + 0x20 <= a < base + 0x20 + 4 * len(o['vals']):
                return o['vals'][(a - base - 0x20) // 4]
        return 0.0


class FakeNat:
    def __init__(self, g):
        self.g = g

    def position(self, f):
        return self.g.objs[f]['pos']


def simon_fire(g, x, left=2.0, stage=1):
    return g.fx('DamageZone', 'FireGround_SmallSimon', (x, 0.0, PZ), count=left, telegraph=0, actualSize=1.3,
                size=1.3, damagePerSecondPerStage=g.floats(SIMON_DPS))


class ReadZones(unittest.TestCase):
    def test_fire_zone(self):
        g = FakeGame()
        f = simon_fire(g, -0.58, left=1.7)
        hz = E.fx_hazards(g, FakeNat(g), [f], PZ, stage=1)
        self.assertEqual(len(hz), 1)
        z = hz[0]
        self.assertEqual(z['kind'], 'zone')
        self.assertAlmostEqual(z['x0'], -1.88, places=2)       # InRange: |dx| < actualSize
        self.assertAlmostEqual(z['z1'] - z['z0'], 2.6, places=2)
        self.assertEqual(z['dps'], 1500.0)                    # damagePerSecondPerStage[stage]
        self.assertEqual((z['start'], z['end']), (0.0, 1.7))  # burning now, FX.count seconds left

    def test_telegraph_and_harmless_zones(self):
        g = FakeGame()
        lane = g.fx('DamageZone', 'FireGround_Simon', (1.75, 0, 9.0), count=1.12, telegraph=1, telegraphDuration=0.75,
                    t=0.25, actualSize=1.15, checkOnlyWidth=1, damagePerSecondPerStage=g.floats(SIMON_DPS))
        bile = g.fx('DamageZone', 'BloodBile', (0, 0, PZ), count=10, bile=1, actualSize=3.4,
                    damagePerSecondPerStage=g.floats([]))
        oil = g.fx('DamageZone', 'OilGround', (0, 0, PZ), count=3, oil=1, actualSize=2.75,
                   damagePerSecondPerStage=g.floats([1.2] * 8))
        hz = E.fx_hazards(g, FakeNat(g), [lane, bile, oil], PZ, stage=0)
        self.assertEqual(len(hz), 1, 'bile and oil never hurt the player')
        z = hz[0]
        self.assertAlmostEqual(z['start'], 0.5)              # telegraphDuration - t: no damage before it
        self.assertAlmostEqual(z['end'], 0.5 + 1.12)
        self.assertLessEqual(z['z0'], PZ)                    # checkOnlyWidth: the whole lane length
        self.assertGreater(z['z1'], 30)

    def test_simon_blow_predicts_fire(self):
        g = FakeGame()
        blow = g.fx('FX_InstantAttack', 'InstantAttack_Simon', (0.0, 0.02, PZ), telegraphDuration=0.6, t=0.2,
                    size=2.05, length=3.0, damagePerStage=g.floats([400, 800, 1200]))
        hz = E.fx_hazards(g, FakeNat(g), [blow], PZ, stage=1)
        kinds = sorted(h['kind'] for h in hz)
        self.assertEqual(kinds, ['strike', 'zone'])
        fire = next(h for h in hz if h['kind'] == 'zone')
        self.assertAlmostEqual(fire['start'], 0.8)            # fire 1.0 s after the blow starts
        self.assertAlmostEqual(fire['end'], 0.8 + 2.4)
        self.assertEqual(fire['dps'], 1500)

    def test_reads_static_list(self):
        """Regression: FXManager.activeFXs is static. R.fx is FXSettings - reading it found nothing, ever."""
        asked = []

        class G(FakeGame):
            def klass(self, n):
                return 1 if n == 'FXManager' else None
            def static(self, cls, field):
                asked.append((cls, field))
                return 0x77
            def q(self, a):
                return 0x88 if a == 0x77 else 1
            def list_ptrs(self, a):
                return [self.f] if a == 0x88 else []
        g = G()
        g.f = simon_fire(g, 0.58)
        sc = E.Scene.__new__(E.Scene)
        sc.g, sc.nat, sc.fxcls, sc.stage = g, FakeNat(g), {}, 1
        hz = sc.read_hazards(PZ)
        self.assertIn(('FXManager', 'activeFXs'), asked)
        self.assertEqual(len(hz), 1)


class NoDoubleCount(unittest.TestCase):
    def test_model_strike_dropped_when_live(self):
        live = [dict(kind='strike', x0=-1.6, x1=0.4, z0=0, z1=4, at=0.42, damage=800)]
        model = [dict(kind='strike', x0=-1.18, x1=0.02, z0=0, z1=4, at=0.5, damage=700, ability='simonStrike'),
                 dict(kind='strike', x0=1.15, x1=2.35, z0=0, z1=4, at=2.5, damage=700, ability='simonStrike')]
        out = E.merge_hazards(live, model)
        self.assertEqual(len(out), 2)                         # the live one + the later modelled one
        self.assertIn(live[0], out)


def run_sim(hazards, px, hp=1200.0, stage=1):
    import builder as B
    cat = B.Catalog()
    st = B.stats(cat, [], dict(gold=0, marks=0, stage=stage, teeth=0))
    return SIM.choose_spot([], hazards, st, cat.settings, hp, px, PZ)


class Advice(unittest.TestCase):
    """The complaint: on Simon's fight the helper said 'stay here' while the hero stood in fire and died."""

    def setUp(self):
        g = FakeGame()
        self.px = -0.58
        self.hz = E.fx_hazards(g, FakeNat(g), [simon_fire(g, self.px, left=2.0)], PZ, stage=1)

    def test_simulation_leaves_the_fire(self):
        best, res = run_sim(self.hz, self.px)
        self.assertIsNone(E.zone_at(self.hz, best['x'], PZ, 0.0, 2.0), 'advised spot is in the fire')

    def test_guard_overrides_a_stale_plan(self):
        # the plan comes from a worker process and can be older than the fire: the guard must still move you
        stale = dict(x=self.px, back=None)
        tx, burning = E.fire_guard(stale, self.hz, self.px, PZ)
        self.assertIsNotNone(burning)
        self.assertIsNone(E.zone_at(self.hz, tx, PZ, 0.0, 3.0))
        self.assertGreaterEqual(abs(tx - self.px), 1.3)

    def test_overlay_never_says_stay_in_fire(self):
        esp = E.Esp.__new__(E.Esp)
        esp.opts = dict(E.DEFAULT_OPTS)
        esp.cat = None
        esp.mult = None
        esp.burning = E.zone_at(self.hz, self.px, PZ, 0.0, 0.5)
        fr = dict(player=[self.px, 0.0, PZ], cam=[[0.0, 6.7, -2.55], [0.27564, 0.0, 0.0, 0.96126]], fov=60.0,
                  enemies=[], spawns=[])
        here = dict(x=self.px, lethal=False, events=[], loss=0, net=0, value=0, gold=0)
        tx, _ = E.fire_guard(dict(x=self.px), self.hz, self.px, PZ)
        best = dict(here, x=tx)
        boss = dict(upcoming=[], runs=[], next=None)
        for bossinfo in (boss, None):
            shapes = esp.minimal_shapes(fr, best, here, self.hz, dict(speed=4.0, armor=0), 1200, bossinfo, None,
                                        1920, 1080)
            texts = [s[3] for s in shapes if s[0] == 'text']
            self.assertFalse(any('стой тут' in t for t in texts), texts)
            self.assertTrue(any('УЙДИ ИЗ ОГНЯ' in t for t in texts), texts)
            # the green marker is outside the fire
            self.assertIsNone(E.zone_at(self.hz, tx, PZ, 0.0, 2.0))

    def test_quiet_when_no_fire(self):
        tx, burning = E.fire_guard(dict(x=0.58), [], 0.58, PZ)
        self.assertEqual((tx, burning), (0.58, None))


if __name__ == '__main__':
    unittest.main()
