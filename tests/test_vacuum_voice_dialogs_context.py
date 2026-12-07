# Copyright (C) 2026 alex-mextner
"""Conversation transitions retain a stable robot and a stable retry result."""

from __future__ import annotations

import asyncio
import importlib
import unittest
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from runpy import run_path
from unittest.mock import patch

load_modules = run_path(str(Path(__file__).with_name("test_vacuum_voice_engine.py")))[
    "load_modules"
]


class DialogsContextTests(unittest.IsolatedAsyncioTestCase):
    """Exercise complete launch, clarification, cancellation and replay sequences."""

    def setUp(self) -> None:
        self.core, _engine = load_modules()
        self.module = importlib.import_module("vacuum_voice_engine_tests.dialogs")
        self.calls = []
        self.scopes = []
        self.result = {}
        self.robots = (
            self.core.Robot(
                "vacuum.first",
                "Борис",
                rooms=(self.core.Room(1, "Гостиная"),),
                map_id="one",
            ),
            self.core.Robot(
                "vacuum.second",
                "Федор",
                rooms=(self.core.Room(2, "Гостиная"), self.core.Room(3, "Кладовка")),
                map_id="two",
            ),
        )

        async def command(text: str, _robots: tuple, **scope: str) -> dict:
            self.calls.append(text)
            self.scopes.append(scope)
            return {"ok": True, "message": text, **self.result}

        self.dialogs = self.module.Dialogs(
            "skill", {"owner"}, command, catalog=lambda: self.robots, timeout=1
        )

    def _plan(self, core, text, robots, index=-1) -> list:
        """Use the entity scope actually delivered beside the captured utterance."""
        scope = self.scopes[index] if self.scopes else {}
        kwargs = {
            key: value for key, value in scope.items() if key == "robot_entity_id"
        }
        return core.plan_text(text, robots, **kwargs)

    def tearDown(self) -> None:
        self.dialogs.close()

    @staticmethod
    def payload(command: str, message_id: int, *, launch: str | None = None) -> dict:
        """Build an authorized real protocol utterance, including generic launches."""
        return {
            "version": "1.0",
            "session": {
                "skill_id": "skill",
                "session_id": "session",
                "message_id": message_id,
                "new": launch is not None,
                "user": {"user_id": "owner"},
            },
            "request": {
                "type": "SimpleUtterance",
                "command": command,
                "original_utterance": command if launch is None else launch,
            },
        }

    async def test_accepted_queue_cancel_survives_the_first_robot_leaving_catalog(
        self,
    ) -> None:
        await self.dialogs.handle(
            self.payload("", 0, launch="Запусти навык Пылесос Борис")
        )
        self.result = {"status": "started", "accepted_queue_id": "a" * 32}
        await self.dialogs.handle(
            self.payload(
                "сначала Борис убери гостиную затем Федор помой кладовку затем Федор убери гостиную",
                1,
            )
        )
        self.robots = (self.robots[1],)
        self.result = {"status": "cancelled"}
        await self.dialogs.handle(self.payload("отмени очередь", 2))
        self.assertEqual(self.calls[-1], "отмени очередь")
        self.assertEqual(self.scopes[-1], {"accepted_queue_id": "a" * 32})
        self.assertEqual(self.dialogs.contexts, {})

    async def test_rejections_and_previews_do_not_replace_an_accepted_queue(
        self,
    ) -> None:
        await self.dialogs.handle(
            self.payload("", 0, launch="Запусти навык Пылесос Борис")
        )
        self.result = {"status": "started", "accepted_queue_id": "a" * 32}
        await self.dialogs.handle(self.payload("Борис убери гостиную", 1))
        self.result = {"ok": False, "status": "rejected", "accepted_queue_id": "b" * 32}
        await self.dialogs.handle(self.payload("Федор убери кладовку", 2))
        context = deepcopy(self.dialogs.contexts)
        self.result = {"status": "started", "accepted_queue_id": "c" * 32}
        await self.dialogs.handle(
            self.payload("проверь команду Федор убери гостиную", 3)
        )
        self.assertEqual(self.dialogs.contexts, context)
        self.result = {"status": "cancelled"}
        await self.dialogs.handle(self.payload("отмени очередь", 4))
        self.assertEqual(self.scopes[-1], {"accepted_queue_id": "a" * 32})

    async def test_explicit_named_cancel_ignores_the_remembered_queue_identity(
        self,
    ) -> None:
        await self.dialogs.handle(
            self.payload("", 0, launch="Запусти навык Пылесос Борис")
        )
        self.result = {"status": "started", "accepted_queue_id": "a" * 32}
        await self.dialogs.handle(self.payload("Борис убери гостиную", 1))
        self.result = {"status": "cancelled"}
        await self.dialogs.handle(self.payload("Федор отмени очередь", 2))
        self.assertEqual(self.scopes[-1], {})
        self.assertEqual(
            self.core.cancellation_target(self.calls[-1], self.robots),
            (True, "vacuum.second"),
        )

    async def test_complete_first_request_binds_its_accepted_queue(self) -> None:
        self.result = {"status": "started", "accepted_queue_id": "a" * 32}
        await self.dialogs.handle(
            self.payload("убери гостиную", 0, launch="Попроси Бориса убери гостиную")
        )
        self.result = {"status": "cancelled"}
        await self.dialogs.handle(self.payload("отмени очередь", 1))
        self.assertEqual(self.scopes[-1], {"accepted_queue_id": "a" * 32})

    async def test_old_started_result_cannot_bind_to_a_new_launch(self) -> None:
        await self.dialogs.handle(
            self.payload("", 0, launch="Запусти навык Пылесос Борис")
        )
        release, entered = asyncio.Event(), asyncio.Event()
        original_command = self.dialogs.command

        async def delayed(text: str, _robots: tuple, **scope: str) -> dict:
            self.calls.append(text)
            self.scopes.append(scope)
            entered.set()
            await release.wait()
            return {
                "ok": True,
                "message": "Принято",
                "status": "started",
                "accepted_queue_id": "a" * 32,
            }

        self.dialogs.command = delayed
        pending = asyncio.create_task(
            self.dialogs.handle(self.payload("Борис убери гостиную", 1))
        )
        await asyncio.wait_for(entered.wait(), 1)
        await self.dialogs.handle(
            self.payload("", 2, launch="Запусти навык Пылесос Федор")
        )
        release.set()
        await pending
        self.dialogs.command = original_command
        self.result = {"status": "cancelled"}
        await self.dialogs.handle(self.payload("отмени очередь", 3))
        self.assertEqual(self.scopes[-1], {"robot_entity_id": "vacuum.second"})

    async def test_late_started_result_cannot_replace_a_newer_accepted_queue(
        self,
    ) -> None:
        await self.dialogs.handle(
            self.payload("", 0, launch="Запусти навык Пылесос Борис")
        )
        release, entered = asyncio.Event(), asyncio.Event()
        original_command = self.dialogs.command

        async def started(text: str, _robots: tuple, **scope: str) -> dict:
            self.calls.append(text)
            self.scopes.append(scope)
            queue_id = "b" * 32
            if "борис" in text.casefold():
                entered.set()
                await release.wait()
                queue_id = "a" * 32
            return {
                "ok": True,
                "message": "Принято",
                "status": "started",
                "accepted_queue_id": queue_id,
            }

        self.dialogs.command = started
        pending = asyncio.create_task(
            self.dialogs.handle(self.payload("Борис убери гостиную", 1))
        )
        await asyncio.wait_for(entered.wait(), 1)
        await self.dialogs.handle(self.payload("Федор убери кладовку", 2))
        release.set()
        await pending
        self.dialogs.command = original_command
        self.result = {"status": "cancelled"}
        await self.dialogs.handle(self.payload("отмени очередь", 3))
        self.assertEqual(self.scopes[-1], {"accepted_queue_id": "b" * 32})

    async def test_explicit_reselection_after_rename_keeps_the_same_entity(
        self,
    ) -> None:
        await self.dialogs.handle(
            self.payload("", 0, launch="Запусти навык Пылесос Борис")
        )
        self.robots = (replace(self.robots[0], name="Иван"), self.robots[1])
        await self.dialogs.handle(self.payload("Иван убери гостиную", 1))
        await self.dialogs.handle(self.payload("в гостиной", 2))
        task = self._plan(self.core, self.calls[-1], self.robots)[0]
        self.assertEqual(task.robot_entity_id, "vacuum.first")
        await self.dialogs.handle(self.payload("отмени очередь", 3))
        self.assertEqual(self.scopes[-1], {"robot_entity_id": "vacuum.first"})

    async def test_whole_map_replies_infer_only_the_missing_cleaning_action(
        self,
    ) -> None:
        await self.dialogs.handle(
            self.payload("", 0, launch="Запусти навык Пылесос Борис")
        )
        expected = self.core.plan_text("Борис убери весь этаж", self.robots)[0]
        for index, text in enumerate(("весь этаж", "везде"), 1):
            with self.subTest(text=text):
                await self.dialogs.handle(self.payload(text, index))
                task = self._plan(self.core, self.calls[-1], self.robots)[0]
                self.assertEqual(task.robot_entity_id, "vacuum.first")
                self.assertEqual(task.target_type, expected.target_type)
                self.assertEqual(task.segments, ())

    async def test_unseen_older_message_cannot_replace_a_newer_selection(self) -> None:
        launch = self.payload("", 0, launch="Запусти навык Пылесос Борис")
        launch_response = await self.dialogs.handle(launch)
        await self.dialogs.handle(self.payload("Федор в гостиной", 2))
        context = deepcopy(self.dialogs.contexts)
        observation = self.dialogs.last_request
        dispatched = list(self.calls)
        with self.assertRaises(self.module.DialogsDeniedError):
            await self.dialogs.handle(self.payload("Борис убери гостиную", 1))
        self.assertEqual(self.calls, dispatched)
        self.assertEqual(self.dialogs.contexts, context)
        self.assertIs(self.dialogs.last_request, observation)
        self.assertEqual(await self.dialogs.handle(launch), launch_response)
        self.assertEqual(self.dialogs.contexts, context)
        await self.dialogs.handle(self.payload("в гостиной", 3))
        task = self._plan(self.core, self.calls[-1], self.robots)[0]
        self.assertEqual(task.robot_entity_id, "vacuum.second")

    async def test_message_order_is_scoped_to_the_authenticated_session(self) -> None:
        await self.dialogs.handle(
            self.payload("", 5, launch="Запусти навык Пылесос Федор")
        )
        other = self.payload("", 0, launch="Запусти навык Пылесос Борис")
        other["session"]["session_id"] = "other"
        await self.dialogs.handle(other)
        reply = self.payload("в гостиной", 1)
        reply["session"]["session_id"] = "other"
        await self.dialogs.handle(reply)
        task = self._plan(self.core, self.calls[-1], self.robots)[0]
        self.assertEqual(task.robot_entity_id, "vacuum.first")

    async def test_generic_direct_invocation_preserves_global_cancellation(
        self,
    ) -> None:
        await self.dialogs.handle(
            self.payload("отмени очередь", 0, launch="Попроси пылесос отмени очередь")
        )
        self.assertEqual(self.calls[-1], "отмени очередь")
        await self.dialogs.handle(self.payload("", 1, launch="Запусти навык Пылесос"))
        await self.dialogs.handle(self.payload("отмени очередь", 2))
        self.assertEqual(self.calls[-1], "отмени очередь")
        self.robots = (replace(self.robots[0], name="Пылесос"), self.robots[1])
        await self.dialogs.handle(
            self.payload("отмени очередь", 3, launch="Попроси пылесос отмени очередь")
        )
        self.assertEqual(
            self.core.cancellation_target(self.calls[-1], self.robots),
            (True, "vacuum.first"),
        )

    async def test_explicit_override_is_the_target_of_the_next_cancel(self) -> None:
        await self.dialogs.handle(
            self.payload("", 0, launch="Запусти навык Пылесос Борис")
        )
        await self.dialogs.handle(self.payload("Федор в гостиной", 1))
        task = self._plan(self.core, self.calls[-1], self.robots)[0]
        self.assertEqual(task.robot_entity_id, "vacuum.second")
        await self.dialogs.handle(self.payload("отмени очередь", 2))
        self.assertEqual(
            (self.calls[-1], self.scopes[-1]),
            ("отмени очередь", {"robot_entity_id": "vacuum.second"}),
        )
        self.assertEqual(self.dialogs.contexts, {})

    async def test_duplicate_display_names_keep_room_resolved_cancel_usable(
        self,
    ) -> None:
        self.robots = (
            replace(self.robots[0], name="Dreame", rooms=(self.core.Room(1, "Кухня"),)),
            replace(
                self.robots[1], name="Dreame", rooms=(self.core.Room(2, "Спальня"),)
            ),
        )
        await self.dialogs.handle(self.payload("", 0, launch="Запусти навык Пылесос"))
        await self.dialogs.handle(self.payload("в кухне", 1))
        task = self._plan(self.core, self.calls[-1], self.robots)[0]
        self.assertEqual(task.robot_entity_id, "vacuum.first")
        await self.dialogs.handle(self.payload("отмени очередь", 2))
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.dialogs.last_request["status"], "complete")
        self.assertEqual(self.dialogs.contexts, {})

    async def test_generic_launch_resolves_a_unique_room_and_then_scopes_cancel(
        self,
    ) -> None:
        await self.dialogs.handle(self.payload("", 0, launch="Запусти навык Пылесос"))
        await self.dialogs.handle(self.payload("в кладовке", 1))
        task = self._plan(self.core, self.calls[-1], self.robots)[0]
        self.assertEqual((task.robot_entity_id, task.segments), ("vacuum.second", (3,)))
        await self.dialogs.handle(self.payload("отмени очередь", 2))
        self.assertEqual(
            (self.calls[-1], self.scopes[-1]),
            ("отмени очередь", {"robot_entity_id": "vacuum.second"}),
        )

    async def test_generic_launch_does_not_guess_a_robot_for_a_shared_room(
        self,
    ) -> None:
        await self.dialogs.handle(self.payload("", 0, launch="Запусти навык Пылесос"))
        self.assertTrue(self.dialogs.contexts)
        await self.dialogs.handle(self.payload("в гостиной", 1))
        with self.assertRaises(self.core.PlanError) as error:
            self._plan(self.core, self.calls[-1], self.robots)
        self.assertEqual(error.exception.code, "ambiguous_robot")

    async def test_rejected_scoped_cancel_and_its_retry_cannot_become_global(
        self,
    ) -> None:
        original = self.robots
        await self.dialogs.handle(
            self.payload("", 0, launch="Запусти навык Пылесос Борис")
        )
        context = deepcopy(self.dialogs.contexts)
        self.robots = (original[1],)
        request = self.payload("отмени очередь", 1)
        first = await self.dialogs.handle(request)
        second = await self.dialogs.handle(request)
        self.assertEqual(self.calls, [])
        self.assertEqual(second, first)
        self.assertEqual(self.dialogs.contexts, context)
        self.robots = original
        self.assertEqual(await self.dialogs.handle(request), first)
        self.assertEqual(self.calls, [])
        await self.dialogs.handle(self.payload("статус", 2))
        latest = self.dialogs.last_request
        self.assertEqual(await self.dialogs.handle(request), first)
        self.assertIs(self.dialogs.last_request, latest)
        changed = deepcopy(request)
        changed["request"]["command"] = "статус"
        with self.assertRaises(self.module.DialogsDeniedError):
            await self.dialogs.handle(changed)

    async def test_named_cancel_clears_context_in_both_name_positions(self) -> None:
        for index, command in enumerate(
            ("Борис отмени очередь", "отмени очередь Бориса")
        ):
            with self.subTest(command=command):
                await self.dialogs.handle(
                    self.payload("", index * 3, launch="Запусти навык Пылесос Борис")
                )
                await self.dialogs.handle(self.payload(command, index * 3 + 1))
                self.assertEqual(self.dialogs.contexts, {})
                await self.dialogs.handle(self.payload("в гостиной", index * 3 + 2))
                self.assertEqual(self.calls[-1], "в гостиной")

    async def test_preview_cancel_and_override_preserve_context(self) -> None:
        await self.dialogs.handle(
            self.payload("", 0, launch="Запусти навык Пылесос Борис")
        )
        context = deepcopy(self.dialogs.contexts)
        for index, command in enumerate(
            (
                "проверь команду Борис отмени очередь",
                "проверь команду отмени очередь Бориса",
                "проверь команду отмени очередь",
                "проверь команду Федор убери гостиную",
            ),
            1,
        ):
            with self.subTest(command=command):
                await self.dialogs.handle(self.payload(command, index))
                self.assertTrue(self.module.voice_preview(self.calls[-1])[1])
                self.assertEqual(self.dialogs.contexts, context)

    async def test_failed_cancel_keeps_the_context_for_a_new_scoped_retry(self) -> None:
        await self.dialogs.handle(
            self.payload("", 0, launch="Запусти навык Пылесос Борис")
        )
        context = deepcopy(self.dialogs.contexts)

        async def rejected(text: str, _robots: tuple, **scope: str) -> dict:
            self.calls.append(text)
            self.scopes.append(scope)
            return {"ok": False, "code": "queue_changed", "message": "Повторите отмену"}

        self.dialogs.command = rejected
        await self.dialogs.handle(self.payload("отмени очередь", 1))
        self.assertEqual(self.dialogs.contexts, context)
        await self.dialogs.handle(self.payload("отмени очередь", 2))
        self.assertEqual(
            self.scopes,
            [{"robot_entity_id": "vacuum.first"}, {"robot_entity_id": "vacuum.first"}],
        )

    async def test_caching_preparation_refusals_keeps_the_request_limit(self) -> None:
        with patch.object(self.module, "MAX_REQUESTS", 1):
            rejected = self.payload(
                "убери гостиную", 0, launch="Попроси неизвестного робота убери гостиную"
            )
            first = await self.dialogs.handle(rejected)
            self.assertEqual(await self.dialogs.handle(rejected), first)
            await self.dialogs.handle(self.payload("убери кладовку", 1))
            self.assertEqual(self.dialogs.last_request["code"], "too_many_requests")
            self.assertEqual(len(self.dialogs.requests), 1)
            self.assertEqual(self.calls, [])

    async def test_old_cancel_completion_cannot_clear_a_new_launch(self) -> None:
        await self.dialogs.handle(
            self.payload("", 0, launch="Запусти навык Пылесос Борис")
        )
        release, entered = asyncio.Event(), asyncio.Event()

        async def delayed(text: str, _robots: tuple, **scope: str) -> dict:
            self.calls.append(text)
            self.scopes.append(scope)
            entered.set()
            await release.wait()
            return {"ok": True, "message": "Очередь отменена"}

        self.dialogs.command = delayed
        pending = asyncio.create_task(
            self.dialogs.handle(self.payload("отмени очередь", 1))
        )
        await asyncio.wait_for(entered.wait(), 1)
        await self.dialogs.handle(
            self.payload("", 2, launch="Запусти навык Пылесос Федор")
        )
        context = deepcopy(self.dialogs.contexts)
        release.set()
        await pending
        self.assertEqual(self.dialogs.contexts, context)


if __name__ == "__main__":
    unittest.main()
