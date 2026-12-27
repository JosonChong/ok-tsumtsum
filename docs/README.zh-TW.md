<div align="center">

<img src="../icons/icon.png" width="88" alt="">

# ok-tsumtsum

在電腦的 Android 模擬器上自動玩 Disney Tsum Tsum，你去忙別的，它幫你賺金幣、收愛心。

<a href="../README.md">English</a> · <b>繁體中文</b> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.ja.md">日本語</a>

<img src="images/round.webp" width="28%" alt="萊特耶爾隊長的一局"> <img src="images/app.png" width="69%" alt="App 畫面">

</div>

## 功能

- **自動遊玩**：連長鏈、消泡泡、放技能。會辨識你的角色，並用適合它的玩法。
- **顯示每分鐘金幣**：每個角色賺多少一目了然。
- **收送愛心**，領取任務獎勵，也可以幫你開商店的箱子。
- **不中斷**：遊戲卡住會自動重開，也可以設定何時停止。

## 開始使用

1. 安裝 [BlueStacks 5](https://www.bluestacks.com/)，建立 **Android 13** 執行個體，螢幕設為 **1080 × 1920**，
   並在「設定 > 進階」開啟 *Android Debug Bridge*。
2. 在模擬器安裝 Tsum Tsum 並登入一次。
3. 到 [Releases](https://github.com/JosonChong/ok-tsumtsum/releases) 下載 **ok-tsumtsum.zip**，解壓縮後開啟 *Start ok-tsumtsum*。
4. 在左上角選擇模擬器，在「玩遊戲」按 **開始**。

本程式以日版遊戲為主。

## 哪個角色最賺？

使用 5>4 和 +Coin、技能等級 6 的實測結果：

| | 角色 | 每分鐘金幣 | 局數 |
|---|---|---:|---:|
| <img src="../src/game/tsums/lightyear.png" height="36" alt=""> | 巴斯光年隊長 | **3,460** | 14 |
| <img src="../src/game/tsums/luke.png" height="36" alt=""> | 絕地武士路克 | **2,660** | 2 |
| <img src="../src/game/tsums/hatmickey.png" height="36" alt=""> | 時尚帽子米奇 | **2,510** | 5 |
| <img src="../src/game/tsums/stitch.png" height="36" alt=""> | 司機史迪奇 | **2,050** | 5 |
| <img src="../src/game/tsums/rey.png" height="36" alt=""> | 芮與 BB-8 | **1,830** | 3 |
| <img src="../src/game/tsums/malleus.png" height="36" alt=""> | 化裝舞會馬雷烏斯 | **1,740** | 2 |
| <img src="../src/game/tsums/snowqueen.png" height="36" alt=""> | 冰雪女王艾莎 | **1,580** | 3 |
| <img src="images/doom.png" height="36" alt=""> | 末日博士 | **1,560** | 4 |
| <img src="../src/game/tsums/elsaolaf.png" height="36" alt=""> | 艾莎與雪寶（技能等級 5） | **1,470** | 3 |
| <img src="../src/game/tsums/rose.png" height="36" alt=""> | 蘿絲 | **1,290** | 2 |

已計入 +Coin 的平均加成，已扣除道具費用（每局約 2,300），並包含選單時間。絕地武士路克需要[詳細說明](details.md)中的傾斜功能。

你自己的數據會顯示在角色頁面。角色還沒有專屬腳本？同一頁有一段文字，可以交給你的 AI 代理來寫。

![角色頁面](images/tsums.zh-TW.png)

## 注意事項

- 遊戲規則不允許使用機器人，請自行承擔風險。
- 本程式免費，與 Disney 和 LINE 無關。
- 模擬器、當機問題和運作原理，請看[詳細說明](details.md)（英文）。

以 [ok-script](https://github.com/ok-oldking/ok-script) 製作。授權：[Apache-2.0](../LICENSE)。
