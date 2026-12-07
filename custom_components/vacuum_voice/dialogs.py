# Copyright (C) 2026 alex-mextner
"""Request-scoped Yandex Dialogs protocol on a separate private webhook."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from .core import (
    ACTIONS,
    CANCEL_COMMANDS,
    DRY_ACTIONS,
    MAX_TEXT,
    REQUEST_FILLER,
    SEQUENCE_RE,
    STATUS_COMMANDS,
    PlanError,
    Robot,
    activation_robot,
    activation_target,
    cancellation_target,
    fail,
    first_step_robot,
    has_floor_target,
    has_robot_target,
    has_spatial_target,
    has_whole_target,
    tokens,
)

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

MAX_REQUESTS = 512
REPLAY_TTL = 24 * 60 * 60
CONVERSATION_TTL = 5 * 60
IDENTITY_LIMIT = 256
RESPONSE_TIMEOUT = 3.5
MAX_RESPONSE_TEXT = 1024
# Cleaning nouns, actions and targets remain meaningful beyond grammatical fillers.
ACTIVATION_FILLER = REQUEST_FILLER | {"а"}  # noqa: RUF001 - Russian.


class DialogsDeniedError(ValueError):
    """Malformed or unauthorized public input, never forwarded to services."""


def _validate_new_session(session: dict[str, Any]) -> None:
    if "new" in session and type(session["new"]) is not bool:
        raise DialogsDeniedError


def _original_utterance(request: dict[str, Any]) -> str | None:
    """Validate a supplied protocol field before recovery branch shortcuts."""
    original = request.get("original_utterance")
    if "original_utterance" in request and (
        not isinstance(original, str) or len(original) > MAX_TEXT
    ):
        raise DialogsDeniedError
    return original


def _activation_prefix(prefix: list[str], *, launch: bool = False) -> list[str]:
    """Strip only documented invocation wrappers, preserving the skill selector."""
    if prefix[:1] == ["алиса"]:
        prefix = prefix[1:]
    if not prefix:
        return []
    if launch:
        for invocation in (
            ("запусти", "навык"),
            ("запусти", "чат", "с"),  # noqa: RUF001 - Russian preposition.
            ("давай", "поиграем", "в"),
            ("сыграем", "в"),
        ):
            if prefix[: len(invocation)] == list(invocation):
                return prefix[len(invocation) :]
    for invocation in (("попроси",), ("скажи",), ("спроси", "у"), ("узнай", "у")):  # noqa: RUF001 - Russian preposition.
        if prefix[: len(invocation)] != list(invocation):
            continue
        target = prefix[len(invocation) :]
        if target[:1] in (["навык"], ["навыка"], ["навыку"]):
            target = target[1:]
        return target
    error_code = "invalid_activation"
    raise PlanError(error_code, "Уточните обращение к пылесосу и команду уборки.")


def voice_preview(text: str) -> tuple[str, bool]:
    """Keep an explicit command check read-only even in a full invocation."""
    words = tokens(text)
    for index in range(len(words) - 1):
        if words[index : index + 2] in (
            ["проверь", "команду"],
            ["проверку", "команды"],
        ):
            return " ".join((*words[:index], *words[index + 2 :])), True
    return text, False


def voice_preview_message(plan: list[dict[str, Any]]) -> str:
    """Keep every step and target explicit within the Dialogs response budget."""
    actions = {"vacuum_only": "сухая уборка", "vacuum_and_mop": "влажная уборка"}
    labels = "; ".join(
        f"{task['label']}, {actions[task['cleaning_mode']]}" for task in plan
    )
    message = f"Проверка: {labels}. Уборка не запущена."
    if len(message) <= MAX_RESPONSE_TEXT:
        return message
    targets: list[dict[str, Any]] = []
    steps = []
    for index, task in enumerate(plan, 1):
        target = {
            key: value
            for key, value in task.items()
            if key not in {"cleaning_mode", "suction_level"}
        }
        if target not in targets:
            targets.append(target)
        steps.append(
            f"{index}. {actions[task['cleaning_mode']]}, "
            f"цель {targets.index(target) + 1}"
        )
    labels = "; ".join(
        f"Цель {index} — {target['label']}" for index, target in enumerate(targets, 1)
    )
    message = f"Проверка: {labels}. Шаги: {'; '.join(steps)}. Уборка не запущена."
    if len(message) > MAX_RESPONSE_TEXT:
        fail(
            "preview_too_long",
            "Полный план не помещается в один ответ. "
            "Сократите команду и повторите проверку. Уборка не запущена.",
        )
    return message


def _preview_command(text: str, *, preview: bool) -> str:
    return f"проверь команду {text}" if preview else text


def _specific_selector(words: list[str], robots: tuple[Robot, ...]) -> list[str]:
    """Scope an invocation only when its selector names a catalog robot or floor."""
    text = " ".join(words)
    return (
        words
        if has_robot_target(text, robots) or has_spatial_target(text, robots)
        else []
    )


def _launch_scope(
    original: str | None, robots: tuple[Robot, ...]
) -> tuple[str | None, bool]:
    """Only a validated generic launch grants a one-utterance global privilege."""
    if not original:
        return None, False
    target = _activation_prefix(tokens(original), launch=True)
    if not target:
        return None, False
    selector, _action = activation_target(" ".join(target), robots)
    selector = _specific_selector(selector, robots)
    if selector:
        return activation_robot(" ".join(selector), robots).entity_id, False
    return None, True


def _validate_selection(entity_id: str | None, robots: tuple[Robot, ...]) -> None:
    if entity_id is not None and not any(
        robot.entity_id == entity_id for robot in robots
    ):
        fail(
            "selection_changed",
            "Выбранный пылесос недоступен. Назовите пылесос заново.",
        )


def _selection_after_command(
    text: str, entity_id: str | None, robots: tuple[Robot, ...]
) -> str | None:
    """Resolve a robot using explicit input or the stable entity default."""
    try:
        return first_step_robot(text, robots, robot_entity_id=entity_id).entity_id
    except PlanError:
        return entity_id


@dataclass(frozen=True, slots=True)
class _Conversation:
    """Bounded session state separates the selected robot from its accepted queue."""

    identity: int
    robot_entity_id: str | None
    selected_message_id: int
    accepted_queue_id: str | None = None
    accepted_message_id: int = -1
    global_cancel_allowed: bool = False


@dataclass(frozen=True, slots=True)
class _RequestScope:
    """Freeze callback scope and conversation ownership before any execution await."""

    session_key: tuple[str, str, str]
    conversation_id: int
    message_id: int
    robot_entity_id: str | None = None
    accepted_queue_id: str | None = None
    preview: bool = False
    cancelling: bool = False
    explicit_global_cancel: bool = False
    global_cancel_allowed: bool = False


def _continue_activation(
    text: str, entity_id: str | None, robots: tuple[Robot, ...]
) -> str:
    """Infer only an omitted cleaning action; entity scope is passed separately."""
    command, preview = voice_preview(text)
    words = tokens(command)
    if words[:1] == ["сначала"]:
        words = words[1:]
    first = SEQUENCE_RE.split(" ".join(words), maxsplit=1)[0]
    if not (has_robot_target(first, robots) or has_floor_target(first, robots)):
        _validate_selection(entity_id, robots)
    if not set(tokens(first)) & ACTIONS and (
        has_spatial_target(first, robots) or has_whole_target(first, robots)
    ):
        words.insert(0, "убери")
    return _preview_command(" ".join(words), preview=preview)


def _activation_command(
    text: str, original: Any, new_session: Any, robots: tuple[Robot, ...]
) -> str:
    """Retain a named skill target only beside the unchanged command suffix."""
    if new_session is not True or original is None or not text:
        return text
    words, command = tokens(original), tokens(text)
    if words == command:
        return text
    if not command or words[-len(command) :] != command:
        error_code = "invalid_activation"
        raise PlanError(
            error_code,
            "Уточните обращение и команду: их тексты не совпали.",
        )
    target = _activation_prefix(words[: -len(command)])
    if not target:
        return text
    target_text, activation_preview = voice_preview(" ".join(target))
    selector, action = activation_target(target_text, robots)
    stripped, command_preview = voice_preview(text)
    preview = activation_preview or command_preview
    command = tokens(stripped)
    if " ".join(command) in STATUS_COMMANDS | CANCEL_COMMANDS:
        selector = _specific_selector(selector, robots)
        return _preview_command(" ".join((*selector, *command)), preview=preview)
    if command[:1] == ["сначала"]:
        command = command[1:]
    first = SEQUENCE_RE.split(" ".join(command), maxsplit=1)[0]
    content = set(tokens(first)) - ACTIVATION_FILLER
    if not content and not has_spatial_target(first, robots):
        fail("invalid_sequence", "Уточните первый шаг уборки.")
    if action and (action in DRY_ACTIONS or not content & ACTIONS):
        selector.append(action)
    return _preview_command(" ".join((*selector, *command)), preview=preview)


@dataclass(frozen=True, slots=True)
class _RequestRecord:
    """Bind one replay identity to its execution and observable completion."""

    fingerprint: str
    created_at: float
    task: asyncio.Future[dict[str, Any]]
    observation: dict[str, Any]
    scope: _RequestScope | None


def _cancellation_invocation(
    text: str, original: str | None, robots: tuple[Robot, ...]
) -> tuple[str, bool]:
    """Retain matching cancellation intent without restoring conversation scope."""
    words, command = tokens(original or ""), tokens(text)
    if (
        " ".join(command) not in CANCEL_COMMANDS
        or len(words) <= len(command)
        or words[-len(command) :] != command
    ):
        return text, False
    target = _activation_prefix(words[: -len(command)])
    if not target:
        return text, False
    target_text, preview = voice_preview(" ".join(target))
    selector, _action = activation_target(target_text, robots)
    selector = _specific_selector(selector, robots)
    text = _preview_command(" ".join((*selector, *command)), preview=preview)
    return text, not preview and not selector


def _cancellation_scope(
    scope: _RequestScope,
    conversation: _Conversation,
    robots: tuple[Robot, ...],
    *,
    explicit_entity_id: str | None,
    continue_prompt: bool,
) -> _RequestScope:
    """Keep per-request intent distinct from a remembered robot or accepted queue."""
    if (
        scope.explicit_global_cancel
        and not scope.preview
        and explicit_entity_id is None
    ):
        return replace(scope, cancelling=True)
    if (
        not scope.preview
        and explicit_entity_id is None
        and conversation.robot_entity_id is None
        and conversation.accepted_queue_id is None
        and not scope.global_cancel_allowed
    ):
        fail(
            "missing_cancel_scope",
            "Назовите пылесос, очередь которого нужно отменить.",
        )
    if explicit_entity_id is None and continue_prompt:
        if not scope.preview and conversation.accepted_queue_id:
            return replace(
                scope,
                accepted_queue_id=conversation.accepted_queue_id,
                cancelling=True,
            )
        _validate_selection(conversation.robot_entity_id, robots)
        scope = replace(scope, robot_entity_id=conversation.robot_entity_id)
    return replace(scope, cancelling=not scope.preview)


class Dialogs:
    """Coalesce retries while retaining an in-flight physical dispatch on timeout."""

    def __init__(  # noqa: PLR0913 - explicit protocol, executor and observation dependencies
        self,
        skill_id: str,
        user_ids: set[str],
        command: Callable[..., Awaitable[dict[str, Any]]],
        *,
        timeout: float = RESPONSE_TIMEOUT,
        catalog: Callable[[], tuple[Robot, ...]] | None = None,
        on_update: Callable[[], None] | None = None,
    ) -> None:
        """Keep bounded request replay state separate from robot ownership."""
        self.skill_id, self.user_ids, self.command = skill_id, user_ids, command
        self.timeout = timeout
        self.catalog = catalog
        self.requests: dict[tuple[str, str, str, int], _RequestRecord] = {}
        self.contexts: dict[tuple[str, str, str], tuple[_Conversation, float]] = {}
        self._next_conversation_id = 0
        self.on_update = on_update
        self.last_request: dict[str, Any] = {}

    def close(self) -> None:
        """Release request tasks only when Home Assistant itself is shutting down."""
        for record in self.requests.values():
            if not record.task.done():
                record.task.cancel()
        self.requests.clear()
        self.contexts.clear()
        self.last_request.clear()

    def _request(
        self, data: Any
    ) -> tuple[tuple[str, str, str, int], str, tuple[Robot, ...]]:
        if not isinstance(data, dict) or data.get("version") != "1.0":
            raise DialogsDeniedError
        session, request = data.get("session"), data.get("request")
        if not isinstance(session, dict) or not isinstance(request, dict):
            raise DialogsDeniedError
        user = session.get("user")
        if (
            not self.skill_id
            or not self.user_ids
            or session.get("skill_id") != self.skill_id
            or not isinstance(user, dict)
            or user.get("user_id") not in self.user_ids
        ):
            raise DialogsDeniedError
        session_id, message_id = session.get("session_id"), session.get("message_id")
        text = request.get("command")
        if (
            not isinstance(session_id, str)
            or not 0 < len(session_id) <= IDENTITY_LIMIT
            or type(message_id) is not int
            or message_id < 0
            or request.get("type") != "SimpleUtterance"
            or not isinstance(text, str)
            or len(text) > MAX_TEXT
        ):
            raise DialogsDeniedError
        _validate_new_session(session)
        _original_utterance(request)
        robots = self.catalog() if self.catalog else ()
        key = (self.skill_id, user["user_id"], session_id, message_id)
        return key, text, robots

    def _consume_global_cancel(self, session: dict[str, Any], text: str) -> bool:
        """Consume before normalization failures or awaits; retries never enter here."""
        key = (self.skill_id, session["user"]["user_id"], session["session_id"])
        context = self.contexts.get(key)
        if not text.strip() or context is None:
            return False
        conversation, seen = context
        self.contexts[key] = (
            replace(conversation, global_cancel_allowed=False),
            seen,
        )
        return (
            conversation.global_cancel_allowed
            and session.get("new") is not True
            and time.monotonic() - seen < CONVERSATION_TTL
        )

    def _session_command(
        self,
        session: dict[str, Any],
        request: dict[str, Any],
        robots: tuple[Robot, ...],
        *,
        global_cancel_allowed: bool,
    ) -> tuple[str, _RequestScope]:
        """Capture the authorized conversation and its stable identity."""
        text, original = request["command"], request.get("original_utterance")
        now = time.monotonic()
        self.contexts = {
            key: value
            for key, value in self.contexts.items()
            if now - value[1] < CONVERSATION_TTL
        }
        session_key = (self.skill_id, session["user"]["user_id"], session["session_id"])
        new_session = session.get("new") is True
        if new_session:
            self.contexts.pop(session_key, None)
        continued = session_key in self.contexts
        text = _activation_command(text.strip(), original, new_session, robots)
        text, explicit_global_cancel = _cancellation_invocation(text, original, robots)
        if not continued:
            if len(self.contexts) >= MAX_REQUESTS:
                fail("too_many_requests", "Слишком много запросов. Попробуйте позже.")
            entity_id, launch_global = (
                _launch_scope(original, robots)
                if new_session and not text
                else (None, False)
            )
            self._next_conversation_id += 1
            self.contexts[session_key] = (
                _Conversation(
                    self._next_conversation_id,
                    entity_id,
                    session["message_id"],
                    global_cancel_allowed=launch_global,
                ),
                now,
            )
        conversation, _seen = self.contexts[session_key]
        scope = _RequestScope(
            session_key,
            conversation.identity,
            session["message_id"],
            preview=voice_preview(text)[1],
            explicit_global_cancel=explicit_global_cancel,
            global_cancel_allowed=global_cancel_allowed,
        )
        return self._followup_command(scope, text, robots, continue_prompt=continued)

    def _followup_command(
        self,
        scope: _RequestScope,
        text: str,
        robots: tuple[Robot, ...],
        *,
        continue_prompt: bool,
    ) -> tuple[str, _RequestScope]:
        conversation, seen = self.contexts[scope.session_key]
        command, _preview = voice_preview(text)
        cancelling, explicit_entity_id = cancellation_target(command, robots)
        if cancelling:
            return text, _cancellation_scope(
                scope,
                conversation,
                robots,
                explicit_entity_id=explicit_entity_id,
                continue_prompt=continue_prompt,
            )
        if not text or " ".join(tokens(command)) in STATUS_COMMANDS:
            return text, scope
        if continue_prompt:
            text = _continue_activation(text, conversation.robot_entity_id, robots)
        entity_id = _selection_after_command(
            voice_preview(text)[0], conversation.robot_entity_id, robots
        )
        if not scope.preview:
            self.contexts[scope.session_key] = (
                replace(
                    conversation,
                    robot_entity_id=entity_id,
                    selected_message_id=scope.message_id,
                ),
                seen,
            )
        return text, replace(scope, robot_entity_id=entity_id)

    @staticmethod
    def response(text: str) -> dict[str, Any]:
        """Return the documented Dialogs envelope; no shared mutable response."""
        return {
            "version": "1.0",
            "response": {"text": text[:MAX_RESPONSE_TEXT], "end_session": False},
        }

    def _newer_request_exists(self, key: tuple[str, str, str, int]) -> bool:
        """Derive session ordering from bounded, unexpired replay records."""
        return any(
            previous[:3] == key[:3] and previous[3] > key[3]
            for previous in self.requests
        )

    async def handle(self, data: Any) -> dict[str, Any]:
        """Authenticate and deduplicate before changing conversation context."""
        key, _text, robots = self._request(data)
        request = data["request"]
        fingerprint = hashlib.sha256(
            json.dumps(
                [
                    request.get("command"),
                    request.get("original_utterance"),
                    data["session"].get("new"),
                ],
                ensure_ascii=False,
            ).encode()
        ).hexdigest()
        now = time.monotonic()
        self.requests = {
            key: record
            for key, record in self.requests.items()
            if not record.task.done() or now - record.created_at < REPLAY_TTL
        }
        record = self.requests.get(key)
        if record:
            if fingerprint != record.fingerprint:
                raise DialogsDeniedError
            task = record.task
        else:
            if self._newer_request_exists(key):
                raise DialogsDeniedError
            task, observation, scope = self._start_request(data, robots)
            if len(self.requests) < MAX_REQUESTS:
                self.requests[key] = _RequestRecord(
                    fingerprint, now, task, observation, scope
                )
        try:
            result = await asyncio.wait_for(asyncio.shield(task), self.timeout)
        except TimeoutError:
            return self.response(
                "Команда принята к обработке. Результат будет виден в Home Assistant; "
                "повторять команду не нужно."
            )
        return self.response(result["message"])

    def _start_request(
        self, data: dict[str, Any], robots: tuple[Robot, ...]
    ) -> tuple[asyncio.Future[dict[str, Any]], dict[str, Any], _RequestScope | None]:
        """Cache refusals and capture execution scope under the replay key."""
        try:
            command, observation, scope = self._prepare_request(data, robots)
        except PlanError as error:
            observation = self.last_request
            result = {"ok": False, "message": error.message, "code": error.code}
            self._observe_result(observation, result)
            task = asyncio.get_running_loop().create_future()
            task.set_result(result)
            return task, observation, None
        return (
            asyncio.create_task(
                self._execute_command(command, robots, observation, scope)
            ),
            observation,
            scope,
        )

    def _prepare_request(
        self, data: dict[str, Any], robots: tuple[Robot, ...]
    ) -> tuple[str, dict[str, Any], _RequestScope]:
        """Normalize one new identity and keep its preview flag at dispatch."""
        request = data["request"]
        observation = {
            "received_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "command": request["command"],
            "original_utterance": request.get("original_utterance") or "",
            "normalized_command": "",
            "preview": False,
            "status": "processing",
            "message": "",
        }
        self.last_request = observation
        global_cancel_allowed = self._consume_global_cancel(
            data["session"], request["command"]
        )
        if len(self.requests) >= MAX_REQUESTS:
            fail("too_many_requests", "Слишком много запросов. Попробуйте позже.")
        text, scope = self._session_command(
            data["session"],
            request,
            robots,
            global_cancel_allowed=global_cancel_allowed,
        )
        observation["normalized_command"] = text
        observation["preview"] = scope.preview
        if self.on_update:
            self.on_update()
        command = request["command"].strip()
        if scope.preview or " ".join(tokens(command)) not in STATUS_COMMANDS:
            command = text
        return command, observation, scope

    async def _execute_command(
        self,
        command: str,
        robots: tuple[Robot, ...],
        observation: dict[str, Any],
        scope: _RequestScope,
    ) -> dict[str, Any]:
        """Complete the captured request even after the webhook response deadline."""
        kwargs = {
            key: value
            for key, value in (
                ("robot_entity_id", scope.robot_entity_id),
                ("accepted_queue_id", scope.accepted_queue_id),
            )
            if value is not None
        }
        if command:
            result = await self.command(command, robots, **kwargs)
        else:
            message = "Скажите, какой пылесос, режим и комнату выбрать для уборки."
            result = {"ok": True, "message": message}
        self._finish_scope(scope, result)
        self._observe_result(observation, result)
        return result

    def _finish_scope(self, scope: _RequestScope, result: dict[str, Any]) -> None:
        if scope.preview or not result.get("ok"):
            return
        context = self.contexts.get(scope.session_key)
        if context is None or context[0].identity != scope.conversation_id:
            return
        conversation, seen = context
        if scope.cancelling:
            if (
                max(conversation.selected_message_id, conversation.accepted_message_id)
                <= scope.message_id
            ):
                self.contexts.pop(scope.session_key)
            return
        queue_id = result.get("accepted_queue_id")
        if (
            result.get("status") == "started"
            and isinstance(queue_id, str)
            and re.fullmatch(r"[0-9a-f]{32}", queue_id)
            and scope.message_id > conversation.accepted_message_id
        ):
            self.contexts[scope.session_key] = (
                replace(
                    conversation,
                    accepted_queue_id=queue_id,
                    accepted_message_id=scope.message_id,
                ),
                seen,
            )

    def _observe_result(
        self, observation: dict[str, Any], result: dict[str, Any]
    ) -> None:
        """Expose only the latest authenticated utterance and actual planner result."""
        observation.update(
            status="complete" if result.get("ok") else "rejected",
            message=result["message"],
            code=result.get("code", ""),
            plan=result.get("plan", []),
        )
        if self.last_request is observation and self.on_update:
            self.on_update()
