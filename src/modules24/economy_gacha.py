"""SEA 2.4 mission snapshot handling.

The 2.4 serializer evidence is in bridge_schema24.GetMissionDataRsp. Reward
and progression logic is deliberately not inferred from the 1.9 wire format.
"""
from proto24 import decode, encode
from modules24 import business_clock24

MODULE_NAME = "economy_gacha"


class InventoryFull(ValueError):
    """A native reward cannot fit in the recipient's inventory."""

# Historical offline themes, filtered against the SEA catalog before use.
SUPPLY_THEMES = {
    'P01': (3, '尼德霍格翼爪＋叶卡捷琳娜', (20145,30046,30099,30152)),
    'P02': (3, '仿灵刀·冰昙天＋塞西莉亚', (20410,30461,30465,30469)),
    'P03': (3, '犹大的誓约＋卡莲·誓约', (20460,30404,30408,30412)),
    'P04': (3, '仿犹大·血之拥抱＋克列欧博克拉', (20464,30034,30087,30140)),
    'P05': (3, '11th圣遗物＋卡莲·颂歌', (20479,30747,30751,30755)),
    'P06': (3, '雨后誓言＋叶卡捷琳娜', (20586,30046,30099,30152)),
    'P07': (3, '异型·赫尔之弓＋莎士比亚', (20538,30042,30095,30148)),
    'P08': (3, '仿灵刀·冰昙天＋莎士比亚', (20410,30042,30095,30148)),
    'P09': (3, '百鸟问天＋特斯拉·乐队', (20651,30861,30871,30881)),
    'P10': (3, '断光之努亚达＋莫奈', (20661,31131,31141,31151)),
    'P11': (3, '残火之鸢＋绯玉丸', (20751,30771,30775,30779)),
    'P12': (3, '幽色咏叹调＋浓姬', (20570,30473,30477,30481)),
    'P13': (3, '永暮双狼＋薛定谔·乐队', (20791,30951,30961,30971)),
    'P14': (3, '仿犹大·血之拥抱＋德古拉', (20464,30629,30633,30637)),
    'E01': (5, '御神装·勿忘＋逆神巫女', (60212,60211)),
    'E02': (5, '处刑装·紫苑＋女武神·誓约', (60502,60501)),
    'E03': (5, '处刑装·紫苑＋樱火轮舞', (60502,60503)),
    'E04': (5, '异度黑核侵蚀＋银狼的黎明', (60312,60311)),
    'E05': (5, '神恩颂歌＋真炎幸魂', (60504,60213)),
    'E06': (5, '御神装·勿忘＋圣仪装·今样', (60212,60112)),
    'E07': (5, '处刑装·紫苑＋女武神·迅羽', (60502,60601)),
    'E08': (5, '影骑士·月轮＋女武神·迅羽', (60602,60601)),
    'E09': (5, '炽翎＋真炎幸魂', (60604,60213)),
    'E10': (5, '第六夜想曲＋白夜执事', (60111,60603)),
    'E11': (5, '处刑装·紫苑＋月下初拥', (60502,60511)),
}
SUPPLY_DEFAULTS = {3:'P07', 5:'E06'}

def supply_catalog(state, ctx):
    equipment = {item[0] for item in ctx['gacha_pools'].get(4, ())}
    cards = ctx.get('gacha_avatar_cards', {})
    valid = {3: equipment, 5: cards}
    result = []
    for key, (channel, name, items) in SUPPLY_THEMES.items():
        result.append({'key':key, 'channel':channel, 'name':name,
                       'items':list(items), 'available':all(i in valid[channel] for i in items)})
    return {'themes':result, 'rotation':{str(c):state.get('gacha_runtime', {}).get('rotation', {}).get(str(c), key)
                                        for c,key in SUPPLY_DEFAULTS.items()},
            'pity':dict(state.get('gacha_runtime', {}).get('pity', {})),
            'up_pity':dict(state.get('gacha_runtime', {}).get('up_pity', {}))}

