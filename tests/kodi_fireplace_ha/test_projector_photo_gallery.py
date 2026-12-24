# Copyright (C) 2026 alex-mextner
"""Exercise cancellation in the actual gallery YAML with HA's Script engine."""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from homeassistant import loader
from homeassistant.core import Context, HomeAssistant, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import frame
from homeassistant.helpers.script import Script, script_stack_cv
from homeassistant.helpers.template import Template
from test_living_room_fireplace import load_package, short_timeouts

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/host"))
from ha_host_media_intent import MediaIntentCoordinator  # noqa: E402
from ha_host_photo_gallery import GalleryError, PhotoGallery  # noqa: E402

REQUEST = "input_text.projector_gallery_request"
ACTIVE = "input_text.projector_gallery_active_request"
PROJECTOR = "media_player.projector"


class GalleryScriptTests(unittest.IsolatedAsyncioTestCase):
    """Keep YAML and cancellation real; stub only service/device boundaries."""

    async def asyncSetUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.hass = HomeAssistant(self.temp.name)
        loader.async_setup(self.hass)
        frame.async_setup(self.hass)
        self.calls, self.scripts = [], {}
        self.begin_entered, self.begin_release = asyncio.Event(), asyncio.Event()
        self.begin_release.set()
        self.block_first_begin = False
        self.configure_host_admission()
        self.preparing, self.release = asyncio.Event(), asyncio.Event()
        self.intent_written = asyncio.Event()
        self.stop_intent_written = asyncio.Event()
        self.power_entered, self.power_release = asyncio.Event(), asyncio.Event()
        self.power_release.set()
        self.off_after_power = False
        self.status_unavailable = False
        self.release.set()
        self.open_entered, self.open_release = asyncio.Event(), asyncio.Event()
        self.status_entered, self.status_release = asyncio.Event(), asyncio.Event()
        self.open_release.set()
        self.status_release.set()
        self.block_first_status = False
        self.prepare_error = False
        self.prepare_reason = "no_eligible_photos"
        self.control_rejected = False
        self.control_rejected_request = None
        self.cancelled_requests = set()
        self.status_cancelled = False
        self.control_response_error = False
        self.open_is_owned = True
        self.open_response_error = False
        self.open_rejected = False
        self.open_definitely_rejected = False
        self.delayed_open = False
        self.pending_open = None
        self.playing_request = None
        self.delayed_status = 0
        self.fail_after_confirmation = False
        self.confirmed_status = False
        self.available, self.active = True, False
        self.hass.states.async_set(REQUEST, "")
        self.hass.states.async_set(ACTIVE, "")
        self.hass.states.async_set(
            PROJECTOR, "off", {"power_intent_revision": "epoch:0"}
        )
        self.hass.states.async_set("media_player.home", "idle")
        self.hass.states.async_set("sensor.kodi_service_state", "on")
        self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "on")
        for domain, service in [
            ("rest_command", "host_projector_photo_gallery"),
            ("rest_command", "host_projector_photo_gallery_status"),
            ("rest_command", "host_projector_photo_gallery_actor"),
            ("input_text", "set_value"),
            ("script", "projector_start_for_playback"),
            ("script", "turn_off"),
            ("kodi", "call_method"),
            ("persistent_notification", "create"),
            ("persistent_notification", "dismiss"),
        ]:
            self.hass.services.async_register(
                domain,
                service,
                self.boundary,
                supports_response=SupportsResponse.OPTIONAL,
            )
        package = load_package(ROOT / "packages/projector_photo_gallery.yaml")
        for name, config in package["script"].items():
            self.register_script(name, config)

    def configure_host_admission(self) -> None:
        self.host_gallery = PhotoGallery(
            Path(self.temp.name), lambda *_args, **_kwargs: None
        )
        self.host_media = MediaIntentCoordinator(
            Path(self.temp.name) / "media-intent.json",
            SimpleNamespace(
                ready=lambda: True,
                gallery_request=lambda _deadline: self.hass.states.get(REQUEST).state,
            ),
            lambda *_args: [],
            cancel_fireplace=lambda _identity: None,
            fireplace_identity=lambda: "",
        )
        self.host_gallery.coordinate_begin = self.host_media.gallery_begin
        self.prepared_epochs = {}

    def register_script(self, name: str, config: dict) -> None:
        sequence = short_timeouts(config["sequence"])

        def shorten_delays(value: Any) -> None:
            if isinstance(value, dict):
                if "delay" in value:
                    value["delay"] = {"milliseconds": 1}
                for child in value.values():
                    shorten_delays(child)
            elif isinstance(value, list):
                for child in value:
                    shorten_delays(child)

        shorten_delays(sequence)
        script = Script(
            self.hass,
            cv.SCRIPT_SCHEMA(sequence),
            name,
            "script",
            script_mode=config.get("mode", "single"),
        )
        self.scripts[name] = script

        async def run(call: Any) -> Any:
            if stack := script_stack_cv.get():
                script_stack_cv.set(stack.copy())
            result = await script.async_run(dict(call.data), context=call.context)
            response = result.service_response if result else None
            return (response or {}) if call.return_response else None

        self.hass.services.async_register(
            "script", name, run, supports_response=SupportsResponse.OPTIONAL
        )

    async def boundary(self, call: Any) -> Any:
        action, data = f"{call.domain}.{call.service}", dict(call.data)
        self.calls.append((action, data))
        handlers = {
            "input_text.set_value": self.set_text,
            "script.turn_off": self.stop_script,
            "script.projector_start_for_playback": self.power_on,
            "rest_command.host_projector_photo_gallery": self.photo_request,
            "rest_command.host_projector_photo_gallery_status": self.photo_request,
            "rest_command.host_projector_photo_gallery_actor": self.photo_actor,
            "kodi.call_method": self.kodi_command,
        }
        result = await handlers.get(action, self.ignore)(data)
        return result if call.return_response else None

    async def ignore(self, _data: dict) -> dict:
        return {}

    async def set_text(self, data: dict) -> None:
        entity = data["entity_id"]
        for target in entity if isinstance(entity, list) else [entity]:
            self.hass.states.async_set(target, data["value"])
            if target == REQUEST:
                (
                    self.intent_written if data["value"] else self.stop_intent_written
                ).set()

    async def stop_script(self, data: dict) -> None:
        entity = data["entity_id"]
        for target in entity if isinstance(entity, list) else [entity]:
            await self.scripts[target.removeprefix("script.")].async_stop()

    async def power_on(self, _data: dict) -> dict:
        self.power_entered.set()
        await self.power_release.wait()
        if self.hass.states.get(PROJECTOR).state == "off":
            self.hass.states.async_set(
                PROJECTOR,
                "idle",
                {"power_intent_revision": "epoch:1", "last_power_intent": True},
            )
        if self.off_after_power:
            self.hass.states.async_set(
                PROJECTOR,
                "off",
                {"power_intent_revision": "epoch:2", "last_power_intent": False},
            )
        return {"ready": True}

    async def photo_actor(self, data: dict) -> dict:
        request, action = data["gallery_request_id"], data["gallery_action"]
        if action == "begin":
            if self.block_first_begin:
                self.block_first_begin = False
                self.begin_entered.set()
                await self.begin_release.wait()
            return {
                "status": 200,
                "content": self.host_gallery.command(
                    {"action": "begin", "request_id": request}
                ),
            }
        if action != "open":
            return await self.photo_control(request, action)
        try:
            self.host_gallery.require_epoch(self.prepared_epochs[request])
        except GalleryError as error:
            return {
                "status": 200,
                "content": {"ok": False, "request_id": request, "error": str(error)},
            }
        command = {"method": "Player.Open", "request_id": request}
        self.calls.append(("kodi.call_method", command))
        await self.kodi_command(command)
        if self.open_definitely_rejected:
            self.status_cancelled = True
            return {
                "status": 200,
                "content": {
                    "ok": False,
                    "not_dispatched": True,
                    "error": "kodi_open_rejected",
                    "request_id": request,
                },
            }
        return {
            "status": 200,
            "content": {"ok": True, "dispatched": True, "request_id": request},
        }

    async def photo_control(self, request: str, action: str) -> dict:
        if self.control_rejected or request == self.control_rejected_request:
            return {
                "status": 200,
                "content": {
                    "ok": False,
                    "request_id": request,
                    "error": "kodi_unavailable",
                },
            }
        if action == "stop":
            self.cancelled_requests.add(request)
        observed = await self.photo_request({"gallery_request_id": request})
        if observed["content"].get("ok") is not True or not observed["content"].get(
            "active"
        ):
            return observed
        command = {
            "method": "Player.Stop" if action == "stop" else "Player.GoTo",
            "playerid": 2,
        }
        if action != "stop":
            command["to"] = action
        self.calls.append(("kodi.call_method", command))
        await self.kodi_command(command)
        if self.control_response_error:
            error_message = "Control response lost after dispatch"
            raise HomeAssistantError(error_message)
        return await self.photo_request({"gallery_request_id": request})

    async def prepare_request(self, request: str) -> dict:
        self.preparing.set()
        await self.release.wait()
        try:
            self.prepared_epochs[request] = self.host_gallery.accepted_epoch(request)
        except GalleryError as error:
            return {
                "status": 200,
                "content": {
                    "ok": False,
                    "request_id": request,
                    "error": str(error),
                },
            }
        if self.prepare_error:
            error_message = "Bridge unavailable"
            raise HomeAssistantError(error_message)
        return {
            "status": 200,
            "content": {
                "ok": self.available,
                "request_id": request,
                "count": 1 if self.available else 0,
                "directory": "/private/verified-session",
                "error": self.prepare_reason if not self.available else None,
            },
        }

    async def photo_request(self, data: dict) -> dict:
        request = data["gallery_request_id"]
        if data.get("gallery_action", "status") == "prepare":
            return await self.prepare_request(request)
        if self.pending_open == request:
            return {
                "status": 200,
                "content": {
                    "ok": False,
                    "request_id": request,
                    "error": "gallery_open_pending",
                },
            }
        if self.status_unavailable:
            error_message = "Status unavailable"
            raise HomeAssistantError(error_message)
        if self.block_first_status:
            self.block_first_status = False
            self.status_entered.set()
            await self.status_release.wait()
        if self.delayed_status:
            self.delayed_status -= 1
            return {
                "status": 200,
                "content": {"ok": True, "active": False, "request_id": request},
            }
        if self.fail_after_confirmation and self.confirmed_status:
            self.active, self.playing_request = True, "foreign"
            error_message = "Reconciliation status unavailable"
            raise HomeAssistantError(error_message)
        owned = self.active and self.playing_request in (None, request)
        self.confirmed_status = self.confirmed_status or owned
        return {
            "status": 200,
            "content": {
                "ok": True,
                "active": owned,
                "request_id": request,
                "cancelled": self.status_cancelled,
            },
        }

    async def kodi_command(self, data: dict) -> None:
        if data["method"] == "Player.Open":
            self.open_entered.set()
            request = data.get("request_id", self.hass.states.get(REQUEST).state)
            await self.open_release.wait()
            if self.open_rejected:
                error_message = "Open rejected before playback"
                raise HomeAssistantError(error_message)
            if self.open_definitely_rejected:
                return
            if self.delayed_open:
                self.pending_open = request
                return
            self.active = self.open_is_owned
            self.playing_request = request if self.active else "foreign"
            if self.open_response_error:
                error_message = "Open response lost after dispatch"
                raise HomeAssistantError(error_message)
        elif data["method"] == "Player.Stop":
            self.active = False

    async def asyncTearDown(self) -> None:
        self.begin_release.set()
        self.release.set()
        self.open_release.set()
        self.status_release.set()
        self.power_release.set()
        for script in self.scripts.values():
            await script.async_stop()
        await self.hass.async_stop()
        self.temp.cleanup()

    async def call(self, script: str) -> None:
        await self.hass.services.async_call(
            "script", script, {}, blocking=True, context=Context()
        )

    def power_calls(self) -> list:
        return [
            data
            for action, data in self.calls
            if action == "script.projector_start_for_playback"
        ]

    def kodi_calls(self) -> list:
        return [data for action, data in self.calls if action == "kodi.call_method"]

    async def test_reversed_host_admission_keeps_the_newest_published_request(
        self,
    ) -> None:
        self.block_first_begin = True
        self.begin_release.clear()
        older = asyncio.create_task(self.call("family_photos_projector"))
        await self.begin_entered.wait()
        older_id = self.hass.states.get(REQUEST).state
        await self.call("family_photos_projector")
        newest_id = self.hass.states.get(REQUEST).state
        self.assertNotEqual(older_id, newest_id)
        self.begin_release.set()
        await older
        self.assertEqual(self.playing_request, newest_id)
        self.assertEqual(self.hass.states.get(ACTIVE).state, newest_id)
        self.assertEqual(len(self.power_calls()), 1)
        self.assertEqual(
            [call["request_id"] for call in self.kodi_calls()], [newest_id]
        )
        self.assertNotIn(older_id, self.host_gallery.accepted)
        self.assertFalse(
            any(action == "persistent_notification.create" for action, _ in self.calls)
        )

    async def test_stop_rejects_an_admission_delivered_after_cancellation(self) -> None:
        self.block_first_begin = True
        self.begin_release.clear()
        launch = asyncio.create_task(self.call("family_photos_projector"))
        await self.begin_entered.wait()
        cancelled_id = self.hass.states.get(REQUEST).state
        await self.call("projector_gallery_stop")
        self.begin_release.set()
        await launch
        self.assertEqual(self.hass.states.get(REQUEST).state, "")
        self.assertNotIn(cancelled_id, self.host_gallery.accepted)
        self.assertFalse(self.power_calls())
        self.assertFalse(self.kodi_calls())

    async def test_host_actor_template_carries_power_only_for_open(self) -> None:
        package = load_package(ROOT / "packages/projector_photo_gallery.yaml")
        template = Template(
            package["rest_command"]["host_projector_photo_gallery_actor"]["payload"],
            self.hass,
        )
        for action in ("begin", "open", "stop", "next", "previous"):
            with self.subTest(action=action):
                variables = {"gallery_action": action, "gallery_request_id": "verified"}
                expected = {"action": action, "request_id": "verified"}
                if action == "open":
                    variables["gallery_power_revision"] = "opaque:accepted"
                    expected["power_revision"] = "opaque:accepted"
                self.assertEqual(
                    json.loads(template.async_render(variables, parse_result=False)),
                    expected,
                )

    async def test_empty_selection_never_powers_devices(self) -> None:
        self.available = False
        await self.call("family_photos_projector")
        self.assertFalse(self.power_calls())
        self.assertFalse(self.kodi_calls())
        self.assertTrue(
            any(action == "persistent_notification.create" for action, _ in self.calls)
        )

    async def test_manual_off_during_prepare_wins(self) -> None:
        self.release.clear()
        launch = asyncio.create_task(self.call("family_photos_projector"))
        await self.preparing.wait()
        self.hass.states.async_set(
            PROJECTOR, "off", {"power_intent_revision": "epoch:off"}
        )
        self.release.set()
        await launch
        self.assertFalse(self.power_calls())
        self.assertFalse(self.kodi_calls())

    async def test_stop_cancels_pending_launch_and_preserves_unrelated_media(
        self,
    ) -> None:
        self.release.clear()
        launch = asyncio.create_task(self.call("family_photos_projector"))
        await self.preparing.wait()
        await self.call("projector_gallery_stop")
        self.release.set()
        await launch
        self.assertEqual(self.hass.states.get(REQUEST).state, "")
        self.assertFalse(self.power_calls())
        self.assertFalse(self.kodi_calls())

    async def test_stop_during_replacement_stops_only_owned_active_session(
        self,
    ) -> None:
        self.hass.states.async_set(ACTIVE, "previous-gallery")
        self.active = True
        self.release.clear()
        launch = asyncio.create_task(self.call("family_photos_projector"))
        await self.preparing.wait()
        await self.call("projector_gallery_stop")
        self.release.set()
        await launch
        self.assertFalse(self.power_calls())
        self.assertEqual(
            [call["method"] for call in self.kodi_calls()], ["Player.Stop"]
        )

    async def test_prepared_gallery_reaches_native_open(self) -> None:
        await self.call("family_photos_projector")
        actor = next(
            data
            for action, data in self.calls
            if action == "rest_command.host_projector_photo_gallery_actor"
            and data["gallery_action"] == "open"
        )
        self.assertEqual(actor["gallery_power_revision"], "epoch:1")
        self.assertEqual(len(self.power_calls()), 1)
        self.assertEqual(
            [call["method"] for call in self.kodi_calls()], ["Player.Open"]
        )
        self.assertEqual(
            self.hass.states.get(ACTIVE).state, self.hass.states.get(REQUEST).state
        )

    async def test_delayed_picture_confirmation_is_polled(self) -> None:
        self.delayed_status = 3
        await self.call("family_photos_projector")
        self.assertEqual(self.delayed_status, 0)
        self.assertEqual(
            self.hass.states.get(ACTIVE).state, self.hass.states.get(REQUEST).state
        )
        self.assertEqual(
            [data["method"] for data in self.kodi_calls()], ["Player.Open"]
        )

    async def test_definitive_open_rejection_notifies_and_keeps_previous_controls(
        self,
    ) -> None:
        self.hass.states.async_set(ACTIVE, "previous-gallery")
        self.active, self.playing_request = True, "previous-gallery"
        self.open_definitely_rejected = True
        await self.call("family_photos_projector")
        notifications = [
            data
            for action, data in self.calls
            if action == "persistent_notification.create"
        ]
        self.assertEqual(len(notifications), 1)
        self.assertIn("Не удалось запустить фотографии", notifications[0]["message"])  # noqa: RUF001 - exact localized message
        self.assertEqual(notifications[0]["notification_id"], "projector_photo_gallery")
        self.assertFalse(
            any(action == "persistent_notification.dismiss" for action, _ in self.calls)
        )
        self.assertEqual(self.hass.states.get(ACTIVE).state, "previous-gallery")
        self.assertTrue(self.active)
        self.assertEqual(
            [data["method"] for data in self.kodi_calls()], ["Player.Open"]
        )
        await self.call("projector_gallery_stop")
        self.assertFalse(self.active)
        self.assertEqual(
            [data["method"] for data in self.kodi_calls()],
            ["Player.Open", "Player.Stop"],
        )

    async def test_cancelled_launch_does_not_notify_a_late_definitive_rejection(
        self,
    ) -> None:
        self.open_definitely_rejected = True
        self.open_release.clear()
        launch = asyncio.create_task(self.call("family_photos_projector"))
        await self.open_entered.wait()
        stop = asyncio.create_task(self.call("projector_gallery_stop"))
        await self.stop_intent_written.wait()
        self.open_release.set()
        await asyncio.gather(launch, stop)
        self.assertFalse(
            any(action == "persistent_notification.create" for action, _ in self.calls)
        )
        self.assertFalse(
            any(action == "persistent_notification.dismiss" for action, _ in self.calls)
        )
        self.assertEqual(self.hass.states.get(ACTIVE).state, "")
        self.assertEqual(
            [data["method"] for data in self.kodi_calls()], ["Player.Open"]
        )

    async def test_failed_replacement_keeps_previous_session_controllable(self) -> None:
        self.hass.states.async_set(ACTIVE, "previous-gallery")
        self.active, self.playing_request = True, "previous-gallery"
        self.open_rejected = True
        await self.call("family_photos_projector")
        self.assertFalse(
            any(action == "persistent_notification.dismiss" for action, _ in self.calls)
        )
        self.assertEqual(self.hass.states.get(ACTIVE).state, "previous-gallery")
        self.assertTrue(self.active)
        await self.call("projector_gallery_stop")
        self.assertFalse(self.active)
        self.assertEqual(
            [data["method"] for data in self.kodi_calls()],
            ["Player.Open", "Player.Stop"],
        )

    async def test_launch_after_stopping_preparation_is_accepted(self) -> None:
        self.release.clear()
        old_launch = asyncio.create_task(self.call("family_photos_projector"))
        await self.preparing.wait()
        await self.call("projector_gallery_stop")
        self.intent_written.clear()
        new_launch = asyncio.create_task(self.call("family_photos_projector"))
        await self.intent_written.wait()
        self.release.set()
        await asyncio.gather(old_launch, new_launch)
        self.assertEqual(len(self.power_calls()), 1)
        self.assertEqual(
            [data["method"] for data in self.kodi_calls()], ["Player.Open"]
        )

    async def test_stop_invalidates_already_queued_launches(self) -> None:
        self.release.clear()
        first = asyncio.create_task(self.call("family_photos_projector"))
        await self.preparing.wait()
        self.intent_written.clear()
        second = asyncio.create_task(self.call("family_photos_projector"))
        await self.intent_written.wait()
        await self.call("projector_gallery_stop")
        self.release.set()
        await asyncio.gather(first, second)
        self.assertFalse(self.power_calls())
        self.assertFalse(self.kodi_calls())
        stopped = [
            data["entity_id"]
            for action, data in self.calls
            if action == "script.turn_off"
        ]
        self.assertNotIn("script.projector_gallery_launch", stopped)
        self.assertNotIn("script.family_photos_projector", stopped)

    async def test_newest_launch_accepts_the_previous_gallery_power_revision(
        self,
    ) -> None:
        self.power_release.clear()
        first = asyncio.create_task(self.call("family_photos_projector"))
        await self.power_entered.wait()
        self.intent_written.clear()
        newest = asyncio.create_task(self.call("family_photos_projector"))
        await self.intent_written.wait()
        self.power_release.set()
        await asyncio.gather(first, newest)
        self.assertEqual(
            [call["method"] for call in self.kodi_calls()], ["Player.Open"]
        )
        self.assertEqual(self.playing_request, self.hass.states.get(REQUEST).state)

    async def test_external_off_still_wins_over_queued_gallery_power(self) -> None:
        self.power_release.clear()
        self.off_after_power = True
        first = asyncio.create_task(self.call("family_photos_projector"))
        await self.power_entered.wait()
        self.intent_written.clear()
        newest = asyncio.create_task(self.call("family_photos_projector"))
        await self.intent_written.wait()
        self.power_release.set()
        await asyncio.gather(first, newest)
        self.assertFalse(self.kodi_calls())

    async def test_unconfirmed_dispatch_survives_failed_replacement_and_can_stop(
        self,
    ) -> None:
        self.status_unavailable = True
        await self.call("family_photos_projector")
        original = self.playing_request
        self.prepare_error = True
        await self.call("family_photos_projector")
        self.assertEqual(
            self.hass.states.get(
                "input_text.projector_gallery_dispatched_request"
            ).state,
            original,
        )
        self.status_unavailable = False
        await self.call("projector_gallery_stop")
        self.assertFalse(self.active)
        self.assertEqual(
            [call["method"] for call in self.kodi_calls()],
            ["Player.Open", "Player.Stop"],
        )

    async def test_next_day_launch_reconciles_a_retired_previous_handle(self) -> None:
        await self.call("family_photos_projector")
        previous = self.playing_request
        self.active, self.playing_request = False, None
        self.hass.states.async_set(
            PROJECTOR,
            "off",
            {"power_intent_revision": "epoch:2", "last_power_intent": False},
        )
        await self.call("family_photos_projector")
        self.assertTrue(self.active)
        self.assertNotEqual(self.playing_request, previous)
        self.assertEqual(self.playing_request, self.hass.states.get(ACTIVE).state)
        self.assertEqual(
            [call["method"] for call in self.kodi_calls()],
            ["Player.Open", "Player.Open"],
        )

    async def test_superseded_preparation_never_powers_the_room(self) -> None:
        self.available = False
        self.prepare_reason = "gallery_superseded"
        await self.call("family_photos_projector")
        self.assertFalse(self.power_calls())
        self.assertFalse(self.kodi_calls())

    async def test_rejected_picture_controls_report_the_unconfirmed_outcome(
        self,
    ) -> None:
        await self.call("family_photos_projector")
        self.control_rejected = True
        for script in (
            "projector_gallery_next",
            "projector_gallery_previous",
            "projector_gallery_stop",
        ):
            self.calls.clear()
            await self.call(script)
            self.assertTrue(self.active)
            self.assertFalse(self.kodi_calls())
            notifications = [
                data
                for action, data in self.calls
                if action == "persistent_notification.create"
            ]
            self.assertTrue(notifications)
            self.assertIn("подтвердить", notifications[-1]["message"])

    async def test_lost_stop_response_reports_uncertainty_and_retains_handle(
        self,
    ) -> None:
        await self.call("family_photos_projector")
        previous = self.playing_request
        self.control_response_error = True
        self.calls.clear()
        await self.call("projector_gallery_stop")
        self.assertFalse(self.active)
        self.assertEqual(self.hass.states.get(ACTIVE).state, previous)
        self.assertTrue(
            any(action == "persistent_notification.create" for action, _ in self.calls)
        )

    async def test_poll_timeout_requests_cancellation_and_keeps_pending_dispatch(
        self,
    ) -> None:
        self.delayed_open = True
        await self.call("family_photos_projector")
        request = self.pending_open
        self.assertIsNotNone(request)
        stops = [
            data
            for action, data in self.calls
            if action == "rest_command.host_projector_photo_gallery_actor"
            and data["gallery_action"] == "stop"
        ]
        self.assertTrue(stops)
        self.assertEqual(stops[-1]["gallery_request_id"], request)
        self.assertEqual(
            self.hass.states.get(
                "input_text.projector_gallery_dispatched_request"
            ).state,
            request,
        )
        self.assertFalse(self.active)
        self.assertEqual(
            [call["method"] for call in self.kodi_calls()], ["Player.Open"]
        )

    async def test_host_supersession_cannot_be_reported_as_successful_gallery(
        self,
    ) -> None:
        self.status_cancelled = True
        await self.call("family_photos_projector")
        self.assertFalse(self.active)
        self.assertEqual(self.hass.states.get(ACTIVE).state, "")
        self.assertEqual(
            [call["method"] for call in self.kodi_calls()],
            ["Player.Open", "Player.Stop"],
        )
        self.assertFalse(
            any(action == "persistent_notification.dismiss" for action, _ in self.calls)
        )

    async def test_stop_attempts_pending_cancellation_when_active_stop_fails_after_restart(
        self,
    ) -> None:
        self.hass.states.async_set(ACTIVE, "old-active")
        self.hass.states.async_set(
            "input_text.projector_gallery_dispatched_request", "late-pending"
        )
        self.hass.states.async_set(REQUEST, "late-pending")
        self.active, self.playing_request = True, "old-active"
        self.pending_open = "late-pending"
        self.control_rejected_request = "old-active"
        await self.call("projector_gallery_stop")
        stops = [
            data["gallery_request_id"]
            for action, data in self.calls
            if action == "rest_command.host_projector_photo_gallery_actor"
            and data["gallery_action"] == "stop"
        ]
        self.assertEqual(stops, ["old-active", "late-pending"])
        self.assertIn("late-pending", self.cancelled_requests)
        self.assertEqual(self.hass.states.get(REQUEST).state, "")
        self.assertEqual(self.hass.states.get(ACTIVE).state, "old-active")
        self.assertEqual(
            self.hass.states.get(
                "input_text.projector_gallery_dispatched_request"
            ).state,
            "late-pending",
        )
        self.assertTrue(
            any(action == "persistent_notification.create" for action, _ in self.calls)
        )
        self.assertFalse(self.power_calls())
        self.assertFalse(self.kodi_calls())

    async def test_delayed_old_stop_cannot_terminate_a_newer_launch(self) -> None:
        await self.call("family_photos_projector")
        self.block_first_status = True
        self.status_release.clear()
        stop = asyncio.create_task(self.call("projector_gallery_stop"))
        await self.status_entered.wait()
        self.intent_written.clear()
        newest = asyncio.create_task(self.call("family_photos_projector"))
        await self.intent_written.wait()
        self.assertEqual(
            [call["method"] for call in self.kodi_calls()], ["Player.Open"]
        )
        self.status_release.set()
        await asyncio.gather(stop, newest)
        self.assertEqual(
            [call["method"] for call in self.kodi_calls()],
            ["Player.Open", "Player.Stop", "Player.Open"],
        )
        self.assertTrue(self.active)
        self.assertEqual(self.playing_request, self.hass.states.get(REQUEST).state)

    async def test_bridge_failure_notifies_before_power(self) -> None:
        self.prepare_error = True
        await self.call("family_photos_projector")
        self.assertFalse(self.power_calls())
        self.assertFalse(self.kodi_calls())
        self.assertTrue(
            any(action == "persistent_notification.create" for action, _ in self.calls)
        )

    async def test_stop_reconciles_open_that_completes_after_stop(self) -> None:
        self.open_release.clear()
        launch = asyncio.create_task(self.call("family_photos_projector"))
        await self.open_entered.wait()
        stop = asyncio.create_task(self.call("projector_gallery_stop"))
        await self.stop_intent_written.wait()
        self.open_release.set()
        await asyncio.gather(launch, stop)
        self.assertEqual(
            [data["method"] for data in self.kodi_calls()],
            ["Player.Open", "Player.Stop"],
        )
        self.assertFalse(self.active)

    async def test_failed_reconciliation_never_reuses_old_active_proof(self) -> None:
        self.fail_after_confirmation = True
        self.open_release.clear()
        launch = asyncio.create_task(self.call("family_photos_projector"))
        await self.open_entered.wait()
        self.hass.states.async_set(
            PROJECTOR,
            "off",
            {"power_intent_revision": "epoch:2", "last_power_intent": False},
        )
        self.open_release.set()
        await launch
        self.assertEqual(
            [data["method"] for data in self.kodi_calls()], ["Player.Open"]
        )
        self.assertEqual(self.playing_request, "foreign")
        self.assertTrue(self.active)

    async def test_cancelled_open_does_not_stop_replacing_foreign_media(self) -> None:
        self.open_is_owned = False
        self.open_release.clear()
        launch = asyncio.create_task(self.call("family_photos_projector"))
        await self.open_entered.wait()
        stop = asyncio.create_task(self.call("projector_gallery_stop"))
        await self.stop_intent_written.wait()
        self.open_release.set()
        await asyncio.gather(launch, stop)
        self.assertEqual(
            [data["method"] for data in self.kodi_calls()], ["Player.Open"]
        )

    async def test_stop_is_independent_of_waiting_next(self) -> None:
        self.hass.states.async_set(ACTIVE, "existing-gallery")
        self.hass.states.async_set(REQUEST, "pending-gallery")
        self.active = True
        self.block_first_status = True
        self.status_release.clear()
        next_task = asyncio.create_task(self.call("projector_gallery_next"))
        await self.status_entered.wait()
        stop = asyncio.create_task(self.call("projector_gallery_stop"))
        await self.stop_intent_written.wait()
        self.status_release.set()
        await asyncio.gather(next_task, stop)
        self.assertEqual(self.hass.states.get(REQUEST).state, "")
        self.assertEqual(
            [data["method"] for data in self.kodi_calls()],
            ["Player.GoTo", "Player.Stop"],
        )

    async def test_cancelled_open_with_lost_response_is_reconciled(self) -> None:
        self.open_response_error = True
        self.open_release.clear()
        launch = asyncio.create_task(self.call("family_photos_projector"))
        await self.open_entered.wait()
        stop = asyncio.create_task(self.call("projector_gallery_stop"))
        await self.stop_intent_written.wait()
        self.open_release.set()
        await asyncio.gather(launch, stop)
        self.assertEqual(
            [data["method"] for data in self.kodi_calls()],
            ["Player.Open", "Player.Stop"],
        )
        self.assertFalse(self.active)
