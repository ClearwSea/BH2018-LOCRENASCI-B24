<div align="center">
  <img src="docs/assets/logo.png" alt="BH2018-LOC-RENASCI-B24 Logo" width="164"><br>
  <h1>BH2018-LOC-RENASCI-B24</h1>
  <p>Local compatible offline solution for Honkai Impact 3rd SEA Android V2.4 (2018), featuring a Python local server, build-time data synthesis, native client patches, and builder main package.</p>

[简体中文](README.md) | English

  <p>
    <img src="https://img.shields.io/badge/platform-Android%20ARM32%20%2B%20x86-007ec6" alt="Platform">
    <img src="https://img.shields.io/badge/runtime-Python-3776ab" alt="Runtime">
    <a href="https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases/latest"><img src="https://img.shields.io/github/v/release/ClearwSea/BH2018-LOCRENASCI-B24" alt="Latest Release"></a>
    <a href="https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases/latest"><img src="https://img.shields.io/github/downloads/ClearwSea/BH2018-LOCRENASCI-B24/total" alt="Total Downloads"></a>
    <a href="LICENSE"><img src="https://img.shields.io/github/license/ClearwSea/BH2018-LOCRENASCI-B24" alt="License"></a>
  </p>

  <p>
    <a href="https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases/latest">📥 Download Main Package</a> ·
    <a href="https://github.com/ClearwSea/BH-LOCRENASCI-Builder/releases/latest">🧱 Download Universal Base</a> ·
    <a href="#quick-start">🚀 Quick Start</a> ·
    <a href="#build">🛠️ Build Instructions</a> ·
    <a href="#tested-devices">📱 Will It Run on My Device?</a> ·
    <a href="#source">📖 Docs &amp; Source</a> ·
    <a href="https://github.com/ClearwSea/BH-LOCRENASCI-Builder/blob/main/docs/agent-guide.en.md">🤖 Agent Guide</a>
  </p>

  <table>
    <tr><th colspan="4" align="center">BH-TIMEMACHINE</th></tr>
    <tr><td colspan="4" align="center"><b>Universal Builder</b>: <a href="https://github.com/ClearwSea/BH-LOCRENASCI-Builder">BH-LOCRENASCI-Builder</a></td></tr>
    <tr><th align="center">2016</th><th align="center">2017</th><th align="center">2018</th><th align="center">2019</th></tr>
    <tr>
      <td align="center"><a href="https://github.com/ClearwSea/BH2016-LOCRENASCI-B10">BH2016-V10</a></td>
      <td align="center"><a href="https://github.com/ClearwSea/BH2017-LOCRENASCI-B16">BH2017-V16</a><br><a href="https://github.com/ClearwSea/BH2017-LOCRENASCI-B19">BH2017-V19</a></td>
      <td align="center"><a href="https://github.com/ClearwSea/BH2018-LOCRENASCI-B24"><b>BH2018-V24</b></a><br><a href="https://github.com/ClearwSea/BH2018-LOCRENASCI-B25">BH2018-V25</a></td>
      <td align="center"><a href="https://github.com/ClearwSea/BH2019-LOCRENASCI-B29">BH2019-V29</a><br><a href="https://github.com/ClearwSea/BH2019-LOCRENASCI-B33">BH2019-V33</a></td>
    </tr>
  </table>
</div>

---

> [!NOTE]
> - **AI / LLM / Agent Entry**: Please read the [Universal Agent Guide (English)](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/blob/main/docs/agent-guide.en.md) ([简体中文](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/blob/main/docs/agent-guide.md)) first. Always confirm with the user which version they want to play and which files they already have.
> - Supply the original clients and PC assets separately. The supplemental ZIP on the B24 release page is outside the MIT license. See [NOTICE.md](NOTICE.md).

## Overview

Build an offline Android client for the 2018 SEA 2.4 game. The game and its Python server run on the same device. Choose **A32** for phones or **X86** for compatible emulators (experimental). The launcher checks compatibility and supports save import, export and editing. In-game GM can find materials by name or ID. Gameplay includes stigmata refinement and enhancement, base and dorm management, the training room, Abyss, Memorial Arena and Sakura Samsara adventures and weekly scoring.

## Quick Start

1. Check the minimum builder requirement in the [latest B24 release](https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases/latest). Download `BH-LOCRENASCI-Builder-Base-Windows-x64.zip` from the [latest builder release](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/releases/latest) and extract it to a short path such as `C:\BH3Builder`.
2. Get `B24-Builder-Main-*.zip` and `BH2018-LOCRENASCI-B24-Supplements-*.zip` from the [latest B24 release](https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases/latest). Verify each ZIP against the corresponding release’s `SHA256SUMS.txt`. Main and supplement versions can differ. Reuse the supplement if its hash matches.
3. Run `构建器.exe`, click **导入构建主包** to import the main ZIP, then **打开构建界面**. Select the four inputs below.

