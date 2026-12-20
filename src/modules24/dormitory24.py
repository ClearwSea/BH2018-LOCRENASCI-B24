"""SEA 2.4 queries for the offline account's initial 学园套 layout."""
import logging
from collections import Counter
from copy import deepcopy

from proto24 import encode, varint
from modules24.battle_stage import _fields, _repeated_uint, _message_field, _uint, _scalar
from modules24 import business_clock24

MODULE_NAME = 'dormitory24'
HANDLED_CMDS = (701, 703, 705, 707, 709, 711, 713, 715, 717, 719, 721, 723, 725, 727, 729, 731, 735, 741, 743, 745, 747, 749, 780)

HOUSE_ID = 101
# SEA dormitoryroomdata.RoomInitialFurnitureList, in the native row order.
# (furniture ID, X, Y, direction, placement). IDs 140015/140013/140016
# supply the three sole furniture slots: wallpaper, floor and window.
_SURFACES = ((140015, 0, 0, 0, 0), (140013, 0, 0, 0, 0), (140016, 0, 0, 0, 0))
INITIAL_LAYOUT = {
    1011: _SURFACES,
    1012: (
        (140001, 3, 11, 0, 0),
        (140002, 22, 12, 1, 0),
        (140010, 17, 19, 0, 0),
        (140012, 17, 12, 2, 0),
        (140002, 10, 11, 0, 0),
        *_SURFACES,
    ),
}
# Nine installed facility types in dormitoryhousedata.HouseFacilityList.
FACILITY_TYPES = (1, 2, 3, 4, 5, 6, 7, 8, 9)
DORM_UPGRADE_MIN_SECONDS = 5
DORM_UPGRADE_MAX_SECONDS = 60
DORM_POWER_RECOVER_INTERVAL = 10


def _scaled_upgrade_seconds(raw_seconds):
    raw = int(raw_seconds)
    if raw <= 0:
        return 0
    return max(DORM_UPGRADE_MIN_SECONDS, min(DORM_UPGRADE_MAX_SECONDS, round(raw / 1910)))


def _finish_facility_upgrade(state, ctx):
    dorm = state.get('dormitory')
    if not isinstance(dorm, dict):
        return False
    upgrade = dorm.get('facility_upgrade')
    if not upgrade:
        return False
    now = business_clock24.timestamp(ctx)
    if now < int(upgrade['end_time']):
        return False
    levels = dict(dorm.get('facility_levels', {}))
    levels[str(upgrade['type'])] = int(upgrade['target_level'])
    dorm['facility_levels'] = levels
    del dorm['facility_upgrade']
    dorm['facility_finished'] = upgrade['type']
    return True


def _recover_dorm_power(dorm, power_limit, now):
    power = int(dorm.get('power', power_limit))
    if power >= power_limit:
        dorm.pop('power_recover_time', None)
        return power, 0
    next_t = int(dorm.get('power_recover_time', 0))
    if next_t <= 0:
        next_t = now + DORM_POWER_RECOVER_INTERVAL
    elif now >= next_t:
        ticks = 1 + (now - next_t) // DORM_POWER_RECOVER_INTERVAL
        power = min(power_limit, power + ticks)
        next_t = 0 if power >= power_limit else now + DORM_POWER_RECOVER_INTERVAL
    dorm['power'] = power
    if power >= power_limit:
        dorm.pop('power_recover_time', None)
        return power, 0
    dorm['power_recover_time'] = next_t
    return power, max(1, next_t - now)


def _furniture(row):
    # Native Furniture writer 0xad5624 uses varints at tags 1 through 5.
    return b''.join(varint(tag << 3) + varint(value)
                    for tag, value in enumerate(row, start=1))


def _houses(state):
    # Schema-1 saves before R25 do not have houses; preserve their original rooms.
    return state.get('dormitory', {}).get('houses', {'101': {'level': 1, 'rooms': [1011, 1012]}})


def _default_room(catalog, room_id):
    row = catalog['dormitoryroomdata'][room_id]
    layout = [tuple(map(int, value.split(',')))
              for value in row['RoomInitialFurnitureList'].split(';') if value]
    if any(len(item) != 5 for item in layout):
        raise ValueError('invalid native dorm layout')
    return layout


def _ids(value):
    return [int(item) for item in value.split(',') if item]


def _room_limits(catalog, identity, house):
    rooms = catalog['dormitoryroomdata']
    effects = catalog['decorationeffect']
    decorations = catalog['dormitorydecoration']
    room_effects = {room: _ids(rooms[room]['InitialLimitList']) for room in house['rooms']}
    for level in range(2, house['level'] + 1):
        decoration = decorations[(identity, level)]
        room = int(decoration['TargetRoom'])
        if room in room_effects:
            room_effects[room].extend(_ids(decoration['DecorationEffectList']))
    limits = Counter()
    for effect_ids in room_effects.values():
        for effect in (effects[item] for item in effect_ids):
            if int(effect['EffectType']) == 1:
                limits[int(effect['EffectPara'])] += int(effect['EffectSubPara'])
    return limits


def collection_comfort(state, catalog):
    """SEA GetComfort uses owned items (placed + stored) and shared slot limits."""
    dorm = state.get('dormitory', {})
    layouts = dorm.get('room_furniture', {})
    owned = Counter({int(key): count for key, count in dorm.get('depot', {}).items()})
    limits = Counter()
    for identity, house in _houses(state).items():
        limits.update(_room_limits(catalog, int(identity), house))
        for room in house['rooms']:
            owned.update(item[0] for item in layouts.get(str(room), INITIAL_LAYOUT.get(room, ())))
    # Do not expand stack counts into lists, or count unlock/history IDs as items.
    values = []
    for item, count in owned.items():
        row = catalog['dormitoryfurnituredata'][item]
        values.append((int(row['ComfortValue']), int(row['EditType']), count))
    total = 0
    for value, kind, count in sorted(values, reverse=True):
        used = min(count, limits[kind])
        total += used * value
        limits[kind] -= used
    return total


