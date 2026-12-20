"""Transmission transport, instance checks and controller queue operations."""

from __future__ import annotations

import copy
import ctypes
import errno
import hashlib
import importlib.util
import json
import os
import re
import shutil
import stat as stat_module
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from http import HTTPStatus
from pathlib import Path
from typing import Any, NamedTuple

JsonObject = dict[str, Any]
RPC = Callable[[str, JsonObject], Any]
DAEMON_EPOCH = re.compile(
    r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}:[1-9][0-9]*:[0-9]+"
)

MOVIE_EXTRA = re.compile(
    r"(?i)(?:^|[ ._-])(?:trailers?|teasers?|featurettes?|bonus|extras?)"
    r"(?:[ ._-][0-9]+)?$"
)


class MediaError(RuntimeError):
    """A safe machine-readable media error for the host bridge."""


def playback_remaining(deadline: float, *, reserve: float = 0) -> float:
    """Return the request budget or reject an expired playback step."""
    remaining = deadline - time.monotonic()
    if remaining <= reserve:
        message = "playback_deadline_exceeded"
        raise MediaError(message)
    return remaining


def ingestion_checkpoint(deadline: float | None) -> None:
    """Stop a timed ingestion batch before its next filesystem operation."""
    if deadline is not None:
        playback_remaining(deadline)


@contextmanager
def playback_lock(lock: Any, deadline: float | None = None) -> Iterator[None]:
    """Acquire a catalogue or controller lock within the request budget."""
    if deadline is None:
        with lock:
            yield
        return
    if not lock.acquire(timeout=playback_remaining(deadline)):
        message = "playback_deadline_exceeded"
        raise MediaError(message)
    try:
        playback_remaining(deadline)
        yield
        playback_remaining(deadline)
    finally:
        lock.release()


def catalog_read(
    catalog: Any, method: str, *args: Any, deadline: float, **kwargs: Any
) -> Any:
    """Read one committed catalogue state without waiting past a request."""
    with playback_lock(catalog.lock, deadline):
        return copy.deepcopy(getattr(catalog, method)(*args, **kwargs))


def manual_replay_allowed(error: Exception, payload: JsonObject, root: Path) -> bool:
    """Allow watched replay only for an explicit directory without next intent."""
    return (
        str(error) == "no_unwatched_episode"
        and root.is_dir()
        and not payload.get("next_episode")
    )


def _manual_pending_asset(
    item: JsonObject, root: Path, digest: str | None, contains: Callable[..., bool]
) -> bool:
    return any(
        asset.get("known_incomplete")
        and not asset.get("superseded_by")
        and not asset.get("superseded_asset_id")
        and (not digest or asset.get("torrent_hash") == digest)
        and contains(Path(asset["source_path"]), root)
        for asset in item.get("assets", {}).values()
    )


class ManualReplayServices(NamedTuple):
    """Existing scope, readiness and chooser functions used for explicit replay."""

    chooser: Callable[..., Path]
    contains: Callable[..., bool]
    candidates: Callable[..., list[Any]]
    unwatched: Callable[[JsonObject], bool]


def manual_series_replay(
    catalog: Any, root: Path, digest: str | None, services: ManualReplayServices
) -> JsonObject:
    """Replay a verified watched scope without masking its pending episodes."""
    if any(
        item.get("media_type") == "series"
        and not item.get("ambiguous")
        and services.unwatched(item)
        and _manual_pending_asset(item, root, digest, services.contains)
        for item in catalog.state["items"].values()
    ):
        message = "next_episode_not_downloaded"
        raise MediaError(message)
    pairs = services.candidates("series", digest, root)
    if not pairs:
        message = "no_completed_media"
        raise MediaError(message)
    chosen = services.chooser(
        [Path(asset["source_path"]) for _, asset in pairs], "series"
    )
    pair = next(pair for pair in pairs if Path(pair[1]["source_path"]) == chosen)
    return catalog.selection(*pair)


def media_type_probe(
    root: Path,
    candidates: Iterable[Path],
    payload: JsonObject,
    torrent: JsonObject | None,
    contains: Callable[[Path, Path], bool],
) -> str:
    """Collect existing explicit release evidence without inferring from count."""
    labels = []
    if torrent and isinstance(torrent.get("labels"), list):
        labels = [str(label) for label in torrent.get("labels") or []]
    texts = [
        str(payload.get("name") or ""),
        str(payload.get("title") or ""),
        str(root),
        str(torrent.get("name") or "") if torrent else "",
        " ".join(labels),
    ]
    texts.extend(
        str(path.relative_to(root)) if contains(root, path) else str(path)
        for path in candidates
    )
    return "\n".join(text for text in texts if text)


def _local_file_snapshot(
    catalog: Any,
    candidate: str | Path,
    kind: str,
    context: Callable[[Path, str], tuple[Path, str, str]],
    *,
    verified_download: bool = False,
) -> JsonObject | None:
    path = Path(candidate).resolve()
    if not path.is_file() or path.suffix.lower() not in catalog.video_suffixes:
        return None
    length = path.stat().st_size
    if length < (1 if verified_download else catalog.minimum_size):
        return None
    base, relative, title = context(path, kind)
    digest = hashlib.sha256(("local:" + str(path)).encode()).hexdigest()
    return {
        "hashString": digest,
        "name": title,
        "downloadDir": str(base),
        "_manual_local": True,
        "status": 0,
        "files": [
            {
                "name": relative,
                "length": length,
                "bytesCompleted": length,
                "_verified_web_video": verified_download,
            }
        ],
        "fileStats": [{"wanted": True, "bytesCompleted": length}],
    }


def new_local_paths(
    catalog: Any, paths: Iterable[Path], deadline: float | None = None
) -> list[Path]:
    """Discover only paths without a prior authoritative torrent association."""
    candidates = []
    for path in paths:
        if deadline is not None:
            playback_remaining(deadline)
        if not catalog.known_under(path):
            candidates.append(path)
    return candidates


def local_file_batch(  # noqa: PLR0913 - preserve batch API and explicit verification
    catalog: Any,
    paths: Iterable[str | Path],
    kind: str,
    *,
    context: Callable[[Path, str], tuple[Path, str, str]],
    deadline: float | None,
    verified_download: bool = False,
) -> tuple[list[JsonObject], JsonObject]:
    """Plan one local batch without changing catalogue state or writing files."""
    torrents, sources = [], {}
    fields = {
        "source_name": "Локальный файл",
        "media_type": kind if kind in {"movies", "series"} else "auto",
        "managed_queue": False,
    }
    for candidate in paths:
        if deadline is not None:
            playback_remaining(deadline)
        torrent = _local_file_snapshot(
            catalog, candidate, kind, context, verified_download=verified_download
        )
        if torrent is not None:
            digest = torrent["hashString"]
            sources[digest] = {**catalog.state["sources"].get(digest, {}), **fields}
            torrents.append(torrent)
    if deadline is not None:
        playback_remaining(deadline)
    if not torrents:
        message = "no_completed_media"
        raise MediaError(message)
    return torrents, sources


def asset_completion_time(
    asset: JsonObject,
    torrent: JsonObject,
    *,
    available: bool,
    now: float | None,
) -> float | None:
    """Use observed batch completion while preserving established history."""
    if asset.get("completed_at"):
        return asset["completed_at"]
    if not available:
        return 0
    if asset.get("known_incomplete") is True:
        return now
    return number(torrent.get("doneDate")) or now


def manual_source_assets(
    item: JsonObject,
    available: Callable[[JsonObject], bool],
    *,
    torrent_hash: str | None = None,
) -> list[JsonObject]:
    """Find only completion-verified assets for an explicit local-file request."""
    assets = [
        asset
        for asset in item["assets"].values()
        if not asset.get("legacy") and available(asset)
    ]
    if torrent_hash:
        assets = [asset for asset in assets if asset["torrent_hash"] == torrent_hash]
    return assets


def manual_file_selection(
    catalog: Any, path: str | Path, available: Callable[[JsonObject], bool]
) -> JsonObject:
    """Retain exact asset identity while permitting a completed unnumbered file."""
    with catalog.lock:
        key = catalog.find_path(path)
        item = catalog.state["items"].get(key)
        candidates = manual_source_assets(item, available) if item else []
        requested = Path(path).resolve()
        assets = [
            asset
            for asset in candidates
            if Path(asset["source_path"]).resolve() == requested
        ]
        if len(assets) != 1:
            message = "manual_file_unavailable"
            raise MediaError(message)
        return catalog.select_exact(
            key,
            assets[0]["torrent_hash"],
            catalog.asset_id(assets[0]),
            allow_ambiguous_local=True,
        )


class TransmissionUnavailableError(OSError):
    """An unavailable local daemon, without an ownership or session violation."""


def kodi_rpc_result(response: Any) -> Any:
    """Validate the existing host RPC envelope before returning its result."""
    body = response.get("body")
    if not isinstance(body, dict) or "error" in body:
        message = "kodi_rpc_failed"
        raise MediaError(message)
    return body.get("result")


def number(value: Any, default: int = 0) -> int:
    """Parse a nonnegative integer from a native RPC field."""
    try:
        return max(0, int(value))
    except (ValueError, TypeError, OverflowError):
        return default


_number = number
_parser_spec = importlib.util.spec_from_file_location(
    "ha_kodi_media_torrent_parsing",
    Path(__file__).with_name("ha_kodi_media_parsing.py"),
)
if _parser_spec is None or _parser_spec.loader is None:
    message = "media_torrent_parser_unavailable"
    raise ImportError(message)
_parser = importlib.util.module_from_spec(_parser_spec)
_parser_spec.loader.exec_module(_parser)
_filesystem = _parser.filesystem
_existing_parent = _parser.existing_parent


