version = "dev"

config = {
    'debug': False,
    'gui': {
        'type': 'qt',
        'window_size': {'width': 1100, 'height': 800, 'min_width': 600, 'min_height': 450},
    },
    'config_folder': 'configs',
    'gui_icon': 'icons/icon.png',
    'gui_title': 'ok-tsumtsum',
    'version': version,
    # Emulators only. No 'packages': the tasks open the Japanese or international game themselves,
    # depending on its "Japan Version" setting.
    'adb': {},
    'start_timeout': 180,
    'screenshots_folder': 'screenshots',
    'wait_until_settle_time': 0.3,
    'custom_tabs': [['src.gui.TsumTab', 'TsumTab'], ['src.gui.BingoTab', 'BingoTab']],
    'onetime_tasks': [
        ['src.tasks.TsumTask', 'TsumTask'],
        ['src.tasks.SingleTasks', 'PlayTask'],
        ['src.tasks.SingleTasks', 'HeartsTask'],
        ['src.tasks.SingleTasks', 'PullTask'],
        ['src.tasks.BingoTask', 'BingoTask'],
        ['src.tasks.HeartReportTask', 'HeartReportTask'],
        ['ok', 'DiagnosisTask'],
    ],
}
