"""SEA 2.4 Home Base / Island cabins, coin collection, ventures, expeditions, and Grand Keys."""
import time
from copy import deepcopy

import proto24
from modules24 import business_clock24, island_data24

MODULE_NAME = "island24"

# Commands handled via Router (all Island / Cabin / Venture / Expedition / GrandKey write & read ops
# not already in SIMPLE_LOBBY_ACKS, plus overrides when routed via server24/game24).
HANDLED_CMDS = (
    158,  # LevelUpCabinReq
    160,  # ExtendCabinReq
    162,  # FinishCabinLevelUpReq
    164,  # AddCabinTechReq
    166,  # ResetCabinTechReq
    168, 171, 221,  # snapshot, confirmed refresh, quote
    173,  # DispatchIslandVentureReq
    175,  # GetIslandVentureRewardReq
    177,  # CancelDispatchIslandVentureReq
    181,  # IslandCollectReq
    209,  # SpeedUpIslandVentureReq
    358,  # SpeedUpIslandCabinReq
    606,  # GetGrandKeyReq
    853,  # GrandKeyLevelUpReq
    855,  # GrandKeyResetReq
    857,  # GrandKeyBreachReq
    859,  # GrandKeyActivateSkillReq
    861,  # GrandKeyContrastReq
    1205, # IslandStorySweepReq
    1207, # GetIslandStorySweepInfoReq
    1209, # TakeIslandStorySweepRewardReq
)

# Default unlocked cabins for an active captain (types 1..10):
# 1=崩坏炉, 2=射击训练室, 3=精炼厂, 4=枢纽港, 5=指挥中心,
# 6=剑道训练室, 7=机甲训练室, 8=指挥训练室, 9=祈祷室, 10=神之键/扩展舱
DEFAULT_CABIN_LEVELS = {
    1: (10, 2),
    2: (6, 2),
    3: (10, 2),
    4: (6, 2),
    5: (10, 2),
    6: (6, 2),
    7: (6, 2),
    8: (6, 2),
    9: (6, 2),
    10: (6, 2),
}

# Real SEA 2.4 Grand Keys (神之键) IDs from GrandKeyData (201..204):
# 201=天火圣裁, 202=地藏御魂, 203=犹大的誓约, 204=太虚之握
DEFAULT_GRAND_KEY_IDS = tuple(sorted(island_data24.GRAND_KEY_WEAPONS))

# Fixed-ratio time scaling for offline ventures & expeditions (1/60: 1h -> 1m, min 30s).
TIME_SCALE_DIVISOR = 60
MIN_TASK_SECONDS = 30

# Fallback pool for hosts without the SEA venture unlock catalog.
DEFAULT_VENTURE_POOL = (
    1, 2, 3, 4, 5,
    7, 8, 9, 10, 11,
    13, 14, 15, 16, 17,
)
SWEEP_FRAGMENTS = frozenset(r[1] for r in island_data24.STORY_SWEEP_DATA.values())
LOCAL_VENTURE_PRICE = 10


def _now(ctx=None):
    return business_clock24.timestamp(ctx)


def _u32(val):
    return max(0, min(0xFFFFFFFF, int(val)))


