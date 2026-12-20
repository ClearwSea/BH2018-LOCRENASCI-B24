"""SEA team updates. Native writer tags verified against the SEA ARM binary."""
from proto24 import encode, iter_fields, read_varint, varint
from modules24 import business_clock24

MODULE_NAME = 'battle_stage'
HANDLED_CMDS = (41, 43, 45, 49, 106, 108, 131, 269, 576)
STAGE_TYPES = frozenset((1, 2, 3, 4, 5, 7, 9, 10, 11, 12, 13, 14, 15, 16))


def _message_field(number, payload):
    return varint((number << 3) | 2) + varint(len(payload)) + payload


def _parse_team(raw, custom):
    team, members = {}, []
    member_tag = 3 if custom else 2
    for tag, wire, value in iter_fields(raw):
        if tag == 1 and wire == 0:
            team['team_id' if custom else 'stage_type'] = value
        elif tag == member_tag and wire == 0:
            members.append(value)
        elif tag == member_tag and wire == 2:
            off = 0
            while off < len(value):
                item, off = read_varint(value, off)
                members.append(item)
        elif custom and tag == 2 and wire == 2:
            team['name'] = value.decode('utf-8')
        elif tag in (1, member_tag) or (custom and tag == 2):
            raise ValueError('bad team wire type')
    team['avatar_id_list'] = members
    return team


def _encode_custom(team):
    result = b'\x08' + varint(team['team_id'])
    if 'name' in team:
        result += _message_field(2, team['name'].encode('utf-8'))
    for avatar_id in team['avatar_id_list']:
        result += b'\x18' + varint(avatar_id)
    return result


def _snapshot(state):
    owned = [a['avatar_id'] for a in state.get('avatar_list', []) if a.get('star', 0)]
    teams = state.get('avatar_team_list', [{'stage_type': 1, 'avatar_id_list': owned[:1]}] if owned else [])
    result = b'\x08\x00'
    for team in teams:
        result += _message_field(2, encode('AvatarTeam', team))
    for team in state.get('custom_avatar_team_list', []):
        result += _message_field(3, _encode_custom(team))
    return result


def _update(state, raw, custom):
    selector = 'team_id' if custom else 'stage_type'
    key = 'custom_avatar_team_list' if custom else 'avatar_team_list'
    try:
        fields = [(w, v) for n, w, v in iter_fields(raw) if n == 1]
        if len(fields) != 1 or fields[0][0] != 2:
            raise ValueError('team required')
        team = _parse_team(fields[0][1], custom)
        identity = team.get(selector, 0)
        if custom and not 1 <= identity <= 6:
            return 2
        if not custom and identity not in STAGE_TYPES:
            raise ValueError('unknown stage type')
        if custom and len(team.get('name', '').encode('utf-8')) > 24:
            return 6
        members = team['avatar_id_list']
        if len(members) > 3:
            return 4
        occupied = [x for x in members if x]
        owned = {a['avatar_id'] for a in state.get('avatar_list', []) if a.get('star', 0)}
        if len(occupied) != len(set(occupied)) or not set(occupied) <= owned:
            return 3
        default = [] if custom or not owned else [{'stage_type': 1, 'avatar_id_list': [next(a['avatar_id'] for a in state.get('avatar_list', []) if a.get('star', 0))]}]
        existing = list(state.get(key, default))
        if len({v[selector] for v in existing}) != len(existing):
            raise ValueError('duplicate saved teams')
        for i, old in enumerate(existing):
            if old[selector] == identity:
                existing[i] = team
                break
        else:
            existing.append(team)
        # Serialize before mutation so malformed saved state cannot be committed.
        preview = dict(state)
        preview[key] = existing
        _snapshot(preview)
        state[key] = existing
        return 0
    except (ValueError, KeyError, TypeError, UnicodeError, OverflowError):
        return 1


def update_team(state, req_bytes, ctx):
    result = _update(state, req_bytes, False)
    return [(48, _snapshot(state) if result == 0 else b'\x08\x01')]


def update_custom_team(state, req_bytes, ctx):
    result = _update(state, req_bytes, True)
    if result:
        return [(270, b'\x08' + varint(result))]
    return [(48, _snapshot(state)), (270, b'\x08\x00')]



def _uint(tag, value):
    return varint(tag << 3) + varint(value)


def _fields(raw):
    return list(iter_fields(raw))


def _scalar(fields, tag, default=0):
    vals = [v for n, w, v in fields if n == tag and w == 0]
    if any(n == tag and w != 0 for n, w, _ in fields):
        raise ValueError('wrong scalar wire type')
    value = vals[-1] if vals else default
    if value > 0xffffffff:
        raise ValueError('uint32 overflow')
    return value


def _repeated_uint(fields, tag):
    result = []
    for n, w, value in fields:
        if n != tag:
            continue
        if w == 0:
            result.append(value)
        elif w == 2:
            off = 0
            while off < len(value):
                number, off = read_varint(value, off)
                result.append(number)
        else:
            raise ValueError('wrong repeated wire type')
    if any(v > 0xffffffff for v in result):
        raise ValueError('uint32 overflow')
    return result


