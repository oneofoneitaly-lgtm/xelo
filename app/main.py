"""Xelo - interfaccia grafica - © 2026 Adryh Projects."""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import numpy as np
from PySide6.QtCore import (QProcess, QProcessEnvironment, QSettings, QSize, Qt, QTimer, QUrl,
                            Signal)
from PySide6.QtGui import QDesktopServices
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QFileDialog,
                               QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPlainTextEdit,
                               QProgressBar, QPushButton, QScrollArea, QSlider, QStackedWidget,
                               QVBoxLayout, QWidget)

import audio_utils as au
import fx
import paths
import theme
from guide import Recorder
from i18n import LANGUAGES, language, note, set_language, tr
from onboarding import Onboarding, detected_language
from widgets import Logo, Switch, logo_pixmap, nav_icon

AUDIO_EXT = (".wav", ".mp3", ".flac", ".m4a", ".ogg", ".opus", ".aac", ".aiff",
             ".mp4", ".mov", ".mkv", ".webm")


def audio_filter():
    return tr("Audio and video") + " (" + " ".join("*" + e for e in AUDIO_EXT) + ")"


def default_output():
    return str(Path.home() / "Music" / "Xelo")

def label(text, name=None, wrap=True):
    w = QLabel(text)
    w.setWordWrap(wrap)
    if name:
        w.setObjectName(name)
    return w


def card(*items):
    frame = QFrame(objectName="card")
    box = QVBoxLayout(frame)
    box.setContentsMargins(18, 14, 18, 14)
    for item in items:
        if isinstance(item, QWidget):
            box.addWidget(item)
        else:
            box.addLayout(item)
    return frame


def check(text, on=True):
    return Switch(text, on)


def version():
    file = Path(__file__).with_name("VERSION")
    return file.read_text().strip() if file.is_file() else "dev"


class DropZone(QFrame):
    changed = Signal()

    def __init__(self, title="Drop your song or audio here"):
        super().__init__(objectName="drop")
        self.path = None
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(130)
        box = QVBoxLayout(self)
        box.setAlignment(Qt.AlignCenter)
        self.name = label(tr(title), wrap=True)
        self.name.setAlignment(Qt.AlignCenter)
        self.name.setStyleSheet("font-size:16px;font-weight:600")
        hint = label(tr("or click to choose it  ·  WAV, MP3, M4A, FLAC, MP4, MOV"), "muted")
        hint.setAlignment(Qt.AlignCenter)
        box.addWidget(self.name)
        box.addWidget(hint)

    def set_path(self, path):
        self.path = path
        self.name.setText(Path(path).name)
        self.changed.emit()

    def _active(self, on):
        self.setProperty("active", on)
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, _):
        path, _f = QFileDialog.getOpenFileName(self, tr("Choose an audio file"), "", audio_filter())
        if path:
            self.set_path(path)

    def dragEnterEvent(self, e):
        urls = e.mimeData().urls()
        if urls and urls[0].toLocalFile().lower().endswith(AUDIO_EXT):
            self._active(True)
            e.acceptProposedAction()

    def dragLeaveEvent(self, _):
        self._active(False)

    def dropEvent(self, e):
        self._active(False)
        self.set_path(e.mimeData().urls()[0].toLocalFile())


class Page(QWidget):
    """Base: titolo, zona file, opzioni, bottone."""

    def __init__(self, app, mode, title, subtitle, button):
        super().__init__()
        self.app, self.mode = app, mode
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll, 1)
        inner = QWidget(objectName="page")
        self.box = QVBoxLayout(inner)
        self.box.setContentsMargins(32, 26, 32, 20)
        self.box.setSpacing(14)
        self.box.addWidget(label(tr(title), "title"))
        self.box.addWidget(label(tr(subtitle), "muted"))
        self.drop = DropZone()
        self.box.addWidget(self.drop)
        self.build()
        self.button = QPushButton(tr(button), objectName="primary")
        self.button.setCursor(Qt.PointingHandCursor)
        self.button.setEnabled(False)
        self.button.clicked.connect(lambda: app.start(self))
        self.drop.changed.connect(app.refresh)
        footer = QHBoxLayout()  # il bottone resta sempre visibile
        footer.setContentsMargins(32, 6, 32, 10)
        footer.addWidget(self.button)
        outer.addLayout(footer)
        self.box.addStretch()
        scroll.setWidget(inner)

    def build(self):
        pass

    def options(self):
        return {}

    def extra(self):
        return {}

    def ready(self):
        return self.drop.path is not None


