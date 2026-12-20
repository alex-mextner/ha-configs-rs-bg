# Copyright (c) 2026 Ultra. All rights reserved.
"""Isolated yt-dlp worker: bounded metadata, native downloads and local merging."""

from __future__ import annotations

import base64
import hashlib
import importlib.util
import json
import logging
import math
import os
import re
import resource
import selectors
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ha_media_download_metadata import metadata, source_url, write_metadata
from ha_media_download_network import install_policy, validate_url

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

MAX_BYTES = 10 * 1024**3
DEFAULT_HEIGHT = 1080
PROGRESS_INTERVAL = 0.5
MAX_COMMAND = 65536
MAX_METAINFO = 512 * 1024
_LOGGER = logging.getLogger(__name__)
PROTOCOLS = {"http", "https", "m3u8", "m3u8_native", "http_dash_segments"}
FORMAT_ID = re.compile(r"[A-Za-z0-9_.-]{1,100}")
SUFFIXES = {".mp4", ".mkv", ".webm", ".mov", ".m4v"}


def emit(event: str, **fields: Any) -> None:
    """Write one bounded event to the parent protocol stream."""
    sys.stdout.write(json.dumps({"event": event, **fields}, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def safe_format(item: dict) -> bool:
    """Admit only native public HTTP media formats without DRM."""
    if not isinstance(item, dict) or item.get("has_drm"):
        return False
    if not FORMAT_ID.fullmatch(str(item.get("format_id", ""))):
        return False
    if item.get("protocol") not in PROTOCOLS:
        return False
    try:
        validate_url(str(item.get("url", "")))
    except ValueError:
        return False
    return True


def size_of(item: dict, duration: float) -> tuple[int, bool]:
    """Account for both exact bytes and explicitly marked size estimates."""
    for key in ("filesize", "filesize_approx"):
        value = item.get(key)
        if (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value)
            and value > 0
        ):
            return int(value), key == "filesize_approx"
    bitrate = item.get("tbr")
    if (
        duration > 0
        and isinstance(bitrate, (int, float))
        and math.isfinite(bitrate)
        and bitrate > 0
    ):
        return int(duration * bitrate * 1000 / 8), True
    return 0, False


def _format_context(info: dict) -> tuple[list[dict], dict | None, float]:
    """Collect safe formats, preferred audio and duration."""
    formats = [item for item in info.get("formats", []) if safe_format(item)]
    if not formats and safe_format(info):
        formats = [info]
    audio = next(
        (
            item
            for item in reversed(formats)
            if item.get("vcodec") == "none" and item.get("acodec") not in {None, "none"}
        ),
        None,
    )
    duration = info.get("duration") or 0
    duration = (
        float(duration)
        if isinstance(duration, (int, float)) and math.isfinite(duration)
        else 0
    )
    return formats, audio, duration


def _format_streams(video: dict, audio: dict | None) -> list[dict]:
    """Require video and an audio companion when the source is not muxed."""
    if video.get("vcodec") in {None, "none"}:
        return []
    chosen = [video]
    if video.get("acodec") in {None, "none"}:
        if audio is None:
            return []
        chosen.append(audio)
    return chosen


def _format_option(
    chosen: list[dict], duration: float, ceiling: int, identifiers: list[str], key: str
) -> dict | None:
    """Describe aggregate stream size and the prepared selector."""
    video = chosen[0]
    sizes = [size_of(row, duration) for row in chosen]
    total = sum(size for size, _ in sizes) if all(size > 0 for size, _ in sizes) else 0
    height = video.get("height") or 0
    height = int(height) if isinstance(height, (float, int)) else 0
    ext = str(video.get("ext", "")).lower()
    if "." + ext not in SUFFIXES:
        return None
    approximate = any(estimate for _, estimate in sizes)
    label = f"{height}p" if height else "Исходное качество"
    label += " · " + ext.upper()
    label += (
        f" · {'≈' if approximate else ''}{total / 1024**3:.2f} ГБ"
        if total
        else " · размер неизвестен (лимит 10 ГБ)"
    )
    return {
        "format_id": key,
        "label": label,
        "height": height,
        "filesize": total or None,
        "estimated": approximate,
        "preferred": height == DEFAULT_HEIGHT and 0 < total <= ceiling,
        "plan": {"ids": identifiers, "height": height},
    }


def format_options(info: dict, ceiling: int) -> list[dict]:
    """Prepare exact video/audio pairs; selectors never come from user text."""
    formats, audio, duration = _format_context(info)
    output = []
    seen = set()
    for video in reversed(formats):
        chosen = _format_streams(video, audio)
        if not chosen:
            continue
        identifiers = [str(row["format_id"]) for row in chosen]
        key = hashlib.sha256(json.dumps(identifiers).encode()).hexdigest()[:24]
        if key in seen:
            continue
        seen.add(key)
        row = _format_option(chosen, duration, ceiling, identifiers, key)
        if row is not None:
            output.append(row)
    output.sort(
        key=lambda row: (not row["preferred"], -(row["height"] or 0), row["format_id"])
    )
    return output[:40]


class QuietLogger:
    """Website exception text may contain signed URLs; keep it out of logs."""

    def debug(self, _message: Any) -> None:
        """Discard website debug text that can contain private signed URLs."""

    def warning(self, _message: Any) -> None:
        """Discard website warning text that can contain private signed URLs."""

    def error(self, _message: Any) -> None:
        """Record a generic error without retaining website exception text."""
        _LOGGER.warning("yt-dlp reported a download error")


def options() -> dict:
    """Build isolated yt-dlp options without user config, plugins or credentials."""
    import yt_dlp  # noqa: PLC0415 - import after parent setup/policy

    parsed = yt_dlp.parse_options(
        [
            "--ignore-config",
            "--no-plugin-dirs",
            "--no-playlist",
            "--no-js-runtimes",
            "--js-runtimes",
            "deno",
        ]
    )
    return {
        **parsed.ydl_opts,
        "quiet": True,
        "no_warnings": True,
        "logger": QuietLogger(),
        "socket_timeout": 10,
        "retries": 2,
        "fragment_retries": 2,
        "extractor_retries": 1,
        "cachedir": False,
        "proxy": "",
        "cookiefile": None,
        "cookiesfrombrowser": None,
        "usenetrc": False,
        "enable_file_urls": False,
        "noplaylist": True,
        "check_formats": False,
        "hls_prefer_native": True,
        "external_downloader": {},
        "remote_components": set(),
        "concurrent_fragment_downloads": 1,
    }


def inspect_video(payload: dict) -> None:
    """Extract metadata and quality choices without downloading payload."""
    url = validate_url(payload["url"])
    with downloader(options()) as ydl:
        info = ydl.extract_info(url, download=False)
    meta = metadata(info, url)
    formats = format_options(info, int(payload.get("max_size_bytes", MAX_BYTES)))
    if not formats:
        message = "unsupported_video"
        raise ValueError(message)
    emit("result", **meta, formats=formats)


def _selected_formats(context: dict, plan: dict) -> list[dict]:
    """Resolve prepared streams again and verify the selected video height."""
    rows = context.get("formats", [])
    chosen = []
    for ident in plan["ids"]:
        row = next((item for item in rows if str(item.get("format_id")) == ident), None)
        if row is None or not safe_format(row):
            message = "format_unavailable"
            raise ValueError(message)
        chosen.append(row)
    if int(chosen[0].get("height") or 0) != int(plan.get("height") or 0):
        message = "format_unavailable"
        raise ValueError(message)
    return chosen


def exact_selector(plan: dict) -> Callable[[dict], Iterator[dict]]:
    """Bind a native selector to exact previously prepared format IDs."""

    def select(context: dict) -> Iterator[dict]:
        chosen = _selected_formats(context, plan)
        if len(chosen) == 1:
            yield chosen[0]
        else:
            yield {
                "format_id": "+".join(plan["ids"]),
                "ext": "mkv",
                "requested_formats": chosen,
                "protocol": "+".join(row["protocol"] for row in chosen),
                "width": chosen[0].get("width"),
                "height": chosen[0].get("height"),
                "vcodec": chosen[0].get("vcodec"),
                "acodec": chosen[1].get("acodec"),
            }

    return select


class Progress:
    """Count aggregate stream bytes and throttle protocol updates."""

    def __init__(self, limit: int) -> None:
        """Retain the callbacks and bounded state owned by this instance."""
        self.limit = limit
        self.downloaded = {}
        self.last = 0.0

    def __call__(self, data: dict) -> None:
        """Publish aggregate audio/video progress and enforce the actual byte cap."""
        ident = str(data.get("filename") or data.get("tmpfilename") or "")
        size = int(data.get("downloaded_bytes") or 0)
        self.downloaded[ident] = max(self.downloaded.get(ident, 0), size)
        total = sum(self.downloaded.values())
        if total > self.limit:
            message = "video_limit_exceeded"
            raise ValueError(message)
        now = time.monotonic()
        if now - self.last >= PROGRESS_INTERVAL or data.get("status") == "finished":
            self.last = now
            emit(
                "progress",
                downloaded_bytes=total,
                total_bytes=self.limit,
                progress=min(99.0, total / max(1, self.limit) * 100),
                speed=data.get("speed"),
                eta=data.get("eta"),
            )


def download_video(payload: dict) -> None:
    """Download one bounded asset, verify it and retain its provenance."""
    url = validate_url(payload["url"])
    directory = Path(payload["directory"]).resolve()
    if directory != Path.cwd().resolve() or directory.is_symlink():
        message = "invalid_output_directory"
        raise ValueError(message)
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        message = "video_dependency_missing"
        raise ValueError(message)
    limit = int(payload["limit_bytes"])
    resource.setrlimit(resource.RLIMIT_FSIZE, (limit, limit))
    opts = options()
    opts.update(
        {
            "format": exact_selector(payload["format"]["plan"]),
            "outtmpl": str(directory / "video.%(ext)s"),
            "overwrites": False,
            "continuedl": True,
            "merge_output_format": "mkv",
            "writethumbnail": False,
            "writeinfojson": False,
            "writesubtitles": False,
            "progress_hooks": [Progress(limit)],
            "postprocessor_hooks": [
                lambda data: (
                    emit("merging") if data.get("status") == "started" else None
                )
            ],
        }
    )
    with downloader(opts) as ydl:
        info = ydl.extract_info(url, download=False)
        meta = metadata(info, url)
        if meta["identity"] != payload["identity"]:
            message = "video_identity_changed"
            raise ValueError(message)
        meta["media_type"] = payload["media_type"]
        ydl.process_ie_result(info, download=True)
    files = [
        path
        for path in directory.iterdir()
        if path.is_file() and not path.is_symlink() and path.suffix.lower() in SUFFIXES
    ]
    if len(files) != 1 or files[0].stem != "video" or files[0].stat().st_size > limit:
        message = "video_output_invalid"
        raise ValueError(message)
    probe_video(files[0])
    write_metadata(files[0], meta, payload["format"])
    emit(
        "completed",
        path=str(files[0]),
        size_bytes=files[0].stat().st_size,
        metadata=meta,
    )


def downloader(opts: dict) -> Any:
    """Constrain every yt-dlp request to Python's guarded urllib transport."""
    import yt_dlp  # noqa: PLC0415 - import after parent setup/policy
    from yt_dlp.networking._urllib import (  # noqa: PLC0415
        UrllibRH,
    )

    result = yt_dlp.YoutubeDL(opts)
    # This is the same supported test seam used by yt-dlp's networking tests.
    result._request_director.close()  # noqa: SLF001 - upstream networking seam
    result._request_director = result.build_request_director([UrllibRH])  # noqa: SLF001
    return result


def inspect_torrent(payload: dict) -> None:
    """Prepare bounded original metainfo without handing its URL to Transmission."""

    class PublicRedirect(urllib.request.HTTPRedirectHandler):
        # Signature is required by urllib's HTTPRedirectHandler.
        def redirect_request(  # noqa: PLR0913, PLR0917
            self,
            request: urllib.request.Request,
            response: Any,
            code: int,
            message: str,
            headers: Any,
            newurl: str,
        ) -> urllib.request.Request | None:
            validate_url(newurl)
            return super().redirect_request(
                request, response, code, message, headers, newurl
            )

    url = validate_url(payload["url"])
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), PublicRedirect()
    )
    with opener.open(url, timeout=10) as response:
        raw = response.read(MAX_METAINFO + 1)
    if not raw or len(raw) > MAX_METAINFO:
        message = "torrent_file_too_large"
        raise ValueError(message)
    spec = importlib.util.spec_from_file_location(
        "ha_kodi_media_parsing", Path(__file__).with_name("ha_kodi_media_parsing.py")
    )
    parser = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(parser)
    preview = parser.metainfo_preview(raw)
    emit(
        "result",
        **preview,
        url=source_url(url),
        metainfo=base64.b64encode(raw).decode("ascii"),
    )


