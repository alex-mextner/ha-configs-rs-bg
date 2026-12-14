# Copyright (C) 2026 alex-mextner
"""Run the actual guinea HA script and REST template through native HA."""

import importlib.util
import json
import tempfile
import unittest
from contextlib import suppress
from copy import deepcopy
from pathlib import Path

import test_living_room_fireplace as fixtures
from homeassistant import loader
from homeassistant.core import Context, HomeAssistant, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import frame
from homeassistant.helpers.script import Script
from homeassistant.helpers.template import Template

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "ambient_order", ROOT / "scripts/host/ha_host_ambient_media.py"
)
ambient = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ambient)


class GuineaPlaybackControls(unittest.IsolatedAsyncioTestCase):
    """Keep power and the existing counter outside the pure ordering operation."""

    async def asyncSetUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.hass = HomeAssistant(self.temp.name)
        loader.async_setup(self.hass)
        frame.async_setup(self.hass)
        self.config = json.loads(
            (ROOT / "scripts/ha/morskie_svinki_na_proektore.json").read_text()
        )
        self.package = fixtures.load_package(ROOT / "packages/ambient_media.yaml")
        self.calls = []
        self.items = [
            {"description": "youtube:source00001\nshows:9"},
            {"description": "youtube:source00002\nshows:0"},
            {"description": "youtube:source00003"},
        ]
        self.failure = False
        for domain, service in [
            ("todo", "get_items"),
            ("rest_command", "host_ambient_media_order"),
            ("script", "projector_start_for_playback"),
            ("kodi", "call_method"),
            ("media_player", "media_stop"),
        ]:
            self.hass.services.async_register(
                domain,
                service,
                self.boundary,
                supports_response=SupportsResponse.OPTIONAL,
            )
        self.hass.states.async_set("media_player.home", "idle")
        self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "on")
        self.script = Script(
            self.hass,
            cv.SCRIPT_SCHEMA(fixtures.short_timeouts(self.config["sequence"])),
            "morskie_svinki_na_proektore",
            "script",
            script_mode="single",
        )

    async def asyncTearDown(self) -> None:
        await self.script.async_stop()
        await self.hass.async_stop()
        self.temp.cleanup()

    async def boundary(self, call) -> dict:
        name = call.domain + "." + call.service
        data = deepcopy(dict(call.data))
        self.calls.append((name, data))
        if name == "todo.get_items":
            self.assertEqual(data["status"], "needs_action")
            return {"todo.morskie_svinki": {"items": deepcopy(self.items)}}
        if name == "rest_command.host_ambient_media_order":
            if self.failure:
                return {"status": 503, "content": {"ok": False}}
            payload = self.package["rest_command"]["host_ambient_media_order"][
                "payload"
            ]
            body = json.loads(
                Template(payload, self.hass).async_render(data, parse_result=False)
            )
            return {
                "status": 200,
                "content": {"ok": True, **ambient.order_request(body)},
            }
        if name == "script.projector_start_for_playback":
            return {"ready": True}
        return {}

    async def test_actual_script_uses_shared_order_before_power_and_preserves_counts(
        self,
    ) -> None:
        original = deepcopy(self.items)
        result = await self.script.async_run({}, context=Context())
        order = result.service_response["order"]
        self.assertEqual(
            {row["id"] for row in order}, {"source00001", "source00002", "source00003"}
        )
        self.assertEqual(self.items, original)
        self.assertEqual(
            [name for name, _ in self.calls[:3]],
            [
                "todo.get_items",
                "rest_command.host_ambient_media_order",
                "script.projector_start_for_playback",
            ],
        )
        playlist = next(
            data
            for name, data in self.calls
            if name == "kodi.call_method" and data["method"] == "Playlist.Add"
        )
        self.assertEqual(
            playlist["item"],
            [
                {"file": "plugin://plugin.video.youtube/play/?video_id=" + row["id"]}
                for row in order
            ],
        )

    async def test_failed_order_and_empty_todo_never_reach_power_or_native_player(
        self,
    ) -> None:
        for empty in (False, True):
            self.calls.clear()
            self.failure = not empty
            if empty:
                self.items = []
            with suppress(HomeAssistantError):
                await self.script.async_run({}, context=Context())
            self.assertEqual(
                [name for name, _ in self.calls],
                ["todo.get_items", "rest_command.host_ambient_media_order"],
            )

    def test_existing_playback_tail_is_retained_exactly(self) -> None:
        old = json.loads(
            (
                ROOT / "tests/fireplace_media/fixtures/guinea-pig-playback-before.json"
            ).read_text()
        )
        self.assertEqual(self.config["sequence"][5:], old["sequence"][2:])
        self.assertEqual(
            {key: value for key, value in self.config.items() if key != "sequence"},
            {key: value for key, value in old.items() if key != "sequence"},
        )
