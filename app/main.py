"""Xelo - interfaccia grafica (bianco e nero) - by @Adryh01."""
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
from PySide6.QtCore import QProcess, QProcessEnvironment, QSettings, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtWidgets import (QApplication, QButtonGroup, QCheckBox, QComboBox, QFileDialog,
                               QFrame, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QPlainTextEdit,
                               QProgressBar, QPushButton, QScrollArea, QSlider, QStackedWidget,
                               QVBoxLayout, QWidget)

import audio_utils as au
import fx
import paths

AUDIO_EXT = (".wav", ".mp3", ".flac", ".m4a", ".ogg", ".opus", ".aac", ".aiff",
             ".mp4", ".mov", ".mkv", ".webm")
FILTER = "Audio e video (" + " ".join("*" + e for e in AUDIO_EXT) + ")"

STYLE = """
QPlainTextEdit { background: #000; border: 1px solid #333; border-radius: 8px; padding: 6px; }
QSlider { background: transparent; }
QSlider::groove:horizontal { height: 4px; background: #333; border-radius: 2px; }
QSlider::sub-page:horizontal { background: #fff; border-radius: 2px; }
QSlider::handle:horizontal { background: #fff; width: 14px; margin: -6px 0; border-radius: 7px; }
* { font-family: 'Segoe UI Variable', 'Segoe UI', 'Inter', sans-serif; font-size: 14px; color: #f4f4f4; }
QMainWindow, #root, QStackedWidget, QScrollArea, #page { background: #0a0a0a; border: none; }
#side { background: #000; border-right: 1px solid #1f1f1f; }
#logo { font-size: 30px; font-weight: 900; letter-spacing: 8px; }
#muted { color: #8b8b8b; }
#title { font-size: 26px; font-weight: 700; }
#nav { text-align: left; padding: 12px 16px; border: none; border-radius: 10px; background: transparent; color: #9a9a9a; font-weight: 600; }
#nav:hover { background: #141414; color: #fff; }
#nav:checked { background: #fff; color: #000; }
#drop { border: 2px dashed #3a3a3a; border-radius: 16px; background: #111; }
#drop[active="true"] { border-color: #fff; background: #1a1a1a; }
#card { background: #111; border: 1px solid #222; border-radius: 14px; }
#card QLabel { background: transparent; }
QPushButton { background: #111; border: 1px solid #333; border-radius: 10px; padding: 9px 18px; }
QPushButton:hover { border-color: #fff; }
QPushButton:disabled { color: #555; border-color: #222; }
#primary { background: #fff; color: #000; border: none; font-weight: 800; font-size: 15px; padding: 14px; }
#primary:hover { background: #d9d9d9; }
#primary:disabled { background: #2a2a2a; color: #666; }
QCheckBox { spacing: 10px; padding: 3px 0; background: transparent; }
QCheckBox::indicator { width: 16px; height: 16px; border: 1px solid #666; border-radius: 5px; background: #000; }
QCheckBox::indicator:checked { background: #fff; border: 4px solid #555; }
QComboBox { background: #000; border: 1px solid #333; border-radius: 8px; padding: 7px 12px; min-width: 220px; }
QComboBox QAbstractItemView { background: #111; selection-background-color: #fff; selection-color: #000; }
QProgressBar { background: #1a1a1a; border: none; border-radius: 3px; max-height: 6px; min-height: 6px; }
QProgressBar::chunk { background: #fff; border-radius: 3px; }
QScrollBar:vertical { background: transparent; width: 8px; }
QScrollBar::handle:vertical { background: #333; border-radius: 4px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
"""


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
    box = QCheckBox(text)
    box.setChecked(on)
    return box


def version():
    file = Path(__file__).with_name("VERSION")
    return file.read_text().strip() if file.is_file() else "dev"


