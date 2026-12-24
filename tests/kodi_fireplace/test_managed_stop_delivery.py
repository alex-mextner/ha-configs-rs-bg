# Copyright (C) 2026 alex-mextner
"""Retain uncertain managed video Stops across natural end and reconstruction."""

from __future__ import annotations

import time
import unittest
from contextlib import suppress
from copy import deepcopy
from typing import TYPE_CHECKING, Any
from unittest import mock

import test_native_video_admission as native_fixture
from ha_host_fireplace import FireplaceEndpoints, FireplaceError, RpcNotDispatchedError
from ha_youtube_cast_bridge import PhoneBridge
from test_airplay_coordinator import SESSION, URL
from test_phone_coordinator import backend, cast, intent

if TYPE_CHECKING:
    from collections.abc import Callable


class DeferredStopTransport:
    """Delay one remote Stop independently of its local transport response."""

    def __init__(self, native: Any, outcome: str, malformed: Any = None) -> None:
        self.native = native
        self.outcome = outcome
        self.malformed = malformed
        self.stop_attempts = 0
        self.before_stop: Callable[[], None] | None = None
        self.pending: list[tuple[dict, float]] = []

    def rpc(self, method: str, params: dict, deadline: float) -> Any:
        if method != "Player.Stop" or params.get("playerid") != 1:
            return self.native.rpc(method, params, deadline)
        if self.before_stop is not None:
            self.before_stop()
        self.stop_attempts += 1
        if self.outcome in {"timeout", "ack_late"}:
            self.pending.append((dict(params), deadline))
            if self.outcome == "timeout":
                message = "synthetic response lost before remote Stop execution"
                raise TimeoutError(message)
            return "OK"
        result = self.native.rpc(method, params, deadline)
        return self.malformed if self.outcome == "malformed" else result

    def deliver(self) -> None:
        """Execute a queued command without recovering its original response."""
        for params, deadline in self.pending:
            self.native.rpc("Player.Stop", params, deadline)
        self.pending.clear()


