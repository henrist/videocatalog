import io
import struct
from datetime import datetime, timedelta

from videocatalog.dvclock import find_recordings, frame_offsets, parse_clock

T = datetime(2001, 5, 17, 12, 0, 0)


def test_finds_the_exact_frame_where_recording_starts():
    def clock(frame):
        if frame < 303:
            return T + timedelta(seconds=frame // 25)
        return T + timedelta(hours=2, seconds=(frame - 303) // 25)

    first, second = find_recordings(1000, clock)
    assert (first["start"], first["end"]) == (0, 303 / 25)
    assert (second["start"], second["end"]) == (303 / 25, 40)
    assert first["filmed"].startswith("2001-05-17T12:00")


def test_a_gap_in_the_clock_is_not_a_new_recording():
    recordings = find_recordings(
        1000, lambda f: None if 200 < f < 500 else T + timedelta(seconds=f // 25)
    )
    assert len(recordings) == 1


def test_a_misread_clock_is_not_a_new_recording():
    recordings = find_recordings(
        1000, lambda f: datetime(1990, 1, 1) if f == 500 else T + timedelta(seconds=f // 25)
    )
    assert [(r["start"], r["end"]) for r in recordings] == [(0, 40)]


def test_parses_packs():
    blocks = bytearray(b"\xff" * 480)
    blocks[243:248] = bytes([0x62, 0xFF, 0x17, 0x05, 0x99])
    blocks[248:253] = bytes([0x63, 0xFF, 0x30, 0x45, 0x18])
    assert parse_clock(bytes(blocks)) == datetime(1999, 5, 17, 18, 45, 30)
    assert parse_clock(b"\xff" * 480) is None


def test_reads_frame_offsets_from_the_index():
    head = bytearray(1000)
    head[100:104] = b"indx"
    head[108:120] = struct.pack("<HBBI4s", 4, 0, 0, 1, b"00db")
    head[132:148] = struct.pack("<QII", 1000, 48, 2)
    index = struct.pack("<4sIHHI4sQI", b"ix00", 40, 2, 256, 2, b"00db", 5_000_000_000, 0)
    entries = struct.pack("<4I", 8, 144000, 152008, 144000)
    f = io.BytesIO(bytes(head) + index + entries)
    assert list(frame_offsets(f)) == [5_000_000_008, 5_000_152_008]
