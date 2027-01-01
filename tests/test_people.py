"""Sorting faces into people, on made-up vectors."""

from unittest.mock import Mock

import numpy as np
import pytest

from videocatalog.people import Change, FaceRef, OutdatedError, People, PeopleIndex


@pytest.fixture
def index(tmp_path):
    """Two tapes with three people: 5 faces of the first, 4 of the second and 1 of the third."""
    rng = np.random.default_rng(1)
    people = np.eye(512, dtype=np.float32)[:3]
    for tape, who in {"A": [0, 0, 0, 1, 1], "B": [0, 0, 1, 1, 2]}.items():
        vectors = people[who] + rng.normal(0, 0.01, (len(who), 512))
        vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
        times = np.arange(len(who)) * 10.0
        (tmp_path / tape).mkdir()
        np.savez(
            tmp_path / tape / "faces.npz",
            spans=np.stack([times, times + 2], 1),
            best=times + 1,
            quality=np.full(len(who), 100.0),
            vectors=vectors.astype(np.float16),
        )
    return PeopleIndex(tmp_path)


def say(index, action, faces, name=""):
    return index.apply([Change(action=action, name=name, faces=faces)]).groups


def summary(groups):
    return [(g.name, len(g.faces)) for g in groups]


def test_groups_the_same_person_across_tapes(index):
    assert summary(index.groups()) == [(None, 5), (None, 4)]


def test_one_named_face_finds_the_rest(index):
    assert summary(say(index, "name", name="Kari", faces=[FaceRef(tape="A", time=1, face=0)])) == [
        ("Kari", 5),
        (None, 4),
    ]
    again = PeopleIndex(index.data_dir)
    assert summary(again.groups()) == [("Kari", 5), (None, 4)]


def test_a_rejected_face_leaves_the_person(index):
    say(index, "name", name="Kari", faces=[FaceRef(tape="A", time=1, face=0)])
    groups = say(index, "reject", name="Kari", faces=[FaceRef(tape="B", time=1, face=0)])
    assert summary(groups)[0] == ("Kari", 4)


def test_moving_a_face_to_another_name(index):
    face = [FaceRef(tape="A", time=1, face=0)]
    say(index, "name", name="Kari", faces=face)
    assert summary(say(index, "name", name="Ola", faces=face)) == [("Ola", 5), (None, 4)]


def test_ignored_groups_stay_away(index):
    assert summary(say(index, "ignore", [FaceRef(tape="A", time=1, face=0)])) == [(None, 4)]


def test_two_people_in_one_picture_are_told_apart(index):
    """Also after faces are read anew, in another order."""
    path = index.data_dir / "A" / "faces.npz"
    saved = dict(np.load(path))
    saved["best"][:] = 5
    np.savez(path, **saved)
    named = say(index, "name", name="Ola", faces=[FaceRef(tape="A", time=5, face=3)])
    assert summary(named)[0] == ("Ola", 4)
    np.savez(path, **{k: v[::-1] for k, v in saved.items()})
    assert summary(PeopleIndex(index.data_dir).groups())[0] == ("Ola", 4)


def test_corrections_stay_when_someone_else_is_named(index):
    face = [FaceRef(tape="A", time=1, face=0)]
    say(index, "name", name="Kari", faces=face)
    say(index, "reject", name="Kari", faces=face)
    say(index, "name", name="Ola", faces=[FaceRef(tape="A", time=31, face=3)])
    assert "Kari" in (index.data_dir / "people.json").read_text()


def test_a_named_face_can_be_rejected_after_it_was_read_anew(index):
    say(index, "name", name="Kari", faces=[FaceRef(tape="A", time=1, face=0)])
    path = index.data_dir / "A" / "faces.npz"
    saved = dict(np.load(path))
    saved["best"] += 0.8
    np.savez(path, **saved)
    groups = say(
        PeopleIndex(index.data_dir),
        "reject",
        [FaceRef(tape="A", time=1.8, face=0)],
        "Kari",
    )
    assert all(f.time != 1.8 for g in groups if g.name for f in g.faces if f.tape == "A")


