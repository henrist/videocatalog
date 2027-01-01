import json

import numpy as np

from videocatalog.wordtimes import WordTimer, has_times, join_lines


def line(start, end, text):
    return {"start": start, "end": end, "text": text}


def test_lines_heard_as_one_piece_are_timed_together():
    lines = [line(1, 2, "a"), line(2, 3, "b"), line(5, 6, "c")]
    assert join_lines(lines) == [lines[:2], lines[2:]]


def test_every_word_gets_its_time(monkeypatch):
    lines = [line(10, 12, "God dag."), line(12, 13, "Hei!"), line(1, 2, "Ja.")]
    timer = object.__new__(WordTimer)
    spoken = {("Ja.",): [(0.35, 0.8)], ("God", "dag.", "Hei!"): [(0.5, 1), (1, 1.4), (2, 2.5)]}
    monkeypatch.setattr(timer, "_times", lambda clips, words: [spoken[tuple(w)] for w in words])
    timer.add_times(np.zeros(20 * 16000, np.float32), lines)
    assert [x["words"] for x in lines] == [[10.15, 10.65], [11.65], [1.0]]
    assert [(x["start"], x["end"]) for x in lines] == [(10.15, 11.05), (11.65, 12.15), (1.0, 1.45)]


def test_transcripts_without_word_times_are_found(tmp_path):
    path = tmp_path / "transcript.json"
    path.write_text(json.dumps({"segments": [line(1, 2, "a")]}))
    assert not has_times(path)
