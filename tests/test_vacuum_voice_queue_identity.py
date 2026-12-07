# Copyright (C) 2026 alex-mextner
"""Real-engine contracts shared by the Python and browser acceptance checks."""

from __future__ import annotations

import asyncio
import json
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from test_vacuum_voice_engine import FakeBackend, load_modules

FIXTURES = Path(__file__).with_name("fixtures")


async def queue_contracts() -> dict[str, Any]:
    """Generate synthetic UI fixtures through the actual planner and queue engine."""
    core, module = load_modules()
    backend = FakeBackend(core)
    robot = replace(
        backend.robots[0],
        entity_id="vacuum.fixture",
        name="Колян",
        map_id="fixture-map-a",
    )
    backend.robots = (robot,)
    engine = module.Engine(backend)
    try:
        room = core.structured_task(
            backend.robots, robot.entity_id, "vacuum_only", "segments", segments=[1]
        )
        with patch.object(
            module, "uuid4", return_value=SimpleNamespace(hex="1" * 32), create=True
        ):
            await engine.submit([room], dry_run=False)
        await engine.cancel_and_wait(robot.entity_id)
        cancelled = engine.snapshot()
        zones = [
            core.structured_task(
                backend.robots,
                robot.entity_id,
                "vacuum_only",
                "zone",
                zone=[coordinates],
                zone_id=str(index),
                zone_name=f"Зона {index}",
            )
            for index, coordinates in (
                (2, [100, 100, 200, 200]),
                (3, [250, 100, 350, 200]),
            )
        ]
        with patch.object(
            module, "uuid4", return_value=SimpleNamespace(hex="2" * 32), create=True
        ):
            accepted = await engine.submit(zones, dry_run=False)
        started = engine.snapshot()
        await engine.task_event(
            robot.entity_id,
            {
                "completed": False,
                "status": "ZONE_CLEANING",
                "cleaning_mode": "SWEEPING",
                "active_areas": [[100, 100, 200, 200]],
            },
        )
        await engine.task_event(robot.entity_id, {"completed": True})
        await engine.history_event(
            robot.entity_id,
            {"first": {"timestamp": engine.started_at, "completed": True}},
        )
        return json.loads(
            json.dumps(
                {
                    "cancelled": cancelled,
                    "zones": {
                        "accepted_response": accepted,
                        "accepted_snapshot": started,
                        "after_first_step_snapshot": engine.snapshot(),
                    },
                },
                ensure_ascii=False,
            )
        )
    finally:
        engine.close()


