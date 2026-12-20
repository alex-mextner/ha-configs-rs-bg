# Copyright (c) 2026 Ultra. All rights reserved.
"""Bounded public Pirate Bay search, independent of the RuTracker session."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Any
from urllib.parse import urlencode

import aiohttp

from .transmission_snapshot import creation_hash

MAX_RESPONSE = 2 * 1024 * 1024
MAX_BYTES = 10 * 1024**3
MOVIES = {201, 202, 207, 209, 211}
SERIES = {205, 208, 212}
HASH = re.compile(r"[0-9a-fA-F]{40}")


def number(value: Any) -> int:
    """Keep remote counters bounded, rejecting floats and booleans."""
    if isinstance(value, bool) or not re.fullmatch(r"[0-9]{1,16}", str(value)):
        return 0
    return int(value)


def _payload_row(item: Any, media_type: str, minimum_seeders: int) -> dict | None:
    """Normalize one eligible video release without trusting remote markup."""
    if not isinstance(item, dict):
        return None
    ident, category = number(item.get("id")), number(item.get("category"))
    digest = str(item.get("info_hash", "")).lower()
    if not ident or not HASH.fullmatch(digest):
        return None
    kind = "series" if category in SERIES else "movies" if category in MOVIES else ""
    if not kind or media_type not in {"both", kind}:
        return None
    seeders = number(item.get("seeders"))
    title = re.sub(r"[\x00-\x1f\x7f]", "", str(item.get("name", "")))[:500]
    if not title or seeders < minimum_seeders:
        return None
    size = number(item.get("size"))
    match = re.search(r"(?i)(?<!\d)(2160|1080|720|576|480)[pi](?!\w)", title)
    resolution = f"{match[1]}p" if match else ""
    magnet = "magnet:?xt=urn:btih:" + digest + "&" + urlencode({"dn": title})
    public = f"https://thepiratebay.org/description.php?id={ident}"
    row = {
        "id": f"tpb-{ident}",
        "topic_id": "",
        "title": title,
        "forum_id": None,
        "forum_name": "The Pirate Bay",
        "url": public,
        "size": f"{size / 1024**3:.2f} GB",
        "size_bytes": size,
        "resolution": resolution,
        "preferred": resolution == "1080p" and 0 < size <= MAX_BYTES,
        "media_type": kind,
        "seeders": seeders,
        "leechers": number(item.get("leechers")),
        "updated": "",
        "approved": None,
        "source": "The Pirate Bay",
        "source_name": "The Pirate Bay",
        "source_url": public,
        "score": seeders,
        "downloadable": True,
        "disabled_reason": "",
        "magnet": magnet,
        "infohash": digest,
    }
    row["release_token"] = hashlib.sha256(
        json.dumps([row["id"], magnet, title, size]).encode()
    ).hexdigest()
    return row


def rows_from_payload(
    payload: Any, media_type: str, minimum_seeders: int
) -> list[dict]:
    """Normalize video releases without retaining private links or uploader HTML."""
    if not isinstance(payload, list):
        message = "piratebay_invalid_response"
        raise TypeError(message)
    rows = []
    for item in payload[:500]:
        row = _payload_row(item, media_type, minimum_seeders)
        if row is not None:
            rows.append(row)
    return rows


async def search(session: Any, query: str, media_type: str, seeders: int) -> list[dict]:
    """Use the documented public endpoint once; never follow alternate mirrors."""
    async with asyncio.timeout(12):
        async with session.get(
            "https://apibay.org/q.php",
            params={"q": query, "cat": "200"},
            timeout=aiohttp.ClientTimeout(total=12),
            allow_redirects=False,
        ) as response:
            if response.status != HTTPStatus.OK:
                message = f"piratebay_http_{response.status}"
                raise ValueError(message)
            raw = await response.content.read(MAX_RESPONSE + 1)
            if len(raw) > MAX_RESPONSE:
                message = "piratebay_response_too_large"
                raise ValueError(message)
            return rows_from_payload(json.loads(raw), media_type, seeders)


def _digest(row: dict) -> str:
    magnet = str(row.get("magnet", ""))
    try:
        digest = creation_hash(magnet)
    except (ValueError, TypeError):
        return ""
    return digest if HASH.fullmatch(digest) else ""


def _combined_rows(rt: dict, pirate: list[dict]) -> tuple[dict, list[dict]]:
    """Merge private caches while deduplicating releases by their infohash."""
    cache = dict(rt.pop("_cache", {}))
    rows = list(rt.get("results", [])) + list(rt.get("alternatives", []))
    seen = {_digest(value) for value in cache.values()} - {""}
    for row in pirate:
        if row["infohash"] in seen:
            continue
        seen.add(row["infohash"])
        cache[row["id"]] = row
        rows.append({k: v for k, v in row.items() if k not in {"magnet", "infohash"}})
    return cache, rows


def _provider_feedback(rt: dict, failure: str) -> tuple[dict, list]:
    """Keep source-specific failures separate from the surviving results."""
    errors = {}
    if rt.get("status") == "error":
        errors["rutracker"] = rt.get("error_code", "tracker_unavailable")
    if failure:
        errors["piratebay"] = failure
    notes = list(rt.get("notes", []))
    if errors.get("rutracker"):
        notes.append("RuTracker недоступен: " + str(rt.get("message", "ошибка поиска")))
    if failure:
        notes.append("The Pirate Bay сейчас недоступен.")
    return errors, notes


def _result_message(
    preferred: list, alternatives: list, *, provider_success: bool
) -> str:
    """Describe empty, partial and available results consistently."""
    if preferred or alternatives:
        return (
            f"1080p до 10 ГБ: {len(preferred)}. Другие варианты: {len(alternatives)}."
        )
    if provider_success:
        return "Ничего не найдено."
    return "Источники поиска сейчас недоступны."


def _visible_results(rows: list[dict], maximum: int) -> tuple[list[dict], list[dict]]:
    """Sort and bound the preferred and alternate provider results."""
    rows.sort(key=lambda row: number(row.get("seeders")), reverse=True)
    preferred = [row for row in rows if row.get("preferred")][:maximum]
    alternatives = [row for row in rows if not row.get("preferred")][:maximum]
    return preferred, alternatives


def merge_results(rt: dict, pirate: list[dict], data: dict, failure: str = "") -> dict:
    """Retain successful providers and an explicit error for each failed provider."""
    cache, rows = _combined_rows(rt, pirate)
    preferred, alternatives = _visible_results(rows, data.get("max_results", 12))
    visible = preferred + alternatives
    ids = {row["id"] for row in visible}
    errors, notes = _provider_feedback(rt, failure)
    usable = any(row.get("downloadable") for row in visible)
    provider_success = rt.get("status") == "done" or not failure
    response = {
        **rt,
        "query": data["query"].strip(),
        "searched_at": rt.get("searched_at") or datetime.now(UTC).isoformat(),
        "source": "rutracker,piratebay",
        "results": preferred,
        "alternatives": alternatives,
        "notes": notes,
        "provider_errors": errors,
        "partial_results": bool(errors and usable),
        "status": "done" if usable or provider_success else "error",
        "message": _result_message(
            preferred, alternatives, provider_success=provider_success
        ),
        "_cache": {key: value for key, value in cache.items() if key in ids},
    }
    if usable or provider_success:
        response.pop("error_code", None)
        response.pop("http_status", None)
    return response


async def combined_search(hass: Any, call: Any, original: Any, session: Any) -> dict:
    """Keep a fast provider's result even if the other provider times out."""

    async def rutracker() -> dict:
        try:
            async with asyncio.timeout(32):
                return await original(hass, call)
        except TimeoutError:
            return {
                "status": "error",
                "error_code": "timeout",
                "message": "RuTracker не ответил за отведённое время.",
                "results": [],
                "alternatives": [],
                "notes": [],
            }

    rt, pirate = await asyncio.gather(
        rutracker(),
        search(
            session,
            call.data["query"].strip(),
            call.data["media_type"],
            call.data["min_seeders"],
        ),
        return_exceptions=True,
    )
    if not isinstance(rt, dict):
        rt = {
            "status": "error",
            "error_code": "search_failed",
            "results": [],
            "notes": [],
        }
    failed = ""
    if isinstance(pirate, BaseException):
        failed = "timeout" if isinstance(pirate, TimeoutError) else "unavailable"
        pirate = []
    return merge_results(rt, pirate, call.data, failed)
