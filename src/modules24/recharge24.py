"""SEA 2.4 local offline recharge pool and cumulative VIP welfare (aligned with 1.9)."""
import time
import uuid

import proto24

MODULE_NAME = "recharge24"

HANDLED_CMDS = (
    199,  # GetVipRewardReq
    761,  # ReportClickRechargeButtonNotify
    905,  # BuyProductReq
)

# 1.9-aligned crystal denominations (prices are presentation only, never real payments).
# The 6-RMB pack carries the 1.9 easter egg granting 10000 crystals.
PACKS = tuple(
    {
        "name": f"local_hcoin_{n}",
        "desc": f"{n}水晶",
        "type": 1,
        "pay_hcoin": n,
        "free_hcoin": 0,
        "price": rmb * 100,
        "is_add_hcoin": True,
        "sort_priority": i + 1,
        "id": i + 1,
    }
    for i, (rmb, n) in enumerate((
        (6, 60),
        (30, 300),
        (98, 980),
        (198, 1980),
        (328, 3280),
        (648, 6480),
    ))
)
BY_NAME = {p["name"]: p for p in PACKS}

# 1.9-aligned cumulative recharge welfare tiers (vip_level, threshold_hcoin, reward_id, items).
WELFARE_TIERS = (
    (1, 10, 2001, ((20171, 1, 1),)),
    (2, 300, 2002, ((4001, 0, 10), (4005, 0, 10), (6011, 0, 10))),
    (3, 500, 2003, ((20184, 1, 1),)),
    (4, 1000, 2004, ((4006, 0, 10), (4010, 0, 10), (6012, 0, 10))),
    (5, 2000, 2005, ((20197, 1, 1),)),
    (6, 5000, 2006, ((4003, 0, 10), (4011, 0, 10), (6013, 0, 10))),
)
TIER_BY_LEVEL = {lvl: (thr, rid, items) for lvl, thr, rid, items in WELFARE_TIERS}


def product_list_snapshot():
    return {
        "retcode": 0,
        "product_list": [proto24.encode("Product", p) for p in PACKS],
    }


def _recharge_runtime(state):
    rt = state.setdefault("local_recharge_runtime", {"schema": 1, "orders": {}})
    if not isinstance(rt, dict) or not isinstance(rt.get("orders"), dict):
        rt = {"schema": 1, "orders": {}}
        state["local_recharge_runtime"] = rt
    return rt


def _welfare_runtime(state):
    rt = state.setdefault("local_recharge_welfare", {"schema": 1, "receipts": {}})
    if not isinstance(rt, dict) or not isinstance(rt.get("receipts"), dict):
        rt = {"schema": 1, "receipts": {}}
        state["local_recharge_welfare"] = rt
    return rt


def cumulative_pay_hcoin(state):
    orders = _recharge_runtime(state).get("orders", {})
    total = 0
    for receipt in orders.values():
        pack = BY_NAME.get(receipt.get("product"))
        if pack:
            total += pack["pay_hcoin"]
    return min(0xFFFFFFFF, total)


def vip_reward_snapshot(state):
    total = cumulative_pay_hcoin(state)
    claimed = _welfare_runtime(state).get("receipts", {})
    rows = []
    for level, threshold, reward_id, _ in WELFARE_TIERS:
        rows.append(proto24.encode("VipReward", {
            "vip_level": level,
            "pay_hcoin": threshold,
            "reward_id": reward_id,
            "reward_batch": 0,
            "is_taken_reward": str(level) in claimed,
            "is_taken_special_reward": str(level) in claimed,
        }))
    return {
        "retcode": 0,
        "total_pay_hcoin": total,
        "vip_reward_list": rows,
    }


def _grant_material(state, item_id, num):
    mats = state.setdefault("material_list", [])
    for row in mats:
        if int(row.get("id", 0)) == item_id:
            row["num"] = min(0xFFFFFFFF, int(row.get("num", 0)) + num)
            return row
    row = {"id": item_id, "num": num}
    mats.append(row)
    return row


def _grant_weapon(state, weapon_id, level=1):
    weapons = state.setdefault("weapon_list", [])
    stigmata = state.get("stigmata_list", [])
    next_uid = max(
        (int(x.get("unique_id", 0)) for seq in (weapons, stigmata) for x in seq if isinstance(x, dict)),
        default=0,
    ) + 1
    row = {
        "unique_id": next_uid,
        "id": int(weapon_id),
        "level": max(1, int(level)),
        "exp": 0,
    }
    weapons.append(row)
    return row


