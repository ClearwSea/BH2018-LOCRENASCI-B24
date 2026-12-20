"""SEA 2.4 bulletin response aligned with V1.9 offline & update notice format."""
import time
from proto24 import varint, encode, decode

MODULE_NAME = 'bulletin24'
HANDLED_CMDS = (137,)
# SEA Bulletin writer 0x673b00, field header addresses in Round 20 Recon 3.
FIELDS = (('id', 0), ('type', 0), ('weight', 0), ('title_button', 2), ('title', 2),
          ('banner_path', 2), ('event_date_str', 2), ('content', 2), ('mark', 0),
          ('begin_time', 0), ('end_time', 0), ('update_time', 0))

CONTENT = (
    '本游戏所展示内容为个人研究、学习及怀旧记录用途下进行的'
    '<color=#FFD78AFF>非官方本地化恢复版本</color>，版权归属米哈游。\n\n'
    '<color=#00C3FFFF>版本说明：</color>\n'
    '<color=#FF4040FF>1.详见左侧更新公告</color>\n\n'
    '——来自 <color=#00C3FFFF>GITHUB/ClearwSea</color>\n'
    '鸣谢 Hssssssssi，以及各位AI。'
)

UPDATE_CONTENT_V010 = (
    '<color=#FF4040FF>该公告面向V0.1.0</color>。此版本由独立打包器进行构建，并未同整包进行完善验收，遇见BUG是正常情况，请提交issue反馈\n'
    '\n'
    '<color=#00C3FFFF>本次修复与改进</color>\n'
    '1.\u00a0<color=#FF4040FF>首次发布</color> 尝试将2.4版本游戏离线化\n'
    '\n'
    '<color=#00C3FFFF>更新提示</color>\n'
    '请使用 BH-LOCRENASCI 通用打包器导入 bh3-2018 构建主包，并配合 BH2018-Supplements 补充资源包、东南亚服 2.4 客户端、国服体验版 2.4 及 7.x PC 资源构建 APK 与配套视频资源包 client-videos-24.zip；覆盖安装前，请先在启动页导出当前存档并妥善保管。\n'
    '\n'
    '<color=#00C3FFFF>问题反馈</color>\n'
    '如遇异常，请提交issue，并尽可能提供游戏包版本、手机型号、操作步骤、使用角色及报错截图；涉及存档的问题，请同时保留并上传出错时的存档，方便复现与排查，感谢。\n'
    '\n'
    '——来自 <color=#00C3FFFF>GITHUB/ClearwSea</color>\n'
    '鸣谢 Hssssssssi，以及各位AI。'
)

UPDATE_CONTENT_V011 = (
    '<color=#FF4040FF>该公告面向V0.1.1</color>。此版本由独立打包器进行构建，并未同整包进行完善验收，遇见BUG是正常情况，请提交issue反馈\n'
    '\n'
    '<color=#00C3FFFF>本次修复与改进</color>\n'
    '1.\u00a0<color=#FF4040FF>优化</color> <b>登录入口</b>，补齐东南亚服登录界面缺失的中文按钮词条，并将全部三个登录按钮统一为一键离线登录，避免误触第三方登录回调或切换账号报错。\n'
    '2.\u00a0<color=#FF4040FF>兼容修复</color> <b>纯 64 位（arm64-v8a）机型启动问题</b>，解除服务端在 32 位转译层（如 Tango）环境下被 ABI 校验拦截的限制，并调整本地调度端口以避开系统进程占用。\n'
    '\n'
    '<color=#00C3FFFF>更新提示</color>\n'
    '请导入新版构建主包并沿用 V0.1.0 配套补充资源包重新构建 APK；覆盖安装前，请先在启动页导出当前存档并妥善保管。\n'
    '\n'
    '<color=#00C3FFFF>问题反馈</color>\n'
    '如遇异常，请提交issue，并尽可能提供游戏包版本、手机型号、操作步骤、使用角色及报错截图；涉及存档的问题，请同时保留并上传出错时的存档，方便复现与排查，感谢。\n'
    '\n'
    '——来自 <color=#00C3FFFF>GITHUB/ClearwSea</color>\n'
    '鸣谢 Hssssssssi，以及各位AI。'
)

