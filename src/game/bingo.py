"""Bingo cards: finds them, reads their missions and which Tsums the game says fit, chooses one and sets it.

The missions of a card are the same for everyone, so they are in a table (bingo_cards.json: goal, amount, scope and
which Tsum, collected from the game and from disneytsumtsum.fandom.com). Only numbers have to be read then
(bingo_numbers.py). Cards and missions that aren't in the table, or look different, are read by an AI (ai.py).
The pages are recognized by their buttons. All places are for a screen of 1080x1920
NEVER tap the orange "!" above a mission, at (840, 303): it offers to spend rubies.
"""
import json
import logging
import math
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from src.game import bingo_numbers, buttons
from src.game.ai import AIError
from src.game.bingo_words import describe
from src.game.tsums import tsums

logger = logging.getLogger(__name__)

TABLE = json.loads((Path(__file__).parent / 'bingo_cards.json').read_text('utf-8'))
COLUMNS, ROWS = (208, 375, 540, 708, 875), (665, 833, 1000, 1168, 1336)  # the middle of the numbers on a card
HEADER = slice(345, 595), slice(95, 985)  # title, reward and number of a card
NUMBERED = slice(470, 590), slice(800, 985)  # its number: two cards may differ in nothing else
STARS = 530, 564, 598, 632, 665  # the middle of the five stars, 1438 down
BAR = slice(292, 334), slice(95, 960)  # how many cards are finished, and how they are sorted
MISSION = slice(290, 575), slice(60, 1020)  # the box with the text of a mission
CARDS, CLOSE, START, RIGHT, LEFT = (160, 1650), (540, 1650), (540, 1070), (1030, 930), (50, 930)
TSUMS, BACK = (988, 295), (180, 1655)  # the Tsum button above a mission, and leaving the page it opens
SET = 540, 1655  # makes the selected Tsum the own one
LIST_RIGHT, LIST_LEFT = (1030, 1190), (48, 1190)
SLOTS = [(188 + 235 * column, y) for y in (1075, 1330) for column in range(4)]
HEAD = 100  # the upper part of the picture of a Tsum, the level is below
SAME_TSUM = 11  # the same one differs by up to 10, also as the own one, another costume by 11.6 or more
MANY = 12  # missions or cards in one question
WEEK = 7 * 24 * 3600
MOST_PAGES = 40  # of Tsums that fit a mission
REWARDS = 'skill_ticket', 'premium_ticket', 'happiness_ticket', 'tsum', 'other'
# The play style a goal needs. A mission whose goal is unknown is left to the player.
STYLES = {**dict.fromkeys(('tsums', 'score', 'coins', 'exp', 'big_tsums', 'fever', 'bombs', 'score_bombs', 'coin_bombs',
                          'time_bombs', 'star_bombs', 'exp_bombs', 'plays', 'score_end'), 'normal'),
          'skills': 'own_first', 'my_tsums': 'own_first', 'chain': 'long_chain', 'combo': 'combo',
          'coins_exact': 'exact', 'coins_end': 'exact', 'other': 'unknown'}
LUCK = 0.1  # the last digit of a score
# How long a chain has to be for each kind of bubble, says game8.jp. With the item +Bubble it's one less, so not the
# longest that works. A shorter or longer one makes another kind. Those over 11 take a while to save.
BUBBLES = {'time_bombs': (9, 11), 'star_bombs': (13, 14), 'coin_bombs': (17, 18), 'score_bombs': (21, 25)}
ITEMS = {'score': 'bonusScore', 'coins': 'bonusCoin', 'exp': 'bonusExp', 'skills': 'bonus5to4', 'my_tsums': 'bonus5to4',
         'chain': 'bonus5to4', 'combo': 'bonus5to4', **dict.fromkeys(('bombs', 'score_bombs', 'coin_bombs',
                                                                    'time_bombs', 'star_bombs', 'exp_bombs'), 'bonusBubble')}
SKILL_CHAINS = {'elsa': 45, 'eeyore': 40, 'prince': 45, 'vanessa': 90}  # scripts of Tsums whose skill makes one long chain, and how long, says game8.jp
NEARLY = 0.9  # of a goal in one round: worth many more tries
MOST_SAVED = 8  # score bubbles that a round has time for if each one takes a chain of 21
EASY_CHAIN = 14  # up to here a chain comes up without much saving
ALL_ITEMS = 'bonusScore', 'bonusCoin', 'bonusExp', 'bonusTime', 'bonusBubble', 'bonus5to4', 'bonusCombo'
AGAIN = 6  # more rounds with a Tsum whose skill only changes others into own ones
GIVE_UP, PATIENT = 9, 25  # rounds without any progress of a total, and for a certain number of coins
UNTRIED = 0.25  # the chance that a new Tsum of level 50 finishes a mission for one round
HOPELESS = 0.03  # with less than this chance another round is not worth it


def _form(name, **fields):
    """A schema: a list of things with these fields."""
    thing = {'type': 'object', 'additionalProperties': False, 'required': list(fields), 'properties': fields}
    return {'type': 'object', 'additionalProperties': False, 'required': [name],
            'properties': {name: {'type': 'array', 'items': thing}}}


