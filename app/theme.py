"""Colori, stile e font di Xelo."""
from pathlib import Path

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
#side { background: %(side)s; border-right: 1px solid %(border)s; }
#brand { font-size: 22px; font-weight: 800; }
#title { font-size: 28px; font-weight: 800; }
#big { font-size: 34px; font-weight: 800; }
#lead { font-size: 16px; color: %(muted)s; }
#muted { color: %(muted)s; }
#small { color: %(muted)s; font-size: 12px; }
#nav { text-align: left; padding: 11px 14px; border: none; border-radius: 10px;
       background: transparent; color: %(muted)s; font-weight: 600; }
#nav:hover { background: %(hover)s; color: %(text)s; }
#nav:checked { background: %(accent)s; color: %(on_accent)s; }
#drop { border: 2px dashed %(border)s; border-radius: 16px; background: %(card)s; }
#drop[active="true"] { border-color: %(accent)s; background: %(hover)s; }
#card { background: %(card)s; border: 1px solid %(border)s; border-radius: 16px; }
#card QLabel, #drop QLabel { background: transparent; }
QPushButton { background: %(card)s; border: 1px solid %(border)s; border-radius: 10px; padding: 9px 18px; font-weight: 600; }
QPushButton:hover { border-color: %(accent)s; }
QPushButton:disabled { color: %(muted)s; }
#primary { background: %(accent)s; color: %(on_accent)s; border: none; font-weight: 800; font-size: 15px; padding: 14px 34px; }
#primary:hover { background: %(accent_hover)s; }
#primary:disabled { background: %(border)s; color: %(muted)s; }
#choice { text-align: left; padding: 14px 18px; border-radius: 12px; }
#choice:checked { background: %(accent)s; color: %(on_accent)s; border-color: %(accent)s; }
QComboBox { background: %(field)s; border: 1px solid %(border)s; border-radius: 8px; padding: 7px 12px; min-width: 230px; }
QComboBox::drop-down { border: none; width: 26px; }
QComboBox QAbstractItemView { background: %(card)s; color: %(text)s; selection-background-color: %(accent)s; selection-color: %(on_accent)s; }
QPlainTextEdit { background: %(field)s; border: 1px solid %(border)s; border-radius: 8px; padding: 6px; }
QProgressBar { background: %(border)s; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; }
QProgressBar::chunk { background: %(accent)s; border-radius: 3px; }
QSlider { background: transparent; }
QSlider::groove:horizontal { height: 4px; background: %(border)s; border-radius: 2px; }
QSlider::sub-page:horizontal { background: %(accent)s; border-radius: 2px; }
QSlider::handle:horizontal { background: %(accent)s; width: 14px; margin: -6px 0; border-radius: 7px; }
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background: %(border)s; border-radius: 4px; min-height: 40px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical, QScrollBar::add-page, QScrollBar::sub-page { height: 0; background: none; }
"""


def load_fonts(app):
    families = []
    for file in sorted((Path(__file__).parent / "assets").glob("Inter-*.ttf")):
        font_id = QFontDatabase.addApplicationFont(str(file))
        families += QFontDatabase.applicationFontFamilies(font_id)
    if families:
        app.setFont(QFont(families[0], 10))


def apply(app, name):
    current.clear()
    current.update(PALETTES.get(name, PALETTES["dark"]))
    app.setStyleSheet(QSS % current)
