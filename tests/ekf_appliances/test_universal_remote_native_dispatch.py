# Copyright (C) 2026 alex-mextner
"""Execute the living-room remote package against real HA script/template helpers."""

from __future__ import annotations

import asyncio
import time
import unittest
from datetime import timedelta
from itertools import product
from types import SimpleNamespace
from typing import Any
from unittest.mock import ANY, patch

import test_universal_remote_runtime as fixture
import yaml
from homeassistant.core import (
    Context,
    ServiceCall,
    State,
    SupportsResponse,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.script import Script, script_stack_cv
from homeassistant.util import dt as dt_util
from test_universal_remote_runtime import (
    AC,
    GLOBUS,
    PACKAGE,
    PROJECTOR,
    TV,
    controller_module,
    runtime_module,
)

from custom_components.ekf_appliances.ir_decode import RemoteMapper
from custom_components.remote_announcements.rejection import CueResult, RejectionQueue


class UniversalRemoteNativeDispatchTests(fixture.UniversalRemoteFixture):
    """Exercise native target dispatch, feedback and spoken mode changes."""

    async def test_input_single_switches_pair_without_power_action(self) -> None:
        self.reset()
        await self.scripts["remote_modes_prepare"].async_run(
            {"button": "input"}, context=Context()
        )
        self.assertEqual(
            self.hass.states.get("input_select.universal_remote_pair").state, "tv"
        )
        await asyncio.sleep(1.1)
        self.assertEqual(
            self.hass.states.get("input_select.universal_remote_pair").state,
            "projector",
        )
        self.assertEqual(
            self.hass.states.get("input_boolean.universal_remote_native_target").state,
            "off",
        )
        self.assertEqual(self.appliance_calls(), [])

    async def test_input_double_keeps_pair_and_toggles_native_target(self) -> None:
        for pair in ("tv", "projector"):
            self.reset((pair, "off", "off"))
            await self.scripts["remote_modes_prepare"].async_run(
                {"button": "input"}, context=Context()
            )
            stamp = self.controller.mode.pending.at * 1000
            self.controller.physical_press("input", (stamp + 1000) / 1000)
            await self.scripts["remote_modes_prepare"].async_run(
                {"button": "input", "received_ms": stamp + 1000}, context=Context()
            )
            self.assertEqual(
                self.hass.states.get("input_select.universal_remote_pair").state, pair
            )
            self.assertEqual(
                self.hass.states.get(
                    "input_boolean.universal_remote_native_target"
                ).state,
                "on",
            )
            await asyncio.sleep(1.1)
            self.assertEqual(
                self.hass.states.get("input_select.universal_remote_pair").state, pair
            )
            self.assertEqual(self.appliance_calls(), [])

    async def test_following_command_flushes_pending_input_without_later_switch(
        self,
    ) -> None:
        self.reset()
        self.set_power_pair("on", "on")
        await self.scripts["remote_modes_prepare"].async_run(
            {"button": "input"}, context=Context()
        )
        await self.run_automation("universal_remote_dispatcher", "up")
        self.assertEqual(
            self.hass.states.get("input_select.universal_remote_pair").state,
            "projector",
        )
        self.assertEqual(
            self.appliance_calls(),
            [
                (
                    "kodi.call_method",
                    {"entity_id": "media_player.home", "method": "Input.Up"},
                )
            ],
        )
        await asyncio.sleep(1.1)
        self.assertEqual(
            self.hass.states.get("input_select.universal_remote_pair").state,
            "projector",
        )

    async def test_projector_expiry_returns_tv_and_does_not_power_anything(
        self,
    ) -> None:
        self.reset(("projector", "off", "on"))
        self.controller.mode.expires_at = time.time() - 1
        self.hass.states.async_set("timer.universal_remote_projector", "idle")
        await self.scripts["remote_modes_prepare"].async_run(
            {"button": "projector_timeout"}, context=Context()
        )
        self.assertEqual(
            self.hass.states.get("input_select.universal_remote_pair").state, "tv"
        )
        self.assertEqual(
            self.hass.states.get("input_boolean.universal_remote_native_target").state,
            "off",
        )
        self.assertEqual(self.appliance_calls(), [])

    async def test_stale_projector_timer_does_not_exit_refreshed_mode(self) -> None:
        self.reset(("projector", "off", "on"))
        await self.scripts["remote_modes_prepare"].async_run(
            {"button": "projector_timeout"}, context=Context()
        )
        self.assertEqual(
            self.hass.states.get("input_select.universal_remote_pair").state,
            "projector",
        )

    async def test_every_remote_action_refreshes_exactly_sixty_seconds(self) -> None:
        for button, audio in [
            ("up", "off"),
            ("volume_up", "off"),
            ("power", "on"),
            ("smart", "off"),
            ("prime", "off"),
            ("channel_up", "off"),
            ("volume_up", "on"),
            ("audio", "off"),
            ("disney", "off"),
        ]:
            with self.subTest(button=button, audio=audio):
                self.reset(("projector", audio, "off"))
                self.set_power_pair("on", "on")
                self.controller.mode.expires_at = time.time() + 1
                received_ms = time.time() * 1000
                await self.prepare_mode(button, received_ms=received_ms)
                self.assertAlmostEqual(
                    self.controller.mode.expires_at, received_ms / 1000 + 60, places=6
                )
                self.assertEqual(
                    self.hass.states.get(
                        "input_text.universal_remote_focus_seconds"
                    ).state,
                    "60",
                )

    async def test_navigation_uses_four_exact_targets_and_kodi_ok(self) -> None:
        for pair, native, direction, action, target, command in [
            (
                "tv",
                False,
                "ok",
                "remote.send_command",
                "remote.televizor",
                "KEYCODE_DPAD_CENTER",
            ),
            (
                "tv",
                True,
                "ok",
                "remote.send_command",
                "remote.ue48j5500_ue48j5500",
                "KEY_ENTER",
            ),
            (
                "projector",
                False,
                "ok",
                "kodi.call_method",
                "media_player.home",
                "Input.Select",
            ),
            ("projector", True, "ok", "button.press", "button.projector_ok", None),
        ]:
            with self.subTest(pair=pair, native=native):
                self.reset()
                self.set_power_pair("on", "on")
                await self.scripts["remote_nav"].async_run(
                    {"direction": direction, "pair": pair, "native": native},
                    context=Context(),
                )
                calls = self.appliance_calls()
                self.assertEqual(len(calls), 1)
                self.assertEqual(calls[0][0], action)
                self.assertIn(target, calls[0][1]["entity_id"])
                if command is not None:
                    self.assertEqual(
                        calls[0][1].get("command", calls[0][1].get("method")), command
                    )

    async def test_cc_exit_always_opens_home_and_back_remains_back(self) -> None:
        self.reset()
        self.set_power_pair("on", "off")
        await self.run_automation("universal_remote_dispatcher", "exit")
        await self.run_automation("universal_remote_dispatcher", "back")
        self.assertEqual(
            self.appliance_calls(),
            [
                (
                    "remote.send_command",
                    {
                        "entity_id": ["remote.televizor"],
                        "command": "KEYCODE_HOME",
                        "delay_secs": 0,
                    },
                ),
                (
                    "remote.send_command",
                    {
                        "entity_id": ["remote.televizor"],
                        "command": "KEYCODE_BACK",
                        "delay_secs": 0,
                    },
                ),
            ],
        )

    async def test_rapid_navigation_volume_and_delete_are_not_dropped_or_debounced(
        self,
    ) -> None:
        for button, service, command in [
            ("up", "remote.send_command", "KEYCODE_DPAD_UP"),
            ("volume_up", "media_player.volume_up", None),
            ("dash", "androidtv_remote.send_text", "delete_backward"),
        ]:
            with self.subTest(button=button):
                self.reset()
                self.set_power_pair("on", "off")
                # Real HA Script queues and templates, with only external device
                # services replaced. A one-second/key delay cannot fit this bound.
                await asyncio.wait_for(
                    asyncio.gather(
                        *(
                            self.run_automation("universal_remote_dispatcher", button)
                            for _ in range(12)
                        )
                    ),
                    2.0,
                )
                self.assert_rapid_calls(self.appliance_calls(), service, command)

    async def test_input_after_double_window_is_two_singles_not_native_toggle(
        self,
    ) -> None:
        self.reset()
        await self.scripts["remote_modes_prepare"].async_run(
            {"button": "input"}, context=Context()
        )
        stamp = self.controller.mode.pending.at * 1000
        self.controller.physical_press("input", (stamp + 1001) / 1000)
        await self.scripts["remote_modes_prepare"].async_run(
            {"button": "input", "received_ms": stamp + 1001}, context=Context()
        )
        self.assertEqual(
            self.hass.states.get("input_select.universal_remote_pair").state,
            "projector",
        )
        self.assertEqual(
            self.hass.states.get("input_boolean.universal_remote_native_target").state,
            "off",
        )
        # Flush the second single with an immediate next command.
        await self.scripts["remote_modes_prepare"].async_run(
            {"button": "right"}, context=Context()
        )
        self.assertEqual(
            self.hass.states.get("input_select.universal_remote_pair").state, "tv"
        )
        self.assertEqual(self.appliance_calls(), [])

    async def test_physical_audio_bursts_keep_the_capture_order(self) -> None:
        for dismissal in ("audio", "back", "exit"):
            with self.subTest(dismissal=dismissal):
                self.reset(("tv", "on", "off"))
                self.hass.states.async_set(TV, "on")
                at = time.time() - 1
                self.controller.physical_press(dismissal, at)
                self.controller.physical_press("play", at + 0.1)
                self.assertFalse(self.controller.mode.audio)
                # Dispatch in reverse: neither press can adopt the other's owner.
                await self.dispatch_captured("play", at + 0.1)
                await self.dispatch_captured(dismissal, at)
                self.assertEqual(
                    self.appliance_calls(),
                    [("media_player.media_play_pause", {"entity_id": [TV]})],
                )
        self.reset()
        at = time.time() - 1
        with patch.object(self.controller, "async_mirror", return_value=None):
            for button, offset in (("audio", 0), ("audio", 0.3), ("play", 0.4)):
                self.controller.physical_press(button, at + offset)
        self.assertTrue(self.controller.mode.audio)
        self.assertEqual(self.hass.states.get("input_boolean.audio_mode").state, "off")
        for button, offset in (("play", 0.4), ("audio", 0.3), ("audio", 0)):
            await self.dispatch_captured(button, at + offset)
        self.assertEqual(
            self.appliance_calls(),
            [("script.music_remote_command", {"command": "play_pause"})],
        )
        self.assertTrue(self.controller.mode.audio)
        # A later Home must not reinterpret Audio's already captured dismissal.
        self.hass.states.async_set(TV, "on")
        self.controller.physical_press("audio", at + 0.5)
        self.controller.physical_press("home", at + 0.6)
        await self.dispatch_captured("home", at + 0.6)
        await self.dispatch_captured("audio", at + 0.5)
        self.assertFalse(self.controller.mode.audio)
        self.assertEqual(
            sum(name == "script.music_remote_command" for name, _ in self.calls), 1
        )

    async def test_physical_single_audio_waits_for_the_window_then_runs_once(
        self,
    ) -> None:
        self.reset()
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
        self.assertFalse(self.controller.mode.audio)
        self.assertEqual(
            await self.controller.async_prepare({"button": "audio"}),
            {"pair": "tv", "native": False},
        )

    async def test_speaker_capture_renews_before_expiry_and_ignores_a_stale_ack(
        self,
    ) -> None:
        self.reset()
        now = time.time()
        self.controller.mode.clock = lambda: now
        entered, release = asyncio.Event(), asyncio.Event()

        async def delayed_on(_call: ServiceCall) -> None:
            entered.set()
            await release.wait()
            self.capture_boolean("turn_on", "input_boolean.audio_mode", None, {})
            self.controller.refresh()

        self.hass.services.async_register("input_boolean", "turn_on", delayed_on)
        self.controller.physical_press("audio", now - 0.5)
        self.controller.physical_press("audio", now)
        old_deadline = self.controller.mode.audio_expires_at
        self.controller.physical_press("play", now + 59.9)
        # A timer processing a ready receiver burst sees the renewed lease prior
        # to the delayed YAML/control helper writing anything.
        now = old_deadline + 0.01
        self.controller.refresh()
        self.assertTrue(self.controller.mode.audio)
        self.assertAlmostEqual(
            self.controller.mode.audio_expires_at, old_deadline + 59.9
        )
        # An in-flight ON projection returns after capture already dismissed.
        mirror = asyncio.create_task(self.controller.async_mirror())
        try:
            await asyncio.wait_for(entered.wait(), 1)
            self.controller.physical_press("back", now)
        finally:
            release.set()
            await mirror
        await self.controller.async_mirror()
        self.assertFalse(self.controller.mode.audio)
        self.assertEqual(self.hass.states.get("input_boolean.audio_mode").state, "off")
        # External compatibility selection starts its own bounded lease.
        self.hass.states.async_set("input_boolean.audio_mode", "on")
        self.controller.refresh()
        self.assertTrue(self.controller.mode.audio)
        now += 60
        self.controller.refresh()
        self.assertFalse(self.controller.mode.audio)

    async def test_direct_speaker_activity_renews_but_delayed_physical_dispatch_does_not(
        self,
    ) -> None:
        self.reset(("tv", "on", "off"))
        now = time.time()
        self.controller.mode.clock = lambda: now
        captured = now - 0.4
        self.controller.physical_press("play", captured)
        now += 10
        await self.dispatch_captured("play", captured)
        await self.hass.async_block_till_done()
        self.assertAlmostEqual(self.controller.mode.audio_expires_at, captured + 60)
        await self.scripts["audio_mode_dispatch"].async_run(
            {"button": "play"}, context=Context()
        )
        await self.hass.async_block_till_done()
        self.assertAlmostEqual(self.controller.mode.audio_expires_at, now + 60)

    async def test_missing_physical_capture_never_extends_speaker_focus(self) -> None:
        for evicted in (False, True):
            with self.subTest(evicted=evicted):
                self.reset()
                await self.hass.async_block_till_done()
                clock = SimpleNamespace(now=time.time() - 30)
                self.controller.mode.clock = lambda clock=clock: clock.now
                self.controller.physical_press("audio", clock.now - 0.5)
                self.controller.physical_press("audio", clock.now)
                deadline = clock.now + 60
                # Still inside the dispatcher's five-second freshness window,
                # but a late dispatch must not become new speaker activity.
                received = clock.now + 28
                if evicted:
                    self.controller.physical_press("play", received)
                    deadline = received + 60
                    # Real, independent light captures evict this old Play without
                    # renewing speaker activity or dispatching any hardware action.
                    for index in range(controller_module._CAPTURED_ROUTE_LIMIT):
                        self.controller.physical_press(
                            "red", received + (index + 1) / 1000
                        )
                await self.controller.async_mirror()
                await self.hass.async_block_till_done()
                self.assertNotIn(
                    self.controller._capture_key("play", received * 1000),
                    self.controller._captured_routes,
                )
                self.calls.clear()
                clock.now += 30
                await self.dispatch_captured("play", received)
                await self.hass.async_block_till_done()
                self.assertEqual(
                    self.appliance_calls(),
                    [],
                )
                clock.now = deadline + 0.01
                self.controller.refresh()
                await self.controller.async_mirror()
                self.assertFalse(self.controller.mode.audio)
                self.assertEqual(
                    self.hass.states.get("input_boolean.audio_mode").state, "off"
                )

    async def test_audio_double_tap_has_no_single_play_side_effect_and_needs_no_hold(
        self,
    ) -> None:
        self.reset()
        first = asyncio.create_task(
            self.scripts["audio_mode_handle_press"].async_run({}, context=Context())
        )
        await asyncio.sleep(0.05)
        await self.scripts["audio_mode_handle_press"].async_run({}, context=Context())
        await first
        self.assertEqual(self.hass.states.get("input_boolean.audio_mode").state, "on")
        self.assertFalse(
            any(
                data.get("command") == "play_pause"
                for action, data in self.calls
                if action == "script.music_remote_command"
            )
        )
        await self.scripts["audio_mode_handle_press"].async_run({}, context=Context())
        self.assertEqual(self.hass.states.get("input_boolean.audio_mode").state, "off")

    async def test_input_single_at_projector_expiry_does_not_reenter_projector(
        self,
    ) -> None:
        self.reset(("projector", "off", "on"))
        await self.scripts["remote_modes_prepare"].async_run(
            {"button": "input"}, context=Context()
        )
        self.controller.mode.expires_at = time.time() - 1
        await self.scripts["remote_modes_prepare"].async_run(
            {"button": "projector_timeout"}, context=Context()
        )
        await asyncio.sleep(1.1)
        self.assertEqual(
            self.hass.states.get("input_select.universal_remote_pair").state, "tv"
        )
        self.assertEqual(
            self.hass.states.get("input_boolean.universal_remote_native_target").state,
            "off",
        )
        self.assertEqual(self.appliance_calls(), [])

    async def test_double_input_at_expiry_keeps_first_pair_and_toggles_first_target(
        self,
    ) -> None:
        self.reset(("projector", "off", "off"))
        await self.scripts["remote_modes_prepare"].async_run(
            {"button": "input"}, context=Context()
        )
        stamp = self.controller.mode.pending.at * 1000
        self.controller.mode.expires_at = time.time() - 1
        await self.scripts["remote_modes_prepare"].async_run(
            {"button": "projector_timeout"}, context=Context()
        )
        self.assertEqual(
            self.hass.states.get("input_select.universal_remote_pair").state, "tv"
        )
        self.controller.physical_press("input", (stamp + 500) / 1000)
        await self.scripts["remote_modes_prepare"].async_run(
            {"button": "input", "received_ms": stamp + 500}, context=Context()
        )
        self.assertEqual(
            self.hass.states.get("input_select.universal_remote_pair").state,
            "projector",
        )
        self.assertEqual(
            self.hass.states.get("input_boolean.universal_remote_native_target").state,
            "on",
        )
        self.assertEqual(self.appliance_calls(), [])

    async def test_unknown_player_mute_does_not_guess_and_native_tv_uses_toggle(
        self,
    ) -> None:
        for pair in ("tv", "projector"):
            self.reset((pair, "off", "off"))
            await self.scripts["remote_volume"].async_run(
                {"command": "mute", "pair": pair, "native": False}, context=Context()
            )
            self.assertEqual(self.appliance_calls(), [])
        self.hass.states.async_set(TV, "on")
        await self.scripts["remote_volume"].async_run(
            {"command": "mute", "pair": "tv", "native": True}, context=Context()
        )
        self.assertEqual(
            self.appliance_calls(),
            [
                (
                    "remote.send_command",
                    {
                        "entity_id": ["remote.ue48j5500_ue48j5500"],
                        "command": "KEY_MUTE",
                        "delay_secs": 0,
                    },
                )
            ],
        )

    async def test_native_target_backspace_does_not_leak_to_player(self) -> None:
        for pair in ("tv", "projector"):
            self.reset((pair, "off", "on"))
            await self.scripts["t9_backspace"].async_run(
                {"pair": pair, "native": True}, context=Context()
            )
            self.assertEqual(self.appliance_calls(), [])

    async def test_legacy_launch_and_tv_transport_use_fixed_pairs_without_hdmi_switching(
        self,
    ) -> None:
        legacy = yaml.safe_load((PACKAGE.parents[1] / "scripts.yaml").read_text())
        for source, name in product(
            ("chromecast", "pc", "projector"),
            ("vkliuchi_serialy", "vkliuchi_hromkast", "tv_pause", "tv_play"),
        ):
            with self.subTest(source=source, name=name):
                self.reset(("projector", "off", "on"))
                self.hass.states.async_set("input_text.tv_source", source)
                config = legacy[name]
                script = Script(
                    self.hass, cv.SCRIPT_SCHEMA(config["sequence"]), name, "script"
                )
                await script.async_run({}, context=Context())
                action = {"tv_pause": "media_pause", "tv_play": "media_play"}.get(
                    name, "turn_on"
                )
                target = "media_player.projector" if name == "vkliuchi_serialy" else TV
                self.assertEqual(
                    self.appliance_calls(),
                    [("media_player." + action, {"entity_id": [target]})],
                )
                self.assertEqual(
                    self.hass.states.get("input_select.universal_remote_pair").state,
                    "projector",
                )
                self.assertEqual(
                    self.hass.states.get("input_text.tv_source").state, source
                )

    async def test_legacy_music_switches_target_living_room_station_and_named_sources(
        self,
    ) -> None:
        legacy = yaml.safe_load((PACKAGE.parents[1] / "scripts.yaml").read_text())
        for name, source in [
            ("igraj_na_teleke", "Телевизор"),
            ("igraj_na_kolonke", "Станция"),
        ]:
            self.reset()
            config = legacy[name]
            script = Script(
                self.hass, cv.SCRIPT_SCHEMA(config["sequence"]), name, "script"
            )
            await script.async_run({}, context=Context())
            self.assertEqual(
                self.appliance_calls(),
                [
                    (
                        "media_player.select_source",
                        {
                            "entity_id": ["media_player.yandex_station_m0011hm00z86hg"],
                            "source": source,
                        },
                    ),
                ],
            )

    async def test_t9_cycles_are_serialized_text_edit_not_back_navigation(self) -> None:
        self.reset()
        self.set_power_pair("on", "off")
        await self.scripts["t9_send_char"].async_run(
            {"char": "b", "mode": "cycle", "pair": "tv", "native": False},
            context=Context(),
        )
        self.assertEqual(
            self.appliance_calls(),
            [
                (
                    "androidtv_remote.send_text",
                    {
                        "entity_id": ["remote.televizor"],
                        "operation": "replace_previous",
                        "text": "b",
                    },
                ),
            ],
        )

    async def test_explicit_audio_mode_keeps_music_ownership_during_av_playback(
        self,
    ) -> None:
        self.reset(("tv", "on", "off"))
        self.hass.states.async_set(TV, "playing")
        await self.run_automation("universal_remote_dispatcher", "play")
        commands = [
            data
            for action, data in self.calls
            if action == "script.music_remote_command"
            and data.get("command") not in {"beep_on", "beep_off"}
        ]
        self.assertEqual(commands, [{"command": "play_pause"}])
        self.assertEqual(self.hass.states.get("input_boolean.audio_mode").state, "on")
        self.assertEqual(
            [x for x in self.calls if x[0].startswith("media_player.")], []
        )

    async def test_music_owner_play_starts_empty_station_and_resumes_or_pauses_tracks(
        self,
    ) -> None:
        package = yaml.safe_load(PACKAGE.with_name("music_remote.yaml").read_text())
        command = Script(
            self.hass,
            cv.SCRIPT_SCHEMA(package["script"]["music_remote_command"]["sequence"]),
            "music_remote_command",
            "script",
        )
        stock = "media_player.yandex_station_m0011hm00z86hg"
        ma = "media_player.music_assistant_queue"
        route = {"entity_id": stock, "owner": "speaker", "speaker_backend": "yandex"}

        async def resolve(_call: ServiceCall) -> dict[str, str]:
            return route

        self.hass.services.async_register(
            "script",
            "music_remote_resolve",
            resolve,
            supports_response=SupportsResponse.ONLY,
        )
        self.hass.services.async_register("media_player", "play_media", self.capture)
        for entity, state, attrs, expected in [
            (
                stock,
                "paused",
                {"alice_state": "IDLE", "media_content_id": ""},
                "play_media",
            ),
            (stock, "idle", {"alice_state": "IDLE"}, "play_media"),
            (stock, "idle", {"alice_state": "SPEAKING"}, "play_media"),
            (stock, "playing", {"alice_state": "SPEAKING"}, "play_media"),
            (stock, "playing", {"alice_state": "NONE"}, "play_media"),
            (stock, "playing", {"alice_state": "IDLE"}, "media_pause"),
            (
                stock,
                "playing",
                {"alice_state": "NONE", "media_content_type": "radio"},
                "media_pause",
            ),
            (
                stock,
                "playing",
                {"alice_state": "SPEAKING", "media_title": "Track"},
                "media_pause",
            ),
            (
                stock,
                "playing",
                {"alice_state": "SPEAKING", "assumed_state": True},
                "media_pause",
            ),
            (
                stock,
                "paused",
                {"alice_state": "NONE", "media_content_type": "music"},
                "media_play",
            ),
            (stock, "paused", {"assumed_state": True}, "media_play"),
            (stock, "paused", {}, "media_play"),
            (stock, "idle", {"assumed_state": True}, "media_play"),
            (stock, "paused", {"media_content_id": "1234"}, "media_play"),
            (stock, "paused", {"media_title": "Current track"}, "media_play"),
            (stock, "playing", {}, "media_pause"),
            (ma, "paused", {}, "media_play"),
        ]:
            with self.subTest(entity=entity, state=state, attrs=attrs):
                route.update(
                    entity_id=entity, owner="ma" if entity == ma else "speaker"
                )
                self.hass.states.async_set(
                    entity, state, {"supported_features": 1 | 512 | 16384, **attrs}
                )
                self.calls.clear()
                await command.async_run({"command": "play_pause"}, context=Context())
                data = {"entity_id": entity}
                if expected == "play_media":
                    data.update(
                        media_content_type="command",
                        media_content_id="Включи мою волну",
                    )
                self.assertEqual(
                    [
                        call
                        for call in self.calls
                        if call[0].startswith("media_player.")
                    ],
                    [(f"media_player.{expected}", data)],
                )
        route.update(entity_id=stock, owner="speaker")
        for state in ("unknown", "unavailable"):
            with self.subTest(state=state):
                self.hass.states.async_set(stock, state)
                self.calls.clear()
                result = await command.async_run(
                    {"command": "play_pause"}, context=Context()
                )
                self.assertIsNone(result.service_response)
                self.assertEqual(self.calls, [])

    async def test_reconnected_receiver_does_not_replay_recent_cached_button(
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
                old = State(
                    "event.ekf_universal_remote",
                    "unavailable",
                    last_updated=now - timedelta(milliseconds=500),
                )
                current = State(
                    old.entity_id,
                    (now - timedelta(seconds=1)).isoformat(),
                    {
                        "event_type": button,
                        "last_received": now.timestamp() - 1,
                        "receiver_enabled": True,
                    },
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

    async def test_automatic_route_follows_confirmed_screen_states(self) -> None:
        for tv, projector, expected in [
            ("off", "off", "tv"),
            ("off", "on", "projector"),
            ("on", "off", "tv"),
            ("on", "on", "tv"),
            ("unknown", "on", "tv"),
        ]:
            with self.subTest(tv=tv, projector=projector):
                self.reset()
                self.clear_explicit_focus()
                self.set_power_pair(tv, projector)
                self.assertEqual(
                    await self.prepare_mode("power_state"),
                    {"pair": expected, "native": False},
                )
                self.assertEqual(self.appliance_calls(), [])

    async def test_focus_expires_without_a_following_key_or_yaml_timer(self) -> None:
        self.reset()
        # Accelerate the real asyncio scheduler; deterministic unit tests enforce
        # the production duration of exactly 60 seconds and boundary cases.
        with patch.dict(
            self.controller.mode.select.__globals__, {"LEASE_SECONDS": 0.03}
        ):
            await self.scripts["remote_mode_select_pair"].async_run(
                {"pair": "projector", "native": True, "lease_seconds": 300},
                context=Context(),
            )
        await asyncio.sleep(0.08)
        await self.hass.async_block_till_done()
        self.assertEqual(self.controller.mode.target, "chromecast")
        self.assertEqual(
            self.hass.states.get("input_select.universal_remote_pair").state, "tv"
        )
        self.assertEqual(
            self.hass.states.get("input_boolean.universal_remote_native_target").state,
            "off",
        )
        self.assertEqual(self.appliance_calls(), [])

    async def test_selected_display_off_invalidates_focus_immediately(self) -> None:
        self.reset(("projector", "off", "on"))
        self.set_power_pair("on", "on")
        await self.prepare_mode("power_state")
        self.set_power_pair("on", "off")
        await self.hass.async_block_till_done()
        self.assertEqual(self.controller.mode.target, "chromecast")
        self.assertEqual(self.controller.mode.expires_at, 0)
        self.assertEqual(self.appliance_calls(), [])

    async def test_single_input_selects_either_off_pair_without_waking(
        self,
    ) -> None:
        for tv, projector in [("on", "off"), ("off", "on")]:
            with self.subTest(tv=tv, projector=projector):
                self.reset()
                self.clear_explicit_focus()
                self.set_power_pair(tv, projector)
                await self.prepare_mode("input")
                route = await self.prepare_mode("up")
                await self.hass.async_block_till_done()
                selected = "projector" if tv == "on" else "tv"
                self.assertEqual(
                    route,
                    {"pair": selected, "native": False, "blocked": f"{selected}_off"},
                )
                self.assertEqual(self.appliance_calls(), [])
                self.assertLessEqual(self.controller.mode.expires_at - time.time(), 60)
                self.assertEqual(
                    self.hass.states.get(
                        "input_text.universal_remote_focus_seconds"
                    ).state,
                    "60",
                )

    async def test_pending_boot_does_not_extend_expired_focus(self) -> None:
        self.reset(("projector", "off", "off"))
        self.set_power_pair("on", "off", power_sync_target=True)
        self.controller.mode.expires_at = time.time() - 1
        self.assertEqual(
            await self.prepare_mode("power_state"), {"pair": "tv", "native": False}
        )
        self.assertEqual(self.appliance_calls(), [])

    async def test_logical_press_rejections_cue_once_and_preserve_fast_taps(
        self,
    ) -> None:
        self.reset()
        played = []

        async def play(item) -> CueResult:
            played.append(item.press_id)
            return CueResult("completed")

        queue = RejectionQueue(play, report=lambda *_: None)

        async def reject(call) -> None:
            queue.submit(call.data["reason"], call.data.get("press_id"))

        self.hass.services.async_register("remote_announcements", "reject", reject)
        mapper = RemoteMapper()
        now = time.time()
        try:
            for command, offset, repeat in [
                (0xEA15, 0.0, False),
                (0xEA15, 0.108, True),
                (0xEA15, 0.216, True),
                (0xE916, 1.0, False),
                (0xE916, 1.220, True),
                (0xE916, 1.300, False),
            ]:
                mapper.feed(
                    [
                        {
                            "address": 0xBF00,
                            "command": command,
                            "repeat": repeat,
                            "offset": 0,
                        }
                    ],
                    now + offset,
                )
                for (button, captured_at), identity in zip(
                    mapper.event_times, mapper.event_press_ids, strict=True
                ):
                    self.controller.physical_press(
                        button, captured_at, press_id=f"Odroid:{identity}"
                    )
                    route = await self.controller.async_prepare(
                        {"button": button, "received_ms": captured_at * 1000}
                    )
                    self.assertEqual(route["blocked"], "tv_off")
            await queue.drain()
            self.assertEqual(len(played), 3)
            self.assertEqual(queue.counts["duplicates"], 2)
            self.assertEqual(self.appliance_calls(), [])
        finally:
            await queue.stop(0.1)

    async def test_nested_ac_t9_and_failed_dispatch_share_logical_press_feedback(
        self,
    ) -> None:
        for scenario, button, reason in (
            ("ac", "channel_up", "ac_setpoint_limit"),
            ("text", "dash", "text_edit_requires_player"),
            ("failure", "volume_up", "command_failed"),
        ):
            with self.subTest(scenario=scenario):
                self.reset(("tv", "off", "on"), target=30)
                self.hass.states.async_set(TV, "on")
                played, feedback = [], []

                async def play(item, played=played) -> CueResult:
                    played.append(item.press_id)
                    return CueResult("completed")

                queue = RejectionQueue(play, report=lambda *_: None)

                async def reject(call, feedback=feedback, queue=queue) -> None:
                    feedback.append(dict(call.data))
                    queue.submit(call.data["reason"], call.data.get("press_id"))

                async def fail_volume(_call) -> None:
                    message = "native volume unavailable"
                    raise HomeAssistantError(message)

                self.hass.services.async_register(
                    "remote_announcements", "reject", reject
                )
                if scenario == "failure":
                    self.hass.services.async_register(
                        "remote", "send_command", fail_volume
                    )
                identities = [
                    f"Odroid:{scenario}:held",
                    f"Odroid:{scenario}:held",
                    f"Odroid:{scenario}:tap",
                ]
                try:
                    for identity in identities:
                        operation = self.run_automation(
                            "universal_remote_dispatcher", button, press_id=identity
                        )
                        if scenario == "failure":
                            with self.assertRaisesRegex(
                                HomeAssistantError, "native volume unavailable"
                            ):
                                await operation
                        else:
                            await operation
                    await queue.drain()
                    self.assertEqual(
                        [item["reason"] for item in feedback], [reason] * 3
                    )
                    self.assertEqual(
                        [item["press_id"] for item in feedback], identities
                    )
                    self.assertEqual(played, [identities[0], identities[2]])
                    self.assertEqual(queue.counts["duplicates"], 1)
                finally:
                    await queue.stop(0.1)

    async def test_disney_capture_is_shared_by_both_automations_without_cue_spam(
        self,
    ) -> None:
        self.reset()
        self.hass.states.async_set(PROJECTOR, "off", {"power_sync_target": True})
        now = dt_util.utcnow()
        current = State(
            "event.ekf_universal_remote",
            now.isoformat(),
            {
                "event_type": "disney_hold",
                "last_received": now.timestamp(),
                "receiver_enabled": True,
            },
        )
        trigger = {
            "platform": "state",
            "entity_id": current.entity_id,
            "from_state": State(current.entity_id, "previous", {"event_type": "info"}),
            "to_state": current,
        }
        self.controller.physical_press(
            "disney_hold", now.timestamp(), press_id="Odroid:disney"
        )
        played = []

        async def play(item) -> CueResult:
            played.append(item.press_id)
            return CueResult("completed")

        queue = RejectionQueue(play, report=lambda *_: None)

        async def reject(call) -> None:
            queue.submit(call.data["reason"], call.data.get("press_id"))

        self.hass.services.async_register("remote_announcements", "reject", reject)
        try:
            for automation in (
                "universal_remote_dispatcher",
                "universal_remote_disney",
            ):
                await self.run_automation(
                    automation, "disney_hold", trigger_override=trigger
                )
            await queue.drain()
            self.assertEqual(played, ["Odroid:disney"])
            self.assertEqual(queue.counts["duplicates"], 1)
            self.assertEqual(self.appliance_calls(), [])
        finally:
            await queue.stop(0.1)

    async def test_single_mode_source_decline_after_power_settles_cues_once(
        self,
    ) -> None:
        for button in ("disney", "disney_hold"):
            with self.subTest(button=button):
                self.reset(("projector", "off", "off"))
                completed, release = asyncio.Event(), asyncio.Event()

                async def source_finishing(
                    call, completed=completed, release=release
                ) -> Any:
                    if stack := script_stack_cv.get():
                        script_stack_cv.set(stack.copy())
                    result = await self.scripts["source_to_projector"].async_run(
                        dict(call.data), context=call.context
                    )
                    self.hass.states.async_set(PROJECTOR, "on")
                    completed.set()
                    # Hold the named service response after its owned power
                    # operation settled, while the outer single-mode script runs.
                    await release.wait()
                    return (result.service_response if result else None) or {}

                self.hass.services.async_register(
                    "script",
                    "source_to_projector",
                    source_finishing,
                    supports_response=SupportsResponse.OPTIONAL,
                )
                first = asyncio.create_task(
                    self.scripts["source_to_pc"].async_run({}, context=Context())
                )
                try:
                    await asyncio.wait_for(completed.wait(), 0.5)
                    self.assertEqual(self.controller._power_operations, {})
                    before = list(self.appliance_calls())
                    await self.run_automation("universal_remote_disney", button)
                    cues = [
                        data
                        for name, data in self.calls
                        if name == "remote_announcements.reject"
                    ]
                    self.assertEqual(
                        [data["reason"] for data in cues], ["projector_source_rejected"]
                    )
                    self.assertEqual(self.appliance_calls(), before)
                finally:
                    release.set()
                    await first

    async def test_reported_disney_source_rejection_is_not_cued_twice(self) -> None:
        async def rejected_source(call) -> Any:
            return await self.hass.services.async_call(
                "ekf_appliances",
                "remote_reject",
                {"reason": "projector_power_transition"},
                blocking=True,
                return_response=True,
                context=call.context,
            )

        self.hass.services.async_register(
            "script",
            "source_to_pc",
            rejected_source,
            supports_response=SupportsResponse.OPTIONAL,
        )
        for button in ("disney", "disney_hold"):
            with self.subTest(button=button):
                self.reset()
                self.set_power_pair("on", "on")
                await self.run_automation("universal_remote_disney", button)
                cues = [
                    data
                    for name, data in self.calls
                    if name == "remote_announcements.reject"
                ]
                self.assertEqual(
                    [data["reason"] for data in cues], ["projector_power_transition"]
                )
                self.assertEqual(self.appliance_calls(), [])

    async def test_tokenless_compatibility_prepare_then_power_still_dispatches(
        self,
    ) -> None:
        self.reset()
        prepared = await self.scripts["remote_modes_prepare"].async_run(
            {"button": "power"}, context=Context()
        )
        route = prepared.service_response
        self.assertNotIn("power_request_id", route)
        result = await self.hass.services.async_call(
            "ekf_appliances",
            "remote_power",
            route,
            blocking=True,
            return_response=True,
            context=Context(),
        )
        self.assertEqual(result, {"sent": True})
        self.assertEqual(
            self.appliance_calls(),
            [("media_player.toggle", {"entity_id": TV})],
        )

    async def test_voice_search_rejects_off_unknown_and_transitioning_pairs_once(
        self,
    ) -> None:
        for pair, state, target in product(
            ("tv", "projector"),
            ("off", "unknown", "on"),
            (None, True, False),
        ):
            if state == "on" and target is None:
                continue
            with self.subTest(pair=pair, state=state, target=target):
                self.reset((pair, "off", "off"))
                self.hass.states.async_set(
                    TV if pair == "tv" else PROJECTOR,
                    state,
                    {"power_sync_target": target},
                )
                result = await self.scripts["tv_search"].async_run(
                    {"pair": pair, "query": "Interstellar"}, context=Context()
                )
                self.assertIn("blocked", result.service_response)
                self.assertEqual(self.appliance_calls(), [])
                self.assertEqual(
                    len(
                        [
                            call
                            for call in self.calls
                            if call[0] == "remote_announcements.reject"
                        ]
                    ),
                    1,
                )

    async def test_voice_search_stops_if_power_changes_after_opening_search(
        self,
    ) -> None:
        self.reset()
        self.set_power_pair("on", "off")

        async def turn_off_after_search(call) -> None:
            await self.capture(call)
            self.hass.states.async_set(TV, "on", {"power_sync_target": False})

        self.hass.services.async_register(
            "remote", "send_command", turn_off_after_search
        )
        result = await self.scripts["tv_search"].async_run(
            {"query": "Interstellar"}, context=Context()
        )
        self.assertEqual(result.service_response["blocked"], "tv_power_transition")
        self.assertEqual(
            [data["command"] for _, data in self.appliance_calls()],
            ["KEYCODE_SEARCH"],
        )
        self.assertEqual(
            len(
                [
                    call
                    for call in self.calls
                    if call[0] == "remote_announcements.reject"
                ]
            ),
            1,
        )

    async def test_voice_search_preserves_the_three_native_keys_when_tv_is_ready(
        self,
    ) -> None:
        self.reset()
        self.set_power_pair("on", "off")
        await self.scripts["tv_search"].async_run(
            {"query": "Interstellar"}, context=Context()
        )
        self.assertEqual(
            [data["command"] for _, data in self.appliance_calls()],
            ["KEYCODE_SEARCH", "text:Interstellar", "KEYCODE_ENTER"],
        )
        self.assertFalse(
            any(call[0] == "remote_announcements.reject" for call in self.calls)
        )

    async def test_native_shutdown_window_blocks_physical_power_until_aged(
        self,
    ) -> None:
        self.reset(("projector", "off", "off"))
        self.set_power_pair("off", "on")
        self.runtime.note_projector_off_requested()
        await self.run_automation("universal_remote_dispatcher", "power")
        self.assertEqual(self.appliance_calls(), [])
        cues = [call for call in self.calls if call[0] == "remote_announcements.reject"]
        self.assertEqual(len(cues), 1, cues)
        self.assertEqual(cues[0][1]["reason"], "projector_shutting_down")

        # Only the recent native window expires. The persisted projector latch
        # still guards its own target, while fallback TV is available again.
        self.runtime.shutdown.requested_at = (
            time.time() - runtime_module.PROJECTOR_SHUTDOWN_TIMEOUT - 1
        )
        self.calls.clear()
        await self.run_automation("universal_remote_dispatcher", "power")
        self.assertEqual(
            self.appliance_calls(),
            [("media_player.toggle", {"entity_id": TV})],
        )
        self.assertTrue(self.runtime.projector_shutting_down)

    async def test_shutdown_blocks_disney_and_legacy_projector_entry_paths(
        self,
    ) -> None:
        self.reset(("projector", "off", "off"))
        self.set_power_pair("off", "on")
        self.runtime.note_projector_off_requested()
        for name, data in [
            ("source_to_pc", {}),
            ("source_to_projector", {}),
            ("kodi_play_next_episode", {}),
            ("t9_kodi_text", {"mode": "add", "char": "a"}),
        ]:
            await self.scripts[name].async_run(data, context=Context())
        for button in ("disney", "disney_hold"):
            await self.run_automation("universal_remote_disney", button)
        await self.hass.async_block_till_done()
        self.assertEqual(self.appliance_calls(), [])
        self.assertEqual(self.controller.mode.target, "chromecast")

    async def test_shutdown_fallback_does_not_wake_the_other_display_with_navigation(
        self,
    ) -> None:
        for button in ("back", "up", "ok_hold"):
            with self.subTest(button=button):
                self.reset(("projector", "off", "on"))
                self.set_power_pair("off", "on")
                self.runtime.note_projector_off_requested()
                await self.run_automation("universal_remote_dispatcher", button)
                self.assertEqual(self.appliance_calls(), [])
                self.assertEqual(self.controller.mode.target, "chromecast")

    async def test_native_kodi_unsupported_response_keeps_error_and_one_cue(
        self,
    ) -> None:
        self.reset(("projector", "off", "off"))
        self.set_power_pair("off", "on")
        # Installed HA 2026.9.3 registers Kodi call_method with the default
        # SupportsResponse.NONE. Its event result is not a service response.
        self.hass.services.async_register("kodi", "call_method", self.capture)
        with self.assertRaises(HomeAssistantError) as raised:
            await self.scripts["kodi_play_next_episode"].async_run(
                {}, context=Context()
            )
        self.assertIn("response", str(raised.exception).lower())
        self.assertEqual(self.appliance_calls(), [])
        cues = [call for call in self.calls if call[0] == "remote_announcements.reject"]
        self.assertEqual(len(cues), 1, cues)
        self.assertEqual(cues[0][1]["reason"], "command_failed")

    async def test_captured_projector_text_edit_never_crosses_to_on_tv_fallback(
        self,
    ) -> None:
        for name in ("t9_backspace", "t9_commit"):
            with self.subTest(script=name):
                self.reset(("projector", "off", "off"))
                self.set_power_pair("on", "on")
                self.runtime.note_projector_off_requested()
                await self.scripts[name].async_run(
                    {"pair": "projector", "native": False}, context=Context()
                )
                self.assertEqual(self.appliance_calls(), [])
                cues = [
                    call
                    for call in self.calls
                    if call[0] == "remote_announcements.reject"
                ]
                self.assertEqual(len(cues), 1, cues)
                self.assertEqual(cues[0][1]["reason"], "projector_shutting_down")

    async def test_shutdown_between_resolve_and_dispatch_drops_the_actual_command(
        self,
    ) -> None:
        async def shutdown_before_dispatch(call) -> Any:
            self.runtime.note_projector_off_requested()
            return await self.controller.async_dispatch(call.data)

        self.hass.services.async_register(
            "ekf_appliances",
            "remote_dispatch",
            shutdown_before_dispatch,
            supports_response=SupportsResponse.OPTIONAL,
        )
        for name, data in [
            ("remote_nav", {"direction": "up"}),
            ("remote_volume", {"command": "volume_up"}),
            ("remote_media", {"action": "play_pause"}),
        ]:
            with self.subTest(script=name):
                self.reset(("projector", "off", "off"))
                self.set_power_pair("off", "on")
                await self.scripts[name].async_run(
                    {"pair": "projector", **data}, context=Context()
                )
                self.assertTrue(self.runtime.projector_shutting_down)
                self.assertEqual(self.appliance_calls(), [])

    async def test_queued_kodi_text_cancels_waiting_first_and_blocks_second_write(
        self,
    ) -> None:
        self.reset(("projector", "off", "off"))
        self.set_power_pair("off", "on")
        entered, release = asyncio.Event(), asyncio.Event()

        async def pending_text(call) -> Any:
            entered.set()
            await release.wait()
            self.calls.append(("rest_command.host_kodi_text_input", dict(call.data)))
            return {"status": 200, "content": {"ok": True, "verified": True}}

        self.hass.services.async_register(
            "rest_command",
            "host_kodi_text_input",
            pending_text,
            supports_response=SupportsResponse.OPTIONAL,
        )
        first = asyncio.create_task(
            self.scripts["t9_kodi_text"].async_run(
                {"mode": "add", "char": "a"}, context=Context()
            )
        )
        second = None
        try:
            await asyncio.wait_for(entered.wait(), 0.5)
            second = asyncio.create_task(
                self.scripts["t9_kodi_text"].async_run(
                    {"mode": "add", "char": "b"}, context=Context()
                )
            )
            await asyncio.sleep(0)
            self.runtime.note_projector_off_requested()
            release.set()
            first_result, second_result = await asyncio.wait_for(
                asyncio.gather(first, second), 0.5
            )
            self.assertEqual(
                first_result.service_response,
                {"sent": False, "blocked": "projector_shutting_down"},
            )
            self.assertEqual(
                second_result.service_response,
                {"sent": False, "blocked": "projector_shutting_down"},
            )
            self.assertEqual(self.appliance_calls(), [])
        finally:
            release.set()
            await asyncio.gather(
                *[task for task in (first, second) if task is not None],
                return_exceptions=True,
            )

    async def test_kodi_library_reads_preserve_native_responses_and_open_the_episode(
        self,
    ) -> None:
        self.reset(("projector", "off", "off"))
        self.set_power_pair("off", "on")
        self.kodi_responses = {
            "VideoLibrary.GetInProgressTVShows": {"tvshows": [{"tvshowid": 3}]},
            "VideoLibrary.GetEpisodes": {
                "episodes": [{"episodeid": 7, "playcount": 0}]
            },
        }
        await self.scripts["kodi_play_next_episode"].async_run({}, context=Context())
        calls = self.appliance_calls()
        self.assertEqual(
            [action for action, _ in calls],
            [
                "kodi.call_method",
                "kodi.call_method",
                "rest_command.host_native_video_episode",
            ],
        )
        self.assertEqual(
            [data["method"] for _, data in calls[:2]],
            ["VideoLibrary.GetInProgressTVShows", "VideoLibrary.GetEpisodes"],
        )
        lease = self.native_video_request[0]
        self.assertEqual(calls[-1][1], {"lease": lease, "episodeid": 7})
        self.assertEqual(self.native_video_mutations, [calls[-1]])
        self.assertEqual(
            [
                (action, data)
                for action, data in self.calls
                if action in fixture.NATIVE_VIDEO_ADMISSION
            ],
            [
                ("rest_command.host_native_video_begin", {"kind": "episode"}),
                (
                    "rest_command.host_native_video_check",
                    {"kind": "episode", "lease": lease},
                ),
            ],
        )

    async def test_episode_helper_rejects_stale_passed_lease_without_new_admission(
        self,
    ) -> None:
        self.reset(("projector", "off", "off"))
        self.set_power_pair("off", "on")
        admission = self.native_video_response(
            "rest_command.host_native_video_begin", {"kind": "episode"}
        )
        lease = admission["content"]["lease"]
        self.native_video_request = None
        await self.scripts["kodi_play_next_episode"].async_run(
            {"lease": lease}, context=Context()
        )
        self.assertEqual(
            [
                (action, data)
                for action, data in self.calls
                if action in fixture.NATIVE_VIDEO_ADMISSION
            ],
            [
                (
                    "rest_command.host_native_video_check",
                    {"kind": "episode", "lease": lease},
                )
            ],
        )
        self.assertFalse(self.appliance_calls())
        self.assertFalse(self.native_video_mutations)

    async def test_episode_final_actor_rechecks_power_and_the_exact_lease_after_lookup(
        self,
    ) -> None:
        for revoked in ("power", "lease"):
            with self.subTest(revoked=revoked):
                self.reset(("projector", "off", "off"))
                self.set_power_pair("off", "on")
                self.kodi_responses = {
                    "VideoLibrary.GetInProgressTVShows": {"tvshows": [{"tvshowid": 3}]},
                    "VideoLibrary.GetEpisodes": {
                        "episodes": [{"episodeid": 7, "playcount": 0}]
                    },
                }
                accepted = []

                async def lookup(call, *, accepted=accepted, revoked=revoked) -> dict:
                    result = await self.capture(call)
                    if call.data.get("method") == "VideoLibrary.GetEpisodes":
                        accepted.append(self.native_video_request[0])
                        if revoked == "lease":
                            self.native_video_request = None
                        else:
                            self.set_power_pair(
                                "off",
                                "off",
                                power_intent_revision="projector:1",
                                last_power_intent=False,
                            )
                    return result

                self.hass.services.async_register(
                    "kodi",
                    "call_method",
                    lookup,
                    supports_response=SupportsResponse.OPTIONAL,
                )
                await self.scripts["kodi_play_next_episode"].async_run(
                    {}, context=Context()
                )
                self.assertFalse(self.native_video_mutations)
                self.assertEqual(
                    [
                        data["method"]
                        for action, data in self.appliance_calls()
                        if action == "kodi.call_method"
                    ],
                    ["VideoLibrary.GetInProgressTVShows", "VideoLibrary.GetEpisodes"],
                )
                self.assertEqual(
                    sum(
                        action == "rest_command.host_native_video_begin"
                        for action, _ in self.calls
                    ),
                    1,
                )
                attempts = [
                    data
                    for action, data in self.calls
                    if action == "rest_command.host_native_video_episode"
                ]
                self.assertEqual(
                    attempts,
                    []
                    if revoked == "power"
                    else [{"lease": accepted[0], "episodeid": 7}],
                )

    async def test_kodi_text_bridge_response_round_trips_to_the_caller(self) -> None:
        self.reset(("projector", "off", "off"))
        self.set_power_pair("off", "on")
        result = await self.scripts["t9_kodi_text"].async_run(
            {"mode": "cycle", "char": "b"}, context=Context()
        )
        self.assertEqual(
            result.service_response,
            {"status": 200, "content": {"ok": True, "verified": True}},
        )
        self.assertEqual(
            self.appliance_calls(),
            [("rest_command.host_kodi_text_input", {"action": "cycle", "char": "b"})],
        )

    async def test_audio_helper_changes_update_the_canonical_target_without_a_key(
        self,
    ) -> None:
        self.reset(("projector", "off", "off"))
        await self.scripts["audio_mode_activate"].async_run({}, context=Context())
        await self.hass.async_block_till_done()
        self.assertEqual(self.controller.mode.target, "speaker")
        await self.scripts["audio_mode_deactivate"].async_run({}, context=Context())
        await self.hass.async_block_till_done()
        self.assertEqual(self.controller.mode.target, "kodi")

    async def test_audio_transitions_only_announce_the_committed_target(self) -> None:
        self.reset(("projector", "off", "off"))
        manager, component, unsubscribe = await self.prepare_target_announcements()
        try:
            for script, target in (
                ("audio_mode_activate", "speaker"),
                ("audio_mode_deactivate", "kodi"),
            ):
                self.calls.clear()
                await self.scripts[script].async_run({}, context=Context())
                await self.hass.async_block_till_done()
                await manager.queue.drain()
                state = self.hass.states.get(controller_module.TARGET)
                self.assertEqual(state.state, target)
                self.assertTrue(state.attributes["initialized"])
                speech = [
                    data
                    for name, data in self.calls
                    if name == "yandex_station.send_command"
                ]
                self.assertEqual(len(speech), 1)
                sound = manager.settings["dialogs"]["sounds"][
                    manager.cache.get(target).key
                ]
                expected_tag = (
                    '<speaker audio="dialogs-upload/'
                    f'11111111-1111-1111-1111-111111111111/{sound}.opus">'
                )
                self.assertEqual(speech[0]["command"], "serverAction")
                slots = speech[0]["serverActionEventPayload"]["payload"]["form_update"][
                    "slots"
                ]
                self.assertEqual(
                    slots,
                    [
                        {
                            "type": "string",
                            "name": "phrase_to_repeat",
                            "value": expected_tag,
                        }
                    ],
                )
                self.assertEqual(manager.status, "ready")
                self.assertEqual(
                    [
                        call
                        for call in self.calls
                        if call[0]
                        in {
                            "script.music_remote_command",
                            "aisis_speaker.send_directive",
                        }
                    ],
                    [],
                )
        finally:
            unsubscribe()
            await manager.close()
            await component.async_remove_entity(controller_module.TARGET)

    async def test_single_audio_press_preserves_normal_play_pause(self) -> None:
        self.reset()
        await self.scripts["audio_mode_handle_press"].async_run({}, context=Context())
        self.assertEqual(self.hass.states.get("input_boolean.audio_mode").state, "off")
        self.assertEqual(
            [call for call in self.calls if call[0] == "script.music_remote_command"],
            [
                ("script.music_remote_command", {"command": "play_pause"}),
            ],
        )

    async def assert_pending_power_rejection(self, pair: str, initial: str) -> None:
        """Run the unchanged single-transition proof outside the case iteration."""
        self.reset((pair, "off", "off"))
        self.set_power_pair(
            initial if pair == "tv" else "off",
            initial if pair == "projector" else "off",
        )
        entered, release = asyncio.Event(), asyncio.Event()

        async def pending_power(call, entered=entered, release=release) -> None:
            self.calls.append((f"media_player.{call.service}", dict(call.data)))
            entered.set()
            await release.wait()

        service = (
            "toggle" if pair == "tv" else "turn_off" if initial == "on" else "turn_on"
        )
        self.hass.services.async_register("media_player", service, pending_power)
        first = asyncio.create_task(
            self.run_automation("universal_remote_dispatcher", "power")
        )
        try:
            await asyncio.wait_for(entered.wait(), 0.5)
            await self.run_automation("universal_remote_dispatcher", "power")
            self.assertEqual(len(self.appliance_calls()), 1)
            cues = [
                call for call in self.calls if call[0] == "remote_announcements.reject"
            ]
            self.assertEqual(len(cues), 1)
            self.assertFalse(first.done())
            if pair == "projector" and initial == "on":
                self.assertEqual(self.controller.mode.target, "chromecast")
                self.assertEqual(self.hass.states.get(TV).state, "off")
        finally:
            release.set()
            await first
            self.hass.services.async_register("media_player", service, self.capture)

    async def test_repeated_power_is_rejected_during_each_display_transition(
        self,
    ) -> None:
        for pair, initial in product(("tv", "projector"), ("off", "on")):
            with self.subTest(pair=pair, initial=initial):
                await self.assert_pending_power_rejection(pair, initial)

    async def test_off_display_text_is_rejected_once_before_native_dispatch(
        self,
    ) -> None:
        for pair in ("tv", "projector"):
            with self.subTest(pair=pair):
                self.reset((pair, "off", "off"))
                await self.scripts["t9_send_char"].async_run(
                    {
                        "pair": pair,
                        "native": False,
                        "mode": "add",
                        "char": "a",
                        "digit": "2",
                    },
                    context=Context(),
                )
                self.assertEqual(self.appliance_calls(), [])
                self.assertEqual(
                    len(
                        [
                            call
                            for call in self.calls
                            if call[0] == "remote_announcements.reject"
                        ]
                    ),
                    1,
                )

    async def test_rejected_kodi_library_request_does_not_fall_back_to_play(
        self,
    ) -> None:
        self.reset(("projector", "off", "off"))
        await self.scripts["kodi_play_next_episode"].async_run({}, context=Context())
        self.assertEqual(self.appliance_calls(), [])
        cues = [call for call in self.calls if call[0] == "remote_announcements.reject"]
        self.assertEqual(len(cues), 1, cues)

    async def test_disney_hold_stops_after_one_busy_source_rejection(self) -> None:
        self.reset(("projector", "off", "off"))
        self.hass.states.async_set(
            PROJECTOR,
            "off",
            {
                "power_intent_revision": "projector:1",
                "last_power_intent": True,
                "power_sync_target": True,
            },
        )
        await self.run_automation("universal_remote_disney", "disney_hold")
        self.assertEqual(self.appliance_calls(), [])
        self.assertEqual(
            len(
                [
                    call
                    for call in self.calls
                    if call[0] == "remote_announcements.reject"
                ]
            ),
            1,
        )

    async def test_pending_power_does_not_block_smart_ac_or_input(self) -> None:
        self.reset()
        self.set_power_pair("on", "on")
        entered, release = asyncio.Event(), asyncio.Event()

        async def pending_power(call) -> None:
            self.calls.append(("media_player.toggle", dict(call.data)))
            entered.set()
            await release.wait()

        self.hass.services.async_register("media_player", "toggle", pending_power)
        power = asyncio.create_task(
            self.run_automation("universal_remote_dispatcher", "power")
        )
        try:
            await asyncio.wait_for(entered.wait(), 0.3)
            for button in ("smart", "channel_up", "input", "up"):
                await asyncio.wait_for(
                    self.run_automation("universal_remote_dispatcher", button), 0.3
                )
            self.assertFalse(power.done())
            calls = self.appliance_calls()
            self.assertIn(("light.toggle", {"entity_id": [GLOBUS]}), calls)
            self.assertIn(
                ("climate.set_temperature", {"entity_id": [AC], "temperature": 25}),
                calls,
            )
            self.assertIn(
                (
                    "kodi.call_method",
                    {"entity_id": "media_player.home", "method": "Input.Up"},
                ),
                calls,
            )
            self.assertEqual(
                [x for x in calls if x[0].startswith("media_player.")],
                [("media_player.toggle", {"entity_id": TV})],
            )
        finally:
            release.set()
            await asyncio.wait_for(power, 0.5)

    async def test_non_mapping_legacy_helpers_do_not_disable_global_buttons(
        self,
    ) -> None:
        for corrupt in ("null", "[]", "true", "1", '"text"'):
            with self.subTest(helper_value=corrupt):
                self.reset()
                self.hass.states.async_set(
                    "input_text.universal_remote_wake_context", corrupt
                )
                self.hass.states.async_set(
                    "input_text.universal_remote_input_context", corrupt
                )
                await self.run_automation("universal_remote_dispatcher", "smart")
                self.assertEqual(
                    self.appliance_calls(), [("light.toggle", {"entity_id": [GLOBUS]})]
                )

    async def test_repeated_double_input_restores_player_target_without_power(
        self,
    ) -> None:
        for pair in ("tv", "projector"):
            with self.subTest(pair=pair):
                self.reset((pair, "off", "off"))
                self.set_power_pair("on", "on")
                first = time.time() * 1000
                for delta in (0, 400, 1500, 1700):
                    await self.prepare_mode("input", received_ms=first + delta)
                self.assertEqual(
                    self.controller.mode.resolve(), {"pair": pair, "native": False}
                )
                self.assertEqual(self.appliance_calls(), [])


if __name__ == "__main__":
    unittest.main()