def primary_movie_file(
    torrent: JsonObject,
    title: str,
    media_path: Callable[[Path, JsonObject], Path | None],
    title_for: Callable[[str], str],
    normal: Callable[[str], str],
) -> str:
    """Choose the feature independently of which bonus file finishes first."""
    deadline = torrent.get("_ingest_deadline")
    choices = []
    bare_title = re.sub(r"(?<![0-9])(?:19|20)[0-9]{2}(?![0-9])", "", title)
    for entry in torrent.get("files") or []:
        ingestion_checkpoint(deadline)
        relative = str(entry.get("name") or "")
        path = media_path(Path(torrent["downloadDir"]), entry)
        if path is None:
            continue
        extra_directories = {"extras", "extra", "bonus", "featurettes", "trailers"}
        if any(part.lower() in extra_directories for part in Path(relative).parts[:-1]):
            continue
        if MOVIE_EXTRA.search(path.stem) and normal(path.stem) != normal(bare_title):
            continue
        title_matches = normal(title_for(path.stem)) == normal(title)
        choices.append((title_matches, _number(entry.get("length")), relative))
    return max(choices)[2] if choices else ""


def queue_source_request(payload: JsonObject) -> JsonObject:
    """Validate an explicit queue toggle without granting implicit resume intent."""
    enabled = payload.get("enabled")
    if type(enabled) is not bool:
        message = "queue_enabled_boolean_required"
        raise MediaError(message)
    source = {
        "hash": payload.get("hash"),
        "managed_queue": enabled,
        "start_after_setup": False,
    }
    if enabled:
        source["creation_instance"] = payload.get("creation_instance")
    return source


def creation_authorization(payload: JsonObject) -> JsonObject:
    """Require the exact successful-add witness before accepting queue intent."""
    if not (
        payload.get("managed_queue") is True or payload.get("start_after_setup") is True
    ):
        return {}
    proof = payload.get("creation_instance")
    if proof is None:
        message = "creation_instance_required"
        raise MediaError(message)
    if not valid_creation_instance(proof) or payload.get("managed_queue") is not True:
        message = "invalid_creation_instance"
        raise MediaError(message)
    return {
        "creation_instance": dict(proof),
        "queue_instance": {},
        "queue_authorization_error": None,
        "start_after_setup": payload.get("start_after_setup", False),
    }


def valid_creation_instance(proof: Any) -> bool:
    """Validate the nonsecret daemon witness captured before a successful add."""
    return (
        isinstance(proof, dict)
        and set(proof) == {"id", "daemon_epoch"}
        and type(proof["id"]) is int
        and proof["id"] >= 0
        and isinstance(proof["daemon_epoch"], str)
        and DAEMON_EPOCH.fullmatch(proof["daemon_epoch"]) is not None
    )


def asset_instance(torrent: JsonObject) -> JsonObject | None:
    """Retain the verified nonsecret native incarnation of a torrent asset."""
    proof = {"id": torrent.get("id"), "daemon_epoch": torrent.get("_daemon_epoch")}
    if (
        not valid_creation_instance(proof)
        or type(torrent.get("addedDate")) is not int
        or torrent["addedDate"] <= 0
    ):
        return None
    return {**proof, "added_at": torrent["addedDate"]}


def new_asset_instance(
    previous: JsonObject | None, incoming: JsonObject | None
) -> bool:
    """Distinguish a re-add from mere renumbering during a daemon restart."""
    return bool(
        previous
        and incoming
        and (
            incoming["added_at"] != previous.get("added_at")
            or (
                incoming["daemon_epoch"] == previous.get("daemon_epoch")
                and incoming["id"] != previous.get("id")
            )
        )
    )


def retire_asset_instance(asset: JsonObject) -> None:
    """Keep old observed instances from reclaiming a subsequently replaced path."""
    previous = asset.get("torrent_instance")
    if not previous:
        return
    witness = {**previous, "source_path": asset["source_path"]}
    history = asset.setdefault("retired_instances", [])
    if witness not in history:
        history.append(witness)


def record_asset_instance(
    asset: JsonObject, torrent: JsonObject, *, path: Path | None = None
) -> bool:
    """Record a fresh observation and report whether it proves a new addition."""
    incoming = asset_instance(torrent)
    if not incoming:
        return False
    previous = asset.get("torrent_instance")
    added = new_asset_instance(previous, incoming)
    relocated = path is not None and verified_asset_relocation(asset, torrent, path)
    if previous and (previous != incoming or relocated):
        retire_asset_instance(asset)
    asset["torrent_instance"] = incoming
    return added or relocated


def retired_snapshot_owner(
    items: JsonObject, asset_key: str, torrent: JsonObject, path: Path
) -> str | None:
    """Ignore known retired observations before reading a replacement's NFO."""
    for key, item in items.items():
        asset = item["assets"].get(asset_key)
        if asset and _snapshot_is_retired(asset, torrent, path):
            return key
    return None


