"""Reading bingo cards, in a pretended game made of real pictures."""
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from src.game import ai, bingo, bingo_numbers, bingo_words
from src.tasks import BingoTask, GameTask

SCREENS = Path(__file__).parent / 'screens'

BOXES = [(22, 'score', 0, 10000000, 'total', 'blue'),
         (6, 'score', 0, 750000, 'one_play', 'skill_lover'),
         (3, 'score', 0, 800000, 'one_play', 'happiness'),
         (6, 'time_bombs', 1, 3, 'one_play', '')]


def screen(name):
    """Kept at half the size."""
    return cv2.resize(cv2.imread(str(SCREENS / f'bingo_{name}.jpg')), (1080, 1920))


class Game:
    """Home, the list of events, card 2 that is being played and card 3 that is paused."""

    def __init__(self, page='home'):
        self.page, self.active, self.cell, self.taps = page, 2, None, []
        self.done, self.chosen = [], None  # cells of finished missions, and the place of the own Tsum
        self.selected = None
        self.pictures = {n: screen(n) for n in ('events', 'card2', 'card3', 'confirm', 'tsums1', 'tsums2', 'set')}
        self.pictures['home'] = cv2.imread(str(SCREENS / 'home_rey_jp.png'))
        self.pictures['card3'][880:980, 985:] = 0  # the last one: no arrow to the right

    def screenshot(self):
        frame = self.pictures[self.page].copy()
        if self.page == f'card{self.active}' == 'card3':  # not dark any more
            frame = self.pictures['card2'].copy()
            frame[bingo.NUMBERED] = self.pictures['card3'][bingo.NUMBERED]
            frame[880:980, 985:], frame[880:980, :95] = 0, self.pictures['card3'][880:980, :95]
        if self.page.startswith('card') and self.cell:
            frame[290:575, 40:1040] = 225
            cv2.putText(frame, str(self.cell), (350, 460), cv2.FONT_HERSHEY_SIMPLEX, 3, (90, 60, 20), 8)
        elif self.page.startswith('card'):
            for x, y in self.done:
                frame[y - 70:y + 70, x - 70:x + 70] = 0, 120, 220
        if self.page.startswith('tsums') and self.selected:  # its button turns orange
            frame[1570:1740, 400:690] = 20, 120, 250
        if self.page == 'tsums1':  # two pages: this one is the second
            frame[1140:1240, 985:] = 0
        elif self.page == 'tsums2':
            frame[1140:1240, 985:] = self.pictures['tsums1'][1140:1240, 985:]
            frame[1140:1240, :95] = 0
        return frame

    screencap = screenshot

    def touch_down(self, x, y):
        self.taps.append((round(x), round(y)))
        near = lambda place, size=60: abs(x - place[0]) < size and abs(y - place[1]) < size
        assert not near((840, 303)), 'this offers to spend rubies'
        selected, self.selected = self.selected, None
        assert not (self.page.startswith('tsums') and near((900, 1655), 120)), 'the store'
        card = self.page.startswith('card')
        if self.page == 'home' and near(bingo.CARDS):
            self.page = 'events'
        elif self.page == 'events' and near((342, 800), 180):
            self.page = f'card{self.active}'
        elif card and near(bingo.TSUMS) and self.cell:
            self.page = 'tsums1'
        elif card and near(bingo.RIGHT):
            self.page, self.cell = 'card3', None
        elif card and near(bingo.LEFT):
            self.page, self.cell = 'card2', None
        elif card and near(bingo.CLOSE):
            self.page, self.cell = 'home', None
        elif card and self.page != f'card{self.active}' and near(bingo.START):
            self.page = 'confirm'
        elif card:
            self.cell = next((c for c in bingo.open_cells(self.pictures['card2']) if near(c)), self.cell)
        elif self.page == 'confirm' and near((764, 1009)):
            self.page, self.active = 'card3', 3
        elif self.page == 'tsums1' and near(bingo.LIST_LEFT):
            self.page = 'tsums2'
        elif self.page == 'tsums2' and near(bingo.LIST_RIGHT):
            self.page = 'tsums1'
        elif self.page.startswith('tsums') and near(bingo.SET) and selected:
            self.page, self.chosen = 'set', selected
        elif self.page == 'set':
            self.page = 'tsums1'
        elif self.page.startswith('tsums') and any(near(slot, 90) for slot in bingo.SLOTS):
            self.selected = self.page, next(slot for slot in bingo.SLOTS if near(slot, 90))
        elif self.page.startswith('tsums') and near(bingo.BACK):
            self.page = f'card{self.active}'

    def touch_up(self, x, y):
        pass


def claude(pictures, text, form):
    """Answers like the AI. The first answer about missions has one of them twice, as if it had miscounted."""
    count = pictures[0].shape[0]
    if 'cards' in form['properties']:
        return {'cards': [{'picture': 1, 'number': 2, 'reward': 'tsum', 'text': 'オズワルド'},
                          {'picture': 2, 'number': 3, 'reward': 'skill_ticket', 'text': 'スキルチケット'}]}
    if 'levels' in form['properties']:
        return {'levels': [{'picture': i + 1, 'level': 10 + i} for i in range(9)]}
    claude.asked += 1
    if claude.asked > 3:  # after a round: the missions it was played for
        return {'missions': claude.after}
    many = {1: 12, 2: 3}.get(claude.asked, 1)
    assert count > 0
    first = {1: 0, 2: 12}.get(claude.asked, 0)
    missions = [{'picture': i + 1, 'number': first + i + 1, 'done': False, 'text': 'x', 'short': 'x', 'progress': 0,
                 'condition': ['', '赤色のツム', '帽子をかぶったツム'][(first + i) % 3], 'amount': 5, 'scope': 'total',
                 'goal': 'chain' if i else 'skills'} for i in range(many)]
    if claude.asked == 1:
        missions[5] = dict(missions[4])
    if claude.asked == 3:  # asked again for pictures 5 and 6
        missions = [{**missions[0], 'picture': i, 'number': i + 4} for i in (1, 2)]
    return {'missions': missions}


