# videocatalog

Turn hours of old video camera footage into something you want to browse.

Detects where recordings start and stop, splits tapes into clips, transcribes speech, and serves a web app for exploring it all by year, event, person or what was said. The app installs on phones and computers, and you can name, tag, hide, cut and join clips while you watch.

## Preprocessing

The `preprocess` command converts source files to efficient H.264 MP4 for use with the main `process` command.

### Interlaced video (`--type dv`)

Applies yadif deinterlacing → H.264 CRF 18. Use for interlaced sources like DV captures.

### Progressive video (`--type film-scan`)

Re-encodes to H.264 CRF 18 without deinterlacing. Preserves original frame rate and resolution. Use for high-bitrate progressive sources like film scans.

## Tested Source Material

This tool was developed and tested with the following source material:

### DV captures

DV25-encoded AVI files (720×576 PAL, 25fps, ~29 Mbps, interlaced) digitized from VHS, Hi8, and MiniDV tapes. These analog/digital formats have different effective resolutions (~240-500 lines) but produce identical DV25 files when captured.

### Film scans

High-bitrate H.264 MP4 files (2540×1530, 50-75 Mbps, progressive) from 8mm (16 fps) and Super 8 (18 fps) film scanners.

## Requirements

- Python 3.12+ with ffmpeg installed
- [uv](https://docs.astral.sh/uv/) for dependency management

## Usage

```bash
# Install dependencies
uv sync

# Show available commands or help
uv run videocatalog -h

# Process a video file (outputs to ./output)
uv run videocatalog process video.avi

# Preprocess DV files (deinterlace, convert to MP4)
uv run videocatalog preprocess /path/to/dv --target-dir /path/to/mp4

# Find cuts and save pictures for whole tapes
uv run videocatalog analyze --tapes-dir /path/to/mp4

# Write down what is said, and make the pictures searchable
uv sync --extra ai
uv run videocatalog look
uv run videocatalog transcribe --tapes-dir /path/to/mp4

# Build the web app (once, and after changes in web/)
pnpm --dir web install && pnpm --dir web build

# Browse and edit
uv run videocatalog serve
open http://localhost:8000
```

### Subcommands

**`process INPUT`** - Find cuts, split into clips and make thumbnails
- `--output-dir` - Output directory (default: output)
- `--name` - Override output subdirectory name
- `--min-confidence N` - Minimum score for cut detection (default: 12)
- `--min-gap N` - Minimum seconds between cuts (default: 1)
- `--start N` / `--limit N` - Process subset of video
- `--dry-run` - Show detected cuts without splitting
- `--verbose` / `-v` - Show detailed detection info
- `--force` - Reprocess even if already processed
- `--workers N` - Parallel workers for ffmpeg (default: auto)

**`serve`** - Start the web app
- `--output-dir` - Clips and thumbnails, only read (default: output)
- `--data-dir` - Edits and derived data, one directory per tape (default: the output directory). To use another one, first copy every JSON file there from the output directory, or tapes are missing or show up without their cuts and edits
- `--tapes-dir` - One MP4 per tape. Needed to watch uncut tapes, play joined clips and export events
- `--folders-dir` - Where the app may save every clip that is not hidden as a file, like `1993/1993-06-18 Birthday/tape_00h01m10.00s-00h02m05.00s.mp4`. Start it at the bottom of the Tapes page. Do it again after changing names, dates or cuts: files are moved to their new folder, only new clips are made, and those no longer needed end up in `Not in use`. Nothing is deleted. Not available with `docker-serve.sh`
- `--host` / `--port` - Server bind options (default: 127.0.0.1:8000)
- `--login-proxy IP HOSTNAME PASSWORD_FILE` - Also let in a proxy that handles login

There is no login. To reach the app from elsewhere, put a proxy with a login in front, such as [oauth2-proxy](https://oauth2-proxy.github.io/oauth2-proxy/), and name it with `--login-proxy`. The server then listens on all addresses but answers only this machine and that proxy, which must send the password in the file with Basic auth.

**`preprocess INPUT --target-dir DIR`** - Convert DV/film scan files to MP4
- `--workers N` - Parallel workers (default: auto)
- `--type dv|film-scan` - Source type (default: auto-detect from extension)

**`analyze [TAPES...] --tapes-dir DIR`** - Find cuts and save a picture for every second, in one pass over each tape
- `--output-dir`, `--data-dir`, `--force` - as for `transcribe`

Clip files stay as they are. Clips whose cuts moved are played from the whole tape.

**`clips [TAPES...] --tapes-dir DIR`** - Make files for clips that have none, after new or corrected cuts
- `--output-dir`, `--data-dir` - as for `transcribe`

They end up in `clips/` in the data directory of the tape. No file is changed or removed. The app also makes a file when you send something that has none.

**`transcribe [TAPES...] --tapes-dir DIR`** - Write down what is said, tape by tape
- `--output-dir` - Output directory (default: output)
- `--data-dir` - Where to write transcripts (default: the output directory)
- `--force` - Redo tapes that have a transcript

It also finds when each word is said, so you can click a word and jump there. Transcripts from before that get the times added.

Speech is Norwegian: it uses [Nordlyd](https://huggingface.co/NbAiLab/nordlyd-asr-qwen1.7b-dec26preview) from the National Library of Norway (a preview release, 7 GB download). A GPU or an Apple Silicon Mac is recommended.

**`look [TAPES...]`** - Make what the pictures show searchable, in any language
- `--output-dir`, `--data-dir`, `--force` - as for `transcribe`

Use it after `analyze`. The words you search for are read by the server, which downloads a 0.8 GB model the first time.

**`stamps [TAPES...] --tapes-dir DIR`** - Read dates that the camera wrote into the picture
- `--output-dir`, `--data-dir`, `--force` - as for `transcribe`

Use it after `analyze`. Needs a Mac and `uv sync --extra ai`, since it uses the text reader in macOS.

**`faces [TAPES...] --tapes-dir DIR`** - Find faces, so that you can name people in the app
- `--output-dir`, `--data-dir`, `--force` - as for `transcribe`

Name someone once and the app finds them on the other tapes. Everything runs on your own machine, with [AuraFace](https://huggingface.co/fal/AuraFace-v1). Fastest with an NVIDIA GPU or on an Apple Silicon Mac.

## Docker

```bash
./scripts/docker-build.sh
./scripts/docker-run.sh --mount /path/to/videos -- process /path/to/videos/video.avi
./scripts/docker-serve.sh --output-dir output --tapes-dir tapes
```

`docker-serve.sh` only writes to the data directory. The other directories are mounted read-only. The image has no speech, picture or face models that need a GPU: run those commands with `uv run` instead.

## Data

Each tape has a directory in the data directory:

- `splits.json` - detected cuts, and the signals behind them
- `cuts.json` - cuts from `analyze`. These replace the ones in `splits.json`
- `pictures.zip` - a picture for every second
- `edits.json` - names, tags, dates and corrected cuts. Everything is tied to time on the tape, so it survives new cuts. Earlier versions are kept in `history/`
- `info.json` - optional: `label`, `format`, `date_from`, `date_to`, `duration`
- `clock.json` - optional: when each stretch was filmed, from the camera's clock. Make it from a DV file with `python3 videocatalog/dvclock.py tape.avi clock.json`
- `stamps.json` - optional: dates seen in the picture, with times
- `transcript.json` - optional: what is said, with times. Another program may improve it, and add `unsure` to a line (the numbers of the words that are probably wrong) and `ask`: a list of `{"at", "count", "end", "options"}`, for words in the line that the app should ask you about. `at` is the number of the first word, and `end` is when they have been said
- `said.json` - the lines you have corrected, with the lines they replace and when, so they survive a new transcript. It is never written by anything but the app
- `looks.npz` - optional: what the pictures show, for search
- `clips/` - files for clips that `process` did not make
- `faces.npz` and `faces.zip` - optional: faces, and a picture of each

`people.json`, next to the tapes, holds the names you have given to faces.

Older `user_edits.json` files are converted when first read, and never changed.

## Testing

`uv run pytest` covers edits, clips and the API with made-up data.

Regression tests validate the scene detection algorithm against known videos.

```bash
# Install dev dependencies
uv sync --extra dev

# Generate golden file from first 3 minutes of video (times in seconds)
uv run python -m tests.generate_golden recording.avi --start 0 --end 180

# Run tests
uv run pytest tests/ -v

# Quick check: only analyze first 2 minutes
VIDEOCATALOG_TEST_LIMIT=120 uv run pytest tests/ -v

# Use different video directory
VIDEOCATALOG_TEST_VIDEOS=/path/to/videos uv run pytest tests/ -v
```

Golden files in `tests/golden/` store expected cut times. Regenerate after intentional algorithm changes.
