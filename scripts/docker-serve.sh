#!/bin/bash
# docker-serve.sh [--output-dir DIR] [--data-dir DIR] [--tapes-dir DIR] [--cache-dir DIR] [--port N]
set -e
cd "$(dirname "$0")/.."

output="output"
data=""
tapes=""
cache="cache"
port="8000"

while [[ $# -gt 0 ]]; do
    case $1 in
        --output-dir) output="$2" ;;
        --data-dir) data="$2" ;;
        --tapes-dir) tapes="$2" ;;
        --cache-dir) cache="$2" ;;
        --port) port="$2" ;;
        *) echo "Unknown option: $1" >&2; exit 1 ;;
    esac
    shift 2
done

mkdir -p "$cache" "${data:-$output}"
output="$(realpath "$output")"
data="$(realpath "${data:-$output}")"

# Only edits and derived data are written, so everything else is mounted read-only.
args=(--rm --user "$(id -u):$(id -g)" -p "127.0.0.1:$port:8000" -v "$(realpath "$cache"):/models")
args+=(-v "$data:/data" -v "$output:/output:ro")
serve=(serve --host 0.0.0.0 --port 8000 --data-dir /data --output-dir /output)
if [ -n "$tapes" ]; then
    args+=(-v "$(realpath "$tapes"):/tapes:ro")
    serve+=(--tapes-dir /tapes)
fi

docker run "${args[@]}" videocatalog "${serve[@]}"
