"""Find faces on whole tapes, so that a person can be named once and found everywhere.

Everything runs locally with AuraFace. One appearance is one person followed through a scene. It
keeps their best picture and one vector, and vectors of the same person point the same way.
"""

import io
import os
import subprocess
import zipfile
from collections import deque
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

import numpy as np
from PIL import Image

MODEL = "fal/AuraFace-v1"
WIDTH, HEIGHT = 768, 576
CROP = 160
MIN_SCORE = 0.6
MIN_SIZE = 40  # pixels across a face
OVERLAP = 0.4
SAME_FACE = 0.35  # in frames right after each other
GAP_SECS = 3
STRIDES = (8, 16, 32)

# Where eyes, nose and mouth should be in the 112x112 picture that the model reads.
LANDMARKS = np.array(
    [
        [38.2946, 51.6963],
        [73.5318, 51.5014],
        [56.0252, 71.7366],
        [41.5493, 92.3655],
        [70.7299, 92.2041],
    ]
)


@dataclass
class Face:
    box: np.ndarray  # left, top, right, bottom
    score: float
    points: np.ndarray
    vector: np.ndarray = field(default_factory=lambda: np.zeros(512, np.float32))

    @property
    def size(self) -> float:
        return float(min(self.box[2] - self.box[0], self.box[3] - self.box[1]))

    @property
    def quality(self) -> float:
        """Large, clear faces that look towards the camera are best."""
        eyes = self.points[1] - self.points[0]
        nose = self.points[2] - self.points[:2].mean(0)
        frontal = 1 - min(1, abs(nose[0] / (abs(eyes[0]) + 1)) * 1.5)
        return self.score * min(self.size, 200) * (0.3 + frontal)


@dataclass
class Appearance:
    start: float
    end: float
    best: Face
    best_time: float
    crop: bytes
    total: np.ndarray
    last: Face


def read_frames(path: Path) -> Iterator[np.ndarray]:
    """One full-size picture for every second."""
    fit = f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease:reset_sar=1"
    view = f"fps=1,scale=iw*sar:ih,{fit},pad={WIDTH}:{HEIGHT}:-1:-1,format=rgb24"
    cmd = ["ffmpeg", "-v", "error", "-hwaccel", "auto", "-i", str(path), "-an", "-vf", view]
    process = subprocess.Popen([*cmd, "-f", "rawvideo", "pipe:1"], stdout=subprocess.PIPE)
    assert process.stdout
    while data := process.stdout.read(WIDTH * HEIGHT * 3):
        yield np.frombuffer(data, np.uint8).reshape(HEIGHT, WIDTH, 3)
    if process.wait():
        raise RuntimeError(f"ffmpeg could not read {path}")


def _ahead(frames: Iterator[np.ndarray]) -> Iterator[np.ndarray]:
    """Keep reading while faces are being found."""
    with ThreadPoolExecutor(1) as pool:
        waiting = deque(pool.submit(lambda: next(frames, None)) for _ in range(60))
        while (frame := waiting.popleft().result()) is not None:
            waiting.append(pool.submit(lambda: next(frames, None)))
            yield frame


def _overlap(box: np.ndarray, boxes: np.ndarray) -> np.ndarray:
    low, high = np.maximum(box[:2], boxes[:, :2]), np.minimum(box[2:], boxes[:, 2:])
    shared = np.clip(high - low, 0, None).prod(1)
    return shared / ((box[2:] - box[:2]).prod() + (boxes[:, 2:] - boxes[:, :2]).prod(1) - shared)


def _align(picture: Image.Image, points: np.ndarray) -> Image.Image:
    """Turn and scale so that eyes, nose and mouth end up at LANDMARKS."""
    # Solve for the turn, scale and shift that take LANDMARKS back to the points.
    x, y = LANDMARKS.T
    one, zero = np.ones(5), np.zeros(5)
    system = np.concatenate([np.stack([x, -y, one, zero], 1), np.stack([y, x, zero, one], 1)])
    a, b, dx, dy = np.linalg.lstsq(system, points.T.reshape(-1), rcond=None)[0]
    return picture.transform(
        (112, 112), Image.Transform.AFFINE, (a, -b, dx, b, a, dy), Image.Resampling.BICUBIC
    )