def supply_switch(state, ctx, channel, target, expected):
    import secrets
    if type(channel) is not int or channel not in SUPPLY_DEFAULTS: raise ValueError('unknown supply channel')
    info = supply_catalog(state, ctx)
    if info['rotation'][str(channel)] != expected: raise ValueError('supply theme changed')
    if not any(row['key'] == target and row['channel'] == channel and row['available'] for row in info['themes']):
        raise ValueError('theme unavailable in SEA catalog')
    runtime = state.setdefault('gacha_runtime', {})
    runtime.setdefault('rotation', {})[str(channel)] = target
    runtime['seed'] = secrets.randbelow(0x7ffffffe) + 1
    return supply_catalog(state, ctx)

def supply_history(state, page=0):
    if type(page) is not int or page < 0: raise ValueError('invalid history page')
    rows = state.get('gacha_runtime', {}).get('history', [])[::-1]
    return {'page':page, 'more':len(rows) > (page+1)*10, 'rows':rows[page*10:(page+1)*10]}


def _mission_duty(state, ctx, *, create=True):
    duty = state.get('mission_duty')
    if duty is None:
        if not create:
            return {}
        duty = state['mission_duty'] = {}
    day = business_clock24.retained_date(duty.get('day'), business_clock24.today(ctx))
    week = business_clock24.week_start(day)
    for key, date_key, points, taken in (
            ('day', day, 'daily_duty_point', 'has_take_daily_duty_id_list'),
            ('week', week, 'weekly_duty_point', 'has_take_weekly_duty_id_list')):
        previous = duty.get(key)
        current = date_key.isoformat()
        if previous and previous < current:
            duty[points] = 0
            duty[taken] = []
        duty[key] = current
    return duty


def _synchronize_missions(state, ctx):
    synchronize = ctx.get('mission_synchronize')
    if callable(synchronize):
        synchronize(state, business_clock24.today(ctx))


def mission_data(state, req_bytes, ctx):
    decode("GetMissionDataReq", req_bytes)
    _synchronize_missions(state, ctx)
    duty = _mission_duty(state, ctx, create=False)
    payload = {
        "retcode": 0,
        "mission_list": [encode("Mission", row) for row in state["mission_list"]],
        "daily_duty_point": duty.get("daily_duty_point", 0),
        "has_take_daily_duty_id_list": duty.get("has_take_daily_duty_id_list", []),
        "weekly_duty_point": duty.get("weekly_duty_point", 0),
        "has_take_weekly_duty_id_list": duty.get("has_take_weekly_duty_id_list", []),
        "is_all": True,
        "is_in_activity": duty.get("is_in_activity", False),
    }
    return [(113, encode("GetMissionDataRsp", payload))]

# Configuration is supplied by the integration layer. See ROUND-14-B.md.
def _request_uints(payload):
    from proto24 import iter_fields
    result = {}
    for number, wire, value in iter_fields(payload):
        if number in (1, 2):
            if wire != 0:
                raise ValueError("wrong request wire type")
            result[number] = value
    return result


def _u(field, value):
    from proto24 import varint
    return varint(field << 3) + varint(value)


def _bytes(field, value):
    from proto24 import varint
    if not isinstance(value, bytes):
        raise TypeError("grant_reward must return an encoded SEA Reward")
    return varint((field << 3) | 2) + varint(len(value)) + value


def _grant(state, reward, ctx):
    grant = ctx.get("grant_reward")
    if not callable(grant):
        raise ValueError("missing SEA reward grant provider")
    encoded, packets = grant(state, reward)
    _bytes(2, encoded)
    if not isinstance(packets, (list, tuple)) or any(
        not isinstance(pair, (list, tuple)) or len(pair) != 2 or
        type(pair[0]) is not int or not isinstance(pair[1], bytes) for pair in packets
    ):
        raise ValueError("invalid reward synchronization packets")
    return encoded, list(packets)


