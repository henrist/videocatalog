"""Search in what is said on the tapes."""

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from .said import SAID_FILE, TRANSCRIPT_FILE, Question, load_lines, questions

MAX_HITS = 300


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text).casefold()
    return re.sub(r"[^\w]+", " ", text).strip()


@dataclass
class TranscriptIndex:
    data_dir: Path
    _cache: dict[str, tuple[list[int], list[dict], list[str]]] = field(default_factory=dict)

    def _load(self, tape_id: str) -> tuple[list[int], list[dict], list[str]] | None:
        tape_dir = self.data_dir / tape_id
        files = [tape_dir / TRANSCRIPT_FILE, tape_dir / SAID_FILE]
        stamp = [f.stat().st_mtime_ns if f.exists() else 0 for f in files]
        if not any(stamp):
            return None
        cached = self._cache.get(tape_id)
        if not cached or cached[0] != stamp:
            lines = load_lines(tape_dir)
            cached = (stamp, lines, [normalize(line["text"]) for line in lines])
            self._cache[tape_id] = cached
        return cached

    def lines(self, tape_id: str) -> list[dict]:
        loaded = self._load(tape_id)
        return loaded[1] if loaded else []

    def questions(self) -> list[Question]:
        tapes = sorted(path.parent.name for path in self.data_dir.glob(f"*/{TRANSCRIPT_FILE}"))
        return [question for tape in tapes for question in questions(tape, self.lines(tape))]

    def search(self, query: str) -> list[dict]:
        """Lines containing every word, or the start of it. Whole phrases come first."""
        phrase = normalize(query)
        words = phrase.split()
        if not words:
            return []
        hits = []
        for tape_dir in sorted(p for p in self.data_dir.iterdir() if p.is_dir()):
            loaded = self._load(tape_dir.name)
            if not loaded:
                continue
            for line, text in zip(loaded[1], loaded[2], strict=True):
                padded = f" {text}"
                if all(f" {w}" in padded for w in words):
                    hits.append({"tape": tape_dir.name, "phrase": phrase in text, **line})
        hits.sort(key=lambda h: not h["phrase"])
        return hits[:MAX_HITS]
