"""Run against a built SEA runtime: python test_signin_capacity.py PATH_TO_RUNTIME."""
import sys
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest

if __name__ == '__main__':
    stage = Path(sys.argv.pop(1)).resolve()
    sys.path.insert(0, str(stage / 'tools'))
    from modules24 import native_missions, modes_social
    from modules24.router import Router, default_helpers
    from server24 import AccountState
    from proto24 import iter_fields
    context = native_missions.load(stage / 'docs/native-catalog.json')
    router = Router([modes_social], default_helpers())


@unittest.skipUnless(__name__ == '__main__', 'requires extracted SEA runtime')
class SigninCapacity(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.a = AccountState(Path(folder.name) / 'account.json')
        self.a.data['main']['level'] = 1
        self.a.data['material_list'] = [{'id': 7033, 'num': 9999}]
        self.ctx = dict(context, newbie_today=date(2026, 12, 1), signin_today=date(2026, 12, 8))

    def call(self, cmd, day=0, code=0):
        packet = self.a.dispatch_module(router, cmd, bytes([8, day]) if day else b'', self.ctx)[0]
        self.assertEqual(packet[0], cmd + 1)
        self.assertEqual(next(iter_fields(packet[1])), (1, 0, code))

    def test_missed_days_and_recovery(self):
        self.call(334)
        for day in (2, 3):
            self.ctx['newbie_today'] = date(2026, 12, day)
            self.call(334)
        self.call(336, 2, 1)
        for day in (1, 2, 3):
            self.call(336, day)
        self.call(336, 3, 1)
        self.a = AccountState(self.a.path)
        self.assertEqual(self.a.data['signin_pending']['items'], [[7033, 0, 3]])
        self.a.data['material_list'][0]['num'] = 9998
        self.call(334)
        self.assertEqual(self.a.data['signin_pending']['items'], [[7033, 0, 2]])
        self.a.data['material_list'][0]['num'] = 100
        with patch.object(self.a, '_save', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.call(334)
        self.assertEqual(self.a.data['material_list'][0]['num'], 100)
        self.call(334)
        self.a = AccountState(self.a.path)
        self.call(334)
        self.assertNotIn('signin_pending', self.a.data)
        self.assertEqual(self.a.data['material_list'][0]['num'], 102)

    def test_equipment(self):
        data = self.a.data
        count = len(data['weapon_list']) + len(data['stigmata_list'])
        data['main']['equipment_size_limit'] = count
        self.call(336, 1)
        self.assertIn([30344, 10, 1], self.a.data['signin_pending']['items'])
        self.a = AccountState(self.a.path)
        self.call(334)
        self.call(334)
        self.assertEqual(len(self.a.data['weapon_list']) + len(self.a.data['stigmata_list']), count+1)

    def test_monthly(self):
        self.a.data['main']['scoin'] = 100000000
        self.a.data['material_list'] = [{'id': k, 'num': int(v['quantityLimit'])}
                                        for k,v in context['shop_materials'].items()]
        self.call(123)
        self.call(123, code=1)
        self.a = AccountState(self.a.path)
        pending = self.a.data['signin_pending']
        self.assertTrue(pending['items'])
        self.a.data['main']['scoin'] = 0
        self.a.data['material_list'] = []
        self.call(121)
        self.call(121)
        self.assertNotIn('signin_pending', self.a.data)
        self.assertEqual(self.a.data['main']['scoin'], pending['scoin'])
        self.assertEqual({x['id']: x['num'] for x in self.a.data['material_list']},
                         {i: n for i, _, n in pending['items']})


if __name__ == '__main__':
    unittest.main()
