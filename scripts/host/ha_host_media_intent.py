# Copyright (C) 2026 alex-mextner
"""Coordinate explicit phone/fireplace intent without taking ownership from a title."""

from __future__ import annotations

import os
import re
import stat
import threading
import time
from copy import deepcopy
from dataclasses import asdict
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from ha_host_airplay_intent import AirplayIntent, airplay_request
from ha_host_native_video import (
    NativeVideoIntent,
    native_delivery_hashes,
    native_request,
    validate_guinea_members,
    validate_native_pending,
)
from ha_youtube_cast import DIGEST, CastRejected, CastRequest, reject
from ha_youtube_cast_backend import (
    adapter_url,
    canonical_uuid,
    digest,
    manifest_url,
    private_json,
    validate_request,
)
from ha_youtube_cast_power import remaining, revision
from ha_youtube_cast_runtime import write_private_json

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

REQUEST_ID = re.compile(r"[A-Za-z0-9_.:+-]{1,96}")
PRIVATE_DIRECTORY = 0o700
MAX_IDENTITIES = 2
PICTURE_PLAYER_ID = 2
STATE_VERSION = 3
DELIVERY_STATE_VERSION = 2
MAX_DELIVERIES = 8
POWER_READY_TIMEOUT = 120.0
READ_METHODS = frozenset(
    {
        "Player.GetActivePlayers",
        "Player.GetItem",
        "Player.GetProperties",
        "Application.GetProperties",
    }
)
FIREPLACE_ACTORS = frozenset(
    {
        "Player.Open",
        "Player.Stop",
        "Player.SetRepeat",
        "Player.PlayPause",
    }
)


class MediaNotDispatched(CastRejected):
    """A shared guard rejected an actor before it reached the native transport."""


