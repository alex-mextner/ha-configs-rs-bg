# Copyright (C) 2026 alex-mextner
"""Use Home Assistant's existing power authority and correlate its accepted intent."""

from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from urllib.request import ProxyHandler, Request, build_opener

from ha_youtube_cast import CastRejected, reject
from ha_youtube_cast_backend import NoRedirect
from ha_youtube_cast_websocket import available
from ha_youtube_cast_websocket import load as load_websocket

if TYPE_CHECKING:
    from collections.abc import Callable

HA_ORIGIN = "http://127.0.0.1:8123"
HA_WEBSOCKET = "ws://127.0.0.1:8123/api/websocket"
PROJECTOR = "media_player.projector"
MAX_PAYLOAD = 64 * 1024
MAX_EVENTS = 128
MAX_REVISIONS = 32
MAX_TOKEN = 4096
MAX_REVISION = 80
READ_TIMEOUT = 3.0
CONTROL_CHAR_LIMIT = 32
WAKE_CALL_ID = 2
KNOWN_POWER = {"on", "off"}
KNOWN_PLAYER = {"on", "off", "idle", "paused", "playing"}
# A fixed read-only template gets the three entities in one HA event-loop turn.
SNAPSHOT_TEMPLATE = """{{ {
 'revision': state_attr('media_player.projector', 'power_intent_revision'),
 'last_on': state_attr('media_player.projector', 'last_power_intent'),
 'target': state_attr('media_player.projector', 'power_sync_target'),
 'error': state_attr('media_player.projector', 'power_sync_error'),
 'projector': states('media_player.projector'),
 'display': states('binary_sensor.projector_hdmi_connected'),
 'kodi': states('sensor.kodi_service_state')
} | to_json }}"""


def remaining(deadline: float, limit: float | None = None) -> float:
    """Keep transport waits within the admitted monotonic deadline."""
    if isinstance(deadline, bool) or not isinstance(deadline, (int, float)):
        reject("request_deadline")
    duration = deadline - time.monotonic()
    if not math.isfinite(duration) or duration <= 0:
        reject("request_deadline")
    return min(duration, limit) if limit is not None else duration


def revision(value: Any) -> str:
    """Treat the HA token as opaque, without inventing its next counter."""
    if not isinstance(value, str) or not 0 < len(value) <= MAX_REVISION:
        reject("power_revision_invalid")
    if any(ord(char) < CONTROL_CHAR_LIMIT for char in value):
        reject("power_revision_invalid")
    return value


@dataclass(frozen=True)
class PowerSnapshot:
    """One current HA power-pair observation."""

    revision: str
    display_on: bool
    kodi_on: bool
    last_on: bool | None
    target: bool | None
    error: str | None

    @property
    def ready(self) -> bool:
        """Require both actual endpoints and a settled explicit ON intent."""
        return (
            self.display_on
            and self.kodi_on
            and self.last_on is True
            and self.target is None
            and self.error is None
        )


def parse_snapshot(value: Any) -> PowerSnapshot:
    """Reject unavailable or malformed observations instead of authorizing wake."""
    fields = {"revision", "last_on", "target", "error", "projector", "display", "kodi"}
    if not isinstance(value, dict) or set(value) != fields:
        reject("power_state_invalid")
    if (
        value["display"] not in KNOWN_POWER
        or value["kodi"] not in KNOWN_POWER
        or value["projector"] not in KNOWN_PLAYER
        or any(
            value[key] is not None and type(value[key]) is not bool
            for key in ("last_on", "target")
        )
        or (value["error"] is not None and not isinstance(value["error"], str))
    ):
        reject("power_state_invalid")
    return PowerSnapshot(
        revision(value["revision"]),
        value["display"] == "on",
        value["kodi"] == "on",
        value["last_on"],
        value["target"],
        value["error"],
    )


def _connect(timeout: float) -> Any:
    return load_websocket().create_connection(
        HA_WEBSOCKET,
        timeout=timeout,
        enable_multithread=False,
        http_no_proxy=["127.0.0.1"],
    )


