# Copyright (c) 2026 Ultra. All rights reserved.
"""One title/link input with immutable previews and explicit download actions."""

from __future__ import annotations

# Russian UI translations intentionally contain Cyrillic lookalikes.
# ruff: noqa: RUF001
import ipaddress
import json
import re
import secrets
import time
from dataclasses import dataclass
from http import HTTPStatus
from types import SimpleNamespace
from typing import Any
from urllib.parse import parse_qs, parse_qsl, urlencode, urlparse, urlsplit, urlunsplit

import aiohttp
import voluptuous as vol
from homeassistant.core import SupportsResponse
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import DOMAIN
from .transmission_snapshot import _coordinator, _playback_supported, creation_hash

MAX_INPUT = 8192
MAX_QUERY = 255
MAX_BYTES = 10 * 1024**3
PREVIEW_SECONDS = 900
PREVIEW_COUNT = 50
HASH = re.compile(r"[0-9a-f]{40}")
MESSAGES = {
    "video_category_busy": (
        "Загрузка уже идёт. После завершения выберите нужный тип и нажмите "
        "«Скачать» ещё раз: готовый файл не будет загружен повторно."
    ),
    "invalid_input": "Введите название или ссылку.",
    "input_too_long": "Ссылка слишком длинная.",
    "unsupported_url": "Поддерживаются ссылки HTTP, HTTPS и magnet.",
    "private_url": "Ссылки на локальные устройства не поддерживаются.",
    "invalid_magnet": "В magnet-ссылке нет корректного идентификатора раздачи.",
    "preview_expired": "Ссылка устарела. Подготовьте загрузку ещё раз.",
    "entry_mismatch": "Выбранный Transmission не связан с этой медиатекой.",
    "video_service_unavailable": "Сервис загрузки видео недоступен.",
    "video_dependency_missing": "Загрузчик видео ещё не установлен на медиасервере.",
    "unsupported_video": "На этой странице не найдено поддерживаемое видео.",
    "video_timeout": "Сайт не ответил за отведённое время.",
    "video_limit_exceeded": "Видео превышает лимит загрузки.",
    "disk_space_low": "На диске недостаточно свободного места.",
    "video_queue_full": "Очередь загрузок заполнена.",
    "video_preview_busy": (
        "Другая ссылка уже обрабатывается. Повторите через несколько секунд."
    ),
    "format_unavailable": "Выбранное качество больше недоступно. Обновите ссылку.",
    "drm_not_supported": "Это видео защищено DRM и не поддерживает загрузку.",
    "login_required": "Для этой ссылки нужен вход в RuTracker.",
    "access_denied": "RuTracker отклонил запрос. Проверьте вход в аккаунт.",
    "torrent_file_too_large": "Файл torrent превышает 512 КБ.",
    "invalid_torrent_file": "Ссылка не содержит корректный файл torrent.",
    "format_requires_other": "Откройте «Другие варианты» и выберите качество.",
    "series_without_episode": (
        "Для сериала нужны известные номера сезона и серии. Выберите "
        "«Видео» или «Фильм»."
    ),
    "media_disk_unavailable": "Диск медиатеки не подключён.",
    "media_disk_mismatch": "Папка загрузки находится не на диске медиатеки.",
    "video_capacity_unavailable": (
        "Не удалось проверить свободное место и очередь Transmission. Повторите позже."
    ),
    "video_previous_worker_active": (
        "Предыдущая загрузка ещё завершается. Повторите через минуту."
    ),
    "video_state_unreadable": "Не удалось прочитать сохранённую очередь загрузок.",
    "download_interrupted": (
        "Загрузка прервалась при перезапуске сервиса. Подготовьте "
        "ссылку и запустите снова."
    ),
    "video_download_failed": "Сайт не завершил загрузку. Подготовьте ссылку ещё раз.",
    "video_output_invalid": "Сайт не отдал корректный видеофайл.",
    "video_identity_changed": "Видео по ссылке изменилось. Подготовьте ссылку ещё раз.",
    "video_library_failed": (
        "Файл сохранён. Повторите «Скачать» для этой ссылки, чтобы "
        "снова добавить его в Kodi без повторной загрузки."
    ),
    "video_job_not_found": "Этой загрузки больше нет в очереди.",
    "invalid_output_directory": "Папка загрузки недоступна.",
    "unsupported_media_container": "Контейнер этого видео не поддерживается.",
    "runtime_network_disabled": "Не удалось запустить безопасный обработчик видео.",
    "external_downloader_disabled": (
        "Для этой ссылки нужен неподдерживаемый способ загрузки."
    ),
    "invalid_local_media_path": "Сайт вернул недопустимый путь видео.",
    "unsupported_network": "Сайт использует неподдерживаемый сетевой адрес.",
    "unsupported_subprocess": "Этот способ обработки видео не поддерживается.",
}


