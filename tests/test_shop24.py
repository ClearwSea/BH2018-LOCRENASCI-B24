"""Use the actual extracted APK runtime via BH24_RUNTIME, and BH24_APK for GM."""
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
import uuid
import zipfile
from copy import deepcopy
from datetime import date

if os.environ.get('BH24_RUNTIME'):
    root = Path(os.environ['BH24_RUNTIME'])
    sys.path[:0] = [str(root/'tools'), str(Path(__file__).resolve().parents[1] /
                    'src/probe/android-server-probe/app/src/r15/python')]
    import gm_entry24, r15_entry
    from modules24 import economy_gacha as e, shop24, business_clock24 as clock, progress24
    from modules24.gm_mailbox24 import Mailbox
    from modules24.router import Router, default_helpers
    from server24 import AccountState


@unittest.skipUnless(os.environ.get('BH24_RUNTIME'), 'requires extracted B24 runtime')
class Shop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = root/'docs/native-catalog.json'
        cls.ctx = r15_entry.make_context(root)
        cls.router = Router([e], default_helpers())

    def setUp(self):
        self.ctx = dict(self.ctx, business_now=clock.start_timestamp(date(2026, 12, 15)))
        self.account = AccountState()
        self.account.data['main'].update(scoin=10000000, hcoin=100000, free_hcoin=100000,
                                         pay_hcoin=0, mcoin=0, equipment_size_limit=500)

    def buy(self, sid, gid, code=0):
        before = deepcopy(self.account.data)
        packets = self.account.dispatch_module(self.router, 203, e._u(1, sid)+e._u(2, gid), self.ctx)
        reply = e._all_uints(packets[0][1])
        self.assertEqual((packets[0][0], reply[1]), (204, code), (sid, gid))
        if code:
            self.assertEqual(before, self.account.data)
            return
        row = self.ctx['shop_goods'][gid]
        item, qty = int(row['ItemID']), int(row['ItemNum'])
        self.assertEqual((reply[5], reply[7]), (item, qty))
        after = self.account.data
        for field, column in (('scoin','SCoinCost'), ('hcoin','HCoinCost'), ('mcoin','MCoinCost')):
            self.assertEqual(before['main'][field]-after['main'][field], int(row[column]))
        def count(state, mid):
            if mid in self.ctx['shop_fragments']:
                aid = int(self.ctx['shop_fragments'][mid]['avatarID'])
                return sum(a.get('fragment',0) for a in state['avatar_list'] if a['avatar_id']==aid)
            if mid in self.ctx['shop_dresses']:
                return int(any(mid in a.get('dress_list',()) for a in state['avatar_list']))
            if mid in self.ctx['shop_materials']:
                return sum(r['num'] for r in state['material_list'] if r['id']==mid)
            return sum(r['id']==mid for k in ('weapon_list','stigmata_list') for r in state[k])
        self.assertEqual(count(after, item)-count(before, item), qty, gid)
        for mid, cost in shop24.RECIPES.get(gid, (0,0,()))[2]:
            self.assertEqual(count(before, mid)-count(after, mid), cost)

    def test_every_offer(self):
        shelves = e.shop_catalog({}, self.ctx)
        seen = set()
        for s in shelves:
            sid, ids = s['shop_id'], s['goods_ids']
            self.assertEqual(len(ids),len(set(ids)))
            for gid in s['candidates']:
                self.account = AccountState()
                st = self.account.data
                st['main'].update(scoin=10000000, hcoin=100000, free_hcoin=100000,
                                  pay_hcoin=0, mcoin=0, equipment_size_limit=500)
                st['material_list'] = [dict(id=i,num=n) for i,n in shop24.RECIPES.get(gid,(0,0,()))[2]]
                for a in st['avatar_list']:
                    a['dress_list'] = []
                if gid not in ids:
                    pos = 0
                    if sid == 3:
                        item = int(self.ctx['shop_goods'][gid]['ItemID'])
                        pos = (int(self.ctx['shop_weapons'][item]['baseType'])-1)*5
                        self.assertLess(pos, 25)  # fists belong in exchange, outside the five GM groups
                    e.shop_switch_slot(st, self.ctx, sid, pos, gid, ids[pos])
                self.buy(sid, gid)
                seen.add(gid)
        self.assertEqual(seen, set(self.ctx['shop_goods']))

    def test_recipes_and_week(self):
        self.account.data['material_list'] = [dict(id=i,num=2*n) for _,_,costs in
                                              shop24.RECIPES.values() for i,n in costs]
        self.buy(8,105)
        self.buy(8,208)
        self.buy(8,208,3)
        self.assertEqual(self.account.data['extra_progress']['fragment_exchange'],1)
        self.assertEqual(self.account.data['openworld_runtime']['exchange_counts']['208'],1)
        # Complete prerequisites only. Both target missions must project from real purchases.
        state = self.account.data
        state['main']['level'] = 80
        state['mission_list'] = [dict(mission_id=i,status=5,progress=1)
                                 for i in range(91001,91025) if i not in (91015,91024)]
        state['extra_progress']['steps'] = list(range(1,12))
        progress24.project_missions(state,self.ctx)
        ready = {x['mission_id'] for x in state['mission_list'] if x['status']==3}
        self.assertTrue({91015,91024} <= ready, ready)
        self.buy(8,9225)
        self.ctx['business_now'] = clock.start_timestamp(date(2026,12,21))-1
        self.buy(8,9225,3)
        self.ctx['business_now'] += 1
        self.buy(8,9225)
        self.buy(8,208)
        self.ctx['business_now'] += 86400
        self.buy(8,208,2)

    def test_owned_and_refresh(self):
        self.buy(5,shop24.identity(5,50009),3)
        self.buy(5,shop24.identity(5,50017))
        self.ctx['business_now'] += 8*86400
        self.buy(5,shop24.identity(5,50017),3)
        state = self.account.data
        first = e.shop_catalog(state,self.ctx)
        e.refresh_shop(state,e._u(1,6),self.ctx)
        new = e.shop_catalog(state,self.ctx)
        self.assertEqual(first[:5]+first[6:],new[:5]+new[6:])
        self.assertFalse(set(first[5]['goods_ids']) & set(new[5]['goods_ids']))

    def test_repeat_price(self):
        gid = shop24.identity(1,1001)
        row = self.ctx['shop_goods'][gid]
        self.assertEqual((row['PriceRateID'],row['MaxBuyTimes']),('10','9999'))
        for expected in (9999500,9999000):
            self.buy(1,gid)
            self.assertEqual(self.account.data['main']['scoin'],expected)

    def test_legacy(self):
        state = self.account.data
        old = {'3':{'1':110}, '4':{'0':105}, '6':{'2':77}}
        state['shop_runtime'] = {'slots':deepcopy(old)}
        e.shop_list(state,b'',self.ctx)
        shelves = e.shop_catalog(state,self.ctx)
        for sid,pos,item in ((3,5,20281),(4,0,30084),(6,2,30206)):
            self.assertEqual(shelves[sid-1]['goods_ids'][pos],shop24.identity(sid,item))
        self.assertEqual(state['shop_runtime']['legacy_slots'],old)

    @unittest.skipUnless(os.environ.get('BH24_APK'),'requires APK for GM prototype')
    def test_gm_slots_restart(self):
        with zipfile.ZipFile(os.environ['BH24_APK']) as apk:
            gm_entry24._PROTOTYPE = json.loads(apk.read('assets/prototype-data.json'))
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'account.json'
            pushes = []
            box = Mailbox(temp,AccountState(path),self.ctx,self.catalog,pushes.extend)
            def run(action, **values):
                command = dict(action=action,nonce=str(uuid.uuid4()),expires=int(time.time()*1000)+60000,**values)
                return gm_entry24.handle(box, command, box._execute_original)
            result = run('state')
            self.assertEqual(len(set(result['slots'].values())),44)
            for slot in gm_entry24._PROTOTYPE['shop']['slots']:
                key = slot['key']
                old = result['slots'].copy()
                target = next(g for g in result['choices24'][slot['group']] if g not in old.values())
                result = run('replace',slot=key,target=target,expected=old[key])
                self.assertEqual(result['slots'],{**old,key:target})
                self.assertEqual(pushes[-1][0],202)
            box.account = AccountState(path)
            self.assertEqual(run('state')['slots'],result['slots'])