@pytest.fixture
def reader(tmp_path, monkeypatch):
    monkeypatch.setattr(bingo, 'ThreadPoolExecutor', lambda n: OneByOne())
    monkeypatch.setattr(bingo, 'TABLE', {})  # as if the cards were newer than the app
    claude.asked = 0
    return bingo.Reader(Game(), bingo.Book(tmp_path / 'bingo'), claude, sleep=lambda s: None, log=lambda m: None)


class OneByOne:
    """So that the questions come in order."""
    map = staticmethod(map)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass


def test_pages_are_recognized():
    kinds = {'events': bingo.is_events, 'card2': bingo.is_cards, 'card3': bingo.is_cards, 'tsums1': bingo.is_tsums,
             'tsums2': bingo.is_tsums}
    for name in (*kinds, 'confirm'):
        frame = screen(name)
        assert [kind(frame) for kind in (bingo.is_events, bingo.is_cards, bingo.is_tsums)] == \
            [kinds.get(name) is kind for kind in (bingo.is_events, bingo.is_cards, bingo.is_tsums)], name
    assert bingo.is_running(screen('card2')) and not bingo.is_running(screen('card3'))
    assert bingo.is_cards(screen('new')) and not bingo.is_running(screen('new'))  # never played, the button is hard to see
    assert [bingo.stars(screen(name)) for name in ('card2', 'card3')] == [2, 1]
    assert [len(bingo.open_cells(screen(name))) for name in ('card2', 'card3')] == [15, 14]  # also when it is dark
    assert [len(bingo.faces(screen(name))) for name in ('tsums1', 'tsums2')] == [8, 1]


def test_cards_and_missions_are_read(reader, tmp_path):
    cards = reader.cards()
    assert [(c['number'], c['stars'], c['reward']) for c in cards] == [(2, 2, 'tsum'), (3, 1, 'skill_ticket')]
    missions = reader.read_missions(3)
    assert reader.device.active == 3  # paused the other one
    assert [m['number'] for m in missions] == list(range(1, 16)) and claude.asked == 3
    assert [len(m['tsums']) for m in missions[:3]] == [0, 9, 9] and len(reader.book.tsums) == 9
    reader.close()
    assert reader.device.page == 'home'

    book = bingo.Book(tmp_path / 'bingo')  # everything is remembered
    assert book.cards == cards and len(book.missions['3']) == 15
    assert book.fitting(3)[0][1] == 8  # all those with a condition
    again = bingo.Reader(reader.device, book, None, sleep=lambda s: None)
    again.device.page, again.device.cell = 'card3', (208, 665)  # a mission is open: it covers how many are finished
    assert again.cards() == cards  # without asking
    again.device.pictures['card3'][292:334, 500:660] = again.device.pictures['card2'][292:334, 620:780]
    assert not book.up_to_date(again.device.pictures['card3'])  # another card is finished


def test_a_tsum_is_set_and_its_round_is_looked_at(reader):
    reader.cards()
    missions = reader.read_missions(3)
    assert len(reader.book.levels) == 9
    name, wanted = 'tsum9', missions[1]
    reader.set_tsum(wanted, name)  # it is on the other page
    assert reader.device.chosen == ('tsums2', bingo.SLOTS[0]) and reader.device.page == 'card3'
    reader.set_tsum(wanted, 'tsum2')
    assert reader.device.chosen == ('tsums1', bingo.SLOTS[1])
    reader.close()

    # Mission 2 is finished, 3 got further.
    reader.device.done = [tuple(wanted['cell'])]
    claude.after = [{**missions[2], 'picture': 1, 'progress': 4, 'done': False}]
    del reader.book.levels[name]  # it got stronger
    done, again = reader.results(3, name, [2, 3])
    assert name in reader.book.levels
    assert [m['number'] for m in done] == [2] and [m['number'] for m in again] == [3]
    assert again[0]['progress'] == 4 and again[0]['tries'] == {name: [4]}
    assert 2 not in [m['number'] for m in bingo.Book(reader.book.folder).missions['3']]
    reader.device.done.append(tuple(missions[0]['cell']))  # played by hand
    assert [m['number'] for m in reader.known(3)][0] == 3
    with pytest.raises(bingo.Lost):
        reader.set_tsum(missions[2], 'tsum99')


