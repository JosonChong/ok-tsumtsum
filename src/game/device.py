"""Screen, touch and shell access to an Android emulator over ADB.

Touch uses the `monkey --port` server that ships with Android: one persistent connection that
takes "touch down/move/up", under 1 ms each. `input tap` starts a Java process every time
(~300 ms) and can't hold a finger down while it moves through several Tsums. It needs no root
and no extra files on the emulator, and follows screen rotation.

The screen is recorded all the time (`screenrecord`) and only the newest picture is kept, on the
emulator; it's fetched when it's needed. One `screencap` per picture is simpler, but BlueStacks never
gives back its graphics memory (10 MB each), and after some 50 minutes of playing the graphics driver
of the PC crashed. 2/3 of the size, and nothing is sent that isn't asked for: otherwise the game has to wait
for the recording and runs at 15 frames per second.
"""
import logging
import struct
import threading
import time
import zlib

import adbutils
import cv2
import numpy as np

logger = logging.getLogger(__name__)

MONKEY_PORT = 21080


class DeviceError(Exception):
    pass


def decode_screencap(data: bytes):
    """Raw `screencap` output to a BGR image."""
    if len(data) < 16:
        raise DeviceError('empty screenshot')
    width, height, pixel_format = struct.unpack_from('<III', data)
    size = width * height * 4
    header = len(data) - size  # 12 bytes, 16 since Android 9
    if pixel_format not in (1, 2, 5) or header not in (12, 16):
        raise DeviceError(f'unexpected screenshot: {width}x{height} format {pixel_format}, {len(data)} bytes')
    pixels = np.frombuffer(data, np.uint8, size, header).reshape(height, width, 4)
    return cv2.cvtColor(pixels, cv2.COLOR_BGRA2BGR if pixel_format == 5 else cv2.COLOR_RGBA2BGR)


def reconnect(adb, patience=45):
    """Wait until ADB answers again, for example after the emulator was busy."""
    deadline = time.monotonic() + patience
    while True:
        try:
            if 'here' in adb.shell('echo here', timeout=5):
                return
        except Exception as e:
            logger.warning('ADB does not answer: %s', e)
        if time.monotonic() > deadline:
            raise DeviceError('The emulator does not answer any more. Is it still running?')
        time.sleep(1)
        if ':' in str(getattr(adb, 'serial', '')):
            try:
                adb._client.disconnect(adb.serial)
                adb._client.connect(adb.serial, timeout=5)
            except Exception as e:
                logger.warning('could not reconnect: %s', e)


class Touch:
    """Persistent monkey connection; restarted when it drops."""

    def __init__(self, device, port=MONKEY_PORT):
        self.device = device
        self.port = port
        self._server = None
        self._socket = None

    def connect(self):
        self.close()
        self._stop_server()  # one left by a crashed run would keep the port busy
        self._server = self.device.shell(f'monkey --port {self.port}', stream=True)
        error = None
        for _ in range(50):
            time.sleep(0.1)
            try:
                self._socket = self.device.create_connection(adbutils.Network.TCP, self.port)
                self._socket.settimeout(5)
                return
            except Exception as e:  # not listening yet
                error = e
        self.close()
        raise DeviceError(f'could not start the touch server on the emulator: {error}')

    def _send_once(self, command):
        if self._socket is None:
            self.connect()
        self._socket.sendall(f'{command}\n'.encode())
        reply = b''
        while not reply.endswith(b'\n'):
            part = self._socket.recv(256)
            if not part:
                raise ConnectionError('touch server closed the connection')
            reply += part
        if not reply.startswith(b'OK'):
            raise DeviceError(f'touch command "{command}" failed: {reply.decode(errors="replace").strip()}')

    def send(self, command):
        try:
            self._send_once(command)
        except (OSError, adbutils.AdbError) as e:
            logger.warning('touch server connection lost (%s), reconnecting', e)
            reconnect(self.device)
            self.connect()
            self._send_once(command)

    def _stop_server(self):
        self.device.shell('pkill -f com.android.commands.monkey', timeout=5)

    def close(self):
        if self._socket is not None:
            try:
                self._stop_server()  # it doesn't exit by itself when the connection closes
            except Exception as e:
                logger.warning('could not stop the touch server: %s', e)
        for connection in (self._socket, self._server):
            if connection is not None:
                try:
                    connection.close()
                except Exception:
                    pass
        self._socket = self._server = None