class TorrentOperations:
    """Share the owning controller's catalogue, RPC callbacks and writer lock."""

    catalog: Any
    torrents: Callable[[], list[JsonObject]] | None
    playback_torrents: Callable[[], list[JsonObject]] | None
    torrent_rpc: RPC | None
    torrent_rpc_bound: Callable[[str, JsonObject, JsonObject], Any] | None
    audit: Callable[..., None]
    queue_snapshot_uncertain: bool

    def _validate_source_registration(self, payload: JsonObject) -> None:
        authorization = creation_authorization(payload)
        if not authorization:
            return
        message = "source_registration_unverified"
        reader = self.playback_torrents or self.torrents
        digest = str(payload.get("hash") or "").lower()
        try:
            current = [
                row
                for row in (reader() if reader else [])
                if isinstance(row, dict)
                and str(row.get("hashString") or "").lower() == digest
            ]
        except (OSError, RuntimeError, ValueError, TypeError) as exc:
            raise MediaError(message) from exc
        proof = authorization["creation_instance"]
        if (
            len(current) != 1
            or not self._valid_snapshot_instance(current[0])
            or current[0]["id"] != proof["id"]
            or current[0]["_daemon_epoch"] != proof["daemon_epoch"]
        ):
            raise MediaError(message)

    def _metainfo_witness(self, torrent: JsonObject) -> JsonObject | None:
        path = Path(str(torrent.get("torrentFile") or ""))
        try:
            resolved = path.resolve()
            if (
                not path.is_absolute()
                or path.is_symlink()
                or path.suffix != ".torrent"
                or not resolved.is_relative_to(self.catalog.torrent_directory.resolve())
            ):
                return None
            info = path.stat()
            if not stat_module.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
                return None
            return {
                "path": str(resolved),
                "device": info.st_dev,
                "inode": info.st_ino,
                "size": info.st_size,
                "mtime_ns": info.st_mtime_ns,
                "ctime_ns": info.st_ctime_ns,
                "uid": info.st_uid,
            }
        except OSError:
            return None

    @staticmethod
    def _valid_snapshot_instance(torrent: JsonObject) -> bool:
        return (
            valid_creation_instance(
                {"id": torrent.get("id"), "daemon_epoch": torrent.get("_daemon_epoch")}
            )
            and type(torrent.get("addedDate")) is int
            and torrent["addedDate"] > 0
            and isinstance(torrent.get("_rpc_session"), str)
            and bool(torrent["_rpc_session"])
        )

    def _record_queue_instance(self, torrent: JsonObject, source: JsonObject) -> None:
        claim = {
            "native_id": torrent["id"],
            "daemon_epoch": torrent["_daemon_epoch"],
            "added_at": torrent["addedDate"],
            "queue_generation": source.get("queue_generation"),
            "metainfo": self._metainfo_witness(torrent),
        }
        source["queue_instance"] = claim

    def _reject_queue_instance(self, source: JsonObject, reason: str) -> JsonObject:
        source.update(
            managed_queue=False,
            start_after_setup=False,
            queue_authorization_error=reason,
        )
        return {"status": reason, "automatic_queue_blocked": True}

    def _recover_queue_instance(self, torrent: JsonObject, source: JsonObject) -> bool:
        claim = source["queue_instance"]
        return bool(
            torrent["addedDate"] == claim.get("added_at")
            and claim.get("metainfo")
            and self._metainfo_witness(torrent) == claim["metainfo"]
        )

    def _verified_queue_instance(
        self, torrent: JsonObject, source: JsonObject, _record: JsonObject
    ) -> str | None:
        claim = source.get("queue_instance") or {}
        if not claim:
            original = source.get("creation_instance")
            if not valid_creation_instance(original):
                return "creation_instance_unverified"
            return (
                None
                if (
                    torrent["id"] == original["id"]
                    and torrent["_daemon_epoch"] == original["daemon_epoch"]
                )
                else "creation_instance_changed"
            )
        if claim.get("queue_generation") != source.get("queue_generation"):
            return "creation_instance_unverified"
        if torrent["_daemon_epoch"] != claim.get("daemon_epoch"):
            return (
                None
                if self._recover_queue_instance(torrent, source)
                else "queue_restart_unverified"
            )
        return (
            None
            if (
                torrent["id"] == claim.get("native_id")
                and torrent["addedDate"] == claim.get("added_at")
            )
            else "queue_instance_changed"
        )

    def _authorize_queue(
        self,
        torrent: JsonObject,
        source: JsonObject,
        record: JsonObject,
        *,
        persist: bool = True,
    ) -> JsonObject | None:
        if not source.get("managed_queue"):
            error = source.get("queue_authorization_error")
            return {"status": error, "automatic_queue_blocked": True} if error else None
        if not self._valid_snapshot_instance(torrent):
            return self._reject_queue_instance(source, "creation_instance_unverified")
        error = self._verified_queue_instance(torrent, source, record)
        if error:
            return self._reject_queue_instance(source, error)
        self._record_queue_instance(torrent, source)
        if persist:
            self.catalog.save()
        return None

    @staticmethod
    def _same_torrent(torrent: JsonObject, record: JsonObject) -> bool:
        fetch = record.get("metadata_fetch") or {}
        reference = fetch if fetch.get("phase") in {"arming", "fetching"} else record
        added = _number(reference.get("added_at", record.get("added_at")))
        native_id = reference.get("native_id", record.get("native_id"))
        epoch = reference.get("daemon_epoch", record.get("daemon_epoch"))
        return (
            added > 0
            and _number(torrent.get("addedDate")) == added
            and type(native_id) is int
            and torrent.get("id") == native_id
            and (not epoch or torrent.get("_daemon_epoch") == epoch)
        )

    def _current_torrent_matches(self, digest: str, record: JsonObject) -> bool:
        return self._current_torrent(digest, record) is not None

    def _metadata_instance(self, torrent: JsonObject, record: JsonObject) -> bool:
        if self._same_torrent(torrent, record):
            return True
        fetch = record.get("metadata_fetch") or {}
        if fetch.get("phase") not in {"arming", "fetching"}:
            return False
        before, after = fetch.get("daemon_epoch"), torrent.get("_daemon_epoch")
        if not before or not after or before == after:
            return False
        source = self.catalog.state["sources"].get(torrent["hashString"].lower(), {})
        if fetch.get("queue_generation") != source.get("queue_generation"):
            return False
        if not self._verified_metadata_restart(torrent, source, fetch):
            message = "metadata_recovery_unverified"
            raise MediaError(message)
        fetch.update(native_id=torrent["id"], daemon_epoch=after)
        record.update(native_id=torrent["id"], daemon_epoch=after)
        return True

    def _verified_metadata_restart(
        self, torrent: JsonObject, source: JsonObject, fetch: JsonObject
    ) -> bool:
        """Rebind cleanup only with the same retained queue-incarnation witness."""
        claim = source.get("queue_instance") or {}
        return bool(
            self._valid_snapshot_instance(torrent)
            and claim
            and claim.get("queue_generation") == fetch.get("queue_generation")
            and self._recover_queue_instance(torrent, source)
            and self._metadata_cleanup_limits(torrent, fetch)
        )

    @staticmethod
    def _metadata_cleanup_limits(torrent: JsonObject, fetch: JsonObject) -> bool:
        """Accept restored limits only after this receipt durably began restoration."""
        if (
            torrent.get("downloadLimited") is True
            and _number(torrent.get("downloadLimit")) == 1
        ):
            return True
        return (
            fetch.get("restore_started") is True
            and type(torrent.get("downloadLimit")) is int
            and torrent.get("downloadLimit") == fetch.get("download_limit")
            and type(torrent.get("downloadLimited")) is bool
            and torrent.get("downloadLimited") is fetch.get("download_limited")
        )

    def _current_torrent(self, digest: str, record: JsonObject) -> JsonObject | None:
        if self.torrents is None:
            message = "torrent_snapshot_unavailable"
            raise MediaError(message)
        current = next(
            (
                row
                for row in self.torrents()
                if str(row.get("hashString", "")).lower() == digest
            ),
            None,
        )
        if current is not None and self._metadata_instance(current, record):
            return current
        return None

    def _mutate_verified(
        self, method: str, arguments: JsonObject, current: JsonObject
    ) -> Any:
        if type(current.get("id")) is not int:
            message = "torrent_instance_unavailable"
            raise MediaError(message)
        arguments = {**arguments, "ids": [current["id"]]}
        try:
            if self.torrent_rpc_bound is not None:
                return self.torrent_rpc_bound(method, arguments, current)
            return self.torrent_rpc(method, arguments)
        except (OSError, RuntimeError, KeyError, ValueError):
            self.queue_snapshot_uncertain = True
            raise

    def _stop_snapshot(self, torrent: JsonObject) -> bool:
        reference = {
            "added_at": torrent.get("addedDate"),
            "native_id": torrent.get("id"),
            "daemon_epoch": torrent.get("_daemon_epoch"),
        }
        current = self._current_torrent(torrent["hashString"].lower(), reference)
        if current is None:
            self.queue_snapshot_uncertain = True
            return False
        self._mutate_verified("torrent-stop", {}, current)
        torrent["status"] = 0
        return True

    def _stop_for_disk(self, torrent: JsonObject, record: JsonObject) -> bool:
        """Withdraw restart permission even when the native STOP reply is lost."""
        try:
            self._cancel_initial_start(torrent["hashString"].lower(), record)
        finally:
            # A failed catalogue save must not suppress an emergency disk STOP.
            stopped = self._stop_snapshot(torrent)
        return stopped

    def _discard_metadata(self, digest: str, record: JsonObject) -> None:
        """Keep unfinished evidence separately from any active cleanup authority."""
        fetch = record.pop("metadata_fetch", {})
        if fetch.get("phase") in {"arming", "fetching"}:
            history = record.setdefault("metadata_recovery", [])
            if fetch not in history:
                history.append(copy.deepcopy(fetch))
        source = self.catalog.state["sources"].get(digest, {})
        if source.get("queue_generation") == fetch.get("queue_generation"):
            source["start_after_setup"] = False
        record["queue_initialized"] = False
        record.pop("initial_start", None)
        self.catalog.save()

    def _download_reservation(self, torrent: JsonObject) -> int:
        remaining = self.catalog.wanted_remaining(torrent)
        record = self.catalog.state["torrents"].get(torrent["hashString"].lower(), {})
        if (
            record.get("metadata_fetch", {}).get("phase") in {"arming", "fetching"}
            and self._same_torrent(torrent, record)
            and torrent.get("downloadLimited") is True
            and _number(torrent.get("downloadLimit")) == 1
        ):
            return min(remaining, 1024 * 1024)
        return remaining

    def _reserved(self, snapshots: list[JsonObject], current: Any) -> int:
        device = _filesystem(current["downloadDir"])
        return sum(
            self._download_reservation(other)
            for other in snapshots
            if other is not current
            and _number(other.get("status")) != 0
            and _filesystem(other["downloadDir"]) == device
        )

    def _free_for(self, torrent: JsonObject, snapshots: list[JsonObject]) -> int:
        return max(
            0,
            shutil.disk_usage(_existing_parent(torrent["downloadDir"])).free
            - self._reserved(snapshots, torrent)
            - (
                self.external_reservation(torrent["downloadDir"])
                if getattr(self, "external_reservation", None)
                else 0
            ),
        )

    def _metadata_guard(
        self,
        torrent: JsonObject,
        source: JsonObject,
        record: JsonObject,
        free: int | None,
    ) -> JsonObject | None:
        fetch = record.get("metadata_fetch") or {}
        if fetch.get("phase") not in {"arming", "fetching"}:
            return None
        outcome = None
        if time.time() >= fetch["deadline"]:
            outcome = "timeout"
        elif fetch["phase"] == "arming":
            outcome = "interrupted"
        elif (
            not source.get("managed_queue")
            or (free is not None and free < self.catalog.reserve_bytes)
            or _number(torrent.get("status")) == 0
        ):
            outcome = "cancelled"
        if not outcome:
            return None
        # Pause precedes any catalogue/NFO persistence, even on a full disk.
        if not self._finish_metadata(
            torrent["hashString"].lower(), record, outcome, torrent
        ):
            return {"status": "metadata_superseded"}
        torrent["status"] = 0
        return {"status": "metadata_" + outcome, "paused": True}

    def _guard_torrent(
        self, torrent: JsonObject, snapshots: list[JsonObject]
    ) -> JsonObject | None:
        digest = str(torrent.get("hashString") or "").lower()
        record = self.catalog.state["torrents"].get(digest, {})
        source = self.catalog.state["sources"].get(digest, {})
        authorization = (
            self._authorize_queue(torrent, source, record, persist=False)
            if source.get("managed_queue")
            else None
        )
        return authorization or self._guard_authorized_torrent(
            torrent, snapshots, source, record
        )

    def _guard_authorized_torrent(
        self,
        torrent: JsonObject,
        snapshots: list[JsonObject],
        source: JsonObject,
        record: JsonObject,
    ) -> JsonObject | None:
        digest = str(torrent.get("hashString") or "").lower()
        if not source.get("managed_queue") and not record.get("metadata_fetch"):
            return None
        if record.get("metadata_fetch", {}).get("phase") in {
            "arming",
            "fetching",
        } and not self._metadata_instance(torrent, record):
            self._discard_metadata(digest, record)
        metadata = self._metadata_guard(torrent, source, record, None)
        if metadata:
            return metadata
        # Count running wanted bytes even before initial file selection. Only
        # a verified active metadata acquisition uses the bounded payload reserve.
        free = self._free_for(torrent, snapshots)
        metadata = self._metadata_guard(torrent, source, record, free)
        if metadata:
            return metadata
        if not source.get("managed_queue") or _number(torrent.get("status")) == 0:
            return None
        remaining = self._download_reservation(torrent)
        if free < remaining + self.catalog.reserve_bytes:
            return (
                {**self.catalog.space_status(remaining, free), "paused": True}
                if self._stop_for_disk(torrent, record)
                else {"status": "torrent_superseded"}
            )
        return None

    def _cleanup_unverified_metadata(
        self,
        torrent: JsonObject,
        source: JsonObject,
        record: JsonObject,
        authorization: JsonObject,
    ) -> JsonObject:
        fetch = record.get("metadata_fetch") or {}
        if (
            authorization.get("status") != "queue_restart_unverified"
            or fetch.get("queue_generation") != source.get("queue_generation")
            or not self._metadata_instance(torrent, record)
        ):
            return authorization
        outcome = "timeout" if time.time() >= fetch["deadline"] else "cancelled"
        restored = self._finish_metadata(
            torrent["hashString"].lower(), record, outcome, torrent
        )
        return {
            **authorization,
            "metadata_status": "metadata_" + outcome
            if restored
            else "metadata_superseded",
            "metadata_cleanup_restored": restored,
        }

    def _metadata_preflight(self, torrent: JsonObject) -> JsonObject | None:
        digest = str(torrent.get("hashString") or "").lower()
        record = self.catalog.state["torrents"].get(digest, {})
        if record.get("metadata_fetch", {}).get("phase") not in {"arming", "fetching"}:
            return None
        source = self.catalog.state["sources"].get(digest, {})
        if source.get("managed_queue"):
            authorization = self._authorize_queue(
                torrent, source, record, persist=False
            )
            if authorization:
                return self._cleanup_unverified_metadata(
                    torrent, source, record, authorization
                )
        if not self._metadata_instance(torrent, record):
            new_intent = source.get("managed_queue") and (
                record["metadata_fetch"].get("queue_generation")
                != source.get("queue_generation")
            )
            self._discard_metadata(digest, record)
            return None if new_intent else {"status": "metadata_superseded"}
        return self._metadata_guard(torrent, source, record, None)

    def _refresh_snapshots(self, snapshots: list[JsonObject]) -> None:
        """Refresh every reservation while retaining the current row references."""
        if self.torrents is None:
            message = "torrent_snapshot_unavailable"
            raise MediaError(message)
        fresh = copy.deepcopy(self.torrents())
        incoming = {str(row.get("hashString", "")).lower(): row for row in fresh}
        if len(incoming) != len(fresh):
            message = "torrent_snapshot_ambiguous"
            raise MediaError(message)
        updated = []
        for previous in snapshots:
            current = incoming.pop(str(previous.get("hashString", "")).lower(), None)
            if current is not None:
                previous.clear()
                previous.update(current)
                updated.append(previous)
        updated.extend(incoming.values())
        snapshots[:] = updated

    def _refresh_guard_snapshot(self, snapshots: list[JsonObject]) -> bool:
        """Reconcile an uncertain mutation before deciding another peer's budget."""
        if not self.queue_snapshot_uncertain:
            return True
        try:
            self._refresh_snapshots(snapshots)
        except (OSError, RuntimeError, KeyError, ValueError) as exc:
            self.audit(
                "media_guard_snapshot",
                outcome="unavailable",
                error_class=type(exc).__name__,
            )
            return False
        self.queue_snapshot_uncertain = False
        return True

    def _guard_phase(
        self,
        snapshots: list[JsonObject],
        plans: dict[str, JsonObject],
        guard: Callable[[JsonObject], JsonObject | None],
    ) -> None:
        for torrent in list(snapshots):
            digest = str(torrent.get("hashString") or "").lower()
            if digest in plans:
                continue
            try:
                plan = guard(torrent)
            except (OSError, RuntimeError, KeyError, ValueError) as exc:
                plan = {"status": "guard_retry_pending", "error": type(exc).__name__}
                self.audit(
                    "media_guard", outcome="failed", error_class=type(exc).__name__
                )
            if plan:
                plans[digest] = {"torrent_hash": digest, **plan}
            if not self._refresh_guard_snapshot(snapshots):
                break

    def _emergency_guards(self, snapshots: list[JsonObject]) -> dict[str, JsonObject]:
        plans = {}
        # Recover interrupted acquisitions before any queue budgets its peers.
        self._guard_phase(snapshots, plans, self._metadata_preflight)
        if not self.queue_snapshot_uncertain:
            self._guard_phase(
                snapshots, plans, lambda row: self._guard_torrent(row, snapshots)
            )
        return plans

    def _finish_metadata(
        self,
        digest: str,
        record: JsonObject,
        outcome: str,
        snapshot: JsonObject | None = None,
    ) -> bool:
        fetch = record["metadata_fetch"]
        current = self._current_torrent(digest, record)
        if current is None:
            self.queue_snapshot_uncertain = True
            self._discard_metadata(digest, record)
            return False
        if outcome == "ready" and _number(current.get("status")) == 0:
            outcome = "cancelled"
        if outcome != "ready":
            self.catalog.state["sources"][digest]["start_after_setup"] = False
        self._mutate_verified("torrent-stop", {}, current)
        if snapshot is not None:
            snapshot["status"] = 0
        current = self._current_torrent(digest, record)
        if current is None:
            self.queue_snapshot_uncertain = True
            self._discard_metadata(digest, record)
            return False
        fetch["restore_started"] = True
        self.catalog.save()
        self._mutate_verified(
            "torrent-set",
            {
                "downloadLimit": fetch["download_limit"],
                "downloadLimited": fetch["download_limited"],
            },
            current,
        )
        fetch["phase"] = outcome
        self.catalog.save()
        return True

    def _metadata_step(
        self, torrent: JsonObject, source: JsonObject, record: JsonObject, free: Any
    ) -> JsonObject | None:
        fetch = record.get("metadata_fetch")
        if fetch and fetch.get("phase") in {"timeout", "cancelled", "interrupted"}:
            return {"status": "metadata_" + fetch["phase"]}
        if fetch and fetch.get("phase") in {"arming", "fetching"}:
            return self._continue_metadata(torrent, record)
        if (
            torrent.get("files")
            or not source.get("start_after_setup")
            or record.get("queue_initialized")
        ):
            return None
        return self._begin_metadata(torrent, record, free)

    def _continue_metadata(
        self, torrent: JsonObject, record: JsonObject
    ) -> JsonObject | None:
        digest, fetch = torrent["hashString"].lower(), record["metadata_fetch"]
        outcome = None
        if time.time() >= fetch["deadline"]:
            outcome = "timeout"
        elif fetch["phase"] == "arming":
            outcome = "interrupted"
        elif _number(torrent.get("status")) == 0:
            outcome = "cancelled"
        if outcome:
            finished = self._finish_metadata(digest, record, outcome, torrent)
            return {
                "status": "metadata_" + outcome if finished else "metadata_superseded"
            }
        if torrent.get("files"):
            finished = self._finish_metadata(digest, record, "ready", torrent)
            if not finished:
                return {"status": "metadata_superseded"}
            return (
                None
                if fetch["phase"] == "ready"
                else {"status": "metadata_" + fetch["phase"]}
            )
        return {"status": "metadata_pending", "deadline": fetch["deadline"]}

    def _begin_metadata(
        self, torrent: JsonObject, record: JsonObject, free: Any
    ) -> JsonObject:
        if free < self.catalog.reserve_bytes + 1024 * 1024:
            return self.catalog.space_status(1024 * 1024, free)
        if (
            type(torrent.get("downloadLimited")) is not bool
            or type(torrent.get("downloadLimit")) is not int
        ):
            return {"status": "metadata_limits_unavailable"}
        if _number(torrent.get("status")) != 0:
            return {"status": "metadata_requires_paused_new_torrent"}
        digest = torrent["hashString"].lower()
        # Write a recovery receipt before changing only this newly managed torrent.
        # A magnet requires peer traffic to learn its file list; payload traffic is
        # capped at 1 KiB/s for at most 120 seconds while the bridge remains available.
        fetch = {
            "phase": "arming",
            "added_at": _number(torrent.get("addedDate")),
            "native_id": torrent.get("id"),
            "daemon_epoch": torrent.get("_daemon_epoch"),
            "queue_generation": self.catalog.state["sources"][digest].get(
                "queue_generation"
            ),
            "deadline": time.time() + 120,
            "download_limit": torrent["downloadLimit"],
            "download_limited": torrent["downloadLimited"],
        }
        record["metadata_fetch"] = fetch
        self.catalog.save()
        current = self._current_torrent(digest, record)
        if current is None:
            self._discard_metadata(digest, record)
            return {"status": "metadata_superseded"}
        self._mutate_verified(
            "torrent-set", {"downloadLimit": 1, "downloadLimited": True}, current
        )
        torrent.update(downloadLimit=1, downloadLimited=True)
        current = self._current_torrent(digest, record)
        source = self.catalog.state["sources"].get(digest, {})
        if (
            not current
            or not source.get("managed_queue")
            or not source.get("start_after_setup")
        ):
            self._finish_metadata(digest, record, "cancelled")
            return {"status": "metadata_cancelled", "paused": True}
        self._mutate_verified("torrent-start", {}, current)
        torrent["status"] = 4
        fetch["phase"] = "fetching"
        self.catalog.save()
        return {"status": "metadata_pending", "deadline": fetch["deadline"]}

    def _catalogue_refresh(
        self, snapshots: list[JsonObject], *, deadline: float | None = None
    ) -> JsonObject:
        try:
            return {
                **self.catalog.ingest(snapshots, deadline=deadline),
                "catalogue": "ready",
            }
        except (OSError, RuntimeError, KeyError, ValueError) as exc:
            if isinstance(exc, MediaError) and str(exc) == "playback_deadline_exceeded":
                raise
            self.audit(
                "media_catalogue", outcome="unavailable", error_class=type(exc).__name__
            )
            return {
                "catalogue": "unavailable",
                "known_count": len(self.catalog.state["items"]),
                "linked_count": 0,
                "errors": [type(exc).__name__],
            }

    @staticmethod
    def _account_selection(
        torrent: JsonObject, plan: JsonObject, *, started: bool
    ) -> None:
        stats = torrent.setdefault("fileStats", [])
        while len(stats) < len(torrent.get("files") or []):
            stats.append({"wanted": True})
        for index, stat in enumerate(stats):
            if index in plan["files_wanted"]:
                stat["wanted"] = True
            if index in plan["files_unwanted"]:
                stat["wanted"] = False
        if started:
            torrent["status"] = 4

    def _recover_selection(
        self, torrent: JsonObject, source: JsonObject, record: JsonObject
    ) -> None:
        previous_status = _number(record.pop("selection_status", 0))
        if previous_status != 0 and _number(torrent.get("status")) == 0:
            source["start_after_setup"] = False
        record["queue_initialized"] = False
        record.pop("initial_start", None)
        self.catalog.save()

    def _cancel_initial_start(self, digest: str, record: JsonObject) -> None:
        self.catalog.state["sources"][digest]["start_after_setup"] = False
        record["initial_start"] = "cancelled"
        record.pop("selection_status", None)
        self.catalog.save()

    def _pending_start_status(
        self, torrent: JsonObject, source: JsonObject, record: JsonObject
    ) -> JsonObject | None:
        phase = record.get("initial_start")
        if source.get("managed_queue") and phase == "selecting":
            self._recover_selection(torrent, source, record)
            return None
        if not source.get("managed_queue") or phase not in {"pending", "failed"}:
            return None
        if _number(torrent.get("status")) == 0:
            return {"status": "start_retry_required", "reason": phase, "paused": True}
        # A person may resume the already selected batch from Transmission. No
        # automatic retry can distinguish a lost response from a deliberate pause.
        record["initial_start"] = "started"
        source["start_after_setup"] = False
        self.catalog.save()
        return None

    @staticmethod
    def _wanted_indices(torrent: JsonObject) -> set[int]:
        stats = torrent.get("fileStats") or []
        return {
            index
            for index in range(len(torrent.get("files") or []))
            if index >= len(stats) or stats[index].get("wanted", True)
        }

    def _selection_snapshot(
        self,
        torrent: JsonObject,
        record: JsonObject,
        snapshots: list[JsonObject],
    ) -> JsonObject | None:
        try:
            self._refresh_snapshots(snapshots)
        except (OSError, RuntimeError, KeyError, ValueError):
            self.queue_snapshot_uncertain = True
            raise
        digest = torrent["hashString"].lower()
        current = next(
            (
                row
                for row in snapshots
                if str(row.get("hashString", "")).lower() == digest
            ),
            None,
        )
        if current is None or not self._metadata_instance(current, record):
            self.queue_snapshot_uncertain = True
            return None
        observed = copy.deepcopy(current)
        torrent.clear()
        torrent.update(observed)
        snapshots[:] = [torrent if row is current else row for row in snapshots]
        return torrent

    def _queue_space_refusal(
        self,
        torrent: JsonObject,
        record: JsonObject,
        snapshots: list[JsonObject],
        required: int,
    ) -> JsonObject | None:
        """Check the current device budget before permitting more payload."""
        free = self._free_for(torrent, snapshots)
        if free >= required + self.catalog.reserve_bytes:
            return None
        if _number(torrent.get("status")) == 0:
            self._cancel_initial_start(torrent["hashString"].lower(), record)
            paused = True
        else:
            paused = self._stop_for_disk(torrent, record)
        if not paused:
            self.queue_snapshot_uncertain = True
        return {
            **self.catalog.space_status(required, free),
            **({"paused": True} if paused else {"state_unknown": True}),
        }

    def _fresh_start_refusal(
        self,
        torrent: JsonObject,
        expected: set[int],
        snapshots: list[JsonObject],
        record: JsonObject,
    ) -> JsonObject | None:
        required = self.catalog.wanted_remaining(torrent)
        digest = torrent["hashString"].lower()
        refusal = self._queue_space_refusal(torrent, record, snapshots, required)
        if refusal:
            return refusal
        if self._wanted_indices(torrent) != expected:
            self._cancel_initial_start(digest, record)
            return {
                "status": "setup_cancelled",
                "reason": "wanted_files_changed",
                "required_bytes": required,
                "paused": _number(torrent.get("status")) == 0,
            }
        return None

    def _start_selected(
        self,
        torrent: JsonObject,
        record: JsonObject,
        snapshots: list[JsonObject],
        *,
        expected_status: int,
    ) -> JsonObject | None:
        digest = torrent["hashString"].lower()
        wanted = self._wanted_indices(torrent)
        record["initial_start"] = "pending"
        record.pop("selection_status", None)
        self.catalog.save()
        current = self._selection_snapshot(torrent, record, snapshots)
        source = self.catalog.state["sources"].get(digest, {})
        if (
            not current
            or not source.get("managed_queue")
            or not source.get("start_after_setup")
        ):
            self._cancel_initial_start(digest, record)
            return {
                "status": "setup_cancelled",
                **(
                    {"paused": _number(current.get("status")) == 0}
                    if current is not None
                    else {"state_unknown": True}
                ),
            }
        status = _number(current.get("status"))
        if expected_status != 0 and status == 0:
            self._cancel_initial_start(digest, record)
            return {"status": "setup_cancelled", "paused": True}
        refusal = self._fresh_start_refusal(torrent, wanted, snapshots, record)
        if refusal:
            return refusal
        try:
            if status == 0:
                self._mutate_verified("torrent-start", {}, current)
        except (OSError, RuntimeError, KeyError, ValueError) as exc:
            record["initial_start"] = "failed"
            source["start_after_setup"] = False
            self.catalog.save()
            self.audit("media_start", outcome="failed", error_class=type(exc).__name__)
            return {
                "status": "start_retry_required",
                "reason": "failed",
                "state_unknown": True,
            }
        torrent["status"] = status or 4
        record["initial_start"] = "started"
        source["start_after_setup"] = False
        self.catalog.save()
        return None

    def _selected_plan_result(
        self,
        torrent: JsonObject,
        plan: JsonObject,
        snapshots: list[JsonObject],
        *,
        expected_status: int | None,
    ) -> JsonObject:
        digest = torrent["hashString"].lower()
        record = self.catalog.state["torrents"][digest]
        self._account_selection(torrent, plan, started=False)
        self.catalog.queue_applied(digest, plan)
        if expected_status is not None:
            pending = self._start_selected(
                torrent, record, snapshots, expected_status=expected_status
            )
            if pending:
                return {**plan, **pending}
        else:
            if self._selection_snapshot(torrent, record, snapshots) is None:
                return {"status": "setup_cancelled", "state_unknown": True}
            refusal = self._queue_space_refusal(
                torrent, record, snapshots, self.catalog.wanted_remaining(torrent)
            )
            if refusal:
                return {**plan, **refusal}
        self.audit("media_queue", outcome="queued", files=len(plan["files_wanted"]))
        return {
            **plan,
            "status": "queued",
            "required_bytes": self.catalog.wanted_remaining(torrent),
            "paused": _number(torrent.get("status")) == 0,
        }

    def _apply_plan(
        self,
        torrent: JsonObject,
        plan: JsonObject,
        snapshots: list[JsonObject],
        *,
        initial_start: bool,
    ) -> JsonObject:
        digest = torrent["hashString"].lower()
        arguments = {"ids": [digest]}
        # An empty array means ALL files in Transmission; omit unused keys.
        if plan["files_wanted"]:
            arguments["files-wanted"] = plan["files_wanted"]
        if plan["files_unwanted"]:
            arguments["files-unwanted"] = plan["files_unwanted"]
        record = self.catalog.state["torrents"][digest]
        previous_status = _number(torrent.get("status"))
        current = self._selection_snapshot(torrent, record, snapshots)
        if current is None or not self.catalog.state["sources"][digest].get(
            "managed_queue"
        ):
            return {"status": "setup_cancelled"}
        if (
            initial_start
            and previous_status != 0
            and _number(current.get("status")) == 0
        ):
            self._cancel_initial_start(digest, record)
            torrent["status"] = 0
            initial_start = False
        required = self.catalog.wanted_remaining(
            current, add=plan["files_wanted"], remove=plan["files_unwanted"]
        )
        refusal = self._queue_space_refusal(current, record, snapshots, required)
        if refusal:
            return {**plan, **refusal}
        if initial_start:
            record["initial_start"] = "selecting"
            record["selection_status"] = _number(current.get("status"))
            self.catalog.save()
        expected_status = _number(current.get("status")) if initial_start else None
        if plan["files_wanted"] or plan["files_unwanted"]:
            self._mutate_verified("torrent-set", arguments, current)
        try:
            return self._selected_plan_result(
                torrent,
                plan,
                snapshots,
                expected_status=expected_status,
            )
        except (OSError, RuntimeError, KeyError, ValueError):
            self.queue_snapshot_uncertain = True
            raise

    def _queue_one(
        self, torrent: JsonObject, snapshots: list[JsonObject]
    ) -> JsonObject:
        digest = str(torrent.get("hashString") or "").lower()
        source = self.catalog.state["sources"].get(digest, {})
        record = self.catalog.state["torrents"].get(digest, {})
        authorization = self._authorize_queue(torrent, source, record)
        if authorization:
            return authorization
        pending = self._pending_start_status(torrent, source, record)
        if pending:
            return pending
        initial_start = bool(
            source.get("managed_queue")
            and source.get("start_after_setup")
            and not record.get("queue_initialized")
        )
        current = dict(torrent)
        if initial_start and _number(current.get("status")) == 0:
            current["status"] = 4
        free = self._free_for(torrent, snapshots)
        metadata = (
            self._metadata_step(torrent, source, record, free)
            if source.get("managed_queue")
            else None
        )
        plan = metadata or self.catalog.queue_plan(current, free_bytes=free)
        if plan["status"] == "plan":
            return self._apply_plan(
                torrent, plan, snapshots, initial_start=initial_start
            )
        if plan["status"] == "low_disk" and _number(torrent.get("status")) != 0:
            plan["paused"] = self._stop_for_disk(torrent, record)
        return plan

    def _queue_safely(
        self, torrent: JsonObject, snapshots: list[JsonObject]
    ) -> JsonObject | None:
        digest = str(torrent.get("hashString") or "").lower()
        try:
            plan = self._queue_one(torrent, snapshots)
        except (OSError, RuntimeError, KeyError, ValueError) as exc:
            plan = {"status": "error", "error": type(exc).__name__}
            self.audit("media_queue", outcome="failed", error_class=type(exc).__name__)
        return (
            {"torrent_hash": digest, **plan} if plan["status"] != "unmanaged" else None
        )


