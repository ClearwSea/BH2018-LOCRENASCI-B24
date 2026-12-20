"""SEA 2.4 offline challenge, chronology and mission transactions."""
from copy import deepcopy
from decimal import Decimal
from proto24 import encode, iter_fields
from modules24 import economy_gacha as eco, business_clock24 as clock, avatar_equip as gear
from modules24 import weekday_training as weekday, dormitory24 as dorm
from modules24.battle_stage import _uint as u, _scalar, stage_act_difficulty_snapshot
from modules24.player_actions import scalars, consume, inventory, stack

MODULE_NAME = 'progress24'
HANDLED_CMDS = (117,235,237,239,558,560,636,936,1101,1103,1219,1224,1228)
msg = eco._bytes


def ids(value):
    return [int(x) for x in value.split(',') if x and x!='0']


def stages(state):
    return {r['id']:r for r in state['stage_list'] if r.get('is_done')}


def stars(done,ctx,levels):
    total = 0
    for sid in set(levels).intersection(done):
        cfg = ctx['stage_config'](sid)
        if cfg:
            total += len(set(done[sid].get('challenge_index_list',[])).intersection(range(cfg['challengeCount'])))
    return total


def area_stages(ctx,area):
    return {sid for r in ctx['chronology_catalog']['acts'].values() if int(r['areaId'])==area
            for sid in ids(r['stageIdList'])}


def accessible(state,ctx,chapter):
    row = ctx.get('chronology_catalog',{}).get('chapters',{}).get(chapter)
    return bool(row and state['main']['level']>=int(row['minPlayerLevel']))


def record_clear(state,ctx,active,cfg,fields):
    # Called only on a verified, non-replayed win. Absent hit data is not a no-hit win.
    sid = active['stage_id']
    key = str(sid)
    story = state.setdefault('extra_progress',{})
    tags = cfg.get('tags',[])
    if any(1101<=t<=1106 for t in tags):
        if any(n==15 and w==0 for n,w,_ in fields):
            hits = _scalar(fields,15)
            best = story.setdefault('hits',{})
            best[key] = min(hits,best.get(key,hits))
        for mid in ctx['extra_tasks']:
            task = ctx['roll_conditions'].get(mid)
            if not task or int(task['finishParaInt']) not in tags:
                continue
            way = int(task['finishWay'])
            if way==148 and not set(ids(task['finishParaStr'])).intersection(active['avatar_id_list']):
                continue
            if way in (51,63,148):
                ledger = story.setdefault('counts',{})
                amount = _scalar(fields,12) if way==63 else 1
                ledger[str(mid)] = min(int(task['totalProgress']),ledger.get(str(mid),0)+amount)
    if not story.get('enhance'):
        return
    cat = ctx['chronology_catalog']
    for aid,r in cat['acts'].items():
        if r['EnhanceOn']!='1' or sid not in ids(r['stageIdList']) or aid in story.get('enhanced_acts',[]):
            continue
        chapter = int(cat['areas'][int(r['areaId'])]['chapterId'])
        if not any(int(line['challengeChapterId'])==chapter and state['main']['level']>=int(line['EnhanceUnlockLevel'])
                   for line in cat['lines'].values()):
            continue
        rid = int(r['EnhanceReward'])
        if rid and set(ids(r['stageIdList']))<=stages(state).keys():
            from modules24.native_missions import split_inventory_reward, defer_inventory
            actual, pending, excess = split_inventory_reward(state, ctx['resolve_reward'](rid), ctx)
            reward,_ = ctx['grant_reward_no_sync'](state, actual)
            defer_inventory(state, pending, excess)
            story.setdefault('enhanced_acts',[]).append(aid)
            return reward


def extra_value(state,ctx,done,mid,task):
    story = state.get('extra_progress',{})
    way = int(task['finishWay'])
    group = ctx['extra_groups'][int(ctx['extra_tasks'][mid]['groupId'])]
    if way==71:
        return stars(done,ctx,area_stages(ctx,int(group['areaID'])))
    if way==123:
        sid = task['finishParaStr']
        return int(int(sid) in done and story.get('hits',{}).get(sid,2**32)<=int(task['finishParaInt']))
    return story.get('counts',{}).get(str(mid),0)


def progress(rows,state,mid,amount,goal):
    row = rows.get(mid)
    if not row:
        row = dict(mission_id=mid,status=2,progress=0)
        state['mission_list'].append(row)
        rows[mid] = row
    if row.get('status')!=5:
        row['progress'] = min(goal,max(row.get('progress',0),amount))
        if row['progress']>=goal:
            row['status'] = 3


