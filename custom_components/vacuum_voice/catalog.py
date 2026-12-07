# Copyright (C) 2026 alex-mextner
"""Derive robot vocabulary from HA registries and the selected Dreame map."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .controls import native_controls
from .core import CleanTask, PlanError, Robot, Room, Zone, rectangles

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping

BAD_STATES = {"unavailable", "unknown"}
MODE_OPTIONS = {"vacuum_only": "sweeping", "vacuum_and_mop": "sweeping_and_mopping"}


def related(entries: Iterable[Any], owner: Any, domain: str, key: str) -> str | None:
    """Bind a global Dreame entity; segment controls share translation keys."""
    suffix = "_dreame_vacuum"
    if not owner.unique_id.endswith(suffix):
        return None
    unique_id = f"{owner.unique_id.removesuffix(suffix)}_{key}"
    found = [
        entry.entity_id
        for entry in entries
        if entry.device_id == owner.device_id
        and entry.platform == "dreame_vacuum"
        and entry.domain == domain
        and entry.unique_id == unique_id
        and not entry.disabled_by
    ]
    return found[0] if len(found) == 1 else None


def busy_control_is_expected(
    key: str, vacuum: Any, task: CleanTask, robot: Robot | None, *, confirmed: bool
) -> bool:
    """Prove the two pinned Dreame availability phases without changing readiness."""
    if (
        not confirmed
        or not robot
        or robot.entity_id != task.robot_entity_id
        or not robot.map_id
        or robot.map_id != task.map_id
    ):
        return False
    if not vacuum or vacuum.state in {"unknown", "unavailable", "error", "paused"}:
        return False
    expected = {
        "vacuum_only": "Sweeping",
        "vacuum_and_mop": "Sweeping and mopping",
    }.get(task.cleaning_mode)
    attrs = vacuum.attributes
    if (
        expected is None
        or attrs.get("started") is not True
        or attrs.get("customized_cleaning") is not False
        or attrs.get("cleaning_mode") != expected
    ):
        return False
    if key == "customized_cleaning":
        return True
    return (
        key == "cleaning_mode"
        and task.cleaning_mode == "vacuum_and_mop"
        and attrs.get("returning_to_wash") is True
    )


def _names(values: Iterable[Any]) -> tuple[str, ...]:
    return tuple(
        dict.fromkeys(
            value.strip()
            for value in values
            if isinstance(value, str) and value.strip()
        )
    )


def _floor_aliases(floor: Any) -> tuple[str, ...]:
    if not floor:
        return ()
    aliases = list(floor.aliases or ())
    level = getattr(floor, "level", None)
    if level is None and floor.name.isdigit():
        level = int(floor.name)
    ordinal = {
        0: "Нулевой",
        1: "Первый",
        2: "Второй",
        3: "Третий",
        4: "Четвертый",
        5: "Пятый",
        6: "Шестой",
        7: "Седьмой",
        8: "Восьмой",
        9: "Девятый",
        10: "Десятый",
    }.get(level)
    if ordinal:
        aliases.extend((f"{ordinal} этаж", f"{level} этаж"))
    return _names(aliases)


def _map(
    camera: Any, vacuum: Any, mask_revision: str | None = None
) -> tuple[str | None, str | None, dict[Any, Any]]:
    if not camera or camera.state in BAD_STATES or not vacuum:
        return None, None, {}
    selected = vacuum.attributes.get("selected_map_id")
    source = camera.attributes.get("saved_map_id") or camera.attributes.get("map_id")
    rooms = camera.attributes.get("rooms")
    if (
        selected is None
        or source is None
        or str(selected) != str(source)
        or not isinstance(rooms, dict)
        or not rooms
    ):
        return None, None, {}
    # Ignore live paths, timestamps and per-room cleaning settings; retain identity
    # and geometry so a remap/room merge invalidates a previously drawn selection.
    geometry = {
        str(key): {
            field: value.get(field)
            for field in (
                "name",
                "unique_id",
                "visibility",
                "x0",
                "y0",
                "x1",
                "y1",
                "x",
                "y",
                "center",
            )
            if field in value
        }
        for key, value in rooms.items()
        if isinstance(value, dict)
    }
    fingerprint = hashlib.sha256(
        json.dumps(
            [str(source), geometry, mask_revision], sort_keys=True, ensure_ascii=False
        ).encode()
    ).hexdigest()[:16]
    return f"{source}:{fingerprint}", str(source), rooms


def _bound_area(
    areas: Mapping[str, Any],
    floor_id: str | None,
    names: tuple[str, ...],
    explicit: str | None,
) -> tuple[str | None, str]:
    """Use an explicit saved-map binding, or one exact alias match on its floor."""
    if explicit is not None:
        area = areas.get(explicit)
        return (
            (explicit, "bound")
            if area and floor_id and area.floor_id == floor_id
            else (None, "invalid")
        )
    if not floor_id:
        return None, "unbound"
    wanted = {name.casefold() for name in names}
    found = [
        area_id
        for area_id, area in areas.items()
        if area.floor_id == floor_id
        and wanted.intersection(
            name.casefold() for name in _names([area.name, *(area.aliases or ())])
        )
    ]
    if len(found) == 1:
        return found[0], "bound"
    return None, "ambiguous" if found else "unbound"


def _room(  # noqa: PLR0913 - explicit map/area binding boundary
    segment_id: Any,
    value: Any,
    *,
    aliases: dict,
    bindings: dict,
    areas: Mapping[str, Any],
    floor_id: str | None,
) -> Room | None:
    if (
        not str(segment_id).isdigit()
        or not isinstance(value, dict)
        or value.get("visibility") is False
        or value.get("visibility") == "Hidden"
    ):
        return None
    name = value.get("name")
    if not isinstance(name, str) or not name.strip():
        return None
    names = _names(
        [name, *aliases.get(str(segment_id), aliases.get(int(segment_id), []))]
    )
    explicit = bindings.get(str(segment_id), bindings.get(int(segment_id)))
    area_id, binding_status = _bound_area(areas, floor_id, names, explicit)
    area = areas.get(area_id)
    display_name = area.name if area else name
    return Room(
        int(segment_id),
        display_name,
        tuple(
            alias
            for alias in _names([*names, *(area.aliases or ())] if area else names)
            if alias != display_name
        ),
        source_name=name,
        area_id=area_id,
        floor_id=floor_id,
        binding_status=binding_status,
    )


def _rooms(
    raw: dict[Any, Any],
    config: dict[str, Any],
    areas: Mapping[str, Any],
    floor_id: str | None,
) -> tuple[Room, ...]:
    result = []
    for segment_id, value in raw.items():
        room = _room(
            segment_id,
            value,
            aliases=config.get("room_aliases", {}),
            bindings=config.get("room_areas", {}),
            areas=areas,
            floor_id=floor_id,
        )
        if room:
            result.append(room)
    return tuple(result)


def _map_choices(
    vacuum: Any, override: dict[str, Any], floors: Mapping[str, Any], map_id: str | None
) -> tuple[dict[str, Any], ...]:
    """List real robot maps; viewing another floor never selects it on the robot."""
    attrs = vacuum.attributes if vacuum else {}
    selected = str(attrs.get("selected_map_id"))
    result = []
    for value in attrs.get("maps", []):
        if not isinstance(value, dict) or value.get("id") is None:
            continue
        source = str(value["id"])
        binding = override.get("maps", {}).get(source, {})
        floor_id = binding.get("floor_id")
        floor = floors.get(floor_id)
        is_selected = source == selected
        result.append(
            {
                "source_map_id": source,
                "name": value.get("name") or source,
                "floor_id": floor_id if floor else None,
                "floor": floor.name if floor else "",
                "selected": is_selected,
                "available": is_selected and bool(map_id),
                "reason": ""
                if is_selected
                else "Выберите карту в приложении пылесоса.",
            }
        )
    return tuple(result)


def _suction(
    get_state: Callable, entity_id: str | None
) -> tuple[tuple[str, ...], str | None]:
    state = get_state(entity_id) if entity_id else None
    if not state or state.state in BAD_STATES:
        return (), None
    options = _names(state.attributes.get("options", ()))
    return options, state.state if state.state in options else None


def _zones(config: dict[str, Any], source_map_id: str | None) -> tuple[Zone, ...]:
    result = []
    for key, value in config.get("zones", {}).items():
        if source_map_id is None or str(value.get("map_id")) != source_map_id:
            continue
        try:
            zone = rectangles(value.get("zone"))
        except PlanError:
            continue
        result.append(
            Zone(
                str(key),
                value.get("name", str(key)),
                zone,
                _names(value.get("aliases", [])),
            )
        )
    return tuple(result)


def _override_off(
    entries: list[Any], get_state: Callable, device_id: str, domain: str, key: str
) -> bool:
    candidates = [
        entry
        for entry in entries
        if entry.device_id == device_id
        and entry.platform == "dreame_vacuum"
        and entry.domain == domain
        and (entry.translation_key == key or entry.unique_id.endswith(f"_{key}"))
    ]
    if not candidates:
        return True
    state = get_state(candidates[0].entity_id) if len(candidates) == 1 else None
    return bool(state and state.state == "off")


def _modes(get_state: Callable, mode_id: str | None) -> tuple[str, ...]:
    mode = get_state(mode_id) if mode_id else None
    if not mode or mode.state in BAD_STATES:
        return ()
    options = mode.attributes.get("options", [])
    return tuple(key for key, option in MODE_OPTIONS.items() if option in options)


def controls_ready(entries: list[Any], get_state: Callable, entry: Any) -> bool:
    """Wait for usable global controls without swallowing map preflight failures."""
    mode_id = related(entries, entry, "select", "cleaning_mode")
    overrides = (("switch", "customized_cleaning"), ("select", "cleangenius"))
    return bool(_modes(get_state, mode_id)) and all(
        _override_off(entries, get_state, entry.device_id, domain, key)
        for domain, key in overrides
    )


def _reason(  # noqa: PLR0913 - explicit registry/state boundary
    entries: list[Any],
    get_state: Callable,
    entry: Any,
    vacuum: Any,
    map_id: str | None,
    *,
    mode_id: str | None,
) -> str:
    if not vacuum or vacuum.state in BAD_STATES:
        return "Пылесос недоступен."
    if not map_id:
        return "Нет достоверной текущей карты Dreame."
    if vacuum.state not in {"idle", "docked"}:
        return "Пылесос уже занят или приостановлен."
    if not _modes(get_state, mode_id):
        return "Нет доступного режима сухой или совместной влажной уборки."
    overrides = (("switch", "customized_cleaning"), ("select", "cleangenius"))
    if not all(
        _override_off(entries, get_state, entry.device_id, domain, key)
        for domain, key in overrides
    ):
        return (
            "Отключите индивидуальные настройки комнат и CleanGenius "
            "перед запуском голосовой уборки."
        )
    return ""


@dataclass
class CatalogSources:
    """Keep read-only HA registries together while assembling each robot."""

    entries: list[Any]
    get_state: Callable
    devices: Mapping[str, Any]
    areas: Mapping[str, Any]
    floors: Mapping[str, Any]
    config: dict[str, Any]
    map_identities: Mapping[str, dict[str, Any]] | None = None


def _map_entity(
    sources: CatalogSources, entry: Any, config: dict[str, Any]
) -> str | None:
    configured = config.get("map_entity_id")
    if not configured:
        return related(sources.entries, entry, "camera", "map")
    same = [
        item
        for item in sources.entries
        if item.entity_id == configured
        and item.device_id == entry.device_id
        and item.platform == "dreame_vacuum"
        and item.domain == "camera"
        and not item.disabled_by
    ]
    return configured if len(same) == 1 else None


def _history_entity(sources: CatalogSources, entry: Any) -> str | None:
    entity_id = related(sources.entries, entry, "sensor", "cleaning_history")
    history = sources.get_state(entity_id) if entity_id else None
    return entity_id if history and history.state not in BAD_STATES else None


@dataclass
class SelectedMap:
    """One camera and cached native mask identity after selected-map validation."""

    entity_id: str | None
    camera: Any
    identity: dict[str, Any] | None
    map_id: str | None
    source_map_id: str | None
    rooms: dict[Any, Any]


def _selected_map(
    sources: CatalogSources, entry: Any, override: dict[str, Any], vacuum: Any
) -> SelectedMap:
    entity_id = _map_entity(sources, entry, override)
    camera = sources.get_state(entity_id) if entity_id else None
    identity = (sources.map_identities or {}).get(entry.entity_id)
    map_id, source_map_id, rooms = _map(
        camera, vacuum, identity["revision"] if identity else None
    )
    if sources.map_identities is not None and (
        not identity or identity["source_map_id"] != source_map_id
    ):
        map_id, source_map_id, rooms = None, None, {}
    expected_map = override.get("saved_map_id")
    if expected_map is not None and str(expected_map) != source_map_id:
        map_id, source_map_id, rooms = None, None, {}
    return SelectedMap(entity_id, camera, identity, map_id, source_map_id, rooms)


def _single_map(vacuum: Any) -> bool:
    """Prove that the selected map is the robot's only available saved map."""
    attrs = vacuum.attributes if vacuum else {}
    maps = attrs.get("maps")
    selected = attrs.get("selected_map_id")
    if not isinstance(maps, list) or selected is None:
        return False
    identities = {
        str(value["id"])
        for value in maps
        if isinstance(value, dict) and value.get("id") is not None
    }
    return identities == {str(selected)} and attrs.get("map_count", 1) == 1


