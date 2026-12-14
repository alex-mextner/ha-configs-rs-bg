# Copyright (c) 2026 alex-mextner
"""Legacy repeat migration must not stop a recording before listener readiness."""

from __future__ import annotations

import json
import unittest
from typing import Any
from unittest.mock import patch

import test_listener_readiness as readiness


class LegacyReadinessTests(unittest.TestCase):
    """Compose the actual endpoint/controller/addon fixture without duplicating it."""

    def legacy(self) -> Any:
        fixture = readiness.ListenerReadinessTests("runTest")
        fixture.setUp()
        self.addCleanup(fixture.tearDown)
        fixture.install_listener()
        fixture.controller._owner._repeat_mode = "one"
        fixture.controller.start("saved-legacy-owner")
        self.assertEqual(
            json.loads((fixture.root / "fireplace-owner.json").read_text())[
                "repeat_mode"
            ],
            "one",
        )
        fixture.controller._owner._repeat_mode = "off"
        fixture.calls.clear()
        return fixture

    def test_unavailable_listener_preserves_saved_legacy_owner_before_any_mutation(
        self,
    ) -> None:
        for failure in ("absent", "read_timeout"):
            with self.subTest(failure=failure):
                fixture = self.legacy()
                original_file = fixture.kodi.file
                original_receipt = (fixture.root / "fireplace-owner.json").read_bytes()
                if failure == "absent":
                    fixture.monitor = None
                    with self.assertRaises(fixture.module.FireplaceError):
                        fixture.controller.next("listener-absent")
                else:
                    error = fixture.module._fireplace_module.RpcTransportError(
                        "rpc_transport_unconfirmed"
                    )
                    with (
                        patch.object(
                            fixture.endpoint._readiness, "rpc", side_effect=error
                        ),
                        self.assertRaises(fixture.module.FireplaceError),
                    ):
                        fixture.controller.next("listener-read-timeout")
                self.assertEqual(fixture.kodi.file, original_file)
                self.assertEqual(fixture.kodi.repeat, "one")
                self.assertEqual(
                    (fixture.root / "fireplace-owner.json").read_bytes(),
                    original_receipt,
                )
                self.assertEqual(
                    [
                        method
                        for method, _ in fixture.calls
                        if method in {"Player.Stop", "Player.SetRepeat", "Player.Open"}
                    ],
                    [],
                )

    def test_available_listener_migrates_legacy_with_real_ack_and_one_open(
        self,
    ) -> None:
        fixture = self.legacy()
        fixture.received.clear()
        original = fixture.endpoint._rpc

        def transport(method, params, *, timeout) -> dict[str, Any]:
            response = original(method, params, timeout=timeout)
            if method == "Player.Stop":
                fixture.listener.onPlayBackStopped()
            return response

        fixture.endpoint._rpc = transport
        proof = fixture.controller.next("upgrade-legacy")
        self.assertEqual(proof["state"], "playing")
        self.assertEqual(fixture.kodi.repeat, "off")
        self.assertEqual(sum(method == "Player.Open" for method, _ in fixture.calls), 1)
        acknowledgements = [
            value
            for value in fixture.received
            if value.get("action") == "listener_ready"
        ]
        self.assertEqual(len(acknowledgements), 2)
        self.assertNotEqual(
            acknowledgements[0]["challenge"], acknowledgements[1]["challenge"]
        )
        fixture.controller._drain_events()
        self.assertTrue(fixture.controller._active["autoplay_armed"])