def _finish_house_upgrade(state, ctx):
    dorm = state.get('dormitory', {})
    pending = dorm.get('house_upgrade')
    if not pending or business_clock24.timestamp(ctx) < pending['end_time']:
        return 0
    identity, level = pending['house_id'], pending['target_level']
    catalog = ctx['growth_catalog']
    row = catalog['dormitorydecoration'][(identity, level)]
    house = dorm['houses'][str(identity)]
    valid_rooms = set(_ids(catalog['dormitoryhousedata'][identity]['TotalRoomList']))
    for effect_id in _ids(row['DecorationEffectList']):
        effect = catalog['decorationeffect'][effect_id]
        if int(effect['EffectType']) == 3:
            room = int(effect['EffectPara'])
            if room not in valid_rooms:
                raise ValueError('dorm decoration unlocks a room outside the house')
            if room not in house['rooms']:
                house['rooms'].append(room)
                house['rooms'].sort()
                dorm.setdefault('room_furniture', {})[str(room)] = _default_room(catalog, room)
    house['level'] = level
    del dorm['house_upgrade']
    dorm['finished_upgrade_house'] = identity
    return identity


def _house(state, house_id=HOUSE_ID):
    residents = state.get('dormitory', {}).get('room_avatars', {})
    layouts = state.get('dormitory', {}).get('room_furniture', {})
    house = _houses(state)[str(house_id)]
    names = state.get('dormitory', {}).get('names', {})
    rooms = [encode('DormRoom', {'id': room_id,
              **({'name': names[str(room_id)]} if str(room_id) in names else {}),
              'furniture_list': [_furniture(row) for row in layouts.get(str(room_id), INITIAL_LAYOUT.get(room_id, ()))],
              'avatar_list': residents.get(str(room_id), [])}) for room_id in house['rooms']]
    return encode('DormHouse', {'id': house_id, 'level': house['level'], 'room_list': rooms,
                  **({'name': names[str(house_id)]} if str(house_id) in names else {})})


def _sync_furniture(state, ids, removed_materials=()):
    packets = []
    if removed_materials:
        packets.append((27, encode('GetEquipmentDataRsp', {
            'retcode': 0, 'is_all': False,
            'material_list': [encode('Material', {'id': item, 'num': 0})
                              for item in sorted(removed_materials)],
        })))
    packets.extend((
        (708, encode('GetDepotFurnitureRsp',
                     {'retcode': 0, 'depot_furniture_list': _depot_rows(state, ids)})),
        (720, encode('GetHasGotFurnitureIdListRsp', furniture_history(state))),
    ))
    return packets


def _depot_rows(state, selected=()):
    depot = state.get('dormitory', {}).get('depot', {})
    return [
        encode('DepotFurniture', {'id': identity, 'num': count})
        for identity, count in sorted((int(identity), count) for identity, count in depot.items())
        if not selected or identity in selected
    ]


def dorm_data(state, request, catalog=None, ctx=None):
    selector = request.get('data_type', 0)
    if selector not in (0, 1, 2, 4):
        logging.warning('OPEN unsupported dorm selector %d', selector)
        return {'retcode': 1, 'data_type': selector}
    if ctx is not None:
        _finish_facility_upgrade(state, ctx)
    # DormFacility.id feeds FacilityData.WorkingId, so an idle task has 0.
    dorm = state.setdefault('dormitory', {})
    levels = dorm.get('facility_levels', {})
    working = dorm.get('facility_work', {})
    facilities = [encode('DormFacility', {'id': working.get(str(kind), {}).get('id', 0),
                  'type': kind, 'level': levels.get(str(kind), 1),
                  **({'begin_time': working[str(kind)]['begin_time']} if str(kind) in working else {})})
                  for kind in FACILITY_TYPES]
    upgrade = dorm.get('facility_upgrade', {})
    power_row = (catalog or {}).get('dormitoryfacilityleveldata', {}).get((7, levels.get('7', 1)), {})
    power_limit = int(power_row.get('EnergyLimitBonus', 30))
    now = business_clock24.timestamp(ctx)
    power, left_time = _recover_dorm_power(dorm, power_limit, now)
    energy = encode('DormFacilityData', {
        'facility_list': facilities, 'power': power,
        'power_recover_left_time': left_time, 'power_recover_config_time': DORM_POWER_RECOVER_INTERVAL,
        'base_power_limit': power_limit, 'power_limit': power_limit,
        'power_recovery': 360, 'base_power_recovery': 360,
        'is_can_store_stamina': bool(_storage(dorm, catalog, ctx)[1]),
        **({'level_up_facility_type': upgrade['type'], 'level_up_end_time': upgrade['end_time']} if upgrade else {}),
        'store_stamina': dorm.get('store_stamina', 0),
    })
    if selector == 2:
        return {'retcode': 0, 'data_type': selector, 'facility_data': energy}
    house_upgrade = dorm.get('house_upgrade', {})
    display = dorm.get('display', {'show_house': HOUSE_ID, 'show_room': 1011})
    if selector == 4:
        return {'retcode': 0, 'data_type': selector, **display}
    return {
        'retcode': 0, 'data_type': selector, 'house_list': [_house(state, int(identity)) for identity in sorted(_houses(state), key=int)],
        'depot_furniture_list': _depot_rows(state), 'facility_data': energy,
        'finish_talk_plot_id_list': dorm.get('talks', []),
        'event_list': [_uint(1,int(a))+b''.join(_uint(2,i) for i in events)
                       for a,events in dorm.get('events',{}).items() if events],
        **display,
        **({'level_up_house_id': house_upgrade['house_id'], 'level_up_end_time': house_upgrade['end_time']}
           if house_upgrade else {}),
        **({'level_up_end_house_id': dorm['finished_upgrade_house']}
           if 'finished_upgrade_house' in dorm else {}),
    }


def furniture_history(state):
    result = {'retcode': 0}
    dorm = state.get('dormitory', {})
    for key in ('furniture_id_list', 'has_unlock_furniture_id_list'):
        if key in dorm:
            result[key] = dorm[key]
    return result


def _unlocked_qavatars(state, catalog):
    """Project account ownership onto the native memoir and dorm avatar rows."""
    avatar_rows = catalog['avatarmemoirdata']
    stigma_rows = catalog['stigmatamemoirdata']
    dorm_rows = catalog['dormitoryavatarconfig']
    owned = {a['avatar_id'] for a in state['avatar_list'] if a.get('star', 0)}
    stigma_meta = catalog['stigmatadata']
    owned_sets = {int(stigma_meta[item['id']]['setID']) for item in state['stigmata_list']
                  if item['id'] in stigma_meta and stigma_meta[item['id']].get('setID')}
    unlocked = {identity for identity, row in avatar_rows.items()
                if row.get('Unlock') == '1' and (identity in owned or row.get('InitialUnlock') == '1')}
    unlocked.update(identity for identity, row in stigma_rows.items()
                    if row.get('Unlock') == '1' and
                    (int(row['SetID']) in owned_sets or row.get('InitialUnlock') == '1'))
    return {identity for identity in unlocked if identity in dorm_rows}


