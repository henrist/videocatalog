import numpy as np

from videocatalog.people import group_faces


def simple_groups(vectors, quality, least):
    """The same rule, one face and one pair at a time."""
    groups = []
    for i in np.argsort(-quality):
        alike = [float(np.mean(vectors[g] @ vectors[i])) for g in groups]
        if alike and max(alike) >= least:
            groups[int(np.argmax(alike))].append(i)
        else:
            groups.append([i])
    while len(groups) > 1:
        means = np.array([vectors[g].mean(0) for g in groups])
        alike = means @ means.T
        np.fill_diagonal(alike, -1)
        a, b = sorted(np.unravel_index(alike.argmax(), alike.shape))
        if alike[a, b] < least:
            break
        groups[a] += groups.pop(b)
    return {frozenset(map(int, g)) for g in groups}


def test_many_faces_are_grouped_as_one_at_a_time():
    random = np.random.default_rng(1)
    people = random.normal(size=(40, 32))
    vectors = people[random.integers(40, size=900)] + random.normal(size=(900, 32)) * 1.1
    vectors = (vectors / np.linalg.norm(vectors, axis=1, keepdims=True)).astype(np.float32)
    quality = random.random(900)
    found = {frozenset(map(int, g)) for g in group_faces(vectors, quality, 0.42)}
    assert found == simple_groups(vectors, quality, 0.42)
    assert 20 < len(found) < 400
