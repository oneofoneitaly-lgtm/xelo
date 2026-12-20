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


def test_every_style_renders():
    voice = tone(300, 1.0)
    for name, style in fx.PRESETS.items():
        values = dict(style)
        out = fx.process_voice(voice, SR, 0, "maj", values.pop("autotune"), values.pop("speed"),
                               values.pop("reverb"), values.pop("delay"), 120, **values)
        assert out.shape == (SR * 3, 2) and np.isfinite(out).all(), name
        assert 0.05 < np.abs(out).max() < 4, name


def test_flow_moves_phrases_to_grid():
    beat = np.zeros((SR * 8, 2), np.float32)
    for k in range(16):  # 120 bpm
        beat[k * SR // 2 : k * SR // 2 + 800] = 0.8
    voice = np.zeros((SR * 8, 1), np.float32)
    start = int(2.56 * SR)  # 60 ms dopo il battito
    voice[start : start + SR // 2] = tone(220, 0.5)
    out = fx.apply_flow(voice, SR, beat, "grid")
    onset = np.flatnonzero(np.abs(out[:, 0]) > 0.02)[0]
    assert out.shape == voice.shape and abs(onset - start) > SR * 0.02
    assert fx.apply_flow(voice, SR, beat, "original") is voice
    assert len(fx.apply_flow(voice, SR, beat, "laid")) > len(voice)


def test_studio_removes_boxiness():
    import numpy as np
    import fx
    sr = 44100
    t = np.linspace(0, 1, sr, endpoint=False, dtype="float32")
    boxy = 0.2 * np.sin(2 * np.pi * 300 * t) + 0.1 * np.sin(2 * np.pi * 3200 * t)
    out = fx.studio(boxy[:, None], sr)[:, 0]
    spec_in, spec_out = np.abs(np.fft.rfft(boxy)), np.abs(np.fft.rfft(out))
    ratio = (spec_out[3200] / spec_out[300]) / (spec_in[3200] / spec_in[300])
    assert ratio > 1.8 and np.abs(out).max() <= 1.0
