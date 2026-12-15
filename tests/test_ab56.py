"""Check B24 season, anonymous interactions and inventory using packaged code."""
from copy import deepcopy
import unittest
import test_ab34 as base

if base.fixture.runtime:
    from test_ab34 import gm, nums, repeated, u, war
    from modules24 import abyss_climate24 as climate


@unittest.skipUnless(base.fixture.runtime,'requires packaged native catalog')
class FinalRounds(unittest.TestCase):
    setUpClass = classmethod(base.fixture.Progress.setUpClass.__func__)
    setUp = base.Interactions.setUp
    send = base.Interactions.send
    reload = base.Interactions.reload
    s = base.Interactions.s
    use = base.Interactions.use

    def configure(self,temp=None,mode='standard'):
        root = self.path.parent
        gm.save(root,dict(abyss_temperature=temp,next_bosses=None,abyss_mode=mode),
                gm.describe(root)['effective_begin'])

    def test_period_boundaries(self):
        self.assertEqual(len(self.s['climate']),13)
        spans = set()
        for _ in range(2):
            start,end = self.s['begin'],self.s['end']
            spans.add(end-start)
            old = self.s['climate'].copy()
            self.ctx['business_now'] = end-1
            self.send(139)
            self.assertEqual(old,self.s['climate'])
            self.ctx['business_now'] = end
            self.send(139)
            expected = self.s['climate'].copy()
            self.assertNotEqual(old,expected)
            self.assertEqual(self.s['begin'],end)
            self.reload()
            self.ctx['business_now'] = start
            self.send(139)
            self.assertEqual(expected,self.s['climate'])
            self.assertEqual(self.s['begin'],end)
        self.assertEqual(spans,{259200,345600})

    def test_long_gap_and_replay(self):
        current = dict(begin=self.s['begin']+86400*700)
        prior = dict(endless_history=[deepcopy(self.s)])
        other = current.copy()
        climate.advance(prior,current,self.ctx['endless_groups'])
        climate.advance(prior,other,self.ctx['endless_groups'])
        self.assertEqual(current,other)
        self.assertTrue(all(0<=v<=180 for v in current['climate'].values()))

    def test_legacy_and_manual(self):
        self.s.pop('climate')
        self.s.pop('cooling')
        old = deepcopy(self.s['bots'])
        self.send(139)
        self.assertEqual(old,self.s['bots'])
        self.s.update(group=31)
        self.send(139)
        auto = self.s['climate'].copy()
        self.assertEqual(auto['31'],35)
        schedule = deepcopy(self.s['bots'])
        for value,expected in ((60999,60),(0,0),(180000,180),(None,35)):
            self.configure(value)
            self.assertEqual(nums(self.send(139))[26],expected)
            self.assertEqual(nums(self.send(219))[5],expected if value is not None else auto['35'])
            self.assertEqual(nums(self.send(141,u(1,101)))[13],expected)
            self.send(143,u(1,2))
            self.reload()
            self.assertEqual(self.s['climate'],auto)
            self.assertEqual(schedule,self.s['bots'])

    def test_anonymous_outgoing(self):
        self.ctx['business_now'] = self.s['end']-6000
        self.send(139)
        eligible = [b for b in self.s['bots'] if b['progress'] and not war.hidden(b,self.s['world_time'])]
        for bot,item in zip(eligible[:2],(71003,71008),strict=True):
            dst = bot['uid']
            packets = self.use(item,dst)
            self.assertEqual(nums(repeated(packets[153],1)[0]),{1:dst,2:dst,3:item,4:1})
            self.assertNotIn('revenge',self.s['bots'][dst-900000000])
            self.assertEqual(self.s['target_events'][-1]['until'],self.s['world_time']+3600)
            self.use(item,dst,2)
        self.ctx['business_now'] += 3600
        history = repeated(self.send(139),11)
        self.assertEqual(len(history),4)
        for row in history:
            self.assertEqual(nums(row)[1],nums(row)[2])

    def test_anonymous_incoming(self):
        self.s.update(progress=5,max_progress=5)
        src = self.s['bots'][0]['uid']
        self.assertEqual(war.strike(self.s,self.uid,src,self.uid,71008,self.ctx),0)
        war.report(self.s,src,self.uid,71008)
        packets = war.updates(self.s,self.uid)
        self.assertEqual([n for n,_ in packets],[151,153])
        self.assertEqual(nums(repeated(packets[-1][1],1)[0])[1],self.uid)
        self.s['interaction_time']+=3599
        self.send(139)
        self.assertEqual(self.s['progress'],5)
        self.s['interaction_time']+=1
        self.send(139)
        self.assertEqual(self.s['progress'],2)
        self.s['interaction_time']+=8000
        self.assertFalse(war.eligible(self.s,70008))
        self.assertTrue(war.eligible(self.s,71003))
        self.assertEqual(self.s['wars'][-1],[self.uid,self.uid,71008,3])

    def test_weak_and_disabled(self):
        self.use(72017,self.s['bots'][0]['uid'],1)
        self.assertEqual(self.s['items']['72017'],1)
        src = self.s['bots'][0]['uid']
        self.assertEqual(war.strike(self.s,self.uid,src,self.uid,71002,self.ctx),0)
        self.assertEqual(self.s['weak_until'],self.s['world_time']+7200)
        self.assertIn(71002,repeated(self.send(141,u(1,101)),5))
        self.send(143,u(1,1))
        self.assertNotIn('weak_until',self.s)
        self.assertNotIn(71002,repeated(self.send(141,u(1,101)),5))

    def test_refresh_mode(self):
        self.s['items']={'71002':1,'70014':2,'70001':3}
        for mode in ('peace','standard'):
            self.configure(mode=mode)
            packets=dict(self.acc.dispatch_module(self.router,139,b'',self.ctx))
            items={nums(v)[1]:nums(v)[2] for v in repeated(packets[152],1)}
            self.assertEqual(items,{71002:1,70014:2,70001:3})
            self.assertEqual(self.reload()['endless_runtime']['items']['70014'],2)

    def test_anonymous_defence_and_deadline(self):
        self.s.update(progress=4,max_progress=4)
        self.use(70015)
        src = self.s['bots'][0]['uid']
        for dt,code in ((1799,4),(1,0)):
            self.ctx['business_now'] += dt
            self.send(139)
            self.assertEqual(war.strike(self.s,self.uid,src,self.uid,71003,self.ctx),code)
        self.send(141,u(1,101))
        self.send(143,u(1,1))
        self.assertNotIn('incoming',self.s)
        self.assertEqual(self.s['wars'][-1],[self.uid,self.uid,71003,2])
        self.ctx['business_now'] = self.s['end']-3599
        self.send(139)
        dst = next(b['uid'] for b in self.s['bots'] if b['progress'] and not war.hidden(b,self.s['world_time']))
        self.use(71008,dst,4)
        self.assertEqual(self.s['items']['71008'],1)

    def test_wire_sanitizes_old_reports(self):
        for kind in (1,2,3):
            for item in war.ANONYMOUS:
                self.assertEqual(nums(war.wire([900000008,self.uid,item,kind])),
                                 {1:self.uid,2:self.uid,3:item,4:kind})
        self.assertEqual(nums(war.wire([900000008,self.uid,70002,1]))[1],900000008)

    def test_resist_three_clears_and_abort(self):
        self.use(70016)
        for outcome,remaining in ((2,3),(1,2),(1,1),(1,0)):
            floor=str(self.s['progress']+1)
            self.s['traps']={floor:dict(src=900000004,item=70014,at=self.s['world_time'])}
            for _ in range(2):
                self.assertEqual(repeated(self.send(141,u(1,101)),5),[70016])
                self.reload()
            self.assertNotIn(floor,self.s['traps'])
            self.assertFalse(self.s.get('hits'))
            self.assertFalse(any(r[2]==70014 for r in self.s.get('wars',[])))
            self.send(143,u(1,outcome))
            self.send(143,u(1,outcome))
            self.assertEqual(self.s['effects'].get('70016',0),remaining)
        self.s['traps']={'4':dict(src=900000004,item=70014,at=self.s['world_time'])}
        self.assertEqual(repeated(self.send(141,u(1,101)),5),[70014])
        self.assertEqual(len(self.s['hits']),1)

    def test_switch_keeps_actual_inventory_and_blocks_all_attacks(self):
        before={str(item):2 for item in war.HOSTILE}
        self.s['items']=dict(before)
        self.configure(mode='peace')
        self.send(139)
        for item in war.HOSTILE:
            target=0 if item in war.TRAPS else self.s['bots'][1]['uid']
            self.use(item,target,4)
        self.assertEqual(self.reload()['endless_runtime']['items'],before)
        self.assertFalse(self.s.get('traps'))
        self.configure(mode='standard')
        self.use(70014)
        self.assertEqual(self.s['items']['70014'],1)
        self.assertEqual(self.s['traps']['1']['item'],70014)

    def test_failed_floor_releases_hidden_on_client(self):
        self.use(70015)
        self.send(141,u(1,101))
        packets=self.acc.dispatch_module(self.router,143,u(1,2),self.ctx)
        self.assertEqual([cmd for cmd,_ in packets],[144,151])
        player=nums(repeated(dict(packets)[151],1)[0])
        self.assertEqual((player[1],player[5],player[9]),(self.uid,0,0))
        self.assertFalse(war.hidden(self.s,self.s['world_time']))