def probe_video(path: Path) -> None:
    """Verify a real local video with bounded ffprobe output and wall time."""
    command = [
        shutil.which("ffprobe"),
        "-v",
        "error",
        "-show_entries",
        "stream=codec_type",
        "-of",
        "json",
        str(path),
    ]
    process = subprocess.Popen(  # noqa: S603 - fixed local ffprobe argv
        command, stdout=subprocess.PIPE, stderr=subprocess.PIPE
    )
    selector = selectors.DefaultSelector()
    selector.register(process.stdout, selectors.EVENT_READ, "out")
    selector.register(process.stderr, selectors.EVENT_READ, "err")
    buffers = {"out": bytearray(), "err": bytearray()}
    deadline = time.monotonic() + 12
    try:
        while selector.get_map():
            if time.monotonic() > deadline:
                message = "video_output_invalid"
                raise ValueError(message)
            for key, _mask in selector.select(0.2):
                chunk = os.read(key.fd, 65536)
                if not chunk:
                    selector.unregister(key.fileobj)
                    continue
                buffers[key.data].extend(chunk)
                if len(buffers[key.data]) > 1024 * 1024:
                    message = "video_output_invalid"
                    raise ValueError(message)
        process.wait(timeout=1)
        if process.returncode or not any(
            row.get("codec_type") == "video"
            for row in json.loads(buffers["out"]).get("streams", [])
        ):
            message = "video_output_invalid"
            raise ValueError(message)
    finally:
        selector.close()
        if process.poll() is None:
            process.kill()
            process.wait(timeout=1)
        process.stdout.close()
        process.stderr.close()


