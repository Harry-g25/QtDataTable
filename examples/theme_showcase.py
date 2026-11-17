from PySide6.QtWidgets import QApplication, QComboBox, QVBoxLayout, QWidget

from qtdatatable import DataTable, ThemeConfig

if __name__ == "__main__":
    app = QApplication([])
    window = QWidget()
    window.setWindowTitle("QtDataTable themes")
    layout = QVBoxLayout(window)
    picker = QComboBox()
    picker.setAccessibleName("Table theme")
    picker.addItems(["Auto", "Light", "Dark", "System", "Compact", "Custom"])
    layout.addWidget(picker)
    table = DataTable(
        window,
        columns=[
            {"key": "team", "title": "Team", "stretch": True},
            {"key": "status", "title": "Status", "type": "badge", "width": 160},
        ],
        data=[["Engineering", "Completed"], ["Finance", "Pending"], ["Operations", "In Progress"]],
        alternating_rows=True,
    )
    layout.addWidget(table)
    themes = (
        ThemeConfig(),
        ThemeConfig(mode="light"),
        ThemeConfig(mode="dark"),
        ThemeConfig(mode="system"),
        ThemeConfig(density="compact"),
        ThemeConfig(
            mode="light",
            header_background="#e0f0ee",
            selected="#d1ece5",
            hovered="#edf8f3",
            density="comfortable",
            font_size=11,
        ),
    )
    picker.currentIndexChanged.connect(lambda index: table.set_theme(themes[index]))
    window.resize(520, 320)
    window.show()
    raise SystemExit(app.exec())
