"""Where to stand: model pieces checked against the game code and the recordings (no game data needed).

- execute (Lead Nail): OpponentHealth.ExtraDamageEffect kills an enemy at HP <= execute% of max HP;
- whole bullets: an enemy soaks up the last bullet in full, but its touch costs only its real HP left;
- DamageMeter: the hero's real damage in the fight against what the model's guns would deal;
- lane hoppers (OpponentMovement_Swarm): weighted copies on the side lanes, expected contact cost;
- two-step routes and the plan-lag correction.
"""
import math
import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import sim as SIM  # noqa: E402

P = dict(baseBulletSize=0.48, baseSideCannonSpread=66.0, baseSideCannonMultiplier=0.5, minCannonSpread=-3.0,
         baseHPPerMark=10)
PZ = 2.85


def stats(damage=10, rate=5.0, shots=1, armor=0, hp=1000, **S):
    return dict(damage=damage, rate=rate, shots=shots, armor=armor, hp=hp, regen=0.0, speed=4.0, S=dict(S))


def enemy(ptr, x, z, hp, name='Imp', maxhp=None, vz=-4.0, **kw):
    return dict(dict(ptr=ptr, name=name, pos=(x, 0.0, z), hp=hp, maxhp=maxhp or hp, vz=vz, boss=False,
                     value=1.0, size=1), **kw)


def both(*a, **kw):
    """The pure-Python and the numpy simulation must agree."""
    r1 = SIM.simulate_py(*a, **kw)
    r2 = SIM.simulate_np(*a, **kw)
    return r1, r2


class Execute(unittest.TestCase):
    def test_executed_enemy_never_touches(self):
        # 150 of 1000 HP left, execute 20%: it dies at the first hit instead of walking into you
        st = stats(damage=1, rate=5.0, execute=20)
        for r in both([enemy(1, 0.0, PZ + 4, 150, maxhp=1000)], [], st, P, 500, 0.0, PZ, 0.0, horizon=3):
            self.assertEqual(r['loss'], 0)
            self.assertEqual(r['verdict'][1][0], 'kill')

    def test_no_execute_it_touches(self):
        st = stats(damage=1, rate=5.0)
        for r in both([enemy(1, 0.0, PZ + 4, 150, maxhp=1000)], [], st, P, 500, 0.0, PZ, 0.0, horizon=3):
            self.assertEqual(r['verdict'][1][0], 'body')


class WholeBullets(unittest.TestCase):
    def test_bullet_hp(self):
        self.assertEqual(SIM.bullet_hp(22, dict(damage=59)), 59)
        self.assertEqual(SIM.bullet_hp(118, dict(damage=59)), 118)
        self.assertEqual(SIM.bullet_hp(119, dict(damage=59)), 177)

    def test_overkill_slows_kills(self):
        # 10 imps of 22 HP in one lane, 59 damage x 2 shots/s: one imp per bullet, not 5.4 imps per second
        st = stats(damage=59, rate=2.0)
        imps = [enemy(i, 0.0, PZ + 6 + 0.5 * i, 22, vz=-0.5) for i in range(10)]
        for r in both(imps, [], st, P, 500, 0.0, PZ, 0.0, horizon=2):
            self.assertLessEqual(r['kills'], 4.5)

    def test_touch_costs_real_hp(self):
        st = stats(damage=59, rate=0.0, armor=5)          # not shooting: it walks in with all 22 HP
        for r in both([enemy(1, 0.0, PZ + 3, 22)], [], st, P, 500, 0.0, PZ, 0.0, horizon=2):
            self.assertAlmostEqual(r['loss'], 17.0)


class Meter(unittest.TestCase):
    def frames(self, meter, st, lost_per_s, off_lost_per_s=0.0, secs=3.0):
        hp, hp_off, t = 5000.0, 5000.0, 100.0
        out = None
        while t < 100.0 + secs:
            en = [enemy(1, 0.0, 12.0, hp), enemy(2, 2.92, 12.0, hp_off)]
            out = meter.update(t, en, st, P, 0.0, PZ)
            hp -= lost_per_s * 0.1
            hp_off -= off_lost_per_s * 0.1
            t += 0.1
        return out

    def test_scale_follows_real_damage(self):
        st = stats(damage=10, rate=5.0)                    # the model's gun: 50 dps
        scale, ambient = self.frames(SIM.DamageMeter(), st, lost_per_s=100.0)
        self.assertAlmostEqual(scale, 2.0, delta=0.15)
        self.assertEqual(ambient, 0.0)

    def test_damage_beside_the_line_of_fire(self):
        st = stats(damage=10, rate=5.0)
        scale, ambient = self.frames(SIM.DamageMeter(), st, lost_per_s=50.0, off_lost_per_s=30.0)
        self.assertAlmostEqual(scale, 1.0, delta=0.1)
        self.assertAlmostEqual(ambient, 30.0, delta=3.0)

    def test_neutral_without_shooting(self):
        self.assertEqual(SIM.DamageMeter().values(stats()), (1.0, 0.0))

    def test_scale_speeds_kills(self):
        st = stats(damage=10, rate=5.0)
        e = [enemy(1, 0.0, PZ + 8, 200)]
        slow = SIM.simulate_py(e, [], st, P, 1000, 0.0, PZ, 0.0, horizon=3)
        fast = SIM.simulate_py(e, [], SIM.with_meter(st, 3.0, 0.0), P, 1000, 0.0, PZ, 0.0, horizon=3)
        self.assertEqual(slow['verdict'][1][0], 'body')
        self.assertEqual(fast['verdict'][1][0], 'kill')


