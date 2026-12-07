# Copyright (C) 2026 alex-mextner
"""Run the real accepted-step methods against the pinned native availability contract."""

from __future__ import annotations

import ast
import asyncio
import importlib
import unittest
from dataclasses import replace
from pathlib import Path
from runpy import run_path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from typing import Any

ROOT = Path(__file__).parents[1]
fixture = run_path(str(Path(__file__).with_name("test_vacuum_voice_engine.py")))


def native_available(device: Any) -> bool:
    """Pinned select.py:186-200, fec086caf064f2681e8bcc7be20a0d0ef54f444d."""
    return (
        not device.status.mopping
        and (
            not (
                device.status.customized_cleaning
                and (not (device.status.zone_cleaning or device.status.spot_cleaning))
            )
        )
        and (not device.status.cleangenius_cleaning)
        and (not device.status.fast_mapping)
        and (not device.status.suction_unavailable)
        and (not device.status.cruising)
        and (
            not (
                device.status.max_suction_power
                and (
                    (
                        device.capability.max_suction_power_extended
                        and device.status.mopping_after_sweeping
                    )
                    or device.status.sweeping
                )
            )
        )
    )


def load_backend(core: Any, catalog: Any, subscribe: Any) -> type:
    """Load production methods without importing Home Assistant."""
    source = ast.parse((ROOT / "custom_components/vacuum_voice/backend.py").read_text())
    definition = next(
        node
        for node in source.body
        if isinstance(node, ast.ClassDef) and node.name == "HABackend"
    )
    module = ast.parse("from __future__ import annotations")
    module.body.append(definition)
    namespace = {
        name: value for name, value in vars(core).items() if not name.startswith("__")
    }
    namespace.update(
        asyncio=asyncio,
        replace=replace,
        callback=lambda value: value,
        BAD_STATES=catalog.BAD_STATES,
        MODE_OPTIONS=catalog.MODE_OPTIONS,
        MODE_CONFIRM_TIMEOUT=0.02,
        HomeAssistantError=RuntimeError,
        POLICY_CONTROL="control",
        controls_ready=catalog.controls_ready,
        er=SimpleNamespace(async_get=lambda hass: hass.registry),
        async_track_state_change_event=subscribe,
    )
    with TemporaryDirectory(prefix="vacuum-suction-adapter-") as directory:
        path = Path(directory) / "adapter.py"
        path.write_text(ast.unparse(module))
        return run_path(str(path), init_globals=namespace)["HABackend"]


def native_fixture() -> tuple:
    """Represent native registry, controls, and confirmed capability facts."""
    robot_id, mode_id, suction_id, history_id = (
        "vacuum.fixture",
        "select.fixture_cleaning_mode",
        "select.fixture_suction_level",
        "sensor.fixture_cleaning_history",
    )
    entries = {}
    for domain, key in [
        ("vacuum", "vacuum"),
        ("select", "cleaning_mode"),
        ("select", "suction_level"),
        ("switch", "customized_cleaning"),
        ("sensor", "cleaning_history"),
    ]:
        entity = robot_id if domain == "vacuum" else domain + ".fixture_" + key
        entries[entity] = SimpleNamespace(
            entity_id=entity,
            device_id="fixture",
            platform="dreame_vacuum",
            domain=domain,
            unique_id="fixture_" + ("dreame_vacuum" if domain == "vacuum" else key),
            disabled_by=None,
            translation_key=key,
            config_entry_id="fixture",
        )
    states = {
        robot_id: SimpleNamespace(state="docked", attributes={}),
        mode_id: SimpleNamespace(
            state="sweeping_and_mopping",
            attributes={"options": ["sweeping", "sweeping_and_mopping"]},
        ),
        suction_id: SimpleNamespace(
            state="standard",
            attributes={"options": ["quiet", "standard", "strong", "turbo"]},
        ),
        "switch.fixture_customized_cleaning": SimpleNamespace(
            state="off", attributes={}
        ),
        history_id: SimpleNamespace(state="2026-12-07T00:00:00+00:00", attributes={}),
    }
    status = SimpleNamespace(
        mopping=False,
        customized_cleaning=False,
        zone_cleaning=False,
        spot_cleaning=False,
        cleangenius_cleaning=False,
        fast_mapping=False,
        suction_unavailable=False,
        cruising=False,
        max_suction_power=True,
        mopping_after_sweeping=False,
        sweeping=False,
        suction_level_list={"quiet": 0, "standard": 1, "strong": 2, "turbo": 3},
    )
    device = SimpleNamespace(
        device_connected=True,
        status=status,
        capability=SimpleNamespace(
            max_suction_power=True, max_suction_power_extended=False
        ),
    )
    return robot_id, mode_id, suction_id, history_id, entries, states, status, device


