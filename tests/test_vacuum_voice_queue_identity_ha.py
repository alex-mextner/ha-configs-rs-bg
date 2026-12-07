# Copyright (C) 2026 alex-mextner
"""Validate queue identities at the actual HA service boundary in native CI."""

from __future__ import annotations

import unittest
from pathlib import Path
from runpy import run_path

fixture = run_path(str(Path(__file__).with_name("test_vacuum_voice_ha.py")))


@unittest.skipUnless(
    fixture["HA_AVAILABLE"], "Actual Home Assistant is exercised in CI"
)
class QueueIdentityHaTests(unittest.IsolatedAsyncioTestCase):
    """Use the existing native HA fixture without duplicating its test cases."""

    async def asyncSetUp(self) -> None:
        self.fixture = fixture["HomeAssistantTests"]()
        await self.fixture.asyncSetUp()
        self.hass = self.fixture.hass
        self.ids = self.fixture.ids
        self.calls = self.fixture.calls

    async def asyncTearDown(self) -> None:
        await self.fixture.asyncTearDown()

    async def call(self, service: str, data: dict) -> dict:
        return await self.fixture.call(service, data)

    async def test_card_cancel_id_preserves_a_replacement_on_the_same_robot(
        self,
    ) -> None:
        router = self.hass.data["vacuum_voice"]
        first = await self.call("execute", {"text": "Борис пропылесось кухню"})
        first_id = first["accepted_queue_id"]
        await self.call(
            "cancel",
            {
                "robot_entity_id": self.ids["vacuum"],
                "accepted_queue_id": first_id,
            },
        )
        second = await self.call("execute", {"text": "Борис пропылесось кухню"})
        self.assertTrue(second["ok"], second)
        self.assertNotEqual(first_id, second["accepted_queue_id"])
        before, issued = router.engine.snapshot(), list(self.calls)
        stale = await self.call(
            "cancel",
            {
                "robot_entity_id": self.ids["vacuum"],
                "accepted_queue_id": first_id,
            },
        )
        self.assertEqual(stale["code"], "queue_changed")
        self.assertEqual(router.engine.snapshot(), before)
        self.assertEqual(self.calls, issued)
        cancelled = await self.call(
            "cancel",
            {
                "robot_entity_id": self.ids["vacuum"],
                "accepted_queue_id": second["accepted_queue_id"],
            },
        )
        self.assertEqual(cancelled["status"], "cancelled")
        self.assertEqual(router.engine.snapshot()["queue_status"], "cancelled")
        self.assertEqual(self.calls, issued)

    async def test_voice_typed_scope_uses_accepted_queue_identity(self) -> None:
        router = self.hass.data["vacuum_voice"]
        command = "проверь команду сначала пропылесось кухню затем помой там"
        before = router.engine.snapshot()
        refused = await router.voice(
            command,
            router.backend.catalog(),
            robot_entity_id=self.ids["vacuum"],
        )
        self.assertFalse(refused["ok"], refused)
        self.assertEqual(refused["code"], "history_unavailable", refused)
        self.assertEqual(self.calls, [])
        self.assertEqual(router.engine.snapshot(), before)
        # Multi-step previews require available native history just like execution.
        self.hass.states.async_set(
            self.ids["cleaning_history"], "2026-12-03T00:00:00+00:00", {}
        )
        await self.hass.async_block_till_done()
        robots = router.backend.catalog()
        self.assertEqual(robots[0].history_entity_id, self.ids["cleaning_history"])
        preview = await router.voice(
            command,
            robots,
            robot_entity_id=self.ids["vacuum"],
        )
        self.assertEqual(preview["status"], "planned", preview)
        self.assertEqual(
            [task["cleaning_mode"] for task in preview["plan"]],
            ["vacuum_only", "vacuum_and_mop"],
        )
        self.assertEqual(
            preview["message"],
            "Проверка: Борис: Кухня, сухая уборка; "
            "Борис: Кухня, влажная уборка. Уборка не запущена.",
        )
        self.assertEqual(self.calls, [])
        self.assertIsNone(router.engine.accepted_queue_id)
        accepted = await router.voice(
            "пропылесось кухню", robots, robot_entity_id=self.ids["vacuum"]
        )
        self.assertTrue(accepted["ok"], accepted)
        issued = list(self.calls)
        # The captured plan remains cancellable after a remembered first entity
        # disappears; actual remaining-task permissions are enforced by Engine.
        cancelled = await router.voice(
            "отмени очередь",
            robots,
            robot_entity_id="vacuum.removed",
            accepted_queue_id=accepted["accepted_queue_id"],
        )
        self.assertEqual(cancelled["status"], "cancelled")
        self.assertEqual(self.calls, issued)

    async def test_zone_display_metadata_survives_registered_service_response(
        self,
    ) -> None:
        router = self.hass.data["vacuum_voice"]
        robot = router.backend.catalog()[0]
        record = {
            "robot_entity_id": self.ids["vacuum"],
            "cleaning_mode": "vacuum_only",
            "target_type": "zone",
            "zone": [[0, 0, 50, 50]],
            "zone_id": "draft:3",
            "zone_name": "Зона 3",
            "expected_map_id": robot.map_id,
        }
        response = await self.call("start_queue", {"tasks": [record], "dry_run": True})
        self.assertTrue(response["ok"], response)
        self.assertEqual(response["plan"][0]["zone_id"], "draft:3")
        self.assertEqual(response["plan"][0]["zone_name"], "Зона 3")
        self.assertEqual(response["plan"][0]["zone"], ((0, 0, 50, 50),))
        self.assertEqual(response["plan"][0]["map_id"], robot.map_id)
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
