# Copyright (C) 2026 alex-mextner
"""Keep actual photo guards distinct from an uncertain dispatched video Open."""

from __future__ import annotations

import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any

import test_phone_real_fireplace as fixture
from ha_host_photo_gallery import START, PhotoGallery, media_guard, write_private_json


class GalleryMediaBoundaryTests(unittest.TestCase):
    """Use the production gallery journal, bridge, coordinator and fireplace."""

    def setUp(self) -> None:
        self.fixture = fixture.RealFireplacePhoneTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.tearDown)
        self.gallery = PhotoGallery(
            self.fixture.root, self.native, running=lambda: True
        )
        self.fixture.binding.bind_gallery(
            owns_picture_file=self.gallery.owns_picture_file,
            fence_pending_video=media_guard(
                self.gallery.fence_pending_video, fixture.cast.CastRejected
            ),
            yield_to_video=media_guard(
                self.gallery.yield_to_video, fixture.cast.CastRejected
            ),
        )

    def native(self, method: str, params: dict, **_kwargs: Any) -> dict:
        result = self.fixture.kodi.rpc(method, params, 10**12)
        return {"ok": True, "body": {"result": result}}

    def test_pending_actual_gallery_rejects_video_before_dispatch(self) -> None:
        self.gallery.journal.change("late-picture", phase="pending", cancelled=False)
        with self.assertRaises(fixture.rotation_fixture.fireplace.FireplaceError):
            self.fixture.start_fireplace("new-fireplace")
        self.assertFalse(
            any(method == "Player.Open" for method, _ in self.fixture.kodi.calls)
        )
        self.assertTrue(self.gallery.journal.records["late-picture"]["cancelled"])
        self.assertEqual(self.fixture.binding.coordinator.record["deliveries"], [])
        self.assertFalse(
            any(
                row["phase"] == "opening"
                for row in self.fixture.fireplace().delivery_identities()
            )
        )

    def test_invalid_gallery_journal_cannot_be_skipped_at_video_admission(self) -> None:
        self.gallery.journal.valid = False
        with self.assertRaisesRegex(
            fixture.cast.CastRejected, "gallery_history_invalid"
        ):
            self.fixture.start_fireplace("new-fireplace")
        self.assertFalse(
            any(method == "Player.Open" for method, _ in self.fixture.kodi.calls)
        )


class GalleryAdmissionTests(unittest.TestCase):
    """Exercise current HA publication and power against real shared authority."""

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.power = fixture.shared_fixture.Power()
        self.power.value = replace(
            self.power.value, display_on=True, kodi_on=True, last_on=True
        )
        self.latest = "newest"
        self.power.gallery_request = lambda _deadline: self.latest
        self.native = fixture.shared_fixture.Native()
        self.coordinator = fixture.shared_fixture.intent.MediaIntentCoordinator(
            self.root / "media-intent.json",
            self.power,
            self.native.rpc,
            cancel_fireplace=lambda _identity: None,
            fireplace_identity=lambda: "",
        )
        self.gallery = PhotoGallery(self.root, self.raw_gallery, running=lambda: True)
        self.gallery.coordinate_begin = self.coordinator.gallery_begin
        self.gallery.coordinate = self.coordinator.gallery_actor

    def raw_gallery(self, method: str, params: dict, **_kwargs: Any) -> dict:
        return {"ok": True, "body": {"result": self.native.rpc(method, params, 10**12)}}

    def test_old_begin_after_newer_publication_does_not_rotate_real_epoch(self) -> None:
        self.assertTrue(
            self.gallery.command({"action": "begin", "request_id": "newest"})["ok"]
        )
        epoch = self.gallery.video_epoch
        response = self.gallery.command({"action": "begin", "request_id": "older"})
        self.assertFalse(response["ok"])
        self.assertEqual(self.gallery.video_epoch, epoch)
        self.assertEqual(self.gallery.accepted_epoch("newest"), epoch)
        self.assertNotIn("older", self.gallery.accepted)
        self.assertFalse(self.native.actors())

    def test_stop_publication_rejects_late_begin_before_epoch_change(self) -> None:
        self.latest = ""
        epoch = self.gallery.video_epoch
        response = self.gallery.command({"action": "begin", "request_id": "late"})
        self.assertFalse(response["ok"])
        self.assertEqual(self.gallery.video_epoch, epoch)
        self.assertEqual(self.gallery.accepted, {})

    def test_manual_off_while_open_waits_for_shared_actor_prevents_dispatch(
        self,
    ) -> None:
        self.assertTrue(
            self.gallery.command({"action": "begin", "request_id": "newest"})["ok"]
        )
        folder = self.gallery.root / "newest"
        folder.mkdir(parents=True, mode=0o700)
        write_private_json(
            folder / "manifest.json",
            {
                "request_id": "newest",
                "start": START.isoformat(),
                "photos": [{"name": "0000.jpg", "captured_at": START.isoformat()}],
                "lease_until": time.time() + 600,
                "video_epoch": self.gallery.video_epoch,
            },
        )
        expected = self.power.value.revision
        entered = threading.Event()

        def open_gallery() -> dict:
            entered.set()
            return self.gallery.command(
                {"action": "open", "request_id": "newest", "power_revision": expected}
            )

        with ThreadPoolExecutor(max_workers=1) as pool:
            with self.coordinator.lock:
                future = pool.submit(open_gallery)
                self.assertTrue(entered.wait(1))
                with self.assertRaises(TimeoutError):
                    future.result(timeout=0.02)
                self.power.value = replace(
                    self.power.value,
                    revision="manual-off",
                    last_on=False,
                    display_on=False,
                )
            response = future.result(timeout=1)
        self.assertFalse(response["ok"])
        self.assertFalse(self.native.actors())
        self.assertEqual(self.gallery.journal.records, {})
        self.assertFalse((folder / "dispatched.json").exists())
