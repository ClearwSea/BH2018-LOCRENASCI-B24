"""Local settings & input pre-checks for BH2018 desktop GUI inside BH-LOCRENASCI-Builder."""
import json
from pathlib import Path
from .supplements import quick_check_supplements
from .validation import identify_donor, identify_sea

TITLE = "崩坏3·2018 (SEA 2.4) 离线构建器"
SETTINGS_FILE = "user-data/settings-bh2018.local.json"


def load_settings(base: Path) -> dict:
    base = Path(base).resolve()
    defaults = {
        "abi": "armeabi-v7a",
        "sea_xapk": "",
        "donor_apk": "",
        "resources7x": "",
        "supplements": "",
        "tools": str(base / "tools"),
        "output": str(base / "output-bh2018"),
        "keystore": "",
        "key_alias": "bh2018-builder",
    }
    path = base / SETTINGS_FILE
    if path.is_file():
        defaults.update(json.loads(path.read_text(encoding="utf-8-sig")))
    return defaults


def save_settings(base: Path, settings: dict):
    path = Path(base).resolve() / SETTINGS_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def check_settings(settings: dict):
    abi = settings.get("abi", "armeabi-v7a")
    if abi not in ("armeabi-v7a", "x86", "all"):
        raise ValueError("不支持的构建目标")
    sea = Path(settings.get("sea_xapk", "")).expanduser()
    donor = Path(settings.get("donor_apk", "")).expanduser()
    res7x = Path(settings.get("resources7x", "")).expanduser()
    supp = Path(settings.get("supplements", "")).expanduser()
    tools = Path(settings.get("tools", "")).expanduser()
    out = Path(settings.get("output", "")).expanduser()

    if not settings.get("sea_xapk") or not sea.is_file():
        raise ValueError("找不到东南亚服 2.4 主包（SEA 2.4 XAPK），请重新选择文件")
    identify_sea(sea)

    if not settings.get("donor_apk") or not donor.is_file():
        raise ValueError("找不到国服体验版 2.4 参考客户端（APK），请重新选择文件")
    identify_donor(donor)

    if not settings.get("resources7x") or not res7x.is_dir() or not (res7x / "Video").is_dir():
        raise ValueError("找不到有效的 7.x PC 资源目录（必须直接包含 Video 文件夹）")

    if not settings.get("supplements") or not supp.exists():
        raise ValueError("找不到 2018 补充资源包（BH2018-Supplements.zip），请重新选择")
    quick_check_supplements(supp)

    needed = [
        tools / "zig/zig.exe",
        tools / "ffmpeg/ffmpeg.exe",
        tools / "android/sdk/platforms/android-35/android.jar",
        tools / "android/sdk/build-tools/35.0.0/zipalign.exe",
        tools / "android/sdk/build-tools/35.0.0/lib/apksigner.jar",
        tools / "android/python311/tools/python.exe",
        tools / "android/gradle/gradle-8.9/bin/gradle.bat",
    ]
    if abi in ("x86", "all"):
        gradle = tools / "android/gradle/gradle-8.9"
        needed.extend([gradle / "init.d/bh-x86.gradle",
                       gradle / "bh-x86-maven/com/chaquo/python/target/3.11.17-0/target-3.11.17-0-x86.zip"])
    missing = [str(p) for p in needed if not p.is_file()]
    if missing:
        raise ValueError("离线工具目录缺少以下文件，请核对 BH-LOCRENASCI-Builder 基础包：\n" + "\n".join(missing))

    if not settings.get("output"):
        raise ValueError("请选择输出目录")
    return {
        "abi": abi,
        "sea_xapk": sea.resolve(),
        "donor_apk": donor.resolve(),
        "resources7x": res7x.resolve(),
        "supplements": supp.resolve(),
        "tools": tools.resolve(),
        "output": out.resolve(),
        "keystore": Path(settings["keystore"]).expanduser().resolve() if settings.get("keystore") else None,
        "key_alias": settings.get("key_alias") or "bh2018-builder",
    }
