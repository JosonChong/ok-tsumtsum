"""Reads the board: where the Tsums are and which of them are the same character.

The game shows only a few characters per round. They are learned from the board itself, so nothing
needs to be known about them beforehand. Tsums lie at any angle, so a Tsum is described by how much
of each color it has near its middle and around its edge, not by a picture.
"""
import random
import time
from pathlib import Path

import cv2
import numpy as np

SIZE = 400  # the board is square; positions are in these pixels
RADIUS = 26  # of a normal Tsum
GIANT, WIDER = 5, 22  # a giant one counts as so many in a chain; how much further its edge is from its center
SHRUNK = 0.54  # then a giant one is as big as a normal one
LONG = 7  # a chain of this many leaves a bubble
_FRIENDS = {}
FRIEND = 0.9  # so far apart Tsums can still be friends, others are at 1.1 and more
PALE = 0.8, 1.2, 12  # so far from their friends, and so many of them: they are flashing, see Board.read
PALE_FOR = 1.2  # seconds
STOOD = 5  # moved less than this
GLOWING = 99  # the kind of all Tsums that a skill has made linkable with each other
MEMORY = 400  # recent Tsums to learn from, about 9 looks at the board

_y, _x = np.mgrid[-RADIUS:RADIUS + 1, -RADIUS:RADIUS + 1]
_distance = np.hypot(_x, _y)
_MASKS = [_distance <= 0.55 * RADIUS, (_distance > 0.55 * RADIUS) & (_distance <= 0.95 * RADIUS)]


