"""Local account operations for the 2.4 client. Mutations run on a detached account."""
from copy import deepcopy
import secrets

from proto24 import encode, decode, iter_fields, varint
from modules24 import avatar_equip as gear, economy_gacha as economy, business_clock24 as clock
from modules24.battle_stage import _uint as u
from modules24.island24 import _main_push

MODULE_NAME = 'player_actions'
msg = gear._msg


def scalars(raw, allowed):
    out = {}
    for n,w,v in iter_fields(raw):
        if w or n in out or n not in allowed or v > 0xffffffff:
            raise ValueError('unexpected or duplicate field')
        out[n] = v
    return out


def stack(state, mid):
    return next((r for r in state['material_list'] if r['id']==mid), None)


def consume(state, mid, count):
    row = stack(state,mid)
    if not row or not 0 < count <= row['num']:
        return False
    row['num'] -= count
    return True


def inventory(state):
    return gear.equipment_snapshot(state,b'',{})


def ticket(state,raw,ctx):
    req = scalars(raw,(1,2))
    mid, count = req.get(1),req.get(2,0)
    if mid not in (1101,1102,1103,1105) or mid not in ctx['shop_materials']:
        return 2
    if not count:
        return 1
    cost = count*280
    if count + (stack(state,mid) or {}).get('num',0) > int(ctx['shop_materials'][mid]['quantityLimit']):
        return 4
    if not economy._spend_hcoin(state['main'],cost):
        return 3
    try:
        ctx['grant_reward_no_sync'](state,economy._empty_reward([(mid,0,count)]))
    except economy.InventoryFull:
        return 4
    return [_main_push(state),*inventory(state)],u(2,mid)+u(3,count)+u(4,cost)


def toggle(state,raw,ctx):
    q = scalars(raw,(1,2,3))
    aid,sid,sub = (q.get(i) for i in (1,2,3))
    if not any(a['avatar_id']==aid and a.get('star') for a in state['avatar_list']):
        return 2
    catalog = ctx['growth_catalog']
    if str(sid) not in catalog['avatardata'][aid]['skillList'].split(','):
        return 3
    spec = catalog['avatarsubskilldata'].get(sub)
    skills = state.get('avatar_skills',{}).get(str(aid),[])
    target = next((r for s in skills if s['skill_id']==sid for r in s['sub_skill_list']
                   if r['sub_skill_id']==sub and r.get('level',0)>0),None)
    if not target or not spec or int(spec['skillId'])!=sid:
        return 4
    if spec['skillToggle']!='1':
        return 5
    target['is_mask'] = not target.get('is_mask',False)
    return [(25,gear._snapshot(state))],b''


def sell_fragments(state,raw,ctx):
    parts = list(iter_fields(raw))
    if not 1 <= len(parts) <= len(ctx['gacha_fragment_rows']):
        return 1
    seen = set()
    total = 0
    for n,w,v in parts:
        if (n,w)!=(1,2):
            return 1
        q = scalars(v,(1,2))
        mid,count = q.get(1),q.get(2,0)
        info = ctx['gacha_avatar_fragments'].get(mid)
        if not info or mid in seen or not count:
            return 1
        seen.add(mid)
        avatar = next((a for a in state['avatar_list'] if a['avatar_id']==int(info['avatarID'])),None)
        if not avatar or avatar.get('fragment',0)<count:
            return 2
        price = int(ctx['gacha_fragment_rows'][mid]['sellPriceBase'])
        if price<=0:
            return 1
        total += price*count
        avatar['fragment'] -= count
    if state['main']['scoin']+total>clock.SCOIN_LIMIT:
        return 1
    state['main']['scoin'] += total
    return [_main_push(state),(25,gear._snapshot(state))],u(2,total)


def trials(state,ctx):
    now = clock.timestamp(ctx)
    return {int(k):end for k,end in state.get('trial_expiry',{}).items() if end>now}


def trial_blob(sample,end,first=False):
    return u(1,sample)+u(2,end)+u(3,int(first))


