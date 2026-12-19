"""Clean, zero-hardcode BH2018 builder compatible with BH-LOCRENASCI-Builder."""
import copy
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED

from .media import build_media
from .signing import ensure_local_keystore, zipalign_and_sign
from .supplements import SupplementsBundle
from .stigmata_art import ART, BUNDLES
from .validation import APK, OBB, UI_ASSETS, hash_file, identify_donor, identify_sea, ui_hashes, verify_ui, verify_video

SRC_ROOT = Path(__file__).resolve().parents[1]
PACKAGE = Path(__file__).resolve().parent
PROBE = SRC_ROOT / "probe/android-server-probe"


def _cache_path(path):
    """Only Python's cache copy needs extended paths, not Gradle or the SDK."""
    if os.name != "nt":
        return path
    value = str(path.resolve())
    if value.startswith(("\\\\?\\", "\\\\.\\")):
        return value
    if value.startswith("\\\\"):
        return "\\\\?\\UNC\\" + value[2:]
    return "\\\\?\\" + value

# Reference hashes (1.9 parity: advisory only, never hard-blocking whole-APK builds)
SEA_REFERENCE_SHA = "1eb91352b4410aef96727b6b085f69d46f6a55de5d0e52cf15e0b1a4487f9ef8"
DONOR_REFERENCE_SHA = "41b0dfa3ed7ffb07cee808acab3691c7ada5f28361023b0c88f3b2aa2a2af042"
OBB_REFERENCE_SHA = "71c1efde4ff32c8ed6fdcd50186157ddee7a07fd57a81fb56f6cf2042399fef1"

LIB = "lib/armeabi-v7a/libil2cpp.so"
BANK = "assets/Audio/GeneratedSoundBanks/Android/Init.bnk"
PACK = "assets/Audio/GeneratedSoundBanks/Android/AUDIO_Default.pck"
ICON_SIZES = {
    f"res/drawable-{density}-v4/app_icon.png": size
    for density, size in (("ldpi", 36), ("mdpi", 48), ("hdpi", 72), ("xhdpi", 96), ("xxhdpi", 144), ("xxxhdpi", 192))
}

HEAD_POINTS_BY_LEVEL = {1: 300, 2: 500, 3: 1000, 4: 3000, 5: 0}
TOUCH_DATA_BIN = "assets/bin/Data/a29650d56488246a9b0ca5cbe8d89213"
TOUCH_LEVEL_BIN = "assets/bin/Data/a0844def40da24c5d9379aa74abe286e"
EXTRA_STORY_CHAPTER_BIN = "assets/bin/Data/fa9e7cdd35a8a4d5394523a0961957f1"
AVATAR_STAR_BIN = "assets/bin/Data/c4a3353f68dab4744babbb8935a7ab5c"
AVATAR_STAR_TSV = "assets/bin/Data/1d938672ce6278642a4a61a2a825c712"


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def icon_images(supplements_bundle: SupplementsBundle):
    from PIL import Image

    raw = supplements_bundle.read_bytes("images/launcher/app-icon.png")
    result = {}
    with Image.open(BytesIO(raw)) as source:
        source = source.convert("RGBA")
        for name, size in ICON_SIZES.items():
            image = source.resize((size, size), Image.Resampling.LANCZOS)
            buf = BytesIO()
            image.save(buf, format="PNG")
            result[name] = buf.getvalue()
    return result


ARM = "armeabi-v7a"
TARGETS = {ARM: "A32", "x86": "X86"}


def dispatch(sea: Path, out: Path, abi=ARM):
    if abi not in TARGETS:
        raise ValueError("Unsupported ABI: " + str(abi))
    if abi == "x86":
        # Keep the original x86 library intact until the runtime is frozen.
        from .x86_layout import ORIGINAL_SHA256
        from build_sea24 import is_signature
        with ZipFile(sea) as outer, outer.open(APK) as stream, ZipFile(stream) as src, ZipFile(out, "x") as dst:
            if sha_bytes(src.read("lib/x86/libil2cpp.so")) != ORIGINAL_SHA256:
                raise ValueError("Unexpected SEA 2.4 x86 input")
            for item in src.infolist():
                name = item.filename
                if item.is_dir() or is_signature(name) or (name.startswith("lib/") and not name.startswith("lib/x86/")):
                    continue
                with src.open(item) as f, dst.open(copy.copy(item), "w") as target:
                    shutil.copyfileobj(f, target, 1024 * 1024)
        return
    from build_sea24 import is_signature

    rule = json.loads((SRC_ROOT / "rules/dispatch-patch.json").read_text(encoding="utf-8"))
    off = rule["offset"]
    before = bytes.fromhex(rule["before_hex"])
    after = bytes.fromhex(rule["after_hex"])
    with ZipFile(sea) as outer, outer.open(APK) as stream, ZipFile(stream) as src, ZipFile(out, "x") as dst:
        elf = src.read(LIB)
        if sha_bytes(elf) != rule["original_elf_sha256"] or elf[off : off + len(before)] != before:
            raise ValueError("SEA 2.4 libil2cpp.so 指纹或 Dispatch 前像不匹配，请确认客户端为 SEA 2.4 ARMv7")
        elf = elf[:off] + after + elf[off + len(before) :]
        if sha_bytes(elf) != rule["patched_elf_sha256"]:
            raise ValueError("dispatch patch mismatch")
        for item in src.infolist():
            if item.is_dir() or is_signature(item.filename):
                continue
            with dst.open(copy.copy(item), "w") as target:
                if item.filename == LIB:
                    target.write(elf)
                else:
                    with src.open(item) as f:
                        shutil.copyfileobj(f, target, 1024 * 1024)


