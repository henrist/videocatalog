"""Edits, clips and the API, on a small made-up tape."""

import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

from videocatalog.catalog import load_tape
from videocatalog.edits import Edits, Moment, StaleEditsError, keep_legacy, load_edits, save_edits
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


def test_joining_removes_one_cut_even_with_another_close_by(data):
    save_edits(data / "TAPE_01", Edits(cuts_added=[], cuts_removed=[10.0]))
    cuts = [{"time": t, "score": 0.9} for t in (10.0, 10.4)]
    found = {"duration": 60, "cuts": cuts, "blank": []}
    (data / "TAPE_01" / "cuts.json").write_text(json.dumps(found))
    assert spans(load_tape(data / "TAPE_01")) == [(0, 10.4), (10.4, 60)]


def test_hidden_seconds_stay_apart_from_the_rest(data):
    tv = Moment(id="tv", start=12, end=16, hidden="tv")
    save_edits(data / "TAPE_01", Edits(moments=[tv]))
    assert (12, 16) in spans(load_tape(data / "TAPE_01"))


def test_hidden_seconds_stay_hidden_when_cuts_move(data):
    cuts = [{"time": t, "score": 0.9} for t in (12.4, 16.4, 30)]
    found = {"duration": 60, "cuts": cuts, "blank": []}
    (data / "TAPE_01" / "cuts.json").write_text(json.dumps(found))
    tv = Moment(id="tv", start=12, end=16, hidden="tv")
    save_edits(data / "TAPE_01", Edits(moments=[tv]))
    assert spans(load_tape(data / "TAPE_01")) == [(0, 12), (12, 16), (16, 30), (30, 60)]


def test_hiding_from_the_start_keeps_the_first_cuts(data):
    before = spans(load_tape(data / "TAPE_01"))
    save_edits(data / "TAPE_01", Edits(moments=[Moment(id="a", start=0, end=0.9, hidden="tv")]))
    cuts = [{"time": t, "score": 0.9} for t in (0.3, 0.9, 10, 20, 35)]
    found = {"duration": 60, "cuts": cuts, "blank": []}
    assert spans(load_tape(data / "TAPE_01")) == before
    (data / "TAPE_01" / "cuts.json").write_text(json.dumps(found))
    assert spans(load_tape(data / "TAPE_01"))[:2] == [(0, 0.3), (0.3, 0.9)]


def test_a_cut_made_by_hand_replaces_the_one_found_next_to_it(data):
    save_edits(data / "TAPE_01", Edits(cuts_added=[20.3]))
    assert spans(load_tape(data / "TAPE_01"))[2:4] == [(10, 20.3), (20.3, 35)]
    joined = Edits(rev=1, cuts_removed=[20.3])
    save_edits(data / "TAPE_01", joined)
    assert (10, 35) in spans(load_tape(data / "TAPE_01"))


def test_joining_near_the_start_of_a_tape(data):
    tape_dir = data / "TAPE_04"
    tape_dir.mkdir()
    (tape_dir / "clock.json").write_text(
        '[{"start": 0, "end": 40, "filmed": "2001-05-17T10:00:00"}]'
    )
    found = {"duration": 40, "cuts": [{"time": 0.8, "score": 0.9}], "blank": []}
    (tape_dir / "cuts.json").write_text(json.dumps(found))
    save_edits(tape_dir, Edits(cuts_removed=[0.36]))
    assert spans(load_tape(tape_dir)) == [(0, 40)]


def test_a_join_near_the_start_stays_when_cuts_move(data):
    path = data / "TAPE_01" / "splits.json"
    splits = json.loads(path.read_text())
    splits["segments"][0]["end"] = splits["segments"][1]["start"] = 0.2
    path.write_text(json.dumps(splits))
    save_edits(data / "TAPE_01", Edits(cuts_removed=[0.2]))
    clock = [{"start": 0, "end": 60, "filmed": "2001-05-17T10:00:00"}]
    (data / "TAPE_01" / "clock.json").write_text(json.dumps(clock))
    cuts = [{"time": t, "score": 0.9} for t in (0.68, 10)]
    (data / "TAPE_01" / "cuts.json").write_text(
        json.dumps({"duration": 60, "cuts": cuts, "blank": []})
    )
    assert spans(load_tape(data / "TAPE_01")) == [(0, 10), (10, 60)]


def test_old_edits_are_kept_when_clips_are_made_anew(data):
    tape_dir = data / "TAPE_01"
    legacy(data, clips={"TAPE_01_00h00m10s": {"description": "Trip"}})
    keep_legacy(tape_dir)
    (tape_dir / "splits.json").unlink()
    assert [(m.title, m.start, m.end) for m in load_edits(tape_dir).moments] == [("Trip", 10, 20)]

    newer = save_edits(tape_dir, Edits(rev=1, cuts_added=[5.0]))
    keep_legacy(tape_dir)
    assert load_edits(tape_dir) == newer


