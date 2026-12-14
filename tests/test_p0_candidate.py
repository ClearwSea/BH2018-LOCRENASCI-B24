"""Regression tests for the actual SEA catalog shipped with each candidate."""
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
    sys.path[:0] = [str(root/'tools'), str(Path(__file__).resolve().parents[1] /
                      'src/probe/android-server-probe/app/src/r15/python')]
    import r15_entry, game24, server24
    from modules24 import island24
    from modules24.battle_stage import _uint as u


@unittest.skipUnless(runtime, 'requires BH24_RUNTIME native catalog')
class Candidate(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = r15_entry.make_context(root)

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/'account.json'
        self.acc = server24.AccountState(self.path)
        srv = game24.create_game(0, SimpleNamespace(state=self.acc, uid=1), self.ctx)
        srv.server_close()
        self.srv = srv
        self.router = srv.router

    def send(self, cmd, raw, rsp, code=0):
        packets = self.acc.dispatch_module(self.router, cmd, raw, self.ctx)
        self.assertEqual([b[:2] for n,b in packets if n == rsp], [u(1,code)])
        return dict(packets)[rsp]

    def test_identify_refine_select_and_promote(self):
        from modules24.battle_stage import _message_field as msg
        self.acc.data['stigmata_list'].append(dict(unique_id=9001,id=30007,level=1,exp=0))
        self.acc.data['material_list'] = [dict(id=8101,num=20),dict(id=8001,num=2)]
        uid = u(1,9001)
        self.send(191,uid,192)
        def refine(amount):
            cost = msg(1,u(1,1)+u(2,8101)+u(3,amount))
            self.send(193,u(1,1)+u(2,9001)+msg(3,cost),194)
        if self.acc.data['stigmata_affixes']['9001']['slot_num'] == 0:
            refine(10)
        refine(self.acc.data['stigmata_affixes']['9001']['slot_num'])
        self.send(332,uid,333,5)
        self.send(195,uid+u(2,1),196)
        self.acc.data['stigmata_affixes']['9001']['rune_list'][0]['strength_percent'] = 80
        self.send(332,uid,333)
        self.assertEqual(server24.AccountState(self.path).data['material_list'][1]['num'],1)

    def test_revive_retry_and_spending(self):
        self.send(106,b'',107,4)
        self.acc.data['stage_runtime'] = {'active': {'stage_id':10101}}
        balance = self.acc.data['main']['hcoin']
        self.send(106,u(1,1),107,1)
        self.assertEqual(self.send(106,b'',107),u(1,0)+u(2,1))
        self.assertEqual(balance,self.acc.data['main']['hcoin'])
        self.send(106,b'',107)
        self.assertEqual(self.send(106,u(1,1),107),u(1,0)+u(2,2))
        self.assertEqual(balance-30,self.acc.data['main']['hcoin'])
        self.acc.data['main'].update(hcoin=0,free_hcoin=0,pay_hcoin=0)
        self.send(106,b'',107,2)
        with patch.dict(self.ctx,stage_config=lambda _: dict(reviveTimes=2)):
            self.send(106,b'',107,3)
        self.assertEqual(self.acc.data['stage_runtime']['active']['revive_times'],2)

    def test_potion_reload_full_and_insufficient(self):
        self.acc.data['material_list'] = [dict(id=7033,num=4)]
        self.acc.data['main']['stamina'] = 70
        raw = u(1,7033)
        self.send(251,raw+u(2,5),252,2)
        self.assertIn(u(4,90), self.send(251,raw+u(2,3),252))
        self.acc = server24.AccountState(self.path)
        self.assertEqual(self.acc.data['main']['stamina'],160)
        self.send(251,raw+u(2,1),252,6)
        self.assertEqual(self.acc.data['material_list'][0]['num'],1)

    def test_select_and_drop(self):
        self.acc.data['material_list'] = [dict(id=7281,num=1),dict(id=3124,num=2)]
        raw = u(1,7281)+u(2,1)
        self.send(251,raw,252,1)
        self.send(251,raw+u(3,1),252,1)
        self.send(251,raw+u(3,999),252,1)
        self.send(251,raw+u(3,200072),252)
        self.send(251,u(1,3124)+u(2,2),252)
        inventory = {r['id']:r['num'] for r in server24.AccountState(self.path).data['material_list']}
        self.assertEqual((inventory[7281],inventory[3124]),(0,0))
        self.assertIn(inventory[3122],range(4,11))

    def test_capacity_rollback(self):
        limit = int(self.ctx['shop_materials'][3122]['quantityLimit'])
        self.acc.data['material_list'] = [dict(id=3124,num=1),dict(id=3122,num=limit)]
        self.send(251,u(1,3124)+u(2,1),252,4)
        self.assertEqual(self.acc.data['material_list'][0]['num'],1)
        self.acc.data['main']['scoin'] = 100000000
        self.acc.data['material_list'] = [dict(id=7017,num=1)]
        self.send(251,u(1,7017)+u(2,1),252,4)
        self.assertEqual(self.acc.data['material_list'][0]['num'],1)

    def test_protect_batch_and_reload(self):
        raw = u(2,1)+bytes([26,1,2])
        self.send(74,u(1,1)+raw+u(3,99999),75,2)
        self.assertFalse(self.acc.data['weapon_list'][0].get('is_protected'))
        self.send(74,u(1,1)+raw,75)
        self.acc = server24.AccountState(self.path)
        for name in ('weapon_list','stigmata_list'):
            self.assertTrue(self.acc.data[name][0]['is_protected'])
        self.send(74,raw,75)
        for name in ('weapon_list','stigmata_list'):
            self.assertFalse(self.acc.data[name][0]['is_protected'])

    def test_locked_recycle(self):
        self.acc.data['weapon_list'].append(dict(unique_id=9001,id=20001,level=1,exp=0))
        self.acc.data['main']['scoin'] = 1000000
        item = u(2,9001)
        self.send(74,u(1,1)+item,75)
        self.send(179,u(1,3)+item,180,1)
        self.send(74,u(1,0)+item,75)
        self.send(179,u(1,3)+item,180)
        self.assertNotIn(9001,[r['unique_id'] for r in self.acc.data['weapon_list']])

    def test_failure_rollback_and_response(self):
        self.acc._save(self.acc.data)
        before = deepcopy(self.acc.data)
        with patch.object(self.acc,'_save',side_effect=OSError):
            with self.assertRaises(OSError):
                self.send(74,u(1,1)+u(2,1),75)
        def broken(state,raw,ctx):
            state['main']['stamina'] = 1
            return [(27,b'')]
        self.router.registry[74] = broken
        with self.assertRaises(ValueError):
            self.send(74,b'',75)
        self.assertEqual(before,self.acc.data)
        for cmd,rsp in [(74,75),(251,252),(106,107),(332,333),(586,593)]:
            self.assertEqual(game24.failure_packets(cmd,b''),[(rsp,u(1,1))])
        for cmd in (49,589,761):
            self.assertEqual(game24.failure_packets(cmd,b''),[])

    def test_transport_survives_save_failure(self):
        from io import BytesIO
        from threading import Lock
        handler = object.__new__(game24.Handler)
        handler.server = self.srv
        handler.player_uid = 1
        handler.client_address = ('localhost',0)
        handler.send_lock = Lock()
        handler.wfile = BytesIO()
        handler.rfile = BytesIO(game24.frame(74,u(1,1)+u(2,1),uid=1)
                                + game24.frame(26,b'',uid=1))
        self.acc._save(self.acc.data)
        with patch.object(self.acc,'_save',side_effect=OSError), self.assertLogs(level='ERROR'):
            handler.handle()
        handler.wfile.seek(0)
        self.assertEqual(game24.read_frame(handler.wfile),(75,0,1,u(1,1)))
        cmd,_,_,body = game24.read_frame(handler.wfile)
        self.assertEqual((cmd,body[:2]),(27,u(1,0)))
        self.assertFalse(self.acc.data['weapon_list'][0].get('is_protected'))

    def test_native_gates_and_extension(self):
        state = self.acc.data
        state['cabin_list'] = []
        for level,count in [(22,0),(23,4),(33,5),(36,6),(39,10)]:
            state['main']['level'] = level
            rows = island24.ensure_cabin_list(state,self.ctx)
            self.assertEqual(sum(r['level']>0 for r in rows),count)
        state['main']['level'] = 80
        rows[2].update(level=23,extend_grade=2)
        self.send(158,u(1,3),159)
        self.send(158,u(1,3),159,1)
        self.send(160,u(1,3),161)
        self.send(158,u(1,3),159)
        self.assertEqual(self.acc.data['cabin_list'][2]['level'],25)
