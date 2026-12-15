"""Local Endless interaction state. All mutations belong to the account transaction."""
from copy import deepcopy
from modules24.battle_stage import _uint as u, _message_field as msg
from modules24 import abyss_sim24 as sim

ANONYMOUS = (71002,71003,71008)
WEAK = (70002,71002)
BOMBS = (70003,70008,71003,71008)
TRAPS = (70013,70014)
HOSTILE = (*WEAK,*BOMBS,*TRAPS)


def report(s, src, dst, item, kind=1):
    # Native reports resolve both IDs against the roster. Anonymous text only
    # references the recipient. Never store the attacker in public history.
    row = [dst if item in ANONYMOUS else src,dst,item,kind]
    s['wars'] = (s.get('wars',[]) + [row])[-30:]
    s.setdefault('updates',[]).append(row)


def wire(row):
    if row[2] in ANONYMOUS:
        row = [row[1], *row[1:]]
    return b''.join(u(i,n) for i,n in enumerate(row,1))


def hidden(actor, now):
    return actor.get('hidden_until',0) > now


def protect(actor, now, duration, item):
    if actor.get('hidden_until',0) <= now+duration:
        actor.update(hidden_until=now+duration,hidden_item=item)


def summit(actor, cap, when):
    if actor['progress']==cap and not actor.get('summit_granted'):
        actor['summit_granted'] = True
        protect(actor,when,300,70017)


def expose(actor):
    if actor.get('hidden_item')==70015:
        actor['hidden_until']=0


def player_data(s, uid, actor):
    now = s['world_time']
    payload = u(1,uid)+u(2,actor['progress'])+u(3,actor['progress_time'])
    for k,count in actor.get('effects',{}).items():
        expiry = actor.get('weak_until',0) if int(k) in WEAK else 0
        payload += msg(4,u(1,int(k))+u(2,count)+u(3,expiry))
    hide = hidden(actor,now)
    payload += u(5,actor['hidden_until'] if hide else 0)+u(6,actor['max_progress'])
    if actor is s:
        event = s.get('incoming')
        if event:
            payload += msg(7,u(1,event['item'])+u(2,now+max(0,event['deadline']-s['interaction_time'])))
    else:
        for event in s.get('target_events',[]):
            if event['target']==uid and not event.get('done') and now<event['until'] and event['floor']==actor['progress']:
                payload += msg(7,u(1,event['item'])+u(2,event['until']))
    return payload+u(9,actor['hidden_item'] if hide else 0)+u(10,actor.get('reward_progress',0))


def updates(s, uid, *, refresh_self=False):
    rows = s.pop('updates',[])
    ids = {key for row in rows for key in row[:2]}
    if refresh_self:
        ids.add(uid)
    actors = {uid:s, **{b['uid']:b for b in s['bots']}}
    packets = [(151,msg(1,player_data(s,key,actors[key]))) for key in sorted(ids) if key in actors]
    return packets+[(153,msg(1,wire(row))) for row in rows]


def eligible(s, item):
    t = s['interaction_time']
    if s.get('peace') or s.get('active') or t < s.get('safe_until',0):
        return False
    if sum(t-n<3600 for n in s.get('hits',[]))>=2:
        return False
    return item not in BOMBS or (t>=s.get('bomb_after',0) and not s.get('incoming')
                                 and not (item in (70008,71008) and s.get('heavy_sent')))


def hit(s, item):
    t = s['interaction_time']
    s.update(safe_until=t+900,hits=(s.get('hits',[])+[t])[-2:])
    if item in BOMBS:
        s['bomb_after']=t+7200
        if item in (70008,71008):
            s['heavy_sent']=True


def trap(s, uid, floor, actor, when):
    row = s.get('traps',{}).get(str(floor))
    if not row or row['src']==uid or when<row['at'] or hidden(actor,when):
        return
    if actor is s:
        if not eligible(s,row['item']):
            return
        if actor.get('effects',{}).get('70016',0)>0:
            # The trap was spent, but a resisted trap isn't a hit or a
            # successful attack. Don't consume hit quota or report damage.
            del s['traps'][str(floor)]
            return
        hit(s,row['item'])
    del s['traps'][str(floor)]
    report(s,row['src'],uid,row['item'])
    return row['item']


