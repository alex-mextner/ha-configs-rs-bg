# Copyright (c) 2026 alex-mextner
"""Select fresh admitted sources around durable Kodi repeat ownership."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import logging
import os
import queue
import re
import signal
import stat
import subprocess
import sys
import threading
import time
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import uuid4

if TYPE_CHECKING:
    from collections.abc import Callable

SOURCE_ID = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
YOUTUBE_ID = re.compile(r"[A-Za-z0-9_-]{11}\Z")
VIRTUAL_FILE = "/__ha_verified_fireplace__"
MINIMUM_CATALOG_SOURCES = 2
OBSERVATION_MAX_AGE_SECONDS = 5.0
FRESH_STATUS_TIMEOUT = 2.0
PROGRESS_MAX_AGE_SECONDS = 5.0
SOURCE_PREPARATION_TIMEOUT = 45.0
NATIVE_STARTUP_TIMEOUT = 45.0
LAUNCH_TIMEOUT = 100.0
_events_spec = importlib.util.spec_from_file_location(
    "ha_kodi_fireplace_events", Path(__file__).with_name("ha_kodi_fireplace_events.py")
)
_events = importlib.util.module_from_spec(_events_spec)
_events_spec.loader.exec_module(_events)
REQUEST_ID, HASH, seconds = _events.REQUEST_ID, _events.HASH, _events.seconds

_policy_spec = importlib.util.spec_from_file_location(
    "ha_kodi_fireplace_policy", Path(__file__).with_name("ha_kodi_fireplace_policy.py")
)
_policy = importlib.util.module_from_spec(_policy_spec)
_policy_spec.loader.exec_module(_policy)

_ambient_spec = importlib.util.spec_from_file_location(
    "ha_host_ambient_media", Path(__file__).with_name("ha_host_ambient_media.py")
)
_ambient = importlib.util.module_from_spec(_ambient_spec)
_ambient_spec.loader.exec_module(_ambient)


def utc() -> str:
    """Return the current UTC instant in the receipt timestamp format."""
    return datetime.now(UTC).isoformat()


def file_hash(value: str) -> str:
    """Hash a native file identity without Kodi transport-header suffixes."""
    return hashlib.sha256(value.split("|", 1)[0].encode()).hexdigest()


def catalog_item(source: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize one fixed catalog entry."""
    item = dict(source)
    if not SOURCE_ID.fullmatch(str(item.get("id", ""))):
        error_message = "invalid_source_id"
        raise ValueError(error_message)
    if item.get("kind") == "local":
        name = item.get("filename", "")
        if Path(name).name != name or not HASH.fullmatch(str(item.get("sha256", ""))):
            error_message = "invalid_local_source"
            raise ValueError(error_message)
        item["path"] = str(Path.home() / "KodiLibrary/Ambience" / name)
    elif item.get("kind") != "youtube" or not YOUTUBE_ID.fullmatch(
        str(item.get("youtube_id", ""))
    ):
        error_message = "invalid_youtube_source"
        raise ValueError(error_message)
    return item


def catalog(
    media_path: Path | str | None, expected_sha256: str | None
) -> list[dict[str, Any]]:
    """Load the source catalog or the explicitly supplied legacy asset."""
    if media_path is not None:
        return [
            {
                "id": "local-single",
                "kind": "local",
                "path": str(media_path),
                "sha256": expected_sha256,
                "title": Path(media_path).name,
            }
        ]
    data = json.loads(Path(__file__).with_name("kodi_fireplaces.json").read_text())
    if data.get("version") != 1 or not isinstance(data.get("sources"), list):
        error_message = "invalid_catalog"
        raise ValueError(error_message)
    result = [catalog_item(source) for source in data["sources"]]
    if (
        len({item["id"] for item in result}) != len(result)
        or len(result) < MINIMUM_CATALOG_SOURCES
    ):
        error_message = "invalid_catalog"
        raise ValueError(error_message)
    return result


class _CandidateAttempts:
    """Retain attempted and dispatched footage across the two launch passes."""

    def __init__(self) -> None:
        """Start with no footage prepared or dispatched for this request."""
        self.dispatched: set[str] = set()
        self.attempted: set[str] = set()


class SourceUnavailableError(Exception):
    """Preparation failed without sending a playback command."""


class SourceResolutionTimeoutError(SourceUnavailableError):
    """Preparation exhausted its allowance before any playback command."""


# Keep the public exception import used by existing callers.
SourceUnavailable = SourceUnavailableError


def _local_deadline(deadline: float, cancelled: threading.Event) -> None:
    if time.monotonic() >= deadline or cancelled.is_set():
        error_message = "asset_deadline"
        raise SourceUnavailable(error_message)


def _local_digest(stream: Any, deadline: float, cancelled: threading.Event) -> str:
    digest = hashlib.sha256()
    while True:
        _local_deadline(deadline, cancelled)
        chunk = stream.read(1024 * 1024)
        if not chunk:
            break
        digest.update(chunk)
    _local_deadline(deadline, cancelled)
    return digest.hexdigest()


def resolve_local(
    source: dict[str, Any],
    deadline: float,
    cancelled: threading.Event,
    *,
    cache: Any = None,
) -> dict[str, Any]:
    """Verify unchanged local bytes once, with cancellation and final path checks."""
    _local_deadline(deadline, cancelled)
    path = Path(source["path"])
    expected = source["sha256"]
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode):
                error_message = "asset_unavailable"
                raise SourceUnavailable(error_message)
            stamp = _policy.local_stamp(before)
            cached = cache is not None and cache.verified(path, expected, stamp)
            if not cached and _local_digest(stream, deadline, cancelled) != expected:
                error_message = "asset_unverified"
                raise SourceUnavailable(error_message)
            if _policy.local_stamp(os.fstat(stream.fileno())) != stamp:
                error_message = "asset_changed"
                raise SourceUnavailable(error_message)
        if not _policy.local_identity_matches(path, stamp):
            error_message = "asset_changed"
            raise SourceUnavailable(error_message)
    except OSError as error:
        error_message = "asset_unavailable"
        raise SourceUnavailable(error_message) from error
    _local_deadline(deadline, cancelled)
    if not cached and cache is not None:
        cache.remember(path, expected, stamp)
    _local_deadline(deadline, cancelled)
    return {"file": str(path), "title": source.get("title"), "local_stamp": stamp}


def resolver_output(
    process: subprocess.Popen[str], deadline: float, cancelled: threading.Event
) -> str:
    """Collect one resolver result while observing the shared deadline."""
    while True:
        remaining = deadline - time.monotonic()
        if cancelled.is_set():
            error_message = "youtube_deadline_or_cancelled"
            raise SourceUnavailable(error_message)
        if remaining <= 0:
            error_message = "source_resolution_timeout"
            raise SourceResolutionTimeoutError(error_message)
        try:
            output, _ = process.communicate(timeout=min(0.2, remaining))
        except subprocess.TimeoutExpired:
            continue
        else:
            if process.returncode:
                error_message = "youtube_unavailable"
                raise SourceUnavailable(error_message)
            return output


def reap_resolver(process: subprocess.Popen[str]) -> None:
    """Kill and reap the resolver process group and close its pipes."""
    with suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)
    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired as error:
        error_message = "resolver_cleanup_unconfirmed"
        raise SourceUnavailable(error_message) from error
    finally:
        for stream in (process.stdout, process.stderr):
            if stream is not None:
                stream.close()


