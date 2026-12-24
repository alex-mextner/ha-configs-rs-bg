# Family photo companions — installed 2026-12-07

This is the sanitized source for the companion stack on Ubuntu. Runtime: `/mnt/models/family-photos-companions`. Data/output: `/mnt/models/family-photos/memories`. The existing Immich v3.4.2 deployment and original-photo mounts are managed separately.

## Running services and access

- Immich Kiosk **0.48.1**, pinned by registry digest in Compose, runs on loopback and `192.168.0.56:22831` with its password required.
- Home Assistant has a new authenticated sidebar panel **Фото семьи**, path `/family_photos`. Its existing `hass_ingress` 1.3.2 injects the backend key from `!secret family_photos_kiosk_password` and rewrites only Kiosk text resource paths.
- All six pre-existing ingress entries were preserved. HA configuration validation passed without warnings and only `ingress.reload` ran. No full HA restart or `.storage` edits occurred.
- Unauthenticated direct Kiosk requests return 401. Unauthenticated ingress requests redirect to the HA panel/login; authenticated HTML, JavaScript and CSS were verified successfully.
- Kiosk is locked to the existing presentation album `dc32efec-2cef-4924-af8e-aa49978e94e6`. That private album now contains the eight authorized selected family pictures, added using Lena’s editor rights. Kiosk temporarily uses originals because thumbnail processing is paused; the rest of the archive is not displayed. After Immich previews are ready, switch use_original_image back to false and remove asset.download from the Kiosk key. URL overrides, the config endpoint and URL builder are disabled.

## Restricted credentials

The non-admin display account has access only to explicitly shared albums. Kiosk's key has **only `asset.read`, `asset.view`, `asset.download`**; download is required by the bounded original-image fallback. The independent Memories key has `user.read`, `asset.read`, `asset.statistics`, `asset.view`, `asset.download`, `face.read`, `person.read`, `person.statistics`, `album.read`, `map.search`. It has no upload, deletion or album-edit permissions. The app warns about missing optional stack.read; stack folding is simply skipped.

Actual keys are outside this source tree in runtime `secrets/` and the private account state under `/home/ultra/.config/family-photos/`. Kiosk file secrets are 0444 inside a **0700 host secrets directory**, which lets its distroless UID 65532 read the mounted files without making the host path traversable by other users. Memories' env file is 0600. Do not commit those files or print interpolated Compose configuration; use `docker compose ... config --quiet`.

## Test film

A private test album, owned by Lena and shared with the display account as viewer, contains exactly eight existing selected family still images. Its ID is `4f113aac-c2a7-4b79-a19d-9e4c5f5047a7`. Originals were not changed. No film was uploaded into Immich managed storage; the completed publish-only file is indexed through a separate read-only external library. No upload quota was enabled, no TV/projector was started and no notification was sent.

Memories **1.0.0**, pinned by digest, runs as a one-shot CPU CLI worker under profile `films`: 2 CPUs, 4 GiB memory ceiling, no UI port or timer. Basic tier uses local rules and the pinned 88 MB DINOv2 encoder plus 11 MB WordNet corpus. LLM, cloud captions, music, geocoding, map tiles, uploads and notifications are disabled.

The first attempt correctly stopped because Immich previews returned 404 while archive-copy work held thumbnail queues paused. `seed_previews.py` then populated **Memories' own documented thumbnail cache** from only the eight authorized originals, totaling 47,359,083 bytes, using the read-only download key. It did not modify Immich previews or resume queues. `memories/seed-manifest.json` is private runtime input and is not committed.

The successful native Memories run selected three distinct shots from the eight candidates and produced a **10.5-second** film despite `--duration 30`, which is a target. A local FFmpeg retiming exported a nominal 30-second test: **900 frames at 30 fps**, 1920×1080 H.264, no audio. ffprobe reports **29.966667 seconds**, within one frame of 30 seconds. This distinction is intentional and recorded in `film-verification.json`; the app did not itself fill the whole target duration.

