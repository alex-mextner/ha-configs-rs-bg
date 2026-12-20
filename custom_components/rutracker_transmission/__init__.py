"""RuTracker.org search, login, and Transmission add services."""

from __future__ import annotations

import asyncio
import copy
import hashlib
import html
import json
import logging
import math
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime
from http import HTTPStatus
from pathlib import Path
from typing import Any
from urllib.parse import (
    ParseResult,
    urlencode,
    urljoin,
    urlparse,
)

import aiohttp
import voluptuous as vol
from homeassistant.const import CONF_HOST, CONF_PATH, CONF_PORT
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import discovery
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.typing import ConfigType

from . import unified_input as _unified_input
from .authentication import (
    SessionReadError,
    async_read_request_session,
    valid_cookie_header,
    valid_user_agent,
    write_auth_session,
)
from .const import (
    DEFAULT_COOKIES_FILE,
    DEFAULT_FEED_URL,
    DEFAULT_RUTRACKER_URL,
    DEFAULT_TEST_DOWNLOAD_DIR,
    DEFAULT_TRANSMISSION_HOST,
    DEFAULT_TRANSMISSION_PATH,
    DEFAULT_TRANSMISSION_PORT,
    DEFAULT_USER_AGENT,
    DOMAIN,
    FORUM_NAMES,
    MOVIE_FORUMS,
    SERIES_FORUMS,
    SERVICE_ADD,
    SERVICE_LOGIN,
    SERVICE_RETRY_SOURCE,
    SERVICE_SEARCH,
    SIGNAL_RESULTS_UPDATED,
    SIGNAL_SELECTION_UPDATED,
    SOURCE_NO_WRITE_ERRORS,
    SOURCE_RECOVERY_FIELDS,
)
from .piratebay import combined_search
from .transmission_snapshot import async_setup_snapshot_services, creation_hash
from .unified_input import Callbacks, InputError, async_setup_unified_services

_LOGGER = logging.getLogger(__name__)

_add_parameters = _unified_input.add_parameters
_labels = _unified_input.normalize_labels
_direct_topic_id = _unified_input.direct_topic_id
_topic_id_from_text = _unified_input.topic_id_from_text
_topic_id_from_url = _unified_input.topic_id_from_url

CONF_COOKIES_FILE = "cookies_file"
CONF_RUTRACKER_URL = "rutracker_url"
CONF_FEED_URL = "feed_url"
CONF_HOST_ACTIONS_TOKEN = "host_actions_token"
CONF_HOST_LOGIN_URL = "host_login_url"
CONF_MEDIA_BRIDGE_URL = "media_bridge_url"
CONF_MEDIA_BRIDGE_AUTH = "media_bridge_token"
CONF_TEST_DOWNLOAD_DIR = "test_download_dir"
CONF_USER_AGENT = "user_agent"
CONF_ENV_FILE = "env_file"

VERIFY_NONE = "none"
VERIFY_QUICK = "quick"
VERIFY_TRANSMISSION = "transmission"
SEARCH_TIMEOUT_SECONDS = 45
TOPIC_DETAILS_TIMEOUT_SECONDS = 18
MAX_DAEMON_EPOCH_LENGTH = 128


PREFERRED_MAX_BYTES = 10 * 1024**3
MOBILE_VIDEO_FORUM_ID = 287
_SEARCH_REQUEST_ID: ContextVar[int | None] = ContextVar(
    "rutracker_search_request", default=None
)
FALLBACK_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

CONFIG_SCHEMA = vol.Schema(
    {
        DOMAIN: vol.Schema(
            {
                vol.Optional(
                    CONF_RUTRACKER_URL, default=DEFAULT_RUTRACKER_URL
                ): cv.string,
                vol.Optional(CONF_FEED_URL, default=DEFAULT_FEED_URL): cv.string,
                vol.Optional(
                    CONF_COOKIES_FILE, default=DEFAULT_COOKIES_FILE
                ): cv.string,
                vol.Optional(CONF_USER_AGENT, default=DEFAULT_USER_AGENT): cv.string,
                vol.Optional(CONF_ENV_FILE, default="/config/.env"): cv.string,
                vol.Optional("piratebay_enabled", default=True): cv.boolean,
                vol.Optional(CONF_HOST_LOGIN_URL, default=""): cv.string,
                vol.Optional(CONF_HOST_ACTIONS_TOKEN, default=""): cv.string,
                vol.Optional(CONF_MEDIA_BRIDGE_URL, default=""): cv.string,
                vol.Optional(CONF_MEDIA_BRIDGE_AUTH, default=""): cv.string,
                vol.Optional(CONF_HOST, default=DEFAULT_TRANSMISSION_HOST): cv.string,
                vol.Optional(CONF_PORT, default=DEFAULT_TRANSMISSION_PORT): cv.port,
                vol.Optional(CONF_PATH, default=DEFAULT_TRANSMISSION_PATH): cv.string,
                vol.Optional(
                    CONF_TEST_DOWNLOAD_DIR, default=DEFAULT_TEST_DOWNLOAD_DIR
                ): cv.string,
            }
        )
    },
    extra=vol.ALLOW_EXTRA,
)

SEARCH_SCHEMA = vol.Schema(
    {
        vol.Required("query"): cv.string,
        vol.Optional("media_type", default="series"): vol.In(
            ["series", "movies", "both"]
        ),
        vol.Optional("max_results", default=8): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=30)
        ),
        vol.Optional("verify_mode", default=VERIFY_QUICK): vol.In(
            [VERIFY_NONE, VERIFY_QUICK, VERIFY_TRANSMISSION]
        ),
        vol.Optional("verify_limit", default=5): vol.All(
            vol.Coerce(int), vol.Range(min=0, max=20)
        ),
        vol.Optional("verify_timeout", default=25): vol.All(
            vol.Coerce(int), vol.Range(min=5, max=180)
        ),
        vol.Optional("min_seeders", default=1): vol.All(
            vol.Coerce(int), vol.Range(min=0)
        ),
        vol.Optional("forums"): vol.Any([vol.Coerce(int)], cv.string),
    }
)

ADD_SCHEMA = vol.Schema(
    {
        vol.Optional("result_id"): cv.string,
        vol.Optional("search_timestamp"): cv.string,
        vol.Optional("release_token"): cv.string,
        vol.Optional("topic_id"): cv.string,
        vol.Optional("magnet"): cv.string,
        vol.Optional("download_dir"): cv.string,
        vol.Optional("labels"): vol.Any([cv.string], cv.string),
        vol.Optional("paused", default=False): cv.boolean,
    }
)

SOURCE_RECOVERY_SCHEMA = vol.Schema({vol.Required("receipt"): dict})

LOGIN_SCHEMA = vol.Schema(
    {
        vol.Optional("username", default=""): cv.string,
        vol.Optional("password", default=""): cv.string,
        vol.Optional("method", default="auto"): vol.In(["auto", "http", "browser"]),
    }
)


class TrackerRequestError(RuntimeError):
    """A tracker failure with an observed status distinct from page classification."""

    def __init__(self, code: str, http_status: int | None = None) -> None:
        """Retain a safe failure code and only an actually observed HTTP status."""
        super().__init__(code)
        self.code = code
        self.http_status = http_status

    @classmethod
    def from_status(cls, status: int) -> TrackerRequestError:
        """Classify an actual HTTP response without inventing a transport status."""
        code = {401: "login_required", 403: "access_blocked", 429: "rate_limited"}.get(
            status, "tracker_unavailable"
        )
        return cls(code, status)


