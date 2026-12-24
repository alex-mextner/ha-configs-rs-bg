#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 1 || ! "$1" =~ ^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$ ]]; then
  printf 'Usage: %s CURATED_PHOTO_ONLY_ALBUM_UUID\n' "$0" >&2
  exit 2
fi

draft_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd -- "$draft_dir"

# Provision basic models explicitly once before invoking this script.
# Source album must contain still IMAGE assets only; the CLI has no no-videos flag.
exec docker compose -f compose.companions.yaml --profile films run --rm --no-deps \
  --env IMMICH_MEMORIES_CACHE__DIRECTORY="${FILM_CACHE_DIRECTORY:-/home/immich/.immich-memories/cache}" \
  immich-memories generate \
  --memory-type album \
  --from-album "$1" \
  --duration 30 \
  --orientation landscape \
  --resolution 1080p \
  --quality low \
  --include-photos \
  --no-live-photos \
  --no-music \
  --no-original-audio \
  --no-llm-title \
  --no-upload-to-immich \
  --output /app/output/family-30s.mp4
