# Copyright (C) 2026 alex-mextner
"""Shared household media ordering and discovery, with separate content profiles."""

from __future__ import annotations

import html
import json
import math
import random
import re
import urllib.parse
from collections import deque
from typing import TYPE_CHECKING, Any, NamedTuple, TypeVar

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator, Mapping

VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
CHANNEL_ID = re.compile(r"UC[A-Za-z0-9_-]{22}")
GUINEA_MIN_SECONDS = 60
GUINEA_MAX_SECONDS = 40 * 60
GUINEA_MIN_WIDTH = 1920
GUINEA_TOPIC = re.compile(
    r"guinea\s*pig|cavy|cavies|морск\w*\s+свин|モルモット", re.IGNORECASE
)
GUINEA_BAD = re.compile(
    r"cat\s*tv|for cats|for dogs|to watch|music|jazz|lo-?fi|piano|sleep sounds|"
    r"\b360\b|\bvr\b|#?shorts|"
    r"\bai\b|how to|tips|care guide|guide|mistakes|facts|things you|review|"
    r"unboxing|diy|cage set ?up|"
    r"vet\b|sick|died|death|rip\b|vlog|q ?& ?a|storytime|reacts?|reaction|tier list|"
    r"hamster|rabbit|bunn|mouse|mice|bird|squirrel|turtle|live\s*cam|livestream",
    re.IGNORECASE,
)
NEGATIVE_AUDIO = re.compile(
    r"\bno\s+(music|talking|narration|voice|voices|ads|bgm)\b|без\s+(музыки|слов)",
    re.IGNORECASE,
)


GUINEA_TRUSTED_CHANNELS = {
    "Cavy Calm": "UCeatBLZ56lGmcBisvlIoWPw",
    "GuineaDad": "UCBnD6FWitIakVK8ID-QGT1A",
    "Animal ASMR": "UCOBZeasbz1kDUCSuQNUIcaw",
    "It's Pigs!": "UCVHZ6YNaSLE8fBiKMlIhPDA",
    "phoenixrisingharley": "UCtGPSSkGUMmC--gahwOUT3Q",
    "I C Cinnamon": "UCXX2GlzI3xPjp4dwtC1uTCw",
    "Yummy Celino": "UCc14t-crYpOSUoqJM8k9bLA",
}


class DiscoveryProfile(NamedTuple):
    """Keep source-specific requests and ranking separate from shared mechanics."""

    name: str
    queries: tuple[str, ...]
    channels: tuple[str, ...] = ()
    seeds: tuple[str, ...] = ()
    trusted_channel_ids: frozenset[str] = frozenset()
    four_k_search: bool = False
    maximum_additions: int = 6


GUINEA_PIGS = DiscoveryProfile(
    name="guinea-pigs",
    queries=(
        "guinea pigs eating 4k",
        "guinea pigs asmr 4k",
        "guinea pigs eating asmr no talking",
        "guinea pigs popcorning 4k",
        "guinea pigs playing 4k",
        "guinea pig eating vegetables 4k",
        "baby guinea pigs 4k",
        "морские свинки едят 4k",
    ),
    trusted_channel_ids=frozenset(GUINEA_TRUSTED_CHANNELS.values()),
    four_k_search=True,
    maximum_additions=2,
)
FIREPLACES = DiscoveryProfile(
    name="fireplaces",
    queries=(
        "real fireplace room no loop camera recording",
        "English pub fireplace real fire no music",
        "cabin fireplace full room real recording",
    ),
    channels=("UCZpe0xr8vHFKI7JgPH29xGg", "UCflxoE14C6zalJV8s4UXJJA"),
    seeds=("WEwmnDa2s9k", "nHLrPFCkhN4", "q87NJ-696WM"),
)


def mapping(value: Any) -> dict[str, Any]:
    """Treat unrecognized public-page containers as missing metadata."""
    return value if isinstance(value, dict) else {}


def objects(value: Any) -> Iterator[dict[str, Any]]:
    """Visit page objects in provider order without evaluating JavaScript."""
    pending = deque([value])
    while pending:
        item = pending.popleft()
        if isinstance(item, dict):
            yield item
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)