def _drop_wire(drop):
    fields = ((1, 'item_id'), (2, 'level'), (3, 'num'), (4, 'rarity'),
              (5, 'is_baodi'), (6, 'is_rare_drop'), (7, 'gift_item_id'),
              (8, 'gift_level'), (9, 'gift_num'), (10, 'is_treasure'),
              (11, 'is_equip_drop'), (12, 'is_stage_clear_drop'), (13, 'is_avatar_drop'))
    return b''.join(_uint(tag, int(drop[key])) for tag, key in fields if key in drop)


def _drops(rows):
    result = {}
    for row in rows:
        key = (row['item_id'], row['level'])
        count = row['num']
        if not key[0] or not count or any(type(x) is not int or not 0 <= x <= 0xffffffff for x in (*key, count)):
            raise ValueError('invalid drop')
        result[key] = result.get(key, 0) + count
        if result[key] > 0xffffffff:
            raise ValueError('drop overflow')
    return result


def _dependencies(ctx):
    names = ('stage_config', 'stage_available', 'stage_plan', 'stage_verify_signature', 'stage_settle')
    if any(not callable(ctx.get(name)) for name in names):
        raise ValueError('stage requires stage_config, stage_available, stage_plan, stage_verify_signature and stage_settle providers')


def completed_chapter_ids(state, catalog):
    """The map gates the next chapter on the normal story path, not stars/EX."""
    from modules24.presets_gm import _available
    progress = {row['id']: row for row in state.get('stage_list', [])}
    if len(progress) != len(state.get('stage_list', [])):
        raise ValueError('duplicate stage state')
    chapters = {}
    for meta in catalog['stagedata_main']:
        if not _available(meta):
            continue
        chapter = int(meta.get('chapterId') or 0)
        difficulty = int(meta.get('difficulty') or 1)
        # Hard 1-1 itself requires normal 2-5. Including it here deadlocks 2.
        if chapter <= 0 or difficulty != 1 or int(meta['IsTrunk']) != 1:
            continue
        row = progress.get(int(meta['levelId']))
        complete = bool(row and row.get('is_done') and row.get('progress', 0) >= int(meta['maxProgress']))
        chapters[chapter] = chapters.get(chapter, True) and complete
    return sorted(chapter for chapter, complete in chapters.items() if complete)


def stage_act_difficulty_snapshot(state, catalog):
    """Project native story Act/difficulty pairs and saved reward-claim indices."""
    from modules24.presets_gm import _available
    groups = {}
    if catalog is not None:
        for row in catalog['stagedata_main']:
            if not _available(row):
                continue
            act, difficulty = int(row.get('actId') or 0), int(row.get('difficulty') or 0)
            if int(row.get('chapterId') or 0) > 0 and act > 0 and difficulty in (1, 2, 3):
                groups[(act, difficulty)] = []
    seen = set()
    for row in state.get('stage_act_difficulty_list', []):
        act, difficulty = row['act_id'], row['difficulty']
        indices = row['has_take_challenge_num_index']
        if (type(act) is not int or not 0 < act <= 0xffffffff or
            type(difficulty) is not int or not 0 < difficulty <= 0xffffffff or
            not isinstance(indices, list) or len(set(indices)) != len(indices) or
            any(type(i) is not int or i not in (1, 2, 3) for i in indices)):
            raise ValueError('invalid act difficulty state')
        key = (act, difficulty)
        if key in seen:
            raise ValueError('duplicate act difficulty state')
        seen.add(key)
        groups[key] = indices
    return [b'\x08' + varint(act) + b'\x10' + varint(diff) +
            b''.join(b'\x18' + varint(index) for index in indices)
            for (act, diff), indices in sorted(groups.items())]


def recover_interrupted_stage(account):
    """Release stale battle locks only when starting a fresh server."""
    from copy import deepcopy
    import logging
    with account.lock:
        active = account.data.get('stage_runtime', {}).get('active')
        ordinary = active and not active.get('kind') and 'fingerprint' in active
        world = account.data.get('openworld_runtime',{})
        if not ordinary and not world.get('active') and not world.get('fight'):
            return
        # The entry cost was committed on begin. No settlement or reward is due.
        candidate = deepcopy(account.data)
        if ordinary:
            candidate['stage_runtime']['active'] = None
        if world.get('active') or world.get('fight'):
            saved = candidate['openworld_runtime']
            saved['active'] = None
            if saved.get('fight'):
                saved['fight']['interrupted'] = True
        account._validate(candidate)
        if account.path is not None:
            account._save(candidate)
        account.data = candidate
        logging.info('Recovered interrupted stage on server startup')


def rollover_story_attempts(state, ctx):
    """Refresh story and resettable stage counters at the shared 04:00 boundary."""
    provider = ctx.get('stage_config')
    daily_ids = getattr(provider, 'daily_attempt_ids', getattr(provider, 'daily_story_ids', None))
    if not daily_ids:
        return
    today = business_clock24.today(ctx).isoformat()
    previous = state.get('stage_daily_runtime', {}).get('day')
    if previous and previous >= today:
        return
    # A legacy save has no trustworthy date. Keep its counts until the first rollover.
    if previous:
        if 'island_story_sweeps' in state:
            state['island_story_sweeps']['used_stamina'] = 0
        for row in state.get('stage_list', ()):
            if row['id'] in daily_ids:
                row.update(enter_times=0, reset_times=0, assist_enter_times=0)
    state.setdefault('stage_daily_runtime', {})['day'] = today


