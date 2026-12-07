# Copyright (C) 2026 alex-mextner
"""Actual planner and Engine preserve the Dialogs-owned queue across robot handoff."""

from __future__ import annotations

import ast
import asyncio
import importlib
import time
import unittest
from dataclasses import replace
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

fixture = run_path(str(Path(__file__).with_name("test_vacuum_voice_engine.py")))


def load_voice_router(core, dialogs, engine) -> type:
    """Load the production voice boundary without importing Home Assistant."""
    path = Path(__file__).parents[1] / "custom_components/vacuum_voice/__init__.py"
    router = next(
        node
        for node in ast.parse(path.read_text()).body
        if isinstance(node, ast.ClassDef) and node.name == "Router"
    )
    module = ast.parse(
        "from __future__ import annotations\nclass VoiceRouter:\n    pass\n"
    )
    module.body[1].body = [
        node
        for node in router.body
        if isinstance(node, ast.AsyncFunctionDef)
        and node.name in {"voice", "_voice_control", "command"}
    ]
    namespace = {
        **{
            name: value
            for name, value in vars(core).items()
            if not name.startswith("__")
        },
        "voice_preview": dialogs.voice_preview,
        "rejected": engine.rejected,
    }
    with TemporaryDirectory(prefix="vacuum-voice-router-") as directory:
        module_path = Path(directory) / "voice_router.py"
        module_path.write_text(ast.unparse(module))
        return run_path(str(module_path), init_globals=namespace)["VoiceRouter"]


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

        router = load_voice_router(self.core, self.module, engine_module)()
        router.engine, router.backend = self.engine, self.backend

        async def command(text: str, robots: tuple, **scope: str) -> dict:
            self.scopes.append(dict(scope))
            return await router.voice(text, robots, **scope)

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

    async def _start_replacement(self) -> dict:
        tasks = self.core.plan_text(
            "Федор убери спальню затем Федор помой кладовку", self.backend.robots
        )
        result = await self.engine.submit(tasks, dry_run=False)
        self.assertTrue(result["ok"], result)
        self.assertEqual(len(self.engine.tasks), 2)
        return self.engine.snapshot()

    async def _assert_lost_scope_refused(self, message_id: int) -> None:
        before = self.engine.snapshot()
        callback_count = len(self.scopes)
        request = self.payload("отмени очередь", message_id)
        first = await self.dialogs.handle(request)
        self.assertEqual(self.dialogs.last_request["status"], "rejected")
        self.assertEqual(self.engine.snapshot(), before)
        self.assertEqual(len(self.scopes), callback_count)
        self.assertEqual(await self.dialogs.handle(request), first)
        self.assertEqual(self.engine.snapshot(), before)
        self.assertEqual(len(self.scopes), callback_count)

    async def _after_successful_cancel(self, *, intervening_status: bool) -> None:
        await self._start_owned_queue()
        await self.dialogs.handle(self.payload("отмени очередь", 2))
        self.assertEqual(self.dialogs.contexts, {})
        await self._start_replacement()
        message_id = 3
        if intervening_status:
            await self.dialogs.handle(self.payload("статус", message_id))
            self.assertEqual(self.dialogs.last_request["status"], "complete")
            message_id += 1
        await self._assert_lost_scope_refused(message_id)

    async def test_cancelled_session_cannot_cancel_a_replacement(self) -> None:
        await self._after_successful_cancel(intervening_status=False)

    async def test_status_after_cancel_does_not_restore_global_scope(self) -> None:
        await self._after_successful_cancel(intervening_status=True)

    async def _after_expiry(self, *, status_around_expiry: bool) -> None:
        clock = [1000.0]
        local_time = SimpleNamespace(
            monotonic=lambda: clock[0], strftime=time.strftime, gmtime=time.gmtime
        )
        with patch.object(self.module, "time", local_time):
            old = await self._start_owned_queue()
            await self.engine.cancel_and_wait(accepted_queue_id=old)
            before = await self._start_replacement()
            clock[0] = 1299.0
            message_id = 2
            if status_around_expiry:
                await self.dialogs.handle(self.payload("статус", message_id))
                self.assertEqual(self.dialogs.last_request["status"], "complete")
                message_id += 1
            await self.dialogs.handle(self.payload("отмени очередь", message_id))
            self.assertEqual(self.dialogs.last_request["status"], "rejected")
            self.assertEqual(self.scopes[-1], {"accepted_queue_id": old})
            self.assertEqual(self.engine.snapshot(), before)
            message_id += 1
            clock[0] = 1301.0
            if status_around_expiry:
                await self.dialogs.handle(self.payload("статус", message_id))
                self.assertEqual(self.dialogs.last_request["status"], "complete")
                message_id += 1
            await self._assert_lost_scope_refused(message_id)

    async def test_expired_session_cannot_cancel_a_replacement(self) -> None:
        await self._after_expiry(status_around_expiry=False)

    async def test_status_around_expiry_does_not_restore_global_scope(self) -> None:
        await self._after_expiry(status_around_expiry=True)

    async def test_fresh_generic_invocation_retains_global_cancel(self) -> None:
        await self._start_owned_queue()
        await self.dialogs.handle(self.payload("отмени очередь", 2))
        await self._start_replacement()
        request = self.payload("отмени очередь", 0, launch=True)
        request["session"]["session_id"] = "new-global-session"
        request["request"]["original_utterance"] = "Попроси пылесос отмени очередь"
        await self.dialogs.handle(request)
        self.assertEqual(self.dialogs.last_request["status"], "complete")
        self.assertEqual(self.scopes[-1], {})
        self.assertEqual(self.engine.status, "cancelled")
        self.assertEqual(self.engine.tasks, [])

    async def test_expired_session_can_explicitly_name_the_replacement_robot(
        self,
    ) -> None:
        clock = [1000.0]
        local_time = SimpleNamespace(
            monotonic=lambda: clock[0], strftime=time.strftime, gmtime=time.gmtime
        )
        with patch.object(self.module, "time", local_time):
            old = await self._start_owned_queue()
            await self.engine.cancel_and_wait(accepted_queue_id=old)
            await self._start_replacement()
            clock[0] = 1301.0
            await self.dialogs.handle(self.payload("Федор отмени очередь", 2))
            self.assertEqual(self.dialogs.last_request["status"], "complete")
            self.assertEqual(self.engine.status, "cancelled")
            self.assertEqual(self.engine.tasks, [])

    async def _expired_replacement(self) -> dict:
        clock = [1000.0]
        local_time = SimpleNamespace(
            monotonic=lambda: clock[0], strftime=time.strftime, gmtime=time.gmtime
        )
        clock_patch = patch.object(self.module, "time", local_time)
        clock_patch.start()
        self.addCleanup(clock_patch.stop)
        old = await self._start_owned_queue()
        await self.engine.cancel_and_wait(accepted_queue_id=old)
        before = await self._start_replacement()
        clock[0] = 1301.0
        return before

    async def test_greeting_then_explicit_generic_cancel_keeps_global_intent(
        self,
    ) -> None:
        greeting = self.payload("", 0, launch=True)
        greeting["request"]["original_utterance"] = ""
        await self.dialogs.handle(greeting)
        await self._start_replacement()
        request = self.payload("отмени очередь", 1)
        request["request"]["original_utterance"] = "Попроси пылесос отмени очередь"
        await self.dialogs.handle(request)
        self.assertEqual(self.scopes[-1], {})
        self.assertEqual(self.engine.status, "cancelled")

    async def test_explicit_global_after_expiry_is_one_request_only(self) -> None:
        await self._expired_replacement()
        request = self.payload("отмени очередь", 2)
        request["request"]["original_utterance"] = "Попроси пылесос отмени очередь"
        first = await self.dialogs.handle(request)
        self.assertEqual(self.dialogs.last_request["status"], "complete")
        self.assertEqual(self.scopes[-1], {})
        self.assertEqual(self.engine.status, "cancelled")
        before = await self._start_replacement()
        callback_count = len(self.scopes)
        self.assertEqual(await self.dialogs.handle(request), first)
        self.assertEqual(len(self.scopes), callback_count)
        self.assertEqual(self.engine.snapshot(), before)
        changed = self.payload("отмени очередь", 2)
        with self.assertRaises(self.module.DialogsDeniedError):
            await self.dialogs.handle(changed)
        await self._assert_lost_scope_refused(3)

    async def test_mismatched_original_does_not_grant_global_cancel(self) -> None:
        before = await self._expired_replacement()
        callback_count = len(self.scopes)
        request = self.payload("отмени очередь", 2)
        request["request"]["original_utterance"] = "Попроси пылесос покажи статус"
        first = await self.dialogs.handle(request)
        self.assertEqual(self.dialogs.last_request["status"], "rejected")
        self.assertEqual(self.engine.snapshot(), before)
        self.assertEqual(len(self.scopes), callback_count)
        self.assertEqual(await self.dialogs.handle(request), first)
        self.assertEqual(len(self.scopes), callback_count)

    async def test_named_current_cancel_has_priority_over_generic_original(
        self,
    ) -> None:
        before = await self._expired_replacement()
        request = self.payload("Борис отмени очередь", 2)
        request["request"]["original_utterance"] = (
            "Попроси пылесос Борис отмени очередь"
        )
        await self.dialogs.handle(request)
        self.assertEqual(self.engine.snapshot(), before)

    async def test_floor_current_cancel_has_priority_over_generic_original(
        self,
    ) -> None:
        self.backend.robots = (
            replace(self.backend.robots[0], floor="Первый этаж"),
            replace(self.backend.robots[1], floor="Второй этаж"),
        )
        before = await self._expired_replacement()
        request = self.payload("отмени очередь на первом этаже", 2)
        request["request"]["original_utterance"] = (
            "Попроси пылесос отмени очередь на первом этаже"
        )
        await self.dialogs.handle(request)
        self.assertEqual(self.engine.snapshot(), before)

    async def test_catalog_robot_in_original_is_not_generic_global_intent(self) -> None:
        before = await self._expired_replacement()
        self.backend.robots = (
            replace(self.backend.robots[0], name="Пылесос"),
            self.backend.robots[1],
        )
        request = self.payload("отмени очередь", 2)
        request["request"]["original_utterance"] = "Попроси пылесос отмени очередь"
        await self.dialogs.handle(request)
        self.assertEqual(self.engine.snapshot(), before)

    async def test_preview_in_original_never_grants_global_cancel(self) -> None:
        before = await self._expired_replacement()
        request = self.payload("отмени очередь", 2)
        request["request"]["original_utterance"] = (
            "Попроси пылесос проверь команду отмени очередь"
        )
        await self.dialogs.handle(request)
        self.assertEqual(self.engine.snapshot(), before)
        await self._assert_lost_scope_refused(3)

    async def _assert_non_generic_original_refused(self, original: str) -> None:
        before = await self._expired_replacement()
        callback_count = len(self.scopes)
        request = self.payload("отмени очередь", 2)
        request["request"]["original_utterance"] = original
        first = await self.dialogs.handle(request)
        self.assertEqual(self.dialogs.last_request["status"], "rejected")
        self.assertEqual(self.engine.snapshot(), before)
        self.assertEqual(len(self.scopes), callback_count)
        self.assertEqual(await self.dialogs.handle(request), first)
        self.assertEqual(len(self.scopes), callback_count)

    async def test_polite_original_is_not_a_generic_invocation(self) -> None:
        await self._assert_non_generic_original_refused("пожалуйста отмени очередь")

    async def test_unknown_original_selector_is_not_generic(self) -> None:
        await self._assert_non_generic_original_refused(
            "Попроси неизвестного отмени очередь"
        )

    async def test_empty_original_selector_is_not_generic(self) -> None:
        await self._assert_non_generic_original_refused("Попроси отмени очередь")

    async def test_assistant_name_alone_is_not_generic(self) -> None:
        await self._assert_non_generic_original_refused("Алиса отмени очередь")

    async def test_full_literal_command_is_not_reinterpreted_as_metadata(self) -> None:
        before = await self._expired_replacement()
        callback_count = len(self.scopes)
        request = self.payload("Попроси пылесос отмени очередь", 2)
        await self.dialogs.handle(request)
        self.assertEqual(self.dialogs.last_request["status"], "rejected")
        self.assertEqual(self.engine.snapshot(), before)
        self.assertEqual(len(self.scopes), callback_count)


if __name__ == "__main__":
    unittest.main()