def feedback(raw: bytes) -> bytes:
    off = 0x1CDE594
    before = bytes.fromhex("f04f2de91cb08de224d04de20040a0e1")
    if sha_bytes(raw) != "1de666dc967fa95f3fd5962ac93febb425480be2ed8b5bcae5b0c59370723d50" or raw[off : off + 16] != before:
        raise ValueError("reconstructed ELF or feedback preimage mismatch")
    result = raw[:off] + bytes.fromhex("1eff2fe1") + raw[off + 4 :]
    if sha_bytes(result) != "8b9b8cb38c6e8208f0c96652e29044bdfb3f134264c6b35e15255a39a837ec0a":
        raise ValueError("feedback ELF mismatch")
    return result


def protect_card_messages(raw: bytes) -> bytes:
    offset = 0x196F4C4
    before = bytes.fromhex("f04f2de91cb08de224d04de20090a0e1")
    if raw[offset : offset + len(before)] != before:
        raise ValueError("player card delete callback preimage mismatch")
    return raw[:offset] + bytes.fromhex("1eff2fe1") + raw[offset + 4 :]


def keep_supply_card_counts(raw: bytes, abi: str) -> bytes:
    """Retain the SEA prefab's 1/10 labels for one/ten draws.

    SetupHcoinTab, SetupCustomTab and the two special tabs overwrite only
    Added/Num with literal 2/20. Leave cost, ticket and result setters alone.
    The two pairs in SpecialTab2 are alternate display branches.
    """
    if abi == ARM:
        sites = (0x1647B94, 0x1647CDC, 0x1653BD8, 0x1653D28, 0x164D9B8, 0x164DB04,
                 0x164EF54, 0x164F098, 0x164F650, 0x164F7A0)
        patterns = (bytes.fromhex('003090e5011092e7f47293e5f82293e5001091e537ff2fe1'),) * 2
        keep = bytes.fromhex('00f020e3')
    elif abi == 'x86':
        sites = (0x14C5E69, 0x14C5FD0, 0x14D1687, 0x14D17EA, 0x14CB5FC, 0x14CB75F,
                 0x14CCB5E, 0x14CCCC5, 0x14CD224, 0x14CD38E)
        patterns = tuple(bytes.fromhex('8d8b' + literal +
                       '8b098b108bb2f802000089742408894c2404890424ff92f4020000')
                         for literal in ('30d01100', 'b4c31100'))
        keep = b'\x90' * 6
    else:
        raise ValueError('unknown supply client ABI')
    result = bytearray(raw)
    for i, site in enumerate(sites):
        pattern = patterns[i % 2]
        end = site + len(keep)
        if raw[end-len(pattern):end] != pattern:
            raise ValueError(f'unexpected supply quantity label at {site:#x}')
        result[site:end] = keep
    return bytes(result)


def suppress_gacha_comment_dialog(raw: bytes) -> bytes:
    offset = 0x163CAEC
    before = bytes.fromhex("f0482de910b08de210d04de20040a0e1")
    if raw[offset : offset + len(before)] != before:
        raise ValueError("gacha ShowCommentPage preimage mismatch")
    return raw[:offset] + bytes.fromhex("1eff2fe1") + raw[offset + 4 :]


def patch_avatar_star_chibi_binary(raw: bytes) -> bytes:
    old = b"SpriteOutput/AvatarChibiIcons/503"
    new = b"SpriteOutput/AvatarChibiIcons/511"
    buf = bytearray(raw)
    idx = patched = 0
    while True:
        pos = buf.find(old, idx)
        if pos < 0:
            break
        prev = buf.rfind(b"SpriteOutput/AvatarIcon/", 0, pos)
        if prev >= 0 and buf[prev : prev + 28] == b"SpriteOutput/AvatarIcon/511\x00":
            buf[pos : pos + len(old)] = new
            patched += 1
        idx = pos + len(old)
    if patched != 6:
        raise ValueError(f"unexpected AvatarStarMetaData 511 chibi patch count: {patched}")
    return bytes(buf)