def contributions(state,ctx,rows):
    if not ctx.get('growth_catalog'):
        return
    level = state['main']['level']
    for avatar in sorted(dorm._unlocked_qavatars(state,ctx['growth_catalog'])):
        for mid,_ in ctx['roll_tasks'].get(avatar,()):
            task = ctx['roll_conditions'].get(mid)
            linear = ctx['roll_linear'].get(mid)
            if not task or task['finishWay']!='192' or not linear or task.get('IsDelete')=='1':
                continue
            prev = int(linear['PreMissionId'])
            if prev and rows.get(prev,{}).get('status')!=5:
                continue
            if int(linear['MinLevel'])<=level<=int(linear['MaxLevel']):
                amount = state.get('dorm_contributions',{}).get(str(mid),0)
                progress(rows,state,mid,amount,int(task['totalProgress']))


def record_adventure_team(state, ctx, adventure, avatars):
    """Record each regular commission once, including before step 18 opens."""
    counts = adventure.setdefault('completed_by_avatar', {})
    # Only an existing single-avatar challenge can prove participation in
    # older saves. Raw quest totals include other teams and key quests.
    previous = {r['mission_id']:r.get('progress', 0) for r in state['mission_list']}
    for step in ctx.get('steps', {}).values():
        for mid in ids(step['challengeMissionList']):
            row = ctx['roll_conditions'].get(mid)
            if row and row['finishWay'] == '194' and previous.get(mid):
                targets = ids(row['finishParaStr'])
                if len(targets) == 1 and targets[0] in avatars:
                    key = str(targets[0])
                    counts[key] = max(counts.get(key, 0), previous[mid])
    for key in set(map(str, avatars)):
        counts[key] = counts.get(key, 0) + 1


def project_missions(state,ctx):
    rows = {r['mission_id']:r for r in state['mission_list']}
    contributions(state,ctx,rows)
    done = stages(state)
    for mid,entry in ctx['extra_tasks'].items():
        group = ctx['extra_groups'].get(int(entry['groupId']))
        task = ctx['roll_conditions'].get(mid)
        if task and group and accessible(state,ctx,int(group['chapterID'])):
            progress(rows,state,mid,extra_value(state,ctx,done,mid,task),int(task['totalProgress']))
    story = state.get('extra_progress',{})
    statuses = {}
    wire = b''
    for i,step in sorted(ctx['steps'].items()):
        prev = int(step['challengeMissionPreStep'])
        status = 0
        if state['main']['level']>=int(step['stepUnlockLevel']) and (not prev or statuses.get(prev)==3):
            tasks = ids(step['challengeMissionList'])
            for mid in tasks:
                r = ctx['roll_conditions'].get(mid)
                if not r:
                    continue
                way,param = int(r['finishWay']),int(r['finishParaInt'])
                amount = 0
                if way in (5,157):
                    amount = int(param in done)
                elif way==155:
                    amount = int(rows.get(ctx['minute']['graduation'],{}).get('status')==5)
                elif way==185:
                    allowed = set(ids(r['finishParaStr']))
                    amount = sum(w['id'] in allowed for w in state.get('weapon_list',[]))
                elif way==194:
                    adventure = state.get('openworld_runtime',{}).get('adventure',{})
                    counts = adventure.get('completed_by_avatar',{})
                    amount = max((counts.get(str(a),0) for a in ids(r['finishParaStr'])),default=0)
                elif way==94:
                    adventure = state.get('openworld_runtime',{}).get('adventure',{})
                    amount = max(adventure.get('peak',0),adventure.get('level',0))
                elif way==24:
                    amount = max((a.get('star',0) for a in state['avatar_list'] if a['avatar_id']==param),default=0)
                elif way==38:
                    amount = sum(a.get('star',0)>=param for a in state['avatar_list'])
                elif way==104:
                    amount = int(param in state.get('openworld_runtime',{}).get('finished_stories',[]))
                elif way==242:
                    counts = state.get('openworld_runtime',{}).get('adventure',{}).get('counts',{})
                    amount = sum(counts.get(str(i),0) for i in ids(r['finishParaStr']))
                elif way==122:
                    amount = state.get('openworld_runtime',{}).get('event_types',{}).get(str(param),0)
                elif way==243:
                    amount = state.get('openworld_runtime',{}).get('exchange_counts',{}).get(str(param),0)
                elif way==75:
                    amount = state.get('endless_runtime',{}).get('group',0)
                elif way in (150,153):
                    shown = {v for i,r in ctx['activity_rows'].items() if 1601<=i<=1661
                             for sid in ids(r['levelIDList']) for v in (ctx['stage_config'](sid) or {}).get('displayDropList',[])}
                    weapons = ctx['shop_weapons']
                    mains = {weapons[v]['weaponMainID'] for v in shown if v in weapons}
                    worn = {a.get('weapon_unique_id') for a in state['avatar_list']}
                    amount = sum(1 for x in state['weapon_list'] if x['id'] in weapons
                                 and weapons[x['id']]['weaponMainID'] in mains
                                 and (x['unique_id'] in worn if way==150 else int(weapons[x['id']]['rarity'])>=param))
                elif way==154:
                    amount = story.get('fragment_exchange',0)
                elif way in (223,224,225):
                    targets = set(ids(r['finishParaStr']))
                    worn = {a.get(slot) for a in state['avatar_list'] if a['avatar_id']==param for slot in gear.SLOTS.values()}
                    found = set()
                    for kind in ('weapon','stigmata'):
                        for x in state[kind+'_list']:
                            meta = ctx['growth_catalog'][kind+'data'].get(x['id'],{})
                            if (way==223 and x.get('level',0)>=param or way==224 and int(meta.get('rarity',0))>=param
                                    or way==225 and x['unique_id'] in worn):
                                found.add(int(meta.get(kind+'MainID',0)))
                    amount = len(targets & found)
                progress(rows,state,mid,amount,int(r['totalProgress']))
            status = 1
            if tasks and all(rows.get(m,{}).get('status')==5 for m in tasks):
                status = 3 if not int(step['challengeMissionStepReward']) or i in story.get('steps',[]) else 2
        statuses[i] = status
        wire += msg(2,u(1,i)+u(2,status)+u(3,int(i in story.get('bonus',[]))))
    return u(1,int(any(statuses.values())))+wire