| Required Input | Purpose |
| --- | --- |
| **SEA 2.4 Client (XAPK)** | Base Android V2.4 client, OBB, and native libraries |
| **CN Trial 2.4 Client (APK)** | Supplies Chinese localization and build-time data synthesis |
| **7.x PC Windows `StreamingAssets`** | Select the folder directly containing `Video/` for CG conversion |
| **Supplemental ZIP** | Select the downloaded supplement for additional images and CGs |

### Which files should I download?

1. Get the **SEA 2.4 XAPK** with expansion data from [Uptodown](https://honkai-impact-3.en.uptodown.com/android/download/91139047). Also get the **CN 2.4 demo APK** from the Baidu share in the [demo description](https://www.bilibili.com/video/BV1zJ411N7Qz/). Select both client files directly in the builder.
2. See the [7.0 video description](https://www.bilibili.com/video/BV1xCpPezEeM/) for share links and access codes. On Tianyi download only `bh3_7.0.zip` (about **35.35 GiB**). Skip the Word tutorial. Xunlei may differ. No need to install or run 7.0 or configure nginx.
3. Find `BH3_Data/StreamingAssets` inside the archive. Keep only `Video/*.usm` (about 6.24 GiB in our sample). Skip `Audio`. Preserve the folder layout and select **`StreamingAssets`** in the builder. If loose folders are available, download just these inputs.
4. Allow extra space for extraction and the build. For split archives download all matching volumes and extract from the first. If unsure, send the agent filenames and sizes or a screenshot with account details hidden.

<a id="build"></a>

## Choose a build target

| Builder option | CLI argument | APK output |
| --- | --- | --- |
| A32 手机 (phone) | `--abi armeabi-v7a` (default) | `崩坏3·2018 独立版.apk` |
| X86 模拟器 (experimental) | `--abi x86` | `B24-X86.apk` |
| 全部构建 (both) | `--abi all` | `B24-A32.apk` and `B24-X86.apk` |

Both APKs share one `client-videos-24.zip` containing the OBB and CGs. Check `build-receipt.json` for the result of each build. For CLI help, run `python -m packager24 --help` with the builder dependencies and `src/` on the Python import path. Set `--keys-dir` to a persistent folder to reuse automatic signing keys. The CLI defaults to `_keys/` inside the output directory. The GUI uses `user-data/keys/` under the builder base.

## Install and update

1. Choose A32 for phones with 32-bit ARM support or working system translation. X86 requires an emulator that runs 32-bit x86 apps.
2. Before upgrading or switching builds, export the save outside the app and keep the original signing key. Back up and migrate `user-data/` when replacing the builder. Rebuild and install the APK to update the game.
3. Check the launcher’s `[A32]` or `[X86]` label. If compatibility warnings appear, verify the selected build before proceeding. Keep your save and avoid uninstalling or clearing app data.
4. Starting with v0.2.7, the launcher backs up the current save before switching and rotates the latest 20 new automatic backups. Older backups and manual exports are preserved. Export a separate copy before upgrading or uninstalling. For downgrades, use that original copy because earlier releases cannot read compressed histories.
5. On first launch, import the **same-build** `client-videos-24.zip` without extracting it. Create or import a save in the Save Editor and log in offline. If LDPlayer shows phone verification, confirm, deny the Android phone permission, then confirm the in-game prompt.

[Report issues](https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/issues) with the full launcher version and architecture, device or emulator version, Android version, reproduction steps and screenshots.

<a id="tested-devices"></a>

## 📱 Will It Run on My Device?

### Phone or emulator?

Choose **A32** for phones that run 32-bit ARM apps. Choose **X86** (experimental) for emulators that run 32-bit x86 apps.

### Tested Android phones

| Phone | OS | Processor | RAM | Target |
| --- | --- | --- | --- | --- |
| Sony SOV36 | Android 9 | Snapdragon 835 | 4 GB | A32 |

### Tested emulators

| Emulator | OS | Target | Coverage |
| --- | --- | --- | --- |
| LDPlayer 9.5.39.0 | Android 9 | X86 | Upgrade and smoke tests |

Upgrade tests covered existing saves, notices, equipment lists and GM search. Other gameplay remains unverified.

### What if my device isn’t listed?

Check whether your system can install Android APKs and run 32-bit ARM apps natively or through translation. The brand or a 64-bit label alone cannot tell you. On a 64-bit-only system without working translation, try a listed emulator.

<a id="source"></a>

## Documentation and Source

[Source code](src/) · [Build tools](src/packager24/) · [Changelog](CHANGELOG.md)

## License

Project-owned source code is licensed under [MIT](LICENSE). Game clients, official tables, media, and supplemental packs remain the property of their respective rights holders. See [NOTICE.md](NOTICE.md) and [CHANGELOG.md](CHANGELOG.md).