NUMBER, TEXT = {'type': 'integer'}, {'type': 'string'}
CARD_FORM = _form('cards', picture=NUMBER, number=NUMBER, reward={'enum': list(REWARDS)}, text=TEXT)
MISSION_FORM = _form('missions', picture=NUMBER, number=NUMBER, done={'type': 'boolean'}, text=TEXT, condition=TEXT,
                     goal={'enum': list(STYLES)}, amount=NUMBER, scope={'enum': ['one_play', 'total']},
                     progress=NUMBER, short=TEXT)
LEVEL_FORM = _form('levels', picture=NUMBER, level=NUMBER)
READ_LEVELS = '''Each picture, marked #1, #2, ..., shows a level like Lv12. For each one: "picture" is its mark, "level" the number after
Lv (0 if there is none).'''
READ_CARDS = '''Each picture, marked #1, #2, ..., is the top of a bingo card. For each one: "picture" is its mark, "number" the
big number at the right (0 if the picture shows no bingo card), "text" the reward as written after 全クリアで without をGET!!, "reward" its kind (tsum if it is the
name of a character).'''
READ_MISSIONS = '''Each picture, marked #1, #2, ..., is one mission of a bingo card. For each one: "picture" is its mark, "number" the number
in the circle, "done" whether it says CLEAR, "text" the mission as written, "condition" which Tsum must be used, as written, empty if
any, "goal" what counts ("tsums" any Tsums, "my_tsums" only マイツム, "chain" the length of one chain drawn with the finger, "bombs"
マジカルボム of any kind, "score_bombs", "coin_bombs", "time_bombs", "star_bombs" and "exp_bombs" only that kind, "plays" how often to play, "coins_exact"
exactly this many coins, "coins_end" the last digits of the coins, "score_end" the last digit of the score, "other" anything else), "amount" how much of it, "scope"
one_play or total (合計), "progress" the number before the slash in the last line (0 if it is a dash or missing), "short" the
mission in a few words in {language}.'''


# -- what a picture shows -----------------------------------------------------------------------------------------
def _yellow(frame, x, y):
    b, g, r = (int(v) for v in frame[y, x])
    return r > 200 and g > 140 and b < 90


def is_cards(frame):
    """The page with one bingo card, no mission opened. An event looks alike, but has no list button and grid."""
    white = (frame[292:334, 95:460].min(2) > 200).mean()
    return _yellow(frame, 80, 1690) and _yellow(frame, 400, 1690) and _yellow(frame, 800, 1690) and white > 0.1


def is_events(frame):
    """The list of events, on top of the darkened home page."""
    return _yellow(frame, 400, 1690) and not _yellow(frame, 80, 1690) and not _yellow(frame, 800, 1690)


def is_running(frame):
    """This card is the one being played: no button covers it. On an orange card the button isn't seen, but one that
    was never played shows no numbers."""
    return not any(x < 540 < x + w and y < START[1] < y + h for x, y, w, h in _buttons(frame)) and \
        bool(open_cells(frame))