class _TransmissionNoRedirect(urllib.request.HTTPRedirectHandler):
    """Keep instance-bound requests on the verified local endpoint."""

    def redirect_request(self, *_args: object, **_kwargs: object) -> None:
        """Decline redirects without forwarding a native session header."""
        return


def _transmission_response(
    request: urllib.request.Request, timeout: float, *, bound: bool
) -> dict[str, Any]:
    """Read one response; bound mutations may never follow a redirect."""
    handlers: list[urllib.request.BaseHandler] = [urllib.request.ProxyHandler({})]
    if bound:
        handlers.append(_TransmissionNoRedirect())
    open_request = urllib.request.build_opener(*handlers).open
    with open_request(request, timeout=timeout) as response:
        decoded = json.loads(response.read().decode("utf-8"))
    if decoded.get("result") != "success":
        raise RuntimeError(decoded.get("result") or decoded)
    return decoded


def _transmission_retry_session(
    error: urllib.error.HTTPError, expected_session: str | None
) -> str:
    """Negotiate only ordinary calls, never retarget a bound mutation."""
    if error.code != HTTPStatus.CONFLICT:
        raise error
    if expected_session is not None:
        message = "transmission_session_changed"
        raise MediaError(message) from None
    session = error.headers.get("X-Transmission-Session-Id", "")
    if not session:
        raise error
    return session


