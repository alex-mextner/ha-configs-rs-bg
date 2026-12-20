# Copyright (c) 2026 Ultra. All rights reserved.
"""Durable, single-worker video downloads on the media HDD."""

from __future__ import annotations

import fcntl
import hashlib
import importlib.util
import json
import math
import os
import re
import secrets
import selectors
import shutil
import signal
import stat
import subprocess
import threading
import time
from contextlib import ExitStack, closing, contextmanager, suppress
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterator

_network_spec = importlib.util.spec_from_file_location(
    "ha_media_download_network",
    Path(__file__).with_name("ha_media_download_network.py"),
)
_network = importlib.util.module_from_spec(_network_spec)
_network_spec.loader.exec_module(_network)
validate_url = _network.validate_url
_metadata_spec = importlib.util.spec_from_file_location(
    "ha_media_download_metadata",
    Path(__file__).with_name("ha_media_download_metadata.py"),
)
_metadata = importlib.util.module_from_spec(_metadata_spec)
_metadata_spec.loader.exec_module(_metadata)

DEFAULT_LIMIT = 10 * 1024**3
RESERVE_BYTES = 4 * 1024**3
MAX_PREVIEWS = 30
MAX_JOBS = 100
ACTIVE = {"queued", "downloading", "merging"}
DISK_UUID = "83c5bd3c-2cfa-494e-b0a5-17d3c92d0925"
MAX_STATE_BYTES = 2 * 1024 * 1024
SOURCE_FIELDS = {
    "title",
    "url",
    "extractor",
    "video_id",
    "identity",
    "season",
    "episode",
    "series",
    "media_type",
}
INDEX_ATTEMPTS = 5
MAX_FILES = 1000
SAVE_INTERVAL = 2
MAX_URL = 8192
MAX_ACTIVE = 10
MAX_MARKER = 65536
PROCESS_FIELDS = 20
MAX_CHILD_FDS = 256
PUBLIC_JOB_FIELDS = {
    "id",
    "title",
    "state",
    "progress",
    "downloaded_bytes",
    "total_bytes",
    "speed",
    "eta",
    "error",
    "source_url",
    "created_at",
    "completed_at",
    "library_status",
    "library_error",
    "media_type",
}


class DownloadError(RuntimeError):
    """Safe error code returned by the authenticated bridge."""