def _map_floor(
    sources: CatalogSources,
    entry: Any,
    device: Any,
    map_config: dict[str, Any],
    vacuum: Any,
) -> tuple[str | None, Any]:
    floor_id = map_config.get("floor_id")
    if floor_id is None and _single_map(vacuum):
        area = sources.areas.get(entry.area_id or device.area_id)
        floor_id = area.floor_id if area else None
    floor = sources.floors.get(floor_id)
    return (floor_id if floor else None), floor


def _map_name(camera: Any) -> str:
    if not camera:
        return ""
    return (
        camera.attributes.get("map_name") or camera.attributes.get("custom_name") or ""
    )


def _map_data_url(selected: SelectedMap) -> str | None:
    if not selected.map_id or not selected.identity or not selected.entity_id:
        return None
    return (
        f"/api/camera_map_data_proxy/{selected.entity_id}"
        f"?saved=true&index={selected.identity['map_index']}"
    )


def _map_properties(
    sources: CatalogSources, entry: Any, device: Any, vacuum: Any
) -> dict[str, Any]:
    override = sources.config.get(entry.entity_id, {})
    selected = _selected_map(sources, entry, override, vacuum)
    map_config = override.get("maps", {}).get(selected.source_map_id, {})
    legacy = (
        override
        if str(override.get("saved_map_id")) == selected.source_map_id
        or _single_map(vacuum)
        else {}
    )
    floor_id, floor = _map_floor(sources, entry, device, map_config, vacuum)
    room_config = {
        "room_aliases": {
            **{
                str(key): value for key, value in legacy.get("room_aliases", {}).items()
            },
            **{
                str(key): value
                for key, value in map_config.get("room_aliases", {}).items()
            },
        },
        "room_areas": map_config.get("room_areas", {}),
    }
    return {
        "floor": floor.name if floor else legacy.get("floor", ""),
        "floor_aliases": _names(
            [
                *_floor_aliases(floor),
                legacy.get("floor"),
                *legacy.get("floor_aliases", []),
            ]
        ),
        "rooms": _rooms(selected.rooms, room_config, sources.areas, floor_id),
        "zones": _zones(override, selected.source_map_id),
        "map_id": selected.map_id,
        "source_map_id": selected.source_map_id,
        "map_entity_id": selected.entity_id,
        "floor_id": floor_id if floor else None,
        "map_name": _map_name(selected.camera),
        "maps": _map_choices(vacuum, override, sources.floors, selected.map_id),
        "map_data_url": _map_data_url(selected),
        "map_mask": selected.identity["mask"]
        if selected.map_id and selected.identity
        else None,
    }


