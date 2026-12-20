"""SEA 2.4 adapter for the Android editor contract."""
import hashlib
import json
import os
from pathlib import Path
from functools import lru_cache

CATALOG = None
_STAGE = None


_STAGE_TABLES = (('stagedata_main', 'main'), ('stagedata_activity', 'activity'), ('stagedata_mp', 'mp'))


def _setup(context):
    global CATALOG, _STAGE
    import r15_entry
    stage = r15_entry.prepare(context)
    CATALOG = r15_entry.native_catalog(stage)
    _STAGE = stage
    return stage


def _read_account(raw):
    from server24 import INITIAL_STATE, normalize_account
    value = json.loads(str(raw))
    if not isinstance(value, dict) or type(value.get('schema')) is not int or value['schema'] != 1 or any(
            type(value.get(k)) is not type(v) for k, v in INITIAL_STATE.items() if k != 'uid'):
        raise ValueError('存档格式与 2.4 不匹配')
    normalize_account(value)
    return value


def _validated(raw):
    from server24 import AccountState
    value = _read_account(raw)
    AccountState._validate(value)
    return value


def _view(state):
    from server24 import account_uid
    return {**state, 'uid': account_uid(state)}


def localized_text(catalog):
    return catalog.get('textmap', {})


def deprecated_equipment(row):
    return row.get('name', '').endswith(('-废弃', '-已废弃'))


def _view_catalog():
    # The Java view only needs these columns; the full validation catalog stays in Python.
    from modules24.presets_gm import _available
    fields = {
        'avatardata': ('avatarID','classID','Comment','fullName','initialWeapon','unlockStar','weaponBaseTypeList','avatarFragmentID','skillList'),
        'avatarsubskilldata': tuple(CATALOG['avatarsubskilldata'][0].keys()),
        'weapondata': ('ID','name','iconPath','displayTitle','baseType','setID','maxLv','rarity','expType','evoID'),
        'stigmatadata': ('ID','name','iconPath','displayTitle','baseType','setID','maxLv','rarity','expType','evoID'),
        'materialdata': ('ID','name','iconPath','quantityLimit'),
    }
    result = {name:[{key:row[key] for key in keys if key in row}
                    for row in CATALOG[name] if _available(row)] for name,keys in fields.items()}
    for table in ('weapondata', 'stigmatadata'):
        for row in result[table]:
            row['isDeprecated'] = deprecated_equipment(row)
    result['materialdata'].extend({key:row[key] for key in fields['materialdata'] if key in row} for row in CATALOG['avatarfragmentdata'] if _available(row))
    stages=[]
    for table,kind in _STAGE_TABLES:
        for row in CATALOG[table]:
            if not _available(row): continue
            identity=int(row['levelId']); chapter=int(row.get('chapterId') or 0)
            difficulty=int(row.get('difficulty') or 1)
            stages.append({'id':identity,'name':row.get('Comment') or str(identity), 'kind':kind,
                           'chapter':chapter,'editor_chapter_id':chapter,'difficulty':difficulty})
    titles={str(r[field]) for table,field in (('avatardata','fullName'), ('weapondata','displayTitle'),
            ('stigmatadata','displayTitle')) for r in result[table] if r.get(field)}
    cycles = {key: {'level': int(row['level'])} for row in CATALOG.get('openworldcycledata', [])
              for key in [('cycle','second_cycle','third_cycle','fourth_cycle')[int(row['cycle'])-1]]}
    result['endlessGroups'] = [
        {'id': int(row['groupLevel']), 'name': row['comment'], 'maxFloor': int(row['maxLevel']),
         'tier': int(row['playerGroup'])} for row in CATALOG.get('endlessgroup', []) if _available(row)]
    result['endlessTiers'] = [
        {'id': int(row['playerGroup']), 'min': int(row['minPlayerLevel']), 'max': int(row['maxPlayerLevel'])}
        for row in CATALOG.get('endlessplayergroup', []) if _available(row)]
    from modules24.dormitory24 import FACILITY_TYPES
    result['facilities'] = [
        {'id': int(row['FacilityType']), 'name': row['Desc'], 'max': max(
            int(level['FacilityLevel']) for level in CATALOG['dormitoryfacilityleveldata']
            if level['FacilityType'] == row['FacilityType'] and _available(level))}
        for row in CATALOG.get('dormitoryfacilitydata', []) if row['HouseID'] == '101' and int(row['FacilityType']) in FACILITY_TYPES and _available(row)]
    result.update(stages=stages, sakura=cycles, material_presets=[], textmap=[
        {'ID': key, 'Text': title} for key, title in localized_text(CATALOG).items() if key in titles])
    return result


