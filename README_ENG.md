<div align="center">
  <img src="docs/assets/logo.png" alt="BH2018-LOC-RENASCI-B24 Logo" width="164"><br>
  <h1>BH2018-LOC-RENASCI-B24</h1>
  <p>Local compatible offline solution for Honkai Impact 3rd SEA Android V2.4 (2018), featuring a Python local server, build-time data synthesis, native client patches, and builder main package.</p>

[简体中文](README.md) | English

  <p>
    <img src="https://img.shields.io/badge/platform-Android%20ARM32-007ec6" alt="Platform">
    <img src="https://img.shields.io/badge/runtime-Python-3776ab" alt="Runtime">
    <a href="https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases"><img src="https://img.shields.io/github/v/release/ClearwSea/BH2018-LOCRENASCI-B24" alt="Latest Release"></a>
    <a href="https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases"><img src="https://img.shields.io/github/downloads/ClearwSea/BH2018-LOCRENASCI-B24/total" alt="Total Downloads"></a>
    <a href="LICENSE"><img src="https://img.shields.io/github/license/ClearwSea/BH2018-LOCRENASCI-B24" alt="License"></a>
  </p>

  <p>
    <a href="https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases">📥 Download Main Package</a> ·
    <a href="https://github.com/ClearwSea/BH-LOCRENASCI-Builder/releases">🧱 Download Universal Base</a> ·
    <a href="#quick-start">🚀 Quick Start</a> ·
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
> - Original game clients and official assets are **not** included in this repository. Supplemental resources (`BH2018-LOCRENASCI-B24-Supplements-v0.1.2.zip`) are provided separately in Releases and are excluded from the MIT license. See [NOTICE.md](NOTICE.md).

## Overview

**BH2018-LOC-RENASCI-B24** provides an offline local-server implementation for Honkai Impact 3rd SEA Android V2.4 (2018), including a self-written Python local server, build-time Unity asset synthesis (`baked24.unity3d` / `DataVersion.unity3d`), native Android launcher, built-in Save Editor, and in-game GM overlay.

## Quick Start

1. Download the universal Windows x64 builder base from [BH-LOCRENASCI-Builder Releases](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/releases) (`BH-LOCRENASCI-Builder-Base-Windows-x64.zip`) and extract it to a short path (e.g., `C:\BH3Builder`).
2. Download `BH2018-LOCRENASCI-B24-Builder-Main-v0.1.2.zip` and `BH2018-LOCRENASCI-B24-Supplements-v0.1.2.zip` from [BH2018-LOCRENASCI-B24 Releases](https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases).
3. Launch `构建器.exe`, import the 2018 main package ZIP, then select your inputs:

| Required Input | Purpose |
| --- | --- |
| **SEA 2.4 Client (XAPK)** | Base Android V2.4 client, OBB, and native libraries |
| **CN Trial 2.4 Client (APK)** | Supplies Chinese localization and build-time data synthesis |
| **7.x PC Windows `StreamingAssets`** | Direct folder containing `Audio/` and `Video/` for voice & CG transcoding |
| **Supplemental Pack (`BH2018-LOCRENASCI-B24-Supplements-v0.1.2.zip`)** | Supplemental UI images and legacy CGs (excluded from MIT license) |

4. Build to produce `崩坏3·2018 独立版.apk` and `client-videos-24.zip`. Install the APK on a compatible **ARM32** Android device, pick the **same-build** `client-videos-24.zip` in the launcher, create or import a save in the built-in Save Editor, and log in offline.

## License

Project-owned source code is licensed under [MIT](LICENSE). Game clients, official tables, media, and supplemental packs remain the property of their respective rights holders. See [NOTICE.md](NOTICE.md) and [CHANGELOG.md](CHANGELOG.md).
