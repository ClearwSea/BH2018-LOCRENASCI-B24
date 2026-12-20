"""Adapter for original six-page GM commands and the 2.4 live mailbox.

M integration: call configure(context), then invoke handle(mailbox, command,
original_execute) for each request. The callback is the bound original
Mailbox.execute. Returning None means the original should handle the request.
"""
import json

_PROTOTYPE = None


def configure(context):
    global _PROTOTYPE
    from java import jarray, jbyte
    stream = context.getAssets().open('prototype-data.json')
    buf = jarray(jbyte)(65536)
    data = bytearray()
    try:
        while True:
            count = stream.read(buf)
            if count < 0: break
            data.extend(bytes(buf)[:count])
    finally:
        stream.close()
    _PROTOTYPE = json.loads(data.decode('utf-8-sig'))
    _write_catalog(context)


def _write_catalog(context):
    import os
    from pathlib import Path
    import r15_entry
    from modules24.presets_gm import _available, SUPERIOR_LOADOUTS
    from editor_entry24 import deprecated_equipment, localized_text
    catalog = r15_entry.native_catalog(r15_entry._stage)
    text = localized_text(catalog)
    items = {}
    for table, kind in (('weapondata','武器'), ('stigmatadata','圣痕'), ('materialdata','材料'), ('avatarfragmentdata','碎片')):
        rows = [row for row in catalog[table] if _available(row)]
        parents = {int(row['evoID']):int(row['ID']) for row in rows if int(row.get('evoID') or 0)} if kind != '材料' else {}
        for row in rows:
            identity = int(row['ID']); root = identity; seen = set()
            while root in parents and root not in seen:
                seen.add(root); root = parents[root]
            deprecated = deprecated_equipment(row)
            native_name = row.get('name') or str(identity)
            name = native_name if deprecated else (text.get(row.get('displayTitle')) or native_name)
            if kind == '碎片' and not deprecated and not text.get(row.get('displayTitle')) and identity == 10511:
                name = (text.get('Avatar_Name_511') or '月下初拥') + '灵魂'
            if kind == '圣痕' and native_name[-3:] in ('(上)', '(中)', '(下)') and not name.endswith(native_name[-3:]):
                name += native_name[-3:]
            items[str(identity)] = {'id':identity,'name':name,
                'kind':kind,'available':not deprecated,'root':root,'baseType':int(row.get('baseType') or 0),
                'limit':int(row.get('quantityLimit') or 0), 'stars':int(row.get('rarity') or 0)}
    for avatar in catalog['avatardata']:
        if _available(avatar):
            fragment = str(avatar.get('avatarFragmentID') or '0')
            if fragment in items: items[fragment]['kind'] = '碎片'
            identity=int(avatar.get('avatarCardID') or 0)
            if identity: items[str(identity)]={'id':identity,'name':text.get(avatar.get('fullName')) or avatar.get('Comment') or str(identity),
                                               'kind':'角色','available':True,'root':identity}
    groups = {1:'琪亚娜',2:'芽衣',3:'布洛妮娅',4:'姬子',5:'德丽莎',6:'符华'}
    valkyries = []
    for avatar in catalog['avatardata']:
        if not _available(avatar): continue
        aid=int(avatar['avatarID'])
        if aid not in SUPERIOR_LOADOUTS: continue
        superior=list(SUPERIOR_LOADOUTS[aid])
        newbie=[items[str(identity)]['root'] for identity in superior]
        valkyries.append({'id':aid, 'name':text.get(avatar.get('fullName')) or avatar.get('Comment') or str(aid),
                           'group':groups.get(int(avatar['classID']),''),
                           'newbie_ids':newbie,'superior_ids':superior})
    payload = {'items':items, 'valkyries':valkyries, **_PROTOTYPE['shop']}
    files = Path(str(context.getFilesDir().getAbsolutePath()))
    directory = files / 'runtime'; directory.mkdir(parents=True, exist_ok=True)
    target = directory / 'gm-catalog.json'; temporary = directory / 'gm-catalog.json.tmp'
    temporary.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
    os.replace(temporary, target)


