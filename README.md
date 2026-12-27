<div align="center">

<img src="icons/icon.png" width="88" alt="">

# ok-tsumtsum

Plays Disney Tsum Tsum for you, in an Android emulator on your PC, and collects coins and hearts while you do something else.

<b>English</b> · <a href="docs/README.zh-TW.md">繁體中文</a> · <a href="docs/README.zh-CN.md">简体中文</a> · <a href="docs/README.ja.md">日本語</a>

<img src="docs/images/round.webp" width="28%" alt="A round with Captain Lightyear"> <img src="docs/images/app.png" width="69%" alt="The app">

</div>

## What it does

- **Plays rounds** with long chains, bubbles and skills. It recognizes your Tsum and plays the way that suits it.
- **Shows coins per minute** for each Tsum, so you know which one is worth playing.
- **Receives and sends hearts**, collects mission rewards, and opens boxes in the store if you want.
- **Keeps going**: a stuck game is restarted, and you can set when to stop.

## Start

1. Install [BlueStacks 5](https://www.bluestacks.com/) with an **Android 13** instance and a **1080 × 1920** screen.
   Turn on *Settings > Advanced > Android Debug Bridge*.
2. Install Tsum Tsum in it and sign in once.
3. Download **ok-tsumtsum.zip** from [Releases](https://github.com/JosonChong/ok-tsumtsum/releases), unpack it and open
   *Start ok-tsumtsum*.
4. Choose the emulator at the top left and press **Start** at *Play Game*.

It is made for the Japanese version of the game.

## Which Tsum earns the most?

Measured with 5>4 and +Coin at skill level 6:

| | Tsum | Coins per minute | Rounds |
|---|---|---:|---:|
| <img src="src/game/tsums/lightyear.png" height="36" alt=""> | Captain Lightyear | **3,460** | 14 |
| <img src="src/game/tsums/luke.png" height="36" alt=""> | Jedi Luke | **2,660** | 2 |
| <img src="src/game/tsums/hatmickey.png" height="36" alt=""> | Fashion Hat Mickey | **2,510** | 5 |
| <img src="src/game/tsums/stitch.png" height="36" alt=""> | Driver Stitch | **2,050** | 5 |
| <img src="src/game/tsums/rey.png" height="36" alt=""> | Rey & BB-8 | **1,830** | 3 |
| <img src="src/game/tsums/malleus.png" height="36" alt=""> | Masquerade Dress Malleus | **1,740** | 2 |
| <img src="src/game/tsums/snowqueen.png" height="36" alt=""> | Snow Queen Elsa | **1,580** | 3 |
| <img src="docs/images/doom.png" height="36" alt=""> | Doctor Doom | **1,560** | 4 |
| <img src="src/game/tsums/elsaolaf.png" height="36" alt=""> | Elsa & Olaf (skill level 5) | **1,470** | 3 |
| <img src="src/game/tsums/rose.png" height="36" alt=""> | Rose | **1,290** | 2 |

The average +Coin bonus is counted in, the price of the items (about 2,300 per round) is taken off, and the menus are included. Jedi Luke needs the tilt described in the [details](docs/details.md).

Your own numbers appear on the page **Tsums**. If yours has no script yet, the same page has a text for your AI agent to
write one.

![Tsums page](docs/images/tsums.en.png)

## Good to know

- Bots are against the rules of the game. Use it at your own risk.
- It is free and has nothing to do with Disney or LINE.
- Questions about emulators, crashes, or how it works: [details](docs/details.md).

Built on [ok-script](https://github.com/ok-oldking/ok-script). License: [Apache-2.0](LICENSE).
