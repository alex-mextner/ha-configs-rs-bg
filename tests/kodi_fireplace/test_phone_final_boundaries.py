# Copyright (C) 2026 alex-mextner
"""Reproduce the remaining phone review boundaries with real coordinator state."""

from __future__ import annotations

import ast
import json
import sys
import tempfile
import threading
import time
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock, patch
from uuid import uuid4

HOST = Path(__file__).resolve().parents[2] / "scripts/host"
sys.path.insert(0, str(HOST))
import ha_host_media_intent as intent  # noqa: E402 - standalone discovery
import ha_youtube_cast as cast  # noqa: E402 - standalone discovery
import ha_youtube_cast_backend as backend  # noqa: E402 - standalone discovery
import ha_youtube_cast_bridge as bridge  # noqa: E402 - standalone discovery
import ha_youtube_cast_service as service  # noqa: E402 - verified test wheel
from test_airplay_coordinator import (  # noqa: E402 - transport fixture only
    AirplayNative,
)
from test_phone_coordinator import Power  # noqa: E402 - power fixture only


class DelayedNative(AirplayNative):
    """Acknowledge Open while its asynchronous native player remains absent."""

    hold_open = False

    def rpc(self, method, params, deadline) -> Any:
        if method == "Player.Open" and self.hold_open:
            self.calls.append((method, params))
            return "OK"
        return super().rpc(method, params, deadline)