@dataclass(slots=True)
class Candidate:
    """One RuTracker.org search candidate."""

    topic_id: str
    title: str
    forum_id: int | None = None
    forum_name: str = ""
    url: str = ""
    size: str = ""
    seeders: int | None = None
    leechers: int | None = None
    updated: str = ""
    approved: bool | None = None
    magnet: str = ""
    source: str = ""
    score: float = 0.0
    downloadable: bool = True
    disabled_reason: str = ""
    media_type: str = ""
    detail_error: tuple[str, int | None] | None = None

    @property
    def result_id(self) -> str:
        return f"rt-{self.topic_id}"

    def as_dict(self, include_magnet: bool = False) -> dict[str, Any]:
        data: dict[str, Any] = {
            "id": self.result_id,
            "topic_id": self.topic_id,
            "release_token": self.release_token,
            "title": self.title,
            "forum_id": self.forum_id,
            "forum_name": self.for_name,
            "url": self.url,
            "size": self.size,
            "size_bytes": _size_bytes(self.size),
            "resolution": _resolution(self.title),
            "preferred": _preferred_quality(self),
            "media_type": self.media_type,
            "seeders": self.seeders,
            "leechers": self.leechers,
            "updated": self.updated,
            "approved": self.approved,
            "source": self.source,
            "score": round(self.score, 2),
            "downloadable": self.downloadable,
            "disabled_reason": self.disabled_reason,
        }
        if include_magnet:
            data["magnet"] = self.magnet
        return data

    @property
    def release_token(self) -> str:
        """Pin the displayed release without exposing its private magnet link."""
        identity = [self.topic_id, self.magnet, self.title, self.size]
        return hashlib.sha256(
            json.dumps(identity, ensure_ascii=False).encode()
        ).hexdigest()

    @property
    def for_name(self) -> str:
        if self.forum_name:
            return self.forum_name
        if self.forum_id is None:
            return ""
        return FORUM_NAMES.get(self.forum_id, f"Forum {self.forum_id}")


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up RuTracker.org Transmission services."""
    domain_config = dict(config.get(DOMAIN, {}))
    runtime = hass.data.setdefault(DOMAIN, {})
    runtime.update(
        {
            "config": domain_config,
            "last_response": {
                "query": "",
                "source": "",
                "searched_at": None,
                "status": "idle",
                "message": "",
                "progress_current": 0,
                "progress_total": 0,
                "selected_result_id": "",
                "results": [],
                "notes": [],
            },
            "cache": {},
            "selected_result_id": "",
            "transmission_session_id": "",
            "search_sequence": 0,
        }
    )

    await discovery.async_load_platform(hass, "sensor", DOMAIN, {}, config)
    await discovery.async_load_platform(hass, "select", DOMAIN, {}, config)

    async def handle_search(call: ServiceCall) -> dict[str, Any]:
        request_id = runtime["search_sequence"] = runtime.get("search_sequence", 0) + 1
        # Progress rows cannot resolve through the previous search generation.
        runtime["cache"] = {}
        runtime["selected_result_id"] = ""
        context_token = _SEARCH_REQUEST_ID.set(request_id)
        try:
            async with asyncio.timeout(SEARCH_TIMEOUT_SECONDS):
                response = await _handle_search(hass, call)
        except TimeoutError:
            response = _response(
                call.data["query"],
                "none",
                [],
                [],
                status="error",
                error_code="timeout",
                message="Поиск не завершился за 45 секунд. Повторите позже.",
            )
        except Exception as err:  # noqa: BLE001 - publish a terminal state, without credentials.
            _LOGGER.warning("RuTracker search failed: %s", type(err).__name__)
            response = _response(
                call.data["query"],
                "none",
                [],
                [],
                status="error",
                error_code="search_failed",
                message="Не удалось выполнить поиск. Повторите позже.",
            )
        finally:
            _SEARCH_REQUEST_ID.reset(context_token)
        cache = response.pop("_cache", {})
        if runtime["search_sequence"] == request_id:
            runtime["last_response"] = response
            runtime["cache"] = cache
            runtime["selected_result_id"] = _first_downloadable_id(
                response.get("results", []) + response.get("alternatives", [])
            )
            response["selected_result_id"] = runtime["selected_result_id"]
            async_dispatcher_send(hass, SIGNAL_RESULTS_UPDATED)
            async_dispatcher_send(hass, SIGNAL_SELECTION_UPDATED)
        else:
            response["superseded"] = True
        return response

    async def handle_add(call: ServiceCall) -> dict[str, Any]:
        return await _handle_add(hass, call)

    async def handle_source_retry(call: ServiceCall) -> dict[str, Any]:
        return await _handle_source_retry(hass, call)

    async def handle_login(call: ServiceCall) -> dict[str, Any]:
        return await _handle_login(hass, call)

    hass.services.async_register(
        DOMAIN,
        SERVICE_SEARCH,
        handle_search,
        schema=SEARCH_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_ADD,
        handle_add,
        schema=ADD_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_RETRY_SOURCE,
        handle_source_retry,
        schema=SOURCE_RECOVERY_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_LOGIN,
        handle_login,
        schema=LOGIN_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
    async_setup_snapshot_services(hass)

    async def prepare_topic(selection: dict) -> dict:
        try:
            await _fetch_add_selection(hass, async_get_clientsession(hass), selection)
        except TrackerRequestError as error:
            raise InputError(error.code) from None
        return selection

    async def add_prepared(call: ServiceCall, selection: dict) -> dict:
        return await _handle_add(hass, call, selection_override=selection)

    async_setup_unified_services(
        hass, Callbacks(handle_search, add_prepared, prepare_topic)
    )
    return True


async def _handle_search(hass: HomeAssistant, call: ServiceCall) -> dict[str, Any]:
    """Search enabled providers without sharing credentials between origins."""
    if (
        hass.data[DOMAIN]["config"].get("piratebay_enabled", False)
        and call.data["verify_mode"] != VERIFY_TRANSMISSION
    ):
        return await combined_search(
            hass, call, _handle_rutracker_search, async_get_clientsession(hass)
        )
    return await _handle_rutracker_search(hass, call)


async def _handle_rutracker_search(
    hass: HomeAssistant, call: ServiceCall
) -> dict[str, Any]:
    query = call.data["query"].strip()
    if call.data["verify_mode"] == VERIFY_TRANSMISSION:
        return _response(
            query,
            "none",
            [],
            [],
            status="error",
            error_code="verification_mode_disabled",
            message="Проверка тестовыми загрузками отключена. Выберите quick или none.",
        )
    tokens = _tokens(query)
    if not tokens:
        return _response(
            query,
            "none",
            [],
            [],
            status="error",
            error_code="empty_query",
            message="Введите название.",
        )

    cfg = hass.data[DOMAIN]["config"]
    session = async_get_clientsession(hass)
    notes: list[str] = []
    _publish_progress(
        hass, query, "running", "Ищу раздачи...", results=[], alternatives=[], notes=[]
    )

    try:
        cfg, cookie_header = await async_read_request_session(hass, cfg)
    except SessionReadError:
        return _search_error_response(query, TrackerRequestError("login_required"))
    if not cookie_header:
        return _response(
            query,
            "none",
            [],
            [],
            status="error",
            error_code="login_required",
            message="Сессия RuTracker не сохранена. Выполните вход и повторите поиск.",
        )

    try:
        candidates = await _collect_search_candidates(
            session, cfg, call.data, cookie_header
        )
    except Exception as err:  # noqa: BLE001 - one terminal failure, without retrying other forums.
        return _search_error_response(query, err)

    preferred, alternatives = _select_search_variants(candidates, tokens, call.data)
    selected = preferred + alternatives
    _publish_progress(
        hass,
        query,
        "running",
        "Проверяю ссылки на раздачи...",
        source="tracker",
        results=[item.as_dict() for item in preferred],
        alternatives=[item.as_dict() for item in alternatives],
        notes=notes,
        progress_total=len(selected),
    )
    details_failure: TrackerRequestError | None = None
    try:
        async with asyncio.timeout(TOPIC_DETAILS_TIMEOUT_SECONDS):
            await _fetch_topic_details(
                session,
                cfg,
                selected,
                int(call.data["min_seeders"]),
                notes,
                cookie_header,
            )
    except TimeoutError:
        details_failure = _observed_detail_failure(selected)
        if not _keep_partial_details(selected, notes):
            return _search_error_response(
                query, details_failure or TrackerRequestError("timeout")
            )
    except TrackerRequestError as error:
        details_failure = error

    # Search never creates torrents or contacts the swarm.
    return _search_details_response(
        call.data, preferred, alternatives, notes, details_failure
    )


def _search_details_response(
    data: dict[str, Any],
    preferred: list[Candidate],
    alternatives: list[Candidate],
    notes: list[str],
    failure: TrackerRequestError | None,
) -> dict[str, Any]:
    """Retain usable partial rows without hiding a typed detail access failure."""
    selected = preferred + alternatives
    if data["verify_mode"] == VERIFY_QUICK:
        _quick_verify(selected, int(data["min_seeders"]))
    if failure is not None and not any(item.magnet for item in selected):
        return _search_error_response(data["query"].strip(), failure)
    response = _search_success_response(data, preferred, alternatives, notes)
    if failure is not None:
        response["partial_results"] = any(
            item.magnet and item.downloadable for item in selected
        )
        error_response = _search_error_response(data["query"].strip(), failure)
        for key in ("status", "error_code", "message", "http_status"):
            if key in error_response:
                response[key] = error_response[key]
        _append_note_once(notes, error_response["message"])
    return response


async def _collect_search_candidates(
    session: aiohttp.ClientSession,
    cfg: dict[str, Any],
    data: dict[str, Any],
    cookie_header: str,
) -> list[Candidate]:
    """Use the requested title forums once and retain the first row for each topic."""
    # Recent Atom updates cannot replace global title search or an access failure.
    forums = (
        _forum_ids(data.get("forums"), data["media_type"])
        if data.get("forums")
        else [None]
    )
    candidates: list[Candidate] = []
    seen: set[str] = set()
    for forum_id in forums:
        found = await _search_tracker_page(
            session, cfg, data["query"].strip(), forum_id, cookie_header
        )
        for item in found:
            if item.topic_id not in seen:
                seen.add(item.topic_id)
                candidates.append(item)
    return candidates


def _select_search_variants(
    candidates: list[Candidate], tokens: list[str], data: dict[str, Any]
) -> tuple[list[Candidate], list[Candidate]]:
    """Rank supported media, then apply each quality partition's result limit."""
    candidates = [
        item
        for item in candidates
        if _looks_like_requested_media(item, data["media_type"])
    ]
    for item in candidates:
        item.score = _score(item, tokens)
        item.media_type = _candidate_media_type(item)
    candidates.sort(key=lambda item: item.score, reverse=True)
    maximum = data["max_results"]
    preferred = [item for item in candidates if _preferred_quality(item)][:maximum]
    alternatives = [item for item in candidates if not _preferred_quality(item)][
        :maximum
    ]
    return preferred, alternatives


def _keep_partial_details(selected: list[Candidate], notes: list[str]) -> bool:
    """Keep usable links after the shared detail budget expires."""
    if selected and not any(item.magnet for item in selected):
        return False
    notes.append("Часть ссылок не успела загрузиться. Доступные результаты сохранены.")
    for item in selected:
        if not item.magnet:
            item.downloadable = False
            if not item.disabled_reason:
                item.disabled_reason = "Не удалось получить ссылку за отведённое время."
    return True


