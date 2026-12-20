"""Profile handlers backed by the existing SEA main account state."""
from datetime import timedelta
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
from modules24 import business_clock24, abyss_war24 as war
from proto24 import encode, iter_fields, varint

MODULE_NAME = "modes_social"
HANDLED_CMDS = (20, 78, 84, 86, 121, 123, 139, 141, 143, 149, 219, 271, 334, 336, 338, 503, 505, 507, 582, 586, 589, 608, 610, 627, 629, 631)
_SIZE_TAG = re.compile(r"<size=\s*\d*\s*>")


def _profile(state, req_bytes, key, limit, rsp):
    fields = list(iter_fields(req_bytes))
    values = [value for number, wire, value in fields if number == 1 and wire == 2]
    if any(number == 1 and wire != 2 for number, wire, _ in fields):
        raise ValueError("wrong profile field wire type")
    try:
        value = values[-1].decode("utf-8").strip() if values else ""
        if key == "self_desc" and "</size>" in value:
            match = _SIZE_TAG.search(value)
            if match:
                value = value.replace(match.group(), "").replace("</size>", "")
        valid = bool(value) and len(value.encode("utf-16-le")) // 2 <= limit
    except UnicodeError:
        valid = False
    if not valid:
        return [(rsp, b"\x08\x02")]
    main = dict(state["main"])
    main[key] = value
    snapshot = encode("GetMainDataRsp", {"retcode": 0, **main, "is_all": True})
    state["main"][key] = value
    return [(rsp, b"\x08\x00"), (11, snapshot)]


def nickname(state, req_bytes, ctx):
    return _profile(state, req_bytes, "nickname", 8, 21)


def self_desc(state, req_bytes, ctx):
    return _profile(state, req_bytes, "self_desc", 30, 79)









def _endless_period(ctx):
    now = business_clock24.timestamp(ctx, 'endless_now')
    day = business_clock24.business_date(now)
    days_since_open = min(day.weekday(), (day.weekday() - 3) % 7)
    begin = day - timedelta(days=days_since_open)
    end = begin + timedelta(days=3 if begin.weekday() == 0 else 4)
    return business_clock24.start_timestamp(begin), business_clock24.start_timestamp(end), now


ENDLESS_HP_RECOVER_INTERVAL = 2
ENDLESS_HP_RECOVER_STEP = 5
ENDLESS_REVIVE_SECONDS = 60


def _apply_endless_hp_recovery(current, now):
    for row in current.get('hp', ()):
        hp = min(100, max(0, int(row.get('hp_percent', 100))))
        is_die = bool(row.get('is_die', False)) or hp == 0
        recover_at = int(row.get('next_recover_time', 0))
        if is_die:
            if recover_at <= 0:
                row.update(hp_percent=0, is_die=True, next_recover_time=now + ENDLESS_REVIVE_SECONDS)
            elif now >= recover_at:
                row.update(hp_percent=100, is_die=False, next_recover_time=0)
        elif hp < 100:
            if recover_at <= 0:
                row.update(hp_percent=hp, is_die=False, next_recover_time=now + ENDLESS_HP_RECOVER_INTERVAL)
            elif now >= recover_at:
                ticks = 1 + (now - recover_at) // ENDLESS_HP_RECOVER_INTERVAL
                hp = min(100, hp + ticks * ENDLESS_HP_RECOVER_STEP)
                row.update(hp_percent=hp, is_die=False, next_recover_time=0 if hp >= 100 else now + ENDLESS_HP_RECOVER_INTERVAL)
        else:
            row.update(hp_percent=100, is_die=False, next_recover_time=0)


def _endless_state(state,ctx):
    from server24 import account_uid
    from modules24 import abyss_sim24 as sim
    level=state['main']['level'];begin,end,now=_endless_period(ctx)
    player_groups=ctx.get('endless_player_groups');groups=ctx.get('endless_groups')
    if not isinstance(player_groups,dict) or not isinstance(groups,dict): raise ValueError('missing endless catalog')
    matches=[row for row in player_groups.values() if int(row['minPlayerLevel'])<=level<=int(row['maxPlayerLevel'])]
    if len(matches)!=1: raise ValueError('endless level outside native groups')
    tier=int(matches[0]['playerGroup'])
    candidates=[row for row in groups.values() if int(row['playerGroup'])==tier]
    if not candidates: raise ValueError('missing endless group')
    group=min(candidates,key=lambda row:int(row['groupLevel']))
    saved=state.get('endless_runtime')
    if not saved or saved['begin']<begin:
        next_id = int(group['groupLevel'])
        if saved:
            from modules24.abyss24 import next_group
            if saved['group'] in groups:
                sim.advance(account_uid(state),saved,groups[saved['group']],saved['end'],ctx)
            next_id = next_group(state,saved,ctx,group)
            saved.pop('bots',None)
            saved.pop('roster_key',None)
            saved['active'] = None
            state.setdefault('endless_history',[]).append(saved)
        saved={'begin':begin,'end':end,'group':next_id,'progress':0,'max_progress':0,
               'progress_time':begin,'active':None,'hp':[],'claimed_floors':[], 'simulation':1}
        state['endless_runtime']=saved
    if saved['group'] not in groups: saved['group'] = int(group['groupLevel'])
    from modules24.abyss_climate24 import advance
    advance(state, saved, groups)
    now = sim.tick(saved,now,ctx.get('abyss_session'))
    previous = {b['uid']:b['progress'] for b in saved.get('bots',[])}
    sim.advance(account_uid(state),saved,groups[saved['group']],now,ctx,defer_grants=True)
    war.refresh(saved,account_uid(state),ctx,previous)
    sim.grant_bots(saved,ctx)
    _apply_endless_hp_recovery(saved, now)
    return saved,groups[saved['group']],now


# Same maintainer-authored offline roster and seed as the 1.9 simulator.
_INFINITE_LEADERS = ('第二名别凹了？', '差一秒你不凹？', '没第一我睡不着啊！！')


@lru_cache(maxsize=1)
def _endless_bot_names():
    source = Path(__file__).resolve().parents[1] / 'fixtures/endless-bot-names.json'
    names = tuple(json.loads(source.read_bytes())['names'])
    if len(set(names)) < 19 or not all(isinstance(name, str) and name for name in names):
        raise ValueError('invalid Endless opponent name catalog')
    return names


def _endless_seed(*parts):
    return int(sha256(':'.join(map(str, parts)).encode()).hexdigest()[:12], 16)


