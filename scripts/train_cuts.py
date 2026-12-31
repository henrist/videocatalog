"""Train the cut model on tapes whose clock.json shows the true cuts.

uv run --with scikit-learn scripts/train_cuts.py DATA_DIR TAPES_DIR TAPE...

Leave out tapes with edited films on them: those have real cuts the clock knows nothing about.
"""

import json
import sys
from pathlib import Path

import numpy as np
from sklearn.ensemble import ExtraTreesClassifier

from videocatalog import cuts
from videocatalog.analysis import read_tape


def train(samples: list) -> ExtraTreesClassifier:
    forest = ExtraTreesClassifier(
        100, min_samples_leaf=2, class_weight="balanced", random_state=0, n_jobs=-1
    )
    return forest.fit(
        np.concatenate([facts for _, facts, _, _ in samples]),
        np.concatenate([real for _, _, real, _ in samples]),
    )


def save(forest: ExtraTreesClassifier) -> None:
    trees = [e.tree_ for e in forest.estimators_]
    roots = np.cumsum([0, *(t.node_count for t in trees)])[:-1]
    np.savez_compressed(
        cuts.MODEL,
        roots=roots.astype(np.int32),
        feature=np.concatenate([np.maximum(t.feature, 0) for t in trees]).astype(np.uint8),
        limit=np.concatenate([t.threshold for t in trees]).astype(np.float32),
        left=np.concatenate([t.children_left for t in trees]).astype(np.int16),
        right=np.concatenate([t.children_right for t in trees]).astype(np.int16),
        value=np.concatenate([t.value[:, 0, 1] for t in trees]).astype(np.float32),
    )


def main() -> None:
    data_dir, tapes_dir = map(Path, sys.argv[1:3])
    samples = []
    for name in sys.argv[3:]:
        frames, fps = read_tape(next(tapes_dir.rglob(f"{name}.mp4")))
        clock = json.loads((data_dir / name / "clock.json").read_text())
        starts = np.array([r["start"] for r in clock[1:]]) * fps
        at, facts = cuts.candidates(frames)
        real = np.array([np.abs(starts - t).min() <= 3 for t in at])
        samples.append((at, facts, real, starts))

    for i, (at, facts, _, starts) in enumerate(samples):
        forest = train(samples[:i] + samples[i + 1 :])
        found = at[cuts.pick(at, forest.predict_proba(facts)[:, 1])]
        right = np.mean([np.abs(starts - t).min() <= 5 for t in found])
        caught = np.mean([np.abs(found - t).min() <= 5 for t in starts])
        print(f"{sys.argv[3 + i]}: {right:.1%} of cuts right, {caught:.1%} of recordings found")
    save(train(samples))


if __name__ == "__main__":
    main()
