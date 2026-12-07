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

        async def command(text: str, _robots: tuple) -> dict:
            self.calls.append(text)
            return {"ok": True, "message": text}

        self.dialogs = self.module.Dialogs(
            "skill", {"owner"}, command, catalog=lambda: self.robots, timeout=1
        )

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

    async def test_explicit_override_is_the_target_of_the_next_cancel(self) -> None:
        await self.dialogs.handle(
            self.payload("", 0, launch="Запусти навык Пылесос Борис")
        )
        await self.dialogs.handle(self.payload("Федор в гостиной", 1))
        task = self.core.plan_text(self.calls[-1], self.robots)[0]
        self.assertEqual(task.robot_entity_id, "vacuum.second")
        await self.dialogs.handle(self.payload("отмени очередь", 2))
        self.assertEqual(
            self.core.cancellation_target(self.calls[-1], self.robots),
            (True, "vacuum.second"),
        )
        self.assertEqual(self.dialogs.contexts, {})

    async def test_generic_launch_resolves_a_unique_room_and_then_scopes_cancel(
        self,
    ) -> None:
        await self.dialogs.handle(self.payload("", 0, launch="Запусти навык Пылесос"))
        await self.dialogs.handle(self.payload("в кладовке", 1))
        task = self.core.plan_text(self.calls[-1], self.robots)[0]
        self.assertEqual((task.robot_entity_id, task.segments), ("vacuum.second", (3,)))
        await self.dialogs.handle(self.payload("отмени очередь", 2))
        self.assertEqual(
            self.core.cancellation_target(self.calls[-1], self.robots),
            (True, "vacuum.second"),
        )

    async def test_generic_launch_does_not_guess_a_robot_for_a_shared_room(
        self,
    ) -> None:
        await self.dialogs.handle(self.payload("", 0, launch="Запусти навык Пылесос"))
        self.assertTrue(self.dialogs.contexts)
        await self.dialogs.handle(self.payload("в гостиной", 1))
        with self.assertRaises(self.core.PlanError) as error:
            self.core.plan_text(self.calls[-1], self.robots)
        self.assertEqual(error.exception.code, "ambiguous_robot")

    async def test_rejected_scoped_cancel_and_its_retry_cannot_become_global(
        self,
    ) -> None:
        original = self.robots
        await self.dialogs.handle(
            self.payload("", 0, launch="Запусти навык Пылесос Борис")
        )
        context = deepcopy(self.dialogs.contexts)
        self.robots = (replace(original[0], name="Иван"), original[1])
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

        async def rejected(text: str, _robots: tuple) -> dict:
            self.calls.append(text)
            return {"ok": False, "code": "queue_changed", "message": "Повторите отмену"}

        self.dialogs.command = rejected
        await self.dialogs.handle(self.payload("отмени очередь", 1))
        self.assertEqual(self.dialogs.contexts, context)
        await self.dialogs.handle(self.payload("отмени очередь", 2))
        self.assertEqual(
            [self.core.cancellation_target(text, self.robots) for text in self.calls],
            [(True, "vacuum.first"), (True, "vacuum.first")],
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

        async def delayed(text: str, _robots: tuple) -> dict:
            self.calls.append(text)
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
