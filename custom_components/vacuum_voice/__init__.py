# Copyright (C) 2026 alex-mextner
"""Russian vacuum plans, a strict queue, and a private Yandex Dialogs webhook."""

from __future__ import annotations

import asyncio
import json
import secrets
from dataclasses import asdict
from functools import partial
from typing import Any

import voluptuous as vol
from aiohttp import web
from homeassistant.components import webhook
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, EVENT_STATE_CHANGED
from homeassistant.core import (
    Context,
    HomeAssistant,
    ServiceCall,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import (
    config_validation as cv,
)
from homeassistant.helpers import (
    discovery,
)
from homeassistant.helpers import (
    entity_registry as er,
)
from homeassistant.helpers.service import async_register_admin_service

from .backend import MODE_OPTIONS, HABackend
from .catalog import busy_control_is_expected, related
from .controls import settings_entities
from .core import (
    MAX_STEPS,
    MODES,
    STATUS_COMMANDS,
    CleanTask,
    PlanError,
    Robot,
    cancellation_target,
    fail,
    plan_text,
    structured_task,
    tokens,
)
from .dialogs import Dialogs, DialogsDeniedError, voice_preview, voice_preview_message
from .engine import Engine, rejected
from .enrollment import ENROLLMENT_TTL, Enrollment, validate_enrollment_webhook_id
from .voice_packs import MAX_SIZE as MAX_VOICE_PACK_SIZE
from .voice_packs import async_prepare_voice_pack

DOMAIN = "vacuum_voice"
MAX_BODY = 16_384
STRINGS = vol.All([cv.string], vol.Length(max=64))
ROBOT_SCHEMA = vol.Schema(
    {
        vol.Optional("aliases", default=list): STRINGS,
        vol.Optional("floor"): cv.string,
        vol.Optional("floor_aliases", default=list): STRINGS,
        vol.Optional("map_entity_id"): cv.entity_id,
        vol.Optional("saved_map_id"): vol.Coerce(str),
        vol.Optional("room_aliases", default=dict): {vol.Any(str, int): STRINGS},
        vol.Optional("maps", default=dict): {
            vol.Coerce(str): {
                vol.Required("floor_id"): cv.string,
                vol.Optional("room_areas", default=dict): {vol.Coerce(str): cv.string},
                vol.Optional("room_aliases", default=dict): {
                    vol.Any(str, int): STRINGS
                },
            }
        },
        vol.Optional("zones", default=dict): {
            cv.string: {
                vol.Required("name"): cv.string,
                vol.Optional("aliases", default=list): STRINGS,
                vol.Required("map_id"): vol.Coerce(str),
                vol.Required("zone"): [
                    [vol.All(int, vol.Range(min=-100000, max=100000))]
                ],
            }
        },
    }
)
CONFIG_SCHEMA = vol.Schema(
    {
        DOMAIN: vol.Schema(
            {
                vol.Optional("robots", default=dict): {cv.entity_id: ROBOT_SCHEMA},
                vol.Optional("dialogs", default=dict): {
                    vol.Optional("webhook_id"): vol.All(
                        cv.string,
                        vol.Length(min=32, max=128),
                        vol.Match(r"^[A-Za-z0-9_-]+$"),
                    ),
                    vol.Optional("skill_id"): cv.string,
                    vol.Optional("user_ids", default=list): STRINGS,
                },
            }
        )
    },
    extra=vol.ALLOW_EXTRA,
)
TASK_FIELDS = {
    vol.Required("robot_entity_id"): cv.entity_id,
    vol.Required("cleaning_mode"): vol.In(MODES),
    vol.Required("target_type"): vol.In(("all", "segments", "zone")),
    vol.Optional("segments"): [int],
    vol.Optional("zone"): list,
    vol.Optional("expected_map_id"): cv.string,
    vol.Optional("suction_level"): cv.string,
    vol.Optional("zone_id"): cv.string,
    vol.Optional("zone_name"): cv.string,
}
TASK_SCHEMA = vol.Schema(TASK_FIELDS)
TEXT_FIELDS = {vol.Required("text"): cv.string}
SERVICE_SCHEMAS = {
    "command": vol.Schema(
        {**TEXT_FIELDS, vol.Optional("dry_run", default=True): cv.boolean}
    ),
    "plan": vol.Schema(TEXT_FIELDS),
    "execute": vol.Schema(TEXT_FIELDS),
    "clean": vol.Schema(
        {
            **TASK_FIELDS,
            vol.Optional("dry_run", default=True): cv.boolean,
            vol.Optional("enqueue", default=False): cv.boolean,
        }
    ),
    "start_queue": vol.Schema(
        {
            vol.Required("tasks"): vol.All(
                [TASK_SCHEMA], vol.Length(min=1, max=MAX_STEPS)
            ),
            vol.Optional("dry_run", default=True): cv.boolean,
        }
    ),
    "catalog": vol.Schema({}),
    "cancel": vol.Schema(
        {
            vol.Optional("robot_entity_id"): cv.entity_id,
            vol.Optional("accepted_queue_id"): vol.All(
                cv.string, vol.Match(r"^[a-f0-9]{32}$")
            ),
        }
    ),
}


class Router:
    """Connect the pure planning modules to HA's lifecycle and public APIs."""

    def __init__(self, hass: HomeAssistant, config: dict[str, Any]) -> None:
        """Initialize the private router and its event-only catalog updates."""
        self.hass = hass
        self.backend = HABackend(hass, config.get("robots", {}))
        self.listeners: set[Any] = set()
        self.engine = Engine(self.backend, self.publish)
        self.dialogs: Dialogs | None = None
        self.webhook_id: str | None = None
        self.enrollment: Enrollment | None = None
        self.enrollment_webhook_id: str | None = None
        self.enrollment_timer: asyncio.TimerHandle | None = None
        self.unsubscribers: list[Any] = []
        self.event_lock = asyncio.Lock()
        self._control_check_handle: asyncio.Handle | None = None
        self._control_check_key: tuple[int, int] | None = None
        self.watched: set[str] = set()
        self.registry_event()
        settings = config.get("dialogs", {})
        if (
            settings.get("webhook_id")
            and settings.get("skill_id")
            and settings.get("user_ids")
        ):
            self.webhook_id = settings["webhook_id"]
            self.dialogs = Dialogs(
                settings["skill_id"],
                set(settings["user_ids"]),
                self.voice,
                catalog=self.backend.catalog,
                on_update=self.publish,
            )

    @callback
    def registry_event(self, _event: Any = None) -> None:
        """Refresh event subscriptions only when registry metadata changes."""
        keys = {
            "map",
            "map_0",
            "cleaning_mode",
            "suction_level",
            "customized_cleaning",
            "cleangenius",
            "cleaning_history",
        }
        self.watched = {
            entry.entity_id
            for entry in er.async_get(self.hass).entities.values()
            if entry.platform == "dreame_vacuum"
            and (
                entry.domain == "vacuum"
                or entry.translation_key in keys
                or any(entry.unique_id.endswith(f"_{key}") for key in keys)
            )
        }
        self.watched.update(
            settings_entities(er.async_get(self.hass).entities.values())
        )
        self.watched.update(
            value["map_entity_id"]
            for value in self.backend.robots.values()
            if value.get("map_entity_id")
        )
        self.publish()

    @callback
    def publish(self) -> None:
        """Notify the sensor without copying secrets into state attributes."""
        for listener in tuple(self.listeners):
            listener()

    @callback
    def snapshot(self) -> dict[str, Any]:
        """Return a real catalog, including why each robot cannot currently start."""
        robots = []
        for robot in self.backend.catalog():
            data = asdict(robot)
            data["named_zones"] = data.pop("zones")
            data["modes"] = list(robot.modes)
            data["voice_pack"] = self._voice_pack_capability(robot)
            robots.append(data)
        return {
            "configured": bool(robots),
            "robots": robots,
            "dialogs_configured": self.dialogs is not None,
            "last_voice_request": dict(self.dialogs.last_request)
            if self.dialogs
            else {},
            **self.engine.snapshot(),
        }

    @callback
    def _voice_pack_capability(self, robot: Robot) -> dict[str, Any]:
        state = self.hass.states.get(robot.entity_id)
        current = state.attributes.get("voice_packet_id") if state else None
        supported = current is not None and self.hass.services.has_service(
            "dreame_vacuum", "vacuum_install_voice_pack"
        )
        return {
            "supported": supported,
            "service": "dreame_vacuum.vacuum_install_voice_pack" if supported else None,
            "prepare_service": "vacuum_voice.prepare_voice_pack" if supported else None,
            "current_packet_id": str(current) if current is not None else None,
            "current_language": None,
            "max_size": MAX_VOICE_PACK_SIZE,
            "compatibility": "unverified",
        }

    async def prepare_voice_pack_service(self, call: ServiceCall) -> dict[str, Any]:
        """Prepare metadata; installation remains an explicit HA action."""
        return await async_prepare_voice_pack(self.hass, call, self.backend.catalog())

    async def voice(
        self,
        text: str,
        robots: tuple[Robot, ...],
        *,
        robot_entity_id: str | None = None,
        accepted_queue_id: str | None = None,
    ) -> dict[str, Any]:
        """Only cleaning, queue status and queue cancellation are public commands."""
        command, preview = voice_preview(text)
        if not preview:
            control = await self._voice_control(
                command, robots, robot_entity_id, accepted_queue_id
            )
            if control is not None:
                return control
        result = await self.command(
            command, dry_run=preview, robots=robots, robot_entity_id=robot_entity_id
        )
        if preview and result.get("ok"):
            try:
                result["message"] = voice_preview_message(result["plan"])
            except PlanError as error:
                return rejected(error)
        return result

    async def _voice_control(
        self,
        command: str,
        robots: tuple[Robot, ...],
        robot_entity_id: str | None,
        accepted_queue_id: str | None,
    ) -> dict[str, Any] | None:
        """Keep named, accepted-plan and explicit global cancellation distinct."""
        if " ".join(tokens(command)) in STATUS_COMMANDS:
            return {"ok": True, "message": self.engine.message}
        try:
            cancelling, entity_id = cancellation_target(command, robots)
        except PlanError as error:
            return rejected(error)
        if not cancelling:
            return None
        if entity_id is not None:
            return await self.engine.cancel_and_wait(entity_id)
        if accepted_queue_id is not None:
            return await self.engine.cancel_and_wait(
                accepted_queue_id=accepted_queue_id
            )
        return await self.engine.cancel_and_wait(robot_entity_id)

    async def command(
        self,
        text: str,
        *,
        dry_run: bool,
        context: Context | None = None,
        robots: tuple[Robot, ...] | None = None,
        robot_entity_id: str | None = None,
    ) -> dict[str, Any]:
        """Return a complete validated plan or a precise refusal."""
        try:
            tasks = plan_text(
                text,
                self.backend.catalog() if robots is None else robots,
                robot_entity_id=robot_entity_id,
            )
        except PlanError as error:
            return rejected(error)
        return await self.engine.submit(tasks, dry_run=dry_run, context=context)

    async def service(self, call: ServiceCall) -> dict[str, Any]:
        """Expose the same plan/dispatch boundary to the dashboard and automations."""
        if call.service == "catalog":
            return self.snapshot()
        if call.service == "cancel":
            return await self._authorized_cancel(call)
        if call.service in {"command", "plan", "execute"}:
            return await self.command(
                call.data["text"],
                dry_run=call.service == "plan"
                or (call.service == "command" and call.data["dry_run"]),
                context=call.context,
            )
        try:
            if call.data.get("enqueue"):
                fail(
                    "atomic_queue_required",
                    "Передайте весь план в start_queue для общей проверки.",
                )
            robots = self.backend.catalog()
            records = (
                call.data["tasks"] if call.service == "start_queue" else [call.data]
            )
            tasks = []
            for record in records:
                task = structured_task(
                    robots,
                    record["robot_entity_id"],
                    record["cleaning_mode"],
                    record["target_type"],
                    segments=record.get("segments"),
                    zone=record.get("zone"),
                    suction_level=record.get("suction_level"),
                    zone_id=record.get("zone_id"),
                    zone_name=record.get("zone_name"),
                )
                expected = record.get("expected_map_id")
                if (task.target_type == "zone" and not expected) or (
                    expected and expected != task.map_id
                ):
                    fail("stale_map", "Выберите цель на текущей карте заново.")
                tasks.append(task)
        except PlanError as error:
            return rejected(error)
        return await self.engine.submit(
            tasks, dry_run=call.data["dry_run"], context=call.context
        )

    async def _authorized_cancel(self, call: ServiceCall) -> dict[str, Any]:
        return await self.engine.cancel_and_wait(
            call.data.get("robot_entity_id"),
            accepted_queue_id=call.data.get("accepted_queue_id"),
            context=call.context,
        )

    @callback
    def _effective_mode(self, entity_id: str) -> str | None:
        robot = next(
            (item for item in self.backend.catalog() if item.entity_id == entity_id),
            None,
        )
        if not robot or not robot.mode_entity_id:
            return None
        mode = self.hass.states.get(robot.mode_entity_id)
        if mode and self._expected_busy_control(
            robot.mode_entity_id, mode, "cleaning_mode"
        ):
            return MODE_OPTIONS[self.engine.current.cleaning_mode].upper()
        return mode.state.upper() if mode else None

    @staticmethod
    def _area_rectangle(area: Any) -> list[int]:
        if isinstance(area, list):
            return area
        return [
            min(area.x0, area.x1, area.x2, area.x3),
            min(area.y0, area.y1, area.y2, area.y3),
            max(area.x0, area.x1, area.x2, area.x3),
            max(area.y0, area.y1, area.y2, area.y3),
        ]

    async def task_event(self, event: Any) -> None:
        """Normalize the flat native event and serialize its ownership decision."""
        entity_id = event.data.get("entity_id")
        if not isinstance(entity_id, str):
            return
        owner = (self.engine.generation, self.engine.index)
        current = self.engine.current
        job = dict(event.data)  # v2.0.3 merges status.job into event data.
        if "cleaning_mode" not in job:
            if self.engine.started and job.get("completed") is not True:
                # Read one settled entity batch for an already confirmed job.
                await asyncio.sleep(0)
            job["cleaning_mode"] = self._effective_mode(entity_id)
        if isinstance(job.get("active_areas"), list):
            job["active_areas"] = [
                self._area_rectangle(area) for area in job["active_areas"]
            ]
        async with self.event_lock:
            if (
                owner != (self.engine.generation, self.engine.index)
                or current is not self.engine.current
            ):
                return
            await self.engine.task_event(entity_id, job)
            if (
                self.engine.started
                and owner == (self.engine.generation, self.engine.index)
                and current is self.engine.current
            ):
                self._schedule_control_check()

    @callback
    def _owned_control(self, entity_id: str) -> Any:
        registry = er.async_get(self.hass)
        changed = registry.async_get(entity_id)
        if not changed:
            return None
        pending = self.engine.tasks[self.engine.index :]
        owners = [registry.async_get(task.robot_entity_id) for task in pending]
        return (
            changed
            if any(owner and owner.device_id == changed.device_id for owner in owners)
            else None
        )

    @staticmethod
    def _control_key(entry: Any, key: str) -> bool:
        return entry.translation_key == key or entry.unique_id.endswith(f"_{key}")

    @callback
    def _expected_mode(self, entity_id: str, state: Any) -> bool:
        current = self.engine.current
        robot = next(
            (
                robot
                for robot in self.backend.catalog()
                if robot.entity_id == current.robot_entity_id
            ),
            None,
        )
        return bool(
            robot
            and entity_id == robot.mode_entity_id
            and state.state == MODE_OPTIONS[current.cleaning_mode]
        )

    @callback
    def _is_current_control(self, entity_id: str, key: str) -> bool:
        current = self.engine.current
        if not current:
            return False
        registry = er.async_get(self.hass)
        owner = registry.async_get(current.robot_entity_id)
        domain = "switch" if key == "customized_cleaning" else "select"
        return bool(
            owner
            and entity_id == related(registry.entities.values(), owner, domain, key)
        )

    @callback
    def _expected_busy_control(self, entity_id: str, state: Any, key: str) -> bool:
        if state.state != "unavailable" or not self._is_current_control(entity_id, key):
            return False
        current = self.engine.current
        robot = next(
            (
                item
                for item in self.backend.catalog()
                if item.entity_id == current.robot_entity_id
            ),
            None,
        )
        return busy_control_is_expected(
            key,
            self.hass.states.get(current.robot_entity_id),
            current,
            robot,
            confirmed=self.engine.started,
        )

    @callback
    def _schedule_control_check(self) -> None:
        key = (self.engine.generation, self.engine.index)
        if self._control_check_handle and self._control_check_key == key:
            return
        if self._control_check_handle:
            self._control_check_handle.cancel()
        self._control_check_key = key
        # HA eagerly runs state listeners inside each coordinator entity write.
        self._control_check_handle = self.hass.loop.call_soon(
            self._settled_control_check, key
        )

    @callback
    def _settled_control_check(self, key: tuple[int, int]) -> None:
        if key != self._control_check_key:
            return
        self._control_check_handle = None
        if key != (self.engine.generation, self.engine.index):
            return
        if not self.engine.started:
            # Own start waits for its matching packet under the existing timeout.
            # A processed acknowledgement schedules this raw-state proof again.
            return
        self._raw_control_intervention()
        if self.engine.status == "awaiting_ready":
            self.hass.async_create_task(self._ready_after_controls(*key))

    async def _ready_after_controls(self, generation: int, index: int) -> None:
        async with self.event_lock:
            if (
                generation != self.engine.generation
                or index != self.engine.index
                or self.engine.status != "awaiting_ready"
            ):
                return
            current = self.engine.current
            vacuum = self.hass.states.get(current.robot_entity_id)
            if vacuum:
                await self.engine.robot_state(current.robot_entity_id, vacuum.state)

    @callback
    def _control_matches_expected(
        self, entity_id: str | None, key: str, mode: str
    ) -> bool:
        state = self.hass.states.get(entity_id) if entity_id else None
        expected = MODE_OPTIONS[mode] if key == "cleaning_mode" else "off"
        return bool(
            state
            and (
                state.state == expected
                or self._expected_busy_control(entity_id, state, key)
            )
        )

    @callback
    def _suction_matches_expected(self, owner: Any) -> bool:
        current = self.engine.current
        if current.suction_level is None:
            return True
        registry = er.async_get(self.hass)
        entity_id = related(
            registry.entities.values(), owner, "select", "suction_level"
        )
        state = self.hass.states.get(entity_id) if entity_id else None
        return bool(
            state
            and state.state == current.suction_level
            and current.suction_level in state.attributes.get("options", ())
        )

    @callback
    def _raw_control_intervention(self) -> None:
        """Recheck hidden controls even when the vacuum's state string is unchanged."""
        current = self.engine.current
        if not current or not self.engine.started or self.engine.finished:
            return
        vacuum = self.hass.states.get(current.robot_entity_id)
        if vacuum and vacuum.state in {"paused", "error", "unavailable", "unknown"}:
            return  # robot_state preserves the actual stop/error reason.
        registry = er.async_get(self.hass)
        owner = registry.async_get(current.robot_entity_id)
        if not owner:
            self.engine.halt("Изменены настройки уборки. Очередь остановлена.")
            return
        if not self._suction_matches_expected(owner):
            self.engine.halt("Мощность изменена вручную. Очередь остановлена.")
            return
        for domain, key in (
            ("select", "cleaning_mode"),
            ("switch", "customized_cleaning"),
            ("select", "cleangenius"),
        ):
            entity_id = related(registry.entities.values(), owner, domain, key)
            if not entity_id and key != "cleaning_mode":
                continue
            if self._control_matches_expected(entity_id, key, current.cleaning_mode):
                continue
            self.engine.halt("Изменены настройки уборки. Очередь остановлена.")
            return

    @callback
    def _control_transition(self, entity_id: str, state: Any, key: str) -> None:
        if (
            state.state == "unavailable"
            and key != "cleangenius"
            and self._is_current_control(entity_id, key)
        ):
            self._schedule_control_check()
            return
        expected = (
            self._expected_mode(entity_id, state)
            if key == "cleaning_mode"
            else state.state == "off"
        )
        if expected:
            self._schedule_control_check()
            return
        message = (
            "Режим изменен вручную. Очередь остановлена."
            if key == "cleaning_mode"
            else "Изменены настройки уборки. Очередь остановлена."
        )
        self.engine.halt(message)

    @callback
    def _mode_options_changed(self, entity_id: str, state: Any, old_state: Any) -> None:
        if old_state.attributes.get("options") != state.attributes.get(
            "options"
        ) and self._is_current_control(entity_id, "cleaning_mode"):
            self._schedule_control_check()

    @callback
    def _pending_suction_task(self, entity_id: str) -> CleanTask | None:
        """Find a future explicit power selection owned by this native entity."""
        registry = er.async_get(self.hass)
        return next(
            (
                pending
                for pending in self.engine.tasks[self.engine.index + 1 :]
                if pending.suction_level is not None
                and (owner := registry.async_get(pending.robot_entity_id))
                and entity_id
                == related(registry.entities.values(), owner, "select", "suction_level")
            ),
            None,
        )

    @callback
    def _suction_transition(self, entity_id: str, state: Any, old_state: Any) -> bool:
        # Metadata changes are not manual power edits, including while the
        # current dispatch is still preparing its requested mode and power.
        if old_state and old_state.state == state.state:
            return False
        current = self.engine.current
        task = current if self._is_current_control(entity_id, "suction_level") else None
        if task is None or task.suction_level is None:
            # A later step may set power on this robot or another one. Preserve
            # an explicit manual edit before that queued selection overwrites it.
            task = self._pending_suction_task(entity_id)
        if task is None or task.suction_level is None:
            return False
        if (
            old_state is None
            or old_state.state in {"unknown", "unavailable"}
            or state.state in {"unknown", "unavailable"}
        ):
            # Native mode/availability updates are not explicit power edits.
            # A required current value still has to pass the settled raw check.
            if task is current:
                self._schedule_control_check()
            return True
        if state.state != task.suction_level:
            self.engine.halt("Мощность изменена вручную. Очередь остановлена.")
        elif task is current:
            self._schedule_control_check()
        return True

    @callback
    def control_intervention(self, entity_id: str, state: Any, old_state: Any) -> None:
        """Preserve explicit changes; settle only native availability transitions."""
        current = self.engine.current
        if not current:
            return
        if entity_id == current.robot_entity_id:
            self._schedule_control_check()
            return
        if self._suction_transition(entity_id, state, old_state):
            return
        if old_state and old_state.state == state.state:
            self._mode_options_changed(entity_id, state, old_state)
            return
        changed = self._owned_control(entity_id)
        if not changed:
            return
        if changed.domain == "select" and self._control_key(changed, "cleaning_mode"):
            self._control_transition(entity_id, state, "cleaning_mode")
            return
        key = next(
            (
                key
                for key in ("customized_cleaning", "cleangenius")
                if self._control_key(changed, key)
            ),
            None,
        )
        if changed.domain in {"select", "switch"} and key:
            self._control_transition(entity_id, state, key)

    async def state_event(self, event: Any) -> None:
        """Read already-pushed HA state; there is no polling or completion delay."""
        entity_id = event.data.get("entity_id", "")
        state = event.data.get("new_state")
        if entity_id not in self.watched or not state:
            return
        self.control_intervention(entity_id, state, event.data.get("old_state"))
        async with self.event_lock:
            for robot in self.backend.catalog():
                if entity_id == robot.entity_id:
                    await self.engine.robot_state(entity_id, state.state)
                elif entity_id == robot.history_entity_id:
                    await self.engine.history_event(
                        robot.entity_id, dict(state.attributes)
                    )
        self.publish()

    @callback
    def error_event(self, event: Any) -> None:
        """Invalidate the owned queue after a physical robot error."""
        current = self.engine.current
        if current and event.data.get("entity_id") == current.robot_entity_id:
            self.engine.halt("Ошибка пылесоса. Очередь остановлена.")

    @callback
    def stop_enrollment(self, expected: Enrollment | None = None) -> None:
        """Remove only the current window and erase its temporary identities."""
        if expected is not None and self.enrollment is not expected:
            return
        if self.enrollment_timer:
            self.enrollment_timer.cancel()
            self.enrollment_timer = None
        if self.enrollment_webhook_id:
            webhook.async_unregister(self.hass, self.enrollment_webhook_id)
            self.enrollment_webhook_id = None
        if self.enrollment:
            self.enrollment.close()
            self.enrollment = None

    async def enrollment_service(self, call: ServiceCall) -> dict[str, Any]:
        """Manage a separate observe-only URL through HA's admin-service wrapper."""
        if call.service == "enrollment_stop":
            self.stop_enrollment()
        if call.service == "enrollment_start":
            collision_message = "Enrollment webhook ID is already in use"
            webhook_id = (
                validate_enrollment_webhook_id(call.data["webhook_id"])
                if "webhook_id" in call.data
                else secrets.token_urlsafe(32)
            )
            if webhook_id == self.webhook_id:
                raise ServiceValidationError(collision_message)
            enrollment = Enrollment(call.data["skill_id"])
            try:
                webhook.async_register(
                    self.hass,
                    DOMAIN,
                    "Vacuum owner enrollment",
                    webhook_id,
                    partial(self.enrollment_webhook, window=enrollment),
                    local_only=False,
                    allowed_methods=("POST",),
                )
            except ValueError:
                raise ServiceValidationError(collision_message) from None
            self.stop_enrollment()
            self.enrollment = enrollment
            self.enrollment_webhook_id = webhook_id
            self.enrollment_timer = self.hass.loop.call_later(
                ENROLLMENT_TTL, partial(self.stop_enrollment, expected=enrollment)
            )
            return {
                "active": True,
                "expires_in": ENROLLMENT_TTL,
                "webhook_path": f"/api/webhook/{self.enrollment_webhook_id}",
            }
        return (
            self.enrollment.status()
            if self.enrollment
            else {"active": False, "user_ids": [], "expires_in": 0}
        )

    @staticmethod
    async def _public_request(request: web.Request) -> Any:
        if (
            request.content_type != "application/json"
            or request.content_length is None
            or not 0 < request.content_length <= MAX_BODY
        ):
            raise web.HTTPBadRequest
        return json.loads(await request.read())

    async def enrollment_webhook(
        self,
        _hass: HomeAssistant,
        _webhook_id: str,
        request: web.Request,
        *,
        window: Enrollment | None = None,
    ) -> web.Response:
        """Observe only the registered window, even when its URL is later reused."""
        enrollment = self.enrollment if window is None else window
        if (
            not enrollment
            or enrollment is not self.enrollment
            or _webhook_id != self.enrollment_webhook_id
        ):
            return web.Response(status=403)
        try:
            response = enrollment.observe(await self._public_request(request))
        except web.HTTPException as error:
            return web.Response(status=error.status)
        except (ValueError, TypeError):
            return web.Response(status=403)
        return web.json_response(response)

    async def webhook(
        self, _hass: HomeAssistant, _webhook_id: str, request: web.Request
    ) -> web.Response:
        """Require the secret URL and configured skill/user allowlist together."""
        if not self.dialogs:
            return web.Response(status=403)
        try:
            response = await self.dialogs.handle(await self._public_request(request))
        except web.HTTPException as error:
            return web.Response(status=error.status)
        except (ValueError, TypeError, DialogsDeniedError):
            return web.Response(status=403)
        return web.json_response(response)

    @callback
    def close(self, _event: Any = None) -> None:
        """Unregister only our endpoint/listeners and discard the in-memory queue."""
        if self._control_check_handle:
            self._control_check_handle.cancel()
            self._control_check_handle = None
        self.stop_enrollment()
        self.engine.close()
        if self.dialogs:
            self.dialogs.close()
        if self.webhook_id:
            webhook.async_unregister(self.hass, self.webhook_id)
        for unsubscribe in self.unsubscribers:
            unsubscribe()
        self.unsubscribers.clear()


async def async_setup(hass: HomeAssistant, config: dict[str, Any]) -> bool:
    """Start with an empty safe catalog when no robot or skill is configured."""
    router = hass.data[DOMAIN] = Router(hass, config[DOMAIN])
    for name, schema in SERVICE_SCHEMAS.items():
        hass.services.async_register(
            DOMAIN,
            name,
            router.service,
            schema=schema,
            supports_response=SupportsResponse.OPTIONAL,
        )
    async_register_admin_service(
        hass,
        DOMAIN,
        "prepare_voice_pack",
        router.prepare_voice_pack_service,
        vol.Schema(
            {
                vol.Required("robot_entity_id"): cv.entity_id,
                vol.Required("url"): cv.string,
                vol.Required("lang_id"): cv.string,
            }
        ),
        SupportsResponse.ONLY,
    )
    for name in ("enrollment_start", "enrollment_status", "enrollment_stop"):
        schema = (
            vol.Schema(
                {
                    vol.Required("skill_id"): vol.All(
                        cv.string, vol.Length(min=1, max=256)
                    ),
                    vol.Optional("webhook_id"): validate_enrollment_webhook_id,
                }
            )
            if name == "enrollment_start"
            else vol.Schema({})
        )
        async_register_admin_service(
            hass,
            DOMAIN,
            name,
            router.enrollment_service,
            schema,
            SupportsResponse.OPTIONAL,
        )
    router.unsubscribers.extend(
        [
            hass.bus.async_listen("dreame_vacuum_task_status", router.task_event),
            hass.bus.async_listen("dreame_vacuum_error", router.error_event),
            hass.bus.async_listen(EVENT_STATE_CHANGED, router.state_event),
            hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, router.close),
        ]
    )
    for event_type in (
        "entity_registry_updated",
        "device_registry_updated",
        "area_registry_updated",
        "floor_registry_updated",
    ):
        router.unsubscribers.append(
            hass.bus.async_listen(event_type, router.registry_event)
        )
    if router.webhook_id:
        webhook.async_register(
            hass,
            DOMAIN,
            "Private vacuum Dialogs",
            router.webhook_id,
            router.webhook,
            local_only=False,
            allowed_methods=("POST",),
        )
    hass.async_create_task(
        discovery.async_load_platform(hass, "sensor", DOMAIN, {}, config)
    )
    return True
