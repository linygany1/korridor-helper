"""Shop evaluator regression tests. Synthetic catalog only (no game data needed): python -m unittest discover tests"""
import json
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import builder as B  # noqa: E402

SETTINGS = dict(baseDamage=6, baseReloadSpeed=1.0, baseReloadTime=1.0, baseSideCannonMultiplier=0.5, baseHPPerMark=1,
                baseHP=100, baseRegen=1.0, baseSpeed=5.0, weightSpeedDividerFactor=0.5, baseBloodlustDuration=1.2)


def item(iid, bonuses, price=0, currency='gold'):
    return dict(id=iid, itemName=iid, typeName='trinket', bonuses=[dict(type=t, amount=a) for t, a in bonuses],
                price=price, currencyName=currency, associatedRune=None, requirementName=None, rare=False)


def catalog(*items):
    cat = B.Catalog.__new__(B.Catalog)
    cat.items = {i['id']: i for i in items}
    with open(os.path.join(ROOT, 'config', 'build_rules.json'), encoding='utf-8') as f:
        cat.rules = json.load(f)
    cat.settings = SETTINGS
    cat.enemies = {name: [50.0] for name in cat.rules['enemyMix']}
    cat.text = {}
    return cat


class GoldPurchase(unittest.TestCase):
    """GitHub issue: the shop added the item but kept the pre-purchase gold balance."""

    def setUp(self):
        self.cat = catalog(item('owned', [('goldToDamage', 20)]), item('offer', [('baseDamage', 5)], price=1000))
        self.ids, self.ctx = ['owned'], dict(gold=2000, marks=0, stage=0)

    def test_damage_after_paying(self):
        self.assertEqual(B.stats(self.cat, self.ids, self.ctx)['damage'], 46)
        after = B.stats(self.cat, self.ids + ['offer'], B.after_purchase(self.cat, self.ctx, 'offer'))
        self.assertEqual(after['damage'], 31)            # 6 + 5 + 20 * 1000/1000, not 51

    def test_shop_score_is_negative(self):
        row = B.rank_shop(self.cat, self.ids, self.ctx, ['offer'])[0]
        self.assertTrue(row['affordable'])
        self.assertLess(row['delta'], 0)                 # losing 15 damage for 1000 gold is a bad buy

    def test_unaffordable_and_free_choices_keep_gold(self):
        poor = dict(self.ctx, gold=500)
        self.assertIs(B.after_purchase(self.cat, poor, 'offer'), poor)
        rows = B.choose(self.cat, self.ids, self.ctx, ['offer'])   # gates/runes are free: nothing is paid
        self.assertGreater(rows[0]['delta'], 0)


if __name__ == '__main__':
    unittest.main()
