#!/usr/bin/env python3
# Copyright (C) 2026 alex-mextner
"""Find calm guinea-pig videos for the existing Home Assistant todo playlist."""

from __future__ import annotations

import argparse
import fcntl
import http.client
import importlib.util
import json
import os
import re
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable

_spec = importlib.util.spec_from_file_location(
    "ha_host_ambient_media", Path(__file__).with_name("ha_host_ambient_media.py")
)
ambient = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ambient)

HA = "http://192.168.0.39:8123"
TODO = "todo.morskie_svinki"
STATE = Path.home() / ".local/state/guinea-pig-discover"
MAX_INSPECTIONS = 96
MAX_RETRIES = 3
PAGE_BYTES = 4 * 1024**2
TOTAL_BYTES = 128 * 1024**2
ERRORS = (OSError, ValueError, TypeError, AttributeError, http.client.HTTPException)


def env_token() -> str:
    """Read the existing host credential only when the command is invoked."""
    for line in (Path.home() / ".env").read_text().splitlines():
        match = re.match(r"^(?:export\s+)?HA_TOKEN=[\"']?([^\"'\s]+)", line)
        if match:
            return match.group(1)
    message = "HA_TOKEN not found in the existing host environment file"
    raise ValueError(message)


class PublicMetadata:
    """Use ordinary public metadata within explicit page and run limits."""

    def __init__(self) -> None:
        """Keep requests and byte accounting independent for each invocation."""
        self.bytes = 0
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def get(self, url: str) -> str:
        """Fetch only fixed public YouTube URLs without credentials."""
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme != "https" or parsed.hostname != "www.youtube.com":
            message = "Unexpected public metadata origin"
            raise ValueError(message)
        if self.bytes >= TOTAL_BYTES:
            message = "Public metadata byte budget exhausted"
            raise ValueError(message)
        request = urllib.request.Request(  # noqa: S310 - fixed HTTPS host checked above
            url,
            headers={
                "User-Agent": "HouseholdAmbientDiscovery/1.0",
                "Accept-Language": "en-US,en;q=0.9",
            },
        )
        with self.opener.open(request, timeout=30) as response:
            raw = response.read(min(PAGE_BYTES, TOTAL_BYTES - self.bytes) + 1)
        self.bytes += len(raw)
        if len(raw) > PAGE_BYTES or self.bytes > TOTAL_BYTES:
            message = "Public metadata byte budget exceeded"
            raise ValueError(message)
        return raw.decode("utf-8", "replace")


class HomeAssistant:
    """Keep the current todo service contract and credential on this host."""

    def __init__(self, token: str) -> None:
        """Retain the credential only in memory for this invocation."""
        self.token = token
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(self, path: str, body: dict[str, Any]) -> Any:
        """Use the fixed authenticated HA origin without logging headers."""
        request = urllib.request.Request(  # noqa: S310 - fixed household HA origin
            HA + path,
            method="POST",
            data=json.dumps(body).encode(),
            headers={
                "Authorization": "Bearer " + self.token,
                "Content-Type": "application/json",
            },
        )
        with self.opener.open(request, timeout=30) as response:
            return json.loads(response.read(2 * 1024**2) or b"null")

    def known(self) -> set[str]:
        """Include completed items so they stay outside discovery."""
        return known_ids(
            self.call(
                "/api/services/todo/get_items?return_response",
                {"entity_id": TODO, "status": ["needs_action", "completed"]},
            )
        )

    def add(self, ident: str, info: dict[str, Any]) -> None:
        """Send one add request; uncertainty ends this invocation."""
        today = datetime.now(UTC).astimezone().date()
        self.call(
            "/api/services/todo/add_item",
            {
                "entity_id": TODO,
                "item": f"{info['title'][:120]} | {info['channel']}",
                "description": f"youtube:{ident}\nавтопоиск {today}",  # noqa: RUF001
            },
        )


def known_ids(response: Any) -> set[str]:
    """Reject malformed todo readback instead of treating history as empty."""
    try:
        items = response["service_response"][TODO]["items"]
        if not isinstance(items, list) or any(
            not isinstance(item, dict) for item in items
        ):
            raise TypeError  # noqa: TRY301 - validate the service response here
        known = set()
        for item in items:
            match = re.search(
                r"youtube:([A-Za-z0-9_-]{11})", item.get("description") or ""
            )
            if match:
                known.add(match.group(1))
    except (KeyError, TypeError) as error:
        message = "Home Assistant todo history unavailable"
        raise ValueError(message) from error
    return known


