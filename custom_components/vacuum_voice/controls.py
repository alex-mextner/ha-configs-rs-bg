# Copyright (C) 2026 alex-mextner
"""Read-only metadata for existing, global Dreame Home Assistant controls."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable

# Explicit capabilities only. Room controls reuse these translation keys, so the
# caller resolves each exact global unique id through the existing registry guard.
CONTROL_GROUPS = {
    "cleaning": {
        "select": (
            "cleaning_mode",
            "suction_level",
            "mop_pad_humidity",
            "cleaning_route",
            "mopping_type",
        ),
        "switch": (
            "resume_cleaning",
            "customized_cleaning",
            "cleaning_sequence",
            "tight_mopping",
            "auto_mount_mop",
        ),
    },
    "carpet": {
        "switch": (
            "carpet_boost",
            "carpet_recognition",
            "carpet_avoidance",
            "intensive_carpet_cleaning",
        ),
        "select": ("carpet_cleaning", "carpet_sensitivity", "carpet_cleaning_mode"),
    },
    "ai": {
        "switch": (
            "obstacle_avoidance",
            "ai_obstacle_detection",
            "ai_obstacle_image_upload",
            "ai_obstacle_picture",
            "ai_pet_detection",
            "ai_furniture_detection",
            "fuzzy_obstacle_detection",
            "pet_picture",
        ),
    },
    "dock": {
        "switch": (
            "auto_dust_collecting",
            "self_clean",
            "self_clean_by_zone",
            "auto_drying",
            "water_electrolysis",
        ),
        "select": ("auto_empty_frequency", "mop_wash_level", "drying_time"),
        "number": ("self_clean_area",),
        "button": (
            "start_auto_empty",
            "self_clean",
            "manual_drying",
        ),
    },
    "maintenance": {
        "sensor": (
            "main_brush_left",
            "side_brush_left",
            "filter_left",
            "sensor_dirty_left",
            "mop_pad_left",
            "detergent_left",
            "main_brush_time_left",
            "side_brush_time_left",
            "filter_time_left",
            "mop_pad_time_left",
            "detergent_time_left",
            "cleaning_count",
            "total_cleaned_area",
            "total_cleaning_time",
        ),
        "button": (
            "reset_main_brush",
            "reset_side_brush",
            "reset_filter",
            "reset_sensor",
            "reset_mop_pad",
            "reset_detergent",
        ),
    },
    "voice": {"number": ("volume",), "select": ("voice_assistant_language",)},
    "general": {"switch": ("child_lock", "dnd"), "time": ("dnd_start", "dnd_end")},
    "maps": {
        "switch": ("multi_floor_map",),
        "select": ("map_rotation", "selected_map"),
    },
}


CONTROL_SPECS = tuple(
    (group, kind, key)
    for group, domains in CONTROL_GROUPS.items()
    for kind, keys in domains.items()
    for key in keys
)
CONTROL_KEYS = frozenset(key for _group, _kind, key in CONTROL_SPECS)


def settings_entities(entries: Any) -> set[str]:
    """Subscribe to already-pushed native setting updates, never poll controls."""
    return {
        entry.entity_id
        for entry in entries
        if entry.platform == "dreame_vacuum"
        and not entry.disabled_by
        and entry.translation_key in CONTROL_KEYS
    }


def _number_limits(attrs: Any) -> dict[str, float | int]:
    result = {}
    for field in ("min", "max", "step"):
        value = attrs.get(field)
        if (
            isinstance(value, (float, int))
            and not isinstance(value, bool)
            and math.isfinite(value)
        ):
            result[field] = value
    return result


def _metadata(entry: Any, state: Any, spec: tuple[str, str, str]) -> dict[str, Any]:
    group, kind, key = spec
    attrs = state.attributes
    item = {
        "entity_id": entry.entity_id,
        "name": attrs.get("friendly_name") or entry.name or entry.original_name or key,
        "group": group,
        "kind": kind,
        "key": key,
        "state": state.state,
        "available": state.state != "unavailable"
        and (state.state != "unknown" or kind == "button"),
    }
    if kind == "select":
        item["options"] = [
            value for value in attrs.get("options", ()) if isinstance(value, str)
        ]
    if kind == "number":
        item.update(_number_limits(attrs))
    if isinstance(attrs.get("unit_of_measurement"), str):
        item["unit"] = attrs["unit_of_measurement"]
    if kind == "button" and key.startswith("reset_"):
        item["confirmation"] = "Сбросить счетчик после замены?"
    return item


def native_controls(
    entries: list[Any], get_state: Callable, owner: Any, resolve: Callable
) -> tuple[dict[str, Any], ...]:
    """Expose only safe metadata; HA's own services enforce each user's rights."""
    by_id = {entry.entity_id: entry for entry in entries}
    result = []
    for spec in CONTROL_SPECS:
        _group, kind, key = spec
        entity_id = resolve(entries, owner, kind, key)
        state = get_state(entity_id) if entity_id else None
        if state is not None:
            result.append(_metadata(by_id[entity_id], state, spec))
    return tuple(result)
