"""Conversione voce con Seed-VC (gira nel suo ambiente Python separato)."""
import argparse
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import audio_utils as au  # noqa: E402
import paths  # noqa: E402


def load_seedvc():
    repo = paths.seedvc()
    os.chdir(repo)  # Seed-VC usa percorsi relativi per i modelli
    sys.path.insert(0, str(repo))
    # i checkpoint ufficiali sono in formato pickle: serve il caricamento completo
    os.environ["TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD"] = "1"
    import inference
    return inference


def vc_args(**over):
    base = dict(diffusion_steps=30, length_adjust=1.0, inference_cfg_rate=0.7,
                f0_condition=True, auto_f0_adjust=False, semi_tone_shift=0,
                checkpoint=None, config=None, fp16=True, source=None, target=None, output=None)
    base.update(over)
    return argparse.Namespace(**base)


def median_pitch(path):
    """Nota tipica (Hz) della voce, analizzando al massimo 60 secondi."""
    import librosa
    import numpy as np
    y, sr = librosa.load(path, sr=16000, mono=True)
    if not len(y) or np.abs(y).max() < 1e-4:
        return None
    y = librosa.effects.trim(y, top_db=35)[0][: sr * 60]
    f0 = librosa.yin(y, fmin=65, fmax=900, sr=sr, frame_length=1024)
    rms = librosa.feature.rms(y=y, frame_length=1024)[0]
    n = min(len(f0), len(rms))
    voiced = f0[:n][rms[:n] > rms.max() * 0.15]
    return float(np.median(voiced)) if len(voiced) else None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source")
    parser.add_argument("--reference")
    parser.add_argument("--output")
    parser.add_argument("--pitch", default="0", help="auto | parlato | semitoni")
    parser.add_argument("--steps", type=int, default=30)
    parser.add_argument("--takes", type=int, default=1, help="tentativi per ogni pezzo")
    parser.add_argument("--prefetch", action="store_true")
    parser.add_argument("--model", help="modello allenato sulla voce dell'utente")
    parser.add_argument("--model-config")
    a = parser.parse_args()
    paths.prepare_env()
    # percorsi assoluti prima di cambiare cartella
    source, reference, output, model, config = (
        str(Path(p).resolve()) if p else None
        for p in (a.source, a.reference, a.output, a.model, a.model_config))

    import torch
    cuda = torch.cuda.is_available()
    inference = load_seedvc()
    if a.prefetch:
        inference.load_models(vc_args(fp16=cuda))
        return

    shift, auto = 0, False
    if a.pitch == "auto":
        shift = au.octave_shift(median_pitch(source), median_pitch(reference))
        print(f"Spostamento automatico: {shift} semitoni", flush=True)
    elif a.pitch == "parlato":
        auto = True
    else:
        shift = int(a.pitch)

    convert(inference, source, reference, output, a.steps, shift, auto, cuda, model, config, a.takes)


# Seed-VC lavora su finestre di 30 s che comprendono anche il campione della voce:
# con un campione di 12 s restano 16 s di canzone per volta (con 25 s erano solo 5).
REFERENCE_SECONDS = 12
PART_SECONDS = 16


def take_path(output, take):
    path = Path(output)
    return path if not take else path.with_name(f"{path.stem}_{take + 1}{path.suffix}")


def convert(inference, source, reference, output, steps, shift, auto, cuda,
            model=None, config=None, takes=1):
    import numpy as np
    data, sr = au.read(source)
    mono = data.mean(axis=1)
    ref_data, ref_sr = au.read(reference)
    results = [np.zeros(len(mono), np.float32) for _ in range(takes)]
    parts = au.split_at_pauses(mono, sr, PART_SECONDS)
    load, cache = inference.load_models, []

    def load_once(args):
        if not cache:
            cache.append(load(args))
        return cache[0]

    inference.load_models = load_once
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        ref = Path(tmp) / "ref.wav"
        au.write(ref, ref_data[: ref_sr * REFERENCE_SECONDS], ref_sr)
        pad, half = int(sr * 0.3), int(sr * 0.02)
        for number, (start, end) in enumerate(parts):
            # un po' di contesto oltre i tagli, così le parole al confine restano intere
            low, high = max(0, start - pad), min(len(mono), end + pad)
            piece = mono[low:high]
            if not len(piece) or np.abs(piece).max() < 2e-3:
                continue  # silenzio: resta silenzio
            src = Path(tmp) / f"src{number}.wav"
            au.write(src, piece[:, None], sr)
            position = np.arange(low, high)
            weight = np.ones(high - low, np.float32)
            # dissolvenza incrociata di 40 ms sul taglio (le due rampe sommano a 1)
            if start > 0:
                weight *= np.clip((position - (start - half)) / (2 * half), 0, 1)
            if end < len(mono):
                weight *= np.clip(((end + half) - position) / (2 * half), 0, 1)
            for take, result in enumerate(results):
                print(f"{int(100 * (number * takes + take) / (len(parts) * takes))}%|", flush=True)
                out_dir = Path(tmp) / f"out{number}_{take}"
                inference.main(vc_args(source=str(src), target=str(ref), output=str(out_dir),
                                       diffusion_steps=steps, semi_tone_shift=shift,
                                       auto_f0_adjust=auto, fp16=cuda,
                                       checkpoint=model, config=config))
                converted, out_sr = au.read(next(out_dir.glob("*.wav")))
                converted = converted.mean(axis=1)
                if out_sr != sr:
                    import librosa
                    converted = librosa.resample(converted, orig_sr=out_sr, target_sr=sr)
                # stessa durata del pezzo originale: resta a tempo sul beat
                chunk = np.zeros(high - low, np.float32)
                chunk[: len(converted)] = converted[: high - low]
                result[low:high] += chunk * weight
    inference.load_models = load
    for take, result in enumerate(results):
        au.write(take_path(output, take), result[:, None], sr)


if __name__ == "__main__":
    main()
