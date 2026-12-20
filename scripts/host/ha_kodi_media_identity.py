"""Reconcile media identities while retaining independent provider evidence."""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable


JsonObject = dict[str, Any]
PROVIDERS = ("tmdb", "tvdb", "imdb", "web")


_parsing_spec = importlib.util.spec_from_file_location(
    "ha_kodi_media_parsing",
    Path(__file__).resolve().with_name("ha_kodi_media_parsing.py"),
)
if _parsing_spec is None or _parsing_spec.loader is None:
    message = "media_parser_unavailable"
    raise ImportError(message)
_parsing = importlib.util.module_from_spec(_parsing_spec)
_parsing_spec.loader.exec_module(_parsing)


native_edit_wins_batch = _parsing.native_edit_wins_batch


native_final_progress = _parsing.native_final_progress


normal = _parsing.normal


movie_key = _parsing.movie_key


provider_ids = _parsing.provider_ids


preferred_id = _parsing.preferred_id


_legacy_id = _parsing.legacy_id


content_ids = _parsing.content_ids


content_provider = _parsing.content_provider


show_ids = _parsing.show_ids


_compatible_ids = _parsing.compatible_ids


def _evidence_compatible(metadata: JsonObject, item: JsonObject) -> bool:
    return _compatible_ids(content_ids(metadata), content_ids(item)) and (
        metadata["media_type"] != "series"
        or _compatible_ids(show_ids(metadata), show_ids(item))
    )


def identity_fingerprint(item: JsonObject) -> tuple[Any, ...] | None:
    """Use conservative title/year or show/episode evidence only as a fallback."""
    if (
        item.get("ambiguous")
        or item.get("automatic_select") is False
        or item.get("identity_basis") == "native_file"
    ):
        return None
    if item["media_type"] == "movies":
        if not normal(item.get("title") or ""):
            return None
        try:
            year = max(0, int(item.get("year") or 0))
        except (ValueError, TypeError, OverflowError):
            return None
        return ("movies", movie_key(item["title"], year)) if year else None
    if (
        not normal(item.get("show_title") or "")
        or item.get("show_title") == "Unknown show"
    ):
        return None
    return (
        "series",
        normal(item["show_title"]),
        item.get("season"),
        item.get("episode"),
    )


def _matches(metadata: JsonObject, item: JsonObject) -> bool:
    if metadata["media_type"] != item["media_type"] or not _evidence_compatible(
        metadata, item
    ):
        return False
    if content_ids(metadata) and content_ids(item):
        return True
    if metadata.get("ambiguous") or item.get("ambiguous"):
        return False
    if metadata["media_type"] == "series" and show_ids(metadata) and show_ids(item):
        return (
            metadata.get("season") is not None
            and metadata.get("episode") is not None
            and (metadata["season"], metadata["episode"])
            == (item.get("season"), item.get("episode"))
        )
    fingerprint = identity_fingerprint(metadata)
    return fingerprint is not None and fingerprint == identity_fingerprint(item)


def carry_provider(metadata: JsonObject, previous: JsonObject) -> JsonObject:
    """Merge proven aliases without replacing the retained canonical identity."""
    aliases = {**content_ids(previous), **content_ids(metadata)}
    metadata["provider_ids"] = aliases
    metadata["provider_key"] = preferred_id(aliases)
    if metadata["media_type"] == "series":
        if metadata.get("_filename_title") and previous.get(
            "native_episode_identified"
        ):
            metadata["title"] = previous["title"]
        metadata["show_provider_ids"] = {
            **show_ids(previous),
            **show_ids(metadata),
        }
        metadata["show_key"] = previous.get("show_key", metadata["show_key"])
    if aliases:
        metadata["identity_basis"] = "provider"
    elif metadata.get("show_provider_ids"):
        metadata["identity_basis"] = "show_provider"
    return metadata


def _fallback_compatible(metadata: JsonObject, item: JsonObject) -> bool:
    if metadata["media_type"] != item["media_type"]:
        return False
    if metadata["media_type"] == "series":
        return (
            normal(metadata.get("show_title", "")) == normal(item.get("show_title", ""))
            and bool(normal(metadata.get("show_title", "")))
            and metadata.get("season") is not None
            and metadata.get("episode") is not None
            and (metadata["season"], metadata["episode"])
            == (item.get("season"), item.get("episode"))
        )
    left_year, right_year = metadata.get("year"), item.get("year")
    if left_year and right_year and left_year != right_year:
        return False
    year = left_year or right_year
    return bool(normal(metadata.get("title", ""))) and movie_key(
        metadata.get("title", ""), year
    ) == movie_key(item.get("title", ""), year)


def retain_ingest_identity(
    previous: JsonObject, asset_key: str, path: Path, *, combined: bool
) -> bool:
    """Retain exact native-file provenance through later identity enrichment."""
    if combined and any(
        not native_source_matches_path(asset, path)
        for asset in previous.get("assets", {}).values()
    ):
        return False
    if previous.get("identity_basis") == "native_file" and not combined:
        return True
    if not combined:
        return previous.get("ambiguous") is True or asset_key in previous.get(
            "assets", {}
        )
    native_id = hashlib.sha256(str(path).encode("utf-8")).hexdigest()[:24]
    key = previous.get("content_key", "")
    if not key.startswith("file:") or content_ids({"content_key": key}):
        return False
    assets = previous.get("assets", {})
    native = assets.get("legacy:" + native_id, {})
    current = assets.get(asset_key, native)
    return (
        native.get("legacy") is True
        and native.get("source_path") == str(path)
        and native.get("library_path") == str(path)
        and not native.get("superseded_by")
        and native.get("superseded_asset_id") in (None, asset_key)
        and current.get("source_path") == str(path)
        and asset_claims_path(current, path)
    )


def migrate_movie_title(
    metadata: JsonObject,
    previous: JsonObject,
    *,
    legacy_title: str,
    fallback_title: str,
) -> None:
    """Update a retained fallback movie only for an exact container-title upgrade."""
    if (
        metadata.get("media_type") == previous.get("media_type") == "movies"
        and previous.get("identity_basis") == "normalized_title"
        and not content_ids(previous)
        and not content_ids(metadata)
        and legacy_title != fallback_title
        and previous.get("title") == legacy_title
        and metadata.get("title") == fallback_title
        and previous.get("year") == metadata.get("year")
    ):
        previous["container_title_migration"] = {
            "legacy_title": legacy_title,
            "fallback_title": fallback_title,
            "year": metadata.get("year"),
        }
        previous["title"] = fallback_title


def _previous_matches(metadata: JsonObject, item: JsonObject) -> bool:
    if (
        item.get("identity_basis") == "native_file"
        and not content_ids(item)
        and not show_ids(item)
    ):
        return True
    if metadata["media_type"] != item["media_type"] or not _evidence_compatible(
        metadata, item
    ):
        return False
    if _same_ambiguous_episode(metadata, item) or _promotes_ambiguous_episode(
        metadata, item
    ):
        return True
    return _matches(metadata, item) or _fallback_compatible(metadata, item)


def _same_ambiguous_episode(metadata: JsonObject, item: JsonObject) -> bool:
    """Repeat a known file observation without joining unrelated unnumbered files."""
    return (
        metadata["media_type"] == "series"
        and metadata.get("ambiguous") is True
        and item.get("ambiguous") is True
        and metadata["content_key"] == item["content_key"]
        and normal(metadata.get("title", "")) == normal(item.get("title", ""))
        and _show_matches(metadata, item)
    )


def _promotes_ambiguous_episode(metadata: JsonObject, item: JsonObject) -> bool:
    return (
        item["media_type"] == "series"
        and item.get("ambiguous") is True
        and metadata.get("ambiguous") is not True
        and _show_matches(metadata, item)
        and all(
            metadata.get(field) is not None
            and (item.get(field) is None or item[field] == metadata[field])
            for field in ("season", "episode")
        )
    )


def _show_matches(metadata: JsonObject, item: JsonObject) -> bool:
    if item.get("media_type") != "series":
        return False
    left, right = show_ids(metadata), show_ids(item)
    if left and right:
        return _compatible_ids(left, right)
    title = normal(metadata.get("show_title", ""))
    return (
        bool(title)
        and title != "unknown show"
        and title == normal(item.get("show_title", ""))
    )


def _show_aliases(
    metadata: JsonObject, matches: list[JsonObject]
) -> dict[str, str] | None:
    aliases = dict(show_ids(metadata))
    for item in matches:
        candidate = show_ids(item)
        if not _compatible_ids(aliases, candidate):
            return None
        aliases.update(candidate)
    return aliases


def _canonical_show_key(
    metadata: JsonObject, items: JsonObject, keys: set[str], aliases: dict[str, str]
) -> str:
    conflicting_group = any(
        item.get("show_key") in keys and not _show_matches(metadata, item)
        for item in items.values()
        if item.get("media_type") == "series"
    )
    key = metadata.get("show_key")
    if conflicting_group and aliases:
        return preferred_id(aliases)
    return key if key in keys else sorted(keys)[0]


