import ast
import gzip
import importlib
import json
import zlib
import queue
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace

import adbutils
import cv2
import numpy as np
import pytest

from src.config import config
from src.game import bingo_words, bluestacks, buttons, coins, settings, store
from src.game.board import GLOWING, Board, around_ice, find_bubbles, find_circles, glowing, in_ice, in_sight, longer_chain, neighbours, new_coins, not_missed, plan_any, plan_chains, with_coin, with_saved
from src.game.device import Device, DeviceError, decode_screencap
from src.game.host import ROOT, Host, ScriptError
from src.game import tilt as tilting
from src.game.tilt import Tilt, has_control, install
from src.game.tsums import tsums
from src.game.watchdog import ALIVE_URL, GameStuck, Health, Screen, Watchdog, send_discord
from src.tasks import GameTask, SingleTasks, TsumTask
from tools import translate

SCREENS = Path(__file__).parent / 'screens'


class FakeDevice:
    def __init__(self, screen='Tsum_Gadget_jp.png'):
        self.image = cv2.imread(str(SCREENS / screen))
        self.events, self.commands = [], []

    def screenshot(self):
        return self.image

    def look_soon(self, seconds):
        pass

    def shell(self, command, timeout=30):
        self.commands.append(command)
        return ''

    def touch_down(self, x, y):
        self.events.append(('down', x, y))

    def touch_move(self, x, y):
        self.events.append(('move', x, y))

    def touch_up(self, x, y):
        self.events.append(('up', x, y))

    def key(self, name):
        self.events.append(('key', name))


@pytest.fixture(autouse=True)
def no_real_keys(monkeypatch):
    """The tests must not press keys in the BlueStacks that may be running here."""
    monkeypatch.setattr('src.game.host.Tilt', lambda: SimpleNamespace(hold=lambda *directions: True))
    monkeypatch.setattr('src.game.host.install', lambda: False)


def unknown_tsum():
    """The home page with a Tsum that has no script: a green Elsa."""
    screen = cv2.imread(str(SCREENS / 'ranking_jp.png'))
    x, y, w, h = tsums.HEAD
    head = screen[y - 10:y + h + 10, x - 10:x + w + 10]
    head[:] = 255 - head[:, ::-1]
    return screen


def make_host(tmp_path, device=None, **kwargs):
    kwargs.setdefault('sleep', lambda s: None)
    return Host(device or FakeDevice(), tmp_path / 'storage', log=lambda m: None, **kwargs)


@pytest.mark.parametrize('screen, page', [
    ('Tsum_Gadget_jp.png', 'GamePlaying'), ('ranking_jp.png', 'FriendPage'),
    ('all_hearts_jp.png', 'MailBox'), ('network_timeout_en.png', 'NetworkTimeout')])
def test_script_recognises_real_screens(tmp_path, screen, page):
    host = make_host(tmp_path, FakeDevice(screen))
    assert host.run('ts = new Tsum(true, false, Logs); ts.findPage(1, 0)') == page


def test_script_finds_tsums_and_links_them_in_one_stroke(tmp_path):
    device = FakeDevice()
    count = make_host(tmp_path, device).run('''
        ts = new Tsum(true, false, Logs);
        var img = ts.playScreenshotSquare();
        var points = findTsums(img); releaseImage(img);
        var groups = classifyTsums(points), board = [];
        groups.forEach(function (g, i) { g.points.forEach(function (p) {
            board.push({tsumIdx: i, x: p.x - 8, y: p.y - 8}); }); });
        ts.linkTsums(calculatePaths(board, Logs)[0]);
        points.length''')
    assert 30 <= count <= 60
    kinds = [e[0] for e in device.events]
    assert kinds == ['down'] + ['move'] * (len(kinds) - 2) + ['up'] and len(kinds) >= 5
    # Every touch lands on the board (1080x1920: square from y=465 to 1545).
    assert all(0 <= x <= 1080 and 465 <= y <= 1545 for _, x, y in device.events)


def test_stopping_ends_the_script_even_through_try_catch(tmp_path):
    class Stop(Exception):
        pass

    calls = []

    def check():
        calls.append(1)
        if len(calls) > 5:
            raise Stop()

    with pytest.raises(Stop):
        make_host(tmp_path, check=check).run('while (true) { try { sleep(1); } catch (e) {} if (!sleepOk()) break; }'
                                             'function sleepOk() { sleep(1); return true; }')
    assert len(calls) == 6


def test_script_errors_are_reported(tmp_path):
    with pytest.raises(ScriptError, match='nope'):
        make_host(tmp_path).run('nope()')


def test_files_stay_in_storage(tmp_path):
    host = make_host(tmp_path)
    host.run('''execute("mkdir -p " + getStoragePath() + "/tsum_record");
                writeFile(getStoragePath() + "/tsum_record/record.txt", "愛心");''')
    assert host.run('readFile(getStoragePath() + "/tsum_record/record.txt")') == '愛心'
    assert host.run('readFile(getStoragePath() + "/missing.txt")') == ''
    assert host.device.commands == []  # nothing was sent to the emulator
    host.run('execute("rm -r " + getStoragePath() + "/tsum_record")')
    assert not (host.storage / 'tsum_record').exists()
    for bad in ('/storage/../../x', '/sdcard/x'):
        with pytest.raises(ValueError):
            host.local_path(bad)


def test_launch_command_drops_old_class_path(tmp_path):
    host = make_host(tmp_path)
    host.run('startTsumTsumApp(true)')
    assert host.device.commands == ['am start --activity-single-top -n com.linecorp.LGTMTM/com.linecorp.LGTMTM.TsumTsum']


def test_images_are_released(tmp_path):
    host = make_host(tmp_path)
    seen = []
    host._log = seen.append
    host.run('var a = getScreenshot(); var b = clone(a); releaseImage(a); releaseImage(b);')
    assert len(host.images) == 0


