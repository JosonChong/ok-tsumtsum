<div align="center">

<img src="../icons/icon.png" width="88" alt="">

# ok-tsumtsum

在电脑的 Android 模拟器上自动玩 Disney Tsum Tsum，你去忙别的，它帮你赚金币、收爱心。

<a href="../README.md">English</a> · <a href="README.zh-TW.md">繁體中文</a> · <b>简体中文</b> · <a href="README.ja.md">日本語</a>

<img src="images/round.webp" width="28%" alt="莱特耶尔队长的一局"> <img src="images/app.png" width="69%" alt="应用界面">

</div>

## 功能

- **自动游玩**：连长链、消泡泡、放技能。会识别你的角色，并用适合它的玩法。
- **显示每分钟金币**：每个角色赚多少一目了然。
- **收送爱心**，领取任务奖励，也可以帮你开商店的箱子。
- **不中断**：游戏卡住会自动重开，也可以设置何时停止。

## 开始使用

1. 安装 [BlueStacks 5](https://www.bluestacks.com/)，新建 **Android 13** 实例，屏幕设为 **1080 × 1920**，
   并在“设置 > 高级”打开 *Android Debug Bridge*。
2. 在模拟器安装 Tsum Tsum 并登录一次。
3. 到 [Releases](https://github.com/JosonChong/ok-tsumtsum/releases) 下载 **ok-tsumtsum.zip**，解压后打开 *Start ok-tsumtsum*。
4. 在左上角选择模拟器，在“玩游戏”按 **开始**。

本程序以日版游戏为主。

## 哪个角色最赚？

使用 5>4 和 +Coin、技能等级 6 的实测结果：

| | 角色 | 每分钟金币 | 局数 |
|---|---|---:|---:|
| <img src="../src/game/tsums/lightyear.png" height="36" alt=""> | 巴斯光年队长 | **3,460** | 14 |
| <img src="../src/game/tsums/luke.png" height="36" alt=""> | 绝地武士卢克 | **2,660** | 2 |
| <img src="../src/game/tsums/hatmickey.png" height="36" alt=""> | 时尚帽子米奇 | **2,510** | 5 |
| <img src="../src/game/tsums/stitch.png" height="36" alt=""> | 司机史迪奇 | **2,050** | 5 |
| <img src="../src/game/tsums/rey.png" height="36" alt=""> | 蕾伊与 BB-8 | **1,830** | 3 |
| <img src="../src/game/tsums/malleus.png" height="36" alt=""> | 化装舞会马雷乌斯 | **1,740** | 2 |
| <img src="../src/game/tsums/snowqueen.png" height="36" alt=""> | 冰雪女王艾莎 | **1,580** | 3 |
| <img src="images/doom.png" height="36" alt=""> | 毁灭博士 | **1,560** | 4 |
| <img src="../src/game/tsums/elsaolaf.png" height="36" alt=""> | 艾莎与雪宝（技能等级 5） | **1,470** | 3 |
| <img src="../src/game/tsums/rose.png" height="36" alt=""> | 萝丝 | **1,290** | 2 |

已计入 +Coin 的平均加成，已扣除道具费用（每局约 2,300），并包含菜单时间。绝地武士路克需要[详细说明](details.md)中的倾斜功能。

你自己的数据会显示在角色页面。角色还没有专属脚本？同一页有一段文字，可以交给你的 AI 代理来写。

![角色页面](images/tsums.zh-CN.png)

## 注意事项

- 游戏规则不允许使用机器人，请自行承担风险。
- 本程序免费，与 Disney 和 LINE 无关。
- 模拟器、崩溃问题和运作原理，请看[详细说明](details.md)（英文）。

基于 [ok-script](https://github.com/ok-oldking/ok-script) 制作。许可证：[Apache-2.0](../LICENSE)。
