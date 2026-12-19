"""Curated B24 shelves. Stable identity is (shop, item), independent of display order.

The B19 release runtime (not its legacy development config) supplies the base
selection and price tiers. These are numeric selections only. Names, icons and
inventory data always come from the local B24 client.
"""

# The client looks up the *next* price even when rendering a sold-out card.
DAILY_LIMIT = 9999
PRICE_ROWS = DAILY_LIMIT + 1

MATERIALS = (
    1001, 1002, 1003, 1004, 1005, 1006, 1007, 1008, 3001, 3002, 3003,
    3004, 3005, 3006, 3007, 3008, 4001, 4002, 4003, 4004, 4005, 4006,
    4007, 4008, 4009, 4010, 4011, 4012, 5005, 5006, 5007, 5008, 5009,
    5010, 5011, 5012, 5013, 5014, 5015, 5016, 5017, 5018, 5019, 5020,
    5021, 5022, 5023, 5024, 2005, 2008, 6001, 6002, 5561, 5559, 903,
    5560, 8001, 8002, 8003, 8005, 8006, 8101, 8102, 3110, 3111, 3122,
    3131, 7032, 5534, 5533, 5555,
)

FRAGMENTS = (
    10101, 10102, 10103, 10104, 10111, 10112, 10201, 10202, 10203, 10204, 10211,
    10212, 10213, 10301, 10302, 10303, 10304, 10311, 10312, 10401, 10402, 10403,
    10404, 10501, 10502, 10503, 10504, 10511, 10601, 10602, 10603, 10604,
)

WEAPONS = (
    20013, 20019, 20206, 20274, 20399, 20053, 20059, 20285, 20336, 20361, 20093,
    20099, 20248, 20296, 20339, 20133, 20136, 20142, 20322, 20379, 20448, 20454,
    20457, 20601, 20506,
)

STIGMATA = (
    30010, 30019, 30025, 30380, 30428, 30593, 30198, 30284, 30446, 30210, 30683,
)

DRESSES = (
    50009, 50019, 50004, 50040, 50045, 50010, 50001, 50005, 50042, 50043, 50002,
    50008, 50018, 50046, 50050, 50016, 50033, 50011, 50023, 50031, 50034, 50056,
    50024, 50051, 50039, 50003, 50020, 50044, 50055, 50015, 50032, 50006, 50035,
    50012, 50036, 50037, 50029, 50041, 50014, 50017, 50054, 50007, 50013, 50021,
    50025, 50030, 50048, 50053, 50026, 50027, 50028, 50049, 50038, 50047, 50052,
)

EXCHANGE = (
    20113, 20117, 20364, 20491, 20145, 20375, 20388, 20487, 20534, 20065, 20069,
    20073, 20574, 20033, 20037, 20270, 20406, 30042, 30095, 30148, 30323, 30327,
    30331, 30449, 30453, 30457, 30473, 30477, 30481, 30548, 30552, 30556, 30629,
    30633, 30637, 30735, 30739, 30743, 30801, 30811, 30821, 20105, 20153, 20460,
    20464, 20479, 20402, 30034, 30087, 30140, 30311, 30315, 30319, 30461, 30465,
    30469, 30560, 30564, 30568, 20671, 20681, 20711, 20721,
)

SOUVENIRS = (
    7010, 7011, 7208, 7172, 904, 7199, 7203, 7205, 30281, 7028, 7046,
    7047, 7112, 7121, 7151, 7152, 7180, 7183, 7184, 7185, 7186, 7187,
    7188, 7189, 7198, 8409, 20392, 20451, 20483, 20503, 20631, 30275,
    30278, 30572, 30576, 30580, 30602, 30931, 7247, 7254,
)

TOOLS = (
    6011, 6012, 6013, 6014, 8403, 7025, 7026, 7027,
)

ONCE = (
    7010, 7011, 7208, 7172, 904, 7199, 7203, 7205, 7247, 7254,
)