@pytest.mark.parametrize('header', [12, 16])
def test_decode_screencap(header):
    pixels = np.zeros((2, 3, 4), np.uint8)
    pixels[0, 0] = (255, 10, 20, 255)
    raw = np.array([3, 2, 1, 0][:header // 4], '<u4').tobytes() + pixels.tobytes()
    assert decode_screencap(raw)[0, 0].tolist() == [20, 10, 255]
    with pytest.raises(DeviceError):
        decode_screencap(raw[:-5])


def test_settings_follow_the_script():
    version, found = settings.load()
    by_key = {s.key: s for s in found}
    assert version.isdigit()
    skill = by_key['skillType']
    assert skill.to_script('Cpt. Lightyear') == 'block_cpt_ly_s'
    assert skill.to_ui('block_cpt_ly_s') == 'Cpt. Lightyear'
    assert by_key['maxChain'].to_script(99) == by_key['maxChain'].max
    groups = {g: {s.key for s in found if s.group == g} for g in ('general', 'play', 'hearts', 'unused')}
    assert sum(map(len, groups.values())) == len(found) and groups['unused'] == {'autobuyBoxes', 'skillLevel'}
    assert groups['general'] == {'debugLogs', 'debugGame', 'jpVersion', 'specialScreenRatio', 'autoLaunchApp',
                                 'autoPlayGame', 'tsumMonitorUrl', 'tsumAppRestartFrequency'}
    assert set(SingleTasks.HEARTS) <= groups['hearts'] and {'skillType', 'bonus5to4'} <= groups['play']


@pytest.mark.parametrize('gzip_works', [True, False])
def test_screenshot_falls_back_to_raw(gzip_works):
    raw = np.array([3, 2, 1], '<u4').tobytes() + bytes(3 * 2 * 4)

    class Adb:
        def shell(self, command, encoding=None, timeout=None):
            if 'gzip' in command:
                return gzip.compress(raw) if gzip_works else b'sh: gzip: not found'
            return raw

    assert Device(Adb()).screencap().shape == (2, 3, 3)


class RecordingAdb:
    """An emulator with a 6x3 screen that shows `pictures` (gray values) one after the other."""
    def __init__(self):
        self.signs, self.commands, self.value = queue.Queue(), [], 0

    def show(self, value):
        self.value = value
        self.signs.put(b'.')

    def shell(self, command, encoding=None, timeout=None, stream=False):
        self.commands.append(command)
        if stream:
            return SimpleNamespace(conn=SimpleNamespace(recv=lambda _: self.signs.get()),
                                   close=lambda: self.signs.put(b''))
        if command.startswith('gzip'):
            return gzip.compress(bytes([self.value]) * (4 * 2 * 3))
        return gzip.compress(np.array([6, 3, 1], '<u4').tobytes() + bytes([7]) * (6 * 3 * 4 + 4))


def test_the_screen_is_recorded_and_the_newest_picture_is_fetched():
    adb = RecordingAdb()
    device = Device(adb)
    assert device.screenshot()[0, 0, 0] == 7  # the first one is a screenshot, it tells the size
    for value in (50, 60):
        adb.show(value)
        time.sleep(0.02)
        image = device.screenshot()
        assert image.shape == (3, 6, 3) and (image == value).all()
    assert (device.screenshot() == 60).all()  # nothing moves: the same one, not fetched again
    assert sum(c.startswith('gzip') for c in adb.commands) == 2
    assert adb.commands.count('screencap | gzip -1') == 1
    device.close()
    assert any('pkill -f [o]utput-format' in c for c in adb.commands)


def test_single_screenshots_where_recording_does_not_work(monkeypatch):
    monkeypatch.setattr(Device, 'START', 0.1)
    device = Device(RecordingAdb())
    for _ in range(4):
        assert device.screenshot()[0, 0, 0] == 7
    assert not device._recording


def test_whole_script_plays_until_stopped(tmp_path):
    """start() with auto play, as TsumTask runs it, on a frozen game frame."""
    class Stop(Exception):
        pass

    device, log = FakeDevice(), []

    def check():
        if sum(e[0] == 'up' for e in device.events) >= 25:
            raise Stop()

    values = {s.key: s.default for s in settings.load()[1]}
    values.update(jpVersion=True, autoPlayGame=True, receiveAllHearts=False, skillType='block_cpt_ly_s',
                  clearBubbles=True, langTaiwan=False)
    host = Host(device, tmp_path / 'storage', log=log.append, sleep=lambda s: None, check=check)
    with pytest.raises(Stop):
        host.run(f'start({json.dumps(values)})')
    assert any('Gaming' in line for line in log)
    assert sum(e[0] == 'move' for e in device.events) >= 9  # chains, not only taps
    assert len(host.images) == 0


def test_out_range_blacks_out_the_range(tmp_path):
    device = FakeDevice()
    device.image = np.array([[[10, 20, 30], [200, 200, 200]]], np.uint8)
    host = make_host(tmp_path, device)
    assert host.run('var i = outRange(getScreenshot(), 0,0,0,0, 50,50,50,255);'
                    'getImageColor(i, 0, 0).r + "," + getImageColor(i, 1, 0).r') == '0,200'


class Clock:
    now = 0.0

    def __call__(self):
        return self.now


def make_watchdog(limit=60, max_restarts=2):
    clock, restarts, alerts = Clock(), [], []
    return clock, restarts, alerts, Watchdog(
        limit, max_restarts, lambda: restarts.append(clock.now), alerts.append, clock)


def test_watchdog_restarts_a_stuck_game_then_gives_up():
    clock, restarts, alerts, watchdog = make_watchdog()
    clock.now = 60
    watchdog.check()
    assert restarts == []
    for clock.now in (61, 100, 122):
        watchdog.check()
    assert restarts == [61, 122]
    clock.now = 183
    with pytest.raises(GameStuck):
        watchdog.check()
    assert len(restarts) == 2 and 'still stuck' in alerts[-1]


def test_watchdog_progress_resets_the_count_and_pauses_do_not_count():
    clock, restarts, alerts, watchdog = make_watchdog(max_restarts=1)
    clock.now = 61
    watchdog.check()
    watchdog.alive()
    assert watchdog.restarts == 0 and 'running again' in alerts[-1]
    clock.now = 1061
    watchdog.paused(1000)
    watchdog.check()
    assert restarts == [61]
    clock.now = 1122
    watchdog.check()
    assert restarts == [61, 1122]


def test_script_reports_progress_to_the_app(tmp_path):
    alive = []
    host = make_host(tmp_path, on_alive=lambda: alive.append(1))
    # lastVisitedPages starts with 3 entries, so the first call reports; the next is within a minute.
    host.run(f'ts = new Tsum(true, false, Logs); ts.tsumMonitorUrl = "{ALIVE_URL}";'
             'ts.requestTsumMonitor(); ts.requestTsumMonitor();')
    assert alive == [1]


def test_discord_alert(monkeypatch, caplog):
    sent = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            sent.append((self.headers['User-Agent'], json.loads(self.rfile.read(int(self.headers['Content-Length'])))))
            self.send_response(204)
            self.end_headers()

        def log_message(self, *args):
            pass

    server = HTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.handle_request, daemon=True).start()
    assert send_discord(f'http://127.0.0.1:{server.server_port}/hook', 'stuck @everyone')
    server.server_close()
    assert sent == [('ok-tsumtsum', {'content': 'stuck @everyone', 'allowed_mentions': {'parse': []}})]
    assert not send_discord('not a url/SECRET', 'x')
    assert 'SECRET' not in caplog.text


def test_task_restarts_a_frozen_game_and_stops_after_the_limit(tmp_path, monkeypatch):
    """The task's own wiring, with the real script stuck on a screen that never changes."""
    monkeypatch.setattr(GameTask, 'STORAGE', tmp_path / 'storage')
    device = FakeDevice('network_timeout_en.png')
    device.release = lambda: None
    task = TsumTask.TsumTask.__new__(TsumTask.TsumTask)
    alerts, opened = [], []
    config = {GameTask.STUCK_MINUTES: 0.02, GameTask.MAX_RESTARTS: 1, GameTask.DISCORD: ''}
    task.__dict__.update(
        _executor=SimpleNamespace(check_enabled=lambda: None,
                                  get_task_by_class_name=lambda name: SimpleNamespace(config=config)), sleep=lambda s: time.sleep(min(s, 0.01)),
        script_log=lambda m: None, alert=alerts.append, open_game=lambda d, package: opened.append(package))
    values = {s.key: s.default for s in settings.load()[1]}
    values.update(jpVersion=True, autoPlayGame=True, langTaiwan=False, tsumMonitorUrl='')
    with pytest.raises(GameStuck):
        task.run_script(device, values)
    assert 'am force-stop com.linecorp.LGTMTM' in device.commands
    assert opened == ['com.linecorp.LGTMTM']
    assert '(1/1)' in alerts[0] and 'still stuck' in alerts[-1]


@pytest.mark.parametrize('version, y', [(13, 1072), (9, 1092)])
def test_root_warning_on_bluestacks_is_allowed(tmp_path, version, y):
    class Stop(Exception):
        pass

    device = FakeDevice(f'root_warning_bluestacks_a{version}_jp.png')

    def check():
        if device.events:
            raise Stop()

    host = make_host(tmp_path, device, check=check)
    with pytest.raises(Stop):
        host.run('ts = new Tsum(true, false, Logs); ts.goFriendPage()')
    assert device.events[0] == ('down', 872, y)  # 許可する, and no blind key presses before it


def test_other_dialogs_are_not_taken_for_the_root_warning(tmp_path):
    device = FakeDevice('root_warning_bluestacks_a13_jp.png')
    device.image[830:1040, 160:920] = 255  # same box, other text
    assert make_host(tmp_path, device).run('ts = new Tsum(true, false, Logs); ts.findPage(1, 0)') == 'unknown'


@pytest.mark.parametrize('screen, page', [
    ('store_premium_jp.png', 'TsumTsumStorePage'), ('confirm_box_jp.png', 'ConfirmPurchasePage'),
    ('confirm_capsule_jp.png', 'ConfirmPurchasePage'), ('tap_open_capsule_jp.png', 'TapOpenPage'),
    ('got_tsum_jp.png', 'BoxPurchasedPage'), ('got_ticket_jp.png', 'FriendInfo'),
    ('tap_open_ten_jp.png', 'TapOpenPage'), ('tap_to_next_jp.png', 'TapToNextPage'),
    ('tap_to_next_music_jp.png', 'TapToNextPage'), ('ten_results_jp.png', 'ClosePage'), ('confirm_ten_jp.png', 'ConfirmPurchasePage'),
    ('store_updated_jp.png', 'Received'), ('out_of_coins_jp.png', 'OutOfMedals')])
def test_store_screens(tmp_path, screen, page):
    host = make_host(tmp_path, FakeDevice(screen))
    assert host.run('ts = new Tsum(true, false, Logs); ts.findPage(1, 0)') == page


class FakeStore(FakeDevice):
    """Moves on to the next screen when the right button is tapped; any other tap is a mistake."""
    TEN, ONE, OK, OPEN, CLOSE = (908, 605), (620, 605), (760, 1070), (500, 1600), (550, 1630)

    def __init__(self, steps):
        super().__init__()
        self.steps, self.wrong = list(steps), []
        self.show()

    def show(self):
        self.image = cv2.imread(str(SCREENS / f'{self.steps[0][0]}.png'))

    def touch_down(self, x, y):
        super().touch_down(x, y)
        expected = self.steps[0][1]
        if expected is None or abs(x - expected[0]) > 3 or abs(y - expected[1]) > 3:
            self.wrong.append((self.steps[0][0], x, y))
        elif len(self.steps) > 1:
            self.steps.pop(0)
            self.show()


TEN = ([('store_premium_jp', FakeStore.TEN), ('confirm_ten_jp', FakeStore.OK), ('tap_open_ten_jp', FakeStore.OPEN)]
       + [('tap_to_next_jp', FakeStore.OPEN)] * 10 + [('ten_results_jp', (576, 1660))])
ONE = [('store_premium_jp', FakeStore.ONE), ('confirm_box_jp', FakeStore.OK), ('tap_open_box_jp', FakeStore.OPEN),
       ('got_music_tsum_jp', (576, 1660))]
CAPSULE = [('store_capsule_jp', (755, 605)), ('confirm_capsule_jp', (766, 1464)),
           ('tap_open_capsule_jp', FakeStore.OPEN), ('got_ticket_jp', (576, 1408))]


@pytest.mark.parametrize('limit, steps, reason, pulled', [
    (12, TEN + ONE + ONE + [('store_premium_jp', None)], 'reached the number', 12),
    # Almost sold out: the game refuses 10x.
    (0, TEN + [('store_premium_jp', FakeStore.TEN), ('ten_refused_jp', (774, 1095))] + ONE + ONE
     + [('store_sold_out_jp', None)], 'sold out', 12),
    (0, CAPSULE + CAPSULE + [('store_sold_out_jp', None)], 'sold out', 2),
    # Too few coins for ten: one at a time until there are none.
    (0, TEN + TEN + [('store_premium_jp', FakeStore.TEN), ('out_of_coins_jp', (300, 1080))] + ONE
     + [('store_premium_jp', FakeStore.ONE), ('out_of_coins_jp', (300, 1080)), ('store_sold_out_jp', None)],
     'not enough coins', 21)])
def test_pull_until_nothing_is_left(tmp_path, limit, steps, reason, pulled):
    device = FakeStore([('store_updated_jp', (774, 1095))] + steps)
    values = {s.key: s.default for s in settings.load()[1]}
    values.update(jpVersion=True, langTaiwan=False, pullTen=True, pullLimit=limit)
    result = make_host(tmp_path, device).run(
        f'Tsum.prototype.goTsumsPage = function () {{}}; pullTsums({json.dumps(values)})')
    assert reason in result and f'Pulled {pulled}.' in result
    assert device.wrong == []


@pytest.mark.parametrize('screen, kinds, selected', [
    ('store_premium_jp.png', ['premium_plus', 'premium', 'event', 'happiness'], 1),
    ('store_capsule_jp.png', ['premium_plus', 'premium', 'event', 'happiness'], 2),
    ('store_select_jp.jpg', ['premium_plus', 'premium', 'event', 'happiness'], 1),  # a golden box as the event box
    ('store_sold_out_jp.png', ['premium', 'happiness'], 0)])
def test_boxes_in_the_store(screen, kinds, selected):
    boxes = store.boxes(cv2.imread(str(SCREENS / screen)))
    assert [box['kind'] for box in boxes] == kinds
    assert [box['selected'] for box in boxes] == [i == selected for i in range(len(kinds))]
    assert all(box['far'] < 20 if box['kind'] != 'event' else box['far'] > 40 for box in boxes)


@pytest.mark.parametrize('box, steps, reason, pulled', [
    ('event', [('store_premium_jp', (673, 1330))] + CAPSULE + [('store_capsule_jp', None)], 'reached the number', 1),
    ('premium', [('store_capsule_jp', (407, 1330))] + ONE + [('store_premium_jp', None)], 'reached the number', 1),
    # The game selects another box again after the first pull.
    ('event', CAPSULE + [('store_premium_jp', (673, 1330))] + CAPSULE + [('store_capsule_jp', None)], 'reached the number', 2),
    ('event', [('store_sold_out_jp', None)], 'not in the store', 0),
    ('event2', [('store_capsule_jp', None)], 'not in the store', 0),
    ('premium', [('store_sold_out_jp', None)], 'sold out', 0)])
def test_pulls_only_from_the_chosen_box(tmp_path, box, steps, reason, pulled):
    device = FakeStore(steps)
    values = {s.key: s.default for s in settings.load()[1]}
    values.update(jpVersion=True, langTaiwan=False, pullTen=True, pullLimit=pulled or 1, pullBox=box)
    result = make_host(tmp_path, device).run(
        f'Tsum.prototype.goTsumsPage = function () {{}}; pullTsums({json.dumps(values)})')
    assert reason in result and f'Pulled {pulled}.' in result
    assert device.wrong == []


def app_tasks():
    tasks = {}
    executor = SimpleNamespace(scene=None, get_task_by_class_name=tasks.get)
    for module, name in config['onetime_tasks']:
        if module.startswith('src.'):
            tasks[name] = getattr(importlib.import_module(module), name)(executor=executor, app=None)
            tasks[name].config = dict(tasks[name].default_config)
    return tasks


def test_tasks_have_their_own_settings_and_do_only_their_part():
    tasks = app_tasks()
    assert [t.name for t in tasks.values()] == ['Tsum Tsum', 'Play Game', 'Hearts', 'Pull Tsums', 'Bingo Missions',
                                                  'Heart Sender Report']
    names = [name for t in tasks.values() for name in t.default_config]
    assert len(names) == len(set(names))
    tasks['TsumTask'].config['Japan Version'] = True
    tasks['PlayTask'].config['Skill Waiting time (sec)'] = 5
    tasks['HeartsTask'].config['Auto Send Hearts'] = True
    tasks['PullTask'].config[SingleTasks.PULLS] = 30
    tasks['PullTask'].config[SingleTasks.BOX] = 'Event Box'

    def run(name):
        calls = []
        tasks[name].run_game = lambda *args: calls.append(args) or 'done'
        tasks[name].alert = lambda message: None
        tasks[name].run()
        assert calls[0][0]['jpVersion'] and calls[0][0]['autobuyBoxes'] == 0
        return calls[0]

    (both,), (play,), (hearts,), pull = map(run, ('TsumTask', 'PlayTask', 'HeartsTask', 'PullTask'))
    assert both['autoPlayGame'] and both['skillWaitingTime'] == 5 and both['sendHeartsAuto']
    assert play['autoPlayGame'] and play['skillWaitingTime'] == 5 and not any(play[key] for key in SingleTasks.HEARTS)
    assert not hearts['autoPlayGame'] and hearts['sendHeartsAuto']
    assert pull[1] == 'pullTsums' and pull[0]['pullLimit'] == 30 and pull[0]['pullTen']
    assert pull[0]['pullBox'] == 'event'
    assert not pull[0]['autoPlayGame']  # else the watchdog restarts the game


def test_board_tells_characters_apart():
    image = cv2.imread(str(SCREENS / 'Tsum_Gadget_jp.png'))[465:1545]
    points, kinds = Board().read(image)
    # Places in the picture (0-400): characters there, looked up by eye.
    places = {'pig': [(112, 88), (131, 130), (178, 230), (215, 303)], 'gadget': [(34, 190), (72, 267), (27, 282)],
              'flower': [(222, 285), (107, 310), (145, 283)], 'eeyore': [(30, 237), (115, 187), (243, 138)]}
    found = {}
    for name, spots in places.items():
        for spot in spots:
            distance = np.hypot(*(points - spot).T)
            if distance.min() < 15:
                found.setdefault(name, set()).add(int(kinds[distance.argmin()]))
    assert set(found) == set(places)
    assert all(len(kind) == 1 for kind in found.values())  # each is one kind
    assert len(set.union(*found.values())) == len(places)  # and none share one


def test_chains_are_long_separate_and_within_reach():
    # Nearest first from the left end would strand the Tsum above the start.
    points = np.array([(100, 300), (100, 240), (160, 300), (220, 300), (280, 300),  # one chain of 5
                       (100, 50), (150, 50), (200, 50), (300, 50)], float)  # 3, and one out of reach
    kinds = np.array([0] * 5 + [1] * 4)
    chains = plan_chains(points, kinds, reach=70)
    assert [sorted(c) for c in chains] == [[5, 6, 7], [0, 1, 2, 3, 4]]  # the upper one first
    for chain in chains:
        assert all(np.hypot(*(points[a] - points[b])) < 70 for a, b in zip(chain, chain[1:]))
    assert plan_chains(np.zeros((0, 2)), np.zeros(0, int), 70) == []


@pytest.mark.parametrize('better', [True, False])
def test_playing_links_the_planned_chains(tmp_path, better):
    device = FakeDevice()
    host = make_host(tmp_path, device)
    host.run(f'''
        ts = new Tsum(true, false, Logs);
        Tsum.prototype.goGamePlayingPage = function () {{}};
        Tsum.prototype.requestTsumMonitor = function () {{}};
        Tsum.prototype.useSkill = Tsum.prototype.sleep = function () {{ throw 'one look is enough'; }};
        playBetter({json.dumps(better)});
        playBetter.finger = function () {{ return {{time: 0, steps: 1}}; }};
        ts.isRunning = true; ts.isPause = false;
        try {{ ts.taskPlayGameQuick(); }} catch (e) {{ if (e !== 'one look is enough') throw e; }}''')
    lengths, moves = [], 0
    for kind, *_ in device.events:
        if kind == 'down':
            moves = 0
        elif kind == 'move':
            moves += 1
        elif moves:
            lengths.append(moves)
    assert lengths and min(lengths) >= 3
    assert (max(lengths) > 3) is better  # the original stops at Maximum Chain Number, 3


def test_screenshots_are_shared_only_until_something_is_touched(tmp_path):
    device = FakeDevice()
    shots = []
    device.screenshot = lambda: shots.append(1) or device.image
    host = make_host(tmp_path, device)
    host.frame(), host.frame()
    assert len(shots) == 2  # not in a round
    host.new_round(5)
    host.frame(), host.frame()
    assert len(shots) == 3
    host.tap(1, 1, 0)
    host.frame()
    assert len(shots) == 4


def test_gaston_repairs_his_chain_and_holds_the_last_one(tmp_path):
    device = FakeDevice()
    host = make_host(tmp_path, device)
    unused = host.run('''
        ts = new Tsum(true, false, Logs);
        ts.isRunning = ts.clearBubbles = true;
        playBetter.finger = function () { return {time: 0, steps: 1}; };
        ts.gameBubbles = [{x: 50, y: 50, r: 20}, {x: 90, y: 90, r: 20}];
        ts.sleep = function () {};
        var path = [], still = false, checks, i;
        for (i = 0; i < 16; i++) path.push([i / 20, 0.1]);
        var near = [[0.3, 0.3], [0.35, 0.3], [0.4, 0.3]], far = [[0.8, 0.9], [0.85, 0.9], [0.9, 0.9]];
        __planOne = function () { return JSON.stringify({still: still, path: path, others: [near, far], rest: 5}); };
        __restChains = function () { return JSON.stringify([far]); };
        __checkChain = function () { return JSON.stringify(Object.assign({bubbles: []}, checks.shift())); };
        playBetter.tsums.gaston.look.call(ts, {red: true});        // still moving: nothing
        still = true;
        checks = [{linked: 6, back: [], path: [[0.5, 0.5], [0.6, 0.5]], red: true}, {linked: 8, back: [], path: [], red: true}];
        playBetter.tsums.gaston.look.call(ts, {red: true});        // link, two more, let go, one bubble
        tapDown(0, 0, 0);            // a mark between the two
        checks = [{linked: 16, back: [], path: [], red: true}, {linked: 16, back: [], path: [], red: false},
                  {linked: 16, back: [], path: [], red: true}, {linked: 16, back: [], path: [], red: false},
                  {linked: 16, back: [], path: [], red: false}];
        still = false;
        ts.red.start = Date.now() - 5300;
        playBetter.tsums.gaston.look.call(ts, {red: true});        // the board is still filling up: wait
        ts.red.start -= 1000;
        playBetter.tsums.gaston.look.call(ts, {red: true});        // almost over: hold until it's not red
        checks.length;
    ''')
    mark = device.events.index(('down', 0, 0))
    first, last = device.events[:mark], device.events[mark + 1:]
    others = ['down', 'move', 'move', 'move', 'up']  # only those that the bubble doesn't clear
    assert [e[0] for e in first] == ['down'] + ['move'] * 18 + ['up', 'down', 'up'] + others
    assert [e[0] for e in last[:15]] == ['down'] + ['move'] * 8 + ['up'] + others  # one part, no way on
    assert {e[1:] for e in last[15:]} == {(160, 1702)}  # the skill, not a bubble
    assert unused == 0  # it went on holding when the red came back


def test_linked_tsums_are_seen_and_the_chain_goes_on_from_the_last(tmp_path):
    image = cv2.imread(str(SCREENS / 'gaston_chain_jp.png'))
    host = make_host(tmp_path, FakeDevice('gaston_chain_jp.png'))
    # By eye: 13 linked, from the left edge along the bottom to (321, 167); then free Gastons.
    chain = [(30, 198), (25, 254), (33, 305), (94, 306), (151, 308), (131, 261), (192, 271), (223, 311), (273, 316),
             (287, 266), (320, 224), (274, 195), (321, 167)]
    free = [(347, 140), (375, 90), (320, 80)]
    host._own, host._path = np.array(chain + free, float), list(range(14))
    host._board = Board()
    check = json.loads(host.check_chain(0, 465, 1080, 1080))
    assert check['linked'] == 13
    assert len(check['path']) >= 2 and np.hypot(*(np.array(check['path'][0]) * 400 - chain[-1])) < 80


def test_a_link_that_failed_twice_is_not_tried_again(tmp_path):
    host = make_host(tmp_path, FakeDevice())
    held = np.array([[80, 100], [140, 100], [200, 100]], float)
    others = np.array([[265, 100], [325, 100], [385, 100], [200, 170], [200, 230]], float)  # right is longer
    host.frame = lambda: np.zeros((1920, 1080, 3), np.uint8)
    host._own, host._path = np.concatenate([held, others]), [0, 1, 2, 3, 4, 5]
    host._free = lambda image, done, before: before
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr('src.game.host.linked', lambda image, points: np.arange(len(points)) < 3)
        ways = [json.loads(host.check_chain(0, 465, 1080, 1080))['path'] for _ in range(3)]
    ways = [(np.array(way) * 400).round().tolist() for way in ways]
    assert ways == [others[:3].tolist(), others[3:].tolist(), others[3:].tolist()]


def test_a_bubble_missed_by_the_first_look_still_ends_the_chain(tmp_path):
    device = FakeDevice()
    host = make_host(tmp_path, device)
    host.run('''
        ts = new Tsum(true, false, Logs);
        ts.isRunning = ts.clearBubbles = true;
        playBetter.finger = function () { return {time: 0, steps: 1}; };
        ts.gameBubbles = [];
        ts.sleep = function () {};
        var path = [], checks = [[[0.5, 0.9]], []];
        for (var i = 0; i < 16; i++) path.push([i / 20, 0.1]);
        __planOne = function () { return JSON.stringify({still: true, path: path, others: [], rest: 5}); };
        __checkChain = function () {
            return JSON.stringify({linked: 16, back: [], path: checks.length > 1 ? [[0.8, 0.1]] : [], red: true,
                                   bubbles: checks.shift()});
        };
        playBetter.tsums.gaston.look.call(ts, {red: true});
    ''')
    assert [e for e in device.events if e[0] == 'down'][-1][1:] == (540, 465 + 972)


def test_dark_boards_are_not_played():
    image = cv2.imread(str(SCREENS / 'Tsum_Gadget_jp.png'))[465:1545]
    board = Board()
    assert len(board.read(image)[0]) > 30 and not board.dark and not board.red
    assert len(board.read((image * 0.35).astype(np.uint8))[0]) == 0 and board.dark


def test_glide_moves_evenly_and_ends_on_the_tsum(tmp_path):
    device = FakeDevice()
    started = time.perf_counter()
    make_host(tmp_path, device).glide(100, 100, 200, 60, 20, 4)
    assert time.perf_counter() - started >= 0.02
    assert device.events == [('move', 125, 90), ('move', 150, 80), ('move', 175, 70), ('move', 200, 60)]


@pytest.mark.parametrize('screen, locked', [('round_result_locked_jp.png', True), ('ranking_jp.png', False)])
def test_lock_in_the_results_is_seen_once(tmp_path, screen, locked):
    host = make_host(tmp_path, FakeDevice(screen))
    host.frame()
    assert not host.lock_seen()  # no round was played
    host.new_round(5)
    host.end_round()
    host.frame()
    assert host.lock_seen() is locked  # not NumPy's kind of bool, which the script can't take
    assert not host.lock_seen()


@pytest.mark.parametrize('moved, still', [(0, True), (20, True), (80, False)])
def test_gaston_links_once_the_board_stands_still(tmp_path, moved, still):
    host = make_host(tmp_path, FakeDevice())
    screen = cv2.imread(str(SCREENS / 'gaston_chain_jp.png'))
    host.new_round(5)
    host.frame = lambda: screen
    assert not json.loads(host.plan_one(0, 465, 1080, 1080))['still']  # nothing to compare with
    screen = np.roll(screen, moved, axis=0)
    plan = json.loads(host.plan_one(0, 465, 1080, 1080))
    assert plan['still'] == still
    assert all(len(chain) >= 3 for chain in plan['others']) and (plan['others'] or not still)


@pytest.mark.parametrize('screen, bubbles', [('gaston_bubbles_jp.png', [(113, 303), (213, 269)]),
                                             ('gaston_chain_jp.png', [(185, 356)])])
def test_bubbles_are_found_in_red_light(tmp_path, screen, bubbles):
    host = make_host(tmp_path, FakeDevice(screen))
    found = sorted(json.loads(host.find_bubbles(0, 465, 1080, 1080)))
    assert np.array(found) * 400 == pytest.approx(np.array(bubbles), abs=5)


def test_gaston_makes_bubbles_first_when_many_others_are_left(tmp_path):
    device = FakeDevice()
    host = make_host(tmp_path, device)
    host.run('''
        ts = new Tsum(true, false, Logs);
        ts.isRunning = ts.clearBubbles = true;
        playBetter.finger = function () { return {time: 0, steps: 1}; };
        ts.sleep = function () {};
        var plan = {still: true, path: [], others: [], rest: 25};
        for (var i = 0; i < 16; i++) plan.path.push([i / 20, 0.1]);
        __planOne = function () { return JSON.stringify(plan); };
        playBetter.tsums.gaston.look.call(ts, {red: true});        // two chains of 8
        plan.still = false;
        ts.gameBubbles = [{x: 50, y: 50}, {x: 90, y: 150}, {x: 60, y: 90}];
        playBetter.tsums.gaston.look.call(ts, {red: true});        // pops the two lowest, keeps one for the long chain
    ''')
    kinds = [e[0] for e in device.events]
    assert kinds == (['down'] + ['move'] * 8 + ['up']) * 2 + ['down', 'up'] * 2
    ys = [e[2] for e in device.events if e[0] == 'down'][2:]
    assert ys == sorted(ys, reverse=True) and ys[1] > 465 + 1080 * 0.4


def test_a_chain_in_a_corner_goes_back_and_takes_the_rest(tmp_path):
    host = make_host(tmp_path, FakeDevice())
    # A row of links that ends in a corner, while the others hang on the one before.
    held = np.array([[320, 100], [260, 100], [200, 100], [140, 100], [80, 100]], float)
    others = np.array([[140, 170], [140, 240], [200, 260], [260, 260], [320, 260]], float)
    host.frame = lambda: np.zeros((1920, 1080, 3), np.uint8)
    host._own, host._path = np.concatenate([held, others]), list(range(5))
    host._free = lambda image, done, before: before
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr('src.game.host.linked', lambda image, points: np.arange(len(points)) < 5)
        check = json.loads(host.check_chain(0, 465, 1080, 1080))
    assert np.allclose(np.array(check['back']) * 400, held[[3]])
    assert np.allclose(np.array(check['path']) * 400, others)
    assert check['linked'] == 5 and host._path == [0, 1, 2, 3, 5, 6, 7, 8, 9]


@pytest.mark.parametrize('screen, red', [('gaston_full_jp.png', True), ('gaston_bubbles_jp.png', True),
                                         ('Tsum_Gadget_jp.png', False)])
def test_red_light_is_seen_even_on_a_board_full_of_gastons(screen, red):
    board = Board()
    board.read(cv2.imread(str(SCREENS / screen))[465:1545])
    assert board.red == red


def test_lightyear_taps_the_board_and_then_the_top(tmp_path):
    device = FakeDevice()
    host = make_host(tmp_path, device)
    host.run('''
        ts = new Tsum(true, false, Logs);
        ts.isRunning = true;
        ts.skillLevel = 6;
        ts.sleep = function () {};
        var looks = ['active', 'far'];
        ts.checkSkillReadiness = function () { return looks.shift(); };
        playBetter.tsums.lightyear.skill.call(ts);
        looks = ['active', 'active', 'active', 'active', 'active', 'active', 'active', 'active'];
        playBetter.tsums.lightyear.skill.call(ts);  // the game doesn't react: no taps on the board
    ''')
    taps = [e[1:] for e in device.events if e[0] == 'down']
    skill, fan, top = (160, 1702), (985, 1652), (540, 414)
    assert taps == [skill, skill, fan, (790, 1050), (290, 1050), top, top, top] + [skill] * 8


def test_tilt_holds_keys_in_the_bluestacks_window(tmp_path, monkeypatch):
    sent = []

    class User32:
        class FindWindowW:
            restype = None
            def __new__(cls, _, title):
                return 7 if title == 'Android 13' else None

        class PostMessageW:
            argtypes = None
            def __new__(cls, window, message, key, info):
                if message in (0x100, 0x101):
                    sent.append((window, message, key))

        MapVirtualKeyW = staticmethod(lambda key, _: 1)

    monkeypatch.setattr(tilting, 'has_control', lambda: True)
    tilt = Tilt(user32=User32)
    assert tilt.hold('right', 'down') and sent == [(7, 0x100, 0x28), (7, 0x100, 0x27)]
    sent.clear()
    tilt.hold('down')
    assert sent == [(7, 0x101, 0x27), (7, 0x100, 0x28)]
    sent.clear()
    tilt.hold()
    assert sent == [(7, 0x101, 0x28)]
    assert not Tilt('Other', User32).hold('down')

    assert not has_control(tmp_path)
    assert install(tmp_path) and has_control(tmp_path) and not install(tmp_path)  # never replaces the user's own controls
    controls = json.loads((tmp_path / 'com.linecorp.LGTMTM.cfg').read_text())['ControlSchemes'][0]['GameControls']
    assert [c['Type'] for c in controls] == ['Tilt']


def test_jedi_luke_tilts_only_during_his_skill(tmp_path):
    device = FakeDevice()
    host, held = make_host(tmp_path, device), []
    host._tilt = SimpleNamespace(hold=lambda *directions: held.append(directions))
    host.run('''
        playBetter(true);
        playBetter.use('luke');
        ts = new Tsum(true, false, Logs);
        ts.isRunning = true;
        var now = 0, looks = ['far', 'active'];
        Date.now = function () { return now; };
        ts.sleep = function (ms) { now += ms; };
        glide = function (x0, y0, x1, y1, ms) { now += ms; };
        ts.checkSkillReadiness = function () { return looks.shift(); };
        ts.useSkill();
        ts.useSkill();
    ''')
    assert held == [('right',), ('right', 'down'), ('down',), ()]
    cuts = [e for e in device.events if e[0] == 'down'][1:]
    assert len(cuts) in (5, 6) and {e[1:] for e in cuts} == {(820, 1200)}


def test_own_tsum_is_recognized_and_remembered(tmp_path):
    screen = unknown_tsum()
    x, y, w, h = tsums.HEAD
    memory = tsums.Tsums(tmp_path)
    for name in tsums.NAMES:
        frame = screen.copy()
        frame[y + 3:y + 3 + h, x - 4:x - 4 + w] = memory.pictures[name]
        assert memory.see(frame, 'burst') == name == tsums.Tsums(tmp_path).last
        small = cv2.resize(frame, (720, 1280), interpolation=cv2.INTER_AREA)
        assert memory.recognize(small) == name
    assert memory.see(screen, 'block_moana_s') == 'tsum1'  # one without a script
    assert memory.see(frame, 'burst') == name
    memory = tsums.Tsums(tmp_path)
    assert memory.see(screen, 'burst') == 'tsum1' and memory.skill_type('tsum1') == 'block_moana_s'
    memory.set_skill_type('tsum1', 'burst')
    assert tsums.Tsums(tmp_path).skill_type('tsum1') == 'burst'


def test_the_script_plays_like_the_tsum_on_the_home_page(tmp_path):
    screen = cv2.imread(str(SCREENS / 'ranking_jp.png'))
    x, y, w, h = tsums.HEAD
    screen[y:y + h, x:x + w] = cv2.imread(str(tsums.FOLDER / 'luke.png'))
    host = make_host(tmp_path, SimpleNamespace(screenshot=lambda: screen, touch=None))
    result = host.run('''
        playBetter(true);
        ts = new Tsum(true, false, Logs);
        ts.isRunning = true;
        ts.skillType = 'burst';
        ts.requestTsumMonitor = function () {};
        ts.goGamePlayingPage = function () { this.findPageObject(1, 0); };
        ts.playRound = function () { result = this.skillType; };
        var result;
        ts.taskPlayGameQuick();
        result;
    ''')
    assert result == 'block_lukej_s' and host.tsums.last == 'luke'


@pytest.mark.parametrize('better, override, picture, skill, level', [
    (True, False, 'lightyear', 'block_cpt_ly_s', 4),
    (False, False, 'lightyear', 'block_cpt_ly_s', 4),  # the original way takes the skill of the own Tsum, too
    (False, False, 'rey', 'burst', 3),  # her script plays the skill itself, the original one can't
    (True, True, 'lightyear', 'burst', 3),
    (False, True, 'lightyear', 'burst', 3),
])
def test_skill_type_and_level_belong_to_the_tsum(tmp_path, better, override, picture, skill, level):
    screen = cv2.imread(str(SCREENS / 'ranking_jp.png'))
    x, y, w, h = tsums.HEAD
    screen[y:y + h, x:x + w] = cv2.imread(str(tsums.FOLDER / f'{picture}.png'))
    tapped = []
    host = make_host(tmp_path, SimpleNamespace(screenshot=lambda: screen, touch=None, touch_down=lambda *at: tapped.append(at),
                                               touch_up=lambda *at: None), sleep=lambda seconds: None)
    page = tsums.Tsums(host.tsums.folder)  # the page Tsums, after the task has started
    page.set_level('lightyear', 4)
    values = {s.key: s.default for s in settings.load()[1]} | {
        'jpVersion': True, 'betterPlay': better, 'overrideSkillType': override}
    result = host.run('''
        var result;
        TaskController.prototype.start = function () {};
        start(%s);
        ts.requestTsumMonitor = function () {};
        ts.goGamePlayingPage = function () {
          this.findPageObject(1, 0);
          result = JSON.stringify([this.skillType, this.skillLevel]);
          this.isRunning = false;
        };
        ts.playRound = function () {};
        ts.taskPlayGameQuick();
        result;
    ''' % json.dumps(values))
    assert json.loads(result) == [skill, level]
    assert len(tapped) == (skill == 'block_cpt_ly_s' and better)  # tried to open the page with the skill level


def test_a_task_only_offers_skill_types_for_any_tsum():
    skill = next(s for s in settings.load()[1] if s.key == 'skillType')
    assert skill.choices == ['Burst', 'Burst bubbles', 'Pair Tsum', 'No Skill']
    assert skill.to_script('Moana') == 'block_moana_s'  # one that was chosen before still works
    tasks = app_tasks()
    names = list(tasks['PlayTask'].default_config)
    assert 'Skill Level' not in names and names[names.index('Skill Type') + 1] == 'Skill Type For Every Tsum'
    assert tasks['PlayTask'].config_type['Skill Type']['options'] == skill.choices


def test_different_tsums_that_glow_are_linked_together():
    image = cv2.imread(str(SCREENS / 'malleus_glow.jpg'))  # his skill: 4 characters with a green outline
    points = find_circles(image)
    on = points[glowing(image, points)]
    # Outlined ones by eye, then ones that only lie next to them.
    for x, y in [(231, 118), (152, 184), (207, 213), (331, 143), (165, 243), (294, 248)]:
        assert np.hypot(*(on - (x, y)).T).min() < 12
    for x, y in [(147, 142), (120, 276), (256, 217), (258, 295), (120, 237)]:
        assert np.hypot(*(on - (x, y)).T).min() > 12
    board = Board()
    points, kinds = board.read(image, glow='green')
    chains = plan_chains(points, kinds, 90, mine=GLOWING, mine_first=True)
    assert len(chains[0]) >= 6 and all(kinds[chains[0]] == GLOWING)
    assert GLOWING not in Board().read(image)[1]


def test_settings_that_do_nothing_are_greyed_out(tmp_path):
    from ok.ui.qt.tasks.config_form import ConfigForm
    from ok.util.config import Config
    from PySide6.QtWidgets import QApplication
    from src.gui import greyed
    app = QApplication.instance() or QApplication(['test', '-platform', 'offscreen'])
    assert app is not None
    greyed.install()
    task = app_tasks()['PlayTask']
    form = ConfigForm(task, Config('PlayTask', task.default_config, folder=str(tmp_path)), task.default_config,
                      task.config_description, task.config_type)
    better = form.config_widget_by_key['Better Playing'].switch_button

    def usable():
        return [form.config_widget_by_key[name].isEnabled() for name in (
            'Maximum Chain Number', 'Pause When Calculating', 'Unlock Levels When Seen', 'Use Fan')]
    assert usable() == [False, False, True, True]
    better.setChecked(False)
    assert usable() == [True, True, False, True]
    better.setChecked(True)
    assert usable() == [False, False, True, True]


def test_own_chain_can_go_first():
    points = np.array([[x, 50] for x in (20, 60, 100, 140)] + [[x, 300] for x in (20, 60, 100)], float)
    kinds = np.array([0] * 4 + [1] * 3)
    assert [kinds[c[0]] for c in plan_chains(points, kinds, 80, mine=1)] == [0, 1]
    assert [kinds[c[0]] for c in plan_chains(points, kinds, 80, mine=1, mine_first=True)] == [1, 0]


def test_the_tab_shows_each_script(tmp_path):
    pytest.importorskip('PySide6')
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(['test', '-platform', 'offscreen'])
    from src.gui.TsumTab import TsumTab
    memory = tsums.Tsums(tmp_path)
    memory.see(unknown_tsum(), 'block_moana_s')
    tab = TsumTab(tmp_path)
    assert tab.list.count() == len(tsums.NAMES) + 3 + len(tab.skill.options) and 'Tsum 1' in tab.now.text()
    assert tab.choice.currentText() == tab.skill.to_ui('block_moana_s')
    tab.choice.setCurrentText('Cpt. Lightyear')
    tab.save_skill()
    assert tsums.Tsums(tmp_path).skill_type('tsum1') == 'block_cpt_ly_s'
    tab.wanted.setText('Doctor Doom')
    text = tab.prompt.toPlainText()  # for an AI agent: with the picture and Skill Type of the selected Tsum
    assert '"Doctor Doom"' in text and str(tmp_path / 'tsum1.png') in text and 'Cpt. Lightyear' in text
    assert not re.search(r'\{\w+\}', text)
    for file in re.findall(r'(?:src|tests|tools)/[\w/.]+\.(?:js|py)', text.replace('\\', '/')):
        assert (ROOT / file).exists(), file
    tab.copy_prompt()
    assert app.clipboard().text() == text and tab.copy.text() == 'Copied ✓'
    for row in range(len(tsums.NAMES) + 3, tab.list.count()):  # those of the original script
        tab.list.setCurrentRow(row)
        code = tab.code.toPlainText()
        pair = tab.list.item(row).data(256) == 'original:block_pair_tsum'  # only a condition in the script
        assert code.count('{') == code.count('}') and ('two skill buttons' if pair else 'this.skillType ===') in code
    tab.list.setCurrentRow(list(tsums.NAMES).index('lightyear'))
    assert not tab.level.isHidden() and tab.level.value() == 6
    tab.level.setValue(3)
    assert tsums.Tsums(tmp_path).level('lightyear') == 3 and tsums.Tsums(tmp_path).last == 'tsum1'
    tab.list.setCurrentRow(0)
    assert tab.level.isHidden()
    assert 'tsum1' not in tab.prompt.toPlainText() and tab.copy.text() == 'Copy'
    assert 'playBetter.tsums.gaston' in tab.code.toPlainText()
    tab.close()
    tab.deleteLater()
    app.sendPostedEvents()
    app.processEvents()


def test_a_bouncing_button_is_not_learned_as_a_new_tsum(tmp_path):
    still = unknown_tsum()
    x, y, w, h = tsums.HEAD
    small = still.copy()
    small[y:y + h, x:x + w] = 255 - small[y:y + h, x:x + w]
    frames = [small, still]
    host = make_host(tmp_path, SimpleNamespace(screenshot=lambda: frames.pop(0), touch=None))
    assert host.which_tsum('burst') is None and not host.tsums.learned
    frames = [still, still]
    assert host.which_tsum('burst') == 'tsum1'


def test_health_tells_what_is_wrong_with_the_game():
    game, answers = 'com.linecorp.LGTMTM', []
    fine = f'pid 1 2\n  mCurrentFocus=null\n  mCurrentFocus=Window{{a u0 {game}/{game}.TsumTsum}}\n'
    behind = 'pid 1\n  mCurrentFocus=Window{a u0 com.android.vending/com.android.Main}\n'
    hangs = f'pid 1\n  mCurrentFocus=Window{{a u0 Application Not Responding: {game}}}\n'
    health = Health(lambda command: answers.pop(0), game)
    for answer, state, times in ((fine, None, 5), ('pid \n' + behind[6:], 'closed', 2), (hangs, 'hangs', 2),
                                 (behind, 'behind', 3), ('pid 1\n  mCurrentFocus=null', None, 5), ('', None, 5)):
        health.reset()
        for i in range(times):
            assert health.problem() is None
            answers.append(answer)
            health.look()
        assert health.problem() == state
    health.look()  # raises, that is no news
    assert health.problem() is None


def test_screen_notices_a_frozen_or_unknown_picture():
    clock = Clock()
    screen, still = Screen(clock), np.zeros((1920, 1080, 3), np.uint8)
    other = still.copy()
    other[900:1000, 500:600] = 200

    def watch(seconds, page, *frames):
        for i in range(seconds // 10):
            clock.now += 10
            screen.look(frames[i % len(frames)])
            if page is not None:
                screen.page(page)

    watch(600, 'FriendPage', still)  # waiting for hearts
    assert screen.problem() is None
    screen.reset()
    watch(110, 'GamePlaying', still)
    assert screen.problem() is None
    watch(30, None, still)
    assert screen.problem() == 'frozen'
    screen.reset()
    watch(100, '', still)
    clock.now += 1000  # paused by the user
    watch(100, '', still)
    assert screen.problem() is None
    screen.reset()
    watch(290, '', still, other)
    assert screen.problem() is None
    watch(30, '', still, other)
    assert screen.problem() == 'lost'
    watch(10, 'FriendPage', other)
    assert screen.problem() is None


@pytest.mark.parametrize('problem, killed', [('closed', True), ('behind', False)])
def test_task_acts_on_a_problem_at_once(tmp_path, monkeypatch, problem, killed):
    monkeypatch.setattr(GameTask, 'STORAGE', tmp_path / 'storage')
    monkeypatch.setattr(Health, 'start', lambda self: None)
    monkeypatch.setattr(Health, 'problem', lambda self: problem)
    device = FakeDevice('network_timeout_en.png')
    device.release = lambda: None
    task = TsumTask.TsumTask.__new__(TsumTask.TsumTask)
    alerts, opened = [], []
    config = {GameTask.STUCK_MINUTES: 20, GameTask.MAX_RESTARTS: 1, GameTask.DISCORD: ''}
    task.__dict__.update(
        _executor=SimpleNamespace(check_enabled=lambda: None,
                                  get_task_by_class_name=lambda name: SimpleNamespace(config=config)),
        sleep=lambda s: None, script_log=lambda m: None, alert=alerts.append,
        open_game=lambda d, package: opened.append(package))
    values = {s.key: s.default for s in settings.load()[1]}
    values.update(jpVersion=True, autoPlayGame=True, langTaiwan=False, tsumMonitorUrl='')
    with pytest.raises(GameStuck):
        task.run_script(device, values)
    assert opened == ['com.linecorp.LGTMTM'] and GameTask.PROBLEMS[problem] in alerts[0]
    assert ('am force-stop com.linecorp.LGTMTM' in device.commands) == killed


def test_adb_is_connected_again_when_it_is_lost():
    calls = []

    class Client:
        def disconnect(self, serial): calls.append('disconnect')
        def connect(self, serial, timeout): calls.append('connect')

    class Adb:
        serial, _client = '127.0.0.1:5555', Client()

        def shell(self, command, **options):
            if 'connect' not in calls:
                raise adbutils.AdbError('device offline')
            return 'here' if 'echo' in command else 'answer'

    assert Device(Adb()).shell('getprop') == 'answer' and calls == ['disconnect', 'connect']


@pytest.mark.parametrize('name', ['chernabog', 'rey'])  # horns cover the edge of the button; two heads
def test_the_own_tsum_is_recognized_on_the_home_page(tmp_path, name):
    host = make_host(tmp_path, FakeDevice(f'home_{name}_jp.png'))
    assert host.which_tsum('burst') == name
    host.tsums.pictures['tsum1'] = tsums.crop(cv2.imread(str(SCREENS / f'home_{name}_jp.png')))  # from before it had a script
    host.tsums.learned['tsum1'] = {'skillType': 'burst'}
    assert host.which_tsum('burst') == name


def test_rey_waits_for_bb8_and_then_clears_with_him(tmp_path):
    device = FakeDevice()
    host = make_host(tmp_path, device)
    mashes = host.run('''
        playBetter(true);
        ts = new Tsum(true, false, Logs);
        ts.isRunning = true;
        ts.sleep = function () {};
        var full = {r: 245, g: 178, b: 25}, empty = {r: 72, g: 99, b: 154}, filling = {r: 5, g: 164, b: 204};
        var now = 100000, colors, at = 0, own = playBetter.tsums.rey, mashes = [];
        Date.now = function () { return now; };
        ts.getColor = function () { return colors[at++ % 3]; };
        own.roundStart.call(ts);
        [[full, empty, empty],      // Rey alone
         [full, empty, filling],    // she waits
         [empty, full, filling],    // he waits
         [full, full, filling],     // BB-8
         [full, empty, filling],    // now Rey, however full he is
         [full, full, filling]].forEach(function (c) {
            colors = c;
            now += 1000;
            mashes.push(own.look.call(ts), !!own.mash.call(ts), own.reach.call(ts) > 0);
        });
        now += 20000;
        mashes.push(own.look.call(ts));  // BB-8 again
        JSON.stringify(mashes);
    ''')
    rey, bb8 = (95, 1655), (235, 1700)
    assert [e[1:] for e in device.events if e[0] == 'down'] == [rey, bb8, rey, rey, bb8]
    assert json.loads(mashes) == [True, True, False, False, False, False, False, False, False,
                                  True, True, True, True, True, True, True, True, True, True]


@pytest.mark.parametrize('name', [n for n in tsums.NAMES if '  skill: function' in (tsums.FOLDER / f'{n}.js').read_text('utf-8')])
def test_a_tsums_own_skill_is_played(tmp_path, name):
    host = make_host(tmp_path, FakeDevice())
    used, kind = host.run(f'''
        playBetter(true);
        var type = playBetter.use('{name}'), used = 0, own = playBetter.tsums.{name}, looks = 0;
        own.skill = function () {{ used++; return true; }};
        own.look = null;
        ts = new Tsum(true, false, Logs);
        ts.skillType = type;
        ts.isRunning = true;
        ts.checkSkillReadiness = function () {{ return 'active'; }};
        ts.scanBoardQuick = function () {{ if (++looks > 3) this.isRunning = false; return {{dark: looks > 1}}; }};
        ts.sleep = ts.linkChains = function () {{}};
        ts.playRound();
        [used, type].join();
    ''').split(',')
    assert int(used) >= 1, kind


@pytest.mark.parametrize('left, popped', [(30, 2), (4, 3), (0, 3)])
def test_no_bubble_is_left_at_the_end(tmp_path, left, popped):
    """The game pops them one by one after the round, which takes 3 seconds each."""
    host = make_host(tmp_path, FakeDevice())
    assert int(host.run(f'''
        playBetter(true);
        ts = new Tsum(true, false, Logs);
        playBetter.use('any');
        __secondsLeft = function () {{ return {left}; }};
        ts.clearBubbles = true;
        ts.gameBubbles = [{{x: 10, y: 10}}, {{x: 90, y: 50}}, {{x: 50, y: 90}}];
        ts.holdTsums = function () {{ return {{x: 1, y: 1}}; }};
        ts.maybeAutoTapSkill = ts.tap = tapUp = function () {{}};
        ts.popGameBubbles = function () {{ popped = this.gameBubbles.length; }};
        ts.linkChains([[[0, 0], [1, 1], [2, 2]]], {{}});
        popped;
    ''')) == popped


def test_the_phone_is_held_upright_during_the_whole_round(tmp_path):
    host = make_host(tmp_path, FakeDevice())
    assert host.run('''
        playBetter(true);
        ts = new Tsum(true, false, Logs);
        ts.skillType = playBetter.use('luke');
        ts.isRunning = true;
        var now = 5000, looks = 0, held = [];
        Date.now = function () { return now; };
        __tilt = function (a, b) { held.push([a, b].join('')); };
        ts.checkSkillReadiness = function () { return 'far'; };
        ts.tap = ts.linkChains = ts.sleep = function () {};
        ts.scanBoardQuick = function () {
            now += 600;
            if (++looks === 6) this.isRunning = false;
            var board = [];
            board.chains = [];
            return board;
        };
        ts.playRound();
        held.join();
    ''') == 'down,down'


@pytest.mark.parametrize('seen, room, let_go', [([4], 1, 3), ([6, 5, 4], 1, 1), ([3], 1, 3), ([9, 9, 9, 9, 9], 1, 0), ([6], 15, 3)])
def test_a_tsum_too_many_is_taken_out_of_the_chain(tmp_path, seen, room, let_go):
    """Between two of a chain the finger can take a third one. Then a chain for one coin gives three."""
    result = make_host(tmp_path, FakeDevice()).run("""
        ts = new Tsum(true, false, Logs);
        var seen = SEEN, at;
        ts.sleep = function () {};
        __countChain = function (x, y, width, height, held) { return held ? seen.shift() : 0; };
        ts.holdTsums = function (path) { at = path[path.length - 1][0]; return {x: at, y: 0}; };
        var up;
        tapUp = function (x) { up = x; };
        ts.linkCounted([[0, 0], [1, 0], [2, 0], [3, 0]], ROOM);
        String(up)""".replace('SEEN', json.dumps(seen)).replace('ROOM', str(room)))
    assert int(result) == let_go


def test_the_giant_bubbles_of_a_skill_are_seen():
    """Miss Bunny makes them. Up to ten of them filled the board, and nothing was left to link."""
    bubbles = np.array(find_bubbles(cv2.imread(str(SCREENS / 'giant_bubbles.jpg'))))
    assert len(bubbles) == 8 and np.abs(bubbles - (230, 340)).max(1).min() < 6


@pytest.mark.parametrize('place, filled', [(0, 3), (1, 9), (2, 10)])
def test_how_full_the_skill_is(tmp_path, place, filled):
    screen = np.zeros((1920, 1080, 3), np.uint8)
    screen[1520:1750, 40:280] = cv2.imread(str(SCREENS / 'skill_dial.png'))[:, place * 240:(place + 1) * 240]
    device = FakeDevice()
    device.image = screen
    result = make_host(tmp_path, device).run('ts = new Tsum(true, false, Logs); ts.skillFilled()')
    assert abs(float(result) * 12 - filled) < 0.01


def test_a_round_for_coins_watches_the_skill_of_every_tsum(tmp_path):
    """Elsa & Olaf's script starts it itself. The game uses a full one after the round, and that gives coins."""
    assert make_host(tmp_path, FakeDevice()).run('''
        playBetter(true);
        ts = new Tsum(true, false, Logs);
        ts.skillType = 'no_skill';
        ts.isRunning = true;
        playBetter.aim([{exact: 399, every: 0}]);
        playBetter.goal();
        var seen, looks = 0;
        ts.checkSkillReadiness = function () { return 'active'; };
        ts.scanBoardQuick = function () { if (++looks > 5) this.isRunning = false; var board = []; board.chains = []; return board; };
        ts.playExactly = function (board, ready) { seen = ready; this.isRunning = false; return true; };
        ts.tap = ts.linkChains = ts.sleep = function () {};
        ts.playRound();
        String(seen);
    ''') == 'true'


def test_a_skill_started_between_the_chains_is_played(tmp_path):
    host = make_host(tmp_path, FakeDevice())
    result = host.run('''
        playBetter(true);
        ts = new Tsum(true, false, Logs);
        ts.skillType = playBetter.use('lightyear');
        ts.isRunning = true;
        var looks = 0, starts = [], taps = 0, now = 5000, own = playBetter.tsums.lightyear;
        Date.now = function () { return now; };
        own.skill = function (board, started) { starts.push(started > 0); this.isRunning = false; return true; };
        ts.checkSkillReadiness = function () { return 'far'; };
        ts.holdTsums = function () { return {x: 1, y: 1}; };
        ts.tap = function (p) { if (p === Button.gameSkill1) taps++; };
        ts.sleep = ts.popGameBubbles = function () {};
        ts.scanBoardQuick = function () {
            var board = [5, 50, 95].map(function (x) { return {tsumIdx: '0', x: x, y: 5}; });
            this.gameBubbles = [];
            board.chains = looks++ === 1 ? [board.slice(), board.map(function (t) { return {tsumIdx: '0', x: t.x, y: 90}; })] : [];
            board.dark = looks === 1 || looks === 5;  // the first one isn't from a tap, then it's bright for a while
            now += 600;
            if (looks > 6) this.isRunning = false;
            return board;
        };
        ts.playRound();
        [taps, starts.join(), looks].join('|');
    ''')
    assert result == '2|true|5'


@pytest.mark.parametrize('screen, close', [
    ('mail_tsum_jp', FakeStore.CLOSE), ('got_tsum_jp', FakeStore.CLOSE), ('got_ticket_jp', (576, 1408))])
def test_mail_with_a_tsum_is_closed(tmp_path, screen, close):
    device = FakeStore([(screen, close), ('ranking_jp', None)])
    values = {s.key: s.default for s in settings.load()[1]}
    make_host(tmp_path, device).run(
        f'ts = new Tsum(true, false, Logs); ts.settings = {json.dumps(values)}; ts.tap(Button.outReceiveClose);')
    assert device.wrong == [] and device.steps[0][0] == 'ranking_jp'


def texts_of_the_app():
    """Every text the app shows, in English."""
    found = {'Tsums', 'Bingo', *(tsums.english(name) for name in tsums.NAMES)}
    for task in app_tasks().values():
        found |= {task.name, task.description, *task.default_config, *task.config_description.values()}
        for kind in task.config_type.values():
            found |= set(kind['options'])
    found |= set(next(s for s in settings.load()[1] if s.key == 'skillType').options)
    for module in ('src.gui.TsumTab', 'src.gui.BingoTab', 'src.tasks.GameTask'):
        module = importlib.import_module(module)
        for name in ('COPY', 'COPIED', 'SHARED', 'PROBLEMS', 'COLUMNS', 'STYLES', 'MISSING'):
            value = getattr(module, name, '')
            found |= set(value.values()) if isinstance(value, dict) else {value} if isinstance(value, str) else set(value)
    found |= {*bingo_words.GOALS.values(), *bingo_words.SCOPES.values(), *bingo_words.CONDITIONS.values(), *bingo_words.PRIZES}
    found |= set(re.findall(r"finish\('(.+?)'\)", (ROOT / 'src/game/pull.js').read_text('utf-8')))
    for file in (ROOT / 'src').rglob('*.py'):
        for node in ast.walk(ast.parse(file.read_text('utf-8'))):
            if isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant) and \
                    getattr(node.func, 'attr', getattr(node.func, 'id', '')) in ('tr', '_tr', 'Exception', 'DeviceError', 'Lost',
                                                                             'AIError'):
                found.add(node.args[0].value)
    return {text for text in found if re.search('[A-Za-z]{2}', text)}


def test_every_text_is_translated():
    texts = json.loads((translate.FOLDER / 'texts.json').read_text('utf-8'))
    assert texts_of_the_app() == set(texts), 'add or remove these in i18n/texts.json'
    for english, others in texts.items():
        assert len(others) == 3 and all(others), english
        for other in others:  # the same places to fill in
            assert sorted(re.findall(r'{\w+}', other)) == sorted(re.findall(r'{\w+}', english)), other
    for file, data in translate.files().items():
        assert file.read_bytes() == data, 'run tools/translate.py'


def result_screens():
    """A whole screen with the counter at the end of a round, and one with its results."""
    during, result = np.zeros((1920, 1080, 3), np.uint8), np.zeros((1920, 1080, 3), np.uint8)
    during[280:366, 300:700] = cv2.imread(str(SCREENS / 'coins_during.png'))
    result[840:1150, 240:840] = cv2.imread(str(SCREENS / 'coins_result.png'))
    return during, result


def test_coins_are_read_from_the_screen():
    during, result = result_screens()
    assert coins.read(coins._cut(during, coins.DURING)) == 16796
    assert coins.read(coins._cut(result, coins.RESULT)) == 25194
    assert coins.read(coins._cut(cv2.resize(during, (540, 960), interpolation=cv2.INTER_AREA), coins.DURING)) == 16796
    assert coins.read(np.zeros((86, 320, 3), np.uint8)) is None
    assert coins.item_costs(cv2.imread(str(SCREENS / 'items_jp.jpg'))) == 2300  # 5>4 and +Coin
    for name, owned in (('ranking_jp', 6452915), ('home_rey_jp', 99999999), ('all_hearts_jp', 2184896),
                        ('out_of_coins_jp', None)):
        assert coins.owned(cv2.imread(str(SCREENS / f'{name}.png'))) == owned


def test_the_clock_of_the_round_is_read():
    clocks = cv2.imread(str(SCREENS / 'clocks.png'))  # also dark, and light blue for the last seconds
    x, y, w, h = coins.CLOCK
    seen = []
    for i in range(clocks.shape[1] // w):
        frame = np.zeros((1920, 1080, 3), np.uint8)
        frame[y:y + h, x:x + w] = clocks[:, i * w:(i + 1) * w]
        seen.append(coins.seconds_left(frame))
    assert seen == [15, 3, 1, 2, 0, 12]
    assert coins.seconds_left(np.zeros((1920, 1080, 3), np.uint8)) is None


def play_round(rounds, clock, seconds=150):
    during, result = result_screens()
    rounds.items(cv2.imread(str(SCREENS / 'items_jp.jpg')))
    rounds.start('hatmickey')
    for _ in range(3):
        clock.now += seconds / 3
        rounds.look(during)
    rounds.end()
    clock.now += 1
    rounds.look(result)
    return rounds.page('FriendPage', result)


def test_what_a_round_earned_is_remembered(tmp_path):
    clock = Clock()
    rounds = coins.Rounds(tmp_path / 'rounds.jsonl', clock)
    done = play_round(rounds, clock)
    assert (done['before'], done['after'], done['cost'], done['seconds']) == (16796, 25194, 2300, 150 + coins.MENUS)
    clock.now += 3600  # something else in between
    assert play_round(rounds, clock)['seconds'] == 150 + coins.IDLE
    rounds.start('hatmickey')  # stopped in the middle
    rounds.cancel()
    assert rounds.save() is None
    with (tmp_path / 'rounds.jsonl').open('a') as file:
        file.write('{"tsum": "hatm')  # the PC was switched off
    earned = coins.results(tmp_path / 'rounds.jsonl')['hatmickey']
    assert earned == {'rounds': 2, 'before': 16796, 'after': 25194, 'seconds': 200,
                      'minute': round((25194 - 2300) / 200 * 60)}
    assert coins.results(tmp_path / 'none') == {}


def test_a_tsum_with_its_own_script_saves_up_too():
    """Elsa & Olaf start their skills themselves, and cleared what was saved for a chain of 40."""
    text = (ROOT / 'src/game/play.js').read_text(encoding='utf-8')
    round_ = text[text.index('Tsum.prototype.playRound'):text.index('Tsum.prototype.linkToExactly')]
    assert round_.index('var kept = saving()') < round_.index('if (!kept && tsum && tsum.look')


def test_a_huge_bonus_does_not_make_a_tsum_look_good(tmp_path):
    file = tmp_path / 'rounds.jsonl'
    file.write_text('\n'.join(json.dumps({'tsum': 'gaston', 'time': 0, 'seconds': 60, 'before': 1000, 'after': after,
                                          'cost': 0}) for after in (1100, 1300, 51000)))
    assert coins.results(file)['gaston']['minute'] == 1200  # 1.1 and 1.3 on average, without the x51
    with file.open('a') as more:
        for tsum, after in (('luke', None), ('rey', 1000)):  # result not seen, and played without +Coin
            more.write('\n' + json.dumps({'tsum': tsum, 'time': 0, 'seconds': 60, 'before': 1000, 'after': after, 'cost': 0}))
    earned = coins.results(file)
    assert earned['luke']['minute'] == 1200 and earned['rey']['minute'] == 1000


def test_the_tsums_page_shows_the_coins(tmp_path):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(['test', '-platform', 'offscreen'])
    from src.gui.TsumTab import TsumTab
    (tmp_path / 'rounds.jsonl').write_text(json.dumps({'tsum': 'lightyear', 'time': 0, 'seconds': 180, 'before': 9000,
                                                       'after': 12000, 'cost': 2300}))
    tab = TsumTab(tmp_path / 'tsums')
    texts = [tab.list.item(i).text() for i in range(tab.list.count())]
    assert 'Captain Lightyear\n3,233 coins / min' in texts
    tab.list.setCurrentRow(texts.index('Captain Lightyear\n3,233 coins / min'))
    assert '9,000 coins before the +Coin bonus' in tab.coins.text() and not tab.coins.isHidden()
    tab.list.setCurrentRow(texts.index('Gaston'))
    assert tab.coins.isHidden()
    assert app


@pytest.mark.parametrize('limit, page, rounds, message', [
    ({'Stop After Rounds': 3}, 'FriendPage', 3, 'Stopped after 3 rounds.'),
    ({'Stop After Rounds': 3}, 'FriendPage', 2, None),
    ({'Stop After Rounds': 3}, 'ScorePage', 3, None),
    ({'Stop After (min)': 0.0001}, 'StartPage', 0, 'Stopped after 0.0001 minutes.'),
    ({'Stop When Coins Fall Below': 7000000}, 'FriendPage', 0, 'Stopped: only 6,452,915 coins left.'),
    ({'Stop When Coins Fall Below': 6000000}, 'FriendPage', 0, None),
])
def test_the_task_stops_at_the_limits(monkeypatch, limit, page, rounds, message):
    task = SingleTasks.PlayTask.__new__(SingleTasks.PlayTask)
    settings_of = {'Restart Stuck Game After (min)': 0, **limit}
    monkeypatch.setattr(SingleTasks.PlayTask, 'setting', lambda self, _, name: settings_of.get(name))

    class OnePage:
        def __init__(self, *args, on_page, **kwargs):
            self.on_page = on_page

        def run(self, command):
            time.sleep(0.02)
            self.on_page(page, cv2.imread(str(SCREENS / 'ranking_jp.png')), rounds)

    monkeypatch.setattr('src.tasks.GameTask.Host', OnePage)
    values = {'jpVersion': True, 'autoPlayGame': True, 'tsumMonitorUrl': ''}
    if message:
        with pytest.raises(GameTask.Finished, match=re.escape(message)):
            task.run_script(None, values)
    else:
        task.run_script(None, values)
    task.run_script(None, {**values, 'autoPlayGame': False})  # hearts only: no limits


def test_bluestacks_is_found_by_its_port_and_window(tmp_path, monkeypatch):
    (tmp_path / 'bluestacks.conf').write_text('\n'.join(
        f'bst.instance.{name}.status.adb_port="5555"\nbst.instance.{name}.display_name="{title}"'
        for name, title in (('Pie64', 'BlueStacks App Player'), ('Tiramisu64', 'Android 13'))), 'utf-8')
    listener = SimpleNamespace(status='LISTEN', laddr=SimpleNamespace(port=5555), pid=7)
    monkeypatch.setattr(bluestacks, '_folder', lambda name: tmp_path)
    monkeypatch.setattr(bluestacks, '_titles', lambda pid: ['Android 13'])
    monkeypatch.setattr(bluestacks.psutil, 'net_connections', lambda kind: [listener])
    monkeypatch.setattr(bluestacks.psutil, 'Process', lambda pid: SimpleNamespace(name=lambda: 'HD-Player.exe'))
    for serial in ('127.0.0.1:5555', 'emulator-5554'):
        found = bluestacks.BlueStacks.find(serial)
        assert (found.instance, found.pid) == ('Tiramisu64', 7)
    assert bluestacks.BlueStacks.find('127.0.0.1:5565') is None
    assert bluestacks.BlueStacks.find('R58M12ABCDE') is None  # a phone
    monkeypatch.setattr(bluestacks.psutil, 'Process', lambda pid: SimpleNamespace(name=lambda: 'LdVBoxHeadless.exe'))
    assert bluestacks.BlueStacks.find('127.0.0.1:5555') is None


def test_bluestacks_is_restarted_only_when_it_uses_too_much(monkeypatch):
    done = []
    emulator = SimpleNamespace(memory=lambda: used, restart=lambda device, sleep: done.append('restart'))
    monkeypatch.setattr(GameTask.BlueStacks, 'find', lambda serial: emulator)
    monkeypatch.setattr(SingleTasks.PlayTask, 'setting', lambda self, _, name: 10)
    monkeypatch.setattr(SingleTasks.PlayTask, 'log_info', lambda self, message: None)
    monkeypatch.setattr(SingleTasks.PlayTask, 'open_game', lambda self, device, package: done.append('open'))
    device = SimpleNamespace(adb=SimpleNamespace(serial='x'), close=lambda: done.append('close'),
                             touch=SimpleNamespace(connect=lambda: done.append('touch')))
    task = SingleTasks.PlayTask.__new__(SingleTasks.PlayTask)
    for used in (None, 9.9):
        task.restart_emulator(device, 'game')
    assert done == []
    used = 10.1
    task.restart_emulator(device, 'game')
    assert done == ['close', 'restart', 'open', 'touch']


def test_bluestacks_is_restarted_if_the_game_stays_stuck(monkeypatch):
    done = []
    monkeypatch.setattr(GameTask.BlueStacks, 'find', lambda serial: found)
    monkeypatch.setattr(SingleTasks.PlayTask, 'restart_game', lambda self, device, package: done.append('game'))
    monkeypatch.setattr(SingleTasks.PlayTask, 'start_again', lambda self, emulator, device, package: done.append('all'))
    task, device = SingleTasks.PlayTask.__new__(SingleTasks.PlayTask), SimpleNamespace(adb=SimpleNamespace(serial='x'))
    for found, times in ((True, 1), (True, 2), (None, 2)):  # None: another emulator
        task.restart_stuck(device, 'game', times)
    assert done == ['game', 'all', 'game']


def test_the_skill_level_is_looked_up_once(tmp_path, monkeypatch):
    host = make_host(tmp_path)
    monkeypatch.setattr(coins, 'skill_level', lambda frame: 4)
    assert not host.read_level('gaston')  # plays the same at every level
    host._screen.page('FriendPage')
    assert host.read_level('lightyear') and host.tsums.level('lightyear') == 6  # open the page first
    host._screen.page('TsumsPage')
    host.read_level('lightyear')
    assert host.tsums.level('lightyear') == 4
    assert not host.read_level('lightyear')


def test_costumes_of_one_character_are_told_apart():
    pairs = cv2.imread(str(SCREENS / 'alike.png'))  # three pairs that look most alike of 272 Tsums
    for top in range(0, len(pairs), 115):
        one, other = pairs[top:top + 115, :150], pairs[top:top + 115, 150:]
        head = one[12:98, 15:135]
        assert cv2.matchTemplate(other, head, cv2.TM_CCOEFF_NORMED).max() > 0.88
        assert tsums.same(one, head) > 0.99 and not tsums.same(other, head)
        assert tsums.same(cv2.resize(cv2.resize(one, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA), (150, 115)), head)


@pytest.mark.parametrize('screen, place', [
    ('got_ticket_jp.png', (540, 1402)), ('ten_results_jp.png', (540, 1652)), ('store_premium_jp.png', (177, 1652)),
    ('confirm_ten_jp.png', (315, 1098)), ('out_of_coins_jp.png', (316, 1074)), ('home_rey_jp.png', None),
    ('gaston_full_jp.png', None)])
def test_way_out_of_any_page_never_buys(screen, place):
    ways = buttons.ways_out(cv2.imread(str(SCREENS / screen)))
    assert ways == ([place] if place else [])


def test_unknown_page_that_stays_gets_something_else_each_time():
    out, page = buttons.Exit(), cv2.imread(str(SCREENS / 'got_ticket_jp.png'))
    tries = [out.next(page) for _ in range(5)]
    assert tries[0] == tries[4] == (540, 1402) and tries[3] is None and len(set(tries)) == 4
    out.next(np.zeros_like(page))
    assert out.next(page) == tries[0]


def test_script_closes_an_event_page_it_has_never_seen(tmp_path):
    class Stop(Exception):
        pass

    device = FakeDevice('got_ticket_jp.png')
    button = device.image[1300:1505, 330:750].copy()
    device.image[:] = (60, 20, 90)
    device.image[1150:1355, 600:1020] = button  # とじる where no other page has it
    x, y = 810, 1252

    def check():
        if len(device.events) > 10:
            raise Stop()

    host = make_host(tmp_path, device, check=check)
    with pytest.raises(Stop):
        host.run('ts = new Tsum(true, false, Logs); ts.goFriendPage()')
    assert device.events[0][0] == 'down' and abs(device.events[0][1] - x) < 5 and abs(device.events[0][2] - y) < 5
    assert ('key', 'KEYCODE_BACK') in device.events  # it never goes away here, so other ways were tried too
    assert len(list((tmp_path / 'storage' / 'unknown').iterdir())) == 1


def test_rewards_of_all_missions_are_collected(tmp_path):
    screens = {name: cv2.imread(str(SCREENS / f'{name}.png'))
               for name in ('home_rey_jp', 'home_tab_jp', 'missions_jp', 'missions_today_jp', 'got_ticket_jp', 'confirm_ten_jp')}

    class Game(FakeDevice):
        """Home, its tab, the missions behind three buttons, and what is shown after collecting."""
        def __init__(self):
            super().__init__('home_rey_jp.png')
            self.page, self.waiting, self.opened, self.collected = 'home_rey_jp', {340: 1, 540: 1, 740: 0}, [], []

        def screenshot(self):
            image = screens[self.page].copy()
            if self.page == 'home_tab_jp':
                for x, left in self.waiting.items():
                    if left < 0:  # collected: no mark
                        image[1360:1405, x + 60:x + 110] = (140, 100, 60)
            return image

        def touch_down(self, x, y):
            super().touch_down(x, y)
            if self.page == 'home_rey_jp' and x < 80 and 930 < y < 1050:
                self.page = 'home_tab_jp'
            elif self.page == 'home_tab_jp' and x < 80 and 1070 < y < 1190:
                self.page = 'home_rey_jp'
            elif self.page == 'home_tab_jp' and 1370 < y < 1490:
                self.kind = min(self.waiting, key=lambda place: abs(place - x))
                self.opened.append(self.kind)
                self.page = 'missions_today_jp' if self.kind == 540 else 'missions_jp'
            elif self.page.startswith('missions'):
                if 1374 < y < 1467 and x > 562 and self.waiting[self.kind] > 0:
                    self.page = 'confirm_ten_jp'  # "Send all presents to the mailbox?" has the same buttons
                elif 1556 < y < 1749 and (x < 314 if self.kind == 540 else 341 < x < 739):
                    self.page = 'home_tab_jp'
            elif self.page == 'confirm_ten_jp' and 1052 < y < 1144:
                if 622 < x < 907:
                    self.waiting[self.kind] = -1
                    self.collected.append(self.kind)
                    self.page = 'got_ticket_jp'
                elif 173 < x < 458:
                    self.page = 'missions_jp'
            elif self.page == 'got_ticket_jp' and 1306 < y < 1499 and 341 < x < 739:
                self.page = 'missions_today_jp' if self.kind == 540 else 'missions_jp'

    game = Game()
    make_host(tmp_path, game).run('ts = new Tsum(true, false, Logs); ts.isStartupPhase = false; ts.taskCollectRewards()')
    assert game.opened == [340, 540, 740] and game.collected == [340, 540]
    assert game.page == 'home_rey_jp'


def test_skill_level_is_read_from_the_tsum_page():
    assert coins.skill_level(cv2.imread(str(SCREENS / 'tsum_page_jp.png'))) == 6
    assert coins.skill_level(cv2.imread(str(SCREENS / 'home_rey_jp.png'))) is None


@pytest.mark.parametrize('screen, over', [
    ('gaston_full_jp.png', False), ('Tsum_Gadget_jp.png', False), ('round_result_locked_jp.png', True)])
def test_pause_button_tells_when_a_round_is_over(tmp_path, screen, over):
    host = make_host(tmp_path, FakeDevice(screen))
    assert host.run('ts = new Tsum(true, false, Logs); playBetter(true); ts.confirmGameOver()') is over


def test_snow_queen_is_recognized_on_a_real_home_page(tmp_path):
    assert tsums.Tsums(tmp_path).recognize(cv2.imread(str(SCREENS / 'ranking_jp.png'))) == 'snowqueen'


def test_a_running_round_is_played_first(tmp_path):
    """Rewards, hearts and unlocking levels start on the home page: going there would end the round."""
    run = '''
        playBetter(true);
        var done = [], page = 'PAGE';
        ts = new Tsum(true, false, Logs);
        ts.isRunning = true;
        ts.requestTsumMonitor = function () {};
        Tsum.prototype.findPage = function () { return page; };
        Tsum.prototype.tap = function () { if (page === 'ClosePage') page = 'GamePlaying'; };
        Tsum.prototype.goGamePlayingPage = function () { page = 'GamePlaying'; };
        Tsum.prototype.playRound = function () { done.push('round with ' + this.skillType); page = 'ScorePage'; };
        Tsum.prototype.taskCollectRewards = function () { done.push('rewards'); };
        Tsum.prototype.taskAutoBuyBoxes = function () { done.push('boxes'); };
        Tsum.prototype.taskAutoUnlockLevel = function () { done.push('unlock'); };
        var tries = 0;
        TaskController.prototype.start = function () {
            for (var pass = 0; pass < 2; pass++) {
                for (var name in this.tasks) {
                    var task = this.tasks[name];
                    if (name !== 'taskPlayGameQuick') { delete this.tasks[name]; task.run.call(this); }
                }
            }
        };
        start(SETTINGS);
        JSON.stringify(done);
    '''
    screen = np.zeros((1920, 1080, 3), np.uint8)
    head = cv2.resize(cv2.imread(str(tsums.FOLDER / 'luke.png')), None, fx=.82, fy=.82, interpolation=cv2.INTER_AREA)
    screen[1600:1600 + head.shape[0], 115:115 + head.shape[1]] = head
    values = {s.key: s.default for s in settings.load()[1]}
    values.update(betterPlay=True, collectRewards=True, autoPlayGame=True, unlockLevelHoursWait=2,
                  receiveHeartsOneByOne=False, receiveAllHearts=False, sendHeartsAuto=False)
    for page, play, first in (('GamePlaying', True, True), ('GamePause', True, True), ('ClosePage', True, True), ('FriendPage', True, False),
                              ('GamePlaying', False, False)):
        host = make_host(tmp_path, SimpleNamespace(screenshot=lambda: screen, touch=None))
        done = json.loads(host.run(run.replace('PAGE', page).replace(
            'SETTINGS', json.dumps({**values, 'autoPlayGame': play}))))
        assert (done[0] == 'round with block_lukej_s') == first, (page, play, done)
        assert sum('round' in d for d in done) == first and {'rewards', 'boxes'} <= set(done)
    assert not (tmp_path / 'storage' / 'rounds.jsonl').exists()  # half a round says nothing about the coins


@pytest.mark.parametrize('name', ['gaston', 'lightyear', 'malleus', 'snowqueen'])
def test_the_own_tsum_is_recognized_on_the_skill_button(tmp_path, name):
    known = tsums.Tsums(tmp_path)
    screen = np.full((1920, 1080, 3), (200, 160, 20), np.uint8)
    assert known.in_round(screen) is None
    head = cv2.resize(known.pictures[name], None, fx=.82, fy=.82, interpolation=cv2.INTER_AREA)
    screen[1600:1600 + head.shape[0], 115:115 + head.shape[1]] = head
    assert known.in_round(screen) == name


@pytest.mark.parametrize('button', [False, True])
def test_the_results_of_a_round_are_never_answered_with_the_back_key(tmp_path, button):
    # The back key makes the game ask whether to quit, and the results wait behind that question.
    log = make_host(tmp_path, FakeDevice()).run(f'''
        var did = [], looks = 0, now = Date.now();
        Date.now = function () {{ return now; }};
        ts = new Tsum(true, false, Logs);
        ts.isRunning = true;
        ts.isStartupPhase = false;
        playBetter(true);
        keycode = function (key) {{ did.push(key); }};
        __exitButton = function () {{ return {json.dumps(json.dumps(dict(x=7, y=7)) if button else '')}; }};
        __wayOut = function () {{ return ''; }};
        ts.tap = function (place) {{ if (place.x === 7) did.push('button'); }};
        ts.sleep = function (ms) {{ now += ms; }};
        ts.isAppOn = function () {{ return true; }};
        ts.findPage = function () {{ return 'GamePlaying'; }};
        ts.findPageObject = function () {{ return ++looks > 200 ? {{name: 'GamePlaying'}} : null; }};
        ts.roundOver = now;
        looks = 100;  // 100 unknown screens, 25 seconds
        ts.goGamePlayingPage();
        var during = did.slice();
        looks = 180; did = [];
        ts.goGamePlayingPage();  // not after a round: the old way
        JSON.stringify([during, did]);''')
    during, after = json.loads(log)
    assert 'KEYCODE_BACK' not in during and ('button' in during) is button
    assert 'KEYCODE_BACK' in after


def test_the_next_round_starts_from_the_home_tab_after_the_results(tmp_path):
    taps = make_host(tmp_path, FakeDevice()).run('''
        var taps = [], pages = ['ScorePage', 'ProfilePage', 'GamePlaying'], at = 0;
        ts = new Tsum(true, false, Logs);
        ts.isRunning = true;
        ts.isStartupPhase = false;
        playBetter(true);
        ts.isAppOn = function () { return true; };
        ts.sleep = function () {};
        ts.tap = function (place) { taps.push([pages[at], place.x, place.y]); at++; };
        ts.findPage = function () { return pages[at]; };
        ts.findPageObject = function () { return {name: pages[at], back: {x: 1, y: 1}, next: {x: 2, y: 2}}; };
        ts.roundOver = Date.now();
        ts.goGamePlayingPage();
        JSON.stringify([taps, Page.FriendPage.next]);''')
    (score, home), play = json.loads(taps)
    assert score == ['ScorePage', 1, 1] and home == ['ProfilePage', play['x'], play['y']]


@pytest.mark.parametrize('at_home', [False, True])
def test_a_bingo_round_starts_without_the_waits_for_a_starting_game(tmp_path, at_home):
    done = json.loads(make_host(tmp_path, FakeDevice()).run('''
        var done, waited = 0, clock = sleep = function (ms) { waited += ms; };
        TaskController.prototype.loop = function () { done = [ts.isStartupPhase, waited]; };
        start({jpVersion: true, betterPlay: true, autoPlayGame: true, atHome: %s, skillType: 'no_skill'});
        waited = 0;
        ts.isRunning = true;
        ts.sleep(700);
        JSON.stringify(done.concat(waited, sleep === clock));''' % json.dumps(at_home)))
    assert done[0] is not at_home and (done[1] == 0) is at_home
    assert done[2:] == [700, True]  # after that they wait as usual


def test_a_bingo_round_goes_straight_from_home_once_the_own_tsum_is_known(tmp_path):
    taps, looks, play = json.loads(make_host(tmp_path, FakeDevice('home_rey_jp.png')).run('''
        var taps = [], looks = 0;
        for (var name in Page) if (Page[name].name === 'FriendPage') Page[name].name = 'ProfilePage';
        TaskController.prototype.loop = function () {};
        start({jpVersion: true, betterPlay: true, autoPlayGame: true, atHome: true, skillType: 'no_skill'});
        ts.isRunning = true;
        ts.isAppOn = function () { return true; };
        ts.sleep = function () {};
        ts.leave = function () {};
        __whichTsum = function () { return ++looks < 3 ? null : 'tsum1'; };  // the button still moves
        ts.playRound = function () {};
        ts.tap = function (place) { taps.push([place.x, place.y]); this.findPageObject = function () { return {name: 'GamePlaying'}; };
                                    this.findPage = function () { return 'GamePlaying'; }; };
        ts.taskPlayGameQuick();
        JSON.stringify([taps, looks, Page.FriendPage.next]);'''))
    assert looks == 3 and taps == [[play['x'], play['y']]]


@pytest.mark.parametrize('page, rounds, over', [('ProfilePage', 1, True), ('ProfilePage', 0, False), ('ScorePage', 1, False)])
def test_a_bingo_round_is_over_on_the_home_page(monkeypatch, page, rounds, over):
    task = SingleTasks.PlayTask.__new__(SingleTasks.PlayTask)
    monkeypatch.setattr(SingleTasks.PlayTask, 'setting', lambda self, _, name: 0)

    class OnePage:
        def __init__(self, *args, on_page, **kwargs):
            self.on_page = on_page

        def run(self, command):
            self.on_page(page, None, rounds)
            return 'went on'

    monkeypatch.setattr('src.tasks.GameTask.Host', OnePage)
    values = {'jpVersion': True, 'autoPlayGame': True, 'tsumMonitorUrl': ''}
    if over:
        with pytest.raises(GameTask.Played):
            task.run_script(None, values, rounds=1)
    else:
        assert task.run_script(None, values, rounds=1) == 'went on'


@pytest.mark.parametrize('started', [False, True])
def test_cinderella_links_everything_once_her_animation_is_over(tmp_path, started):
    # Two looks before the board goes dark, if her skill was full already; then 3 dark ones, 4 seconds to link, and dark again.
    lengths = make_host(tmp_path, FakeDevice()).run(f'''
        playBetter(true);
        ts = new Tsum(true, false, Logs);
        playBetter.use('cinderella');
        ts.isRunning = true;
        var now = 5000, looks = {2 if started else 0}, over = 0, linked = [], own = playBetter.tsums.cinderella;
        Date.now = function () {{ return now; }};
        ts.skillReady = function () {{ return false; }};
        ts.tap = ts.popGameBubbles = function () {{}};
        ts.sleep = function (ms) {{ now += ms; }};
        ts.linkAll = function (paths) {{ now += 240; paths.forEach(function (p) {{ linked.push(p.length); }}); }};
        ts.scanBoardQuick = function () {{
            now += 170;
            this.gameBubbles = [];
            looks++;
            var board = [], any = own.any.call(this), dark = looks > 2 && looks < 6 || over && now > over;
            if (looks === 6) over = now + 4000;
            for (var i = 0; i < 12; i++) board.push({{tsumIdx: '0', x: 5 * i, y: 5}});
            board.dark = !!dark;
            board.chains = dark ? [] : [board.slice(0, any || 3)];
            return board;
        }};
        own.roundStart.call(ts);
        own.skill.call(ts, {{}}, {'now' if started else 0});
        linked.join();
    ''')
    lengths = lengths.split(',')
    assert len(lengths) >= 8 and set(lengths) == {'12'}


def test_cinderella_pops_the_bubbles_before_her_next_skill(tmp_path):
    # They are in the way during the skill. While it fills, only bubbles that lie apart are popped together.
    device = FakeDevice()
    touched = make_host(tmp_path, device).run('''
        playBetter(true);
        ts = new Tsum(true, false, Logs);
        playBetter.use('cinderella');
        ts.isRunning = true;
        var now = 5000, looks = 0, done = [], own = playBetter.tsums.cinderella, full = false;
        Date.now = function () { return now; };
        sleep = function (ms) { now += ms; };
        tap = function (x, y) { done.push('bubble'); };
        ts.skillReady = function () { return full; };
        ts.tap = function (button) { if (looks > 30) done.push(button === Button.gameSkill1 ? 'skill' : 'other'); };
        ts.sleep = function (ms) { now += ms; };
        ts.linkAll = function () { now += 240; };
        ts.scanBoardQuick = function () {
            now += 170;
            looks++;
            var W = this.playResizeWidth, H = this.playResizeHeight, board = [], end = !this.anyUntil && looks > 6;
            if (end && looks < 30) looks = 30;
            board.dark = looks > 2 && looks < 6 || looks === 30 || looks > 33;
            this.gameBubbles = looks > 30 ? [{x: 0.5 * W, y: 0.9 * H}, {x: 0.6 * W, y: 0.9 * H}] : [];
            full = looks > 31;
            if (looks > 30) done.push('look');
            board.chains = [];
            return board;
        };
        own.roundStart.call(ts);
        own.skill.call(ts, {}, 0);
        done.join(' ');
    ''')
    assert touched.startswith('look bubble look bubble bubble skill')


def test_the_fever_bar_is_read():
    frame, found = np.zeros((1920, 1080, 3), np.uint8), []
    for strip in np.split(cv2.imread(str(Path(__file__).parent / 'screens' / 'fever.png')), 6):
        frame[1600:1700, 310:770] = strip
        found += [coins.fever(frame), coins.fever(cv2.resize(frame, (540, 960)))]
    assert found[:4] == [-1] * 4  # filling, and full: the fever is about to start
    assert 0.1 < min(found[4:6]) <= max(found[4:6]) < 0.4
    # A skill can put something bright behind the bar.
    assert found[6:8] == [-1, -1] and 0.4 < found[8] < 0.8 and 0 <= found[10] < 0.2


def test_the_skill_waits_for_the_end_of_a_fever(tmp_path):
    kept = make_host(tmp_path, FakeDevice()).run('''
        playBetter(true);
        var left = 0, seconds = 30;
        __secondsLeft = function () { return seconds; };
        __fever = function () { return left; };
        playBetter.aim([{fever: true}]);
        playBetter.goal();
        var found = [-1, 1, 0.5, 0.3, 0].map(function (value) { left = value; return playBetter.saving(); });
        seconds = 3;  // too late to wait
        found.concat(playBetter.saving()).join(' ');
    ''')
    assert kept == 'false false false true true false'


@pytest.mark.parametrize('left, popped', [(-1, 3), (0.9, 0), (0.2, 0)])
def test_bubbles_fill_the_bar_between_two_fevers(tmp_path, left, popped):
    assert make_host(tmp_path, FakeDevice()).run('''
        playBetter(true);
        ts = new Tsum(true, false, Logs);
        ts.isRunning = ts.clearBubbles = true;
        var popped = -1;
        __secondsLeft = function () { return 30; };
        __fever = function () { return LEFT; };
        ts.holdTsums = function () { return {x: 0, y: 0}; };
        ts.maybeAutoTapSkill = function () {};
        ts.popGameBubbles = function () { popped = this.gameBubbles.length; };
        playBetter.aim([{fever: true}]);
        playBetter.goal(ts);
        ts.gameBubbles = [{x: 1, y: 1}, {x: 2, y: 2}, {x: 3, y: 3}];
        ts.linkChains([[{x: 1, y: 1}, {x: 2, y: 1}, {x: 3, y: 1}]], []);
        popped;
    '''.replace('LEFT', str(left))) == popped


@pytest.mark.parametrize('goal, wanted', [({'exact': 256}, 256), ({'exact': 26, 'every': 100}, 26), ({'exact': 6, 'every': 10}, 6)])
def test_it_stops_at_a_certain_number_of_coins(tmp_path, goal, wanted):
    coins, chains = make_host(tmp_path, FakeDevice()).run('''
        playBetter(true);
        ts = new Tsum(true, false, Logs);
        ts.isRunning = true;
        playBetter.aim([Object.assign({every: 0}, GOAL)]);
        var now = 5000, coins = 0, links = 0, holding = 0, real = {3: 0, 4: 1, 5: 3, 6: 5, 7: 7, 8: 10};
        Date.now = function () { return now; };
        __coinsNow = function () { return coins; };
        __secondsLeft = function () { return 30; };
        ts.sleep = function (ms) { now += ms; };
        var held = 0;
        // Every third time the finger takes one along that is in between. Going back takes out that one and the last one.
        ts.holdTsums = function (path, begin) { holding = begin ? path.length + (++held % 3 ? 0 : 1) : holding - 2; return {x: 0, y: 0}; };
        __countChain = function (x, y, width, height, on) { return on ? Math.max(holding, 3) : 0; };
        tapUp = function () { now += 100; coins += real[holding] || 0; links++; };
        var chain = function (n) { return Array(n + 1).join('.').split('').map(function () { return {x: 1, y: 1}; }); };
        playBetter.goal(ts);
        for (var i = 0; i < 400; i++) ts.linkToExactly({chains: [chain(8), chain(5), chain(3)]});
        coins + ' ' + links;
    '''.replace('GOAL', json.dumps(goal))).split()
    assert int(coins) == wanted and int(chains) < 150


@pytest.mark.parametrize('wanted, skill, used', [(399, 250, 1), (399, 30, 5), (150, 20, 0)])
def test_an_exact_number_of_coins_ends_without_bubbles_and_skill(tmp_path, wanted, skill, used):
    """The game would pop them after the round and use the skill if it's full: more coins."""
    result = json.loads(make_host(tmp_path, FakeDevice()).run("""
        playBetter(true);
        ts = new Tsum(true, false, Logs);
        ts.isRunning = ts.clearBubbles = true;
        ts.maybeAutoTapSkill = function () { throw 'skill'; };
        playBetter.aim([{exact: WANTED, every: 0}]);
        var now = 5000, coins = 0, bubbles = 2, own = 0, used = 0, held = [];
        var real = {3: 0, 4: 1, 5: 3, 6: 5, 7: 7, 8: 10, 9: 13, 10: 16, 12: 26};
        Date.now = function () { return now; };
        __coinsNow = function () { return coins; };
        __secondsLeft = function () { return 30; };
        ts.sleep = function (ms) { now += ms; };
        ts.tap = function (at) { if (at === Button.gameSkill1) { coins += SKILL; own = 0; used++; } };
        ts.holdTsums = function (path) { held = path; return {x: 0, y: 0}; };
        tapUp = function () {
          now += 100;
          coins += real[held.length];
          if (held.length >= 7) bubbles++;
          if (held.own) own += held.length;
        };
        ts.popGameBubbles = function () { coins += 9 * this.gameBubbles.length; bubbles -= this.gameBubbles.length; };
        function chain(n, kind) {
          return Array(n + 1).join('.').split('').map(function () { return {x: kind === '1' ? 200 : 1, y: 1, tsumIdx: kind}; });
        }
        ts.holdTsums = function (path) { held = path; held.own = path[0][0] > 0.5; return {x: 0, y: 0}; };
        __countChain = function () { return held.length; };
        ts.skillFilled = function () { return Math.min(own / 14, 1); };
        playBetter.goal(ts);
        for (var i = 0; i < 600; i++) {
          now += 50;
          ts.gameBubbles = Array(bubbles + 1).join('.').split('').map(function () { return {x: 1, y: 1}; });
          ts.playExactly({chains: [chain(12, '2'), chain(9, '1'), chain(5, '2')], likely: '1'}, own >= 14);
        }
        JSON.stringify([coins, bubbles, own >= 14, used])""".replace('WANTED', str(wanted)).replace('SKILL;', f'{skill};')))
    assert result == [wanted, 0, False, used]


ROUND = """
    playBetter(true);
    ts = new Tsum(true, false, Logs);
    ts.isRunning = true;
    var now = 5000, page = 'GamePlaying', done = [];
    Date.now = function () { return now; };
    ts.sleep = function (ms) { now += ms; };
    ts.isOver = function () { return now > 60000; };
    ts.screenshot = function () { return 0; };
    ts.getColor = releaseImage = function () { return {r: 0, g: 0, b: 0}; };
    absColor = function () { return now <= 60000 ? 0 : 999; };  // the pause button
    ts.checkSkillReadiness = function () { return 'inactive'; };
    ts.findPage = function () { return page; };
    __secondsLeft = function () { return 30; };
    __newRound = __endRound = __dontCount = __tilt = function () {};
    ts.requestTsumMonitor = function () {};
    ts.goGamePlayingPage = function () { done.push('start'); page = 'GamePlaying'; };
"""


@pytest.mark.parametrize('aim, coins, wanted', [
    ({'exact': 256, 'every': 0}, 300, ['start', 'again', 'start', 'again', 'start', 'again', 'start', 'home']),
    ({'exact': 256, 'every': 0}, 256, ['start']), ({'exact': 26, 'every': 100}, 300, ['start'])])
def test_a_round_with_too_many_coins_is_left(tmp_path, aim, coins, wanted):
    done = json.loads(make_host(tmp_path, FakeDevice()).run(ROUND + """
        playBetter.aim([AIM]);
        __coinsNow = function () { return COINS; };
        ts.scanBoardQuick = function () { now += 50; return {chains: [], likely: '-1'}; };
        ts.tap = function (at) {
          if (at === Button.gamePause) page = 'GamePause';
          else if (page === 'GamePause') { done.push(at.x < 540 ? 'again' : 'home'); page = ''; }
        };
        playBetter.goal(ts);
        ts.taskPlayGameQuick();
        JSON.stringify(done)""".replace('AIM', json.dumps(aim)).replace('COINS', str(coins))))
    assert done == wanted


def test_the_own_ones_are_linked_again_when_the_button_shows_the_last_ones(tmp_path):
    """They take a moment to get there. Three chains in a row once filled the skill, for 230 coins too many."""
    lengths = make_host(tmp_path, FakeDevice()).run("""
        playBetter(true);
        ts = new Tsum(true, false, Logs);
        var now = 5000, own = Array(12).fill({tsumIdx: '1'});
        Date.now = function () { return now; };
        ts.skillFilled = function () { return 0.25; };
        ts.exact = {};
        [0, 600, 600, 2000].map(function (ms) {
          now += ms;
          return ts.safeOwn({chains: [own], likely: '1'}, []).map(function (c) { return c.length; }).join() || 0;
        }).join(' ')""")
    assert lengths == '6 0 0 6'


@pytest.mark.parametrize('coins, chains, linked', [
    (398, [3, 5, 4, 3], '4'), (397, [3, 5, 4, 4], '4 4'), (398, [3, 3, 3], '3'), (396, [6, 3, 4], '5'), (399, [4, 3], ''),
    (398, [-3], 'fan 3'), (398, [-3, 3], '3'), (398, [-5, 3], '4')])
def test_the_last_coins_come_without_threes(tmp_path, coins, chains, linked):
    """They give none, take time, can catch a fourth Tsum and bring own ones. -3: a chain of the own ones."""
    result = make_host(tmp_path, FakeDevice()).run("""
        playBetter(true);
        ts = new Tsum(true, false, Logs);
        playBetter.aim([{exact: 399, every: 0}]);
        var now = 5000, done = [];
        Date.now = function () { return now; };
        __coinsNow = function () { return COINS; };
        __secondsLeft = function () { return 30; };
        ts.sleep = function () {};
        ts.tap = function (at) { if (at === Button.gameRand) done.push('fan'); };
        ts.skillFilled = function () { return 0; };
        ts.linkCounted = function (path) { done.push(path.length); return path.length; };
        playBetter.goal(ts);
        ts.exact = {coins: COINS, time: 0, sum: 0};
        var board = {chains: CHAINS.map(function (n) { return Array(Math.abs(n)).fill({x: 1, y: 1, tsumIdx: n < 0 ? '1' : '2'}); }), likely: '1'};
        ts.linkToExactly(board);
        if (done[0] === 'fan') ts.linkToExactly(board);  // it didn't help
        done.join(' ')""".replace('COINS', str(coins)).replace('CHAINS', json.dumps(chains)))
    assert result == linked


def test_the_own_ones_are_free_if_the_skill_only_changes_tsums(tmp_path):
    """Storm Trooper's gives no coins, but after the round the game would use it and link them all."""
    result = make_host(tmp_path, FakeDevice()).run("""
        playBetter(true);
        ts = new Tsum(true, false, Logs);
        var left = 30, own = Array(12).fill({tsumIdx: '1'}), other = Array(5).fill({tsumIdx: '2'});
        __secondsLeft = function () { return left; };
        __coinsNow = function () { return 240; };
        ts.skillFilled = function () { return 0.9; };
        [[true, 30], [true, 5], [false, 30]].map(function (now) {
          playBetter.aim([{exact: 256, every: 0, changes: now[0]}]);
          playBetter.goal(ts);
          ts.exact = {skill: now[0] ? 0 : 200};
          left = now[1];
          return ts.safeOwn({chains: [own, other], likely: '1'}, [other]).length;
        }).join(' ')""")
    assert result == '1 0 0'


@pytest.mark.parametrize('bubbles, changes, gave', [([1, 1], True, 0), ([1, 3], True, 30), ([0, 0], True, 0), ([0, 0], False, 150)])
def test_a_bubble_from_before_the_skill_is_not_its_gain(tmp_path, bubbles, changes, gave):
    """Storm Trooper's skill gives nothing, but it was taken for 15 coins. Flower's flowers wait for a tap: it seemed to
    give nothing, and was used with 28 coins to go."""
    assert make_host(tmp_path, FakeDevice()).run("""
        playBetter(true);
        ts = new Tsum(true, false, Logs);
        playBetter.aim([{exact: 256, every: 0, changes: CHANGES}]);
        var now = 5000, bubbles = BUBBLES;
        Date.now = function () { return now; };
        __coinsNow = function () { return 22; };
        __secondsLeft = function () { return 50; };
        ts.sleep = function (ms) { now += ms; };
        ts.tap = ts.linkChains = function () {};
        playBetter.goal(ts);
        for (var i = 0; i < 200 && !(ts.exact && ts.exact.skill !== undefined); i++) {
          ts.gameBubbles = Array(bubbles[ts.exact && ts.exact.fired ? 1 : 0]).fill({x: 1, y: 1});
          ts.playExactly({chains: [], likely: '1'}, true);
        }
        ts.exact.skill""".replace('BUBBLES', json.dumps(bubbles)).replace('CHANGES', json.dumps(changes))) == gave


@pytest.mark.parametrize('misses, gone', [(0, 3), (1, 3), (9, 1)])
def test_going_back_in_a_chain_is_checked_on_the_screen(tmp_path, misses, gone):
    """The game took back one of several, the app went on from the wrong Tsum, and nothing more was linked."""
    assert make_host(tmp_path, FakeDevice()).run("""
        ts = new Tsum(true, false, Logs);
        var linked = 11, misses = MISSES;
        ts.sleep = function () {};
        __countChain = function () { return linked; };
        ts.holdTsums = function (path) {
          if (linked === 10 && misses-- > 0) return;
          if (path[0][0] === linked) linked--;
        };
        ts.goBack([[11, 0], [10, 0], [9, 0], [8, 0]])""".replace('MISSES', str(misses))) == gone


def test_a_tsum_that_was_taken_along_is_where_the_finger_passed_it():
    """It was put at the start of the chain, so going back went to the wrong neighbour and took out nothing."""
    from src.game.board import taken_along
    points = np.array([(0, 0), (60, 0), (120, 0), (180, 0), (240, 0), (150, 12), (285, 0)], float)
    assert taken_along(points, [0, 1, 2, 3, 4], [5]) == [0, 1, 2, 5, 3, 4]
    assert taken_along(points, [0, 1, 2, 3, 4], [6]) == [0, 1, 2, 3, 4, 6]
    assert taken_along(points, [0, 1], []) == [0, 1] and taken_along(points, [], [5]) == [5]


def test_coins_of_a_chain_are_counted_while_the_board_flashes():
    """In the last 5 seconds the board flashes blue. The app saw 9 of 21, and believed that going back had failed."""
    image = cv2.resize(cv2.imread(str(SCREENS / 'held_in_flash.jpg')), (400, 400), interpolation=cv2.INTER_AREA)
    assert len(new_coins(image, [])) + 3 == 21


def test_a_round_with_a_plus_tsum_is_recognized(tmp_path):
    """It has a second counter and another button with a fan. The app took it for an unknown page and didn't play."""
    from src.game import coins
    screen = cv2.resize(cv2.imread(str(SCREENS / 'plus_tsum.jpg')), (1080, 1920))
    assert coins.during(screen) == 0 and coins.seconds_left(screen) == 65
    device = FakeDevice()
    device.screenshot = lambda *args, **kwargs: screen.copy()
    assert make_host(tmp_path, device).run("""
        ts = new Tsum(true, false, Logs);
        ts.isRunning = true;
        ts.findPage(1, 200)""") == 'GamePlaying'


@pytest.mark.parametrize('coins, skill, changes, filled, linked', [
    (20, 100, False, 0.9, '6 3'),  # room for one more: fill it, without coins from others
    (20, 100, True, 0.9, '6 8'),  # it gives none
    (180, 200, False, 0.1, '8 6'),  # no more room for it, but far from full
    (180, 200, False, 0.6, '6')])  # no bubble any more
def test_a_skill_is_not_full_once_more_when_there_is_no_room_for_it(tmp_path, coins, skill, changes, filled, linked):
    """Nick's gives 100 coins. It was full again with 56 to go, as bubbles clear own ones too."""
    assert make_host(tmp_path, FakeDevice()).run("""
        playBetter(true);
        ts = new Tsum(true, false, Logs);
        playBetter.aim([{exact: 350, every: 0, changes: CHANGES}]);
        playBetter.goal(ts);
        var done = [], now = 9000;
        Date.now = function () { return now; };
        __coinsNow = function () { return COINS; };
        __secondsLeft = function () { return 40; };
        ts.sleep = ts.tap = function () {};
        ts.gameBubbles = [];
        ts.skillFilled = function () { return FILLED; };
        ts.linkChains = function (chains) { done = chains.map(function (c) { return c.length; }); };
        ts.exact = {seen: 0, skill: SKILL};
        var chain = function (n, kind) { return Array(n).fill({x: 1, y: 1, tsumIdx: kind}); };
        ts.playExactly({chains: [chain(6, '1'), chain(8, '2')], likely: '1'}, false);
        done.join(' ')""".replace('CHANGES', json.dumps(changes)).replace('COINS', str(coins)).replace('SKILL', str(skill))
                      .replace('FILLED', str(filled))) == linked


def test_a_round_without_coins_is_started_again(tmp_path):
    """The board was full of own Tsums, which would have filled the skill: 20 seconds with nothing but threes."""
    assert make_host(tmp_path, FakeDevice()).run("""
        playBetter(true);
        ts = new Tsum(true, false, Logs);
        playBetter.aim([{exact: 230, every: 0}]);
        playBetter.goal(ts);
        var now = 9000, chain = Array(3).fill({x: 1, y: 1, tsumIdx: '2'}), lost = [], coins = 100;
        Date.now = function () { return now; };
        __coinsNow = function () { return coins; };
        __secondsLeft = function () { return 40; };
        ts.sleep = ts.tap = ts.linkChains = function () {};
        ts.gameBubbles = [];
        ts.skillFilled = function () { return 0.6; };
        function play(seconds, skill) {
          ts.exact = {seen: 0, skill: skill};
          for (var i = 0; i < seconds; i++, now += 1000) ts.playExactly({chains: [chain], likely: '1'}, false);
          lost.push(!!ts.exact.lost);
        }
        play(10, 150);
        play(15, 150);
        play(15, 100);  // still filling the skill
        lost.join()""") == 'false,true,false'


def test_goofy_and_the_bear_are_two_tsums():
    """Both have a white face. The app linked them with each other for 25 seconds, and the game took none of it."""
    from src.game.board import SIZE, Board
    image = cv2.resize(cv2.imread(str(SCREENS / 'goofy_and_bear.jpg')), (SIZE, SIZE), interpolation=cv2.INTER_AREA)
    board = Board(5)
    points, kinds = board.read(image)
    kind = lambda x, y: kinds[np.hypot(*(points - np.array([x, y]) * SIZE / 1080).T).argmin()]
    goofys = {kind(*at) for at in ((630, 310), (575, 700), (1000, 180))}
    bears = {kind(*at) for at in ((75, 440), (75, 580), (1010, 330), (980, 510))}
    assert len(goofys) == len(bears) == 1 and goofys != bears
    assert points[:, 1].max() < 372  # nothing on the blue edge below


def test_chains_that_the_game_does_not_take_are_given_up(tmp_path):
    assert make_host(tmp_path, FakeDevice()).run("""
        playBetter(true);
        ts = new Tsum(true, false, Logs);
        var now = 5000, at = function (x) { return {x: x, y: 50, tsumIdx: '1'}; };
        Date.now = function () { return now; };
        var chain = [20, 40, 60, 80, 100, 120].map(at), other = [20, 40, 60].map(function (x) { return {x: x, y: 150}; });
        function look(paths) { now += 400; return ts.withoutFailed(paths).map(function (p) { return p.length; }).join(); }
        var looks = [look([chain.slice(0, 3)]), look([chain.slice(0, 3).reverse()]), look([chain.slice(0, 3)]),
          look([chain, other])];  // only what comes after it
        now += 9000;
        looks.push(look([chain]));  // the Tsums have moved since then
        chain.saved = true;
        looks.push(look([chain]), look([chain]), look([chain]));
        looks.join(' ')""") == '3 3  4,3 6 6 6 6'


def test_missed_tsums_are_found_for_a_long_chain():
    """The app saw 24 of 27 Svens, and those next to a gap couldn't be linked with each other."""
    from src.game.board import SIZE, Board, plan_chains
    image = cv2.resize(cv2.imread(str(SCREENS / 'svens.jpg')), (SIZE, SIZE), interpolation=cv2.INTER_AREA)
    chains = []
    for thorough in (False, True):
        points, kinds = Board(5).read(image, all_of_them=thorough)
        sven = np.bincount(kinds).argmax()
        chains.append(((kinds == sven).sum(), len(plan_chains(points, kinds, 90, save=20, most=36)[0])))
    assert chains[1][0] == 27 and chains[1][1] > chains[0][1] >= 20
    near = np.hypot(*(points[:, None] - points[None]).transpose(2, 0, 1)) + 99 * np.eye(len(points))
    assert near.min() > 30  # none twice


def test_a_giant_tsum_counts_as_five():
    """25 Olafs were enough for a chain of 32, as two of them were giants. The app waited for 32 normal ones."""
    from src.game.board import SIZE, Board, length, plan_chains, sizes
    image = cv2.resize(cv2.imread(str(SCREENS / 'giant_tsums.jpg')), (SIZE, SIZE), interpolation=cv2.INTER_AREA)
    board = Board(5)
    points, kinds = board.read(image)
    assert sorted((round(x, -1), round(y, -1)) for x, y in board.giants) == [(290, 210)]  # the other one is cut off
    size = sizes(points, board.giants)
    olaf = kinds[size > 1][0]
    assert (kinds[size > 1] == olaf).all() and (kinds == olaf).sum() == 24
    chain = plan_chains(points, kinds, 90, save=20, most=36, size=size)[0]
    assert set(kinds[chain]) == {olaf} and length(chain, size) >= 20 and length(chain, size) == len(chain) + 4
    for name in 'saved_chain_blue_before', 'saved_chain_28_before', 'ice_white', 'snow_whites_before':
        board = Board(5)
        board.read(cv2.resize(cv2.imread(str(SCREENS / f'{name}.jpg')), (SIZE, SIZE), interpolation=cv2.INTER_AREA))
        assert not len(board.giants), name


def test_a_long_chain_gets_out_of_a_dead_end():
    """Genie's chain ended at 26 of 33: the way on was many links back."""
    from src.game.board import way_around
    # 0-1-2-3-4-5 is linked and 5 leads nowhere. From 2 it goes on to 6, 7, 8, 9, 10.
    near = [{1}, {0, 2}, {1, 3, 6}, {2, 4}, {3, 5}, {4}, {2, 7}, {6, 8}, {7, 9}, {8, 10}, {9}]
    back, more = way_around(near, 6, {6, 7, 8, 9, 10}, 8)
    assert back == [4, 3, 2] and more == [6, 7, 8, 9, 10]
    assert way_around(near[:6], 6, set(), 8) is None  # nothing better


def test_the_pause_menu_is_recognised(tmp_path):
    host = make_host(tmp_path, FakeDevice('pause_jp.jpg'))
    assert host.run('ts = new Tsum(true, false, Logs); ts.findPage(1, 0)') in ('GamePause', 'ClosePage')


def test_a_skill_that_waits_for_a_tap_gets_one(tmp_path):
    """Sorcerer Mickey's did, and the app waited for its end."""
    first = make_host(tmp_path, FakeDevice()).run(ROUND + """
        ts.scanBoardQuick = function () { now += 50; return {dark: page === 'GamePlaying' && !done.length, chains: []}; };
        ts.tap = function (at) { done.push(now); };
        ts.linkChains = ts.lookAhead = function () {};
        try { ts.playRound(); } catch (e) {}
        String(done[0])""")
    assert 10000 < int(first) < 11000


@pytest.mark.parametrize('button, planned', [('yellow', True), ('blue', False)])
def test_a_dark_page_after_the_round_is_no_frozen_board(tmp_path, monkeypatch, button, planned):
    # It took the dark page of the events for the start of the next skill, again and again.
    host = make_host(tmp_path, FakeDevice())
    monkeypatch.setattr('src.game.host.buttons.pause', lambda frame: button)
    monkeypatch.setattr('src.game.host.find_circles', lambda image: GRID)
    host.new_round(5)
    host._frame, host._frame_until = np.zeros((1920, 1080, 3), np.uint8), time.monotonic() + 9
    chains = json.loads(host.plan_frozen(0, 465, 1080, 1080, 12, 400))
    assert [len(chain) for chain in chains or []] == ([12, 12] if planned else [])


@pytest.mark.parametrize('skills', [0, 3])
def test_cinderella_goes_on_with_the_next_skill_only_during_the_round(tmp_path, skills):
    count = make_host(tmp_path, FakeDevice()).run(f'''
        playBetter(true);
        ts = new Tsum(true, false, Logs);
        playBetter.use('cinderella');
        ts.isRunning = true;
        var now = 5000, over = 0, frozen = 0, own = playBetter.tsums.cinderella;
        Date.now = function () {{ return now; }};
        sleep = function (ms) {{ now += ms; }};
        tap = function () {{}};
        __planFrozen = function () {{ return frozen++ < {skills} ? '[[[0.1,0.9],[0.2,0.9],[0.3,0.9]]]' : 'null'; }};
        __tilt = function () {{}};
        ts.skillReady = function () {{ return false; }};
        ts.tap = function () {{}};
        ts.sleep = function (ms) {{ now += Math.max(ms, 1); }};
        ts.linkAll = function () {{ now += 240; }};
        ts.scanBoardQuick = function () {{
            now += 170;
            this.gameBubbles = [];
            var board = [];
            board.chains = [];
            board.dark = false;
            board.still = !!this.mashed;
            return board;
        }};
        own.roundStart.call(ts);
        own.skill.call(ts, {{}}, now);
        frozen + ' ' + (now < 200000);
    ''')
    assert count == f'{skills + 1} true'


GRID = np.array([[40 + 53 * column, 60 + 55 * row] for row in range(6) for column in range(7)], float)


def test_during_a_skill_that_links_all_tsums_the_lowest_are_linked():
    # New Tsums fall in from above, only the lowest ones lie still.
    chains = plan_any(GRID, 90, 12)
    assert [len(chain) for chain in chains] == [12, 12] and len(set(sum(chains, []))) == 24
    assert GRID[sum(chains, []), 1].min() >= 60 + 55 * 2  # none of the two rows at the top
    assert GRID[chains[0], 1].mean() < GRID[chains[1], 1].mean()  # the upper one first, the lower stays in place
    for chain in chains:
        assert np.hypot(*np.diff(GRID[chain], axis=0).T).max() < 90


def test_a_tsum_that_was_just_linked_is_not_linked_again_while_it_disappears(tmp_path):
    host, nobody = make_host(tmp_path, FakeDevice()), np.zeros(len(GRID), bool)
    first = sum(host._chains_of_all(GRID, 90, 12, nobody), [])
    again = sum(host._chains_of_all(GRID, 90, 12, nobody), [])
    assert len(first) == 24 and len(again) >= 8 and not set(first) & set(again)


def test_no_short_chain_right_after_a_long_one(tmp_path):
    # It leaves no time bubble, and makes the Tsums above it fall.
    host, nobody = make_host(tmp_path, FakeDevice()), np.zeros(5, bool)
    few = GRID[-5:]
    host._linked = time.monotonic()
    assert host._chains_of_all(few, 90, 12, nobody) == []
    host._linked -= 5
    assert [len(chain) for chain in host._chains_of_all(few, 90, 12, nobody)] == [5]


def test_the_next_picture_can_be_taken_while_the_finger_still_moves(monkeypatch):
    device, taken = Device(SimpleNamespace()), []
    monkeypatch.setattr(device, '_look', lambda: taken.append(time.monotonic()) or len(taken))
    device.look_soon(0.05)
    assert not taken  # it doesn't hold up the finger
    assert device.screenshot() == 1 and len(taken) == 1  # waits for the early one instead of taking another
    assert device.screenshot() == 2
    device.look_soon(0)
    time.sleep(0.05)
    now = time.monotonic()
    monkeypatch.setattr('src.game.device.time.monotonic', lambda: now + 5)
    assert device.screenshot() == 4  # too old by now


def test_one_kind_is_saved_for_a_long_chain():
    """A row of 12 of one kind, a row of 5 and a row of 4 below."""
    points = np.array([(30 * i, y) for y, n in ((100, 12), (200, 5), (300, 4)) for i in range(n)], float)
    kinds = np.repeat([0, 1, 2], (12, 5, 4))
    chosen = lambda **more: [set(kinds[c]) for c in plan_chains(points, kinds, 40, **more)]
    assert chosen(save=18) == [{1}, {2}]  # not yet: only the others
    assert chosen(save=11) == [{0}] and len(plan_chains(points, kinds, 40, save=11, most=12)[0]) == 12
    assert chosen(save=3, mine=2, save_mine=True) == [{2}]
    assert (with_saved(np.repeat([0, 1, 2], (8, 26, 5)), 0) == 0).sum() == 34 and (with_saved(np.repeat([0, 1], (20, 9)), 0) == 0).sum() == 20
    assert len(plan_chains(points, kinds, 40, save=9, most=10)[0]) == 10  # a longer one makes another bubble
    assert chosen(save=18, mine=0) == [{0}, {2}] or chosen(save=18, mine=0) == [{2}, {0}]  # the own ones fill the skill
    assert plan_chains(points[:0], kinds[:0], 40, save=18) == []


def test_a_long_chain_has_a_clear_way():
    """The finger also links what it passes: 26 instead of 32, a whole group could not be reached any more."""
    points = np.array([(100, 100), (140, 108), (180, 100), (140, 160)], float)
    kinds = np.zeros(4, int)
    chain = plan_chains(points, kinds, 90, save=3, most=4)[0]
    steps = {frozenset(pair) for pair in zip(chain, chain[1:])}
    assert len(chain) == 4 and frozenset((0, 2)) not in steps
    # From 0 along a row and back: whatever comes first, it finds the way through all of them.
    points = np.array([(50 * x, 50 * y) for y in range(4) for x in range(7)], float)
    near = in_sight(points, neighbours(points, 60))
    path = longer_chain(near, [0, 7, 8, 1], set(range(28)), seconds=1)
    assert path[0] == 0 and sorted(path) == list(range(28)) and all(b in near[a] for a, b in zip(path, path[1:]))


def test_chains_for_a_mission_are_counted(tmp_path):
    """What is missing is added while the finger is held. The skill waits until the chain is linked, or for too long."""
    host = make_host(tmp_path)
    lengths, linked, asked = [5, 5, 18, 18], [9, 17], []
    host.plan_chains = lambda *args: asked.append(args[10:13]) or json.dumps(
        {'dark': False, 'red': False, 'still': True, 'mine': 0, 'tsums': [[.1 + .03 * i, .5, 1] for i in range(20)],
         'chains': [list(range(lengths[len(asked) - 1]))]})
    host.check_chain = lambda *args: json.dumps(
        {'linked': linked.pop(0), 'back': [], 'path': [[.5, .5]] * 9, 'red': False, 'bubbles': []})
    host.find_bubbles = lambda *args: '[]'
    host.seconds_left = lambda: 40
    first, waited, long, after = json.loads(host.run("""
        ts = new Tsum(true, false, Logs);
        start = function () {};
        var skill = 0, held = [], now = 100000;
        Date.now = function () { return now; };
        ts.tap = function (button) { if (button === Button.gameSkill1) skill++; };
        ts.holdTsums = function (path, begin) { held.push(path.length); return {x: 1, y: 1}; };
        ts.sleep = function () {};
        ts.skillType = 'burst'; ts.skillAutoTap = true; ts.skillAutoTapInterval = 0;
        playBetter(true);
        playBetter.aim([{least: 17, most: 18, times: 1, hold: 12000}, {short: 4}]);
        now += 2000;
        function look(later) {
          skill = 0; held = []; now += later;
          var board = ts.scanBoardQuick();
          ts.linkChains(board.chains, board);
          return [skill > 0, held];
        }
        JSON.stringify([look(0), look(13000), look(3000), look(100)])"""))
    assert first == [False, [5]]  # another chain, the skill would clear the saved ones
    assert waited == [True, [5]]  # long enough
    assert long == [True, [18, 9]]  # 9 of 18 are linked, then the 9 that are missing
    assert after[1] == [18]  # that was the one, this is as usual
    assert asked == [(17, 18, 0)] * 3 + [(0, 0, 4)]


def test_a_very_long_chain_is_not_lost_at_the_end_of_the_round(tmp_path):
    """28 of 30 were saved, and the skill cleared them 5 seconds before the end."""
    host = make_host(tmp_path)
    host.new_round(5)
    goals, mixed = json.loads(host.run("""
        var seconds = 40, tilts = [], taps = 0;
        __secondsLeft = function () { return seconds; };
        __tilt = function (way) { tilts.push(way); return true; };
        playBetter(true);
        playBetter.aim([{least: 28, want: 30, most: 32, times: 2, hold: 90000}]);
        var goals = [playBetter.goal()], ts = {tap: function () { taps++; }, sleep: function () {}};
        seconds = 15;
        goals.push(playBetter.goal());
        seconds = 7;
        goals.push(Object.assign({}, playBetter.goal()));
        playBetter.goal().last.over = true;  // linked
        goals.push(playBetter.goal());
        delete goals[2].last;
        [0, 1, 2, 3].forEach(function (turn) { playBetter.mix.call(ts, turn); });
        JSON.stringify([goals, [taps, tilts]])"""))
    assert goals[0]['least'] == 32 and goals[0]['want'] == 30 and goals[1]['least'] == 28 and goals[3] == {}
    assert goals[2] == {'least': 12, 'want': 30, 'most': 32, 'hold': 90000}
    assert mixed == [4, ['left', 'down', 'right', 'down']]  # the fan alone leaves the lowest ones where they are


def test_a_saved_chain_is_linked_when_it_stands_still(tmp_path):
    """Exactly that many: the Tsums that still fall would cut it."""
    host = make_host(tmp_path)
    row = np.array([(30 * i + 20, 200) for i in range(12)], float)
    moves = [40, 20, 0, 0, 0]
    looks = []
    host._board = type('Falling', (), {'dark': False, 'red': False, 'pale': False, 'giants': np.zeros((0, 2)), 'which': lambda self, icon, sure=True: -1})()
    host._board.read = lambda image, **more: looks.append(1) or (row - [0, moves[min(len(looks), 5) - 1]], np.zeros(12, int))
    host.frame = lambda: np.zeros((1920, 1080, 3), np.uint8)
    read = json.loads(host.plan_chains(0, 465, 1080, 1080, save=9, save_most=11))
    assert len(looks) == 4 and len(read['chains'][0]) == 11
    assert len(host._path) == 11 and len(host._own) == 12  # what check_chain goes on with
    assert read['tsums'][0][1] == 0.5  # where they are now
    looks.clear()
    host.plan_chains(0, 465, 1080, 1080)
    assert len(looks) == 1


def test_skipped_tsums_are_not_counted(tmp_path):
    """The finger went over 30 and more, the game says 28: it skipped some. They had counted as linked."""
    before, held = (cv2.resize(cv2.imread(str(SCREENS / f'saved_chain_28{name}.jpg')), (400, 400), interpolation=cv2.INTER_AREA)
                    for name in ('_before', ''))
    points = np.array(find_circles(before))
    assert with_coin(held, points).sum() == 25 and not with_coin(before, points).any()  # and the first three
    host = make_host(tmp_path)
    host.frame = lambda: cv2.copyMakeBorder(cv2.resize(held, (1080, 1080)), 465, 375, 0, 0, cv2.BORDER_CONSTANT)
    host._free = lambda image, done, before: before
    at = lambda *places: [int(np.hypot(*(points - [x / 1.8, y / 1.8]).T).argmin()) for x, y in places]
    chain = at((48, 73), (59, 217), (131, 235), (229, 271), (232, 343), (329, 280), (412, 333), (514, 315), (603, 276), (654, 343),
               (664, 459), (621, 541), (564, 631), (534, 491), (585, 426), (469, 398), (451, 487), (333, 513), (322, 387),
               (250, 441), (271, 560), (329, 657), (228, 657), (190, 549), (131, 635), (73, 523), (138, 480), (45, 419))
    skipped = at((379, 588), (55, 599))
    host._exact = True
    host._own, host._path, host._failed = points, chain[:21] + skipped[:1] + chain[21:25] + skipped[1:] + chain[25:], []
    assert json.loads(host.check_chain(0, 465, 1080, 1080))['linked'] == 28
    assert len(new_coins(held, new_coins(before))) == 25 and len(new_coins(before, new_coins(before))) <= 1
    part = chain[:21] + skipped + chain[21:]
    host._own, host._path, host._failed = points[part], list(range(23)), []
    host._own, host._kept = host._own[:23], 0  # as if the finger had just passed the first one that was skipped
    check = json.loads(host.check_chain(0, 465, 1080, 1080, 22))
    assert check['linked'] == 21 and check['path']  # it's still near: now it's linked


def test_ice_is_left_alone():
    """Elsa's ice counts as one chain when it's tapped. A chain that touches it would break it too early."""
    image = cv2.resize(cv2.imread(str(SCREENS / 'ice.jpg')), (400, 400), interpolation=cv2.INTER_AREA)
    points = np.array(find_circles(image))
    frozen = in_ice(image, points)
    at = lambda x, y: int(np.hypot(*(points - [x / 1.6, y / 1.6]).T).argmin())
    assert all(frozen[at(*place)] for place in ((52, 385), (78, 472), (171, 360), (417, 446), (526, 478), (334, 580)))
    assert not any(frozen[at(*place)] for place in ((152, 88), (225, 289), (382, 260), (475, 312), (299, 510), (414, 561), (603, 107)))
    image = cv2.resize(cv2.imread(str(SCREENS / 'ice_white.jpg')), (400, 400), interpolation=cv2.INTER_AREA)
    points = np.array(find_circles(image))
    frozen = in_ice(image, points)
    assert not frozen[points[:, 1] < 170].any() and frozen[points[:, 1] > 200].mean() > 0.8  # white Tsums above it
    points = np.array([(40, 100), (90, 100), (140, 100), (190, 100), (280, 100), (330, 100), (235, 105), (235, 150), (380, 380)], float)
    frozen = np.array([False] * 6 + [True] * 3)
    chains, ice = around_ice(points, frozen, np.zeros(9, int), 90, lambda free, kinds: [list(range(len(free)))])
    assert chains == [[0, 1, 2, 3]] and ice['count'] == 2 and 100 < ice['y'] * 400 < 155
    assert around_ice(points[:6], frozen[:6], np.zeros(6, int), 90, lambda *a: [[0, 1, 2]]) == ([[0, 1, 2]], None)


def test_elsa_collects_ice_for_a_long_chain(tmp_path):
    host = make_host(tmp_path, FakeDevice())
    result = json.loads(host.run("""
        playBetter(true);
        playBetter.use('elsa');
        ts = new Tsum(true, false, Logs);
        var left = 40, ice = null, taps = 0, log = function () {};
        __secondsLeft = function () { return left; };
        __findBubbles = function () { return '[]'; };
        __planChains = function () { return JSON.stringify({tsums: [], chains: [], ice: ice}); };
        ts.isRunning = true;
        ts.sleep = function () {};
        ts.tap = function () { taps++; };
        function look(count, seconds) {
          ice = count && {count: count, x: 0.5, y: 0.5};
          left = seconds;
          taps = 0;
          playBetter.tsums.elsa.look.call(ts, ts.scanBoardQuick());
          return taps;
        }
        var usual = [look(0, 40), look(20, 40)];
        playBetter.aim([{least: 37, want: 40, most: 42, times: 2, hold: 90000}]);
        JSON.stringify([usual, [look(0, 40), look(20, 40), look(41, 40)], [look(20, 20), look(20, 4)]])"""))
    assert result == [[0, 1], [0, 0, 1], [0, 1]]  # near the end better 20 than none


def test_eeyore_saves_his_own_and_uses_the_skill_last(tmp_path):
    host = make_host(tmp_path, FakeDevice())
    result = json.loads(host.run("""
        playBetter(true);
        playBetter.use('eeyore');
        ts = new Tsum(true, false, Logs);
        var own = 10, taps = 0, asked = [], log = function () {};
        __secondsLeft = function () { return 40; };
        __findBubbles = function () { return '[]'; };
        __planChains = function () {
          asked.push([arguments[10], arguments[14]]);
          var tsums = [];
          for (var i = 0; i < 40; i++) tsums.push([0.5, 0.5, i < own ? 1 : 2]);
          return JSON.stringify({tsums: tsums, chains: [], mine: 1});
        };
        ts.isRunning = true;
        ts.sleep = function () {};
        ts.tap = function () { taps++; };
        playBetter.aim([{least: 30, want: 32, most: 34, times: 2, hold: 90000}]);
        function look(count, ready) {
          own = count;
          taps = 0;
          var again = ts.changeOthers(ts.scanBoardQuick(), ready, 0);
          return [asked[asked.length - 1], !!again, taps];
        }
        JSON.stringify([look(10, false), look(5, true), look(20, true), look(26, true), look(34, false)])"""))
    saving = [33, True]
    assert result == [[[0, False], False, 0], [[0, False], True, 0],  # fills the skill
                      [saving, False, 0], [saving, True, 1], [saving, False, 0]]


def test_king_candy_swipes_while_sweets_fall(tmp_path):
    host = make_host(tmp_path, FakeDevice())
    result = json.loads(host.run("""
        playBetter(true);
        playBetter.use('kingcandy');
        ts = new Tsum(true, false, Logs);
        var now = 0, first = 0, down = 0, up = 0, rows = {}, sides = {}, log = function () {};
        Date.now = function () { return now; };
        ts.isRunning = true;
        ts.sleep = function (ms) { now += ms; };
        ts.screenshot = function () { now += 60; return 0; };
        releaseImage = function () {};
        ts.getColor = function () {  // the board, then red while he is shown, then white
          return now < 500 ? {r: 120, g: 120, b: 140} : now < 1900 ? {r: 248, g: 145, b: 165}
            : now < 4600 ? {r: 253, g: 252, b: 240} : {r: 120, g: 120, b: 140};
        };
        tapDown = function () { down++; first = now; };
        tapUp = function () { up++; };
        glide = function (x, y, x2, y2, time) { now += time; rows[y2] = sides[x2] = 1; };
        var skill = playBetter.tsums.kingcandy.skill, times = [];
        skill.call(ts, {});
        times = [first, now];
        now = 10000;  // it was something else
        skill.call(ts, {});
        JSON.stringify([down, up, Object.keys(rows).length, Object.keys(sides).length].concat(times))"""))
    assert result[:4] == [1, 1, 1, 2]
    assert 1900 <= result[4] < 2100 and 4600 <= result[5] < 5100


def test_the_prince_and_snow_white_are_one_kind():
    image = cv2.resize(cv2.imread(str(SCREENS / 'snow_whites.jpg')), (400, 400), interpolation=cv2.INTER_AREA)
    points, kinds = Board(4).read(image, glow='prince')
    assert 30 <= (kinds == GLOWING).sum() <= 37
    assert len(plan_chains(points, kinds, 90, mine=GLOWING, save=30, most=40, save_mine=True)[0]) >= 30


def test_tsums_that_flash_are_not_taken_for_others():
    board = Board(4)
    images = [cv2.resize(cv2.imread(str(SCREENS / f'snow_whites_{name}.jpg')), (400, 400), interpolation=cv2.INTER_AREA)
              for name in ('before', 'pale')]
    board.read(images[1], glow='prince')
    assert not board.pale  # nothing is known of them yet, they could be others
    assert (board.read(images[0], glow='prince')[1] == GLOWING).sum() >= 37 and not board.pale
    board.read(images[1], glow='prince')
    assert board.pale


def test_tsums_that_were_missed_are_still_there():
    before = np.array([[50.0 * x, 50.0 * y] for x in range(1, 6) for y in range(1, 5)])
    points, kinds = not_missed(before[:-2] + 2, np.zeros(18, int), before, 7)
    assert len(points) == 20 and (kinds == 7).sum() == 2
    moved = before[:-2] + 12
    assert len(not_missed(moved, np.zeros(18, int), before, 7)[0]) == 18


def test_a_chain_that_began_later_than_planned(tmp_path):
    """The game missed the first three. They counted as linked, and the chain of 27 ended at 13 in a corner."""
    before, held = (cv2.resize(cv2.imread(str(SCREENS / f'saved_chain_late{name}.jpg')), (400, 400), interpolation=cv2.INTER_AREA)
                    for name in ('_before', ''))
    points = np.array(find_circles(before))
    at = lambda *places: [int(np.hypot(*(points - [x / 2, y / 2]).T).argmin()) for x, y in places]
    path = at((155, 673), (258, 735), (370, 722), (470, 715), (538, 662), (630, 610), (698, 657), (730, 554), (645, 490), (722, 433),
              (710, 350), (725, 226), (730, 65))
    host = make_host(tmp_path)
    host._own, host._path, host._exact = points, path, True
    on = host._which_linked(held, path)
    assert not on[path[:3]].any() and on[path[3:11]].all()
    assert on.sum() == 11 or on.sum() == 10  # the one under the finger only shows its coin now and then


def test_it_waits_until_the_game_shows_the_links(tmp_path):
    """8 were linked, but 6 were shown at first. The plan went on from the sixth, into a corner."""
    host = make_host(tmp_path)
    host.frame = lambda: np.zeros((1920, 1080, 3), np.uint8)
    host._own, host._path, host._failed, host._exact = np.array([(30 * i + 20, 200) for i in range(12)], float), list(range(12)), [], True
    host._free = lambda image, done, before: before
    shown = [6, 7, 8, 8]
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr('src.game.host.linked', lambda image, points: np.zeros(12, bool))
        patch.setattr('src.game.host.with_coin', lambda image, points: np.arange(12) < shown.pop(0))
        check = json.loads(host.check_chain(0, 465, 1080, 1080, 8))
    assert check['linked'] == 8 and len(check['path']) == 4 and shown == [8]


def test_the_plan_of_a_long_chain_is_kept(tmp_path):
    """Linked in parts, a new plan after each of them was sometimes worse: 29 of 30, with free Tsums in reach."""
    host = make_host(tmp_path)
    host.frame = lambda: np.zeros((1920, 1080, 3), np.uint8)
    points = np.array([(x * 50 + 30, y * 50 + 30) for y in range(6) for x in (range(7) if y % 2 == 0 else range(6, -1, -1))], float)
    noise = np.random.default_rng(1).uniform(-4, 4, points.shape)
    on = np.arange(42) < 10
    host._own, host._path, host._failed, host._exact = points, list(range(42)), [], True
    host._free = lambda image, done, before: before[::-1] + noise[:len(before)]  # seen again in another order
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr('src.game.host.linked', lambda image, points: on.copy())
        patch.setattr('src.game.host.with_coin', lambda image, points: on.copy())
        patch.setattr('src.game.host.longest_chain', lambda near, left, *args, starts, **more: [starts[0], max(left)])
        patch.setattr('src.game.host.longer_chain', lambda near, path, nodes, **more: path)
        check = json.loads(host.check_chain(0, 465, 1080, 1080, 10))
    assert check['linked'] == 10 and not check['back'] and len(check['path']) == 32
    assert np.abs(np.array(check['path']) * 400 - points[10:]).max() < 5


def test_links_of_blue_tsums_are_counted(tmp_path):
    """30 Genies were planned, the game says 15: the link to the next one failed. Genie is as blue as the ring around
    linked Tsums, so all 30 seemed to be linked, and the finger let go."""
    before, held = (cv2.resize(cv2.imread(str(SCREENS / f'saved_chain_blue_{name}.jpg')), (400, 400), interpolation=cv2.INTER_AREA)
                    for name in ('before', 'held'))
    host = make_host(tmp_path)
    screen = lambda board: cv2.copyMakeBorder(cv2.resize(board, (1080, 1080)), 465, 375, 0, 0, cv2.BORDER_CONSTANT)
    host.frame = lambda: screen(before)
    host.new_round(4)
    host._frame = None
    read = json.loads(host.plan_chains(0, 465, 1080, 1080, save=26, save_most=30))
    assert len(read['chains'][0]) >= 26 and host._blue
    points = host._own
    coins = np.flatnonzero(with_coin(held, points))
    assert len(coins) == 12
    first = [int(np.hypot(*(points - place).T).argmin()) for place in ((25, 120), (55, 163), (25, 208))]
    rest = [i for i in range(len(points)) if i not in first and i not in coins]
    host._path = first + coins.tolist() + rest
    host.frame = lambda: screen(held)
    check = json.loads(host.check_chain(0, 465, 1080, 1080))
    assert check['linked'] == 15 and check['path']  # and it goes on


def test_links_of_a_held_chain_are_counted(tmp_path):
    """A real chain: the game says 18. All but the first three show a coin."""
    before, held = (cv2.resize(cv2.imread(str(SCREENS / f'saved_chain_{name}.jpg')), (400, 400), interpolation=cv2.INTER_AREA)
                    for name in ('before', 'held'))
    points = np.array(find_circles(before))
    assert not with_coin(before, points).any() and with_coin(held, points).sum() == 15
    host = make_host(tmp_path)
    host.frame = lambda: cv2.copyMakeBorder(cv2.resize(held, (1080, 1080)), 465, 375, 0, 0, cv2.BORDER_CONSTANT)
    on = np.flatnonzero(with_coin(held, points))
    host._own, host._path, host._failed, host._exact = points, on.tolist(), [], True
    host._free = lambda image, done, before: before
    assert json.loads(host.check_chain(0, 465, 1080, 1080))['linked'] == 15
