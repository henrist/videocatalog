import numpy as np
import pytest
from fastapi.testclient import TestClient

from videocatalog.looks import LookIndex, look
from videocatalog.server import Config, create_app


def direction(*parts):
    vector = np.zeros(64, np.float32)
    vector[: len(parts)] = parts
    return vector / np.linalg.norm(vector)


@pytest.fixture
def data(tmp_path):
    """Two tapes of assorted scenes, with a few that look alike."""
    rng = np.random.default_rng(0)
    for name, alike in (("A", (10, 11, 50)), ("B", (30,))):
        vectors = rng.normal(size=(100, 64)).astype(np.float32)
        vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
        for i in alike:
            vectors[i] = direction(1, 0.3 if i == 11 else 0)
        (tmp_path / name).mkdir()
        times = np.arange(100, dtype=np.float32) * 3
        np.savez(tmp_path / name / "looks.npz", times=times, vectors=vectors.astype(np.float16))
        (tmp_path / name / "info.json").write_text('{"duration": 300}')
    return tmp_path


def places(hits):
    return {(h["tape"], h["time"]) for h in hits}


def test_finds_scenes_that_look_alike_once_each(data):
    hits = LookIndex(data).similar("A", 31)
    assert places(hits) == {("A", 30), ("A", 150), ("B", 90)}


def test_words_find_pictures(data):
    index = LookIndex(data)
    index._words["boat"] = direction(1)
    assert places(index.search("boat")) == {("A", 30), ("A", 150), ("B", 90)}


def test_nothing_to_search_needs_no_model(tmp_path):
    (tmp_path / "A").mkdir()
    client = TestClient(create_app(Config(output_dir=tmp_path, data_dir=tmp_path)))
    assert client.get("/api/looks", params={"q": "boat"}).json() == []
    assert client.get("/api/themes").json() == []


def test_a_tape_without_pictures_gets_no_file(tmp_path):
    assert look(lambda time: None, 60, tmp_path) == 0
    assert not list(tmp_path.iterdir())
