# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (c) 2026 alex-mextner
"""Exercise ordinary FCUP acquisition through the real UxPlay reverse channel."""

from __future__ import annotations

import plistlib
import select
import socket
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from test_hls_native import HlsHarness, make_uri_fixture, video_hashes


@dataclass(frozen=True)
class FcupRequest:
    """One request actually issued by the receiver to its current sender."""

    identifier: int
    url: str


class ReverseChannel:
    """Keep one sender's upgraded PTTH socket with bounded HTTP framing."""

    def __init__(self, case: HlsHarness, session: str) -> None:
        self.case = case
        self.session = session
        self.buffer = b""
        self.requests: list[FcupRequest] = []
        self.socket = socket.create_connection(
            ("127.0.0.1", case.airplay_port), timeout=4
        )
        case.addCleanup(self.socket.close)
        headers = [
            "POST /reverse HTTP/1.1",
            f"Host: 127.0.0.1:{case.airplay_port}",
            f"X-Apple-Session-ID: {session}",
            "User-Agent: AirPlay/1005.13.1",
            "Connection: Upgrade",
            "Upgrade: PTTH/1.0",
            "X-Apple-Purpose: event",
            "Content-Length: 0",
            "",
            "",
        ]
        self.socket.sendall("\r\n".join(headers).encode())
        first, response, body = self.read_message()
        case.assertEqual(first.split(" ", 2)[:2], ["HTTP/1.1", "101"])
        case.assertEqual(response.get("upgrade"), "PTTH/1.0")
        case.assertEqual(body, b"")

    def receive(self, deadline: float) -> None:
        """Read within one absolute deadline; never wait for connection EOF."""
        remaining = deadline - time.monotonic()
        self.case.assertGreater(remaining, 0, "Reverse-channel frame deadline expired")
        self.socket.settimeout(remaining)
        try:
            chunk = self.socket.recv(65536)
        except TimeoutError:
            self.case.fail(
                "No complete reverse-channel frame:\n"
                + self.case.log_path.read_text()[-8192:]
            )
        self.case.assertTrue(chunk, "Reverse channel closed before its frame")
        self.buffer += chunk

    def read_message(self) -> tuple[str, dict[str, str], bytes]:
        """Consume one Content-Length-framed upgrade response or /event request."""
        deadline = time.monotonic() + 4
        while b"\r\n\r\n" not in self.buffer:
            self.case.assertLess(len(self.buffer), 16384)
            self.receive(deadline)
        header, self.buffer = self.buffer.split(b"\r\n\r\n", 1)
        self.case.assertLessEqual(len(header), 16384)
        lines = header.decode("ascii").split("\r\n")
        fields = {}
        for line in lines[1:]:
            key, separator, value = line.partition(":")
            self.case.assertTrue(separator)
            self.case.assertNotIn(key.lower(), fields)
            fields[key.lower()] = value.strip()
        length = int(fields.get("content-length", "0"))
        self.case.assertGreaterEqual(length, 0)
        self.case.assertLessEqual(length, 1024 * 1024)
        while len(self.buffer) < length:
            self.receive(deadline)
        body, self.buffer = self.buffer[:length], self.buffer[length:]
        return lines[0], fields, body

    def next_request(self, url: str) -> FcupRequest:
        """Acknowledge a normal event and retain its actual response identity."""
        first, headers, body = self.read_message()
        self.case.assertEqual(first, "POST /event HTTP/1.1")
        self.case.assertEqual(headers.get("x-apple-session-id"), self.session)
        message = plistlib.loads(body)
        self.case.assertEqual(message["type"], "unhandledURLRequest")
        request = message["request"]
        self.case.assertEqual(
            request["FCUP_Response_Headers"]["X-Playback-Session-Id"], self.session
        )
        identifier = request["FCUP_Response_RequestID"]
        self.case.assertIs(type(identifier), int)
        self.case.assertGreater(identifier, 0)
        self.case.assertNotIn(identifier, [item.identifier for item in self.requests])
        self.case.assertEqual(request["FCUP_Response_URL"], url)
        issued = FcupRequest(identifier, url)
        self.requests.append(issued)
        self.socket.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\n\r\n")
        return issued

    def assert_quiet(self) -> None:
        """Require the other channel to receive no event for the current sender."""
        self.case.assertEqual(self.buffer, b"")
        readable, _, _ = select.select([self.socket], [], [], 0.2)
        self.case.assertEqual(readable, [], "A FCUP event reached the other sender")

    def assert_closed(self) -> None:
        """Require the receiver to close its superseded channel without client EOF."""
        self.case.assertEqual(self.buffer, b"")
        self.socket.settimeout(4)
        try:
            terminal = self.socket.recv(1)
        except TimeoutError:
            self.case.fail(
                "Superseded reverse channel remained open:\n"
                + self.case.log_path.read_text()[-8192:]
            )
        self.case.assertEqual(terminal, b"", "Superseded channel did not close orderly")


