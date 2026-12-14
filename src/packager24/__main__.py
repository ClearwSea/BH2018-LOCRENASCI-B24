"""CLI entry point for BH2018 packager."""
import argparse
from pathlib import Path
from .build import build


def main():
    p = argparse.ArgumentParser(description="构建崩坏3·2018 独立版 APK 与配套外置视频资源包")
    p.add_argument("--sea-xapk", type=Path, required=True, help="东南亚服 2.4 XAPK（主包）")
    p.add_argument("--donor-apk", type=Path, required=True, help="国服体验版 2.4 APK（参考客户端，非完整 2.4）")
    p.add_argument("--resources7x", type=Path, required=True, help="7.x PC StreamingAssets 目录（需直接包含 Video/）")
    p.add_argument("--supplements", type=Path, required=True, help="BH2018 补充资源包 ZIP 或目录")
    p.add_argument("--tools-dir", type=Path, required=True, help="BH-LOCRENASCI-Builder 离线工具目录 (tools/)")
    p.add_argument("--output-dir", type=Path, required=True, help="输出目录（须为空或新建）")
    p.add_argument("--keys-dir", type=Path, help="自动生成/复用本地签名密钥的目录")
    p.add_argument("--keystore", type=Path, help="自定义签名密钥 (.jks/.p12)")
    p.add_argument("--key-alias", default="bh2018-builder")
    p.add_argument("--key-password", default=None)
    p.add_argument("--abi", choices=("armeabi-v7a", "x86", "all"), default="armeabi-v7a")
    args = p.parse_args()
    build(
        abi=args.abi, sea_xapk=args.sea_xapk,
        donor_apk=args.donor_apk,
        resources7x=args.resources7x,
        supplements=args.supplements,
        tools_dir=args.tools_dir,
        output_dir=args.output_dir,
        keys_dir=args.keys_dir,
        keystore=args.keystore,
        key_alias=args.key_alias,
        key_password=args.key_password,
    )


if __name__ == "__main__":
    main()