def find_circles(image):
    gray = cv2.cvtColor(cv2.resize(image, (200, 200), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    gray = cv2.blur(gray, (7, 7))
    found = cv2.HoughCircles(gray, cv2.HOUGH_GRADIENT, 1, 20, param1=20, param2=9, minRadius=8, maxRadius=14)
    return np.zeros((0, 2)) if found is None else found[0][:, :2] * SIZE / 200


def on_board(points):
    """Without those on the blue edge below the board, which would count as a character of their own."""
    return points[points[:, 1] < 380 - 0.00135 * (points[:, 0] - 200) ** 2]


def is_dark(image, points):
    """The game darkens the board while it's frozen: skill animations, TIME UP."""
    light = cv2.blur(image.max(axis=2), (25, 25))
    x, y = np.clip(points.astype(int), 0, SIZE - 1).T
    return np.percentile(light[y, x], 75) < 150


def is_frozen(image):
    """Darkened where a skill animation leaves the board free: at the bottom. Its rays make the rest look bright."""
    return np.percentile(cv2.blur(image.max(axis=2), (25, 25))[250:380, 30:370], 75) < 150


def is_red(image):
    """Gaston's skill colors the background."""
    blue, _, red = np.percentile(image.reshape(-1, 3), 20, axis=0)
    return red - blue > -5  # not higher: a board full of his black hair hides much of the red


def glowing(image, points, color='green'):
    """Which Tsums have a bright outline, green or gold. Those next to one have it on that side only."""
    pixels = cv2.GaussianBlur(image, (0, 0), 0.8).astype(int)
    blue, green, red = np.moveaxis(pixels, 2, 0)
    if color == 'gold':
        glow = (red > 225) & (green > 150) & (red - blue > 70) & (green - blue > 35)
    else:
        glow = (green > 120) & (green - blue > 45) & (green - red > 18)
    angles = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    radii = np.arange(17, 36)[:, None]
    x = np.round(points[:, 0, None, None] + radii * np.cos(angles)).astype(int).clip(0, SIZE - 1)
    y = np.round(points[:, 1, None, None] + radii * np.sin(angles)).astype(int).clip(0, SIZE - 1)
    around = glow[y, x].any(1).mean(1)
    flash = cv2.blur((np.minimum(green, red) > 235).astype(np.float32), (25, 25))  # of a chain being cleared
    x, y = np.clip(points.astype(int), 0, SIZE - 1).T
    return (around > 0.68) & (flash[y, x] < 0.6)


def friends(image, points, name):
    """How much Tsums differ from those in a picture in the folder tsums, in any light: the own ones and those that the
    skill makes, for a skill after which these two can be linked together. Less than FRIEND: it is one."""
    if name not in _FRIENDS:
        picture = cv2.imread(str(Path(__file__).parent / 'tsums' / f'{name}_friends.png'))
        size = 2 * RADIUS + 1
        places = np.array([[size * i + RADIUS, RADIUS] for i in range(picture.shape[1] // size)])
        _FRIENDS[name] = describe(picture, places)
    return np.linalg.norm(describe(image, points)[:, None] - _FRIENDS[name][None], axis=2).min(1)


def not_missed(points, kinds, before, mine):
    """Some Tsums are not found on every look. If nothing has moved since the last one, the own ones from `before` that
    are missing now are still there. Returns points and kinds with them."""
    if not len(points) or not len(before):
        return points, kinds
    far = np.hypot(*(before[:, None] - points[None]).transpose(2, 0, 1)).min(1)
    if (far < STOOD).mean() < 0.8:
        return points, kinds
    missed = before[far > RADIUS * 0.8]
    return np.concatenate([points, missed]), np.concatenate([kinds, np.full(len(missed), mine)])


def describe(image, points):
    """One row per point: soft color histograms (square roots, so distances compare amounts fairly)."""
    lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB).astype(np.float32)
    lab = cv2.copyMakeBorder(lab, RADIUS, RADIUS, RADIUS, RADIUS, cv2.BORDER_REPLICATE)
    rows = []
    for x, y in np.round(points).astype(int):
        patch = lab[y:y + 2 * RADIUS + 1, x:x + 2 * RADIUS + 1]
        row = []
        for mask in _MASKS:
            pixels = patch[mask]
            for channel, low, high, bins in ((0, 0, 255, 6), (1, 88, 200, 8), (2, 68, 200, 8)):
                place = np.clip((pixels[:, channel] - low) / (high - low), 0, 1) * (bins - 1)
                left = np.minimum(place.astype(int), bins - 2)
                share = place - left
                histogram = np.bincount(left, 1 - share, bins) + np.bincount(left + 1, share, bins)
                row.append(np.sqrt(histogram / len(pixels)))
        rows.append(np.concatenate(row))
    return np.array(rows, np.float32).reshape(len(rows), -1)


HALF = SIZE // 2  # a look at every second pixel is enough
_far = np.hypot(*np.mgrid[-13:14, -13:14]) * 2
_DISCS = [mask.astype(np.float32) / mask.sum() for mask in (_far <= 0.55 * RADIUS, (_far > 0.55 * RADIUS) & (_far <= 0.95 * RADIUS))]
GAP = 36  # no two normal Tsums are closer
_GRID = np.stack(np.mgrid[14:SIZE - 13:6, 14:SIZE - 13:6], 2).reshape(-1, 2).astype(float)
_AROUND = np.stack(np.mgrid[-12:13:4, -12:13:4], 2).reshape(-1, 2).astype(float)


def describe_all(image):
    """What `describe` returns, for every second pixel of the picture. Much faster for thousands of points."""
    lab, maps = cv2.cvtColor(image, cv2.COLOR_BGR2LAB), []
    for channel, low, high, bins in ((0, 0, 255, 6), (1, 88, 200, 8), (2, 68, 200, 8)):
        place = np.clip((np.arange(256) - low) / (high - low), 0, 1) * (bins - 1)
        for i in range(bins):
            share = np.clip(1 - np.abs(place - i), 0, 1).astype(np.float32)
            maps.append(cv2.resize(cv2.LUT(lab[:, :, channel], share), (HALF, HALF), interpolation=cv2.INTER_AREA))
    return np.stack([np.sqrt(np.maximum(cv2.filter2D(m, -1, disc, borderType=cv2.BORDER_REPLICATE), 0))
                     for disc in _DISCS for m in maps], 2)


class Board:
    """Learns the characters of one round while it's being played."""
    SPARE = 5  # extra groups that catch numbers, sparkles and half-hidden Tsums
    SAME, SAME_AT_FIRST = 0.73, 0.8  # groups closer than this are the same character. Goofy and a white bear are at
    # 0.75, but few looks don't show all sides of a character yet: that split the bear.
    FEW = 150  # Tsums, about 3 looks
    FAR = 0.8  # further from its character than this: not a Tsum, or covered by something

    FAR_RED = 0.6  # Tigger or Jack in Gaston's long chain could end it

    def __init__(self, kinds=5):
        self.kinds = kinds
        self._light = {}  # normal and red: (memory, centers). Red light changes the colors too much
        self.memory, self.centers = np.zeros((0, 44), np.float32), None
        self.dark = self.red = self.pale = False
        self.giants = np.zeros((0, 2))
        self._not_pale = 0, 0  # the last look when they weren't: when, and how many

    def read(self, image, held=False, glow='', all_of_them=False):
        """Returns the positions and characters (0, 1, ...) of the Tsums that are recognized for sure.
        held: a chain is being held, which makes the other Tsums paler.
        glow: 'green' or 'gold', those that glow like that can all be linked together, they are returned as one kind.
            Or the name of a Tsum, see friends.
        all_of_them: also looks for those that were missed, for a long chain. It takes 25 ms.
        After some idle seconds the game shows what can be linked: those turn pale and back again and again. `pale`:
        they are right now, and can't be told from others."""
        self.dark = self.red = self.pale = False
        self.giants = np.zeros((0, 2))
        image = cv2.resize(image, (SIZE, SIZE), interpolation=cv2.INTER_AREA)
        points = on_board(find_circles(image))
        if len(points) < 10:  # an animation covers the board
            return np.zeros((0, 2)), np.zeros(0, int)
        self.dark, self.red = bool(is_dark(image, points)), bool(is_red(image))
        if self.dark:
            return np.zeros((0, 2)), np.zeros(0, int)
        self.memory, self.centers = self._light.get((self.red, held), (np.zeros((0, 44), np.float32), None))
        joined = np.zeros((0, 2))
        if glow:
            if glow in ('green', 'gold'):
                on = glowing(image, points, glow)
            else:
                far, now = friends(image, points, glow), time.monotonic()
                on = far < FRIEND
                self.pale = ((far > PALE[0]) & (far < PALE[1])).sum() >= PALE[2] and \
                    self._not_pale[1] >= PALE[2] and now - self._not_pale[0] < PALE_FOR
                if not self.pale:
                    self._not_pale = now, on.sum()
            if on.sum() >= 3:
                joined, points = points[on], points[~on]
        rows = describe(image, points)
        self.memory = np.concatenate([self.memory, rows])[-MEMORY:]
        self._learn()
        self._light[self.red, held] = self.memory, self.centers
        distances = np.linalg.norm(rows[:, None] - self.centers[None], axis=2)
        kinds = distances.argmin(1)
        sure = (kinds < self.kinds) & (distances.min(1) < (self.FAR_RED if self.red else self.FAR))
        points, kinds = points[sure], kinds[sure]
        if not self.red and not glow:
            points, kinds = self._with_giants(image, points, kinds)
            if all_of_them and len(points):
                points, kinds = self._with_missed(image, points, kinds)
        return np.concatenate([joined, points]), np.concatenate([np.full(len(joined), GLOWING), kinds])

    def _with_giants(self, image, points, kinds):
        """Giant Tsums are taken for one or two normal ones that aren't in their middle. On a smaller picture they look
        like normal ones, and no other Tsum can be close to them."""
        size = round(SIZE * SHRUNK)
        small = np.zeros_like(image)
        small[:] = np.median(image.reshape(-1, 3)[::50], axis=0)
        small[:size, :size] = cv2.resize(image, (size, size), interpolation=cv2.INTER_AREA)
        places = find_circles(small)
        places = places[(places < size).all(1)]
        if not len(places) or not len(points):
            return points, kinds
        far = np.linalg.norm(describe(small, places)[:, None] - self.centers[None, :self.kinds], axis=2)
        for i in np.argsort(far.min(1)):
            place = places[i] / SHRUNK
            away = np.hypot(*(points - place).T)
            # One that doesn't exist can be seen on a big face, if that is surely one.
            if far[i].min() > 0.5 or ((away > 44) & (away < 60)).sum() > (far[i].min() < 0.19):
                continue
            points = np.concatenate([points[away > 50], [place]])
            kinds = np.concatenate([kinds[away > 50], [far[i].argmin()]])
            self.giants = np.concatenate([self.giants, [place]])
        return points, kinds

    def _with_missed(self, image, points, kinds):
        """The circles are often around the eyes or the mouth of a Tsum, or it has none. So each is moved to where the
        colors fit best, then the gaps are searched for more."""
        rows, centers = describe_all(image), self.centers[:self.kinds]

        def look(places):
            x, y = np.clip(np.round(places / 2 - 0.25).astype(int), 0, HALF - 1).T
            return rows[y, x]

        giant = np.zeros(len(points), bool)
        for place in self.giants:
            giant[np.hypot(*(points - place).T).argmin()] = True
        places = (points[:, None] + _AROUND[None]).clip(8, SIZE - 9)
        far = np.linalg.norm(look(places.reshape(-1, 2)) - centers[np.repeat(kinds, len(_AROUND))], axis=1)
        far = far.reshape(len(points), -1) + 0.004 * np.hypot(*_AROUND.T)
        weight = np.exp((far.min(1, keepdims=True) - far) / 0.05)[..., None]  # the middle of all that fit about as well
        points = np.where(giant[:, None], points, (places * weight).sum(1) / weight.sum(1))
        away = np.hypot(*(_GRID[:, None] - points[None]).transpose(2, 0, 1))
        gaps = _GRID[(away > np.where(giant, 60, GAP)).all(1)]
        if not len(gaps):
            return points, kinds
        far, found = np.linalg.norm(look(gaps)[:, None] - centers[None], axis=2), []
        for i in np.argsort(far.min(1)):
            if far[i].min() > 0.5:
                break
            if all(np.hypot(*(gaps[i] - gaps[j])) > GAP for j in found):
                found.append(i)
        return np.concatenate([points, gaps[found]]), np.concatenate([kinds, far[found].argmin(1)])

    def which(self, icon, sure=True):
        """The character on a picture of just its head, in normal light. -1: not sure. sure=False: the most likely one."""
        if self.centers is None or self.red or self.dark:
            return -1
        row = describe(cv2.resize(icon, (2 * RADIUS + 1,) * 2, interpolation=cv2.INTER_AREA), np.array([[RADIUS] * 2]))
        distances = np.linalg.norm(self.centers[:self.kinds] - row, axis=1)
        return int(distances.argmin()) if distances.min() < self.FAR or not sure else -1

    def _learn(self):
        count = self.kinds + self.SPARE
        stop = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1e-3)
        cv2.setRNGSeed(1)
        _, labels, centers = cv2.kmeans(self.memory, count, None, stop, 4, cv2.KMEANS_PP_CENTERS)
        labels = labels.ravel()
        while True:
            sizes = np.bincount(labels, minlength=len(centers))
            gaps = np.linalg.norm(centers[:, None] - centers[None], axis=2) + np.eye(len(centers)) * 9
            a, b = np.unravel_index(gaps.argmin(), gaps.shape)
            if gaps[a, b] > (self.SAME if len(self.memory) > self.FEW else self.SAME_AT_FIRST) or len(centers) <= self.kinds:
                break
            centers[a] = (centers[a] * sizes[a] + centers[b] * sizes[b]) / max(sizes[a] + sizes[b], 1)
            labels[labels == b] = a
            centers = np.delete(centers, b, 0)
            labels[labels > b] -= 1
        distance = np.linalg.norm(self.memory - centers[labels], axis=1)
        # A character is a group with many members that look alike.
        close = np.bincount(labels[distance < self.FAR / 2], minlength=len(centers))
        self.centers = centers[np.argsort(-close, kind='stable')]


def find_bubbles(image, sure=0.75):
    """[x, y] of the bubbles, the giant ones of some skills too. They have a thin bright rim all around, whatever color
    they or the light have."""
    gray = cv2.GaussianBlur(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), (0, 0), 1)
    angles = np.linspace(0, 2 * np.pi, 48, endpoint=False)
    shift = np.array([(x, y) for x in (-3, -1, 1, 3) for y in (-3, -1, 1, 3)])
    light_at, found = gray.astype(int), []
    for smallest, largest, apart in (28, 36, 30), (44, 52, 70):
        circles = cv2.HoughCircles(gray, cv2.HOUGH_GRADIENT, 1, apart, param1=40, param2=14, minRadius=smallest, maxRadius=largest)
        radii = np.arange(smallest, largest + 1)[:, None] + np.array([-4, 0, 4])  # inside, on and outside the rim
        for x, y, _ in circles[0] if circles is not None else ():
            xs = np.round(x + shift[:, 0, None, None, None] + radii[..., None] * np.cos(angles)).astype(int)
            ys = np.round(y + shift[:, 1, None, None, None] + radii[..., None] * np.sin(angles)).astype(int)
            light = light_at[ys.clip(0, SIZE - 1), xs.clip(0, SIZE - 1)]
            rim = ((light[:, :, 1] > light[:, :, 0] + 8) & (light[:, :, 1] > light[:, :, 2] + 4)).mean(-1)
            if rim.max() >= sure:
                best = shift[np.unravel_index(rim.argmax(), rim.shape)[0]]
                found.append([float(x + best[0]), float(y + best[1])])
    return found


def linked(image, points):
    """Which Tsums are in the chain being held: they have a bright blue ring."""
    pixels = image.astype(int)
    glow = ((pixels[..., 0] - pixels[..., 2] > 90) & (pixels[..., 0] > 150)).astype(np.float32)
    around = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (41, 41)).astype(np.float32)
    near = cv2.filter2D(glow, -1, around, borderType=cv2.BORDER_CONSTANT)
    x, y = np.clip(np.round(points).astype(int), 0, SIZE - 1).T
    return near[y, x] > 18


def _gold_and_ring(image):
    """How much gold is around each pixel, and how much of the pale blue ring around that."""
    pixels = image.astype(int)
    blue, green, red = np.moveaxis(pixels, 2, 0)
    away = np.hypot(*np.mgrid[-24:25, -24:25])
    count = lambda mask, area: cv2.filter2D(mask.astype(np.float32), -1, area.astype(np.float32), borderType=cv2.BORDER_CONSTANT)
    gold = count((red > 200) & (green > 120) & (green < 215) & (blue < 90), away < 11)
    ring = count((blue > 170) & (green > 150) & (blue - red > 10), (away > 9) & (away < 20))
    return gold, ring


COIN = cv2.imread(str(Path(__file__).with_name('coin.png')), cv2.IMREAD_GRAYSCALE)
COIN_SIZES = 0.75, 0.85, 0.92, 1, 1.07, 1.15, 1.3, 1.45, 1.6  # they grow when they appear, the finger makes some bigger


def coins(image):
    """The places of the coins that a held chain shows, all of its Tsums from the fourth on. By their shape: in the last
    5 seconds the board flashes blue, and orange Tsums have the color of coins. Coins are alike at 0.63 or more, other
    things at 0.56 at most. The color only finds those that are half covered by the game's number."""
    gray = cv2.copyMakeBorder(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), 20, 20, 20, 20, cv2.BORDER_REPLICATE)
    alike = np.full(gray.shape, -1, np.float32)
    for scale in COIN_SIZES:
        coin = cv2.resize(COIN, None, fx=scale, fy=scale)
        found, half = cv2.matchTemplate(gray, coin, cv2.TM_CCOEFF_NORMED), coin.shape[0] // 2
        part = alike[half:half + found.shape[0], half:half + found.shape[1]]
        np.maximum(part, np.nan_to_num(found, nan=-1, posinf=-1, neginf=-1), out=part)
    alike = alike[20:-20, 20:-20]
    ys, xs = np.nonzero((alike == cv2.dilate(alike, np.ones((25, 25)))) & (alike > 0.6))
    found = np.stack([xs, ys], 1).astype(float)
    gold, ring = _gold_and_ring(image)
    for place in cv2.connectedComponentsWithStats(((gold > 250) & (ring > 50)).astype(np.uint8))[3][1:]:  # orange faces: 236
        if not len(found) or np.hypot(*(found - place).T).min() > 20:
            found = np.concatenate([found, [place]])
    return found