class FinalCoordinatorBoundaries(unittest.TestCase):
    """Uncertainty survives until a native shutdown proof or exact owned outcome."""

    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="phone-final-boundary-")
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / "media-intent.json"
        self.power, self.native = Power(), DelayedNative()
        self.power.value = replace(
            self.power.value, display_on=True, kodi_on=True, last_on=True
        )
        self.coordinator = self.make()
        self.deadline = time.monotonic() + 30

    def make(self, path: Path | None = None) -> intent.MediaIntentCoordinator:
        return intent.MediaIntentCoordinator(
            path or self.path,
            self.power,
            self.native.rpc,
            fireplace_identity=lambda: "prepared",
            cancel_fireplace=lambda _identity: None,
        )

    def open_cast(
        self, coordinator: intent.MediaIntentCoordinator | None = None
    ) -> tuple[cast.CastRequest, str]:
        coordinator = coordinator or self.coordinator
        request = cast.CastRequest(
            str(uuid4()), str(uuid4()), "c" * 64, "L_LUpnjgPso", 0.0
        )
        lease = coordinator.claim(request, self.deadline)
        coordinator.wake(request, lease, self.deadline)
        coordinator.mutate(
            request,
            lease,
            None,
            "Player.Open",
            {"item": {"file": backend.adapter_url(request.request_id)}},
            deadline=self.deadline,
        )
        return request, lease

    def prepend_legacy_unseen_deliveries(self, count: int) -> None:
        """
        Restore pre-upgrade journals that permitted multiple pending Opens.

        Each receipt comes from a real isolated dispatch. Current admission must
        reject a second unseen Open, while old durable journals remain readable.
        """
        receipts = []
        with patch.object(self.native, "hold_open", new=True):
            for _index in range(count):
                old = self.make(self.path.with_name(f"legacy-{uuid4()}.json"))
                self.open_cast(old)
                receipts.extend(old.record["deliveries"])
        self.coordinator.record["deliveries"] = [
            *receipts,
            *self.coordinator.record["deliveries"],
        ]
        self.coordinator._save()
        self.coordinator = self.make()

    def reserve(self) -> tuple[str, str, str]:
        session = "a" * 16
        url = f"http://127.0.0.1:8798/airplay/{session}.ts"
        return session, url, self.coordinator.reserve_airplay(session, url)

    def test_unseen_capacity_recovers_after_confirmed_native_shutdown(self) -> None:
        self.native.hold_open = True
        self.open_cast()
        self.prepend_legacy_unseen_deliveries(intent.MAX_DELIVERIES - 1)
        actors = list(self.native.actors())
        with self.assertRaisesRegex(cast.CastRejected, "video_open_pending"):
            self.open_cast()
        self.assertEqual(self.native.actors(), actors)
        self.coordinator.observe_native_file(None)
        self.assertEqual(
            len(self.coordinator.record["deliveries"]), intent.MAX_DELIVERIES
        )
        self.coordinator = self.make()
        fence = self.coordinator.cancel_media_intent()
        self.assertTrue(self.coordinator.confirm_power_stopped(fence))
        self.assertEqual(self.coordinator.record["deliveries"], [])
        self.native.hold_open = False
        request, _lease = self.open_cast()
        self.assertEqual(self.native.file, backend.adapter_url(request.request_id))

    def test_stale_shutdown_confirmation_keeps_a_newer_human_intent(self) -> None:
        self.native.hold_open = True
        self.open_cast()
        fence = self.coordinator.cancel_media_intent()
        actors = list(self.native.actors())
        with self.assertRaisesRegex(cast.CastRejected, "video_open_pending"):
            self.open_cast()
        newer = cast.CastRequest(**self.coordinator.record["request"])
        lease = self.coordinator.record["lease"]
        before = self.path.read_bytes()
        self.assertFalse(self.coordinator.confirm_power_stopped(fence))
        self.assertEqual(before, self.path.read_bytes())
        self.assertTrue(self.coordinator.current(newer, lease, self.deadline))
        self.assertEqual(len(self.coordinator.record["deliveries"]), 1)
        self.assertEqual(self.native.actors(), actors)

    def test_native_idle_or_newer_playback_does_not_guess_unseen_open_order(
        self,
    ) -> None:
        self.native.hold_open = True
        self.open_cast()
        self.coordinator.observe_native_file(None)
        self.coordinator.observe_native_file(backend.digest("newer-human.mkv"))
        self.assertEqual(len(self.coordinator.record["deliveries"]), 1)
        self.assertFalse(self.coordinator.record["deliveries"][0]["matched"])

    def test_corrupt_state_never_becomes_valid_from_shutdown_confirmation(self) -> None:
        self.path.write_text("{broken")
        self.path.chmod(0o600)
        broken = self.path.read_bytes()
        coordinator = self.make()
        self.assertFalse(coordinator.valid)
        self.assertFalse(
            coordinator.confirm_power_stopped(coordinator.cancel_media_intent())
        )
        self.assertEqual(broken, self.path.read_bytes())

    def test_capacity_diagnostic_is_private_bounded_and_has_no_native_reads(
        self,
    ) -> None:
        self.native.hold_open = True
        self.open_cast()
        self.prepend_legacy_unseen_deliveries(intent.MAX_DELIVERIES - 1)
        self.native.calls.clear()
        self.power.calls.clear()
        status = self.coordinator.delivery_status()
        self.assertTrue(status["blocked"])
        self.assertEqual(status["pending"], intent.MAX_DELIVERIES)
        self.assertEqual(status["limit"], intent.MAX_DELIVERIES)
        self.assertEqual(status["recovery"], "confirmed_kodi_shutdown")
        self.assertNotIn("request", json.dumps(status))
        self.assertEqual(self.native.calls, [])
        self.assertEqual(self.power.calls, [])

    def test_transient_power_error_does_not_report_authority_superseded(self) -> None:
        request, lease = self.open_cast()
        self.power.value = replace(self.power.value, error="temporary_read_failure")
        with self.assertRaisesRegex(cast.CastRejected, "power_observation_unavailable"):
            self.coordinator.current(request, lease, self.deadline)
        self.power.value = replace(self.power.value, error=None)
        self.assertTrue(self.coordinator.current(request, lease, self.deadline))
        self.assertEqual(self.coordinator.record["lease"], lease)
        self.assertEqual([name for name, _ in self.native.actors()], ["Player.Open"])

    def test_pause_before_airplay_open_is_applied_after_exact_native_proof(
        self,
    ) -> None:
        session, _url, lease = self.reserve()
        self.assertEqual(
            self.coordinator.control_airplay(session, lease, "pause", self.deadline),
            "pending",
        )
        self.assertEqual(self.native.actors(), [])
        self.coordinator.activate_airplay(session, lease, self.deadline)
        self.assertEqual(
            self.coordinator.observe_airplay(session, lease, self.deadline), "playing"
        )
        self.assertEqual(
            self.native.actors()[-1],
            ("Player.PlayPause", {"playerid": 1, "play": False}),
        )

    def test_latest_pending_airplay_control_wins_without_replaying_older_pause(
        self,
    ) -> None:
        session, _url, lease = self.reserve()
        self.coordinator.control_airplay(session, lease, "pause", self.deadline)
        self.coordinator.control_airplay(session, lease, "resume", self.deadline)
        self.coordinator.activate_airplay(session, lease, self.deadline)
        self.coordinator.observe_airplay(session, lease, self.deadline)
        controls = [
            params["play"]
            for method, params in self.native.actors()
            if method == "Player.PlayPause"
        ]
        self.assertEqual(controls, [True])

    def test_pause_during_native_open_delay_remains_pending_then_applies(self) -> None:
        session, url, lease = self.reserve()
        self.native.hold_open = True
        self.coordinator.activate_airplay(session, lease, self.deadline)
        self.assertEqual(
            self.coordinator.control_airplay(session, lease, "pause", self.deadline),
            "pending",
        )
        self.native.file = url
        self.coordinator.observe_airplay(session, lease, self.deadline)
        self.assertEqual(
            self.native.actors()[-1],
            ("Player.PlayPause", {"playerid": 1, "play": False}),
        )

    def test_cancelled_pending_pause_cannot_act_on_the_next_session(self) -> None:
        session, _url, lease = self.reserve()
        self.coordinator.control_airplay(session, lease, "pause", self.deadline)
        self.coordinator.cancel_airplay(session, lease)
        other = "b" * 16
        url = f"http://127.0.0.1:8798/airplay/{other}.ts"
        next_lease = self.coordinator.reserve_airplay(other, url)
        self.coordinator.activate_airplay(other, next_lease, self.deadline)
        self.coordinator.observe_airplay(other, next_lease, self.deadline)
        self.assertEqual([name for name, _ in self.native.actors()], ["Player.Open"])