def _canonical_show(metadata: JsonObject, items: JsonObject) -> None:
    if metadata["media_type"] != "series":
        return
    matches = [item for item in items.values() if _show_matches(metadata, item)]
    keys = {item["show_key"] for item in matches}
    if not keys or (not show_ids(metadata) and len(keys) != 1):
        return
    aliases = _show_aliases(metadata, matches)
    if aliases is None:
        return
    key = _canonical_show_key(metadata, items, keys, aliases)
    metadata.update(show_key=key, show_provider_ids=aliases)
    for item in matches:
        item.update(show_key=key, show_provider_ids=dict(aliases))


def _conflict_key(metadata: JsonObject) -> str:
    evidence = json.dumps(
        [
            content_ids(metadata),
            show_ids(metadata),
            metadata["media_type"],
            metadata.get("title"),
            metadata.get("year"),
            metadata.get("show_title"),
            metadata.get("season"),
            metadata.get("episode"),
        ],
        sort_keys=True,
    ).encode()
    suffix = hashlib.sha256(evidence).hexdigest()[:16]
    return metadata["content_key"] + ":conflict:" + suffix


def canonical_key(items: JsonObject, key: str | None) -> str | None:
    """Resolve a former content key retained after a proven identity merge."""
    if key in items or key is None:
        return key
    matches = [
        item["content_key"]
        for item in items.values()
        if key in item.get("content_aliases", [])
    ]
    return matches[0] if len(matches) == 1 else key


def _coherent_candidates(metadata: JsonObject, candidates: list[JsonObject]) -> bool:
    content, shows = content_ids(metadata), show_ids(metadata)
    for item in candidates:
        candidate_content, candidate_show = content_ids(item), show_ids(item)
        if not _compatible_ids(content, candidate_content) or not _compatible_ids(
            shows, candidate_show
        ):
            return False
        content.update(candidate_content)
        shows.update(candidate_show)
    return True


def _connected_items(
    metadata: JsonObject, items: JsonObject, previous: JsonObject | None
) -> list[JsonObject]:
    matches = [previous] if previous is not None else []
    seen = {item["content_key"] for item in matches}
    evidence = dict(metadata)
    while True:
        candidates = [
            item
            for item in items.values()
            if item["content_key"] not in seen and _matches(evidence, item)
        ]
        if not candidates or not _coherent_candidates(evidence, candidates):
            return matches
        for item in candidates:
            matches.append(item)
            seen.add(item["content_key"])
            evidence = carry_provider(evidence, item)


_positive_number = _parsing.positive_number


def _progress_rank(item: JsonObject) -> tuple[float, bool]:
    edited = _positive_number(item.get("native_edit_at"))
    played = _positive_number(item.get("progress", {}).get("lastplayed"))
    return max(edited, played), edited > 0 and edited >= played


def _merged_progress(items: list[JsonObject]) -> JsonObject:
    winner = max(
        items,
        key=lambda item: (
            _progress_rank(item),
            _positive_number(item.get("progress", {}).get("playcount")),
            _positive_number(item.get("progress", {}).get("position")),
        ),
    )
    progress = copy.deepcopy(winner.get("progress", {}))
    if _progress_rank(winner)[0] == 0:
        for field in ("position", "total", "playcount", "lastplayed"):
            progress[field] = max(
                _positive_number(item.get("progress", {}).get(field)) for item in items
            )
        progress["playcount"] = int(progress["playcount"])
    return progress


def _merge_assets(target: JsonObject, source: JsonObject) -> None:
    assets = target.setdefault("assets", {})
    for key, asset in source.get("assets", {}).items():
        if key not in assets:
            assets[key] = copy.deepcopy(asset)
        elif asset.get("superseded_asset_id"):
            # Identity proof cannot restore an earlier torrent's replaced bytes.
            assets[key]["superseded_asset_id"] = asset["superseded_asset_id"]
            assets[key]["available"] = False


def _merge_records(target: JsonObject, members: list[JsonObject]) -> None:
    history = target.setdefault("merged_histories", {})
    history.setdefault(
        target["content_key"],
        {
            "progress": copy.deepcopy(target.get("progress", {})),
            "native_edit_at": target.get("native_edit_at", 0),
            "provider_ids": content_ids(target),
            "show_provider_ids": show_ids(target),
            "assets": copy.deepcopy(target.get("assets", {})),
        },
    )
    progress = _merged_progress(members)
    for item in members:
        if item is target:
            continue
        history.update(copy.deepcopy(item.get("merged_histories", {})))
        history[item["content_key"]] = {
            "progress": copy.deepcopy(item.get("progress", {})),
            "native_edit_at": item.get("native_edit_at", 0),
            "provider_ids": content_ids(item),
            "show_provider_ids": show_ids(item),
            "assets": copy.deepcopy(item.get("assets", {})),
        }
        _merge_assets(target, item)
        observed = target.setdefault("native_observations", {})
        for key, value in item.get("native_observations", {}).items():
            observed.setdefault(key, copy.deepcopy(value))
        target["provider_ids"] = {**content_ids(target), **content_ids(item)}
    target["progress"] = progress
    target["native_edit_at"] = max(
        _positive_number(item.get("native_edit_at")) for item in members
    )


def _rebind_asset_keys(items: JsonObject, keys: set[str], canonical: str) -> None:
    for item in items.values():
        for asset in item.get("assets", {}).values():
            if asset.get("superseded_by") in keys:
                if item["content_key"] == canonical:
                    asset.pop("superseded_by", None)
                else:
                    asset["superseded_by"] = canonical


def _rebind_merged_keys(
    items: JsonObject, keys: set[str], canonical: str, torrents: JsonObject | None
) -> None:
    _rebind_asset_keys(items, keys, canonical)
    for torrent in (torrents or {}).values():
        for index, key in torrent.get("file_keys", {}).items():
            if key in keys:
                torrent["file_keys"][index] = canonical


def _reconcile_members(
    metadata: JsonObject,
    members: list[JsonObject],
    items: JsonObject,
    torrents: JsonObject | None,
) -> JsonObject:
    if not members:
        return carry_provider(metadata, {})
    target = members[0]
    canonical = target["content_key"]
    keys = {item["content_key"] for item in members}
    aliases = set(target.get("content_aliases", []))
    for item in members:
        aliases.update(item.get("content_aliases", []))
    aliases.update(keys - {canonical})
    if len(members) > 1:
        _merge_records(target, members)
        for key in keys - {canonical}:
            del items[key]
        _rebind_merged_keys(items, keys, canonical, torrents)
    if aliases:
        target["content_aliases"] = sorted(aliases)
    metadata["content_key"] = canonical
    return carry_provider(metadata, target)


def resolve_identity(
    metadata: JsonObject, items: JsonObject, *, torrents: JsonObject | None = None
) -> JsonObject:
    """Reconcile compatible evidence, retaining aliases and history across merges."""
    metadata = dict(metadata)
    key = canonical_key(items, metadata["content_key"])
    previous = items.get(key)
    if previous is not None:
        if _previous_matches(metadata, previous):
            metadata["content_key"] = key
            metadata = carry_provider(metadata, previous)
        else:
            metadata["content_key"] = _conflict_key(metadata)
            previous = None
    _canonical_show(metadata, items)
    members = _connected_items(metadata, items, previous)
    metadata = _reconcile_members(metadata, members, items, torrents)
    metadata.pop("_filename_title", None)
    return metadata


def native_source_matches_path(asset: JsonObject, file: str | Path) -> bool:
    """Match frozen source provenance without following a retargeted alias."""
    if _unanchored_native_alias(asset):
        return False
    source = Path(asset.get("source_path") or "")
    probe = Path(file)
    library = Path(asset.get("library_path") or source)
    if source == probe:
        return True
    if probe.exists() or probe.is_symlink():
        return probe.resolve() == source.resolve()
    if source.is_symlink():
        return source.resolve() == probe
    return (
        probe == library
        and library != source
        and not probe.exists()
        and bool(asset.get("legacy") or asset.get("owned_link"))
    )


def _isolated_native_path(
    item: JsonObject, context: JsonObject, metadata: JsonObject
) -> bool:
    key, assets = item.get("content_key", ""), item.get("assets", {})
    if not key.startswith("file:") or content_ids({"content_key": key}) or not assets:
        return False
    previous = context["previous_paths"].get(key, context["source"])
    paths = _same_instance_paths(item, previous) | {context["source"]}
    return all(
        any(native_source_matches_path(asset, path) for path in paths)
        for asset in assets.values()
    ) and _combined_show_compatible(metadata, item, context)


def _native_combined_key(
    metadata: JsonObject, items: JsonObject, context: JsonObject
) -> str:
    compatible = {
        key
        for key, item in items.items()
        if _isolated_native_path(item, context, metadata)
    }
    current = compatible & context["owners"]
    choices = current or compatible
    if len(choices) == 1:
        return next(iter(choices))
    if choices:
        relocated = _relocation_native_identity(choices, items, context, metadata)
        if relocated:
            return relocated
        message = "combined_native_identity_conflict"
        raise ValueError(message)
    base = "file:" + hashlib.sha256(context["source"].encode()).hexdigest()
    key = (
        base if base not in items else _conflict_key({**metadata, "content_key": base})
    )
    if key in items:
        message = "combined_native_identity_conflict"
        raise ValueError(message)
    return key


native_file_asset = _parsing.native_file_asset


