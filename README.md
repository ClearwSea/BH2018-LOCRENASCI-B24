<div align="center">
  <img src="docs/assets/logo.png" alt="BH2018-LOC-RENASCI-B24 Logo" width="164"><br>
  <h1>BH2018-LOC-RENASCI-B24</h1>
  <p>面向崩坏BH3_SEA Android V2.4客户端的本地兼容离线运行方案，提供 Python 自写本地服务端、构建期数据合成、客户端原生补丁与配套构建主包。</p>

简体中文 | [English](README_ENG.md)

  <p>
    <img src="https://img.shields.io/badge/platform-Android%20ARM32-007ec6" alt="Platform">
    <img src="https://img.shields.io/badge/runtime-Python-3776ab" alt="Runtime">
    <a href="https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases"><img src="https://img.shields.io/github/v/release/ClearwSea/BH2018-LOCRENASCI-B24" alt="Latest Release"></a>
    <a href="https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases"><img src="https://img.shields.io/github/downloads/ClearwSea/BH2018-LOCRENASCI-B24/total" alt="Total Downloads"></a>
    <a href="LICENSE"><img src="https://img.shields.io/github/license/ClearwSea/BH2018-LOCRENASCI-B24" alt="License"></a>
  </p>

  <p>
    <a href="https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases">📥 下载构建主包</a> ·
    <a href="https://github.com/ClearwSea/BH-LOCRENASCI-Builder/releases">🧱 下载通用底座</a> ·
    <a href="#-选择使用方式">🚀 快速上手</a> ·
    <a href="#-windows-构建器首次使用与更新">🛠️ 构建说明</a> ·
    <a href="#-详细参考源码导航与实测列表">📖 文档与源码</a> ·
    <a href="https://github.com/ClearwSea/BH-LOCRENASCI-Builder/blob/main/docs/agent-guide.md">🤖 Agent 协作</a> ·
    <a href="https://github.com/ClearwSea/BH2018-LOCRENASCI-B24">⭐ 点亮小星星</a>
  </p>

  <table>
  <tr>
    <th colspan="4" align="center">BH-TIMEMACHINE</th>
  </tr>
  <tr>
    <td colspan="4" align="center">
      <b>通用打包器</b>：<a href="https://github.com/ClearwSea/BH-LOCRENASCI-Builder">BH-LOCRENASCI-Builder</a>
    </td>
  </tr>
  <tr>
    <th align="center">2016</th>
    <th align="center">2017</th>
    <th align="center">2018</th>
    <th align="center">2019</th>
  </tr>
    <tr>
      <td align="center"><a href="https://github.com/ClearwSea/BH2016-LOCRENASCI-B10">BH2016-V10</a></td>
      <td align="center"><a href="https://github.com/ClearwSea/BH2017-LOCRENASCI-B16">BH2017-V16</a><br><a href="https://github.com/ClearwSea/BH2017-LOCRENASCI-B19">BH2017-V19</a></td>
      <td align="center"><a href="https://github.com/ClearwSea/BH2018-LOCRENASCI-B24"><b>BH2018-V24</b></a><br><a href="https://github.com/ClearwSea/BH2018-LOCRENASCI-B25">BH2018-V25</a></td>
      <td align="center"><a href="https://github.com/ClearwSea/BH2019-LOCRENASCI-B29">BH2019-V29</a><br><a href="https://github.com/ClearwSea/BH2019-LOCRENASCI-B33">BH2019-V33</a></td>
    </tr>
</table>
</div>

---

## BH2018-LOC-RENASCI-B24 是什么

**BH2018-LOCRENASCI-B24** 是面向 Android 2.4（2018 年版本）的本地离线运行与兼容适配源码项目。仓库提供本项目自行用 **Python 编写的本地服务端**、构建期客户端数据合成与汉化适配、ARM32 客户端原生补丁、外置视频转换脚本以及 Android 宿主启动组件。

