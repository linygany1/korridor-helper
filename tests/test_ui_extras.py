"""Overlay groups (size / opacity), 'stand between lanes' off, the catacomb map and the what's-new window text."""
import os
import sys
import tempfile
import unittest
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
os.environ.setdefault('KORRIDOR_LANG', 'ru')
import overlay as O  # noqa: E402
import sim as SIM  # noqa: E402
import builder as B  # noqa: E402


class Groups(unittest.TestCase):
    def test_tag_and_group(self):
        sh = [('text', 1, 2, 'a', '#fff', 10), ('rect', 0, 0, 5, 5, '#fff', 2, '@boss')]
        O.tag(sh, 'advice')
        self.assertEqual(O.group_of(sh[0]), 'advice')
        self.assertEqual(O.group_of(sh[1]), 'boss')            # an earlier tag is kept
        self.assertIsNone(O.group_of(('poly', [0, 0, 1, 1], '', '#fff', 1, 'gray50')))

    def test_styled_scales_text_and_lines_only(self):
        self.assertEqual(O.styled(('text', 10, 20, 'a', '#fff', 10, '@x'), 1.5)[1:3], [10, 20])
        self.assertEqual(O.styled(('text', 10, 20, 'a', '#fff', 10, '@x'), 1.5)[5], 15)
        self.assertEqual(O.styled(('rect', 0, 0, 5, 5, '#fff', 2), 2.0)[6], 4)
        self.assertEqual(O.styled(('line', 0, 0, 5, 5, '#fff', 1), 0.5)[6], 1)     # never thinner than 1 px


P = dict(baseBulletSize=0.48, baseSideCannonSpread=66.0, baseSideCannonMultiplier=0.5, minCannonSpread=-3.0)


class LanesOnly(unittest.TestCase):
    def test_only_lane_centres(self):
        st = dict(damage=10, rate=5.0, shots=1, armor=0, hp=1000, regen=0.0, speed=4.0, S={})
        en = [dict(ptr=1, name='MarkImp', pos=(0.0, 0.0, 12.0), hp=50, maxhp=50, vz=-4.0, boss=False, value=3.0)]
        best, res = SIM.choose_spot(en, [], st, P, 1000, 0.0, 2.85, lanes_only=True)
        for r in res:
            self.assertIn(round(r['x'], 2), [round(x, 2) for x in SIM.LANE_X])
            if r.get('back'):
                self.assertIn(round(r['back'][1], 2), [round(x, 2) for x in SIM.LANE_X])
        best2, res2 = SIM.choose_spot(en, [], st, P, 1000, 0.0, 2.85)
        self.assertTrue(any(abs(r['x']) < 0.01 for r in res2))     # with the setting on, x = 0 is a spot


