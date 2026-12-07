# Copyright (C) 2026 alex-mextner
# ruff: noqa: RUF001 - Russian morphology intentionally uses Cyrillic characters.
"""Deterministic vacuum plans from a registry-derived Russian vocabulary."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any, NoReturn

MAX_TEXT = 1024
MAX_STEPS = 10
MAX_TARGETS = 20
MAX_COORDINATE = 100_000
RECTANGLE_SIZE = 4
MAX_ZONE_NAME = 80
MODES = ("vacuum_only", "vacuum_and_mop")
STATUS_COMMANDS = {"статус", "статус уборки", "что с уборкой"}
CANCEL_COMMANDS = {"отмени очередь", "отменить очередь"}
SEQUENCE_RE = re.compile(r"\b(?:а\s+)?(?:затем|потом|после этого)\b")


class PlanError(ValueError):
    """A request cannot be resolved safely without clarification."""

    def __init__(self, code: str, message: str) -> None:
        """Keep a stable diagnostic code and a user-facing explanation."""
        super().__init__(message)
        self.code = code
        self.message = message


def fail(code: str, message: str) -> NoReturn:
    """Raise a stable planner refusal with a Russian explanation."""
    raise PlanError(code, message)


@dataclass(frozen=True)
class Room:
    """A named segment of one selected robot map."""

    id: int
    name: str
    aliases: tuple[str, ...] = ()
    source_name: str = ""
    area_id: str | None = None
    floor_id: str | None = None
    binding_status: str = "unbound"


@dataclass(frozen=True)
class Zone:
    """An explicitly configured named geometric zone."""

    id: str
    name: str
    zone: tuple[tuple[int, int, int, int], ...]
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class Robot:
    """Read-only robot catalog entry assembled by the HA adapter."""

    entity_id: str
    name: str
    aliases: tuple[str, ...] = ()
    floor: str = ""
    floor_aliases: tuple[str, ...] = ()
    rooms: tuple[Room, ...] = ()
    zones: tuple[Zone, ...] = ()
    map_id: str | None = None
    source_map_id: str | None = None
    map_entity_id: str | None = None
    mode_entity_id: str | None = None
    history_entity_id: str | None = None
    modes: tuple[str, ...] = MODES
    available: bool = True
    ready: bool = False
    reason: str = ""
    floor_id: str | None = None
    map_name: str = ""
    maps: tuple[dict[str, Any], ...] = ()
    map_data_url: str | None = None
    map_mask: dict[str, Any] | None = None
    suction_entity_id: str | None = None
    suction_levels: tuple[str, ...] = ()
    suction_level: str | None = None
    fan_speeds: tuple[str, ...] = ()
    controls: tuple[dict[str, Any], ...] = ()
    model: str = ""
    mop_pad_installed: bool | None = None
    wet_unavailable_reason: str | None = None
    voice_pack: dict[str, Any] | None = None


@dataclass(frozen=True)
class CleanTask:
    """A fully selected immutable target, never raw voice-derived services."""

    robot_entity_id: str
    cleaning_mode: str
    target_type: str
    segments: tuple[int, ...] = ()
    zone: tuple[tuple[int, int, int, int], ...] = ()
    map_id: str | None = None
    label: str = ""
    suction_level: str | None = None
    zone_id: str | None = None
    zone_name: str | None = None

    def as_dict(self) -> dict[str, Any]:
        """Return the service-response and dashboard representation."""
        value = asdict(self)
        if self.zone_id is None:
            value.pop("zone_id")
            value.pop("zone_name")
        return value


def tokens(text: str) -> list[str]:
    """Normalize punctuation and Russian yo without fuzzy substring matches."""
    words = re.findall(r"[a-zа-я0-9]+", text.casefold().replace("ё", "е"))
    return [
        FLOOR_ORDINALS.get(word, word)
        if index + 1 < len(words) and words[index + 1] in FLOOR_WORDS
        else word
        for index, word in enumerate(words)
    ]


def _forms(word: str) -> set[str]:
    irregular = {
        "третий": ("третьего", "третьему", "третьим", "третьем"),
        "санузел": ("санузла", "санузлу", "санузлом", "санузле"),
    }
    result = {word, *irregular.get(word, ())}
    if not re.fullmatch(r"[а-я]+", word):
        return result
    endings = (
        ("ая", ("ой", "ей", "ую", "ою")),
        ("яя", ("ей", "юю", "ею")),
        ("ый", ("ого", "ому", "ым", "ом")),
        ("ий", ("его", "ему", "им", "ем", "ия", "ию", "ием", "ии")),
        ("ой", ("ого", "ому", "ым", "ом")),
        ("я", ("и", "е", "ю", "ей", "ею")),
        ("а", ("ы", "и", "е", "у", "ой", "ою")),
        ("й", ("я", "ю", "ем", "е")),
        ("ь", ("я", "ю", "ем", "е", "и", "ью")),
    )
    for ending, replacements in endings:
        if word.endswith(ending):
            result.update(word[: -len(ending)] + suffix for suffix in replacements)
            return result
    if word[-1] in "бвгджзклмнпрстфхцчшщ":
        result.update(word + suffix for suffix in ("а", "у", "ом", "е", "ы", "и"))
    return result


# Alice can normalize ordinal floor references to digits. Keep this equivalence
# local to the floor noun, leaving numbers and named rooms otherwise untouched.
FLOOR_WORDS = _forms("этаж")
FLOOR_ORDINALS = {
    form: str(number)
    for number, ordinal in enumerate(
        (
            "нулевой",
            "первый",
            "второй",
            "третий",
            "четвертый",
            "пятый",
            "шестой",
            "седьмой",
            "восьмой",
            "девятый",
            "десятый",
        )
    )
    for form in _forms(ordinal)
}


def _word_matches(words: list[str], index: int, part: str) -> bool:
    forms = _forms(part)
    if index + 1 < len(words) and words[index + 1] in FLOOR_WORDS:
        # Retain competing name/alias matches when a floor ordinal became a digit.
        forms |= {FLOOR_ORDINALS[form] for form in forms if form in FLOOR_ORDINALS}
    return words[index] in forms


def _spans(words: list[str], alias: str) -> list[tuple[int, int]]:
    parts = tokens(alias)
    if not parts:
        return []
    return [
        (start, start + len(parts))
        for start in range(len(words) - len(parts) + 1)
        if all(
            _word_matches(words, start + offset, part)
            for offset, part in enumerate(parts)
        )
    ]


def rectangles(value: Any) -> tuple[tuple[int, int, int, int], ...]:
    """Reject malformed or unbounded coordinates before reaching the robot."""
    if not isinstance(value, (list, tuple)) or not 0 < len(value) <= MAX_TARGETS:
        fail("invalid_zone", "Нужна непустая зона уборки.")
    result = []
    for rect in value:
        if (
            not isinstance(rect, (list, tuple))
            or len(rect) != RECTANGLE_SIZE
            or any(type(v) is not int or abs(v) > MAX_COORDINATE for v in rect)
            or rect[0] >= rect[2]
            or rect[1] >= rect[3]
        ):
            fail("invalid_zone", "Координаты зоны уборки некорректны.")
        result.append(tuple(rect))
    return tuple(result)


def _segments(robot: Robot, segments: Any) -> tuple[tuple[int, ...], str]:
    known = {room.id: room.name for room in robot.rooms}
    if not isinstance(segments, (list, tuple)) or not 0 < len(segments) <= MAX_TARGETS:
        fail("unknown_room", "Комната не найдена на текущей карте.")
    if any(type(value) is not int or value not in known for value in segments):
        fail("unknown_room", "Комната не найдена на текущей карте.")
    selected = tuple(sorted(set(segments)))
    return selected, ", ".join(known[value] for value in selected)


def _check_available_mode(robot: Robot, cleaning_mode: str) -> None:
    """Keep a disconnected vacuum's reason ahead of stale mode capabilities."""
    if cleaning_mode not in MODES:
        fail("invalid_mode", "Выберите сухую или влажную уборку.")
    if not robot.available:
        fail("not_ready", robot.reason or "Пылесос недоступен.")
    if not robot.modes:
        fail("not_ready", robot.reason or "Режимы пылесоса недоступны.")
    if cleaning_mode not in robot.modes:
        fail(
            "mode_unavailable",
            "Этот режим сейчас недоступен. Проверьте насадки и настройки уборки.",
        )


