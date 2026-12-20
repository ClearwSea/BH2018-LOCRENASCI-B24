"""Build a SEA local-resources APK from the signed Dispatch base and v17 donor."""
import argparse
import copy
import shutil
import struct
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

import UnityPy
from build_baked24 import scripts
from build_sea24 import LIB, is_signature, sha, sign_apk, signing_inputs
from metadata import Elf
from donor import DonorDecoder, resources
from modules24.economy_gacha import SHOP_NAMES, SHOP_TEXT_KEYS
from modules24 import shop24
from pack24 import encode_string, digest
from packager24 import battle_lab_resources

DATA = "assets/bin/Data/"
MANAGER = DATA + "globalgamemanagers"
AGREEMENT_PATHS = ("data/agreement1", "data/agreement2")
ENDLESS_TEXT = {
    'Menu_Label_EndlessDynamicHardLevel': '核心温度：#1,000℃',
    'Menu_Desc_EndlessDynamicHardLevelIncrease': '深渊核心的温度上升到#1,000℃，敌人更加狂躁了！',
    'Menu_Desc_EndlessDynamicHardLevelDecrease': '深渊核心的温度下降到#1,000℃，敌人似乎冷静下来了。',
}
SHOP_DESCRIPTIONS = {
    '27211': '玩法道具兑换3枚灵魂需供奉灯笼×1、绯红勾玉×1、银辉矿×8。\n',
}


SHOP_TABLE = 'data/_exceloutput/shopgoodsdata'
SHOP_TYPED = '_exceloutputasset/shopgoodsdata'
RATE_TABLE = 'data/_exceloutput/shopgoodspricerate'
RATE_TYPED = '_exceloutputasset/shopgoodspricerate'
ENDLESS_ITEM_TABLE = 'data/_exceloutput/endlessitem'
ENDLESS_ITEM_TYPED = '_exceloutputasset/endlessitem'


def anonymous_targets(payload, record, decoder):
    """Native bomb selector treats 0/0 as no opponents. Mirror the 20-seat roster."""
    from packager24.battle_lab_resources import _text_asset
    file = serialized(bytes(payload))
    obj = file.objects[record['path_id']]
    raw = obj.get_raw_data()
    wanted = {71003,71008}
    if record['path'] == ENDLESS_ITEM_TABLE:
        name, content = resources.text_asset(raw)
        lines = content.splitlines(keepends=True)
        if lines[0].split(b'\t')[4:7] != [b'type', b'maxUseRange', b'minUseRange']:
            raise ValueError('unexpected EndlessItem columns')
        for i in range(1,len(lines)):
            fields = lines[i].split(b'\t')
            item = int(fields[0])
            if item in wanted:
                if fields[4:7] != [b'4',b'0',b'0']:
                    raise ValueError('unexpected anonymous bomb range')
                fields[5:7] = [b'19',b'19']
                lines[i] = b'\t'.join(fields)
                wanted.remove(item)
        if wanted or len(lines)!=18:
            raise ValueError('missing EndlessItem rows')
        return _text_asset(bytes(payload), obj.path_id, name, b''.join(lines))

    kind = 'MoleMole.EndlessToolMetaData'
    spans = []
    rows = decoder.rows(raw,kind,spans)
    data = bytearray(raw)
    for row,(start,end) in zip(rows,spans):
        if row['ID'] in wanted:
            prefix = struct.pack('<i',row['ID']) + encode_string(row['name'])
            prefix += struct.pack('<ii',row['rarity'],4)
            if not raw[start:end].startswith(prefix + bytes(8)):
                raise ValueError('unexpected typed bomb range')
            struct.pack_into('<ii',data,start+len(prefix),19,19)
            row.update(maxUseRange=19,minUseRange=19)
            wanted.remove(row['ID'])
    obj.set_raw_data(bytes(data))
    result = file.save()
    if wanted or len(rows)!=17 or decoder.rows(serialized(result).objects[obj.path_id].get_raw_data(),kind)!=rows:
        raise ValueError('EndlessItem readback mismatch')
    return result


