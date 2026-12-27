# ok-tsumtsum

Runs the [Robotmon](https://github.com/r2-studio/robotmon-scripts) Tsum Tsum script from the PC, on
[ok-script](https://github.com/ok-oldking/ok-script). The emulator only needs ADB, so the game can run on
whatever Android version it wants (Robotmon itself only worked on Android 7).

## Setup

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python main.py
```

1. Emulator: turn on ADB (BlueStacks: Settings > Advanced > Android Debug Bridge).
   Use a 9:16 screen, e.g. 1080x1920 or 540x960.
2. Sign in to Tsum Tsum in the emulator once.
3. In the app, pick the emulator at the top left, check the settings, press **Run task**.
4. The app is in English, 繁體中文, 简体中文 and 日本語. It follows Windows, or choose one in its settings and restart it.

### Which emulator

What was found with the Japanese game 13.1.0, in December 2026, on one PC with an AMD graphics card:

| | BlueStacks 5, Android 13 | BlueStacks 5, Android 9 | LDPlayer |
|---|---|---|---|
| Logging in with LINE | Works | Goes back to the terms page again and again | Not tried. On Android 7 the game no longer runs, on newer ones [others report](https://github.com/r2-studio/robotmon-scripts/issues/558) an alert of the game's protection |
| Screenshots and touch | Work | Work | Work |
| Turning the phone (Jedi Luke) | With BlueStacks' own *Tilt* key control | Not tried | Its gravity command, not used by this app |
| Gravity stronger than normal | Not possible | Not possible | Possible, about ten times |

**So: BlueStacks with a new Android 13 instance.** Things to know about it:

- **The root warning** (ルート化を検出) appears each time the game starts, although root is off. The app answers it with
  許可する, allow.
- **Graphics driver crashes.** BlueStacks does not free all the graphics memory it uses. Ordinary screenshots cost about
  10 MB each, and with 14 of 16 GB full the driver crashed. The app therefore reads a screen recording, which leaves
  about 45 MB per round. Restart BlueStacks after about 150 rounds, or when the Task Manager shows 10 GB of dedicated
  graphics memory for it. The crashes happened with Vulkan and with OpenGL; the renderer is not the cause.
- **The ADB port can change** when BlueStacks restarts (5555, 5556). If the app can't connect, refresh the device list.
- **Capture Method** in the app's settings makes no difference to playing: the tasks use their own recording, a picture
  takes about 0.1 seconds. The game keeps its 60 frames per second meanwhile.

If LDPlayer and BlueStacks run together, one port can show up under two names. Pick the entry whose
resolution matches, and close the emulator you don't use.

## When the game gets stuck

While **Auto Play Game** is on, the app closes and reopens the game when

| Sign | After about |
|---|---|
| Android says that the game has closed or does not respond | 40 seconds |
| the picture does not change at all, in a round or on an unknown screen | 2 minutes |
| the script sees only screens it doesn't know | 5 minutes |
| the script has made no progress, whatever the reason (*Restart Stuck Game After (min)*) | 20 minutes |

If another app is in front for a minute, the game is only brought back. If ADB stops answering, the app connects
again. For the first three, the last picture is kept in `data/stuck/`. After *Max Restarts In A Row* (3) without
progress it stops. Restarts and errors show as Windows notifications and,
if *Discord Webhook URL* is set (Discord: channel settings > Integrations > Webhooks), in that channel.

It restarts the game only, not the emulator.

## Tasks

| Task | What it does | Its settings |
|---|---|---|
| **Tsum Tsum** | Plays, and handles hearts in between | Used by all tasks: Japan version, Discord, ... |
| **Play Game** | Only plays | Skill, items, bubbles, stuck game, ... |
| **Hearts** | Only receives and sends hearts | What to receive and send, how often |
| **Pull Tsums** | Spends coins: keeps buying the box selected in the store | How many, 10 at once |

Only one runs at a time. Tsum Tsum uses the settings of Play Game and Hearts, so run it to do both.

**Hearts**, as measured in one run: a gift from the mailbox takes about 4 seconds one by one, *Receive All* takes a few
seconds for hundreds of hearts, and sending takes about 4 seconds per friend. A gift that contains a Tsum opens a page
of its own, which the original script can't close; the app does.

**Pull Tsums** buys 10 at a time (300,000 coins) where the store offers that, otherwise 1 at a time, until the
number you set is reached, the box is sold out, coins run out or you stop it. If the game refuses 10 because the
box is almost sold out, it goes on with 1 at a time. It never exchanges rubies.

## Better Playing

On by default in **Play Game**. Instead of the script's own way it

- learns the characters from the board at the start of each round, whichever they are, and uses all of them;
- links chains as long as it can find, never planning the same Tsum twice (*Maximum Chain Number* is ignored);
- uses one screenshot per look for the board, the skill and whether the round is over;
- recognizes your own Tsum on the home page, remembers it, and plays the way that suits it.

Off plays exactly like the original script. Skills with their own board (e.g. Cabbage Mickey) may work better that way.

*Unlock Levels When Seen* unlocks a locked level when the results of a round show one. It costs coins and is off
by default.

### Tsums with their own script

The page **Tsums** shows which one you are playing with, and the script of each. Below them are the skills of the
original script, which *Skill Type* chooses.

| Tsum | What is special |
|---|---|
| Gaston | Lets the board fill up with Gastons, links nearly all of them, and holds the last chain until the red is over |
| Captain Lightyear | Links his own Tsums first, taps for his skill where it clears most, and pops the bubbles it leaves one at a time |
| Jedi Luke | Links his own Tsums first, and tilts the phone during his skill so that more Tsums are at the edge he cuts |
| Rey & BB-8 | Rey clears alone until BB-8 is half full, then BB-8 starts and she clears up to three times during his skill |
| Driver Stitch, Night Chernabog | Link their own Tsums first |

Captain Lightyear, Driver Stitch and Night Chernabog also tap the skill button after each chain: the skill starts
the moment it is full, and what is cleared after that already counts for the next one.

Any other Tsum plays with the shared linking and *Skill Type*. The app remembers that per Tsum, and you can change
it on the same page.

To add a script with an AI agent, type the Tsum's name on the page **Tsums** and copy the text there for the agent; it
is in `src/robotmon/tsums/prompt.md`. The agent learns the skill from guides and by watching: `tools/round.py` plays
one round, films it and puts the pictures of the first skills side by side.

By hand: put `name.js` and a picture of the head from the home page, `name.png`, into
`src/robotmon/tsums/`, and the name into `NAMES` in `tsums.py`. `play.js` explains what a script can contain.

### Tilting (BlueStacks)

Jedi Luke's script tilts the phone through BlueStacks' own *Tilt* key control. The app sets that up if the game has
no controls of your own yet; restart the game afterwards. The game's option **ジャイロ機能** (gyro) must be on. While it
is on, Tsums float when the phone lies flat, so the app holds it upright during its rounds. If you play yourself,
turn the option off.

## How it works

| Part | What it does |
|---|---|
| `i18n/texts.json` | Every text of the app in Traditional Chinese, Simplified Chinese and Japanese. Run `tools/translate.py` after changing it |
| `script/upstream/` | The original script (Apache-2.0), unmodified |
| `src/robotmon/host.py`, `prelude.js` | Robotmon's functions for the script, run in QuickJS |
| `src/robotmon/pages.js` | Extra screens for the script: BlueStacks' root warning (answered with 許可する, allow), store dialogs |
| `src/robotmon/pull.js` | The Pull Tsums task |
| `src/robotmon/play.js`, `board.py` | Better Playing: the round, and reading the board and planning chains |
| `src/robotmon/tsums/` | The scripts for single Tsums, their pictures, and recognizing them |
| `tools/round.py` | Plays and films one round, to see how a skill works and what a script earns |
| `src/robotmon/tilt.py` | Tilts the phone, through the window of BlueStacks |
| `src/robotmon/images.py` | Its image functions, with OpenCV |
| `src/robotmon/device.py` | The newest picture of a screen recording that stays on the emulator (or compressed `screencap`), Android's own `monkey --port` for touch. No root needed |
| `src/robotmon/watchdog.py` | Notices and restarts a stuck game, Discord alerts |
| `src/robotmon/settings.py` | Builds the settings page from the script's `settings.js` |
| `data/tsum/` | The script's files (heart sender records), kept on the PC |

**Updating the script:** copy the `.js` files from upstream's `scripts/com.r2studio.TsumBeta/src` over
`script/upstream/`, then run `.\.venv\Scripts\python -m pytest`. New settings and skills appear by themselves.

Not available: Robotmon's paid message notifications.
