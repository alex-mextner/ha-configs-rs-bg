# Copyright (C) 2026 alex-mextner
"""Actual planner and Engine preserve the Dialogs-owned queue across robot handoff."""

from __future__ import annotations

import asyncio
import importlib
import unittest
from dataclasses import replace
from pathlib import Path
from runpy import run_path

fixture = run_path(str(Path(__file__).with_name("test_vacuum_voice_engine.py")))


class DialogsQueueTests(unittest.IsolatedAsyncioTestCase):
    """Compose the production pure modules with an offline recording backend."""

    def setUp(self) -> None:
        self.core, engine_module = fixture["load_modules"]()
        self.module = importlib.import_module("vacuum_voice_engine_tests.dialogs")
        self.backend = fixture["FakeBackend"](self.core)
        robot = self.backend.robots[0]
        self.backend.robots = (
            replace(robot, entity_id="vacuum.first", name="Борис"),
            replace(
                robot,
                entity_id="vacuum.second",
                name="Федор",
                rooms=(self.core.Room(8, "Спальня"), self.core.Room(9, "Кладовка")),
                history_entity_id="sensor.second_history",
            ),
        )
        self.engine = engine_module.Engine(self.backend)
        self.scopes = []

        async def command(text: str, robots: tuple, **scope: str) -> dict:
            self.scopes.append(dict(scope))
            command, preview = self.module.voice_preview(text)
            cancelling, explicit = self.core.cancellation_target(command, robots)
            if cancelling and not preview:
                return await self.engine.cancel_and_wait(
                    explicit or scope.get("robot_entity_id"),
                    accepted_queue_id=None
                    if explicit
                    else scope.get("accepted_queue_id"),
                )
            tasks = self.core.plan_text(
                command, robots, robot_entity_id=scope.get("robot_entity_id")
            )
            return await self.engine.submit(tasks, dry_run=preview)

        self.dialogs = self.module.Dialogs(
            "skill", {"owner"}, command, catalog=self.backend.catalog, timeout=1
        )

    def tearDown(self) -> None:
        self.dialogs.close()
        self.engine.close()

    @staticmethod
    def payload(command: str, message_id: int, *, launch=False) -> dict:
        """Use one authorized session with ordered message identifiers."""
        return {
            "version": "1.0",
            "session": {
                "skill_id": "skill",
                "session_id": "session",
                "message_id": message_id,
                "new": launch,
                "user": {"user_id": "owner"},
            },
            "request": {
                "type": "SimpleUtterance",
                "command": command,
                "original_utterance": "Запусти навык Пылесос Борис"
                if launch
                else command,
            },
        }

    async def _start_owned_queue(self, text="Борис убери кухню") -> str:
        await self.dialogs.handle(self.payload("", 0, launch=True))
        await self.dialogs.handle(self.payload(text, 1))
        self.assertEqual(self.dialogs.last_request["status"], "complete")
        return self.engine.snapshot()["accepted_queue_id"]

    async def test_cancel_after_first_robot_finishes_prevents_third_dispatch(
        self,
    ) -> None:
        queue_id = await self._start_owned_queue(
            "сначала Борис убери кухню затем Федор помой спальню затем Федор убери кладовку"
        )
        first_started = self.engine.started_at
        await self.engine.task_event(
            "vacuum.first",
            {
                "completed": False,
                "status": "SEGMENT_CLEANING",
                "cleaning_mode": "SWEEPING",
                "active_segments": [1],
            },
        )
        await self.engine.task_event("vacuum.first", {"completed": True})
        await self.engine.history_event(
            "vacuum.first", {"new": {"timestamp": first_started, "completed": True}}
        )
        self.assertEqual(
            [task.robot_entity_id for task in self.backend.calls],
            ["vacuum.first", "vacuum.second"],
        )
        self.assertEqual(self.engine.snapshot()["accepted_queue_id"], queue_id)
        second_started = self.engine.started_at
        await self.dialogs.handle(self.payload("отмени очередь", 2))
        self.assertEqual(self.scopes[-1], {"accepted_queue_id": queue_id})
        self.assertEqual(self.engine.tasks, [])
        await self.engine.task_event("vacuum.second", {"completed": True})
        await self.engine.history_event(
            "vacuum.second", {"new": {"timestamp": second_started, "completed": True}}
        )
        self.assertEqual(len(self.backend.calls), 2)

    async def test_remembered_queue_cannot_cancel_a_replacement(self) -> None:
        queue_id = await self._start_owned_queue()
        await self.engine.cancel_and_wait(accepted_queue_id=queue_id)
        tasks = self.core.plan_text("Федор убери спальню", self.backend.robots)
        replacement = await self.engine.submit(tasks, dry_run=False)
        self.assertTrue(replacement["ok"], replacement)
        self.assertNotEqual(replacement["accepted_queue_id"], queue_id)
        before = self.engine.snapshot()
        request = self.payload("отмени очередь", 2)
        first = await self.dialogs.handle(request)
        self.assertEqual(self.dialogs.last_request["status"], "rejected")
        self.assertEqual(self.scopes[-1], {"accepted_queue_id": queue_id})
        self.assertEqual(self.engine.snapshot(), before)
        calls = len(self.scopes)
        self.assertEqual(await self.dialogs.handle(request), first)
        self.assertEqual(len(self.scopes), calls)
        self.assertEqual(self.engine.snapshot(), before)

    async def test_terminal_identity_does_not_cancel_pending_replacement(self) -> None:
        queue_id = await self._start_owned_queue()
        await self.engine.cancel_and_wait(accepted_queue_id=queue_id)
        entered, release = asyncio.Event(), asyncio.Event()

        async def authorize(_tasks, context) -> None:
            if context == "replacement":
                entered.set()
                await release.wait()

        self.backend.authorize = authorize
        tasks = self.core.plan_text("Федор убери спальню", self.backend.robots)
        pending = asyncio.create_task(
            self.engine.submit(tasks, dry_run=False, context="replacement")
        )
        try:
            await asyncio.wait_for(entered.wait(), 1)
            await self.dialogs.handle(self.payload("отмени очередь", 2))
            self.assertEqual(self.scopes[-1], {"accepted_queue_id": queue_id})
        finally:
            release.set()
        result = await pending
        self.assertTrue(result["ok"], result)
        self.assertNotEqual(result["accepted_queue_id"], queue_id)
        self.assertEqual(self.engine.current.robot_entity_id, "vacuum.second")


if __name__ == "__main__":
    unittest.main()