def _check_suction(robot: Robot, suction_level: Any) -> None:
    if suction_level is not None and (
        not isinstance(suction_level, str) or suction_level not in robot.suction_levels
    ):
        fail("suction_unavailable", "Выбранная мощность сейчас недоступна.")


def _zone_display_name(
    target_type: str, zone_id: str | None, zone_name: str | None
) -> str | None:
    """Validate the optional display pair without changing target geometry."""
    if zone_id is None and zone_name is None:
        return None
    if (
        target_type != "zone"
        or not isinstance(zone_id, str)
        or re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", zone_id) is None
        or not isinstance(zone_name, str)
        or not 1 <= len(zone_name) <= MAX_ZONE_NAME
        or zone_name != zone_name.strip()
        or not zone_name.isprintable()
    ):
        fail("invalid_zone_label", "Укажите корректные имя и идентификатор зоны.")
    return zone_name


def structured_task(  # noqa: PLR0913 - explicit service contract
    robots: tuple[Robot, ...],
    robot_entity_id: str,
    cleaning_mode: str,
    target_type: str,
    *,
    segments: Any = None,
    zone: Any = None,
    suction_level: str | None = None,
    zone_id: str | None = None,
    zone_name: str | None = None,
) -> CleanTask:
    """Validate UI/service selections using exactly the voice planner's catalog."""
    robot = next((r for r in robots if r.entity_id == robot_entity_id), None)
    if robot is None:
        fail("unknown_robot", "Этот пылесос не найден.")
    _check_available_mode(robot, cleaning_mode)
    _check_suction(robot, suction_level)
    if target_type not in ("all", "segments", "zone"):
        fail("invalid_target", "Неизвестный тип уборки.")
    if (target_type != "segments" and segments) or (target_type != "zone" and zone):
        fail("conflicting_target", "Указаны несовместимые цели уборки.")
    selected: tuple[int, ...] = ()
    area: tuple[tuple[int, int, int, int], ...] = ()
    label = "весь этаж"
    if target_type != "all" and not robot.map_id:
        fail("map_unavailable", "Текущая карта пылесоса недоступна.")
    if target_type == "segments":
        selected, label = _segments(robot, segments)
    if target_type == "zone":
        area, label = rectangles(zone), "выбранная зона"
    if display_name := _zone_display_name(target_type, zone_id, zone_name):
        label = display_name
    return CleanTask(
        robot.entity_id,
        cleaning_mode,
        target_type,
        selected,
        area,
        robot.map_id,
        f"{robot.name}: {label}",
        suction_level,
        zone_id,
        zone_name,
    )