def new_coins(image, before=None):
    """The coins, without those places that looked like one before the chain."""
    found = coins(image)
    if before is None or not len(before) or not len(found):
        return found
    return found[np.hypot(*(found[:, None] - np.asarray(before)[None]).transpose(2, 0, 1)).min(1) > 10]


def in_ice(image, points):
    """Which Tsums are frozen: nearly white, not in a warm color like faces, and rough. White Tsums are smooth and
    brighter."""
    if not len(points):
        return np.zeros(0, bool)
    color = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    pale = ((color[..., 1] < 70) & (color[..., 2] > 120)).astype(np.float32)
    cold = image[..., 0].astype(np.float32) - image[..., 2]
    disc = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (41, 41)).astype(np.float32)
    x, y = np.clip(np.round(points).astype(int), 0, SIZE - 1).T
    pale, cold = (cv2.filter2D(area, -1, disc / disc.sum())[y, x] for area in (pale, cold))
    rough = np.abs(cv2.Laplacian(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).astype(np.float32), cv2.CV_32F))
    frozen = (pale > 0.6) & (cold > -33)
    for i in np.flatnonzero(frozen):
        spot = slice(max(y[i] - 18, 0), y[i] + 19), slice(max(x[i] - 18, 0), x[i] + 19)
        frozen[i] = not ((color[..., 2][spot] > 245).mean() > 0.38 and np.median(color[..., 1][spot]) < 26 and np.median(rough[spot]) < 5)
    return frozen


