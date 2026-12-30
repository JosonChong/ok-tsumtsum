"""Which Tsum is the player's own: recognized by the button on the home page, and remembered.

A Tsum with its own way of playing has a script and a picture here: gaston.js and gaston.png. Any other
one is remembered with the Skill Type that was set when it was first seen.
"""
import json
import logging
import re
from pathlib import Path

import cv2
import numpy as np

logger = logging.getLogger(__name__)
FOLDER = Path(__file__).parent
UPSTREAM = FOLDER.parents[2] / 'script' / 'upstream'
NAMES = {'gaston': 'Gaston ガストン', 'lightyear': 'Captain Lightyear キャプテンライトイヤー',
         'luke': 'Jedi Luke ジェダイルーク', 'chernabog': 'Night Chernabog 闇夜の魔人チェルナボーグ',
         'stitch': 'Driver Stitch 運転士スティッチ', 'rey': 'Rey & BB-8 レイ&BB-8',
         'malleus': 'Masquerade Dress Malleus マスカレードドレス マレウス', 'rose': 'Rose ローズ・D・ブケイター',
         'cinderella': 'Cinderella シンデレラ',
         'hatmickey': 'Fashion Hat Mickey おしゃれハットミッキー',
         'snowqueen': 'Snow Queen Elsa スノークイーン エルサ', 'elsaolaf': 'Elsa & Olaf エルサ&オラフ',
         'elsa': 'Elsa エルサ', 'eeyore': 'Eeyore イーヨー', 'prince': 'Prince 王子',
         'kingcandy': 'King Candy キャンディ大王', 'vanessa': 'Vanessa ヴァネッサ'}
LEVELS = {'lightyear': 6}  # Tsums whose script depends on the skill level, and the level until it's set
HEAD = 845, 1595, 120, 105  # left, top, width, height of the head on the button, 1080 pixels wide
EDGE = (785, 1590), (785, 1650), (785, 1710), (830, 1738), (980, 1738), (1030, 1710), (1030, 1650)  # of the button
MARGIN = 12  # pixels it may be off
SAME = 0.9
SPOT = 32  # how much one spot may differ; costumes of one character differ by 46 or more, the same Tsum by 19 at most
SKILL_BUTTON = 85, 1575, 170, 160  # during a round: left, top, width, height around the head on the skill button
FACE = slice(30, 95), slice(18, 102)  # of a picture: the part without background
SMALLER = {'rey': .74, 'elsaolaf': .74}  # on the skill button; two Tsums share it
IN_LIST = .88  # size of the heads in the list of Tsums
BUBBLE = slice(0, 30), slice(75, None)  # of the store, over the corner of the head


def crop(frame, margin=0):
    scale = frame.shape[1] / 1080
    if scale != 1:
        frame = cv2.resize(frame, (1080, round(frame.shape[0] / scale)), interpolation=cv2.INTER_AREA)
    x, y, w, h = HEAD
    return frame[y - margin:y + h + margin, x - margin:x + w + margin]


def same(area, picture):
    """How much this Tsum looks like the one in the picture, 0 if it's another one. Two costumes of a character can
    look alike as a whole, but not in the spot with the crown or the hat."""
    places = cv2.matchTemplate(area, picture, cv2.TM_CCOEFF_NORMED)
    _, score, _, (x, y) = cv2.minMaxLoc(places)
    if score < SAME:
        return 0
    height, width = picture.shape[:2]
    here, there = (cv2.blur(p.astype(np.float32), (13, 13)) for p in (area[y:y + height, x:x + width], picture))
    difference = np.abs(here - there).max(2)
    difference[BUBBLE] = 0
    return score if difference.max() < SPOT else 0


def in_list(face):
    """(Tsum with a script that a picture from the list of Tsums shows, how sure that is), or None."""
    face = cv2.resize(face, None, fx=1 / IN_LIST, fy=1 / IN_LIST, interpolation=cv2.INTER_LINEAR)
    scores = {name: cv2.matchTemplate(face, cv2.imread(str(FOLDER / f'{name}.png'))[FACE], cv2.TM_CCOEFF_NORMED).max() for name in NAMES}
    best = max(scores, key=scores.get)
    return (best, float(scores[best])) if scores[best] > 0.95 else None


def on_button(frame):
    """Is that the home page, with the yellow button where it belongs? Horns and hair may cover some of its edge."""
    scale = frame.shape[1] / 1080
    yellow = 0
    for x, y in EDGE:
        b, g, r = (int(v) for v in frame[round(y * scale), round(x * scale)])
        yellow += r > 200 and 120 < g < 230 and b < 90
    return yellow >= 5


