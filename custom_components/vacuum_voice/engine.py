# Copyright (C) 2026 alex-mextner
# ruff: noqa: RUF001 - User-facing responses intentionally contain Russian text.
"""Serialize validated plans and advance only on owned, successful Dreame jobs."""

from __future__ import annotations

import asyncio
import time
from contextlib import suppress
from typing import TYPE_CHECKING, Any, Protocol
from uuid import uuid4

from .core import MAX_STEPS, CleanTask, PlanError, Robot, fail

if TYPE_CHECKING:
    from collections.abc import Callable

START_TIMEOUT = 30
HISTORY_TIMEOUT = 120
READY_TIMEOUT = 600
JOB_TIMEOUT = 6 * 60 * 60
CLOCK_TOLERANCE = 2
MODE_VALUES = {"vacuum_only": "SWEEPING", "vacuum_and_mop": "SWEEPING_AND_MOPPING"}
ACTIVE = {"dispatching", "starting", "running", "awaiting_history", "awaiting_ready"}


class Backend(Protocol):
    """Only the narrow robot boundary is allowed to mutate Home Assistant."""

    def catalog(self) -> tuple[Robot, ...]:
        """Read current robots."""
        ...

    def preflight(self, task: CleanTask) -> None:
        """Validate without mutation."""
        ...

    async def authorize(self, tasks: list[CleanTask], context: Any) -> None:
        """Authorize every selected robot before any mutation."""
        ...

    async def dispatch(
        self, task: CleanTask, valid: Callable[[], bool], *, context: Any = None
    ) -> None:
        """Send only a still-owned task with the original caller's authorization."""
        ...

    def history(self, entity_id: str) -> dict[str, Any]:
        """Read cached job evidence."""
        ...

    def is_idle(self, entity_id: str, *, require_controls: bool = True) -> bool:
        """Read readiness separately from success."""
        ...


def rejected(error: PlanError) -> dict[str, Any]:
    """Keep actionable refusals separate from service acceptance."""
    status = "needs_clarification" if error.code.startswith("ambiguous") else "rejected"
    return {
        "ok": False,
        "status": status,
        "code": error.code,
        "message": error.message,
        "plan": [],
    }


