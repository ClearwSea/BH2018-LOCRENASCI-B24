"""SEA donor-backed linear stage missions and reward provider."""
import hashlib
from functools import partial
from pathlib import Path
from modules24 import business_clock24
from modules24.presets_gm import read_native_catalog, _available
from proto24 import encode, iter_fields, varint

DONOR_SHA = '41b0dfa3ed7ffb07cee808acab3691c7ada5f28361023b0c88f3b2aa2a2af042'
GROWTH_EVENTS = {'avatar_level':38006, 'stigmata_power_up':38008, 'weapon_power_up':38012,
                 'scoin_exchange':38060}

def _growth_day(state, today=None):
    today = business_clock24.today({'mission_today': today}, 'mission_today')
    runtime = state.setdefault('mission_growth_runtime', {})
    date = business_clock24.retained_date(runtime.get('day'), today,
                                        legacy=not runtime.get('business_clock'))
    if date == today:
        runtime['business_clock'] = True
    day = date.isoformat()
    if runtime.get('day') != day:
        runtime.update(day=day, events={})
        state['mission_list'][:] = [r for r in state['mission_list'] if r['mission_id'] not in GROWTH_EVENTS.values()]
    return runtime

def record_growth_event(state, kind, today=None):
    """Record a successful gameplay transaction on its uncommitted state."""
    if kind not in GROWTH_EVENTS: raise ValueError('unknown growth event')
    events = _growth_day(state, today)['events']
    events[kind] = min(1, events.get(kind, 0) + 1)

def sync_completed_story_missions(state, catalog):
    """Close eligible completed-stage missions without granting their rewards."""
    catalog['sync_completed_story_missions'](state)

def single_displayable_price(row):
    # The SEA shop card displays one price. Do not offer a row which would
    # silently charge another currency or material in addition to that price.
    scalar = [int(row[k]) for k in ('SCoinCost', 'HCoinCost', 'MCoinCost')]
    items = [(int(row[f'CostItemId{i}']), int(row[f'CostItemNum{i}'])) for i in range(1, 6)]
    return (all(v >= 0 for v in scalar) and
            all((ident > 0 and count > 0) or (ident == 0 and count == 0) for ident, count in items) and
            sum(v > 0 for v in scalar) + sum(ident > 0 for ident, _ in items) == 1)

def _u(tag, value): return varint(tag << 3) + varint(value)
def _msg(tag, value): return varint(tag << 3 | 2) + varint(len(value)) + value