class SplitPage(Page):
    def __init__(self, app):
        super().__init__(app, "split", "Split vocals and beat",
                         "You get two separate files: vocals and beat.", "SPLIT")


class CleanOptions:
    def add_clean(self):
        self.has_beat = check(tr("The file also has the beat (extract vocals first)"))
        self.doubles = check(tr("Remove doubles and choirs"))
        self.echo = check(tr("Remove echo and reverb"))
        self.noise = check(tr("Remove noise and hiss"))
        self.polish = check(tr("Polish: rumble, clicks, dirt in pauses, volume"))
        self.box.addWidget(card(self.has_beat, self.doubles, self.echo, self.noise, self.polish))

    def clean_values(self):
        return {k: getattr(self, k).isChecked()
                for k in ("has_beat", "doubles", "echo", "noise", "polish")}


class CleanPage(Page, CleanOptions):
    def __init__(self, app):
        super().__init__(app, "clean", "Clean the vocals",
                         "Removes echo, noise, doubles and dirt.", "CLEAN")

    def build(self):
        self.add_clean()

    def options(self):
        return self.clean_values()


class VoicePage(Page, CleanOptions):
    def __init__(self, app):
        self.stream = None
        self.frames = []
        super().__init__(app, "voice", "Turn it into my voice",
                         "Same words, flow, rhythm and melody: only the voice changes.",
                         "TURN IT INTO MY VOICE")

    def build(self):
        self.profile_state = label("")
        self.rec = QPushButton(tr("●  Record my voice"))
        self.rec.clicked.connect(self.toggle_record)
        imp = QPushButton(tr("Import a file"))
        imp.clicked.connect(self.import_voice)
        self.listen = QPushButton(tr("▶  Listen"))
        self.listen.clicked.connect(lambda: self.app.play(paths.profile()))
        row = QHBoxLayout()
        for w in (self.rec, imp, self.listen):
            row.addWidget(w)
        row.addStretch()
        tip = label(tr("Sing or talk for 25-60 seconds in a quiet room, with no beat. "
                    "The cleaner the recording, the closer the result."), "muted")
        self.box.insertWidget(2, card(self.profile_state, tip, row))

        self.pitch = QComboBox()
        for text, value in (("Same as original (recommended)", "0"),
                            ("Natural speech (no beat)", "parlato"),
                            ("One octave up", "12"), ("One octave down", "-12")):
            self.pitch.addItem(tr(text), value)
        self.quality = QComboBox()
        for text, value in (("High (recommended)", 30), ("Maximum (slower)", 50),
                            ("Fast", 10)):
            self.quality.addItem(tr(text), value)
        self.quality.setCurrentIndex(
            max(0, self.quality.findData(int(self.app.settings.value("steps", 30)))))
        rows = []
        for text, combo in (("Key", self.pitch), ("Quality", self.quality)):
            r = QHBoxLayout()
            r.addWidget(label(tr(text), wrap=False))
            r.addStretch()
            r.addWidget(combo)
            rows.append(r)
        self.box.addWidget(card(*rows))
        self.lyrics = QPlainTextEdit()
        self.lyrics.setPlaceholderText(tr("Paste the words here, one line per verse (optional)"))
        self.lyrics.setFixedHeight(120)
        hint = label(tr("With the lyrics, Xelo finds every word, lifts the mumbled ones and "
                        "sharpens consonants. Write numbers as words."), "muted")
        self.box.addWidget(card(label("<b>" + tr("Song lyrics") + "</b>"), hint, self.lyrics))
        self.add_clean()
        # per la conversione: gate e antirumore possono mangiare le consonanti
        self.noise.setChecked(False)
        self.polish.setChecked(False)
        self.update_profile()

    def options(self):
        return {**self.clean_values(), "pitch": self.pitch.currentData(),
                "steps": self.quality.currentData(),
                "lyrics": self.lyrics.toPlainText()}

    def ready(self):
        return super().ready() and paths.profile().is_file() and self.stream is None

    def update_profile(self):
        exists = paths.profile().is_file()
        self.profile_state.setText("<b>" + tr("✓ Your voice is saved" if exists
                                             else "1. Add your voice (only once)") + "</b>")
        self.listen.setEnabled(exists)

    def save_profile(self, data, sr):
        ref = au.voice_reference(data, sr)
        if len(ref) < sr * 5:
            QMessageBox.warning(self, "Xelo", tr("I heard less than 5 seconds of voice. "
                                                 "Try again closer to the microphone."))
            return
        self.app.player.setSource(QUrl())  # libera il file se era in riproduzione
        paths.profile().parent.mkdir(parents=True, exist_ok=True)
        au.write(paths.profile(), ref, sr)
        self.update_profile()
        self.app.refresh()

    def toggle_record(self):
        if self.stream is None:
            try:
                import sounddevice as sd
                self.frames = []
                self.stream = sd.InputStream(samplerate=au.SR, channels=1, dtype="float32",
                                             callback=lambda d, *_: self.frames.append(d.copy()))
                self.stream.start()
            except Exception as exc:
                self.stream = None
                QMessageBox.warning(self, "Xelo", tr("Microphone not available: {}", exc))
                return
            self.started = time.time()
            self.timer = QTimer(self)
            self.timer.timeout.connect(lambda: self.rec.setText(
                tr("■  Stop ({} s)", int(time.time() - self.started))))
            self.timer.start(200)
        else:
            self.stream.stop()
            self.stream.close()
            self.stream = None
            self.timer.stop()
            self.rec.setText(tr("●  Record my voice"))
            if self.frames:
                self.save_profile(np.concatenate(self.frames), au.SR)
        self.app.refresh()

    def import_voice(self):
        path, _ = QFileDialog.getOpenFileName(self, tr("Choose audio with YOUR voice"), "", audio_filter())
        if not path:
            return
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            wav = Path(tmp) / "v.wav"
            result = subprocess.run([paths.ffmpeg(), "-y", "-loglevel", "error", "-i", path,
                                     "-vn", "-ac", "1", "-ar", str(au.SR), str(wav)],
                                    capture_output=True, creationflags=paths.NO_WINDOW)
            if result.returncode != 0:
                QMessageBox.warning(self, "Xelo", tr("I can't read this file."))
                return
            data, sr = au.read(wav)
        self.save_profile(data, sr)


