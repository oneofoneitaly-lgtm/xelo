"""Motore di Xelo: esegue un lavoro descritto in un file JSON.

Parla con l'interfaccia stampando righe '@XELO {json}'.
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import audio_utils as au  # noqa: E402
import fx  # noqa: E402
import paths  # noqa: E402
from i18n import note, set_language, tr  # noqa: E402

MODELS = {
    "split": "model_bs_roformer_ep_317_sdr_12.9755.ckpt",
    "doubles": "mel_band_roformer_karaoke_aufr33_viperx_sdr_10.1956.ckpt",
    "echo": "dereverb-echo_mel_band_roformer_sdr_13.4843_v2.ckpt",
    "noise": "denoise_mel_band_roformer_aufr33_sdr_27.9959.ckpt",
}
CLEAN_STEPS = [
    ("doubles", "vocals", "Removing doubles"),
    ("echo", "dry", "Removing echo and reverb"),
    ("noise", "dry", "Removing noise"),
]


def emit(kind, **data):
    print("@XELO " + json.dumps({"type": kind, **data}), flush=True)


def to_wav(src, dst):
    """Qualsiasi audio/video -> WAV 44.1 kHz stereo."""
    cmd = [paths.ffmpeg(), "-y", "-loglevel", "error", "-i", str(src),
           "-vn", "-ac", "2", "-ar", str(au.SR), str(dst)]
    result = subprocess.run(cmd, capture_output=True, text=True, errors="replace",
                            creationflags=paths.NO_WINDOW)
    if result.returncode != 0:
        raise RuntimeError(tr("I can't read the audio file: {}", result.stderr.strip()[-300:]))


def run_voice(cmd):
    sys.stdout.flush()
    # handle passati esplicitamente: senza, su Windows l'output del figlio va perso
    return subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=sys.stdout, stderr=sys.stderr,
                          creationflags=paths.NO_WINDOW).returncode


class Engine:
    def __init__(self, work):
        self.work = Path(work)
        self._sep = None

    def separator(self, model):
        from audio_separator.separator import Separator
        if self._sep is None:
            self._sep = Separator(model_file_dir=str(paths.models()), output_dir=str(self.work),
                                  output_format="WAV", use_soundfile=True)
        self._sep.load_model(model_filename=model)
        return self._sep

    def run_model(self, key, src):
        """Ritorna {nome_stem_minuscolo: percorso}."""
        outputs = self.separator(MODELS[key]).separate(str(src))
        stems = {}
        for name in outputs:
            path = Path(name)
            if not path.is_absolute():
                path = self.work / path
            tail = path.stem[len(Path(src).stem):].lower()
            stem = tail[tail.find("(") + 1 : tail.find(")")]
            stems[stem] = path
        return stems

    def split(self, src):
        emit("step", text=tr("Splitting vocals and beat"))
        stems = self.run_model("split", src)
        return stems["vocals"], stems["instrumental"]

    def clean(self, voice, opts):
        current = voice
        for i, (key, stem, label) in enumerate(CLEAN_STEPS):
            if opts.get(key):
                emit("step", text=tr(label))
                # nomi corti: evitano percorsi troppo lunghi su Windows
                short = self.work / f"c{i}.wav"
                shutil.copy(current, short)
                current = self.run_model(key, short)[stem]
        data, sr = au.read(current)
        if opts.get("polish"):
            emit("step", text=tr("Final polish"))
            data = au.polish(data, sr)
        out = self.work / "clean.wav"
        au.write(out, data, sr)
        return out

    def mix(self, voice, beat_file, opts):
        """Ritorna i file del mix: voce con effetti e, se c'è il beat, il brano finito."""
        import fx
        data, sr = au.read(voice)
        beat = au.read(beat_file)[0] if beat_file else None
        key = opts.get("key", "auto")
        if key == "auto":
            emit("step", text=tr("Finding the key"))
            root, mode = fx.detect_key(beat if beat is not None else data, sr)
        else:
            root, mode = int(key.split(":")[0]), key.split(":")[1]
        name = f"{note(root)} {tr('major' if mode == 'maj' else 'minor')}"
        emit("step", text=tr("Autotune and effects ({})", name))
        bpm = fx.detect_bpm(beat, sr) if beat is not None else 120.0
        if beat is not None and opts.get("flow", "original") != "original":
            emit("step", text=tr("Adjusting the flow"))
        data = fx.apply_flow(data, sr, beat, opts.get("flow", "original"))
        processed = fx.process_voice(data, sr, root, mode, opts.get("autotune", 75),
                                     opts.get("speed", 60), opts.get("reverb", 30),
                                     opts.get("delay", 15), bpm, opts.get("air", 40),
                                     **{k: opts[k] for k in ("drive", "double", "division", "lofi")
                                        if k in opts})
        out = self.work / "voice_fx.wav"
        au.write(out, processed * (0.89 / max(float(abs(processed).max()), 1e-6)), sr)
        results = {tr("Mixed vocals"): out}
        if beat is not None:
            emit("step", text=tr("Joining vocals and beat"))
            final = self.work / "final.wav"
            au.write(final, fx.master(processed, beat, sr, opts.get("voice_db", 0)), sr)
            results[tr("Final mix")] = final
        return results

    def from_guide(self, guide, profile, beat_file, opts):
        """Guida cantata + testo -> voce (tua), effetti e mix sul beat."""
        voice = self.clean(guide, opts)
        text, spans = opts.get("lyrics", "").strip(), []
        if text:
            emit("step", text=tr("Following the lyrics word by word"))
            import lyrics
            spans = lyrics.align(str(voice), text)
            voice = lyrics.apply(voice, self.work / "clear.wav", spans, 0.7)
        if not opts.get("already_me"):
            voice = self.convert(voice, profile, opts)
            if spans:
                voice = lyrics.apply(voice, self.work / "converted_clear.wav", spans, 0.8)
        return {tr("Your voice"): voice, **self.mix(voice, beat_file, opts)}

    def studio(self, voice, opts):
        """Voce convertita: via l'eco di stanza e i fruscii, poi suono da studio."""
        emit("step", text=tr("Studio sound"))
        current = voice
        for i, key in enumerate(("echo", "noise")):
            short = self.work / f"s{i}.wav"
            shutil.copy(current, short)
            current = self.run_model(key, short)["dry"]
        data, sr = au.read(current)
        data = fx.studio(data, sr, float(opts.get("studio_amount", 100)))
        out = self.work / "studio.wav"
        au.write(out, data, sr)
        return out

    def convert(self, voice, profile, opts):
        emit("step", text=tr("Turning it into your voice (same flow and melody)"))
        out = self.work / "converted.wav"
        if paths.profile_clean().is_file() and opts.get("use_model", True):
            profile = paths.profile_clean()  # riferimento senza eco di stanza
        clear = opts.get("clear_words", True)
        takes = 3 if clear else 1
        cmd = [str(paths.python("voce")), str(Path(__file__).parent / "voice.py"),
               "--source", str(voice), "--reference", str(profile), "--output", str(out),
               "--pitch", str(opts.get("pitch", "0")),
               "--steps", str(int(opts.get("steps", 30))), "--takes", str(takes)]
        if opts.get("use_model", True) and paths.model().is_file():
            print("Uso il modello allenato sulla tua voce", flush=True)
            cmd += ["--model", str(paths.model()), "--model-config", str(paths.model_config())]
        if run_voice(cmd) != 0:
            raise RuntimeError(tr("Voice conversion failed (details in the log)."))
        if clear:
            emit("step", text=tr("Making every word clear"))
            import clarity
            files = [out if not i else out.with_name(f"{out.stem}_{i + 1}.wav")
                     for i in range(takes)]
            out = clarity.improve(voice, files, self.work / "converted_words.wav",
                                  opts.get("lyrics", ""), semitones(opts),
                                  float(opts.get("word_help", 70)) / 100)
        if opts.get("studio", True):
            out = self.studio(out, opts)
        return out


