# Copyright (C) 2026 alex-mextner
"""Bounded regressions for the projector's original-capture date boundary."""

import http.client
import importlib.util
import json
import struct
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from unittest.mock import Mock, patch

MODULE = Path(__file__).resolve().parents[2] / "scripts/host/ha_host_photo_gallery.py"
spec = importlib.util.spec_from_file_location("photo_gallery", MODULE)
gallery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gallery)


def jpeg_exif(blob: bytes) -> bytes:
    payload = b"Exif\0\0" + blob
    return (
        b"\xff\xd8\xff\xe1"
        + struct.pack(">H", len(payload) + 2)
        + payload
        + b"\xff\xd9"
    )


def exif(date: str, offset: str = "+02:00", tag: int = 0x9003) -> bytes:
    # TIFF IFD0 -> ExifIFD -> original capture + original offset; no image decode.
    capture = date.encode() + b"\0"
    zone = offset.encode() + b"\0"
    blob = b"II*\0" + struct.pack("<I", 8)
    blob += struct.pack("<H", 1) + struct.pack("<HHII", 0x8769, 4, 1, 26) + b"\0" * 4
    blob += struct.pack("<H", 2)
    blob += struct.pack("<HHII", tag, 2, len(capture), 56)
    blob += struct.pack("<HHII", 0x9011, 2, len(zone), 56 + len(capture)) + b"\0" * 4
    return jpeg_exif(blob + capture + zone)


class CaptureBoundary(unittest.TestCase):
    """Exercise real original EXIF across the requested local date."""

    def test_cutoff_inclusive_dst(self) -> None:
        self.assertEqual(gallery.START_UTC, "2025-10-14T22:00:00+00:00")
        self.assertEqual(
            gallery.original_capture_time(exif("2025:10:15 00:00:00")), gallery.START
        )

    def test_dji_iso_original_capture_date(self) -> None:
        self.assertEqual(
            gallery.original_capture_time(exif("2025-10-15 00:00:00")), gallery.START
        )

    def test_one_second_before_is_old(self) -> None:
        self.assertLess(
            gallery.original_capture_time(exif("2025:10:14 23:59:59")), gallery.START
        )

    def test_utc_boundary(self) -> None:
        self.assertEqual(
            gallery.original_capture_time(exif("2025:10:14 22:00:00", "+00:00")),
            gallery.START,
        )

    def test_recent_thumbnail_cannot_supply_missing_primary_capture_time(self) -> None:
        primary = gallery.primary_jpeg_exif(exif("2026:12:07 12:00:00", tag=0x0132))
        thumbnail = exif("2026:12:07 12:00:00")
        self.assertIsNone(gallery.original_capture_time(jpeg_exif(primary + thumbnail)))

    def test_non_jpeg_tiff_signature_is_not_primary_metadata(self) -> None:
        self.assertIsNone(
            gallery.original_capture_time(
                b"unrelated container" + exif("2026:12:07 12:00:00")
            )
        )

    def test_modified_time_is_never_capture(self) -> None:
        self.assertIsNone(
            gallery.original_capture_time(exif("2026:12:07 12:00:00", tag=0x0132))
        )

    def test_missing_truncated_or_corrupt_exif(self) -> None:
        for data in [
            b"",
            b"photo without metadata",
            b"II*\0",
            exif("broken"),
            exif("2026:12:07 12:00:00")[:35],
        ]:
            self.assertIsNone(gallery.original_capture_time(data))


class ConnectionDeadline(unittest.TestCase):
    """Numeric connections share the remaining budget across TCP and TLS."""

    def test_numeric_connection_never_resolves_dns_and_tls_uses_remaining_time(
        self,
    ) -> None:
        sock, tls = Mock(), Mock()
        context = Mock()
        context.wrap_socket.return_value = tls
        with (
            patch.object(gallery.socket, "socket", return_value=sock),
            patch.object(gallery.socket, "getaddrinfo") as resolver,
            patch.object(gallery.ssl, "create_default_context", return_value=context),
            patch.object(gallery.time, "monotonic", side_effect=[10, 12, 13]),
        ):
            actual = gallery.connect_source(
                gallery.urlsplit("https://127.0.0.1:2283/api"), 14
            )
        self.assertIs(actual, tls)
        sock.connect.assert_called_once_with(("127.0.0.1", 2283))
        self.assertEqual(
            [call.args[0] for call in sock.settimeout.call_args_list], [4, 2]
        )
        resolver.assert_not_called()

    def test_expired_tcp_budget_cannot_start_tls(self) -> None:
        sock, context = Mock(), Mock()
        with (
            patch.object(gallery.socket, "socket", return_value=sock),
            patch.object(gallery.ssl, "create_default_context", return_value=context),
            patch.object(gallery.time, "monotonic", side_effect=[10, 15]),
            self.assertRaises(TimeoutError),
        ):
            gallery.connect_source(gallery.urlsplit("https://127.0.0.1/api"), 14)
        context.wrap_socket.assert_not_called()
        sock.close.assert_called_once()


