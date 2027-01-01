"""Read dates that the camera wrote into the picture, with the text reader built into macOS."""

import json
import re
import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from zipfile import ZipFile

EVERY_SECS = 3
STAMP = re.compile(r"(\d{1,2})[., ]+(\d{1,2})[., ]+((?:19|20)?\d\d)")
# Small pictures are only good enough to tell where there may be a date.
MAYBE = re.compile(r"\d[., ]+(\d\d|(19|20)\d\d)$")
SAME_LINE = 0.03
CLOCK_ERROR_YEARS = 3


def parse_stamp(text: str) -> date | None:
    match = STAMP.fullmatch(text.strip())
    if not match:
        return None
    day, month, year = map(int, match.groups())
    if year < 100:
        year += 1900 if year >= 70 else 2000
    # A camera where nobody has set the clock starts at 1 January.
    if (day, month) == (1, 1):
        return None
    try:
        return date(year, month, day)
    except ValueError:
        return None


def read_lines(image: bytes) -> list[str]:
    """Lines of text in a picture. Parts next to each other are one line."""
    import Vision

    request = Vision.VNRecognizeTextRequest.alloc().init()  # ty: ignore[missing-attribute]
    request.setUsesLanguageCorrection_(False)
    handler = Vision.VNImageRequestHandler.alloc()  # ty: ignore[missing-attribute]
    handler = handler.initWithData_options_(image, None)
    done, error = handler.performRequests_error_([request], None)
    if not done:
        raise RuntimeError(f"Could not read text: {error}")
    lines: list[tuple[float, list[tuple[float, str]]]] = []
    for found in request.results() or []:
        corner = found.boundingBox().origin
        part = (corner.x, found.topCandidates_(1)[0].string())
        line = next((parts for y, parts in lines if abs(y - corner.y) < SAME_LINE), None)
        if line is None:
            lines.append((corner.y, [part]))
        else:
            line.append(part)
    return [" ".join(text for _, text in sorted(parts)) for _, parts in lines]


def _frame(video: Path, time: float) -> bytes:
    cmd = ["ffmpeg", "-v", "error", "-ss", str(time), "-i", str(video), "-frames:v", "1"]
    cmd += ["-vf", "scale=768:576", "-f", "image2pipe", "-c:v", "png", "-"]
    return subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, check=True).stdout


def without_misread(found: list[tuple[int, date]]) -> list[tuple[int, date]]:
    """Leave out dates seen only once, or in the middle of one seen more often that looks alike."""
    sure: list[tuple[int, date]] = []
    spans: list[tuple[int, int, date]] = []
    for day, count in Counter(d for _, d in found).most_common():
        like = [(a, b) for a, b, other in spans if _look_alike(day, other)]
        times = [t for t, d in found if d == day and not any(a < t < b for a, b in like)]
        if count > 1 and times:
            sure += [(t, day) for t in times]
            spans.append((times[0], times[-1], day))
    return sorted(sure)


def _look_alike(a: date, b: date) -> bool:
    return [a.day == b.day, a.month == b.month, a.year == b.year].count(False) == 1


def find_stamps(video: Path, tape_dir: Path) -> int:
    def stamp_at(time: int) -> date | None:
        small = pictures.read(f"{time}.webp")
        if not any(MAYBE.search(line) for line in read_lines(small)):
            return None
        frame = _frame(video, time)
        dates = (parse_stamp(line) for line in read_lines(frame)) if frame else ()
        return next((d for d in dates if d), None)

    with ZipFile(tape_dir / "pictures.zip") as pictures, ThreadPoolExecutor(6) as pool:
        times = range(0, len(pictures.namelist()), EVERY_SECS)
        found = [(t, d) for t, d in zip(times, pool.map(stamp_at, times), strict=True) if d]
    stamps = [{"time": t, "date": d.isoformat()} for t, d in without_misread(found)]
    tmp = tape_dir / "stamps.tmp"
    tmp.write_text(json.dumps(stamps))
    tmp.replace(tape_dir / "stamps.json")
    return len(stamps)


def believable(stamps: list[dict], known: set[int]) -> list[dict]:
    """Leave out dates from a clock that was wrong, if the years of the tape are known."""
    if not known:
        return stamps
    first, last = min(known) - CLOCK_ERROR_YEARS, max(known) + CLOCK_ERROR_YEARS
    return [s for s in stamps if first <= int(s["date"][:4]) <= last]
