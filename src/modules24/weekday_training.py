"""Local weekday training backed by the SEA 2.4 catalog.

The SEA metadata maps exchange to 259 and temporary opening to 634. Dates in
these historical schedules have expired; this offline mode repeats their weekday
pattern, with a 04:00 UTC+8 business-day boundary.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
import hashlib
import json

from proto24 import iter_fields, varint

MODULE_NAME = 'weekday_training'
HANDLED_CMDS = (125, 259, 634)
ACTIVITY_IDS = (1001, 1002, 1003, 1004, 1005, 1301, 1501, 1511, 1521, 1531, 1541)
DONOR_SHA = '41b0dfa3ed7ffb07cee808acab3691c7ada5f28361023b0c88f3b2aa2a2af042'


def _u(tag, value):
    return varint(tag << 3) + varint(int(value))


def _msg(tag, payload):
    return varint(tag << 3 | 2) + varint(len(payload)) + payload


def load_catalog(path):
    path = Path(path)
    if path.suffix.lower() == '.json':
        raw = json.loads(path.read_text(encoding='utf-8'))
    else:
        from modules24.presets_gm import read_native_catalog
        with path.open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != DONOR_SHA:
                raise ValueError('unexpected 2.4 donor APK')
        raw = read_native_catalog(path, ('weekdayactivity', 'weekdayactivityschedule', 'trainingleveldata'))
    rows = {int(r['weekDayActivityID']): r for r in raw['weekdayactivity'] if int(r['weekDayActivityID']) in ACTIVITY_IDS}
    if set(rows) != set(ACTIVITY_IDS):
        raise ValueError('missing training activities')
    stages, activities = {}, {}
    for identity, row in rows.items():
        levels = [int(x) for x in row['levelIDList'].split(',') if x]
        for sid in levels:
            if sid in stages:
                raise ValueError('duplicate training stage')
            stages[sid] = identity
        schedules = [r for r in raw['weekdayactivityschedule'] if int(r['ActivityId']) == identity and
                     ('overseas' in r['EffectRegionList'].split(',') or 'all' in r['EffectRegionList'].split(','))]
        days = {int(x) for r in schedules for x in r['WeekDayList'].split(',') if x}
        if not levels or not days or not days <= set(range(1, 8)):
            raise ValueError('invalid training schedules')
        activities[identity] = {'stages': levels, 'days': days, 'min_level': int(row['minPlayerLevel']),
                                'max_times': int(row['maxEnterTimes']), 'coin_id': int(row['activityCoinID']),
                                'coin_cost': int(row['activityCoinCost']), 'gold_cost': int(row['OpenScoinCost']),
                                'temporary_open': int(row['temporaryOpenEnable'])}
    if len(stages) != 84:
        raise ValueError('unexpected training stage count')
    return {'activities': activities, 'stages': stages,
            'practice': {int(r['LevelID']): int(r['AvatarID']) for r in raw['trainingleveldata']}}


def _clock(ctx):
    now = int(ctx.get('weekday_now', __import__('time').time)())
    local = datetime.fromtimestamp(now, timezone(timedelta(hours=8)))
    game_day = (local - timedelta(hours=4)).date()
    start = datetime.combine(game_day, datetime.min.time(), tzinfo=local.tzinfo) + timedelta(hours=4)
    return now, game_day.isoformat(), game_day.isoweekday(), int(start.timestamp()), int((start + timedelta(days=1)).timestamp())


def _runtime(state, day, mutate=False):
    saved = state.get('weekday_training', {})
    if not saved.get('day') or saved['day'] < day:
        saved = {'day': day, 'wins': {}, 'opened': {}, 'exchanges': {}}
        if mutate:
            state['weekday_training'] = saved
    return saved


def _is_open(activity, identity, runtime, day_of_week):
    return day_of_week in activity['days'] or str(identity) in runtime.get('opened', {})


def snapshot(state, req_bytes, ctx):
    from modules24.progress24 import rollover
    rollover(state,ctx)
    list(iter_fields(req_bytes))
    catalog = ctx['weekday_catalog']
    now, day, weekday, start, end = _clock(ctx)
    runtime = _runtime(state, day)
    body = _u(1, 0)
    for identity, activity in sorted(catalog['activities'].items()):
        if state['main']['level'] < activity['min_level'] or not _is_open(activity, identity, runtime, weekday):
            continue
        item = _u(1, identity) + b''.join(_u(2, sid) for sid in activity['stages'])
        item += _u(3, runtime.get('wins', {}).get(str(identity), 0))
        item += _u(4, start) + _u(5, end) + _u(6, end)
        item += _u(7, runtime.get('exchanges', {}).get(str(identity), 0)) + _u(12, start)
        if str(identity) in runtime.get('opened', {}):
            item += _u(13, runtime['opened'][str(identity)])
        body += _msg(2, item)
    if ctx.get('minute'):
        from modules24 import minute_training
        if minute_training.is_open(state, ctx['minute']):
            item = _u(1, minute_training.ACTIVITY) + b''.join(_u(2, sid) for sid in ctx['minute']['stages'])
            item += _u(3, 0) + _u(4, start) + _u(5, end) + _u(6, end) + _u(12, start)
            body += _msg(2, item)
    # Keep previously played single-player archives visible without enabling raid schedules.
    played = {r['id'] for r in state['stage_list'] if r.get('is_done')}
    for identity,target in ctx.get('activity_targets',{}).items():
        row = ctx['activity_rows'].get(identity)
        if not row or target['canReset']!='0' or state['main']['level']<int(row['minPlayerLevel']):
            continue
        levels = [int(s) for s in row['levelIDList'].split(',') if s and int(s)]
        if not played.intersection(levels):
            continue
        item = _u(1,identity)+b''.join(_u(2,s) for s in levels)
        item += _u(4,start)+_u(5,end)+_u(6,end)+_u(12,start)
        item += b''.join(_u(11,n) for n in state.get('activity_chests',{}).get(str(identity),[]))
        body += _msg(2,item)
    return [(126, body + _u(3, 1) + _u(4, 0))]


def _request(raw):
    values = {}
    for tag, wire, value in iter_fields(raw):
        if tag in (1, 2):
            if wire != 0 or tag in values or value > 0xffffffff:
                raise ValueError('invalid activity request')
            values[tag] = value
    return values


def _change(state, raw, ctx, opening):
    from modules24.progress24 import rollover
    rollover(state,ctx)
    values = _request(raw)
    cmd = 635 if opening else 260
    identity, count = values.get(1, 0), 1 if opening else values.get(2, 0)
    activity = ctx['weekday_catalog']['activities'].get(identity)
    now, day, weekday, _, _ = _clock(ctx)
    runtime = _runtime(state, day)
    if activity is None or count != 1 or state['main']['level'] < activity['min_level']:
        return [(cmd, _u(1, 1))]
    is_open = _is_open(activity, identity, runtime, weekday)
    key = str(identity)
    if opening:
        if key in runtime.get('opened', {}):
            return [(cmd, _u(1, 3))]  # HAS_OPEN
        if is_open:
            return [(cmd, _u(1, 2))]  # IS_OPEN
        if not activity['temporary_open']:
            return [(cmd, _u(1, 4))]  # VALID_OPEN
    else:
        if not is_open:
            return [(cmd, _u(1, 2))]  # ACTIVITY_NOT_OPEN
        used = runtime.get('wins', {}).get(key, 0)
        limit = activity['max_times'] + runtime.get('exchanges', {}).get(key, 0)
        if used < limit:
            return [(cmd, _u(1, 4))]  # TIMES_NOT_ZERO
    coin = next((r for r in state.get('material_list', []) if r['id'] == activity['coin_id']), None)
    cost, gold = activity['coin_cost'], activity['gold_cost'] if opening else 0
    if coin is None or coin['num'] < cost:
        return [(cmd, _u(1, 5 if opening else 3))]  # MATERIAL_LACK / COIN_LACK
    if state['main']['scoin'] < gold:
        return [(cmd, _u(1, 6))]  # SCOIN_LACK
    preview = deepcopy(state)
    next(r for r in preview['material_list'] if r['id'] == activity['coin_id'])['num'] -= cost
    preview['main']['scoin'] -= gold
    runtime = _runtime(preview, day, True)
    key = str(identity)
    if opening:
        runtime['opened'][key] = now
    else:
        runtime['exchanges'][key] = runtime['exchanges'].get(key, 0) + 1
    packets = [(cmd, _u(1, 0) + (b'' if opening else _u(2, cost)))] + snapshot(preview, b'', ctx)
    sync = ctx.get('stage_sync')
    if callable(sync):
        packets += sync(preview)
    state.clear(); state.update(preview)
    return packets


def exchange(state, raw, ctx): return _change(state, raw, ctx, False)
def open_activity(state, raw, ctx): return _change(state, raw, ctx, True)


def battle_allowed(state, stage_id, ctx):
    catalog = ctx['weekday_catalog']
    identity = catalog['stages'].get(stage_id)
    if identity is None:
        return True
    _, day, weekday, _, _ = _clock(ctx)
    runtime = _runtime(state, day)
    activity = catalog['activities'][identity]
    used = runtime.get('wins', {}).get(str(identity), 0)
    limit = activity['max_times'] + runtime.get('exchanges', {}).get(str(identity), 0)
    return state['main']['level'] >= activity['min_level'] and _is_open(activity, identity, runtime, weekday) and used < limit


def record_win(state, stage_id, ctx):
    identity = ctx['weekday_catalog']['stages'].get(stage_id)
    if identity is None:
        return
    from modules24.progress24 import rollover
    rollover(state,ctx)
    _, day, _, _, _ = _clock(ctx)
    runtime = _runtime(state, day, True)
    key = str(identity)
    runtime['wins'][key] = runtime['wins'].get(key, 0) + 1


def register(registry, helpers):
    for command, handler in ((125, snapshot), (259, exchange), (634, open_activity)):
        if command in registry:
            raise ValueError('duplicate command %s' % command)
        registry[command] = handler