def test_known_cards_need_no_ai():
    boxes = np.vsplit(cv2.imread(str(SCREENS / 'bingo_boxes.png')), 4)
    found = [bingo.from_table(card, box) for card, box in zip((2, 2, 4, 23), boxes)]
    assert [(m['number'], m['goal'], m['progress'], m['amount'], m['scope'], m['condition']) for m in found] == BOXES
    assert bingo.from_table(3, boxes[0]) is None  # doesn't fit that card
    assert bingo.from_table(99, boxes[0]) is None  # newer than the app
    corners = np.hsplit(cv2.imread(str(SCREENS / 'bingo_numbers.png')), 4)
    assert [bingo_numbers.card(corner) for corner in corners] == [7, 18, 29, 30]
    assert [bingo_numbers.card((corner * 0.5).astype(np.uint8)) for corner in corners] == [7, 18, 29, 30]  # paused
    empty = np.full_like(boxes[0], 120)
    assert bingo_numbers.line(empty) is None and bingo_numbers.mission(empty) is None
    for number, card in bingo.TABLE.items():
        assert sorted(map(int, card['missions'])) == list(range(2, 26)) and card['reward'] in bingo.REWARDS, number
        for goal, amount, scope, *condition in card['missions'].values():
            assert goal in bingo.STYLES and amount > 0 and scope in ('one_play', 'total')
            assert all(c in bingo_words.CONDITIONS for c in condition) and bingo_words.describe(goal, scope, '')


def test_the_end_of_the_cards():
    for name in ('card2', 'card3', 'new'):  # card 3 is paused
        assert not bingo.is_end(screen(name))
    assert bingo.is_end(np.full((1920, 1080, 3), 40, np.uint8))  # nothing but the dark home page


def test_a_card_that_was_never_played(reader):
    """Its first mission is finished right away, which has to be tapped away."""
    reader.cards()
    game, tap = reader.device, reader.device.touch_down
    game.pictures['first'] = screen('first')

    def touch(x, y):
        if game.page == 'first':
            game.page = 'card3'
            return
        before = game.page
        tap(x, y)
        if before == 'confirm' and game.page == 'card3':
            game.page = 'first'

    game.touch_down = touch
    assert bingo.is_running(reader.go_to(3)) and game.page == 'card3'


@pytest.mark.parametrize('lost', ['start', 'ok', 'notice'])
def test_a_card_starts_although_a_tap_is_lost_or_a_notice_comes(reader, lost):
    reader.cards()
    game, tap, left = reader.device, reader.device.touch_down, [1]
    game.pictures['notice'] = cv2.imread(str(SCREENS / 'ten_refused_jp.png'))  # without a button

    def touch(x, y):
        if game.page == 'notice':
            game.page = 'card3'  # wherever it is tapped
        elif left[0] and (game.page == 'confirm' if lost == 'ok' else game.page == 'card3' and abs(y - bingo.START[1]) < 60
                          and abs(x - bingo.START[0]) < 60):
            left[0] -= 1
            if lost == 'notice':
                game.page = 'notice'
        else:
            tap(x, y)

    game.touch_down = touch
    assert bingo.is_running(reader.go_to(3)) and game.active == 3 and left == [0]


def test_the_last_mission_of_a_card(reader, monkeypatch):
    """The finished card leaves the list. The badge of a new event never stands still."""
    reader.cards()
    missions = reader.read_missions(3)
    reader.close()
    look, seen = reader.device.screenshot, []

    def blinking():
        frame = look()
        seen.append(reader.device.page)
        if reader.device.page == 'events':
            frame[345:595, 400:900] = 255 * (len(seen) % 2)
        elif reader.device.page.startswith('card'):
            frame[292:334, 500:660] = frame[292:334, 620:780]  # one more is finished
        return frame

    def read_cards(frame=None):
        reader.book.cards = [c for c in reader.book.cards if c['number'] != 3]

    monkeypatch.setattr(reader.device, 'screenshot', blinking)
    monkeypatch.setattr(reader, 'read_cards', read_cards)
    done, again = reader.results(3, 'tsum9', [2])
    assert 'events' in seen and done == missions and again == []
    assert bingo.Book(reader.book.folder).missions['3'] == []


def mission(number, tsums, goal='score', amount=100, scope='one_play', progress=0, **more):
    return {'number': number, 'condition': 'x', 'tsums': tsums, 'goal': goal, 'scope': scope,
            'amount': amount, 'progress': progress, **more}


def test_the_tsum_that_gets_the_most_done_is_chosen():
    levels = {'a': 50, 'b': 5, 'c': 5}
    cards = [mission(1, ['a', 'b']), mission(2, ['b', 'c']), mission(3, ['a', 'b', 'c'], 'other')]
    assert bingo.plan(cards, {**levels, 'b': 50})[0] == 'b'  # fits two that can be played
    assert bingo.plan(cards, levels)[0] == 'a'  # strong
    assert [m['number'] for m in bingo.plan(cards, levels)[1]] == [1, 3]  # the last digit is 1: may happen anyway
    cards[0]['tries'] = {'a': [30, 20, 25]}  # not even close
    assert bingo.plan(cards, levels)[0] == 'b'
    cards[0]['tries'] = {'a': [80, 75, 95]}
    assert bingo.chance(cards[0], 'a', 50) > bingo.chance(cards[0], 'b', 5)
    cards[0]['tries'] = {'a': [30] * 3, 'b': [30] * 3, 'c': [30] * 3}  # enough: not possible
    assert bingo.chance(cards[0], 'b', 50) == 0
    # From card 15: eight rounds with the same Tsum didn't do it, another one was close at its first try.
    real = mission(4, 'abcw', amount=4200000, tries={
        'a': [3696780, 3097720, 2931233, 3732233, 3215170, 3467759, 4022253, 3712250], 'b': [4026833]})
    chances = [bingo.chance(real, name, level) for name, level in (('b', 50), ('c', 50), ('a', 50), ('w', 3))]
    assert chances == sorted(chances, reverse=True) and chances[0] > 0.3 and chances[3] > 0  # a weak one comes last
    fevers = mission(15, 'ac', 'fever', 8, tries={'a': [7, 6, 7, 7, 7, 7, 7, 7]})
    assert bingo.chance(fevers, 'a', 50) < bingo.chance(fevers, 'c', 5)
    many = mission(1, 'a', tries={name: [30] for name in 'bcd'})
    assert bingo.chance(many, 'a', 5) == 0 < bingo.chance(many, 'a', 50)  # weak ones don't need to try any more
    assert bingo.plan([cards[2]], levels) is None and bingo.plan([], levels) is None

    total = mission(4, ['a'], 'coins', 1000, 'total', 600, tries={'a': [100, 300]})
    assert bingo.chance(total, 'a', 50) == 0.35  # 400 in 2 rounds, of the 400 that are left, and a bit of doubt
    # A proven one for three missions is better than new ones for two: these are expected to be like the others.
    three = [mission(n, ['a', *new], 'coins', 1000, 'total', tries={'a': [100]}) for n, new in ((1, 'b'), (2, 'bc'), (3, 'c'))]
    assert bingo.plan(three, dict.fromkeys('abc', 50))[0] == 'a'
    anyone = {**mission(5, []), 'condition': ''}
    assert bingo.plan([anyone], {}) == (None, [anyone])
    assert [m['number'] for m in bingo.plan([anyone, total], levels)[1]] == [5, 4]


