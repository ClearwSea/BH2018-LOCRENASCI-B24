"""Offline B24 client sends 905, waits for 906, then sends 761."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import proto24
from modules24 import economy_gacha, recharge24 as store


class RechargeTests(unittest.TestCase):
    def test_one_grant_per_order(self):
        for pack in store.PACKS:
            name = pack["name"]
            state = {"main": {"hcoin": 150}}
            req = proto24.encode("BuyProductReq", {"name": name})
            for _ in range(2):
                self.assertEqual(store._handle_buy_product(state, req, None),
                                 [(906, proto24.encode("BuyProductRsp", {"retcode": 0}))])
            self.assertEqual(state, {"main": {"hcoin": 150}})
            amount = 10000 if pack["pay_hcoin"] == 60 else pack["pay_hcoin"]
            for order, total in (("order-1", 1), ("order-1", 1), ("order-2", 2)):
                click = proto24.encode("ReportClickRechargeButtonNotify",
                                       {"product_name": name, "price": order, "currency_code": "CNY"})
                store._handle_click_recharge(state, click, None)
                self.assertEqual(state["main"]["hcoin"], 150 + amount * total)
                self.assertEqual(state["main"]["pay_hcoin"], amount * total)
                self.assertEqual(len(state["local_recharge_runtime"]["orders"]), total)

    def test_legacy_spend_and_failures(self):
        main = dict(hcoin=30450, free_hcoin=150, pay_hcoin=0)
        self.assertTrue(economy_gacha._spend_hcoin(main, 2800))
        self.assertEqual(main, dict(hcoin=27650, free_hcoin=27650, pay_hcoin=0))
        for wallet in (dict(hcoin=150, free_hcoin=150, pay_hcoin=0),
                       dict(hcoin=3000, free_hcoin=3000, pay_hcoin=100)):
            before = wallet.copy()
            self.assertFalse(economy_gacha._spend_hcoin(wallet, 2800))
            self.assertEqual(before, wallet)

    def test_new_balance(self):
        state = {"main": dict(hcoin=150, free_hcoin=150, pay_hcoin=0)}
        store._complete_purchase(state, "local_hcoin_60", "test")
        self.assertTrue(economy_gacha._spend_hcoin(state["main"], 2800))
        self.assertEqual(state["main"], dict(hcoin=7350, free_hcoin=0, pay_hcoin=7350))

    def test_unknown_product(self):
        state = {}
        req = proto24.encode("BuyProductReq", {"name": "unknown"})
        self.assertEqual(store._handle_buy_product(state, req, None),
                         [(906, proto24.encode("BuyProductRsp", {"retcode": 1}))])
        self.assertEqual(state, {})


if __name__ == "__main__":
    unittest.main()
