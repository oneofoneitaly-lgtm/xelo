"""Testo della canzone: trova dove cade ogni parola e la rende più chiara.

Il modello voce non legge il testo: qui si usa per allineare le parole all'audio,
pareggiare il volume di quelle mangiate e dare più attacco alle consonanti.
"""
import re
import unicodedata

import numpy as np
from scipy.signal import butter, sosfiltfilt

import audio_utils as au


def words(text):
    """Testo -> lista di righe, ognuna lista di parole in sole lettere a-z."""
    text = re.sub(r"\[[^\]]*\]", " ", text)  # via [Ritornello], [Strofa 1]...
    text = text.replace("’", "'").lower()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(c for c in text if not unicodedata.combining(c))
    lines = []
    for line in text.splitlines():
        if re.fullmatch(r"\W*(intro|outro|strofa|ritornello|bridge|hook|verse|chorus|pre-?chorus|"
                        r"pre-?ritornello)\W*\d*\W*", line):
            continue  # titoli delle parti, non si cantano
        found = [w.strip("'") for w in re.findall(r"[a-z']+", line)]
        found = [w for w in found if w]
        if found:
            lines.append(found)
    return lines


def align(path, text):
    """Ritorna [(inizio_s, fine_s), ...] di ogni parola del testo (modello MMS_FA)."""
    import librosa
    import torch
    from torchaudio.pipelines import MMS_FA as bundle
    lines = words(text)
    if not lines:
        raise ValueError("Nel testo non ci sono parole.")
    # '*' assorbe quello che non è scritto (ad-lib, pause, versi)
    transcript = ["*"]
    for line in lines:
        transcript += line + ["*"]
    device = "cuda" if torch.cuda.is_available() else "cpu"
    wave = torch.from_numpy(librosa.load(path, sr=16000, mono=True)[0])[None]
    model = bundle.get_model().to(device)
    step = 16000 * 30
    with torch.inference_mode():
        parts = [model(chunk.to(device))[0][0].cpu()
                 for chunk in wave.split(step, dim=1) if chunk.shape[1] >= 1600]
    emission = torch.cat(parts)
    spans = bundle.get_aligner()(emission, bundle.get_tokenizer()(transcript))
    seconds = wave.shape[1] / 16000 / emission.shape[0]
    return [(span[0].start * seconds, span[-1].end * seconds)
            for word, span in zip(transcript, spans) if word != "*"]


def clarify(data, sr, spans, strength=1.0):
    """Parole tutte allo stesso livello e consonanti più nitide."""
    if not spans or len(data) < sr // 10:
        return data
    mono = data.mean(axis=1)
    segments = [(max(0, int(a * sr)), min(len(data), int(b * sr))) for a, b in spans]
    segments = [(a, b) for a, b in segments if b - a > sr // 50]
    levels = [float(np.sqrt(np.mean(mono[a:b] ** 2))) for a, b in segments]
    audible = [v for v in levels if v > 1e-3]
    if not audible:
        return data
    target = float(np.median(audible))
    gain = np.ones(len(data), np.float32)
    attack = np.zeros(len(data), np.float32)
    for (a, b), level in zip(segments, levels):
        if level > 1e-3:
            db = np.clip(20 * np.log10(target / level) * 0.7, -4, 8) * strength
            gain[a:b] = 10 ** (db / 20)
        attack[max(0, a - sr // 100): min(b, a + sr // 12)] = 1.0  # inizio parola

    def smooth(x, ms):
        n = max(1, int(sr * ms / 1000))
        total = np.cumsum(np.concatenate([np.zeros(n // 2 + 1), x, np.full(n, x[-1])]))
        return ((total[n:] - total[:-n]) / n)[: len(x)].astype(np.float32)

    band = sosfiltfilt(butter(2, [2000, 7500], "bandpass", fs=sr, output="sos"), data, axis=0)
    # dentro le parole: un po' di presenza ovunque, di più sull'attacco
    inside = np.zeros(len(data), np.float32)
    for a, b in segments:
        inside[a:b] = 1.0
    presence = smooth(inside * 0.2 + attack * 0.45, 25) * strength
    out = data * smooth(gain, 40)[:, None] + band.astype(np.float32) * presence[:, None]
    peak = float(np.abs(out).max())
    if peak > 0.98:
        out = out * (0.98 / peak)
    return out.astype(np.float32)


def apply(src, dst, spans, strength=1.0):
    data, sr = au.read(src)
    au.write(dst, clarify(data, sr, spans, strength), sr)
    return dst
