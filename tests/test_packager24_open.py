import json
import pathlib
import sys
import tempfile
import unittest
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from packager24 import battle_lab_native, build as pbuild, desktop_runtime, supplements
import client_patches24


class OpenPackager24Tests(unittest.TestCase):
    def test_mp4_rejects_fake_track_and_truncated_box(self):
        from packager24.media import _mp4_tracks
        def box(tag, data):
            return (len(data)+8).to_bytes(4,'big')+tag+data
        head = box(b'ftyp',b'isom0000')+box(b'mdat',b'A'*1024)
        bogus = head+box(b'moov',box(b'free',b'vide soun'))
        self.assertEqual(_mp4_tracks(bogus),set())
        with self.assertRaises(ValueError):
            _mp4_tracks(bogus[:-1])

    def test_unity_expansion_matches_installed_obb_tail(self):
        import hashlib
        from packager24.stigmata_art import unity_settings
        directory = b'prefix' + bytes(65558)
        settings = b'<bool name="b3302499795bbdb3ac585407e56fb071">True</bool>'
        key = hashlib.md5(bytes(65558), usedforsecurity=False).hexdigest().encode()
        self.assertEqual(unity_settings(settings, directory), b'<bool name="'+key+b'">True</bool>')
        with self.assertRaises(ValueError):
            unity_settings(settings, b'incomplete')

    def test_stigmata_obb_update_keeps_other_entries_and_import_metadata(self):
        import hashlib
        import io
        from packager24 import stigmata_art as art
        from packager24.validation import OBB, OBB_PACK
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, 'w') as z:
            for i, name in enumerate(reversed(art.BUNDLES)):
                z.writestr(art.ROOT+name, b'old'*8)
                z.writestr(str(i), b'other'*50, zipfile.ZIP_DEFLATED)
        original = stream.getvalue()
        with tempfile.TemporaryDirectory() as folder:
            root = pathlib.Path(folder)
            with zipfile.ZipFile(root/'sea', 'w') as outer:
                outer.writestr(OBB, original)
            meta = dict(path=OBB_PACK, size=len(original), sha256=hashlib.sha256(original).hexdigest())
            manifest = root/'manifest'
            manifest.write_text(json.dumps(dict(entries=[meta])))
            for i,name in enumerate(art.BUNDLES):
                path = root/(art.ART+name)
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_bytes(b'new'*(i*20+1))
            class Supplement:
                def read_bytes(self, name):
                    return (root/name).read_bytes()
            art.stage_obb_art(root/'sea', Supplement(), root, manifest)
            entry = json.loads(manifest.read_bytes())['entries'][0]
            install = entry.pop('installed')
            self.assertEqual(entry, meta)
            out, pos = bytearray(), 0
            for n,change in enumerate(install['changes']):
                out.extend(original[pos:change['offset']])
                out.extend((root/f'stigmata-{n}.bin').read_bytes())
                pos = change['offset'] + change['remove']
            self.assertEqual(pos, len(original))
            self.assertEqual(len(out), install['size'])
            self.assertEqual(hashlib.sha256(out).hexdigest(), install['sha256'])
            with zipfile.ZipFile(io.BytesIO(out)) as z:
                for i,name in enumerate(art.BUNDLES):
                    self.assertEqual(z.read(art.ROOT+name), b'new'*(i*20+1))
                    self.assertEqual(z.read(str(i)), b'other'*50)

    @staticmethod
    def art_rows():
        rows = []
        for item in (31441,31442,31443,31451,31452,31453,31454):
            icon, tattoo = ('S4BN_3','S4BN_tattoo_3') if item < 31450 else ('S3AO_1','S3AO_tattoo_1')
            rows.append(dict(ID=str(item), iconPath='SpriteOutput/StigmataIcons/'+icon,
                             imagePath=icon+('_Upgrade' if item in (31443,31454) else ''),
                             smallIcon='SpriteOutput/StigmataSmallIcon/'+tattoo,
                             tattooPath='UI/StigmataTexture/'+tattoo, displayTitle=str(item)))
        return rows

    def test_stigmata_art_retains_ids_and_upgrade_paths(self):
        from packager24.stigmata_art import remap
        rows = self.art_rows() + [{'ID':'31463'}]
        remap(rows)
        for original, row in zip(self.art_rows(), rows):
            self.assertEqual(row['ID'], original['ID'])
            self.assertEqual(row['displayTitle'], original['displayTitle'])
            icon = 'S3AO_1' if int(row['ID']) < 31450 else 'S4BN_3'
            self.assertEqual(row['iconPath'], 'SpriteOutput/StigmataIcons/'+icon)
            self.assertEqual(row['imagePath'], icon+('_Upgrade' if row['ID'] in ('31443','31454') else ''))
            for field in ('smallIcon','tattooPath'):
                self.assertTrue(row[field].endswith(icon.replace('_','_tattoo_')))
        self.assertEqual(rows[-1], {'ID':'31463'})

    def test_stigmata_art_rejects_missing_or_unexpected_rows(self):
        from packager24.stigmata_art import remap
        with self.assertRaises(ValueError):
            remap(self.art_rows()[:-1])
        rows = self.art_rows()
        rows[0]['iconPath'] = 'unknown'
        with self.assertRaises(ValueError):
            remap(rows)

    def test_no_hardcoded_local_paths_in_src(self):
        forbidden = ("G:/", "G:\\", "stigmata-fix-20261107", "release-v0.2.1", "release-v0.1.2", "BH3_CLIENT19_ANALYSIS_DIR")
        hits = []
        for p in sorted((ROOT / "src").rglob("*.py")):
            if "__pycache__" in p.parts:
                continue
            txt = p.read_text(encoding="utf-8", errors="replace")
            for tok in forbidden:
                if tok in txt:
                    hits.append(f"{p.relative_to(ROOT)}:{tok}")
        self.assertEqual(hits, [], f"Found hardcoded local references: {hits}")

    def test_native_patches_load_without_keystone(self):
        dmg_payload, dmg_jump = client_patches24._damage_helper()
        client_patches24._check_damage_instructions(dmg_payload, dmg_jump)
        bl_payload, bl_tail = battle_lab_native.assemble()
        self.assertEqual(len(bl_tail), 4)
        self.assertGreater(len(bl_payload), 100)

    def test_profile_explicitly_labels_cn_trial_24_and_reference_only(self):
        prof = json.loads((ROOT / "src/packager24/profile.json").read_text(encoding="utf-8"))
        by_key = {x["key"]: x for x in prof["required_inputs"]}
        self.assertIn("国服体验版 2.4", by_key["donor_apk"]["label"])
        self.assertEqual(by_key["donor_apk"]["hash_policy"], "reference_only")
        self.assertEqual(by_key["sea_xapk"]["hash_policy"], "reference_only")
        self.assertIn("client-videos-24.zip", prof["outputs"])

    def test_settings_isolated_from_2017(self):
        with tempfile.TemporaryDirectory() as tmp:
            s = desktop_runtime.load_settings(pathlib.Path(tmp))
            self.assertEqual(desktop_runtime.SETTINGS_FILE, "user-data/settings-bh2018.local.json")
            self.assertIn("sea_xapk", s)
            self.assertIn("donor_apk", s)

    def test_bulletin24_and_launcher_urls_and_no_unity3d(self) -> None:
        import hashlib
        import json
        import tempfile
        import time
        import zipfile
        from modules24 import bulletin24
        from packager24.supplements import SupplementsBundle

        repo = pathlib.Path(__file__).resolve().parents[1]

        def walk_pb(buf: bytes):
            i, n, out = 0, len(buf), []
            while i < n:
                key, shift = 0, 0
                while True:
                    b = buf[i]; i += 1
                    key |= (b & 0x7F) << shift
                    if not (b & 0x80):
                        break
                    shift += 7
                fn, wt = key >> 3, key & 7
                if wt == 0:
                    v, shift = 0, 0
                    while True:
                        b = buf[i]; i += 1
                        v |= (b & 0x7F) << shift
                        if not (b & 0x80):
                            break
                        shift += 7
                    out.append((fn, wt, v))
                elif wt == 2:
                    ln, shift = 0, 0
                    while True:
                        b = buf[i]; i += 1
                        ln |= (b & 0x7F) << shift
                        if not (b & 0x80):
                            break
                        shift += 7
                    out.append((fn, wt, buf[i:i + ln]))
                    i += ln
            return out

        # 1. Zero .unity3d binaries in open-source src/
        unity3d = list((repo / "src").rglob("*.unity3d"))
        self.assertEqual(unity3d, [], f"Found forbidden .unity3d in src/: {unity3d}")

        # 2. Bulletin24 structure, weights, dynamic update_time, banner paths
        before = int(time.time())
        rsp = bulletin24.response(
            {"retcode": 0},
            image_paths={"announcement": "/local/announcement.png", "update": "/local/update.png"},
        )
        after = int(time.time())
        raw_items = rsp["bulletin_list"]
        self.assertEqual(len(raw_items), 20)
        parsed = []
        for raw in raw_items:
            row = {}
            for tag, wt, val in walk_pb(raw):
                name, wire = bulletin24.FIELDS[tag - 1]
                row[name] = val.decode("utf-8") if wire == 2 else val
            parsed.append(row)
        tab0 = [r for r in parsed if r.get("type") == 0]
        self.assertEqual(len(tab0), 9)
        guide = next(r for r in tab0 if r["title_button"] == "V2.4离线版说明")
        update = next(r for r in tab0 if r["title_button"] == "更新公告V0.2.7")
        approved = update["content"]
        # Pin the approved text without requiring local release drafts in the main ZIP.
        self.assertEqual(hashlib.sha256(approved.encode()).hexdigest(),
                         "078fee1764270d4192816c19c97c3aecfb1596b3108a1ced6f0e802c5a13d344")
        v025 = next(r for r in tab0 if r["title_button"] == "更新公告V0.2.5")
        self.assertIn("该公告面向V0.2.5", v025["content"])
        v023 = next(r for r in tab0 if r["title_button"] == "更新公告V0.2.3")
        self.assertIn("该公告面向V0.2.3", v023["content"])
        self.assertIn("模拟舰长互动机制", v025["content"])
        self.assertIn("<color=#00C3FFFF>标准、和平</color>", v025["content"])
        self.assertNotIn("轻度", v025["content"])
        self.assertIn("小心<color=#FF4040FF>炸弹</color>", v025["content"])
        self.assertIn("置换空间可免费刷新", v025["content"])
        import re
        import xml.etree.ElementTree as ET
        rich = re.sub(r'<color=(#[0-9A-F]{8})>', r'<color value="\1">', update["content"])
        tree = ET.fromstring("<body>" + rich + "</body>")
        self.assertEqual({tag.tag for tag in tree.iter()}, {"body", "color", "b"})
        self.assertEqual({tag.get("value") for tag in tree.iter("color")}, {"#FF4040FF", "#00C3FFFF"})
        self.assertEqual(len(tree.findall("b")), 6)
        self.assertIn("Android版本", update["content"])
        self.assertNotIn("V0.2.4", str(tab0))
        heading = r"(?m)^[1-6]\.\u00a0<color=#FF4040FF>[^<]+</color><b>[^<]+</b>，$"
        self.assertEqual(len(re.findall(heading, update["content"])), 6)
        previous = next(r for r in tab0 if r["title_button"] == "更新公告V0.2.0")
        self.assertIn("该公告面向V0.2.0", previous["content"])
        self.assertIn("补齐部分材料名称，可使用材料原名或编号搜索。", v023["content"])
        self.assertIn("周评价", v023["content"])
        old = next(r for r in tab0 if r["title_button"] == "更新公告V0.1.2")
        update_v011 = next(r for r in tab0 if r["title_button"] == "更新公告V0.1.1")
        self.assertGreater(guide["weight"], update["weight"])
        self.assertGreater(update["weight"], update_v011["weight"])
        self.assertIn("详见左侧更新公告", guide["content"])
        self.assertIn("<color=#FF4040FF>当前版本为V0.2.7</color>", update["content"])
        self.assertIn("<color=#FF4040FF>该公告面向V0.1.2</color>", old["content"])
        self.assertIn("圣痕词缀洗炼异常", old["content"])
        self.assertEqual(len({r["id"] for r in parsed}), len(parsed))
        for kind in (0, 1):
            rows = [r for r in parsed if r["type"] == kind]
            self.assertEqual([r["weight"] for r in rows], [1000, 107, 106, 105, 104, 103, 102, 101, 100])
            self.assertEqual([r["id"] for r in rows], [v + kind for v in (201801, 201881, 201871, 201861, 201851, 201841, 201831, 201821, 201811)])
            self.assertIn("该公告面向V0.2.6", rows[2]["content"])
            self.assertEqual(rows[3]["content"], v025["content"])
            self.assertEqual(bulletin24.response({"type": 2, "bulletin_id_list": [201881 + kind]})["bulletin_list"][0].count(approved.encode()), 1)
            self.assertEqual(rows[1]["content"], update["content"])
            self.assertEqual(sum("当前版本为" in r["content"] for r in rows), 1)
            for label in ("本次修复与改进", "温馨提示", "更新提示", "问题反馈"):
                self.assertIn("<color=#00C3FFFF>" + label + "</color>", rows[1]["content"])
            self.assertEqual(len(bulletin24.response({"type": kind + 2, "bulletin_id_list": [201831 + kind]})["bulletin_list"]), 1)
        self.assertIn("该公告面向V0.1.1", update_v011["content"])
        self.assertIn("新增</color><b>X86架构模拟器支持（实验性）</b>，\n目标模拟器版本：<color=#00C3FFFF>雷电模拟器9.5.39.0（Android9）</color>", previous["content"])
        self.assertIn("尝试</color>在启动时会进行<b>兼容性检查</b>，确保安装了对应架构版本", previous["content"])
        self.assertEqual(previous["content"].count("尝试修复</color><b>"), 3)
        self.assertNotIn("</color> <b>", previous["content"])
        self.assertEqual(previous["content"].count("</b>，\n"), 4)
        self.assertEqual(v023["content"].count("尝试修复</color><b>"), 8)
        self.assertEqual(v023["content"].count("</b>，\n"), 9)
        self.assertIn("<color=#00C3FFFF>雷电模拟器9.5.39.0（Android9）</color>", update["content"])
        self.assertEqual(guide["banner_path"], "/local/announcement.png")
        self.assertEqual(update["banner_path"], "/local/update.png")
        for row in tab0:
            self.assertGreaterEqual(row["update_time"], before)
            self.assertLessEqual(row["update_time"], after)

        # 3. LauncherNotice.java links point to BH2018-LOCRENASCI
        ln = (repo / "src" / "probe" / "android-server-probe" / "app" / "src" / "r15" / "java" / "local" / "bh3" / "server19probe" / "LauncherNotice.java").read_text(encoding="utf-8")
        self.assertNotIn("BH2017-LOCRENASCI", ln)
        self.assertIn("https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases/latest", ln)
        self.assertIn("https://github.com/ClearwSea/BH2018-LOCRENASCI-B24#", ln)

        # 4. SupplementsBundle blocks unmanifested files
        from packager24.supplements import REQUIRED_STATIC, SUPPLY_THEMES, SUPPORTED_KIND
        with tempfile.TemporaryDirectory() as td:
            zp = pathlib.Path(td) / "sup.zip"
            req_paths = list(REQUIRED_STATIC) + [f"images/supply/{t}.png" for t in SUPPLY_THEMES]
            files = []
            with zipfile.ZipFile(zp, "w") as zf:
                for p in req_paths:
                    data = b"ok"
                    zf.writestr(p, data)
                    files.append({"path": p, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
                zf.writestr("unlisted.txt", b"secret")
                manifest = {"schema": 1, "kind": SUPPORTED_KIND, "version": "0.1.0", "files": files}
                zf.writestr("supplements.json", json.dumps(manifest))
            with SupplementsBundle(zp) as pack:
                self.assertTrue(pack.exists(req_paths[0]))
                self.assertEqual(pack.read_bytes(req_paths[0]), b"ok")
                self.assertFalse(pack.exists("unlisted.txt"))
                with self.assertRaises(KeyError):
                    pack.read_bytes("unlisted.txt")


if __name__ == "__main__":
    unittest.main()