def load(context, raw):
    _setup(context)
    return json.dumps({'account':_read_account(raw), 'catalog':_view_catalog()}, ensure_ascii=False)


def create(context, uid, kind):
    stage = _setup(context)
    from server24 import AccountState, account_uid
    from modules24.presets_gm import apply_standard_preset
    account = AccountState()
    account.data['uid'] = account_uid({'uid': uid})
    mission_context = _mission_catalog(stage) if str(kind) == 'full_level' else None
    state = apply_standard_preset(account, CATALOG, str(kind), mission_context)
    return json.dumps({'account':_view(state), 'catalog':_view_catalog()}, ensure_ascii=False)


@lru_cache(maxsize=2)
def _mission_catalog(stage):
    from modules24.native_missions import load
    return load(stage / 'docs/native-catalog.json')


def apply(account_json, operation_json):
    state, _ = _apply(account_json, operation_json)
    return json.dumps(state, ensure_ascii=False)


def apply_with_feedback(account_json, operation_json):
    state, count = _apply(account_json, operation_json)
    return json.dumps({'account': state, 'changed_stages': count}, ensure_ascii=False)


def _apply(account_json, operation_json):
    if CATALOG is None: raise ValueError('请先读取存档')
    from server24 import AccountState, account_uid
    from modules24.presets_gm import _available
    state = _read_account(account_json)
    op = json.loads(str(operation_json))
    if not isinstance(op, dict): raise ValueError('操作参数无效')
    name = op.get('op')
    if name == 'account_uid':
        state['uid'] = account_uid({'uid': op.get('uid')})
        return state, None
    if name in ('captain', 'avatar', 'costume'):
        def uint(value):
            if type(value) is not int or not 0 <= value <= 0xffffffff: raise ValueError('数值无效')
            return value
        if name == 'captain':
            from modules24.business_clock24 import clamp_scoin, minimum_equipment_capacity
            allowed = {'level','scoin','hcoin','stamina','skill_point','skill_point_limit','friends_point','mcoin','equipment_size_limit'}
            values = {k:uint(v) for k,v in op.items() if k != 'op'}
            if not values or set(values)-allowed: raise ValueError('舰长参数无效')
            from modules24.business_clock24 import validate_editor_resources
            validate_editor_resources({k:v for k,v in values.items() if state['main'].get(k) != v})
            if 'level' in values and not any(_available(r) and int(r['level'])==values['level'] for r in CATALOG['playerleveldata']): raise ValueError('舰长等级无效')
            floor = minimum_equipment_capacity(values.get('level', state['main']['level']),
                                               len(state['weapon_list']) + len(state['stigmata_list']))
            if 'equipment_size_limit' in values and values['equipment_size_limit'] < floor:
                raise ValueError('装备容量不足')
            if 'level' in values and 'equipment_size_limit' not in values:
                values['equipment_size_limit'] = max(floor, state['main']['equipment_size_limit'])
            if 'scoin' in values:
                values['scoin'] = clamp_scoin(values['scoin'])
            if 'stamina' in values and values['stamina'] != state['main'].get('stamina'):
                state.pop('stamina_next_at', None)
                state.pop('dorm_overflow_at', None)
                state['main']['stamina_recover_left_time'] = 0
            state['main'].update(values)
            if 'hcoin' in values:
                state['main']['pay_hcoin']=0; state['main']['free_hcoin']=values['hcoin']
        elif name == 'avatar':
            aid=uint(op.get('avatar_id'))
            meta=next((r for r in CATALOG['avatardata'] if _available(r) and int(r['avatarID'])==aid),None)
            if meta is None or set(op)-{'op','avatar_id','star','level','fragment','touch_goodfeel'}: raise ValueError('角色参数无效')
            avatar=next((a for a in state['avatar_list'] if a['avatar_id']==aid),None)
            if avatar is None:
                avatar={'avatar_id':aid,'star':0,'level':1,'exp':0,'fragment':0,'touch_goodfeel':0,'stage_goodfeel':0}
                state['avatar_list'].append(avatar)
            star=uint(op.get('star',avatar.get('star',0)))
            if star>5: raise ValueError('角色星级无效')
            level=uint(op.get('level',avatar.get('level',1)))
            level_meta=next((r for r in CATALOG['playerleveldata'] if _available(r) and int(r['level'])==state['main']['level']),None)
            if not level_meta or not 1<=level<=int(level_meta['avatarLevelLimit']): raise ValueError('角色等级无效')
            if star and not avatar.get('star',0):
                inventory=state['weapon_list']+state['stigmata_list']
                if len(inventory)>=state['main']['equipment_size_limit']: raise ValueError('装备容量不足')
                uid=uint(max((r['unique_id'] for r in inventory),default=0)+1)
                state['weapon_list'].append({'unique_id':uid,'id':int(meta['initialWeapon']),'level':1,'exp':0})
                avatar['weapon_unique_id']=uid
            elif not star:
                for field in ('weapon_unique_id','stigmata_unique_id_1','stigmata_unique_id_2','stigmata_unique_id_3'): avatar.pop(field,None)
                state.get('avatar_skills',{}).pop(str(aid),None)
            avatar.update(star=star,level=level)
            for field in ('fragment','touch_goodfeel'):
                if field in op: avatar[field]=uint(op[field])
        else:
            if 'dress_id' in op:
                did=uint(op['dress_id']); owned=op.get('owned')
                if type(owned) is not bool: raise ValueError('服装参数无效')
                meta=next((r for r in CATALOG['dressdata'] if _available(r) and int(r['dressID'])==did),None)
                if meta is None: raise ValueError('服装不存在')
                allowed={int(x) for x in meta['avatarIDList'].split(',') if x}
                for avatar in state['avatar_list']:
                    if avatar['avatar_id'] not in allowed: continue
                    dresses=avatar.setdefault('dress_list',[])
                    if owned and did not in dresses: dresses.append(did)
                    if not owned and did in dresses: dresses.remove(did)
                    if not owned and avatar.get('dress_id')==did: avatar['dress_id']=0
            else:
                aid=uint(op.get('avatar_id')); did=uint(op.get('equip'))
                avatar=next((a for a in state['avatar_list'] if a['avatar_id']==aid and a.get('star')),None)
                if not avatar or (did and did not in avatar.get('dress_list',[])): raise ValueError('服装未拥有')
                avatar['dress_id']=did
        return state, None
    if name in ('sakura_set_part', 'abyss_set', 'cabin', 'dorm_facility'):
        _edit_progress(state, op)
        return state, None
    if name == 'material':
        mapped = {'op':'materials','values':{str(op['id']):op['num']}}
    elif name == 'materials':
        mapped = {'op':'materials','values':op['values']}
    elif name in ('equipment_add','equipment_edit','equipment_delete','equipment_equip','equipment_exchange'):
        mapped = dict(op)
        if 'unique_id' in mapped: mapped['uid'] = mapped.pop('unique_id')
        if name == 'equipment_exchange':
            mapped['avatar_id'] = mapped.pop('avatar_id_1')
            mapped['other_avatar_id'] = mapped.pop('avatar_id_2')
            mapped['slot'] = mapped.get('slot', 1)
        if name == 'equipment_add' and mapped.get('maxed'):
            table = CATALOG['weapondata' if mapped.get('kind') == 'weapon' else 'stigmatadata']
            row = next((r for r in table if _available(r) and int(r['ID']) == mapped['id']), None)
            if row is None: raise ValueError('装备不在 2.4 目录中')
            mapped['level'] = int(row['maxLv'])
        for field in ('maxed','new_slot_ref'): mapped.pop(field, None)
    elif name in ('story_max_stars', 'story_unlock'):
        return state, _complete_stages(state, op, _available)
    elif name == 'skill':
        aid, skill_id, sub_id, level = (op.get(k) for k in ('avatar_id','skill_id','sub_skill_id','level'))
        if any(type(v) is not int or v <= 0 for v in (aid,skill_id,sub_id,level)):
            raise ValueError('技能参数无效')
        avatar = next((r for r in state['avatar_list'] if r['avatar_id']==aid and r.get('star',0)), None)
        meta = next((r for r in CATALOG['avatardata'] if _available(r) and int(r['avatarID'])==aid), None)
        sub = next((r for r in CATALOG['avatarsubskilldata'] if _available(r) and int(r['avatarSubSkillId'])==sub_id), None)
        if not avatar or not meta or skill_id not in [int(v) for v in meta['skillList'].split(',') if v] or not sub or int(sub['skillId'])!=skill_id:
            raise ValueError('角色技能不匹配')
        if level > int(sub['maxLv']): raise ValueError('技能等级超出上限')
        groups=state.setdefault('avatar_skills',{}).setdefault(str(aid),[])
        group=next((r for r in groups if r['skill_id']==skill_id),None)
        if group is None:
            group={'skill_id':skill_id,'sub_skill_list':[]}; groups.append(group)
        entry=next((r for r in group['sub_skill_list'] if r['sub_skill_id']==sub_id),None)
        if entry is None:
            entry={'sub_skill_id':sub_id,'level':level,'is_mask':False}; group['sub_skill_list'].append(entry)
        else: entry['level']=level
        return state, None
    else:
        raise ValueError('该功能暂未开放')
    from modules24.editor_api24 import apply as equipment_apply
    account = AccountState()
    account.data = state
    return equipment_apply(account, CATALOG, mapped, draft=True)['state'], None


