# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (c) 2026 alex-mextner
"""Exercise real AirPlay /play, encoded URI media, and the private Kodi relay."""

from __future__ import annotations

import contextlib
import functools
import http.client
import http.server
import json
import os
import plistlib
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.parse
import urllib.request
import uuid
from fractions import Fraction
from pathlib import Path
from typing import TYPE_CHECKING

from test_mux_callbacks import checked, make_fixture
from test_relay_native import PlaybackServer

if TYPE_CHECKING:
    from collections.abc import Iterator

ROOT = Path(__file__).resolve().parents[2]


def free_port() -> int:
    """Reserve a loopback port long enough to choose an isolated fixture address."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def make_uri_fixture(
    folder: Path, duration: int = 3, *, negative_cts: bool = False
) -> Path:
    """Encode original H264 with real B-frames and an audible AAC tone."""
    source = folder / "source.mp4"
    checked(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-threads",
            "2",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x180:rate=30",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=997:sample_rate=44100",
            "-t",
            str(duration),
            "-c:v",
            "libx264",
            "-threads",
            "2",
            "-preset",
            "veryfast",
            "-x264-params",
            "keyint=30:min-keyint=30:bframes=2:scenecut=0",
            "-c:a",
            "aac",
            "-ac",
            "2",
            "-b:a",
            "128k",
            "-movflags",
            "+faststart+negative_cts_offsets" if negative_cts else "+faststart",
            str(source),
        ]
    )
    if negative_cts:
        return source
    checked(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(source),
            "-c",
            "copy",
            "-hls_time",
            "1",
            "-hls_playlist_type",
            "vod",
            "-hls_segment_filename",
            str(folder / "segment-%02d.ts"),
            str(folder / "video.m3u8"),
        ]
    )
    (folder / "master.m3u8").write_text(
        "#EXTM3U\n#EXT-X-STREAM-INF:BANDWIDTH=800000,"
        'CODECS="avc1.64000c,mp4a.40.2"\nvideo.m3u8\n'
    )
    return source


def mp4_boxes(data: bytes, start: int, end: int) -> Iterator[tuple[bytes, int, int]]:
    """Read complete boxes only from our bounded generated timing fixture."""
    position = start
    while position + 8 <= end:
        size = int.from_bytes(data[position : position + 4], "big")
        kind = data[position + 4 : position + 8]
        header = 8
        if size == 1:
            size = int.from_bytes(data[position + 8 : position + 16], "big")
            header = 16
        elif size == 0:
            size = end - position
        if size < header or position + size > end:
            message = "Generated timing fixture has an incomplete MP4 box"
            raise AssertionError(message)
        stop = position + size
        yield kind, position + header, stop
        position = stop


def ctts_offsets(data: bytes, body: int, stop: int) -> list[int]:
    """Read signed offsets from one version1 CTTS table."""
    if stop < body + 8 or data[body] != 1:
        return []
    entries = int.from_bytes(data[body + 4 : body + 8], "big")
    if 8 + entries * 8 != stop - body:
        message = "Generated CTTS table does not match its declared size"
        raise AssertionError(message)
    return [
        int.from_bytes(data[index + 4 : index + 8], "big", signed=True)
        for index in range(body + 8, stop, 8)
    ]


def signed_composition_offsets(source: Path) -> list[int]:
    """Read version1 CTTS entries from our bounded generated MP4 source."""
    data = source.read_bytes()
    if len(data) > 4 * 1024 * 1024:
        message = "Generated timing fixture exceeds its bound"
        raise AssertionError(message)
    offsets: list[int] = []
    containers = {b"moov", b"trak", b"mdia", b"minf", b"stbl"}
    pending = [(0, len(data))]
    while pending:
        start, end = pending.pop()
        for kind, body, stop in mp4_boxes(data, start, end):
            if kind in containers:
                pending.append((body, stop))
            elif kind == b"ctts":
                offsets.extend(ctts_offsets(data, body, stop))
    return offsets


def video_timing(source: Path, *, packets: bool = False) -> dict:
    """Read actual per-picture PTS or encoded packet clocks from a finite fixture."""
    return json.loads(
        checked(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_packets" if packets else "-show_frames",
                "-show_streams",
                "-show_entries",
                "stream=time_base:packet=pts,dts"
                if packets
                else "stream=time_base:frame=pts,pict_type",
                "-of",
                "json",
                str(source),
            ]
        )
    )


def video_hashes(source: Path) -> list[bytes]:
    """Decode complete source/output independently, retaining ordered frame hashes."""
    result = checked(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-threads",
            "2",
            "-i",
            str(source),
            "-map",
            "0:v:0",
            "-an",
            "-fps_mode",
            "passthrough",
            "-f",
            "framemd5",
            "pipe:1",
        ]
    )
    return [
        line.rsplit(b",", 1)[-1].strip()
        for line in result.splitlines()
        if line and not line.startswith(b"#")
    ]


class AssetHandler(http.server.BaseHTTPRequestHandler):
    """Serve controlled fixture bytes with Range support required by MP4 seek."""

    def __init__(self, *args: object, folder: Path, **kwargs: object) -> None:
        self.folder = folder
        super().__init__(*args, **kwargs)

    def log_message(self, *_args: object) -> None:
        """Suppress routine local fixture traffic."""

    def do_HEAD(self) -> None:
        """Expose the same bounded media metadata without a response body."""
        self.do_GET()

    def do_GET(self) -> None:
        """Read only an immediate child of the private fixture directory."""
        name = urllib.parse.urlsplit(self.path).path.removeprefix("/")
        if not name or Path(name).name != name:
            self.send_error(404)
            return
        path = self.folder / name
        if not path.is_file():
            self.send_error(404)
            return
        body = path.read_bytes()
        begin, end = 0, len(body) - 1
        partial = self.headers.get("Range", "").startswith("bytes=")
        if partial:
            limits = self.headers["Range"][6:].split("-", 1)
            begin = int(limits[0])
            end = min(int(limits[1]) if limits[1] else end, end)
        if not 0 <= begin <= end < len(body):
            self.send_error(416)
            return
        self.send_response(206 if partial else 200)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - begin + 1))
        if partial:
            self.send_header("Content-Range", f"bytes {begin}-{end}/{len(body)}")
        content_type = {
            ".m3u8": "application/vnd.apple.mpegurl",
            ".mp4": "video/mp4",
            ".ts": "video/mp2t",
        }.get(path.suffix, "application/octet-stream")
        self.send_header("Content-Type", content_type)
        self.end_headers()
        with contextlib.suppress(BrokenPipeError, ConnectionResetError):
            if self.command != "HEAD":
                self.wfile.write(body[begin : end + 1])


class Capture:
    """Retain one exact nonce URL and the bytes consumed from it."""

    def __init__(self) -> None:
        self.done = threading.Event()
        self.data = b""
        self.error: BaseException | None = None


class DelayedPlaybackServer(PlaybackServer):
    """Delay the first HTTP subscriber without opening an immediate reference."""

    expected_container = "flv"

    def __init__(self) -> None:
        super().__init__()
        self.release = threading.Event()
        self.captures: dict[str, Capture] = {}

    def collect(self, url: str) -> None:
        """Model projector warmup, then retain the complete stream through EOS."""
        capture = Capture()
        self.captures[url] = capture
        try:
            if not self.release.wait(10):
                message = "Fixture never released its delayed subscriber"
                raise TimeoutError(message)
            with urllib.request.urlopen(url, timeout=10) as response:  # noqa: S310 - validated loopback capability
                if response.headers.get_content_type() != "video/x-flv":
                    capture.error = ValueError(
                        "Native FLV session returned a different content type"
                    )
                    return
                capture.data = response.read(4 * 1024 * 1024)
        except (OSError, ValueError) as error:
            capture.error = error
        finally:
            capture.done.set()


class HlsHarness(unittest.TestCase):
    """Drive actual UxPlay HTTP handlers and observe actual relay HTTP."""

    UXPLAY_ARGS: tuple[str, ...] = ()

    def setUp(self) -> None:
        """Start isolated source/host servers and the relay's exact exec child."""
        temporary = tempfile.TemporaryDirectory(prefix="airplay-uri-native-")
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.host = DelayedPlaybackServer()
        self.assets = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0),
            functools.partial(AssetHandler, folder=self.folder),
        )
        for server in (self.host, self.assets):
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)
            threading.Thread(target=server.serve_forever, daemon=True).start()
        self.airplay_port = free_port()
        self.session = str(uuid.uuid4()).upper()
        binary = str(Path(os.environ["UXPLAY_BIN"]).resolve())
        arguments = [
            binary,
            "-n",
            "CI AirPlay URI",
            "-m",
            "02:00:00:00:29:02",
            "-p",
            "tcp",
            f"{free_port()},{self.airplay_port},{free_port()}",
            "-as",
            "0",
            "-vs",
            "0",
            *self.UXPLAY_ARGS,
        ]

        wrapper = self.folder / "receiver"
        wrapper.write_text(
            "#!" + sys.executable + "\nimport os,sys\n"
            "pipe=sys.argv[sys.argv.index('-kodi')+1]\n"
            "args=" + repr(arguments) + "\n"
            "os.execv(args[0],args+['-kodi',pipe])\n"
        )
        wrapper.chmod(0o700)
        runtime = self.folder / "runtime"
        runtime.mkdir(mode=0o700)
        config = self.folder / "private.json"
        config.write_text(
            json.dumps(
                {
                    "runtime_directory": str(runtime),
                    "receiver": str(wrapper),
                    "receiver_arguments": [],
                    "host_url": f"http://127.0.0.1:{self.host.server_port}/kodi/airplay",
                    "token": "native-relay-fixture",
                    "http_port": free_port(),
                    "name": "Native URI integration",
                }
            )
        )
        config.chmod(0o600)
        self.log_path = self.folder / "receiver.log"
        self.log = self.log_path.open("w+")
        self.addCleanup(self.log.close)
        self.process = subprocess.Popen(  # noqa: S603 - fixed interpreter and tracked entry
            [
                sys.executable,
                "-I",
                "-S",
                str(ROOT / "scripts/host/ha_airplay_receiver.py"),
                "--config",
                str(config),
            ],
            stdin=subprocess.DEVNULL,
            stdout=self.log,
            stderr=subprocess.STDOUT,
        )
        self.addCleanup(self.stop_receiver)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            try:
                with socket.create_connection(
                    ("127.0.0.1", self.airplay_port), timeout=0.2
                ):
                    return
            except OSError:
                time.sleep(0.05)
        self.fail("Actual UxPlay HTTP did not start:\n" + self.log_path.read_text())

    def stop_receiver(self) -> None:
        """Bound teardown even if a protocol regression blocks the child."""
        self.host.release.set()
        self.process.terminate()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=5)

    def request(self, method: str, path: str, body: bytes = b"") -> tuple[int, bytes]:
        """Use a modern AirPlay header and the real public HTTP endpoint."""
        connection = http.client.HTTPConnection(
            "127.0.0.1", self.airplay_port, timeout=4
        )
        try:
            connection.request(
                method,
                path,
                body,
                {
                    "X-Apple-Session-ID": self.session,
                    "User-Agent": "AirPlay/1005.13.1",
                    "Content-Type": "application/x-apple-binary-plist",
                },
            )
            response = connection.getresponse()
            # UxPlay leaves empty control responses unframed on keep-alive.
            # Only an announced body is readable; EOF would wait for a timeout.
            length = int(response.getheader("Content-Length", "0"))
            self.assertLessEqual(length, 1024 * 1024)
            return response.status, response.read(length)
        finally:
            connection.close()

    def play(self, name: str, position: float = 0.0) -> None:
        """Send the actual binary plist, deliberately omitting clientProcName."""
        location = f"http://127.0.0.1:{self.assets.server_port}/{name}"
        location += "?signed_fixture=private_source_marker"
        body = plistlib.dumps(
            {
                "uuid": str(uuid.uuid4()),
                "Content-Location": location,
                "Start-Position-Seconds": position,
            },
            fmt=plistlib.FMT_BINARY,
        )
        self.assertEqual(self.request("POST", "/play", body)[0], 200)

    def info(self) -> dict:
        """Read the renderer state through /playback-info."""
        status, body = self.request("GET", "/playback-info")
        self.assertEqual(status, 200)
        return plistlib.loads(body) if body else {"position": -1.0, "duration": 0.0}

    def capture(self, index: int = 0) -> tuple[str, Capture]:
        """Wait for the bounded actual host start and corresponding reader."""
        deadline = time.monotonic() + 9
        while time.monotonic() < deadline:
            starts = [a for a in self.host.actions if a["operation"] == "start"]
            if len(starts) > index:
                url = str(starts[index]["url"])
                self.assertRegex(
                    url, r"\Ahttp://127\.0\.0\.1:[0-9]+/airplay/[0-9a-f]{16}\.flv\Z"
                )
                if url in self.host.captures:
                    return url, self.host.captures[url]
            time.sleep(0.03)
        message = (
            "No joinable native video reached relay:\n" + self.log_path.read_text()
        )
        raise self.failureException(message)

    def assert_complete(self, capture: Capture, source: Path) -> None:
        """Require every decoded frame and a complete audible AAC timeline."""
        self.assertTrue(capture.done.wait(10), self.log_path.read_text())
        self.assertIsNone(capture.error, self.log_path.read_text())
        self.assertTrue(capture.data.startswith(b"FLV\x01"), "Missing FLV file header")
        output = self.folder / ("captured-" + uuid.uuid4().hex + ".flv")
        output.write_bytes(capture.data)
        self.assertEqual(video_hashes(output), video_hashes(source))
        streams = json.loads(
            checked(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-count_frames",
                    "-show_streams",
                    "-of",
                    "json",
                    str(output),
                ]
            )
        )["streams"]
        audio = next(stream for stream in streams if stream["codec_type"] == "audio")
        self.assertEqual(audio["codec_name"], "aac")
        self.assertGreaterEqual(int(audio["nb_read_frames"]), 128)
        self.assertNotIn("private_source_marker", self.log_path.read_text())


