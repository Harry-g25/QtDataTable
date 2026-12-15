"""Run the design study checks with python -m pytest docs/previews."""

import os
import sys
from collections.abc import Iterator
from itertools import permutations
from pathlib import Path

import pytest
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot
from widgets import DEFAULT_RIBBON, WidgetPreview

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture
def preview(qtbot: QtBot, tmp_path: Path) -> Iterator[WidgetPreview]:
    original = QApplication.font()
    try:
        if sys.platform == "darwin" and QApplication.platformName() == "offscreen":
            # The offscreen plugin defaults to the missing "Sans Serif" alias.
            QApplication.setFont(QFont("Helvetica Neue", 11))
        widget = WidgetPreview(tmp_path, ribbon=())
        qtbot.addWidget(widget)
        widget.show()
        yield widget
    finally:
        QApplication.setFont(original)


def test_all_ribbon_layouts(preview: WidgetPreview, qtbot: QtBot) -> None:
    controls = {"search": preview.search, "filters": preview.filters, "columns": preview.columns}
    for size in range(4):
        for order in permutations(DEFAULT_RIBBON, size):
            preview.set_ribbon(order)
            QApplication.processEvents()
            assert (preview.table.y() > 0) == bool(order)
            visible = [key for key, widget in controls.items() if widget.isVisible()]
            assert tuple(sorted(visible, key=lambda key: controls[key].x())) == order
            assert preview.panel.isVisible() == ("filters" in order)
            assert preview._find.isEnabled() == ("search" in order)
    preview.set_ribbon([])
    qtbot.waitUntil(lambda: preview.table.y() == 0)


def test_restore_controls_with_live_data(preview: WidgetPreview) -> None:
    preview.set_ribbon(DEFAULT_RIBBON)
    preview.search.setText("Engineering")
    preview.status.setCurrentText("In Progress")
    preview.apply_button.click()
    preview.table.select_row("J-1025")
    preview.filters.click()
    for key in DEFAULT_RIBBON:
        preview.remove_ribbon_item(key)
    assert preview.ribbon == ()
    assert preview.table.get_row_ids("visible") == ["J-1025"]
    for key in DEFAULT_RIBBON:
        preview.add_ribbon_item(key)
    assert preview.ribbon == DEFAULT_RIBBON
    assert not preview.panel.isVisible()
    preview.filters.click()
    assert preview.panel.isVisible()
    assert preview.search.text() == "Engineering"
    assert preview.status.currentText() == "In Progress"
    assert preview.table.get_selected_ids() == ["J-1025"]


def test_bad_configuration_leaves_ribbon_unchanged(preview: WidgetPreview) -> None:
    preview.set_ribbon(["columns"])
    for invalid in (["search", "search"], ["theme"], ["compact"]):
        with pytest.raises(ValueError):
            preview.set_ribbon(invalid)  # type: ignore[arg-type]
        assert preview.ribbon == ("columns",)
        assert preview.columns.isVisible()
