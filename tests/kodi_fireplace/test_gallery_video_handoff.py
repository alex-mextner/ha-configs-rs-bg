# Copyright (C) 2026 alex-mextner
"""Test actual coordinator photo/video ordering with fake device transports."""

from __future__ import annotations

import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any
from uuid import uuid4

import test_phone_bridge as bridge_fixture
import test_phone_real_fireplace as real_fixture
from test_airplay_coordinator import SESSION, URL, AirplayNative
from test_phone_coordinator import Power, backend, cast, intent


class PictureNative(AirplayNative):
    """Model Kodi picture player 2 separately from existing video player 1."""

    def __init__(self) -> None:
        super().__init__()
        self.picture = None

    def rpc(self, method, params, deadline) -> Any:
        if method == "Player.GetActivePlayers" and self.picture is not None:
            self.calls.append((method, params))
            return [{"type": "picture", "playerid": 2}]
        if method == "Player.GetItem" and params["playerid"] == 2:
            self.calls.append((method, params))
            return {"item": {"file": self.picture}}
        if method == "Player.Stop" and params["playerid"] == 2:
            self.calls.append((method, params))
            self.picture = None
            return "OK"
        if method == "Player.Open" and "path" in params["item"]:
            self.calls.append((method, params))
            self.picture = params["item"]["path"] + "/one.jpg"
            self.file = None
            return "OK"
        result = super().rpc(method, params, deadline)
        if method == "Player.Open":
            self.picture = None
        return result


