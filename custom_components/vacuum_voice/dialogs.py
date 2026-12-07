# Copyright (C) 2026 alex-mextner
"""Request-scoped Yandex Dialogs protocol on a separate private webhook."""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from dataclasses import dataclass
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
    has_robot_target,
    has_spatial_target,
    tokens,
)

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

MAX_REQUESTS = 512
REPLAY_TTL = 24 * 60 * 60
CONVERSATION_TTL = 5 * 60
IDENTITY_LIMIT = 256
RESPONSE_TIMEOUT = 3.5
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


def _preview_command(text: str, *, preview: bool) -> str:
    return f"проверь команду {text}" if preview else text


@dataclass(frozen=True, slots=True)
class _Selection:
    """Bind a pending conversation selector to its resolved entity identity."""

    words: tuple[str, ...]
    entity_id: str | None


def _launch_selector(original: str | None, robots: tuple[Robot, ...]) -> _Selection:
    if not original:
        return _Selection((), None)
    target = _activation_prefix(tokens(original), launch=True)
    if not target:
        return _Selection((), None)
    selector, _action = activation_target(" ".join(target), robots)
    text = " ".join(selector)
    if not has_robot_target(text, robots) and not has_spatial_target(text, robots):
        return _Selection((), None)
    robot = activation_robot(text, robots)
    return _Selection(tuple(selector), robot.entity_id)


def _checked_selector(selection: _Selection, robots: tuple[Robot, ...]) -> list[str]:
    if selection.entity_id is not None:
        try:
            current = activation_robot(" ".join(selection.words), robots).entity_id
        except PlanError:
            current = None
        if current != selection.entity_id:
            fail(
                "selection_changed",
                "Выбор пылесоса изменился. Назовите пылесос заново.",
            )
    return list(selection.words)


def _selection_after_command(
    text: str, selection: _Selection, robots: tuple[Robot, ...]
) -> _Selection:
    """Follow a resolved override or clarification while retaining a stable identity."""
    try:
        robot = first_step_robot(text, robots)
    except PlanError:
        return selection
    if robot.entity_id == selection.entity_id:
        return selection
    for label in (robot.name, *robot.aliases, robot.floor, *robot.floor_aliases):
        if not label:
            continue
        try:
            resolved = activation_robot(label, robots)
        except PlanError:
            continue
        if resolved.entity_id == robot.entity_id:
            return _Selection(tuple(tokens(label)), robot.entity_id)
    return _Selection((), robot.entity_id)


@dataclass(frozen=True, slots=True)
class _PendingCancellation:
    """Clear only the conversation version whose cancellation actually succeeds."""

    session_key: tuple[str, str, str]
    context: tuple[_Selection, float]


def _continue_activation(
    text: str, selector: _Selection, robots: tuple[Robot, ...]
) -> str:
    """Answer this session's cleaning prompt without borrowing another user's target."""
    command, preview = voice_preview(text)
    words = tokens(command)
    if words[:1] == ["сначала"]:
        words = words[1:]
    first = SEQUENCE_RE.split(" ".join(words), maxsplit=1)[0]
    target = (
        [] if has_robot_target(first, robots) else _checked_selector(selector, robots)
    )
    if not set(tokens(first)) & ACTIONS and has_spatial_target(first, robots):
        target.append("убери")
    return _preview_command(" ".join((*target, *words)), preview=preview)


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


class Dialogs:
    """Coalesce retries while retaining an in-flight physical dispatch on timeout."""

    def __init__(  # noqa: PLR0913 - explicit protocol, executor and observation dependencies
        self,
        skill_id: str,
        user_ids: set[str],
        command: Callable[[str, tuple[Robot, ...]], Awaitable[dict[str, Any]]],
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
        self.contexts: dict[tuple[str, str, str], tuple[_Selection, float]] = {}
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

    def _session_command(
        self,
        session: dict[str, Any],
        request: dict[str, Any],
        robots: tuple[Robot, ...],
    ) -> tuple[str, _PendingCancellation | None]:
        """Keep a bounded selection only after this authorized session's launch."""
        text, original = request.get("command", ""), request.get("original_utterance")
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
            if not text.strip() and len(self.contexts) < MAX_REQUESTS:
                self.contexts[session_key] = (_launch_selector(original, robots), now)
        text = _activation_command(text.strip(), original, new_session, robots)
        if new_session or not text or session_key not in self.contexts:
            return text, None
        return self._followup_command(session_key, text, robots)

    def _followup_command(
        self, session_key: tuple[str, str, str], text: str, robots: tuple[Robot, ...]
    ) -> tuple[str, _PendingCancellation | None]:
        context = self.contexts[session_key]
        command, preview = voice_preview(text)
        cancelling, entity_id = cancellation_target(command, robots)
        if cancelling:
            if entity_id is None:
                text = _continue_activation(text, context[0], robots)
            pending = None if preview else _PendingCancellation(session_key, context)
            return text, pending
        if " ".join(tokens(command)) not in STATUS_COMMANDS:
            text = _continue_activation(text, context[0], robots)
            if not preview:
                selection = _selection_after_command(text, context[0], robots)
                if selection is not context[0]:
                    self.contexts[session_key] = (selection, context[1])
        return text, None

    @staticmethod
    def response(text: str) -> dict[str, Any]:
        """Return the documented Dialogs envelope; no shared mutable response."""
        return {
            "version": "1.0",
            "response": {"text": text[:1024], "end_session": False},
        }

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
            task, observation = self._start_request(data, robots)
            if len(self.requests) < MAX_REQUESTS:
                self.requests[key] = _RequestRecord(fingerprint, now, task, observation)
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
    ) -> tuple[asyncio.Future[dict[str, Any]], dict[str, Any]]:
        """Cache preparation refusals under the same replay identity as executions."""
        try:
            command, observation, cancellation = self._prepare_request(data, robots)
        except PlanError as error:
            observation = self.last_request
            result = {"ok": False, "message": error.message, "code": error.code}
            self._observe_result(observation, result)
            task = asyncio.get_running_loop().create_future()
            task.set_result(result)
            return task, observation
        return (
            asyncio.create_task(
                self._execute_command(
                    command, robots, observation, cancellation=cancellation
                )
            ),
            observation,
        )

    def _prepare_request(
        self, data: dict[str, Any], robots: tuple[Robot, ...]
    ) -> tuple[str, dict[str, Any], _PendingCancellation | None]:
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
        if len(self.requests) >= MAX_REQUESTS:
            fail("too_many_requests", "Слишком много запросов. Попробуйте позже.")
        text, cancellation = self._session_command(data["session"], request, robots)
        observation["normalized_command"] = text
        observation["preview"] = voice_preview(text)[1]
        if self.on_update:
            self.on_update()
        command = request["command"].strip()
        if observation["preview"] or " ".join(tokens(command)) not in STATUS_COMMANDS:
            command = text
        return command, observation, cancellation

    async def _execute_command(
        self,
        command: str,
        robots: tuple[Robot, ...],
        observation: dict[str, Any],
        *,
        cancellation: _PendingCancellation | None = None,
    ) -> dict[str, Any]:
        """Complete the observation even after the webhook response deadline."""
        if command:
            result = await self.command(command, robots)
        else:
            message = "Скажите, какой пылесос, режим и комнату выбрать для уборки."
            result = {"ok": True, "message": message}
        if (
            result.get("ok")
            and cancellation
            and self.contexts.get(cancellation.session_key) is cancellation.context
        ):
            self.contexts.pop(cancellation.session_key)
        self._observe_result(observation, result)
        return result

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
