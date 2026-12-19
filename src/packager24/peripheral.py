"""Build Track D peripheral artwork from authenticated donor, SEA OBB, and Supplements."""
import hashlib
import json
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

from .supplements import SUPPLY_THEMES

AVATARS = {
    "111": "85d2753f0a8695f44b13375ded5a4b2b",
    "511": "3c086c9d40474b244990cb2241d2a3aa",
    "602": "d038243d7b85bc243829f93bb2f0e1ca",
    "603": "ece7a52661e033046aa907a0397d8491",
    "604": "9b2e8c806e5a93b4bbba56f3d6d36edd",
}


def donor_assets(donor, catalog):
    import UnityPy
    from build_local24 import serialized
    import resources24 as resources

    records = resources.resource_map(str(donor))
    (text,) = [r for r in records if r["path"] == "_exceloutputasset/textmap"]
    keys = {
        str(r[k])
        for table, k in [
            ("avatardata", "fullName"),
            ("weapondata", "displayTitle"),
            ("stigmatadata", "displayTitle"),
            ("avatarfragmentdata", "displayTitle"),
            ("materialdata", "displayTitle"),
        ]
        for r in catalog[table]
        if r.get(k)
    }
    images = {}
    with ZipFile(donor) as z:
        raw = z.read("assets/bin/Data/" + text["file"])
        if hashlib.sha256(raw[4096:]).hexdigest() != "f9102453381d5ab0f4d711c0deb850637485edc19660ecd788a74afb7e79e337":
            raise ValueError("unexpected donor TextMap")
        obj = serialized(raw).objects[text["path_id"]]
        reader = resources.Reader(obj.get_raw_data(), 28)
        if reader.string() != "TextMap" or reader.read("i") != 63024:
            raise ValueError("unexpected TextMap layout")
        translations = {}
        for _ in range(63024):
            key, value = reader.string(), reader.string()
            if key in keys:
                translations[key] = value
        if translations.get("Avatar_Name_511") != "月下初拥":
            raise ValueError("Chinese TextMap validation failed")
        for identity, filename in AVATARS.items():
            objects = [o for o in UnityPy.load(z.read("assets/bin/Data/" + filename)).objects if o.path_id == 2 and o.type.name == "Sprite"]
            if len(objects) != 1:
                raise ValueError("missing AvatarIcon " + identity)
            image = objects[0].read().image.convert("RGBA")
            if image.size != ((169, 148) if identity == "511" else (172, 148)):
                raise ValueError("unexpected AvatarIcon dimensions")
            buf = BytesIO()
            image.save(buf, format="PNG")
            images["prototype-assets/sea24-avataricon-" + identity + ".png"] = buf.getvalue()
    return translations, images


def equipment_icons(catalog, prototype, sea, art_icons=None):
    import UnityPy
    from .validation import OBB

    legacy = {str(row["id"]) for row in prototype["catalog"] if row.get("gear")}
    missing = []
    for table in ("weapondata", "stigmatadata"):
        rows = catalog[table]
        parents = {str(row["evoID"]) for row in rows if str(row.get("evoID", "0")) != "0"}
        selected = [
            row
            for row in rows
            if str(row["ID"]) not in parents
            and str(row["ID"]) not in legacy
            and row.get("isDeprecated") not in (True, "1", "true")
        ]
        if len(selected) != (23 if table == "weapondata" else 77):
            raise ValueError("unexpected missing equipment count: " + table)
        missing.extend(selected)
    by_path = {}
    for row in missing:
        group, name = row["iconPath"].split("/")[-2:]
        by_path.setdefault(group.lower(), {}).setdefault(name.lower(), []).append(row)
    images = {}
    with ZipFile(sea) as outer, outer.open(OBB) as obb_stream, ZipFile(obb_stream) as obb:
        for group, wanted in by_path.items():
            bundles = [name for name in obb.namelist() if name.lower().startswith("assets/asb/android/spriteoutput/" + group + "_")]
            if len(bundles) != 1:
                raise ValueError("missing or ambiguous SEA sprite bundle: " + group)
            found = set()
            env = UnityPy.load(art_icons if art_icons and group == 'stigmataicons' else obb.read(bundles[0]))
            for obj in env.objects:
                if obj.type.name != "Sprite":
                    continue
                sprite = obj.read()
                key = sprite.m_Name.lower()
                if key not in wanted:
                    continue
                if key in found:
                    raise ValueError("duplicate SEA sprite: " + key)
                found.add(key)
                buf = BytesIO()
                sprite.image.convert("RGBA").save(buf, format="PNG")
                target = "prototype-assets/sea24-" + group + "-" + key + ".png"
                images[target] = buf.getvalue()
                for row in wanted[key]:
                    prototype["catalog"].append({"id": int(row["ID"]), "gear": True, "iconPath": row["iconPath"], "icon": target})
            if found != set(wanted):
                raise ValueError("missing SEA sprites: " + ", ".join(sorted(set(wanted) - found)))
    return images