def _equipment_push(weapons, materials):
    payload = {"retcode": 0, "is_all": False}
    if weapons:
        payload["weapon_list"] = [proto24.encode("Weapon", w) for w in weapons]
    if materials:
        payload["material_list"] = [proto24.encode("Material", m) for m in materials]
    return (27, proto24.encode("GetEquipmentDataRsp", payload))


def _complete_purchase(state, product_name, order_token):
    pack = BY_NAME.get(product_name)
    if pack is None:
        return None
    rt = _recharge_runtime(state)
    if order_token in rt["orders"]:
        # Idempotent repeat delivery: sync wallet without duplicate credit.
        return [(11, proto24.encode("GetMainDataRsp", {"retcode": 0, **state["main"], "is_all": True}))]
    amount = 10000 if pack["pay_hcoin"] == 60 else pack["pay_hcoin"]
    balance = int(state["main"].get("hcoin", 0))
    if balance + amount > 0xFFFFFFFF:
        return [(83, proto24.encode("RechargeFinishNotify", {"retcode": 1}))]
    state["main"]["hcoin"] = balance + amount
    state["main"]["pay_hcoin"] = int(state["main"].get("pay_hcoin", 0)) + amount
    rt["orders"][order_token] = {
        "product": pack["name"],
        "hcoin": amount,
        "time": int(time.time()),
        "balance": balance + amount,
    }
    notify = proto24.encode("RechargeFinishNotify", {
        "retcode": 0,
        "product_name": pack["name"],
        "pay_hcoin": amount,
        "free_hcoin": 0,
        "product_desc": pack["desc"],
        "product_price": pack["price"],
        "channel_name": "local",
        "channel_order_no": order_token,
        "is_add_hcoin": True,
    })
    return [
        (83, notify),
        (11, proto24.encode("GetMainDataRsp", {"retcode": 0, **state["main"], "is_all": True})),
        (198, proto24.encode("GetVipRewardDataRsp", vip_reward_snapshot(state))),
    ]


def _handle_click_recharge(state, req_bytes, ctx):
    req = proto24.decode("ReportClickRechargeButtonNotify", req_bytes)
    product_name = req.get("product_name", "")
    token = req.get("price", "") or str(uuid.uuid4())
    packets = _complete_purchase(state, product_name, token)
    if packets is None:
        return [(83, proto24.encode("RechargeFinishNotify", {"retcode": 1}))]
    return packets


def _handle_buy_product(state, req_bytes, ctx):
    req = proto24.decode("BuyProductReq", req_bytes)
    product_name = req.get("name", "")
    # RechargePageContext.OnPacket calls DoBuyHcoin after a successful 906.
    # The local client then submits 761 with its unique order ID. Issuing
    # currency on the initial 905 as well credits a single click twice.
    valid = product_name in BY_NAME
    return [(906, proto24.encode("BuyProductRsp", {"retcode": 0 if valid else 1}))]


def _handle_get_vip_reward(state, req_bytes, ctx):
    req = proto24.decode("GetVipRewardReq", req_bytes)
    levels = [int(v) for v in req.get("vip_level_list", [])]
    total = cumulative_pay_hcoin(state)
    rt = _welfare_runtime(state)
    if not levels or any(lvl not in TIER_BY_LEVEL or total < TIER_BY_LEVEL[lvl][0] or str(lvl) in rt["receipts"] for lvl in levels):
        return [(200, proto24.encode("GetVipRewardRsp", {"retcode": 1}))]
    reward_blobs = []
    granted_weapons = []
    granted_materials = []
    for lvl in levels:
        if str(lvl) in rt["receipts"]:
            continue
        _, reward_id, items = TIER_BY_LEVEL[lvl]
        item_blobs = []
        for item_id, item_level, item_num in items:
            if item_level > 0:
                for _ in range(max(1, item_num)):
                    granted_weapons.append(_grant_weapon(state, item_id, item_level))
            else:
                granted_materials.append(_grant_material(state, item_id, item_num))
            item_blobs.append(proto24.encode("RewardItemData", {
                "id": item_id,
                "level": item_level,
                "num": item_num,
            }))
        reward_blobs.append(proto24.encode("RewardData", {"item_list": item_blobs}))
        rt["receipts"][str(lvl)] = {"reward_id": reward_id, "claimed_at": int(time.time())}
    packets = [
        (200, proto24.encode("GetVipRewardRsp", {"retcode": 0, "reward_list": reward_blobs})),
    ]
    if granted_weapons or granted_materials:
        packets.append(_equipment_push(granted_weapons, granted_materials))
    packets.append((198, proto24.encode("GetVipRewardDataRsp", vip_reward_snapshot(state))))
    return packets


def register(registry, helpers):
    registry[199] = _handle_get_vip_reward
    registry[761] = _handle_click_recharge
    registry[905] = _handle_buy_product
