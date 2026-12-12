"""Logo, interruttori, icone e animazioni disegnati a mano."""
from PySide6.QtCore import (QEasingCurve, QParallelAnimationGroup, QPointF, QPropertyAnimation,
                            QRectF, QSize, Qt, QTimer, QVariantAnimation)
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QCheckBox, QGraphicsOpacityEffect, QWidget

import theme

# sette barre di un'onda sonora che si stringe al centro: forma una X
BARS = (1.0, 0.70, 0.42, 0.20, 0.42, 0.70, 1.0)


def paint_logo(p, rect, tile="#000000", ink="#ffffff", grow=1.0):
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(tile))
    p.drawRoundedRect(rect, rect.width() * 0.23, rect.width() * 0.23)
    p.setBrush(QColor(ink))
    size = rect.width()
    bar, gap = size * 0.066, size * 0.035
    x = rect.left() + (size - 7 * bar - 6 * gap) / 2
    for i, level in enumerate(BARS):
        k = max(0.0, min(1.0, grow * 1.8 - i * 0.12))
        h = max(bar, size * 0.58 * level * k)
        p.drawRoundedRect(QRectF(x + i * (bar + gap), rect.center().y() - h / 2, bar, h),
                          bar / 2, bar / 2)


def logo_pixmap(size):
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    paint_logo(p, QRectF(0, 0, size, size), "#ffffff", "#000000")  # icona: bianca, logo nero
    p.end()
    return pix


class Logo(QWidget):
    def __init__(self, size=44):
        super().__init__()
        self.setFixedSize(size, size)

    def paintEvent(self, _):
        p = QPainter(self)
        tile, ink = (("#000000", "#ffffff") if theme.current["bg"] == "#f5f5f7"
                     else ("#ffffff", "#000000"))
        paint_logo(p, QRectF(0, 0, self.width(), self.height()), tile, ink)


