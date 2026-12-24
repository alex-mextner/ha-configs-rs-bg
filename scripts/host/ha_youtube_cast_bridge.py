# Copyright (C) 2026 alex-mextner
"""Bind the phone receiver to the existing authenticated host bridge."""

from __future__ import annotations

import logging
import os
import stat
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from ha_host_airplay import AirplayBridge
from ha_host_media_intent import REQUEST_ID, MediaIntentCoordinator, MediaNotDispatched
from ha_host_native_video import NativeVideoEndpoints
from ha_youtube_cast import CastRejected, reject
from ha_youtube_cast_backend import (
    PROTOCOL_VERSION,
    HostBackend,
    digest,
    private_json,
)
from ha_youtube_cast_host import READ_METHODS, GuardedHostBinding
from ha_youtube_cast_installation import MANIFEST, installed_dependencies_ready
from ha_youtube_cast_power import MAX_TOKEN, PowerGate
from ha_youtube_cast_prepare import read_manifest

if TYPE_CHECKING:
    from collections.abc import Callable

BINDING_TIMEOUT = 10.0
PRIVATE_FILE = 0o600
LOG = logging.getLogger("ha-host-actions.cast")


def read_ha_token(path: Path) -> str:
    """Use the explicitly provisioned integration credential, never another store."""
    metadata = path.lstat()
    if (
        not stat.S_ISREG(metadata.st_mode)
        or metadata.st_uid != os.getuid()
        or stat.S_IMODE(metadata.st_mode) != PRIVATE_FILE
    ):
        reject("power_auth_not_private")
    with path.open(encoding="utf-8") as stream:
        token = stream.read(MAX_TOKEN + 1).strip()
    if not token or len(token) > MAX_TOKEN or any(char in token for char in "\r\n"):
        reject("power_auth_invalid")
    return token


class ConfiguredPower:
    """Require current private HA auth for admission, independently of cleanup."""

    def __init__(self, path: Path, factory: Callable[..., Any]) -> None:
        """Retain configuration without requiring an optional credential at import."""
        self.path, self.factory = path, factory
        self.token = None
        self.gate = None

    def _current(self) -> Any:
        token = read_ha_token(self.path)
        if self.gate is None or token != self.token:
            self.gate = self.factory(token)
            self.token = token
        return self.gate

    def ready(self) -> bool:
        """Fail new admission closed while keeping exact owned cleanup available."""
        try:
            return self._current().ready() is True
        except (OSError, ValueError, TypeError):
            return False

    def snapshot(self, deadline: float) -> Any:
        """Read current power only with the configured credential."""
        return self._current().snapshot(deadline)

    def gallery_request(self, deadline: float) -> str:
        """Read the latest HA gallery request with the current private credential."""
        return self._current().gallery_request(deadline)

    def refresh(self, deadline: float) -> Any:
        """Refresh unavailable power through the established authority."""
        return self._current().refresh(deadline)

    def wake_if_current(
        self, before: str, deadline: float, *, may_dispatch: Callable[[], bool]
    ) -> Any:
        """Preserve the actual power gate's final dispatch predicate."""
        return self._current().wake_if_current(
            before, deadline, may_dispatch=may_dispatch
        )