STYLE_EXTRAS = ("drive", "double", "division", "lofi")  # parte dello stile senza cursore


def flow_combo():
    combo = QComboBox()
    for key, text in fx.FLOWS.items():
        combo.addItem(tr(text), key)
    return combo


class MixPage(Page):
    def __init__(self, app):
        super().__init__(app, "mix", "Vocal mix",
                         "Autotune, EQ, compressor, delay, reverb, air and master.", "MIX IT")

    def build(self):
        self.beat = DropZone("Drop the beat here (optional)")
        self.beat.changed.connect(self.app.refresh)
        self.box.addWidget(self.beat)
        self.has_beat = check(tr("The first file is the full song (I split vocals and beat)"), False)
        self.box.addWidget(label(tr("Separate vocals and beat must start at the same point."), "muted"))

        self.preset = QComboBox()
        for name in fx.PRESETS:
            self.preset.addItem(tr(name), name)
        self.key = QComboBox()
        self.key.addItem(tr("Automatic"), "auto")
        for mode, text in (("min", "minor"), ("maj", "major")):
            for i in range(12):
                self.key.addItem(f"{note(i)} {tr(text)}", f"{i}:{mode}")
        rows = [self.has_beat]
        self.flow = flow_combo()
        for text, combo in (("Style", self.preset), ("Flow", self.flow), ("Key", self.key)):
            r = QHBoxLayout()
            r.addWidget(label(tr(text), wrap=False))
            r.addStretch()
            r.addWidget(combo)
            rows.append(r)
        self.sliders = {}
        for key, text, low, high, unit in (("autotune", "Autotune", 0, 100, "%"),
                                           ("reverb", "Reverb", 0, 100, "%"),
                                           ("delay", "Delay", 0, 100, "%"),
                                           ("air", "Air", 0, 100, "%"),
                                           ("voice_db", "Vocal volume", -6, 6, " dB")):
            slider = QSlider(Qt.Horizontal)
            slider.setRange(low, high)
            value = label("", wrap=False)
            value.setFixedWidth(52)
            slider.valueChanged.connect(lambda v, w=value, u=unit: w.setText(f"{v}{u}"))
            value.setText(f"0{unit}")
            r = QHBoxLayout()
            name = label(tr(text), wrap=False)
            name.setFixedWidth(120)
            r.addWidget(name)
            r.addWidget(slider, 1)
            r.addWidget(value)
            rows.append(r)
            self.sliders[key] = slider
        self.box.addWidget(card(*rows))
        self.preset.currentIndexChanged.connect(self.apply_preset)
        self.apply_preset()

    def apply_preset(self, *_):
        self.style_values = fx.PRESETS[self.preset.currentData()]
        for key in ("autotune", "reverb", "delay", "air"):
            self.sliders[key].setValue(self.style_values[key])

    def extra(self):
        return {"beat": self.beat.path} if not self.has_beat.isChecked() else {}

    def options(self):
        return {"has_beat": self.has_beat.isChecked(), "key": self.key.currentData(),
                "speed": self.style_values["speed"], "flow": self.flow.currentData(),
                **{k: self.style_values[k] for k in STYLE_EXTRAS},
                **{k: s.value() for k, s in self.sliders.items()}}