def build_fixture() -> Any:
    core, engine_module = fixture["load_modules"]()
    catalog = importlib.import_module(core.__package__ + ".catalog")
    listeners = []
    behavior = {"mode": "restore"}

    def subscribe(_hass: Any, ids: list[str], listener: Any) -> Any:
        item = (set(ids), listener)
        listeners.append(item)
        return lambda: listeners.remove(item)

    backend_type = load_backend(core, catalog, subscribe)
    (robot_id, mode_id, suction_id, history_id, entries, states, status, device) = (
        native_fixture()
    )
    calls = []

    def write(entity_id: str, value: str, attributes: dict) -> None:
        states[entity_id] = SimpleNamespace(state=value, attributes=attributes)
        for ids, listener in tuple(listeners):
            if entity_id in ids:
                listener(None)

    def publish_suction() -> None:
        available = native_available(device)
        write(
            suction_id,
            "standard" if available else "unavailable",
            {
                "options": list(status.suction_level_list)
                if available
                else ["unavailable"]
            },
        )

    async def call(domain: str, service: str, data: dict, **_kwargs: Any) -> None:
        calls.append({"domain": domain, "service": service, "data": dict(data)})
        if domain != "select":
            return
        entity_id, option = data["entity_id"], data["option"]
        if entity_id == mode_id:
            status.sweeping = option == "sweeping"
        write(entity_id, option, states[entity_id].attributes)
        if entity_id != mode_id:
            return
        if option == "sweeping":
            publish_suction()
            return
        if behavior["mode"] == "lose_option":
            status.suction_level_list.pop("quiet")
        elif behavior["mode"] == "stay_unavailable":
            status.suction_unavailable = True
        # Mode acknowledgement and restored native availability are distinct writes.
        asyncio.get_running_loop().call_soon(publish_suction)

    hass = SimpleNamespace(
        states=SimpleNamespace(get=states.get),
        services=SimpleNamespace(has_service=lambda *_args: True, async_call=call),
        registry=SimpleNamespace(entities=entries, async_get=entries.get),
        data={"dreame_vacuum": {"fixture": SimpleNamespace(device=device)}},
    )
    backend = backend_type(hass, {})
    robot = core.Robot(
        robot_id,
        "Борис",
        rooms=(core.Room(1, "Кухня"),),
        map_id="verified-map",
        mode_entity_id=mode_id,
        suction_entity_id=suction_id,
        history_entity_id=history_id,
        ready=True,
    )

    def current_catalog() -> tuple:
        levels, current = catalog._suction(states.get, suction_id)
        return (replace(robot, suction_levels=levels, suction_level=current),)

    backend.catalog = current_catalog
    errors = []
    dispatch_name = (
        "dispatch_accepted" if hasattr(backend, "dispatch_accepted") else "dispatch"
    )
    dispatch = getattr(backend, dispatch_name)

    async def record(task: Any, valid: Any, *, context: Any = None) -> None:
        try:
            await dispatch(task, valid, context=context)
        except core.PlanError as error:
            errors.append(error.code)
            raise

    setattr(backend, dispatch_name, record)
    engine = engine_module.Engine(backend)
    return SimpleNamespace(
        core=core,
        backend=backend,
        engine=engine,
        states=states,
        status=status,
        robot_id=robot_id,
        suction_id=suction_id,
        history_id=history_id,
        calls=calls,
        errors=errors,
        behavior=behavior,
    )


class SuctionTransitionTests(unittest.IsolatedAsyncioTestCase):
    """Exercise one accepted dry-to-wet handoff and two fail-closed outcomes."""

    def setUp(self) -> None:
        self.fixture = build_fixture()

    def tearDown(self) -> None:
        self.fixture.engine.close()

    async def _finish_dry(self) -> str:
        f = self.fixture
        robots = f.backend.catalog()
        tasks = [
            f.core.structured_task(
                robots, f.robot_id, "vacuum_only", "segments", segments=[1]
            ),
            f.core.structured_task(
                robots,
                f.robot_id,
                "vacuum_and_mop",
                "segments",
                segments=[1],
                suction_level="quiet",
            ),
        ]
        accepted = await f.engine.submit(tasks, dry_run=False)
        self.assertTrue(accepted["ok"], accepted)
        self.assertEqual(len(f.calls), 2)
        self.assertEqual(f.states[f.suction_id].attributes["options"], ["unavailable"])
        started = f.engine.started_at
        await f.engine.task_event(
            f.robot_id,
            {
                "completed": False,
                "status": "SEGMENT_CLEANING",
                "cleaning_mode": "SWEEPING",
                "active_segments": [1],
            },
        )
        await f.engine.task_event(f.robot_id, {"completed": True})
        history = {"owned": {"timestamp": started, "completed": True}}
        f.states[f.history_id].attributes = history
        await f.engine.history_event(f.robot_id, history)
        return accepted["accepted_queue_id"]

    async def test_accepted_dry_then_wet_confirms_restored_power_before_clean(
        self,
    ) -> None:
        accepted = await self._finish_dry()
        f = self.fixture
        self.assertEqual(f.engine.status, "starting", f.engine.snapshot())
        self.assertEqual(f.engine.accepted_queue_id, accepted)
        self.assertEqual(f.engine.current.cleaning_mode, "vacuum_and_mop")
        self.assertEqual(
            [call["data"].get("option") for call in f.calls],
            ["sweeping", None, "sweeping_and_mopping", "quiet", None],
        )
        self.assertEqual(f.states[f.suction_id].state, "quiet")
        self.assertEqual(f.errors, [])

    async def test_option_loss_after_mode_ack_prevents_power_and_wet_start(
        self,
    ) -> None:
        self.fixture.behavior["mode"] = "lose_option"
        await self._finish_dry()
        f = self.fixture
        self.assertEqual(f.engine.status, "halted")
        self.assertEqual(
            [call["data"].get("option") for call in f.calls],
            ["sweeping", None, "sweeping_and_mopping"],
        )
        self.assertEqual(f.errors, ["suction_unavailable"])

    async def test_missing_availability_expires_in_existing_mode_window(self) -> None:
        self.fixture.behavior["mode"] = "stay_unavailable"
        await self._finish_dry()
        f = self.fixture
        self.assertEqual(f.engine.status, "halted")
        self.assertEqual(
            [call["data"].get("option") for call in f.calls],
            ["sweeping", None, "sweeping_and_mopping"],
        )
        self.assertEqual(f.errors, ["suction_unconfirmed"])


if __name__ == "__main__":
    unittest.main()
