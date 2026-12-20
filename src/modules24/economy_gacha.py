"""SEA 2.4 mission snapshot handling.

The 2.4 serializer evidence is in bridge_schema24.GetMissionDataRsp. Reward
and progression logic is deliberately not inferred from the 1.9 wire format.
"""
from proto24 import decode, encode
from modules24 import business_clock24, shop24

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
        "daily_duty_point": duty.get("daily_duty_point", 0),
        "has_take_daily_duty_id_list": duty.get("has_take_daily_duty_id_list", []),
        "weekly_duty_point": duty.get("weekly_duty_point", 0),
        "has_take_weekly_duty_id_list": duty.get("has_take_weekly_duty_id_list", []),
        "is_all": True,
        "is_in_activity": duty.get("is_in_activity", False),
    }
    if ctx.get('steps'):
        from modules24.progress24 import project_missions
        payload['challenge_mission'] = project_missions(state,ctx)
    payload['mission_list'] = [encode('Mission',r) for r in state['mission_list']]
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
    rid = None
    if ctx.get('steps'):
        from modules24.progress24 import project_missions, mission_reward_id
        project_missions(work,ctx)
        rid = mission_reward_id(work,ctx,mission_id)
        if rid == 0:
            return [(115,_u(1,3)+_u(3,mission_id))]
    rows = [row for row in work["mission_list"] if row.get("mission_id") == mission_id]
    if len(rows) != 1 or rows[0].get("status") != 3 or rows[0].get("progress", 0) < 1:
        return [(115, _u(1, 3) + _u(3, mission_id))]
    configs = ctx.get("mission_rewards")
    if rid is None and (configs is None or mission_id not in configs):
        raise ValueError("missing SEA mission reward configuration")
    eligible = ctx.get("mission_eligible")
    if rid is None and callable(eligible) and not eligible(work, mission_id):
        return [(115, _u(1, 3) + _u(3, mission_id))]
    reward = ctx['resolve_reward'](rid) if rid else configs[mission_id]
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
    if ctx.get('minute'):
        from modules24 import minute_training
        snapshot += minute_training.changes(state, work, ctx)
    reply = _u(1, 0) + _bytes(2, encoded) + _u(3, mission_id)
    if ctx.get('growth_catalog') and ctx.get('roll_tasks'):
        from modules24 import dormitory24 as dorm
        affected = {a for a, tasks in ctx['roll_tasks'].items()
                    if any(mid == mission_id for mid, _ in tasks)}
        if affected:
            affected &= dorm._unlocked_qavatars(work,ctx['growth_catalog'])
            if affected:
                snapshot.insert(0,(744,dorm.encode('GetAvatarRollDataRsp',dict(
                    retcode=0,is_all=False,roll_list=[dorm._roll_wire(work,a,ctx) for a in sorted(affected)]))))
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

def shop_catalog(state, ctx):
    runtime = dict(state.get('shop_runtime', {}))
    shop24.migrate(runtime, ctx)
    return [dict(shop_id=sid, name=name, goods_ids=shop24.display(sid, runtime),
                 candidates=list(shop24.CANDIDATES[sid])) for sid, name in SHOP_NAMES.items()]


def shop_switch_slot(state, ctx, shop_id, slot, goods_id, expected):
    if type(shop_id) is not int or shop_id not in SHOP_NAMES or type(slot) is not int: raise ValueError('invalid shop slot')
    row = shop_catalog(state,ctx)[shop_id-1]
    if not 0 <= slot < len(row['goods_ids']) or row['goods_ids'][slot] != expected: raise ValueError('shop slot changed')
    if goods_id not in row['candidates']: raise ValueError('goods not valid for shelf')
    if goods_id in row['goods_ids'] and goods_id != expected: raise ValueError('duplicate goods')
    if shop_id not in (3, 4, 6):
        raise ValueError('fixed shelf')
    if shop_id == 3:
        item = int(ctx['shop_goods'][goods_id]['ItemID'])
        if int(ctx['shop_weapons'][item]['baseType']) != slot // 5 + 1:
            raise ValueError('wrong weapon group')
    runtime = state.setdefault('shop_runtime', {})
    shop24.migrate(runtime, ctx)
    slots = row['goods_ids']
    slots[slot] = goods_id
    runtime['slots'][str(shop_id)] = {str(i): gid for i, gid in enumerate(slots)}
    return shop_catalog(state,ctx)[shop_id-1]