def embedded(page: str, marker: str) -> dict[str, Any]:
    """Read an embedded JSON assignment with the standard parser."""
    position = page.find(marker)
    if position < 0:
        return {}
    value, _ = json.JSONDecoder().raw_decode(page[position + len(marker) :].lstrip())
    return mapping(value)


def index_sources(profile: DiscoveryProfile) -> list[str]:
    """Keep fixed operator feeds and the profile's original search queries."""
    feeds = [
        "https://www.youtube.com/feeds/videos.xml?channel_id=" + channel
        for channel in profile.channels
    ]
    suffix = "&sp=EgJwAQ%3D%3D" if profile.four_k_search else ""
    return feeds + [
        "https://www.youtube.com/results?hl=en&search_query="
        + urllib.parse.quote(query)
        + suffix
        for query in profile.queries
    ]


def renderer_text(value: Any) -> str:
    """Treat incomplete provider text as unavailable, never a fabricated title."""
    runs = mapping(value).get("runs", [])
    if not isinstance(runs, list) or any(
        not isinstance(mapping(row).get("text"), str) for row in runs
    ):
        return ""
    return "".join(row["text"] for row in runs).strip()


def result_items(
    initial: dict[str, Any], origin: str, *, limit: int | None = 12
) -> list[dict[str, str]]:
    """Read both observed search layouts and deduplicate one index."""
    found = {}
    for obj in objects(initial):
        video, lockup = (
            mapping(obj.get("videoRenderer")),
            mapping(obj.get("lockupViewModel")),
        )
        ident = video.get("videoId") or lockup.get("contentId") or ""
        if not isinstance(ident, str) or VIDEO_ID.fullmatch(ident) is None:
            continue
        title = renderer_text(video.get("title"))
        metadata = mapping(
            mapping(lockup.get("metadata")).get("lockupMetadataViewModel")
        )
        fallback = mapping(metadata.get("title")).get("content")
        if not title and isinstance(fallback, str):
            title = fallback.strip()
        channel = renderer_text(video.get("ownerText"))
        found.setdefault(
            ident,
            {"id": ident, "title": title, "channel": channel, "origin": origin},
        )
    return list(found.values())[:limit]


def _recognized_empty_search(initial: dict[str, Any]) -> bool:
    """Accept explicit empty results or recognized non-video search results."""
    for obj in objects(initial):
        if mapping(obj.get("channelRenderer")).get("channelId"):
            return True
        if mapping(obj.get("playlistRenderer")).get("playlistId"):
            return True
        value = mapping(mapping(obj.get("messageRenderer")).get("text"))
        text = renderer_text(value) or value.get("simpleText", "")
        if isinstance(text, str) and text.casefold().strip().startswith(
            ("no results found", "no results for")
        ):
            return True
    return False


def _search_results(body: str, url: str, limit: int | None) -> list[dict[str, str]]:
    """Separate provider errors and incomplete roots from empty results."""
    initial = embedded(body, "ytInitialData =")
    rows = result_items(initial, url, limit=None)
    error_alert = any(
        mapping(obj.get("alertRenderer")).get("type") == "ERROR"
        for obj in objects(initial)
    )
    if error_alert or (not rows and not _recognized_empty_search(initial)):
        message = "Public search metadata unavailable"
        raise ValueError(message)
    return rows[:limit]


def scan_index(body: str, url: str, *, limit: int | None = 12) -> list[dict[str, str]]:
    """Read public RSS/search data without making a playback decision."""
    if "/feeds/" not in url:
        return _search_results(body, url, limit)
    entries = []
    for entry in re.findall(r"<entry>(.*?)</entry>", body, flags=re.DOTALL):
        ident = re.search(r"<yt:videoId>([A-Za-z0-9_-]{11})</yt:videoId>", entry)
        title = re.search(r"<title>(.*?)</title>", entry, flags=re.DOTALL)
        if ident:
            entries.append(
                {
                    "id": ident[1],
                    "title": html.unescape(title[1]) if title else ident[1],
                    "origin": url,
                }
            )
    return entries[:limit]


def cursor_value(value: Any, count: int) -> int:
    """Accept only a bounded integer cursor from an earlier run."""
    return value % count if count and type(value) is int and value >= 0 else 0


