# Copyright (C) 2026 alex-mextner
"""Exercise actual mirror mux output against a temporarily busy private IPC peer."""

from __future__ import annotations

import contextlib
import json
import os
import socket
import struct
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

from test_mux_callbacks import ANCHOR, access_units, checked


def frame_hashes(source: Path) -> list[str]:
    """Decode every frame independently of the native GStreamer pipeline."""
    output = checked(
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
        line.rsplit(",", 1)[1].strip()
        for line in output.decode().splitlines()
        if line and not line.startswith("#")
    ]


class IpcBackpressureTests(unittest.TestCase):
    """A valid full-HD frame burst must survive a short delay in its private peer."""

    @classmethod
    def setUpClass(cls) -> None:
        """Create one original full-HD fixture only inside the native CI job."""
        temporary = tempfile.TemporaryDirectory(prefix="airplay-ipc-pressure-")
        cls.addClassCleanup(temporary.cleanup)
        cls.folder = Path(temporary.name)
        video = checked(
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
                "testsrc2=size=1920x1080:rate=30",
                "-t",
                "2",
                "-c:v",
                "libx264",
                "-threads",
                "2",
                "-preset",
                "ultrafast",
                "-crf",
                "18",
                "-x264-params",
                "aud=1:keyint=30:min-keyint=30:bframes=0:scenecut=0",
                "-f",
                "h264",
                "pipe:1",
            ]
        )
        units = access_units(video)
        if len(units) != 60 or max(map(len, units)) < 65536:
            message = "The original full-HD fixture needs 60 frames and a large IDR"
            raise AssertionError(message)
        cls.reference = cls.folder / "reference.h264"
        cls.reference.write_bytes(video)
        cls.expected_frames = frame_hashes(cls.reference)
        if len(cls.expected_frames) != 60:
            message = "The independent full-HD reference must decode all 60 frames"
            raise AssertionError(message)
        cls.fixture = cls.folder / "media.packets"
        with cls.fixture.open("wb") as output:
            for index, unit in enumerate(units):
                output.write(
                    struct.pack(
                        "!BQI", 1, ANCHOR + index * 1_000_000_000 // 30, len(unit)
                    )
                )
                output.write(unit)
        cls.binary = str(Path(os.environ["UXPLAY_FIXTURE_BIN"]).resolve())

    def record(
        self,
        packet: bytes,
        events: list[dict],
        chunks: list[bytes],
        *,
        framed_flv: bool = False,
    ) -> None:
        """Validate typed IPC framing before independent media decoding."""
        if packet[:1] == b"J":
            events.append(json.loads(packet[1:]))
            return
        self.assertEqual(packet[:1], b"F" if framed_flv else b"T")
        self.assertGreater(len(packet), 9)
        self.assertLessEqual(len(packet), 60169)
        if not framed_flv:
            self.assertGreaterEqual(len(packet), 197)
            self.assertEqual((len(packet) - 9) % 188, 0)
        starts = [event for event in events if event["event"] == "start"]
        self.assertTrue(starts, "Transport arrived before START")
        self.assertEqual(packet[1:9].hex(), starts[-1]["session"])
        if framed_flv:
            self.assertEqual(starts[-1].get("container"), "flv")
        else:
            self.assertTrue(
                all(packet[offset] == 0x47 for offset in range(9, len(packet), 188))
            )
        chunks.append(packet[9:])

    def capture(
        self, pause: float, *, framed_flv: bool = False
    ) -> tuple[list[dict], bytes, str, float]:
        """Delay only our isolated peer, leaving the native callback path intact."""
        with tempfile.TemporaryDirectory(prefix="run-", dir=self.folder) as name:
            folder = Path(name)
            path = folder / "receiver.sock"
            with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as listener:
                listener.bind(str(path))
                path.chmod(0o600)
                listener.listen(1)
                listener.settimeout(5)
                with (folder / "native.log").open("w+") as log:
                    process = subprocess.Popen(  # noqa: S603 - exact hosted-CI native fixture
                        [
                            self.binary,
                            str(path),
                            str(self.fixture),
                            "flv_video_only_burst"
                            if framed_flv
                            else "video_only_burst",
                        ],
                        stdout=log,
                        stderr=subprocess.STDOUT,
                    )
                    try:
                        peer, _ = listener.accept()
                        events: list[dict] = []
                        chunks: list[bytes] = []
                        started = None
                        with peer:
                            peer.settimeout(6)
                            while packet := peer.recv(65536):
                                self.record(
                                    packet, events, chunks, framed_flv=framed_flv
                                )
                                if (
                                    packet[:1] == (b"F" if framed_flv else b"T")
                                    and started is None
                                ):
                                    started = time.monotonic()
                                    if pause:
                                        time.sleep(pause)
                            elapsed = (
                                time.monotonic() - started if started is not None else 0
                            )
                        result = process.wait(timeout=5)
                        log.seek(0)
                        diagnostics = log.read(16000)
                        self.assertEqual(result, 0, diagnostics)
                        return events, b"".join(chunks), diagnostics, elapsed
                    finally:
                        if process.poll() is None:
                            process.kill()
                        with contextlib.suppress(subprocess.TimeoutExpired):
                            process.wait(timeout=5)

    def assert_complete(
        self,
        events: list[dict],
        transport: bytes,
        diagnostics: str,
        *,
        framed_flv: bool = False,
    ) -> None:
        """Require all decoded frames with their original pixels and one session."""
        starts = [event for event in events if event["event"] == "start"]
        self.assertEqual(len(starts), 1, (events, diagnostics))
        self.assertEqual(len([event for event in events if event["event"] == "end"]), 1)
        with tempfile.TemporaryDirectory(prefix="decode-", dir=self.folder) as name:
            source = Path(name) / ("actual.flv" if framed_flv else "actual.ts")
            source.write_bytes(transport)
            self.assertEqual(frame_hashes(source), self.expected_frames, diagnostics)
        self.assertNotIn("stage=kodi_media_failure", diagnostics)

    def test_full_hd_burst_without_peer_delay_is_complete(self) -> None:
        """Validate the larger source and native fixture independently of pressure."""
        events, transport, diagnostics, _elapsed = self.capture(0)
        self.assert_complete(events, transport, diagnostics)

    def test_full_hd_burst_survives_a_brief_peer_pause(self) -> None:
        """Preserve every TS fragment across a short IPC scheduling gap."""
        events, transport, diagnostics, _elapsed = self.capture(0.2)
        self.assert_complete(events, transport, diagnostics)
        self.assertIn("stage=kodi_ipc_backpressure", diagnostics)

    def test_framed_full_hd_preserves_all_pictures_across_ipc_fragments(self) -> None:
        """A real FLV tag larger than one datagram survives a brief peer pause."""
        events, transport, diagnostics, _elapsed = self.capture(0.2, framed_flv=True)
        self.assert_complete(events, transport, diagnostics, framed_flv=True)
        self.assertTrue(transport.startswith(b"FLV\x01"))
        self.assertIn("stage=kodi_ipc_backpressure", diagnostics)

    def test_unresponsive_peer_has_a_finite_transport_deadline(self) -> None:
        """A peer stalled beyond the sample budget cannot hang the sender."""
        _events, _transport, diagnostics, elapsed = self.capture(2.7)
        self.assertGreaterEqual(elapsed, 2.7)
        self.assertLess(elapsed, 3.5, diagnostics)
        self.assertIn("stage=kodi_ipc_failure", diagnostics)
        self.assertIn("reason=deadline", diagnostics)