def _base_opponents(uid,current,group,now):
    return _endless_opponents(uid,dict(current,target_events=[]),group,now)


def _endless_opponents(uid,current,group,now):
    from modules24.abyss_sim24 import standings
    for bot,name,progress,when,_ in standings(uid,current,group,now):
        yield bot,name,progress,when


def _global_endless_group(group, ctx):
    return next((row for row in ctx['endless_groups'].values()
                 if row['playerGroup'] == group['playerGroup'] and row.get('isGlobal') == '1'), None)


def _endless_bot_packets(uid, current, group, now, level, player_tag, brief_tag):
    from modules24.economy_gacha import _u, _bytes
    result = bytearray()
    from modules24.abyss_sim24 import roster, project
    for row in roster(uid,current,group):
        bot_uid,name = row['uid'],row['name']
        bot = war.player_data(current,bot_uid,dict(row,**project(row,current,now)))
        brief = _u(1, bot_uid) + _bytes(2, name.encode('utf-8')) + _u(3, level)
        brief += _u(4, 101) + _u(5, 1) + _u(7, level)
        result.extend(_bytes(player_tag, bot) + _bytes(brief_tag, brief))
    return bytes(result)


def endless_data(state,req_bytes,ctx):
    from modules24.economy_gacha import _u,_bytes
    from server24 import account_uid
    fields=list(iter_fields(req_bytes))
    if any(n!=1 or w!=0 for n,w,v in fields) or len(fields)>1: raise ValueError('invalid endless query')
    try: current,group,now=_endless_state(state,ctx)
    except ValueError as error:
        if str(error)=='endless level outside native groups':return [(140,_u(1,1))]
        raise
    uid=account_uid(state)
    from modules24 import abyss24
    player = war.player_data(current,uid,current)
    current.pop('updates',None)
    result=_u(1,0)+_u(2,int(group['playerGroup']))+_u(3,current['group'])+_u(4,current['begin'])+_u(5,current['end'])+_u(6,current['end'])
    result+=_bytes(7,player)
    main=state['main']; aid=main.get('assistant_avatar_id',0)
    avatar=next((a for a in state['avatar_list'] if a['avatar_id']==aid and a.get('star',0)),None)
    brief=_u(1,uid)+_bytes(2,main.get('nickname','').encode('utf-8'))+_u(3,main['level'])
    if avatar is not None:
        brief+=_u(4,aid)+_u(5,avatar['star'])+_u(7,avatar['level'])+_u(11,avatar.get('dress_id',0))
    result+=_bytes(8,brief)
    result += _endless_bot_packets(uid, current, group, now, main['level'], 7, 8)
    top_group = _global_endless_group(group, ctx)
    top_id = int(top_group['groupLevel']) if top_group else current['group']
    top_count = 20 if top_id == current['group'] else 19
    result+=_u(12,uid)+_u(13,0)+_u(14,0)+_u(17,1)+_u(18,top_id)
    result+=_u(19,top_count)+_u(20,0)+_u(21,1)+_u(22,current.get('burst_bomb_num',0))+_u(23,current.get('bombed_num',0))+_u(25,main['level'])+_u(26,_temperature(group,ctx,current))
    result+=abyss24.inventory(current,9)
    for key,until in current.get('cooldowns',{}).items():
        if until>now:
            result+=_bytes(10,_u(1,int(key))+_u(2,until))
    result+=b''.join(_bytes(11,war.wire(row)) for row in current.get('wars',[]))
    packets = [(140,result)]
    if current.get('items'):
        packets.append((152,abyss24.inventory(current,1,True)))
    if any(s.get('placement') and not s.get('paid') for s in state.get('endless_history',[])):
        packets += abyss24.dispatch(state,b'',ctx,145,automatic=True)
    return packets


def endless_top_group(state, req_bytes, ctx):
    from modules24.economy_gacha import _u
    from server24 import account_uid
    if req_bytes:
        raise ValueError('invalid top Endless group query')
    try:
        current, group, now = _endless_state(state, ctx)
    except ValueError as error:
        if str(error) == 'endless level outside native groups':
            return [(220, _u(1, 1))]
        raise
    top = _global_endless_group(group, ctx)
    if top is None:
        return [(220, _u(1, 1))]
    # Native writer 0x6977c4: player list 2, brief list 3, temperature 5.
    snapshot = {**current, 'group': int(top['groupLevel'])}
    if snapshot['group']!=current['group']:
        snapshot.pop('target_events',None)
    payload = _u(1, 0) + _endless_bot_packets(
        account_uid(state), snapshot, top, now, state['main']['level'], 2, 3)
    return [(220, payload + _u(5, _temperature(top, ctx, current)))]


def endless_begin(state,req_bytes,ctx):
    from copy import deepcopy
    from modules24.economy_gacha import _u
    team=[]
    for n,w,v in iter_fields(req_bytes):
        if n==1 and w==0:team.append(v)
        elif n==2 and w==2:continue
        else:raise ValueError('invalid endless team')
    work=deepcopy(state)
    try: current,group,now=_endless_state(work,ctx)
    except ValueError as error:
        if str(error)=='endless level outside native groups':return [(142,_u(1,1))]
        raise
    owned={a['avatar_id'] for a in work['avatar_list'] if a.get('star',0)}
    if not 1<=len(team)<=3 or len(set(team))!=len(team) or not set(team)<=owned or current['progress']>=int(group['maxLevel']):
        return [(142,_u(1,1))]
    if any(row['avatar_id'] in team and row.get('is_die') for row in current['hp']): return [(142,_u(1,1))]
    retry = current.get('active') is not None
    # A restarted client can select another team for the same unpaid floor.
    # The floor and queued effects remain unchanged until settlement.
    from server24 import account_uid
    from modules24.abyss24 import drop_wire
    uid = account_uid(work)
    buffs = current['active'].get('buffs',[int(k) for k in current.get('effects',{})]) if retry else war.begin(current,uid)
    current['active']={'team':team,'floor':current['progress']+1,'buffs':buffs}
    payload=_u(1,0)+_u(2,current['progress'])+_u(3,current['group'])+_u(6,int(retry))+_u(7,current['max_progress'])
    payload+=drop_wire(current,ctx,current['active']['floor'])
    payload+=b''.join(_u(5,k) for k in buffs)
    payload+=_u(8,0)+_u(9,0)+_u(10,0)+_u(11,1)+_u(13,_temperature(group,ctx,current))
    state.clear();state.update(work)
    return [(142,payload)]+war.updates(current,uid)


