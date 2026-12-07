# Copyright (C) 2026 alex-mextner
"""Native arrow holds for the observed Yandex TV browser connection."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable, Coroutine

    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)
_BROWSER_APP = "com.yandex.browser.tv"
_KEYS = {
    name: f"KEYCODE_DPAD_{name.upper()}" for name in ("up", "down", "left", "right")
}
_UNAVAILABLE = {"off", "unknown", "unavailable"}


@dataclass(frozen=True)
class BrowserTarget:
    """Keep the native API and entity identities together, without owning it."""

    api: Any
    remote_id: str
    media_id: str
    available: bool


@dataclass
class BrowserPress:
    """Bind one physical press to its original Android connection generation."""

    press_id: str
    key: str
    target: BrowserTarget
    generation: int
    short_sent: bool = False


class BrowserCommandError(Exception):
    """The existing Android transport refused a native held key."""


class AndroidBrowserTarget:
    """Resolve the optional native integration without importing its library."""

    def __init__(self, hass: HomeAssistant, media_id: str | None) -> None:
        """Remember the configured media entity and its registry identity."""
        self.hass, self.media_id = hass, media_id
        self._registry_id: str | None = None

    def __call__(self) -> BrowserTarget | None:
        """Resolve a supported native API and both available entities."""
        if not self.media_id:
            return None
        # Keep EKF usable when Android Remote is absent or not configured.
        from homeassistant.helpers import entity_registry as er  # noqa: PLC0415

        from .keyboard_android import native_remote_id  # noqa: PLC0415

        registry = er.async_get(self.hass)
        media = registry.async_get(self._registry_id or self.media_id)
        if media is None or media.platform != "androidtv_remote":
            return None
        self._registry_id = media.id
        remote_id = native_remote_id(self.hass, media.entity_id)
        entry = self.hass.config_entries.async_get_entry(media.config_entry_id)
        api = getattr(entry, "runtime_data", None)
        if (
            remote_id is None
            or api is None
            or getattr(entry, "domain", None) != "androidtv_remote"
        ):
            return None
        methods = (
            "send_key_command",
            "add_current_app_updated_callback",
            "remove_current_app_updated_callback",
            "add_is_available_updated_callback",
            "remove_is_available_updated_callback",
        )
        if not hasattr(api, "current_app") or any(
            not callable(getattr(api, name, None)) for name in methods
        ):
            return None
        keyboard = getattr(api, "keyboard", None)
        if not callable(getattr(keyboard, "subscribe", None)) or not callable(
            getattr(keyboard, "async_snapshot", None)
        ):
            return None
        states = [
            self.hass.states.get(entity) for entity in (media.entity_id, remote_id)
        ]
        available = all(
            state is not None
            and state.state not in _UNAVAILABLE
            and not state.attributes.get("restored")
            for state in states
        )
        return BrowserTarget(api, remote_id, media.entity_id, available)


class BrowserNavigation:
    """Release synchronously before a new key can enter the native transport."""

    def __init__(
        self,
        resolve: Callable[[], BrowserTarget | None],
        cancel_navigation: Callable[[], None],
        spawn: Callable[[Coroutine], asyncio.Task] = asyncio.create_task,
    ) -> None:
        """Bind optional native observations to the existing hold cancellation."""
        self.resolve, self.cancel_navigation = resolve, cancel_navigation
        self.spawn = spawn
        self._target: BrowserTarget | None = None
        self._binding: object | None = None
        self._callbacks: tuple[Callable, Callable] | None = None
        self._connected: bool | None = None
        self._observation_revision = 0
        self._remove_connection: Callable[[], None] | None = None
        self._snapshot_task: asyncio.Task | None = None
        self._generation = 0
        self._last_press_id: str | None = None
        self._press: BrowserPress | None = None
        self._held: BrowserPress | None = None
        self._closed = False
        self._failed_session: tuple[Any, int] | None = None
        self._dispatches: dict[object, frozenset[str]] = {}

    def _unbind(self) -> None:
        if self._snapshot_task is not None:
            self._snapshot_task.cancel()
            self._snapshot_task = None
        if self._remove_connection is not None:
            self._remove_connection()
            self._remove_connection = None
        if self._target is not None and self._callbacks is not None:
            api = self._target.api
            api.remove_current_app_updated_callback(self._callbacks[0])
            api.remove_is_available_updated_callback(self._callbacks[1])
        self._callbacks = None
        self._binding = None

    def _cancel_owned(self) -> None:
        if self._press is not None or self._held is not None:
            self.cancel_navigation()
            self.release()
            self._press = None

    def refresh(self) -> BrowserTarget | None:
        """Require the current protocol's app, not HA's cached app_id."""
        target = None if self._closed else self.resolve()
        old = self._target
        if (old is None) != (target is None) or (
            old is not None
            and target is not None
            and (
                old.api is not target.api
                or old.remote_id != target.remote_id
                or old.media_id != target.media_id
            )
        ):
            self._unbind()
            self._generation += 1
            self._cancel_owned()
            self._target = target
            self._connected = None
            if target is not None:
                binding = self._binding = object()

                def app_changed(_app: str) -> None:
                    if self._binding is binding:
                        self.refresh()

                def available_changed(available: bool) -> None:  # noqa: FBT001
                    if not available:
                        self._connection_observed(binding, "unavailable")

                self._callbacks = (app_changed, available_changed)
                target.api.add_current_app_updated_callback(app_changed)
                target.api.add_is_available_updated_callback(available_changed)
                self._remove_connection = target.api.keyboard.subscribe(
                    lambda snapshot: self._connection_observed(
                        binding, snapshot.get("status")
                    )
                )
                revision = self._observation_revision
                self._snapshot_task = self.spawn(
                    self._initial_connection(target.api, binding, revision)
                )
        if (
            target is not None
            and target.available
            and self._connected is True
            and target.api.current_app == _BROWSER_APP
            and not (
                self._failed_session is not None
                and self._failed_session[0] is target.api
                and self._failed_session[1] == self._generation
            )
        ):
            return target
        self._cancel_owned()
        return None

    def _connection_observed(self, binding: object, status: str | None) -> None:
        if self._binding is not binding:
            return
        self._observation_revision += 1
        connected = status in {"idle", "ready", "sensitive", "stale", "unsupported"}
        if self._connected != connected:
            self._connected = connected
            self._generation += 1
            self._cancel_owned()

    async def _initial_connection(
        self, api: Any, binding: object, revision: int
    ) -> None:
        try:
            # The public subscription does not replay its initial state. Read
            # only connection status; never retain keyboard text or selection.
            status = (await api.keyboard.async_snapshot()).get("status")
        except Exception:
            _LOGGER.exception("Android connection observation unavailable")
            return
        if self._binding is binding and self._observation_revision == revision:
            self._connection_observed(binding, status)

    def capture(
        self, direction: str, press_id: str | None, route: tuple[str, bool] | None
    ) -> None:
        """Only a new physical press can adopt a browser connection."""
        target = self.refresh()
        if press_id == self._last_press_id:
            return
        self._last_press_id = press_id
        self._press = None
        if (
            press_id is not None
            and direction in _KEYS
            and route == ("tv", False)
            and target is not None
        ):
            self._press = BrowserPress(
                press_id, _KEYS[direction], target, self._generation
            )

    def for_press(self, press_id: str) -> BrowserPress | None:
        """Return the current browser press after checking connection freshness."""
        target = self.refresh()
        press = self._press
        if (
            target is not None
            and press is not None
            and press.press_id == press_id
            and press.generation == self._generation
            and press.target.api is target.api
        ):
            return press
        return None

    def note_short_sent(
        self, press_id: str | None, domain: str, service: str, payload: dict
    ) -> None:
        """Authorize a hold only after this press's final native dispatch succeeds."""
        press = self._press
        if press is None or press_id != press.press_id:
            return
        entities = payload.get("entity_id", [])
        entities = [entities] if isinstance(entities, str) else entities
        command = payload.get("command")
        if isinstance(command, (list, tuple)) and len(command) == 1:
            command = command[0]
        if (
            domain == "remote"
            and service == "send_command"
            and entities == [press.target.remote_id]
            and command == press.key
            and not payload.get("hold_secs")
            and payload.get("num_repeats", 1) == 1
        ):
            press.short_sent = True

    def start(self, press: BrowserPress) -> bool:
        """Check and write START_LONG without yielding between them."""
        if (
            self.for_press(press.press_id) is not press
            or not press.short_sent
            or self.dispatch_pending(press)
        ):
            return False
        self._held = press
        try:
            press.target.api.send_key_command(press.key, "START_LONG")
        except Exception as err:
            self._failed_session = (press.target.api, press.generation)
            # A transport can fail after accepting part of a write.
            self.release(press)
            raise BrowserCommandError from err
        return True

    def release(self, press: BrowserPress | None = None) -> None:
        """Attempt one matching END_LONG on the original API; never retry later."""
        held = self._held
        if held is None or (press is not None and press is not held):
            return
        self._held = None
        try:
            held.target.api.send_key_command(held.key, "END_LONG")
        except Exception:
            self._failed_session = (held.target.api, held.generation)
            # Losing the connection prevents a delivery guarantee. Forget this
            # lease now so a future connection cannot replay its release.
            _LOGGER.exception("Could not release the previous Android browser key")

    def cancelled(self, identity: tuple[str, str, str, bool] | None) -> None:
        """End only the cancelled generation, preserving a newly captured tap."""
        if identity is None:
            return
        press_id = identity[0]
        if self._held is not None and self._held.press_id == press_id:
            self.release(self._held)
        if self._press is not None and self._press.press_id == press_id:
            self._press = None

    def control_targets(self, entities: list[str]) -> set[str]:
        """Read configured Android entities without changing navigation state."""
        target = self.resolve()
        if target is None:
            return set()
        return {target.remote_id, target.media_id}.intersection(entities)

    def dispatch_pending(self, press: BrowserPress) -> bool:
        """Keep START out of a service's entire batch, including delayed writes."""
        entities = {press.target.remote_id, press.target.media_id}
        return any(
            entities.intersection(targets) for targets in self._dispatches.values()
        )

    def before_dispatch(self, entities: list[str]) -> object:
        """Release an overlapping key and retain ownership until the service ends."""
        token = object()
        self._dispatches[token] = frozenset(entities)
        if self._held is not None and self.dispatch_pending(self._held):
            self.cancel_navigation()
        return token

    def after_dispatch(self, token: object) -> None:
        """Remove only this completed, failed or cancelled service's ownership."""
        self._dispatches.pop(token, None)

    def close(self) -> None:
        """Detach observations and make a bounded final release attempt."""
        self._closed = True
        self.cancel_navigation()
        self.release()
        self._press = None
        self._unbind()

    async def async_close(self) -> None:
        """Finish the optional initial observation after releasing the key."""
        task = self._snapshot_task
        self.close()
        if task is not None:
            await asyncio.gather(task, return_exceptions=True)