def curated_shop_asset(payload, record, decoder):
    """Emit the same offers in both Unity loaders, retaining donor rows for old IDs."""
    from packager24.battle_lab_resources import _text_asset
    file = serialized(bytes(payload))
    obj = file.objects[record['path_id']]
    raw = obj.get_raw_data()
    offers = shop24.definitions()
    if record['path'] == SHOP_TABLE:
        name, content = resources.text_asset(raw)
        fields = content.splitlines()[0].decode('utf-8').split('\t')
        if not content.endswith(b'\n') or set(fields) != set(next(iter(offers.values()))) | {
                'GameVersionBegin', 'GameVersionEnd', 'EffectRegionList', 'Comment'}:
            raise ValueError('unexpected ShopGoodsData TSV')
        lines = []
        for row in offers.values():
            values = dict(row, GameVersionBegin='2.4', GameVersionEnd='', EffectRegionList='all', Comment='')
            lines.append('\t'.join(str(values[k]) for k in fields))
        return _text_asset(bytes(payload), obj.path_id, name, content + ('\n'.join(lines) + '\n').encode())

    row_type = 'MoleMole.ShopGoodsMetaData'
    spans = []
    rows = decoder.rows(raw, row_type, spans)
    fields = tuple(rows[0])
    fmt = struct.Struct('<20i')
    if (set(offers).intersection(row['ID'] for row in rows) or
            struct.unpack_from('<i', raw, spans[0][0]-4)[0] != len(rows) or
            any(fmt.pack(*row.values()) != raw[start:end] for row, (start, end) in zip(rows, spans))):
        raise ValueError('unexpected ShopGoodsData layout or ID collision')
    extra = [{key: row[key] for key in fields} for row in offers.values()]
    start, end = spans[0][0], spans[-1][1]
    data = (raw[:start-4] + struct.pack('<i', len(rows)+len(extra)) + raw[start:end] +
            b''.join(fmt.pack(*row.values()) for row in extra) + raw[end:])
    obj.set_raw_data(data)
    result = file.save()
    if decoder.rows(serialized(result).objects[obj.path_id].get_raw_data(), row_type) != rows + extra:
        raise ValueError('ShopGoodsData readback mismatch')
    return result


def stigmata_asset(payload, record, decoder):
    from packager24.stigmata_art import remap
    from packager24.battle_lab_resources import _text_asset
    file = serialized(bytes(payload))
    obj = file.objects[record['path_id']]
    raw = obj.get_raw_data()
    if record['path'].startswith('data/'):
        name, content = resources.text_asset(raw)
        lines = content.decode('utf-8').splitlines(keepends=True)
        keys = lines[0].strip().split('\t')
        rows = [dict(zip(keys, line.rstrip('\r\n').split('\t'))) for line in lines[1:] if line.strip()]
        remap(rows)
        by_id = {r['ID']:r for r in rows}
        for n, line in enumerate(lines[1:], 1):
            fields = line.split('\t')
            if not line.strip():
                continue
            row = by_id[fields[keys.index('ID')]]
            for key in ('iconPath','imagePath','smallIcon','tattooPath'):
                fields[keys.index(key)] = row[key]
            lines[n] = '\t'.join(fields)
        return _text_asset(bytes(payload), obj.path_id, name, ''.join(lines).encode('utf-8'))
    kind = 'MoleMole.StigmataMetaData'
    spans = []
    rows = decoder.rows(raw, kind, spans)
    updated = copy.deepcopy(rows)
    remap(updated)
    for row, new, (start, end) in zip(rows, updated, spans):
        if row == new:
            continue
        data = raw[start:end]
        for key in ('iconPath','imagePath','smallIcon','tattooPath'):
            old = encode_string(row[key])
            if data.count(old) != 1:
                raise ValueError('Unexpected stigmata field ' + key)
            data = data.replace(old, encode_string(new[key]))
        if len(data) != end-start:
            raise ValueError('Stigmata row length changed')
        raw = raw[:start] + data + raw[end:]
    obj.set_raw_data(raw)
    result = file.save()
    if decoder.rows(serialized(result).objects[obj.path_id].get_raw_data(), kind) != updated:
        raise ValueError('StigmataData readback mismatch')
    return result


