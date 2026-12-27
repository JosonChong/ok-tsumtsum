<div align="center">

<img src="../icons/icon.png" width="88" alt="">

# ok-tsumtsum

PCのAndroidエミュレーターでツムツムを自動プレイ。ほかのことをしている間に、コインとハートを集めます。

<a href="../README.md">English</a> · <a href="README.zh-TW.md">繁體中文</a> · <a href="README.zh-CN.md">简体中文</a> · <b>日本語</b>

<img src="images/round.webp" width="28%" alt="キャプテンライトイヤーでのプレイ"> <img src="images/app.png" width="69%" alt="アプリの画面">

</div>

## できること

- **自動プレイ**：ロングチェーン、ボム、スキル。マイツムを見分けて、そのツムに合った遊び方をします。
- **1分あたりのコインを表示**：どのツムが稼げるかひと目で分かります。
- **ハートの受け取りとプレゼント**、ミッション報酬の受け取り。ストアのBOXを開けることもできます。
- **止まらない**：ゲームが固まったら自動で再起動。いつ止めるかも設定できます。

## はじめかた

1. [BlueStacks 5](https://www.bluestacks.com/) を入れて **Android 13** のインスタンスを作り、画面を **1080 × 1920** にします。
   「設定 > 詳細設定」で *Android Debug Bridge* をオンにします。
2. ツムツムを入れて、一度ログインします。
3. [Releases](https://github.com/JosonChong/ok-tsumtsum/releases) から **ok-tsumtsum.zip** をダウンロードして展開し、*Start ok-tsumtsum* を開きます。
4. 左上でエミュレーターを選び、「ゲームをプレイ」で **開始** を押します。

日本版のツムツム向けです。

## いちばん稼げるツムは？

5>4と+Coinあり、スキルレベル6での実測です：

| | ツム | 1分あたりのコイン | プレイ数 |
|---|---|---:|---:|
| <img src="../src/game/tsums/lightyear.png" height="36" alt=""> | キャプテンライトイヤー | **3,460** | 14 |
| <img src="../src/game/tsums/luke.png" height="36" alt=""> | ジェダイルーク | **2,660** | 2 |
| <img src="../src/game/tsums/hatmickey.png" height="36" alt=""> | おしゃれハットミッキー | **2,510** | 5 |
| <img src="../src/game/tsums/stitch.png" height="36" alt=""> | 運転士スティッチ | **2,050** | 5 |
| <img src="../src/game/tsums/rey.png" height="36" alt=""> | レイ&BB-8 | **1,830** | 3 |
| <img src="../src/game/tsums/malleus.png" height="36" alt=""> | マスカレードドレス マレウス | **1,740** | 2 |
| <img src="../src/game/tsums/snowqueen.png" height="36" alt=""> | スノークイーン エルサ | **1,580** | 3 |
| <img src="images/doom.png" height="36" alt=""> | ドクター・ドゥーム | **1,560** | 4 |
| <img src="../src/game/tsums/elsaolaf.png" height="36" alt=""> | エルサ&オラフ（スキルレベル5） | **1,470** | 3 |
| <img src="../src/game/tsums/rose.png" height="36" alt=""> | ローズ | **1,290** | 2 |

+Coin の平均ボーナスを含み、アイテム代（1プレイ約 2,300）を引き、メニューの時間も含めた値です。ジェダイ ルークには[詳細](details.md)にある傾き機能が必要です。

自分の記録は「ツム」のページに出ます。専用スクリプトがないツムは、同じページの文章をAIエージェントに渡せば作ってもらえます。

![ツムのページ](images/tsums.ja.png)

## ご注意

- 自動プレイはゲームの規約で禁止されています。自己責任でご利用ください。
- 無料です。DisneyやLINEとは関係ありません。
- エミュレーター、クラッシュ、仕組みについては[詳細](details.md)（英語）をご覧ください。

[ok-script](https://github.com/ok-oldking/ok-script) を使って作りました。ライセンス：[Apache-2.0](../LICENSE)
