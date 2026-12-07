# Copyright (c) 2026 alex-mextner
"""Require a real Kodi 21 frame before a silent single-IDR sender reaches EOF."""

from __future__ import annotations

import base64
import contextlib
import hashlib
import http.client
import http.server
import json
import math
import os
import pwd
import re
import secrets
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from test_mux_callbacks import ANCHOR, access_units, checked

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/host"))
from ha_host_airplay_intent import (  # noqa: E402
    _inputstream_dependencies,
    airplay_open_parameters,
    settle_airplay_inputstream_prompt,
)

SCREEN = (640, 360)
FRAME_BYTES = SCREEN[0] * SCREEN[1] * 3
COLORS = ((255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0))
AIRPLAY_INPUTSTREAM = "inputstream.ha-airplay"
AIRPLAY_INPUTSTREAM_VERSION = "21.3.7.1"


def process_uids(process: Path) -> list[int]:
    """Return all kernel UID fields without following any process links."""
    rows = (process / "status").read_text().splitlines()
    return [
        int(value)
        for value in next(row for row in rows if row.startswith("Uid:")).split()[1:]
    ]


def process_identity(process: Path) -> tuple[int, int]:
    """Bind a candidate to the same parent and kernel start time across proc reads."""
    fields = (process / "stat").read_text().rsplit(")", 1)[1].split()
    return int(fields[1]), int(fields[19])


def library_is_mapped(process: Path, library: Path) -> bool:
    """Require the executable map's exact path, inode and backing device."""
    file_stat = library.stat()
    expected_device = (os.major(file_stat.st_dev), os.minor(file_stat.st_dev))
    with (process / "maps").open() as source:
        maps = source.read(4 * 1024 * 1024 + 1)
    if len(maps) > 4 * 1024 * 1024:
        message = "Owned Kodi mapping metadata exceeds the fixed bound"
        raise ValueError(message)
    for line in maps.splitlines():
        fields = line.split(maxsplit=5)
        if len(fields) != 6 or fields[5] != str(library) or "x" not in fields[1]:
            continue
        device = tuple(int(value, 16) for value in fields[3].split(":"))
        if int(fields[4]) == file_stat.st_ino and device == expected_device:
            return True
    return False


def inspect_inputstream_candidate(
    candidate: dict[str, int], request: dict[str, object]
) -> dict[str, object] | None:
    """Read one preselected descendant under its UID and exact executable identity."""
    process = Path("/proc") / str(candidate["pid"])
    identity = (candidate["parent"], candidate["started"])
    if (
        process_identity(process) != identity
        or process_uids(process) != [request["uid"]] * 4
    ):
        return None
    executable = Path(str(request["executable"]))
    if (process / "exe").readlink() != executable or not (process / "exe").samefile(
        executable
    ):
        return None
    library = Path(str(request["library"]))
    mapped = library_is_mapped(process, library)
    if process_identity(process) != identity:
        message = "Owned Kodi process changed during metadata inspection"
        raise ValueError(message)
    return {
        "pid": candidate["pid"],
        "started": candidate["started"],
        "executable": str(executable),
        "mapped": mapped,
        "library_sha256": hashlib.sha256(library.read_bytes()).hexdigest(),
    }


def inspect_inputstream_processes(request: dict[str, object]) -> dict[str, object]:
    """Run only as the existing Kodi account; never attach, signal, or execute media."""
    if request["uid"] != os.geteuid():
        message = "Mapping inspector must run as the dedicated Kodi UID"
        raise ValueError(message)
    candidates = request["candidates"]
    if not isinstance(candidates, list) or len(candidates) > 64:
        message = "Mapping candidates must be the bounded launch descendants"
        raise ValueError(message)
    found = []
    errors = []
    for candidate in candidates:
        try:
            result = inspect_inputstream_candidate(candidate, request)
        except (OSError, StopIteration, ValueError) as exc:
            errors.append({"pid": candidate["pid"], "error": type(exc).__name__})
            continue
        if result is not None:
            found.append(result)
    mapped = next((item for item in found if item["mapped"]), {})
    return {
        "mapped": False,
        "owned_kodi_processes_checked": len(found),
        "errors": errors,
        **mapped,
    }


def free_port() -> int:
    """Choose an ephemeral loopback endpoint inside the isolated native CI job."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


def single_idr(folder: Path) -> Path:
    """Encode exactly one original colored frame, with no audio or later AU."""
    video = checked(
        [
            "/usr/bin/ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-threads",
            "2",
            "-f",
            "lavfi",
            "-i",
            (
                "color=c=0xff0000:size=320x180:rate=30,"
                "drawbox=x=160:y=0:w=160:h=90:color=0x00ff00:t=fill,"
                "drawbox=x=0:y=90:w=160:h=90:color=0x0000ff:t=fill,"
                "drawbox=x=160:y=90:w=160:h=90:color=0xffff00:t=fill,format=yuv420p"
            ),
            "-frames:v",
            "1",
            "-c:v",
            "libx264",
            "-threads",
            "2",
            "-preset",
            "ultrafast",
            "-tune",
            "zerolatency",
            "-x264-params",
            "aud=1:keyint=30:min-keyint=30:bframes=0:scenecut=0",
            "-f",
            "h264",
            "pipe:1",
        ]
    )
    units = access_units(video)
    if len(units) != 1:
        message = f"Expected exactly one source AU, got {len(units)}"
        raise AssertionError(message)
    path = folder / "single-idr.packets"
    path.write_bytes(struct.pack("!BQI", 1, ANCHOR, len(units[0])) + units[0])
    return path


def patch_pixels(frame: bytes, x: int, y: int) -> list[tuple[int, ...]]:
    """Read a fixed 9-by-9 interior patch from a captured RGB24 screen."""
    pixels = []
    for row in range(y - 4, y + 5):
        for column in range(x - 4, x + 5):
            offset = (row * SCREEN[0] + column) * 3
            pixels.append(tuple(frame[offset : offset + 3]))
    return pixels


def color_proof(frame: bytes) -> tuple[bool, list[list[int]]]:
    """Inspect four interior image patches, away from Kodi's OSD and the pointer."""
    if len(frame) != FRAME_BYTES:
        message = f"Unexpected Xvfb frame size: {len(frame)}"
        raise AssertionError(message)
    means = []
    matched = True
    for (x, y), expected in zip(
        ((160, 90), (480, 90), (160, 270), (480, 270)), COLORS, strict=True
    ):
        pixels = patch_pixels(frame, x, y)
        means.append(
            [round(sum(pixel[c] for pixel in pixels) / len(pixels)) for c in range(3)]
        )
        good = sum(
            all(
                abs(actual - target) <= 45
                for actual, target in zip(pixel, expected, strict=True)
            )
            for pixel in pixels
        )
        matched &= good >= 0.9 * len(pixels)
    return bool(matched), means


