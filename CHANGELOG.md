# Changelog

[最新发布与下载](https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases/latest) · [Latest release and downloads](https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases/latest)

## [B24-V0.2.7](https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases/tag/v0.2.7) (2026-12-21)

- 修复关卡与远征结算、基地、宿舍、装备、满仓奖励及邮件领取问题。切档前自动备份，压缩长期历史记录。降级请使用更新前导出的存档。
- Fixed stage and expedition rewards, Base, Dorm, gear, inventory and mail issues. Added backups before switching saves and lossless history compression. To downgrade, restore a copy exported before updating.

## [B24-V0.2.6](https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases/tag/v0.2.6) (2026-12-19)

- 优化存档加载，修复开荒引导、主线章节、集训、商店、宿舍装修、十连显示和切档难度问题，补齐两套圣痕素材。
- Improved save loading, early progression, story chapters, training, shopping, dorm decoration, ten-pull results and difficulty after switching saves. Added artwork for two stigmata sets.

## [B24-V0.2.5](https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases/tag/v0.2.5) (2026-12-15)

- 新增无尽深渊模拟舰长互动、标准与和平模式，整理商店。
- Added simulated Abyss interactions with standard and peaceful modes and reorganized shops.

## [B24-V0.2.3](https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases/tag/v0.2.3) (2026-12-15)

- 尝试修复词缀强化卡死、装备列表跳动、体力恢复与战斗复活问题，完善道具使用和装备操作。
- 补齐部分基地解锁与宿舍交互，调整关卡奖励、补给记录、深渊结算和樱色轮回冒险及周评价。GM 支持按材料原名或编号搜索。
- Addressed affix enhancement freezes, equipment list jumps, stamina recovery and revival. Improved item use, equipment actions, base unlocks, dorm interactions, rewards, supply history, Abyss settlement and Sakura Samsara adventures and weekly scores. GM can search by material name or ID.

## [B24-V0.2.0](https://github.com/ClearwSea/BH2018-LOCRENASCI-B24/releases/tag/v0.2.0) (2026-12-14)

- 新增实验性 X86 模拟器支持、双架构构建和启动兼容性提示。尝试修复签到、关卡奖励与进度、本地充值和补给异常。
- Added experimental x86 emulator support, dual builds and startup compatibility notices. Addressed sign-in, stage rewards and progress, local recharge and supply issues.

## B24-V0.1.2 (2026-12-13)
- **家园基地与宿舍升级修复**：解决基地设施满级仍显示未解锁及宿舍设备前置等级校验异常问题，优化离线游玩下的宿舍升级体验。
- **无尽深渊卡层修复**：修复通关一层后无法继续挑战的异常，优化部分深渊挑战游玩体验。
- **圣痕词缀洗炼修复**：解决开槽、放弃新词缀（`select=False`）及二次洗炼时词条无法正常上槽或槽位状态异常的问题。
- **装备界面异常修复**：消除停留装备界面时的多余轮询与界面抖动。
- **虚拟训练场升级**：修复短时等待超时后的关卡失效，新增 1~1000 倍多档木桩血量倍率，并支持击杀后自动复活。
- **视觉与版本标识更新**：替换新版 APK 图标、舰桥轮播图与仓库 README 头图；启动页版本号统一加入 `B24` 前缀（`B24-V0.1.2`），仓库链接切换至 `BH2018-LOCRENASCI-B24`。

## V0.1.1 (2026-12-10)
- **OBB 自动随资源包导入**：将东南亚服 2.4 主数据包（`obb/main.141.com.miHoYo.bh3oversea.obb`）并入 `client-videos-24.zip`，启动页导入资源包时自动释放到应用专属 `obb/` 目录并做完整性校验，彻底修复首次进入游戏黑屏的问题。
- **纯 64 位新机 32 位转译层兼容**：服务端进程启动接入 `PythonPlatform.create(this)`，解除纯 `arm64-v8a` 设备在启用 Tango 等 32 位转译层时触发的 Chaquopy ABI 拦截。
- **本地调度端口切换至 9180**：将内置本地 HTTP 调度端口由 `8080` 调整为冷门四位端口 `9180`，规避与 ColorOS 跨屏互联（`com.oplus.linker`）或本机代理工具的端口冲突。
- **全按钮一键离线登录与词条补齐**：补齐东南亚服登录页缺失的 11 条中文 `TextMap` 按钮词条，并将登录界面全部三个登录按钮统一路由至 `MiHoYoAccount::LoginTest`，点击任意按钮即可直接一键离线登录进游戏。

## V0.1.0 (2026-12-10)
- **首次发布**：尝试将 2.4 版本（2018）游戏离线化，提供面向 `BH-LOCRENASCI-Builder` 通用底座的独立构建主包。
- 构建期现场合成 `baked24.unity3d` 与 `DataVersion.unity3d`，开源主包与补充包均不包含 `.unity3d` 二进制。
- 支持 105 段 CG 外置视频资源包（89 段 7.x PC USM + 16 段补充包 CG）自动封装与必含音轨校验。
- 对齐 1.9 风格游戏内公告（`V2.4离线版说明` + `更新公告V0.1.0`，每次启动自动弹出）、应用图标与 `崩坏3·2018 独立版` 应用名称。