def _asset_matches_path(asset: JsonObject, path: str | Path) -> bool:
    probe = Path(path)
    return str(path) in {asset["source_path"], asset["library_path"]} or (
        probe.exists() and Path(asset["source_path"]).resolve() == probe.resolve()
    )


def asset_claims_path(asset: JsonObject, path: str | Path) -> bool:
    """Match only the current owner, retaining superseded provenance separately."""
    return (
        not asset.get("superseded_by")
        and not asset.get("superseded_asset_id")
        and _asset_matches_path(asset, path)
    )


def reconcile_native_path(items: JsonObject, path: str, current_key: str) -> None:
    """Reacquire proven native paths while retaining other identities' sources."""
    for key, item in items.items():
        for asset in item["assets"].values():
            if not _asset_matches_path(asset, path):
                continue
            if key == current_key:
                asset.pop("superseded_by", None)
            else:
                asset["superseded_by"] = current_key
                asset["available"] = False


def _numbered_series_episode(row: JsonObject) -> bool:
    return (
        row.get("media_type") == "series"
        and not row.get("ambiguous")
        and type(row.get("season")) is int
        and type(row.get("episode")) is int
    )


def last_watched_episode(items: dict[str, JsonObject]) -> JsonObject | None:
    """Ignore manual-only ambiguous history when choosing an automatic show."""
    rows = [
        row
        for row in items.values()
        if _numbered_series_episode(row) and row.get("progress", {}).get("lastplayed")
    ]
    return max(rows, key=lambda row: row["progress"]["lastplayed"]) if rows else None


def _unfinished_series_episode(row: JsonObject) -> bool:
    progress = row.get("progress", {})
    return progress.get("playcount", 0) == 0 or progress.get("position", 0) > 0


def _incomplete_series_asset(row: JsonObject) -> bool:
    return any(
        asset.get("known_incomplete")
        and not asset.get("completed_at")
        and not asset.get("superseded_by")
        and not asset.get("superseded_asset_id")
        for asset in row.get("assets", {}).values()
    )


def _pending_series_continuation(
    items: dict[str, JsonObject], anchor: JsonObject, *, next_episode: bool
) -> bool:
    rows = [
        row
        for row in items.values()
        if _numbered_series_episode(row)
        and row.get("show_key") == anchor["show_key"]
        and _unfinished_series_episode(row)
    ]
    number = (anchor["season"], anchor["episode"])
    include_anchor = not next_episode and _unfinished_series_episode(anchor)
    return any(
        _incomplete_series_asset(row)
        for row in rows
        if (row["season"], row["episode"]) > number
        or (include_anchor and (row["season"], row["episode"]) == number)
    )


def _series_ready(
    candidates: list[Any],
    show: str,
    choose: Callable[..., Any],
    *,
    next_episode: bool,
    error_type: type[Exception],
) -> bool:
    if not candidates:
        return False
    ordered = sorted(
        candidates, key=lambda pair: (pair[0]["season"], pair[0]["episode"])
    )
    try:
        choose(ordered, show, next_episode=next_episode)
    except error_type as exc:
        if str(exc) != "next_episode_not_downloaded":
            raise
        return False
    return True


def preferred_series_show(
    items: dict[str, JsonObject],
    candidates: list[Any],
    choose: Callable[..., Any],
    *,
    next_episode: bool,
    error_type: type[Exception],
) -> str:
    """Prefer a ready continuation, then the latest completed available show."""
    groups: dict[str, list[Any]] = {}
    for pair in candidates:
        groups.setdefault(pair[0]["show_key"], []).append(pair)

    def ready(show: str) -> bool:
        return _series_ready(
            groups.get(show, []),
            show,
            choose,
            next_episode=next_episode,
            error_type=error_type,
        )

    anchor = last_watched_episode(items)
    if anchor:
        show = anchor["show_key"]
        if ready(show):
            return show
        if _pending_series_continuation(items, anchor, next_episode=next_episode):
            message = "next_episode_not_downloaded"
            raise error_type(message)
    ranked = sorted(
        groups,
        key=lambda show: (max(pair[1]["completed_at"] for pair in groups[show]), show),
        reverse=True,
    )
    for show in ranked:
        if ready(show):
            return show
    message = "next_episode_not_downloaded"
    raise error_type(message)


def normalize_migrated_native_title(metadata: JsonObject, previous: JsonObject) -> None:
    """Accept a recorded container-title upgrade only for its proven native path."""
    migration = previous.get("container_title_migration")
    if (
        not isinstance(migration, dict)
        or metadata.get("media_type") != "movies"
        or previous.get("media_type") != "movies"
        or previous.get("identity_basis") != "normalized_title"
        or content_ids(previous)
        or content_ids(metadata)
    ):
        return
    if (
        metadata.get("title") == migration.get("legacy_title")
        and previous.get("title") == migration.get("fallback_title")
        and previous.get("year") == metadata.get("year") == migration.get("year")
    ):
        metadata["title"] = previous["title"]


def native_path_source(items: JsonObject, file: str | Path) -> str:
    """Freeze the observed raw target while retaining the native alias separately."""
    probe = Path(file)
    if native_alias_unverified(items, probe):
        message = "native_source_unverified"
        raise ValueError(message)
    sources = {
        str(Path(asset["source_path"]).resolve())
        for item in items.values()
        for asset in item.get("assets", {}).values()
        if _current_path_witness(item["assets"], asset)
        and native_source_matches_path(asset, probe)
    }
    if len(sources) > 1:
        message = "combined_native_source_conflict"
        raise ValueError(message)
    return next(iter(sources)) if sources else str(probe.resolve())


def combined_path_context(items: JsonObject, source: str) -> JsonObject:
    """Collect current ownership separately from historical identity eligibility."""
    owners, moves = set(), {}
    for key, item in items.items():
        for asset_key, asset in item.get("assets", {}).items():
            if not native_source_matches_path(asset, source):
                continue
            if asset.get("superseded_by") or asset.get("superseded_asset_id"):
                continue
            owners.add(key)
            if asset.get("legacy") or asset_key.startswith("retired:"):
                continue
            moves.setdefault(asset_key, []).append(key)
    return {"source": source, "owners": owners, "moves": moves, "previous_paths": {}}


def _untyped_native_file(item: JsonObject) -> bool:
    return (
        item.get("identity_basis") == "native_file"
        and not content_ids(item)
        and not show_ids(item)
    )


def _combined_show_compatible(
    metadata: JsonObject, item: JsonObject, context: JsonObject
) -> bool:
    if _untyped_native_file(item):
        return True
    if item.get("media_type") != "series":
        return False
    left, right = show_ids(metadata), show_ids(item)
    if left and right:
        return _compatible_ids(left, right)
    if _show_matches(metadata, item):
        return True
    continuity = _combined_path_continuity(item, context)
    if (
        _missing_show_evidence(metadata)
        and context["owners"] == {item["content_key"]}
        and (context["snapshot"] is None or continuity)
    ):
        return True
    return continuity and bool((right and not left) or metadata.get("_filename_title"))


def _same_instance_paths(item: JsonObject, source: str) -> set[str]:
    paths = {source}
    for asset in item.get("assets", {}).values():
        if not native_source_matches_path(asset, source):
            continue
        instance = asset.get("torrent_instance")
        if not instance or asset.get("superseded_by"):
            continue
        paths.update(_retained_movie_paths(asset))
    return paths


def _combined_metadata(metadata: JsonObject, source: str) -> JsonObject:
    return {
        **metadata,
        "title": Path(source).stem,
        "provider_key": "",
        "provider_ids": {},
        "season": None,
        "episode": None,
        "native_episode_identified": False,
        "ambiguous": True,
        "identity_basis": "show_provider" if show_ids(metadata) else "normalized_title",
    }


def resolve_combined_path_metadata(
    metadata: JsonObject, items: JsonObject, context: JsonObject
) -> JsonObject:
    """Keep combined files out of generic single-episode matching at both ingress."""
    metadata = _combined_metadata(metadata, context["source"])
    key = _native_combined_key(metadata, items, context)
    previous = items.get(key, {})
    metadata["content_key"] = key
    if previous.get("media_type") == "series":
        if metadata.get("_filename_title") or _missing_show_evidence(metadata):
            metadata["show_title"] = previous["show_title"]
        metadata["show_provider_ids"] = {**show_ids(previous), **show_ids(metadata)}
        metadata["show_key"] = previous.get("show_key", metadata["show_key"])
        if metadata["show_provider_ids"]:
            metadata["identity_basis"] = "show_provider"
    metadata["content_aliases"] = _combined_content_aliases(previous)
    return metadata


file_history_metadata = _parsing.file_history_metadata


def _current_path_witness(assets: JsonObject, asset: JsonObject) -> bool:
    if asset.get("superseded_by"):
        return False
    current = (
        assets.get(asset["superseded_asset_id"], {})
        if asset.get("superseded_asset_id")
        else asset
    )
    return (
        bool(current)
        and not (current.get("superseded_by") or current.get("superseded_asset_id"))
        and native_source_matches_path(current, asset["source_path"])
    )