def _state(mailbox, shop_rows):
    if _PROTOTYPE is None: raise ValueError('GM 目录尚未准备')
    with mailbox.account.lock:
        main = mailbox.account.data['main']
        resources = {key:main[key] for key in ('hcoin','scoin','stamina')}
        goods = mailbox.context['shop_goods']
        shelves = {r['shop_id']:r for r in shop_rows}
        base_by_item = {r['id']:r.get('baseType') for r in _PROTOTYPE['catalog'] if r.get('gear')}
        groups = {}
        for slot in _PROTOTYPE['shop']['slots']:
            group = slot['group']; sid = slot['shop']
            if group in groups: continue
            choices = _PROTOTYPE['shop']['choices'].get(group,{})
            types = {base_by_item.get(choice['items'][0]) for choice in choices.values() if len(choice.get('items',[])) == 1}
            types.discard(None)
            groups[group] = (sid, next(iter(types)) if sid == 3 and len(types) == 1 else None)
        catalog_items = {}
        for table in ('shop_weapons','shop_stigmata','shop_materials','shop_fragments','shop_dresses'):
            catalog_items.update(mailbox.context.get(table, {}))
        slots, indices, choices24 = {}, {}, {}
        used = {}
        for group,(sid,base) in groups.items():
            shelf=shelves.get(sid,{})
            if sid == 3 and base is None: continue
            def valid(gid):
                row=goods.get(gid); item=int(row['ItemID']) if row else 0
                if sid != 3: return item in catalog_items
                meta=mailbox.context.get('shop_weapons',{}).get(item)
                return meta is not None and int(meta['baseType']) == base
            options = {}
            for gid in shelf.get('candidates',[]):
                if not valid(gid): continue
                item=int(goods[gid]['ItemID']); meta=catalog_items[item]
                options[str(gid)]={'title':meta.get('name') or str(item),'items':[item]}
            choices24[group]=options
            used[group]=[i for i,gid in enumerate(shelf.get('goods_ids',[])) if valid(gid)]
        # Both stigma groups use single B24 goods. Keep their slot indices disjoint.
        used['散件圣痕'] = used.get('散件圣痕', [])[6:]
        next_index = {}
        for slot in _PROTOTYPE['shop']['slots']:
            group=slot['group']; offsets=used.get(group,[]); n=next_index.get(group,0);next_index[group]=n+1
            if n >= len(offsets): continue
            index=offsets[n]; gid=shelves[slot['shop']]['goods_ids'][index]
            slots[slot['key']]=str(gid); indices[slot['key']]=index
        owned={str(row['id']):row['num'] for row in mailbox.account.data['material_list']}
        avatars={int(row['avatarID']):row for row in mailbox.catalog['avatardata']}
        for avatar in mailbox.account.data['avatar_list']:
            meta=avatars.get(avatar['avatar_id'])
            if meta: owned[str(meta.get('avatarFragmentID'))]=avatar.get('fragment',0)
        return {'resources':resources,'owned':owned,'slots':slots,'slot_indices':indices,'choices24':choices24,
                'presets':_PROTOTYPE['gmMaterialPacks'],'gameplay':_gameplay(mailbox)}


