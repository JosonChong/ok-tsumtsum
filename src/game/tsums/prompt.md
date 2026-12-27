Add support for the Tsum "{name}" to my Tsum Tsum app in {project}.

Goal: earn as many coins per minute as possible with this Tsum. Its Skill Type, if I know it: {skill}.

1. Read docs/details.md ("Tsums with their own script", "How it works"), the comment above `playBetter.tsums` in src/game/play.js, which lists what a script can contain, and the scripts in src/game/tsums/. lightyear.js is a skill with taps, rey.js one with two buttons, stitch.js the shortest one.
2. Find out how the skill works at my skill level: how many Tsums fill it, what it clears, how long it lasts, what I have to do meanwhile, and how good players earn coins with it. Learn it in this order:
   - Search the web for the Tsum's Japanese name and スキル, コイン稼ぎ. Guides know the numbers and the best way to play, but rarely the exact timing.
   - Watch it: ask me to make it My Tsum and open the game's home page, and whether you may play test rounds. Then run .\.venv\Scripts\python tools\round.py play <id>1 playStyle="stitch". It plays one round and films it. Look at data/rounds/<id>1/skills.jpg: when does the board move again after the skill starts, where are Tsums cleared, does anything new appear to tap or link? `show` in the same tool gives you closer pictures.
   - Ask me what is still unclear, don't guess.
3. Write src/game/tsums/<id>.js, <id> being a short name in lowercase letters. Only what is special about this Tsum goes there, linking is shared. If the skill needs nothing special, `skillType: 'burst'`, `mash: true` and `ownFirst: true` are enough. If different Tsums can be linked together during the skill, they have a green or gold outline: `glow`. That alone made Malleus earn 2.6 times as much.
4. Save the picture of its head as src/game/tsums/<id>.png, exactly the area `HEAD` in tsums.py of a 1080x1920 screenshot of the home page with this Tsum as My Tsum. {picture}
5. Add `'<id>': 'English name 日本語名'` to `NAMES` in tsums.py, its name in the other languages to i18n/texts.json (then run .\.venv\Scripts\python tools\translate.py), and a line to the table in docs/details.md.
6. Add a test to tests/test_app.py like those of the other Tsums, and run all tests: .\.venv\Scripts\python -m pytest
7. Improve it: play a round with the script, look at what each skill cleared, change one thing (timing, places, order), play again. Compare several rounds with and without the script in coins per minute, with the same items, and before the +Coin bonus, which is chance: rounds of one Tsum differ by half, so one round proves nothing. Keep only what earns more, and tell me the numbers.

Don't change script/upstream/. Never spend rubies, and ask before you unlock levels or buy anything. Don't commit unless I ask you to.
