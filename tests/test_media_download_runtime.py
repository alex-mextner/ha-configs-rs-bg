# Copyright (c) 2026 Ultra. All rights reserved.
"""
Compatibility gate for real pinned yt-dlp argv, without network or children.

CI must install scripts/host/requirements-media-downloads.txt first. Missing or mismatched
yt-dlp/EJS dependencies fail this gate; they are never treated as a skipped pass.
The real upstream providers, postprocessors and Popen wrapper construct commands.
Only the stdlib child boundary is captured. Media output below is a test fixture,
not evidence that a Deno solver or FFmpeg binary executed.
"""

# Match the repository's stdlib unittest discovery.
# ruff: noqa: INP001, PT009
from __future__ import annotations

import contextlib
import importlib
import importlib.metadata
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import TYPE_CHECKING, Any
from unittest.mock import Mock, patch

if TYPE_CHECKING:
    from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
HOST = ROOT / "scripts/host"
PINNED_DISTRIBUTIONS = {"yt-dlp": "2026.10.26", "yt-dlp-ejs": "0.8.0"}


def load_subject(name: str, filename: str) -> ModuleType:
    """Load the actual host source without changing the global import path."""
    spec = importlib.util.spec_from_file_location(name, HOST / filename)
    if spec is None or spec.loader is None:
        message = f"Cannot load runtime subject: {filename}"
        raise RuntimeError(message)
    result = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {name: result}):
        spec.loader.exec_module(result)
    return result


NETWORK = load_subject("_runtime_network_subject", "ha_media_download_network.py")
METADATA = load_subject("_runtime_metadata_subject", "ha_media_download_metadata.py")
with patch.dict(
    sys.modules,
    {
        "ha_media_download_network": NETWORK,
        "ha_media_download_metadata": METADATA,
    },
):
    WORKER = load_subject("_runtime_worker_subject", "ha_media_download_worker.py")


