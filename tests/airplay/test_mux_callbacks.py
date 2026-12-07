# Copyright (c) 2026 alex-mextner
"""Require real H264/AAC output from UxPlay callbacks, and no audio-only wake."""

from __future__ import annotations

import contextlib
import json
import os
import re
import socket
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

ANCHOR = 1_000_000_000_000


def checked(command: list[str]) -> bytes:
    """Run a bounded codec fixture process only in the native CI job."""
    return subprocess.run(  # noqa: S603 — fixed fixture commands, no shell.
        command, check=True, capture_output=True, timeout=20
    ).stdout


def access_units(data: bytes) -> list[bytes]:
    """Split x264's explicit access-unit delimiters without decoding video."""
    starts = []
    offset = 0
    while (offset := data.find(b"\x00\x00\x00\x01", offset)) >= 0:
        if offset + 4 < len(data) and data[offset + 4] & 31 == 9:
            starts.append(offset)
        offset += 4
    return [data[a:b] for a, b in zip(starts, [*starts[1:], len(data)], strict=True)]


def audio_packets(data: bytes) -> list[bytes]:
    """Read ADTS length fields independently of the production receiver."""
    result = []
    cursor = 0
    while cursor < len(data):
        if data[cursor : cursor + 2] not in (b"\xff\xf1", b"\xff\xf9"):
            message = "Fixture is not ADTS"
            raise ValueError(message)
        size = ((data[cursor + 3] & 3) << 11) | (data[cursor + 4] << 3)
        size |= data[cursor + 5] >> 5
        if size < 7 or cursor + size > len(data):
            message = "Invalid fixture ADTS length"
            raise ValueError(message)
        result.append(data[cursor : cursor + size])
        cursor += size
    return result


def eld_packets(folder: Path) -> list[bytes]:
    """Encode an original tone into the real 480-sample AirPlay ELD format."""
    pcm = folder / "tone.s16le"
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
            "sine=frequency=997:sample_rate=44100",
            "-t",
            "2",
            "-ac",
            "2",
            "-f",
            "s16le",
            str(pcm),
        ]
    )
    encoded = checked([os.environ["UXPLAY_ELD_ENCODER"], str(pcm)])
    frames = []
    cursor = 0
    while cursor + 4 <= len(encoded):
        length = int.from_bytes(encoded[cursor : cursor + 4], "big")
        cursor += 4
        if not 0 < length <= 8192 or cursor + length > len(encoded):
            message = "Malformed original ELD fixture"
            raise ValueError(message)
        frames.append(encoded[cursor : cursor + length])
        cursor += length
    if cursor != len(encoded) or len(frames) < 180:
        message = "Incomplete original ELD fixture"
        raise ValueError(message)
    return frames


def without_idr(access_unit: bytes) -> bytes:
    """Leave SPS/PPS and delta slices, without a decodable keyframe."""
    markers = list(re.finditer(rb"\x00\x00(?:\x00)?\x01", access_unit))
    chunks = []
    for index, marker in enumerate(markers):
        stop = (
            markers[index + 1].start() if index + 1 < len(markers) else len(access_unit)
        )
        if access_unit[marker.end()] & 31 != 5:
            chunks.append(access_unit[marker.start() : stop])
    return b"".join(chunks)


def pipeline_error_events(mode: str) -> list[tuple[int, int, bytes]]:
    """Post real bus errors after distinct periodic source keyframes."""
    count = 5 if mode == "repeated_pipeline_error" else 1
    seconds = [0, 1, 3, 4] if mode == "consecutive_mirrors" else range(count)
    events = [
        (ANCHOR + second * 1_000_000_000 + 350_000_000, 6, b"") for second in seconds
    ]
    if mode == "consecutive_mirrors":
        # The replacement connection negotiates audio before its callbacks resume.
        events.extend(
            [(ANCHOR + 2_600_000_000, 9, b""), (ANCHOR + 2_600_000_000, 7, b"")]
        )
    return events


