# Copyright (C) 2026 alex-mextner
# ruff: noqa: RUF001 - User-facing responses intentionally contain Russian text.
"""The only module allowed to issue physical robot commands."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import (
    area_registry as ar,
)
from homeassistant.helpers import (
    device_registry as dr,
)
from homeassistant.helpers import (
    entity_registry as er,
)
from homeassistant.helpers import (
    floor_registry as fr,
)
from homeassistant.helpers.event import async_track_state_change_event

from .catalog import BAD_STATES, MODE_OPTIONS, build_catalog, controls_ready
from .core import CleanTask, PlanError, Robot, fail, structured_task
from .map_identity import saved_map_identity

if TYPE_CHECKING:
    from collections.abc import Callable

MODE_CONFIRM_TIMEOUT = 2


class HABackend:
    """Use registry-bound entities and the pinned Dreame service contract."""

    def __init__(self, hass: HomeAssistant, robots: dict[str, Any]) -> None:
        """Bind the authenticated Home Assistant service boundary."""
        self.hass, self.robots = hass, robots

    @callback
    def catalog(self) -> tuple[Robot, ...]:
        """Read current registries and state; never persist a stale room lookup."""
        registry = er.async_get(self.hass)
        coordinators = self.hass.data.get("dreame_vacuum", {})
        identities = {}
        for entry in registry.entities.values():
            if entry.domain != "vacuum" or entry.platform != "dreame_vacuum":
                continue
            state = self.hass.states.get(entry.entity_id)
            identity = saved_map_identity(
                coordinators.get(entry.config_entry_id),
                state.attributes.get("selected_map_id") if state else None,
            )
            if identity:
                identities[entry.entity_id] = identity
        return build_catalog(
            registry.entities.values(),
            self.hass.states.get,
            dr.async_get(self.hass).devices,
            ar.async_get(self.hass).areas,
            fr.async_get(self.hass).floors,
            config=self.robots,
            map_identities=identities,
        )

    @callback
    def _permission_targets(self, tasks: list[CleanTask]) -> set[str]:
        """Include only registry-bound controls this plan will actually change."""
        targets = {task.robot_entity_id for task in tasks}
        targets.update(
            robot.mode_entity_id
            for robot in self.catalog()
            if robot.entity_id in targets and robot.mode_entity_id
        )
        powered = {
            task.robot_entity_id for task in tasks if task.suction_level is not None
        }
        targets.update(
            robot.suction_entity_id
            for robot in self.catalog()
            if robot.entity_id in powered and robot.suction_entity_id
        )
        return targets

    async def authorize(self, tasks: list[CleanTask], context: Context | None) -> None:
        """Apply HA entity permissions to the entire plan, including mode controls."""
        if context is None or context.user_id is None:
            return  # Trusted HA automations and our separately authenticated skill.
        user = await self.hass.auth.async_get_user(context.user_id)
        targets = self._permission_targets(tasks)
        if (
            user is None
            or not user.is_active
            or any(
                not user.permissions.check_entity(entity_id, POLICY_CONTROL)
                for entity_id in targets
            )
        ):
            fail("unauthorized", "Нет разрешения управлять выбранным пылесосом.")

    @callback
    def preflight(self, task: CleanTask) -> None:
        """Reject unavailable modes, map changes, overrides and missing services."""
        robots = self.catalog()
        robot = next(
            (item for item in robots if item.entity_id == task.robot_entity_id), None
        )
        if not robot or not robot.ready:
            msg = "not_ready"
            raise PlanError(msg, robot.reason if robot else "Пылесос не найден.")
        if not task.map_id or task.map_id != robot.map_id:
            msg = "stale_map"
            raise PlanError(msg, "Карта изменилась. Выберите комнаты или зону заново.")
        structured_task(
            robots,
            task.robot_entity_id,
            task.cleaning_mode,
            task.target_type,
            segments=task.segments,
            zone=task.zone,
            suction_level=task.suction_level,
        )
        domain, service, _ = self._service(task)
        if not self.hass.services.has_service(
            "select", "select_option"
        ) or not self.hass.services.has_service(domain, service):
            msg = "service_unavailable"
            raise PlanError(msg, "Сервис уборки Dreame еще не готов.")

    @staticmethod
    def _service(task: CleanTask) -> tuple[str, str, dict[str, Any]]:
        if task.target_type == "segments":
            return (
                "dreame_vacuum",
                "vacuum_clean_segment",
                {"segments": list(task.segments)},
            )
        if task.target_type == "zone":
            return (
                "dreame_vacuum",
                "vacuum_clean_zone",
                {"zone": [list(rect) for rect in task.zone]},
            )
        return "vacuum", "start", {}

    def _native_suction_transition(self, robot: Robot, task: CleanTask) -> bool:
        """Prove the pinned native max-power/sweeping availability exception."""
        entry = er.async_get(self.hass).async_get(robot.entity_id)
        coordinator = self.hass.data.get("dreame_vacuum", {}).get(
            entry.config_entry_id if entry else None
        )
        device = getattr(coordinator, "device", None)
        status = getattr(device, "status", None)
        capability = getattr(device, "capability", None)
        options = getattr(status, "suction_level_list", None)
        blockers = (
            "mopping",
            "customized_cleaning",
            "cleangenius_cleaning",
            "fast_mapping",
            "suction_unavailable",
            "cruising",
            "mopping_after_sweeping",
        )
        return (
            getattr(device, "device_connected", None) is True
            and getattr(capability, "max_suction_power", None) is True
            and getattr(status, "max_suction_power", None) is True
            and getattr(status, "sweeping", None) is True
            and all(getattr(status, name, None) is False for name in blockers)
            and isinstance(options, dict)
            and task.suction_level in options
        )

    @staticmethod
    def _same_controls(expected: Robot, current: Robot) -> None:
        if (
            expected.entity_id,
            expected.map_id,
            expected.mode_entity_id,
            expected.suction_entity_id,
        ) != (
            current.entity_id,
            current.map_id,
            current.mode_entity_id,
            current.suction_entity_id,
        ):
            fail("control_changed", "Привязка управления изменилась; запуск отменен.")

    def _check_transition_controls(
        self, task: CleanTask, expected: Robot | None
    ) -> None:
        if expected is None:
            return
        current = next(
            item for item in self.catalog() if item.entity_id == task.robot_entity_id
        )
        self._same_controls(expected, current)

    def _mode_transition_robot(self, task: CleanTask) -> Robot:
        """Defer only power availability while retaining every other preflight check."""
        self.preflight(replace(task, suction_level=None))
        robot = next(
            item for item in self.catalog() if item.entity_id == task.robot_entity_id
        )
        mode = self.hass.states.get(robot.mode_entity_id)
        suction = self.hass.states.get(robot.suction_entity_id)
        if not (
            task.cleaning_mode == "vacuum_and_mop"
            and task.suction_level is not None
            and mode
            and mode.state == "sweeping"
            and suction
            and suction.state == "unavailable"
            and self._native_suction_transition(robot, task)
        ):
            fail("suction_unavailable", "Выбранная мощность сейчас недоступна.")
        return robot

    def _control_confirmed(
        self, entity_id: str, target: str, transition: Robot | None
    ) -> bool:
        state = self.hass.states.get(entity_id)
        if not state or state.state != target:
            return False
        if transition is None:
            return True
        suction = self.hass.states.get(transition.suction_entity_id)
        return bool(suction and suction.state not in BAD_STATES)

    def _confirmation_error(
        self, entity_id: str, target: str, control: str, transition: Robot | None
    ) -> PlanError:
        if transition is not None and self._control_confirmed(entity_id, target, None):
            control = "suction"
        message = (
            "Режим уборки не подтвержден; запуск отменен."
            if control == "mode"
            else "Мощность не подтверждена; запуск отменен."
        )
        return PlanError(f"{control}_unconfirmed", message)

    async def dispatch_accepted(
        self,
        task: CleanTask,
        valid: Callable[[], bool],
        *,
        context: Context | None = None,
    ) -> None:
        """Prepare a proven mode transition only after Engine has admitted the task."""
        try:
            self.preflight(task)
        except PlanError as error:
            if error.code != "suction_unavailable":
                raise
            await self.authorize([task], context)
            if not valid():
                fail("cancelled", "Очередь отменена до запуска.")
            robot = self._mode_transition_robot(task)
            await self._dispatch_controls(
                task, robot, valid, context=context, transition=True
            )
            return
        await self.dispatch(task, valid, context=context)

    async def _set_control(  # noqa: PLR0913 - control confirmation boundary
        self,
        entity_id: str,
        target: str,
        task: CleanTask,
        valid: Callable[[], bool],
        *,
        context: Context | None,
        control: str,
        transition: Robot | None = None,
    ) -> None:
        """Confirm one native selector under the engine's existing start deadline."""
        confirmed = asyncio.Event()

        @callback
        def changed(_event: Any) -> None:
            if self._control_confirmed(entity_id, target, transition):
                confirmed.set()

        entities = [entity_id]
        if transition is not None:
            entities.append(transition.suction_entity_id)
        unsubscribe = async_track_state_change_event(self.hass, entities, changed)
        try:
            if not valid():
                fail("cancelled", "Очередь отменена до запуска.")
            if transition is None:
                self.preflight(task)
            else:
                self._same_controls(transition, self._mode_transition_robot(task))
            await self.hass.services.async_call(
                "select",
                "select_option",
                {"entity_id": entity_id, "option": target},
                blocking=True,
                context=context,
            )
            changed(None)
            try:
                await asyncio.wait_for(confirmed.wait(), MODE_CONFIRM_TIMEOUT)
            except TimeoutError as error:
                raise self._confirmation_error(
                    entity_id, target, control, transition
                ) from error
            if not valid():
                fail("cancelled", "Очередь отменена до запуска.")
            self.preflight(task)
        finally:
            unsubscribe()

    async def dispatch(
        self,
        task: CleanTask,
        valid: Callable[[], bool],
        *,
        context: Context | None = None,
    ) -> None:
        """Confirm chosen mode/power and revalidate after awaits before start."""
        await self.authorize([task], context)
        self.preflight(task)
        robot = next(
            robot for robot in self.catalog() if robot.entity_id == task.robot_entity_id
        )
        await self._dispatch_controls(task, robot, valid, context=context)

    async def _dispatch_controls(
        self,
        task: CleanTask,
        robot: Robot,
        valid: Callable[[], bool],
        *,
        context: Context | None,
        transition: bool = False,
    ) -> None:
        """Retain strict power acknowledgement and final dispatch checks."""
        target = MODE_OPTIONS[task.cleaning_mode]
        transition_robot = robot if transition else None
        try:
            await self._set_control(
                robot.mode_entity_id,
                target,
                task,
                valid,
                context=context,
                control="mode",
                transition=transition_robot,
            )
            self._check_transition_controls(task, transition_robot)
            if task.suction_level is not None:
                await self._set_control(
                    robot.suction_entity_id,
                    task.suction_level,
                    task,
                    valid,
                    context=context,
                    control="suction",
                )
            if not valid():
                fail("cancelled", "Очередь отменена до запуска.")
            self.preflight(task)
            self._check_transition_controls(task, transition_robot)
            mode = self.hass.states.get(robot.mode_entity_id)
            if not mode or mode.state != target:
                fail(
                    "mode_changed",
                    "Режим изменился перед запуском. Уборка не запущена.",
                )
            if task.suction_level is not None:
                suction = self.hass.states.get(robot.suction_entity_id)
                if not suction or suction.state != task.suction_level:
                    fail(
                        "suction_changed",
                        "Мощность изменилась перед запуском. Уборка не запущена.",
                    )
            domain, service, data = self._service(task)
            await self.hass.services.async_call(
                domain,
                service,
                {"entity_id": task.robot_entity_id, **data},
                blocking=True,
                context=context,
            )
        except HomeAssistantError as error:
            msg = "service_failed"
            raise PlanError(
                msg,
                "Пылесос отклонил команду. Проверьте его состояние в Home Assistant.",
            ) from error

    @callback
    def history(self, entity_id: str) -> dict[str, Any]:
        """Read the diagnostic sensor's already-cached successful/failed job records."""
        robot = next(
            (item for item in self.catalog() if item.entity_id == entity_id), None
        )
        state = (
            self.hass.states.get(robot.history_entity_id)
            if robot and robot.history_entity_id
            else None
        )
        return dict(state.attributes) if state else {}

    @callback
    def is_idle(self, entity_id: str, *, require_controls: bool = True) -> bool:
        """Check readiness separately from proof of successful completion."""
        state = self.hass.states.get(entity_id)
        if not state or state.state not in {"idle", "docked"}:
            return False
        if not require_controls:
            return True
        registry = er.async_get(self.hass)
        entry = registry.async_get(entity_id)
        return bool(
            entry
            and controls_ready(
                list(registry.entities.values()), self.hass.states.get, entry
            )
        )
