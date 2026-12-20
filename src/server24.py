"""PC-side bridge responses and runtime state for the local SEA account."""
from copy import deepcopy
import hashlib
import json
import logging
import os
import tempfile
import threading
import time
from pathlib import Path

from bridge_schema24 import CG_NONE, CG_START
from modules24 import business_clock24
from proto24 import encode

TEMPLATE_PATH = Path(__file__).with_name("fixtures") / "bridge24.json"
DEFAULT_STATE_PATH = Path(__file__).resolve().parents[1] / "work" / "bridge24-account.json"
TEMPLATE = json.loads(TEMPLATE_PATH.read_text(encoding="utf-8"))
STATE_KEYS = ("is_first_login", "guide_id_list", "main", "card", "avatar_list", "weapon_list",
              "stigmata_list", "material_list", "stage_list", "mission_list", "cabin_list")
INITIAL_STATE = {"schema": 1, "uid": 1, **{key: TEMPLATE[key] for key in STATE_KEYS}}
GUIDES = TEMPLATE["guides"]
AVATAR_COMBAT_CONFIG = {
    # Existing 1.9 offline compatibility coefficients, not official SEA rates.
    'avatar_combat_base_weight': 100, 'avatar_combat_base_star_rate': 2000,
    'avatar_combat_base_level_rate': 300, 'avatar_combat_base_unlock_star_rate': 1000,
    'avatar_combat_skill_weight': 300, 'avatar_combat_island_weight': 1,
    'avatar_combat_weapon_weight': 100, 'avatar_combat_weapon_rarity_rate': 5000,
    'avatar_combat_weapon_sub_rarity_rate': 1000, 'avatar_combat_weapon_level_rate': 200,
    'avatar_combat_stigmata_weight': 60, 'avatar_combat_stigmata_rarity_rate': 5000,
    'avatar_combat_stigmata_sub_rarity_rate': 1000, 'avatar_combat_stigmata_level_rate': 200,
    'avatar_combat_stigmata_suit_num_rate': 500,
}
COLLECTIONS = {
    "GetAvatarData": [("avatar_list", "Avatar", "avatar_id", "avatar_id_list")],
    "GetEquipmentData": [("weapon_list", "Weapon", "unique_id", "weapon_unique_id_list"),
                         ("stigmata_list", "Stigmata", "unique_id", "stigmata_unique_id_list"),
                         ("material_list", "Material", "id", "material_id_list")],
    "GetStageData": [("stage_list", "Stage", "id", "stage_id_list")],
    "GetMissionData": [("mission_list", "Mission", "mission_id", None)],
}


def account_uid(state):
    uid = state.get('uid', 1)
    if type(uid) is not int or not 1 <= uid <= 0xffffffff:
        raise ValueError('invalid SEA account UID')
    return uid


# Histories are append-only in the handlers. Copy their containers, but avoid
# walking every historical receipt on each unrelated packet.
_HISTORY = (('stage_runtime', 'settlements', list), ('gacha_runtime', 'history', list),
            ('local_recharge_runtime', 'orders', dict), (None, 'gm_nonces', list))
_HISTORY_LIMIT = 32 * 1024 * 1024


def _storage_view(state):
    import base64, zlib
    view = state.copy()
    for parent, key, kind in _HISTORY:
        group = state.get(parent) if parent else state
        rows = group.get(key) if isinstance(group, dict) else None
        if not isinstance(rows, kind) or len(rows) < 256:
            continue
        raw = json.dumps(rows, separators=(',', ':'), ensure_ascii=False).encode()
        if len(raw) > _HISTORY_LIMIT:
            continue
        packed = base64.b64encode(zlib.compress(raw, 1)).decode('ascii')
        if len(packed) + 64 < len(raw):
            if parent:
                view[parent] = group.copy()
            (view[parent] if parent else view)[key] = {'_b24_z1': packed}
    return view


def _restore_history(state):
    import base64, zlib
    for parent, key, kind in _HISTORY:
        group = state.get(parent) if parent else state
        value = group.get(key) if isinstance(group, dict) else None
        if not isinstance(value, dict) or '_b24_z1' not in value:
            continue
        if len(value) != 1:
            raise ValueError('Mixed history formats')
        decoder = zlib.decompressobj()
        try:
            raw = decoder.decompress(base64.b64decode(value['_b24_z1'], validate=True), _HISTORY_LIMIT + 1)
        except (TypeError, zlib.error) as error:
            raise ValueError('Invalid history encoding') from error
        if len(raw) > _HISTORY_LIMIT or not decoder.eof or decoder.unused_data:
            raise ValueError('Invalid packed history')
        rows = json.loads(raw)
        if not isinstance(rows, kind):
            raise ValueError('Invalid history type')
        group[key] = rows


_SCALARS = (str, int, float, bool, type(None))


