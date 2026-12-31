"""Find recordings on DV tapes from the camera's own clock, which DV stores in every frame.

Uses only the standard library, so it can be run next to the files on a server:
    python3 dvclock.py tape.avi clock.json
"""

import json
import os
import struct
import sys
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import BinaryIO

FPS = 25
STEP = 10  # frames between samples, before looking for the exact frame
SEQUENCES = 12  # parts a PAL frame is stored in, each repeating the clock
FRAME_BYTES = SEQUENCES * 12000
PAUSE_SECS = 1.5  # the clock only shows whole seconds


def frame_offsets(f: BinaryIO) -> Iterator[int]:
    """Where each DV frame starts in an AVI file, including files over 2 GB."""
    size = os.fstat(f.fileno()).st_size

    def walk(pos: int, end: int) -> Iterator[int]:
        while pos + 8 <= end:
            f.seek(pos)
            head = f.read(12)
            if len(head) < 12:
                return
            tag, length = head[:4], struct.unpack("<I", head[4:8])[0]
            if tag == b"RIFF" or (tag == b"LIST" and head[8:12] in (b"movi", b"rec ")):
                yield from walk(pos + 12, min(pos + 8 + length, end))
            elif tag[2:4] in (b"dc", b"db", b"__") and length == FRAME_BYTES:
                yield pos + 8
            pos += 8 + length + (length & 1)

    yield from walk(0, size)


def _bcd(byte: int, mask: int) -> int:
    byte &= mask
    return (byte >> 4) * 10 + (byte & 15)


def parse_clock(sequence: bytes) -> datetime | None:
    """Read date and time from the first six blocks of a sequence."""
    date = time = None
    for block in range(3, 6):
        for pack in range(15):
            p = sequence[block * 80 + 3 + pack * 5 : block * 80 + 8 + pack * 5]
            if len(p) < 5:
                return None
            if p[0] == 0x62 and p[2] != 0xFF:
                year = _bcd(p[4], 0xFF)
                date = (year + (2000 if year < 75 else 1900), _bcd(p[3], 0x1F), _bcd(p[2], 0x3F))
            if p[0] == 0x63 and p[4] != 0xFF:
                time = (_bcd(p[4], 0x3F), _bcd(p[3], 0x7F), _bcd(p[2], 0x7F))
    if not date or not time:
        return None
    try:
        return datetime(*date, *time)
    except ValueError:
        return None


def find_recordings(length: int, clock_at) -> list[dict]:
    """Split `length` frames where the clock stops following the tape.

    `clock_at(frame)` gives the time of a frame, or None if it cannot be read.
    """

    def jumped(a: tuple[int, datetime], b: tuple[int, datetime]) -> bool:
        return abs((b[1] - a[1]).total_seconds() - (b[0] - a[0]) / FPS) > PAUSE_SECS

    recordings: list[dict] = []
    last: tuple[int, datetime] | None = None
    for frame in range(0, length, STEP):
        now = clock_at(frame)
        if not now:
            continue
        here = (frame, now)
        if last is None or jumped(last, here):
            start = frame
            if last:
                # The first frame that belongs with the new clock is where recording started.
                for f in range(last[0] + 1, frame):
                    c = clock_at(f)
                    if c and not jumped((f, c), here):
                        start = f
                        break
            recordings.append({"start": start / FPS, "filmed": now})
        last = here
    # A misread clock looks like a recording that comes and goes at once.
    ends = [r["start"] for r in recordings[1:]] + [length / FPS]
    kept: list[dict] = []
    for r, end in zip(recordings, ends, strict=True):
        if end - r["start"] <= 2 * STEP / FPS and len(recordings) > 1:
            continue
        if kept:
            previous = kept[-1]
            expected = previous["filmed"] + timedelta(seconds=r["start"] - previous["start"])
            if abs((r["filmed"] - expected).total_seconds()) <= PAUSE_SECS:
                continue
        kept.append(r)
    for r, end in zip(kept, [r["start"] for r in kept[1:]] + [length / FPS], strict=True):
        r["end"] = end
        r["filmed"] = r["filmed"].isoformat()
    return kept


def read_recordings(path: Path) -> list[dict]:
    with path.open("rb") as f:
        offsets = list(frame_offsets(f))
    if not offsets:
        return []
    with path.open("rb", buffering=0) as f:

        def clock_at(frame: int) -> datetime | None:
            for sequence in range(0, SEQUENCES, 3):
                f.seek(offsets[frame] + sequence * 12000)
                clock = parse_clock(f.read(480))
                if clock:
                    return clock
            return None

        return find_recordings(len(offsets), clock_at)


if __name__ == "__main__":
    source, target = map(Path, sys.argv[1:3])
    found = read_recordings(source)
    target.write_text(json.dumps(found, indent=1))
    print(f"{source.name}: {len(found)} recordings")