def endless_end(state,req_bytes,ctx):
    from copy import deepcopy
    from modules24.economy_gacha import _u
    fields={};hps=[];has_drops=False
    for n,w,v in iter_fields(req_bytes):
        if n in (1,4,6,7) and w==0:fields[n]=v
        elif n==2 and w==2:has_drops=True
        elif n==3 and w==2:
            values=list(iter_fields(v))
            if any(tag not in (1,2,3,4,5) or wire!=0 for tag,wire,_ in values):raise ValueError('invalid endless HP')
            row={tag:value for tag,wire,value in values}
            if len(values)!=len(row) or 1 not in row:raise ValueError('invalid endless HP')
            hps.append(row)
        elif n in (5,8) and w==2:continue
        else:raise ValueError('invalid endless end')
    work=deepcopy(state); current,group,now=_endless_state(work,ctx)
    active=current['active'];status=fields.get(1)
    if not active:
        last=current.get('last_end')
        if last and last['request']==req_bytes.hex():return [(144,bytes.fromhex(last['response']))]
        return [(144,_u(1,1))]
    if status not in (1,2,3,4):
        return [(144,_u(1,1))]
    saved={r['avatar_id']:r for r in current['hp']}
    team_set = set(active['team'])
    for row in hps:
        aid = row[1]
        if aid not in team_set:
            continue
        hp = min(100, max(0, int(row.get(2, 0))))
        sp = min(100, max(0, int(row.get(5, 0))))
        is_die = (hp == 0)
        next_recover = (now + ENDLESS_REVIVE_SECONDS) if is_die else ((now + ENDLESS_HP_RECOVER_INTERVAL) if hp < 100 else 0)
        saved[aid]={'avatar_id':aid,'hp_percent':hp,'sp_percent':sp,
                    'is_die':is_die,'next_recover_time':next_recover}
    current['hp']=list(saved.values())
    reward_changed=False
    if any(k in war.WEAK for k in active.get('buffs',())):
        current.pop('weak_until',None)
    # Resist lasts three cleared floors. Leaving or losing doesn't clear one.
    effects = current.get('effects',{})
    current['effects'] = {k:v-1 for k,v in effects.items() if v>1}
    if status!=1 and effects.get('70016',0)>0:
        current['effects']['70016'] = effects['70016']
    if status==1:
        floor=active['floor'];current['progress']=floor;current['max_progress']=max(current['max_progress'],floor);current['progress_time']=now
        if floor not in current['claimed_floors']:
            # 1.9-compatible local currency reward; native drop-item chain remains separate.
            coin=1000*int(group['playerGroup']); crystal=5 if floor%5==0 else 0
            business_clock24.credit_scoin(work['main'], coin)
            work['main']['hcoin']=work['main'].get('hcoin',0)+crystal
            work['main']['free_hcoin']=work['main'].get('free_hcoin',0)+crystal
            reward_changed=True
    from modules24.abyss24 import drop_wire
    from server24 import account_uid
    uid = account_uid(work)
    current['active']=None
    if status==1:
        war.summit(current,int(group['maxLevel']),now)
    war.settle(current,uid,status==1)
    response=_u(1,0)+_u(2,current['progress'])+_u(3,status)+_u(5,current['group'])+_u(6,fields.get(6,0))+_u(7,0)+_u(8,0)+_u(10,1)
    if reward_changed:
        response+=drop_wire(current,ctx,floor)
        current['claimed_floors'].append(floor)
    current['last_end']={'request':req_bytes.hex(),'response':response.hex()}
    # A failed floor doesn't grant a drop or reload the board. Refresh
    # protection and remaining effects even when no war report was emitted.
    packets=[(144,response)]+war.updates(current,uid,refresh_self=True)
    if reward_changed:
        from modules24.abyss24 import first_item
        packets += first_item(current,ctx,floor)
        from modules24.native_metadata import stage_sync
        packets += [p for p in stage_sync(work) if p[0] in (11,27)]
    state.clear();state.update(work)
    return packets


def endless_hp(state,req_bytes,ctx):
    from modules24.economy_gacha import _u,_bytes
    if list(iter_fields(req_bytes)):raise ValueError('invalid endless HP query')
    try: current,group,now=_endless_state(state,ctx)
    except ValueError as error:
        if str(error)=='endless level outside native groups':return [(150,_u(1,1))]
        raise
    result=_u(1,0)
    for row in current['hp']:
        result+=_bytes(2,_u(1,row['avatar_id'])+_u(2,row['hp_percent'])+_u(3,row['next_recover_time'])+_u(4,int(row['is_die']))+_u(5,row['sp_percent']))
    return [(150,result)]

def openworld_data(state, req_bytes, ctx):
    from modules24.economy_gacha import _u, _bytes
    fields=list(iter_fields(req_bytes))
    if any(n!=1 or w!=0 for n,w,v in fields) or len(fields)>1: raise ValueError('invalid openworld data request')
    kind=fields[0][2] if fields else 0
    if 'openworld_cycles' not in ctx:
        return [(502,_u(1,0)+_u(2,kind)+_u(3,0))]
    world=state.setdefault('openworld_runtime',{'cycle':1,'active':None,'avatars':[]})
    if world['cycle'] not in ctx['openworld_cycles']: raise ValueError('unknown openworld cycle')
    quest=_u(1,1)+_u(2,0)+_u(3,0)+_u(4,0)+_u(6,0)+_u(7,0)+_u(9,1)+_u(10,0)
    payload=_u(1,0)+_u(2,kind)+_u(3,world['cycle'])
    payload+=b''.join(_u(4, identity) for identity in world.get('finished_stories',[]))
    payload+=b''.join(_bytes(5,_u(1,row['story_id'])+_u(2,row['story_progress'])) for row in world.get('current_stories',[]))
    return [(502,payload+_bytes(21,quest))]



def _story_request(req_bytes, progress=False):
    fields=list(iter_fields(req_bytes))
    allowed=(1,2) if progress else (1,)
    if any(n not in allowed or w!=0 for n,w,v in fields) or len({n for n,w,v in fields})!=len(fields):
        raise ValueError('invalid story request')
    values={n:v for n,w,v in fields}
    if 1 not in values or (progress and 2 not in values): raise ValueError('missing story request fields')
    return values