def current_path_owners(
    items: JsonObject, path: str | Path, *, bound_only: bool = False
) -> set[str]:
    """Resolve current recorded aliases without granting availability authority."""
    return {
        key
        for key, item in items.items()
        if any(
            _renewed_alias_matches_path(item["assets"], asset, path)
            or (
                (
                    not bound_only
                    or str(path)
                    in (asset.get("source_path"), asset.get("library_path"))
                )
                and native_source_matches_path(asset, path)
                and _current_path_witness(item["assets"], asset)
            )
            for asset in item.get("assets", {}).values()
        )
    }


def _renewed_alias_matches_path(
    assets: JsonObject, asset: JsonObject, path: str | Path
) -> bool:
    """Admit a live alias only through its exact retained current-instance receipt."""
    probe = Path(path)
    if asset.get("library_path") != str(path) or not (
        probe.exists() or probe.is_symlink()
    ):
        return False
    current = _bound_label_current(assets, asset)
    return current is not None and native_source_matches_path(current, probe)


def _unanchored_native_alias(asset: JsonObject) -> bool:
    return bool(
        asset.get("legacy")
        and asset.get("source_path") == asset.get("library_path")
        and Path(asset.get("source_path") or "").is_symlink()
    )


def _has_unanchored_alias(items: JsonObject, probe: Path) -> bool:
    return any(
        _unanchored_native_alias(asset) and asset["source_path"] == str(probe)
        for item in items.values()
        for asset in item.get("assets", {}).values()
    )


def _has_contradictory_alias(items: JsonObject, probe: Path) -> bool:
    if not (probe.exists() or probe.is_symlink()):
        return False
    return any(
        asset.get("library_path") == str(probe)
        and asset.get("source_path") != str(probe)
        and Path(asset["source_path"]).resolve() != probe.resolve()
        for item in items.values()
        for asset in item.get("assets", {}).values()
    )


def native_alias_unverified(items: JsonObject, file: str | Path) -> bool:
    """Quarantine uncertain aliases unless one current bound owner proves them."""
    probe = Path(file)
    uncertain = _has_unanchored_alias(items, probe) or _has_contradictory_alias(
        items, probe
    )
    return uncertain and len(current_path_owners(items, probe, bound_only=True)) != 1


def _combined_path_continuity(item: JsonObject, context: JsonObject) -> bool:
    key = item["content_key"]
    if key in context.get("continuity", set()):
        return True
    assets = item.get("assets", {})
    return (
        context["snapshot"] is not None
        and key in context["owners"]
        and bool(assets)
        and all(asset.get("legacy") for asset in assets.values())
        and any(_current_path_witness(assets, asset) for asset in assets.values())
    )


def reconcile_combined_path(
    metadata: JsonObject, state: JsonObject, context: JsonObject
) -> JsonObject:
    """Reconcile proven relocation history and show groups after move validation."""
    items = state["items"]
    members = context.get("relocation_members", [])
    if members:
        metadata["show_provider_ids"] = dict(context["relocation_show_ids"])
        metadata = _reconcile_members(
            metadata, [items[key] for key in members], items, state["torrents"]
        )
        metadata["content_aliases"] = _combined_content_aliases(
            items[metadata["content_key"]]
        )
        metadata = _combined_metadata(metadata, context["source"])
    _canonical_show(metadata, items)
    return metadata


def native_path_refusal(error: Exception) -> bool:
    """Identify validation refusals that precede all native row mutations."""
    return str(error) in {
        "native_source_unverified",
        "combined_native_source_conflict",
        "combined_native_identity_conflict",
        "combined_asset_owner_conflict",
        "combined_asset_instance_unverified",
        "combined_asset_duplicate_conflict",
    }


def _missing_show_evidence(item: JsonObject) -> bool:
    return not show_ids(item) and normal(item.get("show_title", "")) in {
        "",
        "unknown show",
    }


def current_alias_precedes_history(
    items: JsonObject, path: str | Path, direct: set[str], retired: set[str]
) -> bool:
    """Prefer raw ownership, proved retargets, and exact structural split receipts."""
    retired = retired - direct
    if len(direct) != 1 or not retired:
        return True
    current = items[next(iter(direct))]
    if any(
        asset.get("source_path") == str(path)
        and _current_path_witness(current["assets"], asset)
        for asset in current["assets"].values()
    ):
        return True
    historical = [
        items[key]
        for key in retired
        if any(
            asset.get("library_path") == str(path)
            and native_source_matches_path(asset, path)
            for asset in items[key]["assets"].values()
        )
    ]
    if not historical:
        return Path(path).exists() or Path(path).is_symlink()
    return all(_structural_alias_split(current, item, path) for item in historical)


def _structural_alias_split(
    current: JsonObject, previous: JsonObject, path: str | Path
) -> bool:
    key = current["content_key"]
    if (
        current.get("media_type") != "series"
        or not current.get("ambiguous")
        or not key.startswith("file:")
        or content_ids({"content_key": key})
        or previous.get("media_type") != "series"
    ):
        return False
    for asset_key, asset in current["assets"].items():
        historical = previous["assets"].get("retired:" + asset_key, {})
        if not _split_alias_asset(key, asset, historical, path):
            continue
        source = asset["source_path"]
        isolated = _split_assets_isolated(current, source, historical)
        mixed = bool(content_ids(previous)) or _numbered_series_episode(previous)
        mixed = mixed or any(
            not native_source_matches_path(row, source)
            for row in previous["assets"].values()
        )
        if isolated and mixed:
            return True
    return False


def _split_alias_asset(
    key: str, asset: JsonObject, historical: JsonObject, path: str | Path
) -> bool:
    return bool(
        asset.get("owned_link")
        and asset.get("library_path") == str(path)
        and not (asset.get("superseded_by") or asset.get("superseded_asset_id"))
        and historical.get("superseded_by") == key
        and _retained_split_observation(asset, historical)
        and native_source_matches_path(asset, path)
    )


def _relocation_native_identity(
    choices: set[str],
    items: JsonObject,
    context: JsonObject,
    metadata: JsonObject,
) -> str | None:
    original = choices & context["previous_paths"].keys()
    if len(original) != 1:
        return None
    key = next(iter(original))
    destinations = choices - {key}
    if not all(
        _native_relocation_destination(items[other], items[key], context)
        for other in destinations
    ):
        return None
    members = [key, *sorted(destinations)]
    aliases = _show_aliases(metadata, [items[member] for member in members])
    if aliases is None:
        return None
    context["relocation_members"] = members
    context["relocation_show_ids"] = aliases
    return key


def _native_relocation_destination(
    item: JsonObject, original: JsonObject, context: JsonObject
) -> bool:
    assets = item.get("assets", {})
    if (
        item["content_key"] in context["mapped_keys"]
        or content_ids(item)
        or item.get("merged_histories")
        or not assets
    ):
        return False
    if not all(
        asset.get("legacy")
        and not (asset.get("superseded_by") or asset.get("superseded_asset_id"))
        and native_source_matches_path(asset, context["source"])
        for asset in assets.values()
    ):
        return False
    if not all(
        key.startswith("file:") and not content_ids({"content_key": key})
        for key in item.get("content_aliases", [])
    ):
        return False
    return _untyped_native_file(item) or (
        _evidence_compatible(original, item)
        and (_show_matches(original, item) or _missing_show_evidence(item))
    )


def native_path_labels(
    items: JsonObject,
    path: str | Path,
    source: str,
    context: JsonObject | None = None,
) -> set[str]:
    """Use recorded file labels only while their frozen source still has a witness."""
    labels = {str(path), source}
    for item in items.values():
        if (
            context is not None
            and context["snapshot"] is not None
            and not _combined_path_continuity(item, context)
        ):
            continue
        assets = item.get("assets", {})
        previous = (
            context["previous_paths"].get(item["content_key"], source)
            if context is not None
            else None
        )
        for asset in assets.values():
            label = asset.get("library_path")
            witness = _native_label_source(assets, asset, source, previous)
            if (
                label
                and witness is not None
                and native_source_matches_path(witness, source)
                and (
                    "native_label_binding" in asset
                    or native_source_matches_path(witness, label)
                )
            ):
                labels.add(label)
    return labels


def _combined_content_aliases(item: JsonObject) -> list[str]:
    return [
        alias
        for alias in item.get("content_aliases", [])
        if alias.startswith("file:") and not content_ids({"content_key": alias})
    ]


_retained_split_observation = _parsing.retained_split_observation


def _native_only_movie_alias(
    previous: JsonObject, current: JsonObject, path: str | Path
) -> bool:
    """Require the same present target and only native ownership of its alias."""
    if not Path(path).is_file():
        return False
    assets = current.get("assets", {})
    witnesses = [
        asset
        for asset in assets.values()
        if _current_path_witness(assets, asset)
        and native_source_matches_path(asset, path)
    ]
    if not witnesses or any(not asset.get("legacy") for asset in witnesses):
        return False
    if any(asset.get("library_path") != str(path) for asset in witnesses):
        return False
    sources = {asset["source_path"] for asset in witnesses}
    if len(sources) != 1:
        return False
    source = next(iter(sources))
    return any(
        asset.get("source_path") == source
        and asset.get("library_path") == str(path)
        and asset.get("superseded_by") == current["content_key"]
        and native_source_matches_path(asset, path)
        for asset in previous.get("assets", {}).values()
    )


