"""Aggiornamento automatico di Xelo.exe dalle release GitHub."""
import hashlib
import json
import os
import re
import subprocess
import urllib.request
from pathlib import Path

REPO = "oneofoneitaly-lgtm/xelo"
API = f"https://api.github.com/repos/{REPO}/releases/latest"


def parse(version):
    return tuple(int(n) for n in re.findall(r"\d+", version or ""))


def find_update(current, release):
    """Ritorna (url, sha256, versione) se la release è più nuova e verificabile."""
    tag = release.get("tag_name", "")
    if not current or parse(tag) <= parse(current):
        return None
    for asset in release.get("assets", []):
        digest = asset.get("digest") or ""
        url = asset.get("browser_download_url", "")
        if (asset.get("name") == "Xelo.exe" and digest.startswith("sha256:")
                and url.startswith(f"https://github.com/{REPO}/releases/download/")):
            return url, digest[7:], tag.lstrip("v")
    return None


def check(current):
    request = urllib.request.Request(API, headers={"User-Agent": "Xelo"})
    with urllib.request.urlopen(request, timeout=6) as response:
        return find_update(current, json.load(response))


def swap(exe, data, sha256):
    """Sostituisce l'exe (Windows permette di rinominarlo anche mentre gira)."""
    if hashlib.sha256(data).hexdigest() != sha256:
        raise ValueError("Download rovinato: firma diversa")
    exe = Path(exe)
    new, old = exe.with_name(exe.name + ".new"), exe.with_name(exe.name + ".old")
    new.write_bytes(data)
    if old.exists():
        old.unlink()
    os.replace(exe, old)
    try:
        os.replace(new, exe)
    except OSError:
        os.replace(old, exe)  # rimette quello di prima
        raise


def cleanup(exe):
    try:
        Path(str(exe) + ".old").unlink(missing_ok=True)
    except OSError:
        pass  # il vecchio processo sta ancora chiudendo


def restart(exe, args):
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1", XELO_UPDATED="1")
    subprocess.Popen([str(exe), *args], env=env)