def material_capacity_asset(payload, record, decoder):
    """Leave one unit of client preview space for unrelated full stacks.

    The SEA UI checks every stack before sending UseMaterial. The authoritative
    grant still checks the original donor limits on a disposable account copy.
    """
    from packager24.battle_lab_resources import _text_asset
    file = serialized(bytes(payload))
    obj = file.objects[record['path_id']]
    raw = obj.get_raw_data()
    if record['path'].startswith('data/'):
        name, content = resources.text_asset(raw)
        lines = content.decode('utf8').splitlines(keepends=True)
        index = lines[0].split('\t').index('quantityLimit')
        for i in range(1,len(lines)):
            fields = lines[i].split('\t')
            if len(fields)>index and fields[index].isdigit() and int(fields[index])>0:
                fields[index] = str(int(fields[index])+1)
                lines[i] = '\t'.join(fields)
        return _text_asset(bytes(payload),obj.path_id,name,''.join(lines).encode())
    kind = 'MoleMole.ItemMetaData'
    spans = []
    rows = decoder.rows(raw,kind,spans)
    fields = decoder.fields(decoder.names[kind])
    data = bytearray(raw)
    for row,(start,end) in zip(rows,spans):
        reader = resources.Reader(raw,start)
        for name,pointer in fields:
            offset = reader.pos
            value = decoder.value(reader,pointer)
            if name == 'quantityLimit':
                if reader.pos-offset != 4 or value<=0:
                    raise ValueError('unexpected MaterialData limit')
                row[name] = value+1
                struct.pack_into('<i',data,offset,row[name])
                break
    obj.set_raw_data(bytes(data))
    result = file.save()
    if decoder.rows(serialized(result).objects[obj.path_id].get_raw_data(),kind)!=rows:
        raise ValueError('MaterialData readback mismatch')
    return result


def weapon_icons_asset(payload, record, decoder):
    """Use shipping SEA sprites for the five weapons mapped to TestIcon."""
    from packager24.battle_lab_resources import _text_asset
    placeholder = 'SpriteOutput/MaterialIcons/TestIcon'
    def icon(model):
        key = model.rsplit('/', 1)[-1]
        # SEA 2.4 has only a tiny dummy for T15 and no M30 sprite.
        if key.startswith('Weapon_Cross_T15_195_'):
            return 'SpriteOutput/WeaponTypeIcons/CrossType'
        if key.startswith('Weapon_Katana_M30_107_'):
            return 'SpriteOutput/WeaponTypeIcons/SwordType'
        if key.startswith(('Weapon_Cannon_B28_194_', 'Weapon_Pistol_K27_199_', 'Weapon_Katana_M25_200_')):
            return 'SpriteOutput/WeaponIcons/' + key
        raise ValueError('unexpected placeholder weapon ' + key)

    file = serialized(bytes(payload))
    obj = file.objects[record['path_id']]
    raw = obj.get_raw_data()
    if record['path'].startswith('data/'):
        name, content = resources.text_asset(raw)
        lines = content.decode('utf-8').splitlines(keepends=True)
        keys = lines[0].split('\t')
        path, model = keys.index('iconPath'), keys.index('bodyMod')
        for i, line in enumerate(lines):
            if placeholder in line:
                fields = line.split('\t')
                if fields[path] == placeholder:
                    fields[path] = icon(fields[model])
                    lines[i] = '\t'.join(fields)
        return _text_asset(bytes(payload), obj.path_id, name, ''.join(lines).encode('utf-8'))
    kind = 'MoleMole.WeaponMetaData'
    spans = []
    rows = decoder.rows(raw, kind, spans)
    old = encode_string(placeholder)
    for row, (start, end) in reversed(list(zip(rows, spans))):
        if row['iconPath'] == placeholder:
            if raw.count(old, start, end) != 1:
                raise ValueError('unexpected WeaponData icon field')
            row['iconPath'] = icon(row['bodyMod'])
            raw = raw[:start] + raw[start:end].replace(old, encode_string(row['iconPath'])) + raw[end:]
    obj.set_raw_data(raw)
    result = file.save()
    if decoder.rows(serialized(result).objects[obj.path_id].get_raw_data(), kind) != rows:
        raise ValueError('WeaponData icon readback mismatch')
    return result


