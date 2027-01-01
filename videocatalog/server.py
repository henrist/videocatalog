"""The catalog's HTTP API, plus the web app and media files."""

import shutil
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .catalog import Tape, load_tape
from .clipfiles import CLIPS_DIR, cut, make_clip
from .edits import Edits, StaleEditsError, save_edits
from .folders import FolderFile, Folders, Progress
from .loginproxy import LoginProxy
from .looks import LookIndex
from .people import Answer, Change, Group, OutdatedError, PeopleIndex
from .pictures import read_picture, read_zipped
from .said import LineChangedError, Question, Said, add_said, undo_said
from .search import TranscriptIndex

WEB_DIR = Path(__file__).parent / "web"
CACHE = {"Cache-Control": "private, max-age=2592000"}
MAX_EXPORT_SECS = 3 * 3600


@dataclass
class Config:
    output_dir: Path  # clips and thumbnails, only read
    data_dir: Path  # edits and everything derived
    tapes_dir: Path | None = None  # one MP4 per tape
    folders_dir: Path | None = None  # where to keep clips as files in folders


@dataclass
class Library:
    """Tapes kept in memory, re-read only when their files change."""

    config: Config
    _tapes: dict[str, tuple[tuple, Tape]] = field(default_factory=dict)
    _videos: dict[str, Path] | None = None
    _reading: threading.Lock = field(default_factory=threading.Lock)

    @property
    def videos(self) -> dict[str, Path]:
        if self._videos is None:
            root = self.config.tapes_dir
            self._videos = {p.stem: p for p in root.rglob("*.mp4")} if root else {}
        return self._videos

    def get(self, tape_id: str) -> Tape:
        tape_dir = self.config.data_dir / tape_id
        if tape_dir.parent != self.config.data_dir or not tape_dir.is_dir():
            raise HTTPException(404, "Unknown tape")
        names = ("splits", "cuts", "clock", "stamps", "edits", "info", "transcript", "said")
        files = [tape_dir / f"{n}.json" for n in names]
        files += [tape_dir / "looks.npz", tape_dir / "pictures.zip", tape_dir / CLIPS_DIR]
        stamp = tuple(f.stat().st_mtime_ns if f.exists() else 0 for f in files)
        cached = self._tapes.get(tape_id)
        if cached and cached[0] == stamp:
            return cached[1]
        tape = load_tape(tape_dir)
        if not tape:
            raise HTTPException(404, "Unknown tape")
        tape.video = tape_id in self.videos
        self._tapes[tape_id] = (stamp, tape)
        return tape

    def all(self) -> list[Tape]:
        def read(tape_id: str) -> Tape | None:
            try:
                return self.get(tape_id)
            except HTTPException:
                return None

        # The files may be on a network drive, where most of the time goes to waiting.
        with self._reading, ThreadPoolExecutor(16) as pool:
            _ = self.videos  # found once here, and not by each reader
            names = sorted(d.name for d in self.config.data_dir.iterdir() if d.is_dir())
            return [tape for tape in pool.map(read, names) if tape]

    def write_clip(self, clip: FolderFile, out: Path) -> None:
        """Copy the ready-made file, or cut it from the tape."""
        fits = (
            c.file for c in self.get(clip.tape).clips if (c.start, c.end) == (clip.start, clip.end)
        )
        if name := next(fits, None):
            made = self.config.data_dir / clip.tape / CLIPS_DIR / name
            ready = made if made.is_file() else self.config.output_dir / clip.tape / name
            if ready.is_file():
                shutil.copyfile(ready, out)
                return
        cut(self.videos[clip.tape], out, [(clip.start, clip.end)])


class ExportRequest(BaseModel):
    tape: str
    parts: list[tuple[float, float]] = Field(min_length=1, max_length=50)