class FinalLogBoundaries(unittest.TestCase):
    """Two short-lived pairing processes may prune the same inactive log."""

    def test_already_deleted_owned_log_is_not_an_owner_failure(self) -> None:
        with tempfile.TemporaryDirectory(prefix="phone-log-race-") as temporary:
            absent = Path(temporary) / "run-20261129T070000Z-gone.log"
            self.assertFalse(service.owned_log(absent))

    def test_prune_survives_concurrent_unlink_during_metadata_read(self) -> None:
        with tempfile.TemporaryDirectory(prefix="phone-log-race-") as temporary:
            directory = Path(temporary)
            old = directory / "run-20261129T070000Z-old.log"
            old.write_text("inactive")
            old.chmod(0o600)
            logger = SimpleNamespace(directory=directory, path=directory / "active.log")
            original = Path.lstat

            def disappear(path) -> Any:
                if path == old:
                    path.unlink(missing_ok=True)
                return original(path)

            with patch.object(Path, "lstat", disappear):
                service.RunLog.prune(logger, None)
            self.assertFalse(old.exists())


class FinalBridgeBoundaries(unittest.TestCase):
    """Slow exact cleanup must not retain the bridge-wide binding lock."""

    def test_stop_fence_releases_binding_lock_before_bounded_native_cleanup(
        self,
    ) -> None:
        entered, release = threading.Event(), threading.Event()
        errors = []

        def cleanup(_deadline) -> None:
            entered.set()
            if not release.wait(3):
                raise TimeoutError

        binding = object.__new__(bridge.PhoneBridge)
        binding.lock = threading.RLock()
        binding.coordinator = SimpleNamespace(admit_fireplace_stop=cleanup)

        def fence() -> None:
            try:
                binding._fence_fireplace_stop()
            except Exception as error:  # noqa: BLE001 - assert worker exceptions in the parent
                errors.append(error)

        worker = threading.Thread(target=fence)
        worker.start()
        try:
            self.assertTrue(entered.wait(2))
            acquired = binding.lock.acquire(timeout=0.2)
            if acquired:
                binding.lock.release()
            self.assertTrue(acquired)
        finally:
            release.set()
            worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(errors, [])


