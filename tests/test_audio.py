import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent.parent / "app"))
import audio_utils as au

SR = au.SR


def tone(seconds, amp=0.5, hz=220):
    t = np.arange(int(SR * seconds)) / SR
    return (amp * np.sin(2 * np.pi * hz * t)).astype(np.float32)[:, None]


def test_polish_gates_pauses_and_normalizes():
    noise = np.random.default_rng(0).normal(0, 0.001, (SR, 1)).astype(np.float32)
    out = au.polish(np.concatenate([tone(1), noise, tone(1)]), SR)
    assert abs(np.abs(out).max() - 10 ** (-1 / 20)) < 1e-3
    assert np.abs(out[int(1.5 * SR):int(1.9 * SR)]).max() < 0.001


def test_declick():
    x = tone(1, 0.2)
    x[5000] = 0.95
    assert abs(au.declick(x)[5000, 0]) < 0.3


def test_reference_removes_silence():
    x = np.concatenate([np.zeros((SR * 3, 1), np.float32), tone(2)])
    assert 1.9 * SR < len(au.voice_reference(x, SR)) < 2.3 * SR


def test_mix_lengths_and_peak():
    out = au.mix(tone(2, 0.9), np.repeat(tone(3, 0.9), 2, 1), SR, tone(2, 0.9))
    assert out.shape == (SR * 3, 2) and np.abs(out).max() <= 0.981


def test_octave_shift():
    assert au.octave_shift(110, 220) == 12
    assert au.octave_shift(220, 110) == -12
    assert au.octave_shift(200, 230) == 0
    assert au.octave_shift(None, 230) == 0


def test_export_formats(tmp_path):
    """Ogni formato delle impostazioni produce un file leggibile."""
    import shutil

    import pytest

    import worker
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg non presente")
    src = tmp_path / "src.wav"
    au.write(src, np.zeros(au.SR, dtype="float32") + 0.1, au.SR)
    for fmt, ext in (("wav", "wav"), ("wav16", "wav"), ("flac", "flac"), ("mp3", "mp3")):
        folder = tmp_path / fmt
        folder.mkdir()
        final = worker.export(src, folder, "voce", fmt)
        assert final.suffix == "." + ext and final.stat().st_size > 1000


def test_training_clips(tmp_path):
    """Dalle registrazioni escono frasi brevi, senza i silenzi."""
    import train
    t = np.linspace(0, 5, 5 * au.SR, endpoint=False, dtype="float32")
    voice = 0.3 * np.sin(2 * np.pi * 220 * t)
    silence = np.zeros(3 * au.SR, "float32")
    (tmp_path / "rec").mkdir()
    au.write(tmp_path / "rec" / "a.wav", np.concatenate([voice, silence, voice])[:, None], au.SR)
    seconds = train.prepare_clips(tmp_path / "rec", tmp_path / "clips", 6)
    clips = list((tmp_path / "clips").glob("*.wav"))
    assert 9 < seconds < 11.5 and len(clips) >= 2
    assert all(au.seconds(c) <= 6.5 for c in clips)
    assert not len(au.trim_silence(silence, au.SR))


def test_clear_words():
    """Le consonanti tornano, le parti deboli risalgono, l'unione tiene il tentativo scelto.

    E nel risultato non finisce mai l'audio originale."""
    import clarity
    sr = au.SR
    t = np.linspace(0, 1, sr, endpoint=False, dtype="float32")
    vowel = 0.3 * np.sin(2 * np.pi * 220 * t)
    hiss = np.random.default_rng(0).normal(0, 0.08, sr // 5).astype("float32")
    source = np.concatenate([vowel, hiss, vowel])
    # il "convertito" ha perso la consonante e ha la seconda vocale molto più debole
    bad = np.concatenate([vowel, hiss * 0.05, vowel * 0.3])
    out = clarity.restore(bad, source, sr, amount=1.0)
    assert np.abs(clarity.restore(np.zeros_like(bad), source, sr, amount=1.0)).max() < 1e-3
    mid, last = slice(sr + 2000, sr + sr // 5 - 2000), slice(len(out) - sr // 2, len(out) - 2000)
    assert np.std(out[mid]) > 3 * np.std(bad[mid])
    assert np.std(out[last]) > 1.8 * np.std(bad[last])
    takes = [np.full(sr * 2, 0.1, "float32"), np.full(sr * 2, 0.5, "float32")]
    joined = clarity.comp(takes, [(0.0, 0.9), (1.1, 2.0)], [0, 1], sr)
    assert abs(joined[sr // 2] - 0.1) < 1e-3 and abs(joined[-sr // 2] - 0.5) < 1e-3
    assert joined.max() < 0.51 and joined.min() > 0.09
    assert clarity.phrases([(0, .3), (.35, .6), (1.5, 1.8)], ["ci", "ao", "tu"]) == [
        (0, .6, "ciao"), (1.5, 1.8, "tu")]


def test_consonants_and_key():
    """r in mezzo alla parola e parole corte tornano dall'originale; beat intonato."""
    import clarity
    import worker
    sr = au.SR
    t = np.linspace(0, 2, 2 * sr, endpoint=False, dtype="float32")
    converted = 0.3 * np.sin(2 * np.pi * 220 * t)
    source = converted.copy()
    tap = slice(sr, sr + int(sr * 0.04))
    source[tap] *= 0.2  # la "r" battuta: un calo breve
    helped = clarity.restore(converted, source, sr, amount=1.0)
    plain = clarity.restore(converted, source, sr, amount=0.0)
    middle = slice(sr + 300, sr + int(sr * 0.04) - 300)
    assert np.std(helped[middle]) < 0.5 * np.std(plain[middle])
    marks = clarity.consonants(np.ones(100), np.ones(100, bool), [(0.4, 0.55), (1.0, 1.8)])
    assert marks[20:28].all() and marks[48:55].all() and not marks[70:85].any()
    assert worker.semitones({"pitch": "-7"}) == -7 and worker.semitones({"pitch": "parlato"}) == 0
    assert worker.follow_key("beat.wav", "out.wav", -24) == "beat.wav"
