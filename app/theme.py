"""Colori, stile e font di Xelo."""
import re
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase

PALETTES = {
    "dark": {"bg": "#0b0b0c", "side": "#000000", "card": "#141416", "field": "#0b0b0c",
             "border": "#252529", "text": "#f5f5f7", "muted": "#8e8e93", "accent": "#ffffff",
             "on_accent": "#000000", "hover": "#1c1c1f", "accent_hover": "#dcdce0"},
    "light": {"bg": "#f5f5f7", "side": "#ffffff", "card": "#ffffff", "field": "#f5f5f7",
              "border": "#e2e2e7", "text": "#111113", "muted": "#6e6e73", "accent": "#000000",
              "on_accent": "#ffffff", "hover": "#ececf0", "accent_hover": "#2c2c2e"},
}
current = dict(PALETTES["dark"])

QSS = """
* { color: %(text)s; font-size: 14px; }
#window, #page, QScrollArea, QStackedWidget { background: %(bg)s; border: none; }
QDialog, QMessageBox { background: %(bg)s; }
QToolTip { background: %(card)s; color: %(text)s; border: 1px solid %(border)s; padding: 6px; }
#side { background: %(side)s; border-right: 1px solid %(border)s; }
#brand { font-size: 23px; font-weight: 800; }
#title { font-size: 28px; font-weight: 800; }
#big { font-size: 34px; font-weight: 800; }
#lead { font-size: 16px; color: %(muted)s; }
#muted { color: %(muted)s; }
#small { color: %(muted)s; font-size: 12px; }
#section { color: %(muted)s; font-size: 11px; font-weight: 800; padding: 10px 4px 0 4px; }
#cardtitle { font-size: 15px; font-weight: 800; }
#rowtitle { font-weight: 600; }
#droptitle { font-size: 16px; font-weight: 800; }
#line { background: %(border)s; border: none; }
#nav { text-align: left; padding: 12px 14px; border: none; border-radius: 12px;
       background: transparent; color: %(muted)s; font-weight: 600; }
#nav:hover { background: %(hover)s; color: %(text)s; }
#nav:checked { background: %(accent)s; color: %(on_accent)s; }
#card, #status { background: %(card)s; border: 1px solid %(border)s; border-radius: 18px; }
#card QLabel, #drop QLabel, #status QLabel { background: transparent; }
QPushButton { background: %(hover)s; border: 1px solid %(border)s; border-radius: 17px;
              min-height: 20px; padding: 6px 18px; font-weight: 600; }
QPushButton:hover { border-color: %(accent)s; }
QPushButton:pressed { background: %(border)s; }
QPushButton:disabled { color: %(muted)s; border-color: %(border)s; background: transparent; }
#primary { background: %(accent)s; color: %(on_accent)s; border: none; border-radius: 16px;
           font-weight: 800; font-size: 15px; min-height: 24px; padding: 14px 34px; }
#primary:hover { background: %(accent_hover)s; }
#primary:pressed { padding-top: 16px; padding-bottom: 12px; }
#primary:disabled { background: %(hover)s; color: %(muted)s; }
#ghost { background: transparent; border: none; color: %(muted)s; }
#ghost:hover { color: %(text)s; background: %(hover)s; }
#danger:hover { border-color: #ff453a; color: #ff453a; }
#result:checked { background: %(accent)s; color: %(on_accent)s; border-color: %(accent)s; }
#segmented { background: %(field)s; border: 1px solid %(border)s; border-radius: 19px; }
#segment { background: transparent; border: none; border-radius: 15px; min-height: 18px;
           padding: 6px 16px; color: %(muted)s; }
#segment:hover { color: %(text)s; }
#segment:checked { background: %(accent)s; color: %(on_accent)s; }
#choice { text-align: left; padding: 14px 18px; border-radius: 14px; }
#choice:checked { background: %(accent)s; color: %(on_accent)s; border-color: %(accent)s; }
QComboBox { background: %(field)s; border: 1px solid %(border)s; border-radius: 12px;
            padding: 8px 14px; min-width: 230px; min-height: 20px; }
QComboBox:hover { border-color: %(muted)s; }
QComboBox::drop-down { border: none; width: 30px; }
QComboBox::down-arrow { image: url("%(arrow)s"); width: 12px; height: 12px; }
QComboBox QAbstractItemView { background: %(card)s; color: %(text)s; border: 1px solid %(border)s;
            selection-background-color: %(accent)s; selection-color: %(on_accent)s; padding: 4px; }
QPlainTextEdit { background: %(field)s; border: 1px solid %(border)s; border-radius: 12px; padding: 10px; }
QPlainTextEdit:focus { border-color: %(accent)s; }
QProgressBar { background: %(border)s; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; }
QProgressBar::chunk { background: %(accent)s; border-radius: 3px; }
QSlider { background: transparent; min-height: 24px; }
QSlider::groove:horizontal { height: 6px; background: %(border)s; border-radius: 3px; }
QSlider::sub-page:horizontal { background: %(accent)s; border-radius: 3px; }
QSlider::handle:horizontal { background: %(accent)s; border: 3px solid %(card)s; width: 14px;
            margin: -7px 0; border-radius: 10px; }
QScrollBar:vertical { background: transparent; width: 10px; margin: 4px 2px; }
QScrollBar::handle:vertical { background: %(border)s; border-radius: 3px; min-height: 40px; }
QScrollBar::handle:vertical:hover { background: %(muted)s; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical, QScrollBar::add-page, QScrollBar::sub-page { height: 0; background: none; }
"""


def load_fonts(app):
    families = []
    for file in sorted((Path(__file__).parent / "assets").glob("Inter-*.ttf")):
        font_id = QFontDatabase.addApplicationFont(str(file))
        families += QFontDatabase.applicationFontFamilies(font_id)
    if families:
        app.setFont(QFont(families[0], 10))


def apply(app, name, scale=100):
    if name == "system":
        light = app.styleHints().colorScheme() == Qt.ColorScheme.Light
        name = "light" if light else "dark"
    current.clear()
    name = name if name in PALETTES else "dark"
    current.update(PALETTES[name])
    sheet = re.sub(r"font-size: (\d+)px",
                   lambda m: f"font-size: {round(int(m[1]) * scale / 100)}px", QSS % {**current, "arrow": (Path(__file__).parent / "assets" / f"arrow-{name}.png").as_posix()})
    app.setStyleSheet(sheet)
