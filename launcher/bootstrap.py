"""Xelo.exe: al primo avvio installa i motori audio, poi apre il programma."""
import hashlib
import io
import os
import queue
import shutil
import subprocess
import sys
import threading
import traceback
import urllib.request
import zipfile
from pathlib import Path

FROZEN = getattr(sys, "frozen", False)
BUNDLE = Path(sys._MEIPASS) if FROZEN else Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BUNDLE / "app"))
import paths  # noqa: E402
import update  # noqa: E402

SEEDVC_COMMIT = "51383efd921027683c89e5348211d93ff12ac2a8"
SEEDVC_URL = f"https://codeload.github.com/Plachtaa/seed-vc/zip/{SEEDVC_COMMIT}"
TORCH = ["torch==2.8.0", "torchaudio==2.8.0", "torchvision==0.23.0"]


def nvidia_name():
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
                             capture_output=True, text=True, timeout=20,
                             creationflags=paths.NO_WINDOW)
        return out.stdout.strip() if out.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def torch_variant(gpu):
    if not gpu:
        return "cpu"
    # le RTX serie 50 vogliono cu128; le schede più vecchie funzionano con cu126
    return "cu128" if ("RTX 50" in gpu or "RTX PRO" in gpu) else "cu126"


def stamp(variant):
    h = hashlib.sha256(variant.encode() + SEEDVC_COMMIT.encode() + " ".join(TORCH).encode())
    for name in ("requirements-studio.txt", "requirements-voce.txt"):
        h.update((BUNDLE / "app" / name).read_bytes())  # cambia requisiti = reinstalla
    return h.hexdigest()


