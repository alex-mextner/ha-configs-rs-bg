"""Appliance behavior using real HA state/services and an in-memory IR boundary."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.media_player import (
    MediaPlayerEntity,
    MediaPlayerState,
)

from custom_components.ekf_appliances import async_setup
from custom_components.ekf_appliances.power_pair import (
    PowerEndpoint,
    PowerPair,
    PowerPairHooks,
)

if TYPE_CHECKING:
    from homeassistant.core import State
    from homeassistant.helpers.entity import Entity

import asyncio
import logging
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from homeassistant import loader
from homeassistant.components.media_player import MediaPlayerEntityFeature
from homeassistant.config_entries import ConfigEntries, ConfigEntry
from homeassistant.core import HomeAssistant, State
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import frame, restore_state
from homeassistant.helpers.entity_platform import EntityPlatform

from custom_components.ekf_appliances.button import ProjectorButton
from custom_components.ekf_appliances.climate import HaierClimate
from custom_components.ekf_appliances.media_player import ProjectorMediaPlayer
from custom_components.ekf_appliances.runtime import (
    UNIVERSAL_PROJECTOR_COMMAND,
    ApplianceRuntime,
)

CONFIG = {
    "remote_entity_id": "remote.ekf_connect_ir",
    "temperature_entity_id": "sensor.room_temperature",
    "projector_power_entity_id": "binary_sensor.projector_hdmi_connected",
    "projector_on_script": "script.projector_turn_on",
    "projector_off_script": "script.projector_turn_off",
}


class ApplianceTests(unittest.IsolatedAsyncioTestCase):
    """Verify appliance controls through inert real-HA service boundaries."""

    async def asyncSetUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.hass = HomeAssistant(self.tmp.name)
        loader.async_setup(self.hass)
        frame.async_setup(self.hass)
        self.hass.config_entries = ConfigEntries(self.hass, {})
        dr.async_setup(self.hass)
        await dr.async_load(self.hass, load_empty=True)
        await er.async_load(self.hass, load_empty=True)
        await restore_state.async_load(self.hass, load_empty=True)
        self.entry = ConfigEntry(
            entry_id="ekf-test",
            data=CONFIG,
            domain="ekf_appliances",
            options={},
            discovery_keys=MappingProxyType({}),
            subentries_data=[],
            title="Test EKF",
            source="user",
            version=1,
            minor_version=1,
            unique_id="test-remote",
        )
        with patch.object(
            self.hass.config_entries, "async_setup", AsyncMock(return_value=True)
        ):
            await self.hass.config_entries.async_add(self.entry)
        self.platforms = {}

        self.hass.states.async_set("remote.ekf_connect_ir", "on")
        self.hass.states.async_set(
            "sensor.room_temperature", "23.5", {"unit_of_measurement": "°C"}
        )
        self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "off")
        self.commands = []
        self.script_calls = []
        self.fail_at = None
        self.entities = []
        self.real_sleep = asyncio.sleep

        async def send(call) -> None:
            self.commands.append(dict(call.data))
            if self.fail_at == len(self.commands):
                error_message = "transmitter failure"
                raise HomeAssistantError(error_message)

        async def on(_call) -> None:
            self.script_calls.append("on")
            self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "on")

        async def off(_call) -> None:
            self.script_calls.append("off")
            self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "off")

        self.hass.services.async_register("remote", "send_command", send)
        self.hass.services.async_register("script", "projector_turn_on", on)
        self.hass.services.async_register("script", "projector_turn_off", off)
        self.runtime = ApplianceRuntime(self.hass, self.entry)
        self.climate = HaierClimate(self.runtime)
        self.player = ProjectorMediaPlayer(self.runtime)
        self.no_delay = patch(
            "custom_components.ekf_appliances.transport.asyncio.sleep",
            self.fast_sleep,
        )
        self.no_delay.start()

    async def fast_sleep(self, seconds) -> None:
        await self.real_sleep(0)

    async def attach(self, entity, entity_id, restored=None) -> Entity:
        domain = entity_id.split(".", 1)[0]
        if domain not in self.platforms:
            platform = EntityPlatform(
                hass=self.hass,
                logger=logging.getLogger(__name__),
                domain=domain,
                platform_name="ekf_appliances",
                platform=None,
                scan_interval=timedelta(seconds=30),
                entity_namespace=None,
            )
            platform.config_entry = self.entry
            self.platforms[domain] = platform
        entity.entity_id = entity_id
        if isinstance(entity, HaierClimate):
            with patch.object(
                entity, "async_get_last_state", AsyncMock(return_value=restored)
            ):
                await self.platforms[domain].async_add_entities([entity])
        else:
            await self.platforms[domain].async_add_entities([entity])
        self.entities.append(entity)
        return entity

    async def asyncTearDown(self) -> None:
        self.no_delay.stop()
        for platform in self.platforms.values():
            await platform.async_reset()
        await self.hass.async_block_till_done()
        self.tmp.cleanup()

    async def test_queued_universal_projector_ir_is_blocked_after_off_intent(
        self,
    ) -> None:
        self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "on")
        await self.runtime.transport._lock.acquire()

        async def command() -> None:
            token = UNIVERSAL_PROJECTOR_COMMAND.set(True)
            try:
                await self.runtime.async_send_projector("up")
            finally:
                UNIVERSAL_PROJECTOR_COMMAND.reset(token)

        task = asyncio.create_task(command())
        await self.real_sleep(0)
        self.runtime.note_projector_off_requested()
        self.runtime.transport._lock.release()
        with self.assertRaises(HomeAssistantError):
            await task
        self.assertEqual(self.commands, [])

    async def test_shutdown_during_receiver_prepare_is_checked_before_ir_write(
        self,
    ) -> None:
        self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "on")
        entered, release = asyncio.Event(), asyncio.Event()

        async def prepare() -> None:
            entered.set()
            await release.wait()

        self.runtime.receiver = SimpleNamespace(async_before_send=prepare)

        async def command() -> None:
            token = UNIVERSAL_PROJECTOR_COMMAND.set(True)
            try:
                await self.runtime.async_send_projector("up")
            finally:
                UNIVERSAL_PROJECTOR_COMMAND.reset(token)

        task = asyncio.create_task(command())
        await entered.wait()
        self.runtime.note_projector_off_requested()
        release.set()
        with self.assertRaises(HomeAssistantError):
            await task
        self.assertEqual(self.commands, [])

    async def test_accepted_internal_shutdown_keeps_its_confirmation_frame(
        self,
    ) -> None:
        self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "on")
        self.runtime.note_projector_off_requested()
        await self.runtime.async_send_projector("power")
        self.assertEqual(len(self.commands), 1)
        self.assertTrue(self.runtime.projector_shutting_down)

    async def test_latch_survives_reload_and_rejects_cached_off_until_a_new_report(
        self,
    ) -> None:
        self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "on")
        await self.runtime.async_setup_shutdown()
        self.runtime.note_projector_off_requested()
        await self.runtime.async_close_shutdown()
        self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "off")
        restored = ApplianceRuntime(self.hass, self.entry)
        await restored.async_setup_shutdown()
        try:
            self.assertTrue(restored.projector_shutting_down)
            restored.check_shutdown_feedback()
            self.assertTrue(restored.projector_shutting_down)
            self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "off")
            restored.check_shutdown_feedback()
            self.assertFalse(restored.projector_shutting_down)
        finally:
            await restored.async_close_shutdown()

    async def guarded_pair(self) -> tuple[PowerPair, list[tuple[str, bool]]]:

        player = [False]
        calls = []

        async def display_command(target) -> None:
            calls.append(("display", target))
            self.hass.states.async_set(
                "binary_sensor.projector_hdmi_connected", "on" if target else "off"
            )
            pair.observe()

        async def player_command(target) -> None:
            calls.append(("player", target))
            player[0] = target
            pair.observe()

        pair = PowerPair(
            "Guarded test",
            PowerEndpoint(lambda: self.runtime.projector_power_state, display_command),
            PowerEndpoint(lambda: player[0], player_command),
            hooks=PowerPairHooks(changed=self.player.async_write_ha_state),
        )
        self.runtime.projector_power_pair = pair
        await self.attach(self.player, "media_player.ekf_projector")
        pair.start()
        self.addAsyncCleanup(pair.close)
        await async_setup(self.hass, {})
        return pair, calls

    async def test_guarded_entity_service_preserves_completed_intent_and_rejects_old_wake(
        self,
    ) -> None:
        pair, calls = await self.guarded_pair()
        snapshot = pair.intent_revision
        await self.hass.services.async_call(
            "ekf_appliances",
            "wake_if_current",
            {
                "entity_id": self.player.entity_id,
                "expected_revision": snapshot,
            },
            blocking=True,
        )
        self.assertEqual(calls, [("display", True), ("player", True)])
        published = self.hass.states.get(self.player.entity_id)
        self.assertEqual(
            published.attributes["power_intent_revision"], pair.intent_revision
        )
        self.assertIs(published.attributes["last_power_intent"], expr2=True)
        self.assertIsNone(published.attributes["power_sync_target"])
        await pair.request(target=False)
        calls.clear()
        with self.assertRaisesRegex(HomeAssistantError, "superseded"):
            await self.hass.services.async_call(
                "ekf_appliances",
                "wake_if_current",
                {
                    "entity_id": self.player.entity_id,
                    "expected_revision": snapshot,
                },
                blocking=True,
            )
        self.assertEqual(calls, [])
        self.assertIs(
            self.player.extra_state_attributes["last_power_intent"], expr2=False
        )
        self.assertIsNone(self.player.extra_state_attributes["power_sync_target"])
        self.assertEqual(self.commands, [])
        self.assertEqual(self.script_calls, [])

    async def test_guarded_entity_service_does_not_authorize_unknown_or_unavailable_power(
        self,
    ) -> None:
        pair, calls = await self.guarded_pair()
        snapshot = pair.intent_revision
        self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "unknown")
        with self.assertRaisesRegex(HomeAssistantError, "unknown"):
            await self.hass.services.async_call(
                "ekf_appliances",
                "wake_if_current",
                {
                    "entity_id": self.player.entity_id,
                    "expected_revision": snapshot,
                },
                blocking=True,
            )
        self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "off")
        self.hass.states.async_set("remote.ekf_connect_ir", "unavailable")
        await self.hass.async_block_till_done()
        # HA filters unavailable entities before dispatching an entity service.
        await self.hass.services.async_call(
            "ekf_appliances",
            "wake_if_current",
            {
                "entity_id": self.player.entity_id,
                "expected_revision": snapshot,
            },
            blocking=True,
        )
        self.assertEqual(calls, [])
        self.assertEqual(pair.intent_revision, snapshot)
        self.assertEqual(self.commands, [])
        self.assertEqual(self.script_calls, [])

    async def test_guarded_entity_service_cannot_target_a_foreign_media_player(
        self,
    ) -> None:
        pair, calls = await self.guarded_pair()

        class ForeignMediaPlayer(MediaPlayerEntity):
            _attr_state = MediaPlayerState.OFF

            async def async_wake_if_current(self, expected_revision) -> None:
                calls.append(("foreign", expected_revision))

        foreign = ForeignMediaPlayer()
        foreign.entity_id = "media_player.foreign"
        platform = EntityPlatform(
            hass=self.hass,
            logger=logging.getLogger(__name__),
            domain="media_player",
            platform_name="foreign_integration",
            platform=None,
            scan_interval=timedelta(seconds=30),
            entity_namespace=None,
        )
        await platform.async_add_entities([foreign])
        self.addAsyncCleanup(platform.async_reset)
        await self.hass.services.async_call(
            "ekf_appliances",
            "wake_if_current",
            {
                "entity_id": foreign.entity_id,
                "expected_revision": pair.intent_revision,
            },
            blocking=True,
        )
        self.assertEqual(calls, [])
        self.assertIsNone(pair.last_intent)
        self.assertEqual(self.commands, [])
        self.assertEqual(self.script_calls, [])

    async def test_legacy_comfort_restore_normalizes_without_transmitting(self) -> None:
        restored = State(
            "climate.old",
            "heat",
            {
                "temperature": 27,
                "fan_mode": "low",
                "swing_mode": "vertical",
                "preset_mode": "comfort",
                "last_hvac_mode": "heat",
            },
        )
        await self.attach(self.climate, "climate.ekf_haier", restored)
        await self.attach(self.player, "media_player.ekf_projector")
        self.assertEqual(self.commands, [])
        self.assertEqual(self.script_calls, [])
        self.assertEqual(self.climate.hvac_mode, "heat")
        self.assertEqual(self.climate.target_temperature, 27)
        self.assertEqual(self.climate.fan_mode, "low")
        self.assertEqual(self.climate.swing_mode, "vertical")
        self.assertEqual(self.climate.preset_mode, "none")
        self.assertEqual(self.climate.extra_state_attributes["last_hvac_mode"], "heat")
        self.assertTrue(self.climate.assumed_state)

    async def test_comfort_preset_is_not_exposed_or_accepted(self) -> None:
        self.assertEqual(self.climate.preset_mode, "none")
        await self.attach(
            self.climate,
            "climate.ekf_haier",
            State("climate.old", "heat", {"temperature": 27, "preset_mode": "none"}),
        )
        self.assertEqual(self.climate.preset_modes, ["none", "sleep", "boost"])
        with self.assertRaises(ServiceValidationError):
            await self.climate.async_set_preset_mode("comfort")
        self.assertEqual(self.climate.preset_mode, "none")
        self.assertEqual(self.climate.hvac_mode, "heat")
        self.assertEqual(self.climate.target_temperature, 27)
        self.assertEqual(self.commands, [])

    async def test_off_temperature_change_is_saved_without_turning_on(self) -> None:
        await self.attach(self.climate, "climate.ekf_haier")
        await self.climate.async_set_temperature(temperature=26)
        self.assertEqual(self.climate.hvac_mode, "off")
        self.assertEqual(self.climate.target_temperature, 26)
        self.assertEqual(self.commands, [])

    async def test_explicit_off_sends_even_when_assumed_off(self) -> None:
        await self.attach(self.climate, "climate.ekf_haier")
        await self.climate.async_turn_off()
        self.assertEqual(len(self.commands), 1)
        self.assertTrue(
            all(x["command"] == self.commands[0]["command"] for x in self.commands)
        )
        self.assertEqual(self.commands[0]["entity_id"], "remote.ekf_connect_ir")
        self.assertEqual(self.commands[0]["num_repeats"], 1)
        self.assertEqual(self.commands[0]["delay_secs"], 0)

    async def test_failed_send_keeps_last_operating_state_and_settings(self) -> None:
        await self.attach(self.climate, "climate.ekf_haier")
        self.fail_at = 1
        with self.assertRaisesRegex(HomeAssistantError, "transmitter"):
            await self.climate.async_set_temperature(temperature=28, hvac_mode="cool")
        self.assertEqual(self.climate.hvac_mode, "off")
        self.assertEqual(self.climate.target_temperature, 24)
        self.assertEqual(len(self.commands), 1)

    async def test_invalid_values_do_not_transmit_or_mutate(self) -> None:
        await self.attach(self.climate, "climate.ekf_haier")
        for temp in (15, 31, 24.5, float("nan"), float("inf"), True):
            with self.subTest(temp=temp), self.assertRaises(ServiceValidationError):
                await self.climate.async_set_temperature(temperature=temp)
        with self.assertRaises(ServiceValidationError):
            await self.climate.async_set_hvac_mode("heat_cool")
        with self.assertRaises(ServiceValidationError):
            await self.climate.async_set_fan_mode("max")
        self.assertEqual(self.climate.target_temperature, 24)
        self.assertEqual(self.commands, [])

    async def test_turn_on_restores_previous_non_off_mode(self) -> None:
        await self.attach(
            self.climate,
            "climate.ekf_haier",
            State("climate.old", "off", {"temperature": 25, "last_hvac_mode": "heat"}),
        )
        await self.climate.async_turn_on()
        self.assertEqual(self.climate.hvac_mode, "heat")
        self.assertEqual(len(self.commands), 1)

    async def test_auto_hvac_resolves_to_explicit_mode_and_keeps_target(self) -> None:
        await self.attach(self.climate, "climate.ekf_haier")
        for outdoor, expected, wire_mode in [(-0.4, "heat", 4), (24, "cool", 1)]:
            with self.subTest(outdoor=outdoor):
                self.hass.states.async_set(
                    "weather.forecast_home_assistant",
                    "cloudy",
                    {"temperature": outdoor, "temperature_unit": "°C"},
                )
                with patch.object(
                    self.runtime, "async_send_haier", AsyncMock()
                ) as send:
                    await self.climate.async_set_temperature(
                        temperature=30, hvac_mode="auto"
                    )
                self.assertEqual(self.climate.hvac_mode, expected)
                self.assertEqual(self.climate.target_temperature, 30)
                self.assertEqual(self.climate.fan_mode, "auto")
                self.assertEqual(
                    self.climate.extra_state_attributes["last_hvac_mode"], expected
                )
                raw = send.call_args.args[0]
                self.assertEqual(raw[7] >> 5, wire_mode)
                self.assertEqual(raw[1] >> 4, 14)
                self.assertEqual(raw[5] >> 5, 5)

    async def test_auto_hvac_rejects_unknown_weather_without_any_ir(self) -> None:
        await self.attach(self.climate, "climate.ekf_haier")
        invalid = [
            None,
            ("unknown", -2, "°C"),
            ("unavailable", -2, "°C"),
            ("sunny", None, "°C"),
            ("sunny", float("nan"), "°C"),
            ("sunny", float("inf"), "°C"),
            ("sunny", True, "°C"),
            ("sunny", 80, "°F"),
        ]
        for weather in invalid:
            with self.subTest(weather=weather):
                if weather is None:
                    self.hass.states.async_remove("weather.forecast_home_assistant")
                else:
                    state, temperature, unit = weather
                    self.hass.states.async_set(
                        "weather.forecast_home_assistant",
                        state,
                        {"temperature": temperature, "temperature_unit": unit},
                    )
                with self.assertRaisesRegex(ServiceValidationError, "outdoor"):
                    await self.climate.async_set_hvac_mode("auto")
                self.assertEqual(self.climate.hvac_mode, "off")
                self.assertEqual(self.commands, [])

    async def test_legacy_auto_restore_normalizes_without_transmitting(self) -> None:
        self.hass.states.async_set(
            "weather.forecast_home_assistant",
            "cloudy",
            {"temperature": -0.4, "temperature_unit": "°C"},
        )
        await self.attach(
            self.climate,
            "climate.ekf_haier",
            State("climate.old", "off", {"temperature": 30, "last_hvac_mode": "auto"}),
        )
        self.assertEqual(self.climate.hvac_mode, "off")
        self.assertEqual(self.climate.target_temperature, 30)
        self.assertEqual(self.climate.extra_state_attributes["last_hvac_mode"], "heat")
        self.assertEqual(self.commands, [])
        with patch.object(self.runtime, "async_send_haier", AsyncMock()) as send:
            await self.climate.async_turn_on()
        self.assertEqual(self.climate.hvac_mode, "heat")
        self.assertEqual(send.call_args.args[0][7] >> 5, 4)
        self.assertEqual(send.call_args.args[0][1] >> 4, 14)

    async def test_legacy_active_auto_restores_without_transmitting(self) -> None:
        self.hass.states.async_set(
            "weather.forecast_home_assistant",
            "cloudy",
            {"temperature": -0.4, "temperature_unit": "°C"},
        )
        await self.attach(
            self.climate,
            "climate.ekf_haier",
            State("climate.old", "auto", {"temperature": 30, "last_hvac_mode": "auto"}),
        )
        self.assertEqual(self.climate.hvac_mode, "auto")
        self.assertEqual(self.climate.target_temperature, 30)
        self.assertEqual(self.climate.extra_state_attributes["last_hvac_mode"], "heat")
        self.assertEqual(self.commands, [])
        with patch.object(self.runtime, "async_send_haier", AsyncMock()) as send:
            await self.climate.async_set_hvac_mode("auto")
        self.assertEqual(self.climate.hvac_mode, "heat")
        self.assertEqual(send.call_args.args[0][7] >> 5, 4)

    async def test_turn_on_without_saved_mode_never_defaults_to_cooling(self) -> None:
        await self.attach(self.climate, "climate.ekf_haier")
        with self.assertRaisesRegex(ServiceValidationError, "outdoor"):
            await self.climate.async_turn_on()
        self.assertEqual(self.climate.hvac_mode, "off")
        self.assertEqual(self.commands, [])

    async def test_legacy_auto_waits_for_weather_without_defaulting_or_sending(
        self,
    ) -> None:
        await self.attach(
            self.climate,
            "climate.ekf_haier",
            State("climate.old", "off", {"temperature": 30, "last_hvac_mode": "auto"}),
        )
        self.assertEqual(self.climate.target_temperature, 30)
        self.assertEqual(self.commands, [])
        with self.assertRaisesRegex(ServiceValidationError, "outdoor"):
            await self.climate.async_turn_on()
        self.hass.states.async_set(
            "weather.forecast_home_assistant",
            "cloudy",
            {"temperature": -0.4, "temperature_unit": "°C"},
        )
        await self.hass.async_block_till_done()
        self.assertEqual(self.commands, [])
        self.assertEqual(self.climate.hvac_mode, "off")
        self.assertEqual(self.climate.extra_state_attributes["last_hvac_mode"], "heat")
        with patch.object(self.runtime, "async_send_haier", AsyncMock()) as send:
            await self.climate.async_turn_on()
        self.assertEqual(self.climate.hvac_mode, "heat")
        self.assertEqual(send.call_args.args[0][7] >> 5, 4)

    async def test_legacy_active_auto_delayed_weather_changes_only_retained_mode(
        self,
    ) -> None:
        await self.attach(
            self.climate,
            "climate.ekf_haier",
            State("climate.old", "auto", {"temperature": 30, "last_hvac_mode": "auto"}),
        )
        self.hass.states.async_set(
            "weather.forecast_home_assistant",
            "cloudy",
            {"temperature": -0.4, "temperature_unit": "°C"},
        )
        await self.hass.async_block_till_done()
        self.assertEqual(self.climate.hvac_mode, "auto")
        self.assertEqual(self.climate.target_temperature, 30)
        self.assertEqual(self.climate.extra_state_attributes["last_hvac_mode"], "heat")
        self.assertEqual(self.commands, [])

    async def test_concurrent_climate_changes_do_not_lose_settings(self) -> None:
        await self.attach(self.climate, "climate.ekf_haier")
        await self.climate.async_set_hvac_mode("cool")
        self.commands.clear()
        await asyncio.gather(
            self.climate.async_set_temperature(temperature=28),
            self.climate.async_set_fan_mode("high"),
        )
        self.assertEqual(self.climate.target_temperature, 28)
        self.assertEqual(self.climate.fan_mode, "high")
        self.assertEqual(len(self.commands), 2)
        first = self.commands[0]["command"]
        second = self.commands[1]["command"]
        self.assertNotEqual(first, second)
        self.assertEqual([x["command"] for x in self.commands], [first, second])

    async def test_temperature_subscription_handles_real_units_and_unknowns(
        self,
    ) -> None:
        await self.attach(self.climate, "climate.ekf_haier")
        self.assertEqual(self.climate.current_temperature, 23.5)
        self.hass.states.async_set(
            "sensor.room_temperature", "77", {"unit_of_measurement": "°F"}
        )
        await self.hass.async_block_till_done()
        self.assertAlmostEqual(self.climate.current_temperature, 25)
        for value in ("unavailable", "unknown", "nan", "inf", "not-a-temperature"):
            self.hass.states.async_set(
                "sensor.room_temperature", value, {"unit_of_measurement": "°C"}
            )
            await self.hass.async_block_till_done()
            self.assertIsNone(self.climate.current_temperature)
        self.assertEqual(self.commands, [])

    async def test_invalid_restored_settings_fall_back_without_ir(self) -> None:
        await self.attach(
            self.climate,
            "climate.ekf_haier",
            State(
                "climate.old",
                "invalid",
                {
                    "temperature": float("nan"),
                    "fan_mode": "max",
                    "swing_mode": "both",
                    "preset_mode": "holiday",
                    "last_hvac_mode": "invalid",
                },
            ),
        )
        self.assertEqual(self.climate.hvac_mode, "off")
        self.assertEqual(self.climate.target_temperature, 24)
        self.assertEqual(self.climate.fan_mode, "auto")
        self.assertEqual(self.commands, [])

    async def test_boost_is_not_claimed_in_unsupported_active_mode(self) -> None:
        await self.attach(self.climate, "climate.ekf_haier")
        await self.climate.async_set_hvac_mode("dry")
        self.commands.clear()
        with self.assertRaises(ServiceValidationError):
            await self.climate.async_set_preset_mode("boost")
        self.assertEqual(self.climate.preset_mode, "none")
        self.assertEqual(self.commands, [])

    async def test_unavailable_remote_blocks_send_and_exposes_availability(
        self,
    ) -> None:
        self.hass.states.async_set(
            "weather.forecast_home_assistant",
            "cloudy",
            {"temperature": -0.4, "temperature_unit": "°C"},
        )
        await self.attach(self.climate, "climate.ekf_haier")
        self.hass.states.async_set("remote.ekf_connect_ir", "unavailable")
        await self.hass.async_block_till_done()
        self.assertFalse(self.climate.available)
        with self.assertRaisesRegex(
            HomeAssistantError, r"IR transmitter .* is unavailable"
        ):
            await self.climate.async_turn_on()
        self.assertEqual(self.commands, [])

    async def test_projector_power_is_script_based_and_idempotent(self) -> None:
        await self.attach(self.player, "media_player.ekf_projector")
        self.assertEqual(self.player.state, "off")
        await asyncio.gather(self.player.async_turn_on(), self.player.async_turn_on())
        self.assertEqual(self.script_calls, ["on"])
        self.assertEqual(self.player.state, "on")
        await self.player.async_turn_off()
        await self.player.async_turn_off()
        self.assertEqual(self.script_calls, ["on", "off"])
        self.assertEqual(self.commands, [])

    async def test_unknown_projector_power_stays_available_without_claiming_on(
        self,
    ) -> None:
        await self.attach(self.player, "media_player.ekf_projector")
        self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "unknown")
        await self.hass.async_block_till_done()
        self.assertTrue(self.player.available)
        self.assertIsNone(self.player.state)
        self.assertFalse(self.player.assumed_state)
        self.assertEqual(self.script_calls, [])

    async def test_projector_ignores_stale_helper_and_uses_observed_hdmi(self) -> None:
        await self.attach(self.player, "media_player.ekf_projector")
        self.hass.states.async_set("input_boolean.projector_power", "on")
        self.assertEqual(self.player.state, "off")
        self.assertFalse(self.player.assumed_state)
        self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "on")
        await self.hass.async_block_till_done()
        self.assertEqual(self.hass.states.get(self.player.entity_id).state, "on")
        self.assertEqual(self.commands, [])

    async def test_legacy_boolean_is_not_accepted_as_observed_power(self) -> None:
        self.runtime.projector_power_entity_id = "input_boolean.projector_power"
        self.hass.states.async_set("input_boolean.projector_power", "on")
        self.assertIsNone(self.player.state)
        self.assertTrue(self.player.available)

    async def test_repeated_on_and_toggle_join_pending_boot_until_feedback(
        self,
    ) -> None:
        began = asyncio.Event()

        async def boot(_call) -> None:
            self.script_calls.append("on")
            await self.runtime.async_send_projector("power")
            began.set()

        self.hass.services.async_register("script", "projector_turn_on", boot)
        with patch(
            "custom_components.ekf_appliances.runtime.PROJECTOR_TRANSITION_TIMEOUT",
            0.5,
            create=True,
        ):
            first = asyncio.create_task(self.player.async_turn_on())
            await began.wait()
            second = asyncio.create_task(self.player.async_turn_on())
            toggle = asyncio.create_task(self.player.async_toggle())
            await self.real_sleep(0.01)
            before_feedback = (
                first.done(),
                list(self.script_calls),
                len(self.commands),
                self.player.state,
            )
            self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "on")
            await asyncio.gather(first, second, toggle)
        self.assertEqual(before_feedback, (False, ["on"], 1, "off"))
        self.assertEqual(self.script_calls, ["on"])
        self.assertEqual(self.player.state, "on")

    async def test_concurrent_failed_boot_does_not_retry_power_or_fake_state(
        self,
    ) -> None:
        async def no_feedback(_call) -> None:
            self.script_calls.append("on")
            await self.runtime.async_send_projector("power")

        self.hass.services.async_register("script", "projector_turn_on", no_feedback)
        with patch(
            "custom_components.ekf_appliances.runtime.PROJECTOR_TRANSITION_TIMEOUT",
            0.03,
            create=True,
        ):
            results = await asyncio.gather(
                self.player.async_turn_on(),
                self.player.async_turn_on(),
                return_exceptions=True,
            )
        self.assertTrue(
            all(isinstance(result, HomeAssistantError) for result in results), results
        )
        self.assertEqual(self.script_calls, ["on"])
        self.assertEqual(len(self.commands), 1)
        self.assertEqual(self.player.state, "off")

    async def test_queued_off_survives_a_failed_boot_request(self) -> None:
        began, release = asyncio.Event(), asyncio.Event()

        async def failed_boot(_call) -> None:
            self.script_calls.append("on")
            began.set()
            await release.wait()
            error_message = "Boot service failed after hardware turned on"
            raise HomeAssistantError(error_message)

        self.hass.services.async_register("script", "projector_turn_on", failed_boot)
        first = asyncio.create_task(self.runtime.async_projector_power(turn_on=True))
        await began.wait()
        self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "on")
        latest = asyncio.create_task(self.runtime.async_projector_power(turn_on=False))
        await self.real_sleep(0)
        release.set()
        first_result, latest_result = await asyncio.gather(
            first, latest, return_exceptions=True
        )
        self.assertIsInstance(first_result, HomeAssistantError)
        self.assertIsNone(latest_result)
        self.assertEqual(self.script_calls, ["on", "off"])
        self.assertIs(self.runtime.projector_power_state, expr2=False)

    async def test_cancelled_queued_off_does_not_retry_or_cancel_predecessor(
        self,
    ) -> None:
        began, release = asyncio.Event(), asyncio.Event()

        async def failed_boot(_call) -> None:
            self.script_calls.append("on")
            began.set()
            await release.wait()
            error_message = "Boot service failed"
            raise HomeAssistantError(error_message)

        self.hass.services.async_register("script", "projector_turn_on", failed_boot)
        first = asyncio.create_task(self.runtime.async_projector_power(turn_on=True))
        await began.wait()
        self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "on")
        latest = asyncio.create_task(self.runtime.async_projector_power(turn_on=False))
        await self.real_sleep(0)
        latest.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await latest
        self.assertFalse(self.runtime._projector_power_task.done())
        release.set()
        with self.assertRaises(HomeAssistantError):
            await first
        self.assertEqual(self.script_calls, ["on"])

    async def test_unknown_absolute_power_does_not_guess_or_transmit(self) -> None:
        self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "unknown")
        for action in (self.player.async_turn_on, self.player.async_turn_off):
            with self.assertRaisesRegex(HomeAssistantError, "unknown"):
                await action()
        self.assertEqual(self.commands, [])
        self.assertEqual(self.script_calls, [])
        self.assertIsNone(self.player.state)

    async def test_unknown_toggle_sends_only_one_explicit_power(self) -> None:
        self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "unknown")
        with patch(
            "custom_components.ekf_appliances.runtime.PROJECTOR_TRANSITION_TIMEOUT",
            0.03,
        ):
            await self.player.async_toggle()
        self.assertEqual(len(self.commands), 1)
        self.assertEqual(self.script_calls, [])
        self.assertIsNone(self.player.state)

    async def test_projector_media_controls_and_button_use_same_verified_frame(
        self,
    ) -> None:
        await self.attach(self.player, "media_player.ekf_projector")
        button = ProjectorButton(self.runtime, "vol_up")
        await self.attach(button, "button.ekf_projector_vol_up")
        await self.player.async_volume_up()
        await button.async_press()
        self.assertEqual(len(self.commands), 2)
        self.assertEqual(self.commands[0]["command"], self.commands[1]["command"])
        self.assertTrue(self.commands[0]["command"].startswith("b64:"))

    async def test_devices_are_separate_with_stable_command_identifiers(self) -> None:
        button = ProjectorButton(self.runtime, "power")
        self.assertEqual(self.climate.device_info["manufacturer"], "Haier")
        self.assertEqual(self.player.device_info["manufacturer"], "Toshiba")
        self.assertNotEqual(
            self.climate.device_info["identifiers"],
            self.player.device_info["identifiers"],
        )
        self.assertEqual(
            button.device_info["identifiers"], self.player.device_info["identifiers"]
        )
        self.assertEqual(button.unique_id, "ekf-test_projector_power")

    async def test_invalid_temperature_unit_is_unknown_without_breaking_entity(
        self,
    ) -> None:
        await self.attach(self.climate, "climate.ekf_haier")
        for unit in ("%", "C", None):
            self.hass.states.async_set(
                "sensor.room_temperature", "25", {"unit_of_measurement": unit}
            )
            self.assertIsNone(self.climate.current_temperature)
        self.assertEqual(self.commands, [])

    async def test_projector_mute_is_raw_toggle_not_absolute_media_feature(
        self,
    ) -> None:
        self.assertFalse(
            self.player.supported_features & MediaPlayerEntityFeature.VOLUME_MUTE
        )
        mute = ProjectorButton(self.runtime, "mute")
        await self.attach(mute, "button.ekf_projector_mute")
        await mute.async_press()
        self.assertEqual(len(self.commands), 1)

    async def test_native_target_survives_display_unit_conversion(self) -> None:
        await self.attach(
            self.climate,
            "climate.ekf_haier",
            State(
                "climate.old",
                "off",
                {"temperature": 75, "native_target_temperature": 24},
            ),
        )
        self.assertEqual(self.climate.target_temperature, 24)
        self.assertEqual(
            self.climate.extra_state_attributes["native_target_temperature"], 24
        )

    async def test_registered_gateway_survives_canonical_entity_renames(self) -> None:
        gateway_entry = ConfigEntry(
            entry_id="tuya-local-test",
            data={},
            domain="tuya_local",
            options={},
            discovery_keys=MappingProxyType({}),
            subentries_data=[],
            title="EKF gateway",
            source="user",
            version=1,
            minor_version=1,
            unique_id="gateway-test",
        )
        with patch.object(
            self.hass.config_entries, "async_setup", AsyncMock(return_value=True)
        ):
            await self.hass.config_entries.async_add(gateway_entry)
        devices = dr.async_get(self.hass)
        gateway = devices.async_get_or_create(
            config_entry_id=gateway_entry.entry_id,
            config_subentry_id=None,
            identifiers={("tuya_local", "gateway-test")},
            name="EKF gateway",
        )
        registry = er.async_get(self.hass)
        self.hass.states.async_remove("remote.ekf_connect_ir")
        remote = registry.async_get_or_create(
            "remote",
            "tuya_local",
            "gateway-remote",
            suggested_object_id="ekf_connect_ir",
            config_entry=gateway_entry,
            device_id=gateway.id,
        )
        self.assertEqual(remote.entity_id, "remote.ekf_connect_ir")
        self.hass.states.async_set(remote.entity_id, "on")
        mapping = [
            (HaierClimate(self.runtime), "climate.ekf_haier", "climate.kondei_1"),
            (
                ProjectorMediaPlayer(self.runtime),
                "media_player.ekf_projector",
                "media_player.projector",
            ),
        ]
        mapping.extend(
            (
                ProjectorButton(self.runtime, key),
                f"button.ekf_projector_{key}",
                f"button.projector_{key}",
            )
            for key in (
                "power",
                "play_pause",
                "source",
                "up",
                "down",
                "left",
                "right",
                "menu",
                "back",
                "vol_down",
                "mute",
                "vol_up",
            )
        )
        for entity, initial, canonical in mapping:
            await self.attach(entity, initial)
            self.assertIsNotNone(
                self.hass.states.get(initial),
                f"Gateway-linked entity failed to register: {initial}",
            )
            before = registry.async_get(initial)
            registry.async_update_entity(initial, new_entity_id=canonical)
            await self.hass.async_block_till_done()
            after = registry.async_get(canonical)
            state = self.hass.states.get(canonical)
            self.assertIsNotNone(state, canonical)
            self.assertNotEqual(state.state, "unavailable", canonical)
            self.assertEqual(after.unique_id, entity.unique_id)
            self.assertEqual(after.device_id, before.device_id)
            self.assertEqual(
                devices.async_get(after.device_id).via_device_id, gateway.id
            )
        self.assertEqual(self.commands, [])
        self.assertEqual(self.script_calls, [])

    async def test_explicit_off_after_unknown_toggle_rechecks_observed_state(
        self,
    ) -> None:
        self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "unknown")
        with patch(
            "custom_components.ekf_appliances.runtime.PROJECTOR_TRANSITION_TIMEOUT",
            0.04,
        ):
            toggle = asyncio.create_task(self.player.async_toggle())
            for _ in range(20):
                if self.commands:
                    break
                await self.real_sleep(0)
            self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "on")
            off = asyncio.create_task(self.player.async_turn_off())
            await asyncio.gather(toggle, off)
        self.assertEqual(self.script_calls, ["off"])
        self.assertEqual(self.player.state, "off")
        self.assertEqual(len(self.commands), 1)

    async def test_projector_uses_kodi_playback_state_and_actions(self) -> None:
        self.hass.config_entries.async_update_entry(
            self.entry, data={**CONFIG, "tv_kodi_entity_id": "media_player.home"}
        )
        self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "on")
        self.hass.states.async_set(
            "media_player.home",
            "paused",
            {
                "media_title": "Example episode",
                "media_content_type": "tvshow",
                "media_duration": 1800,
                "media_position": 123,
            },
        )
        await self.attach(self.player, "media_player.ekf_projector")
        calls = []

        async def control(call) -> None:
            calls.append((call.service, call.data["entity_id"]))

        for service in ("media_play", "media_pause", "media_play_pause", "volume_up"):
            self.hass.services.async_register("media_player", service, control)
        self.assertEqual(self.player.state, "paused")
        self.assertEqual(self.player.media_title, "Example episode")
        self.assertEqual(self.player.media_position, 123)
        await self.player.async_media_play()
        await self.player.async_media_pause()
        await self.player.async_media_play_pause()
        self.assertEqual(
            calls,
            [
                ("media_play", "media_player.home"),
                ("media_pause", "media_player.home"),
                ("media_play_pause", "media_player.home"),
            ],
        )
        self.assertEqual(self.commands, [])
        await self.player.async_volume_up()
        self.assertEqual(calls[-1], ("volume_up", "media_player.home"))
        self.assertEqual(self.commands, [])

    async def test_kodi_volume_mute_and_capabilities_are_observed_not_assumed(
        self,
    ) -> None:
        self.hass.config_entries.async_update_entry(
            self.entry, data={**CONFIG, "tv_kodi_entity_id": "media_player.home"}
        )
        self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "on")
        self.hass.states.async_set(
            "media_player.home",
            "idle",
            {
                "supported_features": 186303,
                "volume_level": 0.42,
                "is_volume_muted": False,
            },
        )
        calls = []

        async def control(call) -> None:
            calls.append((call.service, dict(call.data)))

        for service in ("volume_set", "volume_mute", "volume_down"):
            self.hass.services.async_register("media_player", service, control)
        self.assertEqual(self.player.volume_level, 0.42)
        self.assertIs(self.player.is_volume_muted, expr2=False)
        await self.player.async_set_volume_level(0.37)
        await self.player.async_mute_volume(mute=True)
        await self.player.async_volume_down()
        self.assertEqual(
            calls,
            [
                (
                    "volume_set",
                    {"entity_id": "media_player.home", "volume_level": 0.37},
                ),
                (
                    "volume_mute",
                    {"entity_id": "media_player.home", "is_volume_muted": True},
                ),
                ("volume_down", {"entity_id": "media_player.home"}),
            ],
        )
        self.assertEqual(self.commands, [])
        self.assertEqual(self.player.volume_level, 0.42)
        self.assertIs(self.player.is_volume_muted, expr2=False)
        self.hass.states.async_set("media_player.home", "idle", {"volume_level": None})
        self.assertIsNone(self.player.volume_level)
        self.assertIsNone(self.player.is_volume_muted)

    async def test_kodi_controls_remain_available_during_only_an_ir_outage(
        self,
    ) -> None:
        self.hass.config_entries.async_update_entry(
            self.entry, data={**CONFIG, "tv_kodi_entity_id": "media_player.home"}
        )
        self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "on")
        self.hass.states.async_set("media_player.home", "paused")
        await self.attach(self.player, "media_player.ekf_projector")
        self.hass.states.async_set("remote.ekf_connect_ir", "unavailable")
        await self.hass.async_block_till_done()
        self.assertEqual(self.hass.states.get(self.player.entity_id).state, "paused")
        calls = []

        async def control(call) -> None:
            calls.append((call.service, dict(call.data)))

        self.hass.services.async_register("media_player", "media_play_pause", control)
        await self.player.async_media_play_pause()
        self.assertEqual(
            calls,
            [
                ("media_play_pause", {"entity_id": "media_player.home"}),
            ],
        )
        with self.assertRaisesRegex(HomeAssistantError, "unavailable"):
            await self.player.async_turn_off()
        self.assertEqual(self.commands, [])
        self.assertEqual(self.script_calls, [])

    async def test_ir_outage_without_confirmed_kodi_path_stays_unavailable(
        self,
    ) -> None:
        self.hass.config_entries.async_update_entry(
            self.entry, data={**CONFIG, "tv_kodi_entity_id": "media_player.home"}
        )
        self.hass.states.async_set("remote.ekf_connect_ir", "unavailable")
        for hdmi, kodi in (
            ("off", "playing"),
            ("unknown", "playing"),
            ("on", "off"),
            ("on", "unknown"),
            ("on", "unavailable"),
        ):
            with self.subTest(hdmi=hdmi, kodi=kodi):
                self.hass.states.async_set(
                    "binary_sensor.projector_hdmi_connected", hdmi
                )
                self.hass.states.async_set("media_player.home", kodi)
                self.assertFalse(self.player.available)
        self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "on")
        self.hass.states.async_set("media_player.home", "playing")
        self.hass.states.get("binary_sensor.projector_hdmi_connected").last_reported = (
            self.hass.states.get("binary_sensor.projector_hdmi_connected").last_reported
            - timedelta(seconds=30)
        )
        self.assertFalse(self.player.available)
        self.assertEqual(self.commands, [])

    async def test_configured_offline_kodi_never_falls_back_to_ir(self) -> None:
        self.hass.config_entries.async_update_entry(
            self.entry, data={**CONFIG, "tv_kodi_entity_id": "media_player.home"}
        )
        self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "on")
        self.hass.states.async_set("media_player.home", "off")
        with self.assertRaisesRegex(HomeAssistantError, "not running"):
            await self.player.async_media_play_pause()
        with self.assertRaisesRegex(HomeAssistantError, "not running"):
            await self.player.async_volume_up()
        self.assertEqual(self.commands, [])
        self.assertEqual(self.player.state, "on")

    async def test_projector_power_feedback_overrides_kodi_playing(self) -> None:
        self.hass.config_entries.async_update_entry(
            self.entry, data={**CONFIG, "tv_kodi_entity_id": "media_player.home"}
        )
        self.hass.states.async_set(
            "media_player.home", "playing", {"media_title": "Hidden"}
        )
        for observed in ("off", "unknown"):
            self.hass.states.async_set(
                "binary_sensor.projector_hdmi_connected", observed
            )
            self.assertEqual(self.player.state, "off" if observed == "off" else None)
            self.assertIsNone(self.player.media_title)
            with self.assertRaisesRegex(HomeAssistantError, "not confirmed"):
                await self.player.async_media_pause()
        self.assertEqual(self.commands, [])
