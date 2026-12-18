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
