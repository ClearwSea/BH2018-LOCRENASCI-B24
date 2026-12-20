"""SEA offline Abyss settlement and per-act client checkpoints."""
from copy import deepcopy

from proto24 import iter_fields
from modules24 import modes_social as modes, economy_gacha as economy
from modules24.battle_stage import _uint as u, _message_field as msg
from modules24.player_actions import scalars

MODULE_NAME = 'abyss24'
HANDLED_CMDS = (145,147,929,931,1201)


def checkpoint(state,raw,ctx,cmd):
    runtime = state.get('stage_runtime',{})
    if cmd == 931:
        act = scalars(raw,(1,)).get(1,0)
        record = runtime.get('client_data',{}).get(str(act))
        if not record:
            return 1,b''
        return 0,u(2,act)+msg(3,record['text'].encode())
    fields = {}
    for n,w,v in iter_fields(raw):
        if n in fields or n not in (1,2,3) or w != (2 if n==3 else 0):
            return 1,b''
        fields[n] = v
    sid,act = fields.get(1,0),fields.get(2,0)
    if bool(sid)==bool(act):
        return 2,b''
    active = runtime.get('active')
    if not active or active.get('kind') or 'fingerprint' not in active:
        return 3,b''
    stage = active['stage_id']
    config = ctx['stage_config'](stage)
    native = (config or {}).get('actId',0)
    if (sid and sid!=stage) or (act and native!=act):
        return 2,b''
    key = str(native or stage)
    data = fields.get(3)
    if data is None or len(data)>65536:
        return 1,b''
    text = data.decode('utf8')
    records = runtime.setdefault('client_data',{})
    if text:
        records[key] = dict(stage_id=stage,text=text)
    elif records.get(key,{}).get('stage_id')==stage:
        del records[key]
    return 0,b''


def inventory(current,tag,include_zero=False):
    # Native UI removes zero-count slots until the next drop. Keep balances
    # authoritative in both modes. use() enforces peace before any debit.
    visible = ((int(k),v) for k,v in current.get('items',{}).items())
    return b''.join(msg(tag,u(1,k)+u(2,v)) for k,v in visible if v or include_zero)


def first_item(current,ctx,floor):
    from modules24.abyss_sim24 import award
    if award(current,current['group'],floor,ctx):
        return [(152,inventory(current,1,True))]
    return []


def drop_wire(current,ctx,floor):
    from modules24.abyss_sim24 import award
    from proto24 import encode
    if floor in current['claimed_floors']:
        return b''
    preview = {k:current.get(k,0) for k in ('drops','ordinary_drops')}
    if not award(preview,current['group'],floor,ctx):
        return b''
    item = preview['item_grants'][0][2]
    return msg(4,encode('DropItem',dict(item_id=item,num=1,level=1,
                                       rarity=int(ctx['abyss_items'][item]['rarity']))))


def use(state,current,ctx,raw):
    from server24 import account_uid
    q = scalars(raw,(1,2))
    item,target = q.get(1),q.get(2,0)
    spec = ctx['abyss_items'].get(item)
    from modules24.abyss_sim24 import OPEN_ITEMS
    if not spec or item not in OPEN_ITEMS:
        return 1,b'',[]
    from modules24 import abyss_war24 as war
    uid = account_uid(state)
    directed = item in (*war.BOMBS,*war.WEAK)
    if (not directed and target not in (0,uid)) or (current.get('peace') and item in war.HOSTILE):
        return 4,b'',[]
    if current.get('active'):
        return 3,b'',[]
    items = current.get('items',{})
    key = str(item)
    if items.get(key,0) <= 0:
        return 2,b'',[]
    now = current['world_time']
    if directed:
        error = war.strike(current,uid,uid,target,item,ctx)
        if error:
            return error,b'',[]
    else:
        target = uid
        if item in war.TRAPS:
            traps = current.setdefault('traps',{})
            floor = str(max(1,current['progress']))
            if floor in traps:
                return 7,b'',[]
            traps[floor] = dict(src=uid,item=item,at=now)
        elif item==70015:
            if war.hidden(current,now):
                return 7,b'',[]
            war.protect(current,now,int(spec['paramTime']),item)
        else:
            effects = current.setdefault('effects',{})
            if key in effects:
                return 7,b'',[]
            effects[key] = int(spec['paramIntMin'])
        if item!=70015:
            war.expose(current)
    war.report(current,uid,target,item)
    items[key] -= 1
    current.setdefault('uses',[]).append(dict(item=item,target=target,at=current['world_time']))
    body = u(2,target)+u(3,current.get('cooldowns',{}).get(str(target),0))+u(4,item)+u(5,current['group'])
    return 0,body,[(152,inventory(current,1,True))]+war.updates(current,uid)