class Hoppers(unittest.TestCase):
    def test_far_swarm_imp_splits(self):
        out = SIM.expand_hoppers([enemy(7, -0.58, PZ + 10, 50, name='Imp_Swarm')], PZ)
        self.assertEqual(len(out), 3)
        self.assertAlmostEqual(sum(e['w'] for e in out), 1.0)
        p = 1 - math.exp(-SIM.HOP_RATE['Imp_Swarm'] * SIM.HOP_WINDOW)
        self.assertAlmostEqual(out[0]['w'], 1 - p)
        self.assertEqual(sorted(round(e['pos'][0], 2) for e in out), [-1.75, -0.58, 0.58])
        self.assertEqual(out[0]['ptr'], 7)                 # the real one keeps its id (the overlay draws by it)

    def test_edge_lane_hops_inward_only(self):
        out = SIM.expand_hoppers([enemy(7, 2.92, PZ + 10, 50, name='Imp_Swarm')], PZ)
        self.assertEqual(sorted(round(e['pos'][0], 2) for e in out), [1.75, 2.92])

    def test_close_or_plain_imp_unchanged(self):
        close = enemy(7, 0.58, PZ + SIM.CONTACT_FRONT + 0.05, 50, name='Imp_Swarm')
        self.assertEqual(SIM.expand_hoppers([close], PZ), [close])
        plain = enemy(8, 0.58, PZ + 10, 50)
        self.assertEqual(SIM.expand_hoppers([plain], PZ), [plain])

    def test_weighted_touch_is_expected_cost(self):
        st = stats(damage=1, rate=0.0)
        e = enemy(1, 0.0, PZ + 3, 400, w=0.25)
        for r in both([e], [], st, P, 1000, 0.0, PZ, 0.0, horizon=2):
            self.assertAlmostEqual(r['loss'], 100.0)


class Routes(unittest.TestCase):
    def test_route_when_the_spot_goes_bad_later(self):
        # lane 2 (x=-0.58): a mark imp to grab now, a huge grunt walking in later; the rest is empty.
        # Standing there for 8 s is deadly; 'take the imp, then step away' is the plan.
        st = stats(damage=1, rate=1.0, hp=1000)
        en = [enemy(1, -0.58, PZ + SIM.CONTACT_FRONT + 3.0, 50, name='MarkImp', value=3.0, vz=-6.0),
              enemy(2, -0.58, PZ + SIM.CONTACT_FRONT + 3.0 + 6.0 * 2.5, 5000, name='Grunt', size=2, vz=-6.0)]
        best, res = SIM.choose_spot(en, [], st, P, 1000, -0.58, PZ)
        self.assertTrue(best.get('route2') or best.get('back'), best.get('x'))
        self.assertAlmostEqual(best['x'], -0.58, delta=0.6)
        self.assertGreater(abs(best['back'][1] - (-0.58)), 1.0)
        self.assertEqual(best['verdict'][1][0], 'body')       # the imp is taken
        self.assertNotIn(2, [p for p, v in best['verdict'].items() if v[0] == 'body'])

    def test_no_route_when_one_spot_is_fine(self):
        st = stats(damage=50, rate=5.0)
        en = [enemy(1, 0.58, PZ + 10, 100)]
        best, res = SIM.choose_spot(en, [], st, P, 1000, 0.58, PZ)
        self.assertFalse(best.get('route2'))


class PlanLag(unittest.TestCase):
    def test_ahead_of_time(self):
        en = [enemy(1, 0.0, 10.0, 50, vz=-4.0), enemy(2, 0.0, 10.0, 50, vz=None)]
        hz = [dict(kind='zone', x0=-1, x1=1, z0=0, z1=5, dps=10, start=0.2, end=1.0),
              dict(kind='strike', x0=-1, x1=1, z0=0, z1=5, damage=10, at=0.3),
              dict(kind='zone', x0=-1, x1=1, z0=0, z1=5, dps=10, start=0.0, end=0.4)]
        e2, h2 = SIM.ahead_of_time(en, hz, 0.5)
        self.assertAlmostEqual(e2[0]['pos'][2], 8.0)
        self.assertEqual(e2[1]['pos'][2], 10.0)
        self.assertEqual(len(h2), 1)                          # the strike has landed, the short zone is over
        self.assertAlmostEqual(h2[0]['start'], -0.3)
        self.assertAlmostEqual(h2[0]['end'], 0.5)


class PyEqualsNumpy(unittest.TestCase):
    def test_random_fights(self):
        rnd = random.Random(5)
        for k in range(30):
            en = [enemy(i, rnd.choice(SIM.LANE_X), PZ + rnd.uniform(2, 20), rnd.uniform(20, 900),
                        name=rnd.choice(['Imp', 'Imp_Swarm', 'Grunt']), maxhp=900, vz=-rnd.uniform(2, 6))
                  for i in range(rnd.randint(1, 25))]
            en = SIM.expand_hoppers(en, PZ)
            st = SIM.with_meter(stats(damage=rnd.choice([7, 30, 59]), rate=6.0, armor=10, execute=rnd.choice([0, 20])),
                                rnd.uniform(0.5, 2), rnd.uniform(0, 30))
            x = rnd.choice(SIM.POSITIONS)
            a, b = both(en, [], st, P, 2000, 0.0, PZ, x, horizon=4, snaps=(1.0, 2.0))
            self.assertAlmostEqual(a['loss'], b['loss'], delta=1e-6, msg=k)
            self.assertAlmostEqual(a['value'], b['value'], delta=1e-6, msg=k)
            self.assertEqual(set(a['snaps']), set(b['snaps']))


if __name__ == '__main__':
    unittest.main()
