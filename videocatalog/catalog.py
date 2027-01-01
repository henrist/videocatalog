"""Read a data directory into the library that the app browses."""

import json
from pathlib import Path

import numpy as np
from pydantic import BaseModel, Field

from .clipfiles import CLIPS_DIR, clip_name
from .edits import Edits, load_edits
from .models import SplitsFile
from .spoken import spoken_dates
from .stamps import believable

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
    poster: float | None = None  # the time of its best picture
    lovely: float | None = None  # how good that picture is


class KnownDate(BaseModel):
    """A date seen in the picture or said while filming, and where on the tape."""

    time: float
    date: str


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
    dates: list[KnownDate] = Field(default_factory=list)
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
        cuts = [c for c in cuts if first < c < last]
        # Keep the old time for the same cut, so the clip still matches its file.
        match: dict[float, float] = {}
        for o in old:
            c = min(cuts, key=lambda c: abs(c - o), default=None)
            if c is not None and abs(c - o) <= SAME_CUT_SECS:
                match[c] = min(match.get(c, o), o, key=lambda t: abs(t - c))
        cuts = [match.get(c, c) for c in cuts]
    kept = set(cuts)
    for r in edits.cuts_removed:
        closest = min(kept, key=lambda c: abs(c - r), default=None)
        if closest is not None and abs(closest - r) <= SAME_CUT_SECS:
            kept.remove(closest)
    # Times set by hand are exact, and a cut found close to one is the same cut.
    hidden = [(m.start, m.end) for m in edits.moments if m.hidden]
    exact = set(edits.cuts_added)
    for t in (t for edges in hidden for t in edges):
        between_hidden = any(a < t <= b for a, b in hidden) and any(a <= t < b for a, b in hidden)
        if first < t < last and not between_hidden:
            exact.add(t)
    kept = exact | {c for c in kept if not any(abs(c - t) <= SAME_CUT_SECS for t in exact)}
    bounds = [first, *sorted(t for t in kept if first < t < last), last]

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


def choose_posters(clips: list[Clip], tape_dir: Path) -> None:
    """Pick the picture that shows people best, in tapes that `videocatalog look` has seen."""
    path = tape_dir / "looks.npz"
    if not path.exists():
        return
    with np.load(path) as looks:
        times, lovely = looks["times"], looks["lovely"]
    for clip in clips:
        first, last = np.searchsorted(times, (clip.start, clip.end))
        if first < last:
            best = first + int(lovely[first:last].argmax())
            clip.poster, clip.lovely = float(times[best]), round(float(lovely[best]), 3)


def known_years(info: TapeInfo, edits: Edits) -> set[int]:
    dates = [d for d in (info.date_from, info.date_to, edits.tape.date) if d]
    years = [int(d[:4]) for d in dates]
    return set(range(min(years), max(years) + 1)) if years else set()


def merge_dates(seen: list[dict], said: list[dict]) -> list[dict]:
    """What is seen is read more surely, so what is said must fit in between."""

    def fits(d: dict) -> bool:
        before = next((s["date"] for s in reversed(seen) if s["time"] <= d["time"]), "0")
        after = next((s["date"] for s in seen if s["time"] > d["time"]), "9999")
        # After a jump back to a copy of an older tape, anything fits.
        return before > after or before <= d["date"] <= after

    return sorted([*seen, *(d for d in said if fits(d))], key=lambda d: d["time"])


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
    made = {p.name for p in (tape_dir / CLIPS_DIR).glob("*.mp4")}
    for clip in clips:
        name = clip_name(tape_dir.name, clip.start, clip.end)
        clip.file = clip.file or (name if name in made else None)
    choose_posters(clips, tape_dir)
    transcript = _load_json(tape_dir / "transcript.json", None)
    lines = transcript["segments"] if transcript else []
    if analysis:
        mark_blank(clips, analysis["blank"], lines)
    years = known_years(info, edits)
    stamps = believable(_load_json(tape_dir / "stamps.json", []), years)
    years |= {int(s["date"][:4]) for s in stamps}
    dates = merge_dates(stamps, spoken_dates(lines, years))
    return Tape(
        id=tape_dir.name,
        info=info,
        duration=duration,
        split=bool(splits or cuts),
        pictures=(tape_dir / "pictures.zip").exists(),
        transcript=transcript is not None,
        clips=clips,
        recordings=recordings,
        dates=[KnownDate(**d) for d in dates],
        edits=edits,
    )


def load_library(data_dir: Path) -> list[Tape]:
    tapes = (load_tape(d) for d in sorted(data_dir.iterdir()) if d.is_dir())
    return [t for t in tapes if t]