def test_what_is_saved_up_gets_its_own_rounds():
    """Saving for a chain of 30 once ruined the combos, score and skills of the same round."""
    levels = {'a': 50, 'b': 50}
    chain, bubbles = mission(1, ['a'], 'chain', 30), mission(2, ['a'], 'coin_bombs', 3)
    combo, score, coins = mission(3, ['a'], 'combo', 200), mission(4, ['a', 'b']), mission(5, ['b'], 'coins', 9000, 'total')
    card = [chain, bubbles, combo, score, coins]
    assert bingo.plan(card, levels) == ('a', [chain, bubbles]) or bingo.plan(card, levels) == ('a', [combo, score])
    for m in (chain, bubbles):
        m['tries'] = {'a': [0] * 9, 'x': [0], 'y': [0]}
    assert bingo.plan(card, levels) == ('a', [combo, score])
    combo['tries'] = score['tries'] = {'a': [40] * 3, 'b': [40] * 3}
    assert bingo.plan(card, levels) == ('b', [score, coins])
    assert bingo.plan([chain, combo], levels) is None  # nothing has a chance
    short = mission(6, ['a'], 'chain', 9)  # comes up by itself
    assert bingo.plan([short, combo, mission(7, ['a'], 'time_bombs', 3)], levels)[1][0] == short
    assert bingo.aims([combo, mission(7, ['a'], 'time_bombs', 3)]) == [{'short': 4}]
    # Without a condition any Tsum will do: the one for other missions, at the end the one that is set, but not forever.
    anyone = {**mission(8, [], 'fever', 8), 'condition': ''}
    assert bingo.plan([anyone, coins], levels) == ('b', [coins, anyone][::-1])
    anyone['tries'] = {'own': [3] * 5}
    assert bingo.plan([anyone], levels) is None


def test_it_gives_up_when_lost(reader, monkeypatch):
    clock = iter(np.arange(0, 1e6, 0.5))
    monkeypatch.setattr(bingo.time, 'monotonic', lambda: float(next(clock)))
    reader.device.touch_down = lambda x, y: None
    with pytest.raises(bingo.Lost):
        reader.cards()


def test_cards_are_chosen():
    cards = [{'number': n, 'stars': s, 'reward': r} for n, s, r in
             ((15, 5, 'skill_ticket'), (25, 4, 'skill_ticket'), (26, 5, 'skill_ticket'), (3, 1, 'premium_ticket'))]
    numbers = lambda *args: [c['number'] for c in bingo.choose(cards, *args)]
    assert numbers({}) == [25, 15, 26]
    assert numbers({'25': []}) == [15, 26, 25]  # the ones never read first
    assert numbers({}, 'all', 4) == [3, 25]
    assert numbers({}, 'all', 5, 'hard') == [15, 26, 25, 3]
    assert numbers({}, 'happiness_ticket') == []


