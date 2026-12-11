"""The player's own rune order (Runes tab): rune advice follows it, other advice is untouched."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
os.environ.setdefault('KORRIDOR_LANG', 'ru')
import builder as B  # noqa: E402

HAVE_DATA = os.path.exists(os.path.join(ROOT, 'data', 'catalog.json'))


@unittest.skipUnless(HAVE_DATA, 'needs data/ from the game')
class RuneOrder(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = B.Catalog()
        cls.runes = [i for i, it in cls.cat.items.items() if it['typeName'] == 'rune']
        cls.ctx = dict(stage=1, gold=0, marks=0)

    def tearDown(self):
        self.cat.rune_order = None

    def test_off_by_default_keeps_helper_ranking(self):
        self.cat.rune_order = None
        rows = B.choose(self.cat, [], self.ctx, self.runes[:6])
        d = [r['delta'] for r in rows]
        self.assertEqual(d, sorted(d, reverse=True))
        self.assertNotIn('my_rank', rows[0])

    def test_my_order_wins_over_score(self):
        helper = [i for i, _ in B.rune_scores(self.cat, ctx=self.ctx)]
        worst, best = helper[-1], helper[0]
        self.cat.rune_order = [worst] + [i for i in helper if i != worst]
        rows = B.choose(self.cat, [], self.ctx, [best, worst])
        self.assertEqual(rows[0]['id'], worst)
        self.assertEqual(rows[0]['my_rank'], 1)
        self.assertIn('ваш порядок рун: №1', rows[0]['reasons'])
        g = B.gate_choice(self.cat, [], self.ctx, [best, worst], segment=3)
        self.assertEqual(g[0]['id'], worst)
        self.assertEqual(sum('ваш порядок рун' in x for x in g[0]['reasons']), 1)

    def test_gems_are_not_reordered(self):
        gems = [i for i, it in self.cat.items.items() if it['typeName'] == 'gem'][:2]
        self.cat.rune_order = list(reversed(self.runes))
        rows = B.choose(self.cat, [], self.ctx, gems + self.runes[:1])
        self.assertTrue(all('my_rank' not in r for r in rows))

    def test_default_order_lists_every_rune_and_ignores_mine(self):
        self.cat.rune_order = list(reversed(self.runes))
        order = B.default_rune_order(self.cat)
        self.assertEqual(sorted(order), sorted(self.runes))
        self.assertEqual(self.cat.rune_order, list(reversed(self.runes)))   # restored afterwards
        self.cat.rune_order = None
        self.assertEqual(order, B.default_rune_order(self.cat))


if __name__ == '__main__':
    unittest.main()