class GuidePage(Page):
    def __init__(self, app):
        super().__init__(app, "guide", "From a voice note",
                         "Sing or rap the flow, add the words: Xelo builds the track.",
                         "CREATE MY TRACK")

    def build(self):
        self.beat = DropZone("Drop the beat here (optional)")
        self.beat.changed.connect(self.app.refresh)
        self.box.addWidget(self.beat)
        self.recorder = Recorder(lambda: self.beat.path, self.app.refresh, self.drop.set_path)
        row = QHBoxLayout()
        row.addWidget(self.recorder)
        row.addStretch()
        tip = label(tr("Use headphones: the beat plays while you record, so you stay in time. "
                       "Or drop a voice note above. Every word must be said in the guide."),
                    "muted")
        self.box.insertWidget(2, card(tip, row))

        self.lyrics = QPlainTextEdit()
        self.lyrics.setPlaceholderText(tr("Paste the words here, one line per verse (optional)"))
        self.lyrics.setFixedHeight(120)
        self.box.addWidget(card(label("<b>" + tr("Song lyrics") + "</b>"), self.lyrics))

        self.already_me = check(tr("The guide is already my voice (no AI: clearest words)"), False)
        self.already_me.toggled.connect(self.app.refresh)
        self.preset = QComboBox()
        for name in fx.PRESETS:
            self.preset.addItem(tr(name), name)
        self.flow = flow_combo()
        rows = [self.already_me]
        for text, combo in (("Style", self.preset), ("Flow", self.flow)):
            r = QHBoxLayout()
            r.addWidget(label(tr(text), wrap=False))
            r.addStretch()
            r.addWidget(combo)
            rows.append(r)
        self.box.addWidget(card(*rows))

    def ready(self):
        recording = self.recorder.take is not None
        has_voice = self.already_me.isChecked() or paths.profile().is_file()
        return super().ready() and has_voice and not recording

    def extra(self):
        return {"beat": self.beat.path}

    def options(self):
        return {**fx.PRESETS[self.preset.currentData()], "flow": self.flow.currentData(),
                "already_me": self.already_me.isChecked(), "lyrics": self.lyrics.toPlainText(),
                "echo": True, "noise": True, "pitch": "0",
                "steps": int(self.app.settings.value("steps", 30)), "key": "auto"}


