"""Hand-made edits, stored per tape and tied to time on the tape rather than to clip files."""

import json
import os
import threading
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, Field, model_validator

from .models import SplitsFile

EDITS_FILE = "edits.json"
LEGACY_FILE = "user_edits.json"

PartialDate = Annotated[str, Field(pattern=r"^\d{4}(-\d{2}(-\d{2})?)?$")]
HiddenReason = Literal["tv", "noise", "other"]


class Details(BaseModel):
    title: str | None = None
    description: str | None = None
    tags: list[str] = Field(default_factory=list)
    date: PartialDate | None = None
    approx: bool = False
    hidden: HiddenReason | None = None
    favorite: bool = False


class Moment(Details):
    """A stretch of tape with its own details. May cover one clip, many, or part of one."""

    id: str
    start: float = Field(ge=0)
    end: float

    @model_validator(mode="after")
    def _check_range(self) -> "Moment":
        if self.end <= self.start:
            raise ValueError("a moment must end after it starts")
        return self


class Edits(BaseModel):
    version: Literal[2] = 2
    rev: int = 0
    tape: Details = Field(default_factory=Details)
    moments: list[Moment] = Field(default_factory=list)
    cuts_removed: list[float] = Field(default_factory=list)
    cuts_added: list[float] = Field(default_factory=list)


_saving = threading.Lock()


class StaleEditsError(Exception):
    """The edits were changed by someone else since they were loaded."""


def load_edits(tape_dir: Path) -> Edits:
    path = tape_dir / EDITS_FILE
    if path.exists():
        return Edits.model_validate_json(path.read_text())
    legacy = tape_dir / LEGACY_FILE
    splits = tape_dir / "splits.json"
    if legacy.exists() and splits.exists():
        return convert_legacy(json.loads(legacy.read_text()), SplitsFile.load(splits))
    return Edits()


def save_edits(tape_dir: Path, edits: Edits) -> Edits:
    """Save if `edits.rev` is current, keeping every earlier version in history/."""
    with _saving:
        current = load_edits(tape_dir)
        if edits.rev != current.rev:
            raise StaleEditsError
        saved = edits.model_copy(update={"rev": current.rev + 1})
        tape_dir.mkdir(parents=True, exist_ok=True)
        path = tape_dir / EDITS_FILE
        if path.exists():
            history = tape_dir / "history"
            history.mkdir(exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            (history / f"edits-{stamp}-r{current.rev}.json").write_bytes(path.read_bytes())
        tmp = path.with_suffix(".tmp")
        tmp.write_text(saved.model_dump_json(indent=2, exclude_defaults=False))
        os.replace(tmp, path)
        return saved


def keep_legacy(tape_dir: Path) -> None:
    """Convert old edits for good. Call this before the clip files they refer to change."""
    if (tape_dir / LEGACY_FILE).exists() and not (tape_dir / EDITS_FILE).exists():
        edits = load_edits(tape_dir).model_copy(update={"rev": 1})
        tmp = tape_dir / "edits.converted.tmp"
        tmp.write_text(edits.model_dump_json(indent=2))
        # The server may have saved in the meantime, and that is newer.
        if (tape_dir / EDITS_FILE).exists():
            tmp.unlink()
        else:
            os.replace(tmp, tape_dir / EDITS_FILE)


HIDDEN_TAGS: dict[str, HiddenReason] = {"Skjul: TV": "tv", "Skjul: Støy": "noise"}


def convert_legacy(old: dict, splits: SplitsFile) -> Edits:
    """Convert edits that were keyed by clip file name."""

    def details(item: dict, can_have_title: bool = True) -> dict:
        names = [t["name"] for t in item.get("tags") or []]
        text = item.get("description")
        is_title = can_have_title and text is not None and len(text) <= 80 and "\n" not in text
        year = item.get("year")
        hidden = next(
            (HIDDEN_TAGS.get(n, "other") for n in names if n.startswith("Skjul:")),
            None,
        )
        return {
            "title": text if is_title else None,
            "description": None if is_title else text,
            "tags": [n for n in names if not n.startswith("Skjul:")],
            "date": str(year["year"]) if year else None,
            "approx": bool(year) and year["confidence"] != "high",
            "hidden": hidden,
        }

    def time_range(first: str, last: str) -> tuple[float, float] | None:
        hits = [s for s in splits.segments if first <= Path(s.output_file).stem <= last]
        return (hits[0].start, hits[-1].end) if hits else None

    ranges = [
        (g["id"].replace("group_", "g"), g["start_clip"], g["end_clip"], g)
        for g in old.get("groups") or []
    ] + [(f"c{i}", name, name, c) for i, (name, c) in enumerate((old.get("clips") or {}).items())]

    moments = []
    for moment_id, first, last, item in ranges:
        span = time_range(first, last)
        info = details(item)
        if span and any(info.values()):
            moments.append(Moment(id=moment_id, start=span[0], end=span[1], **info))
    return Edits(
        tape=Details(**details(old.get("video") or {}, can_have_title=False)), moments=moments
    )