def _buttons(frame):
    """Also the orange-red ones, which start something."""
    blue, green, red = cv2.split(frame.astype(np.int16))
    mask = ((red > 200) & (green > 90) & (green < 215) & (blue < 90)).astype(np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    return [box for box in buttons._boxes(mask, (300, 500), (120, 260), 0.6)]


def has_arrow(frame, place):
    x, y = place
    return frame[y, x].min() > 180


def open_cells(frame):
    """Where the numbers are that aren't done yet: those are nearly white, the others have the color of the card."""
    cells = []
    for y in ROWS:
        for x in COLUMNS:
            color = np.median(frame[y - 68:y - 52, x - 20:x + 20].reshape(-1, 3), 0)
            if color.min() > 0.5 * color.max():
                cells.append((x, y))
    return cells


def stars(frame):
    """How hard the card is: a filled star is white, in an empty one the color of the card is seen."""
    spots = [frame[1432:1444, x - 4:x + 5].reshape(-1, 3).astype(int) for x in STARS]
    return sum(int(np.median(spot.max(1) - spot.min(1)) < 40) for spot in spots)


def is_end(frame):
    """The empty page after the last card. Every card has stars, also a dark one that is paused."""
    return np.percentile(frame[1425:1450, STARS[0] - 30:STARS[-1] + 25].min(2), 95) < 72


def is_mission(frame):
    return np.median(frame[330:540, 330:930], (0, 1)).min() > 190


def is_tsums(frame):
    """The page with only those Tsums that fit a mission: the title is on pink."""
    b, g, r = (int(v) for v in np.median(frame[862:874, 150:480], (0, 1)))
    return r > 200 and g < 130 and b > g + 25  # a red card has as much green as blue there


def faces(frame):
    """[(place, picture)] of the Tsums on that page: the head, and the level below it."""
    found = []
    for x, y in SLOTS:
        b, g, r = (int(v) for v in np.median(frame[y - 10:y + 10, x - 96:x - 88], (0, 1)))
        if r > b + 20:  # pink, or yellow for the own Tsum; an empty place is blue
            found.append(((x, y), frame[y - 60:y + 95, x - 70:x + 70].copy()))
    return found


def _head(face):
    """A head, a bit blurred, and where it isn't background."""
    face = cv2.blur(face[:HEAD], (7, 7)).astype(np.int16)
    ground = np.median(np.hstack([face[2:, 1:6], face[2:, -6:-1]]).reshape(-1, 3), 0)
    inside = (np.abs(face - ground).max(2) > 45).astype(np.uint8)
    return face, cv2.erode(inside, np.ones((3, 3), np.uint8)) > 0


def same_face(one, other):
    """How much two heads differ. The background is another color for the own Tsum, it doesn't count."""
    (small, inside), (big, inside_big) = _head(one), _head(other)
    small, inside = small[18:88, 26:114], inside[18:88, 26:114]
    far = []
    for dx in (-2, 0, 2):
        for dy in (-2, 0, 2):
            part = slice(18 + dy, 88 + dy), slice(26 + dx, 114 + dx)
            differs, both = np.abs(big[part] - small).max(2), inside & inside_big[part]
            far.append((differs[both] if both.mean() > 0.35 else differs).mean())
    return min(far)


def bar(frame):
    """What is written there. If it changes, the cards are in other places."""
    return (frame[BAR].min(2) > 170).astype(np.uint8) * 255


def _rough(face):
    return cv2.resize(face[10:HEAD - 10, 20:-20], (8, 8), interpolation=cv2.INTER_AREA).astype(np.int16)


def can_set(frame):
    """A Tsum is selected that isn't the own one yet: the button is orange instead of blue."""
    b, g, r = (int(v) for v in frame[1600, 440])
    return r > 200 and b < 90


def sheet(pictures, across=2):
    """Many pictures in one, each with its mark: cheaper than one question for each."""
    marked = []
    for i, picture in enumerate(pictures, 1):
        bar = np.zeros((34, picture.shape[1], 3), np.uint8)
        cv2.putText(bar, f'#{i}', (8, 27), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
        marked.append(cv2.vconcat([bar, picture]))
    while len(marked) % across:
        marked.append(np.zeros_like(marked[0]))
    return cv2.vconcat([cv2.hconcat(marked[i:i + across]) for i in range(0, len(marked), across)])


def from_table(card, box):
    """The mission in this box, if the table has it and everything that can be read fits. Otherwise None."""
    number, line = bingo_numbers.mission(box), bingo_numbers.line(box)
    if not number or not line or not (saved := TABLE.get(str(card), {}).get('missions', {}).get(str(number))):
        return None
    goal, amount, scope, condition = (*saved, '')[:4]
    progress, needed, total = line
    if needed != amount or total != (scope == 'total'):
        return None
    return {'number': number, 'done': False, 'text': '', 'condition': condition, 'goal': goal, 'amount': amount,
            'scope': scope, 'progress': progress, 'short': describe(goal, scope, condition)}


# -- what is remembered -------------------------------------------------------------------------------------------
class Book:
    """The cards, their missions, and the heads of the Tsums that fit, in a folder."""

    def __init__(self, folder):
        self.folder = Path(folder)
        self.file = self.folder / 'bingo.json'
        self.cards, self.missions, self.tsums = [], {}, []
        self.read_at, self.levels = 0, {}
        self.fits = {}  # which Tsums fit a condition: other cards may have the same one
        try:
            saved = json.loads(self.file.read_text('utf-8'))
            self.cards, self.missions, self.tsums = saved['cards'], saved['missions'], saved['tsums']
            self.fits, self.read_at = saved['fits'], saved['read_at']
            self.levels = saved.get('levels', {})
        except (OSError, ValueError, KeyError):
            pass
        self._faces, self._looks, self._scripts = {}, {}, {}
        self._strong, self._best = {}, None

    def save(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        self.file.write_text(json.dumps({'cards': self.cards, 'missions': self.missions, 'tsums': self.tsums,
                                         'fits': self.fits, 'read_at': self.read_at,
                                         'levels': self.levels},
                                        indent=1, ensure_ascii=False), 'utf-8')

    def up_to_date(self, frame):
        """Whether the list of cards is still right. After a week there may also be new Tsums."""
        if not self.cards or not (self.folder / 'bar.png').exists():
            return False
        old = cv2.imread(str(self.folder / 'bar.png'), cv2.IMREAD_GRAYSCALE)
        return time.time() - self.read_at < WEEK and old is not None and \
            (cv2.absdiff(old, bar(frame)) > 128).mean() < 0.004

    def face(self, name):
        if name not in self._faces:
            self._faces[name] = cv2.imread(str(self.folder / f'{name}.png'))
        return self._faces[name]

    def scripts(self):
        """{Tsum: its script in the folder tsums}, for those that have one."""
        for name in self.tsums:
            if name not in self._scripts and self.face(name) is not None:
                self._scripts[name] = tsums.in_list(self.face(name))
        best = {}  # costumes of a character look alike: the most similar one it is
        for name, found in self._scripts.items():
            if found and found[1] > best.get(found[0], ('', 0))[1]:
                best[found[0]] = name, found[1]
        return {name: script for script, (name, _) in best.items()}

    def best(self):
        """{Tsum: {goal: how much it can do in one round}}, for those that are known to be strong at something."""
        if self._best is None:
            strong = json.loads((Path(__file__).parent / 'bingo_best.json').read_text(encoding='utf-8'))
            sheet = cv2.imread(str(Path(__file__).parent / 'bingo_best.png'))
            self._best = [(head, good) for head, (_, good) in zip(np.hsplit(sheet, len(strong)), strong)]
        for name in self.tsums:
            if name not in self._strong and self.face(name) is not None:
                far = [same_face(head, self.face(name)) for head, _ in self._best]  # costumes look alike: the nearest
                self._strong[name] = self._best[int(np.argmin(far))][1] if min(far) < SAME_TSUM else {}
        return {name: good for name, good in self._strong.items() if good}

    def know(self, face):
        """The name of the Tsum with this head, a new one if it was never seen."""
        look = _rough(face)
        for name in self.tsums:
            if name not in self._looks and self.face(name) is not None:
                self._looks[name] = _rough(self.face(name))
        likely = sorted(self._looks, key=lambda name: np.abs(self._looks[name] - look).mean())[:6]
        known = {name: same_face(face, self.face(name)) for name in likely}
        best = min(known, key=known.get, default=None)
        if best and known[best] < SAME_TSUM:
            old = self.face(best)
            if len(old) <= HEAD or cv2.absdiff(old[HEAD + 15:], face[HEAD + 15:]).mean() > 6:  # another level by now
                self._keep(best, face)
            return best
        name = f'tsum{max([int(n[4:]) for n in self.tsums], default=0) + 1}'
        self.tsums.append(name)
        self._keep(name, face)
        return name

    def _keep(self, name, face):
        self.folder.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(self.folder / f'{name}.png'), face)
        self._faces[name] = face
        self.levels.pop(name, None)  # has to be read

    def forget(self, name, condition):
        """It isn't in the list of the Tsums that fit this."""
        lists = [m['tsums'] for some in self.missions.values() for m in some if m['condition'] == condition]
        for names in [self.fits.get(condition, []), *lists]:
            while name in names:
                names.remove(name)
        self.save()

    def fitting(self, number):
        """[(Tsum, how many open missions of the card it fits)], the best first."""
        count = {}
        for mission in self.missions.get(str(number), []):
            for name in mission['tsums']:
                count[name] = count.get(name, 0) + 1
        return sorted(count.items(), key=lambda item: -item[1])


def ready(mission):
    return STYLES[mission['goal']] not in ('unknown', 'exact')


def chance(mission, name, level, script=None, best=None):
    """Roughly how much of this mission one round with this Tsum gets done, 0 to 1. Results count more than guesses.
    best: what it can do in a round, {goal: how much}."""
    tries, amount = mission.get('tries', {}), mission['amount']
    if mission['goal'] == 'score_end':
        return LUCK
    results = tries.get(name, [])
    if mission['scope'] == 'total':
        left = max(amount - mission['progress'], 1)
        if sum(len(r) for r in tries.values()) >= GIVE_UP and not any(sum(r) for r in tries.values()):
            return 0
        strength = 0.3 + 0.7 * level / 50
        if not results:  # about as good as the others were, a little better so that some are tried
            others = [gained for r in tries.values() for gained in r]
            usual = max(sum(others) / len(others) / left, 0.05) if others else 0.15
            return min(1.1 * strength * usual, 1)
        guess = 0.05 * left  # one unlucky round doesn't say much
        return min((sum(results) + guess) / (len(results) + 1) / left, 1)
    if not results and mission['goal'] == 'chain' and EASY_CHAIN < amount <= SKILL_CHAINS.get(script, 0):
        return 0.8
    if not results and (most := (best or {}).get(mission['goal'], 0)) >= amount:  # with a high skill level
        return min(0.3 * most / amount, 0.7)
    if not results:
        likely = UNTRIED * (0.3 + 0.7 * level / 50) ** 2 * 0.8 ** len(tries)  # others couldn't do it either
        return 0 if len(tries) >= 3 and likely < HOPELESS else likely
    # How far the goal is from what this Tsum usually does, compared to how much its rounds differ.
    parts, count = [result / amount for result in results], len(results)
    differ = math.hypot(max(statistics.pstdev(parts), 0.08), 0.13 / count)
    likely = 0.5 * math.erfc((1 - statistics.fmean(parts)) / differ / math.sqrt(2))
    if max(parts) >= NEARLY:  # it was that close once, so it can happen
        likely = max(likely, 0.12)
    likely *= 10 / (10 + count)  # not forever: with luck it would have worked by now
    if mission['goal'] == 'chain' and EASY_CHAIN < amount <= SKILL_CHAINS.get(script, 0):
        likely = max(likely, 0.8 * 0.7 ** count)  # such a round can go wrong, but others have no chance at all
    return likely if likely >= HOPELESS else 0


def saves(mission):
    """Whether it needs a round in which the skill, the bubbles and one kind of Tsum are saved up. The score, combos,
    fevers and skills of such a round are poor."""
    return mission['goal'] == 'chain' and mission['amount'] > EASY_CHAIN or \
        BUBBLES.get(mission['goal'], (0, 0))[0] > 11 and not by_skill(mission)


def by_skill(mission):
    """More score bubbles in a round than there's time to save up chains for: about 20 seconds each. A skill that clears
    that many Tsums leaves one too."""
    return mission['goal'] == 'score_bombs' and mission['scope'] == 'one_play' and mission['amount'] > MOST_SAVED


def plan(missions, levels, scripts=None, strong=None, elsewhere=()):
    """(the Tsum that gets the most done in a round, its missions), or None if nothing is left that it can play.
    All missions of a card count in every round, so one that fits several is better than a strong one for one. None as
    the Tsum: the one that is set, for missions that any Tsum can do. scripts: which Tsums have one of their own. strong: what some can do in
    a round. elsewhere: Tsums that can be set on another card, for missions that any Tsum can do."""
    scripts, strong = scripts or {}, strong or {}
    can = [m for m in missions if ready(m)]
    names = {name for m in can for name in m['tsums']}
    if free := [m for m in can if not m['condition']]:  # any Tsum can do these, so rather a strong one than what is set
        names |= {name for name in elsewhere if any(m['goal'] in strong.get(name, {}) for m in free) or
                  scripts.get(name) in SKILL_CHAINS and any(m['goal'] == 'chain' for m in free)}
    names = [*sorted(names), *([None] if free else [])]
    best, most = None, 0
    for saving in (False, True):  # two kinds of rounds
        fit = [m for m in missions if STYLES[m['goal']] != 'exact' and
               (saves(m) or m['scope'] == 'total' if saving else not saves(m))]
        for name in names:
            mine = [m for m in fit if name in m['tsums'] or not m['condition']]
            level = levels.get(name) or 10
            likely = lambda m: chance(m, name or 'own', level, scripts.get(name), strong.get(name))
            worth = sum(likely(m) * (0.4 if saving and not saves(m) else 1) for m in mine if ready(m))
            if worth > most and (not saving or any(saves(m) and likely(m) for m in mine)):
                best, most = (name, mine), worth
    return best or plan_exact(missions, levels, strong, scripts, elsewhere)


def plan_exact(missions, levels, strong=None, scripts=(), elsewhere=()):
    """A round for a certain number of coins has to stop there, so nothing else gets done in it. One skill of a strong Tsum
    can give more coins than are missing, so rather one of the lowest level, another one each time. The ones whose skill
    gives none by itself come first, and more than once, also if they have to be set on another card. It doesn't matter
    for the last digits."""
    strong = strong or {}
    changes = {name for name, good in strong.items() if good.get('changes')}
    for mission in missions:
        tries = mission.get('tries', {})
        changers = {name for name in changes & set(elsewhere) if len(tries.get(name, [])) < AGAIN}
        rounds = 0 if changers and mission['goal'] == 'coins_exact' else sum(map(len, tries.values()))
        if STYLES[mission['goal']] == 'exact' and rounds < PATIENT and (mission['tsums'] or not mission['condition']):
            if mission['goal'] != 'coins_exact':
                return max(sorted(mission['tsums']), key=lambda name: levels.get(name) or 0, default=None), [mission]
            names = mission['tsums'] or {name for m in missions for name in m['tsums']} | changers  # any that can be set
            return min(sorted(names), key=lambda name: (len(mission.get('tries', {}).get(name, [])) - (AGAIN if name in changes else 0),
                                                        name in strong or name in scripts,
                                                        levels.get(name) or 99), default=None), [mission]
    return None


def aims(missions, strong=None):
    """What play.js has to do differently for these missions, one after the other. The long chains first: twice, in
    case the game misses a Tsum. Then the kind of bubble with the fewest left, all round. strong: what the own Tsum can
    do. 'changes': its skill only changes others into own ones, so it gives no coins by itself. A kind of bubble: its
    skill leaves them, so saving up for long chains would only cost time."""
    found, strong = [], strong or {}
    if exact := [m for m in missions if STYLES[m['goal']] == 'exact']:
        amount = exact[0]['amount']
        return [{'exact': amount, 'every': (100 if amount > 9 else 10) if exact[0]['goal'] == 'coins_end' else 0,
                 **({'changes': True} if strong.get('changes') else {})}]
    if chains := [m['amount'] for m in missions if m['goal'] == 'chain']:  # the longest one finishes the others too
        # A skill or bubble in between would clear what is saved, and more than 20 of one kind take most of a round.
        most = max(chains)
        found.append({'least': most, 'most': most + 2, 'times': 2, 'hold': 25000} if most < 20 else
                     {'least': round(0.93 * most), 'want': most, 'most': most + 2, 'times': 2, 'hold': 90000})
    bubbles = [m for m in missions if m['goal'] in BUBBLES and m['goal'] not in strong and not by_skill(m)]
    combos = any(m['goal'] == 'combo' for m in missions)
    if bubbles and (not combos or any(map(saves, bubbles))):
        goal = min(bubbles, key=lambda m: (m['amount'] - m['progress']) / m['amount'])['goal']
        least, most = BUBBLES[goal]
        found.append({'least': least, 'most': most, **({'hold': 12000} if least > 11 else {})})
    elif combos:
        found.append({'short': 4})
    elif any(m['goal'] == 'fever' for m in missions):
        found.append({'fever': True})
    return found


def choose(cards, missions, reward='skill_ticket', hardest=5, order='easy'):
    """The cards to work on, in this order. Those whose missions were never read first."""
    key = {'easy': lambda c: (c['stars'], c['number']), 'hard': lambda c: (-c['stars'], c['number']),
           'number': lambda c: c['number']}[order]
    fit = [c for c in cards if reward in ('all', c['reward']) and c['stars'] <= hardest]
    return sorted(sorted(fit, key=key), key=lambda c: str(c['number']) in missions)


# -- walking through the pages ------------------------------------------------------------------------------------
class Lost(Exception):
    """A page looks different from what is expected."""


class NotThere(Lost):
    """The Tsum isn't in that list. It is taken off, so that another one is chosen."""


class Reader:
    def __init__(self, device, book, ask, sleep=time.sleep, log=print, language='English'):
        self.device, self.book, self.ask = device, book, ask
        self.sleep, self.log, self.language = sleep, log, language
        self.place = None  # which card of the list is shown, if known
        self.running = None  # the number of the card being played, and the picture of it
        self.own = None  # the Tsum that was set last

    def look(self, sharp=False):
        """sharp: in full size. The usual, faster pictures are smaller, small digits are blurred there."""
        frame = self.device.screencap() if sharp else self.device.screenshot()
        if frame.shape != (1920, 1080, 3):
            frame = cv2.resize(frame, (1080, 1920), interpolation=cv2.INTER_AREA)
        return frame

    def tap(self, place, wait=0.5):
        width, height = self.size
        x, y = place[0] * width / 1080, place[1] * height / 1920
        self.device.touch_down(x, y)
        self.sleep(0.05)
        self.device.touch_up(x, y)
        self.sleep(wait)

    @property
    def size(self):
        if not hasattr(self, '_size'):
            height, width = self.device.screenshot().shape[:2]
            self._size = width, height
        return self._size

    def wait(self, right, area=(slice(None), slice(None)), seconds=6, moving=lambda frame: False):
        """The picture once it is right and nothing moves in that area any more. None if that doesn't happen.
        moving: a page on which something always moves, there it only has to be seen twice."""
        last, until = None, time.monotonic() + seconds
        while True:
            frame = self.look()
            part = frame[area].astype(np.int16)
            if right(frame) and last is not None and (np.abs(part - last).mean() < 1.5 or moving(frame)):
                return frame
            if time.monotonic() > until:
                return None
            last = part if right(frame) else None
            self.sleep(0.15)

    def soon(self, right, seconds):
        """Waits until the picture is right, moving or not. False if that doesn't happen."""
        until = time.monotonic() + seconds
        while not right(self.look()):
            if time.monotonic() > until:
                return False
            self.sleep(0.05)
        return True

    def open_cards(self):
        """From the home page, or from any page of the cards."""
        for _ in range(6):
            frame = self.wait(lambda f: is_cards(f) or is_events(f) or _yellow(f, 80, 1690), HEADER, 8,
                              moving=is_events)  # the badge of a new event
            if frame is None:
                break
            if not is_cards(frame):
                self.place = None
            if is_mission(frame) and not is_events(frame):  # its box covers what is written above the card
                self.tap(CLOSE, 1.5)
                continue
            if is_cards(frame):
                return frame
            if not is_events(frame):  # home, or the page of an event
                self.tap(CARDS, 0.3)
                self.soon(lambda f: is_cards(f) or is_events(f), 3)
                continue
            for _ in range(5):  # the bingo cards are on the last page of the list
                if not has_arrow(frame, (1034, 902)):
                    break
                self.tap((1034, 902), 1.2)
                frame = self.look()
            for place in ((342, 800), (760, 800)):
                self.tap(place, 1.5)
                if (frame := self.wait(is_cards, HEADER, 3)) is not None:
                    return frame
                if is_events(self.look()):
                    continue
                break
        raise Lost('Could not open the bingo cards.')

    def turn(self, arrow, frame):
        """The next card in that direction."""
        before = frame[NUMBERED].astype(np.int16)
        for _ in range(3):
            self.tap(arrow, 0.3)
            now = self.wait(lambda f: is_cards(f) and np.abs(f[NUMBERED].astype(np.int16) - before).mean() > 2, HEADER, 3)
            if now is not None:
                return now
        raise Lost('The bingo cards do not turn.')

    def first_card(self, frame):
        while has_arrow(frame, LEFT):
            frame = self.turn(LEFT, frame)
        return frame

    def questions(self, pictures, text, form, name, right, many=MANY, across=2):
        """Asks about all pictures, a few at a time, and once more for those with an impossible answer."""
        found = [None] * len(pictures)
        for _ in range(2):
            missing = [i for i, answer in enumerate(found) if answer is None]
            parts = [missing[start:start + many] for start in range(0, len(missing), many)]
            with ThreadPoolExecutor(4) as pool:  # each question takes some 6 seconds
                results = list(pool.map(lambda p: self.ask([sheet([pictures[i] for i in p], across)], text, form)[name], parts))
            for part, answers in zip(parts, results):
                marks = [a['picture'] for a in answers]
                for a in answers:
                    if 1 <= a['picture'] <= len(part) and marks.count(a['picture']) == 1 and right(a):
                        found[part[a['picture'] - 1]] = {k: v for k, v in a.items() if k != 'picture'}
            if None not in found:
                return found
        raise AIError('The AI could not read everything. Try again.')

    def cards(self):
        """The cards that aren't finished. Only read again if something has changed."""
        frame = self.open_cards()
        return self.book.cards if self.book.up_to_date(frame) else self.read_cards(frame)

    def read_cards(self, frame=None):
        """All cards that aren't finished, in the order the game shows them."""
        frame = self.first_card(self.open_cards() if frame is None else frame)
        shown = bar(frame)
        pictures, hard, numbers = [], [], []
        while not is_end(frame):
            numbers.append(bingo_numbers.card(frame[NUMBERED]))
            pictures.append(cv2.resize(frame[HEADER], (445, 125), interpolation=cv2.INTER_AREA))
            hard.append(stars(frame))
            if not has_arrow(frame, RIGHT):
                break
            frame = self.turn(RIGHT, frame)
        self.log(f'Found {len(pictures)} bingo cards')
        cards = [{'number': n, 'reward': TABLE[str(n)]['reward'], 'text': TABLE[str(n)]['text']}
                 if str(n) in TABLE and numbers.count(n) == 1 else None for n in numbers]
        if unknown := [i for i, card in enumerate(cards) if card is None]:
            answers = self.questions([pictures[i] for i in unknown], READ_CARDS, CARD_FORM, 'cards',
                                     lambda c: 0 < c['number'] < 1000)
            for i, answer in zip(unknown, answers):
                cards[i] = answer
        cards = [{**card, 'stars': count} for card, count in zip(cards, hard)]
        if len({c['number'] for c in cards}) < len(cards):
            raise AIError('The AI could not read everything. Try again.')
        self.place = len(cards) - (not is_end(frame))
        self.book.cards, self.book.fits, self.book.read_at = cards, {}, time.time()
        self.book.save()
        cv2.imwrite(str(self.book.folder / 'bar.png'), shown)
        return cards

    def go_to(self, number):
        """Shows a card, and makes it the one being played. The other one keeps its progress."""
        place = [c['number'] for c in self.book.cards].index(number)
        frame = self.open_cards()
        if self.place is None and self.running and is_running(frame) and \
                np.abs(frame[NUMBERED].astype(np.int16) - self.running[1]).mean() < 2:
            self.place = [c['number'] for c in self.book.cards].index(self.running[0])
        if self.place is None:
            frame, self.place = self.first_card(frame), 0
        while self.place != place:
            step = 1 if place > self.place else -1
            frame = self.turn(RIGHT if step > 0 else LEFT, frame)
            self.place += step
        if is_running(frame):
            self.running = number, frame[NUMBERED].astype(np.int16)
            return frame
        self.tap(START, 1)
        idle = 0  # how often in a row nothing was there to answer
        for _ in range(16):
            frame = self.look()
            if is_cards(frame) and is_running(frame) and (frame := self.wait(is_cards, HEADER)) is not None:
                self.running = number, frame[NUMBERED].astype(np.int16)
                return frame
            if not is_cards(frame) and (ok := buttons.find(frame, 'ok')) and buttons.find(frame, 'cancel'):
                self.tap(ok, 1)  # "pause the current card?"
                idle = 0
            elif not is_cards(frame) and is_mission(frame):  # played for the first time: "mission 1 clear"
                self.tap((540, 430), 1)
                idle = 0
            elif (idle := idle + 1) % 3 == 0:  # the tap got lost, or a notice is in the way
                self.tap(START if is_cards(frame) else [*buttons.ways_out(frame), buttons.Exit.ELSEWHERE[0]][0], 1)
            self.sleep(0.7)
        raise Lost('Could not start the bingo card.')

    def ask_missions(self, card, frame, cells):
        """Opens the missions in these cells of the card that is shown, and reads them."""
        pictures, missions, before = [], [], frame[MISSION].astype(np.int16)
        for cell in cells:
            for _ in range(3):
                self.tap(cell, 0.25)
                frame = self.wait(lambda f: is_mission(f) and np.abs(f[MISSION].astype(np.int16) - before).mean() > 0.8,
                                  MISSION, 2.5)
                if frame is not None:
                    break
            else:
                raise Lost('A mission does not open.')
            mission = from_table(card, frame[MISSION])
            for _ in range(4 if str(card) in TABLE else 0):  # blurred, or it may still have been moving
                if mission:
                    break
                self.sleep(0.4)
                if is_mission(later := self.look(sharp=True)):
                    frame, mission = later, from_table(card, later[MISSION])
            before = frame[MISSION].astype(np.int16)
            pictures.append(frame[MISSION])
            missions.append(mission)
        if unknown := [i for i, mission in enumerate(missions) if mission is None]:
            self.log(f'Asking the AI about {len(unknown)} missions')
            small = [cv2.resize(pictures[i], None, fx=.62, fy=.62, interpolation=cv2.INTER_AREA) for i in unknown]
            answers = self.questions(small, READ_MISSIONS.replace('{language}', self.language), MISSION_FORM, 'missions',
                                     lambda m: 1 <= m['number'] <= 25 and m['amount'] > 0 and m['progress'] >= 0)
            for i, answer in zip(unknown, answers):
                missions[i] = answer
        if len({m['number'] for m in missions}) < len(missions):
            raise AIError('The AI could not read everything. Try again.')
        return missions

    def read_missions(self, number):
        """The open missions of a card, with the Tsums that fit each."""
        frame = self.go_to(number)
        cells = open_cells(frame)
        self.log(f'Reading {len(cells)} missions of bingo card {number}')
        missions = self.ask_missions(number, frame, cells)
        tries = {m['number']: m.get('tries', {}) for m in self.book.missions.get(str(number), [])}
        for cell, mission in zip(cells, missions):
            wanted = mission['condition'] = mission['condition'].removesuffix('を使って')
            if wanted and not mission['done'] and wanted not in self.book.fits:
                self.book.fits[wanted] = self.read_tsums(cell)
                self.book.save()  # it takes a while: go on from here if it is stopped
                self.log(f"Mission {mission['number']}: {len(self.book.fits[wanted])} of your Tsums fit")
            mission.update(tsums=self.book.fits.get(wanted, []), cell=list(cell),
                           tries=tries.get(mission['number'], {}))
        self.book.missions[str(number)] = [m for m in missions if not m.pop('done')]
        self.read_levels()
        self.book.save()
        return self.book.missions[str(number)]

    def read_levels(self):
        names = [n for n in self.book.tsums if n not in self.book.levels and len(self.book.face(n)) > HEAD]
        for name in names:
            if found := bingo_numbers.level(self.book.face(name)):
                self.book.levels[name] = found
        if names := [name for name in names if name not in self.book.levels]:
            pictures = [self.book.face(name)[HEAD + 10:] for name in names]
            levels = self.questions(pictures, READ_LEVELS, LEVEL_FORM, 'levels', lambda a: 0 <= a['level'] <= 50, 40, 5)
            self.book.levels.update({name: a['level'] for name, a in zip(names, levels)})

    def known(self, number):
        """The open missions of a card that was read before, without those that are finished by now."""
        saved = self.book.missions.get(str(number))
        if not saved or any('cell' not in m for m in saved):
            return self.read_missions(number)
        cells = [list(cell) for cell in open_cells(self.go_to(number))]
        self.book.missions[str(number)] = [m for m in saved if m['cell'] in cells]
        self.book.save()
        return self.book.missions[str(number)]

    def results(self, number, name, played):
        """After a round: which of the missions it was played for are finished, and how far the others got."""
        frame = self.open_cards()
        if not self.book.up_to_date(frame):
            self.read_cards(frame)
            if number not in [c['number'] for c in self.book.cards]:  # finished cards leave the list
                done, self.book.missions[str(number)] = self.book.missions[str(number)], []
                self.book.save()
                return done, []
        frame = self.go_to(number)
        cells = [list(cell) for cell in open_cells(frame)]
        missions = self.book.missions[str(number)]
        done = [m for m in missions if m['cell'] not in cells]
        left = [m for m in missions if m['cell'] in cells]
        again = [m for m in left if m['number'] in played]
        answers = self.ask_missions(number, frame, [m['cell'] for m in again]) if again else []
        for mission, now in zip(again, answers):
            if now['number'] != mission['number']:
                raise AIError('The AI could not read everything. Try again.')
            gained = now['progress'] - (mission['progress'] if mission['scope'] == 'total' else 0)
            mission['progress'], mission['amount'] = now['progress'], now['amount']
            mission.setdefault('tries', {}).setdefault(name or 'own', []).append(gained)
        self.book.missions[str(number)] = left
        self.read_levels()  # of a Tsum that got stronger
        self.book.save()
        return done, again

    def set_tsum(self, mission, name):
        """Makes one that fits this mission the own Tsum. The card has to be shown."""
        self.own = None  # until it is done
        for frame in self.pages(mission['cell']):
            place = next((place for place, face in faces(frame) if self.book.know(face) == name), None)
            if place:
                break
        else:
            self.book.forget(name, mission['condition'])
            raise NotThere('The chosen Tsum is not in the list.')
        self.tap(place, 0.2)
        if self.soon(can_set, 1.5):  # otherwise it is the own one already
            self.tap(SET, 0.2)
            self.soon(lambda f: not is_tsums(f), 1.5)
            for _ in range(8):  # "it is set now"
                if self.soon(is_tsums, 0):
                    break
                self.tap((540, 880), 0.2)
                self.soon(is_tsums, 0.7)
        self.leave_tsums()
        self.own = name

    def elsewhere(self, number):
        """The Tsums that the missions of the other cards allow to set, and on which card."""
        cards = [c['number'] for c in self.book.cards]
        near = sorted((n for n in cards if n != number), key=lambda n: abs(cards.index(n) - cards.index(number)))
        return {name: n for n in reversed(near) for m in self.book.missions.get(str(n), []) if 'cell' in m
                for name in m['tsums']}

    def borrow(self, number, name):
        """Makes one the own Tsum that no mission of this card allows to set: on another card, then back to this one."""
        if name == self.own:
            return
        while other := self.elsewhere(number).get(name):
            mission = next((m for m in self.known(other) if name in m['tsums']), None)
            if mission:  # not finished by now
                self.log(f'Setting {name} on bingo card {other}')
                self.set_tsum(mission, name)
                self.go_to(number)
                return
        raise Lost('The chosen Tsum can no longer be set on another card.')

    def pages(self, cell):
        """Opens the list of Tsums that fit the mission in this cell, and shows all its pages."""
        self.tap(cell, 0.3)
        if self.wait(is_mission, MISSION, 3) is None:
            raise Lost('A mission does not open.')
        self.tap(TSUMS, 0.3)
        area = slice(960, 1430), slice(80, 1000)
        frame = self.wait(is_tsums, area)
        for arrow in (LIST_LEFT, LIST_RIGHT):  # it opens where the own Tsum is
            for _ in range(MOST_PAGES):
                if frame is None:
                    raise Lost('The list of Tsums does not open.')
                yield frame
                if not has_arrow(frame, arrow):
                    break
                self.tap(arrow, 0.2)
                frame = self.wait(is_tsums, area)

    def leave_tsums(self):
        self.tap(BACK, 0.3)
        if self.wait(lambda f: not is_tsums(f) and _yellow(f, 400, 1690), MISSION) is None:
            raise Lost('The list of Tsums does not close.')

    def read_tsums(self, cell):
        names = [self.book.know(face) for frame in self.pages(cell) for _, face in faces(frame)]
        self.leave_tsums()
        return list(dict.fromkeys(names))

    def close(self):
        self.place = None
        frame = self.look()
        if _yellow(frame, 80, 1690) and _yellow(frame, 400, 1690):
            self.tap(CLOSE, 0.3)
