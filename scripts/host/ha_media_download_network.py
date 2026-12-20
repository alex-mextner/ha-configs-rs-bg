# Copyright (c) 2026 Ultra. All rights reserved.
"""Network policy installed only inside the isolated video worker process."""

from __future__ import annotations

import errno
import ipaddress
import os
import socket
import subprocess
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

_ORIGINAL_RESOLVE = socket.getaddrinfo
_ORIGINAL_CONNECT = socket.socket.connect
_ORIGINAL_CONNECT_EX = socket.socket.connect_ex
_ORIGINAL_POPEN = subprocess.Popen
WEB_PORTS = {80, 443}
CONTROL_LIMIT = 32
SOCKET_ADDRESS_FIELDS = 2
FIRST_PRIVATE_FD = 3
_LEASE_FDS: tuple[int, ...] = ()
LOCAL_FORMATS = "mov,matroska,webm,mpegts,aac,mp3,ogg,flac"
DENO_FLAGS = {
    "--no-prompt",
    "--no-remote",
    "--no-lock",
    "--node-modules-dir=none",
    "--no-config",
    "--no-npm",
    "--cached-only",
}


def public_address(value: str) -> bool:
    """Exclude loopback, private, mapped, link-local and special-use ranges."""
    try:
        address = ipaddress.ip_address(value.split("%", maxsplit=1)[0])
    except ValueError:
        return False
    mapped = getattr(address, "ipv4_mapped", None)
    return address.is_global and (mapped is None or mapped.is_global)


