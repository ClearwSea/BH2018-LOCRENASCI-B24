"""AB1 and AB2 integration checks against an extracted B24 runtime."""
import json
import unittest
from collections import Counter
from copy import deepcopy
from unittest.mock import patch

import test_c3 as fixture

if fixture.runtime:
    from test_c3 import u, nums, proto24, server24
    from modules24 import modes_social as modes, abyss_sim24 as sim


@unittest.skipUnless(fixture.runtime, 'requires packaged native catalog')
class Simulation(unittest.TestCase):
    setUpClass = classmethod(fixture.Progress.setUpClass.__func__)
    setUp = fixture.Progress.setUp
    send = fixture.Progress.send
    reload = fixture.Progress.reload

    def request(self, cmd, payload=b''):
        return dict(self.acc.dispatch_module(self.router, cmd, payload, self.ctx))

    def test_reopen_and_clock(self):
        self.ctx['abyss_session'] = 'one'
        self.send(139)
        old = self.reload()['endless_runtime']
        self.assertEqual(len(set(b['uid'] for b in old['bots'])), 19)
        self.ctx['business_now'] += 60
        self.send(219)
        self.send(139)
        new = self.reload()['endless_runtime']
        self.assertEqual(new['interaction_time'], 60)
        stable = 0
        for a,b in zip(old['bots'], new['bots']):
            for key in ('uid','name','schedule'):
                self.assertEqual(a[key], b[key])
            if a['progress'] == b['progress']:
                self.assertEqual(a['progress_time'], b['progress_time'])
                stable += 1
        self.assertGreaterEqual(stable, 17)
        for session,delta,elapsed in [('one',121,60), ('two',10,60), ('two',-600,60),
                                       ('two',600,60), ('two',120,180)]:
            self.ctx['business_now'] += delta
            self.ctx['abyss_session'] = session
            self.send(139)
            current = self.reload()['endless_runtime']
            self.assertEqual(current['interaction_time'],elapsed)
            self.assertGreaterEqual(current['world_time'],new['world_time'])

    def test_legacy_loss_and_recovery(self):
        self.send(139)
        old = self.acc.data['endless_runtime']
        for field in ('bots','simulation','roster_key','world_time'):
            old.pop(field)
        now = self.ctx['business_now'] = old['end'] - 600
        event = dict(target=900000000, item=70008, floor=4, until=now+30, loss=3)
        old.update(target_events=[event],progress=2,max_progress=3,items={'70003':2},
                   claimed_floors=[1,2,3],reward_progress=2)
        self.send(139)
        initial = self.reload()['endless_runtime']
        self.assertEqual(initial['target_events'],[event])
        before = deepcopy(initial)
        group = self.ctx['endless_groups'][initial['group']]
        list(modes._endless_opponents(server24.account_uid(self.acc.data),initial,group,old['end']))
        self.assertEqual(before,initial)
        bot = initial['bots'][0]
        best = bot['progress']
        for seconds,lost in [(30,3),(89,3),(90,2),(150,1),(210,0)]:
            self.ctx['business_now'] = now+seconds
            reply = self.send(139)
            rows = [nums(v) for n,w,v in proto24.iter_fields(reply) if n==7]
            self.assertEqual((rows[1][2],rows[1][6]),(best-lost,best))
            saved = self.reload()['endless_runtime']
            self.assertEqual(saved['items'],{'70003':2})
            self.assertEqual(saved['reward_progress'],2)
            updated = saved['bots'][0]
            self.assertEqual(len(updated['recovery']),lost)
            self.assertEqual(bot['item_grants'],updated['item_grants'])
            self.assertEqual(len(updated['floor_times']),best-lost)

    def test_tables_and_every_floor(self):
        raw = json.loads((fixture.root/'docs/native-catalog.json').read_bytes())
        self.assertEqual(Counter(r['endlesstype'] for r in raw['endlessdrop']),
                         {str(n):57 for n in range(1,9)})
        def table(kind):
            return {(r['group'],r['level']): (r['dropList'],r['firstDropList'],
                    r['dropDisplayList'],r['firstDropDisplayList'])
                    for r in raw['endlessdrop'] if r['endlesstype']==str(kind)}
        self.assertEqual(len(table(1)),57)
        for kind in range(2,9):
            self.assertEqual(table(1),table(kind))
        self.assertEqual(len(self.ctx['abyss_items']),17)
        self.assertEqual(len(self.ctx['endless_groups']),13)
        self.send(139)
        total = Counter()
        sources = Counter()
        for gid, group in self.ctx['endless_groups'].items():
            state = deepcopy(self.acc.data)
            state['endless_runtime']['group'] = gid
            for floor in range(1,int(group['maxLevel'])+1):
                self.assertEqual(nums(modes.endless_begin(state,u(1,101),self.ctx)[0][1])[1],0)
                packets = dict(modes.endless_end(state,u(1,1),self.ctx))
                current = state['endless_runtime']
                self.assertEqual(sum(current['items'].values()),floor)
                self.assertIn(152,packets)
                n,source,item = current['item_grants'][-1]
                self.assertEqual(n,floor)
                self.assertIn(item,sim.OPEN_ITEMS)
                self.assertEqual(source,'first' if (gid,floor) in self.ctx['abyss_first'] else 'ordinary')
                total[item] += 1
                sources[source] += 1
                self.assertNotIn(152,dict(modes.endless_end(state,u(1,1),self.ctx)))
            sim.advance(server24.account_uid(state),current,group,current['end'],self.ctx)
            for bot in current['bots']:
                self.assertEqual(bot.get('item_grants',[]),current['item_grants'][:bot['max_progress']])
        self.assertEqual(set(total),set(sim.OPEN_ITEMS))
        self.assertEqual(sources,{'first':57,'ordinary':208})
        print('grants',total,sources)

    def test_transaction_and_locked_items(self):
        self.send(139)
        self.send(141,u(1,101))
        self.assertNotIn(152,self.request(143,u(1,2)))
        self.send(141,u(1,101))
        self.assertIn(152,self.request(143,u(1,1)))
        req = u(1,70001)
        before = deepcopy(self.reload()['endless_runtime'])
        with patch.object(self.acc,'_save',side_effect=OSError('full')), self.assertRaises(OSError):
            self.request(147,req)
        self.assertEqual(self.acc.data['endless_runtime'],before)
        packets = self.request(147,req)
        self.assertEqual(nums(packets[148])[1],0)
        self.assertEqual(nums(next(v for n,w,v in proto24.iter_fields(packets[152]) if n==1))[2],0)
        self.send(147,req,2)
        saved = self.reload()['endless_runtime']
        self.assertEqual(len(saved['uses']),1)
        for item in set(self.ctx['abyss_items'])-set(sim.OPEN_ITEMS):
            self.acc.data['endless_runtime']['items'][str(item)] = 1
            self.send(147,u(1,item),1)
            self.assertEqual(self.acc.data['endless_runtime']['items'][str(item)],1)


    def test_earned_bomb_and_duplicate(self):
        self.send(139)
        current = self.acc.data['endless_runtime']
        current['group'] = 33
        self.ctx['business_now'] = current['end'] - 6000
        for _ in range(10):
            self.send(141,u(1,101))
            self.send(143,u(1,1))
        old = self.reload()['endless_runtime']
        self.assertEqual(old['items']['70008'],1)
        uid = server24.account_uid(self.acc.data)
        ranking = sorted([(-bot['progress'],bot['progress_time'],bot['uid']) for bot in old['bots']]
                         + [(-10,old['progress_time'],uid)])
        order = [key for _,_,key in ranking]
        target = order[order.index(uid)-1]
        req = u(1,70008)+u(2,target)
        self.send(147,req)
        self.send(147,req,2)
        saved = self.reload()['endless_runtime']
        self.assertEqual(len(saved['uses']),1)
        self.assertEqual(len(saved['target_events']),1)
        event = saved['target_events'][0]
        self.assertEqual(event['loss'],3)
        self.ctx['business_now'] = event['until']
        self.send(139)
        hit = next(b for b in self.reload()['endless_runtime']['bots'] if b['uid']==target)
        self.assertEqual(hit['progress'],event['floor']-3)
        self.assertEqual(len(hit['recovery']),3)


    def test_editor_defers_bot_grants(self):
        partial = {k:self.ctx[k] for k in ('endless_groups','endless_player_groups','business_now')}
        current,_,_ = modes._endless_state(self.acc.data,partial)
        self.assertTrue(any(b['max_progress'] for b in current['bots']))
        self.assertFalse(any(b['claimed_floors'] for b in current['bots']))
        self.send(139)
        current = self.reload()['endless_runtime']
        for b in current['bots']:
            self.assertEqual(sum(b['items'].values()),b['max_progress'])
        current.update(group=33,target_events=[dict(target=900000000,item=70003,
                       until=current['end'],floor=1,loss=1)])
        self.send(139)
        saved = self.reload()['endless_runtime']
        self.assertFalse(saved.get('target_events'))
        self.assertEqual(saved['roster_key'][3],33)


    def test_both_season_boundaries_and_pending(self):
        self.send(139)
        spans = []
        for _ in range(2):
            self.send(141,u(1,101))
            self.send(143,u(1,1))
            old = self.acc.data['endless_runtime']
            spans.append(old['end']-old['begin'])
            self.ctx['business_now'] = old['end']-1
            self.assertNotIn(146,self.request(139))
            self.ctx['business_now'] += 1
            self.assertIn(146,self.request(139))
            saved = self.reload()
            self.assertEqual(saved['endless_runtime']['begin'],old['end'])
            self.assertFalse(saved['endless_runtime'].get('items'))
            self.assertTrue(saved['endless_history'][-1]['paid'])
            self.assertNotIn(146,self.request(139))
            self.ctx['business_now'] -= 60
            self.assertNotIn(146,self.request(139))
            self.assertEqual(self.reload()['endless_runtime']['begin'],old['end'])
            self.ctx['business_now'] += 60
        self.assertEqual(sorted(spans),[259200,345600])