def atomic_json(path: Path, value: dict) -> None:
    """Replace private queue state only after its complete bytes are synced."""
    temporary = path.with_name(path.name + "." + secrets.token_hex(6) + ".tmp")
    descriptor = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(descriptor, "w") as handle:
            json.dump(value, handle, ensure_ascii=False, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
    finally:
        if temporary.exists():
            temporary.unlink()


def _output_file_bytes(target: Path) -> int:
    """Count an owned output, tolerating a concurrently removed part."""
    if target.is_symlink():
        message = "video_output_invalid"
        raise DownloadError(message)
    try:
        return target.stat().st_size
    except FileNotFoundError:
        return 0


def directory_bytes(path: Path) -> int:
    """Count owned output without following symlinks."""
    total, count = 0, 0
    for root, directories, files in os.walk(path, followlinks=False):
        directories[:] = [
            name for name in directories if not (Path(root) / name).is_symlink()
        ]
        for name in files:
            count += 1
            if count > MAX_FILES:
                message = "video_output_invalid"
                raise DownloadError(message)
            total += _output_file_bytes(Path(root) / name)
    return total


def _decode_events(lines: list[bytes]) -> Iterator[dict]:
    """Decode complete protocol lines lazily, preserving event/error order."""
    for line in lines:
        if not line:
            continue
        event = json.loads(line)
        if not isinstance(event, dict):
            message = "video_output_invalid"
            raise DownloadError(message)
        yield event


class MediaDownloads:
    """Own only newly created download jobs; never control Kodi power."""

    # Paths and callbacks are explicit constructor-only trusted configuration.
    def __init__(  # noqa: PLR0913
        self,
        state_dir: Path,
        download_dir: Path,
        ingest: Any,
        python: Path | None = None,
        *,
        capacity_lock: Any = None,
        torrent_reservation: Any = None,
    ) -> None:
        """Restore compact job state without resuming downloads after a restart."""
        self.state_dir = Path(state_dir)
        self.download_dir = Path(download_dir)
        self.tools = (
            Path.home() / ".local/state/ha-torrent-media-20261114/tools/current"
        )
        self.python = python or self.tools / "venv/bin/python"
        self.worker = Path(__file__).with_name("ha_media_download_worker.py")
        self.ingest = ingest
        self.capacity_lock = capacity_lock or threading.RLock()
        self.torrent_reservation = torrent_reservation or (lambda: 0)
        self.lock = threading.RLock()
        self.preview_lock = threading.Lock()
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.thread = None
        self.process = None
        self.leases: dict[str, int] = {}
        self.reservation_snapshot: tuple = ()
        self.indexing: set[str] = set()
        self.previews: dict[str, dict] = {}
        self.jobs: dict[str, dict] = {}
        self.state_path = self.state_dir / "jobs.json"
        if self.state_path.exists():
            self.jobs = self._load_jobs()
            for job in self.jobs.values():
                if job.get("state") in ACTIVE:
                    job.update(state="error", error="download_interrupted")
        self.last_save = 0.0

    def _directories(self) -> None:
        """Require the actual WD500 UUID before creating any output or state."""
        mounted = Path("/mnt/wd500")
        block = Path("/dev/disk/by-uuid") / DISK_UUID
        try:
            device = block.stat()
            if not mounted.is_mount() or not stat.S_ISBLK(device.st_mode):
                message = "media_disk_unavailable"
                raise DownloadError(message)
            if mounted.stat().st_dev != device.st_rdev:
                message = "media_disk_mismatch"
                raise DownloadError(message)
            for target in (self.download_dir, self.state_dir, self.python.parent):
                parent = target
                while not parent.exists():
                    parent = parent.parent
                if parent.stat().st_dev != device.st_rdev:
                    message = "media_disk_mismatch"
                    raise DownloadError(message)
            if self.state_dir.is_symlink() or self.download_dir.is_symlink():
                message = "invalid_output_directory"
                raise DownloadError(message)
            if not self.python.is_file() or not self.worker.is_file():
                message = "video_dependency_missing"
                raise DownloadError(message)
            self.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            self.download_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        except OSError:
            message = "media_disk_unavailable"
            raise DownloadError(message) from None

    def _save(self, *, force: bool = True) -> None:
        """Publish an immutable reservation view and persist only bounded job data."""
        self.reservation_snapshot = tuple(
            (row["directory"], row["budget_bytes"])
            for row in self.jobs.values()
            if row["state"] in ACTIVE
        )
        now = time.monotonic()
        if force or now - self.last_save >= SAVE_INTERVAL:
            self._directories()
            value = {"version": 1, "jobs": self.jobs}
            if len(json.dumps(value).encode()) > MAX_STATE_BYTES:
                message = "video_state_unreadable"
                raise DownloadError(message)
            atomic_json(self.state_path, value)
            self.last_save = now

    def _environment(self, home: Path) -> dict[str, str]:
        """Give the worker only private paths and no proxy or credential variables."""
        return {
            "PATH": str(self.tools / "bin") + ":/usr/local/bin:/usr/bin:/bin",
            "HOME": str(home),
            "XDG_CONFIG_HOME": str(home / ".config"),
            "XDG_CACHE_HOME": str(home / ".cache"),
            "DENO_NO_UPDATE_CHECK": "1",
            "LANG": "C.UTF-8",
            "PYTHONUNBUFFERED": "1",
        }

    def _launch(
        self, payload: dict, directory: Path, lease: int | None = None
    ) -> subprocess.Popen:
        """Start an owned process group and retain its lease across bridge failure."""
        self._directories()
        stderr = directory / ("worker-" + secrets.token_hex(6) + ".stderr.log")
        descriptor = os.open(stderr, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        command = [str(self.python), "-B", str(self.worker)]
        if ionice := shutil.which("ionice"):
            command = [ionice, "-c", "3", *command]
        owner_path = directory / ("worker-" + secrets.token_hex(12) + ".lease")
        owner_fd = os.open(owner_path, os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
        fcntl.flock(owner_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        owner_stat = os.fstat(owner_fd)
        inherited = (owner_fd,) if lease is None else (owner_fd, lease)
        payload = {**payload, "lease_fds": list(inherited)}
        try:
            process = self._spawn(command, descriptor, directory, inherited)
        except (OSError, ValueError):
            os.close(owner_fd)
            raise
        process.ha_owner = {
            "path": str(owner_path),
            "device": owner_stat.st_dev,
            "inode": owner_stat.st_ino,
            "start": self._process_fields(Path("/proc") / str(process.pid))[19],
        }
        os.close(owner_fd)
        try:
            process.stdin.write(json.dumps(payload).encode())
            process.stdin.close()
        except (OSError, ValueError):
            self._terminate(process)
            process.stdin.close()
            process.stdout.close()
            raise
        return process

    def _spawn(
        self,
        command: list[str],
        descriptor: int,
        directory: Path,
        inherited: tuple[int, ...],
    ) -> subprocess.Popen:
        """Create the trusted worker while inheriting only its ownership leases."""
        with os.fdopen(descriptor, "wb") as log:
            return subprocess.Popen(  # noqa: S603 - fixed trusted worker and argv
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=log,
                cwd=directory,
                env=self._environment(directory),
                start_new_session=True,
                pass_fds=inherited,
            )

    @staticmethod
    def _process_fields(path: Path) -> list[str]:
        """Read a bounded process identity without exposing command arguments."""
        try:
            return (path / "stat").read_text()[:8192].rsplit(")", 1)[1].split()
        except (OSError, IndexError):
            return [""] * 20

    @classmethod
    def _same_group(cls, fields: list[str], process: subprocess.Popen) -> bool:
        """Ignore exited members and require the original session and group."""
        return (
            len(fields) >= PROCESS_FIELDS
            and fields[0] not in {"Z", "X"}
            and fields[2:4] == [str(process.pid), str(process.pid)]
        )

    @classmethod
    def _member_owned(
        cls, member: Path, fields: list[str], process: subprocess.Popen
    ) -> bool:
        """Check ownership only after the caller has pinned this process by pidfd."""
        owner = getattr(process, "ha_owner", {})
        if member.stat().st_uid != os.getuid():
            return False
        if member.name == str(process.pid) and fields[19] == owner.get("start"):
            return True
        for index, descriptor in enumerate((member / "fd").iterdir()):
            if index >= MAX_CHILD_FDS:
                break
            info = descriptor.stat()
            if info.st_dev == owner.get("device") and info.st_ino == owner.get("inode"):
                return True
        return False

    @classmethod
    @contextmanager
    def _owned_pidfds(cls, process: subprocess.Popen) -> Iterator[list[int]]:
        """Pin each candidate before rechecking identity; close every handle."""
        handles = []
        with ExitStack() as stack:
            for member in Path("/proc").iterdir():
                if not member.name.isdecimal() or not cls._same_group(
                    cls._process_fields(member), process
                ):
                    continue
                try:
                    descriptor = os.pidfd_open(int(member.name), 0)
                    stack.callback(os.close, descriptor)
                    fields = cls._process_fields(member)
                    if not cls._same_group(fields, process):
                        continue
                    owned = cls._member_owned(member, fields, process)
                except (FileNotFoundError, ProcessLookupError):
                    continue
                if not owned:
                    message = "video_previous_worker_active"
                    raise DownloadError(message)
                handles.append(descriptor)
            yield handles

    @staticmethod
    def _attempt_released(process: subprocess.Popen) -> bool:
        """Prove no missed newborn descendant still retains this exact lease."""
        owner = getattr(process, "ha_owner", {})
        path = owner.get("path")
        if not isinstance(path, str):
            return False
        try:
            descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        except OSError:
            return False
        try:
            current = os.fstat(descriptor)
            if (
                current.st_dev != owner.get("device")
                or current.st_ino != owner.get("inode")
                or current.st_uid != os.getuid()
                or not stat.S_ISREG(current.st_mode)
            ):
                return False
            try:
                fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return False
            return True
        finally:
            os.close(descriptor)

    @classmethod
    def _terminate(cls, process: subprocess.Popen) -> None:
        """Signal pinned owned processes; never signal a recycled numeric PGID."""
        for sent in (signal.SIGTERM, signal.SIGKILL):
            deadline = time.monotonic() + 3
            while True:
                with cls._owned_pidfds(process) as handles:
                    if not handles and cls._attempt_released(process):
                        process.wait(timeout=3)
                        return
                    for descriptor in handles:
                        # An exited pinned process is harmless: its numeric PID
                        # may already belong to someone else, so never retry by PID.
                        with suppress(ProcessLookupError):
                            signal.pidfd_send_signal(descriptor, sent)
                process.poll()
                if time.monotonic() >= deadline:
                    break
                time.sleep(0.05)
        message = "video_previous_worker_active"
        raise DownloadError(message)

    def _events(
        self,
        process: subprocess.Popen,
        timeout: float,
        directory: Path,
        budget: int = 0,
        cancelled: Any = None,
    ) -> Iterator[dict]:
        deadline = time.monotonic() + timeout
        buffer = b""
        selector = selectors.DefaultSelector()
        selector.register(process.stdout, selectors.EVENT_READ)
        try:
            while True:
                self._check_limits(directory, budget, deadline, cancelled)
                if budget:
                    self._retry_pending_index()
                ready = selector.select(0.5)
                if ready:
                    chunk = os.read(process.stdout.fileno(), 65536)
                    if not chunk:
                        break
                    buffer += chunk
                    if len(buffer) > 1024 * 1024:
                        message = "video_output_invalid"
                        raise DownloadError(message)
                    lines = buffer.split(b"\n")
                    buffer = lines.pop()
                    yield from _decode_events(lines)
                elif process.poll() is not None:
                    break
            process.wait(timeout=3)
        finally:
            selector.close()
            self._terminate(process)
            process.stdout.close()

    def prepare(self, payload: dict) -> dict:
        """Resolve a public link without starting a payload download."""
        self._directories()
        url, limit = self._preview_input(payload)
        if not self.preview_lock.acquire(blocking=False):
            message = "video_preview_busy"
            raise DownloadError(message)
        ident = secrets.token_urlsafe(24)
        directory = self.state_dir / ("preview-" + secrets.token_hex(12))
        worker_log = None
        try:
            directory.mkdir(mode=0o700)
            torrent = payload.get("kind") == "torrent"
            process = self._launch(
                {
                    "operation": "prepare_torrent" if torrent else "prepare",
                    "url": url,
                    "max_size_bytes": limit,
                },
                directory,
            )
            result = None
            with closing(self._events(process, 32, directory)) as events:
                for event in events:
                    if event.get("event") == "log":
                        worker_log = event.get("path")
                    elif event.get("event") == "error":
                        raise DownloadError(
                            str(event.get("error", "unsupported_video"))
                        )
                    elif event.get("event") == "result":
                        result = event
            if process.returncode != 0 or result is None:
                message = "unsupported_video"
                raise DownloadError(message)
            if torrent:
                return {
                    "ok": True,
                    **{
                        key: result[key]
                        for key in ("infohash", "title", "url", "metainfo")
                    },
                }
            return self._remember_preview(ident, url, limit, result)
        finally:
            try:
                self._cleanup_preview(directory, worker_log, "prepare-" + ident)
            finally:
                self.preview_lock.release()

    def _cleanup_preview(self, directory: Path, log_path: Any, name: str) -> bool:
        """Remove an owned preview only when no child retains its attempt lease."""
        if not directory.is_dir() or directory.is_symlink():
            return False
        with ExitStack() as stack:
            try:
                for lease in directory.glob("worker-*.lease"):
                    descriptor = os.open(lease, os.O_RDONLY | os.O_NOFOLLOW)
                    stack.callback(os.close, descriptor)
                    fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                return False
            self._archive_worker_log(log_path, name)
            shutil.rmtree(directory)
            return True

    def _archive_worker_log(self, value: Any, name: str) -> None:
        if not isinstance(value, str):
            return
        path = Path(value)
        if (
            path.parent != Path("/tmp")  # noqa: S108 - mandated private worker logs
            or not path.name.startswith("ha-media-video-")
            or path.is_symlink()
        ):
            return
        if (
            path.is_file()
            and path.stat().st_uid == os.getuid()
            and path.stat().st_size <= 1024 * 1024
        ):
            target = self.state_dir / "logs"
            target.mkdir(mode=0o700, exist_ok=True)
            shutil.copyfile(path, target / (name + ".log"))
            (target / (name + ".log")).chmod(0o600)
            path.unlink()

    @staticmethod
    def series_available(meta: dict) -> bool:
        """Require real series name and numeric episode metadata."""
        return (
            bool(meta.get("series"))
            and type(meta.get("season")) is int
            and type(meta.get("episode")) is int
            and meta["season"] >= 0
            and meta["episode"] > 0
        )

    def _previous_selection(self, key: str, media_type: str) -> dict | None:
        """Reuse admitted or verified completed attempts before capacity checks."""
        previous = self.jobs.get(key)
        if previous and previous["state"] in ACTIVE:
            return self._active_selection(previous, media_type)
        if previous and previous["state"] == "completed":
            return self._completed_selection(previous, media_type)
        if previous:
            if self._recover_completed(previous):
                return self._completed_selection(previous, media_type)
            self._cleanup_attempt(previous)
        return None

    def start(self, payload: dict) -> dict:
        """Admit a single immutable preview under the shared media capacity lock."""
        self._directories()
        # The controller takes this same lock around managed torrent admissions.
        # Its reservation callback reads an immutable view, never self.lock.
        with self.capacity_lock, self.lock:
            preview, chosen, media_type = self._preview_selection(payload)
            key = hashlib.sha256(
                (preview["metadata"]["identity"] + ":" + chosen["format_id"]).encode()
            ).hexdigest()[:32]
            previous = self._previous_selection(key, media_type)
            if previous is not None:
                return previous
            size = chosen.get("filesize") or 0
            default_limit = preview.get("default_limit", DEFAULT_LIMIT)
            limit = (
                min(default_limit, math.ceil(size * 1.05))
                if size and not chosen.get("estimated")
                else default_limit
            )
            if size > default_limit and payload.get("allow_other") is True:
                limit = math.ceil(size * 1.05)
            budget = 2 * limit + 64 * 1024**2
            active = [row for row in self.jobs.values() if row["state"] in ACTIVE]
            if len(active) >= MAX_ACTIVE:
                message = "video_queue_full"
                raise DownloadError(message)
            try:
                torrents = self.torrent_reservation()
            except (OSError, RuntimeError, ValueError, KeyError):
                message = "video_capacity_unavailable"
                raise DownloadError(message) from None
            reserved = self.reserved_for(self.download_dir)
            if (
                shutil.disk_usage(self.download_dir).free
                < reserved + torrents + budget + RESERVE_BYTES
            ):
                message = "disk_space_low"
                raise DownloadError(message)
            lease = self._lease(key)
            try:
                root = self.download_dir / key
                if root.is_symlink():
                    message = "invalid_output_directory"
                    raise DownloadError(message)
                root.mkdir(mode=0o700, exist_ok=True)
                directory = root / secrets.token_hex(12)
                directory.mkdir(mode=0o700)
                job = {
                    "id": key,
                    "title": preview["metadata"]["title"],
                    "source_url": preview["metadata"]["url"],
                    "source": {**preview["metadata"], "media_type": media_type},
                    "url": preview["url"],
                    "format": chosen,
                    "media_type": media_type,
                    "state": "queued",
                    "created_at": time.time(),
                    "progress": 0,
                    "downloaded_bytes": 0,
                    "total_bytes": size or None,
                    "error": "",
                    "limit_bytes": limit,
                    "budget_bytes": budget,
                    "directory": str(directory),
                }
                self.jobs[key] = job
                self.leases[key] = lease
                self._prune()
                self._save()
                self._ensure_thread()
            except (OSError, RuntimeError, ValueError):
                self.leases.pop(key, None)
                os.close(lease)
                raise
            self.wake.set()
            return {"ok": True, "job": self.public(job)}

    def _prune(self) -> None:
        while len(self.jobs) > MAX_JOBS:
            oldest = next(
                (key for key, job in self.jobs.items() if job["state"] not in ACTIVE),
                None,
            )
            if oldest is None:
                return
            # State pruning never removes a downloaded video or its NFO/metadata.
            self.jobs.pop(oldest)

    @staticmethod
    def public(job: dict) -> dict:
        """Expose progress without internal URLs, format plans or private paths."""
        return {key: value for key, value in job.items() if key in PUBLIC_JOB_FIELDS}

    def listing(self, _payload: dict | None = None) -> dict:
        """Report public progress and wake only unfinished library registration."""
        with self.lock:
            if any(
                row.get("library_status") == "pending" for row in self.jobs.values()
            ):
                self._ensure_thread()
                self.wake.set()
            rows = sorted(
                self.jobs.values(),
                key=lambda row: row.get("created_at", 0),
                reverse=True,
            )
            return {"ok": True, "jobs": [self.public(row) for row in rows[:50]]}

    def cancel(self, payload: dict) -> dict:
        """Cancel a known job without deleting its files or unrelated processes."""
        with self.lock:
            job = self.jobs.get(str(payload.get("job_id")))
            if job is None:
                message = "video_job_not_found"
                raise DownloadError(message)
            if job["state"] in ACTIVE:
                job["state"] = "cancelled"
                job["error"] = ""
                if lease := self.leases.pop(job["id"], None):
                    os.close(lease)
                self._save()
            return {"ok": True, "job": self.public(job)}

    def _next_work(self) -> tuple[dict | None, dict | None]:
        """Select queued payload and due indexing work under the state lock."""
        with self.lock:
            job = next(
                (row for row in self.jobs.values() if row["state"] == "queued"),
                None,
            )
            pending = next(
                (
                    row
                    for row in self.jobs.values()
                    if row.get("library_status") == "pending"
                    and row.get("library_next_retry", 0) <= time.time()
                ),
                None,
            )
            if job:
                job.update(state="downloading")
                self._save()
            return job, pending

    def _run(self) -> None:
        """Run one download at a time, with bounded indexing retries between jobs."""
        while not self.stop.is_set():
            job, pending = self._next_work()
            if job is not None:
                self._download(job)
            elif pending is not None:
                self._index(pending)
            else:
                self.wake.wait(5)
                self.wake.clear()

    def _download_failed(self, job: dict, error: Exception) -> None:
        """Record a sanitized failure while retaining an explicit cancellation."""
        with self.lock:
            if job["state"] != "cancelled":
                job.update(
                    state="error",
                    error="download_interrupted"
                    if self.stop.is_set()
                    else str(error)
                    if isinstance(error, DownloadError)
                    else "video_download_failed",
                )
            self._save()

    def _download(self, job: dict) -> None:
        """Drain the owned worker with explicit cleanup on every consumer error."""
        directory = Path(job["directory"])
        log_path, completed = None, None
        with self.lock:
            if job["state"] == "cancelled":
                return
            lease = self.leases.pop(job["id"], None)
        try:
            if lease is None:
                self._missing_lease()
            payload = {
                "operation": "download",
                "url": job["url"],
                "directory": str(directory),
                "format": job["format"],
                "identity": job["source"]["identity"],
                "limit_bytes": job["limit_bytes"],
                "media_type": job["media_type"],
            }
            process = self._launch(payload, directory, lease)
            if lease is not None:
                os.close(lease)
                lease = None
            self.process = process
            with closing(
                self._events(
                    process,
                    6 * 3600,
                    directory,
                    job["budget_bytes"],
                    lambda: job["state"] == "cancelled",
                )
            ) as events:
                for event in events:
                    with self.lock:
                        if job["state"] == "cancelled":
                            continue
                        kind = event.get("event")
                        if kind == "log":
                            log_path = event.get("path")
                        elif result := self._download_event(job, event):
                            completed = result
            self._verify_receipt(process, completed)
            self._complete(job, completed)
        except (DownloadError, OSError, ValueError, KeyError) as error:
            self._download_failed(job, error)
        finally:
            self.process = None
            self._finish_attempt(job, lease, log_path)

    def _complete(
        self, job: dict, result: dict, *, allow_cancelled: bool = False
    ) -> None:
        """Record a verified completion before attempting the independent Kodi step."""
        self._directories()
        path = Path(result["path"])
        if (
            path.is_symlink()
            or path.resolve().parent != Path(job["directory"]).resolve()
        ):
            message = "video_output_invalid"
            raise DownloadError(message)
        if not path.is_file() or not 0 < path.stat().st_size <= job["limit_bytes"]:
            message = "video_limit_exceeded"
            raise DownloadError(message)
        with self.lock:
            if job["state"] == "cancelled" and not allow_cancelled:
                return
            job.update(
                state="completed",
                progress=100,
                downloaded_bytes=path.stat().st_size,
                total_bytes=path.stat().st_size,
                completed_at=time.time(),
                error="",
                source={
                    key: value
                    for key, value in result["metadata"].items()
                    if key in SOURCE_FIELDS
                },
                library_status="pending",
                library_attempts=0,
                library_error="",
                library_next_retry=0,
                completed_path=str(path),
            )
            self._save()
        self._index(job)

    def close(self) -> None:
        """Stop only owned worker groups and release unstarted job leases."""
        self.stop.set()
        self.wake.set()
        process = self.process
        if process is not None:
            self._terminate(process)
        if self.thread is not None:
            self.thread.join(timeout=5)
        with self.lock:
            for lease in self.leases.values():
                os.close(lease)
            self.leases.clear()
            if self.state_dir.exists():
                self._save()

    def _load_jobs(self) -> dict:
        """Reject corrupt state before it can choose a process or filesystem path."""
        if (
            self.state_path.is_symlink()
            or self.state_path.stat().st_size > MAX_STATE_BYTES
        ):
            message = "video_state_unreadable"
            raise DownloadError(message)
        try:
            data = json.loads(self.state_path.read_text())
            jobs = data["jobs"]
            if (
                data["version"] != 1
                or not isinstance(jobs, dict)
                or len(jobs) > MAX_JOBS
            ):
                message = "video_state_unreadable"
                raise DownloadError(message)
            for key, row in jobs.items():
                if (
                    not re.fullmatch(r"[0-9a-f]{32}", key)
                    or not isinstance(row, dict)
                    or row.get("id") != key
                    or row.get("state")
                    not in ACTIVE | {"completed", "error", "cancelled"}
                    or not isinstance(row.get("source"), dict)
                    or not isinstance(row.get("format"), dict)
                    or not re.fullmatch(
                        r"[0-9a-f]{64}", row["source"].get("identity", "")
                    )
                    or not 0 < row.get("limit_bytes", 0) <= row.get("budget_bytes", 0)
                    or not Path(row["directory"])
                    .resolve()
                    .is_relative_to(self.download_dir.resolve() / key)
                    or len(row.get("url", "")) > MAX_URL
                ):
                    message = "video_state_unreadable"
                    raise DownloadError(message)
        except (ValueError, TypeError, KeyError, OSError):
            message = "video_state_unreadable"
            raise DownloadError(message) from None
        else:
            return jobs

    def _lease(self, key: str) -> int:
        """Keep one writer for this identity even if an old bridge has crashed."""
        directory = self.state_dir / "leases"
        directory.mkdir(mode=0o700, exist_ok=True)
        descriptor = os.open(
            directory / (key + ".lock"), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600
        )
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (BlockingIOError, OSError):
            os.close(descriptor)
            message = "video_previous_worker_active"
            raise DownloadError(message) from None
        return descriptor

    def reserved_for(self, directory: str | Path) -> int:
        """Read the immutable reservation view without taking the download lock."""
        snapshot = self.reservation_snapshot
        if not snapshot:
            return 0
        parent = Path(directory)
        while not parent.exists():
            parent = parent.parent
        download_parent = self.download_dir
        while not download_parent.exists():
            download_parent = download_parent.parent
        if parent.stat().st_dev != download_parent.stat().st_dev:
            return 0
        return sum(
            max(0, budget - directory_bytes(Path(path))) for path, budget in snapshot
        )

    def _ensure_thread(self) -> None:
        """Wake one existing worker or create the single queue consumer."""
        if self.thread is None or not self.thread.is_alive():
            self.thread = threading.Thread(
                target=self._run, name="media-video-downloads", daemon=True
            )
            self.thread.start()

    def _index(self, job: dict) -> None:
        """Retry only registration; never repeat a completed payload download."""
        with self.lock:
            if job["id"] in self.indexing:
                return
            self.indexing.add(job["id"])
            source = dict(job["source"])
        try:
            self._directories()
            path = Path(job["completed_path"])
            valid = (
                not path.is_symlink()
                and path.resolve().parent == Path(job["directory"]).resolve()
                and path.is_file()
            )
            if valid:
                self.ingest(path, source)
            success = valid
        except Exception:  # noqa: BLE001 - isolate backend errors without private details
            # This boundary must preserve an already completed file regardless
            # of the catalogue backend's exception class.
            success = False
        with self.lock:
            self.indexing.discard(job["id"])
            if job["source"] != source:
                self.wake.set()
                return
            attempts = job.get("library_attempts", 0) + 1
            job.update(
                library_status="indexed"
                if success
                else "error"
                if attempts >= INDEX_ATTEMPTS
                else "pending",
                library_attempts=attempts,
                library_error="" if success else "video_library_failed",
                library_next_retry=time.time() + min(120, 5 * 3**attempts),
            )
            self._save()

    def _completed_selection(self, job: dict, media_type: str) -> dict:
        """Reclassify the same completed asset and preserve its stable watched key."""
        path = Path(job["completed_path"])
        if (
            not path.is_file()
            or path.is_symlink()
            or path.resolve().parent != Path(job["directory"]).resolve()
        ):
            message = "video_output_invalid"
            raise DownloadError(message)
        changed = media_type != job.get("media_type")
        if changed:
            source = {**job["source"], "media_type": media_type}
            _metadata.write_metadata(path, source, job["format"])
            job.update(
                media_type=media_type,
                source=source,
                library_status="pending",
                library_attempts=0,
                library_error="",
                library_next_retry=0,
            )
            self._save()
        if job.get("library_status") != "indexed":
            self._index(job)
            self._ensure_thread()
        return {
            "ok": True,
            "duplicate": True,
            "reclassified": changed,
            "job": self.public(job),
        }

    def _cleanup_attempt(self, job: dict) -> None:
        """Remove only unfinished video payload from this owned, stopped attempt."""
        directory = Path(job["directory"])
        root = self.download_dir / job["id"]
        if directory.is_symlink() or directory.resolve().parent != root.resolve():
            message = "invalid_output_directory"
            raise DownloadError(message)
        if not directory.is_dir():
            return
        lease = self._lease(job["id"])
        try:
            # A worker writes this marker only after its ffprobe verification.
            # Retain a completed file even if cancellation raced with its receipt.
            if (directory / "video.info.json").exists():
                return
            for path in directory.iterdir():
                if (
                    path.name.startswith("video.")
                    and path.is_file()
                    and not path.is_symlink()
                    and path.suffix not in {".nfo", ".json", ".torrent"}
                ):
                    path.unlink()
        finally:
            os.close(lease)

    def _recover_completed(self, job: dict) -> bool:
        """Adopt a verified completed attempt after a lost bridge completion receipt."""
        directory = Path(job["directory"])
        marker = directory / "video.info.json"
        lease = self._lease(job["id"])
        try:
            if (
                marker.is_symlink()
                or not marker.is_file()
                or marker.stat().st_size > MAX_MARKER
            ):
                return False
            metadata = json.loads(marker.read_text())
            if (
                metadata.get("identity") != job["source"]["identity"]
                or metadata.get("format") != job["format"]["format_id"]
            ):
                return False
            paths = [
                path
                for path in directory.glob("video.*")
                if path.suffix in {".mp4", ".mkv", ".webm", ".mov", ".m4v"}
            ]
            if (
                len(paths) != 1
                or paths[0].is_symlink()
                or paths[0].stat().st_size != metadata.get("size_bytes")
            ):
                return False
            self._complete(
                job, {"path": str(paths[0]), "metadata": metadata}, allow_cancelled=True
            )
        except (ValueError, OSError, KeyError):
            return False
        else:
            return True
        finally:
            os.close(lease)

    def _remember_preview(self, ident: str, url: str, limit: int, result: dict) -> dict:
        """Retain private format plans and return the bounded public preview."""
        with self.lock:
            now = time.monotonic()
            self.previews = {
                key: row for key, row in self.previews.items() if row["expires"] > now
            }
            while len(self.previews) >= MAX_PREVIEWS:
                self.previews.pop(next(iter(self.previews)))
            self.previews[ident] = {
                "url": url,
                "metadata": {
                    key: value for key, value in result.items() if key in SOURCE_FIELDS
                },
                "expires": now + 900,
                "default_limit": limit,
                "formats": {row["format_id"]: row for row in result["formats"]},
            }
        return {
            "ok": True,
            "request_id": ident,
            "title": result["title"],
            "url": result["url"],
            "formats": [
                {key: value for key, value in row.items() if key != "plan"}
                for row in result["formats"]
            ],
            "message": "Выберите качество и нажмите «Скачать».",
            "media_type": "series" if self.series_available(result) else "video",
            "series_available": self.series_available(result),
        }

    def _preview_selection(self, payload: dict) -> tuple[dict, dict, str]:
        """Validate immutable preview, exact quality and explicit media category."""
        preview = self.previews.get(str(payload.get("request_id")), {})
        if preview.get("expires", 0) <= time.monotonic():
            message = "preview_expired"
            raise DownloadError(message)
        chosen = preview["formats"].get(str(payload.get("format_id")))
        if not chosen:
            message = "format_unavailable"
            raise DownloadError(message)
        if not chosen.get("preferred") and payload.get("allow_other") is not True:
            message = "format_requires_other"
            raise DownloadError(message)
        media_type = payload.get("media_type", "video")
        if media_type not in {"video", "movies", "series"}:
            message = "invalid_input"
            raise DownloadError(message)
        if media_type == "series" and not self.series_available(preview["metadata"]):
            message = "series_without_episode"
            raise DownloadError(message)
        return preview, chosen, media_type

    def _download_event(self, job: dict, event: dict) -> dict | None:
        """Apply one validated worker event under the existing job state lock."""
        kind = event.get("event")
        if kind == "error":
            raise DownloadError(str(event.get("error", "unsupported_video")))
        if kind == "progress":
            for key in ("downloaded_bytes", "speed", "eta"):
                job[key] = event.get(key)
            total = job.get("total_bytes") or job["limit_bytes"]
            job["progress"] = min(
                99,
                (job.get("downloaded_bytes") or 0) / max(1, total) * 100,
            )
            self._save(force=False)
        elif kind == "merging":
            job["state"] = "merging"
            self._save()
        elif kind == "completed":
            return event
        return None

    def _check_limits(
        self, directory: Path, budget: int, deadline: float, cancelled: Any
    ) -> None:
        """Bound child wall time, aggregate disk use and actual free space."""
        if self.stop.is_set() or (cancelled and cancelled()):
            message = "cancelled"
            raise DownloadError(message)
        if time.monotonic() >= deadline:
            message = "video_timeout"
            raise DownloadError(message)
        if budget and directory_bytes(directory) > budget:
            message = "video_limit_exceeded"
            raise DownloadError(message)
        if budget and shutil.disk_usage(self.download_dir).free < RESERVE_BYTES:
            message = "disk_space_low"
            raise DownloadError(message)

    @staticmethod
    def _missing_lease() -> None:
        """Fail closed before a worker can run without its inherited writer lease."""
        message = "video_previous_worker_active"
        raise DownloadError(message)

    @staticmethod
    def _preview_input(payload: dict) -> tuple[str, int]:
        """Validate a prepared URL and its default byte ceiling before any I/O."""
        url = str(payload.get("url") or "")
        if len(url) > MAX_URL:
            message = "invalid_input"
            raise DownloadError(message)
        try:
            validate_url(url)
            limit = int(payload.get("max_size_bytes", DEFAULT_LIMIT))
        except (ValueError, TypeError):
            message = "unsupported_url"
            raise DownloadError(message) from None
        if not 0 < limit <= DEFAULT_LIMIT:
            message = "invalid_input"
            raise DownloadError(message)
        return url, limit

    @staticmethod
    def _verify_receipt(process: subprocess.Popen, completed: dict | None) -> None:
        """Require an exited successful worker and its verified-file receipt."""
        if process.returncode != 0 or completed is None:
            message = "video_download_failed"
            raise DownloadError(message)

    def _finish_attempt(self, job: dict, lease: int | None, log_path: Any) -> None:
        """Release owned resources before removing any unfinished payload."""
        if lease is not None:
            os.close(lease)
        try:
            self._archive_worker_log(log_path, job["id"])
        finally:
            if job["state"] in {"error", "cancelled"}:
                self._cleanup_attempt(job)

    def _retry_pending_index(self) -> None:
        """Give due catalogue retries a bounded slot during a long download."""
        with self.lock:
            pending = next(
                (
                    row
                    for row in self.jobs.values()
                    if row.get("library_status") == "pending"
                    and row.get("library_next_retry", 0) <= time.time()
                    and row["id"] not in self.indexing
                ),
                None,
            )
        if pending is not None:
            self._index(pending)

    def _active_selection(self, previous: dict, media_type: str) -> dict:
        """Update a queued category or explain when its payload has already started."""
        if previous.get("media_type") != media_type:
            if previous["state"] != "queued":
                message = "video_category_busy"
                raise DownloadError(message)
            previous["media_type"] = media_type
            previous["source"]["media_type"] = media_type
            self._save()
        return {"ok": True, "duplicate": True, "job": self.public(previous)}
