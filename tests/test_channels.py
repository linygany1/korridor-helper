"""Update channels (stable / test pre-releases) and the experimental advisor's pending bullet damage."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import updater as U  # noqa: E402
import sim as SIM  # noqa: E402


def rel(tag, pre=False):
    return dict(tag_name=tag, prerelease=pre, draft=False)


RELS = [rel('v1.0.8'), rel('v1.0.9'), rel('v1.1.0b1', True), rel('v1.1.0b2', True)]


class Versions(unittest.TestCase):
    def test_order(self):
        self.assertLess(U.vtuple('1.0.9'), U.vtuple('1.1.0b1'))
        self.assertLess(U.vtuple('1.1.0b1'), U.vtuple('1.1.0b2'))
        self.assertLess(U.vtuple('1.1.0b2'), U.vtuple('1.1.0'))
        self.assertLess(U.vtuple('1.0.9'), U.vtuple('1.0.10'))
        self.assertTrue(U.is_test('1.1.0b1'))
        self.assertFalse(U.is_test('1.0.9'))


class Channels(unittest.TestCase):
    def tag(self, r):
        return r and r['tag_name']

    def test_stable_ignores_test_builds(self):
        self.assertIsNone(U.pick(RELS, 'stable', '1.0.9'))
        self.assertEqual(self.tag(U.pick(RELS, 'stable', '1.0.8')), 'v1.0.9')

    def test_test_channel_takes_newest(self):
        self.assertEqual(self.tag(U.pick(RELS, 'test', '1.0.9')), 'v1.1.0b2')
        self.assertIsNone(U.pick(RELS, 'test', '1.1.0b2'))
        # a stable release newer than the test build wins on the test channel too
        self.assertEqual(self.tag(U.pick(RELS + [rel('v1.1.0')], 'test', '1.1.0b2')), 'v1.1.0')

    def test_back_to_stable(self):
        self.assertEqual(self.tag(U.pick(RELS, 'stable', '1.1.0b2')), 'v1.0.9')    # older, but stable

    def test_drafts_and_junk_ignored(self):
        self.assertIsNone(U.pick([dict(tag_name='v9.0.0', draft=True), dict(tag_name='')], 'test', '1.0.9'))


class Pending(unittest.TestCase):
    def test_apply(self):
        en = [dict(name='Priest', hp=1000, pend=700), dict(name='Imp', hp=60), dict(name='Imp', hp=60, pend=200)]
        out = SIM.apply_pending(en)
        self.assertEqual(out[0]['hp'], 300)
        self.assertIs(out[1], en[1])
        self.assertEqual(out[2]['hp'], 0.5)
        self.assertEqual(en[0]['hp'], 1000)                     # input untouched

    def test_dual_contact_cheaper_with_pending(self):
        P = dict(baseBulletSize=0.48, baseSideCannonSpread=66.0, baseSideCannonMultiplier=0.5, minCannonSpread=-3.0)
        st = dict(damage=1, rate=0.1, shots=1, armor=0, hp=3000, regen=0.0, speed=4.0, S={})
        en = [dict(ptr=1, name='Troll', pos=(0.58, 0.0, 5.0), hp=1500, maxhp=1500, vz=-3.0, boss=False, value=0.15,
                   pend=1400)]
        (stable, _), other = SIM.choose_dual(en, [], st, P, 3000, 0.58, 2.85, both=True)
        (test, _), _o = SIM.choose_dual(en, [], st, P, 3000, 0.58, 2.85, advisor='test')
        self.assertIsNotNone(other)
        s_here = min(other[1], key=lambda r: abs(r['x'] - 0.58))           # other = the test advisor here
        self.assertLess(s_here['loss'], 400)


if __name__ == '__main__':
    unittest.main()


class B2(unittest.TestCase):
    P = dict(baseBulletSize=0.48, baseSideCannonSpread=66.0, baseSideCannonMultiplier=0.5, minCannonSpread=-3.0)

    def test_reserve_only_charges_what_the_plan_eats(self):
        st = dict(hp=3000)
        r_ok = dict(hp_min=2000, net=500)
        r_low = dict(hp_min=400, net=2100)
        base = SIM.hp_cost(r_low, st, 2500)
        self.assertEqual(SIM.hp_cost(r_ok, dict(st, reserve=0.35), 2500), SIM.hp_cost(r_ok, st, 2500))
        self.assertGreater(SIM.hp_cost(r_low, dict(st, reserve=0.35), 2500) - base, 30)
        # already below the line: the reserve price only for what goes further down
        r_lower = dict(hp_min=500, net=100)
        self.assertLess(SIM.hp_cost(r_lower, dict(st, reserve=0.35), 600) - SIM.hp_cost(r_lower, st, 600), 6)

    def test_teleport_priest_spreads_to_far_lanes(self):
        e = dict(ptr=1, name='Priest_Teleport', pos=(-0.58, 0.0, 20.0), hp=1000, maxhp=1000, vz=-3.0)
        out = SIM.expand_teleport([e], 2.85)
        self.assertAlmostEqual(sum(o['w'] for o in out), 1.0)
        xs = {round(o['pos'][0], 2) for o in out[1:]}
        self.assertEqual(xs, {-2.92, 1.75, 2.92})               # not its lane (-0.58), not -1.75 / 0.58
        near = dict(e, pos=(-0.58, 0.0, 7.0))
        self.assertEqual(SIM.expand_teleport([near], 2.85), [near])  # close: walks in

    def test_sidewalk_lands_where_it_will_be(self):
        e = dict(ptr=1, name='Troll_Sidewalk', pos=(-2.0, 0.0, 12.85), hp=1000, maxhp=1000, vz=-3.0, vx=1.0)
        x = SIM.predict_lateral([e], 2.85)[0]['pos'][0]
        self.assertAlmostEqual(x, -2.0 + (10.0 - SIM.CONTACT_FRONT) / 3.0, places=2)
        e2 = dict(e, pos=(2.5, 0.0, 12.85))
        self.assertLessEqual(SIM.predict_lateral([e2], 2.85)[0]['pos'][0], SIM.WALL_X)   # bounced off the wall
