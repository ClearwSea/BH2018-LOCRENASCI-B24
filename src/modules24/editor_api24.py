"""Atomic SEA editor operations against a shared AccountState and native rows."""
from copy import deepcopy
from modules24.business_clock24 import clamp_scoin
from modules24.presets_gm import _available
from modules24.avatar_equip import SLOTS, _snapshot, equipment_snapshot
from proto24 import encode


def apply(account, catalog, operation, grant_reward=None, nonce=None, *, draft=False):
    """Commit one operation, returning JSON state and 11/25/27 packet tuples.

    Supported op: equipment_add(kind,id,level), equipment_edit(uid,id?,level?),
    equipment_delete(uid), equipment_equip(avatar_id,slot,uid),
    equipment_exchange(avatar_id,other_avatar_id,slot), resources(values),
    materials(values), materials_fill(values), grant_item(id,count,level),
    grant_set(avatar_id,quality). Grant operations use native grant_reward. Slots are 1 weapon, 2..4 stigmata.

    Draft callers own a disposable, in-memory candidate and validate the full
    save at publication. This mode avoids disk writes and game packets.
    """
    if not isinstance(operation, dict): raise ValueError('invalid operation')
    def rows(name, key):
        found = [r for r in catalog[name] if _available(r)]
        result = {int(r[key]): r for r in found}
        if len(found) != len(result): raise ValueError('duplicate metadata')
        return result
    op = operation.get('op')
    equipment_ops = ('equipment_add', 'equipment_edit', 'equipment_delete', 'equipment_equip', 'equipment_exchange')
    if draft and (account.path is not None or nonce is not None or op in ('grant_item', 'grant_set')):
        raise ValueError('invalid draft operation')
    validate_loadouts = not draft or op in equipment_ops
    if validate_loadouts:
        weapons, stigmata = rows('weapondata', 'ID'), rows('stigmatadata', 'ID')
    def uint(value, positive=False):
        if type(value) is not int or value < int(positive) or value > 0xffffffff:
            raise ValueError('invalid numeric value')
        return value
    with account.lock:
        state = account.data if draft else deepcopy(account.data)
        if nonce is not None and nonce in state.get('gm_nonces', []):
            raise ValueError('duplicate GM request')
        if validate_loadouts:
            inventory = {x['unique_id']: (kind, x) for kind, key in (('weapon','weapon_list'), ('stigmata','stigmata_list')) for x in state[key]}
            if len(inventory) != len(state['weapon_list']) + len(state['stigmata_list']) or 0 in inventory:
                raise ValueError('duplicate equipment uid')
        def avatar(aid):
            return next((x for x in state['avatar_list'] if x['avatar_id'] == aid and x.get('star',0)), None)
        if op == 'equipment_add':
            kind = operation.get('kind')
            if kind not in ('weapon', 'stigmata'): raise ValueError('invalid kind')
            identity = uint(operation.get('id'), True)
            meta = (weapons if kind == 'weapon' else stigmata).get(identity)
            if not meta: raise ValueError('unknown equipment')
            level = uint(operation.get('level', 1), True)
            if level > int(meta['maxLv']): raise ValueError('invalid level')
            if len(inventory) >= state['main']['equipment_size_limit']: raise ValueError('equipment capacity exceeded')
            uid = max([0] + list(inventory)) + 1
            exp = uint(operation.get('exp', 0))
            protected = operation.get('is_protected', False)
            if type(protected) is not bool: raise ValueError('invalid protection flag')
            state[kind + '_list'].append(dict(unique_id=uid, id=identity, level=level, exp=exp, is_protected=protected))
        elif op in ('equipment_edit', 'equipment_delete'):
            uid = uint(operation.get('uid'), True)
            if uid not in inventory: raise ValueError('unknown equipment uid')
            kind, item = inventory[uid]
            if op == 'equipment_delete':
                if item.get('is_protected', False) or any(a.get(field,0)==uid for a in state['avatar_list'] for field in SLOTS.values()): raise ValueError('equipment protected or equipped')
                state[kind + '_list'].remove(item)
                state.get('stigmata_affixes', {}).pop(str(uid), None)
            else:
                identity = uint(operation.get('id', item['id']), True)
                level = uint(operation.get('level', item['level']), True)
                exp = uint(operation.get('exp', item.get('exp', 0)))
                protected = operation.get('is_protected', item.get('is_protected', False))
                if type(protected) is not bool: raise ValueError('invalid protection flag')
                protection_only = (identity, level, exp) == (item['id'], item['level'], item.get('exp', 0))
                if protection_only:
                    item['is_protected'] = protected
                    if draft:
                        return {'state': state, 'packets': []}
                else:
                    meta = (weapons if kind == 'weapon' else stigmata).get(identity)
                    if not meta: raise ValueError('unknown equipment')
                    if level > int(meta['maxLv']): raise ValueError('invalid level')
                if identity != item['id'] and kind == 'stigmata':
                    state.get('stigmata_affixes', {}).pop(str(uid), None)
                    item['is_affix_identify'] = False
                item.update(id=identity, level=level, exp=exp, is_protected=protected)
        elif op in ('equipment_equip', 'equipment_exchange'):
            slot = uint(operation.get('slot'), True)
            if slot not in SLOTS: raise ValueError('invalid equipment slot')
            a = avatar(uint(operation.get('avatar_id'), True))
            if not a: raise ValueError('unknown avatar')
            field = SLOTS[slot]
            if op == 'equipment_exchange':
                b = avatar(uint(operation.get('other_avatar_id'), True))
                if not b or b is a: raise ValueError('invalid other avatar')
                a[field], b[field] = b.get(field,0), a.get(field,0)
            else:
                uid = uint(operation.get('uid'))
                if slot == 1 and not uid: raise ValueError('weapon required')
                if uid and uid not in inventory: raise ValueError('unknown equipment uid')
                a[field] = uid
        elif op in ('grant_item', 'grant_set'):
            if not callable(grant_reward): raise ValueError('native reward provider required')
            from modules24.economy_gacha import _empty_reward
            if op == 'grant_item':
                identity = uint(operation.get('id'), True)
                count = uint(operation.get('count', 1), True)
                level = uint(operation.get('level', 1), True)
                items = [(identity, level, count)]
            else:
                from modules24.presets_gm import SUPERIOR_LOADOUTS
                aid = uint(operation.get('avatar_id'), True)
                if aid not in SUPERIOR_LOADOUTS: raise ValueError('unknown recommendation')
                quality = operation.get('quality')
                if quality not in ('initial', 'max'): raise ValueError('invalid equipment quality')
                items = []
                for slot, terminal in enumerate(SUPERIOR_LOADOUTS[aid]):
                    table = weapons if slot == 0 else stigmata
                    if terminal not in table: raise ValueError('missing recommended equipment')
                    identity = terminal
                    if quality == 'initial':
                        seen = set()
                        while True:
                            if identity in seen: raise ValueError('equipment evolution cycle')
                            seen.add(identity)
                            parents = [i for i,row in table.items() if int(row.get('evoID') or 0) == identity]
                            if not parents: break
                            if len(parents) != 1: raise ValueError('ambiguous equipment evolution')
                            identity = parents[0]
                    items.append((identity, int(table[identity]['maxLv']) if quality == 'max' else 1, 1))
            grant_reward(state, _empty_reward(items))
        elif op == 'resources':
            values = operation.get('values')
            if not isinstance(values,dict) or not values or set(values) - {'scoin','hcoin','stamina','skill_point','mcoin','friends_point'}: raise ValueError('invalid resources')
            from modules24.business_clock24 import validate_editor_resources
            validate_editor_resources({k:uint(v) for k,v in values.items()})
            for key, value in values.items():
                value = uint(value)
                state['main'][key] = clamp_scoin(value) if key == 'scoin' else value
            if 'hcoin' in values:
                state['main']['pay_hcoin'] = 0
                state['main']['free_hcoin'] = values['hcoin']
            if 'stamina' in values:
                state.pop('stamina_next_at', None)
                state.pop('dorm_overflow_at', None)
                state['main']['stamina_recover_left_time'] = 0
        elif op in ('materials', 'materials_fill'):
            materials = rows('materialdata', 'ID')
            values = operation.get('values')
            if not isinstance(values,dict) or not values: raise ValueError('invalid materials')
            owned = {x['id']:x for x in state['material_list']}
            for raw_id, amount in values.items():
                identity = int(raw_id); uint(identity, True); uint(amount)
                if identity not in materials or amount > int(materials[identity]['quantityLimit']): raise ValueError('invalid material or quantity')
                if op == 'materials_fill': amount = max(amount, owned.get(identity, {}).get('num', 0))
                if identity not in owned:
                    owned[identity] = {'id':identity,'num':amount}; state['material_list'].append(owned[identity])
                else: owned[identity]['num'] = amount
        else: raise ValueError('unsupported editor operation')
        if not validate_loadouts:
            return {'state': state, 'packets': []}
        if op in equipment_ops:
            avatars, levels = rows('avatardata', 'avatarID'), rows('avatarleveldata', 'level')
            inventory = {x['unique_id']: (kind, x) for kind, key in (('weapon','weapon_list'), ('stigmata','stigmata_list')) for x in state[key]}
            used = set()
            for a in state['avatar_list']:
                meta = avatars.get(a['avatar_id']); level = levels.get(a['level'])
                if not meta or not level: raise ValueError('missing avatar metadata')
                cost = 0
                for slot, field in SLOTS.items():
                    uid = a.get(field,0)
                    if not uid: continue
                    if uid in used or uid not in inventory: raise ValueError('duplicate or missing equipped item')
                    used.add(uid); kind,item = inventory[uid]
                    data = (weapons if kind == 'weapon' else stigmata).get(item['id'])
                    if not data: raise ValueError('unknown equipped item')
                    valid = kind == 'weapon' and int(data['baseType']) in [int(x) for x in meta['weaponBaseTypeList'].split(',') if x] if slot == 1 else kind == 'stigmata' and int(data['baseType']) == slot-1
                    if not valid or not 1 <= item['level'] <= int(data['maxLv']): raise ValueError('incompatible equipped item')
                    if slot != 1 and not item.get('is_affix_identify', True): raise ValueError('unidentified stigmata')
                    cost += int(data['cost'])
                if cost > int(level['cost']): raise ValueError('equipment load exceeded')
        if draft:
            return {'state': state, 'packets': []}
        if nonce is not None:
            state.setdefault('gm_nonces', []).append(nonce)
        return commit(account, state)


def commit(account, state):
    # Called under the account lock after all operations succeeded.
    account._validate(state)
    packets = [(11, encode('GetMainDataRsp', {'retcode':0, **state['main'], 'is_all':True})), (25, _snapshot(state))] + equipment_snapshot(state,b'',{})
    if account.path is not None: account._save(state)
    account.data = state
    return {'state':deepcopy(state), 'packets':packets}
