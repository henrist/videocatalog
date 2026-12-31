# AGENTS.md

Guidance for coding agents working in this repository.

If `CLAUDE.local.md` exists, read it too: machine-specific context, never committed.

## Commands

```bash
uv sync                                    # Install dependencies
uv run videocatalog process video.avi      # Process video (outputs to ./output)
uv run videocatalog serve                  # Start the web app
pnpm --dir web build                       # Build the web app into videocatalog/web
pnpm --dir web dev                         # Web app with live reload, needs serve on port 8000
```

**Docs:** CLI options documented in README.md - update when changing arguments.

## After Code Changes

Always run before committing:

```bash
uv run ruff format . && uv run ruff check . && uv run ty check && uv run pytest --ignore tests/test_scene_splits.py
pnpm --dir web check   # after changes in web/
```

## Architecture

Video processing pipeline that splits recordings at detected boundaries and serves them in a web app for browsing and editing.

**Core flow:** `cli.py` → `detection.py` → `splitting.py` → `thumbnails.py`. `transcription.py` works on whole tapes on its own. `server.py` serves the result.

- **cli.py**: Subcommand parsing (process, serve, preprocess, transcribe)
- **analysis.py**: One pass over a whole tape: cuts and a picture for every second
- **cuts.py**: Finds cuts from tiny frames. `cuts_model.npz` is trained by `scripts/train_cuts.py`
- **pictures.py**: The picture for a time on a tape
- **detection.py**: Older detection used by `process`: scene/black/audio detection, verification, find_cuts, detect_cuts
- **dvclock.py**: Exact recording starts and dates from the clock in DV files (stdlib only, runs next to the files)
- **splitting.py**: Split video at detected cut boundaries
- **thumbnails.py**: Thumbnail and sprite generation
- **transcription.py**: Speech on a whole tape: find speech, recognize it in pieces of up to 15 s, listen again where there is little text. Name hints were tried and dropped: the model invents them
- **preprocess.py**: DV file preprocessing (deinterlace, convert to MP4)
- **processing.py**: process_clips orchestration and convert_to_mp4
- **utils.py**: Shared utilities (run_ffmpeg, get_video_duration, format_*)
- **edits.py**: Hand-made edits per tape, tied to time rather than clips. Also converts the old format
- **catalog.py**: Combines detected cuts, edits and known dates into the library
- **spoken.py**: Dates people say while filming, with misheard years corrected
- **search.py**: Search in transcripts
- **looks.py**: Search in what pictures show (SigLIP 2), scenes that look alike, and the themes on the home page
- **clipfiles.py**: Makes one MP4 for any stretch of a tape
- **faces.py**: Finds faces on whole tapes (AuraFace) and follows them through a scene
- **people.py**: Sorts faces into named people and groups that need a name
- **server.py**: FastAPI: library, edits, search, export and media. Serves the built web app
- **web/**: The app (React, TypeScript, Vite). `model.ts` derives everything browsable from the library, `store.ts` holds state and saves edits
- **models.py**: Pydantic models for all data structures (clips, metadata, user edits, cut candidates)

**Data flow:**
1. Detection phase: FFmpeg analyzes video for scene changes, black frames, audio level changes
2. `CutCandidate` scoring combines signals to find recording boundaries
3. Split phase: FFmpeg segments video at cut points, converts to MP4
4. Transcription: writes `transcript.json` per tape (Norwegian hardcoded)
5. Serving: the app loads the whole library once and filters it in the browser

**Output structure:**
```
output_dir/
└── video_name/
    ├── metadata.json      # ClipInfo list
    ├── splits.json        # Detected cuts
    ├── cuts.json         # Cuts from `analyze`, replacing those in splits.json
    ├── pictures.zip      # One picture per second
    ├── edits.json         # Names, tags, dates, corrected cuts
    ├── thumbs/
    ├── transcript.json    # What is said
    └── *.mp4
```

**Parallelization:** Uses ThreadPoolExecutor for FFmpeg operations.
