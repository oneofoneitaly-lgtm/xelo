"""Pagina Impostazioni."""
import shutil
import threading
from pathlib import Path

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QComboBox, QMessageBox, QScrollArea, QVBoxLayout, QWidget

import fx
import hardware
import paths
import update
from i18n import LANGUAGES, language, tr
from ui import Segmented, button, card, header, label, row, separator
from widgets import Switch

FORMATS = (("WAV", "wav"), ("WAV 16-bit", "wav16"), ("FLAC", "flac"), ("MP3 320 kbps", "mp3"))
DEFAULTS = {"theme": "dark", "scale": 100, "animations": 1, "format": "wav", "steps": 30,
            "style": "Melodic", "mic": "", "device": "auto", "open_done": 0, "sound_done": 1,
            "use_model": 1, "clear_words": 1,
            "pitch": 0, "word_help": 70, "strong": 0,
            "studio": 1, "studio_amount": 100}


def setting(settings, key):
    """Impostazione con il tipo giusto (il registro di Windows restituisce stringhe)."""
    stored = settings.value(key, DEFAULTS[key])
    return type(DEFAULTS[key])(stored)


def microphones():
    try:
        import sounddevice as sd
        apis = sd.query_hostapis()
        names = [d["name"] for d in sd.query_devices()
                 if d["max_input_channels"] > 0 and d["hostapi"] == apis[0].get("index", 0)]
        return list(dict.fromkeys(names))
    except Exception:  # nessun microfono o libreria audio assente
        return []


def microphone_index(settings):
    """Numero del microfono scelto, o None per quello predefinito di Windows."""
    wanted = setting(settings, "mic")
    if not wanted:
        return None
    try:
        import sounddevice as sd
        for i, device in enumerate(sd.query_devices()):
            if device["name"] == wanted and device["max_input_channels"] > 0:
                return i
    except Exception:
        pass
    return None


def folder_size(folder):
    return sum(f.stat().st_size for f in Path(folder).rglob("*") if f.is_file())


def combo(options, current, on_pick):
    box = QComboBox()
    for text, data in options:
        box.addItem(text, data)
    box.setCurrentIndex(max(0, box.findData(current)))
    box.activated.connect(lambda _: on_pick(box.currentData()))
    return box


