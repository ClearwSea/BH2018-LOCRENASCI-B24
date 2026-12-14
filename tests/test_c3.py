"""C round 3 against the native tables embedded in the candidate APK."""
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
class Progress(unittest.TestCase):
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

    def stage(self, *levels):
        state=self.acc.data
        state['stage_list']=[s for s in state['stage_list'] if s['id'] not in levels]
        state['stage_list'].extend(dict(id=i,is_done=True,progress=1,challenge_index_list=[0,1,2]) for i in levels)

    def count(self,i):
        return sum(r['num'] for r in self.acc.data['material_list'] if r['id']==i)

    def test_act_reward(self):
        claim=u(1,101)+u(2,1)+u(3,1)
        self.send(558,claim,3)
        self.stage(10101,10102,10103)
        self.send(558,claim)
        self.assertEqual(self.reload()['stage_act_difficulty_list'][0]['has_take_challenge_num_index'],[1])
        self.send(558,claim,2)
        self.assertEqual(self.count(3000),5)
        self.send(558,u(1,101)+u(2,2)+u(3,1),3)

    def test_act_replay_and_limit(self):
        self.stage(*range(10101,10106))
        claim=u(1,101)+u(2,1)+u(3,1)
        self.acc.data['material_list'].append(dict(id=3000,num=99999))
        self.send(558,claim,1)
        self.assertFalse(self.acc.data.get('stage_act_difficulty_list'))
        self.acc.data['material_list'][-1]['num']=0
        with patch.object(self.acc,'_save',side_effect=OSError('full')),self.assertRaises(OSError):
            self.send(558,claim)
        self.assertEqual(self.count(3000),0)
        self.send(558,claim)

    def test_activity(self):
        req=u(1,20120)+u(2,1)
        self.send(560,req,3)
        self.stage(141201,141202,141203)
        self.send(560,req)
        self.reload()
        self.send(560,req,2)
        self.send(560,u(1,35001)+u(2,1),1)
        rows=[list(proto24.iter_fields(v)) for n,w,v in proto24.iter_fields(self.send(125)) if n==2]
        self.assertTrue(any((1,0,20120) in r and (11,0,1) in r for r in rows))

    def test_switches_and_line(self):
        self.send(239)
        self.send(1224)
        self.reload()
        self.assertEqual((nums(self.send(231))[3],nums(self.send(231))[6]),(1,1))
        self.send(936,u(1,1),2)
        self.stage(*range(214601,214614))
        self.send(936,u(1,1))
        self.assertIn((5,0,1),list(proto24.iter_fields(self.send(231))))
        self.reload()
        self.send(936,u(1,1),3)
        self.send(936,u(1,4),2)

    def test_chapter_achievement(self):
        self.send(235,u(1,9999),2)
        self.send(237,u(1,110001),3)
        self.stage(*range(214701,214709))
        self.send(112)
        self.assertFalse(any(r['mission_id']==66001 and r['status']==3 for r in self.acc.data['mission_list']))
        from modules24.progress24 import record_clear
        for n in range(30):
            sid=214701+n%8
            record_clear(self.acc.data,self.ctx,{'stage_id':sid,'avatar_id_list':[101]},self.ctx['stage_config'](sid),[(15,0,3)])
        self.send(237,u(1,110001))
        self.reload()
        self.send(237,u(1,110001),4)
        self.assertTrue(any(nums(v)=={1:110001,2:1} for n,w,v in proto24.iter_fields(self.send(235,u(1,102))) if n==2))

    def test_enhance_awarded_once(self):
        from modules24.progress24 import record_clear
        self.send(1224)
        self.stage(214701)
        args=self.acc.data,self.ctx,{'stage_id':214701,'avatar_id_list':[101]},self.ctx['stage_config'](214701),[]
        self.assertTrue(record_clear(*args))
        self.assertFalse(record_clear(*args))

    def test_dorm(self):
        self.send(743)
        self.assertIn(301123,self.acc.data['dormitory']['rolls']['101']['completed'])
        self.acc.data['material_list'].append(dict(id=3113,num=10))
        self.send(112)
        pending = {r['mission_id'] for r in self.acc.data['mission_list']}
        self.assertIn(301511,pending)
        self.assertNotIn(301512,pending)
        req=u(1,192)+u(2,3113)+economy._bytes(3,b'301511')+u(4,7)
        self.send(117,req)
        self.reload()
        self.send(117,req,3)
        self.assertEqual(self.count(3113),3)
        before = self.acc.data['dormitory']['rolls']['101']['progress']
        packets = self.acc.dispatch_module(self.router,114,u(1,301511),self.ctx)
        self.assertEqual(nums(dict(packets)[115])[1],0)
        # The open handbook reads its cached total when 113 refreshes the task.
        commands = [cmd for cmd,_ in packets]
        self.assertLess(commands.index(744),commands.index(113))
        self.assertEqual(self.acc.data['dormitory']['rolls']['101']['progress'],before+5)
        self.send(114,u(1,301511),3)
        self.assertEqual(self.count(3108),10)
        self.assertIn(301512,{r['mission_id'] for r in self.acc.data['mission_list']})
        self.send(743)
        self.assertIn(301511,self.acc.data['dormitory']['rolls']['101']['completed'])

    def test_steps(self):
        self.send(636,u(1,2),3)
        self.send(1228,u(1,2),4)
        self.send(117,u(1,157)+u(2,901002)+u(4,99))
        self.send(114,u(1,91001),3)
        self.stage(901002,901004,901007)
        for i in (91001,91002,91003):
            self.send(114,u(1,i))
        self.acc.data['weapon_list'].append(dict(id=20010,unique_id=998,level=15,exp=0))
        self.send(39,u(1,101)+u(2,1)+u(3,998))
        self.send(114,u(1,91005))
        self.send(114,u(1,91007))
        self.send(636,u(1,2))
        self.reload()
        self.send(636,u(1,2),3)
        self.send(1228,u(1,2),1)
        self.assertEqual(self.acc.data['medal_list'],[dict(id=101024,end_time=0)])
        self.send(551,u(1,1)+u(2,101024))
        self.assertEqual(self.reload()['main']['on_medal_id'],101024)

    def test_binding(self):
        self.send(1103,u(1,1))
        self.assertEqual(nums(self.send(1101))[2],1)
        self.send(39,u(1,101)+u(2,2)+u(3,0))
        self.send(1103,u(1,0))
        self.assertEqual(self.reload()['avatar_list'][0]['stigmata_unique_id_1'],2)
        self.send(1103,u(1,1))
        self.assertFalse(self.reload()['avatar_list'][0].get('stigmata_unique_id_1'))
        self.send(1103,u(1,99),1)

    def test_refund_capacity(self):
        self.send(125)
        limit = int(self.ctx['shop_materials'][7034]['quantityLimit'])
        self.acc.data['weekday_refund'] = limit+2
        self.assertEqual(nums(self.send(1219))[2],limit)
        self.send(1219,code=3)
        self.assertEqual(self.reload()['weekday_refund'],2)
        next(r for r in self.acc.data['material_list'] if r['id']==7034)['num'] -= 2
        self.assertEqual(nums(self.send(1219))[2],2)
        self.send(1219,code=2)
        self.assertEqual(self.count(7034),limit)

    def test_weekday(self):
        self.send(1219,code=2)
        self.send(125)
        self.ctx['business_now']+=2
        self.send(125)
        amount=self.acc.data['weekday_refund']
        self.assertGreater(amount,0)
        before=self.count(7034)
        self.assertEqual(nums(self.send(1219))[2],amount)
        self.reload()
        self.send(1219,code=2)
        self.assertEqual(self.count(7034),before+amount)