class DropZone(QFrame):
    changed = Signal()

    def __init__(self, title="Trascina qui la canzone o l'audio"):
        super().__init__(objectName="drop")
        self.path = None
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(130)
        box = QVBoxLayout(self)
        box.setAlignment(Qt.AlignCenter)
        self.name = label(title, wrap=True)
        self.name.setAlignment(Qt.AlignCenter)
        self.name.setStyleSheet("font-size:16px;font-weight:600;background:transparent")
        hint = label("oppure clicca per sceglierlo  ·  WAV, MP3, M4A, FLAC, MP4, MOV", "muted")
        hint.setAlignment(Qt.AlignCenter)
        hint.setStyleSheet("background:transparent")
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
        path, _f = QFileDialog.getOpenFileName(self, "Scegli un audio", "", FILTER)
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
        self.box.addWidget(label(title, "title"))
        self.box.addWidget(label(subtitle, "muted"))
        self.drop = DropZone()
        self.box.addWidget(self.drop)
        self.build()
        self.button = QPushButton(button, objectName="primary")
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
        super().__init__(app, "split", "Separa voce e beat",
                         "Ottieni due file separati: Voce e Beat.", "SEPARA")


class CleanOptions:
    def add_clean(self):
        self.has_beat = check("Il file ha anche il beat (prima estraggo la voce)")
        self.doubles = check("Togli voci doppie e cori")
        self.echo = check("Togli eco e riverbero")
        self.noise = check("Togli rumori e fruscii")
        self.polish = check("Rifinitura: rombi, tic, sporco nelle pause, volume")
        self.box.addWidget(card(self.has_beat, self.doubles, self.echo, self.noise, self.polish))

    def clean_values(self):
        return {k: getattr(self, k).isChecked()
                for k in ("has_beat", "doubles", "echo", "noise", "polish")}


class CleanPage(Page, CleanOptions):
    def __init__(self, app):
        super().__init__(app, "clean", "Pulisci la voce",
                         "Via eco, rumori, doppie e sporcizia.", "PULISCI")

    def build(self):
        self.add_clean()

    def options(self):
        return self.clean_values()


class VoicePage(Page, CleanOptions):
    def __init__(self, app):
        self.stream = None
        self.frames = []
        super().__init__(app, "voice", "Trasforma nella mia voce",
                         "Stesse parole, flow, ritmo e intonazione: cambia solo la voce.",
                         "TRASFORMA NELLA MIA VOCE")

    def build(self):
        self.profile_state = label("")
        self.rec = QPushButton("●  Registra la mia voce")
        self.rec.clicked.connect(self.toggle_record)
        imp = QPushButton("Importa un file")
        imp.clicked.connect(self.import_voice)
        self.listen = QPushButton("▶  Ascolta")
        self.listen.clicked.connect(lambda: self.app.play(paths.profile()))
        row = QHBoxLayout()
        for w in (self.rec, imp, self.listen):
            row.addWidget(w)
        row.addStretch()
        tip = label("Canta o parla per 25-60 secondi in una stanza silenziosa, senza beat. "
                    "Più la registrazione è pulita, più ti somiglia.", "muted")
        self.box.insertWidget(2, card(self.profile_state, tip, row))

        self.pitch = QComboBox()
        for text, value in (("Automatica (consigliata per canzoni)", "auto"),
                            ("Parlato naturale (senza beat)", "parlato"),
                            ("Identica all'originale", "0"),
                            ("Un'ottava sopra", "12"), ("Un'ottava sotto", "-12")):
            self.pitch.addItem(text, value)
        self.quality = QComboBox()
        for text, value in (("Alta (consigliata)", 30), ("Massima (più lenta)", 50),
                            ("Veloce", 10)):
            self.quality.addItem(text, value)
        rows = []
        for text, combo in (("Tonalità", self.pitch), ("Qualità", self.quality)):
            r = QHBoxLayout()
            r.addWidget(label(text, wrap=False))
            r.addStretch()
            r.addWidget(combo)
            rows.append(r)
        self.box.addWidget(card(*rows))
        self.lyrics = QPlainTextEdit()
        self.lyrics.setPlaceholderText("Incolla qui le parole, una riga per verso (facoltativo)")
        self.lyrics.setFixedHeight(120)
        hint = label("Con il testo Xelo trova ogni parola, alza quelle mangiate e rende più "
                     "nitide le consonanti. Scrivi i numeri in lettere.", "muted")
        self.box.addWidget(card(label("<b>Testo della canzone</b>"), hint, self.lyrics))
        self.add_clean()
        self.update_profile()

    def options(self):
        return {**self.clean_values(), "pitch": self.pitch.currentData(),
                "steps": self.quality.currentData(),
                "lyrics": self.lyrics.toPlainText()}

    def ready(self):
        return super().ready() and paths.profile().is_file() and self.stream is None

    def update_profile(self):
        exists = paths.profile().is_file()
        self.profile_state.setText("<b>✓ La tua voce è salvata</b>" if exists
                                   else "<b>1. Aggiungi la tua voce</b> (si fa una volta sola)")
        self.listen.setEnabled(exists)

    def save_profile(self, data, sr):
        ref = au.voice_reference(data, sr)
        if len(ref) < sr * 5:
            QMessageBox.warning(self, "Xelo", "Ho sentito meno di 5 secondi di voce. "
                                "Riprova parlando più vicino al microfono.")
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
                QMessageBox.warning(self, "Xelo", f"Microfono non disponibile: {exc}")
                return
            self.started = time.time()
            self.timer = QTimer(self)
            self.timer.timeout.connect(lambda: self.rec.setText(
                f"■  Ferma ({int(time.time() - self.started)} s)"))
            self.timer.start(200)
        else:
            self.stream.stop()
            self.stream.close()
            self.stream = None
            self.timer.stop()
            self.rec.setText("●  Registra la mia voce")
            if self.frames:
                self.save_profile(np.concatenate(self.frames), au.SR)
        self.app.refresh()

    def import_voice(self):
        path, _ = QFileDialog.getOpenFileName(self, "Scegli un audio con la TUA voce", "", FILTER)
        if not path:
            return
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            wav = Path(tmp) / "v.wav"
            result = subprocess.run([paths.ffmpeg(), "-y", "-loglevel", "error", "-i", path,
                                     "-vn", "-ac", "1", "-ar", str(au.SR), str(wav)],
                                    capture_output=True, creationflags=paths.NO_WINDOW)
            if result.returncode != 0:
                QMessageBox.warning(self, "Xelo", "Non riesco a leggere questo file.")
                return
            data, sr = au.read(wav)
        self.save_profile(data, sr)