def _search_success_response(
    data: dict[str, Any],
    preferred: list[Candidate],
    alternatives: list[Candidate],
    notes: list[str],
) -> dict[str, Any]:
    """Publish both displayed lists and their identical private release cache."""
    selected = preferred + alternatives
    results = [item.as_dict() for item in preferred]
    others = [item.as_dict() for item in alternatives]
    message = f"1080p до 10 ГБ: {len(results)}. Другие варианты: {len(others)}."
    if not selected:
        message = "По этому названию ничего не найдено."
    response = _response(
        data["query"].strip(),
        "tracker",
        results,
        notes,
        message=message,
        alternatives=others,
        selected_result_id=_first_downloadable_id(results + others),
        media_type=data["media_type"],
    )
    response["_cache"] = {
        item.result_id: item.as_dict(include_magnet=True) for item in selected
    }
    return response


def _tracker_error(error: Exception) -> TrackerRequestError:
    """Share stable error classification between request control and presentation."""
    if isinstance(error, TrackerRequestError):
        return error
    if isinstance(error, TimeoutError):
        return TrackerRequestError("timeout")
    return TrackerRequestError("tracker_unavailable")


def _tracker_error_message(error: TrackerRequestError) -> str:
    """Describe page challenges without pretending to have observed HTTP 403."""
    messages = {
        "access_blocked": "RuTracker отклонил запрос. Сохранённые данные входа не удалены.",
        "challenge_required": "RuTracker требует проверку доступа. Сохранённые данные входа не удалены.",
        "login_required": "RuTracker не подтвердил вход. Выполните вход и повторите поиск.",
        "rate_limited": "RuTracker временно ограничил запросы. Повторите позже.",
        "timeout": "RuTracker не ответил вовремя. Повторите позже.",
        "tracker_unavailable": "RuTracker сейчас недоступен. Повторите позже.",
    }
    message = messages.get(error.code, messages["tracker_unavailable"])
    return (
        f"{message} HTTP {error.http_status}."
        if error.http_status is not None
        else message
    )


def _search_error_response(query: str, error: Exception) -> dict[str, Any]:
    failure = _tracker_error(error)
    response = _response(
        query,
        "tracker",
        [],
        [],
        status="error",
        error_code=failure.code,
        message=_tracker_error_message(failure),
    )
    if failure.http_status is not None:
        response["http_status"] = failure.http_status
    return response


def _source_creation_lock(
    hass: HomeAssistant, binding: dict[str, str], magnet: str
) -> asyncio.Lock:
    """Serialize equivalent infohash encodings on the captured daemon."""
    digest = creation_hash(magnet)
    key = _source_recovery_key(binding, digest)
    locks = hass.data[DOMAIN].setdefault("source_creation_locks", {})
    return locks.setdefault(key, asyncio.Lock())


async def _fetch_selected_topic(
    hass: HomeAssistant, session: aiohttp.ClientSession, selection: dict
) -> dict | None:
    """Resolve a selected topic while retaining the existing typed failure response."""
    if selection["topic_id"] and not selection["magnet"]:
        try:
            await _fetch_add_selection(hass, session, selection)
        except TrackerRequestError as error:
            return {
                "ok": False,
                "error_code": error.code,
                "error": _tracker_error_message(error),
            }
    return None


async def _handle_add(
    hass: HomeAssistant, call: ServiceCall, *, selection_override: dict | None = None
) -> dict[str, Any]:
    cfg = hass.data[DOMAIN]["config"]
    selection = (
        selection_override
        if selection_override is not None
        else _resolve_add_selection(hass, call.data)
    )
    if "error" in selection:
        return {"ok": False, **selection}
    session = async_get_clientsession(hass)
    fetch_error = await _fetch_selected_topic(hass, session, selection)
    if fetch_error:
        return fetch_error
    identity = {key: selection[key] for key in ("result_id", "topic_id")}
    if not selection["magnet"].startswith("magnet:?xt=urn:btih:"):
        return {
            "ok": False,
            "error": "No magnet link is available for the selected result.",
            **identity,
        }
    requested_paused = bool(call.data["paused"])
    try:
        params = _add_parameters(call.data, selection)
    except ValueError as error:
        return {"ok": False, "error": str(error), **identity}
    source_binding = _source_recovery_binding(hass.data[DOMAIN]["config"])
    async with _source_creation_lock(hass, source_binding, selection["magnet"]):
        creation_context: dict[str, Any] = (
            await _prepare_creation_context(hass, session)
            if selection["media_type"] == "series"
            else {}
        )
        payload = _rpc_payload(
            await _transmission_rpc(hass, session, "torrent_add", params)
        )
        added = payload.get("torrent_added") or payload.get("torrent-added")
        duplicate = payload.get("torrent_duplicate") or payload.get("torrent-duplicate")
        torrent = added or duplicate
        if not isinstance(torrent, dict):
            return {
                "ok": False,
                "error": "Transmission не подтвердил добавление раздачи.",
            }
        instance = _creation_instance(torrent, creation_context) if added else None
        source = _added_source(cfg, selection, torrent, bool(added), requested_paused)
        receipt = _retain_created_source_recovery(
            hass, source_binding, source, instance
        )
    response = {
        "ok": True,
        **identity,
        "title": selection["title"],
        "transmission": payload,
    }
    if source:
        queue = await _record_created_source(hass, session, source, receipt)
        response.update(
            _source_registration_feedback(
                queue, source, requested_paused=requested_paused
            )
        )
        _add_source_recovery(
            hass,
            response,
            source_binding,
            source["hash"],
            instance=instance,
        )
    return response


def _resolve_add_selection(hass: HomeAssistant, data: dict[str, Any]) -> dict[str, str]:
    """Resolve explicit input or the selected cached release without guessing its type."""
    selection = {
        key: data.get(key, "").strip() for key in ("result_id", "topic_id", "magnet")
    }
    selection.update(title="", media_type="", source_url="", source_name="")
    if not any(selection.values()):
        selection["result_id"] = str(
            hass.data[DOMAIN].get("selected_result_id") or ""
        ).strip()
    runtime = hass.data[DOMAIN]
    if not _captured_selection_is_current(runtime, data, selection["result_id"]):
        return {
            "error_code": "stale_selection",
            "error": "Результаты поиска изменились. Выберите раздачу снова.",
        }
    if selection["result_id"]:
        return _cached_add_selection(runtime.get("cache", {}), selection)
    if not selection["topic_id"]:
        topic_id = _direct_topic_id(selection["magnet"])
        if topic_id:
            selection.update(topic_id=topic_id, magnet="")
    return selection


def _search_results_ready(response: dict[str, Any]) -> bool:
    """Admit completed results or explicitly usable rows from a partial error."""
    return response.get("status") == "done" or (
        response.get("status") == "error" and response.get("partial_results") is True
    )


def _captured_selection_is_current(
    runtime: dict[str, Any], data: dict[str, Any], result_id: str
) -> bool:
    """Validate a displayed release before the add handler performs its first await."""
    timestamp = data.get("search_timestamp", "").strip()
    release_token = data.get("release_token", "").strip()
    if not timestamp and not release_token:
        return True
    current = runtime.get("last_response", {})
    item = runtime.get("cache", {}).get(result_id, {})
    return bool(
        timestamp
        and release_token
        and _search_results_ready(current)
        and current.get("searched_at") == timestamp
        and item.get("release_token") == release_token
    )


def _cached_add_selection(
    cache: dict[str, Any], selection: dict[str, str]
) -> dict[str, str]:
    """Retain cache metadata and reject a disabled or expired selection."""
    result_id = selection["result_id"]
    item = cache.get(result_id)
    if not item:
        return {"error": f"Unknown result_id: {result_id}"}
    if item.get("downloadable") is False:
        return {
            "error": f"Selected result is disabled: {item.get('disabled_reason') or 'not downloadable'}",
            "result_id": result_id,
            "topic_id": str(item.get("topic_id") or selection["topic_id"]),
        }
    return {key: str(item.get(key) or value) for key, value in selection.items()}


async def _fetch_add_selection(
    hass: HomeAssistant, session: aiohttp.ClientSession, selection: dict[str, str]
) -> None:
    """Fetch a direct topic's title and magnet, preserving unknown media types."""
    try:
        cfg, cookie_header = await async_read_request_session(
            hass, hass.data[DOMAIN]["config"]
        )
    except SessionReadError:
        raise TrackerRequestError("login_required") from None
    topic_id = selection["topic_id"]
    candidate = Candidate(
        topic_id=topic_id,
        title=selection["title"] or f"RuTracker.org topic {topic_id}",
        url=f"{cfg[CONF_RUTRACKER_URL].rstrip('/')}/viewtopic.php?t={topic_id}",
    )
    await _fetch_topic_details(
        session,
        cfg,
        [candidate],
        min_seeders=0,
        notes=[],
        cookie_header=cookie_header,
    )
    selection.update(magnet=candidate.magnet, title=candidate.title)
    selection["media_type"] = _candidate_media_type(candidate)




def _added_source(
    cfg: dict[str, Any],
    selection: dict[str, str],
    torrent: dict[str, Any],
    added: bool,
    requested_paused: bool,
) -> dict[str, Any]:
    """Build provenance; only newly created series opt into managed selection."""
    topic_id = selection["topic_id"]
    torrent_hash = str(torrent.get("hash_string") or torrent.get("hashString") or "")
    if not torrent_hash or not (topic_id or selection.get("source_name")):
        return {}
    source = {
        "hash": torrent_hash,
        "source_url": (
            f"{cfg.get('rutracker_url', DEFAULT_RUTRACKER_URL).rstrip('/')}"
            f"/viewtopic.php?t={topic_id}"
            if topic_id
            else selection.get("source_url", "")
        ),
        "source_name": "RuTracker"
        if topic_id
        else selection.get("source_name", "Magnet"),
        "title": selection["title"] or str(torrent.get("name") or ""),
    }
    media_type = selection["media_type"]
    if media_type in {"movies", "series"}:
        source["media_type"] = media_type
    if media_type == "series" and added:
        source.update(managed_queue=True, start_after_setup=not requested_paused)
    return source


