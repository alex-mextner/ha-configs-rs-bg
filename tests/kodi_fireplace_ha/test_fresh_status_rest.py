# Copyright (c) 2026 alex-mextner
"""Validate the real YAML with HA's native REST schema and HTTP transport."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from aiohttp import web
from homeassistant import loader
from homeassistant.components.rest import create_rest_data_from_config
from homeassistant.components.rest.schema import CONFIG_SCHEMA
from homeassistant.core import HomeAssistant
from homeassistant.helpers import frame
from homeassistant.helpers.template import Template
from test_living_room_fireplace import load_package

ROOT = Path(__file__).resolve().parents[2]


class FreshRestTransportTests(unittest.IsolatedAsyncioTestCase):
    """One explicit sensor refresh must receive the fresh POST response itself."""

    async def test_actual_sensor_uses_bounded_status_post_with_native_ha_transport(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            hass = HomeAssistant(directory)
            loader.async_setup(hass)
            frame.async_setup(hass)
            package = load_package(ROOT / "packages/living_room_fireplace.yaml")
            raw = package["rest"][0]
            config = CONFIG_SCHEMA({"rest": package["rest"]})["rest"][0]
            calls = []

            async def status(request: web.Request) -> web.Response:
                payload = await request.text()
                calls.append((request.method, payload, dict(request.headers)))
                if request.method == "POST" and json.loads(payload) == {
                    "action": "status"
                }:
                    return web.json_response(
                        {
                            "state": "playing",
                            "owned": True,
                            "file_matches": True,
                            "progressing": True,
                            "repeat": "off",
                            "request_id": "ha-current",
                            "observed_at": datetime.now(UTC).isoformat(),
                            "error": None,
                        }
                    )
                return web.json_response(
                    {
                        "state": "unknown",
                        "progressing": False,
                        "error": "stale_observation",
                    }
                )

            app = web.Application()
            app.router.add_route("*", "/kodi/fireplace", status)
            runner = web.AppRunner(app)
            await runner.setup()
            site = web.TCPSite(runner, "127.0.0.1", 0)
            await site.start()
            try:
                port = site._server.sockets[0].getsockname()[1]
                config["resource"] = f"http://127.0.0.1:{port}/kodi/fireplace"
                rest = create_rest_data_from_config(hass, config)
                await rest.async_update()
                self.assertIsNone(rest.last_exception)
                proof = json.loads(rest.data)
                state = Template(raw["sensor"][0]["value_template"], hass).async_render(
                    {"value_json": proof}
                )
                self.assertEqual(state, "playing")
                self.assertTrue(
                    proof["owned"] and proof["file_matches"] and proof["progressing"]
                )
                self.assertEqual(len(calls), 1)
                method, payload, headers = calls[0]
                self.assertEqual(method, "POST")
                self.assertEqual(json.loads(payload), {"action": "status"})
                self.assertEqual(headers["X-HA-Host-Token"], "host_actions_token")
                self.assertEqual(headers["Content-Type"], "application/json")
                self.assertEqual(raw["timeout"], 3)
                self.assertEqual(raw["scan_interval"], 86400)
            finally:
                await runner.cleanup()
                await hass.async_stop(force=True)
