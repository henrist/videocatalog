"""Corrections by hand, on top of what the speech model heard."""

import json

import pytest
from pydantic import ValidationError

from videocatalog.said import (
    LineChangedError,
    Said,
    add_said,
    correct,
    load_lines,
    questions,
    undo_said,
)

LINE = {"start": 1.0, "end": 5.0, "text": "Hei Kari kom hit", "words": [1.0, 2.0, 3.0, 4.0]}


def texts(lines):
    return [line["text"] for line in lines]


def ask(at, count=1):
    return {"at": at, "count": count, "end": 9.0, "options": ["Kari", "Karin"]}


def rewrite(line, text, asked=None):
    """A correction of a line, as the app sends it."""
    return Said(start=line["start"], end=line["end"], heard=line["text"], text=text, ask=asked)


def test_replaces_the_line_and_keeps_the_times_of_its_other_words():
    line = {**LINE, "unsure": [1, 3], "ask": [ask(1)]}
    [fixed] = correct([line], rewrite(line, "Hei Karin Marie kom hit", asked=1))
    assert fixed["text"] == "Hei Karin Marie kom hit"
    assert fixed["words"] == [1.0, 2.0, 2.5, 3.0, 4.0]
    assert fixed["unsure"] == [4]
    [fixed] = correct([line], rewrite(line, "Hei Kari kom"))
    assert (fixed["words"], fixed["unsure"]) == ([1.0, 2.0, 3.0], [])


def test_leaves_the_lines_around_alone():
    lines = [
        {"start": 1.0, "end": 1.0, "text": "Ja ja", "words": [1.0, 1.0]},
        {"start": 1.0, "end": 1.0, "text": "Ja", "words": [1.0]},
        {"start": 1.0, "end": 2.0, "text": "ja", "words": [1.0]},
    ]
    assert texts(correct(lines, rewrite(lines[1], "Nei da"))) == ["Ja ja", "Nei da", "ja"]
    assert texts(correct(lines, rewrite(lines[1], ""))) == ["Ja ja", "ja"]


def test_a_line_can_be_corrected_more_than_once():
    [once] = correct([LINE], rewrite(LINE, "Hei Karin"))
    assert texts(correct([once], rewrite(once, "Hei Kai"))) == ["Hei Kai"]


def test_holds_when_the_tape_is_transcribed_anew():
    line = {"start": 2.0, "end": 4.0, "text": "Kari kom hit"}
    first = rewrite(line, "Karin kom hit.")
    other = [
        {"start": 0.9, "end": 2.5, "text": "Hei Ka-", "words": [0.9, 2.1]},
        {"start": 2.6, "end": 6.0, "text": "rri hit. Ha det", "words": [2.6, 3.0, 4.5, 5.0]},
    ]
    fixed = correct(other, first)
    assert texts(fixed) == ["Hei", "Karin kom hit.", "Ha det"]
    # Another correction of the same line, and one right beside it
    fixed = correct(fixed, rewrite(fixed[1], "Kai kom hit."))
    fixed = correct(fixed, Said(start=3.5, end=5.0, heard="Ha", text="Ha det,"))
    assert texts(fixed) == ["Hei", "Kai kom hit.", "Ha det,", "det"]
    [alone] = correct([], first)
    assert (alone["text"], alone["words"]) == ("Karin kom hit.", [2.0, 2.67, 3.33])


def test_refuses_to_correct_a_line_that_has_changed(tmp_path):
    (tmp_path / "transcript.json").write_text(json.dumps({"segments": [LINE]}))
    add_said(tmp_path, rewrite(LINE, "Hei Karin"))
    with pytest.raises(LineChangedError):  # from an old page
        add_said(tmp_path, rewrite(LINE, "Hei Eva kom hit", asked=1))
    assert texts(load_lines(tmp_path)) == ["Hei Karin"]


def test_only_real_times_are_accepted():
    with pytest.raises(ValidationError):
        Said(start=1, end=float("inf"), heard="", text="x")


def test_the_last_correction_wins_and_can_be_undone(tmp_path):
    (tmp_path / "transcript.json").write_text(json.dumps({"segments": [LINE]}))
    first = rewrite(LINE, "Hei Karin")
    add_said(tmp_path, first)
    add_said(tmp_path, first)  # tried again after a lost connection
    second = rewrite(load_lines(tmp_path)[0], "Ha det, Kai")
    add_said(tmp_path, second)
    assert texts(load_lines(tmp_path)) == ["Ha det, Kai"]
    undo_said(tmp_path, second)
    assert texts(load_lines(tmp_path)) == ["Hei Karin"]
    undo_said(tmp_path, first)
    assert load_lines(tmp_path) == [LINE]


def asked(lines):
    return [" ".join(q.line["text"].split()[q.at : q.at + q.count]) for q in questions("t", lines)]


def test_asks_until_someone_has_listened(tmp_path):
    line = {**LINE, "ask": [ask(1), ask(2, 2)]}
    (tmp_path / "transcript.json").write_text(json.dumps({"segments": [line]}))
    [first, second] = questions("t", load_lines(tmp_path))
    assert (first.start, first.end, second.start) == (2.0, 9.0, 3.0)
    add_said(tmp_path, rewrite(line, "Hei Karin Marie kom hit", asked=1))
    assert asked(load_lines(tmp_path)) == ["kom hit"]
    add_said(tmp_path, rewrite(load_lines(tmp_path)[0], None, asked=3))  # cannot tell
    assert asked(load_lines(tmp_path)) == []
    assert texts(load_lines(tmp_path)) == ["Hei Karin Marie kom hit"]


def test_answers_settle_only_what_they_are_about():
    line = {**LINE, "text": "Kai Kari Kari her", "words": [1, 1, 1, 1], "unsure": [0, 1, 2]}
    line["ask"] = [ask(0), ask(1), ask(2)]
    [fixed] = correct([line], rewrite(line, "Kari Kari Kari her", asked=0))
    assert ([q["at"] for q in fixed["ask"]], fixed["unsure"]) == ([1, 2], [1, 2])
    [fixed] = correct([fixed], rewrite(fixed, "Kari Kari Kari her", asked=1))  # it was right
    assert ([q["at"] for q in fixed["ask"]], fixed["unsure"]) == ([2], [2])
    [fixed] = correct([fixed], rewrite(fixed, "Kari Kari Kari her!"))  # by hand
    assert asked([fixed]) == []


def test_a_shorter_answer_leaves_the_same_word_beside_it():
    line = {**LINE, "text": "Han sa sa sa det", "words": [1.0, 2.0, 2.2, 3.0, 4.0]}
    line["ask"] = [ask(1, 2), ask(3)]
    [fixed] = correct([line], rewrite(line, "Han sa sa det", asked=1))
    assert ([q["at"] for q in fixed["ask"]], fixed["words"]) == ([2], [1.0, 2.0, 3.0, 4.0])


def test_asks_about_what_is_left_of_a_line_in_a_newer_transcript():
    line = {**LINE, "ask": [ask(1), ask(3)]}
    fixed = correct([line], Said(start=1.5, end=2.5, heard="Kai", text="Karin"))
    assert (texts(fixed), asked(fixed)) == (["Hei", "Karin", "kom hit"], ["hit"])