class MixPage(Page):
    def __init__(self, app):
        super().__init__(app, "mix", "Mix della voce",
                         "Autotune, EQ, compressore, delay, riverbero e master.", "FAI IL MIX")

    def build(self):
        self.beat = DropZone("Trascina qui il beat (facoltativo)")
        self.beat.changed.connect(self.app.refresh)
        self.box.addWidget(self.beat)
        self.has_beat = check("Il primo file è la canzone intera (separo io voce e beat)", False)
        self.box.addWidget(label("Voce e beat separati devono partire dallo stesso punto.", "muted"))

        self.preset = QComboBox()
        self.preset.addItems(list(fx.PRESETS))
        self.key = QComboBox()
        self.key.addItem("Automatica", "auto")
        for mode, text in (("min", "minore"), ("maj", "maggiore")):
            for i, note in enumerate(fx.NOTES):
                self.key.addItem(f"{note} {text}", f"{i}:{mode}")
        rows = [self.has_beat]
        for text, combo in (("Stile", self.preset), ("Tonalità", self.key)):
            r = QHBoxLayout()
            r.addWidget(label(text, wrap=False))
            r.addStretch()
            r.addWidget(combo)
            rows.append(r)
        self.sliders = {}
        for key, text, low, high, unit in (("autotune", "Autotune", 0, 100, "%"),
                                           ("reverb", "Riverbero", 0, 100, "%"),
                                           ("delay", "Delay", 0, 100, "%"),
                                           ("air", "Air (aria)", 0, 100, "%"),
                                           ("voice_db", "Volume voce", -6, 6, " dB")):
            slider = QSlider(Qt.Horizontal)
            slider.setRange(low, high)
            value = label("", wrap=False)
            value.setFixedWidth(52)
            slider.valueChanged.connect(lambda v, w=value, u=unit: w.setText(f"{v}{u}"))
            value.setText(f"0{unit}")
            r = QHBoxLayout()
            name = label(text, wrap=False)
            name.setFixedWidth(110)
            r.addWidget(name)
            r.addWidget(slider, 1)
            r.addWidget(value)
            rows.append(r)
            self.sliders[key] = slider
        self.box.addWidget(card(*rows))
        self.preset.currentTextChanged.connect(self.apply_preset)
        self.apply_preset(self.preset.currentText())

    def apply_preset(self, name):
        amount, self.speed, reverb, delay, air = fx.PRESETS[name]
        for key, value in (("autotune", amount), ("reverb", reverb), ("delay", delay),
                           ("air", air)):
            self.sliders[key].setValue(value)

    def extra(self):
        return {"beat": self.beat.path} if not self.has_beat.isChecked() else {}

    def options(self):
        return {"has_beat": self.has_beat.isChecked(), "key": self.key.currentData(),
                "speed": self.speed,
                **{k: s.value() for k, s in self.sliders.items()}}