def split_inventory_reward(state, reward, ctx):
    """Reserve available space once, including repeated entries in the same reward."""
    materials = ctx.get('shop_materials', {})
    balances = {}
    slots = max(0, state['main'].get('equipment_size_limit', 0)
                - len(state.get('weapon_list', ())) - len(state.get('stigmata_list', ())))
    items, deferred = [], []
    stars = {a['avatar_id']: a.get('star', 0) for a in state.get('avatar_list', ())}
    for identity, level, count in reward.get('items', ()):
        if type(count) is not int or count <= 0:
            raise ValueError('invalid reward item count')
        deliver = count
        if identity in ctx.get('gacha_avatar_cards', {}):
            meta = ctx['gacha_avatar_cards'][identity]
            aid = int(meta['avatarID'])
            if not stars.get(aid) and slots:
                items.append((identity, level, 1))
                stars[aid] = int(meta['unlockStar'])
                slots -= 1
                count -= 1
            if not count:
                continue
            if not stars.get(aid):
                deferred.append([identity, level, count])
                continue
            # Reserve the same fragment balance for loose fragments and duplicate cards.
            split = int(ctx['gacha_avatar_stars'][aid, stars[aid]]['recountFragment'])
            if split <= 0:
                raise ValueError('invalid duplicate card conversion')
            frag = int(meta['avatarFragmentID'])
            if frag not in balances:
                balances[frag] = next((a.get('fragment', 0) for a in state['avatar_list']
                                       if a['avatar_id'] == aid), 0)
            room = max(0, int(ctx['gacha_fragment_rows'][frag]['quantityLimit']) - balances[frag])
            deliver = min(count, room // split)
            items.extend((identity, level, 1) for _ in range(deliver))
            balances[frag] += deliver * split
            if deliver < count:
                deferred.append([identity, level, count - deliver])
            continue
        if identity in materials:
            if identity not in balances:
                balances[identity] = next((row['num'] for row in state['material_list']
                                           if row['id'] == identity), 0)
            space = int(materials[identity]['quantityLimit']) - balances[identity]
            deliver = min(count, max(0, space))
            balances[identity] += deliver
        elif identity in ctx.get('gacha_avatar_fragments', {}):
            aid = int(ctx['gacha_avatar_fragments'][identity]['avatarID'])
            if identity not in balances:
                balances[identity] = next((a.get('fragment', 0) for a in state['avatar_list']
                                           if a['avatar_id'] == aid), 0)
            space = int(ctx['gacha_fragment_rows'][identity]['quantityLimit']) - balances[identity]
            deliver = min(count, max(0, space))
            balances[identity] += deliver
        elif identity in ctx.get('shop_weapons', {}) or identity in ctx.get('shop_stigmata', {}):
            deliver = min(count, slots)
            slots -= deliver
        if deliver:
            items.append((identity, level, deliver))
        if count > deliver:
            deferred.append([identity, level, count - deliver])
    gold = reward.get('scoin', 0)
    excess = max(0, gold - (business_clock24.SCOIN_LIMIT - state['main'].get('scoin', 0)))
    return {**reward, 'items': items, 'scoin': gold - excess}, deferred, excess


def defer_inventory(state, deferred, excess=0):
    # Keep the original save key so existing sign-in balances remain payable.
    if deferred or excess:
        pending = state.setdefault('signin_pending', {'items': [], 'scoin': 0})
        pending['scoin'] += excess
        for identity, level, count in deferred:
            for entry in pending['items']:
                if entry[:2] == [identity, level]:
                    entry[2] += count
                    break
            else:
                pending['items'].append([identity, level, count])


def load(path):
    with Path(path).open('rb') as f:
        if hashlib.file_digest(f, 'sha256').hexdigest() != DONOR_SHA:
            raise ValueError('unexpected 2.4 donor APK')
    names = ('missiondata', 'linearmissiondata', 'rewarddata', 'stigmatadata',
             'weapondata', 'materialdata', 'playerleveldata', 'dutydailydata', 'dutyweeklydata',
             'shopgoodsdata', 'avatardata', 'avatarstardata', 'avatarfragmentdata', 'dressdata', 'signinrewarddata',
             'exbossconfig', 'exbossmonsterdata', 'exbossscorereward',
             'newbieguideloginreward', 'newbieguidelevelreward', 'openworldcycledata', 'openworldstorydata',
             'endlessgroup', 'endlessplayergroup', 'dormitoryfurnituredata', 'traininglevelachieve',
             'materialusedata', 'stagerevivecostdata', 'cabinleveldata', 'cabinextendgradedata', 'cabintechtreedata', 'cabinpowercostdata',
             'equipfragdata', 'avatarrewardgroup', 'avatarachieve', 'dormitoryinteractevent',
             'dormitorytalkevent', 'dormitoryeventweight', 'stageresetcostdata',
             'venturecabinbasedata','cabindispatchventuredata','avatarsampledata','affix_titlelevel',
             'affixtitle','wishingwellset','medaldata','framedata','randomhappeningdata','randomplotdata',
             'actchallengedata','activitychallengedata','challengemissionstepdata',
             'extrastoryachieve','extrastoryachievegroup','weekdayactivity',
             'minutechallengedata','constvaluesclient',
             'endlessitem','endlessplayerbasereward','endlessdrop',
             'openworldquestdata','openworldquestslot','openworldquestlevel','openworldarea',
             'openworldeventdata','openworldbossdata','openworldbossleveldata','openworldcookdata',
             'openworldchapter','servantleveldata','servantskilldata','openworldoverviewdata','openworldjudge')
    raw = read_native_catalog(path, names)
    def index(name, key):
        return {int(row[key]): row for row in raw[name] if _available(row)}
    missions, linear = index('missiondata', 'id'), index('linearmissiondata', 'MissionID')
    rewards = index('rewarddata', 'RewardID')
    # The SEA linear chain points to these two retained regional rows.
    for identity in (17001,17002):
        rows = [row for row in raw['missiondata'] if int(row['id']) == identity and
                _available({**row, 'EffectRegionList':'all'})]
        if len(rows) != 1: raise ValueError('missing level mission prerequisite')
        missions[identity] = rows[0]
    # SEA package contains this story reward only for cn/cnbeta/jp.  The
    # offline story chain uses that exact native row as a documented local
    # compatibility mapping; no other regional rewards are enabled here.
    if 10005 in missions and 10005 not in rewards:
        candidates = [row for row in raw['rewarddata'] if row['RewardID'] == '10005'
                      and _available({**row, 'EffectRegionList': 'all'})]
        if len(candidates) != 1:
            raise ValueError('missing or ambiguous local story reward 10005')
        rewards[10005] = candidates[0]
    # SEA's own April/June sign-in rows reference these exact reward rows.
    # The donor's currency-item rewards 1405/1406 are labeled CN/JP only.
    for identity in (1405, 1406):
        if identity in rewards:
            continue
        candidates = [row for row in raw['rewarddata'] if int(row['RewardID']) == identity
                      and _available({**row, 'EffectRegionList': 'all'})]
        if len(candidates) != 1:
            raise ValueError(f'missing or ambiguous sign-in reward {identity}')
        rewards[identity] = candidates[0]
    materials, weapons = index('materialdata', 'ID'), index('weapondata', 'ID')
    furniture = index('dormitoryfurnituredata', 'FurnitureID')
    stigmata, levels = index('stigmatadata', 'ID'), index('playerleveldata', 'level')
    if not levels: raise ValueError('empty player levels')
    scalar = ('exp', 'scoin', 'hcoin', 'stamina', 'skill_point', 'friends_point', 'duty_point')
    columns = ('RewardExp', 'RewardSCoin', 'RewardHCoin', 'RewardStamina',
               'RewardSkillPoint', 'RewardFriendPoint', 'RewardDutyPoint')
    def reward(identity):
        row = rewards[identity]
        result = {key:int(row[col]) for key,col in zip(scalar,columns)}
        result['items'] = [(int(row[f'RewardItem{i}ID']), int(row[f'RewardItem{i}Level']),
                            int(row[f'RewardItem{i}Num'])) for i in range(1,6)
                           if int(row[f'RewardItem{i}ID'])]
        return result
    # 13004 has a specific successful supply producer below; do not infer other
    # finishWay=14 missions from this event.
    standalone = set(GROWTH_EVENTS.values()) | {91004,91005,91006,91007}
    # SetupTrainView dereferences the mission for every native achievement row.
    # Keep the exact table-backed missions even before their stages are cleared.
    training_ids = {int(row['MissionID']) for row in raw['traininglevelachieve'] if _available(row)}
    for mid in training_ids:
        row = missions.get(mid)
        if row is None or int(row['finishWay']) != 5 or int(row['rewardId']) not in rewards:
            raise ValueError(f'invalid training achievement mission {mid}')
    standalone |= training_ids
    supported = {mid: row for mid,row in missions.items() if (mid in linear or mid in standalone) and
                 (int(row['finishWay']) == 180 or (mid == 13004 and int(row['finishWay']) == 14) or
                  (mid in (13033,13034,13035,13036) and int(row['finishWay']) == 24) or
                  (mid in (17001,17002,17003,17004,17005,17007,17008,17009) and int(row['finishWay']) == 171) or
                  mid in standalone) and int(row['rewardId']) in rewards and
                 row.get('IsDelete', '0') == '0'}
    mission_rewards = {mid: reward(int(row['rewardId'])) for mid,row in supported.items()}
    from modules24 import minute_training
    minute = minute_training.load(raw, missions, rewards)
    for mid in minute['tasks']:
        mission_rewards[mid] = reward(int(missions[mid]['rewardId']))
    duty_rewards = {}
    for kind, name in ((1, 'dutydailydata'), (2, 'dutyweeklydata')):
        for identity, row in index(name, 'dutyId').items():
            rid = int(row['rewardId'])
            if rid in rewards:
                duty_rewards[kind, identity] = {'need_duty':int(row['needDuty']), 'reward':reward(rid)}

    def eligible(state, identity):
        if identity in minute['tasks']:
            return minute_training.eligible(state, minute, identity)
        row = supported.get(identity)
        if row is None: return False
        if identity == 13004:
            return state.get('gacha_runtime', {}).get('mission_13004_progress', 0) >= int(row['totalProgress'])
        if identity in (13033,13034,13035,13036):
            avatar = next((a for a in state.get('avatar_list', []) if a['avatar_id'] == int(row['finishParaInt'])), None)
            return bool(avatar and avatar.get('star',0) >= (1 if int(row['totalProgress']) == 2 else 3))
        if int(row['finishWay']) == 171:
            return state['main']['level'] >= int(row['totalProgress'])
        if identity in GROWTH_EVENTS.values():
            kind = next(k for k,v in GROWTH_EVENTS.items() if v == identity)
            return bool(state.get('mission_growth_runtime', {}).get('events', {}).get(kind, 0))
        if identity in (91004,91005,91006,91007):
            targets = {int(x) for x in row['finishParaStr'].split(',') if x}
            if identity in (91004,91005):
                avatar = next((a for a in state['avatar_list'] if a['avatar_id'] == int(row['finishParaInt']) and a.get('star',0)), None)
                if not avatar: return False
                uids = {avatar.get('weapon_unique_id',0)} | {avatar.get('stigmata_unique_id_'+str(i),0) for i in (1,2,3)}
                items = [item for field in ('weapon_list','stigmata_list') for item in state[field] if item['unique_id'] in uids]
            else:
                items = [item for field in ('weapon_list','stigmata_list') for item in state[field]
                         if item.get('level',0) >= int(row['finishParaInt'])]
            found = set()
            for item in items:
                meta = weapons.get(item['id']) or stigmata.get(item['id'])
                if meta:
                    main_id = int(meta.get('weaponMainID', meta.get('stigmataMainID',0)))
                    if main_id in targets: found.add(main_id)
            return len(found) >= int(row['totalProgress'])
        stage_id = int(row['finishParaInt'])
        if not any(stage.get('id') == stage_id and stage.get('is_done')
                   for stage in state['stage_list']): return False
        # Preserve the previously audited first-mission settlement requirement.
        if identity == 10001:
            for receipt in state.get('stage_runtime', {}).get('settlements', []):
                try:
                    fields = {n:v for n,w,v in iter_fields(bytes.fromhex(receipt['response'])) if w == 0}
                except (KeyError, ValueError, TypeError):
                    raise ValueError('invalid stage receipt')
                if fields.get(1) == 0 and fields.get(2) == 10101 and fields.get(8) == 1:
                    return True
            return False
        return True

    def synchronize(state, today=None):
        _growth_day(state, today)
        existing = {row['mission_id']:row for row in state['mission_list']}
        if len(existing) != len(state['mission_list']): raise ValueError('duplicate mission')
        for identity, config in supported.items():
            if identity not in existing:
                linear_row = linear.get(identity, {})
                previous = int(linear_row.get('PreMissionId') or 0)
                if state['main']['level'] < int(linear_row.get('MinLevel') or 0): continue
                if previous and existing.get(previous, {}).get('status') != 5: continue
                existing[identity] = {'mission_id':identity, 'status':2, 'progress':0}
                state['mission_list'].append(existing[identity])
            row = existing[identity]
            if row.get('status') != 5 and eligible(state, identity):
                row.update(status=3, progress=max(1, int(config['totalProgress'])))
        minute_training.synchronize(state, minute, existing)

    def sync_story(state):
        existing = {row['mission_id']: row for row in state['mission_list']}
        if len(existing) != len(state['mission_list']): raise ValueError('duplicate mission')
        done = {row['id'] for row in state['stage_list'] if row.get('is_done')}
        while True:
            changed = False
            for identity, config in supported.items():
                way = int(config['finishWay'])
                if way == 180:
                    if int(config['finishParaInt']) not in done: continue
                elif way in (171,24):
                    if not eligible(state, identity): continue
                else: continue
                previous = int(linear[identity]['PreMissionId'] or 0)
                if state['main']['level'] < int(linear[identity]['MinLevel'] or 0): continue
                if previous and existing.get(previous, {}).get('status') != 5: continue
                row = existing.get(identity)
                if row is None:
                    row = {'mission_id': identity}
                    existing[identity] = row
                    state['mission_list'].append(row)
                if row.get('status') != 5:
                    row.update(status=5, progress=max(1, int(config['totalProgress'])))
                    changed = True
            if not changed: break
        synchronize(state)

    def grant(state, configured, *, synchronize=True):
        from modules24.economy_gacha import InventoryFull
        main = state['main']
        previous_level = main['level']
        level, exp = main['level'], main.get('exp', 0) + configured['exp']
        if level not in levels: raise ValueError('invalid player level')
        credited_scoin = business_clock24.credit_scoin(main, configured['scoin'])
        while level < max(levels) and exp >= int(levels[level]['exp']):
            need = int(levels[level]['exp'])
            if need <= 0 or level + 1 not in levels: raise ValueError('invalid player experience table')
            exp -= need; level += 1
            business_clock24.credit_scoin(main, int(levels[level]['scBonus']))
            main['stamina'] += int(levels[level]['staminaBonus'])
        if level == max(levels): exp = min(exp, int(levels[level]['exp']))
        main.update(level=level, exp=exp)
        if level != previous_level:
            from server24 import ensure_equipment_capacity
            ensure_equipment_capacity(state)
        for key in ('hcoin', 'stamina', 'skill_point', 'friends_point'):
            main[key] = main.get(key, 0) + configured[key]
        main['free_hcoin'] = main.get('free_hcoin', 0) + configured['hcoin']
        delivered = {**configured, 'scoin': credited_scoin}
        wire = b''.join(_u(i, delivered[key]) for i,key in enumerate(scalar[:6], 1))
        avatar_changed = False
        new_medals = []
        new_furniture = set()
        for identity, item_level, count in configured['items']:
            split = 0
            matches = [name for name, table in (('material_list',materials), ('weapon_list',weapons), ('stigmata_list',stigmata)) if identity in table]
            if identity in fragment_avatars: matches.append('avatar_fragment')
            if identity in cards: matches.append('avatar_card')
            if identity in dresses: matches.append('dress')
            if identity in furniture: matches.append('furniture')
            if identity in local['medaldata']: matches.append('medal')
            if len(matches) != 1 or count < 1: raise ValueError('unsupported or ambiguous reward item')
            target = matches[0]
            if target == 'medal':
                medal = local['medaldata'][identity]
                duration = int(medal['during'])
                if count!=1:
                    raise ValueError('invalid medal quantity')
                if medal['timeType']=='1' and duration==0:
                    expires = 0
                elif medal['timeType']=='2' and duration>0 and 'medal_now' in configured:
                    expires = configured['medal_now']+duration*60
                    if not 0<expires<=0xffffffff:
                        raise ValueError('invalid medal expiration')
                else:
                    raise ValueError('unsupported medal duration')
                owned = state.setdefault('medal_list',[])
                previous = next((m for m in owned if m['id']==identity),None)
                if previous is None:
                    owned.append({'id':identity,'end_time':expires})
                    new_medals.append(_u(1,identity)+_u(2,expires))
                elif previous.get('end_time') and (not expires or expires>previous['end_time']):
                    previous['end_time'] = expires
                    new_medals.append(_u(1,identity)+_u(2,expires))
            elif target in ('avatar_fragment', 'avatar_card'):
                from modules24.economy_gacha import _grant_avatar_item
                if target == 'avatar_card' and count != 1:
                    raise ValueError('unsupported avatar card quantity')
                split = _grant_avatar_item(state, (identity, item_level, count),
                                   {'gacha_avatar_fragments': fragment_avatars, 'gacha_fragment_rows': fragments,
                                    'gacha_avatar_cards': cards, 'gacha_avatar_stars': stars})
                avatar_changed = True
            elif target == 'dress':
                if count != 1: raise ValueError('invalid dress quantity')
                targets = {int(x) for x in dresses[identity]['avatarIDList'].split(',') if x and x != '0'}
                if not targets: raise ValueError('dress has no compatible avatar')
                avatars_by_id = {a['avatar_id']:a for a in state['avatar_list']}
                if any(identity in avatars_by_id.get(aid, {}).get('dress_list', []) for aid in targets):
                    raise ValueError('dress already owned')
                for aid in targets:
                    avatar = avatars_by_id.get(aid)
                    if avatar is None:
                        avatar = {'avatar_id':aid,'star':0,'level':1,'exp':0,'fragment':0,
                                  'touch_goodfeel':0,'stage_goodfeel':0}
                        state['avatar_list'].append(avatar)
                    avatar.setdefault('dress_list', []).append(identity)
                avatar_changed = True
            elif target == 'furniture':
                depot = state.setdefault('dormitory', {}).setdefault('depot', {})
                key = str(identity)
                current = depot.get(key, 0)
                if type(current) is not int or current < 0 or current + count > 0xffffffff:
                    raise ValueError('invalid furniture quantity')
                limit = int(furniture[identity].get('KeepLimit') or 0)
                if limit and current + count > limit:
                    raise InventoryFull('furniture limit exceeded')
                depot[key] = current + count
                new_furniture.add(identity)
                dorm = state['dormitory']
                for field in ('furniture_id_list', 'has_unlock_furniture_id_list'):
                    ids = dorm.setdefault(field, [])
                    if identity not in ids: ids.append(identity)
            elif target == 'material_list':
                existing = [x for x in state[target] if x['id'] == identity]
                if len(existing) > 1: raise ValueError('duplicate material')
                item = existing[0] if existing else {'id':identity, 'num':0}
                item['num'] += count
                if item['num'] > int(materials[identity]['quantityLimit']): raise InventoryFull('material limit exceeded')
                if not existing: state[target].append(item)
            else:
                if len(state['weapon_list']) + len(state['stigmata_list']) + count > main['equipment_size_limit']:
                    raise InventoryFull('equipment capacity exceeded')
                table = weapons if target == 'weapon_list' else stigmata
                item_level = item_level or 1
                if item_level > int(table[identity]['maxLv']): raise ValueError('invalid equipment level')
                used = {x['unique_id'] for key in ('weapon_list','stigmata_list') for x in state[key]}
                uid = max(used, default=0) + 1
                if uid + count > 2**32: raise ValueError('equipment uid exhausted')
                state[target].extend({'unique_id':uid+i,'id':identity,'level':item_level,'exp':0} for i in range(count))
            wire += _msg(7, encode('RewardItemData', {'id':identity,'level':item_level,'num':count,
                                                     'split_fragment_num':split}))
        if not synchronize:
            return wire, []
        from modules24.native_metadata import stage_sync
        sync = [pair for pair in stage_sync(state) if pair[0] in (11,27)]
        if new_furniture:
            from modules24.dormitory24 import _sync_furniture
            sync.extend(_sync_furniture(state, new_furniture))
        if new_medals:
            sync.append((550,encode('GetMedalDataRsp',dict(retcode=0,medal_list=new_medals,is_all=False))))
        if avatar_changed:
            from modules24.avatar_equip import _snapshot
            sync.insert(0, (25, _snapshot(state)))
        return wire, sync
    goods = index('shopgoodsdata', 'ID')
    pools = {rarity: [(identity, 1, 1) for table in (weapons, stigmata)
                      for identity,row in table.items()
                      if int(row['rarity']) == rarity and row.get('IsDelete', '0') == '0'
                      and '废弃' not in row.get('name','')]
             for rarity in (2, 3, 4)}
    avatars = index('avatardata', 'avatarID')
    fragments = index('avatarfragmentdata', 'ID')
    dresses = index('dressdata', 'dressID')
    stars = {(int(row['avatarID']), int(row['star'])): row for row in raw['avatarstardata'] if _available(row)}
    cards = {}
    fragment_avatars = {}
    for aid, meta in avatars.items():
        card, frag = int(meta['avatarCardID']), int(meta['avatarFragmentID'])
        if card and frag in fragments and int(meta['initialWeapon']) in weapons and int(meta['unlockStar']) > 0:
            if card in cards or frag in fragment_avatars: raise ValueError('ambiguous avatar item mapping')
            cards[card] = meta
            fragment_avatars[frag] = meta
    from modules24 import shop24
    original_goods = goods
    goods = {identity: row for identity,row in goods.items()
             if sum(int(row['ItemID']) in table for table in (materials, weapons, stigmata, fragment_avatars, cards, dresses)) == 1
             and int(row['ItemNum']) > 0 and single_displayable_price(row)}
    legacy_shop_ids = {
        sid: {gid: int(goods[gid]['ItemID']) for gid in sorted(goods)
              if int(goods[gid]['ItemID']) in table}
        for sid, table in ((3, weapons), (4, stigmata), (6, {**weapons, **stigmata}))}
    goods = shop24.prepare(original_goods, materials, weapons, stigmata, fragment_avatars, dresses)
    signin = {}
    for row in raw['signinrewarddata']:
        if _available(row):
            key = (int(row['Month']), int(row['day']))
            rid = int(row['rewardItemID'])
            if key in signin: raise ValueError('duplicate sign-in configuration')
            signin[key] = (rid, reward(rid) if rid in rewards else None)
    boss_configs = index('exbossconfig', 'ID')
    boss_monsters = index('exbossmonsterdata', 'BossId')
    boss_rewards = []
    for row in raw['exbossscorereward']:
        if _available(row) and int(row['ScheduleId']) == 0:
            rid = int(row['RewardId'])
            boss_rewards.append({'id': int(row['ID']), 'config': int(row['ConfigId']),
                                 'score': int(row['Score']), 'reward': reward(rid) if rid in rewards else None})
    newbie = {}
    for name, key, kind in (('newbieguideloginreward', 'LoginDay', 'day'),
                            ('newbieguidelevelreward', 'UnlockLevel', 'level')):
        for row in raw[name]:
            if _available(row):
                rid = int(row['RewardID'])
                identity = int(row[key])
                if (kind, identity) in newbie: raise ValueError('duplicate newbie reward')
                newbie[kind, identity] = reward(rid) if rid in rewards else None
    openworld_cycles = index('openworldcycledata', 'cycle')
    openworld_stories = index('openworldstorydata', 'StoryID')
    openworld_rewards = {}
    for identity, row in openworld_stories.items():
        rid = int(row['HuntRewardItem'])
        openworld_rewards[identity] = reward(rid) if rid in rewards else None
    endless_groups = index('endlessgroup', 'groupLevel')
    endless_player_groups = index('endlessplayergroup', 'playerGroup')
    roll_tasks = {}
    for row in raw.get('avatarachieve', ()):
        if _available(row):
            roll_tasks.setdefault(int(row['AvatarID']), []).append((int(row['MissionId']),row))
    local = {table: index(table,key) if table in raw else {} for table,key in (
        ('venturecabinbasedata','level'),('cabindispatchventuredata','ID'),
        ('avatarsampledata','avatarSampleID'),('affix_titlelevel','qualityId'),
        ('affixtitle','id'),('wishingwellset','setID'),('medaldata','medalId'),('framedata','ID'),
        ('randomhappeningdata','eventId'),('randomplotdata','plotId'))}
    if 'openworldquestdata' in raw:
        local['sakura'] = {name:index(name,key) for name,key in (
            ('openworldquestdata','questId'),('openworldquestslot','SlotPosition'),
            ('openworldquestlevel','questLevel'),('openworldarea','areaId'),
            ('openworldeventdata','EventID'),('openworldbossdata','bossID'),
            ('openworldbossleveldata','level'),('openworldcookdata','CookID'),
            ('openworldchapter','ChapterId'),('servantleveldata','Level'),
            ('servantskilldata','SkillID'),('openworldoverviewdata','missionID'))}
        if 'openworldjudge' in raw:
            local['sakura']['openworldjudge'] = index('openworldjudge','ID')
    if 'endlessplayerbasereward' in raw:
        local.update(abyss_items=index('endlessitem','ID'),
                     abyss_rewards=sorted((int(r['groupLevel']),int(r['minPassLevel']),int(r['RewardID']))
                                          for r in raw['endlessplayerbasereward'] if _available(r)),
                     abyss_ordinary={(int(r['group']),int(r['level'])):r['dropDisplayList']
                                     for r in raw['endlessdrop'] if _available(r) and r['endlesstype']=='1'},
                     abyss_first={(int(r['group']),int(r['level'])):r['firstDropDisplayList']
                                  for r in raw['endlessdrop'] if _available(r) and r['endlesstype']=='1'})
    if 'actchallengedata' in raw:
        local.update(roll_linear=linear,act_targets={(int(r['actId']),int(r['difficulty'])):r for r in raw['actchallengedata']
                                  if _available(r) and r['isShow']=='1'},
                     activity_targets=index('activitychallengedata','activityId'),
                     activity_rows=index('weekdayactivity','weekDayActivityID'),
                     steps=index('challengemissionstepdata','stepID'),
                     extra_tasks=index('extrastoryachieve','missionId'),
                     extra_groups=index('extrastoryachievegroup','groupID'))
    return {**local,'endless_groups': endless_groups, 'endless_player_groups': endless_player_groups,
            'openworld_cycles': openworld_cycles, 'openworld_stories': openworld_stories,
            'openworld_rewards': openworld_rewards, 'newbie_rewards': newbie, 'exboss_configs': boss_configs, 'exboss_monsters': boss_monsters,
            'exboss_rewards': boss_rewards, 'signin_rewards': signin, 'gacha_avatar_cards': cards, 'gacha_avatar_fragments': fragment_avatars,
            'gacha_fragment_rows': fragments, 'gacha_avatar_stars': stars,
            'equip_recipes': index('equipfragdata', 'FragID') if 'equipfragdata' in raw else {},
            'roll_rewards': index('avatarrewardgroup', 'GroupID') if 'avatarrewardgroup' in raw else {},
            'roll_tasks': roll_tasks, 'roll_conditions': missions,
            'dorm_events': index('dormitoryinteractevent', 'EventID') if 'dormitoryinteractevent' in raw else {},
            'dorm_talks': index('dormitorytalkevent', 'plotId') if 'dormitorytalkevent' in raw else {},
            'dorm_weights': [r for r in raw.get('dormitoryeventweight', ()) if _available(r)],
            'mission_rewards':mission_rewards, 'duty_rewards':duty_rewards, 'minute':minute,
            'material_uses': index('materialusedata', 'useID') if 'materialusedata' in raw else {},
            'revive_prices': index('stagerevivecostdata', 'reviveTimes') if 'stagerevivecostdata' in raw else {},
            'reset_prices': index('stageresetcostdata','times') if 'stageresetcostdata' in raw else {},
            'cabin_tech': {(int(r['Cabin']),int(r['X']),int(r['Y'])):r
                           for r in raw.get('cabintechtreedata',()) if _available(r)},
            'cabin_power': {int(r['Level']):int(r['MaxPowerCost'])
                            for r in raw.get('cabinpowercostdata',()) if _available(r)},
            'cabin_levels': {(int(r['cabinType']), int(r['level'])): int(r['playerLevelNeed'])
                             for r in raw.get('cabinleveldata', ()) if _available(r)},
            'cabin_caps': {(int(r['cabinType']), int(r['extendGrade'])): int(r['cabinLevelMax'])
                           for r in raw.get('cabinextendgradedata', ()) if _available(r)},
            'sync_completed_story_missions': sync_story,
            'mission_synchronize':synchronize, 'mission_eligible':eligible, 'grant_reward':grant, 'resolve_reward':reward,
            'grant_reward_no_sync': partial(grant, synchronize=False),
            'shop_goods':goods, 'legacy_shop_ids':legacy_shop_ids, 'shop_materials':materials, 'shop_weapons':weapons, 'shop_stigmata':stigmata,
            'shop_fragments':fragment_avatars, 'shop_dresses':dresses, 'gacha_pools':pools}
