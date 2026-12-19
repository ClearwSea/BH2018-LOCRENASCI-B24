"""Run with BH24_RUNTIME set to an extracted standalone runtime."""
import json
import os
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

if os.environ.get('BH24_RUNTIME'):
    root = Path(os.environ['BH24_RUNTIME'])
    sys.path[:0] = [str(root/'tools'), str(Path(__file__).resolve().parents[1] /
                    'src/probe/android-server-probe/app/src/r15/python')]
    import r15_entry
    import server24
    from proto24 import decode, encode, iter_fields
    from modules24 import battle_stage, presets_gm, shop24, economy_gacha, guide24, dormitory24
    from modules24.router import Router, default_helpers


@unittest.skipUnless(os.environ.get('BH24_RUNTIME'), 'requires extracted B24 runtime')
class StarterFlow(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = r15_entry.native_catalog(root)
        cls.ctx = r15_entry.make_context(root)
        cls.router = Router([battle_stage, economy_gacha, guide24, dormitory24], default_helpers())

    def setUp(self):
        self.account = server24.AccountState()
        self.account.data = presets_gm.build_standard_preset(self.account, self.catalog, 'starter_first_login')

    def send(self, cmd, req):
        return self.account.dispatch_module(self.router, cmd, req, self.ctx)

    def test_first_login_completion_is_atomic_and_legacy_safe(self):
        def login(account):
            r = server24.response('PlayerLogin', {}, account, self.ctx)
            return r['is_first_login'], r['cg_type']
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/'account.json'
            a = self.account
            a.path = path
            self.assertEqual(login(a), (True, 1))
            req = {'guide_id_list': [40001], 'is_force_finish': True}
            with patch.object(a, '_save', side_effect=OSError('full')), self.assertLogs(level='ERROR'):
                self.assertEqual(a.finish_guides(req, self.ctx)['retcode'], 1)
            self.assertEqual(login(a), (True, 1))
            self.assertEqual(a.finish_guides(req, self.ctx)['retcode'], 0)
            self.assertEqual(login(server24.AccountState(path)), (False, 0))
            for seen in (True, False):
                old = deepcopy(a.data)
                old['is_first_login'] = True
                if not seen:
                    old['guide_id_list'] = []
                    old['stage_list'][0].update(is_done=True, progress=1)
                old['custom_legacy_key'] = [17]
                a._save(old)
                self.assertEqual(login(server24.AccountState(path, persist_migration=True)), (False, 0))
                old['is_first_login'] = False
                self.assertEqual(json.loads(path.read_bytes()), old)

    def test_unlock_trunk_only_and_retain_explicit_chapters(self):
        state = self.account.data
        state['main']['level'] = 35
        state['stage_list'] = []
        state['finished_chapter_list'] = [8]
        for chapter, next_stage in ((1, 10201), (2, 10301)):
            rows = [r for r in self.catalog['stagedata_main'] if presets_gm._available(r)
                    and int(r['chapterId']) == chapter and r['difficulty'] == r['IsTrunk'] == '1']
            self.assertEqual(len(rows), 31 if chapter == 1 else 20)
            for r in rows:
                state['stage_list'].append(dict(id=int(r['levelId']), is_done=True,
                                                progress=int(r['maxProgress'])))
            last = state['stage_list'][-1]
            last['progress'] -= 1
            self.assertNotIn(chapter, battle_stage.completed_chapter_ids(state, self.catalog))
            last['progress'] += 1
            snapshot = decode('GetStageDataRsp', battle_stage.stage_snapshot(state, b'', self.ctx)[0][1])
            self.assertEqual(snapshot['finished_chapter_list'], list(range(1, chapter+1))+[8])
            self.assertIn(next_stage, [decode('Stage', x)['id'] for x in snapshot['stage_list']])
            self.assertEqual(state['finished_chapter_list'], [8])

    def test_stage_snapshot_fast_path_and_provider_isolation(self):
        from copy import deepcopy as copy_value
        state = self.account.data
        state['main']['level'] = 35
        ctx = self.ctx
        # Materialize the daily rollover before checking query isolation.
        battle_stage.rollover_story_attempts(state, ctx)
        before = deepcopy(state)
        copies = []
        def observe(obj, *args, **kwargs):
            if obj is state:
                copies.append(1)
            return copy_value(obj, *args, **kwargs)
        with patch('copy.deepcopy', observe):
            all_rows = battle_stage.stage_snapshot(state, b'', ctx)
        self.assertFalse(copies)
        rows = decode('GetStageDataRsp', all_rows[0][1])['stage_list']
        selected = [decode('Stage', row)['id'] for row in rows[-3:]]
        request = b''.join(battle_stage._uint(1, i) for i in reversed(selected))
        calls = []
        def custom(data, config):
            self.assertEqual(data, before)
            data['main'].clear()
            config.clear()
            calls.append(1)
            return True
        partial = battle_stage.stage_snapshot(state, request, dict(ctx, stage_available=custom))
        self.assertEqual(len(calls), 3)
        self.assertEqual(decode('GetStageDataRsp', partial[0][1])['stage_list'], rows[-3:])
        self.assertEqual(partial, battle_stage.stage_snapshot(state, request, ctx))
        self.assertEqual(state, before)

    def test_dorm_upgrade_refreshes_house_before_notifying_once(self):
        u = battle_stage._uint
        ctx = dict(self.ctx, business_now=1800000000)
        a = self.account
        a.data['main']['level'] = 35
        a.data['material_list'].append(dict(id=3110, num=14))
        def query():
            return [decode('GetDormDataRsp', b) for cmd, b in
                    a.dispatch_module(self.router, 701, u(1, 1), ctx) if cmd == 702]
        a.dispatch_module(self.router, 185, u(1, 9562), ctx)
        a.dispatch_module(self.router, 713, u(1, 101)+u(2, 2), ctx)
        end = a.data['dormitory']['house_upgrade']['end_time']
        ctx['business_now'] = end - 1
        self.assertEqual(query()[0]['level_up_house_id'], 101)
        saved = json.loads(json.dumps(a.data))
        ctx['business_now'] = end
        refresh, event = query()
        self.assertEqual([refresh['data_type'], event['data_type']], [0, 1])
        self.assertNotIn('level_up_end_house_id', refresh)
        self.assertEqual(decode('DormHouse', refresh['house_list'][0])['level'], 2)
        self.assertEqual(event['level_up_end_house_id'], 101)
        self.assertNotIn('level_up_end_house_id', query()[0])
        a.data = saved
        a.dispatch_module(self.router, 701, u(1, 0), ctx)
        self.assertEqual(a.data['dormitory']['houses']['101']['level'], 2)
        self.assertNotIn('level_up_end_house_id', query()[0])
        self.assertEqual(next(i['num'] for i in a.data['material_list'] if i['id']==3110), 7)

    def test_fixed_price_limit_and_old_counter(self):
        u = economy_gacha._u
        sid, gid = 8, shop24.identity(8, 7027)
        req = u(1, sid) + u(2, gid)
        state = self.account.data
        state['main']['scoin'] = 20000
        runtime = economy_gacha._shop_records(state, self.ctx)
        key = f'{sid}:{gid}'
        for current in (99, 100, 9998, 9999, 10001):
            state = self.account.data
            state['shop_runtime']['daily_records'][key] = current
            before = deepcopy(state)
            packets = self.send(203, req)
            result = economy_gacha._all_uints(packets[0][1])
            if current < 9999:
                self.assertEqual((result[1], result[4]), (0, current+1))
                self.assertEqual(before['main']['scoin']-self.account.data['main']['scoin'], 5)
            else:
                self.assertEqual(result[1], 3)
                self.assertEqual(self.account.data, before)
            body = self.send(201, b'')[0][1]
            shelf = [x for tag, _, x in iter_fields(body) if tag == 2]
            goods = [economy_gacha._all_uints(g) for x in shelf for tag, _, g in iter_fields(x) if tag == 5]
            shown, = [g[2] for g in goods if g[1] == gid]
            self.assertEqual(shown, min(9999, current+1))
            self.assertEqual(self.account.data['shop_runtime']['daily_records'][key],
                             current if current >= 9999 else current+1)

    def test_mixed_guide_batch_and_repeat_claims(self):
        u = economy_gacha._u
        a = self.account
        ids = [9102, 9103, 9106, 9107]
        def finish(*values, force=False):
            updates = []
            response = a.finish_guides(dict(guide_id_list=list(values), is_force_finish=force),
                                       self.ctx, sync=updates)
            return response, [cmd for cmd, _ in updates]
        before = deepcopy(a.data)
        with self.assertLogs(level='WARNING'):
            self.assertEqual(finish(*ids, 909999)[0]['retcode'], 1)
        self.assertEqual(a.data, before)
        result, updates = finish(*ids, 9107)
        self.assertEqual(result['guide_id_list'], ids)
        self.assertIn(27, updates)
        self.assertEqual(finish(*ids)[1], [])
        self.assertEqual(finish(1059)[0]['retcode'], 0)
        self.assertEqual(a.data['material_list'], [dict(id=1101, num=1)])
        for i in range(2):
            reply = dict(self.send(185, u(1, 9103)))[186]
            self.assertEqual(decode('GetGuideRewardRsp', reply), {'retcode': 0})
        self.assertEqual(a.data['material_list'], [dict(id=1101, num=1)])
        self.assertEqual(a.data['guide_reward_claimed'], [9103])
        self.assertTrue(set(ids).issubset(a.data['guide_id_list']))

    def test_interrupted_stigmata_lesson_only_when_reward_can_be_equipped(self):
        d = self.account.data
        d.update(guide_id_list=[1013, 10001, 40001],
                 mission_list=[dict(mission_id=10001, status=5), dict(mission_id=10002, status=2)],
                 stigmata_list=[dict(id=30004, unique_id=8, level=1, exp=0)])
        before = deepcopy(d)
        for _ in range(2):
            visible = server24.response('GetFinishGuideData', {}, self.account, self.ctx)
            self.assertEqual(visible['guide_id_list'], [10001, 40001])
        self.assertEqual(d, before)
        for change in (lambda s: s['guide_id_list'].append(1014),
                       lambda s: s['guide_id_list'].append(1021),
                       lambda s: s['avatar_list'][0].update(stigmata_unique_id_1=8),
                       lambda s: s['stigmata_list'].clear(),
                       lambda s: s['mission_list'][1].update(status=3),
                       lambda s: s['stage_list'].append(dict(id=10102, enter_times=1))):
            saved = deepcopy(d)
            change(saved)
            self.assertIn(1013, guide24.client_finished_guides(saved))

    def test_gacha_split_presence_results_history_and_inventory(self):
        eco = economy_gacha
        u = eco._u
        d = self.account.data
        d['main'].update(hcoin=2800, free_hcoin=2800, pay_hcoin=0, level=35)
        d['gacha_runtime'] = dict(seed=23)
        card = 60501
        gear = self.ctx['gacha_pools'][4][0]
        pool = eco._draw_pool(self.ctx, 2, 4)
        draws = [(card, 1, 1)] * 2 + [gear] * 8
        rolls = [n for item in draws for n in (0, pool.index(item))] + [51]
        request = u(1, 2) + u(2, 10) + u(3, 1) + u(4, 23)
        with patch('secrets.randbelow', side_effect=rolls):
            result = dict(eco.gacha(d, request, self.ctx))[59]
        items = [eco._all_uints(v) for n, _, v in iter_fields(result) if n == 2]
        self.assertEqual(len(items), 10)
        self.assertEqual([i.get(4) for i in items], [None, 18] + [None]*8)
        avatar, = (a for a in d['avatar_list'] if a['avatar_id'] == 501)
        self.assertEqual((avatar['star'], avatar['fragment']), (2, 18))
        self.assertEqual(len(d['weapon_list']) + len(d['stigmata_list']), 10)
        self.assertEqual(d['main']['hcoin'], 0)
        before = deepcopy(d)
        history = eco.gacha_log(d, b'', self.ctx)[0][1]
        saved = [eco._all_uints(next(b for k, _, b in iter_fields(v) if k == 2))
                 for n, _, v in iter_fields(history) if n == 2]
        self.assertEqual([i.get(4) for i in saved], [None]*8 + [18, None])
        self.assertEqual(eco.gacha(d, request, self.ctx)[0][1], u(1, 1))
        self.assertEqual(d, before)

    def test_dorm_reward_order_storage_and_upgrade(self):
        u = economy_gacha._u
        a = self.account
        a.data['main']['level'] = 35
        a.data['material_list'].append(dict(id=3110, num=14))
        def comfort():
            return dormitory24.collection_comfort(a.data, self.ctx['growth_catalog'])
        upgrade = u(1, 101) + u(2, 2)
        self.assertEqual(comfort(), 144)
        self.assertEqual(next(iter_fields(dict(self.send(713, upgrade))[714]))[2], 5)
        commands = dict(self.send(185, u(1, 9562)))
        self.assertTrue({708, 720, 186} <= commands.keys())
        self.assertEqual(comfort(), 162)
        updates = []
        self.assertEqual(a.finish_guides(dict(guide_id_list=[9562, 9563], is_force_finish=True),
                                        self.ctx, sync=updates)['retcode'], 0)
        self.assertIn(708, dict(updates))
        self.assertEqual(decode('GetGuideRewardRsp', dict(self.send(185, u(1, 9563)))[186]), {'retcode':0})
        self.assertEqual(a.data['dormitory']['depot'], {'140215':1, '140003':1})
        self.assertEqual(comfort(), 172)
        self.assertEqual(next(iter_fields(dict(self.send(705, u(1,101)+u(2,1011)))[706]))[2], 0)
        self.assertEqual(comfort(), 172)
        self.assertEqual(next(iter_fields(dict(self.send(713, upgrade))[714]))[2], 0)
        self.assertEqual(a.data['dormitory']['house_upgrade']['target_level'], 2)
        self.assertEqual(next(x['num'] for x in a.data['material_list'] if x['id']==3110), 7)

    def test_training_entry_level_clock_and_retried_begin(self):
        from modules24 import minute_training, weekday_training
        a, u = self.account, economy_gacha._u
        ctx = dict(self.ctx, business_now=1800000000)
        config = ctx['minute']
        def request(stage):
            return u(1,stage)+u(2,101)+u(2,0)+u(2,0)+u(4,0)
        def rsp(name):
            return server24.response(name, {}, a, ctx)
        d = a.data
        d['main']['level'] = 13
        self.assertFalse(rsp('GetMinuteStage')['is_open'])
        self.assertEqual(rsp('GetMinuteTimes')['left_times'], 0)
        d['main'].update(level=35, stamina=115)
        economy_gacha.mission_data(d, b'', ctx)
        self.assertTrue(rsp('GetMinuteStage')['is_open'])
        self.assertEqual(len(rsp('GetMinuteStage')['stage_list']), 33)
        self.assertEqual(minute_training.completed(d,config), set())
        self.assertEqual(rsp('GetMinuteTimes')['left_times'], 3)
        activities = weekday_training.snapshot(d, b'', ctx)[0][1]
        self.assertIn(21111, [next(iter_fields(x))[2] for k,w,x in iter_fields(activities) if k==2])
        locked = a.dispatch_module(self.router,43,request(81102),ctx)
        self.assertEqual(next(iter_fields(locked[0][1]))[2], 7)
        self.assertEqual(rsp('GetMinuteTimes')['left_times'], 3)
        start = a.data['main']['stamina']
        first = a.dispatch_module(self.router,43,request(81101),ctx)
        self.assertEqual(next(iter_fields(first[0][1]))[2], 0)
        again = a.dispatch_module(self.router,43,request(81101),ctx)
        self.assertEqual(again[0], first[0])
        self.assertEqual(a.data['main']['stamina'], start-6)
        self.assertEqual(rsp('GetMinuteTimes')['left_times'], 2)
        self.assertEqual(rsp('GetMinuteTimes')['recover_time'], 1800028800)
        saved = json.loads(json.dumps(a.data))
        self.assertEqual(minute_training.balance(saved,config,1800028799), (2,1800028800))
        self.assertEqual(minute_training.balance(saved,config,1800028800), (3,0))
        saved['minute_training']['left'] = 0
        self.assertFalse(minute_training.enter(saved,81101,ctx))
        self.assertEqual(minute_training.balance(saved,config,1800057600), (2,1800086400))
        self.assertEqual(minute_training.balance(saved,config,1800999999), (3,0))

    def test_training_legacy_rewards_graduation_and_challenge(self):
        from modules24 import minute_training, progress24
        a, u = self.account, economy_gacha._u
        d = a.data
        del d['minute_training']
        d['main']['level'] = 35
        d['extra_progress'] = {'steps':[2,4,6]}
        for step in range(1,9):
            for mid in progress24.ids(self.ctx['steps'][step]['challengeMissionList']):
                if mid != 91016:
                    d['mission_list'].append(dict(mission_id=mid, progress=1, status=5))
        def project():
            economy_gacha.mission_data(d, b'', self.ctx)
            return {m['mission_id']:m['status'] for m in d['mission_list']}
        def claim(mid, code=0):
            result = dict(economy_gacha.mission_reward(d,u(1,mid),self.ctx))
            self.assertEqual(next(iter_fields(result[115]))[2],code)
            return result
        tasks = project()
        self.assertEqual((tasks[91323],tasks[91324],tasks[91334],tasks[91016]), (3,2,2,2))
        self.assertFalse(any(81101<=row['id']<=81133 for row in d['stage_list']))
        d['main']['level'] = 45
        self.assertEqual(project()[91324], 2)
        claim(91334, 3)
        claim(91016, 3)
        for sid in range(81124,81134):
            d['stage_list'].append(dict(id=sid, progress=1, is_done=True))
        self.assertEqual(project()[91334], 3)
        self.assertEqual(project()[91016], 2)
        claim(91334)
        self.assertTrue(minute_training.is_open(d,self.ctx['minute']))
        self.assertEqual(project()[91016], 3)
        claim(91334, 3)
        self.assertEqual(sum(x['id']==101027 for x in d['medal_list']), 1)
        claim(91016)
        claim(91016, 3)
        self.assertNotIn(91018,project())
        for code in (0,3):
            step = dict(progress24.dispatch(d,u(1,8),self.ctx,636))[637]
            self.assertEqual(next(iter_fields(step))[2], code)
        self.assertIn(91018, project())
        self.assertEqual(d['extra_progress']['steps'].count(8), 1)
        for mid in range(91301,91334):
            result = claim(mid)
        self.assertFalse(decode('GetMinuteStageRsp',result[643])['is_open'])
        self.assertEqual(decode('GetMinuteTimesRsp',result[645])['left_times'],3)
        self.assertIn(126,result)
        ctx = dict(self.ctx, business_now=1800000000)
        d['minute_training'].update(left=2, next_at=1800028800)
        self.assertEqual(minute_training.times_data(d, ctx),
                         dict(retcode=0, left_times=2, recover_time=1800028800))
        self.assertFalse(minute_training.enter(d, 81133, ctx))
        before = deepcopy(d)
        claim(91333,3)
        self.assertEqual(d,before)

    def test_story_difficulty_is_consumed_once_per_switch(self):
        from urllib.parse import quote, unquote
        choose = r15_entry._story_difficulty
        state = {'main': {'level':35}, 'stage_list':[{'id':10102, 'is_done':True}]}
        for difficulty in (2, 3):
            data = {'_difficulty':difficulty, '_lastActID':301, 'label':'A+B & C 风',
                    '_esDifficultyDict':{'chapter':2}}
            raw = quote(json.dumps(data, ensure_ascii=False), safe='')
            for session, previous in [('new', None), ('new', 'old'), ('new', '')]:
                updated = choose(state, raw, session, previous)
                self.assertEqual(json.loads(unquote(updated)), dict(data, _difficulty=1))
            self.assertEqual(choose(state, raw, 'new', 'new'), raw)
            self.assertEqual(choose(state, raw, '', None), raw)
            self.assertNotEqual(choose(state, raw, '', '', switched=True), raw)
        self.assertEqual(choose(state, '', 'new', None), '')
        self.assertEqual(choose(state, '[]', 'new', None), '[]')

    def test_legacy_story_migration_only_before_1_2(self):
        choose = r15_entry._story_difficulty
        raw = '{"_difficulty":2}'
        state = {'main':{'level':1}, 'stage_list':[{'id':10101, 'is_done':True}]}
        self.assertNotEqual(choose(state, raw, '', None), raw)
        self.assertEqual(choose(state, raw, '', ''), raw)
        state['stage_list'].append({'id':10102, 'enter_times':1})
        self.assertEqual(choose(state, raw, '', None), raw)

    def test_unity_tutorial_room_keeps_preferences_and_finished_saves(self):
        from urllib.parse import quote, unquote
        choose = r15_entry._dorm_tutorial_room
        data = {'_selfDormitoryRoomID':1011, '_lastVisitDormitoryID':102,
                '_lastVisitDormitoryRoomID':[{'Key':101, 'Value':1011}, {'Key':102, 'Value':1022}],
                'label':'A+B & C 风', 'nested':{'keys':[3, 4]}}
        raw = quote(json.dumps(data, ensure_ascii=False), safe='')
        self.assertEqual(choose({'guide_id_list':[9562]}, raw), raw)
        self.assertEqual(choose({'dormitory':{'houses':{'101':{'rooms':[1011]}}}}, raw), raw)
        self.assertEqual(choose({}, '[]'), '[]')
        updated = choose({}, raw)
        self.assertEqual(choose({}, updated), updated)
        data.update(_selfDormitoryRoomID=1012, _lastVisitDormitoryID=101)
        data['_lastVisitDormitoryRoomID'][0]['Value'] = 1012
        self.assertEqual(json.loads(unquote(updated)), data)
        self.assertEqual(json.loads(unquote(choose({}, '')))['_selfDormitoryRoomID'], 1012)
        unused = quote(json.dumps(dict(_selfDormitoryRoomID=0, _lastVisitDormitoryID=0,
                                       _lastVisitDormitoryRoomID={}, other_setting=42)))
        fresh = json.loads(unquote(choose({}, unused)))
        self.assertEqual(fresh['_lastVisitDormitoryRoomID'], [{'Key':101, 'Value':1012}])
        self.assertEqual(fresh['other_setting'], 42)

    def test_dorm_hall_empty_edit_never_moves_or_regenerates_fixed_slots(self):
        u = economy_gacha._u
        def clear(room):
            result = dict(self.send(705, u(1, 101)+u(2, room)))[706]
            self.assertEqual(next(iter_fields(result))[2], 0)
            return self.account.data['dormitory']
        for retry in range(2):
            dorm = clear(1011)
            self.assertEqual(list(map(tuple, dorm['room_furniture']['1011'])),
                             list(dormitory24.INITIAL_LAYOUT[1011]))
            self.assertFalse(dorm['depot'])
        dorm = clear(1012)
        self.assertFalse(dorm['room_furniture']['1012'])
        self.assertEqual(sum(dorm['depot'].values()), 8)
        dorm['room_furniture']['1011'] = []
        for key in ('140013','140015','140016'):
            dorm['depot'][key] += 1
        self.assertFalse(clear(1011)['room_furniture']['1011'])
        self.assertEqual(sum(clear(1011)['depot'].values()), 11)

    def test_later_challenge_equipment_and_adventure_ranks(self):
        from modules24 import progress24
        state = self.account.data
        state['main']['level'] = 80
        state['extra_progress'] = {'steps':list(range(11, 24))}
        checks = {91031, 91034, 91035, 91036, 91037, 91040}
        for step in range(11, 24):
            for mid in progress24.ids(self.ctx['steps'][step]['challengeMissionList']):
                if mid not in checks:
                    state['mission_list'].append(dict(mission_id=mid, status=5, progress=1))
        def project(mid):
            progress24.project_missions(state, self.ctx)
            return next(r for r in state['mission_list'] if r['mission_id'] == mid)
        self.assertEqual(project(91031)['status'], 2)
        state['weapon_list'].append(dict(id=20594, unique_id=5555, level=1))
        weapon = project(91031)
        self.assertEqual(weapon['status'], 3)
        weapon['status'] = 5
        adventure = dict(counts={'1001':200}, completed_by_avatar={'101':25, '211':11})
        state['openworld_runtime'] = dict(adventure=adventure)
        self.assertEqual(project(91034)['progress'], 11)
        adventure['completed_by_avatar']['211'] = 12
        task = project(91034)
        self.assertEqual(task['status'], 3)
        task['status'] = 5
        for mid, need in [(91035, 11), (91036, 13), (91037, 15), (91040, 20)]:
            adventure.update(level=need-1, peak=need-1)
            self.assertEqual(project(mid)['status'], 2)
            adventure['peak'] = need
            row = project(mid)
            self.assertEqual((row['status'], row['progress']), (3, need))
            row['status'] = 5

    def test_adventure_participation_carries_legacy_progress_once(self):
        from modules24 import sakura24
        a = self.account
        a.data = presets_gm.build_standard_preset(a, self.catalog, 'full_level')
        a.data['main']['stamina'] = 200
        a.data['openworld_runtime'] = dict(cycle=4, finished_stories=[111], active=None, avatars=[])
        a.data['mission_list'].append(dict(mission_id=91034, status=2, progress=8))
        u = economy_gacha._u
        router = Router([sakura24], default_helpers())
        ctx = dict(self.ctx, business_now=1800000000)
        def send(cmd, body=b'', expected=0):
            out = dict(a.dispatch_module(router, cmd, body, ctx))
            self.assertEqual(next(iter_fields(out[cmd+1]))[2], expected)
            return out
        def tally():
            return a.data['openworld_runtime']['adventure'].get('completed_by_avatar', {})
        send(525)
        for slot, avatar in [(1, 101), (2, 211)]:
            request = u(1,slot)
            send(527, request)
            task = send(529, request+u(2,1))[530]
            entry = next(x for n,w,x in iter_fields(task) if n==2 and w==2)
            qid = economy_gacha._all_uints(entry)[2]
            send(513, u(1,avatar)+u(2,101))
            self.assertIn(113, send(539, u(1,qid)))
            send(539, u(1,qid), 3)
            send(515, u(1,1))
            send(533, request)
            self.assertEqual(tally().get('211'), None if avatar==101 else 9)
        ctx['business_now'] += 7*86400
        send(501)
        self.assertEqual(tally(), {'101':1, '211':9})
        a.data['openworld_runtime']['adventure'].update(level=10, peak=10, stars=4)
        send(501)
        send(513, u(1,211)+u(2,101))
        send(539, u(1,3001))
        send(614)
        self.assertEqual(tally(), {'101':1, '211':9})

if __name__ == '__main__':
    unittest.main()
