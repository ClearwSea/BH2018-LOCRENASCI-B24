"""SEA Sakura adventure. One account transaction per command."""
from copy import deepcopy
from datetime import timedelta
from fractions import Fraction
from random import Random

from proto24 import iter_fields
from modules24 import business_clock24 as clock, economy_gacha as eco, modes_social
from modules24.battle_stage import _uint as u, _message_field as msg
from modules24.player_actions import scalars, consume, inventory, _main_push

MODULE_NAME = 'sakura24'
HANDLED_CMDS = (501,509,511,513,515,517,519,521,523,525,527,529,531,533,535,537,539,541,543,594,614,638,640)
PAID_REFRESH = 10  # offline price, shown in the quest snapshot
JUDGE_WEIGHTS = (25,25,25,25)  # Offline distribution of the client's 100 points.


def period(now):
    day = clock.business_date(now)
    monday = clock.week_start(day)
    bounds = [clock.start_timestamp(monday+timedelta(days=n)) for n in (0,3,5,7)]
    pos = next(i for i in range(3) if now<bounds[i+1])
    return clock.start_timestamp(day),bounds[0],bounds[pos],bounds[pos+1]


def ids(text):
    return [int(x) for x in text.split(',') if x and x!='0']


def avatar_wire(row):
    return b''.join(u(n,row.get(k,0)) for n,k in enumerate(
        ('avatar_id','hp_percent','sp_percent','revive_time'),1))


def quest_wire(q):
    return b''.join(u(n,q.get(k,0)) for n,k in enumerate(
        ('index','id','status','buff','debuff','position'),1))


def hp_limit(t,bid,lv):
    return int(t['openworldbossdata'][bid]['bossBaseHP'])*int(t['openworldbossleveldata'][lv]['hpRatio'])


def boss_wire(bid,b,end):
    return (u(1,bid)+u(2,b['level'])+u(3,b['hp'])+u(4,b['tries'])+
            u(5,int(b['taken']))+u(6,end))


