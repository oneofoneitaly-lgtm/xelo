"""Mix della voce: autotune, EQ, de-esser, compressore, delay, riverbero, master."""
import numpy as np
from scipy.signal import butter, sosfilt

import audio_utils as au

SCALES = {"maj": [0, 2, 4, 5, 7, 9, 11], "min": [0, 2, 3, 5, 7, 8, 10]}
# profili di Krumhansl: quanto "pesa" ogni nota in una tonalità
PROFILES = {
    "maj": [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88],
    "min": [6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17],
}

def _style(autotune, speed, reverb, delay, air, drive=0, double=0, division=1.0, lofi=False):
    """autotune/riverbero/delay/air/saturazione/doppia in %, speed in ms (0 = robotico),
    division = eco in quarti del beat."""
    return dict(autotune=autotune, speed=speed, reverb=reverb, delay=delay, air=air,
                drive=drive, double=double, division=division, lofi=lofi)


PRESETS = {
    "Melodic": _style(75, 60, 30, 15, 45),
    "Trap (hard autotune)": _style(100, 0, 22, 22, 55, drive=15, double=25),
    "Drill": _style(65, 20, 14, 12, 35, drive=30, double=30, division=0.5),
    "Rap / Hip-hop": _style(20, 80, 10, 8, 30, drive=20, division=0.5),
    "Pop": _style(70, 35, 28, 14, 60, double=35),
    "R&B": _style(60, 90, 42, 20, 55, double=20, division=0.75),
    "Reggaeton": _style(90, 15, 24, 24, 45, drive=10, double=20, division=0.75),
    "Rock": _style(25, 100, 26, 10, 30, drive=55, double=25, division=0.5),
    "Indie": _style(35, 110, 45, 18, 30, drive=15, division=0.75),
    "Lo-fi": _style(50, 50, 30, 22, 0, drive=35, division=0.75, lofi=True),
    "Natural": _style(45, 120, 18, 0, 25),
    "Atmospheric": _style(80, 40, 55, 35, 70, double=30),
}
FLOWS = {"original": "As sung", "grid": "Tight on the beat",
         "laid": "Laid back", "push": "Pushed ahead"}