def reward_error(cmd, payload):
    """Build a generic failure reply even when a request is malformed."""
    responses = {114: 115, 203: 204, 288: 289}
    if cmd not in responses:
        return []
    try:
        fields = _request_uints(payload) if cmd == 114 else _all_uints(payload)
    except (ValueError, TypeError, IndexError, OverflowError):
        fields = {}
    reply = _u(1, 1)
    if cmd == 114:
        reply += _u(3, fields.get(1, 0))
    else:
        reply += _u(2, fields.get(1, 0)) + _u(3, fields.get(2, 0))
    return [(responses[cmd], reply)]


def mission_reward(state, req_bytes, ctx):
    from copy import deepcopy
    mission_id = _request_uints(req_bytes).get(1, 0)
    work = deepcopy(state)
    _synchronize_missions(work, ctx)
    rows = [row for row in work["mission_list"] if row.get("mission_id") == mission_id]
    if len(rows) != 1 or rows[0].get("status") != 3 or rows[0].get("progress", 0) < 1:
        return [(115, _u(1, 3) + _u(3, mission_id))]
    configs = ctx.get("mission_rewards")
    if configs is None or mission_id not in configs:
        raise ValueError("missing SEA mission reward configuration")
    eligible = ctx.get("mission_eligible")
    if callable(eligible) and not eligible(work, mission_id):
        return [(115, _u(1, 3) + _u(3, mission_id))]
    reward = configs[mission_id]
    try:
        encoded, sync = _grant(work, reward, ctx)
    except InventoryFull:
        return reward_error(114, req_bytes)
    row = next(row for row in work["mission_list"] if row.get("mission_id") == mission_id)
    row["status"] = 5
    points = reward.get("duty_point", 0)
    if type(points) is not int or not 0 <= points < 2**32:
        raise ValueError("invalid duty points")
    if points:
        duty = _mission_duty(work, ctx)
        for key in ("daily_duty_point", "weekly_duty_point"):
            duty[key] = duty.get(key, 0) + points
            if duty[key] >= 2**32:
                raise ValueError("duty points overflow")
    snapshot = mission_data(work, b"", ctx)
    reply = _u(1, 0) + _bytes(2, encoded) + _u(3, mission_id)
    state.clear()
    state.update(work)
    return snapshot + [(115, reply)] + sync


def duty_reward(state, req_bytes, ctx):
    from copy import deepcopy
    request = _request_uints(req_bytes)
    duty_type, duty_id = request.get(1, 0), request.get(2, 0)
    prefix = _u(2, duty_type) + _u(3, duty_id)
    if duty_type not in (1, 2):
        return [(289, _u(1, 1) + prefix)]
    work = deepcopy(state)
    duty = _mission_duty(work, ctx)
    taken_key = ("has_take_daily_duty_id_list" if duty_type == 1
                 else "has_take_weekly_duty_id_list")
    point_key = "daily_duty_point" if duty_type == 1 else "weekly_duty_point"
    if duty_id in duty.get(taken_key, []):
        return [(289, _u(1, 3) + prefix)]
    configs = ctx.get("duty_rewards")
    if configs is None or (duty_type, duty_id) not in configs:
        raise ValueError("missing SEA duty reward configuration")
    config = configs[(duty_type, duty_id)]
    need = config["need_duty"]
    if type(need) is not int or not 0 <= need < 2**32:
        raise ValueError("invalid duty threshold")
    if duty.get(point_key, 0) < need:
        return [(289, _u(1, 3) + prefix)]
    try:
        encoded, sync = _grant(work, config["reward"], ctx)
    except InventoryFull:
        return reward_error(288, req_bytes)
    duty[taken_key] = sorted([*duty.get(taken_key, []), duty_id])
    snapshot = mission_data(work, b"", ctx)
    reply = _u(1, 0) + prefix + _bytes(4, encoded)
    state.clear()
    state.update(work)
    return snapshot + [(289, reply)] + sync