def activate(state,raw,ctx):
    sample = scalars(raw,(1,)).get(1)
    spec = ctx['avatarsampledata'].get(sample)
    if not spec or spec['type']!='1' or int(spec['during'])<=0:
        return 4
    if sample in trials(state,ctx):
        return 2
    mid = int(spec['materialID'])
    material = ctx['shop_materials'].get(mid)
    use = ctx['material_uses'].get(int(material['useID'])) if material else None
    if not use or use['useType']!='6' or int(use['paraStr'])!=sample:
        return 4
    if state['main']['level']<max(int(use['useMin'] or 0),state.get('config',{}).get('trial_avatar_player_min_level',0)):
        return 5
    if not consume(state,mid,1):
        return 3
    end = clock.timestamp(ctx)+int(spec['during'])
    state.setdefault('trial_expiry',{})[str(sample)] = end
    blob = trial_blob(sample,end,True)
    return [*inventory(state),(686,u(1,0)+msg(2,blob)+u(3,0))],msg(2,blob)


def owned(state,kind):
    return {r['id']:r for r in state.get(kind+'_list',[])}


def medal(state,raw,ctx):
    q = scalars(raw,(1,2,3))
    op,on,off = (q.get(i,0) for i in (1,2,3))
    current = state['main'].get('on_medal_id',0)
    if op not in (1,2) or (op==2 and (on or not off)):
        return 1
    if current!=off:
        return 4
    if op==1:
        item = owned(state,'medal').get(on)
        if not item or on not in ctx['medaldata']:
            return 2
        if 0 < item.get('end_time',0) <= clock.timestamp(ctx):
            return 3
    state['main']['on_medal_id'] = on
    return [_main_push(state)],u(2,op)+u(3,on)+u(4,off)


def frame(state,raw,ctx):
    fid = scalars(raw,(1,)).get(1)
    if fid!=0 and (fid not in owned(state,'frame') or fid not in ctx['framedata']):
        return 1
    state['main']['use_frame_id'] = fid
    return [_main_push(state)],u(2,fid)


def query(state,raw,ctx,cmd):
    refresh = []
    if cmd==549:
        ids = decode('GetMedalDataReq',raw).get('medal_id_list',[])
        full = not ids or ids==[0]
        medals = owned(state,'medal')
        active = {i:r for i,r in medals.items() if not r.get('end_time') or r['end_time']>clock.timestamp(ctx)}
        if state['main'].get('on_medal_id') in medals.keys()-active.keys():
            state['main']['on_medal_id'] = 0
            refresh.append(_main_push(state))
        card = state.get('card',{})
        if 'medal_id_list' in card:
            card['medal_id_list'] = [i if i in active else 0 for i in card['medal_id_list']]
        rows = [u(1,i)+u(2,r.get('end_time',0)) for i,r in active.items() if full or i in ids]
    else:
        if raw:
            return [(cmd+1,u(1,1))]
        full = True
        if cmd==685:
            rows = [trial_blob(i,t) for i,t in trials(state,ctx).items()]
        else:
            rows = [u(1,i) for i in owned(state,'frame')]
    return [(cmd+1,u(1,0)+b''.join(msg(2,row) for row in rows)+u(3,int(full)))] + refresh


def wish_set(state,ctx):
    theme = economy._theme(state,ctx,3)
    if theme:
        for sid,r in ctx.get('wishingwellset',{}).items():
            ids = {int(r['idEquip'+str(i)]):int(r['levelEquip'+str(i)]) for i in (1,2,3)}
            if set(ids)==set(theme[1][1:]):
                used = state.get('wish_counts',{}).get(str(sid),0)
                return sid,r,ids,max(0,int(r['maxWishingTimes'])-used)


def wish_data(state,ctx):
    config = wish_set(state,ctx)
    if not config:
        return b''
    sid,r,ids,left = config
    return msg(6,u(1,left)+u(2,sid)+u(3,int(r['costMaterialID']))+
               u(4,int(r['costNum']))+u(5,int(r['equipNumNeed'])))