def test_what_is_special_about_a_round():
    chains = [mission(1, ['a'], 'chain', 18), mission(2, ['a'], 'chain', 20), mission(3, ['a'], 'combo', 127)]
    long = {'least': 19, 'want': 20, 'most': 22, 'times': 2, 'hold': 90000}
    assert bingo.aims(chains) == [long, {'short': 4}] and bingo.aims([mission(1, ['a'])]) == []
    bubbles = [mission(4, ['a'], 'coin_bombs', 20, progress=3), mission(5, ['a'], 'time_bombs', 20, progress=17)]
    assert bingo.aims(bubbles) == [{'least': 9, 'most': 11}]  # nearly done
    assert bingo.aims(chains + bubbles[:1]) == [long, {'least': 17, 'most': 18, 'hold': 12000}]
    assert bingo.plan([mission(1, ['a'], 'other')], {}) is None  # nobody knows how
    assert bingo.aims([mission(1, ['a'], 'fever', 8), mission(2, ['a'])]) == [{'fever': True}]
    score = {**mission(1, ['a'], 'score_bombs', 5), 'scope': 'one_play'}
    assert bingo.aims([score], {'tsums': 5000}) == [{'least': 21, 'most': 25, 'hold': 12000}]
    assert bingo.aims([score], {'score_bombs': 7}) == []  # its skill leaves them: 7 instead of 3
    many = {**score, 'amount': 15}
    assert bingo.aims([many]) == [] and bingo.saves(score) and not bingo.saves(many)  # no time for 15 long chains
    assert bingo.aims([{**many, 'scope': 'total'}]) != []
    exact = [mission(1, ['a'], 'coins_exact', 350), mission(2, ['b'], 'coins_end', 6), mission(3, ['b'], 'coins_end', 26)]
    assert bingo.plan([*exact, chains[0]], {})[1] == [chains[0]]  # the others would get in the way
    assert bingo.plan(exact, {}) == ('a', exact[:1])
    assert bingo.aims(exact[:1], {'changes': True}) == [{'exact': 350, 'every': 0, 'changes': True}]
    assert [bingo.aims([m]) for m in exact] == [[{'exact': 350, 'every': 0}], [{'exact': 6, 'every': 10}],
                                                [{'exact': 26, 'every': 100}]]
    any_tsum = {**mission(4, [], 'coins_exact', 399), 'condition': '', 'tries': {'d': [404]}}
    others = [mission(5, ['a', 'b', 'c', 'd'], 'other')]
    levels = {'a': 50, 'b': 1, 'c': 3, 'd': 1}
    assert bingo.plan([any_tsum, *others], levels, {'b': 'prince'}) == ('c', [any_tsum])  # a weak one, not the same again
    assert bingo.plan([any_tsum, *others], levels, strong={'a': {'changes': True}}) == ('a', [any_tsum])  # only changes Tsums
    any_tsum['tries'] = {'a': [398] * 7}
    assert bingo.plan([any_tsum, *others], levels, strong={'a': {'changes': True}})[0] == 'b'
    any_tsum['tries'] = {'a': [404] * 25}  # one from another card hasn't had its rounds yet
    away = {'z': 26, 'y': 30}
    assert bingo.plan([any_tsum, *others], levels, strong={'z': {'changes': True}, 'y': {}}, elsewhere=away) == ('z', [any_tsum])
    any_tsum['tries']['z'] = [398] * 6
    assert bingo.plan([any_tsum, *others], levels, strong={'z': {'changes': True}}, elsewhere=away) is None
    exact[0]['tries'] = {'a': [351] * 25}
    assert bingo.plan(exact, {}) == ('b', exact[1:2])
    ends = mission(7, ['a'], 'score_end', 7, tries={'a': [123] * 20})  # one round in ten, whoever plays
    assert bingo.plan([ends], {}) == ('a', [ends])
    never = mission(1, ['a', 'b'], 'coin_bombs', 20, 'total', tries={'a': [0, 0]})
    assert 0 < bingo.chance(never, 'a', 50) < bingo.chance(never, 'b', 50)  # bad luck, or not
    assert bingo.chance({**never, 'tries': {'a': [0] * 9}}, 'b', 50) == 0


def test_every_goal_has_a_style():
    goals = bingo.MISSION_FORM['properties']['missions']['items']['properties']['goal']['enum']
    assert set(goals) == set(bingo.STYLES)


def test_claude_is_asked_without_tools(monkeypatch):
    calls = []

    def run(command, input, **kwargs):
        calls.append((command, json.loads(input)))
        return SimpleNamespace(stdout='noise\n' + json.dumps({'type': 'result', 'structured_output': {'a': 1}}), stderr='')

    monkeypatch.setattr(ai.shutil, 'which', lambda name: 'claude')
    monkeypatch.setattr(ai.subprocess, 'run', run)
    assert ai.ask([np.zeros((4, 4, 3), np.uint8)], 'What is this?', {}) == {'a': 1}
    command, message = calls[0]
    assert command[command.index('--tools') + 1] == '' and command[command.index('--model') + 1] == ai.CHEAP
    assert [part['type'] for part in message['message']['content']] == ['image', 'text']
    with pytest.raises(ai.AIError):
        ai.answer(json.dumps({'type': 'result', 'result': 'Not logged in'}))

    def late(*args, **kwargs):
        raise subprocess.TimeoutExpired('claude', 1)

    monkeypatch.setattr(ai.subprocess, 'run', late)
    with pytest.raises(ai.AIError):
        ai.ask([], '', {})
    monkeypatch.setattr(ai.shutil, 'which', lambda name: None)
    with pytest.raises(ai.AIError):
        ai.ask([], '', {})


@pytest.mark.parametrize('locale, language', [('zh_TW', 'Traditional Chinese'), ('zh_CN', 'Simplified Chinese'),
                                              ('ja_JP', 'Japanese'), ('en_US', 'English'), ('ko_KR', 'English')])
def test_the_language_of_the_missions(locale, language):
    assert BingoTask.language(SimpleNamespace(name=lambda: locale)) == BingoTask.language(locale) == language


