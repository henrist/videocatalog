"""Find where recordings start, from what every frame looks like at 48x36 pixels.

Candidates are frames that differ from the one before in a way camera movement cannot explain.
A forest of decision trees then judges how things look around each one. It was trained by
scripts/train_cuts.py on DV tapes, where the camera's clock shows the true cuts.
"""

from pathlib import Path

import numpy as np

WIDTH, HEIGHT = 48, 36
MODEL = Path(__file__).parent / "cuts_model.npz"
MIN_SCORE = 0.45
MIN_GAP = 12  # frames
CHUNK = 5000


def _means(values: np.ndarray):
    """Fast mean over any range of frames."""
    total = np.concatenate([np.zeros((1, values.shape[1])), np.cumsum(values, 0, dtype=float)])
    last = len(values)

    def mean(start: np.ndarray, end: np.ndarray) -> np.ndarray:
        start, end = np.clip(start, 0, last), np.clip(end, 0, last)
        return (total[end] - total[start]) / np.maximum(end - start, 1)[:, None]

    return mean


def _summaries(frames: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Brightness of every pixel, average color of 48 areas, and share of each of 64 colors."""
    gray, areas, colors = [], [], []
    for i in range(0, len(frames), CHUNK):
        x = np.asarray(frames[i : i + CHUNK])
        n = len(x)
        f = x.astype(np.float32)
        gray.append(f @ np.array([0.3, 0.59, 0.11], np.float32))
        areas.append(f.reshape(n, 6, 6, 8, 6, 3).mean((2, 4)).reshape(n, -1))
        color = (x[..., 0] // 64 * 16 + x[..., 1] // 64 * 4 + x[..., 2] // 64).reshape(n, -1)
        flat = color + np.arange(n)[:, None] * 64
        colors.append(np.bincount(flat.ravel(), minlength=n * 64).reshape(n, 64) / color.shape[1])
    return np.concatenate(gray), np.concatenate(areas), np.concatenate(colors)


def _change(gray: np.ndarray) -> np.ndarray:
    """Difference from the previous frame, after moving it to the best match."""
    change = np.full(len(gray), np.inf, np.float32)
    now, before = gray[1:], gray[:-1]
    for dy in range(-3, 4):
        for dx in range(-4, 5):
            a = now[:, max(0, dy) : HEIGHT + min(0, dy), max(0, dx) : WIDTH + min(0, dx)]
            b = before[:, max(0, -dy) : HEIGHT + min(0, -dy), max(0, -dx) : WIDTH + min(0, -dx)]
            change[1:] = np.minimum(change[1:], np.abs(a - b).mean((1, 2)))
    change[0] = 0
    return change


def candidates(frames: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Frames that may start a recording, and what is known about each."""
    n = len(frames)
    gray, areas, colors = _summaries(frames)
    change = _change(gray)
    around = np.lib.stride_tricks.sliding_window_view(np.pad(change, 12, mode="reflect"), 25)
    usual = np.median(around, 1)
    peak = change == around[:, 8:17].max(1)
    t = np.where(peak & (change > 1.5) & (change + 0.5 > 1.6 * (usual + 0.5)))[0]
    t = t[(t > 2) & (t < n - 3)]

    area, color = _means(areas), _means(colors)
    light = _means(np.stack([gray.mean((1, 2)), gray.std((1, 2))], 1))

    def differ(mean, a: tuple[int, int], b: tuple[int, int]) -> np.ndarray:
        return np.abs(mean(t + a[0], t + a[1]) - mean(t + b[0], t + b[1])).mean(1)

    def busiest(i: int) -> float:
        nearby = np.r_[change[max(0, i - 25) : i - 1], change[i + 2 : i + 26]]
        return float(nearby.max())

    facts = [
        np.abs(gray[t] - gray[t - 1]).mean((1, 2)),
        change[t],
        usual[t],
        (change[t] + 0.5) / (usual[t] + 0.5),
        np.maximum(change[t - 1], change[t + 1]),
        np.array([busiest(int(i)) for i in t]),
        *(differ(area, (-w, 0), (0, w)) for w in (3, 12, 50)),
        *(differ(color, (-w, 0), (0, w)) for w in (3, 12, 50)),
        differ(area, (-12, -6), (-6, 0)),
        differ(area, (0, 6), (6, 12)),
        differ(area, (-10, -3), (3, 10)),
        *light(t - 12, t).T,
        *light(t, t + 12).T,
    ]
    return t, np.stack(facts, 1).astype(np.float32)


def judge(facts: np.ndarray) -> np.ndarray:
    """How sure the trained forest is that each candidate is a cut, 0 to 1."""
    model = np.load(MODEL)
    feature, limit, left, right, value = (
        model[k] for k in ("feature", "limit", "left", "right", "value")
    )
    score = np.zeros(len(facts))
    rows = np.arange(len(facts))
    for root in model["roots"]:
        node = np.full(len(facts), root)
        while (inner := left[node] > 0).any():
            below = facts[rows, feature[node]] <= limit[node]
            node = np.where(inner, root + np.where(below, left[node], right[node]), node)
        score += value[node]
    return score / len(model["roots"])


def pick(frames: np.ndarray, scores: np.ndarray, min_score: float = MIN_SCORE) -> list[int]:
    """Indexes of the best candidates that are not too close to a better one."""
    chosen: list[int] = []
    for i in np.argsort(-scores):
        if scores[i] < min_score:
            break
        if all(abs(frames[i] - frames[j]) > MIN_GAP for j in chosen):
            chosen.append(int(i))
    return sorted(chosen)


def find_cuts(frames: np.ndarray, fps: float) -> list[dict]:
    at, facts = candidates(frames)
    if not len(at):
        return []
    scores = judge(facts)
    return [
        {"time": round(float(at[i]) / fps, 3), "score": round(float(scores[i]), 2)}
        for i in pick(at, scores)
    ]
