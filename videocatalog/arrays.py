"""Reading saved arrays for many tapes."""

import io
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np


def load_arrays(paths: list[Path]) -> list[tuple[Path, np.lib.npyio.NpzFile]]:
    """Each file whole and many at a time, since a network drive is slow to answer."""
    with ThreadPoolExecutor(16) as pool:
        files = pool.map(Path.read_bytes, paths)
        return [(p, np.load(io.BytesIO(f))) for p, f in zip(paths, files, strict=True)]
