"""Every clip as a file in a folder, for use outside the app.

File names start with the tape and the time. That is how a clip is found again when its name,
date or folder changes, so its file is moved instead of made anew.
"""

import re
import threading
import unicodedata
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import BaseModel, Field

from .clipfiles import clip_name

NOT_USED = "Not in use"
_TIME = r"\d\dh\d\dm\d\d\.\d\ds"
OURS = re.compile(rf"(.+_{_TIME}-{_TIME})( .*)?\.mp4")


class FolderFile(BaseModel):
    """Where the app wants a clip."""

    folders: list[str] = Field(min_length=1, max_length=4)
    tape: str = Field(pattern=r"^[^/\\]+$")
    start: float = Field(ge=0)
    end: float
    title: str | None = None


class Progress(BaseModel):
    running: bool = False
    done: int = 0
    total: int = 0
    failed: int = 0


def safe(name: str) -> str:
    """A name that Windows, macOS and Linux all accept."""
    name = re.sub(r'[/\\:*?"<>|\x00-\x1f]', "-", unicodedata.normalize("NFC", name))
    return name.strip(" .")[:100].strip(" .") or "Untitled"


def arrange(root: Path, wanted: dict[str, Path]) -> list[str]:
    """Move the files that are in the wrong place, and say which ones are missing.

    Nothing is deleted. Files that no clip needs any more end up in a folder of their own,
    and files that were not made here are left alone.
    """
    have: dict[str, list[Path]] = {}
    for path in root.rglob("*.mp4"):
        if match := OURS.fullmatch(path.name):
            have.setdefault(match[1], []).append(path)
    for key, paths in have.items():
        target = wanted.get(key, root / NOT_USED / paths[0].name)
        if target.exists():
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        paths[0].rename(target)
        for folder in paths[0].parents:
            if folder == root or any(folder.iterdir()):
                break
            folder.rmdir()
    return [key for key, path in wanted.items() if not path.exists()]


@dataclass
class Folders:
    root: Path
    make: Callable[[FolderFile, Path], None]  # write the file for a clip
    progress: Progress = field(default_factory=Progress)
    _stop: threading.Event = field(default_factory=threading.Event)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def start(self, files: list[FolderFile]) -> bool:
        """Begin in the background, unless it is already going."""
        with self._lock:
            if self.progress.running:
                return False
            self.progress = Progress(running=True, total=len(files))
            self._stop.clear()
        threading.Thread(target=self._run, args=(files,), daemon=True).start()
        return True

    def stop(self) -> None:
        self._stop.set()

    def _run(self, files: list[FolderFile]) -> None:
        progress = self.progress
        try:
            clips = {clip_name(f.tape, f.start, f.end).removesuffix(".mp4"): f for f in files}
            wanted = {
                key: self.root.joinpath(*map(safe, f.folders))
                / (f"{key} {safe(f.title)}.mp4" if f.title else f"{key}.mp4")
                for key, f in clips.items()
            }
            for part in self.root.glob(".*.part.mp4"):  # from a run that was cut short
                part.unlink()
            missing = arrange(self.root, wanted)
            progress.total = len(wanted)
            progress.done = len(wanted) - len(missing)

            def add(key: str) -> None:
                if self._stop.is_set():
                    return
                part = self.root / f".{key}.part.mp4"
                try:
                    self.make(clips[key], part)
                    wanted[key].parent.mkdir(parents=True, exist_ok=True)
                    part.replace(wanted[key])
                    made = True
                except Exception:
                    part.unlink(missing_ok=True)
                    made = False
                with self._lock:
                    progress.done += made
                    progress.failed += not made

            with ThreadPoolExecutor(4) as pool:
                list(pool.map(add, missing))
        except OSError:
            progress.failed = progress.total - progress.done
        finally:
            progress.running = False