def _all_uints(payload):
    from proto24 import iter_fields
    result = {}
    for number, wire, value in iter_fields(payload):
        if wire != 0: raise ValueError('invalid integer request field')
        result[number] = value
    return result


def _empty_reward(items):
    return {'exp':0, 'scoin':0, 'hcoin':0, 'stamina':0, 'skill_point':0,
            'friends_point':0, 'duty_point':0, 'items':items}


def _spend_hcoin(main, amount):
    balance = main.get('hcoin', 0)
    paid = main.get('pay_hcoin', 0)
    free = main.get('free_hcoin', 0)
    if amount < 0 or balance < amount or min(paid, free) < 0 or paid + free > balance:
        return False
    # Older offline credits updated only the total. Unclassified value may
    # be spent as free crystals, never converted into paid entitlements.
    free += balance - paid - free
    used = min(free, amount)
    main.update(hcoin=balance - amount, free_hcoin=free - used,
                pay_hcoin=paid - (amount - used))
    return True

SHOP_NAMES = {1:'养成材料',2:'角色碎片',3:'武器',4:'圣痕',5:'服饰',6:'置换空间',7:'活动纪念',8:'玩法道具'}
SHOP_TEXT_KEYS = {identity: f'BH2018_Shop_{identity}' for identity in SHOP_NAMES}
SHOP_ICONS = {1:'1001', 2:'1002', 3:'9004', 4:'8001', 5:'1003', 6:'8004', 7:'7002', 8:'1004'}
# Distinct client shop-type keys follow the existing offline shop configuration.
SHOP_TYPES = {1: 1, 2: 5, 3: 4, 4: 8, 5: 11, 6: 7, 7: 3, 8: 9}

def _shelf_candidates(ctx, sid):
    goods = ctx['shop_goods']
    if 'shop_materials' not in ctx: return sorted(goods) if sid == 1 else []
    names = {1:('shop_materials',), 2:('shop_fragments',), 3:('shop_weapons',),
             4:('shop_stigmata',), 5:('shop_dresses',), 6:('shop_weapons','shop_stigmata'),
             7:('shop_materials',), 8:('shop_materials',)}
    return sorted(gid for gid,row in goods.items() if any(int(row['ItemID']) in ctx.get(k,{}) for k in names[sid]) and
                  (sid != 7 or int(row['ItemID']) >= 7000) and
                  (sid != 8 or ctx['shop_materials'].get(int(row['ItemID']),{}).get('ItemType') in ('gacha_item','currency_only','speedup')))

def shop_catalog(state, ctx):
    runtime = state.get('shop_runtime', {})
    result = []
    for sid,name in SHOP_NAMES.items():
        candidates = _shelf_candidates(ctx,sid)
        offset = runtime.get('exchange_offset',0) % len(candidates) if candidates and sid == 6 else 0
        slots = (candidates[offset:] + candidates[:offset])[:32]
        for index,gid in runtime.get('slots',{}).get(str(sid),{}).items():
            index = int(index)
            if 0 <= index < len(slots) and gid in candidates: slots[index] = gid
        result.append({'shop_id':sid,'name':name,'goods_ids':slots,'candidates':candidates})
    return result

def shop_switch_slot(state, ctx, shop_id, slot, goods_id, expected):
    if type(shop_id) is not int or shop_id not in SHOP_NAMES or type(slot) is not int: raise ValueError('invalid shop slot')
    row = shop_catalog(state,ctx)[shop_id-1]
    if not 0 <= slot < len(row['goods_ids']) or row['goods_ids'][slot] != expected: raise ValueError('shop slot changed')
    if goods_id not in row['candidates']: raise ValueError('goods not valid for shelf')
    if goods_id in row['goods_ids'] and goods_id != expected: raise ValueError('duplicate goods')
    state.setdefault('shop_runtime',{}).setdefault('slots',{}).setdefault(str(shop_id),{})[str(slot)] = goods_id
    return shop_catalog(state,ctx)[shop_id-1]

