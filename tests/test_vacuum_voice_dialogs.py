# Copyright (C) 2026 alex-mextner
"""Private Dialogs protocol keeps retries and slow responses request-scoped."""

from __future__ import annotations

import asyncio
import importlib
import unittest
from copy import deepcopy
from dataclasses import replace
from itertools import product
from pathlib import Path
from runpy import run_path

load_modules = run_path(str(Path(__file__).with_name("test_vacuum_voice_engine.py")))[
    "load_modules"
]


class DialogsTests(unittest.IsolatedAsyncioTestCase):
    """No unauthenticated executor and no global shared response slot."""

    def setUp(self) -> None:
        load_modules()
        self.module = importlib.import_module("vacuum_voice_engine_tests.dialogs")
        self.calls = []
        self.scopes = []
        self.gate = None

        async def command(text: str, _robots: tuple, **scope: str) -> dict:
            self.calls.append(text)
            self.scopes.append(scope)
            if self.gate:
                await self.gate.wait()
            return {"ok": True, "message": text}

        core = importlib.import_module("vacuum_voice_engine_tests.core")
        self.robots = (
            core.Robot(
                "vacuum.first",
                "Борис",
                floor="Первый этаж",
                rooms=(core.Room(1, "Кухня"), core.Room(2, "Гостиная")),
                map_id="one",
            ),
            core.Robot(
                "vacuum.second",
                "Федор",
                floor="Второй этаж",
                rooms=(core.Room(8, "Кухня"), core.Room(9, "Гостиная")),
                map_id="two",
            ),
        )
        self.dialogs = self.module.Dialogs(
            "private-skill",
            {"owner"},
            command,
            timeout=0.01,
            catalog=lambda: self.robots,
        )
        self.payload = {
            "version": "1.0",
            "session": {
                "skill_id": "private-skill",
                "session_id": "session",
                "message_id": 1,
                "user": {"user_id": "owner"},
            },
            "request": {"type": "SimpleUtterance", "command": "убери кухню"},
        }

    def _plan(self, core, text, robots, index=-1) -> list:
        """Use the entity scope actually delivered beside the captured utterance."""
        scope = self.scopes[index] if self.scopes else {}
        kwargs = {
            key: value for key, value in scope.items() if key == "robot_entity_id"
        }
        return core.plan_text(text, robots, **kwargs)

    def tearDown(self) -> None:
        self.dialogs.close()

    async def test_unknown_skill_or_user_fails_before_command(self) -> None:
        for key in ("skill_id", "user"):
            data = deepcopy(self.payload)
            data["session"][key] = (
                "other" if key == "skill_id" else {"user_id": "other"}
            )
            with (
                self.subTest(key=key),
                self.assertRaises(self.module.DialogsDeniedError),
            ):
                await self.dialogs.handle(data)
        self.assertEqual(self.calls, [])

    async def test_missing_command_and_button_payload_are_denied_without_dispatch(
        self,
    ) -> None:
        await self.dialogs.handle(self.payload)
        observed = self.dialogs.last_request
        requests = dict(self.dialogs.requests)
        malformed = (
            {"type": "SimpleUtterance"},
            {"type": "ButtonPressed", "payload": {"command": "отмени очередь"}},
            {"type": "ButtonPressed", "command": "отмени очередь"},
        )
        for index, request in enumerate(malformed, 2):
            with self.subTest(request=request):
                payload = deepcopy(self.payload)
                payload["session"]["message_id"] = index
                payload["request"] = request
                with self.assertRaises(self.module.DialogsDeniedError):
                    await self.dialogs.handle(payload)
                self.assertEqual(self.calls, ["убери кухню"])
                self.assertIs(self.dialogs.last_request, observed)
                self.assertEqual(self.dialogs.requests, requests)

    async def test_activation_keeps_catalog_robot_when_rooms_have_same_name(
        self,
    ) -> None:
        core = importlib.import_module("vacuum_voice_engine_tests.core")
        robots = (
            core.Robot(
                "vacuum.first", "Борис", rooms=(core.Room(1, "Гостиная"),), map_id="one"
            ),
            core.Robot(
                "vacuum.second",
                "Федор",
                rooms=(core.Room(8, "Гостиная"),),
                map_id="two",
            ),
        )
        plans = []

        async def plan(text: str, snapshot: tuple, **scope: str) -> dict:
            tasks = core.plan_text(text, snapshot, **scope)
            plans.extend(tasks)
            return {"ok": True, "message": tasks[0].robot_entity_id}

        dialogs = self.module.Dialogs(
            "private-skill", {"owner"}, plan, catalog=lambda: robots
        )
        try:
            for index, prefix in enumerate(
                (
                    "попроси пылесоса",
                    "скажи пылесосу",
                    "спроси у пылесоса",  # noqa: RUF001 - Russian preposition.
                    "узнай у пылесоса",  # noqa: RUF001 - Russian preposition.
                )
            ):
                data = deepcopy(self.payload)
                data["session"].update(new=True, message_id=index)
                data["request"].update(
                    command="сделать сухую уборку в гостиной",
                    original_utterance=f"Алиса, {prefix} Бориса сделать сухую уборку в гостиной!",
                )
                await dialogs.handle(data)
            self.assertEqual(
                [task.robot_entity_id for task in plans], ["vacuum.first"] * 4
            )
            self.assertEqual([task.segments for task in plans], [(1,)] * 4)
            self.assertEqual(
                [task.cleaning_mode for task in plans], ["vacuum_only"] * 4
            )
        finally:
            dialogs.close()

    async def test_activation_preserves_normalized_floor_numbers_without_mismatch(
        self,
    ) -> None:
        self.payload["session"]["new"] = True
        self.payload["request"].update(
            command="сделать сухую уборку на 1 этаже",
            original_utterance="Попроси Бориса сделать сухую уборку на первом этаже",
        )
        await self.dialogs.handle(self.payload)
        self.assertEqual(self.calls, ["бориса сделать сухую уборку на 1 этаже"])
        self.payload["session"]["message_id"] = 2
        self.payload["request"]["command"] = "сделать сухую уборку на 2 этаже"
        response = await self.dialogs.handle(self.payload)
        self.assertTrue(response["response"]["text"])
        self.assertEqual(len(self.calls), 1)

    async def test_activation_mismatch_is_spoken_refusal_without_execution(
        self,
    ) -> None:
        self.payload["session"]["new"] = True
        for index, original in enumerate(
            (
                "Попроси Бориса помыть спальню",
                "Не попроси Бориса убери кухню",  # noqa: RUF001 - Russian negation.
                "Попроси Бориса убери кухню и гостиную",
                "Борис убери кухню",
            )
        ):
            data = deepcopy(self.payload)
            data["session"]["message_id"] = index
            data["request"]["original_utterance"] = original
            with self.subTest(original=original):
                response = await self.dialogs.handle(data)
                self.assertTrue(response["response"]["text"])
                self.assertEqual(self.calls, [])

    async def test_malformed_original_is_protocol_denial(self) -> None:
        for original, new_session, command in product(
            (["Попроси Бориса убери кухню"], "x" * 1025, None),
            (True, False),
            ("", "убери кухню"),
        ):
            data = deepcopy(self.payload)
            data["session"]["new"] = new_session
            data["request"].update(command=command, original_utterance=original)
            with (
                self.subTest(original=original, new=new_session, command=command),
                self.assertRaises(self.module.DialogsDeniedError),
            ):
                await self.dialogs.handle(data)
        self.assertEqual(self.calls, [])

    async def test_changed_activation_target_under_same_message_is_rejected(
        self,
    ) -> None:
        self.payload["session"]["new"] = True
        self.payload["request"]["original_utterance"] = "Попроси Бориса убери кухню"
        await self.dialogs.handle(self.payload)
        self.payload["request"]["original_utterance"] = "Попроси Федора убери кухню"
        with self.assertRaises(self.module.DialogsDeniedError):
            await self.dialogs.handle(self.payload)
        self.assertEqual(len(self.calls), 1)

    async def test_ongoing_session_uses_command_without_activation(self) -> None:
        self.payload["session"]["new"] = False
        self.payload["request"]["original_utterance"] = (
            "Попроси другого робота помыть спальню"
        )
        await self.dialogs.handle(self.payload)
        self.assertEqual(self.calls, ["убери кухню"])

    async def test_plain_and_empty_new_session_preserve_protocol(self) -> None:
        self.payload["session"]["new"] = True
        self.payload["request"]["original_utterance"] = "Убери кухню!"
        await self.dialogs.handle(self.payload)
        self.assertEqual(self.calls, ["убери кухню"])
        self.payload["session"]["message_id"] = 2
        self.payload["request"].update(
            command="", original_utterance="Запусти навык Пылесос Борис"
        )
        response = await self.dialogs.handle(self.payload)
        self.assertIn("Скажите", response["response"]["text"])
        self.assertEqual(len(self.calls), 1)

    async def test_activation_prefix_cannot_add_actions_rooms_or_queue_steps(
        self,
    ) -> None:
        self.payload["session"]["new"] = True
        for index, original in enumerate(
            (
                "Попроси Бориса помой весь дом затем убери кухню",
                "Попроси Бориса гостиную убери кухню",
                "Попроси неизвестного робота убери кухню",
            )
        ):
            with self.subTest(original=original):
                data = deepcopy(self.payload)
                data["session"]["message_id"] = index
                data["request"]["original_utterance"] = original
                response = await self.dialogs.handle(data)
                self.assertTrue(response["response"]["text"])
                self.assertEqual(self.calls, [])

    async def test_functional_activation_retains_name_and_absorbed_action(self) -> None:
        self.payload["session"]["new"] = True
        self.payload["request"].update(
            command="сухую уборку в гостиной",
            original_utterance="Попроси Бориса сделать сухую уборку в гостиной",
        )
        await self.dialogs.handle(self.payload)
        self.assertEqual(self.calls, ["бориса сделать сухую уборку в гостиной"])

    async def test_activation_preserves_control_commands_and_full_retry_identity(
        self,
    ) -> None:
        for index, command in enumerate(("статус", "отмени очередь")):
            self.payload["session"].update(new=True, message_id=index)
            self.payload["request"].update(
                command=command, original_utterance=f"Попроси Бориса {command}"
            )
            await self.dialogs.handle(self.payload)
            expected = command if command == "статус" else f"бориса {command}"
            self.assertEqual(self.calls[-1], expected)
            self.payload["request"]["original_utterance"] = f"Попроси Федора {command}"
            with self.assertRaises(self.module.DialogsDeniedError):
                await self.dialogs.handle(self.payload)

    async def test_activation_preserves_leading_sequence_marker(self) -> None:
        self.payload["session"]["new"] = True
        self.payload["request"].update(
            command="сначала пропылесось кухню затем помой там",
            original_utterance="Попроси Бориса сначала пропылесось кухню затем помой там",
        )
        await self.dialogs.handle(self.payload)
        core = importlib.import_module("vacuum_voice_engine_tests.core")
        robots = (
            core.Robot(
                "vacuum.first", "Борис", rooms=(core.Room(1, "Кухня"),), map_id="one"
            ),
        )
        plan = self._plan(core, self.calls[-1], robots)
        self.assertEqual([task.segments for task in plan], [(1,), (1,)])
        self.assertEqual(
            [task.cleaning_mode for task in plan], ["vacuum_only", "vacuum_and_mop"]
        )

    async def test_empty_first_sequence_step_never_reaches_executor(self) -> None:
        for index, (activation, command) in enumerate(
            product(
                (
                    "Скажи навыку Запусти пылесос",
                    "Попроси Бориса убраться",
                    "Попроси Бориса пропылесосить",
                ),
                (
                    "сначала",
                    "затем помой кухню",
                    "сначала затем помой кухню",
                    "после этого",
                    "и затем помой кухню",
                    "пожалуйста затем помой кухню",
                    "и потом помой гостиную",
                    "пожалуйста",
                    "мне пожалуйста",
                    "и плюс пожалуйста мне",
                    "алиса",
                ),
            )
        ):
            self.payload["session"].update(new=True, message_id=index)
            self.payload["request"].update(
                command=command,
                original_utterance=f"{activation} {command}",
            )
            with self.subTest(activation=activation, command=command):
                self.calls.clear()
                self.scopes.clear()
                response = await self.dialogs.handle(self.payload)
                self.assertTrue(response["response"]["text"])
                self.assertEqual(self.calls, [])

    async def test_explicit_cleaning_content_can_still_select_whole_home(self) -> None:
        core = importlib.import_module("vacuum_voice_engine_tests.core")
        for index, (activation, command) in enumerate(
            (("Бориса сделать", "уборку"), ("Бориса убраться", "начни"))
        ):
            self.payload["session"].update(new=True, message_id=index)
            self.payload["request"].update(
                command=command,
                original_utterance=f"Попроси {activation} {command}",
            )
            with self.subTest(command=command):
                self.calls.clear()
                self.scopes.clear()
                await self.dialogs.handle(self.payload)
                self.assertEqual(len(self.calls), 1)
                task = self._plan(core, self.calls[0], self.robots)[0]
                self.assertEqual(task.robot_entity_id, "vacuum.first")
                self.assertEqual(task.target_type, "all")
                self.assertEqual(task.cleaning_mode, "vacuum_only")

    async def test_catalog_filler_names_preserve_rooms_and_target_conflicts(
        self,
    ) -> None:
        core = importlib.import_module("vacuum_voice_engine_tests.core")
        original_robots = self.robots
        for index, (owner, room) in enumerate(
            (
                (0, core.Room(1, "Алиса")),
                (0, core.Room(1, "Игровая", ("Алиса",))),
                (1, core.Room(8, "Алиса")),
            )
        ):
            robots = list(original_robots)
            robots[owner] = replace(robots[owner], rooms=(room,))
            self.robots = tuple(robots)
            self.calls.clear()
            self.scopes.clear()
            self.payload["session"].update(new=True, message_id=index)
            self.payload["request"].update(
                command="алиса", original_utterance="Попроси Бориса убраться Алиса"
            )
            with self.subTest(owner=owner, room=room):
                await self.dialogs.handle(self.payload)
                self.assertEqual(len(self.calls), 1)
                if owner == 1:
                    with self.assertRaises(core.PlanError) as raised:
                        self._plan(core, self.calls[0], self.robots)
                    self.assertEqual(raised.exception.code, "conflicting_target")
                    continue
                task = self._plan(core, self.calls[0], self.robots)[0]
                self.assertEqual(task.robot_entity_id, "vacuum.first")
                self.assertEqual(task.target_type, "segments")
                self.assertEqual(task.segments, (1,))
                self.assertEqual(task.cleaning_mode, "vacuum_only")

    async def test_robot_alias_cannot_revive_filler_only_clause(self) -> None:
        original = self.robots[0]
        for index, (alias, floors) in enumerate(
            (("Алиса", ()), ("Алиса Плюс", ("Алиса",)))
        ):
            self.robots = (
                replace(original, aliases=(alias,), floor_aliases=floors),
                *self.robots[1:],
            )
            self.payload["session"].update(new=True, message_id=index)
            self.payload["request"].update(
                command=alias, original_utterance=f"Попроси Бориса убраться {alias}"
            )
            with self.subTest(alias=alias):
                self.calls.clear()
                self.scopes.clear()
                await self.dialogs.handle(self.payload)
                self.assertEqual(self.calls, [])

    async def test_catalog_change_cannot_expand_a_filler_named_room_to_whole_home(
        self,
    ) -> None:
        core = importlib.import_module("vacuum_voice_engine_tests.core")
        captured = (
            replace(self.robots[0], rooms=(core.Room(1, "Алиса"),)),
            self.robots[1],
        )
        current = [captured]
        plans, snapshots = [], []

        async def plan(text: str, snapshot=None, **scope: str) -> dict:
            # The fallback reproduces the pre-fix callback's fresh catalog read.
            snapshots.append(snapshot)
            tasks = core.plan_text(
                text, current[0] if snapshot is None else snapshot, **scope
            )
            plans.extend(tasks)
            return {"ok": True, "message": tasks[0].target_type}

        dialogs = self.module.Dialogs(
            "private-skill", {"owner"}, plan, catalog=lambda: current[0]
        )
        self.payload["session"]["new"] = True
        self.payload["request"].update(
            command="алиса", original_utterance="Попроси Бориса убраться Алиса"
        )
        try:
            asyncio.get_running_loop().call_soon(current.__setitem__, 0, self.robots)
            await dialogs.handle(self.payload)
            self.assertEqual(len(plans), 1)
            self.assertEqual(plans[0].target_type, "segments")
            self.assertEqual(plans[0].segments, (1,))
            self.assertIs(snapshots[0], captured)
        finally:
            dialogs.close()

    async def test_later_actions_do_not_suppress_first_step_action(self) -> None:
        core = importlib.import_module("vacuum_voice_engine_tests.core")
        self.robots = (self.robots[0],)
        for index, (activation, command, modes) in enumerate(
            (
                (
                    "Бориса сделать",
                    "уборку в гостиной затем пропылесось кухню",
                    ["vacuum_only", "vacuum_only"],
                ),
                (
                    "Запусти пылесос",
                    "в гостиной потом помой там",
                    ["vacuum_only", "vacuum_and_mop"],
                ),
            )
        ):
            self.payload["session"].update(new=True, message_id=index)
            self.payload["request"].update(
                command=command,
                original_utterance=f"Попроси {activation} {command}",
            )
            await self.dialogs.handle(self.payload)
            tasks = self._plan(core, self.calls[-1], self.robots)
            self.assertEqual([task.cleaning_mode for task in tasks], modes)
            self.assertEqual(
                [task.robot_entity_id for task in tasks], ["vacuum.first"] * 2
            )
            self.assertEqual(tasks[0].segments, (2,))

    async def test_natural_activation_suffixes_resolve_against_two_robots(self) -> None:
        core = importlib.import_module("vacuum_voice_engine_tests.core")
        for index, (activation, command, mode) in enumerate(
            (
                ("Бориса убраться", "в гостиной", "vacuum_only"),
                ("Бориса убираться", "в гостиной", "vacuum_only"),
                ("Бориса пропылесосить", "гостиную", "vacuum_only"),
                (
                    "пылесос убраться",
                    "на первом этаже в гостиной",
                    "vacuum_only",
                ),
                ("Бориса убраться", "влажной уборкой в гостиной", "vacuum_and_mop"),
            )
        ):
            self.payload["session"].update(new=True, message_id=index)
            self.payload["request"].update(
                command=command,
                original_utterance=f"Попроси {activation} {command}",
            )
            with self.subTest(activation=activation, command=command):
                await self.dialogs.handle(self.payload)
                self.assertEqual(len(self.calls), index + 1)
                task = self._plan(core, self.calls[-1], self.robots)[0]
                self.assertEqual(task.robot_entity_id, "vacuum.first")
                self.assertEqual(task.cleaning_mode, mode)
                self.assertEqual(task.segments, (2,))
        self.payload["session"]["message_id"] = 99
        self.payload["request"].update(
            command="в гостиной",
            original_utterance="Попроси пылесос убраться в гостиной",
        )
        await self.dialogs.handle(self.payload)
        with self.assertRaises(core.PlanError) as caught:
            self._plan(core, self.calls[-1], self.robots)
        self.assertEqual(caught.exception.code, "ambiguous_robot")

    async def test_activation_dry_action_cannot_be_dropped_by_a_wet_command(
        self,
    ) -> None:
        core = importlib.import_module("vacuum_voice_engine_tests.core")
        self.payload["session"].update(new=True, message_id=1)
        self.payload["request"].update(
            command="помой гостиную",
            original_utterance="Попроси Бориса пропылесосить помой гостиную",
        )
        await self.dialogs.handle(self.payload)
        with self.assertRaises(core.PlanError) as caught:
            self._plan(core, self.calls[-1], self.robots)
        self.assertEqual(caught.exception.code, "conflicting_mode")
        self.payload["session"]["message_id"] = 2
        self.payload["request"].update(
            command="и помой гостиную",
            original_utterance="Попроси Бориса пропылесосить и помой гостиную",
        )
        await self.dialogs.handle(self.payload)
        task = self._plan(core, self.calls[-1], self.robots)[0]
        self.assertEqual(task.cleaning_mode, "vacuum_and_mop")
        self.assertEqual(task.robot_entity_id, "vacuum.first")
        self.assertEqual(task.segments, (2,))

    async def test_only_wakeword_or_invocation_prefix_preserves_command(self) -> None:
        for index, (original, command) in enumerate(
            (
                ("Алиса убери кухню", "убери кухню"),
                (
                    "Алиса попроси Бориса сделать сухую уборку в гостиной",
                    "попроси бориса сделать сухую уборку в гостиной",
                ),
                ("Попроси Бориса убери кухню", "бориса убери кухню"),
            )
        ):
            self.payload["session"].update(new=True, message_id=index)
            self.payload["request"].update(command=command, original_utterance=original)
            await self.dialogs.handle(self.payload)
            self.assertEqual(
                self.calls,
                [
                    "убери кухню",
                    "попроси бориса сделать сухую уборку в гостиной",
                    "бориса убери кухню",
                ][: index + 1],
            )

    async def test_room_reply_after_empty_skill_launch_keeps_selected_robot(
        self,
    ) -> None:
        core = importlib.import_module("vacuum_voice_engine_tests.core")
        self.payload["session"].update(new=True, message_id=0)
        self.payload["request"].update(
            command="", original_utterance="Попроси Бориса убраться"
        )
        response = await self.dialogs.handle(self.payload)
        self.assertIn("Скажите", response["response"]["text"])
        self.assertEqual(self.calls, [])
        self.payload["session"].update(new=False, message_id=1)
        self.payload["request"].update(
            command="в гостиной", original_utterance="в гостиной"
        )
        await self.dialogs.handle(self.payload)
        task = self._plan(core, self.calls[-1], self.robots)[0]
        self.assertEqual(task.robot_entity_id, "vacuum.first")
        self.assertEqual(task.segments, (2,))
        self.assertEqual(task.cleaning_mode, "vacuum_only")

    async def test_room_reply_to_plain_launch_still_requires_an_unambiguous_robot(
        self,
    ) -> None:
        core = importlib.import_module("vacuum_voice_engine_tests.core")
        self.payload["session"].update(new=True, message_id=0)
        self.payload["request"].update(command="", original_utterance="")
        await self.dialogs.handle(self.payload)
        self.payload["session"].update(new=False, message_id=1)
        self.payload["request"].update(
            command="в гостиной", original_utterance="в гостиной"
        )
        await self.dialogs.handle(self.payload)
        with self.assertRaises(core.PlanError) as caught:
            self._plan(core, self.calls[-1], self.robots)
        self.assertEqual(caught.exception.code, "ambiguous_robot")

    async def test_preview_recovers_the_same_robot_and_room_without_losing_marker(
        self,
    ) -> None:
        core = importlib.import_module("vacuum_voice_engine_tests.core")
        self.payload["session"].update(new=True, message_id=0)
        self.payload["request"].update(
            command="проверку команды сухую уборку в гостиной",
            original_utterance="Попроси Бориса сделать проверку команды сухую уборку в гостиной",
        )
        await self.dialogs.handle(self.payload)
        command, preview = self.module.voice_preview(self.calls[-1])
        self.assertTrue(preview)
        task = self._plan(core, command, self.robots)[0]
        self.assertEqual(task.robot_entity_id, "vacuum.first")
        self.assertEqual(task.segments, (2,))
        self.assertEqual(
            self.dialogs.last_request["command"], self.payload["request"]["command"]
        )
        self.assertTrue(self.dialogs.last_request["preview"])
        self.assertNotIn("user_id", self.dialogs.last_request)

    async def test_room_context_never_crosses_user_or_session(self) -> None:
        self.dialogs.user_ids.add("another-owner")
        self.payload["session"].update(new=True, message_id=0)
        self.payload["request"].update(
            command="", original_utterance="Попроси Бориса убраться"
        )
        await self.dialogs.handle(self.payload)
        for change in ({"session_id": "other"}, {"user": {"user_id": "another-owner"}}):
            data = deepcopy(self.payload)
            data["session"].update(new=False, message_id=1, **change)
            data["request"].update(
                command="в гостиной", original_utterance="в гостиной"
            )
            await self.dialogs.handle(data)
            self.assertEqual(self.calls[-1], "в гостиной")

    async def test_room_context_expires_without_changing_a_replayed_dispatch(
        self,
    ) -> None:
        self.payload["session"].update(new=True, message_id=0)
        self.payload["request"].update(
            command="", original_utterance="Попроси Бориса убраться"
        )
        await self.dialogs.handle(self.payload)
        self.payload["session"].update(new=False, message_id=1)
        self.payload["request"].update(
            command="в гостиной", original_utterance="в гостиной"
        )
        first = await self.dialogs.handle(self.payload)
        for key, (selector, seen) in list(self.dialogs.contexts.items()):
            self.dialogs.contexts[key] = (
                selector,
                seen - self.module.CONVERSATION_TTL - 1,
            )
        second = await self.dialogs.handle(self.payload)
        self.assertEqual(first, second)
        self.assertEqual(len(self.calls), 1)
        self.payload["session"]["message_id"] = 2
        await self.dialogs.handle(self.payload)
        self.assertEqual(self.calls[-1], "в гостиной")

    async def test_room_context_does_not_expand_unknown_or_removed_rooms(self) -> None:
        core = importlib.import_module("vacuum_voice_engine_tests.core")
        self.payload["session"].update(new=True, message_id=0)
        self.payload["request"].update(
            command="", original_utterance="Попроси Бориса убраться"
        )
        await self.dialogs.handle(self.payload)
        self.payload["session"].update(new=False, message_id=1)
        self.payload["request"].update(
            command="в неизвестной комнате", original_utterance="в неизвестной комнате"
        )
        await self.dialogs.handle(self.payload)
        with self.assertRaises(core.PlanError):
            self._plan(core, self.calls[-1], self.robots)
        self.robots = (replace(self.robots[0], rooms=()),)
        self.payload["session"]["message_id"] = 2
        self.payload["request"].update(
            command="в гостиной", original_utterance="в гостиной"
        )
        await self.dialogs.handle(self.payload)
        with self.assertRaises(core.PlanError):
            self._plan(core, self.calls[-1], self.robots)

    async def test_explicit_new_robot_overrides_a_pending_room_prompt(self) -> None:
        core = importlib.import_module("vacuum_voice_engine_tests.core")
        self.payload["session"].update(new=True, message_id=0)
        self.payload["request"].update(
            command="", original_utterance="Запусти навык Пылесос Борис"
        )
        await self.dialogs.handle(self.payload)
        self.payload["session"].update(new=False, message_id=1)
        self.payload["request"].update(
            command="федор в гостиной", original_utterance="Федор в гостиной"
        )
        await self.dialogs.handle(self.payload)
        task = self._plan(core, self.calls[-1], self.robots)[0]
        self.assertEqual(task.robot_entity_id, "vacuum.second")
        self.assertEqual(task.segments, (9,))

    async def test_full_original_utterance_in_command_remains_a_preview(self) -> None:
        core = importlib.import_module("vacuum_voice_engine_tests.core")
        for index, new_session in enumerate((True, False)):
            text = "Попроси Бориса сделать проверку команды сухую уборку в гостиной"
            self.payload["session"].update(new=new_session, message_id=index)
            self.payload["request"].update(
                command=text.lower(), original_utterance=text
            )
            await self.dialogs.handle(self.payload)
            command, preview = self.module.voice_preview(self.calls[-1])
            self.assertTrue(preview)
            task = self._plan(core, command, self.robots)[0]
            self.assertEqual(task.robot_entity_id, "vacuum.first")
            self.assertEqual(task.segments, (2,))

    async def test_preview_marker_in_removed_activation_prefix_remains_read_only(
        self,
    ) -> None:
        core = importlib.import_module("vacuum_voice_engine_tests.core")
        self.payload["session"].update(new=True, message_id=0)
        self.payload["request"].update(
            command="сухую уборку в гостиной",
            original_utterance="Попроси Бориса сделать проверку команды сухую уборку в гостиной",
        )
        await self.dialogs.handle(self.payload)
        command, preview = self.module.voice_preview(self.calls[-1])
        self.assertTrue(preview)
        task = self._plan(core, command, self.robots)[0]
        self.assertEqual(task.robot_entity_id, "vacuum.first")
        self.assertEqual(task.segments, (2,))
        self.payload["session"]["message_id"] = 1
        self.payload["request"]["original_utterance"] = (
            "Попроси Бориса сделать проверку команды гостиную сухую уборку в гостиной"
        )
        await self.dialogs.handle(self.payload)
        self.assertEqual(len(self.calls), 1)

    async def test_preview_control_shortcut_preserves_the_read_only_marker(
        self,
    ) -> None:
        for index, command in enumerate(("отмени очередь", "статус")):
            with self.subTest(command=command):
                self.payload["session"].update(new=True, message_id=index)
                self.payload["request"].update(
                    command=command,
                    original_utterance=(
                        f"Попроси Бориса сделать проверку команды {command}"
                    ),
                )
                await self.dialogs.handle(self.payload)
                self.assertTrue(self.dialogs.last_request["preview"])
                self.assertTrue(self.module.voice_preview(self.calls[-1])[1])
                self.assertNotEqual(self.calls[-1], command)

    async def test_retry_does_not_replace_a_newer_rejected_observation(self) -> None:
        updates = []
        self.dialogs.on_update = lambda: updates.append(
            deepcopy(self.dialogs.last_request)
        )
        original = deepcopy(self.payload)
        accepted = await self.dialogs.handle(original)
        newer = deepcopy(self.payload)
        newer["session"].update(new=True, message_id=2)
        newer["request"].update(
            original_utterance="Попроси неизвестного робота убери кухню"
        )
        await self.dialogs.handle(newer)
        rejected = self.dialogs.last_request
        self.assertEqual(rejected["status"], "rejected")
        published = len(updates)
        self.assertEqual(await self.dialogs.handle(original), accepted)
        self.assertIs(self.dialogs.last_request, rejected)
        self.assertEqual(len(updates), published)
        self.assertEqual(self.calls, ["убери кухню"])

    async def test_later_named_step_keeps_the_remembered_first_robot(self) -> None:
        core = importlib.import_module("vacuum_voice_engine_tests.core")
        self.payload["session"].update(new=True, message_id=0)
        self.payload["request"].update(
            command="", original_utterance="Запусти навык Пылесос Борис"
        )
        await self.dialogs.handle(self.payload)
        self.payload["session"].update(new=False, message_id=1)
        self.payload["request"].update(
            command="сначала убери кухню затем Федор помой гостиную"
        )
        await self.dialogs.handle(self.payload)
        tasks = self._plan(core, self.calls[-1], self.robots)
        self.assertEqual(
            [
                (task.robot_entity_id, task.segments, task.cleaning_mode)
                for task in tasks
            ],
            [
                ("vacuum.first", (1,), "vacuum_only"),
                ("vacuum.second", (9,), "vacuum_and_mop"),
            ],
        )

    async def test_pending_entity_survives_label_changes_and_rejects_removal(
        self,
    ) -> None:
        core = importlib.import_module("vacuum_voice_engine_tests.core")
        original = self.robots
        catalogs = (
            (replace(original[0], name="Иван"), original[1]),
            (original[1],),
            (replace(original[0], name="Иван"), replace(original[1], name="Борис")),
        )
        for index, catalog in enumerate(catalogs):
            with self.subTest(index=index):
                self.robots = original
                self.payload["session"].update(
                    new=True, message_id=0, session_id=f"stable-{index}"
                )
                self.payload["request"].update(
                    command="", original_utterance="Запусти навык Пылесос Борис"
                )
                await self.dialogs.handle(self.payload)
                self.robots = catalog
                self.payload["session"].update(new=False, message_id=1)
                self.payload["request"].update(
                    command="в гостиной", original_utterance="в гостиной"
                )
                before = len(self.calls)
                await self.dialogs.handle(self.payload)
                if index == 1:
                    self.assertEqual(len(self.calls), before)
                    self.assertEqual(
                        self.dialogs.last_request["code"], "selection_changed"
                    )
                else:
                    self.assertEqual(
                        self.scopes[-1], {"robot_entity_id": "vacuum.first"}
                    )
                    task = self._plan(core, self.calls[-1], self.robots)[0]
                    self.assertEqual(task.robot_entity_id, "vacuum.first")

    async def test_pending_floor_selector_cannot_move_to_another_robot(self) -> None:
        self.payload["session"].update(new=True, message_id=0)
        self.payload["request"].update(
            command="", original_utterance="Запусти навык Пылесос на первом этаже"
        )
        await self.dialogs.handle(self.payload)
        self.robots = (
            replace(self.robots[0], floor="Второй этаж"),
            replace(self.robots[1], floor="Первый этаж"),
        )
        self.payload["session"].update(new=False, message_id=1)
        self.payload["request"].update(command="в гостиной")
        await self.dialogs.handle(self.payload)
        self.assertEqual(self.scopes[-1], {"robot_entity_id": "vacuum.first"})

    async def test_named_cancel_keeps_selector_instead_of_global_shortcut(self) -> None:
        self.payload["session"].update(new=True, message_id=0)
        self.payload["request"].update(
            command="отмени очередь",
            original_utterance="Попроси Бориса сделать отмени очередь",
        )
        await self.dialogs.handle(self.payload)
        self.assertEqual(self.calls, ["бориса отмени очередь"])

    async def test_cancel_after_named_launch_keeps_its_robot_and_clears_context(
        self,
    ) -> None:
        self.payload["session"].update(new=True, message_id=0)
        self.payload["request"].update(
            command="", original_utterance="Запусти навык Пылесос Борис"
        )
        await self.dialogs.handle(self.payload)
        self.payload["session"].update(new=False, message_id=1)
        self.payload["request"].update(command="отмени очередь")
        await self.dialogs.handle(self.payload)
        self.assertEqual(self.calls, ["отмени очередь"])
        self.assertEqual(self.scopes[-1], {"robot_entity_id": "vacuum.first"})
        self.assertEqual(self.dialogs.contexts, {})

    async def test_named_session_continues_a_leading_ordered_sequence(self) -> None:
        core = importlib.import_module("vacuum_voice_engine_tests.core")
        self.payload["session"].update(new=True, message_id=0)
        self.payload["request"].update(
            command="", original_utterance="Запусти навык Пылесос Борис"
        )
        await self.dialogs.handle(self.payload)
        self.payload["session"].update(new=False, message_id=1)
        self.payload["request"].update(
            command="сначала убери кухню затем помой там",
            original_utterance="сначала убери кухню затем помой там",
        )
        await self.dialogs.handle(self.payload)
        tasks = self._plan(core, self.calls[-1], self.robots)
        self.assertEqual([task.robot_entity_id for task in tasks], ["vacuum.first"] * 2)
        self.assertEqual([task.segments for task in tasks], [(1,), (1,)])
        self.assertEqual(
            [task.cleaning_mode for task in tasks], ["vacuum_only", "vacuum_and_mop"]
        )

    async def test_replayed_empty_launch_cannot_restore_cancelled_selection(
        self,
    ) -> None:
        core = importlib.import_module("vacuum_voice_engine_tests.core")
        launch = deepcopy(self.payload)
        launch["session"].update(new=True, message_id=0)
        launch["request"].update(
            command="", original_utterance="Запусти навык Пылесос Борис"
        )
        first = await self.dialogs.handle(launch)
        cancel = deepcopy(self.payload)
        cancel["session"].update(new=False, message_id=1)
        cancel["request"].update(command="отмени очередь")
        await self.dialogs.handle(cancel)
        self.assertEqual(self.dialogs.contexts, {})
        self.assertEqual(await self.dialogs.handle(launch), first)
        self.assertEqual(self.dialogs.contexts, {})
        reply = deepcopy(self.payload)
        reply["session"].update(new=False, message_id=2)
        reply["request"].update(command="в гостиной")
        await self.dialogs.handle(reply)
        with self.assertRaises(core.PlanError) as caught:
            self._plan(core, self.calls[-1], self.robots)
        self.assertEqual(caught.exception.code, "missing_action")
        self.assertEqual(self.calls, ["отмени очередь", "в гостиной"])
        self.assertEqual(self.scopes[0], {"robot_entity_id": "vacuum.first"})

    async def test_replayed_empty_launch_rejects_a_changed_robot_identity(self) -> None:
        self.payload["session"].update(new=True, message_id=0)
        self.payload["request"].update(
            command="", original_utterance="Запусти навык Пылесос Борис"
        )
        await self.dialogs.handle(self.payload)
        original_context = deepcopy(self.dialogs.contexts)
        self.payload["request"]["original_utterance"] = "Запусти навык Пылесос Федор"
        with self.assertRaises(self.module.DialogsDeniedError):
            await self.dialogs.handle(self.payload)
        self.assertEqual(self.dialogs.contexts, original_context)
        self.assertEqual(self.calls, [])

    async def test_late_success_and_rejection_publish_without_a_retry(self) -> None:
        for index, ok in enumerate((True, False)):
            with self.subTest(ok=ok):
                release, published = asyncio.Event(), asyncio.Event()
                result = {
                    "ok": ok,
                    "message": "План принят" if ok else "Робот отклонил команду",
                    "code": "" if ok else "service_failed",
                }

                async def command(
                    _text: str,
                    _robots: tuple,
                    gate: asyncio.Event = release,
                    response: dict = result,
                    **_scope: str,
                ) -> dict:
                    await gate.wait()
                    return response

                def on_update(signal: asyncio.Event = published) -> None:
                    if self.dialogs.last_request["status"] != "processing":
                        signal.set()

                self.dialogs.command = command
                self.dialogs.on_update = on_update
                self.payload["session"]["message_id"] = index
                response = await self.dialogs.handle(self.payload)
                self.assertIn("обработ", response["response"]["text"])
                self.assertEqual(self.dialogs.last_request["status"], "processing")
                release.set()
                await asyncio.wait_for(published.wait(), 0.5)
                self.assertEqual(
                    self.dialogs.last_request["status"],
                    "complete" if ok else "rejected",
                )
                self.assertEqual(
                    self.dialogs.last_request["message"], result["message"]
                )
                self.assertEqual(self.dialogs.last_request["code"], result["code"])

    async def test_late_result_cannot_overwrite_a_newer_voice_observation(self) -> None:
        release, settled = asyncio.Event(), asyncio.Event()
        updates = []

        async def command(text: str, _robots: tuple, **_scope: str) -> dict:
            if text == "убери кухню":
                await release.wait()
                settled.set()
                return {"ok": False, "message": "Старая команда отклонена"}
            return {"ok": True, "message": "Новый результат"}

        self.dialogs.command = command
        self.dialogs.on_update = lambda: updates.append(
            deepcopy(self.dialogs.last_request)
        )
        await self.dialogs.handle(self.payload)
        old_observation = self.dialogs.last_request
        newer = deepcopy(self.payload)
        newer["session"]["message_id"] = 2
        newer["request"]["command"] = "статус"
        await self.dialogs.handle(newer)
        new_observation = self.dialogs.last_request
        before_completion = len(updates)
        release.set()
        await asyncio.wait_for(settled.wait(), 0.5)
        await asyncio.sleep(0)
        self.assertEqual(old_observation["status"], "rejected")
        self.assertIs(self.dialogs.last_request, new_observation)
        self.assertEqual(self.dialogs.last_request["message"], "Новый результат")
        self.assertEqual(len(updates), before_completion)

    async def test_natural_named_room_and_floor_forms_keep_exact_targets(self) -> None:
        core = importlib.import_module("vacuum_voice_engine_tests.core")
        self.robots = (replace(self.robots[0], name="Колян"), self.robots[1])
        cases = (
            (
                True,
                "сделать сухую уборку в гостиной",
                "Попроси Коляна сделать сухую уборку в гостиной",
                [(2,)],
                ["vacuum_only"],
            ),
            (
                False,
                "отправь Коляна в гостиную",
                "отправь Коляна в гостиную",
                [(2,)],
                ["vacuum_only"],
            ),
            (
                False,
                "сделай сухую уборку в гостиной на первом этаже",
                "сделай сухую уборку в гостиной на первом этаже",
                [(2,)],
                ["vacuum_only"],
            ),
            (
                False,
                "сначала Колян пропылесось гостиную затем помой там",
                "сначала Колян пропылесось гостиную затем помой там",
                [(2,), (2,)],
                ["vacuum_only", "vacuum_and_mop"],
            ),
            (
                False,
                "сначала Колян пропылесось гостиную затем Колян помой кухню",
                "сначала Колян пропылесось гостиную затем Колян помой кухню",
                [(2,), (1,)],
                ["vacuum_only", "vacuum_and_mop"],
            ),
        )
        for index, (new_session, command, original, segments, modes) in enumerate(
            cases
        ):
            with self.subTest(command=command):
                self.payload["session"].update(new=new_session, message_id=index)
                self.payload["request"].update(
                    command=command, original_utterance=original
                )
                await self.dialogs.handle(self.payload)
                tasks = self._plan(core, self.calls[-1], self.robots)
                self.assertEqual(
                    [task.robot_entity_id for task in tasks],
                    ["vacuum.first"] * len(tasks),
                )
                self.assertEqual([task.segments for task in tasks], segments)
                self.assertEqual([task.cleaning_mode for task in tasks], modes)

    async def test_named_launch_room_reply_never_expands_unknown_room_to_floor(
        self,
    ) -> None:
        core = importlib.import_module("vacuum_voice_engine_tests.core")
        self.robots = (replace(self.robots[0], name="Колян"), self.robots[1])
        self.payload["session"].update(new=True, message_id=0)
        self.payload["request"].update(
            command="", original_utterance="Запусти навык Пылесос Колян"
        )
        await self.dialogs.handle(self.payload)
        self.payload["session"].update(new=False, message_id=1)
        self.payload["request"].update(
            command="в гостиной", original_utterance="в гостиной"
        )
        await self.dialogs.handle(self.payload)
        tasks = self._plan(core, self.calls[-1], self.robots)
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0].segments, (2,))
        self.assertEqual(tasks[0].robot_entity_id, "vacuum.first")
        self.payload["session"]["message_id"] = 2
        self.payload["request"].update(
            command="в обсерватории", original_utterance="в обсерватории"
        )
        await self.dialogs.handle(self.payload)
        with self.assertRaises(core.PlanError) as caught:
            self._plan(core, self.calls[-1], self.robots)
        self.assertEqual(caught.exception.code, "missing_action")

    async def test_empty_allowlist_is_closed(self) -> None:
        self.dialogs.user_ids = set()
        with self.assertRaises(self.module.DialogsDeniedError):
            await self.dialogs.handle(self.payload)
        self.assertEqual(self.calls, [])

    async def test_identical_message_is_dispatched_once(self) -> None:
        results = await asyncio.gather(
            self.dialogs.handle(self.payload), self.dialogs.handle(self.payload)
        )
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(results[0], results[1])

    async def test_slow_request_survives_deadline_and_retry(self) -> None:
        self.gate = asyncio.Event()
        response = await self.dialogs.handle(self.payload)
        self.assertIn("обработ", response["response"]["text"])
        await self.dialogs.handle(self.payload)
        self.assertEqual(len(self.calls), 1)
        self.gate.set()
        await asyncio.sleep(0)
        response = await self.dialogs.handle(self.payload)
        self.assertEqual(response["response"]["text"], "убери кухню")
        self.assertEqual(len(self.calls), 1)

    async def test_different_sessions_receive_their_own_response(self) -> None:
        other = deepcopy(self.payload)
        other["session"]["session_id"] = "another"
        other["request"]["command"] = "убери спальню"
        first, second = await asyncio.gather(
            self.dialogs.handle(self.payload), self.dialogs.handle(other)
        )
        self.assertEqual(first["response"]["text"], "убери кухню")
        self.assertEqual(second["response"]["text"], "убери спальню")

    async def test_same_message_with_changed_text_is_rejected(self) -> None:
        await self.dialogs.handle(self.payload)
        self.payload["request"]["command"] = "убери все"
        with self.assertRaises(self.module.DialogsDeniedError):
            await self.dialogs.handle(self.payload)
        self.assertEqual(len(self.calls), 1)


if __name__ == "__main__":
    unittest.main()
