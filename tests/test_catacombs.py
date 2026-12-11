"""Catacomb orientation: current room, door hints and the map against the community map (Steam guide 3846167145)."""
import json
import os
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
os.environ.setdefault('KORRIDOR_LANG', 'ru')
import builder as B  # noqa: E402

C, D = 'CatacombScene_', 'LevelDoor_'
# (from, to, key) — key = CatacombsUniqueObjectName that unlocks the door, 0 = open
GUIDE = [
    ('Rome', 'Bologna', 0), ('Rome', 'Lyon', 1), ('Bologna', D + 'Cluny', 0),
    ('Clermont', 'Lyon', 0), ('Clermont', 'Paris', 2),
    ('Lyon', D + 'Toulouse', 0), ('Lyon', 'Avignon', 4),
    ('Carcassonne', D + 'Marseille', 0), ('Carcassonne', 'Lisbon', 3), ('Avignon', D + 'Marseille', 0),
    ('Paris', 'Lisbon', 0), ('Lisbon', D + 'Inab', 0), ('Lisbon', 'Malta', 5),
    ('Antioch', 'Naples', 0), ('Antioch', 'Constantinople', 6), ('Constantinople', 'Rome', 0),
    ('Malta', D + 'Anagni', 0), ('Naples', D + 'Anagni', 0),
]


def full(n):
    return n if n.startswith(D) else C + n


def guide_cat():
    doors = [dict(**{'from': full(a), 'to': full(b), 'key': k}) for a, b, k in GUIDE]
    rooms = {}
    for d in doors:
        for r in (d['from'], d['to']):
            rooms[r] = 'exit' if r.startswith(D) else 'room'
    rooms[D + 'Sorbonne'] = 'exit'
    cat = types.SimpleNamespace(catacombs=dict(rooms=rooms, doors=doors, starts=[]), shops={}, shop_slots={})
    return cat


class Orientation(unittest.TestCase):
    def test_current_room_is_the_live_name(self):
        cat = guide_cat()
        self.assertEqual(B.current_room(cat, C + 'Lyon'), C + 'Lyon')
        self.assertIsNone(B.current_room(cat, None))
        self.assertIsNone(B.current_room(cat, 'Main Camera'))

    def test_city_ignores_discovery_order(self):
        # visitedCatacombRooms is the order of first discovery ever: its last entry says nothing about now
        ctx = dict(visited=[C + 'Rome', C + 'Lisbon'], room=C + 'Naples')
        self.assertEqual(B.guess_city(ctx), 'naples')
        self.assertIsNone(B.guess_city(dict(visited=[C + 'Rome'])))

    def test_route_names_the_door(self):
        cat = guide_cat()
        lines, _ = B.catacomb_plan(cat, [], dict(stage=1), C + 'Rome', keys=(), here_offers=None)
        self.assertTrue(lines[0][1])                                    # open path first
        self.assertIn('дверь рядом с торговцем', lines[0][0])           # Rome -> Bologna
        locked = [t for t, ok in lines if not ok]
        self.assertTrue(any('рычаг в Лионе' in t for t in locked))      # Rome -> Lyon needs the Lyon lever

    def test_sorbonne_note_after_five_stages(self):
        cat = guide_cat()
        lines, _ = B.catacomb_plan(cat, [], dict(stage=5), C + 'Naples', here_offers=None)
        self.assertTrue(any('Сорбонну' in t for t, _ in lines))
        lines, _ = B.catacomb_plan(cat, [], dict(stage=2), C + 'Naples', here_offers=None)
        self.assertFalse(any('Сорбонну' in t for t, _ in lines))

    def test_door_hints_match_the_map(self):
        edges = {(full(a), full(b)) for a, b, _ in GUIDE}
        for e in B.DOOR_RU:
            self.assertIn(e, edges)

    @unittest.skipUnless(os.path.exists(os.path.join(ROOT, 'data', 'catalog.json')), 'needs data/ from the game')
    def test_game_map_matches_guide(self):
        with open(os.path.join(ROOT, 'data', 'catalog.json'), encoding='utf-8') as f:
            cata = json.load(f)['catacombs']
        game = {(d['from'], d['to'], d['key']) for d in cata['doors']}
        guide = {(full(a), full(b), k) for a, b, k in GUIDE}
        self.assertEqual(game, guide)


if __name__ == '__main__':
    unittest.main()
