# How ok-tsumtsum works

Everything that is too long for the [README](../README.md).

## Which emulator

What was found with the Japanese game 13.1.0, in December 2026, on one PC with an AMD graphics card:

| | BlueStacks 5, Android 13 | BlueStacks 5, Android 9 | LDPlayer |
|---|---|---|---|
| Logging in with LINE | Works | Goes back to the terms page again and again | Not tried. On Android 7 the game no longer runs, on newer ones others report an alert of the game's protection |
| Screenshots and touch | Work | Work | Work |
| Turning the phone (Jedi Luke) | With BlueStacks' own *Tilt* key control | Not tried | Its gravity command, not used by this app |
| Gravity stronger than normal | Not possible | Not possible | Possible, about ten times |

**So: BlueStacks with a new Android 13 instance.** Things to know about it:

- **The root warning** (ルート化を検出) appears each time the game starts, although root is off. The app answers it with
  許可する, allow.
- **Graphics driver crashes.** BlueStacks does not free all the graphics memory it uses. Ordinary screenshots cost about
  10 MB each, and with 14 of 16 GB full the driver crashed. The app therefore reads a screen recording, which leaves
  about 45 MB per round, and restarts BlueStacks between two rounds when it uses 6 GB (*Restart BlueStacks At (GB)*).
  The crashes happened with Vulkan and with OpenGL; the renderer is not the cause.
- **The ADB port can change** when BlueStacks restarts (5555, 5556). If the app can't connect, refresh the device list.
- **Capture Method** in the app's settings makes no difference to playing: the tasks use their own recording, a picture
  takes about 0.1 seconds. The game keeps its 60 frames per second meanwhile.

If LDPlayer and BlueStacks run together, one port can show up under two names. Pick the entry whose
resolution matches, and close the emulator you don't use.

## When the game gets stuck

Events bring pages that the app doesn't know. It leaves them by their buttons: close, back or cancel if there is one,
else the only button, else the left one of two. It never presses a button with a price. If the page stays, it tries
other places and the back key, and keeps a picture in `unknown/` of its data folder. Restarting is the last step:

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

For this it restarts the game only, not the emulator.

## Tasks

| Task | What it does | Its settings |
|---|---|---|
| **Tsum Tsum** | Plays, and handles hearts in between | Used by all tasks: Japan version, Discord, ... |
| **Play Game** | Only plays | Skill, items, bubbles, stuck game, ... |
| **Hearts** | Only receives and sends hearts | What to receive and send, how often |
| **Pull Tsums** | Spends coins: keeps buying the box selected in the store | How many, 10 at once |
| **Bingo Missions** | Reads your bingo cards, chooses fitting Tsums and plays the missions | Which cards, how many rounds, items |

Only one runs at a time. Tsum Tsum uses the settings of Play Game and Hearts, so run it to do both.

**Hearts**, as measured in one run: a gift from the mailbox takes about 4 seconds one by one, *Receive All* takes a few
seconds for hundreds of hearts, and sending takes about 4 seconds per friend. A gift that contains a Tsum opens a page
of its own, which the original script can't close; the app does.

**Pull Tsums** buys 10 at a time (300,000 coins) where the store offers that, otherwise 1 at a time, until the
number you set is reached, the box is sold out, coins run out or you stop it. If the game refuses 10 because the
box is almost sold out, it goes on with 1 at a time. It never exchanges rubies.

**Bingo Missions** knows the missions of cards 1 to 54 and reads the numbers on the screen itself. The game says
which of your Tsums fit a mission; the app collects them on the page **Bingo**. Finding the cards takes about a
minute, then a few minutes per card; both are remembered.