def mission_reward_id(state,ctx,mid):
    row = ctx['roll_conditions'].get(mid)
    if not row:
        return None
    if mid in ctx['extra_tasks'] or any(mid in ids(s['challengeMissionList']) for s in ctx['steps'].values()):
        return int(row['rewardId'])
    if row['finishWay']=='192':
        return int(row['rewardId']) if str(mid) in state.get('dorm_contributions',{}) else 0
    return None


def update(state,ctx,raw):
    fields = {}
    for n,w,v in iter_fields(raw):
        if n in fields or n not in range(1,6) or w!=(2 if n==3 else 0):
            return 2
        fields[n] = v
    way,mid = fields.get(1),fields.get(2,0)
    value = fields.get(3,b'').decode('utf8')
    add = fields.get(4,0)
    if way==192:
        if not value.isdecimal() or not 0<add<=0x7fffffff or fields.get(5):
            return 2
        task = int(value)
        spec = ctx['roll_conditions'].get(task)
        if (not spec or spec['finishWay']!='192' or spec['finishParaStr']!=value or int(spec['finishParaInt'])!=mid):
            return 2
        unlocked = dorm._unlocked_qavatars(state,ctx['growth_catalog'])
        avatar = next((a for a in unlocked if any(m==task for m,_ in ctx['roll_tasks'].get(a,()))),None)
        if not avatar:
            return 3
        rows = {r['mission_id']:r for r in state['mission_list']}
        contributions(state,ctx,rows)
        current = rows.get(task,{})
        if not current:
            return 3
        goal = int(spec['totalProgress'])
        amount = current.get('progress',0)+add
        if current.get('status') in (3,5) or amount>goal or not consume(state,mid,add):
            return 3
        progress(rows,state,task,amount,goal)
        state.setdefault('dorm_contributions',{})[value] = amount
        return inventory(state)+eco.mission_data(state,b'',ctx),b''
    # A stage or equipment notification requests a recount, never a free increment.
    if way not in (5,24,38,51,63,71,123,148,157,223,224,225):
        return 2
    if fields.get(5) and fields[5] not in stages(state):
        return 3
    return eco.mission_data(state,b'',ctx),b''