def english(name):
    """NAMES has the English name and the one in the Japanese game."""
    return re.match(r'[ -~]+', NAMES[name])[0].strip()


def original(skill_type):
    """What the original script does for a Skill Type, cut out of its code."""
    code = '\n'.join(file.read_text('utf-8') for file in sorted(UPSTREAM.glob('*.js')))
    parts = [_block(code, found.start()) for found in re.finditer(
        r"^ *(?:\} else )?if ?\([^{\n]*skillType === '%s'[^{\n]*\) ?\{" % re.escape(skill_type), code, re.M)]
    done = set()
    for part in parts:  # and the functions of that Tsum it calls, which may call others
        for name in re.findall(r'this\.((?:use\w+Skill|clearAllBubbles|tiara\w+))\(', part):
            if name not in done and (found := re.search(rf'^Tsum\.prototype\.{name} = function', code, re.M)):
                done.add(name)
                parts.append(_block(code, found.start()))
    return '\n\n'.join(parts)


def _block(code, start):
    """From start to the brace that closes the first one after it. Braces in the script's strings come in pairs."""
    depth = 0
    for i in range(code.index('{', start), len(code)):
        depth += {'{': 1, '}': -1}.get(code[i], 0)
        if not depth:
            break
    return re.sub(r'^( *)\} else if', r'\1if', code[start:i + 1])


class Tsums:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.file = self.folder / 'tsums.json'
        self.pictures = {name: cv2.imread(str(FOLDER / f'{name}.png')) for name in NAMES}
        self.last, self.learned, self.levels = '', {}, {}
        self.load()

    def load(self):
        """Also between rounds: the page Tsums may have changed something meanwhile."""
        try:
            saved = json.loads(self.file.read_text('utf-8'))
            self.last, self.learned, self.levels = saved['last'], saved['learned'], saved.get('levels', {})
        except (OSError, ValueError, KeyError):
            return
        for name in list(self.learned):
            if self.pictures.get(name) is None:
                self.pictures[name] = cv2.imread(str(self.folder / f'{name}.png'))
            if self.pictures[name] is None:
                del self.pictures[name], self.learned[name]

    def recognize(self, frame):
        area = crop(frame, MARGIN)
        scores = {name: same(area, picture) for name, picture in self.pictures.items()}
        found = [name for name in scores if scores[name]]
        # One that has a script now may have been remembered before it had one.
        return max([n for n in found if n in NAMES] or found, key=scores.get, default=None)

    def in_round(self, frame):
        """The own Tsum by its head on the skill button. None: something covers it, or it isn't known."""
        x, y, w, h = SKILL_BUTTON
        scale = frame.shape[1] / 1080
        area = frame[round(y * scale):round((y + h) * scale), round(x * scale):round((x + w) * scale)]
        area = cv2.resize(area, (w, h), interpolation=cv2.INTER_AREA)
        scores = {}
        for name, picture in self.pictures.items():
            size = SMALLER.get(name, .82)
            face = cv2.resize(picture[FACE], None, fx=size, fy=size, interpolation=cv2.INTER_AREA)
            scores[name] = cv2.matchTemplate(area, face, cv2.TM_CCOEFF_NORMED).max()
        best = max(scores, key=scores.get)
        return best if scores[best] >= SAME else None

    def see(self, frame, skill_type):
        """The own Tsum on the home page. A new one is remembered together with skill_type."""
        self.load()
        name = self.recognize(frame)
        if name is None:
            name = f'tsum{max([int(n[4:]) for n in self.learned], default=0) + 1}'
            self.folder.mkdir(parents=True, exist_ok=True)
            self.pictures[name] = crop(frame).copy()
            cv2.imwrite(str(self.folder / f'{name}.png'), self.pictures[name])
            self.learned[name] = {'skillType': skill_type}
        elif name == self.last:
            return name
        self.last = name
        self.save()
        return name

    def skill_type(self, name):
        return self.learned.get(name, {}).get('skillType')

    def set_skill_type(self, name, skill_type):
        self.learned[name]['skillType'] = skill_type
        self.save()

    def level(self, name):
        return self.levels.get(name, LEVELS.get(name))

    def set_level(self, name, level):
        self.levels[name] = level
        self.save()

    def save(self):
        self.folder.mkdir(parents=True, exist_ok=True)
        self.file.write_text(json.dumps({'last': self.last, 'learned': self.learned, 'levels': self.levels}, indent=2), 'utf-8')