class RpcOptions(NamedTuple):
    """Per-call transport budget and private snapshot/session controls."""

    timeout: float = 10.0
    expected_session: str | None = None
    with_session: bool = False


def rpc(
    request_builder: Callable[[bytes, str], urllib.request.Request],
    method: str,
    arguments: JsonObject | None,
    options: RpcOptions,
) -> JsonObject:
    """Call Transmission, refusing to replay an instance-bound mutation."""
    body = json.dumps({"method": method, "arguments": arguments or {}}).encode()
    session_id = options.expected_session or ""
    for _ in range(2):
        request = request_builder(body, session_id)
        try:
            decoded = _transmission_response(
                request, options.timeout, bound=options.expected_session is not None
            )
        except urllib.error.HTTPError as error:
            session_id = _transmission_retry_session(error, options.expected_session)
        else:
            if options.with_session:
                decoded["_rpc_session"] = session_id
            return decoded
    message = "Transmission RPC did not return a session id"
    raise RuntimeError(message)


def snapshot(
    rpc_call: Callable[..., JsonObject],
    *,
    with_session: bool = False,
    timeout: float | None = None,
) -> list[dict[str, Any]]:
    """Read torrent metadata, optionally retaining a private transport witness."""
    options: JsonObject = {"with_session": True} if with_session else {}
    if timeout is not None:
        options["timeout"] = timeout
    response = rpc_call(
        "torrent-get",
        {
            "fields": [
                "id",
                "hashString",
                "torrentFile",
                "addedDate",
                "doneDate",
                "trackers",
                "metadataPercentComplete",
                "downloadLimit",
                "downloadLimited",
                "name",
                "downloadDir",
                "files",
                "fileStats",
                "labels",
                "status",
                "percentDone",
                "error",
                "errorString",
            ]
        },
        **options,
    )
    torrents = response.get("arguments", {}).get("torrents", [])
    torrents = torrents if isinstance(torrents, list) else []
    if not with_session:
        return torrents
    session = response.get("_rpc_session")
    if not isinstance(session, str) or not session:
        message = "transmission_session_unavailable"
        raise MediaError(message)
    return [{**torrent, "_rpc_session": session} for torrent in torrents]