class Engine:
    """One ordered household queue, with per-robot dispatch locks and generations."""

    def __init__(
        self, backend: Backend, changed: Callable[[], None] | None = None
    ) -> None:
        """Start without ownership; queues are never restored after restart."""
        self.backend = backend
        self.changed = changed or (lambda: None)
        self.status = "idle"
        self.message = "Очередь пуста."
        self.tasks: list[CleanTask] = []
        self.queue_robot_entity_id: str | None = None
        self.accepted_queue_id: str | None = None
        self.index = 0
        self.context: Any = None
        self.generation = 0
        self.started_at = 0.0
        self.started = False
        self.finished = False
        self._timer: asyncio.TimerHandle | None = None
        self._command_lock = asyncio.Lock()
        self._pending: dict[object, tuple[int, list[CleanTask]]] = {}
        self._robot_locks: dict[str, asyncio.Lock] = {}
        self._old_history: set[float] = set()
        self._used_history: set[float] = set()

    @property
    def current(self) -> CleanTask | None:
        """Return only a task still owned by this queue."""
        return (
            self.tasks[self.index]
            if self.status in ACTIVE and self.index < len(self.tasks)
            else None
        )

    def snapshot(self) -> dict[str, Any]:
        """Expose queue progress without secrets or request bodies."""
        return {
            "queue_status": self.status,
            "queue_robot_entity_id": self.queue_robot_entity_id,
            "accepted_queue_id": self.accepted_queue_id,
            "queue": [task.as_dict() for task in self.tasks[self.index :]],
            "queue_message": self.message,
        }

    def _set_status(self, status: str, message: str, timeout: int = 0) -> None:
        if self._timer:
            self._timer.cancel()
            self._timer = None
        self.status, self.message = status, message
        if timeout:
            generation = self.generation

            def expired() -> None:
                if generation == self.generation and self.status in ACTIVE:
                    self.halt(
                        "Не получено подтверждение от пылесоса. Очередь остановлена."
                    )

            self._timer = asyncio.get_running_loop().call_later(timeout, expired)
        self.changed()

    def _discard(self, status: str, message: str) -> None:
        self.generation += 1
        self.tasks = []
        self.index = 0
        self.context = None
        self._set_status(status, message)

    def halt(self, message: str) -> None:
        """Invalidate dispatches and discard pending work without a robot command."""
        self._discard("halted", message)

    def _check_queue_identity(self, accepted_queue_id: str | None) -> None:
        if (
            accepted_queue_id is not None
            and accepted_queue_id != self.accepted_queue_id
        ):
            fail("queue_changed", "Очередь изменилась. Повторите отмену.")

    def _cancellation_tasks(
        self, entity_id: str | None = None, *, accepted_queue_id: str | None = None
    ) -> list[CleanTask]:
        tasks = self.tasks[self.index :]
        if accepted_queue_id is None:
            tasks += [
                task
                for generation, pending in self._pending.values()
                if generation == self.generation
                for task in pending
            ]
        # An accepted plan still belongs to its first robot after that step ends.
        # New pending submissions do not belong to a previously accepted plan.
        participants = self.tasks if accepted_queue_id is not None else tasks
        if entity_id and not any(
            task.robot_entity_id == entity_id for task in participants
        ):
            return []
        return tasks

    def cancel(
        self, entity_id: str | None = None, *, accepted_queue_id: str | None = None
    ) -> dict[str, Any]:
        """Clear only matched ownership; never send a physical stop/return command."""
        try:
            self._check_queue_identity(accepted_queue_id)
        except PlanError as error:
            return rejected(error)
        tasks = self._cancellation_tasks(entity_id, accepted_queue_id=accepted_queue_id)
        if not tasks:
            if entity_id is None and accepted_queue_id is None:
                self.generation += 1
            return {
                "ok": True,
                "status": self.status,
                "message": "У этого пылесоса нет очереди."
                if entity_id
                else "Очередь пуста.",
                "plan": [],
            }
        self.queue_robot_entity_id = tasks[0].robot_entity_id
        self._discard(
            "cancelled", "Очередь отменена. Текущая уборка физически не остановлена."
        )
        return {
            "ok": True,
            "status": "cancelled",
            "message": self.message,
            "plan": [],
            "accepted_queue_id": self.accepted_queue_id,
        }

    async def cancel_and_wait(
        self,
        entity_id: str | None = None,
        *,
        accepted_queue_id: str | None = None,
        context: Any = None,
    ) -> dict[str, Any]:
        """Authorize affected work, then atomically compare identity and cancel."""
        generation = self.generation
        try:
            self._check_queue_identity(accepted_queue_id)
            tasks = self._cancellation_tasks(
                entity_id, accepted_queue_id=accepted_queue_id
            )
            await self.backend.authorize(tasks, context)
            self._check_queue_identity(accepted_queue_id)
            if generation != self.generation or tasks != self._cancellation_tasks(
                entity_id, accepted_queue_id=accepted_queue_id
            ):
                fail("queue_changed", "Очередь изменилась. Повторите отмену.")
        except PlanError as error:
            return rejected(error)
        result = self.cancel(entity_id, accepted_queue_id=accepted_queue_id)
        for lock in tuple(self._robot_locks.values()):
            async with lock:
                pass
        return result

    def close(self) -> None:
        """Cancel deadlines and ownership during shutdown; never resume on restart."""
        self.generation += 1
        if self._timer:
            self._timer.cancel()
        self.tasks = []
        self.context = None
        self.status = "idle"
        self.queue_robot_entity_id = None
        self.accepted_queue_id = None

    def _validate_plan(self, tasks: list[CleanTask]) -> None:
        if not 0 < len(tasks) <= MAX_STEPS:
            fail("invalid_sequence", "Нужен непустой план уборки.")
        for task in tasks:
            self.backend.preflight(task)
        if len(tasks) <= 1:
            return
        robots = {robot.entity_id: robot for robot in self.backend.catalog()}
        if any(not robots[task.robot_entity_id].history_entity_id for task in tasks):
            fail(
                "history_unavailable",
                "Для очереди нужен доступный журнал уборок Dreame.",
            )

    async def submit(
        self, tasks: list[CleanTask], *, dry_run: bool, context: Any = None
    ) -> dict[str, Any]:
        """Record physical intent before any wait so cancellation has real targets."""
        if not dry_run and (
            self._pending
            or self._command_lock.locked()
            or self.status in ACTIVE
            or any(lock.locked() for lock in self._robot_locks.values())
        ):
            return rejected(
                PlanError(
                    "busy",
                    "Другая команда обрабатывается или выполняется. Повторите позже.",
                )
            )
        submitted_generation = self.generation
        tasks = list(tasks)
        token = object()
        if not dry_run:
            self._pending[token] = submitted_generation, tasks
        try:
            return await self._submit(
                tasks,
                dry_run=dry_run,
                context=context,
                submitted_generation=submitted_generation,
            )
        finally:
            self._pending.pop(token, None)

    async def _submit(
        self,
        tasks: list[CleanTask],
        *,
        dry_run: bool,
        context: Any,
        submitted_generation: int,
    ) -> dict[str, Any]:
        async with self._command_lock:
            try:
                if submitted_generation != self.generation:
                    fail("cancelled", "Ожидавшая команда отменена вместе с очередью.")
                self._validate_plan(tasks)
                await self.backend.authorize(tasks, context)
                if submitted_generation != self.generation:
                    fail("cancelled", "Ожидавшая команда отменена вместе с очередью.")
                if dry_run:
                    return {
                        "ok": True,
                        "status": "planned",
                        "message": "План проверен; уборка не запущена.",
                        "plan": [task.as_dict() for task in tasks],
                    }
                if self.status in ACTIVE:
                    fail("busy", "Уже выполняется очередь. Сначала отмените ее.")
                self.generation += 1
                accepted_queue_id = self.accepted_queue_id = uuid4().hex
                self.tasks, self.index = list(tasks), 0
                self.context = context
                self._used_history = set()
                await self._dispatch_owned()
            except PlanError as error:
                return rejected(error)
            return {
                "ok": True,
                "status": "started",
                "accepted_queue_id": accepted_queue_id,
                "message": "Пылесос принял команду. Выполнение отслеживается.",
                "plan": [task.as_dict() for task in tasks],
            }

    @staticmethod
    def _dispatch_done(task: asyncio.Task) -> None:
        if not task.cancelled():
            task.exception()  # A disconnected caller may no longer await this result.

    def _arm_dispatch_deadline(self, dispatch: asyncio.Task, generation: int) -> None:
        def expired() -> None:
            if generation == self.generation and not dispatch.done():
                self.halt(
                    "Отправка команды не завершилась вовремя. Очередь остановлена."
                )

        deadline = asyncio.get_running_loop().call_later(START_TIMEOUT, expired)
        dispatch.add_done_callback(lambda _task: deadline.cancel())

    async def _dispatch_owned(self) -> None:
        task, generation, context = (
            self.tasks[self.index],
            self.generation,
            self.context,
        )
        self.queue_robot_entity_id = task.robot_entity_id
        # No history event may observe the previous job's evidence after publication.
        self.started = self.finished = False
        self.started_at = time.time()
        self._old_history = set()
        try:
            self._old_history = (
                self._timestamps(self.backend.history(task.robot_entity_id))
                | self._used_history
            )
            self._set_status("dispatching", "Проверяю и отправляю команду.")
            dispatch = asyncio.create_task(self._dispatch(task, generation, context))
            dispatch.add_done_callback(self._dispatch_done)
            self._arm_dispatch_deadline(dispatch, generation)
            # Bound the caller independently of acknowledgements and job timers.
            # The owned task keeps the robot lock until the physical call settles.
            done, _ = await asyncio.wait({dispatch}, timeout=START_TIMEOUT)
            if dispatch not in done:
                fail(
                    "dispatch_timeout",
                    "Отправка команды не завершилась вовремя. Очередь остановлена.",
                )
            dispatch.result()
        except Exception as error:
            if generation == self.generation:
                self.halt("Подготовка команды не завершена; очередь остановлена.")
            if isinstance(error, PlanError):
                raise
            code = "dispatch_failed"
            raise PlanError(code, "Не удалось подготовить команду уборки.") from error

    async def _dispatch(self, task: CleanTask, generation: int, context: Any) -> None:
        if generation != self.generation:
            fail("cancelled", "Очередь уже отменена.")
        try:
            async with self._robot_locks.setdefault(
                task.robot_entity_id, asyncio.Lock()
            ):

                def valid() -> bool:
                    return generation == self.generation and self.status in ACTIVE

                accepted_dispatch = getattr(self.backend, "dispatch_accepted", None)
                if (
                    callable(accepted_dispatch)
                    and self.accepted_queue_id is not None
                    and self.current is task
                ):
                    await accepted_dispatch(task, valid, context=context)
                else:
                    self.backend.preflight(task)
                    await self.backend.dispatch(task, valid, context=context)
            if generation != self.generation:
                fail("cancelled", "Очередь уже отменена.")
        except (Exception, asyncio.CancelledError) as error:
            if generation == self.generation:
                self.halt("Пылесос отклонил команду; оставшаяся очередь отменена.")
            if isinstance(error, (PlanError, asyncio.CancelledError)):
                raise
            message = "Ошибка отправки команды. Проверьте состояние пылесоса."
            code = "dispatch_failed"
            raise PlanError(code, message) from error
        if self.status == "dispatching":
            self._set_status(
                "starting", "Ожидаю подтверждение начала уборки.", START_TIMEOUT
            )

    @staticmethod
    def _timestamps(records: dict[str, Any]) -> set[float]:
        return {
            float(item["timestamp"])
            for item in records.values()
            if isinstance(item, dict) and type(item.get("timestamp")) in (int, float)
        }

    def _matches_start(self, task: CleanTask, job: dict[str, Any]) -> bool:
        if job.get("cleaning_mode") != MODE_VALUES[task.cleaning_mode]:
            return False
        if task.target_type == "segments":
            values = job.get("active_segments")
            return (
                isinstance(values, list)
                and set(values) == set(task.segments)
                and job.get("status") == "SEGMENT_CLEANING"
            )
        if task.target_type == "zone":
            return job.get("status") == "ZONE_CLEANING" and job.get("active_areas") == [
                list(rect) for rect in task.zone
            ]
        return job.get("status") in {"CLEANING", "SWEEPING", "SWEEPING_AND_MOPPING"}

    def _history_available(self, entity_id: str) -> bool:
        return any(
            robot.entity_id == entity_id and robot.history_entity_id
            for robot in self.backend.catalog()
        )

    def _unconfirmed_completion(self) -> None:
        self.tasks, self.index, self.context = [], 0, None
        self._set_status(
            "unconfirmed",
            "Уборка закончилась, но результат не подтвержден журналом Dreame. "
            "Следующие шаги не запускаются.",
        )

    async def task_event(self, entity_id: str, job: dict[str, Any]) -> None:
        """Observe native events; their completed flag also covers cancellation."""
        task = self.current
        if not task or task.robot_entity_id != entity_id:
            return
        if job.get("completed") is True:
            if not self.started:
                self.halt("Не подтверждено начало нашей уборки. Очередь остановлена.")
                return
            self.finished = True
            if not self._history_available(entity_id):
                self._unconfirmed_completion()
                return
            self._set_status(
                "awaiting_history",
                "Проверяю результат уборки по журналу Dreame.",
                HISTORY_TIMEOUT,
            )
            await self.history_event(entity_id, self.backend.history(entity_id))
        elif self.status in {"dispatching", "starting"}:
            if self._matches_start(task, job):
                self.started = True
                self._set_status("running", "Уборка выполняется.", JOB_TIMEOUT)
            else:
                self.halt(
                    "Началась другая уборка или изменился режим. Очередь остановлена."
                )
        elif self.status == "running" and not self._matches_start(task, job):
            self.halt("Параметры уборки изменены вне очереди. Очередь остановлена.")

    async def history_event(self, entity_id: str, records: dict[str, Any]) -> None:
        """Require a new success record for this dispatch, never an old dock event."""
        task = self.current
        if (
            not task
            or task.robot_entity_id != entity_id
            or not (self.started and self.finished)
        ):
            return
        matches = [
            item
            for item in records.values()
            if isinstance(item, dict)
            and type(item.get("timestamp")) in (int, float)
            and item["timestamp"] not in self._old_history
            and self.started_at - CLOCK_TOLERANCE
            <= item["timestamp"]
            <= self.started_at + START_TIMEOUT
        ]
        if not matches:
            return
        if (
            len(matches) != 1
            or matches[0].get("completed") is not True
            or matches[0].get("interrupt_reason") not in (None, "", "Task completed")
            or matches[0].get("blocked_segments")
        ):
            self.halt(
                "Уборка отменена, прервана или завершена не полностью. "
                "Очередь остановлена."
            )
            return
        self._used_history.add(matches[0]["timestamp"])
        self._set_status(
            "awaiting_ready",
            "Уборка завершена; ожидаю готовность пылесоса.",
            READY_TIMEOUT,
        )
        await self.robot_state(entity_id, "")

    async def robot_state(self, entity_id: str, state: str) -> None:
        """React to idle/error changes without polling or guessing completion."""
        task = self.current
        if not task or task.robot_entity_id != entity_id:
            return
        if state in {"error", "unavailable", "unknown", "paused"}:
            self.halt("Пылесос остановлен или недоступен. Очередь остановлена.")
            return
        if self.status != "awaiting_ready":
            return
        next_index = self.index + 1
        same_robot = (
            next_index < len(self.tasks)
            and self.tasks[next_index].robot_entity_id == entity_id
        )
        if not self.backend.is_idle(entity_id, require_controls=same_robot):
            return
        self.index = next_index
        if self.index == len(self.tasks):
            self.tasks, self.index, self.context = [], 0, None
            self._set_status("completed", "Все шаги уборки успешно завершены.")
            return
        with suppress(PlanError):
            await self._dispatch_owned()