def _shop_records(state, ctx):
    runtime = state.setdefault('shop_runtime', {})
    today = business_clock24.today(ctx, 'shop_today')
    day = business_clock24.retained_date(runtime.get('day'), today,
                                       legacy=not runtime.get('business_clock'))
    if day == today:
        runtime['business_clock'] = True
    if runtime.get('day') != day.isoformat():
        runtime.update(day=day.isoformat(), daily_records={})
    return runtime


def shop_list(state, req_bytes, ctx):
    req = _all_uints(req_bytes)
    catalog = ctx.get('shop_goods')
    if catalog is None: raise ValueError('missing native shop catalog')
    runtime = _shop_records(state,ctx)
    shops = []
    for shelf in shop_catalog(state,ctx):
        sid, ids = shelf['shop_id'], shelf['goods_ids']
        if not ids: continue
        records = runtime.get('buy_records' if sid == 5 else 'daily_records', {})
        goods = b''.join(_bytes(5, _u(1, identity) + _u(2, records.get(f'{sid}:{identity}', 0)) +
                                _u(3, 0) + _u(4, 1)) for identity in ids)
        # Shop.is_open is a bool: SEA ProtoReader.ReadBoolean accepts only 0/1.
        shop = (_u(1, sid) + _u(2, 1) + _bytes(3, SHOP_TEXT_KEYS[sid].encode()) + _bytes(4, ('SpriteOutput/MaterialIcons/' + SHOP_ICONS[sid]).encode()) + goods +
                _u(6, 0) + _u(7, 0) + _u(9, 0) + _u(10, 0) + _u(11, SHOP_TYPES[sid]) +
                _bytes(14, shelf['name'].encode()) + _u(15, 1) +
                b''.join(_u(16, identity) for identity in ids) + _u(19, 0) + _u(21, 0) + _u(22, 1))
        shops.append(_bytes(2,shop))
    return [(202, _u(1, 0) + b''.join(shops) + _u(3, int(bool(req.get(1, 0)))))]


def buy_goods(state, req_bytes, ctx):
    from copy import deepcopy
    req = _all_uints(req_bytes)
    sid, gid = req.get(1, 0), req.get(2, 0)
    row = ctx.get('shop_goods', {}).get(gid)
    if sid not in SHOP_NAMES or row is None or gid not in shop_catalog(state,ctx)[sid-1]['goods_ids'] or req.get(3, 0) or req.get(4, 0):
        return [(204, _u(1, 1) + _u(2, sid) + _u(3, gid))]
    work = deepcopy(state)
    runtime = _shop_records(work,ctx)
    records = runtime.setdefault('buy_records' if sid == 5 else 'daily_records', {})
    record_key = f'{sid}:{gid}'
    count = records.get(record_key, 0)
    max_type, max_times = int(row['MaxBuyType']), int(row['MaxBuyTimes'])
    if max_type and max_times and count >= max_times:
        return [(204, _u(1, 3) + _u(2, sid) + _u(3, gid))]
    main = work['main']
    cost = {key:int(row[column]) for key,column in (('scoin','SCoinCost'),('hcoin','HCoinCost'),('mcoin','MCoinCost'))}
    costs = {}
    for i in range(1, 6):
        identity, num = int(row[f'CostItemId{i}']), int(row[f'CostItemNum{i}'])
        if identity and num: costs[identity] = costs.get(identity, 0) + num
    materials = {entry['id']:entry for entry in work['material_list']}
    if (any(main.get(key, 0) < amount for key,amount in cost.items()) or
            any(materials.get(identity, {}).get('num', 0) < num for identity,num in costs.items())):
        return [(204, _u(1, 2) + _u(2, sid) + _u(3, gid))]
    main['scoin'] -= cost['scoin']; main['mcoin'] -= cost['mcoin']
    if cost['hcoin'] and not _spend_hcoin(main, cost['hcoin']):
        return [(204, _u(1, 2) + _u(2, sid) + _u(3, gid))]
    for identity, num in costs.items(): materials[identity]['num'] -= num
    identity, level, num = int(row['ItemID']), int(row['ItemLevel']), int(row['ItemNum'])
    try:
        _, sync = _grant(work, _empty_reward([(identity,level,num)]), ctx)
    except InventoryFull:
        return reward_error(203, req_bytes)
    records[record_key] = count + 1
    reply = b''.join(_u(i,v) for i,v in enumerate((0,sid,gid,count+1,identity,level,num),1))
    state.clear(); state.update(work)
    return [(204, reply)] + sync