UPDATE_CONTENT_V012 = (
    '<color=#FF4040FF>该公告面向V0.1.2</color>。此版本由独立打包器进行构建，并未同整包进行完善验收，遇见BUG是正常情况，请提交issue反馈\n'
    '\n'
    '<color=#00C3FFFF>本次修复与改进</color>\n'
    '1.\u00a0<color=#FF4040FF>修复</color> <b>家园基地与宿舍升级异常</b>，解决基地设施满级仍显示未解锁及宿舍设备前置等级校验异常问题，优化了宿舍升级体验。\n'
    '2.\u00a0<color=#FF4040FF>修复</color> <b>无尽深渊卡层问题</b>，修复通关一层后无法继续挑战的异常，优化了部分深渊挑战游玩体验。\n'
    '3.\u00a0<color=#FF4040FF>修复</color> <b>圣痕词缀洗炼异常</b>，解决开槽、放弃新词缀及二次洗炼时词条无法正常上槽或槽位状态异常的问题。\n'
    '4.\u00a0<color=#FF4040FF>修复</color> <b>装备界面异常问题</b>，消除停留装备界面时的多余轮询与界面抖动。\n'
    '5.\u00a0<color=#FF4040FF>升级</color> <b>虚拟训练场</b>，修复短时等待超时后的关卡失效，新增 1~1000 倍多档木桩血量倍率，并支持击杀后自动复活。\n'
    '6.\u00a0<color=#FF4040FF>更新</color> <b>视觉与版本标识</b>，替换新版 APK 图标与舰桥轮播图，启动页版本号统一加入 B24 前缀。\n'
    '\n'
    '<color=#00C3FFFF>更新提示</color>\n'
    '本次更新包含新版 APK 图标与舰桥轮播图，请导入新版构建主包并配合新版补充资源包（Supplements v0.1.2）重新构建 APK；覆盖安装前，请先在启动页导出当前存档并妥善保管。\n'
    '\n'
    '<color=#00C3FFFF>问题反馈</color>\n'
    '如遇异常，请提交issue，并尽可能提供游戏包版本、手机型号、操作步骤、使用角色及报错截图；涉及存档的问题，请同时保留并上传出错时的存档，方便复现与排查，感谢。\n'
    '\n'
    '——来自 <color=#00C3FFFF>GITHUB/ClearwSea</color>\n'
    '鸣谢 Hssssssssi，以及各位AI。'
)

UPDATE_CONTENT_V020 = (
    '<color=#FF4040FF>该公告面向V0.2.0</color>。此版本由独立打包器进行构建，并未同整包进行完善验收，遇见BUG是正常情况，请提交issue反馈\n'
    '\n'
    '<color=#00C3FFFF>本次修复与改进</color>\n'
    '1.\u00a0<color=#FF4040FF>新增</color><b>X86架构模拟器支持（实验性）</b>，\n目标模拟器版本：<color=#00C3FFFF>雷电模拟器9.5.39.0（Android9）</color>\n'
    '2.\u00a0<color=#FF4040FF>尝试</color>在启动时会进行<b>兼容性检查</b>，确保安装了对应架构版本\n'
    '3.\u00a0<color=#FF4040FF>尝试修复</color><b>签到领取卡死问题</b>，\n解决部分奖励达到持有上限时无法完成签到的问题。\n'
    '4.\u00a0<color=#FF4040FF>尝试修复</color><b>关卡奖励与进度异常</b>，\n修复部分关卡首次通关时碎片漏发的问题，改善关卡中断后的进度恢复。\n'
    '5.\u00a0<color=#FF4040FF>尝试修复</color><b>本地充值与补给异常</b>，\n解决本地模拟充值重复发放水晶及充值后十回补给一直转圈的问题。\n'
    '\n'
    '<color=#00C3FFFF>更新提示</color>\n'
    '本次更新新增 32 位 x86 模拟器实验支持，请根据设备选择对应架构的客户端；覆盖安装前，请先在启动页导出当前存档并妥善保管。\n'
    '\n'
    '<color=#00C3FFFF>问题反馈</color>\n'
    '如遇异常，请提交issue，并尽可能提供启动页完整版本号、手机型号或模拟器版本、Android 版本、操作步骤、使用角色及报错截图；涉及存档的问题，请同时保留并上传出错时的存档，方便复现与排查，感谢。\n'
    '\n'
    '——来自 <color=#00C3FFFF>GITHUB/ClearwSea</color>\n'
    '鸣谢 Hssssssssi，以及各位AI。'
)