def _robot_names(entry: Any, device: Any, vacuum: Any) -> tuple[str, ...]:
    return _names(
        [
            device.name_by_user,
            entry.name,
            vacuum.attributes.get("friendly_name") if vacuum else None,
            device.name,
            entry.original_name,
        ]
    )


def _mop_properties(vacuum: Any, modes: tuple[str, ...]) -> dict[str, Any]:
    value = vacuum.attributes.get("mop_pad") if vacuum else None
    installed = value if type(value) is bool else None
    reason = None
    if "vacuum_and_mop" not in modes:
        reason = "mop_pads_missing" if installed is False else "mode_unavailable"
    return {"mop_pad_installed": installed, "wet_unavailable_reason": reason}


def _robot(entry: Any, sources: CatalogSources) -> Robot | None:
    device = sources.devices.get(entry.device_id)
    vacuum = sources.get_state(entry.entity_id)
    if not device:
        return None
    override = sources.config.get(entry.entity_id, {})
    names = _robot_names(entry, device, vacuum)
    properties = _map_properties(sources, entry, device, vacuum)
    mode_id = related(sources.entries, entry, "select", "cleaning_mode")
    suction_id = related(sources.entries, entry, "select", "suction_level")
    suction_levels, suction_level = _suction(sources.get_state, suction_id)
    reason = _reason(
        sources.entries,
        sources.get_state,
        entry,
        vacuum,
        properties["map_id"],
        mode_id=mode_id,
    )
    modes = _modes(sources.get_state, mode_id)
    return Robot(
        entity_id=entry.entity_id,
        name=names[0] if names else entry.entity_id,
        aliases=_names(
            [*names[1:], *(entry.aliases or ()), *override.get("aliases", [])]
        ),
        mode_entity_id=mode_id,
        modes=modes,
        history_entity_id=_history_entity(sources, entry),
        available=bool(vacuum and vacuum.state not in BAD_STATES),
        ready=not reason,
        reason=reason,
        suction_entity_id=suction_id,
        suction_levels=suction_levels,
        suction_level=suction_level,
        fan_speeds=_names(vacuum.attributes.get("fan_speed_list", ()))
        if vacuum
        else (),
        controls=native_controls(sources.entries, sources.get_state, entry, related),
        model=getattr(device, "model", None) or "",
        **properties,
        **_mop_properties(vacuum, modes),
    )


def _vacuum_entry(entry: Any) -> bool:
    return (
        entry.domain == "vacuum"
        and entry.platform == "dreame_vacuum"
        and not entry.disabled_by
        and bool(entry.device_id)
    )


def build_catalog(  # noqa: PLR0913 - distinct read-only registries
    entries: Iterable[Any],
    get_state: Callable,
    devices: Mapping[str, Any],
    areas: Mapping[str, Any],
    floors: Mapping[str, Any],
    *,
    config: dict[str, Any],
    map_identities: Mapping[str, dict[str, Any]] | None = None,
) -> tuple[Robot, ...]:
    """Never invent a robot, room ID, selected map, or cleaning-mode capability."""
    sources = CatalogSources(
        list(entries), get_state, devices, areas, floors, config, map_identities
    )
    result = []
    for entry in sources.entries:
        if not _vacuum_entry(entry):
            continue
        robot = _robot(entry, sources)
        if robot:
            result.append(robot)
    return tuple(result)