def test_the_page_shows_cards_and_missions(reader):
    pytest.importorskip('PySide6')
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication(['test', '-platform', 'offscreen'])
    from src.gui.BingoTab import BingoTab
    empty = BingoTab(reader.book.folder)
    assert not empty.list.count() and not empty.table.rowCount()
    reader.cards()
    reader.read_missions(3)
    tab = BingoTab(reader.book.folder)
    assert tab.list.count() == 1 and tab.list.item(0).text().startswith('3  ★\n')  # only skill tickets at first
    assert tab.table.rowCount() == 15 and tab.table.item(1, 4).text() == '9' and tab.table.item(0, 4).text() == 'Any'
    assert tab.table.item(1, 3).text() == 'Long chains' and tab.table.item(0, 3).text() == 'Own Tsum first'
    assert tab.tsums.count() == 9 and tab.tsums.item(0).text() == '8'
    tab.table.selectRow(0)
    assert not tab.tsums.count()
    tab.reward.setCurrentIndex(tab.reward.findData('all'))
    tab.show_cards()
    assert tab.list.count() == 2 and tab.list.item(1).text().endswith('Not read yet')
    tab.list.setCurrentRow(1)
    assert not tab.table.rowCount() and app


class Played:
    """A reader for the task: every round finishes the first mission it was played for."""

    def __init__(self, missions):
        self.book = SimpleNamespace(missions={'25': missions, '34': []}, levels={}, scripts=dict, best=dict, cards=[
            {'number': n, 'stars': 4, 'reward': 'skill_ticket'} for n in (25, 34)])
        self.did, self.own = [], None

    def look(self):
        return screen('card2')

    def cards(self):
        return self.book.cards

    def known(self, number):
        self.did.append(f'card {number}')

    read_missions = known

    def set_tsum(self, mission, name):
        self.did.append(name)
        self.own = name

    def close(self):
        pass

    def elsewhere(self, number):
        return {}

    def results(self, number, name, played):
        missions = self.book.missions[str(number)]
        done = next(m for m in missions if m['number'] == played[0])
        missions.remove(done)
        return [done], []


def test_a_red_card_is_not_the_list_of_tsums():
    assert [bingo.is_tsums(screen(n)) for n in ('first', 'card2', 'card3', 'tsums1', 'tsums2', 'selected')] == [False] * 3 + [True] * 3


@pytest.mark.parametrize('failures', [1, 2])
def test_a_tsum_that_can_not_be_set_is_tried_again_from_the_home_page(monkeypatch, failures):
    reader, calls = Played([{**mission(1, ['a'], 'coins'), 'short': 'x'}]), []
    right, left = reader.set_tsum, [bingo.Lost('The list of Tsums does not close.')] * failures

    def set_tsum(*args):
        if left:
            raise left.pop()
        right(*args)

    reader.set_tsum, reader.go_to = set_tsum, lambda number: calls.append(f'card {number}')
    monkeypatch.setattr(GameTask.GameTask, 'run_script', lambda self, device, values, function='start', rounds=0: calls.append(function))
    task = BingoTask.BingoTask(executor=SimpleNamespace(scene=None, locale='en_US'), app=None)
    task.config, task.log_info, task.reader = dict(task.default_config), lambda message: None, reader
    if failures > 1:
        with pytest.raises(bingo.Lost):
            task.play_round(None, {}, 25)
        assert calls == ['goHome', 'card 25']
    else:
        assert len(task.play_round(None, {}, 25)) == 1 and reader.did == ['a']
        assert calls == ['goHome', 'card 25', 'start']


def test_the_own_tsum_is_the_same_on_its_orange_background():
    """Below them other backgrounds: four times the same Tsum, three times another costume."""
    own, others = (np.hsplit(row, 7) for row in np.vsplit(cv2.imread(str(SCREENS / 'bingo_heads.png')), 2))
    same = [bingo.same_face(one, other) < bingo.SAME_TSUM for one, other in zip(own, others)]
    assert same == [True] * 4 + [False] * 3
    assert all(bingo.same_face(own[i], others[j]) > bingo.SAME_TSUM for i in range(7) for j in range(7) if i != j)


def test_a_new_tsum_never_gets_the_name_of_another_one(tmp_path):
    heads = np.hsplit(np.vsplit(cv2.imread(str(SCREENS / 'bingo_heads.png')), 2)[1], 7)
    book = bingo.Book(tmp_path)
    assert [book.know(head) for head in heads[:3]] == ['tsum1', 'tsum2', 'tsum3']
    book.tsums.remove('tsum2')
    book._looks.pop('tsum2')
    assert book.know(heads[3]) == 'tsum4' and book.know(heads[2]) == 'tsum3'


def test_a_tsum_that_is_not_in_the_list_is_taken_off_and_another_one_is_chosen(monkeypatch, tmp_path):
    reader = Played([{**mission(1, ['a', 'b'], 'coins'), 'short': 'x'}])
    book = bingo.Book(tmp_path)
    book.missions, book.fits, book.levels = reader.book.missions, {'x': ['a', 'b'], 'y': ['a']}, {'a': 50, 'b': 5}
    book.missions['34'] = [mission(4, ['a', 'c']), {**mission(5, ['a']), 'condition': 'y'}]
    reader.book.forget, reader.book.levels = book.forget, book.levels
    right, calls = reader.set_tsum, []

    def set_tsum(one, name):
        if name == 'a':
            book.forget(name, one['condition'])
            raise bingo.NotThere('The chosen Tsum is not in the list.')
        right(one, name)

    reader.set_tsum, reader.go_to = set_tsum, lambda number: None
    monkeypatch.setattr(GameTask.GameTask, 'run_script', lambda self, device, values, function='start', rounds=0: calls.append(function))
    task = BingoTask.BingoTask(executor=SimpleNamespace(scene=None, locale='en_US'), app=None)
    task.config, task.log_info, task.reader = dict(task.default_config), lambda message: None, reader
    assert task.play_round(None, {}, 25) == [] and calls == ['goHome']  # not played
    assert book.fits == {'x': ['b'], 'y': ['a']} and [m['tsums'] for m in book.missions['34']] == [['c'], ['a']]
    assert len(task.play_round(None, {}, 25)) == 1 and reader.did == ['b']