def _copy_tree(value):
    # Account values are JSON trees. Avoid deepcopy's dispatch and memo work
    # for scalar fields and flat equipment rows.
    if type(value) is dict:
        return {k: v if type(v) in _SCALARS else _copy_tree(v) for k, v in value.items()}
    if type(value) is list:
        return [_copy_tree(v) for v in value]
    return value if type(value) in _SCALARS else deepcopy(value)


def _candidate(state):
    work = state.copy()
    skips = []
    for parent, key, kind in _HISTORY:
        group = state.get(parent) if parent else state
        if isinstance(group, dict) and isinstance(group.get(key), kind):
            if parent:
                work[parent] = group.copy()
            del (work[parent] if parent else work)[key]
            skips.append((parent, key, group[key]))
    result = _copy_tree(work)
    for parent, key, rows in skips:
        (result[parent] if parent else result)[key] = rows.copy()
    return result


def normalize_account(state):
    """Apply local limits and add fields absent from legacy schema-1 saves."""
    _restore_history(state)
    state['uid'] = account_uid(state)
    # Older guided presets kept the flag even after the opening or stage 1-1.
    if state.get('is_first_login') and (40001 in state['guide_id_list'] or any(
            row['id'] == 10101 and row.get('is_done') for row in state['stage_list'])):
        state['is_first_login'] = False
    main = state['main']
    previous = main.get('scoin', 0)
    main['scoin'] = business_clock24.clamp_scoin(previous)
    if main['scoin'] != previous:
        logging.info('Capped legacy scoin uid=%d excess=%d', state['uid'], previous - main['scoin'])
    main.setdefault('skill_point_limit', business_clock24.SKILL_POINT_LIMIT)
    ensure_equipment_capacity(state)
    repair_duplicate_equipment_uids(state)
    return state


def repair_duplicate_equipment_uids(state):
    """Ensure weapon_list and stigmata_list share no duplicate or zero unique_id."""
    weapons = state.get('weapon_list', [])
    stigmata = state.get('stigmata_list', [])
    if not isinstance(weapons, list) or not isinstance(stigmata, list):
        return False
    all_uids = [int(x.get('unique_id', 0)) for seq in (stigmata, weapons) for x in seq if isinstance(x, dict)]
    if len(set(all_uids)) == len(all_uids) and 0 not in all_uids:
        return False
    next_uid = max(all_uids, default=0) + 1
    seen = set()
    repaired = False
    affixes = state.get('stigmata_affixes')
    avatars = state.get('avatar_list', [])
    for row in stigmata:
        if not isinstance(row, dict):
            continue
        uid = int(row.get('unique_id', 0))
        if uid <= 0 or uid in seen:
            new_uid = next_uid
            next_uid += 1
            if isinstance(affixes, dict) and str(uid) in affixes and str(new_uid) not in affixes and uid not in seen:
                affixes[str(new_uid)] = affixes.pop(str(uid))
            if uid > 0 and uid not in seen:
                for av in avatars:
                    if isinstance(av, dict):
                        for field in ('stigmata_unique_id_1', 'stigmata_unique_id_2', 'stigmata_unique_id_3'):
                            if av.get(field) == uid:
                                av[field] = new_uid
            row['unique_id'] = new_uid
            seen.add(new_uid)
            repaired = True
        else:
            seen.add(uid)
    weapon_kept = set()
    for row in weapons:
        if not isinstance(row, dict):
            continue
        uid = int(row.get('unique_id', 0))
        if uid <= 0 or uid in seen:
            new_uid = next_uid
            next_uid += 1
            if uid > 0 and uid not in weapon_kept:
                for av in avatars:
                    if isinstance(av, dict) and av.get('weapon_unique_id') == uid:
                        av['weapon_unique_id'] = new_uid
            row['unique_id'] = new_uid
            seen.add(new_uid)
            weapon_kept.add(new_uid)
            repaired = True
        else:
            seen.add(uid)
            weapon_kept.add(uid)
    if repaired:
        logging.info('Repaired duplicate equipment unique_ids uid=%s', state.get('uid'))
    return repaired


def ensure_equipment_capacity(state):
    main = state['main']
    count = len(state['weapon_list']) + len(state['stigmata_list'])
    minimum = business_clock24.minimum_equipment_capacity(main['level'], count)
    capacity = main.get('equipment_size_limit', 0)
    if type(capacity) is not int or not 0 <= capacity <= 0xffffffff:
        raise ValueError('invalid equipment capacity')
    main['equipment_size_limit'] = max(capacity, minimum)


