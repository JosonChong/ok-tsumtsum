import os

from ok import BaseTask, Icon

from src.robotmon.host import Host
from src.tasks.GameTask import STORAGE


class HeartReportTask(BaseTask):
    """The original settings page's "Export HTML (Excel)" button."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = 'Heart Sender Report'
        self.description = 'Opens a table of who sent you hearts (needs "Record Sender" on).'
        self.icon = Icon.PEOPLE

    def run(self):
        folder = STORAGE / 'tsum_record'
        if not (folder / 'record.txt').exists():
            raise Exception('Nothing recorded yet. Turn on "Record Sender" and "Receive Hearts One By One" first.')
        message = Host(None, STORAGE, log=self.log_info).run('genRecordTable()')
        report = max(folder.glob('recordTable_*.html'), key=lambda p: p.stat().st_mtime, default=None)
        if report is None:
            raise Exception(message)
        self.log_info(f'Report: {report}')
        os.startfile(report)