def shop_price_asset(payload, record, decoder):
    """Keep the original tiers and extend the fixed-price shelf through sold-out."""
    from packager24.battle_lab_resources import _text_asset
    file = serialized(bytes(payload))
    obj = file.objects[record['path_id']]
    raw = obj.get_raw_data()
    fields = ['BuyTimes'] + [f'PriceType{i}' for i in range(1, 11)]
    kind = 'MoleMole.ShopGoodsPriceRateMetaData'
    spans = []
    text = record['path'] == RATE_TABLE
    if text:
        name, content = resources.text_asset(raw)
        header, *lines = content.decode('utf-8').splitlines()
        if header.split('\t')[:11] != fields or not content.endswith(b'\n'):
            raise ValueError('unexpected ShopGoodsPriceRate columns')
        rows = [dict(zip(fields, map(int, line.split('\t')[:11]))) for line in lines]
    else:
        rows = decoder.rows(raw, kind, spans)
    if (len(rows) != 100 or any(row['BuyTimes'] != i or row['PriceType10'] != 100
                                for i, row in enumerate(rows, 1))):
        raise ValueError('unexpected fixed-price shop tiers')
    # Only rate 10 is used by the new long shelves. Preserve the other
    # columns at the last donor tier without altering any existing rate.
    extra = range(len(rows) + 1, shop24.PRICE_ROWS + 1)
    if text:
        tail = lines[-1].split('\t', 1)[1]
        suffix = ''.join(f'{i}\t{tail}\n' for i in extra).encode('utf-8')
        return _text_asset(bytes(payload), obj.path_id, name, content + suffix)
    first, end = spans[0][0], spans[-1][1]
    fmt = struct.Struct('<11i')
    if (list(rows[0]) != fields or struct.unpack_from('<i', raw, first-4)[0] != len(rows)
            or any(fmt.pack(*row.values()) != raw[a:b] for row, (a, b) in zip(rows, spans))):
        raise ValueError('unexpected ShopGoodsPriceRate layout')
    tail = raw[spans[-1][0]+4:end]
    data = (raw[:first-4] + struct.pack('<i', shop24.PRICE_ROWS) + raw[first:end]
            + b''.join(struct.pack('<i', i) + tail for i in extra) + raw[end:])
    obj.set_raw_data(data)
    result = file.save()
    check = decoder.rows(serialized(result).objects[obj.path_id].get_raw_data(), kind)
    if check != rows + [dict(rows[-1], BuyTimes=i) for i in extra]:
        raise ValueError('ShopGoodsPriceRate readback mismatch')
    return result


def rewrite_endless_text(raw, start, count):
    reader = resources.Reader(raw, start)
    pieces, found = [], set()
    labels = {
        # SEA passes only the amount to this shared confirmation.
        'Menu_Desc_GachaUseHcoinConfirm': '是否消耗 <color=#FFD700FF>#1</color> 水晶进行补给？',
        'Menu_NewPlayerTraining_Info1': '挑战次数每隔8小时恢复1次，最多保留3次。',
        'Tutorial_10201': '点击「出击」，选择「主线」，前往 1-2 体验圣痕的力量吧！',
    }
    for _ in range(count):
        entry = reader.pos
        key = reader.string()
        value_start = reader.pos
        value = reader.string()
        if key in labels:
            pieces.append(raw[entry:value_start] + encode_string(labels.pop(key)))
            continue
        if key in SHOP_DESCRIPTIONS:
            pieces.append(raw[entry:value_start] + encode_string(SHOP_DESCRIPTIONS[key] + value))
            continue
        if key not in ENDLESS_TEXT:
            pieces.append(raw[entry:reader.pos])
            continue
        if key in found:
            raise ValueError('duplicate endless temperature text')
        length, = struct.unpack_from('<i', raw, value_start)
        original = raw[value_start+4:value_start+4+length]
        if original != ENDLESS_TEXT[key].encode('utf-8'):
            raise ValueError('unexpected endless temperature text preimage')
        pieces.append(raw[entry:reader.pos])
        found.add(key)
    if found != set(ENDLESS_TEXT) or labels:
        raise ValueError('missing endless temperature, supply or training text')
    return b''.join(pieces), reader.pos