class MediaIntentCoordinator(AirplayIntent, NativeVideoIntent):
    """Serialize bridge actors and persist supersession across process restarts."""

    state_version = STATE_VERSION
    not_dispatched = MediaNotDispatched

    def __init__(  # noqa: PLR0913 - independent public power/media boundaries
        self,
        path: Path,
        power: Any,
        rpc: Callable[..., Any],
        *,
        cancel_fireplace: Callable[[str], None] | None,
        fireplace_identity: Callable[[], str] | None,
        cancel_cast: Callable[[CastRequest], None] | None = None,
        fireplace_delivery: Callable[[], list[dict[str, Any]]] | None = None,
    ) -> None:
        """Load private intent only; no power, native polling or actor calls."""
        self.path, self.power, self.raw_rpc = path, power, rpc
        self.cancel_fireplace, self.cancel_cast = cancel_fireplace, cancel_cast
        self.fireplace_identity = fireplace_identity
        self.fireplace_delivery = fireplace_delivery
        self.lock = threading.RLock()
        self._gallery_callbacks = None
        self.record = None
        self._airplay_admissions = {}
        self._airplay_controls = {}
        self._legacy_fireplace_stop = None
        self.valid = True
        try:
            parent = path.parent.lstat()
            if (
                not stat.S_ISDIR(parent.st_mode)
                or parent.st_uid != os.getuid()
                or stat.S_IMODE(parent.st_mode) != PRIVATE_DIRECTORY
            ):
                reject("media_state_not_private")
            if path.exists() or path.is_symlink():
                self.record = private_json(path)
                self._upgrade()
                self._validate(self.record)
        except (OSError, ValueError, TypeError, KeyError):
            self.valid = False
            self.record = None

    def bind_gallery(
        self,
        *,
        owns_picture_file: Callable[[str], bool],
        fence_pending_video: Callable[[], None],
        yield_to_video: Callable[[float], None],
    ) -> None:
        """Bind exact manifest ownership and picture actors without native I/O."""
        callbacks = (owns_picture_file, fence_pending_video, yield_to_video)
        if not all(callable(callback) for callback in callbacks):
            reject("gallery_binding_invalid")
        with self.lock:
            self._gallery_callbacks = callbacks

    def _ensure_media_journal(self) -> None:
        if self.record is None:
            self.record = {
                "version": STATE_VERSION,
                "owner": "none",
                "lease": str(uuid4()),
                "request": {},
                "revision": "unobserved",
                "baseline": None,
                "phase": "cancelled",
                "hashes": [],
                "ended_hash": None,
                "deliveries": [],
            }
            self._save()

    def gallery_begin(
        self, invoke: Callable[[], Any], *, request_id: str, deadline: float
    ) -> Any:
        """Fence older preparation only after checking the current HA request."""
        if not isinstance(request_id, str) or not re.fullmatch(
            r"[A-Za-z0-9_-]{1,80}", request_id
        ):
            reject("gallery_request_invalid")
        preparation = self.fireplace_identity() if self.fireplace_identity else None
        with self.lock:
            remaining(deadline)
            if not self.ready():
                reject("backend_not_ready")
            if self.power.gallery_request(deadline) != request_id:
                reject("gallery_superseded")
            # A durable inert marker keeps coordination enabled even without YouTube.
            self._ensure_media_journal()
            result = invoke()
            cancel_fireplace = self._fence_video_preparation()
        if cancel_fireplace:
            self.cancel_fireplace(preparation)
        return result

    def _fence_video_preparation(self) -> bool:
        """Retain dispatched playback controls while superseding unfinished work."""
        pending = self.record.pop("native_pending", None)
        fireplace = self.record["owner"] == "fireplace" and not any(
            row["owner"] == "fireplace"
            and row["request"]["intent_id"] == self.record["request"]["request_id"]
            for row in self._deliveries()
        )
        preparing = self.record["phase"] in {"reserved", "claimed", "ready"}
        if preparing or fireplace:
            self.record.update(owner="none", phase="cancelled", ended_hash=None)
        if pending is not None or preparing or fireplace:
            self._save()
        return fireplace

    def may_replace_owned_gallery(self, request_id: str, deadline: float) -> bool:
        """Let only an explicit prepared fireplace root reach its guarded Open."""
        with self.lock:
            remaining(deadline)
            if (
                not self.ready()
                or not self.record
                or self.record["owner"] != "fireplace"
                or self.record["request"]["request_id"] != request_id
            ):
                return False
            power = self._power(deadline)
            if not power.ready:
                return False
            actual = self._owned_gallery_baseline(deadline)
            return actual is not None and actual == self.record["baseline"]

    def gallery_actor(
        self,
        validate: Callable[[], None],
        invoke: Callable[[], Any],
        *,
        opening: bool,
        deadline: float,
        expected_power_revision: str | None = None,
    ) -> Any:
        """Hold shared authority and the final power guard through picture mutation."""
        with self.lock:
            remaining(deadline)
            if not self.ready():
                reject("backend_not_ready")
            validate()
            remaining(deadline)
            if opening:
                self._require_video_settlement(deadline)
                self._ensure_media_journal()
                expected = revision(expected_power_revision)
                power = self.power.snapshot(deadline)
                if power.revision != expected:
                    reject("power_intent_changed")
                if not power.ready:
                    reject("power_not_ready")
                self.cancel_media_intent()
            remaining(deadline)
            return invoke()

    def _fence_pending_gallery(self) -> None:
        if self._gallery_callbacks is not None:
            self._gallery_callbacks[1]()

    def _owned_gallery_baseline(self, deadline: float) -> str | None:
        """Read one exact verified picture generation; a slide change keeps identity."""
        if self._gallery_callbacks is None:
            return None
        players = self.raw_rpc("Player.GetActivePlayers", {}, deadline)
        if players == []:
            return None
        if not isinstance(players, list) or len(players) != 1:
            reject("native_owner_changed")
        player = players[0]
        if not isinstance(player, dict) or type(player.get("playerid")) is not int:
            reject("native_owner_changed")
        if player["playerid"] == 1:
            return None
        if (
            player["playerid"] != PICTURE_PLAYER_ID
            or player.get("type") != "picture"
            or player.get("playertype") not in {None, "internal"}
        ):
            reject("native_owner_changed")
        result = self.raw_rpc(
            "Player.GetItem",
            {"playerid": PICTURE_PLAYER_ID, "properties": ["file"]},
            deadline,
        )
        item = result.get("item") if isinstance(result, dict) else None
        file = item.get("file") if isinstance(item, dict) else None
        if not isinstance(file, str) or self._gallery_callbacks[0](file) is not True:
            reject("native_owner_changed")
        return digest("owned-gallery-directory:" + file.rsplit("/", 1)[0])

    def _initial_baseline(self, deadline: float, *, running: bool = True) -> str | None:
        """Recognize a verified gallery only at explicit video admission boundaries."""
        try:
            return self._native_hash(deadline, running=running)
        except CastRejected as error:
            if str(error) != "native_owner_changed":
                raise
            gallery = self._owned_gallery_baseline(deadline)
            if gallery is None:
                raise
            return gallery

    def _native_video_identity(
        self, deadline: float, actual: str | None, *, kind: str | None = None
    ) -> str | None:
        """Read original mediapath for native plugin and library deliveries."""
        if actual is None:
            return None
        item = self.raw_rpc(
            "Player.GetItem", {"playerid": 1, "properties": ["mediapath"]}, deadline
        )
        media = item.get("item") if isinstance(item, dict) else None
        path = media.get("mediapath") if isinstance(media, dict) else None
        if not isinstance(path, str) or not path:
            reject("native_video_identity_unavailable")
        if (
            kind == "episode"
            and media.get("type") == "episode"
            and type(media.get("id")) is int
        ):
            return digest(f"episode:{media['id']}:{path}")
        return digest(path)

    @staticmethod
    def _observe_native_delivery(row: dict[str, Any], actual: str | None) -> bool:
        request = row["request"]
        if row["phase"] == "stopping":
            if actual is None and row.get("stop_acknowledged") is True:
                request["departed"] = True
                row.update(matched=True, phase="stopped")
                return True
            return False
        changed = False
        if (
            request["prior_hash"] is not None
            and actual != request["prior_hash"]
            and not request["departed"]
        ):
            request["departed"] = True
            changed = True
        hashes = native_delivery_hashes(row)
        identified = actual in hashes and (
            actual != request["prior_hash"] or request["departed"]
        )
        if identified and not row["matched"]:
            row.update(matched=True, phase="observed")
            changed = True
        elif row["matched"] and actual not in hashes:
            row["phase"] = "stopped"
            changed = True
        return changed

    def _observe_native_deliveries(self, identities: dict[str, str | None]) -> None:
        changed = False
        for row in self._deliveries():
            if row["owner"] != "native" or row["phase"] in {"stopped", "ended"}:
                continue
            observed = self._observe_native_delivery(
                row, identities[row["request"]["kind"]]
            )
            changed = observed or changed
        if changed:
            self._save()

    def _refresh_native_deliveries(self, deadline: float, actual: str | None) -> None:
        """Persist exact native-origin observations from a current player read."""
        kinds = {
            row["request"]["kind"]
            for row in self._deliveries()
            if row["owner"] == "native"
        }
        if kinds:
            self._observe_native_deliveries(
                {
                    kind: self._native_video_identity(deadline, actual, kind=kind)
                    for kind in kinds
                }
            )

    def _require_video_settlement(self, deadline: float) -> None:
        """Keep an unobserved video Open pending even while the player is empty."""
        if not any(
            row["phase"] not in {"stopped", "ended"} for row in self._deliveries()
        ):
            return
        try:
            actual = self._native_hash(deadline)
        except CastRejected as error:
            if (
                str(error) != "native_owner_changed"
                or self._owned_gallery_baseline(deadline) is None
            ):
                raise
            actual = None
        self.observe_native_file(actual)
        self._refresh_native_deliveries(deadline, actual)
        if any(
            (not row["matched"] or row["phase"] == "stopping")
            and row["phase"] not in {"stopped", "ended"}
            for row in self._deliveries()
        ):
            reject("video_open_pending")

    def _before_video_open(
        self, deadline: float, *, admission: dict[str, Any] | None = None
    ) -> None:
        """Yield the admitted picture only after preparation and final actor guards."""
        row = self.record if admission is None else admission
        self._require_video_settlement(deadline)
        if self._gallery_callbacks is None:
            return
        gallery = self._owned_gallery_baseline(deadline)
        if gallery is not None and gallery != row["baseline"]:
            reject("native_owner_changed")
        pending = [
            delivery
            for delivery in self._deliveries()
            if delivery["phase"] not in {"stopped", "ended"}
            and delivery["lease"] != row["lease"]
        ]
        if len(pending) >= MAX_DELIVERIES:
            reject("unsettled_delivery_limit")
        # An unobserved picture Open can still be queued after an empty read.
        self._gallery_callbacks[2](deadline)
        if gallery is None:
            return
        if self._native_hash(deadline) is not None:
            reject("native_owner_changed")
        row["baseline"] = None
        self._save()

    @staticmethod
    def _validate(value: dict[str, Any]) -> None:
        fields = {
            "version",
            "owner",
            "lease",
            "request",
            "revision",
            "baseline",
            "phase",
            "hashes",
            "ended_hash",
            "deliveries",
        }
        if (
            set(value) not in (fields, fields | {"native_pending"})
            or type(value["version"]) is not int
            or value["version"] != STATE_VERSION
        ):
            reject("media_state_invalid")
        canonical_uuid(value["lease"])
        revision(value["revision"])
        if "native_pending" in value:
            validate_native_pending(value["native_pending"])
        if value["owner"] not in {"cast", "fireplace", "airplay", "native", "none"}:
            reject("media_state_invalid")
        if value["phase"] not in {
            "reserved",
            "claimed",
            "ready",
            "opening",
            "ended",
            "fireplace",
            "cancelled",
        }:
            reject("media_state_invalid")
        for key in ("baseline", "ended_hash"):
            if value[key] is not None and not DIGEST.fullmatch(value[key]):
                reject("media_state_invalid")
        hashes = value["hashes"]
        if (
            not isinstance(hashes, list)
            or len(hashes) > MAX_IDENTITIES
            or any(not DIGEST.fullmatch(item) for item in hashes)
        ):
            reject("media_state_invalid")
        MediaIntentCoordinator._validate_deliveries(value["deliveries"])
        MediaIntentCoordinator._validate_admission_request(
            value["owner"], value["request"]
        )

    @staticmethod
    def _validate_admission_request(owner: str, request: dict[str, Any]) -> None:
        """Validate the request belonging to this one durable admission owner."""
        if owner == "cast":
            validate_request(CastRequest(**request))
        elif owner == "airplay":
            airplay_request(**request)
        elif owner == "native":
            if set(request) != {"kind"}:
                reject("media_state_invalid")
            native_request(request["kind"])
        elif owner == "fireplace" and (
            set(request) != {"request_id"}
            or not REQUEST_ID.fullmatch(request["request_id"])
        ):
            reject("media_state_invalid")

    def _upgrade(self) -> None:
        """Preserve dispatched ownership while adding explicit fireplace lineage."""
        old = self.record
        if type(old.get("version")) is not int:
            return
        if old["version"] == 1 and "deliveries" not in old:
            deliveries = []
            if old.get("owner") == "cast" and old.get("phase") == "opening":
                deliveries.append(
                    {
                        key: old[key]
                        for key in ("owner", "request", "lease", "revision", "hashes")
                    }
                    | {"phase": "opening", "matched": False}
                )
            old.update(version=DELIVERY_STATE_VERSION, deliveries=deliveries)
        if old["version"] == DELIVERY_STATE_VERSION:
            self._upgrade_fireplace_deliveries(old.get("deliveries", []))
            old["version"] = STATE_VERSION

    @staticmethod
    def _upgrade_fireplace_deliveries(rows: list[dict[str, Any]]) -> None:
        """Old fireplace deliveries represent their own explicit intent."""
        for row in rows:
            if not isinstance(row, dict) or row.get("owner") != "fireplace":
                continue
            request = row.get("request")
            if isinstance(request, dict):
                request.setdefault("intent_id", request.get("request_id"))

    @staticmethod
    def _validate_deliveries(rows: Any) -> None:
        if not isinstance(rows, list) or len(rows) > MAX_DELIVERIES:
            reject("media_state_invalid")
        seen = set()
        for row in rows:
            MediaIntentCoordinator._validate_delivery(row)
            if row["lease"] in seen:
                reject("media_state_invalid")
            seen.add(row["lease"])

    @staticmethod
    def _validate_native_delivery_request(request: dict[str, Any]) -> None:
        """Validate native origin evidence independently of delivery ownership."""
        if (
            set(request)
            not in (
                {"kind", "prior_hash", "departed"},
                {"kind", "prior_hash", "departed", "video_ids"},
            )
            or type(request["departed"]) is not bool
        ):
            reject("media_state_invalid")
        native_request(request["kind"])
        validate_guinea_members(request)
        prior = request["prior_hash"]
        if prior is not None and (
            not isinstance(prior, str) or not DIGEST.fullmatch(prior)
        ):
            reject("media_state_invalid")

    @staticmethod
    def _validate_delivery_request(row: dict[str, Any]) -> None:
        """Require generation and explicit intent identity for fireplace deliveries."""
        if row["owner"] == "cast":
            validate_request(CastRequest(**row["request"]))
        elif row["owner"] == "airplay":
            airplay_request(**row["request"])
        elif row["owner"] == "native":
            MediaIntentCoordinator._validate_native_delivery_request(row["request"])
        elif row["owner"] == "fireplace":
            request = row["request"]
            if set(request) != {"request_id", "intent_id"} or any(
                not isinstance(value, str) or not REQUEST_ID.fullmatch(value)
                for value in request.values()
            ):
                reject("media_state_invalid")
        else:
            reject("media_state_invalid")

    @staticmethod
    def _validate_delivery(row: Any) -> None:
        """Check one delivery before considering journal uniqueness."""
        fields = {"owner", "request", "lease", "revision", "hashes", "phase", "matched"}
        if not isinstance(row, dict) or set(row) not in (
            fields,
            fields | {"stop_acknowledged"},
        ):
            reject("media_state_invalid")
        if "stop_acknowledged" in row and type(row["stop_acknowledged"]) is not bool:
            reject("media_state_invalid")
        canonical_uuid(row["lease"])
        revision(row["revision"])
        MediaIntentCoordinator._validate_delivery_request(row)
        if (
            row["phase"] not in {"opening", "observed", "stopping", "stopped", "ended"}
            or type(row["matched"]) is not bool
            or not isinstance(row["hashes"], list)
            or not 0 < len(row["hashes"]) <= MAX_IDENTITIES
            or any(
                not isinstance(item, str) or not DIGEST.fullmatch(item)
                for item in row["hashes"]
            )
        ):
            reject("media_state_invalid")

    def _deliveries(self) -> list[dict[str, Any]]:
        return self.record["deliveries"] if self.record else []

    def _remember_delivery(  # noqa: PLR0913 - exact delivery identity and operation phase
        self,
        owner: str,
        request: dict[str, Any],
        lease: str,
        power_revision: str,
        hashes: list[str],
        *,
        phase: str = "opening",
    ) -> None:
        rows = [
            row
            for row in self._deliveries()
            if row["lease"] != lease and row["phase"] not in {"stopped", "ended"}
        ]
        if len(rows) >= MAX_DELIVERIES:
            reject("unsettled_delivery_limit")
        rows.append(
            {
                "owner": owner,
                "request": request,
                "lease": lease,
                "revision": power_revision,
                "hashes": list(dict.fromkeys(hashes)),
                "phase": phase,
                "matched": False,
            }
        )
        self.record["deliveries"] = rows
        self._save()

    def _dispatch_video_open(
        self, params: dict[str, Any], deadline: float, lease: str
    ) -> Any:
        """Retire only this fresh Open after a proven pre-dispatch RPC rejection."""
        try:
            return self.raw_rpc("Player.Open", params, deadline)
        except MediaNotDispatched:
            rows = [
                row
                for row in self._deliveries()
                if not (
                    row["lease"] == lease
                    and row["phase"] == "opening"
                    and not row["matched"]
                )
            ]
            if len(rows) != len(self._deliveries()):
                self.record["deliveries"] = rows
                self._save()
            raise

    @staticmethod
    def _unacknowledged_stop(row: dict[str, Any]) -> bool:
        """Keep missing legacy acknowledgements uncertain."""
        return row["phase"] == "stopping" and row.get("stop_acknowledged") is not True

    def _dispatch_video_stop(self, row: dict[str, Any], deadline: float) -> Any:
        """Persist one Stop before transport and never resend its uncertain delivery."""
        if row["phase"] == "stopping":
            reject("video_stop_pending")
        if any(
            other["lease"] != row["lease"]
            and other["phase"] == "opening"
            and not other["matched"]
            for other in self._deliveries()
        ):
            message = "video_open_pending"
            raise MediaNotDispatched(message)
        previous = deepcopy(row)
        row.update(phase="stopping", stop_acknowledged=False)
        self._save()
        try:
            result = self.raw_rpc("Player.Stop", {"playerid": 1}, deadline)
        except MediaNotDispatched:
            row.clear()
            row.update(previous)
            self._save()
            raise
        if result != "OK":
            reject("video_stop_pending")
        row["stop_acknowledged"] = True
        self._save()
        return result

    def _settled_delivery_state(
        self, row: dict[str, Any], actual: str | None
    ) -> str | None:
        """Retire departure only if no unknown Stop can still reach the player."""
        if self._unacknowledged_stop(row):
            return "pending"
        if actual in row["hashes"]:
            return None
        if not row["matched"]:
            return "pending"
        self.confirmed_stop_baseline(row, actual)
        self._retire_delivery(row)
        return "stopped" if actual is None else "superseded"

    def _settle_video_delivery(
        self, row: dict[str, Any] | None, deadline: float
    ) -> str:
        """Share exact cleanup and acknowledgement semantics across phone owners."""
        if row is None:
            return "stopped"
        if row["phase"] in {"stopped", "ended"}:
            self._retire_delivery(row)
            return "stopped"
        state = self._settled_delivery_state(row, self._native_hash(deadline))
        if state is not None:
            return state
        if row["phase"] == "stopping":
            return "pending"
        row["matched"] = True
        if self._native_hash(deadline) not in row["hashes"]:
            reject("native_owner_changed")
        self._dispatch_video_stop(row, deadline)
        return (
            self._settled_delivery_state(row, self._native_hash(deadline)) or "pending"
        )

    def _delivery(self, request: CastRequest, lease: str) -> dict[str, Any] | None:
        return next(
            (
                row
                for row in self._deliveries()
                if row["owner"] == "cast"
                and row["lease"] == lease
                and row["request"] == asdict(request)
            ),
            None,
        )

    def _delivery_power(self, row: dict[str, Any], deadline: float) -> Any:
        power = self.power.snapshot(deadline)
        if power.revision != row["revision"]:
            reject("power_intent_changed")
        if not power.ready:
            reject("power_not_ready")
        return power

    @staticmethod
    def _observe_delivery_file(row: dict[str, Any], actual: str | None) -> bool:
        """Apply one witnessed origin; an unseen Open never settles on absence."""
        # Native deliveries use mediapath and a same-file departure guard.
        if (
            row["owner"] == "native"
            or row["phase"] in {"stopped", "ended"}
            or MediaIntentCoordinator._unacknowledged_stop(row)
        ):
            return False
        changed = False
        if actual in row["hashes"]:
            if not row["matched"]:
                row["matched"] = True
                changed = True
            if row["phase"] == "opening":
                row["phase"] = "observed"
                changed = True
        elif row["matched"]:
            # A previously playing file is now absent or replaced. An
            # unobserved Open remains uncertain, even across power changes.
            row["phase"] = "stopped"
            changed = True
        return changed

    def observe_native_file(self, actual: str | None) -> None:
        """Settle only previously witnessed exact native deliveries."""
        with self.lock:
            if not self.valid or self.record is None:
                return
            changed = False
            for row in self._deliveries():
                self.confirmed_stop_baseline(row, actual)
                if self._observe_delivery_file(row, actual):
                    changed = True
            if changed:
                self._save()

    def confirmed_stop_baseline(self, row: dict[str, Any], actual: str | None) -> None:
        """Accept the exact owned Stop's transition to idle for a waiting intent."""
        if (
            actual is None
            and row["matched"]
            and row["phase"] == "stopping"
            and row.get("stop_acknowledged") is True
            and self._reconcile_idle_baseline(row)
        ):
            self._save()

    def _retire_delivery(self, row: dict[str, Any]) -> None:
        if self._unacknowledged_stop(row):
            reject("video_stop_pending")
        self.record["deliveries"] = [
            item for item in self._deliveries() if item["lease"] != row["lease"]
        ]
        self._save()

    def settle(self, request: CastRequest, lease: str, deadline: float) -> str:
        """Stop only an exact dispatched delivery, independently of new admission."""
        validate_request(request)
        canonical_uuid(lease)
        remaining(deadline)
        with self.lock:
            if not self.ready():
                reject("backend_not_ready")
            return self._settle_video_delivery(self._delivery(request, lease), deadline)

    def ready(self) -> bool:
        """No idle power/native polling, and no enabled binding without cancellation."""
        return (
            self.valid
            and callable(self.cancel_fireplace)
            and callable(self.fireplace_identity)
            and self.power.ready() is True
        )

    def _save(self) -> None:
        self._validate(self.record)
        write_private_json(self.path, self.record)

    def _matches(self, request: CastRequest, lease: str) -> bool:
        return bool(
            self.record
            and self.record["owner"] == "cast"
            and self.record["phase"] != "cancelled"
            and self.record["lease"] == lease
            and self.record["request"] == asdict(request)
        )

    def _require(self, request: CastRequest, lease: str, deadline: float) -> None:
        remaining(deadline)
        if not self.ready() or not self._matches(request, lease):
            reject("intent_changed")

    def _power(
        self, deadline: float, *, admission: dict[str, Any] | None = None
    ) -> Any:
        row = self.record if admission is None else admission
        value = self.power.snapshot(deadline)
        if row and value.revision != row["revision"]:
            reject("power_intent_changed")
        if value.target is False:
            reject("power_not_ready")
        if value.error is not None:
            reject("power_observation_unavailable")
        return value

    def _native_hash(self, deadline: float, *, running: bool = True) -> str | None:
        if not running:
            return None
        players = self.raw_rpc("Player.GetActivePlayers", {}, deadline)
        if players == []:
            return None
        if not isinstance(players, list) or len(players) != 1:
            reject("native_owner_changed")
        player = players[0]
        if (
            not isinstance(player, dict)
            or type(player.get("playerid")) is not int
            or player["playerid"] != 1
            or player.get("type") != "video"
            or player.get("playertype") != "internal"
        ):
            reject("native_owner_changed")
        result = self.raw_rpc(
            "Player.GetItem", {"playerid": 1, "properties": ["file"]}, deadline
        )
        item = result.get("item") if isinstance(result, dict) else None
        file = item.get("file") if isinstance(item, dict) else None
        if not isinstance(file, str) or not file:
            reject("native_owner_changed")
        return digest(file.split("|", 1)[0])

    def _baseline(
        self, power: Any, deadline: float, *, admission: dict[str, Any] | None = None
    ) -> None:
        row = self.record if admission is None else admission
        actual = self._initial_baseline(deadline, running=power.kodi_on)
        if power.kodi_on:
            self.observe_native_file(actual)
        if actual != row["baseline"]:
            reject("native_owner_changed")

    def _explicit_snapshot(self, deadline: float) -> Any:
        try:
            return self.power.snapshot(deadline)
        except CastRejected as error:
            if str(error) != "power_revision_invalid":
                raise
        return self.power.refresh(deadline)

    def _queue_continuity(
        self, request: CastRequest, power: Any, baseline: str | None
    ) -> None:
        if request.parent_request_id is None:
            return
        row = self.record
        if (
            not row
            or row["owner"] != "cast"
            or row["phase"] != "ended"
            or "native_pending" in row
            or row["request"]["request_id"] != request.parent_request_id
            or row["request"]["session_id"] != request.session_id
            or row["revision"] != power.revision
            or not power.ready
            or baseline is not None
        ):
            reject("queue_parent_superseded")

    def claim(self, request: CastRequest, deadline: float) -> str:
        """Admit fresh phone intent and cancel only older fireplace preparation."""
        validate_request(request)
        remaining(deadline)
        if not self.ready():
            reject("backend_not_ready")
        preparation = self.fireplace_identity()
        with self.lock:
            if not self.ready():
                reject("backend_not_ready")
            power = (
                self._explicit_snapshot(deadline)
                if request.parent_request_id is None
                else self.power.snapshot(deadline)
            )
            if power.target is False or power.error is not None:
                reject("power_not_ready")
            baseline = (
                self._initial_baseline(deadline, running=power.kodi_on)
                if request.parent_request_id is None
                else self._native_hash(deadline, running=power.kodi_on)
            )
            self._queue_continuity(request, power, baseline)
            if request.parent_request_id is None:
                self._fence_pending_gallery()
            deliveries = self._deliveries()
            self.record = {
                "version": STATE_VERSION,
                "owner": "cast",
                "lease": str(uuid4()),
                "request": asdict(request),
                "revision": power.revision,
                "baseline": baseline,
                "phase": "claimed",
                "hashes": [],
                "ended_hash": None,
                "deliveries": deliveries,
            }
            self._save()
            lease = self.record["lease"]
        # Never invert the controller lock with the shared actor lock. The public
        # expected identity prevents this older callback from cancelling a new start.
        try:
            self.cancel_fireplace(preparation)
        except Exception:
            self.cancel(request, lease)
            raise
        return lease

    def current(self, request: CastRequest, lease: str, deadline: float) -> bool:
        """Compare current shared authority; source identity is checked at mutation."""
        with self.lock:
            if not self.ready() or not self._matches(request, lease):
                return False
            try:
                self._require(request, lease, deadline)
                power = self._power(deadline)
                if self.record["phase"] == "opening" and power.ready:
                    self._observe_current_delivery(request, lease, deadline)
                return self.record["phase"] == "claimed" or power.ready
            except CastRejected as error:
                if str(error) in {
                    "intent_changed",
                    "power_intent_changed",
                    "power_not_ready",
                    "native_owner_changed",
                }:
                    return False
                raise

    def _observe_current_delivery(
        self, request: CastRequest, lease: str, deadline: float
    ) -> None:
        """Record matched playback while discarding superseded delivery proofs."""
        delivery = self._delivery(request, lease)
        actual = self._native_hash(deadline)
        if delivery is not None and actual in delivery["hashes"]:
            self.observe_native_file(actual)

    def _may_wake(self, request: CastRequest, lease: str, deadline: float) -> bool:
        with self.lock:
            self._require(request, lease, deadline)
            power = self._power(deadline)
            self._baseline(power, deadline)
            return True

    def wake(self, request: CastRequest, lease: str, deadline: float) -> None:
        """Use guarded HA wake after preparation; never call start_kodi directly."""
        with self.lock:
            self._require(request, lease, deadline)
            power = self._power(deadline)
            self._baseline(power, deadline)
        if not power.ready:
            wake_deadline = min(deadline, time.monotonic() + POWER_READY_TIMEOUT)
            power = self.power.wake_if_current(
                power.revision,
                wake_deadline,
                may_dispatch=lambda: self._may_wake(request, lease, wake_deadline),
            )
        with self.lock:
            self._require(request, lease, deadline)
            self.record["revision"] = power.revision
            self.record["phase"] = "ready"
            self._save()

    def cancel(self, request: CastRequest, lease: str) -> None:
        """Fence this lease without any Stop, power or sound operation."""
        with self.lock:
            if self._matches(request, lease):
                self._cancel_retained_owner()

    def _native_expected(
        self, expected: str | None, power: Any, deadline: float
    ) -> None:
        actual = (
            self._initial_baseline(deadline, running=power.kodi_on)
            if expected is None
            else self._native_hash(deadline, running=power.kodi_on)
        )
        wanted = self.record["baseline"] if expected is None else expected
        if actual != wanted:
            reject("native_owner_changed")
        if expected is not None and expected not in self.record["hashes"]:
            reject("native_owner_changed")

    def mutate(  # noqa: PLR0913 - explicit guarded RPC boundary
        self,
        request: CastRequest,
        lease: str,
        expected: str | None,
        method: str,
        params: dict[str, Any],
        *,
        deadline: float,
    ) -> Any:
        """Recheck power and native identity immediately before the bounded actor."""
        with self.lock:
            self._require(request, lease, deadline)
            power = self._power(deadline)
            if not power.ready:
                reject("power_not_ready")
            self._native_expected(expected, power, deadline)
            if method == "Player.Open":
                if expected is not None or self.record["phase"] != "ready":
                    reject("open_already_dispatched")
                self.record["phase"] = "opening"
                self.record["hashes"] = [
                    digest(manifest_url(request.request_id)),
                    digest(adapter_url(request.request_id)),
                ]
                self._power(deadline)
                self._native_expected(None, power, deadline)
                self._before_video_open(deadline)
                actual = self._native_hash(deadline)
                if actual != self.record["baseline"]:
                    reject("native_owner_changed")
                self.observe_native_file(actual)
                self._remember_delivery(
                    "cast",
                    asdict(request),
                    lease,
                    self.record["revision"],
                    self.record["hashes"],
                )
                return self._dispatch_video_open(params, deadline, lease)
            if method == "Player.Stop":
                row = self._delivery(request, lease)
                if row is None:
                    reject("media_intent_changed")
                row["matched"] = True
                return self._dispatch_video_stop(row, deadline)
            return self.raw_rpc(method, params, deadline)

    def admit_fireplace(self, request_id: str, deadline: float) -> None:
        """Fence phone preparation before a new normal fireplace command."""
        if not isinstance(request_id, str) or not REQUEST_ID.fullmatch(request_id):
            reject("invalid_request_identity")
        remaining(deadline)
        previous = None
        with self.lock:
            if not self.ready():
                reject("backend_not_ready")
            power = self._explicit_snapshot(deadline)
            if not power.ready:
                reject("power_not_ready")
            baseline = self._owned_gallery_baseline(deadline)
            self._fence_pending_gallery()
            if self.record and self.record["owner"] == "cast":
                previous = CastRequest(**self.record["request"])
            deliveries = self._deliveries()
            self.record = {
                "version": STATE_VERSION,
                "owner": "fireplace",
                "lease": str(uuid4()),
                "request": {"request_id": request_id},
                "revision": power.revision,
                "baseline": baseline,
                "phase": "fireplace",
                "hashes": [],
                "ended_hash": None,
                "deliveries": deliveries,
            }
            self._save()
        # A callback can acquire HostBackend's lock; do not invert lock order.
        # Its exact old request cannot cancel a newly admitted phone request.
        if previous is not None and self.cancel_cast is not None:
            self.cancel_cast(previous)

    def admit_fireplace_stop(self, deadline: float) -> None:
        """Fence pending phone admission while retaining every dispatched identity."""
        remaining(deadline)
        previous = None
        with self.lock:
            if not self.valid:
                reject("backend_not_ready")
            changed = (
                self.record is not None
                and self.record.pop("native_pending", None) is not None
            )
            if self.record and self.record["owner"] in {"cast", "airplay", "native"}:
                if self.record["owner"] == "cast":
                    previous = CastRequest(**self.record["request"])
                self.record.update(owner="none", phase="cancelled", ended_hash=None)
                changed = True
            if changed:
                self._save()
        if previous is not None and self.cancel_cast is not None:
            self.cancel_cast(previous)

    def fireplace_rpc(
        self, method: str, params: dict[str, Any], deadline: float
    ) -> Any:
        """Classify guard rejection before dispatch separately from uncertain actors."""
        if method in READ_METHODS:
            return self.raw_rpc(method, params, deadline)
        identities = self.fireplace_delivery() if self.fireplace_delivery else []
        with self.lock:
            try:
                remaining(deadline)
                if method not in FIREPLACE_ACTORS:
                    reject("media_intent_changed")
                if method in {"Player.Open", "Player.PlayPause"} and (
                    not self.ready() or not self.record
                ):
                    reject("media_intent_changed")
                if method == "Player.Open":
                    lease = self._prepare_fireplace_open(identities, params, deadline)
                    row = None
                else:
                    row = self._prepare_fireplace_cleanup(identities, method, deadline)
                    if method == "Player.Stop":
                        row = self._persist_fireplace_cleanup(row)
            except CastRejected as error:
                raise MediaNotDispatched(str(error)) from error
            if method == "Player.Open":
                return self._dispatch_video_open(params, deadline, lease)
            result = (
                self._dispatch_video_stop(row, deadline)
                if method == "Player.Stop"
                else self.raw_rpc(method, params, deadline)
            )
            self._record_fireplace_cleanup(row, method, deadline)
            return result

    def _persist_fireplace_cleanup(self, row: dict[str, Any]) -> dict[str, Any]:
        """Journal legacy controller ownership before its first managed Stop."""
        if any(item is row for item in self._deliveries()):
            return row
        if not self.valid:
            reject("backend_not_ready")
        self._ensure_media_journal()
        lease = str(uuid4())
        self._remember_delivery(
            "fireplace",
            row["request"],
            lease,
            self.record["revision"],
            row["hashes"],
            phase="observed",
        )
        stored = self._deliveries()[-1]
        stored["matched"] = True
        return stored

    def _record_fireplace_cleanup(
        self, row: dict[str, Any] | None, method: str, deadline: float
    ) -> None:
        """Record a confirmed owned Stop separately from admission authorization."""
        if (
            method == "Player.Stop"
            and row.get("stop_acknowledged") is True
            and self._native_hash(deadline) is None
        ):
            if any(item is row for item in self._deliveries()):
                self.confirmed_stop_baseline(row, None)
                row["phase"] = "stopped"
                self._save()
            else:
                row["phase"] = "stopped"
                self._legacy_fireplace_stop = row
        elif method == "Player.SetRepeat":
            self._legacy_fireplace_stop = None

    def _prepare_fireplace_cleanup(
        self, identities: list[dict[str, Any]], method: str, deadline: float
    ) -> dict[str, Any]:
        """Check exact delivered ownership before crossing the native actor boundary."""
        actual = self._native_hash(deadline)
        self.observe_native_file(actual)
        self._refresh_native_deliveries(deadline, actual)
        self._settle_fireplace_ends(identities, actual)
        if any(item["phase"] == "stopping" for item in self._deliveries()):
            reject("video_stop_pending")
        row = next(
            (
                item
                for item in reversed(self._deliveries())
                if self._fireplace_cleanup_matches(item, identities, actual, method)
            ),
            None,
        )
        if row is None:
            return self._legacy_fireplace_cleanup(identities, actual, method)
        if method == "Player.PlayPause":
            self._delivery_power(row, deadline)
        if actual is not None:
            row["matched"] = True
            if method != "Player.Stop":
                row["phase"] = "observed"
            self._save()
        return row

    def _legacy_fireplace_cleanup(
        self, identities: list[dict[str, Any]], actual: str | None, method: str
    ) -> dict[str, Any]:
        """Use the controller's durable ownership, without creating admission."""
        if method not in {"Player.Stop", "Player.SetRepeat"}:
            reject("media_intent_changed")
        stopped = self._legacy_fireplace_stop
        if stopped is not None and self._fireplace_cleanup_matches(
            stopped, identities, actual, method
        ):
            return stopped
        for source in identities:
            row = self._legacy_cleanup_identity(source, actual, method)
            if row is not None:
                return row
        return reject("media_intent_changed")

    @staticmethod
    def _legacy_cleanup_identity(
        source: dict[str, Any], actual: str | None, method: str
    ) -> dict[str, Any] | None:
        """Require an exact active file or a correlated native EOF, never idle alone."""
        hashes = [
            value
            for value in (source.get("file_hash"), source.get("open_hash"))
            if isinstance(value, str) and DIGEST.fullmatch(value)
        ]
        identity = source.get("request_id")
        intent = source.get("intent_id")
        if any(
            not isinstance(value, str) or not REQUEST_ID.fullmatch(value)
            for value in (identity, intent)
        ):
            return None
        active = source.get("phase") == "active" and actual in hashes
        ended = (
            actual is None
            and method == "Player.SetRepeat"
            and source.get("phase") == "ended"
            and bool(hashes)
        )
        if not active and not ended:
            return None
        return {
            "owner": "fireplace",
            "request": {"request_id": identity, "intent_id": intent},
            "hashes": hashes,
            "matched": True,
            "phase": "ended" if ended else "observed",
        }

    @staticmethod
    def _fireplace_cleanup_matches(
        item: dict[str, Any],
        identities: list[dict[str, Any]],
        actual: str | None,
        method: str,
    ) -> bool:
        """Correlate cleanup with the exact generation and its admitted lineage."""
        if item["owner"] != "fireplace":
            return False
        if actual not in item["hashes"] and not (
            actual is None
            and item["phase"] in {"stopped", "ended"}
            and method == "Player.SetRepeat"
        ):
            return False
        return any(
            source.get("request_id") == item["request"]["request_id"]
            and source.get("intent_id") == item["request"]["intent_id"]
            and source.get("file_hash") in item["hashes"]
            and (item["phase"] != "ended" or source.get("phase") == "ended")
            for source in identities
        )

    def _settle_fireplace_ends(
        self, identities: list[dict[str, Any]], actual: str | None
    ) -> None:
        """Persist a trusted correlated EOF before idle repeat cleanup or advance."""
        if actual is not None:
            return
        changed = False
        for row in self._deliveries():
            if (
                row["owner"] != "fireplace"
                or row["phase"] == "ended"
                or self._unacknowledged_stop(row)
            ):
                continue
            matched = any(
                source.get("phase") == "ended"
                and source.get("request_id") == row["request"]["request_id"]
                and source.get("intent_id") == row["request"]["intent_id"]
                and source.get("file_hash") in row["hashes"]
                for source in identities
            )
            if matched:
                self._reconcile_idle_baseline(row)
                row.update(phase="ended", matched=True)
                changed = True
        if changed:
            self._save()

    @staticmethod
    def _fireplace_open_source(
        identities: list[dict[str, Any]], intent_id: str, params: dict[str, Any]
    ) -> tuple[dict[str, Any], list[str]]:
        """Match the new generation to its explicit admitted intent and native URL."""
        source = next(
            (
                row
                for row in identities
                if row.get("phase") == "opening" and row.get("intent_id") == intent_id
            ),
            None,
        )
        file = params.get("item", {}).get("file")
        hashes = (
            []
            if source is None
            else list(
                dict.fromkeys(
                    value
                    for value in (source.get("file_hash"), source.get("open_hash"))
                    if value is not None
                )
            )
        )
        if not isinstance(file, str) or digest(file.split("|", 1)[0]) not in hashes:
            reject("native_owner_changed")
        return source, hashes

    def _require_fireplace_continuation(
        self, source: dict[str, Any], intent_id: str, actual: str | None
    ) -> None:
        """Automatic children cannot replace an unowned native human selection."""
        if source["request_id"] != intent_id and "native_pending" in self.record:
            reject("media_intent_changed")
        if source["request_id"] == intent_id or actual is None:
            return
        if not any(
            row["owner"] == "fireplace"
            and row["request"]["intent_id"] == intent_id
            and actual in row["hashes"]
            for row in self._deliveries()
        ):
            reject("native_owner_changed")

    def _prepare_fireplace_open(
        self, identities: list[dict[str, Any]], params: dict[str, Any], deadline: float
    ) -> str:
        if self.record["owner"] != "fireplace":
            reject("media_intent_changed")
        power = self._power(deadline)
        if not power.ready:
            reject("power_not_ready")
        intent_id = self.record["request"]["request_id"]
        source, hashes = self._fireplace_open_source(identities, intent_id, params)
        if source["request_id"] == intent_id:
            self._before_video_open(deadline)
        else:
            self._require_video_settlement(deadline)
        actual = self._native_hash(deadline)
        self.observe_native_file(actual)
        self._settle_fireplace_ends(identities, actual)
        self._require_fireplace_continuation(source, intent_id, actual)
        lease = str(uuid4())
        self._remember_delivery(
            "fireplace",
            {"request_id": source["request_id"], "intent_id": intent_id},
            lease,
            power.revision,
            hashes,
        )
        return lease

    def cancel_media_intent(self) -> tuple[str, tuple[str, ...]] | None:
        """Fence admission and return the exact journal identity for native shutdown."""
        with self.lock:
            fence = None
            if self.valid and self.record is not None:
                self.record.pop("native_pending", None)
                self.record.update(owner="none", phase="cancelled", ended_hash=None)
                self._save()
                fence = (
                    self.record["lease"],
                    tuple(row["lease"] for row in self._deliveries()),
                )
            self._airplay_admissions = {}
            self._airplay_controls = {}
            return fence

    def confirm_power_stopped(self, fence: tuple[str, tuple[str, ...]] | None) -> bool:
        """Retire uncertainty only after the same fenced native process was stopped."""
        with self.lock:
            if not self.valid or self.record is None or fence is None:
                return False
            current = {row["lease"] for row in self._deliveries()}
            if (
                fence[0] != self.record["lease"]
                or not current.issubset(fence[1])
                or self.record["owner"] != "none"
                or self.record["phase"] != "cancelled"
            ):
                return False
            # Exact owned settlement may already have removed some fenced rows
            # while the same native process was shutting down. A newer admission
            # changes the record lease and can never be retired by this proof.
            self.record.update(deliveries=[], hashes=[], baseline=None)
            self._save()
            return True

    def delivery_status(self) -> dict[str, Any]:
        """Expose bounded uncertainty without IDs, URLs, native reads or power calls."""
        with self.lock:
            pending = sum(
                row["phase"] not in {"stopped", "ended"} for row in self._deliveries()
            )
            blocked = pending >= MAX_DELIVERIES
            return {
                "pending": pending,
                "limit": MAX_DELIVERIES,
                "blocked": blocked,
                "recovery": "confirmed_kodi_shutdown" if blocked else None,
            }

    def native_event(self, event: dict[str, Any], deadline: float) -> None:
        """Accept a correlated Kodi natural-end callback, never absence alone."""
        fields = {"event", "request_id", "session_id", "file_sha256"}
        if set(event) != fields or event["event"] != "ended":
            reject("native_event_invalid")
        canonical_uuid(event["request_id"])
        canonical_uuid(event["session_id"])
        with self.lock:
            row = self.record
            if (
                not row
                or row["owner"] != "cast"
                or row["phase"] not in {"opening", "ended"}
            ):
                reject("native_event_stale")
            if (
                event["request_id"] != row["request"]["request_id"]
                or event["session_id"] != row["request"]["session_id"]
                or event["file_sha256"] not in row["hashes"]
            ):
                reject("native_event_stale")
            self._power(deadline)
            if self._native_hash(deadline) is not None:
                reject("native_owner_changed")
            row["phase"] = "ended"
            row["ended_hash"] = event["file_sha256"]
            delivery = self._delivery(CastRequest(**row["request"]), row["lease"])
            if delivery is not None and not self._unacknowledged_stop(delivery):
                self._reconcile_idle_baseline(delivery)
                delivery.update(phase="ended", matched=True)
            self._save()

    def ended(self, request: CastRequest, expected: str) -> bool:
        """Read only the current correlated end receipt; no polling while idle."""
        with self.lock:
            row = self.record
            return bool(
                row
                and row["owner"] == "cast"
                and row["phase"] == "ended"
                and row["request"] == asdict(request)
                and expected in row["hashes"]
                and row["ended_hash"] in row["hashes"]
            )