def material_labels(catalog, prototype):
    """The shipped editor searches only the displayed name, including icon-only rows."""
    from modules24.presets_gm import _available
    entries = {int(row['id']): row for row in prototype['catalog'] if 'id' in row}
    for meta in catalog['materialdata']:
        if not _available(meta):
            continue
        mid = int(meta['ID'])
        item = entries.get(mid)
        if item is None:
            item = {'id': mid, 'gear': False}
            entries[mid] = item
            prototype['catalog'].append(item)
        if item.get('gear'):
            raise ValueError(f'material conflicts with gear {mid}')
        title = catalog['textmap'].get(meta.get('displayTitle')) or meta['name']
        aliases = [meta['name'], item.get('name')]
        if mid == 3122:
            aliases.append('三元积木')
        names = list(dict.fromkeys(s for s in aliases if s and s != title))
        item['name'] = '/'.join([title, *names]) + f'#{mid}'
        item['cat'] = item.get('cat') or '材料'
        item['limit'] = int(meta['quantityLimit'])


def material_icons(catalog, prototype, sea):
    import UnityPy
    from .validation import OBB

    cat_by_id = {int(entry["id"]): entry for entry in prototype["catalog"] if "id" in entry}
    proto_imgs = prototype["images"]
    tmap = catalog.get("textmap", {})
    wanted = {}
    for row in catalog.get("materialdata", []):
        mid = int(row["ID"])
        entry = cat_by_id.get(mid)
        title = tmap.get(row.get("displayTitle", ""), "")
        existing_icon = (entry.get("icon") if entry else "") or proto_imgs.get(title, "")
        if existing_icon:
            continue
        icon_path = row.get("iconPath") or ""
        if not icon_path.lower().startswith("spriteoutput/materialicons/"):
            continue
        key = icon_path.rsplit("/", 1)[-1].lower()
        if key:
            wanted.setdefault(key, []).append((mid, title, row["iconPath"]))
    images = {}
    if not wanted:
        return images
    with ZipFile(sea) as outer, outer.open(OBB) as obb_stream, ZipFile(obb_stream) as obb:
        bundles = [name for name in obb.namelist() if name.lower().startswith("assets/asb/android/spriteoutput/materialicons_")]
        if len(bundles) != 1:
            raise ValueError("missing or ambiguous SEA materialicons bundle")
        env = UnityPy.load(obb.read(bundles[0]))
        seen = set()
        for obj in env.objects:
            if obj.type.name != "Sprite":
                continue
            sprite = obj.read()
            key = sprite.m_Name.lower()
            if key not in wanted or key in seen:
                continue
            seen.add(key)
            buf = BytesIO()
            sprite.image.convert("RGBA").save(buf, format="PNG")
            target = "prototype-assets/sea24-materialicons-" + key + ".png"
            images[target] = buf.getvalue()
            for mid, title, icon_path in wanted[key]:
                entry = cat_by_id.get(mid)
                if entry is not None:
                    entry["icon"] = target
                else:
                    new_entry = {"id": mid, "gear": False, "iconPath": icon_path, "icon": target}
                    prototype["catalog"].append(new_entry)
                    cat_by_id[mid] = new_entry
                if title and title not in proto_imgs:
                    proto_imgs[title] = target
    if "7244" not in seen:
        raise ValueError("missing required SEA material icon 7244 (同律圣弦)")
    return images