class Main(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Xelo")
        self.resize(1040, 760)
        self.setMinimumSize(880, 620)
        self.settings = QSettings("Adryh01", "Xelo")
        self.process = None
        self.job_file = None
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)

        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        side = QFrame(objectName="side")
        side.setFixedWidth(230)
        sbox = QVBoxLayout(side)
        sbox.setContentsMargins(18, 24, 18, 18)
        sbox.addWidget(label("XELO", "logo"))
        sbox.addWidget(label("audio studio · 100% sul tuo PC", "muted"))
        sbox.addSpacing(26)
        self.stack = QStackedWidget()
        self.pages = [SplitPage(self), CleanPage(self), VoicePage(self), MixPage(self)]
        group = QButtonGroup(self)
        for i, (text, page) in enumerate(zip(("Separa", "Pulisci", "La mia voce", "Mix"), self.pages)):
            button = QPushButton(text, objectName="nav")
            button.setCheckable(True)
            button.setChecked(i == 0)
            button.clicked.connect(lambda _=False, n=i: self.stack.setCurrentIndex(n))
            group.addButton(button)
            sbox.addWidget(button)
            self.stack.addWidget(page)
        sbox.addStretch()
        out_btn = QPushButton("Cartella risultati")
        out_btn.clicked.connect(self.choose_output)
        self.out_label = label("", "muted")
        sbox.addWidget(self.out_label)
        sbox.addWidget(out_btn)
        sbox.addSpacing(10)
        sbox.addWidget(label(f"by @Adryh01  ·  v{version()}", "muted"))
        layout.addWidget(side)

        right = QVBoxLayout()
        right.addWidget(self.stack, 1)
        bottom = QVBoxLayout()
        bottom.setContentsMargins(32, 0, 32, 20)
        status = QHBoxLayout()
        self.status = label("Pronto", "muted")
        self.cancel = QPushButton("Annulla")
        self.cancel.clicked.connect(self.stop)
        self.cancel.hide()
        self.open_folder = QPushButton("Apri cartella")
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
        self.update_out_label()
        self.refresh()

    def output_dir(self):
        return self.settings.value("output", str(Path.home() / "Music" / "Xelo"))

    def update_out_label(self):
        self.out_label.setText(self.output_dir())

    def choose_output(self):
        path = QFileDialog.getExistingDirectory(self, "Dove salvo i risultati?", self.output_dir())
        if path:
            self.settings.setValue("output", path)
            self.update_out_label()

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
            QMessageBox.warning(self, "Xelo", "Non posso scrivere nella cartella risultati.")
            return
        self.clear_results()
        job = {"mode": page.mode, "input": page.drop.path, "output_dir": self.output_dir(),
               "options": page.options(), **page.extra()}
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
        self.status.setText("Avvio…")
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
            self.status.setText("Fatto ✓")
        else:
            self.status.setText("Non riuscito")
            QMessageBox.warning(self, "Xelo", (self.error or "Qualcosa è andato storto.")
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
        self.status.setText("Annullato")
        self.refresh()

    def closeEvent(self, event):
        self.stop()
        event.accept()


def main():
    paths.prepare_env()
    paths.home().mkdir(parents=True, exist_ok=True)
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)
    window = Main()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
