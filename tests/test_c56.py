"""Sakura adventure round 5 and 6, real router and account persistence."""
import unittest
from datetime import date
from unittest.mock import patch
import test_c3 as fixture

if fixture.runtime:
    from test_c3 import u,nums,proto24,business_clock24
    from modules24.sakura24 import msg,period,hp_limit


def rows(body,tag):
    return [nums(v) for n,w,v in proto24.iter_fields(body) if n==tag and w==2]


@unittest.skipUnless(fixture.runtime,'requires native catalog')
class Sakura(unittest.TestCase):
    setUpClass=classmethod(fixture.Progress.setUpClass.__func__)
    send=fixture.Progress.send
    count=fixture.Progress.count
    reload=fixture.Progress.reload

    def setUp(self):
        fixture.Progress.setUp(self)
        self.ctx['business_now']=business_clock24.start_timestamp(date(2026,12,14))+7200
        self.acc.data['openworld_runtime']=dict(cycle=4,finished_stories=[111,207,308,405,406,407,411],active=None,avatars=[])
        self.acc.data['main']['stamina']=200
        self.t=self.ctx['sakura']

    def stock(self,i,n):
        self.acc.data['material_list'].append(dict(id=i,num=n))

    @property
    def world(self):
        return self.acc.data['openworld_runtime']

    def start(self,area=101):
        self.send(513,u(1,101)+u(2,area))

    def test_locked(self):
        self.world.update(cycle=1,finished_stories=[])
        self.send(525,code=4)
        self.send(517,code=2)
        self.send(513,u(1,101)+u(2,102),6)
        self.send(638,u(1,5591)+u(2,1),2)
        self.send(541,u(1,1),2)
        self.send(503,u(1,101))
        self.send(505,u(1,101)+u(2,1))
        self.send(507,u(1,101))
        self.send(507,u(1,101),2)

    def test_choice(self):
        self.send(525)
        self.send(525,code=2)
        req=u(1,1)
        options=self.send(527,req)
        self.assertEqual(len(rows(options,3)),3)
        self.reload()
        self.assertEqual(options,self.send(527,req))
        for left in reversed(range(7)):
            self.assertEqual(nums(self.send(531,req))[3],left)
        before=self.acc.data['main']['hcoin']
        self.send(531,req)
        self.assertEqual(self.acc.data['main']['hcoin'],before-10)
        before=self.acc.data['main']['stamina']
        qid=rows(self.send(527,req),3)[0][2]
        self.send(529,req+u(2,1))
        self.send(529,req+u(2,1),2)
        self.assertEqual(self.reload()['main']['stamina'],before-int(self.t['openworldquestdata'][qid]['staminaCost']))
        self.send(535,req)
        self.assertEqual(self.acc.data['main']['stamina'],before)
        self.send(527,req)
        self.send(529,req+u(2,1))
        self.send(535,req,6)

    def test_full_round(self):
        self.world['finished_stories']=[111]
        self.send(525)
        for slot in range(1,5):
            req=u(1,slot)
            self.send(527,req)
            task=rows(self.send(529,req+u(2,1)),2)[0][2]
            self.send(533,req,2)
            self.send(539,u(1,task),3)
            self.start()
            self.send(539,u(1,task))
            self.send(539,u(1,task),3)
            self.send(515,u(1,1))
            self.send(535,req,3)
            wire=self.send(533,req)
            self.assertEqual(bool(rows(wire,3)),slot==4)
            self.reload()
            self.send(533,req,2)
        # Story 406 opens another slot in an already rewarded period.
        self.world['finished_stories'] += [207,308,405,406,407]
        req=u(1,5)
        self.send(527,req)
        task=rows(self.send(529,req+u(2,1)),2)[0][2]
        self.start(int(self.t['openworldquestdata'][task]['questArea']))
        self.send(539,u(1,task))
        self.send(515,u(1,1))
        self.assertFalse(rows(self.send(533,req),3))
        self.ctx['business_now']+=7*86400
        out=dict(self.acc.dispatch_module(self.router,501,b'',self.ctx))
        self.assertIn(588,out)
        self.assertFalse(self.world['adventure']['opened'])
        self.reload()
        self.assertNotIn(588,dict(self.acc.dispatch_module(self.router,501,b'',self.ctx)))

    def test_key(self):
        self.world['adventure']=dict(level=10,peak=10,stars=4)
        self.send(501)
        self.send(614,code=3)
        self.start()
        self.send(539,u(1,3001))
        self.assertEqual(nums(self.send(614))[3],11)
        self.reload()
        self.send(614,code=2)

    def test_config_weights(self):
        cfg=fixture.server24.response('GetConfig',{},self.acc,self.ctx)
        parsed=proto24.decode('GetConfigRsp',proto24.encode('GetConfigRsp',cfg))
        self.assertEqual([parsed['openworld_judge_para_type'+str(i)] for i in range(1,5)],[25]*4)

    def week_packets(self):
        return dict(self.acc.dispatch_module(self.router,501,b'',self.ctx))

    def test_evaluation_x86(self):
        self.assertNotIn(646,self.week_packets())
        self.world['adventure'].update(finished=4,stats={'1':385,'2':27,'3':145})
        self.ctx['business_now']+=7*86400
        with patch.object(self.acc,'_save',side_effect=OSError('disk full')),self.assertRaises(OSError):
            self.week_packets()
        self.assertEqual(self.count(5591),0)
        self.assertEqual(nums(self.week_packets()[646]),{1:31,2:2})
        self.assertEqual(self.count(5591),12)
        self.reload()
        self.assertNotIn(646,self.week_packets())
        self.ctx['business_now']+=7*86400
        self.assertNotIn(646,self.week_packets())

    def test_evaluation_arm(self):
        self.world.update(cycle=3,finished_stories=[*range(101,112),*range(201,208),*range(301,309)])
        self.send(501)
        self.world['adventure'].update(finished=12,stats={'1':100,'2':6,'3':20})
        self.ctx['business_now']+=7*86400
        self.assertEqual(nums(self.week_packets()[646]),{1:40,2:3})
        self.assertEqual(self.count(5591),18)

    def test_evaluation_capacity(self):
        self.send(501)
        self.world['adventure'].update(finished=1,complete=True)
        self.stock(5550,int(self.ctx['shop_materials'][5550]['quantityLimit']))
        self.ctx['business_now']+=7*86400
        packets=self.week_packets()
        self.assertIn(588,packets)
        self.assertNotIn(646,packets)
        self.reload()
        self.assertTrue(self.world['adventure']['evaluations'])
        next(r for r in self.acc.data['material_list'] if r['id']==5550)['num']=0
        packets=self.week_packets()
        self.assertNotIn(588,packets)
        self.assertEqual(nums(packets[646]),{1:1,2:1})
        self.assertEqual(self.count(5500),310)

    def test_evaluation_thresholds(self):
        self.send(501)
        for score,grade in [(20,2),(40,3),(60,4),(80,5),(100,5)]:
            snapshot=self.send(501)
            full,remainder=divmod(score,25)
            stats={str(r[1]):r[2] for r in rows(snapshot,18)[:min(full,3)]}
            self.world['adventure'].update(finished=15 if full==4 else remainder*15//25,stats=stats)
            self.ctx['business_now']+=7*86400
            self.assertEqual(nums(self.week_packets()[646]),{1:score,2:grade})

    def test_existing_key_modifiers(self):
        self.world['adventure']=dict(level=10,stars=4,key=dict(id=3001,index=0,status=1,position=0))
        self.send(501)
        key=self.world['adventure']['key']
        self.assertEqual((key['debuff'],key['position']),(303,1))

    def test_week_uses_previous_map_limits(self):
        self.world.update(cycle=3,finished_stories=[*range(101,112),*range(201,208),*range(301,309)])
        snapshot=self.send(501)
        self.assertEqual(sum(n==1 for n,w,v in proto24.iter_fields(snapshot)),1)
        self.world['adventure'].update(finished=12,stats={'1':100,'2':6,'3':20})
        self.world.update(cycle=4,finished_stories=self.world['finished_stories']+list(range(401,412)))
        self.ctx['business_now']+=7*86400
        self.send(501,u(1,1))
        self.reload()
        self.assertEqual(nums(self.week_packets()[646]),{1:40,2:3})

    def test_boss_other_target_and_late_claim(self):
        self.stock(901,3)
        start=u(1,101)+u(2,126)
        for status in (3,1):
            self.send(519,start)
            self.send(521,u(1,125)+u(2,status)+u(6,999999),4)
            self.send(521,u(1,126)+u(2,status)+u(6,99999999))
        self.assertEqual(self.count(901),1)
        self.ctx['business_now']+=7*86400
        self.reload()
        self.send(517)
        self.assertEqual(self.world['bosses']['126']['hp'],0)
        self.assertEqual(self.world['bosses']['125']['hp'],hp_limit(self.t,125,1))
        self.send(523,u(1,126))
        self.reload()
        self.assertEqual(self.world['bosses']['126']['level'],2)
        self.send(523,u(1,126),1)

    def test_checkpoint(self):
        self.start()
        blob=msg(1,b'checkpoint')
        self.send(537,blob+msg(2,u(1,102)),2)
        self.send(537,blob+msg(2,u(1,101)+u(2,50)))
        self.reload()
        self.assertIn(msg(9,b'checkpoint'),self.send(501,u(1,3)))
        self.send(515,u(1,4))
        self.send(515,u(1,4),3)
        self.send(513,u(1,101)+u(2,102),8)
        self.ctx['business_now']=period(self.ctx['business_now'])[3]-60
        self.send(513,u(1,101)+u(2,101),4)
        self.ctx['business_now']+=60
        self.assertNotIn(b'checkpoint',self.send(501))
        self.start(102)

    def test_cycle(self):
        self.send(541,u(1,2),3)
        for i in range(1,5):
            self.send(541,u(1,i))
            self.reload()
            self.send(541,u(1,i),3)

    def test_partner(self):
        self.world.update(pet=7,adventure=dict(level=8,peak=8,stars=0))
        self.stock(5591,500)
        self.send(640,code=2)
        n=(int(self.t['servantleveldata'][7]['Exp'])+499)//500
        self.send(638,u(1,5591)+u(2,n))
        self.assertEqual(self.count(5591),500-n)
        self.send(638,u(1,5591)+u(2,1),3)
        self.send(640)
        self.reload()
        self.send(640,code=3)
        self.ctx['business_now']+=23*3600
        self.send(640)

    def test_event(self):
        self.start()
        req=u(1,21100)
        self.send(509,req+msg(2,u(1,5591)+u(3,99)),1)
        self.send(509,req)
        self.reload()
        self.send(509,req,2)
        self.assertEqual(self.count(5556),1)

    def test_cook(self):
        self.world.update(adventure=dict(level=10,peak=10,stars=0))
        self.stock(5565,2)
        self.start()
        self.send(537,msg(1,b'cp')+msg(2,u(1,101)+u(2,60)+u(3,10)))
        req=u(1,2001)+u(2,101)
        self.send(543,req,3)
        self.assertEqual(self.count(5565),2)
        self.stock(5556,4)
        self.send(543,req)
        self.assertEqual(rows(self.send(511),2)[0][2],85)
        self.stock(5567,4)
        self.stock(5500,200)
        self.send(543,u(1,1005))
        self.reload()
        self.send(543,u(1,1005),5)
        self.assertEqual(nums(self.send(511))[3],1005)

    def test_boss(self):
        self.stock(901,4)
        start=u(1,101)+u(2,125)
        end=u(1,125)+u(2,4)+u(6,999999)
        self.send(519,start)
        self.send(519,start)
        self.assertEqual(self.count(901),3)
        self.send(521,end)
        self.reload()
        self.send(521,end,3)
        self.send(523,u(1,125),1)
        self.ctx['business_now']+=3*86400
        self.assertEqual(rows(self.send(517),2)[0][3],hp_limit(self.t,125,1)*49//100)
        self.send(519,start)
        self.send(521,u(1,125)+u(2,1)+u(6,999999))
        self.send(519,start,5)
        with patch.object(self.acc,'_save',side_effect=OSError('disk full')),self.assertRaises(OSError):
            self.send(523,u(1,125))
        self.send(523,u(1,125))
        self.reload()
        self.send(523,u(1,125),3)
        self.ctx['business_now']+=2*86400
        self.assertEqual(rows(self.send(517),2)[0][2],2)

    def test_partial_period(self):
        day,week,start,_=period(self.ctx['business_now'])
        self.world['adventure']=dict(day=day,week=week,start=start,level=10,opened=True)
        self.assertEqual(rows(self.send(501),21)[0][9],10)
        self.send(527,u(1,1))
        self.send(511)

    def test_weekly_capacity(self):
        self.send(501)
        self.world['adventure']['complete']=True
        limit=int(self.ctx['shop_materials'][8004]['quantityLimit'])
        self.stock(8004,limit)
        self.ctx['business_now']+=7*86400
        self.send(501)
        self.assertTrue(self.reload()['openworld_runtime']['adventure']['pending'])
        next(r for r in self.acc.data['material_list'] if r['id']==8004)['num']=0
        self.send(501)
        self.assertEqual(self.count(8004),100)
        self.send(501)
        self.assertEqual(self.count(8004),100)

    def test_restart(self):
        from modules24 import battle_stage
        self.start()
        self.send(537,msg(1,b'Mission_1_Start:101'))
        battle_stage.recover_interrupted_stage(self.acc)
        self.assertEqual(self.reload()['openworld_runtime']['spawn'],'Mission_1_Start:101')
        self.stock(901,3)
        req=u(1,101)+u(2,125)
        self.send(519,req)
        battle_stage.recover_interrupted_stage(self.acc)
        self.reload()
        self.send(521,u(1,125)+u(2,1)+u(6,800),3)
        self.send(519,req)
        self.assertEqual(self.count(901),2)
        self.send(521,u(1,125)+u(2,4))

    def test_boss_reset(self):
        self.send(517)
        b=self.world['bosses']['125']
        b.update(level=6,hp=hp_limit(self.t,125,6))
        self.send(594,u(1,125),2)
        self.stock(901,3)
        self.assertEqual(nums(self.send(594,u(1,125)))[3],3)
        self.send(594,u(1,125),3)
        self.send(519,u(1,101)+u(2,125))
        self.send(521,u(1,125)+u(2,3))
        self.send(594,u(1,125),6)