DRY_ACTIONS = {"пропылесось", "пропылесосить", "пылесось"}
DRY_WORDS = _forms("сухая") | _forms("обычная") | DRY_ACTIONS
WET_ACTIONS = {"помой", "помыть", "протри"}


def _combined_mode(words: list[str], dry: set[int], wet: set[int]) -> bool:
    if not dry or not wet:
        return False
    first, last = min(dry | wet), max(dry | wet)
    between = set(words[first + 1 : last])
    connectors = {"и", "плюс", "с"}
    allowed = connectors | _forms("уборка") | _forms("режим")
    return bool(between & connectors) and between <= allowed


def _mode(words: list[str]) -> tuple[str, set[int]]:
    text = " ".join(words)
    if re.search(
        r"только (помой|мой|протри|влажн|мокр)|без (пылесоса|всасывания)", text
    ):
        fail("mop_only_unsupported", "Влажная уборка включает пылесос и мытье вместе.")
    dry = DRY_WORDS
    wet = _forms("влажная") | _forms("мокрая") | WET_ACTIONS | {"мытьем", "мытье"}
    dry_indices = {i for i, word in enumerate(words) if word in dry}
    wet_indices = {i for i, word in enumerate(words) if word in wet}
    for start, end in _spans(words, "без воды"):
        dry_indices.update(range(start, end))
    if (
        dry_indices
        and wet_indices
        and not _combined_mode(words, dry_indices, wet_indices)
    ):
        fail("conflicting_mode", "Укажите один режим для каждого шага уборки.")
    return "vacuum_and_mop" if wet_indices else "vacuum_only", dry_indices | wet_indices


