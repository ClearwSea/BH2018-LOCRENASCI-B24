"""SEA 2.4 avatar interactions; field headers verified against native writers."""
from proto24 import encode, iter_fields, read_varint, varint

MODULE_NAME = "avatar_equip"
PROMOTE_MAX_TIMES = 10
HANDLED_CMDS = (26, 29, 31, 33, 35, 37, 39, 50, 74, 135, 154, 179, 191, 193, 195, 248, 332, 578, 913, 915, 927)


def load_growth_catalog(apk_path):
    """Load the pinned 2.4 cultivation rows used by the material EXP handler."""
    import hashlib
    from pathlib import Path
    from modules24.presets_gm import read_native_catalog, _available
    with Path(apk_path).open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != '41b0dfa3ed7ffb07cee808acab3691c7ada5f28361023b0c88f3b2aa2a2af042':
            raise ValueError('unexpected 2.4 donor APK')
    keys = {'materialdata': 'ID', 'materialavatarexpbonusdata': 'materialId',
            'avatardata': 'avatarID', 'avatarleveldata': 'level', 'playerleveldata': 'level',
            'avatarsubskilldata': 'avatarSubSkillId', 'avatarsubskillleveldata': 'unlockLv',
            'avatarstardata': ('avatarID', 'star'), 'weapondata': 'ID', 'stigmatadata': 'ID',
            'equipmentleveldata': 'level', 'materialexpbonusdata': 'materialId',
            'dormitoryfacilityleveldata': ('FacilityType', 'FacilityLevel'),
            'dormitoryavatarconfig': 'AvatarID', 'avatarmemoirdata': 'AvatarID',
            'dormitoryhousedata': 'HouseID', 'dormitoryroomdata': 'RoomID',
            'dormitoryfurnituredata': 'FurnitureID',
            'dormitorydecoration': ('TargetHouse', 'DecorationLevel'),
            'decorationeffect': 'EffectID',
            'stigmatamemoirdata': 'AvatarID',
            'affixrecycle': 'RecycleID', 'affixtreenode': 'id', 'affixlist': 'affixID'}
    raw = read_native_catalog(apk_path, tuple(keys))
    result = {}
    for table, key in keys.items():
        rows = {}
        for row in raw[table]:
            if _available(row):
                ident = tuple(int(row[k]) for k in key) if isinstance(key, tuple) else int(row[key])
                if ident in rows:
                    raise ValueError('duplicate growth metadata')
                rows[ident] = row
        result[table] = rows
    return result


def _growth_packets(state, rsp):
    from types import SimpleNamespace
    import server24
    main = encode('GetMainDataRsp', server24.response('GetMainData', {}, SimpleNamespace(data=state)))
    equipment = equipment_snapshot(state, b'', {})[0][1]
    return [(11, main), (25, _snapshot(state)), (27, equipment), rsp]


def _request_scalars(raw):
    result = {}
    for tag, wire, value in iter_fields(raw):
        if wire != 0 or value > 0xffffffff:
            raise ValueError('invalid growth request')
        result[tag] = value
    return result


def _msg(tag, raw):
    return varint(tag << 3 | 2) + varint(len(raw)) + raw


def _equipment_request(raw):
    main = None
    ingredients = []
    for tag, wire, value in iter_fields(raw):
        if tag not in (1, 2):
            continue
        if wire != 2:
            raise ValueError('invalid equipment request')
        if tag == 1:
            if main is not None:
                raise ValueError('duplicate target')
            main = _request_scalars(value)
        else:
            for n, w, item in iter_fields(value):
                if n == 1:
                    if w != 2:
                        raise ValueError('invalid equipment ingredient')
                    ingredients.append(_request_scalars(item))
    if main is None or not ingredients:
        raise ValueError('equipment target and ingredients required')
    return main, ingredients


def _equipment_target(state, catalog, descriptor):
    kind, uid = descriptor.get(1, 0), descriptor.get(2, 0)
    if kind not in (3, 4) or not uid or descriptor.get(3, 0):
        raise ValueError('invalid equipment target')
    inventory = 'weapon_list' if kind == 3 else 'stigmata_list'
    table = 'weapondata' if kind == 3 else 'stigmatadata'
    item = next((x for x in state[inventory] if x['unique_id'] == uid), None)
    if item is None or item['id'] not in catalog[table]:
        raise ValueError('equipment target not owned')
    return kind, uid, inventory, item, catalog[table][item['id']]


def working_gear(state):
    return {r['id'] for k,r in state.get('dormitory',{}).get('facility_work',{}).items()
            if k in ('3','4') and r.get('equipment')}


def saved_loadouts(state):
    story = state.get('extra_progress', {})
    return story.get('sets', {}).get(str(1-story.get('mode',0)), {})


def team_references(state, key):
    for area, group in (('openworld_runtime','teams'), ('exboss_runtime','bosses')):
        for row in state.get(area,{}).get(group,{}).values():
            if row.get(key):
                yield row[key]


def protected_gear(state, kind):
    ids = working_gear(state)
    for slots in saved_loadouts(state).values():
        ids.update(slots)
    for refs in team_references(state, 'weapons' if kind==3 else 'stigmata'):
        ids.update(refs)
    return ids


def evolve_refs(state, catalog, kind, uid, new_uid):
    # Validate only affected loadouts. An unrelated stale slot must not lock the bag.
    costs = {i['unique_id']: int(catalog[table][i['id']]['cost'])
             for bag,table in (('weapon_list','weapondata'),('stigmata_list','stigmatadata'))
             for i in state[bag] if i['id'] in catalog[table]}
    for avatar in state['avatar_list']:
        worn = [avatar.get(k,0) for k in SLOTS.values()]
        stored = saved_loadouts(state).get(str(avatar['avatar_id']), [])
        for slots in (worn, stored):
            if uid not in slots:
                continue
            slots[slots.index(uid)] = new_uid
            if sum(costs.get(i,0) for i in slots) > int(catalog['avatarleveldata'][avatar['level']]['cost']):
                raise ValueError('evolution would overload a loadout')
    for refs in team_references(state, 'weapons' if kind==3 else 'stigmata'):
        for index, old in enumerate(refs):
            if old == uid:
                refs[index] = new_uid


