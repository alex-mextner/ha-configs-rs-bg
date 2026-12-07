# Copyright (C) 2026 alex-mextner
"""Bounded behavioral checks for the Russian vacuum planner."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]


def load_core() -> Any:
    """Load the dependency-free planner without importing Home Assistant."""
    path = ROOT / "custom_components/vacuum_voice/core.py"
    if not path.exists():
        message = "The vacuum planner has not been implemented"
        raise AssertionError(message)
    spec = importlib.util.spec_from_file_location("vacuum_voice_core_test", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class PlannerTests(unittest.TestCase):
    """Exercise compositional commands and refusal boundaries."""

    def setUp(self) -> None:
        self.core = load_core()
        c = self.core
        self.robots = (
            c.Robot(
                entity_id="vacuum.robot_downstairs",
                name="Борис",
                aliases=("Боря",),
                floor="Первый этаж",
                rooms=(c.Room(1, "Гостиная", ("Зал",)), c.Room(2, "Кухня")),
                zones=(c.Zone("table", "Под столом", ((0, 0, 100, 200),)),),
                map_id="downstairs",
            ),
            c.Robot(
                entity_id="vacuum.robot_upstairs",
                name="Федор",
                aliases=("Федя",),
                floor="Второй этаж",
                rooms=(c.Room(10, "Спальня"), c.Room(11, "Кабинет")),
                map_id="upstairs",
            ),
        )

    def test_activation_selector_resolves_a_stable_robot_identity(self) -> None:
        for selector in ("Бориса", "Борю", "пылесос на первом этаже"):
            with self.subTest(selector=selector):
                robot = self.core.activation_robot(selector, self.robots)
                self.assertEqual(robot.entity_id, "vacuum.robot_downstairs")
        for selector in ("пылесос", "несуществующий", "Борис на втором этаже"):
            with (
                self.subTest(selector=selector),
                self.assertRaises(self.core.PlanError),
            ):
                self.core.activation_robot(selector, self.robots)

    def test_cancellation_target_preserves_explicit_and_global_scope(self) -> None:
        for command in ("Бориса отмени очередь", "отмени очередь Бориса"):
            with self.subTest(command=command):
                self.assertEqual(
                    self.core.cancellation_target(command, self.robots),
                    (True, "vacuum.robot_downstairs"),
                )
        self.assertEqual(
            self.core.cancellation_target("отмени очередь", self.robots), (True, None)
        )
        self.assertEqual(
            self.core.cancellation_target("Борис убери кухню", self.robots),
            (False, None),
        )
        for command in ("пылесос отмени очередь", "Незнакомый отмени очередь"):
            with self.subTest(command=command), self.assertRaises(self.core.PlanError):
                self.core.cancellation_target(command, self.robots)

    def test_inflected_robot_and_room_names_resolve(self) -> None:
        task = self.core.plan_text(
            "Алиса, запусти Бориса на сухую уборку в гостиной", self.robots
        )[0]
        self.assertEqual(task.robot_entity_id, "vacuum.robot_downstairs")
        self.assertEqual(task.cleaning_mode, "vacuum_only")
        self.assertEqual(task.segments, (1,))
        self.assertEqual(task.map_id, "downstairs")

    def test_request_send_and_do_actions_keep_catalog_selection(self) -> None:
        for phrase, mode in (
            ("Алиса, попроси Бориса сделать сухую уборку в гостиной", "vacuum_only"),
            ("Борис, сделай влажную уборку на кухне", "vacuum_and_mop"),
            ("Отправь Борю на сухую уборку в гостиной", "vacuum_only"),
            (
                "Отправить пылесос на первом этаже на влажную уборку в гостиной",
                "vacuum_and_mop",
            ),
            ("Отправь робота на первом этаже убираться в гостиной", "vacuum_only"),
            ("Сделать сухую уборку в гостиной", "vacuum_only"),
            ("Запусти пылесос на первом этаже в гостиной", "vacuum_only"),
        ):
            with self.subTest(phrase=phrase):
                task = self.core.plan_text(phrase, self.robots)[0]
                self.assertEqual(task.robot_entity_id, "vacuum.robot_downstairs")
                self.assertEqual(task.cleaning_mode, mode)
                self.assertEqual(task.segments, (2,) if "кухне" in phrase else (1,))

    def test_incomplete_request_and_send_are_not_whole_home_cleaning(self) -> None:
        for phrase in (
            "Попроси Бориса",
            "Сделай Бориса",
            "Отправь Бориса",
            "Отправь пылесос на первом этаже",
        ):
            with self.subTest(phrase=phrase), self.assertRaises(self.core.PlanError):
                self.core.plan_text(phrase, self.robots)

    def test_new_action_words_preserve_unknown_and_mode_scope_refusals(self) -> None:
        for phrase in (
            "Отправь Бориса на сухую уборку в гараж",
            "Попроси неизвестного робота сделать сухую уборку в гостиной",
            "Борис сделай сухую уборку на кухне и влажную уборку в гостиной",
            "Борис отправь на кухню и помой гостиную",
            "Не отправляй Бориса в гостиную",  # noqa: RUF001 - Russian negation.
            "Попроси Бориса не делать сухую уборку в гостиной",
        ):
            with self.subTest(phrase=phrase), self.assertRaises(self.core.PlanError):
                self.core.plan_text(phrase, self.robots)

    def test_aliases_are_catalog_data(self) -> None:
        task = self.core.plan_text("Борю включи в зале", self.robots)[0]
        self.assertEqual(task.segments, (1,))
        self.assertEqual(task.cleaning_mode, "vacuum_only")

    def test_wet_always_means_vacuum_and_mop(self) -> None:
        for phrase in (
            "запусти влажную уборку на кухне",
            "пропылесось и помой кухню",
            "Борис пропылесось с мытьем кухню",  # noqa: RUF001 - Russian preposition.
            "Борис помой пол на кухне",
            "Борис сухая и влажная уборка на кухне",
            "Борис пылесос плюс влажная уборка на кухне",
        ):
            with self.subTest(phrase=phrase):
                task = self.core.plan_text(phrase, self.robots)[0]
                self.assertEqual(task.cleaning_mode, "vacuum_and_mop")
                self.assertEqual(task.segments, (2,))

    def test_room_specific_modes_do_not_merge_into_wet_everywhere(self) -> None:
        for phrase in (
            "Борис сухая уборка на кухне и влажная уборка в гостиной",
            "Борис помой кухню и пропылесось гостиную",
            "Борис пропылесось кухню и помой гостиную",
            "Борис запусти пылесос на кухне и влажную уборку в гостиной",
            "Борис убери кухню и помой гостиную",
            "Борис помой кухню и убери гостиную",
            "Борис помой кухню и гостиную убери",
            "Борис кухню помой и убери гостиную",
            "Борис помой кухню и пылесос в гостиной",
            "Борис кухню убери, гостиную помой",
            "Борис запусти влажную уборку на кухне и пылесос в гостиной",
            "Борис запусти пылесос на кухне и в гостиной влажную уборку",
            "Борис влажную уборку на кухне, в гостиной пылесос",
            "Борис кухню пропылесось и помой гостиную",
            "Борис запусти уборку на кухне и в гостиной влажную уборку",
            "Борис влажную уборку на кухне и гостиную убери",
            "Борис на кухне сухая и влажная уборка в гостиной",
            "Борис пылесос на кухне плюс влажная уборка в гостиной",
            "Борис запусти кухню и помой гостиную",
            "Борис запусти на кухне и помой гостиную",
            "Алиса, запусти Бориса на кухне и помой гостиную",
            "Борис включи кухню и влажную уборку в гостиной",
            "Борис включи кухню и включи влажную уборку в гостиной",
            "Борис кухню помой и уборку в гостиной",
            "Борис на кухне помой и уборка в гостиной",
            "Борис на кухне помой плюс уборка в гостиной",
            "Борис на кухне влажная уборка и уборка в гостиной",
            "Борис на кухне влажная уборка и пылесос в гостиной",
            "Борис на кухне влажная уборка и убери гостиную",
            "Борис убери на кухне и в гостиной влажную уборку",
            "Борис включи кухню и в гостиной влажную уборку",
            "Борис запусти на кухне и в гостиной влажную уборку",
            "Борис пылесос на кухне, в гостиной с мытьем",  # noqa: RUF001 - Russian preposition.
            "Борис уборка на кухне, в гостиной с мытьем",  # noqa: RUF001 - Russian preposition.
            "Борис пылесос кухню, в гостиной с мытьем",  # noqa: RUF001 - Russian preposition.
            "Борис пылесос кухню и гостиную с мытьем",  # noqa: RUF001 - Russian preposition.
        ):
            with (
                self.subTest(phrase=phrase),
                self.assertRaises(self.core.PlanError) as caught,
            ):
                self.core.plan_text(phrase, self.robots)
            self.assertEqual(caught.exception.code, "conflicting_mode")

    def test_ambiguous_multi_room_predicates_require_explicit_sequence(self) -> None:
        # One shared mode belongs outside the list; do not infer per-room scope.
        for phrase in (
            "Борис на кухне пропылесось и помой, и в гостиной",
            "Борис на кухне сухая и влажная уборка, и в гостиной",
            "Борис помой кухню и помой гостиную",
            "Борис включи влажную уборку на кухне и влажную уборку в гостиной",
            "Борис пропылесось кухню и пропылесось гостиную",
            "Борис включи в кухне и гостиной влажную уборку",
            "Борис на кухне и в гостиной влажную уборку",
            "Борис в кухне и гостиной включи влажную уборку",
            "Борис кухню и гостиную помой",
            "Борис убери кухню и гостиную в режиме влажной уборки",
            "Борис убери кухню и гостиную на влажную уборку",
            "Борис кухню и гостиную влажной уборкой",
            "Пылесос Борис, кухню и гостиную с мытьем",  # noqa: RUF001 - Russian preposition.
            "Пылесос на первом этаже, кухню и гостиную с мытьем",  # noqa: RUF001 - Russian preposition.
        ):
            with (
                self.subTest(phrase=phrase),
                self.assertRaises(self.core.PlanError) as caught,
            ):
                self.core.plan_text(phrase, self.robots)
            self.assertEqual(caught.exception.code, "conflicting_mode")

    def test_repeated_targets_cannot_scope_shared_wet_mode(self) -> None:
        for phrase in (
            "Борис убери кухню и гостиную, на кухне с мытьем",  # noqa: RUF001 - Russian preposition.
            "Борис убери кухню и гостиную, в зале с мытьем",  # noqa: RUF001 - Russian preposition.
        ):
            with self.subTest(phrase=phrase), self.assertRaises(self.core.PlanError):
                self.core.plan_text(phrase, self.robots)

    def test_robot_names_cannot_hide_room_specific_actions(self) -> None:
        for robot in (
            replace(self.robots[0], name="Пылесос", aliases=("Борис",)),
            replace(self.robots[0], aliases=("Пылесос",)),
        ):
            robots = (robot, self.robots[1])
            for phrase in (
                "Влажную уборку на кухне и пылесос в гостиной включи",
                "Влажную уборку на кухне, в гостиной пылесос",
                "Влажную уборку на кухне и в гостиной пылесос включи",
                "Пылесос на кухне и в гостиной влажная уборка",
                "Пылесос на кухне, в гостиной влажной уборкой",
                "Пылесос на кухне и в гостиной с мытьем",  # noqa: RUF001 - Russian preposition.
                "Пылесос, кухню и гостиную с мытьем",  # noqa: RUF001 - Russian preposition.
                "Пылесос кухню и в гостиной с мытьем",  # noqa: RUF001 - Russian preposition.
            ):
                with (
                    self.subTest(robot=robot, phrase=phrase),
                    self.assertRaises(self.core.PlanError) as caught,
                ):
                    self.core.plan_text(phrase, robots)
                self.assertEqual(caught.exception.code, "conflicting_mode")
            for phrase in (
                "Пылесос, помой кухню и гостиную",
                "Пылесос, убери кухню и гостиную влажной уборкой",
                "Пылесос, уберись на кухне и в гостиной влажной уборкой",
                "Пылесос, включи кухню и гостиную с мытьем",  # noqa: RUF001 - Russian preposition.
            ):
                with self.subTest(robot=robot, phrase=phrase):
                    task = self.core.plan_text(phrase, robots)[0]
                    self.assertEqual(task.cleaning_mode, "vacuum_and_mop")
                    self.assertEqual(task.segments, (1, 2))

    def test_registered_robot_names_preserve_internal_prepositions(self) -> None:
        for name in ("Пылесос на первом этаже", "Пылесос для дома"):
            for robot in (
                replace(self.robots[0], name=name),
                replace(self.robots[0], aliases=(name,)),
            ):
                with self.subTest(name=name, robot=robot):
                    task = self.core.plan_text(
                        f"{name}, убери кухню и гостиную с мытьем",  # noqa: RUF001 - Russian preposition.
                        (robot, self.robots[1]),
                    )[0]
                    self.assertEqual(task.cleaning_mode, "vacuum_and_mop")
                    self.assertEqual(task.segments, (1, 2))

    def test_locative_zone_names_need_an_explicit_shared_action(self) -> None:
        for first, second in (
            ("Под столом", "Под диваном"),
            ("На балконе", "В углу"),  # noqa: RUF001 - Russian prepositions.
            ("По периметру", "Под диваном"),
            ("При входе", "Под диваном"),
            ("Поперек коридора", "Под диваном"),
        ):
            robot = replace(
                self.robots[0],
                zones=(
                    self.core.Zone("first", first, ((0, 0, 100, 100),)),
                    self.core.Zone("second", second, ((200, 0, 300, 100),)),
                ),
            )
            with self.subTest(first=first):
                with self.assertRaises(self.core.PlanError) as caught:
                    self.core.plan_text(
                        f"Пылесос {first} и {second} с мытьем",  # noqa: RUF001 - Russian preposition.
                        (robot,),
                    )
                self.assertEqual(caught.exception.code, "conflicting_mode")
            task = self.core.plan_text(
                f"Пылесос, убери {first} и {second} с мытьем",  # noqa: RUF001 - Russian preposition.
                (robot,),
            )[0]
            self.assertEqual(task.cleaning_mode, "vacuum_and_mop")
            self.assertEqual(task.target_type, "zone")
            self.assertEqual(len(task.zone), 2)

    def test_robot_labels_cannot_add_overlapping_targets(self) -> None:
        for robot in (
            replace(self.robots[0], name="Пылесос кухни"),
            replace(self.robots[0], aliases=("Пылесос кухни", "Боря")),
        ):
            with self.subTest(robot=robot):
                with self.assertRaises(self.core.PlanError) as caught:
                    self.core.plan_text("Запусти Пылесос кухни в гостиной", (robot,))
                self.assertEqual(caught.exception.code, "ambiguous_name")
                task = self.core.plan_text("Боря убери в гостиной", (robot,))[0]
                self.assertEqual(task.segments, (1,))
        robot = replace(self.robots[0], name="Пылесос под столом")
        with self.assertRaises(self.core.PlanError) as caught:
            self.core.plan_text("Запусти Пылесос под столом", (robot,))
        self.assertEqual(caught.exception.code, "ambiguous_name")

    def test_target_labels_cannot_supply_a_cleaning_mode(self) -> None:
        robot = replace(
            self.robots[0], rooms=(self.core.Room(1, "Мокрая зона", ("Санузел",)),)
        )
        with self.assertRaises(self.core.PlanError) as caught:
            self.core.plan_text("Борис убери мокрую зону", (robot,))
        self.assertEqual(caught.exception.code, "ambiguous_name")
        task = self.core.plan_text("Борис убери санузел", (robot,))[0]
        self.assertEqual(task.cleaning_mode, "vacuum_only")
        self.assertEqual(task.segments, (1,))

    def test_global_wet_mode_applies_to_multiple_rooms(self) -> None:
        for phrase in (
            "Борис пропылесось и помой кухню и гостиную",
            "Борис пылесос плюс влажная уборка на кухне и в гостиной",
            "Борис помой кухню и гостиную",
            "пылесос помой кухню и гостиную",
            "Пылесос Борис, помой кухню и гостиную",
            "Борис убери и помой кухню и гостиную",
            "Борис запусти пылесос и помой кухню и гостиную",
            "Борис убери кухню и гостиную влажной уборкой",
            "Борис убери кухню и гостиную влажною уборкою",
            "Борис убери кухню и гостиную мокрою уборкою",
            "Борис запусти пылесос на кухне и в гостиной с мытьем",  # noqa: RUF001 - Russian preposition.
            "Борис запусти уборку на кухне и в гостиной влажной уборкой",
            "Пылесос Борис, убери кухню и гостиную с мытьем",  # noqa: RUF001 - Russian preposition.
            "Алиса, мой пылесос, убери кухню и гостиную влажной уборкой",
            "Пылесос на первом этаже, убери кухню и гостиную с мытьем",  # noqa: RUF001 - Russian preposition.
            "Борис уберись на кухне и в гостиной влажной уборкой",
            "Борис убери кухню и гостиную с мытьем",  # noqa: RUF001 - Russian preposition.
            "Борис влажную уборку на кухне и в гостиной запусти",
        ):
            with self.subTest(phrase=phrase):
                task = self.core.plan_text(phrase, self.robots)[0]
                self.assertEqual(task.cleaning_mode, "vacuum_and_mop")
                self.assertEqual(task.segments, (1, 2))
        repeated = self.core.plan_text(
            "Борис на кухне включи влажную уборку на кухне", self.robots
        )[0]
        self.assertEqual(repeated.segments, (2,))

    def test_shared_room_name_does_not_change_selected_robots_mode_scope(self) -> None:
        robots = (
            self.robots[0],
            replace(self.robots[1], rooms=(self.core.Room(10, "Кухня"),)),
        )
        task = self.core.plan_text(
            "Борис на кухне включи влажную уборку на кухне", robots
        )[0]
        self.assertEqual(task.robot_entity_id, "vacuum.robot_downstairs")
        self.assertEqual(task.cleaning_mode, "vacuum_and_mop")
        self.assertEqual(task.segments, (2,))

    def test_possessive_my_vacuum_does_not_select_wet_mode(self) -> None:
        task = self.core.plan_text("Алиса запусти мой пылесос", self.robots[:1])[0]
        self.assertEqual(task.cleaning_mode, "vacuum_only")

    def test_soft_adjective_and_fleeting_vowel_room_inflections(self) -> None:
        robot = replace(
            self.robots[0],
            floor="Третий этаж",
            rooms=(
                self.core.Room(1, "Прихожая"),
                self.core.Room(2, "Санузел"),
                self.core.Room(3, "Лоджия"),
            ),
        )
        for phrase, target in (
            ("убери в прихожей", (1,)),
            ("убери в санузле", (2,)),
            ("убери в лоджии", (3,)),
        ):
            with self.subTest(phrase=phrase):
                task = self.core.plan_text(phrase, (robot,))[0]
                self.assertEqual(task.segments, target)
        task = self.core.plan_text("запусти пылесос на третьем этаже", (robot,))[0]
        self.assertEqual(task.target_type, "all")

    def test_numeric_and_ordinal_floor_references_select_the_same_robot(self) -> None:
        for phrase in ("запусти пылесос на втором этаже", "запусти пылесос на 2 этаже"):
            with self.subTest(phrase=phrase):
                task = self.core.plan_text(phrase, self.robots)[0]
                self.assertEqual(task.robot_entity_id, "vacuum.robot_upstairs")
        self.assertEqual(self.core.tokens("первый кабинет"), ["первый", "кабинет"])

    def test_floor_number_normalization_does_not_erase_competing_robot_alias(
        self,
    ) -> None:
        robots = (replace(self.robots[0], aliases=("Второй",)), self.robots[1])
        for phrase in ("запусти пылесос на втором этаже", "запусти пылесос на 2 этаже"):
            with self.subTest(phrase=phrase), self.assertRaises(self.core.PlanError):
                self.core.plan_text(phrase, robots)

    def test_unavailable_mode_is_refused_before_a_structured_plan_exists(self) -> None:
        robot = replace(self.robots[0], modes=("vacuum_only",))
        dry = self.core.plan_text("Борис сделай сухую уборку в гостиной", (robot,))[0]
        self.assertEqual(dry.cleaning_mode, "vacuum_only")
        with self.assertRaises(self.core.PlanError) as caught:
            self.core.structured_task(
                (robot,), robot.entity_id, "vacuum_and_mop", "segments", segments=[1]
            )
        self.assertEqual(caught.exception.code, "mode_unavailable")
        with self.assertRaises(self.core.PlanError) as caught:
            self.core.plan_text("Борис помой гостиную", (robot,))
        self.assertEqual(caught.exception.code, "mode_unavailable")

    def test_floor_selects_robot(self) -> None:
        task = self.core.plan_text("запусти пылесос на втором этаже", self.robots)[0]
        self.assertEqual(task.robot_entity_id, "vacuum.robot_upstairs")
        self.assertEqual(task.target_type, "all")

    def test_multiple_rooms_and_named_zone(self) -> None:
        task = self.core.plan_text("убери кухню и гостиную", self.robots)[0]
        self.assertEqual(task.segments, (1, 2))
        task = self.core.plan_text("Боря пропылесось под столом", self.robots)[0]
        self.assertEqual(task.target_type, "zone")
        self.assertEqual(task.zone, ((0, 0, 100, 200),))

    def test_bare_names_and_missing_room_names_do_not_start(self) -> None:
        for phrase in ("Борис", "гостиная", "Борис убери комнату"):
            with self.subTest(phrase=phrase), self.assertRaises(self.core.PlanError):
                self.core.plan_text(phrase, self.robots)

    def test_ambiguous_generic_robot_asks(self) -> None:
        with self.assertRaises(self.core.PlanError) as caught:
            self.core.plan_text("запусти пылесос", self.robots)
        self.assertEqual(caught.exception.code, "ambiguous_robot")

    def test_unknown_names_and_rooms_never_become_all_home(self) -> None:
        for phrase in (
            "запусти Бориса в кладовке",
            "запусти Васю",
            "запусти Бориса в гостиной кроме кухни",
            "Борис не запускай уборку",
        ):
            with self.subTest(phrase=phrase), self.assertRaises(self.core.PlanError):
                self.core.plan_text(phrase, self.robots)

    def test_conflicting_robot_room_floor_and_modes_refuse(self) -> None:
        for phrase in (
            "Борис убери спальню",
            "Федя убери на первом этаже",
            "Борис включи сухую или влажную уборку в гостиной",
        ):
            with self.subTest(phrase=phrase), self.assertRaises(self.core.PlanError):
                self.core.plan_text(phrase, self.robots)

    def test_explicit_mop_only_refuses(self) -> None:
        for phrase in (
            "Борис только помой кухню",
            "Борис убери кухню без пылесоса",
            "Борис влажная уборка без всасывания",
        ):
            with (
                self.subTest(phrase=phrase),
                self.assertRaises(self.core.PlanError) as caught,
            ):
                self.core.plan_text(phrase, self.robots)
            self.assertEqual(caught.exception.code, "mop_only_unsupported")

    def test_sequence_preserves_subject_and_target(self) -> None:
        tasks = self.core.plan_text(
            "сначала Борис пропылесось гостиную затем помой там", self.robots
        )
        self.assertEqual(len(tasks), 2)
        self.assertEqual(
            [t.cleaning_mode for t in tasks], ["vacuum_only", "vacuum_and_mop"]
        )
        self.assertEqual([t.segments for t in tasks], [(1,), (1,)])

    def test_repeated_robot_does_not_broaden_sequence(self) -> None:
        for text in (
            "сначала Борис включи сухую уборку на кухне затем Борис включи влажную уборку",
            "сначала Борис пропылесось кухню затем Борис помой",
        ):
            with self.subTest(text=text):
                tasks = self.core.plan_text(text, self.robots)
                self.assertEqual([t.segments for t in tasks], [(2,), (2,)])

    def test_robot_labels_do_not_override_inherited_target(self) -> None:
        for name in (
            "Пылесос второго этажа",
            "Пылесос весь дом",
            "Пылесос на весь этаж",
            "Пылесос во всем доме",
        ):
            for robot in (
                replace(self.robots[1], name=name),
                replace(self.robots[1], aliases=(name,)),
            ):
                robots = (self.robots[0], robot)
                with self.subTest(name=name, robot=robot):
                    tasks = self.core.plan_text(
                        f"сначала убери спальню затем {name} помой", robots
                    )
                    self.assertEqual(
                        [task.target_type for task in tasks], ["segments", "segments"]
                    )
                    self.assertEqual([task.segments for task in tasks], [(10,), (10,)])
                    self.assertEqual(tasks[1].cleaning_mode, "vacuum_and_mop")
                for target in ("весь этаж", "на втором этаже"):
                    with self.subTest(name=name, robot=robot, target=target):
                        tasks = self.core.plan_text(
                            f"сначала убери спальню затем {name} помой {target}",
                            robots,
                        )
                        self.assertEqual(tasks[1].target_type, "all")

    def test_equal_robot_and_location_labels_require_clarification(self) -> None:
        for name, directive in (
            ("Второй этаж", "на втором этаже"),
            ("Весь дом", "весь дом"),
        ):
            for robot in (
                replace(self.robots[1], name=name),
                replace(self.robots[1], aliases=(name,)),
            ):
                with (
                    self.subTest(name=name, robot=robot),
                    self.assertRaises(self.core.PlanError) as caught,
                ):
                    self.core.plan_text(
                        f"сначала убери спальню затем помой {directive}",
                        (self.robots[0], robot),
                    )
                self.assertEqual(caught.exception.code, "ambiguous_name")

    def test_shared_room_alias_does_not_select_two_rooms(self) -> None:
        robot = replace(
            self.robots[0],
            rooms=(
                self.core.Room(1, "Детская", ("Спальня",)),
                self.core.Room(2, "Гостевая", ("Спальня",)),
            ),
        )
        with self.assertRaises(self.core.PlanError) as caught:
            self.core.plan_text("Борис убери спальню", (robot,))
        self.assertEqual(caught.exception.code, "ambiguous_room")
        tasks = self.core.plan_text("Борис убери детскую и гостевую", (robot,))
        self.assertEqual(tasks[0].segments, (1, 2))

    def test_dangling_target_preposition_refuses(self) -> None:
        for phrase in (
            "Борис убери в",
            "Борис включи на",
            "Борис помой во",
            "Борис убери в, пожалуйста",
            "Борис включи на, пожалуйста мне",
            "Борис убери кухню в, пожалуйста",
        ):
            with self.subTest(phrase=phrase), self.assertRaises(self.core.PlanError):
                self.core.plan_text(phrase, self.robots)

    def test_external_prepositions_cannot_use_robot_label_targets(self) -> None:
        for name, phrase in (
            ("Пылесос второго этажа", "помой на Пылесос второго этажа"),
            ("Пылесос на весь этаж", "Пылесос на весь этаж в помой"),
        ):
            for robot in (
                replace(self.robots[1], name=name),
                replace(self.robots[1], aliases=(name,)),
            ):
                with (
                    self.subTest(name=name, robot=robot),
                    self.assertRaises(self.core.PlanError) as caught,
                ):
                    self.core.plan_text(
                        f"сначала убери спальню затем {phrase}",
                        (self.robots[0], robot),
                    )
                self.assertEqual(caught.exception.code, "missing_target")

    def test_later_invalid_step_rejects_entire_plan(self) -> None:
        with self.assertRaises(self.core.PlanError):
            self.core.plan_text(
                "сначала Борис убери кухню затем помой неизвестную комнату", self.robots
            )

    def test_structured_targets_validate_against_selected_map(self) -> None:
        task = self.core.structured_task(
            self.robots,
            "vacuum.robot_downstairs",
            "vacuum_and_mop",
            "segments",
            segments=[2],
        )
        self.assertEqual(task.segments, (2,))
        for data in (
            {"segments": [999]},
            {"segments": [True]},
            {"segments": [2], "zone": [[0, 0, 1, 1]]},
        ):
            with self.subTest(data=data), self.assertRaises(self.core.PlanError):
                self.core.structured_task(
                    self.robots,
                    "vacuum.robot_downstairs",
                    "vacuum_only",
                    "segments",
                    **data,
                )
        with self.assertRaises(self.core.PlanError):
            self.core.structured_task(
                self.robots,
                "vacuum.robot_downstairs",
                "vacuum_only",
                "zone",
                zone=[[10, 0, 1, 1]],
            )

    def test_optional_suction_is_validated_against_native_selector_options(
        self,
    ) -> None:
        robot = replace(self.robots[0], suction_levels=("quiet", "standard", "turbo"))
        task = self.core.structured_task(
            (robot,), robot.entity_id, "vacuum_only", "all", suction_level="quiet"
        )
        self.assertEqual(task.suction_level, "quiet")
        for value in ("silent", "max", "", 1):
            with (
                self.subTest(value=value),
                self.assertRaises(self.core.PlanError) as error,
            ):
                self.core.structured_task(
                    (robot,), robot.entity_id, "vacuum_only", "all", suction_level=value
                )
            self.assertEqual(error.exception.code, "suction_unavailable")
        unchanged = self.core.structured_task(
            (robot,), robot.entity_id, "vacuum_only", "all"
        )
        self.assertIsNone(unchanged.suction_level)


if __name__ == "__main__":
    unittest.main()