class AccountState:
    def __init__(self, path=None, *, persist_migration=False):
        self.path = Path(path).resolve() if path is not None else None
        self.lock = threading.RLock()
        self.data = deepcopy(INITIAL_STATE)
        if self.path is None:
            return
        if (self.path == TEMPLATE_PATH.resolve() or
                self.path.exists() and self.path.samefile(TEMPLATE_PATH)):
            raise ValueError("The account state path must differ from the bridge template")
        if self.path.exists():
            state = json.loads(self.path.read_text(encoding="utf-8"))
            if (not isinstance(state, dict) or type(state.get('schema')) is not int or state['schema'] != 1 or
                    any(type(state.get(key)) is not type(INITIAL_STATE[key])
                        for key in STATE_KEYS)):
                raise ValueError(f"Unsupported SEA 2.4 account state: {self.path}")
            before = state['main'].copy()
            before_weapons = [row.get('unique_id') for row in state.get('weapon_list', []) if isinstance(row, dict)]
            before_stigmata = [row.get('unique_id') for row in state.get('stigmata_list', []) if isinstance(row, dict)]
            had_uid = 'uid' in state
            was_first_login = state['is_first_login']
            normalize_account(state)
            self._validate(state)
            self.data = state
            uids_changed = (
                [row.get('unique_id') for row in state.get('weapon_list', []) if isinstance(row, dict)] != before_weapons
                or [row.get('unique_id') for row in state.get('stigmata_list', []) if isinstance(row, dict)] != before_stigmata
            )
            if persist_migration and (not had_uid or state['main'] != before or uids_changed
                                      or was_first_login != state['is_first_login']):
                self._save(state)
            logging.info('Account loaded path=%s sha256=%s', self.path,
                         hashlib.sha256(self.path.read_bytes()).hexdigest())
        else:
            self._save(self.data)

    @staticmethod
    def _validate(state, previous=None):
        from modules24.avatar_equip import project_avatar
        account_uid(state)
        scoin = state['main'].get('scoin', 0)
        if business_clock24.clamp_scoin(scoin) != scoin:
            raise ValueError('scoin limit exceeded')
        affixes = state.get('stigmata_affixes', {})
        if not isinstance(affixes, dict):
            raise ValueError('Invalid stigmata affixes')
        owned_stigmata = {str(row['unique_id']) for row in state['stigmata_list']}
        for uid, affix in (affixes.items() if previous is None or affixes != previous.get("stigmata_affixes", {}) or state["stigmata_list"] != previous["stigmata_list"] else ()):
            if uid not in owned_stigmata or not isinstance(affix, dict):
                raise ValueError('Invalid stigmata affix owner')
            if any(type(affix.get(k)) is not int or affix[k] < 0 for k in ('slot_num', 'refine_value')) or affix['slot_num'] > 2:
                raise ValueError('Invalid stigmata affix state')
            for key in ('rune_list', 'wait_select_rune_list'):
                runes = affix.get(key)
                if not isinstance(runes, list) or len(runes) > 2 or any(
                    not isinstance(rune, dict) or any(type(rune.get(k)) is not int or rune[k] < 0 for k in ('rune_id', 'strength_percent'))
                    for rune in runes):
                    raise ValueError('Invalid stigmata runes')
        skills = state.get('avatar_skills', {})
        if not isinstance(skills, dict):
            raise ValueError('Invalid avatar skills')
        owned = {str(row['avatar_id']) for row in state['avatar_list']}
        for aid, groups in (skills.items() if previous is None or skills != previous.get("avatar_skills", {}) or state["avatar_list"] != previous["avatar_list"] else ()):
            if aid not in owned or not isinstance(groups, list):
                raise ValueError('Invalid avatar skill owner or groups')
            seen = set()
            for group in groups:
                if not isinstance(group, dict) or type(group.get('skill_id')) is not int or group['skill_id'] <= 0 or group['skill_id'] in seen or not isinstance(group.get('sub_skill_list'), list):
                    raise ValueError('Invalid skill group')
                seen.add(group['skill_id'])
                subs = set()
                for sub in group['sub_skill_list']:
                    if (not isinstance(sub, dict) or type(sub.get('sub_skill_id')) is not int or sub['sub_skill_id'] <= 0 or sub['sub_skill_id'] in subs or type(sub.get('level')) is not int or sub['level'] < 0 or type(sub.get('is_mask')) is not bool):
                        raise ValueError('Invalid subskill')
                    subs.add(sub['sub_skill_id'])
        encode("GetFinishGuideDataRsp", {"guide_id_list": state["guide_id_list"]})
        encode("GetMainDataRsp", state["main"])
        encode("GetPlayerCardRsp", state["card"])
        for definitions in COLLECTIONS.values():
            for field, message, key, _ in definitions:
                unchanged = previous is not None and state[field] == previous[field]
                if message == "Avatar" and previous is not None and skills != previous.get("avatar_skills", {}):
                    unchanged = False
                for row in (() if unchanged else state[field]):
                    if not isinstance(row, dict) or key not in row:
                        raise ValueError(f"Invalid saved {field} entry")
                    encode(message, project_avatar(state, row) if message == 'Avatar' else row)
        materials = state["material_list"]
        if (previous is None or materials != previous["material_list"]) and (any("num" not in item for item in materials) or len({item["id"] for item in materials}) != len(materials)):
            raise ValueError("Invalid saved material quantities or duplicate material IDs")
        for row in (() if previous is not None and state["cabin_list"] == previous["cabin_list"] else state["cabin_list"]):
            from modules24.island24 import _encode_cabin
            _encode_cabin(row)

    def _save(self, state):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=self.path.parent,
                                             prefix=self.path.name + ".", delete=False) as file:
                temporary = Path(file.name)
                serialized = json.dumps(_storage_view(state), ensure_ascii=False, separators=(",", ":")) + "\n"
                file.write(serialized)
                file.flush()
                os.fsync(file.fileno())
            temporary.replace(self.path)
            logging.info('Account saved path=%s sha256=%s', self.path,
                         hashlib.sha256(serialized.encode('utf-8')).hexdigest())
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def dispatch_module(self, router, cmd, payload, ctx=None):
        """Commit an entire module operation before exposing its packets."""
        with self.lock:
            ctx = business_clock24.request_context(ctx)
            previous = self.data
            candidate = _candidate(self.data)
            # Keep equipment snapshots readable even if storage is unavailable.
            if cmd != 26:
                business_clock24.recover_stamina(candidate, ctx, start_overflow=cmd == 701)
            ctx['_account_candidate'] = candidate
            packets = router.dispatch(cmd, candidate, payload, ctx)
            expected = getattr(router, 'expected_responses', {}).get(cmd)
            if expected and not any(number == expected for number, _ in packets):
                raise ValueError(f"Missing response {expected} for request {cmd}")
            changed = candidate['main'].get('stamina') != previous['main'].get('stamina')
            left = None if cmd == 26 else business_clock24.recover_stamina(candidate, ctx, start_overflow=changed)
            if left is not None:
                from proto24 import decode
                for index, (number, body) in enumerate(packets):
                    if number == 11:
                        result = decode('GetMainDataRsp', body)
                        if 'stamina' in result:
                            result.update(stamina=candidate['main']['stamina'], stamina_recover_left_time=left)
                            packets[index] = (11, encode('GetMainDataRsp', result))
            if ctx and callable(ctx.get('mission_synchronize')):
                from proto24 import iter_fields
                from modules24.native_missions import record_growth_event
                from modules24.economy_gacha import mission_data
                success_response = {29: 30, 31: 32, 35: 36, 39: 40}.get(cmd)
                success = any(number == success_response and
                              any(tag == 1 and wire == 0 and value == 0
                                  for tag, wire, value in iter_fields(body))
                              for number, body in packets) if success_response else False
                if success:
                    if cmd == 35:
                        before = {a['avatar_id']: a.get('level', 0) for a in self.data['avatar_list']}
                        if any(a.get('level', 0) > before.get(a['avatar_id'], 0)
                               for a in candidate['avatar_list']):
                            record_growth_event(candidate, 'avatar_level', business_clock24.today(ctx))
                    elif cmd == 31:
                        from modules24.avatar_equip import _equipment_request
                        descriptor, _ = _equipment_request(payload)
                        kind = {3: 'weapon_power_up', 4: 'stigmata_power_up'}.get(descriptor.get(1))
                        if kind:
                            record_growth_event(candidate, kind, business_clock24.today(ctx))
                    packets += mission_data(candidate, b'', ctx)
            if candidate['main'].get('level', 0) > previous['main'].get('level', 0) and ctx.get('activity_rows'):
                from modules24.progress24 import rollover
                rollover(candidate, ctx)
            if candidate != self.data:
                self._validate(candidate, previous)
                if cmd == 43 and 'battle_lab_mailbox' in ctx:
                    from modules24 import battle_lab24
                    if battle_lab24._active(candidate.get('stage_runtime', {})):
                        battle_lab24.publish_settings(candidate, ctx)
                if self.path is not None:
                    self._save(candidate)
                self.data = candidate
            if cmd == 251 and ctx.get('reward_notice') and any(
                    number == 252 and body.startswith(b'\x08\x04') for number, body in packets):
                try:
                    ctx['reward_notice']('奖励已达上限，道具未消耗')
                except Exception:
                    logging.exception('Inventory limit notice unavailable')
            if ctx.get('reward_notice') and previous.get('signin_pending') != self.data.get('signin_pending'):
                def total(data):
                    pending = data.get('signin_pending',{})
                    return sum(i[2] for i in pending.get('items',())),pending.get('scoin',0)
                old, new = total(previous), total(self.data)
                gain, gold = new[0]-old[0], new[1]-old[1]
                if gain or gold:
                    amount = '、'.join(x for x in (f'物品×{abs(gain)}' if gain else '',
                                                   f'金币×{abs(gold)}' if gold else '') if x)
                    try:
                        ctx['reward_notice']((f'库存已满，{amount}已暂存，腾出空间后重登补发'
                                              if gain>0 or gold>0 else f'已补发暂存奖励，{amount}'))
                    except Exception:
                        logging.exception('Reward notice unavailable after commit')
            if cmd in (43, 45) and 'battle_lab_mailbox' in ctx:
                from modules24.battle_lab24 import sync_after_stage
                try:
                    sync_after_stage(self, ctx, cmd, packets, previous)
                except Exception:
                    # The save has already committed. A mailbox failure must not
                    # make the client retry an accepted settlement.
                    logging.exception('Training mailbox sync failed after commit cmd_id=%d', cmd)
            return packets

    def finish_guides(self, request, ctx=None, *, sync=None):
        ids = request.get("guide_id_list", [])
        native = (ctx or {}).get('native_guides')
        if native is not None:
            compat = {}
            for cid in (5001, 40090):  # Gacha/awakening & DormCG1 client compatibility ids
                if cid not in native:
                    compat[cid] = None
            if request.get('is_force_finish', False) and isinstance(ids, list):
                for gid in ids:
                    if type(gid) is int and gid > 0 and gid not in native:
                        compat[gid] = None
            if compat:
                native = {**native, **compat}
        if (not isinstance(ids, list) or not 0 < len(ids) <= 256 or
                any(type(guide_id) is not int or (guide_id not in native if native is not None else str(guide_id) not in GUIDES) for guide_id in ids)):
            logging.warning("OPEN unsupported or invalid guide report ids=%s", ids)
            return {"retcode": 1}
        ids = list(dict.fromkeys(ids))
        result = {"retcode": 0, "guide_id_list": ids, "is_finish": True}
        updates = []
        with self.lock:
            completed = set(self.data["guide_id_list"])
            pending = set(ids) - completed
            if not pending:
                return result
            state = deepcopy(self.data)
            materials = {item["id"]: item for item in state["material_list"]}
            for guide_id in ids:
                if guide_id not in pending:
                    continue
                if native is not None:
                    config = native[guide_id]
                    if config is not None:
                        reward_id, skip_reward = config
                        claimed = state.setdefault('guide_reward_claimed', [])
                        if reward_id and guide_id not in claimed and (not request.get('is_force_finish', False) or skip_reward):
                            try:
                                reward = deepcopy(ctx['resolve_reward'](reward_id))
                                limits = ctx.get('shop_materials', {})
                                balances = {item['id']: item['num'] for item in state['material_list']}
                                items = []
                                for identity, level, amount in reward['items']:
                                    if identity in limits:
                                        limit = int(limits[identity]['quantityLimit'])
                                        amount = min(amount, max(0, limit - balances.get(identity, 0)))
                                        balances[identity] = balances.get(identity, 0) + amount
                                    if amount:
                                        items.append((identity, level, amount))
                                reward['items'] = items
                                _, packets = ctx['grant_reward'](state, reward)
                                updates.extend(packets)
                                claimed.append(guide_id)
                            except (KeyError, ValueError, TypeError):
                                logging.exception('OPEN unsupported native guide reward id=%s', guide_id)
                                return {'retcode': 1}
                    continue
                guide = GUIDES[str(guide_id)]
                # In the donor table, SkipReward opts into the configured
                # reward when the client reports a forced skip.
                if request.get("is_force_finish", False) and not guide["skip_reward"]:
                    continue
                for item in guide["materials"]:
                    stack = materials.setdefault(item["id"], {"id": item["id"], "num": 0})
                    count = stack["num"] + item["num"]
                    stack["num"] = min(count, item["quantity_limit"])
            state["guide_id_list"] = sorted(completed | pending)
            if 40001 in pending:
                # Commit CG completion and the login flag in the same save.
                state['is_first_login'] = False
            if native is None:
                state["material_list"] = list(materials.values())
            self._validate(state)
            if self.path is not None:
                try:
                    self._save(state)
                except OSError:
                    logging.exception("OPEN could not persist guide report ids=%s", ids)
                    return {"retcode": 1}
            self.data = state
            if sync is not None:
                sync.extend(updates)
        return result


