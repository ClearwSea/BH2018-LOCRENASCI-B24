"""Round 3 persistence and editor regressions using the packaged runtime."""
import json
import tempfile
import time
import unittest
import uuid
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import test_round1 as base
import editor_entry24
import gm_entry24
import proto24
import server24
from modules24 import business_clock24 as clock, gm_mailbox24, presets_gm, editor_api24


class Persistence(unittest.TestCase):
    setUpClass = classmethod(base.ResourceAccounting.setUpClass.__func__)
    account = base.ResourceAccounting.account
    send = base.ResourceAccounting.send

    def test_history_roundtrip(self):
        a = self.account()
        a.data.update(gm_nonces=[str(uuid.UUID(int=i)) for i in range(512)],
                      stage_runtime=dict(settlements=[dict(digest=str(i),response='0800') for i in range(512)]),
                      local_recharge_runtime=dict(orders={str(i):dict(amount=60) for i in range(512)}),
                      gacha_runtime=dict(history=[dict(item=i) for i in range(512)]))
        server24.normalize_account(a.data)
        with tempfile.TemporaryDirectory() as tmp:
            a.path = Path(tmp)/'account.json'
            a._save(a.data)
            self.assertIn('_b24_z1',a.path.read_text('utf8'))
            self.assertEqual(server24.AccountState(a.path).data,a.data)
            self.assertEqual(editor_entry24._validated(a.path.read_text('utf8')),a.data)
            data = json.loads(a.path.read_bytes())
            data['gm_nonces']['_b24_z1'] = 'broken!'
            with self.assertRaises(ValueError):
                server24.normalize_account(data)

    def test_old_save_replaces_extended_account(self):
        a = self.account()
        old = deepcopy(a.data)
        a.data['endless_runtime'] = dict(progress=2)
        presets_gm.replace_state(a,old)
        self.assertNotIn('endless_runtime',a.data)
        with self.assertRaises(ValueError):
            presets_gm.replace_state(a,dict(old,schema=True))

    def test_read_only_and_template(self):
        a = self.account()
        pushes = []
        with tempfile.TemporaryDirectory() as tmp:
            a.path = Path(tmp)/'account.json'
            a._save(a.data)
            m = gm_mailbox24.Mailbox(tmp,a,self.ctx,base.RUNTIME/'docs/native-catalog.json',pushes.append)
            def cmd(action):
                return dict(nonce=str(uuid.uuid4()),expires=int(time.time()*1000)+30000,action=action)
            before = deepcopy(a.data)
            with patch.object(a,'_save',wraps=a._save) as save:
                for act in ('shop_catalog','supply_state','supply_history')*2:
                    m.execute(cmd(act))
                save.assert_not_called()
                self.assertEqual(before,a.data)
                request = dict(cmd('grant_template'),items=[20001]+[next(int(r['ID']) for r in self.catalog['stigmatadata'] if presets_gm._available(r) and int(r['baseType'])==slot) for slot in (1,2,3)],maxed=False)
                gm_entry24.handle(m,request,None)
                self.assertEqual(save.call_count,1)
                with self.assertRaises(ValueError):
                    gm_entry24.handle(m,request,None)
            self.assertEqual(len(pushes),1)
            self.assertEqual([c for c,_ in pushes[0]],[11,25,27])
            self.assertTrue(proto24.decode('GetMainDataRsp',pushes[0][0][1])['is_all'])
            self.assertEqual(len(a.data['stigmata_list']),3)

    def test_progress_editor(self):
        a = self.account()
        raw = json.dumps(a.data)
        with patch.object(editor_entry24,'CATALOG',self.catalog), patch.object(editor_entry24,'_STAGE',base.RUNTIME):
            def edit(**op):
                return json.loads(editor_entry24.apply(raw,json.dumps(op)))
            with self.assertRaises(ValueError):
                edit(op='cabin',cabin_type=3,level=999,extend_grade=99)
            edit(op='cabin',cabin_type=3,level=1,extend_grade=1)
            edited = edit(op='story_unlock',stage_id=10110)
            self.assertEqual({r['id'] for r in edited['stage_list'] if r['is_done']},set(range(10101,10111)))
            self.assertTrue(edited['mission_list'])

    def test_limits(self):
        a = self.account()
        for k,n in [('stamina',1000),('friends_point',100001),('skill_point',51),('mcoin',2**32-1)]:
            with self.assertRaises(ValueError):
                editor_api24.apply(a,self.catalog,dict(op='resources',values={k:n}))

    def test_clock(self):
        a = self.account()
        now = self.ctx['business_now']
        day = clock.today(self.ctx)
        self.assertEqual(clock.retained_date(day.isoformat(),day.replace(day=1)),day)
        a.data['main'].update(stamina=1,stamina_recover_left_time=0)
        a.data['stamina_next_at'] = now+31536000
        clock.recover_stamina(a.data,self.ctx)
        self.assertEqual(a.data['stamina_next_at'],now+360)
        clock.recover_stamina(a.data,dict(self.ctx,business_now=now+360))
        self.assertEqual(a.data['main']['stamina'],2)
