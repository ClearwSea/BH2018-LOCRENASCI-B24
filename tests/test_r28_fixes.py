"""Unit tests for R28 fixes (7 items)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import proto24
import server24
from modules24 import island24, island_data24, recharge24


def _make_state():
    from copy import deepcopy
    st = deepcopy(server24.INITIAL_STATE)
    st["main"]["stamina"] = 160
    st["main"]["scoin"] = 10000
    st["main"]["hcoin"] = 1000
    st["cabin_list"] = []
    st["weapon_list"] = [
        {"unique_id": 1, "id": 10158, "level": 1, "exp": 0},  # 天火圣裁 -> key 201
        {"unique_id": 2, "id": 20000, "level": 1, "exp": 0},  # 犹大的誓约 -> key 203
    ]
    st["material_list"] = []
    st["stage_list"] = [
        {"id": 20104, "progress": 0, "enter_times": 0, "reset_times": 0, "is_done": True},
    ]
    return st


def test_item1_world_map_schedule():
    payload = server24.response("GetWorldMapSchedule", {})
    assert payload == {"retcode": 0, "world_map_list": []}
    blob = proto24.encode("GetWorldMapScheduleRsp", payload)
    dec = proto24.decode("GetWorldMapScheduleRsp", blob)
    assert dec.get("world_map_list", []) == []


def test_item3_venture_loop():
    state = _make_state()
    req = proto24.encode("DispatchIslandVentureReq", {"venture_id": 1, "avatar_id_list": [101]})
    out = island24._handle_dispatch_venture(state, req, None)
    assert any(cid == 174 for cid, _ in out)
    assert any(cid == 11 for cid, _ in out)
    assert state["main"]["stamina"] == 130
    v = next(x for x in state["island_ventures"]["list"] if x["id"] == 1)
    assert 115 <= (v["end_time"] - island24._now(None)) <= 125

    creq = proto24.encode("CancelDispatchIslandVentureReq", {"venture_id": 1})
    cout = island24._handle_cancel_venture(state, creq, None)
    cdec = proto24.decode("CancelDispatchIslandVentureRsp", dict(cout)[178])
    assert cdec["add_stamina"] == 30
    assert state["main"]["stamina"] == 160

    island24._handle_dispatch_venture(state, req, None)
    rreq = proto24.encode("GetIslandVentureRewardReq", {"venture_id": 1})
    early = island24._handle_get_venture_reward(state, rreq, None)
    assert proto24.decode("GetIslandVentureRewardRsp", dict(early)[176])["retcode"] != 0
    end = next(x["end_time"] for x in state["island_ventures"]["list"] if x["id"] == 1)
    rout = island24._handle_get_venture_reward(state, rreq, {"business_now": end})
    cmds = dict(rout)
    assert 176 in cmds and 27 in cmds and 169 in cmds and 11 in cmds
    rdec = proto24.decode("GetIslandVentureRewardRsp", cmds[176])
    assert len(rdec.get("reward_list", [])) == 1
    rw = proto24.decode("RewardData", rdec["reward_list"][0])
    assert rw["scoin"] == 2000
    assert len(rw.get("item_list", [])) >= 1
    assert len(rdec.get("drop_item_list", [])) >= 1
    assert len(state["material_list"]) >= 1


def test_item4_expedition_loop():
    state = _make_state()
    req = proto24.encode("IslandStorySweepReq", {"sweep_id": 1, "avatar_id_list": [101]})
    from modules24 import native_missions
    from copy import deepcopy
    import os
    before = deepcopy(state)
    assert dict(island24._handle_story_sweep(state, req, None))[1206] == b'\x08\x01'
    assert state == before
    ctx = native_missions.load(Path(os.environ.get('BH24_RUNTIME', Path(__file__).resolve().parents[1] / 'work/runtime'))/'docs/native-catalog.json')
    ctx['stage_config'] = lambda sid: dict(maxProgress=1, challengeCount=3, unlockPlayerLevel=7)
    state['main']['level'] = 35
    state['stage_list'][0].update(progress=1, challenge_index_list=[0,1,2])
    out = island24._handle_story_sweep(state, req, ctx)
    cmds = dict(out)
    assert 1206 in cmds and 1208 in cmds and 11 in cmds and 42 in cmds
    assert state["main"]["stamina"] == 148
    st = next(s for s in state["stage_list"] if s["id"] == 20104)
    assert st["enter_times"] == 1
    assert state["island_story_sweeps"]["used_stamina"] == 12
    row = state["island_story_sweeps"]["list"][0]
    assert 35 <= (row["over_time"] - island24._now(None)) <= 45

    rreq = proto24.encode("TakeIslandStorySweepRewardReq", {"sweep_id": 1})
    assert dict(island24._handle_take_story_sweep_reward(state, rreq, ctx))[1210] == b'\x08\x01'
    ctx['business_now'] = row['over_time']
    rout = island24._handle_take_story_sweep_reward(state, rreq, ctx)
    assert dict(island24._handle_take_story_sweep_reward(state, rreq, ctx))[1210] == b'\x08\x01'
    assert not any(r['id']==10101 for r in state['material_list'])
    rcmds = dict(rout)
    assert 1210 in rcmds and 27 in rcmds and 1208 in rcmds and 11 in rcmds
    rdec = proto24.decode("TakeIslandStorySweepRewardRsp", rcmds[1210])
    drops = [proto24.decode("DropItem", b) for b in rdec.get("drop_item_list", [])]
    drop_ids = {d["item_id"] for d in drops}
    assert 10101 in drop_ids and 1001 in drop_ids


def test_item5_cabin_tech_negative_coords_and_validate():
    state = _make_state()
    island24.ensure_cabin_list(state)
    for px, py in ((0, 0), (0, -1)):
        req = proto24.encode("AddCabinTechReq", {"cabin_type": 5, "pos_x": px, "pos_y": py})
        out = island24._handle_add_cabin_tech(state, req, None)
        assert dict(out)[165] == proto24.encode("AddCabinTechRsp", {"retcode": 0})
    server24.AccountState._validate(state)
    c5 = next(c for c in state["cabin_list"] if c["type"] == 5)
    assert {"pos_x": 0, "pos_y": -1} in c5["tech_list"]
    blob = island24._encode_cabin(c5)
    dec = proto24.decode("Cabin", blob)
    coords = {(proto24.decode("CabinTech", t)["pos_x"], proto24.decode("CabinTech", t)["pos_y"]) for t in dec["tech_list"]}
    assert (0, 0) in coords and (0, -1) in coords


def test_item6_grand_keys():
    state = _make_state()
    # SEA 2.4 key 201 and 203 fixtures. The shared sample uses unrelated IDs.
    state["weapon_list"][0]["id"] = 20590
    state["weapon_list"][1]["id"] = 20700
    state["grand_keys"] = [{"id": i, "unlock_level": 1, "level": 1} for i in (1, 2, 3, 4)]
    snap = island24.get_grand_key_snapshot(state)
    decoded = {proto24.decode("GrandKey", b)["id"]: proto24.decode("GrandKey", b) for b in snap["key_list"]}
    assert set(decoded.keys()) == {201, 202, 203, 204}
    assert decoded[201]["unlock_level"] == 1
    assert decoded[202]["unlock_level"] == 0
    assert decoded[203]["unlock_level"] == 1
    assert decoded[204]["unlock_level"] == 0
    out = island24._handle_grand_key_level_up(state, proto24.encode("GrandKeyLevelUpReq", {"key_id": 204}), None)
    dec = proto24.decode("GrandKeyLevelUpRsp", dict(out)[854])
    assert dec["level"] == 1


def test_item7_vip_reward():
    state = _make_state()
    recharge24._complete_purchase(state, "local_hcoin_60", "ord-1")
    req = proto24.encode("GetVipRewardReq", {"vip_level_list": [1]})
    out = recharge24._handle_get_vip_reward(state, req, None)
    cmds = dict(out)
    assert 200 in cmds and 27 in cmds and 198 in cmds
    rsp = proto24.decode("GetVipRewardRsp", cmds[200])
    assert rsp["retcode"] == 0
    assert len(rsp["reward_list"]) == 1
    rw = proto24.decode("RewardData", rsp["reward_list"][0])
    items = [proto24.decode("RewardItemData", b) for b in rw["item_list"]]
    assert items == [{"id": 20171, "level": 1, "num": 1}]
    assert any(w["id"] == 20171 for w in state["weapon_list"])


if __name__ == "__main__":
    for fn in (
        test_item1_world_map_schedule,
        test_item3_venture_loop,
        test_item4_expedition_loop,
        test_item5_cabin_tech_negative_coords_and_validate,
        test_item6_grand_keys,
        test_item7_vip_reward,
    ):
        fn()
        print(f"PASS: {fn.__name__}")
    print("ALL R28 UNIT TESTS PASSED")
