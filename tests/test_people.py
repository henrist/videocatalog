"""Sorting faces into people, on made-up vectors."""

import numpy as np
import pytest

from videocatalog.people import FaceRef, PeopleIndex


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


def summary(groups):
    return [(g.name, len(g.faces)) for g in groups]


def test_groups_the_same_person_across_tapes(index):
    assert summary(index.groups()) == [(None, 5), (None, 4)]


def test_one_named_face_finds_the_rest(index):
    assert summary(index.name("Kari", [FaceRef(tape="A", time=1, face=0)])) == [
        ("Kari", 5),
        (None, 4),
    ]
    again = PeopleIndex(index.data_dir)
    assert summary(again.groups()) == [("Kari", 5), (None, 4)]


def test_a_rejected_face_leaves_the_person(index):
    index.name("Kari", [FaceRef(tape="A", time=1, face=0)])
    groups = index.reject("Kari", [FaceRef(tape="B", time=1, face=0)])
    assert summary(groups)[0] == ("Kari", 4)


def test_moving_a_face_to_another_name(index):
    face = [FaceRef(tape="A", time=1, face=0)]
    index.name("Kari", face)
    assert summary(index.name("Ola", face)) == [("Ola", 5), (None, 4)]


def test_ignored_groups_stay_away(index):
    assert summary(index.ignore([FaceRef(tape="A", time=1, face=0)])) == [(None, 4)]


def test_two_people_in_one_picture_are_told_apart(index):
    """Also after faces are read anew, in another order."""
    path = index.data_dir / "A" / "faces.npz"
    saved = dict(np.load(path))
    saved["best"][:] = 5
    np.savez(path, **saved)
    named = index.name("Ola", [FaceRef(tape="A", time=5, face=3)])
    assert summary(named)[0] == ("Ola", 4)
    np.savez(path, **{k: v[::-1] for k, v in saved.items()})
    assert summary(PeopleIndex(index.data_dir).groups())[0] == ("Ola", 4)


def test_corrections_stay_when_someone_else_is_named(index):
    face = [FaceRef(tape="A", time=1, face=0)]
    index.name("Kari", face)
    index.reject("Kari", face)
    index.name("Ola", [FaceRef(tape="A", time=31, face=3)])
    assert "Kari" in (index.data_dir / "people.json").read_text()


def test_a_named_face_can_be_rejected_after_it_was_read_anew(index):
    index.name("Kari", [FaceRef(tape="A", time=1, face=0)])
    path = index.data_dir / "A" / "faces.npz"
    saved = dict(np.load(path))
    saved["best"] += 0.8
    np.savez(path, **saved)
    groups = PeopleIndex(index.data_dir).reject("Kari", [FaceRef(tape="A", time=1.8, face=0)])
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