def normalize_labels(value: Any) -> list[str]:
    """Normalize optional labels without preserving placeholder text."""
    if not value:
        return []
    if isinstance(value, str):
        if value.strip() in {"unknown", "unavailable", "none", "None"}:
            return []
        return [part.strip() for part in value.split(",") if part.strip()]
    return [str(item).strip() for item in value if str(item).strip()]


def add_parameters(data: dict[str, Any], selection: dict[str, str]) -> dict[str, Any]:
    """Keep a new series paused until its controller selects a bounded batch."""
    creation_hash(selection["magnet"])
    params: dict[str, Any] = {
        "filename": selection["magnet"],
        "paused": bool(data["paused"]) or selection["media_type"] == "series",
    }
    if selection.get("_metainfo"):
        # Only the authenticated prepared-link path can supply these bounded,
        # already validated original bytes; the public add schema has no field.
        params.pop("filename")
        params["metainfo"] = selection["_metainfo"]
    download_dir = data.get("download_dir", "").strip()
    if download_dir in {"unknown", "unavailable", "none", "None"}:
        download_dir = ""
    if download_dir and not download_dir.startswith("/"):
        message = "download_dir must be an absolute path."
        raise ValueError(message)
    if download_dir:
        params["download_dir"] = download_dir
    labels = normalize_labels(data.get("labels"))
    if labels:
        params["labels"] = labels
    return params


def direct_topic_id(value: str) -> str:
    """Accept only an unambiguous direct link to the supported tracker topic."""
    try:
        parsed = urlparse(value)
        origin_ok = (
            parsed.scheme in {"http", "https"}
            and parsed.hostname in {"rutracker.org", "www.rutracker.org"}
            and not parsed.username
            and not parsed.password
            and parsed.port in {None, 443 if parsed.scheme == "https" else 80}
        )
        topics = parse_qs(parsed.query, keep_blank_values=True).get("t", [])
    except ValueError:
        return ""
    if not origin_ok or parsed.path not in {"/forum/viewtopic.php", "/forum/dl.php"}:
        return ""
    return topics[0] if len(topics) == 1 and re.fullmatch(r"[0-9]+", topics[0]) else ""


def topic_id_from_url(url: str) -> str:
    """Read the legacy topic identifier without changing search parsing."""
    match = re.search(r"[?&]t=(\d+)", url)
    return match.group(1) if match else ""


def topic_id_from_text(value: str) -> str:
    """Read the legacy topic identifier without changing search parsing."""
    match = re.search(r"/t/(\d+)", value)
    return match.group(1) if match else ""


class InputError(ValueError):
    """Expose only a typed, safe error code."""


def normalize_magnet(value: str) -> tuple[str, str]:
    """Accept reordered parameters and hex/base32 BTIH, then put XT first."""
    parsed = urlsplit(value)
    if (
        parsed.scheme.lower() != "magnet"
        or parsed.netloc
        or parsed.path
        or parsed.fragment
    ):
        message = "invalid_magnet"
        raise InputError(message)
    try:
        digest = creation_hash(value)
    except (ValueError, TypeError):
        message = "invalid_magnet"
        raise InputError(message) from None
    if not HASH.fullmatch(digest):
        message = "invalid_magnet"
        raise InputError(message)
    pairs = parse_qsl(parsed.query, keep_blank_values=True, max_num_fields=100)
    other = [(key, val) for key, val in pairs if key != "xt"]
    return "magnet:?xt=urn:btih:" + digest + (
        "&" + urlencode(other) if other else ""
    ), digest