class SettingsPage(QScrollArea):
    def __init__(self, app):
        super().__init__()
        self.setWidgetResizable(True)
        inner = QWidget(objectName="page")
        box = QVBoxLayout(inner)
        box.setContentsMargins(32, 26, 32, 20)
        box.setSpacing(14)
        box.addWidget(label(tr("Settings"), "title"))
        box.addWidget(label(tr("Appearance, language and folders."), "muted"))
        look, lang = QComboBox(), QComboBox()
        for key, text in (("dark", "Dark"), ("light", "Light")):
            look.addItem(tr(text), key)
        for key, text in LANGUAGES.items():
            lang.addItem(text, key)
        look.setCurrentIndex(look.findData(app.settings.value("theme", "dark")))
        lang.setCurrentIndex(lang.findData(language()))
        look.activated.connect(lambda _: app.change("theme", look.currentData()))
        lang.activated.connect(lambda _: app.change("language", lang.currentData()))
        rows = []
        for text, combo in (("Theme", look), ("Language", lang)):
            r = QHBoxLayout()
            r.addWidget(label(tr(text), wrap=False))
            r.addStretch()
            r.addWidget(combo)
            rows.append(r)
        box.addWidget(card(*rows))
        folder = QHBoxLayout()
        app.out_label = label(app.output_dir(), "muted")
        change = QPushButton(tr("Change"))
        change.clicked.connect(app.choose_output)
        folder.addWidget(app.out_label, 1)
        folder.addWidget(change)
        box.addWidget(card(label("<b>" + tr("Results folder") + "</b>"), folder))
        again = QPushButton(tr("Run the welcome setup again"))
        again.clicked.connect(app.restart_setup)
        box.addWidget(again, 0, Qt.AlignLeft)
        box.addStretch()
        box.addWidget(label(f"Xelo v{version()}  ·  © 2026 Adryh Projects", "small"))
        self.setWidget(inner)


