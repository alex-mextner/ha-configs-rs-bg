# Copyright (c) 2026 Ultra. All rights reserved.
"""Offline regression tests for the unified input and isolated video downloads."""

# Existing tests use real stdlib assertions and nonpackage unittest discovery.
# ruff: noqa: INP001, PT009, PT027
from __future__ import annotations

import base64
import contextlib
import fcntl
import hashlib
import importlib.util
import io
import json
import os
import signal
import socket
import stat
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, Mock, patch

ROOT = Path(__file__).resolve().parents[1]
HOST = ROOT / "scripts/host"
GIB = 1024**3


def module(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    sys.modules[name] = result
    spec.loader.exec_module(result)
    return result


FIXTURE = module(
    "unified_legacy_fixture", ROOT / "tests/test_rutracker_search_behavior.py"
)
NETWORK = module("ha_media_download_network", HOST / "ha_media_download_network.py")
METADATA = module("ha_media_download_metadata", HOST / "ha_media_download_metadata.py")
WORKER = module("unified_video_worker", HOST / "ha_media_download_worker.py")
DOWNLOADS = module("unified_video_downloads", HOST / "ha_media_downloads.py")
MEDIA = module("unified_media_catalog", HOST / "ha_kodi_media.py")


class InputTests(unittest.IsolatedAsyncioTestCase):
    """The input prepares links and never mistakes a title for a download."""

    def setUp(self) -> None:
        self.original = FIXTURE.load_subject()
        self.input = sys.modules[self.original.__name__ + ".unified_input"]
        self.hass = SimpleNamespace(data={self.original.DOMAIN: {"config": {}}})
        self.callbacks = self.input.Callbacks(AsyncMock(), AsyncMock(), AsyncMock())
        self.service = self.input.UnifiedInput(self.hass, self.callbacks)
        self.service.binding = Mock(return_value=("entry", "native-url"))

    def test_titles_and_schemeless_supported_links(self) -> None:
        classify = self.input.classify_input
        self.assertEqual(classify("The Matrix")["kind"], "search")
        self.assertEqual(classify("Alien: Covenant")["kind"], "search")
        self.assertEqual(
            classify("youtu.be/abcdefghijk")["url"], "https://youtu.be/abcdefghijk"
        )
        self.assertEqual(
            classify("https://rutracker.org/forum/viewtopic.php?t=123")["topic_id"],
            "123",
        )
        self.assertEqual(
            classify(
                "https://other.example/movie?next=rutracker.org/forum/viewtopic.php?t=123"
            )["kind"],
            "video",
        )

    def test_reordered_base32_magnet_normalized_to_canonical_identity(self) -> None:
        result = self.input.classify_input("MAGNET:?dn=Example&xt=urn:btih:" + "A" * 32)
        self.assertEqual(result["infohash"], "0" * 40)
        self.assertTrue(result["magnet"].startswith("magnet:?xt=urn:btih:"))
        self.assertEqual(self.original.creation_hash(result["magnet"]), "0" * 40)

    def test_conflicting_invalid_and_missing_magnets_rejected(self) -> None:
        for value in [
            "magnet:?xt=urn:btih:short",
            "magnet:?dn=NoHash",
            "magnet:?xt=urn:btih:" + "a" * 40 + "&xt=urn:btih:" + "b" * 40,
        ]:
            with self.subTest(value=value), self.assertRaises(self.input.InputError):
                self.input.classify_input(value)

    def test_local_credentials_and_non_http_links_rejected_before_io(self) -> None:
        for value in [
            "file:///etc/passwd",
            "ftp://example.com/video",
            "https://user:secret@example.com/",
            "http://127.0.0.1/",
            "http://169.254.169.254/latest",
            "http://[::1]/",
            "http://[::ffff:127.0.0.1]/",
            "http://home.local/video",
            "https://example.com:8787/video",
        ]:
            with self.subTest(value=value), self.assertRaises(self.input.InputError):
                self.input.classify_input(value)

    async def test_resolve_magnet_only_prepares_then_explicit_add_uses_same_preview(
        self,
    ) -> None:
        value = "magnet:?dn=Example&xt=urn:btih:" + "a" * 40
        call = SimpleNamespace(data={"input": value, "media_type": "movies"})
        result = await self.service.resolve(call)
        self.assertEqual(result["kind"], "torrent")
        self.callbacks.add.assert_not_awaited()
        self.callbacks.add.return_value = {"ok": True}
        await self.service.add_torrent(
            SimpleNamespace(
                data={"request_id": result["request_id"], "entry_id": "entry"}
            )
        )
        request, selection = self.callbacks.add.await_args.args
        self.assertFalse(request.data["paused"])
        self.assertEqual(self.original.creation_hash(selection["magnet"]), "a" * 40)
        self.assertEqual(selection["source_name"], "Magnet")

    async def test_changed_entry_and_expired_preview_cannot_start_download(
        self,
    ) -> None:
        ident = self.service.remember(
            ("entry", "native-url"), {"kind": "video", "host_request_id": "host"}
        )
        self.service.binding.return_value = ("other", "native-url")
        self.service.bridge = AsyncMock()
        with self.assertRaises(self.input.InputError):
            await self.service.download(
                SimpleNamespace(data={"request_id": ident, "format_id": "f"})
            )
        self.service.bridge.assert_not_awaited()
        self.service.binding.return_value = ("entry", "native-url")
        self.service.previews[ident]["expires"] = 0
        with self.assertRaises(self.input.InputError):
            await self.service.download(
                SimpleNamespace(data={"request_id": ident, "format_id": "f"})
            )
        self.service.bridge.assert_not_awaited()

    async def test_video_download_preserves_explicit_other_and_category(self) -> None:
        ident = self.service.remember(
            ("entry", "native-url"), {"kind": "video", "host_request_id": "host"}
        )
        self.service.bridge = AsyncMock(return_value={"ok": True})
        await self.service.download(
            SimpleNamespace(
                data={
                    "request_id": ident,
                    "format_id": "opaque",
                    "allow_other": True,
                    "media_type": "movies",
                }
            )
        )
        self.service.bridge.assert_awaited_once_with(
            "start",
            {
                "request_id": "host",
                "format_id": "opaque",
                "allow_other": True,
                "media_type": "movies",
            },
        )

    async def test_torrent_file_preview_keeps_original_metainfo_until_explicit_add(
        self,
    ) -> None:
        raw = b"d4:infod4:name7:Example6:lengthi1eee"
        digest = hashlib.sha1(raw[7:-1], usedforsecurity=False).hexdigest()
        encoded = base64.b64encode(raw).decode("ascii")
        self.service.bridge = AsyncMock(
            return_value={
                "ok": True,
                "infohash": digest,
                "metainfo": encoded,
                "title": "Example",
                "url": "https://files.example/",
            }
        )
        result = await self.service.resolve(
            SimpleNamespace(
                data={
                    "input": "https://files.example/name.torrent?secret=token",
                    "media_type": "movies",
                }
            )
        )
        self.callbacks.add.assert_not_awaited()
        self.assertNotIn("metainfo", result)
        self.assertEqual(result["kind"], "torrent")
        self.callbacks.add.return_value = {"ok": True}
        await self.service.add_torrent(
            SimpleNamespace(
                data={"request_id": result["request_id"], "entry_id": "entry"}
            )
        )
        request, selection = self.callbacks.add.await_args.args
        self.assertEqual(request.data["entry_id"], "entry")
        params = self.original._add_parameters(request.data, selection)
        self.assertEqual(params["metainfo"], encoded)
        self.assertNotIn("filename", params)

    def test_selected_native_and_old_add_configuration_must_share_endpoint(
        self,
    ) -> None:
        self.hass.data[self.original.DOMAIN]["config"] = {
            "host": "media.example",
            "port": 9091,
            "path": "/transmission/rpc",
            "media_bridge_url": "http://media.example:8787",
            "media_bridge_token": "private",
        }
        handler = self.input.UnifiedInput(self.hass, self.callbacks)
        call = SimpleNamespace(data={"entry_id": "entry"})
        coordinator = SimpleNamespace(
            api=SimpleNamespace(url="http://media.example:9091/transmission/rpc")
        )
        with patch.object(self.input, "_coordinator", return_value=coordinator):
            self.assertEqual(handler.binding(call)[0], "entry")
            coordinator.api.url = "http://other.example:9091/transmission/rpc"
            with self.assertRaises(self.input.InputError):
                handler.binding(call)
            coordinator.api.url = "http://media.example:9091/transmission/rpc"
            self.hass.data[self.original.DOMAIN]["config"]["host"] = "other.example"
            with self.assertRaises(self.input.InputError):
                handler.binding(call)


class PirateBayTests(unittest.TestCase):
    """Source failure does not conceal independent, usable results."""

    def setUp(self) -> None:
        parent = FIXTURE.load_subject()
        self.subject = sys.modules[parent.__name__ + ".piratebay"]
        self.item = {
            "id": "123",
            "info_hash": "a" * 40,
            "name": "Example 1080p",
            "size": str(2 * GIB),
            "category": "207",
            "seeders": "8",
            "leechers": "2",
        }

    def test_video_categories_size_and_no_results_sentinel(self) -> None:
        result = self.subject.rows_from_payload([self.item, {"id": "0"}], "movies", 1)
        self.assertEqual(len(result), 1)
        self.assertTrue(result[0]["preferred"])
        self.assertEqual(result[0]["size_bytes"], 2 * GIB)
        self.assertEqual(result[0]["source_name"], "The Pirate Bay")
        self.assertEqual(
            self.subject.rows_from_payload(
                [{**self.item, "category": "400"}], "both", 0
            ),
            [],
        )

    def test_rutracker_denied_preserves_pirate_bay_release_and_safe_cache(self) -> None:
        rows = self.subject.rows_from_payload([self.item], "movies", 1)
        response = self.subject.merge_results(
            {
                "status": "error",
                "error_code": "access_blocked",
                "results": [],
                "notes": [],
            },
            rows,
            {"query": "Example", "max_results": 8},
        )
        self.assertEqual(response["status"], "done")
        self.assertEqual(response["provider_errors"], {"rutracker": "access_blocked"})
        self.assertTrue(response["partial_results"])
        self.assertNotIn("magnet", response["results"][0])
        self.assertIn("magnet", response["_cache"]["tpb-123"])
        self.assertTrue(response["searched_at"])

    def test_identical_hash_deduplicated_across_providers(self) -> None:
        rows = self.subject.rows_from_payload([self.item], "movies", 1)
        old = {"id": "rt-1", "preferred": True, "seeders": 1, "downloadable": True}
        response = self.subject.merge_results(
            {
                "status": "done",
                "results": [old],
                "_cache": {
                    "rt-1": {**old, "magnet": "magnet:?xt=urn:btih:" + "a" * 40}
                },
            },
            rows,
            {"query": "Example", "max_results": 8},
        )
        self.assertEqual([row["id"] for row in response["results"]], ["rt-1"])

    def test_successful_empty_provider_not_reported_as_total_outage(self) -> None:
        response = self.subject.merge_results(
            {"status": "done", "results": [], "_cache": {}},
            [],
            {"query": "Absent"},
            "unavailable",
        )
        self.assertEqual(response["status"], "done")
        self.assertEqual(response["results"], [])


class NetworkTests(unittest.TestCase):
    """The worker rejects unsafe actual addresses and subprocess network escapes."""

    def test_special_and_mapped_addresses_denied(self) -> None:
        for address in [
            "127.0.0.1",
            "10.1.2.3",
            "169.254.169.254",
            "::1",
            "::ffff:192.168.0.1",
            "100.100.100.200",
        ]:
            self.assertFalse(NETWORK.public_address(address), address)
        self.assertTrue(NETWORK.public_address("93.184.216.34"))

    def test_mixed_dns_and_rebinding_connect_never_reach_private_address(self) -> None:
        public = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        private = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))
        with (
            patch.object(NETWORK, "_ORIGINAL_RESOLVE", return_value=[public, private]),
            self.assertRaises(OSError),
        ):
            NETWORK.guarded_resolve("video.example", 443)
        with (
            patch.object(NETWORK, "_ORIGINAL_RESOLVE", return_value=[private]),
            patch.object(NETWORK, "_ORIGINAL_CONNECT") as connect,
        ):
            with self.assertRaises(OSError):
                NETWORK.guarded_connect(
                    SimpleNamespace(family=socket.AF_INET), ("video.example", 443)
                )
            connect.assert_not_called()

    def test_connect_uses_validated_numeric_address_and_connect_ex_denies(self) -> None:
        public = (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
        sock = SimpleNamespace(family=socket.AF_INET)
        with (
            patch.object(NETWORK, "_ORIGINAL_RESOLVE", return_value=[public]),
            patch.object(NETWORK, "_ORIGINAL_CONNECT") as connect,
        ):
            NETWORK.guarded_connect(sock, ("video.example", 443))
            connect.assert_called_once_with(sock, ("93.184.216.34", 443))
        self.assertNotEqual(NETWORK.guarded_connect_ex(sock, ("127.0.0.1", 8787)), 0)

    def test_ffmpeg_inputs_are_local_only_and_runtime_cannot_gain_network(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ha-local-container-") as temporary:
            directory = Path(temporary)
            (directory / "a.mp4").write_bytes(b"video")
            (directory / "b.m4a").write_bytes(b"audio")
            with contextlib.chdir(directory):
                command = NETWORK.restricted_arguments(
                    ["ffmpeg", "-i", "file:a.mp4", "-i", "file:b.m4a", "file:out.mkv"],
                    {},
                )
                self.assertEqual(command.count("-protocol_whitelist"), 2)
                self.assertEqual(command.count("-format_whitelist"), 2)
                for arguments in (
                    ["ffmpeg", "-i", "../outside.mp4", "out.mkv"],
                    ["ffmpeg", "-f", "concat", "-i", "a.mp4", "out.mkv"],
                ):
                    with self.assertRaises(OSError):
                        NETWORK.restricted_arguments(arguments, {})
        for argv in [
            ["ffmpeg", "-i", "https://example.com/video", "out.mp4"],
            ["curl", "https://example.com"],
            ["deno", "run", "--allow-net", "code.js"],
            ["deno", "run", "-A", "code.js"],
        ]:
            with self.subTest(argv=argv), self.assertRaises(OSError):
                NETWORK.restricted_arguments(argv, {})
        self.assertTrue(issubclass(NETWORK.RestrictedPopen, NETWORK._ORIGINAL_POPEN))

    def test_permitted_children_inherit_the_same_attempt_and_job_lease(self) -> None:
        with (
            patch.object(NETWORK, "_LEASE_FDS", (10, 11)),
            patch.object(
                NETWORK._ORIGINAL_POPEN, "__init__", return_value=None
            ) as constructor,
        ):
            NETWORK.RestrictedPopen(["deno", "--version"])
        self.assertEqual(constructor.call_args.kwargs["pass_fds"], (10, 11))
        self.assertTrue(constructor.call_args.kwargs["close_fds"])


class DownloadTests(unittest.TestCase):
    """Durable jobs enforce identity, budget and cancellation without playback."""

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="ha-unified-download-test-")
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.ingest = Mock()
        self.service = DOWNLOADS.MediaDownloads(
            self.base / "state", self.base / "download", self.ingest
        )
        self.service.state_dir.mkdir()
        self.service.download_dir.mkdir()
        self.service._directories = Mock()
        self.service.thread = SimpleNamespace(is_alive=lambda: True)
        self.addCleanup(lambda: [os.close(fd) for fd in self.service.leases.values()])
        self.free = patch.object(
            DOWNLOADS.shutil,
            "disk_usage",
            return_value=SimpleNamespace(free=1024 * GIB),
        )
        self.free.start()
        self.addCleanup(self.free.stop)

    def preview(self, size: int | None = 2 * GIB, *, preferred: bool = True) -> dict:
        self.service.previews["request"] = {
            "expires": time.monotonic() + 60,
            "url": "https://video.example/item",
            "metadata": {
                "identity": "a" * 64,
                "title": "Example",
                "url": "https://video.example/item",
                "extractor": "Generic",
                "video_id": "item",
            },
            "formats": {
                "opaque": {
                    "format_id": "opaque",
                    "filesize": size,
                    "preferred": preferred,
                    "plan": {"ids": ["v", "a"], "height": 1080},
                }
            },
        }
        return {"request_id": "request", "format_id": "opaque", "media_type": "video"}

    def test_one_start_and_duplicate_are_idempotent_and_keep_category(self) -> None:
        payload = self.preview()
        first = self.service.start(payload)
        second = self.service.start(payload)
        self.assertEqual(first["job"]["id"], second["job"]["id"])
        self.assertTrue(second["duplicate"])
        self.assertEqual(len(self.service.jobs), 1)
        self.assertEqual(next(iter(self.service.jobs.values()))["media_type"], "video")
        self.assertEqual(self.service.state_path.stat().st_mode & 0o777, 0o600)
        self.ingest.assert_not_called()

    def test_unknown_format_and_unconsented_other_create_nothing(self) -> None:
        payload = self.preview(preferred=False)
        with self.assertRaises(DOWNLOADS.DownloadError):
            self.service.start(payload)
        with self.assertRaises(DOWNLOADS.DownloadError):
            self.service.start(
                {**payload, "format_id": "bestvideo+shell", "allow_other": True}
            )
        self.assertEqual(self.service.jobs, {})

    def test_explicit_large_and_unknown_formats_have_server_computed_budgets(
        self,
    ) -> None:
        payload = self.preview(30 * GIB, preferred=False)
        self.service.start({**payload, "allow_other": True})
        job = next(iter(self.service.jobs.values()))
        self.assertGreater(job["limit_bytes"], 30 * GIB)
        self.assertEqual(job["budget_bytes"], 2 * job["limit_bytes"] + 64 * 1024**2)
        self.service.jobs.clear()
        payload = self.preview(None, preferred=False)
        self.service.start({**payload, "allow_other": True})
        self.assertEqual(
            next(iter(self.service.jobs.values()))["limit_bytes"], 10 * GIB
        )

    def test_low_space_and_unknown_series_rejected_without_job(self) -> None:
        payload = self.preview()
        with (
            patch.object(
                DOWNLOADS.shutil, "disk_usage", return_value=SimpleNamespace(free=GIB)
            ),
            self.assertRaises(DOWNLOADS.DownloadError),
        ):
            self.service.start(payload)
        with self.assertRaises(DOWNLOADS.DownloadError):
            self.service.start({**payload, "media_type": "series"})
        self.assertEqual(self.service.jobs, {})

    def test_cancel_preserves_completed_file_and_no_library_or_playback_call(
        self,
    ) -> None:
        first = self.service.start(self.preview())
        ident = first["job"]["id"]
        directory = Path(self.service.jobs[ident]["directory"])
        video = directory / "video.mp4"
        video.write_bytes(b"owned-download")
        result = self.service.cancel({"job_id": ident})
        self.assertEqual(result["job"]["state"], "cancelled")
        self.assertTrue(video.exists())
        self.ingest.assert_not_called()

    def test_restart_marks_interrupted_and_does_not_start_threads(self) -> None:
        self.service.start(self.preview())
        restored = DOWNLOADS.MediaDownloads(
            self.service.state_dir, self.service.download_dir, self.ingest
        )
        self.assertEqual(next(iter(restored.jobs.values()))["state"], "error")
        self.assertEqual(
            next(iter(restored.jobs.values()))["error"], "download_interrupted"
        )
        self.assertIsNone(restored.thread)
        self.ingest.assert_not_called()

    def complete(self, job: dict) -> Path:
        directory = Path(job["directory"])
        video = directory / "video.mp4"
        video.write_bytes(b"completed-video")
        WORKER.write_metadata(video, job["source"], job["format"])
        if lease := self.service.leases.pop(job["id"], None):
            os.close(lease)
        self.service._complete(job, {"path": str(video), "metadata": job["source"]})
        return video

    def test_indexing_retries_do_not_download_and_eventually_report_error(self) -> None:
        self.service.start(self.preview())
        job = next(iter(self.service.jobs.values()))
        self.ingest.side_effect = RuntimeError("backend-private-error")
        video = self.complete(job)
        self.assertEqual(job["state"], "completed")
        self.assertEqual(job["library_status"], "pending")
        for _ in range(4):
            self.service._index(job)
        self.assertEqual(job["library_status"], "error")
        self.assertEqual(job["library_error"], "video_library_failed")
        self.assertTrue(video.exists())
        self.assertEqual(self.ingest.call_count, 5)
        self.ingest.side_effect = None
        self.service.start(self.preview())
        self.assertEqual(job["library_status"], "indexed")
        self.assertEqual(len(self.service.jobs), 1)

    def test_completed_video_can_become_movie_without_a_second_payload(self) -> None:
        payload = self.preview()
        self.service.start(payload)
        job = next(iter(self.service.jobs.values()))
        video = self.complete(job)
        original = video.read_bytes()
        result = self.service.start({**payload, "media_type": "movies"})
        self.assertTrue(result["reclassified"])
        self.assertEqual(job["media_type"], "movies")
        self.assertEqual(job["source"]["media_type"], "movies")
        self.assertEqual(video.read_bytes(), original)
        self.assertIn("ha:web-feature", video.with_suffix(".nfo").read_text())
        self.assertEqual(self.ingest.call_count, 2)

    def test_small_known_size_uses_actual_estimate_and_remaining_reservation(
        self,
    ) -> None:
        self.service.start(self.preview(100 * 1024**2))
        job = next(iter(self.service.jobs.values()))
        self.assertLess(job["budget_bytes"], GIB)
        payload = Path(job["directory"]) / "video.mp4.part"
        payload.write_bytes(b"x" * 1024)
        self.assertEqual(
            self.service.reserved_for(self.base), job["budget_bytes"] - 1024
        )

    def test_native_wanted_bytes_and_shared_lock_prevent_double_admission(self) -> None:
        self.service.torrent_reservation = Mock(return_value=8 * GIB)
        with (
            patch.object(
                DOWNLOADS.shutil,
                "disk_usage",
                return_value=SimpleNamespace(free=10 * GIB),
            ),
            self.assertRaises(DOWNLOADS.DownloadError),
        ):
            self.service.start(self.preview(100 * 1024**2))
        self.assertEqual(self.service.jobs, {})
        lock = threading.RLock()
        self.service.capacity_lock = lock
        entered = threading.Event()
        self.service.torrent_reservation = lambda: entered.set() or 0
        with lock:
            worker = threading.Thread(target=lambda: self.service.start(self.preview()))
            worker.start()
            self.assertFalse(entered.wait(0.02))
        worker.join(timeout=2)
        self.assertFalse(worker.is_alive())
        self.assertTrue(entered.is_set())

    def test_same_job_lease_blocks_orphan_retry_and_partial_cleanup_is_scoped(
        self,
    ) -> None:
        self.service.start(self.preview())
        job = next(iter(self.service.jobs.values()))
        directory = Path(job["directory"])
        part = directory / "video.mp4.part"
        part.write_bytes(b"owned")
        unrelated = directory / "keep.torrent"
        unrelated.write_bytes(b"metainfo")
        with self.assertRaises(DOWNLOADS.DownloadError):
            self.service._cleanup_attempt(job)
        self.assertTrue(part.exists())
        os.close(self.service.leases.pop(job["id"]))
        job["state"] = "cancelled"
        self.service._cleanup_attempt(job)
        self.assertFalse(part.exists())
        self.assertTrue(unrelated.exists())

    def test_lost_completion_receipt_is_adopted_without_repeating_download(
        self,
    ) -> None:
        payload = self.preview()
        self.service.start(payload)
        job = next(iter(self.service.jobs.values()))
        video = Path(job["directory"]) / "video.mp4"
        video.write_bytes(b"verified-video")
        WORKER.write_metadata(video, job["source"], job["format"])
        os.close(self.service.leases.pop(job["id"]))
        job.update(state="error", error="download_interrupted")
        result = self.service.start(payload)
        self.assertTrue(result["duplicate"])
        self.assertEqual(job["state"], "completed")
        self.assertEqual(job["library_status"], "indexed")
        self.assertEqual(video.read_bytes(), b"verified-video")

    def test_wrong_disk_identity_and_corrupt_state_are_rejected(self) -> None:
        original_stat = Path.stat

        def disk_stat(path, *args: Any, **kwargs: Any) -> Any:
            if str(path).startswith("/dev/disk/by-uuid/"):
                return SimpleNamespace(st_mode=stat.S_IFBLK, st_rdev=123)
            if str(path) == "/mnt/wd500":
                return SimpleNamespace(st_dev=456)
            return original_stat(path, *args, **kwargs)

        with (
            patch.object(Path, "is_mount", return_value=True),
            patch.object(Path, "stat", disk_stat),
            self.assertRaisesRegex(DOWNLOADS.DownloadError, "media_disk_mismatch"),
        ):
            DOWNLOADS.MediaDownloads._directories(self.service)
        self.service.state_path.write_text(
            '{"version":1,"jobs":{"bad":{"state":"queued"}}}'
        )
        with self.assertRaisesRegex(DOWNLOADS.DownloadError, "video_state_unreadable"):
            DOWNLOADS.MediaDownloads(
                self.service.state_dir, self.service.download_dir, self.ingest
            )

    def test_active_duplicate_category_is_updated_only_while_queued(self) -> None:
        payload = self.preview()
        self.service.start(payload)
        job = next(iter(self.service.jobs.values()))
        result = self.service.start({**payload, "media_type": "movies"})
        self.assertTrue(result["duplicate"])
        self.assertEqual(job["media_type"], "movies")
        job["state"] = "downloading"
        with self.assertRaisesRegex(DOWNLOADS.DownloadError, "video_category_busy"):
            self.service.start({**payload, "media_type": "video"})

    def test_estimated_small_size_keeps_default_actual_cap(self) -> None:
        payload = self.preview(100 * 1024**2)
        self.service.previews["request"]["formats"]["opaque"]["estimated"] = True
        self.service.start(payload)
        self.assertEqual(
            next(iter(self.service.jobs.values()))["limit_bytes"], 10 * GIB
        )

    def test_empty_reservation_never_requires_a_created_download_directory(
        self,
    ) -> None:
        self.service.download_dir = self.base / "not-created"
        self.assertEqual(self.service.reserved_for(self.base), 0)
        self.assertFalse(self.service.download_dir.exists())

    def test_cancelled_verified_completion_is_recovered_on_explicit_start(self) -> None:
        payload = self.preview()
        self.service.start(payload)
        job = next(iter(self.service.jobs.values()))
        video = Path(job["directory"]) / "video.mp4"
        video.write_bytes(b"finished-before-cancel")
        WORKER.write_metadata(video, job["source"], job["format"])
        self.service.cancel({"job_id": job["id"]})
        result = self.service.start(payload)
        self.assertTrue(result["duplicate"])
        self.assertEqual(job["completed_path"], str(video))
        self.assertEqual(job["library_status"], "indexed")

    def test_due_index_retry_runs_inside_long_download_event_pump(self) -> None:
        self.service.start(self.preview())
        job = next(iter(self.service.jobs.values()))
        self.ingest.side_effect = RuntimeError("temporary")
        self.complete(job)
        job["library_next_retry"] = 0
        self.ingest.side_effect = None
        output = self.base / "active"
        output.mkdir()
        process = SimpleNamespace(stdout=io.BytesIO(), poll=lambda: 0, wait=Mock())
        selector = SimpleNamespace(
            register=Mock(), select=lambda _wait: [], close=Mock()
        )
        with (
            patch.object(DOWNLOADS.selectors, "DefaultSelector", return_value=selector),
            patch.object(self.service, "_terminate"),
            patch.object(self.service, "_launch") as launch,
        ):
            self.assertEqual(list(self.service._events(process, 1, output, 100)), [])
        launch.assert_not_called()
        self.assertEqual(job["library_status"], "indexed")

    def fake_proc(self, *, leader: bool = False) -> tuple:
        """Model mutable /proc identity separately from pinned kernel handles."""
        owner = {"start": "original", "device": 7, "inode": 8}
        process = SimpleNamespace(
            pid=1234, poll=Mock(return_value=1), wait=Mock(), ha_owner=owner
        )
        state = {"alive": True, "owned": True}
        member = Mock()
        member.name = "1234" if leader else "1235"
        member.stat.return_value = SimpleNamespace(st_uid=os.getuid())
        directory = Mock()
        member.__truediv__ = Mock(return_value=directory)
        descriptor = Mock()
        descriptor.stat.side_effect = lambda: SimpleNamespace(
            st_dev=7, st_ino=8 if state["owned"] else 9
        )
        directory.iterdir.side_effect = lambda: iter([descriptor])

        def fields(_member: Any) -> list[str]:
            return [
                "S",
                "1",
                "1234",
                "1234",
                *["0"] * 15,
                "original" if state["owned"] else "replacement",
            ]

        def listing(_path: Any) -> Any:
            return iter([member] if state["alive"] else [])

        return process, state, fields, listing

    def test_dead_leader_descendant_is_signalled_through_its_owned_pidfd(self) -> None:
        process, state, fields, listing = self.fake_proc()

        def send(handle: int, sent: int) -> None:
            self.assertEqual((handle, sent), (91, signal.SIGTERM))
            state["alive"] = False

        with (
            patch.object(Path, "iterdir", listing),
            patch.object(
                DOWNLOADS.MediaDownloads, "_process_fields", side_effect=fields
            ),
            patch.object(DOWNLOADS.os, "pidfd_open", return_value=91),
            patch.object(DOWNLOADS.os, "close") as close,
            patch.object(
                DOWNLOADS.signal, "pidfd_send_signal", side_effect=send
            ) as signal_fd,
            patch.object(DOWNLOADS.os, "killpg") as signal_group,
            patch.object(DOWNLOADS.time, "sleep"),
            patch.object(
                DOWNLOADS.MediaDownloads,
                "_attempt_released",
                side_effect=lambda _process: not state["alive"],
            ),
        ):
            self.service._terminate(process)
        signal_fd.assert_called_once_with(91, signal.SIGTERM)
        signal_group.assert_not_called()
        close.assert_called_once_with(91)

    def test_pid_reused_before_pinning_is_rejected_without_signal(self) -> None:
        process, state, fields, listing = self.fake_proc(leader=True)

        def pin(_pid: int, _flags: int) -> int:
            state["owned"] = False
            return 92

        with (
            patch.object(Path, "iterdir", listing),
            patch.object(
                DOWNLOADS.MediaDownloads, "_process_fields", side_effect=fields
            ),
            patch.object(DOWNLOADS.os, "pidfd_open", side_effect=pin),
            patch.object(DOWNLOADS.os, "close") as close,
            patch.object(DOWNLOADS.signal, "pidfd_send_signal") as signal_fd,
            patch.object(DOWNLOADS.os, "killpg") as signal_group,
            self.assertRaisesRegex(
                DOWNLOADS.DownloadError, "video_previous_worker_active"
            ),
        ):
            self.service._terminate(process)
        signal_fd.assert_not_called()
        signal_group.assert_not_called()
        close.assert_called_once_with(92)

    def test_pid_reused_after_ownership_check_never_receives_the_old_signal(
        self,
    ) -> None:
        process, state, fields, listing = self.fake_proc(leader=True)

        def send(handle: int, sent: int) -> None:
            self.assertEqual((handle, sent), (93, signal.SIGTERM))
            state["owned"] = False
            message = "original process exited"
            raise ProcessLookupError(message)

        with (
            patch.object(Path, "iterdir", listing),
            patch.object(
                DOWNLOADS.MediaDownloads, "_process_fields", side_effect=fields
            ),
            patch.object(DOWNLOADS.os, "pidfd_open", side_effect=[93, 94]),
            patch.object(DOWNLOADS.os, "close") as close,
            patch.object(
                DOWNLOADS.signal, "pidfd_send_signal", side_effect=send
            ) as signal_fd,
            patch.object(DOWNLOADS.os, "killpg") as signal_group,
            patch.object(DOWNLOADS.time, "sleep"),
            self.assertRaisesRegex(
                DOWNLOADS.DownloadError, "video_previous_worker_active"
            ),
        ):
            self.service._terminate(process)
        signal_fd.assert_called_once_with(93, signal.SIGTERM)
        signal_group.assert_not_called()
        self.assertEqual([call.args[0] for call in close.call_args_list], [93, 94])

    def test_preview_cleanup_waits_for_the_inherited_attempt_lease(self) -> None:
        directory = self.base / "preview-owned"
        directory.mkdir()
        (directory / "metadata.tmp").write_bytes(b"owned")
        lease = directory / "worker-preview.lease"
        descriptor = os.open(lease, os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertFalse(self.service._cleanup_preview(directory, None, "test"))
            self.assertTrue(directory.exists())
        finally:
            os.close(descriptor)
        self.assertTrue(self.service._cleanup_preview(directory, None, "test"))
        self.assertFalse(directory.exists())

    def test_empty_process_scan_waits_for_real_attempt_lease_and_new_child(
        self,
    ) -> None:
        lease = self.base / "worker-drain.lease"
        descriptor = os.open(lease, os.O_CREAT | os.O_RDWR, 0o600)
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        info = os.fstat(descriptor)
        process = SimpleNamespace(
            pid=1234,
            poll=Mock(return_value=1),
            wait=Mock(),
            ha_owner={"path": str(lease), "device": info.st_dev, "inode": info.st_ino},
        )
        state = {"scan": 0, "descriptor": descriptor}

        @contextlib.contextmanager
        def scan(_process: Any) -> Any:
            state["scan"] += 1
            yield [95] if state["scan"] == 2 else []

        def signal_child(handle: int, sent: int) -> None:
            self.assertEqual((handle, sent), (95, signal.SIGTERM))
            process.wait.assert_not_called()
            self.assertFalse(self.service._attempt_released(process))
            os.close(state["descriptor"])
            state["descriptor"] = None

        try:
            self.assertFalse(self.service._attempt_released(process))
            with (
                patch.object(
                    DOWNLOADS.MediaDownloads, "_owned_pidfds", side_effect=scan
                ),
                patch.object(
                    DOWNLOADS.signal, "pidfd_send_signal", side_effect=signal_child
                ) as send,
                patch.object(DOWNLOADS.time, "sleep"),
            ):
                self.service._terminate(process)
            send.assert_called_once_with(95, signal.SIGTERM)
            self.assertGreaterEqual(state["scan"], 3)
            process.wait.assert_called_once_with(timeout=3)
            self.assertTrue(self.service._attempt_released(process))
            process.ha_owner["inode"] += 1
            self.assertFalse(self.service._attempt_released(process))
        finally:
            if state["descriptor"] is not None:
                os.close(state["descriptor"])

    def test_completed_marker_replacement_is_atomic_when_writing_fails(self) -> None:
        marker = self.base / "video.info.json"
        marker.write_text('{"existing":true}')

        def fail_after_partial(_value: dict, handle: Any, **_kwargs: Any) -> None:
            handle.write('{"partial":')
            message = "disk-full"
            raise OSError(message)

        with (
            patch.object(METADATA.json, "dump", side_effect=fail_after_partial),
            self.assertRaises(OSError),
        ):
            METADATA.atomic_json(marker, {"new": True})
        self.assertEqual(json.loads(marker.read_text()), {"existing": True})
        self.assertEqual(list(self.base.glob("*.tmp")), [])


class VideoMetadataTests(unittest.TestCase):
    """Small web media has real source identity and separate watched history."""

    def test_formats_add_audio_size_and_unknown_size_is_not_preferred(self) -> None:
        info = {
            "duration": 60,
            "formats": [
                {
                    "format_id": "audio",
                    "url": "https://video.example/audio",
                    "protocol": "https",
                    "vcodec": "none",
                    "acodec": "aac",
                    "filesize": GIB,
                },
                {
                    "format_id": "video",
                    "url": "https://video.example/video",
                    "protocol": "https",
                    "vcodec": "h264",
                    "acodec": "none",
                    "height": 1080,
                    "ext": "mp4",
                    "filesize": 9 * GIB,
                },
            ],
        }
        result = WORKER.format_options(info, 10 * GIB)
        self.assertEqual(result[0]["filesize"], 10 * GIB)
        self.assertTrue(result[0]["preferred"])
        info["formats"][0].pop("filesize")
        self.assertFalse(WORKER.format_options(info, 10 * GIB)[0]["preferred"])

    def test_generic_same_id_on_different_origins_has_distinct_identity(self) -> None:
        info = {"id": "index", "extractor": "generic", "title": "Same"}
        first = WORKER.metadata(info, "https://first.example/index")
        second = WORKER.metadata(info, "https://second.example/index")
        self.assertNotEqual(first["identity"], second["identity"])
        self.assertEqual(first["url"], "https://first.example/")
        first = WORKER.metadata(info, "https://first.example/private-token/a/video.mp4")
        second = WORKER.metadata(
            info, "https://first.example/private-token/b/video.mp4"
        )
        self.assertNotEqual(first["identity"], second["identity"])
        self.assertEqual(first["url"], "https://first.example/")
        self.assertNotIn(
            "secret", WORKER.source_url("https://video.example/watch?token=secret")
        )

    def test_small_video_indexing_preserves_history_and_excludes_generic_from_alice(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory(
            prefix="ha-unified-catalog-test-"
        ) as temporary:
            base = Path(temporary)
            path = base / "download/video.mp4"
            path.parent.mkdir()
            path.write_bytes(b"x" * 1024)
            source = {
                "title": "Example",
                "url": "https://youtu.be/abcdefghijk",
                "extractor": "Youtube",
                "identity": "c" * 64,
                "media_type": "video",
            }
            WORKER.write_metadata(path, source, {"format_id": "format"})
            catalog = MEDIA.MediaCatalog(
                base / "state", base / "library", base / "torrents"
            )
            with patch.object(
                MEDIA._torrent_module.shutil,
                "disk_usage",
                return_value=SimpleNamespace(free=100 * GIB),
            ):
                catalog.add_local([path], "movies", download_source=source)
            key = "movie:web:" + "c" * 64
            item = catalog.state["items"][key]
            self.assertFalse(item["automatic_select"])
            catalog.progress(key, position=37, total=120, playcount=0)
            source["media_type"] = "movies"
            WORKER.write_metadata(path, source, {"format_id": "format"})
            catalog.add_local([path], "movies", download_source=source)
            self.assertTrue(catalog.state["items"][key]["automatic_select"])
            self.assertEqual(catalog.state["items"][key]["progress"]["position"], 37)
            path.unlink()
            catalog.ingest([])
            restored = MEDIA.MediaCatalog(
                base / "state", base / "library", base / "torrents"
            )
            self.assertEqual(restored.state["items"][key]["progress"]["position"], 37)
            self.assertTrue(path.with_suffix(".info.json").exists())
            self.assertIn("youtu.be/abcdefghijk", path.with_suffix(".nfo").read_text())

    def test_existing_small_unverified_file_stays_excluded(self) -> None:
        with tempfile.TemporaryDirectory(prefix="ha-unified-floor-test-") as temporary:
            base = Path(temporary)
            path = base / "short.mp4"
            path.write_bytes(b"x" * 1024)
            catalog = MEDIA.MediaCatalog(
                base / "state", base / "library", base / "torrents"
            )
            with self.assertRaises(MEDIA.MediaError):
                catalog.add_local([path], "movies")

    def test_torrent_preview_uses_original_info_bytes_and_rejects_invalid_bencoding(
        self,
    ) -> None:
        info = b"d4:name7:Example6:lengthi1ee"
        raw = b"d8:announce24:https://tracker.example/4:info" + info + b"e"
        # Declare the real tracker byte count; its original bytes are preserved.
        announce = b"https://tracker.example/"
        raw = (
            b"d8:announce"
            + str(len(announce)).encode()
            + b":"
            + announce
            + b"4:info"
            + info
            + b"e"
        )
        result = MEDIA._parsing.metainfo_preview(raw)
        self.assertEqual(
            result["infohash"], hashlib.sha1(info, usedforsecurity=False).hexdigest()
        )
        self.assertEqual(result["title"], "Example")
        self.assertTrue(MEDIA._parsing.metainfo_matches(raw, result["infohash"]))
        for invalid in [b"<html>login</html>", raw + b"trailing", b"d4:info3:fooe"]:
            with self.assertRaises((ValueError, IndexError)):
                MEDIA._parsing.metainfo_preview(invalid)


if __name__ == "__main__":
    unittest.main()