def semitones(opts):
    pitch = str(opts.get("pitch", "0"))
    return int(pitch) if pitch.lstrip("-").isdigit() else 0


def follow_key(beat, out, shift):
    """Sposta il beat nella stessa nota della voce (le ottave intere non servono)."""
    steps = (shift + 6) % 12 - 6
    if not steps:
        return beat
    from pedalboard import Pedalboard, PitchShift
    data, sr = au.read(beat)
    moved = Pedalboard([PitchShift(semitones=float(steps))])(data.T, sr).T
    au.write(out, moved, sr)
    return out


def export(src, folder, label, fmt):
    """Salva un risultato nel formato scelto nelle impostazioni."""
    if fmt == "wav":
        final = folder / f"{label}.wav"
        shutil.copy(src, final)
        return final
    codec = {"wav16": ["-c:a", "pcm_s16le"], "flac": ["-c:a", "flac"],
             "mp3": ["-c:a", "libmp3lame", "-b:a", "320k"]}[fmt]
    final = folder / f"{label}.{'wav' if fmt == 'wav16' else fmt}"
    subprocess.run([paths.ffmpeg(), "-y", "-loglevel", "error", "-i", str(src), *codec,
                    str(final)], check=True, creationflags=paths.NO_WINDOW)
    return final


def unique_dir(base, name):
    target = Path(base) / name
    n = 2
    while target.exists():
        target = Path(base) / f"{name} ({n})"
        n += 1
    target.mkdir(parents=True)
    return target