WEAPON_OPTIONS = (
    20001, 20004, 20007, 20010, 20013, 20016, 20019, 20022, 20029, 20033, 20037,
    20041, 20044, 20047, 20050, 20053, 20056, 20059, 20062, 20065, 20069, 20073,
    20077, 20081, 20084, 20087, 20090, 20093, 20096, 20099, 20102, 20105, 20109,
    20113, 20117, 20124, 20127, 20130, 20133, 20136, 20139, 20142, 20145, 20153,
    20168, 20206, 20213, 20217, 20227, 20234, 20248, 20259, 20266, 20270, 20274,
    20277, 20281, 20285, 20292, 20296, 20306, 20319, 20322, 20325, 20334, 20336,
    20339, 20342, 20350, 20353, 20361, 20364, 20368, 20372, 20375, 20379, 20382,
    20385, 20388, 20392, 20395, 20399, 20402, 20406, 20445, 20448, 20451, 20454,
    20457, 20460, 20464, 20479, 20487, 20491, 20506, 20534, 20574, 20601,
)

STIGMA_OPTIONS = (
    30001, 30004, 30007, 30010, 30013, 30016, 30019, 30022, 30025, 30028, 30031,
    30034, 30038, 30042, 30046, 30050, 30054, 30057, 30060, 30063, 30066, 30069,
    30072, 30075, 30078, 30081, 30084, 30087, 30091, 30095, 30099, 30103, 30107,
    30110, 30113, 30116, 30119, 30122, 30125, 30128, 30131, 30134, 30137, 30140,
    30144, 30148, 30152, 30156, 30172, 30175, 30178, 30182, 30186, 30190, 30194,
    30198, 30202, 30206, 30210, 30214, 30218, 30221, 30224, 30227, 30231, 30235,
    30239, 30243, 30247, 30251, 30255, 30259, 30263, 30267, 30271, 30275, 30281,
    30284, 30290, 30293, 30296, 30299, 30303, 30307, 30311, 30315, 30319, 30323,
    30327, 30331, 30335, 30338, 30341, 30344, 30347, 30350, 30356, 30359, 30363,
    30367, 30371, 30374, 30377, 30380, 30383, 30386, 30392, 30396, 30400, 30404,
    30408, 30412, 30416, 30420, 30424, 30428, 30431, 30434, 30437, 30446, 30449,
    30453, 30457, 30461, 30465, 30469, 30473, 30477, 30481, 30505, 30518, 30521,
    30524, 30530, 30533, 30536, 30540, 30544, 30548, 30552, 30556, 30560, 30564,
    30568, 30572, 30576, 30580, 30584, 30587, 30590, 30593, 30596, 30599, 30617,
    30621, 30625, 30629, 30633, 30637, 30641, 30645, 30649, 30653, 30657, 30661,
    30677, 30683, 30687, 30691, 30695, 30711, 30735, 30739, 30743, 30759, 30783,
    30801, 30811, 30821, 30851, 31041, 31191, 31201, 31211, 31231, 31351, 31361,
    31371,
)

PREMIUM_FRAGMENTS = (
    10103, 10111, 10204, 10212, 10304, 10312, 10404, 10502, 10504, 10602, 10604,
)

MATERIAL_5000 = (
    3001, 3005, 4001, 4005, 4009,
)

MATERIAL_10000 = (
    3002, 3006, 4002, 4006, 4010, 5006, 5010, 5014, 5018, 5022, 6002,
    8002, 8003, 8006, 8102, 3131,
)

MATERIAL_3500 = (
    5005, 5009, 5013, 5017, 5021,
)

DRESS_6888 = (
    50001, 50018, 50019, 50020, 50027, 50029, 50030, 50031, 50033, 50035, 50040,
    50041, 50042, 50047, 50048, 50049, 50050, 50051, 50052, 50056,
)

DRESS_1888 = (
    50002, 50010, 50015, 50017, 50021, 50034,
)