class GalleryVideoHandoffTests(unittest.TestCase):
    """Keep admission read-only and serialize the actual actor boundary."""

    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="gallery-video-")
        self.addCleanup(self.temporary.cleanup)
        self.native, self.power = PictureNative(), Power()
        self.gallery_request = str(uuid4())
        self.power.gallery_request = lambda _deadline: self.gallery_request
        self.power.value = replace(
            self.power.value, display_on=True, kodi_on=True, last_on=True
        )
        self.epoch = 0
        self.files = {
            "/verified/one/one.jpg",
            "/verified/one/two.jpg",
            "/verified/two/one.jpg",
        }
        self.coordinator = intent.MediaIntentCoordinator(
            Path(self.temporary.name) / "media-intent.json",
            self.power,
            self.native.rpc,
            fireplace_identity=lambda: "preparation",
            cancel_fireplace=lambda _identity: None,
        )
        self.coordinator.bind_gallery(
            owns_picture_file=lambda file: file in self.files,
            fence_pending_video=self.fence,
            yield_to_video=self.yield_gallery,
        )
        self.deadline = time.monotonic() + 10
        self.request = cast.CastRequest(
            str(uuid4()), str(uuid4()), "c" * 64, "L_LUpnjgPso", 0.0
        )
        self.native.picture = "/verified/one/one.jpg"

    def fence(self) -> None:
        self.epoch += 1

    def yield_gallery(self, deadline) -> None:
        if self.native.picture is None:
            return
        if self.native.picture not in self.files:
            cast.reject("native_owner_changed")
        self.native.rpc("Player.Stop", {"playerid": 2}, deadline)

    def begin_gallery(self, invoke=None) -> Any:
        return self.coordinator.gallery_begin(
            invoke or (lambda: None),
            request_id=self.gallery_request,
            deadline=self.deadline,
        )

    def gallery_open(self, epoch, *, invoke=None) -> None:
        def validate() -> None:
            if epoch != self.epoch:
                cast.reject("gallery_superseded")

        self.coordinator.gallery_actor(
            validate,
            invoke
            or (
                lambda: self.native.rpc(
                    "Player.Open",
                    {"item": {"path": "/verified/two"}},
                    self.deadline,
                )
            ),
            opening=True,
            deadline=self.deadline,
            expected_power_revision=self.power.value.revision,
        )

    def cast_open(self, lease) -> None:
        self.coordinator.wake(self.request, lease, self.deadline)
        self.coordinator.mutate(
            self.request,
            lease,
            None,
            "Player.Open",
            {"item": {"file": backend.adapter_url(self.request.request_id)}},
            deadline=self.deadline,
        )

    def fireplace_source(self, request_id) -> str:
        file = "/prepared/fireplace.mp4"
        self.coordinator.fireplace_delivery = lambda: [
            {
                "request_id": request_id,
                "intent_id": "fireplace-start",
                "phase": "opening",
                "file_hash": backend.digest(file),
                "open_hash": backend.digest(file),
            }
        ]
        return file

    def test_native_observation_remains_strict_and_read_only(self) -> None:
        with self.assertRaisesRegex(cast.CastRejected, "native_owner_changed"):
            self.coordinator._native_hash(self.deadline)
        self.assertEqual(self.native.actors(), [])
        self.assertEqual(self.epoch, 0)

    def test_cast_preparation_keeps_gallery_until_actual_open(self) -> None:
        lease = self.coordinator.claim(self.request, self.deadline)
        self.assertEqual(self.native.actors(), [])
        self.native.picture = "/verified/one/two.jpg"
        self.cast_open(lease)
        self.assertEqual(
            [method for method, _ in self.native.actors()],
            ["Player.Stop", "Player.Open"],
        )
        self.assertEqual(self.native.actors()[0][1], {"playerid": 2})
        self.assertEqual(self.epoch, 1)

    def test_failed_preparation_cancellation_keeps_photos(self) -> None:
        lease = self.coordinator.claim(self.request, self.deadline)
        self.coordinator.cancel(self.request, lease)
        self.assertEqual(self.native.actors(), [])
        self.assertEqual(self.native.picture, "/verified/one/one.jpg")

    def test_foreign_picture_cannot_be_claimed_or_stopped(self) -> None:
        self.native.picture = "/other/family.jpg"
        with self.assertRaisesRegex(cast.CastRejected, "native_owner_changed"):
            self.coordinator.claim(self.request, self.deadline)
        self.assertEqual(self.native.actors(), [])
        self.assertEqual(self.epoch, 0)

    def test_different_owned_generation_cannot_be_stopped_by_old_cast(self) -> None:
        lease = self.coordinator.claim(self.request, self.deadline)
        self.native.picture = "/verified/two/one.jpg"
        with self.assertRaisesRegex(cast.CastRejected, "native_owner_changed"):
            self.cast_open(lease)
        self.assertEqual(self.native.actors(), [])

    def test_automatic_queue_child_never_fences_or_yields_gallery(self) -> None:
        request = replace(self.request, parent_request_id=str(uuid4()))
        with self.assertRaises(cast.CastRejected):
            self.coordinator.claim(request, self.deadline)
        self.assertEqual(self.native.actors(), [])
        self.assertEqual(self.epoch, 0)

    def test_new_video_rejects_old_gallery_before_any_actor(self) -> None:
        epoch = self.epoch
        lease = self.coordinator.claim(self.request, self.deadline)
        with self.assertRaisesRegex(cast.CastRejected, "gallery_superseded"):
            self.gallery_open(epoch)
        self.assertTrue(self.coordinator.current(self.request, lease, self.deadline))
        self.assertEqual(self.native.actors(), [])

    def test_new_gallery_fences_preparing_cast_before_its_open(self) -> None:
        lease = self.coordinator.claim(self.request, self.deadline)
        self.gallery_open(self.epoch)
        actors = list(self.native.actors())
        with self.assertRaises(cast.CastRejected):
            self.cast_open(lease)
        self.assertEqual(self.native.actors(), actors)
        self.assertEqual(self.native.picture, "/verified/two/one.jpg")

    def test_fireplace_admission_waits_for_prepared_root_open_to_yield(self) -> None:
        self.coordinator.admit_fireplace("fireplace-start", self.deadline)
        self.assertEqual(self.native.actors(), [])
        file = self.fireplace_source("fireplace-start")
        self.coordinator.fireplace_rpc(
            "Player.Open", {"item": {"file": file}}, self.deadline
        )
        self.assertEqual(
            [method for method, _ in self.native.actors()],
            ["Player.Stop", "Player.Open"],
        )
        self.assertEqual(self.epoch, 1)

    def test_automatic_fireplace_child_never_yields_gallery(self) -> None:
        self.coordinator.admit_fireplace("fireplace-start", self.deadline)
        file = self.fireplace_source("automatic-child")
        with self.assertRaises(cast.CastRejected):
            self.coordinator.fireplace_rpc(
                "Player.Open", {"item": {"file": file}}, self.deadline
            )
        self.assertEqual(self.native.actors(), [])
        self.assertEqual(self.epoch, 1)

    def test_airplay_reservation_fences_without_power_or_native_io(self) -> None:
        epoch = self.epoch
        self.coordinator.reserve_airplay(SESSION, URL)
        self.assertEqual(self.native.calls, [])
        self.assertEqual(self.power.calls, [])
        with self.assertRaisesRegex(cast.CastRejected, "gallery_superseded"):
            self.gallery_open(epoch)
        self.assertEqual(self.native.actors(), [])

    def test_new_gallery_cancels_delayed_airplay_claim_without_stop(self) -> None:
        lease = self.coordinator.reserve_airplay(SESSION, URL)
        self.gallery_open(self.epoch)
        actors = list(self.native.actors())
        with self.assertRaisesRegex(cast.CastRejected, "media_intent_changed"):
            self.coordinator.activate_airplay(SESSION, lease, self.deadline)
        self.assertEqual(self.native.actors(), actors)
        self.assertEqual(self.epoch, 1)

    def test_airplay_claim_is_read_only_and_open_does_not_refence(self) -> None:
        lease = self.coordinator.reserve_airplay(SESSION, URL)
        self.coordinator._claim_airplay(SESSION, lease, self.deadline)
        self.assertEqual(self.native.actors(), [])
        self.coordinator.record["phase"] = "ready"
        with self.coordinator.lock:
            self.coordinator._open_airplay(SESSION, lease, self.deadline)
        self.assertEqual(
            [method for method, _ in self.native.actors()],
            ["Player.Stop", "Player.Open"],
        )
        self.assertEqual(self.epoch, 1)

    def test_failed_airplay_inputstream_preparation_preserves_gallery(self) -> None:
        lease = self.coordinator.reserve_airplay(
            SESSION, URL.removesuffix(".ts") + ".flv"
        )
        self.native.addon["broken"] = "unavailable"
        with self.assertRaises(cast.CastRejected):
            self.coordinator.activate_airplay(SESSION, lease, self.deadline)
        self.assertEqual(self.native.actors(), [])
        self.assertEqual(self.native.picture, "/verified/one/one.jpg")

    def test_actual_gallery_actor_serializes_with_video_admission(self) -> None:
        entered, release, admitted = (
            threading.Event(),
            threading.Event(),
            threading.Event(),
        )
        errors = []

        def invoke() -> None:
            entered.set()
            if not release.wait(2):
                raise TimeoutError
            self.native.rpc(
                "Player.Open", {"item": {"path": "/verified/two"}}, self.deadline
            )

        def picture() -> None:
            try:
                self.gallery_open(self.epoch, invoke=invoke)
            except Exception as error:  # noqa: BLE001 - report worker failure in main thread
                errors.append(error)

        def video() -> None:
            try:
                self.coordinator.claim(self.request, self.deadline)
                admitted.set()
            except Exception as error:  # noqa: BLE001 - report worker failure in main thread
                errors.append(error)

        picture_thread, video_thread = (
            threading.Thread(target=picture),
            threading.Thread(target=video),
        )
        picture_thread.start()
        try:
            self.assertTrue(entered.wait(1))
            video_thread.start()
            self.assertFalse(admitted.wait(0.05))
        finally:
            release.set()
            picture_thread.join(2)
            if video_thread.ident is not None:
                video_thread.join(2)
        self.assertFalse(picture_thread.is_alive())
        self.assertFalse(video_thread.is_alive())
        self.assertEqual(errors, [])
        self.assertTrue(admitted.is_set())
        self.assertEqual(self.epoch, 1)
        self.assertEqual(self.coordinator.record["owner"], "cast")
        self.assertEqual(
            [method for method, _ in self.native.actors()], ["Player.Open"]
        )

    def test_new_gallery_fences_preparing_fireplace_before_its_open(self) -> None:
        self.coordinator.admit_fireplace("fireplace-start", self.deadline)
        file = self.fireplace_source("fireplace-start")
        self.gallery_open(self.epoch)
        actors = list(self.native.actors())
        with self.assertRaises(cast.CastRejected):
            self.coordinator.fireplace_rpc(
                "Player.Open", {"item": {"file": file}}, self.deadline
            )
        self.assertEqual(self.native.actors(), actors)

    def test_new_gallery_waits_for_actual_video_open_then_wins(self) -> None:
        lease = self.coordinator.claim(self.request, self.deadline)
        entered, release, attempting = (
            threading.Event(),
            threading.Event(),
            threading.Event(),
        )
        original = self.coordinator.raw_rpc

        def rpc(method, params, deadline) -> Any:
            if method == "Player.Open" and "file" in params["item"]:
                entered.set()
                if not release.wait(2):
                    raise TimeoutError
            return original(method, params, deadline)

        self.coordinator.raw_rpc = rpc

        def picture() -> None:
            attempting.set()
            self.gallery_open(self.epoch)

        with ThreadPoolExecutor(max_workers=2) as pool:
            video = pool.submit(self.cast_open, lease)
            gallery = None
            try:
                self.assertTrue(entered.wait(1))
                gallery = pool.submit(picture)
                self.assertTrue(attempting.wait(1))
                self.assertFalse(gallery.done())
            finally:
                release.set()
            video.result(timeout=2)
            gallery.result(timeout=2)
        self.assertEqual(self.native.picture, "/verified/two/one.jpg")
        self.assertEqual(self.coordinator.record["owner"], "none")
        self.assertEqual(
            [method for method, _ in self.native.actors()],
            ["Player.Stop", "Player.Open", "Player.Open"],
        )

    def test_pending_unobserved_picture_blocks_video_without_active_picture(
        self,
    ) -> None:
        self.native.picture = None
        lease = self.coordinator.claim(self.request, self.deadline)

        def pending(_deadline) -> None:
            cast.reject("gallery_open_pending")

        self.coordinator.bind_gallery(
            owns_picture_file=lambda file: file in self.files,
            fence_pending_video=self.fence,
            yield_to_video=pending,
        )
        with self.assertRaisesRegex(cast.CastRejected, "gallery_open_pending"):
            self.cast_open(lease)
        self.assertEqual(self.native.actors(), [])

    def test_rejected_gallery_begin_preserves_preparing_video(self) -> None:
        lease = self.coordinator.claim(self.request, self.deadline)

        def rejected() -> None:
            cast.reject("gallery_busy")

        with self.assertRaisesRegex(cast.CastRejected, "gallery_busy"):
            self.begin_gallery(rejected)
        self.assertTrue(self.coordinator.current(self.request, lease, self.deadline))
        self.assertEqual(self.native.actors(), [])