def stage_snapshot(state, req_bytes, ctx):
    """Expose available stages without persisting synthetic progress."""
    from copy import deepcopy
    from modules24.battle_lab24 import stage_id as training_stage_id
    ids = _repeated_uint(_fields(req_bytes), 1)
    is_all = not ids or ids == [0]
    rollover_story_attempts(state, ctx)
    rows = deepcopy(state.get('stage_list', []))
    stored = {row['id']: row for row in rows}
    if len(stored) != len(rows):
        raise ValueError('duplicate stage state')
    training = training_stage_id(ctx)
    if training is not None:
        rows = [row for row in rows if row['id'] != training]
        rows.append(_empty_stage(training))
    config_provider = ctx.get('stage_config')
    configs = getattr(config_provider, 'stage_configs', {})
    requested = None if is_all else set(ids)
    available = ctx['stage_available']
    read_only = getattr(available, 'snapshot_read_only', False) is True
    for stage_id, config in configs.items():
        if requested is not None and stage_id not in requested:
            continue
        if stage_id in stored or state['main']['level'] < config['unlockPlayerLevel']:
            continue
        prerequisites = [x for x in config['preLevelID'] if x]
        if any(p not in stored or not stored[p].get('is_done') or
               p not in configs or stored[p].get('progress', 0) < configs[p]['maxProgress']
               for p in prerequisites):
            continue
        # Only the built-in read-only predicate can share the snapshot.
        # Keep arbitrary provider mutations isolated per candidate.
        if not (available(state, config) if read_only else available(deepcopy(state), deepcopy(config))):
            continue
        rows.append(_empty_stage(stage_id))
    completed = set(state.get('finished_chapter_list', []))
    chapter_catalog = getattr(config_provider, 'chapter_catalog', None)
    if chapter_catalog is not None:
        completed.update(completed_chapter_ids(state, chapter_catalog))
    result = {'retcode': 0, 'is_all': is_all,
              'finished_chapter_list': sorted(completed),
              'stage_list': [encode('Stage', row) for row in rows if requested is None or row['id'] in requested]}
    return [(42, encode('GetStageDataRsp', result))]


def _empty_stage(stage_id):
    return {'id': stage_id, 'progress': 0, 'enter_times': 0, 'reset_times': 0, 'is_done': False}


