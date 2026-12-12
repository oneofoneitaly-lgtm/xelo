"""Primo avvio: hello, lingua, tema, analisi del PC e anteprime."""
import threading

from PySide6.QtCore import QLocale, Qt, QTimer, Signal
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QFileDialog, QFrame, QGridLayout,
                               QHBoxLayout, QLabel, QPushButton, QStackedWidget, QVBoxLayout,
                               QWidget)

import hardware
import theme
from i18n import LANGUAGES, set_language, tr
from widgets import Hello, Logo, Spinner, ThemePreview, nav_icon, reveal


def detected_language():
    code = QLocale.system().name()[:2]
    return code if code in LANGUAGES else "en"


def text(value, name=None, center=True):
    w = QLabel(value)
    w.setWordWrap(True)
    if name:
        w.setObjectName(name)
    if center:
        w.setAlignment(Qt.AlignCenter)
    return w


class Onboarding(QWidget):
    finished = Signal()
    scanned = Signal(dict)

    def __init__(self, app, settings, default_output):
        super().__init__(objectName="window")
        self.app, self.settings = app, settings
        self.lang = settings.value("language", detected_language())
        self.theme_name = settings.value("theme", "dark")
        self.output = settings.value("output", default_output)
        self.pc = None
        set_language("en")  # il benvenuto parte in inglese
        theme.apply(app, self.theme_name)
        self.setWindowTitle("Xelo")
        self.resize(940, 690)
        self.setMinimumSize(880, 660)
        self.setAttribute(Qt.WA_StyledBackground, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(40, 26, 40, 20)
        self.stack = QStackedWidget()
        layout.addWidget(self.stack)
        layout.addWidget(text("© 2026 Adryh Projects", "small"))
        self.scanned.connect(self.show_pc)
        self.welcome()

    def show_page(self, widgets, next_text=None, on_next=None, on_back=None, delays=None):
        """Nuova pagina: gli elementi compaiono uno dopo l'altro."""
        page = QWidget(objectName="page")
        box = QVBoxLayout(page)
        box.setSpacing(14)
        box.addStretch()
        for item in widgets:
            box.addWidget(item, 0, Qt.AlignHCenter)
            if isinstance(item, QLabel):
                item.setMinimumWidth(640)
        box.addStretch()
        row = QHBoxLayout()
        row.addStretch()
        buttons = []
        if on_back:
            back = QPushButton(tr("Back"))
            back.clicked.connect(on_back)
            buttons.append(back)
        if next_text:
            forward = QPushButton(next_text, objectName="primary")
            forward.setCursor(Qt.PointingHandCursor)
            forward.clicked.connect(on_next)
            buttons.append(forward)
        for b in buttons:
            row.addWidget(b)
        row.addStretch()
        box.addLayout(row)
        old = self.stack.currentWidget()
        self.stack.addWidget(page)
        self.stack.setCurrentWidget(page)
        if old:
            self.stack.removeWidget(old)
            old.deleteLater()
        box.activate()
        for i, item in enumerate(widgets + buttons):
            if isinstance(item, Hello):
                continue  # ha la sua animazione
            reveal(item, delays[i] if delays else i * 220,
                   rise=0 if delays else 16)
        return page

    # 1 ---------------------------------------------------------------- hello
    def welcome(self):
        hello = Hello()
        self.show_page([hello, text(tr("Welcome to Xelo"), "big"),
                        text(tr("Your audio studio. Everything runs on your PC."), "lead")],
                       tr("Get started"), self.language_page,
                       delays=(0, 2400, 2800, 3300))  # il testo arriva dopo la scritta
        QTimer.singleShot(250, hello, hello.anim.start)

    # 2 ---------------------------------------------------------------- lingua
    def language_page(self):
        set_language(self.lang)
        frame = QWidget()
        frame.setFixedWidth(380)
        box = QVBoxLayout(frame)
        group = QButtonGroup(frame)
        for code, name in LANGUAGES.items():
            button = QPushButton(name, objectName="choice")
            button.setCheckable(True)
            button.setChecked(code == self.lang)
            button.clicked.connect(lambda _=False, c=code: self.pick_language(c))
            group.addButton(button)
            box.addWidget(button)
        found = tr("Detected on this PC: {}", LANGUAGES[detected_language()])
        self.show_page([text(tr("Choose your language"), "title"), text(found, "lead"), frame],
                       tr("Continue"), self.theme_page, self.welcome)

    def pick_language(self, code):
        self.lang = code
        QTimer.singleShot(0, self.language_page)

    # 3 ---------------------------------------------------------------- tema
    def theme_page(self):
        row_widget = QWidget()
        row = QHBoxLayout(row_widget)
        row.setSpacing(28)
        self.previews = []
        for name, label in (("dark", "Dark"), ("light", "Light")):
            column = QVBoxLayout()
            preview = ThemePreview(name, self.pick_theme)
            preview.selected = name == self.theme_name
            self.previews.append(preview)
            column.addWidget(preview)
            column.addWidget(text(tr(label)))
            row.addLayout(column)
        self.show_page([text(tr("Choose your look"), "title"),
                        text(tr("You can change it any time in Settings."), "lead"), row_widget],
                       tr("Continue"), self.scan_page, self.language_page)

    def pick_theme(self, name):
        self.theme_name = name
        theme.apply(self.app, name)
        for preview in self.previews:
            preview.selected = preview.name == name
            preview.update()

    # 4 ---------------------------------------------------------------- PC
    def scan_page(self):
        self.spinner = Spinner()
        self.spinner.timer.start(16)
        self.show_page([self.spinner, text(tr("Checking your PC…"), "title")])
        threading.Thread(target=self.scan, daemon=True).start()

    def scan(self):
        info = hardware.detect()
        threading.Event().wait(1.8)  # lascia vedere l'animazione
        try:
            self.scanned.emit(info)
        except RuntimeError:
            pass  # finestra chiusa nel frattempo

    def show_pc(self, info):
        self.pc = info
        if info["gpu"]:
            name, memory, driver = info["gpu"]
            gpu = (name, tr("{} GB of video memory · driver {}", memory, driver))
        else:
            gpu = (tr("No NVIDIA card"), info["adapter"] or "")
        items = [("Graphics card", *gpu),
                 ("Processor", info["cpu"], tr("{} threads", info["threads"])),
                 ("Memory", f"{info['ram']} GB", info["os"]),
                 ("Free disk space", f"{info['disk']} GB", "")]
        grid_widget = QWidget()
        grid = QGridLayout(grid_widget)
        grid.setSpacing(14)
        for i, (title, value, detail) in enumerate(items):
            card = QFrame(objectName="card")
            card.setFixedSize(360, 112)
            box = QVBoxLayout(card)
            box.setContentsMargins(18, 12, 18, 12)
            box.addWidget(text(tr(title), "small", False))
            strong = text(value, center=False)
            strong.setStyleSheet("font-weight: 800; font-size: 16px")
            box.addWidget(strong)
            box.addWidget(text(detail, "small", False))
            grid.addWidget(card, i // 2, i % 2)
            reveal(card, 500 + i * 380, rise=0)
        verdict = tr("GPU mode: Xelo will be fast." if info["gpu"]
                     else "Processor mode: everything works, voice conversion takes longer.")
        self.show_page([text(tr("Your PC"), "title"), grid_widget, text(verdict, "lead")],
                       tr("Continue"), self.details_page, self.theme_page)

    # 5 ---------------------------------------------------------------- dettagli
    def details_page(self):
        card = QFrame(objectName="card")
        card.setFixedWidth(620)
        box = QVBoxLayout(card)
        box.setContentsMargins(22, 18, 22, 18)
        box.addWidget(text(tr("Results folder"), "small", False))
        row = QHBoxLayout()
        folder = text(self.output, center=False)
        change = QPushButton(tr("Change"))

        def choose():
            path = QFileDialog.getExistingDirectory(self, tr("Where should I save the results?"),
                                                    self.output)
            if path:
                self.output = path
                folder.setText(path)

        change.clicked.connect(choose)
        row.addWidget(folder, 1)
        row.addWidget(change)
        box.addLayout(row)
        box.addSpacing(10)
        box.addWidget(text(tr("Default voice quality"), "small", False))
        self.quality = QComboBox()
        for label, steps in (("High (recommended)", 30), ("Maximum (slower)", 50), ("Fast", 10)):
            self.quality.addItem(tr(label), steps)
        suggested = 30 if self.pc and self.pc["gpu"] else 10
        self.quality.setCurrentIndex(self.quality.findData(suggested))
        box.addWidget(self.quality)
        box.addWidget(text(tr("Suggested for your PC."), "small", False))
        self.show_page([text(tr("Last details"), "title"), card], tr("Continue"),
                       self.ready_page, self.theme_page)

    # 6 ---------------------------------------------------------------- pronto
    def ready_page(self):
        self.steps = self.quality.currentData()
        grid_widget = QWidget()
        grid = QGridLayout(grid_widget)
        grid.setSpacing(14)
        for i, (kind, title, detail) in enumerate((
                ("split", "Split", "Vocals and beat in two files"),
                ("clean", "Clean", "No echo, noise or doubles"),
                ("voice", "My voice", "Any song, sung by you"),
                ("mix", "Mix", "Autotune, reverb and master"))):
            card = QFrame(objectName="card")
            card.setFixedSize(340, 96)
            row = QHBoxLayout(card)
            row.setContentsMargins(18, 12, 18, 12)
            icon = QLabel()
            icon.setPixmap(nav_icon(kind).pixmap(34, 34))
            row.addWidget(icon)
            column = QVBoxLayout()
            head = text(tr(title), center=False)
            head.setStyleSheet("font-weight: 800")
            column.addWidget(head)
            column.addWidget(text(tr(detail), "small", False))
            row.addLayout(column, 1)
            grid.addWidget(card, i // 2, i % 2)
        self.show_page([Logo(72), text(tr("You're all set"), "title"),
                        text(tr("Here is what you can do."), "lead"), grid_widget],
                       tr("Start using Xelo"), self.complete, self.details_page)

    def complete(self):
        for key, value in (("language", self.lang), ("theme", self.theme_name),
                           ("output", self.output), ("steps", self.steps), ("onboarded", 1)):
            self.settings.setValue(key, value)
        set_language(self.lang)
        self.finished.emit()
