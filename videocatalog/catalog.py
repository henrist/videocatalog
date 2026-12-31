"""Read a data directory into the library that the app browses."""

import json
from pathlib import Path

from pydantic import BaseModel, Field

from .edits import Edits, load_edits
from .models import SplitsFile

SAME_CUT_SECS = 0.5
MIN_CLIP_SECS = 0.04


class TapeInfo(BaseModel):
    """What is known about a tape before anyone has watched it (info.json)."""

    label: str | None = None
    format: str | None = None
    date_from: str | None = None
    date_to: str | None = None
    duration: float | None = None


class Recording(BaseModel):
    """A stretch filmed in one go, dated by the camera's own clock (clock.json)."""

    start: float
    end: float
    filmed: str


class Clip(BaseModel):
    start: float
    end: float
    file: str | None = None  # a ready-made file covering exactly this clip
    blank: bool = False  # nothing to see, and nobody speaking


class Tape(BaseModel):
    id: str
    info: TapeInfo
    duration: float
    split: bool
    video: bool = False
    pictures: bool = False  # one for every second, see analysis.py
    transcript: bool = False
    clips: list[Clip]
    recordings: list[Recording] = Field(default_factory=list)
    edits: Edits


def _load_json(path: Path, default):
    return json.loads(path.read_text()) if path.exists() else default


def merge_cuts(found: list[float], recordings: list[Recording]) -> list[float]:
    """The camera's clock is exact, so cuts found by eye only add to it."""
    exact = [r.start for r in recordings]
    return sorted(exact + [t for t in found if not any(abs(t - e) <= SAME_CUT_SECS for e in exact)])


def build_clips(
    splits: SplitsFile | None, cuts: list[float] | None, duration: float, edits: Edits
) -> list[Clip]:
    """Cut the tape, and give each clip the ready-made file that fits it.

    `cuts` replaces the cuts the files were made from. Corrections made by hand go on top.
    """
    segments = [s for s in splits.segments if s.end - s.start >= MIN_CLIP_SECS] if splits else []
    first = segments[0].start if segments else 0.0
    last = segments[-1].end if segments else duration
    old = [s.start for s in segments[1:]]
    if cuts is None:
        cuts = old
    else:
        # Keep the old time for the same cut, so the clip still matches its file.
        near = {c: min(old, key=lambda t: abs(t - c), default=c) for c in cuts}
        cuts = [near[c] if abs(near[c] - c) <= SAME_CUT_SECS else c for c in cuts]
    kept = {c for c in cuts if not any(abs(c - r) <= SAME_CUT_SECS for r in edits.cuts_removed)}
    bounds = [first, *sorted(t for t in kept | set(edits.cuts_added) if first < t < last), last]

    # Two segments starting in the same second share a file name, and the later one won.
    owner = {s.output_file: s.index for s in segments}
    by_start = {s.start: s for s in segments if owner[s.output_file] == s.index}

    def file_for(start: float, end: float) -> str | None:
        s = by_start.get(start)
        return s.output_file if s and s.end == end else None

    pairs = zip(bounds, bounds[1:], strict=False)
    return [Clip(start=a, end=b, file=file_for(a, b)) for a, b in pairs]


def mark_blank(clips: list[Clip], blank: list[tuple[float, float]], lines: list[dict]) -> None:
    for clip in clips:
        covered = sum(max(0, min(b, clip.end) - max(a, clip.start)) for a, b in blank)
        if covered >= 0.9 * (clip.end - clip.start):
            clip.blank = not any(clip.start <= line["start"] < clip.end for line in lines)


def load_tape(tape_dir: Path) -> Tape | None:
    splits_path = tape_dir / "splits.json"
    splits = SplitsFile.load(splits_path) if splits_path.exists() else None
    info = TapeInfo(**_load_json(tape_dir / "info.json", {}))
    recordings = [Recording(**r) for r in _load_json(tape_dir / "clock.json", [])]
    analysis = _load_json(tape_dir / "cuts.json", None)
    duration = splits.duration if splits else analysis["duration"] if analysis else info.duration
    if not duration:
        return None
    edits = load_edits(tape_dir)
    cuts = None
    if analysis or (recordings and not splits):
        found = [c["time"] for c in analysis["cuts"]] if analysis else []
        cuts = merge_cuts(found, recordings)
    clips = build_clips(splits, cuts, duration, edits)
    transcript = _load_json(tape_dir / "transcript.json", None)
    if analysis:
        mark_blank(clips, analysis["blank"], transcript["segments"] if transcript else [])
    return Tape(
        id=tape_dir.name,
        info=info,
        duration=duration,
        split=bool(splits or cuts),
        pictures=(tape_dir / "pictures.zip").exists(),
        transcript=transcript is not None,
        clips=clips,
        recordings=recordings,
        edits=edits,
    )


def load_library(data_dir: Path) -> list[Tape]:
    tapes = (load_tape(d) for d in sorted(data_dir.iterdir()) if d.is_dir())
    return [t for t in tapes if t]