def _native_movie_acknowledgement(
    items: JsonObject,
    path: str | Path,
    metadata: JsonObject,
    owner: tuple[str | None, bool],
    observation: JsonObject | None = None,
) -> tuple[str | None, bool]:
    """Let explicit returning movie identity supersede native-only alias evidence."""
    previous = items[owner[0]]
    incoming = (
        content_ids(metadata)
        if observation is None
        else provider_ids(observation.get("uniqueid"))
    )
    retained = content_ids(previous)
    if (
        previous.get("media_type") != "movies"
        or not retained
        or not _compatible_ids(incoming, retained)
    ):
        return owner
    direct = current_path_owners(items, path, bound_only=True)
    if len(direct) != 1:
        return owner
    current = items[next(iter(direct))]
    current_ids = content_ids(current)
    acknowledged = {**retained, **incoming}
    conflicting = any(
        acknowledged[name] != current_ids[name]
        for name in acknowledged.keys() & current_ids.keys()
    )
    if (
        current.get("media_type") != "movies"
        or not conflicting
        or not _native_only_movie_alias(previous, current, path)
    ):
        return owner
    if not incoming or _compatible_ids(incoming, current_ids):
        message = "combined_native_identity_conflict"
        raise ValueError(message)
    return previous["content_key"], False


def native_metadata_owner(
    state: JsonObject,
    path: str | Path,
    metadata: JsonObject,
    owner: tuple[str | None, bool],
    observation: JsonObject | None = None,
) -> tuple[str | None, bool]:
    """Admit explicit native acknowledgement without changing stale aliases."""
    previous, retired = owner
    if retired and previous is not None and metadata["media_type"] == "movies":
        owner = _native_movie_acknowledgement(
            state["items"], path, metadata, owner, observation
        )
        previous, retired = owner
    if (
        not retired
        or previous is None
        or metadata["media_type"] != "series"
        or _missing_show_evidence(metadata)
    ):
        return owner
    items = state["items"]
    direct = current_path_owners(items, path, bound_only=True)
    if len(direct) != 1:
        return owner
    key = next(iter(direct))
    current = items[key]
    if not _show_matches(metadata, current) or _show_matches(metadata, items[previous]):
        return owner
    assets = current.get("assets", {})
    sources = {
        asset["source_path"]
        for asset in assets.values()
        if _current_path_witness(assets, asset)
        and native_source_matches_path(asset, path)
    }
    if len(sources) != 1:
        return owner
    context = combined_path_context(items, next(iter(sources)))
    context["snapshot"] = None
    if current.get("ambiguous") and _isolated_native_path(current, context, metadata):
        return key, False
    return owner


def recorded_series_metadata(
    metadata: JsonObject, items: JsonObject, context: JsonObject
) -> JsonObject | None:
    """Recover a series type from admitted filename-fallback continuity."""
    if metadata["media_type"] == "series":
        return metadata
    candidates = [
        item
        for key, item in items.items()
        if key in context["owners"]
        and item.get("media_type") == "series"
        and item.get("ambiguous")
        and _combined_path_continuity(item, context)
        and _isolated_native_path(item, context, item)
    ]
    if not candidates and _untyped_path_fallback(items, context):
        return None
    if len(candidates) != 1:
        message = "combined_native_identity_conflict"
        raise ValueError(message)
    previous = candidates[0]
    metadata = {
        key: value
        for key, value in metadata.items()
        if key not in {"year", "automatic_select"}
    }
    return {
        **metadata,
        "media_type": "series",
        "show_key": previous["show_key"],
        "show_title": previous["show_title"],
        "show_provider_ids": dict(show_ids(previous)),
        "_filename_title": True,
    }


def _split_assets_isolated(
    current: JsonObject, source: str, historical: JsonObject
) -> bool:
    paths = _same_instance_paths(current, source) | {historical["source_path"]}
    return all(
        any(native_source_matches_path(row, value) for value in paths)
        for row in current["assets"].values()
    )


def _untyped_path_fallback(items: JsonObject, context: JsonObject) -> bool:
    """Delegate untyped movie input through its proven current movie owner."""
    if len(context["owners"]) != 1:
        return False
    item = items[next(iter(context["owners"]))]
    assets = item.get("assets", {})
    return (
        item.get("media_type") == "movies"
        and not show_ids(item)
        and _combined_path_continuity(item, context)
        and any(
            _legacy_movie_source(assets, asset, context["source"])
            for asset in assets.values()
        )
    )


def _recorded_label_witness(assets: JsonObject, asset: JsonObject) -> bool:
    """Separate a recorded label's original asset from present path ownership."""
    if "native_label_binding" in asset:
        return _bound_label_current(assets, asset) is not None
    if not _current_path_witness(assets, asset):
        return False
    replacement = asset.get("superseded_asset_id")
    current = assets[replacement] if replacement else asset
    if not replacement:
        return True
    witnesses = assets.values() if asset.get("legacy") else (asset,)
    return all(
        row.get("torrent_hash") == current.get("torrent_hash")
        and row.get("file_index") == current.get("file_index")
        and _retained_split_observation(current, row)
        for row in witnesses
        if not row.get("legacy")
        and native_source_matches_path(row, asset["source_path"])
    )


def _native_label_asset(
    state: JsonObject,
    item: JsonObject,
    file: str,
    instance: Callable[[JsonObject], JsonObject | None],
) -> tuple[str, JsonObject] | None:
    """Require one current mapped torrent asset and its validated incarnation."""
    if current_path_owners(state["items"], file) != {item["content_key"]}:
        return None
    candidates = [
        (key, asset)
        for key, asset in item.get("assets", {}).items()
        if not asset.get("legacy")
        and not key.startswith("retired:")
        and not (asset.get("superseded_by") or asset.get("superseded_asset_id"))
        and native_source_matches_path(asset, file)
    ]
    if len(candidates) != 1:
        return None
    key, asset = candidates[0]
    record = state["torrents"].get(asset["torrent_hash"], {})
    proof = instance(
        {
            "id": record.get("native_id"),
            "_daemon_epoch": record.get("daemon_epoch"),
            "addedDate": record.get("added_at"),
        }
    )
    mapped = record.get("file_keys", {}).get(str(asset["file_index"]))
    if (
        proof is None
        or asset.get("torrent_instance") != proof
        or canonical_key(state["items"], mapped) != item["content_key"]
        or key != f"{asset['torrent_hash']}:{asset['file_index']}"
        or not _split_assets_isolated(item, asset["source_path"], asset)
    ):
        return None
    return key, asset


def record_native_label(
    state: JsonObject,
    item: JsonObject,
    observation: JsonObject,
    instance: Callable[[JsonObject], JsonObject | None],
    *,
    pending: JsonObject | None = None,
) -> None:
    """Publish renewed aliases only after accepted, final native progress."""
    file, native = observation["file"], observation["native"]
    previous = _native_label_previous(state, item, observation, pending)
    if not observation["accepted"] or (
        previous["had_history"]
        and _positive_number(native["lastplayed"]) <= previous["lastplayed"]
    ):
        return
    if pending is not None:
        pending["pending"].append(
            (item["content_key"], {**observation, "previous": previous})
        )
        return
    if any(
        native[field] != item.get("progress", {}).get(field, 0)
        for field in ("position", "total", "playcount", "lastplayed")
    ):
        return
    owner = _native_label_asset(state, item, file, instance)
    if owner is None:
        return
    asset_key, current = owner
    source = current["source_path"]
    alias_key = (
        "legacy:"
        + hashlib.sha256(
            json.dumps([source, file], ensure_ascii=False).encode("utf-8")
        ).hexdigest()[:24]
    )
    asset = item["assets"].get(alias_key)
    if asset is not None and (
        asset.get("legacy") is not True
        or asset.get("source_path") != source
        or asset.get("library_path") != file
    ):
        return
    if asset is None:
        asset = native_file_asset(source, library_path=file)
        item["assets"][alias_key] = asset
    asset["superseded_asset_id"] = asset_key
    asset["native_label_binding"] = {
        "source_path": source,
        "library_path": file,
        "torrent_hash": current["torrent_hash"],
        "file_index": current["file_index"],
        "torrent_instance": dict(current["torrent_instance"]),
    }
    item.update(_combined_metadata(item, source))


_renewed_label_witness = _parsing.renewed_label_witness


def retired_alias_owners(items: JsonObject, path: str | Path) -> set[str]:
    """Identify retired generated aliases without resolving replacement bytes."""
    probe = Path(path)
    return {
        key
        for key, item in items.items()
        for asset in item["assets"].values()
        if (asset.get("superseded_by") or asset.get("superseded_asset_id"))
        and asset["library_path"] != asset["source_path"]
        and Path(asset["library_path"]) == probe
        and not (
            "native_label_binding" in asset
            and _recorded_label_witness(item["assets"], asset)
            and _current_path_witness(item["assets"], asset)
        )
    }


native_label_observation = _parsing.native_label_observation


def publish_native_labels(
    state: JsonObject,
    pending: JsonObject,
    instance: Callable[[JsonObject], JsonObject | None],
) -> None:
    """Resolve queued label evidence after the whole native batch and restoration."""
    for key, observation in pending["pending"]:
        item = state["items"].get(canonical_key(state["items"], key))
        if item is not None and item.get("media_type") == "series":
            record_native_label(state, item, observation, instance)
    for item in state["items"].values():
        _reconcile_bound_native_label(state, item, instance)