def patch_avatar_star_chibi_tsv(raw: bytes) -> bytes:
    old = b"SpriteOutput/AvatarChibiIcons/503"
    new = b"SpriteOutput/AvatarChibiIcons/511"
    parts = raw.splitlines(keepends=True)
    patched = 0
    for i, line in enumerate(parts):
        if line.startswith(b"511\t") and old in line:
            parts[i] = line.replace(old, new, 1)
            patched += 1
    if patched != 6:
        raise ValueError(f"unexpected avatarstardata TSV 511 chibi patch count: {patched}")
    result = b"".join(parts)
    if len(result) != len(raw):
        raise ValueError("avatarstardata TSV length changed unexpectedly")
    return result


def patch_extra_story_chapter_binary(raw: bytes) -> bytes:
    import struct

    old_entry = struct.pack("<I", 32) + b"event/Immediately/PicExtraStory9"
    new_entry = struct.pack("<I", 51) + b"SpriteOutput/ChapterCover/ExtraStory/PicExtraStory9\x00"
    count = raw.count(old_entry)
    if count != 2:
        raise ValueError(f"unexpected ExtraStoryChapterData PicExtraStory9 count: {count}")
    delta = (len(new_entry) - len(old_entry)) * count
    buf = bytearray(raw.replace(old_entry, new_entry))
    file_size = struct.unpack_from(">I", raw, 4)[0]
    obj_size = struct.unpack_from("<I", raw, 0x5C)[0]
    if file_size != len(raw) or obj_size + 0x1000 != len(raw):
        raise ValueError(f"unexpected ExtraStoryChapterData header sizes: file={file_size}, obj={obj_size}")
    struct.pack_into(">I", buf, 4, file_size + delta)
    struct.pack_into("<I", buf, 0x5C, obj_size + delta)
    return bytes(buf)


def patch_touch_data_binary(raw: bytes) -> bytes:
    import struct

    buf = bytearray(raw)
    pos = 0x1030
    patched = rows = 0
    while pos + 16 <= len(buf):
        tid, lvl, pt, blen = struct.unpack_from("<IIII", buf, pos)
        if tid < 10000 or tid > 999999 or lvl > 10 or blen > 20:
            break
        rows += 1
        new_pt = pt
        if lvl >= 5:
            new_pt = 0
        elif tid % 100 == 2 and lvl in HEAD_POINTS_BY_LEVEL:
            new_pt = HEAD_POINTS_BY_LEVEL[lvl]
        if new_pt != pt:
            struct.pack_into("<I", buf, pos + 8, new_pt)
            patched += 1
        pos += 16 + 4 * blen
    if rows != 270 or patched == 0:
        raise ValueError(f"unexpected TouchData binary layout: rows={rows}, patched={patched}")
    return bytes(buf)


def patch_touch_level_binary(raw: bytes) -> bytes:
    import struct

    buf = bytearray(raw)
    pos = 0x1034
    for i in range(5):
        lvl, exp, prop, rate, bg, gpm = struct.unpack_from("<IIffII", buf, pos + i * 24)
        if lvl != i + 1:
            raise ValueError(f"unexpected TouchLevelData row {i}: level={lvl}")
        struct.pack_into("<f", buf, pos + i * 24 + 12, 0.0)
    return bytes(buf)


def show_local_security(raw: bytes) -> bytes:
    site, target = 0x195FB20, 0x195FB4C
    before = bytes.fromhex("0c009de50010a0e3decb5beb000050e3")
    target_before = bytes.fromhex("08009de50110a0e30020a0e304c95beb0900a0e1411b00eb250000ea")
    if raw[site : site + len(before)] != before or raw[target : target + len(target_before)] != target_before:
        raise ValueError("account security branch preimage mismatch")
    return raw[:site] + bytes.fromhex("090000ea") + raw[site + 4 :]


