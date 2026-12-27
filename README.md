# ok-tsumtsum

**English** · [繁體中文](docs/README.zh-TW.md) · [简体中文](docs/README.zh-CN.md) · [日本語](docs/README.ja.md)

Plays Disney Tsum Tsum for you, in an Android emulator on your PC, and collects coins and hearts while you do something else.

![Tsums page](docs/images/tsums.en.png)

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

| Tsum | Coins per minute | Rounds |
|---|---:|---:|
| Captain Lightyear | 3,460 | 14 |
| Jedi Luke | 2,660 | 2 |
| Fashion Hat Mickey | 2,510 | 5 |
| Driver Stitch | 2,050 | 5 |
| Rey & BB-8 | 1,830 | 3 |
| Masquerade Dress Malleus | 1,740 | 2 |
| Snow Queen Elsa | 1,580 | 3 |
| Doctor Doom | 1,560 | 4 |
| Elsa & Olaf (skill level 5) | 1,470 | 3 |
| Rose | 1,290 | 2 |

The average +Coin bonus is counted in, the price of the items (about 2,300 per round) is taken off, and the menus are included. Jedi Luke needs the tilt described in the [details](docs/details.md).

Your own numbers appear on the page **Tsums**. If yours has no script yet, the same page has a text for your AI agent to
write one.

## Good to know

- Bots are against the rules of the game. Use it at your own risk.
- It is free and has nothing to do with Disney or LINE.
- Questions about emulators, crashes, or how it works: [details](docs/details.md).

Built on [ok-script](https://github.com/ok-oldking/ok-script). License: [Apache-2.0](LICENSE).
