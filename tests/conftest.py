import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
if os.name == "nt" and os.environ["QT_QPA_PLATFORM"] == "offscreen":
    os.environ.setdefault("QT_QPA_FONTDIR", str(Path(os.environ["WINDIR"]) / "Fonts"))


import pytest
from PySide6.QtGui import QFont, QFontDatabase


@pytest.fixture(scope="session", autouse=True)
def available_font(qapp):
    if sys.platform == "darwin" and qapp.platformName() == "offscreen":
        families = QFontDatabase.families()
        qapp.setFont(QFont("Helvetica Neue" if "Helvetica Neue" in families else families[0], 11))