class FcupNativeTests(HlsHarness):
    """Require FCUP playlists to reach real HTTP media and decoded frame proof."""

    def setUp(self) -> None:
        """Use original generated media and normal absolute playlist locations."""
        super().setUp()
        self.source = make_uri_fixture(self.folder)
        self.master_url = "mlhls://fixture/master.m3u8"
        self.media_url = "mlhls://fixture/video.m3u8"
        self.playback_id = str(uuid.uuid4())
        self.master = (
            (self.folder / "master.m3u8")
            .read_text()
            .replace("video.m3u8", self.media_url)
            .encode()
        )
        media_lines = []
        for line in (self.folder / "video.m3u8").read_text().splitlines():
            if line and not line.startswith("#"):
                self.assertEqual(Path(line).name, line)
                media_lines.append(f"http://127.0.0.1:{self.assets.server_port}/{line}")
            else:
                media_lines.append(line)
        self.media = ("\n".join(media_lines) + "\n").encode()

    def play_fcup(self, channel: ReverseChannel) -> None:
        """Send an ordinary /play for this sender's unchanged playback UUID."""
        self.session = channel.session
        body = plistlib.dumps(
            {
                "uuid": self.playback_id,
                "Content-Location": self.master_url,
                "Start-Position-Seconds": 0.0,
            },
            fmt=plistlib.FMT_BINARY,
        )
        self.assertEqual(self.request("POST", "/play", body)[0], 200)

    def reply(
        self, channel: ReverseChannel, request: FcupRequest, playlist: bytes
    ) -> None:
        """Respond only to the latest request actually received on this channel."""
        self.assertEqual(self.session, channel.session)
        self.assertEqual(request, channel.requests[-1])
        body = plistlib.dumps(
            {
                "type": "unhandledURLResponse",
                "params": {
                    "FCUP_Response_RequestID": request.identifier,
                    "FCUP_Response_URL": request.url,
                    "FCUP_Response_Data": playlist,
                    "FCUP_Response_StatusCode": 200,
                },
            },
            fmt=plistlib.FMT_BINARY,
        )
        self.assertEqual(self.request("POST", "/action", body)[0], 200)

    def complete_acquisition(
        self, channel: ReverseChannel, master: FcupRequest
    ) -> None:
        """Answer the current master/media requests and decode every output frame."""
        self.assertEqual(self.host.actions, [], self.log_path.read_text())
        self.reply(channel, master, self.master)
        media = channel.next_request(self.media_url)
        self.assertEqual(self.host.actions, [], self.log_path.read_text())
        self.reply(channel, media, self.media)
        self.assert_output_complete()

    def assert_output_complete(self) -> None:
        """Require one admitted stream with the original video and audible audio."""
        _, capture = self.capture()
        self.host.release.set()
        self.assert_complete(capture, self.source)
        self.assertEqual(
            len([a for a in self.host.actions if a["operation"] == "start"]), 1
        )
        self.assertIsNone(self.process.poll())

    def test_initial_fcup_acquisition_waits_for_master_and_media(self) -> None:
        """The actual reverse request, action reply and local HLS route work together."""
        channel = ReverseChannel(self, self.session)
        self.play_fcup(channel)
        self.complete_acquisition(channel, channel.next_request(self.master_url))
        self.assertEqual(
            [r.url for r in channel.requests], [self.master_url, self.media_url]
        )

    def test_repeat_play_while_master_pending_reacquires_current_playlists(
        self,
    ) -> None:
        """An ordinary same-UUID retry can finish before the first master reply."""
        channel = ReverseChannel(self, self.session)
        self.play_fcup(channel)
        channel.next_request(self.master_url)
        self.assertEqual(self.host.actions, [])
        self.play_fcup(channel)
        current = channel.next_request(self.master_url)
        self.complete_acquisition(channel, current)
        self.assertEqual(
            [r.url for r in channel.requests],
            [self.master_url, self.master_url, self.media_url],
        )

    def test_repeat_play_while_media_pending_reacquires_current_playlists(self) -> None:
        """A same-UUID retry after the master cannot strand the media request."""
        channel = ReverseChannel(self, self.session)
        self.play_fcup(channel)
        self.reply(channel, channel.next_request(self.master_url), self.master)
        channel.next_request(self.media_url)
        self.assertEqual(self.host.actions, [])
        self.play_fcup(channel)
        current = channel.next_request(self.master_url)
        self.complete_acquisition(channel, current)
        self.assertEqual(
            [r.url for r in channel.requests],
            [self.master_url, self.media_url, self.master_url, self.media_url],
        )

    def test_new_sender_uses_its_own_reverse_channel(self) -> None:
        """Two normal senders remain distinct while the newer play takes ownership."""
        first = ReverseChannel(self, self.session)
        self.play_fcup(first)
        first.next_request(self.master_url)
        self.assertEqual(self.host.actions, [])
        second = ReverseChannel(self, str(uuid.uuid4()).upper())
        self.playback_id = str(uuid.uuid4())
        self.play_fcup(second)
        master = second.next_request(self.master_url)
        first.assert_quiet()
        self.reply(second, master, self.master)
        media = second.next_request(self.media_url)
        first.assert_quiet()
        self.assertEqual(self.host.actions, [])
        self.reply(second, media, self.media)
        self.assert_output_complete()
        self.assertEqual([r.url for r in first.requests], [self.master_url])
        self.assertEqual(
            [r.url for r in second.requests], [self.master_url, self.media_url]
        )

    def test_same_sender_reverse_renewal_closes_its_predecessor(self) -> None:
        """One normal channel renewal releases its old socket and stays usable."""
        original = ReverseChannel(self, self.session)
        renewed = ReverseChannel(self, self.session)
        original.assert_closed()
        self.play_fcup(renewed)
        self.complete_acquisition(renewed, renewed.next_request(self.master_url))
        self.assertEqual(
            [request.url for request in renewed.requests],
            [self.master_url, self.media_url],
        )

    def test_completed_shared_media_cache_preserves_resume_on_same_uuid(self) -> None:
        """Retain a completed aliased playlist and its saved position on replay."""
        # Pinned upstream stores the second identical URI as .num=0 with a
        # null local playlist pointer; the canonical entry owns the shared playlist.
        variant = self.master.split(b"\n", 1)[1]
        self.master += variant.replace(b"BANDWIDTH=800000", b"BANDWIDTH=1200000")
        channel = ReverseChannel(self, self.session)
        self.play_fcup(channel)
        self.reply(channel, channel.next_request(self.master_url), self.master)
        for _ in range(2):
            self.assertEqual(self.host.actions, [])
            self.reply(channel, channel.next_request(self.media_url), self.media)
        original_url, _ = self.capture()
        self.assertEqual(self.request("POST", "/scrub?position=1")[0], 200)
        seek_url, _ = self.capture(1)
        self.assertNotEqual(original_url, seek_url)
        saved = self.info()
        self.assertEqual(saved["rate"], 0)
        self.assertAlmostEqual(saved["position"], 1.0, delta=0.05)
        # playlistRemove is the ordinary AirPlay action that saves the native
        # position while retaining the upstream playlist cache for later replay.
        removal = plistlib.dumps(
            {
                "type": "playlistRemove",
                "params": {
                    "item": {"uuid": self.playback_id},
                },
            },
            fmt=plistlib.FMT_BINARY,
        )
        self.assertEqual(self.request("POST", "/action", removal)[0], 200)
        self.play_fcup(channel)  # Same UUID, still requesting start position zero.
        channel.assert_quiet()
        resumed_url, capture = self.capture(2)
        self.assertNotEqual(seek_url, resumed_url)
        resumed = self.info()
        self.assertEqual(resumed["rate"], 0)
        self.assertAlmostEqual(resumed["position"], saved["position"], delta=0.05)
        channel.assert_quiet()
        self.host.release.set()
        self.assertTrue(capture.done.wait(10), self.log_path.read_text())
        self.assertIsNone(capture.error, self.log_path.read_text())
        output = self.folder / "cached-resume.flv"
        output.write_bytes(capture.data)
        self.assertEqual(video_hashes(output), video_hashes(self.source)[30:])
        self.assertEqual(
            [request.url for request in channel.requests],
            [self.master_url, self.media_url, self.media_url],
        )
        self.assertEqual(
            len(
                [
                    action
                    for action in self.host.actions
                    if action["operation"] == "start"
                ]
            ),
            3,
        )
        self.assertIsNone(self.process.poll())
