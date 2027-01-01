"""Search in what the pictures show, with words in any language or with another picture.

SigLIP 2 turns pictures and words into directions that point the same way when they match.
Pictures are done once per tape by `videocatalog look`, which needs the `ai` extra. Words are
done by the server, with a small version of the same model.
"""

import io
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np

from .arrays import load_arrays

PICTURE_MODEL = "google/siglip2-so400m-patch14-224"
WORD_MODEL = "onnx-community/siglip2-so400m-patch14-224-ONNX"
EVERY_SECS = 3
BATCH = 64
MAX_HITS = 200
SAME_SCENE_SECS = 10

# What makes a good picture to represent a clip, and what does not.
LOVELY = "a sharp photo of people smiling at the camera"
DULL = "a blurry photo of nothing"

THEMES = {
    "Snow": "people playing in the snow",
    "By the water": "people swimming at the beach",
    "Boats": "a boat at sea",
    "Christmas": "a christmas tree with presents",
    "Birthday cake": "a birthday cake with candles",
    "Babies": "a baby",
    "Animals": "a dog, a cat or a farm animal",
    "Parades and flags": "a parade with norwegian flags",
    "Dinner table": "people eating around a dinner table",
    "On wheels": "a child riding a bicycle",
    "Cars": "an old car on the road",
    "Music": "someone playing a musical instrument",
    "On stage": "children performing on a stage",
    "In the air": "view from an airplane window",
    "Mountains": "a mountain landscape",
    "Garden": "flowers in a garden",
    "Fire and candles": "a bonfire at night",
    "City trips": "tourists in a city with old buildings",
}


class PictureReader:
    def __init__(self) -> None:
        import torch
        from transformers import AutoModel, AutoProcessor

        self.device = "cuda:0" if torch.cuda.is_available() else "cpu"
        if torch.backends.mps.is_available():
            self.device = "mps"
        self.dtype = torch.float32 if self.device == "cpu" else torch.float16
        model = AutoModel.from_pretrained(PICTURE_MODEL, dtype=self.dtype)
        self.model = model.to(self.device).eval()
        self.processor = AutoProcessor.from_pretrained(PICTURE_MODEL, backend="torchvision")

    def read(self, pictures: list[bytes]) -> np.ndarray:
        import torch
        from PIL import Image

        images = [Image.open(io.BytesIO(p)).convert("RGB") for p in pictures]
        pixels = self.processor(images=images, return_tensors="pt")["pixel_values"]
        with torch.inference_mode():
            found = self.model.get_image_features(pixel_values=pixels.to(self.device, self.dtype))
        vectors = getattr(found, "pooler_output", found).float()
        return torch.nn.functional.normalize(vectors, dim=-1).cpu().numpy().astype(np.float16)


def look(picture_at: Callable[[float], bytes | None], duration: float, target: Path) -> int:
    """Write looks.npz for a tape. Returns how many pictures it has."""
    times, vectors, batch = [], [], []
    for time in np.arange(EVERY_SECS / 2, duration, EVERY_SECS):
        if picture := picture_at(float(time)):
            times.append(time)
            batch.append(picture)
        if len(batch) == BATCH:
            vectors.append(_reader().read(batch))
            batch = []
    if batch:
        vectors.append(_reader().read(batch))
    if not vectors:
        return 0
    save_looks(target, np.array(times, np.float32), np.concatenate(vectors))
    return len(times)


def save_looks(target: Path, times: np.ndarray, vectors: np.ndarray) -> None:
    words = _word_reader()
    lovely = vectors.astype(np.float32) @ (words.read(LOVELY) - words.read(DULL))
    tmp = target / "looks.tmp.npz"
    np.savez(tmp, times=times, vectors=vectors, lovely=lovely)
    tmp.replace(target / "looks.npz")


@lru_cache
def _reader() -> PictureReader:
    return PictureReader()


class WordReader:
    def __init__(self) -> None:
        import onnxruntime
        from huggingface_hub import hf_hub_download
        from tokenizers import Tokenizer

        model = hf_hub_download(WORD_MODEL, "onnx/text_model_q4f16.onnx")
        options = onnxruntime.SessionOptions()
        # Its full optimization fails on this half-precision model.
        options.graph_optimization_level = onnxruntime.GraphOptimizationLevel.ORT_ENABLE_BASIC
        self.session = onnxruntime.InferenceSession(model, options)
        self.tokenizer = Tokenizer.from_file(hf_hub_download(WORD_MODEL, "tokenizer.json"))
        self.tokenizer.enable_truncation(64)
        self.tokenizer.enable_padding(length=64, pad_id=0)

    def read(self, text: str) -> np.ndarray:
        ids = np.array([self.tokenizer.encode(text.lower()).ids], np.int64)
        vector = np.asarray(self.session.run(["pooler_output"], {"input_ids": ids})[0])[0]
        return (vector / np.linalg.norm(vector)).astype(np.float32)


_loading = threading.Lock()


@lru_cache
def _one_word_reader() -> WordReader:
    return WordReader()


def _word_reader() -> WordReader:
    with _loading:
        return _one_word_reader()


@dataclass
class LookIndex:
    data_dir: Path
    _tapes: dict[str, tuple[int, np.ndarray, np.ndarray]] = field(default_factory=dict)
    _words: dict[str, np.ndarray] = field(default_factory=dict)

    def _load(self) -> dict[str, tuple[int, np.ndarray, np.ndarray]]:
        with _loading:
            stamps = {p: p.stat().st_mtime_ns for p in sorted(self.data_dir.glob("*/looks.npz"))}
            new = [p for p, s in stamps.items() if self._tapes.get(p.parent.name, (0,))[0] != s]
            if new:
                # Another search may still be using the old ones.
                self._tapes = self._tapes | {
                    p.parent.name: (stamps[p], saved["times"], saved["vectors"].astype(np.float32))
                    for p, saved in load_arrays(new)
                }
            return self._tapes

    def _best(self, vector: np.ndarray, limit: int) -> list[dict]:
        tapes = self._load()
        if not tapes:
            return []
        scores = {name: vectors @ vector for name, (_, _, vectors) in tapes.items()}
        every = np.concatenate(list(scores.values()))
        # Few pictures match any one thing, so real matches stand out from the rest.
        enough = max(every.mean() + 3 * every.std(), every.max() * 0.7)
        found = [
            (float(score), name, float(tapes[name][1][i]))
            for name, tape_scores in scores.items()
            for i, score in enumerate(tape_scores)
            if score >= enough
        ]
        hits: list[dict] = []
        for score, name, time in sorted(found, reverse=True):
            seen = any(h["tape"] == name and abs(h["time"] - time) < SAME_SCENE_SECS for h in hits)
            if not seen:
                hits.append({"tape": name, "time": time, "score": round(score, 3)})
            if len(hits) == limit:
                break
        return hits

    def search(self, words: str, limit: int = MAX_HITS) -> list[dict]:
        if not self._load():
            return []
        if words not in self._words:
            self._words[words] = _word_reader().read(words)
        return self._best(self._words[words], limit)

    def similar(self, tape: str, time: float) -> list[dict]:
        """Scenes that look like the one at a time on a tape."""
        loaded = self._load().get(tape)
        if not loaded:
            return []
        _, times, vectors = loaded
        return self._best(vectors[np.abs(times - time).argmin()], MAX_HITS)

    def themes(self) -> list[dict]:
        found = ((name, self.search(words)) for name, words in THEMES.items())
        return [{"name": name, "hits": hits} for name, hits in found if hits]