def result(state,saved,ctx):
    from server24 import account_uid
    group = ctx['endless_groups'][saved['group']]
    bots = modes._endless_opponents(account_uid(state),saved,group,saved['end'])
    rank = 1+sum((-p,t)<(-saved['progress'],saved['progress_time']) for _,_,p,t in bots)
    kind = 1 if rank<=int(group['promoteRank']) else 3 if rank>=int(group['demoteRank']) else 2
    reward = int(group[('prototeRewardID','normalRewardID','demoteRewardID')[kind-1]])
    return rank,kind,reward


def next_group(state,saved,ctx,default):
    groups = ctx['endless_groups']
    old = groups.get(saved['group'])
    if not old or not old.get('promoteRank'):
        return int(default['groupLevel'])
    kind = 2
    if saved.get('max_progress'):
        rank,kind,rid = result(state,saved,ctx)
        saved['placement'] = [rank,kind,rid]
    target = saved['group']+{1:1,2:0,3:-1}[kind]
    group = groups.get(target)
    if not group or group['playerGroup']!=old['playerGroup']:
        group = old
    while int(group['playerGroup'])<int(default['playerGroup']):
        nxt = groups.get(int(group['nextGroupLevel']))
        if not nxt or int(nxt['playerGroup'])<=int(group['playerGroup']):
            break
        group = nxt
    return int((group if group['playerGroup']==default['playerGroup'] else default)['groupLevel'])


def rank_grant(state,ctx,rid):
    reward = dict(ctx['resolve_reward'](rid),medal_now=modes._endless_period(ctx)[2])
    return economy._grant(state,reward,ctx)


def last(state,current,ctx,automatic):
    history = state.get('endless_history',[])
    # A full inventory may have deferred the preceding payout.
    pending = next((s for s in history if s.get('placement') and not s.get('paid')),None)
    saved = pending or (history[-1] if history and not automatic else None)
    if not saved or not saved.get('max_progress') or saved['end']>current['begin'] or saved['group'] not in ctx['endless_groups']:
        return 2,b'',[]
    rank,kind,rid = saved.get('placement') or result(state,saved,ctx)
    body = (u(2,saved['begin'])+u(3,saved['group'])+u(4,rank)+u(5,saved['progress'])+
            u(6,kind)+u(7,rid))
    sync = []
    if rid and not saved.get('paid'):
        wire,sync = rank_grant(state,ctx,rid)
        saved['reward_wire'] = wire.hex()
    saved['paid'] = True
    if saved.get('reward_wire'):
        body += msg(8,bytes.fromhex(saved['reward_wire']))
    return 0,body+u(9,current['group']),sync


def base(state,current,ctx):
    paid = current.get('reward_progress',0)
    due = [(floor,rid) for group,floor,rid in ctx['abyss_rewards']
           if group==current['group'] and paid<floor<=current['max_progress']]
    if not due:
        return 2,b'',[]
    body = u(2,due[-1][0])
    snapshots = {}
    special = []
    for floor,rid in due:
        wire,updates = economy._grant(state,ctx['resolve_reward'](rid),ctx)
        for packet in updates:
            if packet[0] in (11,25,27):
                snapshots[packet[0]] = packet
            else:
                special.append(packet)
        body += msg(3,wire)+u(4,rid)
    current['reward_progress'] = due[-1][0]
    return 0,body,list(snapshots.values())+special


def dispatch(state,raw,ctx,cmd,automatic=False):
    work = deepcopy(state)
    sync = []
    try:
        if cmd in (929,931):
            code,body = checkpoint(work,raw,ctx,cmd)
        elif cmd!=147 and raw:
            code,body = 1,b''
        else:
            joined = work.get('endless_runtime')
            if cmd!=145 and (not joined or joined['begin']<modes._endless_period(ctx)[0]):
                return [(cmd+1,u(1,9 if cmd==147 else 3))]
            current,_,_ = modes._endless_state(work,ctx)
            if cmd==145:
                code,body,sync = last(work,current,ctx,automatic)
            elif cmd==147:
                code,body,sync = use(work,current,ctx,raw)
            else:
                code,body,sync = base(work,current,ctx)
    except (ValueError,OverflowError,IndexError):
        code,body,sync = 1,b'',[]
    if not code:
        state.update(work)
    elif automatic:
        return []
    return sync+[(cmd+1,u(1,code)+body)]


def register(registry,helpers):
    for cmd in HANDLED_CMDS:
        registry[cmd] = lambda state,raw,ctx,cmd=cmd: dispatch(state,raw,ctx,cmd)