@pytest.mark.parametrize('level, gained, did', [(50, 5, ['a']), (50, 0, ['a', 'a']), (7, 5, ['a', 'a'])])
def test_the_own_tsum_is_not_set_again(monkeypatch, level, gained, did):
    """Only if it can still get stronger, or if a round didn't count: then it may be another one."""
    reader = Played([{**mission(1, ['a'], 'coins', 1000, 'total'), 'short': 'x'}])
    reader.book.levels = {'a': level}

    def results(number, name, played):
        one = reader.book.missions['25'][0]
        one.setdefault('tries', {}).setdefault(name, []).append(gained)
        return [], [one]

    reader.results = results
    monkeypatch.setattr(GameTask.GameTask, 'run_script', lambda *args, **kwargs: None)
    task = BingoTask.BingoTask(executor=SimpleNamespace(scene=None, locale='en_US'), app=None)
    task.config, task.log_info, task.reader = dict(task.default_config), lambda message: None, reader
    for _ in range(2):
        task.play_round(None, {}, 25)
    assert reader.did == did


@pytest.mark.parametrize('settings, did, rounds', [
    ({}, ['card 25', 'a', 'b'], 2), ({'Bingo Rounds': 1, 'Number Of Bingo Cards': 2}, ['card 25', 'a'], 1),
    ({'Number Of Bingo Cards': 2}, ['card 25', 'a', 'b', 'card 34'], 2),
    ({'Play The Missions': False, 'Number Of Bingo Cards': 2}, ['card 34', 'card 25'], 0),
    ({'Most Stars': 3}, None, 0)])
def test_the_task_plays_the_missions(monkeypatch, settings, did, rounds):
    missions = [{**mission(n, [name], goal), 'short': 'x'} for n, name, goal in
                ((1, 'a', 'coins'), (2, 'b', 'skills'), (3, 'a', 'other'))]
    reader, calls = Played(missions), []
    if not settings.get('Play The Missions', True):
        reader.book.missions.pop('34')  # never read: comes first
    task = BingoTask.BingoTask(executor=SimpleNamespace(scene=None, locale='en_US'), app=None)
    task.config = {**task.default_config, **settings}
    task.log_info = lambda message: None
    monkeypatch.setattr(bingo, 'Reader', lambda *args, **kwargs: reader)

    def play(self, device, values, function='start', rounds=0):
        calls.append(values)
        assert rounds == 1 and values['autoPlayGame']
        raise GameTask.Played()

    monkeypatch.setattr(GameTask.GameTask, 'run_script', play)
    values = {'autoPlayGame': False, 'unlockLevelHoursWait': 2, 'bonusCoin': False, 'bonus5to4': False}
    if did is None:
        with pytest.raises(Exception, match='No bingo card fits'):
            task.run_script(None, values)
        return
    result = task.run_script(None, values)
    assert reader.did == did and len(calls) == rounds
    if rounds == 2:
        assert result == 'Bingo: 2 rounds played, 2 missions finished.'
        assert all(c['bonusTime'] for c in calls)  # each mission in one round
        assert [(c['bonusCoin'], c['bonus5to4'], c['unlockLevelHoursWait']) for c in calls] == [
            (True, True, 2), (False, True, 0)]


def test_a_tsum_is_set_on_another_card(tmp_path, monkeypatch):
    reader, did = bingo.Reader(None, bingo.Book(tmp_path), None, log=lambda message: None), []
    reader.book.cards = [{'number': n} for n in (3, 6, 7, 26)]
    fits = lambda *names: [{**mission(1, list(names)), 'cell': [208, 665]}]
    reader.book.missions = {'3': fits('a'), '6': fits('b'), '7': fits('z'), '26': fits('a', 'z'), '99': fits('gone')}
    assert reader.elsewhere(6) == {'a': 3, 'z': 7}  # the nearest card
    monkeypatch.setattr(reader, 'known', lambda n: did.append(n) or reader.book.missions[str(n)])
    monkeypatch.setattr(reader, 'go_to', did.append)

    def set_tsum(m, name):
        did.append(name)
        reader.own = name

    monkeypatch.setattr(reader, 'set_tsum', set_tsum)
    reader.borrow(6, 'z')
    reader.borrow(6, 'z')  # still set
    assert did == [7, 'z', 6]

    def finished(n):
        reader.book.missions[str(n)] = []
        return []

    monkeypatch.setattr(reader, 'known', finished)
    with pytest.raises(bingo.Lost):  # after a look at both cards
        reader.borrow(6, 'a')
    assert not reader.book.missions['3'] and not reader.book.missions['26']


def test_strong_tsums_are_recognized(tmp_path):
    book = bingo.Book(tmp_path)
    sheet = cv2.imread(str(Path(bingo.__file__).parent / 'bingo_best.png'))
    strong = json.loads((Path(bingo.__file__).parent / 'bingo_best.json').read_text(encoding='utf-8'))
    heads = np.hsplit(sheet, len(strong))
    level = np.zeros((55, heads[0].shape[1], 3), np.uint8)
    names = [book.know(np.vstack([head, level])) for head in heads]
    assert len(set(names)) == len(strong) and book.best() == {name: good for name, (_, good) in zip(names, strong)}