def copy_app():
    target = paths.home() / "app"
    shutil.copytree(BUNDLE / "app", target, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__"))
    return target


def child_env():
    env = dict(os.environ)
    for key in ("PYTHONHOME", "PYTHONPATH", "TCL_LIBRARY", "TK_LIBRARY"):
        env.pop(key, None)
    env.update(UV_PYTHON_INSTALL_DIR=str(paths.home() / "python"),
               UV_CACHE_DIR=str(paths.home() / "cache"),
               UV_HTTP_TIMEOUT="300", PYTHONUTF8="1", PYTHONUNBUFFERED="1",
               XELO_HOME=str(paths.home()))
    return env


class Installer:
    def __init__(self, say, force_cpu=False):
        self.say = say
        self.uv = str(BUNDLE / "bin" / "uv.exe") if FROZEN else "uv"
        self.gpu = "" if force_cpu else nvidia_name()
        self.variant = torch_variant(self.gpu)
        self.marker = paths.home() / "installed.txt"

    def installed(self):
        return self.marker.is_file() and self.marker.read_text() == stamp(self.variant)

    def run(self, *cmd):
        self.say("> " + " ".join(str(c) for c in cmd))
        proc = subprocess.Popen([str(c) for c in cmd], env=child_env(), stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                errors="replace", creationflags=paths.NO_WINDOW)
        for line in proc.stdout:
            self.say(line.rstrip())
        if proc.wait() != 0:
            raise RuntimeError(f"Command failed ({proc.returncode}). Check your internet "
                               "and free disk space, then open Xelo again.")

    def env(self, name, extra):
        app = paths.home() / "app"
        python = paths.python(name)
        if not python.is_file():
            self.run(self.uv, "venv", "--python", "3.11", "--python-preference",
                     "only-managed", python.parent.parent)
        self.run(self.uv, "pip", "install", "--python", python, *TORCH, "--index-url",
                 f"https://download.pytorch.org/whl/{self.variant}")
        self.run(self.uv, "pip", "install", "--python", python,
                 "-r", app / f"requirements-{name}.txt", *TORCH, *extra)

    def install(self):
        home = paths.home()
        home.mkdir(parents=True, exist_ok=True)
        self.marker.unlink(missing_ok=True)
        free = shutil.disk_usage(home).free / 1e9
        need = 8 if self.variant == "cpu" else 15
        if free < need and not paths.python("voce").is_file():
            raise RuntimeError(f"About {need} GB free are needed, you have {free:.0f}.")
        self.say(f"##1/5 Graphics card: {self.gpu or 'no NVIDIA, using the processor'}")
        app = copy_app()
        self.say("##2/5 Installing the split and clean engine")
        extra = "cpu" if self.variant == "cpu" else "gpu"
        self.env("studio", [f"audio-separator[{extra}]==0.49.1"])
        self.say("##3/5 Installing the voice engine")
        self.env("voce", [])
        self.say("##4/5 Downloading Seed-VC and FFmpeg")
        if not (paths.seedvc() / "inference.py").is_file():
            with urllib.request.urlopen(SEEDVC_URL, timeout=300) as response:
                archive = zipfile.ZipFile(io.BytesIO(response.read()))
            tmp = home / "seed-vc-tmp"
            shutil.rmtree(tmp, ignore_errors=True)
            archive.extractall(tmp)
            shutil.rmtree(paths.seedvc(), ignore_errors=True)
            (tmp / f"seed-vc-{SEEDVC_COMMIT}").rename(paths.seedvc())
            shutil.rmtree(tmp, ignore_errors=True)
        (home / "bin").mkdir(exist_ok=True)
        ffmpeg = home / "bin" / ("ffmpeg.exe" if sys.platform == "win32" else "ffmpeg")
        self.run(paths.python("studio"), "-c",
                 "import imageio_ffmpeg,shutil,sys;shutil.copy(imageio_ffmpeg.get_ffmpeg_exe(),sys.argv[1])",
                 ffmpeg)
        self.say("##5/5 Downloading the AI models (the longest part)")
        self.run(paths.python("studio"), app / "worker.py", "--prefetch")
        self.marker.write_text(stamp(self.variant))


def launch():
    app = copy_app()
    python = paths.python("studio")
    pythonw = python.with_name("pythonw.exe")
    subprocess.Popen([str(pythonw if pythonw.is_file() else python), str(app / "main.py")],
                     env=child_env(), cwd=str(app))


SHORTCUT_SCRIPT = """
$shell = New-Object -ComObject WScript.Shell
foreach ($folder in [Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs')) {
    $link = $shell.CreateShortcut((Join-Path $folder 'Xelo.lnk'))
    $link.TargetPath = $env:XELO_TARGET
    $link.IconLocation = $env:XELO_TARGET + ',0'
    $link.Description = 'Xelo - Adryh Projects'
    $link.Save()
}
"""


def install_shortcuts():
    """Tiene una copia di Xelo in AppData e mette 'Xelo' sul desktop e nel menu Start."""
    if not (FROZEN and sys.platform == "win32"):
        return
    try:
        home = paths.home()
        home.mkdir(parents=True, exist_ok=True)
        exe, target = Path(sys.executable).resolve(), (home / "Xelo.exe").resolve()
        file = BUNDLE / "app" / "VERSION"
        version = file.read_text().strip() if file.is_file() else ""
        marker = home / "copy-version.txt"
        have = marker.read_text().strip() if marker.is_file() else ""
        if exe == target:
            marker.write_text(version)
        elif not target.is_file() or update.parse(version) > update.parse(have):
            shutil.copy2(exe, target)
            marker.write_text(version)
        done = home / "shortcut-done.txt"
        if not done.is_file():  # una volta sola: se lo cancelli, non ritorna
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                            SHORTCUT_SCRIPT], env=dict(os.environ, XELO_TARGET=str(target)),
                           check=True, capture_output=True, timeout=30,
                           creationflags=paths.NO_WINDOW)
            done.write_text("ok")
    except Exception:  # il collegamento è un di più: Xelo parte lo stesso
        (paths.home() / "shortcut.log").write_text(traceback.format_exc(), encoding="utf-8")


def self_update():
    """Se c'è una versione nuova la scarica e riavvia. Senza internet va avanti e basta."""
    if not FROZEN:
        return False
    exe = Path(sys.executable)
    update.cleanup(exe)
    if os.environ.pop("XELO_UPDATED", None):
        return False
    try:
        file = BUNDLE / "app" / "VERSION"
        found = update.check(file.read_text().strip() if file.is_file() else "")
        if not found:
            return False
        url, sha256, version = found
        download_window(exe, url, sha256, version)
        update.restart(exe, sys.argv[1:])
        return True
    except Exception:
        paths.home().mkdir(parents=True, exist_ok=True)
        (paths.home() / "update.log").write_text(traceback.format_exc(), encoding="utf-8")
        return False


