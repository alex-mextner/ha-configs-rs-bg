# Copyright (C) 2026 alex-mextner
"""Native Kodi callbacks; no source discovery, playback control, or polling."""
# ruff: noqa: INP001, N802
# Kodi loads this entry point directly and requires its camelCase callbacks.

from __future__ import annotations

import hashlib
import http.client
import json
import logging
import math
import os
import queue
import re
import tempfile
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable
from uuid import uuid4

import xbmc


class PlaybackEvents(xbmc.Player):
    """Bind a native file to the host attempt at its actual AV start."""

    def __init__(self, config: Path, emit: Callable[[dict[str, Any]], None]) -> None:
        """Bind native callbacks to a private receipt directory and event sink."""
        super().__init__()
        self.config, self.emit = config, emit
        self.identity = None

    def _same_identity(self, current: dict[str, Any] | None) -> bool:
        """Compare the native lease; a refined duration is not a new playback."""
        return (
            self.identity is not None
            and current is not None
            and self.identity["attempt_id"] == current["attempt_id"]
            and self.identity["file_hash"] == current["file_hash"]
        )

    def _capture(self) -> dict[str, Any] | None:
        try:
            if not self.isPlayingVideo():
                return None
            raw = self.getPlayingFile()
            digest = hashlib.sha256(raw.split("|", 1)[0].encode()).hexdigest()
            state = json.loads((self.config / "fireplace-selection.json").read_text())
            generation = json.loads(
                (self.config / "youtube/current-request.json").read_text()
            )
            for identity in (state.get("pending"), state.get("active")):
                if (
                    isinstance(identity, dict)
                    and digest in {identity.get("file_hash"), identity.get("open_hash")}
                    and generation.get("request_id") == identity.get("attempt_id")
                    and generation.get("cancelled") is False
                ):
                    current = {
                        "attempt_id": identity["attempt_id"],
                        "file_hash": digest,
                        "duration_seconds": self.getTotalTime(),
                    }
                    # Host acknowledgement clears native_start_pending. Retain
                    # only this listener's exact prior capture after that point;
                    # a restarted listener cannot adopt an armed receipt.
                    if identity.get(
                        "native_start_pending"
                    ) is True or self._same_identity(current):
                        return current
        except (OSError, ValueError, TypeError, AttributeError, RuntimeError):
            logging.getLogger("fireplace-events").warning("native identity unavailable")
        return None

    def _emit(self, kind: str) -> None:
        if self.identity is not None:
            self.emit(
                {
                    **self.identity,
                    "event": kind,
                    "event_id": uuid4().hex,
                    "occurred_at": time.time(),
                }
            )

    def onAVStarted(self) -> None:
        """Capture the actual opened file once its AV stream exists."""
        current = self._capture()
        if self._same_identity(current):
            return
        if self.identity is not None:
            self._emit("replaced")
        self.identity = current
        self._emit("started")

    def onPlayBackEnded(self) -> None:
        """Report native completion using the identity captured at start."""
        self._emit("ended")
        self.identity = None

    def onPlayBackStopped(self) -> None:
        """Revoke automatic continuation on a manual stop."""
        self._emit("stopped")
        self.identity = None

    def onPlayBackError(self) -> None:
        """Report a failed owned playback for bounded recovery."""
        self._emit("failed")
        self.identity = None

    def onPlayBackPaused(self) -> None:
        """Suspend automatic continuation while the player is paused."""
        self._emit("paused")

    def onPlayBackResumed(self) -> None:
        """Resume the queue only after the host rechecks the same owned file."""
        self._emit("resumed")

    def onPlayBackSeek(self, _time: int, _offset: int) -> None:
        """Invalidate any pending transition while keeping this owned queue."""
        self._emit("seek")

    def onPlayBackSeekChapter(self, _chapter: int) -> None:
        """Treat a chapter change as manual seeking."""
        self._emit("seek")

    def onPlayBackSpeedChanged(self, speed: int) -> None:
        """Revoke automatic continuation on fast forward or reverse."""
        if speed == 0:
            self._emit("paused")
        elif speed != 1:
            self._emit("speed")


READINESS_MAX_BYTES = 1024
NOTIFICATION_MAX_BYTES = 256
READINESS_MAX_SECONDS = 10.0