def openworld_story_accept(state, req_bytes, ctx):
    from modules24.economy_gacha import _u
    identity=_story_request(req_bytes)[1]
    story=ctx.get('openworld_stories',{}).get(identity)
    if story is None: return [(504,_u(1,1))]
    world=state.setdefault('openworld_runtime',{'cycle':1,'active':None,'avatars':[]})
    done=world.setdefault('finished_stories',[]); current=world.setdefault('current_stories',[])
    if identity in done: return [(504,_u(1,7))]
    if any(row['story_id']==identity for row in current): return [(504,_u(1,6))]
    previous=[int(x) for x in story['PreStory'].split(',') if x and x!='0']
    if any(x not in done for x in previous): return [(504,_u(1,3))]
    cycle=int(story['Cycle']);config=ctx['openworld_cycles'].get(cycle)
    if config is None or cycle>world['cycle'] or state['main']['level']<int(config['level']): return [(504,_u(1,2))]
    current.append({'story_id':identity,'story_progress':0})
    return [(504,_u(1,0))]


def openworld_story_progress(state, req_bytes, ctx):
    from modules24.economy_gacha import _u
    values=_story_request(req_bytes,True);identity=values[1];progress=values[2]
    story=ctx.get('openworld_stories',{}).get(identity)
    current=next((row for row in state.get('openworld_runtime',{}).get('current_stories',[]) if row['story_id']==identity),None)
    if story is None or current is None: return [(506,_u(1,2))]
    if progress>int(story['MaxCount']): return [(506,_u(1,1))]
    current['story_progress']=max(current['story_progress'],progress)
    return [(506,_u(1,0))]


def openworld_story_reward(state, req_bytes, ctx):
    from copy import deepcopy
    from modules24.economy_gacha import _u,_bytes,_grant
    identity=_story_request(req_bytes)[1]; story=ctx.get('openworld_stories',{}).get(identity)
    if story is None: return [(508,_u(1,1))]
    work=deepcopy(state);world=work.get('openworld_runtime',{})
    current=next((row for row in world.get('current_stories',[]) if row['story_id']==identity),None)
    if current is None: return [(508,_u(1,2))]
    if current['story_progress']!=int(story['MaxCount']): return [(508,_u(1,1))]
    reward=ctx.get('openworld_rewards',{}).get(identity)
    if reward is None: raise ValueError('missing openworld story reward')
    encoded,sync=_grant(work,reward,ctx)
    world['current_stories'].remove(current);world.setdefault('finished_stories',[]).append(identity)
    for cycle,config in sorted(ctx['openworld_cycles'].items()):
        if cycle>world['cycle'] and int(config['needstory']) in world['finished_stories']:
            world['cycle']=cycle
    state.clear();state.update(work)
    return [(508,_u(1,0)+_bytes(2,encoded))]+sync

def openworld_stage(state, req_bytes, ctx):
    from modules24.economy_gacha import _u,_bytes
    if list(iter_fields(req_bytes)): raise ValueError('invalid openworld stage query')
    if 'openworld_cycles' not in ctx: return [(512,_u(1,1))]
    world=state.setdefault('openworld_runtime',{'cycle':1,'active':None,'avatars':[]})
    result=_u(1,0)
    for row in world['avatars']:
        result+=_bytes(2,b''.join(_u(tag,row.get(key,0)) for tag,key in
                                  ((1,'avatar_id'),(2,'hp_percent'),(3,'sp_percent'),(4,'revive_time'))))
    return [(512,result)]


def openworld_begin(state, req_bytes, ctx):
    from modules24.economy_gacha import _u
    team=[];area=0
    for number,wire,value in iter_fields(req_bytes):
        if wire!=0 or number not in (1,2): raise ValueError('invalid openworld team')
        if number==1: team.append(value)
        else: area=value
    catalog=ctx.get('openworld_cycles',{})
    current=state.get('openworld_runtime',{'cycle':1,'active':None,'avatars':[]})
    cycle=catalog.get(current['cycle'])
    if cycle is None or state['main']['level'] < int(cycle['level']): return [(514,_u(1,2))]
    if area!=101: return [(514,_u(1,6))]
    owned={a['avatar_id'] for a in state['avatar_list'] if a.get('star',0)}
    if not 1<=len(team)<=3 or len(set(team))!=len(team) or not set(team)<=owned: return [(514,_u(1,3))]
    if current['active'] and current['active']!={'area_id':area,'avatar_ids':team}: return [(514,_u(1,3))]
    current['active']={'area_id':area,'avatar_ids':team}
    state['openworld_runtime']=current
    return [(514,_u(1,0)+_u(2,0))]


def openworld_end(state, req_bytes, ctx):
    from copy import deepcopy
    from modules24.economy_gacha import _u
    status=None; snapshots=[]
    for n,w,v in iter_fields(req_bytes):
        if n==1 and w==0: status=v
        elif n==4 and w==2:
            fields=list(iter_fields(v))
            if any(tag not in (1,2,3,4) or wire!=0 for tag,wire,_ in fields): raise ValueError('invalid openworld avatar')
            row={tag:value for tag,wire,value in fields}
            if len(row)!=len(fields) or 1 not in row: raise ValueError('invalid openworld avatar')
            snapshots.append(row)
        elif n in (2,5,6) and w==0: continue
        elif n==3 and w==2: continue
        else: raise ValueError('invalid openworld end')
    work=deepcopy(state);world=work.get('openworld_runtime',{});active=world.get('active')
    if not active: return [(516,_u(1,3))]
    if status not in (1,2,3,4): return [(516,_u(1,4))]
    ids=[row[1] for row in snapshots]
    if len(ids)!=len(set(ids)) or not set(ids)<=set(active['avatar_ids']) or any(row.get(k,0)>100 for row in snapshots for k in (2,3)):
        return [(516,_u(1,6))]
    saved={row['avatar_id']:row for row in world['avatars']}
    for row in snapshots:
        current=saved.setdefault(row[1],{'avatar_id':row[1]})
        for tag,key in ((2,'hp_percent'),(3,'sp_percent'),(4,'revive_time')):
            if tag in row:current[key]=row[tag]
    world['avatars']=list(saved.values());world['active']=None
    state.clear();state.update(work)
    return [(516,_u(1,0)+_u(2,status))]

