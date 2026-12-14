"""SEA B01-B05. Run with BH24_RUNTIME set to the candidate's extracted runtime."""
import os
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

runtime = os.environ.get('BH24_RUNTIME')
if runtime:
    root = Path(runtime)
    sys.path[:0] = [str(root/'tools'),str(Path(__file__).resolve().parents[1] /
                      'src/probe/android-server-probe/app/src/r15/python')]
    import r15_entry, game24, server24, proto24
    from modules24 import dormitory24, business_clock24, editor_api24
    from modules24.battle_stage import _uint as u, _message_field as m


@unittest.skipUnless(runtime, 'requires BH24_RUNTIME')
class BatchB(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.context = r15_entry.make_context(root)

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/'account.json'
        self.acc = server24.AccountState(self.path)
        self.ctx = dict(self.context,business_now=business_clock24.start_timestamp(
            business_clock24.business_date(1800000000))+86340)
        srv = game24.create_game(0,SimpleNamespace(state=self.acc,uid=1),self.ctx)
        srv.server_close()
        self.router = srv.router

    def send(self, cmd, raw=b'', code=0):
        packets = self.acc.dispatch_module(self.router,cmd,raw,self.ctx)
        self.assertEqual(dict(packets)[cmd+1][:2],u(1,code))
        return dict(packets)

    def reload(self):
        self.acc = server24.AccountState(self.path)
        return self.acc.data

    def test_editor_material(self):
        catalog = json.loads((root/'docs/native-catalog.json').read_bytes())
        editor_api24.apply(self.acc,catalog,dict(op='materials',values={'3122':77}))
        self.assertEqual([r['num'] for r in self.reload()['material_list'] if r['id']==3122],[77])

    def test_storage(self):
        self.acc.data['main']['stamina'] = 70
        self.send(747)
        self.send(747,code=5)
        self.send(749,u(1,31),3)
        self.send(749,u(1,8),4)
        self.send(749,u(1,5))
        self.send(747,code=3)
        state = self.reload()
        self.assertEqual((state['main']['stamina'],state['dormitory']['store_stamina'],state['dormitory']['power']),(45,25,10))
        # Cross 04:00 without accumulating a full day of passive overflow.
        self.ctx['business_now'] += 60
        self.send(747)
        self.assertEqual(self.acc.data['dormitory']['store_stamina'],30)

    def test_overflow(self):
        self.acc.data['main'].update(stamina=159,stamina_recover_left_time=0)
        self.send(701)
        self.ctx['business_now'] += 11*360
        self.send(701)
        self.reload()
        self.send(701)
        self.assertEqual(self.acc.data['dormitory']['store_stamina'],3)
        self.assertEqual(self.acc.data['main']['stamina'],160)

    def test_overflow_main_query_is_atomic(self):
        from unittest.mock import patch
        self.acc.data['main']['stamina'] = 160
        self.acc.data['dormitory'] = {'store_stamina':2}
        def query():
            server24.response('GetMainData',{},self.acc,self.ctx)
        query()
        self.ctx['business_now'] += 3600
        with patch.object(self.acc,'_save',side_effect=OSError):
            with self.assertRaises(OSError):
                query()
        self.assertEqual(self.acc.data['dormitory']['store_stamina'],2)
        query()
        query()
        self.assertEqual(self.reload()['dormitory']['store_stamina'],5)

    def test_names(self):
        for room,text,code in [(0,'学园',0),(1012,'书房',0),(1012,'学园',6),(1012,'<b>',4),(1111,'test',3)]:
            self.send(715,u(1,101)+u(2,room)+m(3,text.encode()),code)
        self.assertEqual(self.reload()['dormitory']['names'],{'101':'学园','1012':'书房'})
        self.assertIn('书房'.encode(),self.send(703)[704])

    def test_events(self):
        self.acc.data['dormitory'] = {'room_avatars':{'1012':[101,201]}}
        event = u(1,10001)+u(2,101)
        self.send(717,event,2)
        for _ in range(5):
            dormitory24.record_dorm_win(self.acc.data,[101],False,self.ctx)
        self.acc._save(self.acc.data)
        self.reload()
        self.assertIn(u(2,10001),self.send(701)[702])
        self.send(717,event)
        self.reload()
        self.send(717,event,2)
        talk = u(1,100101)+u(2,101)
        self.send(741,talk,2)
        self.send(741,talk+u(2,201))
        self.reload()
        self.send(741,talk+u(2,201),3)
        self.assertIn(u(4,100101),self.send(701)[702])

    def test_roll(self):
        # Keep the low-progress case below all native avatar-level milestones.
        self.acc.data['avatar_list'][0]['level']=1
        req = u(1,101)+u(2,10101)
        self.send(745,req,4)
        self.acc.data['weapon_list'].append(dict(unique_id=9999,id=20013,level=1,exp=0))
        self.send(743)
        self.send(745,req)
        self.assertEqual(self.reload()['dormitory']['rolls']['101']['taken'],[10101])
        self.send(745,req,5)

    def test_sale_and_lock(self):
        self.acc.data['weapon_list'].append(dict(unique_id=9999,id=20001,level=1,exp=0))
        item = m(1,u(1,3)+u(2,9999)+u(3,1))
        self.send(74,u(1,1)+u(2,9999))
        self.send(33,m(1,item),5)
        self.send(74,u(1,0)+u(2,9999))
        self.send(33,m(1,item+item),4)
        coins = self.acc.data['main']['scoin']
        self.send(33,m(1,item))
        self.assertEqual(self.reload()['main']['scoin'],coins+50)
        self.send(33,m(1,item),2)

    def test_equip_and_reject_sale(self):
        self.acc.data['weapon_list'].append(dict(unique_id=9999,id=20001,level=1,exp=0))
        packets = self.send(39,u(1,101)+u(2,1)+u(3,9999))
        self.assertIn(25,packets)
        self.send(33,m(1,m(1,u(1,3)+u(2,9999)+u(3,1))),3)

    def test_synthesis(self):
        self.acc.data['material_list'] = [dict(id=6002,num=3),dict(id=120001,num=5)]
        item = u(1,1)+u(2,6001)+u(3,1)
        self.send(578,m(1,u(1,6002)+u(2,2))+m(2,item),2)
        rsp = self.send(578,bytes.fromhex('0a0508f22e10031207080110f12e1801'))
        self.assertEqual(rsp[579],u(1,0)+m(2,m(1,item)))
        self.send(578,m(1,u(1,120001)+u(2,5))+m(2,u(1,3)+u(2,20001)+u(3,1)))
        self.assertEqual(self.reload()['weapon_list'][-1]['id'],20001)
        self.assertEqual({r['id']:r['num'] for r in self.acc.data['material_list']},{6002:0,120001:0,6001:1})

    def test_synthesis_and_fragment_caps(self):
        self.acc.data['main']['equipment_size_limit'] = 1
        cap = int(self.ctx['shop_materials'][3129]['quantityLimit'])
        self.acc.data['material_list'] = [dict(id=120001,num=5),dict(id=3129,num=cap)]
        self.acc.data['avatar_list'][0].update(star=5,fragment=1)
        raw = m(1,u(1,120001)+u(2,5))
        self.send(578,raw+m(2,u(1,3)+u(2,20004)+u(3,1)),2)
        self.send(578,raw+m(2,u(1,3)+u(2,20001)+u(3,1)),3)
        self.send(927,u(1,10101)+u(2,1),4)
        self.assertEqual(self.acc.data['material_list'][0]['num'],5)
        self.assertEqual(self.acc.data['avatar_list'][0]['fragment'],1)

    def test_storage_lock_and_shortage(self):
        self.acc.data['dormitory'] = {'facility_levels':{'9':0}}
        self.send(747,code=2)
        self.send(749,u(1,1),2)
        self.acc.data['dormitory']['facility_levels']['9']=1
        self.acc.data['main']['stamina']=1
        self.send(747,code=4)
        self.assertNotIn('store_day',self.acc.data['dormitory'])

    def test_transform(self):
        req = u(1,10101)+u(2,2)
        row = self.acc.data['avatar_list'][0]
        row.update(star=4,fragment=3)
        self.send(927,req,2)
        self.acc.data['avatar_list'][0]['star']=5
        self.send(927,req)
        self.send(927,req,3)
        self.assertEqual(self.reload()['avatar_list'][0]['fragment'],1)
        self.assertEqual(next(r['num'] for r in self.acc.data['material_list'] if r['id']==3129),60)
