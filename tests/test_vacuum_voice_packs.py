# Copyright (C) 2026 alex-mextner
"""Voice metadata preparation never installs, extracts or reaches private hosts."""

from __future__ import annotations

import hashlib
import importlib
import importlib.util
import socket
import unittest
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, Mock, patch

load_modules = run_path(str(Path(__file__).with_name("test_vacuum_voice_engine.py")))[
    "load_modules"
]
HA_AVAILABLE = importlib.util.find_spec("homeassistant") is not None
AIOHTTP_AVAILABLE = importlib.util.find_spec("aiohttp") is not None


class PackageTests(unittest.IsolatedAsyncioTestCase):
    """Check actual streamed-byte accounting and the public-network boundary."""

    def setUp(self) -> None:
        self.core, _engine = load_modules()
        self.module = importlib.import_module("vacuum_voice_engine_tests.voice_packs")
        self.error = self.module.PlanError

    @staticmethod
    def response(chunks, *, status=200, length=None, encoding=None) -> SimpleNamespace:
        """Build a streaming body with explicit HTTP metadata."""

        async def body(_size) -> Any:
            for chunk in chunks:
                yield chunk

        return SimpleNamespace(
            status=status,
            content_length=length,
            headers={} if encoding is None else {"Content-Encoding": encoding},
            content=SimpleNamespace(iter_chunked=body),
        )

    def test_only_direct_https_without_credentials_or_control_characters(self) -> None:
        for url in (
            "http://example.org/a.tar.gz",
            "https://user:password@example.org/a",
            "https://example.org:8443/a",
            "https://example.org/a#fragment",
            "https://example.org/a\nnext",
            'https://example.org/a"b',
            "https://example.org/a\\b",
            " https://example.org/a",
            "https://example.org/a b",
        ):
            with self.subTest(url=url), self.assertRaises(self.error):
                self.module._package_url(url)
        self.assertEqual(
            self.module._package_url("https://example.org/voices/russian.tar.gz"),
            ("example.org", "russian.tar.gz"),
        )

    def test_language_is_a_native_string_without_json_injection(self) -> None:
        self.assertEqual(self.module._language("RU"), "RU")
        self.assertEqual(self.module._language("1053"), "1053")
        for value in (1, "", 'RU"', "RU\n", "R" * 33):
            with self.subTest(value=value), self.assertRaises(self.error):
                self.module._language(value)

    @unittest.skipUnless(
        AIOHTTP_AVAILABLE, "Actual aiohttp is provided by the native runtime"
    )
    async def test_signed_request_preserves_escaped_path_and_query(self) -> None:
        import aiohttp  # noqa: PLC0415 - optional actual request boundary.

        class RequestCapturedError(Exception):
            """Stop after actual request construction, before a network connection."""

        captured = []
        real_session = aiohttp.ClientSession

        def request_factory(*args: Any, **kwargs: Any) -> Any:
            request = aiohttp.ClientRequest(*args, **kwargs)
            captured.append((request.url.host, request.url.raw_path_qs))
            raise RequestCapturedError

        def session_factory(**kwargs: Any) -> Any:
            return real_session(request_class=request_factory, **kwargs)

        paths = (
            "/voices/%76oice%2Fru.tar.gz?token=one%2Ftwo%3D&download=a%2Bb%20c&empty=",
            "/voices/%7evoice.tar.gz?sig=a%2fb%2bc%3d&x=%25&x=two",
        )
        for path in paths:
            with (
                self.subTest(path=path),
                patch.object(
                    self.module, "_public_addresses", AsyncMock(return_value=[])
                ),
                patch.object(aiohttp, "ClientSession", side_effect=session_factory),
                patch.object(
                    aiohttp.TCPConnector,
                    "_create_connection",
                    AsyncMock(
                        side_effect=AssertionError("Unexpected network connection")
                    ),
                ) as connection,
                self.assertRaises(RequestCapturedError),
            ):
                await self.module.fetch_package(f"https://EXAMPLE.ORG{path}", "RU")
            connection.assert_not_awaited()
            self.assertEqual(captured[-1], ("example.org", path))

    async def test_streamed_checksum_and_size_are_derived_from_exact_bytes(
        self,
    ) -> None:
        content = b"\x1f\x8b\x08payload-for-native-md5"
        response = self.response(
            [content[:1], content[1:2], content[2:]], length=len(content)
        )
        size, checksum = await self.module._read_archive(response)
        self.assertEqual(size, len(content))
        self.assertEqual(
            checksum, hashlib.md5(content, usedforsecurity=False).hexdigest()
        )

    async def test_redirects_and_http_errors_are_rejected_before_read(self) -> None:
        for status in (301, 302, 307, 308, 401, 404, 500):
            response = self.response([], status=status)
            with self.subTest(status=status), self.assertRaises(self.error):
                await self.module._read_archive(response)

    async def test_html_empty_truncated_and_encoded_downloads_are_rejected(
        self,
    ) -> None:
        for response in (
            self.response([b"<html>login"], length=11),
            self.response([]),
            self.response([b"\x1f\x8b\x08x"], length=10),
            self.response([b"\x1f\x8b\x08x"], encoding="gzip"),
        ):
            with self.subTest(response=response), self.assertRaises(self.error):
                await self.module._read_archive(response)

    async def test_declared_and_streamed_size_limits_both_apply(self) -> None:
        with patch.object(self.module, "MAX_SIZE", 5):
            for response in (
                self.response([], length=6),
                self.response([b"\x1f\x8b\x08", b"123"], length=None),
            ):
                with self.subTest(response=response), self.assertRaises(self.error):
                    await self.module._read_archive(response)

    async def test_all_dns_addresses_must_be_public(self) -> None:
        loop = __import__("asyncio").get_running_loop()
        for private in (
            "127.0.0.1",
            "10.0.0.1",
            "192.168.1.2",
            "169.254.169.254",
            "100.64.0.1",
            "0.0.0.0",  # noqa: S104 - explicitly forbidden destination fixture.
            "224.0.0.1",
        ):
            result = [
                (socket.AF_INET, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (ip, 443))
                for ip in ("8.8.8.8", private)
            ]
            with (
                self.subTest(private=private),
                patch.object(loop, "getaddrinfo", AsyncMock(return_value=result)),
                self.assertRaises(self.error),
            ):
                await self.module._public_addresses("example.org")

    async def test_pinned_resolver_cannot_change_host_or_reresolve(self) -> None:
        loop = __import__("asyncio").get_running_loop()
        records = [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                socket.IPPROTO_TCP,
                "",
                ("8.8.8.8", 443),
            )
        ]
        with patch.object(
            loop, "getaddrinfo", AsyncMock(return_value=records)
        ) as lookup:
            addresses = await self.module._public_addresses("example.org")
            resolver = self.module._PinnedResolver("example.org", addresses)
            lookup.return_value = [
                (
                    socket.AF_INET,
                    socket.SOCK_STREAM,
                    socket.IPPROTO_TCP,
                    "",
                    ("127.0.0.1", 443),
                )
            ]
            self.assertEqual(
                (await resolver.resolve("example.org", 443))[0]["host"], "8.8.8.8"
            )
            self.assertEqual(lookup.await_count, 1)
            for host, port in (("other.org", 443), ("example.org", 80)):
                with self.assertRaises(self.error):
                    await resolver.resolve(host, port)