type Mentions = dict[tuple[str, int, int], list[tuple[Robot, Room | Zone | None]]]


def _vocabulary(robot: Robot) -> list[tuple[str, str, Room | Zone | None]]:
    groups: list[tuple[str, str, Room | Zone | None]] = [
        ("robot", alias, None) for alias in (robot.name, *robot.aliases)
    ]
    groups.extend(
        ("floor", alias, None) for alias in (robot.floor, *robot.floor_aliases)
    )
    for room in robot.rooms:
        groups.extend(("room", alias, room) for alias in (room.name, *room.aliases))
    for zone in robot.zones:
        groups.extend(("zone", alias, zone) for alias in (zone.name, *zone.aliases))
    return groups


def _robot_mentions(words: list[str], robot: Robot) -> Mentions:
    result: Mentions = {}
    for kind, alias, target in _vocabulary(robot):
        for start, end in _spans(words, alias):
            result.setdefault((kind, start, end), []).append((robot, target))
    return result


def _inside_longer(key: tuple[str, int, int], result: Mentions) -> bool:
    return any(
        key[0] == other[0]
        and other[1] <= key[1]
        and other[2] >= key[2]
        and other != key
        for other in result
    )


def _mentions(words: list[str], robots: tuple[Robot, ...]) -> Mentions:
    result: Mentions = {}
    for robot in robots:
        for key, values in _robot_mentions(words, robot).items():
            result.setdefault(key, []).extend(values)
    return {
        key: values for key, values in result.items() if not _inside_longer(key, result)
    }


SEND_ACTIONS = {"отправь", "отправить"}
PERFORM_ACTIONS = {"сделай", "сделать"}
ACTIVATION_SUFFIX_ACTIONS = PERFORM_ACTIONS | {"убраться", "убираться", "пропылесосить"}
START_ACTIONS = {
    "запусти",
    "запустить",
    "включи",
    "включить",
    "начни",
    "начать",
} | SEND_ACTIONS
ACTIONS = (
    START_ACTIONS
    | PERFORM_ACTIONS
    | {"убери", "убрать", "уберись", "убраться", "убираться"}
    | DRY_ACTIONS
    | WET_ACTIONS
)
REQUEST_FILLER = {
    "алиса",
    "пожалуйста",
    "попроси",
    "попросить",
    "на",
    "в",
    "во",
    "и",
    "плюс",
    "с",
    "для",
    "мне",
    "мой",
    "моего",
}
FILLER = REQUEST_FILLER | {"там"} | ACTIONS
for _word in ("уборка", "режим", "пылесос", "робот", "пол", "комната"):
    FILLER |= _forms(_word)


@dataclass
class Clause:
    """Keep one clause's recognized vocabulary and unconsumed target words."""

    words: list[str]
    mode: str
    consumed: set[int]
    mentions: Mentions
    whole: set[int]


def _inside_robot(mentions: Mentions, start: int, end: int) -> bool:
    return any(
        kind == "robot"
        and left <= start
        and end <= right
        and (left, right) != (start, end)
        for kind, left, right in mentions
    )