def stage_begin(state, req_bytes, ctx):
    from copy import deepcopy
    import hashlib
    import secrets
    fields = _fields(req_bytes)
    stage_id = _scalar(fields, 1)
    if stage_id and stage_id == ctx.get('battle_lab_stage_id'):
        from modules24.battle_lab24 import begin
        return begin(state, req_bytes, ctx)
    _dependencies(ctx)
    avatars = _repeated_uint(fields, 2)
    assistant = _scalar(fields, 3)
    if _scalar(fields, 4):
        return [(44, _uint(1, 22))]
    if _repeated_uint(fields, 5):
        return [(44, _uint(1, 5))]
    if assistant:
        check_assistant = ctx.get('stage_assistant')
        if not callable(check_assistant):
            raise ValueError('stage assistant requires stage_assistant provider')
        if not check_assistant(assistant, deepcopy(state)):
            return [(44, _uint(1, 5))]
    config = ctx['stage_config'](stage_id)
    if config is None:
        return [(44, _uint(1, 2))]
    occupied = [a for a in avatars if a]
    owned = {a['avatar_id'] for a in state.get('avatar_list', []) if a.get('star', 0)}
    if not 1 <= len(avatars) <= 3 or not occupied or len(occupied) != len(set(occupied)) or not set(occupied) <= owned:
        return [(44, _uint(1, 5))]
    if state['main']['level'] < config['unlockPlayerLevel']:
        return [(44, _uint(1, 3))]
    rollover_story_attempts(state, ctx)
    stages = state.get('stage_list', [])
    by_id = {row['id']: row for row in stages}
    if len(by_id) != len(stages):
        raise ValueError('duplicate stage state')
    for prerequisite in config['preLevelID']:
        if prerequisite:
            old = by_id.get(prerequisite)
            previous_config = ctx['stage_config'](prerequisite)
            if previous_config is None or not old or not old.get('is_done') or old.get('progress', 0) < previous_config['maxProgress']:
                return [(44, _uint(1, 34))]
    # Config provider must resolve chapter-star and event restrictions itself.
    if not ctx['stage_available'](deepcopy(state), deepcopy(config)):
        return [(44, _uint(1, 14))]
    runtime = state.get('stage_runtime', {})
    fingerprint = hashlib.sha256(req_bytes).hexdigest()
    active = runtime.get('active')
    if active:
        if active.get('fingerprint') == fingerprint:
            return [(44, bytes.fromhex(active['begin_response']))]
        return [(44, _uint(1, 1))]
    weekday = ctx.get('weekday_catalog')
    is_weekday = weekday is not None and stage_id in weekday['stages']
    if is_weekday:
        from modules24.weekday_training import battle_allowed
        if not battle_allowed(state, stage_id, ctx):
            return [(44, _uint(1, 7))]
    stage = by_id.get(stage_id, {'id': stage_id, 'progress': 0, 'enter_times': 0})
    if state['main']['stamina'] < config['staminaCost']:
        return [(44, _uint(1, 4))]
    if not is_weekday and stage.get('enter_times', 0) >= config['enterTimes']:
        return [(44, _uint(1, 7))]
    preview = deepcopy(state)
    minute = stage_id in ctx.get('minute', {}).get('stages', {})
    if minute:
        from modules24 import minute_training
        if not minute_training.enter(preview, stage_id, ctx):
            return [(44, _uint(1, 7))]
    plan = ctx['stage_plan'](deepcopy(state), deepcopy(config), deepcopy(stage))
    _drops(plan)
    preflight = ctx.get('stage_preflight')
    if callable(preflight):
        preflight(deepcopy(state), deepcopy(config), deepcopy(stage), deepcopy(plan), list(occupied))
    key = secrets.token_hex(16)
    response = _uint(1, 0) + _uint(2, stage_id) + _uint(3, stage.get('progress', 0))
    response += b''.join(_message_field(4, _drop_wire(row)) for row in plan)
    response += _uint(5, 0) + _message_field(6, key.encode('ascii')) + _uint(7, 0)
    target = next((row for row in preview.setdefault('stage_list', []) if row['id'] == stage_id), None)
    if target is None:
        target = dict(stage)
        preview['stage_list'].append(target)
    target['enter_times'] = target.get('enter_times', 0) + 1
    if assistant:
        target['assist_enter_times'] = target.get('assist_enter_times', 0) + 1
    preview['main']['stamina'] -= config['staminaCost']
    runtime = preview.setdefault('stage_runtime', {})
    runtime.setdefault('settlements', [])
    runtime['active'] = {'stage_id': stage_id, 'avatar_id_list': occupied,
                         'fingerprint': fingerprint, 'sign_key': key, 'drop_plan': plan,
                         'begin_response': response.hex(), 'first_clear': not target.get('is_done', False),
                         'assistant_uid': assistant}
    state.clear(); state.update(preview)
    packets = [(44, response)]
    if minute:
        packets += minute_training.packets(preview, ctx)
    return packets


