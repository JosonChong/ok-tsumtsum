"""Reads the board: where the Tsums are and which of them are the same character.

The game shows only a few characters per round. They are learned from the board itself, so nothing
needs to be known about them beforehand. Tsums lie at any angle, so a Tsum is described by how much
of each color it has near its middle and around its edge, not by a picture.
"""
import cv2
import numpy as np

SIZE = 400  # the board is square; positions are in these pixels
RADIUS = 26  # of a normal Tsum
LONG = 7  # a chain of this many leaves a bubble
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


def is_dark(image, points):
    """The game darkens the board while it's frozen: skill animations, TIME UP."""
    light = cv2.blur(image.max(axis=2), (25, 25))
    x, y = np.clip(points.astype(int), 0, SIZE - 1).T
    return np.percentile(light[y, x], 75) < 150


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


class Board:
    """Learns the characters of one round while it's being played."""
    SPARE = 5  # extra groups that catch numbers, sparkles and half-hidden Tsums
    SAME = 0.8  # groups closer than this are the same character
    FAR = 0.8  # further from its character than this: not a Tsum, or covered by something

    FAR_RED = 0.6  # Tigger or Jack in Gaston's long chain could end it

    def __init__(self, kinds=5):
        self.kinds = kinds
        self._light = {}  # normal and red: (memory, centers). Red light changes the colors too much
        self.memory, self.centers = np.zeros((0, 44), np.float32), None
        self.dark = self.red = False

    def read(self, image, held=False, glow=''):
        """Returns the positions and characters (0, 1, ...) of the Tsums that are recognized for sure.
        held: a chain is being held, which makes the other Tsums paler.
        glow: 'green' or 'gold', those that glow like that can all be linked together, they are returned as one kind."""
        self.dark = self.red = False
        image = cv2.resize(image, (SIZE, SIZE), interpolation=cv2.INTER_AREA)
        points = find_circles(image)
        if len(points) < 10:  # an animation covers the board
            return np.zeros((0, 2)), np.zeros(0, int)
        self.dark, self.red = bool(is_dark(image, points)), bool(is_red(image))
        if self.dark:
            return np.zeros((0, 2)), np.zeros(0, int)
        self.memory, self.centers = self._light.get((self.red, held), (np.zeros((0, 44), np.float32), None))
        joined = np.zeros((0, 2))
        if glow:
            on = glowing(image, points, glow)
            if on.sum() >= 3:
                joined, points = points[on], points[~on]
        rows = describe(image, points)
        self.memory = np.concatenate([self.memory, rows])[-MEMORY:]
        self._learn()
        self._light[self.red, held] = self.memory, self.centers
        distances = np.linalg.norm(rows[:, None] - self.centers[None], axis=2)
        kinds = distances.argmin(1)
        sure = (kinds < self.kinds) & (distances.min(1) < (self.FAR_RED if self.red else self.FAR))
        return np.concatenate([joined, points[sure]]), np.concatenate([np.full(len(joined), GLOWING), kinds[sure]])

    def which(self, icon):
        """The character on a picture of just its head, in normal light. -1: not sure."""
        if self.centers is None or self.red or self.dark:
            return -1
        row = describe(cv2.resize(icon, (2 * RADIUS + 1,) * 2, interpolation=cv2.INTER_AREA), np.array([[RADIUS] * 2]))
        distances = np.linalg.norm(self.centers[:self.kinds] - row, axis=1)
        return int(distances.argmin()) if distances.min() < self.FAR else -1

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
            if gaps[a, b] > self.SAME or len(centers) <= self.kinds:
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
    """[x, y] of the bubbles. They have a thin bright rim all around, whatever color they or the light have."""
    gray = cv2.GaussianBlur(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), (0, 0), 1)
    circles = cv2.HoughCircles(gray, cv2.HOUGH_GRADIENT, 1, 30, param1=40, param2=14, minRadius=28, maxRadius=36)
    if circles is None:
        return []
    angles = np.linspace(0, 2 * np.pi, 48, endpoint=False)
    shift = np.array([(x, y) for x in (-3, -1, 1, 3) for y in (-3, -1, 1, 3)])
    radii = np.arange(28, 37)[:, None] + np.array([-4, 0, 4])  # inside, on and outside the rim
    gray, found = gray.astype(int), []
    for x, y, _ in circles[0]:
        xs = np.round(x + shift[:, 0, None, None, None] + radii[..., None] * np.cos(angles)).astype(int)
        ys = np.round(y + shift[:, 1, None, None, None] + radii[..., None] * np.sin(angles)).astype(int)
        light = gray[ys.clip(0, SIZE - 1), xs.clip(0, SIZE - 1)]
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


def neighbours(points, reach):
    gaps = np.hypot(*(points[:, None] - points[None]).transpose(2, 0, 1))
    return [set(np.flatnonzero(row < reach)) - {i} for i, row in enumerate(gaps)]


def longest_chain(near, nodes, limit, tries=600, starts=None):
    """A long path through nodes; near[a] = the nodes that can follow a. Gives up searching after some tries."""
    best = []
    for start in sorted(nodes, key=lambda n: len(near[n] & nodes)) if starts is None else starts:
        budget = tries
        stack = [([start], frozenset(nodes - {start}))]
        while stack and budget:
            budget -= 1
            path, left = stack.pop()
            if len(path) > len(best):
                best = path
                if len(best) >= limit:
                    return best
            following = near[path[-1]] & left
            # Last one pushed is tried first: the one with the fewest ways on, or it would be left behind.
            for n in sorted(following, key=lambda n: -len(near[n] & left)):
                stack.append((path + [n], left - {n}))
    return best


def plan_chains(points, kinds, reach, limit=99, count=6, mine=-1, only_long=False, mine_first=False):
    """Up to count of the longest chains of 3 or more. No Tsum is in two of them; in the order to link them.
    mine: the player's own character, a little preferred because it fills the skill.
    mine_first: link it before all others."""
    chains = []
    gaps = np.hypot(*(points[:, None] - points[None]).transpose(2, 0, 1)) if len(points) else np.zeros((0, 0))
    linked = (gaps < reach) & (kinds[:, None] == kinds[None])
    near = [set(np.flatnonzero(row)) - {i} for i, row in enumerate(linked)]
    for kind in np.unique(kinds):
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
