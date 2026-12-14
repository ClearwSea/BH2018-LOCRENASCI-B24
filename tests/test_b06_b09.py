"""B06–B09 against the native tables embedded in the candidate APK."""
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
class GameplayB(unittest.TestCase):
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

    def partner(self,identity=102,weapon=20004):
        state = self.acc.data
        other = deepcopy(state['avatar_list'][0])
        other.update(avatar_id=identity,weapon_unique_id=999)
        for key in list(other):
            if 'stigmata_unique' in key:
                other[key] = 0
        state['avatar_list'].append(other)
        state['weapon_list'].append(dict(unique_id=999,id=weapon,level=1,exp=0,is_protected=True))
        return u(1,101)+u(2,identity)

    def test_swap_and_reverse(self):
        raw = self.partner()
        original = deepcopy(self.acc.data['weapon_list'])
        self.send(135,raw)
        self.assertEqual([a['weapon_unique_id'] for a in self.reload()['avatar_list']],[999,1])
        self.send(135,raw)
        self.assertEqual([a['weapon_unique_id'] for a in self.acc.data['avatar_list']],[1,999])
        self.assertEqual(self.acc.data['weapon_list'],original)

    def test_swap_reject(self):
        raw = self.partner(201,20004)
        before = deepcopy(self.acc.data['avatar_list'])
        self.send(135,raw,3)
        self.send(135,u(1,101)+u(2,101),2)
        self.assertEqual(self.acc.data['avatar_list'],before)

    def test_swap_second_avatar_over_cost(self):
        raw = self.partner()
        self.acc.data['avatar_list'][1]['level']=1
        lookup = self.ctx['metadata']
        def restricted(table,key):
            if table=='avatarleveldata' and key==1:
                return {'cost':0}
            return lookup(table,key)
        self.ctx['metadata']=restricted
        self.send(135,raw,4)
        self.assertEqual([a['weapon_unique_id'] for a in self.acc.data['avatar_list']],[1,999])

    def test_exchange_and_reload(self):
        self.acc.data['main'].update(stamina=70,skill_point=10,skill_point_recover_left_time=330)
        for cmd,key in [(12,'scoin'),(16,'stamina'),(52,'skill_point')]:
            quote = nums(self.send(cmd))
            main = self.acc.data['main']
            old = main[key],main['hcoin']
            receipt = nums(self.send(cmd+2))
            self.assertEqual((receipt[2],receipt[3]),(quote[4],quote[5]))
            main = self.reload()['main']
            self.assertEqual((main[key],main['hcoin']),(old[0]+quote[5],old[1]-quote[4]))
            self.assertEqual(main['free_hcoin']+main['pay_hcoin'],main['hcoin'])
            self.assertEqual(nums(self.send(cmd))[2],quote[2]-1)
        self.assertEqual(next(r['status'] for r in self.acc.data['mission_list'] if r['mission_id']==38060),3)
        self.ctx['business_now']+=1
        for cmd in (12,16,52):
            self.assertEqual(nums(self.send(cmd))[2],economy._EXCHANGE_LIMIT)

    def test_exchange_refusals(self):
        main = self.acc.data['main']
        main.update(stamina=999,skill_point=50,scoin=100000000)
        for cmd,code in [(18,4),(54,4),(14,1)]:
            self.send(cmd,code=code)
        self.assertNotIn('exchange_runtime',self.acc.data)
        self.assertEqual(self.acc.data['main']['hcoin'],10000)
        self.acc.data['main'].update(scoin=0,hcoin=0,free_hcoin=0,pay_hcoin=0)
        self.send(14,code=2)
        self.acc.data['exchange_runtime']=dict(day=business_clock24.today(self.ctx).isoformat(),
                                                scoin=economy._EXCHANGE_LIMIT)
        self.send(14,code=3)
        self.assertEqual(nums(self.send(12))[2],0)

    def test_exchange_poll_and_rollback(self):
        self.acc.data['main'].update(stamina=70,skill_point=10,skill_point_recover_left_time=200)
        original = deepcopy(self.acc.data)
        with patch.object(self.acc,'_save',side_effect=OSError):
            with self.assertRaises(OSError):
                self.send(18)
        self.assertEqual(original,self.acc.data)
        self.send(18)
        self.send(54)
        for tag,key,total in ((7,'stamina',170),(10,'skill_point',30)):
            result = server24.response('GetMainData',{'type_list':[tag]},self.acc,self.ctx)
            self.assertFalse(result['is_all'])
            self.assertEqual(result[key],total)
            self.assertNotIn('scoin',result)

    def exhausted(self,sid):
        cfg = self.ctx['stage_config'](sid)
        self.acc.data['stage_list'].append(dict(id=sid,enter_times=cfg['enterTimes'],reset_times=0,
                                                progress=1,is_done=True))
        return u(1,sid)

    def test_story_reset(self):
        raw = self.exhausted(20101)
        for i,cost in enumerate((50,100,150,200),1):
            old = self.acc.data['main']['hcoin']
            self.send(108,raw)
            row = self.reload()['stage_list'][-1]
            self.assertEqual((row['reset_times'],row['enter_times'],row['progress']),(i,0,1))
            self.send(108,raw,4)
            self.assertEqual(self.acc.data['main']['hcoin'],old-cost)
            self.acc.data['stage_list'][-1]['enter_times']=3
        self.send(108,raw,3)
        self.ctx['business_now']+=1
        self.send(108,raw,4)
        self.assertEqual(self.acc.data['stage_list'][-1]['reset_times'],0)

    def test_reset_items_and_balance(self):
        raw = self.exhausted(130206)
        self.send(108,raw,6)
        self.acc.data['material_list']=[dict(id=904,num=1)]
        self.send(108,raw)
        self.assertEqual(self.acc.data['material_list'][0]['num'],0)
        self.assertEqual(self.acc.data['main']['hcoin'],10000)
        self.acc.data['main'].update(hcoin=0,pay_hcoin=0,free_hcoin=0)
        self.send(108,self.exhausted(30101),2)
        self.assertEqual(self.acc.data['stage_list'][-1]['enter_times'],2)

    def test_probability_and_pity(self):
        self.send(62)
        for kind in (1,2,3,5,10):
            state = deepcopy(self.acc.data)
            self.send(562,u(1,kind))
            self.assertEqual(self.acc.data,state)
            theme = economy._theme(state,self.ctx,kind)
            rows = list(economy._probability_rows(state,self.ctx,kind,theme))
            totals = {i:sum(n*p for star,label,up,n,p in rows if star==i) for i in (4,3,2)}
            self.assertEqual(totals,{4:10,3:35,2:55})
            state['gacha_runtime']['pity']={str(kind):9}
            rows = list(economy._probability_rows(state,self.ctx,kind,theme))
            self.assertEqual({r[0] for r in rows},{4})
            if theme:
                state['gacha_runtime']['up_pity']={str(kind):economy._UP_LIMIT[kind]-1}
                rows = list(economy._probability_rows(state,self.ctx,kind,theme))
                self.assertTrue(all(r[2] for r in rows))
                self.assertEqual(sum(r[3]*r[4] for r in rows),100)
        self.send(562,u(1,99),1)

    def test_log_commit_and_replay(self):
        self.assertEqual(self.send(322),u(1,0))
        self.send(62)
        seed = self.acc.data['gacha_runtime']['seed']
        raw = u(1,2)+u(2,10)+u(3,1)+u(4,seed)
        with patch.object(self.acc,'_save',side_effect=OSError):
            with self.assertRaises(OSError):
                self.send(58,raw)
        self.assertEqual(self.send(322),u(1,0))
        draws = [b for n,w,b in proto24.iter_fields(self.send(58,raw)) if n==2]
        self.reload()
        self.send(58,raw,1)
        rows = [b for n,w,b in proto24.iter_fields(self.send(322)) if n==2]
        self.assertEqual(len(rows),10)
        logged = [nums(next(b for n,w,b in proto24.iter_fields(r) if n==2)) for r in rows]
        self.assertEqual([{k:v for k,v in item.items() if k<=5} for item in logged],list(map(nums,draws[::-1])))
        self.assertFalse(any(item.get(6) or item.get(8) for item in logged))
        self.assertTrue(all(nums(r)[1]==self.ctx['business_now'] for r in rows))

    def test_log_channel_limit_and_legacy(self):
        history = [dict(channel=2,item_id=20001,rarity=2)]
        self.acc.data['gacha_runtime'] = dict(history=history)
        self.assertEqual(self.send(322),u(1,0))
        self.acc.data['gacha_runtime']['history'].extend(
            dict(channel=kind,item_id=20001,rarity=2,time=1700000000+i)
            for kind in (1,2,3,5,10) for i in range(12))
        rows = list(proto24.iter_fields(self.send(322)))
        for tag in (2,3,4,8):
            self.assertEqual([nums(b)[1] for n,w,b in rows if n==tag],
                             [1700000000+i for i in range(11,1,-1)])
        self.assertEqual(len(rows),41)

    def test_featured_guarantee_draw(self):
        self.send(62)
        runtime = self.acc.data['gacha_runtime']
        runtime['up_pity'] = {'3':49}
        theme = economy._theme(self.acc.data,self.ctx,3)
        body = u(1,3)+u(2,1)+u(3,1)+u(4,runtime['seed'])
        self.send(58,body)
        runtime = self.acc.data['gacha_runtime']
        self.assertIn(runtime['history'][-1]['item_id'],theme[1])
        self.assertEqual(runtime['up_pity']['3'],0)