def _whole_indices(words: list[str], mentions: Mentions) -> set[int]:
    result: set[int] = set()
    for phrase in ("везде", "весь дом", "всем доме", "весь этаж", "полностью"):
        for start, end in _spans(words, phrase):
            if not _inside_robot(mentions, start, end):
                result.update(range(start, end))
    return result


def _check_target_prepositions(clause: Clause) -> None:
    targets = clause.whole | {
        i for i in clause.consumed if clause.words[i] not in ACTIONS
    }
    for kind, start, end in clause.mentions:
        if kind != "robot" and not _inside_robot(clause.mentions, start, end):
            targets.update(range(start, end))
    for index, word in enumerate(clause.words):
        if (
            word in {"в", "во", "на", "с", "для"}
            and not _inside_robot(clause.mentions, index, index + 1)
            and not any(target > index for target in targets)
        ):
            fail("missing_target", "Назовите цель уборки полностью.")


def _mode_scope_marker(clause: Clause, index: int) -> bool:
    if any(
        start <= index < end and kind != "robot" for kind, start, end in clause.mentions
    ):
        return False
    predicates = ACTIONS | _forms("пылесос") | _forms("уборка")
    return index in clause.consumed or clause.words[index] in predicates


def _scope_predicates(clause: Clause, start: int, end: int) -> set[str]:
    return {
        clause.words[index]
        for index in range(start, end)
        if _mode_scope_marker(clause, index)
    }


def _instrumental_modifier(predicates: set[str]) -> bool:
    adjectives = {"влажной", "влажною", "мокрой", "мокрою"}
    nouns = {"уборкой", "уборкою", "мытьем"}
    return predicates <= adjectives | nouns and bool(predicates & nouns)


def _generic_prefix(clause: Clause, end: int, predicates: set[str]) -> bool:
    verbs = ACTIONS - DRY_ACTIONS - WET_ACTIONS
    if not predicates <= verbs | _forms("пылесос") | _forms("уборка"):
        return False
    return any(
        clause.words[index] in verbs
        and not any(start <= index < stop for _kind, start, stop in clause.mentions)
        for index in range(end)
    )


def _shared_outer_mode(clause: Clause, start: int, end: int) -> bool:
    prefix = _scope_predicates(clause, 0, start)
    suffix = _scope_predicates(clause, end, len(clause.words))
    prefix_mode = _mode(clause.words[:start])[0] if prefix else None
    suffix_mode = _mode(clause.words[end:])[0] if suffix else None
    if {prefix_mode, suffix_mode} - {None} == {clause.mode}:
        return prefix_mode is not None or clause.mode == "vacuum_only"
    if clause.mode != "vacuum_and_mop":
        return False
    # A generic cleaning request can take a shared trailing mode modifier, not a
    # separate action. Conversely, a leading mode can take a trailing start.
    trailing_modifier = (
        prefix_mode == "vacuum_only"
        and _generic_prefix(clause, start, prefix)
        and suffix_mode == "vacuum_and_mop"
        and _instrumental_modifier(suffix)
    )
    trailing_start = (
        prefix_mode == "vacuum_and_mop"
        and not prefix & ACTIONS
        and suffix_mode == "vacuum_only"
        and suffix <= START_ACTIONS
    )
    return trailing_modifier or trailing_start


def _check_shared_mode(
    clause: Clause, spans: list[tuple[int, int]], target_count: int
) -> None:
    if (
        len(spans) != target_count
        or _scope_predicates(clause, spans[0][1], spans[-1][0])
        or not _shared_outer_mode(clause, spans[0][0], spans[-1][1])
    ):
        fail(
            "conflicting_mode",
            "Укажите общий режим перед списком комнат или порядок: сначала, затем.",
        )