class FaceReader:
    @cached_property
    def _finder(self):
        return self._session("scrfd_10g_bnkps.onnx", gpu_on_mac=False)

    @cached_property
    def _namer(self):
        return self._session("glintr100.onnx", gpu_on_mac=True)

    @staticmethod
    def _session(name: str, gpu_on_mac: bool):
        import onnxruntime
        from huggingface_hub import hf_hub_download

        on_mac = (
            "CoreMLExecutionProvider",
            {"ModelFormat": "MLProgram", "MLComputeUnits": "CPUAndGPU"},
        )
        wanted = {"CUDAExecutionProvider": "CUDAExecutionProvider"}
        if gpu_on_mac:
            wanted["CoreMLExecutionProvider"] = on_mac
        usable = [wanted[p] for p in onnxruntime.get_available_providers() if p in wanted]
        options = onnxruntime.SessionOptions()
        options.log_severity_level = 3  # it warns about every picture that is not 640x640
        options.intra_op_num_threads = min(6, os.cpu_count() or 1)  # more hardly helps
        options.add_free_dimension_override_by_name("None", 1)
        path = hf_hub_download(MODEL, name)
        return onnxruntime.InferenceSession(path, options, [*usable, "CPUExecutionProvider"])

    def find(self, frame: np.ndarray) -> list[Face]:
        pixels = (frame.astype(np.float32).transpose(2, 0, 1)[None] - 127.5) / 128
        out = self._finder.run(None, {"input.1": pixels})
        faces = []
        for i, stride in enumerate(STRIDES):
            scores, sides, points = out[i][:, 0], out[i + 3] * stride, out[i + 6] * stride
            for n in np.flatnonzero(scores >= MIN_SCORE):
                row, column = divmod(n // 2, WIDTH // stride)
                center = np.array([column, row], np.float32) * stride
                box = np.concatenate([center - sides[n, :2], center + sides[n, 2:]])
                face = Face(box, float(scores[n]), points[n].reshape(5, 2) + center)
                if face.size >= MIN_SIZE:
                    faces.append(face)
        kept: list[Face] = []
        for face in sorted(faces, key=lambda f: -f.score):
            if not kept or _overlap(face.box, np.stack([k.box for k in kept])).max() < OVERLAP:
                kept.append(face)
        return kept

    def recognize(self, frame: np.ndarray, faces: list[Face]) -> None:
        picture = Image.fromarray(frame)
        for face in faces:
            pixels = np.asarray(_align(picture, face.points), np.float32).transpose(2, 0, 1)[None]
            vector = self._namer.run(None, {"data": (pixels - 127.5) / 127.5})[0][0]
            face.vector = vector / np.linalg.norm(vector)


def _crop(frame: np.ndarray, face: Face) -> bytes:
    """The face with some room around it, moved to stay inside the frame."""
    size = min(max(face.box[2:] - face.box[:2]) * 1.6, HEIGHT)
    corner = np.clip((face.box[:2] + face.box[2:] - size) / 2, 0, (WIDTH - size, HEIGHT - size))
    area = tuple(np.concatenate([corner, corner + size]).round().astype(int).tolist())
    image = io.BytesIO()
    Image.fromarray(frame).crop(area).resize((CROP, CROP)).save(image, "WEBP", quality=75)
    return image.getvalue()


def _clearness(crop: bytes) -> float:
    """Faces in the dark all look the same, so they should not count for much."""
    middle = CROP // 4
    area = (middle, middle, CROP - middle, CROP - middle)
    light = np.asarray(Image.open(io.BytesIO(crop)).convert("L").crop(area), np.float32)
    return float(np.clip(light.std() / 30, 0, 1) * np.clip(light.mean() / 60, 0, 1))


def follow(frames: Iterator[np.ndarray], reader: FaceReader) -> list[Appearance]:
    """Join faces in nearby frames into appearances."""
    done: list[Appearance] = []
    active: list[Appearance] = []
    for second, frame in enumerate(frames):
        time = second + 0.5
        done += [a for a in active if time - a.end > GAP_SECS]
        active = [a for a in active if time - a.end <= GAP_SECS]
        faces = reader.find(frame)
        if not faces:
            continue
        reader.recognize(frame, faces)
        free = list(active)
        for face in faces:
            alike = [float(a.last.vector @ face.vector) for a in free]
            if alike and max(alike) >= SAME_FACE:
                found = free.pop(int(np.argmax(alike)))
                found.end, found.last = time, face
                found.total = found.total + face.vector * face.quality
                if face.quality > found.best.quality:
                    found.best, found.best_time, found.crop = face, time, _crop(frame, face)
            else:
                total = face.vector * face.quality
                active.append(Appearance(time, time, face, time, _crop(frame, face), total, face))
    return done + active


def find_faces(path: Path, target: Path, reader: FaceReader) -> int:
    """Write faces.npz and faces.zip for a tape. Returns the number of appearances."""
    found = sorted(follow(_ahead(read_frames(path)), reader), key=lambda a: a.start)
    vectors = np.array([a.total / np.linalg.norm(a.total) for a in found], np.float32)
    pictures, data = target / "faces.zip.tmp", target / "faces.tmp.npz"
    with zipfile.ZipFile(pictures, "w") as z:
        for i, a in enumerate(found):
            z.writestr(f"{i}.webp", a.crop)
    np.savez(
        data,
        spans=np.array([(a.start, a.end) for a in found], np.float32).reshape(-1, 2),
        best=np.array([a.best_time for a in found], np.float32),
        quality=np.array([a.best.quality * _clearness(a.crop) for a in found], np.float32),
        vectors=vectors.reshape(-1, 512).astype(np.float16),
    )
    pictures.replace(target / "faces.zip")
    data.replace(target / "faces.npz")
    return len(found)