def _edit_progress(state, op):
    from modules24.presets_gm import _available
    def integer(field):
        value = op.get(field)
        if type(value) is not int or value < 1:
            raise ValueError('参数无效: ' + field)
        return value

    if op['op'] == 'cabin':
        kind, level, grade = (integer(k) for k in ('cabin_type', 'level', 'extend_grade'))
        row = next((r for r in state['cabin_list'] if r['type'] == kind), None)
        if kind not in (3, 4, 5) or row is None or level < row['level'] or grade < row['extend_grade']:
            raise ValueError('舱室参数无效')
        cap = next((int(r['cabinLevelMax']) for r in CATALOG['cabinextendgradedata']
                    if _available(r) and int(r['cabinType']) == kind and int(r['extendGrade']) == grade), 0)
        if not 1 <= level <= cap or not any(_available(r) and int(r['cabinType']) == kind and
                int(r['level']) == level for r in CATALOG['cabinleveldata']):
            raise ValueError('舱室等级超出当前扩建上限')
        row.update(level=level, extend_grade=grade)
        return
    if op['op'] == 'dorm_facility':
        kind, level = integer('type'), integer('level')
        from modules24.dormitory24 import FACILITY_TYPES
        if kind not in FACILITY_TYPES or not any(_available(r) and int(r['FacilityType']) == kind and int(r['FacilityLevel']) == level
                   for r in CATALOG['dormitoryfacilityleveldata']):
            raise ValueError('设施等级无效')
        state.setdefault('dormitory', {}).setdefault('facility_levels', {})[str(kind)] = level
        return
    if op['op'] == 'abyss_set':
        from modules24.modes_social import _endless_state
        group, floor = integer('group'), integer('floor')
        groups = {int(r['groupLevel']): r for r in CATALOG['endlessgroup'] if _available(r)}
        tiers = {int(r['playerGroup']): r for r in CATALOG['endlessplayergroup'] if _available(r)}
        row = groups.get(group)
        if not row or floor > int(row['maxLevel']):
            raise ValueError('深渊层数或段位无效')
        tier = tiers[int(row['playerGroup'])]
        if not int(tier['minPlayerLevel']) <= state['main']['level'] <= int(tier['maxPlayerLevel']):
            raise ValueError('段位与舰长等级不符')
        runtime, _, now = _endless_state(state, {'endless_groups': groups, 'endless_player_groups': tiers})
        if runtime['active'] is not None:
            raise ValueError('请先结束深渊战斗')
        runtime.update(group=group, progress=floor-1, max_progress=floor-1, progress_time=now, hp=[])
        return
    identity, cycle = integer('story_id'), integer('cycle')
    cycles = {int(r['cycle']): r for r in CATALOG['openworldcycledata'] if _available(r)}
    stories = {int(r['StoryID']): r for r in CATALOG['openworldstorydata'] if _available(r)}
    row = stories.get(identity)
    if not row or int(row['StoryType']) != 1 or int(row['Cycle']) != cycle or cycle not in cycles:
        raise ValueError('樱色轮回任务无效')
    if state['main']['level'] < int(cycles[cycle]['level']):
        raise ValueError('舰长等级不足')
    world = state.setdefault('openworld_runtime', {'avatars': [], 'active': None})
    if world.get('active') is not None:
        raise ValueError('请先离开樱色轮回地图')
    done = set()
    pending = [identity]
    while pending:
        story = stories[pending.pop()]
        dependencies = [int(v) for v in story['PreStory'].split(',') if v and v != '0']
        previous_cycle = int(story['Cycle']) - 1
        if previous_cycle in cycles:
            dependencies.append(int(cycles[previous_cycle]['endstory']))
        if any(i not in stories or i == identity for i in dependencies):
            raise ValueError('樱色轮回前置任务缺失或循环')
        pending.extend(i for i in dependencies if i not in done)
        done.update(dependencies)
    # Keep independent side stories whose prerequisites still exist after rewinding.
    retained = set(world.get('finished_stories', [])) - done
    while True:
        eligible = {i for i in retained if i in stories and int(stories[i]['StoryType']) != 1
                    and int(stories[i]['Cycle']) <= cycle and
                    all(int(v) in done for v in stories[i]['PreStory'].split(',') if v and v != '0')}
        if not eligible:
            break
        done.update(eligible)
        retained -= eligible
    current = [r for r in world.get('current_stories', []) if r['story_id'] in stories and
               int(stories[r['story_id']]['StoryType']) != 1 and int(stories[r['story_id']]['Cycle']) <= cycle and
               all(int(v) in done for v in stories[r['story_id']]['PreStory'].split(',') if v and v != '0')]
    world.update(cycle=cycle, finished_stories=sorted(done),
                 current_stories=[{'story_id': identity, 'story_progress': 0}, *current])


