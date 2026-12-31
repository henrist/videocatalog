"""One picture for any time on a tape."""

import io
import zipfile
from functools import lru_cache
from pathlib import Path

from PIL import Image

from .models import SegmentInfo, SplitsFile
from .thumbnails import SPRITE_GAP, SPRITE_THUMB_H, SPRITE_THUMB_W


def read_picture(tape_dir: Path, clips_dir: Path, time: float) -> bytes | None:
    pictures = tape_dir / "pictures.zip"
    if pictures.exists():
        return read_zipped(pictures, f"{int(time)}.webp")
    return _from_sprite(tape_dir, clips_dir, time)


def read_zipped(path: Path, name: str) -> bytes | None:
    try:
        with zipfile.ZipFile(path) as z:
            return z.read(name)
    except (FileNotFoundError, KeyError):
        return None


@lru_cache(maxsize=200)
def _segments(path: Path, _changed: int) -> list[SegmentInfo]:
    return SplitsFile.load(path).segments


def _from_sprite(tape_dir: Path, clips_dir: Path, time: float) -> bytes | None:
    """Tapes that are not analyzed yet only have 12 pictures for each clip file."""
    splits_path = tape_dir / "splits.json"
    if not splits_path.exists():
        return None
    segments = _segments(splits_path, splits_path.stat().st_mtime_ns)
    segment = next((s for s in segments if s.start <= time < s.end), segments[-1])
    name = f"{Path(segment.output_file).stem}_sprite.webp"
    for root in (tape_dir, clips_dir):
        path = root / "thumbs" / name
        if path.exists():
            break
    else:
        return None
    n = min(11, max(0, int((time - segment.start) / (segment.end - segment.start) * 12)))
    x, y = n % 4 * (SPRITE_THUMB_W + SPRITE_GAP), n // 4 * (SPRITE_THUMB_H + SPRITE_GAP)
    image = io.BytesIO()
    cell = Image.open(path).crop((x, y, x + SPRITE_THUMB_W, y + SPRITE_THUMB_H))
    cell.convert("RGB").save(image, "WEBP", quality=75)
    return image.getvalue()