def refresh_shop(state, req_bytes, ctx):
    req = _all_uints(req_bytes)
    candidates = _shelf_candidates(ctx, 6)
    if req.get(1) != 6 or not candidates: return [(206, _u(1, 1))]
    runtime = _shop_records(state,ctx)
    runtime['exchange_offset'] = (runtime.get('exchange_offset',0) + 32) % len(candidates)
    runtime.setdefault('slots',{}).pop('6',None)
    return [(206, _u(1, 0))] + shop_list(state,b'',ctx)


def gacha_display(state, req_bytes, ctx):
    import secrets
    req = _all_uints(req_bytes)
    if 'gacha_pools' not in ctx: raise ValueError('missing native gacha catalog')
    runtime = state.setdefault('gacha_runtime', {})
    seed = runtime.setdefault('seed', secrets.randbelow(0x7ffffffe) + 1)
    def common(title, image, detail='十次内至少获得一件四星装备'):
        return (_bytes(1, b'') + _bytes(2, image.encode()) + _bytes(3, title.encode()) +
                _bytes(4, '装备补给'.encode()) + _bytes(8, detail.encode()))
    standard = _bytes(1, common('标配补给', 'SpriteOutput/GachaImg/IconZJ', '十次内至少获得一件四星装备或角色卡')) + _u(2, 280) + _u(3, 1101)
    friend = _bytes(1, common('友情补给', '')) + _u(2, 10)
    equip = _bytes(1, common('装备补给', 'SpriteOutput/GachaImg/IconZB')) + _u(2, 280) + _u(3, 1105)
    rotation = supply_catalog(state, ctx)
    focused_key, expansion_key = (rotation['rotation'][str(c)] for c in (3,5))
    enabled = {r['key']:r['available'] for r in rotation['themes']}
    images = ctx.get('gacha_supply_images', {})
    focused = b''
    expansion = b''
    if enabled.get(focused_key):
        focused = _bytes(1, common(SUPPLY_THEMES[focused_key][1], images.get(focused_key, 'SpriteOutput/GachaImg/IconZB'))) + _u(2,280) + _u(3,1102) + _u(4,2147483647) + _u(5,1)
    if enabled.get(expansion_key):
        expansion = (_bytes(1, common(SUPPLY_THEMES[expansion_key][1], images.get(expansion_key, 'SpriteOutput/GachaImg/IconZJ'))) +
                     _u(2,280) + _u(3,1103) + _u(4,1103) + _u(5,1) + _u(6,1) +
                     _u(7,2147483647) + _u(8,1) + _u(9,5))
    reply = (_u(1, 0) + _bytes(2, standard) + _bytes(3, friend) + _u(8, seed) +
             _bytes(10, equip) + _u(11, int(bool(req.get(1, 0)))))
    if focused: reply += _bytes(4, focused)
    if expansion: reply += _bytes(6, expansion)
    if 2 in req: reply += _u(12, req[2])
    return [(63, reply)]


