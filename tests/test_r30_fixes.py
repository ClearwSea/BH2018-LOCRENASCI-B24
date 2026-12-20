import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

import proto24
from modules24 import island24, island_data24
from packager24 import build as build24


def _gk(state, kid):
    return next(k for k in state["grand_keys"] if int(k["id"]) == kid)


class Round30FixesTest(unittest.TestCase):
    def test_grand_key_level_up_rejects_missing_materials_without_partial_deduction(self):
        state = {
            "main": {"scoin": 100000},
            "weapon_list": [{"id": 29004, "unique_id": 1, "level": 50}, {"id": 20704, "unique_id": 2}],
            "material_list": [{"id": 5560, "num": 140}],
            "grand_keys": [{
                "id": 203, "level": 4, "unlock_level": 1, "breach_level": 1,
                "activate_level": 0, "end_time": 0, "skill": None,
            }],
        }
        req = proto24.encode("GrandKeyLevelUpReq", {"key_id": 203})
        pkts = island24._handle_grand_key_level_up(state, req, {})
        rsp = proto24.decode("GrandKeyLevelUpRsp", pkts[-1][1])
        self.assertEqual(rsp.get("retcode"), 1)
        self.assertEqual(_gk(state, 203)["level"], 4)
        self.assertEqual(state["material_list"][0]["num"], 140)

    def test_grand_key_level_up_succeeds_and_deducts_exact_materials(self):
        costs = island_data24.GRAND_KEY_LEVEL_COST[(203, 4)]
        state = {
            "main": {"scoin": 100000},
            "weapon_list": [{"id": 29004, "unique_id": 1, "level": 50}, {"id": 20704, "unique_id": 2}],
            "material_list": [{"id": mid, "num": need + 5} for mid, need in costs],
            "grand_keys": [{
                "id": 203, "level": 4, "unlock_level": 1, "breach_level": 1,
                "activate_level": 0, "end_time": 0, "skill": None,
            }],
        }
        req = proto24.encode("GrandKeyLevelUpReq", {"key_id": 203})
        pkts = island24._handle_grand_key_level_up(state, req, {})
        rsp = proto24.decode("GrandKeyLevelUpRsp", pkts[-1][1])
        self.assertEqual(rsp.get("retcode", 0), 0)
        self.assertEqual(_gk(state, 203)["level"], 5)
        self.assertTrue(all(m["num"] == 5 for m in state["material_list"]))

    def test_grand_key_activate_rejects_missing_material_without_mutating_skill(self):
        sid = next(iter(island_data24.GRAND_KEY_SKILL_COST))
        state = {
            "main": {"scoin": 100000},
            "weapon_list": [{"id": 29004, "unique_id": 1, "level": 50}],
            "material_list": [],
            "grand_keys": [{
                "id": 203, "level": 4, "unlock_level": 1, "breach_level": 1,
                "activate_level": 0, "end_time": 0, "skill": None,
            }],
        }
        req = proto24.encode("GrandKeyActivateSkillReq", {
            "key_list": [proto24.encode("GrandKeySkill", {"key_id": 203, "skill_id": sid, "last_time": 3600})]
        })
        pkts = island24._handle_grand_key_activate(state, req, {})
        rsp = proto24.decode("GrandKeyActivateSkillRsp", pkts[-1][1])
        self.assertEqual(rsp.get("retcode"), 1)
        self.assertIsNone(_gk(state, 203)["skill"])
        self.assertEqual(_gk(state, 203)["end_time"], 0)

    def test_avatar_star_chibi_patches_only_511_rows(self):
        row_503 = b"SpriteOutput/AvatarIcon/503\x00XXXXSpriteOutput/AvatarChibiIcons/503\x00"
        row_511 = b"SpriteOutput/AvatarIcon/511\x00XXXXSpriteOutput/AvatarChibiIcons/503\x00"
        raw_bin = row_503 * 6 + row_511 * 6
        patched_bin = build24.patch_avatar_star_chibi_binary(raw_bin)
        self.assertEqual(len(patched_bin), len(raw_bin))
        self.assertEqual(patched_bin.count(b"SpriteOutput/AvatarChibiIcons/503"), 6)
        self.assertEqual(patched_bin.count(b"SpriteOutput/AvatarChibiIcons/511"), 6)

        tsv_lines = (
            [b"503\t0\tSpriteOutput/AvatarIcon/503\tSpriteOutput/AvatarChibiIcons/503\r\n"] * 6
            + [b"511\t0\tSpriteOutput/AvatarIcon/511\tSpriteOutput/AvatarChibiIcons/503\r\n"] * 6
        )
        raw_tsv = b"".join(tsv_lines)
        patched_tsv = build24.patch_avatar_star_chibi_tsv(raw_tsv)
        self.assertEqual(len(patched_tsv), len(raw_tsv))
        self.assertEqual(patched_tsv.count(b"SpriteOutput/AvatarChibiIcons/503"), 6)
        self.assertEqual(patched_tsv.count(b"SpriteOutput/AvatarChibiIcons/511"), 6)

    def test_suppress_gacha_comment_dialog_patch(self):
        offset = 0x163caec
        pre = bytes.fromhex("f0482de910b08de210d04de20040a0e1")
        buf = bytearray(offset + 32)
        buf[offset:offset + len(pre)] = pre
        out = build24.suppress_gacha_comment_dialog(bytes(buf))
        self.assertEqual(out[offset:offset + 4], bytes.fromhex("1eff2fe1"))
        self.assertEqual(out[offset + 4:offset + 16], pre[4:])


if __name__ == "__main__":
    unittest.main()