def _storage(dorm, catalog, ctx):
    level = dorm.get('facility_levels', {}).get('9', 1)
    row = (catalog or {}).get('dormitoryfacilityleveldata', {}).get((9, level))
    today = business_clock24.today(ctx).isoformat()
    return row, (row and (dorm.get('store_day') or '') < today and
                 dorm.get('store_stamina', 0) < int(row['OperationReward']))


def _transfer(state, raw, ctx, claim):
    reply = 750 if claim else 748
    def fail(code):
        return [(reply, _uint(1, code))]
    fields = _fields(raw)
    if (not claim and fields) or (claim and (len(fields) != 1 or fields[0][:2] != (1,0))):
        return fail(1)
    catalog = ctx['growth_catalog']
    _finish_facility_upgrade(state, ctx)
    dorm = state.setdefault('dormitory', {})
    row, allowed = _storage(dorm, catalog, ctx)
    if not row:
        return fail(2)
    saved = dorm.get('store_stamina', 0)
    main = state['main']
    if claim:
        amount = _scalar(fields, 1)
        if not amount or saved < amount or main['stamina'] + amount > 999:
            return fail(3)
        level = dorm.get('facility_levels', {}).get('7', 1)
        limit = int(catalog['dormitoryfacilityleveldata'][(7,level)]['EnergyLimitBonus'])
        power, _ = _recover_dorm_power(dorm, limit, business_clock24.timestamp(ctx))
        cost = amount * int(row['OperationEnergyCost'])
        if power < cost:
            return fail(4)
        dorm.update(power=power-cost, store_stamina=saved-amount)
        main['stamina'] += amount
    else:
        space = int(row['OperationReward']) - saved
        if space <= 0:
            return fail(5)
        if not allowed:
            return fail(3)
        amount = min(space, int(row['StaminaStorage']))
        if amount <= 0 or main['stamina'] < amount:
            return fail(4)
        main['stamina'] -= amount
        dorm.update(store_stamina=saved+amount, store_day=business_clock24.today(ctx).isoformat())
    update = encode('GetMainDataRsp', dict(retcode=0,is_all=False,stamina=main['stamina']))
    facility = dorm_data(state, {'data_type':2}, catalog, ctx)
    return [(11, update), (702, encode('GetDormDataRsp', facility))] + fail(0)


def _rename(state, raw, ctx):
    import unicodedata
    fields = _fields(raw)
    house, room = _scalar(fields, 1), _scalar(fields, 2)
    def reply(code):
        return [(716, _uint(1, code))]
    houses = _houses(state)
    if str(house) not in houses:
        return reply(2)
    if room and room not in houses[str(house)]['rooms']:
        return reply(3)
    values = [v for n,w,v in fields if (n,w) == (3,2)]
    if len(values) != 1:
        return reply(4)
    try:
        name = values[0].decode('utf8').strip()
    except UnicodeError:
        return reply(4)
    if not 1 <= len(name) <= 12 or any(ch in '<>' or unicodedata.category(ch)[0]=='C' for ch in name):
        return reply(4)
    names = state.setdefault('dormitory', {}).setdefault('names', {})
    key = str(room or house)
    if any(k != key and v == name for k,v in names.items()):
        return reply(6)
    names[key] = name
    return [(704, _uint(1,0)+_message_field(2,_house(state,house)))] + reply(0)


# Role predicates from the SEA DormitoryTalkEvent script. The client checks
# furniture and animation predicates before reporting the finished plot.
_TALK_ROLES = {
    100101:(1,2),100102:(1,4),100103:(1,3),100104:(1,5),100105:(1,3),100106:(1,4),
    100201:(2,),100202:(2,3),100203:(2,1),100204:(2,),100310:(3,1),100311:(3,1),
    100312:(3,),100404:(4,2),100501:(5,1),100502:(5,1),100503:(5,1),100504:(5,2),
    100601:(6,),100602:(6,),100605:(6,2),100606:(6,3),100607:(6,3),110101:(101,),
    110102:(101,2),110103:(101,3),110104:(101,102),110201:(102,),110202:(102,1),
    110203:(102,5),110204:(102,101),110205:(2,102),
    # Additional plots retained only in DormitoryTalkDialogData, by speaker.
    100301:(3,5),100302:(3,1),100303:(3,5),100304:(3,1),100305:(3,1),
    100306:(3,),100307:(3,4),100308:(3,2),100309:(3,1),100401:(4,5),
    100402:(4,2),100403:(4,2),100603:(6,1),100604:(6,4),110105:(101,1),
}


def _residents(state, ctx):
    rooms = state.get('dormitory',{}).get('room_avatars',{})
    unlocked = _unlocked_qavatars(state,ctx['growth_catalog'])
    return {a for ids in rooms.values() for a in ids if a in unlocked}


def record_dorm_win(state, team, leveled, ctx):
    if not ctx.get('dorm_events'):
        return
    dorm = state.setdefault('dormitory',{})
    wins = dorm.setdefault('wins',{})
    for avatar in set(team):
        wins[str(avatar)] = wins.get(str(avatar),0)+1
    dorm['wins_since_event'] = min(5,dorm.get('wins_since_event',0)+1)
    triggers = {6} if leveled else set()
    if dorm['wins_since_event'] >= 5:
        triggers.add(1)
    if not triggers:
        return
    residents = _residents(state,ctx)
    for row in ctx['dorm_weights']:
        event = int(row['EventID'])
        info = ctx['dorm_events'].get(event)
        if not info or int(info['PreconditionID']) not in triggers or int(row['Weight'])<=0:
            continue
        for avatar in sorted(residents):
            role = int(ctx['growth_catalog']['dormitoryavatarconfig'][avatar]['RoleID'])
            if int(row['RoleID'])!=role or int(row['AvatarID']) not in (0,avatar):
                continue
            pending = dorm.setdefault('events',{})
            if any(event in ids for ids in pending.values()):
                break
            pending.setdefault(str(avatar),[]).append(event)
            if int(info['PreconditionID'])==1:
                dorm['wins_since_event']=0
            triggers.remove(int(info['PreconditionID']))
            break