def _check_mode_scope(clause: Clause, selected: Robot) -> None:
    mentions = {
        key: values
        for key, values in clause.mentions.items()
        if key[0] in {"room", "zone"}
    }
    targets = {
        (kind, target.id)
        for (kind, _start, _end), values in mentions.items()
        for robot, target in values
        if target is not None and robot.entity_id == selected.entity_id
    }
    if len(targets) <= 1:
        return
    spans = sorted({(start, end) for _kind, start, end in mentions})
    _check_shared_mode(clause, spans, len(targets))


def _check_label_roles(clause: Clause) -> None:
    robots = [(start, end) for kind, start, end in clause.mentions if kind == "robot"]
    for kind, start, end in clause.mentions:
        target_overlap = kind in {"room", "zone"} and any(
            start < robot_end and robot_start < end for robot_start, robot_end in robots
        )
        floor_overlap = kind == "floor" and (start, end) in robots
        whole_overlap = kind == "robot" and set(range(start, end)) <= clause.whole
        mode_overlap = any(start <= index < end for index in clause.consumed)
        if target_overlap or floor_overlap or whole_overlap or mode_overlap:
            fail(
                "ambiguous_name",
                "Название совпадает с целью или режимом уборки. "
                "Используйте однозначные имена или псевдонимы в Home Assistant.",
            )


def _take_activation_action(words: list[str]) -> str | None:
    """Remove at most one whitelisted action from a selector boundary."""
    action = None
    if words and words[0] in START_ACTIONS:
        action = words.pop(0)
    if words and words[-1] in ACTIVATION_SUFFIX_ACTIONS and action is None:
        action = words.pop()
    return action


def activation_target(
    text: str, robots: tuple[Robot, ...]
) -> tuple[list[str], str | None]:
    """Accept only registry selectors and one generic action in a skill name."""
    if not robots:
        fail("no_robots", "Пылесосы еще не подключены.")
    words = tokens(text)
    action = _take_activation_action(words)
    if not words or set(words) & (ACTIONS | {"сначала", "затем", "потом", "после"}):
        fail("invalid_activation", "Уточните имя пылесоса и команду уборки.")
    mode, consumed = _mode(words)
    mentions = _mentions(words, robots)
    clause = Clause(words, mode, consumed, mentions, _whole_indices(words, mentions))
    _check_label_roles(clause)
    _check_target_prepositions(clause)
    if (
        consumed
        or clause.whole
        or any(kind in {"room", "zone"} for kind, _start, _end in mentions)
    ):
        fail(
            "invalid_activation",
            "В имени навыка не должно быть комнат или режимов уборки.",
        )
    covered = {index for _kind, start, end in mentions for index in range(start, end)}
    filler = _forms("пылесос") | _forms("робот") | {"на", "в", "во", "пожалуйста"}
    if any(
        index not in covered and word not in filler for index, word in enumerate(words)
    ):
        fail("unknown_robot", "Не удалось распознать имя пылесоса в обращении.")
    if not covered and not set(words) & (_forms("пылесос") | _forms("робот")):
        fail("unknown_robot", "Уточните имя пылесоса в обращении.")
    return words, action


def activation_robot(text: str, robots: tuple[Robot, ...]) -> Robot:
    """Resolve a validated robot or floor selector without constructing a clean task."""
    words, _action = activation_target(text, robots)
    clause = Clause(words, "vacuum_only", set(), _mentions(words, robots), set())
    return _select_robot(clause, robots, None)


def cancellation_target(
    text: str, robots: tuple[Robot, ...]
) -> tuple[bool, str | None]:
    """Retain an explicit robot selector; only a bare cancellation is global."""
    words = tokens(text)
    for command in CANCEL_COMMANDS:
        action = tokens(command)
        if words == action:
            return True, None
        if words[: len(action)] == action:
            target = words[len(action) :]
        elif words[-len(action) :] == action:
            target = words[: -len(action)]
        else:
            continue
        return True, activation_robot(" ".join(target), robots).entity_id
    return False, None


def has_robot_target(text: str, robots: tuple[Robot, ...]) -> bool:
    """Recognize an explicit catalog robot without inventing a session default."""
    return any(
        kind == "robot" for kind, _start, _end in _mentions(tokens(text), robots)
    )


