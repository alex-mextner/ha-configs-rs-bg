# Copyright (c) 2026 alex-mextner
"""Explicit media admission and durable recording preferences/history."""

from __future__ import annotations

import json
import math
import os
import re
import stat
import time
from datetime import date, datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID, uuid4

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

REPLAY_INTERVAL = 3600.0
CONTENT_ID = re.compile(r"[A-Za-z0-9_.:-]{1,128}\Z")
PREFERENCES = {"normal", "favorite", "exclude"}
MAX_SHOWS = 1_000_000_000


def _recurrence_allowed(value: Any) -> bool:
    return value == "none" or (
        type(value) in {int, float}
        and math.isfinite(value)
        and value >= REPLAY_INTERVAL
    )


def user_selected(source: dict[str, Any]) -> bool:
    """Recognize an explicit catalog choice independently of media verification."""
    selection = source.get("selection")
    if not isinstance(selection, dict) or selection.get("basis") != "user_selected":
        return False
    evidence = selection.get("evidence")
    if (
        not isinstance(evidence, list)
        or not evidence
        or any(not isinstance(item, str) or not item.strip() for item in evidence)
    ):
        return False
    try:
        date.fromisoformat(selection["requested_on"])
    except (KeyError, TypeError, ValueError):
        return False
    return True


def admitted(source: dict[str, Any]) -> bool:
    """Admit explicit owner choices or independently verified recordings."""
    proof = source.get("verification")
    if not isinstance(proof, dict) or source.get("selectable", True) is not True:
        return False
    duration = source.get("duration_seconds")
    if (
        not isinstance(source.get("content_id"), str)
        or not CONTENT_ID.fullmatch(source["content_id"])
        or type(duration) not in {int, float}
        or not math.isfinite(duration)
        or duration <= 0
    ):
        return False
    # A choice is not a quality claim. Preserve all previous rejected/unknown
    # findings and never let metadata discovery invent this separate decision.
    return user_selected(source) or _verified(proof)


def _verified(proof: dict[str, Any]) -> bool:
    """Require reviewed provenance and both independent recurrence assessments."""
    if (
        proof.get("status") != "approved"
        or proof.get("real_recording") is not True
        or proof.get("room_visible") is not True
    ):
        return False
    for key in ("video_loop_seconds", "audio_loop_seconds"):
        value = proof.get(key)
        if not _recurrence_allowed(value):
            return False
    evidence = proof.get("evidence")
    if (
        not isinstance(evidence, list)
        or not evidence
        or any(not isinstance(item, str) or not item.strip() for item in evidence)
    ):
        return False
    try:
        stamp = datetime.fromisoformat(proof["reviewed_at"])
    except (KeyError, TypeError, ValueError):
        return False
    return stamp.tzinfo is not None


def assessment(source: dict[str, Any]) -> str:
    """Expose a bounded media assessment independently of owner admission."""
    proof = source.get("verification")
    if not isinstance(proof, dict):
        return "unknown"
    if _verified(proof):
        return "approved"
    status = proof.get("status")
    return status if status in ("candidate", "rejected") else "unknown"