def around_ice(points, frozen, kinds, reach, plan):
    """plan() for the Tsums that aren't frozen, with chains that don't go over ice: touching it breaks it. Also the most
    ice that touches: {'count', 'x', 'y'}, or None."""
    free, ice = np.flatnonzero(~frozen), points[frozen]
    chains = []
    for chain in plan(points[free], kinds[free]):
        part, parts = [free[chain[0]]], []
        for a, b in zip(chain, chain[1:]):
            a, b = free[a], free[b]
            way = points[b] - points[a]
            along = np.clip((ice - points[a]) @ way / max(way @ way, 1), 0, 1)
            if (np.hypot(*(ice - points[a] - along[:, None] * way).T) < RADIUS).any():
                parts.append(part)
                part = []
            part.append(b)
        best = max([*parts, part], key=len)
        if len(best) >= 3:
            chains.append(best)
    groups, left, near = [], set(range(len(ice))), neighbours(ice, reach)
    while left:
        group, todo = set(), [left.pop()]
        while todo:
            group.add(i := todo.pop())
            todo += near[i] & left
            left -= near[i]
        groups.append(sorted(group))
    if not groups:
        return chains, None
    group = ice[max(groups, key=len)]
    x, y = group[np.hypot(*(group - group.mean(0)).T).argmin()] / SIZE
    return chains, {'count': len(group), 'x': float(x), 'y': float(y)}


