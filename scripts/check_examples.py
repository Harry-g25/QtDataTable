"""Start every runnable example with offscreen Qt in a fresh process."""

import os
import runpy
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def launch(path: Path) -> None:
    from PySide6 import QtCore, QtWidgets

    from qtdatatable import DataTable

    class SmokeApplication(QtWidgets.QApplication):
        def exec(self) -> int:
            tables = [w for w in self.allWidgets() if isinstance(w, DataTable)]
            if not tables or not any(t.isVisible() for t in tables):
                raise AssertionError("Example must show a table")

            def check():
                if any(t._loads.request is not None for t in tables):
                    QtCore.QTimer.singleShot(20, check)
                    return
                failed = any(t._status_state == "error" for t in tables)
                self.closeAllWindows()
                self.exit(int(failed))

            QtCore.QTimer.singleShot(50, check)
            result = super().exec()
            if result:
                raise RuntimeError("Example reported a load error")
            return result

    QtWidgets.QApplication = SmokeApplication
    # Never write to a developer's actual example preferences.
    settings = QtCore.QSettings
    QtCore.QSettings = lambda *args: settings("test.ini", settings.Format.IniFormat)
    runpy.run_path(str(path), run_name="__main__")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        launch(Path(sys.argv[1]))
    else:
        for example in sorted(EXAMPLES.glob("*.py")):
            if "__main__" not in example.read_text(encoding="utf-8"):
                continue
            with TemporaryDirectory() as tmp:
                process = subprocess.run(
                    [sys.executable, __file__, str(example)],
                    capture_output=True,
                    timeout=45,
                    cwd=tmp,
                    env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
                )
                if process.returncode or b"Traceback" in process.stderr:
                    sys.stderr.buffer.write(process.stderr)
                    raise SystemExit(f"Example failed: {example.name}")
            print(f"Opened {example.name}")
