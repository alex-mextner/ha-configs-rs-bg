# Copyright (C) 2026 alex-mextner
# ruff: noqa: PLC0415 - HA is intentionally imported only in the CI boundary tests.
"""Run the real HA boundary in CI on the production Home Assistant version."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

HA_AVAILABLE = __import__("importlib.util").util.find_spec("homeassistant") is not None


class FixtureMask:
    """Synthetic already-cached Dreame uint8 geometry; no device or NumPy needed."""

    shape = (2, 2)
    pixels = bytes([1, 1, 1, 1])

    def tobytes(self, *, order: str) -> bytes:
        """Supply the cached array protocol used by the production fingerprint."""
        if order != "C":
            raise AssertionError(order)
        return self.pixels


@unittest.skipUnless(
    HA_AVAILABLE, "Home Assistant boundary is exercised by the dedicated CI job"
)
class HomeAssistantTests(unittest.IsolatedAsyncioTestCase):
    """Exercise service registration, registry catalog, and exact Dreame payloads."""

    async def asyncSetUp(self) -> None:
        from homeassistant import loader
        from homeassistant.config_entries import ConfigEntries, ConfigEntry
        from homeassistant.core import HomeAssistant
        from homeassistant.helpers import area_registry as ar
        from homeassistant.helpers import device_registry as dr
        from homeassistant.helpers import entity_registry as er
        from homeassistant.helpers import floor_registry as fr
        from homeassistant.helpers import frame

        from custom_components.vacuum_voice import CONFIG_SCHEMA, async_setup

        self.temp = tempfile.TemporaryDirectory()
        self.hass = HomeAssistant(self.temp.name)
        loader.async_setup(self.hass)
        frame.async_setup(self.hass)
        self.hass.config.skip_pip = True
        self.hass.config_entries = ConfigEntries(self.hass, {})
        dr.async_setup(self.hass)
        await dr.async_load(self.hass, load_empty=True)
        await er.async_load(self.hass, load_empty=True)
        await ar.async_load(self.hass, load_empty=True)
        await fr.async_load(self.hass, load_empty=True)
        self.config = CONFIG_SCHEMA({"vacuum_voice": {}})
        with patch("homeassistant.helpers.discovery.async_load_platform"):
            await async_setup(self.hass, self.config)
        entry = ConfigEntry(
            data={},
            discovery_keys={},
            domain="dreame_vacuum",
            minor_version=1,
            options={},
            source="user",
            subentries_data=[],
            title="fixture",
            unique_id="fixture",
            version=1,
        )
        with patch.object(self.hass.config_entries, "async_setup", return_value=True):
            await self.hass.config_entries.async_add(entry)
        self.map_data = SimpleNamespace(
            map_id=7,
            map_index=1,
            empty_map=False,
            temporary_map=False,
            pixel_type=FixtureMask(),
            dimensions=SimpleNamespace(
                left=0,
                top=0,
                original_left=0,
                original_top=0,
                offset=25,
                width=2,
                height=2,
                grid_size=50,
            ),
            segments={
                1: SimpleNamespace(
                    unique_id="fixture-room", name="Кухня", visibility=True
                )
            },
            rotation=0,
        )
        self.native_status = SimpleNamespace(
            selected_map=self.map_data, map_data_list={7: self.map_data}
        )
        self.hass.data["dreame_vacuum"] = {
            entry.entry_id: SimpleNamespace(
                device=SimpleNamespace(
                    status=self.native_status,
                    capability=SimpleNamespace(
                        lidar_navigation=True, object_shift=False
                    ),
                )
            )
        }
        device = dr.async_get(self.hass).async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={("dreame_vacuum", "fixture")},
            name="Борис",
        )
        registry = er.async_get(self.hass)
        self.ids = {}
        for domain, key in (
            ("vacuum", "vacuum"),
            ("camera", "map"),
            ("select", "cleaning_mode"),
            ("select", "suction_level"),
            ("switch", "customized_cleaning"),
            ("sensor", "cleaning_history"),
        ):
            item = registry.async_get_or_create(
                domain,
                "dreame_vacuum",
                f"fixture_{'dreame_vacuum' if domain == 'vacuum' else key}",
                config_entry=entry,
                device_id=device.id,
                suggested_object_id=f"fixture_{key}",
                translation_key=key,
            )
            self.ids[key] = item.entity_id
        self._initial_states()
        self.calls = []
        self.contexts = []

        async def mode(call) -> None:
            self.calls.append((call.domain, call.service, dict(call.data)))
            self.contexts.append(call.context)
            entity_id = call.data["entity_id"]
            self.hass.states.async_set(
                entity_id,
                call.data["option"],
                dict(self.hass.states.get(entity_id).attributes),
            )

        async def clean(call) -> None:
            self.calls.append((call.domain, call.service, dict(call.data)))
            self.contexts.append(call.context)

        self.hass.services.async_register("select", "select_option", mode)
        self.hass.services.async_register(
            "dreame_vacuum", "vacuum_clean_segment", clean
        )
        self.hass.services.async_register("dreame_vacuum", "vacuum_clean_zone", clean)
        self.hass.services.async_register("vacuum", "start", clean)
        await self.hass.async_block_till_done()

    def _initial_states(self) -> None:
        """Publish the synthetic robot and global controls after registry setup."""
        self.hass.states.async_set(self.ids["vacuum"], "docked", {"selected_map_id": 7})
        self.hass.states.async_set(
            self.ids["map"],
            "idle",
            {"saved_map_id": 7, "rooms": {1: {"name": "Кухня"}}},
        )
        self.hass.states.async_set(
            self.ids["cleaning_mode"],
            "sweeping",
            {"options": ["sweeping", "sweeping_and_mopping"]},
        )
        self.hass.states.async_set(
            self.ids["suction_level"],
            "standard",
            {"options": ["quiet", "standard", "strong", "turbo"]},
        )
        self.hass.states.async_set(self.ids["customized_cleaning"], "off")
        self.hass.states.async_set(self.ids["cleaning_history"], "unknown")

    async def asyncTearDown(self) -> None:
        self.hass.data["vacuum_voice"].close()
        await self.hass.async_stop(force=True)
        self.temp.cleanup()

    async def call(self, service: str, data: dict) -> dict:
        return await self.hass.services.async_call(
            "vacuum_voice", service, data, blocking=True, return_response=True
        )

    async def test_voice_package_service_prepares_metadata_without_installing(
        self,
    ) -> None:
        from homeassistant.core import Context

        router = self.hass.data["vacuum_voice"]
        self.assertFalse(router.snapshot()["robots"][0]["voice_pack"]["supported"])
        install = AsyncMock()
        self.hass.services.async_register(
            "dreame_vacuum", "vacuum_install_voice_pack", install
        )
        self.hass.states.async_set(
            self.ids["vacuum"],
            "docked",
            {"selected_map_id": 7, "voice_packet_id": "EN"},
        )
        user = SimpleNamespace(
            is_active=True,
            is_admin=True,
            permissions=SimpleNamespace(check_entity=Mock(return_value=True)),
        )
        self.hass.auth = SimpleNamespace(async_get_user=AsyncMock(return_value=user))
        capability = router.snapshot()["robots"][0]["voice_pack"]
        self.assertTrue(capability["supported"])
        self.assertEqual(capability["current_packet_id"], "EN")
        self.assertIsNone(capability["current_language"])
        self.assertEqual(capability["compatibility"], "unverified")
        package = {
            "url": "https://example.org/voice.tar.gz",
            "lang_id": "EN",
            "filename": "voice.tar.gz",
            "md5": "a" * 32,
            "size": 123,
            "compatibility": "unverified",
        }
        with patch(
            "custom_components.vacuum_voice.voice_packs.fetch_package",
            AsyncMock(return_value=package),
        ) as fetch:
            response = await self.hass.services.async_call(
                "vacuum_voice",
                "prepare_voice_pack",
                {
                    "robot_entity_id": self.ids["vacuum"],
                    "url": package["url"],
                    "lang_id": "EN",
                },
                blocking=True,
                return_response=True,
                context=Context(user_id="owner"),
            )
        self.assertTrue(response["ok"])
        self.assertEqual(response["package"], package)
        fetch.assert_awaited_once_with(package["url"], "EN")
        install.assert_not_awaited()
        self.assertEqual(self.calls, [])

    async def test_suction_is_optional_and_confirmed_before_native_launch(self) -> None:
        data = {
            "robot_entity_id": self.ids["vacuum"],
            "cleaning_mode": "vacuum_only",
            "target_type": "segments",
            "segments": [1],
            "suction_level": "quiet",
        }
        preview = await self.call("clean", {**data, "dry_run": True})
        self.assertTrue(preview["ok"])
        self.assertEqual(self.calls, [])
        response = await self.call("clean", {**data, "dry_run": False})
        self.assertTrue(response["ok"], response)
        self.assertEqual(
            [call[2].get("option") for call in self.calls], ["sweeping", "quiet", None]
        )
        self.assertEqual(self.calls[1][2]["entity_id"], self.ids["suction_level"])
        self.assertEqual(self.calls[2][1], "vacuum_clean_segment")

    async def test_unconfirmed_suction_and_changed_mask_never_launch(self) -> None:
        async def no_suction_ack(call) -> None:
            self.calls.append((call.domain, call.service, dict(call.data)))
            if call.data["entity_id"] == self.ids["cleaning_mode"]:
                self.hass.states.async_set(
                    self.ids["cleaning_mode"],
                    call.data["option"],
                    {"options": ["sweeping", "sweeping_and_mopping"]},
                )

        self.hass.services.async_register("select", "select_option", no_suction_ack)
        data = {
            "robot_entity_id": self.ids["vacuum"],
            "cleaning_mode": "vacuum_only",
            "target_type": "all",
            "suction_level": "turbo",
            "dry_run": False,
        }
        with patch("custom_components.vacuum_voice.backend.MODE_CONFIRM_TIMEOUT", 0.01):
            response = await self.call("clean", data)
        self.assertFalse(response["ok"])
        self.assertEqual(response["code"], "suction_unconfirmed")
        self.assertTrue(all(call[0] == "select" for call in self.calls))
        await self.call("cancel", {})
        self.calls.clear()

        async def changed_map(call) -> None:
            entity_id = call.data["entity_id"]
            self.calls.append((call.domain, call.service, dict(call.data)))
            self.hass.states.async_set(
                entity_id,
                call.data["option"],
                dict(self.hass.states.get(entity_id).attributes),
            )
            if entity_id == self.ids["suction_level"]:
                self.map_data.pixel_type.pixels = bytes([1, 1, 1, 0])

        self.hass.services.async_register("select", "select_option", changed_map)
        response = await self.call("clean", data)
        self.assertFalse(response["ok"])
        self.assertEqual(response["code"], "stale_map")
        self.assertTrue(all(call[0] == "select" for call in self.calls))

    async def test_native_map_selection_change_rejects_a_stale_ha_entity(self) -> None:
        async def changed_selection(call) -> None:
            entity_id = call.data["entity_id"]
            self.calls.append((call.domain, call.service, dict(call.data)))
            self.hass.states.async_set(
                entity_id,
                call.data["option"],
                dict(self.hass.states.get(entity_id).attributes),
            )
            self.native_status.selected_map = SimpleNamespace(map_id=8)

        self.hass.services.async_register("select", "select_option", changed_selection)
        response = await self.call(
            "clean",
            {
                "robot_entity_id": self.ids["vacuum"],
                "cleaning_mode": "vacuum_only",
                "target_type": "all",
                "dry_run": False,
            },
        )
        self.assertFalse(response["ok"])
        self.assertEqual(response["code"], "not_ready")
        self.assertEqual(
            self.hass.states.get(self.ids["vacuum"]).attributes["selected_map_id"], 7
        )
        self.assertTrue(self.calls)
        self.assertTrue(all(call[0] == "select" for call in self.calls))

    async def test_power_permissions_cover_selector_and_preserve_original_context(
        self,
    ) -> None:
        from homeassistant.core import Context

        allowed = {self.ids["vacuum"], self.ids["cleaning_mode"]}
        permission = Mock(side_effect=lambda entity, _policy: entity in allowed)
        self.hass.auth = SimpleNamespace(
            async_get_user=AsyncMock(
                return_value=SimpleNamespace(
                    is_active=True, permissions=SimpleNamespace(check_entity=permission)
                )
            )
        )
        context = Context(user_id="owner")
        data = {
            "robot_entity_id": self.ids["vacuum"],
            "cleaning_mode": "vacuum_only",
            "target_type": "all",
            "suction_level": "strong",
            "dry_run": False,
        }
        response = await self.hass.services.async_call(
            "vacuum_voice",
            "clean",
            data,
            blocking=True,
            return_response=True,
            context=context,
        )
        self.assertFalse(response["ok"])
        self.assertEqual(response["code"], "unauthorized")
        self.assertEqual(self.calls, [])
        allowed.add(self.ids["suction_level"])
        response = await self.hass.services.async_call(
            "vacuum_voice",
            "clean",
            data,
            blocking=True,
            return_response=True,
            context=context,
        )
        self.assertTrue(response["ok"], response)
        self.assertEqual(len(self.contexts), 3)
        self.assertTrue(all(item is context for item in self.contexts))

    async def test_dry_run_and_exact_wet_payload(self) -> None:
        plan = await self.call(
            "command", {"text": "Борис помой кухню", "dry_run": True}
        )
        self.assertTrue(plan["ok"])
        self.assertEqual(self.calls, [])
        response = await self.call(
            "command", {"text": "Борис помой кухню", "dry_run": False}
        )
        self.assertTrue(response["ok"])
        self.assertEqual(self.calls[0][2]["option"], "sweeping_and_mopping")
        self.assertEqual(
            self.calls[1],
            (
                "dreame_vacuum",
                "vacuum_clean_segment",
                {"entity_id": self.ids["vacuum"], "segments": [1]},
            ),
        )

    async def test_dry_only_capability_allows_dry_and_refuses_wet_before_services(
        self,
    ) -> None:
        self.hass.states.async_set(
            self.ids["cleaning_mode"], "sweeping", {"options": ["sweeping"]}
        )
        await self.hass.async_block_till_done()
        robot = self.hass.data["vacuum_voice"].snapshot()["robots"][0]
        self.assertTrue(robot["ready"])
        self.assertEqual(robot["modes"], ["vacuum_only"])
        wet = await self.call("execute", {"text": "Борис помой кухню"})
        self.assertFalse(wet["ok"])
        self.assertEqual(wet["code"], "mode_unavailable")
        self.assertEqual(self.calls, [])
        dry = await self.call("execute", {"text": "Борис сделай сухую уборку на кухне"})
        self.assertTrue(dry["ok"])
        self.assertEqual(self.calls[0][2]["option"], "sweeping")
        self.assertEqual(self.calls[1][1], "vacuum_clean_segment")

    async def test_authenticated_voice_preview_preserves_room_without_dispatch(
        self,
    ) -> None:
        from custom_components.vacuum_voice.dialogs import Dialogs

        router = self.hass.data["vacuum_voice"]
        published = Mock()
        router.listeners.add(published)
        router.dialogs = Dialogs(
            "test-skill",
            {"owner"},
            router.voice,
            catalog=router.backend.catalog,
            on_update=router.publish,
        )
        payload = {
            "version": "1.0",
            "session": {
                "skill_id": "test-skill",
                "session_id": "preview",
                "message_id": 1,
                "new": True,
                "user": {"user_id": "owner"},
            },
            "request": {
                "type": "SimpleUtterance",
                "command": "сухую уборку в кухне",
                "original_utterance": "Попроси Бориса сделать проверку команды сухую уборку в кухне",
            },
        }
        response = await router.dialogs.handle(payload)
        self.assertIn("Уборка не запущена", response["response"]["text"])
        self.assertEqual(self.calls, [])
        observed = router.snapshot()["last_voice_request"]
        self.assertTrue(observed["preview"])
        self.assertEqual(list(observed["plan"][0]["segments"]), [1])
        self.assertEqual(observed["status"], "complete")
        self.assertNotIn("user_id", observed)
        self.assertNotIn("session_id", observed)
        self.assertTrue(published.called)

    async def test_voice_preview_cancel_keeps_an_active_queue_unchanged(self) -> None:
        from custom_components.vacuum_voice.dialogs import Dialogs

        router = self.hass.data["vacuum_voice"]
        accepted = await self.call("execute", {"text": "Борис пропылесось кухню"})
        self.assertTrue(accepted["ok"])
        before = router.snapshot()
        generation = router.engine.generation
        dispatched = list(self.calls)
        dialogs = Dialogs(
            "test-skill", {"owner"}, router.voice, catalog=router.backend.catalog
        )
        payload = {
            "version": "1.0",
            "session": {
                "skill_id": "test-skill",
                "session_id": "preview-cancel",
                "message_id": 1,
                "new": True,
                "user": {"user_id": "owner"},
            },
            "request": {
                "type": "SimpleUtterance",
                "command": "отмени очередь",
                "original_utterance": (
                    "Попроси Бориса сделать проверку команды отмени очередь"
                ),
            },
        }
        try:
            response = await dialogs.handle(payload)
            self.assertTrue(response["response"]["text"])
            self.assertTrue(dialogs.last_request["preview"])
            self.assertEqual(router.engine.generation, generation)
            self.assertEqual(router.snapshot()["queue"], before["queue"])
            self.assertEqual(router.snapshot()["queue_status"], before["queue_status"])
            self.assertEqual(self.calls, dispatched)
        finally:
            dialogs.close()

    async def test_named_activation_reaches_real_status_and_queue_cancel(self) -> None:
        from custom_components.vacuum_voice.dialogs import Dialogs

        router = self.hass.data["vacuum_voice"]
        dialogs = Dialogs(
            "test-skill", {"owner"}, router.voice, catalog=router.backend.catalog
        )
        payload = {
            "version": "1.0",
            "session": {
                "skill_id": "test-skill",
                "session_id": "test",
                "message_id": 1,
                "new": True,
                "user": {"user_id": "owner"},
            },
            "request": {
                "type": "SimpleUtterance",
                "command": "статус",
                "original_utterance": "Попроси Бориса статус",
            },
        }
        try:
            status = await dialogs.handle(payload)
            self.assertEqual(status["response"]["text"], router.engine.message)
            generation = router.engine.generation
            payload["session"]["message_id"] = 2
            payload["request"].update(
                command="отмени очередь",
                original_utterance="Попроси Бориса отмени очередь",
            )
            response = await dialogs.handle(payload)
            self.assertIn("нет очереди", response["response"]["text"])
            self.assertEqual(router.engine.generation, generation)
            self.assertEqual(self.calls, [])
        finally:
            dialogs.close()

    async def test_named_voice_cancel_preserves_another_robots_active_queue(
        self,
    ) -> None:
        from dataclasses import replace

        from custom_components.vacuum_voice.dialogs import Dialogs

        router = self.hass.data["vacuum_voice"]
        accepted = await self.call("execute", {"text": "Борис пропылесось кухню"})
        self.assertTrue(accepted["ok"], accepted)
        robots = router.backend.catalog()
        robots += (replace(robots[0], entity_id="vacuum.other", name="Федор"),)
        dialogs = Dialogs("test-skill", {"owner"}, router.voice, catalog=lambda: robots)
        payload = {
            "version": "1.0",
            "session": {
                "skill_id": "test-skill",
                "session_id": "scoped-cancel",
                "message_id": 1,
                "new": True,
                "user": {"user_id": "owner"},
            },
            "request": {
                "type": "SimpleUtterance",
                "command": "отмени очередь",
                "original_utterance": "Попроси Федора сделать отмени очередь",
            },
        }
        before = router.engine.snapshot()
        generation = router.engine.generation
        dispatched = list(self.calls)
        try:
            await dialogs.handle(payload)
            for command in ("Федор отмени очередь", "отмени очередь Федора"):
                result = await router.voice(command, robots)
                self.assertTrue(result["ok"], result)
                self.assertEqual(router.engine.snapshot(), before)
                self.assertEqual(router.engine.generation, generation)
                self.assertEqual(self.calls, dispatched)
            payload["session"]["message_id"] = 2
            payload["request"]["original_utterance"] = (
                "Попроси Бориса сделать отмени очередь"
            )
            await dialogs.handle(payload)
            self.assertEqual(router.engine.tasks, [])
            self.assertEqual(router.engine.generation, generation + 1)
            self.assertEqual(self.calls, dispatched)
        finally:
            dialogs.close()

    async def test_scoped_cancel_service_preserves_other_queue_and_global_cancels(
        self,
    ) -> None:
        router = self.hass.data["vacuum_voice"]
        accepted = await self.call("execute", {"text": "Борис пропылесось кухню"})
        self.assertTrue(accepted["ok"], accepted)
        before = router.engine.snapshot()
        generation = router.engine.generation
        dispatched = list(self.calls)
        scoped = await self.call("cancel", {"robot_entity_id": "vacuum.other"})
        self.assertTrue(scoped["ok"], scoped)
        self.assertEqual(router.engine.snapshot(), before)
        self.assertEqual(router.engine.generation, generation)
        global_result = await self.call("cancel", {})
        self.assertEqual(global_result["status"], "cancelled")
        self.assertEqual(router.engine.tasks, [])
        self.assertEqual(self.calls, dispatched)

    async def test_dialogs_webhook_denies_missing_command_and_button_payload(
        self,
    ) -> None:
        from custom_components.vacuum_voice.dialogs import Dialogs

        router = self.hass.data["vacuum_voice"]
        router.dialogs = Dialogs(
            "test-skill", {"owner"}, router.voice, catalog=router.backend.catalog
        )
        generation = router.engine.generation
        for utterance in (
            {"type": "SimpleUtterance"},
            {"type": "ButtonPressed", "payload": {"command": "отмени очередь"}},
            {"type": "ButtonPressed", "command": "отмени очередь"},
        ):
            with self.subTest(utterance=utterance):
                body = json.dumps(
                    {
                        "version": "1.0",
                        "session": {
                            "skill_id": "test-skill",
                            "session_id": "validation",
                            "message_id": 1,
                            "user": {"user_id": "owner"},
                        },
                        "request": utterance,
                    }
                ).encode()
                request = SimpleNamespace(
                    content_type="application/json",
                    content_length=len(body),
                    read=AsyncMock(return_value=body),
                )
                response = await router.webhook(self.hass, "test-only", request)
                self.assertEqual(response.status, 403)
                self.assertEqual(router.engine.generation, generation)
                self.assertEqual(self.calls, [])

    async def test_activation_snapshot_keeps_live_map_preflight(self) -> None:
        from custom_components.vacuum_voice.dialogs import Dialogs

        router = self.hass.data["vacuum_voice"]
        self.hass.states.async_set(
            self.ids["map"],
            "idle",
            {"saved_map_id": 7, "rooms": {1: {"name": "Алиса"}}},
        )
        await self.hass.async_block_till_done()
        dialogs = Dialogs(
            "test-skill", {"owner"}, router.voice, catalog=router.backend.catalog
        )
        payload = {
            "version": "1.0",
            "session": {
                "skill_id": "test-skill",
                "session_id": "map-change",
                "message_id": 1,
                "new": True,
                "user": {"user_id": "owner"},
            },
            "request": {
                "type": "SimpleUtterance",
                "command": "алиса",
                "original_utterance": "Попроси Бориса убраться Алиса",
            },
        }
        try:
            asyncio.get_running_loop().call_soon(
                self.hass.states.async_set,
                self.ids["map"],
                "idle",
                {"saved_map_id": 7, "rooms": {1: {"name": "Кухня"}}},
            )
            response = await dialogs.handle(payload)
            self.assertIn("Карта изменилась", response["response"]["text"])
            self.assertEqual(self.calls, [])
        finally:
            dialogs.close()

    async def test_flat_native_event_confirms_owned_start(self) -> None:
        result = await self.call("execute", {"text": "Борис убери кухню"})
        self.assertTrue(result["ok"])
        self.hass.bus.async_fire(
            "dreame_vacuum_task_status",
            {
                "entity_id": self.ids["vacuum"],
                "completed": False,
                "status": "SEGMENT_CLEANING",
                "cleaning_mode": "SWEEPING",
                "active_segments": [1],
            },
        )
        await self.hass.async_block_till_done()
        self.assertEqual(self.hass.data["vacuum_voice"].engine.status, "running")

    async def test_external_mode_edit_halts_owned_queue(self) -> None:
        await self.call("execute", {"text": "Борис убери кухню"})
        self.hass.bus.async_fire(
            "dreame_vacuum_task_status",
            {
                "entity_id": self.ids["vacuum"],
                "completed": False,
                "status": "SEGMENT_CLEANING",
                "cleaning_mode": "SWEEPING",
                "active_segments": [1],
            },
        )
        await self.hass.async_block_till_done()
        self.hass.states.async_set(
            self.ids["cleaning_mode"],
            "mopping",
            {"options": ["sweeping", "sweeping_and_mopping", "mopping"]},
        )
        await self.hass.async_block_till_done()
        self.assertEqual(self.hass.data["vacuum_voice"].engine.status, "halted")

    async def test_mode_changed_after_confirmation_never_starts(self) -> None:
        from custom_components.vacuum_voice.core import PlanError, plan_text

        backend = self.hass.data["vacuum_voice"].backend
        task = plan_text("Борис убери кухню", backend.catalog())[0]
        wait_for = asyncio.wait_for

        async def change_after_confirmation(awaitable, seconds) -> None:
            await wait_for(awaitable, seconds)
            self.hass.states.async_set(
                self.ids["cleaning_mode"],
                "mopping",
                {"options": ["sweeping", "sweeping_and_mopping", "mopping"]},
            )

        with (
            patch(
                "custom_components.vacuum_voice.backend.asyncio.wait_for",
                change_after_confirmation,
            ),
            self.assertRaises(PlanError),
        ):
            await backend.dispatch(task, lambda: True)
        self.assertEqual([call[1] for call in self.calls], ["select_option"])

    async def test_mode_override_rejects_before_any_service(self) -> None:
        for state in ("on", "unavailable", "unknown"):
            with self.subTest(state=state):
                self.hass.states.async_set(self.ids["customized_cleaning"], state)
                response = await self.call("execute", {"text": "Борис помой кухню"})
                self.assertFalse(response["ok"])
                self.assertEqual(self.calls, [])

    async def _native_busy_event(self, job: dict) -> None:
        self.hass.bus.async_fire(
            "dreame_vacuum_task_status", {"entity_id": self.ids["vacuum"], **job}
        )
        await self.hass.async_block_till_done()

    async def _start_busy_queue(
        self,
        *,
        wet: bool = False,
        next_wet: bool | None = None,
        confirmed: bool = True,
        publish_busy: bool = True,
    ) -> tuple:
        await self.call("cancel", {})
        self.hass.states.async_set(self.ids["customized_cleaning"], "off")
        self.hass.states.async_set(self.ids["vacuum"], "docked", {"selected_map_id": 7})
        self.hass.states.async_set(
            self.ids["cleaning_mode"],
            "sweeping",
            {"options": ["sweeping", "sweeping_and_mopping"]},
        )
        self.hass.states.async_set(
            self.ids["cleaning_history"], "2026-12-03T00:00:00+00:00", {}
        )
        await self.hass.async_block_till_done()
        self.calls.clear()
        task = {
            "robot_entity_id": self.ids["vacuum"],
            "cleaning_mode": "vacuum_and_mop" if wet else "vacuum_only",
            "target_type": "segments",
            "segments": [1],
        }
        next_task = dict(task)
        if next_wet is not None:
            next_task["cleaning_mode"] = "vacuum_and_mop" if next_wet else "vacuum_only"
        response = await self.call(
            "start_queue", {"tasks": [task, next_task], "dry_run": False}
        )
        self.assertTrue(response["ok"], response)
        self.assertEqual(
            [call[1] for call in self.calls], ["select_option", "vacuum_clean_segment"]
        )
        router = self.hass.data["vacuum_voice"]
        if confirmed:
            await self._native_busy_event(
                {
                    "completed": False,
                    "status": "SEGMENT_CLEANING",
                    "active_segments": [1],
                    "cleaning_mode": "SWEEPING_AND_MOPPING" if wet else "SWEEPING",
                }
            )
            self.assertEqual(router.engine.status, "running")
        attrs = {
            "selected_map_id": 7,
            "started": True,
            "customized_cleaning": False,
            "cleaning_mode": "Sweeping and mopping" if wet else "Sweeping",
        }
        if publish_busy:
            self.hass.states.async_set(self.ids["vacuum"], "cleaning", attrs)
            await self.hass.async_block_till_done()
        return router, attrs

    async def test_first_ack_and_unavailable_batch_recheck_the_settled_raw_proof(
        self,
    ) -> None:
        for ack_first, raw_customized in (
            (False, False),
            (False, True),
            (False, None),
            (True, False),
            (True, True),
            (True, None),
        ):
            with self.subTest(ack_first=ack_first, raw=raw_customized):
                router, attrs = await self._start_busy_queue(
                    confirmed=False, publish_busy=False
                )
                packet = {
                    "entity_id": self.ids["vacuum"],
                    "completed": False,
                    "status": "SEGMENT_CLEANING",
                    "active_segments": [1],
                    "cleaning_mode": "SWEEPING",
                }
                if ack_first:
                    await self._native_busy_event(packet)
                    self.assertTrue(router.engine.started)
                    self.assertEqual(router.engine.status, "running")
                changed = {**attrs, "customized_cleaning": raw_customized}
                if raw_customized is None:
                    changed.pop("customized_cleaning")
                self.hass.states.async_set(
                    self.ids["customized_cleaning"], "unavailable"
                )
                self.hass.states.async_set(self.ids["vacuum"], "cleaning", changed)
                if not ack_first:
                    # The first service has returned: HA processes this packet with no event lock wait.
                    self.hass.bus.async_fire("dreame_vacuum_task_status", packet)
                    self.assertTrue(router.engine.started)
                await self.hass.async_block_till_done()
                self.assertEqual(
                    router.engine.status,
                    "running" if raw_customized is False else "halted",
                )
                self.assertEqual(len(self.calls), 2)

    async def test_last_successful_step_waits_for_physical_idle_without_ready_controls(
        self,
    ) -> None:
        self.hass.states.async_set(
            self.ids["cleaning_history"], "2026-12-03T00:00:00+00:00", {}
        )
        response = await self.call(
            "clean",
            {
                "robot_entity_id": self.ids["vacuum"],
                "cleaning_mode": "vacuum_only",
                "target_type": "segments",
                "segments": [1],
                "dry_run": False,
            },
        )
        self.assertTrue(response["ok"], response)
        await self._native_busy_event(
            {
                "completed": False,
                "status": "SEGMENT_CLEANING",
                "active_segments": [1],
                "cleaning_mode": "SWEEPING",
            }
        )
        router = self.hass.data["vacuum_voice"]
        attrs = {
            "selected_map_id": 7,
            "started": True,
            "customized_cleaning": False,
            "cleaning_mode": "Sweeping",
        }
        self.hass.states.async_set(self.ids["vacuum"], "returning", attrs)
        self.hass.states.async_set(self.ids["customized_cleaning"], "unavailable")
        await self.hass.async_block_till_done()
        await self._finish_busy_job_with_history(router)
        self.assertEqual(router.engine.status, "awaiting_ready")
        self.assertEqual(len(router.engine.tasks), 1)
        self.assertEqual(len(self.calls), 2)
        self.hass.states.async_set(
            self.ids["vacuum"], "docked", {**attrs, "started": False}
        )
        await self.hass.async_block_till_done()
        self.assertEqual(
            self.hass.states.get(self.ids["customized_cleaning"]).state, "unavailable"
        )
        self.assertEqual(router.engine.status, "completed")
        self.assertEqual(router.engine.tasks, [])
        self.assertEqual(len(self.calls), 2)

    async def _prepare_dispatch_deadline_case(self, *, second: bool) -> SimpleNamespace:
        async def record_clean(call) -> None:
            self.calls.append((call.domain, call.service, dict(call.data)))
            self.contexts.append(call.context)

        self.hass.services.async_register(
            "dreame_vacuum", "vacuum_clean_segment", record_clean
        )
        if second:
            router, attrs = await self._start_busy_queue()
            self.hass.states.async_set(self.ids["customized_cleaning"], "unavailable")
            await self.hass.async_block_till_done()
            await self._finish_busy_job_with_history(router)
        else:
            router = self.hass.data["vacuum_voice"]
            attrs = {
                "selected_map_id": 7,
                "started": True,
                "customized_cleaning": False,
                "cleaning_mode": "Sweeping",
            }
        case = SimpleNamespace(
            router=router,
            attrs=attrs,
            entered=asyncio.Event(),
            release=asyncio.Event(),
            halted=asyncio.Event(),
            early_started=False,
            lock_held=False,
            payload={
                "robot_entity_id": self.ids["vacuum"],
                "cleaning_mode": "vacuum_only",
                "target_type": "segments",
                "segments": [1],
                "dry_run": False,
            },
        )

        def observe_halt() -> None:
            if router.engine.status == "halted":
                case.halted.set()

        case.observer = observe_halt
        router.listeners.add(observe_halt)

        async def pending_clean(call) -> None:
            self.calls.append((call.domain, call.service, dict(call.data)))
            self.contexts.append(call.context)
            self.hass.states.async_set(self.ids["customized_cleaning"], "unavailable")
            self.hass.states.async_set(self.ids["vacuum"], "cleaning", attrs)
            case.lock_held = router.event_lock.locked()
            self.hass.bus.async_fire(
                "dreame_vacuum_task_status",
                {
                    "entity_id": self.ids["vacuum"],
                    "completed": False,
                    "status": "SEGMENT_CLEANING",
                    "active_segments": [1],
                    "cleaning_mode": "SWEEPING",
                },
            )
            await asyncio.sleep(0)
            case.early_started = router.engine.started
            case.entered.set()
            await case.release.wait()

        self.hass.services.async_register(
            "dreame_vacuum", "vacuum_clean_segment", pending_clean
        )
        return case

    async def test_dispatch_deadline_releases_outer_locks_with_the_native_service_pending(
        self,
    ) -> None:
        from custom_components.vacuum_voice import engine as engine_module

        for second in (False, True):
            with self.subTest(second=second):
                case = await self._prepare_dispatch_deadline_case(second=second)
                submit = None
                entered = asyncio.create_task(case.entered.wait())
                halted = asyncio.create_task(case.halted.wait())
                try:
                    with patch.object(engine_module, "START_TIMEOUT", 0.2):
                        if second:
                            self.hass.states.async_set(
                                self.ids["customized_cleaning"], "off"
                            )
                            self.hass.states.async_set(
                                self.ids["vacuum"],
                                "docked",
                                {**case.attrs, "started": False},
                            )
                        else:
                            submit = asyncio.create_task(
                                self.call("clean", case.payload)
                            )
                        ready, _pending = await asyncio.wait({entered}, timeout=2)
                        self.assertIn(
                            entered,
                            ready,
                            "Native service did not enter the held phase",
                        )
                        self.assertEqual(case.lock_held, second)
                        if not second:
                            self.assertTrue(
                                case.early_started,
                                "The first job acknowledgement must already be processed",
                            )
                        done, _pending = await asyncio.wait({halted}, timeout=2)
                        self.assertIn(
                            halted,
                            done,
                            "Pending native dispatch exceeded its independent deadline",
                        )
                        await asyncio.sleep(0)
                        self.assertEqual(case.router.engine.status, "halted")
                        self.assertFalse(case.router.event_lock.locked())
                        self.assertFalse(case.router.engine._command_lock.locked())
                        before = len(self.calls)
                        retry = await self.call("clean", case.payload)
                        self.assertFalse(retry["ok"])
                        self.assertEqual(retry["code"], "busy")
                        self.assertEqual(len(self.calls), before)
                finally:
                    case.release.set()
                    await self.hass.async_block_till_done()
                    case.router.listeners.discard(case.observer)
                    for waiter in (entered, halted):
                        waiter.cancel()
                    await asyncio.gather(entered, halted, return_exceptions=True)
                    if submit:
                        await submit
                self.assertEqual(case.router.engine.status, "halted")
                self.assertEqual(case.router.engine.tasks, [])
                self.assertEqual(
                    sum(call[1] == "vacuum_clean_segment" for call in self.calls),
                    2 if second else 1,
                )

    async def test_late_mode_selection_cannot_start_after_dispatch_timeout(
        self,
    ) -> None:
        from custom_components.vacuum_voice import engine as engine_module

        router = self.hass.data["vacuum_voice"]
        entered, release, settled = (asyncio.Event() for _ in range(3))

        async def pending_mode(call) -> None:
            self.calls.append((call.domain, call.service, dict(call.data)))
            self.contexts.append(call.context)
            entered.set()
            try:
                await release.wait()
            finally:
                settled.set()
            self.hass.states.async_set(
                self.ids["cleaning_mode"],
                call.data["option"],
                dict(self.hass.states.get(self.ids["cleaning_mode"]).attributes),
            )

        self.hass.services.async_register("select", "select_option", pending_mode)
        payload = {
            "robot_entity_id": self.ids["vacuum"],
            "cleaning_mode": "vacuum_and_mop",
            "target_type": "segments",
            "segments": [1],
            "dry_run": False,
        }
        with patch.object(engine_module, "START_TIMEOUT", 0.2):
            request = asyncio.create_task(self.call("clean", payload))
            try:
                await asyncio.wait_for(entered.wait(), 2)
                done, _ = await asyncio.wait({request}, timeout=2)
                self.assertIn(
                    request, done, "Mode selection exceeded the dispatch deadline"
                )
                response = await request
                self.assertFalse(response["ok"], response)
                self.assertEqual(router.engine.status, "halted")
                self.assertFalse(router.engine._command_lock.locked())
                self.assertFalse(settled.is_set())
                self.assertEqual([call[1] for call in self.calls], ["select_option"])
                retry = await self.call("clean", payload)
                self.assertEqual(retry["code"], "busy")
            finally:
                release.set()
                await self.hass.async_block_till_done()
                await request
        self.assertEqual(router.engine.status, "halted")
        self.assertEqual(router.engine.tasks, [])
        self.assertEqual([call[1] for call in self.calls], ["select_option"])

    async def test_busy_customized_control_preserves_queue_until_success_and_ready(
        self,
    ) -> None:
        router, attrs = await self._start_busy_queue()
        started_at = router.engine.started_at
        self.hass.states.async_set(self.ids["customized_cleaning"], "unavailable")
        await self.hass.async_block_till_done()
        self.assertEqual(router.engine.status, "running")
        self.assertEqual(len(router.engine.tasks), 2)
        self.assertFalse(router.snapshot()["robots"][0]["ready"])
        self.assertEqual(len(self.calls), 2)
        await self._native_busy_event({"completed": True})
        self.assertEqual(router.engine.status, "awaiting_history")
        self.hass.states.async_set(self.ids["customized_cleaning"], "off")
        self.hass.states.async_set(
            self.ids["vacuum"], "docked", {**attrs, "started": False}
        )
        await self.hass.async_block_till_done()
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(router.engine.status, "awaiting_history")
        self.hass.states.async_set(
            self.ids["cleaning_history"],
            "2026-12-03T00:01:00+00:00",
            {"new": {"timestamp": started_at, "completed": True}},
        )
        await self.hass.async_block_till_done()
        self.assertEqual(router.engine.index, 1)
        self.assertEqual(router.engine.status, "starting")
        self.assertEqual(
            [call[1] for call in self.calls],
            [
                "select_option",
                "vacuum_clean_segment",
                "select_option",
                "vacuum_clean_segment",
            ],
        )
        self.assertEqual(
            self.calls[3][2], {"entity_id": self.ids["vacuum"], "segments": [1]}
        )

    async def _finish_busy_job_with_history(self, router) -> None:
        started_at = router.engine.started_at
        await self._native_busy_event({"completed": True})
        self.hass.states.async_set(
            self.ids["cleaning_history"],
            "2026-12-03T00:01:00+00:00",
            {"new": {"timestamp": started_at, "completed": True}},
        )
        await self.hass.async_block_till_done()
        self.assertEqual(router.engine.status, "awaiting_ready")
        self.assertEqual(len(self.calls), 2)

    async def test_dry_availability_entry_and_exit_accept_both_entity_write_orders(
        self,
    ) -> None:
        for control_first in (False, True):
            with self.subTest(control_first=control_first):
                router, attrs = await self._start_busy_queue(publish_busy=False)
                entry = [
                    (self.ids["vacuum"], "cleaning", attrs),
                    (self.ids["customized_cleaning"], "unavailable", {}),
                ]
                if control_first:
                    entry.reverse()
                # Dreame writes one coordinator batch synchronously; do not await between entities.
                for entity_id, state, attributes in entry:
                    self.hass.states.async_set(entity_id, state, attributes)
                await self.hass.async_block_till_done()
                self.assertEqual(router.engine.status, "running")
                self.assertEqual(len(self.calls), 2)
                await self._finish_busy_job_with_history(router)
                restored = [
                    (self.ids["vacuum"], "docked", {**attrs, "started": False}),
                    (self.ids["customized_cleaning"], "off", {}),
                ]
                if control_first:
                    restored.reverse()
                for entity_id, state, attributes in restored:
                    self.hass.states.async_set(entity_id, state, attributes)
                await self.hass.async_block_till_done()
                self.assertEqual(router.engine.index, 1)
                self.assertEqual(router.engine.status, "starting")
                self.assertEqual(len(self.calls), 4)
                await self.hass.async_block_till_done()
                self.assertEqual(len(self.calls), 4)

    async def test_wet_phase_entry_and_exit_accept_both_entity_write_orders(
        self,
    ) -> None:
        options = {"options": ["sweeping", "sweeping_and_mopping"]}
        for control_first in (False, True):
            with self.subTest(control_first=control_first):
                router, attrs = await self._start_busy_queue(wet=True)
                self.hass.states.async_set(
                    self.ids["customized_cleaning"], "unavailable"
                )
                await self.hass.async_block_till_done()
                for returning in (True, False):
                    batch = [
                        (
                            self.ids["vacuum"],
                            "cleaning",
                            {**attrs, "returning_to_wash": returning},
                        ),
                        (
                            self.ids["cleaning_mode"],
                            "unavailable" if returning else "sweeping_and_mopping",
                            options,
                        ),
                    ]
                    if control_first:
                        batch.reverse()
                    for entity_id, state, attributes in batch:
                        self.hass.states.async_set(entity_id, state, attributes)
                    await self.hass.async_block_till_done()
                    self.assertEqual(router.engine.status, "running")
                    self.assertEqual(len(self.calls), 2)

    async def test_finished_job_waits_for_controls_and_control_event_dispatches_once(
        self,
    ) -> None:
        router, attrs = await self._start_busy_queue()
        self.hass.states.async_set(self.ids["customized_cleaning"], "unavailable")
        await self.hass.async_block_till_done()
        self.assertEqual(router.engine.status, "running")
        await self._finish_busy_job_with_history(router)
        settled = {**attrs, "started": False}
        self.hass.states.async_set(self.ids["vacuum"], "docked", settled)
        await self.hass.async_block_till_done()
        self.assertEqual(router.engine.status, "awaiting_ready")
        self.assertEqual(router.engine.index, 0)
        self.assertEqual(len(router.engine.tasks), 2)
        self.assertEqual(len(self.calls), 2)
        self.hass.states.async_set(
            self.ids["vacuum"], "docked", {**settled, "battery": 98}
        )
        await self.hass.async_block_till_done()
        self.assertEqual(router.engine.status, "awaiting_ready")
        self.assertEqual(len(self.calls), 2)
        vacuum_before = self.hass.states.get(self.ids["vacuum"])
        self.hass.states.async_set(self.ids["customized_cleaning"], "off")
        await self.hass.async_block_till_done()
        self.assertIs(self.hass.states.get(self.ids["vacuum"]), vacuum_before)
        self.assertEqual(router.engine.index, 1)
        self.assertEqual(router.engine.status, "starting")
        self.assertEqual(len(self.calls), 4)
        self.assertEqual(
            self.calls[3][2], {"entity_id": self.ids["vacuum"], "segments": [1]}
        )
        await self.hass.async_block_till_done()
        self.assertEqual(len(self.calls), 4)

    async def _hold_second_clean_after_native_start(
        self, override_state: str, *, raw_customized: bool | None, delay_ack: bool
    ) -> tuple:
        async def record_clean(call) -> None:
            self.calls.append((call.domain, call.service, dict(call.data)))
            self.contexts.append(call.context)

        self.hass.services.async_register(
            "dreame_vacuum", "vacuum_clean_segment", record_clean
        )
        router, attrs = await self._start_busy_queue()
        self.hass.states.async_set(self.ids["customized_cleaning"], "unavailable")
        await self.hass.async_block_till_done()
        await self._finish_busy_job_with_history(router)
        entered, allow_ack, ack_sent, release = (asyncio.Event() for _ in range(4))
        if not delay_ack:
            allow_ack.set()
        started_attrs = dict(attrs)
        if raw_customized is None:
            started_attrs.pop("customized_cleaning")
        else:
            started_attrs["customized_cleaning"] = raw_customized

        async def clean_and_publish(call) -> None:
            self.calls.append((call.domain, call.service, dict(call.data)))
            self.contexts.append(call.context)
            # The native state batch can precede acknowledgement by a loop turn.
            self.hass.states.async_set(self.ids["customized_cleaning"], override_state)
            self.hass.states.async_set(self.ids["vacuum"], "cleaning", started_attrs)
            entered.set()
            await allow_ack.wait()
            self.hass.bus.async_fire(
                "dreame_vacuum_task_status",
                {
                    "entity_id": self.ids["vacuum"],
                    "completed": False,
                    "status": "SEGMENT_CLEANING",
                    "active_segments": [1],
                    "cleaning_mode": "SWEEPING",
                },
            )
            ack_sent.set()
            await release.wait()

        self.hass.services.async_register(
            "dreame_vacuum", "vacuum_clean_segment", clean_and_publish
        )
        self.hass.states.async_set(self.ids["customized_cleaning"], "off")
        self.hass.states.async_set(
            self.ids["vacuum"], "docked", {**attrs, "started": False}
        )
        return router, entered, allow_ack, ack_sent, release

    async def test_second_native_start_survives_deferred_availability_but_not_explicit_override(
        self,
    ) -> None:
        for override_state, raw_customized, delay_ack in (
            ("unavailable", False, False),
            ("unavailable", False, True),
            ("unavailable", True, True),
            ("unavailable", None, True),
            ("on", False, True),
            ("unknown", False, True),
        ):
            with self.subTest(
                override=override_state, raw=raw_customized, delayed=delay_ack
            ):
                (
                    router,
                    entered,
                    allow_ack,
                    ack_sent,
                    release,
                ) = await self._hold_second_clean_after_native_start(
                    override_state,
                    raw_customized=raw_customized,
                    delay_ack=delay_ack,
                )
                try:
                    await asyncio.wait_for(entered.wait(), timeout=1)
                    await asyncio.sleep(0)
                    if override_state == "unavailable":
                        self.assertIn(
                            router.engine.status, ("dispatching", "starting", "running")
                        )
                        self.assertEqual(router.engine.index, 1)
                        self.assertEqual(len(router.engine.tasks), 2)
                    else:
                        self.assertEqual(router.engine.status, "halted")
                    allow_ack.set()
                    await asyncio.wait_for(ack_sent.wait(), timeout=1)
                    await asyncio.sleep(0)
                finally:
                    allow_ack.set()
                    release.set()
                    await self.hass.async_block_till_done()
                safe = override_state == "unavailable" and raw_customized is False
                self.assertEqual(router.engine.status, "running" if safe else "halted")
                self.assertEqual(
                    sum(call[1] == "vacuum_clean_segment" for call in self.calls), 2
                )
                if safe:
                    self.assertTrue(router.engine.started)
                    self.assertEqual(router.engine.index, 1)
                    self.assertEqual(len(router.engine.tasks), 2)

    async def test_mode_options_only_recovery_advances_ready_queue_exactly_once(
        self,
    ) -> None:
        router, attrs = await self._start_busy_queue()
        self.hass.states.async_set(self.ids["customized_cleaning"], "unavailable")
        await self.hass.async_block_till_done()
        await self._finish_busy_job_with_history(router)
        self.hass.states.async_set(
            self.ids["cleaning_mode"], "sweeping", {"options": []}
        )
        self.hass.states.async_set(self.ids["customized_cleaning"], "off")
        self.hass.states.async_set(
            self.ids["vacuum"], "docked", {**attrs, "started": False}
        )
        await self.hass.async_block_till_done()
        self.assertEqual(router.engine.status, "awaiting_ready")
        self.assertEqual(router.engine.index, 0)
        self.assertEqual(len(self.calls), 2)
        vacuum_before = self.hass.states.get(self.ids["vacuum"])
        self.hass.states.async_set(
            self.ids["cleaning_mode"], "sweeping", {"options": ["sweeping"]}
        )
        await self.hass.async_block_till_done()
        self.assertIs(self.hass.states.get(self.ids["vacuum"]), vacuum_before)
        self.assertEqual(router.engine.index, 1)
        self.assertEqual(router.engine.status, "starting")
        self.assertEqual(len(self.calls), 4)
        self.assertEqual(
            sum(call[1] == "vacuum_clean_segment" for call in self.calls), 2
        )
        await self.hass.async_block_till_done()
        self.assertEqual(router.engine.status, "starting")
        self.assertEqual(len(self.calls), 4)

    async def test_old_control_check_does_not_interrupt_the_next_mode_setup(
        self,
    ) -> None:
        router, attrs = await self._start_busy_queue(next_wet=True)
        generation = router.engine.generation
        self.hass.states.async_set(self.ids["customized_cleaning"], "unavailable")
        await self.hass.async_block_till_done()
        await self._finish_busy_job_with_history(router)
        entered, release = asyncio.Event(), asyncio.Event()

        async def gated_mode(call) -> None:
            self.calls.append((call.domain, call.service, dict(call.data)))
            self.contexts.append(call.context)
            entered.set()
            await release.wait()
            self.hass.states.async_set(
                self.ids["cleaning_mode"],
                call.data["option"],
                dict(self.hass.states.get(self.ids["cleaning_mode"]).attributes),
            )

        self.hass.services.async_register("select", "select_option", gated_mode)
        # The old step schedules a check before the same batch advances the index.
        self.hass.states.async_set(self.ids["customized_cleaning"], "off")
        self.hass.states.async_set(
            self.ids["vacuum"], "docked", {**attrs, "started": False}
        )
        try:
            await asyncio.wait_for(entered.wait(), timeout=1)
            await asyncio.sleep(0)
            self.assertEqual(router.engine.generation, generation)
            self.assertEqual(router.engine.index, 1)
            self.assertEqual(router.engine.status, "dispatching")
            self.assertFalse(router.engine.started)
            self.assertEqual(
                self.hass.states.get(self.ids["cleaning_mode"]).state, "sweeping"
            )
            self.assertEqual(len(self.calls), 3)
            self.assertEqual(self.calls[-1][2]["option"], "sweeping_and_mopping")
        finally:
            release.set()
            await self.hass.async_block_till_done()
        self.assertEqual(router.engine.status, "starting")
        self.assertFalse(router.engine.started)
        self.assertEqual(len(self.calls), 4)
        self.assertEqual(self.calls[-1][1], "vacuum_clean_segment")

    async def test_old_mode_less_packet_cannot_acknowledge_the_next_identical_step(
        self,
    ) -> None:
        router, attrs = await self._start_busy_queue()
        generation = router.engine.generation
        started_at = router.engine.started_at
        self.hass.states.async_set(self.ids["customized_cleaning"], "unavailable")
        await self.hass.async_block_till_done()
        # Deliberately identical targets/modes: only dispatch ownership distinguishes them.
        self.hass.bus.async_fire(
            "dreame_vacuum_task_status",
            {
                "entity_id": self.ids["vacuum"],
                "completed": False,
                "status": "SEGMENT_CLEANING",
                "active_segments": [1],
            },
        )
        self.hass.bus.async_fire(
            "dreame_vacuum_task_status",
            {
                "entity_id": self.ids["vacuum"],
                "completed": True,
                "cleaning_mode": "SWEEPING",
            },
        )
        self.hass.states.async_set(
            self.ids["cleaning_history"],
            "2026-12-03T00:01:00+00:00",
            {"new": {"timestamp": started_at, "completed": True}},
        )
        self.hass.states.async_set(self.ids["customized_cleaning"], "off")
        self.hass.states.async_set(
            self.ids["vacuum"], "docked", {**attrs, "started": False}
        )
        await self.hass.async_block_till_done()
        self.assertEqual(router.engine.generation, generation)
        self.assertEqual(router.engine.index, 1)
        self.assertEqual(router.engine.status, "starting")
        self.assertFalse(router.engine.started)
        self.assertEqual(len(self.calls), 4)
        await self.hass.async_block_till_done()
        self.assertEqual(router.engine.status, "starting")
        self.assertFalse(router.engine.started)
        self.assertEqual(len(self.calls), 4)

    async def test_mode_less_native_event_uses_verified_wet_mode_without_hiding_mismatch(
        self,
    ) -> None:
        router, attrs = await self._start_busy_queue(wet=True)
        self.hass.states.async_set(
            self.ids["vacuum"], "cleaning", {**attrs, "returning_to_wash": True}
        )
        self.hass.states.async_set(self.ids["customized_cleaning"], "unavailable")
        self.hass.states.async_set(
            self.ids["cleaning_mode"],
            "unavailable",
            {"options": ["sweeping", "sweeping_and_mopping"]},
        )
        await self.hass.async_block_till_done()
        self.assertEqual(router.engine.status, "running")
        packet = {
            "completed": False,
            "status": "SEGMENT_CLEANING",
            "active_segments": [1],
        }
        await self._native_busy_event(packet)
        self.assertEqual(router.engine.status, "running")
        self.assertEqual(len(self.calls), 2)
        await self._native_busy_event({**packet, "cleaning_mode": "MOPPING"})
        self.assertEqual(router.engine.status, "halted")
        self.assertEqual(len(self.calls), 2)

    async def test_busy_robot_terminal_states_keep_the_robot_state_halt_reason(
        self,
    ) -> None:
        for state in ("paused", "error", "unavailable", "unknown"):
            with self.subTest(state=state):
                router, attrs = await self._start_busy_queue()
                self.hass.states.async_set(
                    self.ids["customized_cleaning"], "unavailable"
                )
                await self.hass.async_block_till_done()
                self.assertEqual(router.engine.status, "running")
                self.hass.states.async_set(self.ids["vacuum"], state, attrs)
                await self.hass.async_block_till_done()
                self.assertEqual(router.engine.status, "halted")
                self.assertIn(
                    "Пылесос остановлен или недоступен", router.engine.message
                )
                self.assertEqual(len(self.calls), 2)

    async def test_busy_raw_attribute_changes_halt_without_a_state_string_change(
        self,
    ) -> None:
        for key, value in (
            ("customized_cleaning", True),
            ("customized_cleaning", None),
            ("cleaning_mode", "Mopping"),
            ("cleaning_mode", "Unknown"),
            ("cleaning_mode", None),
            ("started", None),
            ("selected_map_id", 8),
        ):
            with self.subTest(key=key, value=value):
                router, attrs = await self._start_busy_queue()
                self.hass.states.async_set(
                    self.ids["customized_cleaning"], "unavailable"
                )
                await self.hass.async_block_till_done()
                self.assertEqual(router.engine.status, "running")
                changed = {**attrs, key: value}
                if value is None:
                    changed.pop(key)
                self.hass.states.async_set(self.ids["vacuum"], "cleaning", changed)
                await self.hass.async_block_till_done()
                self.assertEqual(router.engine.status, "halted")
                self.assertEqual(
                    self.hass.states.get(self.ids["vacuum"]).state, "cleaning"
                )
                self.assertEqual(len(self.calls), 2)

    async def test_busy_override_requires_confirmation_and_rejects_on_or_unknown(
        self,
    ) -> None:
        from custom_components.vacuum_voice.engine import START_TIMEOUT

        scheduled = []
        call_later = self.hass.loop.call_later

        def record_timer(
            delay, callback, *args: object, **kwargs: object
        ) -> asyncio.TimerHandle:
            handle = call_later(delay, callback, *args, **kwargs)
            scheduled.append((delay, callback, handle))
            return handle

        for confirmed, state in (
            (False, "unavailable"),
            (True, "on"),
            (True, "unknown"),
        ):
            with self.subTest(confirmed=confirmed, state=state):
                scheduled.clear()
                with patch.object(
                    self.hass.loop, "call_later", side_effect=record_timer
                ):
                    router, _attrs = await self._start_busy_queue(confirmed=confirmed)
                self.hass.states.async_set(self.ids["customized_cleaning"], state)
                await self.hass.async_block_till_done()
                if not confirmed:
                    self.assertEqual(router.engine.status, "starting")
                    self.assertFalse(router.engine.started)
                    self.assertEqual(len(self.calls), 2)
                    deadlines = [
                        callback
                        for delay, callback, handle in scheduled
                        if delay == START_TIMEOUT
                        and getattr(callback, "__module__", "")
                        == "custom_components.vacuum_voice.engine"
                        and not handle.cancelled()
                    ]
                    self.assertEqual(len(deadlines), 1)
                    deadlines[0]()
                    self.assertIn("подтверждение", router.engine.message)
                self.assertEqual(router.engine.status, "halted")
                self.assertEqual(len(self.calls), 2)

    async def test_wet_return_to_wash_allows_unavailable_mode_then_exact_restoration(
        self,
    ) -> None:
        router, attrs = await self._start_busy_queue(wet=True)
        attrs["returning_to_wash"] = True
        self.hass.states.async_set(self.ids["vacuum"], "cleaning", attrs)
        self.hass.states.async_set(self.ids["customized_cleaning"], "unavailable")
        options = {"options": ["sweeping", "sweeping_and_mopping"]}
        self.hass.states.async_set(self.ids["cleaning_mode"], "unavailable", options)
        await self.hass.async_block_till_done()
        self.assertEqual(router.engine.status, "running")
        self.assertFalse(router.snapshot()["robots"][0]["ready"])
        self.assertEqual(len(self.calls), 2)
        self.hass.states.async_set(
            self.ids["cleaning_mode"], "sweeping_and_mopping", options
        )
        self.hass.states.async_set(
            self.ids["vacuum"], "cleaning", {**attrs, "returning_to_wash": False}
        )
        await self.hass.async_block_till_done()
        self.assertEqual(router.engine.status, "running")
        self.assertEqual(len(self.calls), 2)
        self.hass.states.async_set(self.ids["cleaning_mode"], "sweeping", options)
        await self.hass.async_block_till_done()
        self.assertEqual(router.engine.status, "halted")
        self.assertEqual(len(self.calls), 2)

    async def test_wet_unavailable_mode_rechecks_phase_and_raw_mode_on_every_update(
        self,
    ) -> None:
        for key, value in (
            ("returning_to_wash", False),
            ("returning_to_wash", None),
            ("cleaning_mode", "Mopping"),
            ("cleaning_mode", None),
        ):
            with self.subTest(key=key, value=value):
                router, attrs = await self._start_busy_queue(wet=True)
                attrs["returning_to_wash"] = True
                self.hass.states.async_set(self.ids["vacuum"], "cleaning", attrs)
                self.hass.states.async_set(
                    self.ids["customized_cleaning"], "unavailable"
                )
                self.hass.states.async_set(
                    self.ids["cleaning_mode"],
                    "unavailable",
                    {"options": ["sweeping", "sweeping_and_mopping"]},
                )
                await self.hass.async_block_till_done()
                self.assertEqual(router.engine.status, "running")
                changed = {**attrs, key: value}
                if value is None:
                    changed.pop(key)
                self.hass.states.async_set(self.ids["vacuum"], "cleaning", changed)
                await self.hass.async_block_till_done()
                self.assertEqual(router.engine.status, "halted")
                self.assertEqual(len(self.calls), 2)

    async def test_busy_exception_cannot_apply_to_a_future_robot(self) -> None:
        from dataclasses import replace

        from homeassistant.helpers import device_registry as dr
        from homeassistant.helpers import entity_registry as er

        router, attrs = await self._start_busy_queue()
        registry = er.async_get(self.hass)
        owner = registry.async_get(self.ids["vacuum"])
        entry = self.hass.config_entries.async_get_entry(owner.config_entry_id)
        device = dr.async_get(self.hass).async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={("dreame_vacuum", "second")},
            name="Second",
        )
        entities = {}
        for domain, key in (
            ("vacuum", "dreame_vacuum"),
            ("switch", "customized_cleaning"),
        ):
            created = registry.async_get_or_create(
                domain,
                "dreame_vacuum",
                f"second_{key}",
                config_entry=entry,
                device_id=device.id,
                suggested_object_id=f"second_{key}",
                translation_key=key,
            )
            entities[domain] = created.entity_id
        self.hass.states.async_set(entities["vacuum"], "cleaning", attrs)
        self.hass.states.async_set(entities["switch"], "off")
        await self.hass.async_block_till_done()
        # This fixture isolates ownership of a pending target; no second robot is dispatched.
        router.engine.tasks.append(
            replace(router.engine.current, robot_entity_id=entities["vacuum"])
        )
        self.hass.states.async_set(entities["switch"], "unavailable")
        await self.hass.async_block_till_done()
        self.assertEqual(router.engine.status, "halted")
        self.assertEqual(len(self.calls), 2)

    async def test_pending_robot_power_edit_prevents_queued_override(self) -> None:
        from dataclasses import replace

        from homeassistant.helpers import device_registry as dr
        from homeassistant.helpers import entity_registry as er

        router, _attrs = await self._start_busy_queue()
        registry = er.async_get(self.hass)
        owner = registry.async_get(self.ids["vacuum"])
        entry = self.hass.config_entries.async_get_entry(owner.config_entry_id)
        device = dr.async_get(self.hass).async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={("dreame_vacuum", "pending-power")},
            name="Pending robot",
        )
        entities = {}
        for domain, key in (
            ("vacuum", "dreame_vacuum"),
            ("select", "suction_level"),
        ):
            created = registry.async_get_or_create(
                domain,
                "dreame_vacuum",
                f"pending_{key}",
                config_entry=entry,
                device_id=device.id,
                suggested_object_id=f"pending_{key}",
                translation_key=key,
            )
            entities[domain] = created.entity_id
        options = {"options": ["quiet", "standard", "turbo"]}
        self.hass.states.async_set(entities["vacuum"], "docked")
        self.hass.states.async_set(entities["select"], "standard", options)
        await self.hass.async_block_till_done()
        router.engine.tasks.append(
            replace(
                router.engine.current,
                robot_entity_id=entities["vacuum"],
                suction_level="quiet",
            )
        )
        generation = router.engine.generation
        dispatched = list(self.calls)
        # Metadata refreshes do not imply a manual power edit on an idle robot.
        self.hass.states.async_set(
            entities["select"], "standard", {**options, "friendly_name": "New label"}
        )
        await self.hass.async_block_till_done()
        self.assertEqual(router.engine.generation, generation)
        # Selecting the queued value also preserves the planned work.
        self.hass.states.async_set(entities["select"], "quiet", options)
        await self.hass.async_block_till_done()
        self.assertEqual(router.engine.generation, generation)
        # A conflicting explicit change stops queue ownership without a device call.
        self.hass.states.async_set(entities["select"], "turbo", options)
        await self.hass.async_block_till_done()
        self.assertEqual(router.engine.status, "halted")
        self.assertEqual(router.engine.tasks, [])
        self.assertIn("Мощность изменена вручную", router.engine.message)
        self.assertEqual(self.hass.states.get(entities["select"]).state, "turbo")
        self.assertEqual(self.calls, dispatched)

    async def test_same_robot_pending_power_preserves_manual_edit(self) -> None:
        from dataclasses import replace

        router, _attrs = await self._start_busy_queue()
        self.assertIsNone(router.engine.current.suction_level)
        router.engine.tasks[1] = replace(router.engine.tasks[1], suction_level="quiet")
        dispatched = list(self.calls)
        self.hass.states.async_set(
            self.ids["suction_level"],
            "turbo",
            {"options": ["quiet", "standard", "strong", "turbo"]},
        )
        await self.hass.async_block_till_done()
        self.assertEqual(router.engine.status, "halted")
        self.assertEqual(router.engine.tasks, [])
        self.assertEqual(self.hass.states.get(self.ids["suction_level"]).state, "turbo")
        await self._native_busy_event({"completed": True})
        self.assertEqual(self.calls, dispatched)

    async def test_power_metadata_during_preparation_does_not_cancel_dispatch(
        self,
    ) -> None:
        router = self.hass.data["vacuum_voice"]
        entered, release, observed = (asyncio.Event() for _ in range(3))
        control_intervention = router.control_intervention

        def record_intervention(entity_id, state, old_state) -> None:
            control_intervention(entity_id, state, old_state)
            if (
                entity_id == self.ids["suction_level"]
                and state.attributes.get("friendly_name")
                == "Renamed during preparation"
            ):
                observed.set()

        async def held_mode(call) -> None:
            self.calls.append((call.domain, call.service, dict(call.data)))
            self.contexts.append(call.context)
            entity_id = call.data["entity_id"]
            if entity_id == self.ids["cleaning_mode"]:
                entered.set()
                await release.wait()
            self.hass.states.async_set(
                entity_id,
                call.data["option"],
                dict(self.hass.states.get(entity_id).attributes),
            )

        self.hass.services.async_register("select", "select_option", held_mode)
        with patch.object(
            router, "control_intervention", side_effect=record_intervention
        ):
            submit = asyncio.create_task(
                self.call(
                    "clean",
                    {
                        "robot_entity_id": self.ids["vacuum"],
                        "cleaning_mode": "vacuum_only",
                        "target_type": "segments",
                        "segments": [1],
                        "suction_level": "quiet",
                        "dry_run": False,
                    },
                )
            )
            try:
                await asyncio.wait_for(entered.wait(), 2)
                generation = router.engine.generation
                power = self.hass.states.get(self.ids["suction_level"])
                self.hass.states.async_set(
                    power.entity_id,
                    power.state,
                    {**power.attributes, "friendly_name": "Renamed during preparation"},
                )
                await asyncio.wait_for(observed.wait(), 2)
                self.assertEqual(router.engine.generation, generation)
                self.assertIsNotNone(router.engine.current)
            finally:
                release.set()
                response = await submit
        await self.hass.async_block_till_done()
        self.assertTrue(response["ok"], response)
        self.assertEqual(
            [call[2].get("option") for call in self.calls], ["sweeping", "quiet", None]
        )
        self.assertEqual(self.calls[-1][1], "vacuum_clean_segment")

    async def test_cleangenius_unavailable_remains_fail_closed(self) -> None:
        from homeassistant.helpers import entity_registry as er

        registry = er.async_get(self.hass)
        owner = registry.async_get(self.ids["vacuum"])
        entry = self.hass.config_entries.async_get_entry(owner.config_entry_id)
        control = registry.async_get_or_create(
            "select",
            "dreame_vacuum",
            "fixture_cleangenius",
            config_entry=entry,
            device_id=owner.device_id,
            suggested_object_id="fixture_cleangenius",
            translation_key="cleangenius",
        )
        self.hass.states.async_set(control.entity_id, "off")
        await self.hass.async_block_till_done()
        router, _attrs = await self._start_busy_queue()
        self.hass.states.async_set(control.entity_id, "unavailable")
        await self.hass.async_block_till_done()
        self.assertEqual(router.engine.status, "halted")
        self.assertEqual(len(self.calls), 2)

    async def test_stale_zone_map_rejects_without_mutation(self) -> None:
        response = await self.call(
            "clean",
            {
                "robot_entity_id": self.ids["vacuum"],
                "cleaning_mode": "vacuum_only",
                "target_type": "zone",
                "zone": [[0, 0, 100, 100]],
                "expected_map_id": "old",
                "dry_run": False,
            },
        )
        self.assertFalse(response["ok"])
        self.assertEqual(self.calls, [])

    async def test_rejected_backend_service_is_reported(self) -> None:
        from homeassistant.exceptions import HomeAssistantError

        async def rejected(_call) -> None:
            msg = "fixture rejection"
            raise HomeAssistantError(msg)

        self.hass.services.async_register(
            "dreame_vacuum", "vacuum_clean_segment", rejected
        )
        response = await self.call("execute", {"text": "Борис убери кухню"})
        self.assertFalse(response["ok"])
        self.assertEqual(response["code"], "service_failed")

    async def test_restricted_user_cannot_start_or_change_mode(self) -> None:
        from homeassistant.core import Context

        self.hass.auth = SimpleNamespace(
            async_get_user=AsyncMock(
                return_value=SimpleNamespace(
                    is_active=True,
                    permissions=SimpleNamespace(check_entity=Mock(return_value=False)),
                )
            )
        )
        response = await self.hass.services.async_call(
            "vacuum_voice",
            "execute",
            {"text": "Борис помой кухню"},
            blocking=True,
            return_response=True,
            context=Context(user_id="restricted"),
        )
        self.assertFalse(response["ok"])
        self.assertEqual(response["code"], "unauthorized")
        self.assertEqual(self.calls, [])

    async def test_named_cancel_requires_permission_for_the_complete_queue(
        self,
    ) -> None:
        from dataclasses import replace

        from homeassistant.core import Context

        await self.call("execute", {"text": "Борис помой кухню"})
        engine = self.hass.data["vacuum_voice"].engine
        engine.tasks.append(replace(engine.current, robot_entity_id="vacuum.second"))
        self.hass.auth = SimpleNamespace(
            async_get_user=AsyncMock(
                return_value=SimpleNamespace(
                    is_active=True,
                    permissions=SimpleNamespace(
                        check_entity=Mock(
                            side_effect=lambda entity, _policy: (
                                entity != "vacuum.second"
                            )
                        )
                    ),
                )
            )
        )
        response = await self.hass.services.async_call(
            "vacuum_voice",
            "cancel",
            {"robot_entity_id": self.ids["vacuum"]},
            blocking=True,
            return_response=True,
            context=Context(user_id="limited"),
        )
        self.assertFalse(response["ok"])
        self.assertEqual(len(engine.tasks), 2)

    async def test_restricted_user_cannot_cancel_an_owned_queue(self) -> None:
        from homeassistant.core import Context

        await self.call("execute", {"text": "Борис помой кухню"})
        self.hass.auth = SimpleNamespace(
            async_get_user=AsyncMock(
                return_value=SimpleNamespace(
                    is_active=True,
                    permissions=SimpleNamespace(check_entity=Mock(return_value=False)),
                )
            )
        )
        response = await self.hass.services.async_call(
            "vacuum_voice",
            "cancel",
            {},
            blocking=True,
            return_response=True,
            context=Context(user_id="restricted"),
        )
        self.assertFalse(response["ok"])
        self.assertIsNotNone(self.hass.data["vacuum_voice"].engine.current)

    async def test_mode_permission_required_and_authorized_context_is_retained(
        self,
    ) -> None:
        from homeassistant.core import Context

        permission = Mock(
            side_effect=lambda entity, _policy: entity == self.ids["vacuum"]
        )
        self.hass.auth = SimpleNamespace(
            async_get_user=AsyncMock(
                return_value=SimpleNamespace(
                    is_active=True, permissions=SimpleNamespace(check_entity=permission)
                )
            )
        )
        context = Context(user_id="owner")
        response = await self.hass.services.async_call(
            "vacuum_voice",
            "execute",
            {"text": "Борис помой кухню"},
            blocking=True,
            return_response=True,
            context=context,
        )
        self.assertFalse(response["ok"])
        self.assertEqual(self.calls, [])
        permission.side_effect = None
        permission.return_value = True
        response = await self.hass.services.async_call(
            "vacuum_voice",
            "execute",
            {"text": "Борис помой кухню"},
            blocking=True,
            return_response=True,
            context=context,
        )
        self.assertTrue(response["ok"])
        self.assertEqual([item.user_id for item in self.contexts], ["owner", "owner"])
        self.assertTrue(all(item is context for item in self.contexts))

    async def test_deactivated_user_cannot_dispatch_the_next_step(self) -> None:
        from homeassistant.core import Context

        user = SimpleNamespace(
            is_active=True,
            permissions=SimpleNamespace(check_entity=Mock(return_value=True)),
        )
        self.hass.auth = SimpleNamespace(async_get_user=AsyncMock(return_value=user))
        self.hass.states.async_set(
            self.ids["cleaning_history"], "2026-12-01T00:00:00+00:00"
        )
        response = await self.hass.services.async_call(
            "vacuum_voice",
            "execute",
            {"text": "сначала Борис пропылесось кухню потом помой там"},
            blocking=True,
            return_response=True,
            context=Context(user_id="owner"),
        )
        self.assertTrue(response["ok"], response)
        user.is_active = False
        engine = self.hass.data["vacuum_voice"].engine
        await engine.task_event(
            self.ids["vacuum"],
            {
                "completed": False,
                "status": "SEGMENT_CLEANING",
                "cleaning_mode": "SWEEPING",
                "active_segments": [1],
            },
        )
        await engine.task_event(self.ids["vacuum"], {"completed": True})
        await engine.history_event(
            self.ids["vacuum"],
            {"new": {"timestamp": engine.started_at, "completed": True}},
        )
        self.assertEqual(len(self.calls), 2)  # First mode and start only.
        self.assertEqual(engine.status, "halted")

    async def test_webhook_denial_returns_status_without_logging_secret(self) -> None:
        from homeassistant.components import webhook

        start = await self.call("enrollment_start", {"skill_id": "skill"})
        webhook_id = start["webhook_path"].rsplit("/", 1)[1]
        body = json.dumps({"version": "1.0", "session": {"skill_id": "wrong"}}).encode()
        request = SimpleNamespace(
            method="POST",
            remote="127.0.0.1",
            content=AsyncMock(),
            content_type="application/json",
            content_length=len(body),
            read=AsyncMock(return_value=body),
        )
        with patch.object(webhook._LOGGER, "exception") as logged:
            response = await webhook.async_handle_webhook(
                self.hass, webhook_id, request
            )
            self.assertEqual(response.status, 403)
            request.content_type = "text/plain"
            response = await webhook.async_handle_webhook(
                self.hass, webhook_id, request
            )
            self.assertEqual(response.status, 400)
        logged.assert_not_called()

    async def test_enrollment_services_require_admin(self) -> None:
        from homeassistant.core import Context
        from homeassistant.exceptions import Unauthorized

        self.hass.auth = SimpleNamespace(
            async_get_user=AsyncMock(return_value=SimpleNamespace(is_admin=False))
        )
        for service in ("enrollment_start", "enrollment_status", "enrollment_stop"):
            data = {"skill_id": "skill"} if service == "enrollment_start" else {}
            with self.subTest(service=service), self.assertRaises(Unauthorized):
                await self.hass.services.async_call(
                    "vacuum_voice",
                    service,
                    data,
                    blocking=True,
                    return_response=True,
                    context=Context(user_id="nonadmin"),
                )
        self.assertIsNone(self.hass.data["vacuum_voice"].enrollment)

    async def test_enrollment_observes_without_execution_and_stop_erases(self) -> None:
        router = self.hass.data["vacuum_voice"]
        with (
            patch.object(router.backend, "catalog", side_effect=AssertionError),
            patch.object(router.engine, "submit", side_effect=AssertionError),
        ):
            start = await self.call("enrollment_start", {"skill_id": "skill"})
            self.assertRegex(
                start["webhook_path"], r"^/api/webhook/[A-Za-z0-9_-]{32,}$"
            )
            data = {
                "version": "1.0",
                "session": {"skill_id": "skill", "user": {"user_id": "owner"}},
            }
            body = json.dumps(data).encode()
            request = SimpleNamespace(
                content_type="application/json",
                content_length=len(body),
                read=AsyncMock(return_value=body),
            )
            response = await router.enrollment_webhook(
                self.hass, router.enrollment_webhook_id, request
            )
            self.assertNotIn("owner", response.text)
            status = await self.call("enrollment_status", {})
            self.assertEqual(status["user_ids"], ["owner"])
            await self.call("enrollment_stop", {})
            self.assertIsNone(router.enrollment_webhook_id)
            self.assertEqual((await self.call("enrollment_status", {}))["user_ids"], [])
        self.assertEqual(self.calls, [])

    async def test_replaced_enrollment_url_cannot_observe_new_window(self) -> None:
        router = self.hass.data["vacuum_voice"]
        with patch(
            "custom_components.vacuum_voice.secrets.token_urlsafe",
            side_effect=["a" * 43, "b" * 43],
        ) as generated:
            start = await self.call("enrollment_start", {"skill_id": "skill"})
            old_id = start["webhook_path"].rsplit("/", 1)[1]
            replacement = await self.call("enrollment_start", {"skill_id": "skill"})
        self.assertNotEqual(start["webhook_path"], replacement["webhook_path"])
        self.assertEqual(generated.call_count, 2)
        self.assertTrue(all(call.args == (32,) for call in generated.call_args_list))
        request = SimpleNamespace(read=AsyncMock())
        response = await router.enrollment_webhook(self.hass, old_id, request)
        self.assertEqual(response.status, 403)
        request.read.assert_not_called()
        self.assertEqual((await self.call("enrollment_status", {}))["user_ids"], [])

    async def test_enrollment_expiry_callback_removes_route(self) -> None:
        router = self.hass.data["vacuum_voice"]
        with patch.object(self.hass.loop, "call_later") as timer:
            await router.enrollment_service(
                SimpleNamespace(service="enrollment_start", data={"skill_id": "skill"})
            )
            seconds, expire = timer.call_args.args
        self.assertEqual(seconds, 600)
        expire()
        self.assertIsNone(router.enrollment_webhook_id)
        self.assertIsNone(router.enrollment)

    @staticmethod
    def _enrollment_request(user_id: str = "owner") -> SimpleNamespace:
        body = json.dumps(
            {
                "version": "1.0",
                "session": {"skill_id": "skill", "user": {"user_id": user_id}},
                "request": {"command": "запусти уборку"},
            }
        ).encode()
        return SimpleNamespace(
            method="POST",
            remote="127.0.0.1",
            content=AsyncMock(),
            content_type="application/json",
            content_length=len(body),
            read=AsyncMock(return_value=body),
        )

    async def test_invalid_rearm_id_preserves_current_window(self) -> None:
        import voluptuous as vol

        router = self.hass.data["vacuum_voice"]
        await self.call("enrollment_start", {"skill_id": "skill"})
        active, active_id = router.enrollment, router.enrollment_webhook_id
        for value in (None, "", "a" * 42, "a" * 42 + "/", "a" * 42 + "\n"):
            with self.subTest(value=value), self.assertRaises(vol.Invalid):
                await self.call(
                    "enrollment_start",
                    {
                        "skill_id": "skill",
                        "webhook_id": value,
                    },
                )
            self.assertIs(router.enrollment, active)
            self.assertEqual(router.enrollment_webhook_id, active_id)
        self.assertEqual(self.calls, [])

    async def test_rearm_collision_preserves_routes_and_current_window(self) -> None:
        from aiohttp import web
        from homeassistant.components import webhook
        from homeassistant.exceptions import ServiceValidationError

        router = self.hass.data["vacuum_voice"]
        await self.call("enrollment_start", {"skill_id": "skill"})
        active, active_id = router.enrollment, router.enrollment_webhook_id
        permanent_id, foreign_id = "p" * 43, "f" * 43
        router.webhook_id = permanent_id
        foreign = AsyncMock(return_value=web.Response(status=204))
        webhook.async_register(
            self.hass,
            "fixture",
            "foreign",
            foreign_id,
            foreign,
            local_only=False,
            allowed_methods=("POST",),
        )
        try:
            for occupied in (permanent_id, foreign_id, active_id):
                with (
                    self.subTest(kind=occupied[0]),
                    self.assertRaises(ServiceValidationError) as error,
                ):
                    await self.call(
                        "enrollment_start",
                        {
                            "skill_id": "skill",
                            "webhook_id": occupied,
                        },
                    )
                self.assertNotIn(occupied, str(error.exception))
                self.assertIs(router.enrollment, active)
                self.assertEqual(router.enrollment_webhook_id, active_id)
            response = await webhook.async_handle_webhook(
                self.hass, foreign_id, self._enrollment_request()
            )
            self.assertEqual(response.status, 204)
            foreign.assert_awaited_once()
        finally:
            router.webhook_id = None
            webhook.async_unregister(self.hass, foreign_id)
        self.assertEqual(self.calls, [])

    async def test_expired_url_rearm_has_fresh_window_and_ignores_stale_callbacks(
        self,
    ) -> None:
        from homeassistant.components import webhook

        router = self.hass.data["vacuum_voice"]
        release, entered = asyncio.Event(), asyncio.Event()
        with (
            patch.object(
                webhook, "async_register", wraps=webhook.async_register
            ) as register,
            patch.object(
                self.hass.loop, "call_later", wraps=self.hass.loop.call_later
            ) as timer,
            patch.object(router.backend, "catalog", side_effect=AssertionError),
            patch.object(router.engine, "submit", side_effect=AssertionError),
        ):
            start = await self.call("enrollment_start", {"skill_id": "skill"})
            old_id = router.enrollment_webhook_id
            old_window = router.enrollment
            old_handler = register.call_args.args[4]
            old_expiry = [
                call.args[1] for call in timer.call_args_list if call.args[0] == 600
            ][-1]
            await old_handler(
                self.hass, old_id, self._enrollment_request("first-owner")
            )
            late = self._enrollment_request("late-old-owner")
            late_body = await late.read()

            async def blocked_read() -> bytes:
                entered.set()
                await release.wait()
                return late_body

            late.read = blocked_read
            pending = asyncio.create_task(old_handler(self.hass, old_id, late))
            await asyncio.wait_for(entered.wait(), timeout=1)
            try:
                old_expiry()
                self.assertIsNone(router.enrollment)
                self.assertEqual(old_window.user_ids, [])
                with patch(
                    "custom_components.vacuum_voice.secrets.token_urlsafe",
                    side_effect=AssertionError,
                ):
                    rearmed = await self.call(
                        "enrollment_start",
                        {
                            "skill_id": "skill",
                            "webhook_id": old_id,
                        },
                    )
                current = router.enrollment
                new_handler = register.call_args.args[4]
                self.assertEqual(rearmed["webhook_path"], start["webhook_path"])
                self.assertEqual(rearmed["expires_in"], 600)
                self.assertIsNot(current, old_window)
                self.assertEqual(current.user_ids, [])
                old_expiry()
                self.assertIs(router.enrollment, current)
                unread = SimpleNamespace(read=AsyncMock())
                denied = await old_handler(self.hass, old_id, unread)
                self.assertEqual(denied.status, 403)
                unread.read.assert_not_called()
            finally:
                release.set()
            self.assertEqual((await asyncio.wait_for(pending, timeout=1)).status, 403)
            self.assertEqual(current.user_ids, [])
            accepted = await new_handler(
                self.hass, old_id, self._enrollment_request("new-owner")
            )
            self.assertEqual(accepted.status, 200)
            self.assertEqual(current.user_ids, ["new-owner"])
            self.assertNotIn("new-owner", accepted.text)
            expiries = [
                call.args[1] for call in timer.call_args_list if call.args[0] == 600
            ]
            self.assertEqual(len(expiries), 2)
            expiries[-1]()
            self.assertEqual(
                (router.enrollment, router.enrollment_webhook_id), (None, None)
            )
        self.assertEqual(self.calls, [])

    async def test_incomplete_dialogs_does_not_register_public_route(self) -> None:
        self.assertIsNone(self.hass.data["vacuum_voice"].dialogs)


if __name__ == "__main__":
    unittest.main()
