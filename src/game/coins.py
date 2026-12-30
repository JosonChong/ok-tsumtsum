"""What each round earned, read from the screen: the coins before and after the +Coin bonus, and what the items cost.

+Coin multiplies the coins of a round by chance, mostly by 1.1 to 1.5 but sometimes by 50, so Tsums are compared by
their coins before the bonus.
"""
import json
import logging
import time
from collections import Counter, deque
from pathlib import Path

import cv2
import numpy as np

logger = logging.getLogger(__name__)
# left, top, width, height on a screen 1080 pixels wide
CLOCK = 95, 225, 140, 80  # the seconds left, during a round
DURING = 380, 280, 320, 86  # the counter at the top during a round
DURING_PLUS, PLUS_COIN = (545, 280, 250, 86), (562, 310, 32, 32)  # the same if the own Tsum is a "+" one
RESULT = 325, 1045, 515, 85  # on the page with the score
SKILL = 765, 670, 75, 70  # the 6 of スキル 6/ 6 on the page of the Tsums
PRICES = [(110 + 220 * column + 45, y, 150, 56) for y in (1005, 1278) for column in range(4)]
ITEMS = [(203 + 220 * column, y) for y in (880, 1150) for column in range(4)]  # somewhere on the button above the price
OWNED = 385, 195, 405, 55  # all coins of the player, at the top outside of rounds
MENUS = 40  # seconds between two rounds, if the app hasn't seen it
IDLE = 60  # more than this between two rounds was something else, such as hearts
EVERY = 0.3  # seconds between two looks at the counter
LAST = 30  # rounds of a Tsum that count
HUGE = 2  # a bonus from here on is luck
W, H = 24, 24
DIGITS = cv2.imread(str(Path(__file__).parent / 'digits.png'), cv2.IMREAD_GRAYSCALE)


def _cut(frame, area):
    scale = frame.shape[1] / 1080
    x, y, w, h = (round(v * scale) for v in area)
    part = frame[y:y + h, x:x + w]
    return part if scale == 1 or not part.size else cv2.resize(part, area[2:], interpolation=cv2.INTER_AREA)


