"""Funzioni audio leggere (numpy/scipy): rifinitura, riferimento voce, mix."""
import numpy as np
import soundfile as sf
from scipy.signal import butter, medfilt, sosfiltfilt

SR = 44100


def read(path):
    """Ritorna (audio float32 [campioni, canali], sample_rate)."""
    data, sr = sf.read(str(path), dtype="float32", always_2d=True)
    return data, sr


def write(path, data, sr=SR):
    sf.write(str(path), np.clip(data, -1.0, 1.0), sr, subtype="PCM_24")


def _frame_rms(x, hop):
    n = max(1, int(np.ceil(len(x) / hop)))
    pad = np.zeros(n * hop, dtype=np.float32)
    pad[: len(x)] = x
    return np.sqrt(np.mean(pad.reshape(n, hop) ** 2, axis=1) + 1e-12)


def active_rms(data, sr):
    """Volume medio contando solo le parti in cui si canta/parla."""
    rms = _frame_rms(data.mean(axis=1), int(sr * 0.02))
    loud = rms[rms > max(rms.max() * 0.1, 1e-4)]
    return float(np.sqrt(np.mean(loud ** 2))) if len(loud) else 0.0


def declick(data):
    """Ripara i 'tic' isolati (salti molto più grandi del segnale intorno)."""
    out = data.copy()
    for c in range(out.shape[1]):
        x = out[:, c]
        smooth = medfilt(x.astype(np.float64), 5)
        diff = np.abs(x - smooth)
        hop = 2048
        local = np.repeat(_frame_rms(x, hop), hop)[: len(x)]
        bad = diff > np.maximum(local * 5.0, 0.08)
        x[bad] = smooth[bad]
    return out


def polish(data, sr):
    """Taglio dei rombi bassi, rimozione tic, gate morbido sulle pause, volume a -1 dB."""
    if len(data) < sr // 10:
        return data
    data = declick(data)
    sos = butter(4, 75, "highpass", fs=sr, output="sos")
    data = sosfiltfilt(sos, data, axis=0).astype(np.float32)

    hop = int(sr * 0.01)
    rms = _frame_rms(data.mean(axis=1), hop)
    top = np.percentile(rms, 95)
    threshold = top * 10 ** (-42 / 20)
    target = np.where(rms >= threshold, 1.0, 0.08)
    gain = np.empty_like(target)
    g = 1.0
    for i in range(len(target)):
        # apre subito (guardando 30 ms avanti), chiude lentamente
        t = target[i : i + 3].max()
        g += (t - g) * (0.7 if t > g else 0.08)
        gain[i] = g
    env = np.interp(np.arange(len(data)), np.arange(len(gain)) * hop + hop / 2, gain)
    data = data * env[:, None].astype(np.float32)

    peak = float(np.abs(data).max())
    if peak > 1e-4:
        data = data * (10 ** (-1 / 20) / peak)
    return data


def voice_reference(data, sr, seconds=25):
    """Toglie le pause e tiene i primi `seconds` di voce vera (quanto usa il modello)."""
    mono = data.mean(axis=1)
    hop = int(sr * 0.05)
    rms = _frame_rms(mono, hop)
    keep = rms > max(rms.max() * 0.06, 2e-3)
    # tiene anche 50 ms prima e dopo, per non tagliare le consonanti
    keep = keep | np.roll(keep, 1) | np.roll(keep, -1)
    mask = np.repeat(keep, hop)[: len(mono)]
    voiced = mono[mask][: sr * seconds]
    peak = float(np.abs(voiced).max()) if len(voiced) else 0.0
    if peak > 0:
        voiced = voiced * (0.9 / peak)
    return voiced[:, None]


def mix(voice, beat, sr, original_voice=None):
    """Rimette la voce sul beat, allo stesso volume della voce originale."""
    if voice.shape[1] == 1:
        voice = np.repeat(voice, 2, axis=1)
    if beat.shape[1] == 1:
        beat = np.repeat(beat, 2, axis=1)
    if original_voice is not None:
        want, have = active_rms(original_voice, sr), active_rms(voice, sr)
        if want > 0 and have > 0:
            voice = voice * min(want / have, 6.0)
    n = max(len(voice), len(beat))
    out = np.zeros((n, 2), dtype=np.float32)
    out[: len(beat)] += beat
    out[: len(voice)] += voice
    peak = float(np.abs(out).max())
    if peak > 0.98:
        out *= 0.98 / peak
    return out


def octave_shift(source_hz, target_hz):
    """Semitoni (solo multipli di 12, così si resta intonati col beat)."""
    if not source_hz or not target_hz:
        return 0
    return int(np.clip(round(float(np.log2(target_hz / source_hz))), -2, 2)) * 12


def split_at_pauses(mono, sr, max_seconds):
    """Pezzi (inizio, fine) lunghi al massimo max_seconds, tagliati nel punto più silenzioso,
    così nessuna parola viene spezzata a metà."""
    hop = int(sr * 0.02)
    rms = _frame_rms(mono, hop)
    rms = np.convolve(rms, np.ones(5) / 5, mode="same")  # pause di almeno ~100 ms
    longest = int(max_seconds / 0.02)
    parts, start = [], 0
    while len(rms) - start > longest:
        low = start + longest // 2
        cut = low + int(np.argmin(rms[low : start + longest]))
        parts.append((start * hop, cut * hop))
        start = cut
    parts.append((start * hop, len(mono)))
    return parts


def trim_silence(mono, sr, floor_db=-42.0):
    """Toglie il silenzio all'inizio e alla fine (vuoto se non c'è voce)."""
    frame = max(1, int(sr * 0.02))
    count = len(mono) // frame
    if not count:
        return mono[:0]
    rms = np.sqrt(np.mean(mono[: count * frame].reshape(count, frame) ** 2, axis=1))
    loud = np.nonzero(rms > max(10 ** (floor_db / 20), rms.max() * 0.03))[0]
    if not len(loud):
        return mono[:0]
    return mono[max(0, loud[0] - 3) * frame: (loud[-1] + 4) * frame]


def seconds(path):
    """Durata di un file audio senza caricarlo."""
    try:
        return sf.info(str(path)).duration
    except RuntimeError:
        return 0.0