class HlsNativeTests(HlsHarness):
    """Verify encoded URI playback all the way to the real loopback consumer."""

    def test_short_direct_video_waits_for_delayed_subscriber_and_drains_eof(
        self,
    ) -> None:
        """A three-second clip must survive longer projector warmup intact."""
        source = make_uri_fixture(self.folder)
        self.play(source.name)
        _, capture = self.capture()
        initial = self.info()
        self.assertAlmostEqual(initial["position"], 0.0, delta=0.03)
        self.assertAlmostEqual(initial["duration"], 3.0, delta=0.15)
        self.assertEqual(initial["rate"], 0)
        time.sleep(3.5)
        self.assertFalse(capture.done.is_set())
        self.assertAlmostEqual(self.info()["position"], 0.0, delta=0.03)
        self.host.release.set()
        self.assert_complete(capture, source)

    def test_http_master_playlist_and_early_pause_keep_all_frames(self) -> None:
        """HTTP /master.m3u8 uses URI playback; early rate zero holds its clock."""
        source = make_uri_fixture(self.folder)
        self.play("master.m3u8")
        _, capture = self.capture()
        self.assertEqual(self.request("POST", "/rate?value=0")[0], 200)
        self.host.release.set()
        time.sleep(0.35)
        self.assertEqual(self.info()["rate"], 0)
        self.assertAlmostEqual(self.info()["position"], 0.0, delta=0.05)
        self.assertFalse(capture.done.is_set())
        self.assertEqual(self.request("POST", "/rate?value=1")[0], 200)
        self.assert_complete(capture, source)

    def test_audio_leading_uri_retains_bootstrap_before_the_video_rap(self) -> None:
        """A real audio-first source keeps its leading AAC and every video frame."""
        source = make_uri_fixture(self.folder)
        leading = self.folder / "audio-leading.mp4"
        checked(
            [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(source),
                "-itsoffset",
                "0.35",
                "-i",
                str(source),
                "-map",
                "1:v:0",
                "-map",
                "0:a:0",
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                str(leading),
            ]
        )
        self.play(leading.name)
        _, capture = self.capture()
        self.host.release.set()
        self.assert_complete(capture, leading)

    def test_framed_uri_preserves_reordered_picture_pts(self) -> None:
        """Preserve the original B pictures and presentation times through real URI playback."""
        record: dict[str, object] = {
            "schema": 1,
            "scenario": "framed_uri_negative_cts",
            "transport_container": "flv",
            "passed": False,
            "live_first_frame_evidence": False,
            "allowed_rounding_seconds": "1/1000",
        }

        def persist() -> None:
            path = Path(os.environ["UXPLAY_OUTPUT"]) / "hls-timestamps-proof.json"
            path.write_text(json.dumps(record, indent=2) + "\n")
            path.chmod(0o600)

        self.addCleanup(persist)
        # FFmpeg's documented negative_cts_offsets writes version1 CTTS, allowing
        # valid B-picture composition offsets below zero without changing pixels.
        # https://ffmpeg.org/ffmpeg-formats.html
        source = make_uri_fixture(self.folder, negative_cts=True)
        original = video_timing(source)
        source_packets = video_timing(source, packets=True)
        record.update(source_frames=original, source_packets=source_packets)
        # FFmpeg MOV demux rebases DTS by dts_shift for signed CTTS entries;
        # source container entries establish this case before that normalization.
        offsets = signed_composition_offsets(source)
        record["source_signed_ctts_offsets"] = offsets
        self.assertTrue(offsets, "The source needs a version1 CTTS table")
        self.assertLess(
            min(offsets), 0, "The source must contain a negative composition offset"
        )
        self.assertIn("B", [frame["pict_type"] for frame in original["frames"]])
        self.play(source.name)
        _, capture = self.capture()
        self.host.release.set()
        self.assertTrue(capture.done.wait(10), self.log_path.read_text())
        self.assertIsNone(capture.error, self.log_path.read_text())
        self.assertTrue(capture.data.startswith(b"FLV\x01"))
        output = self.folder / "reordered.flv"
        output.write_bytes(capture.data)
        expected_hashes, actual_hashes = video_hashes(source), video_hashes(output)
        record.update(
            source_frame_hashes=[value.decode() for value in expected_hashes],
            output_frame_hashes=[value.decode() for value in actual_hashes],
        )
        self.assertEqual(
            actual_hashes,
            expected_hashes,
            "FLV changed or reordered the source pictures",
        )
        actual = video_timing(output)
        record["output_frames"] = actual
        self.assertEqual(len(actual["frames"]), len(original["frames"]))
        for probe in (original, actual):
            self.assertTrue(
                all(type(frame.get("pts")) is int for frame in probe["frames"]),
                "Every real picture needs an actual PTS",
            )
        source_base = Fraction(original["streams"][0]["time_base"])
        output_base = Fraction(actual["streams"][0]["time_base"])
        expected = [frame["pts"] * source_base for frame in original["frames"]]
        observed = [frame["pts"] * output_base for frame in actual["frames"]]
        offset = observed[0] - expected[0]
        errors = [
            abs(after - before - offset)
            for before, after in zip(expected, observed, strict=True)
        ]
        record.update(
            common_timestamp_offset_seconds=str(offset),
            max_picture_pts_error_seconds=str(max(errors)),
        )
        self.assertLessEqual(
            max(errors),
            Fraction(1, 1000),
            "Presentation times changed beyond FLV's 1 ms timestamp precision",
        )
        record["passed"] = True

    def test_rate_seek_and_stop_route_to_current_uri_nonce(self) -> None:
        """Controls freeze the source and a seek creates a fresh decodable URL."""
        source = make_uri_fixture(self.folder, duration=6)
        self.play(source.name)
        old_url, _ = self.capture()
        self.host.release.set()
        time.sleep(0.6)
        self.assertEqual(self.request("POST", "/rate?value=0")[0], 200)
        time.sleep(0.1)
        paused = self.info()
        time.sleep(0.3)
        self.assertEqual(paused["rate"], 0)
        self.assertAlmostEqual(self.info()["position"], paused["position"], delta=0.03)
        self.assertEqual(self.request("POST", "/rate?value=1")[0], 200)
        time.sleep(0.3)
        self.assertGreater(self.info()["position"], paused["position"] + 0.15)
        self.host.release.clear()
        self.assertEqual(self.request("POST", "/scrub?position=3")[0], 200)
        new_url, capture = self.capture(1)
        self.assertNotEqual(old_url, new_url)
        self.assertAlmostEqual(self.info()["position"], 3.0, delta=0.05)
        self.host.release.set()
        deadline = time.monotonic() + 2
        seek_info = self.info()
        while seek_info["position"] <= 3.1 and time.monotonic() < deadline:
            time.sleep(0.03)
            seek_info = self.info()
        self.assertEqual(seek_info.get("rate"), 1, self.log_path.read_text())
        self.assertGreater(seek_info["position"], 3.1, self.log_path.read_text())
        self.assertLess(seek_info["position"], 6.0, self.log_path.read_text())
        self.assertTrue(capture.done.wait(8), self.log_path.read_text())
        self.assertIsNone(capture.error)
        output = self.folder / "seek.flv"
        output.write_bytes(capture.data)
        self.assertEqual(
            video_hashes(output), video_hashes(source)[90:], self.log_path.read_text()
        )
        self.host.release.clear()
        self.play(source.name)
        stopped_url, _ = self.capture(2)
        self.assertEqual(self.request("POST", "/stop")[0], 200)
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            if any(
                a["operation"] == "stop" and a["session_id"] in stopped_url
                for a in self.host.actions
            ):
                break
            time.sleep(0.03)
        else:
            self.fail("Explicit /stop did not retire its native session")

    def test_late_mirror_callbacks_cannot_end_the_new_uri(self) -> None:
        """A real mirror hands over before late codec/pause/teardown callbacks."""
        source = make_uri_fixture(self.folder)
        mirror_folder = self.folder / "mirror"
        mirror_folder.mkdir()
        mirror = make_fixture(mirror_folder)
        socket_path = self.folder / "handover.sock"
        uri = f"http://127.0.0.1:{self.assets.server_port}/{source.name}"
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as listener:
            listener.bind(str(socket_path))
            socket_path.chmod(0o600)
            listener.listen(1)
            listener.settimeout(5)
            with (self.folder / "handover.log").open("w+") as log:
                process = subprocess.Popen(  # noqa: S603 - exact CI-built callback driver
                    [
                        os.environ["UXPLAY_FIXTURE_BIN"],
                        str(socket_path),
                        str(mirror),
                        "flv_hls_handover",
                        uri,
                    ],
                    stdout=log,
                    stderr=subprocess.STDOUT,
                )
                try:
                    connection, _ = listener.accept()
                    with connection:
                        connection.settimeout(15)
                        events, chunks = self.collect_handover(connection)
                    self.assertEqual(process.wait(timeout=5), 0)
                finally:
                    if process.poll() is None:
                        process.kill()
                    process.wait(timeout=5)
        starts = [event for event in events if event["event"] == "start"]
        self.assertEqual(
            len(starts),
            2,
            repr(events) + "\n" + (self.folder / "handover.log").read_text(),
        )
        session = starts[1]["session"]
        self.assertTrue(starts[1]["await_subscriber"])
        self.assertFalse(starts[0]["await_subscriber"])
        self.assertEqual(
            [e["event"] for e in events if e.get("session") == session],
            ["start", "eof", "end"],
        )
        terminal = [e for e in events if e.get("session") == session]
        self.assertGreaterEqual(terminal[-1]["_at"] - terminal[-2]["_at"], 0.15)
        output = self.folder / "handover.flv"
        output.write_bytes(b"".join(chunks[session]))
        self.assertEqual(video_hashes(output), video_hashes(source))

    def collect_handover(
        self, connection: socket.socket
    ) -> tuple[list[dict], dict[str, list[bytes]]]:
        """Retain exact framed datagrams and acknowledge actual URI delivery."""
        events: list[dict] = []
        chunks: dict[str, list[bytes]] = {}
        awaiting: set[str] = set()
        while packet := connection.recv(65536):
            if packet[:1] == b"J":
                event = json.loads(packet[1:])
                event["_at"] = time.monotonic()
                events.append(event)
                if event["event"] == "start":
                    self.assertEqual(event.get("container"), "flv")
                    chunks[event["session"]] = []
                    if event.get("await_subscriber"):
                        awaiting.add(event["session"])
            else:
                self.assertEqual(packet[:1], b"F")
                self.assertGreater(len(packet), 9)
                self.assertLessEqual(len(packet), 60169)
                session = packet[1:9].hex()
                chunks[session].append(packet[9:])
                if session in awaiting:
                    acknowledgement = {
                        "protocol": 1,
                        "event": "subscribed",
                        "session": session,
                    }
                    connection.sendall(
                        b"J"
                        + json.dumps(acknowledgement, separators=(",", ":")).encode()
                    )
                    awaiting.remove(session)
        return events, chunks


if __name__ == "__main__":
    unittest.main()
