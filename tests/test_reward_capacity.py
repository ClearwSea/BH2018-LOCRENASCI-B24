"""Integration checks against the extracted native catalog (BH24_RUNTIME overrides path)."""
import os
import sys
import unittest
from copy import deepcopy
from datetime import date
from pathlib import Path
from unittest.mock import patch

# Run in a separate Python process to exercise the APK's exact provider adapters.
RUNTIME = Path(os.environ.get('BH24_RUNTIME', Path(__file__).resolve().parents[1] / 'work/runtime')).resolve()
CATALOG = RUNTIME / 'docs/native-catalog.json'
sys.path.insert(0, str(RUNTIME / 'tools'))
from modules24 import business_clock24, economy_gacha as economy, native_missions
from modules24.router import Router, default_helpers
from proto24 import iter_fields, varint
from server24 import AccountState

def wire(*values):
    return b''.join(varint(tag << 3) + varint(value) for tag, value in values)


class RewardCapacity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.context = native_missions.load(CATALOG)
        cls.router = Router([economy], default_helpers())

    def setUp(self):
        self.account = AccountState()
        self.ctx = dict(self.context, business_now=business_clock24.start_timestamp(date(2026, 12, 14)))
        self.account.data['main']['scoin'] = 100000000

    def call(self, cmd, payload, expected):
        packets = self.account.dispatch_module(self.router, cmd, payload, self.ctx)
        response = [body for number, body in packets if number == cmd + 1]
        self.assertEqual(len(response), 1)
        self.assertEqual(dict((n, v) for n, w, v in iter_fields(response[0]) if w == 0)[1], expected)
        return packets

    def material(self, identity, amount):
        rows = self.account.data['material_list']
        rows[:] = [row for row in rows if row['id'] != identity] + [{'id': identity, 'num': amount}]

    def test_shop_capacity_and_payment(self):
        gid = economy.shop24.identity(1, 3001)
        req = wire((1, 1), (2, gid))
        self.material(3001, int(self.ctx['shop_materials'][3001]['quantityLimit']))
        before = deepcopy(self.account.data)
        self.call(203, req, 1)
        self.assertEqual(self.account.data, before)
        self.material(3001, 9899)
        self.call(203, req, 0)
        self.assertEqual(self.account.data['main']['scoin'], 99995000)
        self.assertEqual(next(x['num'] for x in self.account.data['material_list'] if x['id'] == 3001), 9999)
        self.assertEqual(self.account.data['shop_runtime']['daily_records'][f'1:{gid}'], 1)
        before = deepcopy(self.account.data)
        self.call(203, req, 1)
        self.assertEqual(self.account.data, before)

    def test_mission_capacity_and_retry(self):
        native_missions.record_growth_event(self.account.data, 'stigmata_power_up', date(2026, 12, 14))
        self.ctx['mission_synchronize'](self.account.data, date(2026, 12, 14))
        self.material(3006, 9999)
        req = wire((1, 38008))
        before = deepcopy(self.account.data)
        self.call(114, req, 1)
        self.assertEqual(self.account.data, before)
        self.material(3006, 9996)
        self.call(114, req, 0)
        self.assertEqual(next(r['status'] for r in self.account.data['mission_list'] if r['mission_id'] == 38008), 5)
        self.assertEqual(next(x['num'] for x in self.account.data['material_list'] if x['id'] == 3006), 9999)
        before = deepcopy(self.account.data)
        self.call(114, req, 3)
        self.assertEqual(self.account.data, before)

    def test_duty_capacity_and_retry(self):
        self.account.data['mission_duty'] = {'day':'2026-12-14', 'week':'2026-12-14', 'daily_duty_point':30}
        self.material(3108, 999999)
        req = wire((1, 1), (2, 1))
        before = deepcopy(self.account.data)
        self.call(288, req, 1)
        self.assertEqual(self.account.data, before)
        self.material(3108, 999949)
        self.call(288, req, 0)
        self.assertEqual(self.account.data['mission_duty']['has_take_daily_duty_id_list'], [1])
        self.assertEqual(next(x['num'] for x in self.account.data['material_list'] if x['id'] == 3108), 999999)
        before = deepcopy(self.account.data)
        self.call(288, req, 3)
        self.assertEqual(self.account.data, before)

    def test_other_errors_propagate_and_malformed_reply(self):
        gid = economy.shop24.identity(1, 3001)
        req = wire((1, 1), (2, gid))
        before = deepcopy(self.account.data)
        with patch.dict(self.ctx, {'grant_reward': lambda *_: (_ for _ in ()).throw(ValueError('bad provider'))}):
            with self.assertRaisesRegex(ValueError, 'bad provider'):
                self.account.dispatch_module(self.router, 203, req, self.ctx)
        self.assertEqual(self.account.data, before)
        for cmd in (114, 203, 288):
            packet = economy.reward_error(cmd, b'\x80')
            self.assertEqual(packet[0][0], cmd + 1)
            self.assertEqual(next(iter_fields(packet[0][1])), (1, 0, 1))

    def test_native_scoin_cap_reports_credited_amount(self):
        reward = self.ctx['mission_rewards'][10004]
        self.assertGreater(reward['scoin'], 10)
        self.account.data['main']['scoin'] = 99999990
        encoded, _ = self.ctx['grant_reward'](self.account.data, reward)
        self.assertEqual(self.account.data['main']['scoin'], 100000000)
        fields = {n: v for n, w, v in iter_fields(encoded) if w == 0}
        self.assertEqual(fields[2], 10)


if __name__ == '__main__':
    unittest.main()