def equipment_grow(state, req_bytes, ctx, evolve=False):
    from copy import deepcopy
    import struct
    catalog = ctx.get('growth_catalog')
    if not isinstance(catalog, dict):
        raise ValueError('equipment growth requires growth_catalog')
    main, ingredients = _equipment_request(req_bytes)
    preview = deepcopy(state)
    rsp = 38 if evolve else 32
    try:
        kind, uid, inventory, item, meta = _equipment_target(preview, catalog, main)
        if uid in working_gear(preview):
            raise ValueError('equipment in training')
        costs = {}
        for row in ingredients:
            if row.get(1) != 1 or not row.get(2) or not row.get(3):
                raise ValueError('only material ingredients supported')
            ident, count = row[2], row[3]
            costs[ident] = costs.get(ident, 0) + count
        owned = {x['id']: x for x in preview['material_list']}
        if any(ident not in catalog['materialdata'] or owned.get(ident, {}).get('num', 0) < count for ident, count in costs.items()):
            raise ValueError('insufficient equipment materials')
        level = item['level']
        levels = catalog['equipmentleveldata']
        if evolve:
            next_id = int(meta['evoID'])
            table = catalog['weapondata' if kind == 3 else 'stigmatadata']
            target = table.get(next_id)
            if not target or level != int(meta['maxLv']) or target['baseType'] != meta['baseType']:
                raise ValueError('equipment evolution unavailable')
            if kind == 4 and target.get('setID') != meta.get('setID'):
                raise ValueError('stigmata set mismatch')
            required = {}
            for part in meta['evoMaterial'].split(','):
                if part:
                    ident, count = map(int, part.split(':'))
                    if ident and count:
                        required[ident] = required.get(ident, 0) + count
            if not required or costs != required:
                raise ValueError('equipment evolution recipe mismatch')
            coin = int(levels[level]['weaponEvoCost' if kind == 3 else 'stigmataEvoCost'])
        else:
            f32 = lambda x: struct.unpack('<f', struct.pack('<f', x))[0]
            gain = f32(0)
            for ident, count in costs.items():
                mat = catalog['materialdata'][ident]
                base = f32(float(mat['gearExpProvideBase']))
                bonus_row = catalog['materialexpbonusdata'].get(ident)
                bonus = f32(float(bonus_row['weaponExpBonus' if kind == 3 else 'stigmataExpBonus']) / 100) if bonus_row else 1.0
                gain = f32(gain + f32(f32(base * f32(count)) * bonus))
            gain = int(gain)
            if gain <= 0 or level >= int(meta['maxLv']):
                raise ValueError('equipment EXP unavailable')
            # SEA 2.4 client preview on material 3000 shows 200 coins for
            # 200 EXP; charge the displayed amount for this compatibility rule.
            coin = gain
        if preview['main']['scoin'] < coin:
            raise ValueError('insufficient equipment coins')
        preview['main']['scoin'] -= coin
        for ident, count in costs.items():
            owned[ident]['num'] -= count
        if evolve:
            used = {x['unique_id'] for key in ('weapon_list', 'stigmata_list') for x in preview[key]}
            new_uid = max(used, default=0) + 1
            if new_uid > 0xffffffff:
                raise ValueError('equipment uid exhausted')
            replacement = dict(item, unique_id=new_uid, id=next_id, level=1, exp=0)
            preview[inventory].remove(item)
            preview[inventory].append(replacement)
            evolve_refs(preview, catalog, kind, uid, new_uid)
            if kind == 4 and str(uid) in preview.get('stigmata_affixes', {}):
                preview['stigmata_affixes'][str(new_uid)] = preview['stigmata_affixes'].pop(str(uid))
            for avatar in preview['avatar_list']:
                for slot in SLOTS.values():
                    if avatar.get(slot) == uid:
                        avatar[slot] = new_uid
            descriptor = b'\x08' + varint(kind) + b'\x10' + varint(new_uid)
            deletion = _msg(1 if kind == 3 else 2, varint(uid))
            packets = [(28, deletion)] + _growth_packets(preview, (rsp, b'\x08\x00' + _msg(2, descriptor)))
        else:
            exp = item.get('exp', 0) + gain
            maximum = int(meta['maxLv'])
            while level < maximum and exp >= int(levels[level]['Type' + meta['expType']]):
                exp -= int(levels[level]['Type' + meta['expType']]); level += 1
            if level == maximum:
                exp = min(exp, int(levels[level]['Type' + meta['expType']]))
            item.update(level=level, exp=exp)
            descriptor = b'\x08' + varint(kind) + b'\x10' + varint(uid)
            packets = _growth_packets(preview, (rsp, b'\x08\x00' + _msg(2, descriptor) + b'\x18\x64'))
    except (ValueError, KeyError, OverflowError):
        return [(rsp, b'\x08\x01')]
    state.clear(); state.update(preview)
    return packets


def equipment_power_up(state, raw, ctx):
    return equipment_grow(state, raw, ctx)


def equipment_evo(state, raw, ctx):
    return equipment_grow(state, raw, ctx, True)


def _rune_wire(rune):
    return b'\x08' + varint(rune['rune_id']) + b'\x10' + varint(rune['strength_percent'])


def project_stigmata(state, item):
    row = dict(item)
    affix = state.get('stigmata_affixes', {}).get(str(item['unique_id']))
    if affix is not None:
        for key in ('slot_num', 'refine_value'):
            row[key] = affix[key]
        for key in ('rune_list', 'wait_select_rune_list'):
            row[key] = [_rune_wire(r) for r in affix.get(key, [])]
    return row


def equipment_snapshot(state, raw, ctx):
    from proto24 import decode
    request = decode('GetEquipmentDataReq', raw)
    selectors = ('weapon_unique_id_list', 'stigmata_unique_id_list', 'material_id_list')
    is_all = not request or all(request.get(k) == [0] for k in selectors)
    result = {'retcode': 0, 'is_all': is_all}
    for key, message, identity, selector in (('weapon_list', 'Weapon', 'unique_id', selectors[0]),
            ('stigmata_list', 'Stigmata', 'unique_id', selectors[1]),
            ('material_list', 'Material', 'id', selectors[2])):
        result[key] = [encode(message, project_stigmata(state, row) if key == 'stigmata_list' else row)
                       for row in state[key] if is_all or row[identity] in request.get(selector, [])]
    return [(27, encode('GetEquipmentDataRsp', result))]


