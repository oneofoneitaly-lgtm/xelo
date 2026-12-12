"""Pagina 'Da vocale': una guida registrata + il testo -> il pezzo con la tua voce."""
import subprocess
import tempfile
import time
from pathlib import Path

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QMessageBox, QPushButton

import audio_utils as au
import paths
from i18n import tr


def load_beat(path):
    """Beat come array stereo 44.1 kHz."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        wav = Path(tmp) / "beat.wav"
        subprocess.run([paths.ffmpeg(), "-y", "-loglevel", "error", "-i", str(path), "-vn",
                        "-ac", "2", "-ar", str(au.SR), str(wav)], check=True,
                       capture_output=True, creationflags=paths.NO_WINDOW)
        return au.read(wav)[0]


class Take:
    """Registra dal microfono mentre suona il beat (stesso flusso audio = a tempo)."""

    def __init__(self, sd, beat=None, device=None):
        self.beat, self.position, self.chunks = beat, 0, []
        if beat is None:
            self.stream = sd.InputStream(samplerate=au.SR, channels=1, dtype="float32", device=device,
                                         callback=lambda data, *_: self.chunks.append(data.copy()))
        else:
            self.stream = sd.Stream(samplerate=au.SR, channels=(1, 2), dtype="float32",
                                    device=(device, None),
                                    callback=self.callback)
        self.stream.start()

    def callback(self, indata, outdata, frames, *_):
        outdata.fill(0)
        part = self.beat[self.position : self.position + frames]
        outdata[: len(part)] = part * 0.8
        self.position += frames
        self.chunks.append(indata[:, :1].copy())

    def stop(self):
        delay = 0.0
        if self.beat is not None:  # cuffie + microfono arrivano in ritardo: lo tolgo
            delay = sum(self.stream.latency)
        self.stream.stop()
        self.stream.close()
        if not self.chunks:
            return np.zeros((0, 1), np.float32)
        return np.concatenate(self.chunks)[int(delay * au.SR) :]


class Recorder(QPushButton):
    """Bottone registra/ferma che salva la guida e chiama on_done(percorso)."""

    def __init__(self, beat_path, on_state, on_done, device=lambda: None):
        super().__init__(tr("●  Record the guide"))
        self.beat_path, self.on_state, self.on_done = beat_path, on_state, on_done
        self.take, self.device = None, device
        self.setCursor(Qt.PointingHandCursor)
        self.timer = QTimer(self)
        self.timer.timeout.connect(lambda: self.setText(
            tr("■  Stop ({} s)", int(time.time() - self.started))))
        self.clicked.connect(self.toggle)

    def toggle(self):
        if self.take is None:
            try:
                import sounddevice as sd
                beat = self.beat_path()
                self.take = Take(sd, load_beat(beat) if beat else None, self.device())
            except Exception as exc:
                QMessageBox.warning(self, "Xelo", tr("Microphone not available: {}", exc))
                return
            self.started = time.time()
            self.timer.start(200)
            self.on_state()
            return
        take, self.take = self.take, None
        self.timer.stop()
        data = take.stop()
        self.setText(tr("●  Record the guide"))
        if len(data) > au.SR:
            path = paths.home() / "voce" / f"guida_{time.strftime('%Y%m%d_%H%M%S')}.wav"
            path.parent.mkdir(parents=True, exist_ok=True)
            au.write(path, data, au.SR)
            self.on_done(str(path))
        self.on_state()
