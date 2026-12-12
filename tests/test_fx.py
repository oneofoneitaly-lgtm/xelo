import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent.parent / "app"))
import fx

SR = 44100


def tone(hz, seconds=2.0, amp=0.4):
    t = np.arange(int(SR * seconds)) / SR
    x = sum(np.sin(2 * np.pi * hz * k * t) / k for k in range(1, 6))
    return (amp * x / 2).astype(np.float32)[:, None]


def pitch(x):
    import librosa
    return float(np.median(librosa.yin(x.mean(axis=1), fmin=80, fmax=600, sr=SR)))


def test_autotune_snaps_to_scale():
    flat = 440 * 2 ** (-0.4 / 12)  # La calante di 40 cent
    assert abs(1200 * np.log2(pitch(fx.autotune(tone(flat), SR, 0, "maj", 1.0, 0)) / 440)) < 8


def test_autotune_off_leaves_voice():
    x = tone(431)
    assert fx.autotune(x, SR, 0, "maj", 0.0, 0) is x


def test_key_detection_c_major():
    chord = sum(tone(f, 4) for f in (261.63, 329.63, 392.0))
    assert fx.detect_key(chord, SR) == (0, "maj")


def test_full_chain_levels():
    voice = fx.process_voice(tone(300), SR, 0, "maj", 100, 0, 40, 30, 120)
    assert voice.shape == (SR * 4, 2) and np.isfinite(voice).all()
    out = fx.master(voice, tone(110, 3), SR)
    assert out.shape == (SR * 3, 2) and np.abs(out).max() <= 0.9


def test_air_boosts_top_end_only():
    x = (tone(300) + tone(6500, amp=0.05) + tone(14000, amp=0.02)).astype(np.float32)

    def level(y, hz):
        return np.abs(np.fft.rfft(y[:SR, 0]))[hz]

    y = fx.add_air(x, SR, 80)
    assert level(y, 14000) > level(x, 14000) * 1.8
    assert abs(level(y, 300) / level(x, 300) - 1) < 0.05
