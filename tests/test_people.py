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
    assert summary(index.name("Kari", [FaceRef(tape="A", time=1)])) == [("Kari", 5), (None, 4)]
    again = PeopleIndex(index.data_dir)
    assert summary(again.groups()) == [("Kari", 5), (None, 4)]


def test_a_rejected_face_leaves_the_person(index):
    index.name("Kari", [FaceRef(tape="A", time=1)])
    groups = index.reject("Kari", [FaceRef(tape="B", time=1)])
    assert summary(groups)[0] == ("Kari", 4)


def test_moving_a_face_to_another_name(index):
    face = [FaceRef(tape="A", time=1)]
    index.name("Kari", face)
    assert summary(index.name("Ola", face)) == [("Ola", 5), (None, 4)]


def test_ignored_groups_stay_away(index):
    assert summary(index.ignore([FaceRef(tape="A", time=1)])) == [(None, 4)]
