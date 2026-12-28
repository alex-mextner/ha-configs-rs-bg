# Copyright (C) 2026 alex-mextner
"""Exercise upgrade cleanup, local credential boundaries and explicit user stopping."""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch
from urllib.request import BaseHandler

HOST = Path(__file__).resolve().parents[2] / "scripts/host"
sys.path.insert(0, str(HOST))
import ha_youtube_cast_backend as backend  # noqa: E402
import ha_youtube_cast_power as power  # noqa: E402
import ha_youtube_cast_service as service  # noqa: E402
import test_phone_cast as player_fixture  # noqa: E402
import test_phone_isolated_runtime as isolated_fixture  # noqa: E402
import test_phone_real_fireplace as real_fixture  # noqa: E402
import test_youtube_adapter as adapter_fixture  # noqa: E402


class LegacyCleanupBoundaryTests(unittest.TestCase):
    """An owned Stop remains available when optional phone admission is unavailable."""

    def setUp(self) -> None:
        self.fixture = real_fixture.RealFireplacePhoneTests("runTest")
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()

    def test_explicit_launch_migrates_a_real_legacy_repeat_lease_without_a_journal(
        self,
    ) -> None:
        fixture = self.fixture
        config = fixture.root / "youtube-cast-host.json"
        real_fixture.write_private_json(config, {"version": 1, "enabled": False})
        old = fixture.fireplace()
        old._owner._repeat_mode = "one"
        self.assertEqual(fixture.start_fireplace("legacy")["state"], "playing")
        self.assertEqual(fixture.kodi.repeat, "one")
        self.assertFalse((fixture.root / "media-intent.json").exists())
        old.close()
        fixture.current_controller = None
        fixture.binding.coordinator = fixture.binding.instance = None
        real_fixture.write_private_json(config, {"version": 1, "enabled": True})
        result = fixture.start_fireplace("explicit-upgrade")
        self.assertEqual(result["state"], "playing")
        self.assertEqual(fixture.kodi.repeat, "off")
        self.assertEqual(
            sum(name == "Player.Open" for name, _ in fixture.kodi.calls), 2
        )

    def test_exact_fireplace_stop_does_not_need_a_missing_ha_credential(self) -> None:
        fixture = self.fixture
        fixture.start_fireplace("owned")
        controller = fixture.fireplace()
        fixture.binding.coordinator = fixture.binding.instance = None
        (fixture.root / "ha-token").unlink()
        fixture.kodi.calls.clear()
        controller.stop()
        self.assertIsNone(fixture.kodi.file)
        self.assertTrue(any(name == "Player.Stop" for name, _ in fixture.kodi.calls))

    def test_missing_credential_never_allows_cleanup_of_a_foreign_file(self) -> None:
        fixture = self.fixture
        fixture.start_fireplace("owned")
        fixture.binding.coordinator = fixture.binding.instance = None
        (fixture.root / "ha-token").unlink()
        fixture.kodi.file = "foreign-video.mp4"
        fixture.kodi.calls.clear()
        with self.assertRaises(fixture.host["RpcNotDispatchedError"]):
            fixture.binding.fireplace_rpc(
                "Player.Stop", {"playerid": 1}, time.monotonic() + 5
            )
        self.assertEqual(fixture.kodi.file, "foreign-video.mp4")
        self.assertFalse(any(name == "Player.Stop" for name, _ in fixture.kodi.calls))

    def test_corrupt_optional_journal_keeps_exact_stop_and_preserves_bad_bytes(
        self,
    ) -> None:
        fixture = self.fixture
        fixture.start_fireplace("owned")
        journal = fixture.root / "media-intent.json"
        journal.write_bytes(b"broken-optional-journal")
        fixture.binding.coordinator = fixture.binding.instance = None
        fixture.fireplace().stop()
        self.assertIsNone(fixture.kodi.file)
        self.assertEqual(journal.read_bytes(), b"broken-optional-journal")
        self.assertFalse(fixture.binding.capabilities()["ready"])

    def test_missing_auth_is_a_predispatch_error_for_new_opens(self) -> None:
        fixture = self.fixture
        fixture.binding.coordinator = fixture.binding.instance = None
        (fixture.root / "ha-token").unlink()
        fixture.kodi.calls.clear()
        with self.assertRaises(fixture.host["RpcNotDispatchedError"]):
            fixture.binding.fireplace_rpc(
                "Player.Open", {"item": {"file": "fixture.mp4"}}, time.monotonic() + 5
            )
        self.assertFalse(any(name == "Player.Open" for name, _ in fixture.kodi.calls))

    def test_bad_phone_config_is_a_predispatch_error_for_new_opens(self) -> None:
        fixture = self.fixture
        (fixture.root / "youtube-cast-host.json").chmod(0o644)
        with self.assertRaises(fixture.host["RpcNotDispatchedError"]):
            fixture.binding.fireplace_rpc(
                "Player.Open", {"item": {"file": "fixture.mp4"}}, time.monotonic() + 5
            )
        self.assertFalse(any(name == "Player.Open" for name, _ in fixture.kodi.calls))


