"""Edits, clips and the API, on a small made-up tape."""

import json

import pytest
from fastapi.testclient import TestClient

from videocatalog.catalog import load_tape
from videocatalog.edits import Edits, Moment, StaleEditsError, load_edits, save_edits
from videocatalog.search import TranscriptIndex
from videocatalog.server import Config, create_app

CUTS = [0.0, 0.9, 10.0, 20.0, 35.0, 60.0]


@pytest.fixture
def data(tmp_path):
    tape = tmp_path / "TAPE_01"
    (tape / "thumbs").mkdir(parents=True)
    segments = [
        {"index": i + 1, "start": a, "end": b, "output_file": f"TAPE_01_00h00m{int(a):02d}s.mp4"}
        for i, (a, b) in enumerate(zip(CUTS, CUTS[1:], strict=False))
    ]
    splits = {
        "source_file": "TAPE_01.avi",
        "duration": 60.0,
        "processed_date": "2020-01-01",
        "parameters": {"min_confidence": 12, "min_gap": 1},
        "detection": {},
        "candidates": [],
        "segments": segments,
    }
    (tape / "splits.json").write_text(json.dumps(splits))
    return tmp_path


def legacy(data, **edits):
    (data / "TAPE_01" / "user_edits.json").write_text(json.dumps(edits))


def spans(tape):
    return [(c.start, c.end) for c in tape.clips]


def test_legacy_groups_and_clips_become_time_ranges(data):
    tag = {"name": "Boat", "confidence": "high"}
    legacy(
        data,
        video={"tags": [], "year": {"year": 1990, "confidence": "medium"}, "description": "Note"},
        groups=[
            {
                "id": "group_0",
                "start_clip": "TAPE_01_00h00m10s",
                "end_clip": "TAPE_01_00h00m20s",
                "tags": [tag],
                "year": None,
                "description": "Trip",
            }
        ],
        clips={
            "TAPE_01_00h00m35s": {"tags": [{"name": "Skjul: TV", "confidence": "high"}]},
            "TAPE_01_00h00m10s": {"tags": []},
        },
    )
    edits = load_edits(data / "TAPE_01")
    assert (edits.tape.date, edits.tape.approx) == ("1990", True)
    assert (edits.tape.title, edits.tape.description) == (None, "Note")
    trip, tv = edits.moments
    assert (trip.start, trip.end, trip.title, trip.tags) == (10, 35, "Trip", ["Boat"])
    assert (tv.start, tv.end, tv.hidden, tv.tags) == (35, 60, "tv", [])


def test_only_the_last_clip_sharing_a_file_name_gets_the_file(data):
    clips = load_tape(data / "TAPE_01").clips
    assert [c.file is not None for c in clips] == [False, True, True, True, True]


def test_joining_and_cutting_survive_reload(data):
    tape_dir = data / "TAPE_01"
    save_edits(tape_dir, Edits(cuts_removed=[20.2], cuts_added=[50.0]))
    tape = load_tape(tape_dir)
    assert spans(tape) == [(0, 0.9), (0.9, 10), (10, 35), (35, 50), (50, 60)]
    assert [c.file is not None for c in tape.clips] == [False, True, False, False, False]
    assert tape.clips[2].sprite == "TAPE_01_00h00m20s_sprite.webp"


def test_stale_edits_are_refused_and_old_versions_kept(data):
    tape_dir = data / "TAPE_01"
    first = save_edits(tape_dir, Edits(cuts_added=[5.0]))
    save_edits(tape_dir, first)
    with pytest.raises(StaleEditsError):
        save_edits(tape_dir, first)
    (old,) = (tape_dir / "history").iterdir()
    assert Edits.model_validate_json(old.read_text()) == first


def test_moment_must_have_a_length():
    with pytest.raises(ValueError):
        Moment(id="a", start=5, end=5)


def test_tape_without_cuts_is_one_clip(data):
    (data / "TAPE_02").mkdir()
    (data / "TAPE_02" / "info.json").write_text('{"label": "Uncut", "duration": 100}')
    tape = load_tape(data / "TAPE_02")
    assert (tape.split, spans(tape)) == (False, [(0, 100)])


def test_search_wants_every_word_and_puts_phrases_first(data):
    lines = ["The boat is red", "A red boat", "Red paint"]
    segments = [{"start": i, "end": i + 1, "text": t} for i, t in enumerate(lines)]
    (data / "TAPE_01" / "transcript.json").write_text(json.dumps({"segments": segments}))
    index = TranscriptIndex(data)
    assert [h["text"] for h in index.search("Red boa")] == ["A red boat", "The boat is red"]
    assert index.search("...") == []


def test_api(data):
    client = TestClient(create_app(Config(output_dir=data, data_dir=data)))
    (tape,) = client.get("/api/library").json()
    edits = tape["edits"]
    edits["moments"] = [{"id": "x", "start": 0, "end": 10, "title": "Hello"}]
    saved = client.put("/api/tapes/TAPE_01/edits", json=edits)
    assert saved.json()["edits"]["rev"] == 1
    assert client.put("/api/tapes/TAPE_01/edits", json=edits).status_code == 409
    assert client.put("/api/tapes/NOPE/edits", json=edits).status_code == 404
    assert client.get("/media/clips/TAPE_01/..%2F..%2Fsecret").status_code == 404
    assert client.get("/media/clips/TAPE_01/splits.json").status_code == 200
