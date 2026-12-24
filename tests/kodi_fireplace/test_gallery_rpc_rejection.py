# Copyright (C) 2026 alex-mextner
"""Recognize Kodi's explicit pre-dispatch negative ACK at the actual HTTP edge."""

from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

from test_manifest_http import bridge as host


def rejected(code=-32602, **changes: Any) -> dict:
    return {
        "jsonrpc": "2.0",
        "id": "ha-host-actions",
        "error": {"code": code, "message": "private Kodi detail"},
        **changes,
    }


class KodiNegativeAckTests(unittest.TestCase):
    """Keep the real JSON-RPC construction and response classifier; replace HTTP."""

    def response(self, body, *, status=200, method="Player.Open") -> dict:
        response = MagicMock(status=status)
        response.read.return_value = json.dumps(body).encode()
        response.__enter__.return_value = response
        with patch.object(
            host.urllib.request, "urlopen", return_value=response
        ) as send:
            result = host.kodi_jsonrpc(method, {"item": {"path": "/verified"}})
        request = send.call_args.args[0]
        self.assertEqual(json.loads(request.data)["id"], "ha-host-actions")
        return result

    def test_correlated_core_rejections_are_definitively_not_dispatched(self) -> None:
        for code in (-32700, -32600, -32601, -32602):
            with self.subTest(code=code):
                self.assertTrue(self.response(rejected(code))["not_dispatched"] is True)

    def test_uncorrelated_malformed_execution_errors_and_http_failure_remain_unknown(
        self,
    ) -> None:
        cases = [
            rejected(-32603),
            rejected(-32100),
            rejected(-32099),
            rejected(id=None),
            rejected(id=1),
            rejected(id=True),
            rejected(id="other"),
            rejected(jsonrpc="1.0"),
            rejected(result="OK"),
            rejected(error="bad"),
            rejected(error={"code": -32602.0}),
            rejected(error={"code": False}),
            {},
            None,
        ]
        for body in cases:
            with self.subTest(body=body):
                self.assertNotIn("not_dispatched", self.response(body))
        self.assertNotIn("not_dispatched", self.response(rejected(), status=500))
        self.assertNotIn(
            "not_dispatched", self.response(rejected(), method="Player.Stop")
        )

    def test_real_fireplace_glue_preserves_the_negative_ack_type(self) -> None:
        response = self.response(rejected())
        with tempfile.TemporaryDirectory() as directory:
            endpoints = host._fireplace_http.FireplaceEndpoints(
                lambda *_args, **_kwargs: response, Path(directory), ValueError
            )
            with self.assertRaisesRegex(
                host.RpcNotDispatchedError, "rpc_open_rejected"
            ):
                endpoints.rpc(
                    "Player.Open", {"item": {"file": "/verified"}}, time.monotonic() + 1
                )
            response.pop("not_dispatched")
            with self.assertRaisesRegex(
                host.FireplaceError, "rpc_unavailable"
            ) as caught:
                endpoints.rpc(
                    "Player.Open", {"item": {"file": "/verified"}}, time.monotonic() + 1
                )
            self.assertNotIsInstance(caught.exception, host.RpcNotDispatchedError)
