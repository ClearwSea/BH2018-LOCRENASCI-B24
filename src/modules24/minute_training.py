"""SEA 2.4 女武神集训. One progress source for the map, missions and battle."""
from modules24 import business_clock24
from proto24 import encode, varint

ACTIVITY = 21111
LOCKED, UNLOCK, FINISH = range(3)  # proto.MinuteStage.StageState


def load(raw, missions, rewards):
    from modules24.presets_gm import _available
    activity, = (r for r in raw['weekdayactivity']
                 if int(r['weekDayActivityID']) == ACTIVITY and _available(r))
    constants = {r['name']: int(r['value']) for r in raw['constvaluesclient']
                 if r['name'].startswith('minute_challenge_') and _available(r)}
    graduation = constants['minute_challenge_finish_mission_ID']
    limit, seconds = constants['minute_challenge_max_times'], constants['minute_challenge_cd']
    stages = {}
    tasks = {}
    for row in raw['minutechallengedata']:
        if not _available(row):
            continue
        number, sid, mid, previous, level = (int(row[k]) for k in
            ('ID', 'stageID', 'missionID', 'preID', 'autoUnlockLevel'))
        if sid in stages or mid in tasks or number != len(stages)+1 or previous != number-1:
            raise ValueError('invalid minute training progression')
        stages[sid] = (number, previous, mid, level)
        tasks[mid] = sid
    stage_ids = [int(s) for s in activity['levelIDList'].split(',') if s]
    if (len(stages) != 33 or list(stages) != stage_ids or int(activity['activityType']) != 9
            or graduation in tasks or limit < 1 or seconds < 1):
        raise ValueError('invalid minute training activity')
    tasks[graduation] = stage_ids[-1]
    for mid, sid in tasks.items():
        mission = missions[mid]
        if (mission['type'] != '9' or mission['finishWay'] != '5' or int(mission['finishParaInt']) != sid
                or int(mission['rewardId']) not in rewards or mission['totalProgress'] != '1'):
            raise ValueError(f'invalid minute training mission {mid}')
    return dict(stages=stages, tasks=tasks, graduation=graduation, limit=limit,
                seconds=seconds, min_level=int(activity['minPlayerLevel']))


def is_open(state, config):
    if state['main']['level'] < config['min_level']:
        return False
    taken = {row['mission_id'] for row in state['mission_list'] if row.get('status') == 5}
    return not config['tasks'].keys() <= taken


def completed(state, config):
    # The native old-player rule unlocks rewards once, at the first supported
    # login. Never synthesize battle receipts, stars, drops or claimed rewards.
    initial = state.get('minute_training', {}).get('entry_level', state['main']['level'])
    wins = {row['id'] for row in state['stage_list'] if row.get('is_done') and row.get('progress', 0)}
    earned = {row['mission_id'] for row in state['mission_list'] if row.get('status') in (3, 5)}
    return {n for sid, (n, _, mid, level) in config['stages'].items()
            if sid in wins or mid in earned or 0 < level <= initial}


def eligible(state, config, mid, done=None):
    if state['main']['level'] < config['min_level']:
        return False
    if done is None:
        done = completed(state, config)
    if mid == config['graduation']:
        return len(done) == len(config['stages'])
    return config['stages'][config['tasks'][mid]][0] in done


def synchronize(state, config, existing):
    state.setdefault('minute_training', {'entry_level': state['main']['level']})
    if state['main']['level'] < config['min_level']:
        return
    done = completed(state, config)
    for mid in config['tasks']:
        if mid not in existing:
            existing[mid] = dict(mission_id=mid, status=2, progress=0)
            state['mission_list'].append(existing[mid])
        if existing[mid].get('status') != 5 and eligible(state, config, mid, done):
            existing[mid].update(status=3, progress=1)


def stage_data(state, config):
    opened = is_open(state, config)
    rows = []
    if opened:
        done = completed(state, config)
        for number, prev, _, _ in config['stages'].values():
            status = FINISH if number in done else UNLOCK if not prev or prev in done else LOCKED
            rows.append(varint(8) + varint(number) + varint(16) + varint(status))
    return dict(retcode=0, is_open=opened, stage_list=rows)


def balance(state, config, now):
    saved = state.get('minute_training', {})
    count = saved.get('left', config['limit'])
    due = saved.get('next_at', 0)
    if not 0 <= count <= config['limit'] or (count < config['limit'] and not due):
        raise ValueError('invalid minute training clock')
    if due and now >= due:
        ticks = (now-due) // config['seconds'] + 1
        count = min(config['limit'], count+ticks)
        due += ticks * config['seconds']
    return count, due if count < config['limit'] else 0


def times_data(state, ctx):
    config = ctx['minute']
    # Claiming the final reward closes the entrance, but the current view
    # still owns a timer. A zero balance with no deadline makes it request
    # 644 every frame. Preserve the real clock until the user leaves.
    if state['main']['level'] < config['min_level']:
        left, due = 0, 0
    else:
        left, due = balance(state, config, business_clock24.timestamp(ctx))
    return dict(retcode=0, left_times=left, recover_time=due)


def enter(state, sid, ctx):
    """Consume once, only in the candidate that will commit this battle."""
    config = ctx['minute']
    number, previous, _, _ = config['stages'][sid]
    done = completed(state, config)
    if not is_open(state, config) or number in done or (previous and previous not in done):
        return False
    now = business_clock24.timestamp(ctx)
    count, due = balance(state, config, now)
    if not count:
        return False
    saved = state.setdefault('minute_training', {'entry_level': state['main']['level']})
    saved.update(left=count-1, next_at=due or now+config['seconds'])
    return True


def packets(state, ctx):
    return [(643, encode('GetMinuteStageRsp', stage_data(state, ctx['minute']))),
            (645, encode('GetMinuteTimesRsp', times_data(state, ctx)))]


def changes(before, after, ctx, *, stage_id=None):
    config = ctx['minute']
    if is_open(before, config) != is_open(after, config):
        from modules24.weekday_training import snapshot
        return packets(after, ctx) + snapshot(after, b'', ctx)
    return packets(after, ctx) if stage_id in config['stages'] else []