# Fixed local query results. Request-dependent and account-backed replies stay below.
SIMPLE_LOBBY_ACKS = {
    "GetAskAddFriendList": {"retcode": 0},
    "GetRecommendFriendList": {"retcode": 0},
    "GetAssistantFrozenList": {"retcode": 0},
    "GetInviteFriend": {"retcode": 0},
    "GetPedia": {"retcode": 0},
    "MpGetMatchInfo": {"retcode": 0},
    "GetSeasonData": {"retcode": 0},
    "GetHaveTakenShareReward": {"retcode": 0},
    "GetSurveyData": {"retcode": 0},
    "GetFriendList": {"retcode": 0, "is_whole_data": True, "assistant_num": 0},
    "MpGetTeam": {"retcode": 2},
    # Empty local interval. SEA reads all four optional fields on success.
    "GetExBossSchedule": {"retcode": 0, "begin_time": 0, "end_time": 0,
                          "min_level": 38, "image_path": ""},
    # Even NOT_OPEN reads the three optional counters on a present ExBossInfo.
    "GetExBossInfo": {"retcode": 2, "boss_info": encode("ExBossInfo", {})},
    "GetFrameData": {"retcode": 0, "is_all": True},
    "GetWorldBossData": {"retcode": 0, "event_id": 0},
    "GetVersionActivity": {"retcode": 0, "id": 0},
    "SealedModeGetPlayerStatus": {"retcode": 0, "status": 0},
    "GetTimeLimitAddUpData": {"retcode": 2},  # SEA NOT_OPEN
    "GetWareHouseData": {"retcode": 2},  # SEA NOT_IN_ARMADA
    "GeneralActivityGetSchedule": {"retcode": 0},
    "GetSealedModeSchedule": {"retcode": 0, "open_time": 0, "close_time": 0},
    "ArmadaMatrixGetSchedule": {"retcode": 0, "open_time": 0, "close_time": 0},
    "GetArmadaWarSeason": {"retcode": 0, "id": 0},
    "GetArmadaData": {"retcode": 0, "status": 1},  # SEA ARMADA_PLAYER_NOT_JOIN
    "GetRecommendArmada": {"retcode": 0},
    "GetArmadaStage": {"retcode": 2},  # SEA NOT_IN_ARMADA
    "GetConsignedOrderData": {"retcode": 2},  # SEA NOT_IN_ARMADA
    "GetMailData": {"retcode": 0, "is_all": True},
    "GetDeleteMaterial": {"retcode": 0},
    "GetExtraStoryAchieveData": {"retcode": 0, "is_all": True},
    "CheckExtraStoryLockedAvatarBindEquip": {"retcode": 0},
    "GetAvatarBindEquipInChallengeMode": {"retcode": 0},
    "GetGalInteractTriggerEvent": {"retcode": 0},
    "TakeGalInteractTriggerEvent": {"retcode": 0},
    "GetGoBack": {"retcode": 0, "go_back_end_time": 0, "login_days": 0},
    # Keep next_take_time absent so the widget does not start its timer.
    "GetOnlineRewardActivity": {"retcode": 0, "begin_time": 0, "end_time": 0},
    "GetExtractReforgeActivity": {"retcode": 0, "begin_time": 0, "end_time": 0, "is_reforge": False},
    "GetWeekDayActivityData": {"retcode": 0, "is_whole_data": True},
    "GetTrialAvatar": {"retcode": 0, "is_all_update": True},
    "TakeWeekDayActivityReturnCoin": {"retcode": 0, "num": 0},
    "GetInviteeFriend": {"retcode": 0},
    "GetActivityOpenworld": {"retcode": 0},
    "GetRankScheduleData": {"retcode": 0},
    "GetExtraStoryData": {"retcode": 0},
    "GetLoginActivity": {"retcode": 0},
    "GetClearStageActivity": {"retcode": 0},
    "GetStageDropLimitActivity": {"retcode": 0},
}