def exboss_banners(catalog, prototype, sea):
    import UnityPy
    import resources24 as resources
    from modules24.gm_config24 import BOSSES
    from .validation import APK, OBB

    names = dict(BOSSES)
    ids = (10001, 11001, 12001, 13001)
    rows = {int(row["BossId"]): row for row in catalog["exbossmonsterdata"]}
    images = {}
    with ZipFile(sea) as outer, outer.open(APK) as apk, outer.open(OBB) as stream, ZipFile(stream) as obb:
        records = {row["path"]: row for row in resources.resource_map(apk)}
        for identity in ids:
            path = rows[identity]["ImagePath"].lower()
            if not path.startswith("spriteoutput/openworld/questbossicon/"):
                raise ValueError("unexpected ExBoss banner path: " + path)
            record = records[path]
            raw = obb.read("assets/bin/Data/" + record["file"])
            prefab = UnityPy.load(raw)
            (body,) = (obj for obj in prefab.objects if obj.path_id == record["path_id"] and obj.type.name == "GameObject")
            components = (part.component.deref() for part in body.read().m_Component)
            (renderer,) = (part.read() for part in components if part.type.name == "SpriteRenderer")
            pointer = renderer.m_Sprite
            externals = resources.serialized(raw)["externals"]
            if not 1 <= pointer.m_FileID <= len(externals):
                raise ValueError("missing ExBoss sprite file: " + path)
            external = externals[pointer.m_FileID - 1]
            objects = UnityPy.load(obb.read("assets/bin/Data/" + external)).objects
            (sprite,) = (obj.read() for obj in objects if obj.path_id == pointer.m_PathID and obj.type.name == "Sprite")
            if sprite.m_Name.lower() != path.rsplit("/", 1)[1] or (sprite.m_Rect.width, sprite.m_Rect.height) != (256, 100):
                raise ValueError("unexpected ExBoss sprite: " + path)
            texture = sprite.m_RD.texture.deref().read()
            image = texture.image.convert("RGBA")
            if texture.m_Name != sprite.m_Name or image.size != (256, 100):
                raise ValueError("unexpected ExBoss texture: " + path)
            out = BytesIO()
            image.save(out, format="PNG")
            target = f"prototype-assets/sea24-exboss-{identity}.png"
            prototype["images"][names[identity]] = target
            images[target] = out.getvalue()
    return images


def extrastory9_cover(sea):
    import UnityPy
    from .validation import OBB

    with ZipFile(sea) as outer, outer.open(OBB) as stream, ZipFile(stream) as obb:
        raw = obb.read("assets/Asb/android/spriteoutput/chaptercover/extrastory_381ae347906cfabc4de3f05597204490.unity3d")
        env = UnityPy.load(raw)
        for obj in env.objects:
            if obj.type.name == "Sprite":
                sprite = obj.read()
                if sprite.m_Name == "PicExtraStory9":
                    image = sprite.image.convert("RGBA")
                    if image.size != (324, 456):
                        raise ValueError(f"unexpected PicExtraStory9 dimensions: {image.size}")
                    buf = BytesIO()
                    image.save(buf, format="PNG")
                    return buf.getvalue()
    raise ValueError("missing PicExtraStory9 sprite in SEA OBB")


def runtime_peripheral_image(raw_bytes: bytes, *, announcement=False):
    from PIL import Image

    with Image.open(BytesIO(raw_bytes)) as source:
        image = source.convert("RGBA")
        if announcement:
            width = 774
            image = image.resize((width, round(image.height * width / image.width)), Image.Resampling.LANCZOS)
        buf = BytesIO()
        image.save(buf, format="PNG")
        return buf.getvalue()


