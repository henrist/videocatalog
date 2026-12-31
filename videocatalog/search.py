"""Search in what is said on the tapes."""

import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

MAX_HITS = 300


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text).casefold()
    return re.sub(r"[^\w]+", " ", text).strip()


@dataclass
class TranscriptIndex:
    data_dir: Path
    _cache: dict[str, tuple[int, list[dict], list[str]]] = field(default_factory=dict)

    def _load(self, tape_id: str) -> tuple[int, list[dict], list[str]] | None:
        path = self.data_dir / tape_id / "transcript.json"
        if not path.exists():
            return None
        stamp = path.stat().st_mtime_ns
        cached = self._cache.get(tape_id)
        if not cached or cached[0] != stamp:
            lines = json.loads(path.read_text())["segments"]
            cached = (stamp, lines, [normalize(line["text"]) for line in lines])
            self._cache[tape_id] = cached
        return cached

    def lines(self, tape_id: str) -> list[dict]:
        loaded = self._load(tape_id)
        return loaded[1] if loaded else []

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