def response(name, request, account=None, ctx=None):
    simple = SIMPLE_LOBBY_ACKS.get(name)
    if simple is not None:
        return simple.copy()
    if name == "FinishGuideReport":
        return account.finish_guides(request, ctx) if account is not None else {"retcode": 1}
    state = account.data if account is not None else INITIAL_STATE
    if name in ('GetMinuteStage', 'GetMinuteTimes'):
        from modules24 import minute_training
        if not ctx or not ctx.get('minute'):
            return {'retcode': 1}
        if name == 'GetMinuteStage':
            return minute_training.stage_data(state, ctx['minute'])
        return minute_training.times_data(state, ctx)
    if name == 'GetStageActDifficulty':
        from modules24.battle_stage import stage_act_difficulty_snapshot
        provider = (ctx or {}).get('stage_config')
        catalog = getattr(provider, 'chapter_catalog', None)
        return {'retcode': 0, 'act_difficulty_list': stage_act_difficulty_snapshot(state, catalog)}
    if name == "GetWorldMapSchedule":
        # Keep SEA 2.4 classic Attack card carousel instead of unfinished internal v2.5 star-map preview.
        return {"retcode": 0, "world_map_list": []}
    if name == "GetDormData":
        from modules24.dormitory24 import dorm_data
        return dorm_data(state, request, (ctx or {}).get("growth_catalog"), ctx)
    if name == "GetHasGotFurnitureIdList":
        from modules24.dormitory24 import furniture_history
        return furniture_history(state)
    if name == "GetBulletin":
        from modules24.bulletin24 import response as bulletin_response
        return bulletin_response(request, (ctx or {}).get("bulletin_image_paths"))
    if name == "GetNewbie":
        # Adopt the 1.9 activation rule for this local, initially level-80 account.
        if state["main"]["level"] > 15:
            return {"retcode": 0, "login_days": 0}
        logging.warning("OPEN missing active newbie event state")
        return {"retcode": 1}
    if name == "PlayerLogin":
        first_login = state["is_first_login"]
        return {"retcode": 0, "is_first_login": first_login,
                "cg_type": CG_START if first_login else CG_NONE}
    if name == "SyncTime":
        return {"retcode": 0, "cur_time": business_clock24.timestamp(ctx), "seq": request.get("seq", 0)}
    if name == "EnterWorldChatroom":
        # SEA initialization requests room 0. This server has one local room.
        if request.get("chatroom_id", 0) not in (0, 1):
            logging.warning("OPEN world chatroom outside local room: %d", request["chatroom_id"])
            return {"retcode": 1}
        return {"retcode": 0, "chatroom_id": 1}
    if name == "GetGachaDisplay":
        # No configured local pools or draw service. Preserve the query scope.
        result = {"retcode": 0, "is_all": request.get("is_all", False)}
        if "type" in request:
            result["type"] = request["type"]
        return result
    selector = {"GetAvatarRollData": "avatar_id_list", "GetMedalData": "medal_id_list"}.get(name)
    if selector:
        ids = request.get(selector, [])
        return {"retcode": 0, "is_all": not ids or ids == [0]}
    if name == "GetGrandKey":
        from modules24.island24 import get_grand_key_snapshot
        ids = request.get("key_id_list", [])
        return get_grand_key_snapshot(state, None if (not ids or ids == [0]) else ids)
    if name == "GetProductList":
        from modules24.recharge24 import product_list_snapshot
        return product_list_snapshot()
    if name == "GetVipRewardData":
        from modules24.recharge24 import vip_reward_snapshot
        return vip_reward_snapshot(state)
    if name == "GetIslandStorySweepInfo":
        from modules24.island24 import get_story_sweep_snapshot
        return get_story_sweep_snapshot(state, ctx)
    if name == "GetIslandVenture":
        from modules24.island24 import get_island_venture_snapshot
        return get_island_venture_snapshot(state, ctx)
    if name == "SwitchExtraStoryLockedAvatarBindEquip":
        return {"retcode": 0, "mode": request.get("mode", 0)}
    if name in ("GetMasterPupilMainData", "GetMasterPupilApply"):
        return {"retcode": 0, **{key: request[key] for key in ("type",) if key in request}}
    if name == "GetShopList":
        return {"retcode": 0, "is_shopping_mall": request.get("is_shopping_mall", False)}
    if name == "GetMasterPupilData":
        return {"retcode": 0, **{key: request[key] for key in ("type", "is_login") if key in request}}
    if name == "GetMpData":
        data_type = request.get("data_type", 0)
        if data_type != 0:
            logging.warning("OPEN GetMpData data_type=%d outside SEA login initialization", data_type)
            return {"retcode": 1}
        # SEA checks selector 0 at login. INIT_DATA is the native operation value 0.
        return {"retcode": 0, "data_type": 0, "op_type": 0}
    if name == "GetHasGotItemIdList":
        # The persisted SEA fixture has no separate acquisition history.
        ids = {row["id"] for field in ("weapon_list", "stigmata_list", "material_list")
               for row in state[field]}
        return {"retcode": 0, "item_id_list": sorted(ids)}
    if name == "GetFinishGuideData":
        from modules24.guide24 import client_finished_guides
        return {"retcode": 0, "guide_id_list": client_finished_guides(state)}
    if name == "GetIsland":
        from modules24.island24 import get_island_snapshot
        candidate = dict(state, cabin_list=deepcopy(state['cabin_list']))
        result = get_island_snapshot(candidate, ctx)
        if candidate['cabin_list'] != state['cabin_list'] and account is not None:
            if getattr(account, 'path', None) is not None:
                account._validate(candidate)
                account._save(candidate)
            state['cabin_list'] = candidate['cabin_list']
        return result
    if name == "GetCollectCabin":
        from modules24.island24 import get_collect_cabin_snapshot
        return get_collect_cabin_snapshot(state, ctx)
    if name == "GetStageDropDisplay":
        from modules24.battle_lab24 import stage_id as training_stage_id
        training = training_stage_id(ctx or {})
        records = TEMPLATE["stage_display"]
        ids = request.get("stage_id_list") or list(map(int, records))
        stages = []
        for stage_id in ids:
            if stage_id == training:
                row = {'drop_item_id_list': [], 'first_drop_item_data_list': []}
            elif str(stage_id) not in records:
                provider = (ctx or {}).get('stage_config')
                config = provider(stage_id) if callable(provider) else None
                if config is None or 'displayDropList' not in config:
                    raise ValueError(f"unverified stage display {stage_id}")
                row = {'drop_item_id_list': config['displayDropList'],
                       'first_drop_item_data_list': [{'id': ident, 'level': level, 'num': count}
                                                     for ident, level, count in config['firstDisplayDropList']]}
            else:
                row = records[str(stage_id)]
            rewards = [encode("RewardItemData", item) for item in row["first_drop_item_data_list"]]
            stages.append(encode("StageDropDisplayInfo", {**row, "stage_id": stage_id,
                                                         "first_drop_item_data_list": rewards}))
        return {"retcode": 0, "stage_drop_list": stages}
    if name == "GetMainData":
        candidate = dict(state, main=dict(state['main']))
        if 'dormitory' in state:
            candidate['dormitory'] = dict(state['dormitory'])
        left = business_clock24.recover_stamina(candidate, ctx)
        if account is not None and candidate != state:
            if getattr(account, 'path', None) is not None:
                account._save(candidate)
            state['main'].update(candidate['main'])
            for key in ('stamina_next_at','dorm_overflow_at','dormitory'):
                if key in candidate:
                    state[key] = candidate[key]
                else:
                    state.pop(key, None)
        main = dict(candidate["main"])
        if left is not None:
            main['stamina_recover_left_time'] = left
            main['stamina_recover_config_time'] = main.get('stamina_recover_config_time') or 360
        sp_limit = int(main.get("skill_point_limit", 50))
        if int(main.get("skill_point", 0)) < sp_limit and int(main.get("skill_point_recover_left_time", 0)) == 0:
            main["skill_point"] = sp_limit
            state["main"]["skill_point"] = sp_limit
        types = set(request.get("type_list") or [])
        # SEA polls STAMINA (7) when the timer expires. A full main snapshot
        # also makes the storage page tear down and rebuild its equipment grid.
        if types and types <= {7, 8, 9, 10, 11, 12, 13}:
            result = {"retcode": 0, "is_all": False}
            if types & {7, 8, 9}:
                result.update(stamina=main['stamina'],
                              stamina_recover_left_time=main.get('stamina_recover_left_time', 0),
                              stamina_recover_config_time=main.get('stamina_recover_config_time', 360))
            if types & {10, 11, 12, 13}:
                result.update(skill_point=main.get('skill_point', sp_limit),
                              skill_point_recover_left_time=main.get('skill_point_recover_left_time', 0),
                              skill_point_recover_config_time=main.get('skill_point_recover_config_time', 360),
                              skill_point_limit=sp_limit)
            return result
        return {"retcode": 0, **main, "is_all": True}
    if name == "GetPlayerCard":
        from modules24.economy_gacha import _u, _bytes
        messages = ('版本基于崩坏3 V2.4 东南亚服版本', '由Hssssssssi逆向适配', '禁止倒卖！版权归米哈游所有')
        rows = []
        for index, message in enumerate(messages, 1):
            encoded = message.encode('utf-8')
            item = _u(1, 1) + _bytes(2, encoded)
            content = _bytes(1, item)
            chat = (_u(1, 10001) + _bytes(2, '爱酱'.encode('utf-8')) +
                    _u(3, 1699999999 + index) + _bytes(4, encoded) + _u(5, 101) + _bytes(7, content))
            rows.append(_u(1, index) + _bytes(2, chat))
        msg_data = _u(1, 3) + _u(2, 0) + b''.join(_bytes(3, row) for row in rows)
        return {"retcode": 0, "type": request.get("type", 0),
                **state["card"], "msg_data": msg_data}
    if name == "GetAvatarTeamData":
        team = {"stage_type": 1, "avatar_id_list": [state["main"]["assistant_avatar_id"]]}
        return {"retcode": 0, "avatar_team_list": [encode("AvatarTeam", team)]}
    if name == "GetOpenworld":
        return {"retcode": 0, "data_type": request.get("data_type", 0), "cycle": 0}
    if name == "GetConfig":
        from modules24.avatar_equip import PROMOTE_MAX_TIMES
        from modules24.sakura24 import JUDGE_WEIGHTS
        return {"retcode": 0, "server_cur_time": business_clock24.timestamp(ctx),
                **AVATAR_COMBAT_CONFIG, **TEMPLATE["config"],
                **{f"openworld_judge_para_type{i}":v for i,v in enumerate(JUDGE_WEIGHTS,1)},
                "stigmata_promote_max_times": PROMOTE_MAX_TIMES,
                "island_event_refresh_interval": 3600,
                "week_day_activity_coin_item_id": 7034,
                "stigmata_title_exp_material_list": [8301,8302,8303,8304],
                "day_time_offset": business_clock24.DAY_TIME_OFFSET,
                "scoin_limit": business_clock24.SCOIN_LIMIT,
                "friends_point_limit": business_clock24.FRIENDS_POINT_LIMIT}
    result = {"retcode": 0}
    if name in COLLECTIONS:
        if name == 'GetStageData':
            result['finished_chapter_list'] = state.get('finished_chapter_list', [])
        # SEA RequestGetAllAvatarData, RequestGetAllLevelData and
        # RequestGetAllEquipmentData append zero to every relevant ID list.
        selectors = [selector for _, _, _, selector in COLLECTIONS[name] if selector]
        native_all = bool(selectors) and all(request.get(key) == [0] for key in selectors)
        result["is_all"] = native_all or not any(request.values())
        for field, message, key, selector in COLLECTIONS[name]:
            ids = request.get(selector, [])
            rows = state[field]
            if message == "Avatar":
                from modules24.avatar_equip import project_avatar
                rows = (project_avatar(state, row) for row in rows)
            elif message == "Stigmata":
                from modules24.avatar_equip import project_stigmata
                rows = (project_stigmata(state, row) for row in rows)
            result[field] = [encode(message, row) for row in rows
                             if result["is_all"] or row[key] in ids]
    else:
        raise ValueError(f"unsupported bridge request {name}")
    return result