def _complete_stages(state, operation, available):
    ids = [operation.get('stage_id')] if operation['op'] == 'story_unlock' else operation.get('stage_ids')
    if not isinstance(ids, list) or not ids or any(type(i) is not int or i <= 0 for i in ids):
        raise ValueError('关卡参数无效')
    wanted = set(ids)
    if operation['op'] == 'story_unlock':
        stages = {int(r['levelId']): r for table, _ in _STAGE_TABLES for r in CATALOG[table] if available(r)}
        pending = list(wanted)
        while pending:
            row = stages.get(pending.pop())
            if not row:
                raise ValueError('未找到关卡或前置关卡')
            for pre in (int(x) for x in row.get('preLevelID','').split(',') if x):
                if pre and pre not in wanted:
                    pending.append(pre)
                    wanted.add(pre)
    metadata = {}
    main_changed = False
    for table, kind in _STAGE_TABLES:
        for row in CATALOG[table]:
            identity = int(row['levelId'])
            if identity in wanted and available(row):
                if identity in metadata: raise ValueError('关卡编号重复')
                metadata[identity] = kind, row
    if metadata.keys() != wanted:
        raise ValueError('关卡不存在')
    owned = {row['id']: row for row in state['stage_list']}
    if len(owned) != len(state['stage_list']):
        raise ValueError('存档关卡编号重复')
    changed = 0
    for identity, (kind, meta) in metadata.items():
        row = owned.get(identity)
        if row is None:
            row = {'id': identity, 'enter_times': 0, 'reset_times': 0}
            state['stage_list'].append(row)
        count = sum(v not in ('', '0') for v in meta.get('challengeList', '').split(','))
        target = {'progress': int(meta['maxProgress']), 'is_done': True,
                  'challenge_index_list': list(range(count))}
        if any(row.get(key) != value for key, value in target.items()):
            row.update(target)
            changed += 1
            main_changed |= kind == 'main'
    if main_changed and _STAGE is not None:
        from modules24.native_missions import sync_completed_story_missions
        sync_completed_story_missions(state, _mission_catalog(_STAGE))
    return changed