def begin(s, uid):
    buffs = [int(k) for k,v in s.get('effects',{}).items() if v>0]
    item = trap(s,uid,s['progress']+1,s,s['world_time'])
    if item:
        buffs.append(item)
    expose(s)
    return buffs


def settle(s, uid, victory=False):
    pending = s.get('incoming')
    if not pending or s.get('active'):
        return
    expired = pending['deadline'] <= s['interaction_time']
    if not expired and not victory:
        return
    if expired:
        s.update(progress=max(0,s['progress']-pending['loss']),progress_time=s['world_time'],
                 bombed_num=s.get('bombed_num',0)+1)
    report(s,pending['src'],uid,pending['item'],3 if expired else 2)
    del s['incoming']


def strike(s, uid, src, dst, item, ctx):
    now = s['world_time']
    actors = {uid:s, **{b['uid']:b for b in s['bots']}}
    if dst not in actors or dst==src:
        return 4
    attacker, target = actors[src], actors[dst]
    spec = ctx['abyss_items'][item]
    if s.get('peace') or hidden(target,now) or (dst==uid and not eligible(s,item)):
        return 4
    if int(ctx['endless_groups'][s['group']].get('groupHardLevel',0))==7 and 900000000<=dst<=900000002:
        return 4
    if item in BOMBS:
        ranks = sorted(actors,key=lambda i:(-actors[i]['progress'],actors[i]['progress_time'],i))
        delta = ranks.index(dst)-ranks.index(src)
        if item not in ANONYMOUS and not -int(spec['minUseRange'])<=delta<=int(spec['maxUseRange']):
            return 13
        if not target['progress']:
            return 8
        if any(e['target']==dst and not e.get('done') and e['until']>now for e in s.get('target_events',[])):
            return 11
        if now+int(spec['paramTime'])>s['end']:
            return 4
    if attacker.get('cooldowns',{}).get(str(dst),0)>now:
        return 11
    if item in WEAK:
        if target.get('weak_until',0)>now:
            return 7
        target.setdefault('effects',{})[str(item)]=1
        target['weak_until']=now+int(spec['paramTime'])
    else:
        duration = int(spec['paramTime'])
        loss = min(target['progress'],int(spec['paramIntMin']))
        if dst==uid:
            s['incoming']=dict(src=src,item=item,loss=loss,deadline=s['interaction_time']+duration)
        else:
            due = sim.project(target,s,now+duration)['progress']
            s.setdefault('target_events',[]).append(dict(src=src,target=dst,item=item,
                floor=target['progress'],until=now+duration,loss=loss if due==target['progress'] else 0))
    attacker.setdefault('cooldowns',{})[str(dst)] = now+60
    expose(attacker)
    if dst==uid:
        hit(s,item)
    if src==uid and item not in ANONYMOUS:
        target['revenge']=s['interaction_time']+60
    return 0


