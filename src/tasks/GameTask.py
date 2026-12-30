import json
import time

import cv2
from ok import BaseTask, TaskDisabledException

from src.game import coins, settings
from src.game.bluestacks import BlueStacks
from src.game.device import Device
from src.game.host import ROOT, Host
from src.game.watchdog import ALIVE_URL, GameStuck, Health, Screen, Watchdog, send_discord

STORAGE = ROOT / 'data' / 'tsum'
STUCK_MINUTES = 'Restart Stuck Game After (min)'
MAX_RESTARTS = 'Max Restarts In A Row'
BETTER = 'Better Playing'
UNLOCK = 'Unlock Levels When Seen'
OVERRIDE = 'Skill Type For Every Tsum'
DISCORD = 'Discord Webhook URL'
CHINESE_LOGS = 'Chinese Script Logs'
ROUNDS = 'Stop After Rounds'
MINUTES = 'Stop After (min)'
COINS = 'Stop When Coins Fall Below'
REWARDS = 'Collect Mission Rewards'
MEMORY = 'Restart BlueStacks At (GB)'


PROBLEMS = {'closed': 'Tsum Tsum has closed', 'hangs': 'Tsum Tsum does not respond',
            'behind': 'Another app is in front', 'frozen': 'The same picture for 2 minutes',
            'lost': 'Only unknown screens for 5 minutes'}


class Finished(Exception):
    """One of the limits the user has set is reached."""


class Played(Finished):
    """The rounds that a task wanted are over."""


def package_name(japan):
    return 'com.linecorp.LGTMTM' if japan else 'com.linecorp.LGTMTMG'