def _process_epoch(pid: int) -> str:
    """Read the verified daemon's boot and process-start identity."""
    if pid == 0:
        message = "transmission_daemon_unavailable"
        raise TransmissionUnavailableError(message)
    process = Path("/proc") / str(pid)
    if pid < 0 or process.stat().st_uid != os.getuid():
        message = "transmission_daemon_owner_mismatch"
        raise MediaError(message)
    if (process / "exe").resolve().name != "transmission-daemon":
        message = "transmission_daemon_executable_mismatch"
        raise MediaError(message)
    fields = (process / "stat").read_text(encoding="ascii").rsplit(")", 1)[1].split()
    start_ticks = int(fields[19])
    boot = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
    return f"{boot}:{pid}:{start_ticks}"


def daemon_epoch(rpc_url: str) -> str:
    """Identify the observed same-user local daemon without exposing its arguments."""
    endpoint = urllib.parse.urlsplit(rpc_url)
    if (
        endpoint.scheme != "http"
        or endpoint.netloc not in {"127.0.0.1:9091", "[::1]:9091"}
        or endpoint.path != "/transmission/rpc"
        or endpoint.query
        or endpoint.fragment
    ):
        message = "transmission_local_instance_required"
        raise MediaError(message)
    try:
        result = subprocess.run(
            [
                "/usr/bin/systemctl",
                "show",
                "transmission-daemon.service",
                "--property=MainPID",
                "--value",
            ],
            capture_output=True,
            text=True,
            timeout=2,
            check=True,
        )
        epoch = _process_epoch(int(result.stdout.strip()))
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        message = "transmission_daemon_unavailable"
        raise TransmissionUnavailableError(message) from None
    return epoch


def media_snapshot(
    read_snapshot: Callable[..., list[JsonObject]], epoch: Callable[[], str]
) -> list[JsonObject]:
    """Attach one verified local process and ephemeral RPC session to a snapshot."""
    observed = epoch()
    torrents = read_snapshot(with_session=True)
    if epoch() != observed:
        message = "transmission_daemon_changed"
        raise MediaError(message)
    return [{**torrent, "_daemon_epoch": observed} for torrent in torrents]


def bound_rpc(
    rpc_call: Callable[..., JsonObject],
    epoch: Callable[[], str],
    method: str,
    arguments: JsonObject,
    current: JsonObject,
) -> dict[str, Any]:
    """Mutate only the numeric instance in this verified daemon/session snapshot."""
    native_id = current.get("id")
    if (
        method not in {"torrent-set", "torrent-start", "torrent-stop"}
        or type(native_id) is not int
        or arguments.get("ids") != [native_id]
    ):
        message = "transmission_instance_required"
        raise MediaError(message)
    if not current.get("_daemon_epoch") or epoch() != current["_daemon_epoch"]:
        message = "transmission_daemon_changed"
        raise MediaError(message)
    session = current.get("_rpc_session")
    if not isinstance(session, str) or not session:
        message = "transmission_session_unavailable"
        raise MediaError(message)
    return rpc_call(method, arguments, expected_session=session)


def torrent_root_path(torrent: dict[str, Any]) -> Path:
    """Retain the legacy root calculation for manually selected torrent files."""
    download_dir = Path(str(torrent.get("downloadDir") or ""))
    name = str(torrent.get("name") or "").strip()
    if name:
        return download_dir / name

    files = torrent.get("files") or []
    if files and isinstance(files[0], dict):
        first = str(files[0].get("name") or "").strip()
        if first:
            return download_dir / first.split("/", 1)[0]
    return download_dir


def torrent_matches_payload(
    torrent: JsonObject,
    payload: JsonObject,
    root: Path | None = None,
) -> bool:
    """Retain the legacy explicit ID/name/path match used by manual routes."""
    requested_id = str(payload.get("id") or "").strip()
    if requested_id and str(torrent.get("id") or "") == requested_id:
        return True

    requested_name = str(payload.get("name") or "").strip()
    torrent_name = str(torrent.get("name") or "").strip()
    if requested_name and torrent_name and requested_name == torrent_name:
        return True

    if root is not None:
        candidate_root = torrent_root_path(torrent)
        if path_contains(candidate_root, root) or path_contains(root, candidate_root):
            return True

    return False


def normalized_path(path: Path) -> str:
    """Keep the legacy resolve/absolute fallback for manual media paths."""
    try:
        resolved = path.resolve()
    except OSError:
        resolved = path.absolute()
    return str(resolved)


def path_contains(parent: Path, child: Path) -> bool:
    """Compare the normalized legacy media roots without prefix collisions."""
    parent_s = normalized_path(parent).rstrip("/") + "/"
    child_s = normalized_path(child)
    return child_s == parent_s.rstrip("/") or child_s.startswith(parent_s)


def _rename_directory_no_replace(source: Path, destination: Path) -> None:
    """Restore a Linux directory atomically without replacing another owner."""
    rename = getattr(ctypes.CDLL(None, use_errno=True), "renameat2", None)
    if rename is None:
        raise OSError(errno.ENOTSUP, os.strerror(errno.ENOTSUP), str(destination))
    rename.argtypes = [
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_int,
        ctypes.c_char_p,
        ctypes.c_uint,
    ]
    rename.restype = ctypes.c_int
    if rename(-100, os.fsencode(source), -100, os.fsencode(destination), 1):
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(destination))


