# Copyright (C) 2026 alex-mextner
"""Keep definitive native rejections separate from uncertain video delivery."""

from __future__ import annotations

import unittest
from dataclasses import asdict
from typing import Any
from uuid import uuid4

import test_gallery_video_handoff as gallery_fixture
from test_airplay_coordinator import SESSION, URL
from test_phone_coordinator import backend, cast, intent


class ManagedVideoRejectionTests(unittest.TestCase):
    """Exercise actual owner paths with only synthetic transport responses."""

    def fixture(self) -> gallery_fixture.GalleryVideoHandoffTests:
        fixture = gallery_fixture.GalleryVideoHandoffTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        return fixture

    @staticmethod
    def open_video(
        kind: str, fixture: gallery_fixture.GalleryVideoHandoffTests
    ) -> None:
        media, deadline = fixture.coordinator, fixture.deadline
        if kind == "cast":
            fixture.cast_open(media.claim(fixture.request, deadline))
        elif kind == "fireplace":
            media.admit_fireplace("fireplace-start", deadline)
            file = fixture.fireplace_source("fireplace-start")
            media.fireplace_rpc("Player.Open", {"item": {"file": file}}, deadline)
        else:
            lease = media.reserve_airplay(SESSION, URL)
            media.activate_airplay(SESSION, lease, deadline)

    def test_each_owner_retires_only_proven_rejected_open(self) -> None:
        for kind in ["cast", "fireplace", "airplay"]:
            with self.subTest(kind=kind):
                fixture = self.fixture()

                def rejected(method, params, deadline, *, native=fixture.native) -> Any:
                    if method == "Player.Open":
                        message = "rpc_open_rejected"
                        raise intent.MediaNotDispatched(message)
                    return native.rpc(method, params, deadline)

                fixture.coordinator.raw_rpc = rejected
                with self.assertRaisesRegex(
                    intent.MediaNotDispatched, "rpc_open_rejected"
                ):
                    self.open_video(kind, fixture)
                self.assertEqual(fixture.coordinator.record["deliveries"], [])
                self.assertEqual(
                    backend.private_json(fixture.coordinator.path)["deliveries"], []
                )
                fixture.coordinator.raw_rpc = fixture.native.rpc
                fixture.begin_gallery()
                fixture.gallery_open(fixture.epoch)
                self.assertEqual(fixture.native.picture, "/verified/two/one.jpg")

    def test_each_owner_preserves_unknown_open_after_transport_failure(self) -> None:
        for kind in ["cast", "fireplace", "airplay"]:
            with self.subTest(kind=kind):
                fixture = self.fixture()

                def unavailable(
                    method, params, deadline, *, native=fixture.native
                ) -> Any:
                    if method == "Player.Open":
                        message = "native_rpc_unavailable"
                        raise OSError(message)
                    return native.rpc(method, params, deadline)

                fixture.coordinator.raw_rpc = unavailable
                with self.assertRaisesRegex(OSError, "native_rpc_unavailable"):
                    self.open_video(kind, fixture)
                rows = backend.private_json(fixture.coordinator.path)["deliveries"]
                self.assertEqual(len(rows), 1)
                self.assertFalse(rows[0]["matched"])
                self.assertEqual(rows[0]["phase"], "opening")
                fixture.coordinator.raw_rpc = fixture.native.rpc
                fixture.begin_gallery()
                with self.assertRaisesRegex(cast.CastRejected, "video_open_pending"):
                    fixture.gallery_open(fixture.epoch)

    def test_rejection_does_not_retire_an_older_uncertain_receipt(self) -> None:
        fixture = self.fixture()
        media = fixture.coordinator
        old = media.claim(fixture.request, fixture.deadline)
        media._remember_delivery(
            "cast", asdict(fixture.request), old, media.record["revision"], ["a" * 64]
        )
        fresh = str(uuid4())
        media._remember_delivery(
            "cast", asdict(fixture.request), fresh, media.record["revision"], ["b" * 64]
        )

        def rejected(_method, _params, _deadline) -> None:
            message = "rpc_open_rejected"
            raise intent.MediaNotDispatched(message)

        media.raw_rpc = rejected
        with self.assertRaises(intent.MediaNotDispatched):
            media._dispatch_video_open(
                {"item": {"file": "/rejected.mp4"}}, fixture.deadline, fresh
            )
        rows = backend.private_json(media.path)["deliveries"]
        self.assertEqual([row["lease"] for row in rows], [old])
        self.assertFalse(rows[0]["matched"])
        self.assertEqual(rows[0]["phase"], "opening")
