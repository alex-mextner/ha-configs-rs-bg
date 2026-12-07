# Copyright (C) 2026 alex-mextner
"""Read actual-style registries and Dreame metadata without fabricated rooms."""

from __future__ import annotations

import importlib
import unittest
from dataclasses import replace
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace as Item

load_modules = run_path(str(Path(__file__).with_name("test_vacuum_voice_engine.py")))[
    "load_modules"
]


class CatalogTests(unittest.TestCase):
    """Entity/device binding and map selection must stay authoritative."""

    def setUp(self) -> None:
        load_modules()
        self.module = importlib.import_module("vacuum_voice_engine_tests.catalog")
        self.entries = [
            Item(
                entity_id=f"{domain}.robot_{key}",
                domain=domain,
                platform="dreame_vacuum",
                unique_id=f"mac_{'dreame_vacuum' if domain == 'vacuum' else key}",
                translation_key=key,
                device_id="device",
                disabled_by=None,
                aliases=(),
                name=None,
                original_name=None,
                area_id=None,
            )
            for domain, key in (
                ("vacuum", "vacuum"),
                ("camera", "map"),
                ("select", "cleaning_mode"),
                ("switch", "customized_cleaning"),
                ("select", "cleangenius"),
                ("sensor", "cleaning_history"),
            )
        ]
        self.states = {
            "vacuum.robot_vacuum": Item(
                state="docked",
                attributes={
                    "friendly_name": "Борис",
                    "selected_map_id": 7,
                    "map_count": 1,
                    "maps": [{"id": 7, "name": "Floor1"}],
                },
            ),
            "camera.robot_map": Item(
                state="idle",
                attributes={
                    "saved_map_id": 7,
                    "rooms": {
                        1: {"name": "Гостиная", "x0": 0, "y0": 0, "x1": 100, "y1": 100}
                    },
                },
            ),
            "select.robot_cleaning_mode": Item(
                state="sweeping",
                attributes={"options": ["sweeping", "sweeping_and_mopping"]},
            ),
            "switch.robot_customized_cleaning": Item(state="off", attributes={}),
            "select.robot_cleangenius": Item(state="off", attributes={}),
            "sensor.robot_cleaning_history": Item(state="2026-12-01", attributes={}),
        }
        self.devices = {
            "device": Item(name_by_user="Боря", name="Dreame", area_id="room")
        }
        self.areas = {"room": Item(name="Гостиная", aliases={"Зал"}, floor_id="floor")}
        self.floors = {"floor": Item(name="Первый этаж", aliases={"Нижний этаж"})}

    def catalog(self, config: dict | None = None) -> tuple:
        return self.module.build_catalog(
            self.entries,
            self.states.get,
            self.devices,
            self.areas,
            self.floors,
            config=config or {},
        )

    def test_registry_names_floor_aliases_and_real_room_ids(self) -> None:
        robot = self.catalog()[0]
        self.assertEqual(robot.name, "Боря")
        self.assertIn("Борис", robot.aliases)
        self.assertEqual(robot.floor, "Первый этаж")
        self.assertIn("Зал", robot.rooms[0].aliases)
        self.assertEqual(robot.rooms[0].id, 1)
        self.assertTrue(robot.ready)

    def test_bound_floor_preserves_configured_legacy_name_as_alias(self) -> None:
        config = {"vacuum.robot_vacuum": {"floor": "Основной этаж"}}
        robot = self.catalog(config)[0]
        self.assertEqual(robot.floor, "Первый этаж")
        self.assertIn("Основной этаж", robot.floor_aliases)

    def test_map_room_aliases_override_legacy_numeric_key_spellings(self) -> None:
        for legacy_key, map_key in (("1", 1), (1, "1")):
            with self.subTest(legacy_key=legacy_key, map_key=map_key):
                config = {
                    "vacuum.robot_vacuum": {
                        "room_aliases": {legacy_key: ["Старое имя"]},
                        "maps": {"7": {"room_aliases": {map_key: ["Новое имя"]}}},
                    }
                }
                aliases = self.catalog(config)[0].rooms[0].aliases
                self.assertIn("Новое имя", aliases)
                self.assertNotIn("Старое имя", aliases)

    def test_dock_buttons_use_the_installed_native_global_keys(self) -> None:
        for key in ("self_clean", "manual_drying"):
            entry = Item(**vars(self.entries[0]))
            entry.entity_id = f"button.robot_{key}"
            entry.domain = "button"
            entry.unique_id = f"mac_{key}"
            entry.translation_key = key
            self.entries.append(entry)
            self.states[entry.entity_id] = Item(state="unknown", attributes={})
            segment = Item(**vars(entry))
            segment.entity_id = f"button.robot_room_1_{key}"
            segment.unique_id = f"mac_room_1_{key}"
            self.entries.append(segment)
            self.states[segment.entity_id] = self.states[entry.entity_id]
        buttons = {
            item["key"]: item
            for item in self.catalog()[0].controls
            if item["kind"] == "button" and item["group"] == "dock"
        }
        self.assertEqual(set(buttons), {"self_clean", "manual_drying"})
        for key, item in buttons.items():
            self.assertEqual(item["entity_id"], f"button.robot_{key}")
            self.assertTrue(item["available"])

    def test_numeric_floor_level_supplies_russian_ordinal_alias(self) -> None:
        self.floors["floor"] = Item(name="1", level=1, aliases=set())
        robot = self.catalog()[0]
        self.assertIn("Первый этаж", robot.floor_aliases)

    def test_unavailable_or_wrong_map_is_not_ready(self) -> None:
        self.states["camera.robot_map"].attributes["saved_map_id"] = 8
        self.assertFalse(self.catalog()[0].ready)
        self.assertEqual(self.catalog()[0].rooms, ())
        self.states["camera.robot_map"].state = "unavailable"
        self.assertIsNone(self.catalog()[0].map_id)

    def _busy_control_fixture(self, mode: str = "vacuum_only") -> tuple:
        core = importlib.import_module("vacuum_voice_engine_tests.core")
        robot = self.catalog()[0]
        task = core.CleanTask(
            robot.entity_id, mode, "segments", segments=(1,), map_id=robot.map_id
        )
        vacuum = Item(
            state="cleaning",
            attributes={
                "started": True,
                "customized_cleaning": False,
                "cleaning_mode": "Sweeping"
                if mode == "vacuum_only"
                else "Sweeping and mopping",
            },
        )
        return vacuum, task, robot

    def test_busy_customized_requires_positive_raw_proof_and_owned_map(self) -> None:
        vacuum, task, robot = self._busy_control_fixture()
        check = self.module.busy_control_is_expected
        self.assertTrue(
            check("customized_cleaning", vacuum, task, robot, confirmed=True)
        )
        self.assertFalse(
            check("customized_cleaning", vacuum, task, robot, confirmed=False)
        )
        self.assertFalse(check("cleangenius", vacuum, task, robot, confirmed=True))
        for changed in (
            replace(robot, entity_id="vacuum.other"),
            replace(robot, map_id="different-map"),
            replace(robot, map_id=None),
        ):
            with self.subTest(robot=changed):
                self.assertFalse(
                    check("customized_cleaning", vacuum, task, changed, confirmed=True)
                )
        self.assertFalse(
            check("customized_cleaning", vacuum, task, None, confirmed=True)
        )

    def test_busy_raw_missing_unknown_or_changed_values_are_not_expected(self) -> None:
        vacuum, task, robot = self._busy_control_fixture()
        check = self.module.busy_control_is_expected
        for key, value in (
            ("started", False),
            ("started", 1),
            ("customized_cleaning", True),
            ("customized_cleaning", 0),
            ("cleaning_mode", "Mopping"),
            ("cleaning_mode", "Unknown"),
        ):
            attrs = {**vacuum.attributes, key: value}
            with self.subTest(key=key, value=value):
                self.assertFalse(
                    check(
                        "customized_cleaning",
                        Item(state="cleaning", attributes=attrs),
                        task,
                        robot,
                        confirmed=True,
                    )
                )
        for key in vacuum.attributes:
            attrs = {
                name: value for name, value in vacuum.attributes.items() if name != key
            }
            with self.subTest(missing=key):
                self.assertFalse(
                    check(
                        "customized_cleaning",
                        Item(state="cleaning", attributes=attrs),
                        task,
                        robot,
                        confirmed=True,
                    )
                )
        for state in ("unknown", "unavailable", "error", "paused"):
            with self.subTest(state=state):
                self.assertFalse(
                    check(
                        "customized_cleaning",
                        Item(state=state, attributes=vacuum.attributes),
                        task,
                        robot,
                        confirmed=True,
                    )
                )

    def test_unavailable_wet_mode_requires_the_exact_return_to_wash_phase(self) -> None:
        vacuum, task, robot = self._busy_control_fixture("vacuum_and_mop")
        check = self.module.busy_control_is_expected
        self.assertFalse(check("cleaning_mode", vacuum, task, robot, confirmed=True))
        vacuum.attributes["returning_to_wash"] = True
        self.assertTrue(check("cleaning_mode", vacuum, task, robot, confirmed=True))
        for value in (False, None, 1):
            vacuum.attributes["returning_to_wash"] = value
            self.assertFalse(
                check("cleaning_mode", vacuum, task, robot, confirmed=True)
            )
        vacuum.attributes["returning_to_wash"] = True
        vacuum.attributes["cleaning_mode"] = "Mopping"
        self.assertFalse(check("cleaning_mode", vacuum, task, robot, confirmed=True))
        dry_vacuum, dry_task, dry_robot = self._busy_control_fixture()
        dry_vacuum.attributes["returning_to_wash"] = True
        self.assertFalse(
            check("cleaning_mode", dry_vacuum, dry_task, dry_robot, confirmed=True)
        )

    def test_unavailable_controls_still_fail_strict_preflight(self) -> None:
        for entity_id in (
            "switch.robot_customized_cleaning",
            "select.robot_cleangenius",
            "select.robot_cleaning_mode",
        ):
            with self.subTest(entity_id=entity_id):
                old = self.states[entity_id].state
                self.states[entity_id].state = "unavailable"
                self.assertFalse(self.catalog()[0].ready)
                self.states[entity_id].state = old

        self.states["vacuum.robot_vacuum"].state = "cleaning"
        self.states["switch.robot_customized_cleaning"].state = "unavailable"
        self.states["select.robot_cleaning_mode"].state = "unavailable"
        busy = self.catalog()[0]
        self.assertFalse(busy.ready)
        self.assertEqual(busy.reason, "Пылесос уже занят или приостановлен.")

    def test_mode_overrides_block_before_any_command(self) -> None:
        for entity_id in (
            "switch.robot_customized_cleaning",
            "select.robot_cleangenius",
        ):
            with self.subTest(entity_id=entity_id):
                self.states[entity_id].state = "on"
                self.assertFalse(self.catalog()[0].ready)
                self.states[entity_id].state = "off"

    def test_removed_mop_pads_keep_dry_mode_and_map_ready(self) -> None:
        self.states["select.robot_cleaning_mode"].attributes["options"] = ["sweeping"]
        robot = self.catalog()[0]
        self.assertTrue(robot.ready)
        self.assertEqual(robot.modes, ("vacuum_only",))
        self.assertEqual(robot.rooms[0].id, 1)
        self.assertIsNotNone(robot.map_id)
        self.states["select.robot_cleaning_mode"].attributes["options"] = ["mopping"]
        self.assertFalse(self.catalog()[0].ready)
        self.assertEqual(self.catalog()[0].modes, ())

    def test_configured_saved_map_does_not_transfer_aliases_to_another_map(
        self,
    ) -> None:
        saved = Item(**vars(self.entries[1]))
        saved.entity_id = "camera.robot_saved_map"
        saved.translation_key = "saved_map"
        self.entries.append(saved)
        self.states[saved.entity_id] = self.states["camera.robot_map"]
        config = {
            "vacuum.robot_vacuum": {
                "map_entity_id": saved.entity_id,
                "saved_map_id": "7",
                "room_aliases": {"1": ["Living room"]},
            }
        }
        self.assertIn("Living room", self.catalog(config)[0].rooms[0].aliases)
        self.states["vacuum.robot_vacuum"].attributes["selected_map_id"] = 8
        robot = self.catalog(config)[0]
        self.assertFalse(robot.ready)
        self.assertEqual(robot.rooms, ())
        # Dreame reuses the camera entity for a saved-map slot after a remap.
        self.states[saved.entity_id].attributes["saved_map_id"] = 8
        replaced = self.catalog(config)[0]
        self.assertFalse(replaced.ready)
        self.assertEqual(replaced.rooms, ())

    def test_global_mode_ignores_segment_controls_but_refuses_duplicate_global(
        self,
    ) -> None:
        global_mode = self.entries[2]
        for segment_id in (1, 2, 3, 5):
            room_mode = Item(**vars(global_mode))
            room_mode.entity_id = f"select.robot_room_{segment_id}_cleaning_mode"
            room_mode.unique_id = f"mac_room_{segment_id}_cleaning_mode"
            self.entries.append(room_mode)
            self.states[room_mode.entity_id] = Item(state="unavailable", attributes={})
        for _ in range(2):
            robot = self.catalog()[0]
            self.assertEqual(robot.mode_entity_id, global_mode.entity_id)
            self.assertTrue(robot.ready)
            self.entries.reverse()
        duplicate = Item(**vars(global_mode))
        duplicate.entity_id = "select.duplicate_global_mode"
        self.entries.append(duplicate)
        self.states[duplicate.entity_id] = self.states[global_mode.entity_id]
        robot = self.catalog()[0]
        self.assertIsNone(robot.mode_entity_id)
        self.assertFalse(robot.ready)

    def test_segment_mode_cannot_replace_missing_global(self) -> None:
        mode = self.entries[2]
        mode.unique_id = "mac_room_1_cleaning_mode"
        self.assertIsNone(self.catalog()[0].mode_entity_id)
        self.assertFalse(self.catalog()[0].ready)

    def test_unavailable_robot_or_modes_report_readiness_reason(self) -> None:
        core = importlib.import_module("vacuum_voice_engine_tests.core")
        for vacuum_state, mode_state, requested in (
            ("unavailable", "unavailable", "vacuum_only"),
            ("docked", "unavailable", "vacuum_only"),
            ("unavailable", "sweeping", "vacuum_and_mop"),
        ):
            self.states["vacuum.robot_vacuum"].state = vacuum_state
            mode = self.states["select.robot_cleaning_mode"]
            mode.state = mode_state
            mode.attributes["options"] = ["sweeping"]
            robot = self.catalog()[0]
            with (
                self.subTest(state=vacuum_state, mode=mode_state, requested=requested),
                self.assertRaises(core.PlanError) as caught,
            ):
                core.structured_task((robot,), robot.entity_id, requested, "all")
            self.assertEqual(caught.exception.code, "not_ready")
            self.assertEqual(caught.exception.message, robot.reason)

    def test_named_zones_are_pinned_to_configured_map(self) -> None:
        config = {
            "vacuum.robot_vacuum": {
                "zones": {
                    "table": {
                        "name": "Под столом",
                        "map_id": "8",
                        "zone": [[0, 0, 10, 10]],
                    }
                }
            }
        }
        self.assertEqual(self.catalog(config)[0].zones, ())
        config["vacuum.robot_vacuum"]["zones"]["table"]["map_id"] = "7"
        self.assertEqual(self.catalog(config)[0].zones[0].name, "Под столом")

    def test_explicit_area_binding_uses_live_ha_name_and_map_floor(self) -> None:
        self.states["camera.robot_map"].attributes["rooms"][1]["name"] = "Living room"
        config = {
            "vacuum.robot_vacuum": {
                "maps": {"7": {"floor_id": "floor", "room_areas": {"1": "room"}}}
            }
        }
        room = self.catalog(config)[0].rooms[0]
        self.assertEqual(
            (room.name, room.source_name, room.area_id, room.floor_id),
            ("Гостиная", "Living room", "room", "floor"),
        )
        self.assertIn("Living room", room.aliases)
        self.assertIn("Зал", room.aliases)
        self.areas["room"].name = "Общая комната"
        self.assertEqual(self.catalog(config)[0].rooms[0].name, "Общая комната")
        self.areas["room"].floor_id = "elsewhere"
        invalid = self.catalog(config)[0].rooms[0]
        self.assertEqual(invalid.binding_status, "invalid")
        self.assertIsNone(invalid.area_id)
        self.assertEqual(invalid.name, "Living room")

    def test_alias_auto_binding_requires_one_match_on_the_same_floor(self) -> None:
        self.states["camera.robot_map"].attributes["rooms"][1]["name"] = "Living room"
        config = {"vacuum.robot_vacuum": {"room_aliases": {"1": ["Зал"]}}}
        self.assertEqual(self.catalog(config)[0].rooms[0].area_id, "room")
        self.areas["upper"] = Item(name="Зал", aliases=set(), floor_id="other-floor")
        self.assertEqual(self.catalog(config)[0].rooms[0].area_id, "room")
        self.areas["duplicate"] = Item(name="Зал", aliases=set(), floor_id="floor")
        room = self.catalog(config)[0].rooms[0]
        self.assertEqual(room.binding_status, "ambiguous")
        self.assertIsNone(room.area_id)

    def test_another_map_cannot_inherit_device_floor_or_area_aliases(self) -> None:
        attrs = self.states["vacuum.robot_vacuum"].attributes
        attrs.update(
            selected_map_id=8,
            map_count=2,
            maps=[{"id": 7, "name": "Floor1"}, {"id": 8, "name": "Floor2"}],
        )
        self.states["camera.robot_map"].attributes["saved_map_id"] = 8
        config = {
            "vacuum.robot_vacuum": {
                "maps": {"7": {"floor_id": "floor"}},
                "floor": "Первый этаж",
                "floor_aliases": ["Внизу"],
                "room_aliases": {"1": ["Нижний зал"]},
            }
        }
        robot = self.catalog(config)[0]
        self.assertEqual(robot.source_map_id, "8")
        self.assertIsNone(robot.floor_id)
        self.assertEqual(robot.floor, "")
        self.assertIsNone(robot.rooms[0].area_id)
        self.assertEqual(robot.rooms[0].binding_status, "unbound")
        self.assertNotIn("Зал", robot.rooms[0].aliases)
        self.assertNotIn("Нижний зал", robot.rooms[0].aliases)
        self.assertNotIn("Внизу", robot.floor_aliases)
        self.floors["upper"] = Item(name="Второй этаж", aliases=set())
        self.areas["upper_room"] = Item(
            name="Гостиная", aliases={"Верхний зал"}, floor_id="upper"
        )
        config["vacuum.robot_vacuum"]["maps"]["8"] = {"floor_id": "upper"}
        bound = self.catalog(config)[0]
        self.assertEqual(bound.floor_id, "upper")
        self.assertEqual(bound.rooms[0].area_id, "upper_room")
        self.assertIn("Верхний зал", bound.rooms[0].aliases)
        self.assertNotIn("Зал", bound.rooms[0].aliases)

    def test_device_floor_needs_single_map_evidence(self) -> None:
        attrs = self.states["vacuum.robot_vacuum"].attributes
        attrs.pop("maps")
        self.assertIsNone(self.catalog()[0].floor_id)
        self.assertIsNone(self.catalog()[0].rooms[0].area_id)

    def test_native_suction_options_do_not_confuse_quiet_with_fan_silent(self) -> None:
        entry = Item(**vars(self.entries[2]))
        entry.entity_id = "select.robot_suction_level"
        entry.unique_id = "mac_suction_level"
        entry.translation_key = "suction_level"
        self.entries.append(entry)
        self.states[entry.entity_id] = Item(
            state="quiet",
            attributes={"options": ["quiet", "standard", "strong", "turbo"]},
        )
        self.states["vacuum.robot_vacuum"].attributes["fan_speed_list"] = [
            "silent",
            "standard",
            "strong",
            "turbo",
        ]
        robot = self.catalog()[0]
        self.assertEqual(robot.suction_levels[0], "quiet")
        self.assertEqual(robot.fan_speeds[0], "silent")
        self.assertEqual(robot.suction_entity_id, entry.entity_id)
        self.assertEqual(robot.suction_level, "quiet")
        self.states[entry.entity_id].state = "unavailable"
        self.assertEqual(self.catalog()[0].suction_levels, ())

    def test_actual_mask_revision_is_required_when_backend_supplies_identities(
        self,
    ) -> None:
        arguments = (
            self.entries,
            self.states.get,
            self.devices,
            self.areas,
            self.floors,
        )
        missing = self.module.build_catalog(*arguments, config={}, map_identities={})[0]
        self.assertFalse(missing.ready)
        identity = {
            "source_map_id": "7",
            "revision": "one",
            "map_index": 1,
            "mask": {"width": 3, "height": 2, "grid_size": 50, "sha256": "a" * 64},
        }
        first = self.module.build_catalog(
            *arguments, config={}, map_identities={"vacuum.robot_vacuum": identity}
        )[0]
        self.assertTrue(first.ready)
        self.assertEqual(
            first.map_data_url,
            "/api/camera_map_data_proxy/camera.robot_map?saved=true&index=1",
        )
        identity["revision"] = "two"
        changed = self.module.build_catalog(
            *arguments, config={}, map_identities={"vacuum.robot_vacuum": identity}
        )[0]
        self.assertNotEqual(first.map_id, changed.map_id)


if __name__ == "__main__":
    unittest.main()
