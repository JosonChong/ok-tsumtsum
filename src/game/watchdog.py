"""Notices a stuck game and restarts it.

Three signs, the quick ones first:
- Health: what Android says. The game has closed, doesn't respond, or another app is in front.
- Screen: what the script sees. The same picture for minutes, or only screens it doesn't know.
- Watchdog: no progress for a long time, whatever the reason. Ported from the user's tsum-monitor
  project: the script calls its "Tsum Monitor" URL only after it has moved through different screens, at
  most once a minute.
"""
import json
import logging
import threading
import time
import urllib.request

import cv2
import numpy as np

logger = logging.getLogger(__name__)

ALIVE_URL = 'ok-tsumtsum://alive'  # handed to the script when the user has no monitor of their own


class GameStuck(Exception):
    pass


class Health:
    """Asks Android every few seconds, in the background so that linking isn't interrupted."""
    EVERY = 20
    TIMES = {'closed': 2, 'hangs': 2, 'behind': 3}  # that often in a row, a short moment is normal

    def __init__(self, shell, package):
        self.shell, self.package = shell, package
        self._state, self._count = 'fine', 0
        self._stop = threading.Event()

    def start(self):
        threading.Thread(target=self._run, name='game health', daemon=True).start()

    def stop(self):
        self._stop.set()

    def _run(self):
        while not self._stop.wait(self.EVERY):
            self.look()

    def look(self):
        try:
            answer = self.shell(f'echo "pid $(pidof {self.package})"; dumpsys window | grep mCurrentFocus')
            state = self.judge(answer)
        except Exception as e:  # no answer says nothing about the game
            logger.debug('no answer about the game: %s', e)
            return
        self._state, self._count = state, self._count + 1 if state == self._state else 1

    def judge(self, answer):
        first, _, windows = answer.strip().partition('\n')
        if not first.startswith('pid'):
            return 'fine'
        if not first[3:].strip():
            return 'closed'
        windows = [line for line in windows.splitlines() if 'mCurrentFocus=Window' in line]
        if any('Not Responding' in line and self.package in line for line in windows):
            return 'hangs'
        if windows and not any(f'{self.package}/' in line for line in windows) and any('/' in w for w in windows):
            return 'behind'
        return 'fine'

    def problem(self):
        """closed, hangs, behind (another app is in front) or None."""
        return self._state if self._count >= self.TIMES.get(self._state, float('inf')) else None

    def reset(self):
        self._state, self._count = 'fine', 0


class Screen:
    """The same picture, or no known page, for too long."""
    FROZEN = 120
    UNKNOWN = 300  # downloads of the game are such screens too
    GAP = 30  # seconds without a look: the script or the user had a break, start again

    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self.reset()

    def reset(self):
        self.frame = self._small = self._unknown = None
        self._looked = self._asked = self._changed = float('-inf')
        self._page = ''

    def look(self, frame):
        now = self._clock()
        small = cv2.resize(frame, (54, 96), interpolation=cv2.INTER_AREA).astype(np.int16)
        if self._small is None or now - self._looked > self.GAP or np.abs(small - self._small).max() > 8:
            self._small, self._changed = small, now
        self.frame, self._looked = frame, now

    def page(self, name):
        """The script looked for a page: its name, or '' if it knows none."""
        now = self._clock()
        if name:
            self._unknown = None
        elif self._unknown is None or now - self._asked > self.GAP:
            self._unknown = now
        self._page, self._asked = name, now

    @property
    def last_page(self):
        return self._page

    def problem(self):
        # Other known pages may stand still, for example while waiting for hearts.
        if self._page in ('', 'GamePlaying') and self._looked - self._changed > self.FROZEN:
            return 'frozen'
        if self._unknown is not None and self._asked - self._unknown > self.UNKNOWN:
            return 'lost'
        return None


class Watchdog:
    def __init__(self, limit, max_restarts, restart, notify, clock=time.monotonic, tr=str):
        """No progress for `limit` seconds: restart(). After `max_restarts` in a row: GameStuck."""
        self.limit, self.max_restarts = limit, max_restarts
        self._restart, self._notify, self._clock, self._tr = restart, notify, clock, tr
        self.restarts = 0
        self._last = clock()
        self.busy = False

    def alive(self):
        self._last = self._clock()
        if self.restarts:
            self.restarts = 0
            self._notify(self._tr('Tsum Tsum is running again.'))

    def paused(self, seconds):
        """Time the user had the app paused is not silence."""
        self._last += seconds

    def check(self):
        if self.busy or self._clock() - self._last <= self.limit:
            return
        self.restart(self._tr('No progress for {minutes} minutes').format(minutes=round(self.limit / 60)))

    def restart(self, reason, action=None):
        """action: instead of restarting the game."""
        if self.busy:
            return
        if self.restarts >= self.max_restarts:
            message = self._tr('Tsum Tsum is still stuck after {restarts} restarts. Stopped, please check the '
                               'emulator.').format(restarts=self.restarts)
            self._notify(message)
            raise GameStuck(message)
        self.restarts += 1
        text = self._tr('{reason}, opening Tsum Tsum ({count}/{limit}).') if action else \
            self._tr('{reason}, restarting Tsum Tsum ({count}/{limit}).')
        self._notify(text.format(reason=reason, count=self.restarts, limit=self.max_restarts))
        self.busy = True  # restarting sleeps, and sleeping checks again
        try:
            (action or self._restart)()
        finally:
            self.busy = False
        self._last = self._clock()


def send_discord(webhook, message):
    """Post to a Discord channel webhook. A failed alert must never stop the script."""
    try:
        body = json.dumps({'content': message, 'allowed_mentions': {'parse': []}}).encode()
        request = urllib.request.Request(webhook, body, {
            'Content-Type': 'application/json', 'User-Agent': 'ok-tsumtsum'})  # Discord refuses Python's own
        with urllib.request.urlopen(request, timeout=10):
            return True
    except Exception as e:  # the webhook URL is a secret: don't log it
        logger.warning('Discord alert failed: %s', type(e).__name__)
        return False
