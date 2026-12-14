"""C rounds 1 and 2 against the native tables embedded in the candidate APK."""
import os
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

runtime = os.environ.get('BH24_RUNTIME')
if runtime:
    root = Path(runtime)
    sys.path[:0] = [str(root/'tools'),str(Path(__file__).resolve().parents[1] /
                      'src/probe/android-server-probe/app/src/r15/python')]
    import r15_entry, game24, server24, proto24
    from modules24 import business_clock24, economy_gacha as economy
    from modules24.battle_stage import _uint as u


def nums(body):
    return {n:v for n,w,v in proto24.iter_fields(body) if not w}


@unittest.skipUnless(runtime,'requires native catalog')
class GameplayC(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.context = r15_entry.make_context(root)

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/'account.json'
        self.acc = server24.AccountState(self.path)
        now = business_clock24.start_timestamp(business_clock24.business_date(1800000000))+86399
        self.ctx = dict(self.context,business_now=now)
        srv = game24.create_game(0,SimpleNamespace(state=self.acc,uid=1),self.ctx)
        srv.server_close()
        self.router = srv.router

    def send(self,cmd,body=b'',code=0):
        packets = self.acc.dispatch_module(self.router,cmd,body,self.ctx)
        result = dict(packets)[cmd+1]
        self.assertEqual(nums(result)[1],code,(cmd,result[:8]))
        return result

    def reload(self):
        self.acc = server24.AccountState(self.path)
        return self.acc.data

    def material(self,mid,num):
        state=self.acc.data
        state['material_list']=[r for r in state['material_list'] if r['id']!=mid]+[dict(id=mid,num=num)]

    def count(self,mid):
        return sum(r['num'] for r in self.acc.data['material_list'] if r['id']==mid)

    def test_quote_refresh(self):
        self.send(168)
        before=deepcopy(self.acc.data['island_ventures']['list'])
        self.send(171,code=1)
        self.assertEqual(nums(self.send(221))[2],10)
        self.assertEqual(self.acc.data['main']['hcoin'],10000)
        self.send(171)
        self.send(171,code=1)
        saved=self.reload()
        self.assertEqual(saved['main']['hcoin'],9990)
        self.assertNotEqual(before,saved['island_ventures']['list'])
        self.assertEqual(saved['island_ventures']['refresh_times'],1)
        self.send(221)
        self.ctx['business_now']+=2
        self.send(171,code=1)
        self.send(168)
        self.assertEqual(self.acc.data['island_ventures']['refresh_times'],0)

    def test_venture_active_once(self):
        self.ctx['business_now']-=3000
        self.send(168)
        vid=self.acc.data['island_ventures']['list'][0]['id']
        self.send(173,u(1,vid)+u(2,101))
        self.send(173,u(1,vid)+u(2,101),1)
        self.send(221)
        self.send(171)
        self.assertEqual(self.reload()['island_ventures']['list'][0]['avatar_id'],[101])
        self.send(175,u(1,vid),1)
        self.ctx['business_now']+=2500
        self.send(175,u(1,vid))
        gold=self.acc.data['main']['scoin']
        self.send(175,u(1,vid),1)
        self.assertEqual(self.reload()['main']['scoin'],gold)

    def test_quote_short(self):
        self.acc.data['main'].update(hcoin=9,free_hcoin=9)
        self.send(221)
        before=deepcopy(self.acc.data['island_ventures'])
        self.send(171,code=2)
        self.assertEqual(before,self.acc.data['island_ventures'])

    def test_ticket(self):
        self.material(1101,0)
        self.send(215,u(1,1101)+u(2,2))
        self.assertEqual(self.reload()['main']['hcoin'],9440)
        self.assertEqual(self.count(1101),2)
        self.send(215,u(1,1104)+u(2,1),2)
        self.send(215,u(1,1101)+u(2,100),3)
        self.send(215,u(1,1101)+u(2,9999),4)
        self.assertEqual(self.acc.data['main']['hcoin'],9440)

    def test_skill_toggle(self):
        a=deepcopy(self.acc.data['avatar_list'][0])
        a.update(avatar_id=103,weapon_unique_id=0,stigmata_unique_id_1=0,stigmata_unique_id_2=0,stigmata_unique_id_3=0)
        self.acc.data['avatar_list'].append(a)
        self.acc.data['avatar_skills']={'103':[dict(skill_id=31,sub_skill_list=[dict(sub_skill_id=x,level=1,is_mask=False) for x in (301,302)])]}
        req=u(1,103)+u(2,31)
        self.send(253,req+u(3,301),5)
        for flag in (True,False):
            self.send(253,req+u(3,302))
            self.assertEqual(self.reload()['avatar_skills']['103'][0]['sub_skill_list'][1]['is_mask'],flag)

    def test_safe_unavailable(self):
        self.send(241)
        for cmd in (243,56,680):
            self.send(cmd,code=1)

    def test_island_story(self):
        self.send(241)
        eid=self.acc.data['island_story']['offers']['1']
        row=self.ctx['randomhappeningdata'][eid]
        plot=self.ctx['randomplotdata'][int(row['plotId'])]
        mid,_,count=self.ctx['resolve_reward'](int(plot['reward']))['items'][0]
        self.send(243,u(1,eid)+u(2,999999)+u(3,1),1)
        before=self.count(mid)
        req=u(1,eid)+u(2,int(plot['finishDialogIdList'].split(',')[0]))+u(3,1)
        self.send(243,req)
        self.reload()
        self.send(243,req,1)
        self.assertEqual(self.count(mid),before+count)
        self.ctx['business_now']+=10
        self.send(241)
        self.assertNotIn(eid,self.acc.data['island_story']['offers'].values())

    def test_trial_refused(self):
        self.material(110081,0)
        self.send(683,u(1,1204013),3)
        self.send(683,u(1,9999999),4)
        self.assertFalse(self.acc.data.get('trial_expiry'))

    def test_trial_via_inventory(self):
        self.material(110081,2)
        body=u(1,110081)+u(2,1)
        packets=self.acc.dispatch_module(self.router,251,body,self.ctx)
        self.assertEqual([n for n,b in packets],[27,686,252])
        self.assertEqual(nums(packets[-1][1]),{1:0,4:110081,5:1})
        self.send(251,body,11)
        self.send(683,u(1,1204013),2)
        self.assertEqual(self.reload()['trial_expiry']['1204013'],self.ctx['business_now']+259200)
        self.assertEqual(self.count(110081),1)

    def test_wish_catalog_and_insufficient(self):
        self.material(8004,1999)
        focused=next(v for n,w,v in proto24.iter_fields(self.send(62)) if n==4)
        info=next(v for n,w,v in proto24.iter_fields(focused) if n==6)
        self.assertEqual(nums(info),{1:1,2:14,3:8004,4:2000,5:2})
        self.acc.data['stigmata_list'].extend(dict(id=30042,unique_id=i,level=10,exp=0) for i in (500,501,502))
        before=deepcopy(self.acc.data['stigmata_list'])
        self.send(612,u(1,30148)+economy._bytes(2,u(1,30042)+u(2,2))+u(3,3),3)
        self.assertEqual(self.acc.data['stigmata_list'],before)
        self.assertEqual(self.count(8004),1999)

    def test_trial(self):
        self.material(110081,2)
        self.send(683,u(1,1204013))
        self.send(683,u(1,1204013),2)
        self.reload()
        self.assertEqual(self.count(110081),1)
        self.assertTrue(any(n==2 for n,w,v in proto24.iter_fields(self.send(685))))
        self.ctx['business_now']+=259200
        self.assertFalse(any(n==2 for n,w,v in proto24.iter_fields(self.send(685))))

    def test_fragments(self):
        self.acc.data['avatar_list'][0]['fragment']=5
        part=economy._bytes(1,u(1,10101)+u(2,3))
        self.send(102,part+part,1)
        self.assertEqual(nums(self.send(102,part))[2],15000)
        self.send(102,part,2)
        self.assertEqual(self.reload()['avatar_list'][0]['fragment'],2)

    def test_cosmetics(self):
        mid=next(iter(self.ctx['medaldata']))
        self.send(551,u(1,1)+u(2,mid),2)
        self.send(692,u(1,200001),1)
        self.acc.data.update(medal_list=[dict(id=mid,end_time=self.ctx['business_now']+10)],
                             frame_list=[dict(id=200001)])
        self.send(551,u(1,1)+u(2,mid))
        self.send(692,u(1,200001))
        self.assertEqual(self.reload()['main']['use_frame_id'],200001)
        self.assertEqual(self.acc.data['main']['on_medal_id'],mid)
        self.ctx['business_now']+=11
        self.send(549)
        self.assertEqual(self.acc.data['main']['on_medal_id'],0)
        self.send(551,u(1,1)+u(2,mid),3)
        self.send(692,u(1,0))

    def test_title_progress(self):
        self.acc.data['stigmata_list'].append(dict(id=30042,unique_id=500,level=10,exp=0))
        self.material(8302,6)
        self.material(8202,1)
        self.material(8002,1)
        req=u(1,500)
        feed=req+economy._bytes(2,economy._bytes(1,u(1,1)+u(2,8302)+u(3,4)))
        self.send(326,req,3)
        self.send(324,feed)
        self.send(324,feed,3)
        self.send(326,req)
        self.assertEqual(self.count(8302),0)
        self.assertEqual(self.reload()['stigmata_list'][-1]['title_level'],1)
        self.send(328,req+u(2,2))
        self.send(328,req+u(2,2),6)
        self.send(330,req)
        self.send(330,req,3)
        self.assertEqual(self.reload()['stigmata_list'][-1]['title_level'],2)
        self.assertEqual(self.acc.data['main']['scoin'],994000)

    def test_wish(self):
        self.material(8004,2000)
        self.acc.data['stigmata_list'].extend(dict(id=30042,unique_id=i,level=10,exp=0) for i in (500,501,502))
        body=u(1,30148)+economy._bytes(2,u(1,30042)+u(2,2))+u(3,3)
        self.acc.data['stigmata_list'][-1]['is_protected']=True
        self.acc.data['stigmata_list'][-2]['is_protected']=True
        self.send(612,body,2)
        self.acc.data['stigmata_list'][-2]['is_protected']=False
        self.send(612,body)
        self.assertEqual(self.count(8004),0)
        self.assertEqual(self.reload()['stigmata_list'][-1]['id'],30148)
        self.assertEqual(self.acc.data['stigmata_list'][-2]['unique_id'],502)
        self.send(612,body,4)

    def test_ticket_used_once(self):
        self.material(1101,0)
        self.send(215,u(1,1101)+u(2,1))
        seed=nums(self.send(62))[8]
        req=u(1,2)+u(2,1)+u(4,seed)
        self.send(58,req)
        self.send(58,req,1)
        self.assertEqual(self.count(1101),0)
        self.assertEqual(self.reload()['main']['hcoin'],9720)

    def test_write_failure(self):
        before=deepcopy(self.acc.data)
        with patch.object(self.acc,'_save',side_effect=OSError('full')),self.assertRaises(OSError):
            self.send(215,u(1,1101)+u(2,1))
        self.assertEqual(before,self.acc.data)
