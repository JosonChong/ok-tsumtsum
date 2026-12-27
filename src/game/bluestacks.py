"""Restarts BlueStacks before the graphics driver crashes.

BlueStacks keeps about 45 MB more graphics memory after every round. AMD's driver has crashed at 7 GB, with half of
the card still free.
"""
import logging
import re
import subprocess
import time
import winreg
from pathlib import Path

import psutil
import win32gui
import win32pdh
import win32process

logger = logging.getLogger(__name__)
KEY = r'SOFTWARE\BlueStacks_nxt'
BOOT = 240  # seconds


def graphics_memory(pid):
    """GB of the graphics card's own memory that a program uses, None if Windows doesn't tell."""
    try:
        query = win32pdh.OpenQuery()
        try:
            counter = win32pdh.AddEnglishCounter(query, rf'\GPU Process Memory(pid_{pid}_*)\Dedicated Usage')
            win32pdh.CollectQueryData(query)
            used = win32pdh.GetFormattedCounterArray(counter, win32pdh.PDH_FMT_LARGE)
        finally:
            win32pdh.CloseQuery(query)
        return sum(used.values()) / 1024 ** 3
    except Exception as e:  # pywintypes.error: no such counter on this PC
        logger.debug('graphics memory unknown: %s', e)
        return None


def _folder(name):
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, KEY) as key:
        return Path(winreg.QueryValueEx(key, name)[0])


def _settings(name):
    """{instance: value} from bluestacks.conf."""
    text = (_folder('UserDefinedDir') / 'bluestacks.conf').read_text('utf-8')
    return dict(re.findall(rf'^bst\.instance\.(\w+)\.{re.escape(name)}="(.*)"', text, re.M))


def _titles(pid):
    """The titles of a program's windows."""
    found = []

    def look(window, _):
        if win32gui.IsWindowVisible(window) and win32process.GetWindowThreadProcessId(window)[1] == pid:
            found.append(win32gui.GetWindowText(window))
    win32gui.EnumWindows(look, None)
    return found


class BlueStacks:
    """The BlueStacks window behind an ADB address."""

    def __init__(self, instance, pid):
        self.instance, self.pid = instance, pid

    @classmethod
    def find(cls, serial):
        """None if that is another emulator."""
        try:
            port = int(serial.rsplit(':', 1)[1]) if ':' in serial else int(serial.rsplit('-', 1)[1]) + 1
            pid = next(c.pid for c in psutil.net_connections('tcp')
                       if c.status == psutil.CONN_LISTEN and c.laddr.port == port and c.pid)
            if psutil.Process(pid).name().lower() != 'hd-player.exe':
                return None
            titles = _titles(pid)  # several instances can have the same port, the window has the name of this one
            instance, = [name for name, title in _settings('display_name').items() if title in titles]
            return cls(instance, pid)
        except (StopIteration, IndexError, ValueError, OSError, psutil.Error) as e:
            logger.debug('not BlueStacks: %r', e)
            return None

    def memory(self):
        return graphics_memory(self.pid)

    def restart(self, device, sleep=time.sleep):
        """Shuts Android down properly and starts it again. Returns its ADB address, which may be a new one."""
        player = _folder('InstallDir') / 'HD-Player.exe'
        try:
            device.adb.shell('sync; reboot -p', timeout=10)
        except Exception as e:  # the connection ends with it
            logger.debug('shutting down: %s', e)
        if not self._gone(25, sleep):  # Android is off after a few seconds, the window often stays
            logger.info('closing the window of BlueStacks')
            psutil.Process(self.pid).terminate()
            if not self._gone(20, sleep):
                raise Exception('BlueStacks could not be closed')
        sleep(3)
        subprocess.Popen([str(player), '--instance', self.instance], close_fds=True,
                         creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
        deadline = time.monotonic() + BOOT
        while time.monotonic() < deadline:
            sleep(3)
            serial = f'127.0.0.1:{_settings('status.adb_port')[self.instance]}'
            if device.answers(serial):
                sleep(10)  # its home screen comes first
                return serial
        raise Exception('BlueStacks did not start again')

    def _gone(self, seconds, sleep):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if not psutil.pid_exists(self.pid):
                return True
            sleep(1)
        return False