def test_old_cuts_close_together_each_keep_their_time(data):
    path = data / "TAPE_01" / "splits.json"
    splits = json.loads(path.read_text())
    splits["segments"][2]["end"] = splits["segments"][3]["start"] = 20.0
    splits["segments"][1]["end"] = splits["segments"][2]["start"] = 19.625
    path.write_text(json.dumps(splits))
    cuts = [{"time": t, "score": 0.9} for t in (19.375, 20.4375)]
    found = {"duration": 60, "cuts": cuts, "blank": []}
    (data / "TAPE_01" / "cuts.json").write_text(json.dumps(found))
    assert [c.start for c in load_tape(data / "TAPE_01").clips] == [0, 19.625, 20]


def test_hidden_clips_next_to_each_other_can_be_joined(data):
    tv = [Moment(id=str(a), start=a, end=b, hidden="tv") for a, b in ((10, 20), (20, 35))]
    save_edits(data / "TAPE_01", Edits(moments=tv, cuts_removed=[20.0]))
    assert (10, 35) in spans(load_tape(data / "TAPE_01"))


def test_a_file_made_later_belongs_to_its_clip(data):
    tape_dir = data / "TAPE_01"
    save_edits(tape_dir, Edits(cuts_removed=[20.2]))
    (tape_dir / "clips").mkdir()
    (tape_dir / "clips" / "TAPE_01_00h00m10.00s-00h00m35.00s.mp4").touch()
    joined = next(c for c in load_tape(tape_dir).clips if c.start == 10)
    assert joined.file == "TAPE_01_00h00m10.00s-00h00m35.00s.mp4"


def test_stale_edits_are_refused_and_old_versions_kept(data):
    tape_dir = data / "TAPE_01"
    first = save_edits(tape_dir, Edits(cuts_added=[5.0]))
    save_edits(tape_dir, first)
    with pytest.raises(StaleEditsError):
        save_edits(tape_dir, first)
    (old,) = (tape_dir / "history").iterdir()
    assert Edits.model_validate_json(old.read_text()) == first


def test_only_one_of_two_simultaneous_saves_wins(data):
    def save(cut):
        try:
            return save_edits(data / "TAPE_01", Edits(cuts_added=[cut]))
        except StaleEditsError:
            return None

    with ThreadPoolExecutor(8) as pool:
        assert len([r for r in pool.map(save, range(1, 9)) if r]) == 1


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
    assert client.get("/media/clips/TAPE_01/splits.json").status_code == 200


def test_new_cuts_replace_old_ones_but_keep_matching_files(data):
    found = {"duration": 60, "cuts": [{"time": t, "score": 0.9} for t in (10.04, 15, 35)]}
    found["blank"] = []
    (data / "TAPE_01" / "cuts.json").write_text(json.dumps(found))
    save_edits(data / "TAPE_01", Edits(cuts_added=[50.0], cuts_removed=[15.0]))
    tape = load_tape(data / "TAPE_01")
    assert tape
    assert spans(tape) == [(0, 10), (10, 35), (35, 50), (50, 60)]
    assert not any(c.file for c in tape.clips)

    save_edits(data / "TAPE_01", tape.edits.model_copy(update={"cuts_added": []}))
    tape = load_tape(data / "TAPE_01")
    assert tape
    assert [c.file is not None for c in tape.clips] == [False, False, True]


def test_the_camera_clock_wins_over_cuts_found_by_eye(data):
    tape_dir = data / "TAPE_03"
    tape_dir.mkdir()
    clock = [
        {"start": 0, "end": 12.2, "filmed": "2001-05-17T10:00:00"},
        {"start": 12.2, "end": 40, "filmed": "2001-05-17T11:00:00"},
    ]
    (tape_dir / "clock.json").write_text(json.dumps(clock))
    cuts = [{"time": 12.0, "score": 0.9}, {"time": 30, "score": 0.9}]
    found = {"duration": 40, "cuts": cuts, "blank": [[12.0, 39.8]]}
    (tape_dir / "cuts.json").write_text(json.dumps(found))
    tape = load_tape(tape_dir)
    assert tape
    assert spans(tape) == [(0, 12.2), (12.2, 30), (30, 40)]
    assert [c.blank for c in tape.clips] == [False, True, True]

    line = {"start": 31, "end": 33, "text": "Hører du meg?"}
    (tape_dir / "transcript.json").write_text(json.dumps({"segments": [line]}))
    tape = load_tape(tape_dir)
    assert tape
    assert [c.blank for c in tape.clips] == [False, True, False]
