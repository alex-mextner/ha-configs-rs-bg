# Copyright (C) 2026 alex-mextner
"""Check power authority and service-context correlation without appliance actions."""

from __future__ import annotations

import json
import sys
import time
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import Mock, patch

HOST = Path(__file__).resolve().parents[2] / "scripts/host"
sys.path.insert(0, str(HOST))
import ha_youtube_cast as cast  # noqa: E402 - standalone discovery
import ha_youtube_cast_power as power  # noqa: E402 - standalone discovery


def snapshot(revision="opaque-before", *, on=False, **changes: Any) -> dict[str, Any]:
    return {
        "revision": revision,
        "display": "on" if on else "off",
        "kodi": "on" if on else "off",
        "projector": "on" if on else "off",
        "last_on": on,
        "target": None,
        "error": None,
        **changes,
    }


def result(identity, value=None, *, success=True) -> dict[str, Any]:
    return {"id": identity, "type": "result", "success": success, "result": value}


def changed(revision, context="accepted-context", *, on=True) -> dict[str, Any]:
    return {
        "id": 1,
        "type": "event",
        "event": {
            "variables": {
                "trigger": {
                    "to_state": {
                        "entity_id": "media_player.projector",
                        "attributes": {
                            "power_intent_revision": revision,
                            "last_power_intent": on,
                        },
                        "context": {"id": context},
                    }
                }
            }
        },
    }


class Socket:
    """Retain actual websocket command envelopes, replacing only transport."""

    def __init__(self, events) -> None:
        self.events = iter(events)
        self.sent = []
        self.closed = False

    def recv(self) -> str:
        return json.dumps(next(self.events))

    def send(self, value) -> None:
        self.sent.append(json.loads(value))

    def settimeout(self, value) -> None:
        self.timeout = value

    def close(self) -> None:
        self.closed = True