def with_coin(image, points):
    """Which Tsums in the held chain show a coin: all from the fourth on."""
    found = coins(image)
    if not len(found) or not len(points):
        return np.zeros(len(points), bool)
    return np.hypot(*(points[:, None] - found[None]).transpose(2, 0, 1)).min(1) < 22  # points are a little off


def sizes(points, giants):
    """For how many Tsums each one counts in a chain."""
    if not len(points) or not len(giants):
        return np.ones(len(points), int)
    return np.where(np.hypot(*(points[:, None] - giants[None]).transpose(2, 0, 1)).min(1) < 20, GIANT, 1)


def length(path, size=None):
    return len(path) if size is None else int(sum(size[i] for i in path))


def neighbours(points, reach, size=None):
    gaps = np.hypot(*(points[:, None] - points[None]).transpose(2, 0, 1))
    if size is not None:
        gaps = gaps - WIDER * ((size > 1)[:, None] * 1 + (size > 1)[None])
    return [set(np.flatnonzero(row < reach)) - {i} for i, row in enumerate(gaps)]


def longest_chain(near, nodes, limit, tries=600, starts=None, size=None):
    """A long path through nodes; near[a] = the nodes that can follow a. Gives up searching after some tries."""
    best = []
    for start in sorted(nodes, key=lambda n: len(near[n] & nodes)) if starts is None else starts:
        budget = tries
        stack = [([start], frozenset(nodes - {start}))]
        while stack and budget:
            budget -= 1
            path, left = stack.pop()
            if length(path, size) > length(best, size):
                best = path
                if length(best, size) >= limit:
                    return best
            following = near[path[-1]] & left
            # Last one pushed is tried first: the one with the fewest ways on, or it would be left behind.
            for n in sorted(following, key=lambda n: -len(near[n] & left)):
                stack.append((path + [n], left - {n}))
    return best