UPDATE_CONTENT_V027 = (
    '<color=#FF4040FF>当前版本为V0.2.7</color>。\n'
    '此版本由独立打包器构建，尚未完成整包验收。\n'
    '如遇BUG，请提交issue反馈。\n'
    '\n'
    '<color=#00C3FFFF>本次修复与改进</color>\n'
    '1.\xa0<color=#FF4040FF>尝试修复</color><b>关卡与远征结算异常</b>，\n'
    '改善远征领取后经验未增加、角色碎片误入材料栏，\n'
    '以及部分关卡在仓库已满时无法正常结算的问题。\n'
    '2.\xa0<color=#FF4040FF>尝试修复</color><b>基地探险与宿舍异常</b>，\n'
    '改善探险任务刷新后消失、加速或取消时消耗异常，\n'
    '以及宿舍工作结算和房屋升级完成提示异常的问题。\n'
    '3.\xa0<color=#FF4040FF>尝试修复</color><b>装备进化与回收异常</b>，\n'
    '改善装备进化后负重超限、备用配装中的装备被误回收，\n'
    '以及许愿时误选其他玩法正在使用的圣痕的问题。\n'
    '4.\xa0<color=#FF4040FF>尝试修复</color><b>道具使用与奖励领取异常</b>，\n'
    '改善个别材料已满时无法开启其他宝箱，\n'
    '以及部分签到、VIP奖励在仓库已满时无法领取的问题。\n'
    '5.\xa0<color=#FF4040FF>尝试修复</color><b>邮件领取异常</b>，\n'
    '改善「一键收取」后附件未到账的问题。\n'
    '容量不足时，暂时无法领取的邮件将整封保留。\n'
    '6.\xa0<color=#FF4040FF>优化</color><b>存档备份与保存</b>，\n'
    '切换存档前自动备份当前存档，保留最近20份切档备份。\n'
    '压缩较长的历史记录，减少存档占用的空间。\n'
    '\n'
    '<color=#00C3FFFF>温馨提示</color>\n'
    '部分关卡、签到及VIP奖励因容量不足暂未到账时，\n'
    '请腾出空间后重新登录。邮件附件请在到期前再次领取。\n'
    '\n'
    '更新后可继续使用原有存档及资源包。\n'
    '旧版无法读取新版压缩的历史记录，如需退回旧版，\n'
    '请使用<color=#FF4040FF>更新前导出的存档</color>。\n'
    '\n'
    '<color=#00C3FFFF>更新提示</color>\n'
    '手机与模拟器同步更新。X86版仍为实验性支持，推荐使用\n'
    '<color=#00C3FFFF>雷电模拟器9.5.39.0（Android9）</color>。\n'
    '覆盖安装前，请先在启动页导出当前存档并妥善保管。\n'
    '\n'
    '<color=#00C3FFFF>问题反馈</color>\n'
    '如遇异常，请提交issue，并尽可能提供以下信息：\n'
    '启动页完整版本号、手机型号或模拟器版本、Android版本，\n'
    '以及操作步骤、使用角色及报错截图。\n'
    '如涉及存档，请保留并上传出错时的存档，方便复现与排查。\n'
    '感谢各位舰长的反馈！\n'
    '\n'
    '——来自 <color=#00C3FFFF>GITHUB/ClearwSea</color>\n'
    '鸣谢 Hssssssssi，以及各位AI。'
)


