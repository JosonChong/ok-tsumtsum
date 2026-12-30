# Playing bingo missions: design

Status: reading and playing bingo cards is built, events are not. Checked on 28 December 2026 in the Japanese game with cards 2 and 3.

## The idea

The app does all the tapping and playing. The AI only reads and decides, a few times per card.

```
open the card -> read the missions (AI) -> the game lists the matching Tsums
      ^                                              |
      |                                              v
look at the result <- play a round <- choose Tsum, items, play style (AI)
```

It doesn't know any card by heart. It reads what is on the screen, so future cards work the same way.

## What the game already tells us

| Question | Where |
|---|---|
| Which missions are open | The card: finished numbers are filled in |
| What a mission wants, and the last result | Tap its number |
| Which of my Tsums count ("with a beak", "initial D") | The Tsum button above the mission: the game shows only those that match |
| What a Tsum can do | Tap it there: name, skill in words, skill level, strength |
| Whether a round helped | The last result or total of the mission |

So the AI never has to guess which Tsums have a beak, and guides from the web are only a last resort. Guides can also be
out of date: an old one for card 2 asks for 1,000 three-eyed aliens, the game now wants 5,000.

## Which cards to play

The user chooses, the app finds the cards that fit:

- **Cards**: Bingo, Event, or both. Event first if both, because events end.
- **Reward**: All, Skill Ticket, Premium Ticket, Happiness Ticket, A Tsum.
- **Order**: Easy first, hard first, or by number. The most finished card first is another good one.
- **Hardest**: up to how many stars.

Every card says its reward, its number and its stars, also without starting it ("clear all to get a skill ticket"), and
the game can hide finished cards. On this account the unfinished cards with a skill ticket are 15, 23, 25, 30, 34, 36,
38, 47 and 51. They are also the hardest: 4 or 5 stars. The app remembers the list and only looks again for new cards.

A card with one mission that can't be done never gives its reward. So the app reads the whole card first, and says
"24 of 25 look possible" before it spends hours on it.

## Events

Events look different every month, but have the same parts: a card with an end date, missions, and "how to play".

1. **How to play** can be opened without starting the event. The AI reads those few pages once per event: what to
   collect, which Tsums have a bonus, when new parts open.
2. **Missions**: if tapping one shows the same kind of box as on a bingo card, everything works as for bingo.
   Otherwise the AI gets the picture of the page and marks where the missions are. The app checks that a tap there
   opens a mission.
3. **Bonus Tsums** are preferred when they match the mission.
4. **Things to collect during a round** (this month: jars of powder in bubbles, and lights during fever) are the hard part.
   What is popped or linked anyway needs nothing. Anything else needs a new style, and is reported until it exists.

Starting an event pauses the bingo card, its progress is kept. Lotteries and events that cost something are left out.

Seen so far: "how to play" of the wreath event of December 2026. No event with a bingo card is on now, so that
one is still to be checked when the next one comes.

## Steps

1. **Read.** Tap each open number, take the pictures, send 12 missions at once. Back comes for each one: condition,
   goal (score, coins, chain, combo, fever, skills, ...), amount, in one play or in total, progress. The app checks the
   numbers of the missions against the card and that every value is possible, otherwise it asks again.
2. **Match.** Open the list of matching Tsums of each mission and recognize them by their pictures. A Tsum seen for the
   first time is tapped once, and its name, skill and skill level are remembered.
3. **Plan.** All missions of a card count in every round. The app counts which Tsum fits the most open missions, and the
   AI chooses among the best ones, with a play style and items.
4. **Play** with the normal Play Game code, plus the play style.
5. **Learn.** Read the result. Near the goal: again. Far from it after 3 rounds: the next Tsum or style. After 3
   plans: ask the stronger model, with a guide from the web. Still nothing: skip the mission and tell the user why.
   What worked is remembered for this kind of mission and Tsum.

## Play styles

| Style | For | Exists? |
|---|---|---|
| Normal, with the Tsum's own script | Score, coins, Exp, number of Tsums | yes |
| Own Tsum first, skill at once | Number of skills | yes |
| Long chains | Chains of 18 or more | yes: saves up one kind, clears the others, then links it |
| Combo | Number of combos | yes: more, but short chains |
| One kind of bubble | Time, star, coin and score bubbles | yes: chains of just the length that makes it |
| Normal | Fevers, magical bubbles, big Tsums | yes, they happen along the way |

Some missions are luck, like "the last digit of the score is 1": normal play until it happens.
New goals in future cards that need a new style are skipped and reported, not guessed at.

## Which AI model

Both read 35 real missions twice from pictures, and planned 10 of them twice. Correct means every value was right.

| | Haiku 5.5 | Sonnet 5.6 |
|---|---|---|
| Missions read correctly | 70 of 70 | 69 of 70 |
| Best of 5 Tsums for "6 skills in one play" | White Rabbit, twice | White Rabbit, twice |
| Items | sensible, forgot 5>4 for skills | sensible, but a lot of them |
| Cost of reading and planning one card | about $0.006 | about $0.07 |

**Haiku is enough** for reading and normal planning. Items follow a fixed table in the app, so it can't forget 5>4.
Sonnet is only for a mission that Haiku's plans failed.

Not tested yet: whether the plans really finish missions, planning a whole card at once, cards with 5 stars,
and reading single Tsums. Searching the web costs extra.

## Without an AI

The missions of a card are the same for everyone. Read once, they can be shipped with the app as a table, so most
people need no AI for known cards: a simple rule picks the Tsum that fits the most missions. The AI is for new cards
and missions that don't work out. For that, the app uses Claude Code on the
computer, signed in with the user's own subscription. No API key is needed.

## Safety

- **The orange "!" above some missions costs 10 rubies.** Never tapped. Any page with a ruby price is cancelled.
- The "+" next to level and skill, and the store, are never tapped.
- The AI can only choose from lists (Tsum, style, items). It never says where to tap.
- Limits per card: rounds, coins for items, and money for the AI. When one is reached it stops and says so.
- Only pictures of missions and Tsums are sent, no names of friends.
- Changing the card asks "pause the current card?". Progress is kept, and the app only does it for cards that fit the user's choice.

## Order of building

1. The list of cards with reward and stars, the choice of cards, and reading a card: shows the missions with the
   matching Tsums. **Done.**
2. Play missions that need no new style, and read the results. This is the first useful version. **Done.**
3. Long chains, combos and kinds of bubbles, as small changes to normal play. **Done.**
4. The table of known cards, and reading numbers without an AI. **Done.** The second model and web guides are open.
5. Events: first those with the same mission box, then the others.
