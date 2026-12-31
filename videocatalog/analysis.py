"""Read a whole tape once: find its cuts, and save a picture of every second."""

import io
import json
import os
import subprocess
import zipfile
from pathlib import Path
from threading import Thread

import numpy as np
from PIL import Image

from . import cuts
from .utils import get_video_fps

PICTURE_HEIGHT = 288
FLAT = 4  # contrast below this is an empty picture


def _save_pictures(pipe: int, width: int, target: Path) -> None:
    with os.fdopen(pipe, "rb") as f, zipfile.ZipFile(target, "w") as z:
        second = 0
        while data := f.read(width * PICTURE_HEIGHT * 3):
            image = io.BytesIO()
            picture = Image.frombytes("RGB", (width, PICTURE_HEIGHT), data)
            picture.save(image, "WEBP", quality=60)
            z.writestr(f"{second}.webp", image.getvalue())
            second += 1


def _picture_width(path: Path) -> int:
    fields = "stream=width,height,sample_aspect_ratio"
    cmd = ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", fields]
    out = subprocess.run([*cmd, "-of", "json", str(path)], capture_output=True, check=True)
    stream = json.loads(out.stdout)["streams"][0]
    across, down = map(int, stream.get("sample_aspect_ratio", "1:1").split(":"))
    shape = stream["width"] / stream["height"] * ((across / down) if across and down else 1)
    return round(PICTURE_HEIGHT * shape / 2) * 2


def read_tape(path: Path, pictures: Path | None = None) -> tuple[np.ndarray, float]:
    """Every frame at 48x36, and the frame rate. A picture of every second goes to `pictures`."""
    cmd = ["ffmpeg", "-v", "error", "-hwaccel", "auto", "-i", str(path)]
    small = f"scale={cuts.WIDTH}:{cuts.HEIGHT}:flags=area,format=rgb24"
    cmd += ["-map", "0:v:0", "-vf", small, "-fps_mode", "passthrough", "-f", "rawvideo", "pipe:1"]
    saver, write_end = None, None
    if pictures:
        width = _picture_width(path)
        read_end, write_end = os.pipe()
        view = f"fps=1,scale={width}:{PICTURE_HEIGHT}:flags=area,format=rgb24"
        cmd += ["-map", "0:v:0", "-vf", view, "-f", "rawvideo", f"pipe:{write_end}"]
        saver = Thread(target=_save_pictures, args=(read_end, width, pictures))
        saver.start()
    extra = [write_end] if write_end else []
    nothing = subprocess.DEVNULL
    process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stdin=nothing, pass_fds=extra)
    if write_end:
        os.close(write_end)
    assert process.stdout
    shape = (cuts.HEIGHT, cuts.WIDTH, 3)
    parts = []
    while data := process.stdout.read(int(np.prod(shape)) * 1000):
        parts.append(np.frombuffer(data, np.uint8).reshape(-1, *shape))
    if saver:
        saver.join()
    if process.wait():
        raise RuntimeError(f"ffmpeg could not read {path}")
    return np.concatenate(parts), get_video_fps(path)


def blank_stretches(frames: np.ndarray, fps: float) -> list[tuple[float, float]]:
    """Where the picture is one flat color for at least a second."""
    chunks = (np.asarray(frames[i : i + 5000]) for i in range(0, len(frames), 5000))
    contrast = np.concatenate([chunk.mean(3).std((1, 2)) for chunk in chunks])
    flat = np.concatenate([[False], contrast < FLAT, [False]])
    edges = np.flatnonzero(flat[1:] != flat[:-1]).reshape(-1, 2) / fps
    return [(round(float(a), 3), round(float(b), 3)) for a, b in edges if b - a >= 1]


def analyze(path: Path, target: Path) -> int:
    """Write cuts.json and pictures.zip for a tape. Returns the number of cuts."""
    target.mkdir(exist_ok=True)
    pictures = target / "pictures.tmp"
    frames, fps = read_tape(path, pictures)
    found = cuts.find_cuts(frames, fps)
    result = {
        "duration": round(len(frames) / fps, 3),
        "cuts": found,
        "blank": blank_stretches(frames, fps),
    }
    tmp = target / "cuts.tmp"
    tmp.write_text(json.dumps(result))
    pictures.replace(target / "pictures.zip")
    tmp.replace(target / "cuts.json")
    return len(found)
