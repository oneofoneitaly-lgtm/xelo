"""Che PC è? Scheda video, processore, memoria e disco."""
import ctypes
import os
import platform
import shutil
import subprocess

import paths


def cpu_name():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            return winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
    except (ImportError, OSError):
        return platform.processor() or platform.machine()


def ram_gb():
    if hasattr(ctypes, "windll"):
        class Status(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                (n, ctypes.c_ulonglong) for n in ("total", "free", "tp", "fp", "tv", "fv", "ev")]
        status = Status(length=ctypes.sizeof(Status))
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
        return status.total / 2**30
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30


def nvidia():
    """(nome, GB di memoria, driver) oppure None."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version",
                              "--format=csv,noheader,nounits"], capture_output=True, text=True,
                             timeout=20, creationflags=paths.NO_WINDOW)
        name, memory, driver = [v.strip() for v in out.stdout.splitlines()[0].split(",")]
        return name, round(float(memory) / 1024), driver
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return None


def display_adapter():
    """Nome della scheda video non NVIDIA (solo Windows)."""
    if not hasattr(ctypes, "windll"):
        return None

    class Device(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong), ("name", ctypes.c_wchar * 32),
                    ("string", ctypes.c_wchar * 128), ("flags", ctypes.c_ulong),
                    ("id", ctypes.c_wchar * 128), ("key", ctypes.c_wchar * 128)]
    device = Device(cb=ctypes.sizeof(Device))
    if ctypes.windll.user32.EnumDisplayDevicesW(None, 0, ctypes.byref(device), 0):
        return device.string
    return None


def detect():
    gpu = nvidia()
    return {"gpu": gpu, "adapter": None if gpu else display_adapter(), "cpu": cpu_name(),
            "threads": os.cpu_count(), "ram": round(ram_gb()),
            "disk": round(shutil.disk_usage(paths.home().anchor or "/").free / 1e9),
            "os": f"{platform.system()} {platform.release()}"}