def _media_queue_warning(
    queue: dict[str, Any], new_series: bool, requested_paused: bool
) -> str:
    if not queue.get("ok"):
        if queue.get("error") == "source_registration_busy":
            return (
                "Медиатека занята. Раздача добавлена; настройка очереди не выполнена."
            )
        return (
            "Раздача добавлена на паузе: не удалось настроить очередь сериала."
            if new_series
            else "Раздача добавлена, но источник пока не сохранён в медиатеке."
        )
    if not new_series:
        return ""
    status = queue.get("queue_status") or queue.get("status")
    if isinstance(queue.get("queue"), dict):
        status = queue["queue"].get("status") or status
    if status in {"setup_pending", "metadata_pending"}:
        return (
            "Очередь первых 10 серий настраивается. Раздача останется на паузе."
            if requested_paused
            else "Очередь первых 10 серий настраивается. Загрузка начнётся после подготовки."
        )
    if status in {"awaiting_metadata", "metadata_timeout", "interrupted"}:
        return "Сериал добавлен на паузе. Для выбора первых 10 серий нужны метаданные раздачи."
    return ""


def _source_registration_feedback(
    queue: dict[str, Any], source: dict[str, Any], *, requested_paused: bool
) -> dict[str, Any]:
    """Report source setup separately from the successful native add."""
    result: dict[str, Any] = {"media_source": queue}
    warning = _media_queue_warning(
        queue, source.get("managed_queue", False), requested_paused
    )
    if warning:
        result["warning"] = warning
    return result


async def _record_created_source(
    hass: HomeAssistant,
    session: aiohttp.ClientSession,
    source: dict[str, Any],
    receipt: dict[str, Any],
) -> dict[str, Any]:
    """Bind new series intent to its creation reply while preserving provenance."""
    if not source.get("managed_queue"):
        return await _record_media_source(hass, session, source)
    if receipt:
        return await _attempt_source_registration(hass, session, receipt)
    provenance = {
        key: value
        for key, value in source.items()
        if key not in {"managed_queue", "start_after_setup"}
    }
    recorded = await _record_media_source(hass, session, provenance)
    return {
        "ok": False,
        "error": "creation_instance_unavailable",
        "provenance_recorded": recorded.get("ok") is True,
    }


def _media_bridge_origin(base: str) -> ParseResult | None:
    """Accept an explicit origin without embedded credentials or URL suffixes."""
    try:
        origin = urlparse(base)
        if (
            origin.scheme not in {"http", "https"}
            or not origin.hostname
            or origin.username is not None
            or origin.password is not None
            or origin.path not in {"", "/"}
            or origin.params
            or origin.query
            or origin.fragment
        ):
            return None
    except ValueError:
        return None
    return origin


def _media_bridge_connection(
    cfg: dict[str, Any],
) -> tuple[str, str, str]:
    """Keep media operations on the explicitly configured local daemon host."""
    base = str(cfg.get(CONF_MEDIA_BRIDGE_URL) or "")
    token = str(cfg.get(CONF_MEDIA_BRIDGE_AUTH) or "")
    if not base or not token:
        return "", "", "media_bridge_not_configured"
    origin = _media_bridge_origin(base)
    if origin is None:
        return "", "", "media_bridge_url_invalid"
    if (
        origin.hostname != str(cfg.get(CONF_HOST, "")).lower()
        or cfg.get(CONF_PORT) != DEFAULT_TRANSMISSION_PORT
        or cfg.get(CONF_PATH) != DEFAULT_TRANSMISSION_PATH
    ):
        return "", "", "media_bridge_daemon_mismatch"
    return base, token, ""


def _valid_creation_epoch(value: Any) -> str:
    """Validate the nonsecret process identity returned before torrent creation."""
    if not isinstance(value, str) or len(value) > MAX_DAEMON_EPOCH_LENGTH:
        return ""
    pattern = (
        r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
        r":[1-9][0-9]*:[0-9]+"
    )
    return value if re.fullmatch(pattern, value) else ""


async def _prepare_creation_context(
    hass: HomeAssistant, session: aiohttp.ClientSession
) -> dict[str, str]:
    """Observe the configured daemon before adding, without granting queue intent."""
    base, token, error = _media_bridge_connection(hass.data[DOMAIN]["config"])
    if error:
        return {}
    try:
        async with session.get(
            urljoin(base, "/transmission/instance"),
            headers={"X-HA-Host-Token": token},
            timeout=aiohttp.ClientTimeout(total=3),
            allow_redirects=False,
        ) as response:
            if response.status != HTTPStatus.OK:
                return {}
            data = await response.json()
            if not isinstance(data, dict) or data.get("ok") is not True:
                return {}
            epoch = _valid_creation_epoch(data.get("daemon_epoch"))
            return {"daemon_epoch": epoch} if epoch else {}
    except Exception as error:  # noqa: BLE001 - absent proof must leave a new series paused.
        _LOGGER.warning("Could not verify creation instance: %s", type(error).__name__)
        return {}


def _creation_instance(
    torrent: dict[str, Any], creation_context: dict[str, str]
) -> dict[str, Any]:
    """Pair the successful native ID with the retained pre-add daemon identity."""
    native_id = torrent.get("id")
    epoch = _valid_creation_epoch(creation_context.get("daemon_epoch"))
    if type(native_id) is not int or native_id < 0 or not epoch:
        return {}
    return {"id": native_id, "daemon_epoch": epoch}


async def _record_media_source(
    hass: HomeAssistant, session: aiohttp.ClientSession, source: dict[str, Any]
) -> dict[str, Any]:
    """Retain provenance and hand explicit new series to the queue controller."""
    cfg = hass.data[DOMAIN]["config"]
    base, token, error = _media_bridge_connection(cfg)
    if error:
        return {"ok": False, "error": error}
    try:
        async with session.post(
            urljoin(base, "/kodi/media-source"),
            json=source,
            headers={"X-HA-Host-Token": token},
            timeout=aiohttp.ClientTimeout(total=8),
            allow_redirects=False,
        ) as response:
            if response.status == HTTPStatus.CONFLICT:
                data = await response.json()
                if (
                    isinstance(data, dict)
                    and data.get("ok") is False
                    and data.get("error") in SOURCE_NO_WRITE_ERRORS
                ):
                    return {
                        "ok": False,
                        "error": data["error"],
                        "retryable": True,
                    }
            if response.status >= HTTPStatus.MULTIPLE_CHOICES:
                return {"ok": False, "error": f"media_bridge_http_{response.status}"}
            data = await response.json()
            return (
                {**data, "retryable": False}
                if isinstance(data, dict)
                else {"ok": False, "error": "invalid_media_bridge_response"}
            )
    except Exception as err:  # noqa: BLE001 - download success must not be reported as failure.
        _LOGGER.warning("Could not record torrent provenance: %s", type(err).__name__)
        return {"ok": False, "error": "media_bridge_unavailable"}


def _source_recovery_binding(cfg: dict[str, Any]) -> dict[str, str]:
    """Pin both original endpoints without copying credentials into a receipt."""
    base, _token, error = _media_bridge_connection(cfg)
    if error:
        return {}
    return {
        "transmission_url": f"http://{cfg[CONF_HOST]}:{cfg[CONF_PORT]}{cfg[CONF_PATH]}",
        "media_bridge_url": base.rstrip("/"),
    }


def _source_recovery_key(
    binding: dict[str, str],
    digest: str,
    instance: dict[str, Any] | None = None,
) -> str:
    """Keep each original creation witness separate on its configured daemon."""
    return json.dumps([binding, digest.lower(), instance], sort_keys=True)


def _source_recovery_records(hass: HomeAssistant) -> dict[str, Any]:
    """Retain pending original receipts without a storage migration."""
    return hass.data[DOMAIN].setdefault("source_registration_recoveries", {})


def _source_recovery_receipt_key(receipt: dict[str, Any]) -> str:
    """Use the original creation witness consistently for record lookups."""
    source = receipt["source"]
    return _source_recovery_key(
        receipt["binding"], source["hash"], source["creation_instance"]
    )


def _source_recovery_current_keys(hass: HomeAssistant) -> dict[str, str]:
    """Remember the latest confirmed add without discarding prior attempts."""
    return hass.data[DOMAIN].setdefault("source_registration_current", {})


def _source_recovery_is_current(hass: HomeAssistant, receipt: dict[str, Any]) -> bool:
    """Reject a superseded creation without adopting a replacement witness."""
    source = receipt["source"]
    return _source_recovery_current_keys(hass).get(
        _source_recovery_key(receipt["binding"], source["hash"])
    ) == _source_recovery_receipt_key(receipt)


def _recovery_source_valid(source: Any) -> bool:
    """Accept only the original public series payload and its typed add witness."""
    if not isinstance(source, dict) or set(source) != SOURCE_RECOVERY_FIELDS:
        return False
    if any(
        not isinstance(source[key], str)
        for key in ("hash", "source_url", "source_name", "title")
    ):
        return False
    if not re.fullmatch(r"[0-9a-fA-F]{40}", source["hash"]):
        return False
    if source["media_type"] != "series" or source["managed_queue"] is not True:
        return False
    if type(source["start_after_setup"]) is not bool:
        return False
    proof = source["creation_instance"]
    return (
        isinstance(proof, dict)
        and bool(proof)
        and proof == _creation_instance(proof, proof)
    )


def _validated_source_recovery(value: Any) -> dict[str, Any] | None:
    """Validate a returned receipt without deriving new creation authority."""
    if not isinstance(value, dict) or set(value) != {"version", "binding", "source"}:
        return None
    if type(value["version"]) is not int or value["version"] != 1:
        return None
    binding = value["binding"]
    if not isinstance(binding, dict) or set(binding) != {
        "transmission_url",
        "media_bridge_url",
    }:
        return None
    if not all(isinstance(url, str) and url for url in binding.values()):
        return None
    return copy.deepcopy(value) if _recovery_source_valid(value["source"]) else None


