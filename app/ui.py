"""Componenti dell'interfaccia: schede, righe, zona file, selettori, risultati."""
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QButtonGroup, QFileDialog, QFrame, QHBoxLayout, QLabel,
                               QPushButton, QVBoxLayout, QWidget)

import theme
from i18n import tr
from widgets import paint_icon

AUDIO_EXT = (".wav", ".mp3", ".flac", ".m4a", ".ogg", ".opus", ".aac", ".aiff",
             ".mp4", ".mov", ".mkv", ".webm")


def audio_filter():
    return tr("Audio and video") + " (" + " ".join("*" + e for e in AUDIO_EXT) + ")"


def label(text, name=None, wrap=True):
    w = QLabel(text)
    w.setWordWrap(wrap)
    if name:
        w.setObjectName(name)
    return w


def button(text, name=None, on_click=None):
    b = QPushButton(text)
    if name:
        b.setObjectName(name)
    b.setCursor(Qt.PointingHandCursor)
    if on_click:
        b.clicked.connect(lambda *_: on_click())
    return b


def card(*items, title=None, subtitle=None):
    """Riquadro con titolo facoltativo; accetta widget e layout."""
    frame = QFrame(objectName="card")
    box = QVBoxLayout(frame)
    box.setContentsMargins(22, 18, 22, 18)
    box.setSpacing(10)
    if title:
        box.addWidget(label(title, "cardtitle"))
    if subtitle:
        box.addWidget(label(subtitle, "muted"))
    for item in items:
        if isinstance(item, QWidget):
            box.addWidget(item)
        else:
            box.addLayout(item)
    return frame


def separator():
    w = QFrame(objectName="line")
    w.setFixedHeight(1)
    return w


def row(title, *controls, hint=None):
    """Riga da impostazioni: nome (e spiegazione) a sinistra, comandi a destra."""
    layout = QHBoxLayout()
    layout.setContentsMargins(0, 4, 0, 4)
    layout.setSpacing(10)
    column = QVBoxLayout()
    column.setSpacing(2)
    column.addWidget(label(title, "rowtitle"))
    if hint:
        column.addWidget(label(hint, "small"))
    layout.addLayout(column, 1)
    for control in controls:
        layout.addWidget(control, 0, Qt.AlignVCenter)
    return layout


class Segmented(QFrame):
    """Scelta tra poche opzioni, tutte visibili."""
    picked = Signal(object)

    def __init__(self, options, current):
        super().__init__(objectName="segmented")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(2)
        self.group = QButtonGroup(self)
        self.values = []
        for i, (text, value) in enumerate(options):
            b = button(text, "segment")
            b.setCheckable(True)
            b.setChecked(value == current)
            self.group.addButton(b, i)
            self.values.append(value)
            layout.addWidget(b)
        self.group.idClicked.connect(lambda i: self.picked.emit(self.values[i]))


class IconChip(QWidget):
    """Quadratino pieno con l'icona della pagina."""

    def __init__(self, kind, size=48):
        super().__init__()
        self.kind = kind
        self.setFixedSize(size, size)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s = self.width()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.current["accent"]))
        p.drawRoundedRect(QRectF(0, 0, s, s), s * 0.3, s * 0.3)
        p.translate(s * 0.2, s * 0.2)
        p.scale(s * 0.6 / 40, s * 0.6 / 40)
        paint_icon(p, self.kind, theme.current["on_accent"])


def header(kind, title, subtitle):
    layout = QHBoxLayout()
    layout.setSpacing(16)
    layout.addWidget(IconChip(kind), 0, Qt.AlignTop)
    column = QVBoxLayout()
    column.setSpacing(2)
    column.addWidget(label(title, "title"))
    column.addWidget(label(subtitle, "muted"))
    layout.addLayout(column, 1)
    return layout


class DropZone(QFrame):
    changed = Signal()

    def __init__(self, title="Drop your song or audio here", compact=False):
        super().__init__(objectName="drop")
        self.path, self.title = None, title
        self.hover = self.dragging = False
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(96 if compact else 140)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(96, 14, 18, 14)
        column = QVBoxLayout()
        column.setSpacing(3)
        column.addStretch()
        self.name = label("", "droptitle")
        self.hint = label("", "small")
        column.addWidget(self.name)
        column.addWidget(self.hint)
        column.addStretch()
        layout.addLayout(column, 1)
        self.clear = button(tr("Remove"), "ghost", lambda: self.set_path(None))
        layout.addWidget(self.clear)
        self._texts()

    def _texts(self):
        if self.path:
            file = Path(self.path)
            size = file.stat().st_size / 1e6 if file.is_file() else 0
            self.name.setText(file.name)
            self.hint.setText(f"{file.suffix[1:].upper()}  ·  {size:.1f} MB")
        else:
            self.name.setText(tr(self.title))
            self.hint.setText(tr("or click to choose it  ·  WAV, MP3, M4A, FLAC, MP4, MOV"))
        self.clear.setVisible(bool(self.path))
        self.update()

    def set_path(self, path):
        self.path = path
        self._texts()
        self.changed.emit()

    def paintEvent(self, _):
        c = theme.current
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        active = self.hover or self.dragging
        rect = QRectF(1, 1, self.width() - 2, self.height() - 2)
        p.setBrush(QColor(c["hover"] if self.dragging else c["card"]))
        pen = QPen(QColor(c["accent"] if active else c["border"]), 1.5)
        if not self.path:
            pen.setStyle(Qt.DashLine)
        p.setPen(pen)
        p.drawRoundedRect(rect, 18, 18)
        centre = QPointF(50, self.height() / 2)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(c["accent"] if self.path or active else c["hover"]))
        p.drawEllipse(centre, 27, 27)
        ink = QColor(c["on_accent"] if self.path or active else c["text"])
        p.setPen(QPen(ink, 2.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        x, y = centre.x(), centre.y()
        if self.path:  # spunta
            path = QPainterPath(QPointF(x - 9, y))
            path.lineTo(x - 2, y + 7)
            path.lineTo(x + 10, y - 7)
        else:  # freccia in su
            path = QPainterPath(QPointF(x, y + 9))
            path.lineTo(x, y - 9)
            path.moveTo(x - 7, y - 2)
            path.lineTo(x, y - 9)
            path.lineTo(x + 7, y - 2)
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)

    def enterEvent(self, _):
        self.hover = True
        self.update()

    def leaveEvent(self, _):
        self.hover = False
        self.update()

    def mousePressEvent(self, _):
        path, _f = QFileDialog.getOpenFileName(self, tr("Choose an audio file"), "",
                                               audio_filter())
        if path:
            self.set_path(path)

    def dragEnterEvent(self, e):
        urls = e.mimeData().urls()
        if urls and urls[0].toLocalFile().lower().endswith(AUDIO_EXT):
            self.dragging = True
            self.update()
            e.acceptProposedAction()

    def dragLeaveEvent(self, _):
        self.dragging = False
        self.update()

    def dropEvent(self, e):
        self.dragging = False
        self.set_path(e.mimeData().urls()[0].toLocalFile())
