"""Cartelle di Xelo (tutto sta in %LOCALAPPDATA%\\Xelo)."""
import os
import subprocess
import sys
from pathlib import Path

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def home():
    if os.environ.get("XELO_HOME"):
        return Path(os.environ["XELO_HOME"])
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Xelo"


def models():
    return home() / "models"


def seedvc():
    return home() / "seed-vc"


def profile():
    return home() / "voce" / "la_mia_voce.wav"


def recordings():
    return home() / "voce" / "registrazioni"


def recordings_clean():
    return home() / "voce" / "registrazioni_pulite"


def profile_clean():
    return home() / "voce" / "la_mia_voce_pulita.wav"


def model():
    return home() / "voce" / "modello.pth"


def model_config():
    return home() / "voce" / "modello.yml"


def model_info():
    return home() / "voce" / "modello.json"


def python(env):
    folder = home() / "envs" / env
    if sys.platform == "win32":
        return folder / "Scripts" / "python.exe"
    return folder / "bin" / "python"


def ffmpeg():
    name = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    local = home() / "bin" / name
    return str(local) if local.is_file() else "ffmpeg"


def prepare_env():
    os.environ["PATH"] = str(home() / "bin") + os.pathsep + os.environ.get("PATH", "")
    os.environ["PYTHONUTF8"] = "1"
    os.environ["TORCH_HOME"] = str(models() / "torch")
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["HF_HUB_DISABLE_SYMLINKS_WARNING"] = "1"
