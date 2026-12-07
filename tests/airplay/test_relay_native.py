# Copyright (C) 2026 alex-mextner
"""Exercise native callback codecs through the isolated relay and its real HTTP output."""

from __future__ import annotations

import contextlib
import http.server
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
import urllib.request
from pathlib import Path

from test_mux_callbacks import checked, make_fixture

ROOT = Path(__file__).resolve().parents[2]


class PlaybackServer(http.server.ThreadingHTTPServer):
    """Capture the exact local media URL that the relay asks Kodi to open."""

    daemon_threads = True
    expected_container = "mpegts"

    def __init__(self) -> None:
        """Initialize an isolated authenticated host-action boundary."""
        super().__init__(("127.0.0.1", 0), PlaybackHandler)
        self.actions: list[dict[str, object]] = []
        self.transport = b""
        self.reference_transport = b""
        self.delay = 0.0
        self.reference_finished = threading.Event()
        self.finished = threading.Event()
        self.failure: BaseException | None = None

    def collect_reference(self, url: str) -> None:
        """Retain an immediate subscription to the same exact native mux."""
        try:
            with urllib.request.urlopen(url, timeout=5) as response:  # noqa: S310 - same validated loopback capability
                self.reference_transport = response.read(2 * 1024 * 1024)
        except (OSError, ValueError) as error:
            self.failure = error
        finally:
            self.reference_finished.set()

    def collect(self, url: str) -> None:
        """Read the real relay HTTP stream without accessing its internal buffers."""
        try:
            if self.delay:
                threading.Thread(
                    target=self.collect_reference, args=(url,), daemon=True
                ).start()
                time.sleep(self.delay)
            with urllib.request.urlopen(url, timeout=5) as response:  # noqa: S310 - exact loopback URL validated by handler
                self.transport = response.read(2 * 1024 * 1024)
        except (OSError, ValueError) as error:
            self.failure = error
        finally:
            self.finished.set()