def _reconcile_bound_native_label(
    state: JsonObject,
    item: JsonObject,
    instance: Callable[[JsonObject], JsonObject | None],
) -> None:
    """Retain published label metadata only on its proven current mapped asset."""
    if item.get("media_type") != "series":
        return
    assets = item.get("assets", {})
    for asset in assets.values():
        current = _bound_label_current(assets, asset)
        if current is None:
            continue
        owner = _native_label_asset(state, item, current["source_path"], instance)
        if owner is not None and owner[1] is current:
            item.update(_combined_metadata(item, current["source_path"]))
            return


_bound_label_current = _parsing.bound_label_current


def _native_label_source(
    assets: JsonObject, asset: JsonObject, source: str, previous: str | None
) -> JsonObject | None:
    """Project a proven label only onto current or verified relocation sources."""
    if not _recorded_label_witness(assets, asset):
        return None
    if "native_label_binding" not in asset:
        return asset
    current = _bound_label_current(assets, asset)
    if current is None or (
        not native_source_matches_path(
            current, previous if previous is not None else source
        )
    ):
        return None
    return {**asset, "source_path": source}


def _legacy_movie_source(assets: JsonObject, asset: JsonObject, source: str) -> bool:
    """Keep movie fallback provenance through exact-instance recorded relocations."""
    if not asset.get("legacy") or asset.get("superseded_by"):
        return False
    current = assets.get(asset.get("superseded_asset_id"), asset)
    if (
        current.get("superseded_by")
        or current.get("superseded_asset_id")
        or not native_source_matches_path(current, source)
    ):
        return False
    return any(
        native_source_matches_path(asset, path)
        for path in _retained_movie_paths(current)
    )


native_label_batch = _parsing.native_label_batch


def _native_label_previous(
    state: JsonObject,
    item: JsonObject,
    observation: JsonObject,
    batch: JsonObject | None,
) -> JsonObject:
    """Use frozen batch history while preserving direct observation semantics."""
    if batch is None:
        return observation["previous"]
    retained = [
        lastplayed
        for key, file, lastplayed in batch["history"]
        if (file is None or file == observation["file"])
        and canonical_key(state["items"], key) == item["content_key"]
    ]
    return {
        "had_history": bool(retained),
        "lastplayed": max(retained, default=0),
    }


def retain_movie_path(
    state: JsonObject,
    metadata: JsonObject,
    snapshot: tuple[JsonObject, int, Path],
    authority: Any,
) -> None:
    """Retain proven movie identity when only relocated filename hints change."""
    if (
        metadata["media_type"] != "movies"
        or not metadata.get("_filename_title")
        or metadata.get("identity_basis") != "normalized_title"
        or content_ids(metadata)
    ):
        return
    items = state["items"]
    key = canonical_key(items, metadata["content_key"])
    item = items.get(key, {})
    if item.get("media_type") != "movies" or show_ids(item):
        return
    torrent, index, path = snapshot
    asset_key = str(torrent["hashString"]).lower() + ":" + str(index)
    asset = item.get("assets", {}).get(asset_key)
    if asset is None:
        return
    context = combined_path_context(items, str(path))
    authority.prepare_path_identity(state, context, snapshot=(torrent, index))
    if key not in context["owners"] or not _combined_path_continuity(item, context):
        return
    previous = context["previous_paths"].get(key, str(path))
    paths = _retained_movie_paths(asset) | {str(path)}
    if len(paths) <= 1 or not any(
        _legacy_movie_source(item["assets"], row, previous)
        for row in item["assets"].values()
    ):
        return
    metadata["title"] = item["title"]
    metadata["year"] = item.get("year", 0)


_retained_movie_paths = _parsing.retained_movie_paths


def resolve_native_path_metadata(
    metadata: JsonObject,
    path: str | Path,
    request: JsonObject,
    torrents: Any,
    combined_name: Callable[[str], bool],
) -> tuple[JsonObject, str]:
    """Resolve both ingress paths before retiring or moving any current asset."""
    state, batch = request["state"], request["pending"]
    items = state["items"]
    historical = _native_retired_history_only(
        metadata, path, request, torrents.asset_instance
    )
    if historical:
        batch = None
    bound = _guard_planned_native_alias(state, batch, path, torrents.asset_instance)
    rejected = _rejected_native_plan_item(state, batch, path)
    if rejected is not None:
        return file_history_metadata(str(path), rejected), bound["canonical_source"]
    filename_fallback = metadata.pop("_filename_type_fallback", False)
    retained, source, frozen = (
        (None, str(path), str(path))
        if historical
        else _native_bound_source(metadata, path, request, torrents, bound)
    )
    if (request["retired"] and retained is None) or (
        metadata["media_type"] != "series" and not filename_fallback
    ):
        _guard_planned_native_alias(state, batch, path, torrents.asset_instance)
        return request["resolve_identity"](metadata), frozen
    pending = _pending_native_path_labels(state, source, batch, torrents.asset_instance)
    relocated = _relocated_native_path_labels(
        items, source, request["snapshot"], torrents
    )
    labels = {
        value
        for value in native_path_labels(items, path, source)
        | pending
        | relocated
        | {frozen}
        if combined_name(Path(value).name)
    }
    if not labels:
        _guard_planned_native_alias(state, batch, path, torrents.asset_instance)
        return request["resolve_identity"](metadata), frozen
    context = combined_path_context(items, source)
    context["native_path"] = path
    context["alias_derived"] = request["snapshot"] is None and frozen not in labels
    torrents.prepare_path_identity(state, context, snapshot=request["snapshot"])
    observed = native_path_labels(items, path, source, context)
    if not labels & (observed | pending | {frozen}):
        return request["resolve_identity"](metadata), frozen
    recovered = recorded_series_metadata(metadata, items, context)
    if recovered is None:
        return request["resolve_identity"](metadata), frozen
    return _promote_native_path(state, recovered, context, batch, torrents), frozen


def _native_retired_history_only(
    metadata: JsonObject,
    path: str | Path,
    request: JsonObject,
    instance: Callable[[JsonObject], JsonObject | None],
) -> bool:
    """Keep a unique compatible retired alias independent of current asset claims."""
    if not request["retired"] or metadata["media_type"] != "series":
        return False
    items = request["state"]["items"]
    retained = items.get(canonical_key(items, metadata["content_key"]))
    return (
        retained is not None
        and retired_alias_owners(items, path) == {retained["content_key"]}
        and _parsing.native_retired_history_match(
            metadata, retained, path, request, previous_matches=_previous_matches
        )
        and _retired_native_label_source(request["state"], metadata, path, instance)
        is None
    )


def _retired_native_label_source(
    state: JsonObject,
    metadata: JsonObject,
    path: str | Path,
    instance: Callable[[JsonObject], JsonObject | None],
) -> str | None:
    """Route a retained accepted alias through its current isolated asset."""
    items = state["items"]
    item = items.get(canonical_key(items, metadata.get("content_key")), {})
    if item.get("media_type") != "series":
        return None
    sources = set()
    for asset in item.get("assets", {}).values():
        if asset.get("library_path") != str(path):
            continue
        current = _bound_label_current(item["assets"], asset)
        if current is None:
            continue
        owner = _native_label_asset(state, item, current["source_path"], instance)
        if owner is not None and owner[1] is current:
            sources.add(current["source_path"])
    if len(sources) != 1:
        return None
    source = next(iter(sources))
    context = combined_path_context(items, source)
    context["snapshot"] = None
    return source if _combined_show_compatible(metadata, item, context) else None


def _pending_native_path_labels(
    state: JsonObject,
    source: str,
    batch: JsonObject | None,
    instance: Callable[[JsonObject], JsonObject | None],
) -> set[str]:
    """Keep accepted batch labels source-local before final receipt publication."""
    labels = set()
    for key, observation in (batch or {}).get("pending", []):
        item = state["items"].get(canonical_key(state["items"], key))
        if item is None or not observation["accepted"]:
            continue
        if not any(
            not asset.get("legacy") and native_source_matches_path(asset, source)
            for asset in item.get("assets", {}).values()
        ):
            continue
        owner = _native_label_asset(state, item, observation["file"], instance)
        if owner is not None and native_source_matches_path(owner[1], source):
            labels.add(observation["file"])
    planned = _approved_native_plan(state, batch, source, instance)
    if planned is not None:
        labels.update(planned["approved"])
    return labels


def _relocated_native_path_labels(
    items: JsonObject,
    source: str,
    snapshot: tuple[JsonObject, int] | None,
    torrents: Any,
) -> set[str]:
    """Offer receipt labels for a move only through existing relocation proof."""
    if snapshot is None:
        return set()
    torrent, index = snapshot
    digest = str(torrent["hashString"]).lower()
    labels = set()
    for item in items.values():
        for asset in item.get("assets", {}).values():
            current = _bound_label_current(item["assets"], asset)
            if (
                current is not None
                and current.get("torrent_hash") == digest
                and current.get("file_index") == index
                and torrents.verified_asset_relocation(current, torrent, Path(source))
            ):
                labels.add(asset["library_path"])
    return labels


_native_plan_history = _parsing.native_plan_history


