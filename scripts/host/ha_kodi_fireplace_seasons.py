# Copyright (c) 2026 alex-mextner
"""Calendar admission and evidence-backed visual scene identities."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

LOCAL_ZONE = ZoneInfo("Europe/Belgrade")
THEMES = frozenset({"halloween", "christmas", "new_year"})
IDENTITY = re.compile(r"[A-Za-z0-9_.:-]{1,128}\Z")


def _references(value: Any) -> bool:
    return isinstance(value, list) and bool(value) and all(
        isinstance(item, str) and 0 < len(item.strip()) <= 1024 for item in value
    )


def validate_metadata(source: dict[str, Any], *, required: bool = False) -> None:
    """Require explicit reviewed theme/family evidence in the admitted catalog."""
    themes = source.get("themes", [])
    if (
        not isinstance(themes, list)
        or any(not isinstance(theme, str) or theme not in THEMES for theme in themes)
        or len(set(themes)) != len(themes)
        or (required and "themes" not in source)
        or (required and not _references(source.get("theme_evidence")))
    ):
        raise ValueError("invalid_source_themes")
    group = source.get("scene_family", source.get("content_id"))
    if group is not None and (
        not isinstance(group, str) or IDENTITY.fullmatch(group) is None
    ):
        raise ValueError("invalid_scene_family")
    if (
        (required or ("scene_family" in source and group != source.get("content_id")))
        and not _references(source.get("scene_family_evidence"))
    ):
        raise ValueError("missing_scene_family_evidence")


def family(source: dict[str, Any]) -> str:
    """A cache/upload alias and a near-identical scene have separate identities."""
    return source.get("scene_family", source["content_id"])


def allowed(source: dict[str, Any], instant: float) -> bool:
    """Every restrictive tag must be in season, including explicit user choices."""
    validate_metadata(source)
    local = datetime.fromtimestamp(instant, LOCAL_ZONE)
    for theme in source.get("themes", []):
        if theme == "halloween" and (local.month != 10 or local.day not in (30, 31)):
            return False
        if theme in {"christmas", "new_year"} and local.month not in (12, 1):
            return False
    return True


def _smoothstep(value: float) -> float:
    bounded = min(1.0, max(0.0, value))
    return bounded * bounded * (3.0 - 2.0 * bounded)


def multiplier(source: dict[str, Any], instant: float) -> float:
    """Rise smoothly through December, peak Dec 25–Jan 1, then taper in January."""
    if not allowed(source, instant):
        return 0.0
    if not set(source.get("themes", [])).intersection({"christmas", "new_year"}):
        return 1.0
    local = datetime.fromtimestamp(instant, LOCAL_ZONE)
    day = local.day - 1 + (local.hour * 3600 + local.minute * 60 + local.second) / 86400
    ramp = _smoothstep(day / 24) if local.month == 12 else 1.0 - _smoothstep(day / 30)
    return 0.25 + 1.75 * ramp