class PlaybackHandler(http.server.BaseHTTPRequestHandler):
    """Return prompt ownership acknowledgements while reading media independently."""

    server: PlaybackServer

    def log_message(self, *_args: object) -> None:
        """Keep test HTTP traffic out of successful build logs."""

    def do_POST(self) -> None:
        """Honor the actual authenticated AirPlay host-action contract."""
        if self.path != "/kodi/airplay":
            self.send_error(404)
            return
        if self.headers.get("X-HA-Host-Token") != "native-relay-fixture":
            self.send_error(403)
            return
        action = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.actions.append(action)
        if action["operation"] == "start":
            url = action["url"]
            parsed = urllib.parse.urlsplit(url)
            extension = {"mpegts": "ts", "flv": "flv"}[self.server.expected_container]
            session = action["session_id"]
            if (
                not isinstance(session, str)
                or re.fullmatch(r"[0-9a-f]{16}", session) is None
                or parsed.scheme != "http"
                or parsed.hostname != "127.0.0.1"
                or parsed.port is None
                or parsed.username
                or parsed.password
                or parsed.query
                or parsed.fragment
                or parsed.path != f"/airplay/{session}.{extension}"
            ):
                self.send_error(400)
                return
            threading.Thread(
                target=self.server.collect, args=(url,), daemon=True
            ).start()
        body = json.dumps(
            {
                "ok": True,
                "status": "cancelled" if action["operation"] == "stop" else "playing",
                "session_id": action["session_id"],
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        with contextlib.suppress(BrokenPipeError):
            self.wfile.write(body)


class NativeRelayTests(unittest.TestCase):
    """Check the complete media transport using the independently built C++ callbacks."""

    def exercise(self, mode: str) -> bytes:
        """Exec the actual driver as the exact child authenticated by the relay."""
        with tempfile.TemporaryDirectory(prefix="airplay-native-relay-") as name:
            folder = Path(name)
            fixture = make_fixture(folder, mode)
            binary = str(Path(os.environ["UXPLAY_FIXTURE_BIN"]).resolve())
            wrapper = folder / "receiver-fixture"
            wrapper.write_text(
                "#!" + sys.executable + "\n"
                "import os,sys\n"
                "pipe=sys.argv[sys.argv.index('-kodi')+1]\n"
                "binary=" + repr(binary) + "\n"
                "os.execv(binary,[binary,pipe,"
                + repr(str(fixture))
                + ","
                + repr(mode)
                + "])\n"
            )
            wrapper.chmod(0o700)
            runtime = folder / "runtime"
            runtime.mkdir(mode=0o700)
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
                port = probe.getsockname()[1]
            host = PlaybackServer()
            if mode == "delayed_join":
                host.delay = 1.0
            threading.Thread(target=host.serve_forever, daemon=True).start()
            try:
                return self._relay(folder, wrapper, host, port, mode)
            finally:
                host.shutdown()
                host.server_close()

    def _relay(
        self,
        folder: Path,
        wrapper: Path,
        host: PlaybackServer,
        port: int,
        mode: str,
    ) -> bytes:
        config = folder / "private.json"
        config.write_text(
            json.dumps(
                {
                    "runtime_directory": str(folder / "runtime"),
                    "receiver": str(wrapper),
                    "receiver_arguments": [],
                    "host_url": f"http://127.0.0.1:{host.server_port}/kodi/airplay",
                    "token": "native-relay-fixture",
                    "http_port": port,
                    "name": "Native callback integration",
                }
            )
        )
        config.chmod(0o600)
        with (folder / "receiver.log").open("w+") as log:
            process = subprocess.Popen(  # noqa: S603 - fixed interpreter and tracked entry
                [
                    sys.executable,
                    "-I",
                    "-S",
                    str(ROOT / "scripts/host/ha_airplay_receiver.py"),
                    "--config",
                    str(config),
                ],
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            try:
                if mode == "audio":
                    time.sleep(1.5)
                    self.assertIsNone(process.poll())
                    self.assertEqual(host.actions, [])
                    return b""
                ready = host.finished.wait(8)
                log.seek(0)
                self.assertTrue(ready, log.read(8000))
                self.assertIsNone(host.failure)
                self.assertEqual(
                    len([a for a in host.actions if a["operation"] == "start"]), 1
                )
                if host.delay:
                    self.assertTrue(host.reference_finished.wait(5))
                    self.reference_transport = host.reference_transport
                return host.transport
            finally:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)

    def test_real_callbacks_reach_kodi_http_as_synchronized_audio_video(self) -> None:
        """Catch protocol, peer credentials, early close and mux/HTTP integration defects."""
        self._verify_audio_video(self.exercise("mirror"))

    def test_real_aac_eld_callbacks_reach_http_with_audio(self) -> None:
        """Exercise the iPhone audio format through both actual production layers."""
        self._verify_audio_video(self.exercise("eld"))

    def probe_transport(self, transport: bytes) -> dict[str, dict]:
        """Use actual decoders to verify each independent HTTP subscription."""
        with tempfile.TemporaryDirectory(prefix="airplay-join-") as name:
            source = Path(name) / "subscription.ts"
            source.write_bytes(transport)
            probe = json.loads(
                checked(
                    [
                        "ffprobe",
                        "-v",
                        "error",
                        "-count_frames",
                        "-show_streams",
                        "-of",
                        "json",
                        str(source),
                    ]
                )
            )
            return {stream["codec_type"]: stream for stream in probe["streams"]}

    def test_late_http_subscriber_joins_a_recent_decodable_gop(self) -> None:
        """A late Kodi open must not replay the stream's old beginning or join mid-GOP."""
        delayed = self.probe_transport(self.exercise("delayed_join"))
        initial = self.probe_transport(self.reference_transport)
        self.assertGreaterEqual(
            float(delayed["video"]["start_time"])
            - float(initial["video"]["start_time"]),
            0.9,
        )
        self.assertGreaterEqual(int(delayed["video"]["nb_read_frames"]), 50)
        self.assertGreaterEqual(int(delayed["audio"]["nb_read_frames"]), 50)
        self.assertLess(
            abs(
                float(delayed["video"]["start_time"])
                - float(delayed["audio"]["start_time"])
            ),
            0.15,
        )

    def _verify_audio_video(self, transport: bytes) -> None:
        with tempfile.TemporaryDirectory(prefix="airplay-http-demux-") as name:
            source = Path(name) / "actual-http.ts"
            source.write_bytes(transport)
            probe = json.loads(
                checked(
                    [
                        "ffprobe",
                        "-v",
                        "error",
                        "-count_frames",
                        "-show_streams",
                        "-of",
                        "json",
                        str(source),
                    ]
                )
            )
            streams = {stream["codec_type"]: stream for stream in probe["streams"]}
            self.assertEqual(streams["video"]["codec_name"], "h264")
            self.assertEqual(streams["audio"]["codec_name"], "aac")
            self.assertGreaterEqual(int(streams["video"]["nb_read_frames"]), 50)
            self.assertGreaterEqual(int(streams["audio"]["nb_read_frames"]), 70)
            self.assertLess(
                abs(
                    float(streams["video"]["start_time"])
                    - float(streams["audio"]["start_time"])
                ),
                0.1,
            )

    def test_real_audio_only_callbacks_never_reach_the_host_action_endpoint(
        self,
    ) -> None:
        """Prove that the combined receiver keeps audio-only negotiation asleep."""
        self.assertEqual(self.exercise("audio"), b"")


if __name__ == "__main__":
    unittest.main()
