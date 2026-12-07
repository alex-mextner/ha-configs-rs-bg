# Copyright (C) 2026 alex-mextner
"""Prove hold cancellation through real HA blocking services and queued scripts."""

from __future__ import annotations

import asyncio
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import ConfigEntries, ConfigEntry
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.script import Script
from test_browser_navigation import BrowserTarget, NativeApi
from test_navigation_hold import Clock, NavigationHold
from test_universal_remote_runtime import UniversalRemoteFixture

from custom_components.ekf_appliances.receiver import ReceiverRouter


async def settled(script: Script, runs: int) -> None:
    """Allow HA cancellation callbacks to remove only the cancelled queued run."""
    for _ in range(100):
        if script.runs == runs:
            return
        await asyncio.sleep(0)
    assert script.runs == runs


class NavigationQueueTests(unittest.IsolatedAsyncioTestCase):
    """Use inert services with the same queue/cancellation boundary as remote_nav."""

    async def test_cancelled_repeat_leaves_unrelated_queued_script_runs_intact(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory(
            prefix="ha-navigation-queue-test-"
        ) as config_dir:
            hass = HomeAssistant(config_dir)
            clock = Clock()
            entered, release = asyncio.Event(), asyncio.Event()
            payloads, tasks = [], []
            script = Script(
                hass,
                cv.SCRIPT_SCHEMA(
                    [{"action": "contract.record", "data": {"label": "{{ label }}"}}]
                ),
                "Navigation cancellation contract",
                "script",
                script_mode="queued",
                max_runs=5,
            )

            async def record(call) -> None:
                payloads.append(call.data["label"])
                if call.data["label"] == "first":
                    entered.set()
                    await release.wait()

            async def run(call) -> None:
                await script.async_run(dict(call.data), context=call.context)

            async def send(_direction, _target, current) -> bool:
                if not current():
                    return False
                await hass.services.async_call(
                    "script", "contract", {"label": "repeat"}, blocking=True
                )
                return True

            def spawn(coroutine) -> asyncio.Task:
                task = hass.async_create_task(coroutine, eager_start=False)
                tasks.append(task)
                return task

            hass.services.async_register("contract", "record", record)
            hass.services.async_register("script", "contract", run)
            hold = NavigationHold(
                clock=lambda: clock.now, schedule=clock.schedule, spawn=spawn, send=send
            )
            try:
                async with asyncio.timeout(5):
                    first = spawn(
                        hass.services.async_call(
                            "script", "contract", {"label": "first"}, blocking=True
                        )
                    )
                    await entered.wait()
                    self.assertFalse(
                        hold.capture("down", "physical", clock.now, ("tv", False))
                    )
                    await clock.advance(0.216)
                    self.assertTrue(
                        hold.capture("down", "physical", clock.now, ("tv", False))
                    )
                    await settled(script, 2)
                    await hold.async_close()
                    await settled(script, 1)
                    self.assertFalse(first.done())
                    release.set()
                    await first
                    await settled(script, 0)
                    await hass.services.async_call(
                        "script", "contract", {"label": "third"}, blocking=True
                    )
                    self.assertEqual(payloads, ["first", "third"])
                    self.assertEqual(script.runs, 0)
            finally:
                release.set()
                await hold.async_close()
                for task in tasks:
                    if not task.done():
                        task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
                await script.async_unload()
                await hass.async_stop()


class NavigationScriptTests(UniversalRemoteFixture):
    """Exercise the real navigation YAML, controller and HA script context."""

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.set_power_pair("off", "on")
        self.controller.refresh()
        self.controller.mode.select("projector")
        self.hold = self.controller.navigation_hold
        self.runtime.receiver = SimpleNamespace(
            drain_pending=lambda: None,
            enabled=True,
            source="Odroid",
            native=SimpleNamespace(connected=True),
        )

    def physical(self, direction, press_id, *, age=0.0) -> bool | None:
        return self.controller.physical_press(
            direction,
            time.time() - age,
            press_id=press_id,
            captured_monotonic=time.monotonic() - age,
        )

    async def test_nested_script_drains_cannot_dispatch_the_cancelled_direction(
        self,
    ) -> None:
        for cancel_at, replacement in ((2, "ok"), (3, "left")):
            with self.subTest(cancel_at=cancel_at, replacement=replacement):
                await self.hold.async_close()
                self.calls.clear()
                self.runtime.receiver.drain_pending = lambda: None
                self.physical("down", "old", age=0.216)
                drains = 0
                replaced = asyncio.Event()
                left_sent = asyncio.Event()

                def drain(
                    cancel_at=cancel_at, replacement=replacement, replaced=replaced
                ) -> None:
                    nonlocal drains
                    drains += 1
                    if drains != cancel_at:
                        return
                    replaced.set()
                    self.physical(replacement, "new", age=0.108)
                    if replacement == "left":
                        self.physical("left", "new")

                async def record(call, left_sent=left_sent) -> None:
                    await self.capture(call)
                    if call.data.get("method") == "Input.Left":
                        left_sent.set()

                self.runtime.receiver.drain_pending = drain
                self.hass.services.async_register("kodi", "call_method", record)
                self.assertFalse(self.physical("down", "old"))
                task = self.hold._task
                async with asyncio.timeout(3):
                    await replaced.wait()
                    await asyncio.gather(task, return_exceptions=True)
                    if replacement == "left":
                        await left_sent.wait()
                    await self.hold.async_close()
                    await settled(self.scripts["remote_nav"], 0)
                self.assertNotIn(
                    "Input.Down",
                    [
                        data.get("method")
                        for action, data in self.calls
                        if action == "kodi.call_method"
                    ],
                )

    async def test_hold_started_in_script_uses_independent_context_after_yield(
        self,
    ) -> None:
        captured = False
        methods = []

        def drain() -> None:
            nonlocal captured
            if not captured:
                captured = True
                self.physical("left", "same-press", age=0.108)
                self.physical("left", "same-press")

        async def slow_device(call) -> None:
            methods.append(call.data.get("method"))
            await asyncio.sleep(0.030)

        self.runtime.receiver.drain_pending = drain
        self.hass.services.async_register("kodi", "call_method", slow_device)
        async with asyncio.timeout(3):
            await self.hass.services.async_call(
                "script",
                "remote_nav",
                {"direction": "down", "pair": "projector", "native": False},
                blocking=True,
            )
            for _ in range(4):
                await asyncio.sleep(0.080)
                self.physical("left", "same-press")
            self.assertTrue(self.hold.active)
            self.assertGreaterEqual(methods.count("Input.Left"), 2)
            await self.hold.async_close()

    async def test_failed_repeat_and_reactivation_keep_one_rejection_identity(
        self,
    ) -> None:
        async def failed_device(_call) -> None:
            message = "inert transport unavailable"
            raise HomeAssistantError(message)

        self.hass.services.async_register("kodi", "call_method", failed_device)
        for _ in range(2):
            self.assertTrue(self.physical("down", "one-physical-press", age=0.108))
            self.assertFalse(self.physical("down", "one-physical-press"))
            task = self.hold._task
            async with asyncio.timeout(3):
                results = await asyncio.gather(task, return_exceptions=True)
                await settled(self.scripts["remote_nav"], 0)
            self.assertIsInstance(results[0], HomeAssistantError)
            self.assertFalse(self.hold.active)
        rejections = [
            data
            for action, data in self.calls
            if action == "remote_announcements.reject"
        ]
        self.assertEqual(len(rejections), 2)
        self.assertEqual(
            {data["press_id"] for data in rejections}, {"one-physical-press"}
        )
        self.assertTrue(all(data["reason"] == "command_failed" for data in rejections))

    async def test_nested_receiver_event_keeps_new_tap_independent_of_old_guard(
        self,
    ) -> None:
        router = ReceiverRouter.__new__(ReceiverRouter)
        router.runtime = self.runtime
        router.hass = self.hass
        router.source, router.enabled = "Odroid", True
        router._switching = router._closing = False
        router.callbacks = []
        router.native = SimpleNamespace(
            connected=True,
            last_error=None,
            last_press_id=None,
            last_received=None,
            last_received_monotonic=None,
            drain_pending=lambda: None,
        )
        self.runtime.receiver = router
        self.runtime.remote_controller = self.controller
        left_sent = asyncio.Event()
        methods = []
        drains = 0

        def publish(name) -> None:
            if name is not None:
                # The entity's published event launches the ordinary YAML route.
                self.background.append(
                    self.hass.async_create_task(
                        self.dispatch_captured(name, router.last_received)
                    )
                )

        def drain() -> None:
            nonlocal drains
            drains += 1
            if drains == 3:
                router.native.last_press_id = "new-left"
                router.native.last_received = time.time()
                router.native.last_received_monotonic = time.monotonic()
                router._received("Odroid", "left")

        async def record(call) -> None:
            methods.append(call.data.get("method"))
            if call.data.get("method") == "Input.Left":
                left_sent.set()

        router.add_callback(publish)
        self.hass.services.async_register("kodi", "call_method", record)
        self.physical("down", "old", age=0.216)
        router.native.drain_pending = drain
        self.physical("down", "old")
        task = self.hold._task
        async with asyncio.timeout(3):
            await left_sent.wait()
            await asyncio.gather(task, *self.background, return_exceptions=True)
            await settled(self.scripts["remote_nav"], 0)
            self.assertEqual(methods, ["Input.Left"])
            await self.hass.services.async_call(
                "script",
                "remote_nav",
                {"direction": "up", "pair": "projector", "native": False},
                blocking=True,
            )
        self.assertEqual(methods, ["Input.Left", "Input.Up"])


class BrowserNavigationScriptTests(UniversalRemoteFixture):
    """Prove native holds through the real first-press YAML and controller."""

    async def asyncSetUp(self) -> None:
        await super().asyncSetUp()
        self.set_power_pair("on", "off")
        self.controller.refresh()
        self.controller.mode.select("tv")
        self.clock = Clock()
        self.hold = self.controller.navigation_hold
        self.hold.clock, self.hold.schedule = (
            lambda: self.clock.now,
            self.clock.schedule,
        )
        self.api = NativeApi()
        self.browser = self.controller.browser_navigation
        self.browser.resolve = lambda: BrowserTarget(
            self.api, "remote.televizor", "media_player.televizor", available=True
        )
        self.runtime.receiver = SimpleNamespace(
            drain_pending=lambda: None,
            enabled=True,
            source="Odroid",
            native=SimpleNamespace(connected=True),
        )
        self.controller.refresh()
        await asyncio.sleep(0)
        self.hass.services.async_register("remote", "send_command", self.native_short)

    async def native_short(self, call) -> None:
        await self.capture(call)
        self.api.send_key_command(call.data["command"], "SHORT")
        await asyncio.sleep(0)

    def physical(
        self, direction="down", press_id="browser-press"
    ) -> tuple[float, bool]:
        at = time.time()
        forwarded = self.controller.physical_press(
            direction,
            at,
            press_id=press_id,
            captured_monotonic=self.clock.now,
        )
        return at, forwarded

    async def first(self, direction="down", press_id="browser-press") -> None:
        at, forwarded = self.physical(direction, press_id)
        self.assertTrue(forwarded)
        await self.dispatch_captured(direction, at)

    async def repeat(self, direction="down", press_id="browser-press") -> None:
        await self.clock.advance(0.216)
        _, forwarded = self.physical(direction, press_id)
        self.assertFalse(forwarded)
        await asyncio.sleep(0)

    async def native_started(self) -> None:
        for _ in range(100):
            if any(direction == "START_LONG" for _, direction in self.api.calls):
                return
            await asyncio.sleep(0)
        self.fail("The native hold was not started")

    async def test_initial_yaml_step_precedes_one_native_hold_and_release(self) -> None:
        await self.first()
        self.assertEqual(self.api.calls, [("KEYCODE_DPAD_DOWN", "SHORT")])
        await self.repeat()
        await self.native_started()
        for _ in range(4):
            await self.clock.advance(0.108)
            self.physical()
        self.assertEqual(
            self.api.calls,
            [("KEYCODE_DPAD_DOWN", "SHORT"), ("KEYCODE_DPAD_DOWN", "START_LONG")],
        )
        await self.clock.advance(0.230)
        self.assertEqual(self.api.calls[-1], ("KEYCODE_DPAD_DOWN", "END_LONG"))
        self.assertEqual(self.scripts["remote_nav"].runs, 0)

    async def test_blocked_initial_native_dispatch_is_not_overtaken(self) -> None:
        entered, release = asyncio.Event(), asyncio.Event()

        async def blocked(call) -> None:
            entered.set()
            await release.wait()
            await self.native_short(call)

        self.hass.services.async_register("remote", "send_command", blocked)
        at, _ = self.physical()
        initial = self.hass.async_create_task(self.dispatch_captured("down", at))
        try:
            async with asyncio.timeout(3):
                await entered.wait()
                await self.repeat()
                for _ in range(3):
                    await self.clock.advance(0.108)
                    self.physical()
                self.assertEqual(self.api.calls, [])
                release.set()
                await initial
                await self.clock.advance(0.108)
                self.physical()
                await self.native_started()
                self.assertEqual(
                    self.api.calls[:2],
                    [
                        ("KEYCODE_DPAD_DOWN", "SHORT"),
                        ("KEYCODE_DPAD_DOWN", "START_LONG"),
                    ],
                )
        finally:
            release.set()
            await asyncio.gather(initial, return_exceptions=True)
            await self.hold.async_close()

    async def test_failed_initial_dispatch_never_authorizes_native_start(self) -> None:
        async def failed(_call) -> None:
            raise HomeAssistantError

        self.hass.services.async_register("remote", "send_command", failed)
        with self.assertRaises(HomeAssistantError):
            await self.first()
        await self.repeat()
        for _ in range(3):
            await self.clock.advance(0.108)
            self.physical()
        self.assertEqual(self.api.calls, [])
        await self.hold.async_close()

    async def test_direction_change_releases_before_next_normal_yaml_command(
        self,
    ) -> None:
        await self.first()
        await self.repeat()
        await self.native_started()
        at, forwarded = self.physical("left", "new-left")
        self.assertTrue(forwarded)
        self.assertEqual(self.api.calls[-1], ("KEYCODE_DPAD_DOWN", "END_LONG"))
        await self.dispatch_captured("left", at)
        self.assertEqual(self.api.calls[-1], ("KEYCODE_DPAD_LEFT", "SHORT"))
        await self.repeat("left", "new-left")
        for _ in range(20):
            await asyncio.sleep(0)
        self.assertEqual(self.api.calls[-1], ("KEYCODE_DPAD_LEFT", "START_LONG"))
        self.assertEqual(self.api.calls.count(("KEYCODE_DPAD_DOWN", "END_LONG")), 1)

    async def test_external_display_power_change_releases_the_native_key(self) -> None:
        await self.first()
        await self.repeat()
        await self.native_started()
        self.set_power_pair("off", "off")
        self.controller.refresh()
        self.assertEqual(self.api.calls[-1], ("KEYCODE_DPAD_DOWN", "END_LONG"))
        self.assertFalse(self.hold.active)

    async def test_native_hold_waits_for_an_earlier_android_batch(self) -> None:
        entered, release = asyncio.Event(), asyncio.Event()

        async def delayed_batch(call) -> None:
            if isinstance(call.data["command"], list):
                self.api.send_key_command(call.data["command"][0])
                entered.set()
                await release.wait()
                self.api.send_key_command(call.data["command"][1])
            else:
                await self.native_short(call)

        self.hass.services.async_register("remote", "send_command", delayed_batch)
        batch = self.hass.async_create_task(
            self.controller.async_dispatch(
                {
                    "domain": "remote",
                    "service": "send_command",
                    "service_data": {
                        "entity_id": "remote.televizor",
                        "command": ["KEYCODE_DPAD_LEFT", "KEYCODE_DPAD_RIGHT"],
                        "delay_secs": 0.4,
                    },
                }
            )
        )
        try:
            async with asyncio.timeout(3):
                await entered.wait()
                await self.first()
                await self.repeat()
                for _ in range(3):
                    await self.clock.advance(0.108)
                    self.physical()
                self.assertTrue(self.hold.active)
                self.assertEqual(
                    self.api.calls,
                    [("KEYCODE_DPAD_LEFT", "SHORT"), ("KEYCODE_DPAD_DOWN", "SHORT")],
                )
                release.set()
                await batch
                await self.clock.advance(0.108)
                self.physical()
                await self.native_started()
                self.assertEqual(
                    self.api.calls[-2:],
                    [
                        ("KEYCODE_DPAD_RIGHT", "SHORT"),
                        ("KEYCODE_DPAD_DOWN", "START_LONG"),
                    ],
                )
        finally:
            release.set()
            await asyncio.gather(batch, return_exceptions=True)

    async def test_failed_or_cancelled_batch_cannot_block_a_new_press(self) -> None:
        for outcome in ("failed", "cancelled"):
            with self.subTest(outcome=outcome):
                entered, release = asyncio.Event(), asyncio.Event()

                async def blocked(call, entered=entered, release=release) -> None:
                    if isinstance(call.data["command"], list):
                        entered.set()
                        await release.wait()
                        raise HomeAssistantError
                    await self.native_short(call)

                self.hass.services.async_register("remote", "send_command", blocked)
                batch = self.hass.async_create_task(
                    self.controller.async_dispatch(
                        {
                            "domain": "remote",
                            "service": "send_command",
                            "service_data": {
                                "entity_id": "remote.televizor",
                                "command": ["KEYCODE_DPAD_LEFT", "KEYCODE_DPAD_RIGHT"],
                            },
                        }
                    )
                )
                try:
                    async with asyncio.timeout(3):
                        await entered.wait()
                        await self.first(press_id=f"waiting-{outcome}")
                        await self.repeat(press_id=f"waiting-{outcome}")
                        await self.clock.advance(0.231)
                        self.assertFalse(self.hold.active)
                        if outcome == "cancelled":
                            batch.cancel()
                        else:
                            release.set()
                        await asyncio.gather(batch, return_exceptions=True)
                        self.assertNotIn("START_LONG", [d for _, d in self.api.calls])
                        await self.first(press_id=f"new-{outcome}")
                        await self.repeat(press_id=f"new-{outcome}")
                        await self.native_started()
                        await self.clock.advance(0.231)
                        self.assertEqual(self.api.calls[-1][1], "END_LONG")
                        self.api.calls.clear()
                finally:
                    release.set()
                    await asyncio.gather(batch, return_exceptions=True)

    async def android_area(self) -> tuple[str, str]:
        """Register a real HA area with the inert native target and a button."""
        self.hass.config_entries = ConfigEntries(self.hass, {})
        self.hass.data[dr.DATA_REGISTRY] = dr.DeviceRegistry(self.hass)
        await dr.async_load(self.hass, load_empty=True)
        await ar.async_load(self.hass, load_empty=True)
        await er.async_load(self.hass, load_empty=True)
        entry = ConfigEntry(
            domain="androidtv_remote",
            title="Inert Android",
            data={},
            options={},
            version=1,
            minor_version=1,
            source="user",
            unique_id="browser",
            discovery_keys={},
            subentries_data=None,
        )
        with patch.object(self.hass.config_entries, "async_setup", return_value=True):
            await self.hass.config_entries.async_add(entry)
        device = dr.async_get(self.hass).async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={("androidtv_remote", "browser")},
        )
        area = ar.async_get(self.hass).async_create("Browser room")
        dr.async_get(self.hass).async_update_device(device.id, area_id=area.id)
        entity = er.async_get(self.hass).async_get_or_create(
            "remote",
            "androidtv_remote",
            "browser",
            config_entry=entry,
            device_id=device.id,
            suggested_object_id="televizor",
        )
        self.assertEqual(entity.entity_id, "remote.televizor")
        self.hass.states.async_set(entity.entity_id, "on")
        self.hass.states.async_set(
            "group.browser", "on", {"entity_id": [entity.entity_id]}
        )
        button = er.async_get(self.hass).async_get_or_create(
            "button", "test", "shared-button", suggested_object_id="shared_button"
        )
        er.async_get(self.hass).async_update_entity(button.entity_id, area_id=area.id)
        self.hass.states.async_set(button.entity_id, "unknown")
        return device.id, area.id

    async def test_indirect_android_targets_release_before_the_next_key(self) -> None:
        device_id, area_id = await self.android_area()
        for number, target in enumerate(
            (
                {"entity_id": "all"},
                {"device_id": device_id},
                {"area_id": area_id},
                {"entity_id": "group.browser"},
            )
        ):
            with self.subTest(target=target):
                press_id = f"target-{number}"
                await self.first(press_id=press_id)
                await self.repeat(press_id=press_id)
                await self.native_started()
                await self.controller.async_dispatch(
                    {
                        "domain": "remote",
                        "service": "send_command",
                        "service_data": {**target, "command": "KEYCODE_DPAD_CENTER"},
                    }
                )
                self.assertEqual(
                    self.api.calls[-2:],
                    [
                        ("KEYCODE_DPAD_DOWN", "END_LONG"),
                        ("KEYCODE_DPAD_CENTER", "SHORT"),
                    ],
                )
                self.assertFalse(self.hold.active)
                self.api.calls.clear()

    async def test_shared_area_button_does_not_release_or_block_native_holds(
        self,
    ) -> None:
        _, area_id = await self.android_area()
        entered, release = asyncio.Event(), asyncio.Event()

        async def button(_call) -> None:
            entered.set()
            await release.wait()

        self.hass.services.async_register("button", "press", button)
        await self.first()
        await self.repeat()
        await self.native_started()
        pending = self.hass.async_create_task(
            self.controller.async_dispatch(
                {
                    "domain": "button",
                    "service": "press",
                    "service_data": {"area_id": area_id},
                }
            )
        )
        try:
            async with asyncio.timeout(3):
                await entered.wait()
                self.assertTrue(self.hold.active)
                self.assertEqual(
                    self.api.calls[-1], ("KEYCODE_DPAD_DOWN", "START_LONG")
                )
                self.api.calls.clear()
                await self.first("left", "during-button")
                await self.repeat("left", "during-button")
                await self.native_started()
                self.assertEqual(
                    self.api.calls,
                    [
                        ("KEYCODE_DPAD_DOWN", "END_LONG"),
                        ("KEYCODE_DPAD_LEFT", "SHORT"),
                        ("KEYCODE_DPAD_LEFT", "START_LONG"),
                    ],
                )
                release.set()
                await pending
                self.assertTrue(self.hold.active)
                self.assertEqual(
                    self.api.calls[-1], ("KEYCODE_DPAD_LEFT", "START_LONG")
                )
        finally:
            release.set()
            await asyncio.gather(pending, return_exceptions=True)

    async def test_indirect_permission_checks_precede_native_release(self) -> None:
        device_id, area_id = await self.android_area()
        permissions = SimpleNamespace(
            check_entity=lambda entity, _policy: entity != "remote.televizor"
        )
        user = SimpleNamespace(is_admin=False, permissions=permissions)
        self.hass.auth = SimpleNamespace(async_get_user=AsyncMock(return_value=user))
        await self.first()
        await self.repeat()
        await self.native_started()
        before = list(self.api.calls)
        for selector in ({"device_id": device_id}, {"area_id": area_id}):
            with self.subTest(selector=selector), self.assertRaises(Unauthorized):
                await self.hass.services.async_call(
                    "ekf_appliances",
                    "remote_dispatch",
                    {
                        "domain": "remote",
                        "service": "send_command",
                        "service_data": {**selector, "command": "KEYCODE_DPAD_CENTER"},
                    },
                    blocking=True,
                    context=Context(user_id="limited"),
                )
            self.assertEqual(self.api.calls, before)
            self.assertTrue(self.hold.active)
        permissions.check_entity = lambda entity, _policy: entity == "remote.televizor"
        with self.subTest(selector="denied-area-peer"), self.assertRaises(Unauthorized):
            await self.hass.services.async_call(
                "ekf_appliances",
                "remote_dispatch",
                {
                    "domain": "remote",
                    "service": "send_command",
                    "service_data": {
                        "area_id": area_id,
                        "command": "KEYCODE_DPAD_CENTER",
                    },
                },
                blocking=True,
                context=Context(user_id="limited"),
            )
        self.assertEqual(self.api.calls, before)
        self.assertTrue(self.hold.active)
        inserted = False

        async def changing_area(_user_id) -> SimpleNamespace:
            nonlocal inserted
            if not inserted:
                inserted = True
                late = er.async_get(self.hass).async_get_or_create(
                    "button", "test", "late-denied", suggested_object_id="late_denied"
                )
                er.async_get(self.hass).async_update_entity(
                    late.entity_id, area_id=area_id
                )
            return user

        permissions.check_entity = lambda entity, _policy: (
            entity != "button.late_denied"
        )
        self.hass.auth.async_get_user = AsyncMock(side_effect=changing_area)
        with self.subTest(selector="area-changed-during-auth"):
            result = await self.hass.services.async_call(
                "ekf_appliances",
                "remote_dispatch",
                {
                    "domain": "remote",
                    "service": "send_command",
                    "service_data": {
                        "area_id": area_id,
                        "command": "KEYCODE_DPAD_CENTER",
                    },
                },
                blocking=True,
                return_response=True,
                context=Context(user_id="limited"),
            )
            self.assertEqual(result, {"sent": False})
            self.assertEqual(self.api.calls, before)
            self.assertTrue(self.hold.active)
        self.hass.auth.async_get_user = AsyncMock(return_value=user)
        # HA's literal-all handler owns filtering of permitted peers. Forward
        # that payload unchanged, without releasing the denied browser target.
        self.hass.states.async_set("remote.permitted_peer", "on")
        permissions.check_entity = lambda entity, _policy: (
            entity == "remote.permitted_peer"
        )
        self.hass.services.async_register("remote", "send_command", self.capture)
        with self.subTest(selector="mixed-all"):
            await self.hass.services.async_call(
                "ekf_appliances",
                "remote_dispatch",
                {
                    "domain": "remote",
                    "service": "send_command",
                    "service_data": {
                        "entity_id": "all",
                        "command": "KEYCODE_DPAD_CENTER",
                    },
                },
                blocking=True,
                context=Context(user_id="limited"),
            )
            self.assertIn(
                (
                    "remote.send_command",
                    {"entity_id": "all", "command": "KEYCODE_DPAD_CENTER"},
                ),
                self.calls,
            )
            self.assertEqual(self.api.calls, before)
            self.assertTrue(self.hold.active)
        # A permitted media service keeps its native authorization policy;
        # releasing a browser hold must not require an unrelated remote grant.
        permissions.check_entity = lambda entity, _policy: (
            entity == "media_player.televizor"
        )
        with self.subTest(selector="media-only"):
            await self.hass.services.async_call(
                "ekf_appliances",
                "remote_dispatch",
                {
                    "domain": "media_player",
                    "service": "volume_up",
                    "service_data": {"entity_id": "media_player.televizor"},
                },
                blocking=True,
                context=Context(user_id="limited"),
            )
            self.assertEqual(self.api.calls[-1], ("KEYCODE_DPAD_DOWN", "END_LONG"))
            self.assertIn(
                ("media_player.volume_up", {"entity_id": "media_player.televizor"}),
                self.calls,
            )

    async def test_app_change_during_permission_check_prevents_native_start(
        self,
    ) -> None:
        await self.first()
        original = self.controller._async_check_control

        async def check(entity) -> None:
            await original(entity)
            self.api.app("com.google.android.youtube.tv")

        self.controller._async_check_control = check
        await self.repeat()
        for _ in range(20):
            await asyncio.sleep(0)
        self.assertEqual(self.api.calls, [("KEYCODE_DPAD_DOWN", "SHORT")])
        self.assertFalse(self.hold.active)


if __name__ == "__main__":
    unittest.main()