def wish(state,raw,ctx):
    config = wish_set(state,ctx)
    if not config:
        return 1
    sid,r,ids,left = config
    if not left:
        return 4
    target = kind = None
    costs = {}
    for n,w,v in iter_fields(raw):
        if (n,w)==(1,0) and target is None:
            target = v
        elif (n,w)==(3,0) and kind is None:
            kind = v
        elif (n,w)==(2,2):
            pair = scalars(v,(1,2))
            mid,num = pair.get(1),pair.get(2,0)
            if mid not in ids or mid in costs or not num:
                return 2
            costs[mid] = num
        else:
            return 1
    if kind!=3 or target not in ids or target in costs or sum(costs.values())!=int(r['equipNumNeed']):
        return 2
    worn = {a.get(slot) for a in state['avatar_list'] for slot in gear.SLOTS.values()}
    worn.update(gear.protected_gear(state,4))
    # The other loadout is still equipped when its mode is inactive.
    story = state.get('extra_progress',{})
    inactive = story.get('sets',{}).get(str(1-story.get('mode',0)),{})
    for slots in inactive.values():
        worn.update(slots[1:])
    removed = []
    for mid,count in costs.items():
        copies = [x for x in state['stigmata_list'] if x['id']==mid]
        usable = [x for x in copies if x['unique_id'] not in worn and not x.get('is_protected')
                  and x['level']<=ids[mid] and not x.get('title_level') and not x.get('title_exp') and not x.get('exp')
                  and not x.get('is_affix_identify') and str(x['unique_id']) not in state.get('stigmata_affixes',{})]
        if len(copies)<=count or len(usable)<count:
            return 2
        removed.extend(sorted(usable,key=lambda x:(x['level'],x['unique_id']))[:count])
    if not consume(state,int(r['costMaterialID']),int(r['costNum'])):
        return 3
    high = max(x['unique_id'] for x in state['stigmata_list'])
    for x in removed:
        state['stigmata_list'].remove(x)
    reward,_ = ctx['grant_reward_no_sync'](state,economy._empty_reward([(target,ids[target],1)]))
    new = state['stigmata_list'][-1]
    new['unique_id'] = max(new['unique_id'],high+1)
    if new['unique_id']>0xffffffff:
        return 1
    state.setdefault('wish_counts',{})[str(sid)] = int(r['maxWishingTimes'])-left+1
    deletion = b''.join(msg(2,varint(x['unique_id'])) for x in removed)
    return [(28,deletion),*inventory(state)],u(2,target)+msg(3,reward)+u(4,kind)


def title(state,raw,ctx,cmd):
    values = {}
    items = None
    for n,w,v in iter_fields(raw):
        if n==2 and w==2 and cmd==324 and items is None:
            items = list(iter_fields(v))
        elif w==0 and (n==1 or (cmd==328 and n==2)) and n not in values:
            values[n] = v
        else:
            return 1
    uid = values.get(1)
    item = next((x for x in state['stigmata_list'] if x['unique_id']==uid),None)
    if not item:
        return 2
    meta = ctx['growth_catalog']['stigmatadata'].get(item['id'])
    if not meta or meta['canRefine']!='1' or not item.get('is_affix_identify',True):
        return 1
    if state['main']['level']<state.get('config',{}).get('stigmata_title_open_level',0):
        return {324:5,326:6,328:7,330:5}[cmd]
    level = item.get('title_level',0)
    exp = item.get('title_exp',0)
    target = level+1 if cmd in (324,326) else values.get(2,level)
    levels = ctx['affix_titlelevel']
    if cmd==328 and (2 not in values or target<=level):
        return 6
    if target not in levels:
        return {324:3,326:5,328:6,330:1}[cmd]
    spec = levels[target]
    need = int(spec['breakExpNeed'])
    if cmd==324:
        if exp>=need:
            return 3
        if not items:
            return 4
        used = set()
        for n,w,v in items:
            if (n,w)!=(1,2):
                return 4
            desc = scalars(v,(1,2,3))
            mid,count = desc.get(2),desc.get(3,0)
            gain = int(ctx['shop_materials'].get(mid,{}).get('AffixTitleExp',0))
            if desc.get(1)!=1 or mid in used or gain<=0 or not consume(state,mid,count):
                return 4
            used.add(mid)
            exp += count*gain
        if exp>need:
            return 3
        item['title_exp'] = exp
    else:
        if cmd==326 and exp<need:
            return 3
        mode = {326:'Break',328:'Inherit',330:'Reset'}[cmd]
        recipe = {326:'breakMaterialNeed',328:'inheritItemNeed',330:'resetItemNeed'}[cmd]
        for part in spec[recipe].split(','):
            mid,count = map(int,part.split(':'))
            if not consume(state,mid,count):
                return 4 if cmd==326 else 3
        coins = int(spec.get(mode.lower()+'NeedCoin',0))
        if state['main']['scoin']<coins:
            return 4
        state['main']['scoin'] -= coins
        options = []
        for pair in spec['randomAffixTitleBy'+mode].split(','):
            tid,weight = map(int,pair.split(':'))
            if weight>0 and int(ctx['affixtitle'].get(tid,{}).get('quality',0))==target:
                options.append((tid,weight))
        if not options:
            return 1
        roll = secrets.randbelow(sum(w for _,w in options))
        for tid,weight in options:
            if roll<weight:
                item.update(title_level=target,title_exp=exp if cmd==330 else 0,title_id=tid)
                break
            roll -= weight
    return [_main_push(state),*inventory(state)],b''