class ListenerReadiness(xbmc.Monitor):
    """Answer host challenges only after the native Player has been registered."""

    def __init__(self, config: Path, emit: Callable[[dict[str, Any]], None]) -> None:
        """Register notifications after the playback callbacks already exist."""
        super().__init__()
        self.config, self.emit = config, emit
        self.listener_id = uuid4().hex

    def announce(self, challenge: str | None = None) -> None:
        """Answer a live probe once at startup or on a native notification."""
        try:
            path = self.config / "fireplace-listener-challenge.json"
            with path.open() as stream:
                raw = stream.read(READINESS_MAX_BYTES + 1)
            if len(raw) > READINESS_MAX_BYTES:
                return
            value = json.loads(raw)
            if not isinstance(value, dict) or set(value) != {
                "version",
                "challenge",
                "issued_monotonic",
                "deadline_monotonic",
            }:
                return
            token = value["challenge"]
            issued, end = value["issued_monotonic"], value["deadline_monotonic"]
            if (
                type(value["version"]) is not int
                or value["version"] != 1
                or not isinstance(token, str)
                or re.fullmatch(r"[0-9a-f]{32}", token) is None
                or (challenge is not None and token != challenge)
                or type(issued) not in {int, float}
                or type(end) not in {int, float}
                or not math.isfinite(issued)
                or not math.isfinite(end)
                or not issued <= time.monotonic() < end
                or not 0 < end - issued <= READINESS_MAX_SECONDS
            ):
                return
            self.emit(
                {
                    "action": "listener_ready",
                    "challenge": token,
                    "listener_id": self.listener_id,
                }
            )
        except FileNotFoundError:
            return
        except (OSError, ValueError, TypeError):
            logging.getLogger("fireplace-events").warning(
                "listener challenge unavailable"
            )

    def onNotification(self, sender: str, method: str, data: str) -> None:
        """Receive only the fixed host event, never a caller-provided path."""
        if sender != "ha-fireplace-host" or method != "Other.listener-ready":
            return
        try:
            if not isinstance(data, str) or len(data) > NOTIFICATION_MAX_BYTES:
                return
            payload = json.loads(data)
            if (
                not isinstance(payload, dict)
                or set(payload) != {"challenge"}
                or not isinstance(payload["challenge"], str)
                or re.fullmatch(r"[0-9a-f]{32}", payload["challenge"]) is None
            ):
                return
            self.announce(payload["challenge"])
        except (ValueError, TypeError):
            logging.getLogger("fireplace-events").warning(
                "listener notification invalid"
            )


class Delivery:
    """Deliver to the existing host listener, without proxies or redirects."""

    def __init__(self, config: Path, logger: logging.Logger) -> None:
        """Start one bounded local delivery queue without blocking callbacks."""
        self.config, self.logger = config, logger
        self.pending = queue.Queue(maxsize=32)
        self.worker = threading.Thread(
            target=self._run, name="fireplace-events", daemon=True
        )
        self.worker.start()

    def send(self, event: dict[str, Any]) -> None:
        """Enqueue one correlated event without retrying uncertain delivery."""
        try:
            self.pending.put_nowait(event)
        except queue.Full:
            self.logger.warning("event dropped: delivery queue full")

    def _run(self) -> None:
        while True:
            event = self.pending.get()
            if event is None:
                return
            event_kind = event.get("event", "listener_ready")
            connection = http.client.HTTPConnection("172.20.0.1", 8787, timeout=3)
            try:
                token = (self.config / "token").read_text().strip()
                body = json.dumps({"action": "event", **event})
                connection.request(
                    "POST",
                    "/kodi/fireplace",
                    body=body,
                    headers={
                        "Content-Type": "application/json",
                        "X-HA-Host-Token": token,
                    },
                )
                response = connection.getresponse()
                # Read a bounded acknowledgement; never log HTTP bodies or secrets.
                response.read(4096)
                self.logger.info(
                    "event=%s outcome=http_%d", event_kind, response.status
                )
            except (OSError, ValueError, http.client.HTTPException) as error:
                self.logger.warning(
                    "event=%s outcome=unconfirmed error_class=%s",
                    event_kind,
                    type(error).__name__,
                )
            finally:
                connection.close()

    def close(self) -> None:
        """Stop the delivery worker after queued callbacks where possible."""
        try:
            self.pending.put_nowait(None)
        except queue.Full:
            return
        self.worker.join(timeout=4)


def main() -> None:
    """Observe native callbacks until Kodi exits and retain a private audit log."""
    descriptor, path = tempfile.mkstemp(
        prefix="ha-fireplace-events-", suffix=".log", dir="/tmp"
    )
    os.fchmod(descriptor, 0o600)
    logger = logging.getLogger("fireplace-events")
    logger.setLevel(logging.INFO)
    handler = logging.StreamHandler(os.fdopen(descriptor, "w"))
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    logger.addHandler(logging.StreamHandler())
    logger.info("started log=%s", path)
    config = Path.home() / ".config/ha-host-actions"
    delivery = Delivery(config, logger)
    player = PlaybackEvents(config, delivery.send)
    monitor = ListenerReadiness(config, delivery.send)
    monitor.announce()
    try:
        while not monitor.waitForAbort(60):
            # This waits for Kodi shutdown; it makes no device or playback reads.
            pass
    finally:
        delivery.close()
        logger.info("stopped log=%s", path)
        handler.close()
        del player


if __name__ == "__main__":
    main()