def select_unseen(
    groups: list[list[dict[str, str]]],
    known: set[str],
    *,
    limit: int | None,
    cursor: int = 0,
) -> list[dict[str, str]]:
    """Take one unseen ID per origin; known, rejected and shared IDs cost no turn."""
    offset = cursor_value(cursor, len(groups))
    ordered = groups[offset:] + groups[:offset]
    pending = deque(iter(group) for group in ordered)
    seen, selected = set(known), []
    while pending and (limit is None or len(selected) < limit):
        origin = pending.popleft()
        item = next(
            (
                row
                for row in origin
                if isinstance(row.get("id"), str)
                and VIDEO_ID.fullmatch(row["id"])
                and row["id"] not in seen
            ),
            None,
        )
        if item is None:
            continue
        seen.add(item["id"])
        selected.append(item)
        pending.append(origin)
    return selected


def duration_seconds(details: dict[str, Any]) -> int:
    """Reject invalid native metadata rather than inventing a usable duration."""
    raw = details.get("lengthSeconds")
    if raw is None or raw == "":
        return 0
    if type(raw) not in {str, int}:
        message = "Unexpected duration metadata type"
        raise ValueError(message)
    value = int(raw)
    if value < 0:
        message = "Negative duration metadata"
        raise ValueError(message)
    return value


def video_metadata(player: dict[str, Any]) -> dict[str, Any]:
    """Normalize the actual player metadata used by the guinea-pig consumer."""
    details = mapping(player.get("videoDetails"))
    description = details.get("shortDescription", "")
    if not isinstance(description, str):
        message = "Unexpected description metadata type"
        raise TypeError(message)
    formats = mapping(player.get("streamingData")).get("adaptiveFormats", [])
    usable = [
        row
        for row in formats
        if isinstance(row, dict)
        and type(row.get("width")) is int
        and type(row.get("height")) is int
    ]
    best = max(usable, key=lambda row: row["width"] * row["height"], default={})
    tracks = mapping(
        mapping(player.get("captions")).get("playerCaptionsTracklistRenderer")
    ).get("captionTracks", [])
    return {
        "ok": mapping(player.get("playabilityStatus")).get("status") == "OK",
        "title": details.get("title", ""),
        "channel": details.get("author", ""),
        "channel_id": details.get("channelId", ""),
        "desc": description,
        "live": bool(details.get("isLiveContent")),
        "secs": duration_seconds(details),
        "views": int(details.get("viewCount") or 0),
        "w": best.get("width", 0),
        "h": best.get("height", 0),
        "asr": any(mapping(track).get("kind") == "asr" for track in tracks),
    }


def guinea_title_allowed(title: str) -> bool:
    """Retain the existing topic requirement and title exclusions."""
    return bool(
        GUINEA_TOPIC.search(title)
        and not GUINEA_BAD.search(NEGATIVE_AUDIO.sub(" ", title))
    )


def guinea_verdict(info: dict[str, Any]) -> str | None:  # noqa: PLR0911
    """Preserve the deployed 1-40 minute, horizontal, quiet-video policy."""
    raw_text = info["title"] + " " + info["desc"][:400]
    no_speech = bool(
        re.search(r"no talking|no narration|no voice", raw_text, re.IGNORECASE)
    )
    title, desc = (NEGATIVE_AUDIO.sub(" ", info[key]) for key in ("title", "desc"))
    text = title + " " + desc[:400]
    trusted = info.get("channel_id") in GUINEA_PIGS.trusted_channel_ids
    if not info["ok"] or info["live"]:
        return "not playable/live"
    if not GUINEA_MIN_SECONDS <= info["secs"] <= GUINEA_MAX_SECONDS:
        return f"length {info['secs']}s"
    if info["w"] < GUINEA_MIN_WIDTH or info["w"] <= info["h"]:
        return f"size {info['w']}x{info['h']}"
    if not GUINEA_TOPIC.search(title):
        return "not about guinea pigs"
    if GUINEA_BAD.search(title) or (not trusted and GUINEA_BAD.search(text)):
        return "bad keyword"
    if info["asr"] and not trusted and not no_speech:
        return "speech detected"
    return None


