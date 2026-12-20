"""Unit tests for R29: GrandKey full loop, GalInteract 913/915, and local 16 gal_asb bundles."""
import hashlib
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import proto24
import server24
from modules24 import avatar_equip, island24, island_data24, recharge24


class TestR29Fixes(unittest.TestCase):
    def _base_state(self):
        return {
            "main": {"level": 80, "scoin": 100000, "hcoin": 10000, "stamina": 150},
            "avatar_list": [
                {"avatar_id": 101, "star": 4, "level": 80, "touch_goodfeel": 100, "stage_goodfeel": 0},
                {"avatar_id": 111, "star": 4, "level": 80, "touch_goodfeel": 200, "stage_goodfeel": 0},
            ],
            "weapon_list": [
                {"unique_id": 1001, "id": 20594, "level": 50, "exp": 0},  # 地藏御魂 Lv.50
                {"unique_id": 1002, "id": 20644, "level": 50, "exp": 0},  # 天火圣裁 Lv.50
                {"unique_id": 1003, "id": 20332, "level": 50, "exp": 0},  # 未神化轩辕剑 Lv.50
                {"unique_id": 1004, "id": 20815, "level": 50, "exp": 0},  # 伊甸之星 Lv.50
            ],
            "stigmata_list": [],
            "material_list": [],
        }

    def test_gal_asb_manifest_and_headers(self):
        manifest_path = ROOT / "assets/gal_asb/manifest.json"
        if not manifest_path.is_file():
            self.skipTest("gal_asb in external supplements")
        meta = json.loads(manifest_path.read_text(encoding="utf-8"))
        files = meta.get("files", [])
        self.assertEqual(len(files), 16)
        for item in files:
            p = ROOT / "assets/gal_asb" / item["sea_relpath"]
            self.assertTrue(p.is_file(), f"missing {p}")
            self.assertEqual(p.stat().st_size, item["size"])
            with p.open("rb") as f:
                hdr = f.read(64)
            self.assertTrue(hdr.startswith(b"UnityFS"), f"not UnityFS: {p}")
            self.assertIn(b"5.6.4p4", hdr, f"not 5.6.4p4: {p}")

    def test_grand_key_unlock_level_upgrade_activate_reset_contrast(self):
        state = self._base_state()
        ctx = {"clock": lambda: 1700000000}
        reg = {}
        island24.register(reg, {})

        # 606 GetGrandKeyReq directly via island24 returns real unlock_level
        self.assertIn(606, reg)
        res606 = reg[606](state, proto24.encode("GetGrandKeyReq", {"key_id_list": [0]}), ctx)
        self.assertEqual([c for c, _ in res606], [607])
        snap = proto24.decode("GetGrandKeyRsp", res606[0][1])
        self.assertEqual(snap["retcode"], 0)
        decoded = {proto24.decode("GrandKey", b)["id"]: proto24.decode("GrandKey", b) for b in snap["key_list"]}
        self.assertEqual(set(decoded.keys()), {201, 202, 203, 204})
        self.assertEqual(decoded[201]["unlock_level"], 50)
        self.assertEqual(decoded[201]["level"], 1)
        self.assertEqual(decoded[203].get("unlock_level", 0), 0)

        # Level up 201 (853 -> 27 + 607 + 854; pushes 607 before 854)
        state["material_list"] = [
            {"id": 5560, "num": 50},
            {"id": 7244, "num": 10},
        ]
        res = reg[853](state, proto24.encode("GrandKeyLevelUpReq", {"key_id": 201}), ctx)
        self.assertEqual([c for c, _ in res], [27, 607, 854])
        rsp = proto24.decode("GrandKeyLevelUpRsp", dict(res)[854])
        self.assertEqual(rsp["retcode"], 0)
        self.assertEqual(rsp["level"], 2)

        # Breach 202 (max_breach=1 -> 607 before 858) and 201 (max_breach=0 -> stays 0)
        res = reg[857](state, proto24.encode("GrandKeyBreachReq", {"key_id": 202}), ctx)
        self.assertEqual([c for c, _ in res], [607, 858])
        self.assertEqual(proto24.decode("GrandKeyBreachRsp", dict(res)[858])["breach_level"], 1)
        res201 = reg[857](state, proto24.encode("GrandKeyBreachReq", {"key_id": 201}), ctx)
        self.assertEqual(proto24.decode("GrandKeyBreachRsp", dict(res201)[858])["breach_level"], 0)

        self.assertNotEqual(proto24.decode("GrandKeyBreachRsp",dict(res201)[858])["retcode"],0)
        # Only the active skill at level 3 consumes a skill material.
        state["material_list"] = [{"id":7244,"num":50}]
        next(r for r in state["grand_keys"] if r["id"]==201)["level"] = 3
        skill_blob = proto24.encode("GrandKeySkill", {"key_id": 201, "skill_id": 20103, "last_time": 3600})
        res = reg[859](state, proto24.encode("GrandKeyActivateSkillReq", {"key_list": [skill_blob]}), ctx)
        self.assertEqual([c for c, _ in res], [27, 607, 860])
        snap2 = proto24.decode("GetGrandKeyRsp", dict(res)[607])
        k201 = next(proto24.decode("GrandKey", b) for b in snap2["key_list"] if proto24.decode("GrandKey", b)["id"] == 201)
        self.assertGreater(k201["end_time"], 0)
        self.assertEqual(k201["activate_level"], 3)
        sk201 = proto24.decode("GrandKeySkill", k201["skill"])
        self.assertEqual(sk201["skill_id"], 20103)

        # Reset 201 (855 -> 856 + 607)
        res = reg[855](state, proto24.encode("GrandKeyResetReq", {"key_id_list": [201]}), ctx)
        self.assertEqual([c for c, _ in res], [856, 607])
        snap3 = proto24.decode("GetGrandKeyRsp", res[1][1])
        k201r = next(proto24.decode("GrandKey", b) for b in snap3["key_list"] if proto24.decode("GrandKey", b)["id"] == 201)
        self.assertEqual(k201r.get("end_time", 0), 0)
        self.assertNotIn("skill", k201r)

        # Contrast / Sync 20332 -> 29004 (861 -> 27 + 607 + 862)
        res = reg[861](state, proto24.encode("GrandKeyContrastReq", {"unique_id": 1003}), ctx)
        cmds = [c for c, _ in res]
        self.assertIn(27, cmds)
        self.assertIn(607, cmds)
        self.assertIn(862, cmds)
        crsp = proto24.decode("GrandKeyContrastRsp", dict(res)[862])
        self.assertEqual(crsp["retcode"], 0)
        self.assertEqual(crsp["unique_id"], 1003)
        self.assertEqual(crsp["unique_id_after"], 1003)
        w1003 = next(w for w in state["weapon_list"] if w["unique_id"] == 1003)
        self.assertEqual(w1003["id"], 29004)
        # Key 203 is now unlocked at Lv.50!
        snap4 = island24.get_grand_key_snapshot(state)
        dec4 = {proto24.decode("GrandKey", b)["id"]: proto24.decode("GrandKey", b) for b in snap4["key_list"]}
        self.assertEqual(dec4[203]["unlock_level"], 50)

    def test_gal_interact_take_event(self):
        state = self._base_state()
        reg = {}
        avatar_equip.register(reg, {})
        self.assertIn(913, reg)
        self.assertIn(915, reg)
        req915 = proto24.encode("TakeGalInteractTriggerEventReq", {"avatar_id": 111, "event_id": 1110101})
        res = reg[915](state, req915, {})
        self.assertEqual([c for c, _ in res], [25, 916])
        rsp = proto24.decode("TakeGalInteractTriggerEventRsp", res[1][1])
        self.assertEqual(rsp["retcode"], 0)
        self.assertEqual(rsp["avatar_id"], 111)
        self.assertEqual(rsp["event_id"], 1110101)
        av111 = next(a for a in state["avatar_list"] if a["avatar_id"] == 111)
        self.assertEqual(av111["touch_goodfeel"], 250)

    def test_finish_guide_5001_and_force_finish(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            acc = server24.AccountState(pathlib.Path(d) / "account.json")
            ctx = {"native_guides": {1040: (0, False)}}
            rsp = server24.response("FinishGuideReport", {"guide_id_list": [5001], "is_force_finish": True}, acc, ctx)
            self.assertEqual(rsp["retcode"], 0)
            self.assertIn(5001, acc.data["guide_id_list"])
            # Non-force unknown guide still rejected
            rsp_bad = server24.response("FinishGuideReport", {"guide_id_list": [999999]}, acc, ctx)
            self.assertEqual(rsp_bad["retcode"], 1)

    def test_recharge_weapon_uid_and_duplicate_repair(self):
        state = {
            "weapon_list": [{"unique_id": 1001, "id": 20594, "level": 50, "exp": 0}],
            "stigmata_list": [{"unique_id": 1005, "id": 30001, "level": 1, "exp": 0}],
            "avatar_list": [{"avatar_id": 101, "weapon_unique_id": 1001, "stigmata_unique_id_1": 1005}],
        }
        w = recharge24._grant_weapon(state, 20644)
        self.assertEqual(w["unique_id"], 1006)
        # Now inject a duplicate UID colliding between weapon and stigmata and verify repair
        state["weapon_list"].append({"unique_id": 1005, "id": 20332, "level": 1, "exp": 0})
        repaired = server24.repair_duplicate_equipment_uids(state)
        self.assertTrue(repaired)
        all_uids = [x["unique_id"] for x in state["weapon_list"]] + [x["unique_id"] for x in state["stigmata_list"]]
        self.assertEqual(len(all_uids), len(set(all_uids)))


if __name__ == "__main__":
    unittest.main()
