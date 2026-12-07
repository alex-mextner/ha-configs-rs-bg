# Copyright (C) 2026 alex-mextner
# ruff: noqa: RUF001 - User-facing responses intentionally contain Russian text.
"""Prepare a user-selected voice archive without extracting or installing it."""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import re
import socket
from http import HTTPStatus
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Any
from urllib.parse import unquote, urlsplit

from .core import PlanError, fail

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant, ServiceCall

    from .core import Robot

MAX_URL_LENGTH = 2048
HTTPS_PORT = 443
GZIP_MAGIC = b"\x1f\x8b\x08"
MAX_SIZE = 32 * 1024 * 1024
FETCH_TIMEOUT = 30
CHUNK_SIZE = 64 * 1024
LOCK_KEY = "vacuum_voice_prepare_lock"


def _package_url(value: Any) -> tuple[str, str]:
    """Accept public HTTPS URLs without credentials, redirects or unsafe JSON text."""
    if not isinstance(value, str) or not 1 <= len(value) <= MAX_URL_LENGTH:
        fail("invalid_url", "Укажите прямую HTTPS-ссылку на голосовой пакет.")
    if any(not char.isprintable() or char.isspace() or char in '\\"' for char in value):
        fail("invalid_url", "В ссылке есть недопустимые символы.")
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        fail("invalid_url", "Укажите корректную HTTPS-ссылку.")
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or port not in (None, HTTPS_PORT)
        or parsed.username is not None
        or parsed.password is not None
        or parsed.fragment
    ):
        fail(
            "invalid_url",
            "Нужна прямая HTTPS-ссылка без пароля, перенаправлений "
            "и нестандартного порта.",
        )
    host = parsed.hostname
    if not re.fullmatch(r"[a-zA-Z0-9.-]+", host):
        fail("invalid_url", "Укажите обычное публичное имя сервера HTTPS.")
    name = PurePosixPath(unquote(parsed.path)).name[:120] or "voice-pack.tar.gz"
    name = "".join(char for char in name if char.isprintable() and char not in "\\/")
    return host, name or "voice-pack.tar.gz"


def _language(value: Any) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", value):
        fail(
            "invalid_language",
            "Укажите код языка или идентификатор из описания выбранного пакета.",
        )
    return value


async def _public_addresses(host: str) -> list[dict[str, Any]]:
    """Resolve once and reject every non-public address before any connection."""
    addresses = await asyncio.get_running_loop().getaddrinfo(
        host,
        HTTPS_PORT,
        family=socket.AF_INET,
        type=socket.SOCK_STREAM,
        proto=socket.IPPROTO_TCP,
    )
    if not addresses:
        fail("invalid_host", "Не удалось найти публичный сервер пакета.")
    result = []
    for family, _kind, proto, _canonical, address in addresses:
        ip = ipaddress.ip_address(address[0])
        if not ip.is_global or ip.is_multicast or ip.is_reserved:
            fail(
                "private_host",
                "Ссылка должна вести на публичный сервер голосовых пакетов.",
            )
        result.append(
            {
                "hostname": host,
                "host": str(ip),
                "port": HTTPS_PORT,
                "family": family,
                "proto": proto,
                "flags": socket.AI_NUMERICHOST,
            }
        )
    return result


class _PinnedResolver:
    """Keep the validated DNS result for the exact HTTPS host and port."""

    def __init__(self, host: str, addresses: list[dict[str, Any]]) -> None:
        self.host, self.addresses = host, addresses

    async def resolve(
        self, host: str, port: int = 0, family: int = socket.AF_INET
    ) -> list[dict[str, Any]]:
        """Supply only the originally validated addresses; never resolve again."""
        if host != self.host or port != HTTPS_PORT or family not in (0, socket.AF_INET):
            fail("invalid_host", "Адрес сервера изменился во время подготовки.")
        return [dict(address) for address in self.addresses]

    async def close(self) -> None:
        """Keep no sockets or background resolver tasks."""


def _content_length(response: Any) -> int | None:
    """Validate the HTTP representation before accepting any archive bytes."""
    if response.status != HTTPStatus.OK:
        fail(
            "download_failed",
            "Сервер не отдал файл напрямую. Проверьте ссылку на скачивание.",
        )
    if response.headers.get("Content-Encoding", "identity").lower() != "identity":
        fail(
            "encoded_download",
            "Нужна прямая ссылка на файл без дополнительного HTTP-сжатия.",
        )
    length = response.content_length
    if length is not None and not 0 < length <= MAX_SIZE:
        fail(
            "package_size", "Размер голосового пакета должен быть от 1 байта до 32 МБ."
        )
    return length


