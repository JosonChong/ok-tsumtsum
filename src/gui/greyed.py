"""Greys out settings that do nothing because of how another one is set: a task lists them in `only_with`."""
from ok.ui.qt.tasks.config_form import ConfigForm
from PySide6.QtWidgets import QGraphicsOpacityEffect


class Greying:
    """Added to the form that shows a task's settings; ok-script can only hide rows, not grey them out."""

    def _init_config_content(self, task, *args):
        super()._init_config_content(task, *args)
        for other in {other for other, _ in getattr(task, 'only_with', {}).values()}:
            self.config_widget_by_key[other].value_changed.connect(self.grey_out)
        self.grey_out()

    def update_config(self):
        super().update_config()
        self.grey_out()

    def grey_out(self, *_):
        for name, (other, value) in getattr(self.task, 'only_with', {}).items():
            row, used = self.config_widget_by_key[name], self.config.get(other) == value
            row.setEnabled(used)
            row.setGraphicsEffect(None if used else QGraphicsOpacityEffect(row, opacity=0.4))


def install():
    if Greying not in ConfigForm.__mro__:
        ConfigForm.__bases__ = (Greying, *ConfigForm.__bases__)
