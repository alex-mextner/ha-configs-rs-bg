# Copyright (C) 2026 alex-mextner
"""Exercise browser key leases with inert native APIs and a monotonic clock."""

from __future__ import annotations

import asyncio
import importlib.util
import sys
import unittest
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable

from test_navigation_hold import Clock, NavigationHold

SPEC = importlib.util.spec_from_file_location(
    "browser_navigation_under_test",
    Path(__file__).resolve().parents[2]
    / "custom_components/ekf_appliances/browser_navigation.py",
)
MODULE = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = MODULE
SPEC.loader.exec_module(MODULE)
BrowserNavigation = MODULE.BrowserNavigation
BrowserTarget = MODULE.BrowserTarget
BROWSER = "com.yandex.browser.tv"


class ConnectionObserver:
    """Expose only the installed extension's public observation contract."""

    def __init__(self) -> None:
        self.status = "idle"
        self.callbacks = set()

    def subscribe(self, callback) -> Callable[[], None]:
        self.callbacks.add(callback)
        return lambda: self.callbacks.discard(callback)

    async def async_snapshot(self) -> dict:
        return {"status": self.status}

    def connected(self, *, value) -> None:
        self.status = "idle" if value else "unavailable"
        for callback in tuple(self.callbacks):
            callback({"status": self.status})


class NativeApi:
    """Model the public native API, including partial transport failures."""

    def __init__(self) -> None:
        self.current_app = BROWSER
        self.keyboard = ConnectionObserver()
        self.app_callbacks, self.available_callbacks = [], []
        self.calls = []
        self.fail = set()

    def add_current_app_updated_callback(self, callback) -> None:
        self.app_callbacks.append(callback)

    def remove_current_app_updated_callback(self, callback) -> None:
        self.app_callbacks.remove(callback)

    def add_is_available_updated_callback(self, callback) -> None:
        self.available_callbacks.append(callback)

    def remove_is_available_updated_callback(self, callback) -> None:
        self.available_callbacks.remove(callback)

    def app(self, value) -> None:
        self.current_app = value
        for callback in tuple(self.app_callbacks):
            callback(value)

    def available(self, value) -> None:
        self.keyboard.connected(value=value)
        for callback in tuple(self.available_callbacks):
            callback(value)

    def send_key_command(self, key, direction="SHORT") -> None:
        self.calls.append((key, direction))
        if direction in self.fail:
            raise ConnectionError