def act(s, uid, ctx):
    t = s['interaction_time']
    if s.get('peace') or s.get('active') or not s['progress'] or t<s.get('decision_at',30):
        return
    s['decision_at']=t+60
    turn = s.get('turn',0)
    s['turn']=turn+1
    bots = [b for b in s['bots'] if b['progress']]
    if not bots:
        return
    bots = bots[turn%len(bots):]+bots[:turn%len(bots)]
    bots.sort(key=lambda b:b.get('revenge',t+1)>t)
    # Prefer a direct interaction before falling back to an unrelated pair.
    if turn%2==0 or any(b.get('revenge',t+1)<=t for b in bots):
        for b in bots:
            for item in (*BOMBS,*WEAK):
                if b['items'].get(str(item)) and not strike(s,uid,b['uid'],uid,item,ctx):
                    b['items'][str(item)]-=1
                    b.pop('revenge',None)
                    report(s,b['uid'],uid,item)
                    return
    for b in bots:
        src = b['uid']
        revenge = b.get('revenge',t+1)<=t
        if not revenge and turn%4==3:
            floor = str(b['progress'])
            for item in TRAPS:
                if b['items'].get(str(item)) and floor not in s.get('traps',{}):
                    s.setdefault('traps',{})[floor]=dict(src=src,item=item,at=s['world_time'])
                    b['items'][str(item)]-=1
                    report(s,src,src,item)
                    return
        targets = [x['uid'] for x in bots if x is not b]
        for dst in targets:
            for item in (*BOMBS,*WEAK):
                key = str(item)
                if not b['items'].get(key) or strike(s,uid,src,dst,item,ctx):
                    continue
                b['items'][key]-=1
                if dst==uid:
                    b.pop('revenge',None)
                report(s,src,dst,item)
                return


def refresh(s, uid, ctx, previous):
    from modules24 import gm_config24
    now = s['world_time']
    path = ctx.get('gm_config_dir')
    s['peace'] = bool(path and gm_config24.read(path)['abyss_mode']=='peace')
    cap = int(ctx['endless_groups'][s['group']]['maxLevel'])
    if s['peace']:
        s.pop('incoming',None)
        s.pop('traps',None)
        for event in s.get('target_events',[]):
            if not event.get('done') and event['until']>now:
                event.update(done=True,loss=0)
    for actor in [s,*s['bots']]:
        if s['peace'] or (actor is s and actor.get('weak_until',0)<=now):
            for item in WEAK:
                actor.get('effects',{}).pop(str(item),None)
            actor.pop('weak_until',None)
        if actor is s:
            continue
        if s['peace']:
            actor.pop('revenge',None)
        for floor in range(previous.get(actor['uid'],0)+1,actor['progress']+1):
            when=actor['floor_times'][floor-1]
            caught = trap(s,actor['uid'],floor,actor,when)
            if caught or actor.get('weak_until',0)>when:
                # Local bot penalty applies to the next climb, never undo a clear.
                delay = (120 if caught else 0)+(60 if actor.get('weak_until',0)>when else 0)
                for i in range(floor,len(actor['schedule'])):
                    actor['schedule'][i]+=delay
                actor.update(sim.project(actor,s,now))
            for item in WEAK:
                actor.get('effects',{}).pop(str(item),None)
            actor.pop('weak_until',None)
            if floor>=actor['progress']:
                break
        if actor.get('weak_until',0)<=now:
            for item in WEAK:
                actor.get('effects',{}).pop(str(item),None)
            actor.pop('weak_until',None)
        summit(actor,cap,actor['progress_time'])
    for event in s.get('target_events',[]):
        if event.get('done'):
            continue
        bot = next((b for b in s['bots'] if b['uid']==event['target']),None)
        if bot and (now>=event['until'] or (not event['loss'] and bot['progress']>event['floor'])):
            event['done']=True
            src=event.get('src',uid)
            report(s,src,event['target'],event['item'],3 if event['loss'] else 2)
            if src==uid and event['loss']:
                s['burst_bomb_num']=s.get('burst_bomb_num',0)+1
    settle(s,uid)


def heartbeat(account, ctx, session):
    from modules24 import modes_social as modes
    from server24 import account_uid
    begin,_,now = modes._endless_period(ctx)
    old = account.data.get('endless_runtime')
    if not old or old['begin']!=begin or old.get('interaction_session')!=session:
        return []
    if now-old.get('interaction_sample_time',0)<10:
        return []
    candidate = dict(account.data,endless_runtime=deepcopy(old))
    s,_,_ = modes._endless_state(candidate,dict(ctx,abyss_session=session,endless_now=now))
    uid = account_uid(candidate)
    act(s,uid,ctx)
    packets = updates(s,uid)
    account._validate(candidate)
    if account.path is not None:
        account._save(candidate)
    account.data = candidate
    return packets