def challenge(state,ctx,cmd,q):
    done = stages(state)
    identity = q.get(1)
    index = q.get(3 if cmd==558 else 2)
    if index not in (1,2,3):
        return 1
    if cmd==558:
        diff = q.get(2)
        cfg = ctx['act_targets'].get((identity,diff))
        catalog = ctx['stage_config'].chapter_catalog
        levels = [int(r['levelId']) for r in catalog['stagedata_main']
                  if int(r['actId'])==identity and int(r['difficulty'])==diff and int(r['chapterId'])>0]
        records = state.setdefault('stage_act_difficulty_list',[])
        item = next((r for r in records if (r['act_id'],r['difficulty'])==(identity,diff)),None)
        if not item:
            item = dict(act_id=identity,difficulty=diff,has_take_challenge_num_index=[])
            records.append(item)
        taken = item['has_take_challenge_num_index']
        echo = u(2,identity)+u(3,diff)+u(4,index)
    else:
        cfg = ctx['activity_targets'].get(identity)
        activity = ctx['activity_rows'].get(identity)
        if not activity or not cfg or cfg['canReset']!='0' or state['main']['level']<int(activity['minPlayerLevel']):
            return 1
        levels = ids(activity['levelIDList'])
        taken = state.setdefault('activity_chests',{}).setdefault(str(identity),[])
        echo = u(2,identity)+u(3,index)
    if not cfg:
        return 1
    if index in taken:
        return 2
    threshold = int(cfg['challengeNum'+str(index)])
    rid = int(cfg['RewardID'+str(index)])
    if threshold<=0 or not rid or stars(done,ctx,levels)<threshold:
        return 3
    reward,sync = eco._grant(state,ctx['resolve_reward'](rid),ctx)
    taken.append(index)
    if cmd==558:
        sync.append((557,encode('GetStageActDifficultyRsp',dict(retcode=0,
                     act_difficulty_list=stage_act_difficulty_snapshot(state,catalog)))))
    else:
        sync += weekday.snapshot(state,b'',ctx)
    return sync,echo+msg(5 if cmd==558 else 4,reward)


def claim(state,ctx,cmd,i):
    story = state.setdefault('extra_progress',{})
    if cmd==237:
        group = ctx['extra_groups'].get(i)
        if not group or not accessible(state,ctx,int(group['chapterID'])) or not int(group['rewardID']):
            return 2
        if i in story.get('groups',[]):
            return 4
        project_missions(state,ctx)
        tasks = {m for m,r in ctx['extra_tasks'].items() if int(r['groupId'])==i}
        if not tasks or not tasks<={r['mission_id'] for r in state['mission_list'] if r.get('status') in (3,5)}:
            return 3
        rid,key = int(group['rewardID']),'groups'
    elif cmd==936:
        cat = ctx['chronology_catalog']
        line = cat['lines'].get(i)
        if not line:
            return 1
        if i in story.get('lines',[]):
            return 3
        chapter = int(line['storyChapterId'])
        areas = {a for a,r in cat['areas'].items() if int(r['chapterId'])==chapter}
        required = {sid for act in cat['acts'].values() if int(act['areaId']) in areas and act['actType']=='1'
                    for sid in ids(act['stageIdList'])}
        if not required or not accessible(state,ctx,chapter) or not required<=stages(state).keys():
            return 2
        rid,key = int(line['storyFinshReward']),'lines'
    else:
        step = ctx['steps'].get(i)
        if not step:
            return 2
        projected = project_missions(state,ctx)
        statuses = [scalars(v,(1,2,3)) for n,w,v in iter_fields(projected) if n==2]
        status = next(r[2] for r in statuses if r[1]==i)
        if cmd==636:
            if status!=2:
                return 3
            rid,key = int(step['challengeMissionStepReward']),'steps'
        else:
            if i in story.get('bonus',[]):
                return 3
            if status!=3:
                return 4
            rid,key = int(step['challengeMissionStepBonus']),'bonus'
    if not rid:
        return 1
    reward,sync = eco._grant(state,ctx['resolve_reward'](rid),ctx)
    story.setdefault(key,[]).append(i)
    if cmd in (636,1228):
        return sync+eco.mission_data(state,b'',ctx),msg(2,reward)
    return sync,u(2,i)+msg(3,reward)


def bind(state,ctx,mode):
    if mode not in (0,1) or state.get('stage_runtime',{}).get('active'):
        return 1
    story = state.setdefault('extra_progress',{})
    current = story.get('mode',0)
    if mode==current:
        return [],u(2,0)+u(3,mode)
    sets = story.setdefault('sets',{})
    source = {str(a['avatar_id']):[a.get(k,0) for k in gear.SLOTS.values()] for a in state['avatar_list']
              if a.get('star') and a.get('weapon_unique_id')}
    sets[str(current)] = source
    target = sets.get(str(mode),source)
    # Old saves may point at gear sold before inactive sets were protected.
    # Clear missing stigmata, keep the current weapon when the old one is gone.
    weapons = {r['unique_id'] for r in state['weapon_list']}
    stigmata = {r['unique_id'] for r in state['stigmata_list']}
    for aid,slots in target.items():
        if aid not in source or len(slots)!=4:
            continue
        if slots[0] not in weapons:
            slots[0] = source[aid][0]
        slots[1:] = [i if i in stigmata else 0 for i in slots[1:]]
    changed = {aid:items for aid,items in target.items() if aid in source and items!=source[aid]}
    for a in state['avatar_list']:
        if str(a['avatar_id']) in changed:
            for key in gear.SLOTS.values():
                a[key] = 0
    for aid,items in changed.items():
        for slot,uid in enumerate(items,1):
            if not uid and slot!=1:
                continue
            result = gear.dress_equipment(state,u(1,int(aid))+u(2,slot)+u(3,uid),ctx)
            if dict(result)[40]!=u(1,0):
                return 1
    story['mode'] = mode
    return [(25,gear._snapshot(state)),*inventory(state)],u(2,len(changed))+u(3,mode)


