import os,sys
from pathlib import Path
from copy import deepcopy
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from datetime import date
from unittest.mock import patch
import unittest
base=Path(os.environ.get('BH24_RUNTIME', Path(__file__).resolve().parents[1] / 'work/runtime')).resolve()
sys.path.insert(0,str(base/'tools'))
from modules24 import battle_stage as b, native_missions, native_metadata, business_clock24 as clock
from modules24.router import Router, default_helpers
from proto24 import iter_fields
from server24 import AccountState
import game24
cat=base/'docs/native-catalog.json'
meta,sc,av,pl,se,pf=b.load_compat_stage_provider(cat)
c=native_missions.load(cat)
c.update(stage_config=sc,stage_available=av,stage_plan=pl,stage_settle=se,stage_preflight=pf,
         stage_verify_signature=native_metadata.verify_stage_signature)
r=Router([b],default_helpers())
day=clock.start_timestamp(date(2026,12,14))

class StageRecovery(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'save.json'
        self.a=AccountState(self.path)
        self.a.data['stage_list'][0].update(is_done=True,progress=1)
        self.a.data['stage_list'].extend([
            dict(id=20131,is_done=True,progress=sc(20131)['maxProgress']),
            dict(id=20132,is_done=True,progress=1,enter_times=3,reset_times=1),
            dict(id=30101,is_done=True,progress=1,enter_times=2,assist_enter_times=1)])
    def begin(self,sid,t):
        out=self.a.dispatch_module(r,43,b._uint(1,sid)+b._uint(2,101),dict(c,business_now=t))
        return next(iter_fields(out[0][1]))[2]
    def restart(self):
        self.a=AccountState(self.path)
        with game24.create_game(0,SimpleNamespace(state=self.a),c):
            pass
        self.a=AccountState(self.path)
    def test_attempts(self):
        self.assertEqual(self.begin(20132,day-1),7)
        self.restart()
        self.assertEqual(self.begin(20132,day),0)
        self.assertEqual(self.begin(20132,day+1),0)
        self.assertEqual(self.a.data['stage_list'][2]['enter_times'],1)
        self.assertEqual(self.a.data['stage_list'][2]['reset_times'],0)
        self.assertEqual(self.a.data['stage_list'][3]['enter_times'],0)
        self.assertEqual(self.a.data['stage_list'][3]['assist_enter_times'],0)
    def test_snapshot_rollover(self):
        self.a.data['stage_list'][0]['enter_times']=9
        for t in (day-1,day):
            self.a.dispatch_module(r,41,b'',dict(c,business_now=t))
        self.assertEqual([x.get('enter_times') for x in self.a.data['stage_list']],[9,0,0,0])
    def test_recovery(self):
        self.assertEqual(self.begin(10102,day),0)
        before=deepcopy(self.a.data)
        self.assertEqual(self.begin(10101,day),1)
        with patch.object(self.a,'_save',side_effect=OSError('disk full')):
            with self.assertRaises(OSError): b.recover_interrupted_stage(self.a)
        self.assertEqual(self.a.data,before)
        self.restart()
        before['stage_runtime']['active']=None
        self.assertEqual(self.a.data,before)
        self.assertEqual(self.begin(10101,day),0)
    def test_training_untouched(self):
        self.a.data['stage_runtime']={'active':{'kind':'battle_lab24','stage_id':7}}
        before=deepcopy(self.a.data)
        b.recover_interrupted_stage(self.a)
        self.assertEqual(self.a.data,before)
    def test_all_plans(self):
        count=0
        for sid,cfg in sc.stage_configs.items():
            plan=pl(self.a.data,cfg,{})
            self.assertEqual(len(plan),len(cfg['firstDisplayDropList']))
            if any(row['item_id'] in c['shop_fragments'] for row in plan):
                count+=1
                p=deepcopy(self.a.data)
                target=next((x for x in p['stage_list'] if x['id']==sid),{'id':sid})
                pf(p,cfg,target,plan,[101])
        self.assertEqual((len(sc.stage_configs),count),(2503,304))
if __name__=='__main__':unittest.main()
