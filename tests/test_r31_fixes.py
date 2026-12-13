import sys, unittest
from copy import deepcopy
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import proto24, server24
from modules24 import avatar_equip, battle_lab24, dormitory24, island24, modes_social

class TestR31Fixes(unittest.TestCase):
    def test_main_and_stigmata(self):
        acc = server24.AccountState()
        acc.data["main"].update(skill_point=0, skill_point_limit=50, skill_point_recover_left_time=0)
        rsp = server24.response("GetMainData", {"type_list": [10]}, acc, {})
        self.assertEqual((rsp["retcode"], rsp["is_all"], rsp["skill_point"]), (0, False, 50))
        st = deepcopy(server24.INITIAL_STATE)
        st["stigmata_list"] = [{"unique_id": 100, "id": 30001, "level": 1, "exp": 0, "is_affix_identify": True}]
        st["stigmata_affixes"] = {"100": {"slot_num": 2, "rune_list": [{"rune_id": 1001, "strength_percent": 50}],
            "wait_select_rune_list": [{"rune_id": 1002, "strength_percent": 60}], "refine_value": 1}}
        self.assertEqual(avatar_equip.select_stigmata_rune(st, b"\x08" + proto24.varint(100), {})[-1], (196, b"\x08\x00"))
        self.assertEqual((st["stigmata_affixes"]["100"]["wait_select_rune_list"], st["stigmata_affixes"]["100"]["slot_num"]), ([], 2))
    def test_endless(self):
        st = deepcopy(server24.INITIAL_STATE)
        st["main"]["level"] = 80
        st["avatar_list"] = [{"avatar_id": 101, "star": 3, "level": 80, "exp": 0}]
        now = 1700000000
        ctx = {"endless_now": now, "endless_player_groups": {1: {"playerGroup": "4", "minPlayerLevel": "70", "maxPlayerLevel": "80"}},
               "endless_groups": {35: {"groupLevel": "35", "playerGroup": "4", "maxLevel": "33", "isGlobal": "1", "baseHardLevel": "100"}}}
        modes_social.endless_begin(st, b"\x08" + proto24.varint(101), ctx)
        hp_msg = b"\x08" + proto24.varint(101) + b"\x10\x00\x28\x00"
        modes_social.endless_end(st, b"\x08\x01\x12\x02\x08\x01\x1a" + proto24.varint(len(hp_msg)) + hp_msg + b"\x38\x01", ctx)
        self.assertEqual((st["endless_runtime"]["progress"], st["endless_runtime"]["active"], st["endless_runtime"]["hp"][0]["is_die"]), (1, None, True))
        ctx["endless_now"] = now + 60
        modes_social.endless_hp(st, b"", ctx)
        self.assertEqual((st["endless_runtime"]["hp"][0]["is_die"], st["endless_runtime"]["hp"][0]["hp_percent"]), (False, 100))
        ctx["endless_now"] = now - 86400 * 10
        self.assertEqual(modes_social.endless_data(st, b"", ctx)[0][0], 140)

    def test_dorm_island_lab(self):
        self.assertEqual((dormitory24._scaled_upgrade_seconds(60), dormitory24._scaled_upgrade_seconds(114600)), (5, 60))
        st = deepcopy(server24.INITIAL_STATE)
        st["dormitory"] = {"facility_levels": {"7": 1}, "facility_upgrade": {"type": 7, "target_level": 2, "end_time": 1000}, "power": 10, "power_recover_time": 950}
        dormitory24.dorm_data(st, {"data_type": 0}, {"dormitoryfacilityleveldata": {(7, 2): {"EnergyLimitBonus": "45"}}}, {"clock": lambda: 1000})
        self.assertEqual(st["dormitory"]["facility_levels"]["7"], 2)
        self.assertGreater(st["dormitory"]["power"], 10)
        st["main"]["level"] = 80
        st["cabin_list"] = [{"type": i, "level": 1, "extend_grade": 1} for i in range(1, 11)]
        cabins = island24.ensure_cabin_list(st)
        cabins[0]["level"] = 19; cabins[0]["extend_grade"] = 2
        req = proto24.encode("LevelUpCabinReq", {"cabin_type": 1})
        island24._handle_level_up_cabin(st, req, {})
        self.assertEqual((cabins[0]["level"], cabins[0]["extend_grade"]), (20, 4))
        self.assertEqual(proto24.decode("LevelUpCabinRsp", island24._handle_level_up_cabin(st, req, {})[0][1])["retcode"], 1)
        self.assertEqual(battle_lab24.PENDING_SECONDS, 86400)
        ctx = {"battle_lab_stage_id": 10998, "battle_lab_capabilities": frozenset(battle_lab24.CAPABILITIES), "stage_config": lambda sid: None}
        self.assertEqual(battle_lab24.command(st, ctx, "battle_set", {"hp": 100000})["settings"]["hp"], 100000)

if __name__ == "__main__":
    unittest.main()
