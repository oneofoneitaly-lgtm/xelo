"""Allena Seed-VC sulle registrazioni dell'utente (gira nell'ambiente della voce)."""
import argparse
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import audio_utils as au  # noqa: E402
import paths  # noqa: E402
from i18n import set_language, tr  # noqa: E402

CONFIG = "configs/presets/config_dit_mel_seed_uvit_whisper_base_f0_44k.yml"
CHECKPOINT = "DiT_seed_v2_uvit_whisper_base_f0_44k_bigvgan_pruned_ft_ema_v2.pth"
MIN_SECONDS = 60
CLIP_SECONDS = 10


def step(text):
    print("@XELO " + json.dumps({"type": "step", "text": text}), flush=True)


def prepare_clips(source, target, clip_seconds=CLIP_SECONDS):
    """Taglia le registrazioni in frasi senza silenzio. Ritorna i secondi utili."""
    target.mkdir(parents=True, exist_ok=True)
    total, number = 0.0, 0
    for file in sorted(Path(source).glob("*.wav")):
        data, sr = au.read(file)
        mono = data.mean(axis=1)
        for start, end in au.split_at_pauses(mono, sr, clip_seconds):
            piece = au.trim_silence(mono[start:end], sr)
            if len(piece) < 1.5 * sr:
                continue  # silenzio o frammento troppo corto per imparare
            au.write(target / f"clip{number:05d}.wav", piece[:, None], sr)
            total += len(piece) / sr
            number += 1
    return total


def keep_awake():
    """Su Windows evita che il PC vada in sospensione durante l'allenamento."""
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", required=True)
    parser.add_argument("--steps", type=int, default=0, help="0 = automatico")
    parser.add_argument("--min-seconds", type=float, default=MIN_SECONDS)
    parser.add_argument("--lang", default="en")
    parser.add_argument("--strong", action="store_true", help="allenamento intensivo")
    a = parser.parse_args()
    set_language(a.lang)
    paths.prepare_env()
    data = Path(a.data).resolve()  # prima di cambiare cartella

    import torch
    cuda = torch.cuda.is_available()
    steps = a.steps or ((2500 if cuda else 700) if a.strong else (1000 if cuda else 200))
    repo = paths.seedvc()
    os.chdir(repo)
    sys.path.insert(0, str(repo))
    os.environ["TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD"] = "1"
    keep_awake()

    with tempfile.TemporaryDirectory(prefix="xelo_", ignore_cleanup_errors=True) as tmp:
        step(tr("Preparing your recordings"))
        seconds = prepare_clips(data, Path(tmp))
        if seconds < a.min_seconds:
            print(f"Troppo poco audio: {seconds:.0f} s", flush=True)
            return 3
        print(f"Audio utile: {seconds:.0f} s", flush=True)

        step(tr("Loading the voice engine"))
        import train as seed  # il train.py di Seed-VC, non questo file
        from hf_utils import load_custom_model_from_hf
        seed.tqdm = lambda items, **_: items  # l'avanzamento lo stampiamo noi
        run = Path("runs") / "xelo"
        shutil.rmtree(run, ignore_errors=True)
        trainer = seed.Trainer(
            CONFIG, load_custom_model_from_hf("Plachta/Seed-VC", CHECKPOINT, None), tmp, "xelo",
            batch_size=1, steps=steps, save_interval=steps + 1, max_epochs=10 ** 6,
            device="cuda:0" if cuda else "cpu")

        original, done, started = trainer.train_one_step, [0], [0.0]

        def one_step(batch):
            if not done[0]:
                started[0] = time.time()
            loss = original(batch)
            done[0] += 1
            each = (time.time() - started[0]) / done[0]
            left = max(1, round(each * (steps - done[0]) / 60))
            step(tr("Learning your voice: step {} of {} (about {} min left)",
                    done[0], steps, left))
            print(f"{int(100 * done[0] / steps)}%|  {each:.1f} s/step", flush=True)
            return loss

        trainer.train_one_step = one_step
        trainer.train()

        step(tr("Saving your voice model"))
        paths.model().parent.mkdir(parents=True, exist_ok=True)
        part = paths.model().with_suffix(".part")
        shutil.move(run / "ft_model.pth", part)
        part.replace(paths.model())
        shutil.copy(CONFIG, paths.model_config())
        paths.model_info().write_text(json.dumps(
            {"seconds": round(seconds), "steps": steps}), encoding="utf-8")
        shutil.rmtree(run, ignore_errors=True)
    return 0


if __name__ == "__main__":
    # la cartella di Xelo contiene un altro "train": quello di Seed-VC deve venire prima
    here = str(Path(__file__).parent)
    sys.path[:] = [p for p in sys.path if p != here] + [here]
    sys.exit(main())