def test_a_strong_tsum_comes_first():
    combo = {**mission(1, ['a', 'b'], 'combo'), 'amount': 200, 'scope': 'one_play'}
    assert bingo.plan([combo], {'a': 50, 'b': 30})[0] == 'a'
    assert bingo.plan([combo], {'a': 50, 'b': 30}, {}, {'b': {'combo': 300}})[0] == 'b'
    assert bingo.plan([combo], {'a': 50, 'b': 30}, {}, {'b': {'combo': 170}})[0] == 'a'
    assert bingo.plan([{**combo, 'tries': {'b': [90, 95]}}], {'a': 50, 'b': 30}, {}, {'b': {'combo': 300}})[0] == 'a'


def test_a_mission_for_any_tsum_gets_a_strong_one_of_another_card():
    """250 combos were tried with the Tsum that was set, which has a slow skill."""
    combo = {**mission(1, [], 'combo'), 'amount': 250, 'scope': 'one_play', 'condition': ''}
    strong, away = {'z': {'combo': 300}, 'y': {'tsums': 1300}}, {'z': 2, 'y': 2}
    assert bingo.plan([combo], {}, {}, strong, away) == ('z', [combo])
    assert bingo.plan([combo], {}, {}, strong, {'y': 2}) == (None, [combo])  # can't be set, or isn't good at this
    failed = {**combo, 'tries': {'z': [60, 62, 61]}}
    assert bingo.plan([failed], {}, {}, strong, away) == (None, [failed])
    other = {**combo, 'condition': 'blue', 'tsums': ['a']}
    assert bingo.plan([other], {'a': 50}, {}, strong, away)[0] == 'a'  # not allowed here


@pytest.mark.parametrize('blurred, asked', [(0, 0), (2, 0), (9, 1)])
def test_a_mission_is_looked_at_again_before_the_ai_is_asked(monkeypatch, blurred, asked):
    """The usual pictures are smaller than the screen: small digits are blurred, however often they are looked at."""
    frame, sheets, looks = np.zeros((1920, 1080, 3), np.uint8), [], []
    answer = {'number': 6, 'amount': 16500, 'progress': 11192}
    page = bingo.Reader(None, None, None, sleep=lambda seconds: None, log=lambda text: None)
    page.tap, page.wait = lambda *a: None, lambda *a, **k: frame
    page.device = SimpleNamespace(screencap=lambda: frame)  # the full size, nothing else is asked for
    page.questions = lambda pictures, *a, **k: sheets.append(pictures) or [answer]
    monkeypatch.setattr(bingo, 'is_mission', lambda frame: True)
    monkeypatch.setattr(bingo, 'from_table', lambda card, box: looks.append(card) or (answer if len(looks) > blurred else None))
    assert page.ask_missions(32, frame, [[206, 1168]]) == [answer] and len(sheets) == asked


def test_a_goal_that_was_nearly_reached_is_tried_much_longer():
    """14 of 15 score bubbles, then 12, 10 and 10: one more unlucky round and it was given up."""
    bubbles = {**mission(1, ['a'], 'score_bombs', 15), 'scope': 'one_play'}
    chance = lambda *results: bingo.chance({**bubbles, 'tries': {'a': list(results)}}, 'a', 50)
    assert chance(14, 12, 10, 10, 10) > bingo.HOPELESS and chance(14, *[10] * 15) > bingo.HOPELESS
    assert chance(14, *[10] * 40) == 0  # but not forever
    assert chance(9, 8, 10) == 0


def test_a_lost_reader_starts_from_the_home_page(monkeypatch):
    reader, calls = Played([{**mission(1, ['a'], 'coins'), 'short': 'x'}]), []
    right = reader.results

    def results(*args):
        if 'goHome' not in calls:
            raise bingo.Lost('Could not open the bingo cards.')
        return right(*args)

    def play(self, device, values, function='start', rounds=0):
        calls.append(function)
        if rounds:
            raise GameTask.Played()

    reader.results = results
    monkeypatch.setattr(GameTask.GameTask, 'run_script', play)
    monkeypatch.setattr(bingo, 'Reader', lambda *args, **kwargs: reader)
    task = BingoTask.BingoTask(executor=SimpleNamespace(scene=None, locale='en_US'), app=None)
    task.config, task.log_info = dict(task.default_config), lambda message: None
    assert task.run_script(None, {'autoPlayGame': False}) == 'Bingo: 1 rounds played, 1 missions finished.'
    assert calls == ['start', 'goHome']


def test_a_tsum_whose_skill_makes_the_long_chain_comes_first():
    """40 of one kind hardly ever lie on the board, but Elsa's ice counts as one chain."""
    mission = {'number': 17, 'goal': 'chain', 'amount': 40, 'scope': 'one_play', 'progress': 0, 'condition': 'princess', 'tsums': ['a', 'b'],
               'done': False}
    assert bingo.plan([mission], {'a': 50, 'b': 6})[0] == 'a'
    assert bingo.plan([mission], {'a': 50, 'b': 6}, {'b': 'elsa'})[0] == 'b'
    assert bingo.plan([{**mission, 'tries': {'b': [15]}}], {'a': 50, 'b': 6}, {'b': 'elsa'})[0] == 'b'  # once is bad luck
    assert bingo.plan([{**mission, 'tries': {'b': [15, 14, 15, 16]}}], {'a': 50, 'b': 6}, {'b': 'elsa'})[0] == 'a'  # it didn't work
