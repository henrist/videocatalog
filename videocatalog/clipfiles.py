"""One MP4 for any stretch of a tape. Made once, and used by the app and for sending to others."""

import hashlib
import subprocess
import tempfile
from pathlib import Path

CLIPS_DIR = "clips"


def _stamp(seconds: float) -> str:
    hundredths = round(seconds * 100)
    minutes, rest = divmod(hundredths, 6000)
    return f"{minutes // 60:02d}h{minutes % 60:02d}m{rest // 100:02d}.{rest % 100:02d}s"


def clip_name(tape: str, start: float, end: float) -> str:
    return f"{tape}_{_stamp(start)}-{_stamp(end)}.mp4"


def has_sound(video: Path) -> bool:
    cmd = ["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index"]
    found = subprocess.run([*cmd, "-of", "csv", str(video)], capture_output=True, check=True)
    return bool(found.stdout.strip())


def cut(video: Path, out: Path, parts: list[tuple[float, float]]) -> None:
    cmd = ["ffmpeg", "-v", "error", "-y"]
    for start, end in parts:
        cmd += ["-ss", str(start), "-t", str(end - start), "-i", str(video)]
    if len(parts) > 1:
        sound = has_sound(video)
        streams = "".join(f"[{i}:v:0]" + (f"[{i}:a:0]" if sound else "") for i in range(len(parts)))
        cmd += ["-filter_complex", f"{streams}concat=n={len(parts)}:v=1:a={int(sound)}"]
    cmd += ["-c:v", "libx264", "-preset", "fast", "-crf", "21", "-pix_fmt", "yuv420p"]
    cmd += ["-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True, stdin=subprocess.DEVNULL)


def make_clip(video: Path, tape_dir: Path, parts: list[tuple[float, float]]) -> Path:
    """The file for one or more stretches of a tape, in the clips directory of the tape."""
    name = clip_name(tape_dir.name, parts[0][0], parts[-1][1])
    if len(parts) > 1:
        digest = hashlib.sha256(repr(parts).encode()).hexdigest()[:8]
        name = name.replace(".mp4", f"_{digest}.mp4")
    target = tape_dir / CLIPS_DIR / name
    if target.exists():
        return target
    target.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=tape_dir) as tmp:
        out = Path(tmp) / "clip.mp4"
        cut(video, out, parts)
        out.replace(target)
    return target
