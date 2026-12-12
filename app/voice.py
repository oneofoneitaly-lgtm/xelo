"""Conversione voce con Seed-VC (gira nel suo ambiente Python separato)."""
import argparse
import os
import shutil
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
    parser.add_argument("--pitch", default="auto", help="auto | parlato | semitoni")
    parser.add_argument("--steps", type=int, default=30)
    parser.add_argument("--prefetch", action="store_true")
    a = parser.parse_args()
    paths.prepare_env()
    # percorsi assoluti prima di cambiare cartella
    source, reference, output = (str(Path(p).resolve()) if p else None
                                 for p in (a.source, a.reference, a.output))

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

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        src, ref = Path(tmp) / "src.wav", Path(tmp) / "ref.wav"
        shutil.copy(source, src)
        shutil.copy(reference, ref)
        out_dir = Path(tmp) / "out"
        inference.main(vc_args(source=str(src), target=str(ref), output=str(out_dir),
                               diffusion_steps=a.steps, semi_tone_shift=shift,
                               auto_f0_adjust=auto, fp16=cuda))
        shutil.copy(next(out_dir.glob("*.wav")), output)


if __name__ == "__main__":
    main()
