# Copyright (C) 2026 alex-mextner
"""Guard AirPlay delivery with the same durable media and HA power authority."""

from __future__ import annotations

import math
import re
import time
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from ha_youtube_cast import CastRequest, reject
from ha_youtube_cast_backend import canonical_uuid, digest
from ha_youtube_cast_power import remaining

if TYPE_CHECKING:
    from collections.abc import Callable

SESSION_ID = re.compile(r"[0-9a-f]{16}")
AIRPLAY_ORIGIN = "http://127.0.0.1:8798/airplay/"
AIRPLAY_INPUTSTREAM = "inputstream.ha-airplay"
AIRPLAY_INPUTSTREAM_VERSION = "21.3.7.1"
AIRPLAY_INPUTSTREAM_NAME = "Home Assistant AirPlay inputstream"
AIRPLAY_PROMPT_LINES = 2
KODI_DIALOG_CONFIRM = 10100
AIRPLAY_PROMPT_HEADING = "String.IsEqual(Control.GetLabel(1),$LOCALIZE[24039])"
AIRPLAY_PROMPT_QUESTION = (
    'String.IsEqual(Control.GetLabel(9),"$LOCALIZE[24059]\n'
    'Home Assistant AirPlay inputstream")'
)
AIRPLAY_INPUTSTREAM_DEPENDENCIES = {
    "kodi.binary.global.main": ("2.0.0", "2.0.2"),
    "kodi.binary.global.general": ("1.0.4", "1.0.5"),
    "kodi.binary.global.filesystem": ("1.1.7", "1.1.8"),
    "kodi.binary.global.network": ("1.0.0", "1.0.4"),
    "kodi.binary.global.tools": ("1.0.0", "1.0.4"),
    "kodi.binary.instance.inputstream": ("3.3.0", "3.3.0"),
}


def _private_prompt_labels(labels: Any, checks: Any) -> tuple[str, str]:
    if not isinstance(labels, dict) or not isinstance(checks, dict):
        reject("airplay_inputstream_prompt_invalid")
    heading, body = labels.get("Control.GetLabel(1)"), labels.get("Control.GetLabel(9)")
    if not isinstance(heading, str) or not isinstance(body, str):
        reject("airplay_inputstream_prompt_invalid")
    lines = body.split("\n")
    if (
        len(lines) != AIRPLAY_PROMPT_LINES
        or lines[1] != AIRPLAY_INPUTSTREAM_NAME
        or checks.get(AIRPLAY_PROMPT_HEADING) is not True
        or checks.get(AIRPLAY_PROMPT_QUESTION) is not True
    ):
        reject("airplay_inputstream_prompt_unrecognized")
    return heading, body


def _inputstream_prompt_snapshot(
    rpc: Callable, deadline: float
) -> tuple[str, str] | None:
    properties = rpc("GUI.GetProperties", {"properties": ["currentwindow"]}, deadline)
    window = properties.get("currentwindow") if isinstance(properties, dict) else None
    if not isinstance(window, dict) or type(window.get("id")) is not int:
        reject("airplay_inputstream_window_invalid")
    if window["id"] != KODI_DIALOG_CONFIRM:
        return None
    labels = rpc(
        "XBMC.GetInfoLabels",
        {"labels": ["Control.GetLabel(1)", "Control.GetLabel(9)"]},
        deadline,
    )
    checks = rpc(
        "XBMC.GetInfoBooleans",
        {"booleans": [AIRPLAY_PROMPT_HEADING, AIRPLAY_PROMPT_QUESTION]},
        deadline,
    )
    return _private_prompt_labels(labels, checks)


def settle_airplay_inputstream_prompt(
    rpc: Callable, deadline: float, may_dispatch: Callable[[], None]
) -> bool:
    """
    Cancel only Kodi's identified first-discovery prompt, then use normal enablement.

    Kodi21.2 ConfigureAndEnableAddons asks about newly installed disabled addons.
    Back closes that specific prompt without opening its optional settings window;
    the caller enables this exact addon through the public API and reads it back.
    """
    prompt = _inputstream_prompt_snapshot(rpc, deadline)
    if prompt is None:
        return False
    may_dispatch()
    if _inputstream_prompt_snapshot(rpc, deadline) != prompt:
        reject("airplay_inputstream_prompt_changed")
    may_dispatch()
    if rpc("Input.Back", {}, deadline) != "OK":
        reject("airplay_inputstream_prompt_close_failed")
    until = min(deadline, time.monotonic() + 2.0)
    while True:
        current = _inputstream_prompt_snapshot(rpc, until)
        if current is None:
            return True
        if current != prompt:
            reject("airplay_inputstream_prompt_changed")
        wait = until - time.monotonic()
        if wait <= 0:
            reject("airplay_inputstream_prompt_close_timeout")
        time.sleep(min(wait, 0.05))


