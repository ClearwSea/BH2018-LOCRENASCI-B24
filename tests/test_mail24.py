"""SEA Android mail collection using the packaged catalog."""
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import test_round1 as base
import proto24
import server24
from modules24 import business_clock24, economy_gacha

u = base.u
msg = base.battle_stage._message_field


def key(i):
    return msg(1, u(1, i) + u(2, 1))


def ids(raw):
    return [next(i for n, w, i in proto24.iter_fields(body) if n == 1)
            for tag, wire, body in proto24.iter_fields(raw) if tag == 2]


class MailTests(unittest.TestCase):
    setUpClass = classmethod(base.ResourceAccounting.setUpClass.__func__)
    account = base.ResourceAccounting.account
    send = base.ResourceAccounting.send

    def setUp(self):
        self.a = self.account()
        self.now = self.ctx['business_now']
        self.a.data['mail_list'] = []

    def add(self, i, amount, expiry=None, claimed=False, items=()):
        reward = economy_gacha._empty_reward(list(items))
        reward['scoin'] = amount
        row = dict(id=i, type=1, claimed=claimed, reward=reward)
        if expiry is not None:
            row['expire_time'] = expiry
        self.a.data['mail_list'].append(row)

    def test_bulk_and_restart(self):
        self.add(1, 10, self.now-1)
        self.add(2, 20, self.now+1)
        self.add(3, 40, claimed=True)
        self.add(4, 80, 0)
        self.add(5, 160)
        self.add(6, 0)
        with tempfile.TemporaryDirectory() as root:
            self.a.path = Path(root)/'account.json'
            reply = self.send(self.a, 86)
            self.assertEqual(ids(reply[87]), [2, 4, 5])
            self.assertEqual(ids(reply[85]), [2, 3, 4, 5, 6])
            self.assertIn(11, reply)
            reopened = server24.AccountState(self.a.path)
            self.assertEqual(len(reopened.data['mail_list']), 6)
            self.assertNotEqual(self.send(reopened, 86)[87][:2], u(1, 0))
            self.assertEqual(reopened.data['main']['scoin'], 260)

    def test_expiry_checked_again_at_collection(self):
        self.add(1, 10, self.now + 86400)
        self.assertEqual(ids(self.send(self.a, 84)[85]), [1])
        self.assertNotEqual(self.send(self.a, 86, key(1), 1)[87][:2], u(1, 0))
        self.assertEqual(ids(self.send(self.a, 84, days=1)[85]), [])
        self.assertEqual(self.a.data['main']['scoin'], 0)
        self.assertFalse(self.a.data['mail_list'][0]['claimed'])

    def test_invalid_selection_does_not_fall_back_to_all(self):
        self.add(1, 10)
        self.add(2, 20, self.now)
        self.add(3, 30, claimed=True)
        for i in (1, 2, 3, 4):
            self.assertNotEqual(self.send(self.a, 86, key(1)+key(i))[87][:2], u(1, 0))
        self.assertEqual(self.a.data['main']['scoin'], 0)
        self.assertEqual(ids(self.send(self.a, 86, key(1))[87]), [1])
        self.assertNotEqual(self.send(self.a, 86, key(1))[87][:2], u(1, 0))
        self.assertEqual(self.a.data['main']['scoin'], 10)

    def test_mixed_capacity_and_retry(self):
        self.add(1, 10, items=[(6011, 0, 1)])
        self.add(2, 20, items=[(6011, 0, 1)])
        self.add(3, 30)
        self.a.data['material_list'] = [dict(id=6011, num=998)]
        self.assertEqual(ids(self.send(self.a, 86)[87]), [1, 3])
        self.assertEqual(self.a.data['main']['scoin'], 40)
        self.assertEqual(self.a.data['material_list'][0]['num'], 999)
        self.assertNotEqual(self.send(self.a, 86, key(2))[87][:2], u(1, 0))
        self.a.data['material_list'][0]['num'] -= 1
        self.assertEqual(ids(self.send(self.a, 86, key(2))[87]), [2])
        self.assertEqual(self.a.data['main']['scoin'], 60)
        self.assertEqual(self.a.data['material_list'][0]['num'], 999)

    def test_gold_overflow_and_atomic_list(self):
        self.add(1, 2)
        self.add(2, 2)
        self.a.data['main']['scoin'] = business_clock24.SCOIN_LIMIT-3
        self.assertNotEqual(self.send(self.a, 86, key(1)+key(2))[87][:2], u(1, 0))
        self.assertEqual(self.a.data['main']['scoin'], business_clock24.SCOIN_LIMIT-3)
        self.assertEqual(ids(self.send(self.a, 86)[87]), [1])
        self.assertFalse(self.a.data['mail_list'][1]['claimed'])

    def test_failed_save_preserves_mail(self):
        self.add(1, 20)
        before = deepcopy(self.a.data)
        with tempfile.TemporaryDirectory() as folder:
            self.a.path = Path(folder)/'account.json'
            with patch.object(self.a, '_save', side_effect=OSError('disk')):
                with self.assertRaises(OSError):
                    self.send(self.a, 86)
        self.assertEqual(before, self.a.data)
