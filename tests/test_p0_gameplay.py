"""P0 regressions. Set BH24_RUNTIME to repeat against an extracted APK."""
import os
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

runtime = os.environ.get("BH24_RUNTIME")
sys.path.insert(0, str(Path(runtime) / 'tools' if runtime else Path(__file__).resolve().parents[1] / 'src'))
import proto24
import server24
from modules24 import avatar_equip, island24
from modules24.router import Router, default_helpers


class GameplayRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = avatar_equip.load_growth_catalog(Path(runtime) / 'docs/native-catalog.json') if runtime else {
            'playerleveldata': {80: {'stamina': '160'}},
            'stigmatadata': {30007: {'canRefine': '1', 'affixTreeId': '1'}},
            'affixtreenode': {1: {'refineCost_core': '8001:1'}},
            'affixlist': {10201: {}, 10202: {}},
        }
        cls.router = Router([avatar_equip, island24], default_helpers())

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'test.json'
        self.a = server24.AccountState(self.path)
        self.ctx = {'growth_catalog': self.catalog, 'business_now': 10000}

    def send(self, cmd, body):
        return self.a.dispatch_module(self.router, cmd, body, self.ctx)

    def prepare(self):
        st = self.a.data
        st['stigmata_list'] = [dict(unique_id=100, id=30007, level=1, exp=0, is_affix_identify=True)]
        st['material_list'] = [dict(id=8001, num=1)]
        st['stigmata_affixes'] = {'100': dict(slot_num=2, refine_value=3, wait_select_rune_list=[],
            rune_list=[dict(rune_id=10201, strength_percent=100), dict(rune_id=10202, strength_percent=99)])}
        self.a._save(st)
        return st

    def test_promote_and_reload(self):
        self.prepare()
        packets = self.send(332, b'\x08\x64')
        self.assertEqual([cmd for cmd, _ in packets], [27, 333])
        self.assertEqual(packets[-1][1], b'\x08\x00')
        snap = proto24.decode('GetEquipmentDataRsp', packets[0][1])
        item = proto24.decode('Stigmata', snap['stigmata_list'][0])
        self.assertEqual(item['promote_times'], 1)
        self.assertEqual(dict((n, v) for n, w, v in proto24.iter_fields(item['rune_list'][1]))[2], 100)
        st = server24.AccountState(self.path).data
        self.assertEqual(st['material_list'][0]['num'], 0)
        self.assertEqual([r['strength_percent'] for r in st['stigmata_affixes']['100']['rune_list']], [100,100])
        self.assertEqual(self.send(332, b'\x08\x64'), [(333, b'\x08\x05')])

    def test_promote_failures(self):
        st = self.prepare()
        for body, code in [(b'', 1), (b'\x08\x32', 2), (b'\x08\x64'*2, 1)]:
            self.assertEqual(self.send(332, body), [(333, bytes([8,code]))])
        st['material_list'][0]['num'] = 0
        self.assertEqual(self.send(332, b'\x08\x64'), [(333,b'\x08\x03')])
        st['stigmata_list'][0]['is_affix_identify'] = False
        self.assertEqual(self.send(332, b'\x08\x64'), [(333,b'\x08\x04')])
        st = self.prepare()
        st['stigmata_affixes']['100']['wait_select_rune_list'] = [dict(rune_id=10201, strength_percent=30)]
        self.assertEqual(self.send(332, b'\x08\x64'), [(333,b'\x08\x05')])
        self.assertEqual(st['material_list'][0]['num'], 1)

    def test_failed_commit(self):
        original = deepcopy(self.prepare())
        with patch.object(self.a, '_save', side_effect=OSError('disk full')), self.assertRaises(OSError):
            self.send(332, b'\x08\x64')
        self.assertEqual(self.a.data, original)
        self.assertEqual(server24.AccountState(self.path).data, original)

    def test_promotion_limit_survives_reload(self):
        st = self.prepare()
        st['stigmata_list'][0]['promote_times'] = 9
        st['stigmata_affixes']['100']['rune_list'][1]['strength_percent'] = 30
        st['material_list'][0]['num'] = 2
        self.assertEqual(self.send(332, b'\x08\x64')[-1], (333,b'\x08\x00'))
        self.a = server24.AccountState(self.path)
        self.assertEqual(self.a.data['stigmata_list'][0]['promote_times'], 10)
        self.assertEqual(self.send(332, b'\x08\x64'), [(333,b'\x08\x06')])
        self.assertEqual(self.a.data['material_list'][0]['num'], 1)
        config = server24.response('GetConfig', {}, self.a, self.ctx)
        self.assertEqual(proto24.decode('GetConfigRsp', proto24.encode('GetConfigRsp', config))['stigmata_promote_max_times'], 10)

    def test_single_slot_and_repeated_promotion(self):
        st = self.prepare()
        aff = st['stigmata_affixes']['100']
        aff['slot_num'] = 1
        aff['rune_list'] = [dict(rune_id=10201, strength_percent=40)]
        self.assertEqual(self.send(332, b'\x08\x64')[-1], (333,b'\x08\x00'))
        self.assertEqual(self.send(332, b'\x08\x64'), [(333,b'\x08\x03')])
        saved = server24.AccountState(self.path).data['stigmata_affixes']['100']
        self.assertEqual(saved['rune_list'], [dict(rune_id=10201, strength_percent=41)])
        self.assertEqual((saved['slot_num'], saved['refine_value'], saved['wait_select_rune_list']), (1,3,[]))

    def main(self, seconds, types=(7,)):
        self.ctx['business_now'] = 10000 + seconds
        out = server24.response('GetMainData', {'type_list': list(types)}, self.a, self.ctx)
        return proto24.decode('GetMainDataRsp', proto24.encode('GetMainDataRsp', out))

    def test_recovery_and_poll(self):
        self.a.data['main'].update(level=80, stamina=70, stamina_recover_left_time=0)
        r = self.main(0)
        self.assertFalse(r['is_all'])
        self.assertNotIn('scoin', r)
        self.assertEqual(r['stamina_recover_left_time'], 360)
        self.assertEqual(self.main(359)['stamina_recover_left_time'], 1)
        self.assertEqual(self.main(360)['stamina'], 71)
        self.a = server24.AccountState(self.path)
        self.assertEqual(self.main(725)['stamina'], 72)
        self.assertEqual(self.main(725)['stamina_recover_left_time'], 355)
        self.assertEqual(self.main(725)['stamina'], 72)
        self.assertEqual(self.main(36000)['stamina'], 160)
        self.assertNotIn('stamina_next_at', self.a.data)
        self.a.data['main']['stamina'] = 199
        self.assertEqual(self.main(40000)['stamina'], 199)
        self.assertTrue(self.main(40000, (0,7))['is_all'])
        self.assertNotIn('stamina', self.main(40000, (10,)))
        self.assertFalse(self.main(40000, (7,10))['is_all'])

    def test_spend_then_restart(self):
        self.a.data['main'].update(level=80, stamina=160)
        def spend(cmd, state, body, ctx):
            state['main']['stamina'] -= 10
            return [(44,b'')]
        with patch.object(self.router, 'dispatch', side_effect=spend):
            self.send(43,b'')
        self.a = server24.AccountState(self.path)
        self.assertEqual(self.main(720)['stamina'], 152)

    def test_legacy_partial_interval_and_clock_rollback(self):
        self.a.data['main'].update(level=80, stamina=157, stamina_recover_left_time=30)
        self.assertEqual(self.main(0)['stamina_recover_left_time'], 30)
        self.assertEqual(self.main(30)['stamina'], 158)
        self.assertEqual(self.main(-500)['stamina'], 158)
        self.assertEqual(self.main(389)['stamina'], 158)
        self.assertEqual(self.main(390)['stamina'], 159)
        self.assertEqual(self.main(750)['stamina'], 160)
        self.assertEqual(self.main(750)['stamina_recover_left_time'], 0)

    def test_island_mixed_save(self):
        st = self.a.data
        st['main']['level'] = 22
        st['cabin_list'] = [dict(type=i, level=0, extend_grade=0, tech_list=[], level_up_end_time=0)
                            for i in range(1,11)]
        st['cabin_list'][2].update(level=2, extend_grade=2, tech_list=[{'pos_x':1,'pos_y':2}])
        def query():
            result = server24.response('GetIsland', {}, self.a, self.ctx)
            return [proto24.decode('Cabin', r)['level'] for r in result['cabin_list']]
        self.assertEqual(query().count(0), 9)
        st['main']['level'] = 23
        before = deepcopy(st['cabin_list'][2])
        self.assertEqual(query().count(1), 9)
        self.a = server24.AccountState(self.path)
        self.assertEqual(query().count(1), 9)
        self.assertEqual(self.a.data['cabin_list'][2], before)