class SourcePolicy:
    """Persist cooldown and preferences by footage, independent of upload IDs."""

    def __init__(
        self,
        path: Path,
        writer: Callable[[Path, dict[str, Any]], None],
        clock: Callable[[], float] = time.time,
    ) -> None:
        """Load private durable policy state without resetting unreadable history."""
        self.path, self.writer, self.clock = path, writer, clock
        self.history: dict[str, float] = {}
        self._reservations: dict[str, str] = {}
        self.preferences: dict[str, str] = {}
        self.shows: dict[str, int] = {}
        self.last_counted_attempt: dict[str, str] = {}
        self.cycle: list[str] = []
        if not path.exists():
            return
        value = json.loads(path.read_text())
        if not isinstance(value, dict) or value.get("version") != 1:
            error_message = "invalid_policy"
            raise ValueError(error_message)
        history, preferences = value.get("history"), value.get("preferences")
        if not isinstance(history, dict) or not isinstance(preferences, dict):
            error_message = "invalid_policy"
            raise TypeError(error_message)
        for key, stamp in history.items():
            if (
                not CONTENT_ID.fullmatch(key)
                or type(stamp) not in {int, float}
                or not math.isfinite(stamp)
                or stamp < 0
            ):
                error_message = "invalid_history"
                raise ValueError(error_message)
        if any(
            not CONTENT_ID.fullmatch(key) or mode not in PREFERENCES
            for key, mode in preferences.items()
        ):
            error_message = "invalid_preferences"
            raise ValueError(error_message)
        self.history, self.preferences = history, preferences
        self._load_rotation(value)

    @staticmethod
    def _valid_attempt(value: Any) -> bool:
        try:
            return isinstance(value, str) and str(UUID(value)) == value
        except ValueError:
            return False

    @staticmethod
    def _valid_cycle(value: Any) -> bool:
        return (
            isinstance(value, list)
            and all(
                isinstance(item, str) and CONTENT_ID.fullmatch(item) for item in value
            )
            and len(value) == len(set(value))
        )

    def _load_rotation(self, value: dict[str, Any]) -> None:
        shows = value.get("shows", {})
        attempts = value.get("last_counted_attempt", {})
        cycle = value.get("cycle", [])
        if (
            not isinstance(shows, dict)
            or any(
                not CONTENT_ID.fullmatch(content)
                or type(count) is not int
                or not 0 <= count <= MAX_SHOWS
                for content, count in shows.items()
            )
            or not isinstance(attempts, dict)
            or any(
                not CONTENT_ID.fullmatch(content) or not self._valid_attempt(attempt)
                for content, attempt in attempts.items()
            )
            or not self._valid_cycle(cycle)
        ):
            error_message = "invalid_rotation_policy"
            raise ValueError(error_message)
        self.shows, self.last_counted_attempt, self.cycle = shows, attempts, cycle

    def save(self) -> None:
        """Atomically retain both preferences and recording cooldowns."""
        self.writer(
            self.path,
            {
                "version": 1,
                "history": self.history,
                "preferences": self.preferences,
                "shows": self.shows,
                "last_counted_attempt": self.last_counted_attempt,
                "cycle": self.cycle,
            },
        )

    def eligible(self, source: dict[str, Any], *, cooldown: bool = True) -> bool:
        """Apply exclusion and, for automation, the recording cooldown."""
        content = source["content_id"]
        stamp = self.history.get(content)
        return self.preferences.get(content) != "exclude" and (
            not cooldown or stamp is None or self.clock() - stamp >= REPLAY_INTERVAL
        )

    def replace_cycle(self, contents: list[str]) -> None:
        """Persist one permutation before preparing any of its recordings."""
        if not self._valid_cycle(contents):
            error_message = "invalid_rotation_cycle"
            raise ValueError(error_message)
        previous = self.cycle
        self.cycle = list(contents)
        try:
            self.save()
        except Exception:
            self.cycle = previous
            raise

    def consume(self, content: str) -> None:
        """Advance past an unavailable recording without inventing a show."""
        if content in self.cycle:
            self.replace_cycle([item for item in self.cycle if item != content])

    def record_started(self, content: str, attempt: str) -> bool:
        """Count one native-confirmed generation with atomic crash deduplication."""
        if not CONTENT_ID.fullmatch(content) or not self._valid_attempt(attempt):
            error_message = "invalid_native_count"
            raise ValueError(error_message)
        if self.last_counted_attempt.get(content) == attempt:
            return False
        previous_count = self.shows.get(content)
        previous_attempt = self.last_counted_attempt.get(content)
        self.shows[content] = min(MAX_SHOWS, (previous_count or 0) + 1)
        self.last_counted_attempt[content] = attempt
        try:
            self.save()
        except Exception:
            for target, previous in (
                (self.shows, previous_count),
                (self.last_counted_attempt, previous_attempt),
            ):
                if previous is None:
                    target.pop(content, None)
                else:
                    target[content] = previous
            raise
        return True

    def remember(
        self, content: str, *, consume: bool = False
    ) -> tuple[float | None, str, list[str] | None]:
        """Reserve footage durably; retain a token for proven no-dispatch rollback."""
        previous = self.history.get(content)
        token = uuid4().hex
        self.history[content] = self.clock()
        previous_cycle = list(self.cycle) if consume else None
        if consume:
            self.cycle = [item for item in self.cycle if item != content]
        self._reservations[content] = token
        try:
            self.save()
        except Exception:
            self._restore_history(content, previous)
            if previous_cycle is not None:
                self.cycle = previous_cycle
            self._reservations.pop(content, None)
            raise
        return previous, token, previous_cycle

    def _restore_history(self, content: str, previous: float | None) -> None:
        if previous is None:
            self.history.pop(content, None)
        else:
            self.history[content] = previous

    def release(
        self, content: str, reservation: tuple[float | None, str, list[str] | None]
    ) -> None:
        """Undo only this reservation when native Open definitely never ran."""
        previous, token, previous_cycle = reservation
        if self._reservations.get(content) != token:
            return
        reserved, reserved_cycle = self.history.get(content), self.cycle
        self._restore_history(content, previous)
        if previous_cycle is not None:
            self.cycle = previous_cycle
        try:
            self.save()
        except Exception:
            self._restore_history(content, reserved)
            self.cycle = reserved_cycle
            raise
        self._reservations.pop(content, None)

    def preference(self, content: str, value: str) -> None:
        """Persist the requested explicit preference."""
        if value not in PREFERENCES:
            error_message = "invalid_preference"
            raise ValueError(error_message)
        self.preferences[content] = value
        self.save()


