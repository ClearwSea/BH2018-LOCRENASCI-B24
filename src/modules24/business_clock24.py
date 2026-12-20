"""SEA offline economy limits and Beijing 04:00 business periods."""
from datetime import date, datetime, time, timedelta, timezone
import time as wall_clock

BEIJING = timezone(timedelta(hours=8))
DAY_START = time(4)
DAY_TIME_OFFSET = 4 * 3600
SCOIN_LIMIT = 100_000_000
FRIENDS_POINT_LIMIT = 100_000
SKILL_POINT_LIMIT = 50


def timestamp(ctx=None, override=None):
    ctx = ctx or {}
    source = ctx.get(override, ctx.get('business_now', wall_clock.time))
    return int(source() if callable(source) else source)


def request_context(ctx=None):
    """Use one wall-clock instant for every step of a request."""
    now = timestamp(ctx)
    result = {**(ctx or {}), 'business_now': now}
    result.setdefault('weekday_now', lambda: now)
    return result


def recover_stamina(state, ctx, *, start_overflow=True):
    """Persist the next tick outside the wire-format main record.

    A legacy zero countdown has no known start time. Start one interval now.
    Only advance an existing deadline by whole periods, even after a restart.
    """
    main = state['main']
    levels = (ctx or {}).get('growth_catalog', {}).get('playerleveldata', {})
    row = levels.get(main.get('level'))
    if not row or not row.get('stamina') or 'stamina' not in main:
        return None
    cap = int(row['stamina'])
    period = int(main.get('stamina_recover_config_time') or 360)
    if cap <= 0 or period <= 0:
        return None
    now = timestamp(ctx)
    due = state.get('stamina_next_at')
    overflow = 0
    if main['stamina'] < cap:
        if type(due) is not int or due <= 0 or due > now + max(3600, period):
            left = int(main.get('stamina_recover_left_time', 0))
            due = now + (left if 0 < left <= period else period)
        if now >= due:
            ticks = 1 + (now - due) // period
            overflow = max(0, main['stamina'] + ticks - cap)
            main['stamina'] = min(cap, main['stamina'] + ticks)
            due += ticks * period
        if main['stamina'] < cap:
            state.pop('dorm_overflow_at', None)
            state['stamina_next_at'] = due
            return min(period, due - now)
    dorm = state.get('dormitory', {})
    grade = dorm.get('facility_levels', {}).get('9', 1)
    config = ctx['growth_catalog'].get('dormitoryfacilityleveldata', {}).get((9, grade))
    if config and (due or 'dorm_overflow_at' in state or start_overflow):
        # Accumulate fractional recovery separately. Never convert an existing
        # over-cap balance from a potion or the save editor.
        if main['stamina'] >= cap and not state.get('stamina_next_at'):
            due = state.get('dorm_overflow_at', now + period)
            overflow = max(0, 1 + (now - due) // period)
            due += overflow * period
        state['dorm_overflow_at'] = due if due and now < due <= now + max(3600, period) else now + period
        if overflow:
            dorm = state.setdefault('dormitory', {})
            limit = int(config['OperationReward'])
            saved = dorm.get('store_stamina', 0)
            if saved < limit:
                gain, fraction = divmod(dorm.get('overflow_fraction', 0) +
                                        overflow * int(config['OperationTime']), 100)
                dorm['store_stamina'] = min(limit, saved + gain)
                dorm['overflow_fraction'] = fraction if saved + gain < limit else 0
    state.pop('stamina_next_at', None)
    main['stamina_recover_left_time'] = 0
    return 0


def business_date(now=None):
    local = datetime.fromtimestamp(timestamp() if now is None else now, BEIJING)
    return (local - timedelta(seconds=DAY_TIME_OFFSET)).date()


def today(ctx=None, override=None):
    ctx = ctx or {}
    configured = ctx.get(override) if override else None
    day = configured() if callable(configured) else configured
    if day is None:
        return business_date(timestamp(ctx))
    if type(day) is not date:
        raise ValueError('invalid business date')
    return day


def week_start(day):
    return day - timedelta(days=day.weekday())


def start_timestamp(day):
    return int(datetime.combine(day, DAY_START, BEIJING).timestamp())


def retained_date(saved, day, *, legacy=False):
    """Keep the latest earned business day during a device clock rollback."""
    if not saved:
        return day
    previous = date.fromisoformat(saved)
    return max(previous, day)


def validate_editor_resources(values):
    caps = {'stamina': 999, 'skill_point': SKILL_POINT_LIMIT, 'friends_point': FRIENDS_POINT_LIMIT,
            'mcoin': 0x7fffffff}
    for key, cap in caps.items():
        if values.get(key, 0) > cap:
            raise ValueError(f'{key} 超过上限 {cap}')


def clamp_scoin(value):
    if type(value) is not int or value < 0:
        raise ValueError('invalid scoin balance')
    return min(SCOIN_LIMIT, value)


def credit_scoin(main, amount):
    """Credit the available portion and return the actual increase."""
    if type(amount) is not int or amount < 0:
        raise ValueError('invalid scoin credit')
    before = clamp_scoin(main.get('scoin', 0))
    main['scoin'] = clamp_scoin(before + amount)
    return main['scoin'] - before


def minimum_equipment_capacity(level, equipment_count):
    if type(level) is not int or level < 1:
        raise ValueError('invalid player level')
    return max(500 + (level - 1) * 20, equipment_count + 100)