GEAR_50000 = (
    20001, 20004, 20007, 20010, 20013, 20041, 20044, 20047, 20050, 20053, 20081,
    20084, 20087, 20090, 20093, 20124, 20127, 20130, 20133, 20168, 20445, 20448,
    30001, 30004, 30007, 30010, 30013, 30016, 30054, 30057, 30060, 30063, 30066,
    30069, 30107, 30110, 30113, 30116, 30119, 30122, 30344, 30347, 30350,
)

GEAR_100000 = (
    20016, 20019, 20022, 20056, 20059, 20062, 20096, 20099, 20102, 20136, 20139,
    20142, 20206, 20227, 20248, 20285, 20319, 20334, 20350, 20372, 20382, 20385,
    20392, 20451, 20454, 20457, 20671, 20711, 20721, 30019, 30022, 30025, 30028,
    30031, 30072, 30075, 30078, 30081, 30084, 30125, 30128, 30131, 30134, 30137,
    30218, 30221, 30224, 30275, 30281, 30290, 30293, 30296, 30335, 30338, 30341,
    30356, 30371, 30374, 30377, 30380, 30383, 30386, 30518, 30521, 30524, 30530,
    30533, 30584, 30587, 30590, 31191, 31201, 31211, 31231,
)

GEAR_888 = (
    30190, 30194, 30198, 30202, 30206, 30210, 30214, 30284, 30437, 30446, 30677,
    30683, 30783,
)


FIXED = {1: MATERIALS, 2: FRAGMENTS, 3: WEAPONS, 4: STIGMATA, 5: DRESSES,
         6: EXCHANGE, 7: SOUVENIRS, 8: TOOLS}
OPTIONS = {**FIXED, 3: WEAPON_OPTIONS, 4: STIGMA_OPTIONS,
           6: tuple(dict.fromkeys(EXCHANGE + WEAPON_OPTIONS + STIGMA_OPTIONS))}
# Preserve the original recipe IDs consumed by challenge missions 91015/91024.
RECIPES = {105: (30084, 1, ((7032, 48),)),
           208: (10211, 3, ((5534, 1), (5533, 1), (5555, 8))),
           9225: (1101, 1, ((9101, 400),))}


def identity(sid, item):
    return 1000000 + sid * 100000 + item


def terms(sid, item):
    """Quantity, coins, crystals."""
    if sid == 1:
        coins = (10000 if item in MATERIAL_10000 else 5000 if item in MATERIAL_5000
                 else 3500 if item in MATERIAL_3500 else 500)
        return 100, coins, 0
    if sid == 2:
        return (20, 0, 100) if item in PREMIUM_FRAGMENTS else (20, 20000, 0)
    if sid in (3, 4):
        if item in GEAR_50000 or item in GEAR_100000:
            return 1, 50000 if item in GEAR_50000 else 100000, 0
        return 1, 0, 888 if item in GEAR_888 else 1000
    if sid == 5:
        if item in DRESS_6888 or item in DRESS_1888:
            return 1, 0, 6888 if item in DRESS_6888 else 1888
        return 1, 188888, 0
    if sid == 6:
        return 1, 0, 6000
    return 1, 1 if sid == 7 else 5, 0


def definitions():
    """Shared numeric rows for the two Unity resources and native provider."""
    result = {}
    for sid, items in OPTIONS.items():
        for item in items:
            gid = identity(sid, item)
            qty, coins, crystals = terms(sid, item)
            limited = sid == 5 or (sid == 7 and item in ONCE)
            row = dict(ID=gid, ItemID=item, ItemNum=qty, ItemLevel=int(20000 <= item < 40000),
                       SCoinCost=coins, HCoinCost=crystals, MCoinCost=0,
                       PriceRateID=10, Discount=10000, IsSuperWorth=0,
                       MaxBuyType=int(limited), MaxBuyTimes=1 if limited else DAILY_LIMIT)
            for n in range(1, 6):
                row[f'CostItemId{n}'] = row[f'CostItemNum{n}'] = 0
            if gid in result or not 0 < item < 100000:
                raise ValueError(f'duplicate or invalid shop item {sid}/{item}')
            result[gid] = row
    return result