def _gameplay(mailbox):
    from copy import deepcopy
    import hashlib
    from modules24 import gm_config24, modes_social
    directory = mailbox.context.get('gm_config_dir')
    if directory is None: return {}
    result = gm_config24.describe(directory)
    state = deepcopy(mailbox.account.data)
    try:
        current = modes_social._exboss_state(state, mailbox.context)
        revision = hashlib.sha256(json.dumps(current, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        entered = bool(current['active'] or current['enter_times'] or current.get('last_end') or any(
            row['score'] or row['avatars'] or row['weapons'] or row['stigmata'] for row in current['bosses'].values()))
        result['current_exboss'] = {'available':True, 'begin':current['begin'], 'revision':revision,
            'bosses':current['roots'], 'entered':entered, 'active':bool(current['active']), 'settled':False}
    except ValueError:
        result['current_exboss'] = {'available':False}
    return result


def _wrapped(command, action, **fields):
    return {'nonce':command.get('nonce'), 'expires':command.get('expires'), 'action':action, **fields}


def handle(mailbox, command, original_execute):
    action = command.get('action')
    if action == 'state':
        reply = original_execute(_wrapped(command, 'shop_catalog'))
        reply.update(_state(mailbox, reply['result']))
        return reply
    if action in ('resources', 'grant', 'replenish'):
        if action == 'resources':
            op = {'op':'resources', 'values':{command.get('field'):command.get('value')}}
        elif action == 'grant':
            identity = command.get('item'); quantity = command.get('quantity')
            level = 1
            if command.get('maxed'):
                rows = mailbox.catalog['weapondata'] + mailbox.catalog['stigmatadata']
                from modules24.presets_gm import _available
                row = next((r for r in rows if _available(r) and int(r['ID']) == identity), None)
                if row is None: raise ValueError('装备不在 2.4 目录中')
                level = int(row['maxLv'])
            op = {'op':'grant_item','id':identity,'count':quantity,'level':level}
        else:
            if _PROTOTYPE is None: raise ValueError('GM 目录尚未准备')
            pack = next((p for p in _PROTOTYPE['gmMaterialPacks'] if p['id'] == command.get('group')), None)
            if pack is None: raise ValueError('材料包不存在')
            from modules24.presets_gm import _available
            limits={int(r['ID']):int(r['quantityLimit']) for r in mailbox.catalog['materialdata'] if _available(r)}
            values={str(r['id']):min(r['num'],limits[r['id']]) for r in pack['items'] if r['id'] in limits and limits[r['id']]>0}
            if not values: raise ValueError('此材料包在 2.4 中没有可用材料')
            op = {'op':'materials_fill','values':values}
        with mailbox.account.lock:
            before = {r['id']: r['num'] for r in mailbox.account.data['material_list']} if action == 'replenish' else {}
            reply = original_execute(_wrapped(command, 'editor', operation=op))
            if action == 'replenish':
                after = {r['id']: r['num'] for r in mailbox.account.data['material_list']}
                added = sum(max(0, after.get(int(i), 0) - before.get(int(i), 0)) for i in op['values'])
                reply.update(added_total=added, already_full=(added == 0))
        # Read-only calculation after the committed editor transaction.
        from modules24.economy_gacha import shop_catalog
        reply.update(_state(mailbox, shop_catalog(mailbox.account.data, mailbox.context)))
        return reply
    if action == 'replace':
        if _PROTOTYPE is None: raise ValueError('GM 目录尚未准备')
        from modules24.economy_gacha import shop_catalog
        slot = next((r for r in _PROTOTYPE['shop']['slots'] if r['key'] == command.get('slot')), None)
        if slot is None: raise ValueError('商店槽位不存在')
        with mailbox.account.lock:
            shelves=shop_catalog(mailbox.account.data,mailbox.context)
            snapshot=_state(mailbox,shelves)
            if snapshot['slots'].get(slot['key']) != command.get('expected'):
                raise ValueError('商店槽位已变化或暂不支持')
            target=str(command.get('target'))
            if target not in snapshot['choices24'].get(slot['group'],{}):
                raise ValueError('该商品在 2.4 商店不可用')
            index=snapshot['slot_indices'][slot['key']]
            current=int(snapshot['slots'][slot['key']])
        reply=original_execute(_wrapped(command,'shop_switch',shop_id=slot['shop'],slot=index,
                                        goods_id=int(target),expected=current))
        with mailbox.account.lock:
            reply.update(_state(mailbox,shop_catalog(mailbox.account.data,mailbox.context)))
        return reply
    if action == 'grant_template':
        from copy import deepcopy
        import time, uuid
        from server24 import AccountState
        from modules24 import editor_api24
        from modules24.presets_gm import _available
        nonce=command.get('nonce'); expires=command.get('expires'); items=command.get('items')
        if not isinstance(nonce,str) or str(uuid.UUID(nonce)) != nonce: raise ValueError('无效请求编号')
        if type(expires) is not int or expires < int(time.time()*1000): raise ValueError('请求已过期')
        if not isinstance(items,list) or len(items)!=4 or any(type(i) is not int or i<=0 for i in items):
            raise ValueError('装备套装无效')
        if type(command.get('maxed')) is not bool: raise ValueError('装备等级无效')
        tables=[mailbox.catalog['weapondata']]+[mailbox.catalog['stigmatadata']]*3
        operations=[]
        for index,identity in enumerate(items):
            matches=[r for r in tables[index] if _available(r) and int(r['ID'])==identity]
            if len(matches)!=1 or (index>0 and int(matches[0]['baseType'])!=index):
                raise ValueError('套装中的装备不在 2.4 对应槽位')
            level=int(matches[0]['maxLv']) if command['maxed'] else 1
            operations.append({'op':'grant_item','id':identity,'count':1,'level':level})
        account=mailbox.account
        with account.lock:
            if nonce in account.data.get('gm_nonces',[]): raise ValueError('请求已处理')
            from modules24.economy_gacha import _empty_reward
            candidate = deepcopy(account.data)
            batch = [(op['id'],op['level'],op['count']) for op in operations]
            mailbox.context['grant_reward'](candidate, _empty_reward(batch))
            candidate.setdefault('gm_nonces',[]).append(nonce)
            packets = editor_api24.commit(account, candidate)['packets']
        mailbox.push(packets)
        return {'nonce':nonce,'ok':True,'message':'已发放整套装备'}
    if action == 'gameplay':
        import time, uuid
        from modules24 import gm_config24, modes_social
        nonce=command.get('nonce'); expires=command.get('expires')
        if not isinstance(nonce,str) or str(uuid.UUID(nonce)) != nonce: raise ValueError('无效请求编号')
        if type(expires) is not int or expires < int(time.time()*1000): raise ValueError('请求已过期')
        account=mailbox.account
        with account.lock:
            if nonce in account.data.get('gm_nonces',[]): raise ValueError('请求已处理')
            directory=mailbox.context['gm_config_dir']; settings=gm_config24.describe(directory)
            option=command.get('option')
            if option == 'temperature':
                active=account.data.get('endless_runtime',{})
                if active.get('begin') == modes_social._endless_period(mailbox.context)[0] and active.get('active'):
                    raise ValueError('深渊战斗中无法修改温度')
                settings['abyss_temperature']=command.get('value')
            elif option == 'abyss_mode':
                active=account.data.get('endless_runtime',{})
                if active.get('begin')==modes_social._endless_period(mailbox.context)[0] and active.get('active'):
                    raise ValueError('请先结束深渊战斗')
                settings['abyss_mode']=command.get('value')
            elif option == 'bosses': settings['next_bosses']=command.get('value')
            else: raise ValueError('不支持的玩法设置')
            gm_config24.save(directory, {k:settings[k] for k in ('abyss_temperature','next_bosses','abyss_mode')}, command.get('effective_begin'), nonce=nonce)
            from modules24.economy_gacha import shop_catalog
            reply={'nonce':nonce,'ok':True,'message':'已完成', **_state(mailbox,shop_catalog(account.data,mailbox.context))}
            # Interaction policy changes never change inventory balances.
            return reply
    if action == 'exboss_current':
        from copy import deepcopy
        import os, tempfile, time, uuid
        from modules24 import gm_config24, modes_social
        from modules24.economy_gacha import shop_catalog
        nonce=command.get('nonce'); expires=command.get('expires')
        if not isinstance(nonce,str) or str(uuid.UUID(nonce)) != nonce: raise ValueError('无效请求编号')
        if type(expires) is not int or expires < int(time.time()*1000): raise ValueError('请求已过期')
        account=mailbox.account
        with account.lock:
            if nonce in account.data.get('gm_nonces',[]): raise ValueError('请求已处理')
            view=_gameplay(mailbox)['current_exboss']
            if not view.get('available') or command.get('begin') != view['begin'] or command.get('revision') != view['revision']:
                raise ValueError('战场状态已变化，请重新读取')
            operation=command.get('operation')
            if operation == 'replace' and view['entered']: raise ValueError('已有战斗记录，请先重置')
            if operation not in ('replace','reset'): raise ValueError('无效操作')
            candidate=deepcopy(account.data); current=modes_social._exboss_state(candidate,mailbox.context)
            roots=gm_config24._bosses(command.get('bosses')) if operation == 'replace' else current['roots']
            if any(root not in mailbox.context['exboss_monsters'] for root in roots): raise ValueError('Boss 不在原生表中')
            if operation == 'reset':
                if account.path is None: raise ValueError('无法备份临时存档')
                backup_dir=account.path.parent / 'gm-backups'; backup_dir.mkdir(parents=True,exist_ok=True)
                with tempfile.NamedTemporaryFile(mode='wb',prefix='exboss-',suffix='.json',dir=backup_dir,delete=False) as stream:
                    stream.write(account.path.read_bytes()); stream.flush(); os.fsync(stream.fileno())
            current.update(roots=list(roots), bosses={str(root):{'boss_id':root,'score':0,'avatars':[],
                'weapons':[],'stigmata':[]} for root in roots}, active=None, enter_times=0, score_rewards=[])
            current.pop('last_end', None)
            candidate.setdefault('gm_nonces',[]).append(nonce)
            account._validate(candidate)
            if account.path is not None: account._save(candidate)
            account.data=candidate
            return {'nonce':nonce,'ok':True,'message':'已完成', **_state(mailbox,shop_catalog(account.data,mailbox.context))}
    if action in ('battle_open', 'battle_set', 'battle_reset', 'battle_fill_sp', 'battle_state', 'battle_status'):
        from modules24.battle_lab24 import gm
        return gm(mailbox, command)
    return None


def load(context):
    import r15_entry
    r15_entry.prepare(context)
    from modules24 import gm_config24
    return json.dumps(gm_config24.describe(r15_entry._files / 'save'), ensure_ascii=False)


def save(context, value, effective_begin):
    import r15_entry
    r15_entry.prepare(context)
    from modules24 import gm_config24, modes_social
    from server24 import AccountState
    directory=r15_entry._files / 'save'; values=json.loads(value)
    path=directory / 'account.json'
    if path.exists():
        account=AccountState(path)
        current=account.data.get('endless_runtime',{})
        if current.get('begin') == modes_social._endless_period({})[0] and current.get('active') and any(
                k in values and values[k] != gm_config24.read(directory)[k]
                for k in ('abyss_temperature','abyss_mode')):
            raise ValueError('深渊战斗中无法修改配置')
    return json.dumps(gm_config24.save(directory, values, effective_begin), ensure_ascii=False)