def supplement(stage, assets, donor, sea, supplements_bundle):
    from PIL import Image

    catalog_path = stage / "docs/native-catalog.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    from .stigmata_art import ART, BUNDLES, remap
    art_icons = None
    if supplements_bundle.exists(ART + BUNDLES[0]):
        art_icons = supplements_bundle.read_bytes(ART + BUNDLES[0])
        remap(catalog['stigmatadata'])
    catalog["textmap"], extra = donor_assets(donor, catalog)
    catalog_path.write_text(json.dumps(catalog, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    for theme in SUPPLY_THEMES:
        data = supplements_bundle.read_bytes(f"images/supply/{theme}.png")
        with Image.open(BytesIO(data)) as image:
            if image.format != "PNG" or image.size != (1680, 350):
                raise ValueError("invalid poster " + theme)
        extra["prototype-assets/sea24-supply-" + theme + ".png"] = data
    proto = assets / "prototype-data.json"
    data = json.loads(proto.read_text(encoding="utf-8"))
    extra.update(equipment_icons(catalog, data, sea, art_icons))
    extra.update(material_icons(catalog, data, sea))
    material_labels(catalog, data)
    extra.update(exboss_banners(catalog, data, sea))
    rows = {str(r["avatarID"]): r for r in catalog["avatardata"]}
    for identity in AVATARS:
        row = rows[identity]
        data["avatars"][identity] = {
            "iconPath": "SpriteOutput/AvatarIcon/" + identity,
            "icon": "prototype-assets/sea24-avataricon-" + identity + ".png",
            "weaponBaseTypes": [int(x) for x in row["weaponBaseTypeList"].split(",")],
            "initialWeapon": int(row["initialWeapon"]),
            "unlockStar": int(row["unlockStar"]),
        }
    from modules24.presets_gm import SUPERIOR_LOADOUTS

    for avatar_id, pieces in SUPERIOR_LOADOUTS.items():
        data["avatars"][str(avatar_id)].setdefault("adv", {})["superior"] = dict(
            zip(("weapon", "st1", "st2", "st3"), pieces, strict=True)
        )
    proto.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    archive = assets / "artwork.zip"
    with ZipFile(archive) as source:
        old = {i.filename: source.read(i) for i in source.infolist()}
        if len(old) != len(source.infolist()) or set(old) & set(extra):
            raise ValueError("artwork member collision")
    with ZipFile(archive, "w", ZIP_DEFLATED) as out:
        for name, content in (old | extra).items():
            out.writestr(name, content)
    with ZipFile(archive) as check:
        for name, content in extra.items():
            if check.read(name) != content:
                raise ValueError("artwork mismatch " + name)
    runtime = stage / "peripheral-images"
    runtime.mkdir()
    all_images = {f"supply/{theme}.png": extra["prototype-assets/sea24-supply-" + theme + ".png"] for theme in SUPPLY_THEMES}
    for target, supp_rel in [
        ("announcement.png", "images/announcement/announcement.png"),
        ("update.png", "images/announcement/update.png"),
        ("bridge1.png", "images/bridge/bridge1.png"),
        ("bridge2.png", "images/bridge/bridge2.jpg"),
    ]:
        all_images[target] = runtime_peripheral_image(
            supplements_bundle.read_bytes(supp_rel),
            announcement=(target in ("announcement.png", "update.png")),
        )
    manifest = json.loads((stage / "manifest.json").read_text(encoding="utf-8"))
    for name, content in all_images.items():
        path = runtime / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        manifest["files"].append({"path": path.relative_to(stage).as_posix(), "sha256": hashlib.sha256(content).hexdigest(), "bytes": len(content)})
    es9_content = extrastory9_cover(sea)
    es9_path = stage / "event/Immediately/PicExtraStory9"
    es9_path.parent.mkdir(parents=True, exist_ok=True)
    es9_path.write_bytes(es9_content)
    manifest["files"].append({"path": es9_path.relative_to(stage).as_posix(), "sha256": hashlib.sha256(es9_content).hexdigest(), "bytes": len(es9_content)})
    for record in manifest["files"]:
        if record["path"] == "docs/native-catalog.json":
            content = catalog_path.read_bytes()
            record.update(sha256=hashlib.sha256(content).hexdigest(), bytes=len(content))
    (stage / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

THEMES = SUPPLY_THEMES