def _grant_avatar_item(state, item, ctx):
    """Apply one native card/fragment and return duplicate-card split count."""
    identity, level, count = item
    cards = ctx.get('gacha_avatar_cards', {})
    fragments = ctx.get('gacha_avatar_fragments', {})
    meta = cards.get(identity) or fragments.get(identity)
    if meta is None:
        raise ValueError('unknown avatar item')
    aid = int(meta['avatarID'])
    matches = [a for a in state['avatar_list'] if a['avatar_id'] == aid]
    if len(matches) > 1:
        raise ValueError('duplicate avatar')
    avatar = matches[0] if matches else None
    fragment_id = int(meta['avatarFragmentID'])
    if identity in cards and avatar and avatar.get('star', 0):
        star = ctx['gacha_avatar_stars'].get((aid, avatar['star']))
        if not star: raise ValueError('missing duplicate card conversion')
        split = int(star['recountFragment'])
        if split <= 0: raise ValueError('invalid duplicate card conversion')
        count = split
    else:
        split = 0
    if identity in fragments or split:
        limit = int(ctx['gacha_fragment_rows'][fragment_id]['quantityLimit'])
        if avatar is None:
            avatar = {'avatar_id': aid, 'star': 0, 'level': 1, 'exp': 0,
                      'fragment': 0, 'touch_goodfeel': 0, 'stage_goodfeel': 0}
            state['avatar_list'].append(avatar)
        if count <= 0:
            raise ValueError('invalid avatar fragment count')
        if avatar.get('fragment', 0) + count > limit:
            raise InventoryFull('avatar fragment limit')
        avatar['fragment'] = avatar.get('fragment', 0) + count
        return split
    if count != 1:
        raise ValueError('invalid avatar card count')
    if len(state['weapon_list']) + len(state['stigmata_list']) >= state['main']['equipment_size_limit']:
        raise InventoryFull('equipment capacity exceeded')
    used = {x['unique_id'] for key in ('weapon_list', 'stigmata_list') for x in state[key]}
    uid = max(used, default=0) + 1
    if uid > 0xffffffff: raise ValueError('equipment uid exhausted')
    state['weapon_list'].append({'unique_id': uid, 'id': int(meta['initialWeapon']), 'level': 1, 'exp': 0})
    if avatar is None:
        avatar = {'avatar_id': aid, 'fragment': 0}
        state['avatar_list'].append(avatar)
    avatar.update(star=int(meta['unlockStar']), level=1, exp=0, weapon_unique_id=uid,
                  touch_goodfeel=0, stage_goodfeel=0)
    return 0