class SettingsPage(QScrollArea):
    update_checked = Signal(str)
    pc_ready = Signal(str, str, str)

    def __init__(self, app, version):
        super().__init__()
        self.app, self.version = app, version
        s = app.settings
        self.setWidgetResizable(True)
        inner = QWidget(objectName="page")
        box = QVBoxLayout(inner)
        box.setContentsMargins(36, 30, 36, 24)
        box.setSpacing(14)
        box.addLayout(header("settings", tr("Settings"),
                             tr("Make Xelo work the way you like.")))

        def save(key):
            return lambda v: s.setValue(key, v)

        def switch(key):
            w = Switch("", bool(setting(s, key)))
            w.toggled.connect(lambda on: s.setValue(key, int(on)))
            return w

        def segmented(key, options, rebuild=False):
            w = Segmented(options, setting(s, key))
            w.picked.connect((lambda v: app.change(key, v)) if rebuild else save(key))
            return w

        def section(title, *rows):
            box.addWidget(label(title.upper(), "section"))
            items = []
            for i, item in enumerate(rows):
                if i:
                    items.append(separator())
                items.append(item)
            box.addWidget(card(*items))

        section(tr("Appearance"),
                row(tr("Theme"), segmented("theme", ((tr("Dark"), "dark"), (tr("Light"), "light"),
                                                     (tr("System"), "system")), True)),
                row(tr("Text size"), segmented("scale", ((tr("Small"), 90), (tr("Normal"), 100),
                                                         (tr("Large"), 115)), True)),
                row(tr("Language"), combo([(n, c) for c, n in LANGUAGES.items()], language(),
                                          lambda v: app.change("language", v))),
                row(tr("Animations"), switch("animations")))

        mics = [(tr("Windows default"), "")] + [(m, m) for m in microphones()]
        section(tr("Audio"),
                row(tr("Output format"), combo(FORMATS, setting(s, "format"), save("format"))),
                row(tr("Default voice quality"),
                    segmented("steps", ((tr("Fast"), 10), (tr("High"), 30), (tr("Maximum"), 50)))),
                row(tr("Default style"), combo([(tr(n), n) for n in fx.PRESETS],
                                               setting(s, "style"), save("style"))),
                row(tr("Microphone"), combo(mics, setting(s, "mic"), save("mic"))),
                row(tr("Processing"),
                    segmented("device", ((tr("Automatic"), "auto"), (tr("Processor only"), "cpu"))),
                    hint=tr("Use 'Processor only' if the graphics card runs out of memory.")))

        section(tr("When a job is done"),
                row(tr("Open the results folder"), switch("open_done")),
                row(tr("Play a sound"), switch("sound_done")))

        self.folder = label(app.output_dir(), "small")
        app.out_label = self.folder
        folder_row = row(tr("Results folder"), button(tr("Open folder"), on_click=self.open_results),
                         button(tr("Change"), on_click=app.choose_output))
        folder_row.itemAt(0).layout().addWidget(self.folder)
        self.delete = button(tr("Delete"), "danger", self.delete_voice)
        self.delete.setEnabled(paths.profile().is_file() or paths.model().is_file())
        section(tr("Files"), folder_row,
                row(tr("Saved voice"),
                    button(tr("▶  Listen"), on_click=lambda: app.play(paths.profile())),
                    self.delete),
                row(tr("Log file"), button(tr("Open folder"), on_click=lambda: self.open_path(
                    paths.home()))))

        self.gpu, self.cpu, self.disk = (label("…", "muted", False) for _ in range(3))
        section(tr("Your PC"), row(tr("Graphics card"), self.gpu),
                row(tr("Processor"), self.cpu), row(tr("Space used by Xelo"), self.disk))

        self.update_text = label(f"v{version}", "muted", False)
        self.check = button(tr("Check for updates"), on_click=self.check_updates)
        section(tr("About"),
                row("Xelo", self.update_text, self.check, hint="© 2026 Adryh Projects"),
                row(tr("Welcome setup"), button(tr("Run again"), on_click=app.restart_setup)),
                row(tr("Reset settings"), button(tr("Reset"), "danger", self.reset)))
        box.addStretch()
        self.setWidget(inner)
        self.update_checked.connect(self.show_update)
        self.pc_ready.connect(self.show_pc)
        self.scanned = False

    def showEvent(self, event):
        super().showEvent(event)
        if not self.scanned:  # solo quando serve: leggere il PC richiede un momento
            self.scanned = True
            threading.Thread(target=self.scan, daemon=True).start()

    def scan(self):
        info = hardware.detect()
        gpu = info["gpu"][0] if info["gpu"] else (info["adapter"] or tr("No NVIDIA card"))
        used = f"{folder_size(paths.home()) / 1e9:.1f} GB" if paths.home().is_dir() else "0 GB"
        try:
            self.pc_ready.emit(gpu, f"{info['cpu']}  ·  {info['ram']} GB RAM", used)
        except RuntimeError:
            pass  # finestra già chiusa

    def show_pc(self, gpu, cpu, disk):
        self.gpu.setText(gpu)
        self.cpu.setText(cpu)
        self.disk.setText(disk)

    def open_path(self, folder):
        Path(folder).mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def open_results(self):
        try:
            self.open_path(self.app.output_dir())
        except OSError:
            QMessageBox.warning(self, "Xelo", tr("I can't write to the results folder."))

    def delete_voice(self):
        if self.app.process is not None:
            return
        answer = QMessageBox.question(self, "Xelo", tr("Delete your saved voice, recordings and trained model?"))
        if answer == QMessageBox.Yes:
            self.app.release_player()
            for file in (paths.profile(), paths.model(), paths.model_config(), paths.model_info()):
                file.unlink(missing_ok=True)
            shutil.rmtree(paths.recordings(), ignore_errors=True)
            shutil.rmtree(paths.recordings_clean(), ignore_errors=True)
            paths.profile_clean().unlink(missing_ok=True)
            self.delete.setEnabled(False)
            self.app.voice_changed()

    def reset(self):
        if self.app.process is not None:
            return
        answer = QMessageBox.question(self, "Xelo", tr("Restore all settings to default?"))
        if answer == QMessageBox.Yes:
            for key in list(DEFAULTS) + ["output"]:
                self.app.settings.remove(key)
            self.app.change("theme", "dark")

    def check_updates(self):
        self.check.setEnabled(False)
        self.update_text.setText(tr("Checking…"))

        def work():
            try:
                found = update.check(self.version)
                message = (tr("Version {} is ready: close and reopen Xelo.", found[2]) if found
                           else tr("You have the latest version."))
            except Exception:  # senza internet
                message = tr("I can't check now: are you online?")
            try:
                self.update_checked.emit(message)
            except RuntimeError:
                pass

        threading.Thread(target=work, daemon=True).start()

    def show_update(self, message):
        self.update_text.setText(message)
        self.check.setEnabled(True)


def free_space():
    return shutil.disk_usage(paths.home().anchor or "/").free
