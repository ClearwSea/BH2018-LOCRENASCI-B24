"""Account and reward regressions using the actual packaged B24 catalog."""
import os
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = Path(os.environ.get('BH24_RUNTIME', ROOT / 'work/runtime'))
sys.path[:0] = [str(RUNTIME / 'tools'), str(ROOT / 'src/probe/android-server-probe/app/src/r15/python')]
import game24, r15_entry, server24, proto24
from modules24 import battle_stage, island24, island_data24, presets_gm, progress24, business_clock24
import test_stage_fragments

u = battle_stage._uint


class ResourceAccounting(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = dict(r15_entry.make_context(RUNTIME), business_now=1797775200)
        cls.catalog = r15_entry.native_catalog(RUNTIME)
        with patch.object(game24, 'GameServer', return_value=SimpleNamespace()):
            cls.router = game24.create_game(0, SimpleNamespace(state=server24.AccountState()), cls.ctx).router

    def account(self, level=35):
        a = server24.AccountState()
        a.data = presets_gm.build_standard_preset(a, self.catalog, 'starter')
        a.data['main']['level'] = level
        return a

    def send(self, a, cmd, raw=b'', days=0):
        ctx = dict(self.ctx, business_now=self.ctx['business_now'] + days * 86400)
        return dict(a.dispatch_module(self.router, cmd, raw, ctx))

    def prepare(self, s, sid):
        for i in self.ctx['stage_config'](sid)['preLevelID']:
            if i:
                s['stage_list'].append(dict(id=i, progress=self.ctx['stage_config'](i)['maxProgress'],
                                            is_done=True, challenge_index_list=[0, 1, 2]))

    def test_challenge_coin_and_replay(self):
        ids = [int(i) for row in self.ctx['chronology_catalog']['acts'].values()
               if row['areaId'] in ('601','602','603') for i in row['stageIdList'].split(',') if int(i)]
        self.assertEqual(len(ids), 30)
        for sid in ids:
            s = self.account(80).data
            self.prepare(s, sid)
            before = s['main']['scoin']
            req, packets = test_stage_fragments.StageFragments().run_stage(s, self.ctx, sid, challenges=(0,1,2))
            self.assertEqual(dict(packets)[46][:2], u(1,0))
            self.assertEqual(s['main']['scoin'] - before, 6000 + self.ctx['stage_config'](sid)['scoinReward'])
            after = deepcopy(s)
            battle_stage.stage_end(s, req, self.ctx)
            self.assertEqual(s, after)

    def test_full_enhance(self):
        a = self.account(80)
        self.prepare(a.data, 214701)
        a.data['material_list'] = [dict(id=3008, num=9999)]
        self.send(a, 1224)
        s = a.data
        _, packets = test_stage_fragments.StageFragments().run_stage(s, self.ctx, 214701)
        self.assertIn(232, dict(packets))
        self.assertIn(40421, s['extra_progress']['enhanced_acts'])
        self.assertIn([3008,0,1], s['signin_pending']['items'])
        self.assertFalse(s['stage_runtime']['active'])

    def test_all_sweeps(self):
        base = self.account(80).data
        for key, (sid, frag, _, cost, limit, gold, xp) in island_data24.STORY_SWEEP_DATA.items():
            s = deepcopy(base)
            row = dict(id=sid, is_done=True, progress=self.ctx['stage_config'](sid)['maxProgress'],
                       challenge_index_list=[0,1,2])
            s['stage_list'] = [row]
            req = u(1,key) + u(2,101)
            stamina = s['main']['stamina']
            start = island24._handle_story_sweep(s, req, self.ctx)
            self.assertIn(1208, dict(start), key)
            self.assertEqual(s['main']['stamina'], stamina-cost)
            self.assertNotIn(1208, dict(island24._handle_story_sweep(s, req, self.ctx)))
            self.assertEqual(row['enter_times'], 1)
            later = dict(self.ctx, business_now=self.ctx['business_now'] + 86400)
            self.assertEqual(island24.get_story_sweep_snapshot(s, later)['used_stamina'], 0)
            self.assertEqual(row['enter_times'], 0)
            out = island24._handle_take_story_sweep_reward(s, u(1,key), later)
            self.assertIn(1208, dict(out))
            self.assertEqual(s['main']['scoin'], base['main']['scoin']+gold)
            self.assertFalse(any(r['id']==frag for r in s['material_list']))

    def test_material_boxes_and_chip(self):
        a = self.account()
        a.data['material_list'] = [dict(id=i,num=1) for i in (6506,7201,7202)]
        for mid in (6506,7201,7202):
            self.assertEqual(self.send(a,251,u(1,mid)+u(2,1))[252][:2],u(1,0))
        self.assertEqual(a.data['reward_chips']['playerExpReward']['until'], self.ctx['business_now']+3600)
        self.assertEqual({i['id']:i['num'] for i in a.data['material_list'] if i['num']},
                         {n+d:1 for n in range(5005,5022,4) for d in (0,1)})

    def test_newbie_deferred_card_and_weapon(self):
        a = self.account(7)
        for i in range(1,7):
            self.send(a, 334, days=i)
            self.assertEqual(self.send(a,336,u(1,i),i)[337][:2], u(1,0))
        self.send(a,334,days=7)
        s = a.data
        free = s['main']['equipment_size_limit'] - len(s['weapon_list']) - len(s['stigmata_list'])
        s['weapon_list'].extend(dict(unique_id=30+i,id=20001,level=1,exp=0) for i in range(free))
        self.send(a,336,u(1,7),7)
        self.assertEqual(a.data['signin_pending']['items'], [[60403,0,1],[20303,10,1]])
        del a.data['weapon_list'][-2:]
        self.assertIn(25, self.send(a,334,days=7))
        self.assertNotIn('signin_pending',a.data)
        before = deepcopy(a.data)
        self.send(a,334,days=7)
        self.assertEqual(a.data,before)

    def test_full_draw_and_vip(self):
        a = self.account(60)
        from modules24 import recharge24
        self.send(a,761,proto24.encode('ReportClickRechargeButtonNotify', dict(
            product_name=recharge24.PACKS[-1]['name'], price='180b502a-5e7f-460b-9176-412dfc7fafd3',currency_code='CNY')))
        s = a.data
        limit = s['main']['equipment_size_limit']
        s['weapon_list'].extend(dict(unique_id=i+2,id=20001,level=1,exp=0) for i in range(limit-1))
        s['material_list'] = [dict(id=6011,num=999)]
        self.send(a,62)
        before = deepcopy(a.data)
        raw = u(1,2)+u(2,10)+u(3,1)+u(4,a.data['gacha_runtime']['seed'])
        self.assertEqual(self.send(a,58,raw)[59], u(1,4))
        self.assertEqual(a.data, before)
        self.assertEqual(self.send(a,199,u(1,1)+u(1,2))[200][:2],u(1,0))
        self.assertEqual(len(a.data['weapon_list']),limit)
        self.assertIn([6011,0,10], a.data['signin_pending']['items'])

    def test_weekday_legacy_and_level_up(self):
        for legacy in (False,True):
            s = self.account(14).data
            rollover = progress24.rollover
            prev = business_clock24.request_context(dict(self.ctx,business_now=self.ctx['business_now'] - 86400))
            rollover(s,prev)
            s['main']['level'] = 30
            rollover(s,prev)
            if legacy:
                del s['weekday_training']['level']
            today = business_clock24.request_context(self.ctx)
            rollover(s,today)
            rollover(s,today)
            self.assertEqual(s['weekday_refund'],11)

    def test_migration_once_and_venture_refresh(self):
        s = self.account().data
        s['material_list'] = [dict(id=10101,num=3),dict(id=1001,num=5)]
        avatar = next(r for r in s['avatar_list'] if r['avatar_id']==101)
        before = avatar.get('fragment',0)
        for _ in range(2):
            island24.migrate_sweep_fragments(s,self.ctx)
        self.assertEqual(avatar['fragment'],before+3)
        self.assertEqual(s['material_list'],[dict(id=1001,num=5)])
        s['main'].update(hcoin=100,free_hcoin=100)
        s['cabin_list'] = [dict(type=5,level=1,extend_grade=1)]
        active = dict(id=1003,avatar_id=[101],end_time=self.ctx['business_now']+500)
        s['island_ventures'] = dict(list=[deepcopy(active)])
        for i in range(2):
            island24._quote_venture(s,b'',self.ctx)
            old = {v['id'] for v in s['island_ventures']['list']}
            island24._handle_refresh_venture(s,b'',self.ctx)
            rows = s['island_ventures']['list']
            self.assertIn(active,rows)
            self.assertNotEqual(old,{v['id'] for v in rows})
            self.assertEqual(s['main']['hcoin'],90-10*i)

    def test_chip_xp_on_victory(self):
        a = self.account()
        a.data['material_list'] = [dict(id=6506,num=1)]
        self.send(a,251,u(1,6506)+u(2,1))
        s = a.data
        self.prepare(s,20101)
        before = s['main']['exp']
        test_stage_fragments.StageFragments().run_stage(s,self.ctx,20101)
        self.assertEqual(s['main']['exp']-before, self.ctx['stage_config'](20101)['playerExpReward']*3//2)