def public_url(value: str) -> str:
    """Reject credentials, local literals and unsupported schemes before any I/O."""
    try:
        parsed = urlsplit(value)
        host = parsed.hostname
        if (
            parsed.scheme.lower() not in {"http", "https"}
            or not host
            or parsed.username is not None
            or parsed.password is not None
            or parsed.port not in {None, 80, 443}
            or re.search(r"[\x00-\x20\x7f\\]", value)
        ):
            message = "unsupported_url"
            raise InputError(message)
        host = host.encode("idna").decode("ascii").lower().rstrip(".")
        if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
            message = "private_url"
            raise InputError(message)
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            if "." not in host:
                message = "private_url"
                raise InputError(message) from None
        else:
            if not address.is_global:
                message = "private_url"
                raise InputError(message)
        netloc = f"[{host}]" if ":" in host else host
        if parsed.port:
            netloc += ":" + str(parsed.port)
        return urlunsplit(
            (parsed.scheme.lower(), netloc, parsed.path or "/", parsed.query, "")
        )
    except (ValueError, UnicodeError) as error:
        if isinstance(error, InputError):
            raise
        message = "unsupported_url"
        raise InputError(message) from None


def _classify_http_input(value: str) -> dict[str, str]:
    """Validate a public HTTP input and recognize the supported torrent forms."""
    url = public_url(value)
    parsed = urlsplit(url)
    query = parse_qs(parsed.query)
    if parsed.hostname in {"rutracker.org", "www.rutracker.org"}:
        topics = query.get("t", [])
        if (
            parsed.path not in {"/forum/viewtopic.php", "/forum/dl.php"}
            or len(topics) != 1
            or not re.fullmatch(r"[1-9][0-9]{0,11}", topics[0])
        ):
            message = "unsupported_url"
            raise InputError(message)
        return {"kind": "torrent", "topic_id": topics[0], "url": url}
    return {
        "kind": "torrent_file" if parsed.path.lower().endswith(".torrent") else "video",
        "url": url,
    }


def classify_input(value: Any) -> dict[str, str]:
    """Distinguish a title from an actual URL, never search an unsupported scheme."""
    if not isinstance(value, str) or not value.strip():
        message = "invalid_input"
        raise InputError(message)
    value = value.strip()
    if len(value) > MAX_INPUT:
        message = "input_too_long"
        raise InputError(message)
    if value.lower().startswith("magnet:"):
        magnet, digest = normalize_magnet(value)
        title = parse_qs(urlsplit(magnet).query).get("dn", [""])[0]
        return {
            "kind": "torrent",
            "magnet": magnet,
            "infohash": digest,
            "title": title[:500],
        }
    if re.match(
        r"(?i)^(?:www\.|(?:m\.|music\.)?youtube\.com/|youtu\.be/|rutracker\.org/)",
        value,
    ):
        value = "https://" + value
    if re.match(r"(?i)^https?://", value):
        return _classify_http_input(value)
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://", value) or value.startswith(("/", "\\")):
        message = "unsupported_url"
        raise InputError(message)
    if len(value) > MAX_QUERY or re.search(r"[\x00-\x1f\x7f]", value):
        message = "invalid_input"
        raise InputError(message)
    return {"kind": "search", "query": value}


def failure(code: str) -> dict:
    """Do not forward backend exceptions, credentials or arbitrary website text."""
    safe = (
        code if re.fullmatch(r"[a-z0-9_]{1,80}", code) else "video_service_unavailable"
    )
    return {
        "ok": False,
        "error_code": safe,
        "error": MESSAGES.get(safe, "Не удалось выполнить запрос."),
    }


@dataclass
class Callbacks:
    """Reuse the original generation owner and add lifecycle."""

    search: Any
    add: Any
    prepare_topic: Any