def save(context, account_json, backup_dir, expected_hash):
    state = _validated(account_json)
    path = Path(str(context.getFilesDir().getAbsolutePath())) / 'save' / 'account.json'
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != str(expected_hash):
        raise ValueError('存档已改变，请重新读取')
    if str(backup_dir):
        directory = Path(str(backup_dir))
        directory.mkdir(parents=True, exist_ok=False)
        backup = directory / 'account.json'
        with backup.open('xb') as out:
            out.write(raw); out.flush(); os.fsync(out.fileno())
        if backup.read_bytes() != raw: raise ValueError('备份校验失败')
    from server24 import AccountState
    account = AccountState(path)
    account._save(state)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_for_save(account_json):
    from server24 import _storage_view
    return json.dumps(_storage_view(_validated(account_json)), ensure_ascii=False, separators=(',', ':'))


def migrate_formal_save(files_dir, expected_hash):
    # 2.4 has no legacy migration. Never rewrite an unrecognized save.
    raise ValueError("此存档需要迁移，但当前 2.4 版本不支持该格式")


def with_account_lock(context, action):
    # process_guard is held for the entire editor session.
    action.run()


def inspect(context, raw):
    _setup(context)
    try:
        # Called before replacing the selected save at game start, not during draft edits.
        _validated(raw)
        return json.dumps({'status':'ok'})
    except Exception as error:
        return json.dumps({'status':'invalid','error':str(error)}, ensure_ascii=False)