def handle(state,ctx,cmd,raw):
    if cmd==117:
        return update(state,ctx,raw)
    q = scalars(raw,{558:(1,2,3),560:(1,2),239:(),1101:(),1219:(),1224:()}.get(cmd,(1,)))
    i = q.get(1,0)
    if cmd in (558,560):
        return challenge(state,ctx,cmd,q)
    if cmd in (237,636,936,1228):
        return claim(state,ctx,cmd,i)
    story = state.setdefault('extra_progress',{})
    if cmd==235:
        if i and not accessible(state,ctx,i):
            return 2
        body = b''
        for gid,group in ctx['extra_groups'].items():
            chapter = int(group['chapterID'])
            if (not i or chapter==i) and accessible(state,ctx,chapter):
                body += msg(2,u(1,gid)+u(2,int(gid in story.get('groups',[]))))
        return [],body
    if cmd==1101:
        return [],u(2,int(story.get('mode',0)==1))
    if cmd==1103:
        return bind(state,ctx,i)
    if cmd==1219:
        rollover(state,ctx)
        count = state.get('weekday_refund',0)
        if not count:
            return 2
        held = (stack(state,7034) or {}).get('num',0)
        count = min(count,int(ctx['shop_materials'][7034]['quantityLimit'])-held)
        if count<=0:
            return 3
        ctx['grant_reward_no_sync'](state,eco._empty_reward([(7034,0,count)]))
        state['weekday_refund'] -= count
        return inventory(state),u(2,count)
    if state.get('stage_runtime',{}).get('active'):
        return 1
    key = 'dynamic' if cmd==239 else 'enhance'
    if cmd==1224 and not any(state['main']['level']>=int(r['EnhanceUnlockLevel'])
                             for r in ctx['chronology_catalog']['lines'].values()):
        return 1
    story[key] = not story.get(key,False)
    return [],u(2,int(story[key]))


def rollover(state,ctx):
    from datetime import date
    if not ctx.get('activity_rows'):
        return
    today = date.fromisoformat(weekday._clock(ctx)[1])
    runtime = state.get('weekday_training',{})
    if runtime.get('day')==today.isoformat():
        runtime['level'] = max(runtime.get('level', 0), state['main']['level'])
        return
    if runtime.get('day'):
        prior = date.fromisoformat(runtime['day'])
        if today<prior:
            return  # Never refund the same day twice.
        # Only the last recorded day and naturally open, free attempts count.
        amount = Decimal(0)
        for i,act in ctx['weekday_catalog']['activities'].items():
            row = ctx['activity_rows'].get(i)
            if (row and act['coin_id']==7034 and prior.isoweekday() in act['days'] and
                    runtime.get('level',state['main']['level'])>=act['min_level'] and row['activityCoinEnable']=='1'):
                unused = max(0,act['max_times']-runtime.get('wins',{}).get(str(i),0))
                amount += unused*Decimal(row['activityCoinReturn'])
        amount += Decimal(runtime.get('refund_fraction', '0'))
        state['weekday_refund'] = state.get('weekday_refund',0)+int(amount)
        if amount != int(amount):
            weekday._runtime(state,today.isoformat(),True)['refund_fraction'] = str(amount-int(amount))
    weekday._runtime(state,today.isoformat(),True)['level'] = state['main']['level']


def dispatch(state,raw,ctx,cmd):
    if cmd==1219 and not raw:
        rollover(state,ctx)
    work = deepcopy(state)
    try:
        result = handle(work,ctx,cmd,raw)
    except eco.InventoryFull:
        result = {636:5,1228:6,1219:3}.get(cmd,1)
    if isinstance(result,int):
        return [(cmd+1,u(1,result))]
    packets,body = result
    state.update(work)
    return [*packets,(cmd+1,u(1,0)+body)]


def register(registry,helpers):
    for cmd in HANDLED_CMDS:
        registry[cmd] = lambda state,raw,ctx,cmd=cmd: dispatch(state,raw,ctx,cmd)