class PinnedRuntimeCompatibilityTests(unittest.TestCase):
    """Exercise upstream command construction against the deployed policy."""

    @classmethod
    def setUpClass(cls) -> None:
        for distribution, expected in PINNED_DISTRIBUTIONS.items():
            try:
                actual = importlib.metadata.version(distribution)
            except importlib.metadata.PackageNotFoundError:
                message = (
                    f"Required CI runtime dependency missing: {distribution}=={expected}; "
                    "install scripts/host/requirements-media-downloads.txt"
                )
                raise RuntimeError(message) from None
            if actual != expected:
                message = (
                    f"Runtime gate requires {distribution}=={expected}, found {actual}"
                )
                raise RuntimeError(message)

    def setUp(self) -> None:
        directory = self.enterContext(
            tempfile.TemporaryDirectory(prefix="ha-runtime-argv-")
        )
        self.directory = Path(directory)
        self.enterContext(contextlib.chdir(self.directory))
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.calls: list[dict] = []
        self.probe_format = "mpegts"
        for target in (
            "socket.getaddrinfo",
            "socket.socket.connect",
            "socket.socket.connect_ex",
        ):
            self.enterContext(
                patch(
                    target,
                    side_effect=AssertionError(
                        "Offline runtime gate attempted network access"
                    ),
                )
            )

        # Keep yt-dlp's real Popen class and wrapper. Capture its final stdlib
        # boundary so text/encoding/env/shell kwargs are validated as well.
        def capture_start(child, argv, *remaining: object, **kwargs: Any) -> None:
            self.assertEqual(remaining, ())
            child._child_created = False
            child.returncode = 0
            child.stdin = child.stdout = child.stderr = None
            guarded = NETWORK.restricted_arguments(argv, kwargs)
            record = {
                "raw": list(argv),
                "guarded": guarded,
                "kwargs": kwargs,
                "input": None,
            }
            self.calls.append(record)
            child.args = guarded
            child._runtime_capture = record

        def capture_communicate(child, input=None, timeout=None) -> tuple[str, str]:  # noqa: A002
            child._runtime_capture["input"] = input
            child._runtime_capture["timeout"] = timeout
            return self.answer(child._runtime_capture["raw"])

        def capture_exit(_child, *_exc_info: object) -> bool:
            return False

        self.enterContext(patch.object(subprocess.Popen, "__init__", capture_start))
        self.enterContext(
            patch.object(subprocess.Popen, "communicate", capture_communicate)
        )
        self.enterContext(patch.object(subprocess.Popen, "__exit__", capture_exit))
        self.ytdlp = importlib.import_module("yt_dlp")
        self.ffmpeg = importlib.import_module("yt_dlp.postprocessor.ffmpeg")
        self.deno = importlib.import_module(
            "yt_dlp.extractor.youtube.jsc._builtin.deno"
        )
        self.ejs = importlib.import_module("yt_dlp.extractor.youtube.jsc._builtin.ejs")
        self.runtime = importlib.import_module("yt_dlp.utils._jsruntime")
        self.enterContext(
            patch.object(
                self.ffmpeg.FFmpegPostProcessor, "_version_cache", {None: None}
            )
        )
        self.enterContext(
            patch.object(self.ffmpeg.FFmpegPostProcessor, "_features_cache", {})
        )
        self.options = WORKER.options()
        self.ydl = self.enterContext(WORKER.downloader(self.options))

    def answer(self, argv: list[str]) -> tuple[str, str]:
        """Provide bounded offline outputs after the real guard accepts argv."""
        binary = Path(argv[0]).name
        if argv[1:] in (["--version"], ["-bsfs"]):
            if binary == "deno":
                return "deno 2.9.8\nv8 14.7.0\ntypescript 6.0.0\n", ""
            return (
                f"{binary} version 9.0.2\n  libavformat 63.0.100 / 63.0.100\nsetts\n",
                "",
            )
        if binary == "deno":
            return '{"responses": []}\n', ""
        if binary == "ffprobe":
            if "-print_format" in argv:
                return json.dumps(
                    {
                        "format": {"format_name": self.probe_format},
                        "streams": [{"codec_type": "video"}, {"codec_type": "audio"}],
                    }
                ), ""
            return "codec_name=aac\ncodec_type=audio\n", ""
        self.assertEqual(binary, "ffmpeg")
        # Allow the real postprocessor's rename/utime stage to finish. This is
        # explicitly synthetic output; no codec or media execution is claimed.
        Path(argv[-1].removeprefix("file:")).write_bytes(b"offline media fixture")
        return "", ""

    def provider(self) -> Any:
        youtube = importlib.import_module("yt_dlp.extractor.youtube")
        return self.deno.DenoJCP(
            ie=youtube.YoutubeIE(self.ydl), logger=Mock(), settings={}
        )

    def local_file(self, name: str) -> str:
        path = self.directory / name
        path.write_bytes(b"offline input fixture")
        return str(path)

    def media_commands(self, binary: str) -> list[dict]:
        return [
            call
            for call in self.calls
            if Path(call["raw"][0]).name == binary
            and call["raw"][1:] not in (["--version"], ["-bsfs"])
        ]

    def merge_info(
        self, video_ext: str = "mp4", audio_ext: str = "m4a", *, hls: bool = False
    ) -> dict:
        video = self.local_file(f"video 1080p.{video_ext}")
        audio = self.local_file(f"аудио.{audio_ext}")
        video_codec = "vp9" if video_ext == "webm" else "h264"
        audio_codec = "opus" if audio_ext == "webm" else "aac"
        return {
            "id": "offline",
            "title": "Offline runtime fixture",
            "filepath": str(self.directory / "merged.mkv"),
            "ext": "mkv",
            "vcodec": video_codec,
            "acodec": audio_codec,
            "__files_to_merge": [video, audio],
            "requested_formats": [
                {
                    "vcodec": video_codec,
                    "acodec": "none",
                    "protocol": "https",
                    "filepath": video,
                },
                {
                    "vcodec": "none",
                    "acodec": audio_codec,
                    "protocol": "m3u8_native" if hls else "https",
                    "filepath": audio,
                },
            ],
        }

    def test_worker_uses_real_urllib_director_and_only_deno(self) -> None:
        urllib_handler = importlib.import_module("yt_dlp.networking._urllib").UrllibRH
        handlers = list(self.ydl._request_director.handlers.values())
        self.assertEqual(len(handlers), 1)
        self.assertIs(type(handlers[0]), urllib_handler)
        self.assertEqual(set(self.ydl._js_runtimes), {"deno"})
        self.assertFalse(self.ydl.params["remote_components"])
        self.assertEqual(self.ydl.params["external_downloader"], {})
        self.assertTrue(self.ydl.params["hls_prefer_native"])
        self.assertIsNone(self.ydl.params["cookiefile"])
        self.assertIsNone(self.ydl.params["cookiesfrombrowser"])
        self.assertFalse(self.ydl.params["usenetrc"])
        self.assertFalse(self.ydl.params["enable_file_urls"])

    def test_bundled_ejs_matches_the_pinned_provider_hashes(self) -> None:
        provider = self.provider()
        self.assertFalse(provider.is_dev)
        for script, filename in (
            (provider._lib_script, "yt.solver.lib.min.js"),
            (provider._core_script, "yt.solver.core.min.js"),
        ):
            with self.subTest(filename=filename):
                self.assertEqual(script.source, self.ejs.ScriptSource.PYPACKAGE)
                self.assertEqual(script.variant, self.ejs.ScriptVariant.MINIFIED)
                self.assertEqual(script.version, "0.8.0")
                self.assertEqual(script.hash, self.ejs.vendor.HASHES[filename])
                self.assertTrue(script.code)
        self.assertEqual(self.media_commands("deno"), [])

    def test_actual_deno_runtime_version_probe_passes_guard(self) -> None:
        runtime = self.runtime.DenoJsRuntime(path="deno").info
        self.assertIsNotNone(runtime)
        self.assertEqual(runtime.version, "2.9.8")
        self.assertTrue(runtime.supported)
        self.assertIn(["deno", "--version"], [call["raw"] for call in self.calls])

    def test_actual_deno_provider_stdin_and_wrapper_pass_guard(self) -> None:
        provider = self.provider()
        self.assertTrue(provider.is_available())
        preprocessed = False
        stdin = provider._construct_stdin(
            "function offline_fixture(){return 1;}", preprocessed, []
        )
        stdout = provider._run_js_runtime(stdin)
        self.assertEqual(json.loads(stdout), {"responses": []})
        calls = self.media_commands("deno")
        self.assertEqual(len(calls), 1)
        call = calls[0]
        self.assertEqual(call["input"], stdin)
        self.assertIn(provider._lib_script.code, stdin)
        self.assertIn(provider._core_script.code, stdin)
        self.assertEqual(call["guarded"], call["raw"])
        self.assertFalse(call["kwargs"]["shell"])
        self.assertEqual(call["kwargs"]["encoding"], "utf-8")

    def test_actual_adaptive_merger_accepts_mp4_and_webm_inputs(self) -> None:
        for video_ext, audio_ext in (("mp4", "m4a"), ("webm", "webm")):
            with self.subTest(video_ext=video_ext, audio_ext=audio_ext):
                info = self.merge_info(video_ext, audio_ext)
                originals = list(info["__files_to_merge"])
                deleted, result = self.ffmpeg.FFmpegMergerPP(self.ydl).run(info)
                self.assertEqual(deleted, originals)
                self.assertTrue(Path(result["filepath"]).is_file())
                call = self.media_commands("ffmpeg")[-1]
                self.assertEqual(call["raw"].count("-i"), 2)
                self.assertEqual(call["guarded"].count("-protocol_whitelist"), 2)
                self.assertEqual(call["guarded"].count("-format_whitelist"), 2)
                self.assertTrue(call["raw"][-1].endswith("merged.temp.mkv"))

    def test_actual_hls_aac_merger_accepts_probe_and_bitstream_fixup(self) -> None:
        info = self.merge_info(hls=True)
        self.ffmpeg.FFmpegMergerPP(self.ydl).run(info)
        probe = self.media_commands("ffprobe")
        self.assertEqual(len(probe), 1)
        self.assertIn("-show_streams", probe[0]["raw"])
        call = self.media_commands("ffmpeg")[-1]
        self.assertIn("aac_adtstoasc", call["raw"])
        self.assertIn("-bsf:a:0", call["raw"])
        self.assertTrue(Path(info["filepath"]).is_file())

    def test_actual_m4a_and_hls_fixups_accept_local_mp4_output(self) -> None:
        cases = (
            (
                "m4a",
                self.ffmpeg.FFmpegFixupM4aPP,
                {"container": "m4a_dash", "vcodec": "none"},
            ),
            (
                "mp4",
                self.ffmpeg.FFmpegFixupM3u8PP,
                {"protocol": "m3u8_native", "vcodec": "h264"},
            ),
        )
        for extension, processor, extra in cases:
            with self.subTest(extension=extension):
                info = {
                    "id": "offline",
                    "title": "Offline fixup fixture",
                    "filepath": self.local_file(f"fixup.{extension}"),
                    "ext": extension,
                    "acodec": "aac",
                    **extra,
                }
                processor(self.ydl).run(info)
                call = self.media_commands("ffmpeg")[-1]
                index = call["raw"].index("-f")
                self.assertEqual(call["raw"][index + 1], "mp4")
                self.assertTrue(Path(info["filepath"]).is_file())
        probes = self.media_commands("ffprobe")
        self.assertTrue(any("-print_format" in call["raw"] for call in probes))
        self.assertTrue(all("-format_whitelist" in call["guarded"] for call in probes))


if __name__ == "__main__":
    unittest.main()