def gacha(state, req_bytes, ctx):
    from copy import deepcopy
    import secrets
    req = _all_uints(req_bytes)
    kind, count = req.get(1, 0), req.get(2, 0)
    pools = ctx.get('gacha_pools', {})
    if kind not in (1, 2, 3, 5, 10) or count not in (1, 10) or req.get(4) != state.get('gacha_runtime', {}).get('seed'):
        return [(59, _u(1, 1))]
    if not all(pools.get(rarity) for rarity in (2, 3, 4)): raise ValueError('incomplete native gacha pool')
    work = deepcopy(state); main = work['main']
    ticket_id = {2:1101, 3:1102, 5:1103, 10:1105}.get(kind)
    theme = None
    if kind in SUPPLY_DEFAULTS:
        info = supply_catalog(work, ctx)
        key = info['rotation'][str(kind)]
        if not any(r['key']==key and r['available'] for r in info['themes']): return [(59,_u(1,1))]
        theme = (key, SUPPLY_THEMES[key][2])
    if kind == 1:
        if main.get('friends_point', 0) < 10 * count: return [(59, _u(1, 2))]
        main['friends_point'] -= 10 * count
    elif req.get(3, 0):
        if not _spend_hcoin(main, 280 * count): return [(59, _u(1, 6))]
    else:
        ticket = next((row for row in work['material_list'] if row['id'] == ticket_id), None)
        if ticket is None or ticket['num'] < count: return [(59, _u(1, 3))]
        ticket['num'] -= count
    runtime = work['gacha_runtime']; pity = runtime.setdefault('pity', {}).get(str(kind), 0)
    up_pity = runtime.setdefault('up_pity', {}).get(str(kind), 0)
    pulled = []
    for _ in range(count):
        pity += 1
        roll = secrets.randbelow(100)
        rarity = 4 if pity >= 10 or (theme and up_pity + 1 >= (50 if kind == 3 else 100)) or roll < 10 else (3 if roll < 45 else 2)
        if rarity == 4: pity = 0
        pool = list(pools[rarity])
        if kind == 2 and rarity == 4:
            pool += [(identity, 1, 1) for identity in sorted(ctx.get('gacha_avatar_cards', {}))]
        if kind == 2 and rarity == 3:
            pool += [(identity, 0, 1) for identity in sorted(ctx.get('gacha_avatar_fragments', {}))]
        if theme:
            up_pity += 1
            if rarity == 4 and (up_pity >= (50 if kind == 3 else 100) or secrets.randbelow(2) == 0):
                pool = [(identity, 1, 1) for identity in theme[1]]
                up_pity = 0
        pulled.append((pool[secrets.randbelow(len(pool))], rarity))
    runtime['pity'][str(kind)] = pity
    if theme: runtime['up_pity'][str(kind)] = up_pity
    runtime['seed'] = secrets.randbelow(0x7ffffffe) + 1
    ordinary = []
    splits = []
    avatar_changed = False
    for item, rarity in pulled:
        if item[0] in ctx.get('gacha_avatar_cards', {}) or item[0] in ctx.get('gacha_avatar_fragments', {}):
            splits.append(_grant_avatar_item(work, item, ctx))
            avatar_changed = True
        else:
            splits.append(0)
            ordinary.append(item)
    _, sync = _grant(work, _empty_reward(ordinary), ctx)
    if avatar_changed:
        from modules24.avatar_equip import _snapshot
        sync.insert(0, (25, _snapshot(work)))
    # Record only a successful transaction, before committing its state.
    if kind == 2:
        runtime['mission_13004_progress'] = runtime.get('mission_13004_progress', 0) + count
    runtime.setdefault('history', []).extend({'channel':kind, 'theme':theme[0] if theme else '',
                                              'item_id':item[0], 'rarity':rarity}
                                             for item,rarity in pulled)
    mission_sync = ctx.get('mission_synchronize')
    mission_packets = []
    if callable(mission_sync):
        before = [dict(row) for row in work.get('mission_list', [])]
        _synchronize_missions(work, ctx)
        if work.get('mission_list', []) != before:
            mission_packets = mission_data(work, b'', ctx)
    reply = _u(1, 0) + b''.join(_bytes(2, _u(1,item[0]) + _u(2,item[1]) + _u(3,item[2]) +
                                       _u(4,split) + _u(5,int(rarity == 4)))
                                  for (item,rarity),split in zip(pulled,splits)) + _u(4,runtime['seed'])
    state.clear(); state.update(work)
    return [(59, reply)] + sync + mission_packets


def gacha_discounts(state, req_bytes, ctx):
    # This local pool has no ticket discounts. SEA writer 0xb1a7fc:
    # tag 1 retcode, repeated tag 2 discount_info_list.
    _all_uints(req_bytes)
    return [(852, _u(1, 0))]


HANDLED_CMDS = (58, 62, 112, 114, 201, 203, 205, 288, 851)


def register(registry, helpers):
    registry[851] = gacha_discounts
    registry[58] = gacha
    registry[62] = gacha_display
    registry[112] = mission_data
    registry[114] = mission_reward
    registry[201] = shop_list
    registry[203] = buy_goods
    registry[205] = refresh_shop
    registry[288] = duty_reward