class RotationPictureNative(real_fixture.Kodi):
    """Add picture playback to the complete rotation/repeat fixture."""

    def __init__(self) -> None:
        super().__init__()
        self.picture = None

    def rpc(self, method, params, deadline) -> Any:
        if method == "Player.GetActivePlayers" and self.picture is not None:
            self.calls.append((method, params))
            return [{"type": "picture", "playerid": 2}]
        if method == "Player.GetItem" and params["playerid"] == 2:
            self.calls.append((method, params))
            return {"item": {"file": self.picture}}
        if method == "Player.Stop" and params["playerid"] == 2:
            self.calls.append((method, params))
            self.picture = None
            return "OK"
        if method == "Player.Open" and "path" in params["item"]:
            self.calls.append((method, params))
            self.picture = params["item"]["path"] + "/one.jpg"
            self.file = None
            self.speed = 0
            return "OK"
        result = super().rpc(method, params, deadline)
        if method == "Player.Open":
            self.picture = None
        return result


class ActualGalleryFireplaceTests(unittest.TestCase):
    """Exercise real rotation receipt recovery through the production bridge."""

    def setUp(self) -> None:
        self.fixture = real_fixture.RealFireplacePhoneTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.gallery_request = str(uuid4())
        self.fixture.power.gallery_request = lambda _deadline: self.gallery_request
        self.native = RotationPictureNative()
        self.fixture.kodi = self.native
        self.fixture.endpoints.rpc = self.native.rpc
        self.fixture.binding.raw_rpc = self.native.rpc
        self.epoch = 0
        self.file = "/verified/gallery/one.jpg"
        self.fixture.binding.bind_gallery(
            owns_picture_file=lambda file: file == self.file,
            fence_pending_video=self.fence,
            yield_to_video=self.yield_gallery,
        )
        self.deadline = time.monotonic() + 10

    def fence(self) -> None:
        self.epoch += 1

    def yield_gallery(self, deadline) -> None:
        if self.native.picture is None:
            return
        if self.native.picture != self.file:
            cast.reject("native_owner_changed")
        self.native.rpc("Player.Stop", {"playerid": 2}, deadline)

    def begin_gallery(self) -> None:
        self.fixture.binding.gallery_begin(
            lambda: None, request_id=self.gallery_request, deadline=self.deadline
        )

    def show_gallery(self) -> None:
        self.begin_gallery()
        self.fixture.binding.gallery_actor(
            lambda: None,
            lambda: self.native.rpc(
                "Player.Open", {"item": {"path": "/verified/gallery"}}, self.deadline
            ),
            opening=True,
            deadline=self.deadline,
            expected_power_revision=self.fixture.power.value.revision,
        )

    def test_real_fireplace_gallery_fireplace_keeps_repeat_receipt(self) -> None:
        first = self.fixture.start_fireplace("before-gallery")
        self.assertEqual(first["state"], "playing")
        self.show_gallery()
        self.native.calls.clear()
        second = self.fixture.start_fireplace("after-gallery")
        self.assertEqual(second["state"], "playing")
        self.assertNotEqual(first["source_id"], second["source_id"])
        self.assertEqual(self.native.repeat, "off")
        self.assertEqual(
            [row for row in self.native.calls if row[0] == "Player.Stop"],
            [("Player.Stop", {"playerid": 2})],
        )
        self.assertEqual(sum(row[0] == "Player.Open" for row in self.native.calls), 1)

    def test_real_fireplace_prepare_failure_preserves_current_picture(self) -> None:
        self.fixture.start_fireplace("before-gallery")
        self.show_gallery()
        self.native.calls.clear()

        def unavailable(_source, _deadline) -> None:
            message = "fixture preparation unavailable"
            raise real_fixture.rotation_fixture.fireplace.SourceUnavailable(message)

        self.fixture.fireplace()._resolver = unavailable
        with self.assertRaises(real_fixture.rotation_fixture.fireplace.FireplaceError):
            self.fixture.start_fireplace("unavailable-video")
        self.assertEqual(self.native.picture, self.file)
        self.assertFalse(
            any(row[0] in {"Player.Open", "Player.Stop"} for row in self.native.calls)
        )

    def test_gallery_begin_enables_coordination_with_youtube_disabled(self) -> None:
        fixture = bridge_fixture.PhoneBridgeTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        fixture.configure()
        bridge_fixture.write_private_json(
            fixture.directory / "youtube-cast-host.json",
            {"version": 1, "enabled": False},
        )
        fixture.power.value = replace(
            fixture.power.value, display_on=True, kodi_on=True, last_on=True
        )
        fixture.binding.bind_gallery(
            owns_picture_file=lambda _file: False,
            fence_pending_video=self.fence,
            yield_to_video=lambda _deadline: None,
        )
        fixture.power.gallery_request = lambda _deadline: self.gallery_request
        fixture.binding.gallery_begin(
            lambda: None, request_id=self.gallery_request, deadline=self.deadline
        )
        self.assertFalse(fixture.binding.enabled())
        self.assertTrue(fixture.binding.coordinated())
        self.assertEqual(fixture.native.calls, [])
        self.assertEqual(fixture.power.calls, [])
        fixture.binding.fireplace({"action": "start", "request_id": "new-video"})
        self.assertEqual(fixture.binding.coordinator.record["owner"], "fireplace")
        self.assertEqual(self.epoch, 1)

    def _assert_preparation_retains_fireplace(self, begin) -> None:
        self.fixture.start_fireplace("retained-active")
        controller = self.fixture.fireplace()
        self.fixture.deliver_event(
            controller, self.fixture.native_event(controller, "started")
        )
        begin()
        ended = self.fixture.native_event(controller, "ended")
        self.native.file, self.native.speed = None, 0
        self.fixture.deliver_event(controller, ended)
        self.assertEqual(controller.status()["source_id"], "local-1")
        self.assertEqual(sum(row[0] == "Player.Open" for row in self.native.calls), 2)
        self.assertFalse(any(row[0] == "Player.Stop" for row in self.native.calls))

    def test_gallery_preparation_keeps_real_fireplace_natural_advance(self) -> None:
        self._assert_preparation_retains_fireplace(self.begin_gallery)

    def test_native_preparation_keeps_real_fireplace_natural_advance(self) -> None:
        self._assert_preparation_retains_fireplace(
            lambda: self.fixture.binding.native_video.command(
                {"action": "begin", "kind": "local"}
            )
        )
