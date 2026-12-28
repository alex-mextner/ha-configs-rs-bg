# Copyright (c) 2026 alex-mextner
"""Native lifecycle and bounded recovery for a durable fireplace controller."""

from __future__ import annotations

import json
import logging
import math
import queue
import re
import threading
import time
from contextlib import suppress
from typing import Any
from uuid import uuid4

REQUEST_ID = re.compile(r"[A-Za-z0-9_.:+-]{1,96}\Z")
HASH = re.compile(r"[a-f0-9]{64}\Z")
NATIVE_EVENTS = {
    "started",
    "ended",
    "stopped",
    "paused",
    "resumed",
    "seek",
    "speed",
    "failed",
    "replaced",
}
MANUAL_EVENTS = {"stopped", "speed", "replaced"}
CONTROL_EVENTS = MANUAL_EVENTS | {"paused", "resumed", "seek"}
EVENT_MAX_AGE = 120.0
EVENT_FUTURE_TOLERANCE = 5.0
MAX_AUTOMATIC_RECOVERIES = 2
MAX_EVENT_IDS = 128
ACTIVE_PROGRESS_CHECK_SECONDS = 30.0
STALL_CONFIRMATION_SECONDS = 30.0
MIN_PROGRESS_SECONDS = 0.25
PENDING_OBSERVATION_INTERVAL = 1.0
PENDING_OBSERVATION_WINDOW = 30.0
_LOGGER = logging.getLogger(__name__)


def seconds(value: dict[str, Any]) -> float:
    """Convert a validated Kodi playback clock to elapsed seconds."""
    parts = [
        value.get(key, 0) for key in ("hours", "minutes", "seconds", "milliseconds")
    ]
    if any(type(part) not in {int, float} or part < 0 for part in parts):
        error_message = "invalid_playback_time"
        raise ValueError(error_message)
    return parts[0] * 3600 + parts[1] * 60 + parts[2] + parts[3] / 1000