def fixture_events(
    events: list[tuple[int, int, bytes]], mode: str
) -> list[tuple[int, int, bytes]]:
    """Place independently specified renegotiation/failure events on the input clock."""
    if mode in {"late_audio", "late_eld"}:
        events = [
            event
            for event in events
            if event[1] != 2 or event[0] >= ANCHOR + 350_000_000
        ]
        events.append((ANCHOR + 349_000_000, 7, b""))
    elif mode == "repeat_codec":
        events.append((ANCHOR + 350_000_000, 8, b""))
    elif mode in {"pipeline_error", "repeated_pipeline_error", "consecutive_mirrors"}:
        events.extend(pipeline_error_events(mode))
    elif mode == "video_only":
        events = [event for event in events if event[1] != 2]
    return events


def video_parameters(mode: str) -> str:
    """Select a long single-IDR or actual open-GOP encoder boundary."""
    keyint = 120 if mode in {"late_audio", "late_eld", "repeat_codec"} else 30
    bframes = 2 if mode == "non_idr_intra" else 0
    parameters = (
        f"aud=1:keyint={keyint}:min-keyint={keyint}:bframes={bframes}:scenecut=0"
    )
    return parameters + (":open-gop=1" if mode == "non_idr_intra" else "")


def verify_non_idr_source(folder: Path, mode: str, video: bytes) -> None:
    """Require an encoded later I-frame with only one IDR in the complete input."""
    if mode != "non_idr_intra":
        return
    source = folder / "open-gop.h264"
    source.write_bytes(video)
    frames = json.loads(
        checked(
            [
                "ffprobe",
                "-v",
                "error",
                "-threads",
                "2",
                "-show_frames",
                "-show_entries",
                "frame=pict_type",
                "-of",
                "json",
                str(source),
            ]
        )
    )["frames"]
    intra = sum(frame["pict_type"] == "I" for frame in frames)
    idrs = sum(
        any(
            unit[match.end()] & 31 == 5
            for match in re.finditer(rb"\x00\x00(?:\x00)?\x01", unit)
            if match.end() < len(unit)
        )
        for unit in access_units(video)
    )
    if intra < 2 or idrs != 1:
        message = (
            f"The encoded open-GOP control needs >=2 I frames and 1 IDR: {intra}/{idrs}"
        )
        raise AssertionError(message)


def video_random_access(packet: bytes) -> bool:
    """Count video PES starts marked RAP, independently of the relay parser."""
    if not packet[1] & 0x40 or packet[3] & 0x30 != 0x30 or packet[4] < 1:
        return False
    offset = 5 + packet[4]
    return bool(
        packet[5] & 0x40
        and offset + 4 <= len(packet)
        and packet[offset : offset + 3] == b"\x00\x00\x01"
        and packet[offset + 3] & 0xF0 == 0xE0
    )