def stage_end(state, req_bytes, ctx):
    from copy import deepcopy
    import hashlib
    lab_runtime = state.get('stage_runtime', {})
    if ((lab_runtime.get('active') or {}).get('kind') == 'battle_lab24' or
            lab_runtime.get('lab_settlements')):
        from modules24.battle_lab24 import end
        result = end(state, req_bytes, ctx)
        if result is not None:
            return result
    _dependencies(ctx)
    fields = _fields(req_bytes)
    body_values = [v for n, w, v in fields if n == 1 and w == 2]
    sign_values = [v for n, w, v in fields if n == 2 and w == 2]
    if len(body_values) != 1 or len(sign_values) != 1:
        return [(46, _uint(1, 2))]
    body, sign = body_values[0], sign_values[0]
    digest = hashlib.sha256(body + b'\0' + sign).hexdigest()
    runtime = state.get('stage_runtime', {})
    for receipt in runtime.get('settlements', []):
        if receipt['digest'] == digest:
            return [(46, bytes.fromhex(receipt['response']))]
    active = runtime.get('active')
    if not active or not ctx['stage_verify_signature'](body, sign, active['sign_key']):
        return [(46, _uint(1, 2))]
    body_fields = _fields(body)
    stage_id, status = _scalar(body_fields, 1), _scalar(body_fields, 2)
    if stage_id != active['stage_id'] or status not in (1, 2, 3, 4):
        return [(46, _uint(1, 2))]
    challenges = _repeated_uint(body_fields, 6)
    config = ctx['stage_config'](stage_id)
    if config is None:
        raise ValueError('missing active stage config')
    if len(set(challenges)) != len(challenges) or any(i >= config['challengeCount'] for i in challenges):
        return [(46, _uint(1, 4))]
    drop_rows = []
    for n, w, value in body_fields:
        if n == 7:
            if w != 2:
                raise ValueError('wrong drop wire type')
            f = _fields(value)
            drop_rows.append({'item_id': _scalar(f, 1), 'level': _scalar(f, 2), 'num': _scalar(f, 3)})
    try:
        drops, planned = _drops(drop_rows), _drops(active['drop_plan'])
    except (KeyError, TypeError, ValueError):
        return [(46, _uint(1, 3))]
    if any(key not in planned or count > planned[key] for key, count in drops.items()) or (status == 1 and active['first_clear'] and drops != planned):
        return [(46, _uint(1, 3))]
    if _scalar(body_fields, 4) > config['maxAvatarExpReward'] or _scalar(body_fields, 5) > config['maxScoinReward']:
        return [(46, _uint(1, 3))]
    preview = deepcopy(state)
    stage = next(row for row in preview['stage_list'] if row['id'] == stage_id)
    rewards = {'player_exp_reward': 0, 'avatar_exp_reward': 0, 'scoin_reward': 0, 'challenge_list': []}
    if status == 1:
        # Provider applies real configured rewards to the disposable preview,
        # including inventory/currency/EXP and challenge reward messages.
        earned = deepcopy(config)
        for key, buff in state.get('reward_chips', {}).items():
            if key in ('playerExpReward', 'avatarExpReward', 'scoinReward') and buff['until'] > business_clock24.timestamp(ctx):
                earned[key] += earned[key] // 2
        rewards = ctx['stage_settle'](preview, earned, deepcopy(active),
                                      deepcopy(drop_rows), list(challenges))
        if 'scoin' in preview['main']:
            before = business_clock24.clamp_scoin(state['main'].get('scoin', 0))
            preview['main']['scoin'] = business_clock24.clamp_scoin(preview['main']['scoin'])
            rewards['scoin_reward'] = min(rewards['scoin_reward'], max(0, preview['main']['scoin'] - before))
        stage['challenge_index_list'] = sorted(set(stage.get('challenge_index_list', [])) | set(challenges))
        stage['progress'] = config['maxProgress']
        stage['is_done'] = True
        if stage_id == 10101 and preview.get('is_first_login'):
            preview['is_first_login'] = False
        if ctx.get('dorm_events'):
            from modules24.dormitory24 import record_dorm_win
            record_dorm_win(preview, active['avatar_id_list'],
                            preview['main']['level'] > state['main']['level'], ctx)
        if ctx.get('weekday_catalog') is not None:
            from modules24.weekday_training import record_win
            record_win(preview, stage_id, ctx)
    response = _uint(1, 0) + _uint(2, stage_id)
    response += _uint(3, rewards['player_exp_reward']) + _uint(4, rewards['avatar_exp_reward']) + _uint(5, rewards['scoin_reward'])
    response += b''.join(_message_field(6, b) for b in rewards['challenge_list'])
    response += _uint(7, 0) + _uint(8, stage.get('progress', 0))
    runtime = preview['stage_runtime']
    if status == 1 and ctx.get('extra_groups'):
        from modules24.progress24 import record_clear
        extra = record_clear(preview,ctx,active,config,body_fields)
        if extra:
            response += _message_field(19,extra)
    if status == 1:
        for key, record in list(runtime.get('client_data',{}).items()):
            if record['stage_id'] == stage_id:
                del runtime['client_data'][key]
    runtime['settlements'].append({'digest': digest, 'response': response.hex()})
    runtime['active'] = None
    sync = ctx.get('stage_sync')
    packets = sync(preview) if callable(sync) and status == 1 else []
    if status == 1 and any(cmd == 42 for cmd, _ in packets):
        projection = stage_snapshot(preview, b'', ctx)[0]
        packets = [projection if cmd == 42 else (cmd, body) for cmd, body in packets]
    if status == 1 and preview.get('extra_progress',{}).get('enhanced_acts') != state.get('extra_progress',{}).get('enhanced_acts'):
        from modules24.chronology24 import snapshot
        packets += snapshot(preview, b'', ctx)
    if status == 1 and ctx.get('weekday_catalog') is not None and stage_id in ctx['weekday_catalog']['stages']:
        from modules24.weekday_training import snapshot as weekday_snapshot
        packets += weekday_snapshot(preview, b'', ctx)
    if status == 1 and ctx.get('minute'):
        from modules24 import minute_training
        packets += minute_training.changes(state, preview, ctx, stage_id=stage_id)
    if status == 1 and ctx.get('steps') and config['type'] in (7,13):
        from modules24.economy_gacha import mission_data
        packets += mission_data(preview,b'',ctx)
    state.clear(); state.update(preview)
    return [(46, response)] + packets


def stage_inner_report(state, req_bytes, ctx):
    # Telemetry acknowledgement; battle rewards remain controlled by StageEnd.
    list(iter_fields(req_bytes))
    return [(132, b'\x08\x00')]


def buff_effects(state, req_bytes, ctx):
    list(iter_fields(req_bytes))
    now = business_clock24.timestamp(ctx)
    body = _uint(1, 0)
    for row in state.get('reward_chips', {}).values():
        if row['until'] > now:
            body += _message_field(2, _uint(1, row['effect']) + _uint(2, row['until']) + _uint(3, 259200))
    return [(577, body)]