class Modes(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(SIM.kind_of('GoldenImp'), 'golden')
        self.assertEqual(SIM.kind_of('Priest_Monk'), 'priest')
        self.assertEqual(SIM.kind_of('Troll'), 'other')
        for m in SIM.LANE_MODES.values():
            self.assertEqual(set(m), {'hp', 'gold', 'golden', 'mark', 'priest', 'other'})

    def test_safe_mode_costs_more_hp(self):
        r = dict(hp_min=500, net=100)
        st = dict(hp=1000)
        self.assertAlmostEqual(SIM.hp_cost(r, dict(st, hp_scale=3.0), 1000), 3 * SIM.hp_cost(r, st, 1000))

    def test_safe_mode_skips_a_costly_target(self):
        # a golden imp worth taking with the body when balanced is left alone in the safest mode
        st = dict(damage=1, rate=0.1, shots=1, armor=0, hp=1000, regen=0.0, speed=4.0, S={})
        en = [dict(ptr=1, name='GoldenImp', pos=(1.75, 0.0, 6.0), hp=300, maxhp=300, vz=-4.0, boss=False, value=3.0)]
        b1, _ = SIM.choose_spot(en, [], dict(st, hp_scale=1.0), P, 1000, 0.0, 2.85)
        en2 = [dict(en[0], value=3.0 * SIM.LANE_MODES['safe']['golden'])]
        b2, _ = SIM.choose_spot(en2, [], dict(st, hp_scale=SIM.LANE_MODES['safe']['hp']), P, 1000, 0.0, 2.85)
        self.assertGreaterEqual(b1['score'] - b2['score'], 0.0)


class Map(unittest.TestCase):
    def setUp(self):
        cat = B.Catalog.__new__(B.Catalog)
        cat.catacombs = dict(rooms={'A': 'room', 'S': 'shop', 'E1': 'exit', 'E2': 'exit'},
                             doors=[dict({'from': 'A', 'to': 'S', 'key': 0}), dict({'from': 'S', 'to': 'E1', 'key': 0}),
                                    dict({'from': 'A', 'to': 'E2', 'key': 7})],
                             starts=['A'])
        self.cat = cat

    def test_layout_exits_last(self):
        lay = B.map_layout(self.cat)
        self.assertEqual(lay['A'][0], 0)
        self.assertEqual(lay['S'][0], 1)
        self.assertEqual(lay['E1'][0], lay['E2'][0])
        self.assertGreater(lay['E1'][0], lay['S'][0])

    def test_routes_open_first(self):
        B.ROOM_CITY['S'] = 'testcity'
        orig = B.shop_outlook
        B.shop_outlook = lambda cat, ids, ctx, city: dict(expected=4.0)
        try:
            v = B.route_values(self.cat, [], {}, 'A', keys=())
        finally:
            B.shop_outlook = orig
            del B.ROOM_CITY['S']
        self.assertEqual(v[0]['path'], ['A', 'S', 'E1'])
        self.assertTrue(v[0]['open'])
        self.assertEqual(v[0]['score'], 4.0)
        self.assertEqual(v[1]['need'], [7])


class WhatsNew(unittest.TestCase):
    def test_sections_and_language(self):
        import build_helper as BH
        text = ('# Changes\n\n## 1.0.9\n- New thing\n- Новая штука\n\n## 1.0.8\n- Fix\n- Исправление\n\n'
                '## 1.0.7\n- Old\n- Старое\n\n## 1.0.0\n- Только русский\n')
        with tempfile.NamedTemporaryFile('w', suffix='.md', delete=False, encoding='utf-8') as f:
            f.write(text)
        try:
            ru = BH.whats_new('1.0.7', '1.0.9', 'ru', f.name)
            en = BH.whats_new('1.0.7', '1.0.9', 'en', f.name)
            old = BH.whats_new('0.9', '1.0.0', 'en', f.name)
        finally:
            os.unlink(f.name)
        self.assertEqual([v for v, _ in ru], ['1.0.9', '1.0.8'])
        self.assertEqual(ru[0][1], ['Новая штука'])
        self.assertEqual(en[1][1], ['Fix'])
        self.assertEqual(old[0][1], ['Только русский'])          # one language only: shown as is


class Update24Dec(unittest.TestCase):
    """Game update of 24 Dec 2026: negative weight, bust protections, bullet size cap."""
    def test_negative_weight_adds_to_fire_rate(self):
        cat = types.SimpleNamespace(**vars(B.Catalog()))
        real = B.totals
        def rate(**bonus):
            def fake(c, ids):
                S = real(cat, [])
                for k, v in bonus.items():
                    S[k] += v
                return S
            B.totals = fake
            try:
                return B.stats(cat, [], {'stage': 0})['rate']
            finally:
                B.totals = real
        base = rate()
        self.assertAlmostEqual(rate(weight=-50) / base, 1.5)
        self.assertAlmostEqual(rate(weight=-50, fireRate=100) / base, 2.5)       # added, not multiplied (3.0)
        self.assertAlmostEqual(rate(weight=100) / base, 0.5)

    def test_busts(self):
        import esp as E
        fire = dict(kind='zone', label=E._T('огонь'), dps=300)
        hole = dict(kind='zone', label='x', ability='slothBlackHole', dps=100)
        wall = dict(kind='zone', label=E._T('стена'), dps=1000)
        hit = dict(kind='strike', label=E._T('удар'), damage=900)
        left = lambda S: [h for h in (fire, hole, wall, hit) if not E.harmless(h, E.immunities(S))]
        self.assertEqual(left({}), [fire, hole, wall, hit])
        self.assertEqual(left({'cantTakeDamageZone': 1.0}), [hole, wall, hit])
        self.assertEqual(left({'cantTakeStrikes': 1.0}), [fire, hole, wall])

    def test_boss_events_without_what_cannot_hurt(self):
        import esp as E
        evs = [dict(at=1, lanes=[2], ability='philipstrike_left', name='a'),
               dict(at=2, lanes=[3], ability='joanVomit', zone='joanVomit', name='b')]
        real, E.all_boss_events = E.all_boss_events, lambda info, px, horizon=6.0: evs
        try:
            self.assertEqual(len(E.boss_events({}, 0)), 2)
            self.assertEqual([e['name'] for e in E.boss_events({'immune': {'strikes'}}, 0)], ['b'])
            self.assertEqual([e['name'] for e in E.boss_events({'immune': {'zones'}}, 0)], ['a'])
        finally:
            E.all_boss_events = real

    def test_bullet_size_cap(self):
        P = {'baseBulletSize': 0.48}
        self.assertAlmostEqual(SIM.bullet_size(P, {'S': {'bulletSize': 0.5}}), 0.98)
        self.assertEqual(SIM.bullet_size(P, {'S': {'bulletSize': 9}}), 2.6)

    def test_never_updates_a_git_checkout(self):
        import updater
        real, updater.is_checkout = updater.is_checkout, lambda: True
        try:
            with self.assertRaises(RuntimeError):
                updater.apply({'url': 'http://127.0.0.1:9/none'})
        finally:
            updater.is_checkout = real


if __name__ == '__main__':
    unittest.main()


class NextRunes(unittest.TestCase):
    def test_panel_layout_scales(self):
        import esp as E
        runes = [('rune_fire', 'Пламя', None), ('rune_burst', 'Очередь', None)]
        s1, w1, h1 = E.next_runes_panel(runes, 10, 20, 1.0, 40)
        s2, w2, h2 = E.next_runes_panel(runes, 10, 20, 2.0, 40)
        self.assertEqual(s1[0][0], 'box')
        self.assertAlmostEqual(w2, 2 * w1, delta=1)
        self.assertAlmostEqual(h2, 2 * h1, delta=1)
        self.assertEqual([s[3] for s in s1 if s[0] == 'textl'][1:], ['Пламя', 'Очередь'])

    def test_picks_nearest_rune_gate_ahead(self):
        import esp as E
        e = E.Esp.__new__(E.Esp)
        e.cat = types.SimpleNamespace(items={}, name=lambda i: i.upper())
        fr = dict(player=(0, 0, 10.0), gates=[
            dict(left='gem_damage', right='gem_regen', pos=(0, 0, 20.0)),
            dict(left='rune_fire', right='rune_burst', pos=(0, 0, 70.0)),
            dict(left='rune_echo', right='rune_aura', pos=(0, 0, 110.0)),
            dict(left='rune_scar', right='rune_giant', pos=(0, 0, 5.0))])      # behind: passed
        runes, dist = e.next_runes(fr)
        self.assertEqual([r[0] for r in runes], ['rune_fire', 'rune_burst'])
        self.assertEqual(dist, 60)
        self.assertEqual(e.next_runes(dict(player=(0, 0, 0), gates=[]))[0], None)


class Strikes(unittest.TestCase):
    def test_falling_cross_reaches_the_hero(self):
        import esp as E
        z0, z1 = E.strike_z(8.85, 8.0)          # lands 6 m ahead of a hero at z 2.85, 8 m long
        self.assertLessEqual(z0, 2.85)
        self.assertGreaterEqual(z1, 8.85)
        z0, _ = E.strike_z(8.85, 4.0)           # shorter than the gap: misses
        self.assertGreater(z0, 2.85)


class GemLabels(unittest.TestCase):
    def labels(self, ids, gems):
        import esp as E
        e = E.Esp.__new__(E.Esp)
        return e.hud_gem_labels(gems, 1920, 1017, ids)

    def test_holy_gem_shifts_the_counters(self):
        ids = ['gem_holy'] * 7 + ['gem_armor'] * 3 + ['gem_regen'] * 8 + ['gem_reload'] * 7 + ['gem_damage'] * 12
        gems = [dict(id='gem_holy', loss=0.0), dict(id='gem_regen', loss=0.1), dict(id='gem_armor', loss=1.4)]
        out = self.labels(ids, gems)
        xs = {s[3]: round(s[1]) for s in out}
        self.assertIn('★ отдать', xs)
        self.assertEqual(xs['★ отдать'], round(1920 - 52 - 4 * 65.3))      # holy: leftmost of five
        self.assertEqual(xs['-1.4'], round(1920 - 52 - 3 * 65.3))          # armor next to it

    def test_four_gems_keep_old_places(self):
        ids = ['gem_armor', 'gem_regen', 'gem_reload', 'gem_damage']
        out = self.labels(ids, [dict(id='gem_damage', loss=0.0)])
        self.assertEqual(round(out[0][1]), 1920 - 52)


class GetOut(unittest.TestCase):
    def test_plague_is_not_fire(self):
        import esp as E, sim as SIM
        plague = dict(kind='zone', label='чума', dps=50)
        self.assertIn('ЧУМЫ', E.get_out_text(plague))
        self.assertEqual(E.get_out_text(plague, 'why'), 'уйти из чумы')
        self.assertIn('ОГНЯ', E.get_out_text(dict(label='огонь по линии')))
        here = dict(lethal=False, loss=100, net=100, value=0, gold=0, events=[('fire', 50, 0.1, 'чума')])
        best = dict(lethal=False, loss=0, net=0, value=0, gold=0, events=[])
        self.assertIn('уйти из чумы', SIM.explain(best, here))
        self.assertNotIn('огня', SIM.explain(best, here))


class StoryRun(unittest.TestCase):
    """Order from R.InHistoricalSequence: Cluny, Inab, Toulouse, Anagni, Marseille (LevelSettings indexes)."""
    def test_steps(self):
        import builder as B
        self.assertEqual(B.story_step([]), ('next', 1))
        self.assertEqual(B.LEVEL_DOOR[B.story_step([1])[1]], 'LevelDoor_Inab')
        self.assertEqual(B.LEVEL_DOOR[B.story_step([1, 4, 2, 0])[1]], 'LevelDoor_Marseille')
        self.assertEqual(B.story_step([1, 4, 2, 0, 3])[0], 'done')
        self.assertEqual(B.story_step([1, 2]), ('broken', 1))

    def test_way_to_next_level(self):
        import builder as B
        cat = B.Catalog()
        keys = {1, 2, 3, 4, 5, 6}
        lines = B.story_lines(cat, 'CatacombScene_Clermont', [1], keys)
        self.assertIn('[Инаб]', lines[0][0])
        self.assertTrue(any(k == 'path' and 'Лиссабон' in t and 'Инаб' in t for t, k in lines))
        lines = B.story_lines(cat, 'CatacombScene_Rome', [1, 4, 2, 0], set())
        self.assertTrue(any(k == 'locked' and 'Марсель' in t for t, k in lines))