def has_floor_target(text: str, robots: tuple[Robot, ...]) -> bool:
    """Recognize an explicit floor outside a robot's own registered name."""
    mentions = _mentions(tokens(text), robots)
    return any(
        kind == "floor" and not _inside_robot(mentions, start, end)
        for kind, start, end in mentions
    )


def has_whole_target(text: str, robots: tuple[Robot, ...]) -> bool:
    """Recognize supported whole-map phrases without expanding unknown rooms."""
    words = tokens(text)
    return bool(_whole_indices(words, _mentions(words, robots)))


def has_spatial_target(text: str, robots: tuple[Robot, ...]) -> bool:
    """Recognize catalog locations with the planner's exact label rules."""
    mentions = _mentions(tokens(text), robots)
    return any(
        kind in {"room", "zone"}
        or (kind == "floor" and not _inside_robot(mentions, start, end))
        for kind, start, end in mentions
    )


def first_step_robot(
    text: str, robots: tuple[Robot, ...], *, robot_entity_id: str | None = None
) -> Robot:
    """Resolve the first clause's robot without dispatching or inventing a default."""
    words = tokens(text)
    if words[:1] == ["сначала"]:
        words = words[1:]
    first = SEQUENCE_RE.split(" ".join(words), maxsplit=1)[0]
    return _select_robot(
        _prepare_clause(first, robots), robots, None, robot_entity_id=robot_entity_id
    )


def _prepare_clause(text: str, robots: tuple[Robot, ...]) -> Clause:
    words = tokens(text)
    if not words or words[-1] in {"в", "во", "на", "с", "для"}:
        fail("missing_target", "Назовите цель уборки полностью.")
    if set(words) & PERFORM_ACTIONS and not set(words) & _forms("уборка"):
        fail("missing_action", "Скажите, какую уборку нужно выполнить.")
    mode, consumed = _mode(words)
    mentions = _mentions(words, robots)
    if not (set(words) & ACTIONS or consumed):
        fail("missing_action", "Скажите, какую уборку нужно выполнить.")
    if set(words) & _forms("комната") and not any(k[0] == "room" for k in mentions):
        fail("missing_target", "Назовите комнату для уборки.")
    clause = Clause(words, mode, consumed, mentions, _whole_indices(words, mentions))
    _check_label_roles(clause)
    _check_target_prepositions(clause)
    return clause


def _check_unknown(clause: Clause) -> None:
    consumed = (
        clause.consumed
        | clause.whole
        | {
            index
            for _kind, start, end in clause.mentions
            for index in range(start, end)
        }
    )
    unknown = [
        word
        for i, word in enumerate(clause.words)
        if i not in consumed and word not in FILLER
    ]
    if unknown:
        fail(
            "unknown_target",
            "Не удалось распознать цель уборки. Уточните имя, этаж или комнату.",
        )


def _context_candidates(
    clause: Clause, robots: tuple[Robot, ...], robot_entity_id: str | None
) -> set[str]:
    """Apply stable first-clause context only when no explicit selector overrides it."""
    candidates = {robot.entity_id for robot in robots}
    explicit = any(kind in {"robot", "floor"} for kind, _start, _end in clause.mentions)
    if robot_entity_id is None or explicit:
        return candidates
    if not isinstance(robot_entity_id, str) or robot_entity_id not in candidates:
        fail("unknown_robot", "Выбранный пылесос больше не найден.")
    return {robot_entity_id}


def _select_robot(
    clause: Clause,
    robots: tuple[Robot, ...],
    previous: CleanTask | None,
    *,
    robot_entity_id: str | None = None,
) -> Robot:
    candidates = _context_candidates(clause, robots, robot_entity_id)
    for values in clause.mentions.values():
        candidates &= {robot.entity_id for robot, _ in values}
    if not clause.mentions and previous:
        candidates &= {previous.robot_entity_id}
    if not candidates:
        fail("conflicting_target", "Имя пылесоса, этаж и комната не совпадают.")
    _check_unknown(clause)
    if len(candidates) != 1:
        fail("ambiguous_robot", "Какой пылесос или этаж нужно убрать?")
    return next(robot for robot in robots if robot.entity_id in candidates)