class DelayedPictureNative:
    """A real ACK precedes GUI processing, as in Kodi 21.2's window queue."""

    def __init__(self) -> None:
        self.running = True
        self.file = None
        self.directory = None
        self.lost_reply = False
        self.lost_stop_reply = False
        self.calls = []
        self.observed = threading.Event()
        self.stopped = threading.Event()

    def rpc(self, method: str, params: dict, **_kwargs: Any) -> dict:
        self.calls.append(method)
        result: Any = "OK"
        if method == "Player.Open":
            self.directory = params["item"]["path"]
            if self.lost_reply:
                raise TimeoutError
        elif method == "Player.GetActivePlayers":
            result = [{"playerid": 2, "type": "picture"}] if self.file else []
            self.observed.set()
        elif method == "Player.GetItem":
            result = {"item": {"file": self.file}}
        elif method == "Player.Stop":
            if self.lost_stop_reply:
                raise TimeoutError
            self.file = None
            self.stopped.set()
        return {"ok": True, "body": {"result": result}}

    def appear(self) -> None:
        self.file = str(Path(self.directory) / "0000.jpg")


class Preparation(unittest.TestCase):
    """Exercise pagination, privacy, empty state and playback ownership."""

    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.rpc = Mock()
        self.connect_patch = patch.object(
            gallery, "connect_source", return_value=Mock()
        )
        self.connect_patch.start()
        self.addCleanup(self.connect_patch.stop)
        self.service = gallery.PhotoGallery(self.root, self.rpc, running=lambda: False)
        self.source = {"url": "https://127.0.0.1/api", "api_key": "test-only"}
        config = self.root / "photo-gallery.json"
        config.write_text(json.dumps({"sources": [self.source]}))
        config.chmod(0o600)
        self.asset_id = "00000000-0000-0000-0000-000000000001"

    def command(self, payload: dict) -> dict:
        if payload.get("action") == "open":
            payload = {"power_revision": "epoch:1", **payload}
        if payload.get("action") == "prepare":
            accepted = self.service.command(
                {"action": "begin", "request_id": payload["request_id"]}
            )
            self.assertTrue(accepted["ok"])
        return self.service.command(payload)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def response(self, items: list[dict], next_page: int | None = None) -> bytes:
        return json.dumps({"assets": {"items": items, "nextPage": next_page}}).encode()

    def asset(self, **extra: Any) -> dict:
        return {"id": self.asset_id, "type": "IMAGE", **extra}

    def responses(self, captured: str) -> list[bytes]:
        return [self.response([self.asset()]), exif(captured), b"\xff\xd8\xffpreview"]

    def test_empty_preflight_never_contacts_kodi_or_reuses_cache(self) -> None:
        old = self.root / "projector-gallery/old"
        old.mkdir(parents=True)
        (old / "0000.jpg").write_bytes(b"old")
        with patch.object(self.service, "_request", return_value=self.response([])):
            result = self.command({"action": "prepare", "request_id": "empty"})
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "no_eligible_photos")
        self.assertNotIn("directory", result)
        self.rpc.assert_not_called()

    def test_only_eligible_original_exif_becomes_private_preview(self) -> None:
        with patch.object(
            self.service, "_request", side_effect=self.responses("2025:10:15 00:00:00")
        ) as api:
            result = self.command({"action": "prepare", "request_id": "valid"})
        self.assertTrue(result["ok"])
        self.assertEqual(result["count"], 1)
        self.assertEqual(
            (Path(result["directory"]) / "0000.jpg").stat().st_mode & 0o777, 0o600
        )
        self.assertTrue(api.call_args_list[1].args[1].endswith("/original"))
        self.rpc.assert_not_called()

    def test_recent_immich_import_cannot_admit_old_original(self) -> None:
        with patch.object(
            self.service,
            "_request",
            side_effect=[
                self.response(
                    [
                        self.asset(
                            fileCreatedAt="2026-12-07",
                            exifInfo={"dateTimeOriginal": "2026-12-07"},
                        )
                    ]
                ),
                exif("2021:02:19 12:00:00"),
            ],
        ) as api:
            result = self.command({"action": "prepare", "request_id": "old"})
        self.assertFalse(result["ok"])
        self.assertEqual(api.call_count, 2)
        self.assertFalse((self.service.root / "old").exists())

    def test_undated_original_not_displayed(self) -> None:
        with patch.object(
            self.service,
            "_request",
            side_effect=[
                self.response([self.asset()]),
                b"image with no original capture time",
            ],
        ):
            result = self.command({"action": "prepare", "request_id": "undated"})
        self.assertFalse(result["ok"])

    def test_every_page_has_cutoff_and_actual_capture_check(self) -> None:
        second = "00000000-0000-0000-0000-000000000002"
        with patch.object(
            self.service,
            "_request",
            side_effect=[
                self.response([self.asset()], 2),
                self.response([self.asset(id=second)]),
            ],
        ) as api:
            candidates = self.service._candidates([self.source], time.monotonic() + 5)
        self.assertEqual(len(candidates), 2)
        for call in api.call_args_list:
            self.assertEqual(call.args[2]["takenAfter"], gallery.START_UTC)

    def test_download_failure_is_not_reported_as_missing_photos(self) -> None:
        with patch.object(
            self.service,
            "_request",
            side_effect=[
                self.response([self.asset()]),
                gallery.GalleryError("photo_service_unavailable"),
            ],
        ):
            result = self.command(
                {"action": "prepare", "request_id": "failed-download"}
            )
        self.assertEqual(result["error"], "photo_verification_unavailable")

    def test_prepared_generation_is_leased_while_projector_wakes(self) -> None:
        with patch.object(
            self.service, "_request", side_effect=self.responses("2025:10:15 00:00:00")
        ):
            prepared = self.command(
                {"action": "prepare", "request_id": "waiting-for-power"}
            )
        self.service._cleanup_completed()
        self.assertTrue(Path(prepared["directory"]).exists())

    def test_gc_cannot_delete_a_generation_between_open_admission_and_dispatch(
        self,
    ) -> None:
        with patch.object(
            self.service, "_request", side_effect=self.responses("2025:10:15 00:00:00")
        ):
            prepared = self.command({"action": "prepare", "request_id": "gc-race"})
        folder = Path(prepared["directory"])
        paused, release, attempted = (
            threading.Event(),
            threading.Event(),
            threading.Event(),
        )
        clock = [time.time()]
        original_owned = gallery.owned_generation

        def inspect_owned(path: Path) -> bool:
            paused.set()
            if not release.wait(2):
                raise TimeoutError
            return original_owned(path)

        def open_gallery() -> dict:
            attempted.set()
            return self.command({"action": "open", "request_id": "gc-race"})

        with (
            patch.object(gallery, "owned_generation", side_effect=inspect_owned),
            patch.object(gallery.time, "time", side_effect=lambda: clock[0]),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            cleanup = pool.submit(self.service._cleanup_completed)
            self.assertTrue(paused.wait(2))
            opened = pool.submit(open_gallery)
            self.assertTrue(attempted.wait(2))
            try:
                with self.assertRaises(TimeoutError):
                    opened.result(timeout=0.03)
            finally:
                clock[0] += gallery.PREPARED_LEASE_SECONDS + 1
                release.set()
            cleanup.result(timeout=2)
            result = opened.result(timeout=2)
        self.assertFalse(folder.exists())
        self.assertEqual(result["error"], "gallery_manifest_invalid")
        self.rpc.assert_not_called()

    def test_rogue_or_unknown_kodi_does_not_authorize_cache_deletion(self) -> None:
        folder = self.service.root / "uncertain"
        folder.mkdir(parents=True)
        (folder / "manifest.json").write_text(
            json.dumps({"request_id": "uncertain", "start": gallery.START.isoformat()})
        )
        self.service.running = lambda: True
        self.rpc.side_effect = http.client.IncompleteRead(b"private")
        self.service._cleanup_completed()
        self.assertTrue(folder.exists())

    def test_new_video_intent_invalidates_old_prepared_gallery(self) -> None:
        with patch.object(
            self.service, "_request", side_effect=self.responses("2025:10:15 00:00:00")
        ):
            self.command({"action": "prepare", "request_id": "old-intent"})
        self.service.fence_pending_video()
        result = self.command({"action": "open", "request_id": "old-intent"})
        self.assertEqual(result["error"], "gallery_superseded")
        self.rpc.assert_not_called()

    def test_new_gallery_begin_fences_old_preparation_before_any_new_download(
        self,
    ) -> None:
        with patch.object(
            self.service, "_request", side_effect=self.responses("2025:10:15 00:00:00")
        ):
            self.command({"action": "prepare", "request_id": "older-gallery"})
        self.assertTrue(
            self.service.command({"action": "begin", "request_id": "newer-gallery"})[
                "ok"
            ]
        )
        result = self.command({"action": "open", "request_id": "older-gallery"})
        self.assertEqual(result["error"], "gallery_superseded")
        self.rpc.assert_not_called()

    def test_new_gallery_begin_preserves_already_confirmed_picture(self) -> None:
        native = self.delayed_picture("confirmed")
        self.command({"action": "open", "request_id": "confirmed"})
        native.appear()
        self.assertTrue(
            self.command({"action": "status", "request_id": "confirmed"})["active"]
        )
        self.assertTrue(
            self.service.command({"action": "begin", "request_id": "replacement"})["ok"]
        )
        self.assertTrue(
            self.command({"action": "status", "request_id": "confirmed"})["active"]
        )
        self.assertNotIn("Player.Stop", native.calls)
        self.assertFalse(self.service.journal.records["confirmed"]["cancelled"])

    def test_newer_video_fences_a_gallery_queued_before_preparation(self) -> None:
        self.service.command({"action": "begin", "request_id": "queued"})
        self.service.fence_pending_video()
        with patch.object(self.service, "_request") as source:
            result = self.service.command({"action": "prepare", "request_id": "queued"})
        self.assertEqual(result["error"], "gallery_superseded")
        source.assert_not_called()
        self.rpc.assert_not_called()

    def test_preparation_without_accepted_intent_fails_closed(self) -> None:
        result = self.service.command({"action": "prepare", "request_id": "unknown"})
        self.assertEqual(result["error"], "gallery_superseded")
        self.rpc.assert_not_called()

    def test_own_delayed_stop_finishes_before_new_native_open(self) -> None:
        for name in ("first", "second"):
            with patch.object(
                self.service,
                "_request",
                side_effect=self.responses("2025:10:15 00:00:00"),
            ):
                self.command({"action": "prepare", "request_id": name})
        entered, release = threading.Event(), threading.Event()
        active = ["first"]
        mutations = []

        def rpc(method: str, params: dict, **_kwargs: Any) -> dict:
            result = None
            if method == "Player.GetActivePlayers":
                result = [{"type": "picture", "playerid": 2}] if active else []
            elif method == "Player.GetItem":
                entered.set()
                if not release.wait(2):
                    raise TimeoutError
                result = {
                    "item": {"file": str(self.service.root / active[0] / "0000.jpg")}
                }
            elif method == "Player.Stop":
                mutations.append("stop")
                active.clear()
                result = "OK"
            elif method == "Player.Open":
                mutations.append("open")
                active[:] = [Path(params["item"]["path"]).name]
            return {"ok": True, "body": {"result": result}}

        self.rpc.side_effect = rpc
        self.service.running = lambda: True
        with ThreadPoolExecutor(max_workers=2) as pool:
            stop = pool.submit(
                self.service.command, {"action": "stop", "request_id": "first"}
            )
            self.assertTrue(entered.wait(2))
            opened = pool.submit(
                self.command, {"action": "open", "request_id": "second"}
            )
            self.assertFalse(opened.done())
            release.set()
            self.assertTrue(stop.result(timeout=2)["ok"])
            self.assertTrue(opened.result(timeout=2)["ok"])
        self.assertEqual(mutations, ["stop", "open"])
        self.assertEqual(active, ["second"])

    def test_expired_dispatched_gallery_reconciles_after_shutdown_and_gc(self) -> None:
        with patch.object(
            self.service, "_request", side_effect=self.responses("2025:10:15 00:00:00")
        ):
            first = self.command({"action": "prepare", "request_id": "first-day"})
        self.rpc.return_value = {"ok": True, "body": {"result": "OK"}}
        self.assertTrue(
            self.command({"action": "open", "request_id": "first-day"})["ok"]
        )
        with patch.object(
            gallery.time,
            "time",
            return_value=time.time() + gallery.PREPARED_LEASE_SECONDS + 1,
        ):
            self.service._cleanup_completed()
        self.assertFalse(Path(first["directory"]).exists())
        self.rpc.reset_mock()
        retired = self.command({"action": "status", "request_id": "first-day"})
        self.assertTrue(retired["ok"])
        self.assertFalse(retired["active"])
        self.rpc.assert_not_called()
        with patch.object(
            self.service, "_request", side_effect=self.responses("2025:10:15 00:00:00")
        ):
            self.command({"action": "prepare", "request_id": "next-day"})
        self.assertTrue(
            self.command({"action": "open", "request_id": "next-day"})["ok"]
        )
        self.assertEqual(self.rpc.call_args.args[0], "Player.Open")

    def test_missing_manifest_reconciles_native_picture_absence(self) -> None:
        self.service.running = lambda: True
        self.rpc.return_value = {
            "ok": True,
            "body": {"result": [{"playerid": 1, "type": "video"}]},
        }
        result = self.command({"action": "stop", "request_id": "retired"})
        self.assertTrue(result["ok"])
        self.assertFalse(result["active"])
        self.assertFalse(result["acted"])
        self.assertEqual(
            [call.args[0] for call in self.rpc.call_args_list],
            ["Player.GetActivePlayers"],
        )

    def test_missing_manifest_never_authorizes_stopping_foreign_picture(self) -> None:
        self.service.running = lambda: True
        self.rpc.side_effect = [
            {"ok": True, "body": {"result": [{"playerid": 2, "type": "picture"}]}},
            {
                "ok": True,
                "body": {"result": {"item": {"file": "/foreign/picture.jpg"}}},
            },
        ]
        result = self.command({"action": "stop", "request_id": "retired"})
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "gallery_manifest_invalid")
        self.assertEqual(
            [call.args[0] for call in self.rpc.call_args_list],
            ["Player.GetActivePlayers", "Player.GetItem"],
        )

    def test_missing_manifest_and_unknown_native_state_keep_the_handle_unsettled(
        self,
    ) -> None:
        self.service.running = lambda: True
        self.rpc.side_effect = TimeoutError
        result = self.command({"action": "stop", "request_id": "retired"})
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "kodi_unavailable")
        self.assertEqual(
            [call.args[0] for call in self.rpc.call_args_list],
            ["Player.GetActivePlayers"],
        )

    def test_video_admitted_during_download_prevents_preparation_success(self) -> None:
        responses = iter(self.responses("2025:10:15 00:00:00"))

        def download(_source: dict, path: str, *_args: Any, **_kwargs: Any) -> bytes:
            if "thumbnail" in path:
                self.service.fence_pending_video()
            return next(responses)

        with patch.object(self.service, "_request", side_effect=download):
            result = self.command({"action": "prepare", "request_id": "superseded"})
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "gallery_superseded")
        self.assertFalse((self.service.root / "superseded").exists())
        self.rpc.assert_not_called()

    def delayed_picture(self, request_id: str = "late") -> DelayedPictureNative:
        with patch.object(
            self.service, "_request", side_effect=self.responses("2025:10:15 00:00:00")
        ):
            self.command({"action": "prepare", "request_id": request_id})
        native = DelayedPictureNative()
        self.service.rpc = native.rpc
        self.service.running = lambda: native.running
        return native

    def test_proven_negative_open_ack_settles_only_that_receipt_and_allows_retry(
        self,
    ) -> None:
        self.delayed_picture("rejected")
        self.service.rpc = Mock(return_value={"ok": True, "not_dispatched": True})
        response = self.command({"action": "open", "request_id": "rejected"})
        self.assertEqual(response["error"], "kodi_open_rejected")
        self.assertTrue(response.get("not_dispatched"))
        self.assertEqual(
            self.service.journal.records["rejected"],
            {"phase": "settled", "cancelled": True},
        )
        self.delayed_picture("retry")
        self.assertTrue(self.command({"action": "open", "request_id": "retry"})["ok"])
        self.assertEqual(self.service.journal.records["retry"]["phase"], "pending")

    def test_unclassified_negative_response_keeps_unknown_open_pending(self) -> None:
        self.delayed_picture("unknown")
        self.service.rpc = Mock(
            return_value={"ok": True, "body": {"error": {"code": -32603}}}
        )
        response = self.command({"action": "open", "request_id": "unknown"})
        self.assertEqual(response["error"], "kodi_unavailable")
        self.assertEqual(self.service.journal.records["unknown"]["phase"], "pending")

    def test_cancelled_ack_later_than_launch_polling_is_reconciled_periodically(
        self,
    ) -> None:
        native = self.delayed_picture()
        self.assertTrue(self.command({"action": "open", "request_id": "late"})["ok"])
        for _ in range(10):
            result = self.command({"action": "status", "request_id": "late"})
            self.assertEqual(result["error"], "gallery_open_pending")
        stopped = self.command({"action": "stop", "request_id": "late"})
        self.assertEqual(stopped["error"], "gallery_open_pending")
        self.assertFalse(native.stopped.is_set())
        native.observed.clear()
        with patch.object(gallery, "RECONCILE_INTERVAL", 0.01):
            self.service.start_reconciler()
            try:
                self.assertTrue(native.observed.wait(1))
                native.appear()
                self.assertTrue(native.stopped.wait(1))
            finally:
                self.service.close()
        self.assertEqual(self.service.journal.records["late"]["phase"], "settled")
        self.assertIsNone(native.file)

    def test_cancelled_ack_survives_service_restart_and_stops_only_its_late_picture(
        self,
    ) -> None:
        native = self.delayed_picture()
        self.command({"action": "open", "request_id": "late"})
        self.command({"action": "stop", "request_id": "late"})
        self.service.close()
        self.service = gallery.PhotoGallery(
            self.root, native.rpc, running=lambda: native.running
        )
        self.assertEqual(
            self.service.journal.records["late"],
            {"phase": "pending", "cancelled": True},
        )
        native.file = "/foreign/slideshow.jpg"
        self.service.reconcile_cancelled()
        self.assertFalse(native.stopped.is_set())
        native.appear()
        with patch.object(gallery, "RECONCILE_INTERVAL", 0.01):
            self.service.start_reconciler()
            try:
                self.assertTrue(native.stopped.wait(1))
            finally:
                self.service.close()
        self.assertEqual(self.service.journal.records["late"]["phase"], "settled")
        self.assertEqual(self.service.journal.path.stat().st_mode & 0o777, 0o600)

    def test_lost_open_reply_remains_pending_until_positive_owned_cancellation(
        self,
    ) -> None:
        native = self.delayed_picture()
        native.lost_reply = True
        result = self.command({"action": "open", "request_id": "late"})
        self.assertFalse(result["ok"])
        self.assertEqual(self.service.journal.records["late"]["phase"], "pending")
        self.command({"action": "stop", "request_id": "late"})
        self.service.reconcile_cancelled()
        self.assertFalse(native.stopped.is_set())
        native.appear()
        self.service.reconcile_cancelled()
        self.assertTrue(native.stopped.is_set())
        self.assertEqual(self.service.journal.records["late"]["phase"], "settled")

    def test_unknown_stop_survives_disappearance_restart_and_blocks_replacement(
        self,
    ) -> None:
        native = self.delayed_picture("old")
        self.assertTrue(self.command({"action": "open", "request_id": "old"})["ok"])
        native.appear()
        self.assertTrue(
            self.command({"action": "status", "request_id": "old"})["active"]
        )
        native.lost_stop_reply = True
        stopped = self.command({"action": "stop", "request_id": "old"})
        self.assertEqual(stopped["error"], "kodi_unavailable")
        native.file = None  # Natural disappearance does not acknowledge the lost Stop.
        self.service.close()
        self.service = gallery.PhotoGallery(
            self.root, native.rpc, running=lambda: native.running
        )
        self.assertTrue(self.service.journal.valid)
        status = self.command({"action": "status", "request_id": "old"})
        self.assertEqual(status.get("error"), "gallery_stop_unconfirmed")
        self.service.reconcile_cancelled()
        self.assertEqual(native.calls.count("Player.Stop"), 1)
        with patch.object(
            self.service, "_request", side_effect=self.responses("2025:10:15 00:00:00")
        ):
            self.assertTrue(
                self.command({"action": "prepare", "request_id": "new"})["ok"]
            )
        refused = self.command({"action": "open", "request_id": "new"})
        self.assertEqual(refused["error"], "gallery_open_pending")
        with self.assertRaisesRegex(gallery.GalleryError, "gallery_open_pending"):
            self.service.yield_to_video(time.monotonic() + 3)
        self.assertEqual(native.calls.count("Player.Open"), 1)
        native.file = None  # Even eventual Stop execution has no correlated response.
        self.assertEqual(
            self.command({"action": "status", "request_id": "old"}).get("error"),
            "gallery_stop_unconfirmed",
        )
        native.running = False
        self.assertTrue(
            self.command({"action": "status", "request_id": "old"})["retired"]
        )
        native.running = True
        native.lost_stop_reply = False
        self.assertTrue(self.command({"action": "open", "request_id": "new"})["ok"])

    def test_expiry_during_stop_save_restores_unsent_delivery(self) -> None:
        self.assert_stop_not_sent_after_save("stop")

    def test_expiry_during_handoff_save_restores_unsent_delivery(self) -> None:
        self.assert_stop_not_sent_after_save("yield")

    def assert_stop_not_sent_after_save(self, action: str) -> None:
        request = f"unsent-{action}"
        native = self.delayed_picture(request)
        self.command({"action": "open", "request_id": request})
        native.appear()
        self.command({"action": "status", "request_id": request})
        clock = [10.0]
        save = self.service.journal.change

        def expire_during_save(request_id: str, **changes: Any) -> None:
            save(request_id, **changes)
            if changes.get("phase") == "stopping":
                clock[0] = 31.0

        with (
            patch.object(gallery.time, "monotonic", side_effect=lambda: clock[0]),
            patch.object(
                self.service.journal, "change", side_effect=expire_during_save
            ),
        ):
            if action == "stop":
                response = self.command({"action": "stop", "request_id": request})
                self.assertFalse(response["ok"])
                self.assertTrue(response.get("not_dispatched"))
            else:
                with self.assertRaises(gallery.GalleryError):
                    self.service.yield_to_video(30.0)
        self.assertEqual(native.calls.count("Player.Stop"), 0)
        self.assertEqual(self.service.journal.records[request]["phase"], "active")
        self.service.close()
        self.service = gallery.PhotoGallery(
            self.root, native.rpc, running=lambda: native.running
        )
        self.assertEqual(self.service.journal.records[request]["phase"], "active")
        self.assertTrue(self.command({"action": "stop", "request_id": request})["ok"])
        self.assertEqual(native.calls.count("Player.Stop"), 1)
        self.assertIsNone(native.file)

    def test_expiry_after_open_receipt_save_is_definitely_unsent(self) -> None:
        native = self.delayed_picture("unsent-open")
        save = self.service.journal.change
        clock = [10.0]

        def expire_during_save(request_id: str, **changes: Any) -> None:
            save(request_id, **changes)
            if changes.get("phase") == "pending":
                clock[0] = 31.0

        with (
            patch.object(gallery.time, "monotonic", side_effect=lambda: clock[0]),
            patch.object(
                self.service.journal, "change", side_effect=expire_during_save
            ),
        ):
            result = self.command({"action": "open", "request_id": "unsent-open"})
        self.assertFalse(result["ok"])
        self.assertTrue(result.get("not_dispatched"))
        self.assertEqual(native.calls.count("Player.Open"), 0)
        self.assertEqual(
            self.service.journal.records["unsent-open"]["phase"], "settled"
        )
        self.delayed_picture("retry-unsent")
        self.assertTrue(
            self.command({"action": "open", "request_id": "retry-unsent"})["ok"]
        )

    def test_malformed_success_does_not_acknowledge_picture_stop(self) -> None:
        for index, malformed in enumerate((None, False, {})):
            with self.subTest(result=malformed):
                request_id = f"bad-stop-{index}"
                native = self.delayed_picture(request_id)
                self.assertTrue(
                    self.command({"action": "open", "request_id": request_id})["ok"]
                )
                native.appear()
                original_rpc = native.rpc

                def malformed_stop(
                    method: str,
                    params: dict,
                    reply: Any = malformed,
                    invoke: Any = original_rpc,
                    **kwargs: Any,
                ) -> dict:
                    response = invoke(method, params, **kwargs)
                    if method == "Player.Stop":
                        response["body"]["result"] = reply
                    return response

                self.service.rpc = malformed_stop
                stopped = self.command({"action": "stop", "request_id": request_id})
                self.assertEqual(stopped.get("error"), "gallery_stop_unconfirmed")
                self.assertEqual(
                    self.service.journal.records[request_id]["phase"], "stopping"
                )
                self.service.reconcile_cancelled()
                self.assertEqual(native.calls.count("Player.Stop"), 1)
                native.running = False
                self.assertTrue(
                    self.command({"action": "status", "request_id": request_id})[
                        "retired"
                    ]
                )

    def test_video_handoff_retains_unknown_picture_stop_until_process_off(self) -> None:
        native = self.delayed_picture("old")
        self.command({"action": "open", "request_id": "old"})
        native.appear()
        native.lost_stop_reply = True
        with self.assertRaisesRegex(gallery.GalleryError, "kodi_unavailable"):
            self.service.yield_to_video(time.monotonic() + 3)
        native.file = None
        with self.assertRaisesRegex(gallery.GalleryError, "gallery_open_pending"):
            self.service.yield_to_video(time.monotonic() + 3)
        self.assertEqual(native.calls.count("Player.Stop"), 1)
        native.running = False
        self.service.yield_to_video(time.monotonic() + 3)
        self.assertEqual(self.service.journal.records["old"]["phase"], "settled")

    def test_unobserved_dispatch_prevents_gc_even_after_preparation_lease_expires(
        self,
    ) -> None:
        native = self.delayed_picture()
        self.command({"action": "open", "request_id": "late"})
        folder = self.service.root / "late"
        with patch.object(
            gallery.time,
            "time",
            return_value=time.time() + gallery.PREPARED_LEASE_SECONDS + 1,
        ):
            self.service._cleanup_completed()
            self.assertTrue(folder.exists())
            native.running = False
            self.service._cleanup_completed()
        self.assertFalse(folder.exists())
        self.assertEqual(self.service.journal.records["late"]["phase"], "settled")
        native.file = "/unrelated/current.jpg"
        native.running = True
        status = self.command({"action": "status", "request_id": "late"})
        self.assertTrue(status["ok"])
        self.assertFalse(status["active"])
        self.assertFalse(native.stopped.is_set())

    def test_host_cancellation_is_visible_when_its_late_picture_appears(self) -> None:
        native = self.delayed_picture()
        self.command({"action": "open", "request_id": "late"})
        self.service.fence_pending_video()
        native.appear()
        status = self.command({"action": "status", "request_id": "late"})
        self.assertTrue(status["active"])
        self.assertTrue(status["cancelled"])
        self.service.reconcile_cancelled()
        status = self.command({"action": "status", "request_id": "late"})
        self.assertFalse(status["active"])
        self.assertTrue(status["cancelled"])

    def test_pending_dispatch_blocks_video_handoff_until_the_late_picture_is_settled(
        self,
    ) -> None:
        native = self.delayed_picture()
        self.command({"action": "open", "request_id": "late"})
        with self.assertRaisesRegex(gallery.GalleryError, "gallery_open_pending"):
            self.service.yield_to_video(time.monotonic() + 3)
        self.assertFalse(native.stopped.is_set())
        native.appear()
        self.service.reconcile_cancelled()
        self.service.yield_to_video(time.monotonic() + 3)
        self.assertEqual(self.service.journal.records["late"]["phase"], "settled")

    def test_a_generation_cannot_be_reopened_after_terminal_proof(self) -> None:
        native = self.delayed_picture()
        self.command({"action": "open", "request_id": "late"})
        native.running = False
        self.assertFalse(
            self.command({"action": "status", "request_id": "late"})["active"]
        )
        native.running = True
        result = self.command({"action": "open", "request_id": "late"})
        self.assertEqual(result["error"], "gallery_request_already_used")
        self.assertEqual(native.calls.count("Player.Open"), 1)

    def test_bad_pagination_is_rejected(self) -> None:
        with patch.object(self.service, "_request", return_value=self.response([], 1)):
            result = self.command({"action": "prepare", "request_id": "bad-page"})
        self.assertEqual(result["error"], "photo_catalog_invalid")

    def test_video_hidden_archived_and_trash_not_candidates(self) -> None:
        for extra in [
            {"type": "VIDEO"},
            {"visibility": "hidden"},
            {"isArchived": True},
            {"isTrashed": True},
        ]:
            with patch.object(
                self.service,
                "_request",
                return_value=self.response([self.asset(**extra)]),
            ):
                self.assertEqual(
                    self.service._candidates([self.source], time.monotonic() + 5), []
                )

    def test_private_configuration_required(self) -> None:
        (self.root / "photo-gallery.json").chmod(0o644)
        result = self.command({"action": "prepare", "request_id": "perms"})
        self.assertEqual(result["error"], "gallery_configuration_permissions")

    def test_open_requires_exact_nonempty_power_revision(self) -> None:
        for revision in (None, "", 1, True, "x" * 81, "epoch:1\n"):
            with (
                self.subTest(revision=revision),
                self.assertRaisesRegex(ValueError, "invalid_gallery_power_revision"),
            ):
                self.service.command(
                    {
                        "action": "open",
                        "request_id": "valid",
                        "power_revision": revision,
                    }
                )
        self.rpc.assert_not_called()

    def test_invalid_request_id_and_action_rejected(self) -> None:
        for payload in [
            {"action": "prepare", "request_id": "../escape"},
            {"action": "start", "request_id": "ok"},
            {"action": "prepare", "request_id": "ok", "cutoff": "1900"},
        ]:
            with self.assertRaises(ValueError):
                self.command(payload)

    def test_finished_cache_is_removed_but_unknown_and_active_are_preserved(
        self,
    ) -> None:
        with patch.object(
            self.service, "_request", side_effect=self.responses("2025:10:15 00:00:00")
        ):
            prepared = self.command({"action": "prepare", "request_id": "owned"})
        folder = Path(prepared["directory"])
        self.service.running = lambda: True
        self.rpc.return_value = {"ok": False}
        self.service._cleanup_completed()
        self.assertTrue(folder.exists())
        self.rpc.side_effect = [
            {"ok": True, "body": {"result": [{"playerid": 2, "type": "picture"}]}},
            {
                "ok": True,
                "body": {"result": {"item": {"file": str(folder / "0000.jpg")}}},
            },
        ]
        self.service._cleanup_completed()
        self.assertTrue(folder.exists())
        self.service.running = lambda: False
        with patch.object(
            gallery.time,
            "time",
            return_value=time.time() + gallery.PREPARED_LEASE_SECONDS + 1,
        ):
            self.service._cleanup_completed()
        self.assertFalse(folder.exists())

    def test_status_is_available_during_replacement_preparation(self) -> None:
        with patch.object(
            self.service, "_request", side_effect=self.responses("2025:10:15 00:00:00")
        ):
            self.command({"action": "prepare", "request_id": "active"})
        self.rpc.return_value = {"ok": True, "body": {"result": []}}
        self.service.lock.acquire()
        try:
            result = self.command({"action": "status", "request_id": "active"})
        finally:
            self.service.lock.release()
        self.assertTrue(result["ok"])
        self.assertFalse(result["active"])

    def test_owned_interrupted_cache_is_reclaimed_and_foreign_cache_is_preserved(
        self,
    ) -> None:
        folder = self.service.root / "interrupted"
        folder.mkdir(parents=True)
        (folder / "preparing.json").write_text(
            json.dumps(
                {"request_id": "interrupted", "start": gallery.START.isoformat()}
            )
        )
        (folder / "0000.jpg").write_bytes(b"partial")
        foreign = self.service.root / "unrelated"
        foreign.mkdir()
        (foreign / "0000.jpg").write_bytes(b"foreign")
        self.service._cleanup_completed()
        self.assertFalse(folder.exists())
        self.assertTrue(foreign.exists())

    def test_hostname_source_is_rejected_before_dns(self) -> None:
        self.source["url"] = "https://photos.example/api"
        (self.root / "photo-gallery.json").write_text(
            json.dumps({"sources": [self.source]})
        )
        with patch.object(gallery.socket, "getaddrinfo") as resolver:
            result = self.command({"action": "prepare", "request_id": "no-dns"})
        self.assertEqual(result["error"], "gallery_not_configured")
        resolver.assert_not_called()

    def test_non_mapping_source_is_a_clean_configuration_error(self) -> None:
        (self.root / "photo-gallery.json").write_text(json.dumps({"sources": ["bad"]}))
        result = self.command({"action": "prepare", "request_id": "bad-config"})
        self.assertEqual(result["error"], "gallery_not_configured")

    def test_trickling_response_has_wall_deadline_and_releases_prepare_lock(
        self,
    ) -> None:
        stopped = threading.Event()
        connection = Mock()
        gallery.connect_source.return_value.shutdown.side_effect = lambda *_args: (
            stopped.set()
        )
        response = Mock(status=200, length=None)

        def read1(_size: int) -> bytes:
            if stopped.wait(0.005):
                return b""
            return b"x"

        response.read1.side_effect = read1
        connection.getresponse.return_value = response
        started = time.monotonic()
        with (
            patch.object(
                gallery.http.client, "HTTPSConnection", return_value=connection
            ),
            patch.object(gallery, "REQUEST_TIMEOUT", 0.05),
        ):
            result = self.command({"action": "prepare", "request_id": "slow"})
        self.assertFalse(result["ok"])
        self.assertLess(time.monotonic() - started, 0.5)
        self.assertFalse(self.service.lock.locked())
        connection.close.assert_called_once()

    def test_broken_http_response_is_sanitized(self) -> None:
        connection = Mock()
        connection.getresponse.side_effect = http.client.IncompleteRead(
            b"private bytes"
        )
        with patch.object(
            gallery.http.client, "HTTPSConnection", return_value=connection
        ):
            result = self.command({"action": "prepare", "request_id": "broken-http"})
        self.assertEqual(result["error"], "photo_service_unavailable")
        self.assertNotIn("private", json.dumps(result))

    def test_status_does_not_claim_another_picture_or_video(self) -> None:
        with patch.object(
            self.service, "_request", side_effect=self.responses("2025:10:15 00:00:00")
        ):
            self.command({"action": "prepare", "request_id": "status"})
        self.service.running = lambda: True
        self.rpc.side_effect = [
            {"ok": True, "body": {"result": [{"playerid": 2, "type": "picture"}]}},
            {"ok": True, "body": {"result": {"item": {"file": "/some/other.jpg"}}}},
        ]
        self.assertFalse(
            self.command({"action": "status", "request_id": "status"})["active"]
        )
        self.assertEqual(
            [call.args[0] for call in self.rpc.call_args_list],
            ["Player.GetActivePlayers", "Player.GetItem"],
        )


if __name__ == "__main__":
    unittest.main()