class FireplaceEvents:
    """Keep callback scheduling separate from source selection and native ownership."""

    def _reset_automation_after_restart(self) -> None:
        # A restart cannot reconstruct unseen user controls. Only a fresh native
        # started event in this process may arm automatic advancement.
        if self._active is not None:
            self._active["autoplay_armed"] = False
            self._active["native_start_pending"] = False
        for identity in (self._active, self._pending):
            if identity is not None:
                identity.pop("deferred_started", None)

    @staticmethod
    def validate_event(value: dict[str, Any]) -> None:
        """Accept fixed native lifecycle evidence, never URLs or arbitrary RPC."""
        if (
            not isinstance(value, dict)
            or set(value)
            != {
                "event",
                "event_id",
                "attempt_id",
                "file_hash",
                "occurred_at",
                "duration_seconds",
            }
            or not isinstance(value.get("event"), str)
            or value["event"] not in NATIVE_EVENTS
            or any(
                not isinstance(value.get(key), str)
                for key in ("event_id", "attempt_id", "file_hash")
            )
            or not REQUEST_ID.fullmatch(str(value.get("event_id", "")))
            or not REQUEST_ID.fullmatch(str(value.get("attempt_id", "")))
            or not HASH.fullmatch(str(value.get("file_hash", "")))
            or type(value.get("occurred_at")) not in {int, float}
            or not math.isfinite(value["occurred_at"])
            or not -EVENT_FUTURE_TOLERANCE
            <= time.time() - value["occurred_at"]
            <= EVENT_MAX_AGE
            or type(value.get("duration_seconds")) not in {int, float}
            or not math.isfinite(value["duration_seconds"])
            or value["duration_seconds"] < 0
        ):
            error_message = "invalid_fireplace_event"
            raise ValueError(error_message)

    def _event_identity(self, event: dict[str, Any]) -> dict[str, Any] | None:
        identities = [self._active, self._pending, self._advancing_from]
        if self._ended_identity is not None:
            identity, sequence, stamp = self._ended_identity
            if (
                sequence == self._intent_seq
                and time.monotonic() - stamp <= EVENT_MAX_AGE
            ):
                identities.append(identity)
        return next(
            (
                identity
                for identity in identities
                if identity is not None
                and identity.get("attempt_id") == event["attempt_id"]
                and event["file_hash"]
                in {identity.get("file_hash"), identity.get("open_hash")}
            ),
            None,
        )

    def native_event(self, event: dict[str, Any]) -> dict[str, Any]:
        """Queue a native callback without blocking Kodi on source preparation."""
        self.validate_event(event)
        with self._cancel_lock:
            identity = self._event_identity(event)
            if identity is None:
                return {"accepted": False}
            if event["event"] in {
                "stopped",
                "replaced",
            } and self._stopping_identity == (identity, self._intent_seq):
                return {"accepted": True}
            # Player.Open replaces the old player. Its retirement callback belongs
            # to that dispatched replacement, never to the new pending lease.
            if (
                event["event"] in {"stopped", "replaced"}
                and self._opening
                and (
                    identity is self._advancing_from
                    or (
                        identity is self._active
                        and self._pending is not None
                        and self._pending["attempt_id"] != identity["attempt_id"]
                    )
                )
            ):
                return {"accepted": True}
            if event["event"] in CONTROL_EVENTS:
                if event["occurred_at"] < identity.get("latest_control_at", 0):
                    return {"accepted": False}
                self._manual_epoch += 1
                # Manual control during preparation wins before the next Open.
                self._fence_preparation_control(identity, event["event"])
        try:
            self._events.put_nowait(dict(event))
        except queue.Full as error:
            # Lost lifecycle evidence must disable automation, never guess EOF.
            self._manual_epoch += 1
            error_message = "event_queue_full"
            raise self.Error(error_message) from error
        self._wake.set()
        if not self._launch_admitted:
            self.start_monitor()
        return {"accepted": True}

    def _fence_preparation_control(self, identity: dict[str, Any], kind: str) -> None:
        if not self._launching or self._opening:
            return
        if identity is self._advancing_from and kind not in MANUAL_EVENTS:
            self._recovery_control = self._intent_seq, self._manual_epoch
        self._cancelled.set()
        self._write_generation(str(uuid4()))

    def _cancel_watchdog(self, *, reset_sample: bool = True) -> None:
        if self._watchdog is not None:
            self._watchdog.cancel()
        self._watchdog = self._watchdog_token = None
        if reset_sample:
            self._watchdog_sample = None

    def _watchdog_allowed(self, identity: dict[str, Any]) -> bool:
        return (
            identity is self._active
            and identity.get("autoplay_armed")
            and not identity.get("autoplay_paused")
            and not identity.get("manual_intervened")
            and self._event_generation_current(identity)
        )

    def _schedule_watchdog(
        self,
        identity: dict[str, Any],
        delay: float = ACTIVE_PROGRESS_CHECK_SECONDS,
    ) -> None:
        self._cancel_watchdog(reset_sample=False)
        if not self._auto_monitor or not self._watchdog_allowed(identity):
            return
        self._watchdog_token = uuid4().hex
        event = {
            "event": "watchdog",
            "attempt_id": identity["attempt_id"],
            "file_hash": identity["file_hash"],
            "event_id": uuid4().hex,
            "watchdog_token": self._watchdog_token,
            "intent_seq": self._intent_seq,
            "manual_epoch": self._manual_epoch,
        }

        def wake() -> None:
            if not self._watchdog_current(identity, event):
                return
            with suppress(queue.Full):
                self._events.put_nowait(event)
                self._wake.set()
                self.start_monitor()

        # One sparse timer exists only for an armed, unpaused, exact owned video.
        self._watchdog = threading.Timer(max(1.0, delay), wake)
        self._watchdog.daemon = True
        self._watchdog.start()

    def _event_generation_current(self, identity: dict[str, Any]) -> bool:
        try:
            generation = json.loads(self._generation.read_text())
        except (OSError, ValueError):
            return False
        return (
            generation.get("request_id") == identity.get("attempt_id")
            and generation.get("cancelled") is False
            and not self._cancelled.is_set()
            and not self._stop_requested
            and not self._closing.is_set()
        )

    def _settle_event_end(
        self,
        identity: dict[str, Any],
        *,
        failed: bool,
        expected_intent: tuple[int, int] | None = None,
    ) -> tuple[int, int, str | None] | None:
        sequence, epoch = expected_intent or (self._intent_seq, self._manual_epoch)
        self._transition_intent = (sequence, epoch)
        try:
            deadline = time.monotonic() + 8
            players = self._rpc_adapter("Player.GetActivePlayers", {}, deadline)
            if players:
                proof = self._owner.observe(deadline=deadline) if failed else {}
                # Keep the exact owned file during preparation. A guarded Open
                # replaces it directly; an ambiguous native Stop is unnecessary.
                return (
                    (sequence, epoch, None)
                    if proof.get("owned")
                    and proof.get("file_matches")
                    and proof.get("repeat") == "off"
                    and proof.get("state") == "playing"
                    else None
                )
            identity["autoplay_armed"] = False
            if not failed:
                self._delivery_ended = dict(identity)
            self._store()
            if self._transition_intent != (self._intent_seq, self._manual_epoch):
                return None
            stopped = self._owner.settle_idle(deadline=deadline)
            if stopped["owned"] or stopped.get("repeat_superseded"):
                return None
            if self._rpc_adapter("Player.GetActivePlayers", {}, deadline) != []:
                return None
            repeat = self._rpc_adapter(
                "Player.GetProperties",
                {"playerid": 1, "properties": ["repeat"]},
                deadline,
            )
            if not isinstance(repeat, dict) or repeat.get("repeat") != stopped.get(
                "repeat"
            ):
                return None
            return sequence, epoch, repeat["repeat"]
        finally:
            self._transition_intent = None

    def _recovery_restore_allowed(
        self, identity: dict[str, Any], sequence: int, epoch: int
    ) -> bool:
        return (
            identity is self._active
            and (
                self._pending is None
                or self._pending.get("phase") in {"preparing", "prepared"}
            )
            and self._intent_seq == sequence
            and not self._stop_requested
            and not self._closing.is_set()
            and not self._launch_admitted
            and not self._opening
            and not identity.get("manual_intervened")
            and (
                self._manual_epoch == epoch
                or self._recovery_control == (sequence, self._manual_epoch)
            )
        )

    def _restore_recovery_owner(
        self, identity: dict[str, Any], sequence: int, epoch: int
    ) -> None:
        """Keep a pre-Open pause/seek on its exact old lease available for resume."""
        if not self._recovery_restore_allowed(identity, sequence, epoch):
            return
        try:
            generation = json.loads(self._generation.read_text())
            if (
                generation.get("intent_seq") != sequence
                or generation.get("cancelled") is not False
            ):
                return
            proof = self._owner.observe()
            if (
                not proof["owned"]
                or not proof["file_matches"]
                or proof.get("repeat") != "off"
                or (
                    proof["state"] != "paused"
                    and self._recovery_control != (sequence, self._manual_epoch)
                )
            ):
                return
            with self._cancel_lock:
                if (
                    not self._recovery_restore_allowed(identity, sequence, epoch)
                    or json.loads(self._generation.read_text()) != generation
                ):
                    return
                self._write_generation(identity["attempt_id"])
                # A cancelled preparing/prepared record never reached Open. Only
                # this exact old native lease permits retiring that preparation.
                self._pending = self._target = None
                identity.update(
                    autoplay_armed=True, autoplay_paused=proof["state"] == "paused"
                )
                self._failed_request = False
                self._store()
                self._cancelled.clear()
            if proof["state"] == "playing":
                self._schedule_watchdog(identity)
        except Exception:  # noqa: BLE001 - uncertain ownership never grants continuation.
            return

    def _advance_from_event(
        self,
        identity: dict[str, Any],
        *,
        failed: bool,
        expected_intent: tuple[int, int] | None = None,
    ) -> None:
        if (
            not identity.get("autoplay_armed")
            or identity.get("autoplay_paused")
            or identity.get("manual_intervened")
            or not self._event_generation_current(identity)
        ):
            return
        self._advancing_from = identity
        self._recovery_control = None
        try:
            automatic = self._settle_event_end(
                identity, failed=failed, expected_intent=expected_intent
            )
            if automatic is None:
                return
            owned_recovery = automatic[2] is None
            identity["autoplay_armed"] = False
            if not owned_recovery:
                self._active = self._pending = self._ended_identity = None
            self._store()
            self._session_recoveries = identity.get("automatic_recoveries", 0) + int(
                failed
            )
            if (
                self._session_recoveries > MAX_AUTOMATIC_RECOVERIES
                or not self._candidates(automatic=True)
            ):
                value = self.status() if owned_recovery else self._empty()
                value.update(
                    state="error" if owned_recovery else "idle",
                    progressing=False,
                    error=(
                        "recovery_exhausted"
                        if self._session_recoveries > MAX_AUTOMATIC_RECOVERIES
                        else self._no_source_error()
                    ),
                )
                self._publish(value)
                return
            try:
                self.start(
                    "auto-" + uuid4().hex,
                    automatic=automatic,
                    require_owned=owned_recovery,
                    intent_id=identity.get("intent_id") or identity["request_id"],
                )
            finally:
                if owned_recovery:
                    self._restore_recovery_owner(
                        identity, automatic[0] + 1, automatic[1]
                    )
        finally:
            self._recovery_control = None
            self._advancing_from = self._delivery_ended = None
            self._publish_delivery()

    def _control_event(self, identity: dict[str, Any], event: dict[str, Any]) -> None:
        kind = event["event"]
        self._cancel_watchdog()
        identity["latest_control_at"] = event["occurred_at"]
        if kind in MANUAL_EVENTS:
            identity.update(manual_intervened=True, autoplay_armed=False)
            identity.pop("deferred_started", None)
        elif kind == "paused":
            identity["autoplay_paused"] = True
        elif not identity.get("manual_intervened") and identity.get("autoplay_armed"):
            self._resume_control(identity, kind)
        self._store()

    def _resume_control(self, identity: dict[str, Any], kind: str) -> None:
        """Verify resume/seek without turning a missing sample into a permanent veto."""
        proof = self._owner.observe()
        if proof.get("error") == "observation_failed" and proof.get("owned"):
            # The correlated native resume is valid even if its diagnostic
            # read is temporarily unavailable. Verify again sparsely; a new
            # pause, file change or intent still fences all effects.
            if kind == "resumed":
                identity["autoplay_paused"] = False
            self._schedule_watchdog(identity)
        elif (
            proof["owned"]
            and proof["file_matches"]
            and proof.get("repeat") == "off"
            and self._event_generation_current(identity)
        ):
            identity["autoplay_paused"] = proof["state"] == "paused"
            if kind == "seek":
                self._policy.remember(identity["content_id"])
            if not identity["autoplay_paused"]:
                self._schedule_watchdog(identity)

    def _watchdog_current(
        self, identity: dict[str, Any], event: dict[str, Any]
    ) -> bool:
        return (
            self._watchdog_allowed(identity)
            and not self._launch_admitted
            and event["watchdog_token"] == self._watchdog_token
            and (event["intent_seq"], event["manual_epoch"])
            == (self._intent_seq, self._manual_epoch)
        )

    def _watchdog_position(
        self, identity: dict[str, Any], expected_intent: tuple[int, int]
    ) -> float | None:
        if not self._owner.status()["owned"]:
            return None
        self._transition_intent = expected_intent
        try:
            deadline = time.monotonic() + 3
            players = self._rpc_adapter("Player.GetActivePlayers", {}, deadline)
            if (
                not isinstance(players, list)
                or len(players) != 1
                or not isinstance(players[0], dict)
                or players[0].get("playerid") != 1
                or players[0].get("type") != "video"
            ):
                return None
            self._rpc_adapter(
                "Player.GetItem", {"playerid": 1, "properties": ["file"]}, deadline
            )
            if self._matched is not identity:
                return None
            values = self._rpc_adapter(
                "Player.GetProperties",
                {"playerid": 1, "properties": ["repeat", "speed", "time"]},
                deadline,
            )
            if (
                not isinstance(values, dict)
                or values.get("repeat") != "off"
                or type(values.get("speed")) not in {int, float}
                or values["speed"] != 1
                or not isinstance(values.get("time"), dict)
            ):
                return None
            position = seconds(values["time"])
            return position if math.isfinite(position) else None
        finally:
            self._transition_intent = None

    def _watchdog_event(self, identity: dict[str, Any], event: dict[str, Any]) -> None:
        if not self._watchdog_current(identity, event):
            return
        expected_intent = event["intent_seq"], event["manual_epoch"]
        try:
            position = self._watchdog_position(identity, expected_intent)
        except Exception as error:  # noqa: BLE001 - a diagnostic read is never an EOF veto.
            _LOGGER.warning(
                "Fireplace progress observation unavailable (%s)", type(error).__name__
            )
            if self._watchdog_current(identity, event):
                self._watchdog_sample = None
                self._schedule_watchdog(identity)
            return
        if not self._watchdog_current(identity, event):
            return
        if position is None:
            self._cancel_watchdog()
            return
        now, previous = self._watchdog_clock(), self._watchdog_sample
        if previous is not None and abs(position - previous[0]) < MIN_PROGRESS_SECONDS:
            elapsed = now - previous[1]
            if elapsed >= STALL_CONFIRMATION_SECONDS:
                self._cancel_watchdog()
                self._advance_from_event(
                    identity, failed=True, expected_intent=expected_intent
                )
                return
            delay = STALL_CONFIRMATION_SECONDS - elapsed
        else:
            self._watchdog_sample = position, now
            delay = ACTIVE_PROGRESS_CHECK_SECONDS
        self._schedule_watchdog(identity, delay)

    @staticmethod
    def _started_diagnostic(
        identity: dict[str, Any],
        event: dict[str, Any],
        outcome: str,
        reason: str,
    ) -> None:
        # Fixed metadata only: no native response, media URL, token or exception.
        _LOGGER.warning(
            "Fireplace native start %s",
            json.dumps(
                {
                    "outcome": outcome,
                    "reason": reason,
                    "request_id": identity.get("request_id"),
                    "attempt_id": event["attempt_id"],
                    "event_id": event["event_id"],
                    "duration_seconds": event["duration_seconds"],
                    "expected_duration_seconds": identity.get("duration_seconds"),
                },
                sort_keys=True,
            ),
        )

    def _start_intent_current(
        self, identity: dict[str, Any], event: dict[str, Any]
    ) -> bool:
        return bool(
            identity.get("native_start_pending")
            and not identity.get("manual_intervened")
            and not self._power_fenced
            and not self._cancelled.is_set()
            and not self._stop_requested
            and not self._closing.is_set()
            and -EVENT_FUTURE_TOLERANCE
            <= time.time() - event["occurred_at"]
            <= EVENT_MAX_AGE
        )

    def _start_event_current(
        self, identity: dict[str, Any], event: dict[str, Any]
    ) -> bool:
        return self._start_intent_current(
            identity, event
        ) and self._event_generation_current(identity)

    def _arm_started(
        self, identity: dict[str, Any], event: dict[str, Any], proof: dict[str, Any]
    ) -> None:
        if identity is not self._active or not self._start_event_current(
            identity, event
        ):
            return
        self._policy.record_started(identity["content_id"], identity["attempt_id"])
        identity.update(
            autoplay_armed=True,
            autoplay_paused=proof["state"] == "paused",
            latest_control_at=max(
                event["occurred_at"], identity.get("latest_control_at", 0)
            ),
            native_start_pending=False,
        )
        identity.pop("deferred_started", None)
        self._store()
        self._started_diagnostic(identity, event, "armed", "owned_native_start")
        self._cancel_watchdog()
        self._schedule_watchdog(identity)

    def _arm_deferred_start(self, proof: dict[str, Any]) -> None:
        identity = self._active
        event = (identity or {}).get("deferred_started")
        if not event:
            return
        if not self._start_event_current(identity, event):
            identity.pop("deferred_started", None)
            self._store()
            self._started_diagnostic(
                identity, event, "ignored", "start_no_longer_current"
            )
        elif (
            proof["owned"]
            and proof["file_matches"]
            and self._matched is identity
            and proof.get("repeat") == "off"
            and proof.get("progressing")
        ):
            self._arm_started(identity, event, proof)

    def _started_event(self, identity: dict[str, Any], event: dict[str, Any]) -> None:
        # An uncertain dispatched Open fences its delivery generation until late
        # promotion. Keep this exact pending callback, but never arm on that
        # exception: _arm_started still requires the committed current generation.
        if not self._start_intent_current(identity, event) or not (
            self._event_generation_current(identity)
            or (identity is self._pending and identity.get("phase") == "opening")
        ):
            self._started_diagnostic(
                identity, event, "ignored", "start_no_longer_current"
            )
            return
        duration = event["duration_seconds"]
        if duration <= 0 or abs(duration - identity["duration_seconds"]) > max(
            5, duration * 0.01
        ):
            self._started_diagnostic(identity, event, "ignored", "duration_unconfirmed")
            return
        # Persist the already received, exact native callback before observing.
        # A transient read must not consume the only AVStart notification. Only
        # this event can authorize bounded reconciliation; reads never invent it.
        identity["deferred_started"] = dict(event)
        self._store()
        proof = self._owner.observe()
        if not (
            proof["owned"]
            and proof["file_matches"]
            and self._matched is identity
            and proof.get("repeat") == "off"
        ):
            self._started_diagnostic(
                identity, event, "deferred", "native_proof_unavailable"
            )
            return
        if identity is self._pending:
            # A callback may prove native start before the second progress sample.
            # Arm only after this current lease has been promoted.
            self._started_diagnostic(
                identity, event, "deferred", "awaiting_lease_promotion"
            )
        else:
            self._arm_started(identity, event, proof)

    def _apply_event(self, identity: dict[str, Any], event: dict[str, Any]) -> None:
        kind = event["event"]
        if kind in CONTROL_EVENTS:
            self._control_event(identity, event)
        elif kind == "started":
            self._started_event(identity, event)
        elif kind in {"ended", "failed"}:
            if event["occurred_at"] >= identity.get("latest_control_at", 0):
                self._advance_from_event(identity, failed=kind == "failed")
        elif kind == "watchdog":
            self._watchdog_event(identity, event)

    def _event_failed(
        self, identity: dict[str, Any], sequence: int, epoch: int, error: Exception
    ) -> None:
        _LOGGER.warning("Fireplace event unavailable (%s)", type(error).__name__)
        with self._cancel_lock:
            if (sequence, epoch) != (self._intent_seq, self._manual_epoch):
                return
            identity["autoplay_armed"] = False
            self._cancel_watchdog()
            value = self.status()
            # A failed automatic start already published its specific receipt.
            # Never replace that evidence or a newer explicit stop with a generic
            # callback error; later queued events must still be processed.
            if value.get("error") or value["state"] in {"idle", "error"}:
                return
            value.update(state="unknown", progressing=False, error="event_unconfirmed")
            self._publish(value)

    def _drain_events(self) -> None:
        with self._lock:
            while not self._events.empty():
                event = self._events.get_nowait()
                if event["event_id"] in self._event_ids:
                    continue
                self._event_ids.add(event["event_id"])
                if len(self._event_ids) > MAX_EVENT_IDS:
                    self._event_ids = {event["event_id"]}
                identity = self._event_identity(event)
                if identity is None:
                    continue
                sequence, epoch = self._intent_seq, self._manual_epoch
                try:
                    self._apply_event(identity, event)
                except Exception as error:  # noqa: BLE001 - isolate each native callback.
                    self._event_failed(identity, sequence, epoch, error)

    def _recovery_pending(self) -> bool:
        return not self._power_fenced and (
            self.status()["owned"]
            or self._pending is not None
            or self._active is not None
            or not self._events.empty()
        )

    def request_observation(self) -> None:
        """Nudge the active worker without native RPC or the launch lock."""
        if self._auto_monitor and not self._closing.is_set() and not self._power_fenced:
            self._wake.set()
            self.start_monitor()

    def start_monitor(self) -> None:
        """Start one observer while any durable recovery work remains."""
        with self._monitor_lock:
            if (
                not self._auto_monitor
                or self._closing.is_set()
                or self._load_error
                or not self._recovery_pending()
                or (self._thread is not None and self._thread.is_alive())
            ):
                return
            self._thread = threading.Thread(
                target=self._monitor, name="kodi-fireplace-rotation", daemon=True
            )
            self._thread.start()

    def _pending_observation_key(self, proof: dict[str, Any]) -> tuple[int, Any] | None:
        if self._launch_admitted or self._power_fenced or proof["state"] == "paused":
            return None
        pending = self._pending or {}
        identity = self._pending or self._active or {}
        event = identity.get("deferred_started")
        if (
            pending.get("phase") == "opening"
            or (proof["owned"] and proof["state"] in {"recovering", "cleanup_pending"})
            or (event and self._start_event_current(identity, event))
        ):
            return self._intent_seq, identity.get("attempt_id")
        return None

    def _reconciliation_wait(
        self, proof: dict[str, Any], window: Any
    ) -> tuple[Any, float | None]:
        key = self._pending_observation_key(proof)
        if key is None:
            return None, None
        if window is None or window[0] != key:
            window = key, time.monotonic() + PENDING_OBSERVATION_WINDOW
        remaining = window[1] - time.monotonic()
        delay = min(PENDING_OBSERVATION_INTERVAL, remaining) if remaining > 0 else None
        return window, delay

    def _monitor(self) -> None:
        window = None
        try:
            while not self._closing.is_set() and not self._power_fenced:
                self._wake.clear()
                self._drain_events()
                proof = self.observe()
                if not self._recovery_pending():
                    return
                window, delay = self._reconciliation_wait(proof, window)
                # Only an unsettled delivery receives a finite reconciliation
                # window. Steady playback, pause, and idle have no observer poll.
                self._wake.wait(delay)
        finally:
            with self._monitor_lock:
                self._thread = None
            if not self._events.empty() and not self._closing.is_set():
                self.start_monitor()

    def close(self) -> None:
        """Cancel local work while retaining durable recovery state."""
        self._closing.set()
        self._cancelled.set()
        self._wake.set()
        self._cancel_watchdog()
        self._owner.close()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=4)
