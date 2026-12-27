from ok import Icon

from src.tasks.GameTask import CHINESE_LOGS, DISCORD, GameTask


class TsumTask(GameTask):
    """Playing and hearts together, as Robotmon's script does it. Shows the settings that all tasks use."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = 'Tsum Tsum'
        self.description = ('Plays, and handles hearts in between, with the settings of Play Game and Hearts. '
                            'The settings here apply to all tasks.')
        self.icon = Icon.GAME
        self.add_settings('general')
        self.add_setting(CHINESE_LOGS, False, 'The log of the script in Traditional Chinese.')
        self.add_setting(DISCORD, '', 'Restarts and errors are posted there. Keep it private. Empty = off.')

    def run(self):
        self.run_game(self.script_settings())
