"""Record actual Qt widget states for the guide and README."""

import os
import sys
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from PIL import Image
from PySide6.QtCore import QBuffer, QIODevice, QSettings
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from qtdatatable import DataTable

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "docs" / "assets"
sys.path.insert(0, str(ROOT / "examples"))
from business_table import COLUMNS, ROWS  # noqa: E402
from pagination import register  # noqa: E402
from spreadsheet import make_sheet  # noqa: E402


def main() -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("QT_SCALE_FACTOR", "2")
    app = QApplication([])
    if sys.platform == "darwin":
        app.setFont(QFont("Helvetica Neue", 11))
    table = DataTable(columns=COLUMNS, data=ROWS, row_key="job", theme="light", show_row_count=True)
    table.resize(1060, 342)
    table.show_total("value")
    table.sort_by("due")
    table.show()
    frames = []
    times = []

    def capture(duration: int, name: str | None = None) -> None:
        app.processEvents()
        app.processEvents()
        view = table.grab()
        if name:
            assert view.save(str(ASSETS / name))
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        assert view.save(buffer, "PNG")
        frames.append(Image.open(BytesIO(buffer.data().data())))
        times.append(duration)

    capture(1600, "register-light.png")
    for text in ("m", "me", "mer", "meri"):
        table.search(text)
        capture(250 if text != "meri" else 1350)
    table.clear_search()
    capture(600)
    table.sort_by("value", False)
    capture(1200)
    table.select_row("J-1025")
    capture(1200)
    table.set_theme("dark")
    capture(2300, "register-dark.png")
    frames[0].save(
        ASSETS / "register.gif", save_all=True, append_images=frames[1:], duration=times, loop=0
    )
    table.close()
    with TemporaryDirectory() as tmp:
        stock = make_sheet(QSettings(str(Path(tmp) / "view.ini"), QSettings.Format.IniFormat))
        stock.set_theme("light")
        stock.show()
        stock.select_cells(1, "location", 2, "quantity")
        stock.paste("Shelf A\t5\nShelf C\t15")
        jobs, pages = register(Path(tmp) / "history.sqlite")
        jobs.set_theme("light")
        jobs.show()
        deadline = monotonic() + 5
        while pages.current is None:
            app.processEvents()
            if monotonic() >= deadline:
                raise TimeoutError("First page did not load")
        for widget, name in [(stock, "stock.png"), (jobs, "pagination.png")]:
            app.processEvents()
            assert widget.grab().save(str(ASSETS / name))
            widget.close()


if __name__ == "__main__":
    main()
