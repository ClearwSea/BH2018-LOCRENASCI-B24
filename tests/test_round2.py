"""B24 second round. Run with BH24_RUNTIME pointing at the packaged runtime."""
import unittest
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import patch

import test_round1
from test_round1 import u
import game24, proto24
from modules24 import battle_stage, shop24, economy_gacha, island24

msg = battle_stage._message_field


class RoundTwo(unittest.TestCase):
    setUpClass = classmethod(test_round1.ResourceAccounting.setUpClass.__func__)
    account = test_round1.ResourceAccounting.account
    send = test_round1.ResourceAccounting.send

    def test_loadouts_and_weight(self):
        a = self.account(45)
        def evolve(kind, uid, table, iid):
            parts = self.ctx['growth_catalog'][table][iid]['evoMaterial'].split(',')
            mats = [list(map(int,p.split(':'))) for p in parts if p and p!='0:0']
            a.data['main']['scoin'] = 1000000
            a.data['material_list'] = [dict(id=i,num=n) for i,n in mats]
            raw = msg(1,u(1,kind)+u(2,uid))+msg(2,b''.join(msg(1,u(1,1)+u(2,i)+u(3,n)) for i,n in mats))
            return self.send(a,37,raw)[38][:2]
        a.data['weapon_list'].append(dict(id=20026,unique_id=2,level=40,exp=0))
        self.send(a,39,u(1,101)+u(2,1)+u(3,2))
        self.assertNotEqual(evolve(3,2,'weapondata',20026), u(1,0))
        self.assertEqual(a.data['main']['scoin'],1000000)
        self.send(a,39,u(1,101)+u(2,1)+u(3,1))
        a.data['stigmata_list'].append(dict(id=30001,unique_id=3,level=5,exp=0,is_affix_identify=True))
        self.send(a,39,u(1,101)+u(2,2)+u(3,3))
        self.send(a,1103,u(1,1))
        self.send(a,39,u(1,101)+u(2,2)+u(3,0))
        self.assertNotEqual(self.send(a,179,u(1,4)+u(2,3)+u(3,1))[180][:2],u(1,0))
        self.assertEqual(evolve(4,3,'stigmatadata',30001), u(1,0))
        self.assertEqual(a.data['extra_progress']['sets']['0']['101'][1],4)
        self.assertEqual(self.send(a,1103,u(1,0))[1104][:2],u(1,0))
        self.send(a,1103,u(1,1))
        a.data['extra_progress']['sets']['0']['101'][1]=99999
        self.assertEqual(self.send(a,1103,u(1,0))[1104][:2],u(1,0))

    def test_key_skills_and_recycling(self):
        a = self.account(80)
        a.data['material_list'] = [dict(id=7244,num=200),dict(id=5560,num=20)]
        self.assertNotEqual(self.send(a,853,u(1,202))[854][:2],u(1,0))
        self.assertNotEqual(self.send(a,857,u(1,202))[858][:2],u(1,0))
        a.data['weapon_list'].append(dict(id=20590,unique_id=2,level=30,exp=0))
        self.assertNotEqual(self.send(a,179,u(1,3)+u(2,2)+u(3,1))[180][:2],u(1,0))
        self.assertEqual(self.send(a,853,u(1,201))[854][:2],u(1,0))
        self.assertEqual(a.data['material_list'][1]['num'],10)
        self.send(a,606)
        next(r for r in a.data['grand_keys'] if r['id']==201)['level']=3
        def skill(i):
            return msg(1,proto24.encode('GrandKeySkill',dict(key_id=201,skill_id=i,last_time=3600)))
        for raw in (skill(20103)*2,skill(20203),skill(20104),skill(999999)):
            self.assertNotEqual(self.send(a,859,raw)[860][:2],u(1,0))
        self.assertEqual(self.send(a,859,skill(20103))[860][:2],u(1,0))
        self.assertNotEqual(self.send(a,859,skill(20103))[860][:2],u(1,0))
        self.assertEqual(a.data['material_list'][0]['num'],150)

    def test_valkyrie_and_gear_caps(self):
        a = self.account(80)
        s = a.data
        s['weapon_list'].append(dict(unique_id=2,id=20026,level=40,exp=0))
        s['main']['scoin']=10000
        s['material_list']=[dict(id=3000,num=1),dict(id=1001,num=1)]
        s['avatar_list'][0]['level']=80
        self.send(a,31,msg(1,u(1,3)+u(2,2))+msg(2,msg(1,u(1,1)+u(2,3000)+u(3,1))))
        self.send(a,35,u(1,101)+u(2,1001)+u(3,1))
        self.assertEqual(a.data['main']['scoin'],10000)
        self.assertEqual(a.data['material_list'],s['material_list'])
        self.assertEqual(a.data['weapon_list'][-1]['exp'],0)

    def test_work_and_reward(self):
        a = self.account(80)
        a.data['weapon_list'].append(dict(id=20026,unique_id=2,level=1,exp=0))
        self.assertEqual(self.send(a,727,u(1,3)+u(2,2))[728][:2],u(1,0))
        self.assertNotEqual(self.send(a,179,u(1,3)+u(2,2)+u(3,1))[180][:2],u(1,0))
        self.assertIn(27,self.send(a,729,u(1,3),1))
        self.assertEqual(a.data['weapon_list'][-1]['level'],6)
        self.assertEqual(a.data['main']['scoin'],0)
        self.assertNotEqual(self.send(a,727,u(1,9)+u(2,101),1)[728][:2],u(1,0))

    def test_medal_updates(self):
        a = self.account(50)
        a.data['medal_list']=[dict(id=101019,end_time=self.ctx['business_now']-1)]
        a.data['main']['on_medal_id']=101019
        a.data['card']['medal_id_list']=[101019,0,0]
        self.assertIn(11,self.send(a,549))
        self.assertEqual(a.data['card']['medal_id_list'],[0,0,0])
        self.assertNotEqual(self.send(a,582,u(1,2)+msg(2,u(1,0)+u(2,101019)))[583][:2],u(1,0))
        a.data['mail_list']=[dict(id=1,type=1,time=1,expire_time=2000000000,
                                  reward=economy_gacha._empty_reward([(101001,0,1)]))]
        self.assertIn(550,self.send(a,86,msg(1,u(1,1)+u(2,1))))

    def test_catalog_and_venture(self):
        self.assertFalse(any(20402 in pool for pool in shop24.OPTIONS.values()))
        self.assertFalse(any('废弃' in self.ctx['shop_weapons'].get(i,{}).get('name','')
                             for pool in self.ctx['gacha_pools'].values() for i,l,n in pool))
        a = self.account(80)
        a.data['material_list']=[dict(id=6011,num=2)]
        self.send(a,168)
        raw = u(1,6011)+u(2,1)+u(3,1)
        self.assertNotEqual(self.send(a,209,raw)[210][:2],u(1,0))
        self.assertEqual(self.send(a,173,u(1,1)+u(2,101))[174][:2],u(1,0))
        self.assertEqual(self.send(a,209,raw)[210][:2],u(1,0))
        self.assertEqual(a.data['material_list'][0]['num'],1)
        self.assertEqual(self.send(a,177,u(1,1))[178][:2],u(1,0))
        self.assertNotEqual(self.send(a,177,u(1,1))[178][:2],u(1,0))
        self.assertEqual(a.data['main']['stamina'],80)

    def test_saved_teams_and_wishing(self):
        for group in ('openworld_runtime','exboss_runtime','affix'):
            a=self.account(80)
            s=a.data
            s['material_list']=[dict(id=8004,num=2000)]
            s['stigmata_list']=[dict(id=30042,unique_id=i,level=10,exp=0) for i in (500,501,502)]
            if group=='affix':
                s['stigmata_list'][0].update(title_exp=5)
            else:
                name = 'teams' if group=='openworld_runtime' else 'bosses'
                s[group]={name:{'1':dict(stigmata=[500])}}
            raw=u(1,30148)+msg(2,u(1,30042)+u(2,2))+u(3,3)
            self.assertEqual(self.send(a,612,raw)[613][:2],u(1,0))
            self.assertIn(500,[r['unique_id'] for r in a.data['stigmata_list']])

    def test_abandoned_battle(self):
        a = self.account(80)
        a.data['endless_runtime'] = dict(active=dict(team=[101],floor=3),progress=2,max_progress=2)
        with patch.object(game24,'GameServer',return_value=SimpleNamespace()):
            game24.create_game(0,SimpleNamespace(state=a),self.ctx)
        self.assertIsNone(a.data['endless_runtime']['active'])
        self.assertEqual(a.data['endless_runtime']['progress'],2)


    def test_box_only_checks_actual_rewards(self):
        a = self.account(80)
        a.data['material_list'] = [dict(id=7201,num=2),dict(id=6011,num=999),dict(id=5005,num=9999)]
        before = deepcopy(a.data['material_list'])
        raw = u(1,7201)+u(2,1)
        notices = []
        with patch.dict(self.ctx, reward_notice=notices.append):
            self.assertEqual(self.send(a,251,raw)[252][:2],u(1,4))
        self.assertEqual(len(notices),1)
        self.assertEqual(a.data['material_list'],before)
        a.data['material_list'].pop()
        self.assertEqual(self.send(a,251,raw)[252][:2],u(1,0))
        mats = {r['id']:r['num'] for r in a.data['material_list']}
        self.assertEqual((mats[7201],mats[6011]),(1,999))
        self.assertGreater(mats[5005],0)

    def test_signed_cabin_node(self):
        a = self.account(80)
        raw = proto24.encode('AddCabinTechReq',dict(cabin_type=2,pos_x=1,pos_y=-4))
        self.assertNotEqual(self.send(a,164,raw)[165][:2],u(1,0))
        for cabin in island24.ensure_cabin_list(a.data,self.ctx):
            if cabin['type'] in (1,2):
                cabin['level'] = 10
        self.assertEqual(self.send(a,164,raw)[165][:2],u(1,0))
        self.assertNotEqual(self.send(a,164,raw)[165][:2],u(1,0))
