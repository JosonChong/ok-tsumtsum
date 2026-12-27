"""Finds the buttons on any page of the game by how they look, for pages the script doesn't know (events)."""
from pathlib import Path

import cv2
import numpy as np

WORDS = 'close', 'back', 'cancel', 'ok', 'play', 'card', 'all'  # the rows of words.png
LEAVE = 'close', 'back', 'cancel'
ALIKE = 0.6
_pictures = None

def _boxes(mask, width, height, filled=0.8):
    """Filled areas of a size, as (x, y, w, h). The text on a button leaves holes, they don't count."""
    outlines, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes = []
    for outline in outlines:
        x, y, w, h = cv2.boundingRect(outline)
        if width[0] <= w <= width[1] and height[0] <= h <= height[1] and cv2.contourArea(outline) > filled * w * h:
            boxes.append((x, y, w, h))
    return sorted(boxes, key=lambda box: (box[1], box[0]))


def orange(frame):
    """The orange buttons of a 1080x1920 picture (BGR), top to bottom: close, back, OK, and also buy."""
    blue, green, red = cv2.split(frame.astype(np.int16))
    mask = ((red > 200) & (green > 130) & (green < 215) & (blue < 90)).astype(np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    return _boxes(mask, (180, 700), (70, 230))


def word(frame, button):
    """The dark text on a button as a picture of one size, None if there is none."""
    x, y, w, h = button
    inside = frame[y + h // 8:y + h - h // 8, x + w // 12:x + w - w // 12].astype(np.int16)
    mask = (inside.max(2) < 150).astype(np.uint8)
    across, down = np.flatnonzero(mask.sum(0)), np.flatnonzero(mask.sum(1))
    if mask.sum() < 100:
        return None
    text = mask[down[0]:down[-1] + 1, across[0]:across[-1] + 1] * 255
    return cv2.resize(text, (96, 32), interpolation=cv2.INTER_AREA), text.shape[1] / text.shape[0]


def read(frame, button):
    """What a button says, one of WORDS; '?' for another word, '' for a price, a picture or nothing."""
    global _pictures
    if _pictures is None:
        rows = cv2.imread(str(Path(__file__).with_name('words.png')), cv2.IMREAD_GRAYSCALE)
        _pictures = dict(zip(WORDS, np.split(rows, len(WORDS))))
    found = word(frame, button)
    if found is None:
        return ''
    text, shape = found
    scores = {name: cv2.matchTemplate(text, picture, cv2.TM_CCOEFF_NORMED)[0, 0] for name, picture in _pictures.items()}
    best = max(scores, key=scores.get)
    if scores[best] > ALIKE:
        return best
    return '?' if shape > 1.5 and button[3] < 110 else ''  # a price makes a button two lines high


def find(frame, says):
    """The middle of the button with this word, None if there is none."""
    for x, y, w, h in orange(frame):
        if read(frame, (x, y, w, h)) == says:
            return x + w // 2, y + h // 2
    return None


def ways_out(frame):
    """Where to tap to leave an unknown page, the best first. Never a button that may buy something."""
    found = [(button, read(frame, button)) for button in orange(frame)]
    ways = [button for says in LEAVE for button, name in found if name == says]
    if not ways:
        wide = [(button, name) for button, name in found if button[2] >= 270 and name not in ('play', 'card', 'all')]
        if len(wide) == 1 and wide[0][1] in ('ok', '?'):  # a notice, or a present to accept
            ways = [wide[0][0]]
        elif len(wide) == 2 and abs(wide[0][0][1] - wide[1][0][1]) < 20:  # a question: the left one is no
            ways = [min(wide)[0]]
    return [(x + w // 2, y + h // 2) for x, y, w, h in ways]


class Exit:
    """Leaves an unknown page. Does something else each time while the picture stays the same."""
    ELSEWHERE = (540, 1600), (540, 1160)  # "Tap to next", and the edge of most boxes

    def __init__(self):
        self._small, self.tries = None, 0  # tries: how often it was tapped without any change

    def next(self, frame):
        """(x, y) to tap, or None: nothing helped, press the back key."""
        small = cv2.resize(frame, (54, 96), interpolation=cv2.INTER_AREA).astype(np.int16)
        same = self._small is not None and np.abs(small - self._small).mean() < 3
        self.tries, self._small = self.tries + 1 if same else 0, small
        ways = [*ways_out(frame), *self.ELSEWHERE, None]
        return ways[self.tries % len(ways)]


def marks(frame):
    """The red circles with a white "!" that the game puts on everything with something new or to collect."""
    blue, green, red = cv2.split(frame.astype(np.int16))
    mask = ((red > 170) & (green < 70) & (blue < 90)).astype(np.uint8)
    found = []
    for x, y, w, h in _boxes(cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)), (30, 60), (26, 50), 0.6):
        white = frame[y:y + h, x:x + w].min(2) > 200
        middle = white[:, w // 3:w - w // 3].sum()
        if middle > 0.05 * w * h and middle > 0.9 * white[3:-3, 4:-4].sum():  # numbers are wider than a "!"
            found.append((x + w // 2, y + h // 2))
    return found


def reward_marks(frame):
    """The buttons of the missions on the home tab that have such a mark, left to right. Tap a little left below it."""
    return [(x - 80, y + 45) for x, y in sorted(marks(frame)) if 1340 < y < 1430 and 300 < x < 870]


def pause(frame):
    """The color of the pause button: 'yellow' during a round, 'blue' when it is over, '' if it can't be told."""
    edge = frame[222:246, 890:960].reshape(-1, 3).astype(int)
    warm = np.median(edge[:, 2] - edge[:, 0])
    return 'yellow' if warm > 25 else 'blue' if warm < -10 else ''