def _target_for_span(
    robot: Robot, values: list[tuple[Robot, Room | Zone | None]]
) -> Room | Zone | None:
    selected = {
        target.id: target
        for owner, target in values
        if owner.entity_id == robot.entity_id and target is not None
    }
    if len(selected) > 1:
        fail(
            "ambiguous_room",
            "Это название подходит нескольким комнатам или зонам. Уточните его.",
        )
    return next(iter(selected.values()), None)


def _targets(clause: Clause, robot: Robot) -> tuple[set[int], dict[str, Zone]]:
    rooms: set[int] = set()
    zones: dict[str, Zone] = {}
    for values in clause.mentions.values():
        target = _target_for_span(robot, values)
        if isinstance(target, Room):
            rooms.add(target.id)
        elif isinstance(target, Zone):
            zones[target.id] = target
    if (rooms and zones) or (clause.whole and (rooms or zones)):
        fail("conflicting_target", "Укажите комнаты или зону отдельно.")
    return rooms, zones


def _inherit_target(
    robots: tuple[Robot, ...], robot: Robot, mode: str, previous: CleanTask | None
) -> CleanTask:
    if previous is None or previous.robot_entity_id != robot.entity_id:
        fail("missing_target", "Уточните, в какой комнате нужна уборка.")
    return structured_task(
        robots,
        robot.entity_id,
        mode,
        previous.target_type,
        segments=previous.segments,
        zone=previous.zone,
    )


def _clause(
    text: str,
    robots: tuple[Robot, ...],
    previous: CleanTask | None,
    *,
    robot_entity_id: str | None = None,
) -> CleanTask:
    clause = _prepare_clause(text, robots)
    robot = _select_robot(clause, robots, previous, robot_entity_id=robot_entity_id)
    rooms, zones = _targets(clause, robot)
    _check_mode_scope(clause, robot)
    if rooms:
        return structured_task(
            robots, robot.entity_id, clause.mode, "segments", segments=sorted(rooms)
        )
    if zones:
        return structured_task(
            robots,
            robot.entity_id,
            clause.mode,
            "zone",
            zone=[rect for zone in zones.values() for rect in zone.zone],
        )
    explicit_floor = any(
        kind == "floor" and not _inside_robot(clause.mentions, start, end)
        for kind, start, end in clause.mentions
    )
    if "там" in clause.words or (previous and not clause.whole and not explicit_floor):
        return _inherit_target(robots, robot, clause.mode, previous)
    if set(clause.words) & SEND_ACTIONS and not (clause.whole or clause.consumed):
        fail("missing_target", "Уточните, куда отправить пылесос на уборку.")
    return structured_task(robots, robot.entity_id, clause.mode, "all")


def plan_text(
    text: str, robots: tuple[Robot, ...], *, robot_entity_id: str | None = None
) -> list[CleanTask]:
    """Resolve every step before exposing any executable plan."""
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT:
        fail("invalid_text", "Скажите, что и где нужно убрать.")
    if not robots:
        fail("no_robots", "Пылесосы еще не подключены.")
    cleaned = re.sub(r"^\s*(алиса\W+)?сначала\s+", "", text.casefold())
    clauses = SEQUENCE_RE.split(cleaned)
    if len(clauses) > MAX_STEPS or any(not part.strip() for part in clauses):
        fail("invalid_sequence", "Уточните последовательность уборки.")
    tasks: list[CleanTask] = []
    for clause in clauses:
        tasks.append(
            _clause(
                clause,
                robots,
                tasks[-1] if tasks else None,
                robot_entity_id=robot_entity_id if not tasks else None,
            )
        )
    return tasks