def reset_attempts(state, raw, ctx):
    from modules24.economy_gacha import _spend_hcoin
    def reply(code):
        return [(109,_uint(1,code))]
    fields = _fields(raw)
    if len(fields)!=1 or fields[0][:2]!=(1,0):
        return reply(5)
    sid = _scalar(fields,1)
    cfg = ctx['stage_config'](sid)
    if not cfg or sid in ctx.get('weekday_catalog',{}).get('stages',{}) or sid == ctx.get('battle_lab_stage_id'):
        return reply(5)
    if state.get('stage_runtime',{}).get('active'):
        return reply(1)
    rollover_story_attempts(state,ctx)
    stage = next((s for s in state['stage_list'] if s['id']==sid),None)
    if not stage or stage.get('enter_times',0)<cfg['enterTimes']:
        return reply(4)
    used = stage.get('reset_times',0)
    if not 0 <= used < cfg['resetTimes']:
        return reply(3)
    price = ctx['reset_prices'].get(used+1,{})
    cost = int(price.get('Type'+str(cfg['resetCostType']),0))
    if cost<=0:
        return reply(1)
    if cfg['resetType']==0 and not cfg['resetCoinID']:
        main = state['main']
        if not _spend_hcoin(main,cost):
            return reply(2)
        balances = {k:main[k] for k in ('hcoin','free_hcoin','pay_hcoin')}
        sync = (11,encode('GetMainDataRsp',dict(retcode=0,is_all=False,**balances)))
    elif cfg['resetType']==1 and cfg['resetCoinID']:
        item = next((r for r in state['material_list'] if r['id']==cfg['resetCoinID']),None)
        if not item or item['num']<cost:
            return reply(6)
        item['num'] -= cost
        sync = (27,encode('GetEquipmentDataRsp',dict(retcode=0,is_all=False,
                          material_list=[encode('Material',item)])))
    else:
        return reply(1)
    stage.update(enter_times=0,reset_times=used+1)
    update = encode('GetStageDataRsp',dict(retcode=0,is_all=False,stage_list=[encode('Stage',stage)]))
    return [sync,(42,update)] + reply(0)


def revive(state, raw, ctx):
    """SEA 106. Retry reads the accepted count and must not buy another life."""
    from modules24.economy_gacha import _spend_hcoin
    def reply(code, count=0):
        return [(107, _uint(1, code) + _uint(2, count))]
    active = state.get('stage_runtime', {}).get('active')
    if not active or not active.get('stage_id'):
        return reply(4)
    fields = _fields(raw)
    retry = _scalar(fields, 1)
    if len(fields) > 1 or any(n != 1 for n, _, _ in fields) or retry > 1:
        return reply(1)
    used = active.get('revive_times', 0)
    if retry:
        return reply(0 if used else 1, used)
    config = ctx['stage_config'](active['stage_id'])
    if not config or used >= config.get('reviveTimes', 0):
        return reply(3, used)
    prices = ctx.get('revive_prices', {})
    row = prices.get(min(used + 1, max(prices, default=0)))
    key = 'Type' + str(config['reviveCostType'])
    if not row or key not in row:
        return reply(1, used)
    cost = int(row[key])
    main = state['main']
    if not _spend_hcoin(main, cost):
        return reply(2, used)
    active['revive_times'] = used + 1
    fields = {k: main[k] for k in ('hcoin', 'free_hcoin', 'pay_hcoin')}
    return [(11, encode('GetMainDataRsp', dict(retcode=0, is_all=False, **fields)))] + reply(0, used+1)


def register(registry, helpers):
    registry[106] = revive
    registry[108] = reset_attempts
    for cmd, handler in ((41, stage_snapshot), (43, stage_begin), (45, stage_end), (49, update_team), (131, stage_inner_report), (269, update_custom_team), (576, buff_effects)):
        if cmd in registry:
            raise ValueError('duplicate command %s' % cmd)
        registry[cmd] = handler