class Recorder:
    """Keeps the newest picture of the screen in a file on the emulator."""
    FILE = '/data/local/tmp/ok_tsumtsum_screen'
    UNUSED = 20  # seconds without a request, then it stops

    def __init__(self, adb_device, width, height):
        self.adb = adb_device
        self.full = width, height
        self.width, self.height = width // 3 * 2, height // 3 * 2
        self.started = self.asked = time.monotonic()
        self.count = 0  # pictures so far
        self.alive = True
        self._last = None
        self._news = threading.Condition()
        size = self.width * self.height * 3
        # Android ends a recording after 180 s. It writes a dot per picture, which also ends the loop
        # when nobody listens any more.
        self._connection = adb_device.shell(
            f'f={self.FILE}; while :; do screenrecord --output-format=raw-frames '
            f'--size {self.width}x{self.height} --time-limit 180 - 2>/dev/null | '
            f'while head -c {size} > $f.new && [ -s $f.new ]; do mv -f $f.new $f; echo -n . || exit; done; '
            'echo -n - || exit; sleep 0.1; done', stream=True, encoding=None)
        threading.Thread(target=self._listen, name='screen recorder', daemon=True).start()

    def _listen(self):
        try:
            while signs := self._connection.conn.recv(4096):
                with self._news:
                    self.count += signs.count(b'.')
                    self._news.notify_all()
                if time.monotonic() - self.asked > self.UNUSED:
                    break
        except OSError as e:
            if self.alive:
                logger.warning('the screen recording ended: %s', e)
        self.close()

    def picture(self, timeout):
        """The newest picture, if possible one from after now. None if there isn't any."""
        self.asked = time.monotonic()
        with self._news:
            count = self.count
            self._news.wait_for(lambda: self.count > count or not self.alive, timeout)
            count = self.count
        if not count or not self.alive:
            return None
        if self._last is None or self._last[0] != count:
            data = zlib.decompress(self.adb.shell(f'gzip -1 < {self.FILE}', encoding=None, timeout=15), wbits=31)
            pixels = np.frombuffer(data, np.uint8).reshape(self.height, self.width, 3)
            pixels = cv2.resize(pixels, self.full, interpolation=cv2.INTER_LINEAR)
            self._last = count, cv2.cvtColor(pixels, cv2.COLOR_RGB2BGR)
        return self._last[1].copy()

    def close(self):
        if not self.alive:
            return
        with self._news:
            self.alive = False
            self._news.notify_all()
        try:
            self._connection.close()
            # [o]: or it would find and stop itself
            self.adb.shell(f'pkill -f [o]utput-format=raw-frames; sleep 0.3; rm -f {self.FILE} {self.FILE}.new',
                           timeout=5)
        except Exception as e:
            logger.warning('could not stop the screen recording: %s', e)


class Device:
    FRAME = 0.05  # seconds to wait for a new picture, none comes when nothing moves
    START = 3  # seconds until the first picture, or recording doesn't work here

    def __init__(self, adb_device):
        self.adb = adb_device
        self.touch = Touch(adb_device)
        self._down = None
        self._gzip = True
        self._recorder = None
        self._recording = True  # until it turns out that it doesn't work here
        self._early = None

    def look_soon(self, seconds):
        """Takes the next screenshot() in so many seconds, while the finger still moves."""
        early = {}

        def look():
            time.sleep(max(seconds, 0))
            early['when'] = time.monotonic()
            early['picture'] = self._look()
        early['thread'] = threading.Thread(target=look, name='early look', daemon=True)
        self._early = early
        early['thread'].start()

    def screenshot(self):
        early, self._early = self._early, None
        if early:
            early['thread'].join()  # also because two can't look at the same time
            if 'picture' in early and time.monotonic() - early['when'] < 1:
                return early['picture']
        return self._look()

    def _look(self):
        if self._recording and self._recorder is not None:
            try:
                picture = self._recorder.picture(self.FRAME)
            except (ValueError, OSError, adbutils.AdbError, zlib.error) as e:
                logger.warning('could not read the recorded picture: %s', e)
                picture = None
            if picture is not None:
                return picture
            if not self._recorder.count and time.monotonic() - self._recorder.started > self.START:
                logger.warning('recording the screen does not work here, using single screenshots')
                self._recorder.close()
                self._recording = False
        image = self.screencap()
        if self._recording and (self._recorder is None or not self._recorder.alive):
            self._recorder = Recorder(self.adb, image.shape[1], image.shape[0])
        return image

    def screencap(self):
        # ADB is the bottleneck, not the capture: BlueStacks moves ~10 MB/s, so a raw 1080x1920
        # frame (8 MB) takes 0.6-1 s. Fast gzip on the emulator brings that to ~0.15 s.
        data = self._ask('screencap | gzip -1' if self._gzip else 'screencap', encoding=None, timeout=15)
        if self._gzip:
            try:
                data = zlib.decompress(data, wbits=31)
            except zlib.error as e:
                logger.warning('compressed screenshots do not work here (%s), using raw ones', e)
                self._gzip = False
                return self.screencap()
        return decode_screencap(data)

    def shell(self, command, timeout=30) -> str:
        return self._ask(command, timeout=timeout)

    def _ask(self, command, **options):
        try:
            return self.adb.shell(command, **options)
        except (OSError, adbutils.AdbError) as e:
            logger.warning('ADB connection lost (%s), reconnecting', e)
            reconnect(self.adb)
            return self.adb.shell(command, **options)

    def answers(self, serial):
        """Has the emulator at this address started? Uses it from then on."""
        try:
            adb = self.adb._client.device(serial)
            if ':' in serial:
                adb._client.connect(serial, timeout=5)
            if adb.shell('getprop sys.boot_completed', timeout=5).strip() != '1':
                return False
        except Exception as e:  # still starting
            logger.debug('no answer yet: %s', e)
            return False
        self.touch.close()
        self.adb, self.touch, self._recorder = adb, Touch(adb), None
        return True

    def touch_down(self, x, y):
        self.touch.send(f'touch down {int(x)} {int(y)}')
        self._down = int(x), int(y)

    def touch_move(self, x, y):
        self.touch.send(f'touch move {int(x)} {int(y)}')
        self._down = int(x), int(y)

    def touch_up(self, x, y):
        self._down = None
        self.touch.send(f'touch up {int(x)} {int(y)}')

    def key(self, name):
        name = str(name)
        self.touch.send(f'press {name if name.startswith("KEYCODE_") else "KEYCODE_" + name}')

    def release(self):
        """Lift the finger if the script was interrupted in the middle of a chain."""
        if self._down is not None:
            try:
                self.touch_up(*self._down)
            except Exception as e:
                logger.warning('could not lift the finger: %s', e)

    def close(self):
        if self._recorder is not None:
            self._recorder.close()
        self.release()
        self.touch.close()