def assistant_avatar(state, req_bytes, ctx):
    from modules24.economy_gacha import _u
    fields=list(iter_fields(req_bytes))
    if len(fields)!=1 or fields[0][0:2]!=(1,0): raise ValueError('invalid assistant avatar')
    aid=fields[0][2]
    if not any(a['avatar_id']==aid and a.get('star',0) for a in state['avatar_list']):
        return [(272,_u(1,1))]
    main=dict(state['main']);main['assistant_avatar_id']=aid
    snapshot=encode('GetMainDataRsp',{'retcode':0,**main,'is_all':True})
    state['main']['assistant_avatar_id']=aid
    return [(272,_u(1,0)),(11,snapshot)]


def reject_card_send(state, req_bytes, ctx):
    # SendPlayerCardMsgRsp (593), retcode tag 1; no mutation.
    from modules24.economy_gacha import _u
    return [(593, _u(1, 1))]


def reject_card_delete(state, req_bytes, ctx):
    # SEA metadata declares no DelPlayerCardMsgRsp; do not invent a command.
    return []


def player_card_change(state, req_bytes, ctx):
    from copy import deepcopy
    from modules24.economy_gacha import _u, _bytes
    kind=None; config=None; slots=[]
    for n,w,v in iter_fields(req_bytes):
        if n==1 and w==0: kind=v
        elif n==3 and w==0: config=v
        elif n==2 and w==2:
            fields=list(iter_fields(v))
            if len(fields)!=2 or any(f[1]!=0 for f in fields) or {f[0] for f in fields}!={1,2}:
                raise ValueError('invalid card slot')
            pair={f[0]:f[2] for f in fields};slots.append((pair[1],pair[2]))
        else: raise ValueError('invalid card request')
    if kind not in (1,2,4) or len({i for i,_ in slots})!=len(slots) or any(i>=3 for i,_ in slots):
        return [(583,_u(1,1))]
    if config is not None and config not in (0,1,2): return [(583,_u(1,1))]
    if kind==4 and slots: return [(583,_u(1,1))]
    owned = ({a['avatar_id'] for a in state['avatar_list'] if a.get('star',0)} if kind==1 else
             {m['id'] for m in state.get('medal_list',[]) if not m.get('end_time') or m['end_time']>business_clock24.timestamp(ctx)})
    if any(target and target not in owned for _,target in slots): return [(583,_u(1,1))]
    card=deepcopy(state['card'])
    if kind in (1,2):
        name='avatar_id_list' if kind==1 else 'medal_id_list'
        values=list(card.get(name,[]))
        values=(values+[0,0,0])[:3]
        for index,target in slots: values[index]=target
        card[name]=values
    if config is not None: card['msg_config']=config
    encoded=_u(1,0)+_u(2,kind)+b''.join(_bytes(3,_u(1,i)+_u(2,t)) for i,t in slots)
    if config is not None: encoded+=_u(4,config)
    state['card']=card
    return [(583,encoded)]

def _grant_signin(state, reward, ctx):
    from modules24.native_missions import split_inventory_reward, defer_inventory
    from modules24.economy_gacha import _grant
    actual, deferred, excess = split_inventory_reward(state, reward, ctx)
    result = _grant(state, actual, ctx)
    defer_inventory(state, deferred, excess)
    return result


def _retry_signin(state, ctx):
    from modules24.native_missions import split_inventory_reward
    # The account transaction commits inventory and remainder together.
    pending = state.get('signin_pending')
    if not pending:
        return []
    from modules24.economy_gacha import _grant
    reward = dict.fromkeys(('exp', 'hcoin', 'stamina', 'skill_point', 'friends_point', 'duty_point'), 0)
    reward.update(items=pending['items'], scoin=pending['scoin'])
    actual, deferred, excess = split_inventory_reward(state, reward, ctx)
    if not actual['items'] and not actual['scoin']:
        return []
    _, sync = _grant(state, actual, ctx)
    if deferred or excess:
        state['signin_pending'] = {'items': deferred, 'scoin': excess}
    else:
        del state['signin_pending']
    return sync


def signin_error(cmd, payload):
    from modules24.economy_gacha import _u
    body = _u(1, 1)
    if cmd in (336, 338):
        try:
            identity = next((v for n, w, v in iter_fields(payload) if (n, w) == (1, 0)), 0)
        except (ValueError, IndexError, StopIteration):
            identity = 0
        body += _u(2, identity)
    return [(cmd + 1, body)]


def _newbie_state(state, ctx):
    day = business_clock24.today(ctx, 'newbie_today')
    today = day.isoformat()
    runtime=state.get('newbie_runtime')
    if runtime is None:
        active=state['main']['level'] <= 15
        runtime={'active':active,'login_days':int(active),'last_login_date':today,
                 'last_take_date':'','taken_days':[],'taken_levels':[]}
        state['newbie_runtime']=runtime
    effective = business_clock24.retained_date(runtime['last_login_date'], day,
                                              legacy=not runtime.get('business_clock'))
    if effective == day:
        runtime['business_clock'] = True
    today = effective.isoformat()
    if runtime['active'] and runtime['last_login_date'] < today:
        runtime['login_days']=min(7,runtime['login_days']+1)
        runtime['last_login_date']=today
    return runtime,today


def newbie_data(state, req_bytes, ctx):
    from modules24.economy_gacha import _u
    if list(iter_fields(req_bytes)): raise ValueError('invalid newbie query')
    if 'newbie_rewards' not in ctx: return [(335,_u(1,0)+_u(2,0))]
    runtime,_=_newbie_state(state,ctx)
    result=_u(1,0)+_u(2,runtime['login_days'])
    result+=b''.join(_u(3,x) for x in runtime['taken_days'])
    result+=b''.join(_u(4,x) for x in runtime['taken_levels'])
    return [(335,result)] + _retry_signin(state, ctx)


def _newbie_claim(state, req_bytes, ctx, kind):
    from copy import deepcopy
    from modules24.economy_gacha import _u, _bytes
    fields=list(iter_fields(req_bytes))
    if len(fields)!=1 or fields[0][0:2]!=(1,0): raise ValueError('invalid newbie claim')
    identity=fields[0][2]; rsp=337 if kind=='day' else 339
    work=deepcopy(state); runtime,today=_newbie_state(work,ctx)
    rewards=ctx.get('newbie_rewards',{})
    taken=runtime['taken_days' if kind=='day' else 'taken_levels']
    valid=(kind,identity) in rewards and identity not in taken
    if kind=='day':
        valid=valid and runtime['active'] and identity <= runtime['login_days'] and identity == len(taken)+1
    else: valid=valid and identity <= work['main']['level']
    if not valid: return [(rsp,_u(1,1)+_u(2,identity))]
    configured=rewards[kind,identity]
    if configured is None: raise ValueError('missing newbie reward configuration')
    encoded,reward_sync=_grant_signin(work,configured,ctx)
    taken.append(identity);taken.sort()
    if kind=='day':runtime['last_take_date']=today
    from modules24.native_metadata import stage_sync
    sync=[packet for packet in reward_sync if packet[0] == 25]
    sync += [packet for packet in stage_sync(work) if packet[0] in (11,27)]
    reply=_u(1,0)+_u(2,identity)+_bytes(3,encoded)
    state.clear();state.update(work)
    return [(rsp,reply)]+sync


