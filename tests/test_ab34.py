"""B24 offline interaction tests using the APK's own modules and catalog."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch
import test_c3 as fixture

if fixture.runtime:
    from test_c3 import u,nums,proto24,server24
    from modules24 import abyss_war24 as war, gm_config24 as gm


def repeated(payload, tag):
    return [v for n,w,v in proto24.iter_fields(payload) if n==tag]


@unittest.skipUnless(fixture.runtime,'requires packaged native catalog')
class Interactions(unittest.TestCase):
    setUpClass = classmethod(fixture.Progress.setUpClass.__func__)
    send = fixture.Progress.send
    reload = fixture.Progress.reload

    def setUp(self):
        fixture.Progress.setUp(self)
        self.ctx.update(abyss_session='one',gm_config_dir=self.path.parent)
        self.send(139)
        self.uid=server24.account_uid(self.acc.data)

    @property
    def s(self):
        return self.acc.data['endless_runtime']

    def use(self,item,target=0,code=0):
        self.s.setdefault('items',{}).setdefault(str(item),1)
        packets=self.acc.dispatch_module(self.router,147,u(1,item)+u(2,target),self.ctx)
        self.assertEqual(nums(dict(packets)[148])[1],code)
        return dict(packets)

    def pulse(self,seconds):
        self.ctx['business_now']+=seconds
        return war.heartbeat(self.acc,self.ctx,'one')

    def test_drop_display_retry(self):
        for _ in range(4):
            begin=self.send(141,u(1,101))
            preview=repeated(begin,4)
            self.assertEqual(len(preview),1)
            self.assertEqual(repeated(self.send(141,u(1,101)),4),preview)
            end=self.send(143,u(1,1))
            self.assertEqual(repeated(end,4),preview)
            self.assertEqual(nums(preview[0])[1],self.s['item_grants'][-1][2])
            self.assertEqual(self.send(143,u(1,1)),end)
        self.assertEqual(sum(self.s['items'].values()),4)
        self.assertEqual(len(self.s['item_grants']),4)

    def test_charges_and_trap(self):
        for item in (70016,70018,70019,70020,70021):
            self.use(item)
        self.s['traps']={'1':dict(src=900000001,item=70013,at=self.s['world_time'])}
        first=self.send(141,u(1,101))
        self.assertEqual(set(repeated(first,5)),{70016,70018,70019,70020,70021})
        self.reload()
        self.assertEqual(repeated(self.send(141,u(1,101)),5),repeated(first,5))
        self.assertFalse(self.s['traps'])
        self.send(143,u(1,1))
        self.assertEqual(self.s['effects'],{'70016':2})
        for _ in range(2):
            self.assertEqual(repeated(self.send(141,u(1,101)),5),[70016])
            self.send(143,u(1,1))
        self.assertFalse(self.s['effects'])

    def test_hidden_summit_and_traps(self):
        self.s.update(progress=24,max_progress=24)
        self.use(70015)
        self.assertEqual(self.s['hidden_until'],self.ctx['business_now']+1800)
        self.use(70014)
        self.assertFalse(war.hidden(self.s,self.ctx['business_now']))
        self.use(70013,code=7)
        self.assertEqual(self.s['items']['70013'],1)
        self.send(141,u(1,101))
        self.send(143,u(1,1))
        self.assertEqual(self.s['hidden_item'],70017)
        self.assertEqual(self.s['hidden_until'],self.ctx['business_now']+300)
        self.ctx['business_now']+=300
        self.assertEqual(nums(repeated(self.send(139),7)[0])[5],0)

    def test_heartbeat_and_cooldown(self):
        self.s.update(progress=4,max_progress=4)
        self.assertFalse(self.pulse(3600))
        self.assertEqual(self.s['interaction_time'],0)
        packets=self.pulse(30)
        self.assertIn(151,dict(packets))
        self.assertIn(153,dict(packets))
        self.assertEqual(self.s['wars'][-1][1],self.uid)
        self.assertTrue(self.s.get('incoming') or self.s.get('weak_until'))
        self.assertFalse(self.pulse(1))
        self.pulse(60)
        self.assertNotIn(self.uid,self.s['wars'][-1][:2])
        self.assertEqual(len(repeated(self.send(139),11)),2)
        target=self.s['bots'][5]['uid']
        packets=self.use(70002,target)
        self.assertEqual(nums(packets[148])[3],self.ctx['business_now']+60)
        self.assertTrue(self.s['bots'][5]['revenge'])
        self.assertEqual(len(repeated(self.send(139),10)),1)

    def test_pending_in_battle(self):
        self.s.update(progress=6,max_progress=6,incoming=dict(src=900000000,deadline=30,item=70008,loss=3))
        self.send(141,u(1,101))
        self.pulse(40)
        self.assertEqual(self.s['progress'],6)
        self.assertEqual(nums(self.send(143,u(1,1)))[2],4)
        self.assertEqual(self.s['max_progress'],7)
        self.assertEqual(self.s['wars'][-1][-1],3)
        self.assertNotIn('incoming',self.s)
        self.assertEqual(self.s['bombed_num'],1)
        self.send(143,u(1,1))
        self.assertEqual(self.s['progress'],4)

    def test_defuse(self):
        self.s.update(progress=4,max_progress=4,incoming=dict(src=900000000,deadline=5400,item=70003,loss=1))
        self.send(141,u(1,101))
        self.send(143,u(1,1))
        self.assertNotIn('incoming',self.s)
        self.assertEqual(self.s['wars'][-1][-1],2)

    def test_peace_and_previous_config(self):
        root=self.path.parent
        (root/'gm-config.json').write_text(json.dumps(dict(schema=1,abyss_temperature=35000,exboss_overrides={})))
        self.assertEqual(gm.read(root)['abyss_mode'],'standard')
        values=dict(abyss_temperature=35000,next_bosses=None,abyss_mode='peace')
        gm.save(root,values,gm.describe(root)['effective_begin'])
        values.pop('abyss_mode')
        gm.save(root,values,gm.describe(root)['effective_begin'])
        self.s.update(progress=4,max_progress=4,incoming=dict(src=900000000,deadline=15,item=70003,loss=1))
        self.assertFalse(self.pulse(60))
        self.assertTrue(self.s['peace'])
        self.assertNotIn('incoming',self.s)
        self.assertEqual(self.s['progress'],4)
        self.use(70002,900000001,4)
        self.assertEqual(self.s['items']['70002'],1)
        self.use(70015)
        self.assertEqual(len(self.s['wars']),1)

    def test_rollback(self):
        self.s.update(progress=4,max_progress=4)
        old=deepcopy(self.acc.data)
        with patch.object(self.acc,'_save',side_effect=OSError('full')),self.assertRaises(OSError):
            self.pulse(40)
        self.assertEqual(self.acc.data,old)
        self.assertIn(153,dict(self.pulse(10)))


    def test_legacy_roster_supplies_and_revenge(self):
        self.s.update(progress=3,max_progress=3,decision_at=60,turn=1)
        for b in self.s['bots']:
            b.pop('interaction_stock',None)
            b['items']={'70001':b['progress']}
        chosen=next(b for b in self.s['bots'] if b['progress'] and not war.hidden(b,self.s['world_time']))
        self.use(70002,chosen['uid'])
        self.assertEqual(self.s['bots'][chosen['uid']-900000000]['items']['70002'],1)
        self.pulse(60)
        row=self.s['wars'][-1]
        self.assertEqual(row[:2],[chosen['uid'],self.uid])
        self.reload()
        self.send(139)
        self.assertEqual(self.s['bots'][chosen['uid']-900000000]['items'][str(row[2])],0)

    def test_player_bomb_telemetry_and_peace(self):
        self.s.update(progress=8,max_progress=8)
        actors={b['uid']:b for b in self.s['bots']}
        actors[self.uid]=self.s
        ranks=sorted(actors,key=lambda k:(-actors[k]['progress'],actors[k]['progress_time'],k))
        dst=ranks[ranks.index(self.uid)-1]
        self.use(70003,dst)
        self.assertIn(7, [n for n,w,v in proto24.iter_fields(war.player_data(self.s,dst,
                     self.s['bots'][dst-900000000]))])
        root=self.path.parent
        gm.save(root,dict(abyss_temperature=None,next_bosses=None,abyss_mode='peace'),gm.describe(root)['effective_begin'])
        self.send(139)
        event=self.s['target_events'][0]
        self.assertTrue(event['done'])
        self.assertEqual(event['loss'],0)
        self.assertFalse(any(b.get('revenge') for b in self.s['bots']))

    def test_trap_no_self_hit_and_weak_timeout(self):
        self.use(70013)
        first=self.send(141,u(1,101))
        self.assertFalse(repeated(first,5))
        self.send(143,u(1,1))
        self.assertIn('1',self.s['traps'])
        self.s.update(effects={'70002':1},weak_until=self.ctx['business_now']+7200)
        self.ctx['business_now']+=7200
        self.assertNotIn(70002,repeated(self.send(141,u(1,101)),5))

    def test_limited_reports(self):
        for i in range(40):
            war.report(self.s,self.uid,900000000+i%19,70002)
        self.assertEqual(len(self.s['wars']),30)
        self.assertEqual(len(repeated(self.send(139),11)),30)


    def test_peace_inventory_roundtrip(self):
        from modules24.abyss24 import inventory
        self.s.update(items={'70001':1,'70014':1,'70003':2},peace=True)
        self.assertEqual([nums(v)[1] for v in repeated(inventory(self.s,9),9)],[70001,70014,70003])
        sync = repeated(inventory(self.s,1,True),1)
        self.assertEqual({nums(v)[1]:nums(v)[2] for v in sync},{70001:1,70014:1,70003:2})
        self.s['peace']=False
        self.assertEqual({nums(v)[1]:nums(v)[2] for v in repeated(inventory(self.s,9),9)},
                         {70001:1,70014:1,70003:2})
