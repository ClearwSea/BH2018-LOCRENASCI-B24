"""External supplements ZIP/directory loader & SHA-256 verifier for BH2018."""
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

SUPPORTED_KIND = "bh2018-locrenasci-external-supplements"
SUPPLY_THEMES = (
    "E01", "E02", "E03", "E04", "E05", "E06", "E07", "E08", "E09", "E10", "E11",
    "P01", "P02", "P03", "P04", "P05", "P06", "P07", "P08", "P09", "P10", "P11", "P12", "P13", "P14",
)
REQUIRED_STATIC = (
    "images/launcher/app-icon.png",
    "images/announcement/announcement.png",
    "images/bridge/bridge1.png",
    "images/bridge/bridge2.jpg",
    "ui/launcher-hero-bg.png",
    "ui/artwork.zip",
    "ui/prototype-data.json",
    "ui/story-data.json",
    "gal_asb/manifest.json",
)


class SupplementsBundle:
    """Read-only verified handle over BH2018-Supplements.zip or an extracted directory."""

    def __init__(self, path):
        self.path = Path(path).resolve()
        self._zip = None
        if self.path.is_file():
            self._zip = ZipFile(self.path, "r")
        elif not self.path.is_dir():
            raise FileNotFoundError(f"找不到补充资源包：{self.path}")
        self.manifest = self._load_and_verify()

    def close(self):
        if self._zip is not None:
            self._zip.close()
            self._zip = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _local(self, rel):
        path = (self.path / rel).resolve()
        if not path.is_relative_to(self.path.resolve()):
            raise ValueError('补充包文件超出目录')
        return path

    def _raw_exists(self, relpath: str) -> bool:
        rel = relpath.replace("\\", "/")
        if self._zip is not None:
            return rel in self._zip.namelist()
        return self._local(rel).is_file()

    def _raw_read_bytes(self, relpath: str) -> bytes:
        rel = relpath.replace("\\", "/")
        if self._zip is not None:
            return self._zip.read(rel)
        return self._local(rel).read_bytes()

    def exists(self, relpath: str) -> bool:
        rel = relpath.replace("\\", "/")
        allowed = getattr(self, "_allowed_paths", None)
        if allowed is not None and rel not in allowed:
            return False
        return self._raw_exists(rel)

    def read_bytes(self, relpath: str) -> bytes:
        rel = relpath.replace("\\", "/")
        allowed = getattr(self, "_allowed_paths", None)
        if allowed is not None and rel not in allowed:
            raise KeyError(f"补充资源包清单未授权读取该路径：{rel}")
        return self._raw_read_bytes(rel)

    def _load_and_verify(self):
        if not self._raw_exists("supplements.json"):
            raise ValueError("补充资源包缺少 supplements.json，请重新选择配套的 BH2018-Supplements.zip")
        manifest = json.loads(self._raw_read_bytes("supplements.json").decode("utf-8"))
        if manifest.get("schema") != 1 or manifest.get("kind") != SUPPORTED_KIND:
            raise ValueError("补充资源包格式不受支持，请选择 BH2018 配套补充资源包")
        files = manifest.get("files")
        if not isinstance(files, list) or not files:
            raise ValueError("supplements.json 文件清单为空或损坏")
        by_path = {}
        for row in files:
            rel = row["path"]
            if not isinstance(rel, str) or any(c in rel for c in (chr(92), ':')) or any(
                    part in ('', '.', '..') for part in rel.split('/')):
                raise ValueError('补充包清单路径无效')
            if rel in by_path:
                raise ValueError(f"supplements.json 存在重复路径：{rel}")
            by_path[rel] = row
        for req in REQUIRED_STATIC:
            if req not in by_path:
                raise ValueError(f"补充资源包缺少必要文件：{req}")
        for theme in SUPPLY_THEMES:
            rel = f"images/supply/{theme}.png"
            if rel not in by_path:
                raise ValueError(f"补充资源包缺少补给海报：{rel}")
        # Verify every listed file's size and SHA-256
        for rel, row in by_path.items():
            if not self.exists(rel):
                raise ValueError(f"补充资源包缺失文件：{rel}")
            raw = self.read_bytes(rel)
            if len(raw) != row["size"] or hashlib.sha256(raw).hexdigest() != row["sha256"]:
                raise ValueError(f"补充资源包文件校验失败：{rel}")
        self._allowed_paths = {row["path"].replace("\\", "/") for row in manifest["files"]}
        return manifest


def quick_check_supplements(path) -> dict:
    """Fast structural validation for GUI pre-check before starting a long build."""
    p = Path(path)
    if p.is_file():
        with ZipFile(p) as z:
            names = set(z.namelist())
            if "supplements.json" not in names:
                raise ValueError("所选补充资源包缺少 supplements.json")
            manifest = json.loads(z.read("supplements.json").decode("utf-8"))
    elif p.is_dir():
        mp = p / "supplements.json"
        if not mp.is_file():
            raise ValueError("所选补充资源目录缺少 supplements.json")
        manifest = json.loads(mp.read_text(encoding="utf-8"))
        names = {x.relative_to(p).as_posix() for x in p.rglob("*") if x.is_file()}
    else:
        raise ValueError("找不到补充资源包，请重新选择")
    if manifest.get("schema") != 1 or manifest.get("kind") != SUPPORTED_KIND:
        raise ValueError("所选补充资源包不是 BH2018 格式（kind 不匹配）")
    for req in REQUIRED_STATIC:
        if req not in names:
            raise ValueError(f"补充资源包缺少必要文件：{req}")
    return manifest
