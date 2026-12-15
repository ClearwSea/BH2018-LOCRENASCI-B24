"""B24 season simulation. Forecasts never commit inventory or clock changes."""
from math import ceil
from random import Random

# Ordinary clears rotate through local interaction supplies between milestones.
SUPPLIES = (70002,70003,70013,70014,71003,70015,70016,71002,70018,71008,70019,70020,70021)
OPEN_ITEMS = (70001, 70008, *SUPPLIES)
OPEN_KEYS = frozenset(map(str, OPEN_ITEMS))
PERSONALITIES = (
    ('佛系', 25, .23, .85), ('普通', 30, .05, 1), ('保级', 15, .10, 1.6),
    ('冲榜', 15, .01, 1.9), ('复仇', 10, .35, 1.45), ('偷榜', 5, .72, 1.4),
)


def tick(current, now, session):
    begin, end = current['begin'], current['end']
    last = current.get('world_time', begin)
    if not begin <= last < end:
        last = begin
    current['world_time'] = max(last, now)
    current.setdefault('interaction_time', 0)
    sample = current.get('interaction_sample_time')
    if session is None:
        current.pop('interaction_session', None)
        current.pop('interaction_sample_time', None)
    elif current.get('interaction_session') != session or type(sample) is not int:
        current.update(interaction_session=session, interaction_sample_time=current['world_time'])
    elif now > sample:
        if now - sample <= 120:
            current['interaction_time'] += now - sample
        current['interaction_sample_time'] = now
    return current['world_time']


def award(owner, group, floor, ctx):
    # One local item per newly cleared floor. Use type 1 milestones and the
    # preceding ordinary display band between them. No server drop weights.
    first = ctx.get('abyss_first', {})
    ordinary = ctx.get('abyss_ordinary', {})
    if (group, floor) in first:
        source, display = 'first', first[group, floor]
    else:
        source = 'ordinary'
        display = next((ordinary[group, n] for n in range(floor, 0, -1)
                        if (group, n) in ordinary), '')
    choices = [k for k in display.split(',') if k in OPEN_KEYS
               and int(k) in ctx.get('abyss_items', {})]
    if not choices:
        return False
    counter = 'drops' if source == 'first' else 'ordinary_drops'
    index = owner.get(counter, 0)
    key = choices[index % len(choices)]
    if source == 'ordinary' and index:
        extra = SUPPLIES[(index-1) % len(SUPPLIES)]
        if extra in ctx['abyss_items']:
            key = str(extra)
    owner[counter] = index + 1
    items = owner.setdefault('items', {})
    items[key] = items.get(key, 0) + 1
    owner.setdefault('item_grants', []).append([floor, source, int(key)])
    return True


def roster(uid, current, group):
    from modules24.modes_social import _endless_seed as seed, _endless_bot_names, _INFINITE_LEADERS
    begin, end, gid = current['begin'], current['end'], current['group']
    cap = int(group['maxLevel'])
    if current.get('roster_key') == [uid, begin, end, gid, cap] and len(current.get('bots', ())) == 19:
        return current['bots']
    infinite = int(group.get('groupHardLevel', 0)) == 7
    legacy = 7 if infinite else gid
    names = Random(seed(uid, begin, legacy, 'names')).sample(_endless_bot_names(), 19)
    if infinite:
        names[:3] = _INFINITE_LEADERS
    bots = []
    for i, name in enumerate(names):
        rng = Random(seed(begin, legacy, uid, i))
        goal, pace = rng.randint(min(4, cap), cap), rng.uniform(.35, .95)
        roll = Random(seed(begin, gid, uid, i, 'personality')).randrange(100)
        for style, weight, login, curve in PERSONALITIES:
            if roll < weight:
                break
            roll -= weight
        if not current.get('simulation'):
            # Preserve the exact old projection for a season already in progress.
            login, curve = 0, 1
        elif style == '偷榜':
            pace = .9 + .1 * pace
        if current.get('simulation'):
            # Fixed GM values never reroll a roster or change its pace.
            base = max(1, int(float(group.get('baseHardLevel', 1))))
            climate = current.get('climate', {}).get(str(gid), base)
            pace *= max(.8, min(1.25, (climate/base)**.35))
        duration = (end - begin) * pace
        schedule = [begin + ceil(duration * (login + (1-login)*(n/goal)**curve))
                    for n in range(1, goal+1)]
        if infinite and i < 3:
            schedule = [begin - 3 + i] * cap
        bots.append(dict(uid=900000000+i, name=name, personality=style, schedule=schedule,
                         claimed_floors=[], items={}))
    return bots


def project(bot, current, now):
    # Replay only this season's hits. A lost floor takes one local minute to
    # regain. Keep future planned clears behind the recovery queue.
    times = list(bot['schedule'])
    begin = current['begin']
    best, last_hit, remaining = 0, begin, 0
    for event in current.get('target_events', ()):
        if event['target'] != bot['uid'] or not event['loss'] or event['until'] > now:
            continue
        last_hit = event['until']
        reached = sum(t <= last_hit for t in times)
        best = max(best, reached)
        remaining = max(0, reached - event['loss'])
        for i in range(remaining, len(times)):
            times[i] = max(times[i], last_hit + 60 * (i - remaining + 1))
    reached = sum(t <= now for t in times)
    stamp = times[reached-1] if reached else begin
    if last_hit > begin and reached == remaining:
        stamp = last_hit
    return dict(progress=reached, progress_time=stamp, max_progress=max(best, reached),
                floor_times=times[:reached], recovery=times[reached:best])


def standings(uid, current, group, now):
    for bot in roster(uid, current, group):
        row = project(bot, current, now)
        yield bot['uid'], bot['name'], row['progress'], row['progress_time'], row['max_progress']


def advance(uid, current, group, now, ctx, *, defer_grants=False):
    gid = current['group']
    key = [uid, current['begin'], current['end'], gid, int(group['maxLevel'])]
    if 'roster_key' in current and current['roster_key'] != key:
        # An editor switch reuses numeric bot IDs across unrelated groups.
        for field in ('target_events','wars','traps','incoming','cooldowns','revenge','summit_granted'):
            current.pop(field,None)
        current.pop('updates',None)
    bots = roster(uid, current, group)
    current.update(bots=bots, simulation=1, roster_key=key)
    for bot in bots:
        bot.update(project(bot, current, now))
    if not defer_grants:
        grant_bots(current,ctx)


def grant_bots(current,ctx):
    gid = current['group']
    for bot in current['bots']:
        # The save editor supplies only the level tables. Let the first full
        # server request settle those clears instead of recording empty grants.
        if not ctx.get('abyss_items') or not ctx.get('abyss_ordinary'):
            continue
        if not bot.get('interaction_stock'):
            # AB1/2 captains in the lower brackets received strength only.
            # Supplement the newly supported gear once, without reclaiming floors.
            if bot['claimed_floors']:
                for item in (70002,70003,70013,70014):
                    if item in ctx['abyss_items']:
                        bot['items'].setdefault(str(item),1)
            bot['interaction_stock']=1
        for floor in range(len(bot['claimed_floors']) + 1, bot['max_progress'] + 1):
            award(bot, gid, floor, ctx)
            bot['claimed_floors'].append(floor)