class GameTask(BaseTask):
    """Opens the game on the selected emulator and runs a function of the script in it."""

    settings = ()  # the script's settings that this task shows
    only_with = {}  # settings that do nothing unless another one has this value: greyed out then

    def tr(self, message):
        """From i18n/texts.json. The app itself translates the names, settings and descriptions of a task."""
        return super().tr(message) if getattr(self, '_app', None) else message

    def add_settings(self, group):
        # Settings most people change first; developer switches last.
        self.settings = sorted((s for s in settings.load()[1] if s.group == group), key=lambda s: s.developer)
        for setting in self.settings:
            self.add_setting(setting.name, setting.to_ui(setting.default), setting.description, setting.choices)

    def add_setting(self, name, default, description, options=None):
        self.default_config[name] = default
        self.config_description[name] = description
        if options:
            self.config_type[name] = {'type': 'drop_down', 'options': list(options)}

    def move_after(self, name, other=None):
        """Shows a setting right below another one, or first."""
        names = [n for n in self.default_config if n != name]
        names.insert(names.index(other) + 1 if other else 0, name)
        self.default_config = {n: self.default_config[n] for n in names}

    def setting(self, task, name):
        """A setting that is shown on another task."""
        return self.executor.get_task_by_class_name(task).config.get(name)

    def script_settings(self):
        """The script's settings, collected from the tasks that show them."""
        values = {s.key: s.default for s in settings.load()[1]}
        for name in ('TsumTask', 'PlayTask', 'HeartsTask'):
            task = self.executor.get_task_by_class_name(name)
            values.update({s.key: s.to_script(task.config.get(s.name)) for s in task.settings})
        values['betterPlay'] = bool(self.setting('PlayTask', BETTER))
        values['unlockWhenSeen'] = bool(self.setting('PlayTask', UNLOCK))
        values['overrideSkillType'] = bool(self.setting('PlayTask', OVERRIDE))
        values['collectRewards'] = bool(self.setting('TsumTask', REWARDS))
        values['langTaiwan'] = bool(self.setting('TsumTask', CHINESE_LOGS))
        return values

    def run_game(self, values, function='start'):
        adb = self.executor.device_manager.device
        if adb is None:
            raise Exception('No emulator connected. Start it, turn on ADB in its settings, then refresh the device list.')
        device = Device(adb)
        try:
            self.open_game(device, package_name(values['jpVersion']))
            device.touch.connect()
            return self.run_script(device, values, function)
        except TaskDisabledException:  # stopped by the user
            raise
        except Finished as e:
            self.alert(str(e))
        except Exception as e:
            if not isinstance(e, GameStuck):  # the watchdog has already said so
                self.alert(self.tr('{task} stopped: {error}').format(task=self.tr(self.name), error=self.tr(str(e))))
            raise
        finally:
            device.close()

    def run_script(self, device, values, function='start', rounds=0):
        """rounds: raises Played after so many, before the limits the user has set."""
        wanted = rounds
        watchdog = health = None
        screen, package = Screen(), package_name(values['jpVersion'])
        minutes = self.setting('PlayTask', STUCK_MINUTES)
        # Without auto play the script can be idle for longer than the limit.
        if minutes > 0 and values['autoPlayGame']:
            watchdog = Watchdog(minutes * 60, max(self.setting('PlayTask', MAX_RESTARTS), 0), notify=self.alert,
                                restart=lambda: self.restart_stuck(device, package, watchdog.restarts), tr=self.tr)
            health = Health(lambda command: device.adb.shell(command, timeout=10), package)
            values = {**values, 'tsumMonitorUrl': values['tsumMonitorUrl'] or ALIVE_URL}

        started_at = time.monotonic()
        limits = {name: self.setting('PlayTask', name) or 0 for name in (ROUNDS, MINUTES, COINS)}

        def limit(page, frame, rounds):
            if page == 'ProfilePage' and 0 < wanted <= rounds:  # the home page, right after the results
                raise Played()
            # Only where nothing is lost: a round that has begun is played to its end.
            if not values['autoPlayGame'] or page not in ('FriendPage', 'StartPage'):
                return
            if 0 < wanted <= rounds:
                raise Played()
            if 0 < limits[ROUNDS] <= rounds:
                raise Finished(self.tr('Stopped after {count} rounds.').format(count=rounds))
            if 0 < limits[MINUTES] <= (time.monotonic() - started_at) / 60:
                raise Finished(self.tr('Stopped after {count} minutes.').format(count=limits[MINUTES]))
            if limits[COINS] > 0 and (left := coins.owned(frame)) is not None and left < limits[COINS]:
                raise Finished(self.tr('Stopped: only {count} coins left.').format(count=f'{left:,}'))

        looked = 0  # at the memory, after this many rounds

        def between_rounds(page, frame, rounds):
            nonlocal looked
            limit(page, frame, rounds)
            if page == 'FriendPage' and rounds > looked and self.setting('PlayTask', MEMORY):
                looked = rounds
                not_counting_pauses(lambda: self.restart_emulator(device, package))
                if health:
                    health.reset()

        def not_counting_pauses(wait, expected=0.0):
            started = time.monotonic()
            wait()
            extra = time.monotonic() - started - expected
            if watchdog and extra > 1:
                watchdog.paused(extra)

        def check():
            not_counting_pauses(self.executor.check_enabled)
            if watchdog:
                problem = None if watchdog.busy else health.problem() or screen.problem()
                if problem:
                    self.keep_picture(screen.frame, problem)
                    watchdog.restart(self.tr(PROBLEMS[problem]), (lambda: self.open_game(device, package))
                                     if problem == 'behind' else None)
                    health.reset()
                    screen.reset()
                watchdog.check()

        host = Host(device, STORAGE, log=self.script_log, check=check,
                    sleep=lambda seconds: not_counting_pauses(lambda: self.sleep(seconds), seconds),
                    on_alive=watchdog.alive if watchdog else lambda: None, screen=screen, on_page=between_rounds)
        if health:
            health.start()
        try:
            return host.run(f'{function}({json.dumps(values)})')
        finally:
            if health:
                health.stop()

    @staticmethod
    def keep_picture(frame, problem, keep=10):
        """What it looked like when it was stuck, to teach the script that screen."""
        if frame is None:
            return
        folder = STORAGE.parent / 'stuck'
        folder.mkdir(parents=True, exist_ok=True)
        for old in sorted(folder.glob('*.jpg'))[:-keep]:
            old.unlink()
        cv2.imencode('.jpg', frame)[1].tofile(folder / f'{time.strftime("%Y%m%d_%H%M%S")}_{problem}.jpg')

    def restart_emulator(self, device, package):
        """If BlueStacks has used up too much of the graphics card."""
        emulator = BlueStacks.find(device.adb.serial)
        used = emulator and emulator.memory()
        if used and used >= self.setting('PlayTask', MEMORY):
            self.log_info(f'BlueStacks uses {used:.1f} GB of graphics memory, restarting it')
            self.start_again(emulator, device, package)

    def restart_stuck(self, device, package, times):
        """The game first, that helps even after a crash of the graphics driver. If not: all of BlueStacks."""
        emulator = BlueStacks.find(device.adb.serial) if times > 1 else None
        if emulator:
            self.start_again(emulator, device, package)
        else:
            self.restart_game(device, package)

    def start_again(self, emulator, device, package):
        device.close()
        emulator.restart(device, self.sleep)
        self.open_game(device, package)
        device.touch.connect()

    def restart_game(self, device, package):
        """The script keeps running and finds its way back from the title screen by itself."""
        device.release()
        device.shell(f'am force-stop {package}')
        self.sleep(2)
        self.open_game(device, package)

    def alert(self, message):
        self.log_info(message)
        self.notification(message, title=self.name, tray=True)
        if webhook := str(self.setting('TsumTask', DISCORD) or '').strip():
            send_discord(webhook, message)

    def script_log(self, message):
        self.log_info(message)

    def open_game(self, device, package):
        installed = device.shell(f'pm list packages {package}').split()
        if f'package:{package}' not in installed:
            raise Exception(self.tr('{app} is not installed on this emulator. Check the "Japan Version" setting and '
                                    'the selected device.').format(app=package))
        if self.in_front(device, package):
            return
        self.log_info(f'Opening {package}')
        device.shell(f'monkey -p {package} -c android.intent.category.LAUNCHER 1')
        deadline = time.time() + 30
        while time.time() < deadline:
            self.sleep(1)
            if self.in_front(device, package):
                self.sleep(3)  # let the screen rotate before the script measures it
                return
        raise Exception(self.tr('{app} did not open within 30 seconds').format(app=package))

    @staticmethod
    def in_front(device, package):
        return f' {package}/' in device.shell("dumpsys window | grep mCurrentFocus")