def _inputstream_dependencies(value: Any) -> bool:
    if not isinstance(value, list) or len(value) != len(
        AIRPLAY_INPUTSTREAM_DEPENDENCIES
    ):
        return False
    observed = set()
    for row in value:
        if not isinstance(row, dict):
            return False
        addon_id = row.get("addonid")
        if not isinstance(addon_id, str) or addon_id in observed:
            return False
        expected = AIRPLAY_INPUTSTREAM_DEPENDENCIES.get(addon_id)
        if expected is None or row.get("optional") is not False:
            return False
        if (row.get("minversion"), row.get("version")) != expected:
            return False
        observed.add(addon_id)
    return True


def _inputstream_identity(addon: dict[str, Any]) -> bool:
    return (
        addon.get("addonid") == AIRPLAY_INPUTSTREAM
        and addon.get("version") == AIRPLAY_INPUTSTREAM_VERSION
        and addon.get("path")
        in {
            "/home/ultra/.kodi/addons/" + AIRPLAY_INPUTSTREAM,
            "/home/ultra/.kodi/addons/" + AIRPLAY_INPUTSTREAM + "/",
            "special://home/addons/" + AIRPLAY_INPUTSTREAM,
            "special://home/addons/" + AIRPLAY_INPUTSTREAM + "/",
        }
        and addon.get("broken") in (False, "")
        and type(addon.get("enabled")) is bool
    )


def _inputstream_enabled(result: Any) -> bool:
    addon = result.get("addon") if isinstance(result, dict) else None
    if not isinstance(addon, dict) or not _inputstream_identity(addon):
        reject("airplay_inputstream_identity_invalid")
    if not _inputstream_dependencies(addon.get("dependencies")):
        reject("airplay_inputstream_dependencies_invalid")
    return addon["enabled"]


def airplay_request(session_id: str, url: str) -> dict[str, str]:
    """Only the relay's exact loopback transport is admissible."""
    if not isinstance(session_id, str) or not SESSION_ID.fullmatch(session_id):
        reject("airplay_session_invalid")
    admitted = {AIRPLAY_ORIGIN + session_id + suffix for suffix in (".ts", ".flv")}
    if not isinstance(url, str) or url not in admitted:
        reject("airplay_url_invalid")
    return {"session_id": session_id, "url": url}


def airplay_open_parameters(session_id: str, url: str) -> dict[str, Any]:
    """Open the exact admitted media through Kodi's supported playlist properties."""
    request = airplay_request(session_id, url)
    return {
        "item": {"file": request["url"].rsplit(".", 1)[0] + ".m3u"},
        "options": {"repeat": "off"},
    }


def _has_native_video(properties: Any) -> bool:
    """Require native video properties before reporting that mirroring is playing."""
    if not isinstance(properties, dict):
        return False
    stream = properties.get("currentvideostream")
    if not isinstance(stream, dict) or stream.get("codec") not in ("h264", "avc1"):
        return False
    if any(
        type(value) is not int or value <= 0
        for value in (stream.get("width"), stream.get("height"))
    ):
        return False
    speed = properties.get("speed")
    return type(speed) in (int, float) and math.isfinite(speed) and speed >= 0


