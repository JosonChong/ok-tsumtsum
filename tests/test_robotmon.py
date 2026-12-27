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
from src.robotmon import settings
from src.robotmon.board import Board, plan_chains
from src.robotmon.device import Device, DeviceError, decode_screencap
from src.robotmon.host import ROOT, Host, ScriptError
from src.robotmon import tilt as tilting
from src.robotmon.tilt import Tilt, has_control, install
from src.robotmon.tsums import tsums
from src.robotmon.watchdog import ALIVE_URL, GameStuck, Health, Screen, Watchdog, send_discord
from src.tasks import GameTask, SingleTasks, TsumTask
from tools import translate

SCREENS = Path(__file__).parent / 'screens'


class FakeDevice:
    def __init__(self, screen='Tsum_Gadget_jp.png'):
        self.image = cv2.imread(str(SCREENS / screen))
        self.events, self.commands = [], []

    def screenshot(self):
        return self.image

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
    monkeypatch.setattr('src.robotmon.host.Tilt', lambda: SimpleNamespace(hold=lambda *directions: True))
    monkeypatch.setattr('src.robotmon.host.install', lambda: False)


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
    for bad in ('/robotmon/../../x', '/sdcard/x'):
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
    assert [t.name for t in tasks.values()] == ['Tsum Tsum', 'Play Game', 'Hearts', 'Pull Tsums', 'Heart Sender Report']
    names = [name for t in tasks.values() for name in t.default_config]
    assert len(names) == len(set(names))
    tasks['TsumTask'].config['Japan Version'] = True
    tasks['PlayTask'].config['Skill Waiting time (sec)'] = 5
    tasks['HeartsTask'].config['Auto Send Hearts'] = True
    tasks['PullTask'].config[SingleTasks.PULLS] = 30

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
        patch.setattr('src.robotmon.host.linked', lambda image, points: np.arange(len(points)) < 3)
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
    assert host.lock_seen() == locked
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
        patch.setattr('src.robotmon.host.linked', lambda image, points: np.arange(len(points)) < 5)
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
    screen = cv2.imread(str(SCREENS / 'ranking_jp.png'))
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
    host = make_host(tmp_path, SimpleNamespace(screenshot=lambda: screen, touch=None))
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


def test_a_task_only_offers_skill_types_for_any_tsum():
    skill = next(s for s in settings.load()[1] if s.key == 'skillType')
    assert skill.choices == ['Burst', 'Burst bubbles', 'Pair Tsum', 'No Skill']
    assert skill.to_script('Moana') == 'block_moana_s'  # one that was chosen before still works
    tasks = app_tasks()
    assert 'Skill Level' not in tasks['PlayTask'].default_config
    assert tasks['PlayTask'].config_type['Skill Type']['options'] == skill.choices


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
    memory.see(cv2.imread(str(SCREENS / 'ranking_jp.png')), 'block_moana_s')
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
    still = cv2.imread(str(SCREENS / 'ranking_jp.png'))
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
        ts.scanBoardQuick = function () {{ if (++looks > 3) this.isRunning = false; return {{}}; }};
        ts.sleep = ts.linkChains = function () {{}};
        ts.playRound();
        [used, type].join();
    ''').split(',')
    assert int(used) >= 1, kind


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
            var t = {tsumIdx: '0', x: 5, y: 5}, board = [t, t, t];
            this.gameBubbles = [];
            board.chains = looks++ === 1 ? [board.slice(), board.slice()] : [];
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
    found = {'Tsums', *(tsums.english(name) for name in tsums.NAMES)}
    for task in app_tasks().values():
        found |= {task.name, task.description, *task.default_config, *task.config_description.values()}
        for kind in task.config_type.values():
            found |= set(kind['options'])
    found |= set(next(s for s in settings.load()[1] if s.key == 'skillType').options)
    for module in ('src.gui.TsumTab', 'src.tasks.GameTask'):
        module = importlib.import_module(module)
        for name in ('COPY', 'COPIED', 'SHARED', 'PROBLEMS'):
            value = getattr(module, name, '')
            found |= set(value.values()) if isinstance(value, dict) else {value}
    found |= set(re.findall(r"finish\('(.+?)'\)", (ROOT / 'src/robotmon/pull.js').read_text('utf-8')))
    for file in (ROOT / 'src').rglob('*.py'):
        for node in ast.walk(ast.parse(file.read_text('utf-8'))):
            if isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant) and \
                    getattr(node.func, 'attr', getattr(node.func, 'id', '')) in ('tr', '_tr', 'Exception', 'DeviceError'):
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