def _native_plan_owner(
    state: JsonObject,
    plan: JsonObject,
    instance: Callable[[JsonObject], JsonObject | None],
) -> JsonObject | None:
    """Revalidate the current mapped asset, source and exact incarnation."""
    if not _parsing.native_plan_target(plan, plan["source"]):
        return None
    record = state["torrents"].get(plan["torrent_hash"], {})
    key = canonical_key(
        state["items"], record.get("file_keys", {}).get(str(plan["file_index"]))
    )
    item = state["items"].get(key)
    owner = (
        _native_label_asset(state, item, plan["source"], instance)
        if item is not None
        else None
    )
    if (
        owner is None
        or owner[0] != plan["asset_key"]
        or owner[1].get("torrent_instance") != plan["torrent_instance"]
        or owner[1].get("source_path") != plan["source"]
    ):
        return None
    return item


def native_import_active(
    state: JsonObject,
    active: JsonObject | None,
    key: str,
    pending: JsonObject | None,
) -> bool:
    """Keep playing-source equivalence through a proven deferred promotion."""
    if not active:
        return False
    items = state["items"]
    current = canonical_key(items, active["key"])
    if current == key:
        return True
    for plan in (pending or {}).get("plans", {}).values():
        origin = canonical_key(items, plan["origin"])
        if key != plan["target"] or current != origin:
            continue
        owner = _native_plan_owner(state, plan, pending["instance"])
        if (
            owner is not None
            and owner["content_key"] in {origin, plan["target"]}
            and native_source_matches_path(
                owner["assets"][plan["asset_key"]], active.get("file", "")
            )
        ):
            return True
    return False


def _native_receipt_asset(
    state: JsonObject,
    item: JsonObject,
    file: str,
    instance: Callable[[JsonObject], JsonObject | None],
    *,
    owners: set[str],
) -> tuple[str, JsonObject] | None:
    """Bind a missing exact receipt path to its unique current mapped asset."""
    probe = Path(file)
    if (
        probe.exists()
        or probe.is_symlink()
        or (owners and owners != {item["content_key"]})
    ):
        return None
    matches = {}
    for row in item.get("assets", {}).values():
        if row.get("library_path") != file:
            continue
        current = _bound_label_current(item["assets"], row)
        if current is None:
            continue
        witness = _native_label_asset(state, item, current["source_path"], instance)
        if witness is not None and witness[1] is current:
            matches[witness[0]] = witness
    return next(iter(matches.values())) if len(matches) == 1 else None


def _native_plan_witness(
    state: JsonObject,
    file: str,
    instance: Callable[[JsonObject], JsonObject | None],
) -> tuple[JsonObject, tuple[str, JsonObject]] | None:
    """Discover one mapped owner without discarding a retained relocated receipt."""
    items = state["items"]
    owners = current_path_owners(items, file)
    if len(owners) > 1 or native_alias_unverified(items, file):
        return None
    probe = Path(file)
    if not owners and (probe.exists() or probe.is_symlink()):
        return None
    matches = []
    for key in owners or _parsing.native_receipt_keys(items, file):
        item = items[key]
        direct = _native_label_asset(state, item, file, instance) if owners else None
        found = direct or _native_receipt_asset(
            state, item, file, instance, owners=owners
        )
        if found is not None:
            matches.append((item, found))
    return matches[0] if len(matches) == 1 else None


def _native_label_plan(
    state: JsonObject, metadata: JsonObject, file: str, torrents: Any
) -> JsonObject | None:
    """Freeze a mapped alias before admitting or refusing its observed identity."""
    witness = _native_plan_witness(state, file, torrents.asset_instance)
    if witness is None:
        return None
    item, (asset_key, asset) = witness
    if file == asset["source_path"]:
        return None
    items = state["items"]
    continuing = {
        row["library_path"]
        for row in item["assets"].values()
        if _bound_label_current(item["assets"], row) is asset
    }
    if not _numbered_series_episode(item) and not continuing:
        return None
    source = asset["source_path"]
    canonical_source = str(Path(source).resolve())
    context = combined_path_context(items, source)
    torrents.prepare_path_identity(state, context, snapshot=None)
    conflict = not _combined_show_compatible(metadata, item, context)
    target = resolve_combined_path_metadata(
        item if conflict else metadata, items, context
    )
    previous = items.get(target["content_key"], item)
    probe = {**target, **_native_plan_history(previous), "assets": {}}
    return {
        "origin": item["content_key"],
        "target": target["content_key"],
        "source": source,
        "canonical_source": canonical_source,
        "library_path": asset.get("library_path"),
        "owned_link": copy.deepcopy(asset.get("owned_link")),
        "retained_sources": _retained_movie_paths(asset),
        "asset_key": asset_key,
        "torrent_hash": asset["torrent_hash"],
        "file_index": asset["file_index"],
        "torrent_instance": dict(asset["torrent_instance"]),
        "aliases": set(),
        "continuing": continuing,
        "files": set(),
        "approved": set(),
        "claims": set(),
        "refused": set(),
        "conflict": False,
        "probe": probe,
        "initial_history": _native_plan_history(previous),
        "initial_show_ids": show_ids(item),
        "target_existed": target["content_key"] in items,
        "context": context,
    }


def _native_plan_row_matches(
    state: JsonObject,
    owner: JsonObject,
    file: str,
    plan: JsonObject,
    *,
    instance: Callable[[JsonObject], JsonObject | None],
) -> bool:
    """Require one global receipt witness after the cheap membership check."""
    asset = owner["assets"][plan["asset_key"]]
    if native_source_matches_path(asset, file):
        return True
    if file not in plan["continuing"]:
        return False
    witness = _native_plan_witness(state, file, instance)
    return (
        witness is not None
        and witness[0]["content_key"] == owner["content_key"]
        and witness[1][0] == plan["asset_key"]
        and witness[1][1] is asset
        and _parsing.native_plan_target(plan, file)
    )


def _native_plan_rows(
    state: JsonObject,
    rows: list[JsonObject],
    plan: JsonObject,
    services: JsonObject,
    *,
    instance: Callable[[JsonObject], JsonObject | None],
) -> list[JsonObject]:
    """Refuse incompatible claims without poisoning an established source owner."""
    owner = dict(state["items"][plan["origin"]])
    anchor = show_ids(owner)
    owner["show_provider_ids"] = anchor or show_ids(plan["probe"])
    selected = []
    for row in rows:
        file = row.get("file")
        if not isinstance(file, str):
            continue
        if not _native_plan_row_matches(state, owner, file, plan, instance=instance):
            continue
        plan["files"].add(file)
        if file != plan["source"] and services["combined_name"](Path(file).name):
            plan["aliases"].add(file)
        if _native_plan_row(plan, owner, row, services, anchored=bool(anchor)):
            selected.append(row)
    return [] if plan["conflict"] else selected


def _native_plan_candidates(
    state: JsonObject,
    rows: list[JsonObject],
    batch: JsonObject,
    plan: JsonObject,
    services: JsonObject,
) -> tuple[list[JsonObject], list[JsonObject]]:
    """Assess each identity against the immutable initial history and edit state."""
    candidates = _parsing.native_label_candidate_batch(batch, plan)
    previous_edits = dict(services["edits"])
    try:
        for row in rows:
            probe = copy.deepcopy(plan["probe"])
            metadata, native = services["metadata"](row), services["native"](row)
            observation = {
                "file": row["file"],
                "native_key": _parsing.native_key(row, "series"),
                "previous": native_label_observation(probe, row["file"]),
                "native": native,
                "show_ids": show_ids(metadata),
                "claim": _parsing.native_row_claim(row, metadata, native),
                "reset_rank": _parsing.native_row_reset(row, probe, native),
            }
            candidates["evidence"].append(copy.deepcopy(observation))
            if row["file"] not in plan["aliases"]:
                continue
            services["edits"].clear()
            _restored, observation["accepted"] = services["apply"](
                row, "series", probe, native, restore=False
            )
            if _parsing.native_label_continuation(plan, row["file"], native):
                candidates["pending"].append((probe["content_key"], observation))
            else:
                record_native_label(
                    state, probe, observation, batch["instance"], pending=candidates
                )
    finally:
        services["edits"].clear()
        services["edits"].update(previous_edits)
    return (
        [observation for _key, observation in candidates["pending"]],
        candidates["evidence"],
    )


def _arbitrate_native_plan(
    state: JsonObject,
    rows: list[JsonObject],
    batch: JsonObject,
    plan: JsonObject,
    services: JsonObject,
) -> None:
    """Settle batch progress separately from immutable identity eligibility."""
    observations, evidence = _native_plan_candidates(state, rows, batch, plan, services)
    probe = copy.deepcopy(plan["probe"])
    for row in rows:
        services["apply"](row, "series", probe, services["native"](row), restore=False)
    approved, conflict = _parsing.native_label_approval(
        observations,
        probe.get("progress", {}),
        reset_rank=services["edits"].get(plan["target"], (False, 0))[0],
        duplicate_evidence=evidence,
    )
    plan["conflict"] |= conflict
    plan["approved"] = {observation["file"] for observation in approved}
    plan["claims"] = {observation["claim"] for observation in approved}
    plan["refused"].update(_parsing.native_label_refusals(rows, approved, services))