def _roll(state, avatar, ctx):
    catalog = ctx['growth_catalog']
    meta = catalog['avatarmemoirdata'].get(avatar) or catalog['stigmatamemoirdata'][avatar]
    dorm = state.setdefault('dormitory',{})
    entry = dorm.setdefault('rolls',{}).setdefault(str(avatar),{'taken':[], 'progress':0})
    claimed = {r['mission_id'] for r in state['mission_list'] if r.get('status')==5}
    gear = {i['id'] for key in ('weapon_list','stigmata_list') for i in state[key]}
    stars = {r['avatar_id']:r.get('star',0) for r in state['avatar_list']}
    completed = set(entry.get('completed',[]))
    for mid, row in ctx.get('roll_tasks',{}).get(avatar,()):
        mission = ctx['roll_conditions'].get(mid)
        done = mid in claimed
        if mission:
            way, goal = int(mission['finishWay']), int(mission['totalProgress'])
            if way==24:
                done |= stars.get(int(mission['finishParaInt']),0)>=goal
            elif way==26:
                done |= any(a['avatar_id']==int(mission['finishParaInt']) and a.get('star') and
                            a.get('level',0)>=goal for a in state['avatar_list'])
            elif way==185:
                done |= len(gear.intersection(int(i) for i in mission['finishParaStr'].split(',') if i))>=goal
            elif way==201:
                done |= dorm.get('wins',{}).get(str(avatar),0)>=goal
        if done:
            completed.add(mid)
    entry['completed'] = sorted(completed)
    points = sum(int(row['ProcessReward']) for mid,row in ctx.get('roll_tasks',{}).get(avatar,())
                 if mid in completed)
    entry['progress'] = min(int(meta['MaxProcess']),max(entry['progress'],points))
    return entry, {int(i) for i in meta['RewardGroupList'].split(',') if i}


def _finish(state, raw, ctx, cmd):
    from modules24.economy_gacha import InventoryFull
    def fail(code):
        return [(cmd+1,_uint(1,code))]
    fields = _fields(raw)
    first = _scalar(fields,1)
    work = deepcopy(state)
    dorm = work.setdefault('dormitory',{})
    if cmd==745:
        group = _scalar(fields,2)
        if first not in _unlocked_qavatars(work,ctx['growth_catalog']):
            return fail(2)
        entry, groups = _roll(work,first,ctx)
        row = ctx['roll_rewards'].get(group)
        if group not in groups or not row:
            return fail(3)
        if group in entry['taken']:
            return fail(5)
        if entry['progress'] < int(row['NeedProcess']):
            return fail(4)
        entry['taken'].append(group)
        reward = int(row['RewardId'])
        if row['RewardType']=='2' and reward==first:
            # The type-2 benefit is admission itself, never an item with the same ID.
            reward = 0
        elif row['RewardType']!='1':
            return fail(3)
    elif cmd==741:
        avatars = _repeated_uint(fields,2)
        plot = ctx['dorm_talks'].get(first)
        if first in dorm.get('talks',[]):
            return fail(3)
        if not plot or first not in _TALK_ROLES or len(set(avatars))!=len(avatars) or not set(avatars)<=_residents(work,ctx):
            return fail(2)
        roles = [int(ctx['growth_catalog']['dormitoryavatarconfig'][a]['RoleID']) for a in avatars]
        if Counter(roles)!=Counter(_TALK_ROLES[first]) or not any(
                set(avatars)<=set(ids) for ids in dorm['room_avatars'].values()):
            return fail(2)
        reward = int(plot['reward'])
        dorm.setdefault('talks',[]).append(first)
    else:
        avatar = _scalar(fields,2)
        pending = dorm.get('events',{}).get(str(avatar),[])
        if first not in pending or avatar not in _residents(work,ctx):
            return fail(2)
        reward = int(ctx['dorm_events'][first]['RewardID'])
        pending.remove(first)
    payload = _uint(1,0)
    packets = []
    if reward:
        try:
            wire, packets = ctx['grant_reward'](work,ctx['resolve_reward'](reward))
        except (InventoryFull,KeyError,ValueError):
            return fail(1)
        payload += _message_field(2,wire)
    if cmd==745:
        packets.append((744,encode('GetAvatarRollDataRsp',dict(retcode=0,is_all=False,
                       roll_list=[_roll_wire(work,first,ctx)]))))
    else:
        packets.append((702,encode('GetDormDataRsp',dorm_data(work,{},ctx['growth_catalog'],ctx))))
    state.update(work)
    return packets+[(cmd+1,payload)]


def _roll_wire(state, avatar, ctx):
    entry, _ = _roll(state,avatar,ctx)
    return (_uint(1,avatar)+_uint(2,entry['progress'])+
            b''.join(_uint(3,g) for g in entry['taken'])+_uint(4,1))


