"""Which boxes the store shows.

The three regular boxes always look the same. Event boxes come and go and look different each time, so every box
that isn't a regular one is an event box."""
from pathlib import Path

import cv2
import numpy as np

REGULAR = 'premium', 'premium_plus', 'happiness'
TOP, BOTTOM = 990, 1445  # of the row of boxes at 1080x1920
SAME_BOX = 30  # a regular box differs by less from its picture, others by much more
ICONS = np.split(cv2.imread(str(Path(__file__).parent / 'store_boxes.png')), len(REGULAR) + 1, axis=1)  # half size
INSIDE = ICONS.pop()[:, :, 0]  # white where the box is, they all have the same shape
SCALES = np.arange(0.7, 1.56, 0.05)  # few boxes are shown larger than many


def _spans(row):
    edges = np.flatnonzero(np.diff(np.concatenate([[0], row.astype(np.int8), [0]])))
    return [(a, b) for a, b in edges.reshape(-1, 2) if b - a > 60]


def _differs(tile, icon):
    """How much the most similar place on the tile differs from the icon."""
    best = 255
    for scale in SCALES:
        size = tuple(int(round(n * scale)) for n in icon.shape[1::-1])
        if size[0] > tile.shape[1] or size[1] > tile.shape[0]:
            break
        inside = (cv2.resize(INSIDE, size) > 200).astype(np.float32)
        squares = cv2.matchTemplate(tile, cv2.resize(icon, size).astype(np.float32), cv2.TM_SQDIFF,
                                    mask=cv2.merge([inside] * 3))
        best = min(best, float(np.sqrt(max(squares.min(), 0) / inside.sum() / 3)))
    return best


def boxes(frame):
    """The boxes from left to right: kind, where to tap, and whether it is the selected one."""
    if frame.shape[:2] != (1920, 1080):
        frame = cv2.resize(frame, (1080, 1920), interpolation=cv2.INTER_AREA)
    line = frame[1395:1425].astype(np.int16).mean(0)  # below the names
    blue, green, red = line.T
    yellow = (red > 190) & (blue < 90)
    found = []
    for left, right in _spans(yellow | (blue > 170) & (red < 90)):
        tile = cv2.resize(frame[TOP:BOTTOM, left:right], None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        far = [_differs(tile.astype(np.float32), icon) for icon in ICONS]
        kind = REGULAR[int(np.argmin(far))] if min(far) < SAME_BOX else 'event'
        found.append({'kind': kind, 'x': int(left + right) // 2, 'y': 1330,
                      'selected': bool(yellow[left:right].mean() > 0.5), 'far': round(min(far), 1)})
    return found