class ExplicitStopBoundaryTests(unittest.TestCase):
    """A failed control response must never turn a user Stop into queue advancement."""

    def test_control_failure_still_fences_the_request_and_stops_its_queue(self) -> None:
        fixture = player_fixture.PhoneCastTests("runTest")
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        request = fixture.activate()
        fixture.backend.control.side_effect = OSError("synthetic transport timeout")
        fixture.backend.cancel.reset_mock()
        with self.assertRaises(OSError):
            fixture.player.stop()
        fixture.backend.cancel.assert_called_once_with(request)
        self.assertTrue(fixture.player.stop_requested)
        self.assertTrue(fixture.player.cancellation_requested)
        fixture.receiver.reset_mock()
        fixture.backend.observe.return_value = player_fixture.cast.BackendStatus(
            "ended"
        )
        fixture.player.poll(fixture.receiver)
        fixture.receiver.on_ended.assert_not_called()
        fixture.receiver.on_stopped.assert_called_once_with()


class LogRecoveryBoundaryTests(unittest.TestCase):
    """Recover only our private log namespace and bound logs on failed startup."""

    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory(prefix="phone-review-logs-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.directory = self.root / ("ha-youtube-cast-" + str(os.getuid()))
        self.directory.mkdir(mode=0o700)
        real_path = Path
        self.paths = patch.object(
            service,
            "Path",
            side_effect=lambda value: (
                self.root if value == "/tmp" else real_path(value)  # noqa: S108 - replace the production temp root with an isolated fixture
            ),
        )
        self.paths.start()
        self.addCleanup(self.paths.stop)

    def test_missing_marker_recovers_only_an_owned_private_log_directory(self) -> None:
        previous = self.directory / "run-20260101T000000Z-existing.log"
        previous.write_text("old private log")
        previous.chmod(0o600)
        log = service.RunLog()
        self.addCleanup(log.close, 0)
        self.assertEqual(previous.read_text(), "old private log")
        self.assertEqual(
            json.loads((self.directory / "owner.json").read_text()),
            {"owner": "ha-youtube-cast", "version": 1},
        )

    def test_missing_marker_never_claims_an_unknown_directory(self) -> None:
        unknown = self.directory / "foreign-file"
        unknown.write_text("preserve")
        with self.assertRaises((OSError, ValueError)):
            service.RunLog()
        self.assertFalse((self.directory / "owner.json").exists())
        self.assertEqual(unknown.read_text(), "preserve")

    def test_pruning_preserves_an_older_log_locked_by_a_live_process(self) -> None:
        active = service.RunLog()
        self.addCleanup(active.close, 0)
        os.utime(active.path, (1, 1))
        for index in range(service.RETAIN_LOG_FILES + 5):
            path = self.directory / f"run-20260101T000000Z-inactive-{index}.log"
            path.write_text("old")
            path.chmod(0o600)
        following = service.RunLog()
        self.addCleanup(following.close, 0)
        self.assertTrue(active.path.is_file())
        self.assertLessEqual(
            len(list(self.directory.glob("run-*.log"))), service.RETAIN_LOG_FILES + 1
        )

    def test_invalid_config_start_still_prunes_old_owned_logs(self) -> None:
        service.write_private_json(
            self.directory / "owner.json", {"owner": "ha-youtube-cast", "version": 1}
        )
        for index in range(service.RETAIN_LOG_FILES + 5):
            path = self.directory / f"run-20260101T000000Z-old-{index}.log"
            path.write_text("old")
            path.chmod(0o600)
        with (
            patch.object(
                sys, "argv", ["receiver", "--config", str(self.root / "missing")]
            ),
            redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(service.main(), 1)
        self.assertLessEqual(
            len(list(self.directory.glob("run-*.log"))), service.RETAIN_LOG_FILES + 1
        )


class CapturedLocalRequestError(Exception):
    """Stop before any real socket is opened."""


class CaptureHttp(BaseHandler):
    """Inspect the actual post-proxy request before the HTTP transport."""

    handler_order = 400

    def __init__(self) -> None:
        self.hosts = []

    def http_open(self, request) -> None:
        self.hosts.append(request.host)
        raise CapturedLocalRequestError


class LocalAuthBoundaryTests(unittest.TestCase):
    """Ambient proxy settings must never receive the existing household credential."""

    def test_bridge_and_ha_token_requests_ignore_ambient_http_proxy(self) -> None:
        with tempfile.TemporaryDirectory(prefix="phone-review-token-") as directory:
            home = Path(directory)
            token = home / ".config/ha-host-actions/token"
            token.parent.mkdir(parents=True)
            token.write_text("synthetic-private-token")
            token.chmod(0o600)
            with (
                patch.object(Path, "home", return_value=home),
                patch.dict(
                    os.environ,
                    {"http_proxy": "http://untrusted.invalid:8128", "no_proxy": ""},
                    clear=True,
                ),
            ):
                clients = [
                    (backend.BridgeBackend({}), "172.20.0.1:8787"),
                    (
                        power.PowerGate(
                            "synthetic-ha-token", connect=lambda _limit: None
                        ),
                        "127.0.0.1:8123",
                    ),
                ]
                for client, expected_host in clients:
                    with self.subTest(expected_host=expected_host):
                        capture = CaptureHttp()
                        client.opener.add_handler(capture)
                        with self.assertRaises(CapturedLocalRequestError):
                            if isinstance(client, backend.BridgeBackend):
                                client._call("/kodi/cast/capabilities")
                            else:
                                client._post("/api/template", {}, time.monotonic() + 5)
                        self.assertEqual(capture.hosts, [expected_host])

    def test_program_addon_direct_launch_opens_the_connection_action(self) -> None:
        adapter = adapter_fixture.load_adapter()
        self.assertEqual(adapter.parse_route(""), ("connect", None))
        self.assertEqual(adapter.parse_route("?action=connect"), ("connect", None))

    def test_committed_installation_receipt_matches_every_repo_owned_addon(
        self,
    ) -> None:
        receipt = json.loads((HOST / "ha_youtube_cast_installation.json").read_text())
        count = 0
        prefix = ".kodi/addons/plugin.video.hayoutube/"
        for path, expected in receipt["files"].items():
            if path.startswith(prefix):
                source = (
                    HOST / "kodi/plugin.video.hayoutube" / path.removeprefix(prefix)
                )
                self.assertEqual(
                    hashlib.sha256(source.read_bytes()).hexdigest(), expected
                )
                count += 1
        self.assertEqual(count, 5)


class DirectSiblingTrustTests(unittest.TestCase):
    """Spec-loaded fireplace siblings must be rejected before their code executes."""

    def test_isolated_entry_rejects_redirected_or_writable_direct_siblings(
        self,
    ) -> None:
        for name in (
            "ha_kodi_fireplace_policy.py",
            "ha_kodi_fireplace_events.py",
            "ha_kodi_fireplace_readiness.py",
            "ha_host_ambient_media.py",
        ):
            for redirect in (False, True):
                with self.subTest(name=name, redirect=redirect):
                    self._check(name, redirect)

    def _check(self, name: str, redirect: bool) -> None:  # noqa: FBT001 - two explicit adversarial fixtures
        with tempfile.TemporaryDirectory(prefix="phone-direct-import-") as directory:
            root = Path(directory)
            bundle = root / "bundle"
            bundle.mkdir()
            for source in HOST.iterdir():
                if source.is_file() and source.suffix in {".py", ".json"}:
                    shutil.copy2(source, bundle / source.name)
            marker = root / "unsafe-code-executed"
            target = bundle / name
            payload = (
                target.read_text()
                + "\nfrom pathlib import Path\nPath("
                + repr(str(marker))
                + ").write_text('executed')\n"
            )
            target.write_text(payload)
            if redirect:
                outside = root / name
                target.rename(outside)
                target.symlink_to(outside)
            else:
                target.chmod(0o666)
            result = subprocess.run(  # noqa: S603 - fixed isolated entry and private fixture
                [
                    sys.executable,
                    "-I",
                    "-S",
                    "-c",
                    isolated_fixture.PROBE,
                    str(bundle / "ha-host-actions.py"),
                    str(root),
                ],
                cwd=root,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("untrusted_bundle_source", result.stderr)
            self.assertFalse(marker.exists())
