# Copyright (C) 2026 alex-mextner
"""Execute the living-room remote package against real HA script/template helpers."""

from __future__ import annotations

import asyncio
import importlib
import logging
import sys
import tempfile
import time
import unittest
from contextvars import ContextVar
from datetime import timedelta
from itertools import product
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any
from unittest.mock import patch
from uuid import uuid4

import yaml
from homeassistant import loader
from homeassistant.config_entries import ConfigEntries
from homeassistant.core import (
    Context,
    HomeAssistant,
    ServiceCall,
    State,
    SupportsResponse,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import frame, trigger
from homeassistant.helpers.entity_component import EntityComponent
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.script import Script, script_stack_cv
from homeassistant.util import dt as dt_util

from custom_components import remote_announcements
from custom_components.ekf_appliances.power_pair import PowerEndpoint, PowerPair

PACKAGE = Path(__file__).resolve().parents[2] / "packages/universal_remote.yaml"
MODES = list(product(("tv", "projector"), ("off", "on"), ("off", "on")))
AC = "climate.kondei_1"
WEATHER = "weather.forecast_home_assistant"
GLOBUS = "light.gostinaia_globus_socket_1"
TV = "media_player.ue48j5500_ue48j5500"
PROJECTOR = "media_player.projector"
NATIVE_VIDEO_ADMISSION = {
    "rest_command.host_native_video_begin",
    "rest_command.host_native_video_check",
}
NATIVE_VIDEO_ACTORS = {
    "rest_command.host_native_video_episode",
    "rest_command.host_kodi_play_path",
}

# Load the real controller and services without booting unrelated integrations.
# The boundary models runtime observations and the native shutdown timebase.
PREFIX = "universal_remote_dispatch_test"
package = ModuleType(PREFIX)
package.__path__ = [str(PACKAGE.parents[1] / "custom_components/ekf_appliances")]
runtime_module = ModuleType(PREFIX + ".runtime")
runtime_module.PROJECTOR_SHUTDOWN_TIMEOUT = 75.0
runtime_module.UNIVERSAL_PROJECTOR_COMMAND = ContextVar(
    "test_remote_dispatch", default=False
)
with patch.dict(sys.modules, {PREFIX: package, PREFIX + ".runtime": runtime_module}):
    controller_module = importlib.import_module(PREFIX + ".remote_control")
    sensor_module = importlib.import_module(PREFIX + ".sensor")


class RuntimeBoundary:
    """Observed display state and shutdown latch; hardware services are captured."""

    tv_power_pair = projector_power_pair = None
    projector_power_entity_id = "binary_sensor.projector_hdmi_connected"
    projector_shutting_down = False

    def __init__(self, hass) -> None:
        self.hass = hass
        self.entry = SimpleNamespace(data={"tv_kodi_entity_id": "media_player.home"})
        self.shutdown = SimpleNamespace(requested_at=0.0)

    @property
    def projector_power_state(self) -> Any:
        state = self.hass.states.get(PROJECTOR)
        if state is None or state.state in {"unknown", "unavailable"}:
            return None
        return state.state != "off"

    def note_projector_off_requested(self) -> None:
        if self.projector_power_state is True and not self.projector_shutting_down:
            self.shutdown.requested_at = time.time()
            self.projector_shutting_down = True
            self.controller.refresh()


class UniversalRemoteFixture(unittest.IsolatedAsyncioTestCase):
    """Provide real HA routing and capture setup shared by remote regressions."""

    async def asyncSetUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.hass = HomeAssistant(self.temp.name)
        loader.async_setup(self.hass)
        frame.async_setup(self.hass)
        await trigger.async_setup(self.hass)
        self.doc = yaml.safe_load(PACKAGE.read_text())
        self.calls = []
        self.scripts = {}
        self.automation_scripts = {}
        actions = {
            "ekf_appliances.wake_if_current",
            "remote_announcements.reject",
            "rest_command.host_kodi_text_input",
            "media_player.turn_on",
            "media_player.turn_off",
            "media_player.toggle",
            "media_player.select_source",
            "media_player.media_pause",
            "media_player.media_play",
            "media_player.media_play_pause",
            "media_player.media_previous_track",
            "media_player.media_next_track",
            "media_player.volume_up",
            "media_player.volume_down",
            "media_player.volume_set",
            "media_player.volume_mute",
            "remote.turn_on",
            "remote.turn_off",
            "remote.send_command",
            "androidtv_remote.send_text",
            "button.press",
            "light.toggle",
            "climate.set_temperature",
            "climate.set_hvac_mode",
            "climate.turn_off",
            "input_boolean.turn_on",
            "input_boolean.turn_off",
            "input_boolean.toggle",
            "input_text.set_value",
            "persistent_notification.create",
            "system_log.write",
            "notify.send_message",
            "aisis_speaker.send_directive",
            "script.music_remote_command",
            "script.projector_turn_on",
            "script.projector_turn_off",
            "input_select.select_option",
            "timer.start",
            "timer.cancel",
            "kodi.call_method",
            "light.turn_on",
        }

        actions.update(NATIVE_VIDEO_ADMISSION | NATIVE_VIDEO_ACTORS)
        for action in actions:
            domain, service = action.split(".", 1)
            if action in NATIVE_VIDEO_ADMISSION | NATIVE_VIDEO_ACTORS | {
                "androidtv_remote.send_text",
                "rest_command.host_kodi_text_input",
                "kodi.call_method",
            }:
                self.hass.services.async_register(
                    domain,
                    service,
                    self.capture,
                    supports_response=SupportsResponse.OPTIONAL,
                )
            else:
                self.hass.services.async_register(domain, service, self.capture)
        self.runtime = RuntimeBoundary(self.hass)
        self.controller = controller_module.RemoteController(self.runtime)
        self.runtime.controller = self.controller
        self.hass.data.setdefault("ekf_appliances", {})["remote_controller"] = (
            self.controller
        )
        controller_module.async_register_remote_services(self.hass)
        for name, config in self.doc["script"].items():
            script = Script(
                self.hass,
                cv.SCRIPT_SCHEMA(config["sequence"]),
                name,
                "script",
                script_mode=config.get("mode", "single"),
                max_runs=config.get("max", 10),
            )
            self.scripts[name] = script

            async def run_script(call, script=script) -> Any:
                # Exact ScriptEntity._async_start_run(wait=True) behavior.
                if stack := script_stack_cv.get():
                    script_stack_cv.set(stack.copy())
                result = await script.async_run(dict(call.data), context=call.context)
                return (result.service_response if result else None) or {}

            self.hass.services.async_register(
                "script", name, run_script, supports_response=SupportsResponse.OPTIONAL
            )
        self.background = []
        self.background_by_script = {}

        async def start_script(call) -> None:
            for entity in call.data.get("entity_id", []):
                name = entity.split(".", 1)[1]
                variables = call.data.get("variables", {})
                # Exact ScriptEntity._async_start_run(wait=False) behavior.
                script_stack_cv.set([])
                task = self.hass.async_create_task(
                    self.scripts[name].async_run(variables, context=call.context)
                )
                self.background.append(task)
                self.background_by_script.setdefault(name, []).append(task)

        self.hass.services.async_register("script", "turn_on", start_script)
        self.reset()
        await self.controller.async_start()

    async def capture(self, call) -> Any:
        action = f"{call.domain}.{call.service}"
        data = dict(call.data)
        self.calls.append((action, data))
        if action in NATIVE_VIDEO_ADMISSION | NATIVE_VIDEO_ACTORS:
            return self.native_video_response(action, data)
        targets = data.get("entity_id", [])
        if isinstance(targets, str):
            targets = [targets]
        if action == "androidtv_remote.send_text":
            # Actual HA entity-platform service response is keyed by entity id.
            return {entity: {"sent": True, "verified": False} for entity in targets}
        if action == "rest_command.host_kodi_text_input":
            return {"status": 200, "content": {"ok": True, "verified": True}}
        if action == "kodi.call_method":
            return self.kodi_responses.get(data.get("method"), {})
        for entity in targets:
            self.capture_target(call, data, entity)
        return None

    def native_video_response(
        self, action: str, data: dict[str, Any]
    ) -> dict[str, Any]:
        """Model pure admission separately from the host's fenced native mutation."""
        if action == "rest_command.host_native_video_begin":
            lease = str(uuid4())
            self.native_video_request = (lease, data["kind"])
            return {
                "status": 200,
                "content": {"ok": True, "protocol": 1, "lease": lease},
            }
        kind = data.get("kind")
        if action == "rest_command.host_native_video_episode":
            kind = "episode"
        elif action == "rest_command.host_kodi_play_path":
            kind = "local"
        if self.native_video_request != (data.get("lease"), kind):
            return {
                "status": 409,
                "content": {"ok": False, "error": "media_intent_changed"},
            }
        if action in NATIVE_VIDEO_ACTORS:
            self.native_video_mutations.append((action, dict(data)))
        if action == "rest_command.host_kodi_play_path":
            return {"status": 200, "content": {"kodi": "opening"}}
        if action == "rest_command.host_native_video_episode":
            return {
                "status": 200,
                "content": {"ok": True, "protocol": 1, "phase": "opening"},
            }
        return {"status": 200, "content": {"ok": True, "protocol": 1}}

    def capture_target(self, call, data, entity) -> None:
        state = self.hass.states.get(entity)
        attrs = dict(state.attributes) if state else {}
        if call.domain == "input_boolean":
            self.capture_boolean(call.service, entity, state, attrs)
        elif call.domain == "input_select":
            self.hass.states.async_set(entity, str(data["option"]), attrs)
        elif call.domain == "timer":
            self.hass.states.async_set(
                entity, "active" if call.service == "start" else "idle", attrs
            )
        elif call.domain == "input_text":
            self.capture_text(entity, data["value"], attrs)
        elif call.domain == "climate":
            self.capture_climate(call.service, entity, state, attrs, data)

    def capture_boolean(self, service, entity, state, attrs) -> None:
        value = "off" if service == "turn_off" else "on"
        if service == "toggle" and state and state.state == "on":
            value = "off"
        self.hass.states.async_set(entity, value, attrs)

    def capture_text(self, entity, value, attrs) -> None:
        config = self.doc["input_text"].get(entity.removeprefix("input_text."), {})
        if len(str(value)) > config.get("max", 255):
            error_message = "input_text value exceeds configured maximum"
            raise HomeAssistantError(error_message)
        self.hass.states.async_set(entity, str(value), attrs)

    def capture_climate(self, service, entity, state, attrs, data) -> None:
        mode = state.state if state else "off"
        if "temperature" in data:
            attrs["temperature"] = data["temperature"]
        if "hvac_mode" in data:
            mode = data["hvac_mode"]
        if service == "turn_off":
            mode = "off"
        self.hass.states.async_set(entity, mode, attrs)

    async def asyncTearDown(self) -> None:
        for script in [*self.automation_scripts.values(), *self.scripts.values()]:
            await script.async_stop()
        await self.controller.async_close()
        await self.hass.async_block_till_done()
        for task in self.background:
            if not task.done():
                task.cancel()
        if self.background:
            await asyncio.gather(*self.background, return_exceptions=True)
        self.temp.cleanup()

    def reset(self, mode=("tv", "off", "off"), ac_mode="heat", target=24) -> None:
        source, audio, navigation = mode
        self.controller.mode.close()
        self.controller.mode = controller_module.RemoteMode(
            clock=time.time,
            schedule=self.controller._schedule,
            changed=self.controller._changed,
        )
        self.controller._audio_mirror = None
        self.controller._pending_audio = None
        self.controller._captured_routes.clear()
        self.controller._captured_press_ids.clear()
        self.controller._context_press_ids.clear()
        self.controller._settled_projector_shutdown_at = None
        self.controller._pending_power = None
        self.runtime.projector_shutting_down = False
        self.runtime.shutdown.requested_at = 0.0
        self.kodi_responses = {}
        self.native_video_request = None
        self.native_video_mutations = []
        self.calls.clear()
        for entity, state in (
            ("input_text.tv_source", "chromecast"),
            ("input_boolean.audio_mode", audio),
            ("input_select.universal_remote_pair", source),
            ("input_boolean.universal_remote_native_target", navigation),
            ("input_text.universal_remote_input_ms", "0"),
            ("input_text.universal_remote_input_context", "{}"),
            ("input_text.universal_remote_focus_seconds", "60"),
            ("input_text.universal_remote_wake_context", "{}"),
            (
                "input_text.universal_remote_projector_until_ms",
                str(int(dt_util.utcnow().timestamp() * 1000) + 60000),
            ),
            (
                "timer.universal_remote_projector",
                "active" if source == "projector" else "idle",
            ),
            ("input_boolean.nav_to_tv", navigation),
            ("input_boolean.projector_power", "off"),
            ("input_boolean.audio_was_playing", "off"),
            ("input_text.audio_last_press_ms", "0"),
            ("input_text.audio_pending_tap_ms", "0"),
            ("input_text.ac_last_mode", "cool"),
            (TV, "off"),
            ("media_player.projector", "off"),
            ("media_player.televizor", "off"),
            (GLOBUS, "off"),
        ):
            self.hass.states.async_set(entity, state)
        for entity, revision in [
            (TV, "tv:0"),
            ("media_player.projector", "projector:0"),
        ]:
            self.hass.states.async_set(
                entity,
                "off",
                {
                    "power_intent_revision": revision,
                    "last_power_intent": None,
                    "power_sync_target": None,
                },
            )
        self.hass.states.async_set(
            AC,
            ac_mode,
            {
                "temperature": target,
                "min_temp": 16,
                "max_temp": 30,
                "target_temp_step": 1,
                "current_temperature": 20.7,
            },
        )
        self.weather(18.3)
        self.controller.refresh()
        self.controller.mode.select(source, native=navigation == "on")
        self.controller.mode.set_audio(active=audio == "on", at=time.time())

    def weather(self, value, unit="°C", state="sunny") -> None:
        self.hass.states.async_set(
            WEATHER, state, {"temperature": value, "temperature_unit": unit}
        )

    async def run_automation(self, identity, button, **variables: Any) -> None:
        config = next(item for item in self.doc["automation"] if item["id"] == identity)
        now = dt_util.utcnow()
        previous = State(
            "event.ekf_universal_remote",
            (now - timedelta(seconds=1)).isoformat(),
            {
                "event_type": "info",
                "last_received": now.timestamp() - 1,
                "receiver_enabled": True,
            },
            last_updated=now - timedelta(seconds=1),
        )
        current = State(
            "event.ekf_universal_remote",
            now.isoformat(),
            {
                "event_type": button,
                "last_received": now.timestamp(),
                "receiver_enabled": True,
            },
        )
        trigger = {
            "platform": "state",
            "entity_id": current.entity_id,
            "from_state": previous,
            "to_state": current,
        }
        override = variables.pop("trigger_override", None)
        if override is None:
            self.controller.physical_press(
                button, now.timestamp(), press_id=variables.pop("press_id", None)
            )
        else:
            trigger = override
        sequence = []
        if config.get("variables"):
            sequence.append({"variables": config["variables"]})
        sequence.extend(config.get("condition", []))
        sequence.extend(config["action"])
        if identity not in self.automation_scripts:
            self.automation_scripts[identity] = Script(
                self.hass,
                cv.SCRIPT_SCHEMA(sequence),
                identity,
                "automation",
                script_mode=config.get("mode", "single"),
                max_runs=config.get("max", 10),
            )
        await self.automation_scripts[identity].async_run(
            {"trigger": trigger, **variables}, context=Context()
        )

    async def dispatch_captured(self, button: str, at: float) -> None:
        current = State(
            "event.ekf_universal_remote",
            str(at),
            {
                "event_type": button,
                "last_received": at,
                "receiver_enabled": True,
            },
        )
        await self.run_automation(
            "universal_remote_dispatcher",
            button,
            trigger_override={
                "platform": "state",
                "entity_id": current.entity_id,
                "from_state": State(
                    current.entity_id, "previous", {"event_type": "info"}
                ),
                "to_state": current,
            },
        )

    def appliance_calls(self) -> Any:
        return [
            item
            for item in self.calls
            if item[0] not in NATIVE_VIDEO_ADMISSION
            and (
                item[0].split(".")[0]
                in {
                    "climate",
                    "light",
                    "media_player",
                    "remote",
                    "button",
                    "kodi",
                    "ekf_appliances",
                    "rest_command",
                    "androidtv_remote",
                }
                or item[0]
                in {
                    "script.projector_turn_on",
                    "script.projector_turn_off",
                    "script.music_remote_command",
                    "persistent_notification.create",
                }
            )
        ]

    def install_playback_pair(
        self, release: asyncio.Event
    ) -> tuple[PowerPair, asyncio.Event]:
        self.set_power_pair("on", "off")
        player_on = False
        started = asyncio.Event()

        async def display(target) -> None:
            self.hass.states.async_set(PROJECTOR, "on" if target else "off")
            pair.observe()

        async def player(target) -> None:
            nonlocal player_on
            started.set()
            await release.wait()
            player_on = target
            pair.observe()

        pair = PowerPair(
            "projector",
            PowerEndpoint(lambda: self.runtime.projector_power_state, display),
            PowerEndpoint(lambda: player_on, player),
        )
        self.runtime.projector_power_pair = pair
        pair.start()
        self.addAsyncCleanup(pair.close)
        return pair, started

    @staticmethod
    def expected_transport_target(pair, native, button) -> Any:
        if button.startswith("volume") or button == "mute":
            if pair == "projector" and native == "on":
                suffix = {
                    "volume_up": "vol_up",
                    "volume_down": "vol_down",
                    "mute": "mute",
                }[button]
                return "button.projector_" + suffix
            if pair == "projector":
                return "media_player.home"
            return "remote.ue48j5500_ue48j5500" if native == "on" else TV
        return "media_player.home" if pair == "projector" else TV

    def assert_rapid_calls(self, calls, service, command) -> None:
        self.assertEqual(len(calls), 12)
        self.assertTrue(all(name == service for name, _ in calls))
        expected_target = TV if command is None else "remote.televizor"
        self.assertTrue(
            all(data["entity_id"] == [expected_target] for _, data in calls)
        )
        if service == "androidtv_remote.send_text":
            self.assertTrue(
                all(
                    data["operation"] == command and data["text"] == ""
                    for _, data in calls
                )
            )
        elif command:
            self.assertTrue(all(data["command"] == command for _, data in calls))
            self.assertTrue(all(data["delay_secs"] == 0 for _, data in calls))

    def set_power_pair(self, tv, projector, **projector_attributes: Any) -> None:
        self.hass.states.async_set(
            TV,
            tv,
            {
                "power_intent_revision": "tv:0",
                "last_power_intent": None,
                "power_sync_target": None,
            },
        )
        self.hass.states.async_set(
            "media_player.projector",
            projector,
            {
                "power_intent_revision": "projector:0",
                "last_power_intent": None,
                "power_sync_target": None,
                **projector_attributes,
            },
        )

    def clear_explicit_focus(self) -> None:
        self.controller.mode.select("tv", explicit=False)
        self.controller.refresh()

    async def prepare_mode(self, button, **data: Any) -> Any:
        if "received_ms" in data:
            self.controller.physical_press(button, data["received_ms"] / 1000)
        result = await self.scripts["remote_modes_prepare"].async_run(
            {"button": button, **data}, context=Context()
        )
        return result.service_response

    async def prepare_target_announcements(self) -> Any:
        """Attach the real target sensor and announcement manager to this HA loop."""
        self.hass.config_entries = ConfigEntries(self.hass, {})
        dr.async_setup(self.hass)
        await dr.async_load(self.hass, load_empty=True)
        await er.async_load(self.hass, load_empty=True)
        entry = SimpleNamespace(
            entry_id="remote-fixture",
            runtime_data=SimpleNamespace(remote_controller=self.controller),
        )
        component = EntityComponent(logging.getLogger(__name__), "sensor", self.hass)
        await component.async_add_entities([sensor_module.UniversalRemoteTarget(entry)])
        config = remote_announcements.CONFIG_SCHEMA(
            yaml.safe_load((PACKAGE.parent / "remote_announcements.yaml").read_text())
        )[remote_announcements.DOMAIN]
        self.hass.states.async_set(config["backend_entity"], "Яндекс")
        self.hass.states.async_set(
            config["yandex_entity"],
            "idle",
            {
                "volume_level": 0.5,
                "is_volume_muted": False,
                "alice_state": "IDLE",
            },
        )

        async def apply_speech_volume(call: ServiceCall) -> None:
            await self.capture(call)
            entity = call.data["entity_id"]
            state = self.hass.states.get(entity)
            self.hass.states.async_set(
                entity,
                state.state,
                {**state.attributes, "volume_level": call.data["volume_level"]},
            )

        self.hass.services.async_register(
            "media_player", "volume_set", apply_speech_volume
        )
        manager = remote_announcements.Manager(self.hass, config)

        async def generate(_text) -> Any:
            return b"nonplayed-cached-fixture", 0.01

        await manager.cache.prepare(generate)
        manager.settings = {
            "dialogs": {
                "skill_id": "11111111-1111-1111-1111-111111111111",
                "sounds": {
                    clip.key: f"22222222-2222-2222-2222-{index:012d}"
                    for index, clip in enumerate(manager.cache.clips.values())
                },
            }
        }
        manager.gate.changed(self.hass.states.get(config["target_entity"]).state)
        unsubscribe = async_track_state_change_event(
            self.hass,
            [config["target_entity"]],
            manager.target_changed,
        )

        async def speak(call: ServiceCall) -> dict[str, str]:
            self.assertTrue(call.return_response)
            self.calls.append(("yandex_station.send_command", dict(call.data)))
            entity = call.data["entity_id"]
            state = self.hass.states.get(entity)
            attrs = dict(state.attributes)
            self.hass.states.async_set(
                entity, state.state, {**attrs, "alice_state": "SPEAKING"}
            )
            await asyncio.sleep(0)
            self.hass.states.async_set(
                entity, state.state, {**attrs, "alice_state": "IDLE"}
            )
            return {"status": "SUCCESS"}

        self.hass.services.async_register(
            "yandex_station",
            "send_command",
            speak,
            supports_response=SupportsResponse.OPTIONAL,
        )
        return manager, component, unsubscribe
