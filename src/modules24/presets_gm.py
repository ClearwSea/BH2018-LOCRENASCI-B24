"""Local account editing primitives, with atomic commit through AccountState.

Call only while the game service shares the same AccountState instance.
These functions intentionally do not claim a complete SEA 2.4 catalog.
"""
from copy import deepcopy

MODULE_NAME = "presets_gm"
HANDLED_CMDS = ()


def register(registry, helpers):
    pass


def replace_state(account, candidate):
    """Validate before changing memory or disk; caller supplies the complete save."""
    from server24 import INITIAL_STATE, normalize_account
    state = deepcopy(candidate)
    with account.lock:
        if not isinstance(state, dict) or type(state.get("schema")) is not int or state.get("schema") != 1:
            raise ValueError("invalid account schema")
        for key, value in INITIAL_STATE.items():
            if key != 'uid' and (key not in state or type(state[key]) is not type(value)):
                raise ValueError(f"invalid or missing account field: {key}")
        normalize_account(state)
        account._validate(state)
        if account.path is not None:
            account._save(state)
        account.data = state
    return deepcopy(state)


def snapshot(account):
    with account.lock:
        return deepcopy(account.data)


def apply_catalog(account, catalog):
    """Apply explicitly supplied SEA rows; do not infer unknown IDs or maxima.

    Each key is a full replacement list in server24's own save format. This is
    an editor operation, not the requested full-catalog preset.
    """
    allowed = {"avatar_list", "weapon_list", "stigmata_list", "material_list", "stage_list"}
    if not isinstance(catalog, dict) or not catalog or set(catalog) - allowed:
        raise ValueError("invalid catalog sections")
    with account.lock:
        state = deepcopy(account.data)
        for key, value in catalog.items():
            if not isinstance(value, list):
                raise ValueError(f"{key} must be a list")
            state[key] = deepcopy(value)
        account._validate(state)
        if account.path is not None:
            account._save(state)
        account.data = state
    return deepcopy(state)