def island_events(state,raw,ctx):
    if raw:
        return 1
    from modules24.island24 import ensure_cabin_list
    event = state.setdefault('island_story',{})
    day = clock.retained_date(event.get('day'),clock.today(ctx))
    if event.get('day')!=day.isoformat():
        event.update(day=day.isoformat(),offers={},done=[])
    if not event.get('issued')==event['day']:
        rooms = {r['type'] for r in ensure_cabin_list(state,ctx) if r['level']>0}
        roles = {int(ctx['growth_catalog']['avatardata'][a['avatar_id']]['roleID'])
                 for a in state['avatar_list'] if a.get('star') and a['avatar_id'] in ctx['growth_catalog']['avatardata']}
        candidates = []
        for eid,r in ctx['randomhappeningdata'].items():
            # Only permanent, all-day island events with a single position condition.
            if (r['eventType']!='1' or r['dailyLimitType']!='1' or
                    str(day.isoweekday()) not in r['dailyLimitData'].split(',') or
                    (r['startTime'],r['endTime'])!=('00:00:00','23:59:59') or
                    (r['preType1'],r['preType2'],r['preType3'])!=('204','0','0') or
                    int(r['roleId']) not in roles or int(r['data1']) not in rooms or
                    eid in event.get('once',[])):
                continue
            plot = ctx['randomplotdata'].get(int(r['plotId']))
            if not plot or not plot['reward'].isdigit() or not plot['finishDialogIdList']:
                continue
            if int(plot['reward']):
                try:
                    ctx['resolve_reward'](int(plot['reward']))
                except KeyError:
                    continue
            candidates.append((not int(plot['reward']),-int(r['priority']),eid))
        taken = set()
        for _,_,eid in sorted(candidates):
            r = ctx['randomhappeningdata'][eid]
            role,pos = r['roleId'],int(r['data1'])
            if role in event['offers'] or pos in taken:
                continue
            event['offers'][role] = eid
            taken.add(pos)
        event['issued'] = event['day']
    body = b''
    for role,eid in event['offers'].items():
        if eid not in event['done']:
            pos = int(ctx['randomhappeningdata'][eid]['data1'])
            body += msg(2,u(1,int(role))+u(2,pos)+u(3,eid))
    return [],body


def finish_event(state,raw,ctx):
    q = scalars(raw,(1,2,3))
    eid,node = q.get(1),q.get(2)
    event = state.get('island_story',{})
    if (event.get('day')!=clock.today(ctx).isoformat() or eid not in event.get('offers',{}).values()
            or eid in event['done'] or q.get(3,0) not in (0,1)):
        return 1
    r = ctx['randomhappeningdata'][eid]
    plot = ctx['randomplotdata'][int(r['plotId'])]
    ends = [int(n) for n in plot['finishDialogIdList'].split(',')]
    if node not in ends and node not in range(1,len(ends)+1):
        return 1
    packets,body = [],b''
    if q.get(3) and int(plot['reward']):
        try:
            reward,packets = economy._grant(state,ctx['resolve_reward'](int(plot['reward'])),ctx)
        except economy.InventoryFull:
            return 1
        body = msg(2,reward)
    event['done'].append(eid)
    if r['repeat']=='0':
        event.setdefault('once',[]).append(eid)
    return packets,body


def unavailable(state,raw,ctx):
    return 1


ACTIONS = {56:unavailable,102:sell_fragments,215:ticket,241:island_events,243:finish_event,
           253:toggle,551:medal,612:wish,680:unavailable,683:activate,692:frame}
QUERIES = (549,685,690)
for _cmd in (324,326,328,330):
    ACTIONS[_cmd] = lambda state,raw,ctx,cmd=_cmd: title(state,raw,ctx,cmd)
HANDLED_CMDS = tuple(ACTIONS)+QUERIES


def dispatch(state,raw,ctx,cmd):
    if cmd in QUERIES:
        return query(state,raw,ctx,cmd)
    candidate = deepcopy(state)
    result = ACTIONS[cmd](candidate,raw,ctx)
    if isinstance(result,int):
        return [(cmd+1,u(1,result))]
    packets,body = result
    state.update(candidate)
    return [*packets,(cmd+1,u(1,0)+body)]


def register(registry,helpers):
    for cmd in HANDLED_CMDS:
        registry[cmd] = lambda state,raw,ctx,cmd=cmd: dispatch(state,raw,ctx,cmd)