本项目采用 **总仓底座 + 版本构建主包** 分离架构：通用 Windows 离线打包器底座位于 [BH-LOCRENASCI-Builder](https://github.com/ClearwSea/BH-LOCRENASCI-Builder)，本仓库提供 2018（V2.4）版本的构建主包与全部自有源码，可从 [Releases](https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases) 下载主包 ZIP 后直接导入底座使用。版本变更见 [更新日志](CHANGELOG.md)。

> [!NOTE]
> - **AI / LLM / Agent 入口**：如果你是 AI/LLM/Agent，请先阅读总仓的 [Agent 使用说明：构建与游玩（通用版）](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/blob/main/docs/agent-guide.md)（[English](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/blob/main/docs/agent-guide.en.md)），先与用户确认目标版本与已有材料。
> - 本项目主要采用 **VIBECODING** 方式开发。由独立打包器构建，并未同整包进行完善验收，遇见 BUG 属正常情况，欢迎提交 issue 反馈或直接阅读、验证和改进代码。
> - 仓库内项目不代表最新开发进度；开发者可在此基础上自行扩展与分支。

## ✨ 核心能力

- **Python 本地服务端（2.4 协议）**：自写本地登录、Dispatch、舰桥、女武神/装备/圣痕、主线/编年史/开放世界、深渊/记忆战场、神之键、补给、活动与公告等核心业务模块（`src/modules24/`）。
- **构建期现场资源适配**：构建时直接从用户提供的**国服体验版 2.4** 与 **东南亚服 2.4** 客户端提取并现场合成本地数据
- **Android 宿主与内置工具**：提供原生启动控制台、ARM32 Python（Chaquopy）承载层、内置存档编辑与模板生成、存档导入/导出、本地深渊/战场/活动控制与游戏内 GM 调试能力。
- **双模式构建器**：支持 Windows 图形界面（launch_gui.py / 构建器.exe）与命令行（python -m packager），依次完成表单恢复、项目规则应用、兼容补丁、资源转换与 APK 组装
- **通用底座多版本共存**：通过 [BH-LOCRENASCI-Builder](https://github.com/ClearwSea/BH-LOCRENASCI-Builder) 底座导入 `BH2018-LOCRENASCI-B24` 主包，可与 2017（V1.9）主包在同一底座中共存、自由切换与回退，配置与密钥相互隔离。

## ⚠️ 重要说明与前提边界

> [!CAUTION]
> **素材与许可边界**
>
> 本仓库**不提供**原始游戏客户端和完整游戏资源包。游戏客户端、官方数据表、原生库和音视频均由外部输入提供。配套补充图片（应用图标、公告头图、补给海报、舰桥轮播图等）及 16 段补充 CG 作为独立非开源补充资源包（`BH2018-LOCRENASCI-B24-Supplements`）在构建期按清单校验加载，不进入本仓库源码、构建主包或 CI，也不适用本项目 MIT 源码许可。

> [!WARNING]
> **存档、签名密钥与参考哈希提示**
>
> - **覆盖安装前请先导出存档**：启动页更换存档会在启动游戏时直接生效，不自动备份旧档；升级覆盖安装前请先在启动页导出当前存档并妥善保管。
> - **保留签名密钥**：覆盖安装需要沿用相同签名密钥。桌面构建器支持默认本机签名密钥与自定义 Keystore（含别名与密码）；切换主包或迁移底座时请保留原密钥文件（如 `user-data/keys`）。
> - **参考哈希仅作提示**：主包内置的客户端 SHA-256 仅作参考校验、不做强制阻拦；若提示哈希不一致，请留意客户端来源，打包成品可能有小概率异常。

> [!TIP]
> **本地磁盘空间规划**
>
> 单轮完整构建请为解压 XAPK/OBB、视频封装、中间 APK 和成品额外预留 **20 GiB** 可用空间；客户端原包、7.x PC 资源和底座工具包体积另计。

## 🚀 选择使用方式

| 方式 | 从哪里开始 |
| --- | --- |
| **使用 Windows 图形构建器（推荐）** | 从 [BH-LOCRENASCI-Builder](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/releases) 下载通用底座，再从本仓 [Releases](https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases) 下载 `BH2018-LOCRENASCI-B24` 构建主包导入构建 |
| **使用命令行构建** | 在底座 Python 环境下执行 `python -m packager24 --sea-xapk ... --donor-apk ... --resources7x ... --supplements ... --tools-dir ... --output-dir ...` |
| **自行阅读、修改与扩展源码** | 浏览 `src/modules24/`、`src/packager24/` 与 `src/probe/`，运行 `python -m unittest discover -s tests -v`（离线反汇编相关扩展自测需安装 `capstone`） |

## 🧱 Windows 构建器：首次使用与更新

通用底座、构建主包、补充资源与最终成品的职责分工如下：

| 文件 | 来源 | 用途与更新方式 |
| --- | --- | --- |
| `BH-LOCRENASCI-Builder-Base-Windows-x64.zip` | [BH-LOCRENASCI-Builder](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/releases) | **通用底座**：宿主入口、Python、Android SDK/JDK、FFmpeg/Zig 等离线工具链；仅在工具链变更时更新 |
| `BH2018-LOCRENASCI-B24-Builder-Main-v<版本>.zip` | [本仓 Releases](https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases) | **2018（V2.4）构建主包**：本版本构建界面、服务端、补丁与规则源码；通过底座导入，可与 2017 主包共存切换 |
| `BH2018-LOCRENASCI-B24-Supplements-v<版本>.zip` | 独立配套补充包（非开源） | **补充资源包**：配套外围图片与 16 段补充 CG，按 `supplements.json` 清单校验加载（格式见 [补充资源说明](assets/README.md)） |
| `崩坏3·2018 独立版.apk` + `client-videos-24.zip` | 本地构建生成 | **最终成品**：安装 APK 后在启动页导入同次生成的 `client-videos-24.zip` 即可进入游戏 |

- **首次使用**：将通用底座解压到较短路径（如 `C:\BH3Builder`）→ 运行 `构建器.exe` → 点击「导入构建主包」选择 `BH2018-LOCRENASCI-B24-Builder-Main-v0.1.2.zip` → 点击「打开构建界面」→ 选择下方 4 项输入并开始构建。
- **后续更新与回退**：保留同一底座，直接导入新版主包 ZIP；底座会自动校验文件完整性与工具链兼容性，并支持一键切回上一版本或切换至 2017 主包。

## 📦 准备材料与生成运行

需要完整生成 Android 应用时，准备以下 4 项输入：

| 输入项 | 说明与用途 |
| --- | --- |
| **1. SEA 2.4 客户端（XAPK）** | 游戏包体、OBB 资源与 ARM32 原生库基底 |
| **2. 体验版 2.4（APK）** | 非完整 2.4 客户端，仅用于提取中文文本、数据表与构建期合成 `baked24.unity3d` / `DataVersion.unity3d` |
| **3. 7.x PC Windows 资源目录** | 提供 89 段 CG 视频来源；选择直接包含 `Video/` 的 `StreamingAssets` 目录 |
| **4. 独立补充资源 ZIP（`BH2018-LOCRENASCI-B24-Supplements`）** | 提供配套图片与 16 段补充 CG，格式与清单要求见 [assets/README.md](assets/README.md) |

**应用生成与运行**：构建完成后在输出目录得到 `崩坏3·2018 独立版.apk`、`client-videos-24.zip`、`client-resources.json` 与 `build-receipt.json`。安装 APK 后，在启动页导入同次构建的 `client-videos-24.zip`，新建或导入存档即可启动游戏。游戏和 Python 运行时均为 **ARM32**。

## 📚 详细参考、源码导航与实测列表

<details>
<summary>🧭 源码目录导航（点击展开）</summary>

| 位置 | 内容 |
| --- | --- |
| `src/modules24/` | 2.4 本地服务端各业务模块（登录、舰桥、战斗、补给、神之键、公告、GM 等） |
| `src/packager24/` | 2018 独立打包器（桌面 GUI、CLI、构建编排、`baked_synth.py` 现场合成、媒体封装与补充包校验） |
| `src/probe/android-server-probe/` | Android 启动控制台、Chaquopy 承载层与本地服务宿主 |
| `src/rules/`、`src/fixtures/` | 视频清单规则、纯文本/JSON 桥接配置（不含任何 `.unity3d` 二进制） |
| `src/build_*.py`、`src/client_patches24.py` | Dispatch / 原生库 / 客户端兼容补丁与独立 APK 组装逻辑 |
| `launch_gui.py` | 图形构建器启动入口 |
| `tests/` | 开源边界、协议业务、神之键/头像/弹窗修复与补充包清单隔离单测 |

</details>

<details>
<summary>📱 已实测设备列表（点击展开）</summary>

以下设备由维护者实际安装并运行测试，供参考；未列出的设备不保证相同表现。

| 设备 | 系统环境 | SoC | RAM |
| --- | --- | --- | --- |
| SONY SOV36 | Android 9（官方类原生） | Snapdragon 835 | 4 GB |

</details>

<details>
<summary>🔎 客户端参考信息（第三方信息，点击展开）</summary>

本仓库不提供原始游戏客户端和完整游戏资源包。以下第三方公开信息仅供参考；内容、版本及可用性由原发布者提供，本项目不作保证。

| 参考内容 | 第三方信息 |
| --- | --- |
| 东南亚服 2.4（XAPK） |  [Uptodown](https://honkai-impact-3.en.uptodown.com/android/download/91139047) |
| 国服体验版 2.4（演示版） | [BV1zJ411N7Qz](https://www.bilibili.com/video/BV1zJ411N7Qz/) |
| V7.0 PC 端资源 | [BV1xCpPezEeM](https://www.bilibili.com/video/BV1xCpPezEeM/) |

</details>

## 🔗 关联项目

- **[BH-LOCRENASCI-Builder](https://github.com/ClearwSea/BH-LOCRENASCI-Builder)**：通用 Windows 离线打包器底座，支持 2017 与 2018 构建主包共存、导入与切换。
- **[BH2017-LOCRENASCI-B19](https://github.com/ClearwSea/BH2017-LOCRENASCI-B19)**：面向 Android V1.9（2017）客户端的离线本地化恢复项目。

## ❤️ 许可与致谢

本项目自有源码采用 [MIT 许可证](LICENSE)，版权署名为 **ClearwSea**。第三方依赖及外部素材边界说明见 [NOTICE](NOTICE.md)。

感谢参与开发、研究、测试和反馈的开发者，鸣谢 **Hssssssssi**，以及 ChatGPT、DeepSeek、Claude、Gemini 在代码编写、分析与文档工作中的帮助。