def test_those_on_many_tapes_come_before_those_seen_often_on_one(index):
    path = index.data_dir / "B" / "faces.npz"
    saved = dict(np.load(path))
    many = [4] * 9 + [0, 1, 2, 3]  # the third person, nine times
    saved = {k: v[many] for k, v in saved.items()}
    saved["best"] = np.arange(len(many)) * 10.0
    np.savez(path, **saved)
    assert summary(index.groups()) == [(None, 5), (None, 4), (None, 9)]


def test_those_only_seen_blurry_come_last(index):
    for path in index.data_dir.glob("*/faces.npz"):
        saved = dict(np.load(path))
        saved["quality"][saved["vectors"][:, 0] > 0.5] = 50.0  # the first person, five times
        np.savez(path, **saved)
    assert summary(index.groups()) == [(None, 4), (None, 5)]


def refs(group):
    return [FaceRef(tape=f.tape, time=f.time, face=f.face) for f in group.faces]


def saved(index):
    """Names with how many faces they have, and how many that are not them."""
    known = People.model_validate_json((index.data_dir / "people.json").read_text())
    return [(p.name, len(p.faces), len(p.not_faces)) for p in known.people]


def test_a_whole_answer_can_be_undone(index):
    faces = refs(index.groups()[0])
    yes = Change(action="name", name="Ada", faces=faces[1:])
    answer = index.apply([yes, Change(action="reject", name="Ada", faces=faces[:1])])
    assert saved(index) == [("Ada", len(faces) - 1, 1)]
    index.undo(answer.id)
    assert saved(index) == []


def test_only_the_last_answer_can_be_undone(index):
    faces = refs(index.groups()[0])
    ada, bo = (Change(action="name", name=n, faces=faces) for n in ("Ada", "Bo"))
    first = index.apply([ada])
    index.apply([bo])
    index.apply([ada])  # people.json is now as after the first answer
    with pytest.raises(OutdatedError):
        index.undo(first.id)
    assert saved(index) == [("Ada", len(faces), 0)]


def test_undo_can_be_tried_again_after_a_failure(index, monkeypatch):
    before = summary(index.groups())
    answer = index.apply([Change(action="ignore", faces=refs(index.groups()[0]))])
    assert summary(index.groups()) != before
    with monkeypatch.context() as m:
        m.setattr("videocatalog.people.os.replace", Mock(side_effect=OSError))
        with pytest.raises(OSError):
            index.undo(answer.id)
    index.undo(answer.id)
    assert summary(index.groups()) == before


def test_undo_keeps_corrections_made_in_the_file(index):
    answer = index.apply([Change(action="ignore", faces=refs(index.groups()[0]))])
    (index.data_dir / "people.json").write_text("{}")
    with pytest.raises(OutdatedError):
        index.undo(answer.id)
    assert (index.data_dir / "people.json").read_text() == "{}"


def test_an_answer_about_faces_that_are_gone_saves_nothing(index):
    faces = refs(index.groups()[0])
    gone = FaceRef(tape="A", time=999, face=999)
    with pytest.raises(OutdatedError):
        index.apply(
            [
                Change(action="name", name="Ada", faces=faces),
                Change(action="reject", name="Ada", faces=[gone]),
            ]
        )
    assert not (index.data_dir / "people.json").exists()


def test_does_not_ask_again_after_a_no(index, monkeypatch):
    monkeypatch.setattr("videocatalog.people.MAYBE_SAME", -0.5)
    first, second = map(refs, index.groups()[:2])
    asked = say(index, "name", name="Ada", faces=first)[1]
    assert (asked.name, asked.maybe) == (None, "Ada")
    assert say(index, "reject", name="Ada", faces=second[:1])[1].maybe is None
