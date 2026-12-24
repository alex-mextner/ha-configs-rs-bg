# Copyright (C) 2026 alex-mextner
"""Bound the legacy video launchers to the shared media admission authority."""

from __future__ import annotations

import logging
import math
import re
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import uuid4

from ha_youtube_cast import DIGEST, reject
from ha_youtube_cast_backend import canonical_uuid, digest
from ha_youtube_cast_power import remaining, revision

if TYPE_CHECKING:
    from collections.abc import Callable

KINDS = frozenset({"local", "guinea", "episode"})
GUINEA_FILE = re.compile(
    r"plugin://plugin\.video\.youtube/play/\?video_id=[A-Za-z0-9_-]{11}"
)
GUINEA_PREFIX = "plugin://plugin.video.youtube/play/?video_id="
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
MAX_PLAYLIST_ITEMS = 1000
STOP_CONFIRM_TIMEOUT = 2.0
ACTION_TIMEOUT = 25.0
OPEN_OBSERVE_INTERVAL = 0.1
OPEN_OBSERVE_READ_TIMEOUT = 2.0
LOG = logging.getLogger(__name__)


def native_request(kind: str) -> dict[str, str]:
    """Permit only the existing server-owned video launch flows."""
    if not isinstance(kind, str) or kind not in KINDS:
        reject("native_video_kind_invalid")
    return {"kind": kind}


def validate_native_pending(value: Any) -> None:
    """Validate a provisional native request without replacing active ownership."""
    if not isinstance(value, dict) or set(value) != {
        "lease",
        "request",
        "revision",
        "baseline",
        "phase",
        "retained_owner",
    }:
        reject("media_state_invalid")
    canonical_uuid(value["lease"])
    revision(value["revision"])
    if set(value["request"]) != {"kind"}:
        reject("media_state_invalid")
    native_request(value["request"]["kind"])
    if value["phase"] not in {"reserved", "claimed", "ready"}:
        reject("media_state_invalid")
    if value["retained_owner"] not in {
        "cast",
        "fireplace",
        "airplay",
        "native",
        "none",
    }:
        reject("media_state_invalid")
    baseline = value["baseline"]
    if baseline is not None and (
        not isinstance(baseline, str) or not DIGEST.fullmatch(baseline)
    ):
        reject("media_state_invalid")


def validate_guinea_members(request: dict[str, Any]) -> None:
    """Permit bounded playlist membership only after a witnessed departure."""
    if "video_ids" not in request:
        return
    values = request["video_ids"]
    if (
        request["kind"] != "guinea"
        or request["departed"] is not True
        or not isinstance(values, list)
        or not 0 < len(values) <= MAX_PLAYLIST_ITEMS
        or any(
            not isinstance(item, str) or not VIDEO_ID.fullmatch(item) for item in values
        )
    ):
        reject("media_state_invalid")


def native_delivery_hashes(row: dict[str, Any]) -> set[str]:
    """Keep original plugin membership separate from resolved stream URLs."""
    return set(row["hashes"]) | {
        digest(GUINEA_PREFIX + item) for item in row["request"].get("video_ids", [])
    }


