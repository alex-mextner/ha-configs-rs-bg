# Copyright (C) 2026 alex-mextner
"""Require a fresh native callback listener before the one playback dispatch."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import threading
import time
import types
from typing import Any
from unittest.mock import patch

import test_native_events_addon as native
import test_rotation as fixtures
from source_fixtures import reviewed


class ListenerReadinessTests(fixtures.FixtureBase):
    """Exercise the production endpoint, real controller and real native callbacks."""

    def setUp(self) -> None:
        super().setUp()
        path = fixtures.ROOT / "scripts/host/ha_host_fireplace.py"
        spec = importlib.util.spec_from_file_location("readiness_endpoints", path)
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.listener = None
        self.monitor = None
        self.notified = threading.Event()
        self.opened = threading.Event()
        self.failures = []
        self.proofs = []
        self.worker = None
        self.calls = []
        self.received = []
        self.power_allowed = True
        self.on_notify = lambda _params: None
        self.endpoint = self.module.FireplaceEndpoints(
            self.transport, self.root, ValueError
        )

        def admitted(method, params, deadline) -> Any:
            if method == "Player.Open" and not self.power_allowed:
                message = "power_revoked"
                raise self.module.RpcNotDispatchedError(message)
            return self.endpoint.rpc(method, params, deadline)

        self.endpoint.bind_media_rpc(admitted)
        factory = self.module._fireplace_module.FireplaceController
        second = self.root / "second.webm"
        second.write_bytes(b"second distinct fireplace fixture")
        sources = [
            reviewed(
                {
                    "id": "local-room",
                    "kind": "local",
                    "path": str(self.media),
                    "sha256": self.sha,
                    "title": "Real room",
                }
            ),
            reviewed(
                {
                    "id": "second-room",
                    "kind": "local",
                    "path": str(second),
                    "sha256": hashlib.sha256(second.read_bytes()).hexdigest(),
                    "title": "Second room",
                }
            ),
        ]

        def create(rpc, receipt, **options: Any) -> Any:
            return factory(
                rpc,
                receipt,
                sources=sources,
                auto_monitor=False,
                operation_timeout=1,
                progress_interval=0.001,
                poll_interval=0.005,
                **options,
            )

        with patch.object(
            self.module._fireplace_module, "FireplaceController", side_effect=create
        ):
            self.controller = self.endpoint.controller()
        self.controllers.append(self.controller)

    def transport(self, method, params, *, timeout) -> dict[str, Any]:
        self.calls.append((method, dict(params)))
        if method == "JSONRPC.NotifyAll":
            self.notified.set()
            self.on_notify(params)
            if self.monitor is not None:
                self.monitor.onNotification(
                    params["sender"],
                    "Other." + params["message"],
                    json.dumps(params["data"]),
                )
            result = "OK"
        else:
            result = self.kodi.rpc(method, params, time.monotonic() + timeout)
        if method == "Player.Open":
            self.opened.set()
            if self.listener is not None:
                self.listener.file = self.kodi.file
                self.listener.onAVStarted()
        return {"ok": True, "body": {"result": result}}

    def install_listener(self) -> None:
        """Construct the native player first, then announce the fresh listener."""
        path = fixtures.ROOT / "scripts/host/kodi/service.ha.fireplace/service.py"
        spec = importlib.util.spec_from_file_location("readiness_native_service", path)
        service = importlib.util.module_from_spec(spec)
        with patch.dict(
            "sys.modules",
            {"xbmc": types.SimpleNamespace(Player=native.NativePlayer, Monitor=object)},
        ):
            spec.loader.exec_module(service)

        def deliver(value) -> None:
            self.received.append(dict(value))
            if value.get("action") == "listener_ready":
                self.endpoint.command(value)
            else:
                self.endpoint.command({"action": "event", **value})

        self.listener = service.PlaybackEvents(self.root, deliver)
        self.monitor = service.ListenerReadiness(self.root, deliver)
        self.monitor.announce()

    def launch(self, *, automatic=None) -> None:
        def run() -> None:
            try:
                self.proofs.append(
                    self.controller.start(
                        "explicit-fireplace",
                        automatic=automatic,
                        require_owned=automatic is not None,
                    )
                )
            except Exception as error:  # noqa: BLE001 - return worker failures to assertions.
                self.failures.append(error)

        self.worker = threading.Thread(target=run)
        self.worker.start()

    def tearDown(self) -> None:
        if self.worker is not None and self.worker.is_alive():
            self.controller.cancel_preparation(self.controller.preparation_identity())
            self.worker.join(2)
        super().tearDown()

    def assert_no_open(self) -> None:
        self.assertFalse(
            self.opened.is_set(), "Player.Open preceded a fresh native listener"
        )

    def test_delayed_listener_observes_the_only_open_and_arms_from_real_avstart(
        self,
    ) -> None:
        self.launch()
        self.opened.wait(0.08)
        self.assert_no_open()
        self.assertTrue(self.notified.wait(0.2))
        self.install_listener()
        self.worker.join(2)
        self.assertFalse(self.worker.is_alive())
        self.assertEqual(self.failures, [])
        self.assertEqual(sum(method == "Player.Open" for method, _ in self.calls), 1)
        self.controller._drain_events()
        self.assertTrue(self.controller._active["autoplay_armed"])
        self.assertFalse(self.controller._active["native_start_pending"])

    def test_warm_listener_has_no_fixed_delay_and_readiness_is_not_autoplay_proof(
        self,
    ) -> None:
        self.install_listener()
        self.listener.onAVStarted = lambda: None
        started = time.monotonic()
        proof = self.controller.start("warm")
        self.assertLess(time.monotonic() - started, 0.5)
        self.assertTrue(proof["file_matches"])
        self.assertFalse(self.controller._active["autoplay_armed"])
        self.assertEqual(sum(method == "Player.Open" for method, _ in self.calls), 1)

    def test_absent_listener_exhausts_existing_deadline_without_open(self) -> None:
        started = time.monotonic()
        with self.assertRaises(self.module.FireplaceError):
            self.controller.start("absent")
        self.assertLess(time.monotonic() - started, 1.3)
        self.assert_no_open()

    def test_stale_and_malformed_acknowledgements_never_release_the_barrier(
        self,
    ) -> None:
        self.launch()
        self.assertTrue(self.notified.wait(0.3))
        reply = self.endpoint.command(
            {"action": "listener_ready", "challenge": "a" * 32, "listener_id": "b" * 32}
        )
        self.assertFalse(reply["accepted"])
        with self.assertRaises(ValueError):
            self.endpoint.command(
                {
                    "action": "listener_ready",
                    "challenge": "not-a-nonce",
                    "listener_id": "b" * 32,
                }
            )
        self.assert_no_open()
        self.install_listener()
        self.worker.join(2)
        self.assertEqual(self.failures, [])
        self.assertEqual(sum(method == "Player.Open" for method, _ in self.calls), 1)

    def test_cancelled_preparation_during_wait_never_opens(self) -> None:
        self.launch()
        self.assertTrue(self.notified.wait(0.3))
        self.controller.cancel_preparation(self.controller.preparation_identity())
        self.install_listener()
        self.worker.join(2)
        self.assertFalse(self.worker.is_alive())
        self.assertTrue(self.failures)
        self.assert_no_open()

    def test_new_foreign_file_during_readiness_is_preserved(self) -> None:
        self.launch()
        self.assertTrue(self.notified.wait(0.3))
        self.kodi.file, self.kodi.speed = "/private/new-human-film.mkv", 1
        self.install_listener()
        self.worker.join(2)
        self.assertTrue(self.failures)
        self.assert_no_open()
        self.assertEqual(self.kodi.file, "/private/new-human-film.mkv")

    def test_same_file_seek_cancels_automatic_readiness_before_second_open(
        self,
    ) -> None:
        self.install_listener()
        self.controller.start("initial")
        self.controller._drain_events()
        self.assertTrue(self.controller._active["autoplay_armed"])
        initial_file = self.kodi.file
        automatic = self.controller._intent_seq, self.controller._manual_epoch, None
        waiting_monitor, self.monitor = self.monitor, None
        self.notified.clear()
        self.launch(automatic=automatic)
        self.assertTrue(self.notified.wait(0.3))
        self.listener.onPlayBackSeek(60000, 1000)
        waiting_monitor.announce()
        self.worker.join(2)
        self.assertFalse(self.worker.is_alive())
        self.assertTrue(self.failures)
        self.assertEqual(sum(method == "Player.Open" for method, _ in self.calls), 1)
        self.assertEqual(self.kodi.file, initial_file)
        self.assertEqual(self.kodi.speed, 1)

    def test_readiness_read_timeouts_preserve_the_existing_owned_recording(
        self,
    ) -> None:
        self.install_listener()
        self.controller.start("initial-owned")
        original_file = self.kodi.file
        rpc = self.endpoint._readiness.rpc
        for failed_snapshot in (1, 2):
            with self.subTest(failed_snapshot=failed_snapshot):
                snapshots = 0

                def outage(method, params, deadline, *, fail_at=failed_snapshot) -> Any:
                    nonlocal snapshots
                    if method == "Player.GetActivePlayers":
                        snapshots += 1
                        if snapshots == fail_at:
                            message = "rpc_transport_unconfirmed"
                            raise self.module._fireplace_module.RpcTransportError(
                                message
                            )
                    return rpc(method, params, deadline)

                before = len(self.calls)
                with (
                    patch.object(self.endpoint._readiness, "rpc", side_effect=outage),
                    self.assertRaises(self.module.FireplaceError),
                ):
                    self.controller.next(f"readiness-read-outage-{failed_snapshot}")
                self.assertEqual(snapshots, failed_snapshot)
                self.assertEqual(self.kodi.file, original_file)
                self.assertEqual(self.kodi.speed, 1)
                self.assertFalse(
                    [
                        method
                        for method, _ in self.calls[before:]
                        if method in {"Player.Open", "Player.Stop", "Player.SetRepeat"}
                    ]
                )
                self.assertFalse(
                    (self.root / "fireplace-listener-challenge.json").exists()
                )

    def test_power_revocation_after_ready_still_blocks_native_dispatch(self) -> None:
        self.install_listener()
        self.on_notify = lambda _params: setattr(self, "power_allowed", False)
        with self.assertRaises(self.module.FireplaceError):
            self.controller.start("power-revoked")
        self.assertTrue(
            any(value.get("action") == "listener_ready" for value in self.received)
        )
        self.assert_no_open()

    def test_completed_challenge_cannot_be_replayed(self) -> None:
        self.install_listener()
        self.controller.start("completed")
        previous = next(
            value for value in self.received if value.get("action") == "listener_ready"
        )
        self.assertFalse(self.endpoint.command(previous)["accepted"])
        self.assertFalse((self.root / "fireplace-listener-challenge.json").exists())

    def native_players(
        self,
        *,
        background_audio: bool = False,
        player_id: int = 2,
        kind: str = "picture",
    ) -> dict[int, dict[str, Any]]:
        """Model reported playlist IDs independently from each native media type."""
        players = {
            player_id: {
                "file": "/fixture/one-picture.jpg",
                "speed": 1,
                "type": kind,
                "repeat": "off",
            }
        }
        if background_audio:
            players[0] = {
                "file": "/fixture/background.flac",
                "speed": 1,
                "type": "audio",
                "repeat": "off",
            }
        original = self.kodi.rpc
        enumerations = 0

        def rpc(method, params, deadline) -> Any:
            nonlocal enumerations
            if method == "Player.Open":
                players.clear()
            if players and method == "Player.GetActivePlayers":
                enumerations += 1
                values = [
                    {"playerid": ident, "type": value["type"]}
                    for ident, value in players.items()
                ]
                return values if enumerations % 2 else list(reversed(values))
            if params.get("playerid") in players:
                value = players[params["playerid"]]
                if method == "Player.GetItem":
                    return {"item": {"file": value["file"]}}
                if method == "Player.GetProperties":
                    return {"speed": value["speed"], "repeat": value["repeat"]}
            return original(method, params, deadline)

        self.kodi.rpc = rpc
        return players

    def _assert_slideshow_start(self, *, background_audio: bool) -> None:
        self.native_players(background_audio=background_audio)
        self.install_listener()
        proof = self.controller.start("from-slideshow")
        self.assertTrue(proof["file_matches"])
        self.assertEqual(sum(method == "Player.Open" for method, _ in self.calls), 1)
        self.assertTrue(
            any(value.get("action") == "listener_ready" for value in self.received)
        )
        self.assertFalse(any(method == "Player.Stop" for method, _ in self.calls))

    def test_explicit_start_can_replace_a_picture_slideshow(self) -> None:
        self._assert_slideshow_start(background_audio=False)

    def test_slideshow_and_background_audio_are_one_stable_readiness_snapshot(
        self,
    ) -> None:
        self._assert_slideshow_start(background_audio=True)

    def test_new_human_picture_during_readiness_is_preserved(self) -> None:
        players = self.native_players()
        self.install_listener()
        self.on_notify = lambda _params: players[2].update(
            file="/fixture/new-human-picture.jpg"
        )
        with self.assertRaises(self.module.FireplaceError):
            self.controller.start("picture-changed")
        self.assert_no_open()
        self.assertEqual(players[2]["file"], "/fixture/new-human-picture.jpg")
        self.assertFalse(any(method == "Player.Stop" for method, _ in self.calls))

    def test_background_audio_pause_during_readiness_is_preserved(self) -> None:
        players = self.native_players(background_audio=True)
        self.install_listener()
        self.on_notify = lambda _params: players[0].update(speed=0)
        with self.assertRaises(self.module.FireplaceError):
            self.controller.start("soundtrack-paused")
        self.assert_no_open()
        self.assertEqual(players[0]["speed"], 0)
        self.assertFalse(any(method == "Player.Stop" for method, _ in self.calls))

    def _assert_nondefault_player_id_start(self, player_id: int, kind: str) -> None:
        self.native_players(player_id=player_id, kind=kind)
        self.install_listener()
        proof = self.controller.start("nondefault-native-playlist")
        self.assertTrue(proof["file_matches"])
        self.assertEqual(sum(method == "Player.Open" for method, _ in self.calls), 1)

    def test_explicit_start_can_replace_audio_on_playlist_one(self) -> None:
        self._assert_nondefault_player_id_start(1, "audio")

    def test_explicit_start_can_replace_video_on_playlist_zero(self) -> None:
        self._assert_nondefault_player_id_start(0, "video")

    def test_repeat_change_during_next_readiness_preserves_the_old_recording(
        self,
    ) -> None:
        self.install_listener()
        self.controller.start("initial-owned")
        original_file = self.kodi.file
        self.on_notify = lambda _params: setattr(self.kodi, "repeat", "all")
        before = len(self.calls)
        with self.assertRaises(self.module.FireplaceError):
            self.controller.next("human-repeat-during-next")
        self.assertEqual(self.kodi.file, original_file)
        self.assertEqual(self.kodi.speed, 1)
        self.assertEqual(self.kodi.repeat, "all")
        self.assertFalse(
            [
                method
                for method, _ in self.calls[before:]
                if method in {"Player.Open", "Player.Stop", "Player.SetRepeat"}
            ]
        )

    def test_background_audio_repeat_change_during_readiness_is_preserved(
        self,
    ) -> None:
        players = self.native_players(background_audio=True)
        self.install_listener()
        self.on_notify = lambda _params: players[0].update(repeat="all")
        with self.assertRaises(self.module.FireplaceError):
            self.controller.start("soundtrack-repeat-changed")
        self.assert_no_open()
        self.assertEqual(players[0]["repeat"], "all")
        self.assertFalse(any(method == "Player.Stop" for method, _ in self.calls))
