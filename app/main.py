"""Xelo - interfaccia grafica - © 2026 Adryh Projects."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import numpy as np
from PySide6.QtCore import QProcess, QProcessEnvironment, QSettings, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QFileDialog,
                               QFrame, QGridLayout, QHBoxLayout, QMainWindow, QMessageBox, QPlainTextEdit,
                               QProgressBar, QPushButton, QScrollArea, QSlider, QStackedWidget,
                               QVBoxLayout, QWidget)

import audio_utils as au
import fx
import paths
import theme
from guide import Recorder
from i18n import language, note, set_language, tr
from onboarding import Onboarding, detected_language
from settings_page import SettingsPage, microphone_index, setting
from ui import DropZone, Segmented, audio_filter, button, card, header, label, row, separator
from widgets import Logo, Switch, logo_pixmap, nav_icon, reveal

def default_output():
    return str(Path.home() / "Music" / "Xelo")

def check(text, on=True):
    return Switch(text, on)


def version():
    file = Path(__file__).with_name("VERSION")
    return file.read_text().strip() if file.is_file() else "dev"


class Page(QWidget):
    """Base: intestazione, zona file, opzioni, bottone."""

    def __init__(self, app, mode, title, subtitle, action):
        super().__init__()
        self.app, self.mode = app, mode
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll, 1)
        inner = QWidget(objectName="page")
        self.box = QVBoxLayout(inner)
        self.box.setContentsMargins(36, 30, 36, 20)
        self.box.setSpacing(16)
        self.box.addLayout(header(mode, tr(title), tr(subtitle)))
        self.drop = DropZone()
        self.box.addWidget(self.drop)
        self.build()
        self.button = button(tr(action) + "   →", "primary", lambda: app.start(self))
        self.button.setEnabled(False)
        self.drop.changed.connect(app.refresh)
        footer = QHBoxLayout()  # il bottone resta sempre visibile
        footer.setContentsMargins(36, 8, 36, 10)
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
        self.box.addWidget(card(self.has_beat, separator(), self.doubles, self.echo, self.noise,
                                self.polish, title=tr("Cleaning")))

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
        self.profile_state = label("", "cardtitle")
        self.rec = button(tr("●  Record my voice"), on_click=self.toggle_record)
        imp = button(tr("Import a file"), on_click=self.import_voice)
        self.listen = button(tr("▶  Listen"), on_click=lambda: self.app.play(paths.profile()))
        buttons = QHBoxLayout()
        for w in (self.rec, imp, self.listen):
            buttons.addWidget(w)
        buttons.addStretch()
        tip = label(tr("Sing or talk for 25-60 seconds in a quiet room, with no beat. "
                    "The cleaner the recording, the closer the result."), "muted")
        self.box.insertWidget(1, card(self.profile_state, tip, buttons))
        self.box.insertWidget(2, self.training_card())

        self.pitch, self.pitch_text = QSlider(Qt.Horizontal), label("", "muted", wrap=False)
        self.pitch.setRange(-24, 12)
        self.pitch.setPageStep(12)
        self.pitch.setFixedWidth(220)
        self.pitch.valueChanged.connect(self.show_pitch)
        self.pitch.setValue(setting(self.app.settings, "pitch"))
        self.show_pitch(self.pitch.value())
        self.spoken = check("", False)
        self.word_help = QSlider(Qt.Horizontal)
        self.word_help.setRange(0, 100)
        self.word_help.setFixedWidth(220)
        help_text = label("", "muted", wrap=False)
        help_text.setFixedWidth(46)
        self.word_help.valueChanged.connect(lambda v: (
            help_text.setText(f"{v}%"), self.app.settings.setValue("word_help", v)))
        self.word_help.setValue(setting(self.app.settings, "word_help"))
        help_text.setText(f"{self.word_help.value()}%")
        self.quality = QComboBox()
        for text, value in (("High (recommended)", 30), ("Maximum (slower)", 50),
                            ("Fast", 10)):
            self.quality.addItem(tr(text), value)
        self.quality.setCurrentIndex(
            max(0, self.quality.findData(int(self.app.settings.value("steps", 30)))))
        self.clear_words = check("", bool(setting(self.app.settings, "clear_words")))
        self.clear_words.toggled.connect(
            lambda on: self.app.settings.setValue("clear_words", int(on)))
        self.studio = check("", bool(setting(self.app.settings, "studio")))
        self.studio.toggled.connect(lambda on: self.app.settings.setValue("studio", int(on)))
        self.studio_amount = QSlider(Qt.Horizontal)
        self.studio_amount.setRange(0, 100)
        self.studio_amount.setFixedWidth(220)
        studio_text = label("", "muted", wrap=False)
        studio_text.setFixedWidth(46)
        self.studio_amount.valueChanged.connect(lambda v: (
            studio_text.setText(f"{v}%"), self.app.settings.setValue("studio_amount", v)))
        self.studio_amount.setValue(setting(self.app.settings, "studio_amount"))
        studio_text.setText(f"{self.studio_amount.value()}%")
        self.box.addWidget(card(
            row(tr("Key"), self.pitch_text, self.pitch,
                hint=tr("Lower or higher, one semitone at a time. 12 = one octave.")),
            row(tr("Spoken voice (no beat)"), self.spoken),
            row(tr("Quality"), self.quality),
            row(tr("Clearer words"), self.clear_words,
                hint=tr("Three attempts for every phrase, keeping the clearest. Slower.")),
            row(tr("Studio sound"), self.studio,
                hint=tr("Removes room echo and noise, then warms and polishes the voice.")),
            row(tr("Studio amount"), studio_text, self.studio_amount),
            row(tr("Consonant help"), help_text, self.word_help,
                hint=tr("Shapes your voice on consonants. Only your voice is heard.")),
            title=tr("Voice")))
        self.lyrics = QPlainTextEdit()
        self.lyrics.setPlaceholderText(tr("Paste the words here, one line per verse (optional)"))
        self.lyrics.setFixedHeight(120)
        hint = label(tr("With the lyrics, Xelo finds every word, lifts the mumbled ones and "
                        "sharpens consonants. Write numbers as words."), "muted")
        self.box.addWidget(card(hint, self.lyrics, title=tr("Song lyrics")))
        self.add_clean()
        # per la conversione: gate e antirumore possono mangiare le consonanti
        self.noise.setChecked(False)
        self.polish.setChecked(False)
        self.update_profile()

    def show_pitch(self, value):
        self.app.settings.setValue("pitch", value)
        if value == 0:
            text = tr("Same as original")
        elif value % 12 == 0:
            text = tr("{} octave(s)", f"{value // 12:+d}")
        else:
            text = tr("{} semitones (beat moves too)", f"{value:+d}")
        self.pitch_text.setText(text)

    def training_card(self):
        hint = label(tr("Xelo studies your voice and sounds much more like you. Add only your "
                        "voice, singing and talking, with no beat and no autotune: at least "
                        "1 minute, 10 or more is much better."), "muted")
        self.material = label("", "rowtitle")
        self.add_takes = button(tr("Add recordings"), on_click=self.import_takes)
        self.clear_takes = button(tr("Empty"), "ghost", self.remove_takes)
        self.train_button = button(tr("Train my voice"), "primary", self.train)
        buttons = QHBoxLayout()
        buttons.addWidget(self.add_takes)
        buttons.addWidget(self.clear_takes)
        buttons.addStretch()
        buttons.addWidget(self.train_button)
        self.use_model = check(tr("Use the trained voice"),
                               bool(setting(self.app.settings, "use_model")))
        self.use_model.toggled.connect(
            lambda on: self.app.settings.setValue("use_model", int(on)))
        self.strength = Segmented(((tr("Normal"), 0), (tr("Intensive"), 1)),
                                  setting(self.app.settings, "strong"))
        self.strength.picked.connect(lambda v: self.app.settings.setValue("strong", v))
        return card(hint, self.material, buttons, separator(),
                    row(tr("Training"), self.strength,
                        hint=tr("Intensive: more similar, about 3 times longer.")),
                    self.use_model,
                    title=tr("Train my voice (most realistic)"))

    def add_take(self, source):
        """Copia una registrazione (qualsiasi formato) nel materiale di allenamento."""
        folder = paths.recordings()
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"{time.time_ns()}.wav"
        result = subprocess.run([paths.ffmpeg(), "-y", "-loglevel", "error", "-i", str(source),
                                 "-vn", "-ac", "1", "-ar", str(au.SR), str(target)],
                                capture_output=True, creationflags=paths.NO_WINDOW)
        if result.returncode != 0:
            target.unlink(missing_ok=True)
            return None
        return target

    def import_takes(self):
        files, _ = QFileDialog.getOpenFileNames(self, tr("Choose audio with YOUR voice"), "",
                                                audio_filter())
        added = [take for take in map(self.add_take, files) if take]
        if len(added) < len(files):
            QMessageBox.warning(self, "Xelo", tr("I can't read this file."))
        if added and not paths.profile().is_file():
            self.save_profile(*au.read(added[0]))
        self.update_profile()
        self.app.refresh()

    def remove_takes(self):
        answer = QMessageBox.question(self, "Xelo", tr("Remove all the training recordings?"))
        if answer == QMessageBox.Yes:
            shutil.rmtree(paths.recordings(), ignore_errors=True)
            shutil.rmtree(paths.recordings_clean(), ignore_errors=True)
            paths.profile_clean().unlink(missing_ok=True)
            self.update_profile()

    def minutes(self):
        # WAV mono 16 bit o superiore: la durata si legge dall'intestazione
        return sum(au.seconds(f) for f in paths.recordings().glob("*.wav")) / 60

    def update_training(self):
        minutes = self.minutes()
        text = tr("Recordings: {} min", f"{minutes:.1f}")
        if paths.model().is_file():
            text += "   ·   " + tr("✓ Voice trained")
        self.material.setText(text)
        self.clear_takes.setEnabled(minutes > 0)
        self.use_model.setVisible(paths.model().is_file())
        self.train_button.setEnabled(minutes >= 1 and self.app.process is None
                                     and self.stream is None)

    def train(self):
        answer = QMessageBox.question(
            self, "Xelo", tr("Training can take from a few minutes (NVIDIA card) to hours "
                             "(processor only). Leave the PC on and plugged in. Start now?"))
        if answer == QMessageBox.Yes:
            self.app.launch({"mode": "train", "options": {
                "strong": bool(setting(self.app.settings, "strong"))}})

    def options(self):
        return {**self.clean_values(), "use_model": self.use_model.isChecked(),
                "clear_words": self.clear_words.isChecked(),
                "pitch": "parlato" if self.spoken.isChecked() else str(self.pitch.value()),
                "word_help": self.word_help.value(), "studio": self.studio.isChecked(),
                "studio_amount": self.studio_amount.value(),
                "steps": self.quality.currentData(),
                "lyrics": self.lyrics.toPlainText()}

    def ready(self):
        return super().ready() and paths.profile().is_file() and self.stream is None

    def update_profile(self):
        exists = paths.profile().is_file()
        self.profile_state.setText(tr("✓ Your voice is saved" if exists
                                      else "1. Add your voice (only once)"))
        self.listen.setEnabled(exists)
        self.update_training()

    def save_take(self, data):
        if len(data) >= au.SR * 3:
            paths.recordings().mkdir(parents=True, exist_ok=True)
            au.write(paths.recordings() / f"{time.time_ns()}.wav", data, au.SR)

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
                                             device=microphone_index(self.app.settings),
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
                data = np.concatenate(self.frames)
                self.save_take(data)  # ogni registrazione vale anche per l'allenamento
                self.save_profile(data, au.SR)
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
        self.add_take(path)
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
        self.beat = DropZone("Drop the beat here (optional)", compact=True)
        self.beat.changed.connect(self.app.refresh)
        self.box.addWidget(self.beat)
        self.has_beat = check(tr("The first file is the full song (I split vocals and beat)"), False)
        self.box.addWidget(label(tr("Separate vocals and beat must start at the same point."), "small"))

        self.preset = QComboBox()
        for name in fx.PRESETS:
            self.preset.addItem(tr(name), name)
        self.key = QComboBox()
        self.key.addItem(tr("Automatic"), "auto")
        for mode, text in (("min", "minor"), ("maj", "major")):
            for i in range(12):
                self.key.addItem(f"{note(i)} {tr(text)}", f"{i}:{mode}")
        self.flow = flow_combo()
        self.preset.setCurrentIndex(self.preset.findData(setting(self.app.settings, "style")))
        self.box.addWidget(card(self.has_beat, separator(), row(tr("Style"), self.preset),
                                row(tr("Flow"), self.flow), row(tr("Key"), self.key),
                                title=tr("Style")))
        rows = []
        self.sliders = {}
        for key, text, low, high, unit in (("autotune", "Autotune", 0, 100, "%"),
                                           ("reverb", "Reverb", 0, 100, "%"),
                                           ("delay", "Delay", 0, 100, "%"),
                                           ("air", "Air", 0, 100, "%"),
                                           ("voice_db", "Vocal volume", -6, 6, " dB")):
            slider = QSlider(Qt.Horizontal)
            slider.setRange(low, high)
            shown = label("", "muted", wrap=False)
            shown.setFixedWidth(56)
            shown.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            slider.valueChanged.connect(lambda v, w=shown, u=unit: w.setText(f"{v}{u}"))
            shown.setText(f"0{unit}")
            r = QHBoxLayout()
            name = label(tr(text), "rowtitle", wrap=False)
            name.setFixedWidth(130)
            r.addWidget(name)
            r.addWidget(slider, 1)
            r.addWidget(shown)
            rows.append(r)
            self.sliders[key] = slider
        self.box.addWidget(card(*rows, title=tr("Fine tuning")))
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
        self.beat = DropZone("Drop the beat here (optional)", compact=True)
        self.beat.changed.connect(self.app.refresh)
        self.box.addWidget(self.beat)
        self.recorder = Recorder(lambda: self.beat.path, self.app.refresh, self.drop.set_path,
                                 lambda: microphone_index(self.app.settings))
        buttons = QHBoxLayout()
        buttons.addWidget(self.recorder)
        buttons.addStretch()
        tip = label(tr("Use headphones: the beat plays while you record, so you stay in time. "
                       "Or drop a voice note above. Every word must be said in the guide."),
                    "muted")
        self.box.insertWidget(1, card(tip, buttons, title=tr("Record the guide")))

        self.lyrics = QPlainTextEdit()
        self.lyrics.setPlaceholderText(tr("Paste the words here, one line per verse (optional)"))
        self.lyrics.setFixedHeight(120)
        self.box.addWidget(card(self.lyrics, title=tr("Song lyrics")))

        self.already_me = check(tr("The guide is already my voice (no AI: clearest words)"), False)
        self.already_me.toggled.connect(self.app.refresh)
        self.preset = QComboBox()
        for name in fx.PRESETS:
            self.preset.addItem(tr(name), name)
        self.flow = flow_combo()
        self.preset.setCurrentIndex(self.preset.findData(setting(self.app.settings, "style")))
        self.box.addWidget(card(self.already_me, separator(), row(tr("Style"), self.preset),
                                row(tr("Flow"), self.flow), title=tr("Style")))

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
                "steps": int(self.app.settings.value("steps", 30)), "key": "auto",
                "use_model": bool(setting(self.app.settings, "use_model")),
                "clear_words": bool(setting(self.app.settings, "clear_words")),
                "word_help": setting(self.app.settings, "word_help"),
                "studio": bool(setting(self.app.settings, "studio")),
                "studio_amount": setting(self.app.settings, "studio_amount")}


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
        self.player.playbackStateChanged.connect(self.mark_playing)
        self.result_buttons = []

        root = QWidget(objectName="window")
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        side = QFrame(objectName="side")
        side.setFixedWidth(236)
        sbox = QVBoxLayout(side)
        sbox.setContentsMargins(16, 22, 16, 16)
        head = QHBoxLayout()
        head.setSpacing(12)
        head.addWidget(Logo(42))
        head.addWidget(label("Xelo", "brand", wrap=False))
        head.addStretch()
        sbox.addLayout(head)
        sbox.addSpacing(22)
        sbox.addWidget(label(tr("Tools").upper(), "section"))
        self.stack = QStackedWidget()
        self.pages = [SplitPage(self), CleanPage(self), VoicePage(self), GuidePage(self),
                      MixPage(self), SettingsPage(self, version())]
        self.nav = []
        group = QButtonGroup(self)
        names = (("split", "Split"), ("clean", "Clean"), ("voice", "My voice"), ("guide", "Voice note"),
                 ("mix", "Mix"),
                 ("settings", "Settings"))
        for i, ((kind, text), page) in enumerate(zip(names, self.pages)):
            item = QPushButton("  " + tr(text), objectName="nav")
            item.setIcon(nav_icon(kind))
            item.setIconSize(QSize(20, 20))
            item.setCheckable(True)
            item.setCursor(Qt.PointingHandCursor)
            item.clicked.connect(lambda _=False, n=i: self.go(n))
            group.addButton(item)
            self.nav.append(item)
            if kind == "settings":
                sbox.addStretch()
            sbox.addWidget(item)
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
        bottom.setContentsMargins(36, 0, 36, 18)
        panel = QFrame(objectName="status")
        inner = QVBoxLayout(panel)
        inner.setContentsMargins(18, 10, 12, 12)
        status = QHBoxLayout()
        self.status = label(tr("Ready"), "muted")
        self.cancel = button(tr("Cancel"), "danger", self.stop)
        self.cancel.hide()
        self.open_folder = button(tr("Open folder"), on_click=lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(self.folder)))
        self.open_folder.hide()
        status.addWidget(self.status, 1)
        status.addWidget(self.cancel)
        status.addWidget(self.open_folder)
        self.bar = QProgressBar(textVisible=False)
        self.bar.setRange(0, 100)
        self.bar.hide()  # compare solo mentre lavora
        self.results = QGridLayout()
        inner.addLayout(status)
        inner.addWidget(self.bar)
        inner.addLayout(self.results)
        bottom.addWidget(panel)
        right.addLayout(bottom)
        layout.addLayout(right, 1)
        self.refresh()

    def go(self, index):
        if index == self.stack.currentIndex():
            return
        self.stack.setCurrentIndex(index)
        if setting(self.settings, "animations"):
            reveal(self.stack.currentWidget(), rise=0, duration=220)

    def voice_changed(self):
        for page in self.pages:
            if isinstance(page, VoicePage):
                page.update_profile()
        self.refresh()

    def release_player(self):
        self.player.setSource(QUrl())

    def mark_playing(self, state):
        playing = state == QMediaPlayer.PlayingState
        for item, path in self.result_buttons:
            on = playing and self.player.source() == QUrl.fromLocalFile(path)
            item.setChecked(on)
            item.setText(("■  " if on else "▶  ") + item.property("title"))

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
            if isinstance(page, Page):
                page.button.setEnabled(self.process is None and page.ready())
            if isinstance(page, VoicePage):
                page.update_training()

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
        self.result_buttons = []
        while self.results.count():
            item = self.results.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.open_folder.hide()

    def start(self, page):
        self.launch({"mode": page.mode, "input": page.drop.path, "options": page.options(),
                     **page.extra()})

    def launch(self, job):
        try:
            Path(self.output_dir()).mkdir(parents=True, exist_ok=True)
        except OSError:
            QMessageBox.warning(self, "Xelo", tr("I can't write to the results folder."))
            return
        self.clear_results()
        job = {"output_dir": self.output_dir(), "lang": language(),
               "format": setting(self.settings, "format"), **job}
        self.mode = job["mode"]
        fd, self.job_file = tempfile.mkstemp(suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(job, f)
        self.buffer, self.log, self.error, self.done = "", [], None, False
        self.process = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUTF8", "1")
        env.insert("PYTHONUNBUFFERED", "1")
        if setting(self.settings, "device") == "cpu":
            env.insert("CUDA_VISIBLE_DEVICES", "-1")
        self.process.setProcessEnvironment(env)
        self.process.setProcessChannelMode(QProcess.MergedChannels)
        self.process.readyReadStandardOutput.connect(self.read_output)
        self.process.finished.connect(self.finished)
        python = sys.executable.replace("pythonw.exe", "python.exe")
        self.process.start(python, [str(Path(__file__).parent / "worker.py"),
                                    "--job", self.job_file])
        self.bar.setRange(0, 0)
        self.bar.show()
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
            for i, result in enumerate(data["files"]):
                item = button("▶  " + result["label"], "result",
                              lambda p=result["path"]: self.play(p))
                item.setCheckable(True)
                item.setProperty("title", result["label"])
                # il click non deve cambiare da solo lo stato: lo decide il lettore
                item.clicked.connect(lambda *_: self.mark_playing(self.player.playbackState()))
                self.results.addWidget(item, i // 2, i % 2)
                self.result_buttons.append((item, result["path"]))
            self.open_folder.setVisible(bool(data["files"]))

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
        self.bar.hide()
        if self.done:
            self.status.setText(tr("Done ✓"))
            if setting(self.settings, "sound_done"):
                QApplication.beep()
                QApplication.alert(self)
            if setting(self.settings, "open_done") and self.mode != "train":
                QDesktopServices.openUrl(QUrl.fromLocalFile(self.folder))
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
        self.bar.hide()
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
        theme.apply(self.app, setting(self.settings, "theme"), setting(self.settings, "scale"))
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