class MediaAssetLinks:
    """Publish, retire and recover only fingerprinted catalogue-owned symlinks."""

    directory: Path
    state: JsonObject
    _asset_claims_path: Callable[[JsonObject, str | Path], bool]

    def _refresh_availability(
        self,
        restored: set[str],
        available: Callable[[JsonObject], bool],
        *,
        deadline: float | None = None,
    ) -> None:
        for item in self.state["items"].values():
            for asset in item["assets"].values():
                ingestion_checkpoint(deadline)
                before = bool(asset.get("available"))
                asset["available"] = available(
                    {**asset, "available": bool(asset.get("completed_at"))}
                )
                if asset["available"] and not before and not item.get("ambiguous"):
                    restored.add(
                        "Series" if item["media_type"] == "series" else "Movies"
                    )

    def _claim_asset_path(self, asset_key: str, current: JsonObject) -> None:
        """Retire older asset IDs before a replacement file can be selected."""
        if current.get("superseded_by") or current.get("superseded_asset_id"):
            return
        for item in self.state["items"].values():
            for key, asset in item["assets"].items():
                if key != asset_key and (
                    self._asset_claims_path(asset, current["source_path"])
                    or (
                        asset.get("superseded_asset_id")
                        and asset.get("source_path") == current["source_path"]
                    )
                ):
                    retire_asset_instance(asset)
                    asset["superseded_asset_id"] = asset_key
                    asset["available"] = False
                    self._retire_library_link(asset)

    def _link_asset(self, asset: JsonObject) -> int:
        try:
            return self._link_ready_asset(asset)
        except (OSError, RuntimeError):
            asset["available"] = False
            raise

    def _link_ready_asset(self, asset: JsonObject) -> int:
        destination, source = Path(asset["library_path"]), Path(asset["source_path"])
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.is_symlink() or destination.exists():
            expected = self._owned_link(asset, destination)
            if destination.resolve() == source.resolve():
                return 0
            if expected is None:
                message = "library_path_conflict"
                raise MediaError(message)
            self._retarget_link(asset, destination, source)
            return 1
        asset["owned_link"] = self._publish_symlink(source, destination)
        return 1

    def _owned_link(self, asset: JsonObject, destination: Path) -> JsonObject | None:
        actual = self._link_fingerprint(destination)
        if actual is None:
            return None
        if (
            actual != asset.get("owned_link")
            and actual["target"] == str(Path(asset["source_path"]))
            and self._link_was_published(destination, actual)
        ):
            asset["owned_link"] = actual
        return actual if actual == asset.get("owned_link") else None

    @staticmethod
    def _link_fingerprint(path: Path) -> JsonObject | None:
        metadata = path.lstat()
        if not stat_module.S_ISLNK(metadata.st_mode):
            return None
        return {
            "device": metadata.st_dev,
            "inode": metadata.st_ino,
            "uid": metadata.st_uid,
            "gid": metadata.st_gid,
            "mode": stat_module.S_IMODE(metadata.st_mode),
            "mtime_ns": metadata.st_mtime_ns,
            "target": str(path.readlink()),
        }

    @staticmethod
    def _sync_link_directory(path: Path) -> None:
        descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)

    def _receipt_directory(self, *, create: bool) -> int | None:
        directory = self.directory / "link-receipts"
        if create:
            self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            directory.mkdir(mode=0o700, exist_ok=True)
            self._sync_link_directory(self.directory.parent)
            self._sync_link_directory(self.directory)
        try:
            descriptor = os.open(
                directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
            )
        except FileNotFoundError:
            return None
        metadata = os.fstat(descriptor)
        if (
            metadata.st_uid != os.getuid()
            or stat_module.S_IMODE(metadata.st_mode) & 0o077
        ):
            os.close(descriptor)
            message = "library_link_receipt_directory_invalid"
            raise MediaError(message)
        return descriptor

    @staticmethod
    def _receipt_record(
        destination: Path, fingerprint: JsonObject
    ) -> tuple[str, bytes]:
        data = json.dumps(
            {"version": 1, "destination": str(destination), "fingerprint": fingerprint},
            sort_keys=True,
            separators=(",", ":"),
        ).encode("utf-8")
        return hashlib.sha256(data).hexdigest() + ".json", data

    @staticmethod
    def _read_link_receipt(directory: int, name: str, expected: bytes) -> bool:
        try:
            descriptor = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=directory)
        except FileNotFoundError:
            return False
        with os.fdopen(descriptor, "rb") as source:
            metadata = os.fstat(source.fileno())
            if (
                not stat_module.S_ISREG(metadata.st_mode)
                or metadata.st_uid != os.getuid()
                or metadata.st_nlink != 1
                or stat_module.S_IMODE(metadata.st_mode) & 0o077
                or metadata.st_size != len(expected)
                or source.read(len(expected) + 1) != expected
            ):
                message = "library_link_receipt_invalid"
                raise MediaError(message)
            os.fsync(source.fileno())
        return True

    def _link_was_published(self, destination: Path, fingerprint: JsonObject) -> bool:
        directory = self._receipt_directory(create=False)
        if directory is None:
            return False
        try:
            name, data = self._receipt_record(destination, fingerprint)
            return self._read_link_receipt(directory, name, data)
        finally:
            os.close(directory)

    def _record_link_publication(
        self, destination: Path, fingerprint: JsonObject
    ) -> None:
        directory = self._receipt_directory(create=True)
        if directory is None:
            message = "library_link_receipt_directory_missing"
            raise MediaError(message)
        try:
            name, data = self._receipt_record(destination, fingerprint)
            try:
                descriptor = os.open(
                    name,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                    0o600,
                    dir_fd=directory,
                )
            except FileExistsError:
                if not self._read_link_receipt(directory, name, data):
                    message = "library_link_receipt_changed"
                    raise MediaError(message) from None
            else:
                with os.fdopen(descriptor, "wb") as output:
                    output.write(data)
                    output.flush()
                    os.fsync(output.fileno())
            os.fsync(directory)
        finally:
            os.close(directory)

    def _publish_symlink(self, source: Path, destination: Path) -> JsonObject:
        directory = Path(
            tempfile.mkdtemp(prefix=".ha-media-link-", dir=destination.parent)
        )
        staged = directory / "new"
        try:
            staged.symlink_to(source)
            fingerprint = self._link_fingerprint(staged)
            if fingerprint is None:
                message = "library_staged_link_changed"
                raise MediaError(message)
            self._sync_link_directory(directory)
            self._record_link_publication(destination, fingerprint)
            os.link(staged, destination, follow_symlinks=False)
            self._sync_link_directory(destination.parent)
            return fingerprint
        finally:
            staged.unlink(missing_ok=True)
            directory.rmdir()

    @classmethod
    def _restore_moved_link(cls, captured: Path, destination: Path) -> bool:
        try:
            if stat_module.S_ISDIR(captured.lstat().st_mode):
                _rename_directory_no_replace(captured, destination)
            else:
                os.link(captured, destination, follow_symlinks=False)
                captured.unlink()
        except FileExistsError:
            return False
        captured.parent.rmdir()
        cls._sync_link_directory(destination.parent)
        return True

    def _restore_or_record(
        self, asset: JsonObject, captured: Path, destination: Path
    ) -> None:
        asset["link_recovery"] = str(captured)
        try:
            if self._restore_moved_link(captured, destination):
                asset.pop("link_recovery", None)
        finally:
            if asset.get("link_recovery"):
                try:
                    captured.lstat()
                except FileNotFoundError:
                    asset["link_recovery"] = str(destination)

    def _record_capture_intent(
        self, asset: JsonObject, captured: Path, destination: Path
    ) -> None:
        """Persist both possible owner-data locations before moving any entry."""
        self._sync_link_directory(captured.parent)
        self._sync_link_directory(destination.parent)
        self._record_link_publication(
            destination,
            {
                "kind": "recovery-intent",
                "captured_path": str(captured),
                "expected_link": asset["owned_link"],
            },
        )

    def _capture_owned_link(self, asset: JsonObject, destination: Path) -> Path:
        directory = Path(
            tempfile.mkdtemp(prefix=".ha-media-relocate-", dir=destination.parent)
        )
        captured = directory / "previous"
        try:
            self._record_capture_intent(asset, captured, destination)
            destination.rename(captured)
            self._sync_link_directory(captured.parent)
            self._sync_link_directory(destination.parent)
            if self._link_fingerprint(captured) != asset["owned_link"]:
                message = "library_link_changed"
                raise MediaError(message)
        except (OSError, RuntimeError):
            if captured.is_symlink() or captured.exists():
                self._restore_or_record(asset, captured, destination)
            else:
                directory.rmdir()
            raise
        return captured

    def _retarget_link(
        self, asset: JsonObject, destination: Path, source: Path
    ) -> None:
        captured = self._capture_owned_link(asset, destination)
        try:
            published = self._publish_symlink(source, destination)
        except (OSError, RuntimeError):
            self._restore_or_record(asset, captured, destination)
            raise
        asset["owned_link"] = published
        captured.unlink()
        captured.parent.rmdir()
        self._sync_link_directory(destination.parent)

    def _retire_library_link(self, asset: JsonObject) -> bool:
        destination = Path(asset["library_path"])
        try:
            expected = self._owned_link(asset, destination)
        except FileNotFoundError:
            return False
        if expected is None:
            return False
        try:
            captured = self._capture_owned_link(asset, destination)
        except MediaError:
            return False
        captured.unlink()
        captured.parent.rmdir()
        self._sync_link_directory(destination.parent)
        return True


def _relocation_file_complete(
    asset: JsonObject, torrent: JsonObject, path: Path
) -> bool:
    index = asset.get("file_index")
    files = torrent.get("files") or []
    if type(index) is not int or not 0 <= index < len(files):
        return False
    entry = files[index]
    stats = torrent.get("fileStats") or []
    observed = stats[index] if index < len(stats) else {}
    length = number(entry.get("length"))
    completed = number(observed.get("bytesCompleted", entry.get("bytesCompleted")))
    try:
        return (
            length > 0
            and completed >= length
            and path.is_file()
            and path.stat().st_size >= length
        )
    except OSError:
        return False


