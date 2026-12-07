# Copyright (C) 2026 alex-mextner
"""Preserve a complete read-only preview within the Dialogs response budget."""

from __future__ import annotations

import unittest
from dataclasses import replace
from pathlib import Path
from runpy import run_path

fixtures = run_path(str(Path(__file__).with_name("test_vacuum_voice_dialogs_queue.py")))
ROOM_NAMES = (
    "Кухня",
    "Гостиная",
    "Кабинет",
    "Спальня",
    "Детская",
    "Гардероб",
    "Коридор",
    "Прихожая",
    "Санузел",
    "Балкон",
)
ROOM_WORDS = (
    "кухню",
    "гостиную",
    "кабинет",
    "спальню",
    "детскую",
    "гардероб",
    "коридор",
    "прихожую",
    "санузел",
    "балкон",
)


class PreviewBudgetTests(unittest.IsolatedAsyncioTestCase):
    """Compose production Router, planner, Engine and Dialogs with fake services."""

    def setUp(self) -> None:
        self.fixture = fixtures["DialogsQueueTests"]()
        self.fixture.setUp()

    def tearDown(self) -> None:
        self.fixture.tearDown()

    async def test_ten_step_preview_lists_all_targets_modes_and_outcome(self) -> None:
        f = self.fixture
        rooms = tuple(
            f.core.Room(index, name) for index, name in enumerate(ROOM_NAMES, 1)
        )
        f.backend.robots = (replace(f.backend.robots[0], rooms=rooms),)
        phrase = (
            "проверь команду Борис пропылесось "
            + " ".join(ROOM_WORDS)
            + " затем помой там" * 9
        )
        before = f.engine.snapshot()
        request = f.payload(phrase, 0)
        response = await f.dialogs.handle(request)
        text = response["response"]["text"]
        self.assertEqual(f.dialogs.last_request["status"], "complete")
        self.assertEqual(len(f.dialogs.last_request["plan"]), 10)
        self.assertLessEqual(len(text), 1024)
        self.assertIn("Цель 1 — Борис: " + ", ".join(ROOM_NAMES), text)
        for index, task in enumerate(f.dialogs.last_request["plan"], 1):
            mode = "сухая уборка" if index == 1 else "влажная уборка"
            self.assertIn(f"{index}. {mode}, цель 1", text)
            self.assertEqual(tuple(task["segments"]), tuple(range(1, 11)))
        self.assertTrue(text.endswith("Уборка не запущена."), text)
        self.assertEqual(f.backend.calls, [])
        self.assertEqual(f.engine.snapshot(), before)
        self.assertEqual(await f.dialogs.handle(request), response)
        self.assertEqual(f.backend.calls, [])

    async def test_uncompressible_preview_refuses_without_a_partial_plan(self) -> None:
        f = self.fixture
        rooms = tuple(
            f.core.Room(index, name + " просторная комната" * 10, aliases=(word,))
            for index, (name, word) in enumerate(
                zip(ROOM_NAMES, ROOM_WORDS, strict=True), 1
            )
        )
        f.backend.robots = (replace(f.backend.robots[0], rooms=rooms),)
        command = "Борис убери " + " затем убери ".join(ROOM_WORDS)
        tasks = f.core.plan_text(command, f.backend.robots)
        self.assertEqual(len(tasks), 10)
        self.assertGreater(sum(len(task.label) for task in tasks), 1024)
        before = f.engine.snapshot()
        response = await f.dialogs.handle(f.payload("проверь команду " + command, 0))
        self.assertEqual(f.dialogs.last_request["status"], "rejected")
        self.assertEqual(f.dialogs.last_request["code"], "preview_too_long")
        self.assertIn("Сократите команду", response["response"]["text"])
        self.assertTrue(response["response"]["text"].endswith("Уборка не запущена."))
        self.assertLessEqual(len(response["response"]["text"]), 1024)
        self.assertEqual(f.backend.calls, [])
        self.assertEqual(f.engine.snapshot(), before)

    async def test_short_preview_retains_full_existing_wording(self) -> None:
        f = self.fixture
        before = f.engine.snapshot()
        response = await f.dialogs.handle(
            f.payload("проверь команду Борис пропылесось кухню затем помой там", 0)
        )
        self.assertEqual(
            response["response"]["text"],
            "Проверка: Борис: Кухня, сухая уборка; "
            "Борис: Кухня, влажная уборка. Уборка не запущена.",
        )
        self.assertEqual(f.backend.calls, [])
        self.assertEqual(f.engine.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