def run_payload() -> None:
    """Read one bounded trusted command and route it without shell interpolation."""
    raw = sys.stdin.buffer.read(MAX_COMMAND + 1)
    if len(raw) > MAX_COMMAND:
        message = "invalid_input"
        raise ValueError(message)
    payload = json.loads(raw)
    install_policy(payload.get("lease_fds"))
    _LOGGER.info("worker stage=%s started", payload.get("operation"))
    if payload.get("operation") == "prepare_torrent":
        inspect_torrent(payload)
    elif payload.get("operation") == "prepare":
        inspect_video(payload)
    elif payload.get("operation") == "download":
        download_video(payload)
    else:
        message = "invalid_input"
        raise ValueError(message)


def main() -> int:
    """Run one isolated operation and report only safe error codes."""
    os.umask(0o077)
    os.nice(10)
    descriptor, log_path = tempfile.mkstemp(
        prefix="ha-media-video-", suffix=".log", dir="/tmp"
    )
    os.close(descriptor)
    logging.basicConfig(
        filename=log_path,
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    sys.stderr.write("Video worker log: " + log_path + "\n")
    sys.stderr.flush()
    emit("log", path=log_path)
    started = time.monotonic()
    try:
        run_payload()
    except ModuleNotFoundError:
        code = "video_dependency_missing"
    except ValueError as error:
        code = (
            str(error)
            if re.fullmatch(r"[a-z_]{1,80}", str(error))
            else "unsupported_video"
        )
    except Exception as error:  # noqa: BLE001 - isolate backend errors without private details
        _LOGGER.warning("worker failed class=%s", type(error).__name__)
        code = "unsupported_video"
    else:
        _LOGGER.info("worker completed elapsed=%.3f", time.monotonic() - started)
        return 0
    emit("error", error=code)
    _LOGGER.error(
        "worker failed code=%s elapsed=%.3f", code, time.monotonic() - started
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
