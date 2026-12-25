<div align="center">
  <img src="docs/assets/logo.png" alt="BH2018-LOC-RENASCI-B24 Logo" width="164"><br>
  <h1>BH2018-LOC-RENASCI-B24</h1>
  <p>面向崩坏BH3_SEA Android V2.4客户端的本地兼容离线运行方案，提供 Python 自写本地服务端、构建期数据合成、客户端原生补丁与配套构建主包。</p>

简体中文 | [English](README_ENG.md)

  <p>
    <img src="https://img.shields.io/badge/platform-Android%20ARM32%20%2B%20x86-007ec6" alt="Platform">
    <img src="https://img.shields.io/badge/runtime-Python-3776ab" alt="Runtime">
    <a href="https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases/latest"><img src="https://img.shields.io/github/v/release/ClearwSea/BH2018-LOCRENASCI-B24" alt="Latest Release"></a>
    <a href="https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases/latest"><img src="https://img.shields.io/github/downloads/ClearwSea/BH2018-LOCRENASCI-B24/total" alt="Total Downloads"></a>
    <a href="LICENSE"><img src="https://img.shields.io/github/license/ClearwSea/BH2018-LOCRENASCI-B24" alt="License"></a>
  </p>

  <p>
    <a href="https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases/latest">📥 下载构建主包</a> ·
    <a href="https://github.com/ClearwSea/BH-LOCRENASCI-Builder/releases/latest">🧱 下载通用底座</a> ·
    <a href="#-选择使用方式">🚀 快速上手</a> ·
    <a href="#-windows-构建器首次使用与更新">🛠️ 构建说明</a> ·
    <a href="#tested-devices">📱 什么设备能玩？</a> ·
    <a href="#source">📖 文档与源码</a> ·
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

**BH2018-LOCRENASCI-B24** 面向《崩坏3》2018 年东南亚服 Android 2.4 客户端。你可以在 Windows 上构建手机用的 **A32** 版或模拟器用的 **X86** 版（实验性）。游戏和内置 Python 本地服务都在 Android 设备上运行。