class AirplayIntent:
    """Use shared media and power authority with a distinct AirPlay owner."""

    def _airplay_matches(self, session_id: str, lease: str) -> bool:
        return bool(
            self.record
            and self.record["owner"] == "airplay"
            and self.record["lease"] == lease
            and self.record["request"]["session_id"] == session_id
            and self.record["phase"] != "cancelled"
        )

    def _require_airplay(self, session_id: str, lease: str, deadline: float) -> None:
        remaining(deadline)
        if not self.ready() or not self._airplay_matches(session_id, lease):
            reject("media_intent_changed")

    def _fence_pending_gallery(self) -> None:
        """Allow subclasses to fence picture admission without native I/O."""

    def _initial_baseline(self, deadline: float, *, running: bool = True) -> str | None:
        """Default admission keeps the established strict video identity guard."""
        return self._native_hash(deadline, running=running)

    def _before_video_open(self, deadline: float) -> None:
        """Allow a handoff after preparation, under shared actor authority."""

    def reserve_airplay(self, session_id: str, url: str) -> str:
        """Fence older media immediately, before any background power or native read."""
        request = airplay_request(session_id, url)
        if not self.ready():
            reject("backend_not_ready")
        preparation = self.fireplace_identity()
        with self.lock:
            if not self.ready():
                reject("backend_not_ready")
            if self.record and self.record.get("request") == request:
                reject("airplay_session_replayed")
            self._fence_pending_gallery()
            previous = None
            if self.record and self.record["owner"] == "cast":
                previous = CastRequest(**self.record["request"])
            deliveries = self._deliveries()
            lease = str(uuid4())
            self.record = {
                "version": self.state_version,
                "owner": "airplay",
                "lease": lease,
                "request": request,
                "revision": "unobserved",
                "baseline": None,
                "phase": "reserved",
                "hashes": [],
                "ended_hash": None,
                "deliveries": deliveries,
            }
            self._airplay_admissions = {lease: (preparation, previous)}
            self._airplay_controls = {}
            self._save()
            return lease

    def _claim_airplay(self, session_id: str, lease: str, deadline: float) -> tuple:
        with self.lock:
            self._require_airplay(session_id, lease, deadline)
            if self.record["phase"] != "reserved":
                reject("airplay_already_dispatched")
            admission = self._airplay_admissions.get(lease, (None, None))
        power = self._explicit_snapshot(deadline)
        if power.target is False or power.error is not None:
            reject("power_not_ready")
        baseline = self._initial_baseline(deadline, running=power.kodi_on)
        with self.lock:
            self._require_airplay(session_id, lease, deadline)
            if self.record["phase"] != "reserved":
                reject("airplay_already_dispatched")
            self.record.update(
                revision=power.revision, baseline=baseline, phase="claimed"
            )
            self._save()
        return admission

    def _may_wake_airplay(self, session_id: str, lease: str, deadline: float) -> bool:
        with self.lock:
            self._require_airplay(session_id, lease, deadline)
            power = self._power(deadline)
            self._baseline(power, deadline)
            return True

    def activate_airplay(self, session_id: str, lease: str, deadline: float) -> None:
        """Prepare one explicit session, then revalidate immediately before Open."""
        preparation, previous = self._claim_airplay(session_id, lease, deadline)
        self.cancel_fireplace(preparation)
        if previous is not None and self.cancel_cast is not None:
            self.cancel_cast(previous)
        with self.lock:
            self._require_airplay(session_id, lease, deadline)
            power = self._power(deadline)
            self._baseline(power, deadline)
        if not power.ready:
            power = self.power.wake_if_current(
                power.revision,
                deadline,
                may_dispatch=lambda: self._may_wake_airplay(
                    session_id, lease, deadline
                ),
            )
        with self.lock:
            self._require_airplay(session_id, lease, deadline)
            self.record.update(revision=power.revision, phase="ready")
            self._save()
            self._open_airplay(session_id, lease, deadline)

    def _airplay_inputstream_details(self, deadline: float) -> Any:
        return self.raw_rpc(
            "Addons.GetAddonDetails",
            {
                "addonid": AIRPLAY_INPUTSTREAM,
                "properties": ["enabled", "version", "path", "broken", "dependencies"],
            },
            deadline,
        )

    def _airplay_inputstream_guard(
        self, session_id: str, lease: str, deadline: float
    ) -> None:
        self._require_airplay(session_id, lease, deadline)
        power = self._power(deadline)
        if not power.ready:
            reject("power_not_ready")
        self._baseline(power, deadline)

    def _ensure_airplay_inputstream(
        self, session_id: str, lease: str, deadline: float
    ) -> None:
        """Enable only the installed private consumer after ordinary Kodi startup."""
        enabled = _inputstream_enabled(self._airplay_inputstream_details(deadline))

        def guard() -> None:
            self._airplay_inputstream_guard(session_id, lease, deadline)

        if settle_airplay_inputstream_prompt(self.raw_rpc, deadline, guard):
            enabled = _inputstream_enabled(self._airplay_inputstream_details(deadline))
        if enabled:
            return
        guard()
        result = self.raw_rpc(
            "Addons.SetAddonEnabled",
            {"addonid": AIRPLAY_INPUTSTREAM, "enabled": True},
            deadline,
        )
        guard()
        if result != "OK" or not _inputstream_enabled(
            self._airplay_inputstream_details(deadline)
        ):
            reject("airplay_inputstream_enable_failed")

    def _open_airplay(self, session_id: str, lease: str, deadline: float) -> None:
        self._require_airplay(session_id, lease, deadline)
        power = self._power(deadline)
        if not power.ready or self.record["phase"] != "ready":
            reject("power_not_ready")
        self._baseline(power, deadline)
        request = self.record["request"]
        if request["url"].endswith(".flv"):
            self._ensure_airplay_inputstream(session_id, lease, deadline)
        self._require_airplay(session_id, lease, deadline)
        power = self._power(deadline)
        if not power.ready:
            reject("power_not_ready")
        self._baseline(power, deadline)
        self._before_video_open(deadline)
        self.record.update(phase="opening", hashes=[digest(request["url"])])
        self._remember_delivery(
            "airplay", request, lease, power.revision, self.record["hashes"]
        )
        self._dispatch_video_open(
            airplay_open_parameters(session_id, request["url"]), deadline, lease
        )

    def cancel_airplay(self, session_id: str, lease: str) -> None:
        """Revoke a pending or delivered session without dispatching native actors."""
        with self.lock:
            if self._airplay_matches(session_id, lease):
                self._cancel_retained_owner()
            getattr(self, "_airplay_admissions", {}).pop(lease, None)
            self._airplay_controls.pop(lease, None)

    def _airplay_delivery(self, session_id: str, lease: str) -> dict[str, Any] | None:
        return next(
            (
                row
                for row in self._deliveries()
                if row["owner"] == "airplay"
                and row["lease"] == lease
                and row["request"]["session_id"] == session_id
            ),
            None,
        )

    def _record_airplay_match(self, row: dict[str, Any], actual: str) -> None:
        """Persist this observation while retaining every outstanding Stop."""
        row.update(matched=True, phase="observed")
        self.record["deliveries"] = [
            item
            for item in self._deliveries()
            if item is row
            or not item["matched"]
            or actual in item["hashes"]
            or item["phase"] == "stopping"
        ]
        self._save()

    def _observe_airplay_file(
        self, session_id: str, lease: str, actual: str | None
    ) -> str:
        row = self._airplay_delivery(session_id, lease)
        if row is None:
            reject("media_intent_changed")
        if row["phase"] == "stopping":
            self.observe_native_file(actual)
            if row["phase"] == "stopping":
                return "pending"
            self.cancel_airplay(session_id, lease)
            return "cancelled"
        if actual in row["hashes"]:
            if not row["matched"]:
                self._record_airplay_match(row, actual)
            return "playing"
        if row["matched"] or (actual is not None and actual != self.record["baseline"]):
            self.cancel_airplay(session_id, lease)
            return "cancelled"
        return "pending"

    def observe_airplay(self, session_id: str, lease: str, deadline: float) -> str:
        """Read only while the caller polls its active session; never reopen media."""
        with self.lock:
            self._require_airplay(session_id, lease, deadline)
            if self.record["phase"] == "reserved":
                return "pending"
            power = self._power(deadline)
            if self.record["phase"] != "opening" or not power.ready:
                return "pending"
            state = self._observe_airplay_file(
                session_id, lease, self._native_hash(deadline)
            )
            if state != "playing":
                return state
            properties = self.raw_rpc(
                "Player.GetProperties",
                {"playerid": 1, "properties": ["speed", "currentvideostream"]},
                deadline,
            )
            if not _has_native_video(properties):
                return "pending"
            return self._apply_airplay_control(session_id, lease, deadline)

    def control_airplay(
        self, session_id: str, lease: str, operation: str, deadline: float
    ) -> str:
        """Retain the latest pause/resume until this exact native URL is available."""
        if operation not in {"pause", "resume"}:
            reject("airplay_operation_invalid")
        with self.lock:
            self._require_airplay(session_id, lease, deadline)
            self._airplay_controls[lease] = operation
            if self.record["phase"] != "opening":
                return "pending"
            power = self._power(deadline)
            if not power.ready:
                return "pending"
            state = self._observe_airplay_file(
                session_id, lease, self._native_hash(deadline)
            )
            if state == "cancelled":
                reject("native_owner_changed")
            if state != "playing":
                return state
            return self._apply_airplay_control(session_id, lease, deadline)

    def _apply_airplay_control(
        self, session_id: str, lease: str, deadline: float
    ) -> str:
        """Dispatch one retained control only under the caller's shared actor lock."""
        operation = self._airplay_controls.get(lease)
        if operation is None:
            return "playing"
        self._require_airplay(session_id, lease, deadline)
        if not self._power(deadline).ready:
            return "pending"
        expected = digest(self.record["request"]["url"])
        if self._native_hash(deadline) != expected:
            reject("native_owner_changed")
        self._power(deadline)
        if self._native_hash(deadline) != expected:
            reject("native_owner_changed")
        self.raw_rpc(
            "Player.PlayPause",
            {"playerid": 1, "play": operation == "resume"},
            deadline,
        )
        self._airplay_controls.pop(lease, None)
        return "playing"

    def settle_airplay(self, session_id: str, lease: str, deadline: float) -> str:
        """Stop only a dispatched URL from this session, even after newer admission."""
        canonical_uuid(lease)
        remaining(deadline)
        with self.lock:
            if not self.ready():
                reject("backend_not_ready")
            return self._settle_video_delivery(
                self._airplay_delivery(session_id, lease), deadline
            )
