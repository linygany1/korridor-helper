"""Extract KORRIDOR static game data (items, runes, shops, boss patterns) to JSON.

Read-only: parses the game's .assets files and the metadata dump (enum names).
Usage: python -I extract_catalog.py <KORRIDOR_Data dir> <dump/types.json> <out.json>
"""
import json
import struct
import sys

import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import unity_assets as U  # noqa: E402


CATALOG_FORMAT = 2       # raise when the parser changes so old catalogs are rebuilt (update_data.outdated)


def enums(types_json):
    js = json.load(open(types_json, encoding='utf-8'))
    out = {}
    for t in js:
        if t['image'] == 'Assembly-CSharp.dll' and t['parent'] == 'System.Enum':
            out[t['type']] = {v: k for k, v in t['consts'].items()}
    return out


def item_tail(types_json):
    """ItemConfig fields after associatedLevel, in declaration order, from the metadata dump of THIS game version
    (e.g. gemID, holy, blood, price, sellPrice, currency, offeringAmount, cannotSell, hash). Each one is a 4-byte
    serialized value (bools are padded to 4). None if the dump does not have the class."""
    js = json.load(open(types_json, encoding='utf-8'))
    for t in js:
        if t['type'] == 'ItemConfig' and t['image'] == 'Assembly-CSharp.dll':
            f = t['fields']
            if 'associatedLevel' in f:
                return f[f.index('associatedLevel') + 1:]
    return None


def read_item(r, end, tail=None):
    it = {}
    it['itemName'] = r.string()
    it['bonuses'] = [(r.u('i'), r.u('f')) for _ in range(r.u('i'))]
    it['type'] = r.u('i')
    it['requirement'] = r.u('i')
    it['color'] = [round(r.u('f'), 3) for _ in range(4)]
    it['unlockable'] = bool(r.u('B'))
    it['rare'] = bool(r.u('B'))
    r.align()
    r.p += 92                      # sprite, mesh, meshOffset, meshRotation, material, mask, gateColor
    it['associatedRune'] = r.string()
    it['id'] = r.string()
    it['soundName'] = r.string()
    r.string()                     # putDownSoundName
    it['requiredTrivia'] = r.string()
    # tail: associatedLevel, [new in 1.0.13+: gemID, holy, blood], price, sellPrice, currency, offeringAmount, hash.
    # Read the last five from the END so fields added in the middle by a game update do not break the parse.
    rest = end - r.p
    assert rest >= 24 and rest % 4 == 0, (it['id'], rest)
    it['associatedLevel'] = struct.unpack_from('<i', r.b, r.p)[0]
    if tail and rest == 4 * (1 + len(tail)):
        # field order from the dump of this game version: robust to fields added anywhere in the tail
        vals = struct.unpack_from('<%di' % len(tail), r.b, r.p + 4)
        for name, v in zip(tail, vals):
            it[name] = bool(v) if name in ('holy', 'blood', 'cannotSell') else v
        r.p = end
        return it
    it['price'], it['sellPrice'], it['currency'], it['offeringAmount'], it['hash'] = \
        struct.unpack_from('<5i', r.b, end - 20)
    mid = r.b[r.p + 4:end - 20]
    if len(mid) >= 4:
        it['gemID'] = struct.unpack_from('<i', mid, 0)[0]
        it['extra'] = mid[4:].hex()            # holy / blood flags (layout not needed by the helper)
    r.p = end
    return it


def catacombs_graph(files, scripts):
    """Catacomb rooms and doors (scene level3): {'rooms': {name: kind}, 'doors': [{from, to, key}], 'starts': [...]}.
    A door belongs to the room whose GameObject is among its transform parents; key = CatacombsUniqueObjectName
    needed when the door is locked (1 Rome->Lyon, 2 Clermont->Paris, 3 Lisbon, 4 Avignon, 5 Malta, 6 Constantinople).
    starts = CatacombsManager.startingInteractionManagers: the room you enter after floor 1, 2, 3..."""
    f = next((x for n, x in files.items() if n == 'level3'), None)
    if f is None:
        return None
    objs = {o['pid']: o for o in f.objects}

    def go_info(pid):
        o = objs.get(pid)
        if not o or o['cid'] != 1:
            return None, None
        r = f.reader(o)
        comps = [r.pptr()[1] for _ in range(r.u('i'))]
        r.u('I')
        name = r.string()
        return name, next((c for c in comps if objs.get(c, {}).get('cid') in (4, 224)), None)

    def parent_go(tr):
        r = f.reader(objs[tr])
        _, go = r.pptr()
        r.p += 40                                  # rotation, position, scale
        for _ in range(r.u('i')):
            r.pptr()
        fa = r.pptr()[1]
        if not fa or fa not in objs:
            return None, None
        r2 = f.reader(objs[fa])
        return fa, r2.pptr()[1]

    mbs = {}
    for _, o, cls, _, r in U.monobehaviours({'level3': f}, scripts):
        r0 = f.reader(o)
        mbs[o['pid']] = (cls, r0.pptr()[1], r, o)
    room_by_go, room_by_pid, rooms = {}, {}, {}
    for pid, (cls, gpid, r, o) in mbs.items():
        if cls.startswith('CatacombsInteractionManager'):
            name, _ = go_info(gpid)
            room_by_go[gpid] = room_by_pid[pid] = name
            rooms[name] = {'CatacombsInteractionManager_Shop': 'shop', 'CatacombsInteractionManager_LevelDoor': 'exit',
                           'CatacombsInteractionManager_BanWall': 'banwall'}.get(cls, 'room')
    doors, starts = [], []
    for pid, (cls, gpid, r, o) in mbs.items():
        if cls == 'CatacombsDoor':
            _, tr = go_info(gpid)
            home = None
            for _ in range(40):
                if not tr:
                    break
                tr, go = parent_go(tr)
                if go in room_by_go:
                    home = room_by_go[go]
                    break
            dest = room_by_pid.get(r.pptr()[1])
            locked, key = struct.unpack_from('<ii', r.b, r.p)
            if home and dest:
                doors.append({'from': home, 'to': dest, 'key': key if locked & 1 else 0})
        elif cls == 'CatacombsManager':
            starts = [room_by_pid.get(r.pptr()[1]) for _ in range(r.u('i'))]
    return {'rooms': rooms, 'doors': doors, 'starts': starts}