class UnifiedInput:
    """Bind every prepared download to the selected native connection."""

    def __init__(self, hass: Any, callbacks: Callbacks) -> None:
        """Retain the callbacks and bounded state owned by this instance."""
        self.hass = hass
        self.callbacks = callbacks
        self.previews: dict[str, dict] = {}

    def binding(self, call: Any) -> tuple[str, str]:
        """Verify that selected native, legacy add and bridge endpoints agree."""
        coordinator = _coordinator(call)
        native_url = getattr(coordinator.api, "url", "")
        from . import (  # noqa: PLC0415
            _media_bridge_connection,
        )

        _base, _token, mismatch = _media_bridge_connection(
            self.hass.data[DOMAIN]["config"]
        )
        if mismatch or not _playback_supported(self.hass, native_url):
            message = "entry_mismatch"
            raise InputError(message)
        return call.data["entry_id"], native_url

    def remember(self, binding: tuple[str, str], value: dict) -> str:
        """Keep a short-lived immutable selection bound to its native entry."""
        now = time.monotonic()
        self.previews = {
            key: row for key, row in self.previews.items() if row["expires"] > now
        }
        while len(self.previews) >= PREVIEW_COUNT:
            self.previews.pop(next(iter(self.previews)))
        ident = secrets.token_urlsafe(24)
        self.previews[ident] = {
            "binding": binding,
            "value": value,
            "expires": now + PREVIEW_SECONDS,
        }
        return ident

    def prepared(self, call: Any, kind: str) -> dict:
        """Reject expired or differently bound previews before any mutation."""
        binding = self.binding(call)
        row = self.previews.get(call.data["request_id"], {})
        if (
            row.get("binding") != binding
            or row.get("expires", 0) <= time.monotonic()
            or row.get("value", {}).get("kind") != kind
        ):
            message = "preview_expired"
            raise InputError(message)
        return row["value"]

    async def bridge(self, route: str, payload: dict | None = None) -> dict:
        """Call only the configured authenticated local video bridge."""
        cfg = self.hass.data[DOMAIN]["config"]
        from . import (  # noqa: PLC0415
            _media_bridge_connection,
        )

        base, token, error = _media_bridge_connection(cfg)
        if error:
            message = "entry_mismatch"
            raise InputError(message)
        session = async_get_clientsession(self.hass)
        try:
            async with session.post(
                base.rstrip("/") + "/media-downloads/" + route,
                json=payload or {},
                headers={"X-HA-Host-Token": token},
                timeout=aiohttp.ClientTimeout(total=38 if route == "prepare" else 10),
                allow_redirects=False,
            ) as response:
                raw = await response.content.read(1024 * 1024 + 1)
                status = response.status
        except (OSError, ValueError, TimeoutError, aiohttp.ClientError):
            message = "video_service_unavailable"
            raise InputError(message) from None
        if len(raw) > 1024 * 1024:
            message = "video_service_unavailable"
            raise InputError(message)
        try:
            result = json.loads(raw)
        except ValueError:
            message = "video_service_unavailable"
            raise InputError(message) from None
        if not isinstance(result, dict):
            message = "video_service_unavailable"
            raise InputError(message)
        if status != HTTPStatus.OK or result.get("ok") is not True:
            raise InputError(str(result.get("error", "video_service_unavailable")))
        return result

    async def resolve(self, call: Any) -> dict:
        """Prepare a link or search a title without starting a download."""
        binding = self.binding(call)
        parsed = classify_input(call.data["input"])
        kind = parsed["kind"]
        if kind == "search":
            from . import (  # noqa: PLC0415
                SEARCH_SCHEMA,
            )

            request = SimpleNamespace(
                hass=self.hass,
                data=SEARCH_SCHEMA(
                    {"query": parsed["query"], "media_type": call.data["media_type"]}
                ),
            )
            result = await self.callbacks.search(request)
            return {
                "ok": result.get("status") != "error"
                or bool(result.get("partial_results")),
                "kind": "search",
                **result,
            }
        if kind in {"torrent", "torrent_file"}:
            if kind == "torrent_file":
                result = await self.bridge(
                    "prepare", {"url": parsed["url"], "kind": "torrent"}
                )
                selection = await self.torrent_preview(
                    {
                        "magnet": "magnet:?xt=urn:btih:" + result["infohash"],
                        "title": result["title"],
                        "url": result["url"],
                    },
                    call.data["media_type"],
                )
                selection.update(
                    source_name="Файл torrent", _metainfo=result["metainfo"]
                )
            else:
                selection = await self.torrent_preview(parsed, call.data["media_type"])
            kind = "torrent"
            ident = self.remember(binding, {"kind": kind, "selection": selection})
            return {
                "ok": True,
                "kind": kind,
                "request_id": ident,
                "title": selection["title"] or "Magnet-ссылка",
                "url": selection["source_url"],
                "provider": selection["source_name"],
                "infohash": creation_hash(selection["magnet"]),
                "media_type": selection["media_type"],
                "message": "Нажмите «Скачать»."
                if selection.get("_metainfo")
                else (
                    "Нажмите «Скачать». Для magnet состав файлов появится "
                    "после получения метаданных."
                ),
            }
        result = await self.bridge(
            "prepare",
            {
                "url": parsed["url"],
                "max_size_bytes": call.data["max_size_bytes"],
                "prefer_1080p": call.data["prefer_1080p"],
                "media_type": call.data["media_type"],
            },
        )
        ident = self.remember(
            binding, {"kind": kind, "host_request_id": result["request_id"]}
        )
        return {**result, "kind": kind, "request_id": ident}

    async def torrent_preview(self, parsed: dict, kind: str) -> dict:
        """Retain source and media kind for the existing native add lifecycle."""
        selection = {
            "result_id": "",
            "topic_id": parsed.get("topic_id", ""),
            "magnet": parsed.get("magnet", ""),
            "title": parsed.get("title", ""),
            "media_type": kind if kind in {"movies", "series"} else "",
            "source_url": parsed.get("url", ""),
            "source_name": "Magnet",
        }
        if selection["topic_id"]:
            selection = await self.callbacks.prepare_topic(selection)
            selection["source_name"] = "RuTracker"
        elif not selection["media_type"]:
            from . import (  # noqa: PLC0415
                _looks_like_series,
            )

            if _looks_like_series(selection["title"]):
                selection["media_type"] = "series"
        return selection

    async def add_torrent(self, call: Any) -> dict:
        """Add exactly the validated preview on an explicit user action."""
        prepared = self.prepared(call, "torrent")
        data = {
            "paused": call.data.get("paused", False),
            "entry_id": call.data["entry_id"],
        }
        return await self.callbacks.add(
            SimpleNamespace(hass=self.hass, data=data), dict(prepared["selection"])
        )

    async def download(self, call: Any) -> dict:
        """Start the selected opaque quality and captured media category."""
        prepared = self.prepared(call, "video")
        return await self.bridge(
            "start",
            {
                "request_id": prepared["host_request_id"],
                "format_id": call.data["format_id"],
                "allow_other": call.data.get("allow_other", False),
                "media_type": call.data.get("media_type", "video"),
            },
        )

    async def jobs(self, call: Any) -> dict:
        """Return queue progress with safe translated failure messages."""
        self.binding(call)
        result = await self.bridge("list")
        for job in result.get("jobs", []):
            if job.get("error"):
                job["message"] = failure(str(job["error"]))["error"]
            if job.get("library_error"):
                job["library_error"] = failure(str(job["library_error"]))["error"]
        return result

    async def cancel(self, call: Any) -> dict:
        """Cancel only a selected known video job through the bound bridge."""
        self.binding(call)
        return await self.bridge("cancel", {"job_id": call.data["job_id"]})