def newbie_login_claim(state, req_bytes, ctx): return _newbie_claim(state,req_bytes,ctx,'day')
def newbie_level_claim(state, req_bytes, ctx): return _newbie_claim(state,req_bytes,ctx,'level')

_EXBOSS_ROTATION = ((1001, 201, 3001), (4001, 501, 601), (701, 8001, 9001))


def _temperature(group, ctx, current):
    from modules24 import gm_config24
    directory = ctx.get('gm_config_dir')
    fixed = gm_config24.read(directory)['abyss_temperature'] if directory else None
    # All three native messages share a single integer cache in thousands.
    return fixed // 1000 if fixed is not None else current['climate'][str(group['groupLevel'])]


def _exboss_period(ctx):
    now = business_clock24.timestamp(ctx, 'exboss_now')
    day = business_clock24.business_date(now)
    begin = business_clock24.week_start(day)
    return (business_clock24.start_timestamp(begin),
            business_clock24.start_timestamp(begin + timedelta(days=7)),
            business_clock24.start_timestamp(day))


def _exboss_state(state, ctx):
    begin, end, day = _exboss_period(ctx)
    monsters, configs = ctx.get('exboss_monsters'), ctx.get('exboss_configs')
    if not isinstance(monsters, dict) or not isinstance(configs, dict): raise ValueError('missing ExBoss catalog')
    level = state['main']['level']
    choices = [row for row in configs.values() if int(row['LevelLimitMin']) <= level <= int(row['LevelLimitMax'])]
    if len(choices) != 1: raise ValueError('ExBoss level outside native groups')
    saved = state.get('exboss_runtime')
    if saved and saved['begin'] > begin:
        return saved
    if not saved or saved['begin'] != begin:
        if saved:
            state.setdefault('exboss_history', []).append(saved)
        from modules24 import gm_config24
        directory = ctx.get('gm_config_dir')
        selected = gm_config24.read(directory)['exboss_overrides'].get(str(begin)) if directory else None
        roots = selected or _EXBOSS_ROTATION[((begin - 1794772800) // 604800) % 3]
        if any(root not in monsters for root in roots): raise ValueError('missing ExBoss boss')
        saved = {'begin':begin, 'end':end, 'day':day, 'enter_times':0, 'rank_id':int(choices[0]['ID']),
                 'roots':list(roots), 'bosses':{str(root): {'boss_id':root, 'score':0, 'avatars':[],
                            'weapons':[], 'stigmata':[]} for root in roots}, 'active':None, 'score_rewards':[]}
        state['exboss_runtime'] = saved
    if saved['day'] < day:
        saved['day'], saved['enter_times'] = day, 0
    return saved


def exboss_schedule(state, req_bytes, ctx):
    from modules24.economy_gacha import _u, _bytes
    if list(iter_fields(req_bytes)): raise ValueError('unexpected ExBoss schedule fields')
    if 'exboss_configs' not in ctx or 'exboss_monsters' not in ctx:
        return [(609, _u(1,0)+_u(2,0)+_u(3,0)+_u(4,38)+_bytes(5,b''))]
    begin,end,_ = _exboss_period(ctx)
    return [(609, _u(1,0)+_u(2,begin)+_u(3,end)+_u(4,38)+_bytes(5,b'SpriteOutput/ChapterCover/Event/BookEventMemory'))]


def exboss_info(state, req_bytes, ctx):
    from modules24.economy_gacha import _u, _bytes
    if list(iter_fields(req_bytes)): raise ValueError('unexpected ExBoss info fields')
    if state['main']['level'] < 38 or 'exboss_configs' not in ctx or 'exboss_monsters' not in ctx:
        return [(611, _u(1,2)+_bytes(2,b''))]
    current = _exboss_state(state, ctx)
    info = _u(1,current['enter_times'])+_u(2,0)+_u(3,current['rank_id'])
    for root in current['roots']:
        boss = current['bosses'][str(root)]
        row = _u(1,boss['boss_id'])
        for tag,key in ((3,'avatars'),(4,'weapons'),(5,'stigmata')):
            row += b''.join(_u(tag,item) for item in boss[key])
        row += _u(6,boss['score'])
        info += _bytes(4,row)
    info += _u(5,0)
    return [(611, _u(1,0)+_bytes(2,info))]


def exboss_begin(state, req_bytes, ctx):
    from copy import deepcopy
    from modules24.economy_gacha import _u
    team, boss = [], 0
    for number, wire, value in iter_fields(req_bytes):
        if wire != 0 or number not in (1,2): raise ValueError('invalid ExBoss begin')
        if number == 1: team.append(value)
        else: boss = value
    if state['main']['level'] < 38: return [(630,_u(1,1))]
    work = deepcopy(state); current = _exboss_state(work,ctx)
    owned = {row['avatar_id']:row for row in work['avatar_list'] if row.get('star',0)}
    root = next((r for r in current['roots'] if current['bosses'][str(r)]['boss_id'] == boss),None)
    if root is None or not 1 <= len(team) <= 3 or len(set(team)) != len(team) or any(a not in owned for a in team):
        return [(630,_u(1,1))]
    if current['active']:
        active=current['active']
        return [(630,_u(1,0 if active['team']==team and active['boss']==boss else 1))]
    config=ctx['exboss_configs'][current['rank_id']]
    if current['enter_times'] >= int(config['ChallengeTimes']): return [(630,_u(1,1))]
    weapons=[owned[a].get('weapon_unique_id',0) for a in team]
    stigs=[owned[a].get('stigmata_unique_id_'+str(i),0) for a in team for i in (1,2,3)]
    for other in current['roots']:
        if other == root: continue
        lock=current['bosses'][str(other)]
        if set(team)&set(lock['avatars']) or (set(weapons)-{0})&set(lock['weapons']) or (set(stigs)-{0})&set(lock['stigmata']):
            return [(630,_u(1,1))]
    current['active']={'team':team,'boss':boss,'root':root,'weapons':[v for v in weapons if v],
                       'stigmata':[v for v in stigs if v]}
    current['enter_times'] += 1
    state.clear();state.update(work)
    return [(630,_u(1,0))]


def exboss_end(state, req_bytes, ctx):
    from copy import deepcopy
    from modules24.economy_gacha import _u, _bytes, _grant
    fields = {}
    for number, wire, value in iter_fields(req_bytes):
        if number == 3 and wire == 2: continue
        if number not in (1,2,4,5) or wire != 0: raise ValueError('invalid ExBoss end')
        fields[number] = value
    status,boss,score = fields.get(1),fields.get(4),fields.get(5,0)
    if state['main']['level'] < 38: return [(632,_u(1,1))]
    work=deepcopy(state); current=_exboss_state(work,ctx); active=current['active']
    if not active:
        last=current.get('last_end')
        if last and last['request'] == req_bytes.hex(): return [(632,bytes.fromhex(last['response']))]
        return [(632,_u(1,1))]
    if status not in (1,2,3,4) or boss != active['boss']:
        return [(632,_u(1,1))]
    notifications=[]
    avatar_before=deepcopy(work.get('avatar_list', []))
    if status == 1:
        meta=ctx['exboss_monsters'].get(boss)
        if meta is None: raise ValueError('missing ExBoss monster')
        row=current['bosses'][str(active['root'])]
        row.update(score=max(row['score'],score),avatars=active['team'],weapons=active['weapons'],stigmata=active['stigmata'])
        next_boss=int(meta['BossNextId'])
        if next_boss and next_boss not in ctx['exboss_monsters']: raise ValueError('missing next ExBoss monster')
        row['boss_id']=next_boss or boss
        total=sum(r['score'] for r in current['bosses'].values())
        for reward in sorted(ctx['exboss_rewards'],key=lambda x:x['score']):
            if reward['config'] != current['rank_id'] or reward['score'] > total or reward['id'] in current['score_rewards']: continue
            if reward['reward'] is None: raise ValueError('missing ExBoss score reward')
            encoded,_ = _grant(work,reward['reward'],ctx)
            notifications.append(_bytes(1,encoded)); current['score_rewards'].append(reward['id'])
    current['active']=None
    response = _u(1,0)+_u(2,status)+_u(3,boss)
    current['last_end'] = {'request':req_bytes.hex(),'response':response.hex()}
    packets=[(632,response)]
    if notifications:
        from modules24.native_metadata import stage_sync
        packets += [(633,b''.join(notifications))]
        if work.get('avatar_list', []) != avatar_before:
            from modules24.avatar_equip import _snapshot
            packets.append((25, _snapshot(work)))
        packets += [x for x in stage_sync(work) if x[0] in (11,27)]
    state.clear();state.update(work)
    return packets

def _mail_key(identity, kind):
    from modules24.economy_gacha import _u
    return _u(1, identity) + _u(2, kind)


def _mail_wire(mail):
    from modules24.economy_gacha import _u, _bytes
    reward = mail['reward']
    attachment = b''.join(_bytes(1, _u(1, identity) + _u(2, level) + _u(3, count))
                          for identity, level, count in reward.get('items', []))
    attachment += b''.join(_u(tag, reward.get(key, 0)) for tag, key in
                           ((2, 'hcoin'), (3, 'scoin'), (4, 'stamina'), (5, 'exp'), (6, 'exp_convert_scoin')))
    wire = _mail_key(mail['id'], mail['type'])
    for tag, key in ((3, 'title'), (4, 'content'), (5, 'sender')):
        wire += _bytes(tag, mail.get(key, '').encode('utf-8'))
    wire += _u(6, mail.get('time', 0)) + _bytes(7, attachment) + _u(8, int(mail.get('claimed', False)))
    wire += _u(9, mail.get('expire_time', 0))
    return wire


def _mail_index(state, now):
    # Keep expired rows in the save. Both list and claim use the same cutoff.
    rows = state.get('mail_list', [])
    index = {(row['id'], row['type']): row for row in rows}
    if len(index) != len(rows):
        raise ValueError('duplicate mail key')
    return {key: row for key, row in index.items()
            if not row.get('expire_time') or row['expire_time'] > now}


def _has_attachment(row):
    reward = row.get('reward', {})
    return reward.get('items') or any(reward.get(k, 0) for k in
           ('scoin', 'hcoin', 'stamina', 'exp', 'skill_point', 'friends_point'))


def mail_data(state, req_bytes, ctx):
    from modules24.economy_gacha import _u, _bytes
    if list(iter_fields(req_bytes)): raise ValueError('unexpected mail request fields')
    rows = _mail_index(state, business_clock24.timestamp(ctx)).values()
    return [(85, _u(1, 0) + b''.join(_bytes(2, _mail_wire(row)) for row in rows) + _u(3, 1))]


def mail_attachment(state, req_bytes, ctx):
    from copy import deepcopy
    from modules24.economy_gacha import _u, _bytes, _grant
    requested = []
    for number, wire, value in iter_fields(req_bytes):
        if number != 1 or wire != 2: raise ValueError('invalid mail key list')
        fields = list(iter_fields(value))
        if any(n not in (1, 2) or w != 0 for n, w, _ in fields): raise ValueError('invalid mail key')
        values = {n:v for n,w,v in fields}
        if len(fields) != 2 or set(values) != {1, 2}: raise ValueError('incomplete mail key')
        requested.append((values[1], values[2]))
    from modules24.native_missions import split_inventory_reward
    from modules24.economy_gacha import InventoryFull
    now = business_clock24.timestamp(ctx)
    work = deepcopy(state)
    index = _mail_index(work, now)
    # SEA sends a zero-byte request for Collect All. Explicit requests remain
    # atomic, including mixed lists with a stale or already redeemed key.
    bulk = not req_bytes
    available = {key: row for key, row in index.items()
                 if not row.get('claimed') and _has_attachment(row)}
    if bulk:
        requested = list(available)
    if (not requested or len(set(requested)) != len(requested)
            or any(key not in available for key in requested)):
        return [(87, _u(1, 1))]
    extra = []
    claimed = []
    for key in requested:
        row = available[key]
        reward = dict(row['reward'], medal_now=now)
        _, overflow, excess = split_inventory_reward(work, reward, ctx)
        if overflow or excess:
            if bulk:
                continue
            return [(87, _u(1, 1))]
        try:
            # Scalar-only mails need no per-mail equipment snapshot.
            if not reward.get('items') and ctx.get('grant_reward_no_sync'):
                ctx['grant_reward_no_sync'](work, reward)
            else:
                _, updates = _grant(work, reward, ctx)
                extra.extend(p for p in updates if p[0] not in (11,25,27))
        except InventoryFull:
            return [(87, _u(1, 1))]
        row['claimed'] = True
        claimed.append(key)
    if not claimed:
        return [(87, _u(1, 1))]
    from modules24.native_metadata import stage_sync
    sync = [packet for packet in stage_sync(work) if packet[0] in (11, 27)]
    if work.get('avatar_list', []) != state.get('avatar_list', []):
        from modules24.avatar_equip import _snapshot
        sync.insert(0, (25, _snapshot(work)))
    result = _u(1, 0) + b''.join(_bytes(2, _mail_key(*key)) for key in claimed)
    snapshot = mail_data(work, b'', ctx)
    state.clear(); state.update(work)
    return [(87, result)] + snapshot + sync + extra

def _signin_status(state, ctx):
    now = business_clock24.today(ctx, 'signin_today')
    catalog = ctx.get('signin_rewards')
    if not isinstance(catalog, dict): raise ValueError('missing sign-in catalog')
    runtime = state.get('sign_in_runtime', {})
    current = (runtime.get('year', now.year), runtime.get('month', now.month))
    signed = runtime.get('signed_days', 0) if current == (now.year, now.month) else 0
    if type(signed) is not int or signed < 0: raise ValueError('invalid sign-in state')
    available = sorted(day for (month, day) in catalog if month == now.month)
    if not available or available != list(range(1, len(available) + 1)):
        raise ValueError('invalid sign-in month')
    next_day = min(signed + 1, len(available))
    reward_id = catalog[now.month, next_day][0]
    # A legacy calendar-date claim could already have opened the next month.
    eligible = current <= (now.year, now.month) and signed < min(now.day, len(available))
    return now, signed, next_day, reward_id, eligible


def signin_status(state, req_bytes, ctx):
    if list(iter_fields(req_bytes)): raise ValueError('unexpected sign-in request fields')
    now, signed, day, rid, eligible = _signin_status(state, ctx)
    from modules24.economy_gacha import _u
    return [(122, _u(1, 0) + _u(2, int(eligible)) + _u(3, day) + _u(4, rid))] + _retry_signin(state, ctx)


def signin_claim(state, req_bytes, ctx):
    from copy import deepcopy
    from modules24.economy_gacha import _grant, _u, _bytes
    if list(iter_fields(req_bytes)): raise ValueError('unexpected sign-in request fields')
    now, signed, day, rid, eligible = _signin_status(state, ctx)
    if not eligible: return [(124, _u(1, 1))]
    work = state if ctx.get('_account_candidate') is state else deepcopy(state)
    rewards = []
    grant_ctx = ctx
    if callable(ctx.get('grant_reward_no_sync')):
        grant_ctx = {**ctx, 'grant_reward': ctx['grant_reward_no_sync']}
    avatar_before = deepcopy(work.get('avatar_list', []))
    # 1.9 catch-up collects all missed days through today in one transaction.
    for current_day in range(signed + 1, now.day + 1):
        entry = ctx['signin_rewards'].get((now.month, current_day))
        if entry is None: break
        if entry[1] is None: raise ValueError('missing sign-in reward configuration')
        reward = entry[1]
        encoded, _ = _grant_signin(work, reward, grant_ctx)
        rewards.append(encoded)
    work['sign_in_runtime'] = {'year': now.year, 'month': now.month,
                               'signed_days': signed + len(rewards)}
    from types import SimpleNamespace
    from proto24 import encode
    from server24 import response
    from modules24.avatar_equip import equipment_snapshot
    sync = [(11, encode('GetMainDataRsp', response('GetMainData', {}, SimpleNamespace(data=work))))]
    sync += equipment_snapshot(work, b'', {})
    if work.get('avatar_list', []) != avatar_before:
        from modules24.avatar_equip import _snapshot
        sync.insert(0, (25, _snapshot(work)))
    reply = _u(1, 0) + b''.join(_bytes(2, item) for item in rewards)
    if work is not state:
        state.clear(); state.update(work)
    return [(124, reply)] + sync

def exboss_rank(state, req_bytes, ctx):
    """Return the local player's score without a global rank or leaderboard."""
    from modules24.economy_gacha import _bytes, _u
    from server24 import account_uid

    fields = list(iter_fields(req_bytes))
    if len(fields) != 1 or fields[0][0:2] != (1, 0) or fields[0][2] > 0xffffffff:
        raise ValueError('invalid exboss rank request')
    rank_id = fields[0][2]
    current = state.get('exboss_runtime', {})
    score = 0
    if current.get('rank_id') == rank_id and current.get('begin') == _exboss_period(ctx)[0]:
        score = min(sum(boss['score'] for boss in current['bosses'].values()), 0xffffffff)
    # SEA dereferences my_rank on success for the player's own group.
    personal = _u(1, account_uid(state)) + _u(2, score) + _u(3, 0) + _bytes(6, b'')
    return [(628, _u(1, 0) + _bytes(3, personal) + _u(4, rank_id) + _u(5, 0))]


def register(registry, helpers):
    registry[139] = endless_data
    registry[141] = endless_begin
    registry[143] = endless_end
    registry[149] = endless_hp
    registry[219] = endless_top_group
    registry[503] = openworld_story_accept
    registry[505] = openworld_story_progress
    registry[507] = openworld_story_reward
    registry[271] = assistant_avatar
    registry[582] = player_card_change
    registry[586] = reject_card_send
    registry[589] = reject_card_delete
    registry[334] = newbie_data
    registry[336] = newbie_login_claim
    registry[338] = newbie_level_claim
    registry[608] = exboss_schedule
    registry[610] = exboss_info
    registry[627] = exboss_rank
    registry[629] = exboss_begin
    registry[631] = exboss_end
    registry[84] = mail_data
    registry[86] = mail_attachment
    registry[121] = signin_status
    registry[123] = signin_claim
    registry[20] = nickname
    registry[78] = self_desc