class BrowserNavigationTests(unittest.IsolatedAsyncioTestCase):
    """Check real adapter and scheduler behavior without device traffic."""

    async def asyncSetUp(self) -> None:
        self.clock, self.api, self.tasks = Clock(), NativeApi(), []
        self.target = BrowserTarget(
            self.api, "remote.android", "media_player.android", available=True
        )

        def spawn(coroutine) -> asyncio.Task:
            task = asyncio.create_task(coroutine)
            self.tasks.append(task)
            return task

        async def send(direction, _target, current) -> bool:
            press = self.browser.for_press(self.hold.identity[0])
            if press is None:
                if current():
                    self.api.send_key_command(f"KEYCODE_DPAD_{direction.upper()}")
                return current()
            if not press.short_sent:
                return current()
            if not current() or not self.browser.start(press):
                return False
            try:
                await asyncio.Future()
            finally:
                self.browser.release(press)

        self.hold = NavigationHold(
            clock=lambda: self.clock.now,
            schedule=self.clock.schedule,
            spawn=spawn,
            send=send,
        )
        self.browser = BrowserNavigation(lambda: self.target, self.hold.cancel, spawn)
        self.hold.cancelled = self.browser.cancelled
        self.browser.refresh()
        await asyncio.sleep(0)

    async def asyncTearDown(self) -> None:
        await self.hold.async_close()
        await self.browser.async_close()
        await asyncio.gather(*self.tasks, return_exceptions=True)

    def short(self, press_id="press", direction="down") -> None:
        key = f"KEYCODE_DPAD_{direction.upper()}"
        self.target.api.send_key_command(key)
        self.browser.note_short_sent(
            press_id,
            "remote",
            "send_command",
            {"entity_id": [self.target.remote_id], "command": key, "delay_secs": 0},
        )

    def capture(self, press_id="press", direction="down", *, initial=True) -> bool:
        self.browser.capture(direction, press_id, ("tv", False))
        consumed = self.hold.capture(direction, press_id, self.clock.now, ("tv", False))
        if not consumed and initial:
            self.short(press_id, direction)
        return consumed

    async def start(self, press_id="press", direction="down") -> None:
        self.assertFalse(self.capture(press_id, direction))
        await self.clock.advance(0.216)
        self.assertTrue(self.capture(press_id, direction))
        await asyncio.sleep(0)

    async def test_verified_hold_is_one_start_and_watchdog_releases_once(self) -> None:
        await self.start()
        for _ in range(15):
            await self.clock.advance(0.108)
            self.capture()
        self.assertEqual(
            self.api.calls,
            [("KEYCODE_DPAD_DOWN", "SHORT"), ("KEYCODE_DPAD_DOWN", "START_LONG")],
        )
        await self.clock.advance(0.230)
        self.assertEqual(self.api.calls[-1], ("KEYCODE_DPAD_DOWN", "END_LONG"))
        count = len(self.api.calls)
        await self.clock.advance(2)
        self.assertEqual(len(self.api.calls), count)
        self.assertFalse(self.hold.active)

    async def test_distinct_rapid_taps_never_start_native_hold(self) -> None:
        for number in range(4):
            self.capture(f"tap-{number}")
            await self.clock.advance(0.080)
        await self.clock.advance(1)
        self.assertEqual(self.api.calls, [("KEYCODE_DPAD_DOWN", "SHORT")] * 4)

    async def test_delayed_or_unmatched_initial_dispatch_cannot_be_overtaken(
        self,
    ) -> None:
        self.capture(initial=False)
        await self.clock.advance(0.216)
        self.capture()
        await asyncio.sleep(0)
        for _ in range(3):
            self.browser.note_short_sent(
                "different-press",
                "remote",
                "send_command",
                {"entity_id": ["remote.android"], "command": "KEYCODE_DPAD_DOWN"},
            )
            await self.clock.advance(0.108)
            self.capture()
        self.assertEqual(self.api.calls, [])
        self.short()
        await self.clock.advance(0.108)
        self.capture()
        self.assertEqual(
            self.api.calls,
            [("KEYCODE_DPAD_DOWN", "SHORT"), ("KEYCODE_DPAD_DOWN", "START_LONG")],
        )

    async def test_direction_change_releases_before_new_short_and_start(self) -> None:
        await self.start()
        self.capture("new-press", "left")
        # No event-loop yield is needed for the old key's release.
        self.assertEqual(
            self.api.calls[-2:],
            [("KEYCODE_DPAD_DOWN", "END_LONG"), ("KEYCODE_DPAD_LEFT", "SHORT")],
        )
        await self.clock.advance(0.216)
        self.capture("new-press", "left")
        await asyncio.sleep(0)
        self.assertEqual(self.api.calls[-1], ("KEYCODE_DPAD_LEFT", "START_LONG"))
        self.assertEqual(self.api.calls.count(("KEYCODE_DPAD_DOWN", "END_LONG")), 1)

    async def test_old_same_key_cleanup_cannot_release_the_new_press(self) -> None:
        await self.start()
        old = self.browser._held
        self.capture("second")
        await self.clock.advance(0.216)
        self.capture("second")
        await asyncio.sleep(0)
        self.browser.release(old)
        self.assertEqual(self.api.calls[-1], ("KEYCODE_DPAD_DOWN", "START_LONG"))
        self.assertEqual(self.api.calls.count(("KEYCODE_DPAD_DOWN", "END_LONG")), 1)

    async def test_app_switch_releases_and_old_press_cannot_adopt_browser_again(
        self,
    ) -> None:
        await self.start()
        self.api.app("com.google.android.youtube.tv")
        self.assertEqual(self.api.calls[-1], ("KEYCODE_DPAD_DOWN", "END_LONG"))
        self.api.app(BROWSER)
        self.capture(initial=False)
        self.assertIsNone(self.browser.for_press("press"))
        self.capture("fresh")
        self.assertIsNotNone(self.browser.for_press("fresh"))

    async def test_reconnect_requires_current_protocol_app_and_new_press(self) -> None:
        await self.start()
        self.api.available(value=False)
        self.assertEqual(self.api.calls[-1], ("KEYCODE_DPAD_DOWN", "END_LONG"))
        # HA's cached app_id could still say Yandex; the new protocol does not.
        self.api.current_app = ""
        self.api.available(value=True)
        self.capture("before-app-report", initial=False)
        self.assertIsNone(self.browser.for_press("before-app-report"))
        self.api.app(BROWSER)
        self.capture("before-app-report", initial=False)
        self.assertIsNone(self.browser.for_press("before-app-report"))
        self.capture("after-app-report")
        self.assertIsNotNone(self.browser.for_press("after-app-report"))
        # An app report arriving before availability is equally valid.
        self.api.available(value=False)
        self.api.app(BROWSER)
        self.api.available(value=True)
        self.capture("app-before-available")
        self.assertIsNotNone(self.browser.for_press("app-before-available"))

    async def test_replaced_api_releases_original_and_ignores_old_callbacks(
        self,
    ) -> None:
        await self.start()
        old_callback = self.api.app_callbacks[0]
        replacement = NativeApi()
        self.target = BrowserTarget(
            replacement, "remote.renamed", "media_player.renamed", available=True
        )
        self.browser.refresh()
        await asyncio.sleep(0)
        self.assertEqual(self.api.calls[-1], ("KEYCODE_DPAD_DOWN", "END_LONG"))
        self.assertEqual(replacement.calls, [])
        self.assertEqual(self.api.app_callbacks, [])
        self.capture("replacement")
        old_callback("unrelated")
        self.assertIsNotNone(self.browser.for_press("replacement"))

    async def test_transport_failures_are_bounded_and_fail_closed_for_session(
        self,
    ) -> None:
        for failed in ("START_LONG", "END_LONG"):
            with self.subTest(failed=failed):
                self.api.fail.clear()
                self.api.available(value=False)
                self.api.available(value=True)
                identity = f"failure-{failed}"
                self.capture(identity)
                press = self.browser.for_press(identity)
                if failed == "START_LONG":
                    self.api.fail.add(failed)
                    with self.assertRaises(MODULE.BrowserCommandError):
                        self.browser.start(press)
                else:
                    self.assertTrue(self.browser.start(press))
                    self.api.fail.add(failed)
                    with self.assertLogs(MODULE.__name__, level="WARNING"):
                        self.hold.cancel()
                count = len(self.api.calls)
                self.browser.release()
                self.capture(f"blocked-{failed}", initial=False)
                self.assertIsNone(self.browser.for_press(f"blocked-{failed}"))
                self.assertEqual(len(self.api.calls), count)
        self.api.fail.clear()

    async def test_other_android_command_and_unload_release_before_returning(
        self,
    ) -> None:
        await self.start()
        dispatch = self.browser.before_dispatch(["media_player.android"])
        self.assertEqual(self.api.calls[-1], ("KEYCODE_DPAD_DOWN", "END_LONG"))
        self.browser.after_dispatch(dispatch)
        await self.start("after-command")
        self.browser.close()
        self.assertEqual(self.api.calls[-1], ("KEYCODE_DPAD_DOWN", "END_LONG"))
        self.assertEqual(self.api.app_callbacks, [])
        self.assertEqual(self.api.available_callbacks, [])

    async def test_android_observation_does_not_cancel_projector_navigation(
        self,
    ) -> None:
        self.browser.capture("down", "projector", ("projector", False))
        self.hold.capture("down", "projector", self.clock.now, ("projector", False))
        await self.clock.advance(0.216)
        self.hold.capture("down", "projector", self.clock.now, ("projector", False))
        await asyncio.sleep(0)
        identity = self.hold.identity
        self.api.available(value=False)
        self.assertTrue(self.hold.active)
        self.assertEqual(self.hold.identity, identity)
        self.api.available(value=True)
        replacement = NativeApi()
        self.target = BrowserTarget(
            replacement, "remote.android", "media_player.android", available=True
        )
        self.browser.refresh()
        await asyncio.sleep(0)
        self.assertTrue(self.hold.active)
        self.assertEqual(self.hold.identity, identity)
        await self.clock.advance(0.108)
        self.assertTrue(
            self.hold.capture("down", "projector", self.clock.now, ("projector", False))
        )

    async def test_unconfigured_android_target_is_optional(self) -> None:
        self.assertIsNone(MODULE.AndroidBrowserTarget(None, None)())

    async def test_initial_off_then_on_same_connection_can_use_browser(self) -> None:
        await self.browser.async_close()
        self.target = BrowserTarget(
            self.api, "remote.android", "media_player.android", available=False
        )
        self.browser = BrowserNavigation(
            lambda: self.target, self.hold.cancel, self.hold.spawn
        )
        self.hold.cancelled = self.browser.cancelled
        self.browser.refresh()
        await asyncio.sleep(0)
        self.assertIsNone(self.browser.refresh())
        self.target = BrowserTarget(
            self.api, "remote.android", "media_player.android", available=True
        )
        self.capture("powered-on")
        self.assertIsNotNone(self.browser.for_press("powered-on"))

    async def test_cached_on_does_not_override_disconnected_initial_snapshot(
        self,
    ) -> None:
        await self.browser.async_close()
        self.api.keyboard.status = "unavailable"
        self.browser = BrowserNavigation(
            lambda: self.target, self.hold.cancel, self.hold.spawn
        )
        self.hold.cancelled = self.browser.cancelled
        self.browser.refresh()
        await asyncio.sleep(0)
        self.capture("cached-on", initial=False)
        self.assertIsNone(self.browser.for_press("cached-on"))
        self.assertEqual(self.api.calls, [])

    async def test_late_initial_snapshot_cannot_override_disconnect_or_unload(
        self,
    ) -> None:
        await self.browser.async_close()
        entered, finish = asyncio.Event(), asyncio.Event()

        async def delayed_snapshot() -> dict:
            entered.set()
            await finish.wait()
            return {"status": "idle"}

        self.api.keyboard.async_snapshot = delayed_snapshot
        self.browser = BrowserNavigation(
            lambda: self.target, self.hold.cancel, self.hold.spawn
        )
        self.hold.cancelled = self.browser.cancelled
        self.browser.refresh()
        await entered.wait()
        self.api.available(value=False)
        finish.set()
        await asyncio.sleep(0)
        self.assertIsNone(self.browser.refresh())
        await self.browser.async_close()
        self.assertEqual(self.api.keyboard.callbacks, set())


if __name__ == "__main__":
    unittest.main()
