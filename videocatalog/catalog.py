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
    sprite: str | None = None
    sprite_start: float = 0
    sprite_end: float = 0


class Tape(BaseModel):
    id: str
    info: TapeInfo
    duration: float
    split: bool
    video: bool = False
    transcript: bool = False
    clips: list[Clip]
    recordings: list[Recording] = Field(default_factory=list)
    edits: Edits


def _load_json(path: Path, default):
    return json.loads(path.read_text()) if path.exists() else default


def build_clips(splits: SplitsFile, edits: Edits) -> list[Clip]:
    """Apply hand-made cut corrections to the detected cuts."""
    segments = [s for s in splits.segments if s.end - s.start >= MIN_CLIP_SECS]
    if not segments:
        return []

    def removed(t: float) -> bool:
        return any(abs(t - r) <= SAME_CUT_SECS for r in edits.cuts_removed)

    first, last = segments[0].start, segments[-1].end
    detected = {s.start for s in segments if s.start == first or not removed(s.start)}
    added = {t for t in edits.cuts_added if first < t < last}
    bounds = [*sorted(detected | added), last]

    # Two segments starting in the same second share a file name, and the later one won.
    owner = {s.output_file: s.index for s in splits.segments}
    by_start = {s.start: s for s in segments}

    clips = []
    i = 0
    for start, end in zip(bounds, bounds[1:], strict=False):
        while i + 1 < len(segments) and segments[i].end <= start:
            i += 1
        overlapping = []
        for s in segments[i:]:
            if s.start >= end:
                break
            if owner[s.output_file] == s.index:
                overlapping.append(s)
        clip = Clip(start=start, end=end)
        exact = by_start.get(start)
        if exact and exact.end == end and owner[exact.output_file] == exact.index:
            clip.file = exact.output_file
        if overlapping:
            best = max(overlapping, key=lambda s: min(s.end, end) - max(s.start, start))
            clip.sprite = f"{Path(best.output_file).stem}_sprite.webp"
            clip.sprite_start, clip.sprite_end = best.start, best.end
        clips.append(clip)
    return clips


def load_tape(tape_dir: Path) -> Tape | None:
    splits_path = tape_dir / "splits.json"
    splits = SplitsFile.load(splits_path) if splits_path.exists() else None
    info = TapeInfo(**_load_json(tape_dir / "info.json", {}))
    duration = splits.duration if splits else info.duration
    if not duration:
        return None
    edits = load_edits(tape_dir)
    if splits:
        clips = build_clips(splits, edits)
    else:
        bounds = [0.0, *sorted(t for t in edits.cuts_added if 0 < t < duration), duration]
        clips = [Clip(start=a, end=b) for a, b in zip(bounds, bounds[1:], strict=False)]
    return Tape(
        id=tape_dir.name,
        info=info,
        duration=duration,
        split=splits is not None,
        transcript=(tape_dir / "transcript.json").exists(),
        clips=clips,
        recordings=_load_json(tape_dir / "clock.json", []),
        edits=edits,
    )


def load_library(data_dir: Path) -> list[Tape]:
    tapes = (load_tape(d) for d in sorted(data_dir.iterdir()) if d.is_dir())
    return [t for t in tapes if t]
