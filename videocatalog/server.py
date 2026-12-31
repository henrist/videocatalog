"""The catalog's HTTP API, plus the web app and media files."""

import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from .catalog import Tape, load_tape
from .edits import Edits, StaleEditsError, save_edits
from .looks import LookIndex
from .people import FaceRef, Group, PeopleIndex
from .pictures import read_picture, read_zipped
from .search import TranscriptIndex

WEB_DIR = Path(__file__).parent / "web"
CACHE = {"Cache-Control": "private, max-age=2592000"}
MAX_EXPORT_SECS = 3 * 3600


@dataclass
class Config:
    output_dir: Path  # clips and thumbnails, only read
    data_dir: Path  # edits and everything derived
    tapes_dir: Path | None = None  # one MP4 per tape


@dataclass
class Library:
    """Tapes kept in memory, re-read only when their files change."""

    config: Config
    _tapes: dict[str, tuple[tuple, Tape]] = field(default_factory=dict)
    _videos: dict[str, Path] | None = None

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
        names = ("splits", "cuts", "clock", "edits", "info", "transcript")
        files = [tape_dir / f"{n}.json" for n in names]
        files += [tape_dir / "looks.npz", tape_dir / "pictures.zip"]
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
        tapes = []
        for d in sorted(self.config.data_dir.iterdir()):
            if d.is_dir():
                try:
                    tapes.append(self.get(d.name))
                except HTTPException:
                    continue
        return tapes


class FacesRequest(BaseModel):
    name: str = Field(default="", max_length=80)
    faces: list[FaceRef] = Field(min_length=1, max_length=500)


class ExportRequest(BaseModel):
    tape: str
    start: float = Field(ge=0)
    end: float


def create_app(config: Config) -> FastAPI:
    app = FastAPI(title="Video Catalog")
    app.add_middleware(GZipMiddleware, minimum_size=2000)  # ty: ignore[invalid-argument-type]
    library = Library(config)
    transcripts = TranscriptIndex(config.data_dir)
    looks = LookIndex(config.data_dir)
    people = PeopleIndex(config.data_dir)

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

    @app.post("/api/people/{action}")
    def change_people(
        action: Literal["name", "reject", "ignore"], req: FacesRequest
    ) -> list[Group]:
        if action == "ignore":
            return people.ignore(req.faces)
        if not req.name.strip():
            raise HTTPException(400, "A name is needed")
        change = people.name if action == "name" else people.reject
        return change(req.name.strip(), req.faces)

    @app.post("/api/export")
    def export(req: ExportRequest) -> Response:
        """One MP4 for any stretch of tape, for sending to others."""
        library.get(req.tape)
        source = library.videos.get(req.tape)
        length = req.end - req.start
        if not source or not 0 < length <= MAX_EXPORT_SECS:
            raise HTTPException(400, "Cannot export this stretch")
        exports = config.data_dir / req.tape / "exports"
        exports.mkdir(exist_ok=True)
        path = exports / f"{req.start:.2f}-{req.end:.2f}.mp4"
        if not path.exists():
            with tempfile.TemporaryDirectory(dir=exports) as tmp:
                out = Path(tmp) / "clip.mp4"
                cmd = ["ffmpeg", "-v", "error", "-ss", str(req.start), "-i", str(source)]
                cmd += ["-t", str(length), "-c:v", "libx264", "-preset", "veryfast", "-crf", "21"]
                cmd += ["-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k"]
                cmd += ["-movflags", "+faststart", str(out)]
                result = subprocess.run(cmd, capture_output=True, text=True)
                if result.returncode:
                    raise HTTPException(500, "Export failed")
                out.rename(path)
        return FileResponse(path, media_type="video/mp4", filename=f"{req.tape}.mp4")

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
        return media(config.output_dir / tape_id, name)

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


def run_server(config: Config, host: str = "127.0.0.1", port: int = 8000) -> None:
    import uvicorn

    print(f"Serving catalog at http://{host}:{port}")
    uvicorn.run(create_app(config), host=host, port=port, log_level="warning")