Ubuntu delivery file:

`/mnt/models/family-photos/memories/published/<private-selected-film>.mp4` (publish-only directory, containing just this completed clip; the working output copy is retained separately)

The native output and run report are retained beneath `output/family-30s_23f6b79b_20261207_195652_a0e1/`. The delivery file is checked with ffprobe and a complete FFmpeg decode. See verification JSON for exact size, codec and SHA-256.

## Running another selected-album film

Use a deliberately curated still-image album. `--include-photos` does not exclude videos; there is no no-videos option. The script passes `--no-live-photos`, `--no-music`, `--no-original-audio`, `--no-llm-title`, and `--no-upload-to-immich`.

```sh
cd /mnt/models/family-photos-companions
docker compose -f compose.companions.yaml --profile films run --rm --no-deps immich-memories config test
docker compose -f compose.companions.yaml --profile films run --rm --no-deps immich-memories preflight
bash make-film.sh CHOSEN_PHOTO_ONLY_ALBUM_UUID
```

The first successful test used `FILM_CACHE_DIRECTORY=/home/immich/.immich-memories/cache-first-film` to keep its explicitly seeded cache separate from the failed attempt. Future normal runs can use Immich-generated previews and the default cache. Do not use the bounded test seeder for an unreviewed whole library.

`setup_access.py` is the idempotent initial eight-photo test/account-key helper, not a bulk import tool. It reads existing protected account credentials and writes only the private test album and restricted API keys.

## Home Assistant rollback and media

The exact ingress addition is in `ha-ingress-snippet.yaml`; merge it under the existing ingress key, do not replace the whole live configuration. Original HA files were backed up under `/home/ultra/family-photos-ha-backups/20261207T185639Z/` on Odroid. The unique secret key was appended to `secrets.yaml`; its value is not in this repository.

If removing this feature, remove only `ingress.family_photos` and its unique secret, validate HA config, and call only `ingress.reload`. Stop the companion Kiosk container separately. Preserve photo originals and Memories output.

The finished clip is now published through Immich's private **Семейные ролики** album, shared with Lena and the display account. Only `/mnt/models/family-photos/memories/published` is mounted into the main Immich server at `/external/generated-films`, read-only. This publish-only directory contains the verified final MP4; working renders and reports stay outside that library. The durable file survives container recreation, and Home Assistant can access the album through its existing Immich media source. No public `www` URL or ephemeral HA media copy is used.

The one-time `../publish_film.py` helper creates the bounded external library and album through the supported API. It briefly admits only that library scan when no other library job is pending, restores the previous library pause state, and does not unpause metadata/thumbnails or change phone quotas. `published-film.json` records the resulting IDs. See `ha-media-verification.json` for the final media-source check when available.

## Primary sources

- https://github.com/damongolding/immich-kiosk/releases/tag/v0.48.1
- https://github.com/damongolding/immich-kiosk/blob/v0.48.1/config.schema.json
- https://github.com/damongolding/immich-kiosk/blob/v0.48.1/internal/config/config.go
- https://github.com/sam-dumont/immich-memories/releases/tag/v1.0.0
- https://github.com/sam-dumont/immich-memories/blob/v1.0.0/src/immich_memories/api/permissions.py
- https://github.com/sam-dumont/immich-memories/blob/v1.0.0/src/immich_memories/analysis/preparation/previews.py
- https://github.com/sam-dumont/immich-memories/blob/v1.0.0/src/immich_memories/cli/generate_options.py

## Private media selection

The local file `/home/ultra/.config/family-photos/companions-selection.json` (0600) supplies `source`, `album_name` and the basename `film_name`. These values are required by the bounded setup/publishing helpers and stay out of the public configuration repository. Full path and content-hash evidence stays in the private runtime/staging reports; committed proof files retain only the technical result. Private media is never a Git deliverable.