def resolve_source(
    source: dict[str, Any],
    deadline: float,
    attempt_id: str,
    cancelled: threading.Event | None = None,
    *,
    cache: Any = None,
) -> dict[str, Any]:
    """Prepare a catalog source with a bounded, isolated resolver process."""
    cancelled = cancelled or threading.Event()
    if source["kind"] == "local":
        return resolve_local(source, deadline, cancelled, cache=cache)
    script = Path(__file__).with_name("ha_kodi_youtube_resolve.py")
    process = None
    try:
        command = [
            sys.executable,
            str(script),
            "--video-id",
            source["youtube_id"],
            "--request-id",
            attempt_id,
        ]
        # Fixed helper, validated catalog ID and generated attempt UUID; no shell.
        process = subprocess.Popen(  # noqa: S603
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        target = json.loads(
            resolver_output(
                process,
                min(deadline, time.monotonic() + SOURCE_PREPARATION_TIMEOUT),
                cancelled,
            )
        )
        if not isinstance(target, dict) or not isinstance(target.get("file"), str):
            error_message = "youtube_invalid_result"
            raise SourceUnavailable(error_message)
    except (OSError, ValueError) as error:
        error_message = "youtube_unavailable"
        raise SourceUnavailable(error_message) from error
    else:
        return target
    finally:
        if process is not None:
            try:
                reap_resolver(process)
            except OSError as error:
                error_message = "resolver_cleanup_unconfirmed"
                raise SourceUnavailable(error_message) from error


_LOGGER = logging.getLogger(__name__)


class RotatingFireplaceController(_events.FireplaceEvents):
    """Coordinate source selection, bounded opening and durable ownership proof."""

    # Preserve the established callback and configuration injection API.
    def __init__(  # noqa: PLR0913, PLR0915
        self,
        owner_factory: Callable[..., Any],
        error_type: type[Exception],
        rpc: Callable[[str, dict[str, Any], float], Any],
        receipt_path: Path,
        *,
        state_writer: Callable[[Path, dict[str, Any]], None],
        rejected_error_type: type[Exception] | None = None,
        sources: list[dict[str, Any]] | None = None,
        resolver: Callable[[dict[str, Any], float], dict[str, Any]] | None = None,
        media_path: Path | str | None = None,
        expected_sha256: str | None = None,
        auto_monitor: bool = True,
        operation_timeout: float = LAUNCH_TIMEOUT,
        poll_interval: float = 0.1,
        progress_interval: float = 0.25,
        chooser: Callable[[list[dict[str, Any]]], None] | None = None,
        wall_clock: Callable[[], float] = time.time,
        draw: Callable[[], float] | None = None,
        before_open: Callable[[float, Callable[[], None]], None] | None = None,
        **owner_options: Any,
    ) -> None:
        """Bind the transport, persistence and repeat-owner dependencies."""
        self.Error = error_type
        self.NotDispatched = rejected_error_type or error_type
        self._rpc = rpc
        self._before_open = before_open
        self._write_state = state_writer
        self._receipt = Path(receipt_path)
        self._local_cache = _policy.LocalAssetCache(
            self._receipt.with_name("fireplace-media-cache.json"), state_writer
        )
        self._state_path = self._receipt.with_name("fireplace-selection.json")
        self._generation = self._receipt.parent / "youtube/current-request.json"
        self._sources = (
            list(sources)
            if sources is not None
            else catalog(media_path, expected_sha256)
        )
        self._catalog_loader = (
            (lambda: catalog(media_path, expected_sha256))
            if sources is None and media_path is None
            else None
        )
        self._ids = {source["id"] for source in self._sources}
        self._resolver = resolver
        self._shuffle = chooser
        # Preserve the deterministic chooser seam for existing native fixtures;
        # production uses the same nonzero random grid as the guinea-pig script.
        self._draw = draw or ((lambda: 0.5) if chooser is not None else None)
        self._timeout, self._poll = operation_timeout, poll_interval
        self._progress_interval, self._auto_monitor = progress_interval, auto_monitor
        self._lock, self._snapshot_lock = threading.RLock(), threading.Lock()
        self._observation_ready = threading.Condition(self._snapshot_lock)
        self._snapshot_observed_since = None
        self._cancel_lock = threading.Lock()
        self._monitor_lock = threading.Lock()
        self._closing, self._cancelled = threading.Event(), threading.Event()
        self._thread = None
        self._events = queue.Queue(maxsize=32)
        self._wake = threading.Event()
        self._watchdog = None
        self._watchdog_token = None
        self._watchdog_sample = None
        self._watchdog_clock = time.monotonic
        self._ended_identity = None
        self._advancing_from = None
        self._event_ids = set()
        self._manual_epoch = 0
        self._automatic_epoch = None
        self._transition_intent = None
        self._auto_idle_repeat = None
        self._required_file = None
        self._session_recoveries = 0
        self._recovery_control = None
        self._active = self._pending = self._matched = self._target = None
        self._last_source = self._load_error = None
        self._last_time = self._last_title = self._progress = None
        self._failed_request = self._launching = self._opening = False
        self._repeat_migration = False
        self._launch_admitted = False
        self._launch_sequence = None
        self._stopping_identity = None
        self._confirmed_power_stop = None
        self._fallback_repeat = None
        self._stop_requested = False
        self._power_fenced = False
        self._preparation_cancelled = False
        self._preparation_retired = False
        self._preparation_epoch = uuid4().hex
        self._intent_seq = 0
        self._delivery_snapshot = []
        self._delivery_ended = None
        self._snapshot = self._empty()
        try:
            self._policy = _policy.SourcePolicy(
                self._receipt.with_name("fireplace-policy.json"),
                state_writer,
                wall_clock,
            )
        except (OSError, ValueError, TypeError, AttributeError):
            self._policy = None
            self._load_error = "policy_unreadable"
        self._load_generation()
        self._load_selection(media_path)
        self._publish_delivery()
        self._reset_automation_after_restart()
        self._owner = owner_factory(
            self._rpc_adapter,
            self._receipt,
            media_path=VIRTUAL_FILE,
            expected_sha256="",
            auto_monitor=False,
            operation_timeout=min(8.0, operation_timeout),
            startup_timeout=min(NATIVE_STARTUP_TIMEOUT, operation_timeout),
            poll_interval=poll_interval,
            asset_check=self._asset_check,
            repeat_mode="off",
            before_repeat_migration=self._before_repeat_migration,
            **owner_options,
        )
        if self._owner.status().get("error") == "owner_unreadable":
            self._load_error = "selection_unreadable"
        if self._preparation_cancelled and not self._load_error:
            self._retire_cancelled_preparation()
        if self._load_error:
            self._snapshot.update(state="error", error=self._load_error)
        elif self._owner.status()["owned"]:
            self._snapshot.update(state="recovering", owned=True)

    @staticmethod
    def _require_valid_generation(
        cancelled: object, sequence: object, *, preparation_cancelled: object = False
    ) -> None:
        if (
            type(cancelled) is not bool
            or type(sequence) is not int
            or sequence < 0
            or type(preparation_cancelled) is not bool
        ):
            error_message = "invalid_generation"
            raise ValueError(error_message)

    def _load_generation(self) -> None:
        try:
            if not self._generation.exists():
                return
            value = json.loads(self._generation.read_text())
            cancelled, sequence = (
                value.get("cancelled", False),
                value.get("intent_seq", 0),
            )
            preparation_cancelled = value.get("preparation_cancelled", False)
            self._require_valid_generation(
                cancelled, sequence, preparation_cancelled=preparation_cancelled
            )
            self._preparation_cancelled = preparation_cancelled
            self._stop_requested, self._intent_seq = cancelled, sequence
            if cancelled or preparation_cancelled:
                self._cancelled.set()
        except (OSError, ValueError, TypeError, AttributeError):
            self._load_error = "selection_unreadable"

    def _validate_identity(
        self, value: object, *, pending: bool = False
    ) -> dict[str, Any] | None:
        if value is None:
            return None
        if not isinstance(value, dict) or value.get("source_id") not in self._ids:
            error_message = "invalid_selection"
            raise ValueError(error_message)
        preparing = pending and value.get("phase") == "preparing"
        if not preparing and not HASH.fullmatch(str(value.get("file_hash", ""))):
            error_message = "invalid_selection"
            raise ValueError(error_message)
        if value.get("open_hash") is not None and not HASH.fullmatch(
            str(value["open_hash"])
        ):
            error_message = "invalid_selection"
            raise ValueError(error_message)
        return value

    def _read_selection(
        self,
    ) -> tuple[str | None, dict[str, Any] | None, dict[str, Any] | None]:
        state = json.loads(self._state_path.read_text())
        if not isinstance(state, dict) or state.get("version") != 1:
            error_message = "invalid_selection"
            raise ValueError(error_message)
        last = state.get("last_successful_source_id")
        if last is not None and not SOURCE_ID.fullmatch(last):
            error_message = "invalid_history"
            raise ValueError(error_message)
        active = self._validate_identity(state.get("active"))
        pending = self._validate_identity(state.get("pending"), pending=True)
        if pending is not None and pending.get("phase") not in {
            "preparing",
            "prepared",
            "opening",
        }:
            error_message = "invalid_pending"
            raise ValueError(error_message)
        return last, active, pending

    def _load_selection(self, media_path: Path | str | None) -> None:
        try:
            if self._state_path.exists():
                self._last_source, self._active, self._pending = self._read_selection()
            elif self._receipt.exists() and media_path is None:
                self._load_legacy()
        except (OSError, ValueError, TypeError, AttributeError):
            self._load_error = "selection_unreadable"

    def _load_legacy(self) -> None:
        legacy = next(
            (item for item in self._sources if item["id"] == "local-fastily"), None
        )
        if legacy is not None:
            self._active = {
                "source_id": legacy["id"],
                "source_kind": "local",
                "file_hash": file_hash(legacy["path"]),
                "request_id": None,
                "launch_started_at": None,
                "title": legacy["title"],
            }
            self._last_source = legacy["id"]

    @staticmethod
    def _empty() -> dict[str, Any]:
        return {
            "state": "idle",
            "owned": False,
            "file_matches": False,
            "repeat": None,
            "observed_at": None,
            "error": None,
            "source_id": None,
            "source_kind": None,
            "selection_basis": None,
            "verification_status": None,
            "request_id": None,
            "launch_started_at": None,
            "title": None,
            "progressing": False,
        }

    def _publish(self, value: dict[str, Any]) -> dict[str, Any]:
        with self._observation_ready:
            self._snapshot = dict(value)
            self._snapshot_observed_since = None
            self._observation_ready.notify_all()
        return dict(value)

    def status(self) -> dict[str, Any]:
        """Return the published receipt while rejecting stale playback evidence."""
        with self._snapshot_lock:
            value = dict(self._snapshot)
        stamp = value.get("observed_at")
        if value["state"] in {"playing", "paused"} and (
            not stamp
            or (datetime.now(UTC) - datetime.fromisoformat(stamp)).total_seconds()
            > OBSERVATION_MAX_AGE_SECONDS
        ):
            value.update(state="unknown", progressing=False, error="stale_observation")
        return value

    def fresh_status(self) -> dict[str, Any]:
        """Wait up to two seconds for this request's new native observation."""
        started = time.monotonic()
        if (
            self._load_error
            or self._power_fenced
            or self._closing.is_set()
            or not self._recovery_pending()
        ):
            return self.status()
        self.request_observation()
        deadline = started + FRESH_STATUS_TIMEOUT
        with self._observation_ready:
            while (
                self._snapshot_observed_since is None
                or self._snapshot_observed_since < started
            ):
                remaining = deadline - time.monotonic()
                if remaining <= 0 or self._power_fenced or self._closing.is_set():
                    break
                self._observation_ready.wait(remaining)
            fresh = (
                self._snapshot_observed_since is not None
                and self._snapshot_observed_since >= started
            )
        value = self.status()
        if not fresh and value["state"] not in {"idle", "error"}:
            value.update(
                state="unknown", progressing=False, error="observation_pending"
            )
        return value

    def _complete_observation(
        self, value: dict[str, Any], started: float, sequence: int
    ) -> dict[str, Any]:
        """Mark only a new, still-current native read as ready for HTTP refresh."""
        with self._cancel_lock:
            if self._observation_current(sequence):
                with self._observation_ready:
                    if self._snapshot == value:
                        self._snapshot_observed_since = started
                        self._observation_ready.notify_all()
        return value

    def _store(self) -> None:
        if self._load_error:
            raise self.Error(self._load_error)
        self._write_state(
            self._state_path,
            {
                "version": 1,
                "last_successful_source_id": self._last_source,
                "active": self._active,
                "pending": self._pending,
            },
        )
        self._publish_delivery()

    def _asset_check(self) -> None:
        if (
            not self._target
            or not self._pending
            or file_hash(self._target["file"]) != self._pending["file_hash"]
        ):
            error_message = "selection_unverified"
            raise self.Error(error_message)
        stamp = self._target.get("local_stamp")
        if stamp is not None and not _policy.local_identity_matches(
            Path(self._target["file"]), stamp
        ):
            error_message = "asset_changed"
            raise self.Error(error_message)

    def _check_cancelled(self) -> None:
        if (
            self._closing.is_set()
            or self._cancelled.is_set()
            or (
                self._automatic_epoch is not None
                and self._automatic_epoch != self._manual_epoch
            )
        ):
            error_message = "cancelled"
            raise self.Error(error_message)

    def _write_generation(self, attempt_id: str) -> None:
        self._write_state(
            self._generation,
            {
                "request_id": attempt_id,
                "cancelled": self._stop_requested,
                "intent_seq": self._intent_seq,
                **(
                    {"preparation_cancelled": True}
                    if self._preparation_cancelled
                    else {}
                ),
            },
        )

    def _preparation_identity(self) -> str | None:
        if (
            self._cancelled.is_set()
            or self._opening
            or (self._pending and self._pending.get("phase") == "opening")
            or not (self._launch_admitted or self._pending)
        ):
            return None
        return f"{self._preparation_epoch}:{self._intent_seq}"

    def preparation_identity(self) -> str | None:
        """Read the current preparation independently of fireplace-only load errors."""
        with self._cancel_lock:
            return self._preparation_identity()

    def _retire_cancelled_preparation(self) -> None:
        with self._cancel_lock:
            if (
                not self._preparation_cancelled
                or self._stop_requested
                or self._preparation_retired
            ):
                return
            if self._pending and self._pending.get("phase") == "opening":
                # This cannot be produced by the synchronized pre-Open boundary.
                # Preserve ambiguous durable media rather than deleting its identity.
                self._load_error = "preparation_cancellation_conflict"
                return
            self._pending = self._target = None
            self._store()
            active = self._active.get("attempt_id") if self._active else None
            self._write_generation(active or str(uuid4()))
            self._preparation_retired = True

    def cancel_preparation(self, expected_identity: str | None) -> bool:
        """Fence only the captured preparation and preserve active playback delivery."""
        with self._cancel_lock:
            if (
                expected_identity is None
                or expected_identity != self._preparation_identity()
            ):
                return False
            self._intent_seq += 1
            sequence = self._intent_seq
            self._preparation_cancelled = True
            self._preparation_retired = False
            self._cancelled.set()
            # Persist before waiting: restart cannot revive this preparation.
            # This flag deliberately does not set the explicit Stop intent.
            self._write_generation(str(uuid4()))
        if not self._lock.acquire(blocking=False):
            # The durable fence is already authoritative. The resolver may still
            # be reaping its child; observation retires its local preparation
            # after the lock is released, without cancelling the next owner.
            self.request_observation()
            return True
        try:
            with self._cancel_lock:
                if self._intent_seq != sequence:
                    return False
            self._retire_cancelled_preparation()
            return True
        finally:
            self._lock.release()

    def _publish_delivery(self) -> None:
        """Expose durable delivery leases without taking the resolver lock."""
        rows = []
        if self._active is not None:
            rows.append({**self._active, "phase": "active"})
        if self._delivery_ended is not None:
            ended = {**self._delivery_ended, "phase": "ended"}
            rows = [
                row for row in rows if row.get("attempt_id") != ended.get("attempt_id")
            ]
            rows.append(ended)
        if self._pending is not None and self._pending.get("phase") == "opening":
            rows.append(dict(self._pending))
        for row in rows:
            row.setdefault("intent_id", row.get("request_id"))
        with self._snapshot_lock:
            self._delivery_snapshot = rows

    def delivery_identities(self) -> list[dict[str, Any]]:
        """Read durable delivery identities without waiting for preparation."""
        with self._snapshot_lock:
            return [dict(row) for row in self._delivery_snapshot]

    def _set_generation(self, attempt_id: str) -> None:
        with self._cancel_lock:
            self._check_cancelled()
            self._write_generation(attempt_id)

    def _cancel_attempt(self) -> None:
        with self._cancel_lock:
            self._write_generation(str(uuid4()))

    def _check_deadline(self, deadline: float) -> None:
        self._check_cancelled()
        if time.monotonic() >= deadline:
            error_message = "deadline"
            raise self.Error(error_message)

    def _reset_prepared_open(self) -> None:
        self._opening = False
        self._pending["phase"] = "prepared"
        self._store()

    def _check_listener_readiness(self, deadline: float) -> None:
        if self._before_open is not None:
            self._before_open(deadline, self._check_cancelled)
        self._check_deadline(deadline)

    def _before_repeat_migration(self, deadline: float) -> None:
        """Validate the listener before legacy Stop/SetRepeat can change playback."""
        self._check_listener_readiness(deadline)
        self._repeat_migration = True

    def _open_candidate(self, params: dict[str, Any], deadline: float) -> Any:
        self._check_cancelled()
        self._asset_check()
        if params != {"item": {"file": VIRTUAL_FILE}}:
            error_message = "invalid_open"
            raise self.Error(error_message)
        self._check_listener_readiness(deadline)
        self._pending["phase"] = "opening"
        self._store()
        reservation = None
        content = self._pending["content_id"]
        try:
            self._check_deadline(deadline)
            reservation = self._policy.remember(content, consume=True)
            self._check_deadline(deadline)
            self._check_fallback_intent(deadline)
            self._check_required_file(deadline)
            self._check_recovery_speed(deadline)
            self._asset_check()
            self._check_deadline(deadline)
        except Exception:
            try:
                if reservation is not None:
                    self._policy.release(content, reservation)
            finally:
                self._reset_prepared_open()
            raise
        self._opening = True
        try:
            return self._rpc(
                "Player.Open",
                {"item": {"file": self._target.get("open_file", self._target["file"])}},
                deadline,
            )
        except self.NotDispatched:
            try:
                self._policy.release(content, reservation)
            finally:
                self._reset_prepared_open()
            raise

    def _check_required_file(self, deadline: float) -> None:
        if self._required_file is None:
            return
        players = self._rpc("Player.GetActivePlayers", {}, deadline)
        if players == [] and self._owner.replacement_idle_repeat is not None:
            self._fallback_repeat = self._owner.replacement_idle_repeat
            self._check_fallback_intent(deadline)
            self._required_file = None
            return
        if (
            not isinstance(players, list)
            or len(players) != 1
            or players[0].get("playerid") != 1
            or players[0].get("type") != "video"
        ):
            error_message = "playback_changed"
            raise self.Error(error_message)
        item = self._rpc(
            "Player.GetItem", {"playerid": 1, "properties": ["file"]}, deadline
        )
        raw = item.get("item", {}).get("file")
        if not isinstance(raw, str) or file_hash(raw) not in self._required_file:
            error_message = "playback_changed"
            raise self.Error(error_message)

    def _check_recovery_speed(self, deadline: float) -> None:
        if self._automatic_epoch is None or self._required_file is None:
            return
        values = self._rpc(
            "Player.GetProperties",
            {"playerid": 1, "properties": ["repeat", "speed"]},
            deadline,
        )
        if (
            not isinstance(values, dict)
            or values.get("repeat") != "off"
            or type(values.get("speed")) not in {int, float}
            or values["speed"] != 1
        ):
            error_message = "automatic_playback_suspended"
            raise self.NotDispatched(error_message)

    def _check_fallback_intent(self, deadline: float) -> None:
        if self._fallback_repeat is None:
            return
        if self._rpc("Player.GetActivePlayers", {}, deadline) != []:
            error_message = "playback_changed"
            raise self.Error(error_message)
        mode = self._rpc(
            "Player.GetProperties", {"playerid": 1, "properties": ["repeat"]}, deadline
        )
        if not isinstance(mode, dict) or mode.get("repeat") != self._fallback_repeat:
            error_message = "playback_changed"
            raise self.Error(error_message)

    def _identities(self) -> list[dict[str, Any] | None]:
        if self._launching and self._opening and self._pending is not None:
            return [self._pending]
        values = [self._active]
        if self._pending is not None and self._pending.get("phase") == "opening":
            values.append(self._pending)
        return values

    def _match_item(self, result: Any) -> Any:
        if not isinstance(result, dict) or not isinstance(result.get("item"), dict):
            return result
        item = dict(result["item"])
        raw_file = item.get("file")
        if not isinstance(raw_file, str) or not raw_file:
            self._matched = None
            return result
        digest = file_hash(raw_file)
        self._matched = next(
            (
                value
                for value in self._identities()
                if value is not None
                and digest is not None
                and digest in {value.get("file_hash"), value.get("open_hash")}
            ),
            None,
        )
        if self._matched is not None:
            title = item.get("title") or item.get("label")
            self._last_title = title[:512] if isinstance(title, str) else None
        item["file"] = (
            VIRTUAL_FILE if self._matched is not None else "/__unrelated_media__"
        )
        return {**result, "item": item}

    def _rpc_adapter(self, method: str, params: dict[str, Any], deadline: float) -> Any:
        if self._closing.is_set():
            error_message = "stopped"
            raise self.NotDispatched(error_message)
        if (self._launching and self._cancelled.is_set()) or (
            self._transition_intent is not None
            and self._transition_intent != (self._intent_seq, self._manual_epoch)
        ):
            error_message = "cancelled"
            raise self.NotDispatched(error_message)
        params = dict(params)
        if method == "Player.Open":
            return self._open_candidate(params, deadline)
        if method == "Player.GetProperties" and "speed" in params.get("properties", []):
            params["properties"] = list(dict.fromkeys([*params["properties"], "time"]))
        if (
            method == "Player.Stop"
            and self._launching
            and self._matched is not None
            and (
                self._pending is self._matched
                or (self._repeat_migration and self._active is self._matched)
            )
        ):
            # Scope this acknowledgement to the exact internal Stop dispatch,
            # including the validated legacy lease being explicitly migrated.
            # A human Stop intent changes the sequence and still wins.
            with self._cancel_lock:
                self._check_cancelled()
                self._stopping_identity = self._matched, self._intent_seq
        result = self._rpc(method, params, deadline)
        if method == "Player.GetItem":
            return self._match_item(result)
        if (
            method == "Player.GetProperties"
            and isinstance(result, dict)
            and "time" in result
        ):
            self._last_time = seconds(result["time"])
        return result

    def _progressing(self, proof: dict[str, Any]) -> bool:
        if (
            proof["state"] != "playing"
            or not proof["file_matches"]
            or self._last_time is None
        ):
            self._progress = None
            return False
        now = time.monotonic()
        identity = tuple(
            (self._matched or {}).get(key)
            for key in ("source_id", "attempt_id", "file_hash")
        )
        previous = self._progress
        if previous is None or previous[0] != identity:
            self._progress = (identity, self._last_time, None)
            return False
        _, position, changed = previous
        if abs(self._last_time - position) >= self._progress_interval:
            self._progress = (identity, self._last_time, now)
            return True
        return changed is not None and now - changed <= PROGRESS_MAX_AGE_SECONDS

    def _proof(self, proof: dict[str, Any]) -> dict[str, Any]:
        value = {**self._empty(), **proof}
        identity = self._matched if proof["file_matches"] else self._active
        if identity is not None:
            value.update(
                {
                    key: identity.get(key)
                    for key in (
                        "source_id",
                        "source_kind",
                        "request_id",
                        "launch_started_at",
                    )
                }
            )
            basis, assessment = (
                identity.get("selection_basis"),
                identity.get("verification_status"),
            )
            value["selection_basis"] = (
                basis if basis in ("verified", "user_selected") else "unknown"
            )
            value["verification_status"] = (
                assessment
                if assessment in ("approved", "candidate", "rejected")
                else "unknown"
            )
            if proof["file_matches"]:
                value["title"] = self._last_title or identity.get("title")
        value["progressing"] = self._progressing(proof)
        if value["state"] == "playing" and not value["progressing"]:
            value.update(state="recovering", error="progress_unconfirmed")
        return value

    def _refresh_catalog(self) -> None:
        if self._catalog_loader is not None:
            try:
                sources = self._catalog_loader()
            except (OSError, ValueError, TypeError, AttributeError) as error:
                error_message = "catalog_unavailable"
                raise self.Error(error_message) from error
            self._sources = sources
            self._ids.update(source["id"] for source in sources)

    def _approved_sources(self) -> list[dict[str, Any]]:
        self._refresh_catalog()
        return [source for source in self._sources if _policy.admitted(source)]

    def _candidates(self, *, automatic: bool | None = None) -> list[dict[str, Any]]:
        if automatic is None:
            automatic = self._automatic_epoch is not None
        approved = self._approved_sources()
        excluded = {
            value.get("content_id", value["source_id"])
            for value in (self._active, self._pending)
            if value is not None
        }
        # Manual commands may cycle the recordings, but an alternate upload or
        # cache alias must never turn the last recording into apparent variety.
        last_content = self._last_recording_content()
        if last_content is not None:
            stamp = self._policy.history.get(last_content)
            if stamp is None or self._policy.clock() - stamp < _policy.REPLAY_INTERVAL:
                excluded.add(last_content)
        eligible = [
            source
            for source in approved
            if source["content_id"] not in excluded
            and self._policy.eligible(source, cooldown=automatic)
        ]
        if not automatic:
            eligible = self._prefer_other_recording(eligible, last_content)
        return eligible

    def _last_recording_content(self) -> str | None:
        """Map the durable previous source to its shared footage identity."""
        previous = next(
            (item for item in self._sources if item["id"] == self._last_source), None
        )
        return previous.get("content_id", previous["id"]) if previous else None

    @staticmethod
    def _prefer_other_recording(
        eligible: list[dict[str, Any]], last_content: str | None
    ) -> list[dict[str, Any]]:
        """Keep manual footage distinct even after a long quiet gap."""
        # Choose an available alternative before applying favorite weighting.
        alternatives = [
            source for source in eligible if source["content_id"] != last_content
        ]
        return alternatives or eligible

    def _content_multiplier(self, content: str) -> float:
        """Apply an explicit preference to the recording and all local aliases."""
        selected = any(
            _policy.admitted(source)
            and source["content_id"] == content
            and _policy.user_selected(source)
            for source in self._sources
        )
        default = "favorite" if selected else "normal"
        favorite = self._policy.preferences.get(content, default) == "favorite"
        return 2.0 if favorite else 1.0

    def _draw_cycle(self, contents: list[str]) -> list[str]:
        """Draw the shared weighted order without reordering its result."""
        rows = [{"content_id": content} for content in contents]
        if self._shuffle is not None:
            self._shuffle(rows)
        # History only breaks exactly equal ES keys. Never sort the weighted
        # result: doing so would erase the shared rarely-shown preference.
        rows.sort(
            key=lambda row: (
                row["content_id"] in self._policy.history,
                self._policy.history.get(row["content_id"], 0),
            )
        )
        options = {"draw": self._draw} if self._draw is not None else {}
        ranked = _ambient.weighted_order(
            rows,
            self._policy.shows,
            identity=lambda row: row["content_id"],
            multipliers={
                content: self._content_multiplier(content) for content in contents
            },
            **options,
        )
        return [row["content_id"] for row in ranked]

    def _cycle_candidates(
        self, *, new_cycle: bool, excluded: set[str] | None = None
    ) -> list[dict[str, Any]]:
        """Consume one durable ES permutation; keep aliases inside its position."""
        groups: dict[str, list[dict[str, Any]]] = {}
        for source in self._candidates():
            if excluded is None or source["content_id"] not in excluded:
                groups.setdefault(source["content_id"], []).append(source)
        if not groups:
            return []
        remaining = [content for content in self._policy.cycle if content in groups]
        if new_cycle or not remaining:
            remaining = self._draw_cycle(list(groups))
        self._check_cancelled()
        if remaining != self._policy.cycle:
            self._policy.replace_cycle(remaining)
        return [
            source
            for content in remaining
            for source in sorted(
                groups[content], key=lambda row: row["kind"] != "local"
            )
        ]

    def preflight(self, request_id: str | None = None) -> dict[str, Any]:
        """Check admission before any device power intent or Kodi RPC."""
        if request_id is not None and (
            not isinstance(request_id, str) or not REQUEST_ID.fullmatch(request_id)
        ):
            error_message = "invalid_request_id"
            raise self.Error(error_message)
        if not self._lock.acquire(blocking=False):
            return {
                "request_id": request_id,
                "available": False,
                "eligible_count": 0,
                "checked_at": utc(),
                "error": "busy",
            }
        try:
            if self._load_error:
                raise self.Error(self._load_error)
            candidates = self._candidates(automatic=False)
            return {
                "request_id": request_id,
                "available": bool(candidates),
                "eligible_count": len(candidates),
                "checked_at": utc(),
                "error": None if candidates else self._no_source_error(),
            }
        finally:
            self._lock.release()

    def _no_source_error(self) -> str:
        return (
            "no_eligible_source" if self._approved_sources() else "no_approved_source"
        )

    def preference(self, source_id: str | None, value: str) -> dict[str, Any]:
        """Save an explicit preference for this recording and its alternate uploads."""
        if not self._lock.acquire(blocking=False):
            error_message = "busy"
            raise self.Error(error_message)
        try:
            if self._load_error:
                raise self.Error(self._load_error)
            self._refresh_catalog()
            source_id = source_id or (self._active or {}).get("source_id")
            source = next(
                (item for item in self._sources if item["id"] == source_id), None
            )
            if source is None or not _policy.admitted(source):
                error_message = "unknown_source"
                raise self.Error(error_message)
            try:
                self._policy.preference(source["content_id"], value)
            except ValueError as error:
                error_message = "invalid_preference"
                raise self.Error(error_message) from error
            return {"source_id": source_id, "preference": value}
        finally:
            self._lock.release()

    def _restore_active_generation(self) -> None:
        if self._opening or self._load_error or self._active is None:
            return
        with self._cancel_lock:
            attempt_id = self._active.get("attempt_id")
            if attempt_id and not self._cancelled.is_set():
                self._write_generation(attempt_id)

    def _failure(
        self,
        request: dict[str, Any],
        code: str,
        *,
        uncertain: bool = False,
        sequence: int | None = None,
    ) -> None:
        with self._cancel_lock:
            expected = self._launch_sequence if sequence is None else sequence
            if expected != self._intent_seq:
                return
        if not uncertain:
            self._restore_active_generation()
            if self._pending is not None and self._pending.get("phase") in {
                "preparing",
                "prepared",
            }:
                self._pending = None
                self._store()
        self._failed_request = True
        value = self._empty()
        value.update(
            **request,
            state="unknown" if uncertain else "error",
            error=code,
            owned=self._owner.status()["owned"],
        )
        with self._cancel_lock:
            if expected != self._intent_seq:
                return
            self._publish(value)
        self.start_monitor()

    def _preparation_diagnostic(
        self,
        stage: str,
        started: float,
        deadline: float,
        *,
        error_code: str | None = None,
    ) -> None:
        """Log fixed stages and IDs without media URLs, headers or stderr."""
        pending = self._pending or {}
        now = time.monotonic()
        value = {
            "at": utc(),
            "stage": stage,
            "request_id": pending.get("request_id"),
            "attempt_id": pending.get("attempt_id"),
            "source_id": pending.get("source_id"),
            "source_kind": pending.get("source_kind"),
            "elapsed_ms": round((now - started) * 1000),
            "remaining_ms": round(max(0.0, deadline - now) * 1000),
            "error": error_code,
        }
        print(json.dumps(value, sort_keys=True), file=sys.stderr, flush=True)  # noqa: T201

    def _prepare(
        self,
        source: dict[str, Any],
        request: dict[str, Any],
        deadline: float,
        *,
        resolve_until: float | None = None,
    ) -> None:
        self._check_deadline(deadline)
        attempt_id = str(uuid4())
        # Recovery must know this is pre-Open before the generation changes.
        self._pending = {
            **request,
            "source_id": source["id"],
            "source_kind": source["kind"],
            "selection_basis": "user_selected"
            if _policy.user_selected(source)
            else "verified",
            "verification_status": _policy.assessment(source),
            "content_id": source["content_id"],
            "duration_seconds": source["duration_seconds"],
            "autoplay_armed": False,
            "native_start_pending": True,
            "automatic_recoveries": self._session_recoveries,
            "attempt_id": attempt_id,
            "phase": "preparing",
        }
        self._store()
        self._set_generation(attempt_id)
        resolve_deadline = min(
            deadline - min(3.0, self._timeout / 3),
            time.monotonic() + SOURCE_PREPARATION_TIMEOUT,
        )
        if resolve_until is not None:
            resolve_deadline = min(resolve_deadline, resolve_until)
        started = time.monotonic()
        self._preparation_diagnostic(
            "source_preparation_started", started, resolve_deadline
        )
        try:
            target = (
                self._resolver(source, resolve_deadline)
                if self._resolver
                else resolve_source(
                    source,
                    resolve_deadline,
                    attempt_id,
                    self._cancelled,
                    cache=self._local_cache,
                )
            )
        except SourceUnavailable as error:
            code = (
                "source_resolution_timeout"
                if isinstance(error, SourceResolutionTimeoutError)
                else "source_resolution_cancelled"
                if self._cancelled.is_set()
                else "source_unavailable"
            )
            self._preparation_diagnostic(
                "source_preparation_failed", started, resolve_deadline, error_code=code
            )
            raise
        self._check_deadline(deadline)
        if not isinstance(target, dict) or not isinstance(target.get("file"), str):
            error_message = "invalid_target"
            raise self.Error(error_message)
        self._preparation_diagnostic(
            "source_preparation_ready", started, resolve_deadline
        )
        self._target = target
        self._pending.update(
            file_hash=file_hash(target["file"]),
            open_hash=file_hash(target.get("open_file", target["file"])),
            title=target.get("title") or source.get("title"),
            phase="prepared",
        )
        self._store()
        self._progress = self._last_time = self._last_title = None
        self._opening = False

    def _open_owned(self, deadline: float) -> dict[str, Any]:
        self._check_deadline(deadline)
        try:
            return self._owner.start(force_new=True, deadline=deadline)
        except Exception as error:
            if str(error) == "playback_changed":
                self._active = self._pending = None
                self._store()
                raise
            self._cancel_attempt()
            self._check_cancelled()
            if not self._opening:
                error_message = "sources_unavailable"
                raise self.Error(error_message) from error
            error_message = "open_unconfirmed"
            raise self.Error(error_message) from error
        finally:
            self._repeat_migration = False

    def _promote(self) -> None:
        self._active = {
            key: value for key, value in self._pending.items() if key != "phase"
        }
        self._last_source = self._active["source_id"]
        if not self._active.get("content_id"):
            source = next(
                (item for item in self._sources if item["id"] == self._last_source), {}
            )
            self._active["content_id"] = source.get("content_id", self._last_source)
        self._policy.remember(self._active["content_id"])
        self._pending = None
        self._store()

    def _release_superseded(self, proof: dict[str, Any]) -> bool:
        if proof.get("repeat_superseded") is not True:
            return False
        self._active = self._pending = None
        self._store()
        return True

    def _require_progress_ownership(self, proof: dict[str, Any]) -> None:
        if self._release_superseded(proof):
            error_message = "playback_changed"
            raise self.Error(error_message)
        if not proof["owned"]:
            self._cancel_attempt()
            if proof.get("active") is not True:
                # Absence is not proof that a delayed native Open was cancelled.
                error_message = "open_unconfirmed"
                raise self.Error(error_message)
            self._active = self._pending = None
            self._store()
            error_message = "playback_changed"
            raise self.Error(error_message)

    def _await_progress(
        self, proof: dict[str, Any], deadline: float, *, final: bool = False
    ) -> dict[str, Any] | None:
        now = time.monotonic()
        # Reserve time for fallback only while another candidate remains.
        progress_deadline = (
            deadline if final else min(deadline, now + max(3.0, (deadline - now) / 2))
        )
        while time.monotonic() < progress_deadline:
            self._require_progress_ownership(proof)
            self._check_cancelled()
            value = self._proof(proof)
            if (
                value["state"] == "playing"
                and value["progressing"]
                and self._matched is self._pending
            ):
                self._promote()
                with self._cancel_lock:
                    self._check_cancelled()
                    self._publish(value)
                self.start_monitor()
                return value
            if self._closing.wait(self._poll):
                error_message = "cancelled"
                raise self.Error(error_message)
            proof = self._owner.observe(deadline=progress_deadline)
        self._require_progress_ownership(proof)
        self._cancel_attempt()
        try:
            stopped = self._owner.stop(deadline=deadline + 8.0)
        except Exception as error:
            error_message = "stop_unconfirmed"
            raise self.Error(error_message) from error
        if self._release_superseded(stopped):
            error_message = "playback_changed"
            raise self.Error(error_message)
        if stopped["owned"] or stopped.get("stopped") is not True:
            error_message = "stop_unconfirmed"
            raise self.Error(error_message)
        self._fallback_repeat = stopped["repeat"]
        # This exact dispatched replacement is now confirmed stopped. A fallback
        # must guard that idle/repeat proof, not the file it already replaced.
        self._required_file = None
        self._active = self._pending = None
        self._store()
        return None

    def _has_remaining_candidate(
        self, candidates: list[dict[str, Any]], dispatched: set[str]
    ) -> bool:
        """Count further recordings while retaining aliases before dispatch."""
        return any(
            source["content_id"] not in dispatched
            and self._policy.eligible(
                source, cooldown=self._automatic_epoch is not None
            )
            for source in candidates
        )

    def _preparation_slot(
        self,
        candidates: list[dict[str, Any]],
        index: int,
        dispatched: set[str],
        deadline: float,
    ) -> tuple[dict[str, Any], float | None]:
        """Reserve a normal preparation allowance for an eligible local fallback."""
        source = candidates[index]
        if source["kind"] == "local":
            return source, None
        for local_index in range(index + 1, len(candidates)):
            local = candidates[local_index]
            if (
                local["kind"] != "local"
                or local["content_id"] in dispatched
                or not self._policy.eligible(
                    local, cooldown=self._automatic_epoch is not None
                )
            ):
                continue
            reserve = min(SOURCE_PREPARATION_TIMEOUT, self._timeout / 2)
            fallback_start = deadline - reserve
            if time.monotonic() < fallback_start:
                return source, fallback_start
            # Try the local source now without discarding untried online sources;
            # they can still succeed if this local file is missing or has changed.
            candidates.insert(index, candidates.pop(local_index))
            return local, None
        return source, None

    def _prepare_candidate(
        self,
        source: dict[str, Any],
        request: dict[str, Any],
        deadline: float,
        resolve_until: float | None,
        remaining: list[dict[str, Any]],
    ) -> tuple[dict[str, Any] | None, bool]:
        """Prepare one alias, preserving its queue position when intent changes."""
        try:
            self._prepare(source, request, deadline, resolve_until=resolve_until)
            return self._open_owned(deadline), False
        except SourceUnavailable as error:
            # A pause or seek may cancel the actual local digest or resolver.
            # That is not evidence that this recording failed.
            self._check_cancelled()
            resolution_timed_out = isinstance(error, SourceResolutionTimeoutError)
            self._cancel_attempt()
            if not any(
                item["content_id"] == source["content_id"] for item in remaining
            ):
                self._policy.consume(source["content_id"])
            return None, resolution_timed_out

    def _run_candidate_pass(
        self,
        candidates: list[dict[str, Any]],
        request: dict[str, Any],
        starting: dict[str, Any],
        deadline: float,
        attempts: _CandidateAttempts,
    ) -> tuple[dict[str, Any] | None, bool, bool]:
        """Try one finite candidate list within the original launch deadline."""
        resolution_timed_out = opened_source = False
        for index in range(len(candidates)):
            source = candidates[index]
            self._check_cancelled()
            if time.monotonic() >= deadline:
                break
            if source["content_id"] in attempts.dispatched or not self._policy.eligible(
                source, cooldown=self._automatic_epoch is not None
            ):
                continue
            source, resolve_until = self._preparation_slot(
                candidates, index, attempts.dispatched, deadline
            )
            attempts.attempted.add(source["content_id"])
            opened, timed_out = self._prepare_candidate(
                source, request, deadline, resolve_until, candidates[index + 1 :]
            )
            resolution_timed_out |= timed_out
            if opened is None:
                continue
            opened_source = True
            attempts.dispatched.add(source["content_id"])
            value = self._await_progress(
                opened,
                deadline,
                final=not self._has_remaining_candidate(
                    candidates[index + 1 :], attempts.dispatched
                ),
            )
            if value is not None:
                return value, resolution_timed_out, opened_source
            self._publish(starting)
        return None, resolution_timed_out, opened_source

    def _run_candidates(
        self,
        candidates: list[dict[str, Any]],
        request: dict[str, Any],
        starting: dict[str, Any],
        deadline: float,
    ) -> dict[str, Any]:
        resolution_timed_out = opened_source = False
        attempts = _CandidateAttempts()
        candidates = list(candidates)
        # One exhausted remainder may lead to one fresh full draw. Both passes
        # retain the original deadline and never retry attempted footage.
        for cycle_pass in range(2):
            value, timed_out, opened = self._run_candidate_pass(
                candidates,
                request,
                starting,
                deadline,
                attempts,
            )
            resolution_timed_out |= timed_out
            opened_source |= opened
            if value is not None:
                return value
            self._check_cancelled()
            if cycle_pass or time.monotonic() >= deadline:
                break
            candidates = self._cycle_candidates(
                new_cycle=False, excluded=attempts.attempted
            )
            if not candidates:
                break
        self._check_cancelled()
        error_message = (
            "source_resolution_timeout"
            if resolution_timed_out and not opened_source
            else "sources_unavailable"
        )
        raise self.Error(error_message)

    def _require_current_ownership(
        self, deadline: float, *, require_owned: bool, preserve_ended: bool
    ) -> None:
        """Capture the exact current file before an admitted replacement begins."""
        self._required_file = None
        if not preserve_ended:
            self._delivery_ended = None
        if not require_owned:
            return
        proof = self._owner.observe(deadline=deadline)
        if not proof["owned"] or not proof["file_matches"] or self._active is None:
            error_message = "not_playing"
            raise self.Error(error_message)
        self._required_file = {
            self._active.get("file_hash"),
            self._active.get("open_hash"),
        }

    def start(
        self,
        request_id: str | None = None,
        *,
        automatic: tuple[int, int, str | None] | None = None,
        require_owned: bool = False,
        intent_id: str | None = None,
    ) -> dict[str, Any]:
        """Admit one explicit command and select a distinct progressing source."""
        request_id = uuid4().hex if request_id is None else request_id
        if not isinstance(request_id, str) or not REQUEST_ID.fullmatch(request_id):
            error_message = "invalid_request_id"
            raise self.Error(error_message)
        deadline = time.monotonic() + self._timeout
        # Only another admitted launch is busy. A bounded monitor/stop operation
        # may finish first; it must not randomly reject the next voice command.
        with self._cancel_lock:
            if automatic is not None and (
                automatic[0] != self._intent_seq
                or automatic[1] != self._manual_epoch
                or self._stop_requested
                or self._cancelled.is_set()
            ):
                error_message = "playback_changed"
                raise self.Error(error_message)
            if self._launch_admitted:
                error_message = "busy"
                raise self.Error(error_message)
            self._launch_admitted = True
            self._automatic_epoch = automatic[1] if automatic else None
            self._auto_idle_repeat = automatic[2] if automatic else None
            if automatic is None:
                self._session_recoveries = 0
            self._intent_seq += 1
            self._launch_sequence = self._intent_seq
            self._stopping_identity = self._confirmed_power_stop = None
            self._stop_requested = False
            self._power_fenced = False
            self._preparation_cancelled = False
            self._preparation_retired = False
            self._cancelled.clear()
        try:
            with self._lock:
                self._require_current_ownership(
                    deadline,
                    require_owned=require_owned,
                    preserve_ended=automatic is not None,
                )
                return self._start_request(
                    {
                        "request_id": request_id,
                        "intent_id": (intent_id or request_id)
                        if automatic is not None
                        else request_id,
                        "launch_started_at": utc(),
                    },
                    deadline,
                    new_cycle=automatic is None and not require_owned,
                )
        finally:
            with self._cancel_lock:
                self._launch_admitted = False
                self._automatic_epoch = None
                self._auto_idle_repeat = None
                self._required_file = None
                self._stopping_identity = None
            self._settle_power_shutdown()
            if self._active is not None:
                # A rejected replacement must not orphan the existing timer's
                # previous intent sequence while the same recording continues.
                self._schedule_watchdog(self._active)
            # A callback may arrive while launch owns the lock. Wake only after
            # admission closes so the real worker can settle the queued evidence.
            self._wake.set()
            self.start_monitor()

    def next(self, request_id: str | None = None) -> dict[str, Any]:
        """Replace only the fireplace that still owns the current native video."""
        return self.start(request_id, require_owned=True)

    def _start_request(
        self, request: dict[str, Any], deadline: float, *, new_cycle: bool
    ) -> dict[str, Any]:
        # Keep admitted errors inside correlated failure publication.
        try:
            if self._closing.is_set() or self._load_error:
                raise self.Error(self._load_error or "stopped")  # noqa: TRY301
            candidates = self._cycle_candidates(new_cycle=new_cycle)
            self._failed_request = False
            self._fallback_repeat = self._auto_idle_repeat
            self._launching, self._opening = True, False
            if not candidates:
                error_message = self._no_source_error()
                raise self.Error(error_message)  # noqa: TRY301
            starting = {**self._empty(), **request, "state": "starting"}
            self._publish(starting)
            self._pending = None
            self._store()
            return self._run_candidates(candidates, request, starting, deadline)
        except self.Error as error:
            self._failure(
                request,
                str(error),
                uncertain=str(error)
                in {
                    "open_unconfirmed",
                    "stop_unconfirmed",
                    "deadline",
                    "cancelled",
                    "playback_changed",
                },
            )
            raise
        except Exception as error:
            self._failure(request, "start_unconfirmed", uncertain=True)
            error_message = "start_unconfirmed"
            raise self.Error(error_message) from error
        finally:
            self._launching = self._opening = False

    def _recover_prepared(self) -> None:
        if self._pending is None or self._pending.get("phase") not in {
            "preparing",
            "prepared",
        }:
            return
        with self._cancel_lock:
            if not self._cancelled.is_set():
                previous_attempt = (
                    self._active.get("attempt_id") if self._active else None
                )
                self._write_generation(previous_attempt or str(uuid4()))
        self._pending = None
        self._store()

    def _observation_current(self, sequence: int) -> bool:
        return sequence == self._intent_seq and not self._launch_admitted

    def _observed_success(
        self, value: dict[str, Any], sequence: int
    ) -> dict[str, Any] | None:
        identity = self._matched
        if (
            not self._observation_current(sequence)
            or self._cancelled.is_set()
            or self._closing.is_set()
            or not value["owned"]
            or value["state"] != "playing"
            or not value["progressing"]
            or identity is None
            or not identity.get("attempt_id")
        ):
            return None
        if identity is not self._pending and (
            self._pending is not None or identity is not self._active
        ):
            return None
        if self._failed_request and self.status()["request_id"] != identity.get(
            "request_id"
        ):
            return None
        return identity

    def _recover_observed_success(
        self, proof: dict[str, Any], sequence: int
    ) -> dict[str, Any]:
        value = self._proof(proof)
        with self._cancel_lock:
            identity = self._observed_success(value, sequence)
            if identity is None:
                return proof
        if identity is self._active and not self._failed_request:
            generation = json.loads(self._generation.read_text())
            if generation.get("request_id") == identity["attempt_id"]:
                return proof
        previous = self._active, self._pending, self._last_source
        promoted, committed = identity is self._pending, False
        try:
            if promoted:
                self._promote()
            # Admission stays responsive while durable storage and native reads run.
            with self._cancel_lock:
                if not self._observation_current(sequence) or self._cancelled.is_set():
                    return proof
            latest = self._owner.observe()
            value = self._proof(latest)
            with self._cancel_lock:
                confirmed = self._observed_success(value, sequence)
                if (
                    confirmed is not None
                    and confirmed.get("attempt_id") == identity["attempt_id"]
                ):
                    self._write_generation(identity["attempt_id"])
                    self._failed_request = False
                    self._publish(value)
                    committed = True
            return latest
        finally:
            if promoted and not committed:
                self._active, self._pending, self._last_source = previous
                self._store()

    def _finish_observation(
        self, proof: dict[str, Any], sequence: int
    ) -> dict[str, Any]:
        if not self._settlement_still_current(proof):
            return self._unresolved_opening()
        proof = self._recover_observed_success(proof, sequence)
        value = self._proof(proof)
        if (
            not proof["owned"]
            and proof["state"] != "unknown"
            and (self._active is not None or self._pending is not None)
        ):
            if self._active is not None and proof.get("active") is False:
                self._ended_identity = (self._active, sequence, time.monotonic())
            self._active = self._pending = None
            self._store()
        with self._cancel_lock:
            if not self._observation_current(sequence):
                return self.status()
            if (self._failed_request or self._cancelled.is_set()) and value["owned"]:
                previous = self.status()
                previous.update(owned=True, progressing=False)
                return self._publish(previous)
            self._arm_deferred_start(value)
            return self._publish(value)

    def _cleanup_identity(self) -> dict[str, Any] | None:
        if self._pending is not None and self._pending.get("phase") == "opening":
            return self._pending
        return self._active if self._stop_requested else None

    def _fence_identity(self, identity: dict[str, Any]) -> None:
        with self._cancel_lock:
            current = json.loads(self._generation.read_text())
            if current.get("request_id") == identity.get("attempt_id"):
                self._write_generation(str(uuid4()))

    def _settle_unleased(self, proof: dict[str, Any]) -> bool:
        if self._release_superseded(proof):
            return True
        identity = self._cleanup_identity()
        if identity is None or proof["owned"]:
            return True
        self._fence_identity(identity)
        if proof.get("stopped") is True and self._matched is identity:
            return True
        if (
            identity is self._active
            and proof["state"] != "unknown"
            and not proof["file_matches"]
        ):
            return True
        return self._stop_unleased_candidate(identity)

    def _settlement_still_current(self, proof: dict[str, Any]) -> bool:
        return (
            self._cleanup_identity() is None
            or proof["owned"]
            or (proof["state"] != "unknown" and not proof["file_matches"])
        )

    def _unresolved_opening(self) -> dict[str, Any]:
        value = self.status()
        identity = self._pending or self._active or {}
        value.update(
            {
                key: identity.get(key)
                for key in (
                    "request_id",
                    "launch_started_at",
                    "source_id",
                    "source_kind",
                )
            }
        )
        value.update(
            state="unknown",
            owned=False,
            file_matches=False,
            progressing=False,
            observed_at=None,
            error="stop_unconfirmed",
        )
        return self._publish(value)

    def observe(self) -> dict[str, Any]:
        """Publish current ownership without blocking an admitted launch."""
        if (
            self._load_error
            or self._power_fenced
            or not self._lock.acquire(blocking=False)
        ):
            return self.status()
        started = time.monotonic()
        try:
            with self._cancel_lock:
                sequence = self._intent_seq
            self._retire_cancelled_preparation()
            self._recover_prepared()
            proof = (
                self._owner.stop()
                if self._stop_requested and self._owner.status()["owned"]
                else self._owner.observe()
            )
            if not self._settle_unleased(proof):
                value = self._unresolved_opening()
            else:
                if self._cleanup_identity() is not None and not proof["owned"]:
                    proof = self._owner.observe()
                value = self._finish_observation(proof, sequence)
            return self._complete_observation(value, started, sequence)
        # Contain every callback failure as bounded, non-secret evidence.
        except Exception:  # noqa: BLE001
            with self._cancel_lock:
                value = self.status()
                if not self._observation_current(sequence) or value.get("error"):
                    return value
                value.update(
                    state="unknown",
                    progressing=False,
                    error="observation_failed",
                    observed_at=None,
                )
                return self._publish(value)
        finally:
            self._lock.release()

    def _recovery_rpc(
        self, method: str, params: dict[str, Any], deadline: float
    ) -> Any:
        if self._closing.is_set():
            error_message = "stopped"
            raise self.Error(error_message)
        return self._rpc(method, params, deadline)

    def _stop_unleased_candidate(self, identity: dict[str, Any]) -> bool:
        if self._owner.status()["owned"]:
            return False
        deadline = time.monotonic() + 3
        players = self._recovery_rpc("Player.GetActivePlayers", {}, deadline)
        if (
            not isinstance(players, list)
            or len(players) != 1
            or not isinstance(players[0], dict)
            or players[0].get("playerid") != 1
            or players[0].get("type") != "video"
        ):
            return False
        item = self._recovery_rpc(
            "Player.GetItem", {"playerid": 1, "properties": ["file"]}, deadline
        )
        raw = item.get("item", {}).get("file")
        expected = {identity.get("file_hash"), identity.get("open_hash")}
        if not isinstance(raw, str) or file_hash(raw) not in expected:
            return False
        self._recovery_rpc("Player.Stop", {"playerid": 1}, deadline)
        remaining = self._recovery_rpc("Player.GetActivePlayers", {}, deadline)
        if not isinstance(remaining, list) or remaining:
            error_message = "stop_unconfirmed"
            raise self.Error(error_message)

        return True

    def fence_for_power(self) -> int:
        """Fence this intent before power-off without waiting for Kodi or launch."""
        with self._cancel_lock:
            self._intent_seq += 1
            self._cancelled.set()
            self._cancel_watchdog()
            self._stop_requested = self._power_fenced = True
            self._confirmed_power_stop = self._stopping_identity = None
            value = self.status()
            if self._active or self._pending or self._launch_admitted or value["owned"]:
                value.update(
                    state="unknown",
                    progressing=False,
                    observed_at=None,
                    error="stop_pending",
                )
                self._publish(value)
            # Storage failure leaves the in-memory fence engaged and cannot
            # justify native playback or abort the outer Kodi power-off.
            self._write_generation(str(uuid4()))
            return self._intent_seq

    def confirm_power_stopped(self, sequence: int | None) -> bool:
        """Accept only the native unit-stop result belonging to this power fence."""
        with self._cancel_lock:
            if (
                type(sequence) is not int
                or sequence != self._intent_seq
                or not self._power_fenced
            ):
                return False
            self._confirmed_power_stop = sequence
        # A source resolver may still be unwinding. Its finally performs the same
        # local settlement after releasing the launch lock, without native RPC.
        return self._settle_power_shutdown()

    def _settle_power_shutdown(self) -> bool:
        if self._confirmed_power_stop is None or not self._lock.acquire(blocking=False):
            return False
        try:
            with self._cancel_lock:
                if (
                    self._confirmed_power_stop != self._intent_seq
                    or not self._power_fenced
                ):
                    return False
                self._owner.release_after_shutdown()
                self._active = self._pending = self._matched = self._target = None
                self._ended_identity = self._delivery_ended = None
                self._store()
                self._failed_request = False
                self._publish(self._empty())
                self._confirmed_power_stop = None
                return True
        except Exception as error:  # noqa: BLE001 - diagnostics cannot block unit shutdown.
            _LOGGER.warning(
                "Fireplace shutdown settlement unavailable (%s)", type(error).__name__
            )
            return False
        finally:
            self._lock.release()

    def stop(self) -> dict[str, Any]:
        """Cancel preparation and clean up only the current owned attempt."""
        if self._load_error:
            raise self.Error(self._load_error)
        with self._cancel_lock:
            self._intent_seq += 1
            sequence = self._intent_seq
            self._stop_requested = True
            self._cancelled.set()
            self._write_generation(str(uuid4()))
            value = self.status()
            value.update(
                state="unknown",
                progressing=False,
                observed_at=None,
                error="stop_pending",
            )
            self._publish(value)
        with self._lock:
            with self._cancel_lock:
                if sequence != self._intent_seq:
                    return self.status()
            # Keep native cleanup errors inside the durable failure receipt path.
            try:
                proof = self._owner.stop()
                if not self._settle_unleased(proof):
                    error_message = "stop_unconfirmed"
                    raise self.Error(error_message)  # noqa: TRY301
                if self._cleanup_identity() is not None and not proof["owned"]:
                    proof = self._owner.observe()
                if not self._settlement_still_current(proof):
                    error_message = "stop_unconfirmed"
                    raise self.Error(error_message)  # noqa: TRY301
                self._failed_request = False
                if not proof["owned"]:
                    self._active = self._pending = None
                    self._store()
                self._progress = None
                return self._publish(self._proof(proof))
            except Exception as error:
                request = {
                    key: value.get(key) for key in ("request_id", "launch_started_at")
                }
                self._failure(
                    request, "stop_unconfirmed", uncertain=True, sequence=sequence
                )
                error_message = "stop_unconfirmed"
                raise self.Error(error_message) from error