class ManagedStopDeliveryTests(unittest.TestCase):
    """Exercise the actual shared coordinator and owner APIs with fake devices."""

    def fixture(self) -> native_fixture.NativeVideoAdmissionTests:
        fixture = native_fixture.NativeVideoAdmissionTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        return fixture

    @staticmethod
    def open_owner(kind: str, fixture: native_fixture.NativeVideoAdmissionTests) -> str:
        media, scene = fixture.media, fixture.fixture
        if kind == "cast":
            lease = media.claim(scene.request, fixture.deadline)
            scene.cast_open(lease)
            return lease
        if kind == "airplay":
            lease = media.reserve_airplay(SESSION, URL)
            media.activate_airplay(SESSION, lease, fixture.deadline)
            return lease
        media.admit_fireplace("fireplace-start", fixture.deadline)
        file = scene.fireplace_source("fireplace-start")
        media.fireplace_rpc("Player.Open", {"item": {"file": file}}, fixture.deadline)
        return media.record["lease"]

    @staticmethod
    def stop_owner(
        kind: str, fixture: native_fixture.NativeVideoAdmissionTests, lease: str
    ) -> Any:
        if kind == "cast":
            return fixture.media.settle(
                fixture.fixture.request, lease, fixture.deadline
            )
        if kind == "airplay":
            return fixture.media.settle_airplay(SESSION, lease, fixture.deadline)
        return fixture.media.fireplace_rpc(
            "Player.Stop", {"playerid": 1}, fixture.deadline
        )

    def attempt_stop(
        self, kind: str, fixture: native_fixture.NativeVideoAdmissionTests, lease: str
    ) -> None:
        # The response is deliberately unknown; assert its durable effect below.
        with suppress(OSError, cast.CastRejected):
            self.stop_owner(kind, fixture, lease)

    @staticmethod
    def reconstruct(
        fixture: native_fixture.NativeVideoAdmissionTests,
        transport: DeferredStopTransport,
    ) -> None:
        old, scene = fixture.media, fixture.fixture
        restored = intent.MediaIntentCoordinator(
            old.path,
            scene.power,
            transport.rpc,
            fireplace_identity=old.fireplace_identity,
            cancel_fireplace=old.cancel_fireplace,
            fireplace_delivery=old.fireplace_delivery,
        )
        restored.bind_gallery(
            owns_picture_file=lambda file: file in scene.files,
            fence_pending_video=scene.fence,
            yield_to_video=scene.yield_gallery,
        )
        fixture.media = restored
        scene.coordinator = restored

    def assert_replacements_blocked(
        self, fixture: native_fixture.NativeVideoAdmissionTests
    ) -> None:
        before = list(fixture.native.actors())
        lease = fixture.begin("local")
        with self.assertRaisesRegex(cast.CastRejected, "video_open_pending"):
            fixture.api.play_path({"path": str(fixture.video), "lease": lease})
        fixture.fixture.begin_gallery()
        with self.assertRaisesRegex(cast.CastRejected, "video_open_pending"):
            fixture.fixture.gallery_open(fixture.fixture.epoch)
        self.assertEqual(fixture.native.actors(), before)

    def assert_confirmed_shutdown_allows_gallery(
        self, fixture: native_fixture.NativeVideoAdmissionTests
    ) -> None:
        # Production supplies this exact fence only after positive Kodi process absence.
        fence = fixture.media.cancel_media_intent()
        self.assertTrue(fixture.media.confirm_power_stopped(fence))
        fixture.fixture.begin_gallery()
        fixture.fixture.gallery_open(fixture.fixture.epoch)
        self.assertEqual(fixture.native.picture, "/verified/two/one.jpg")

    def test_unknown_stops_survive_natural_end_restart_and_late_execution(self) -> None:
        for kind in ("cast", "airplay", "fireplace"):
            with self.subTest(owner=kind):
                fixture = self.fixture()
                lease = self.open_owner(kind, fixture)
                transport = DeferredStopTransport(fixture.native, "timeout")
                fixture.media.raw_rpc = transport.rpc
                self.attempt_stop(kind, fixture, lease)
                self.assertEqual(transport.stop_attempts, 1)
                self.attempt_stop(kind, fixture, lease)
                self.assertEqual(
                    transport.stop_attempts, 1, "Unknown Stop must not be resent"
                )
                fixture.native.file = (
                    None  # Natural end, not a response to the unknown Stop.
                )
                fixture.media.observe_native_file(None)
                self.reconstruct(fixture, transport)
                self.assertTrue(fixture.media.valid)
                self.assert_replacements_blocked(fixture)
                rows = backend.private_json(fixture.media.path)["deliveries"]
                self.assertTrue(any(row["phase"] == "stopping" for row in rows))
                transport.deliver()
                fixture.media.observe_native_file(None)
                self.assert_replacements_blocked(fixture)
                self.assertEqual(transport.stop_attempts, 1)
                self.assert_confirmed_shutdown_allows_gallery(fixture)

    def test_acknowledged_stops_wait_for_departure_without_resending(self) -> None:
        for kind in ("cast", "airplay", "fireplace"):
            with self.subTest(owner=kind):
                fixture = self.fixture()
                lease = self.open_owner(kind, fixture)
                transport = DeferredStopTransport(fixture.native, "ack_late")
                fixture.media.raw_rpc = transport.rpc
                self.attempt_stop(kind, fixture, lease)
                self.assertEqual(transport.stop_attempts, 1)
                self.assertIsNotNone(fixture.native.file)
                self.attempt_stop(kind, fixture, lease)
                self.assertEqual(transport.stop_attempts, 1)
                self.assert_replacements_blocked(fixture)
                transport.deliver()
                fixture.media.observe_native_file(None)
                fixture.fixture.begin_gallery()
                fixture.fixture.gallery_open(fixture.fixture.epoch)
                self.assertEqual(fixture.native.picture, "/verified/two/one.jpg")

    def test_malformed_stop_results_remain_unknown_after_actual_departure(self) -> None:
        for kind in ("cast", "airplay", "fireplace"):
            for malformed in (None, False, {}):
                with self.subTest(owner=kind, result=malformed):
                    fixture = self.fixture()
                    lease = self.open_owner(kind, fixture)
                    transport = DeferredStopTransport(
                        fixture.native, "malformed", malformed
                    )
                    fixture.media.raw_rpc = transport.rpc
                    self.attempt_stop(kind, fixture, lease)
                    self.assertEqual(transport.stop_attempts, 1)
                    self.assertIsNone(fixture.native.file)
                    fixture.media.observe_native_file(None)
                    self.reconstruct(fixture, transport)
                    self.assertTrue(fixture.media.valid)
                    self.assert_replacements_blocked(fixture)
                    self.assert_confirmed_shutdown_allows_gallery(fixture)

    def test_correlated_fireplace_eof_cannot_settle_an_unknown_stop(self) -> None:
        fixture = self.fixture()
        lease = self.open_owner("fireplace", fixture)
        transport = DeferredStopTransport(fixture.native, "timeout")
        fixture.media.raw_rpc = transport.rpc
        self.attempt_stop("fireplace", fixture, lease)
        self.assertEqual(transport.stop_attempts, 1)
        sources = fixture.media.fireplace_delivery()
        sources[0]["phase"] = "ended"
        fixture.media.fireplace_delivery = lambda: sources
        fixture.native.file = None
        with suppress(cast.CastRejected):
            fixture.media.fireplace_rpc(
                "Player.SetRepeat", {"playerid": 1, "repeat": "off"}, fixture.deadline
            )
        self.reconstruct(fixture, transport)
        self.assertTrue(fixture.media.valid)
        self.assert_replacements_blocked(fixture)
        self.assertEqual(transport.stop_attempts, 1)

    def test_legacy_fireplace_without_shared_journal_persists_stop_before_rpc(
        self,
    ) -> None:
        fixture = self.fixture()
        lease = self.open_owner("fireplace", fixture)
        sources = fixture.media.fireplace_delivery()
        sources[0]["phase"] = "active"
        fixture.media.fireplace_delivery = lambda: sources
        # Model an existing controller whose ownership predates the shared journal.
        fixture.media.path.unlink()
        transport = DeferredStopTransport(fixture.native, "timeout")
        self.reconstruct(fixture, transport)
        self.assertTrue(fixture.media.valid)
        self.assertIsNone(fixture.media.record)

        def assert_durable_before_dispatch() -> None:
            self.assertTrue(
                fixture.media.path.exists(), "Persist before sending legacy Stop"
            )
            rows = backend.private_json(fixture.media.path)["deliveries"]
            self.assertEqual(len(rows), 1)
            row = rows[0]
            self.assertEqual(row["owner"], "fireplace")
            self.assertEqual(row["phase"], "stopping")
            self.assertTrue(row.get("stop_acknowledged") is False)
            self.assertTrue(row["lease"])
            self.assertTrue(row["revision"])

        transport.before_stop = assert_durable_before_dispatch
        self.attempt_stop("fireplace", fixture, lease)
        self.assertEqual(transport.stop_attempts, 1)
        fixture.native.file = None
        sources[0]["phase"] = "ended"
        fixture.media.observe_native_file(None)
        with suppress(cast.CastRejected):
            fixture.media.fireplace_rpc(
                "Player.SetRepeat", {"playerid": 1, "repeat": "off"}, fixture.deadline
            )
        self.reconstruct(fixture, transport)
        self.assertTrue(fixture.media.valid)
        self.assert_replacements_blocked(fixture)
        self.assertEqual(transport.stop_attempts, 1)
        self.assert_confirmed_shutdown_allows_gallery(fixture)

    def test_confirmed_predecessor_stop_reconciles_pending_baseline(self) -> None:
        for owner in ("cast", "airplay", "fireplace"):
            for phase in ("claimed", "ready"):
                with self.subTest(owner=owner, pending_phase=phase):
                    fixture = self.fixture()
                    active = self.open_owner(owner, fixture)
                    fixture.media.observe_native_file(
                        backend.digest(fixture.native.file)
                    )
                    pending = fixture.begin("local")
                    fixture.media.claim_native_video(pending, "local", fixture.deadline)
                    if phase == "ready":
                        fixture.media.wake_native_video(
                            pending, "local", fixture.deadline
                        )
                    transport = DeferredStopTransport(fixture.native, "ack_late")
                    fixture.media.raw_rpc = transport.rpc
                    self.attempt_stop(owner, fixture, active)
                    transport.deliver()
                    if phase == "claimed":
                        fixture.media.observe_native_file(None)
                    fixture.media.wake_native_video(pending, "local", fixture.deadline)
                    fixture.open_ready_local(pending)
                    self.assertEqual(fixture.native.file, str(fixture.video))
                    self.assertEqual(transport.stop_attempts, 1)

    def test_correlated_fireplace_eof_yields_to_pending_native(self) -> None:
        fixture = self.fixture()
        self.open_owner("fireplace", fixture)
        fixture.media.observe_native_file(backend.digest(fixture.native.file))
        pending = fixture.begin("local")
        fixture.media.claim_native_video(pending, "local", fixture.deadline)
        fixture.media.wake_native_video(pending, "local", fixture.deadline)
        previous = deepcopy(fixture.media.fireplace_delivery()[0])
        previous["phase"] = "ended"
        next_file = "/prepared/next-fireplace.mp4"
        child = {
            **previous,
            "request_id": "automatic-child",
            "phase": "opening",
            "file_hash": backend.digest(next_file),
            "open_hash": backend.digest(next_file),
        }
        fixture.media.fireplace_delivery = lambda: [previous, child]
        fixture.native.file = fixture.native.mediapath = None
        before = list(fixture.native.actors())
        with self.assertRaisesRegex(intent.MediaNotDispatched, "media_intent_changed"):
            fixture.media.fireplace_rpc(
                "Player.Open", {"item": {"file": next_file}}, fixture.deadline
            )
        self.assertEqual(fixture.native.actors(), before)
        fixture.open_ready_local(pending)
        self.assertEqual(fixture.native.file, str(fixture.video))

    @staticmethod
    def actual_adapter(
        fixture: native_fixture.NativeVideoAdmissionTests,
    ) -> PhoneBridge:
        """Keep the real deadline classification at the raw adapter and bridge."""

        def transport(method: str, params: dict, **_kwargs: Any) -> dict:
            result = fixture.native.rpc(method, params, time.monotonic() + 5)
            return {"ok": True, "body": {"result": result}}

        endpoints = FireplaceEndpoints(transport, fixture.media.path.parent, ValueError)
        return PhoneBridge(
            {
                "CONFIG_DIR": fixture.media.path.parent,
                "_fireplace_endpoints": endpoints,
                "RpcNotDispatchedError": RpcNotDispatchedError,
                "FireplaceError": FireplaceError,
                "kodi_fireplace": lambda _payload: None,
            }
        )

    def test_stop_deadline_consumed_by_save_restores_exact_prior_receipt(self) -> None:
        for owner in ("cast", "airplay", "fireplace"):
            with self.subTest(owner=owner):
                fixture = self.fixture()
                active = self.open_owner(owner, fixture)
                fixture.media.observe_native_file(backend.digest(fixture.native.file))
                prior = deepcopy(fixture.media.record["deliveries"])
                adapter = self.actual_adapter(fixture)
                fixture.media.raw_rpc = adapter._native_rpc
                original_save = fixture.media._save
                actors = list(fixture.native.actors())
                with mock.patch("ha_host_fireplace.time.monotonic") as clock:
                    clock.return_value = fixture.deadline - 1

                    def expire_after_save(
                        fixture: native_fixture.NativeVideoAdmissionTests = fixture,
                        original_save: Callable[[], None] = original_save,
                    ) -> None:
                        original_save()
                        if any(
                            row["phase"] == "stopping"
                            for row in fixture.media.record["deliveries"]
                        ):
                            clock.return_value = fixture.deadline + 1

                    with (
                        mock.patch.object(
                            fixture.media, "_save", side_effect=expire_after_save
                        ),
                        self.assertRaisesRegex(intent.MediaNotDispatched, "deadline"),
                    ):
                        self.stop_owner(owner, fixture, active)
                self.assertEqual(fixture.native.actors(), actors)
                self.assertEqual(fixture.media.record["deliveries"], prior)
                self.assertEqual(
                    backend.private_json(fixture.media.path)["deliveries"], prior
                )
                self.stop_owner(owner, fixture, active)
                fixture.show_new_gallery()
                self.assertEqual(fixture.native.picture, "/verified/two/one.jpg")

    def test_unsent_guinea_stop_restores_active_cast_without_pending_delivery(
        self,
    ) -> None:
        fixture = self.fixture()
        active = self.open_owner("cast", fixture)
        fixture.media.observe_native_file(backend.digest(fixture.native.file))
        adapter = self.actual_adapter(fixture)
        fixture.media.raw_rpc = adapter._native_rpc
        original_save = fixture.media._save
        before = sum(
            method == "Player.Stop" and params == {"playerid": 1}
            for method, params in fixture.native.calls
        )
        with mock.patch("ha_host_fireplace.time.monotonic") as clock:
            clock.return_value = 100

            def expire_after_save() -> None:
                original_save()
                if any(
                    row["phase"] == "stopping"
                    for row in fixture.media.record["deliveries"]
                ):
                    clock.return_value = 10**6

            with (
                mock.patch.object(
                    fixture.media, "_save", side_effect=expire_after_save
                ),
                self.assertRaisesRegex(intent.MediaNotDispatched, "deadline"),
            ):
                fixture.play_native("guinea", fixture.begin("guinea"))
        self.assertEqual(
            sum(
                method == "Player.Stop" and params == {"playerid": 1}
                for method, params in fixture.native.calls
            ),
            before,
        )
        self.assertTrue(
            fixture.media.current(fixture.fixture.request, active, fixture.deadline)
        )
        self.assertFalse(
            any(row["owner"] == "native" for row in fixture.media.record["deliveries"])
        )
        fixture.show_new_gallery()
        self.assertEqual(fixture.native.picture, "/verified/two/one.jpg")

    def test_late_cleanup_waits_behind_another_unobserved_open(self) -> None:
        for owner in ("cast", "airplay", "fireplace"):
            with self.subTest(owner=owner):
                fixture = self.fixture()
                active = self.open_owner(owner, fixture)
                fixture.media.observe_native_file(backend.digest(fixture.native.file))
                previous = fixture.native.file
                fixture.native.ack_only = True
                with mock.patch("ha_host_native_video.ACTION_TIMEOUT", 0.03):
                    fixture.play_native("local", fixture.begin("local"))
                self.assertEqual(fixture.native.file, previous)
                self.assertFalse(fixture.media.record["deliveries"][-1]["matched"])
                before = list(fixture.native.actors())
                self.attempt_stop(owner, fixture, active)
                self.assertEqual(fixture.native.actors(), before)
                self.assertEqual(fixture.native.file, previous)
                # The acknowledged Open executes after the public API has returned.
                fixture.native.file = fixture.native.mediapath = str(fixture.video)
                fixture.native.ack_only = False
                self.attempt_stop(owner, fixture, active)
                self.assertEqual(fixture.native.file, str(fixture.video))
                self.assertEqual(fixture.native.actors(), before)
                fixture.show_new_gallery()
                self.assertEqual(fixture.native.picture, "/verified/two/one.jpg")

    def test_unsent_confirmation_read_does_not_undo_an_acknowledged_stop(self) -> None:
        fixture = self.fixture()
        active = self.open_owner("cast", fixture)
        fixture.media.observe_native_file(backend.digest(fixture.native.file))
        adapter = self.actual_adapter(fixture)
        stopped = False

        def boundary(method: str, params: dict, deadline: float) -> Any:
            nonlocal stopped
            if method == "Player.GetActivePlayers" and stopped:
                return adapter._native_rpc(method, params, time.monotonic() - 1)
            result = adapter._native_rpc(method, params, deadline)
            if method == "Player.Stop" and params == {"playerid": 1}:
                stopped = True
            return result

        fixture.media.raw_rpc = boundary
        with self.assertRaisesRegex(intent.MediaNotDispatched, "deadline"):
            fixture.play_native("guinea", fixture.begin("guinea"))
        self.assertTrue(stopped)
        self.assertFalse(
            fixture.media.current(fixture.fixture.request, active, fixture.deadline)
        )
        row = backend.private_json(fixture.media.path)["deliveries"][-1]
        self.assertEqual(row["phase"], "stopping")
        self.assertTrue(row["stop_acknowledged"])
        fixture.media.raw_rpc = adapter._native_rpc
        fixture.show_new_gallery()
        self.assertEqual(fixture.native.picture, "/verified/two/one.jpg")