def fireplace_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate before any admission, preserving the existing request ID format."""
    if (
        set(payload) not in ({"action"}, {"action", "request_id"})
        or payload.get("action") not in ("start", "next", "stop")
        or (
            "request_id" in payload
            and (
                payload["action"] not in ("start", "next")
                or not isinstance(payload["request_id"], str)
                or not REQUEST_ID.fullmatch(payload["request_id"])
            )
        )
    ):
        reject("invalid_fireplace_action")
    if payload["action"] in ("start", "next") and "request_id" not in payload:
        return {**payload, "request_id": str(uuid4())}
    return payload


class PhoneBridge:
    """Keep configuration-only discovery separate from explicit media admission."""

    def __init__(
        self,
        host: dict[str, Any],
        *,
        power_factory: Callable[..., Any] = PowerGate,
        dependency_home: Path | None = None,
        dependency_manifest: Path = MANIFEST,
    ) -> None:
        """Retain existing callbacks without any native or HA access."""
        self.host = host
        self.directory = Path(host["CONFIG_DIR"])
        self.endpoints = host["_fireplace_endpoints"]
        self.raw_rpc = self.endpoints.rpc
        self.not_dispatched = host["RpcNotDispatchedError"]
        error_type = host.get("FireplaceError")
        self.transport_errors = (
            (error_type,)
            if (isinstance(error_type, type) and issubclass(error_type, Exception))
            else ()
        )
        self.original_fireplace = host["kodi_fireplace"]
        self.power_factory = power_factory
        self.dependency_home = dependency_home or Path.home()
        self.dependency_manifest = dependency_manifest
        self.lock = threading.RLock()
        self.instance: HostBackend | None = None
        self.coordinator: MediaIntentCoordinator | None = None
        self._gallery_callbacks: dict[str, Callable[..., Any]] | None = None
        self.native_video = NativeVideoEndpoints(host, self.media)
        self.airplay = AirplayBridge(
            self.media, self.directory / "airplay-sessions.json"
        )

    def enabled(self) -> bool:
        """Require explicit private configuration; absence leaves legacy routes."""
        path = self.directory / "youtube-cast-host.json"
        if not path.exists() and not path.is_symlink():
            return False
        value = private_json(path)
        if (
            set(value) != {"version", "enabled"}
            or type(value["version"]) is not int
            or value["version"] != PROTOCOL_VERSION
            or type(value["enabled"]) is not bool
        ):
            reject("cast_configuration_invalid")
        return value["enabled"]

    def coordinated(self) -> bool:
        """Never bypass an existing durable admission after configuration removal."""
        return self.enabled() or (self.directory / "media-intent.json").exists()

    def backend(self, *, require_dependencies: bool = True) -> HostBackend:
        """Create the concrete shared binding only when every public seam exists."""
        with self.lock:
            if not self.enabled() or (
                require_dependencies
                and not installed_dependencies_ready(
                    self.dependency_home, self.dependency_manifest
                )
            ):
                reject("backend_not_ready")
            if self.instance is None:
                self._bind()
            if self.instance is None or not self.instance.ready():
                reject("backend_not_ready")
            return self.instance

    def _bind(self) -> None:
        controller = self.endpoints.controller()
        identity = getattr(controller, "preparation_identity", None)
        cancel = getattr(controller, "cancel_preparation", None)
        delivery = getattr(controller, "delivery_identities", None)
        if not callable(identity) or not callable(cancel) or not callable(delivery):
            reject("fireplace_cancellation_unbound")
        coordinator = MediaIntentCoordinator(
            self.directory / "media-intent.json",
            ConfiguredPower(self.directory / "ha-token", self.power_factory),
            self._native_rpc,
            fireplace_identity=identity,
            cancel_fireplace=cancel,
            fireplace_delivery=delivery,
        )
        if self._gallery_callbacks is not None:
            coordinator.bind_gallery(**self._gallery_callbacks)
        picture_handoff = getattr(controller, "bind_picture_handoff", None)
        if callable(picture_handoff):
            picture_handoff(coordinator.may_replace_owned_gallery)
        native = GuardedHostBinding(
            self._native_rpc,
            coordinator=coordinator,
            transport_errors=self.transport_errors,
        )
        instance = HostBackend(self.directory / "youtube-cast", native)
        coordinator.cancel_cast = instance.cancel
        self.coordinator, self.instance = coordinator, instance

    def _native_rpc(self, method: str, params: dict[str, Any], deadline: float) -> Any:
        try:
            return self.raw_rpc(method, params, deadline)
        except self.not_dispatched as error:
            raise MediaNotDispatched(str(error)) from error
        except self.transport_errors as error:
            if str(error) != "rpc_unavailable":
                raise
            message = "native_rpc_unavailable"
            raise OSError(message) from error

    def media(self) -> MediaIntentCoordinator:
        """Bind shared authority for explicit non-YouTube media."""
        with self.lock:
            if self.coordinator is None:
                self._bind()
            if self.coordinator is None or not self.coordinator.ready():
                reject("backend_not_ready")
            return self.coordinator

    def bind_gallery(
        self,
        *,
        owns_picture_file: Callable[[str], bool],
        fence_pending_video: Callable[[], None],
        yield_to_video: Callable[[float], None],
    ) -> None:
        """Retain picture callbacks for current and future lazy coordinator binding."""
        callbacks = {
            "owns_picture_file": owns_picture_file,
            "fence_pending_video": fence_pending_video,
            "yield_to_video": yield_to_video,
        }
        if not all(callable(callback) for callback in callbacks.values()):
            reject("gallery_binding_invalid")
        with self.lock:
            self._gallery_callbacks = callbacks
            if self.coordinator is not None:
                self.coordinator.bind_gallery(**callbacks)

    def gallery_begin(
        self, invoke: Callable[[], Any], *, request_id: str, deadline: float
    ) -> Any:
        """Accept gallery preparation under the same durable media authority."""
        return self.media().gallery_begin(
            invoke, request_id=request_id, deadline=deadline
        )

    def gallery_actor(
        self,
        validate: Callable[[], None],
        invoke: Callable[[], Any],
        *,
        opening: bool,
        deadline: float,
        expected_power_revision: str | None = None,
    ) -> Any:
        """Route every managed picture mutation through the shared video authority."""
        return self.media().gallery_actor(
            validate,
            invoke,
            opening=opening,
            deadline=deadline,
            expected_power_revision=expected_power_revision,
        )

    def cancel_media_intent(self) -> tuple[str, tuple[str, ...]] | None:
        """Fence queued media locally without blocking the established power action."""
        try:
            with self.lock:
                if self.coordinator is None and self.coordinated():
                    self._bind()
                coordinator = self.coordinator
            if coordinator is not None:
                return coordinator.cancel_media_intent()
        except (OSError, ValueError, TypeError, KeyError) as error:
            LOG.warning("media cancellation failed type=%s", type(error).__name__)
        return None

    def confirm_power_stopped(self, fence: tuple[str, tuple[str, ...]] | None) -> bool:
        """Accept only the existing stop endpoint's confirmed native shutdown."""
        try:
            coordinator = self.coordinator
            return bool(
                coordinator is not None and coordinator.confirm_power_stopped(fence)
            )
        except (OSError, ValueError, TypeError, KeyError) as error:
            LOG.warning(
                "media shutdown settlement failed type=%s", type(error).__name__
            )
            return False

    def capabilities(self) -> dict[str, Any]:
        """Report configuration and uncertainty without power or native polling."""
        try:
            ready = self.backend().ready()
        except (CastRejected, OSError, ValueError, TypeError, KeyError):
            ready = False
        result = {"protocol": PROTOCOL_VERSION, "ready": ready}
        if self.coordinator is not None:
            delivery = self.coordinator.delivery_status()
            result["delivery"] = delivery
            if delivery["blocked"]:
                result["ready"] = False
        return result

    def action(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Use the existing strict request schema and durable backend journal."""
        return self.backend(
            require_dependencies=payload.get("action") == "start"
        ).dispatch(payload)

    def manifest(self, query: dict[str, list[str]]) -> bytes:
        """Preserve active cast delivery during a later failed preparation."""
        return read_manifest(self.directory / "youtube-cast", query)

    def event(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Accept only a correlated natural-end observation from the Kodi service."""
        self.backend(require_dependencies=False)
        self.coordinator.native_event(payload, time.monotonic() + BINDING_TIMEOUT)
        return {"protocol": PROTOCOL_VERSION, "accepted": True}

    def _fence_fireplace_stop(self) -> None:
        """Bind under the local lock; settle exact older delivery outside that lock."""
        try:
            with self.lock:
                if self.coordinator is None and self.coordinated():
                    self._bind()
                coordinator = self.coordinator
            if coordinator is not None:
                coordinator.admit_fireplace_stop(time.monotonic() + BINDING_TIMEOUT)
        except (OSError, ValueError, TypeError, KeyError) as error:
            LOG.warning("stop admission fence failed type=%s", type(error).__name__)

    def fireplace(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Admit new media; preserve the controller's exact cleanup on Stop."""
        if payload.get("action") not in ("start", "next", "stop"):
            return self.original_fireplace(payload)
        if payload["action"] == "stop":
            if not self._cleanup_coordinated():
                return self.original_fireplace(payload)
            payload = fireplace_payload(payload)
            self._fence_fireplace_stop()
        elif self.coordinated():
            payload = fireplace_payload(payload)
            self.media().admit_fireplace(
                payload["request_id"], time.monotonic() + BINDING_TIMEOUT
            )
        return self.original_fireplace(payload)

    def close(self) -> None:
        """Cancel pending phone preparation before the host service exits."""
        try:
            self.airplay.close()
        except Exception as error:  # noqa: BLE001 - other shutdown handlers still run
            LOG.warning("airplay shutdown failed type=%s", type(error).__name__)
        if self.instance is not None:
            try:
                self.instance.close()
            except Exception as error:  # noqa: BLE001 - preserve other bridge shutdown handlers
                LOG.warning("phone shutdown failed type=%s", type(error).__name__)

    def _observe_fireplace_read(self, method: str, result: Any) -> None:
        """Use existing native reads as delivery proof without starting idle polling."""
        coordinator = self.coordinator
        if coordinator is None:
            return
        if method == "Player.GetActivePlayers" and result == []:
            coordinator.observe_native_file(None)
        elif method == "Player.GetItem" and isinstance(result, dict):
            item = result.get("item")
            file = item.get("file") if isinstance(item, dict) else None
            if isinstance(file, str) and file:
                coordinator.observe_native_file(digest(file.split("|", 1)[0]))

    def _cleanup_coordinated(self) -> bool:
        """Keep the exact cleanup guard active even with broken optional config."""
        try:
            return self.coordinated()
        except (OSError, ValueError, TypeError, KeyError):
            return True

    def _fireplace_dispatch_bound(self, method: str) -> bool:
        """Resolve admission before dispatch, with independent owned cleanup."""
        cleanup = method in {"Player.Stop", "Player.SetRepeat"}
        coordinated = self._cleanup_coordinated() if cleanup else self.coordinated()
        if not coordinated:
            return False
        if cleanup:
            with self.lock:
                if self.coordinator is None:
                    self._bind()
        else:
            self.media()
        return True

    def fireplace_rpc(
        self, method: str, params: dict[str, Any], deadline: float
    ) -> Any:
        """Use the controller's exact exception class for predispatch rejection."""
        if method in READ_METHODS:
            result = self.raw_rpc(method, params, deadline)
            try:
                self._observe_fireplace_read(method, result)
            except (OSError, ValueError, TypeError, KeyError) as error:
                LOG.warning("delivery observation failed type=%s", type(error).__name__)
            return result
        try:
            coordinated = self._fireplace_dispatch_bound(method)
        except (OSError, ValueError, TypeError, KeyError) as error:
            message = "media_admission_unavailable"
            raise self.not_dispatched(message) from error
        if not coordinated:
            return self.raw_rpc(method, params, deadline)
        try:
            return self.coordinator.fireplace_rpc(method, params, deadline)
        except MediaNotDispatched as error:
            raise self.not_dispatched(str(error)) from error
        except CastRejected as error:
            # A cleanup observation can fail after dispatch. Do not relabel it as
            # undispatched, and preserve the controller's ordinary bounded error.
            error_type = (
                self.transport_errors[0] if self.transport_errors else CastRejected
            )
            raise error_type(str(error)) from error


def install_routes(
    host: dict[str, Any],
    *,
    power_factory: Callable[..., Any] = PowerGate,
    dependency_home: Path | None = None,
    dependency_manifest: Path = MANIFEST,
) -> PhoneBridge:
    """Register on the same authenticated listener, without enabling a receiver."""
    binding = PhoneBridge(
        host,
        power_factory=power_factory,
        dependency_home=dependency_home,
        dependency_manifest=dependency_manifest,
    )
    host["CastRejected"] = CastRejected
    binding.endpoints.bind_media_rpc(binding.fireplace_rpc)
    host["kodi_fireplace"] = binding.fireplace
    host["ROUTES"].update(
        {
            ("POST", "/kodi/fireplace"): binding.fireplace,
            ("POST", "/kodi/native-video"): binding.native_video.command,
            ("POST", "/kodi/airplay"): binding.airplay.action,
            ("GET", "/kodi/cast/capabilities"): binding.capabilities,
            ("POST", "/kodi/cast"): binding.action,
            ("GET", "/kodi/cast/manifest"): binding.manifest,
            ("POST", "/kodi/cast/event"): binding.event,
        }
    )
    host["BODY_ROUTES"].update(
        {
            ("POST", "/kodi/native-video"),
            ("POST", "/kodi/cast"),
            ("POST", "/kodi/cast/event"),
            ("POST", "/kodi/airplay"),
        }
    )
    host["QUERY_ROUTES"].add(("GET", "/kodi/cast/manifest"))
    return binding