LOCAL_CACHE_BYTES = 65536
LOCAL_CACHE_MODE = 0o600
LOCAL_CACHE_ENTRIES = 64
LOCAL_STAMP_FIELDS = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_ctime_ns")


def local_stamp(info: os.stat_result) -> dict[str, int]:
    """Bind verified bytes to the filesystem's full change identity."""
    return {name: getattr(info, name) for name in LOCAL_STAMP_FIELDS}


def local_identity_matches(path: Path, expected: dict[str, int]) -> bool:
    """Reject replacements, symlinks and any changes since the digest read."""
    try:
        info = path.lstat()
        return stat.S_ISREG(info.st_mode) and local_stamp(info) == expected
    except OSError:
        return False


class LocalAssetCache:
    """Reuse exact byte verification only from a bounded private local receipt."""

    def __init__(
        self, path: Path, writer: Callable[[Path, dict[str, Any]], None]
    ) -> None:
        """Use the controller's established durable private JSON writer."""
        self.path, self.writer = path, writer

    def _private_parent(self) -> bool:
        try:
            info = self.path.parent.lstat()
        except OSError:
            return False
        return (
            stat.S_ISDIR(info.st_mode)
            and info.st_uid == os.geteuid()
            and info.st_mode & 0o022 == 0
        )

    @staticmethod
    def _private_file(info: os.stat_result) -> bool:
        return (
            stat.S_ISREG(info.st_mode)
            and stat.S_IMODE(info.st_mode) == LOCAL_CACHE_MODE
            and info.st_uid == os.geteuid()
            and info.st_nlink == 1
            and info.st_size <= LOCAL_CACHE_BYTES
        )

    def _read(self) -> dict[str, Any]:
        if not self._private_parent():
            return {}
        try:
            descriptor = os.open(self.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(descriptor, "rb") as stream:
                if not self._private_file(os.fstat(stream.fileno())):
                    return {}
                raw = stream.read(LOCAL_CACHE_BYTES + 1)
            if len(raw) > LOCAL_CACHE_BYTES:
                return {}
            value = json.loads(raw)
        except (OSError, ValueError):
            return {}
        entries = (
            value.get("entries")
            if isinstance(value, dict) and value.get("version") == 1
            else None
        )
        return (
            entries
            if isinstance(entries, dict) and len(entries) <= LOCAL_CACHE_ENTRIES
            else {}
        )

    def verified(self, path: Path, digest: str, stamp: dict[str, int]) -> bool:
        """Accept only a complete expected-digest and filesystem-identity match."""
        return self._read().get(str(path)) == {"sha256": digest, "stamp": stamp}

    def remember(self, path: Path, digest: str, stamp: dict[str, int]) -> None:
        """Persist successful verification; cache failures never replace hashing."""
        if not self._private_parent():
            return
        entries = self._read()
        entries.pop(str(path), None)
        entries[str(path)] = {"sha256": digest, "stamp": stamp}
        entries = dict(list(entries.items())[-LOCAL_CACHE_ENTRIES:])
        value = {"version": 1, "entries": entries}
        while entries and len(json.dumps(value).encode()) > LOCAL_CACHE_BYTES:
            entries.pop(next(iter(entries)))
        try:
            self.writer(self.path, value)
        except (OSError, ValueError, TypeError):
            # This is an optional performance receipt, never admission evidence.
            return
