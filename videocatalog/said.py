"""What is said on a tape: what the speech model wrote, with corrections made by hand on top.

A correction is a whole line, kept apart from the transcript. It takes the place of the line it was
made from, or of what a newer transcript has at that time.
"""

import json
import os
import threading
from pathlib import Path
from typing import Self

from pydantic import BaseModel, Field, TypeAdapter, model_validator

TRANSCRIPT_FILE = "transcript.json"
SAID_FILE = "said.json"


class Said(BaseModel):
    """The whole line that is really said instead of the line `heard`.

    An answer to a question has the number of the word it asked about in `ask`. Without text,
    someone listened but cannot tell.
    """

    start: float = Field(ge=0, allow_inf_nan=False)
    end: float = Field(allow_inf_nan=False)
    heard: str
    text: str | None = Field(default=None, max_length=2000)
    ask: int | None = None

    @model_validator(mode="after")
    def _check_range(self) -> Self:
        if self.end < self.start:
            raise ValueError("must not end before it starts")
        return self


_SAID = TypeAdapter(list[Said])
_saving = threading.Lock()


def load_said(tape_dir: Path) -> list[Said]:
    path = tape_dir / SAID_FILE
    return _SAID.validate_json(path.read_bytes()) if path.exists() else []


def _save(tape_dir: Path, said: list[Said]) -> None:
    tmp = tape_dir / "said.tmp"
    tmp.write_bytes(_SAID.dump_json(said, indent=1))
    os.replace(tmp, tape_dir / SAID_FILE)


class LineChangedError(Exception):
    """The line does not look like that any more."""


def add_said(tape_dir: Path, said: Said) -> None:
    """Later ones win, and the earlier ones stay in the file."""
    with _saving:
        before = load_said(tape_dir)
        if before[-1:] == [said]:  # sent again because the answer got lost
            return
        now = load_lines(tape_dir)
        if not any(line["start"] == said.start and line["text"] == said.heard for line in now):
            raise LineChangedError
        _save(tape_dir, [*before, said])


def undo_said(tape_dir: Path, said: Said) -> None:
    with _saving:
        left = load_said(tape_dir)
        if said in left:
            del left[len(left) - 1 - left[::-1].index(said)]
            _save(tape_dir, left)


def word_times(line: dict) -> list[float]:
    """When each word starts, guessed from its place in the line if that is not known."""
    count = len(line["text"].split())
    length = line["end"] - line["start"]
    return line.get("words") or [line["start"] + length * i / count for i in range(count)]


def _doubts(line: dict, places: dict[int, int]) -> dict:
    """What is unsure about the words that are left, given where they are now."""
    unsure = [places[i] for i in line.get("unsure", []) if i in places]
    ask = []
    for question in line.get("ask", []):
        first, count = question["at"], question["count"]
        now = [places[i] for i in range(first, first + count) if i in places]
        if len(now) == count and now[-1] - now[0] == count - 1:
            ask.append({**question, "at": now[0]})
    return {"unsure": unsure, "ask": ask}


def _rewrite(line: dict, said: Said) -> dict:
    """The line with its new text. Words at either end that are the same keep their times."""
    new, old, times = (said.text or "").split(), line["text"].split(), word_times(line)
    asked = [q for q in line.get("ask", []) if q["at"] == said.ask and line["text"] == said.heard]
    if asked:
        head = asked[0]["at"]
        tail = len(old) - head - asked[0]["count"]
    else:
        most = min(len(new), len(old))
        head = next((i for i in range(most) if new[i] != old[i]), most)
        tail = next((i for i in range(most - head) if new[-1 - i] != old[-1 - i]), most - head)
    until = len(old) - tail
    start = times[head] if head < len(old) else line["end" if old else "start"]
    step = ((times[until] if tail else line["end"]) - start) / max(1, len(new) - head - tail)
    between = [round(start + i * step, 2) for i in range(len(new) - head - tail)]
    before = {i: i for i in range(head)}
    after = {i: i + len(new) - len(old) for i in range(until, len(old))}
    return {
        "start": said.start,
        "end": line["end"],
        "text": " ".join(new),
        "words": times[:head] + between + times[until:],
        # Someone who corrects a line by hand has read all of it.
        **_doubts(line, before | after if asked else {}),
        "corrected": True,
    }


def _without(line: dict, start: float, end: float) -> list[dict]:
    """What is left of a line before and after a stretch of time."""
    words = list(zip(line["text"].split(), word_times(line), strict=True))
    before = [i for i, (_, time) in enumerate(words) if time < start]
    after = [i for i, (_, time) in enumerate(words) if time >= end and time > start]
    if len(before) + len(after) == len(words):
        return [line]
    return [
        {
            **line,
            "start": words[part[0]][1],
            "end": stop,
            "text": " ".join(words[i][0] for i in part),
            "words": [words[i][1] for i in part],
            **_doubts(line, {i: n for n, i in enumerate(part)}),
        }
        for part, stop in ((before, start), (after, max(line["end"], end)))
        if part
    ]


def correct(lines: list[dict], said: Said) -> list[dict]:
    """Put a corrected line in place of the one it was made from."""
    at = [i for i, line in enumerate(lines) if line["start"] == said.start]
    same = [i for i in at if lines[i]["text"] == said.heard]
    if said.text is None:
        if not same:
            return lines
        ask = [q for q in lines[same[0]].get("ask", []) if q["at"] != said.ask]
        fixed = {**lines[same[0]], "ask": ask}
        return [*lines[: same[0]], fixed, *lines[same[0] + 1 :]]

    if same:
        fixed = _rewrite(lines[same[0]], said)
        return [*lines[: same[0]], *([fixed] if fixed["text"] else []), *lines[same[0] + 1 :]]

    # The tape has a newer transcript. Lines corrected by hand are left alone.
    out = []
    for line in lines:
        out += [line] if line.get("corrected") else _without(line, said.start, said.end)
    if said.text.split():
        out.append(_rewrite({"start": said.start, "end": said.end, "text": ""}, said))
    return sorted(out, key=lambda line: line["start"])


def load_lines(tape_dir: Path) -> list[dict]:
    path = tape_dir / TRANSCRIPT_FILE
    lines = json.loads(path.read_text())["segments"] if path.exists() else []
    for said in load_said(tape_dir):
        lines = correct(lines, said)
    return lines


class Question(BaseModel):
    """Words that are worth listening to, and what they may be."""

    tape: str
    line: dict
    at: int
    """Which word in the line is the first of them."""
    count: int
    start: float
    end: float
    options: list[str]


def questions(tape: str, lines: list[dict]) -> list[Question]:
    return [
        Question(tape=tape, line=line, start=word_times(line)[ask["at"]], **ask)
        for line in lines
        for ask in line.get("ask", [])
    ]