def longer_chain(near, path, nodes, seconds=0.04, limit=99, size=None):
    """Tries to get more nodes into a path that starts where it does: goes on from its end, or, where that is a
    corner, turns the last part around so that it ends somewhere else."""
    chance = random.Random(1)
    path, best, used = list(path), list(path), set(path)
    until = time.perf_counter() + seconds
    while length(best, size) < min(limit, length(nodes | used, size)) and time.perf_counter() < until:
        free = [n for n in near[path[-1]] if n in nodes and n not in used]
        if free:
            path.append(min(free, key=lambda n: len((near[n] & nodes) - used) + chance.random()))
            used.add(path[-1])
            if length(path, size) > length(best, size):
                best = list(path)
            continue
        inside = [n for n in near[path[-1]] if n in used and n != path[-2:][0]]
        if inside and chance.random() < 0.9:
            i = path.index(chance.choice(inside)) + 1
            path[i:] = path[i:][::-1]
        elif len(path) > 1:
            used.discard(path.pop())
        else:
            break
    return best


def taken_along(points, path, extra):
    """The path with the extra ones where the finger passed them: between the two that make the smallest detour."""
    path = list(path)
    for one in extra:
        def detour(i):
            before = np.hypot(*(points[one] - points[path[i - 1]])) if i else None
            after = np.hypot(*(points[one] - points[path[i]])) if i < len(path) else None
            if before is None or after is None:  # before the first or after the last
                return 1.9 * (after if before is None else before)
            return before + after - np.hypot(*(points[path[i]] - points[path[i - 1]]))
        path.insert(min(range(len(path) + 1), key=detour) if path else 0, one)
    return path