class QueueIdentityTests(unittest.IsolatedAsyncioTestCase):
    """Exercise the cancellation mutation boundary without physical robot services."""

    def setUp(self) -> None:
        self.core, self.module = load_modules()
        self.backend = FakeBackend(self.core)
        self.backend.robots += (
            replace(self.backend.robots[0], entity_id="vacuum.other", name="Федор"),
        )
        self.engine = self.module.Engine(self.backend)
        first = self.core.structured_task(
            self.backend.robots, "vacuum.test", "vacuum_only", "segments", segments=[1]
        )
        self.tasks = [
            first,
            replace(first, robot_entity_id="vacuum.other"),
            replace(first, robot_entity_id="vacuum.other"),
        ]

    def tearDown(self) -> None:
        self.engine.close()

    async def finish_first(self) -> None:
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
            {"first": {"timestamp": self.engine.started_at, "completed": True}},
        )

    async def test_queue_identity_survives_robot_handoff_and_cancels_remaining_plan(
        self,
    ) -> None:
        accepted = await self.engine.submit(self.tasks, dry_run=False)
        identity = accepted["accepted_queue_id"]
        self.assertRegex(identity, r"^[a-f0-9]{32}$")
        self.assertEqual(self.engine.snapshot()["accepted_queue_id"], identity)
        await self.finish_first()
        self.assertEqual(self.engine.current.robot_entity_id, "vacuum.other")
        self.assertEqual(self.engine.snapshot()["accepted_queue_id"], identity)
        issued = list(self.backend.calls)
        # The card of the completed first robot still names this accepted plan.
        cancelled = await self.engine.cancel_and_wait(
            "vacuum.test", accepted_queue_id=identity
        )
        self.assertEqual(cancelled["status"], "cancelled")
        self.assertEqual(self.engine.snapshot()["queue_status"], "cancelled")
        self.assertEqual(self.engine.snapshot()["accepted_queue_id"], identity)
        self.assertEqual(self.engine.tasks, [])
        self.assertEqual(self.backend.calls, issued)

    async def test_stale_identity_cannot_cancel_a_replacement_even_for_the_same_robot(
        self,
    ) -> None:
        for replacement in ("vacuum.test", "vacuum.other"):
            with self.subTest(replacement=replacement):
                self.engine.close()
                self.engine = self.module.Engine(self.backend)
                old = await self.engine.submit(self.tasks[:1], dry_run=False)
                self.engine.cancel()
                new = await self.engine.submit(
                    [replace(self.tasks[0], robot_entity_id=replacement)], dry_run=False
                )
                self.assertNotEqual(old["accepted_queue_id"], new["accepted_queue_id"])
                before, generation = self.engine.snapshot(), self.engine.generation
                issued = list(self.backend.calls)
                result = await self.engine.cancel_and_wait(
                    "vacuum.test", accepted_queue_id=old["accepted_queue_id"]
                )
                self.assertEqual(result["code"], "queue_changed")
                self.assertEqual(self.engine.snapshot(), before)
                self.assertEqual(self.engine.generation, generation)
                self.assertEqual(self.backend.calls, issued)
                self.engine.close()
                self.assertIsNone(self.engine.snapshot()["accepted_queue_id"])

    async def test_identity_is_rechecked_after_authorization_await(self) -> None:
        old = await self.engine.submit(self.tasks[:1], dry_run=False)
        entered, release = asyncio.Event(), asyncio.Event()

        async def authorize(_tasks: Any, context: Any) -> None:
            if context == "delayed_cancel":
                entered.set()
                await release.wait()

        self.backend.authorize = authorize
        pending = asyncio.create_task(
            self.engine.cancel_and_wait(
                "vacuum.test",
                accepted_queue_id=old["accepted_queue_id"],
                context="delayed_cancel",
            )
        )
        try:
            await asyncio.wait_for(entered.wait(), 1)
            self.engine.cancel()
            await self.engine.submit(self.tasks[:1], dry_run=False)
            before, generation = self.engine.snapshot(), self.engine.generation
        finally:
            release.set()
        result = await asyncio.wait_for(pending, 1)
        self.assertEqual(result["code"], "queue_changed")
        self.assertEqual(self.engine.snapshot(), before)
        self.assertEqual(self.engine.generation, generation)

    async def test_bound_cancel_checks_permissions_for_remaining_robots(self) -> None:
        accepted = await self.engine.submit(self.tasks, dry_run=False)
        await self.finish_first()
        before = self.engine.snapshot()
        seen = []

        async def authorize(tasks: Any, context: Any) -> None:
            seen.extend(task.robot_entity_id for task in tasks)
            if context == "first_robot_only" and "vacuum.other" in seen:
                code = "unauthorized"
                raise self.core.PlanError(code, "Нет права управлять Федором.")

        self.backend.authorize = authorize
        result = await self.engine.cancel_and_wait(
            "vacuum.test",
            accepted_queue_id=accepted["accepted_queue_id"],
            context="first_robot_only",
        )
        self.assertEqual(result["code"], "unauthorized")
        self.assertEqual(seen, ["vacuum.other", "vacuum.other"])
        self.assertEqual(self.engine.snapshot(), before)

    async def test_old_accepted_id_does_not_cancel_a_new_pending_submission(
        self,
    ) -> None:
        old = await self.engine.submit(self.tasks[:1], dry_run=False)
        await self.finish_first()
        self.assertEqual(self.engine.status, "completed")
        entered, release = asyncio.Event(), asyncio.Event()

        async def authorize(_tasks: Any, context: Any) -> None:
            if context == "pending_start":
                entered.set()
                await release.wait()

        self.backend.authorize = authorize
        pending = asyncio.create_task(
            self.engine.submit(self.tasks[1:], dry_run=False, context="pending_start")
        )
        try:
            await asyncio.wait_for(entered.wait(), 1)
            generation = self.engine.generation
            result = await self.engine.cancel_and_wait(
                accepted_queue_id=old["accepted_queue_id"]
            )
            self.assertTrue(result["ok"], result)
            self.assertEqual(self.engine.generation, generation)
        finally:
            release.set()
        result = await asyncio.wait_for(pending, 1)
        self.assertTrue(result["ok"], result)
        self.assertNotEqual(result["accepted_queue_id"], old["accepted_queue_id"])
        self.assertEqual(self.engine.current.robot_entity_id, "vacuum.other")

    async def test_preview_and_rejected_plan_preserve_accepted_identity(self) -> None:
        accepted = await self.engine.submit(self.tasks, dry_run=False)
        identity = accepted["accepted_queue_id"]
        self.engine.cancel()
        before = self.engine.snapshot()
        await self.engine.submit(self.tasks, dry_run=True)
        await self.engine.submit(
            [replace(self.tasks[0], map_id="changed")], dry_run=False
        )
        self.assertEqual(self.engine.snapshot(), before)
        self.assertEqual(self.engine.snapshot()["accepted_queue_id"], identity)

    async def test_real_cancel_snapshot_is_cancelled_without_a_transient_halt(
        self,
    ) -> None:
        await self.engine.submit(self.tasks, dry_run=False)
        events = []
        self.engine.changed = lambda: events.append(self.engine.snapshot())
        issued = list(self.backend.calls)
        response = await self.engine.cancel_and_wait("vacuum.test")
        self.assertEqual(response["status"], "cancelled")
        self.assertEqual([event["queue_status"] for event in events], ["cancelled"])
        self.assertEqual(self.backend.calls, issued)

    async def test_shared_cancel_and_zone_fixtures_match_actual_engine(self) -> None:
        actual = await queue_contracts()
        for key, name in (
            ("cancelled", "vacuum_queue_cancelled.json"),
            ("zones", "vacuum_zone_queue.json"),
        ):
            with self.subTest(fixture=name):
                self.assertEqual(actual[key], json.loads((FIXTURES / name).read_text()))
        zones = actual["zones"]
        first = zones["accepted_snapshot"]
        next_step = zones["after_first_step_snapshot"]
        self.assertEqual([task["zone_id"] for task in first["queue"]], ["2", "3"])
        self.assertEqual(
            [task["zone_name"] for task in first["queue"]], ["Зона 2", "Зона 3"]
        )
        self.assertEqual(first["queue"][1:], next_step["queue"])
        self.assertEqual(first["accepted_queue_id"], next_step["accepted_queue_id"])
        self.assertEqual(first["queue"][1]["zone"], [[250, 100, 350, 200]])
        self.assertEqual(first["queue"][1]["map_id"], "fixture-map-a")
        self.assertEqual(first["queue"][1]["label"], "Колян: Зона 3")


