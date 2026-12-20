"""Exercise native wake acceptance independently of Home Assistant transport."""

# Existing fixtures use unittest and nonpackage discovery.
# ruff: noqa: PT009, PT027, INP001
import asyncio
import importlib.util
import sys
import unittest
from pathlib import Path
from types import ModuleType
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]


class PowerError(RuntimeError):
    """Stand in for HA's boundary exception without importing the application."""


def load_native_power(path: Path) -> ModuleType:
    """Load the real controller with only its external exception substituted."""
    spec = importlib.util.spec_from_file_location("wake_response_native", path)
    if spec is None or spec.loader is None:
        message = "Native power module is unavailable"
        raise RuntimeError(message)
    module = importlib.util.module_from_spec(spec)
    exceptions = ModuleType("homeassistant.exceptions")
    exceptions.HomeAssistantError = PowerError
    with patch.dict(
        sys.modules,
        {
            spec.name: module,
            "homeassistant.exceptions": exceptions,
        },
    ):
        spec.loader.exec_module(module)
    return module


NATIVE = load_native_power(ROOT / "custom_components/ekf_appliances/power_pair.py")


class AcceptedWakeResponseTests(unittest.IsolatedAsyncioTestCase):
    """An awaited wake may only return its own atomic acceptance revision."""

    async def asyncSetUp(self) -> None:
        self.states = {"display": True, "player": True}
        self.calls = []

        def endpoint(name) -> object:
            async def command(target) -> None:
                self.calls.append((name, target))
                self.states[name] = target
                self.pair.observe()

            return NATIVE.PowerEndpoint(lambda: self.states[name], command)

        self.pair = NATIVE.PowerPair(
            "Offline wake", endpoint("display"), endpoint("player"), timeout=0.3
        )
        self.pair.start()
        await asyncio.sleep(0)

    async def asyncTearDown(self) -> None:
        await self.pair.close()

    async def test_returns_revision_for_its_accepted_request(self) -> None:
        initial = self.pair.intent_revision
        accepted = await self.pair.wake_if_current(initial)
        self.assertIsInstance(accepted, str)
        self.assertNotEqual(accepted, initial)
        self.assertEqual(accepted, self.pair.intent_revision)
        self.assertEqual(self.calls, [])

    async def test_later_off_on_before_resumption_cannot_replace_response(self) -> None:
        initial = self.pair.intent_revision
        original_request = self.pair._request
        accepted = {}

        def request(*, target) -> asyncio.Future[None]:
            pending = original_request(target=target)
            accepted["revision"] = self.pair.intent_revision

            def later_owner_intents(_future) -> None:
                original_request(target=False)
                original_request(target=True)

            pending.add_done_callback(later_owner_intents)
            return pending

        with patch.object(self.pair, "_request", request):
            response = await asyncio.wait_for(
                self.pair.wake_if_current(initial), timeout=1
            )
        self.assertEqual(response, accepted["revision"])
        self.assertNotEqual(response, self.pair.intent_revision)
        self.assertTrue(self.pair.last_intent)

    async def test_coalesced_on_keeps_each_call_acceptance_separate(self) -> None:
        await self.pair.request(target=False)
        self.calls.clear()
        self.pair.timeout = 1
        entered, release, second_requested = (
            asyncio.Event(),
            asyncio.Event(),
            asyncio.Event(),
        )

        async def held_display(target) -> None:
            self.calls.append(("display", target))
            entered.set()
            await release.wait()
            self.states["display"] = target
            self.pair.observe()

        self.pair.endpoints["display"] = NATIVE.PowerEndpoint(
            lambda: self.states["display"], held_display
        )
        initial = self.pair.intent_revision
        original_request = self.pair._request
        accepted = []
        tasks = []

        def request(*, target) -> asyncio.Future[None]:
            pending = original_request(target=target)
            accepted.append((self.pair.intent_revision, pending))
            if len(accepted) == 2:
                second_requested.set()
            return pending

        try:
            with patch.object(self.pair, "_request", request):
                tasks.append(asyncio.create_task(self.pair.wake_if_current(initial)))
                await asyncio.wait_for(entered.wait(), timeout=1)
                self.assertFalse(accepted[0][1].done())
                tasks.append(
                    asyncio.create_task(
                        self.pair.wake_if_current(self.pair.intent_revision)
                    )
                )
                await asyncio.wait_for(second_requested.wait(), timeout=1)
                self.assertEqual(len(accepted), 2)
                self.assertIs(accepted[0][1], accepted[1][1])
                self.assertFalse(accepted[1][1].done())
                self.assertNotEqual(accepted[0][0], accepted[1][0])
                release.set()
                responses = await asyncio.wait_for(asyncio.gather(*tasks), timeout=1)
            self.assertEqual(responses, [revision for revision, _pending in accepted])
            self.assertEqual(responses[1], self.pair.intent_revision)
        finally:
            release.set()
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def test_superseded_off_still_rejects_before_wake(self) -> None:
        initial = self.pair.intent_revision
        await self.pair.request(target=False)
        self.calls.clear()
        latest = self.pair.intent_revision
        with self.assertRaisesRegex(PowerError, "superseded"):
            await self.pair.wake_if_current(initial)
        self.assertEqual(self.pair.intent_revision, latest)
        self.assertEqual(self.calls, [])


if __name__ == "__main__":
    unittest.main()