def serialized(raw):
    file, = UnityPy.load(raw).files.values()
    return file


def relocate(raw, path_id, old, new):
    info = resources.serialized(raw)
    obj, = info["objects"].values()
    if (list(info["objects"]) != [path_id] or obj["class"] != 114 or
            info["externals"] != ["globalgamemanagers.assets"] or obj["script_index"] != 0):
        raise ValueError("Unexpected donor object layout")
    slot = obj["offset"] + 16
    ref = struct.unpack_from("<iq", raw, slot)
    if ref[0] != 1 or info["scripts"] != [ref]:
        raise ValueError("Unexpected MonoScript reference")
    pid, = [key for key, name in new.items() if name == old[ref[1]]]
    entry = (info["scripts_at"] + 8 + 3) & ~3
    if struct.unpack_from("<q", raw, entry)[0] != ref[1]:
        raise ValueError("Script table offset mismatch")
    payload = bytearray(raw)
    for at in (slot + 4, entry):
        struct.pack_into("<q", payload, at, pid)
    return payload


def localized_textmap(src, sea, record, old, new, language, *, practice=False):
    source = src.read(DATA + record["file"])
    if digest(source[4096:]) != "f9102453381d5ab0f4d711c0deb850637485edc19660ecd788a74afb7e79e337":
        raise ValueError("Unexpected client24 TextMap payload")
    file = serialized(bytes(relocate(source, record["path_id"], old, new)))
    obj = file.objects[record["path_id"]]
    script_file = serialized(sea.read(DATA + "globalgamemanagers.assets"))
    name = "TextMap_" + language
    path = "_ExcelOutputAsset/" + name
    target_pid, = [pid for pid, script in new.items()
                   if script == (name + "Asset", "MoleMole", "Assembly-CSharp.dll")]
    properties = script_file.objects[target_pid].read_typetree()["m_PropertiesHash"]
    typ = obj.serialized_type
    if typ.old_type_hash != bytes(properties[f"bytes[{i}]"] for i in range(16)):
        raise ValueError("SEA Chinese TextMap serialization hash mismatch")
    raw = obj.get_raw_data()
    reader = resources.Reader(raw, 28)
    if reader.string() != "TextMap":
        raise ValueError("Invalid donor table name")
    count = reader.read("i")
    if count != 63024:
        raise ValueError("Incomplete Chinese TextMap")
    entries_start = reader.pos
    donor_keys = set()
    for _ in range(count):
        donor_keys.add(reader.string())
        reader.string()
    end = reader.pos
    entries, checked_end = rewrite_endless_text(raw, entries_start, count)
    if checked_end != end:
        raise ValueError('TextMap entry boundary mismatch')
    if reader.string() != "_ExcelOutputAsset/TextMap" or reader.pos != len(raw):
        raise ValueError("Invalid TextMap assetPath")
    header = bytearray(raw[:28])
    struct.pack_into("<q", header, 20, target_pid)
    labels = {key: SHOP_NAMES[identity] for identity, key in SHOP_TEXT_KEYS.items()}
    labels.update({
        "Err_UseEndlessItemRsp_TARGET_ERROR": "当前目标不可用。和平模式下不能使用干扰道具。",
        "Menu_MihoyoFBLoginBtn": "一键离线登录",
        "Menu_GoogleAccountLogin": "一键离线登录",
        "Menu_GameCenterAccountLogin": "一键离线登录",
        "Menu_MihoyoAccountLogin": "离线登录",
        "Menu_MihoyoAccountLogin_2": "离线登录",
        "Menu_MihoyoAccountRegister": "离线登录",
        "Menu_MihoyoChangeUser": "切换账号",
        "Menu_MihoyoTryUser": "游客登录",
        "Menu_Title_Unbind": "解绑",
        "LoginOrRegister_LoginBtnText": "离线登录",
        "LoginOrRegister_RegisterBtnText": "离线登录",
    })
    if practice:
        for ordinal, stage in enumerate((2, 4, 6), 1):
            for kind in ('Name', 'Display'):
                labels[f'TrainingMission{kind}_Mei_C3_{ordinal:02}'] = f'完成影舞冲击训练关卡{stage}'
        for ordinal in range(1, 35):
            graduation = ordinal == 34
            labels[f'MinuteChallengeMissionName_{ordinal:02}'] = (
                '萌新集训毕业' if graduation else f'萌新集训第{ordinal}关')
            labels[f'MinuteChallengeMissionDisplay_{ordinal:02}'] = (
                '完成全部萌新集训关卡，领取毕业奖励' if graduation else f'完成萌新集训第{ordinal}关')
        native_labels = battle_lab_resources.localized_labels(language)
        if labels.keys() & native_labels.keys():
            raise ValueError('duplicate local TextMap key')
        labels.update(native_labels)
    if donor_keys.intersection(labels):
        raise ValueError("Local TextMap key collision")
    encoded_labels = b"".join(encode_string(key) + encode_string(value) for key, value in labels.items())
    body = (bytes(header) + encode_string(name) + struct.pack("<i", count + len(labels))
            + entries + encoded_labels + encode_string(path))
    obj.set_raw_data(body)
    file.script_types[typ.script_type_index].local_identifier_in_file = target_pid
    # Local type identifier for this newly authored file. Runtime binding uses the SEA PPtr.
    typ.script_id = uuid.uuid5(uuid.NAMESPACE_URL, f"local24/MoleMole.{name}Asset").bytes
    payload = file.save()
    check = resources.serialized(payload)
    if check["scripts"] != [(1, target_pid)] or serialized(payload).objects[obj.path_id].get_raw_data() != body:
        raise ValueError("Chinese TextMap readback mismatch")
    return path.lower(), payload