def manifest_bytes(raw: bytes, legacy) -> bytes:
    import struct
    import apk_format as mod

    raw = legacy.manifest_bytes(raw)
    m = mod.Manifest(raw)
    chunks = []
    has_read = any(
        struct.unpack_from("<H", c)[0] == 0x102
        and m.text(mod.u32(c, 20)) == "uses-permission"
        and any(
            m.text(mod.u32(c, p + 4)) == "name"
            and c[p + 15] == 3
            and m.text(mod.u32(c, p + 16)) == "android.permission.READ_EXTERNAL_STORAGE"
            for p in m.attrs(c)
        )
        for c in m.chunks
    )
    launchers = 0
    for chunk in m.chunks:
        typ = struct.unpack_from("<H", chunk)[0]
        if typ == 0x102 and m.text(mod.u32(chunk, 20)) == "activity":
            attrs = [chunk[p : p + 20] for p in m.attrs(chunk)]
            if any(
                m.text(mod.u32(a, 4)) == "name"
                and a[15] == 3
                and m.text(mod.u32(a, 16)) == "local.bh3.server19probe.GmProbeLauncher"
                for a in attrs
            ):
                attrs = [a for a in attrs if m.text(mod.u32(a, 4)) != "configChanges"]
                attrs.append(m.attribute("configChanges", 0xDA0, 0x0101001F, 0x11))
                chunk = m.element("activity", attrs)[0]
                launchers += 1
        if not has_read and typ == 0x103 and m.text(mod.u32(chunk, 20)) == "manifest":
            chunks += m.element("uses-permission", [m.attribute("name", "android.permission.READ_EXTERNAL_STORAGE", 0x01010003)])
        chunks.append(chunk)
    if launchers != 1:
        raise ValueError("expected one GmProbeLauncher")
    m.chunks = chunks
    result = m.encode()
    mod.Manifest(result)
    return result


