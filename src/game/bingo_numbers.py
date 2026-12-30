"""Reads the numbers on the bingo pages by comparing each digit with pictures of the ten digits (bingo_digits.png).
Whatever isn't clear is None, never a guess."""
from pathlib import Path

import cv2
import numpy as np

SIZE = 24
FONTS = 'level', 'mission', 'card', 'line'  # the rows of the picture
SLASH = 10  # stands right of the ten digits
FILE = Path(__file__).parent / 'bingo_digits.png'
DIGITS = cv2.imread(str(FILE), cv2.IMREAD_GRAYSCALE)
SURE = 0.86  # how alike a digit has to be, and by how much more than the next one
BETTER = 0.02


def shapes(ink, least, most=1000, bottom=None):
    """[(box, picture)] of the parts of a picture that are high enough, from left to right. ink: 0 to 1."""
    found = []
    for x, y, w, h, area in cv2.connectedComponentsWithStats((ink > 0.55).astype(np.uint8), connectivity=4)[2][1:]:
        if not least <= h <= most or area < 0.15 * least * least or y == 0:
            continue
        small = cv2.resize(ink[y:y + h, x:x + w], (min(max(round(w * SIZE / h), 1), SIZE), SIZE),
                           interpolation=cv2.INTER_AREA)
        side = SIZE - small.shape[1]
        found.append(((int(x), int(y), int(w), int(h)),
                      cv2.copyMakeBorder(small, 0, 0, side // 2, side - side // 2, cv2.BORDER_CONSTANT)))
    return sorted(found, key=lambda part: part[0][0])


def digit(shape, font):
    """None if it isn't clear."""
    row = DIGITS[FONTS.index(font) * SIZE:][:SIZE].astype(np.float32) / 255
    alike = [1 - np.abs(shape - row[:, i * SIZE:(i + 1) * SIZE]).mean() for i in range(11)]
    first, second = np.argsort(alike)[::-1][:2]
    return int(first) if alike[first] > SURE and alike[first] - alike[second] > BETTER else None


def number(parts, font):
    digits = [digit(shape, font) for _, shape in parts]
    return int(''.join(map(str, digits))) if digits and None not in digits else None


def level_parts(face):
    """What stands right of the Lv below a Tsum, white on dark blue."""
    part = cv2.resize(face[112:], None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    parts = [p for p in shapes(np.clip(part.min(2) / 255, 0, 1).astype(np.float32), 40) if p[0][1] + p[0][3] > 80]
    return parts[2:]


def level(face):
    value = number(level_parts(face), 'level')
    return value if value and value <= 50 else None


def _ink(image, dark=False):
    """0 where the background is, 1 where something is written, at twice the size."""
    gray = cv2.resize(image, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC).min(2).astype(np.float32)
    paper = np.median(gray)
    marks = paper - gray if dark else gray - paper
    return np.clip(marks / max(np.percentile(marks, 99), 1), 0, 1)


def mission_parts(box):
    return shapes(_ink(box[85:195, 45:190]), 100)


def mission(box):
    """The number in the circle, left in the box of a mission."""
    value = number(mission_parts(box), 'mission')
    return value if value and value <= 25 else None


def card_parts(corner, edge=0.7):
    """The number of a card is colored, with a white border around it."""
    white = cv2.resize(corner, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC).min(2).astype(np.float32)
    white = np.clip(white / max(np.percentile(white, 95), 1), 0, 1)  # dark if another card is being played
    height, width = white.shape
    found = []
    count, labels, boxes, _ = cv2.connectedComponentsWithStats((white < edge).astype(np.uint8), connectivity=4)
    for i in range(1, count):
        x, y, w, h = (int(v) for v in boxes[i][:4])
        if not (x and y and x + w < width and y + h < height and h > 70):
            continue
        ink = (labels[y:y + h, x:x + w] == i).astype(np.float32)
        cuts = [0, w]
        if w > 1.2 * h:  # two digits that touch: they come apart where the least is
            middle = slice(int(0.3 * w), int(0.7 * w))
            cuts.insert(1, middle.start + int(ink[:, middle].sum(0).argmin()))
        for left, right in zip(cuts, cuts[1:]):
            part = cv2.copyMakeBorder(ink[:, left:right], 1, 1, 1, 1, cv2.BORDER_CONSTANT)
            found += [((x + left + a, y + b, c, d), shape) for (a, b, c, d), shape in shapes(part, 70)]
    return sorted(found, key=lambda part: part[0][0])


def card(corner):
    for edge in (0.7, 0.55, 0.45):
        value = number(card_parts(corner, edge), 'card')
        if value and value < 100:
            return value
    return None


def line_parts(box):
    """The last line of a mission, "total: 472/8,000" or "last result: -/500": [parts right of the colon], whether it
    is a total."""
    ink = _ink(box[100:240, 240:905], dark=True)
    dots = [tuple(int(v) for v in b[:4]) for b in
            cv2.connectedComponentsWithStats((ink > 0.5).astype(np.uint8), connectivity=4)[2][1:]
            if 40 < b[4] < 130 and 6 < b[2] < 14 and 6 < b[3] < 14]
    colons = [(y, x) for x, y, w, h in dots for a, b, c, d in dots if abs(x - a) < 3 and 28 < b - y < 38]
    if not colons:
        return [], False
    y, x = max(colons)  # the lowest one: where that line is depends on how long the mission is
    ink = ink[max(y - 16, 0):y + 62, x + 14:].copy()
    for (left, _, width, height), _ in shapes(ink, 40):
        if width > 1.2 * height:  # two digits that touch: they come apart in the middle
            middle = left + width // 2 - 5
            ink[:, middle + int(ink[:, middle:middle + 11].sum(0).argmin())] = 0
    return shapes(ink, 40), x < 270


def line(box):
    """(how far the mission is, how much it needs, whether it counts in total). A dash is 0."""
    parts, total = line_parts(box)
    marks = [digit(shape, 'line') for _, shape in parts]
    if None in marks or marks.count(SLASH) != 1 or marks[-1] == SLASH:
        return None
    done, needed = ''.join('/' if m == SLASH else str(m) for m in marks).split('/')
    return int(done or 0), int(needed), total
