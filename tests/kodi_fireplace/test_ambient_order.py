# Copyright (C) 2026 alex-mextner
"""Exercise the shared household algorithm through the actual host route."""

import http.client
import json
import random
import threading
import unittest
from unittest.mock import patch

import test_manifest_http as fixture

bridge = fixture.bridge
ambient = bridge._ambient


class WeightedOrderControls(unittest.TestCase):
    """The deployed guinea rule favours less-shown content without replacement."""

    def test_rare_recording_wins_more_than_unweighted_shuffle(self) -> None:
        generator = random.Random(1729)  # noqa: S311 - deterministic media sampling
        ids = ["rare", "frequent"]
        first = [
            ambient.weighted_order(
                ids, {"rare": 0, "frequent": 9}, identity=str, draw=generator.random
            )[0]
            for _ in range(1000)
        ]
        # Exact probability is about 0.969; these bounds reject an ordinary shuffle.
        self.assertGreater(first.count("rare"), 940)
        self.assertLess(first.count("rare"), 990)

    def test_identity_deduplication_uses_one_draw_and_keeps_each_item_once(
        self,
    ) -> None:
        calls = []

        def draw() -> float:
            calls.append(True)
            return 0.5

        result = ambient.weighted_order(
            ["a", "a", "b"], {"a": 8, "b": 0}, identity=str, draw=draw
        )
        self.assertEqual(result, ["b", "a"])
        self.assertEqual(len(calls), 2)

    def test_invalid_counts_and_draws_do_not_create_an_order(self) -> None:
        for count in (-1, True, 1.5, "1", ambient.MAX_SHOWS + 1):
            with self.subTest(count=count), self.assertRaises(ValueError):
                ambient.weighted_order(["a"], {"a": count}, identity=str)
        for value in (0, 1, float("nan"), True):
            with self.subTest(draw=value), self.assertRaises(ValueError):
                ambient.weighted_order(
                    ["a"], {}, identity=str, draw=lambda value=value: value
                )

    def test_preference_multiplier_biases_without_forcing_a_hard_priority(self) -> None:
        counts = {"normal": 0, "favorite": 0}
        weights = {"favorite": 2}
        self.assertEqual(
            ambient.weighted_order(
                ["normal", "favorite"],
                counts,
                identity=str,
                multipliers=weights,
                draw=lambda: 0.5,
            ),
            ["favorite", "normal"],
        )
        draws = iter([0.9, 0.1])
        self.assertEqual(
            ambient.weighted_order(
                ["normal", "favorite"],
                counts,
                identity=str,
                multipliers=weights,
                draw=lambda: next(draws),
            ),
            ["normal", "favorite"],
        )
        for value in (0, -1, True, float("inf"), float("nan")):
            with self.subTest(multiplier=value), self.assertRaises(ValueError):
                ambient.weighted_order(
                    ["favorite"], counts, identity=str, multipliers={"favorite": value}
                )


class AmbientOrderHTTP(unittest.TestCase):
    """Use real authenticated dispatch with forbidden actuator callbacks."""

    def setUp(self) -> None:
        self.token = patch.object(bridge.Handler, "token", "ambient-fixture")
        self.token.start()
        self.addCleanup(self.token.stop)
        self.rpc = patch.object(
            bridge, "kodi_jsonrpc", side_effect=AssertionError("No Kodi request")
        )
        self.rpc.start()
        self.addCleanup(self.rpc.stop)
        self.server = bridge.ThreadingHTTPServer(("127.0.0.1", 0), bridge.Handler)
        self.thread = threading.Thread(
            target=lambda: self.server.serve_forever(poll_interval=0.01), daemon=True
        )
        self.thread.start()
        self.addCleanup(self.close)

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def request(self, body, *, token=True, headers=None) -> tuple[int, dict]:
        values = dict(headers or {})
        if token:
            values["X-HA-Host-Token"] = "ambient-fixture"
        client = http.client.HTTPConnection(
            "127.0.0.1", self.server.server_port, timeout=2
        )
        try:
            client.request("POST", "/media/ambient/order", body=body, headers=values)
            response = client.getresponse()
            return response.status, json.loads(response.read())
        finally:
            client.close()

    def test_real_route_returns_weighted_permutation_without_side_effects(self) -> None:
        rows = [
            {"id": "source00001", "n": 9},
            {"id": "source00002", "n": 0},
            {"id": "source00001", "n": 0},
        ]
        with patch.object(ambient.random, "randrange", return_value=50000):
            status, result = self.request(json.dumps({"items": rows}))
        self.assertEqual(status, 200)
        self.assertEqual(
            result,
            {
                "ok": True,
                "protocol": 1,
                "order": [{"id": "source00002", "n": 0}, {"id": "source00001", "n": 9}],
            },
        )

    def test_existing_auth_and_bounded_body_are_checked_before_computation(
        self,
    ) -> None:
        with patch.object(
            ambient, "order_request", wraps=ambient.order_request
        ) as order:
            status, _ = self.request('{"items":[]}', token=False)
            self.assertEqual(status, 403)
            status, _ = self.request(b"{}", headers={"Content-Length": "32769"})
            self.assertEqual(status, 400)
            order.assert_not_called()
        for value in (
            [],
            {"items": [{"id": "bad", "n": 1}]},
            {"items": [{"id": "source00001", "n": True}]},
            {"items": [], "url": "unexpected"},
        ):
            status, result = self.request(json.dumps(value))
            self.assertEqual(status, 400)
            self.assertFalse(result["ok"])
