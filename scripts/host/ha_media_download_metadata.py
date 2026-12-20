# Copyright (c) 2026 Ultra. All rights reserved.
"""Sanitized web identity and provenance shared by the worker and bridge."""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import time
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit, urlunsplit
from xml.etree import ElementTree as ET


def clean_text(value: Any, maximum: int = 300) -> str:
    """Bound untrusted display text and remove control characters."""
    return re.sub(r"[\x00-\x1f\x7f]", "", str(value or ""))[:maximum]


def source_url(value: str) -> str:
    """Keep public video identity but drop signed media URLs and query credentials."""
    parsed = urlsplit(value)
    host = (parsed.hostname or "").lower()
    if host in {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"}:
        ident = parse_qs(parsed.query).get("v", [""])[0]
        if re.fullmatch(r"[A-Za-z0-9_-]{11}", ident):
            return "https://youtu.be/" + ident
    path = parsed.path
    if Path(path).suffix.lower() in {
        ".mp4",
        ".mkv",
        ".webm",
        ".mov",
        ".m4v",
        ".m3u8",
        ".torrent",
    }:
        path = "/"
    return urlunsplit((parsed.scheme, host, path, "", ""))


def metadata(info: dict, url: str) -> dict:
    """Build stable provider identity and public provenance without credentials."""
    if not isinstance(info, dict) or info.get("_type", "video") not in {"video", None}:
        message = "unsupported_video"
        raise ValueError(message)
    if info.get("is_live") or info.get("live_status") == "is_live":
        message = "unsupported_video"
        raise ValueError(message)
    if info.get("has_drm"):
        message = "drm_not_supported"
        raise ValueError(message)
    ident = clean_text(info.get("id"), 300)
    extractor = clean_text(info.get("extractor_key") or info.get("extractor"), 100)
    if not ident or not extractor:
        message = "unsupported_video"
        raise ValueError(message)
    original = urlsplit(str(info.get("webpage_url") or url))
    identity_url = urlunsplit(
        (original.scheme, original.hostname or "", original.path, "", "")
    )
    parsed = urlsplit(source_url(str(info.get("webpage_url") or url)))
    public = (
        urlunsplit((parsed.scheme, parsed.netloc, "/", "", ""))
        if extractor.lower() == "generic"
        else urlunsplit(parsed)
    )
    identity_scope = identity_url if extractor.lower() == "generic" else ""
    return {
        "title": clean_text(info.get("title") or ident),
        "url": public,
        "extractor": extractor,
        "video_id": ident,
        "identity": hashlib.sha256(
            (extractor.lower() + ":" + ident + ":" + identity_scope).encode()
        ).hexdigest(),
        "season": info.get("season_number"),
        "episode": info.get("episode_number"),
        "series": clean_text(info.get("series")),
    }


def write_metadata(path: Path, meta: dict, chosen: dict) -> None:
    """Only sanitized public provenance goes beside the completed video."""
    if any(
        target.is_symlink()
        for target in (
            path.with_suffix(".nfo"),
            path.with_suffix(".info.json"),
            path.parent / "tvshow.nfo",
        )
    ):
        message = "invalid_local_media_path"
        raise ValueError(message)
    kind = "episodedetails" if meta.get("media_type") == "series" else "movie"
    root = ET.Element(kind)
    ET.SubElement(root, "title").text = meta["title"]
    ET.SubElement(root, "uniqueid", {"type": "web", "default": "true"}).text = meta[
        "identity"
    ]
    ET.SubElement(root, "plot").text = (
        "Источник: " + meta["extractor"] + "\n" + meta["url"]
    )
    ET.SubElement(root, "tag").text = (
        "ha:web-video" if meta.get("media_type") == "video" else "ha:web-feature"
    )
    if kind == "episodedetails":
        ET.SubElement(root, "season").text = str(meta["season"])
        ET.SubElement(root, "episode").text = str(meta["episode"])
        show = ET.Element("tvshow")
        ET.SubElement(show, "title").text = meta["series"]
        identity = hashlib.sha256(
            (
                meta["extractor"].lower()
                + ":"
                + urlsplit(meta["url"]).netloc
                + ":"
                + meta["series"]
            ).encode()
        ).hexdigest()
        ET.SubElement(
            show, "uniqueid", {"type": "web", "default": "true"}
        ).text = identity
        (path.parent / "tvshow.nfo").write_bytes(
            ET.tostring(show, encoding="utf-8", xml_declaration=True)
        )
    path.with_suffix(".nfo").write_bytes(
        ET.tostring(root, encoding="utf-8", xml_declaration=True)
    )
    info = {
        **meta,
        "format": chosen["format_id"],
        "size_bytes": path.stat().st_size,
        "completed_at": time.time(),
    }
    atomic_json(path.with_suffix(".info.json"), info)


def atomic_json(path: Path, value: dict) -> None:
    """Publish a complete private marker only after its bytes reach the filesystem."""
    temporary = path.with_name(path.name + "." + secrets.token_hex(6) + ".tmp")
    descriptor = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        with os.fdopen(descriptor, "w") as handle:
            json.dump(value, handle, ensure_ascii=False, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        temporary.replace(path)
    finally:
        if temporary.exists():
            temporary.unlink()