def _draw_affixes(catalog, tree, count):
    import secrets
    if count == 0: return []
    node = int(tree['nodeNumSingle']); level = (node // 100) % 10
    pool = [r for r in catalog['affixlist'].values() if int(r['level']) == level]
    if not pool: raise ValueError('missing affix pool')
    first = secrets.choice(pool); chosen = [first]
    if count == 2:
        group = int(first['uniqueGroup'])
        allowed = [r for r in pool if r['affixID'] != first['affixID'] and not (group and int(r['uniqueGroup']) == group)]
        if not allowed: raise ValueError('missing compatible affix')
        chosen.append(secrets.choice(allowed))
    return [{'rune_id':int(r['affixID']), 'strength_percent':secrets.randbelow(101)} for r in chosen]


def identify_stigmata(state, raw, ctx):
    from copy import deepcopy
    import secrets
    uid = _request_scalars(raw).get(1, 0)
    catalog = ctx.get('growth_catalog')
    if not isinstance(catalog, dict): raise ValueError('identify requires growth_catalog')
    preview = deepcopy(state)
    try:
        item = next(x for x in preview['stigmata_list'] if x['unique_id'] == uid)
        meta = catalog['stigmatadata'][item['id']]
        if item.get('is_affix_identify', False) or int(meta['canRefine']) != 1: raise ValueError('not identifiable')
        weights = [int(x) for x in meta['affixDefault'].split(',')]
        if len(weights) != 3 or any(x < 0 for x in weights) or not sum(weights): raise ValueError('invalid weights')
        choice = secrets.randbelow(sum(weights)); slot = 0
        for slot,weight in enumerate(weights):
            if choice < weight: break
            choice -= weight
        tree = catalog['affixtreenode'][int(meta['affixTreeId'])]
        runes = _draw_affixes(catalog, tree, slot)
        preview.setdefault('stigmata_affixes', {})[str(uid)] = {'slot_num':slot, 'rune_list':runes, 'wait_select_rune_list':[], 'refine_value':0}
        item['is_affix_identify'] = True
        packets = equipment_snapshot(preview, b'', {}) + [(192, b'\x08\x00')]
    except (ValueError, KeyError, TypeError, StopIteration, OverflowError):
        return [(192, b'\x08\x01')]
    state.clear(); state.update(preview)
    return packets


def refine_stigmata(state, raw, ctx):
    from copy import deepcopy
    import secrets
    from modules24.battle_stage import _fields, _scalar
    fields = _fields(raw); kind = _scalar(fields, 1); uid = _scalar(fields, 2)
    containers = [v for n,w,v in fields if n == 3 and w == 2]
    if len(containers) != 1 or kind not in (1, 2): return [(194, b'\x08\x01')]
    catalog = ctx.get('growth_catalog')
    if not isinstance(catalog, dict): raise ValueError('refine requires growth_catalog')
    preview = deepcopy(state)
    try:
        item = next(x for x in preview['stigmata_list'] if x['unique_id'] == uid)
        meta = catalog['stigmatadata'][item['id']]
        if int(meta['canRefine']) != 1: raise ValueError('not refinable')
        sidecar = preview.setdefault('stigmata_affixes', {})
        affix = sidecar.setdefault(str(uid), {'slot_num': item.get('slot_num', 0), 'rune_list': [], 'wait_select_rune_list': [], 'refine_value': 0})
        slot = affix['slot_num']
        if not item.get('is_affix_identify', True) and slot != 0: raise ValueError('not refinable')
        if slot not in (0,1,2) or affix['wait_select_rune_list'] or kind == 2 and slot == 2: raise ValueError('invalid refine state')
        tree = catalog['affixtreenode'][int(meta['affixTreeId'])]
        field = 'refineCost_0to1' if slot == 0 else ('refineCost_1to2' if kind == 2 else 'refineCost_' + str(slot))
        expected = {}
        for part in tree[field].split(','):
            if part:
                mid, amount = map(int, part.split(':')); expected[mid] = expected.get(mid, 0) + amount
        supplied = {}
        for n,w,v in iter_fields(containers[0]):
            if n != 1: continue
            if w != 2: raise ValueError('invalid consume item')
            desc = _request_scalars(v); mid, amount = desc.get(2,0), desc.get(3,0)
            if desc.get(1) != 1 or mid in supplied or not mid or not amount: raise ValueError('invalid consume material')
            supplied[mid] = amount
        if not expected or supplied != expected: raise ValueError('incorrect recipe')
        stacks = {m['id']:m for m in preview['material_list']}
        if any(mid not in stacks or stacks[mid]['num'] < amount for mid,amount in expected.items()): raise ValueError('not enough materials')
        # Compatibility pool follows the 1.9 local node-to-level policy.
        count = 1 if slot == 0 else (2 if kind == 2 else slot)
        runes = _draw_affixes(catalog, tree, count)
        for mid,amount in expected.items(): stacks[mid]['num'] -= amount
        if not slot:
            item['is_affix_identify'] = True
            affix.update(slot_num=1, rune_list=runes)
        else:
            affix['wait_select_rune_list'] = runes
            if kind == 2: affix['slot_num'] = 2
            affix['refine_value'] += 1
        response = b'\x08\x00' + b''.join(_msg(2, _rune_wire(r)) for r in runes)
        packets = equipment_snapshot(preview, b'', {}) + [(194, response)]
    except (ValueError, KeyError, TypeError, StopIteration, OverflowError):
        return [(194, b'\x08\x01')]
    state.clear(); state.update(preview)
    return packets


def promote_stigmata_rune(state, raw, ctx):
    """332 improves one existing rune. It never creates a pending reroll."""
    from copy import deepcopy
    import secrets

    def reply(code):
        return [(333, b'\x08' + varint(code))]

    try:
        fields = list(iter_fields(raw))
        if len(fields) != 1 or fields[0][:2] != (1, 0):
            return reply(1)
        uid = fields[0][2]
        item = next((x for x in state['stigmata_list'] if x['unique_id'] == uid), None)
        if not uid or item is None:
            return reply(2)
        if not item.get('is_affix_identify', True):
            return reply(4)
        used = item.get('promote_times', 0)
        if type(used) is not int or used < 0:
            return reply(1)
        if used >= PROMOTE_MAX_TIMES:
            return reply(6)
        catalog = ctx['growth_catalog']
        meta = catalog['stigmatadata'][item['id']]
        affix = state.get('stigmata_affixes', {}).get(str(uid))
        if (not affix or int(meta['canRefine']) != 1 or affix['wait_select_rune_list']
                or not 1 <= len(affix['rune_list']) <= affix['slot_num'] <= 2):
            return reply(5)
        choices = []
        for index, rune in enumerate(affix['rune_list']):
            if rune['rune_id'] not in catalog['affixlist'] or not 0 <= rune['strength_percent'] <= 100:
                return reply(5)
            if rune['strength_percent'] < 100:
                choices.append(index)
        if not choices:
            return reply(5)
        tree = catalog['affixtreenode'][int(meta['affixTreeId'])]
        costs = {}
        for pair in tree['refineCost_core'].split(','):
            mid, num = map(int, pair.split(':'))
            if mid <= 0 or num <= 0:
                return reply(1)
            costs[mid] = costs.get(mid, 0) + num
        preview = deepcopy(state)
        stacks = {m['id']: m for m in preview['material_list']}
        if any(mid not in stacks or stacks[mid]['num'] < num for mid, num in costs.items()):
            return reply(3)
        for mid, num in costs.items():
            stacks[mid]['num'] -= num
        # The SEA material promises a small increase but specifies no roll size.
        # Use one percentage step of the existing 0..100 scale.
        target = preview['stigmata_affixes'][str(uid)]['rune_list'][secrets.choice(choices)]
        target['strength_percent'] += 1
        next(x for x in preview['stigmata_list'] if x['unique_id'] == uid)['promote_times'] = used + 1
        packets = equipment_snapshot(preview, b'', {}) + reply(0)
    except (KeyError, TypeError, ValueError, OverflowError, IndexError):
        return reply(1)
    state.update(stigmata_affixes=preview['stigmata_affixes'], material_list=preview['material_list'],
                 stigmata_list=preview['stigmata_list'])
    return packets


def select_stigmata_rune(state, raw, ctx):
    from copy import deepcopy
    values = _request_scalars(raw); uid = values.get(1, 0); select = values.get(2, 0)
    if select not in (0,1): return [(196, b'\x08\x01')]
    preview = deepcopy(state)
    affix = preview.get('stigmata_affixes', {}).get(str(uid))
    if not affix or not affix.get('wait_select_rune_list'): return [(196, b'\x08\x03')]
    if select: affix['rune_list'] = affix['wait_select_rune_list']
    affix['slot_num'] = max(int(affix.get('slot_num', 0)), len(affix['rune_list']))
    affix['wait_select_rune_list'] = []
    packets = equipment_snapshot(preview, b'', {}) + [(196, b'\x08\x00')]
    state.clear(); state.update(preview)
    return packets


def protect_equipment(state, raw, ctx):
    from modules24.battle_stage import _fields, _scalar, _repeated_uint, _uint
    fields = _fields(raw)
    flag = _scalar(fields, 1)  # false can be omitted by protobuf
    if flag > 1 or sum(n == 1 for n, _, _ in fields) > 1 or any(n not in (1,2,3) for n,_,_ in fields):
        return [(75, _uint(1, 1))]
    targets, seen = [], set()
    for tag, name in ((2, 'weapon_list'), (3, 'stigmata_list')):
        inventory = {item['unique_id']: item for item in state[name]}
        for uid in _repeated_uint(fields, tag):
            if not uid or uid in seen or uid not in inventory:
                return [(75, _uint(1, 2))]
            seen.add(uid)
            targets.append(inventory[uid])
    if not targets:
        return [(75, _uint(1, 1))]
    for item in targets:
        item['is_protected'] = bool(flag)
        item['cancel_protect_time'] = 0
    return equipment_snapshot(state, b'', {}) + [(75, _uint(1, 0))]


def disjoin_equipment(state, req_bytes, ctx):
    """Recycle an unequipped batch using SEA native per-item recipes."""
    from copy import deepcopy
    from modules24.battle_stage import _fields, _repeated_uint, _scalar
    fields = _fields(req_bytes)
    kind = _scalar(fields, 1)
    uids = _repeated_uint(fields, 2)
    mode = _scalar(fields, 3, 1)
    catalog = ctx.get('growth_catalog')
    if not isinstance(catalog, dict):
        raise ValueError('equipment recycling requires growth_catalog')
    if kind not in (3, 4) or mode != 1 or not uids or len(uids) > 100 or len(uids) != len(set(uids)) or not all(uids):
        return [(180, b'\x08\x01')]
    preview = deepcopy(state)
    key, table = ('weapon_list', 'weapondata') if kind == 3 else ('stigmata_list', 'stigmatadata')
    try:
        items = {x['unique_id']: x for x in preview[key]}
        if len(items) != len(preview[key]): raise ValueError('duplicate uid')
        equipped = {a.get(slot, 0) for a in preview['avatar_list'] for slot in SLOTS.values()}
        from modules24.island_data24 import GRAND_KEY_WEAPONS
        keys = {i for ids in GRAND_KEY_WEAPONS.values() for i in ids}
        equipped.update(protected_gear(preview,kind))
        outputs = {}; price = 0
        for uid in uids:
            item = items[uid]
            if uid in equipped or item.get('is_protected', False): raise ValueError('protected or equipped')
            meta = catalog[table][item['id']]
            if kind == 3 and item['id'] in keys:
                raise ValueError('divine key')
            price += int(meta['DisjoinScoinCost'])
            for part in meta['DisjoinAddMaterial'].split(','):
                if not part: continue
                ident, count = map(int, part.split(':'))
                if ident <= 0 or count <= 0: raise ValueError('invalid recycling recipe')
                outputs[ident] = outputs.get(ident, 0) + count
            if kind == 4 and preview.get('stigmata_affixes', {}).get(str(uid), {}).get('slot_num', item.get('slot_num', 0)):
                recycle = catalog.get('affixrecycle', {}).get(int(meta['RecycleID']))
                if recycle is None: raise ValueError('missing affix recycle metadata')
                for part in recycle['materialList'].split(','):
                    if part:
                        ident, count = map(int, part.split(':'))
                        if ident <= 0 or count <= 0: raise ValueError('invalid affix recycle recipe')
                        outputs[ident] = outputs.get(ident, 0) + count
        if price < 0 or preview['main']['scoin'] < price: raise ValueError('insufficient coins')
        stacks = {x['id']: x for x in preview['material_list']}
        if len(stacks) != len(preview['material_list']): raise ValueError('duplicate material')
        for ident, amount in outputs.items():
            meta = catalog['materialdata'][ident]
            stack = stacks.get(ident)
            old = stack['num'] if stack else 0
            if old + amount > int(meta['quantityLimit']): raise ValueError('material limit')
            if stack: stack['num'] += amount
            else: preview['material_list'].append({'id': ident, 'num': amount})
        preview['main']['scoin'] -= price
        preview[key] = [x for x in preview[key] if x['unique_id'] not in set(uids)]
        if kind == 4:
            for uid in uids: preview.get('stigmata_affixes', {}).pop(str(uid), None)
        deletion = b''.join(_msg(1 if kind == 3 else 2, varint(uid)) for uid in uids)
        response = b'\x08\x00' + b''.join(b'\x10' + varint(uid) for uid in uids)
        packets = [(28, deletion)] + _growth_packets(preview, (180, response))
    except (ValueError, KeyError, TypeError, OverflowError):
        return [(180, b'\x08\x01')]
    state.clear(); state.update(preview)
    return packets


def star_up(state, req_bytes, ctx):
    from copy import deepcopy
    ident = _request_scalars(req_bytes).get(1, 0)
    catalog = ctx.get('growth_catalog')
    if not isinstance(catalog, dict):
        raise ValueError('avatar star requires growth_catalog')
    preview = deepcopy(state)
    avatar = next((a for a in preview.get('avatar_list', []) if a.get('avatar_id') == ident), None)
    if not avatar:
        return [(30, b'\x08\x01')]
    rank = avatar['star']
    rows = catalog['avatarstardata']
    if not rank:
        meta = catalog['avatardata'].get(ident)
        if not meta:
            return [(30, b'\x08\x01')]
        base = int(meta.get('baseAvatarID', 0))
        if base and not any(a.get('avatar_id') == base and a.get('star', 0) for a in preview['avatar_list']):
            return [(30, b'\x08\x01')]
        unlock = int(meta['unlockStar'])
        if unlock < 1 or (ident, unlock) not in rows or any((ident, i) not in rows for i in range(unlock)):
            return [(30, b'\x08\x01')]
        need = sum(int(rows[(ident, i)]['upgradeFragment']) for i in range(unlock))
        weapon_id = int(meta['initialWeapon'])
        if need <= 0 or avatar.get('fragment', 0) < need or weapon_id not in catalog['weapondata']:
            return [(30, b'\x08\x01')]
        if len(preview['weapon_list']) + len(preview['stigmata_list']) >= preview['main']['equipment_size_limit']:
            return [(30, b'\x08\x01')]
        used = {item['unique_id'] for key in ('weapon_list', 'stigmata_list') for item in preview[key]}
        uid = max(used, default=0) + 1
        if uid > 0xffffffff:
            return [(30, b'\x08\x01')]
        preview['weapon_list'].append({'unique_id': uid, 'id': weapon_id, 'level': 1, 'exp': 0})
        avatar.update(star=unlock, fragment=avatar['fragment'] - need, level=1, exp=0, weapon_unique_id=uid)
        packets = _growth_packets(preview, (30, b'\x08\x00'))
        state.clear(); state.update(preview)
        return packets
    if (ident, rank) not in rows or (ident, rank + 1) not in rows:
        return [(30, b'\x08\x01')]
    need = int(rows[(ident, rank)]['upgradeFragment'])
    if need <= 0 or avatar.get('fragment', 0) < need:
        return [(30, b'\x08\x01')]
    avatar.update(star=rank + 1, fragment=avatar['fragment'] - need)
    packets = _growth_packets(preview, (30, b'\x08\x00'))
    state.clear(); state.update(preview)
    return packets


def skill_up(state, req_bytes, ctx):
    from copy import deepcopy
    fields = _request_scalars(req_bytes)
    ident, skill_id, sub_id = (fields.get(i, 0) for i in (1, 2, 3))
    all_levels = fields.get(4, 0)
    catalog = ctx.get('growth_catalog')
    if not isinstance(catalog, dict):
        raise ValueError('avatar skill requires growth_catalog')
    preview = deepcopy(state)
    avatar = next((a for a in preview.get('avatar_list', []) if a.get('avatar_id') == ident and a.get('star', 0)), None)
    if avatar is None:
        return [(51, b'\x08\x02')]
    avatar_row = catalog['avatardata'].get(ident)
    sub = catalog['avatarsubskilldata'].get(sub_id)
    if not avatar_row or skill_id not in [int(x) for x in avatar_row['skillList'].split(',') if x]:
        return [(51, b'\x08\x03')]
    if not sub or int(sub['skillId']) != skill_id:
        return [(51, b'\x08\x04')]
    skills = preview.setdefault('avatar_skills', {}).setdefault(str(ident), [])
    skill = next((x for x in skills if x['skill_id'] == skill_id), None)
    stored = next((x for x in skill.get('sub_skill_list', []) if x['sub_skill_id'] == sub_id), None) if skill else None
    level = stored.get('level', 0) if stored else 0
    upgraded = 0
    def pairs(raw):
        return [tuple(map(int, x.split(':'))) for x in raw.split(',') if x]
    while level < int(sub['maxLv']):
        required = int(sub['unlockLv']) + level * int(sub['unlockLvAdd'])
        if avatar['level'] < required:
            code = 5; break
        star = int(sub['unlockStar']) if not level else dict(pairs(sub['upLevelStarNeedList'])).get(level + 1, 0)
        if avatar['star'] < star:
            code = 6; break
        if level:
            level_row = catalog['avatarsubskillleveldata'].get(required)
            if not level_row:
                raise ValueError('missing skill level metadata')
            coin = int(level_row['SCoin_' + str(int(sub['lvUpScoinType']) + 1)])
            cost_rows = pairs(level_row['Item_' + str(int(sub['lvUpItemType']) + 1)])
            points = int(sub['preLvPoint'])
        else:
            coin, points = int(sub['unlockScoin']), int(sub['unlockPoint'])
            cost_rows = pairs(sub['unlockItemList'])
        costs = {}
        for item, amount in cost_rows:
            if item and amount:
                costs[item] = costs.get(item, 0) + amount
        inventory = {row['id']: row for row in preview.get('material_list', [])}
        if preview['main'].get('scoin', 0) < coin:
            code = 7; break
        if preview['main'].get('skill_point', 0) < points:
            code = 8; break
        if any(inventory.get(item, {}).get('num', 0) < amount for item, amount in costs.items()):
            code = 9; break
        preview['main']['scoin'] -= coin
        preview['main']['skill_point'] -= points
        for item, amount in costs.items():
            inventory[item]['num'] -= amount
        level += 1
        upgraded += 1
        if not all_levels:
            break
    if not upgraded:
        return [(51, b'\x08' + varint(10 if level >= int(sub['maxLv']) else code))]
    if skill is None:
        skill = {'skill_id': skill_id, 'sub_skill_list': []}
        skills.append(skill)
    if stored is None:
        skill.setdefault('sub_skill_list', []).append({'sub_skill_id': sub_id, 'level': level, 'is_mask': False})
    else:
        stored['level'] = level
    packets = _growth_packets(preview, (51, b'\x08\x00'))
    state.clear(); state.update(preview)
    return packets


def grow_avatar(state, req_bytes, ctx):
    """Consume EXP material and synchronize the committed avatar and inventory."""
    from copy import deepcopy
    import struct
    values = {}
    for tag, wire, value in iter_fields(req_bytes):
        if tag in (1, 2, 3):
            if wire != 0 or value > 0xffffffff:
                raise ValueError('invalid avatar EXP request')
            values[tag] = value
    avatar_id, material_id, count = (values.get(i, 0) for i in (1, 2, 3))
    catalog = ctx.get('growth_catalog')
    if not isinstance(catalog, dict):
        raise ValueError('avatar EXP requires growth_catalog')
    preview = deepcopy(state)
    avatar = next((a for a in preview.get('avatar_list', []) if a.get('avatar_id') == avatar_id and a.get('star', 0)), None)
    if not avatar:
        return [(36, b'\x08\x02')]
    material = next((m for m in preview.get('material_list', []) if m.get('id') == material_id), None)
    row = catalog['materialdata'].get(material_id)
    if not count or not material or material.get('num', 0) < count:
        return [(36, b'\x08\x04')]
    if not row or float(row['characterExpProvide']) <= 0:
        return [(36, b'\x08\x05')]
    avatar_row = catalog['avatardata'][avatar_id]
    levels = catalog['avatarleveldata']
    cap = min(int(catalog['playerleveldata'][preview['main']['level']]['avatarLevelLimit']), max(levels))
    level, exp = avatar['level'], avatar.get('exp', 0)
    if not 1 <= level <= cap or exp > int(levels[level]['exp']):
        raise ValueError('invalid avatar level or experience')
    if level == cap:
        return [(36, b'\x08\x03')]
    f32 = lambda x: struct.unpack('<f', struct.pack('<f', x))[0]
    bonus_row = catalog['materialavatarexpbonusdata'].get(material_id)
    bonus_field = {1: 'biologyExpBonus', 2: 'psychoExpBonus', 3: 'mechanicExpBonus'}.get(int(avatar_row['attribute']))
    bonus = f32(f32(float(bonus_row[bonus_field])) / f32(100)) if bonus_row and bonus_field else 1.0
    exp += int(f32(f32(bonus * f32(float(row['characterExpProvide']))) * f32(count)))
    while level < cap and exp >= int(levels[level]['exp']):
        exp -= int(levels[level]['exp'])
        level += 1
    if level == cap:
        exp = min(exp, int(levels[level]['exp']))
    avatar.update(level=level, exp=exp)
    material['num'] -= count
    avatar_packet = _snapshot(preview)
    equipment_packet = equipment_snapshot(preview, b'', {})[0][1]
    state.clear(); state.update(preview)
    return [(25, avatar_packet), (27, equipment_packet), (36, b'\x08\x00')]


def gal_trigger(state, req_bytes, ctx):
    """Select the first client-provided native candidate deterministically."""
    avatar_id, candidates = 0, []
    for tag, wire, value in iter_fields(req_bytes):
        if tag == 1 and wire == 0:
            avatar_id = value
        elif tag == 2 and wire == 0:
            candidates.append(value)
        elif tag == 2 and wire == 2:
            offset = 0
            while offset < len(value):
                item, offset = read_varint(value, offset)
                candidates.append(item)
        elif tag in (1, 2):
            raise ValueError('invalid gal trigger wire type')
    if avatar_id > 0xffffffff or any(v > 0xffffffff for v in candidates):
        raise ValueError('gal trigger uint32 overflow')
    owned = any(a.get('avatar_id') == avatar_id and a.get('star', 0)
                for a in state.get('avatar_list', []))
    candidates = [v for v in candidates if v and v // 10000 == avatar_id]
    if not owned or not candidates:
        return [(914, b'\x08\x01')]
    return [(914, b'\x08\x00\x10' + varint(candidates[0]) + b'\x18' + varint(avatar_id))]


def take_gal_trigger(state, req_bytes, ctx):
    """Complete a GalInteract bubble event (915 -> 916), grant goodfeel, and push avatar snapshot."""
    avatar_id, event_id = 0, 0
    for tag, wire, value in iter_fields(req_bytes):
        if tag == 1 and wire == 0:
            avatar_id = value
        elif tag == 2 and wire == 0:
            event_id = value
    avatar = next((a for a in state.get('avatar_list', [])
                   if a.get('avatar_id') == avatar_id and a.get('star', 0)), None)
    if not avatar_id or avatar is None:
        return [(916, encode('TakeGalInteractTriggerEventRsp', {'retcode': 1}))]
    avatar['touch_goodfeel'] = min(0xffffffff, avatar.get('touch_goodfeel', 0) + 50)
    avatar['today_has_add_goodfeel'] = min(0xffffffff, avatar.get('today_has_add_goodfeel', 0) + 50)
    avatar.setdefault('stage_goodfeel', 0)
    rsp = encode('TakeGalInteractTriggerEventRsp', {
        'retcode': 0,
        'avatar_id': avatar_id,
        'event_id': event_id,
    })
    return [(25, _snapshot(state)), (916, rsp)]


def add_goodfeel(state, req_bytes, ctx):
    values = {}
    for number, wire, value in iter_fields(req_bytes):
        if number in (1, 2, 3):
            if wire != 0:
                raise ValueError("invalid AddGoodfeelReq wire type")
            values[number] = value
    avatar_id = values.get(1, 0)
    amount = values.get(2, 0)
    # add_goodfeel is int32; negative values are not accepted by the 1.9 handler.
    amount &= 0xffffffff
    if amount & 0x80000000:
        amount -= 1 << 32
    avatar = next((a for a in state.get("avatar_list", [])
                   if a.get("avatar_id") == avatar_id), None)
    if not avatar_id or not avatar or not avatar.get('star') or amount < 0:
        return [(155, b"\x08\x01")]
    avatar["touch_goodfeel"] = min(0xffffffff, avatar.get("touch_goodfeel", 0) + amount)
    avatar["today_has_add_goodfeel"] = min(0xffffffff, avatar.get("today_has_add_goodfeel", 0) + amount)
    avatar.setdefault("stage_goodfeel", 0)
    return [(155, b"\x08" + varint(0))]


def project_avatar(state, avatar):
    row = {'touch_goodfeel': 0, 'stage_goodfeel': 0, **avatar}
    skills = state.get('avatar_skills', {}).get(str(avatar['avatar_id']), [])
    def uint(tag, value):
        return varint(tag << 3) + varint(value)
    def msg(tag, data):
        return varint(tag << 3 | 2) + varint(len(data)) + data
    if skills:
        row['skill_list'] = [uint(1, skill['skill_id']) + b''.join(
            msg(2, uint(1, sub['sub_skill_id']) + uint(2, sub.get('level', 0)) + uint(3, int(sub.get('is_mask', False))))
            for sub in skill.get('sub_skill_list', [])) for skill in skills]
    return row


def _snapshot(state):
    rows = [encode('Avatar', project_avatar(state, avatar)) for avatar in state.get('avatar_list', [])]
    return encode('GetAvatarDataRsp', {'retcode': 0, 'avatar_list': rows, 'is_all': True})


def set_dress(state, req_bytes, ctx):
    values = {}
    for tag, wire, value in iter_fields(req_bytes):
        if tag in (1, 2):
            if wire != 0 or value > 0xffffffff:
                raise ValueError('invalid SetDressReq')
            values[tag] = value
    avatar_id, dress_id = values.get(1, 0), values.get(2, 0)
    avatar = next((a for a in state.get('avatar_list', []) if a.get('avatar_id') == avatar_id), None)
    if not avatar or not avatar.get('star', 0):
        return [(249, b'\x08\x02')]
    if dress_id not in (0, avatar_id):
        # M must provide the metadata corresponding to the data actually used
        # by the running client; a missing provider is not a successful change.
        lookup = ctx.get('metadata')
        if not callable(lookup):
            raise ValueError('SetDress requires SEA metadata provider')
        row = lookup('dressdata', dress_id)
        if row is None or dress_id not in avatar.get('dress_list', []):
            return [(249, b'\x08\x03')]
        if avatar_id not in row.get('avatarIDList', []) or row.get('dressType') != 1:
            return [(249, b'\x08\x04')]
    from copy import deepcopy
    preview = deepcopy(state)
    for other in preview['avatar_list']:
        if other.get('avatar_id') == avatar_id:
            other['dress_id'] = 0 if dress_id in (0, avatar_id) else dress_id
        elif dress_id and other.get('dress_id') == dress_id:
            other['dress_id'] = 0
    snapshot = _snapshot(preview)
    state['avatar_list'] = preview['avatar_list']
    return [(249, b'\x08\x00'), (25, snapshot)]


SLOTS = {1: 'weapon_unique_id', 2: 'stigmata_unique_id_1',
         3: 'stigmata_unique_id_2', 4: 'stigmata_unique_id_3'}


def dress_equipment(state, req_bytes, ctx):
    values = {}
    for tag, wire, value in iter_fields(req_bytes):
        if tag in (1, 2, 3):
            if wire != 0 or value > 0xffffffff:
                raise ValueError('invalid DressEquipmentReq')
            values[tag] = value
    avatar_id, slot, uid = values.get(1, 0), values.get(2, 0), values.get(3, 0)
    avatars = state.get('avatar_list', [])
    avatar = next((a for a in avatars if a.get('avatar_id') == avatar_id), None)
    if not avatar or not avatar.get('star') or uid in working_gear(state):
        return [(40, b'\x08\x02')]
    if slot not in SLOTS or (slot == 1 and uid == 0):
        return [(40, b'\x08\x05')]
    lookup = ctx.get('metadata')
    if not callable(lookup):
        raise ValueError('DressEquipment requires SEA metadata provider')
    inventory = {}
    for kind, key in (('weapon', 'weapon_list'), ('stigmata', 'stigmata_list')):
        for item in state.get(key, []):
            item_uid = item['unique_id']
            if item_uid in inventory or not item_uid:
                raise ValueError('duplicate or invalid equipment uid')
            inventory[item_uid] = (kind, item)
    avatar_meta = lookup('avatardata', avatar_id)
    level_meta = lookup('avatarleveldata', avatar.get('level', 0))
    if avatar_meta is None or level_meta is None:
        raise ValueError('missing avatar metadata')
    if uid and uid not in inventory:
        return [(40, b'\x08\x03')]
    if uid and any(a.get(field, 0) == uid and (a is not avatar or current_slot != slot)
                   for a in avatars for current_slot, field in SLOTS.items()):
        return [(40, b'\x08\x04')]
    total = 0
    for current_slot, field in SLOTS.items():
        current_uid = uid if current_slot == slot else avatar.get(field, 0)
        if not current_uid:
            continue
        if current_uid not in inventory:
            raise ValueError('equipped item is absent from inventory')
        kind, item = inventory[current_uid]
        item_meta = lookup('weapondata' if kind == 'weapon' else 'stigmatadata', item['id'])
        if item_meta is None:
            raise ValueError('missing equipment metadata')
        compatible = (kind == 'weapon' and item_meta['baseType'] in avatar_meta['weaponBaseTypeList']
                      if current_slot == 1 else
                      kind == 'stigmata' and item_meta['baseType'] == current_slot - 1)
        if not compatible:
            if current_slot == slot:
                return [(40, b'\x08\x05')]
            raise ValueError('existing item is incompatible')
        if not 1 <= item.get('level', 0) <= item_meta['maxLv']:
            raise ValueError('equipment level outside metadata range')
        if current_slot == slot and kind == 'stigmata' and not item.get('is_affix_identify', True):
            return [(40, b'\x08\x07')]
        total += item_meta['cost']
    if total > level_meta['cost']:
        return [(40, b'\x08\x06')]
    from copy import deepcopy
    preview = deepcopy(state)
    next(a for a in preview['avatar_list'] if a.get('avatar_id') == avatar_id)[SLOTS[slot]] = uid
    avatar_packet = _snapshot(preview)
    equipment_packet = equipment_snapshot(preview, b'', {})[0][1]
    state['avatar_list'] = preview['avatar_list']
    return [(25, avatar_packet), (27, equipment_packet), (40, b'\x08\x00')]


def exchange_weapons(state, raw, ctx):
    from copy import deepcopy
    from modules24.battle_stage import _uint
    def reply(code):
        return [(136, _uint(1, code))]
    if sorted((n,w) for n,w,_ in iter_fields(raw)) != [(1,0),(2,0)]:
        return reply(2)
    values = _request_scalars(raw)
    ids = values[1], values[2]
    work = deepcopy(state)
    owners = {a['avatar_id']:a for a in work['avatar_list'] if a.get('star',0)}
    if ids[0] == ids[1] or any(i not in owners for i in ids):
        return reply(2)
    weapons = [owners[i].get('weapon_unique_id',0) for i in ids]
    if not all(weapons) or weapons[0] == weapons[1]:
        return reply(3)
    # Validate both destinations with the ordinary dress rules on a private copy.
    for identity in ids:
        owners[identity]['weapon_unique_id'] = 0
    for identity, uid in zip(ids, reversed(weapons)):
        body = _uint(1,identity)+_uint(2,1)+_uint(3,uid)
        packets = dress_equipment(work,body,ctx)
        code = _request_scalars(dict(packets)[40])[1]
        if code:
            return reply(4 if code == 6 else 3)
    state['avatar_list'] = work['avatar_list']
    return [(n,b) for n,b in packets if n != 40] + reply(0)


def _sell(state, raw, ctx):
    from copy import deepcopy
    from decimal import Decimal
    from modules24 import business_clock24, island_data24
    from modules24.battle_stage import _uint
    def fail(code):
        return [(34, _uint(1,code))]
    outer = list(iter_fields(raw))
    if len(outer) != 1 or outer[0][:2] != (1,2):
        return fail(1)
    parts = list(iter_fields(outer[0][2]))
    if not 1 <= len(parts) <= 100:
        return fail(1)
    work = deepcopy(state)
    worn = {a.get(slot) for a in work['avatar_list'] for slot in SLOTS.values()}
    special = {i for ids in island_data24.GRAND_KEY_WEAPONS.values() for i in ids}
    seen, removed, total = set(), bytearray(), Decimal(0)
    for n,w,part in parts:
        if (n,w) != (1,2):
            return fail(1)
        desc = _request_scalars(part)
        kind, uid = desc.get(1), desc.get(2)
        if kind not in (3,4) or not uid or desc.get(3,1) != 1:
            return fail(1)
        if uid in seen:
            return fail(4)
        seen.add(uid)
        key, table = ('weapon_list','weapondata') if kind == 3 else ('stigmata_list','stigmatadata')
        item = next((r for r in work[key] if r['unique_id']==uid),None)
        if not item:
            return fail(2)
        if uid in worn or uid in protected_gear(work,kind):
            return fail(3)
        if item.get('is_protected'):
            return fail(5)
        if kind == 3 and item['id'] in special:
            return fail(10)
        # Keep legacy explicit equipment references protected too.
        if any(v.get('equipment_unique_id')==uid for v in
               work.get('dormitory',{}).get('facility_work',{}).values()):
            return fail(11)
        row = ctx['growth_catalog'][table][item['id']]
        if Decimal(row['sellPriceBase']) <= 0:
            return fail(9)
        total += Decimal(row['sellPriceBase']) + (item['level']-1)*Decimal(row['sellPriceAdd'])
        work[key].remove(item)
        if kind == 4:
            work.get('stigmata_affixes',{}).pop(str(uid),None)
        removed.extend(_msg(kind-2,varint(uid)))
    coins = int(total)
    if coins <= 0 or work['main']['scoin']+coins > business_clock24.SCOIN_LIMIT:
        return fail(9)
    work['main']['scoin'] += coins
    packets = [(28,bytes(removed))] + _growth_packets(work,(34,_uint(1,0)+_uint(2,coins)))
    state.update(work)
    return packets


def _synthesize(state, raw, ctx):
    from copy import deepcopy
    from modules24.battle_stage import _uint
    from modules24.economy_gacha import InventoryFull, _empty_reward
    def fail(code):
        return [(579,_uint(1,code))]
    rows = list(iter_fields(raw))
    if sorted((n,w) for n,w,_ in rows) != [(1,2),(2,2)]:
        return fail(2)
    parts = {n:_request_scalars(v) for n,_,v in rows}
    mat = parts.get(1,{})
    target = parts.get(2,{})
    mid = mat.get(1)
    recipe = ctx.get('equip_recipes',{}).get(mid)
    if not recipe:
        return fail(2)
    output, cost = int(recipe['Equipment']), int(recipe['cost'])
    cat = ctx['growth_catalog']
    kind = next((k for k,t in ((1,'materialdata'),(3,'weapondata'),(4,'stigmatadata')) if output in cat[t]),None)
    if not kind or cost <= 0 or target.get(1)!=kind or target.get(2)!=output:
        return fail(2)
    amount = mat.get(2, 0)
    count, extra = divmod(amount,cost)
    if extra or not 1 <= count <= 99 or target.get(3) != count:
        return fail(2)
    work = deepcopy(state)
    source = next((r for r in work['material_list'] if r['id']==mid),None)
    if not source or source['num'] < amount:
        return fail(2)
    source['num'] -= amount
    try:
        ctx['grant_reward_no_sync'](work,_empty_reward([(output,0,count)]))
    except InventoryFull:
        return fail(3)
    item = _uint(1,kind)+_uint(2,output)+_uint(3,count)
    # Field 2 is an EquipmentItemList (field 1), not an EquipmentItem.
    packets = _growth_packets(work,(579,_uint(1,0)+_msg(2,_msg(1,item))))
    state.update(work)
    return packets


def _transform(state, raw, ctx):
    from copy import deepcopy
    from modules24.battle_stage import _uint
    from modules24.economy_gacha import InventoryFull, _empty_reward
    def fail(code):
        return [(928,_uint(1,code))]
    req = _request_scalars(raw)
    identity, count = req.get(1), req.get(2,0)
    lookup = ctx['gacha_avatar_fragments']
    mid = identity
    if mid not in lookup or count <= 0:
        return fail(1)
    work = deepcopy(state)
    aid = int(lookup[mid]['avatarID'])
    avatar = next((r for r in work['avatar_list'] if r['avatar_id']==aid),None)
    if not avatar or avatar.get('star',0) < 5:
        return fail(2)
    if avatar.get('fragment',0)<count:
        return fail(3)
    row = ctx['gacha_fragment_rows'][mid]
    output, amount = int(row['returnMaterialID']), int(row['returnNum'])*count
    if not output or amount<=0:
        return fail(1)
    avatar['fragment'] -= count
    try:
        ctx['grant_reward_no_sync'](work,_empty_reward([(output,0,amount)]))
    except InventoryFull:
        return fail(4)
    packets = _growth_packets(work,(928,_uint(1,0)+_uint(2,output)+_uint(3,amount)))
    state.update(work)
    return packets


def register(registry, helpers):
    registry[33] = _sell
    registry[135] = exchange_weapons
    registry[578] = _synthesize
    registry[927] = _transform
    registry[74] = protect_equipment
    registry[332] = promote_stigmata_rune
    for cmd, handler in ((26, equipment_snapshot), (29, star_up), (31, equipment_power_up), (35, grow_avatar), (37, equipment_evo), (39, dress_equipment), (50, skill_up), (154, add_goodfeel), (179, disjoin_equipment), (191, identify_stigmata), (193, refine_stigmata), (195, select_stigmata_rune), (248, set_dress), (913, gal_trigger), (915, take_gal_trigger)):
        if cmd in registry:
            raise ValueError("duplicate command %s" % cmd)
        registry[cmd] = handler