class NativeVideoIntent:
    """Use a distinct durable lease; a late prepared request cannot re-admit itself."""

    def reserve_native_video(self, kind: str) -> str:
        """Fence unfinished work while keeping the current playback controllable."""
        request = native_request(kind)
        preparation = self.fireplace_identity() if self.fireplace_identity else None
        with self.lock:
            if not self.ready():
                reject("backend_not_ready")
            self._fence_pending_gallery()
            self._ensure_media_journal()
            cancel_fireplace = self._fence_video_preparation()
            pending = {
                "lease": str(uuid4()),
                "request": request,
                "revision": "unobserved",
                "baseline": None,
                "phase": "reserved",
                "retained_owner": self.record["owner"],
            }
            self.record["native_pending"] = pending
            self._save()
        if cancel_fireplace:
            self.cancel_fireplace(preparation)
        return pending["lease"]

    def _cancel_retained_owner(self) -> None:
        """Retire the matched predecessor without cancelling its waiting successor."""
        pending = self.record.get("native_pending")
        if pending is not None and pending["retained_owner"] == self.record["owner"]:
            pending["retained_owner"] = "none"
        self.record.update(owner="none", phase="cancelled", ended_hash=None)
        self._save()

    def _reconcile_idle_baseline(self, delivery: dict[str, Any]) -> bool:
        """Accept a caller's proved owned departure for each matching admission."""
        if self.record is None:
            return False
        admissions = [self.record]
        if "native_pending" in self.record:
            admissions.append(self.record["native_pending"])
        changed = False
        for admission in admissions:
            if (
                admission["phase"] in {"claimed", "ready"}
                and admission["revision"] == delivery["revision"]
                and admission["baseline"] in delivery["hashes"]
            ):
                admission["baseline"] = None
                changed = True
        return changed

    def _require_native_video(
        self, lease: str, kind: str, deadline: float
    ) -> dict[str, Any]:
        remaining(deadline)
        canonical_uuid(lease)
        request = native_request(kind)
        if not self.ready() or not self.record:
            reject("media_intent_changed")
        row = self.record.get("native_pending")
        if row is None and self.record["owner"] == "native":
            # Keep a previously admitted receipt valid across a source upgrade.
            row = self.record
        if (
            row is None
            or row["lease"] != lease
            or row["request"] != request
            or row["phase"] not in {"reserved", "claimed", "ready"}
            or row.get("retained_owner", self.record["owner"]) != self.record["owner"]
        ):
            reject("media_intent_changed")
        return row

    def check_native_video(self, lease: str, kind: str, deadline: float) -> None:
        """Check the original receipt before another expensive preparation step."""
        with self.lock:
            self._require_native_video(lease, kind, deadline)

    def claim_native_video(self, lease: str, kind: str, deadline: float) -> None:
        """Capture the native baseline while the original admission remains valid."""
        with self.lock:
            row = self._require_native_video(lease, kind, deadline)
            if row["phase"] != "reserved":
                reject("native_video_already_claimed")
            power = self._explicit_snapshot(deadline)
            if power.target is False or power.error is not None:
                reject("power_not_ready")
            baseline = self._initial_baseline(deadline, running=power.kodi_on)
            row.update(revision=power.revision, baseline=baseline, phase="claimed")
            self._save()

    def _may_wake_native_video(self, lease: str, kind: str, deadline: float) -> bool:
        with self.lock:
            row = self._require_native_video(lease, kind, deadline)
            self._baseline(
                self._power(deadline, admission=row), deadline, admission=row
            )
            return True

    def wake_native_video(self, lease: str, kind: str, deadline: float) -> None:
        """Use guarded paired power after preparation, without a raw Kodi start."""
        with self.lock:
            row = self._require_native_video(lease, kind, deadline)
            power = self._power(deadline, admission=row)
            self._baseline(power, deadline, admission=row)
        if not power.ready:
            power = self.power.wake_if_current(
                power.revision,
                deadline,
                may_dispatch=lambda: self._may_wake_native_video(lease, kind, deadline),
            )
        with self.lock:
            row = self._require_native_video(lease, kind, deadline)
            row.update(revision=power.revision, phase="ready")
            self._save()

    def _native_ready(self, lease: str, kind: str, deadline: float) -> dict[str, Any]:
        row = self._require_native_video(lease, kind, deadline)
        power = self._power(deadline, admission=row)
        if row["phase"] != "ready" or not power.ready:
            reject("power_not_ready")
        self._baseline(power, deadline, admission=row)
        return row

    def _promote_native_video(self, row: dict[str, Any], hashes: list[str]) -> None:
        """Replace active ownership only at the final prepared actor boundary."""
        self.record = {
            "version": self.state_version,
            "owner": "native",
            **{key: row[key] for key in ("lease", "request", "revision", "baseline")},
            "phase": "opening",
            "hashes": hashes,
            "ended_hash": None,
            "deliveries": self._deliveries(),
        }
        self._save()

    def open_native_video(  # noqa: PLR0913 - explicit admission, identity and actor boundary
        self,
        lease: str,
        kind: str,
        params: dict[str, Any],
        *,
        prepare: Callable[[], Any],
        hashes: list[str],
        current: Callable[[str | None], bool],
        deadline: float,
        guinea_ids: list[str] | None = None,
    ) -> Any:
        """Serialize queue preparation and the prepared Open with all gallery actors."""
        dispatched = False
        try:
            with self.lock:
                row = self._native_ready(lease, kind, deadline)
                self._require_video_settlement(deadline)
                existing = self._reuse_native_video(
                    kind, current, hashes, deadline, admission=row
                )
                if existing is not None:
                    return existing
                # Queue/library failure must not stop the current photograph first.
                prepare()
                row = self._native_ready(lease, kind, deadline)
                self._before_video_open(deadline, admission=row)
                self._require_native_video(lease, kind, deadline)
                if not self._power(deadline, admission=row).ready:
                    reject("power_not_ready")
                actual = self._native_hash(deadline)
                if actual != row["baseline"]:
                    reject("native_owner_changed")
                prior = self._native_video_identity(deadline, actual, kind=kind)
                previous = self.record
                self._promote_native_video(row, hashes)
                request = {"kind": kind, "prior_hash": prior, "departed": False}
                if kind == "guinea":
                    self._depart_before_guinea(actual, prior, deadline, previous)
                    request.update(departed=True, video_ids=guinea_ids)
                    if actual is not None:
                        previous = None
                self._remember_delivery(
                    "native", request, lease, self.record["revision"], hashes
                )
                dispatched = True
                return {
                    "already_playing": False,
                    "result": self._dispatch_native_open(
                        params, lease, deadline, previous
                    ),
                }
        finally:
            # Release the actor lock between read-only probes; a later admission
            # may cancel preparation while this exact receipt remains uncertain.
            if dispatched:
                self._observe_native_open(lease, deadline)

    def _dispatch_native_open(
        self,
        params: dict[str, Any],
        lease: str,
        deadline: float,
        previous: dict[str, Any] | None,
    ) -> Any:
        """Retire correlated unsent Open only; transport loss remains unknown."""
        try:
            return self._dispatch_video_open(params, deadline, lease)
        except self.not_dispatched:
            self._restore_native_admission(lease, previous)
            raise

    def _restore_native_admission(
        self, lease: str, previous: dict[str, Any] | None
    ) -> None:
        """Keep the prior owner only after this native actor was definitely unsent."""
        deliveries = self._deliveries()
        if self.record["owner"] == "native" and self.record["lease"] == lease:
            if previous is not None:
                previous.pop("native_pending", None)
                self.record = previous
            else:
                self.record.update(owner="none", phase="cancelled", ended_hash=None)
        self.record["deliveries"] = deliveries
        self._save()

    def _depart_before_guinea(
        self,
        actual: str | None,
        prior: str | None,
        deadline: float,
        previous: dict[str, Any],
    ) -> None:
        """Persist asynchronous Stop uncertainty until fresh reads show departure."""
        if actual is None:
            return
        stop_lease = str(uuid4())
        self._remember_delivery(
            "native",
            {"kind": "guinea", "prior_hash": prior, "departed": False},
            stop_lease,
            self.record["revision"],
            [prior],
        )
        lease = self.record["lease"]
        stop = self._deliveries()[-1]
        try:
            self._dispatch_video_stop(stop, deadline)
        except self.not_dispatched:
            # This fresh row describes only the Stop, never an actual native Open.
            self._retire_delivery(stop)
            self._restore_native_admission(lease, previous)
            raise
        stop_deadline = min(deadline, time.monotonic() + STOP_CONFIRM_TIMEOUT)
        self._confirm_native_departure(lease, actual, stop_deadline)

    def _confirm_native_departure(
        self, lease: str, expected: str, deadline: float
    ) -> None:
        """Hold actor serialization through the bounded Stop-to-Open handoff."""
        while True:
            remaining(deadline)
            if self.record["owner"] != "native" or self.record["lease"] != lease:
                reject("media_intent_changed")
            if not self._power(deadline).ready:
                reject("power_not_ready")
            actual = self._native_hash(deadline)
            self.observe_native_file(actual)
            self._refresh_native_deliveries(deadline, actual)
            if actual is None:
                self.record["baseline"] = None
                self._save()
                return
            if actual != expected:
                reject("native_owner_changed")
            time.sleep(min(OPEN_OBSERVE_INTERVAL, remaining(deadline)))

    def _observe_native_open(self, lease: str, deadline: float) -> None:
        """Witness a fresh dispatch within its request budget, then stop polling."""
        while time.monotonic() < deadline:
            try:
                probe_deadline = min(
                    deadline, time.monotonic() + OPEN_OBSERVE_READ_TIMEOUT
                )
                if self._native_dispatch_resolved(lease, probe_deadline):
                    return
            except (OSError, ValueError, TypeError, KeyError) as error:
                # Failed reads cannot turn an ACK into proof or discard its row.
                LOG.debug(
                    "native Open confirmation retained pending type=%s",
                    type(error).__name__,
                )
            delay = min(OPEN_OBSERVE_INTERVAL, deadline - time.monotonic())
            if delay > 0:
                time.sleep(delay)

    def _native_dispatch_resolved(self, lease: str, deadline: float) -> bool:
        """Observe only an existing native receipt under the shared actor lock."""
        if not self.lock.acquire(timeout=remaining(deadline)):
            return False
        try:
            row = next(
                (
                    item
                    for item in self._deliveries()
                    if item["owner"] == "native" and item["lease"] == lease
                ),
                None,
            )
            if row is None or row["phase"] in {"stopped", "ended"}:
                return True
            if row["matched"]:
                self._save()
                return True
            actual = self._native_hash(deadline)
            self._refresh_native_deliveries(deadline, actual)
            return row["matched"] or row["phase"] in {"stopped", "ended"}
        finally:
            self.lock.release()

    def _reuse_native_video(
        self,
        kind: str,
        current: Callable[[str | None], bool],
        hashes: list[str],
        deadline: float,
        *,
        admission: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Avoid a second ambiguous Open for precisely the already playing content."""
        if self._owned_gallery_baseline(deadline) is not None:
            return None
        actual = self._native_hash(deadline)
        identity = self._native_video_identity(deadline, actual, kind=kind)
        if actual is None or not current(identity):
            if identity in hashes and kind != "guinea":
                reject("native_video_replay_ambiguous")
            return None
        self._before_video_open(deadline, admission=admission)
        if self._native_hash(deadline) != actual:
            reject("native_owner_changed")
        if not self._power(deadline, admission=admission).ready:
            reject("power_not_ready")
        properties = self.raw_rpc(
            "Player.GetProperties", {"playerid": 1, "properties": ["speed"]}, deadline
        )
        speed = properties.get("speed") if isinstance(properties, dict) else None
        if type(speed) not in (int, float) or not math.isfinite(speed):
            reject("native_video_playback_unavailable")
        self._promote_native_video(admission, hashes)
        result = "OK"
        if speed == 0:
            result = self.raw_rpc(
                "Player.PlayPause", {"playerid": 1, "play": True}, deadline
            )
        return {"already_playing": True, "result": result}

    def resume_native_episode(self, lease: str, deadline: float) -> Any:
        """Keep the existing no-library fallback on its admitted current video only."""
        with self.lock:
            row = self._require_native_video(lease, "episode", deadline)
            power = self._power(deadline, admission=row)
            if not power.ready or row["phase"] != "ready":
                reject("power_not_ready")
            actual = self._native_hash(deadline)
            if actual is None or actual != row["baseline"]:
                reject("native_owner_changed")
            self._before_video_open(deadline, admission=row)
            if self._native_hash(deadline) != actual:
                reject("native_owner_changed")
            self._promote_native_video(row, [])
            return self.raw_rpc(
                "Player.PlayPause", {"playerid": 1, "play": True}, deadline
            )


class NativeVideoEndpoints:
    """Expose narrow authenticated admission and existing file/playlist playback."""

    def __init__(self, host: dict[str, Any], media: Callable[[], Any]) -> None:
        """Retain existing host callbacks without device access at construction."""
        self.host, self.media = host, media

    def command(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Keep raw RPC and arbitrary media outside this action schema."""
        action = payload.get("action")
        if action == "begin" and set(payload) == {"action", "kind"}:
            lease = self.media().reserve_native_video(payload["kind"])
            return {"ok": True, "protocol": 1, "lease": lease}
        if action == "check" and set(payload) == {"action", "kind", "lease"}:
            self.media().check_native_video(
                payload["lease"], payload["kind"], time.monotonic() + ACTION_TIMEOUT
            )
            return {"ok": True, "protocol": 1}
        if action == "guinea" and set(payload) == {"action", "lease", "files"}:
            return self._guinea(payload)
        if action == "episode" and set(payload) == {"action", "lease", "episodeid"}:
            return self._episode(payload)
        return reject("native_video_action_invalid")

    @staticmethod
    def _guinea_files(value: Any) -> list[dict[str, str]]:
        if not isinstance(value, list) or not 0 < len(value) <= MAX_PLAYLIST_ITEMS:
            reject("native_video_playlist_invalid")
        for item in value:
            if (
                not isinstance(item, dict)
                or set(item) != {"file"}
                or not isinstance(item["file"], str)
                or not GUINEA_FILE.fullmatch(item["file"])
            ):
                reject("native_video_playlist_invalid")
        return value

    @staticmethod
    def _same_guinea_playlist(
        media: Any, files: list[dict[str, str]], identity: str | None, deadline: float
    ) -> list[dict[str, str]] | None:
        """Recognize the same playlist mode without reshuffling an active run."""
        if identity not in {digest(item["file"]) for item in files}:
            return None
        properties = media.raw_rpc(
            "Player.GetProperties",
            {"playerid": 1, "properties": ["repeat", "shuffled", "playlistid"]},
            deadline,
        )
        if not isinstance(properties, dict) or any(
            properties.get(key) != value
            for key, value in {
                "repeat": "all",
                "shuffled": False,
                "playlistid": 1,
            }.items()
        ):
            return None
        result = media.raw_rpc(
            "Playlist.GetItems",
            {"playlistid": 1, "properties": ["mediapath"]},
            deadline,
        )
        return NativeVideoEndpoints._matching_playlist_files(result, files)

    @staticmethod
    def _matching_playlist_files(
        result: Any, files: list[dict[str, str]]
    ) -> list[dict[str, str]] | None:
        """Keep the active weighted order only when every requested entry matches."""
        items = result.get("items") if isinstance(result, dict) else None
        if not isinstance(items, list) or len(items) != len(files):
            return None
        paths = [
            item.get("mediapath") if isinstance(item, dict) else None for item in items
        ]
        if any(not isinstance(path, str) for path in paths):
            return None
        if sorted(paths) != sorted(item["file"] for item in files):
            return None
        return [{"file": path} for path in paths]

    def _guinea(self, payload: dict[str, Any]) -> dict[str, Any]:
        files = self._guinea_files(payload["files"])
        lease, deadline = payload["lease"], time.monotonic() + ACTION_TIMEOUT
        media = self.media()
        media.claim_native_video(lease, "guinea", deadline)
        media.wake_native_video(lease, "guinea", deadline)

        current_files = []

        def current(identity: str | None) -> bool:
            matched = self._same_guinea_playlist(media, files, identity, deadline)
            if matched is None:
                return False
            current_files.extend(matched)
            return True

        def prepare() -> None:
            media.raw_rpc("Playlist.Clear", {"playlistid": 1}, deadline)
            media.raw_rpc("Playlist.Add", {"playlistid": 1, "item": files}, deadline)

        result = media.open_native_video(
            lease,
            "guinea",
            {
                "item": {"playlistid": 1, "position": 0},
                "options": {"shuffled": False, "repeat": "all"},
            },
            prepare=prepare,
            hashes=[digest(files[0]["file"])],
            current=current,
            deadline=deadline,
            guinea_ids=list(
                dict.fromkeys(
                    item["file"].removeprefix(GUINEA_PREFIX) for item in files
                )
            ),
        )
        return {
            "ok": True,
            "protocol": 1,
            "phase": "opening",
            "open": result["result"],
            "already_playing": result["already_playing"],
            "files": current_files if result["already_playing"] else files,
        }

    def _episode(self, payload: dict[str, Any]) -> dict[str, Any]:
        episode = payload["episodeid"]
        if episode is not None and (type(episode) is not int or episode <= 0):
            reject("native_video_episode_invalid")
        lease, deadline = payload["lease"], time.monotonic() + ACTION_TIMEOUT
        media = self.media()
        media.claim_native_video(lease, "episode", deadline)
        media.wake_native_video(lease, "episode", deadline)
        if episode is None:
            opened = {
                "result": media.resume_native_episode(lease, deadline),
                "already_playing": True,
            }
        else:
            details = media.raw_rpc(
                "VideoLibrary.GetEpisodeDetails",
                {"episodeid": episode, "properties": ["file"]},
                deadline,
            )
            file = (
                details.get("episodedetails", {}).get("file")
                if isinstance(details, dict)
                else None
            )
            if not isinstance(file, str) or not file:
                reject("native_video_episode_unavailable")
            opened = media.open_native_video(
                lease,
                "episode",
                {"item": {"episodeid": episode}},
                prepare=lambda: None,
                hashes=[digest(f"episode:{episode}:{file}")],
                current=lambda identity: (
                    identity == digest(f"episode:{episode}:{file}")
                ),
                deadline=deadline,
            )
        return {
            "ok": True,
            "protocol": 1,
            "phase": "opening",
            "open": opened["result"],
            "already_playing": opened["already_playing"],
        }

    def play_path(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Retain local selection while using the admission captured before HA waits."""
        raw_path = str(payload.get("path") or "").strip()
        if not raw_path:
            reject("native_video_path_required")
        root = Path(raw_path).expanduser()
        if not root.exists():
            reject("native_video_path_missing")
        root = root.resolve()
        media = self.media()
        lease = payload.get("lease") or media.reserve_native_video("local")
        deadline = time.monotonic() + ACTION_TIMEOUT
        media.claim_native_video(lease, "local", deadline)
        rpc_error = ""
        matched_torrent = None
        try:
            candidates, matched_torrent, _ = self.host[
                "completed_video_files_for_payload"
            ](payload, root)
        except Exception as error:  # noqa: BLE001 - existing local playback fallback
            candidates = []
            rpc_error = type(error).__name__
        if matched_torrent is None:
            candidates = self.host["video_candidates"](root)
        elif not candidates:
            reject("native_video_download_incomplete")
        media_type = self.host["detect_media_type"](
            root, candidates, payload, matched_torrent
        )
        selected = self.host["choose_video_file_from_candidates"](
            candidates, media_type
        )
        media.check_native_video(lease, "local", deadline)
        sync_result = self.host["sync_completed_files_to_kodi"]({"scan": False})
        media.wake_native_video(lease, "local", deadline)
        scan_result = []

        def prepare() -> None:
            scan_result.append(
                media.raw_rpc(
                    "VideoLibrary.Scan", {"directory": str(selected.parent)}, deadline
                )
            )

        opened = media.open_native_video(
            lease,
            "local",
            {"item": {"file": str(selected)}},
            prepare=prepare,
            hashes=[digest(str(selected))],
            current=lambda identity: identity == digest(str(selected)),
            deadline=deadline,
        )
        # Kodi's acknowledgement is a submitted Open, not proof of visible playback.
        return {
            "kodi": "opening",
            "requested_path": str(root),
            "selected_file": str(selected),
            "media_type": media_type,
            "transmission_rpc_error": rpc_error,
            "library_sync": {
                "linked_count": sync_result.get("linked_count"),
                "known_count": sync_result.get("known_count"),
                "skipped": sync_result.get("skipped", [])[:3],
            },
            "scan": scan_result[0] if scan_result else None,
            "open": opened["result"],
            "already_playing": opened["already_playing"],
        }