def atomic_json(path: Path, value: Any) -> None:
    """Replace one private record without truncating the previous version."""
    descriptor, temporary = tempfile.mkstemp(prefix=".discovery-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w") as stream:
            json.dump(value, stream, ensure_ascii=False, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        Path(temporary).replace(path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def load_state(folder: Path) -> tuple[set[str], dict[str, Any]]:
    """Keep the deployed rejected.json list and new bookkeeping separate."""
    rejected_path, state_path = folder / "rejected.json", folder / "discovery.json"
    rejected = json.loads(rejected_path.read_text()) if rejected_path.exists() else []
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    if (
        not isinstance(rejected, list)
        or any(
            not isinstance(value, str) or ambient.VIDEO_ID.fullmatch(value) is None
            for value in rejected
        )
        or not isinstance(state, dict)
        or state.get("version", 1) != 1
        or not isinstance(state.get("retry", []), list)
    ):
        message = "Unsupported discovery state; existing history retained"
        raise ValueError(message)
    return set(rejected), state


def inspect(client: Any, ident: str) -> dict[str, Any]:
    """Require complete native metadata before making a content decision."""
    page = client.get("https://www.youtube.com/watch?v=" + ident + "&hl=en")
    player = ambient.embedded(page, "ytInitialPlayerResponse =")
    details = ambient.mapping(player.get("videoDetails"))
    if (
        details.get("videoId") != ident
        or not isinstance(details.get("channelId"), str)
        or ambient.CHANNEL_ID.fullmatch(details["channelId"]) is None
        or any(
            not isinstance(details.get(key), str) or not details[key].strip()
            for key in ("title", "author")
        )
        or (
            not details.get("isLiveContent")
            and details.get("lengthSeconds") in (None, "")
        )
    ):
        message = "Native watch metadata is incomplete"
        raise ValueError(message)
    info = ambient.video_metadata(player)
    if not info["ok"] or (not info["live"] and not (info["w"] > 0 and info["h"] > 0)):
        message = "Native playback metadata unavailable"
        raise ValueError(message)
    return info


def _retry_queue(previous: dict[str, Any], excluded: set[str]) -> dict[str, Any]:
    """Keep pending rows until native inspection or fresh HA readback."""
    return {
        row["id"]: dict(row)
        for row in previous.get("retry", [])
        if isinstance(row, dict)
        and isinstance(row.get("id"), str)
        and ambient.VIDEO_ID.fullmatch(row["id"])
        and row["id"] not in excluded
        and all(isinstance(row.get(key), str) for key in ("title", "origin"))
    }


def _eligible_hits(
    hits: list[dict[str, str]], seen: set[str], rejected: set[str], pending: set[str]
) -> list[dict[str, str]]:
    """Keep pending native inspection when an index title changes."""
    eligible = []
    for item in hits:
        ident = item["id"]
        if ident in seen:
            continue
        seen.add(ident)
        title = item["title"]
        if (
            ident not in pending
            and title
            and title != ident
            and not ambient.guinea_title_allowed(title)
        ):
            rejected.add(ident)
        else:
            eligible.append(item)
    return eligible


def _index_groups(
    client: Any,
    known: set[str],
    rejected: set[str],
    pending: set[str],
    pause: Callable[[float], None],
) -> tuple[list[list[dict[str, str]]], list[dict[str, str]]]:
    """Inspect each original query and retain explicit provider failures."""
    groups, errors = [], []
    seen = known | rejected
    for url in ambient.index_sources(ambient.GUINEA_PIGS):
        try:
            hits = ambient.scan_index(client.get(url), url, limit=None)
            groups.append(_eligible_hits(hits, seen, rejected, pending))
        except ERRORS as error:
            errors.append({"stage": "search", "error_class": type(error).__name__})
            groups.append([])
        pause(2)
    return groups, errors


def _inspect_candidates(
    client: Any,
    items: list[dict[str, str]],
    retry: dict[str, Any],
    rejected: set[str],
    pause: Callable[[float], None],
) -> tuple[list[tuple[str, dict[str, Any]]], list[dict[str, str]]]:
    """Keep incomplete or accepted metadata pending until its external outcome."""
    picks, errors = [], []
    for item in items:
        ident = item["id"]
        try:
            info = inspect(client, ident)
            reason = ambient.guinea_verdict(info)
        except ERRORS as error:
            retry.pop(ident, None)
            retry[ident] = item
            errors.append(
                {"stage": "inspect", "id": ident, "error_class": type(error).__name__}
            )
            continue
        retry.pop(ident, None)
        if reason:
            rejected.add(ident)
            continue
        retry[ident] = item
        picks.append((ident, info))
        pause(1)
    return picks, errors


def discover(
    client: Any,
    known: set[str],
    rejected: set[str],
    previous: dict[str, Any],
    *,
    pause: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Search fairly, retain exclusions and retry incomplete metadata."""
    profile = ambient.GUINEA_PIGS
    urls = ambient.index_sources(profile)
    cursor = ambient.cursor_value(previous.get("query_cursor"), len(urls))
    rejects = set(rejected)
    retry = _retry_queue(previous, known | rejects)
    groups, errors = _index_groups(client, known, rejects, set(retry), pause)
    pending = list(retry.values())[:MAX_RETRIES]
    fresh = ambient.select_unseen(
        groups, known | rejects | set(retry), limit=MAX_INSPECTIONS, cursor=cursor
    )
    items = pending + fresh
    picks, inspect_errors = _inspect_candidates(client, items, retry, rejects, pause)
    available = len(errors) < len(urls) or len(inspect_errors) < len(items)
    picks.sort(key=lambda item: ambient.rank(profile, item[1]), reverse=True)
    return {
        "picks": picks,
        "rejected": rejects,
        "state": {
            "version": 1,
            "query_cursor": (cursor + 1) % len(urls),
            "retry": list(retry.values()),
        },
        "errors": errors + inspect_errors,
        "inspected": len(items),
        "provider_available": available,
    }


def _add_candidates(
    ha: Any, result: dict[str, Any], folder: Path, limit: int
) -> tuple[list[tuple[str, dict[str, Any]]], set[str], bool]:
    """Stop uncertain writes while retaining already confirmed progress."""
    chosen, confirmed = [], set()
    stage, active = "state", None
    try:
        atomic_json(folder / "rejected.json", sorted(result["rejected"]))
        atomic_json(folder / "discovery.json", result["state"])
        stage = "todo_history"
        confirmed = ha.known()
        for ident, info in result["picks"]:
            if len(chosen) >= limit:
                break
            if ident in confirmed:
                continue
            stage, active = "todo_history", None
            confirmed.update(ha.known())
            if ident in confirmed:
                continue
            chosen.append((ident, info))
            stage, active = "todo_add", ident
            ha.add(ident, info)
        stage, active = "todo_confirmation", None
        if chosen:
            confirmed.update(ha.known())
        state = {
            **result["state"],
            "retry": [
                row for row in result["state"]["retry"] if row["id"] not in confirmed
            ],
        }
        stage = "state"
        atomic_json(folder / "discovery.json", state)
        result["state"] = state
    except Exception as error:  # noqa: BLE001 - preserve progress, stop external writes
        failure = {"stage": stage, "error_class": type(error).__name__}
        if active is not None:
            failure["id"] = active
        result["errors"].append(failure)
        return chosen, confirmed, True
    return chosen, confirmed, False


def _outcome(result: dict[str, Any], uncertain: list[str], *, failed: bool) -> str:
    """Distinguish incomplete external operations from provider-only failures."""
    if uncertain:
        return "unconfirmed"
    if failed:
        return "failed"
    if not result["provider_available"]:
        return "unavailable"
    return "partial" if result["errors"] else "complete"


def run(  # noqa: PLR0913 - explicit adapter dependencies and run controls
    ha: Any,
    client: Any,
    folder: Path,
    *,
    dry_run: bool,
    limit: int,
    pause: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Read todo history and append the requested number of new items."""
    rejected, previous = load_state(folder)
    result = discover(client, ha.known(), rejected, previous, pause=pause)
    chosen, confirmed, failed = result["picks"][:limit], set(), False
    if not dry_run:
        chosen, confirmed, failed = _add_candidates(ha, result, folder, limit)
    uncertain = (
        [] if dry_run else [ident for ident, _ in chosen if ident not in confirmed]
    )
    if uncertain and not failed:
        result["errors"].append(
            {"stage": "todo_confirmation", "error_class": "IncompleteReadback"}
        )
    return {
        "outcome": _outcome(result, uncertain, failed=failed),
        "dry_run": dry_run,
        "selected": [ident for ident, _ in chosen],
        "added": sum(ident in confirmed for ident, _ in chosen),
        "uncertain": uncertain,
        "candidates": len(result["picks"]),
        "rejected": len(result["rejected"]),
        "inspected": result["inspected"],
        "retry_pending": len(result["state"]["retry"]),
        "errors": result["errors"],
    }


def main() -> int:
    """Retain deployed flags, daily timer and private state location."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--max", type=int, default=ambient.GUINEA_PIGS.maximum_additions
    )
    args = parser.parse_args()
    if args.max < 0:
        parser.error("--max must be nonnegative")
    descriptor, log_path = tempfile.mkstemp(
        prefix="guinea-pig-discover-", suffix=".log", dir="/tmp"
    )
    started_at = time.monotonic()
    with os.fdopen(descriptor, "w") as log:
        started = {
            "stage": "start",
            "at": datetime.now(UTC).isoformat(),
            "autolog": log_path,
        }
        print(json.dumps(started), file=sys.stderr, flush=True)  # noqa: T201
        log.write(json.dumps(started) + "\n")
        log.flush()
        try:
            STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
            with (STATE / "discovery.lock").open("a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                result = run(
                    HomeAssistant(env_token()),
                    PublicMetadata(),
                    STATE,
                    dry_run=args.dry_run,
                    limit=args.max,
                )
            code = {"complete": 0, "partial": 2}.get(result["outcome"], 1)
            stage = (
                result["outcome"]
                if result["outcome"] in {"complete", "partial"}
                else "failed"
            )
            receipt = {**result, "stage": stage}
        except Exception as error:  # noqa: BLE001 - final private CLI receipt
            receipt = {
                "stage": "failed",
                "outcome": "failed",
                "error_class": type(error).__name__,
            }
            code = 1
        receipt.update(
            {
                "at": datetime.now(UTC).isoformat(),
                "returncode": code,
                "elapsed_ms": round((time.monotonic() - started_at) * 1000),
                "autolog": log_path,
            }
        )
        log.write(json.dumps(receipt) + "\n")
        print(json.dumps(receipt), flush=True)  # noqa: T201
    return code


if __name__ == "__main__":
    raise SystemExit(main())
