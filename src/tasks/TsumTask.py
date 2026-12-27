from ok import Icon

from src.tasks.GameTask import CHINESE_LOGS, DISCORD, REWARDS, GameTask


class TsumTask(GameTask):
    """Playing and hearts together, as the original script does it. Shows the settings that all tasks use."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = 'Tsum Tsum'
        self.description = ('Plays, and handles hearts in between, with the settings of Play Game and Hearts. '
                            'The settings here apply to all tasks.')
        self.icon = Icon.GAME
        self.add_settings('general')
        self.add_setting(REWARDS, True, "Today's missions and those of events, when a task starts and every 3 hours. "
                         'The game puts them into the mailbox, Receive All Hearts takes them out.')
        self.add_setting(CHINESE_LOGS, False, 'The log of the script in Traditional Chinese.')
        self.add_setting(DISCORD, '', 'Restarts and errors are posted there. Keep it private. Empty = off.')

    def run(self):
        self.run_game(self.script_settings())
