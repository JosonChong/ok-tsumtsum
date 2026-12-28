"""Runs the original script (plain JavaScript) with the functions it needs implemented in Python."""
import json
import logging
import os
import re
import shlex
import shutil
import time
import urllib.request
from pathlib import Path

import cv2
import numpy as np
import quickjs

from src.game import buttons, coins
from src.game.board import GLOWING, SIZE, Board, find_bubbles, is_red, linked, longest_chain, neighbours, plan_chains
from src.game.coins import Rounds
from src.game.images import ImageStore, crop_resize
from src.game.tilt import Tilt, install
from src.game.tsums import tsums
from src.game.watchdog import ALIVE_URL, Screen

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
UPSTREAM = ROOT / 'script' / 'upstream'
# Same order as upstream's build.ps1.
SCRIPT_FILES = ('game-bubble-config.js', 'page-config.js', 'tiara-minnie.js', 'index.js')
REACH = 90  # how far apart two linked Tsums may be, in board.py's pixels; at 106 many links fail
HELD_REACH = 80  # in Gaston's one long chain, where a link that fails ends it
MY_TSUM = 110, 1590, 100  # left, top, size of the head on the skill button, 1080 pixels wide
SAME_SCREEN = 0.1  # seconds a screenshot can be used again during a round if nothing was touched
LOCK = cv2.imread(str(Path(__file__).parent / 'lock.png'), cv2.IMREAD_GRAYSCALE)
BACK = 1  # how many links of a held chain can be undone: the game takes back only the last one
STILL = 14  # the places found on a board that stands still differ by 7-9 from look to look
STORAGE = '/storage'  # what the script sees; kept in a folder on the PC