class PowerAuthorityTests(unittest.TestCase):
    """A newer intent can never be mistaken for the phone's accepted wake."""

    def setUp(self) -> None:
        self.current = snapshot()
        self.http = Mock(side_effect=lambda _deadline: dict(self.current))
        self.socket = Socket([])
        self.connect = Mock(side_effect=lambda _timeout: self.socket)
        self.gate = power.PowerGate(
            "synthetic-private-token", http=self.http, connect=self.connect
        )
        self.deadline = time.monotonic() + 10

    def exchange(self, *events: Any) -> None:
        self.socket = Socket(
            [
                {"type": "auth_required"},
                {"type": "auth_ok"},
                result(1),
                *events,
            ]
        )

    def accepted(self, revision="accepted-opaque") -> None:
        self.current = snapshot(revision, on=True)
        self.exchange(
            changed(revision),
            result(2, {"context": {"id": "accepted-context"}}),
        )

    def test_gallery_admission_reads_only_published_ha_intent(self) -> None:
        with patch.object(self.gate, "_post", return_value="newest-gallery") as post:
            self.assertEqual(self.gate.gallery_request(self.deadline), "newest-gallery")
        post.assert_called_once_with(
            "/api/template",
            {
                "template": "{{ states('input_text.projector_gallery_request') | to_json }}"
            },
            self.deadline,
        )
        self.connect.assert_not_called()
        self.http.assert_not_called()

    def test_unavailable_gallery_intent_fails_closed_without_leaking_response(
        self,
    ) -> None:
        with (
            patch.object(self.gate, "_post", side_effect=OSError("private response")),
            self.assertRaisesRegex(cast.CastRejected, "^gallery_intent_unavailable$"),
        ):
            self.gate.gallery_request(self.deadline)
        for value in (None, {}, "x" * 81):
            with (
                self.subTest(value=value),
                patch.object(self.gate, "_post", return_value=value),
                self.assertRaisesRegex(cast.CastRejected, "gallery_intent_unavailable"),
            ):
                self.gate.gallery_request(self.deadline)

    def test_idle_readiness_does_not_connect_or_read_ha(self) -> None:
        self.assertTrue(self.gate.ready())
        self.connect.assert_not_called()
        self.http.assert_not_called()

    def test_unknown_power_and_missing_revision_fail_closed(self) -> None:
        for changes in (
            {"revision": None},
            {"revision": ""},
            {"display": "unknown"},
            {"kodi": "unavailable"},
            {"projector": "unavailable"},
            {"last_on": 1},
            {"target": "off"},
        ):
            with self.subTest(changes=changes):
                self.current = snapshot(**changes)
                with self.assertRaises(cast.CastRejected):
                    self.gate.snapshot(self.deadline)
        self.connect.assert_not_called()

    def test_guarded_wake_uses_service_and_captures_matching_context_revision(
        self,
    ) -> None:
        self.accepted()
        actual = self.gate.wake_if_current("opaque-before", self.deadline)
        self.assertEqual("accepted-opaque", actual.revision)
        self.assertTrue(actual.ready)
        subscribe, wake = self.socket.sent[1:]
        self.assertEqual("subscribe_trigger", subscribe["type"])
        self.assertEqual("media_player.projector", subscribe["trigger"]["entity_id"])
        self.assertEqual(
            {
                "id": 2,
                "type": "call_service",
                "domain": "ekf_appliances",
                "service": "wake_if_current",
                "service_data": {"expected_revision": "opaque-before"},
                "target": {"entity_id": "media_player.projector"},
                "return_response": False,
            },
            wake,
        )
        self.assertTrue(self.socket.closed)

    def test_context_can_expire_after_cold_start_without_losing_admitted_revision(
        self,
    ) -> None:
        self.accepted()
        self.socket = Socket(
            [
                {"type": "auth_required"},
                {"type": "auth_ok"},
                result(1),
                changed("accepted-opaque"),
                changed("accepted-opaque", "later-feedback"),
                result(2, {"context": {"id": "accepted-context"}}),
            ]
        )
        self.assertEqual(
            "accepted-opaque",
            self.gate.wake_if_current("opaque-before", self.deadline).revision,
        )

    def test_newer_on_or_off_after_acceptance_is_not_adopted(self) -> None:
        for on in (True, False):
            with self.subTest(on=on):
                self.accepted()
                self.current = snapshot("newer-human-intent", on=on)
                with self.assertRaisesRegex(cast.CastRejected, "power_intent_changed"):
                    self.gate.wake_if_current("opaque-before", self.deadline)
                self.assertTrue(self.socket.closed)

    def test_no_matching_context_does_not_infer_a_successful_wake(self) -> None:
        self.current = snapshot("another-opaque", on=True)
        self.exchange(
            changed("another-opaque", "some-other-service"),
            result(2, {"context": {"id": "accepted-context"}}),
        )
        with self.assertRaisesRegex(cast.CastRejected, "wake_unconfirmed"):
            self.gate.wake_if_current("opaque-before", self.deadline)

    def test_ambiguous_matching_revisions_fail_closed(self) -> None:
        self.current = snapshot("second-opaque", on=True)
        self.exchange(
            changed("first-opaque"),
            changed("second-opaque"),
            result(2, {"context": {"id": "accepted-context"}}),
        )
        with self.assertRaisesRegex(cast.CastRejected, "wake_unconfirmed"):
            self.gate.wake_if_current("opaque-before", self.deadline)

    def test_rejected_auth_or_subscription_never_sends_wake(self) -> None:
        variants = (
            [{"type": "auth_required"}, {"type": "auth_invalid"}],
            [{"type": "auth_required"}, {"type": "auth_ok"}, result(1, success=False)],
        )
        for events in variants:
            with self.subTest(events=events):
                self.socket = Socket(events)
                with self.assertRaises(cast.CastRejected):
                    self.gate.wake_if_current("opaque-before", self.deadline)
                self.assertFalse(
                    any(row.get("type") == "call_service" for row in self.socket.sent)
                )
                self.assertTrue(self.socket.closed)

    def test_rejected_service_is_not_retried(self) -> None:
        self.exchange(result(2, success=False))
        with self.assertRaises(cast.CastRejected):
            self.gate.wake_if_current("opaque-before", self.deadline)
        self.assertEqual(
            1, sum(row.get("type") == "call_service" for row in self.socket.sent)
        )

    def test_incomplete_pair_readiness_cannot_authorize_open(self) -> None:
        for changes in (
            {"display": "off"},
            {"kodi": "off"},
            {"last_on": False},
            {"target": True},
            {"error": "timeout"},
        ):
            with self.subTest(changes=changes):
                self.accepted()
                self.current.update(changes)
                with self.assertRaisesRegex(cast.CastRejected, "power_not_ready"):
                    self.gate.wake_if_current("opaque-before", self.deadline)

    def test_expired_deadline_prevents_all_transport(self) -> None:
        with self.assertRaises(cast.CastRejected):
            self.gate.wake_if_current("opaque-before", time.monotonic() - 1)
        self.connect.assert_not_called()
        self.http.assert_not_called()

    def test_service_result_before_trigger_still_correlates_without_second_wake(
        self,
    ) -> None:
        self.current = snapshot("accepted-opaque", on=True)
        self.exchange(
            result(2, {"context": {"id": "accepted-context"}}),
            changed("accepted-opaque"),
        )
        actual = self.gate.wake_if_current("opaque-before", self.deadline)
        self.assertEqual("accepted-opaque", actual.revision)
        self.assertEqual(
            1, sum(row.get("type") == "call_service" for row in self.socket.sent)
        )

    def test_cancel_after_subscribe_prevents_service_dispatch(self) -> None:
        self.exchange()
        with self.assertRaisesRegex(cast.CastRejected, "intent_changed"):
            self.gate.wake_if_current(
                "opaque-before", self.deadline, may_dispatch=lambda: False
            )
        self.assertFalse(
            any(row.get("type") == "call_service" for row in self.socket.sent)
        )

    def test_explicit_refresh_only_publishes_state_then_reads_known_revision(
        self,
    ) -> None:
        refreshed = []

        def refresh(deadline) -> None:
            refreshed.append(deadline)
            self.current = snapshot("startup-published")

        gate = power.PowerGate(
            "synthetic-private-token",
            http=self.http,
            connect=self.connect,
            refresh=refresh,
        )
        self.assertTrue(gate.ready())
        self.assertEqual([], refreshed)
        actual = gate.refresh(self.deadline)
        self.assertEqual("startup-published", actual.revision)
        self.assertEqual(1, len(refreshed))
        self.connect.assert_not_called()

    def test_newer_off_event_cancels_without_waiting_for_service_completion(
        self,
    ) -> None:
        self.exchange(changed("newer-off", "human-context", on=False))
        with self.assertRaisesRegex(cast.CastRejected, "power_intent_changed"):
            self.gate.wake_if_current("opaque-before", self.deadline)
        self.assertTrue(self.socket.closed)