def load_compat_stage_provider(apk_path):
    from modules24.native_metadata import TABLES
    from modules24.presets_gm import read_native_catalog, _available
    import hashlib
    from pathlib import Path
    with Path(apk_path).open('rb') as stream:
        if hashlib.file_digest(stream, 'sha256').hexdigest() != '41b0dfa3ed7ffb07cee808acab3691c7ada5f28361023b0c88f3b2aa2a2af042':
            raise ValueError('unexpected 2.4 donor APK')
    raw = read_native_catalog(apk_path, (*TABLES, 'stagedata_main', 'stagedata_activity', 'materialdata', 'playerleveldata', 'rewarddata', 'avatarfragmentdata'))
    tables = {}
    for name, (key, lists, integers) in TABLES.items():
        rows = {}
        for source in raw[name]:
            if not _available(source):
                continue
            identity = int(source[key])
            if identity in rows:
                raise ValueError(f'duplicate {name} id {identity}')
            row = {field: [int(x) for x in source[field].split(',') if x] for field in lists}
            row.update({field: int(source[field]) for field in integers})
            rows[identity] = row
        if not rows:
            raise ValueError(f'empty {name}')
        tables[name] = rows
    def lookup(table, identity):
        return tables[table].get(identity)
    stages = {}
    scalar_fields = ('unlockPlayerLevel', 'maxProgress', 'staminaCost', 'enterTimes',
                     'maxAvatarExpReward', 'maxScoinReward', 'reviveTimes', 'reviveCostType')
    for row in raw['stagedata_main'] + raw['stagedata_activity']:
        if not _available(row):
            continue
        identity = int(row['levelId'])
        if identity in stages:
            raise ValueError(f'duplicate stage id {identity}')
        config = {field: int(row[field]) for field in scalar_fields}
        for field in ('resetTimes','resetType','resetCoinID','resetCostType'):
            config[field] = int(row.get(field) or 0)
        config['levelId'] = identity
        config['tags'] = [int(t) for t in row.get('tag','').split(',') if t.isdigit()]
        config['unlockStarNum'] = int(row['unlockStarNum'])
        config['restrictList'] = [int(x) for x in row['restrictList'].split(',') if x]
        config['type'] = int(row['type'])
        config['difficulty'] = int(row.get('difficulty') or 0)
        config['actId'] = int(row.get('actId') or 0)
        for field in ('playerExpReward', 'avatarExpReward', 'scoinReward'):
            config[field] = int(row[field])
        config['challengeRewards'] = [int(part.split(':')[1]) for part in row['challengeList'].split(',') if part and part != '0']
        def display_drop(part):
            values = tuple(int(x) for x in part.split(':'))
            if len(values) == 1:
                return (values[0], 0, 1)
            if len(values) != 3:
                raise ValueError('invalid first display drop')
            return values
        config['firstDisplayDropList'] = [display_drop(part)
                                          for part in row['firstDisplayDropList'].split(',') if part]
        config['displayDropList'] = [int(part) for part in row['displayDropList'].split(',') if part and int(part)]
        config['preLevelID'] = [int(x) for x in row['preLevelID'].split(',') if x]
        config['challengeCount'] = len([x for x in row['challengeList'].split(',') if x and x != '0'])
        stages[identity] = config
    if not stages:
        raise ValueError('empty stage catalog')
    materials = {int(row['ID']): row for row in raw['materialdata'] if _available(row)}
    weapons = {int(row['ID']): row for row in raw['weapondata'] if _available(row)}
    stigmata = {int(row['ID']): row for row in raw['stigmatadata'] if _available(row)}
    fragments = {int(row['ID']): row for row in raw['avatarfragmentdata'] if _available(row)}
    fragment_avatars = {}
    for row in raw['avatardata']:
        if not _available(row):
            continue
        fragment_id = int(row['avatarFragmentID'])
        if fragment_id in fragments:
            if fragment_id in fragment_avatars:
                raise ValueError('ambiguous avatar fragment mapping')
            fragment_avatars[fragment_id] = row
    player_levels = {int(row['level']): row for row in raw['playerleveldata'] if _available(row)}
    avatar_levels = {int(row['level']): row for row in raw['avatarleveldata'] if _available(row)}
    rewards = {int(row['RewardID']): row for row in raw['rewarddata'] if _available(row)}

    def stage_available(state, config):
        # Compatibility policy: progression and player level are checked by stage_begin.
        return True

    stage_available.snapshot_read_only = True

    def stage_plan(state, config, stage):
        """1.9 first-display compatibility policy, not historical drop RNG."""
        level = state['main']['level']
        if level not in player_levels:
            raise ValueError('invalid captain level')
        plan = []
        for item_id, level, count in config['firstDisplayDropList']:
            matches = [table for table in (materials, weapons, stigmata, fragments) if item_id in table]
            if len(matches) != 1:
                raise ValueError('OPEN ambiguous first-clear item metadata')
            if matches[0] is fragments and item_id not in fragment_avatars:
                raise ValueError('missing avatar fragment mapping')
            row = matches[0][item_id]
            if matches[0] is weapons or matches[0] is stigmata:
                level = level or 1
            if count <= 0:
                raise ValueError('invalid first-clear display quantity')
            plan.append({'item_id': item_id, 'level': level, 'num': count,
                         'rarity': int(row['rarity']), 'is_equip_drop': False})
        return plan
    def stage_settle(state, config, active, drops, challenges):
        from proto24 import varint
        from modules24.native_missions import split_inventory_reward, defer_inventory
        stage = next(row for row in state['stage_list'] if row['id'] == config['levelId'])
        main = state['main']
        old_challenges = set(stage.get('challenge_index_list', []))
        messages = []
        for index in challenges:
            if index in old_challenges:
                continue
            reward = rewards[config['challengeRewards'][index]]
            fields = ('RewardExp', 'RewardStamina', 'RewardSkillPoint', 'RewardFriendPoint', 'RewardDutyPoint')
            if any(int(reward[k]) for k in fields) or any(int(reward[f'RewardItem{i}ID']) for i in range(1, 6)):
                raise ValueError('OPEN unsupported challenge reward')
            amount = int(reward['RewardHCoin'])
            main['hcoin'] = main.get('hcoin', 0) + amount
            main['free_hcoin'] = main.get('free_hcoin', 0) + amount
            gold = int(reward['RewardSCoin'])
            credited = business_clock24.credit_scoin(main, gold)
            if credited < gold:
                defer_inventory(state, [], gold - credited)
            reward_wire = (b'\x10' + varint(credited) if gold else b'') + b'\x18' + varint(amount)
            messages.append(b'\x08' + varint(index) + b'\x12' + varint(len(reward_wire)) + reward_wire)
        def add_exp(target, amount, rows, limit, captain=False):
            level, exp = target['level'], target.get('exp', 0) + amount
            if level not in rows or level > limit:
                raise ValueError('invalid stored level')
            while level < limit and exp >= int(rows[level]['exp']):
                needed = int(rows[level]['exp'])
                if needed <= 0 or level + 1 not in rows:
                    raise ValueError('invalid level table')
                exp -= needed
                level += 1
                if captain:
                    business_clock24.credit_scoin(main, int(rows[level]['scBonus']))
                    main['stamina'] += int(rows[level]['staminaBonus'])
            if level == limit and exp:
                exp = min(exp, int(rows[level]['exp']))
            target.update(level=level, exp=exp)
        previous_level = main['level']
        credited_scoin = business_clock24.credit_scoin(main, config['scoinReward'])
        add_exp(main, config['playerExpReward'], player_levels, max(player_levels), True)
        if main['level'] != previous_level:
            from server24 import ensure_equipment_capacity
            ensure_equipment_capacity(state)
        avatar_limit = int(player_levels[main['level']]['avatarLevelLimit'])
        for avatar in state['avatar_list']:
            if avatar['avatar_id'] in active['avatar_id_list']:
                add_exp(avatar, config['avatarExpReward'], avatar_levels, avatar_limit)
        # Preflight uses a disposable copy. Only a committed win persists overflow.
        inventory = {'shop_materials': materials, 'shop_weapons': weapons,
                     'shop_stigmata': stigmata, 'gacha_avatar_fragments': fragment_avatars,
                     'gacha_fragment_rows': fragments}
        items = [(item['item_id'], item['level'], item['num']) for item in drops]
        for identity, level, count in items:
            tables = [t for t in (materials, weapons, stigmata, fragments) if identity in t]
            if len(tables) != 1:
                raise ValueError('OPEN unsupported drop type')
            table = tables[0]
            if table is fragments and identity not in fragment_avatars:
                raise ValueError('missing avatar fragment mapping')
            if (table is weapons or table is stigmata) and not 1 <= level <= int(table[identity]['maxLv']):
                raise ValueError('invalid equipment level')
        actual, deferred, _ = split_inventory_reward(state, {'items': items}, inventory)
        defer_inventory(state, deferred)
        for identity, level, count in actual['items']:
            matches = [table for table in (materials, weapons, stigmata, fragments) if identity in table]
            if len(matches) != 1:
                raise ValueError('OPEN unsupported drop type')
            if matches[0] is fragments:
                from modules24.economy_gacha import _grant_avatar_item
                _grant_avatar_item(state, (identity, level, count),
                                   {'gacha_avatar_fragments': fragment_avatars, 'gacha_fragment_rows': fragments})
            elif matches[0] is materials:
                matches = [x for x in state['material_list'] if x['id'] == identity]
                if len(matches) > 1:
                    raise ValueError('duplicate material')
                row = matches[0] if matches else {'id': identity, 'num': 0}
                row['num'] += count
                if row['num'] > int(materials[identity]['quantityLimit']):
                    raise ValueError('material limit exceeded')
                if not matches:
                    state['material_list'].append(row)
            else:
                target = 'weapon_list' if matches[0] is weapons else 'stigmata_list'
                if level < 1 or level > int(matches[0][identity]['maxLv']):
                    raise ValueError('invalid equipment level')
                if len(state['weapon_list']) + len(state['stigmata_list']) + count > main['equipment_size_limit']:
                    raise ValueError('equipment capacity exceeded')
                used = {x['unique_id'] for key in ('weapon_list', 'stigmata_list') for x in state[key]}
                uid = max(used, default=0) + 1
                for _ in range(count):
                    if uid >= 2**32:
                        raise ValueError('equipment uid exhausted')
                    state[target].append({'unique_id': uid, 'id': identity, 'level': level, 'exp': 0})
                    uid += 1
        return {'player_exp_reward': config['playerExpReward'], 'avatar_exp_reward': config['avatarExpReward'],
                'scoin_reward': credited_scoin, 'challenge_list': messages}
    def stage_preflight(state, config, stage, plan, avatars):
        """Check the maximum first-clear award on a disposable account copy."""
        if not any(row['id'] == config['levelId'] for row in state['stage_list']):
            state['stage_list'].append(stage)
        stage_settle(state, config, {'first_clear': not stage.get('is_done', False), 'avatar_id_list': avatars},
                     plan, list(range(config['challengeCount'])))
        from server24 import AccountState
        AccountState._validate(state)
    def stage_config(identity):
        return stages.get(identity)
    stage_config.stage_configs = stages
    stage_config.daily_story_ids = frozenset(sid for sid, cfg in stages.items()
                                             if cfg['type'] == 1 and cfg['difficulty'] in (2, 3))
    stage_config.daily_attempt_ids = stage_config.daily_story_ids | frozenset(
        sid for sid,cfg in stages.items() if cfg['resetTimes']>0)
    stage_config.chapter_catalog = {'stagedata_main': raw['stagedata_main']}
    return lookup, stage_config, stage_available, stage_plan, stage_settle, stage_preflight
