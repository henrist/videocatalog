import subprocess
import zipfile

import numpy as np
import pytest

from videocatalog.analysis import analyze
from videocatalog.cuts import find_cuts, pick


def scene(rng, length):
    """A blurry picture with something moving through it."""
    base = np.kron(rng.integers(30, 220, (6, 8, 3)), np.ones((6, 6, 1)))
    frames = np.repeat(base[None], length, 0) + rng.normal(0, 2, (length, 36, 48, 3))
    for i, frame in enumerate(frames):
        frame[10:20, i % 40 : i % 40 + 8] = 120
    return frames.clip(0, 255).astype(np.uint8)


def test_finds_the_frame_where_the_scene_changes():
    rng = np.random.default_rng(1)
    frames = np.concatenate([scene(rng, n) for n in (100, 150, 80)])
    assert [c["time"] for c in find_cuts(frames, 25)] == [4.0, 10.0]


def test_no_cuts_in_one_scene():
    assert find_cuts(scene(np.random.default_rng(2), 200), 25) == []


def test_picks_the_best_of_cuts_close_together():
    at = np.array([100, 105, 200])
    assert pick(at, np.array([0.6, 0.9, 0.7])) == [1, 2]


def test_analyzes_a_file(tmp_path):
    video = tmp_path / "tape.mp4"
    parts = "color=red:s=320x240:r=25:d=4[a];color=blue:s=320x240:r=25:d=11[b];[a][b]concat"
    cmd = ["ffmpeg", "-v", "error", "-filter_complex", parts, "-pix_fmt", "yuv420p", str(video)]
    if subprocess.run(cmd).returncode:
        pytest.skip("needs ffmpeg")
    assert analyze(video, tmp_path / "out") == 1
    with zipfile.ZipFile(tmp_path / "out" / "pictures.zip") as z:
        assert z.namelist() == [f"{i}.webp" for i in range(15)]