def _receive(socket: Any, deadline: float) -> dict[str, Any]:
    socket.settimeout(remaining(deadline))
    raw = socket.recv()
    if not isinstance(raw, str) or len(raw) > MAX_PAYLOAD:
        reject("power_response_invalid")
    value = json.loads(raw)
    if not isinstance(value, dict):
        reject("power_response_invalid")
    return value


def _success(value: dict[str, Any], identity: int) -> Any:
    if (
        value.get("id") != identity
        or value.get("type") != "result"
        or value.get("success") is not True
    ):
        reject("power_service_rejected")
    return value.get("result")


def _event_revision(message: dict[str, Any]) -> tuple[str, str] | None:
    if message.get("id") != 1 or message.get("type") != "event":
        return None
    try:
        state = message["event"]["variables"]["trigger"]["to_state"]
        if state["entity_id"] != PROJECTOR:
            return None
        attributes = state["attributes"]
        if attributes["last_power_intent"] is not True:
            return None
        return revision(attributes["power_intent_revision"]), revision(
            state["context"]["id"]
        )
    except (KeyError, TypeError, CastRejected):
        return None


def _correlated_revision(
    observations: set[tuple[str, str]], context: str | None, before: str
) -> str | None:
    matches = {
        token for token, origin in observations if origin == context and token != before
    }
    if len(matches) > 1:
        reject("wake_unconfirmed")
    return next(iter(matches), None)


def _newer_off(message: dict[str, Any], before: str) -> bool:
    if message.get("id") != 1 or message.get("type") != "event":
        return False
    try:
        state = message["event"]["variables"]["trigger"]["to_state"]
        attrs = state["attributes"]
        return (
            state["entity_id"] == PROJECTOR
            and attrs["last_power_intent"] is False
            and revision(attrs["power_intent_revision"]) != before
        )
    except (KeyError, TypeError, CastRejected):
        return False


def _accepted_revision(socket: Any, before: str, deadline: float) -> str:
    observations: set[tuple[str, str]] = set()
    context = None
    for _ in range(MAX_EVENTS):
        message = _receive(socket, deadline)
        if _newer_off(message, before):
            reject("power_intent_changed")
        event = _event_revision(message)
        if event is not None:
            observations.add(event)
            if len(observations) > MAX_REVISIONS:
                reject("power_response_oversize")
        elif message.get("id") == WAKE_CALL_ID and message.get("type") == "result":
            value = _success(message, WAKE_CALL_ID)
            context = revision(value["context"]["id"])
        matched = _correlated_revision(observations, context, before)
        if matched is not None:
            return matched
    return reject("wake_unconfirmed")