def clean_recordings():
    """Toglie eco e rumore dalle registrazioni (una volta sola per ognuna)."""
    folder = paths.recordings_clean()
    folder.mkdir(parents=True, exist_ok=True)
    todo = [f for f in sorted(paths.recordings().glob("*.wav"))
            if not (folder / f.name).is_file()]
    for number, file in enumerate(todo, 1):
        emit("step", text=tr("Cleaning your recordings: {} of {}", number, len(todo)))
        with tempfile.TemporaryDirectory(prefix="xelo_", ignore_cleanup_errors=True) as tmp:
            engine = Engine(tmp)
            short = Path(tmp) / "r.wav"
            shutil.copy(file, short)
            data, sr = au.read(engine.clean(short, {"echo": True, "noise": True}))
            au.write(folder / file.name, data, sr)
    # il riferimento di 12 secondi: dalla prima registrazione pulita
    first = next(iter(sorted(folder.glob("*.wav"))), None)
    if first and not paths.profile_clean().is_file():
        data, sr = au.read(first)
        au.write(paths.profile_clean(), au.voice_reference(data, sr, 12), sr)


def train(job):
    opts = job.get("options", {})
    data_folder = paths.recordings()
    if opts.get("clean_training", True):
        clean_recordings()
        data_folder = paths.recordings_clean()
    cmd = [str(paths.python("voce")), str(Path(__file__).parent / "train.py"),
           "--data", str(data_folder), "--lang", job.get("lang", "en"),
           "--steps", str(int(opts.get("steps", 0))),
           "--min-seconds", str(opts.get("min_seconds", 60))]
    if opts.get("strong"):
        cmd.append("--strong")
    code = run_voice(cmd)
    if code == 3:
        raise RuntimeError(tr("Add more recordings: I need at least 1 minute of voice."))
    if code != 0:
        raise RuntimeError(tr("Training failed (details in the log)."))
    emit("done", folder=str(paths.model().parent), files=[])