def register(registry, helpers):
    decode = helpers['decode']

    def layout_query(state, request, ctx):
        query = decode('GetDormDataReq', request)
        selector = query.get('data_type', 0)
        if selector in (0, 1):
            _finish_house_upgrade(state, ctx)
        if query.get('data_type', 0) in (0, 1, 2):
            _finish_facility_upgrade(state, ctx)
        data = dorm_data(state, query, ctx.get('growth_catalog'), ctx)
        packets = []
        if selector in (0, 1):
            # The client applies house_list only for type 0. Type 1 fires
            # the completion dialog immediately against its cached house.
            # Refresh that cache before announcing the new level.
            finished = state['dormitory'].pop('finished_upgrade_house', None) if selector == 1 else None
            data.pop('level_up_end_house_id', None)
            if selector == 1 and finished and str(finished) in _houses(state):
                packets.append((702, encode('GetDormDataRsp', dict(data, data_type=0))))
                data['level_up_end_house_id'] = finished
        return packets + [(702, encode('GetDormDataRsp', data))]

    def house_query(state, request, ctx):
        # GetDormHouseReq (0xb065b0) has repeated house IDs at tag 1.
        # GetDormHouseRsp (0xb06fb8) has retcode at tag 1 and houses at tag 2.
        house_ids = _repeated_uint(_fields(request), 1)
        _finish_house_upgrade(state, ctx)
        data = _uint(1, 0)
        for identity in sorted(_houses(state), key=int):
            if not house_ids or int(identity) in house_ids:
                data += _message_field(2, _house(state, int(identity)))
        return [(704, data)]

    def depot_query(state, request, ctx):
        ids = decode('GetDepotFurnitureReq', request).get('furniture_id_list', [])
        data = {'retcode': 0, 'depot_furniture_list': _depot_rows(state, ids)}
        return [(708, encode('GetDepotFurnitureRsp', data))]

    def edit_room(state, request, ctx):
        # EditDormRoomReq writer 0xad5150: house 1, room 2, furniture 3/2.
        # Furniture writer 0xad5624: five uint32 fields at tags 1..5.
        try:
            fields = _fields(request)
            house_id = _scalar(fields, 1)
            house = _houses(state).get(str(house_id))
            room_id = _scalar(fields, 2)
            if house is None or room_id not in house['rooms']:
                raise ValueError('unknown room')
            incoming = [(w, value) for tag, w, value in fields if tag == 3]
            if any(w != 2 for w, _ in incoming) or len(incoming) > 512:
                raise ValueError('invalid furniture list')
            rows = []
            for _, raw in incoming:
                row_fields = _fields(raw)
                row = tuple(_scalar(row_fields, tag) for tag in range(1, 6))
                if not row[0]:
                    raise ValueError('missing furniture id')
                rows.append(row)
            dorm = state.get('dormitory', {})
            layouts = dict(dorm.get('room_furniture', {}))
            old = layouts.get(str(room_id), INITIAL_LAYOUT.get(room_id, ()))
            # A hall's edit screen never serializes its non-editable wallpaper,
            # window and floor. Keep the existing slots when the client omits
            # them. An already empty hall in an older save stays empty.
            catalog = ctx.get('growth_catalog', {})
            room = catalog.get('dormitoryroomdata', {}).get(room_id)
            if room and int(room['RoomType']) == 1:
                furniture = catalog['dormitoryfurnituredata']
                def kind(item):
                    return int(furniture[item[0]]['EditType'])
                present = {kind(item) for item in rows}
                rows.extend(item for item in old if kind(item) in (1,6,7) and kind(item) not in present)
            old_counts = Counter(row[0] for row in old)
            new_counts = Counter(row[0] for row in rows)
            depot = dict(dorm.get('depot', {}))
            for identity in old_counts.keys() | new_counts.keys():
                key = str(identity)
                count = depot.get(key, 0) + old_counts[identity] - new_counts[identity]
                if type(count) is not int or count < 0:
                    raise ValueError('furniture not owned')
                if count:
                    depot[key] = count
                else:
                    depot.pop(key, None)
            layouts[str(room_id)] = rows
            candidate = dict(state)
            candidate['dormitory'] = dict(dorm, room_furniture=layouts, depot=depot)
            _house(candidate, house_id)
            state.setdefault('dormitory', {}).update(room_furniture=layouts, depot=depot)
            retcode = 0
        except (ValueError, TypeError, KeyError, OverflowError):
            retcode = 1
        return [(706, _uint(1, retcode))]

    def unlock_house(state, request, ctx):
        # SEA UnlockDormHouseReq: house_id tag 1; response: retcode 1, house 2.
        candidate = deepcopy(state)
        try:
            identity = _scalar(_fields(request), 1)
            catalog = ctx['growth_catalog']
            house_row = catalog['dormitoryhousedata'][identity]
            if str(identity) in _houses(candidate) or candidate['main']['level'] < int(house_row['UnlockLv']):
                raise ValueError('house owned or level too low')
            ticket = int(house_row['UnlockMaterial'])
            material = next((m for m in candidate['material_list'] if m['id'] == ticket), None)
            if not ticket or material is None or material['num'] < 1:
                raise ValueError('missing building ticket')
            room_ids = [int(x) for x in house_row['InitialRoomList'].split(',') if x]
            layouts = dict(candidate.get('dormitory', {}).get('room_furniture', {}))
            for room_id in room_ids:
                layouts[str(room_id)] = _default_room(catalog, room_id)
            houses = deepcopy(_houses(candidate))
            houses[str(identity)] = {'level': 1, 'rooms': room_ids}
            candidate.setdefault('dormitory', {}).update(houses=houses, room_furniture=layouts)
            material['num'] -= 1
            if material['num'] == 0:
                candidate['material_list'].remove(material)
            payload = _uint(1, 0) + _message_field(2, _house(candidate, identity))
            from modules24.avatar_equip import equipment_snapshot
            packets = equipment_snapshot(candidate, b'', {}) + [(710, payload)]
            state.clear()
            state.update(candidate)
            return packets
        except (ValueError, TypeError, KeyError, OverflowError):
            return [(710, _uint(1, 1))]

    def set_display(state, request, ctx):
        # SetDormSnsInfoReq writer 0xbf2c74, four scalar fields.
        fields = _fields(request)
        if not fields or any(tag not in range(1, 5) or wire != 0 for tag, wire, _ in fields):
            return [(736, _uint(1, 1))]
        if len({tag for tag, _, _ in fields}) != len(fields):
            return [(736, _uint(1, 1))]
        display = {'show_house': HOUSE_ID, 'show_room': 1011,
                   **state.get('dormitory', {}).get('display', {})}
        keys = ('show_house', 'show_room', 'visit_avatar', 'is_allow_visit')
        display.update({keys[tag - 1]: value for tag, _, value in fields})
        house = _houses(state).get(str(display['show_house']))
        if house is None:
            return [(736, _uint(1, 2))]
        if display['show_room'] not in house['rooms']:
            return [(736, _uint(1, 3))]
        avatar_id = display.get('visit_avatar', 0)
        if avatar_id and not any(a['avatar_id'] == avatar_id and a.get('star', 0) for a in state['avatar_list']):
            return [(736, _uint(1, 4))]
        if display.get('is_allow_visit', 0) not in (0, 1):
            return [(736, _uint(1, 1))]
        if 'is_allow_visit' in display:
            display['is_allow_visit'] = bool(display['is_allow_visit'])
        state.setdefault('dormitory', {})['display'] = display
        return [(736, _uint(1, 0))]

    def level_up_house(state, request, ctx):
        # LevelUpDormReq writer 0xb985c8; rsp 0xb98e48, retcode/house/due.
        fields = _fields(request)
        if sorted((tag, wire) for tag, wire, _ in fields) != [(1, 0), (2, 0)]:
            return [(714, _uint(1, 1))]
        identity, target = _scalar(fields, 1), _scalar(fields, 2)
        candidate = deepcopy(state)
        catalog = ctx.get('growth_catalog', {})
        decorations = catalog.get('dormitorydecoration', {})
        _finish_house_upgrade(candidate, ctx)
        house = _houses(candidate).get(str(identity))
        if house is None:
            return [(714, _uint(1, 3))]
        row = decorations.get((identity, target))
        if target != house['level'] + 1 or row is None:
            return [(714, _uint(1, 4))]
        dorm = candidate.setdefault('dormitory', {})
        if 'house_upgrade' in dorm:
            return [(714, _uint(1, 2))]
        required_comfort = int(row['NeedComfort'])
        if required_comfort:
            comfort = collection_comfort(candidate, catalog)
            if comfort < required_comfort:
                return [(714, _uint(1, 5))]
        material_cost = Counter()
        for entry in row['MaterialList'].split(','):
            if entry:
                item, quantity = map(int, entry.split(':'))
                material_cost[item] += quantity
        materials = {item['id']: item for item in candidate['material_list']}
        if any(materials.get(key, {}).get('num', 0) < cost for key, cost in material_cost.items()):
            return [(714, _uint(1, 6))]
        for key, cost in material_cost.items():
            item = materials[key]
            item['num'] -= cost
            if not item['num']:
                candidate['material_list'].remove(item)
        now = business_clock24.timestamp(ctx)
        end = now + _scaled_upgrade_seconds(int(row['NeedTime']))
        if not 0 < now <= end <= 0xffffffff:
            return [(714, _uint(1, 1))]
        dorm['houses'] = _houses(candidate)
        dorm.pop('finished_upgrade_house', None)
        dorm['house_upgrade'] = {'house_id': identity, 'target_level': target, 'end_time': end}
        from modules24.avatar_equip import equipment_snapshot
        packets = equipment_snapshot(candidate, b'', {})
        packets += [(714, _uint(1, 0) + _uint(2, identity) + _uint(3, end))]
        state.clear()
        state.update(candidate)
        return packets

    def history_query(state, request, ctx):
        decode('GetHasGotFurnitureIdListReq', request)
        return [(720, encode('GetHasGotFurnitureIdListRsp', furniture_history(state)))]

    def buy_furniture(state, request, ctx):
        # BuyFurnitureReq is a repeated DepotFurniture message, id 1 / num 2.
        candidate = deepcopy(state)
        try:
            entries = [(w, value) for tag, w, value in _fields(request) if tag == 1]
            if not entries or len(entries) > 512 or any(w != 2 for w, _ in entries):
                raise ValueError('invalid furniture request')
            catalog = ctx['growth_catalog']['dormitoryfurnituredata']
            counts = Counter()
            for _, raw in entries:
                fields = _fields(raw)
                identity, count = _scalar(fields, 1), _scalar(fields, 2)
                if not identity or not 0 < count <= 1000:
                    raise ValueError('invalid quantity')
                counts[identity] += count
            dorm = candidate.setdefault('dormitory', {})
            depot = dorm.setdefault('depot', {})
            history = set(dorm.get('furniture_id_list', []))
            unlocked = set(dorm.get('has_unlock_furniture_id_list', []))
            removed_materials = set()
            for identity, count in counts.items():
                row = catalog[identity]
                if row.get('Unlock') != '1' or (row.get('InitialUnLock') != '1' and identity not in unlocked):
                    raise ValueError('furniture unavailable')
                owned = depot.get(str(identity), 0)
                for house in _houses(candidate).values():
                    for room_id in house['rooms']:
                        owned += sum(1 for item in dorm.get('room_furniture', {}).get(str(room_id), INITIAL_LAYOUT.get(room_id, ())) if item[0] == identity)
                limit = int(row.get('KeepLimit') or 0)
                if limit and owned + count > limit:
                    raise ValueError('furniture limit')
                from modules24.economy_gacha import _spend_hcoin
                main = candidate['main']
                scoin = int(row.get('ScoinCost') or 0) * count
                hcoin = int(row.get('HcoinCost') or 0) * count
                if main.get('scoin', 0) < scoin or not _spend_hcoin(main, hcoin):
                    raise ValueError('insufficient currency')
                main['scoin'] -= scoin
                item_id, cost = int(row.get('CostItemId') or 0), int(row.get('CostItemNum') or 0) * count
                if cost:
                    material = next((m for m in candidate['material_list'] if m['id'] == item_id), None)
                    if material is None or material['num'] < cost:
                        raise ValueError('insufficient materials')
                    material['num'] -= cost
                    if not material['num']:
                        candidate['material_list'].remove(material)
                        removed_materials.add(item_id)
                depot[str(identity)] = depot.get(str(identity), 0) + count
                history.add(identity)
            dorm['furniture_id_list'] = sorted(history)
            from modules24.avatar_equip import _growth_packets
            packets = _growth_packets(candidate, (722, _uint(1, 0)))
            packets[-1:-1] = _sync_furniture(candidate, counts, removed_materials)
            state.clear()
            state.update(candidate)
            return packets
        except (ValueError, TypeError, KeyError, OverflowError):
            return [(722, _uint(1, 1))]

    def unlock_furniture(state, request, ctx):
        # UnlockFurnitureReq writer 0xc21dbc. Type 2 uses the blueprint
        # price columns. Types 0 and 1 are reward-only and already craftable.
        from modules24.avatar_equip import _growth_packets
        from modules24.economy_gacha import _spend_hcoin
        fields = _fields(request)
        if len(fields) != 1 or fields[0][:2] != (1, 0):
            return [(781, _uint(1, 1))]
        identity = fields[0][2]
        candidate = deepcopy(state)
        row = ctx.get('growth_catalog', {}).get('dormitoryfurnituredata', {}).get(identity)
        dorm = candidate.setdefault('dormitory', {})
        unlocked = set(dorm.get('has_unlock_furniture_id_list', []))
        if not row or row['Unlock'] != '1' or row['InitialUnLock'] != '2' or identity in unlocked:
            return [(781, _uint(1, 1))]
        main = candidate['main']
        scoin, hcoin = int(row['ScoinUnlock']), int(row['HcoinUnlock'])
        item_id, cost = int(row['UnlockItemId']), int(row['UnlockItemNum'])
        item = next((x for x in candidate['material_list'] if x['id'] == item_id), None)
        if main['scoin'] < scoin or not _spend_hcoin(main, hcoin):
            return [(781, _uint(1, 1))]
        if cost and (item is None or item['num'] < cost):
            return [(781, _uint(1, 1))]
        main['scoin'] -= scoin
        if cost:
            item['num'] -= cost
            if not item['num']:
                candidate['material_list'].remove(item)
        unlocked.add(identity)
        dorm['has_unlock_furniture_id_list'] = sorted(unlocked)
        count = int(row['UnlockAdd'])
        if count:
            depot = dorm.setdefault('depot', {})
            key = str(identity)
            depot[key] = depot.get(key, 0) + count
            dorm['furniture_id_list'] = sorted(set(dorm.get('furniture_id_list', [])) | {identity})
        packets = _growth_packets(candidate, (781, _uint(1, 0)))
        removed = (item_id,) if cost and not item['num'] else ()
        packets[-1:-1] = _sync_furniture(candidate, (identity,), removed)
        state.clear()
        state.update(candidate)
        return packets

    def set_avatars(state, request, ctx):
        # SEA SetDormAvatarReq writer 0xbef348: house 1/0, rooms 2/2.
        # DormRoomAvatar writer 0xf8db90: room 1/0, avatar list 2/0.
        try:
            fields = _fields(request)
            house_id = _scalar(fields, 1)
            house = _houses(state).get(str(house_id))
            if house is None:
                raise ValueError('unknown house')
            room_fields = [(w, v) for n, w, v in fields if n == 2]
            if not room_fields or any(w != 2 for w, _ in room_fields):
                raise ValueError('room list required')
            rooms = {}
            for _, raw in room_fields:
                room = _fields(raw)
                room_id = _scalar(room, 1)
                avatars = _repeated_uint(room, 2)
                if room_id not in house['rooms'] or str(room_id) in rooms or len(avatars) > 5:
                    raise ValueError('invalid room')
                rooms[str(room_id)] = avatars
            current = dict(state.get('dormitory', {}).get('room_avatars', {}))
            current.update(rooms)
            all_avatars = [a for group in current.values() for a in group]
            owned = {a['avatar_id'] for a in state['avatar_list'] if a.get('star', 0)}
            if ctx.get('growth_catalog', {}).get('avatarmemoirdata') is not None:
                owned = _unlocked_qavatars(state, ctx['growth_catalog'])
            if len(all_avatars) != len(set(all_avatars)) or not set(all_avatars) <= owned:
                raise ValueError('duplicate or unowned avatar')
            candidate = dict(state)
            candidate['dormitory'] = dict(state.get('dormitory', {}), room_avatars=current)
            updated_house = _uint(1, 0) + _message_field(2, _house(candidate, house_id))
            state.setdefault('dormitory', {})['room_avatars'] = current
        except (ValueError, TypeError, KeyError, OverflowError):
            return [(712, _uint(1, 1))]
        # The 704 handler updates the module's room data before 712 redraws it.
        return [(704, updated_house), (712, _uint(1, 0))]

    def avatar_roll_query(state, request, ctx):
        try:
            selected = _repeated_uint(_fields(request), 1)
            is_all = not selected or selected == [0]
            catalog = ctx.get('growth_catalog')
            identities = _unlocked_qavatars(state, catalog) if catalog is not None else set()
            if not is_all:
                identities.intersection_update(selected)
            # AvatarRoll writer 0xf631a0: id 1/0, progress 2/0,
            # taken groups 3/0, is_unlock 4/0.
            rows = [_roll_wire(state, identity, ctx) for identity in sorted(identities)]
            payload = encode('GetAvatarRollDataRsp', {
                'retcode': 0, 'roll_list': rows, 'is_all': is_all,
            })
            return [(744, payload)]
        except (ValueError, TypeError, KeyError, OverflowError):
            return [(744, _uint(1, 1))]

    def facility_upgrade(state, request, ctx, finish=False):
        from modules24.avatar_equip import equipment_snapshot
        candidate = deepcopy(state)
        try:
            auto_finished = _finish_facility_upgrade(candidate, ctx)
            dorm = candidate.setdefault('dormitory', {})
            levels = dict(dorm.get('facility_levels', {}))
            now = business_clock24.timestamp(ctx)
            if finish:
                upgrade = dorm.get('facility_upgrade')
                if upgrade:
                    if now < upgrade['end_time']:
                        raise ValueError('upgrade incomplete')
                    levels[str(upgrade['type'])] = upgrade['target_level']
                    dorm['facility_levels'] = levels
                    del dorm['facility_upgrade']
                elif not auto_finished and not dorm.get('facility_finished'):
                    raise ValueError('upgrade incomplete')
                dorm.pop('facility_finished',None)
            else:
                fields = _fields(request)
                kind, target = _scalar(fields, 1), _scalar(fields, 2)
                if kind not in FACILITY_TYPES or target != levels.get(str(kind), 1) + 1 or dorm.get('facility_upgrade'):
                    raise ValueError('invalid or busy facility')
                row = ctx['growth_catalog']['dormitoryfacilityleveldata'][(kind, target)]
                pretype, prelevel = int(row['PreconditionType']), int(row['PreconditionLevel'])
                if pretype and levels.get(str(pretype), 1) < prelevel:
                    raise ValueError('facility prerequisite')
                for cost in filter(None, row['UpgradeMaterialList'].split(',')):
                    identity, amount = map(int, cost.split(':'))
                    material = next((m for m in candidate['material_list'] if m['id'] == identity), None)
                    if amount < 0 or material is None or material['num'] < amount:
                        raise ValueError('missing upgrade material')
                    material['num'] -= amount
                    if not material['num']:
                        candidate['material_list'].remove(material)
                end = now + _scaled_upgrade_seconds(int(row['UpgradeTime']))
                if not 0 < now <= end <= 0xffffffff:
                    raise ValueError('invalid upgrade time')
                dorm.pop('facility_finished',None)
                dorm['facility_upgrade'] = {'type': kind, 'target_level': target, 'end_time': end}
            response = 726 if finish else 724
            packets = equipment_snapshot(candidate, b'', {}) + [(702, encode('GetDormDataRsp', dorm_data(candidate, {}, ctx.get('growth_catalog'), ctx))), (response, _uint(1, 0))]
            state.clear()
            state.update(candidate)
            return packets
        except (ValueError, TypeError, KeyError, OverflowError):
            return [(726 if finish else 724, _uint(1, 1))]

    def training_item(state,catalog,kind,identity):
        bag, table = ('weapon_list','weapondata') if kind==3 else ('stigmata_list','stigmatadata')
        item = next(x for x in state[bag] if x['unique_id']==identity)
        meta = catalog[table][item['id']]
        if item['level']>=int(meta['maxLv']):
            raise ValueError('equipment at maximum level')
        return item,meta,catalog['equipmentleveldata']

    def facility(state, request, ctx, operation):
        from modules24.avatar_equip import _snapshot
        original = state
        state = deepcopy(state)
        try:
            fields = _fields(request)
            kind = _scalar(fields, 1)
            _finish_facility_upgrade(state, ctx)
            # 2.4 FacilityOperationPageContext: type 1 = avatar EXP, type 2 = dorm skill points.
            if kind not in FACILITY_TYPES:
                raise ValueError('unsupported facility type')
            dorm = state.get('dormitory', {})
            level = dorm.get('facility_levels', {}).get(str(kind), 1)
            catalog = ctx.get('growth_catalog', {})
            config = catalog.get('dormitoryfacilityleveldata', {}).get((kind, level))
            if not config:
                raise ValueError('missing native facility row')
            work = dict(dorm.get('facility_work', {}))
            active = work.get(str(kind))
            now = business_clock24.timestamp(ctx)
            packets = []
            if operation == 'start':
                identity = _scalar(fields, 2)
                if active or kind not in (1,2,3,4):
                    raise ValueError('unsupported or busy facility')
                if kind in (3,4):
                    _, meta, _ = training_item(state,catalog,kind,identity)
                elif not any(a['avatar_id']==identity and a.get('star') for a in state['avatar_list']):
                    raise ValueError('invalid avatar')
                if any(item.get('id')==identity and bool(item.get('equipment'))==(kind in (3,4))
                       for item in work.values()):
                    raise ValueError('already working')
                power_row = catalog.get('dormitoryfacilityleveldata', {}).get((7, dorm.get('facility_levels', {}).get('7', 1)), {})
                power_limit = int(power_row.get('EnergyLimitBonus', 30))
                power, _ = _recover_dorm_power(state.setdefault('dormitory', {}), power_limit, now)
                cost = int(config['OperationEnergyCost'])
                if power < cost or not 0 < now <= 0xffffffff:
                    raise ValueError('insufficient power or invalid time')
                work[str(kind)] = {'id': identity, 'begin_time': now}
                if kind in (3,4):
                    work[str(kind)]['equipment'] = True
                new_power = power - cost
                state['dormitory'].update(facility_work=work, power=new_power)
                if new_power < power_limit and not state['dormitory'].get('power_recover_time'):
                    state['dormitory']['power_recover_time'] = now + DORM_POWER_RECOVER_INTERVAL
            elif operation == 'cancel':
                if not active:
                    raise ValueError('facility is idle')
                del work[str(kind)]
                state.setdefault('dormitory', {})['facility_work'] = work
            else:
                if not active or now < active['begin_time'] + int(config['OperationTime']):
                    raise ValueError('training incomplete')
                if kind in (1,2):
                    avatar = next(a for a in state['avatar_list'] if a['avatar_id'] == active['id'] and a.get('star', 0))
                if kind == 1:
                    levels = catalog['avatarleveldata']
                    cap = min(int(catalog['playerleveldata'][state['main']['level']]['avatarLevelLimit']), max(levels))
                    level, exp = avatar['level'], avatar.get('exp', 0) + int(config['OperationReward'])
                    if not 1 <= level <= cap:
                        raise ValueError('invalid avatar level')
                    while level < cap and exp >= int(levels[level]['exp']):
                        need = int(levels[level]['exp'])
                        if need <= 0 or level + 1 not in levels:
                            raise ValueError('invalid level data')
                        exp -= need
                        level += 1
                    if level == cap:
                        exp = min(exp, int(levels[level]['exp']))
                    avatar.update(level=level, exp=exp)
                elif kind == 2:
                    reward = int(config['OperationReward'])
                    avatar['dorm_skill_point'] = min(0xffffffff, avatar.get('dorm_skill_point', 0) + reward)
                elif kind in (3,4) and active.get('equipment'):
                    item, meta, levels = training_item(state,catalog,kind,active['id'])
                    level = item['level']
                    exp = item.get('exp',0) + int(config['OperationReward'])
                    key = 'Type'+meta['expType']
                    while level < int(meta['maxLv']) and exp >= int(levels[level][key]):
                        exp -= int(levels[level][key])
                        level += 1
                    item.update(level=level,exp=min(exp,int(levels[level][key])))
                    from modules24.avatar_equip import equipment_snapshot
                    packets.extend(equipment_snapshot(state,b'',ctx))
                else:
                    # Legacy work stored an avatar ID in an equipment slot.
                    # Never credit a different item with the same number.
                    raise ValueError('cancel legacy facility work')
                del work[str(kind)]
                state.setdefault('dormitory', {})['facility_work'] = work
                packets.append((25, _snapshot(state)))
            packets.append((702, encode('GetDormDataRsp', dorm_data(state, {}, ctx.get('growth_catalog'), ctx))))
            original.clear()
            original.update(state)
            return packets + [({'start': 728, 'finish': 730, 'cancel': 732}[operation], _uint(1, 0))]
        except (ValueError, TypeError, KeyError, OverflowError, StopIteration):
            return [({'start': 728, 'finish': 730, 'cancel': 732}[operation], _uint(1, 1))]

    registry[701] = layout_query
    registry[703] = house_query
    registry[705] = edit_room
    registry[707] = depot_query
    registry[709] = unlock_house
    registry[711] = set_avatars
    registry[713] = level_up_house
    registry[715] = _rename
    for cmd in (717,741,745):
        registry[cmd] = lambda s,b,c,cmd=cmd: _finish(s,b,c,cmd)
    registry[747] = lambda s,b,c: _transfer(s,b,c,False)
    registry[749] = lambda s,b,c: _transfer(s,b,c,True)
    registry[719] = history_query
    registry[721] = buy_furniture
    registry[723] = lambda state, request, ctx: facility_upgrade(state, request, ctx)
    registry[725] = lambda state, request, ctx: facility_upgrade(state, request, ctx, True)
    registry[727] = lambda state, request, ctx: facility(state, request, ctx, 'start')
    registry[729] = lambda state, request, ctx: facility(state, request, ctx, 'finish')
    registry[731] = lambda state, request, ctx: facility(state, request, ctx, 'cancel')
    registry[735] = set_display
    registry[743] = avatar_roll_query
    registry[780] = unlock_furniture