def prepare_native_label_plans(
    state: JsonObject,
    rows: list[JsonObject],
    batch: JsonObject,
    torrents: Any,
    services: JsonObject,
) -> None:
    """Settle tentative labels before any ordinary identity or asset mutation."""
    plans: dict[str, JsonObject] = {}
    for row in rows:
        file = row.get("file")
        if not isinstance(file, str) or not services["combined_name"](Path(file).name):
            continue
        try:
            plan = _native_label_plan(state, services["metadata"](row), file, torrents)
        except (ValueError, torrents.MediaError) as error:
            if native_path_refusal(error):
                continue
            raise
        if plan is not None:
            settled = plans.setdefault(plan["source"], plan)
            settled["aliases"].add(file)
            settled["files"].add(file)
            settled["conflict"] |= plan["conflict"]
    batch["instance"] = torrents.asset_instance
    batch["plans"] = plans
    previous = dict(services["edits"])
    try:
        for plan in plans.values():
            services["edits"].clear()
            _arbitrate_native_plan(
                state,
                _native_plan_rows(
                    state, rows, plan, services, instance=torrents.asset_instance
                ),
                batch,
                plan,
                services,
            )
    finally:
        services["edits"].clear()
        services["edits"].update(previous)


def _rejected_native_plan_item(
    state: JsonObject, pending: JsonObject | None, file: str | Path
) -> JsonObject | None:
    """Keep a progress-only rejection as history of its original ordinary owner."""
    for plan in (pending or {}).get("plans", {}).values():
        if (
            str(file) in plan["aliases"]
            and not plan["approved"]
            and not plan["conflict"]
        ):
            if not _parsing.native_plan_target(plan, file):
                return None
            return state["items"].get(canonical_key(state["items"], plan["origin"]))
    return None


def _approved_native_plan(
    state: JsonObject,
    pending: JsonObject | None,
    source: str,
    instance: Callable[[JsonObject], JsonObject | None],
) -> JsonObject | None:
    """Require the same source proof for an already settled label."""
    plan = _parsing.native_source_plan(pending, source)
    if plan is None or plan["conflict"] or not plan["approved"]:
        return None
    if _native_plan_owner(state, plan, instance) is None:
        return None
    return plan


def _begin_native_plan(
    state: JsonObject, pending: JsonObject | None, source: str, torrents: Any
) -> JsonObject | None:
    """Validate the initial file history before the first authorized promotion."""
    plan = _approved_native_plan(state, pending, source, torrents.asset_instance)
    if plan is None or plan.get("started"):
        return plan
    target = state["items"].get(plan["target"])
    previous = target or state["items"][plan["origin"]]
    if _native_plan_history(previous) != plan["initial_history"]:
        message = "combined_native_identity_conflict"
        raise ValueError(message)
    plan["started"] = True
    return plan


def native_import_item(
    state: JsonObject,
    metadata: JsonObject,
    paths: tuple[str, str],
    owner: tuple[str | None, bool],
    pending: JsonObject | None,
) -> JsonObject:
    """Apply resolved ordinary identity and retain only admitted alias evidence."""
    native_file, file = paths
    existing_key, retired_alias = owner
    key = metadata["content_key"]
    planned_alias = any(
        file in plan["approved"] for plan in (pending or {}).get("plans", {}).values()
    )
    if not retired_alias:
        reconcile_native_path(
            state["items"], native_file if planned_alias else file, key
        )
    item = state["items"].setdefault(key, {**metadata, "assets": {}, "progress": {}})
    item.update(metadata)
    if key != existing_key and not retired_alias and not planned_alias:
        asset = native_file_asset(native_file, library_path=file)
        digest = hashlib.sha256(native_file.encode()).hexdigest()[:24]
        item["assets"].setdefault("legacy:" + digest, asset)
    return item


def restore_native_rows(
    state: JsonObject,
    rows: list[tuple[str, JsonObject, str | None]],
    native: Callable[[JsonObject], JsonObject],
    apply: Callable[..., tuple[bool, bool]],
) -> int:
    """Restore only the identity selected by the actual native import pass."""
    restored = 0
    for kind, row, resolved in rows:
        key = canonical_key(state["items"], resolved)
        if key in state["items"]:
            row_restored, _ = apply(
                row,
                kind,
                state["items"][key],
                native(row),
                restore=True,
            )
            restored += row_restored
    return restored


def native_planned_owner(
    state: JsonObject,
    path: str,
    owner: tuple[str | None, bool],
    pending: JsonObject | None,
) -> tuple[str | None, bool]:
    """Keep retained ownership subject to the existing metadata acknowledgement."""
    if (
        owner[1]
        and owner[0] is not None
        and any(
            path in plan["files"]
            and (pending or {}).get("observation") in plan["refused"]
            for plan in (pending or {}).get("plans", {}).values()
        )
    ):
        return owner
    rejected = _rejected_native_plan_item(state, pending, path)
    if rejected is not None:
        return rejected["content_key"], True
    for plan in (pending or {}).get("plans", {}).values():
        if path not in plan["approved"]:
            continue
        current = _native_plan_owner(state, plan, pending["instance"])
        if current is not None:
            return current["content_key"], False
    return owner


def prune_native_observations(
    items: JsonObject, batches: Any, native_key: Callable[[JsonObject, str], str]
) -> None:
    """Drop stale row IDs while preserving exact-file historical observations."""
    seen = {
        native_key(row, kind): row.get("file") for kind, rows in batches for row in rows
    }
    for item in items.values():
        if "native_observations" in item:
            item["native_observations"] = {
                key: value
                for key, value in item["native_observations"].items()
                if key.startswith("file:") or seen.get(key) == value["file"]
            }


def _promote_native_path(
    state: JsonObject,
    recovered: JsonObject,
    context: JsonObject,
    pending: JsonObject | None,
    torrents: Any,
) -> JsonObject:
    """Apply the existing guarded transfer only for admitted file evidence."""
    source, items = context["source"], state["items"]
    plan = _begin_native_plan(state, pending, source, torrents)
    metadata = resolve_combined_path_metadata(recovered, items, context)
    unproven = context["alias_derived"] and any(
        _numbered_series_episode(items[key])
        and not _split_assets_isolated(items[key], source, {"source_path": source})
        for key in context["owners"]
    )
    if unproven or (plan is not None and metadata["content_key"] != plan["target"]):
        message = "combined_native_identity_conflict"
        raise ValueError(message)
    _guard_planned_native_alias(
        state, pending, context["native_path"], torrents.asset_instance
    )
    torrents.transfer_path_identity(state, metadata, context)
    if (
        plan is not None
        and not plan["target_existed"]
        and not plan.get("history_installed")
    ):
        state["items"][plan["target"]].update(copy.deepcopy(plan["initial_history"]))
        plan["history_installed"] = True
    return reconcile_combined_path(metadata, state, context)


def _guard_planned_native_alias(
    state: JsonObject,
    pending: JsonObject | None,
    path: str | Path,
    instance: Callable[[JsonObject], JsonObject | None],
) -> JsonObject | None:
    """Keep source proof and exact alias admission bound until the final transfer."""
    for plan in (pending or {}).get("plans", {}).values():
        if str(path) not in plan["files"]:
            continue
        refused = (
            not _parsing.native_plan_target(plan, path)
            or (pending or {}).get("observation") in plan["refused"]
        )
        if str(path) in plan["aliases"]:
            refused |= plan["conflict"] or bool(
                plan["approved"]
                and (
                    (pending or {}).get("observation") not in plan["claims"]
                    or _approved_native_plan(state, pending, plan["source"], instance)
                    is None
                )
            )
        if refused:
            message = "combined_native_identity_conflict"
            raise ValueError(message)
        return plan
    return None


def sync_native_metadata(
    catalog: Any, rows: list[tuple[str, JsonObject, str | None]]
) -> None:
    """Write NFO once per final canonical item, after native label publication."""
    keys = {
        canonical_key(catalog.state["items"], key)
        for _kind, _row, key in rows
        if key is not None
    }
    for key in keys:
        if key in catalog.state["items"]:
            catalog.update_progress(key, {})


def _native_bound_source(
    metadata: JsonObject,
    path: str | Path,
    request: JsonObject,
    torrents: Any,
    bound: JsonObject | None,
) -> tuple[str | None, str, str]:
    """Keep the checked lexical provenance and canonical target through resolution."""
    retained = (
        _retired_native_label_source(
            request["state"], metadata, path, torrents.asset_instance
        )
        if request["retired"]
        else None
    )
    source = retained or (
        str(path)
        if request["retired"]
        else native_path_source(request["state"]["items"], path)
    )
    if bound is not None:
        return retained, bound["source"], bound["canonical_source"]
    return retained, source, source


def _native_plan_row(
    plan: JsonObject,
    owner: JsonObject,
    row: JsonObject,
    services: JsonObject,
    *,
    anchored: bool,
) -> bool:
    """Separate one anchored refusal from a contradiction on a providerless source."""
    observed = services["metadata"](row)
    if _combined_show_compatible(observed, owner, plan["context"]):
        if not anchored:
            owner["show_provider_ids"].update(show_ids(observed))
        return True
    if anchored:
        claim = _parsing.native_row_claim(row, observed, services["native"](row))
        plan["refused"].add(claim)
    else:
        plan["conflict"] = True
    return False
