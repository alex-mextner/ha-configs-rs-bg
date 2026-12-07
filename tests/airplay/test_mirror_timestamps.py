# Copyright (c) 2026 alex-mextner
"""Preserve two original pictures and their irregular sender clock through the mux."""

from __future__ import annotations

import hashlib
import json
import os
import socket
import struct
import subprocess
import tempfile
import time
import unittest
from fractions import Fraction
from pathlib import Path

from test_mux_callbacks import ANCHOR, access_units, checked

WIDTH, HEIGHT = 320, 180
FRAME_BYTES = WIDTH * HEIGHT * 3 // 2
GAP_NS = 850_000_000
NOMINAL_FPS = 60
TS_TICK = Fraction(1, 90000)


class MirrorTimestampTests(unittest.TestCase):
    """Check timestamps after clean EOF, independently of the single-AU live gate."""

    def setUp(self) -> None:
        """Own a bounded private fixture and preserve its diagnostic receipt."""
        temporary = tempfile.TemporaryDirectory(prefix="airplay-mirror-timestamps-")
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.record: dict[str, object] = {
            "schema": 1,
            "scenario": "two_original_aus_irregular_pts",
            "passed": False,
            "live_first_frame_evidence": False,
            "decoding_after_native_eof": True,
            "source_remote_pts_ns": [ANCHOR, ANCHOR + GAP_NS],
            "source_timestamp_gap_ns": GAP_NS,
            "transport_container": "flv",
            "encoder_input_fps": NOMINAL_FPS,
            # native_fixture's flv_video_only mode delivers callbacks 3 ms apart.
            # Sender timestamps, rather than callback wall arrival, are the oracle.
            "fixture_wall_inter_event_delay_us": 3000,
        }
        self.addCleanup(self.persist_receipt)

    def persist_receipt(self) -> None:
        """Retain actual frame and timestamp evidence on either success or failure."""
        path = Path(os.environ["UXPLAY_OUTPUT"]) / "mirror-timestamps-proof.json"
        path.write_text(json.dumps(self.record, indent=2) + "\n")
        path.chmod(0o600)
        summary = {
            key: value for key, value in self.record.items() if key != "driver_log"
        }
        print("mirror_timestamp_proof " + json.dumps(summary), flush=True)  # noqa: T201 - explicit CI evidence.

    def source_fixture(self) -> tuple[Path, Path]:
        """Encode exactly two different original pictures from a 60 fps source."""
        pixels = b"\xff\x00\x00" * (WIDTH * HEIGHT)
        pixels += b"\x00\x00\xff" * (WIDTH * HEIGHT)
        encoded = subprocess.run(  # noqa: S603 - fixed codec command and original synthetic pixels.
            [
                "/usr/bin/ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-threads",
                "2",
                "-filter_threads",
                "2",
                "-f",
                "rawvideo",
                "-pixel_format",
                "rgb24",
                "-video_size",
                f"{WIDTH}x{HEIGHT}",
                "-framerate",
                str(NOMINAL_FPS),
                "-i",
                "pipe:0",
                "-frames:v",
                "2",
                "-c:v",
                "libx264",
                "-threads",
                "2",
                "-preset",
                "ultrafast",
                "-tune",
                "zerolatency",
                "-pix_fmt",
                "yuv420p",
                "-x264-params",
                "aud=1:keyint=60:min-keyint=60:bframes=0:scenecut=0",
                "-f",
                "h264",
                "pipe:1",
            ],
            input=pixels,
            capture_output=True,
            check=True,
            timeout=20,
        ).stdout
        units = access_units(encoded)
        self.assertEqual(len(units), 2, "Encoder did not produce exactly two AUs")
        self.record["source_access_unit_sha256"] = [
            hashlib.sha256(unit).hexdigest() for unit in units
        ]
        source = self.folder / "original.h264"
        source.write_bytes(encoded)
        fixture = self.folder / "clock.packets"
        with fixture.open("wb") as output:
            for pts, unit in zip((ANCHOR, ANCHOR + GAP_NS), units, strict=True):
                output.write(struct.pack("!BQI", 1, pts, len(unit)))
                output.write(unit)
        return source, fixture

    def collect_transport(self, connection: socket.socket) -> tuple[list[dict], bytes]:
        """Read only the bounded typed output of this native fixture."""
        events: list[dict] = []
        chunks: list[bytes] = []
        total = 0
        deadline = time.monotonic() + 10
        while True:
            remaining = deadline - time.monotonic()
            self.assertGreater(remaining, 0, "Native fixture did not finish within 10s")
            connection.settimeout(remaining)
            packet = connection.recv(65536)
            if not packet:
                break
            if packet[:1] == b"J":
                events.append(json.loads(packet[1:]))
                self.assertLessEqual(len(events), 16)
                continue
            self.assertEqual(packet[:1], b"F")
            self.assertGreater(len(packet), 9)
            self.assertLessEqual(len(packet), 60169)
            starts = [event for event in events if event["event"] == "start"]
            self.assertEqual(
                len(starts), 1, "Transport must belong to one started session"
            )
            self.assertEqual(starts[0].get("container"), "flv")
            self.assertEqual(packet[1:9].hex(), starts[0]["session"])
            chunks.append(packet[9:])
            total += len(packet) - 9
            self.assertLessEqual(total, 2 * 1024 * 1024)
        return events, b"".join(chunks)

    def capture(self, fixture: Path) -> tuple[list[dict], Path]:
        """Run the existing callback driver through its normal clean EOF path."""
        socket_path = self.folder / "bridge.sock"
        log_path = self.folder / "driver.log"
        with (
            socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as listener,
            log_path.open("w+") as log,
        ):
            listener.bind(str(socket_path))
            socket_path.chmod(0o600)
            listener.listen(1)
            listener.settimeout(5)
            process = subprocess.Popen(  # noqa: S603 - exact CI-built native fixture.
                [
                    os.environ["UXPLAY_FIXTURE_BIN"],
                    str(socket_path),
                    str(fixture),
                    "flv_video_only",
                ],
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            try:
                connection, _ = listener.accept()
                with connection:
                    events, transport = self.collect_transport(connection)
                self.assertEqual(process.wait(timeout=5), 0)
            finally:
                if process.poll() is None:
                    process.kill()
                process.wait(timeout=5)
                log.flush()
                log.seek(0)
                self.record["driver_log"] = log.read(8000)
        self.record["native_event_types"] = [event["event"] for event in events]
        target = self.folder / "actual.flv"
        target.write_bytes(transport)
        self.record["transport_bytes"] = len(transport)
        self.record["transport_sha256"] = hashlib.sha256(transport).hexdigest()
        return events, target

    def probe(self, path: Path, format_name: str) -> dict:
        """Read actual decoded frame PTS, never synthesized best-effort timestamps."""
        return json.loads(
            checked(
                [
                    "/usr/bin/ffprobe",
                    "-v",
                    "error",
                    "-threads",
                    "2",
                    "-f",
                    format_name,
                    "-show_frames",
                    "-show_streams",
                    "-show_entries",
                    (
                        "frame=media_type,pts,pkt_dts,best_effort_timestamp,width,height:"
                        "stream=codec_name,codec_type,time_base,r_frame_rate"
                    ),
                    "-of",
                    "json",
                    str(path),
                ]
            )
        )

    def decoded_hashes(self, path: Path, format_name: str) -> list[str]:
        """Decode every picture at EOF without frame-rate duplication or a frame cap."""
        output = self.folder / (path.stem + "-decoded.yuv")
        checked(
            [
                "/usr/bin/ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-threads",
                "2",
                "-filter_threads",
                "2",
                "-f",
                format_name,
                "-i",
                str(path),
                "-map",
                "0:v:0",
                "-an",
                "-fps_mode",
                "passthrough",
                "-pix_fmt",
                "yuv420p",
                "-threads",
                "2",
                "-f",
                "rawvideo",
                str(output),
            ]
        )
        self.record[path.stem + "_decoded_bytes"] = output.stat().st_size
        self.assertEqual(
            output.stat().st_size,
            2 * FRAME_BYTES,
            "Changed picture count or dimensions",
        )
        data = output.read_bytes()
        return [
            hashlib.sha256(data[offset : offset + FRAME_BYTES]).hexdigest()
            for offset in range(0, len(data), FRAME_BYTES)
        ]

    def test_two_original_frames_keep_irregular_remote_pts(self) -> None:
        """A nominal 60 fps bitstream must retain its real 850 ms sender-clock gap."""
        source, fixture = self.source_fixture()
        original_probe = self.probe(source, "h264")
        self.record["original_probe"] = original_probe
        # A raw H264 frame-rate estimate is diagnostic, not a sender-clock oracle.
        # The callback timestamps define the expected transport delta below.
        self.record["raw_h264_frame_rate_estimate"] = original_probe["streams"][0][
            "r_frame_rate"
        ]
        original_hashes = self.decoded_hashes(source, "h264")
        self.assertNotEqual(
            original_hashes[0], original_hashes[1], "Source pictures must differ"
        )
        self.record["source_frame_sha256"] = original_hashes
        events, transport = self.capture(fixture)
        starts = [event for event in events if event["event"] == "start"]
        ends = [event for event in events if event["event"] == "end"]
        self.assertEqual(len(starts), 1)
        self.assertEqual(len(ends), 1)
        self.assertEqual(events[-1], ends[0])
        self.assertEqual(starts[0]["session"], ends[0]["session"])
        self.record["native_clean_eof"] = True
        actual = self.probe(transport, "flv")
        self.record["actual_probe"] = actual
        self.assertEqual(
            [stream["codec_name"] for stream in actual["streams"]], ["h264"]
        )
        frames = actual["frames"]
        self.assertEqual(
            len(frames), 2, "Metadata insertion must not add or discard pictures"
        )
        hashes = self.decoded_hashes(transport, "flv")
        self.record["output_frame_sha256"] = hashes
        self.assertEqual(
            hashes, original_hashes, "Native mux changed or reordered source pictures"
        )
        pts = [frame.get("pts") for frame in frames]
        self.record["output_frame_pts"] = pts
        self.assertTrue(
            all(type(value) is int for value in pts),
            "Every real frame needs its own PTS",
        )
        time_base = Fraction(actual["streams"][0]["time_base"])
        delta = (pts[1] - pts[0]) * time_base
        common_offset = pts[0] * time_base - Fraction(ANCHOR, 1_000_000_000)
        self.record.update(
            output_time_base=str(time_base),
            output_pts_delta_seconds=str(delta),
            common_timestamp_offset_seconds=str(common_offset),
            allowed_rounding_seconds=str(TS_TICK),
        )
        self.assertLessEqual(abs(delta - Fraction(GAP_NS, 1_000_000_000)), TS_TICK)
        self.record["passed"] = True


if __name__ == "__main__":
    unittest.main()