def _shop_records(state, ctx):
    runtime = state.setdefault('shop_runtime', {})
    shop24.migrate(runtime, ctx)
    today = business_clock24.today(ctx, 'shop_today')
    day = business_clock24.retained_date(runtime.get('day'), today,
                                       legacy=not runtime.get('business_clock'))
    if day == today:
        runtime['business_clock'] = True
    if runtime.get('day') != day.isoformat():
        runtime.update(day=day.isoformat(), daily_records={})
    week = business_clock24.week_start(day).isoformat()
    if runtime.get('week') != week:
        runtime.update(week=week, weekly_records={})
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
        goods = b''
        for identity in ids:
            row = catalog[identity]
            # Old unrestricted counters can exceed the client price table.
            # Project the sold-out value only. Keep the saved ledger intact.
            count = min(shop24.counter(state, runtime, sid, identity, row),
                        int(row['MaxBuyTimes']))
            period = 3 if identity == 9225 else 2 if identity in (105, 208) else 1
            goods += _bytes(5, _u(1, identity) + _u(2, count) +
                            _u(3, int(sid == 6)) + _u(4, period))
        # Shop.is_open is a bool: SEA ProtoReader.ReadBoolean accepts only 0/1.
        shop = (_u(1, sid) + _u(2, 1) + _bytes(3, SHOP_TEXT_KEYS[sid].encode()) + _bytes(4, ('SpriteOutput/MaterialIcons/' + SHOP_ICONS[sid]).encode()) + goods +
                _u(6, 0) + _u(7, 0) + _u(9, 0) + _u(10, 9999 if sid == 6 else 0) + _u(11, SHOP_TYPES[sid]) +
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
    period = ('weekly_records' if gid == 9225 else
              'buy_records' if sid in (5, 7) and int(row['MaxBuyType']) else 'daily_records')
    records = runtime.setdefault(period, {})
    record_key = f'{sid}:{gid}'
    count = shop24.counter(work, runtime, sid, gid, row)
    max_times = int(row['MaxBuyTimes'])
    if max_times and count >= max_times:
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
    if costs.get(7032) and identity in ctx.get('shop_stigmata',{}):
        work.setdefault('extra_progress',{})['fragment_exchange'] = 1
    if gid==208 and identity==10211:
        totals = work.setdefault('openworld_runtime',dict(cycle=1,avatars=[],active=None)).setdefault('exchange_counts',{})
        totals[str(gid)] = totals.get(str(gid),0)+1
    records[record_key] = count + 1
    reply = b''.join(_u(i,v) for i,v in enumerate((0,sid,gid,count+1,identity,level,num),1))
    state.clear(); state.update(work)
    return [(204, reply)] + sync


def refresh_shop(state, req_bytes, ctx):
    req = _all_uints(req_bytes)
    candidates = shop24.EXCHANGE
    if req.get(1) != 6 or not candidates: return [(206, _u(1, 1))]
    runtime = _shop_records(state,ctx)
    runtime['exchange_offset'] = (runtime.get('exchange_offset',0) + 8) % len(candidates)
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
        from modules24.player_actions import wish_data
        focused = _bytes(1, common(SUPPLY_THEMES[focused_key][1], images.get(focused_key, 'SpriteOutput/GachaImg/IconZB'))) + _u(2,280) + _u(3,1102) + _u(4,2147483647) + _u(5,1)
        focused += wish_data(state,ctx)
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


# Offline exchange amounts mirror server19_exchange. The SEA client supplies
# no server price table. Keep its 9999 display ceiling as a real daily counter.
_EXCHANGES = {12: ('scoin',100,100000), 16: ('stamina',100,100), 52: ('skill_point',10,20)}
_EXCHANGE_LIMIT = 9999


def exchange(state, raw, ctx, cmd):
    from modules24.native_missions import record_growth_event
    def reply(code):
        return [(cmd+1,_u(1,code))]
    if raw:
        return reply(1)
    info = cmd in _EXCHANGES
    key, cost, amount = _EXCHANGES[cmd if info else cmd-2]
    today = business_clock24.today(ctx)
    runtime = state.get('exchange_runtime',{})
    day = business_clock24.retained_date(runtime.get('day'),today).isoformat()
    if runtime.get('day') != day:
        runtime = {'day':day}
    used = runtime.get(key,0)
    if type(used) is not int or used<0:
        return reply(1)
    if info:
        return [(cmd+1,_u(1,0)+_u(2,max(0,_EXCHANGE_LIMIT-used))+_u(3,_EXCHANGE_LIMIT)
                 +_u(4,cost)+_u(5,amount))]
    if used>=_EXCHANGE_LIMIT:
        return reply(3)
    main = state['main']
    current = main[key]
    if key=='scoin' and current+amount>business_clock24.SCOIN_LIMIT:
        return reply(1)
    if key=='stamina' and current+amount>999:
        return reply(4)
    if key=='skill_point' and current>=main['skill_point_limit']:
        return reply(4)
    if not _spend_hcoin(main,cost):
        return reply(2)
    runtime[key] = used+1
    state['exchange_runtime'] = runtime
    main[key] = current+amount
    fields = {k:main[k] for k in ('hcoin','pay_hcoin','free_hcoin',key)}
    if key=='skill_point':
        if main[key]>=main['skill_point_limit']:
            main['skill_point_recover_left_time'] = 0
        for field in ('skill_point_limit','skill_point_recover_left_time','skill_point_recover_config_time'):
            fields[field] = main[field]
    update = encode('GetMainDataRsp',dict(retcode=0,is_all=False,**fields))
    result = _u(1,0)+_u(2,cost)+_u(3,amount)
    packets = [(11,update)]
    if key=='scoin':
        result += _u(4,1)
        if 38060 in ctx.get('mission_rewards',{}):
            record_growth_event(state,'scoin_exchange',today)
            packets += mission_data(state,b'',ctx)
    return packets+[(cmd+1,result)]


_LOG_TAGS = {2:2, 3:3, 5:4, 10:8}
_UP_LIMIT = {3:50, 5:100}
_TIER_WEIGHTS = ((4,10),(3,35),(2,55))


def _draw_pool(ctx, kind, rarity):
    pool = list(ctx['gacha_pools'][rarity])
    if kind==2 and rarity==4:
        pool.extend((identity,1,1) for identity in sorted(ctx.get('gacha_avatar_cards',{})))
    if kind==2 and rarity==3:
        pool.extend((identity,0,1) for identity in sorted(ctx.get('gacha_avatar_fragments',{})))
    return pool


def _theme(state, ctx, kind):
    if kind not in SUPPLY_DEFAULTS:
        return None
    info = supply_catalog(state,ctx)
    key = info['rotation'][str(kind)]
    if not any(r['key']==key and r['channel']==kind and r['available'] for r in info['themes']):
        return None
    return key, SUPPLY_THEMES[key][2]


def _draw_weights(kind, pity, up_pity):
    guaranteed = kind in _UP_LIMIT and up_pity+1>=_UP_LIMIT[kind]
    tiers = ((4,100),) if pity+1>=10 or guaranteed else _TIER_WEIGHTS
    return tiers, (100 if guaranteed else 50 if kind in _UP_LIMIT else 0)


def _gacha_item(item, rarity, split):
    # SEA checks split_fragment_numSpecified, even when the value is zero.
    # New cards and ordinary items must omit tag 4 in results and history.
    return (_u(1,item[0])+_u(2,item[1])+_u(3,item[2])+
            (_u(4,split) if split else b'')+_u(5,int(rarity==4)))


def gacha_log(state, raw, ctx):
    if raw:
        return [(323,_u(1,1))]
    counts = {}
    body = bytearray(_u(1,0))
    for row in reversed(state.get('gacha_runtime',{}).get('history',[])):
        tag = _LOG_TAGS.get(row.get('channel'))
        if not tag or counts.get(tag,0)>=10 or not row.get('item_id'):
            continue
        # Older local draws have no wall time. Do not stamp them as new draws.
        if not row.get('time'):
            continue
        stamp = _u(1,row['time'])
        item = (row['item_id'],row.get('level',1),row.get('num',1))
        wire = _gacha_item(item,row['rarity'],row.get('split',0))
        wire += _u(6,0)+_u(7,0)+_u(8,0)
        body.extend(_bytes(tag,stamp+_bytes(2,wire)))
        counts[tag] = counts.get(tag,0)+1
    return [(323,bytes(body))]


def _probability_rows(state, ctx, kind, theme):
    from collections import Counter
    from fractions import Fraction
    runtime = state.get('gacha_runtime',{})
    tiers, up = _draw_weights(kind,runtime.get('pity',{}).get(str(kind),0),
                               runtime.get('up_pity',{}).get(str(kind),0))
    cat = ctx['growth_catalog']
    for rarity, weight in tiers:
        pool = _draw_pool(ctx,kind,rarity)
        if not pool:
            raise ValueError('missing supply pool')
        chances = Counter()
        share = up if rarity==4 else 0
        for identity,_,_ in pool:
            chances[identity] += Fraction(weight*(100-share),100*len(pool))
        featured = theme[1] if share else ()
        for identity in featured:
            chances[identity] += Fraction(weight*share,100*len(featured))
        # Combining identical odds keeps the native page small. Featured
        # equipment also belongs to the ordinary pool, so add both paths first.
        groups = Counter()
        for identity,chance in chances.items():
            if not chance:
                continue
            is_up = identity in featured
            if identity in ctx['gacha_avatar_cards']:
                label = ctx['gacha_avatar_cards'][identity]['Comment'] if is_up else '角色卡'
            elif identity in ctx['gacha_avatar_fragments']:
                label = '角色碎片'
            elif identity in cat['weapondata']:
                label = cat['weapondata'][identity]['name'] if is_up else '武器'
            else:
                label = cat['stigmatadata'][identity]['name'] if is_up else '圣痕'
            groups[label,is_up,chance] += 1
        for (label,is_up,chance),count in groups.items():
            yield rarity,label,is_up,count,chance


def gacha_prob(state, raw, ctx):
    kind = _all_uints(raw).get(1,0)
    theme = _theme(state,ctx,kind)
    if kind not in (1,2,3,5,10) or (kind in SUPPLY_DEFAULTS and not theme):
        return [(563,_u(1,1)+_u(2,kind))]
    def text(tag,value):
        return _bytes(tag,str(value).encode('utf8'))
    def percent(p):
        return f'{float(p):.4f}'.rstrip('0').rstrip('.')+'%'
    body = _u(1,0)+_u(2,kind)
    totals = {}
    details = bytearray()
    for order,(star,label,up,count,each) in enumerate(_probability_rows(state,ctx,kind,theme)):
        total = each*count
        totals[star] = totals.get(star,0)+total
        content = '单项' if count==1 else f'{count}项·各{percent(each)}'
        details.extend(_bytes(4,text(1,label)+text(2,star)+text(3,content)+text(4,percent(total))
                              +_u(5,int(up))+_u(6,order)))
    for order,(star,total) in enumerate(totals.items()):
        body += _bytes(3,text(1,f'下一抽·{star}星档')+text(2,percent(total))+_u(3,order))
    return [(563,body+bytes(details))]


def gacha(state, req_bytes, ctx):
    from copy import deepcopy
    import secrets
    req = _all_uints(req_bytes)
    kind, count = req.get(1, 0), req.get(2, 0)
    pools = ctx.get('gacha_pools', {})
    if kind not in (1, 2, 3, 5, 10) or count not in (1, 10) or req.get(4) != state.get('gacha_runtime', {}).get('seed'):
        return [(59, _u(1, 1))]
    if not all(pools.get(rarity) for rarity in (2, 3, 4)): raise ValueError('incomplete native gacha pool')
    if len(state['weapon_list']) + len(state['stigmata_list']) + count > state['main']['equipment_size_limit']:
        return [(59, _u(1, 4))]
    work = deepcopy(state); main = work['main']
    ticket_id = {2:1101, 3:1102, 5:1103, 10:1105}.get(kind)
    theme = _theme(work,ctx,kind)
    if kind in SUPPLY_DEFAULTS and not theme:
        return [(59,_u(1,1))]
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
        tiers, up = _draw_weights(kind,pity,up_pity)
        roll = secrets.randbelow(100)
        for rarity,weight in tiers:
            roll -= weight
            if roll < 0:
                break
        pity = 0 if rarity==4 else pity+1
        pool = _draw_pool(ctx,kind,rarity)
        if theme:
            up_pity += 1
            if rarity == 4 and (up==100 or secrets.randbelow(100)<up):
                pool = [(identity, 1, 1) for identity in theme[1]]
                up_pity = 0
        pulled.append((pool[secrets.randbelow(len(pool))], rarity))
    runtime['pity'][str(kind)] = pity
    if theme: runtime['up_pity'][str(kind)] = up_pity
    runtime['seed'] = secrets.randbelow(0x7ffffffe) + 1
    ordinary = []
    splits = []
    avatar_changed = False
    try:
        for item, rarity in pulled:
            if item[0] in ctx.get('gacha_avatar_cards', {}) or item[0] in ctx.get('gacha_avatar_fragments', {}):
                splits.append(_grant_avatar_item(work, item, ctx))
                avatar_changed = True
            else:
                splits.append(0)
                ordinary.append(item)
        _, sync = _grant(work, _empty_reward(ordinary), ctx)
    except InventoryFull as exc:
        reason = str(exc)
        return [(59, _u(1, 8 if 'fragment' in reason else 7 if 'material' in reason else 4))]
    if avatar_changed:
        from modules24.avatar_equip import _snapshot
        sync.insert(0, (25, _snapshot(work)))
    # Record only a successful transaction, before committing its state.
    if kind == 2:
        runtime['mission_13004_progress'] = runtime.get('mission_13004_progress', 0) + count
    now = business_clock24.timestamp(ctx)
    runtime.setdefault('history', []).extend({'channel':kind, 'theme':theme[0] if theme else '',
                                              'item_id':item[0], 'rarity':rarity, 'time':now,
                                              'level':item[1], 'num':item[2], 'split':split}
                                             for (item,rarity),split in zip(pulled,splits))
    mission_sync = ctx.get('mission_synchronize')
    mission_packets = []
    if callable(mission_sync):
        before = [dict(row) for row in work.get('mission_list', [])]
        _synchronize_missions(work, ctx)
        if work.get('mission_list', []) != before:
            mission_packets = mission_data(work, b'', ctx)
    reply = _u(1, 0) + b''.join(_bytes(2, _gacha_item(item,rarity,split))
                                  for (item,rarity),split in zip(pulled,splits)) + _u(4,runtime['seed'])
    state.clear(); state.update(work)
    return [(59, reply)] + sync + mission_packets


def gacha_discounts(state, req_bytes, ctx):
    # This local pool has no ticket discounts. SEA writer 0xb1a7fc:
    # tag 1 retcode, repeated tag 2 discount_info_list.
    _all_uints(req_bytes)
    return [(852, _u(1, 0))]


def _local_drop_items(mid):
    """SEA type 2 names server drop groups, not RewardData rows.

    Use explicit client descriptions for known boxes. Equal weights and the
    one-unit fallback for unspecified quantities are offline balancing choices.
    Unknown groups fail without consuming the box.
    """
    import secrets
    if mid in (7201, 7202):
        return [(base + mid - 7201, 0, 1) for base in (5005, 5009, 5013, 5017, 5021)]
    if mid in (7211, 7212):
        return [(7210, 0, 40 if mid == 7211 else 60)]
    if mid == 7183:
        return [(i, 0, 1) for i in range(7184, 7190)]
    if mid == 7079:
        return [secrets.choice(((30649,1,1), (20368,1,1), (4012,0,2), (3008,0,2)))]
    if mid == 7080:
        if secrets.randbelow(10) == 0:
            return [(secrets.choice((30609, 20306)), 1, 1)]
        return [secrets.choice(((130609,0,1), (4008,0,2)))]
    if mid in (7165, 7166, 7167):
        return [(secrets.choice((4002, 4006, 4010)) + mid - 7165, 0, 1)]
    if 7213 <= mid <= 7216:
        return [(base + mid - 7213, 0, 1) for base in (4001,4005,4009)]
    if mid == 7071:
        return [(base + star, 0, count) for base in (4000,4004,4008)
                for star,count in ((3,5),(4,2))]
    if mid in (7018,7021,7075,7076,7077):
        stars = {7018:(3,),7021:(4,),7075:(3,4),7076:(2,3),7077:(3,4)}[mid]
        drops = [(secrets.choice((4000,4004,4008)) + secrets.choice(stars), 0, 1)]
        if mid in (7018,7021):
            drops.append((7026 if mid == 7018 else 7027, 0, 1))
        return drops
    if mid in (7242,7243):
        return [(3108,0,40 if mid == 7242 else 100)]
    if mid == 3124:
        return [(3122,0,2 + secrets.randbelow(4))]
    choices = {
        7054:(7058,), 7084:(902,9010,1006,1007,1008), 7085:(130609,130363),
        7086:tuple(range(130190,130215,4)), 7087:(130707,),
        7037:(10212,10211,7160,5550,5553,5556,5562),
        7038:(10212,10211,5552,5555,5558,5564),
        7168:(1006,1007,1008,3003,3007), 7277:(7269,7270,7271),
        7298:tuple(range(112000,112012)), 8409:(9103,),
        3121:tuple(range(3113,3121)), 3123:(3110,), 8401:(8302,8303,8002,8202),
        8402:(8102,8101,8001), 8403:(10212,10304),
    }
    return [(secrets.choice(choices[mid]), 0, 1)]


def _gift_reward(mid, spec, option, ctx):
    import secrets
    kind = int(spec['useType'])
    values = spec['paraStr'].split(',')
    if kind == 2:
        return _empty_reward(_local_drop_items(mid))
    if kind in (1,10):
        rid = int(spec['paraStr'])
    elif kind == 11:
        choices = [int(v) for v in values]
        # The 2.4 selector sends a RewardData ID, including for the first slot.
        if option not in choices:
            raise ValueError('invalid gift selection')
        rid = option
    elif kind in (3,12):
        pool = [tuple(map(int, pair.split(':'))) for pair in values]
        if not pool or any(weight <= 0 for _,weight in pool):
            raise ValueError('invalid gift weights')
        draw = secrets.randbelow(sum(weight for _,weight in pool))
        for rid, weight in pool:
            draw -= weight
            if draw < 0:
                break
    else:
        raise ValueError('unsupported material effect')
    return ctx['resolve_reward'](rid)


def use_material(state, raw, ctx):
    from copy import deepcopy
    from modules24.battle_stage import _fields, _scalar
    from modules24.native_metadata import stage_sync
    fields = _fields(raw)
    mid = _scalar(fields, 1)
    count = _scalar(fields, 2, 1)
    option = _scalar(fields, 3)
    def reply(code, rewards=b''):
        return [(252, _u(1,code) + rewards + _u(4,mid) + _u(5,count))]
    if len(fields) != len({n for n,_,_ in fields}) or any(n not in (1,2,3) for n,_,_ in fields):
        return reply(1)
    material = ctx['shop_materials'].get(mid)
    spec = ctx.get('material_uses', {}).get(int(material['useID'])) if material else None
    if not spec:
        return reply(1)
    if not 1 <= count <= max(1,int(spec['MultiUse'])):
        return reply(16)
    kind = int(spec['useType'])
    if kind != 11 and option:
        return reply(1)
    if int(spec.get('useMin') or 0) > state['main']['level']:
        return reply(7)
    candidate = deepcopy(state)
    if kind == 6:
        from modules24.player_actions import activate
        if count != 1:
            return reply(16)
        sample = int(spec['paraStr'])
        if int(ctx.get('avatarsampledata',{}).get(sample,{}).get('materialID',0)) != mid:
            return reply(1)
        result = activate(candidate,_u(1,sample),ctx)
        if isinstance(result,int):
            return reply({2:11,3:2,5:12}.get(result,1))
        packets,_ = result
        state.update(candidate)
        return [*packets,*reply(0)]
    stacks = [r for r in candidate['material_list'] if r['id'] == mid]
    if len(stacks) != 1 or stacks[0]['num'] < count:
        return reply(2)
    stacks[0]['num'] -= count
    if kind == 4:
        from modules24.battle_stage import buff_effects
        # SEA AccountBuffEffect 101/201/301 have a 72-hour cumulative limit.
        chips = {6506:(101,1),6507:(201,1),6508:(301,1),
                 6509:(101,8),6510:(201,8),6511:(301,8),6512:(101,24),6513:(101,24)}
        if mid not in chips or count != 1 or state['main']['level'] >= int(spec['useMax']):
            return reply(10)
        effect, hours = chips[mid]
        key = {101:'playerExpReward', 201:'avatarExpReward', 301:'scoinReward'}[effect]
        active = candidate.setdefault('reward_chips', {})
        now = business_clock24.timestamp(ctx)
        until = max(now, active.get(key, {}).get('until', 0)) + hours * 3600
        if until > now + 259200:
            return reply(10)
        active[key] = {'effect':effect, 'until':until}
        from modules24.avatar_equip import equipment_snapshot
        packets = equipment_snapshot(candidate, b'', ctx) + buff_effects(candidate, b'', ctx)
        state.update(candidate)
        return packets + reply(0)
    if kind == 5:
        # Local chronology already provides keys at the native unlock level.
        # Never consume the disk twice or sell the same key back to the player.
        from modules24.chronology24 import snapshot
        chapter = int(spec['paraStr'])
        row = ctx['chronology_catalog']['chapters'].get(chapter)
        if not row or state['main']['level'] < int(row['minPlayerLevel']):
            return reply(7)
        return snapshot(state,b'',ctx) + reply(0)
    if kind == 7:
        # No playable Armada matrix to receive the exploration points.
        return reply(14)
    rewards = bytearray()
    furniture = set()
    try:
        for _ in range(count):
            reward = _gift_reward(mid, spec, option, ctx)
            if not any(reward.values()):
                return reply(1)
            # The client displays only one scalar reward for a stack.
            aggregate = kind == 1 and not reward['items'] and count > 1
            if aggregate:
                reward = {key: value * count for key, value in reward.items()}
            if reward['scoin'] and candidate['main']['scoin'] + reward['scoin'] > business_clock24.SCOIN_LIMIT:
                return reply(4)
            if reward['stamina']:
                main = candidate['main']
                cap = int(ctx['growth_catalog']['playerleveldata'][main['level']]['stamina'])
                last_cost = reward['stamina'] // count if aggregate else reward['stamina']
                if (main['stamina'] + reward['stamina'] - last_cost >= cap
                        or main['stamina'] + reward['stamina'] > 999):
                    return reply(6)
            wire, _ = ctx['grant_reward_no_sync'](candidate, reward)
            if kind == 2:
                for item, level, num in reward['items']:
                    meta = next((ctx[k][item] for k in ('shop_materials','shop_weapons','shop_stigmata',
                                                          'gacha_fragment_rows') if item in ctx.get(k, {})), {})
                    rewards.extend(_bytes(3, encode('DropItem', {
                        'item_id':item,'level':level,'num':num,'rarity':int(meta.get('rarity',4))})))
            else:
                rewards.extend(_bytes(2, wire))
            if kind == 10:
                furniture.update(item for item,_,_ in reward['items'])
            if aggregate:
                break
        packets = [pair for pair in stage_sync(candidate) if pair[0] in (11,25,27)]
        if furniture:
            from modules24.dormitory24 import _sync_furniture
            packets += _sync_furniture(candidate, furniture)
    except InventoryFull as exc:
        return reply(5 if 'fragment' in str(exc) else 3 if 'equipment' in str(exc) else 4)
    except (KeyError, ValueError, TypeError, OverflowError):
        return reply(1)
    state.clear()
    state.update(candidate)
    return packets + reply(0, bytes(rewards))


HANDLED_CMDS = (12, 14, 16, 18, 52, 54, 58, 62, 112, 114, 201, 203, 205, 251, 288, 322, 562, 851)


def register(registry, helpers):
    for cmd in (12,14,16,18,52,54):
        registry[cmd] = lambda state,raw,ctx,cmd=cmd: exchange(state,raw,ctx,cmd)
    registry[322] = gacha_log
    registry[562] = gacha_prob
    registry[251] = use_material
    registry[851] = gacha_discounts
    registry[58] = gacha
    registry[62] = gacha_display
    registry[112] = mission_data
    registry[114] = mission_reward
    registry[201] = shop_list
    registry[203] = buy_goods
    registry[205] = refresh_shop
    registry[288] = duty_reward
