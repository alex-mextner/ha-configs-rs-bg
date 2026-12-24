# Copyright (C) 2026 alex-mextner
"""Reproduce concrete completed-review races without changing native ownership."""

from __future__ import annotations

import json
import unittest
from typing import Any
from unittest.mock import patch

import test_phone_cast_backend as backend_fixture
import test_phone_final_boundaries as final


class CompletedReviewCoordinatorTests(unittest.TestCase):
    """Use the production coordinator and exact fake native transport."""

    def setUp(self) -> None:
        self.fixture = final.FinalCoordinatorBoundaries("runTest")
        self.fixture.addCleanup = self.addCleanup
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)

    def test_matched_cast_settling_during_shutdown_does_not_strand_uncertain_opens(
        self,
    ) -> None:
        f = self.fixture
        active, lease = f.open_cast()
        f.prepend_legacy_unseen_deliveries(1)
        self.assertTrue(f.coordinator.current(active, lease, f.deadline))
        self.assertEqual(len(f.coordinator.record["deliveries"]), 2)
        fence = f.coordinator.cancel_media_intent()
        self.assertEqual(f.coordinator.settle(active, lease, f.deadline), "stopped")
        self.assertEqual(len(f.coordinator.record["deliveries"]), 1)
        self.assertFalse(f.coordinator.record["deliveries"][0]["matched"])
        calls = list(f.native.calls)
        self.assertTrue(f.coordinator.confirm_power_stopped(fence))
        self.assertEqual(f.coordinator.record["deliveries"], [])
        self.assertEqual(f.native.calls, calls, "Confirmed process death needs no RPC")
        self.assertEqual(f.make().record["deliveries"], [])

    def test_matched_airplay_settling_during_shutdown_does_not_strand_uncertain_opens(
        self,
    ) -> None:
        f = self.fixture
        session, _url, lease = f.reserve()
        f.coordinator.activate_airplay(session, lease, f.deadline)
        f.prepend_legacy_unseen_deliveries(1)
        self.assertEqual(
            f.coordinator.observe_airplay(session, lease, f.deadline), "playing"
        )
        fence = f.coordinator.cancel_media_intent()
        self.assertEqual(
            f.coordinator.settle_airplay(session, lease, f.deadline), "stopped"
        )
        self.assertEqual(len(f.coordinator.record["deliveries"]), 1)
        self.assertTrue(f.coordinator.confirm_power_stopped(fence))
        self.assertEqual(f.make().record["deliveries"], [])

    def test_shutdown_confirmation_never_retires_a_new_airplay_reservation(
        self,
    ) -> None:
        f = self.fixture
        f.native.hold_open = True
        f.open_cast()
        fence = f.coordinator.cancel_media_intent()
        session, _url, lease = f.reserve()
        before = f.path.read_bytes()
        self.assertFalse(f.coordinator.confirm_power_stopped(fence))
        self.assertEqual(f.path.read_bytes(), before)
        self.assertEqual(f.coordinator.record["owner"], "airplay")
        self.assertEqual(f.coordinator.record["lease"], lease)
        self.assertEqual(f.coordinator.record["request"]["session_id"], session)

    def test_shutdown_confirmation_never_retires_a_new_fireplace_admission(
        self,
    ) -> None:
        f = self.fixture
        f.native.hold_open = True
        f.open_cast()
        fence = f.coordinator.cancel_media_intent()
        f.coordinator.admit_fireplace("new-human-fireplace", f.deadline)
        before = f.path.read_bytes()
        self.assertFalse(f.coordinator.confirm_power_stopped(fence))
        self.assertEqual(f.path.read_bytes(), before)
        self.assertEqual(f.coordinator.record["owner"], "fireplace")
        self.assertEqual(
            f.coordinator.record["request"]["request_id"], "new-human-fireplace"
        )

    def test_fresh_foreign_observation_immediately_before_open_is_not_ignored(
        self,
    ) -> None:
        f = self.fixture
        request = final.cast.CastRequest(
            str(final.uuid4()), str(final.uuid4()), "d" * 64, "L_LUpnjgPso", 0.0
        )
        lease = f.coordinator.claim(request, f.deadline)
        f.coordinator.wake(request, lease, f.deadline)
        calls = []
        raw = f.coordinator.raw_rpc

        def human_on_final_read(method, params, deadline) -> Any:
            if method == "Player.GetActivePlayers":
                calls.append(method)
                if len(calls) == 3:
                    f.native.file = "new-human-movie.mkv"
            return raw(method, params, deadline)

        f.coordinator.raw_rpc = human_on_final_read
        f.native.calls.clear()
        with self.assertRaisesRegex(final.cast.CastRejected, "native_owner_changed"):
            f.coordinator.mutate(
                request,
                lease,
                None,
                "Player.Open",
                {"item": {"file": final.backend.adapter_url(request.request_id)}},
                deadline=f.deadline,
            )
        self.assertEqual(len(calls), 3)
        self.assertEqual(f.native.file, "new-human-movie.mkv")
        self.assertEqual(f.native.actors(), [])
        self.assertEqual(f.coordinator.record["deliveries"], [])


class CompletedReviewBackendTests(unittest.TestCase):
    """A failed local retirement stays retryable without reviving a revoked adapter."""

    def setUp(self) -> None:
        self.fixture = backend_fixture.HostBackendTests("runTest")
        self.fixture.addCleanup = self.addCleanup
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)

    def _retirement_outage(self, *, rejected: bool) -> None:
        f = self.fixture
        request = f.activate()
        before = json.loads(json.dumps(f.controller.record))
        disk = (f.state / "playback.json").read_bytes()
        current = f.host.current
        count = []

        def superseded(*_args: Any, **_kwargs: Any) -> bool:
            count.append(True)
            if rejected:
                backend_fixture.cast.reject("intent_changed")
            return False

        f.host.current = superseded
        f.host.file = "new-human-movie.mkv"
        f.host.calls.clear()
        with patch.object(
            f.controller,
            "_save",
            side_effect=OSError("fixture persistence unavailable"),
        ):
            self.assertEqual(f.controller.observe(request).phase, "pending")
        self.assertEqual(count, [True])
        self.assertEqual(f.controller.record, before)
        self.assertEqual((f.state / "playback.json").read_bytes(), disk)
        self.assertEqual(f.actor_calls(), [])
        self.assertEqual(f.controller.observe(request).phase, "superseded")
        self.assertIsNone(f.controller.record["active"])
        self.assertEqual(f.host.file, "new-human-movie.mkv")
        f.host.current = current

    def test_failed_retirement_after_current_false_remains_pending_and_retryable(
        self,
    ) -> None:
        self._retirement_outage(rejected=False)

    def test_failed_retirement_inside_rejection_handler_does_not_escape_observe(
        self,
    ) -> None:
        self._retirement_outage(rejected=True)