def stage_gal_asb(manifest: Path, zip_path: Path, supplements_bundle: SupplementsBundle):
    meta = json.loads(supplements_bundle.read_bytes("gal_asb/manifest.json").decode("utf-8"))
    files = meta.get("files", [])
    if len(files) != 16:
        raise ValueError(f"expected 16 gal_asb files in supplements, got {len(files)}")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    entries = list(data.get("entries", []))
    with ZipFile(zip_path, "x", ZIP_STORED) as z:
        for item in files:
            rel = item["sea_relpath"]
            raw = supplements_bundle.read_bytes("gal_asb/" + rel)
            if len(raw) != item["size"] or sha_bytes(raw) != item["sha256"]:
                raise ValueError("gal_asb verification failed: " + rel)
            dest_path = "external/StreamingAsb/android/" + rel
            z.writestr(dest_path, raw)
            entries.append({"path": dest_path, "size": item["size"], "sha256": item["sha256"], "pack": "main"})
    data["entries"] = entries
    manifest.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def host(stage: Path, temp: Path, manifest: Path, donor: Path, sea: Path, tools_dir: Path, supplements_bundle: SupplementsBundle, abi=ARM):
    android_root = tools_dir / "android"
    assets = temp / "assets"
    assets.mkdir()
    for name in UI_ASSETS:
        (assets / name).write_bytes(supplements_bundle.read_bytes("ui/" + name))
    from .peripheral import supplement

    supplement(stage, assets, donor, sea, supplements_bundle)
    expected = ui_hashes(assets)
    stage_gal_asb(manifest, temp / "client-resources.zip", supplements_bundle)
    if supplements_bundle.exists(ART + BUNDLES[0]):
        from .stigmata_art import stage_obb_art
        stage_obb_art(sea, supplements_bundle, assets, manifest)
    shutil.copyfile(manifest, assets / "client-resources.json")
    with ZipFile(assets / "client-resources.zip", "x"):
        pass
    with ZipFile(assets / "r15-runtime.zip", "x", ZIP_DEFLATED) as z:
        for path in sorted(stage.rglob("*")):
            if path.is_file():
                z.write(path, path.relative_to(stage).as_posix())
    project = temp / "probe"
    (project / "app/src").mkdir(parents=True)
    for name in ("build.gradle", "settings.gradle"):
        shutil.copyfile(PROBE / name, project / name)
    sdk_dir_str = (android_root / "sdk").resolve().as_posix()
    (project / "local.properties").write_text(f"sdk.dir={sdk_dir_str}\n", encoding="utf-8")
    shutil.copyfile(PROBE / "app/build.gradle", project / "app/build.gradle")
    shutil.copytree(PROBE / "app/src/r15", project / "app/src/r15", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    cache = temp / "gradle-home"
    cache.mkdir()
    gradle_caches = android_root / "gradle-user" / "caches"
    if not gradle_caches.is_dir():
        raise FileNotFoundError(f"离线工具包缺少 Gradle 缓存：{gradle_caches}")
    shutil.copytree(_cache_path(gradle_caches), _cache_path(cache / "caches"),
                    ignore=shutil.ignore_patterns("*.lock", "gc.properties"))
    env = os.environ.copy()
    env.update(
        JAVA_HOME=str(next((android_root / "jdk").iterdir())),
        ANDROID_HOME=str(android_root / "sdk"),
        ANDROID_USER_HOME=str(temp / "android-home"),
        GRADLE_USER_HOME=str(cache),
        PROBE24_BUILD_PYTHON=str(android_root / "python311/tools/python.exe"),
        R15_ASSETS=str(assets),
        TEMP=str(temp),
        TMP=str(temp),
    )
    subprocess.run(
        [str(android_root / "gradle/gradle-8.9/bin/gradle.bat"), "-p", str(project), "--offline", "--no-daemon", "--console=plain", "-Pserver19Abi=" + abi, "assembleDebug"],
        env=env,
        check=True,
    )
    apk = project / "app/build/outputs/apk/debug/app-debug.apk"
    verify_ui(apk, expected)
    return apk, expected


def patch_dispatch_port_9180(raw: bytes) -> bytes:
    """Switch the patched local dispatch URLs from port 8080 to cold port 9180 in-place."""
    rule = json.loads((SRC_ROOT / "rules" / "dispatch-patch.json").read_text(encoding="utf-8"))
    offset = int(rule["offset"])
    before = bytes.fromhex(rule["after_hex"])
    if raw[offset:offset + len(before)] != before:
        raise ValueError(f"dispatch port patch preimage mismatch at {offset:#x}")
    old_port, new_port = "8080".encode("utf-16le"), "9180".encode("utf-16le")
    if before.count(old_port) != 2:
        raise ValueError(f"unexpected dispatch port count: {before.count(old_port)}")
    after = before.replace(old_port, new_port)
    patched = bytearray(raw)
    patched[offset:offset + len(before)] = after
    return bytes(patched)


def patch_one_click_login(raw: bytes) -> bytes:
    """Route all three overseas login buttons directly to MiHoYoAccount::LoginTest."""
    from arm24 import Elf
    elf = Elf(raw)
    patched = bytearray(raw)
    for va, before_hex, after_hex in (
        (0x1c99f14, "812954ea", "bf2954ea"),
        (0x1c9a034, "842954ea", "772954ea"),
        (0x31a463c, "58bcedea", "bfaaedea"),
        (0x2d0f358, "49db82eb", "00f020e3"),
        (0x2d0f374, "42db82eb", "00f020e3"),
    ):
        offset = elf.offset(va, 4, executable=True)
        if patched[offset:offset + 4] != bytes.fromhex(before_hex):
            raise ValueError(f"one-click login preimage mismatch at {va:#x}")
        patched[offset:offset + 4] = bytes.fromhex(after_hex)
    return bytes(patched)


def merge(game: Path, host_apk: Path, sea: Path, shop: Path, output: Path, legacy, supplements_bundle: SupplementsBundle, abi=ARM):
    from .battle_lab_native import patch as patch_battle_lab
    from .private_png import patch_images
    from build_sea24 import is_signature
    from client_patches24 import build_damage_switch
    from sdk_offline24 import patch

    icons = icon_images(supplements_bundle)
    with ZipFile(game) as src, ZipFile(host_apk) as wrapper, ZipFile(sea) as outer, outer.open(OBB) as stream, ZipFile(stream) as obb, ZipFile(output, "x") as dst:
        # The original Added/Num Text components must contain 1 and 10.
        if sha_bytes(obb.read("assets/bin/Data/62b56609c4676814db0adf2f5c3b4247")) != (
                "cdb28057c78e2ea64049f67b1e44b6fdd72f9b7d86085dbd7c7ae9e10a1b571a"):
            raise ValueError("unexpected GachaMainPage prefab")
        if not set(icons).issubset(src.namelist()):
            raise ValueError("missing original APK icon entries")
        dex = [n for n in src.namelist() if re.fullmatch(r"classes\d*\.dex", n)]
        next_dex = max(int(re.search(r"\d+", n)[0]) if re.search(r"\d+", n) else 1 for n in dex) + 1
        names = set()
        for item in src.infolist():
            name = item.filename
            if item.is_dir() or is_signature(name):
                continue
            if name.startswith("lib/") and not name.startswith(f"lib/{abi}/"):
                continue
            if name in names:
                raise ValueError("duplicate game entry: " + name)
            with dst.open(copy.copy(item), "w") as out:
                if name in icons:
                    out.write(icons[name])
                elif name == "assets/bin/Data/settings.xml" and supplements_bundle.exists(ART + BUNDLES[0]):
                    from .stigmata_art import unity_settings
                    out.write(unity_settings(src.read(item), wrapper.read("assets/stigmata-2.bin")))
                elif name == "AndroidManifest.xml":
                    out.write(manifest_bytes(src.read(item), legacy))
                elif name == "classes.dex":
                    out.write(patch(src.read(item)))
                elif name == "lib/x86/libil2cpp.so":
                    from .x86_preview import patch as patch_x86
                    client, report = patch_x86(src.read(item), wrapper.read("assets/r15-runtime.zip"))
                    client = keep_supply_card_counts(client, abi)
                    report['before_supply_labels'] = report['merged']
                    report['merged'] = expected_client_sha = sha_bytes(client)
                    (output.parent / "x86-patches.json").write_text(json.dumps(report, indent=2), encoding="utf8")
                    out.write(client)
                elif name == LIB:
                    patch_input = build_damage_switch(feedback(src.read(item)))
                    client = show_local_security(
                        protect_card_messages(
                            suppress_gacha_comment_dialog(patch_images(patch_input, wrapper.read("assets/r15-runtime.zip")))
                        )
                    )
                    client = patch_battle_lab(client)
                    client = patch_one_click_login(patch_dispatch_port_9180(client))
                    client = keep_supply_card_counts(client, abi)
                    expected_client_sha = sha_bytes(client)
                    out.write(client)
                elif name == "assets/bin/Data/globalgamemanagers":
                    out.write((shop / "globalgamemanagers").read_bytes())
                elif name == TOUCH_DATA_BIN:
                    out.write(patch_touch_data_binary(src.read(item)))
                elif name == TOUCH_LEVEL_BIN:
                    out.write(patch_touch_level_binary(src.read(item)))
                elif name == EXTRA_STORY_CHAPTER_BIN:
                    out.write(patch_extra_story_chapter_binary(src.read(item)))
                elif name == AVATAR_STAR_BIN:
                    out.write(patch_avatar_star_chibi_binary(src.read(item)))
                elif name == AVATAR_STAR_TSV:
                    out.write(patch_avatar_star_chibi_tsv(src.read(item)))
                else:
                    with src.open(item) as f:
                        shutil.copyfileobj(f, out, 1024 * 1024)
            names.add(name)
        info = json.loads((shop / "shop-resource.json").read_text(encoding="utf-8"))
        name = "assets/bin/Data/" + info["file"]
        if name in names:
            raise ValueError("shop collision")
        dst.write(shop / info["file"], name)
        names.add(name)
        for item in wrapper.infolist():
            name = item.filename
            if item.is_dir():
                continue
            if re.fullmatch(r"classes\d*\.dex", name):
                name = f"classes{next_dex}.dex"
                next_dex += 1
            elif not name.startswith(("assets/", f"lib/{abi}/")):
                continue
            if name in names:
                if src.read(name) != wrapper.read(item):
                    raise ValueError("host/game collision: " + name)
                continue
            if name == "assets/client-resources.zip":
                gal_zip = output.parent / "client-resources.zip"
                dst.write(gal_zip, name, compress_type=ZIP_STORED)
                names.add(name)
                continue
            with wrapper.open(item) as f, dst.open(name, "w") as out:
                shutil.copyfileobj(f, out, 1024 * 1024)
            names.add(name)
        if sha_bytes(obb.read(BANK)) != "35c9518003ec4c5f0a8900190f013e65f2cc626f6993133e82d5ea33cb124b14":
            raise ValueError("OBB audio bank mismatch")
        for name in (BANK, PACK):
            if name in names:
                raise ValueError("audio collision")
            with obb.open(name) as f, dst.open(name, "w") as out:
                shutil.copyfileobj(f, out, 1024 * 1024)
    return expected_client_sha


def build(*, abi=ARM, output_dir, **kwargs):
    if abi in TARGETS:
        return _single(abi=abi, output_dir=output_dir, **kwargs)
    if abi != "all":
        raise ValueError("Unsupported ABI: " + str(abi))
    out = Path(output_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise FileExistsError(out)
    if not kwargs.get("keys_dir"):
        kwargs["keys_dir"] = out / "_keys"
    results = {}
    shared = {}
    log = kwargs.get("progress") or print
    for target, label in TARGETS.items():
        try:
            directory = out / label
            receipt = _single(abi=target, output_dir=directory, shared=shared, **kwargs)
            name = "B24-" + label + ".apk"
            built = directory / receipt["apk"]
            built.rename(out / name)
            sidecar = built.with_suffix(".apk.idsig")
            if sidecar.exists():
                sidecar.rename(out / (name + ".idsig"))
            receipt.update(apk="../" + name, external_pack="../client-videos-24.zip")
            (directory / "build-receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf8")
            results[target] = dict(status="success", apk=name, sha256=receipt["apk_sha256"],
                                   video_sha256=receipt["video_zip_sha256"])
        except Exception as exc:
            import traceback
            traceback.print_exc()
            log(f"{label} 构建失败，{exc}")
            results[target] = dict(status="failed", error=str(exc))
        failed = any(r["status"] == "failed" for r in results.values())
        summary = dict(status="failed" if failed else "success" if len(results)==2 else "running",
                       targets=results, external_pack="client-videos-24.zip")
        (out / "build-receipt.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf8")
    if failed:
        raise RuntimeError(f"部分或全部目标失败，已保留成功产物和构建记录。目录 {out}")
    return summary


def _single(
    *,
    sea_xapk: Path,
    donor_apk: Path,
    resources7x: Path,
    supplements: Path,
    tools_dir: Path,
    output_dir: Path,
    keys_dir: Path = None,
    keystore: Path = None,
    key_alias: str = "bh2018-builder",
    key_password: str = None,
    progress=None, abi=ARM, shared=None,
):
    log = progress or (lambda msg: print(msg, flush=True))
    if str(SRC_ROOT) not in sys.path:
        sys.path.insert(0, str(SRC_ROOT))
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    tools_dir = Path(tools_dir).resolve()
    android_root = tools_dir / "android"
    zig_exe = tools_dir / "zig/zig.exe"
    ffmpeg_exe = tools_dir / "ffmpeg/ffmpeg.exe"
    os.environ["BH2018_ZIG_EXE"] = str(zig_exe)

    sea = Path(sea_xapk).resolve()
    donor = Path(donor_apk).resolve()
    res7x = Path(resources7x).resolve()
    out = Path(output_dir).resolve()
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f"输出目录非空，请指定新的空目录：{out}")
    out.mkdir(parents=True, exist_ok=True)

    log("1/8 校验输入结构与参考哈希（哈希仅作参考，不做整包强制阻断）……")
    log("构建目标 " + TARGETS[abi])
    identify_sea(sea)
    identify_donor(donor)
    sea_sha = hash_file(sea)
    donor_sha = hash_file(donor)
    if sea_sha != SEA_REFERENCE_SHA:
        log("  [参考提示] SEA 2.4 XAPK 哈希与参考值不同，将继续按原生库与表结构校验；请小心，打包成果可能有小概率异常。")
    if donor_sha != DONOR_REFERENCE_SHA:
        log("  [参考提示] 国服体验版 2.4 APK 哈希与参考值不同，将继续按元数据与表结构校验；请小心，打包成果可能有小概率异常。")

    log("2/8 校验补充资源包（BH2018-Supplements）……")
    with SupplementsBundle(supplements) as supp_bundle:
        import build_local24
        import build_r18_standalone as legacy
        import client_patches24 as shop_mod
        from .battle_lab_resources import stage_capabilities, verify_apk as verify_battle_lab

        temp = out / "_intermediate"
        temp.mkdir()
        base_apk, game_apk = temp / "dispatch.apk", temp / "game.apk"

        log("3/8 打 SEA 2.4 Dispatch 与本地资源注入补丁……")
        dispatch(sea, base_apk, abi)
        art = [supp_bundle.exists(ART + name) for name in BUNDLES]
        if any(art) and not all(art):
            raise ValueError("Incomplete stigmata art supplement")
        if not all(art):
            log("旧版补充包未包含圣痕美术，沿用原始 2.4 映射")
        build_local24.build(base_apk, donor, game_apk, practice=True, stigmata_art=all(art))
        if abi == ARM:
            with ZipFile(game_apk) as apk:
                feedback(apk.read(LIB))
        shop = temp / "shop"
        shop_mod.build_empty_shop_resource(game_apk, shop)

        log("4/8 生成服务端运行目录与数据表……")
        from .baked_synth import synthesize_fixtures
        legacy.DONOR = donor
        stage = temp / "runtime"
        legacy.stage(stage)
        synthesized_fixtures = synthesize_fixtures(base_apk, donor, stage)
        legacy.prepare_catalog(stage)
        stage_capabilities(stage)
        legacy.verify_staged_providers(stage)

        log("5/8 生成配套外置资源包（client-videos-24.zip，含主游戏 OBB 与 105 段 CG）……")
        manifest = out / "client-resources.json"
        video = out / "client-videos-24.zip"
        if shared:
            videos = shared["videos"]
            manifest.write_bytes(shared["manifest"])
            video = shared["video"]
            verify_video(video, manifest)
        else:
            videos = build_media(out, res7x, supp_bundle, ffmpeg_exe, sea_xapk=sea, progress=log)
            if shared is not None:
                video = video.rename(out.parent / video.name)
                shared.update(video=video, videos=videos, manifest=manifest.read_bytes())

        log("6/8 编译 Android 宿主承载层……")
        host_apk, ui_hash_map = host(stage, temp, manifest, donor, sea, tools_dir, supp_bundle, abi)

        log("7/8 组装独立版 APK 并打入原生补丁与资源……")
        unsigned = temp / "unsigned.apk"
        expected_client_sha = merge(game_apk, host_apk, sea, shop, unsigned, legacy, supp_bundle, abi)
        shop_mod.verify_empty_shop_resource(unsigned)
        legacy.verify_apk_manifest(unsigned)

        log("8/8 对齐、签名并执行最终回读校验……")
        java_home = next((android_root / "jdk").iterdir())
        if keystore:
            ks_path = Path(keystore).resolve()
            ks_alias = key_alias
            ks_pass = key_password or os.environ.get("BH3_KEYSTORE_PASSWORD", "")
            if not ks_pass:
                raise ValueError("使用自定义 keystore 时必须提供密码或设置 BH3_KEYSTORE_PASSWORD")
        else:
            ks_dir = Path(keys_dir).resolve() if keys_dir else (out / "_keys")
            ks_path, ks_alias, ks_pass = ensure_local_keystore(ks_dir, java_home, alias=key_alias)

        final = out / ("B24-X86.apk" if abi == "x86" else "崩坏3·2018 独立版.apk")
        zipalign_and_sign(unsigned, temp, final, android_root, ks_path, ks_alias, ks_pass)
        shop_mod.verify_empty_shop_resource(final)
        practice_receipt = verify_battle_lab(final, donor)
        legacy.verify_apk_manifest(final)
        verify_ui(final, ui_hash_map)

        with ZipFile(final) as apk:
            libs = [n for n in apk.namelist() if n.startswith("lib/") and n.endswith(".so")]
            if len(libs) != len(set(libs)) or {n.split("/")[1] for n in libs} != {abi}:
                raise ValueError("Unexpected native library layout")
            for name in libs:
                with apk.open(name) as lib:
                    header = lib.read(20)
                if header[:6] != b"\x7fELF\x01\x01" or int.from_bytes(header[18:20],"little") != (3 if abi=="x86" else 40):
                    raise ValueError("Wrong ELF target: " + name)
            if not {f"lib/{abi}/{n}.so" for n in ("libmain","libunity","libpython3.11","libchaquopy_java")} <= set(libs):
                raise ValueError("Missing game or host libraries")
            if apk.read("assets/r15-runtime.zip") != (temp / "assets/r15-runtime.zip").read_bytes():
                raise ValueError("Runtime changed after native patching")
            final_elf_sha = sha_bytes(apk.read(f"lib/{abi}/libil2cpp.so"))
            if final_elf_sha != expected_client_sha:
                raise ValueError("signed libil2cpp.so mismatch")
            for name, expected_icon in icon_images(supp_bundle).items():
                if apk.read(name) != expected_icon:
                    raise ValueError("APK icon mismatch: " + name)
            with ZipFile(io.BytesIO(apk.read("assets/r15-runtime.zip"))) as rt_zip:
                rt_manifest = json.loads(rt_zip.read("manifest.json").decode("utf-8"))
                rt_paths = {row["path"] for row in rt_manifest.get("files", [])}
                for req_rt in (
                    "tools/fixtures/DataVersion.unity3d",
                    "tools/fixtures/data/baked24.unity3d",
                    "peripheral-images/update.png",
                ):
                    if req_rt not in rt_paths:
                        raise ValueError("r15-runtime.zip manifest.json missing: " + req_rt)
            if apk.read("assets/client-resources.json") != manifest.read_bytes():
                raise ValueError("embedded resource manifest differs")
        verify_video(video, manifest)

        receipt = {
            "abi": abi, "apk": final.name, "external_pack": video.name,
            "profile_sha256": hash_file(PACKAGE / "profile.json"),
            "sea_sha256": sea_sha,
            "sea_matches_reference": sea_sha == SEA_REFERENCE_SHA,
            "donor_sha256": donor_sha,
            "synthesized_fixtures": synthesized_fixtures,
            "media_sources": videos,
            "donor_matches_reference": donor_sha == DONOR_REFERENCE_SHA,
            "supplements_version": supp_bundle.manifest.get("version"),
            "ui_sha256": ui_hash_map,
            "video_count": len(videos),
            "signature_schemes_verified": [1, 2, 3],
            "zipalign_verified": True,
            "image_resolver_elf_sha256": final_elf_sha,
            "battle_lab": practice_receipt,
            "apk_sha256": hash_file(final),
            "manifest_sha256": hash_file(manifest),
            "video_zip_sha256": hash_file(video),
        }
        (out / "build-receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        for name in ("dispatch.apk", "game.apk", "unsigned.apk", "aligned.apk"):
            p = temp / name
            if p.exists():
                p.unlink()
        log(f"构建完成：{final.name} (SHA-256: {receipt['apk_sha256'][:16]}...) + client-videos-24.zip")
        return receipt
