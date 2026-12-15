"""Opt-in, per-widget persistence of the JSON view-state contract."""

import json
from typing import TYPE_CHECKING

from PySide6.QtCore import QCoreApplication, QEvent, QObject, QSettings, QTimer
from shiboken6 import isValid

if TYPE_CHECKING:
    from .table import DataTable


class Preferences(QObject):
    def __init__(self, table: "DataTable", settings: QSettings, key: str) -> None:
        super().__init__(table)
        self.table = table
        self.settings = settings
        self.key = key
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(200)
        self.timer.timeout.connect(self.save)
        header = table._view.horizontalHeader()
        for signal in (
            header.sectionMoved,
            header.sectionResized,
            header.geometriesChanged,
            table._proxy.view_changed,
        ):
            signal.connect(self.schedule)
        table.installEventFilter(self)
        app = QCoreApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.save)

    def schedule(self) -> None:
        if isValid(self.settings):
            self.timer.start()

    def save(self) -> None:
        self.timer.stop()
        if not isValid(self.settings):
            return
        try:
            value = json.dumps(self.table.get_view_state(), ensure_ascii=False)
        except (ValueError, TypeError) as error:
            self.table.set_status("error", message=str(error))
            return
        self.settings.setValue(self.key, value)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() in (QEvent.Type.Hide, QEvent.Type.Close):
            self.save()
        return False
