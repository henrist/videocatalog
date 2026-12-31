"""One MP4 for any stretch of a tape. Made once, and used by the app and for sending to others."""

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


def make_clip(video: Path, tape_dir: Path, start: float, end: float) -> Path:
    """The file for a stretch of tape, in the clips directory of the tape."""
    target = tape_dir / CLIPS_DIR / clip_name(tape_dir.name, start, end)
    if target.exists():
        return target
    target.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=tape_dir) as tmp:
        out = Path(tmp) / "clip.mp4"
        cmd = ["ffmpeg", "-v", "error", "-ss", str(start), "-i", str(video), "-t", str(end - start)]
        cmd += ["-c:v", "libx264", "-preset", "fast", "-crf", "21", "-pix_fmt", "yuv420p"]
        cmd += ["-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)]
        subprocess.run(cmd, check=True, stdin=subprocess.DEVNULL)
        out.replace(target)
    return target