UPDATE_CONTENT_V026 = (
    '<color=#FF4040FF>该公告面向V0.2.6</color>。\n'
    '此版本由独立打包器构建，尚未完成整包验收。\n'
    '如遇BUG，请提交issue反馈。\n'
    '\n'
    '<color=#00C3FFFF>本次修复与改进</color>\n'
    '1.\xa0<color=#FF4040FF>优化</color><b>存档加载速度</b>，\n'
    '缩短点击登录后进入游戏的等待时间。\n'
    '2.\xa0<color=#FF4040FF>尝试修复</color><b>主线章节解锁异常</b>，\n'
    '改善达到等级要求并通关前一章普通主线后，\n'
    '第二章、第三章仍无法开启的问题。\n'
    '3.\xa0<color=#FF4040FF>尝试修复</color><b>开场动画与新手引导异常</b>，\n'
    '改善开荒存档重复播放开场动画、爱酱反复提示补给和宿舍，\n'
    '以及中途退出后圣痕引导指向错误的问题。\n'
    '4.\xa0<color=#FF4040FF>尝试修复</color><b>女武神集训与挑战任务异常</b>，\n'
    '补全女武神集训33个关卡及奖励，改善「萌新集训毕业」\n'
    '奖励无法领取、后续挑战任务无法继续的问题。\n'
    '5.\xa0<color=#FF4040FF>尝试修复</color><b>玩法商店与宿舍装修报错</b>，\n'
    '改善连续购买金币、吼美宝箱等商品时，\n'
    '以及宿舍装修完成时弹出错误窗口的问题。\n'
    '6.\xa0<color=#FF4040FF>尝试修复</color><b>十连补给结果显示异常</b>，\n'
    '改善首次获得角色时误显示「×0」及已转化成碎片的问题。\n'
    '7.\xa0<color=#FF4040FF>尝试修复</color><b>部分装备图标与圣痕立绘异常</b>，\n'
    '修正「八重樱·旗袍（上）」与「德丽莎·温泉（下）」\n'
    '各进化阶段的图标及立绘。\n'
    '\n'
    '<color=#00C3FFFF>温馨提示</color>\n'
    '新建、导入存档或恢复历史备份后，主线默认切换为\n'
    '<color=#00C3FFFF>普通难度</color>。继续当前存档时，保留上次选择的难度。\n'
    '\n'
    '更新后可继续使用原有存档及资源包。\n'
    '首次启动时将自动更新圣痕资源，请预留<color=#FF4040FF>至少2GB</color>可用空间，\n'
    '耐心等待更新完成。如需退回旧版，请重新选择原始资源包。\n'
    '\n'
    '<color=#00C3FFFF>更新提示</color>\n'
    '手机与模拟器同步更新。X86版仍为实验性支持，推荐使用\n'
    '<color=#00C3FFFF>雷电模拟器9.5.39.0（Android9）</color>。\n'
    '覆盖安装前，请先在启动页导出当前存档并妥善保管。\n'
    '\n'
    '<color=#00C3FFFF>问题反馈</color>\n'
    '如遇异常，请提交issue，并尽可能提供以下信息：\n'
    '启动页完整版本号、手机型号或模拟器版本、Android版本，\n'
    '以及操作步骤、使用角色及报错截图。\n'
    '如涉及存档，请保留并上传出错时的存档，方便复现与排查。\n'
    '感谢各位舰长的反馈！\n'
    '\n'
    '——来自 <color=#00C3FFFF>GITHUB/ClearwSea</color>\n'
    '鸣谢 Hssssssssi，以及各位AI。'
)

