"""Item parser after a game update that adds a field to ItemConfig (1.0.6 read prices one field off)."""
import json
import os
import struct
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import extract_catalog as X  # noqa: E402

TAIL = ['gemID', 'holy', 'blood', 'price', 'sellPrice', 'currency', 'offeringAmount', 'cannotSell', 'hash']


class FakeReader:
    """Stands in for the asset reader: strings/numbers before the tail are empty, then the raw tail bytes."""
    def __init__(self, b):
        self.b, self.p = b, 0

    def string(self):
        return 'x'

    def u(self, fmt):
        return 0

    def align(self):
        pass


class ItemTail(unittest.TestCase):
    def test_tail_order_comes_from_the_dump(self):
        types = [dict(type='ItemConfig', image='Assembly-CSharp.dll', parent='UnityEngine.ScriptableObject',
                      fields=['ItemId', 'requiredTrivia', 'associatedLevel'] + TAIL, consts={}, methods=[])]
        with tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8') as f:
            json.dump(types, f)
        try:
            self.assertEqual(X.item_tail(f.name), TAIL)
        finally:
            os.unlink(f.name)

    def test_new_field_before_hash_does_not_shift_prices(self):
        # associatedLevel, gemID, holy, blood, price, sellPrice, currency, offeringAmount, cannotSell, hash
        vals = [0, 0, 0, 0, 2250, 1125, 0, 1, 1, 777]
        b = bytes(92) + struct.pack('<%di' % len(vals), *vals)
        it = X.read_item(FakeReader(b), len(b), TAIL)
        self.assertEqual((it['price'], it['sellPrice'], it['currency'], it['offeringAmount'], it['hash']),
                         (2250, 1125, 0, 1, 777))
        self.assertIs(it['cannotSell'], True)

    @unittest.skipUnless(os.path.exists(os.path.join(ROOT, 'data', 'catalog.json')), 'needs data/ from the game')
    def test_extracted_catalog_prices(self):
        with open(os.path.join(ROOT, 'data', 'catalog.json'), encoding='utf-8') as f:
            items = {x['id']: x for x in json.load(f)['items']}
        heavy = items['trinket_heavyarmor']
        self.assertEqual((heavy['price'], heavy['currencyName']), (2250, 'gold'))
        gold = sum(1 for x in items.values() if x['typeName'] == 'trinket' and x['currencyName'] == 'gold')
        self.assertGreater(gold, 90)


if __name__ == '__main__':
    unittest.main()