def download_window(exe, url, sha256, version):
    import tkinter as tk
    root = tk.Tk()
    root.title("Xelo")
    root.geometry("360x120")
    root.configure(bg="#0a0a0a")
    tk.Label(root, text=f"Updating Xelo to version {version}…", bg="#0a0a0a", fg="white",
             font=("Segoe UI", 11, "bold")).pack(expand=True)
    result = queue.Queue()

    def work():
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                update.swap(exe, response.read(), sha256)
            result.put(None)
        except Exception as exc:
            result.put(exc)

    threading.Thread(target=work, daemon=True).start()
    root.after(200, lambda: poll())

    def poll():
        if result.empty():
            root.after(200, poll)
        else:
            root.quit()

    root.mainloop()
    root.destroy()
    error = result.get_nowait() if not result.empty() else RuntimeError("Update cancelled")
    if error:
        raise error


def setup_window(installer):
    import tkinter as tk
    root = tk.Tk()
    root.title("Xelo - setup")
    root.geometry("640x540")
    root.configure(bg="#0a0a0a")
    logo = tk.PhotoImage(file=str(BUNDLE / "app" / "assets" / "logo.png"))
    root.iconphoto(True, logo)
    tk.Label(root, image=logo, bg="#0a0a0a").pack(pady=(20, 0))
    tk.Label(root, text="Xelo", font=("Segoe UI", 28, "bold"), bg="#0a0a0a",
             fg="white").pack(pady=(4, 4))
    info = ("First launch: downloading the audio engines (several GB). Internet is only "
            "needed now, then everything runs on your PC.")
    tk.Label(root, text=info, wraplength=560, bg="#0a0a0a", fg="#9a9a9a",
             font=("Segoe UI", 10)).pack()
    step = tk.StringVar(value="Ready to install")
    tk.Label(root, textvariable=step, bg="#0a0a0a", fg="white",
             font=("Segoe UI", 11, "bold")).pack(pady=14)
    log = tk.Text(root, height=10, bg="black", fg="#8b8b8b", relief="flat",
                  font=("Consolas", 8), state="disabled")
    log.pack(fill="both", expand=True, padx=24)
    button = tk.Button(root, text="INSTALL", bg="white", fg="black", relief="flat",
                       font=("Segoe UI", 11, "bold"), padx=30, pady=6)
    button.pack(pady=(14, 6))
    tk.Label(root, text="© 2026 Adryh Projects", bg="#0a0a0a", fg="#6e6e73",
             font=("Segoe UI", 8)).pack(side="bottom", pady=(0, 8))
    messages = queue.Queue()

    def work():
        try:
            installer.install()
            messages.put(("ok", None))
        except Exception as exc:
            messages.put(("line", traceback.format_exc()))
            messages.put(("fail", str(exc)))

    def start():
        button.config(state="disabled", text="INSTALLING…")
        threading.Thread(target=work, daemon=True).start()

    def poll():
        with open(paths.home() / "install.log", "a", encoding="utf-8") as f:
            while not messages.empty():
                kind, text = messages.get()
                if kind == "line":
                    f.write(text + "\n")
                    if text.startswith("##"):
                        step.set(text[2:])
                    log.config(state="normal")
                    log.insert("end", text[-200:] + "\n")
                    log.delete("1.0", "end-200l")
                    log.see("end")
                    log.config(state="disabled")
                elif kind == "ok":
                    launch()
                    root.destroy()
                    return
                else:
                    step.set(text)
                    button.config(state="normal", text="RETRY")
        root.after(150, poll)

    installer.say = lambda text: messages.put(("line", text))
    button.config(command=start)
    paths.home().mkdir(parents=True, exist_ok=True)
    poll()
    root.mainloop()


def main():
    force_cpu = "--cpu" in sys.argv
    headless = "--install-only" in sys.argv
    if not headless and self_update():
        return
    if "--shortcuts" in sys.argv:  # usato dai test automatici
        install_shortcuts()
        return
    if not headless:
        install_shortcuts()
    installer = Installer(print, force_cpu)
    if headless:  # usato dai test automatici
        paths.home().mkdir(parents=True, exist_ok=True)
        with open(paths.home() / "install.log", "w", encoding="utf-8") as f:
            installer.say = lambda text: (f.write(text + "\n"), f.flush())
            try:
                installer.install()
            except Exception:
                f.write(traceback.format_exc())
                sys.exit(1)
    elif installer.installed():
        launch()
    else:
        setup_window(installer)


if __name__ == "__main__":
    main()