def create_local_editor(account, port=0, catalog=None):
    """Create an explicitly started loopback HTTP editor bound to this account.

    GET /state returns the save; PUT /state replaces it. The caller owns the
    server lifecycle and must not expose or forward this local-only interface.
    """
    import json
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Editor(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def reply(self, status, value):
            data = json.dumps(value, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path != "/state":
                return self.reply(404, {"error": "not found"})
            self.reply(200, snapshot(account))

        def do_POST(self):
            if self.path not in ("/preset/full", "/preset/reset"):
                return self.reply(404, {"error": "not found"})
            if self.path == "/preset/full" and catalog is None:
                return self.reply(503, {"error": "native catalog not configured"})
            try:
                result = (apply_full_catalog_preset(account, catalog)
                          if self.path == "/preset/full" else reset_account_to_fresh(account))
            except (ValueError, TypeError, KeyError) as exc:
                return self.reply(400, {"error": str(exc)})
            except OSError:
                return self.reply(500, {"error": "save failed"})
            self.reply(200, {"applied": True, "avatars": len(result["avatar_list"])})

        def do_PUT(self):
            if self.path != "/state":
                return self.reply(404, {"error": "not found"})
            try:
                size = int(self.headers.get("Content-Length", "-1"))
                if size < 0 or size > 16 * 1024 * 1024:
                    raise ValueError("invalid content length")
                candidate = json.loads(self.rfile.read(size))
                result = replace_state(account, candidate)
            except (ValueError, TypeError, KeyError, UnicodeDecodeError) as exc:
                return self.reply(400, {"error": str(exc)})
            except OSError:
                return self.reply(500, {"error": "save failed"})
            self.reply(200, result)

    return ThreadingHTTPServer(("127.0.0.1", port), Editor)


def read_native_catalog(apk_path, names=None):
    """Read TSV assets from the same 2.4 donor APK used by build_local24.

    Uses standalone metadata_decoder24
    described in _hub/USAGE.md. This does not extract or write data tables.
    """
    import csv
    import io
    from zipfile import ZipFile
    from donor import PackageObjects, resources
    names = names or ("avatardata", "weapondata", "stigmatadata", "materialdata",
                      "stagedata_main", "stagedata_story", "stagedata_activity", "stagedata_mp",
                      "avatarsubskilldata", "dressdata", "playerleveldata", "avatarleveldata",
                      "affixtreenode", "affixlist", "tutorialdata", "stagetutorialdata", "cgdata")
    records = {r["path"]: r for r in resources.resource_map(apk_path)}
    catalog = {}
    with ZipFile(apk_path) as archive:
        objects = PackageObjects(archive)
        for name in names:
            record = records["data/_exceloutput/" + name]
            info, raw = objects.object(record)
            if info["class"] != 49:
                raise ValueError("unexpected table object: " + name)
            _, data = resources.text_asset(raw)
            if name == 'randomhappeningdata':
                # SEA includes bare CRs inside several city-event comments.
                data = data.replace(b'\r', b'')
            reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")), delimiter="\t")
            catalog[name] = list(reader)
    return catalog


def _available(row):
    def version(value, default):
        if not value:
            return default
        try:
            return tuple(int(x) for x in value.split("."))
        except ValueError as exc:
            raise ValueError("invalid table version: " + value) from exc
    regions = set(row.get("EffectRegionList", "all").lower().split(","))
    return (("all" in regions or "overseas" in regions or "en" in regions) and
            version(row.get("GameVersionBegin", ""), (0,)) <= (2, 4) <
            version(row.get("GameVersionEnd", ""), (999,)))


def build_full_catalog_preset(account, catalog):
    """Construct a 2.4-table-based collection; see report for skill limitations."""
    from server24 import normalize_account
    required = ("avatardata", "weapondata", "stigmatadata", "materialdata",
                "stagedata_main", "stagedata_story", "stagedata_activity", "stagedata_mp",
                "avatarsubskilldata", "dressdata", "playerleveldata")
    if any(not catalog.get(name) for name in required):
        raise ValueError("incomplete native catalog")
    state = snapshot(account)
    def number(row, key):
        value = int(row[key])
        if value < 0:
            raise ValueError("negative table field: " + key)
        return value
    def unique(rows, key):
        found = {}
        for row in rows:
            if not _available(row):
                continue
            identity = number(row, key)
            if not identity or identity in found:
                raise ValueError("invalid or duplicate table ID: " + key)
            found[identity] = row
        if not found:
            raise ValueError("empty usable table: " + key)
        return found
    levels = unique(catalog["playerleveldata"], "level")
    cap = levels[max(levels)]
    state["main"]["level"] = number(cap, "level")
    avatar_cap = number(cap, "avatarLevelLimit")
    state["main"]["stamina"] = number(cap, "stamina")
    avatars = unique(catalog["avatardata"], "avatarID")
    original_avatars = {r["avatar_id"]: r for r in state["avatar_list"]}
    state["avatar_list"] = []
    for aid in sorted(avatars):
        old = original_avatars.get(aid, {})
        row = {"avatar_id": aid, "star": 5, "level": avatar_cap, "exp": 0,
               "fragment": 0, "touch_goodfeel": old.get("touch_goodfeel", 0),
               "stage_goodfeel": old.get("stage_goodfeel", 0)}
        # Preserve equipped slots and cosmetics for already-owned characters.
        for key in ("weapon_unique_id", "stigmata_unique_id_1", "stigmata_unique_id_2",
                    "stigmata_unique_id_3", "dress_id", "dress_list"):
            if key in old:
                row[key] = deepcopy(old[key])
        state["avatar_list"].append(row)
    # Keep nested skills in a JSON-safe sidecar until the shared gateway converts
    # these rows to the native nested protobuf messages at response time.
    subskills = unique(catalog["avatarsubskilldata"], "avatarSubSkillId")
    dresses = unique(catalog["dressdata"], "dressID")
    state["avatar_skills"] = {}
    for avatar in state["avatar_list"]:
        aid = avatar["avatar_id"]
        skills = {int(x): [] for x in avatars[aid]["skillList"].split(",") if x and x != "0"}
        for sid, meta in subskills.items():
            parent = number(meta, "skillId")
            if parent in skills:
                skills[parent].append({"sub_skill_id": sid, "level": number(meta, "maxLv"), "is_mask": False})
        state["avatar_skills"][str(aid)] = [{"skill_id": skill, "sub_skill_list": rows}
                                             for skill, rows in sorted(skills.items()) if rows]
        avatar["dress_list"] = sorted(did for did, meta in dresses.items()
            if number(meta, "dressType") == 1 and str(aid) in meta["avatarIDList"].split(","))
        if avatar.get("dress_id", 0) not in avatar["dress_list"]:
            avatar["dress_id"] = 0
    uid = max([0] + [r["unique_id"] for key in ("weapon_list", "stigmata_list") for r in state[key]]) + 1
    for key, table in (("weapon_list", "weapondata"), ("stigmata_list", "stigmatadata")):
        rows = unique(catalog[table], "ID")
        present = {r["id"]: r for r in state[key]}
        for identity, meta in sorted(rows.items()):
            level = number(meta, "maxLv")
            if not level:
                continue
            if identity in present:
                present[identity]["level"] = level
                present[identity]["exp"] = 0
            else:
                state[key].append({"unique_id": uid, "id": identity, "level": level, "exp": 0})
                uid += 1
    weapons_by_id = {item["id"]: item["unique_id"] for item in state["weapon_list"]}
    used_weapons = {a["weapon_unique_id"] for a in state["avatar_list"] if a.get("weapon_unique_id")}
    for avatar in state["avatar_list"]:
        if not avatar.get("weapon_unique_id"):
            initial = number(avatars[avatar["avatar_id"]], "initialWeapon")
            if initial not in weapons_by_id:
                raise ValueError("missing initial weapon for avatar " + str(avatar["avatar_id"]))
            chosen = weapons_by_id[initial]
            if chosen in used_weapons:
                source = next(item for item in state["weapon_list"] if item["unique_id"] == chosen)
                item = {**source, "unique_id": uid}
                state["weapon_list"].append(item)
                chosen = uid
                uid += 1
            avatar["weapon_unique_id"] = chosen
            used_weapons.add(chosen)
    materials = unique(catalog["materialdata"], "ID")
    old_materials = {r["id"]: r for r in state["material_list"]}
    for identity, meta in materials.items():
        limit = number(meta, "quantityLimit")
        if limit:
            # Keep existing quantities and leave room for ordinary rewards.
            reserve = min(100, max(1, limit // 10))
            target = max(1, limit - reserve)
            old_materials[identity] = {"id": identity, "num": max(
                old_materials.get(identity, {}).get("num", 0), target)}
    state["material_list"] = list(old_materials.values())
    stages = {}
    for table in ("stagedata_main", "stagedata_activity", "stagedata_mp"):
        rows = unique(catalog[table], "levelId")
        if set(stages) & set(rows):
            raise ValueError("duplicate stage ID across native tables")
        stages.update(rows)
    old_stages = {r["id"]: r for r in state["stage_list"]}
    for identity, meta in stages.items():
        challenges = [x for x in meta.get("challengeList", "").split(",") if x and x != "0"]
        row = old_stages.setdefault(identity, {"id": identity, "enter_times": 0, "reset_times": 0})
        row.update(progress=number(meta, "maxProgress"), is_done=True,
                   challenge_index_list=list(range(len(challenges))))
    state["stage_list"] = list(old_stages.values())
    # The client's ChapterDataItem unlocks later chapters only when each
    # preceding native chapter ID appears in GetStageDataRsp tag 3.
    state['finished_chapter_list'] = sorted({int(row['chapterId']) for row in catalog['stagedata_main']
                                               if _available(row) and int(row['chapterId']) > 0})
    normalize_account(state)
    account._validate(state)
    return state






def apply_full_catalog_preset(account, catalog):
    """Build, validate and commit only if the account did not change meanwhile."""
    before = snapshot(account)
    candidate = build_full_catalog_preset(account, catalog)
    candidate['guide_id_list'] = sorted(set(candidate['guide_id_list']) | set(native_cg_ids(catalog)))
    with account.lock:
        if account.data != before:
            raise ValueError("account changed while building preset; retry")
        account._validate(candidate)
        if account.path is not None:
            _backup_save(account.path)
            account._save(candidate)
        account.data = candidate
    return deepcopy(candidate)


def _backup_save(path):
    """Preserve exact bytes in a unique adjacent file before replacing a save."""
    import os
    import time
    from pathlib import Path
    path = Path(path)
    if not path.exists():
        return None
    raw = path.read_bytes()
    while True:
        backup = path.with_name(path.name + ".backup-" + str(time.time_ns()))
        try:
            with backup.open("xb") as stream:
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            return backup
        except FileExistsError:
            continue


def reset_account_to_fresh(account):
    """Reset a live editor's shared account under its lock, backing up first."""
    from server24 import INITIAL_STATE, account_uid
    candidate = deepcopy(INITIAL_STATE)
    with account.lock:
        candidate['uid'] = account_uid(account.data)
        account._validate(candidate)
        if account.path is not None:
            _backup_save(account.path)
            account._save(candidate)
        account.data = candidate
    return deepcopy(candidate)


def read_json_catalog(catalog_dir):
    """Load raw native table rows from Android's bundled JSON snapshots."""
    import json
    from pathlib import Path
    names = ("avatardata", "weapondata", "stigmatadata", "materialdata",
             "stagedata_main", "stagedata_story", "stagedata_activity", "stagedata_mp",
             "avatarsubskilldata", "dressdata", "playerleveldata")
    source = Path(catalog_dir)
    combined = source if source.is_file() else source / "native-catalog.json"
    if combined.is_file():
        catalog = json.loads(combined.read_text(encoding="utf-8"))
        if not isinstance(catalog, dict):
            raise ValueError("invalid native catalog")
    else:
        catalog = {name: json.loads((source / (name + ".json")).read_text(encoding="utf-8"))
                   for name in names}
    if not combined.is_file():
        for name in ("avatarleveldata", "affixtreenode", "affixlist", "tutorialdata", "stagetutorialdata", "cgdata"):
            path = source / (name + ".json")
            if path.is_file():
                catalog[name] = json.loads(path.read_text(encoding="utf-8"))
    for name in names:
        rows = catalog.get(name)
        if not isinstance(rows, list) or not rows or any(not isinstance(row, dict) for row in rows):
            raise ValueError("invalid native catalog table: " + name)
    return catalog


def apply_full_preset_to_file(save_path, catalog_dir):
    """Replace an offline save with the native-table preset; stop the service first."""
    from server24 import AccountState
    catalog = read_json_catalog(catalog_dir)
    account = AccountState(save_path)
    return apply_full_catalog_preset(account, catalog)


def reset_save_to_fresh(save_path):
    """Replace an offline save with the initial account; stop the service first."""
    from server24 import AccountState
    account = AccountState(save_path)
    return reset_account_to_fresh(account)


def avatar_with_encoded_skills(state, avatar, encode_skill):
    """Return a wire-ready Avatar row using a caller-supplied SEA skill encoder.

    The gateway must supply a verified encoder for each nested skill. Never
    store encoded bytes in the JSON account. This does not modify state.
    """
    row = deepcopy(avatar)
    skills = state.get("avatar_skills", {}).get(str(avatar["avatar_id"]), [])
    if skills:
        encoded = [encode_skill(deepcopy(skill)) for skill in skills]
        if any(not isinstance(value, bytes) for value in encoded):
            raise ValueError("skill encoder must return bytes")
        row["skill_list"] = encoded
    return row


# Round 17 reconciled 2.4 terminal forms, see ROUND-17-RECON-19 section 6.
SUPERIOR_LOADOUTS = {101: (20541, 30037, 30090, 30213), 102: (20036, 30037, 30090, 30143), 103: (20040, 30563, 30567, 30143), 104: (20028, 30464, 30468, 30571), 111: (20573, 30476, 30480, 30484), 112: (20541, 30511, 30514, 30517), 201: (20241, 30738, 30102, 30213), 202: (20072, 30804, 30330, 30824), 203: (20068, 30021, 30074, 30127), 204: (20076, 30045, 30246, 30143), 211: (20429, 30738, 30102, 30746), 212: (20413, 30476, 30480, 30484), 213: (20577, 30774, 30258, 30782), 301: (20367, 30041, 30090, 30310), 302: (20367, 30053, 30376, 30370), 303: (20108, 30314, 30330, 30334), 304: (20367, 30395, 30330, 30403), 311: (20116, 30030, 30083, 30139), 312: (20513, 30656, 30330, 30664), 401: (20135, 30314, 30330, 30334), 402: (20490, 30690, 30330, 30213), 403: (20421, 30041, 30094, 30147), 404: (20156, 30326, 30098, 30250), 501: (20463, 30690, 30555, 30698), 502: (20467, 30632, 30390, 30391), 503: (20456, 30774, 30258, 30782), 504: (20482, 30750, 30754, 30758), 511: (20467, 30632, 30636, 30640), 601: (20654, 30774, 30778, 30782), 602: (20664, 31134, 31144, 31154), 603: (20794, 30954, 30102, 30974), 604: (20754, 30774, 30258, 30782)}


def native_guide_ids(catalog):
    """Return the available native guide ID union; reject malformed tables."""
    if not catalog.get('tutorialdata') or not catalog.get('stagetutorialdata'):
        raise ValueError('missing native guide tables')
    ids = set()
    for name, key in (('tutorialdata', 'id'), ('stagetutorialdata', 'tutorialId')):
        for row in catalog[name]:
            if _available(row):
                identity = int(row[key])
                if identity <= 0:
                    raise ValueError('invalid native guide id')
                ids.add(identity)
    return sorted(ids)


def client_compat_guide_ids(catalog):
    """Include client-reported guides whose source rows have regional filters."""
    # SEA reports the complete FinishOnEnd group of tutorial step 91032,
    # including the stage and mission shortcuts, even on the bridge path.
    identities = {1054, 1055, 1059, 9102, 9103, 9106, 9107}
    found = [row for row in catalog['tutorialdata'] if int(row['id']) in identities
             and _available({**row, 'EffectRegionList': 'all'})]
    if {int(row['id']) for row in found} != identities or len(found) != len(identities):
        raise ValueError('missing SEA client guide compatibility rows')
    # DormCG1 reports its CG id as a completed guide, despite having no
    # tutorialdata reward row. The runtime retains the None (no reward) entry.
    return sorted(identities | {40090})


def native_cg_ids(catalog):
    """Read the complete CG identity domain from the bundled 2.4 table."""
    rows = catalog.get('cgdata', [])
    identities = [int(row['CgID']) for row in rows]
    if len(identities) != 130 or len(set(identities)) != 130 or min(identities) != 40001:
        raise ValueError('missing or invalid SEA cgdata')
    return identities


def build_standard_preset(account, catalog, kind):
    """Build a fresh independent 2.4 template; never mutate the account."""
    from modules24.business_clock24 import SKILL_POINT_LIMIT
    from server24 import INITIAL_STATE, AccountState, account_uid, ensure_equipment_capacity
    if kind not in ('full_level', 'starter_first_login', 'starter'):
        raise ValueError('unknown preset')
    def table(name, key):
        rows = [r for r in catalog[name] if _available(r)]
        result = {int(r[key]): r for r in rows}
        if not rows or len(result) != len(rows):
            raise ValueError('empty or duplicate table: ' + name)
        return result
    levels = table('playerleveldata', 'level')
    avatars = table('avatardata', 'avatarID')
    base = deepcopy(INITIAL_STATE)
    with account.lock:
        base['uid'] = account_uid(account.data)
    base['main'].update(nickname='本地测试舰长', self_desc='', assistant_avatar_id=101,
                        level=1, exp=0, stamina=int(levels[1]['stamina']),
                        scoin=0, hcoin=0, pay_hcoin=0, free_hcoin=0, mcoin=0,
                        friends_point=0, skill_point=SKILL_POINT_LIMIT, skill_point_limit=SKILL_POINT_LIMIT,
                        equipment_size_limit=500)
    base['is_first_login'] = kind == 'starter_first_login'
    base['avatar_list'] = [dict(avatar_id=101, star=int(avatars[101]['unlockStar']), level=1,
        exp=0, fragment=0, weapon_unique_id=1, dress_list=[], dress_id=0)]
    base['weapon_list'] = [dict(unique_id=1, id=int(avatars[101]['initialWeapon']), level=1, exp=0)]
    base['stigmata_list'] = []
    base['guide_id_list'] = []
    base['material_list'] = []
    if kind != 'full_level':
        base['minute_training'] = {'entry_level': 1}
        AccountState._validate(base)
        return base
    temp = AccountState()
    temp.data = base
    state = build_full_catalog_preset(temp, catalog)
    if set(avatars) != set(SUPERIOR_LOADOUTS):
        raise ValueError('native avatar roster differs from verified 32')
    weapons = table('weapondata', 'ID')
    stigmata = table('stigmatadata', 'ID')
    avatar_levels = table('avatarleveldata', 'level')
    affix_trees = table('affixtreenode', 'id')
    affixes = table('affixlist', 'affixID')
    from modules24.avatar_equip import _draw_affixes
    growth = {'affixlist': affixes}
    uid = max([0] + [r['unique_id'] for key in ('weapon_list', 'stigmata_list') for r in state[key]]) + 1
    state['stigmata_affixes'] = {}
    for avatar in state['avatar_list']:
        aid = avatar['avatar_id']
        ids = SUPERIOR_LOADOUTS[aid]
        cost = 0
        for slot, identity in enumerate(ids):
            meta = (weapons if slot == 0 else stigmata)[identity]
            if slot == 0:
                if int(meta['baseType']) not in [int(x) for x in avatars[aid]['weaponBaseTypeList'].split(',') if x]:
                    raise ValueError('incompatible recommended weapon')
            elif int(meta['baseType']) != slot:
                raise ValueError('incompatible recommended stigmata')
            cost += int(meta['cost'])
            item = dict(unique_id=uid, id=identity, level=int(meta['maxLv']), exp=0)
            if slot:
                item['is_affix_identify'] = True
                if int(meta['canRefine']) == 1:
                    weights = [int(x) for x in meta['affixDefault'].split(',')]
                    if len(weights) != 3 or any(x < 0 for x in weights) or not sum(weights):
                        raise ValueError('invalid affix weights')
                    import secrets
                    pick = secrets.randbelow(sum(weights))
                    count = 0
                    for count, weight in enumerate(weights):
                        if pick < weight: break
                        pick -= weight
                    runes = _draw_affixes(growth, affix_trees[int(meta['affixTreeId'])], count)
                    state['stigmata_affixes'][str(uid)] = dict(slot_num=count, rune_list=runes, wait_select_rune_list=[], refine_value=0)
                state['stigmata_list'].append(item)
                avatar['stigmata_unique_id_%d' % slot] = uid
            else:
                state['weapon_list'].append(item)
                avatar['weapon_unique_id'] = uid
            uid += 1
        if cost > int(avatar_levels[avatar['level']]['cost']):
            raise ValueError('recommended loadout exceeds cost')
    cg_ids = native_cg_ids(catalog)
    state['guide_id_list'] = sorted(set(native_guide_ids(catalog)) | set(client_compat_guide_ids(catalog)) | set(cg_ids))
    # 1.9 experience template starts with no material stacks.
    state['material_list'] = []
    ensure_equipment_capacity(state)
    AccountState._validate(state)
    return state


def apply_standard_preset(account, catalog, kind, mission_context=None):
    before = snapshot(account)
    candidate = build_standard_preset(account, catalog, kind)
    if kind == 'full_level' and mission_context is not None:
        from modules24.native_missions import sync_completed_story_missions
        sync_completed_story_missions(candidate, mission_context)
    with account.lock:
        if account.data != before:
            raise ValueError('account changed while building preset; retry')
        account._validate(candidate)
        if account.path is not None:
            _backup_save(account.path)
            account._save(candidate)
        account.data = candidate
    return deepcopy(candidate)