def paint_icon(p, kind, color):
    """Disegna l'icona in un riquadro 40x40."""
    p.setBrush(Qt.NoBrush)
    p.setPen(QPen(QColor(color), 3.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    if kind == "split":
        p.drawLine(6, 20, 16, 20)
        for y in (8, 32):
            path = QPainterPath(QPointF(16, 20))
            path.cubicTo(24, 20, 22, y, 34, y)
            p.drawPath(path)
    elif kind == "clean":
        for cx, cy, r in ((17, 22, 12), (31, 10, 6)):
            p.drawLine(cx - r, cy, cx + r, cy)
            p.drawLine(cx, cy - r, cx, cy + r)
    elif kind == "voice":
        p.drawRoundedRect(QRectF(14, 5, 12, 20), 6, 6)
        p.drawArc(QRectF(8, 9, 24, 23), 180 * 16, 180 * 16)
        p.drawLine(20, 32, 20, 36)
    elif kind == "guide":
        for x, h in ((7, 8), (14, 22), (21, 12), (28, 28), (35, 14)):
            p.drawLine(x, int(20 - h / 2), x, int(20 + h / 2))
    elif kind == "mix":
        for x, y in ((9, 26), (20, 12), (31, 21)):
            p.drawLine(x, 6, x, 34)
            p.setBrush(QColor(color))
            p.drawEllipse(QPointF(x, y), 3.4, 3.4)
    else:  # impostazioni
        p.drawEllipse(QPointF(20, 20), 6, 6)
        for i in range(8):
            p.save()
            p.translate(20, 20)
            p.rotate(i * 45)
            p.drawLine(0, -11, 0, -15)
            p.restore()


def nav_icon(kind):
    """Icone a linee; bianche/nere secondo lo stato del bottone."""
    icon = QIcon()
    for state, color in ((QIcon.Off, theme.current["muted"]), (QIcon.On, theme.current["on_accent"])):
        pix = QPixmap(40, 40)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        paint_icon(p, kind, color)
        p.end()
        icon.addPixmap(pix, QIcon.Normal, state)
    return icon


class Switch(QCheckBox):
    """Interruttore con il pallino che scorre."""

    def __init__(self, text, on=True):
        super().__init__(text)
        self.setChecked(on)
        self.setCursor(Qt.PointingHandCursor)
        self.knob = 1.0 if on else 0.0
        self.anim = QVariantAnimation(self, duration=160)
        self.anim.valueChanged.connect(self.move_knob)
        self.toggled.connect(self.slide)

    def slide(self, on):
        self.anim.stop()
        self.anim.setStartValue(self.knob)
        self.anim.setEndValue(1.0 if on else 0.0)
        self.anim.start()

    def move_knob(self, value):
        self.knob = value
        self.update()

    def sizeHint(self):
        width = self.fontMetrics().horizontalAdvance(self.text())
        return QSize(width + 64 if self.text() else 46, 32)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, _):
        c = theme.current
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        y = (self.height() - 24) / 2
        off, on = QColor(c["border"]), QColor(c["accent"])
        k = self.knob
        track = QColor.fromRgbF(*(a + (b - a) * k for a, b in
                                  zip(off.getRgbF()[:3], on.getRgbF()[:3])))
        p.setPen(Qt.NoPen)
        p.setBrush(track)
        p.drawRoundedRect(QRectF(0, y, 44, 24), 12, 12)
        p.setBrush(QColor(c["on_accent"] if k > 0.5 else c["muted"]))
        p.drawEllipse(QRectF(3 + 20 * k, y + 3, 18, 18))
        if self.text():
            p.setPen(QColor(c["text"] if self.isEnabled() else c["muted"]))
            p.drawText(self.rect().adjusted(56, 0, 0, 0), Qt.AlignVCenter, self.text())


def hello_path():
    """'hello' corsivo, a tratto unico (lettere disegnate per Xelo)."""
    path = QPainterPath(QPointF(14, 172))

    def c(*v):
        path.cubicTo(*v)

    # h
    c(48, 154, 92, 112, 100, 64)
    c(108, 18, 72, 14, 70, 62)
    c(68, 98, 68, 140, 68, 184)
    c(74, 138, 98, 104, 122, 108)
    c(148, 114, 124, 152, 134, 170)
    c(142, 186, 166, 180, 180, 166)
    # e
    c(212, 156, 242, 132, 232, 114)
    c(220, 94, 184, 116, 184, 146)
    c(184, 190, 232, 192, 262, 160)
    # l, l
    for x in (0, 76):
        c(292 + x, 128, 326 + x, 76, 322 + x, 44)
        c(318 + x, 12, 286 + x, 30, 282 + x, 88)
        c(278 + x, 138, 276 + x, 180, 302 + x, 182)
        c(318 + x, 183, 330 + x, 172, 340 + x, 158)
    # o
    c(420, 130, 442, 108, 466, 108)
    c(500, 108, 500, 182, 458, 182)
    c(420, 182, 424, 112, 466, 108)
    c(484, 108, 490, 144, 540, 126)
    return path


class Hello(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(560, 220)
        self.path = hello_path()
        total = self.path.length()
        self.points = [self.path.pointAtPercent(self.path.percentAtLength(total * i / 900))
                       for i in range(901)]
        self.progress = 0.0
        self.anim = QVariantAnimation(self, startValue=0.0, endValue=1.0, duration=2800)
        self.anim.setEasingCurve(QEasingCurve.InOutSine)
        self.anim.valueChanged.connect(self.set_progress)

    def set_progress(self, value):
        self.progress = value
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        k = min(self.width() / 560, self.height() / 210)
        p.translate((self.width() - 556 * k) / 2, (self.height() - 205 * k) / 2)
        p.scale(k, k)
        n = int(self.progress * 900)
        if n < 1:
            return
        line = QPainterPath(self.points[0])
        for point in self.points[1 : n + 1]:
            line.lineTo(point)
        p.setPen(QPen(QColor(theme.current["text"]), 15, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(line)


class Spinner(QWidget):
    """Anello che gira attorno al logo mentre analizzo il PC."""

    def __init__(self, size=140):
        super().__init__()
        self.setFixedSize(size, size)
        self.angle, self.done = 0, False
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)

    def tick(self):
        self.angle = (self.angle + 6) % 360
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c, s = theme.current, self.width()
        ring = QRectF(6, 6, s - 12, s - 12)
        p.setPen(QPen(QColor(c["border"]), 5))
        p.drawEllipse(ring)
        p.setPen(QPen(QColor(c["accent"]), 5, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(ring, -self.angle * 16, 360 * 16 if self.done else 90 * 16)
        inner = QRectF(s * 0.22, s * 0.22, s * 0.56, s * 0.56)
        light = c["bg"] == "#f5f5f7"
        paint_logo(p, inner, "#000000" if light else "#ffffff", "#ffffff" if light else "#000000",
                   1.0 if self.done else (self.angle % 180) / 180 + 0.25)


class ThemePreview(QWidget):
    """Miniatura dell'app in tema chiaro o scuro."""

    def __init__(self, name, on_click):
        super().__init__()
        self.name, self.on_click, self.selected = name, on_click, False
        self.setFixedSize(280, 190)
        self.setCursor(Qt.PointingHandCursor)

    def mousePressEvent(self, _):
        self.on_click(self.name)

    def paintEvent(self, _):
        c = theme.PALETTES[self.name]
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)

        def box(x, y, w, h, color, r=5):
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(color))
            p.drawRoundedRect(QRectF(x, y, w, h), r, r)

        box(4, 4, 272, 182, c["bg"], 14)
        box(4, 4, 76, 182, c["side"], 14)
        paint_logo(p, QRectF(16, 18, 22, 22), c["accent"], c["on_accent"])
        for i in range(4):
            box(14, 54 + i * 18, 56, 12, c["accent"] if i == 0 else c["border"])
        box(94, 20, 110, 14, c["text"])
        box(94, 48, 168, 62, c["card"], 10)
        for i, level in enumerate(BARS):
            box(150 + i * 9, 79 - 18 * level, 4, 36 * level, c["muted"], 2)
        box(94, 122, 168, 26, c["accent"], 8)
        box(94, 162, 168, 6, c["border"], 3)
        box(94, 162, 100, 6, c["accent"], 3)
        width = 4 if self.selected else 1
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor(theme.current["accent" if self.selected else "border"]), width))
        p.drawRoundedRect(QRectF(3, 3, 274, 184), 15, 15)


def reveal(widget, delay=0, rise=18, duration=650):
    """Il widget compare in dissolvenza salendo leggermente."""
    effect = QGraphicsOpacityEffect(widget)
    effect.setOpacity(0.0)
    widget.setGraphicsEffect(effect)

    def start():
        group = QParallelAnimationGroup(widget)
        fade = QPropertyAnimation(effect, b"opacity")
        fade.setDuration(duration)
        fade.setStartValue(0.0)
        fade.setEndValue(1.0)
        group.addAnimation(fade)
        if rise:
            end = widget.pos()
            move = QPropertyAnimation(widget, b"pos")
            move.setDuration(duration)
            move.setStartValue(end + QPointF(0, rise).toPoint())
            move.setEndValue(end)
            move.setEasingCurve(QEasingCurve.OutCubic)
            group.addAnimation(move)
        group.finished.connect(lambda: widget.setGraphicsEffect(None))
        group.start()

    QTimer.singleShot(delay, widget, start)