class PowerGate:
    """Read power and request a wake through HA; never call raw host startup."""

    def __init__(
        self,
        token: str,
        *,
        http: Callable[[float], Any] | None = None,
        connect: Callable[[float], Any] | None = None,
        refresh: Callable[[float], None] | None = None,
    ) -> None:
        """Retain private auth and transports without contacting HA."""
        if (
            not isinstance(token, str)
            or not 0 < len(token) <= MAX_TOKEN
            or any(char in token for char in "\r\n")
        ):
            reject("power_auth_invalid")
        self.token = token
        self._read = http or self._read_snapshot
        self._connect = connect or _connect
        self._refresh = refresh or self._refresh_entities
        self.available = connect is not None or available()
        self.opener = build_opener(ProxyHandler({}), NoRedirect())

    def ready(self) -> bool:
        """Check installed transport capability without opening any connection."""
        return self.available

    def _post(self, path: str, payload: dict[str, Any], deadline: float) -> Any:
        request = Request(  # noqa: S310 - fixed local HA origin; all redirects rejected
            HA_ORIGIN + path,
            data=json.dumps(payload).encode(),
            headers={
                "Authorization": "Bearer " + self.token,
                "Content-Type": "application/json",
            },
        )
        with self.opener.open(
            request, timeout=remaining(deadline, READ_TIMEOUT)
        ) as response:
            payload = response.read(MAX_PAYLOAD + 1)
        if len(payload) > MAX_PAYLOAD:
            reject("power_response_oversize")
        return json.loads(payload)

    def _read_snapshot(self, deadline: float) -> Any:
        return self._post("/api/template", {"template": SNAPSHOT_TEMPLATE}, deadline)

    def gallery_request(self, deadline: float) -> str:
        """Read HA's published gallery intent before accepting delayed admission."""
        remaining(deadline)
        try:
            value = self._post(
                "/api/template",
                {
                    "template": (
                        "{{ states('input_text.projector_gallery_request') | to_json }}"
                    )
                },
                deadline,
            )
        except Exception as error:
            message = "gallery_intent_unavailable"
            raise CastRejected(message) from error
        if not isinstance(value, str) or len(value) > MAX_REVISION:
            reject("gallery_intent_unavailable")
        return value

    def _refresh_entities(self, deadline: float) -> None:
        self._post(
            "/api/services/homeassistant/update_entity",
            {"entity_id": PROJECTOR},
            deadline,
        )

    def refresh(self, deadline: float) -> PowerSnapshot:
        """Publish startup attributes only on explicit play, without power intent."""
        remaining(deadline)
        self._refresh(deadline)
        return self.snapshot(deadline)

    def snapshot(self, deadline: float) -> PowerSnapshot:
        """Read one bounded snapshot, retaining only nonsecret power authority."""
        remaining(deadline)
        try:
            return parse_snapshot(self._read(deadline))
        except CastRejected:
            raise
        except Exception as error:  # Keep HA/auth response bodies private.
            reason = "power_unavailable"
            raise CastRejected(reason) from error

    def _authenticate(self, socket: Any, deadline: float) -> None:
        if _receive(socket, deadline).get("type") != "auth_required":
            reject("power_auth_rejected")
        socket.send(json.dumps({"type": "auth", "access_token": self.token}))
        if _receive(socket, deadline).get("type") != "auth_ok":
            reject("power_auth_rejected")

    def _wake(
        self,
        socket: Any,
        before: str,
        deadline: float,
        may_dispatch: Callable[[], bool],
    ) -> str:
        self._authenticate(socket, deadline)
        # Subscribe before the service call: a cold wake can outlive HA's context
        # retention in the latest entity state. Keep only this entity's revision.
        socket.send(
            json.dumps(
                {
                    "id": 1,
                    "type": "subscribe_trigger",
                    "trigger": {"platform": "state", "entity_id": PROJECTOR},
                }
            )
        )
        _success(_receive(socket, deadline), 1)
        if may_dispatch() is not True:
            reject("intent_changed")
        socket.send(
            json.dumps(
                {
                    "id": 2,
                    "type": "call_service",
                    "domain": "ekf_appliances",
                    "service": "wake_if_current",
                    "service_data": {"expected_revision": before},
                    "target": {"entity_id": PROJECTOR},
                    "return_response": False,
                }
            )
        )
        return _accepted_revision(socket, before, deadline)

    def wake_if_current(
        self,
        before: str,
        deadline: float,
        *,
        may_dispatch: Callable[[], bool] = lambda: True,
    ) -> PowerSnapshot:
        """Correlate the accepted revision, then reject every newer power intent."""
        revision(before)
        timeout = remaining(deadline, READ_TIMEOUT)
        socket = None
        try:
            socket = self._connect(timeout)
            accepted = self._wake(socket, before, deadline, may_dispatch)
            value = self.snapshot(deadline)
        except CastRejected:
            raise
        except Exception as error:  # Keep raw websocket/auth errors private.
            reason = "wake_unconfirmed"
            raise CastRejected(reason) from error
        finally:
            if socket is not None:
                socket.close()
        if value.revision != accepted:
            reject("power_intent_changed")
        if not value.ready:
            reject("power_not_ready")
        return value