def _source_recovery_feedback(
    record: dict[str, Any], *, current: bool = True
) -> dict[str, Any]:
    """Keep partial download success separate from queue registration status."""
    pending = current and record["state"] == "pending"
    result = {
        "source_recovery": copy.deepcopy(record["receipt"]),
        "source_recovery_retryable": pending,
        "warning": (
            "Раздача добавлена. Настройка очереди не завершена; "
            "нажмите «Повторить настройку очереди»."
            if pending
            else "Раздача добавлена; результат настройки очереди не подтверждён. "
            "Проверьте очередь перед повтором."
        ),
    }
    if not current:
        result["warning"] = (
            "Подтверждение относится к предыдущему добавлению этой раздачи. "
            "Новая раздача имеет отдельную настройку очереди."
        )
    return result


def _add_source_recovery(
    hass: HomeAssistant,
    response: dict[str, Any],
    binding: dict[str, str],
    digest: str,
    *,
    instance: dict[str, Any] | None = None,
) -> None:
    """Return the caller's receipt or the latest confirmed add for a duplicate."""
    key = (
        _source_recovery_key(binding, digest, instance)
        if instance is not None
        else _source_recovery_current_keys(hass).get(
            _source_recovery_key(binding, digest)
        )
    )
    record = _source_recovery_records(hass).get(key)
    if record and record["state"] != "complete":
        response.update(
            _source_recovery_feedback(
                record, current=_source_recovery_is_current(hass, record["receipt"])
            )
        )


def _retain_created_source_recovery(
    hass: HomeAssistant,
    binding: dict[str, str],
    source: dict[str, Any],
    instance: dict[str, Any] | None,
) -> dict[str, Any]:
    """Retain native creations in their serialized acceptance order."""
    if not source.get("managed_queue") or not instance:
        return {}
    receipt = {
        "version": 1,
        "binding": binding,
        "source": {**source, "creation_instance": instance},
    }
    key = _source_recovery_receipt_key(receipt)
    records = _source_recovery_records(hass)
    if key in records:
        return receipt
    records[key] = {"receipt": copy.deepcopy(receipt), "state": "pending"}
    current = _source_recovery_current_keys(hass)
    scope = _source_recovery_key(receipt["binding"], source["hash"])
    current[scope] = key
    return receipt


def _source_recovery_attempt_status(
    hass: HomeAssistant, receipt: dict[str, Any], record: dict[str, Any]
) -> dict[str, Any] | None:
    """Resolve a retained attempt without mutating its creation authority."""
    if record["receipt"] != receipt:
        return {"ok": False, "error": "source_recovery_mismatch"}
    if not _source_recovery_is_current(hass, receipt):
        return {"ok": False, "error": "source_registration_superseded"}
    if record["state"] == "complete":
        return {"ok": True, "already_registered": True}
    if record["state"] != "pending":
        return {"ok": False, "error": "source_registration_" + record["state"]}
    return None


async def _attempt_source_registration(
    hass: HomeAssistant, session: aiohttp.ClientSession, receipt: dict[str, Any]
) -> dict[str, Any]:
    """Make one explicit handoff and retain ambiguity without an automatic replay."""
    if receipt["binding"] != _source_recovery_binding(hass.data[DOMAIN]["config"]):
        return {"ok": False, "error": "source_registration_target_changed"}
    record = _source_recovery_records(hass)[_source_recovery_receipt_key(receipt)]
    decision = _source_recovery_attempt_status(hass, receipt, record)
    if decision is not None:
        return decision
    record["state"] = "inflight"
    try:
        result = await _record_media_source(hass, session, receipt["source"])
    except asyncio.CancelledError:
        record["state"] = "uncertain"
        raise
    if result.get("ok") is True:
        record["state"] = "complete"
    elif result.get("retryable") is True:
        record["state"] = "pending"
    else:
        record["state"] = "uncertain"
    if not _source_recovery_is_current(hass, receipt):
        return {"ok": False, "error": "source_registration_superseded"}
    return result


async def _handle_source_retry(
    hass: HomeAssistant, call: ServiceCall
) -> dict[str, Any]:
    """Retry only the returned original source receipt, never torrent creation."""
    receipt = _validated_source_recovery(call.data.get("receipt"))
    if receipt is None:
        return {
            "ok": False,
            "error_code": "source_recovery_invalid",
            "error": "Нужен исходный ответ добавления раздачи.",
        }
    key = _source_recovery_receipt_key(receipt)
    record = _source_recovery_records(hass).get(key)
    if record is None or record["receipt"] != receipt:
        return {
            "ok": False,
            "error_code": "source_recovery_not_retained",
            "error": (
                "Исходная попытка настройки отсутствует в памяти. "
                "Требуется ручная сверка сохранённого подтверждения."
            ),
        }
    result = await _attempt_source_registration(
        hass, async_get_clientsession(hass), receipt
    )
    response = {
        "ok": result.get("ok") is True,
        "torrent_hash": receipt["source"]["hash"],
        "title": receipt["source"]["title"],
        "media_source": result,
    }
    if not response["ok"]:
        response.update(
            error_code=result.get("error", "source_registration_failed"),
            error="Настройка очереди не подтверждена.",
        )
    _add_source_recovery(
        hass,
        response,
        receipt["binding"],
        receipt["source"]["hash"],
        instance=receipt["source"]["creation_instance"],
    )
    return response


async def _handle_login(hass: HomeAssistant, call: ServiceCall) -> dict[str, Any]:
    cfg = hass.data[DOMAIN]["config"]
    username = call.data["username"].strip()
    password = call.data["password"]
    if not username or not password:
        env_values = await hass.async_add_executor_job(
            _read_env_values, cfg.get(CONF_ENV_FILE, "/config/.env")
        )
        username = username or env_values.get("RUTRACKER_USERNAME", "")
        password = password or env_values.get("RUTRACKER_PASSWORD", "")
    if not username or not password:
        return {
            "ok": False,
            "error": "RuTracker.org username/password are missing. Set RUTRACKER_USERNAME and RUTRACKER_PASSWORD in /config/.env or fill the login form.",
        }
    method = call.data["method"]
    attempts: list[dict[str, Any]] = []

    if method in ("auto", "http"):
        http_result = await _attempt_login(_login_http(cfg, username, password), "http")
        attempts.append(_sanitize_login_attempt(http_result))
        if http_result.get("ok"):
            return await _store_login_cookies(hass, cfg, http_result, attempts)

    if method in ("auto", "browser"):
        browser_result = await _attempt_login(
            _login_with_host_browser(hass, cfg, username, password), "browser"
        )
        attempts.append(_sanitize_login_attempt(browser_result))
        if browser_result.get("ok"):
            return await _store_login_cookies(hass, cfg, browser_result, attempts)

    return {
        "ok": False,
        "method": method,
        "error": "RuTracker.org login failed",
        "attempts": attempts,
    }


async def _attempt_login(coro: Any, method: str) -> dict[str, Any]:
    try:
        return await coro
    except Exception as err:  # noqa: BLE001 - service response should explain failures.
        return {"ok": False, "method": method, "error": str(err)}


async def _store_login_cookies(
    hass: HomeAssistant,
    cfg: dict[str, Any],
    result: dict[str, Any],
    attempts: list[dict[str, Any]],
) -> dict[str, Any]:
    cookie_header = result.get("cookie_header")
    user_agent = result.get("user_agent")
    if not valid_cookie_header(cookie_header) or not valid_user_agent(user_agent):
        return {
            "ok": False,
            "method": result.get("method", "unknown"),
            "error": "Login did not return valid cookies and User-Agent; saved session preserved",
            "attempts": attempts,
        }

    path = cfg.get(CONF_COOKIES_FILE, DEFAULT_COOKIES_FILE)
    durable = await hass.async_add_executor_job(
        write_auth_session, path, cookie_header, user_agent
    )
    response = {
        "ok": True,
        "session_committed": True,
        "durability_confirmed": durable,
        "method": result.get("method", "unknown"),
        "message": result.get("message", "RuTracker.org cookies saved"),
        "cookies_count": _count_cookies(cookie_header),
        "stored_path": path,
        "attempts": attempts,
    }
    if not durable:
        response["warning"] = "session_committed_directory_sync_unconfirmed"
    return response


def _sanitize_login_attempt(result: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value
        for key, value in result.items()
        if key not in {"cookie_header"} and value not in ("", None)
    }