class TypedPlannerTests(unittest.TestCase):
    """Stable entity context scopes implicit first clauses without changing later ones."""

    def setUp(self) -> None:
        self.core, _ = load_modules()
        self.robots = (
            self.core.Robot(
                "vacuum.a",
                "Dreame",
                rooms=(self.core.Room(1, "Кухня"),),
                map_id="map-a",
            ),
            self.core.Robot(
                "vacuum.b",
                "Dreame",
                rooms=(self.core.Room(2, "Спальня"),),
                map_id="map-b",
            ),
        )

    def test_duplicate_display_names_keep_typed_entity_context(self) -> None:
        task = self.core.plan_text(
            "убери кухню", self.robots, robot_entity_id="vacuum.a"
        )[0]
        self.assertEqual(task.robot_entity_id, "vacuum.a")
        robot = self.core.first_step_robot(
            "убери кухню", self.robots, robot_entity_id="vacuum.a"
        )
        self.assertEqual(robot.entity_id, "vacuum.a")
        with self.assertRaises(self.core.PlanError):
            self.core.plan_text(
                "убери спальню", self.robots, robot_entity_id="vacuum.a"
            )

    def test_explicit_target_and_later_clauses_use_the_full_catalog(self) -> None:
        robots = (self.robots[0], replace(self.robots[1], name="Федор"))
        tasks = self.core.plan_text(
            "сначала убери кухню затем Федор помой спальню",
            robots,
            robot_entity_id="vacuum.a",
        )
        self.assertEqual(
            [task.robot_entity_id for task in tasks], ["vacuum.a", "vacuum.b"]
        )
        task = self.core.plan_text(
            "Федор убери спальню", robots, robot_entity_id="vacuum.a"
        )[0]
        self.assertEqual(task.robot_entity_id, "vacuum.b")

    def test_renamed_entity_remains_bound_and_removed_entity_fails(self) -> None:
        renamed = (replace(self.robots[0], name="Иван"), self.robots[1])
        self.assertEqual(
            self.core.plan_text("убери кухню", renamed, robot_entity_id="vacuum.a")[
                0
            ].robot_entity_id,
            "vacuum.a",
        )
        with self.assertRaises(self.core.PlanError) as error:
            self.core.plan_text(
                "убери спальню", self.robots[1:], robot_entity_id="vacuum.a"
            )
        self.assertEqual(error.exception.code, "unknown_robot")

    def test_zone_metadata_is_optional_paired_and_zone_only(self) -> None:
        robot = self.robots[0]
        legacy = self.core.structured_task(
            self.robots, robot.entity_id, "vacuum_only", "zone", zone=[[0, 0, 10, 10]]
        )
        self.assertNotIn("zone_id", legacy.as_dict())
        for metadata in (
            {"zone_id": "1"},
            {"zone_name": "Зона 1"},
            {"zone_id": "1/2", "zone_name": "Зона 1"},
            {"zone_id": "1", "zone_name": " "},
            {"zone_id": "1", "zone_name": "x" * 81},
            {"zone_id": "1", "zone_name": "line\nbreak"},
            {"zone_id": "1", "zone_name": " padded "},
        ):
            with (
                self.subTest(metadata=metadata),
                self.assertRaises(self.core.PlanError),
            ):
                self.core.structured_task(
                    self.robots,
                    robot.entity_id,
                    "vacuum_only",
                    "zone",
                    zone=[[0, 0, 10, 10]],
                    **metadata,
                )
        with self.assertRaises(self.core.PlanError):
            self.core.structured_task(
                self.robots,
                robot.entity_id,
                "vacuum_only",
                "segments",
                segments=[1],
                zone_id="1",
                zone_name="Зона 1",
            )


if __name__ == "__main__":
    unittest.main()
