# Copyright (C) 2026 alex-mextner
"""Behavioral checks for atomic dispatch and evidence-based queue ownership."""

from __future__ import annotations

import asyncio
import importlib.util
import sys
import time
import types
import unittest
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load_modules() -> tuple[Any, Any]:
    """Load the pure modules independently of Home Assistant."""
    package = "vacuum_voice_engine_tests"
    if package not in sys.modules:
        module = types.ModuleType(package)
        module.__path__ = [str(ROOT / "custom_components/vacuum_voice")]
        module.__spec__ = importlib.util.spec_from_file_location(
            package,
            ROOT / "custom_components/vacuum_voice/__init__.py",
            submodule_search_locations=module.__path__,
        )
        sys.modules[package] = module
    loaded = []
    for name in ("core", "engine"):
        path = ROOT / "custom_components/vacuum_voice" / f"{name}.py"
        if not path.exists():
            message = f"The {name} module has not been implemented"
            raise AssertionError(message)
        spec = importlib.util.spec_from_file_location(f"{package}.{name}", path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        loaded.append(module)
    return tuple(loaded)


class FakeBackend:
    """A service boundary that records mutations and allows rejection."""

    def __init__(self, core: Any) -> None:
        self.core = core
        self.robots = (
            core.Robot(
                "vacuum.test",
                "Борис",
                rooms=(core.Room(1, "Кухня"),),
                map_id="map-a",
                history_entity_id="sensor.history",
                ready=True,
            ),
        )
        self.calls = []
        self.fail = False
        self.idle = True
        self.controls_ready = True
        self.records = {}
        self.pause = None
        self.unexpected_error = None
        self.contexts = []

    def catalog(self) -> tuple[Any, ...]:
        return self.robots

    def preflight(self, task: Any) -> None:
        if task.map_id != self.robots[0].map_id or not self.robots[0].ready:
            msg = "stale_map"
            raise self.core.PlanError(msg, "Карта изменилась.")

    async def authorize(self, _tasks: Any, _context: Any) -> None:
        return

    async def dispatch(self, task: Any, valid: Any, *, context: Any = None) -> None:
        if self.pause:
            await self.pause.wait()
        if not valid():
            msg = "cancelled"
            raise self.core.PlanError(msg, "Очередь отменена.")
        if self.fail:
            msg = "service_failed"
            raise self.core.PlanError(msg, "Робот отклонил команду.")
        if self.unexpected_error:
            raise self.unexpected_error
        self.calls.append(task)
        self.contexts.append(context)

    def is_idle(self, _entity_id: str, *, require_controls: bool = True) -> bool:
        return self.idle and (self.controls_ready or not require_controls)

    def history(self, _entity_id: str) -> dict[str, Any]:
        return self.records


class EngineTests(unittest.IsolatedAsyncioTestCase):
    """A job requires its own start and positive fresh history before advancing."""

    def setUp(self) -> None:
        self.core, self.module = load_modules()
        self.backend = FakeBackend(self.core)
        self.engine = self.module.Engine(self.backend)
        self.tasks = self.core.plan_text(
            "сначала Борис пропылесось кухню затем помой там", self.backend.robots
        )

    def tearDown(self) -> None:
        self.engine.close()

    async def test_dry_run_validates_every_step_without_mutation(self) -> None:
        result = await self.engine.submit(self.tasks, dry_run=True)
        self.assertEqual(result["status"], "planned")
        self.assertEqual(self.backend.calls, [])
        stale = replace(self.tasks[-1], map_id="other")
        result = await self.engine.submit([self.tasks[0], stale], dry_run=False)
        self.assertFalse(result["ok"])
        self.assertEqual(self.backend.calls, [])

    async def _finish_first_owned_job(self, *, confirmed: bool = True) -> None:
        await self.engine.task_event(
            "vacuum.test",
            {
                "completed": False,
                "status": "SEGMENT_CLEANING",
                "cleaning_mode": "SWEEPING",
                "active_segments": [1],
            },
        )
        await self.engine.task_event("vacuum.test", {"completed": True})
        if confirmed:
            await self.engine.history_event(
                "vacuum.test",
                {"new": {"timestamp": self.engine.started_at, "completed": True}},
            )

    async def test_terminal_snapshot_retains_owner_without_pending_tasks(self) -> None:
        for terminal in ("halted", "cancelled", "unconfirmed", "completed"):
            with self.subTest(terminal=terminal):
                self.engine.close()
                self.backend = FakeBackend(self.core)
                if terminal == "unconfirmed":
                    self.backend.robots = (
                        replace(self.backend.robots[0], history_entity_id=None),
                    )
                self.engine = self.module.Engine(self.backend)
                self.assertIsNone(self.engine.snapshot()["queue_robot_entity_id"])
                await self.engine.submit(self.tasks[:1], dry_run=False)
                if terminal == "halted":
                    await self.engine.robot_state("vacuum.test", "error")
                elif terminal == "cancelled":
                    await self.engine.cancel_and_wait("vacuum.test")
                else:
                    await self._finish_first_owned_job(
                        confirmed=terminal == "completed"
                    )
                snapshot = self.engine.snapshot()
                self.assertEqual(snapshot["queue"], [])
                self.assertEqual(snapshot["queue_robot_entity_id"], "vacuum.test")
                expected = "halted" if terminal == "cancelled" else terminal
                self.assertEqual(snapshot["queue_status"], expected)
                self.backend.robots += (
                    replace(self.backend.robots[0], entity_id="vacuum.other"),
                )
                other = [replace(self.tasks[0], robot_entity_id="vacuum.other")]
                await self.engine.submit(other, dry_run=True)
                self.assertEqual(self.engine.snapshot(), snapshot)
                await self.engine.submit(
                    [replace(other[0], map_id="stale")], dry_run=False
                )
                self.assertEqual(self.engine.snapshot(), snapshot)
                result = await self.engine.submit(other, dry_run=False)
                self.assertTrue(result["ok"], result)
                self.assertEqual(
                    self.engine.snapshot()["queue_robot_entity_id"], "vacuum.other"
                )

    async def test_queue_snapshot_owner_follows_the_current_robot(self) -> None:
        self.backend.robots += (
            replace(self.backend.robots[0], entity_id="vacuum.other"),
        )
        tasks = [self.tasks[0], replace(self.tasks[1], robot_entity_id="vacuum.other")]
        await self.engine.submit(tasks, dry_run=False)
        self.assertEqual(self.engine.snapshot()["queue_robot_entity_id"], "vacuum.test")
        await self._finish_first_owned_job()
        self.assertEqual(
            self.engine.snapshot()["queue_robot_entity_id"], "vacuum.other"
        )
        await self.engine.robot_state("vacuum.other", "error")
        self.assertEqual(self.engine.snapshot()["queue"], [])
        self.assertEqual(
            self.engine.snapshot()["queue_robot_entity_id"], "vacuum.other"
        )

    async def test_dispatch_rejection_never_reports_success(self) -> None:
        self.backend.fail = True
        result = await self.engine.submit(self.tasks, dry_run=False)
        self.assertFalse(result["ok"])
        self.assertEqual(self.engine.status, "halted")
        self.assertEqual(self.backend.calls, [])

    async def test_caller_cancellation_does_not_abandon_owned_dispatch(self) -> None:
        self.backend.pause = asyncio.Event()
        request = asyncio.create_task(self.engine.submit(self.tasks, dry_run=False))
        await asyncio.sleep(0)
        request.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await request
        self.assertEqual(self.engine.status, "dispatching")
        busy = await self.engine.submit(self.tasks, dry_run=False)
        self.assertFalse(busy["ok"])
        self.backend.pause.set()
        await asyncio.sleep(0)
        self.assertEqual(len(self.backend.calls), 1)
        self.assertEqual(self.engine.status, "starting")

    async def test_dispatch_deadline_survives_ack_and_preserves_unsettled_ownership(
        self,
    ) -> None:
        for acknowledged in (False, True):
            with self.subTest(acknowledged=acknowledged):
                self.engine.close()
                self.backend = FakeBackend(self.core)
                self.engine = self.module.Engine(self.backend)
                entered, release, settled = (
                    asyncio.Event(),
                    asyncio.Event(),
                    asyncio.Event(),
                )

                async def held_dispatch(
                    task: Any,
                    valid: Any,
                    *,
                    context: Any = None,
                    signals: tuple[asyncio.Event, ...] = (entered, release, settled),
                ) -> None:
                    entered, release, settled = signals
                    self.assertTrue(valid())
                    self.backend.calls.append(task)
                    self.backend.contexts.append(context)
                    entered.set()
                    try:
                        await release.wait()
                    finally:
                        settled.set()

                self.backend.dispatch = held_dispatch
                packet = {
                    "completed": False,
                    "status": "SEGMENT_CLEANING",
                    "cleaning_mode": "SWEEPING",
                    "active_segments": [1],
                }
                with patch.object(self.module, "START_TIMEOUT", 0.2):
                    request = asyncio.create_task(
                        self.engine.submit(self.tasks, dry_run=False)
                    )
                    try:
                        await asyncio.wait_for(entered.wait(), 1)
                        if acknowledged:
                            await self.engine.task_event("vacuum.test", packet)
                            self.assertTrue(self.engine.started)
                            self.assertEqual(self.engine.status, "running")
                        done, _ = await asyncio.wait({request}, timeout=2)
                        self.assertIn(
                            request,
                            done,
                            "A pending service outlived its dispatch deadline",
                        )
                        response = await request
                        self.assertFalse(response["ok"], response)
                        self.assertEqual(self.engine.status, "halted")
                        self.assertFalse(self.engine._command_lock.locked())
                        self.assertFalse(
                            settled.is_set(), "Timeout cancelled the physical service"
                        )
                        busy = await self.engine.submit(self.tasks, dry_run=False)
                        self.assertEqual(busy["code"], "busy")
                        await self.engine.task_event("vacuum.test", packet)
                        self.assertEqual(self.engine.status, "halted")
                        self.assertEqual(len(self.backend.calls), 1)
                    finally:
                        release.set()
                        await request
                        await asyncio.wait_for(settled.wait(), 1)
                self.assertEqual(self.engine.status, "halted")
                self.assertEqual(len(self.backend.calls), 1)
                self.assertFalse(self.engine._robot_locks["vacuum.test"].locked())

    async def test_caller_cancellation_keeps_the_dispatch_deadline(self) -> None:
        for acknowledged in (False, True):
            with self.subTest(acknowledged=acknowledged):
                self.engine.close()
                self.backend = FakeBackend(self.core)
                self.engine = self.module.Engine(self.backend)
                entered, release, settled, halted = (asyncio.Event() for _ in range(4))

                def observe_halt(signal: asyncio.Event = halted) -> None:
                    if self.engine.status == "halted":
                        signal.set()

                async def held_dispatch(
                    task: Any,
                    valid: Any,
                    *,
                    context: Any = None,
                    signals: tuple[asyncio.Event, ...] = (entered, release, settled),
                ) -> None:
                    entered, release, settled = signals
                    self.assertTrue(valid())
                    self.backend.calls.append(task)
                    self.backend.contexts.append(context)
                    entered.set()
                    try:
                        await release.wait()
                    finally:
                        settled.set()

                self.engine.changed = observe_halt
                self.backend.dispatch = held_dispatch
                with patch.object(self.module, "START_TIMEOUT", 0.2):
                    request = asyncio.create_task(
                        self.engine.submit(self.tasks, dry_run=False)
                    )
                    deadline = asyncio.create_task(halted.wait())
                    try:
                        await asyncio.wait_for(entered.wait(), 2)
                        if acknowledged:
                            await self.engine.task_event(
                                "vacuum.test",
                                {
                                    "completed": False,
                                    "status": "SEGMENT_CLEANING",
                                    "cleaning_mode": "SWEEPING",
                                    "active_segments": [1],
                                },
                            )
                            self.assertEqual(self.engine.status, "running")
                        request.cancel()
                        with self.assertRaises(asyncio.CancelledError):
                            await request
                        done, _ = await asyncio.wait({deadline}, timeout=2)
                        self.assertIn(
                            deadline,
                            done,
                            "Caller cancellation removed the dispatch deadline",
                        )
                        self.assertEqual(self.engine.status, "halted")
                        self.assertFalse(self.engine._command_lock.locked())
                        self.assertFalse(settled.is_set())
                        busy = await self.engine.submit(self.tasks, dry_run=False)
                        self.assertEqual(busy["code"], "busy")
                    finally:
                        release.set()
                        await asyncio.wait_for(settled.wait(), 2)
                        deadline.cancel()
                        await asyncio.gather(request, deadline, return_exceptions=True)
                self.assertEqual(self.engine.status, "halted")
                self.assertEqual(len(self.backend.calls), 1)
                self.assertFalse(self.engine._robot_locks["vacuum.test"].locked())

    async def test_unexpected_dispatch_failure_halts_without_false_success(
        self,
    ) -> None:
        self.backend.unexpected_error = ValueError("backend schema rejected")
        response = await self.engine.submit(self.tasks, dry_run=False)
        self.assertFalse(response["ok"])
        self.assertEqual(self.engine.status, "halted")
        self.assertEqual(self.backend.calls, [])

    async def test_single_job_without_history_ends_unconfirmed(self) -> None:
        self.backend.robots = (replace(self.backend.robots[0], history_entity_id=None),)
        await self.engine.submit(self.tasks[:1], dry_run=False)
        await self.engine.task_event(
            "vacuum.test",
            {
                "completed": False,
                "status": "SEGMENT_CLEANING",
                "cleaning_mode": "SWEEPING",
                "active_segments": [1],
            },
        )
        await self.engine.task_event("vacuum.test", {"completed": True})
        self.assertEqual(self.engine.status, "unconfirmed")
        self.assertIsNone(self.engine.current)
        self.assertEqual(len(self.backend.calls), 1)

    async def test_authorization_context_survives_queue_advance(self) -> None:
        context = object()
        await self.engine.submit(self.tasks, dry_run=False, context=context)
        await self.engine.task_event(
            "vacuum.test",
            {
                "completed": False,
                "status": "SEGMENT_CLEANING",
                "cleaning_mode": "SWEEPING",
                "active_segments": [1],
            },
        )
        await self.engine.task_event("vacuum.test", {"completed": True})
        await self.engine.history_event(
            "vacuum.test", {"new": {"timestamp": time.time(), "completed": True}}
        )
        self.assertEqual(self.backend.contexts, [context, context])

    async def test_old_completion_cannot_advance_before_dispatch_child_runs(
        self,
    ) -> None:
        await self.engine.submit(self.tasks[:1], dry_run=False)
        await self.engine.task_event(
            "vacuum.test",
            {
                "completed": False,
                "status": "SEGMENT_CLEANING",
                "cleaning_mode": "SWEEPING",
                "active_segments": [1],
            },
        )
        await self.engine.task_event("vacuum.test", {"completed": True})
        old_history = {"old": {"timestamp": self.engine.started_at, "completed": True}}
        await self.engine.history_event("vacuum.test", old_history)
        self.assertEqual(self.engine.status, "completed")
        self.backend.records = old_history
        scheduled = []

        def history_already_queued() -> None:
            if self.engine.status == "dispatching" and not scheduled:
                scheduled.append(
                    asyncio.create_task(
                        self.engine.history_event("vacuum.test", old_history)
                    )
                )

        self.engine.changed = history_already_queued
        await self.engine.submit(self.tasks, dry_run=False)
        await asyncio.gather(*scheduled)
        self.assertEqual(len(self.backend.calls), 2)  # Previous job and new first step.
        self.assertEqual(self.engine.index, 0)
        self.assertEqual(self.backend.calls[-1].cleaning_mode, "vacuum_only")

    async def test_empty_cancel_invalidates_submit_waiting_for_authorization(
        self,
    ) -> None:
        entered, release = asyncio.Event(), asyncio.Event()

        async def authorize(_tasks: Any, _context: Any) -> None:
            if not entered.is_set():
                entered.set()
                await release.wait()

        self.backend.authorize = authorize
        request = asyncio.create_task(self.engine.submit(self.tasks, dry_run=False))
        await asyncio.wait_for(entered.wait(), 1)
        await self.engine.cancel_and_wait()
        release.set()
        response = await request
        self.assertFalse(response["ok"])
        self.assertEqual(response["code"], "cancelled")
        self.assertEqual(self.backend.calls, [])

    async def test_named_cancel_preserves_another_robots_pending_submit(self) -> None:
        entered, release = asyncio.Event(), asyncio.Event()

        async def authorize(_tasks: Any, _context: Any) -> None:
            if not entered.is_set():
                entered.set()
                await release.wait()

        self.backend.authorize = authorize
        request = asyncio.create_task(self.engine.submit(self.tasks, dry_run=False))
        await asyncio.wait_for(entered.wait(), 1)
        response = await self.engine.cancel_and_wait("vacuum.other")
        release.set()
        submitted = await request
        self.assertTrue(response["ok"])
        self.assertTrue(submitted["ok"], submitted)
        self.assertEqual(len(self.backend.calls), 1)

    async def test_stale_named_cancel_preserves_a_new_other_robot_queue(self) -> None:
        self.backend.robots += (
            replace(self.backend.robots[0], entity_id="vacuum.other", name="Федор"),
        )
        await self.engine.submit(self.tasks, dry_run=False)
        self.engine.cancel("vacuum.test")
        other = [replace(task, robot_entity_id="vacuum.other") for task in self.tasks]
        accepted = await self.engine.submit(other, dry_run=False)
        self.assertTrue(accepted["ok"], accepted)
        before = self.engine.snapshot()
        generation = self.engine.generation
        dispatched = list(self.backend.calls)
        result = await self.engine.cancel_and_wait("vacuum.test")
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.engine.snapshot(), before)
        self.assertEqual(self.engine.generation, generation)
        self.assertEqual(self.backend.calls, dispatched)
        global_result = await self.engine.cancel_and_wait()
        self.assertEqual(global_result["status"], "cancelled")
        self.assertEqual(self.engine.tasks, [])
        self.assertEqual(self.backend.calls, dispatched)

    async def test_cancel_rechecks_queue_after_awaiting_authorization(self) -> None:
        self.backend.robots += (
            replace(self.backend.robots[0], entity_id="vacuum.other", name="Федор"),
        )
        for replacement in ("vacuum.other", "vacuum.test"):
            with self.subTest(replacement=replacement):
                self.engine.close()
                self.engine = self.module.Engine(self.backend)
                entered, release = asyncio.Event(), asyncio.Event()

                async def authorize(
                    _tasks: Any,
                    context: Any,
                    *,
                    entered: asyncio.Event = entered,
                    release: asyncio.Event = release,
                ) -> None:
                    if context == "delayed_cancel":
                        entered.set()
                        await release.wait()

                self.backend.authorize = authorize
                await self.engine.submit(self.tasks, dry_run=False)
                pending = asyncio.create_task(
                    self.engine.cancel_and_wait("vacuum.test", context="delayed_cancel")
                )
                await asyncio.wait_for(entered.wait(), 1)
                self.engine.cancel("vacuum.test")
                next_tasks = [
                    replace(task, robot_entity_id=replacement) for task in self.tasks
                ]
                accepted = await self.engine.submit(next_tasks, dry_run=False)
                self.assertTrue(accepted["ok"], accepted)
                before = self.engine.snapshot()
                generation = self.engine.generation
                dispatched = list(self.backend.calls)
                release.set()
                result = await asyncio.wait_for(pending, 1)
                self.assertFalse(result["ok"], result)
                self.assertEqual(result["code"], "queue_changed")
                self.assertEqual(self.engine.snapshot(), before)
                self.assertEqual(self.engine.generation, generation)
                self.assertEqual(self.backend.calls, dispatched)

    async def test_pending_cancel_requires_permission_for_pending_targets(self) -> None:
        entered, release = asyncio.Event(), asyncio.Event()

        async def authorize(tasks: Any, _context: Any) -> None:
            if not entered.is_set():
                entered.set()
                await release.wait()
            elif tasks:
                message = "unauthorized"
                raise self.core.PlanError(message, "No control permission")

        self.backend.authorize = authorize
        request = asyncio.create_task(self.engine.submit(self.tasks, dry_run=False))
        await asyncio.wait_for(entered.wait(), 1)
        response = await self.engine.cancel_and_wait()
        release.set()
        submitted = await request
        self.assertFalse(response["ok"], response)
        self.assertEqual(response["code"], "unauthorized")
        self.assertTrue(submitted["ok"], submitted)
        self.assertEqual(len(self.backend.calls), 1)

    async def test_halted_inflight_call_rejects_new_submissions_until_settled(
        self,
    ) -> None:
        entered, release = asyncio.Event(), asyncio.Event()
        real_dispatch = self.backend.dispatch

        async def dispatch(task: Any, valid: Any, *, context: Any = None) -> None:
            if task.robot_entity_id == "vacuum.test":
                entered.set()
                await release.wait()
            await real_dispatch(task, valid, context=context)

        async def authorize(tasks: Any, context: Any) -> None:
            if context == "restricted" and tasks:
                message = "unauthorized"
                raise self.core.PlanError(message, "No control permission")

        self.backend.dispatch = dispatch
        self.backend.authorize = authorize
        first = asyncio.create_task(self.engine.submit(self.tasks[:1], dry_run=False))
        await asyncio.wait_for(entered.wait(), 1)
        self.engine.halt("Device error")
        other = replace(self.tasks[0], robot_entity_id="vacuum.other")
        pending = asyncio.create_task(self.engine.submit([other], dry_run=False))
        await asyncio.sleep(0)
        cancellation = asyncio.create_task(
            self.engine.cancel_and_wait(context="restricted")
        )
        await asyncio.sleep(0)
        release.set()
        first_result, pending_result, response = await asyncio.gather(
            first, pending, cancellation
        )
        self.assertTrue(response["ok"], response)
        self.assertFalse(first_result["ok"])
        self.assertFalse(pending_result["ok"], pending_result)
        self.assertEqual(pending_result["code"], "busy")
        self.assertEqual(self.backend.calls, [])

    async def test_unauthorized_concurrent_submit_cannot_block_owner_cancel(
        self,
    ) -> None:
        self.backend.pause = asyncio.Event()

        async def authorize(tasks: Any, context: Any) -> None:
            if context in {"owner_a", "restricted"} and any(
                task.robot_entity_id != "vacuum.test" for task in tasks
            ):
                message = "unauthorized"
                raise self.core.PlanError(message, "No control permission")

        self.backend.authorize = authorize
        first = asyncio.create_task(
            self.engine.submit(self.tasks[:1], dry_run=False, context="owner_a")
        )
        await asyncio.sleep(0)
        other = replace(self.tasks[0], robot_entity_id="vacuum.other")
        concurrent = asyncio.create_task(
            self.engine.submit([other], dry_run=False, context="restricted")
        )
        await asyncio.sleep(0)
        cancellation = asyncio.create_task(
            self.engine.cancel_and_wait("vacuum.test", context="owner_a")
        )
        await asyncio.sleep(0)
        self.backend.pause.set()
        first_result, concurrent_result, response = await asyncio.gather(
            first, concurrent, cancellation
        )
        self.assertTrue(response["ok"], response)
        self.assertFalse(first_result["ok"])
        self.assertEqual(concurrent_result["code"], "busy")
        self.assertEqual(self.backend.calls, [])

    async def test_concurrent_request_cannot_redirect_named_cancellation(self) -> None:
        self.backend.pause = asyncio.Event()
        first = asyncio.create_task(self.engine.submit(self.tasks[:1], dry_run=False))
        await asyncio.sleep(0)
        other = replace(self.tasks[0], robot_entity_id="vacuum.other")
        concurrent = asyncio.create_task(self.engine.submit([other], dry_run=False))
        await asyncio.sleep(0)
        cancellation = asyncio.create_task(self.engine.cancel_and_wait("vacuum.other"))
        await asyncio.sleep(0)
        self.backend.pause.set()
        first_result, concurrent_result, response = await asyncio.gather(
            first, concurrent, cancellation
        )
        self.assertTrue(response["ok"], response)
        self.assertTrue(first_result["ok"], first_result)
        self.assertEqual(concurrent_result["code"], "busy")
        self.assertEqual(
            [task.robot_entity_id for task in self.backend.calls], ["vacuum.test"]
        )

    async def test_physical_admission_is_reserved_during_dry_run_lock_handoff(
        self,
    ) -> None:
        first_entered, first_release = asyncio.Event(), asyncio.Event()
        next_entered, next_release = asyncio.Event(), asyncio.Event()

        async def authorize(tasks: Any, context: Any) -> None:
            if context == "first_dry_run":
                first_entered.set()
                await first_release.wait()
            elif context == "next_dry_run":
                next_entered.set()
                await next_release.wait()
            elif context == "restricted" or (
                context == "owner_a"
                and any(task.robot_entity_id != "vacuum.test" for task in tasks)
            ):
                message = "unauthorized"
                raise self.core.PlanError(message, "No control permission")

        self.backend.authorize = authorize
        first = asyncio.create_task(
            self.engine.submit(self.tasks, dry_run=True, context="first_dry_run")
        )
        await asyncio.wait_for(first_entered.wait(), 1)
        next_preview = asyncio.create_task(
            self.engine.submit(self.tasks, dry_run=True, context="next_dry_run")
        )
        await asyncio.sleep(0)
        # Releasing wakes the preview after the physical requests already scheduled.
        first_release.set()
        physical = asyncio.create_task(
            self.engine.submit(self.tasks[:1], dry_run=False, context="owner_a")
        )
        other = replace(self.tasks[0], robot_entity_id="vacuum.other")
        restricted = asyncio.create_task(
            self.engine.submit([other], dry_run=False, context="restricted")
        )
        await asyncio.wait_for(next_entered.wait(), 1)
        cancelled = await self.engine.cancel_and_wait("vacuum.test", context="owner_a")
        next_release.set()
        _, _, physical_result, restricted_result = await asyncio.gather(
            first, next_preview, physical, restricted
        )
        self.assertTrue(cancelled["ok"], cancelled)
        self.assertEqual(physical_result["code"], "cancelled")
        self.assertEqual(restricted_result["code"], "busy")
        self.assertEqual(self.backend.calls, [])

    async def test_settling_robot_call_blocks_after_caller_cancel_and_halt(
        self,
    ) -> None:
        entered, settled = asyncio.Event(), asyncio.Event()
        self.backend.pause = asyncio.Event()
        real_dispatch = self.backend.dispatch

        async def dispatch(task: Any, valid: Any, *, context: Any = None) -> None:
            entered.set()
            try:
                await real_dispatch(task, valid, context=context)
            finally:
                settled.set()

        self.backend.dispatch = dispatch
        # Python 3.15 explicitly logs exceptions from cancelled shielded futures.
        loop = asyncio.get_running_loop()
        previous_handler = loop.get_exception_handler()
        reported: list[dict[str, Any]] = []
        loop.set_exception_handler(lambda _loop, details: reported.append(details))
        try:
            request = asyncio.create_task(
                self.engine.submit(self.tasks[:1], dry_run=False)
            )
            await asyncio.wait_for(entered.wait(), 1)
            request.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await request
            self.engine.halt("Device error")
            other = replace(self.tasks[0], robot_entity_id="vacuum.other")
            response = await self.engine.submit([other], dry_run=False)
            self.assertEqual(response["code"], "busy")
            self.assertEqual(self.backend.calls, [])
            self.backend.pause.set()
            await asyncio.wait_for(settled.wait(), 1)
            retry = await self.engine.submit([other], dry_run=False)
            self.assertTrue(retry["ok"], retry)
            self.assertEqual(
                [task.robot_entity_id for task in self.backend.calls], ["vacuum.other"]
            )
        finally:
            loop.set_exception_handler(previous_handler)
        for details in reported:
            self.assertIsInstance(details.get("exception"), self.core.PlanError)
            self.assertEqual(details["exception"].code, "cancelled")

    async def test_empty_cancel_preserves_terminal_result(self) -> None:
        self.engine.status = "unconfirmed"
        self.engine.message = "Результат не подтвержден."
        generation = self.engine.generation
        response = await self.engine.cancel_and_wait()
        self.assertTrue(response["ok"])
        self.assertEqual(self.engine.status, "unconfirmed")
        self.assertEqual(self.engine.message, "Результат не подтвержден.")
        self.assertEqual(self.engine.generation, generation + 1)

    async def test_active_job_blocks_concurrent_start(self) -> None:
        first = await self.engine.submit(self.tasks, dry_run=False)
        second = await self.engine.submit(self.tasks, dry_run=False)
        self.assertTrue(first["ok"])
        self.assertFalse(second["ok"])
        self.assertEqual(len(self.backend.calls), 1)

    async def test_completion_event_alone_does_not_advance(self) -> None:
        await self.engine.submit(self.tasks, dry_run=False)
        await self.engine.task_event("vacuum.test", {"completed": True})
        self.assertEqual(len(self.backend.calls), 1)
        self.assertEqual(self.engine.status, "halted")

    async def test_fresh_positive_history_advances_after_owned_start(self) -> None:
        await self.engine.submit(self.tasks, dry_run=False)
        await self.engine.task_event(
            "vacuum.test",
            {
                "completed": False,
                "status": "SEGMENT_CLEANING",
                "cleaning_mode": "SWEEPING",
                "active_segments": [1],
            },
        )
        await self.engine.task_event("vacuum.test", {"completed": True})
        self.assertEqual(len(self.backend.calls), 1)
        await self.engine.history_event(
            "vacuum.test", {"new": {"timestamp": time.time(), "completed": True}}
        )
        self.assertEqual(len(self.backend.calls), 2)
        self.assertEqual(self.backend.calls[-1].cleaning_mode, "vacuum_and_mop")

    async def test_completed_robot_controls_only_gate_reuse_of_that_robot(self) -> None:
        for next_robot in (None, "vacuum.other", "vacuum.test"):
            with self.subTest(next_robot=next_robot):
                self.engine.close()
                self.backend = FakeBackend(self.core)
                self.backend.robots += (
                    replace(self.backend.robots[0], entity_id="vacuum.other"),
                )
                self.engine = self.module.Engine(self.backend)
                tasks = [self.tasks[0]]
                if next_robot:
                    tasks.append(replace(self.tasks[1], robot_entity_id=next_robot))
                response = await self.engine.submit(tasks, dry_run=False)
                self.assertTrue(response["ok"], response)
                await self.engine.task_event(
                    "vacuum.test",
                    {
                        "completed": False,
                        "status": "SEGMENT_CLEANING",
                        "cleaning_mode": "SWEEPING",
                        "active_segments": [1],
                    },
                )
                self.backend.controls_ready = False
                self.backend.idle = False
                await self.engine.task_event("vacuum.test", {"completed": True})
                await self.engine.history_event(
                    "vacuum.test",
                    {"new": {"timestamp": self.engine.started_at, "completed": True}},
                )
                self.assertEqual(self.engine.status, "awaiting_ready")
                self.assertEqual(len(self.backend.calls), 1)
                self.backend.idle = True
                await self.engine.robot_state("vacuum.test", "docked")
                if next_robot is None:
                    self.assertEqual(self.engine.status, "completed")
                    self.assertEqual(len(self.backend.calls), 1)
                elif next_robot == "vacuum.other":
                    self.assertEqual(self.engine.status, "starting")
                    self.assertEqual(len(self.backend.calls), 2)
                    self.assertEqual(self.backend.calls[-1].robot_entity_id, next_robot)
                else:
                    self.assertEqual(self.engine.status, "awaiting_ready")
                    self.assertEqual(len(self.backend.calls), 1)

    async def test_cancelled_history_halts_queue(self) -> None:
        await self.engine.submit(self.tasks, dry_run=False)
        await self.engine.task_event(
            "vacuum.test",
            {
                "completed": False,
                "status": "SEGMENT_CLEANING",
                "cleaning_mode": "SWEEPING",
                "active_segments": [1],
            },
        )
        await self.engine.task_event("vacuum.test", {"completed": True})
        await self.engine.history_event(
            "vacuum.test", {"new": {"timestamp": time.time(), "completed": False}}
        )
        self.assertEqual(self.engine.status, "halted")
        self.assertEqual(len(self.backend.calls), 1)

    async def test_cancel_invalidates_inflight_dispatch(self) -> None:
        self.backend.pause = asyncio.Event()
        request = asyncio.create_task(self.engine.submit(self.tasks, dry_run=False))
        await asyncio.sleep(0)
        self.engine.cancel()
        self.backend.pause.set()
        result = await request
        self.assertFalse(result["ok"])
        self.assertEqual(self.backend.calls, [])

    async def test_concurrent_submit_is_busy_before_active_start_is_cancelled(
        self,
    ) -> None:
        self.backend.pause = asyncio.Event()
        first = asyncio.create_task(self.engine.submit(self.tasks, dry_run=False))
        await asyncio.sleep(0)
        waiting = asyncio.create_task(self.engine.submit(self.tasks, dry_run=False))
        await asyncio.sleep(0)
        self.engine.cancel()
        self.backend.pause.set()
        first_result, waiting_result = await asyncio.gather(first, waiting)
        self.assertFalse(first_result["ok"])
        self.assertFalse(waiting_result["ok"])
        self.assertEqual(waiting_result["code"], "busy")
        self.assertEqual(self.backend.calls, [])

    async def test_native_success_reason_allows_next_step(self) -> None:
        await self.engine.submit(self.tasks, dry_run=False)
        await self.engine.task_event(
            "vacuum.test",
            {
                "completed": False,
                "status": "SEGMENT_CLEANING",
                "cleaning_mode": "SWEEPING",
                "active_segments": [1],
            },
        )
        await self.engine.task_event("vacuum.test", {"completed": True})
        await self.engine.history_event(
            "vacuum.test",
            {
                "new": {
                    "timestamp": time.time(),
                    "completed": True,
                    "interrupt_reason": "Task completed",
                }
            },
        )
        self.assertEqual(len(self.backend.calls), 2)

    async def test_stale_history_and_other_robot_do_not_advance(self) -> None:
        await self.engine.submit(self.tasks, dry_run=False)
        await self.engine.task_event("vacuum.other", {"completed": True})
        await self.engine.task_event(
            "vacuum.test",
            {
                "completed": False,
                "status": "SEGMENT_CLEANING",
                "cleaning_mode": "SWEEPING",
                "active_segments": [1],
            },
        )
        await self.engine.task_event("vacuum.test", {"completed": True})
        await self.engine.history_event(
            "vacuum.test", {"old": {"timestamp": time.time() - 3600, "completed": True}}
        )
        self.assertEqual(len(self.backend.calls), 1)

    async def test_map_change_before_second_step_halts_without_dispatch(self) -> None:
        await self.engine.submit(self.tasks, dry_run=False)
        await self.engine.task_event(
            "vacuum.test",
            {
                "completed": False,
                "status": "SEGMENT_CLEANING",
                "cleaning_mode": "SWEEPING",
                "active_segments": [1],
            },
        )
        await self.engine.task_event("vacuum.test", {"completed": True})
        self.backend.robots = (replace(self.backend.robots[0], map_id="changed"),)
        await self.engine.history_event(
            "vacuum.test", {"new": {"timestamp": time.time(), "completed": True}}
        )
        self.assertEqual(self.engine.status, "halted")
        self.assertEqual(len(self.backend.calls), 1)


if __name__ == "__main__":
    unittest.main()