def way_around(near, count, free, want, most=16, size=None):
    """A chain through 0, 1 … count-1 is in a dead end. Which of them to go back over, and then the longest way on: over
    the free ones and those that were taken back. A few steps back if that's enough for `want`. None: there's no better one."""
    best, gain = None, 0
    for end in range(count - 2, max(count - 1 - most, 1) - 1, -1):
        nodes = free | set(range(end + 1, count))
        chain = longer_chain(near, longest_chain(near, nodes | {end}, 99, tries=60, starts=[end], size=size), nodes, 0.03, size=size)[1:]
        total = length([*range(end + 1), *chain], size)
        if total - length(range(count), size) > gain:
            best, gain = (list(range(count - 2, end - 1, -1)), chain), total - length(range(count), size)
        if best and total >= want:
            break
    return best


OWN = 30  # how much an own Tsum counts in a chain through all of them, where any Tsum counts 100


def plan_any(points, reach, limit, count=2, least=9, own=()):
    """Chains through all Tsums, whatever they are, of up to limit each: the lowest ones, where they lie densest and
    don't move, while new ones still fall in from above. The upper of these chains comes first: only what lies above a
    chain falls when it disappears. One shorter chain if there is none of `least`.
    own: the player's own Tsums, preferred because they fill the next skill."""
    near, left, chains = in_sight(points, neighbours(points, reach)), set(range(len(points))), []
    while len(chains) < count and len(left) >= least:
        lower, chain = sorted(left, key=lambda i: -points[i, 1]), []
        for some in (limit + 3, limit + 8, len(lower)):  # the fewer to choose from, the flatter
            chain = max(chain, _sideways(points, near, set(lower[:some]), limit, set(own)), key=len)
            if len(chain) >= limit - 1:
                break
        if len(chain) < least:
            break
        chains.append(chain)
        left -= set(chain)
    if chains or len(points) < 3:
        return chains[::-1]
    chain = longest_chain(near, left, limit, starts=sorted(left, key=lambda i: -points[i, 1])[:5])
    return [chain] if len(chain) > 2 else []


def _sideways(points, near, nodes, limit, own=frozenset(), tries=70):
    """A long flat path that begins at one side, going through lower ones first so that none stays behind."""
    best, most = [], -np.inf
    aside = np.minimum(points[:, 0], SIZE - points[:, 0])
    for start in sorted(nodes, key=lambda i: aside[i] - points[i, 1] * 0.7)[:6]:
        way = 1 if points[start, 0] < SIZE / 2 else -1
        budget, stack = tries, [([start], frozenset(nodes - {start}))]
        while stack and budget:
            budget -= 1
            path, left = stack.pop()
            worth = len(path) * 100 + OWN * len(own.intersection(path)) + points[path, 1].mean() * 0.6 - np.ptp(points[path, 1]) * 0.3
            if worth > most:
                best, most = path, worth
            if len(path) == limit:
                budget = min(budget, 12)  # a few more tries for a flatter one
                continue
            i = path[-1]
            # The last one pushed is tried first.
            for n in sorted(near[i] & left, reverse=True, key=lambda n: way * (points[n, 0] - points[i, 0]) * 0.6
                            - points[n, 1] + 3 * len(near[n] & left) - OWN * (n in own)):
                stack.append((path + [n], left - {n}))
    return best


