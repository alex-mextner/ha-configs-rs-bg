"""
Durable media catalogue for the host bridge; never opens Kodi's database.

The bridge supplies authenticated RPC callbacks and sanitized audit logging.
Imports are side effect free. All state belongs to this service, outside downloads.
"""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import os
import re
import tempfile
import threading
import time
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import urlsplit

JsonObject = dict[str, Any]
RPC = Callable[[str, JsonObject], Any]

VIDEO_SUFFIXES = {
    ".avi",
    ".m2ts",
    ".m4v",
    ".mkv",
    ".mov",
    ".mp4",
    ".mpeg",
    ".mpg",
    ".ts",
    ".webm",
}
EPISODE = re.compile(
    r"(?i)(?:^|[ ._\-\[(])(?:s(\d{1,2})[ ._\-]*e(\d{1,3})|"
    r"(\d{1,2})x(\d{1,3}))(?=$|[ ._\-\])])"
)
SEASON = re.compile(
    r"(?i)(?:^|[ ._\-/])(?:s(?:eason)?|сезон)[ ._\-]*(\d{1,2})(?=$|[ ._\-/])"
)
CUT = re.compile(
    r"(?i)\b(?:s\d{1,2}(?:e\d{1,3})?|\d{1,2}x\d{1,3}|"
    r"season|сезон|1080[pi]|720p|2160p|4320p|"
    r"bluray|bdrip|brrip|web[ ._\-]?dl|webrip|hdtv|hdrip|dvdrip|remux|x264|x265|"
    r"h\.?264|h\.?265|hevc|avc|hdr|rus|eng|multi|teamhd|lostfilm)\b"
)
HASH = re.compile(r"^[0-9a-f]{40}(?:[0-9a-f]{24})?$")
SOURCE_MARKER = "Источник загрузки:"
PROVIDERS = ("tmdb", "tvdb", "imdb", "web")
MIN_READY_EPISODES = 2


_parsing_spec = importlib.util.spec_from_file_location(
    "ha_kodi_media_parsing", Path(__file__).with_name("ha_kodi_media_parsing.py")
)
if _parsing_spec is None or _parsing_spec.loader is None:
    message = "media_parser_unavailable"
    raise ImportError(message)
_parsing = importlib.util.module_from_spec(_parsing_spec)
_parsing_spec.loader.exec_module(_parsing)
parsing = _parsing
parse_nfo = _parsing.parse_nfo
_read_nfo = _parsing.read_nfo
_metainfo_matches = _parsing.metainfo_matches
_valid_metainfo_file = _parsing.valid_metainfo_file
_within = _parsing.within
_filesystem = _parsing.filesystem
_existing_parent = _parsing.existing_parent
_played_at = _parsing.played_at
safe_source_url = _parsing.safe_source_url

resume_options = _parsing.resume_options
sanitize_path_part = _parsing.sanitize_path_part
clean_media_title = _parsing.clean_media_title
trailing_slash = _parsing.trailing_slash


_identity_spec = importlib.util.spec_from_file_location(
    "ha_kodi_media_identity", Path(__file__).with_name("ha_kodi_media_identity.py")
)
if _identity_spec is None or _identity_spec.loader is None:
    message = "media_identity_unavailable"
    raise ImportError(message)
_identity = importlib.util.module_from_spec(_identity_spec)
_identity_spec.loader.exec_module(_identity)
_movie_key = _identity.movie_key
_normal = _identity.normal
_provider_id = _identity.preferred_id


_torrent_spec = importlib.util.spec_from_file_location(
    "ha_kodi_media_torrents", Path(__file__).with_name("ha_kodi_media_torrents.py")
)
if _torrent_spec is None or _torrent_spec.loader is None:
    message = "media_torrent_runtime_unavailable"
    raise ImportError(message)
_torrent_module = importlib.util.module_from_spec(_torrent_spec)
_torrent_spec.loader.exec_module(_torrent_module)
torrents = _torrent_module
MediaError = _torrent_module.MediaError

kodi_rpc_result = _torrent_module.kodi_rpc_result

_number = _torrent_module.number
MOVIE_EXTRA = _torrent_module.MOVIE_EXTRA

playback_remaining = _torrent_module.playback_remaining

playback_lock = _torrent_module.playback_lock

catalog_read = _torrent_module.catalog_read

manual_replay_allowed = _torrent_module.manual_replay_allowed

media_type_probe = _torrent_module.media_type_probe


def _title(value: Any, *, strip_container: bool = True) -> str:
    name = str(value)
    if strip_container and Path(name).suffix.lower() in VIDEO_SUFFIXES:
        name = Path(name).stem
    text = re.sub(r"[._]+", " ", name)
    match = CUT.search(text)
    if match and match.start() > 1:
        text = text[: match.start()]
    text = re.sub(r"[\[\]]", " ", text)
    return re.sub(r"\s+", " ", text).strip(" -()")[:160] or "Без названия"


def _slug(value: Any) -> str:
    cleaned = re.sub(r"[/:\\\x00-\x1f]+", " ", value).strip(" .")
    return _parsing.bounded_component(cleaned, max_bytes=120) or "Media"


def _digest(value: Any) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:24]



def _episode(relative: str, torrent_name: str) -> tuple[int, int] | None:
    return _parsing.episode_number(
        relative, torrent_name, episode_pattern=EPISODE, season_pattern=SEASON
    )


def _ids(root: Any) -> dict[str, str]:
    return _parsing.nfo_ids(root, PROVIDERS)


