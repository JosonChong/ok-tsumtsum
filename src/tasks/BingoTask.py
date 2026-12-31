"""Reads bingo cards and which Tsums fit their missions, and plays those missions."""
from ok import Icon

from src.game import ai, bingo
from src.tasks.GameTask import STORAGE, GameTask, Played
from src.tasks.SingleTasks import HEARTS

REWARD, HARDEST, ORDER, COUNT = 'Bingo Reward', 'Most Stars', 'Order Of Cards', 'Number Of Bingo Cards'
PLAY, LIMIT, BUY = 'Play The Missions', 'Bingo Rounds', 'Items For Missions'
MAX_LEVEL = 50
REWARDS = {'Skill Ticket': 'skill_ticket', 'Premium Ticket': 'premium_ticket', 'Happiness Ticket': 'happiness_ticket',
           'A Tsum': 'tsum', 'All Rewards': 'all'}
ORDERS = {'Easy Ones First': 'easy', 'Hard Ones First': 'hard', 'By Number': 'number'}
LANGUAGES = {'zh_TW': 'Traditional Chinese', 'zh_HK': 'Traditional Chinese', 'zh': 'Simplified Chinese', 'ja': 'Japanese'}


def language(locale):
    name = locale.name() if hasattr(locale, 'name') else str(locale)
    return LANGUAGES.get(name) or LANGUAGES.get(name[:2], 'English')


class BingoTask(GameTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = 'Bingo Missions'
        self.description = ('Reads your bingo cards, chooses Tsums that fit the missions and plays them. See the '
                            'page Bingo. Only cards newer than this app need Claude Code, signed in.')
        self.icon = Icon.APPLICATION
        self.add_setting(REWARD, 'Skill Ticket', 'Only cards that give this.', REWARDS)
        self.add_setting(HARDEST, 5, 'Skips cards with more stars.')
        self.add_setting(ORDER, 'Easy Ones First', 'Which card comes first.', ORDERS)
        self.add_setting(COUNT, 1, 'Goes on with the next card when nothing is left that the app can play. The others '
                         'keep their progress.')
        self.add_setting(PLAY, True, 'Changes your own Tsum. Off = only reads the cards, a few minutes each.')
        self.add_setting(LIMIT, 10, 'Stops after this many. 0 = no limit.')
        self.add_setting(BUY, True, 'Also buys the item that helps with a mission, with coins: +Score, +Coin, +Exp, '
                         '+Bubble, +Time or 5>4. The others are as set in Play Game.')

    def run(self):
        result = self.run_game({**self.script_settings(), **dict.fromkeys(HEARTS, False), 'autoPlayGame': False,
                                'collectRewards': False})
        if result:
            self.alert(result)

    def run_script(self, device, values, function='start', rounds=0):
        self.reader = bingo.Reader(device, bingo.Book(STORAGE / 'bingo'), ai.ask, sleep=self.sleep, log=self.log_info,
                                   language=language(self.executor.locale))
        if not bingo.is_cards(self.reader.look()):
            super().run_script(device, values, 'goHome')
        play, played, finished = self.config.get(PLAY), 0, 0
        chosen = self.choose(self.reader.cards(), unread_first=not play)
        if not chosen:
            raise Exception('No bingo card fits the settings of this task.')
        for number in chosen[:max(self.config.get(COUNT), 1)]:
            if not play:
                self.reader.read_missions(number)
                continue
            if 0 < self.config.get(LIMIT) <= played:
                break
            self.reader.known(number)
            while not 0 < self.config.get(LIMIT) <= played:
                done = self.play_round(device, values, number)
                if done is None:
                    break
                played += 1
                values = {**values, 'unlockLevelHoursWait': 0}  # that was done before the first round
                finished += len(done)
                if not self.reader.book.missions[str(number)]:
                    break
        self.reader.close()
        if not play:
            return self.tr('Read {count} bingo cards. See the page Bingo.').format(
                count=min(len(chosen), max(self.config.get(COUNT), 1)))
        return self.tr('Bingo: {rounds} rounds played, {missions} missions finished.').format(rounds=played,
                                                                                            missions=finished)

    def choose(self, cards, unread_first):
        cards = bingo.choose(cards, self.reader.book.missions if unread_first else {}, REWARDS[self.config.get(REWARD)],
                             self.config.get(HARDEST), ORDERS[self.config.get(ORDER)])
        return [card['number'] for card in cards]

    def play_round(self, device, values, number):
        """With the Tsum that gets the most done. Returns the missions it finished, None: there is nothing to play."""
        reader, book = self.reader, self.reader.book
        choice = bingo.plan(book.missions[str(number)], book.levels, book.scripts(), book.best(),
                            reader.elsewhere(number))
        if choice is None:
            self.log_info(f'Nothing is left on bingo card {number} that the app can play')
            return None
        name, missions = choice
        numbers = [m['number'] for m in missions]
        self.log_info(f'Playing for missions {numbers} of bingo card {number} with {name or "your own Tsum"}, '
                      f'level {book.levels.get(name, "?")}')
        # Setting it once more takes 4 seconds, but shows whether its level is higher now.
        if name and not (name == reader.own and book.levels.get(name) == MAX_LEVEL):
            fits = [m for m in [*missions, *book.missions[str(number)]] if name in m['tsums']]
            choose = lambda: reader.set_tsum(fits[0], name) if fits else reader.borrow(number, name)
            for again in (False, True):
                try:
                    choose()
                    break
                except bingo.Lost as e:
                    if again and not isinstance(e, bingo.NotThere):
                        raise
                    self.log_info(f'{e} Trying again from the home page')
                    super().run_script(device, values, 'goHome')
                    reader.place = None  # it can be another card now
                    reader.go_to(number)
                    if isinstance(e, bingo.NotThere):
                        return []  # nothing played, the next choice is another one
        reader.close()
        items = {bingo.ITEMS[m['goal']]: True for m in missions if m['goal'] in bingo.ITEMS and self.config.get(BUY)}
        if self.config.get(BUY) and any(m['scope'] == 'one_play' for m in missions):
            items['bonusTime'] = items['bonus5to4'] = True
        if any(bingo.STYLES[m['goal']] == 'exact' for m in missions):
            # The others could change the number of coins.
            items = {item: item in ('bonusTime', 'bonus5to4') and self.config.get(BUY) for item in bingo.ALL_ITEMS}
        wanted = {**values, **items, 'autoPlayGame': True, 'atHome': True, 'clearBubbles': True,
                  'aims': bingo.aims(missions, book.best().get(name))}
        try:
            super().run_script(device, wanted, rounds=1)
        except Played:
            pass
        try:
            done, again = reader.results(number, name, numbers)
        except bingo.Lost as e:  # something new was in the way: once more from the home page
            self.log_info(f'{e} Trying again from the home page')
            super().run_script(device, values, 'goHome')
            done, again = reader.results(number, name, numbers)
        self.log_info('Finished: ' + (', '.join(f"{m['number']} ({m['short']})" for m in done) or 'none'))
        if not done and not any(m['tries'][name or 'own'][-1] > 0 for m in again):
            reader.own = None  # nothing counted: is it still set?
        for m in again:
            self.log_info(f"{m['number']} ({m['short']}): {m['progress']:,} / {m['amount']:,}")
        return done
