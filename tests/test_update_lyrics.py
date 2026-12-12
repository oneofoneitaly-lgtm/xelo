import hashlib
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "app"))
import lyrics
import update

SR = 44100


def release(tag, url="https://github.com/oneofoneitaly-lgtm/xelo/releases/download/x/Xelo.exe"):
    return {"tag_name": tag, "assets": [{"name": "Xelo.exe", "digest": "sha256:ab",
                                         "browser_download_url": url}]}


def test_find_update():
    assert update.find_update("1.0.9", release("v1.0.10"))[2] == "1.0.10"
    assert update.find_update("1.0.10", release("v1.0.10")) is None
    assert update.find_update("", release("v1.0.10")) is None
    assert update.find_update("1.0.1", release("v2.0.0", "https://altro.sito/Xelo.exe")) is None


def test_swap_checks_hash(tmp_path):
    exe = tmp_path / "Xelo.exe"
    exe.write_bytes(b"old")
    with pytest.raises(ValueError):
        update.swap(exe, b"new", "0" * 64)
    assert exe.read_bytes() == b"old"
    update.swap(exe, b"new", hashlib.sha256(b"new").hexdigest())
    assert exe.read_bytes() == b"new"
    update.cleanup(exe)
    assert list(tmp_path.iterdir()) == [exe]


def test_words_italian():
    assert lyrics.words("[Ritornello]\nPerché l’amore, è così!\n\n") == [
        ["perche", "l'amore", "e", "cosi"]]


def test_clarify_lifts_quiet_word():
    t = np.arange(SR * 3) / SR
    x = (0.3 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)[:, None]
    x[SR:2 * SR] *= 0.3
    out = lyrics.clarify(x, SR, [(0.1, 0.9), (1.1, 1.9), (2.1, 2.9)])
    assert out.shape == x.shape
    middle = slice(int(1.3 * SR), int(1.7 * SR))
    assert np.abs(out[middle]).max() > np.abs(x[middle]).max() * 1.6
    assert np.abs(out).max() <= 0.981


def test_section_titles_are_not_words():
    assert lyrics.words("Ritornello\n[Strofa 2]\nE corro, corro\nVerse 1:") == [["e", "corro", "corro"]]


def test_split_at_pauses():
    import audio_utils as au
    x = np.full(SR * 50, 0.3, np.float32)
    for second in (12, 25, 37):
        x[second * SR : second * SR + SR // 3] = 0
    parts = au.split_at_pauses(x, SR, 16)
    assert parts[0][0] == 0 and parts[-1][1] == len(x)
    assert all(a[1] == b[0] for a, b in zip(parts, parts[1:]))
    assert all((b - a) <= 16 * SR + SR // 10 for a, b in parts)
    assert [round(b / SR) for _, b in parts[:-1]] == [12, 25, 37]
