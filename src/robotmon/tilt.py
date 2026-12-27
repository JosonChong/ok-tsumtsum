"""Tilts the phone in BlueStacks: its Tilt control moves the gravity sensor while a key is held.

The keys are sent to the window of BlueStacks as messages, so it doesn't have to be in front. The control
must exist in BlueStacks (tilt.cfg, see `install`), and the gyro option of the game (ジャイロ機能) must be on.
With that option on, a phone lying flat has no gravity: Tsums float. So hold `DOWN` (upright) all the time.
"""
import ctypes
import logging
import os
import shutil
from ctypes import wintypes
from pathlib import Path

logger = logging.getLogger(__name__)
KEYS = {'left': 0x25, 'up': 0x26, 'right': 0x27, 'down': 0x28}  # arrow keys
WM_ACTIVATE, WM_SETFOCUS, WM_KEYDOWN, WM_KEYUP = 0x6, 0x7, 0x100, 0x101
CONTROLS = Path(os.environ.get('PROGRAMDATA', 'C:/ProgramData'), 'BlueStacks_nxt/Engine/UserData/InputMapper/UserFiles')


def install(folder=CONTROLS):
    """Adds the Tilt control for the game, if it has no controls of its own yet. True if it was added:
    BlueStacks reads it when the game starts."""
    target = Path(folder) / 'com.linecorp.LGTMTM.cfg'
    if target.exists() or not target.parent.is_dir():
        return False
    shutil.copyfile(Path(__file__).parent / 'tilt.cfg', target)
    return True


def has_control(folder=CONTROLS):
    try:
        return '"Tilt' in (Path(folder) / 'com.linecorp.LGTMTM.cfg').read_text('utf-8')
    except OSError:
        return False


class Tilt:
    def __init__(self, title='Android 13', user32=None):
        self.user32 = user32 or ctypes.WinDLL('user32')
        self.user32.FindWindowW.restype = wintypes.HWND
        self.user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        self.title = title
        self.held = set()
        self.ready = has_control()

    def hold(self, *directions):
        """Tilt in these directions, e.g. 'right', 'down', until the next call. None: lying flat."""
        if not self.ready:
            return False
        window = self.user32.FindWindowW(None, self.title)
        if not window:
            logger.warning('no BlueStacks window called %s, cannot tilt', self.title)
            return False
        wanted = set(directions)
        self.user32.PostMessageW(window, WM_ACTIVATE, 1, 0)  # it ignores keys while it's not active
        self.user32.PostMessageW(window, WM_SETFOCUS, 0, 0)
        for name in self.held - wanted:
            self._key(window, KEYS[name], False)
        for name in sorted(wanted):  # again if held already: a click elsewhere makes it let go
            self._key(window, KEYS[name], True)
        self.held = wanted
        return True

    def _key(self, window, key, down):
        info = 1 | self.user32.MapVirtualKeyW(key, 0) << 16 | 1 << 24
        self.user32.PostMessageW(window, WM_KEYDOWN if down else WM_KEYUP, key, info if down else info | 3 << 30)