def rank(profile: DiscoveryProfile, info: dict[str, Any]) -> tuple[bool, int]:
    """Keep trusted-operator priority and descending views; do not impose quotas."""
    return info.get("channel_id") in profile.trusted_channel_ids, info["views"]


def creator_discloses_ai(initial: dict[str, Any]) -> bool:
    """Recognize explicit provider disclosure without treating absence as proof."""
    for obj in objects(initial):
        section = mapping(obj.get("howThisWasMadeSectionViewModel"))
        header = mapping(section.get("bodyHeader")).get("content", "")
        if isinstance(header, str) and header.casefold() in {
            "made with ai",
            "altered or synthetic content",
        }:
            return True
    return False


Item = TypeVar("Item")
SHOWS_ALPHA = 1.5
MAX_SHOWS = 1_000_000_000


def _uniform() -> float:
    """Use the same nonzero uniform grid as the deployed HA template."""
    return random.randrange(1, 100000) / 100000  # noqa: S311 - media order only


def _weighted_key(
    ident: str,
    shows: Mapping[str, int],
    multipliers: Mapping[str, float] | None,
    draw: Callable[[], float],
) -> float:
    """Validate one recording's inputs in the original draw order."""
    count = shows.get(ident, 0)
    if type(count) is not int or not 0 <= count <= MAX_SHOWS:
        message = "Invalid media show count"
        raise ValueError(message)
    uniform = draw()
    if type(uniform) not in {int, float} or not 0 < uniform < 1:
        message = "Invalid media ordering draw"
        raise ValueError(message)
    multiplier = 1 if multipliers is None else multipliers.get(ident, 1)
    if (
        type(multiplier) not in {int, float}
        or not math.isfinite(multiplier)
        or multiplier <= 0
    ):
        message = "Invalid media preference multiplier"
        raise ValueError(message)
    key = math.log(uniform) * (1 + count) ** SHOWS_ALPHA / multiplier
    if not math.isfinite(key):
        message = "Unrepresentable media ordering weight"
        raise ValueError(message)
    return key


def weighted_order(  # noqa: UP047 - keep standalone host Python compatibility
    items: Iterable[Item],
    shows: Mapping[str, int],
    *,
    identity: Callable[[Item], str],
    multipliers: Mapping[str, float] | None = None,
    draw: Callable[[], float] = _uniform,
) -> list[Item]:
    """
    Order distinct recordings by 1/(1+shows)^1.5 without replacement.

    Efraimidis-Spirakis keys are log(U) * (1+shows)^1.5, descending.
    Optional positive multipliers apply caller-owned preferences to the weight.
    The caller owns eligibility, counts, persistence and playback confirmation.
    """
    ranked, seen = [], set()
    for item in items:
        ident = identity(item)
        if not isinstance(ident, str) or not ident:
            message = "Invalid media identity"
            raise ValueError(message)
        if ident in seen:
            continue
        seen.add(ident)
        key = _weighted_key(ident, shows, multipliers, draw)
        ranked.append((key, item))
    ranked.sort(key=lambda row: row[0], reverse=True)
    return [item for _, item in ranked]


MAX_ORDER_ITEMS = 512


def order_request(payload: dict[str, Any]) -> dict[str, Any]:
    """Return a bounded pure permutation for the existing guinea HA script."""
    items = payload.get("items")
    if (
        set(payload) != {"items"}
        or not isinstance(items, list)
        or len(items) > MAX_ORDER_ITEMS
    ):
        message = "Invalid ambient order request"
        raise ValueError(message)
    counts = {}
    for row in items:
        if (
            not isinstance(row, dict)
            or set(row) != {"id", "n"}
            or not isinstance(row["id"], str)
            or VIDEO_ID.fullmatch(row["id"]) is None
            or type(row["n"]) is not int
            or not 0 <= row["n"] <= MAX_SHOWS
        ):
            message = "Invalid ambient order item"
            raise ValueError(message)
        counts[row["id"]] = max(counts.get(row["id"], 0), row["n"])
    rows = [{"id": ident, "n": count} for ident, count in counts.items()]
    return {
        "protocol": 1,
        "order": weighted_order(rows, counts, identity=lambda row: row["id"]),
    }
