"""The parts of the Tsum Tsum task, to run on their own."""
import re

from ok import Icon

from src.tasks.GameTask import (BETTER, COINS, MAX_RESTARTS, MEMORY, MINUTES, OVERRIDE, ROUNDS, STUCK_MINUTES, UNLOCK,
                                GameTask)

HEARTS = ('receiveHeartsOneByOne', 'receiveAllHearts', 'sendHeartsAuto')
PULLS = 'Number Of Tsums To Pull'
TEN = 'Buy 10 At Once'
BOX = 'Box'
BOXES = {'Selected By The Game': '', 'Premium Box': 'premium', 'Premium Box+': 'premium_plus',
         'Happiness Box': 'happiness', 'Event Box': 'event', 'Second Event Box': 'event2'}


class PlayTask(GameTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = 'Play Game'
        self.description = 'Only plays, no hearts.'
        self.icon = Icon.GAME
        self.add_settings('play')
        self.add_setting(BETTER, True, 'Recognizes the Tsums better and makes chains as long as possible. '
                         'Also recognizes your own Tsum: one with a script of its own (see the page Tsums) ignores '
                         'Skill Type. Off = the original way, with Maximum Chain Number.')
        self.add_setting(OVERRIDE, False, 'Uses the Skill Type above even for a Tsum that has a script or a Skill Type of '
                         'its own on the page Tsums.')
        self.move_after(OVERRIDE, 'Skill Type')
        self.move_after(BETTER)  # some others depend on it
        self.add_setting(UNLOCK, False, 'With Better Playing: when the results of a round show a locked level. '
                         'Costs coins. Then Unlock Level every hours can be 0.')
        self.only_with = {'Pause When Calculating': (BETTER, False), 'Maximum Chain Number': (BETTER, False),
                          UNLOCK: (BETTER, True)}
        self.add_setting(STUCK_MINUTES, 20, 'No progress for this long. The game closing, freezing or '
                         'not responding is noticed sooner. 0 = off, also for those. Works while playing.')
        self.add_setting(MAX_RESTARTS, 3, 'Then the task stops and alerts you.')
        self.add_setting(MEMORY, 6, 'BlueStacks uses more graphics memory after every round, until the graphics card '
                         'crashes. Restarts it between two rounds at this much. 0 = off.')
        self.add_setting(ROUNDS, 0, 'Stops and tells you after this many. 0 = no limit.')
        self.add_setting(MINUTES, 0, 'Plays the round to its end first. 0 = no limit.')
        self.add_setting(COINS, 0, 'Looks at your coins before each round. 0 = no limit.')

    def run(self):
        self.run_game({**self.script_settings(), **dict.fromkeys(HEARTS, False), 'autoPlayGame': True})


class HeartsTask(GameTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = 'Hearts'
        self.description = 'Only receives and sends hearts, until you stop it.'
        self.icon = Icon.PEOPLE
        self.add_settings('hearts')

    def run(self):
        values = self.script_settings()
        if not any(values[key] for key in HEARTS):
            raise Exception('Receiving and sending hearts are all turned off in the settings of this task.')
        self.run_game({**values, 'autoPlayGame': False})


class PullTask(GameTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = 'Pull Tsums'
        self.description = ('Spends coins: keeps buying one box in the store until it is sold out, coins run out '
                            'or you stop it.')
        self.icon = Icon.SYNC
        self.add_setting(BOX, 'Selected By The Game', 'An event box is any box that is not one of the three regular ones. '
                         'The second one is for when the store has two, from the left. Never buys from another box.', BOXES)
        self.add_setting(PULLS, 0, 'Stops after this many. 0 = no limit.')
        self.add_setting(TEN, True, 'Where the store offers it (300,000 coins). Off = one at a time.')

    def run(self):
        # Not playing, so the check for a stuck game must be off; pullTsums() notices that itself.
        result = self.run_game({**self.script_settings(), 'autoPlayGame': False,
                                'pullLimit': max(int(self.config.get(PULLS)), 0),
                                'pullBox': BOXES[self.config.get(BOX)],
                                'pullTen': bool(self.config.get(TEN))}, 'pullTsums')
        self.alert(self.translated(result))

    def translated(self, result):
        found = re.fullmatch(r'Pulling finished: (.*) Pulled (\d+)\.', result)
        if not found:
            return result
        return self.tr('Pulling finished: {reason} Pulled {count}.').format(reason=self.tr(found[1]), count=found[2])