本项目采用 **总仓底座 + 版本构建主包** 分离架构：通用 Windows 离线打包器底座位于 [BH-LOCRENASCI-Builder](https://github.com/ClearwSea/BH-LOCRENASCI-Builder)，本仓库提供 2018（V2.4）版本的构建主包与全部自有源码，可从 [Releases](https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases/latest) 下载主包 ZIP 后直接导入底座使用。版本变更见 [更新日志](CHANGELOG.md)。

> [!NOTE]
> - **AI / LLM / Agent 入口**：如果你是 AI/LLM/Agent，请先阅读总仓的 [Agent 使用说明：构建与游玩（通用版）](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/blob/main/docs/agent-guide.md)（[English](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/blob/main/docs/agent-guide.en.md)），先与用户确认目标版本与已有材料。
> - 项目主要采用 **VIBECODING** 方式开发。实测范围见下方设备列表，部分玩法仍在完善。
> - 遇到异常请[提交 Issue](https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/issues)，附启动页完整版本号（含架构）、设备或模拟器版本、Android 版本、复现步骤和截图。

## ✨ 核心能力

- **Python 本地服务端（2.4 协议）**：自写本地登录、Dispatch、舰桥、女武神/装备/圣痕、主线/编年史/开放世界、深渊/记忆战场、神之键、补给、活动与公告等核心业务模块（`src/modules24/`）。
- **构建期现场资源适配**：构建时直接从用户提供的**国服体验版 2.4** 与 **东南亚服 2.4** 客户端提取并现场合成本地数据
- **Android 启动页与内置工具**：检查架构兼容性，支持存档编辑、导入和导出，可调整本地深渊、战场与活动。游戏内 GM 支持按材料原名或编号搜索。
- **玩法与养成**：支持圣痕词缀洗炼和强化、基地与宿舍、虚拟训练场，以及樱色轮回的冒险委托、采集、料理、伙伴培养和周评价。
- **图形界面与命令行**：可选择「A32 手机」「X86 模拟器」或「全部构建」。两种架构使用同一套输入材料。
- **通用底座多版本共存**：通过 [BH-LOCRENASCI-Builder](https://github.com/ClearwSea/BH-LOCRENASCI-Builder) 底座导入 `BH2018-LOCRENASCI-B24` 主包，可与 2017（V1.9）主包在同一底座中共存、自由切换与回退，配置与密钥相互隔离。

## ⚠️ 重要说明与前提边界

> [!CAUTION]
> **素材与许可边界**
>
> 本仓库**不提供**原始游戏客户端和完整游戏资源包。游戏客户端、官方数据表、原生库和音视频均由外部输入提供。配套补充图片（应用图标、公告头图、补给海报、舰桥轮播图等）及 16 段补充 CG 作为独立非开源补充资源包（`BH2018-LOCRENASCI-B24-Supplements`）在构建期按清单校验加载，不进入本仓库源码、构建主包或 CI，也不适用本项目 MIT 源码许可。

> [!WARNING]
> **存档、签名密钥与参考哈希提示**
>
> - **覆盖安装前请先导出存档**。自 v0.2.7 起，启动器会在切换前备份已有存档，轮换最近 20 份新版自动备份，保留旧版备份和手动导出。自动备份位于应用目录，卸载前请另行导出。
> - **存档兼容性**。v0.2.7 能读取原有存档，较长的结算、补给、订单和 GM 记录会在保存时无损压缩。旧版程序无法识别压缩记录。回退请使用升级前导出的副本。
> - **保留签名密钥**：覆盖安装需要沿用相同签名密钥。桌面构建器支持默认本机签名密钥与自定义 Keystore（含别名与密码）；切换主包或迁移底座时请保留原密钥文件（如 `user-data/keys`）。
> - **参考哈希仅作提示**：主包内置的客户端 SHA-256 仅作参考校验、不做强制阻拦；若提示哈希不一致，请留意客户端来源，打包成品可能有小概率异常。

> [!TIP]
> **本地磁盘空间规划**
>
> 单轮完整构建请为解压 XAPK/OBB、视频封装、中间 APK 和成品额外预留 **20 GiB** 可用空间；客户端原包、7.x PC 资源和底座工具包体积另计。

## 🚀 选择使用方式

| 方式 | 从哪里开始 |
| --- | --- |
| **Windows 图形构建器（推荐）** | 下载[最新通用底座](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/releases/latest)和 [B24 最新发布](https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases/latest)中的构建主包、补充资源包。先核对发布页的底座要求。 |
| **命令行构建** | 在支持底座依赖且可导入 `src/` 下模块的 Python 环境运行 `python -m packager24 --help`。架构和签名选项见下文。 |
| **自行阅读、修改与扩展源码** | 浏览 `src/modules24/`、`src/packager24/` 与 `src/probe/`，运行 `python -m unittest discover -s tests -v`（离线反汇编相关扩展自测需安装 `capstone`） |

## 🧱 Windows 构建器：首次使用与更新

通用底座、构建主包、补充资源与最终成品的职责分工如下：

| 文件 | 来源 | 用途与更新方式 |
| --- | --- | --- |
| `BH-LOCRENASCI-Builder-Base-Windows-x64.zip` | [通用底座最新发布](https://github.com/ClearwSea/BH-LOCRENASCI-Builder/releases/latest) | 解压后运行 `构建器.exe`。已有底座须满足 B24 发布页的最低要求。 |
| `B24-Builder-Main-*.zip` | [B24 最新发布](https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases/latest) | 导入底座，提供构建界面、服务端、补丁与规则。 |
| `BH2018-LOCRENASCI-B24-Supplements-*.zip` | [B24 最新发布](https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases/latest) | 在构建界面选择，包含配套图片和补充 CG。详见[资源说明](assets/README.md)。 |
| `SHA256SUMS.txt` | 各自发布页 | 用对应仓库的校验表核对 ZIP。主包与补充包可使用不同版本号，已有补充包的哈希一致即可复用。 |

- **首次使用**：将底座解压到短路径（如 `C:\BH3Builder`），运行 `构建器.exe`，点击「导入构建主包」，选择 B24 主包 ZIP，再点击「打开构建界面」。
- **更新与回退**：可在兼容的底座中切换主包或恢复上一版。更换底座时先备份并迁移 `user-data/`。更新电脑上的构建器后，还需重新构建 APK 并在设备上覆盖安装。

## 📦 准备材料与生成运行

需要完整生成 Android 应用时，准备以下 4 项输入：

| 输入项 | 说明与用途 |
| --- | --- |
| **1. SEA 2.4 客户端（XAPK）** | 提供游戏包体、OBB 数据与对应架构的原生库 |
| **2. 体验版 2.4（APK）** | 非完整 2.4 客户端，仅用于提取中文文本、数据表与构建期合成 `baked24.unity3d` / `DataVersion.unity3d` |
| **3. 7.x PC Windows 资源目录** | 提供 89 段 CG 视频来源；选择直接包含 `Video/` 的 `StreamingAssets` 目录 |
| **4. 独立补充资源 ZIP（`BH2018-LOCRENASCI-B24-Supplements`）** | 提供配套图片与 16 段补充 CG，格式与清单要求见 [assets/README.md](assets/README.md) |

### 网盘里这么多文件，我应该下载哪些？

1. 从 [Uptodown](https://honkai-impact-3.en.uptodown.com/android/download/91139047) 取含扩展数据的 **东南亚服 2.4 XAPK**。再从[演示版视频简介](https://www.bilibili.com/video/BV1zJ411N7Qz/)的百度分享取 **国服 2.4 演示版 APK**。这两个客户端文件直接交给构建器。
2. 打开 [7.0 视频简介](https://www.bilibili.com/video/BV1xCpPezEeM/)获取分享入口和访问码。天翼云盘只需 `bh3_7.0.zip`（约 **35.35 GiB**），跳过 Word 教程。迅雷目录可能不同。无需安装或运行 7.0，也不用配置 nginx。
3. 在压缩包内找 `BH3_Data/StreamingAssets`。只取 `Video/*.usm`（本地样本约 6.24 GiB），跳过 `Audio`。保留层级，构建器选择 **`StreamingAssets`** 这一层。网盘若直接提供文件夹，可只下载上述部分。
4. 整包下载时，另留解压和构建空间。若遇分卷，下载同一套全部分卷，从第一卷解压。目录不同或拿不准时，先把文件名和大小或遮住账号的截图发给 Agent。

### 选择构建目标

| 界面选项 | 命令行参数 | 输出目录中的 APK |
| --- | --- | --- |
| A32 手机 | `--abi armeabi-v7a`（默认） | `崩坏3·2018 独立版.apk` |
| X86 模拟器（实验性） | `--abi x86` | `B24-X86.apk` |
| 全部构建 | `--abi all` | `B24-A32.apk` 和 `B24-X86.apk` |

「全部构建」的两个 APK 共用同次生成的 `client-videos-24.zip`（含主游戏 OBB 和 CG）。根目录的 `build-receipt.json` 汇总两个目标的结果，分架构回执和资源清单分别在 `A32/`、`X86/` 下。

命令行构建时指定新的空输出目录。若使用自动签名，请用 `--keys-dir` 指向固定的密钥目录。省略时密钥默认保存在本次输出目录的 `_keys/` 下。沿用图形界面的密钥时指定底座的 `user-data/keys/`。

### 安装与首次启动

1. 手机需支持 32 位 ARM 应用或具备可用的系统转译层。模拟器请选择支持 **32 位 x86** 的环境。把对应 APK 和同次生成的 `client-videos-24.zip` 传到设备。
2. 安装后核对启动页的 `[A32]` 或 `[X86]` 标识。若出现架构不匹配提示，先导出存档再换包，勿直接卸载或清除数据。系统也可能在安装阶段拒绝不兼容的 APK。
3. 首次使用时在启动页导入 `client-videos-24.zip`，无需解压。通过「存档编辑」新建存档或导入已有存档，再开始游戏。
4. 雷电模拟器如出现「手机验证」，点击「确定」，在系统电话权限弹窗选择「拒绝」，再点击游戏提示中的「确定」。

<a id="tested-devices"></a>

## 📱 什么设备能玩？

### 手机还是模拟器？

手机能运行 32 位 ARM 应用就选 **A32**。模拟器支持 32 位 x86 应用就选 **X86**（实验性）。

### 已实测的安卓手机

| 手机 | 系统 | 处理器 | 内存 | 运行方式 |
| --- | --- | --- | --- | --- |
| Sony SOV36 | Android 9 | Snapdragon 835 | 4 GB | A32 |

### 已实测的模拟器

| 模拟器 | 系统 | 构建目标 | 测试范围 |
| --- | --- | --- | --- |
| 雷电模拟器 9.5.39.0 | Android 9 | X86 | 覆盖安装及基础功能 |

以下为实测环境，版本号仅用于复现。发布前最简回归包括覆盖安装、原存档登录、公告、装备滚动切换和 GM 编号搜索。测试未覆盖所有玩法和设备。

### 我的设备不在列表里怎么办？

先确认系统能安装 Android APK，并支持 32 位 ARM 应用或具备可用的转译层。仅凭品牌或“64 位”无法判断。纯 64 位系统如果没有可用的转译层，建议选上表中的模拟器。

<a id="source"></a>

## 📚 文档与源码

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
| `tests/` | 构建与双架构检查、服务端业务、装备、宿舍、深渊及开放世界等回归测试 |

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