def _scaled_duration(time_cost):
    return max(MIN_TASK_SECONDS, int(time_cost) // TIME_SCALE_DIVISOR)


def _grant_material(state, item_id, num):
    mats = state.setdefault("material_list", [])
    for row in mats:
        if int(row.get("id", 0)) == item_id:
            row["num"] = _u32(int(row.get("num", 0)) + num)
            return row
    row = {"id": int(item_id), "num": _u32(num)}
    mats.append(row)
    return row


def _deduct_stamina(state, cost):
    cost = int(cost)
    if cost <= 0:
        return True
    cur = int(state["main"].get("stamina", 0))
    if cur < cost:
        return False
    state["main"]["stamina"] = cur - cost
    return True


def _refund_stamina(state, amount):
    amount = int(amount)
    if amount > 0:
        state["main"]["stamina"] = _u32(int(state["main"].get("stamina", 0)) + amount)


def _equipment_push(materials):
    return (27, proto24.encode("GetEquipmentDataRsp", {
        "retcode": 0,
        "is_all": False,
        "material_list": [proto24.encode("Material", m) for m in materials],
    }))


def _stage_push(stages):
    return (42, proto24.encode("GetStageDataRsp", {
        "retcode": 0,
        "is_all": False,
        "stage_list": [proto24.encode("Stage", s) for s in stages],
    }))


def ensure_cabin_list(state, ctx=None):
    """Unlock each cabin at its SEA captain-level gate without resetting progress."""
    player = int(state.get('main', {}).get('level', 1))
    levels = (ctx or {}).get('cabin_levels', {})
    caps = (ctx or {}).get('cabin_caps', {})
    cabins = state.setdefault('cabin_list', [])
    by_type = {int(c['type']): c for c in cabins}
    starter = all(int(c.get('level', 0)) <= 1 for c in cabins)
    for kind, (preset, grade) in DEFAULT_CABIN_LEVELS.items():
        row = by_type.get(kind)
        if row is None:
            row = dict(type=kind, level=0, extend_grade=0)
            cabins.append(row)
        row.setdefault('level_up_end_time', 0)
        row.setdefault('tech_list', [])
        current = int(row.get('level', 0))
        if player >= levels.get((kind, 1), 23) and (current == 0 or starter):
            # Legacy high-level presets start built. A captain just crossing
            # the gate must not be boosted past the native player requirements.
            target = preset if starter and player >= levels.get((kind, preset), 23) else 1
            row['level'] = max(current, target)
            row['extend_grade'] = max(int(row.get('extend_grade', 0)), grade if target > 1 else 1)
        if current > 0 and caps:
            needed = next((g for g in range(1,5) if caps.get((kind,g), 0) >= current), 4)
            row['extend_grade'] = max(int(row.get('extend_grade', 0)), needed)
    cabins.sort(key=lambda c: int(c.get("type", 0)))
    return cabins


def _encode_cabin(row):
    tech_blobs = [
        proto24.encode("CabinTech", {"pos_x": int(t.get("pos_x", 0)), "pos_y": int(t.get("pos_y", 0))})
        for t in row.get("tech_list", [])
        if isinstance(t, dict)
    ]
    payload = {
        "type": int(row.get("type", 1)),
        "level": int(row.get("level", 1)),
        "extend_grade": int(row.get("extend_grade", 1)),
        "level_up_end_time": int(row.get("level_up_end_time", 0)),
    }
    if tech_blobs:
        payload["tech_list"] = tech_blobs
    return proto24.encode("Cabin", payload)


def get_island_snapshot(state, ctx=None):
    cabins = ensure_cabin_list(state, ctx)
    return {
        "retcode": 0,
        "cabin_list": [_encode_cabin(row) for row in cabins],
        "help_num": 0,
    }


def _collect_state(state, ctx=None):
    now = _now(ctx)
    data = state.setdefault("island_collect", {})
    if not isinstance(data, dict):
        data = {}
        state["island_collect"] = data
    if "last_collect_time" not in data:
        # Start with 2 hours of accumulated coins so captain can collect immediately.
        data["last_collect_time"] = max(0, now - 7200)
    return data


def _calc_collect_scoin(state, ctx=None):
    now = _now(ctx)
    cabins = ensure_cabin_list(state, ctx)
    collect_cabin = next((c for c in cabins if int(c.get("type", 0)) == 3), None)
    level = max(1, int(collect_cabin.get("level", 1))) if collect_cabin else 1
    data = _collect_state(state, ctx)
    last_t = int(data.get("last_collect_time", now))
    elapsed = max(0, now - last_t)
    # 1.9-aligned coin generation rate: base 600/hr + 120*(level-1)/hr, capped at 24h storage.
    per_hour = 600 + 120 * (level - 1)
    cap = per_hour * 24
    scoin = min(cap, int(elapsed * per_hour // 3600))
    return scoin, now + 60


def get_collect_cabin_snapshot(state, ctx=None):
    scoin, next_add = _calc_collect_scoin(state, ctx)
    return {
        "retcode": 0,
        "add_scoin": _u32(scoin),
        "next_add_time": _u32(next_add),
    }


def _ensure_ventures(state, ctx=None, force_refresh=False):
    vstate = state.setdefault("island_ventures", {})
    if not isinstance(vstate, dict):
        vstate = {}
        state["island_ventures"] = vstate
    offers = vstate.setdefault("list", [])
    # Use the same sparse SEA IDs for generation and reload, including 1001..1088.
    valid_offers = [v for v in offers if isinstance(v, dict) and int(v.get("id", 0)) in island_data24.VENTURE_DATA]
    if len(valid_offers) != len(offers):
        offers = valid_offers
        vstate["list"] = offers
    day = business_clock24.retained_date(vstate.get('day'),business_clock24.today(ctx)).isoformat()
    rollover = vstate.get('day', day) != day
    vstate['day'] = day
    if rollover:
        vstate.update(refresh_times=0)
        vstate.pop('quote', None)
    pool, size, _ = _venture_options(state,ctx or {})
    if force_refresh or rollover or len(offers) < size:
        if not force_refresh and not rollover:
            existing = {r['id'] for r in offers}
            for vid in pool:
                if len(offers) >= size:
                    break
                if vid not in existing:
                    offers.append({"id": vid, "end_time": 0, "avatar_id": []})
            return vstate
        active = [v for v in offers if v.get("avatar_id")]
        active_ids = {int(v["id"]) for v in active}
        new_offers = list(active)
        # Prefer new tasks to the previous idle offers. Never replace a dispatch.
        old = {int(v['id']) for v in offers}
        if old and pool:
            offset = (int(vstate.get('refresh_times',0))+1)*size % len(pool)
            pool = pool[offset:]+pool[:offset]
        for vid in sorted(pool,key=lambda vid: vid in old):
            if len(new_offers) >= size:
                break
            if vid not in active_ids:
                new_offers.append({"id": vid, "end_time": 0, "avatar_id": []})
        vstate["list"] = new_offers
        if force_refresh:
            vstate["refresh_times"] = int(vstate.get("refresh_times", 0)) + 1
    return vstate


def get_island_venture_snapshot(state, ctx=None):
    vstate = _ensure_ventures(state, ctx)
    blobs = []
    for row in vstate.get("list", []):
        payload = {
            "id": int(row.get("id", 1)),
            "end_time": int(row.get("end_time", 0)),
        }
        av_ids = [int(a) for a in row.get("avatar_id", []) if int(a) > 0]
        if av_ids:
            payload["avatar_id"] = av_ids
        blobs.append(proto24.encode("IslandVenture", payload))
    return {
        "retcode": 0,
        "venture_list": blobs,
        "is_all": True,
        "refresh_times": int(vstate.get("refresh_times", 0)),
    }


def _ensure_story_sweeps(state):
    sstate = state.setdefault("island_story_sweeps", {"used_stamina": 0, "list": []})
    if not isinstance(sstate, dict):
        sstate = {"used_stamina": 0, "list": []}
        state["island_story_sweeps"] = sstate
    sstate.setdefault("used_stamina", 0)
    sstate.setdefault("list", [])
    return sstate


def migrate_sweep_fragments(state, ctx):
    """Only repair IDs exclusive to the original story sweep fragment table."""
    from modules24.native_missions import split_inventory_reward, defer_inventory
    rows = [r for r in state['material_list'] if r['id'] in SWEEP_FRAGMENTS
            and r['id'] in ctx.get('gacha_avatar_fragments', {}) and r['id'] not in ctx.get('shop_materials', {})]
    if not rows:
        return
    from modules24.economy_gacha import _grant_avatar_item
    actual, pending, _ = split_inventory_reward(state, {'items': [(r['id'],0,r['num']) for r in rows if r['num']]}, ctx)
    for item in actual['items']:
        _grant_avatar_item(state, item, ctx)
    defer_inventory(state, pending)
    state['material_list'] = [r for r in state['material_list'] if r not in rows]


def get_story_sweep_snapshot(state, ctx=None):
    from modules24.battle_stage import rollover_story_attempts
    rollover_story_attempts(state, ctx or {})
    now = _now(ctx)
    sstate = _ensure_story_sweeps(state)
    blobs = []
    for row in sstate["list"]:
        over_time = int(row.get("over_time", 0))
        finished = bool(row.get("is_finished", False)) or (over_time > 0 and now >= over_time)
        row["is_finished"] = finished
        payload = {
            "sweep_id": int(row["sweep_id"]),
            "over_time": over_time,
            "is_finished": finished,
            "is_sieged": bool(row.get("is_sieged", False)),
        }
        av_ids = [int(a) for a in row.get("avatar_id_list", []) if int(a) > 0]
        if av_ids:
            payload["avatar_id_list"] = av_ids
        blobs.append(proto24.encode("IslandStorySweepData", payload))
    return {
        "retcode": 0,
        "story_sweep_list": blobs,
        "used_stamina": int(sstate.get("used_stamina", 0)),
    }


def _ensure_grand_keys(state):
    owned_max_lv = {}
    for w in state.get("weapon_list", []):
        if isinstance(w, dict):
            wid = int(w.get("id", 0))
            wlv = max(1, int(w.get("level", 1)))
            if wlv > owned_max_lv.get(wid, 0):
                owned_max_lv[wid] = wlv
    raw_keys = state.get("grand_keys", [])
    if not isinstance(raw_keys, list):
        raw_keys = []
    # Migrate away invalid legacy IDs (e.g. 1..4) and keep only real SEA 2.4 GrandKeyData IDs (201..204).
    by_id = {
        int(k["id"]): k
        for k in raw_keys
        if isinstance(k, dict) and int(k.get("id", 0)) in island_data24.GRAND_KEY_WEAPONS
    }
    keys = []
    for kid in DEFAULT_GRAND_KEY_IDS:
        weapon_ids = island_data24.GRAND_KEY_WEAPONS[kid]
        weapon_lv = max((owned_max_lv.get(wid, 0) for wid in weapon_ids), default=0)
        max_lv = island_data24.GRAND_KEY_MAX_LV.get(kid, 8)
        row = by_id.get(kid)
        if row is None:
            row = {
                "id": kid,
                "end_time": 0,
                "unlock_level": weapon_lv,
                "scoin_num": 0,
                "level": 1 if weapon_lv > 0 else 0,
                "breach_level": 0,
                "activate_level": 0,
                "skill": None,
            }
        else:
            if weapon_lv > 0:
                row["unlock_level"] = max(int(row.get("unlock_level", 0)), weapon_lv)
                row["level"] = max(1, min(max_lv, int(row.get("level", 0)) or 1))
            row.setdefault("skill", None)
        keys.append(row)
    state["grand_keys"] = keys
    return keys


def get_grand_key_snapshot(state, key_id_list=None):
    keys = _ensure_grand_keys(state)
    wanted = set(int(k) for k in (key_id_list or []))
    selected = [k for k in keys if not wanted or int(k["id"]) in wanted]
    blobs = []
    for k in selected:
        payload = {
            "id": int(k["id"]),
            "end_time": int(k.get("end_time", 0)),
            "unlock_level": int(k.get("unlock_level", 0)),
            "scoin_num": int(k.get("scoin_num", 0)),
            "level": int(k.get("level", 0)),
            "breach_level": int(k.get("breach_level", 0)),
            "activate_level": int(k.get("activate_level", 0)),
        }
        sk = k.get("skill")
        if isinstance(sk, dict) and int(sk.get("skill_id", 0)) > 0:
            payload["skill"] = proto24.encode("GrandKeySkill", {
                "key_id": int(sk.get("key_id", k["id"])),
                "skill_id": int(sk["skill_id"]),
                "last_time": int(sk.get("last_time", 0)),
            })
        blobs.append(proto24.encode("GrandKey", payload))
    return {
        "retcode": 0,
        "key_list": blobs,
        "is_all": not wanted,
    }


def _main_push(state):
    return (11, proto24.encode("GetMainDataRsp", {"retcode": 0, **state["main"], "is_all": True}))


def _island_push(state, ctx):
    return (157, proto24.encode("GetIslandRsp", get_island_snapshot(state, ctx)))


def _venture_push(state, ctx):
    return (169, proto24.encode("GetIslandVentureRsp", get_island_venture_snapshot(state, ctx)))


def _grand_key_push(state):
    return (607, proto24.encode("GetGrandKeyRsp", get_grand_key_snapshot(state)))


def _handle_island_collect(state, req_bytes, ctx):
    scoin, _ = _calc_collect_scoin(state, ctx)
    now = _now(ctx)
    data = _collect_state(state, ctx)
    data["last_collect_time"] = now
    if scoin > 0:
        state["main"]["scoin"] = min(business_clock24.SCOIN_LIMIT, int(state["main"].get("scoin", 0)) + scoin)
    rsp = proto24.encode("IslandCollectRsp", {
        "retcode": 0,
        "add_scoin": _u32(scoin),
        "is_extra": False,
    })
    return [
        (182, rsp),
        (184, proto24.encode("GetCollectCabinRsp", get_collect_cabin_snapshot(state, ctx))),
        _main_push(state),
    ]


def _advance_cabin(state, target, ctx):
    kind = int(target['type'])
    new_level = int(target.get('level', 0)) + 1
    levels = ctx.get('cabin_levels', {})
    caps = ctx.get('cabin_caps', {})
    if levels or caps:
        grade = max(1, int(target.get('extend_grade', 0)))
        required = levels.get((kind, new_level))
        if (required is None or state['main']['level'] < required
                or new_level > caps.get((kind, grade), 0)):
            return False
    else:
        # Older host fixtures have no expansion tables.
        if new_level > (20 if kind in (1, 3, 5) else 16):
            return False
        grade = max(int(target.get('extend_grade', 1)), min(4, 1 + new_level // 5))
    target.update(level=new_level, extend_grade=grade, level_up_end_time=0)
    return True


def _handle_level_up_cabin(state, req_bytes, ctx):
    req = proto24.decode("LevelUpCabinReq", req_bytes)
    ctype = int(req.get("cabin_type", 0))
    cabins = ensure_cabin_list(state, ctx)
    target = next((c for c in cabins if int(c["type"]) == ctype), None)
    if target is None:
        return [(159, proto24.encode("LevelUpCabinRsp", {"retcode": 1}))]
    if target.get("level_up_end_time") or not _advance_cabin(state, target, ctx):
        return [(159, proto24.encode("LevelUpCabinRsp", {"retcode": 1}))]
    return [
        (159, proto24.encode("LevelUpCabinRsp", {"retcode": 0})),
        _island_push(state, ctx),
    ]


def _handle_finish_cabin_level_up(state, req_bytes, ctx):
    req = proto24.decode("FinishCabinLevelUpReq", req_bytes)
    ctype = int(req.get("cabin_type", 0))
    cabins = ensure_cabin_list(state, ctx)
    target = next((c for c in cabins if int(c["type"]) == ctype), None)
    if not target or not target.get('level_up_end_time') or target['level_up_end_time'] > _now(ctx):
        return [(163, b'\x08\x01')]
    if target.get('level_up_end_time'):
        if not _advance_cabin(state, target, ctx):
            return [(163, proto24.encode("FinishCabinLevelUpRsp", {"retcode": 1}))]
    return [
        (163, proto24.encode("FinishCabinLevelUpRsp", {"retcode": 0})),
        _island_push(state, ctx),
    ]


def _handle_speed_up_cabin(state, req_bytes, ctx):
    cabins = ensure_cabin_list(state, ctx)
    # Current local upgrades finish immediately. A legacy timer has no cabin
    # selector in this client, so never complete all pending upgrades at once.
    pending = [c for c in cabins if c.get('level_up_end_time')]
    if len(pending)!=1 or pending[0]['level_up_end_time'] > _now(ctx) or not _advance_cabin(state,pending[0],ctx):
        return [(359,b'\x08\x01')]
    return [(359,b'\x08\x00'),_island_push(state,ctx)]


def _handle_extend_cabin(state, req_bytes, ctx):
    req = proto24.decode("ExtendCabinReq", req_bytes)
    ctype = int(req.get("cabin_type", 0))
    cabins = ensure_cabin_list(state, ctx)
    target = next((c for c in cabins if int(c["type"]) == ctype), None)
    if target is None:
        return [(161, proto24.encode("ExtendCabinRsp", {"retcode": 1}))]
    grade = int(target.get("extend_grade", 1))
    caps = ctx.get('cabin_caps', {})
    if grade >= 4 or (caps and (grade < 1 or (ctype, grade+1) not in caps
                               or target['level'] < caps.get((ctype, grade), 0))):
        return [(161, proto24.encode("ExtendCabinRsp", {"retcode": 1}))]
    target["extend_grade"] = grade + 1
    return [
        (161, proto24.encode("ExtendCabinRsp", {"retcode": 0})),
        _island_push(state, ctx),
        _main_push(state),
    ]


def _handle_add_cabin_tech(state, req_bytes, ctx):
    req = proto24.decode("AddCabinTechReq", req_bytes)
    ctype = int(req.get("cabin_type", 0))
    px, py = int(req.get("pos_x", 0)), int(req.get("pos_y", 0))
    cabins = ensure_cabin_list(state, ctx)
    target = next((c for c in cabins if int(c["type"]) == ctype), None)
    if target is None:
        return [(165, proto24.encode("AddCabinTechRsp", {"retcode": 1}))]
    nodes = (ctx or {}).get('cabin_tech')
    if nodes is not None:
        node = nodes.get((ctype,px,py))
        existing = [(c['type'],t['pos_x'],t['pos_y']) for c in cabins for t in c['tech_list']]
        power = next((c['level'] for c in cabins if c['type']==1),0)
        spent = sum(int(nodes[k]['PowerCost']) for k in existing if k in nodes)
        if (not node or (ctype,px,py) in existing or target['level'] < int(node['UnlockLevel'])
                or spent + int(node['PowerCost']) > ctx['cabin_power'].get(power,0)
                or int(node['UnlockAvatarID']) and not any(a.get('star') and
                    a['avatar_id']==int(node['UnlockAvatarID']) and a['level']>=int(node['UnlockAvatarLevel'])
                    for a in state['avatar_list'])):
            return [(165,b'\x08\x01')]
    techs = target.setdefault("tech_list", [])
    if not any(int(t.get("pos_x", -1)) == px and int(t.get("pos_y", -1)) == py for t in techs):
        techs.append({"pos_x": px, "pos_y": py})
    return [
        (165, proto24.encode("AddCabinTechRsp", {"retcode": 0})),
        _island_push(state, ctx),
    ]


def _handle_reset_cabin_tech(state, req_bytes, ctx):
    req = proto24.decode("ResetCabinTechReq", req_bytes)
    ctype = int(req.get("cabin_type", 0))
    cabins = ensure_cabin_list(state, ctx)
    target = next((c for c in cabins if int(c["type"]) == ctype), None)
    if target is None or not target.get('tech_list'):
        return [(167,b'\x08\x01')]
    target["tech_list"] = []
    return [
        (167, proto24.encode("ResetCabinTechRsp", {"retcode": 0})),
        _island_push(state, ctx),
    ]


def _venture_options(state,ctx):
    ctx = ctx or {}
    level = next((r['level'] for r in ensure_cabin_list(state,ctx) if r['type']==5),0)
    levels = ctx.get('venturecabinbasedata',{})
    if not levels:
        return DEFAULT_VENTURE_POOL, 5, 1
    if level not in levels:
        return (),0,0
    unlocked = {p for lv,row in levels.items() if lv<=level for p in row['UnlockVentureList'].split(',')}
    pool = [i for i,r in ctx['cabindispatchventuredata'].items()
            if i in island_data24.VENTURE_DATA and r['level']+':'+r['difficulty'] in unlocked]
    row = levels[level]
    # Keep the existing five local slots, with room for a replacement on starter cabins.
    size = min(5,int(row['maxVentureNumBase']),max(0,len(pool)-1))
    return pool,size,int(row['maxVentureInProgressNumBase'])


def _quote_venture(state, raw, ctx):
    if raw or not _venture_options(state,ctx)[1]:
        return [(222,b'\x08\x01')]
    v = _ensure_ventures(state,ctx)
    # Local fixed crystal price. Cabin refresh weights are not a currency table.
    v['quote'] = {'price':LOCAL_VENTURE_PRICE,'until':_now(ctx)+120,'count':v.get('refresh_times',0),
                  'idle':[r['id'] for r in v['list'] if not r.get('avatar_id')]}
    return [(222,b'\x08\x00\x10'+proto24.varint(v['quote']['price']))]


def _handle_refresh_venture(state, req_bytes, ctx):
    from modules24.economy_gacha import _spend_hcoin
    work = deepcopy(state)
    v = _ensure_ventures(work,ctx)
    quote = v.pop('quote',{})
    before = [r['id'] for r in v['list']]
    if (req_bytes or quote.get('price')!=LOCAL_VENTURE_PRICE or quote.get('until',0)<_now(ctx)
            or quote.get('idle')!=[r['id'] for r in v['list'] if not r.get('avatar_id')]
            or quote.get('count')!=v.get('refresh_times',0)):
        return [(172,b'\x08\x01')]
    _ensure_ventures(work,ctx,force_refresh=True)
    if sorted(before)==sorted(r['id'] for r in v['list']):
        return [(172,b'\x08\x01')]
    if not _spend_hcoin(work['main'],quote['price']):
        return [(172,b'\x08\x02')]
    state.update(work)
    return [_main_push(state),_venture_push(state,ctx),(172,b'\x08\x00')]


def _handle_dispatch_venture(state, req_bytes, ctx):
    req = proto24.decode("DispatchIslandVentureReq", req_bytes)
    vid = int(req.get("venture_id", 0))
    avatars = [int(a) for a in req.get("avatar_id_list", [])]
    stamina_cost, time_cost, _ = island_data24.VENTURE_DATA.get(vid, (20, 7200, (4001, 1001)))
    vstate = _ensure_ventures(state, ctx)
    target = next((v for v in vstate["list"] if int(v["id"]) == vid), None)
    busy = [v for v in vstate['list'] if v.get('avatar_id')]
    owned = {a['avatar_id'] for a in state['avatar_list'] if a.get('star')}
    limit = int((ctx or {}).get('cabindispatchventuredata',{}).get(vid,{}).get('avatarMaxNum',3))
    if (not target or target.get('avatar_id') or not 1<=len(avatars)<=limit or len(set(avatars))!=len(avatars)
            or not set(avatars)<=owned or any(set(avatars).intersection(v['avatar_id']) for v in busy)
            or len(busy)>=_venture_options(state,ctx)[2] or not _deduct_stamina(state, stamina_cost)):
        return [(174,b'\x08\x01')]
    target["end_time"] = _now(ctx) + _scaled_duration(time_cost)
    target["avatar_id"] = avatars
    return [
        (174, proto24.encode("DispatchIslandVentureRsp", {"retcode": 0})),
        _venture_push(state, ctx),
        _main_push(state),
    ]


def _handle_get_venture_reward(state, req_bytes, ctx):
    req = proto24.decode("GetIslandVentureRewardReq", req_bytes)
    vid = int(req.get("venture_id", 0))
    vstate = _ensure_ventures(state, ctx)
    target = next((v for v in vstate['list'] if v['id']==vid and v.get('avatar_id')),None)
    if not target or not 0 < target['end_time'] <= _now(ctx):
        return [(176,b'\x08\x01')]
    vstate["list"] = [v for v in vstate["list"] if int(v["id"]) != vid]
    _ensure_ventures(state, ctx)
    _, _, reward_items = island_data24.VENTURE_DATA.get(vid, (20, 7200, (4001, 1001)))
    if not reward_items:
        reward_items = (4001, 1001)
    scoin = 2000
    state["main"]["scoin"] = min(business_clock24.SCOIN_LIMIT, int(state["main"].get("scoin", 0)) + scoin)
    granted_mats = []
    reward_item_blobs = []
    for item_id in reward_items:
        granted_mats.append(_grant_material(state, item_id, 2))
        reward_item_blobs.append(proto24.encode("RewardItemData", {
            "id": item_id,
            "level": 0,
            "num": 2,
        }))
    bonus_id = 1001 if 1001 not in reward_items else 4001
    granted_mats.append(_grant_material(state, bonus_id, 1))
    drop_blobs = [proto24.encode("DropItem", {
        "item_id": bonus_id,
        "level": 0,
        "num": 1,
        "rarity": 3,
    })]
    reward_blob = proto24.encode("RewardData", {
        "scoin": scoin,
        "item_list": reward_item_blobs,
    })
    return [
        (176, proto24.encode("GetIslandVentureRewardRsp", {
            "retcode": 0,
            "reward_list": [reward_blob],
            "drop_item_list": drop_blobs,
            "succ_type": 1,
        })),
        _equipment_push(granted_mats),
        _venture_push(state, ctx),
        _main_push(state),
    ]


def _handle_cancel_venture(state, req_bytes, ctx):
    req = proto24.decode("CancelDispatchIslandVentureReq", req_bytes)
    vid = int(req.get("venture_id", 0))
    stamina_cost, _, _ = island_data24.VENTURE_DATA.get(vid, (20, 7200, (4001, 1001)))
    vstate = _ensure_ventures(state, ctx)
    row = next((v for v in vstate['list'] if v['id']==vid),None)
    if not row or not row.get('avatar_id') or row['end_time'] <= _now(ctx):
        return [(178,b'\x08\x01')]
    refund = stamina_cost
    row.update(end_time=0,avatar_id=[])
    _refund_stamina(state, refund)
    return [
        (178, proto24.encode("CancelDispatchIslandVentureRsp", {"retcode": 0, "add_stamina": _u32(refund)})),
        _venture_push(state, ctx),
        _main_push(state),
    ]


def _handle_speed_up_venture(state, req_bytes, ctx):
    req = proto24.decode("SpeedUpIslandVentureReq", req_bytes)
    vid = int(req.get("venture_id", 0))
    vstate = _ensure_ventures(state, ctx)
    now = _now(ctx)
    target = next((v for v in vstate['list'] if v['id']==vid),None)
    mid, count = req.get('material_id'), req.get('num',0)
    seconds = {6011:3600,6012:7200,6013:14400,6014:28800}.get(mid)
    if not target or not target.get('avatar_id') or target['end_time']<=now or not seconds or count<=0:
        return [(210,b'\x08\x01')]
    step = _scaled_duration(seconds)
    if (count-1)*step >= target['end_time']-now:
        return [(210,b'\x08\x01')]
    ok, changed = _consume_materials(state,[(mid,count)])
    if not ok:
        return [(210,b'\x08\x01')]
    target['end_time'] = max(now,target['end_time']-step*count)
    return [(210,b'\x08\x00'),*_material_push(changed),_venture_push(state,ctx)]


def _handle_story_sweep(state, req_bytes, ctx):
    req = proto24.decode("IslandStorySweepReq", req_bytes)
    sweep_id = int(req.get("sweep_id", 0))
    avatars = [int(a) for a in req.get("avatar_id_list", [])]
    from modules24.battle_stage import rollover_story_attempts
    fail = [(1206, b'\x08\x01')]
    data = island_data24.STORY_SWEEP_DATA.get(sweep_id)
    if not data or not (ctx or {}).get('stage_config'):
        return fail
    stage_id, _, time_cost, stamina_cost, max_enter_times, _, _ = data
    config = ctx['stage_config'](stage_id)
    stage_row = next((r for r in state['stage_list'] if r['id'] == stage_id), None)
    if (not config or not stage_row or not stage_row.get('is_done')
            or stage_row.get('progress', 0) < config['maxProgress']
            or state['main']['level'] < config['unlockPlayerLevel']
            or not set(range(config['challengeCount'])) <= set(stage_row.get('challenge_index_list', []))):
        return fail
    active = state.get('island_story_sweeps', {}).get('list', [])
    owned = {a['avatar_id'] for a in state['avatar_list'] if a.get('star')}
    if (not 1 <= len(avatars) <= 3 or len(set(avatars)) != len(avatars) or not set(avatars) <= owned
            or any(r['sweep_id'] == sweep_id or set(avatars).intersection(r.get('avatar_id_list', [])) for r in active)):
        return fail
    rollover_story_attempts(state, ctx)
    if max_enter_times and stage_row.get('enter_times', 0) >= max_enter_times:
        return fail
    if not _deduct_stamina(state, stamina_cost):
        return fail
    stage_row['enter_times'] = stage_row.get('enter_times', 0) + 1
    sstate = _ensure_story_sweeps(state)
    sstate["used_stamina"] = int(sstate.get("used_stamina", 0)) + stamina_cost
    now = _now(ctx)
    entry = {
        "sweep_id": sweep_id,
        "over_time": now + _scaled_duration(time_cost),
        "is_finished": False,
        "is_sieged": False,
        "avatar_id_list": avatars,
    }
    sstate["list"].append(entry)
    blob = proto24.encode("IslandStorySweepData", entry)
    packets = [
        (1206, proto24.encode("IslandStorySweepRsp", {
            "retcode": 0,
            "sweep_data": blob,
            "used_stamina": int(sstate.get("used_stamina", 0)),
        })),
        (1208, proto24.encode("GetIslandStorySweepInfoRsp", get_story_sweep_snapshot(state, ctx))),
        _main_push(state),
    ]
    if stage_row is not None:
        packets.append(_stage_push([stage_row]))
    return packets


def _handle_take_story_sweep_reward(state, req_bytes, ctx):
    req = proto24.decode("TakeIslandStorySweepRewardReq", req_bytes)
    sweep_id = int(req.get("sweep_id", 0))
    from modules24.economy_gacha import _empty_reward
    from modules24.modes_social import _grant_signin
    data = island_data24.STORY_SWEEP_DATA.get(sweep_id)
    active = state.get('island_story_sweeps', {}).get('list', [])
    entry = next((r for r in active if r['sweep_id'] == sweep_id), None)
    if not data or not entry or not (entry.get('is_finished') or 0 < entry.get('over_time', 0) <= _now(ctx)):
        return [(1210, b'\x08\x01')]
    _, frag_id, _, _, _, scoin_reward, exp_reward = data
    reward = _empty_reward([(frag_id, 0, 1), (1001, 0, 2)])
    reward.update(scoin=scoin_reward, exp=exp_reward)
    _, sync = _grant_signin(state, reward, ctx)
    active.remove(entry)
    drop_blobs = []
    if frag_id > 0:
        drop_blobs.append(proto24.encode("DropItem", {
            "item_id": frag_id,
            "level": 0,
            "num": 1,
            "rarity": 3,
            "is_stage_clear_drop": True,
        }))
    drop_blobs.append(proto24.encode("DropItem", {
        "item_id": 1001,
        "level": 0,
        "num": 2,
        "rarity": 3,
        "is_stage_clear_drop": True,
    }))
    return [
        (1210, proto24.encode("TakeIslandStorySweepRewardRsp", {
            "retcode": 0,
            "sweep_id": sweep_id,
            "siege_stage_id": 0,
            "drop_item_list": drop_blobs,
            "player_exp_reward": exp_reward,
            "exp_convert_scoin": 0,
            "scoin_reward": scoin_reward,
            "rank_scoin": 0,
        })),
        *sync,
        (1208, proto24.encode("GetIslandStorySweepInfoRsp", get_story_sweep_snapshot(state, ctx))),
    ]


def _handle_get_grand_key(state, req_bytes, ctx):
    req = proto24.decode("GetGrandKeyReq", req_bytes)
    ids = req.get("key_id_list", [])
    snap = get_grand_key_snapshot(state, None if (not ids or ids == [0]) else ids)
    return [(607, proto24.encode("GetGrandKeyRsp", snap))]


def _consume_materials(state, costs):
    if not costs:
        return True, []
    needed = {}
    for mid, need in costs:
        mid_i = int(mid)
        need_i = int(need)
        if need_i <= 0:
            continue
        needed[mid_i] = needed.get(mid_i, 0) + need_i
    if not needed:
        return True, []
    mats = state.setdefault("material_list", [])
    by_id = {int(m.get("id", 0)): m for m in mats if isinstance(m, dict)}
    for mid, need in needed.items():
        row = by_id.get(mid)
        if row is None or int(row.get("num", 0)) < need:
            return False, []
    changed = []
    for mid, need in needed.items():
        row = by_id[mid]
        row["num"] = int(row["num"]) - need
        changed.append(row)
    return True, changed


def _material_push(rows):
    if not rows:
        return []
    return [(27, proto24.encode("GetEquipmentDataRsp", {
        "retcode": 0,
        "is_all": False,
        "material_list": [proto24.encode("Material", r) for r in rows],
    }))]


def _key_level(state, kid):
    return max((w.get('level',1) for w in state.get('weapon_list',[])
                if w['id'] in island_data24.GRAND_KEY_WEAPONS.get(kid,())), default=0)


def _handle_grand_key_level_up(state, req_bytes, ctx):
    req = proto24.decode("GrandKeyLevelUpReq", req_bytes)
    kid = int(req.get("key_id", 0))
    keys = _ensure_grand_keys(state)
    target = next((k for k in keys if int(k["id"]) == kid), None)
    if target is None:
        return [(854, proto24.encode("GrandKeyLevelUpRsp", {"retcode": 1, "key_id": kid}))]
    max_lv = island_data24.GRAND_KEY_MAX_LV.get(kid, 8)
    cur_lv = max(1, int(target.get("level", 0)))
    if cur_lv >= max_lv or _key_level(state,kid) < (30,30,30,35,35,40,45)[cur_lv-1]:
        return [(854, proto24.encode("GrandKeyLevelUpRsp", {"retcode": 1, "key_id": kid, "level": cur_lv}))]
    ok, changed = _consume_materials(state, island_data24.GRAND_KEY_LEVEL_COST.get((kid, cur_lv), ()))
    if not ok:
        return [(854, proto24.encode("GrandKeyLevelUpRsp", {"retcode": 1, "key_id": kid, "level": cur_lv}))]
    target["unlock_level"] = max(1, int(target.get("unlock_level", 0)))
    target["level"] = min(max_lv, cur_lv + 1)
    return [
        *_material_push(changed),
        _grand_key_push(state),
        (854, proto24.encode("GrandKeyLevelUpRsp", {"retcode": 0, "key_id": kid, "level": target["level"]})),
    ]


def _handle_grand_key_breach(state, req_bytes, ctx):
    req = proto24.decode("GrandKeyBreachReq", req_bytes)
    kid = int(req.get("key_id", 0))
    keys = _ensure_grand_keys(state)
    target = next((k for k in keys if int(k["id"]) == kid), None)
    if target is None:
        return [(858, proto24.encode("GrandKeyBreachRsp", {"retcode": 1, "key_id": kid}))]
    max_breach = island_data24.GRAND_KEY_MAX_BREACH.get(kid, 0)
    if not _key_level(state,kid) or target.get('breach_level',0)>=max_breach:
        return [(858,proto24.encode("GrandKeyBreachRsp", {"retcode":1, "key_id":kid, "breach_level":target.get("breach_level",0)}))]
    target["unlock_level"] = max(1, int(target.get("unlock_level", 0)))
    target["breach_level"] = min(max_breach, int(target.get("breach_level", 0)) + 1)
    return [
        _grand_key_push(state),
        (858, proto24.encode("GrandKeyBreachRsp", {"retcode": 0, "key_id": kid, "breach_level": target["breach_level"]})),
    ]


def _handle_grand_key_activate(state, req_bytes, ctx):
    req = proto24.decode("GrandKeyActivateSkillReq", req_bytes)
    keys = _ensure_grand_keys(state)
    by_id = {int(k["id"]): k for k in keys}
    now = _now(ctx)
    costs = []
    plan = []
    seen = set()
    fail = [(860,b'\x08\x01')]
    for raw_skill in req.get("key_list", []):
        if not isinstance(raw_skill, (bytes, bytearray)):
            continue
        sk = proto24.decode("GrandKeySkill", bytes(raw_skill))
        kid = int(sk.get("key_id", 0))
        sid = int(sk.get("skill_id", 0))
        last_time = int(sk.get("last_time", 0)) or 86400
        target = by_id.get(kid)
        if (not target or not _key_level(state,kid) or kid in seen or sid//100!=kid
                or sid not in island_data24.GRAND_KEY_SKILL_COST or target['level']<sid%100
                or not 0 < last_time <= 86400 or now+last_time > 0xffffffff
                or target.get('end_time',0)>now and (target.get('skill') or {}).get('skill_id')==sid):
            return fail
        seen.add(kid)
        costs.append(island_data24.GRAND_KEY_SKILL_COST[sid])
        plan.append((target, kid, sid, last_time))
    if not plan:
        return fail
    ok, changed = _consume_materials(state, costs)
    if not ok:
        return [(860, proto24.encode("GrandKeyActivateSkillRsp", {"retcode": 1}))]
    for target, kid, sid, last_time in plan:
        target["end_time"] = now + last_time
        target["activate_level"] = max(1, int(target.get("level", 1)))
        target["skill"] = {"key_id": kid, "skill_id": sid, "last_time": last_time}
    return [
        *_material_push(changed),
        _grand_key_push(state),
        (860, proto24.encode("GrandKeyActivateSkillRsp", {"retcode": 0})),
    ]


def _handle_grand_key_reset(state, req_bytes, ctx):
    req = proto24.decode("GrandKeyResetReq", req_bytes)
    ids = [int(k) for k in req.get("key_id_list", [])]
    keys = _ensure_grand_keys(state)
    by_id = {int(k["id"]): k for k in keys}
    for kid in ids:
        target = by_id.get(kid)
        if target is not None:
            target["skill"] = None
            target["end_time"] = 0
            target["activate_level"] = 0
    return [
        (856, proto24.encode("GrandKeyResetRsp", {"retcode": 0, "key_id_list": ids})),
        _grand_key_push(state),
    ]


def _handle_grand_key_contrast(state, req_bytes, ctx):
    req = proto24.decode("GrandKeyContrastReq", req_bytes)
    uid = int(req.get("unique_id", 0))
    weapon = next(
        (w for w in state.get("weapon_list", []) if isinstance(w, dict) and int(w.get("unique_id", 0)) == uid),
        None,
    )
    if weapon is None:
        return [(862, proto24.encode("GrandKeyContrastRsp", {"retcode": 1, "unique_id": uid, "unique_id_after": 0}))]
    new_id = island_data24.GRAND_KEY_CONTRAST.get(int(weapon.get("id", 0)))
    if not new_id:
        return [(862, proto24.encode("GrandKeyContrastRsp", {"retcode": 1, "unique_id": uid, "unique_id_after": 0}))]
    weapon["id"] = new_id
    from modules24 import avatar_equip
    equip_push = avatar_equip.equipment_snapshot(state, b"", ctx)
    return [
        *equip_push,
        _grand_key_push(state),
        (862, proto24.encode("GrandKeyContrastRsp", {"retcode": 0, "unique_id": uid, "unique_id_after": uid})),
    ]


def register(registry, helpers):
    registry[158] = _handle_level_up_cabin
    registry[160] = _handle_extend_cabin
    registry[162] = _handle_finish_cabin_level_up
    registry[164] = _handle_add_cabin_tech
    registry[166] = _handle_reset_cabin_tech
    registry[168] = lambda state,raw,ctx: [_venture_push(state,ctx)] if not raw else [(169,b'\x08\x01')]
    registry[221] = _quote_venture
    registry[171] = _handle_refresh_venture
    registry[173] = _handle_dispatch_venture
    registry[175] = _handle_get_venture_reward
    registry[177] = _handle_cancel_venture
    registry[181] = _handle_island_collect
    registry[209] = _handle_speed_up_venture
    registry[358] = _handle_speed_up_cabin
    registry[606] = _handle_get_grand_key
    registry[853] = _handle_grand_key_level_up
    registry[855] = _handle_grand_key_reset
    registry[857] = _handle_grand_key_breach
    registry[859] = _handle_grand_key_activate
    registry[861] = _handle_grand_key_contrast
    registry[1205] = _handle_story_sweep
    registry[1207] = lambda state,raw,ctx: [(1208, proto24.encode(
        "GetIslandStorySweepInfoRsp", get_story_sweep_snapshot(state, ctx)))] if not raw else [(1208, b'\x08\x01')]
    registry[1209] = _handle_take_story_sweep_reward