async def _login_http(
    cfg: dict[str, Any], username: str, password: str
) -> dict[str, Any]:
    base_url = cfg[CONF_RUTRACKER_URL].rstrip("/")
    login_url = f"{base_url}/login.php"
    headers = {"User-Agent": cfg.get(CONF_USER_AGENT, DEFAULT_USER_AGENT)}
    timeout = aiohttp.ClientTimeout(total=45)
    cookie_jar = aiohttp.CookieJar(unsafe=True)

    async with aiohttp.ClientSession(
        cookie_jar=cookie_jar,
        headers=headers,
        timeout=timeout,
    ) as login_session:
        async with login_session.get(login_url) as resp:
            body = await resp.read()
            if resp.status >= 400:
                return {
                    "ok": False,
                    "method": "http",
                    "error": f"login page HTTP {resp.status}",
                }
            login_html = _decode_http_body(body, resp.headers.get("Content-Type", ""))

        form_data = _form_inputs(login_html)
        form_data.update(
            {
                "login_username": username,
                "login_password": password,
            }
        )
        form_data.setdefault("login", "1")
        form_data.setdefault("redirect", "index.php")
        action_url = _login_form_action(login_html, login_url)
        async with login_session.post(
            action_url,
            data=form_data,
            headers={"Referer": login_url, "Origin": _origin(login_url), **headers},
        ) as resp:
            body = await resp.read()
            final_url = str(resp.url)
            status = resp.status
            content_type = resp.headers.get("Content-Type", "")

    response_text = _decode_http_body(body, content_type)
    if status >= 400:
        return {"ok": False, "method": "http", "error": f"login submit HTTP {status}"}

    cookie_header = _cookie_header_from_jar(cookie_jar, base_url)
    if not cookie_header:
        return {"ok": False, "method": "http", "error": "no cookies returned"}
    if _looks_like_login_page(response_text, final_url):
        return {
            "ok": False,
            "method": "http",
            "error": "login form is still visible after submit",
            "cookies_count": _count_cookies(cookie_header),
        }
    if not _has_authenticated_page(response_text):
        return {
            "ok": False,
            "method": "http",
            "error": "An authenticated RuTracker session was not confirmed.",
        }

    return {
        "ok": True,
        "method": "http",
        "cookie_header": cookie_header,
        "user_agent": headers["User-Agent"],
        "cookies_count": _count_cookies(cookie_header),
        "message": "HTTP login saved RuTracker.org cookies",
    }


async def _login_with_host_browser(
    hass: HomeAssistant,
    cfg: dict[str, Any],
    username: str,
    password: str,
) -> dict[str, Any]:
    url = str(cfg.get(CONF_HOST_LOGIN_URL) or "").strip()
    token = str(cfg.get(CONF_HOST_ACTIONS_TOKEN) or "").strip()
    if not url:
        return {
            "ok": False,
            "method": "browser",
            "error": "host_login_url is not configured",
        }
    if not token:
        return {
            "ok": False,
            "method": "browser",
            "error": "host_actions_token is not configured",
        }

    session = async_get_clientsession(hass)
    timeout = aiohttp.ClientTimeout(total=120)
    async with session.post(
        url,
        json={"username": username, "password": password},
        headers={"X-HA-Host-Token": token},
        timeout=timeout,
    ) as resp:
        text = await resp.text()
        if resp.status >= 400:
            return {
                "ok": False,
                "method": "browser",
                "error": f"host browser HTTP {resp.status}: {text[:200]}",
            }
        try:
            data = json.loads(text)
        except json.JSONDecodeError as err:
            return {"ok": False, "method": "browser", "error": f"invalid JSON: {err}"}

    if not data.get("ok"):
        return {
            "ok": False,
            "method": "browser",
            "error": data.get("error", "agent-browser login failed"),
            "url": data.get("url"),
            "title": data.get("title"),
        }
    # The bridge's legacy login result only proves cookies exist. Challenge cookies
    # and a still-visible login page are not evidence of an authenticated session.
    browser_title = str(data.get("title") or "").lower()
    browser_url = str(data.get("url") or "")
    if any(
        marker in browser_title
        for marker in ("just a moment", "attention required", "verify you are human")
    ):
        return {
            "ok": False,
            "method": "browser",
            "error": "RuTracker requires access verification; login was not confirmed.",
        }
    if urlparse(browser_url).path.endswith("/login.php"):
        return {
            "ok": False,
            "method": "browser",
            "error": "RuTracker still shows the login page; login was not confirmed.",
        }
    if data.get("authenticated") is not True:
        return {
            "ok": False,
            "method": "browser",
            "error": "The browser did not confirm an authenticated RuTracker session. Saved credentials were preserved.",
        }
    cookie_header = data.get("cookie_header")
    user_agent = data.get("user_agent")
    if not valid_cookie_header(cookie_header) or not valid_user_agent(user_agent):
        return {
            "ok": False,
            "method": "browser",
            "error": "agent-browser did not return valid cookies and User-Agent; saved session preserved",
            "url": data.get("url"),
            "title": data.get("title"),
        }

    return {
        "ok": True,
        "method": "browser",
        "cookie_header": cookie_header,
        "user_agent": user_agent,
        "cookies_count": _count_cookies(cookie_header),
        "message": data.get(
            "message", "agent-browser login saved RuTracker.org cookies"
        ),
        "url": data.get("url"),
        "title": data.get("title"),
    }


def _response(
    query: str,
    source: str,
    results: list[dict[str, Any]],
    notes: list[str],
    status: str = "done",
    message: str = "",
    progress_current: int = 0,
    progress_total: int = 0,
    selected_result_id: str = "",
    alternatives: list[dict[str, Any]] | None = None,
    error_code: str = "",
    media_type: str = "",
) -> dict[str, Any]:
    return {
        "query": query,
        "source": source,
        "searched_at": datetime.now(UTC).isoformat(),
        "status": status,
        "message": message,
        "progress_current": progress_current,
        "progress_total": progress_total,
        "selected_result_id": selected_result_id,
        "results": results,
        "alternatives": alternatives or [],
        "quality_filter": "1080p, до 10 ГБ за всю раздачу",
        "error_code": error_code,
        "media_type": media_type,
        "notes": notes,
    }


def _publish_progress(
    hass: HomeAssistant,
    query: str,
    status: str,
    message: str,
    source: str = "",
    results: list[dict[str, Any]] | None = None,
    notes: list[str] | None = None,
    progress_current: int = 0,
    progress_total: int = 0,
    alternatives: list[dict[str, Any]] | None = None,
) -> None:
    runtime = hass.data[DOMAIN]
    request_id = _SEARCH_REQUEST_ID.get()
    if request_id is not None and runtime.get("search_sequence") != request_id:
        return
    selected = runtime.get("selected_result_id", "")
    payload = _response(
        query,
        source,
        results
        if results is not None
        else runtime.get("last_response", {}).get("results", []),
        notes
        if notes is not None
        else runtime.get("last_response", {}).get("notes", []),
        status=status,
        message=message,
        progress_current=progress_current,
        progress_total=progress_total,
        selected_result_id=selected,
        alternatives=alternatives
        if alternatives is not None
        else runtime.get("last_response", {}).get("alternatives", []),
    )
    runtime["last_response"] = payload
    async_dispatcher_send(hass, SIGNAL_RESULTS_UPDATED)


def _first_downloadable_id(results: list[dict[str, Any]]) -> str:
    for item in results:
        if item.get("downloadable"):
            return str(item.get("id") or "")
    return str(results[0].get("id") or "") if results else ""


async def _search_tracker_page(
    session: aiohttp.ClientSession,
    cfg: dict[str, Any],
    query: str,
    forum_id: int | None,
    cookie_header: str,
) -> list[Candidate]:
    params_data: dict[str, Any] = {"nm": query}
    if forum_id is not None:
        params_data["f"] = forum_id
    params = urlencode(params_data)
    url = f"{cfg[CONF_RUTRACKER_URL].rstrip('/')}/tracker.php?{params}"
    text = await _http_get_text(session, cfg, url, cookie_header=cookie_header)
    _validate_topic_page(text, url)
    return _parse_topic_rows(text, forum_id, source="tracker")


async def _search_feed(
    session: aiohttp.ClientSession,
    cfg: dict[str, Any],
    query: str,
    tokens: list[str],
    forum_id: int,
) -> list[Candidate]:
    url = cfg[CONF_FEED_URL].format(forum_id=forum_id)
    text = await _http_get_text(session, cfg, url)
    root = ET.fromstring(text)
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    candidates: list[Candidate] = []
    for entry in root.findall("atom:entry", ns):
        title = html.unescape(
            (entry.findtext("atom:title", default="", namespaces=ns) or "").strip()
        )
        if not _all_tokens_match(title, tokens):
            continue
        link = ""
        link_el = entry.find("atom:link", ns)
        if link_el is not None:
            link = link_el.attrib.get("href", "")
        topic_id = _topic_id_from_url(link) or _topic_id_from_text(
            entry.findtext("atom:id", default="", namespaces=ns) or ""
        )
        if not topic_id:
            continue
        category = entry.find("atom:category", ns)
        label = category.attrib.get("label", "") if category is not None else ""
        updated = entry.findtext("atom:updated", default="", namespaces=ns) or ""
        candidates.append(
            Candidate(
                topic_id=topic_id,
                title=title,
                forum_id=forum_id,
                forum_name=label,
                url=link,
                updated=updated,
                source="feed",
            )
        )
    return candidates


def _observed_detail_failure(candidates: list[Candidate]) -> TrackerRequestError | None:
    """Recover a typed failure even when the shared timeout cancels pending tasks."""
    fallback: TrackerRequestError | None = None
    for item in candidates:
        if item.detail_error is None:
            continue
        failure = TrackerRequestError(*item.detail_error)
        if failure.code in {
            "access_blocked",
            "challenge_required",
            "login_required",
            "rate_limited",
        }:
            return failure
        fallback = fallback or failure
    return fallback if not any(item.magnet for item in candidates) else None