def _snapshot_is_retired(asset: JsonObject, torrent: JsonObject, path: Path) -> bool:
    incoming = asset_instance(torrent)
    retired = incoming and {**incoming, "source_path": str(path)} in asset.get(
        "retired_instances", []
    )
    unchanged = not new_asset_instance(asset.get("torrent_instance"), incoming)
    return bool(
        retired
        or (
            unchanged
            and (asset.get("superseded_by") or asset.get("superseded_asset_id"))
            and not verified_asset_relocation(asset, torrent, path)
        )
    )


def current_asset_owner(items: JsonObject, asset_key: str) -> str | None:
    """Find the retained owner of a native asset independently of its location."""
    owners = {key for key, item in items.items() if asset_key in item["assets"]}
    return next(iter(owners)) if len(owners) == 1 else None


def transfer_asset_identity(
    items: JsonObject, current_key: str, asset_key: str
) -> None:
    """Keep old aliases while transferring link ownership to a corrected identity."""
    target = items[current_key]["assets"]
    retired_key = "retired:" + asset_key
    incoming = None
    for key, item in items.items():
        if key == current_key:
            continue
        asset = item["assets"].pop(asset_key, None)
        if asset is None:
            continue
        historical = copy.deepcopy(asset)
        historical.update(available=False, superseded_by=current_key)
        item["assets"][retired_key] = historical
        if incoming is None:
            incoming = copy.deepcopy(asset)
    if incoming is not None:
        target.pop(retired_key, None)
        target.setdefault(asset_key, incoming)


def verified_asset_relocation(
    asset: JsonObject, torrent: JsonObject, path: Path
) -> bool:
    """Release retirement for the same instance at a different completed file."""
    incoming = asset_instance(torrent)
    if not incoming or incoming != asset.get("torrent_instance"):
        return False
    previous = Path(asset.get("source_path") or "")
    if not previous.is_absolute() or not path.is_absolute():
        return False
    try:
        if path.resolve() == previous.resolve():
            return False
        if previous.exists() and path.exists() and path.samefile(previous):
            return False
    except OSError:
        return False
    return _relocation_file_complete(asset, torrent, path)


def prepare_path_identity(
    state: JsonObject, context: JsonObject, *, snapshot: tuple[JsonObject, int] | None
) -> None:
    """Admit a relocation only through the existing verified-instance authority."""
    context["snapshot"] = snapshot
    context["mapped_keys"] = _mapped_identity_keys(state)
    if snapshot is None:
        context["continuity"] = _path_identity_continuity(state, context)
        return
    torrent, index = snapshot
    asset_key = str(torrent["hashString"]).lower() + ":" + str(index)
    context["moves"] = {
        key: owners for key, owners in context["moves"].items() if key == asset_key
    }
    copies = {
        key: item["assets"][asset_key]
        for key, item in state["items"].items()
        if asset_key in item["assets"]
    }
    current = {
        key: asset
        for key, asset in copies.items()
        if not (asset.get("superseded_by") or asset.get("superseded_asset_id"))
        or verified_asset_relocation(asset, torrent, Path(context["source"]))
    }
    if len(current) > 1:
        message = "combined_asset_owner_conflict"
        raise MediaError(message)
    if not current:
        return
    key, asset = next(iter(current.items()))
    context["moves"][asset_key] = [key]
    if verified_asset_relocation(asset, torrent, Path(context["source"])):
        context["previous_paths"][key] = asset["source_path"]
        context["owners"].add(key)
    context["continuity"] = _path_identity_continuity(state, context)


def _path_move_instance(
    state: JsonObject, asset: JsonObject, context: JsonObject
) -> bool:
    snapshot = context["snapshot"]
    if snapshot is not None:
        torrent, index = snapshot
        if (str(torrent["hashString"]).lower(), index) != (
            asset["torrent_hash"],
            asset["file_index"],
        ):
            return False
        if asset_instance(torrent) is not None:
            return True
        return not (
            asset.get("torrent_instance") or asset.get("retired_instances")
        ) and (asset.get("source_path") == context["source"])
    record = state["torrents"].get(asset["torrent_hash"], {})
    observed = asset_instance(
        {
            "id": record.get("native_id"),
            "_daemon_epoch": record.get("daemon_epoch"),
            "addedDate": record.get("added_at"),
        }
    )
    return observed is not None and asset.get("torrent_instance") == observed


def _path_move_plan(
    state: JsonObject, key: str, context: JsonObject
) -> list[tuple[str, str]]:
    plan = []
    for asset_key, owners in context["moves"].items():
        if len(owners) != 1:
            message = "combined_asset_owner_conflict"
            raise MediaError(message)
        owner = owners[0]
        if owner == key:
            continue
        asset = state["items"][owner]["assets"][asset_key]
        if not _path_move_instance(state, asset, context):
            message = "combined_asset_instance_unverified"
            raise MediaError(message)
        _validate_path_target(state, key, owner, asset_key)
        plan.append((asset_key, owner))
    return plan


def _retain_retired_instances(current: JsonObject, historical: JsonObject) -> None:
    rows = list(historical.get("retired_instances", []))
    previous = historical.get("torrent_instance")
    if previous and previous != current.get("torrent_instance"):
        rows.append({**previous, "source_path": historical["source_path"]})
    if rows:
        retained = current.setdefault("retired_instances", [])
        retained.extend(row for row in rows if row not in retained)


def transfer_path_identity(
    state: JsonObject, metadata: JsonObject, context: JsonObject
) -> None:
    """Move only proven active assets and their exact torrent file-key mappings."""
    key = metadata["content_key"]
    plan = _path_move_plan(state, key, context)
    target = state["items"].setdefault(key, {**metadata, "assets": {}, "progress": {}})
    for asset_key, owner in plan:
        source = state["items"][owner]["assets"][asset_key]
        historical = target["assets"].pop(asset_key, None)
        if historical is not None:
            _retain_retired_instances(source, historical)
        transfer_asset_identity(
            {owner: state["items"][owner], key: target}, key, asset_key
        )
        moved = target["assets"][asset_key]
        record = state["torrents"].get(moved["torrent_hash"], {})
        mappings = record.get("file_keys", {})
        index = str(moved["file_index"])
        if mappings.get(index) == owner:
            mappings[index] = key


def _validate_path_target(
    state: JsonObject, key: str, owner: str, asset_key: str
) -> None:
    copies = {
        old_key: item["assets"][asset_key]
        for old_key, item in state["items"].items()
        if old_key != owner and asset_key in item["assets"]
    }
    if copies and (set(copies) != {key} or copies[key].get("superseded_by") != owner):
        message = "combined_asset_duplicate_conflict"
        raise MediaError(message)


def _path_identity_continuity(state: JsonObject, context: JsonObject) -> set[str]:
    owners = set()
    for asset_key, candidates in context["moves"].items():
        if len(candidates) != 1:
            continue
        key = candidates[0]
        asset = state["items"][key]["assets"][asset_key]
        if not _path_move_instance(state, asset, context):
            continue
        snapshot = context["snapshot"]
        previous = asset.get("torrent_instance")
        incoming = asset_instance(snapshot[0]) if snapshot is not None else None
        if (
            snapshot is not None
            and previous
            and (not incoming or new_asset_instance(previous, incoming))
        ):
            continue
        owners.add(key)
    return owners


def _mapped_identity_keys(state: JsonObject) -> set[str]:
    return {
        key
        for row in state["torrents"].values()
        for key in row.get("file_keys", {}).values()
    }


class ManualPathServices(NamedTuple):
    """Existing catalogue reads and explicit manual-selection callbacks."""

    read: Callable[..., Any]
    replay_allowed: Callable[..., bool]
    deadline: float
    chooser: Callable[..., Path]
    candidates: Callable[..., list[Path]]
    detect_type: Callable[..., str]


class LegacyPathServices(NamedTuple):
    """Existing completed-file, discovery and choice callbacks."""

    completed: Callable[..., Any]
    candidates: Callable[..., list[Path]]
    detect_type: Callable[..., str]
    chooser: Callable[..., Path]


def manual_path_selection(
    controller: Any,
    payload: dict[str, Any],
    root: Path,
    digest: str | None,
    *,
    services: ManualPathServices,
) -> tuple[dict[str, Any], bool]:
    """Select or register a manual scope without unbounded catalogue waits."""
    deadline = services.deadline
    catalog = controller.catalog
    read = services.read
    kind = str(payload.get("media_type") or "auto")
    try:
        return read(
            catalog, "select", kind, root=root, torrent_hash=digest, deadline=deadline
        ), False
    except MediaError as error:
        if services.replay_allowed(error, payload, root):
            return read(
                catalog,
                "select_series_replay",
                root,
                digest,
                services.chooser,
                deadline=deadline,
            ), False
        if str(error) != "no_completed_media" or digest:
            raise
        if root.is_file() and read(catalog, "known_under", root, deadline=deadline):
            return read(catalog, "select_manual_file", root, deadline=deadline), True
    candidates = read(
        catalog,
        "new_local_paths",
        services.candidates(root),
        deadline,
        deadline=deadline,
    )
    kind = services.detect_type(root, candidates, payload)
    candidates.sort(key=lambda file: (file.stat().st_size, str(file)), reverse=True)
    controller.add_local(candidates, kind, deadline=deadline)
    if root.is_file():
        return read(catalog, "select_manual_file", root, deadline=deadline), True
    return read(catalog, "select", kind, root=root, deadline=deadline), False


def legacy_play_candidates(
    payload: JsonObject, root: Path, services: LegacyPathServices
) -> tuple[Path, str]:
    """Choose from the existing completed or explicit local scope."""
    try:
        completed, matched, _ = services.completed(payload, root, timeout=2)
    except (OSError, ValueError, RuntimeError):
        completed, matched = [], None
    candidates = completed if matched is not None else services.candidates(root)
    if not candidates:
        message = "no_completed_media"
        raise MediaError(message)
    kind = services.detect_type(root, candidates, payload, matched)
    return services.chooser(candidates, kind), kind