def prepare(original, materials, weapons, stigmata, fragments, dresses):
    goods = {}
    for gid, row in definitions().items():
        item = row['ItemID']
        if sum(item in t for t in (materials, weapons, stigmata, fragments, dresses)) != 1:
            raise ValueError(f'missing or ambiguous B24 shop item {item}')
        if item in materials and int(materials[item]['quantityLimit']) < row['ItemNum']:
            raise ValueError(f'oversized shop stack {item}')
        if gid in original:
            raise ValueError(f'B24 shop id collision {gid}')
        goods[gid] = {k: str(v) for k, v in row.items()}
    for gid, (item, qty, costs) in RECIPES.items():
        row = original[gid]
        actual = tuple((int(row[f'CostItemId{i}']), int(row[f'CostItemNum{i}']))
                       for i in range(1, 6) if int(row[f'CostItemId{i}']))
        if (int(row['ItemID']), int(row['ItemNum']), actual) != (item, qty, costs) or any(
                int(row[k]) for k in ('HCoinCost', 'SCoinCost', 'MCoinCost')):
            raise ValueError(f'changed B24 exchange recipe {gid}')
        goods[gid] = dict(row, MaxBuyType='1')
    return goods


def defaults(sid, runtime):
    items = FIXED[sid]
    if sid == 6:
        start = runtime.get('exchange_offset', 0) % len(items)
        items = (items[start:] + items[:start])[:8]
    return [identity(sid, item) for item in items] + (list(RECIPES) if sid == 8 else [])


def migrate(runtime, ctx):
    """Translate legacy absolute positions into the same GM group and ordinal."""
    if runtime.get('shelf_version') == 1:
        return
    old = runtime.get('slots', {})
    mapped = {}
    for sid in (3, 4, 6):
        legacy = ctx['legacy_shop_ids'][sid]
        positions = {}
        for key, gid in old.get(str(sid), {}).items():
            if gid not in legacy:
                continue
            pos = int(key)
            item = legacy[gid]
            if sid == 3:
                weapons = ctx['shop_weapons']
                base = int(weapons[item]['baseType'])
                same = [i for i, v in enumerate(list(legacy.values())[:32])
                        if int(weapons[v]['baseType']) == base]
                if pos not in same or same.index(pos) >= 5:
                    continue
                pos = (base - 1) * 5 + same.index(pos)
            if 0 <= pos < len(defaults(sid, runtime)) and item in OPTIONS[sid]:
                positions[str(pos)] = identity(sid, item)
        if positions:
            mapped[str(sid)] = positions
    if old:
        runtime['legacy_slots'] = old
    runtime.update(shelf_version=1, slots=mapped)


def display(sid, runtime):
    slots = defaults(sid, runtime)
    for key, gid in runtime.get('slots', {}).get(str(sid), {}).items():
        index = int(key)
        if not 0 <= index < len(slots) or gid not in CANDIDATES[sid]:
            continue
        # A legacy choice may now be a default in another slot.
        if gid in slots:
            slots[slots.index(gid)] = slots[index]
        slots[index] = gid
    return slots


CANDIDATES = {sid: tuple(identity(sid, item) for item in items)
              + (tuple(RECIPES) if sid == 8 else ()) for sid, items in OPTIONS.items()}


def counter(state, runtime, sid, gid, row):
    key = f'{sid}:{gid}'
    if gid == 9225:
        return runtime.get('weekly_records', {}).get(key, 0)
    if sid == 5 or (sid == 7 and int(row['ItemID']) in ONCE):
        if sid == 5 and any(int(row['ItemID']) in a.get('dress_list', ())
                            for a in state['avatar_list']):
            return 1
        return runtime.get('buy_records', {}).get(key, 0)
    return runtime.get('daily_records', {}).get(key, 0)