async def _fetch_topic_details(
    session: aiohttp.ClientSession,
    cfg: dict[str, Any],
    candidates: list[Candidate],
    min_seeders: int,
    notes: list[str],
    cookie_header: str = "",
) -> None:
    semaphore = asyncio.Semaphore(3)
    access_blocked = False

    async def fetch(item: Candidate) -> None:
        nonlocal access_blocked
        item.detail_error = None
        if not item.url:
            item.url = (
                f"{cfg[CONF_RUTRACKER_URL].rstrip('/')}/viewtopic.php?t={item.topic_id}"
            )
        if not item.magnet:
            async with semaphore:
                if access_blocked:
                    item.downloadable = False
                    item.disabled_reason = "RuTracker требует проверку доступа."
                    return
                try:
                    text = await _http_get_text(
                        session, cfg, item.url, cookie_header=cookie_header
                    )
                    _validate_topic_page(text, item.url)
                except Exception as err:  # noqa: BLE001
                    failure = _tracker_error(err)
                    item.detail_error = (failure.code, failure.http_status)
                    if failure.code in {
                        "access_blocked",
                        "challenge_required",
                        "login_required",
                        "rate_limited",
                    }:
                        access_blocked = True
                    item.downloadable = False
                    item.disabled_reason = _tracker_error_message(failure)
                    return
                _apply_topic_details(item, text)
        _check_topic_downloadable(item, min_seeders)

    await asyncio.gather(*(fetch(item) for item in candidates))
    failure = _observed_detail_failure(candidates)
    if failure is not None:
        raise failure
    if candidates and not any(item.magnet for item in candidates):
        notes.append("Не удалось получить ссылки на раздачи.")


def _validate_topic_page(text: str, url: str) -> None:
    """Treat a challenge or sign-in page as a typed access failure."""
    if "<title>Just a moment" in text or "cf-chl-" in text:
        raise TrackerRequestError("challenge_required")
    if _looks_like_login_page(text, url):
        raise TrackerRequestError("login_required")


def _apply_topic_details(item: Candidate, text: str) -> None:
    """Enrich only missing metadata from the topic itself."""
    item.magnet = _extract_magnet(text)
    if not item.title or item.title.startswith("RuTracker.org topic "):
        title_match = re.search(r"<title[^>]*>(.*?)</title>", text, flags=re.I | re.S)
        if title_match:
            item.title = re.sub(
                r"\s*::\s*RuTracker\.org.*$",
                "",
                _strip_tags(title_match.group(1)),
                flags=re.I,
            ).strip()
    if item.seeders is None:
        item.seeders = _extract_count(text, "Seeders")
    if item.leechers is None:
        item.leechers = _extract_count(text, "Leechers")


def _check_topic_downloadable(item: Candidate, min_seeders: int) -> None:
    """Explain a missing link or insufficient advertised seed count."""
    if not item.magnet:
        item.downloadable = False
        item.disabled_reason = "Ссылка на раздачу не найдена."
    elif item.seeders is not None and item.seeders < min_seeders:
        item.downloadable = False
        item.disabled_reason = f"Раздающих: {item.seeders}."


def _quick_verify(candidates: Iterable[Candidate], min_seeders: int) -> None:
    for item in candidates:
        if not item.downloadable:
            continue
        if not item.magnet:
            item.downloadable = False
            item.disabled_reason = "Magnet link not available"
        elif item.seeders is not None and item.seeders < min_seeders:
            item.downloadable = False
            item.disabled_reason = f"Only {item.seeders} seeders"


async def _transmission_rpc(
    hass: HomeAssistant,
    session: aiohttp.ClientSession,
    method: str,
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cfg = hass.data[DOMAIN]["config"]
    url = f"http://{cfg[CONF_HOST]}:{cfg[CONF_PORT]}{cfg[CONF_PATH]}"
    payload: dict[str, Any] = {
        "jsonrpc": "2.0",
        "id": f"ha-{method}",
        "method": method,
    }
    if params is not None:
        payload["params"] = params

    headers = {"Content-Type": "application/json"}
    if sid := hass.data[DOMAIN].get("transmission_session_id"):
        headers["X-Transmission-Session-Id"] = sid

    for _attempt in range(2):
        async with session.post(
            url,
            json=payload,
            headers=headers,
            timeout=aiohttp.ClientTimeout(total=10),
            allow_redirects=False,
        ) as resp:
            if resp.status == 409:
                sid = resp.headers.get("X-Transmission-Session-Id", "")
                if not sid:
                    raise RuntimeError("Transmission RPC did not provide a session id")
                hass.data[DOMAIN]["transmission_session_id"] = sid
                headers["X-Transmission-Session-Id"] = sid
                await resp.read()
                continue
            text = await resp.text()
            if resp.status >= HTTPStatus.MULTIPLE_CHOICES:
                raise RuntimeError(f"Transmission RPC HTTP {resp.status}")
            data = json.loads(text)
            if "error" in data:
                raise RuntimeError("Transmission RPC rejected the request")
            return data
    raise RuntimeError("Transmission RPC session negotiation failed")


def _rpc_payload(data: dict[str, Any]) -> dict[str, Any]:
    result = data.get("result")
    if isinstance(result, dict):
        return result
    if result == "success":
        return data.get("arguments") or {}
    return data.get("arguments") or {}


async def _http_get_text(
    session: aiohttp.ClientSession,
    cfg: dict[str, Any],
    url: str,
    cookie_header: str = "",
) -> str:
    headers = {"User-Agent": cfg.get(CONF_USER_AGENT, DEFAULT_USER_AGENT)}
    if cookie_header:
        headers["Cookie"] = cookie_header
    timeout = aiohttp.ClientTimeout(total=10)
    async with session.get(url, headers=headers, timeout=timeout) as resp:
        body = await resp.read()
        if resp.status >= 400:
            raise TrackerRequestError.from_status(resp.status)
        return _decode_http_body(body, resp.headers.get("Content-Type", ""))


async def _http_get_text_clean(cfg: dict[str, Any], url: str) -> str:
    return await asyncio.to_thread(_http_get_text_urllib, cfg, url)


def _http_get_text_urllib(cfg: dict[str, Any], url: str) -> str:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": FALLBACK_USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "ru-RU,ru;q=0.9,en;q=0.8",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            body = response.read()
            if response.status >= 400:
                raise TrackerRequestError.from_status(response.status)
            return _decode_http_body(body, response.headers.get("Content-Type", ""))
    except urllib.error.HTTPError as error:
        raise TrackerRequestError.from_status(error.code) from error


def _decode_http_body(body: bytes, content_type: str) -> str:
    encoding = "utf-8"
    if "charset=" in content_type:
        encoding = content_type.rsplit("charset=", 1)[1].split(";", 1)[0].strip()
    elif (
        b"windows-1251" in body[:1000].lower()
        or b"charset=cp1251" in body[:1000].lower()
    ):
        encoding = "cp1251"
    try:
        return body.decode(encoding, errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


def _parse_topic_rows(text: str, forum_id: int | None, source: str) -> list[Candidate]:
    candidates: list[Candidate] = []
    seen: set[str] = set()
    for match in re.finditer(r'data-topic_id=["\'](?P<id>\d+)["\']', text):
        topic_id = match.group("id")
        if topic_id in seen:
            continue
        seen.add(topic_id)
        start = max(text.rfind("<tr", 0, match.start()), 0)
        end = text.find("</tr>", match.end())
        row = text[start : end if end > 0 else match.end() + 3000]
        title = _extract_title_from_row(row, topic_id)
        if not title:
            continue
        row_forum_id = (
            forum_id if forum_id is not None else _extract_forum_id_from_row(row)
        )
        candidates.append(
            Candidate(
                topic_id=topic_id,
                title=title,
                forum_id=row_forum_id,
                forum_name=(
                    _extract_forum_name_from_row(row)
                    or FORUM_NAMES.get(row_forum_id, f"Forum {row_forum_id}")
                    if row_forum_id is not None
                    else ""
                ),
                url=f"https://rutracker.org/forum/viewtopic.php?t={topic_id}",
                size=_extract_size(row),
                seeders=_extract_count(row, "Seeders"),
                leechers=_extract_count(row, "Leechers"),
                approved="tor-approved" in row,
                magnet=_extract_magnet(row),
                source=source,
            )
        )
    return candidates


def _extract_forum_id_from_row(row: str) -> int | None:
    patterns = [
        r'href=["\'][^"\']*viewforum\.php\?f=(\d+)',
        r"\bf=(\d+)\b",
    ]
    for pattern in patterns:
        match = re.search(pattern, row, flags=re.I)
        if match:
            return int(match.group(1))
    return None


def _extract_forum_name_from_row(row: str) -> str:
    match = re.search(
        r'<a[^>]+href=["\'][^"\']*viewforum\.php\?f=\d+[^"\']*["\'][^>]*>(.*?)</a>',
        row,
        re.I | re.S,
    )
    return _strip_tags(match.group(1)) if match else ""


def _extract_title_from_row(row: str, topic_id: str) -> str:
    patterns = [
        r'<a[^>]+class=["\'][^"\']*(?:topictitle|tLink|torTopic)[^"\']*["\'][^>]*>(.*?)</a>',
        rf'<a[^>]+href=["\'][^"\']*viewtopic\.php\?t={re.escape(topic_id)}[^"\']*["\'][^>]*>(.*?)</a>',
    ]
    for pattern in patterns:
        matches = re.findall(pattern, row, flags=re.I | re.S)
        if matches:
            title = _strip_tags(matches[-1])
            if title:
                return title
    return ""


def _extract_size(row: str) -> str:
    match = re.search(
        r'<a[^>]+class=["\'][^"\']*dl-stub[^"\']*["\'][^>]*>(.*?)</a>', row, re.I | re.S
    )
    if match:
        return _strip_tags(match.group(1))
    return ""


def _extract_magnet(text: str) -> str:
    match = re.search(r'magnet:\?xt=urn:btih:[^"\'<\s]+', text, re.I)
    if not match:
        return ""
    return html.unescape(match.group(0)).replace("&amp;", "&")


def _extract_count(text: str, label: str) -> int | None:
    count_class = "seed" if label.lower() == "seeders" else "leech"
    patterns = [
        rf'title=["\']{re.escape(label)}["\'][^>]*>\s*([0-9]+)',
        rf'class=["\'][^"\']*{count_class}[^"\']*["\'][^>]*>\s*([0-9]+)',
    ]
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.I)
        if match:
            return int(match.group(1))
    return None


def _strip_tags(value: str) -> str:
    value = re.sub(r"<wbr\s*/?>", "", value, flags=re.I)
    value = re.sub(r"<[^>]+>", " ", value)
    value = html.unescape(value).replace("\xa0", " ")
    return re.sub(r"\s+", " ", value).strip()


def _read_env_values(path: str) -> dict[str, str]:
    try:
        content = Path(path).read_text(encoding="utf-8")
    except OSError:
        return {}
    values: dict[str, str] = {}
    for line in content.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[key] = value
    return values


def _should_retry_without_cookies(err: RuntimeError) -> bool:
    message = str(err)
    retryable_statuses = {
        403,
        429,
        500,
        502,
        503,
        520,
        521,
        522,
        523,
        524,
        525,
        526,
        530,
    }
    match = re.search(r"HTTP\s+(\d+)", message)
    return bool(match and int(match.group(1)) in retryable_statuses)


def _append_note_once(notes: list[str], note: str) -> None:
    if note not in notes:
        notes.append(note)


def _summarize_failures(label: str, failures: list[str]) -> str:
    preview = "; ".join(failures[:3])
    suffix = "" if len(failures) <= 3 else f"; +{len(failures) - 3} more"
    return f"{label} failed for {len(failures)} forum(s); using fallback. {preview}{suffix}"


def _count_cookies(cookie_header: str) -> int:
    return sum(1 for part in cookie_header.split(";") if part.strip() and "=" in part)


def _html_attr(attrs: str, name: str) -> str:
    match = re.search(
        rf"\b{re.escape(name)}\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)",
        attrs,
        flags=re.I,
    )
    if not match:
        return ""
    value = match.group(1).strip()
    if len(value) >= 2 and value[0] in {"'", '"'} and value[-1] == value[0]:
        value = value[1:-1]
    return html.unescape(value)


def _form_inputs(text: str) -> dict[str, str]:
    data: dict[str, str] = {}
    for match in re.finditer(r"<input\b(?P<attrs>[^>]*)>", text, flags=re.I | re.S):
        attrs = match.group("attrs")
        name = _html_attr(attrs, "name")
        if not name:
            continue
        data[name] = _html_attr(attrs, "value")
    return data


def _login_form_action(text: str, login_url: str) -> str:
    for match in re.finditer(
        r"<form\b(?P<attrs>[^>]*)>(?P<body>.*?)</form>",
        text,
        flags=re.I | re.S,
    ):
        body = match.group("body")
        if "login_password" not in body and 'type="password"' not in body.lower():
            continue
        action = _html_attr(match.group("attrs"), "action")
        if action:
            return urljoin(login_url, html.unescape(action))
    return login_url


def _origin(url: str) -> str:
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}"