UPDATE_CONTENT_V025 = (
    '<color=#FF4040FF>该公告面向V0.2.5</color>。\n'
    '此版本由独立打包器构建，尚未完成整包验收。\n'
    '如遇BUG，请提交issue反馈。\n'
    '\n'
    '<color=#00C3FFFF>本次修复与改进</color>\n'
    '1.\u00a0<color=#FF4040FF>新增</color><b>模拟舰长互动机制</b>，\n'
    '其他舰长将会主动爬层、使用道具，甚至对你发起攻击！\n'
    '2.\u00a0<color=#FF4040FF>新增</color><b>深渊互动模式</b>，\n'
    '可在GM面板中选择<color=#00C3FFFF>标准、和平</color>两种模式。\n'
    '3.\u00a0<color=#FF4040FF>尝试修复</color><b>无尽深渊道具掉落及效果异常</b>，\n'
    '首次通关各层可获得药水、陷阱或炸弹。\n'
    '4.\u00a0<color=#FF4040FF>优化</color><b>无尽深渊排行榜与战报</b>，\n'
    '排名随爬层进度变化，匿名道具的战报会隐藏使用者。\n'
    '5.\u00a0<color=#FF4040FF>优化</color><b>深渊核心温度</b>，\n'
    '每期按各段位的模拟通关率和耗时调整温度，\n'
    '也可在GM面板中手动设置固定温度。\n'
    '6.\u00a0<color=#FF4040FF>优化</color><b>商店分类与商品陈列</b>，\n'
    '重新整理各类商品，方便舰长查找和购买。\n'
    '置换空间可免费刷新，GM换货仍沿用原有槽位。\n'
    '7.\u00a0<color=#FF4040FF>尝试修复</color><b>商店价格与兑换进度异常</b>，\n'
    '改善连续购买时价格异常、部分兑换未计入任务进度的问题。\n'
    '\n'
    '<color=#00C3FFFF>温馨提示</color>\n'
    '深渊互动为实验性功能，请各位舰长小心<color=#FF4040FF>炸弹</color>！\n'
    '在倒计时结束前通关一层，即可解除炸弹。\n'
    '\n'
    '如不希望受到其他舰长的干扰，可前往\n'
    '<color=#00C3FFFF>「GM面板→深渊与战场→深渊」</color>切换为和平模式。\n'
    '干扰道具会保留在背包中，切回标准模式后即可使用。\n'
    '\n'
    '<color=#00C3FFFF>更新提示</color>\n'
    '手机与模拟器同步更新。X86版仍为实验性支持，推荐使用\n'
    '<color=#00C3FFFF>雷电模拟器9.5.39.0（Android9）</color>。\n'
    '覆盖安装前，请先在启动页导出当前存档并妥善保管。\n'
    '\n'
    '<color=#00C3FFFF>问题反馈</color>\n'
    '如遇异常，请提交issue，并尽可能提供以下信息：\n'
    '启动页完整版本号、手机型号或模拟器版本、Android版本，\n'
    '以及操作步骤、使用角色及报错截图。\n'
    '如涉及存档，请保留并上传出错时的存档，方便复现与排查。\n'
    '感谢各位舰长的反馈！\n'
    '\n'
    '——来自 <color=#00C3FFFF>GITHUB/ClearwSea</color>\n'
    '鸣谢 Hssssssssi，以及各位AI。'
)

UPDATE_CONTENT_V023 = (
    '<color=#FF4040FF>该公告面向V0.2.3</color>。此版本由独立打包器进行构建，并未同整包进行完善验收，遇见BUG是正常情况，请提交issue反馈\n'
    '\n'
    '<color=#00C3FFFF>本次修复与改进</color>\n'
    '1.\u00a0<color=#FF4040FF>尝试修复</color><b>圣痕词缀强化卡死</b>，\n'
    '改善强化后一直等待、词缀属性未刷新的问题。\n'
    '2.\u00a0<color=#FF4040FF>尝试修复</color><b>装备页面反复跳动</b>，\n'
    '减少浏览装备列表时的异常刷新，改善换装体验。\n'
    '3.\u00a0<color=#FF4040FF>尝试修复</color><b>体力恢复与战斗复活异常</b>，\n'
    '改善离线后体力未恢复、战斗中复活无响应的问题。\n'
    '4.\u00a0<color=#FF4040FF>尝试修复</color><b>基地解锁与宿舍功能异常</b>，\n'
    '补齐部分旧存档未解锁的舱室，完善宿舍体力领取和入住奖励。\n'
    '5.\u00a0<color=#FF4040FF>尝试修复</color><b>道具与装备操作异常</b>，\n'
    '完善礼包使用、装备锁定、出售和角色间武器交换。\n'
    '6.\u00a0<color=#FF4040FF>尝试修复</color><b>关卡与补给记录异常</b>，\n'
    '完善关卡次数重置、奖励领取和补给记录显示。\n'
    '7.\u00a0<color=#FF4040FF>尝试修复</color><b>无尽深渊结算异常</b>，\n'
    '完善跨期结算、晋级和层数奖励领取。\n'
    '8.\u00a0<color=#FF4040FF>尝试修复</color><b>樱色轮回冒险及周评价异常</b>，\n'
    '完善委托、采集、料理和伙伴培养，修正周评价计分与结算。\n'
    '9.\u00a0<color=#FF4040FF>优化</color><b>GM材料搜索</b>，\n'
    '补齐部分材料名称，可使用材料原名或编号搜索。\n'
    '\n'
    '<color=#00C3FFFF>更新提示</color>\n'
    '手机与模拟器同步更新。X86版仍为实验性支持，推荐使用\n'
    '<color=#00C3FFFF>雷电模拟器9.5.39.0（Android9）</color>。\n'
    '覆盖安装前，请先在启动页导出当前存档并妥善保管。\n'
    '\n'
    '<color=#00C3FFFF>问题反馈</color>\n'
    '如遇异常，请提交issue，并尽可能提供启动页完整版本号、手机型号或模拟器版本、Android 版本、操作步骤、使用角色及报错截图；涉及存档的问题，请同时保留并上传出错时的存档，方便复现与排查，感谢。\n'
    '\n'
    '——来自 <color=#00C3FFFF>GITHUB/ClearwSea</color>\n'
    '鸣谢 Hssssssssi，以及各位AI。'
)