def validate_url(value: str) -> str:
    """Check input and every extracted media URL before network access."""
    parsed = urlsplit(value)
    if (
        parsed.scheme not in {"https", "http"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port not in {None, *WEB_PORTS}
        or any(char.isspace() or ord(char) < CONTROL_LIMIT for char in value)
        or "\\" in value
    ):
        message = "unsupported_url"
        raise ValueError(message)
    host = parsed.hostname.lower().rstrip(".")
    if host == "localhost" or host.endswith((".local", ".localhost", ".internal")):
        message = "private_url"
        raise ValueError(message)
    try:
        ipaddress.ip_address(host)
    except ValueError:
        if "." not in host:
            message = "private_url"
            raise ValueError(message) from None
    else:
        if not public_address(host):
            message = "private_url"
            raise ValueError(message)
    return value


def guarded_resolve(host: str, port: int, *args: Any, **kwargs: Any) -> list[tuple]:
    """Reject a mixed public/private DNS result instead of choosing around it."""
    results = _ORIGINAL_RESOLVE(host, port, *args, **kwargs)
    if not results or any(not public_address(row[4][0]) for row in results):
        message = "private_url"
        raise OSError(errno.EACCES, message)
    return results


def _public_target(sock: socket.socket, address: tuple) -> tuple:
    """Resolve once, validate every answer, and connect to the numeric address."""
    if sock.family not in {socket.AF_INET, socket.AF_INET6}:
        message = "unsupported_network"
        raise OSError(errno.EACCES, message)
    if (
        not isinstance(address, tuple)
        or len(address) < SOCKET_ADDRESS_FIELDS
        or address[1] not in WEB_PORTS
    ):
        message = "unsupported_network"
        raise OSError(errno.EACCES, message)
    rows = guarded_resolve(address[0], address[1], sock.family, socket.SOCK_STREAM)
    return rows[0][4]


def guarded_connect(sock: socket.socket, address: tuple) -> None:
    """Enforce the policy even when a caller bypasses getaddrinfo."""
    return _ORIGINAL_CONNECT(sock, _public_target(sock, address))


def guarded_connect_ex(sock: socket.socket, address: tuple) -> int:
    """Apply the same policy to nonthrowing socket connections."""
    try:
        target = _public_target(sock, address)
    except OSError:
        return errno.EACCES
    return _ORIGINAL_CONNECT_EX(sock, target)


def _local_path(value: str, *, input_file: bool = False) -> None:
    """Admit only regular inputs and outputs below this private job directory."""
    value = value.removeprefix("file:")
    path = Path(value)
    if (
        value == "-"
        or "://" in value
        or path.is_symlink()
        or not path.resolve().is_relative_to(Path.cwd().resolve())
        or (input_file and not path.is_file())
    ):
        message = "invalid_local_media_path"
        raise OSError(errno.EACCES, message)


def _guarded_media_input(command: list[str], index: int) -> list[str]:
    """Validate a local input before supplying demuxer restrictions."""
    if index + 1 >= len(command):
        message = "invalid_local_media_path"
        raise OSError(errno.EACCES, message)
    _local_path(command[index + 1], input_file=True)
    return ["-protocol_whitelist", "file,pipe", "-format_whitelist", LOCAL_FORMATS]


def _local_ffmpeg(command: list[str]) -> list[str]:
    """Exclude manifests and confine every media input and output."""
    if command[1:] in (["-version"], ["--version"], ["-bsfs"]):
        return command
    if any("://" in part for part in command[1:]):
        message = "external_downloader_disabled"
        raise OSError(errno.EACCES, message)
    guarded = [command[0]]
    if Path(command[0]).name == "ffprobe":
        _local_path(command[-1], input_file=True)
        guarded.extend(
            ["-protocol_whitelist", "file,pipe", "-format_whitelist", LOCAL_FORMATS]
        )
    for index, part in enumerate(command[1:], start=1):
        if part == "-i":
            guarded.extend(_guarded_media_input(command, index))
        if part == "-f" and (
            index + 1 >= len(command)
            or command[index + 1] not in {*LOCAL_FORMATS.split(","), "mp4", "mkv"}
        ):
            message = "unsupported_media_container"
            raise OSError(errno.EACCES, message)
        guarded.append(part)
    if Path(command[0]).name == "ffmpeg":
        if "-i" not in command:
            message = "unsupported_subprocess"
            raise OSError(errno.EACCES, message)
        _local_path(command[-1])
    return guarded


def restricted_arguments(argv: Any, kwargs: dict) -> list[str]:
    """Allow local media processing and Deno's upstream isolated stdin runner."""
    if (
        not isinstance(argv, (list, tuple))
        or not argv
        or kwargs.get("shell")
        or kwargs.get("executable") is not None
        or kwargs.get("preexec_fn") is not None
        or kwargs.get("start_new_session")
        or kwargs.get("process_group") not in {None, -1}
        or kwargs.get("pass_fds")
        or (kwargs.get("cwd") and Path(kwargs["cwd"]).resolve() != Path.cwd().resolve())
    ):
        message = "unsupported_subprocess"
        raise OSError(errno.EACCES, message)
    command = list(map(str, argv))
    binary = Path(command[0]).name
    if binary in {"ffmpeg", "ffprobe"}:
        return _local_ffmpeg(command)
    if binary == "deno":
        if command[1:] == ["--version"]:
            return command
        if (
            command[1:2] != ["run"]
            or command[-1] != "-"
            or not DENO_FLAGS.issubset(command)
            or any(
                part in {"-A", "--allow-all"} or part.startswith("--allow-")
                for part in command[1:]
            )
        ):
            message = "runtime_network_disabled"
            raise OSError(errno.EACCES, message)
        return command
    message = "unsupported_subprocess"
    raise OSError(errno.EACCES, message)


class RestrictedPopen(_ORIGINAL_POPEN):
    """Remain a class because yt-dlp subclasses subprocess.Popen."""

    def __init__(self, args: Any, *pargs: Any, **kwargs: Any) -> None:
        """Validate the complete invocation before constructing a child process."""
        command = restricted_arguments(args, kwargs)
        kwargs["pass_fds"] = _LEASE_FDS
        kwargs["close_fds"] = True
        super().__init__(command, *pargs, **kwargs)


def install_policy(lease_fds: list[int] | None = None) -> None:
    """Apply before yt-dlp imports; do not patch the bridge or other services."""
    global _LEASE_FDS  # noqa: PLW0603 - isolated worker ownership state
    leases = tuple(lease_fds or ())
    for descriptor in leases:
        if type(descriptor) is not int or descriptor < FIRST_PRIVATE_FD:
            message = "invalid_worker_lease"
            raise ValueError(message)
        os.fstat(descriptor)
    _LEASE_FDS = leases
    for name in list(os.environ):
        if name.lower().endswith("_proxy") or name in {
            "ALL_PROXY",
            "NETRC",
            "CURL_HOME",
            "NODE_OPTIONS",
            "PYTHONPATH",
            "YTDLP_PLUGIN_PATH",
            "DENO_AUTH_TOKENS",
        }:
            os.environ.pop(name, None)
    os.environ["DENO_NO_UPDATE_CHECK"] = "1"
    os.environ["DENO_NO_PROMPT"] = "1"
    socket.getaddrinfo = guarded_resolve
    socket.socket.connect = guarded_connect
    socket.socket.connect_ex = guarded_connect_ex
    subprocess.Popen = RestrictedPopen