def apply_dispatch_flag(raw):
    elf = Elf(raw)
    native = bytearray(raw)
    # An absent override normally retains the enabled SEA default. Apply zero
    # for this case. Supplied data/resource overrides still read +0x26/+0x27.
    for va, before, after in (
        # Local build: take the original PlayNewVersionPV=false branch to NormalLogin.
        (0x1e045c0, "0b00001a", "0b0000ea"),
        (0x1371198, "1400000a", "0060a003"),  # beq skip -> moveq r6, #0
        (0x13711a0, "2660d1e5", "2660d115"),  # ldrb -> ldrbne
        (0x13711f8, "1100000a", "0060a003"),  # moveq r6, #0
        (0x1371200, "2760d1e5", "2760d115"),  # ldrbne r6, [r1, #0x27]
    ):
        offset = elf.offset(va, 4, executable=True)
        if native[offset:offset + 4] != bytes.fromhex(before):
            raise ValueError(f"SEA dispatch preimage mismatch at {va:#x}")
        native[offset:offset + 4] = bytes.fromhex(after)
    return native


def build(base, donor, output, *, practice=False, stigmata_art=False):
    # Whole-APK hash is reference-only; ELF & ResourceManager preimages are verified
    original = resources.resource_map(base)
    existing = {r["path"]: r for r in original}
    candidates = [r for r in resources.resource_map(donor)
                if r["path"].startswith(("_baked/", "_exceloutputasset/", "data/", "lua/"))]
    paths = {r["path"] for r in candidates}
    if (len(paths) != len(candidates) or
            sum(p.startswith(("_baked/", "_exceloutputasset/")) for p in paths) != 441 or
            sum(p.startswith("data/") for p in paths) != 554 or
            sum(p.startswith("data/_exceloutput/") for p in paths) != 525 or
            sum(p.startswith("lua/") for p in paths) != 2349):
        raise ValueError("Incomplete donor catalog")
    selected = [r for r in candidates if r["path"] not in existing]
    expected = {}
    with ZipFile(base) as sea, ZipFile(donor) as src, ZipFile(output, "x", ZIP_DEFLATED) as out:
        old, new = scripts(src), scripts(sea)
        manager = serialized(sea.read(MANAGER))
        donor_manager = serialized(src.read(MANAGER))
        index, = [obj for obj in manager.objects.values() if obj.class_id == 147]
        raw = index.get_raw_data()
        count, = struct.unpack_from("<I", raw)
        end = 4 + sum(len(encode_string(r["path"])) + 12 for r in original)
        if count != len(original) or end > len(raw):
            raise ValueError("Unexpected ResourceManager layout")
        entries = bytearray(raw[4:end])
        by_path = {r["path"]: r for r in candidates}
        if practice:
            practice_decoder = DonorDecoder(src)
            if not {ENDLESS_ITEM_TABLE, ENDLESS_ITEM_TYPED} <= {r['path'] for r in selected}:
                raise ValueError('missing or shadowed EndlessItem')
            if not {SHOP_TABLE, SHOP_TYPED, RATE_TABLE, RATE_TYPED} <= {r['path'] for r in selected}:
                raise ValueError('missing or shadowed shop data')
            battle_lab_resources.verify_catalog(src, by_path, practice_decoder, patched=False)
            if existing.keys() & {battle_lab_resources.STAGE_PATH, battle_lab_resources.TYPED_STAGE_PATH,
                                  battle_lab_resources.LUA_PATH}:
                raise ValueError('practice client resource collides with base mapping')
        for path in paths.intersection(existing):
            member = DATA + existing[path]["file"]
            if member in sea.NameToInfo:
                expected[member] = digest(sea.read(member))
                continue
            record = by_path[path]
            payload = src.read(DATA + record["file"])
            layout = resources.serialized(payload)
            if (list(layout["objects"]) != [existing[path]["path_id"]] or
                    layout["objects"][existing[path]["path_id"]]["class"] != 49 or
                    layout["scripts"] or layout["externals"]):
                raise ValueError(f"Unsupported existing mapping: {path}")
            out.writestr(member, payload)
            expected[member] = digest(payload)
        agreements = {}
        for record in selected:
            member = DATA + record["file"]
            if member in sea.NameToInfo or member in expected:
                raise ValueError(f"File collision: {member}")
            payload = src.read(member)
            layout = resources.serialized(payload)
            obj, = layout["objects"].values()
            if obj["class"] == 114:
                payload = relocate(payload, record["path_id"], old, new)
            elif (obj["class"] != 49 or list(layout["objects"]) != [record["path_id"]]
                  or layout["externals"] or layout["scripts"]):
                raise ValueError(f"Unsupported asset layout: {member}")
            if practice and record['path'] in (SHOP_TYPED, SHOP_TABLE):
                payload = curated_shop_asset(payload, record, practice_decoder)
            if practice and record['path'] in (RATE_TABLE, RATE_TYPED):
                payload = shop_price_asset(payload, record, practice_decoder)
            if practice and record['path'] in ('_exceloutputasset/materialdata','data/_exceloutput/materialdata'):
                payload = material_capacity_asset(payload,record,practice_decoder)
            if practice and record['path'] in ('_exceloutputasset/weapondata', 'data/_exceloutput/weapondata'):
                payload = weapon_icons_asset(payload, record, practice_decoder)
            if stigmata_art and record['path'] in ('_exceloutputasset/stigmatadata', 'data/_exceloutput/stigmatadata'):
                payload = stigmata_asset(payload, record, practice_decoder)
            if practice and record['path'] in (ENDLESS_ITEM_TYPED, ENDLESS_ITEM_TABLE):
                payload = anonymous_targets(payload,record,practice_decoder)
            if practice and record['path'] == battle_lab_resources.STAGE_PATH:
                payload = battle_lab_resources.modified_stage(payload, record['path_id'])
            if practice and record['path'] == battle_lab_resources.TYPED_STAGE_PATH:
                payload = battle_lab_resources.modified_typed_stage(bytes(payload), record['path_id'], practice_decoder)
            out.writestr(member, payload)
            expected[member] = digest(payload)
            manager.externals.append(donor_manager.externals[record["file_id"] - 1])
            entries.extend(encode_string(record["path"]))
            pointer = struct.pack("<iq", len(manager.externals), record["path_id"])
            entries.extend(pointer)
            if record["path"] in AGREEMENT_PATHS:
                if obj["class"] != 49:
                    raise ValueError(f"Expected agreement TextAsset: {member}")
                agreements[record["path"]] = pointer
        # The language keys share the donor's unsuffixed agreement bodies.
        for source_path in AGREEMENT_PATHS:
            source = by_path[source_path]
            for language in ("cn", "en", "th", "vn"):
                path = f"{source_path}_{language}"
                if path in existing or path in by_path:
                    raise ValueError(f"Agreement mapping collision: {path}")
                entries.extend(encode_string(path) + agreements[source_path])
                selected.append(dict(path=path, file=source["file"], path_id=source["path_id"]))
        source = by_path["_exceloutputasset/textmap"]
        for language in ("cn", "en", "th", "vn"):
            path, payload = localized_textmap(src, sea, source, old, new, language, practice=practice)
            filename = digest(payload)[:32]
            member = DATA + filename
            if path in existing or path in by_path or member in expected or member in sea.NameToInfo:
                raise ValueError("Chinese TextMap mapping collision")
            out.writestr(member, payload)
            expected[member] = digest(payload)
            external = copy.copy(donor_manager.externals[source["file_id"] - 1])
            external.path = filename
            manager.externals.append(external)
            entries.extend(encode_string(path) + struct.pack("<iq", len(manager.externals), source["path_id"]))
            selected.append(dict(path=path, file=filename, path_id=source["path_id"]))
        if practice:
            source = by_path[battle_lab_resources.LUA_TEMPLATE]
            path_id = source['path_id']
            payload = battle_lab_resources.script_asset(src.read(DATA + source['file']), path_id)
            filename = digest(payload)[:32]
            member = DATA + filename
            if member in expected or member in sea.NameToInfo:
                raise ValueError('practice Lua member collision')
            out.writestr(member, payload)
            expected[member] = digest(payload)
            external = copy.copy(donor_manager.externals[source["file_id"] - 1])
            external.path = filename
            manager.externals.append(external)
            path = battle_lab_resources.LUA_PATH
            entries.extend(encode_string(path) + struct.pack('<iq', len(manager.externals), path_id))
            selected.append(dict(path=path, file=filename, path_id=path_id))
        index.set_raw_data(struct.pack("<I", count + len(selected)) + entries + raw[end:])
        for info in sea.infolist():
            if is_signature(info.filename):
                continue
            with out.open(copy.copy(info), "w") as target:
                if info.filename == MANAGER:
                    target.write(manager.save())
                elif info.filename == LIB:
                    target.write(apply_dispatch_flag(sea.read(LIB)))
                else:
                    with sea.open(info) as source:
                        shutil.copyfileobj(source, target, 1024 * 1024)
    catalog = resources.resource_map(output)
    keys = ("path", "file", "path_id")
    if (catalog[:count] != original or
            [[r[k] for k in keys] for r in catalog[count:]] != [[r[k] for k in keys] for r in selected]):
        raise ValueError("ResourceManager readback mismatch")
    with ZipFile(output) as apk:
        if apk.testzip() or any(digest(apk.read(name)) != checksum for name, checksum in expected.items()):
            raise ValueError("APK readback mismatch")
        if practice:
            battle_lab_resources.verify_catalog(apk, {r['path']: r for r in catalog}, practice_decoder, patched=True)
    print(len(selected), "local resource mappings verified", sha(output))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("base", "donor", "output"):
        parser.add_argument(name, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dev-sign", action="store_true")
    mode.add_argument("--sign", action="store_true", help="use the SEA build signing configuration")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("output already exists")
    with TemporaryDirectory(dir=args.output.parent) as tmp:
        stage = Path(tmp)
        unsigned = stage / "unsigned.apk"
        build(args.base, args.donor, unsigned)
        if args.sign or args.dev_sign:
            result = stage / "signed.apk"
            sign_apk(unsigned, stage / "aligned.apk", result, *signing_inputs(args.dev_sign), dev=args.dev_sign)
        else:
            result = unsigned
        result.rename(args.output)


