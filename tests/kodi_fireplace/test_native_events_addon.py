# Copyright (C) 2026 alex-mextner
"""Exercise real native callback correlation against private receipt fixtures."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import logging
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import test_rotation as fixtures

ROOT = Path(__file__).resolve().parents[2]


class NativePlayer:
    """Expose only the native reads needed by the callback fixture."""

    file = "/media/real-room.webm"
    duration = 3154

    def getPlayingFile(self) -> str:  # noqa: N802
        return self.file

    def getTotalTime(self) -> float:  # noqa: N802
        return self.duration

    def isPlayingVideo(self) -> bool:  # noqa: N802
        return True


def load_service() -> types.ModuleType:
    """Load the exact callback module with only its required Kodi native surface."""
    path = ROOT / "scripts/host/kodi/service.ha.fireplace/service.py"
    spec = importlib.util.spec_from_file_location("native_fireplace_service", path)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(
        sys.modules,
        {"xbmc": types.SimpleNamespace(Player=NativePlayer, Monitor=object)},
    ):
        spec.loader.exec_module(module)
    return module


class CallbackTests(unittest.TestCase):
    """Verify exact callback identities with real private receipt files."""

    def setUp(self) -> None:
        self.module = load_service()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = Path(self.temp.name)
        (self.config / "youtube").mkdir()
        self.sent = []
        self.player = self.module.PlaybackEvents(self.config, self.sent.append)
        self.write_identity("attempt-a")

    def write_identity(self, attempt) -> None:
        identity = {
            "attempt_id": attempt,
            "file_hash": hashlib.sha256(self.player.file.encode()).hexdigest(),
            "native_start_pending": True,
        }
        (self.config / "fireplace-selection.json").write_text(
            json.dumps({"active": identity})
        )
        (self.config / "youtube/current-request.json").write_text(
            json.dumps({"request_id": attempt, "cancelled": False})
        )

    def test_ended_uses_identity_captured_at_native_start_not_new_generation(
        self,
    ) -> None:
        self.player.onAVStarted()
        self.write_identity("attempt-b")
        self.player.onPlayBackEnded()
        self.assertEqual([event["event"] for event in self.sent], ["started", "ended"])
        self.assertEqual(
            [event["attempt_id"] for event in self.sent], ["attempt-a", "attempt-a"]
        )
        self.assertNotIn("/media/", json.dumps(self.sent))

    def test_unrelated_file_never_emits_authorized_eof(self) -> None:
        self.player.file = "/private/other.mkv"
        self.player.onAVStarted()
        self.player.onPlayBackEnded()
        self.assertEqual(self.sent, [])

    def test_manual_replacement_revokes_old_identity(self) -> None:
        self.player.onAVStarted()
        self.player.file = "/private/other.mkv"
        self.player.onAVStarted()
        self.player.onPlayBackEnded()
        self.assertEqual(
            [event["event"] for event in self.sent], ["started", "replaced"]
        )

    def test_stop_and_pause_are_separate_from_natural_end(self) -> None:
        self.player.onAVStarted()
        self.player.onPlayBackPaused()
        self.player.onPlayBackStopped()
        self.player.onPlayBackEnded()
        self.assertEqual(
            [event["event"] for event in self.sent], ["started", "paused", "stopped"]
        )

    def test_zero_speed_preserves_pause_resume_contract(self) -> None:
        self.player.onAVStarted()
        self.player.onPlayBackSpeedChanged(0)
        self.player.onPlayBackResumed()
        self.player.onPlayBackEnded()
        self.assertEqual(
            [event["event"] for event in self.sent],
            ["started", "paused", "resumed", "ended"],
        )

    def test_delivery_uses_existing_same_host_listener_and_private_token(self) -> None:
        (self.config / "token").write_text("test-only-private-token")
        self.player.onAVStarted()
        with patch.object(self.module.http.client, "HTTPConnection") as connection:
            connection.return_value.getresponse.return_value.status = 200
            delivery = self.module.Delivery(self.config, logging.getLogger(__name__))
            delivery.send(self.sent[0])
            delivery.close()
            connection.assert_called_once_with("172.20.0.1", 8787, timeout=3)
            request = connection.return_value.request.call_args
            self.assertEqual(request.args, ("POST", "/kodi/fireplace"))
            self.assertEqual(json.loads(request.kwargs["body"])["event"], "started")
            self.assertEqual(
                request.kwargs["headers"]["X-HA-Host-Token"], "test-only-private-token"
            )
            self.assertFalse(delivery.worker.is_alive())

    def test_duplicate_av_start_with_refined_duration_is_still_the_same_file(
        self,
    ) -> None:
        self.player.onAVStarted()
        self.player.duration = 3154.06725
        self.player.onAVStarted()
        self.player.onPlayBackEnded()
        self.assertEqual([event["event"] for event in self.sent], ["started", "ended"])
        self.assertEqual({event["attempt_id"] for event in self.sent}, {"attempt-a"})

    def test_restarted_listener_cannot_adopt_an_already_armed_receipt(self) -> None:
        path = self.config / "fireplace-selection.json"
        state = json.loads(path.read_text())
        state["active"]["native_start_pending"] = False
        state["active"]["autoplay_armed"] = True
        path.write_text(json.dumps(state))
        self.player.onAVStarted()
        self.player.onPlayBackEnded()
        self.assertEqual(self.sent, [])

    def test_duplicate_callback_with_cancelled_generation_revokes_the_capture(
        self,
    ) -> None:
        self.player.onAVStarted()
        (self.config / "youtube/current-request.json").write_text(
            json.dumps({"request_id": "newer-intent", "cancelled": True})
        )
        self.player.onAVStarted()
        self.player.onPlayBackEnded()
        self.assertEqual(
            [event["event"] for event in self.sent], ["started", "replaced"]
        )


class ListenerProtocolTests(unittest.TestCase):
    """Require fresh nonce files and the exact native notification contract."""

    def setUp(self) -> None:
        self.module = load_service()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = Path(self.temp.name)
        self.sent = []
        self.monitor = self.module.ListenerReadiness(self.config, self.sent.append)
        self.challenge = self.config / "fireplace-listener-challenge.json"

    def probe(self, *, expired: bool = False) -> None:
        now = time.monotonic()
        self.challenge.write_text(
            json.dumps(
                {
                    "version": 1,
                    "challenge": "a" * 32,
                    "issued_monotonic": now - (5 if expired else 0),
                    "deadline_monotonic": now + (-1 if expired else 1),
                }
            )
        )

    def test_cold_listener_responds_once_to_the_current_fresh_probe(self) -> None:
        self.probe()
        self.monitor.announce()
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.sent[0]["action"], "listener_ready")
        self.assertEqual(self.sent[0]["challenge"], "a" * 32)
        self.assertNotIn("event", self.sent[0])

    def test_absent_expired_malformed_or_oversized_probe_never_announces(self) -> None:
        self.monitor.announce()
        self.probe(expired=True)
        self.monitor.announce()
        self.challenge.write_text('{"challenge": "not-complete"}')
        self.monitor.announce()
        self.challenge.write_text("x" * (self.module.READINESS_MAX_BYTES + 1))
        self.monitor.announce()
        self.assertEqual(self.sent, [])

    def test_only_exact_native_message_and_matching_nonce_can_announce(self) -> None:
        self.probe()
        correct = json.dumps({"challenge": "a" * 32})
        self.monitor.onNotification("other", "Other.listener-ready", correct)
        self.monitor.onNotification("ha-fireplace-host", "Other.other", correct)
        self.monitor.onNotification(
            "ha-fireplace-host",
            "Other.listener-ready",
            json.dumps({"challenge": "b" * 32}),
        )
        self.monitor.onNotification("ha-fireplace-host", "Other.listener-ready", "{}")
        self.assertEqual(self.sent, [])
        self.monitor.onNotification(
            "ha-fireplace-host", "Other.listener-ready", correct
        )
        self.assertEqual(len(self.sent), 1)


class NativeCallbackControllerTests(fixtures.FixtureBase):
    """Connect real addon callbacks to the real controller and durable arm state."""

    multi = fixtures.RotationCases.multi

    def test_duplicate_avstart_after_host_ack_keeps_natural_eof_continuation(
        self,
    ) -> None:
        controller = self.multi()
        controller.start("human-command")
        service = load_service()
        delivered = []

        def deliver(event) -> None:
            delivered.append(event["event"])
            controller.native_event(event)
            controller._drain_events()

        player = service.PlaybackEvents(self.root, deliver)
        player.file = self.kodi.file
        player.onAVStarted()
        durable = json.loads(controller._state_path.read_text())
        self.assertTrue(durable["active"]["autoplay_armed"])
        self.assertFalse(durable["active"]["native_start_pending"])
        # Kodi may report AV start again as its stream information is refined.
        player.duration = 3154.06725
        player.onAVStarted()
        self.kodi.file, self.kodi.speed = None, 0
        player.onPlayBackEnded()
        self.assertEqual(sum(call[0] == "Player.Open" for call in self.kodi.calls), 2)
        self.assertEqual(controller.status()["source_id"], "local-1")
        self.assertEqual(delivered, ["started", "ended"])
