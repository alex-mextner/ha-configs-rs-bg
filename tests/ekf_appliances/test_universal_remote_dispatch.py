# Copyright (C) 2026 alex-mextner
"""Execute the living-room remote package against real HA script/template helpers."""

from __future__ import annotations

import asyncio
import time
import unittest
from datetime import UTC, datetime, timedelta
from itertools import product
from types import SimpleNamespace
from typing import Any
from unittest.mock import ANY, patch

import test_universal_remote_runtime as fixture
import yaml
from homeassistant.components.climate import (
    ClimateEntity,
    async_service_temperature_set,
)
from homeassistant.components.climate.const import ClimateEntityFeature
from homeassistant.config_entries import ConfigEntries
from homeassistant.const import UnitOfTemperature
from homeassistant.core import (
    Context,
    State,
    SupportsResponse,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.script import Script, script_stack_cv
from homeassistant.helpers.template import Template
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM
from test_universal_remote_runtime import (
    AC,
    GLOBUS,
    MODES,
    PACKAGE,
    PROJECTOR,
    TV,
)

from custom_components.ekf_appliances.ir_decode import RemoteMapper


class UniversalRemoteDispatchTests(fixture.UniversalRemoteFixture):
    """Exercise universal remote dispatch tests contracts."""

    async def test_channel_changes_ac_target_in_every_display_audio_and_navigation_mode(
        self,
    ) -> None:
        for mode, button, target in product(
            MODES, ("channel_up", "channel_down"), (24,)
        ):
            with self.subTest(mode=mode, button=button):
                self.reset(mode, target=target)
                self.set_power_pair("on", "on")
                await self.run_automation("universal_remote_dispatcher", button)
                wanted = 25 if button == "channel_up" else 23
                self.assertEqual(
                    self.appliance_calls(),
                    [
                        (
                            "climate.set_temperature",
                            {"entity_id": [AC], "temperature": wanted},
                        )
                    ],
                )
                self.assertEqual(
                    self.hass.states.get("input_boolean.audio_mode").state, mode[1]
                )

    async def test_channel_accepts_ha_display_temperature_and_native_bounds(
        self,
    ) -> None:
        self.hass.config.units = US_CUSTOMARY_SYSTEM
        self.set_power_pair("on", "on")
        self.controller.mode.select("projector")
        self.hass.states.async_set(
            AC,
            "heat",
            {"temperature": 75, "target_temp_step": 1, "min_temp": 61, "max_temp": 86},
        )
        native_temperatures = []

        class NativeHaier(ClimateEntity):
            _attr_supported_features = ClimateEntityFeature.TARGET_TEMPERATURE
            _attr_min_temp = 16
            _attr_max_temp = 30
            _attr_temperature_unit = UnitOfTemperature.CELSIUS

            async def async_set_temperature(self, **kwargs: Any) -> None:
                native_temperatures.append(kwargs["temperature"])

        haier = NativeHaier()
        haier.hass = self.hass

        async def handle(call) -> None:
            await async_service_temperature_set(haier, call)

        self.hass.services.async_register("climate", "set_temperature", handle)
        await self.run_automation("universal_remote_dispatcher", "channel_up")
        self.assertEqual(len(native_temperatures), 1)
        self.assertAlmostEqual(native_temperatures[0], (76 - 32) * 5 / 9)
        pressed = time.time()
        self.controller.physical_press("channel_up", pressed)
        with self.assertRaises(HomeAssistantError):
            await self.hass.services.async_call(
                "ekf_appliances",
                "remote_captured_action",
                {
                    "button": "channel_up",
                    "received_ms": pressed * 1000,
                    "temperature": 100,
                },
                blocking=True,
            )
        self.assertEqual(len(native_temperatures), 1)

    async def test_channel_keeps_off_mode_and_does_not_repeat_a_bound_value(
        self,
    ) -> None:
        for ac_mode, target, button, wanted in [
            ("off", 24, "channel_up", 25),
            ("off", 24, "channel_down", 23),
            ("heat", 30, "channel_up", None),
            ("cool", 16, "channel_down", None),
        ]:
            with self.subTest(ac_mode=ac_mode, target=target, button=button):
                self.reset(ac_mode=ac_mode, target=target)
                await self.run_automation("universal_remote_dispatcher", button)
                expected = (
                    []
                    if wanted is None
                    else [
                        (
                            "climate.set_temperature",
                            {"entity_id": [AC], "temperature": wanted},
                        )
                    ]
                )
                self.assertEqual(self.appliance_calls(), expected)
                self.assertEqual(self.hass.states.get(AC).state, ac_mode)

    async def test_smart_toggles_the_existing_globus_in_every_mode(self) -> None:
        for mode in MODES:
            with self.subTest(mode=mode):
                self.reset(mode)
                self.set_power_pair("on", "on")
                await self.run_automation("universal_remote_dispatcher", "smart")
                self.assertEqual(
                    self.appliance_calls(), [("light.toggle", {"entity_id": [GLOBUS]})]
                )
                self.assertEqual(
                    self.hass.states.get("input_boolean.audio_mode").state, mode[1]
                )

    async def test_power_uses_only_the_selected_display_in_every_mode(self) -> None:
        for mode in MODES:
            with self.subTest(mode=mode):
                self.reset(mode)
                await self.run_automation("universal_remote_dispatcher", "power")
                target = "media_player.projector" if mode[0] == "projector" else TV
                self.assertEqual(
                    self.appliance_calls(),
                    [
                        (
                            "media_player.turn_on"
                            if mode[0] == "projector"
                            else "media_player.toggle",
                            {"entity_id": target},
                        )
                    ],
                )
                self.assertEqual(
                    self.hass.states.get("input_boolean.audio_mode").state, mode[1]
                )

    async def test_amazon_turns_on_once_at_retained_target_using_outdoor_temperature(
        self,
    ) -> None:
        for mode, outdoor in product(MODES, (23.9, 24.0, 30.0)):
            wanted = "heat" if outdoor == 23.9 else "cool"
            with self.subTest(mode=mode, outdoor=outdoor):
                self.reset(mode, ac_mode="off", target=30)
                self.set_power_pair("on", "on")
                self.weather(outdoor)
                await self.run_automation("universal_remote_dispatcher", "prime")
                await self.run_automation("universal_remote_prime", "prime")
                self.assertEqual(
                    self.appliance_calls(),
                    [
                        (
                            "climate.set_hvac_mode",
                            {"entity_id": [AC], "hvac_mode": wanted},
                        )
                    ],
                )
                self.assertEqual(self.hass.states.get(AC).attributes["temperature"], 30)
                self.assertEqual(
                    self.hass.states.get("input_boolean.audio_mode").state, mode[1]
                )

    async def test_amazon_turns_off_once_in_every_mode(self) -> None:
        for mode in MODES:
            with self.subTest(mode=mode):
                self.reset(mode, ac_mode="heat", target=30)
                self.set_power_pair("on", "on")
                await self.run_automation("universal_remote_dispatcher", "prime")
                await self.run_automation("universal_remote_prime", "prime")
                self.assertEqual(
                    self.appliance_calls(), [("climate.turn_off", {"entity_id": [AC]})]
                )

    async def test_amazon_hold_does_not_add_a_second_command_or_change_mode(
        self,
    ) -> None:
        self.reset(ac_mode="off", target=30)
        await self.run_automation("universal_remote_prime", "prime")
        await self.run_automation("universal_remote_prime", "prime_hold")
        self.assertEqual(
            self.appliance_calls(),
            [
                (
                    "climate.set_hvac_mode",
                    {"entity_id": [AC], "hvac_mode": "heat"},
                )
            ],
        )

    async def test_amazon_does_not_guess_from_room_temperature_when_weather_is_missing(
        self,
    ) -> None:
        for value, state, unit in [
            (None, "sunny", "°C"),
            ("unknown", "sunny", "°C"),
            (18, "unavailable", "°C"),
            (18, "sunny", "invalid"),
        ]:
            with self.subTest(value=value, state=state, unit=unit):
                self.reset(ac_mode="off")
                self.weather(value, unit, state)
                await self.run_automation("universal_remote_prime", "prime")
                errors = [
                    data
                    for action, data in self.calls
                    if action == "system_log.write" and data.get("level") == "error"
                ]
                self.assertEqual(len(errors), 1)
                self.assertEqual(
                    [x for x in self.calls if x[0].startswith("climate.")], []
                )

    async def test_calendar_does_not_override_an_explicit_heat_command(self) -> None:
        self.reset(ac_mode="heat", target=24)
        now = datetime(2026, 6, 15, 12, tzinfo=UTC)
        trigger = {
            "platform": "state",
            "from_state": State(AC, "off"),
            "to_state": self.hass.states.get(AC),
        }
        for config in self.doc["automation"]:
            if any(t.get("entity_id") == AC for t in config.get("trigger", [])):
                sequence = config.get("condition", []) + config["action"]
                script = Script(
                    self.hass, cv.SCRIPT_SCHEMA(sequence), config["id"], "automation"
                )
                await script.async_run(
                    {"trigger": trigger, "now": lambda: now}, context=Context()
                )
        self.assertEqual([x for x in self.calls if x[0].startswith("climate.")], [])

    async def test_delayed_source_selection_keeps_newer_speaker_focus(self) -> None:
        for identity, button, evicted in (
            ("universal_remote_disney", "disney", False),
            ("universal_remote_dispatcher", "netflix", False),
            ("universal_remote_dispatcher", "youtube", False),
            ("universal_remote_dispatcher", "apple_tv", False),
            ("universal_remote_disney", "disney", True),
        ):
            with self.subTest(button=button, evicted=evicted):
                self.reset()
                self.set_power_pair("on", "on")
                selection_ready, release_selection = asyncio.Event(), asyncio.Event()

                async def delayed_selection(
                    call, ready=selection_ready, release=release_selection
                ) -> Any:
                    ready.set()
                    await release.wait()
                    # Preserve the real named-script Context through the pause.
                    if stack := script_stack_cv.get():
                        script_stack_cv.set(stack.copy())
                    result = await self.scripts["remote_mode_select_pair"].async_run(
                        dict(call.data), context=call.context
                    )
                    return (result.service_response if result else None) or {}

                self.hass.services.async_register(
                    "script",
                    "remote_mode_select_pair",
                    delayed_selection,
                    supports_response=SupportsResponse.OPTIONAL,
                )
                source = asyncio.create_task(self.run_automation(identity, button))
                try:
                    await asyncio.wait_for(selection_ready.wait(), 1)
                    if evicted:
                        original = set(self.controller._captured_routes)
                        for _ in range(256):
                            self.controller.physical_press("red", time.time())
                        self.assertTrue(
                            original.isdisjoint(self.controller._captured_routes)
                        )
                    first = time.time()
                    self.controller.physical_press("audio", first)
                    second = time.time()
                    self.controller.physical_press("audio", second)
                    await self.dispatch_captured("audio", first)
                    await self.dispatch_captured("audio", second)
                    self.assertTrue(self.controller.mode.audio)
                    deadline = self.controller.mode.audio_expires_at
                    release_selection.set()
                    await asyncio.wait_for(source, 1)
                    await self.hass.async_block_till_done()
                    self.assertTrue(self.controller.mode.audio)
                    self.assertEqual(self.controller.mode.audio_expires_at, deadline)
                    self.calls.clear()
                    await self.run_automation("universal_remote_dispatcher", "right")
                    self.assertEqual(
                        self.appliance_calls(),
                        [("script.music_remote_command", {"command": "next"})],
                    )
                finally:
                    release_selection.set()
                    await asyncio.gather(source, return_exceptions=True)

    async def test_delayed_source_survives_independent_light_or_climate_key(
        self,
    ) -> None:
        for leased, button in product((False, True), ("red", "channel_up")):
            with self.subTest(leased=leased, button=button):
                self.reset()
                self.set_power_pair("on", "on")
                if not leased:
                    self.clear_explicit_focus()
                selection_ready, release_selection = asyncio.Event(), asyncio.Event()
                selection_data = {}

                async def delayed_selection(
                    call,
                    ready=selection_ready,
                    release=release_selection,
                    captured=selection_data,
                ) -> Any:
                    captured.update(call.data)
                    ready.set()
                    await release.wait()
                    if stack := script_stack_cv.get():
                        script_stack_cv.set(stack.copy())
                    result = await self.scripts["remote_mode_select_pair"].async_run(
                        dict(call.data), context=call.context
                    )
                    return (result.service_response if result else None) or {}

                self.hass.services.async_register(
                    "script",
                    "remote_mode_select_pair",
                    delayed_selection,
                    supports_response=SupportsResponse.OPTIONAL,
                )
                source = asyncio.create_task(
                    self.run_automation("universal_remote_disney", "disney")
                )
                try:
                    await asyncio.wait_for(selection_ready.wait(), 1)
                    received = selection_data["received_ms"] / 1000
                    await self.run_automation("universal_remote_dispatcher", button)
                    expected_action = (
                        "light.turn_on"
                        if button == "red"
                        else "climate.set_temperature"
                    )
                    self.assertIn(expected_action, [action for action, _ in self.calls])
                    deadline = self.controller.mode.expires_at
                    if leased:
                        self.assertGreater(deadline, received + 60)
                    else:
                        self.assertEqual(deadline, 0)
                    release_selection.set()
                    await asyncio.wait_for(source, 1)
                    await self.hass.async_block_till_done()
                    self.assertEqual(self.controller.mode.pair, "projector")
                    self.assertEqual(
                        self.controller.mode.expires_at, max(deadline, received + 60)
                    )
                    self.calls.clear()
                    await self.run_automation("universal_remote_dispatcher", "right")
                    self.assertEqual(
                        self.appliance_calls(),
                        [
                            (
                                "kodi.call_method",
                                {
                                    "entity_id": "media_player.home",
                                    "method": "Input.Right",
                                },
                            )
                        ],
                    )
                finally:
                    release_selection.set()
                    await asyncio.gather(source, return_exceptions=True)

    async def test_received_source_guards_without_display_lease(self) -> None:
        received = 1795280400.25
        for reason in ("speaker", "pending_input", "expired"):
            with self.subTest(reason=reason):
                clock = {"now": received - 2}
                with patch("time.time", side_effect=lambda clock=clock: clock["now"]):
                    self.reset()
                self.controller.mode.clock = lambda clock=clock: clock["now"]
                self.set_power_pair("on", "on")
                await self.hass.async_block_till_done()
                await self.hass.services.async_call(
                    "ekf_appliances",
                    "remote_select",
                    {"pair": "tv", "explicit": False},
                    blocking=True,
                )
                clock["now"] = received + 1
                if reason == "speaker":
                    self.controller.physical_press("audio", received + 0.2)
                    self.controller.physical_press("audio", received + 0.4)
                    self.assertTrue(self.controller.mode.audio)
                elif reason == "pending_input":
                    self.controller.physical_press("input", received + 0.5)
                    self.assertIsNotNone(self.controller.mode.pending)
                else:
                    # Own expiry must reject even without any newer selection.
                    clock["now"] = received + 60
                await self.hass.async_block_till_done()
                mode = self.controller.mode
                self.assertEqual(mode.expires_at, 0)
                before = (
                    mode.pair,
                    mode.native,
                    mode.audio,
                    mode.audio_expires_at,
                    mode.pending,
                )
                await self.hass.services.async_call(
                    "ekf_appliances",
                    "remote_select",
                    {"pair": "projector", "received_ms": received * 1000},
                    blocking=True,
                )
                self.assertEqual(
                    (
                        mode.pair,
                        mode.native,
                        mode.audio,
                        mode.audio_expires_at,
                        mode.pending,
                    ),
                    before,
                )
                self.assertEqual(mode.expires_at, 0)
                self.assertEqual(self.appliance_calls(), [])

    async def test_selected_off_projector_rejects_every_device_key(self) -> None:
        buttons = (
            "up",
            "down",
            "left",
            "right",
            "ok",
            "ok_hold",
            "menu",
            "back",
            "home",
            "guide",
            "info",
            "exit",
            "play",
            "prev",
            "next",
            "volume_up",
            "volume_down",
            "mute",
            "t9_add_2_a",
            "t9_cycle_2_b",
            "dash",
            "netflix",
            "youtube",
            "apple_tv",
            "disney",
            "disney_hold",
            "audio",
            "prime",
            "prime_hold",
            "smart",
            "red",
            "green",
            "yellow",
            "channel_up",
            "channel_down",
        )
        for native in (False, True):
            self.reset()
            self.set_power_pair("on", "off")
            self.controller.mode.select("projector", native=native)
            deadline = self.controller.mode.expires_at
            for button in buttons:
                with self.subTest(native=native, button=button):
                    await self.run_automation("universal_remote_dispatcher", button)
                    if button == "prime":
                        await self.run_automation("universal_remote_prime", button)
                    if button in {"disney", "disney_hold"}:
                        await self.run_automation("universal_remote_disney", button)
                    self.assertEqual(self.controller.mode.pair, "projector")
                    self.assertFalse(self.controller.mode.audio)
                    self.assertEqual(self.controller.mode.expires_at, deadline)
                    self.assertEqual(self.appliance_calls(), [])
            await self.run_automation("universal_remote_dispatcher", "power")
            self.assertEqual(
                self.appliance_calls(),
                [
                    ("media_player.turn_on", {"entity_id": PROJECTOR}),
                ],
            )

    async def test_off_projector_press_captured_before_expiry_cannot_reach_tv(
        self,
    ) -> None:
        self.reset()
        self.set_power_pair("on", "off")
        self.controller.refresh()
        self.controller.mode.select("projector", native=True)
        deadline = self.controller.mode.expires_at
        self.controller.mode.clock = lambda: deadline + 0.2
        self.controller.physical_press("play", deadline - 0.1)
        route = await self.controller.async_prepare(
            {"button": "play", "received_ms": (deadline - 0.1) * 1000}
        )
        self.assertEqual(route["pair"], "projector")
        self.assertEqual(route["blocked"], "projector_off")
        self.assertEqual(self.controller.mode.pair, "tv")
        self.assertEqual(self.appliance_calls(), [])

    async def test_queued_projector_key_keeps_off_guard_after_automatic_fallback(
        self,
    ) -> None:
        for button in ("play", "smart", "red", "channel_up", "audio", "netflix"):
            with self.subTest(button=button):
                self.reset()
                self.set_power_pair("on", "on")
                self.controller.mode.select("projector")
                pressed = time.time()
                self.controller.physical_press(button, pressed)
                self.set_power_pair("on", "off")
                self.controller.refresh()
                await self.dispatch_captured(button, pressed)
                self.assertEqual(self.appliance_calls(), [])

    async def test_projector_turns_off_during_gesture_wait(self) -> None:
        for button, automation in [
            ("audio", "universal_remote_dispatcher"),
            ("disney", "universal_remote_disney"),
            ("disney_hold", "universal_remote_disney"),
        ]:
            with self.subTest(button=button):
                self.reset()
                self.set_power_pair("on", "on")
                self.controller.mode.select("projector")
                admitted = asyncio.Event()
                selected = asyncio.Event()

                async def select(call, selected=selected) -> Any:
                    if stack := script_stack_cv.get():
                        script_stack_cv.set(stack.copy())
                    result = await self.scripts["source_to_pc"].async_run(
                        dict(call.data), context=call.context
                    )
                    selected.set()
                    return result.service_response

                self.hass.services.async_register(
                    "script",
                    "source_to_pc",
                    select,
                    supports_response=SupportsResponse.OPTIONAL,
                )
                original = self.controller.async_prepare

                async def prepare(data, admitted=admitted, original=original) -> Any:
                    route = await original(data)
                    admitted.set()
                    return route

                with patch.object(self.controller, "async_prepare", prepare):
                    task = asyncio.create_task(self.run_automation(automation, button))
                    try:
                        await asyncio.wait_for(admitted.wait(), 1)
                        if button == "disney_hold":
                            await asyncio.wait_for(selected.wait(), 1)
                        self.set_power_pair("on", "off")
                        self.controller.refresh()
                        await asyncio.wait_for(task, 3)
                    finally:
                        task.cancel()
                        await asyncio.gather(task, return_exceptions=True)
                self.assertEqual(self.appliance_calls(), [])
                self.assertEqual(self.controller.mode.pair, "tv")

    async def test_app_activity_cannot_wake_off_or_unknown_tv(self) -> None:
        for state in ("off", "unknown", "unavailable"):
            self.reset()
            self.set_power_pair(state, "on")
            await self.scripts["app_launch_on_chromecast"].async_run(
                {"activity": "com.netflix.ninja"}, context=Context()
            )
            self.assertEqual(self.appliance_calls(), [])
            reasons = [
                data["reason"]
                for action, data in self.calls
                if action == "remote_announcements.reject"
            ]
            self.assertEqual(
                reasons, ["tv_off" if state == "off" else "tv_power_unknown"]
            )

    async def test_voice_app_wrappers_switch_native_activity_on_running_tv(
        self,
    ) -> None:
        config = yaml.safe_load((PACKAGE.parent / "living_room_apps.yaml").read_text())
        self.set_power_pair("on", "on")
        self.controller.mode.select("projector")
        for name, activity in (
            ("living_room_netflix", "netflix://"),
            ("living_room_youtube", "https://www.youtube.com"),
        ):
            with self.subTest(script=name):
                self.calls.clear()
                script = Script(
                    self.hass,
                    cv.SCRIPT_SCHEMA(config["script"][name]["sequence"]),
                    name,
                    "script",
                )
                await script.async_run({}, context=Context())
                self.assertEqual(
                    self.appliance_calls(),
                    [
                        (
                            "remote.turn_on",
                            {"entity_id": ["remote.televizor"], "activity": activity},
                        )
                    ],
                )
                self.assertEqual(self.controller.mode.pair, "tv")

    async def test_app_launch_preserves_package_and_deep_link_activity(self) -> None:
        self.set_power_pair("on", "off")
        for activity in (
            "com.disney.disneyplus",
            "https://www.youtube.com/watch?v=example&list=literal",
            "netflix://title/80057281",
            "intent://literal#Intent;scheme=custom;end",
        ):
            with self.subTest(activity=activity):
                self.calls.clear()
                await self.scripts["app_launch_on_chromecast"].async_run(
                    {"activity": activity}, context=Context()
                )
                self.assertEqual(
                    self.appliance_calls(),
                    [
                        (
                            "remote.turn_on",
                            {"entity_id": ["remote.televizor"], "activity": activity},
                        )
                    ],
                )

    async def test_remote_off_with_activity_remains_a_power_lifecycle(self) -> None:
        self.set_power_pair("on", "off")
        entered, release = asyncio.Event(), asyncio.Event()

        async def held(_call) -> None:
            entered.set()
            await release.wait()

        self.hass.services.async_register("remote", "turn_off", held)
        off = asyncio.create_task(
            self.controller.async_dispatch(
                {
                    "domain": "remote",
                    "service": "turn_off",
                    "pair": "tv",
                    "service_data": {
                        "entity_id": "remote.televizor",
                        "activity": "test",
                    },
                }
            )
        )
        try:
            await asyncio.wait_for(entered.wait(), 1)
            blocked = await self.controller.async_power({"pair": "tv"})
            self.assertEqual(blocked["blocked"], "tv_power_transition")
        finally:
            release.set()
            await off
        self.assertEqual(self.appliance_calls(), [])

    async def test_household_keys_do_not_forward_after_prepared_projector_turns_off(
        self,
    ) -> None:
        for button in (
            "smart",
            "red",
            "green",
            "yellow",
            "channel_up",
            "channel_down",
            "prime",
            "audio",
        ):
            with self.subTest(button=button):
                self.reset()
                self.set_power_pair("on", "on")
                self.controller.mode.select("projector")
                await self.hass.async_block_till_done()
                pressed = time.time() - 0.9 if button == "audio" else time.time()
                self.controller.physical_press(button, pressed)
                await self.hass.async_block_till_done()
                prepare = self.controller.async_prepare
                mirror = self.controller.async_mirror
                scheduled = False

                async def delayed_mirror(mirror=mirror) -> None:
                    # A helper write suspends the real named HA script.
                    await asyncio.sleep(0)
                    await mirror()

                async def after_prepare(data, *, mirror=True, prepare=prepare) -> Any:
                    nonlocal scheduled
                    route = await prepare(data, mirror=mirror)
                    if not scheduled:
                        self.assertFalse(route.get("blocked"))
                        scheduled = True
                        self.hass.loop.call_soon(self.set_power_pair, "on", "off")
                    return route

                with (
                    patch.object(self.controller, "async_mirror", delayed_mirror),
                    patch.object(self.controller, "async_prepare", after_prepare),
                ):
                    await self.run_household_key(button, pressed)
                self.assertTrue(scheduled)
                self.assertEqual(self.appliance_calls(), [])
                self.assertEqual(
                    [
                        data["reason"]
                        for action, data in self.calls
                        if action == "remote_announcements.reject"
                    ],
                    ["projector_off"],
                )

    async def run_household_key(self, button: str, pressed: float) -> None:
        """Run the actual household script used by the guarded dispatch regression."""
        if button in ("channel_up", "channel_down"):
            await self.scripts["remote_ac_temperature"].async_run(
                {
                    "delta": 1 if button == "channel_up" else -1,
                    "received_ms": pressed * 1000,
                },
                context=Context(),
            )
        elif button == "prime":
            await self.scripts["remote_ac_toggle"].async_run(
                {"received_ms": pressed * 1000}, context=Context()
            )
        elif button == "audio":
            station = "media_player.yandex_station_m0011hm00z86hg"
            self.hass.states.async_set(
                station,
                "paused",
                {
                    "supported_features": 16384,
                    "media_title": "Current item",
                },
            )

            async def resolve(_call, station=station) -> dict[str, str]:
                return {
                    "owner": "speaker",
                    "speaker_backend": "yandex",
                    "entity_id": station,
                }

            self.hass.services.async_register(
                "script",
                "music_remote_resolve",
                resolve,
                supports_response=SupportsResponse.ONLY,
            )
            config = yaml.safe_load(PACKAGE.with_name("music_remote.yaml").read_text())[
                "script"
            ]["music_remote_command"]
            music = Script(
                self.hass,
                cv.SCRIPT_SCHEMA(config["sequence"]),
                "music_remote_command",
                "script",
                script_mode="queued",
            )
            await music.async_run(
                {
                    "command": "play_pause",
                    "audio_received_ms": pressed * 1000,
                },
                context=Context(),
            )
        else:
            await self.dispatch_captured(button, pressed)

    async def test_power_loss_while_preparation_mirrors_blocks_the_light_key(
        self,
    ) -> None:
        self.reset()
        self.set_power_pair("on", "on")
        self.controller.mode.select("projector")
        await self.hass.async_block_till_done()
        pressed = time.time()
        self.controller.physical_press("smart", pressed)
        await self.hass.async_block_till_done()
        entered, resume = asyncio.Event(), asyncio.Event()
        original = self.controller.async_mirror

        async def delayed() -> None:
            entered.set()
            await resume.wait()
            await original()

        with patch.object(self.controller, "async_mirror", delayed):
            pending = asyncio.create_task(self.dispatch_captured("smart", pressed))
            try:
                await asyncio.wait_for(entered.wait(), 1)
                self.set_power_pair("on", "off")
                resume.set()
                await asyncio.wait_for(pending, 1)
            finally:
                resume.set()
                pending.cancel()
                await asyncio.gather(pending, return_exceptions=True)
        self.assertEqual(self.appliance_calls(), [])
        self.assertIn(
            "projector_off",
            [
                data["reason"]
                for action, data in self.calls
                if action == "remote_announcements.reject"
            ],
        )

    async def test_queued_channel_key_rechecks_projector_before_changing_ac(
        self,
    ) -> None:
        self.reset()
        self.set_power_pair("on", "on")
        self.controller.mode.select("projector")
        entered, release = asyncio.Event(), asyncio.Event()

        async def occupied(call) -> None:
            self.calls.append(("climate.set_temperature", dict(call.data)))
            entered.set()
            await release.wait()

        self.hass.services.async_register("climate", "set_temperature", occupied)
        first = asyncio.create_task(
            self.scripts["remote_ac_temperature"].async_run(
                {"delta": 1}, context=Context()
            )
        )
        await asyncio.wait_for(entered.wait(), 1)
        queued = asyncio.Event()

        async def channel(call) -> None:
            if stack := script_stack_cv.get():
                script_stack_cv.set(stack.copy())
            queued.set()
            await self.scripts["remote_ac_temperature"].async_run(
                dict(call.data), context=call.context
            )

        self.hass.services.async_register("script", "remote_ac_temperature", channel)
        second = asyncio.create_task(
            self.run_automation("universal_remote_dispatcher", "channel_down")
        )
        try:
            await asyncio.wait_for(queued.wait(), 1)
            self.assertEqual(self.scripts["remote_ac_temperature"].runs, 2)
            self.set_power_pair("on", "off")
            release.set()
            await asyncio.gather(first, second)
        finally:
            release.set()
            await asyncio.gather(first, second, return_exceptions=True)
        self.assertEqual(
            self.appliance_calls(),
            [("climate.set_temperature", {"entity_id": [AC], "temperature": 25})],
        )

    async def test_delayed_single_audio_rechecks_off_projector_after_music_queue(
        self,
    ) -> None:
        self.reset()
        self.set_power_pair("on", "on")
        self.controller.mode.select("projector")
        config = yaml.safe_load(PACKAGE.with_name("music_remote.yaml").read_text())[
            "script"
        ]["music_remote_command"]
        music = Script(
            self.hass,
            cv.SCRIPT_SCHEMA(config["sequence"]),
            "owner music",
            "script",
            script_mode=config["mode"],
        )
        occupied, release, queued = asyncio.Event(), asyncio.Event(), asyncio.Event()
        station = "media_player.living_room_station"
        self.hass.states.async_set(
            station, "paused", {"supported_features": 1 | 512 | 32}
        )

        async def resolve(_call) -> dict[str, str]:
            occupied.set()
            await release.wait()
            return {
                "owner": "speaker",
                "speaker_backend": "yandex",
                "entity_id": station,
            }

        async def run(call) -> None:
            self.assertEqual(call.data["command"], "play_pause")
            key = self.controller._capture_key("audio", call.data["audio_received_ms"])
            self.assertEqual(
                self.controller._captured_routes[key]["audio_action"], "play_pause"
            )
            queued.set()
            await music.async_run(dict(call.data), context=call.context)

        self.hass.services.async_register(
            "script",
            "music_remote_resolve",
            resolve,
            supports_response=SupportsResponse.ONLY,
        )
        self.hass.services.async_register("script", "music_remote_command", run)
        first = asyncio.create_task(
            music.async_run({"command": "next"}, context=Context())
        )
        await asyncio.wait_for(occupied.wait(), 1)
        second = asyncio.create_task(
            self.run_automation("universal_remote_dispatcher", "audio")
        )
        try:
            await asyncio.wait_for(queued.wait(), 2)
            self.assertEqual(music.runs, 2)
            self.set_power_pair("on", "off")
            release.set()
            await asyncio.gather(first, second)
        finally:
            release.set()
            await asyncio.gather(first, second, return_exceptions=True)
        self.assertEqual(
            self.appliance_calls(),
            [("media_player.media_next_track", {"entity_id": station})],
        )

    async def test_captured_wave_follows_the_resolved_yandex_station(self) -> None:
        station = "media_player.renamed_yandex_station"
        local = {"supported_features": 512, "alice_state": "IDLE"}
        route = {
            "owner": "speaker",
            "speaker_backend": "yandex",
            "speaker_entity_id": station,
            "entity_id": station,
        }

        async def resolve(_call) -> dict[str, str]:
            nonlocal lookups
            lookups += 1
            if lookups == 2:
                resolving.set()
                await resume.wait()
            return route

        self.hass.services.async_register(
            "script",
            "music_remote_resolve",
            resolve,
            supports_response=SupportsResponse.ONLY,
        )
        self.hass.services.async_register("media_player", "play_media", self.capture)
        config = yaml.safe_load(PACKAGE.with_name("music_remote.yaml").read_text())[
            "script"
        ]["music_remote_command"]
        music = Script(
            self.hass,
            cv.SCRIPT_SCHEMA(config["sequence"]),
            "captured music",
            "script",
            script_mode="queued",
        )
        for state, attrs, accepted in (
            ("idle", local, True),
            ("playing", {**local, "media_content_id": "new-track"}, False),
            ("idle", {**local, "assumed_state": True}, False),
            ("unavailable", {}, False),
        ):
            with self.subTest(state=state, attrs=attrs):
                self.reset()
                self.set_power_pair("on", "on")
                self.controller.mode.select("projector")
                self.hass.states.async_set(station, "idle", local)
                resolving, resume = asyncio.Event(), asyncio.Event()
                lookups = 0
                pressed = time.time() - 1
                self.controller.physical_press("audio", pressed)
                request = asyncio.create_task(
                    music.async_run(
                        {"command": "play_pause", "audio_received_ms": pressed * 1000},
                        context=Context(),
                    )
                )
                try:
                    await asyncio.wait_for(resolving.wait(), 1)
                    self.hass.states.async_set(station, state, attrs)
                finally:
                    resume.set()
                    result = await request
                self.assertEqual(
                    result.service_response["status"],
                    "accepted" if accepted else "rejected",
                )
                self.assertEqual(
                    self.appliance_calls(),
                    []
                    if not accepted
                    else [
                        (
                            "media_player.play_media",
                            {
                                "entity_id": station,
                                "media_content_type": "command",
                                "media_content_id": "Включи мою волну",
                            },
                        )
                    ],
                )

    async def test_captured_audio_checks_live_music_owner_before_play_and_bookkeeping(
        self,
    ) -> None:
        player = "media_player.test_music_queue"
        remembered = "input_text.music_remote_ma_last"
        self.hass.states.async_set(player, "paused", {"supported_features": 16384})
        config = yaml.safe_load(PACKAGE.with_name("music_remote.yaml").read_text())[
            "script"
        ]["music_remote_command"]
        music = Script(
            self.hass,
            cv.SCRIPT_SCHEMA(config["sequence"]),
            "captured music",
            "script",
            script_mode="queued",
        )
        for owner_changed in (False, True):
            with self.subTest(owner_changed=owner_changed):
                self.reset()
                self.set_power_pair("on", "on")
                self.controller.mode.select("projector")
                context = Context()
                self.hass.states.async_set(remembered, "previous")
                active = {"owner": "ma", "entity_id": player}
                entered, resume = asyncio.Event(), asyncio.Event()
                handler = self.controller.async_captured_action
                mirror = self.controller.async_mirror
                submission = SimpleNamespace(task=None)

                async def mark_submission(
                    data, handler=handler, submission=submission
                ) -> Any:
                    submission.task = asyncio.current_task()
                    return await handler(data)

                async def held_mirror(
                    mirror=mirror, entered=entered, resume=resume, submission=submission
                ) -> None:
                    if asyncio.current_task() is submission.task:
                        entered.set()
                        await resume.wait()
                    await mirror()

                async def resolve(
                    call, active=active, context=context
                ) -> dict[str, str]:
                    self.assertIs(call.context, context)
                    return dict(active)

                async def play(call, context=context) -> None:
                    self.assertIs(call.context, context)
                    await self.capture(call)

                self.hass.services.async_register(
                    "script",
                    "music_remote_resolve",
                    resolve,
                    supports_response=SupportsResponse.ONLY,
                )
                self.hass.services.async_register("media_player", "media_play", play)
                pressed = time.time() - 1
                self.controller.physical_press("audio", pressed)
                with (
                    patch.object(
                        self.controller, "async_captured_action", mark_submission
                    ),
                    patch.object(self.controller, "async_mirror", held_mirror),
                ):
                    request = asyncio.create_task(
                        music.async_run(
                            {
                                "command": "play_pause",
                                "audio_received_ms": pressed * 1000,
                            },
                            context=context,
                        )
                    )
                    try:
                        await asyncio.wait_for(entered.wait(), 1)
                        if owner_changed:
                            active["entity_id"] = "media_player.other"
                    finally:
                        resume.set()
                        result = await request
                self.assertEqual(
                    result.service_response["status"],
                    "rejected" if owner_changed else "accepted",
                )
                self.assertEqual(
                    self.hass.states.get(remembered).state,
                    "previous" if owner_changed else player,
                )
                self.assertEqual(
                    self.appliance_calls(),
                    []
                    if owner_changed
                    else [("media_player.media_play", {"entity_id": player})],
                )

    async def test_off_projector_does_not_cue_for_oem_ir_or_leaving_speaker(
        self,
    ) -> None:
        self.reset(("projector", "on", "off"))
        await self.run_automation("universal_remote_dispatcher", "audio")
        await self.run_automation("universal_remote_dispatcher", "samsung_ir_power")
        self.assertFalse(self.controller.mode.audio)
        self.assertEqual(self.appliance_calls(), [])
        self.assertFalse(
            any(action == "remote_announcements.reject" for action, _ in self.calls)
        )

    async def test_requested_playback_joins_an_existing_projector_start(self) -> None:
        for event in ("confirm", "raw_shutdown", "cleared_shutdown", "replacement"):
            with self.subTest(event=event):
                self.runtime.projector_power_pair = None
                self.reset()
                release, admitted = asyncio.Event(), asyncio.Event()
                pair, started = self.install_playback_pair(release)
                existing = asyncio.create_task(pair.request(target=True))
                await asyncio.wait_for(started.wait(), 1)
                revision = pair.intent_revision
                wait_for_start = pair.wait_for_start

                async def watch(
                    admitted=admitted, wait_for_start=wait_for_start
                ) -> bool:
                    admitted.set()
                    return await wait_for_start()

                with patch.object(pair, "wait_for_start", watch):
                    pending = asyncio.create_task(
                        self.scripts["projector_start_for_playback"].async_run(
                            {}, context=Context()
                        )
                    )
                    try:
                        await asyncio.wait_for(admitted.wait(), 1)
                        if event in ("raw_shutdown", "cleared_shutdown"):
                            self.runtime.note_projector_off_requested()
                            if event == "cleared_shutdown":
                                self.runtime.projector_shutting_down = False
                        elif event == "replacement":
                            self.runtime.projector_power_pair = None
                        release.set()
                        result = await asyncio.wait_for(pending, 1)
                    finally:
                        release.set()
                        await existing
                        pending.cancel()
                        await asyncio.gather(pending, return_exceptions=True)
                self.assertEqual(pair.intent_revision, revision)
                self.assertEqual(result.service_response, {"ready": event == "confirm"})
                self.assertEqual(self.appliance_calls(), [])

    async def test_explicit_projector_playback_starts_its_guarded_pair(self) -> None:
        release = asyncio.Event()
        release.set()
        pair, _ = self.install_playback_pair(release)

        async def native_on(call) -> None:
            await self.capture(call)
            await pair.request(target=True)

        self.hass.services.async_register("media_player", "turn_on", native_on)
        result = await self.scripts["projector_start_for_playback"].async_run(
            {}, context=Context()
        )
        self.assertEqual(result.service_response, {"ready": True})
        self.assertEqual(self.controller.mode.pair, "projector")
        self.assertEqual(
            self.appliance_calls(), [("media_player.turn_on", {"entity_id": PROJECTOR})]
        )
        self.calls.clear()
        self.runtime.note_projector_off_requested()
        result = await self.scripts["projector_start_for_playback"].async_run(
            {}, context=Context()
        )
        self.assertEqual(result.service_response, {"ready": False})
        self.assertEqual(self.appliance_calls(), [])

    async def test_playback_rejection_keeps_existing_focus_and_lease(self) -> None:
        release = asyncio.Event()
        release.set()
        pair, started = self.install_playback_pair(release)
        await pair.request(target=True)
        started.clear()
        release.clear()
        off = asyncio.create_task(pair.request(target=False))
        try:
            await asyncio.wait_for(started.wait(), 1)
            self.assertFalse(self.runtime.projector_power_state)
            self.assertFalse(self.runtime.projector_shutting_down)
            self.controller.mode.select("tv")
            self.controller.mode.set_audio(active=True, at=time.time())
            await self.hass.async_block_till_done()
            mode = self.controller.mode
            lease, audio_lease = mode.expires_at, mode.audio_expires_at
            result = await self.scripts["projector_start_for_playback"].async_run(
                {}, context=Context()
            )
            self.assertEqual(result.service_response, {"ready": False})
            self.assertEqual((mode.pair, mode.audio), ("tv", True))
            self.assertEqual(
                (mode.expires_at, mode.audio_expires_at), (lease, audio_lease)
            )
        finally:
            release.set()
            await off

    async def test_playback_queue_reuses_confirmation_without_a_new_on(self) -> None:
        release = asyncio.Event()
        pair, started = self.install_playback_pair(release)
        script = self.scripts["projector_start_for_playback"]

        async def native_on(call) -> None:
            await self.capture(call)
            await pair.request(target=True)

        async def queued(entered: asyncio.Event) -> Any:
            entered.set()
            return await script.async_run({}, context=Context())

        self.hass.services.async_register("media_player", "turn_on", native_on)
        first = asyncio.create_task(script.async_run({}, context=Context()))
        await asyncio.wait_for(started.wait(), 1)
        revision = pair.intent_revision
        entered = asyncio.Event()
        second = asyncio.create_task(queued(entered))
        try:
            await asyncio.wait_for(entered.wait(), 1)
            self.assertEqual(script.runs, 2)
        finally:
            release.set()
            results = await asyncio.gather(first, second)
        self.assertEqual(
            [result.service_response for result in results], [{"ready": True}] * 2
        )
        self.assertEqual(pair.intent_revision, revision)
        self.assertEqual(
            self.appliance_calls(), [("media_player.turn_on", {"entity_id": PROJECTOR})]
        )

    async def test_transmission_playback_requires_confirmed_projector(self) -> None:
        self.hass.config_entries = ConfigEntries(self.hass, {})
        dr.async_setup(self.hass)
        await dr.async_load(self.hass, load_empty=True)
        await er.async_load(self.hass, load_empty=True)
        config = yaml.safe_load((PACKAGE.parent / "transmission.yaml").read_text())
        script = Script(
            self.hass,
            cv.SCRIPT_SCHEMA(config["script"]["transmission_play_torrent"]["sequence"]),
            "transmission_play_torrent",
            "script",
        )
        release = asyncio.Event()
        release.set()
        pair, _ = self.install_playback_pair(release)

        async def native_on(_call) -> None:
            await pair.request(target=True)

        self.hass.services.async_register("media_player", "turn_on", native_on)
        data = {"name": "Test Film", "id": 17, "download_dir": "/media"}
        self.runtime.projector_shutting_down = True
        await script.async_run(data, context=Context())
        self.assertFalse(
            any(
                action.startswith("rest_command.")
                for action, _ in self.appliance_calls()
            )
        )
        self.assertFalse(self.native_video_mutations)
        previous_lease = self.native_video_request[0]
        self.calls.clear()
        self.runtime.projector_shutting_down = False
        await script.async_run(data, context=Context())
        requests = [
            (action, payload)
            for action, payload in self.calls
            if action.startswith("rest_command.")
        ]
        self.assertEqual(
            [action for action, _ in requests],
            [
                "rest_command.host_native_video_begin",
                "rest_command.host_native_video_check",
                "rest_command.host_kodi_play_path",
            ],
        )
        lease = self.native_video_request[0]
        self.assertNotEqual(lease, previous_lease)
        self.assertEqual(requests[1][1], {"kind": "local", "lease": lease})
        self.assertEqual(
            requests[-1][1],
            {
                "lease": lease,
                "path": "/media/Test Film",
                "id": 17,
                "name": "Test Film",
                "media_type": "auto",
            },
        )
        self.assertEqual(self.native_video_mutations, [requests[-1]])

    async def test_handled_audio_double_does_not_cue_after_projector_turns_off(
        self,
    ) -> None:
        self.set_power_pair("on", "on")
        self.controller.mode.select("projector")
        first = time.time() - 0.3
        self.controller.physical_press("audio", first)
        self.controller.physical_press("audio", first + 0.1)
        self.set_power_pair("on", "off")
        await self.dispatch_captured("audio", first)
        self.assertEqual(self.appliance_calls(), [])
        self.assertFalse(
            any(action == "remote_announcements.reject" for action, _ in self.calls)
        )

    async def test_source_scripts_select_off_displays_without_hardware(self) -> None:
        for name, target in [
            ("source_to_projector", "projector"),
            ("source_to_pc", "projector"),
            ("source_to_chromecast", "tv"),
        ]:
            with self.subTest(name=name):
                self.reset()
                self.set_power_pair("off", "off")
                self.controller.mode.select("projector" if target == "tv" else "tv")
                result = await self.scripts[name].async_run({}, context=Context())
                self.assertTrue(result.service_response["sent"])
                self.assertEqual(self.controller.mode.pair, target)
                self.assertEqual(self.appliance_calls(), [])

    async def test_standalone_source_scripts_still_dismiss_speaker_focus(self) -> None:
        for name in ("source_to_pc", "source_to_projector", "source_to_chromecast"):
            with self.subTest(script=name):
                self.reset(("tv", "on", "off"))
                self.set_power_pair("on", "on")
                await self.scripts[name].async_run({}, context=Context())
                await self.hass.async_block_till_done()
                self.assertFalse(self.controller.mode.audio)
                self.assertEqual(self.controller.mode.audio_expires_at, 0)

    async def test_current_source_selection_keeps_its_physical_timestamp(self) -> None:
        for at, speaker in product(
            (1795270000.0000153, 1795280400.000056), (True, False)
        ):
            with self.subTest(at=at, speaker=speaker):
                clock = {"now": at - 1}
                with patch("time.time", side_effect=lambda clock=clock: clock["now"]):
                    self.reset(("tv", "on" if speaker else "off", "off"))
                self.controller.mode.clock = lambda clock=clock: clock["now"]
                self.set_power_pair("on", "on")
                await self.hass.async_block_till_done()
                if speaker:
                    # Isolate speaker-exit ordering from an existing display lease.
                    await self.hass.services.async_call(
                        "ekf_appliances",
                        "remote_select",
                        {"pair": "tv", "explicit": False},
                        blocking=True,
                    )
                clock["now"] = at
                received_ms = at * 1000
                self.assertLess(received_ms / 1000, at)
                self.controller.physical_press("disney", at)
                self.assertFalse(self.controller.mode.audio)
                deadline = self.controller.mode.expires_at
                await self.hass.services.async_call(
                    "script",
                    "source_to_pc",
                    {"received_ms": received_ms},
                    blocking=True,
                )
                self.assertEqual(self.controller.mode.pair, "projector")
                self.assertEqual(
                    self.controller.mode.expires_at,
                    max(deadline, received_ms / 1000 + 60),
                )
                # A distinct newer intent must still beat the delayed source.
                clock["now"] = at + 0.00001
                await self.hass.services.async_call(
                    "ekf_appliances",
                    "remote_select",
                    {"pair": "tv"},
                    blocking=True,
                )
                deadline = self.controller.mode.expires_at
                await self.hass.services.async_call(
                    "script",
                    "source_to_pc",
                    {"received_ms": received_ms},
                    blocking=True,
                )
                self.assertEqual(self.controller.mode.pair, "tv")
                self.assertEqual(self.controller.mode.expires_at, deadline)

    async def test_source_selection_timestamp_does_not_replace_newer_intent(
        self,
    ) -> None:
        self.reset(("tv", "on", "off"))
        self.set_power_pair("on", "on")
        now = time.time()
        clock = {"now": now}
        self.controller.mode.clock = lambda: clock["now"]

        async def select(received_ms: float) -> Any:
            return await self.hass.services.async_call(
                "ekf_appliances",
                "remote_select",
                {"pair": "projector", "received_ms": received_ms},
                blocking=True,
                return_response=True,
            )

        def snapshot() -> tuple[Any, ...]:
            mode = self.controller.mode
            return (
                mode.pair,
                mode.native,
                mode.audio,
                mode.expires_at,
                mode.audio_expires_at,
                mode.pending,
            )

        await select(now * 1000)
        self.assertFalse(self.controller.mode.audio)
        self.assertEqual(self.controller.mode.pair, "projector")
        clock["now"] = now + 1
        await self.hass.services.async_call(
            "ekf_appliances",
            "remote_select",
            {"pair": "tv", "native": True},
            blocking=True,
        )
        clock["now"] = now + 2
        self.controller.physical_press("audio", now + 1.9)
        self.controller.physical_press("audio", now + 1.95)
        self.assertTrue(self.controller.mode.audio)
        before = snapshot()
        self.assertEqual(await select(now * 1000), {"pair": "tv", "native": True})
        self.assertEqual(snapshot(), before)
        self.controller.physical_press("audio", now + 2)
        self.assertFalse(self.controller.mode.audio)
        before = snapshot()
        await select(now * 1000)
        await select((now - 61) * 1000)
        self.assertEqual(snapshot(), before)
        clock["now"] = now + 3
        await select((now + 2.5) * 1000)
        self.assertEqual(self.controller.mode.pair, "projector")
        self.assertAlmostEqual(self.controller.mode.expires_at, now + 62.5, places=3)
        clock["now"] = now + 4.1
        self.controller.physical_press("input", now + 4)
        before = snapshot()
        await select((now + 2.5) * 1000)
        self.assertEqual(snapshot(), before)
        for invalid in (
            float("nan"),
            float("inf"),
            float("-inf"),
            0,
            -1,
            (clock["now"] + 1) * 1000,
        ):
            with (
                self.subTest(received_ms=invalid),
                self.assertRaises(HomeAssistantError),
            ):
                await select(invalid)
            self.assertEqual(snapshot(), before)
        self.assertEqual(self.appliance_calls(), [])

    async def test_explicit_display_service_moves_next_navigation_off_speaker(
        self,
    ) -> None:
        for pair, explicit in product(("tv", "projector"), (None, True)):
            with self.subTest(pair=pair, explicit=explicit):
                other = "projector" if pair == "tv" else "tv"
                self.reset((other, "on", "off"))
                self.hass.states.async_set(TV if pair == "tv" else PROJECTOR, "on")
                data = {"pair": pair}
                if explicit is not None:
                    data["explicit"] = explicit
                route = await self.hass.services.async_call(
                    "ekf_appliances",
                    "remote_select",
                    data,
                    blocking=True,
                    return_response=True,
                )
                self.assertEqual(route, {"pair": pair, "native": False})
                self.assertEqual(self.appliance_calls(), [])
                await self.run_automation("universal_remote_dispatcher", "right")
                expected = (
                    (
                        "remote.send_command",
                        {
                            "entity_id": ["remote.televizor"],
                            "command": "KEYCODE_DPAD_RIGHT",
                            "delay_secs": 0,
                        },
                    )
                    if pair == "tv"
                    else (
                        "kodi.call_method",
                        {"entity_id": "media_player.home", "method": "Input.Right"},
                    )
                )
                self.assertEqual(self.appliance_calls(), [expected])
                self.assertFalse(self.controller.mode.audio)
                self.assertEqual(self.controller.mode.audio_expires_at, 0)
                self.assertEqual(
                    self.hass.states.get("input_boolean.audio_mode").state, "off"
                )

    async def test_observed_display_service_keeps_speaker_focus(self) -> None:
        for pair, received in product(("tv", "projector"), (False, True)):
            with self.subTest(pair=pair, received=received):
                self.reset((pair, "on", "off"))
                self.hass.states.async_set(TV if pair == "tv" else PROJECTOR, "on")
                deadline = self.controller.mode.audio_expires_at
                data = {"pair": pair, "explicit": False}
                if received:
                    data["received_ms"] = (time.time() - 61) * 1000
                await self.hass.services.async_call(
                    "ekf_appliances",
                    "remote_select",
                    data,
                    blocking=True,
                )
                self.assertEqual(self.appliance_calls(), [])
                self.assertTrue(self.controller.mode.audio)
                self.assertEqual(self.controller.mode.audio_expires_at, deadline)
                await self.run_automation("universal_remote_dispatcher", "right")
                self.assertEqual(
                    self.appliance_calls(),
                    [("script.music_remote_command", {"command": "next"})],
                )

    async def test_explicit_display_service_keeps_captured_speaker_and_power_routes(
        self,
    ) -> None:
        self.reset(("tv", "on", "off"))
        self.hass.states.async_set(TV, "on")
        self.hass.states.async_set(PROJECTOR, "on")
        at = time.time()
        self.controller.physical_press("play", at)
        self.controller.physical_press("power", at + 0.001)
        await self.hass.services.async_call(
            "ekf_appliances", "remote_select", {"pair": "projector"}, blocking=True
        )
        power = await self.hass.services.async_call(
            "ekf_appliances",
            "remote_prepare",
            {"button": "power", "received_ms": (at + 0.001) * 1000},
            blocking=True,
            return_response=True,
        )
        self.assertEqual(set(power), {"pair", "native", "power_request_id"})
        self.assertEqual(power["pair"], "tv")
        self.assertFalse(power["native"])
        self.assertTrue(power["power_request_id"])
        self.assertEqual(self.appliance_calls(), [])
        await self.dispatch_captured("play", at)
        self.assertEqual(
            self.appliance_calls(),
            [("script.music_remote_command", {"command": "play_pause"})],
        )

    async def test_explicit_display_service_keeps_pending_audio_double_tap(
        self,
    ) -> None:
        self.reset()
        self.set_power_pair("on", "on")
        at = time.time()
        self.controller.mode.clock = lambda: at
        self.controller.physical_press("audio", at)
        await self.hass.services.async_call(
            "ekf_appliances", "remote_select", {"pair": "projector"}, blocking=True
        )
        first = await self.hass.services.async_call(
            "ekf_appliances",
            "remote_prepare",
            {"button": "audio", "received_ms": at * 1000},
            blocking=True,
            return_response=True,
        )
        self.assertEqual(first["pair"], "tv")
        self.assertEqual(first["audio_action"], "pending")
        self.controller.physical_press("audio", at + 0.3)
        await self.dispatch_captured("audio", at)
        await self.dispatch_captured("audio", at + 0.3)
        self.assertTrue(self.controller.mode.audio)
        self.assertEqual(self.appliance_calls(), [])

    async def test_audio_controls_use_the_music_owner_router(self) -> None:
        for button, command, extra in [
            ("left", "previous", {}),
            ("next", "next", {}),
            ("prev", "previous", {}),
            ("play", "play_pause", {}),
            ("ok", "play_pause", {}),
            ("mute", "play_pause", {}),
            ("0", "play_pause", {}),
            ("volume_up", "volume_up", {}),
            ("down", "volume_down", {}),
            ("1", "volume_set", {"volume_level": 0.1}),
            ("9", "volume_set", {"volume_level": 0.9}),
            ("info", "info", {}),
            ("apple_tv", "bluetooth_enable", {}),
        ]:
            with self.subTest(button=button):
                self.reset(("tv", "on", "off"))
                await self.scripts["audio_mode_dispatch"].async_run(
                    {"button": button}, context=Context()
                )
                calls = [
                    x
                    for x in self.appliance_calls()
                    if x[0] != "script.music_remote_command"
                    or x[1].get("command") not in {"beep_on", "beep_off"}
                ]
                self.assertEqual(
                    calls,
                    [("script.music_remote_command", {"command": command, **extra})],
                )
                self.assertEqual(
                    self.hass.states.get("input_boolean.audio_mode").state, "on"
                )

    async def test_non_speaker_keys_leave_lights_independent_and_restore_display_routing(
        self,
    ) -> None:
        for button in ("red", "green", "yellow", "home", "netflix", "youtube"):
            with self.subTest(button=button):
                self.reset()
                self.hass.states.async_set(TV, "on")
                await self.run_automation("universal_remote_dispatcher", button)
                expected = self.appliance_calls()
                self.assertTrue(expected)
                self.reset(("tv", "on", "off"))
                self.hass.states.async_set(TV, "on")
                await self.run_automation("universal_remote_dispatcher", button)
                self.assertEqual(self.appliance_calls(), expected)
                focus = self.hass.states.get("input_boolean.audio_mode")
                self.assertEqual(
                    focus.state, "on" if button in ("red", "green", "yellow") else "off"
                )
                self.assertEqual(
                    self.hass.states.get("input_text.audio_last_press_ms").state, "0"
                )

    async def test_one_physical_speaker_ok_hold_is_one_music_action_after_focus_changes(
        self,
    ) -> None:
        self.reset(("tv", "on", "off"))
        self.hass.states.async_set(TV, "on")
        mapper = RemoteMapper()
        now = time.time()
        mapper.feed(
            [
                {
                    "address": 0xBF00,
                    "command": 0xEA15,
                    "repeat": i > 0,
                    "offset": i * 0.108,
                }
                for i in range(5)
            ],
            now,
        )
        self.assertEqual([key for key, _ in mapper.event_times], ["ok", "ok_hold"])
        self.assertEqual(len(set(mapper.event_press_ids)), 1)
        reasons = []

        async def reject(call) -> None:
            reasons.append(call.data["reason"])

        self.hass.services.async_register("remote_announcements", "reject", reject)
        for (button, at), identity in zip(
            mapper.event_times, mapper.event_press_ids, strict=True
        ):
            self.controller.physical_press(button, at, press_id=str(identity))
            if button == "ok":
                # Change focus and power between frames, before either YAML run.
                self.hass.states.async_set("input_boolean.audio_mode", "off")
                self.hass.states.async_set(TV, "off")
        for button, at in mapper.event_times:
            await self.dispatch_captured(button, at)
        self.assertEqual(
            self.appliance_calls(),
            [("script.music_remote_command", {"command": "play_pause"})],
        )
        self.assertEqual(reasons, [])

    async def test_play_keeps_its_captured_owner_when_focus_changes_before_dispatch(
        self,
    ) -> None:
        for speaker_first in (True, False):
            with self.subTest(speaker_first=speaker_first):
                self.reset(("tv", "on" if speaker_first else "off", "off"))
                self.hass.states.async_set(TV, "on")
                now = time.time()
                self.controller.physical_press("play", now)
                if speaker_first:
                    self.controller.physical_press("home", now + 0.001)
                    await self.controller.async_prepare(
                        {"button": "home", "received_ms": (now + 0.001) * 1000}
                    )
                else:
                    self.hass.states.async_set("input_boolean.audio_mode", "on")
                    self.controller.refresh()
                await self.dispatch_captured("play", now)
                expected = (
                    ("script.music_remote_command", {"command": "play_pause"})
                    if speaker_first
                    else ("media_player.media_play_pause", {"entity_id": [TV]})
                )
                self.assertEqual(self.appliance_calls(), [expected])

    async def test_disney_projector_short_and_hold_leave_speaker_focus(self) -> None:
        for button in ("disney", "disney_hold"):
            with self.subTest(button=button):
                self.reset(("tv", "on", "off"))
                await self.run_automation("universal_remote_dispatcher", button)
                self.assertEqual(
                    self.hass.states.get("input_boolean.audio_mode").state, "off"
                )

    async def test_speaker_display_key_keeps_receive_time_power_rejection(self) -> None:
        for button in ("home", "netflix"):
            with self.subTest(button=button):
                self.reset(("tv", "on", "off"))
                self.hass.states.async_set(TV, "on", {"power_sync_target": False})
                now = time.time()
                self.controller.physical_press(button, now)
                self.hass.states.async_set(TV, "on")
                route = await self.controller.async_prepare(
                    {"button": button, "received_ms": now * 1000}
                )
                self.assertTrue(route.get("blocked"))
                self.assertEqual(
                    self.hass.states.get("input_boolean.audio_mode").state, "off"
                )
                self.assertEqual(self.appliance_calls(), [])

    async def test_unsupported_speaker_key_rejects_without_renewing_focus(self) -> None:
        self.reset(("tv", "on", "off"))
        reasons = []

        async def reject(call) -> None:
            reasons.append(call.data["reason"])

        self.hass.services.async_register("remote_announcements", "reject", reject)
        await self.run_automation("universal_remote_dispatcher", "unmapped_test_key")
        self.assertEqual(reasons, ["unsupported_speaker_button"])
        self.assertEqual(
            self.hass.states.get("input_text.audio_last_press_ms").state, "0"
        )
        self.assertEqual(self.hass.states.get("input_boolean.audio_mode").state, "on")
        self.assertEqual(self.appliance_calls(), [])

    async def test_audio_digit_then_up_both_control_speaker_until_back(self) -> None:
        self.reset(("tv", "on", "off"))
        for button in ("6", "up", "back"):
            await self.run_automation("universal_remote_dispatcher", button)
        self.assertEqual(
            self.appliance_calls(),
            [
                (
                    "script.music_remote_command",
                    {"command": "volume_set", "volume_level": 0.6},
                ),
                ("script.music_remote_command", {"command": "volume_up"}),
            ],
        )
        self.assertEqual(self.hass.states.get("input_boolean.audio_mode").state, "off")

    async def test_single_audio_after_leaving_speaker_mode_starts_music(self) -> None:
        for buttons in (("back",), ("volume_down", "audio")):
            with self.subTest(buttons=buttons):
                self.reset(("tv", "on", "off"))
                for button in buttons:
                    await self.run_automation("universal_remote_dispatcher", button)
                self.assertEqual(
                    self.hass.states.get("input_boolean.audio_mode").state, "off"
                )
                self.calls.clear()
                await self.run_automation("universal_remote_dispatcher", "audio")
                self.assertEqual(
                    self.appliance_calls(),
                    [
                        (
                            "script.music_remote_command",
                            {"command": "play_pause", "audio_received_ms": ANY},
                        )
                    ],
                )
                self.assertEqual(
                    self.hass.states.get("input_boolean.audio_mode").state, "off"
                )

    async def test_diagnostic_attribute_updates_do_not_replay_any_remote_automation(
        self,
    ) -> None:
        now = dt_util.utcnow()
        for identity, button in [
            ("universal_remote_dispatcher", "smart"),
            ("universal_remote_prime", "prime"),
            ("universal_remote_disney", "disney"),
        ]:
            with self.subTest(automation=identity):
                self.reset()
                deadline = self.controller.mode.expires_at
                attrs = {
                    "event_type": button,
                    "last_received": now.timestamp() - 1,
                    "receiver_enabled": True,
                    "last_error": None,
                }
                old = State(
                    "event.ekf_universal_remote",
                    (now - timedelta(seconds=1)).isoformat(),
                    attrs,
                )
                current = State(
                    old.entity_id, old.state, {**attrs, "last_rearmed": now.timestamp()}
                )
                await self.run_automation(
                    identity,
                    button,
                    trigger_override={
                        "platform": "state",
                        "entity_id": old.entity_id,
                        "from_state": old,
                        "to_state": current,
                    },
                )
                self.assertEqual(self.appliance_calls(), [])
                self.assertEqual(self.controller.mode.expires_at, deadline)

    async def test_first_fresh_event_after_unknown_passes_each_remote_guard(
        self,
    ) -> None:
        now = dt_util.utcnow()
        for identity, button in [
            ("universal_remote_dispatcher", "smart"),
            ("universal_remote_prime", "prime"),
            ("universal_remote_disney", "disney"),
        ]:
            with self.subTest(automation=identity):
                old = State(
                    "event.ekf_universal_remote",
                    "unknown",
                    last_updated=now - timedelta(seconds=1),
                )
                current = State(
                    old.entity_id,
                    now.isoformat(),
                    {
                        "event_type": button,
                        "last_received": now.timestamp(),
                        "receiver_enabled": True,
                    },
                )
                config = next(
                    item for item in self.doc["automation"] if item["id"] == identity
                )
                guard = Template(config["condition"][0]["value_template"], self.hass)
                self.assertIs(
                    guard.async_render(
                        {"trigger": {"from_state": old, "to_state": current}}
                    ),
                    expr2=True,
                )

    async def test_normal_transport_never_falls_back_to_speaker(self) -> None:
        for pair, native, state, button in product(
            ("tv", "projector"),
            ("off", "on"),
            ("off", "idle", "on", "playing", "paused", "buffering"),
            ("play", "prev", "next", "volume_up", "volume_down", "mute"),
        ):
            with self.subTest(pair=pair, native=native, state=state, button=button):
                self.reset((pair, "off", native))
                self.hass.states.async_set(TV, state, {"is_volume_muted": False})
                self.hass.states.async_set("media_player.projector", state)
                self.hass.states.async_set(
                    "media_player.home", state, {"is_volume_muted": False}
                )
                self.hass.states.async_set(
                    "media_player.ue48j5500_ue48j5500_network",
                    state,
                    {"is_volume_muted": False},
                )
                await self.run_automation("universal_remote_dispatcher", button)
                self.assertFalse(
                    any(x[0] == "script.music_remote_command" for x in self.calls)
                )
                calls = self.appliance_calls()
                if state == "off":
                    self.assertEqual(calls, [])
                    continue
                self.assertEqual(len(calls), 1)
                target = self.expected_transport_target(pair, native, button)
                self.assertEqual(calls[0][1].get("entity_id"), [target])


if __name__ == "__main__":
    unittest.main()