def async_setup_unified_services(hass: Any, callbacks: Callbacks) -> None:
    """Register one stable contract shared by the top input and download cards."""
    handler = UnifiedInput(hass, callbacks)
    common = {vol.Required("entry_id"): cv.string}
    preview = {**common, vol.Required("request_id"): cv.string}
    services = {
        "resolve_input": (
            handler.resolve,
            {
                **common,
                vol.Required("input"): cv.string,
                vol.Optional("media_type", default="both"): vol.In(
                    ["both", "movies", "series"]
                ),
                vol.Optional("prefer_1080p", default=True): cv.boolean,
                vol.Optional("max_size_bytes", default=MAX_BYTES): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=MAX_BYTES)
                ),
            },
        ),
        "add_prepared_torrent": (
            handler.add_torrent,
            {
                **preview,
                vol.Optional("paused", default=False): cv.boolean,
            },
        ),
        "download_video": (
            handler.download,
            {
                **preview,
                vol.Required("format_id"): cv.string,
                vol.Optional("allow_other", default=False): cv.boolean,
                vol.Optional("media_type", default="video"): vol.In(
                    ["video", "movies", "series"]
                ),
            },
        ),
        "get_video_downloads": (handler.jobs, common),
        "cancel_video": (handler.cancel, {**common, vol.Required("job_id"): cv.string}),
    }
    for name, (function, schema) in services.items():

        async def dispatch(call: Any, function: Any = function) -> dict:
            try:
                return await function(call)
            except InputError as error:
                return failure(str(error))

        hass.services.async_register(
            DOMAIN,
            name,
            dispatch,
            schema=vol.Schema(schema),
            supports_response=SupportsResponse.ONLY,
        )