class NativeShutdownEntryBoundaries(unittest.TestCase):
    """Only the existing endpoint's confirmed stopped result retires uncertainty."""

    @staticmethod
    def load(result) -> tuple[Any, SimpleNamespace, SimpleNamespace]:
        source = (HOST / "ha-host-actions.py").read_text()
        function = next(
            node
            for node in ast.parse(source).body
            if isinstance(node, ast.FunctionDef) and node.name == "stop_kodi"
        )
        phone = SimpleNamespace(
            cancel_media_intent=Mock(return_value=("fence", ("delivery",))),
            confirm_power_stopped=Mock(),
        )
        endpoint = SimpleNamespace(
            stop=Mock(return_value=result), cancel_for_power=Mock()
        )
        namespace = {
            "_PHONE": phone,
            "_fireplace_endpoints": endpoint,
            "run": Mock(),
            "kodi_running": Mock(),
            "kodi_jsonrpc_quit": Mock(),
            "KODI_UNIT": "kodi.service",
            "Any": object,
        }
        exec(  # noqa: S102 - exact repository function; external boundaries mocked
            compile(
                ast.Module(body=[function], type_ignores=[]),
                "actual-stop-entry",
                "exec",
            ),
            namespace,
        )
        return namespace["stop_kodi"], phone, endpoint

    def test_only_confirmed_stopped_results_settle_the_exact_phone_fence(self) -> None:
        for state in ("stopped", "not_running"):
            with self.subTest(state=state):
                result = {"ok": True, "kodi": state}
                stop, phone, endpoint = self.load(result)
                self.assertIs(stop(), result)
                endpoint.stop.assert_called_once()
                phone.confirm_power_stopped.assert_called_once_with(
                    phone.cancel_media_intent.return_value
                )

    def test_still_activating_result_preserves_uncertain_delivery(self) -> None:
        result = {"ok": False, "kodi": "activating"}
        stop, phone, _endpoint = self.load(result)
        self.assertIs(stop(), result)
        phone.cancel_media_intent.assert_called_once()
        phone.confirm_power_stopped.assert_not_called()

    def test_core_power_fence_precedes_a_blocked_phone_cancellation(self) -> None:
        stop, phone, endpoint = self.load({"ok": True, "kodi": "stopped"})
        endpoint.cancel_for_power = Mock(return_value=17)
        entered, release = threading.Event(), threading.Event()
        errors = []

        def cancel() -> tuple[str, tuple[str, ...]]:
            entered.set()
            if not release.wait(3):
                raise TimeoutError
            return ("fence", ("delivery",))

        def invoke() -> None:
            try:
                stop()
            except Exception as error:  # noqa: BLE001 - assert worker failure in the caller
                errors.append(error)

        phone.cancel_media_intent.side_effect = cancel
        worker = threading.Thread(target=invoke)
        worker.start()
        try:
            self.assertTrue(entered.wait(2))
            endpoint.cancel_for_power.assert_called_once()
            endpoint.stop.assert_not_called()
        finally:
            release.set()
            worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(errors, [])
