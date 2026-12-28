# Copyright (C) 2026 alex-mextner
"""Prove that Kodi's native fireplace callbacks exist before opening media."""

from __future__ import annotations

import hashlib
import math
import re
import threading
import time
from contextlib import suppress
from typing import TYPE_CHECKING, Any
from uuid import uuid4

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path
    from typing import NoReturn

NONCE = re.compile(r"[0-9a-f]{32}\Z")
MAX_WAIT_SECONDS = 10.0
CANCELLATION_INTERVAL = 0.05
CHALLENGE_FILE = "fireplace-listener-challenge.json"
SENDER = "ha-fireplace-host"
MESSAGE = "listener-ready"


class NativeListenerReadiness:
    """Wait for a fresh authenticated callback, never for a saved ready flag."""

    def __init__(
        self,
        rpc: Callable[..., Any],
        config: Path,
        write_json: Callable[..., None],
        rejected: type[Exception],
        uncertain: tuple[type[Exception], ...],
    ) -> None:
        """Keep private challenge state and the existing bounded native transport."""
        self.rpc, self.path = rpc, config / CHALLENGE_FILE
        self.write_json, self.rejected, self.uncertain = write_json, rejected, uncertain
        self._lock = threading.Lock()
        self._pending = None

    def _reject(self, code: str) -> NoReturn:
        raise self.rejected(code)

    def acknowledge(self, payload: dict[str, Any]) -> bool:
        """Accept only the exact unexpired challenge currently being awaited."""
        if (
            set(payload) != {"action", "challenge", "listener_id"}
            or payload.get("action") != "listener_ready"
            or any(
                not isinstance(payload.get(key), str)
                or NONCE.fullmatch(payload[key]) is None
                for key in ("challenge", "listener_id")
            )
        ):
            message = "invalid_listener_readiness"
            raise ValueError(message)
        with self._lock:
            pending = self._pending
            if (
                pending is None
                or payload["challenge"] != pending["challenge"]
                or time.monotonic() >= pending["deadline"]
            ):
                return False
            pending["event"].set()
            return True

    def _native_identity(self, deadline: float) -> tuple[Any, ...]:
        """Snapshot each native player, including slideshow background audio."""
        players = self.rpc("Player.GetActivePlayers", {}, deadline)
        kinds = ("audio", "video", "picture")
        if not isinstance(players, list) or len(players) > len(kinds):
            self._reject("invalid_player_state")
        seen, identities = set(), []
        for player in players:
            if (
                not isinstance(player, dict)
                or type(player.get("playerid")) is not int
                or player["playerid"] not in range(len(kinds))
                or player.get("type") not in kinds
                or player["playerid"] in seen
            ):
                self._reject("invalid_player_state")
            seen.add(player["playerid"])
            identities.append(self._player_identity(player, deadline))
        # Kodi can enumerate unchanged active players in a different order.
        return tuple(sorted(identities))

    def _player_identity(
        self, player: dict[str, Any], deadline: float
    ) -> tuple[Any, ...]:
        """Compare file, speed and repeat without changing the current player."""
        item = self.rpc(
            "Player.GetItem",
            {"playerid": player["playerid"], "properties": ["file"]},
            deadline,
        )
        entry = item.get("item") if isinstance(item, dict) else None
        file = entry.get("file") if isinstance(entry, dict) else None
        values = self.rpc(
            "Player.GetProperties",
            {"playerid": player["playerid"], "properties": ["speed", "repeat"]},
            deadline,
        )
        speed = values.get("speed") if isinstance(values, dict) else None
        repeat = values.get("repeat") if isinstance(values, dict) else None
        if (
            not isinstance(file, str)
            or not file
            or type(speed) not in {int, float}
            or not math.isfinite(speed)
            or repeat not in ("off", "one", "all")
        ):
            self._reject("invalid_player_state")
        digest = hashlib.sha256(file.split("|", 1)[0].encode()).hexdigest()
        return player["playerid"], player["type"], digest, speed, repeat

    def prepare(self, deadline: float, check_cancelled: Callable[[], None]) -> None:
        """Keep failed readiness reads distinct from an uncertain media Open."""
        try:
            self._prepare(deadline, check_cancelled)
        except self.uncertain as error:
            # The repeat owner reconciles uncertain Open transports. These reads
            # happened before any Open; reconciling them could stop the old file.
            message = "listener_unavailable"
            raise self.rejected(message) from error

    def _prepare(self, deadline: float, check_cancelled: Callable[[], None]) -> None:
        """Use one event challenge; cold services also read it during their startup."""
        check_cancelled()
        native = self._native_identity(deadline)
        now = time.monotonic()
        end = min(deadline, now + MAX_WAIT_SECONDS)
        if now >= end:
            self._reject("listener_unavailable")
        token = uuid4().hex
        pending = {"challenge": token, "deadline": end, "event": threading.Event()}
        with self._lock:
            if self._pending is not None:
                self._reject("listener_probe_busy")
            self._pending = pending
        try:
            # A cold addon reads this only after its Player callbacks have been
            # constructed. File presence is never accepted as readiness by us.
            self.write_json(
                self.path,
                {
                    "version": 1,
                    "challenge": token,
                    "issued_monotonic": now,
                    "deadline_monotonic": end,
                },
            )
            check_cancelled()
            # An uncertain notification can still arrive; only a fresh
            # callback releases the wait. Never resend the notification.
            with suppress(*self.uncertain):
                self.rpc(
                    "JSONRPC.NotifyAll",
                    {
                        "sender": SENDER,
                        "message": MESSAGE,
                        "data": {"challenge": token},
                    },
                    end,
                )
            while True:
                check_cancelled()
                remaining = end - time.monotonic()
                if remaining <= 0:
                    self._reject("listener_unavailable")
                if pending["event"].wait(min(CANCELLATION_INTERVAL, remaining)):
                    break
            check_cancelled()
            if time.monotonic() >= end:
                self._reject("listener_unavailable")
            if self._native_identity(deadline) != native:
                self._reject("playback_changed")
            check_cancelled()
        finally:
            with self._lock:
                if self._pending is pending:
                    # Keep deletion under the same lock so an old waiter cannot
                    # remove the next command's newly written challenge.
                    # A retained probe expires and has no matching waiter.
                    with suppress(OSError):
                        self.path.unlink(missing_ok=True)
                    self._pending = None