class KodiRPC:
    """Use the actual isolated Kodi JSON-RPC server; never substitute player state."""

    def __init__(self, port: int, password: str) -> None:
        """Bind this test client to one authenticated loopback server."""
        self.url = f"http://127.0.0.1:{port}/jsonrpc"
        self.authorization = (
            "Basic " + base64.b64encode(f"airplay-ci:{password}".encode()).decode()
        )
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(
        self,
        method: str,
        params: dict[str, object] | None = None,
        deadline: float | None = None,
    ) -> object:
        """Send a bounded request to the dedicated CI profile only."""
        timeout = 1.0 if deadline is None else min(1.0, deadline - time.monotonic())
        if timeout <= 0:
            message = "Dedicated Kodi RPC deadline expired before dispatch"
            raise TimeoutError(message)
        request = urllib.request.Request(  # noqa: S310 - fixed authenticated loopback CI endpoint.
            self.url,
            data=json.dumps(
                {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}
            ).encode(),
            headers={
                "Content-Type": "application/json",
                "Authorization": self.authorization,
            },
        )
        with self.opener.open(request, timeout=timeout) as response:
            result = json.load(response)
        if "error" in result:
            message = f"Kodi {method} error: {result['error']}"
            raise RuntimeError(message)
        return result["result"]

    def observe(self, url: str) -> dict[str, object]:
        """Require exact active-file ownership and the deployed host's video fields."""
        result: dict[str, object] = {"native_video": False, "file_matches": False}
        players = self.call("Player.GetActivePlayers")
        for player in players:
            if player.get("type") != "video":
                continue
            player_id = player["playerid"]
            item = self.call(
                "Player.GetItem", {"playerid": player_id, "properties": ["file"]}
            )
            actual = item.get("item", {}).get("file", "")
            props = self.call(
                "Player.GetProperties",
                {
                    "playerid": player_id,
                    "properties": ["speed", "currentvideostream", "time"],
                },
            )
            after = self.call(
                "Player.GetItem", {"playerid": player_id, "properties": ["file"]}
            )
            stable = actual == after.get("item", {}).get("file", "")
            video = props.get("currentvideostream", {})
            speed = props.get("speed")
            valid = (
                stable
                and actual == url
                and video.get("codec") in {"h264", "avc1"}
                and type(video.get("width")) is int
                and video["width"] > 0
                and type(video.get("height")) is int
                and video["height"] > 0
                and type(speed) in {int, float}
                and math.isfinite(speed)
                and speed >= 0
            )
            result.update(
                {
                    "native_video": valid,
                    "file_matches": stable and actual == url,
                    "file_sha256": hashlib.sha256(actual.encode()).hexdigest(),
                    "playerid": player_id,
                    "properties": props,
                }
            )
            break
        return result


class KodiHost(http.server.ThreadingHTTPServer):
    """Translate the relay contract into real Kodi operations and observations."""

    daemon_threads = True

    def __init__(self, rpc: KodiRPC, relay_port: int) -> None:
        """Keep the host boundary local to this one synthetic CI session."""
        super().__init__(("127.0.0.1", 0), KodiHostHandler)
        self.rpc = rpc
        self.relay_port = relay_port
        self.actions: list[str] = []
        self.url = ""
        self.player_open_file = ""
        self.player_open_file_hash = ""
        self.started_at = 0.0
        self.opened = threading.Event()
        self.failure = ""
        self.last_observation: dict[str, object] = {}

    def action(self, action: dict[str, object]) -> str:
        """Acknowledge readiness only after Kodi reports the native video stream."""
        operation = str(action["operation"])
        self.actions.append(operation)
        if operation == "start":
            url = str(action["url"])
            parsed = urllib.parse.urlsplit(url)
            if (
                parsed.scheme != "http"
                or parsed.hostname != "127.0.0.1"
                or parsed.port != self.relay_port
                or parsed.path != f"/airplay/{action['session_id']}.flv"
                or parsed.username
                or parsed.password
                or parsed.query
                or parsed.fragment
            ):
                message = "Unexpected CI relay URL"
                raise ValueError(message)
            parameters = airplay_open_parameters(str(action["session_id"]), url)
            self.player_open_file = parameters["item"]["file"]
            self.player_open_file_hash = hashlib.sha256(
                self.player_open_file.encode()
            ).hexdigest()
            self.url = url
            self.started_at = time.monotonic()
            try:
                self.rpc.call("Player.Open", parameters)
            finally:
                self.opened.set()
            return "pending"
        if operation == "stop":
            observation = self.rpc.observe(self.url)
            if observation.get("file_matches"):
                self.rpc.call("Player.Stop", {"playerid": observation["playerid"]})
            return "cancelled"
        self.last_observation = self.rpc.observe(self.url)
        if self.last_observation["native_video"]:
            return "playing"
        return "failed" if time.monotonic() - self.started_at >= 20 else "pending"