def in_sight(points, near, size=None):
    """Only the neighbours with no other Tsum in between: the finger would link that one too, or undo a link there."""
    wide = RADIUS if size is None else np.where(size > 1, RADIUS + WIDER, RADIUS)

    def free(a, b):
        way = points[b] - points[a]
        part = np.clip((points - points[a]) @ way / max(way @ way, 1), 0, 1)
        beside = np.hypot(*(points - points[a] - part[:, None] * way).T) < wide
        return beside.sum() <= 2  # a and b themselves
    pairs = {(a, b) for a, others in enumerate(near) for b in others if a < b and free(a, b)}
    return [{b for b in others if (min(a, b), max(a, b)) in pairs} for a, others in enumerate(near)]


MANY = 16  # so many of one kind only lie there if they are saved up


def with_saved(kinds, mine):
    """The kinds while the own one is saved up. When the light changes, some or all of them get another number for a
    moment. No other kind ever fills the board like that, so those are own ones too."""
    names, counts = np.unique(kinds, return_counts=True)
    if len(counts) and counts.max() >= MANY and mine >= 0:
        kinds = np.where(kinds == names[counts.argmax()], mine, kinds)
    return kinds


def plan_chains(points, kinds, reach, limit=99, count=6, mine=-1, only_long=False, mine_first=False, save=0, most=0, save_mine=False, size=None):
    """Up to count of the longest chains of 3 or more. No Tsum is in two of them; in the order to link them.
    mine: the player's own character, a little preferred because it fills the skill.
    mine_first: link it before all others.
    save: only the others, until the most common kind makes a chain of this length. That one alone then, with up to
        `most` Tsums.
    save_mine: save the own ones instead of the most common kind."""
    chains = []
    gaps = np.hypot(*(points[:, None] - points[None]).transpose(2, 0, 1)) if len(points) else np.zeros((0, 0))
    if size is not None and len(points):
        gaps = gaps - WIDER * ((size > 1)[:, None] * 1 + (size > 1)[None])
    linked = (gaps < reach) & (kinds[:, None] == kinds[None])
    near = [set(np.flatnonzero(row)) - {i} for i, row in enumerate(linked)]
    saved = None
    if save:
        # Not the own ones: they fill the skill, and that would clear the saved ones.
        saved = mine if save_mine and mine in kinds else max((k for k in np.unique(kinds) if k != mine),
                                                             key=lambda k: (kinds == k).sum(), default=None)
        same = np.flatnonzero(kinds == saved)
        # What the finger touches on the way is linked too, and the rest of the plan doesn't work any more.
        wide = None if size is None else size[same]
        clear = dict(zip(same, in_sight(points[same], neighbours(points[same], reach, wide), wide)))
        clear = {i: {int(same[n]) for n in others} for i, others in clear.items()}
        chain = longest_chain(clear, set(same.tolist()), max(save, most), size=size)
        if length(chain, size) >= save:
            return [chain]
    for kind in np.unique(kinds):
        if kind == saved:
            continue
        left = set(np.flatnonzero(kinds == kind))
        while len(chain := longest_chain(near, left, limit)) >= 3:
            chains.append(chain)
            left -= set(chain)
    chains = sorted(chains, key=lambda chain: len(chain) + (kinds[chain[0]] == mine), reverse=True)
    if mine_first and any(kinds[chain[0]] == mine for chain in chains):
        own = [chain for chain in chains if kinds[chain[0]] == mine]
        others = [chain for chain in chains if kinds[chain[0]] != mine][:max(count - len(own), 0)]
        return own[:count] + sorted(others, key=lambda chain: points[chain, 1].max())
    chains = chains[:count]
    if chains and len(chains[0]) >= LONG:
        # The long one goes last, so a bubble can clear it at once. That moves the board: only a
        # few quick ones before it, or none if long ones are what counts now.
        first = [] if only_long else [c for c in chains[1:3]]
        return sorted(first, key=lambda chain: points[chain, 1].max()) + [chains[0]]
    # Tsums fall down: clearing the upper chains first leaves the lower ones where they are.
    return sorted(chains, key=lambda chain: points[chain, 1].max())