def _atomic_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, name = tempfile.mkstemp(prefix=".ha-media-", suffix=".tmp", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "wb") as output:
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        temporary.replace(path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if temporary.exists():
            temporary.unlink()


_text = _parsing.nfo_text


_show_nfo = _parsing.read_show_nfo


def _complete_local_file(path: Path, length: float, completed: float) -> bool:
    try:
        return completed >= length and path.is_file() and path.stat().st_size >= length
    except OSError:
        return False


def _asset_available(asset: JsonObject) -> bool:
    try:
        return bool(
            asset.get("available")
            and not asset.get("superseded_by")
            and not asset.get("superseded_asset_id")
            and not asset.get("known_incomplete")
            and asset.get("completed_at")
            and Path(asset["source_path"]).is_file()
            and Path(asset["source_path"]).stat().st_size >= asset.get("length", 0)
        )
    except OSError:
        return False


def _atomic_json(path: Path, value: Any) -> None:
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    _atomic_bytes(path, data.encode("utf-8"))


def start_media_monitor(
    get_controller: Callable[[], Any],
    close_controller: Callable[[], None],
    audit: Callable[..., None],
) -> str | None:
    """Latch expected startup failures until the host bridge is restarted."""
    try:
        get_controller().start_monitor()
    except (RuntimeError, OSError, ValueError) as exc:
        failure = str(exc)
        if failure not in {
            "catalog_in_use",
            "history_unreadable",
            "catalog_lease_file_invalid",
            "catalog_lease_file_replaced",
        }:
            failure = "media_startup_failed"
        close_controller()
        audit("media_startup", outcome=failure, error_class=type(exc).__name__)
        return failure
    return None


def playback_rpc(rpc: RPC, method: str, params: JsonObject, deadline: float) -> Any:
    """Bound a playback RPC whose supplied adapter has a five-second timeout."""
    playback_remaining(deadline, reserve=5)
    result = rpc(method, params)
    playback_remaining(deadline)
    return result


class MediaCatalog(_torrent_module.MediaAssetLinks):
    """Keep media assets and progress independent of native library cleanup."""

    _asset_claims_path = staticmethod(_identity.asset_claims_path)

    video_suffixes = VIDEO_SUFFIXES

    new_local_paths = _torrent_module.new_local_paths

    def __init__(
        self,
        state_dir: str | Path,
        library_dir: str | Path,
        torrent_dir: str | Path,
        minimum_size: int = 50 * 1024 * 1024,
        reserve_bytes: int = 512 * 1024 * 1024,
    ) -> None:
        """Load durable JSON state without changing native services."""
        self.directory = Path(state_dir)
        self.library = Path(library_dir)
        self.torrent_directory = Path(torrent_dir)
        self.minimum_size = minimum_size
        self.reserve_bytes = reserve_bytes
        self.path = self.directory / "catalog.json"
        self.lock = threading.RLock()
        try:
            self.state = (
                json.loads(self.path.read_text())
                if self.path.exists()
                else {
                    "version": 1,
                    "items": {},
                    "torrents": {},
                    "sources": {},
                    "pending_scan": [],
                }
            )
        except (ValueError, OSError) as exc:
            msg = "history_unreadable"
            raise MediaError(msg) from exc
        if (
            not isinstance(self.state, dict)
            or self.state.get("version") != 1
            or any(
                not isinstance(self.state.get(key), dict)
                for key in ("items", "torrents", "sources")
            )
        ):
            message = "history_unreadable"
            raise MediaError(message)
        self._saved = json.dumps(self.state, sort_keys=True)

    def save(self) -> None:
        """Persist changed state atomically outside downloaded media."""
        with self.lock:
            serialized = json.dumps(self.state, sort_keys=True)
            if serialized != self._saved:
                self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
                _atomic_json(self.path, self.state)
                self._saved = serialized

    def register_source(self, payload: JsonObject) -> JsonObject:
        """Register public provenance and explicit queue intent for a torrent."""
        digest = str(payload.get("hash") or "").lower()
        if not HASH.fullmatch(digest):
            msg = "invalid_torrent_hash"
            raise MediaError(msg)
        kind = payload.get("media_type")
        source = {
            "source_name": str(payload.get("source_name") or "")[:80],
            "source_url": safe_source_url(payload.get("source_url")),
            "title": str(payload.get("title") or "")[:300],
            "media_type": kind if kind in {"series", "movies"} else "auto",
        }
        source = {key: value for key, value in source.items() if key in payload}
        for flag in ("managed_queue", "start_after_setup"):
            if flag in payload:
                if type(payload[flag]) is not bool:
                    msg = "invalid_queue_option"
                    raise MediaError(msg)
                source[flag] = payload[flag]
        source.update(_torrent_module.creation_authorization(payload))
        with self.lock:
            previous = self.state["sources"].get(digest, {})
            if "start_after_setup" in source:
                source["queue_generation"] = (
                    _number(previous.get("queue_generation")) + 1
                )
            self.state["sources"][digest] = {**previous, **source}
            self._rearm_initial_queue(digest, source)
            self.save()
        return {"registered": True, "torrent_hash": digest}

    def _rearm_initial_queue(self, digest: str, payload: JsonObject) -> None:
        # The add component sends this only for a genuinely new paused series.
        # Duplicates/provenance updates omit it; history and manual choices stay.
        if "start_after_setup" not in payload:
            return
        if not self.state["sources"][digest].get("managed_queue"):
            return
        record = self.state["torrents"].get(digest)
        if not record or record.get("metadata_fetch", {}).get("phase") in {
            "arming",
            "fetching",
        }:
            return
        record["queue_initialized"] = False
        record.pop("metadata_fetch", None)
        record.pop("initial_start", None)
        record.pop("selection_status", None)

    def _archive(
        self, torrent: JsonObject, digest: str, *, deadline: float | None = None
    ) -> str:
        _torrent_module.ingestion_checkpoint(deadline)
        target = self.directory / "torrents" / (digest + ".torrent")
        if _valid_metainfo_file(target, digest):
            return str(target)
        provided = torrent.get("torrentFile")
        candidates = [Path(provided)] if isinstance(provided, str) and provided else []
        candidates.append(self.torrent_directory / (digest + ".torrent"))
        for candidate in candidates:
            _torrent_module.ingestion_checkpoint(deadline)
            if not _within(
                candidate, self.torrent_directory
            ) or not _valid_metainfo_file(candidate, digest):
                continue
            try:
                _atomic_bytes(target, candidate.read_bytes())
                return str(target)
            except OSError:
                continue
        return ""

    def _metadata(
        self, path: Path, relative: str, torrent: JsonObject, source: JsonObject
    ) -> JsonObject:
        number = _episode(relative, str(torrent["name"]))
        title = _title(str(torrent["name"]))
        combined = _parsing.multiple_filename_episodes(Path(relative).name, EPISODE)
        local = _read_nfo(path.with_suffix(".nfo"))
        if not combined and local is not None and local.tag == "episodedetails":
            season, episode = _text(local, "season"), _text(local, "episode")
            if re.fullmatch(r"[0-9]{1,2}", season) and re.fullmatch(
                r"[0-9]{1,3}", episode
            ):
                number = int(season), int(episode)
        kind = "series" if number or combined else "movies"
        if source.get("media_type") in {"series", "movies"}:
            kind = source["media_type"]
        if kind == "series":
            metadata = {
                "ambiguous": False,
                **self._episode_metadata(path, torrent, title, local, number=number),
            }
            return (
                metadata
                if combined
                else self._retain_native_numbering(metadata, path, torrent)
            )
        movie_metadata = self._movie_metadata(torrent, title, local, path, relative)
        return {
            "ambiguous": False,
            **movie_metadata,
            "_filename_title": local is None,
            "_filename_type_fallback": local is None
            and source.get("media_type") not in {"series", "movies"}
            and movie_metadata.get("identity_basis") == "normalized_title",
        }

    def _episode_metadata(
        self,
        path: Path,
        torrent: JsonObject,
        title: str,
        local: ET.Element | None,
        *,
        number: tuple[int, int] | None,
    ) -> JsonObject:
        relative = str(path.relative_to(Path(torrent["downloadDir"])))
        show = _show_nfo(path, Path(torrent["downloadDir"]))
        show_title = _text(show, "title", title)
        provider = _provider_id(_ids(show))
        show_key = provider or "title:" + _normal(show_title)
        base = {
            "media_type": "series",
            "show_key": show_key,
            "show_title": show_title,
            "show_provider_ids": _ids(show),
        }
        if number is None:
            return {
                **base,
                "ambiguous": True,
                "_filename_title": not _text(show, "title"),
                "title": path.stem,
                "content_key": "file:"
                + _digest(str(torrent["hashString"]) + ":" + relative),
            }
        season, episode = number
        provider_episode = _provider_id(_ids(local))
        identity = provider_episode or f"{show_key}:s{season:02d}e{episode:03d}"
        return {
            **base,
            "content_key": "episode:" + identity,
            "provider_key": provider_episode,
            "provider_ids": _ids(local),
            "title": _text(
                local, "title", f"{show_title} — S{season:02d}E{episode:02d}"
            ),
            "_filename_title": not _text(local, "title"),
            "season": season,
            "episode": episode,
            "aired": _text(local, "aired"),
            "identity_basis": "provider"
            if provider_episode
            else ("show_provider" if provider else "normalized_title"),
        }

    def _primary_movie_file(self, torrent: JsonObject, title: str) -> str:
        """Choose a feature using the current catalogue's path validation."""
        return _torrent_module.primary_movie_file(
            torrent, title, self._media_path, _title, _normal
        )

    def _separate_movie_feature(
        self, torrent: JsonObject, local: ET.Element | None, primary: Any
    ) -> bool:
        """Only explicit distinct movie IDs establish another feature in a pack."""
        providers = _ids(local)
        if not providers or not primary:
            return False
        first = _read_nfo((Path(torrent["downloadDir"]) / primary).with_suffix(".nfo"))
        first_providers = _ids(first)
        shared = providers.keys() & first_providers.keys()
        return bool(shared) and all(
            providers[name] != first_providers[name] for name in shared
        )

    def _movie_metadata(
        self,
        torrent: JsonObject,
        title: str,
        local: ET.Element | None,
        path: Path,
        relative: str,
    ) -> JsonObject:
        if "_primary_movie_file" not in torrent:
            torrent["_primary_movie_file"] = self._primary_movie_file(torrent, title)
        primary = torrent["_primary_movie_file"]
        if relative != primary and not self._separate_movie_feature(
            torrent, local, primary
        ):
            return {
                "media_type": "movies",
                "content_key": "extra:"
                + _digest(str(torrent["hashString"]) + ":" + relative),
                "title": _text(local, "title", path.stem),
                "identity_basis": "extra",
                "automatic_select": False,
            }
        title = _text(local, "title", title)
        year = _number(_text(local, "year", _text(local, "premiered")[:4]))
        release_years = [
            int(match[1])
            for match in re.finditer(
                r"(?<![0-9])((?:19|20)[0-9]{2})(?![0-9])",
                _title(str(torrent["name"])),
            )
            if match.start() > 0
        ]
        year = year or (release_years[-1] if release_years else 0)
        provider = _provider_id(_ids(local))
        return {
            "media_type": "movies",
            "content_key": "movie:" + (provider or _movie_key(title, year)),
            "provider_key": provider,
            "provider_ids": _ids(local),
            "title": title,
            "year": year,
            "identity_basis": "provider" if provider else "normalized_title",
            "automatic_select": local is None
            or not any(tag.text == "ha:web-video" for tag in local.findall("tag")),
        }

    content_provider = staticmethod(_identity.content_provider)

    def resolve_identity(self, metadata: JsonObject) -> JsonObject:
        """Reconcile the retained key against all known provider aliases."""
        return _identity.resolve_identity(
            metadata, self.state["items"], torrents=self.state["torrents"]
        )

    def resolve_path_metadata(
        self,
        metadata: JsonObject,
        path: str | Path,
        *,
        snapshot: tuple[JsonObject, int] | None = None,
        retired: bool = False,
        pending: JsonObject | None = None,
    ) -> tuple[JsonObject, str]:
        """Resolve both ingress paths before retiring or moving any current asset."""
        return _identity.resolve_native_path_metadata(
            metadata,
            path,
            {
                "state": self.state,
                "snapshot": snapshot,
                "retired": retired,
                "pending": pending,
                "resolve_identity": self.resolve_identity,
            },
            _torrent_module,
            lambda name: _parsing.multiple_filename_episodes(name, EPISODE),
        )

    def _library_path(
        self, item: JsonObject, source: Path, digest: str, index: int
    ) -> Path:
        filename = _parsing.media_filename(source, digest, index)
        if item["media_type"] == "series":
            season = item.get("season")
            if season is None:
                season = 1
            return (
                self.library
                / "Series"
                / f"{_slug(item['show_title'])} [{_digest(item['show_key'])[:8]}]"
                / f"Season {season:02d}"
                / filename
            )
        title = item["title"] + (f" ({item['year']})" if item.get("year") else "")
        return self.library / "Movies" / _slug(title) / filename

    _metadata_bytes = staticmethod(_parsing.metadata_bytes)

    _put = staticmethod(_parsing.put)

    def origin_plot(self, asset: JsonObject, existing: str = "") -> str:
        """Append public download origin while excluding tracker credentials."""
        source = self.state["sources"].get(asset["torrent_hash"], {})
        origin = (
            source.get("source_name") or asset.get("tracker_host") or "Transmission"
        )
        existing = existing.split("\n\n" + SOURCE_MARKER, 1)[0]
        if existing.startswith(SOURCE_MARKER):
            existing = ""
        description = f"{SOURCE_MARKER} {origin}\n{asset['torrent_name']}"
        if source.get("source_url"):
            description += "\n" + source["source_url"]
        return (existing + "\n\n" if existing else "") + description

    def _show_nfo_file(self, path: Path, item: JsonObject) -> bool:
        show_file = path.parent.parent / "tvshow.nfo"
        root = _read_nfo(show_file)
        before = (
            ET.tostring(root, encoding="utf-8", xml_declaration=True)
            if root is not None
            else b""
        )
        data = _parsing.show_nfo_bytes(item, PROVIDERS, root)
        if data == before:
            return False
        _atomic_bytes(show_file, data)
        return True

    _nfo_progress = staticmethod(_parsing.nfo_progress)

    def _nfo(self, item: JsonObject, asset: JsonObject) -> bool:
        if asset.get("legacy"):
            return False
        path = Path(asset["library_path"]).with_suffix(".nfo")
        root = _read_nfo(path)
        original_metadata = self._metadata_bytes(root)
        if root is None:
            root = _read_nfo(Path(asset["source_path"]).with_suffix(".nfo"))
        expected = "episodedetails" if item["media_type"] == "series" else "movie"
        if root is None or root.tag != expected:
            root = ET.Element(expected)
        self._put(root, "title", item["title"])
        if item.get("year"):
            self._put(root, "year", item["year"])
        show_changed = False
        if item["media_type"] == "series":
            self._put(root, "season", item["season"])
            self._put(root, "episode", item["episode"])
            show_changed = self._show_nfo_file(path, item)
        _parsing.sync_uniqueids(
            root,
            item.get("provider_ids") or {},
            PROVIDERS,
            fallback=item["content_key"],
            canonical=item.get("provider_key") or "",
        )
        self._put(root, "plot", self.origin_plot(asset, _text(root, "plot")))
        self._nfo_progress(root, item.get("progress", {}))
        data = ET.tostring(root, encoding="utf-8", xml_declaration=True)
        if not path.exists() or path.read_bytes() != data:
            _atomic_bytes(path, data)
        return show_changed or self._metadata_bytes(root) != original_metadata

    def known_under(self, root: Any) -> bool:
        """Check whether a local directory contains registered assets."""
        return any(
            not asset.get("legacy") and _within(Path(asset["source_path"]), Path(root))
            for item in self.state["items"].values()
            for asset in item["assets"].values()
        )

    @staticmethod
    def _local_context(path: Path, kind: str) -> tuple[Path, str, str]:
        return _parsing.local_context(path, kind, season_pattern=SEASON)

    def add_local(
        self,
        paths: Iterable[str | Path],
        kind: str,
        *,
        deadline: float | None = None,
        download_source: JsonObject | None = None,
    ) -> JsonObject:
        """Register a local batch with one durable write and bounded per-file work."""
        with playback_lock(self.lock, deadline):
            torrents, sources = _torrent_module.local_file_batch(
                self,
                paths,
                kind,
                context=self._local_context,
                deadline=deadline,
                verified_download=download_source is not None,
            )
            _parsing.annotate_download_sources(sources, download_source)
            return self.ingest(torrents, deadline=deadline, source_updates=sources)

    def ingest(
        self,
        torrents: Iterable[JsonObject],
        now: float | None = None,
        *,
        deadline: float | None = None,
        source_updates: JsonObject | None = None,
    ) -> JsonObject:
        """Catalogue snapshots; a timed local batch flushes completed partial work."""
        now = time.time() if now is None else now
        with playback_lock(self.lock, deadline):
            linked, errors = 0, []
            changed = set(self.state.get("pending_scan", []))
            updates, completed = set(), False
            try:
                self._refresh_availability(updates, _asset_available, deadline=deadline)
                if source_updates:
                    self.state["sources"].update(source_updates)
                for torrent in torrents:
                    _torrent_module.ingestion_checkpoint(deadline)
                    count, _, failures = self._ingest_torrent(
                        torrent, now, updates, deadline=deadline
                    )
                    linked += count
                    errors.extend(failures)
                _torrent_module.ingestion_checkpoint(deadline)
                completed = True
            finally:
                changed.update(updates)
                self.state["pending_scan"] = sorted(changed)
                if updates:
                    self.state["scan_revision"] = self.state.get("scan_revision", 0) + 1
                if completed or deadline is not None:
                    self.save()
            return {
                "linked_count": linked,
                "known_count": len(self.state["items"]),
                "pending_scan": sorted(changed),
                "errors": errors[:20],
            }

    def _ingest_torrent(
        self,
        torrent: JsonObject,
        now: float | None,
        changed: set[str],
        *,
        deadline: float | None = None,
    ) -> tuple[int, set[str], list[str]]:
        digest = str(torrent.get("hashString") or "").lower()
        if not HASH.fullmatch(digest):
            return 0, set(), []
        torrent = dict(torrent)
        torrent.pop("_primary_movie_file", None)
        torrent["_ingest_deadline"] = deadline
        previous = self.state["torrents"].get(digest, {})
        archive = self._archive(torrent, digest, deadline=deadline)
        record = {
            **previous,
            "name": str(torrent.get("name") or ""),
            "added_at": _number(torrent.get("addedDate")),
            "native_id": torrent.get("id"),
            "daemon_epoch": torrent.get("_daemon_epoch"),
            "archive_file": archive or previous.get("archive_file", ""),
            "seen_at": now,
            "download_dir": str(torrent.get("downloadDir") or ""),
            "file_keys": {},
        }
        self.state["torrents"][digest] = record
        linked, errors = 0, []
        for index in range(len(torrent.get("files") or [])):
            _torrent_module.ingestion_checkpoint(deadline)
            try:
                count, root = self._ingest_file(torrent, record, digest, index, now=now)
                linked += count
                if root:
                    changed.add(root)
            except (OSError, RuntimeError, ValueError, TypeError, LookupError) as exc:
                _torrent_module.ingestion_checkpoint(deadline)
                errors.append(type(exc).__name__)
        return linked, changed, errors

    def _media_path(self, directory: Path, entry: JsonObject) -> Path | None:
        relative = str(entry.get("name") or "")
        path = directory / relative
        if Path(relative).is_absolute() or not _within(path, directory):
            return None
        if path.suffix.lower() not in VIDEO_SUFFIXES or _number(entry.get("length")) < (
            1 if entry.get("_verified_web_video") is True else self.minimum_size
        ):
            return None
        if re.search(r"(?i)(?:^|[ ./_\\-])sample(?:[ ./_\\-]|$)", relative):
            return None
        return path

    def _file_asset(
        self,
        item: JsonObject,
        torrent: JsonObject,
        index: int,
        *,
        path: Path,
        now: float | None,
    ) -> JsonObject:
        digest = str(torrent["hashString"]).lower()
        entry = torrent["files"][index]
        stats = torrent.get("fileStats") or []
        stat = stats[index] if index < len(stats) else {}
        length = _number(entry.get("length"))
        completed = _number(stat.get("bytesCompleted", entry.get("bytesCompleted")))
        available = _complete_local_file(path, length, completed)
        asset = item["assets"].get(f"{digest}:{index}", {})
        if _torrent_module.record_asset_instance(asset, torrent, path=path):
            asset.pop("superseded_by", None)
            asset.pop("superseded_asset_id", None)
        trackers = torrent.get("trackers") or []
        tracker = safe_source_url(trackers[0].get("announce", "")) if trackers else ""
        completed_at = _torrent_module.asset_completion_time(
            asset, torrent, available=available, now=now
        )
        asset.update(
            {
                "torrent_hash": digest,
                "torrent_name": str(torrent.get("name") or ""),
                "file_index": index,
                "source_path": str(path),
                "library_path": asset.get("library_path")
                or str(self._library_path(item, path, digest, index)),
                "length": length,
                "completed_at": completed_at,
                "available": available
                and not (
                    asset.get("superseded_by") or asset.get("superseded_asset_id")
                ),
                "known_incomplete": completed < length,
                "manual_local": bool(
                    asset.get("manual_local") or torrent.get("_manual_local")
                ),
                "tracker_host": urlsplit(tracker).hostname or "",
            }
        )
        return asset

    def _ingest_file(
        self,
        torrent: JsonObject,
        record: JsonObject,
        digest: str,
        index: int,
        *,
        now: float | None,
    ) -> tuple[int, str | None]:
        entry = torrent["files"][index]
        path = self._media_path(Path(record["download_dir"]), entry)
        if path is None:
            return 0, None
        asset_key = f"{digest}:{index}"
        retired = _torrent_module.retired_snapshot_owner(
            self.state["items"], asset_key, torrent, path
        )
        if retired:
            record["file_keys"][str(index)] = retired
            return 0, None
        source = self.state["sources"].get(digest, {})
        metadata = self._metadata(path, str(entry["name"]), torrent, source)
        legacy_key = self.find_path(str(path)) or _torrent_module.current_asset_owner(
            self.state["items"], asset_key
        )
        previous = self.state["items"].get(legacy_key, {})
        combined = metadata.get("ambiguous") and _parsing.multiple_filename_episodes(
            path.name, EPISODE
        )
        if _identity.retain_ingest_identity(
            previous, asset_key, path, combined=bool(combined)
        ):
            metadata["content_key"] = legacy_key
            _identity.migrate_movie_title(
                metadata,
                previous,
                legacy_title=_title(torrent["name"], strip_container=False),
                fallback_title=_title(torrent["name"]),
            )
            _identity.retain_movie_path(
                self.state, metadata, (torrent, index, path), _torrent_module
            )
        metadata, _ = self.resolve_path_metadata(
            metadata, path, snapshot=(torrent, index)
        )
        key = metadata["content_key"]
        item = self.state["items"].setdefault(
            key, {**metadata, "assets": {}, "progress": {}}
        )
        _torrent_module.transfer_asset_identity(self.state["items"], key, asset_key)
        item.update(metadata)
        record["file_keys"][str(index)] = key
        was_available = bool(item["assets"].get(asset_key, {}).get("available"))
        asset = self._file_asset(item, torrent, index, path=path, now=now)
        item["assets"][asset_key] = asset
        self._claim_asset_path(asset_key, asset)
        if not asset["available"]:
            return 0, None
        if item.get("ambiguous"):
            return (
                (self._link_asset(asset), None)
                if asset.get("manual_local")
                else (0, None)
            )
        linked = self._link_asset(asset)
        changed = self._nfo(item, asset) or bool(linked) or not was_available
        root = "Series" if item["media_type"] == "series" else "Movies"
        return linked, root if changed else None

    def _available(self, item: JsonObject) -> list[JsonObject]:
        return [asset for asset in item["assets"].values() if self._ready_asset(asset)]

    @staticmethod
    def _ready_asset(asset: JsonObject) -> bool:
        if not _asset_available(asset):
            return False
        source, library = Path(asset["source_path"]), Path(asset["library_path"])
        return library.is_file() and library.resolve() == source.resolve()

    @staticmethod
    def asset_id(asset: JsonObject) -> str:
        """Identify one exact torrent file for selection and playback."""
        digest, index = asset.get("torrent_hash"), asset.get("file_index")
        if not isinstance(digest, str) or not HASH.fullmatch(digest):
            msg = "asset_identity_unavailable"
            raise MediaError(msg)
        if isinstance(index, bool) or not isinstance(index, int) or index < 0:
            msg = "asset_identity_unavailable"
            raise MediaError(msg)
        return f"{digest}:{index}"

    @staticmethod
    def selection(item: JsonObject, asset: JsonObject) -> JsonObject:
        """Return media identity, its exact asset, and saved playback progress."""
        return {
            **{
                key: value
                for key, value in item.items()
                if key
                not in {"assets", "progress", "native_observations", "native_edit_at"}
            },
            **asset,
            "asset_id": MediaCatalog.asset_id(asset),
            "resume": copy.deepcopy(item.get("progress", {})),
        }

    def select_exact(
        self,
        key: str,
        torrent_hash: str | None,
        asset_id: str | None,
        *,
        allow_ambiguous_local: bool = False,
    ) -> JsonObject:
        """Resolve the requested content and asset without choosing another file."""
        with self.lock:
            key = _identity.canonical_key(self.state["items"], key)
            item = self.state["items"].get(key)
            if not item:
                msg = "media_not_found"
                raise MediaError(msg)
            candidates = (
                _torrent_module.manual_source_assets(
                    item, _asset_available, torrent_hash=torrent_hash
                )
                if allow_ambiguous_local
                else self._candidate_assets(item, torrent_hash, None)
            )
            assets = [asset for asset in candidates if self.asset_id(asset) == asset_id]
            if not assets:
                msg = "media_file_unavailable"
                raise MediaError(msg)
            if len(assets) != 1:
                msg = "ambiguous_media_asset"
                raise MediaError(msg)
            if item.get("ambiguous") and not allow_ambiguous_local:
                message = "ambiguous_episode_requires_manual_file"
                raise MediaError(message)
            selected = self.selection(item, assets[0])
            if allow_ambiguous_local and not self._ready_asset(assets[0]):
                selected["library_path"] = selected["source_path"]
            return selected

    def select_series_replay(
        self, root: Path, digest: str | None, chooser: Any
    ) -> JsonObject:
        """Replay only completion-verified assets from an explicit watched scope."""
        services = _torrent_module.ManualReplayServices(
            chooser, _within, self._candidate_pairs, self._unwatched
        )
        with self.lock:
            return _torrent_module.manual_series_replay(self, root, digest, services)

    def select_manual_file(self, path: str | Path) -> JsonObject:
        """Resolve one explicit completion-verified source without guessing a series."""
        return _torrent_module.manual_file_selection(self, path, _asset_available)

    def _candidate_assets(
        self, item: JsonObject, torrent_hash: str | None, root: Any
    ) -> list[JsonObject]:
        assets = self._available(item)
        if torrent_hash:
            assets = [
                asset for asset in assets if asset["torrent_hash"] == torrent_hash
            ]
        if root:
            assets = [
                asset
                for asset in assets
                if _within(Path(asset["source_path"]), Path(root))
            ]
        return assets

    def _candidate_pairs(self, kind: str, torrent_hash: str | None, root: Any) -> Any:
        candidates = []
        for item in self.state["items"].values():
            if item.get("ambiguous") or (kind != "auto" and item["media_type"] != kind):
                continue
            if item.get("automatic_select") is False and not (
                root and Path(root).is_file()
            ):
                continue
            assets = self._candidate_assets(item, torrent_hash, root)
            if assets:
                candidates.append(
                    (item, max(assets, key=lambda row: row.get("completed_at", 0)))
                )
        return candidates

    @staticmethod
    def _unwatched(item: JsonObject) -> Any:
        progress = item.get("progress", {})
        return progress.get("playcount", 0) == 0 or progress.get("position", 0) > 0

    def _show_lastplayed(self, show: list[Any]) -> Any:
        return max(
            (
                row.get("progress", {}).get("lastplayed", 0)
                for row in self.state["items"].values()
                if row.get("show_key") == show
            ),
            default=0,
        )

    def _last_watched_show(self) -> Any:
        row = _identity.last_watched_episode(self.state["items"])
        return row["show_key"] if row else None

    def _preferred_show(
        self, candidates: list[Any], *, limited: bool, next_episode: bool
    ) -> Any:
        if not limited:
            return _identity.preferred_series_show(
                self.state["items"],
                candidates,
                self._anchored_episode,
                next_episode=next_episode,
                error_type=MediaError,
            )
        shows = {pair[0]["show_key"] for pair in candidates}
        completed = {
            show: max(
                pair[1]["completed_at"]
                for pair in candidates
                if pair[0]["show_key"] == show
            )
            for show in shows
        }
        return max(
            shows, key=lambda show: (self._show_lastplayed(show), completed[show], show)
        )

    def _show_anchor(self, show: list[Any]) -> Any:
        rows = [
            row
            for row in self.state["items"].values()
            if row.get("show_key") == show
            and row.get("progress", {}).get("lastplayed")
            and not row.get("ambiguous")
            and type(row.get("season")) is int
            and type(row.get("episode")) is int
        ]
        return (
            max(rows, key=lambda row: row["progress"]["lastplayed"]) if rows else None
        )

    def _anchored_episode(
        self, ordered: list[Any], show: list[Any], *, next_episode: bool
    ) -> Any:
        anchor = self._show_anchor(show)
        if anchor is None:
            return ordered[0]
        if self._unwatched(anchor) and not next_episode:
            matching = next(
                (
                    pair
                    for pair in ordered
                    if pair[0]["content_key"] == anchor["content_key"]
                ),
                None,
            )
            if matching:
                return matching
        number = (anchor["season"], anchor["episode"])
        later = [
            pair for pair in ordered if (pair[0]["season"], pair[0]["episode"]) > number
        ]
        if not later:
            msg = "next_episode_not_downloaded"
            raise MediaError(msg)
        return later[0]

    def _series_choice(
        self, candidates: list[Any], *, limited: bool, next_episode: bool
    ) -> Any:
        unwatched = [pair for pair in candidates if self._unwatched(pair[0])]
        if not unwatched:
            msg = "no_unwatched_episode"
            raise MediaError(msg)
        show = self._preferred_show(
            unwatched, limited=limited, next_episode=next_episode
        )
        ordered = sorted(
            [pair for pair in unwatched if pair[0]["show_key"] == show],
            key=lambda pair: (pair[0]["season"], pair[0]["episode"]),
        )
        return self._anchored_episode(ordered, show, next_episode=next_episode)

    def select(
        self,
        kind: str,
        *,
        torrent_hash: str | None = None,
        root: Any = None,
        next_episode: bool = False,
    ) -> JsonObject:
        """Choose an available movie or the next episode of the anchored show."""
        if kind not in {"series", "movies", "auto"}:
            msg = "invalid_media_type"
            raise MediaError(msg)
        with self.lock:
            candidates = self._candidate_pairs(kind, torrent_hash, root)
            if not candidates:
                msg = "no_completed_media"
                raise MediaError(msg)
            if root and Path(root).is_file():
                if len(candidates) != 1:
                    msg = "ambiguous_media_asset"
                    raise MediaError(msg)
                return self.selection(*candidates[0])
            if kind == "auto":
                kind = max(candidates, key=lambda pair: pair[1]["completed_at"])[0][
                    "media_type"
                ]
                candidates = [
                    pair for pair in candidates if pair[0]["media_type"] == kind
                ]
            chosen = (
                self._series_choice(
                    candidates,
                    limited=bool(torrent_hash or root),
                    next_episode=next_episode,
                )
                if kind == "series"
                else max(
                    candidates,
                    key=lambda pair: (
                        pair[1]["completed_at"],
                        pair[1].get("length", 0),
                    ),
                )
            )
            return self.selection(*chosen)

    def progress(
        self,
        content_key: str,
        *,
        position: float,
        total: float,
        playcount: Any = None,
        now: float | None = None,
    ) -> None:
        """Persist an observed native playback sample without inferring completion."""
        with self.lock:
            content_key = _identity.canonical_key(self.state["items"], content_key)
            item = self.state["items"].get(content_key)
            if not item:
                return
            now = time.time() if now is None else now
            current = item.setdefault("progress", {})
            count = (
                _number(playcount)
                if playcount is not None
                else current.get("playcount", 0)
            )
            self.update_progress(
                content_key,
                {
                    "position": max(0, float(position)),
                    "total": max(0, float(total)),
                    "playcount": count,
                    "lastplayed": now,
                },
            )
            self.save()

    def update_progress(self, content_key: str, values: JsonObject) -> None:
        """Update progress and NFO metadata; the importing caller persists JSON once."""
        with self.lock:
            content_key = _identity.canonical_key(self.state["items"], content_key)
            item = self.state["items"][content_key]
            item.setdefault("progress", {}).update(values)
            for asset in self._available(item):
                if not item.get("ambiguous"):
                    self._nfo(item, asset)

    def find_path(self, path: str | Path) -> str | None:
        """Find the unique current owner through proven source or alias evidence."""
        with self.lock:
            owners = _identity.current_path_owners(self.state["items"], path)
            return next(iter(owners)) if len(owners) == 1 else None

    @staticmethod
    def _file_remaining(torrent: JsonObject, index: int) -> int:
        entry = torrent["files"][index]
        stats = torrent.get("fileStats") or []
        stat = stats[index] if index < len(stats) else {}
        done = _number(stat.get("bytesCompleted", entry.get("bytesCompleted")))
        return max(0, _number(entry.get("length")) - done)

    def wanted_remaining(
        self,
        torrent: JsonObject,
        *,
        add: Iterable[int] = (),
        remove: Iterable[int] = (),
    ) -> int:
        """Count remaining bytes after the proposed changes to wanted files."""
        stats = torrent.get("fileStats") or []
        indices = [
            index
            for index in range(len(torrent.get("files") or []))
            if index >= len(stats) or stats[index].get("wanted", True)
        ]
        resulting = (set(indices) - set(remove)) | set(add)
        return sum(self._file_remaining(torrent, index) for index in resulting)

    def _mapped_episode(
        self, torrent: JsonObject, digest: str, index: int, item: JsonObject
    ) -> bool:
        if index >= len(torrent["files"]):
            return False
        asset = item["assets"][f"{digest}:{index}"]
        return asset["source_path"] == str(
            Path(torrent["downloadDir"]) / torrent["files"][index]["name"]
        )

    def _queue_episodes(
        self, torrent: JsonObject, record: JsonObject, digest: str
    ) -> Any:
        pairs = [
            (int(index), self.state["items"][key])
            for index, key in record.get("file_keys", {}).items()
        ]
        episodes = [
            (index, item) for index, item in pairs if item["media_type"] == "series"
        ]
        if not episodes:
            return {"status": "not_series"}
        if any(item.get("ambiguous") for _, item in episodes):
            return {"status": "ambiguous_episodes"}
        if len({item["show_key"] for _, item in episodes}) != 1:
            return {"status": "ambiguous_episodes"}
        return self._validate_episode_files(torrent, digest, episodes)

    def _validate_episode_files(
        self, torrent: JsonObject, digest: str, episodes: list[Any]
    ) -> Any:
        media_files = [
            entry
            for entry in torrent["files"]
            if self._media_path(Path(torrent["downloadDir"]), entry) is not None
        ]
        if len(episodes) != len(media_files):
            return {"status": "ambiguous_episodes"}
        if not all(
            self._mapped_episode(torrent, digest, index, item)
            for index, item in episodes
        ):
            return {"status": "ambiguous_episodes"}
        if len({(item["season"], item["episode"]) for _, item in episodes}) != len(
            episodes
        ):
            return {"status": "duplicate_episode_variants"}
        return sorted(
            episodes, key=lambda pair: (pair[1]["season"], pair[1]["episode"])
        )

    def _queue_availability(
        self, torrent: JsonObject, eligible: list[Any], digest: str
    ) -> tuple[list[int], list[int]]:
        completed, pending = [], []
        stats = torrent.get("fileStats") or []
        for index, item in eligible:
            if item.get("progress", {}).get("playcount", 0):
                continue
            asset = item["assets"].get(f"{digest}:{index}", {})
            if _asset_available(asset):
                completed.append(index)
            elif (
                not asset.get("completed_at")
                and index < len(stats)
                and stats[index].get("wanted", True)
            ):
                pending.append(index)
        return completed, pending

    def _first_batch(
        self,
        torrent: JsonObject,
        eligible: list[Any],
        completed: list[int],
        digest: str,
    ) -> tuple[list[int], list[int]]:
        wanted = [
            index
            for index, item in eligible
            if not item.get("progress", {}).get("playcount", 0)
            and (
                index in completed
                or not item["assets"][f"{digest}:{index}"].get("completed_at")
            )
        ][:10]
        complete_indices = {
            index
            for index in range(len(torrent["files"]))
            if self._file_remaining(torrent, index) == 0
        }
        # Explicitly managed torrents include only this batch and completed seed data.
        unwanted = sorted(
            set(range(len(torrent["files"]))) - set(wanted) - complete_indices
        )
        return [index for index in wanted if index not in completed], unwanted

    def _later_batch(
        self, eligible: list[Any], completed: list[int], digest: str
    ) -> list[int]:
        return [
            index
            for index, item in eligible
            if index not in completed
            and not item.get("progress", {}).get("playcount", 0)
            and not item["assets"][f"{digest}:{index}"].get("completed_at")
        ][:10]

    def space_status(self, required: int, free_bytes: int) -> JsonObject:
        """Describe the required free space including the configured reserve."""
        return {
            "status": "low_disk",
            "required_bytes": required + self.reserve_bytes,
            "free_bytes": free_bytes,
        }

    def _refill_status(
        self, torrent: JsonObject, completed: list[int], pending: Any, free_bytes: int
    ) -> JsonObject | None:
        remaining = self.wanted_remaining(torrent)
        if remaining and free_bytes < remaining + self.reserve_bytes:
            return self.space_status(remaining, free_bytes)
        if len(completed) >= MIN_READY_EPISODES:
            return {"status": "enough_ready", "ready": len(completed)}
        if pending:
            return {
                "status": "pending",
                "ready": len(completed),
                "pending": len(pending),
            }
        return None

    def _batch_plan(
        self,
        torrent: JsonObject,
        wanted: list[int],
        unwanted: list[int],
        completed: list[int],
        *,
        free_bytes: int,
    ) -> JsonObject:
        initial = (
            not self.state["torrents"]
            .get(str(torrent["hashString"]).lower(), {})
            .get("queue_initialized")
        )
        if not wanted and not unwanted and not initial:
            status = (
                "exhausted" if len(completed) < MIN_READY_EPISODES else "enough_ready"
            )
            return {"status": status, "ready": len(completed)}
        missing = self.wanted_remaining(torrent, add=wanted, remove=unwanted)
        if wanted and free_bytes < missing + self.reserve_bytes:
            return self.space_status(missing, free_bytes)
        return {
            "status": "plan",
            "files_wanted": wanted,
            "files_unwanted": unwanted,
            "required_bytes": missing,
            "initial": initial,
            "ready": len(completed),
        }

    def queue_plan(self, torrent: JsonObject, *, free_bytes: int) -> JsonObject:
        """Plan an explicitly managed batch without changing Transmission."""
        digest = str(torrent.get("hashString") or "").lower()
        with self.lock:
            record = self.state["torrents"].get(digest, {})
            if not self.state["sources"].get(digest, {}).get("managed_queue", False):
                return {"status": "unmanaged"}
            if not torrent.get("files"):
                return {"status": "awaiting_metadata"}
            ordered = self._queue_episodes(torrent, record, digest)
            if isinstance(ordered, dict):
                return ordered
            if _number(torrent.get("status")) == 0 and record.get("queue_initialized"):
                return {"status": "paused"}
            today = datetime.now(UTC).date().isoformat()
            eligible = [
                (index, item)
                for index, item in ordered
                if not item.get("aired") or item["aired"] <= today
            ]
            completed, pending = self._queue_availability(torrent, eligible, digest)
            initial = not record.get("queue_initialized")
            if initial:
                wanted, unwanted = self._first_batch(
                    torrent, eligible, completed, digest
                )
            else:
                status = self._refill_status(torrent, completed, pending, free_bytes)
                if status:
                    return status
                wanted, unwanted = self._later_batch(eligible, completed, digest), []
            return self._batch_plan(
                torrent, wanted, unwanted, completed, free_bytes=free_bytes
            )

    def queue_applied(self, digest: str, plan: JsonObject) -> None:
        """Record a successfully applied file selection."""
        with self.lock:
            record = self.state["torrents"].get(digest)
            if record is not None and plan.get("status") == "plan":
                record["queue_initialized"] = True
                record["last_batch"] = plan.get("files_wanted", [])
                record["queued_at"] = time.time()
                self.save()

    def summary(self) -> JsonObject:
        """Return aggregate catalogue status without private file metadata."""
        with self.lock:
            items = self.state["items"].values()
            return {
                "items": len(self.state["items"]),
                "available": sum(bool(self._available(item)) for item in items),
                "watched": sum(
                    item.get("progress", {}).get("playcount", 0) > 0
                    for item in self.state["items"].values()
                ),
                "archived_torrents": sum(
                    bool(row.get("archive_file"))
                    for row in self.state["torrents"].values()
                ),
                "pending_scan": list(self.state.get("pending_scan", [])),
            }

    def has_ready_selection(
        self, kind: str, *, root: Path, torrent_hash: str | None = None
    ) -> bool:
        """Check the exact manual scope without refreshing or registering files."""
        try:
            self.select(kind, root=root, torrent_hash=torrent_hash)
        except MediaError as error:
            if str(error) not in {
                "no_completed_media",
                "no_unwatched_episode",
                "next_episode_not_downloaded",
                "ambiguous_media_asset",
            }:
                raise
            if str(error) != "no_completed_media" or torrent_hash:
                return False
            return self._has_ready_manual_file(kind, root)
        return True

    def _has_ready_manual_file(self, kind: str, root: Path) -> bool:
        """Allow a registered completion-verified exact file in this scope."""
        if not root.is_file():
            return False
        try:
            selected = self.select_manual_file(root)
        except MediaError as error:
            if str(error) not in {"manual_file_unavailable", "media_file_unavailable"}:
                raise
            return False
        return kind in {"auto", selected["media_type"]}

    def _retain_native_numbering(
        self, metadata: JsonObject, path: Path, torrent: JsonObject
    ) -> JsonObject:
        """Retain authoritative numbering only for the same existing torrent asset."""
        previous = self.state["items"].get(self.find_path(path), {})
        if not metadata.get("ambiguous") or not previous.get(
            "native_episode_identified"
        ):
            return metadata
        if not any(
            asset.get("torrent_hash") == str(torrent["hashString"]).lower()
            and _identity.asset_claims_path(asset, path)
            for asset in previous.get("assets", {}).values()
        ):
            return metadata
        fields = {
            "title",
            "season",
            "episode",
            "aired",
            "show_key",
            "show_title",
            "show_provider_ids",
            "provider_key",
            "provider_ids",
            "identity_basis",
            "native_episode_identified",
        }
        return {
            **metadata,
            **{field: previous[field] for field in fields if field in previous},
            "ambiguous": False,
        }

    def retired_alias_owners(self, path: str | Path) -> set[str]:
        """Identify retired generated aliases without resolving replacement bytes."""
        return _identity.retired_alias_owners(self.state["items"], path)

    def native_path_owner(self, path: str | Path) -> tuple[str | None, bool]:
        """Keep a historical alias distinct from its current symlink target."""
        direct = _identity.current_path_owners(
            self.state["items"], path, bound_only=True
        )
        retired = self.retired_alias_owners(path)
        if direct and _identity.current_alias_precedes_history(
            self.state["items"], path, direct, retired
        ):
            return (next(iter(direct)) if len(direct) == 1 else None), False
        if retired:
            return (next(iter(retired)) if len(retired) == 1 else None), True
        return self.find_path(path), False


def _seconds(value: Any) -> float:
    return _parsing.seconds(value, _number)


class MediaServices(NamedTuple):
    """Explicit native callbacks shared by the observer and one-shot importer."""

    kodi_rpc: RPC
    torrent_rpc: RPC | None
    torrents: Callable[[], list[JsonObject]] | None
    kodi_running: Callable[[], bool]
    audit: Callable[..., None]
    torrent_rpc_bound: Callable[[str, JsonObject, JsonObject], Any] | None = None
    playback_torrents: Callable[[], list[JsonObject]] | None = None


class MediaController(_torrent_module.TorrentOperations):
    """Serialize catalogue/queue work; poll the real player without turning it on."""

    def __init__(
        self,
        catalog: MediaCatalog,
        services: MediaServices,
        *,
        writer_lease: Any = None,
    ) -> None:
        """Bind service callbacks without starting a worker or native service."""
        self.catalog = catalog
        self.writer_lease = writer_lease
        self.closed = False
        self.queue_snapshot_uncertain = False
        self.external_reservation = None
        self.rpc = services.kodi_rpc
        self.torrent_rpc = services.torrent_rpc
        self.torrent_rpc_bound = services.torrent_rpc_bound
        self.torrents = services.torrents
        self.playback_torrents = services.playback_torrents
        self.kodi_running = services.kodi_running
        self.audit = services.audit
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.thread = None
        self.active = None
        self.last_result = {"indexing": "not_checked", "queue": []}
        self.last_error = None
        self.import_counts = {}
        self.scan_started = None
        self.scan_revision = None

    def _ensure_open(self) -> None:
        if self.closed or self.stop.is_set():
            message = "media_controller_closed"
            raise MediaError(message)

    def add_local(
        self,
        paths: Iterable[Path],
        kind: str,
        *,
        deadline: float | None = None,
        download_source: JsonObject | None = None,
    ) -> JsonObject:
        """Register manual files only while this controller owns its writer lease."""
        with (
            playback_lock(self.lock, deadline),
            playback_lock(self.catalog.lock, deadline),
        ):
            self._ensure_open()
            if download_source is None:
                paths = self.catalog.new_local_paths(paths, deadline)
            return self.catalog.add_local(
                paths, kind, deadline=deadline, download_source=download_source
            )

    def _all(self, method: str, key: str, properties: list[str]) -> list[JsonObject]:
        rows, start = [], 0
        while True:
            result = self.rpc(
                method,
                {
                    "properties": properties,
                    "limits": {"start": start, "end": start + 40},
                },
            )
            page = result.get(key) or []
            rows.extend(page)
            start += len(page)
            if not page or start >= result.get("limits", {}).get("total", start):
                return rows

    _native_key = staticmethod(_parsing.native_key)

    def _prune_native_observations(
        self, batches: tuple[tuple[str, list[JsonObject]], ...]
    ) -> None:
        _identity.prune_native_observations(
            self.catalog.state["items"], batches, self._native_key
        )

    def import_library(self, *, restore: bool = False) -> JsonObject:
        """Read existing state, including missing files; no cleanup or SQL access."""
        with self.lock:
            self._ensure_open()
            shows = self._all(
                "VideoLibrary.GetTVShows", "tvshows", ["title", "uniqueid"]
            )
            show_map = {row["tvshowid"]: row for row in shows}
            movies = self._all(
                "VideoLibrary.GetMovies",
                "movies",
                [
                    "title",
                    "year",
                    "file",
                    "uniqueid",
                    "playcount",
                    "lastplayed",
                    "resume",
                ],
            )
            episodes = self._all(
                "VideoLibrary.GetEpisodes",
                "episodes",
                [
                    "title",
                    "file",
                    "uniqueid",
                    "playcount",
                    "lastplayed",
                    "resume",
                    "season",
                    "episode",
                    "showtitle",
                    "tvshowid",
                    "firstaired",
                ],
            )
            with self.catalog.lock:
                counts = {
                    "movies": 0,
                    "episodes": 0,
                    "resume": 0,
                    "watched": 0,
                    "restored": 0,
                }
                batches = (("movies", movies), ("series", episodes))
                labels = _identity.native_label_batch(self.catalog.state["items"])
                self._prune_native_observations(batches)
                imported = []
                self._native_import_edits = {}
                self._native_import_time = time.time()
                self._native_label_candidates = labels
                try:
                    _identity.prepare_native_label_plans(
                        self.catalog.state,
                        episodes,
                        labels,
                        _torrent_module,
                        {
                            "metadata": lambda row: self._native_metadata(
                                row, "series", show_map
                            ),
                            "native": self._native_progress,
                            "apply": self._import_progress,
                            "edits": self._native_import_edits,
                            "combined_name": lambda name: (
                                _parsing.multiple_filename_episodes(name, EPISODE)
                            ),
                        },
                    )
                    for kind, rows in batches:
                        for row in rows:
                            key = self._import_row(
                                row, kind, show_map, restore=False, counts=counts
                            )
                            imported.append((kind, row, key))
                    self._native_import_edits = None
                    self._native_import_time = None
                    if restore:
                        counts["restored"] = self._restore_imported_rows(imported)
                    _identity.publish_native_labels(
                        self.catalog.state, labels, _torrent_module.asset_instance
                    )
                    _identity.sync_native_metadata(self.catalog, imported)
                finally:
                    self._native_import_edits = None
                    self._native_label_candidates = None
                    self._native_import_time = None
                self.catalog.save()
                self.import_counts = counts
                self.audit("media_import", **counts)
                return counts

    def _restore_imported_rows(
        self, rows: list[tuple[str, JsonObject, str | None]]
    ) -> int:
        return _identity.restore_native_rows(
            self.catalog.state, rows, self._native_progress, self._import_progress
        )

    def _file_history_metadata(self, file: str) -> JsonObject:
        key, _retired = self.catalog.native_path_owner(file)
        known = self.catalog.state["items"].get(key)
        return _identity.file_history_metadata(file, known)

    def import_file_history(self, rows: list[JsonObject]) -> dict[str, int]:
        """Preserve uncatalogued native files by exact path without needing media."""
        counts = {"movies": 0, "episodes": 0, "resume": 0, "watched": 0, "restored": 0}
        with self.lock, self.catalog.lock:
            self._ensure_open()
            for row in rows:
                file = row.get("file")
                if not isinstance(file, str) or not file.startswith("/"):
                    continue
                metadata = self._file_history_metadata(file)
                self._import_metadata_row(row, metadata, restore=False, counts=counts)
            self.catalog.save()
        result = {
            "files": counts["movies"] + counts["episodes"],
            "watched": counts["watched"],
            "resume": counts["resume"],
        }
        self.audit("media_import_files", **result)
        return result

    @staticmethod
    def _native_metadata(
        row: JsonObject, kind: str, show_map: dict[int, JsonObject]
    ) -> JsonObject:
        return _parsing.native_metadata(row, kind, show_map, _number, _identity)

    @staticmethod
    def _native_progress(row: JsonObject) -> JsonObject:
        return _parsing.native_progress(row, _number, _played_at)

    def _import_row(
        self,
        row: JsonObject,
        kind: str,
        show_map: dict[int, JsonObject],
        *,
        restore: bool,
        counts: dict[str, int],
    ) -> str | None:
        if not isinstance(row.get("file"), str) or not row["file"]:
            return None
        metadata = self._native_metadata(row, kind, show_map)
        return self._import_metadata_row(row, metadata, restore=restore, counts=counts)

    def _import_metadata_row(
        self,
        row: JsonObject,
        metadata: JsonObject,
        *,
        restore: bool,
        counts: dict[str, int],
    ) -> str | None:
        file = row.get("file")
        if not isinstance(file, str) or not file:
            return None
        if _identity.native_alias_unverified(self.catalog.state["items"], file):
            return None
        kind = metadata["media_type"]
        native = self._native_progress(row)
        pending = getattr(self, "_native_label_candidates", None)
        pending = _parsing.native_row_context(pending, row, metadata, native)
        try:
            owner = _identity.native_planned_owner(
                self.catalog.state, file, self.catalog.native_path_owner(file), pending
            )
            existing_key, retired_alias = _identity.native_metadata_owner(
                self.catalog.state, file, metadata, owner, row
            )
            if existing_key:
                metadata["content_key"] = existing_key
                if not retired_alias:
                    _identity.normalize_migrated_native_title(
                        metadata, self.catalog.state["items"][existing_key]
                    )
            metadata, native_file = self.catalog.resolve_path_metadata(
                metadata, file, retired=retired_alias, pending=pending
            )
        except (MediaError, ValueError) as error:
            if _identity.native_path_refusal(error):
                return None
            raise
        item = _identity.native_import_item(
            self.catalog.state,
            metadata,
            (native_file, file),
            (existing_key, retired_alias),
            pending,
        )
        key = item["content_key"]
        observed = _identity.native_label_observation(item, file)
        restored, accepted = self._import_progress(
            row, kind, item, native, restore=restore
        )
        if (
            not retired_alias
            and accepted
            and kind == "series"
            and _parsing.multiple_filename_episodes(Path(file).name, EPISODE)
        ):
            _identity.record_native_label(
                self.catalog.state,
                item,
                {
                    "file": file,
                    "previous": observed,
                    "native": native,
                    "accepted": accepted,
                },
                _torrent_module.asset_instance,
                pending=getattr(self, "_native_label_candidates", None),
            )
        counts["restored"] += restored
        counts["episodes" if kind == "series" else "movies"] += 1
        counts["resume"] += native["position"] > 0
        counts["watched"] += native["playcount"] > 0
        return key

    def _initial_native_progress(
        self, item: JsonObject, native: JsonObject, observed: JsonObject
    ) -> JsonObject | None:
        previous = item.get("progress") or {}
        active = _identity.native_import_active(
            self.catalog.state,
            self.active,
            item["content_key"],
            getattr(self, "_native_label_candidates", None),
        )
        if (
            observed
            or previous.get("lastplayed", 0) != native["lastplayed"]
            or item.get("native_edit_at")
            or active
        ):
            return None
        return {
            **native,
            **{
                field: max(previous.get(field, 0), native[field])
                for field in ("position", "total", "playcount")
            },
        }

    _native_observation_changed = staticmethod(_parsing.native_observation_changed)

    def _native_edit_allowed(
        self,
        row: JsonObject,
        item: JsonObject,
        observed: JsonObject,
        native: JsonObject,
    ) -> bool:
        edited = self._native_observation_changed(row, observed, native)
        reset = _parsing.native_progress_reset(row, observed, native, edited=edited)
        if (reset or edited) and _identity.native_edit_wins_batch(
            getattr(self, "_native_import_edits", None),
            item["content_key"],
            native["lastplayed"],
            reset=reset,
        ):
            item["native_edit_at"] = (
                getattr(self, "_native_import_time", None) or time.time()
            )
            observed["edit_at"] = item["native_edit_at"]
            return True
        return False

    def _write_import_progress(self, item: JsonObject, values: JsonObject) -> None:
        """Defer NFO writes until a native batch has settled its final identity."""
        if getattr(self, "_native_label_candidates", None) is not None:
            item.setdefault("progress", {}).update(values)
        else:
            self.catalog.update_progress(item["content_key"], values)

    def _import_progress(
        self,
        row: JsonObject,
        kind: str,
        item: JsonObject,
        native: JsonObject,
        *,
        restore: bool,
    ) -> tuple[bool, bool]:
        previous = item.get("progress") or {}
        key = self._native_key(row, kind)
        observations = item.setdefault("native_observations", {})
        observed = observations.get(key, {})
        edited = self._native_edit_allowed(row, item, observed, native)
        different = any(
            previous.get(field, 0) != native[field]
            for field in ("position", "playcount")
        )
        active = _identity.native_import_active(
            self.catalog.state,
            self.active,
            item["content_key"],
            getattr(self, "_native_label_candidates", None),
        )
        restored = False
        newer = native["lastplayed"] > max(
            previous.get("lastplayed", 0), item.get("native_edit_at", 0)
        )
        initial = self._initial_native_progress(item, native, observed)
        accepted = not previous or newer or edited or initial is not None
        if accepted:
            self._write_import_progress(item, native if initial is None else initial)
        elif restore and different and not active:
            self._restore_native(row, kind, previous)
            restored = True
        if restored or not different:
            observed["edit_at"] = item.get("native_edit_at", 0)
        if key:
            observations[key] = {
                "file": row["file"],
                "progress": dict(previous if restored else native),
                "edit_at": observed.get("edit_at", 0),
            }
        return restored, accepted

    def _restore_native(self, row: JsonObject, kind: str, previous: JsonObject) -> None:
        setter = (
            "VideoLibrary.SetEpisodeDetails"
            if kind == "series"
            else "VideoLibrary.SetMovieDetails"
        )
        id_field = "episodeid" if kind == "series" else "movieid"
        params = {
            id_field: row[id_field],
            "playcount": previous.get("playcount", 0),
            "resume": {
                field: previous.get(field, 0) for field in ("position", "total")
            },
        }
        if previous.get("lastplayed"):
            params["lastplayed"] = (
                datetime.fromtimestamp(previous["lastplayed"], UTC)
                .astimezone()
                .strftime("%Y-%m-%d %H:%M:%S")
            )
        self.rpc(setter, params)

    def _apply_final_progress(self, saved: JsonObject, details: JsonObject) -> None:
        """Commit a final native sample only while its path has the saved owner."""
        with self.catalog.lock:
            if self.catalog.find_path(saved["file"]) != saved["key"]:
                return
            item = self.catalog.state["items"][saved["key"]]
            observations = [
                observed
                for observed in item.get("native_observations", {}).values()
                if _within(Path(saved["file"]), Path(observed["file"]))
            ]
            native = self._native_progress(details)
            progress = _identity.native_final_progress(
                saved,
                native,
                observations,
                has_position="position" in (details.get("resume") or {}),
                current_lastplayed=max(
                    item.get("progress", {}).get("lastplayed", 0),
                    item.get("native_edit_at", 0),
                ),
            )
            if progress is None:
                return
            for observed in observations:
                observed["progress"] = dict(native)
            self.catalog.progress(saved["key"], **progress)

    def _finalize(self) -> None:
        saved, self.active = self.active, None
        if not saved:
            return
        saved["key"] = _identity.canonical_key(
            self.catalog.state["items"], saved["key"]
        )
        if self.catalog.find_path(saved["file"]) != saved["key"]:
            return
        try:
            details = self.rpc(
                "Files.GetFileDetails",
                {
                    "file": saved["file"],
                    "media": "video",
                    "properties": ["playcount", "lastplayed", "resume"],
                },
            ).get("filedetails", {})
            self._apply_final_progress(saved, details)
        except (RuntimeError, OSError, KeyError, ValueError) as exc:
            # The periodic sample is already durable. A deleted previous file must
            # not prevent the next playlist item from receiving progress updates.
            self.audit(
                "media_finalize",
                outcome="native_details_unavailable",
                error_class=type(exc).__name__,
            )

    def capture(self) -> None:
        """Sample active playback without starting Kodi or another device."""
        with self.lock:
            self._ensure_open()
            if not self.kodi_running():
                self.active = None
                return
            players = self.rpc("Player.GetActivePlayers", {})
            player = next((row for row in players if row.get("type") == "video"), None)
            if not player:
                self._finalize()
                return
            player_id = player["playerid"]
            item = self.rpc(
                "Player.GetItem", {"playerid": player_id, "properties": ["file"]}
            ).get("item", {})
            file = item.get("file") or ""
            key = self.catalog.find_path(file)
            if self.active:
                self.active["key"] = _identity.canonical_key(
                    self.catalog.state["items"], self.active["key"]
                )
            if self.active and (
                self.active["key"] != key or self.active["file"] != file
            ):
                self._finalize()
            if not key:
                return
            values = self.rpc(
                "Player.GetProperties",
                {"playerid": player_id, "properties": ["time", "totaltime", "speed"]},
            )
            confirmed = self.rpc(
                "Player.GetItem", {"playerid": player_id, "properties": ["file"]}
            ).get("item", {})
            if confirmed.get("file") != file:
                self._finalize()
                return
            position, total = (
                _seconds(values.get("time")),
                _seconds(values.get("totaltime")),
            )
            previous = self.catalog.state["items"][key].get("progress", {})
            self.active = {
                "key": key,
                "file": file,
                "position": position,
                "total": total,
                "playcount": previous.get("playcount", 0),
                "clock_confirmed": bool(
                    position or total or (self.active or {}).get("clock_confirmed")
                ),
            }
            if position == total == 0:
                self.active["total"] = previous.get("total", 0)
                return
            # Kodi itself decides watched state. Crossing a percentage or downloading
            # a file never marks it watched; native playcount is authoritative.
            self.catalog.progress(
                key,
                position=position,
                total=total,
                playcount=previous.get("playcount", 0),
            )

    def refresh_for_playback(self, deadline: float) -> JsonObject:
        """Refresh completed files within one budget without running any queue."""
        with playback_lock(self.lock, deadline):
            self._ensure_open()
            snapshots = (self.playback_torrents or self.torrents)()
            with playback_lock(self.catalog.lock, deadline):
                return self._catalogue_refresh(snapshots, deadline=deadline)

    def _refresh_queue_plans(
        self, snapshots: list[JsonObject], plans: dict[str, JsonObject]
    ) -> None:
        for torrent in snapshots:
            digest = str(torrent.get("hashString") or "").lower()
            if digest not in plans:
                plan = self._queue_safely(torrent, snapshots)
                if plan:
                    plans[digest] = plan
            if self.queue_snapshot_uncertain:
                break

    def refresh(self, *, scan: bool = True) -> JsonObject:
        """Guard downloads, update the catalogue, and optionally index pending files."""
        with self.lock:
            self._ensure_open()
            self.queue_snapshot_uncertain = False
            snapshots = self.torrents()
            plans = self._emergency_guards(snapshots)
            result = self._catalogue_refresh(snapshots)
            if result["catalogue"] == "ready" and not self.queue_snapshot_uncertain:
                self._refresh_queue_plans(snapshots, plans)
            result.update(
                {
                    "queue": list(plans.values()),
                    "queue_refresh_pending": self.queue_snapshot_uncertain,
                    "indexing": "deferred_kodi_off",
                    "pending_scan": list(self.catalog.state.get("pending_scan", [])),
                }
            )
            self.last_result = result
            self.last_error = (
                None if result["catalogue"] == "ready" else "catalogue_unavailable"
            )
            if scan and result["catalogue"] == "ready":
                self.index_pending()
            return result

    def index_pending(self) -> None:
        """Native Kodi failure must not prevent Transmission watchdog progress."""
        with self.lock:
            self._ensure_open()
            if not self.kodi_running():
                self.scan_started = None
                self.scan_revision = None
                self.last_result["indexing"] = "deferred_kodi_off"
                return
            try:
                scanning = self.rpc(
                    "XBMC.GetInfoBooleans", {"booleans": ["Library.IsScanningVideo"]}
                ).get("Library.IsScanningVideo", False)
                if (
                    self.scan_started is not None
                    and not scanning
                    and time.monotonic() - self.scan_started >= 1
                ):
                    self.import_library(restore=True)
                    with self.catalog.lock:
                        if self.scan_revision == self.catalog.state.get(
                            "scan_revision", 0
                        ):
                            self.catalog.state["pending_scan"] = []
                        self.catalog.save()
                    self.scan_started = None
                if (
                    self.catalog.state.get("pending_scan")
                    and not scanning
                    and self.scan_started is None
                ):
                    self.import_library(restore=False)
                    self.rpc("VideoLibrary.Scan", {"showdialogs": False})
                    self.scan_started = time.monotonic()
                    self.scan_revision = self.catalog.state.get("scan_revision", 0)
                self.last_result["indexing"] = (
                    "scanning" if scanning or self.scan_started is not None else "ready"
                )
            except (RuntimeError, OSError, ValueError, KeyError) as exc:
                self.scan_started = None
                self.scan_revision = None
                self.last_result["indexing"] = "kodi_unavailable"
                self.last_error = type(exc).__name__
                self.audit(
                    "media_index", outcome="failed", error_class=type(exc).__name__
                )

    def register_source(self, payload: JsonObject) -> JsonObject:
        """Register public provenance and explicit queue intent for a torrent."""
        if not self.lock.acquire(timeout=2):
            message = "source_registration_busy"
            raise MediaError(message)
        try:
            self._ensure_open()
            self._validate_source_registration(payload)
            result = self.catalog.register_source(payload)
            self.wake.set()
            source = self.catalog.state["sources"][result["torrent_hash"]]
            return {
                **result,
                "queue": {
                    "status": "setup_pending"
                    if source.get("managed_queue")
                    else "unmanaged"
                },
                "indexing": self.last_result.get("indexing", "not_checked"),
            }
        finally:
            self.lock.release()

    def status(self) -> JsonObject:
        """Return catalogue, queue, indexing, and worker status."""
        with self.lock:
            return {
                **self.catalog.summary(),
                "indexing": self.last_result.get("indexing"),
                "queue": self.last_result.get("queue", []),
                "last_error": self.last_error,
                "imported": self.import_counts,
                "monitor_running": bool(self.thread and self.thread.is_alive()),
            }

    def start_monitor(self) -> None:
        """Start one observer thread without powering playback devices."""
        with self.lock:
            self._ensure_open()
            if self.thread:
                return
            thread = threading.Thread(
                target=self._monitor, name="kodi-media", daemon=True
            )
            thread.start()
            self.thread = thread

    def _refresh_due(self, refreshed: float) -> bool:
        pending = any(
            row.get("status") == "metadata_pending"
            for row in self.last_result.get("queue", [])
        )
        return self.wake.is_set() or time.monotonic() - refreshed >= (
            5 if pending else 30
        )

    def _poll_library(self, *, imported: bool, due: bool) -> bool:
        running = self.kodi_running()
        if running and (not imported or due):
            try:
                self.import_library(restore=False)
            except (OSError, RuntimeError, ValueError, TypeError, LookupError):
                self.scan_started = None
                self.scan_revision = None
                raise
            imported = True
        if not running:
            self.scan_started = None
            self.scan_revision = None
            imported = False
        self.capture()
        if due:
            self.index_pending()
        return imported

    def _monitor(self) -> None:
        refreshed, imported = 0, False
        while not self.stop.is_set():
            due = False
            try:
                due = self._refresh_due(refreshed)
                if due:
                    self.wake.clear()
                    self.refresh(scan=False)
                    refreshed = time.monotonic()
            except (OSError, RuntimeError, ValueError, TypeError, LookupError) as exc:
                self.last_error = type(exc).__name__
                self.audit(
                    "media_queue", outcome="failed", error_class=type(exc).__name__
                )
            try:
                imported = self._poll_library(imported=imported, due=due)
            except (OSError, RuntimeError, ValueError, TypeError, LookupError) as exc:
                self.last_error = type(exc).__name__
                self.audit(
                    "media_monitor", outcome="failed", error_class=type(exc).__name__
                )
            self.stop.wait(5)

    def _close_metadata(self) -> None:
        for digest, record in self.catalog.state["torrents"].items():
            if record.get("metadata_fetch", {}).get("phase") not in {
                "arming",
                "fetching",
            }:
                continue
            try:
                self._finish_metadata(digest, record, "interrupted")
            except (RuntimeError, OSError, ValueError, KeyError) as exc:
                self.last_error = "metadata_cleanup_pending"
                self.audit(
                    "media_metadata_cleanup",
                    outcome="failed",
                    error_class=type(exc).__name__,
                )
        self.catalog.save()

    def close(self) -> None:
        """Reject later writers, stop observation, restore limits, and flush state."""
        try:
            with self.lock:
                if not self.closed:
                    self.closed = True
                    self.stop.set()
                    self.wake.set()
                    self._close_metadata()
        finally:
            if self.thread and self.thread is not threading.current_thread():
                self.thread.join(timeout=5)
            with self.lock:
                if self.writer_lease and (
                    not self.thread or not self.thread.is_alive()
                ):
                    self.writer_lease.close()
                    self.writer_lease = None


def select_for_playback(
    catalog: MediaCatalog,
    payload: JsonObject,
    resolve_hash: Callable[..., str | None],
    *,
    deadline: float,
    allow_ambiguous_local: bool = False,
) -> JsonObject:
    """Resolve a ready asset within one budget before any power action."""
    key = payload.get("content_key")
    if key:
        return catalog_read(
            catalog,
            "select_exact",
            str(key),
            payload.get("torrent_hash"),
            payload.get("asset_id"),
            deadline=deadline,
            allow_ambiguous_local=allow_ambiguous_local,
        )
    digest = resolve_hash(payload, deadline=deadline)
    return catalog_read(
        catalog,
        "select",
        str(payload.get("media_type") or "movies"),
        torrent_hash=digest,
        root=payload.get("path"),
        next_episode=payload.get("next_episode") is True,
        deadline=deadline,
    )


def selection_torrent_hash(
    payload: JsonObject,
    read_torrents: Callable[..., list[JsonObject]],
    *,
    deadline: float | None = None,
) -> str | None:
    """Resolve a strict torrent identity, bounding any legacy native ID lookup."""
    digest = payload.get("torrent_hash")
    if digest not in (None, ""):
        if not isinstance(digest, str) or not HASH.fullmatch(digest.lower()):
            message = "invalid_torrent_hash"
            raise MediaError(message)
        return digest.lower()
    torrent_id = payload.get("torrent_id")
    if torrent_id in (None, ""):
        return None
    if isinstance(torrent_id, bool) or not str(torrent_id).isdigit():
        message = "invalid_torrent_id"
        raise MediaError(message)
    rows = (
        read_torrents()
        if deadline is None
        else read_torrents(timeout=min(2, playback_remaining(deadline) / 2))
    )
    if deadline is not None:
        playback_remaining(deadline)
    matches = [row for row in rows if str(row.get("id")) == str(torrent_id)]
    if len(matches) != 1:
        message = "torrent_selection_unavailable"
        raise MediaError(message)
    digest = str(matches[0].get("hashString") or "").lower()
    if not HASH.fullmatch(digest):
        message = "torrent_selection_unavailable"
        raise MediaError(message)
    return digest