@unittest.skipUnless(
    HA_AVAILABLE, "Real HA permission constants and aiohttp run in native CI"
)
class PackageAuthorizationTests(unittest.IsolatedAsyncioTestCase):
    """Use the real HA permission constant and assert no robot service is called."""

    def setUp(self) -> None:
        self.core, _engine = load_modules()
        self.module = importlib.import_module("vacuum_voice_engine_tests.voice_packs")
        self.user = SimpleNamespace(
            is_active=True,
            is_admin=True,
            permissions=SimpleNamespace(check_entity=Mock(return_value=True)),
        )
        self.hass = SimpleNamespace(
            data={},
            auth=SimpleNamespace(async_get_user=AsyncMock(return_value=self.user)),
            services=SimpleNamespace(
                has_service=Mock(return_value=True), async_call=AsyncMock()
            ),
        )
        self.call = SimpleNamespace(
            context=SimpleNamespace(user_id="owner"),
            data={
                "robot_entity_id": "vacuum.boris",
                "url": "https://example.org/voice.tar.gz",
                "lang_id": "RU",
            },
        )
        self.robots = (self.core.Robot("vacuum.boris", "Борис", available=True),)

    async def test_preparation_returns_calculated_metadata_without_installation(
        self,
    ) -> None:
        package = {
            "url": self.call.data["url"],
            "lang_id": "RU",
            "filename": "voice.tar.gz",
            "size": 4,
            "md5": "a" * 32,
            "compatibility": "unverified",
        }
        with patch.object(
            self.module, "fetch_package", AsyncMock(return_value=package)
        ) as download:
            result = await self.module.async_prepare_voice_pack(
                self.hass, self.call, self.robots
            )
        self.assertTrue(result["ok"])
        self.assertEqual(result["package"], package)
        download.assert_awaited_once_with(self.call.data["url"], "RU")
        self.hass.services.async_call.assert_not_called()

    async def test_nonadmin_automation_and_denied_entity_never_download(self) -> None:
        with patch.object(self.module, "fetch_package", AsyncMock()) as download:
            self.user.is_admin = False
            self.assertFalse(
                (
                    await self.module.async_prepare_voice_pack(
                        self.hass, self.call, self.robots
                    )
                )["ok"]
            )
            self.user.is_admin = True
            self.user.permissions.check_entity.return_value = False
            self.assertFalse(
                (
                    await self.module.async_prepare_voice_pack(
                        self.hass, self.call, self.robots
                    )
                )["ok"]
            )
            self.user.permissions.check_entity.return_value = True
            self.call.context.user_id = None
            self.assertFalse(
                (
                    await self.module.async_prepare_voice_pack(
                        self.hass, self.call, self.robots
                    )
                )["ok"]
            )
            download.assert_not_awaited()
        self.hass.services.async_call.assert_not_called()

    async def test_unknown_robot_or_missing_native_service_never_download(self) -> None:
        with patch.object(self.module, "fetch_package", AsyncMock()) as download:
            self.assertFalse(
                (await self.module.async_prepare_voice_pack(self.hass, self.call, ()))[
                    "ok"
                ]
            )
            self.hass.services.has_service.return_value = False
            self.assertFalse(
                (
                    await self.module.async_prepare_voice_pack(
                        self.hass, self.call, self.robots
                    )
                )["ok"]
            )
            download.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