def apply_flow(voice, sr, beat, flow):
    """Cambia il 'tempo' del cantato senza toccare parole e note.

    grid: avvicina l'inizio di ogni frase alla griglia dei sedicesimi del beat (max 100 ms);
    laid / push: tutta la voce un filo dietro o davanti."""
    if flow == "laid" or flow == "push":
        shift = int(sr * (0.035 if flow == "laid" else -0.025))
        if shift > 0:
            return np.concatenate([np.zeros((shift, voice.shape[1]), np.float32), voice])
        return voice[-shift:]
    if flow != "grid" or beat is None:
        return voice
    import librosa
    beats = librosa.beat.beat_track(y=beat.mean(axis=1), sr=sr, units="samples")[1]
    if len(beats) < 4:
        return voice
    grid = np.concatenate([np.linspace(a, b, 4, endpoint=False)
                           for a, b in zip(beats[:-1], beats[1:])])
    hop = int(sr * 0.01)
    rms = au._frame_rms(voice.mean(axis=1), hop)
    loud = rms > max(rms.max() * 0.05, 2e-3)
    phrases = []
    for index in np.flatnonzero(loud):
        if phrases and index - phrases[-1][1] <= 12:  # pause sotto 120 ms: stessa frase
            phrases[-1][1] = index + 1
        else:
            phrases.append([index, index + 1])
    out = np.zeros((len(voice) + sr, voice.shape[1]), np.float32)
    used = 0
    for start, end in phrases:
        a, b = max(0, start * hop - hop * 3), min(len(voice), end * hop + hop * 5)
        onset = start * hop
        target = grid[np.argmin(np.abs(grid - onset))]
        shift = int(target - onset) if abs(target - onset) <= sr * 0.1 else 0
        at = max(a + shift, used)
        piece = voice[a:b].copy()
        fade = min(hop, len(piece) // 2)
        if fade:
            ramp = np.linspace(0, 1, fade, dtype=np.float32)[:, None]
            piece[:fade] *= ramp
            piece[-fade:] *= ramp[::-1]
        piece = piece[: len(out) - at]
        out[at : at + len(piece)] += piece
        used = at + len(piece) - hop * 2
    return out[: len(voice)]


def saturate(x, drive):
    """Calore/grinta, a volume invariato."""
    if drive <= 0:
        return x
    gain = 1 + drive / 100 * 5
    peak = float(np.abs(x).max()) or 1.0
    return (np.tanh(x / peak * gain) / np.tanh(gain) * peak).astype(np.float32)


def doubler(x, sr, amount):
    """Due copie leggermente scordate ai lati: voce più larga. x mono -> stereo."""
    from pedalboard import PitchShift
    stereo = np.repeat(x, 2, axis=1)
    if amount <= 0:
        return stereo
    for channel, (cents, late) in enumerate(((-9, 0.017), (9, 0.026))):
        copy = _board(PitchShift(cents / 100))(x, sr)[:, 0]
        offset = int(sr * late)
        stereo[offset:, channel] += copy[: len(x) - offset] * (amount / 100 * 0.6)
    return stereo


def detect_key(data, sr):
    """Ritorna (nota 0-11, 'maj' | 'min')."""
    import librosa
    mono = data.mean(axis=1)[: sr * 120]
    chroma = librosa.feature.chroma_cqt(y=mono, sr=sr).mean(axis=1)
    best = max(((np.corrcoef(chroma, np.roll(p, root))[0, 1], root, mode)
                for mode, p in PROFILES.items() for root in range(12)))
    return best[1], best[2]


def detect_bpm(data, sr):
    import librosa
    tempo = librosa.beat.beat_track(y=data.mean(axis=1)[: sr * 90], sr=sr)[0]
    bpm = float(np.atleast_1d(tempo)[0])
    return bpm if 50 <= bpm <= 220 else 120.0


def snap(midi, root, mode):
    """Nota della scala più vicina (in numeri MIDI)."""
    allowed = np.array([(root + s) % 12 for s in SCALES[mode]])
    candidates = np.round(midi)[:, None] + np.arange(-2, 3)[None, :]
    ok = np.isin(candidates.astype(int) % 12, allowed)
    distance = np.where(ok, np.abs(candidates - midi[:, None]), 99)
    return candidates[np.arange(len(midi)), distance.argmin(axis=1)]


def autotune(voice, sr, root, mode, amount, speed_ms):
    """Correzione dell'intonazione (PSOLA di Praat): ritmo e timbro restano uguali."""
    if amount <= 0:
        return voice
    import parselmouth
    from parselmouth.praat import call
    mono = voice.mean(axis=1).astype(np.float64)
    sound = parselmouth.Sound(mono, sampling_frequency=sr)
    manipulation = call(sound, "To Manipulation", 0.005, 70, 900)
    tier = call(manipulation, "Extract pitch tier")
    count = call(tier, "Get number of points")
    if count == 0:
        return voice
    times = np.array([call(tier, "Get time from index", i) for i in range(1, count + 1)])
    hz = np.array([call(tier, "Get value at index", i) for i in range(1, count + 1)])
    midi = 69 + 12 * np.log2(hz / 440)
    correction = snap(midi, root, mode) - midi
    if speed_ms > 0:  # correzione graduale, nota per nota (le pause azzerano)
        smooth, value, last = np.empty_like(correction), 0.0, -1.0
        for i, (t, c) in enumerate(zip(times, correction)):
            if t - last > 0.05:
                value = 0.0
            step = min(t - last, 0.05) if last >= 0 else 0.005
            value += (c - value) * (1 - np.exp(-step / (speed_ms / 1000)))
            smooth[i], last = value, t
        correction = smooth
    new_hz = 440 * 2 ** ((midi + correction * amount - 69) / 12)
    call(tier, "Remove points between", 0, sound.duration)
    for t, f in zip(times, new_hz):
        call(tier, "Add point", float(t), float(f))
    call([tier, manipulation], "Replace pitch tier")
    out = call(manipulation, "Get resynthesis (overlap-add)").values[0].astype(np.float32)
    result = np.zeros(len(mono), np.float32)
    result[: min(len(out), len(mono))] = out[: len(mono)]
    return result[:, None]


def deess(x, sr):
    """Abbassa le 's' troppo forti."""
    sos = butter(2, [5000, 10000], "bandpass", fs=sr, output="sos")
    band = sosfilt(sos, x, axis=0)
    hop = int(sr * 0.005)
    rms = au._frame_rms(band.mean(axis=1), hop)
    total = au._frame_rms(x.mean(axis=1), hop)
    ratio = rms / (total + 1e-9)
    cut = np.clip((ratio - 0.35) * 1.6, 0, 0.6)
    env = np.interp(np.arange(len(x)), np.arange(len(cut)) * hop + hop / 2, cut)
    return (x - band * env[:, None]).astype(np.float32)


def add_air(x, sr, amount):
    """'Air': brillantezza in cima (shelf da 11 kHz) più armoniche leggere, 0-100."""
    if amount <= 0:
        return x
    from pedalboard import HighShelfFilter
    k = amount / 100
    # le armoniche creano aria anche quando la registrazione ne ha poca
    sos = butter(2, 5500, "highpass", fs=sr, output="sos")
    harmonics = np.tanh(sosfilt(sos, x, axis=0) * 4) / 4
    top = butter(2, 9000, "highpass", fs=sr, output="sos")
    x = x + sosfilt(top, harmonics, axis=0).astype(np.float32) * (0.8 * k)
    return _board(HighShelfFilter(11000, gain_db=9.0 * k, q=0.7))(x.astype(np.float32), sr)


def studio(x, sr, amount=100):
    """Suono da studio: toglie il "boxy" da stanza piccola, scalda, dà presenza e controlla i picchi."""
    if amount <= 0:
        return x
    from pedalboard import (Compressor, Gain, HighpassFilter, HighShelfFilter, Limiter,
                            PeakFilter)
    k = amount / 100
    x = _board(HighpassFilter(80),
               PeakFilter(280, gain_db=-3.0 * k, q=0.9),     # fango della stanza
               PeakFilter(520, gain_db=-2.0 * k, q=1.1),     # effetto scatola
               PeakFilter(3200, gain_db=2.5 * k, q=0.8),     # presenza
               HighShelfFilter(10000, gain_db=2.5 * k, q=0.7),
               Compressor(threshold_db=-22, ratio=2.5, attack_ms=8, release_ms=120),
               Gain(2.0), Limiter(threshold_db=-1.0))(x.astype(np.float32), sr)
    return deess(x, sr)


def _board(*plugins):
    from pedalboard import Pedalboard
    board = Pedalboard(list(plugins))
    return lambda x, sr: board(x.T.astype(np.float32), sr).T


def process_voice(voice, sr, root, mode, amount, speed_ms, reverb, delay, bpm=120.0, air=40,
                  drive=0, double=0, division=1.0, lofi=False):
    """Voce secca -> voce mixata stereo. amount/reverb/delay/air vanno da 0 a 100."""
    from pedalboard import (Compressor, Delay, HighpassFilter, LowpassFilter, PeakFilter,
                            Reverb)
    x = voice.mean(axis=1, keepdims=True)
    peak = float(np.abs(x).max())
    if peak < 1e-4:
        raise RuntimeError("The vocals are silent: check the file.")
    x = x * (0.7 / peak)
    x = autotune(x, sr, root, mode, amount / 100, speed_ms)
    x = _board(HighpassFilter(90),
               PeakFilter(300, gain_db=-2.5, q=1.0),
               PeakFilter(3500, gain_db=2.0, q=0.8))(x, sr)
    x = saturate(x, drive)
    x = deess(x, sr)
    x = _board(Compressor(threshold_db=-20, ratio=3, attack_ms=8, release_ms=90),
               Compressor(threshold_db=-14, ratio=2, attack_ms=2, release_ms=60))(x, sr)
    x = add_air(x, sr, air)
    if lofi:  # suono 'vecchia radio'
        x = _board(HighpassFilter(280), HighpassFilter(280), LowpassFilter(4200),
                   LowpassFilter(4200))(x, sr)
    dry = doubler(x, sr, double)
    tail = np.zeros((sr * 2, 2), np.float32)
    feed = np.concatenate([dry, tail])
    out = feed.copy()
    if delay > 0:
        echo = _board(Delay(60.0 / bpm * division, feedback=0.3, mix=1.0), HighpassFilter(300))(feed, sr)
        out += echo * (delay / 100 * 0.5)
    if reverb > 0:
        wet = _board(Reverb(room_size=0.35 + reverb / 100 * 0.45, damping=0.5,
                            wet_level=1.0, dry_level=0.0, width=1.0),
                     HighpassFilter(250))(feed, sr)
        out += wet * (reverb / 100 * 0.6)
    return out.astype(np.float32)


def master(voice, beat, sr, voice_db=0.0):
    """Bilancia voce e beat e porta il mix a -1 dB senza distorcere."""
    from pedalboard import Limiter
    if beat.shape[1] == 1:
        beat = np.repeat(beat, 2, axis=1)
    have, level = au.active_rms(voice, sr), au.active_rms(beat, sr)
    if have > 0 and level > 0:
        voice = voice * (level / have * 10 ** (voice_db / 20))
    end = len(voice)
    if len(beat) >= end - sr * 2:  # la coda degli effetti non allunga il brano
        end = max(len(beat), end - sr * 2)
    out = np.zeros((max(end, len(voice)), 2), np.float32)
    out[: len(beat)] += beat
    out[: len(voice)] += voice
    out = out[:end]
    out *= 0.9 / max(float(np.abs(out).max()), 1e-6)
    out = _board(Limiter(threshold_db=-4, release_ms=120))(out, sr)
    return out * (10 ** (-1 / 20) / max(float(np.abs(out).max()), 1e-6))