def _cookie_header_from_jar(cookie_jar: aiohttp.CookieJar, url: str) -> str:
    parts: list[str] = []
    seen: set[str] = set()
    for name, morsel in cookie_jar.filter_cookies(url).items():
        if name in seen:
            continue
        seen.add(name)
        parts.append(f"{name}={morsel.value}")
    if parts:
        return "; ".join(parts)

    for morsel in cookie_jar:
        name = getattr(morsel, "key", "")
        value = getattr(morsel, "value", "")
        if not name or name in seen:
            continue
        seen.add(name)
        parts.append(f"{name}={value}")
    return "; ".join(parts)


def _looks_like_login_page(text: str, final_url: str) -> bool:
    lowered = text.lower()
    if "login.php" in final_url and "password" in lowered:
        return True
    return (
        "login_password" in lowered
        and "login_username" in lowered
        and not any(marker in lowered for marker in ("logout", "login.php?logout"))
    )


def _has_authenticated_page(text: str) -> bool:
    """Require a profile marker or logout control, with no remaining login form."""
    authenticated = re.search(
        r'<a\b[^>]*\sid=["\']logged-in-username["\']'
        r'|<(?:a|form)\b[^>]+(?:href|action)=["\'][^"\']*logout',
        text,
        flags=re.I,
    )
    login = re.search(r'<input\b[^>]+name=["\']login_password["\']', text, flags=re.I)
    return bool(authenticated and not login)


def _forum_ids(value: Any, media_type: str) -> list[int]:
    if value:
        if isinstance(value, str):
            return [int(part.strip()) for part in value.split(",") if part.strip()]
        return [int(item) for item in value]
    if media_type == "movies":
        return MOVIE_FORUMS
    if media_type == "both":
        return SERIES_FORUMS + MOVIE_FORUMS
    return SERIES_FORUMS






def _tokens(value: str) -> list[str]:
    normalized = _norm(value)
    return [token for token in normalized.split() if len(token) >= 2]


def _norm(value: str) -> str:
    value = value.lower().replace("ё", "е")
    value = re.sub(r"[^0-9a-zа-я]+", " ", value, flags=re.I)
    return re.sub(r"\s+", " ", value).strip()


def _all_tokens_match(title: str, tokens: list[str]) -> bool:
    normalized = _norm(title)
    return all(token in normalized for token in tokens)


def _looks_like_requested_media(item: Candidate, media_type: str) -> bool:
    if not _looks_like_video(item):
        return False
    if media_type == "both":
        return True
    return (
        _looks_like_series(item)
        if media_type == "series"
        else not _looks_like_series(item)
    )


def _looks_like_series(item: Candidate) -> bool:
    if item.forum_id in SERIES_FORUMS and item.forum_id != MOBILE_VIDEO_FORUM_ID:
        return True
    if item.forum_id in MOVIE_FORUMS:
        return False
    category = _norm(item.forum_name)
    if re.search(
        r"\b(?:сериал\w*|телесериал\w*|мультсериал\w*|tv series|tv shows)\b", category
    ):
        return True
    normalized = _norm(item.title)
    return bool(
        re.search(
            r"\b(?:сезон\w*\s+[0-9]{1,2}|серии\s+[0-9]{1,3}|"
            r"seasons?\s+[0-9]{1,2}|s[0-9]{1,2}(?:e[0-9]{1,3})?)\b",
            normalized,
        )
    )


def _candidate_media_type(item: Candidate) -> str:
    """Keep an uncertain video type automatic instead of asserting it is a movie."""
    if _looks_like_series(item):
        return "series"
    if item.forum_id in MOVIE_FORUMS or re.search(
        r"\b(?:фильмы|кино|мультфильмы|movies)\b", _norm(item.forum_name)
    ):
        return "movies"
    return ""


def _looks_like_video(item: Candidate) -> bool:
    """Global title matches need positive video evidence before entering either list."""
    if item.forum_id in MOVIE_FORUMS or item.forum_id in SERIES_FORUMS:
        return True
    category = _norm(item.forum_name)
    if re.search(
        r"\b(?:музыка|аудио\w*|книги|игры|программы|software|music|books|games|саундтрек\w*)\b",
        category,
    ):
        return False
    if re.search(
        r"\b(?:фильмы|кино|мультфильмы|мультсериалы|сериалы|телесериалы|"
        r"movies|tv series)\b",
        category,
    ):
        return True
    title = _norm(item.title)
    # Some subforums are absent from the curated ID list. Explicit video release
    # formats allow these without classifying music/books/software as movies.
    return bool(
        re.search(
            r"\b(?:bdrip|bdremux|blu ray|bluray|web dl|web dlrip|webrip|hdtv|hdtvrip|hdrip|dvdrip|dvdremux)\b",
            title,
        )
    )


def _resolution(title: str) -> str:
    match = re.search(r"(?<!\d)(2160|1080|720|576|480)([pi])?(?!\d)", title, flags=re.I)
    if match:
        return match.group(1) + (match.group(2) or "p").lower()
    if re.search(r"\b(?:4k|uhd)\b", title, flags=re.I):
        return "2160p"
    return ""


def _size_bytes(size: str) -> int | None:
    compact = re.sub(r"[\s\u00a0\u202f]+", "", size).replace(",", ".")
    match = re.fullmatch(r"(\d+(?:\.\d+)?)([kmgtкмгт]?)(?:i?b|б)", compact, flags=re.I)
    if not match:
        return None
    unit = match.group(2).lower().translate(str.maketrans("кмгт", "kmgt"))
    power = {"": 0, "k": 1, "m": 2, "g": 3, "t": 4}[unit]
    return int(float(match.group(1)) * 1024**power)


def _preferred_quality(item: Candidate) -> bool:
    size = _size_bytes(item.size)
    return (
        _resolution(item.title) == "1080p"
        and size is not None
        and 0 < size <= PREFERRED_MAX_BYTES
    )


def _score(item: Candidate, tokens: list[str]) -> float:
    title = _norm(item.title)
    score = 0.0
    if all(token in title for token in tokens):
        score += 50
    phrase = " ".join(tokens)
    if phrase and phrase in title:
        score += 40
    if item.forum_id in (842, 1803, 2366):
        score += 10
    if item.approved is True:
        score += 8
    if item.seeders is not None:
        score += min(25, math.log(item.seeders + 1) * 7)
    if "сезоны" in title or re.search(r"\bсезон\s+1\s+\d{1,2}\b", title):
        score += 25
    if re.search(r"\bсерии\s+1\s+\d{3}\b", title):
        score += 10
    return score + _release_quality_score(title)


def _release_quality_score(title: str) -> float:
    """Keep the existing source, resolution, and unwanted-release weights together."""
    score = 0.0
    if any(
        word in title for word in ["web dl", "webdl", "web dlrip", "web-dl", "hdtv"]
    ):
        score += 5
    if any(
        word in title for word in ["1080", "2160", "uhd", "hdr", "blu ray", "bdrip"]
    ):
        score += 8
    if re.search(r"camrip|\bts\b|telesync|sample|trailer", title):
        score -= 30
    return score