def shapes(image):
    """The white digits, from left to right, each as a W x H picture. Also when the screen is dimmed."""
    white = image.min(2).astype(np.float32)
    top = np.percentile(white, 99.5)
    if top < 40:
        return []
    mask = (white > 0.6 * top).astype(np.uint8)
    boxes = [b[:4] for b in cv2.connectedComponentsWithStats(mask, connectivity=4)[2][1:]]
    boxes = [b for b in boxes if b[2] < 45 and b[1] > 0 and b[1] + b[3] < len(image)]
    high = max((b[3] for b in boxes), default=0)
    if high < 20:
        return []
    found = []
    for x, y, w, h in sorted(map(tuple, boxes)):
        if h < 0.8 * high:  # a comma, or dirt
            continue
        small = cv2.resize(white[y:y + h, x:x + w] / top, (min(max(round(w * H / h), 1), W), H), interpolation=cv2.INTER_AREA)
        side = W - small.shape[1]
        found.append(cv2.copyMakeBorder(small, 0, 0, side // 2, side - side // 2, cv2.BORDER_CONSTANT))
    return found


def _digit(shape, font=0):
    row = DIGITS[font * H:(font + 1) * H]
    scores = [1 - np.abs(shape - row[:, i * W:(i + 1) * W] / 255).mean() for i in range(10)]
    return int(np.argmax(scores)), max(scores)


def read(image):
    """The number right of a coin, None if there isn't one that is easy to read."""
    b, g, r = (image[..., i].astype(int) for i in range(3))
    if ((r > 1.8 * b) & (g > 1.2 * b) & (r > 30)).sum() < 250:  # the coin
        return None
    number = ''
    for shape in shapes(image):
        digit, score = _digit(shape)
        if score < 0.88:
            return None
        number += str(digit)
    return int(number) if number else None


def during(frame):
    """The coins of the round so far. With a "+" Tsum there is a second counter, and the coins are on its right."""
    b, g, r = (_cut(frame, PLUS_COIN)[..., i].astype(int) for i in range(3))
    plus = ((r > 1.8 * b) & (g > 1.2 * b) & (r > 30)).mean() > 0.7
    return read(_cut(frame, DURING_PLUS if plus else DURING))


def _hue(part):
    """The color of what glows in a picture, 0 to 359. None if nothing does."""
    color = cv2.cvtColor(part, cv2.COLOR_BGR2HSV).reshape(-1, 3).astype(int)
    glows = color[(color[:, 2] >= 235) & (color[:, 1] > 40) & (color[:, 1] < 200), 0]
    return 2 * int(np.median(glows)) if len(glows) > 5 else None


def fever(frame):
    """How much is left of a fever, 0 to 1, by the bar at the bottom. -1: no fever, the bar is filling.

    The glowing frame of the bar is yellow until the fever. Then its ends change their colors, and both differ. What is
    behind it says nothing, some skills change that."""
    left, right = _hue(_cut(frame, (318, 1632, 34, 52))), _hue(_cut(frame, (724, 1632, 36, 52)))
    if left is None or right is None or 48 <= left <= 74 and right < 200:
        return -1
    scale = frame.shape[1] / 1080
    bar = [frame[round(1656 * scale), round(x * scale)].max() > 170 for x in range(345, 740, 13)]
    return (bar.index(False) if False in bar else len(bar)) / len(bar)


def seconds_left(frame):
    """What the clock of the round shows, None if it can't be read."""
    digits = [_digit(shape) for shape in shapes(_cut(frame, CLOCK))]
    if not 1 <= len(digits) <= 2 or min(score for _, score in digits) < 0.88:
        return None
    return int(''.join(str(digit) for digit, _ in digits))


def _dark(image):
    """The dark digits of the coins on the home page as white ones."""
    return np.dstack([np.clip(195 - image[..., 1].astype(int), 0, 255).astype(np.uint8)] * 3)


def owned(frame):
    """All coins of the player, on the home page and before a round. The digits stand right of the coin."""
    bar = _cut(frame, OWNED)
    b, r = bar[..., 0].astype(int), bar[..., 2].astype(int)
    yellow = np.flatnonzero(((r > 200) & (b < 90)).sum(0) > 20)  # the coin and, right of the number, the button +
    gaps = np.diff(yellow)
    if not len(gaps) or gaps.max() < 100:  # a window in front dims the button
        return None
    left, right = yellow[gaps.argmax()] + 4, yellow[gaps.argmax() + 1] - 4
    number = ''.join(str(_digit(shape, 1)[0]) for shape in shapes(_dark(bar[:, left:right])))
    return int(number) if number else None


def skill_level(frame):
    """On the page of the Tsums: the skill level of the one shown on top."""
    digits = shapes(_cut(frame, SKILL))
    digit, score = _digit(digits[0]) if len(digits) == 1 else (0, 0)
    return digit if score > 0.85 and 1 <= digit <= 6 else None


def item_costs(frame):
    """What the chosen items cost on the page before a round. Those paid with a ticket cost nothing."""
    total = 0
    for area, (x, y) in zip(PRICES, ITEMS):
        spot = _cut(frame, (x - 55, y - 55, 110, 110)).reshape(-1, 3).mean(0)
        if spot[2] > 1.5 * spot[0]:  # yellow: chosen
            total += read(_cut(frame, area)) or 0
    return total


class Rounds:
    """The rounds played so far, one line of JSON each."""

    def __init__(self, file, clock=time.time):
        self.file, self._clock = Path(file), clock
        self._cost, self._ended, self._looked = 0, None, 0.0
        self._counter = deque(maxlen=30)
        self._round = None

    def page(self, name, frame):
        """The script sees this page of the game. Returns the last round once it is complete."""
        if frame is None:
            return
        if name in ('StartPage', 'FriendPage', 'ProfilePage'):
            return self.save()

    def items(self, frame):
        """The items for the next round are chosen."""
        self._cost = item_costs(frame)

    def start(self, tsum):
        self.save()
        self._round = {'tsum': tsum, 'time': round(self._clock()), 'seconds': 0, 'before': None, 'after': None,
                       'cost': self._cost}
        self._counter.clear()

    def look(self, frame):
        """During a round, and until its results: the counter goes on for a moment."""
        now = self._clock()
        if not self._round or now - self._looked < EVERY:
            return
        self._looked = now
        if self._round['seconds']:  # over: the score page is only there for a moment, and counts up
            self._round['after'] = max(read(_cut(frame, RESULT)) or 0, self._round['after'] or 0) or None
        if not self._round['after']:
            self._counter.append(_cut(frame, DURING).copy())

    def end(self):
        if self._round and not self._round['seconds']:
            now = self._clock()
            played = now - self._round['time']
            whole = now - self._ended if self._ended else played + MENUS
            self._round['seconds'] = round(min(max(whole, played), played + IDLE))
            self._ended = now

    def cancel(self):
        """The task was stopped during a round."""
        self._round = None

    def save(self):
        done, self._round = self._round, None
        if not done or not done['seconds']:
            return
        # Coins that fly past the counter can spoil a look, so two have to agree.
        seen = Counter(n for n in map(read, self._counter) if n is not None)
        done['before'] = max((n for n, times in seen.items() if times > 1), default=None)
        if done['before'] and done['after'] and done['after'] < done['before']:
            done['after'] = None
        if not done['tsum'] or not done['before']:
            logger.debug('coins not read: %s', done)
            return
        self.file.parent.mkdir(parents=True, exist_ok=True)
        with self.file.open('a', encoding='utf-8') as file:
            file.write(json.dumps(done) + '\n')
        return done


def results(file):
    """{Tsum: {'rounds', 'before', 'after' (coins per round), 'seconds', 'minute' (coins per minute, items paid)}}"""
    try:
        lines = Path(file).read_text('utf-8').splitlines()
    except OSError:
        return {}
    rounds = {}
    for line in lines:
        try:
            one = json.loads(line)
            rounds.setdefault(one['tsum'], []).append(one)
        except (ValueError, KeyError, TypeError):  # half a line, after a crash
            continue
    # The bonus is chance: every round counts with the average one, or none if +Coin wasn't on. The rare huge ones
    # stay out. Not the median: with only x1.1, x1.3 and x1.5 it jumps from one to the next.
    bonus = [r['after'] / r['before'] for played in rounds.values() for r in played
             if r['after'] and 1 < r['after'] / r['before'] < HUGE]
    usual = sum(bonus) / len(bonus) if bonus else 1
    found = {}
    for tsum, played in rounds.items():
        played = played[-LAST:]
        seconds = sum(r['seconds'] for r in played)
        before = sum(r['before'] for r in played)
        after = sum(r['before'] * (1 if r['after'] == r['before'] else usual) for r in played)
        found[tsum] = {'rounds': len(played), 'before': round(before / len(played)), 'after': round(after / len(played)),
                       'seconds': round(seconds / len(played)),
                       'minute': round((after - sum(r['cost'] for r in played)) / seconds * 60)}
    return found