def has_lock(frame):
    """The lock of 解除で更にレベルアップ! in the list of Tsums after a round."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    if gray.shape != (1920, 1080):
        gray = cv2.resize(gray, (1080, 1920), interpolation=cv2.INTER_AREA)
    return cv2.matchTemplate(gray[400:1600, 435:510], LOCK, cv2.TM_CCOEFF_NORMED).max() > 0.9


class ScriptError(Exception):
    pass


class Host:
    """
    sleep(seconds) and check() come from the app: they block while paused and raise to stop the
    script. The exception is re-raised from every later call, so a try/catch in the script can't
    swallow it, and finally leaves run() unchanged. on_alive() is called when the script reports
    progress to its monitor URL. screen is told what the script sees. on_page(name, frame, rounds) is called
    for each page the script finds between rounds, with the number of rounds played so far.
    """

    def __init__(self, device, storage, log=print, sleep=time.sleep, check=lambda: None, on_alive=lambda: None,
                 screen=None, on_page=lambda name, frame, rounds: None):
        self.device = device
        self.storage = Path(storage).resolve()
        self.storage.mkdir(parents=True, exist_ok=True)
        self.images = ImageStore()
        self._log, self._sleep, self._check = log, sleep, check
        self._on_alive = on_alive
        self._screen = screen or Screen()
        self._on_page = on_page
        self._exit = buttons.Exit()
        self._level_read = set()  # Tsums whose skill level was looked up since the start
        self._seen, self._played = None, 0  # the last picture, rounds since the start
        self._abort = None
        self._screen_size = None
        self._board = None  # set during a round of the better way of playing
        self._frame, self._frame_until = None, 0.0
        self._watch_locks = self._lock_seen = False
        self._own, self._path = np.zeros((0, 2)), []  # Gaston's chain
        self._failed = []  # [from, to] of its links that didn't work
        self._all = np.zeros((0, 2))  # every Tsum at the last look
        self._tilt = None
        self.tsums = tsums.Tsums(self.storage / 'tsums')
        self.rounds = Rounds(self.storage / 'rounds.jsonl')

    # -- script lifecycle ---------------------------------------------------------------------
    def run(self, command):
        """Load the script and evaluate `command`, e.g. start({...}). Call from one thread only."""
        self._abort = None
        context = quickjs.Context()
        context.set_max_stack_size(4 * 1024 * 1024)
        for name, function in self._functions().items():
            context.add_callable(name, self._guard(name, function))
        try:
            context.eval((Path(__file__).parent / 'prelude.js').read_text('utf-8'))
            context.eval('\n'.join((UPSTREAM / name).read_text('utf-8') for name in SCRIPT_FILES))
            context.eval((Path(__file__).parent / 'pages.js').read_text('utf-8'))
            context.eval((Path(__file__).parent / 'pull.js').read_text('utf-8'))
            context.eval((Path(__file__).parent / 'play.js').read_text('utf-8'))
            context.eval((Path(__file__).parent / 'rewards.js').read_text('utf-8'))
            for name in tsums.NAMES:
                context.eval((tsums.FOLDER / f'{name}.js').read_text('utf-8'))
            return context.eval(command)
        except quickjs.JSException as e:
            if self._abort is not None:
                raise self._abort from None
            raise ScriptError(str(e)) from e
        finally:
            self.images.clear()
            if self._board is not None:  # stopped in the middle of a round
                self.rounds.cancel()
            self.end_round()
            self.rounds.save()

    def _guard(self, name, function):
        def call(*args):
            if self._abort is not None:
                raise self._abort
            try:
                self._check()
                return function(*args)
            except BaseException as e:
                self._abort = e
                if isinstance(e, Exception):
                    logger.debug('%s%r raised %r', name, args, e)
                raise
        return call

    def _functions(self):
        images = self.images
        return {
            '__log': self._log,
            '__screenSize': self.screen_size,
            '__imageSize': lambda h: json.dumps(dict(zip(('width', 'height'), images.size(h)))),
            '__imageColor': images.color,
            '__houghCircles': lambda *a: json.dumps(images.hough_circles(*a)),
            '__httpClient': self.http,
            '__page': self.page,
            '__wayOut': self.way_out,
            '__exitButton': lambda: self.place(next(iter(buttons.ways_out(self.device.screenshot())), None)),
            '__secondsLeft': self.seconds_left,
            '__pauseButton': lambda: buttons.pause(self.device.screenshot()),
            '__button': lambda says: self.place(buttons.find(self.device.screenshot(), says)),
            '__rewardMarks': lambda: json.dumps([dict(zip('xy', p)) for p in buttons.reward_marks(self.device.screenshot())]),
            '__newRound': self.new_round,
            '__endRound': self.end_round,
            '__lockSeen': self.lock_seen,
            '__planChains': self.plan_chains,
            '__findBubbles': self.find_bubbles,
            '__planOne': self.plan_one,
            '__checkChain': self.check_chain,
            '__restChains': self.rest_chains,
            '__tilt': self.tilt,
            '__installTilt': self.install_tilt,
            '__lastTsum': lambda: self.tsums.last,
            '__whichTsum': self.which_tsum,
            '__tsumInRound': self.tsum_in_round,
            '__dontCount': self.rounds.cancel,
            '__skillType': self.tsums.skill_type,
            '__skillLevel': self.tsums.level,
            '__itemsChosen': lambda: self.rounds.items(self.device.screenshot()),
            '__readLevel': self.read_level,
            '__isRed': lambda *area: bool(is_red(crop_resize(self.frame(), *area, SIZE, SIZE))),
            'sleep': self.sleep,
            'getScreenshot': lambda: images.add(self.frame().copy()),
            'getScreenshotModify': self.screenshot_modify,
            'releaseImage': images.release,
            'clone': images.clone,
            'bgrToGray': images.gray,
            'smooth': images.smooth,
            'convertColor': images.convert_color,
            'outRange': images.out_range,
            'cropImage': images.crop,
            'getIdentityScore': images.identity_score,
            'drawCircle': lambda h, x, y, radius, r, g, b, a=0: images.draw_circle(h, x, y, radius, r, g, b),
            'getBase64FromImage': images.to_base64,
            'saveImage': lambda h, path: images.save(h, str(self.local_path(path))),
            'openImage': lambda path: images.open(str(self.local_path(path))),
            'readFile': self.read_file,
            'writeFile': self.write_file,
            'getStoragePath': lambda: STORAGE,
            'execute': self.execute,
            'tap': self.tap,
            'tapDown': self.tap_down,
            'moveTo': self.move_to,
            'glide': self.glide,
            'tapUp': self.tap_up,
            'keycode': self.keycode,
        }

    # -- screen -------------------------------------------------------------------------------
    def screen_size(self):
        if self._screen_size is None:
            # From a real frame: `wm size` ignores rotation, and BlueStacks is often landscape.
            height, width = self.device.screenshot().shape[:2]
            self._screen_size = width, height
        return json.dumps({'width': self._screen_size[0], 'height': self._screen_size[1]})

    def screenshot_modify(self, x, y, width, height, out_width, out_height, _quality=100):
        return self.images.add(crop_resize(self.frame(), x, y, width, height, out_width, out_height))

    def way_out(self):
        """Where to tap to leave a page the script doesn't know, '' for the back key."""
        frame = self.device.screenshot()
        place = self._exit.next(frame)
        if self._exit.tries == 4:  # nothing helped so far: keep the picture, to add the page
            folder = self.storage / 'unknown'
            folder.mkdir(exist_ok=True)
            cv2.imwrite(str(folder / f'{len(list(folder.iterdir())) % 20}.png'), frame)
        return self.place(place)

    @staticmethod
    def place(point):
        return json.dumps(dict(zip('xy', point))) if point else ''

    def frame(self):
        """The screen. During a round, checks right after each other share one screenshot."""
        if self._board is None:
            frame = self.device.screenshot()
            self._screen.look(frame)
            self._seen = frame
            self.rounds.look(frame)
            if self._watch_locks and not self._lock_seen:
                self._lock_seen = has_lock(frame)
            return frame
        if self._frame is None or time.monotonic() > self._frame_until:
            self._frame = self.device.screenshot()
            self._screen.look(self._frame)
            self.rounds.look(self._frame)
            self._frame_until = time.monotonic() + SAME_SCREEN
        return self._frame

    def page(self, name):
        """The script looked for a page: its name, or '' if it knows none."""
        self._screen.page(name)
        if self._board is None:
            if one := self.rounds.page(name, self._seen):
                bonus = f', {one["after"]:,} with the bonus' if one['after'] else ''
                self._log(f'{one["before"]:,} coins{bonus}, {one["seconds"]} s')
            self._on_page(name, self._seen, self._played)

    # -- playing ------------------------------------------------------------------------------
    def new_round(self, kinds):
        self._board = Board(int(kinds))
        self._frame = None
        self._watch_locks = self._lock_seen = False
        self.rounds.start(self.tsums.last)

    def which_tsum(self, skill_type):
        """The player's own Tsum on the home page, None while that is still moving."""
        frame = self.device.screenshot()
        if not (tsums.on_button(frame) and self.tsums.recognize(frame)):
            # The button bounces when the page opens. Only learn a new Tsum from one that stands still.
            before = frame
            self._sleep(0.7)
            frame = self.device.screenshot()
            if not tsums.on_button(frame) or \
                    np.abs(tsums.crop(before).astype(int) - tsums.crop(frame)).mean() > 4:
                return None
        before = self.tsums.last
        name = self.tsums.see(frame, skill_type)
        if name != before:
            self._log(f'My Tsum: {tsums.NAMES.get(name, name)}')
        return name

    def tsum_in_round(self):
        """The same during a round that is already running, '' if it isn't known."""
        self.tsums.load()
        for _ in range(6):  # a falling Tsum may cover the button
            if name := self.tsums.in_round(self.device.screenshot()):
                self._log(f'My Tsum: {tsums.NAMES.get(name, name)}')
                return name
            self._sleep(0.25)
        return ''

    def read_level(self, name):
        """The skill level on the page of the Tsums. Does the script still have to open that page?"""
        if name not in tsums.LEVELS or name in self._level_read:
            return False
        if self._screen.last_page == 'TsumsPage':
            self._level_read.add(name)
            level = coins.skill_level(self.device.screenshot())
            if level and level != self.tsums.level(name):
                self._log(f'Skill level of {tsums.english(name)}: {level}')
                self.tsums.set_level(name, level)
        return True

    def install_tilt(self):
        if install():
            self._log('Tilting is now set up in BlueStacks. Turn on the gyro option of the game and restart it.')

    def tilt(self, *directions):
        self._tilt = self._tilt or Tilt()
        return self._tilt.hold(*directions)

    def end_round(self):
        if self._tilt is not None:
            self._tilt.hold()
        self._played += self._board is not None
        self._board = self._frame = None
        self.rounds.end()
        self._watch_locks = True  # the results show for 2 seconds which Tsums can't level up

    def lock_seen(self):
        """Did the last round's results show a locked level? Tells it once."""
        seen, self._lock_seen = self._lock_seen, False
        return seen

    def plan_chains(self, x, y, width, height, long_in_red=False, mine_first=False, head='null', reach=0, glow=''):
        """Positions are 0-1 within the given area; chains are lists of indexes into tsums."""
        frame, board = self.frame(), self._board
        image = crop_resize(frame, x, y, width, height, SIZE, SIZE)
        points, kinds = board.read(image, glow=glow)
        scale = width / 1080
        left, top, size = (int(v * scale) for v in json.loads(head) or MY_TSUM)
        icon = frame[int(y - 465 * scale) + top:, int(x) + left:][:size, :size]
        mine = GLOWING if GLOWING in kinds else board.which(icon) if min(icon.shape[:2]) == size else -1
        chains = plan_chains(points, kinds, reach or REACH, mine=mine, only_long=bool(long_in_red) and board.red, mine_first=bool(mine_first))
        return json.dumps({'dark': board.dark, 'red': board.red,
                           'tsums': [[float(px / SIZE), float(py / SIZE), int(k)] for (px, py), k in zip(points, kinds)],
                           'chains': [[int(i) for i in chain] for chain in chains]})

    def seconds_left(self):
        """The clock of the round on the last screenshot, 99 if it can't be read."""
        left = None if self._frame is None else coins.seconds_left(self._frame)
        return 99 if left is None else left

    def find_bubbles(self, x, y, width, height):
        image = crop_resize(self.frame(), x, y, width, height, SIZE, SIZE)
        return json.dumps([[v / SIZE for v in bubble] for bubble in find_bubbles(image)])

    def plan_one(self, x, y, width, height):
        """Gaston's skill: one chain through as many as possible of the most common Tsum. `still`: they
        are where they were at the last look. `others`: chains of the rest that stand still, lowest first."""
        board = self._board
        points, kinds = board.read(crop_resize(self.frame(), x, y, width, height, SIZE, SIZE))
        path, still, others, rest = [], False, [], []
        last, self._all = self._all, points
        if len(kinds):
            own = kinds == np.bincount(kinds).argmax()
            if len(last):
                rest = np.flatnonzero(~own)
                resting = np.hypot(*(points[:, None] - last[None]).transpose(2, 0, 1)).min(1) < STILL
                calm = rest[resting[rest]]
                chains = plan_chains(points[calm], kinds[calm], HELD_REACH, limit=6, count=4)
                others = [points[calm[chain]] for chain in chains][::-1]
            points = points[own]
            self._own = points
            near = neighbours(points, HELD_REACH)
            path = longest_chain(near, set(range(len(points))), 99)
            if len(last) and path:  # with all of them: in the changing light his kind isn't always the same
                moved = np.hypot(*(points[path][:, None] - last[None]).transpose(2, 0, 1)).min(1)
                still = bool(np.percentile(moved, 85) < STILL)
        self._path, self._failed = path, []
        return json.dumps({'still': still, 'path': self._places(path), 'rest': len(rest),
                           'others': [(chain / SIZE).tolist() for chain in others]})

    def rest_chains(self):
        """Chains of the Gastons that the last one left over."""
        left = np.array([i for i in range(len(self._own)) if i not in self._path], int)
        chains = plan_chains(self._own[left], np.zeros(len(left), int), HELD_REACH, count=3)
        return json.dumps([self._places(left[chain]) for chain in chains])

    def check_chain(self, x, y, width, height):
        """While the finger is held: how many are really linked, and how to go on. New ones may have fallen
        since, and the end may be in a corner: `back` are the linked ones to go back over first, which
        takes them out of the chain, `path` the new ones after that. A link that failed twice isn't tried
        again; the first time it may only have been late."""
        self._frame = None
        image = crop_resize(self.frame(), x, y, width, height, SIZE, SIZE)
        # Their colors change, so one look can miss them: the script takes what the last looks have seen.
        seen = {'red': bool(is_red(image)), 'bubbles': [[v / SIZE for v in bubble] for bubble in find_bubbles(image)]}
        if not self._path:
            return json.dumps({'linked': 0, 'back': [], 'path': [], **seen})
        on = linked(image, self._own)
        done = self._own[[i for i in self._path if on[i]]]
        count, back, more = len(done), [], []
        if 0 < count < len(self._path):
            missed = next(i for i in self._path if not on[i])
            self._failed.append((done[-1], self._own[missed]))
        if count:
            free = self._free(image, done, self._own[~on])
            points = np.concatenate([done, free])
            near = neighbours(points, HELD_REACH)
            for n, (one, other) in enumerate(self._failed):
                if not any(np.hypot(*(one - a)) < STILL and np.hypot(*(other - b)) < STILL for a, b in self._failed[:n]):
                    continue
                a, b = (np.hypot(*(points - place).T) < STILL for place in (one, other))
                for i in np.flatnonzero(a):
                    near[i] -= set(np.flatnonzero(b))
            left = set(range(count, len(points)))
            for end in range(count - 1, max(count - 1 - BACK, 0) - 1, -1):
                chain = longest_chain(near, left | set(range(end, count)), 99, tries=150, starts=[end])[1:]
                # Going back takes time, so it has to be worth it.
                if len(chain) - (count - 1 - end) > len(more) - len(back) + (2 if end < count - 1 else 0):
                    back, more = list(range(count - 2, end - 1, -1)), chain
            kept = list(range(count - len(back)))
            self._own, self._path = points, kept + more
        return json.dumps({'linked': count, 'back': self._places(back), 'path': self._places(more), **seen})

    def _free(self, image, done, before):
        """Gastons that aren't in the held chain: those seen before, and those that fell since."""
        points, kinds = self._board.read(image, held=True)
        if not len(points) or not len(before):
            return before
        gaps = np.hypot(*(points[:, None] - before[None]).transpose(2, 0, 1)).min(1)
        away = np.hypot(*(points[:, None] - done[None]).transpose(2, 0, 1)).min(1) > 35
        # Kinds are numbered anew in every light: Gaston's are the ones at his known places.
        his = [k for k in np.unique(kinds) if (gaps[(kinds == k) & away] < STILL).sum() >= 2
               and (gaps[(kinds == k) & away] < STILL).mean() > 0.3]
        free = points[away & np.isin(kinds, his)]
        if not len(free):
            return before
        lost = np.hypot(*(before[:, None] - free[None]).transpose(2, 0, 1)).min(1) > 35
        return np.concatenate([free, before[lost]])

    def _places(self, path):
        return [[float(v) / SIZE for v in self._own[i]] for i in path]

    # -- input --------------------------------------------------------------------------------
    def sleep(self, milliseconds=0):
        if milliseconds and milliseconds > 0:
            self._pause(milliseconds)

    def _pause(self, milliseconds):
        self._frame = None
        # The app's sleep is for stoppable waits; time.sleep is precise enough for gestures.
        (time.sleep if milliseconds < 50 else self._sleep)((milliseconds or 0) / 1000)

    def tap(self, x, y, during=50):
        self._frame = None
        self.device.touch_down(x, y)
        time.sleep((during or 0) / 1000)  # not interruptible: the finger must come up again
        self.device.touch_up(x, y)

    def tap_down(self, x, y, during=0):
        self._frame = None
        self.device.touch_down(x, y)
        self._pause(during or 0)

    def move_to(self, x, y, during=0):
        self._frame = None
        self.device.touch_move(x, y)
        self._pause(during or 0)

    def glide(self, x0, y0, x1, y1, milliseconds, steps):
        """Moves the finger evenly, ending on time even if single moves are slow."""
        self._frame = None
        started, steps = time.perf_counter(), max(int(steps), 1)
        for i in range(1, steps + 1):
            self.device.touch_move(round(x0 + (x1 - x0) * i / steps), round(y0 + (y1 - y0) * i / steps))
            time.sleep(max(started + milliseconds / 1000 * i / steps - time.perf_counter(), 0))

    def tap_up(self, x, y, during=0):
        self.device.touch_up(x, y)
        self._pause(during or 0)

    def keycode(self, name, during=0):
        self.device.key(name)
        self._pause(during or 0)

    # -- files and shell ----------------------------------------------------------------------
    def local_path(self, path) -> Path:
        path = str(path)
        if path != STORAGE and not path.startswith(STORAGE + '/'):
            raise ValueError(f'path outside the script storage: {path}')
        local = (self.storage / path[len(STORAGE):].lstrip('/')).resolve()
        if local != self.storage and self.storage not in local.parents:
            raise ValueError(f'path outside the script storage: {path}')
        return local

    def read_file(self, path):
        try:
            return self.local_path(path).read_text('utf-8')
        except FileNotFoundError:
            return ''

    def write_file(self, path, text):
        local = self.local_path(path)
        local.parent.mkdir(parents=True, exist_ok=True)
        temporary = local.with_name(local.name + '.tmp')
        temporary.write_text(text, 'utf-8')
        os.replace(temporary, local)

    def execute(self, command):
        command = str(command).strip()
        if STORAGE + '/' in command:
            return self._storage_command(command)
        # Launching with this Android 4 class path breaks on newer versions.
        command = re.sub(r'^BOOTCLASSPATH=\S+\s+', '', command)
        if command == 'dumpsys window':
            # The script only reads the first mCurrentFocus; extra displays report "null" first.
            command = "dumpsys window | grep mCurrentFocus | grep -v '=null'"
        return self.device.shell(command)

    def _storage_command(self, command):
        """The script manages its record folder with mkdir/ls/rm; those files are on the PC."""
        program, *args = shlex.split(command)
        local = self.local_path(args[-1])
        if program == 'mkdir':
            local.mkdir(parents=True, exist_ok=True)
            return ''
        if program == 'ls':
            if local.is_dir():
                return '\n'.join(sorted(p.name for p in local.iterdir()))
            return args[-1] if local.exists() else f'ls: {args[-1]}: No such file or directory'
        if program == 'rm' and local != self.storage:
            shutil.rmtree(local) if local.is_dir() else local.unlink(missing_ok=True)
            return ''
        raise ValueError(f'unsupported storage command: {command}')

    def http(self, method, url, body, headers):
        self._on_alive()  # the script's only use of HTTP is the monitor
        if url == ALIVE_URL:
            return 'OK'
        try:
            request = urllib.request.Request(url, body.encode() or None, json.loads(headers), method=method)
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.read().decode('utf-8', 'replace')
        except (OSError, ValueError) as e:
            return f'request failed: {e}'
