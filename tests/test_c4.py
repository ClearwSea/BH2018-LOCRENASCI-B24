"""Offline Abyss and client checkpoints with packaged SEA tables."""
import unittest
from copy import deepcopy
from unittest.mock import patch
import test_c3 as fixture

if fixture.runtime:
    from test_c3 import u,nums,game24,proto24,economy
    from modules24 import battle_stage, abyss24


@unittest.skipUnless(fixture.runtime,'requires native catalog')
class Abyss(unittest.TestCase):
    setUpClass = classmethod(fixture.Progress.setUpClass.__func__)
    setUp = fixture.Progress.setUp
    send = fixture.Progress.send
    reload = fixture.Progress.reload
    count = fixture.Progress.count

    def clear(self):
        self.send(141,u(1,101))
        self.send(143,u(1,1))

    def test_base(self):
        self.send(1201,code=3)
        self.send(139)
        self.send(145,code=2)
        self.send(1201,code=2)
        for i in range(8):
            self.clear()
        body = self.send(1201)
        self.assertEqual(nums(body)[2],8)
        self.assertEqual([v for n,w,v in proto24.iter_fields(body) if n==4],[43701,43702,43703,43704])
        held = self.count(9001)
        self.assertGreater(held,0)
        self.reload()
        self.send(1201,code=2)
        self.assertEqual(self.count(9001),held)
        player = next(v for n,w,v in proto24.iter_fields(self.send(139)) if n==7)
        self.assertEqual(nums(player)[10],8)

    def test_capacity_and_disk(self):
        self.clear()
        self.clear()
        self.acc.data['material_list'].append(dict(id=9001,num=99999))
        self.send(1201,code=1)
        self.acc.data['material_list'][-1]['num']=0
        with patch.object(self.acc,'_save',side_effect=OSError('full')),self.assertRaises(OSError):
            self.send(1201)
        self.assertEqual(self.count(9001),0)
        self.send(1201)
        self.assertEqual(self.count(9001),5)

    def test_cycle(self):
        self.clear()
        old=self.acc.data['endless_runtime']
        old.update(progress=25,max_progress=25)
        self.ctx['business_now']=old['end']
        response=dict(self.acc.dispatch_module(self.router,139,b'',self.ctx))
        self.assertEqual(nums(response[146])[7],43101)
        self.assertEqual(nums(response[140])[3],32)
        balance=self.reload()['main']['hcoin']
        self.assertEqual(nums(self.send(145))[4],1)
        self.assertEqual(self.acc.data['main']['hcoin'],balance)
        self.assertNotIn(146,dict(self.acc.dispatch_module(self.router,139,b'',self.ctx)))
        self.send(1201,code=2)

    def test_native_reward_coverage(self):
        self.assertEqual(len(self.ctx['abyss_rewards']),52)
        ids = {rid for _,_,rid in self.ctx['abyss_rewards']}
        for row in self.ctx['endless_groups'].values():
            ids.update(int(row[k]) for k in ('prototeRewardID','normalRewardID','demoteRewardID'))
        for rid in sorted(ids-{0}):
            with self.subTest(reward=rid):
                abyss24.rank_grant(deepcopy(self.acc.data),self.ctx,rid)

    def test_rank_medal(self):
        self.clear()
        old=self.acc.data['endless_runtime']
        old.update(group=32,progress=25,max_progress=25)
        now=self.ctx['business_now']=old['end']
        self.send(139)
        self.assertEqual(self.reload()['medal_list'],[dict(id=101030,end_time=now+604800)])
        self.send(551,u(1,1)+u(2,101030))
        self.ctx['business_now']+=604800
        self.send(549)
        self.assertEqual(self.reload()['main']['on_medal_id'],0)
        self.send(551,u(1,1)+u(2,101030),3)

    def test_pending_history(self):
        self.clear()
        old=self.acc.data['endless_runtime']
        old.update(progress=25,max_progress=25)
        self.ctx['business_now']=old['end']
        before=self.acc.data['main']['hcoin']
        self.acc.data['material_list'].append(dict(id=9001,num=99999))
        self.send(139)
        self.assertFalse(self.reload()['endless_history'][-1].get('paid'))
        self.assertEqual(self.acc.data['main']['hcoin'],before)
        next(r for r in self.acc.data['material_list'] if r['id']==9001)['num']=0
        self.send(145)
        self.assertEqual(self.reload()['main']['hcoin'],before+120)
        self.send(145)
        self.assertEqual(self.acc.data['main']['hcoin'],before+120)

    def test_switch_recovers_missing_stigmata(self):
        self.send(1103,u(1,1))
        self.send(39,u(1,101)+u(2,2)+u(3,0))
        self.acc.data['stigmata_list']=[r for r in self.acc.data['stigmata_list'] if r['unique_id']!=2]
        before=deepcopy(self.acc.data['avatar_list'])
        self.send(1103,u(1,0))
        self.assertEqual(self.acc.data['avatar_list'],before)
        self.assertEqual(nums(self.send(1101))[2],0)

    def test_items(self):
        req=u(1,70001)+u(2,0)
        self.send(147,req,9)
        self.send(139)
        self.send(147,req,2)
        self.clear()
        self.send(143,u(1,1))
        self.assertEqual(self.reload()['endless_runtime']['items']['70001'],1)
        self.send(147,u(1,70001)+u(2,900000000),4)
        self.send(147,req)
        self.reload()
        self.send(147,req,2)
        self.assertEqual(nums(self.send(141,u(1,101)))[5],70001)
        self.reload()
        self.assertEqual(nums(self.send(141,u(1,101)))[6],1)
        self.send(143,u(1,1))
        self.assertNotIn(5,nums(self.send(141,u(1,101))))

    def test_wish_keeps_other_loadout(self):
        state=self.acc.data
        state['material_list'].append(dict(id=8004,num=2000))
        state['stigmata_list'].extend(dict(id=30042,unique_id=i,level=10,exp=0) for i in (500,501,502))
        state['extra_progress']={'mode':0,'sets':{'1':{'101':[1,500,0,0]}}}
        req=u(1,30148)+economy._bytes(2,u(1,30042)+u(2,2))+u(3,3)
        self.send(612,req)
        self.assertIn(500,[x['unique_id'] for x in self.reload()['stigmata_list']])
        self.send(1103,u(1,1))
        self.assertEqual(self.reload()['avatar_list'][0]['stigmata_unique_id_1'],500)

    def test_local_targets(self):
        from modules24 import modes_social
        # Select the sample before joining. A live season ignores wall-clock rollback.
        self.ctx['business_now']=modes_social._endless_period(self.ctx)[0]+86400
        self.send(139)
        current = self.acc.data['endless_runtime']
        current.update(group=33,items={'70003':2,'70008':1},progress=9,max_progress=9)
        from server24 import account_uid
        uid=account_uid(self.acc.data)
        group=self.ctx['endless_groups'][33]
        bots=list(modes_social._endless_opponents(uid,current,group,self.ctx['business_now']))
        rows=sorted([(-p,t,b) for b,_,p,t in bots]+[(-9,current['progress_time'],uid)])
        order=[b for _,_,b in rows]
        rank=order.index(uid)
        remote=order[0 if rank>2 else -1]
        near=order[rank-1 if rank else 1]
        self.send(147,u(1,70003)+u(2,remote),13)
        self.send(147,u(1,70003)+u(2,near))
        self.send(147,u(1,70008)+u(2,near),11)
        saved=self.reload()['endless_runtime']
        self.assertEqual(saved['items'],{'70003':1,'70008':1})
        event=saved['target_events'][0]
        self.assertEqual(event['until'],self.ctx['business_now']+5400)
        self.ctx['business_now']=event['until']
        raw=next(p for b,_,p,_ in modes_social._base_opponents(uid,saved,group,event['until']) if b==near)
        actual=next(p for b,_,p,_ in modes_social._endless_opponents(uid,saved,group,event['until']) if b==near)
        self.assertEqual(actual,raw-int(raw==event['floor']))

    def test_checkpoint(self):
        blob=economy._bytes(3,'进度'.encode())
        req=u(1,10101)+blob
        self.send(929,req,3)
        self.send(43,u(1,10101)+u(2,101))
        stamina=self.acc.data['main']['stamina']
        self.send(929,req+u(2,101),2)
        self.send(929,u(2,102)+blob,2)
        self.send(929,req)
        self.send(929,u(2,101)+economy._bytes(3,b'\xff'),1)
        self.send(931,u(1,102),1)
        self.reload()
        battle_stage.recover_interrupted_stage(self.acc)
        self.assertEqual(self.reload()['main']['stamina'],stamina)
        self.assertIsNone(self.acc.data['stage_runtime']['active'])
        self.assertIn(blob,self.send(931,u(1,101)))
        self.send(929,req,3)
        self.send(43,u(1,10101)+u(2,101))
        self.send(929,u(2,101)+blob)
        from test_stage_fragments import StageFragments
        request,_=StageFragments.run_stage(self,self.acc.data,self.ctx,10101)
        self.send(45,request)
        self.send(931,u(1,101),1)