def encode_bulletin(row):
    if set(row) != {name for name, _ in FIELDS}:
        raise ValueError('invalid Bulletin fields')
    out = bytearray()
    for tag, (name, wire) in enumerate(FIELDS, 1):
        value = row[name]
        out += varint(tag << 3 | wire)
        if wire == 2:
            if not isinstance(value, str):
                raise ValueError(name)
            data = value.encode('utf-8')
            out += varint(len(data)) + data
        else:
            if type(value) is not int or not 0 <= value < 2**32:
                raise ValueError(name)
            out += varint(value)
    return bytes(out)


def response(values, image_paths=None):
    paths = image_paths or {}
    # Always use current epoch so the native client pops up the bulletin dialog on every launch.
    now = int(time.time())

    def row(identity, kind, weight, label, content, key, update_ts=now):
        return dict(id=identity, type=kind, weight=weight, title_button=label,
                    title='', banner_path=paths.get(key, ''), event_date_str='', content=content,
                    mark=0, begin_time=1767225600, end_time=2145916800, update_time=update_ts)

    # Keep V2.4 offline guide (weight=1000) permanently above update notices (weight=100);
    # the native client elevates unread notices above read ones automatically.
    rows = [row(201801 + kind, kind, 1000, 'V2.4离线版说明', CONTENT, 'announcement', now) for kind in (0, 1)]
    rows += [row(201881 + kind, kind, 107, '更新公告V0.2.7', UPDATE_CONTENT_V027, 'update', now) for kind in (0, 1)]
    rows += [row(201871 + kind, kind, 106, '更新公告V0.2.6', UPDATE_CONTENT_V026, 'update', now) for kind in (0, 1)]
    rows += [row(201861 + kind, kind, 105, '更新公告V0.2.5', UPDATE_CONTENT_V025, 'update', now) for kind in (0, 1)]
    rows += [row(201851 + kind, kind, 104, '更新公告V0.2.3', UPDATE_CONTENT_V023, 'update', now) for kind in (0, 1)]
    rows += [row(201841 + kind, kind, 103, '更新公告V0.2.0', UPDATE_CONTENT_V020, 'update', now) for kind in (0, 1)]
    rows += [row(201831 + kind, kind, 102, '更新公告V0.1.2', UPDATE_CONTENT_V012, 'update', now) for kind in (0, 1)]
    rows += [row(201821 + kind, kind, 101, '更新公告V0.1.1', UPDATE_CONTENT_V011, 'update', now) for kind in (0, 1)]
    rows += [row(201811 + kind, kind, 100, '更新公告V0.1.0', UPDATE_CONTENT_V010, 'update', now) for kind in (0, 1)]
    rows += [row(1, 2, 100, '2018', '崩坏3 · 2018', 'bridge1', now),
             row(2, 2, 90, 'GitHub', 'GitHub.com/ClearwSea', 'bridge2', now)]
    whole = int(values.get('type', 1)) in (0, 1)
    if not whole:
        requested = set(values.get('bulletin_id_list', []))
        rows = [r for r in rows if r['id'] in requested]
    return {'retcode': 0, 'bulletin_list': [encode_bulletin(r) for r in rows], 'is_all': whole}


def register(registry, helpers):
    def handler(state, req, ctx):
        return [(138, encode('GetBulletinRsp', response(decode('GetBulletinReq', req), ctx.get('bulletin_image_paths'))))]
    registry[137] = handler
