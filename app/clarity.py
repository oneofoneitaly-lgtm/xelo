"""Parole chiare dopo la conversione.

1. Di ogni frase si fanno più tentativi e si tiene quello che si capisce meglio.
2. Le consonanti senza voce (s, t, f, c...) e le parole rimaste troppo deboli si
   recuperano dalla voce originale: non cambiano il timbro, ma fanno capire il testo.
"""
import numpy as np
from scipy.signal import butter, sosfiltfilt

import audio_utils as au

FRAME = 0.02


def _envelope(mono, sr):
    hop = int(sr * FRAME)
    count = max(1, len(mono) // hop)
    padded = np.zeros(count * hop, np.float32)
    padded[: min(len(mono), count * hop)] = mono[: count * hop]
    return np.sqrt(np.mean(padded.reshape(count, hop) ** 2, axis=1)) + 1e-9


def _curve(values, length, sr):
    """Da un valore ogni 20 ms a un valore per campione, senza scalini."""
    hop = int(sr * FRAME)
    return np.interp(np.arange(length), np.arange(len(values)) * hop + hop / 2,
                     values).astype(np.float32)


def restore(converted, source, sr):
    """converted e source: mono, stessa durata e stesso tempo."""
    n = min(len(converted), len(source))
    out, src = converted[:n].astype(np.float32), source[:n].astype(np.float32)
    if n < sr // 5:
        return out
    have, want = _envelope(out, sr), _envelope(src, sr)
    singing = want > max(want.max() * 0.05, 2e-3)
    if not singing.any():
        return out
    # differenza di volume generale, misurata sulle parti venute bene
    ratio = float(np.percentile(have[singing] / want[singing], 65))

    # parole più deboli che nell'originale: si rialzano (al massimo di 9 dB, mai abbassate)
    gain = np.where(singing, np.clip(want * ratio / have, 1.0, 2.8), 1.0)
    gain = np.convolve(gain, np.ones(3) / 3, mode="same")
    out = out * _curve(gain, n, sr)

    # consonanti senza voce: la parte alta dello spettro torna quella originale
    sos = butter(4, 2800, "highpass", fs=sr, output="sos")
    high_src = sosfiltfilt(sos, src).astype(np.float32)
    high_out = sosfiltfilt(sos, out).astype(np.float32)
    share = _envelope(high_src, sr) / want
    consonant = np.where(singing, np.clip((share - 0.45) / 0.3, 0, 1), 0.0)
    mask = _curve(consonant * 0.85, n, sr)
    out = out + mask * (high_src * min(ratio, 2.0) - high_out)
    peak = float(np.abs(out).max())
    if peak > 0.98:
        out *= 0.98 / peak
    return out


def comp(takes, segments, choices, sr):
    """Unisce i tentativi: per ogni frase quello scelto, con dissolvenze di 30 ms."""
    n = min(len(t) for t in takes)
    cuts = [0] + [int((a[1] + b[0]) / 2 * sr) for a, b in zip(segments, segments[1:])] + [n]
    fade = max(2, int(sr * 0.03))
    out = np.zeros(n, np.float32)
    position = np.arange(n)
    for start, end, choice in zip(cuts, cuts[1:], choices):
        low, high = max(0, start - fade), min(n, end + fade)
        weight = np.ones(high - low, np.float32)
        if start > 0:
            weight *= np.clip((position[low:high] - (start - fade / 2)) / fade, 0, 1)
        if end < n:
            weight *= np.clip((end + fade / 2 - position[low:high]) / fade, 0, 1)
        out[low:high] += takes[choice][low:high] * weight
    return out


class Listener:
    """Il modello che allinea il testo, usato per misurare quanto si capisce."""

    def __init__(self):
        import torch
        from torchaudio.pipelines import MMS_FA
        self.torch, self.bundle = torch, MMS_FA
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        # senza il jolly "*": vale sempre probabilità 1 e nasconderebbe tutte le lettere
        self.model = MMS_FA.get_model(with_star=False).to(self.device)
        self.letters = MMS_FA.get_dict(star=None)

    def hear(self, mono, sr):
        """Probabilità delle lettere nel tempo, e durata in secondi di ogni passo."""
        import librosa
        wave = self.torch.from_numpy(librosa.resample(mono, orig_sr=sr, target_sr=16000))[None]
        with self.torch.inference_mode():
            parts = [self.model(chunk.to(self.device))[0][0].cpu()
                     for chunk in wave.split(16000 * 30, dim=1) if chunk.shape[1] >= 1600]
        emission = self.torch.cat(parts)  # già in logaritmo delle probabilità
        return emission, wave.shape[1] / 16000 / emission.shape[0]

    def score(self, heard, start, end, tokens):
        """0..1: quanto si sentono le lettere `tokens` tra start ed end."""
        from torchaudio.functional import forced_align
        emission, step = heard
        window = emission[max(0, int((start - 0.1) / step)): int((end + 0.1) / step) + 1]
        if not tokens or len(window) <= len(tokens) * 2:
            return 0.0
        path, scores = forced_align(window[None], self.torch.tensor([tokens]), blank=0)
        spoken = scores[0][path[0] != 0]
        return float(spoken.exp().mean()) if len(spoken) else 0.0

    def decode(self, heard, start, end):
        """Senza testo: le lettere che si sentono nell'originale."""
        emission, step = heard
        best = emission[int(start / step): int(end / step) + 1].argmax(dim=-1).tolist()
        return [t for i, t in enumerate(best) if t != 0 and (not i or best[i - 1] != t)]


def phrases(spans, words, longest=1.6):
    """Parole vicine unite in frasi brevi: [(inizio, fine, testo)]."""
    out = []
    for (a, b), word in zip(spans, words):
        if out and a - out[-1][1] < 0.15 and b - out[-1][0] <= longest:
            out[-1] = (out[-1][0], b, out[-1][2] + word)
        else:
            out.append((a, b, word))
    return out


def segments(listener, heard, source, sr, path, text):
    if text.strip():
        import lyrics
        found = [w for line in lyrics.words(text) for w in line]
        parts = phrases(lyrics.align(str(path), text), found)
        return [(a, b, [listener.letters[c] for c in word if c in listener.letters])
                for a, b, word in parts]
    cuts = au.split_at_pauses(source, sr, 1.6)
    return [(a / sr, b / sr, listener.decode(heard, a / sr, b / sr)) for a, b in cuts]


def improve(source_path, take_paths, output, text=""):
    data, sr = au.read(source_path)
    source = data.mean(axis=1)
    takes = []
    for path in take_paths:
        take, rate = au.read(path)
        takes.append(take.mean(axis=1))
    if len(takes) > 1:
        listener = Listener()
        parts = segments(listener, listener.hear(source, sr), source, sr, source_path, text)
        if parts:
            table = np.array([[listener.score(heard, a, b, tokens) for a, b, tokens in parts]
                              for heard in (listener.hear(t, sr) for t in takes)])
            choices = table.argmax(axis=0)
            print(f"Chiarezza: primo tentativo {table[0].mean():.3f}, "
                  f"scelta {table.max(axis=0).mean():.3f} ({len(parts)} frasi)", flush=True)
            if not table.max() > 0:
                print("Chiarezza: nessuna lettera riconosciuta, resta il primo tentativo",
                      flush=True)
            result = comp(takes, [(a, b) for a, b, _ in parts], choices, sr)
        else:
            result = takes[0]
    else:
        result = takes[0]
    result = restore(result, source, sr)
    au.write(output, result[:, None], sr)
    return output
