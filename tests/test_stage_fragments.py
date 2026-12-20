import hashlib
import os
import sys
import unittest
from copy import deepcopy
from pathlib import Path

# Run in a separate Python process to exercise the APK's exact provider adapters.
RUNTIME = Path(os.environ.get('BH24_RUNTIME', Path(__file__).resolve().parents[1] / 'work/runtime')).resolve()
CATALOG = RUNTIME / 'docs/native-catalog.json'
sys.path.insert(0, str(RUNTIME / 'tools'))
import proto24, server24
from modules24 import battle_stage, native_metadata

class StageFragments(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lookup, cls.config, cls.available, cls.plan, cls.settle, cls.preflight = map(staticmethod, battle_stage.load_compat_stage_provider(CATALOG))

    def state_and_context(self, sid):
        state = deepcopy(server24.INITIAL_STATE)
        config = self.config(sid)
        for prev in config['preLevelID']:
            if prev:
                state['stage_list'].append({'id': prev, 'progress': self.config(prev)['maxProgress'],
                                            'enter_times': 0, 'reset_times': 0, 'is_done': True})
        ctx = {'stage_config': self.config, 'stage_available': self.available, 'stage_plan': self.plan,
               'stage_settle': self.settle, 'stage_preflight': self.preflight,
               'stage_verify_signature': native_metadata.verify_stage_signature, 'stage_sync': native_metadata.stage_sync}
        return state, ctx

    def test_settle_after_revive(self):
        from modules24 import native_missions
        state, ctx = self.state_and_context(10101)
        ctx['revive_prices'] = native_missions.load(CATALOG)['revive_prices']
        _, packets = self.run_stage(state, ctx, 10101, revive=True)
        self.assertEqual(dict(packets)[46][:2], b'\x08\x00')
        self.assertEqual(battle_stage.revive(state, b'', ctx)[0][1][:2], b'\x08\x04')

    def run_stage(self, state, ctx, sid, revive=False, challenges=()):
        begin = battle_stage._uint(1, sid) + battle_stage._uint(2, 101)
        packets = battle_stage.stage_begin(state, begin, ctx)
        self.assertEqual(battle_stage._scalar(battle_stage._fields(packets[0][1]), 1), 0)
        active = state['stage_runtime']['active']
        if revive:
            self.assertEqual(dict(battle_stage.revive(state, b'', ctx))[107], b'\x08\x00\x10\x01')
        body = battle_stage._uint(1, sid) + battle_stage._uint(2, 1)
        body += b''.join(battle_stage._uint(6, i) for i in challenges)
        for row in active['drop_plan']:
            item = b''.join(battle_stage._uint(i, row[k]) for i, k in ((1, 'item_id'), (2, 'level'), (3, 'num')))
            body += battle_stage._message_field(7, item)
        sign = hashlib.sha256(body + active['sign_key'].encode('utf-8') + b'A0SL8WDU2DS').hexdigest().encode('ascii')
        request = battle_stage._message_field(1, body) + battle_stage._message_field(2, sign)
        return request, battle_stage.stage_end(state, request, ctx)

    def test_first_clear_grants_and_syncs_and_replay_is_idempotent(self):
        state, ctx = self.state_and_context(20101)
        request, packets = self.run_stage(state, ctx, 20101)
        self.assertEqual(battle_stage._scalar(battle_stage._fields(packets[0][1]), 1), 0)
        avatar = next(a for a in state['avatar_list'] if a['avatar_id'] == 102)
        self.assertEqual((avatar['star'], avatar['fragment']), (0, 1))
        self.assertEqual(next(x['num'] for x in state['material_list'] if x['id'] == 4010), 1)
        sync = next(body for cmd, body in packets if cmd == 25)
        decoded = proto24.decode('GetAvatarDataRsp', sync)
        avatars = [proto24.decode('Avatar', row) for row in decoded['avatar_list']]
        self.assertTrue(any(a['avatar_id'] == 102 and a['fragment'] == 1 for a in avatars))
        before = deepcopy(state)
        replay = battle_stage.stage_end(state, request, ctx)
        self.assertEqual(replay, [packets[0]])
        self.assertEqual(state, before)

    def test_full_fragment_is_deferred(self):
        state, ctx = self.state_and_context(20101)
        state['avatar_list'].append({'avatar_id': 102, 'star': 0, 'level': 1, 'exp': 0, 'fragment': 2999,
                                     'touch_goodfeel': 0, 'stage_goodfeel': 0})
        request, packets = self.run_stage(state, ctx, 20101)
        self.assertEqual(battle_stage._scalar(battle_stage._fields(packets[0][1]), 1), 0)
        self.assertEqual(next(a['fragment'] for a in state['avatar_list'] if a['avatar_id'] == 102), 2999)
        self.assertIn([10102, 0, 1], state['signin_pending']['items'])
        before = deepcopy(state)
        self.assertEqual(battle_stage.stage_end(state, request, ctx), [packets[0]])
        self.assertEqual(state, before)

    def test_ordinary_first_clear_including_equipment(self):
        state, ctx = self.state_and_context(10101)
        _, packets = self.run_stage(state, ctx, 10101)
        self.assertEqual(battle_stage._scalar(battle_stage._fields(packets[0][1]), 1), 0)
        self.assertTrue(any(x['id'] == 20041 for x in state['weapon_list']))
        self.assertTrue(any(x['id'] == 4001 and x['num'] == 3 for x in state['material_list']))

    def test_full_material_and_fragment_redelivery(self):
        from modules24 import modes_social, native_missions
        state, ctx = self.state_and_context(20101)
        state['material_list'] = [{'id':4010, 'num':9999}]
        state['avatar_list'].append(dict(avatar_id=102, star=0, level=1, exp=0, fragment=2999))
        _, packets = self.run_stage(state, ctx, 20101)
        self.assertEqual(packets[0][1][:2], b'\x08\x00')
        self.assertEqual(state['signin_pending']['items'], [[4010,0,1], [10102,0,1]])
        ctx.update(native_missions.load(CATALOG))
        modes_social.newbie_data(state,b'',ctx)
        self.assertEqual(len(state['signin_pending']['items']),2)
        next(row for row in state['material_list'] if row['id']==4010)['num']=100
        next(row for row in state['avatar_list'] if row['avatar_id']==102)['fragment']=100
        for _ in range(2):
            modes_social.newbie_data(state,b'',ctx)
            self.assertNotIn('signin_pending',state)
            self.assertEqual(next(row['num'] for row in state['material_list'] if row['id']==4010),101)
            self.assertEqual(next(row['fragment'] for row in state['avatar_list'] if row['avatar_id']==102),101)

    def test_invalid_equipment_not_queued(self):
        state, ctx = self.state_and_context(10101)
        state['main']['equipment_size_limit']=len(state['weapon_list'])+len(state['stigmata_list'])
        with self.assertRaisesRegex(ValueError,'invalid equipment level'):
            self.settle(deepcopy(state), self.config(10101), {'avatar_id_list':[101]},
                        [{'item_id':20041,'level':99999,'num':1}], [])

    def test_unknown_drop_rejected(self):
        state, ctx = self.state_and_context(20101)
        config = deepcopy(self.config(20101))
        config['firstDisplayDropList'] = [(999999999, 0, 1)]
        with self.assertRaisesRegex(ValueError, 'ambiguous first-clear item metadata'):
            self.plan(state, config, {})

    def test_unplanned_signed_drop_is_rejected(self):
        state, ctx = self.state_and_context(20101)
        battle_stage.stage_begin(state, battle_stage._uint(1, 20101) + battle_stage._uint(2, 101), ctx)
        active = state['stage_runtime']['active']
        item = battle_stage._uint(1, 10102) + battle_stage._uint(2, 0) + battle_stage._uint(3, 999)
        body = battle_stage._uint(1, 20101) + battle_stage._uint(2, 1) + battle_stage._message_field(7, item)
        sign = hashlib.sha256(body + active['sign_key'].encode() + b'A0SL8WDU2DS').hexdigest().encode()
        request = battle_stage._message_field(1, body) + battle_stage._message_field(2, sign)
        before = deepcopy(state)
        packets = battle_stage.stage_end(state, request, ctx)
        self.assertEqual(battle_stage._scalar(battle_stage._fields(packets[0][1]), 1), 3)
        self.assertEqual(state, before)


if __name__ == '__main__':
    unittest.main()