Cards that are newer than the app are read by Claude (Haiku, the cheapest model), through
[Claude Code](https://claude.com/claude-code) on your computer and your own sign-in there. Only the pictures of those
cards and missions are sent. Without Claude Code the app plays all the cards it knows. The list of missions was checked with the
game and started from the [Disney Tsum Tsum Wiki](https://disneytsumtsum.fandom.com/wiki/Bingo).

Then it plays: all missions of a card count in every round, so it takes the Tsum that gets the most done, by the
missions it fits, its level and how earlier rounds went. From the results it estimates
how likely a Tsum is to reach a goal. If that is under 3%, it tries another one, the strong ones first. A mission that
none of them can do is left to you. Chains over 14 and coin, star and score bubbles get rounds
of their own: what is saved up for them spoils combos, score and skills. It never spends rubies, and it changes your own Tsum. More in [bingo-design.md](bingo-design.md).

It plays as usual, with small changes for some missions:

| Mission | What it does differently |
|---|---|
| A long chain | Saves up the most common Tsum and links only the others, without the skill, until the chain is long enough. Before letting go it counts what is really linked and adds what is missing. After two such chains it plays as usual. From 20 on it saves all round, mixes the board with the fan and by tilting, and links in steps of 8 |
| A kind of bubble | The same all round, but uses the skill and bubbles right after each chain, and links exactly as many as that bubble needs: 9 to 11 for time, 13 or 14 for star, 17 or 18 for coin, 21 or more for score |
| Combos | Chains of at most 4, but more of them |
| Fevers | The bar only fills between two fevers. So near the end of one it keeps the skill and the bubbles, and fills the bar with them at once |
| An exact number of coins, or their last digits | Plays normally until shortly before it. Then it watches the coin counter, links shorter and shorter chains and stops at the right number, without a bubble or a full skill, which the game would still use after the round. Only +Time and 5>4 as items. Played last, alone |
| The last digit of the score | Nothing: about one round in ten has it |

## Better Playing

On by default in **Play Game**. Instead of the script's own way it

- learns the characters from the board at the start of each round, whichever they are, and uses all of them;
- links chains as long as it can find, never planning the same Tsum twice (*Maximum Chain Number* is ignored);
- uses one screenshot per look for the board, the skill and whether the round is over;
- recognizes your own Tsum on the home page, remembers it, and plays the way that suits it.

Off plays exactly like the original script. Skills with their own board (e.g. Cabbage Mickey) may work better that way.

*Unlock Levels When Seen* unlocks a locked level when the results of a round show one. It costs coins and is off
by default.

### Mission rewards

*Collect Mission Rewards* (on the task **Tsum Tsum**) opens every kind of mission that has a red "!" on the home tab
and presses "collect all", which sends the rewards to the mailbox: today's missions and those of whatever event is on. It does that when a task starts and
every 3 hours. *Receive All Hearts* takes them out of the mailbox.

### Coins per minute

After each round the app reads the coins before and after the +Coin bonus and the price of the items. The page **Tsums**
shows the average of the last 30 rounds of each Tsum, menus included and items paid. The bonus is chance, mostly 1.1 to
1.5 times and sometimes 50, so the average one of your rounds, without the huge
ones, is counted for all of them.

*Stop After Rounds*, *Stop After (min)* and *Stop When Coins Fall Below* end the task between two rounds.

### Tsums with their own script

The page **Tsums** shows which one you are playing with, and the script of each. Below them are the skills of the
original script, which *Skill Type* chooses.

| Tsum | What is special |
|---|---|
| Gaston | Lets the board fill up with Gastons, links nearly all of them, and holds the last chain until the red is over |
| Captain Lightyear | Links his own Tsums first, taps for his skill where it clears most, and pops the bubbles it leaves one at a time |
| Jedi Luke | Links his own Tsums first, and tilts the phone during his skill so that more Tsums are at the edge he cuts |
| Rey & BB-8 | Rey clears alone until BB-8 is half full, then BB-8 starts and she clears up to three times during his skill |
| Masquerade Dress Malleus, Rose | Link different Tsums together while their skill lets them, and their own first |
| Driver Stitch, Night Chernabog, Fashion Hat Mickey, Snow Queen Elsa | Link their own Tsums first |
| Elsa | Taps the ice right after her skill. For a mission with a long chain she lets two or three skills freeze more first |
| Eeyore, Prince, Vanessa | For a mission with a long chain they fill the skill and save up their own Tsums, then turn others into ones that can be linked with them |
| King Candy | Swipes across the middle while his sweets fall: there each clears the most Tsums and often leaves a time bubble |
| Elsa & Olaf | Starts Olaf, waits for his ice bubbles, then starts Elsa, who clears the middle several times |
| Cinderella | Links all kinds of Tsums with each other during her skill, then pops the bubbles that clear most |

Captain Lightyear, Cinderella, Driver Stitch and Night Chernabog also tap the skill button after each chain: the skill starts
the moment it is full, and what is cleared after that already counts for the next one.

Any other Tsum plays with the shared linking and *Skill Type*. The app remembers that per Tsum, and you can change
it on the same page.

To add a script with an AI agent, type the Tsum's name on the page **Tsums** and copy the text there for the agent; it
is in `src/game/tsums/prompt.md`. The agent learns the skill from guides and by watching: `tools/round.py` plays
one round, films it and puts the pictures of the first skills side by side.

By hand: put `name.js` and a picture of the head from the home page, `name.png`, into
`src/game/tsums/`, and the name into `NAMES` in `tsums.py`. `play.js` explains what a script can contain.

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
| `src/game/host.py`, `prelude.js` | The functions that the script needs, run in QuickJS |
| `src/game/pages.js` | Extra screens for the script: BlueStacks' root warning (answered with 許可する, allow), store dialogs |
| `src/game/pull.js` | The Pull Tsums task |
| `src/game/bingo.py` | Finds bingo cards and chooses the Tsum |
| `src/game/bingo_cards.json` | The missions of all cards: goal, amount, in one round or in total, and which Tsum |
| `src/game/bingo_numbers.py`, `ai.py` | Read numbers on the bingo pages, and ask Claude about cards that aren't in the list |
| `src/game/play.js`, `board.py` | Better Playing: the round, and reading the board and planning chains |
| `src/game/tsums/` | The scripts for single Tsums, their pictures, and recognizing them |
| `tools/round.py` | Plays and films one round, to see how a skill works and what a script earns |
| `src/game/tilt.py` | Tilts the phone, through the window of BlueStacks |
| `src/game/images.py` | Its image functions, with OpenCV |
| `src/game/device.py` | The newest picture of a screen recording that stays on the emulator (or compressed `screencap`), Android's own `monkey --port` for touch. No root needed |
| `src/game/coins.py` | Reads what a round earned, what the items cost and how many coins you have |
| `src/game/bluestacks.py` | Restarts BlueStacks before it fills the graphics card |
| `src/game/rewards.js` | Collects the rewards of missions |
| `src/game/buttons.py` | Finds and reads the buttons on pages the script doesn't know |
| `src/game/watchdog.py` | Notices and restarts a stuck game, Discord alerts |
| `src/game/settings.py` | Builds the settings page from the script's `settings.js` |
| `tools/package.py` | Builds the ready-to-run download. GitHub runs it for every tag `v...` |
| `data/tsum/` | The script's files (heart sender records), kept on the PC |

**Updating the script:** copy the `.js` files from upstream's `scripts/com.r2studio.TsumBeta/src` over
`script/upstream/`, then run `.\.venv\Scripts\python -m pytest`. New settings and skills appear by themselves.