def create_app(config: Config) -> FastAPI:
    app = FastAPI(title="Video Catalog")
    app.add_middleware(GZipMiddleware, minimum_size=2000)
    library = Library(config)
    transcripts = TranscriptIndex(config.data_dir)
    looks = LookIndex(config.data_dir)
    people = PeopleIndex(config.data_dir)
    # These take a while with many tapes, so have them ready before someone asks.
    for prepare in (library.all, people.groups, looks.themes):
        threading.Thread(target=prepare, daemon=True).start()

    @app.get("/api/library")
    def get_library() -> list[Tape]:
        return library.all()

    @app.get("/api/tapes/{tape_id}")
    def get_tape(tape_id: str) -> Tape:
        return library.get(tape_id)

    @app.put("/api/tapes/{tape_id}/edits")
    def put_edits(tape_id: str, edits: Edits) -> Tape:
        library.get(tape_id)
        try:
            save_edits(config.data_dir / tape_id, edits)
        except StaleEditsError:
            raise HTTPException(409, "This tape was changed somewhere else") from None
        return library.get(tape_id)

    @app.get("/api/tapes/{tape_id}/transcript")
    def get_transcript(tape_id: str) -> list[dict]:
        library.get(tape_id)
        return transcripts.lines(tape_id)

    @app.post("/api/tapes/{tape_id}/said")
    def correct_transcript(tape_id: str, said: Said) -> list[dict]:
        library.get(tape_id)
        try:
            add_said(config.data_dir / tape_id, said)
        except LineChangedError:
            raise HTTPException(409, "This line has changed") from None
        return transcripts.lines(tape_id)

    @app.post("/api/tapes/{tape_id}/said/undo")
    def undo_correction(tape_id: str, said: Said) -> list[dict]:
        library.get(tape_id)
        undo_said(config.data_dir / tape_id, said)
        return transcripts.lines(tape_id)

    @app.get("/api/questions")
    def get_questions() -> list[Question]:
        return transcripts.questions()

    @app.get("/api/search")
    def search(q: str = Query(min_length=2, max_length=200)) -> list[dict]:
        return transcripts.search(q)

    @app.get("/api/looks")
    def search_looks(q: str = Query(min_length=2, max_length=200)) -> list[dict]:
        return looks.search(q)

    @app.get("/api/similar/{tape_id}")
    def similar(tape_id: str, time: float) -> list[dict]:
        return looks.similar(tape_id, time)

    @app.get("/api/themes")
    def themes() -> list[dict]:
        return looks.themes()

    @app.get("/api/people")
    def get_people() -> list[Group]:
        return people.groups()

    @app.post("/api/people")
    def change_people(changes: list[Change]) -> Answer:
        try:
            return people.apply(changes)
        except OutdatedError:
            raise HTTPException(409, "These faces were found anew. Please answer again.") from None

    @app.post("/api/people/undo/{answer}")
    def undo_people(answer: str) -> list[Group]:
        try:
            return people.undo(answer)
        except OutdatedError:
            raise HTTPException(409, "Something else was saved after this.") from None

    @app.post("/api/export")
    def export(req: ExportRequest) -> Response:
        """One MP4 for any stretches of a tape, for sending to others."""
        library.get(req.tape)
        source = library.videos.get(req.tape)
        ordered = all(0 <= a < b for a, b in req.parts)
        if not source or not ordered or sum(b - a for a, b in req.parts) > MAX_EXPORT_SECS:
            raise HTTPException(400, "Cannot export this stretch")
        try:
            path = make_clip(source, config.data_dir / req.tape, req.parts)
        except subprocess.CalledProcessError:
            raise HTTPException(500, "Export failed") from None
        return FileResponse(path, media_type="video/mp4", filename=path.name)

    folders = Folders(config.folders_dir, library.write_clip) if config.folders_dir else None

    @app.get("/api/folders")
    def folder_progress() -> Progress | None:
        return folders.progress if folders else None

    @app.post("/api/folders")
    def fill_folders(files: list[FolderFile]) -> Progress:
        if not folders or not folders.root.is_dir():
            raise HTTPException(400, "The place for the folders was not found")
        folders.start(files)
        return folders.progress

    @app.delete("/api/folders")
    def stop_folders() -> None:
        if folders:
            folders.stop()

    def media(root: Path, name: str) -> FileResponse:
        path = (root / name).resolve()
        if not path.is_relative_to(root.resolve()) or not path.is_file():
            raise HTTPException(404)
        return FileResponse(path, headers=CACHE)

    @app.get("/media/tapes/{tape_id}.mp4")
    def tape_video(tape_id: str) -> FileResponse:
        path = library.videos.get(tape_id)
        if not path:
            raise HTTPException(404)
        return FileResponse(path, headers=CACHE)

    @app.get("/media/clips/{tape_id}/{name}")
    def clip_video(tape_id: str, name: str) -> FileResponse:
        library.get(tape_id)
        made = config.data_dir / tape_id / CLIPS_DIR
        return media(made if (made / name).is_file() else config.output_dir / tape_id, name)

    @app.get("/media/pictures/{tape_id}/{time}.webp")
    def picture(tape_id: str, time: float) -> Response:
        library.get(tape_id)
        image = read_picture(config.data_dir / tape_id, config.output_dir / tape_id, time)
        if not image:
            raise HTTPException(404)
        return Response(image, media_type="image/webp", headers=CACHE)

    @app.get("/media/faces/{tape_id}/{number}.webp")
    def face(tape_id: str, number: int) -> Response:
        library.get(tape_id)
        image = read_zipped(config.data_dir / tape_id / "faces.zip", f"{number}.webp")
        if not image:
            raise HTTPException(404)
        return Response(image, media_type="image/webp", headers=CACHE)

    @app.get("/{path:path}")
    def web(path: str, request: Request) -> FileResponse:
        if path.startswith(("api/", "media/")):
            raise HTTPException(404)
        file = (WEB_DIR / path).resolve()
        if path and file.is_relative_to(WEB_DIR) and file.is_file():
            hashed = path.startswith("assets/")
            cache = "public, max-age=31536000, immutable" if hashed else "no-cache"
            return FileResponse(file, headers={"Cache-Control": cache})
        index = WEB_DIR / "index.html"
        if not index.exists():
            raise HTTPException(503, "The web app is not built. Run: pnpm --dir web build")
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return app


def run_server(
    config: Config, host: str = "127.0.0.1", port: int = 8000, proxy: LoginProxy | None = None
) -> None:
    import uvicorn

    app = create_app(config)
    if proxy:
        proxy.protect(app)
        host = "0.0.0.0"
        print(f"Serving catalog at https://{proxy.hostname} and http://localhost:{port}")
    else:
        print(f"Serving catalog at http://{host}:{port}")
    # Who is asking must be the real address, not what a header says.
    uvicorn.run(app, host=host, port=port, log_level="warning", proxy_headers=False)
