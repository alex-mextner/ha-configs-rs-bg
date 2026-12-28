# Copyright (c) 2026 alex-mextner
"""Explicit HA refresh waits for new native evidence without making GET block."""

from __future__ import annotations

import importlib.util
import threading
import time
from datetime import UTC, datetime, timedelta
from typing import Any

import test_rotation as fixtures
from test_source_admission import approved_source


class FreshStatusTests(fixtures.FixtureBase):
    """Use the actual endpoint, observer thread and ownership controller."""

    def setUp(self) -> None:
        super().setUp()
        spec = importlib.util.spec_from_file_location(
            "fresh_status_endpoints",
            fixtures.ROOT / "scripts/host/ha_host_fireplace.py",
        )
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.controller = fixtures.fireplace.FireplaceController(
            self.kodi.rpc,
            self.root / "owner.json",
            sources=[approved_source(self.root)],
            auto_monitor=False,
            operation_timeout=1,
            poll_interval=0.001,
            progress_interval=0.002,
            chooser=lambda _items: None,
        )
        self.controllers.append(self.controller)
        self.endpoint = self.module.FireplaceEndpoints(
            lambda *_args: None, self.root, ValueError
        )
        self.endpoint._controller = self.controller

    def playing_stale(self) -> None:
        self.controller.start("ha-start")
        snapshot = self.controller.status()
        snapshot["observed_at"] = (
            datetime.now(UTC) - timedelta(seconds=6.9)
        ).isoformat()
        self.controller._publish(snapshot)
        self.assertEqual(self.controller.status()["error"], "stale_observation")
        self.controller._auto_monitor = True

    def block_read(self) -> tuple[threading.Event, threading.Event]:
        entered, release = threading.Event(), threading.Event()
        original = self.controller._rpc

        def rpc(method, params, deadline) -> Any:
            if method == "Player.GetProperties":
                entered.set()
                release.wait(3)
            return original(method, params, deadline)

        self.controller._rpc = rpc
        self.addCleanup(release.set)
        return entered, release

    def test_explicit_status_returns_new_native_proof_for_the_same_ha_refresh(
        self,
    ) -> None:
        self.playing_stale()
        before = datetime.now(UTC)
        mutations = [
            call
            for call in self.kodi.calls
            if call[0] in {"Player.Open", "Player.Stop", "Player.SetRepeat"}
        ]
        proof = self.endpoint.command({"action": "status"})
        self.assertEqual(proof["state"], "playing")
        self.assertTrue(
            proof["progressing"] and proof["file_matches"] and proof["owned"]
        )
        self.assertGreaterEqual(datetime.fromisoformat(proof["observed_at"]), before)
        self.assertEqual(proof["request_id"], "ha-start")
        self.assertEqual(
            [
                call
                for call in self.kodi.calls
                if call[0] in {"Player.Open", "Player.Stop", "Player.SetRepeat"}
            ],
            mutations,
        )

    def test_get_stays_nonblocking_while_the_observer_waits_on_native_io(self) -> None:
        self.playing_stale()
        entered, release = self.block_read()
        try:
            started = time.monotonic()
            proof = self.endpoint.status()
            self.assertLess(time.monotonic() - started, 0.2)
            self.assertEqual(proof["state"], "unknown")
            self.assertTrue(entered.wait(0.5))
        finally:
            release.set()

    def test_explicit_status_times_out_with_no_playback_claim_and_no_periodic_poll(
        self,
    ) -> None:
        self.playing_stale()
        entered, release = self.block_read()
        try:
            started = time.monotonic()
            proof = self.endpoint.command({"action": "status"})
            elapsed = time.monotonic() - started
            self.assertTrue(entered.is_set())
            self.assertGreaterEqual(elapsed, 1.9)
            self.assertLess(elapsed, 2.3)
            self.assertEqual(proof["state"], "unknown")
            self.assertFalse(proof["progressing"])
            self.assertEqual(proof["error"], "observation_pending")
        finally:
            release.set()
        self.assertEqual(
            self.controller._reconciliation_wait(proof, None), (None, None)
        )

    def test_power_off_while_refresh_waits_never_returns_old_playing_proof(
        self,
    ) -> None:
        self.playing_stale()
        entered, release = self.block_read()
        result, errors = [], []

        def refresh() -> None:
            try:
                result.append(self.endpoint.command({"action": "status"}))
            except Exception as error:  # noqa: BLE001 - surface worker failures in the test thread.
                errors.append(error)

        worker = threading.Thread(target=refresh)
        worker.start()
        try:
            self.assertTrue(entered.wait(0.5))
            self.controller.fence_for_power()
        finally:
            release.set()
            worker.join(2.5)
        self.assertFalse(worker.is_alive())
        self.assertEqual(errors, [])
        self.assertFalse(result[0]["progressing"])
        self.assertNotEqual(result[0]["state"], "playing")
        self.assertEqual(sum(call[0] == "Player.Open" for call in self.kodi.calls), 1)

    def test_idle_status_and_invalid_status_do_not_access_kodi(self) -> None:
        self.assertEqual(self.endpoint.command({"action": "status"})["state"], "idle")
        self.assertEqual(self.kodi.calls, [])
        with self.assertRaisesRegex(ValueError, "invalid_fireplace_action"):
            self.endpoint.command({"action": "status", "timeout": 100})
        self.assertEqual(self.kodi.calls, [])
