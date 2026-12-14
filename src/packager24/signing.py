"""User keystore management (auto-generate & reuse in user-data/keys) and APK signing."""
import json
import os
import secrets
import subprocess
from pathlib import Path


def ensure_local_keystore(keys_dir: Path, java_home: Path, alias: str = "bh2018-builder"):
    """Auto-generate and persist a reusable local signing keystore under user-data/keys."""
    keys_dir = Path(keys_dir).resolve()
    keys_dir.mkdir(parents=True, exist_ok=True)
    ks_path = keys_dir / "bh2018-release.jks"
    meta_path = keys_dir / "bh2018-release.meta.json"
    if ks_path.is_file() and meta_path.is_file():
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        return ks_path, meta["alias"], meta["password"]
    password = secrets.token_urlsafe(24)
    keytool = java_home / "bin" / ("keytool.exe" if os.name == "nt" else "keytool")
    if not keytool.is_file():
        raise FileNotFoundError(f"找不到 keytool：{keytool}")
    subprocess.run(
        [
            str(keytool),
            "-genkeypair",
            "-v",
            "-keystore",
            str(ks_path),
            "-storetype",
            "PKCS12",
            "-alias",
            alias,
            "-keyalg",
            "RSA",
            "-keysize",
            "2048",
            "-validity",
            "10000",
            "-storepass",
            password,
            "-keypass",
            password,
            "-dname",
            "CN=BH2018 Local Builder, OU=Offline, O=BH-LOCRENASCI, C=CN",
        ],
        check=True,
        capture_output=True,
    )
    meta_path.write_text(
        json.dumps({"alias": alias, "password": password}, indent=2) + "\n",
        encoding="utf-8",
    )
    return ks_path, alias, password


def zipalign_and_sign(unsigned_apk: Path, temp_dir: Path, final_apk: Path, android_root: Path, ks_path: Path, alias: str, password: str):
    """Run zipalign + apksigner v1/v2/v3 and verify all schemes."""
    java = next((android_root / "jdk").glob("*/bin/java.exe"))
    build_tools = android_root / "sdk" / "build-tools" / "35.0.0"
    zipalign = build_tools / "zipalign.exe"
    apksigner = build_tools / "lib" / "apksigner.jar"
    aligned = temp_dir / "aligned.apk"
    if aligned.exists():
        aligned.unlink()
    subprocess.run([str(zipalign), "-f", "-p", "4", str(unsigned_apk), str(aligned)], check=True)
    subprocess.run([str(zipalign), "-c", "-p", "4", str(aligned)], check=True)
    subprocess.run(
        [
            str(java),
            "-jar",
            str(apksigner),
            "sign",
            "--ks",
            str(ks_path),
            "--ks-key-alias",
            alias,
            "--ks-pass",
            f"pass:{password}",
            "--key-pass",
            f"pass:{password}",
            "--v1-signing-enabled",
            "true",
            "--v2-signing-enabled",
            "true",
            "--v3-signing-enabled",
            "true",
            "--out",
            str(final_apk),
            str(aligned),
        ],
        check=True,
    )
    ver = subprocess.run(
        [str(java), "-jar", str(apksigner), "verify", "--min-sdk-version", "23", "--verbose", str(final_apk)],
        check=True,
        capture_output=True,
    ).stdout.decode("utf-8", errors="replace")
    for scheme in (1, 2, 3):
        if f"Verified using v{scheme} scheme" not in ver or f": true" not in ver.split(f"Verified using v{scheme} scheme", 1)[1].splitlines()[0]:
            raise ValueError(f"v{scheme} signature verification failed")
    return ver