def make_fixture(folder: Path, mode: str = "mirror") -> Path:
    """Generate our own moving video and audible tone for the actual codecs."""
    if mode == "consecutive_late_eld":
        return make_consecutive_fixture(folder)
    duration = (
        "6"
        if mode in {"delayed_join", "repeated_pipeline_error", "consecutive_mirrors"}
        else "2"
    )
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
            "testsrc2=size=320x180:rate=30",
            "-t",
            duration,
            "-c:v",
            "libx264",
            "-threads",
            "2",
            "-preset",
            "ultrafast",
            "-x264-params",
            video_parameters(mode),
            "-f",
            "h264",
            "pipe:1",
        ]
    )
    audio = checked(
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
            "sine=frequency=997:sample_rate=44100",
            "-t",
            duration,
            "-ac",
            "2",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-f",
            "adts",
            "pipe:1",
        ]
    )
    verify_non_idr_source(folder, mode, video)
    units = access_units(video)
    if mode == "noidr":
        units = [without_idr(unit) for unit in units]
    if mode == "invalid":
        units = [
            b"\x00\x00\x00\x01\x67\xff\x00\x00\x00\x01\x68\xff\x00\x00\x00\x01\x65\xff"
        ] * len(units)
    events = [
        (ANCHOR + index * 1_000_000_000 // 30, 1, payload)
        for index, payload in enumerate(units)
        if payload
    ]
    is_eld = mode in {"eld", "late_eld"}
    frames = eld_packets(folder) if is_eld else audio_packets(audio)
    samples = 480 if is_eld else 1024
    events.extend(
        (ANCHOR + index * samples * 1_000_000_000 // 44100, 2, payload)
        for index, payload in enumerate(frames)
    )
    if mode == "controls":
        events.extend(
            [
                (ANCHOR + 500_000_000, 3, b""),
                (ANCHOR + 900_000_000, 4, b""),
                (ANCHOR + 1_400_000_000, 5, b""),
            ]
        )
    events = fixture_events(events, mode)
    result = folder / "media.packets"
    with result.open("wb") as output:
        for pts, kind, payload in sorted(events, key=lambda value: value[0]):
            output.write(struct.pack("!BQI", kind, pts, len(payload)))
            output.write(payload)
    return result


def shifted_packets(data: bytes, offset: int) -> bytes:
    """Move generated callback records onto a later sender timeline."""
    output = bytearray()
    cursor = 0
    while cursor < len(data):
        kind, pts, length = struct.unpack_from("!BQI", data, cursor)
        cursor += 13
        payload = data[cursor : cursor + length]
        if len(payload) != length:
            message = "Incomplete generated callback record"
            raise ValueError(message)
        cursor += length
        output.extend(struct.pack("!BQI", kind, pts + offset, length))
        output.extend(payload)
    return bytes(output)


def make_consecutive_fixture(folder: Path) -> Path:
    """Start LC, disconnect, then start a single-IDR sender with delayed ELD."""
    first = folder / "first-sender"
    second = folder / "second-sender"
    first.mkdir()
    second.mkdir()
    initial = make_fixture(first, "mirror").read_bytes()
    replacement = make_fixture(second, "late_eld").read_bytes()
    disconnect = struct.pack("!BQI", 9, ANCHOR + 2_200_000_000, 0)
    compression = struct.pack("!BQI", 10, ANCHOR + 2_300_000_000, 0)
    result = folder / "media.packets"
    result.write_bytes(
        initial + disconnect + compression + shifted_packets(replacement, 3_000_000_000)
    )
    return result


class CallbackMediaTests(unittest.TestCase):
    """Verify the real callbacks rather than an imitation of the relay."""

    def record_packet(self, packet: bytes, events: list, chunks: list) -> None:
        """Validate the typed native protocol before accepting transport data."""
        if packet[:1] == b"J":
            events.append(json.loads(packet[1:]))
            return
        self.assertEqual(packet[:1], b"F" if self.framed_flv else b"T")
        self.assertGreater(len(packet), 9)
        self.assertLessEqual(len(packet), 60169)
        if not self.framed_flv:
            self.assertGreaterEqual(len(packet), 197)
            self.assertEqual((len(packet) - 9) % 188, 0)
        starts = [event for event in events if event["event"] == "start"]
        self.assertTrue(starts, "Transport arrived before its typed START")
        self.assertEqual(packet[1:9].hex(), starts[-1]["session"])
        if self.framed_flv:
            self.assertEqual(starts[-1].get("container"), "flv")
        else:
            self.assertTrue(
                all(packet[offset] == 0x47 for offset in range(9, len(packet), 188))
            )
        chunks.append(packet[9:])
        self.session_chunks.setdefault(packet[1:9].hex(), []).append(packet[9:])

    def capture(
        self, mode: str, *, framed_flv: bool = False
    ) -> tuple[list[dict[str, object]], bytes]:
        """Collect bounded typed output from the compiled callback driver."""
        self.framed_flv = framed_flv
        self.session_chunks: dict[str, list[bytes]] = {}
        with tempfile.TemporaryDirectory(prefix="uxplay-codec-") as folder_name:
            folder = Path(folder_name)
            fixture = make_fixture(folder, mode)
            path = folder / "bridge.sock"
            with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as listener:
                listener.bind(str(path))
                path.chmod(0o600)
                listener.listen(1)
                listener.settimeout(5)
                with (folder / "driver.log").open("w+") as log:
                    process = subprocess.Popen(  # noqa: S603 — exact CI-built binary.
                        [
                            os.environ["UXPLAY_FIXTURE_BIN"],
                            str(path),
                            str(fixture),
                            "flv_" + mode if framed_flv else mode,
                        ],
                        stdout=log,
                        stderr=subprocess.STDOUT,
                    )
                    try:
                        connection, _ = listener.accept()
                        events = []
                        chunks = []
                        with connection:
                            connection.settimeout(10)
                            while True:
                                packet = connection.recv(65536)
                                if not packet:
                                    break
                                self.record_packet(packet, events, chunks)
                        result = process.wait(timeout=5)
                        log.seek(0)
                        self.assertEqual(result, 0, log.read(8000))
                        return events, b"".join(chunks)
                    finally:
                        if process.poll() is None:
                            process.kill()
                        with contextlib.suppress(subprocess.TimeoutExpired):
                            process.wait(timeout=5)

    def probe_transport(self, transport: bytes) -> dict[str, dict]:
        """Decode the exact native output with an independent demuxer."""
        with tempfile.TemporaryDirectory(prefix="uxplay-recovery-") as name:
            source = Path(name) / ("actual.flv" if self.framed_flv else "actual.ts")
            source.write_bytes(transport)
            result = json.loads(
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
            return {stream["codec_type"]: stream for stream in result["streams"]}

    def test_repeated_h264_negotiation_preserves_a_long_gop(self) -> None:
        """Repeating the same codec must not discard the only IDR or remaining frames."""
        events, transport = self.capture("repeat_codec")
        self.assertEqual(len([e for e in events if e["event"] == "start"]), 1, events)
        streams = self.probe_transport(transport)
        self.assertGreaterEqual(int(streams["video"]["nb_read_frames"]), 50)

    def assert_late_audio(
        self, mode: str, *, framed_flv: bool = False
    ) -> dict[str, dict]:
        """Late audio negotiation must preserve the established video timeline."""
        events, transport = self.capture(mode, framed_flv=framed_flv)
        self.assertEqual(len([e for e in events if e["event"] == "start"]), 1, events)
        streams = self.probe_transport(transport)
        self.assertGreaterEqual(int(streams["video"]["nb_read_frames"]), 50)
        self.assertGreaterEqual(int(streams["audio"]["nb_read_frames"]), 50)
        difference = float(streams["audio"]["start_time"]) - float(
            streams["video"]["start_time"]
        )
        self.assertAlmostEqual(difference, 0.35, delta=0.12)
        return streams

    def test_late_lc_audio_does_not_destroy_the_only_video_keyframe(self) -> None:
        """An initially silent mirror may announce AAC-LC after its first GOP begins."""
        self.assert_late_audio("late_audio")

    def test_late_eld_audio_does_not_destroy_the_only_video_keyframe(self) -> None:
        """The same late format boundary must work for real 480-sample AAC-ELD."""
        self.assert_late_audio("late_eld")

    def test_framed_late_lc_audio_preserves_the_single_gop(self) -> None:
        """FLV admits real late AAC-LC without losing any original video frame."""
        streams = self.assert_late_audio("late_audio", framed_flv=True)
        self.assertEqual(int(streams["video"]["nb_read_frames"]), 60)
        self.assertEqual(streams["audio"]["codec_name"], "aac")

    def test_framed_late_eld_audio_preserves_the_single_gop(self) -> None:
        """FLV carries decoded/re-encoded late AAC-ELD and the complete first GOP."""
        streams = self.assert_late_audio("late_eld", framed_flv=True)
        self.assertEqual(int(streams["video"]["nb_read_frames"]), 60)
        self.assertEqual(streams["audio"]["codec_name"], "aac")

    def test_next_sender_can_negotiate_a_different_late_audio_format(self) -> None:
        """Retired LC setup must not destroy the next sender's only IDR on ELD setup."""
        events, _ = self.capture("consecutive_late_eld")
        starts = [event for event in events if event["event"] == "start"]
        ends = [event for event in events if event["event"] == "end"]
        self.assertEqual(len(starts), 2, events)
        self.assertEqual(len(ends), 2, events)
        replacement = b"".join(self.session_chunks[str(starts[-1]["session"])])
        streams = self.probe_transport(replacement)
        self.assertGreaterEqual(int(streams["video"]["nb_read_frames"]), 50)
        self.assertGreaterEqual(int(streams["audio"]["nb_read_frames"]), 50)
        difference = float(streams["audio"]["start_time"]) - float(
            streams["video"]["start_time"]
        )
        self.assertAlmostEqual(difference, 0.35, delta=0.12)

    def test_video_only_remains_decodable_without_audio_negotiation(self) -> None:
        """Waiting for audio may not stall a video-only sender."""
        events, transport = self.capture("video_only")
        self.assertEqual(len([e for e in events if e["event"] == "start"]), 1, events)
        streams = self.probe_transport(transport)
        self.assertGreaterEqual(int(streams["video"]["nb_read_frames"]), 50)

    def test_genuine_pipeline_error_recovers_on_the_next_keyframe(self) -> None:
        """A bus ERROR must not leave the connected sender permanently dropping frames."""
        events, _ = self.capture("pipeline_error")
        starts = [e for e in events if e["event"] == "start"]
        ends = [e for e in events if e["event"] == "end"]
        self.assertEqual(len(starts), 2, events)
        self.assertEqual(len(ends), 2, events)
        self.assertNotEqual(starts[0]["session"], starts[1]["session"])
        recovered = b"".join(self.session_chunks[str(starts[1]["session"])])
        streams = self.probe_transport(recovered)
        self.assertGreaterEqual(int(streams["video"]["nb_read_frames"]), 25)
        self.assertGreaterEqual(int(streams["audio"]["nb_read_frames"]), 30)

    def test_new_mirror_connection_gets_its_own_recovery_budget(self) -> None:
        """Two sender connections each recover twice without recycling the child."""
        events, _ = self.capture("consecutive_mirrors")
        starts = [event for event in events if event["event"] == "start"]
        ends = [event for event in events if event["event"] == "end"]
        self.assertEqual(len(starts), 6, events)
        self.assertEqual(len(ends), 6, events)
        self.assertEqual(len({event["session"] for event in starts}), 6)
        recovered = b"".join(self.session_chunks[str(starts[-1]["session"])])
        streams = self.probe_transport(recovered)
        self.assertGreaterEqual(int(streams["video"]["nb_read_frames"]), 25)
        self.assertGreaterEqual(int(streams["audio"]["nb_read_frames"]), 30)

    def test_repeated_pipeline_errors_have_a_finite_connection_budget(self) -> None:
        """Five real bus errors may not reopen Kodi on every later keyframe."""
        events, _ = self.capture("repeated_pipeline_error")
        starts = [event for event in events if event["event"] == "start"]
        ends = [event for event in events if event["event"] == "end"]
        self.assertEqual(len(starts), 3, events)
        self.assertEqual(len(ends), 3, events)
        self.assertEqual(len({event["session"] for event in starts}), 3)

    def test_non_idr_intra_frame_cannot_be_a_fresh_http_join(self) -> None:
        """Only actual IDR access units may be advertised as decodable TS starts."""
        events, transport = self.capture("non_idr_intra")
        self.assertEqual(
            len([event for event in events if event["event"] == "start"]), 1
        )
        random_accesses = sum(
            video_random_access(transport[offset : offset + 188])
            for offset in range(0, len(transport), 188)
        )
        self.assertEqual(
            random_accesses, 1, "A later non-IDR I-frame is not a join point"
        )
        streams = self.probe_transport(transport)
        self.assertGreaterEqual(int(streams["video"]["nb_read_frames"]), 50)

    def test_audio_only_does_not_start_a_video_session(self) -> None:
        """Audio negotiation and packets must never acquire the projector."""
        events, transport = self.capture("audio")
        self.assertEqual(events, [{"event": "idle", "protocol": 1}])
        self.assertEqual(transport, b"")

    def assert_media(self, mode: str) -> None:
        """Decode the actual output and check both streams' original clock relation."""
        events, transport = self.capture(mode)
        starts = [event for event in events if event["event"] == "start"]
        self.assertEqual(len(starts), 1, events)
        self.assertGreater(len(transport), 188 * 10)
        self.assertEqual(events[-1]["event"], "end")
        self.assertEqual(events[-1]["session"], starts[0]["session"])
        with tempfile.TemporaryDirectory(prefix="uxplay-demux-") as folder_name:
            path = Path(folder_name) / "actual.ts"
            path.write_bytes(transport)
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
                        str(path),
                    ]
                )
            )
            streams = {stream["codec_type"]: stream for stream in probe["streams"]}
            self.assertEqual(streams["video"]["codec_name"], "h264")
            self.assertEqual(streams["audio"]["codec_name"], "aac")
            self.assertEqual(streams["audio"]["profile"], "LC")
            self.assertEqual(starts[0]["audio_input_ct"], 8 if mode == "eld" else 4)
            self.assertEqual(starts[0]["audio_codec"], "aac")
            self.assertGreaterEqual(int(streams["video"]["nb_read_frames"]), 50)
            self.assertGreaterEqual(int(streams["audio"]["nb_read_frames"]), 70)
            difference = abs(
                float(streams["video"]["start_time"])
                - float(streams["audio"]["start_time"])
            )
            self.assertLess(
                difference, 0.1, "A/V share the original remote NTP timeline"
            )

    def test_real_callbacks_emit_decodable_video_and_audio(self) -> None:
        """The simpler AAC-LC fixture still uses the real native callbacks."""
        self.assert_media("mirror")

    def test_real_aac_eld_callbacks_emit_aac_lc_with_video(self) -> None:
        """IPhone's CT8 AAC-ELD must actually decode and keep A/V timestamps."""
        self.assert_media("eld")

    def test_parameters_and_delta_frames_do_not_start_without_idr(self) -> None:
        """Codec negotiation alone is never enough to acquire Kodi."""
        events, transport = self.capture("noidr")
        self.assertEqual(events, [{"event": "idle", "protocol": 1}])
        self.assertEqual(transport, b"")

    def test_invalid_h264_cannot_start_from_header_shaped_bytes(self) -> None:
        """A NAL type marker must not replace real parser/keyframe validation."""
        events, transport = self.capture("invalid")
        self.assertEqual(events, [{"event": "idle", "protocol": 1}])
        self.assertEqual(transport, b"")

    def test_pause_resume_and_flush_preserve_the_exact_session(self) -> None:
        """A flush must not invent an end or a new session."""
        events, transport = self.capture("controls")
        self.assertEqual(
            [event["event"] for event in events],
            ["idle", "start", "pause", "resume", "end"],
        )
        self.assertEqual(len({event["session"] for event in events[1:]}), 1)
        self.assertTrue(transport)


if __name__ == "__main__":
    unittest.main()