def main(data_dir, types_json, out_path):
    E = enums(types_json)
    tail = item_tail(types_json)
    files = U.load_dir(data_dir)
    scripts = U.script_names(files)
    items, by_pid, shops, pools, bosses, opponents, enemies = [], {}, [], [], [], {}, {}
    mbs = list(U.monobehaviours(files, scripts))
    for f, o, cls, name, r in mbs:
        end = o['start'] + o['size']
        if cls == 'ItemConfig':
            it = read_item(r, end, tail)
            it['asset'] = name
            it['typeName'] = E['ItemType'].get(it['type'])
            it['requirementName'] = E['ItemRequirement'].get(it['requirement'])
            it['currencyName'] = E['Currency'].get(it['currency'])
            it['bonuses'] = [dict(type=E['BonusType'].get(t, t), amount=round(a, 4)) for t, a in it['bonuses']]
            items.append(it)
            by_pid[(f.name, o['pid'])] = it['id']
        elif cls == 'OpponentConfig':
            oname = r.string()
            opponents[(f.name, o['pid'])] = oname
            r.pptr()
            r.u('i')                                    # poolingAmount
            n = r.u('i')
            hp = [r.u('i') for _ in range(n)] if 0 <= n < 64 else []
            enemies.setdefault(oname, dict(asset=name, baseHpPerStage=hp))
    for f, o, cls, name, r in mbs:
        end = o['start'] + o['size']
        if cls == 'ShopConfig':
            sh = dict(asset=name, shopName=r.string())
            sh['offeredItems'] = [by_pid.get((U.resolve_file(f, fid), pid)) for fid, pid in
                                  (r.pptr() for _ in range(r.u('i')))]
            sh['tail'] = list(struct.unpack_from('<%di' % ((end - r.p) // 4), f.b, r.p))
            shops.append(sh)
        elif cls == 'ItemPool':
            pools.append(dict(asset=name, items=[by_pid.get((U.resolve_file(f, fid), pid)) for fid, pid in
                                                 (r.pptr() for _ in range(r.u('i')))]))
        elif cls == 'BossPatternConfig':
            bp = dict(asset=name)
            for key in ('patterns', 'patterns_phase2', 'patterns_phase3'):
                lst = []
                for _ in range(r.u('i')):
                    p = {}
                    p['spawnsObject'] = bool(r.u('B')); r.align()
                    r.pptr()
                    p['playsFX'] = bool(r.u('B')); r.align()
                    p['fxName'] = r.string()
                    p['spawnFXName'] = r.string()
                    ab = r.u('i')
                    p['bossAbility'] = E['BossAbility'].get(ab, ab)
                    fid, pid = r.pptr()
                    p['opponent'] = opponents.get((U.resolve_file(f, fid), pid))
                    p['slots'] = [r.u('i') for _ in range(r.u('i'))]
                    p['delayBetweenSlots'] = round(r.u('f'), 3)
                    p['launchAmount'] = r.u('i')
                    p['delayBetweenLaunchOnSameSlot'] = round(r.u('f'), 3)
                    p['zOffset'] = round(r.u('f'), 3)
                    p['delayBeforeNextWave'] = round(r.u('f'), 3)
                    p['animate'] = bool(r.u('B')); r.align()
                    lst.append(p)
                bp[key] = lst
            bp['leftover'] = end - r.p
            bosses.append(bp)
    try:
        cata = catacombs_graph(files, scripts)
    except Exception as ex:  # the map is a bonus: never break the catalog over it
        print('catacombs graph failed:', ex)
        cata = None
    out = dict(format=CATALOG_FORMAT, items=items, shops=shops, pools=pools, bossPatterns=bosses, enemies=enemies, catacombs=cata,
               enums={k: E[k] for k in ('BonusType', 'BossAbility', 'ItemType', 'GameState', 'Currency')})
    json.dump(out, open(out_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('items', len(items), 'shops', len(shops), 'pools', len(pools), 'bossPatterns', len(bosses))


if __name__ == '__main__':
    main(*sys.argv[1:4])
