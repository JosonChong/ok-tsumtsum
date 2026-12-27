"""Plays one round and films it, to see how a Tsum's skill works and what a script earns.

    python tools/round.py play NAME [patch.js] [key=value ...]   needs the game's home page; NAME is the folder for the results
    python tools/round.py show NAME FROM TO                      pictures between two times in seconds -> show.jpg

Uses the settings of the app; key=value changes one of the script's settings for this round, e.g. bonusCoin=true or
playStyle="stitch" (play with another Tsum's script). A patch is JavaScript that runs before the round, to try something
without changing a script. Everything goes to data/rounds/NAME: the pictures (their names are seconds), log.txt with
all touches, skills.jpg with what happens during the first skills, and end.jpg with the coins.
"""
import json
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cv2
import numpy as np

from src.game import settings
from src.game.board import SIZE, find_circles, is_dark
from src.game.device import Device
from src.game.host import Host

ROUNDS = ROOT / 'data' / 'rounds'
OFF = {'receiveHeartsOneByOne': False, 'receiveAllHearts': False, 'sendHeartsAuto': False, 'unlockLevelHoursWait': 0,
       'autobuyBoxes': 0, 'tsumMonitorUrl': '', 'tsumAppRestartFrequency': 0, 'langTaiwan': False,
       'autoPlayGame': True, 'betterPlay': True, 'unlockWhenSeen': False, 'collectRewards': False}


class Done(Exception):
    pass


def saved_settings():
    saved = {}
    for task in ('TsumTask', 'PlayTask'):
        file = ROOT / 'configs' / f'{task}.json'
        if file.exists():
            saved |= json.loads(file.read_text('utf-8'))
    return {s.key: s.to_script(saved.get(s.name, s.to_ui(s.default))) for s in settings.load()[1]} | OFF


def play(name, *args):
    import adbutils
    out = ROUNDS / name
    if out.exists():
        sys.exit(f'{out} exists already, use another name')
    values, patch = saved_settings(), ''
    for arg in args:
        if arg.endswith('.js'):
            patch += Path(arg).read_text('utf-8') + '\n'
        else:
            key, value = arg.split('=', 1)
            try:
                values[key] = json.loads(value)
            except ValueError:
                values[key] = value
    device = Device(adbutils.adb.device())  # the only one connected, or set ANDROID_SERIAL
    out.mkdir(parents=True)
    began, state = time.time(), {'play': None, 'over': None, 'last': 0.0, 'end': False}
    log = open(out / 'log.txt', 'w', encoding='utf-8')

    def now():
        return time.time() - began

    def say(message):
        message = str(message)
        log.write(f'{now():.2f} {message}\n')
        if 'Gaming (Fast' in message:
            state['play'] = state['play'] or now()
        if 'Game Over' in message:
            state['over'] = now()
        if state['over'] and 'FriendPage' in message:
            state['end'] = True

    def check():
        if state['end'] or now() > 480:
            raise Done

    def keep(image):
        state['last'] = now()
        cv2.imwrite(str(out / f'{now():07.2f}.jpg'), cv2.resize(image, (540, 960), interpolation=cv2.INTER_AREA))

    def film():  # the script doesn't look while it sleeps or links
        while not state['end']:
            if state['play'] and not state['over'] and now() - state['last'] > 0.3:
                try:
                    keep(look())
                except Exception:
                    pass
            time.sleep(0.1)

    look = device.screenshot
    down, up = device.touch_down, device.touch_up

    def screenshot():
        image = look()
        if now() - state['last'] > 0.2:
            keep(image)
        return image

    device.screenshot = screenshot
    device.touch_down = lambda x, y: (log.write(f'{now():.2f}   touch {int(x)},{int(y)}\n'), down(x, y))[1]
    device.touch_up = lambda x, y: (log.write(f'{now():.2f}   to {int(x)},{int(y)}\n'), up(x, y))[1]
    threading.Thread(target=film, daemon=True).start()
    try:
        device.touch.connect()
        Host(device, ROOT / 'data' / 'tsum', log=say, check=check, sleep=time.sleep).run(
            f'{patch};start({json.dumps(values)})')
    except Done:
        pass
    finally:
        state['end'] = True
        device.close()
        log.close()
    if not state['over']:
        sys.exit(f'No round was finished, see {out}')
    print(f"Played for {state['over'] - state['play']:.0f} seconds")
    report(out, state['over'])


def pictures(out):
    return [(float(file.stem), file) for file in sorted(out.glob('[0-9]*.jpg'))]


def sheet(files, target, columns=10):
    tiles = [cv2.putText(cv2.resize(cv2.imread(str(file)), (216, 384)), f'{at:.1f}', (4, 20), 0, 0.6, (0, 255, 255), 2)
             for at, file in files]
    tiles += [tiles[0] * 0] * (-len(tiles) % columns)
    cv2.imwrite(str(target), cv2.vconcat([cv2.hconcat(tiles[i:i + columns]) for i in range(0, len(tiles), columns)]))
    print(target)


def skill_starts(files):
    """The game darkens the board when a skill starts."""
    starts, dark_before = [], False
    for at, file in files:
        image = cv2.imread(str(file))
        scale = image.shape[1] / 1080
        board = cv2.resize(image[round(465 * scale):round(1545 * scale)], (SIZE, SIZE))
        points = find_circles(board)
        dark = len(points) >= 10 and bool(is_dark(board, points))
        if dark and not dark_before and (not starts or at - starts[-1] > 5):
            starts.append(at)
        dark_before = dark
    return starts


def report(out, over):
    files = [f for f in pictures(out) if f[0] < over]
    starts = skill_starts(files)[:4]
    rows = []
    for start in starts:  # 10 seconds each, from a second before
        rows += [min(files, key=lambda f: abs(f[0] - at)) for at in np.linspace(start - 1, start + 9, 20)]
    if rows:
        sheet(rows, out / 'skills.jpg')
    after = [f for f in pictures(out) if f[0] > over]
    if after:
        sheet(after[::max(len(after) // 10, 1)][:20], out / 'end.jpg')


def show(name, start, end):
    files = [f for f in pictures(ROUNDS / name) if float(start) <= f[0] <= float(end)]
    sheet(files[::max(len(files) // 40, 1)], ROUNDS / name / 'show.jpg')


if __name__ == '__main__':
    if len(sys.argv) < 3 or sys.argv[1] not in ('play', 'show'):
        sys.exit(__doc__)
    {'play': play, 'show': show}[sys.argv[1]](*sys.argv[2:])