class Main(QMainWindow):
    def __init__(self, show_settings=False):
        super().__init__()
        self.setWindowTitle("Xelo")
        self.setWindowIcon(logo_pixmap(256))
        self.resize(1080, 780)
        self.setMinimumSize(920, 640)
        self.settings = QSettings("Adryh01", "Xelo")
        self.process = None
        self.job_file = None
        self.on_change = self.on_setup = None
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)

        root = QWidget(objectName="window")
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        side = QFrame(objectName="side")
        side.setFixedWidth(230)
        sbox = QVBoxLayout(side)
        sbox.setContentsMargins(16, 22, 16, 16)
        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(Logo(42))
        head.addWidget(label("Xelo", "brand", wrap=False))
        head.addStretch()
        sbox.addLayout(head)
        sbox.addSpacing(26)
        self.stack = QStackedWidget()
        self.pages = [SplitPage(self), CleanPage(self), VoicePage(self), GuidePage(self),
                      MixPage(self), SettingsPage(self)]
        self.nav = []
        group = QButtonGroup(self)
        names = (("split", "Split"), ("clean", "Clean"), ("voice", "My voice"), ("guide", "Voice note"),
                 ("mix", "Mix"),
                 ("settings", "Settings"))
        for i, ((kind, text), page) in enumerate(zip(names, self.pages)):
            button = QPushButton("  " + tr(text), objectName="nav")
            button.setIcon(nav_icon(kind))
            button.setIconSize(QSize(20, 20))
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _=False, n=i: self.stack.setCurrentIndex(n))
            group.addButton(button)
            self.nav.append(button)
            if kind == "settings":
                sbox.addStretch()
            sbox.addWidget(button)
            self.stack.addWidget(page)
        start = len(self.pages) - 1 if show_settings else 0
        self.nav[start].setChecked(True)
        self.stack.setCurrentIndex(start)
        sbox.addSpacing(12)
        sbox.addWidget(label("© 2026 Adryh Projects", "small"))
        layout.addWidget(side)

        right = QVBoxLayout()
        right.addWidget(self.stack, 1)
        bottom = QVBoxLayout()
        bottom.setContentsMargins(32, 0, 32, 20)
        status = QHBoxLayout()
        self.status = label(tr("Ready"), "muted")
        self.cancel = QPushButton(tr("Cancel"))
        self.cancel.clicked.connect(self.stop)
        self.cancel.hide()
        self.open_folder = QPushButton(tr("Open folder"))
        self.open_folder.hide()
        self.open_folder.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.folder)))
        status.addWidget(self.status, 1)
        status.addWidget(self.cancel)
        status.addWidget(self.open_folder)
        self.bar = QProgressBar(textVisible=False)
        self.bar.setRange(0, 100)
        self.results = QHBoxLayout()
        bottom.addLayout(status)
        bottom.addWidget(self.bar)
        bottom.addLayout(self.results)
        right.addLayout(bottom)
        layout.addLayout(right, 1)
        self.refresh()

    def output_dir(self):
        return self.settings.value("output", default_output())

    def choose_output(self):
        path = QFileDialog.getExistingDirectory(self, tr("Where should I save the results?"),
                                                self.output_dir())
        if path:
            self.settings.setValue("output", path)
            self.out_label.setText(path)

    def change(self, key, value):
        """Tema o lingua nuovi: ricostruisce la finestra."""
        if self.process is not None:
            return
        self.settings.setValue(key, value)
        if self.on_change:
            QTimer.singleShot(0, self.on_change)

    def restart_setup(self):
        if self.process is None and self.on_setup:
            QTimer.singleShot(0, self.on_setup)

    def refresh(self):
        for page in getattr(self, "pages", []):
            if hasattr(page, "button"):
                page.button.setEnabled(self.process is None and page.ready())

    def play(self, path):
        url = QUrl.fromLocalFile(str(path))
        if (self.player.source() == url
                and self.player.playbackState() == QMediaPlayer.PlayingState):
            self.player.stop()
            return
        self.player.setSource(QUrl())
        self.player.setSource(url)
        self.player.play()

    def clear_results(self):
        self.player.setSource(QUrl())
        while self.results.count():
            item = self.results.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.open_folder.hide()

    def start(self, page):
        try:
            Path(self.output_dir()).mkdir(parents=True, exist_ok=True)
        except OSError:
            QMessageBox.warning(self, "Xelo", tr("I can't write to the results folder."))
            return
        self.clear_results()
        job = {"mode": page.mode, "input": page.drop.path, "output_dir": self.output_dir(),
               "options": page.options(), "lang": language(), **page.extra()}
        fd, self.job_file = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(job, f)
        self.buffer, self.log, self.error, self.done = "", [], None, False
        self.process = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUTF8", "1")
        env.insert("PYTHONUNBUFFERED", "1")
        self.process.setProcessEnvironment(env)
        self.process.setProcessChannelMode(QProcess.MergedChannels)
        self.process.readyReadStandardOutput.connect(self.read_output)
        self.process.finished.connect(self.finished)
        python = sys.executable.replace("pythonw.exe", "python.exe")
        self.process.start(python, [str(Path(__file__).parent / "worker.py"),
                                    "--job", self.job_file])
        self.bar.setRange(0, 0)
        self.status.setText(tr("Starting…"))
        self.cancel.show()
        self.refresh()

    def read_output(self):
        self.buffer += bytes(self.process.readAllStandardOutput()).decode("utf-8", "replace")
        parts = re.split(r"[\r\n]", self.buffer)
        self.buffer = parts.pop()
        for line in parts:
            if line.startswith("@XELO "):
                self.on_event(json.loads(line[6:]))
                continue
            self.log.append(line)
            percent = re.search(r"(\d{1,3})%\|", line)
            if percent:
                self.bar.setRange(0, 100)
                self.bar.setValue(int(percent.group(1)))

    def on_event(self, data):
        if data["type"] == "step":
            self.bar.setRange(0, 0)
            self.status.setText(data["text"] + "…")
        elif data["type"] == "error":
            self.error = data["text"]
        elif data["type"] == "done":
            self.done = True
            self.folder = data["folder"]
            for item in data["files"]:
                button = QPushButton("▶  " + item["label"])
                button.clicked.connect(lambda _=False, p=item["path"]: self.play(p))
                self.results.addWidget(button)
            self.results.addStretch()
            self.open_folder.show()

    def finished(self, *_):
        if self.process is None:
            return
        self.read_output()
        (paths.home() / "xelo.log").write_text("\n".join(self.log[-500:]), encoding="utf-8")
        self.process = None
        Path(self.job_file).unlink(missing_ok=True)
        self.cancel.hide()
        self.bar.setRange(0, 100)
        self.bar.setValue(100 if self.done else 0)
        if self.done:
            self.status.setText(tr("Done ✓"))
        else:
            self.status.setText(tr("Failed"))
            QMessageBox.warning(self, "Xelo", (self.error or tr("Something went wrong."))
                                + f"\n\nLog: {paths.home() / 'xelo.log'}")
        self.refresh()

    def stop(self):
        if self.process is None:
            return
        process, self.process = self.process, None
        process.finished.disconnect()
        if sys.platform == "win32":  # chiude anche i processi figli
            subprocess.run(["taskkill", "/PID", str(process.processId()), "/T", "/F"],
                           capture_output=True, creationflags=paths.NO_WINDOW)
        process.kill()
        process.waitForFinished(3000)
        Path(self.job_file).unlink(missing_ok=True)
        self.cancel.hide()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.status.setText(tr("Cancelled"))
        self.refresh()

    def closeEvent(self, event):
        self.stop()
        event.accept()


class Xelo:
    """Passa tra primo avvio e finestra principale."""

    def __init__(self, app):
        self.app, self.window = app, None
        self.settings = QSettings("Adryh01", "Xelo")
        if int(self.settings.value("onboarded", 0)):
            self.open_main()
        else:
            self.open_setup()

    def show(self, window):
        old, self.window = self.window, window
        if old:
            window.move(old.pos())
        window.show()
        if old:
            old.close()
            old.deleteLater()

    def open_setup(self):
        setup = Onboarding(self.app, self.settings, default_output())
        setup.setWindowIcon(logo_pixmap(256))
        setup.finished.connect(self.open_main)
        self.show(setup)

    def open_main(self, show_settings=False):
        set_language(self.settings.value("language", detected_language()))
        theme.apply(self.app, self.settings.value("theme", "dark"))
        window = Main(show_settings)
        window.on_change = lambda: self.open_main(True)
        window.on_setup = self.open_setup
        self.show(window)


def main():
    paths.prepare_env()
    paths.home().mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":  # nella barra di Windows usa l'icona di Xelo, non di Python
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("AdryhProjects.Xelo")
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    theme.load_fonts(app)
    app.xelo = Xelo(app)  # tiene vive le finestre
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