def run(job):
    set_language(job.get("lang", "en"))
    if job["mode"] == "train":
        return train(job)
    source = Path(job["input"])
    if not source.is_file():
        raise RuntimeError(tr("File not found: {}", source))
    mode = job["mode"]  # split | clean | voice | mix | guide
    opts = job.get("options", {})
    profile = paths.profile()
    needs_profile = mode == "voice" or (mode == "guide" and not opts.get("already_me"))
    if needs_profile and not profile.is_file():
        raise RuntimeError(tr("Record or import your voice first."))

    with tempfile.TemporaryDirectory(prefix="xelo_", ignore_cleanup_errors=True) as tmp:
        engine = Engine(tmp)
        wav = Path(tmp) / "input.wav"
        emit("step", text=tr("Reading the file"))
        to_wav(source, wav)

        results = {}
        voice, beat = wav, None
        if mode == "split" or opts.get("has_beat"):
            voice, beat = engine.split(wav)

        if mode == "split":
            results = {tr("Vocals"): voice, tr("Beat"): beat}
        elif mode == "clean":
            results[tr("Clean vocals")] = engine.clean(voice, opts)
            if beat:
                results[tr("Beat")] = beat
        elif mode == "voice":
            # pulire prima rende la conversione molto più fedele
            prepared = engine.clean(voice, opts)
            text, spans = opts.get("lyrics", "").strip(), []
            if text:
                emit("step", text=tr("Following the lyrics word by word"))
                import lyrics
                spans = lyrics.align(str(prepared), text)
                clear = lyrics.apply(prepared, Path(tmp) / "clear.wav", spans, 0.7)
            converted = engine.convert(clear if spans else prepared, profile, opts)
            if spans:
                converted = lyrics.apply(converted, Path(tmp) / "converted_clear.wav", spans, 0.8)
            results[tr("Your voice")] = converted
            if beat:
                emit("step", text=tr("Putting your voice back on the beat"))
                if opts.get("beat_follow", True):
                    beat = follow_key(beat, Path(tmp) / "beat_key.wav", semitones(opts))
                v, sr = au.read(converted)
                b, _ = au.read(beat)
                original, _ = au.read(prepared)
                mixed = Path(tmp) / "mix.wav"
                au.write(mixed, au.mix(v, b, sr, original), sr)
                results[tr("Song with your voice")] = mixed
                results[tr("Beat")] = beat
        elif mode == "guide":
            beat_wav = None
            if job.get("beat"):
                beat_wav = Path(tmp) / "beat_in.wav"
                to_wav(job["beat"], beat_wav)
            results = engine.from_guide(voice, profile, beat_wav, opts)
        elif mode == "mix":
            beat_wav = None
            if job.get("beat"):
                beat_wav = Path(tmp) / "beat_in.wav"
                to_wav(job["beat"], beat_wav)
            elif beat:  # canzone intera: usa il beat appena separato
                beat_wav = beat
            results = engine.mix(voice, beat_wav, opts)
        else:
            raise RuntimeError(f"Modalità sconosciuta: {mode}")

        out_dir = unique_dir(job["output_dir"], source.stem[:60].strip(" .") or "audio")
        files = []
        for label, path in results.items():
            final = export(path, out_dir, label, job.get("format", "wav"))
            files.append({"label": label, "path": str(final)})
    emit("done", folder=str(out_dir), files=files)


def prefetch():
    """Scarica tutti i modelli: dopo, Xelo funziona senza internet."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        engine = Engine(tmp)
        for key, model in MODELS.items():
            emit("step", text=f"Scarico il modello: {key}")
            engine.separator(model)
    emit("step", text="Scarico il modello per il testo")
    from torchaudio.pipelines import MMS_FA
    MMS_FA.get_model()
    emit("step", text="Scarico il modello voce")
    cmd = [str(paths.python("voce")), str(Path(__file__).parent / "voice.py"), "--prefetch"]
    if run_voice(cmd) != 0:
        raise RuntimeError("Download del modello voce non riuscito.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--job")
    parser.add_argument("--prefetch", action="store_true")
    args = parser.parse_args()
    paths.prepare_env()
    try:
        if args.prefetch:
            prefetch()
        else:
            run(json.loads(Path(args.job).read_text(encoding="utf-8")))
    except Exception as exc:  # l'interfaccia mostra il messaggio
        traceback.print_exc()
        message = str(exc) or exc.__class__.__name__
        if "out of memory" in message.lower():
            message = tr("Your graphics card ran out of memory: close games and other programs and try again.")
        emit("error", text=message)
        sys.exit(1)


if __name__ == "__main__":
    main()