class KodiHostHandler(http.server.BaseHTTPRequestHandler):
    """Expose the same authenticated host-action endpoint used by the real relay."""

    server: KodiHost

    def log_message(self, *_args: object) -> None:
        """Keep successful CI output free of local media capabilities."""

    def do_POST(self) -> None:
        """Route only this fixture's authenticated host actions to its Kodi profile."""
        if self.path != "/kodi/airplay":
            self.send_error(404)
            return
        if self.headers.get("X-HA-Host-Token") != "native-kodi-fixture":
            self.send_error(403)
            return
        action = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        try:
            status = self.server.action(action)
        except (OSError, ValueError, RuntimeError, KeyError) as error:
            self.server.failure = type(error).__name__
            status = "failed"
        body = json.dumps(
            {"ok": True, "status": status, "session_id": action["session_id"]}
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        with contextlib.suppress(BrokenPipeError):
            self.wfile.write(body)


class KodiNativeTests(unittest.TestCase):
    """Exercise actual Kodi demux, decode and screen output in hosted ARM64 CI."""

    def setUp(self) -> None:
        """Create a fresh dedicated-user Kodi/Xvfb session before starting any media."""
        self.temporary = tempfile.TemporaryDirectory(prefix="airplay-kodi-native-")
        self.addCleanup(self.temporary.cleanup)
        self.folder = Path(self.temporary.name)
        self.last_frame = b""
        self.last_observation: dict[str, object] = {}
        self.baseline_record: dict[str, object] = {}
        self.audio_evidence: dict[str, object] = {}
        self.inputstream_evidence: dict[str, object] = {}
        self.failure_transport: dict[str, object] = {}
        self.stage = "setup"
        self.private_values: list[str] = []
        self.processes: list[subprocess.Popen[bytes]] = []
        if os.geteuid() != 0 or os.environ.get("UXPLAY_KODI_USER") != "kodi-airplay-ci":
            message = "Requires the isolated native CI dedicated-user setup"
            raise AssertionError(message)
        account = pwd.getpwnam("kodi-airplay-ci")
        if (
            account.pw_dir != os.environ["UXPLAY_KODI_HOME"]
            or account.pw_dir != "/home/kodi-airplay-ci"
        ):
            message = "Dedicated Kodi profile does not match passwd HOME"
            raise AssertionError(message)
        self.account = account
        self.profile = Path(account.pw_dir) / ".kodi"
        if self.profile.exists():
            message = "Dedicated CI Kodi profile must be fresh"
            raise AssertionError(message)
        self.profile.mkdir(mode=0o700)
        self.addCleanup(shutil.rmtree, self.profile)
        self.addCleanup(self.stop_processes)
        self.addCleanup(self.persist_diagnostics)
        self.configure_profile()
        self.install_inputstream()
        self.display = next(
            (
                f":{number}"
                for number in range(90, 120)
                if not Path(f"/tmp/.X{number}-lock").exists()  # noqa: S108 - X11 protocol lock, read only.
                and not Path(f"/tmp/.X11-unix/X{number}").exists()  # noqa: S108 - X11 protocol socket, read only.
            ),
            "",
        )
        if not self.display:
            message = "No unused display in the dedicated CI range"
            raise AssertionError(message)
        self.authority = self.profile / "airplay-ci.xauth"
        checked(
            [
                "/usr/bin/xauth",
                "-f",
                str(self.authority),
                "add",
                self.display,
                "MIT-MAGIC-COOKIE-1",
                secrets.token_hex(16),
            ]
        )
        self.authority.chmod(0o600)
        os.chown(self.authority, account.pw_uid, account.pw_gid)
        self.xvfb = self.spawn(
            self.user_command(
                [
                    "/usr/bin/Xvfb",
                    self.display,
                    "-screen",
                    "0",
                    "640x360x24",
                    "-nolisten",
                    "tcp",
                    "-auth",
                    str(self.authority),
                ]
            ),
            "xvfb.log",
        )
        socket_path = Path(f"/tmp/.X11-unix/X{self.display[1:]}")  # noqa: S108 - standard X11 socket.
        until = time.monotonic() + 5
        while (
            not socket_path.exists()
            and time.monotonic() < until
            and self.xvfb.poll() is None
        ):
            time.sleep(0.05)
        self.assertTrue(
            socket_path.exists(), "Xvfb did not create its isolated display"
        )
        self.start_audio()
        self.kodi = self.spawn(
            self.user_command(
                [
                    "/usr/bin/dbus-run-session",
                    "--",
                    os.environ["UXPLAY_KODI_BIN"],
                    "--standalone",
                    "--windowing=x11",
                    "--audio-backend=pulseaudio",
                    "-fs",
                ]
            ),
            "kodi-process.log",
        )
        self.wait_kodi()
        self.enable_inputstream()
        self.wait_gui()

    def install_inputstream(self) -> None:
        """Copy only the exact built private addon into the fresh CI profile."""
        self.stage = "inputstream-install"
        source = Path(os.environ["UXPLAY_OUTPUT"]) / "kodi-addon" / AIRPLAY_INPUTSTREAM
        self.assertTrue(source.is_dir() and not source.is_symlink())
        for path in source.rglob("*"):
            self.assertFalse(
                path.is_symlink(), f"Unexpected addon symlink: {path.name}"
            )
            self.assertTrue(path.is_dir() or path.is_file())
        manifest_bytes = (source / "addon.xml").read_bytes()
        manifest = ET.fromstring(manifest_bytes)  # noqa: S314 - own pinned CI build manifest.
        self.assertEqual(manifest.get("id"), AIRPLAY_INPUTSTREAM)
        self.assertEqual(manifest.get("version"), AIRPLAY_INPUTSTREAM_VERSION)
        extensions = manifest.findall("extension[@point='kodi.inputstream']")
        self.assertEqual(len(extensions), 1)
        library_name = extensions[0].get("library_linux", "")
        self.assertTrue(library_name and Path(library_name).name == library_name)
        self.assertTrue((source / library_name).is_file())
        library_sha256 = hashlib.sha256(
            (source / library_name).read_bytes()
        ).hexdigest()
        addons = self.profile / "addons"
        addons.mkdir(mode=0o700)
        self.addon_folder = addons / AIRPLAY_INPUTSTREAM
        shutil.copytree(source, self.addon_folder)
        for path in (addons, self.addon_folder, *self.addon_folder.rglob("*")):
            os.chown(path, self.account.pw_uid, self.account.pw_gid)
        self.addon_library = self.addon_folder / library_name
        self.assertEqual(
            hashlib.sha256(self.addon_library.read_bytes()).hexdigest(), library_sha256
        )
        self.assertEqual((self.addon_folder / "addon.xml").read_bytes(), manifest_bytes)
        self.inputstream_evidence = {
            "id": AIRPLAY_INPUTSTREAM,
            "version": AIRPLAY_INPUTSTREAM_VERSION,
            "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
            "library_sha256": library_sha256,
            "library_filename": library_name,
            "copied_from_build": True,
            "enabled": False,
        }

    def validate_inputstream_identity(self, details: dict[str, object]) -> None:
        """Bind addon management to the copied build before any UI or enable call."""
        self.assertEqual(details.get("addonid"), AIRPLAY_INPUTSTREAM)
        self.assertEqual(details.get("version"), AIRPLAY_INPUTSTREAM_VERSION)
        self.assertFalse(details.get("broken"))
        self.assertTrue(
            _inputstream_dependencies(details.get("dependencies")),
            "Actual Kodi dependency rows do not satisfy the production contract: "
            + json.dumps(details.get("dependencies")),
        )
        reported_path = str(details.get("path", ""))
        if reported_path.startswith("special://home/"):
            reported_path = str(
                self.profile / reported_path.removeprefix("special://home/")
            )
        self.assertEqual(Path(reported_path).resolve(), self.addon_folder.resolve())

    def startup_prompt_rpc(
        self, method: str, params: dict[str, object], deadline: float
    ) -> object:
        """Retain the real modal evidence seen by the same scoped production helper."""
        self.assertIn(
            method,
            {
                "GUI.GetProperties",
                "XBMC.GetInfoLabels",
                "XBMC.GetInfoBooleans",
                "Input.Back",
            },
        )
        result = self.rpc.call(method, params, deadline)
        self.inputstream_evidence["startup_prompt_events"].append(
            {"method": method, "params": params, "result": result}
        )
        return result

    def enable_inputstream(self) -> None:
        """Use production's narrow startup handler and the supported Addons API."""
        self.stage = "inputstream-enable"
        params = {
            "addonid": AIRPLAY_INPUTSTREAM,
            "properties": ["enabled", "version", "path", "broken", "dependencies"],
        }
        details = self.rpc.call("Addons.GetAddonDetails", params)["addon"]
        self.inputstream_evidence["initial_api_details"] = dict(details)
        self.validate_inputstream_identity(details)
        self.inputstream_evidence["startup_prompt_events"] = []
        self.inputstream_evidence["startup_prompt_dismissed"] = (
            settle_airplay_inputstream_prompt(
                self.startup_prompt_rpc, time.monotonic() + 3, lambda: None
            )
        )
        if not details.get("enabled"):
            self.assertEqual(
                self.rpc.call(
                    "Addons.SetAddonEnabled",
                    {"addonid": AIRPLAY_INPUTSTREAM, "enabled": True},
                ),
                "OK",
            )
        details = self.rpc.call("Addons.GetAddonDetails", params)["addon"]
        self.validate_inputstream_identity(details)
        self.assertTrue(details.get("enabled") is True)
        advanced = ET.fromstring(  # noqa: S314 - own fixed CI profile.
            (self.profile / "userdata/advancedsettings.xml").read_bytes()
        )
        self.assertIsNone(advanced.find("./video/fpsdetect"))
        self.inputstream_evidence.update(
            {"enabled": True, "api_details": details, "global_fps_override": False}
        )
        before = self.inputstream_mapping()
        self.inputstream_evidence["before_play"] = before
        self.assertFalse(before["mapped"], "Inputstream loaded before any test media")
        self.assertGreater(
            before["owned_kodi_processes_checked"],
            0,
            "No owned Kodi process was inspectable: " + json.dumps(before),
        )

    def owned_kodi_candidates(self) -> list[dict[str, int]]:
        """Walk only this test's launch tree; sensitive proc reads use its real UID."""
        pending = [self.kodi.pid]
        visited: set[int] = set()
        found = []
        while pending and len(visited) < 64:
            pid = pending.pop()
            if pid in visited:
                continue
            visited.add(pid)
            process = Path("/proc") / str(pid)
            try:
                children = (process / "task" / str(pid) / "children").read_text()
                pending.extend(int(child) for child in children.split())
                if process_uids(process) == [self.account.pw_uid] * 4:
                    parent, started = process_identity(process)
                    found.append({"pid": pid, "parent": parent, "started": started})
            except (OSError, StopIteration, ValueError):
                continue
        return found

    def inputstream_mapping(self) -> dict[str, object]:
        """Read exact native mappings as the dedicated UID, without ptrace privileges."""
        # Debian's pinned ARM64 kodi-bin installs this exact native executable:
        # https://packages.debian.org/trixie/arm64/kodi-bin/filelist
        executable = Path("/usr/lib/aarch64-linux-gnu/kodi/kodi.bin").resolve(
            strict=True
        )
        request = {
            "uid": self.account.pw_uid,
            "candidates": self.owned_kodi_candidates(),
            "executable": str(executable),
            "library": str(self.addon_library),
        }
        # Linux proc exe/maps use a credential access check. Container root is
        # not guaranteed CAP_SYS_PTRACE over the dedicated Kodi UID:
        # https://github.com/torvalds/linux/blob/v6.12/kernel/ptrace.c
        result = subprocess.run(  # noqa: S603 - fixed same-UID metadata reader.
            self.user_command(
                [sys.executable, str(Path(__file__).resolve()), "--inputstream-map"]
            ),
            input=json.dumps(request).encode(),
            capture_output=True,
            check=True,
            timeout=2,
        )
        evidence = json.loads(result.stdout)
        if evidence["mapped"]:
            self.assertEqual(
                evidence["library_sha256"], self.inputstream_evidence["library_sha256"]
            )
        return evidence

    def user_command(self, command: list[str]) -> list[str]:
        """Keep X11 shared-memory peers and audio clients under the same real UID."""
        return [
            "/usr/sbin/runuser",
            "-u",
            self.account.pw_name,
            "--",
            "/usr/bin/env",
            f"DISPLAY={self.display}",
            f"XAUTHORITY={self.authority}",
            f"XDG_RUNTIME_DIR={self.session_runtime}",
            f"PULSE_SERVER=unix:{self.pulse_socket}",
            "LIBGL_ALWAYS_SOFTWARE=1",
            "LP_NUM_THREADS=2",
            *command,
        ]

    def start_audio(self) -> None:
        """Provide a real clocked null sink without exposing any host audio device."""
        self.stage = "audio-setup"
        # PulseAudio documents module-null-sink as clocked by system time:
        # https://www.freedesktop.org/projects/pulseaudio/Documentation/User/Modules/
        # Kodi 21.2 PlatformLinux.cpp selects its real PULSE backend with
        # --audio-backend=pulseaudio; no media/demux/decoder options are changed.
        script = self.profile / "pulse-ci.pa"
        script.write_text(
            f"load-module module-native-protocol-unix socket={self.pulse_socket} auth-anonymous=false\n"
            "load-module module-null-sink sink_name=airplay_ci rate=48000 channels=2\n"
            "set-default-sink airplay_ci\n"
        )
        script.chmod(0o600)
        os.chown(script, self.account.pw_uid, self.account.pw_gid)
        self.pulse = self.spawn(
            self.user_command(
                [
                    "/usr/bin/pulseaudio",
                    "--daemonize=no",
                    "--exit-idle-time=-1",
                    "--use-pid-file=no",
                    "--log-target=stderr",
                    "--log-level=info",
                    "-n",
                    "--file=" + str(script),
                ]
            ),
            "pulse.log",
        )
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and self.pulse.poll() is None:
            try:
                response = subprocess.run(  # noqa: S603 - fixed private PulseAudio query.
                    self.user_command(
                        ["/usr/bin/pactl", "--format=json", "list", "sinks"]
                    ),
                    check=True,
                    capture_output=True,
                    timeout=1,
                )
                sinks = json.loads(response.stdout)
                sink = next(
                    (item for item in sinks if item.get("name") == "airplay_ci"), None
                )
                if sink and sink.get("driver") == "module-null-sink.c":
                    self.audio_evidence = {
                        key: sink.get(key)
                        for key in ("name", "driver", "state", "sample_specification")
                    }
                    return
            except (OSError, ValueError, subprocess.SubprocessError):
                time.sleep(0.1)
        self.fail(
            "Dedicated clocked PulseAudio null sink did not start\n"
            + self.diagnostics()
        )

    def wait_gui(self) -> None:
        """Prove Kodi's GUI framebuffer works before admitting the sparse media case."""
        self.stage = "gui-setup"
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and self.kodi.poll() is None:
            try:
                self.baseline = self.capture(min(3, deadline - time.monotonic()))
            except subprocess.TimeoutExpired as exc:
                self.baseline_record["capture_timeout_seconds"] = exc.timeout
                break
            self.last_frame = self.baseline
            nonblack = sum(
                max(self.baseline[offset : offset + 3]) > 24
                for offset in range(0, len(self.baseline), 3)
            )
            gui = self.rpc.call("GUI.GetProperties", {"properties": ["currentwindow"]})
            pattern, patches = color_proof(self.baseline)
            self.baseline_record = {
                "window": gui.get("currentwindow"),
                "nonblack_pixels": nonblack,
                "frame_sha256": hashlib.sha256(self.baseline).hexdigest(),
                "pattern_present": pattern,
                "patch_rgb": patches,
            }
            if (
                gui.get("currentwindow", {}).get("id") == 10000
                and nonblack > SCREEN[0] * SCREEN[1] // 100
            ):
                self.assertFalse(
                    pattern, "The Kodi GUI already matches the source frame"
                )
                return
            time.sleep(0.1)
        self.fail(
            "Kodi GUI framebuffer is not initialized before media\n"
            + self.diagnostics()
        )

    def configure_profile(self) -> None:
        """Enable authenticated RPC only in the fresh dedicated CI user's profile."""
        account = self.account
        userdata = self.profile / "userdata"
        userdata.mkdir(mode=0o700)
        port = free_port()
        password = secrets.token_hex(24)
        self.rpc = KodiRPC(port, password)
        self.private_values.extend([password, self.rpc.authorization])
        self.session_runtime = self.profile / "runtime"
        self.session_runtime.mkdir(mode=0o700)
        os.chown(self.session_runtime, account.pw_uid, account.pw_gid)
        self.pulse_socket = self.session_runtime / "pulse-native"
        # Primary Kodi 21.2 profile settings; demux/probe/decoder defaults stay intact.
        # https://github.com/xbmc/xbmc/blob/21.2-Omega/system/settings/settings.xml
        settings = ET.Element("settings", {"version": "2"})
        values = {
            "services.webserver": "true",
            "services.webserverport": str(port),
            "services.webserverauthentication": "true",
            "services.webserverusername": "airplay-ci",
            "services.webserverpassword": password,
            "services.esenabled": "false",
            "services.zeroconf": "false",
            "services.upnpserver": "false",
            "services.upnprenderer": "false",
            "services.airplay": "false",
            "screensaver.mode": "",
        }
        for key, value in values.items():
            ET.SubElement(settings, "setting", {"id": key}).text = value
        config = userdata / "guisettings.xml"
        config.write_bytes(
            ET.tostring(settings, encoding="utf-8", xml_declaration=True)
        )
        config.chmod(0o600)
        advanced = userdata / "advancedsettings.xml"
        advanced.write_text(
            "<advancedsettings><loglevel>1</loglevel><splash>false</splash>"
            "<video><fullscreenonmoviestart>true</fullscreenonmoviestart></video>"
            "</advancedsettings>\n"
        )
        for path in (self.profile, userdata, config, advanced):
            os.chown(path, account.pw_uid, account.pw_gid)

    def spawn(self, command: list[str], name: str) -> subprocess.Popen[bytes]:
        """Launch only an owned CI process group with private automatic diagnostics."""
        log = self.folder / name
        with log.open("wb") as output:
            log.chmod(0o600)
            process = subprocess.Popen(  # noqa: S603 - fixed CI executables, no shell.
                command,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                cwd=self.profile.parent,
            )
        self.processes.append(process)
        return process

    def stop_processes(self) -> None:
        """Release only child groups and the local HTTP server created by this test."""
        for process in reversed(self.processes):
            if process.poll() is None:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(process.pid, signal.SIGTERM)
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(process.pid, signal.SIGKILL)
                    process.wait(timeout=2)
        host = getattr(self, "host", None)
        if host is not None:
            host.shutdown()
            host.server_close()

    def wait_kodi(self) -> None:
        """Allow profile initialization separately from the unchanged 20-second proof."""
        deadline = time.monotonic() + 35
        while time.monotonic() < deadline and self.kodi.poll() is None:
            try:
                result = self.rpc.call(
                    "Application.GetProperties", {"properties": ["version"]}
                )
                self.version = result["version"]
                self.assertEqual(
                    self.version["major"], 21, "This regression models deployed Kodi 21"
                )
                self.assertEqual(self.rpc.call("Player.GetActivePlayers"), [])
            except (OSError, ValueError, RuntimeError):
                time.sleep(0.2)
            else:
                return
        self.fail("Kodi JSON-RPC startup failed\n" + self.diagnostics())

    def capture(self, timeout: float) -> bytes:
        """Capture real X11 pixels, independently of Kodi's reported stream metadata."""
        # FFmpeg's primary x11grab interface reads the Xvfb framebuffer:
        # https://ffmpeg.org/ffmpeg-devices.html#x11grab
        # It never subscribes to the relay's TS or decodes that media in a second player.
        result = subprocess.run(  # noqa: S603 - fixed display capture, no shell.
            self.user_command(
                [
                    "/usr/bin/ffmpeg",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-threads",
                    "1",
                    "-f",
                    "x11grab",
                    "-draw_mouse",
                    "0",
                    "-framerate",
                    "5",
                    "-video_size",
                    "640x360",
                    "-i",
                    self.display,
                    "-frames:v",
                    "1",
                    "-pix_fmt",
                    "rgb24",
                    "-f",
                    "rawvideo",
                    "pipe:1",
                ]
            ),
            check=True,
            capture_output=True,
            timeout=timeout,
        )
        return result.stdout

    def start_relay(self, fixture: Path) -> None:
        """Connect actual native callbacks and Python relay to the real Kodi host adapter."""
        binary = str(Path(os.environ["UXPLAY_FIXTURE_BIN"]).resolve())
        wrapper = self.folder / "receiver-fixture"
        wrapper.write_text(
            "#!" + sys.executable + "\nimport os,sys\n"
            "pipe=sys.argv[sys.argv.index('-kodi')+1]\n"
            "from pathlib import Path\n"
            "Path("
            + repr(str(self.folder / "native.pid"))
            + ").write_text(str(os.getpid()))\n"
            "binary=" + repr(binary) + "\n"
            "os.execv(binary,[binary,pipe,"
            + repr(str(fixture))
            + ",'flv_video_only_kodi'])\n"
        )
        wrapper.chmod(0o700)
        runtime = self.folder / "runtime"
        runtime.mkdir(mode=0o700)
        # The real host helper admits only this exact isolated loopback origin.
        self.relay_port = 8798
        self.host = KodiHost(self.rpc, self.relay_port)
        threading.Thread(target=self.host.serve_forever, daemon=True).start()
        config = self.folder / "private.json"
        config.write_text(
            json.dumps(
                {
                    "runtime_directory": str(runtime),
                    "receiver": str(wrapper),
                    "receiver_arguments": [],
                    "host_url": f"http://127.0.0.1:{self.host.server_port}/kodi/airplay",
                    "token": "native-kodi-fixture",
                    "http_port": self.relay_port,
                    "name": "Kodi sparse mirror proof",
                }
            )
        )
        config.chmod(0o600)
        self.relay = self.spawn(
            [
                sys.executable,
                "-I",
                "-S",
                str(ROOT / "scripts/host/ha_airplay_receiver.py"),
                "--config",
                str(config),
            ],
            "relay.log",
        )

    def log_paths(self) -> dict[str, Path]:
        """Name the complete owned logs without collecting unrelated CI processes."""
        result = {
            name: self.folder / name
            for name in ("relay.log", "xvfb.log", "kodi-process.log", "pulse.log")
        }
        profile = getattr(self, "profile", None)
        if profile is not None:
            result["kodi.log"] = profile / "temp/kodi.log"
        return result

    def redact_log(self, text: str) -> str:
        """Remove the fixture's ephemeral credentials and exact media capability."""
        for secret in self.private_values:
            text = text.replace(secret, "[ci-credential]")
        host = getattr(self, "host", None)
        if host is not None:
            for url in (host.url, host.player_open_file):
                if url:
                    text = text.replace(url, "[synthetic-relay-url]")
        return text

    def retained_snapshot(self) -> tuple[bytes, str]:
        """Read at most 256 KiB for one second, only after the live proof failed."""
        location = urllib.parse.urlsplit(self.host.url)
        if (
            location.scheme != "http"
            or location.hostname != "127.0.0.1"
            or location.port != self.relay_port
            or location.query
            or location.fragment
        ):
            return b"", "unexpected_fixture_endpoint"
        deadline = time.monotonic() + 1
        connection = http.client.HTTPConnection("127.0.0.1", self.relay_port, timeout=1)
        data = bytearray()
        limit = 256 * 1024
        outcome = "deadline"
        try:
            connection.request("GET", location.path)
            transport = connection.sock
            remaining = deadline - time.monotonic()
            if transport is None or remaining <= 0:
                return bytes(data), outcome
            transport.settimeout(remaining)
            with connection.getresponse() as response:
                if response.status != 200:
                    return bytes(data), f"http_status_{response.status}"
                while len(data) < limit:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    transport.settimeout(remaining)
                    chunk = response.read1(min(65536, limit - len(data)))
                    if not chunk:
                        outcome = "eof"
                        break
                    data.extend(chunk)
                else:
                    outcome = "byte_cap"
        except (OSError, http.client.HTTPException) as error:
            outcome = type(error).__name__
        finally:
            connection.close()
        return bytes(data), outcome

    @staticmethod
    def transport_headers(data: bytes) -> dict[str, object]:
        """Summarize bounded FLV tag boundaries after the frozen live proof failed."""
        result: dict[str, object] = {"container": "flv", "bytes": len(data)}
        if len(data) < 9 or data[:3] != b"FLV":
            return result | {"header_complete": False}
        header_size = int.from_bytes(data[5:9], "big")
        result.update(version=data[3], flags=data[4], header_bytes=header_size)
        if header_size < 9 or header_size + 4 > len(data):
            return result | {"header_complete": False}
        result.update(
            header_complete=True,
            previous_tag_size_zero=int.from_bytes(
                data[header_size : header_size + 4], "big"
            ),
        )
        tags: list[dict[str, object]] = []
        offset = header_size + 4
        while offset + 11 <= len(data) and len(tags) < 64:
            size = int.from_bytes(data[offset + 1 : offset + 4], "big")
            end = offset + 11 + size + 4
            timestamp = int.from_bytes(data[offset + 4 : offset + 7], "big")
            timestamp |= data[offset + 7] << 24
            tag: dict[str, object] = {
                "type": data[offset] & 31,
                "offset": offset,
                "payload_bytes": size,
                "timestamp_ms": timestamp,
                "complete": end <= len(data),
            }
            tags.append(tag)
            if end > len(data):
                break
            tag["previous_size_matches"] = (
                int.from_bytes(data[end - 4 : end], "big") == 11 + size
            )
            payload = data[offset + 11 : end - 4]
            if tag["type"] == 9 and len(payload) >= 5:
                composition = int.from_bytes(payload[2:5], "big", signed=True)
                tag.update(
                    frame_type=payload[0] >> 4,
                    codec_id=payload[0] & 15,
                    avc_packet_type=payload[1],
                    composition_time_ms=composition,
                )
            elif tag["type"] == 8 and len(payload) >= 2:
                tag.update(sound_format=payload[0] >> 4, audio_packet_type=payload[1])
            offset = end
        result.update(tags=tags, trailing_bytes=len(data) - offset, tag_limit=64)
        return result

    def offline_command(self, command: list[str]) -> tuple[bytes, dict[str, object]]:
        """Bound EOF-only diagnostics; these results never satisfy the live assertion."""
        try:
            result = subprocess.run(  # noqa: S603 - fixed CI codec commands, private bounded input.
                command,
                check=False,
                capture_output=True,
                timeout=2,
            )
        except (OSError, subprocess.SubprocessError) as error:
            return b"", {"error": type(error).__name__}
        return result.stdout, {
            "returncode": result.returncode,
            "stdout_bytes": len(result.stdout),
            "stderr_tail": self.redact_log(
                result.stderr.decode(errors="replace")[-4000:]
            ),
        }

    def offline_frame(self, source: Path, input_format: str) -> dict[str, object]:
        """Decode one bounded file frame at EOF for comparison, never as a live proof."""
        frame, record = self.offline_command(
            [
                "/usr/bin/ffmpeg",
                "-hide_banner",
                "-loglevel",
                "warning",
                "-threads",
                "2",
                "-f",
                input_format,
                "-i",
                str(source),
                "-map",
                "0:v:0",
                "-frames:v",
                "1",
                "-an",
                "-vf",
                "scale=640:360:flags=neighbor",
                "-threads",
                "2",
                "-pix_fmt",
                "rgb24",
                "-f",
                "rawvideo",
                "pipe:1",
            ]
        )
        if len(frame) == FRAME_BYTES:
            pattern, patches = color_proof(frame)
            record.update(
                frame_sha256=hashlib.sha256(frame).hexdigest(),
                pattern_present=pattern,
                patch_rgb=patches,
            )
        return record

    def retain_after_failed_proof(
        self, fixture: Path, elapsed: float, *, proof: bool
    ) -> None:
        """Keep bounded failure collection outside the unchanged live proof decision."""
        if proof or elapsed < 20:
            return
        try:
            self.diagnose_failed_transport(fixture, elapsed)
        except (OSError, ValueError, RuntimeError, http.client.HTTPException) as error:
            self.failure_transport["diagnostic_error"] = type(error).__name__

    def diagnose_failed_transport(self, fixture: Path, elapsed: float) -> None:
        """Snapshot only after a frozen failed 20s result; file EOF is diagnostic only."""
        record: dict[str, object] = {
            "diagnostic_only": True,
            "live_proof_passed": False,
            "live_elapsed_seconds": round(elapsed, 3),
            "snapshot_limit_bytes": 256 * 1024,
            "snapshot_limit_seconds": 1,
        }
        self.failure_transport = record
        try:
            os.kill(int((self.folder / "native.pid").read_text()), 0)
            record["native_alive_before_snapshot"] = True
        except (OSError, ValueError):
            record["native_alive_before_snapshot"] = False
        try:
            with urllib.request.urlopen(
                f"http://127.0.0.1:{self.relay_port}/health", timeout=0.5
            ) as response:
                record["relay_health_before_snapshot"] = json.loads(response.read(8192))
        except (OSError, ValueError) as error:
            record["health_error"] = type(error).__name__
        started = time.monotonic()
        data, outcome = self.retained_snapshot()
        record.update(
            snapshot_bytes=len(data),
            snapshot_outcome=outcome,
            snapshot_elapsed_seconds=round(time.monotonic() - started, 3),
            snapshot_sha256=hashlib.sha256(data).hexdigest(),
            transport_headers=self.transport_headers(data),
        )
        source = Path(os.environ["UXPLAY_OUTPUT"]) / "kodi-failure-retained.flv"
        source.write_bytes(data)
        source.chmod(0o600)
        record["snapshot_artifact"] = source.name
        probe, probe_record = self.offline_command(
            [
                "/usr/bin/ffprobe",
                "-v",
                "warning",
                "-f",
                "flv",
                "-count_frames",
                "-show_programs",
                "-show_streams",
                "-show_entries",
                (
                    "program=program_id,program_num,pmt_pid,pcr_pid:"
                    "program_stream=index,id,codec_type,codec_name,width,height,sample_rate,channels:"
                    "stream=index,id,codec_type,codec_name,width,height,sample_rate,channels,"
                    "nb_read_frames,start_pts,start_time,duration_ts,duration,extradata_size"
                ),
                "-of",
                "json",
                str(source),
            ]
        )
        try:
            probe_record["result"] = json.loads(probe)
        except ValueError:
            probe_record["stdout_tail"] = self.redact_log(
                probe.decode(errors="replace")[-4000:]
            )
        record["offline_ffprobe"] = probe_record
        elementary, elementary_record = self.offline_command(
            [
                "/usr/bin/ffmpeg",
                "-hide_banner",
                "-loglevel",
                "warning",
                "-threads",
                "2",
                "-f",
                "flv",
                "-i",
                str(source),
                "-map",
                "0:v:0",
                "-frames:v",
                "1",
                "-an",
                "-c:v",
                "copy",
                "-bsf:v",
                "h264_mp4toannexb",
                "-f",
                "h264",
                "pipe:1",
            ]
        )
        nal_types = [
            elementary[marker.end()] & 31
            for marker in re.finditer(rb"\x00\x00(?:\x00)?\x01", elementary)
            if marker.end() < len(elementary)
        ]
        elementary_record.update(nal_count=len(nal_types), nal_types=nal_types[:64])
        record["offline_elementary_stream"] = elementary_record
        packet = fixture.read_bytes()
        if len(packet) >= 13:
            kind, _timestamp, length = struct.unpack("!BQI", packet[:13])
            if kind == 1 and len(packet) == 13 + length:
                original = self.folder / "diagnostic-original-idr.h264"
                original.write_bytes(packet[13:])
                record["offline_original_frame"] = self.offline_frame(original, "h264")
        decoded = self.offline_frame(source, "flv")
        record["offline_retained_frame"] = decoded
        original_frame = record.get("offline_original_frame", {})
        record["offline_frame_matches_original"] = bool(
            decoded.get("frame_sha256")
            and decoded.get("frame_sha256") == original_frame.get("frame_sha256")
        )

    def persist_diagnostics(self) -> None:
        """Preserve bounded full logs before owned cleanup, including setup failures."""
        logs = {}
        limit = 2 * 1024 * 1024
        for name, path in self.log_paths().items():
            if not path.is_file():
                continue
            with path.open("rb") as source:
                data = source.read(limit)
            size = path.stat().st_size
            text = self.redact_log(data.decode(errors="replace"))
            logs[name] = {
                "source_bytes": size,
                "captured_bytes": len(data),
                "truncated": size > len(data),
                "text": text,
            }
        host = getattr(self, "host", None)
        record = {
            "schema": 1,
            "stage": self.stage,
            "transport_container": "flv",
            "per_log_limit_bytes": limit,
            "logs": logs,
            "baseline": self.baseline_record,
            "audio_sink": self.audio_evidence,
            "inputstream": self.inputstream_evidence,
            "last_observation": self.last_observation,
            "host_failure": host.failure if host else "",
            "host_actions": host.actions if host else [],
            "playback_mode": "realtime_playlist",
            "player_open_file_hash": host.player_open_file_hash if host else "",
            "failed_transport": self.failure_transport,
        }
        if self.last_frame:
            record["last_frame"] = {
                "sha256": hashlib.sha256(self.last_frame).hexdigest(),
                "pattern": color_proof(self.last_frame),
            }
        output = Path(os.environ["UXPLAY_OUTPUT"]) / "kodi-native-diagnostics.json"
        output.write_text(json.dumps(record, indent=2) + "\n")
        output.chmod(0o600)

    def diagnostics(self) -> str:
        """Bound failure evidence to this synthetic profile, its processes and pixels."""
        parts = [
            json.dumps(
                {
                    "last_observation": self.last_observation,
                    "host_failure": getattr(getattr(self, "host", None), "failure", ""),
                }
            )
        ]
        if self.last_frame:
            parts.append(
                json.dumps(
                    {
                        "rendered": color_proof(self.last_frame),
                        "frame_sha256": hashlib.sha256(self.last_frame).hexdigest(),
                    }
                )
            )
        for name, path in self.log_paths().items():
            if path.is_file():
                with path.open("rb") as source:
                    source.seek(max(0, path.stat().st_size - 7000))
                    tail = source.read(7000).decode(errors="replace")
                parts.append(f"{name}:\n" + self.redact_log(tail))
        return "\n".join(parts)

    def test_single_idr_is_rendered_within_live_proof_deadline(self) -> None:
        """A static silent mirror must show actual pixels before any later AU or EOF."""
        # Player.Open uses the real host helper and relay per-input live metadata.
        # The source contains one IDR and no later delta frame, audio packet or EOF that
        # could make a buffered PES/decoder appear live only after source completion.
        fixture = single_idr(self.folder)
        self.stage = "live-media"
        self.start_relay(fixture)
        self.assertTrue(
            self.host.opened.wait(10), "No real Kodi Player.Open\n" + self.diagnostics()
        )
        deadline = self.host.started_at + 20
        rendered = False
        patches: list[list[int]] = []
        while time.monotonic() < deadline:
            if (
                self.host.failure
                or self.relay.poll() is not None
                or self.kodi.poll() is not None
            ):
                break
            try:
                self.last_observation = self.rpc.observe(self.host.url)
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self.last_frame = self.capture(min(3, remaining))
                rendered, patches = color_proof(self.last_frame)
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
                time.sleep(0.1)
                continue
            if rendered and self.last_observation.get("native_video"):
                break
            time.sleep(0.1)
        elapsed = time.monotonic() - self.host.started_at
        proof = (
            rendered
            and bool(self.last_observation.get("native_video"))
            and elapsed <= 20
        )
        self.inputstream_evidence["during_play"] = self.inputstream_mapping()
        self.retain_after_failed_proof(fixture, elapsed, proof=proof)
        self.assertTrue(
            proof,
            f"No real Kodi frame and native-video proof within 20s (elapsed={elapsed:.3f})\n"
            + self.diagnostics(),
        )
        self.assertTrue(
            self.inputstream_evidence["during_play"]["mapped"],
            "Built AirPlay inputstream was not mapped in the actual Kodi player",
        )
        self.assertEqual(self.host.actions.count("start"), 1)
        self.assertNotIn("stop", self.host.actions)
        self.assertIsNone(self.relay.poll(), "Relay exited before the live proof")
        self.assertIsNone(self.kodi.poll(), "Kodi exited before the live proof")
        # The mode holds its native source open for 25 seconds after the sole AU.
        # A successful frame cannot have been unblocked by source EOF/cleanup.
        os.kill(int((self.folder / "native.pid").read_text()), 0)
        record = {
            "schema": 1,
            "scenario": "single_idr_silent_live",
            "transport_container": "flv",
            "playback_mode": "realtime_playlist",
            "player_open_file_hash": self.host.player_open_file_hash,
            "source_access_units": 1,
            "source_alive": True,
            "source_eof": False,
            "deadline_seconds": 20,
            "elapsed_seconds": round(elapsed, 3),
            "kodi_version": self.version,
            "observation": self.last_observation,
            "baseline": self.baseline_record,
            "audio_sink": self.audio_evidence,
            "inputstream": self.inputstream_evidence,
            "baseline_pattern_present": False,
            "rendered_pattern_present": True,
            "rendered_patch_rgb": patches,
            "frame_sha256": hashlib.sha256(self.last_frame).hexdigest(),
        }
        self.stage = "proved"
        proof_path = Path(os.environ["UXPLAY_OUTPUT"]) / "kodi-render-proof.json"
        proof_path.write_text(json.dumps(record, indent=2) + "\n")
        proof_path.chmod(0o600)
        print("kodi_native_proof " + json.dumps(record), flush=True)  # noqa: T201 - explicit CI evidence.


if __name__ == "__main__":
    if sys.argv[1:] == ["--inputstream-map"]:
        sys.stdout.write(
            json.dumps(inspect_inputstream_processes(json.load(sys.stdin)))
        )
    else:
        unittest.main()