class Adventure:
    def __init__(self,state,ctx):
        self.state,self.ctx,self.t = state,ctx,ctx['sakura']
        self.main = state['main']
        self.w = state.setdefault('openworld_runtime',dict(cycle=1,active=None,avatars=[]))
        self.done = set(self.w.get('finished_stories',[]))
        self.now = clock.timestamp(ctx)
        self.day,self.week,self.start,self.end = period(self.now)
        self.q = self.w.setdefault('adventure',dict(level=1,peak=1,stars=0))
        self.levels = self.t['openworldquestlevel']
        self.tasks = self.t['openworldquestdata']
        self.packets = []
        self.areas = {i for i,r in self.t['openworldarea'].items()
                      if int(r['unlockStoryId']) in self.done|{0}}
        self.slots = {i:r for i,r in self.t['openworldquestslot'].items()
                      if int(r['UnlockStoryID']) in self.done and self.main['level']>=30}
        self.servant = int(self.t['openworldchapter'][100]['PreStory']) in self.done
        self.boss_open = 207 in self.done and self.main['level']>=42

    def rollover(self):
        q,w = self.q,self.w
        # A partial account may carry the current period but lack new sections.
        for k,v in dict(active=None,avatars=[],teams={},foods=[],events=[],spawn='',eaten={}).items():
            w.setdefault(k,v)
        for k,v in dict(level=1,stars=0,complete=False,finished=0,stats={},opened=False,
                        choices={},selected={},free=7,roll=0,abandoned=False).items():
            q.setdefault(k,v)
        q['peak'] = max(q.get('peak',1),q['level'])
        if q.get('day',0)>self.day:
            raise ValueError('business day moved backwards')
        if q.get('week')!=self.week:
            if q.get('week') and (q['finished'] or any(q['stats'].values())) and self.t.get('openworldjudge'):
                score = self.exploration_score()
                _,grade = max((int(r['ResultsValue']),i) for i,r in self.t['openworldjudge'].items()
                              if int(r['OpenWorldChapter'])==100 and int(r['ResultsValue'])<=score)
                q.setdefault('evaluations',[]).append([q['week'],score,grade])
            if q.get('complete'):
                level = q['level']
                stars = q['stars']
                after = min(stars,int(self.levels[level]['starAfterSettlement']))
                if q.get('key'):
                    after = stars
                q.setdefault('pending',[]).append([level,stars,after])
                q['stars'] = after
            q.update(week=self.week,complete=False,finished=0,stats={})
            q.pop('week_limits',None)
        if q.get('start')!=self.start:
            q.update(start=self.start,opened=False,choices={},selected={},free=7,roll=0,round_paid=False)
            w.update(active=None,teams={},avatars=[],foods=[],events=[],spawn='')
            w.pop('fight',None)
            for key,b in w.get('bosses',{}).items():
                b['tries'] = 0
                if b['taken']:
                    self.advance_boss(int(key),b)
        if q.get('day')!=self.day:
            q.update(day=self.day,abandoned=False)
            w['eaten'] = {}
        for a in w['avatars']:
            if 0<a.get('revive_time',0)<=self.now:
                a.update(hp_percent=100,revive_time=0)
        self.selected = q['selected']
        self.ensure_key()

    def advance_boss(self,bid,b):
        levels = self.t['openworldbossleveldata']
        level = min(max(levels),b['level']+1)
        if b.get('late'):
            level = int(levels[level]['LevelAfterReset'])
        b.update(level=level,hp=hp_limit(self.t,bid,level),taken=False,tries=0)

    def grant(self,rid):
        return self.give(self.ctx['resolve_reward'](int(rid)))

    def give(self,reward):
        wire,sync = eco._grant(self.state,reward,self.ctx)
        self.packets.extend(sync)
        return wire

    def event_limits(self,pools):
        limits = dict.fromkeys(('1','2','3'),0)
        for eid in pools:
            limits[self.t['openworldeventdata'][eid]['JudgeType']] += 3
        return limits

    def exploration_score(self):
        limits = self.event_limits(self.event_pool())
        counts = self.q['stats']
        limits = self.q.get('week_limits',dict(limits,quests=len(self.slots)*3))
        values = [(counts.get(k,0),limits[k]) for k in ('1','2','3')]
        values.append((self.q['finished'],limits['quests']))
        # The client truncates the sum, not each displayed component.
        return int(sum(Fraction(min(done,total)*weight,total)
                       for (done,total),weight in zip(values,JUDGE_WEIGHTS) if total))

    def weekly(self):
        evaluations = self.q.get('evaluations')
        if evaluations:
            _,score,grade = evaluations[0]
            rid = int(self.t['openworldjudge'][grade]['JudgeReward'])
            result = self.try_weekly_reward(rid)
            if result is not None:
                self.packets.append((646,u(1,score)+u(2,grade)+msg(3,result)))
                evaluations.pop(0)
        pending = self.q.get('pending')
        if pending:
            level,stars,after = pending[0]
            wire = self.try_weekly_reward(int(self.levels[level]['weeklyReward']))
            if wire is None:
                return
            self.packets.append((588,u(1,level)+u(2,stars)+u(3,level)+u(4,after)+u(5,stars-after)+msg(6,wire)))
            pending.pop(0)

    def try_weekly_reward(self,rid):
        # Login also queries 501. A full bag must not block its snapshot.
        candidate = deepcopy(self.state)
        try:
            wire,sync = eco._grant(candidate,self.ctx['resolve_reward'](rid),self.ctx)
        except eco.InventoryFull:
            return None
        for k,v in candidate.items():
            if k!='openworld_runtime':
                self.state[k] = v
        self.packets.extend(sync)
        return wire

    def ensure_key(self):
        q = self.q
        row = self.levels[q['level']]
        if q['level']>=max(self.levels):
            q['stars'] = min(q['stars'],int(row['levelupNeedStar']))
            return
        if q['stars']<int(row['levelupNeedStar']):
            return
        kid = int(row['keyQuestID'])
        if kid and kid not in q.get('passed',[]):
            task = q.setdefault('key',dict(index=0,id=kid,status=1))
            row = self.tasks[task['id']]
            for field in ('buff','debuff'):
                task[field] = (ids(row[field]) or [0])[0]
            if not task.get('position'):
                task['position'] = 1
        else:
            self.promote()

    def promote(self):
        q = self.q
        q['stars'] -= int(self.levels[q['level']]['levelupNeedStar'])
        q['level'] += 1
        q['peak'] = max(q['peak'],q['level'])
        self.ensure_key()

    def snapshot(self,kind=0):
        w,q = self.w,self.q
        body = u(1,0)+u(2,kind)+u(3,w['cycle'])
        if not kind:
            body += b''.join(u(4,s) for s in sorted(self.done))
            body += b''.join(msg(5,u(1,r['story_id'])+u(2,r['story_progress'])) for r in w.get('current_stories',[]))
        if kind in (0,1):
            pools = self.event_pool()
            for eid,item in pools.items():
                if eid not in w['events']:
                    body += msg(6,u(1,eid)+msg(2,u(1,item)+u(2,0)+u(3,1)))
            body += u(7,self.start)+u(11,self.week)
            limits = self.event_limits(pools)
            if not kind:
                q['week_limits'] = dict(limits,quests=len(self.slots)*3)
            for judge,size in limits.items():
                if size:
                    body += msg(18,u(1,int(judge))+u(2,size)+u(3,q['stats'].get(judge,0)))
        body += u(8,self.end)+u(12,self.end-3600)+u(13,w.get('cycle_reward',0))
        if kind in (0,3) and w['spawn']:
            body += msg(9,w['spawn'].encode())
        if kind in (0,4):
            values = {55001:w.get('elite',0),55002:w.get('gathered',0),55008:q['peak'],55009:q.get('total',0)}
            body += b''.join(msg(10,u(1,k)+u(2,values.get(k,0))) for k in self.t['openworldoverviewdata'])
        if kind in (0,5):
            body += b''.join(msg(14,u(1,int(k))+u(2,v)) for k,v in w['eaten'].items())
        if self.servant and kind in (0,6):
            body += u(15,w.get('pet',1))+u(16,w.get('exp',0))+u(17,w.get('collect',0))
        if kind in (0,2):
            quest = u(1,q['level'])+u(2,q['stars'])+u(3,int(q['opened']))+u(4,int(q['opened']))
            quest += b''.join(msg(5,quest_wire(r)) for r in self.selected.values())
            quest += u(6,q['free'])+u(7,PAID_REFRESH)
            if q.get('key'):
                quest += msg(8,quest_wire(q['key']))
            quest += u(9,q['peak'])+u(10,int(not q['abandoned']))
            body += u(19,len(self.slots)*3)+u(20,q['finished'])+msg(21,quest)
        return body

    def push(self,kind):
        self.packets.append((502,self.snapshot(kind)))

    def choices(self,index):
        q = self.q
        key = str(index)
        if key not in q['choices']:
            areas = self.areas.intersection(ids(self.slots[index]['QuestAreaList']))
            exclude = {r['id'] for r in self.selected.values()}
            rarity = (q['level']+1)//2
            pool = [i for i,r in self.tasks.items() if int(r['questArea']) in areas and i not in exclude
                    and r['questType']!='3' and int(r['weight'])>0 and max(1,rarity-1)<=int(r['rarity'])<=rarity]
            rng = Random(f"{self.start}/{index}/{q['roll']}/{self.main.get('uid',0)}")
            choices = []
            for n in range(3):
                if not pool:
                    raise ValueError('insufficient candidates')
                i = rng.choices(pool,weights=[int(self.tasks[j]['weight']) for j in pool])[0]
                pool.remove(i)
                task = self.tasks[i]
                choices.append(dict(index=index,id=i,status=0,position=n+1,
                                    buff=rng.choice(ids(task['buff']) or [0]),
                                    debuff=rng.choice(ids(task['debuff']) or [0])))
            q['choices'][key] = choices
        return q['choices'][key]

    def quest(self,cmd,raw):
        q = self.q
        args = scalars(raw,() if cmd in (525,614) else (1,2) if cmd in (529,539) else (1,))
        index = args.get(1,0)
        key = str(index)
        if cmd==541:
            row = self.ctx['openworld_cycles'].get(index)
            if not row or index!=self.w.get('cycle_reward',0)+1 or index>self.w['cycle']:
                return 3
            if int(row['endstory']) not in self.done:
                return 2
            wire = self.grant(row['finishreward'])
            self.w['cycle_reward'] = index
            return msg(2,wire)
        if not self.slots:
            return 4 if cmd==525 else 1
        if cmd==525:
            if q['opened']:
                return 2
            q['opened'] = True
            self.push(2)
            return b''
        if cmd==614:
            task = q.get('key')
            if not task:
                return 2
            if task['status']!=2:
                return 3
            wire = self.grant(self.levels[q['level']]['keyQuestReward'])
            q.setdefault('passed',[]).append(q.pop('key')['id'])
            self.promote()
            self.push(2)
            return msg(2,wire)+u(3,q['level'])+u(4,q['stars'])
        if cmd==539:
            tasks = list(self.selected.values())+[q.get('key',{})]
            task = next((v for v in tasks if v.get('id')==index),None)
            if not task:
                return 2
            active = self.w.get('active')
            if task['status']!=1 or not active or active['area_id']!=int(self.tasks[index]['questArea']):
                return 3
            task.update(status=2,time=args.get(2,0))
            completed = q.setdefault('counts',{})
            completed[key] = completed.get(key,0)+1
            if task is not q.get('key'):
                from modules24.progress24 import record_adventure_team
                record_adventure_team(self.state, self.ctx, q, active['avatar_ids'])
            self.push(2)
            return b''
        if not q['opened'] or index not in self.slots:
            return 1
        task = self.selected.get(key)
        if cmd==535:
            if not task:
                return 4
            if task['status']==2:
                return 3
            if task['status']!=1:
                return 5
            if q['abandoned']:
                return 6
            self.main['stamina'] += int(self.tasks[task['id']]['staminaCost'])
            del self.selected[key]
            q.update(abandoned=True,roll=q['roll']+1)
            self.packets.append(_main_push(self.state))
            self.push(2)
            return b''
        if cmd==533:
            if not task or task['status']!=2:
                return 2
            reward = self.grant(self.tasks[task['id']]['rewardId'])
            task['status'] = 3
            add = 0 if q.get('key') else int(self.slots[index]['StarReward'])
            body = msg(2,reward)+u(4,add)
            if not q.get('round_paid') and all(self.selected.get(str(i),{}).get('status')==3 for i in self.slots):
                body += msg(3,self.grant(self.levels[q['level']]['completeReward']))
                q['round_paid'] = True
                q['complete'] = True
            q['finished'] += 1
            q['total'] = q.get('total',0)+1
            if not q.get('key'):
                q['stars'] += add
            self.ensure_key()
            self.push(2)
            return body
        if task:
            return 2
        if cmd==529:
            pos = args.get(2)
            if key not in q['choices'] or pos not in (1,2,3):
                return 1
            chosen = q['choices'][key][pos-1]
            cost = int(self.tasks[chosen['id']]['staminaCost'])
            if self.main['stamina']<cost:
                return 3
            self.main['stamina'] -= cost
            chosen.update(status=1,position=index)
            self.selected[key] = chosen
            q['choices'] = {}
            self.packets.append(_main_push(self.state))
            self.push(2)
            return msg(2,quest_wire(chosen))
        if cmd==531:
            if key not in q['choices']:
                return 1
            if q['free']:
                q['free'] -= 1
            elif not eco._spend_hcoin(self.main,PAID_REFRESH):
                return 3
            else:
                self.packets.append(_main_push(self.state))
            del q['choices'][key]
            q['roll'] += 1
            return b''.join(msg(2,quest_wire(r)) for r in self.choices(index))+u(3,q['free'])+u(4,PAID_REFRESH)
        return u(2,index)+b''.join(msg(3,quest_wire(r)) for r in self.choices(index))

    def team(self,raw):
        team = []
        identity = None
        for n,w,v in iter_fields(raw):
            if n==1 and w==0:
                team.append(v)
            elif n==2 and w==0 and identity is None:
                identity = v
            else:
                raise ValueError('invalid team')
        owned = {a['avatar_id'] for a in self.state['avatar_list'] if a.get('star')}
        dead = {a['avatar_id'] for a in self.w['avatars'] if a.get('revive_time')}
        if not 1<=len(team)<=3 or len(team)!=len(set(team)) or set(team)-owned or set(team)&dead:
            team = []
        return team,identity

    def update_hp(self,rows,team):
        saved = {r['avatar_id']:r for r in self.w['avatars']}
        seen = set()
        for data in rows:
            info = scalars(data,(1,2,3,4))
            aid = info.get(1)
            if aid in seen or aid not in team or max(info.get(2,0),info.get(3,0))>100:
                return False
            seen.add(aid)
            row = saved.setdefault(aid,dict(avatar_id=aid,hp_percent=100,sp_percent=0))
            row.update(hp_percent=info.get(2,row.get('hp_percent',100)),sp_percent=info.get(3,row.get('sp_percent',0)))
            row['revive_time'] = 0 if row['hp_percent'] else self.now+60
        self.w['avatars'] = list(saved.values())
        return True

    def stage_data(self):
        w = self.w
        body = b''.join(msg(2,avatar_wire(a)) for a in w['avatars'])
        body += b''.join(u(3,c) for c in w['foods'])
        for area,entry in w['teams'].items():
            team = u(1,int(area))+b''.join(u(2,i) for i in entry['team'])
            team += b''.join(u(3,i) for i in entry['weapons'])+b''.join(u(4,i) for i in entry['stigmata'])
            body += msg(4,team)
        return body

    def stage(self,cmd,raw):
        w = self.w
        if cmd==511:
            scalars(raw,())
            return self.stage_data()
        if cmd==513:
            team,area = self.team(raw)
            if not team or (w.get('fight') and not w['fight'].get('interrupted')):
                return 3
            if area not in self.areas:
                return 6
            active = dict(area_id=area,avatar_ids=team)
            if w['active'] and w['active']!=active:
                return 3
            if len(self.areas)>1:
                members = [a for a in self.state['avatar_list'] if a['avatar_id'] in team]
                weapons = [a['weapon_unique_id'] for a in members if a.get('weapon_unique_id')]
                stigs = [a[k] for a in members for k in ('stigmata_unique_id_1','stigmata_unique_id_2','stigmata_unique_id_3') if a.get(k)]
                for key,row in w['teams'].items():
                    if int(key)!=area:
                        if set(row['team']).intersection(team):
                            return 8
                        if set(row['weapons']).intersection(weapons) or set(row['stigmata']).intersection(stigs):
                            return 7
                w['teams'][str(area)] = dict(team=team,weapons=weapons,stigmata=stigs)
            w['active'] = active
            return u(2,0)
        active = w['active']
        if not active:
            return 3 if cmd==515 else 2
        rows = []
        value = None
        for n,wire,v in iter_fields(raw):
            if n==1 and wire==(0 if cmd==515 else 2) and value is None:
                value = v
            elif n==(4 if cmd==515 else 2) and wire==2:
                rows.append(v)
            elif (n,wire) not in (((2,0),(3,2),(5,0),(6,0)) if cmd==515 else ((3,0),(4,0))):
                return 1
        if not self.update_hp(rows,active['avatar_ids']):
            return 6 if cmd==515 else 2
        if cmd==537:
            if value is None or len(value)>16384:
                return 1
            w['spawn'] = value.decode('utf8')
            return b''
        if value not in (1,2,3,4):
            return 4
        w['active'] = None
        return u(2,value)

    def partner(self,cmd,raw):
        w = self.w
        level = w.get('pet',1)
        if cmd==640:
            scalars(raw,())
            if not self.servant or level<int(self.t['servantskilldata'][9]['UnlockLv']):
                return 2
            if w.get('collect',0)>self.now:
                return 3
            # Offline gathering uses one rotating basic regional resource.
            item = (5550,5553,5556,5562)[w.get('collections',0)%4]
            wire = self.give(eco._empty_reward([(item,0,1)]))
            w.update(collect=self.now+23*3600,collections=w.get('collections',0)+1)
            self.push(6)
            return msg(2,wire)
        if not self.servant:
            return 2
        args = scalars(raw,(1,2))
        item,num = args.get(1),args.get(2,0)
        exp = int(self.ctx['shop_materials'].get(item,{}).get('ServantExpProvide',0))
        if not exp or not num:
            return 5
        cap = int(self.levels[self.q['peak']]['ServantMaxLv'])
        levels = self.t['servantleveldata']
        need = sum(int(levels[i]['Exp']) for i in range(level,cap))-w.get('exp',0)
        if need<=0 or (num-1)*exp>=need:
            return 3
        if not consume(self.state,item,num):
            return 4
        points = w.get('exp',0)+exp*num
        while level<cap and points>=int(levels[level]['Exp']):
            points -= int(levels[level]['Exp'])
            level += 1
        w.update(pet=level,exp=points)
        self.packets.extend(inventory(self.state))
        self.push(6)
        return b''

    def event_pool(self):
        # The donor lists drop group IDs, not server probabilities. Only mapped
        # gathering nodes can be advertised. Never grant arbitrary client rows.
        resources = {'草药':5556,'木材':5562,'鬼火':5550,'矿石':5553}
        food = {'包菜':5565,'蘑菇':5565,'鱼':5567,'烤肉':5566,'烧烤':5566,'钓鱼':5567,'竹笋':5565,'布袋':5568}
        pool = {}
        if not self.slots:
            return pool
        for eid,r in self.t['openworldeventdata'].items():
            if (int(r['EventArea']) not in self.areas or int(r['UnlockStory']) not in self.done or
                    int(r['UnlockCycle'])>self.w['cycle'] or r['JudgeType']=='0' or not r['DropList']):
                continue
            name = r['Description']
            if name in food:
                pool[eid] = food[name]
            elif name[:-1] in resources and name[-1] in 'ABC':
                pool[eid] = resources[name[:-1]]+'ABC'.index(name[-1])
            else:
                # Offline common currency for chests, elite and hidden events.
                pool[eid] = 5500
        return pool

    def event(self,raw):
        eid = None
        drops = []
        for n,wire,v in iter_fields(raw):
            if (n,wire)==(1,0) and eid is None:
                eid = v
            elif (n,wire)==(2,2):
                drops.append(scalars(v,range(1,14)))
            else:
                return 1
        item = self.event_pool().get(eid)
        active = self.w['active']
        if (not item or eid in self.w['events'] or not active or
                int(self.t['openworldeventdata'][eid]['EventArea'])!=active['area_id']):
            return 2
        if drops and (len(drops)!=1 or drops[0].get(1)!=item or drops[0].get(2,0) or drops[0].get(3)!=1):
            return 1
        self.give(eco._empty_reward([(item,0,1)]))
        self.w['events'].append(eid)
        event = self.t['openworldeventdata'][eid]
        judge = event['JudgeType']
        stats = self.q['stats']
        stats[judge] = stats.get(judge,0)+1
        name = {'1':'gathered','2':'elite','3':'hidden'}[judge]
        self.w[name] = self.w.get(name,0)+1
        totals = self.w.setdefault('event_types',{})
        totals[event['Type']] = totals.get(event['Type'],0)+1
        return b''

    def cook(self,raw):
        args = scalars(raw,(1,2))
        cid,aid = args.get(1),args.get(2)
        r = self.t['openworldcookdata'].get(cid)
        if not r or not self.slots:
            return 2
        if self.q['peak']<int(r['UnlockQuestLv']):
            return 4
        eaten = self.w['eaten']
        count = eaten.get(str(cid),0)
        if count>=int(r['DailyTimes']) or cid in self.w['foods']:
            return 5
        effect = int(r['EffectType'])
        values = ids(r['EffectParam'])
        if effect==1:
            self.w['foods'].append(cid)
        else:
            if not any(a['avatar_id']==aid and a.get('star') for a in self.state['avatar_list']):
                return 6
            row = next((a for a in self.w['avatars'] if a['avatar_id']==aid),None)
            if row is None:
                return 7
            if effect==2:
                if row['hp_percent']:
                    return 7
                row.update(hp_percent=values[0],sp_percent=values[1],revive_time=0)
            else:
                if not row['hp_percent']:
                    return 10
                field = 'hp_percent' if effect==3 else 'sp_percent'
                if row[field]>=100:
                    return 8 if effect==3 else 9
                row[field] = min(100,row[field]+values[0])
        for pair in r['CostMaterialsList'].split(','):
            if not consume(self.state,*map(int,pair.split(':'))):
                return 3
        eaten[str(cid)] = count+1
        self.packets.extend(inventory(self.state))
        self.packets.append((512,u(1,0)+self.stage_data()))
        self.push(5)
        return b''

    def boss(self,cmd,raw):
        w = self.w
        if not self.boss_open:
            return 2 if cmd in (517,519,521) else 1
        bosses = w.setdefault('bosses',{})
        for identity in self.t['openworldbossdata']:
            bosses.setdefault(str(identity),dict(level=1,hp=hp_limit(self.t,identity,1),tries=0,taken=False))
        if cmd==517:
            scalars(raw,())
            body = b''.join(msg(2,boss_wire(int(k),b,self.end)) for k,b in bosses.items())
            return body+b''.join(msg(3,avatar_wire(a)) for a in w['avatars'])+u(4,51)
        if cmd==519:
            team,bid = self.team(raw)
            if not team or w['active']:
                return 3
        elif cmd==521:
            args,rows = {},[]
            for n,wire,v in iter_fields(raw):
                if (n,wire)==(5,2):
                    rows.append(v)
                elif n in (1,2,3,6) and not wire and n not in args:
                    args[n] = v
                elif (n,wire)!=(4,2):
                    return 4
            bid = args.get(1)
        else:
            bid = scalars(raw,(1,)).get(1)
        b = bosses.get(str(bid))
        if not b:
            return {519:4,521:6,523:2,594:4}[cmd]
        fight = w.get('fight')
        if cmd==523:
            if b['taken']:
                return 3
            if b['hp']:
                return 1
            wire = self.grant(self.t['openworldbossdata'][bid]['killRewardID'])
            b['taken'] = True
            body = msg(2,wire)+msg(3,boss_wire(bid,b,self.end))
            if b['killed']<self.start:
                self.advance_boss(bid,b)
            return body
        if cmd==594:
            if not b['hp']:
                return 5
            if b['tries'] or fight:
                return 6
            new = int(self.t['openworldbossleveldata'][b['level']]['LevelAfterReset'])
            if new>=b['level']:
                return 3
            if not consume(self.state,901,1):
                return 2
            b.update(level=new,hp=hp_limit(self.t,bid,new))
            self.packets.extend(inventory(self.state))
            return u(2,bid)+u(3,new)
        if cmd==519:
            if not b['hp']:
                return 5
            if fight:
                if fight['id']==bid and fight['team']==team:
                    fight.pop('interrupted',None)
                    return u(2,bid)
                if not fight.get('interrupted'):
                    return 1
            if not consume(self.state,901,1):
                return 6
            b['tries'] += 1
            w['fight'] = dict(id=bid,team=team)
            self.packets.extend(inventory(self.state))
            return u(2,bid)
        if not fight or fight.get('interrupted'):
            return 3
        status = args.get(2)
        if bid!=fight['id'] or status not in (1,2,3,4):
            return 4
        if not self.update_hp(rows,fight['team']):
            return 9
        damage = min(args.get(6,0),hp_limit(self.t,bid,b['level'])*51//100)
        b['hp'] = max(0,b['hp']-damage)
        if not b['hp']:
            b['late'] = 'killed' in b and self.now-b['killed']>7*86400
            b['killed'] = self.now
        w.pop('fight')
        return u(2,status)+msg(3,boss_wire(bid,b,self.end))

    def handle(self,cmd,raw):
        if cmd==501:
            kind = scalars(raw,(1,)).get(1,0)
            if kind>6:
                return 1
            if not kind:
                self.weekly()
            return self.snapshot(kind)
        if self.now>=self.end-3600 and cmd in (513,519,525,527,529,531):
            return {513:4,525:3}.get(cmd,1)
        if self.main['level']<16:
            return 2 if cmd in (511,513,515,517,519,521) else 1
        if cmd in (511,513,515,537):
            return self.stage(cmd,raw)
        if cmd in (517,519,521,523,594):
            return self.boss(cmd,raw)
        if cmd in (638,640):
            return self.partner(cmd,raw)
        if cmd==509:
            return self.event(raw)
        if cmd==543:
            return self.cook(raw)
        return self.quest(cmd,raw)


def dispatch(state,raw,ctx,cmd):
    if 'sakura' not in ctx:
        legacy = {501:modes_social.openworld_data,511:modes_social.openworld_stage,
                  513:modes_social.openworld_begin,515:modes_social.openworld_end}
        return legacy[cmd](state,raw,ctx) if cmd in legacy else [(cmd+1,u(1,1))]
    work = deepcopy(state)
    try:
        game = Adventure(work,ctx)
        game.rollover()
        result = game.handle(cmd,raw)
    except (ValueError,OverflowError,IndexError):
        result = 1
    if isinstance(result,int):
        return [(cmd+1,u(1,result))]
    if cmd in (539,533,614) and ctx.get('steps'):
        game.packets += eco.mission_data(work,b'',ctx)
    state.update(work)
    # 501 and the unsolicited 502 share an already encoded snapshot.
    return game.packets+[(cmd+1,result if cmd==501 else u(1,0)+result)]


def register(registry,helpers):
    for cmd in HANDLED_CMDS:
        registry[cmd] = lambda state,raw,ctx,cmd=cmd: dispatch(state,raw,ctx,cmd)