async def _read_archive(response: Any) -> tuple[int, str]:
    """Hash the exact bounded bytes downloaded, without decompressing the archive."""
    length = _content_length(response)
    digest = hashlib.md5(usedforsecurity=False)
    size, prefix = 0, b""
    async for chunk in response.content.iter_chunked(CHUNK_SIZE):
        size += len(chunk)
        if size > MAX_SIZE:
            fail("package_size", "Голосовой пакет превышает 32 МБ.")
        if len(prefix) < len(GZIP_MAGIC):
            prefix = (prefix + chunk)[: len(GZIP_MAGIC)]
        if len(prefix) == len(GZIP_MAGIC) and prefix != GZIP_MAGIC:
            fail(
                "invalid_archive",
                "По ссылке нет архива голоса gzip. "
                "Выберите файл пакета, а не страницу сайта.",
            )
        digest.update(chunk)
    if size == 0 or prefix != GZIP_MAGIC:
        fail("invalid_archive", "Сервер вернул пустой или неподходящий файл.")
    if length is not None and length != size:
        fail("incomplete_download", "Файл скачан не полностью. Повторите подготовку.")
    return size, digest.hexdigest()


async def fetch_package(url: str, lang_id: str) -> dict[str, Any]:
    """Fetch an explicitly selected public archive under one total deadline."""
    import aiohttp  # noqa: PLC0415 - HA owns this runtime dependency.
    from yarl import URL  # noqa: PLC0415 - aiohttp uses this public URL type.

    host, filename = _package_url(url)
    language = _language(lang_id)
    async with asyncio.timeout(FETCH_TIMEOUT):
        addresses = await _public_addresses(host)
        connector = aiohttp.TCPConnector(
            resolver=_PinnedResolver(host, addresses),
            family=socket.AF_INET,
            use_dns_cache=False,
            force_close=True,
            limit=1,
        )
        async with (
            aiohttp.ClientSession(
                connector=connector,
                trust_env=False,
                auto_decompress=False,
                timeout=aiohttp.ClientTimeout(total=FETCH_TIMEOUT),
            ) as client,
            client.get(
                URL(url, encoded=True).with_host(host),
                allow_redirects=False,
                headers={
                    "Accept-Encoding": "identity",
                    "Accept": "application/octet-stream",
                },
            ) as response,
        ):
            size, checksum = await _read_archive(response)
    return {
        "url": url,
        "lang_id": language,
        "filename": filename,
        "size": size,
        "md5": checksum,
        "compatibility": "unverified",
    }


async def _authorize(
    hass: HomeAssistant, call: ServiceCall, robots: tuple[Robot, ...]
) -> None:
    """Require an active HA administrator who can control this discovered robot."""
    from homeassistant.auth.permissions.const import (  # noqa: PLC0415
        POLICY_CONTROL,
    )

    user_id = call.context.user_id
    user = await hass.auth.async_get_user(user_id) if user_id else None
    entity_id = call.data["robot_entity_id"]
    if (
        user is None
        or not user.is_active
        or not user.is_admin
        or not user.permissions.check_entity(entity_id, POLICY_CONTROL)
    ):
        fail(
            "unauthorized",
            "Подготовить голосовой пакет может администратор с доступом к пылесосу.",
        )
    robot = next((item for item in robots if item.entity_id == entity_id), None)
    if robot is None or not robot.available:
        fail("robot_unavailable", "Выбранный пылесос сейчас недоступен.")
    if not hass.services.has_service("dreame_vacuum", "vacuum_install_voice_pack"):
        fail(
            "unsupported",
            "Интеграция этого пылесоса не предоставляет установку голосового пакета.",
        )


async def async_prepare_voice_pack(
    hass: HomeAssistant, call: ServiceCall, robots: tuple[Robot, ...]
) -> dict[str, Any]:
    """Return calculated package metadata; never call the robot installation service."""
    import aiohttp  # noqa: PLC0415 - HA owns this runtime dependency.

    try:
        await _authorize(hass, call, robots)
        _package_url(call.data["url"])
        _language(call.data["lang_id"])
        lock = hass.data.setdefault(LOCK_KEY, asyncio.Lock())
        if lock.locked():
            fail("busy", "Уже подготавливается голосовой пакет. Дождитесь результата.")
        async with lock:
            package = await fetch_package(call.data["url"], call.data["lang_id"])
    except PlanError as error:
        return {
            "ok": False,
            "status": "rejected",
            "code": error.code,
            "message": error.message,
            "package": None,
        }
    except (aiohttp.ClientError, TimeoutError, OSError):
        return {
            "ok": False,
            "status": "rejected",
            "code": "download_failed",
            "message": "Не удалось скачать пакет за 30 секунд. "
            "Проверьте прямую HTTPS-ссылку.",
            "package": None,
        }
    return {
        "ok": True,
        "status": "prepared",
        "package": package,
        "message": "Размер и контрольная сумма файла рассчитаны. "
        "Совместимость с прошивкой не подтверждена; установка еще не выполнялась.",
    }
