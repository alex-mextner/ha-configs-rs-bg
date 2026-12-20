"""Bounded parsing of media metadata, without service actions."""

from __future__ import annotations

import copy
import hashlib
import json
import math
import re
import unicodedata
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from xml.parsers import expat

if TYPE_CHECKING:
    from collections.abc import Callable

JsonObject = dict[str, Any]
PROVIDERS = ("tmdb", "tvdb", "imdb", "web")

MAX_JSON_RESPONSE_BYTES = 8 * 1024 * 1024
MAX_METAINFO_DEPTH = 40
MAX_NFO_DEPTH = 32
SHA256_HEX_LENGTH = 64
MAX_COMPONENT_BYTES = 255
MAX_PUBLIC_URL_LENGTH = 2048


def safe_source_url(value: Any) -> str:
    """Retain public topic IDs, never tracker passkeys, userinfo or fragments."""
    if not isinstance(value, str) or len(value) > MAX_PUBLIC_URL_LENGTH:
        return ""
    try:
        parsed = urlsplit(value)
        if parsed.scheme not in {"https", "http"} or not parsed.hostname:
            return ""
        query = urlencode(
            [
                (key, val)
                for key, val in parse_qsl(parsed.query)
                if key in {"t", "id", "page"} and val.isdigit()
            ]
        )
        return urlunsplit((parsed.scheme, parsed.hostname, parsed.path, query, ""))
    except ValueError:
        return ""


def annotate_download_sources(
    sources: JsonObject, download_source: JsonObject | None
) -> None:
    """Attach bounded web provenance to verified local files before ingestion."""
    if download_source is None:
        return
    for source in sources.values():
        source.update(
            {
                "source_name": str(download_source.get("extractor") or "Онлайн-видео")[:80],
                "source_url": safe_source_url(download_source.get("url")),
                "title": str(download_source.get("title") or "")[:300],
            }
        )


def read_json_response(response: Any) -> Any:
    """Read one complete JSON response within a fixed memory limit."""
    encoded = response.read(MAX_JSON_RESPONSE_BYTES + 1)
    if len(encoded) > MAX_JSON_RESPONSE_BYTES:
        message = "kodi_rpc_response_too_large"
        raise ValueError(message)
    body = encoded.decode("utf-8", "replace")
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        return body


def seconds(value: Any, number: Callable[[Any], int]) -> float:
    """Convert Kodi's clock fields without losing its millisecond component."""
    if not isinstance(value, dict):
        return 0
    return (
        sum(
            number(value.get(key)) * factor
            for key, factor in (("hours", 3600), ("minutes", 60), ("seconds", 1))
        )
        + number(value.get("milliseconds")) / 1000
    )


def resume_options(selected: dict[str, Any]) -> bool | dict[str, int]:
    """Serialize catalogue progress into the matching Kodi resume option."""
    if "position" not in selected["resume"]:
        return True
    position = float(selected["resume"].get("position") or 0)
    resume = True
    if position >= 0:
        seconds = int(position)
        resume = {
            "hours": seconds // 3600,
            "minutes": seconds % 3600 // 60,
            "seconds": seconds % 60,
            "milliseconds": int(position % 1 * 1000),
        }
    return resume


def bounded_component(
    stem: str, ending: str = "", *, max_bytes: int = MAX_COMPONENT_BYTES
) -> str:
    """Limit a UTF-8 component without cutting its immutable suffix or a codepoint."""
    budget = max_bytes - len(ending.encode("utf-8"))
    if budget < 1:
        message = "media_filename_suffix_too_long"
        raise ValueError(message)
    prefix = stem.encode("utf-8")[:budget].decode("utf-8", errors="ignore")
    return prefix + ending


def media_filename(source: Path, digest: str, index: int) -> str:
    """Reserve enough component space for both the video and its NFO sidecar."""
    ending = f" [{digest[:8]}-{index:04d}]" + source.suffix
    extra_sidecar_bytes = max(0, len(b".nfo") - len(source.suffix.encode("utf-8")))
    return bounded_component(
        source.stem, ending, max_bytes=MAX_COMPONENT_BYTES - extra_sidecar_bytes
    )


def metadata_bytes(node: ET.Element | None) -> bytes:
    """Compare descriptive metadata independently of viewing progress."""
    if node is None:
        return b""
    clone = copy.deepcopy(node)
    for tag in ("resume", "playcount", "lastplayed"):
        for child in clone.findall(tag):
            clone.remove(child)
    return ET.tostring(clone)


def put(root: ET.Element, name: str, text: object) -> None:
    """Set one scalar NFO element without discarding unrelated metadata."""
    node = root.find(name)
    if node is None:
        node = ET.SubElement(root, name)
    node.text = xml_scalar(text)


def nfo_progress(root: ET.Element, progress: dict[str, Any]) -> None:
    """Write progress using the same local wall time as Kodi's native restore."""
    put(root, "playcount", progress.get("playcount", 0))
    if progress.get("lastplayed"):
        lastplayed = datetime.fromtimestamp(progress["lastplayed"], UTC).astimezone()
        put(root, "lastplayed", lastplayed.strftime("%Y-%m-%d %H:%M:%S"))
    elif "lastplayed" in progress:
        for node in root.findall("lastplayed"):
            root.remove(node)
    resume = root.find("resume")
    if resume is None:
        resume = ET.SubElement(root, "resume")
    for name in ("position", "total"):
        put(resume, name, progress.get(name, 0))


def parse_nfo(data: bytes) -> ET.Element:
    """Parse a bounded NFO tree while rejecting DTD and entity declarations."""
    if len(data) > 1024 * 1024:
        message = "nfo_too_large"
        raise ValueError(message)
    builder = ET.TreeBuilder()
    parser = expat.ParserCreate()

    def reject_declaration(*_args: Any) -> None:
        message = "nfo_declarations_forbidden"
        raise ValueError(message)

    depth = 0

    def start_element(name: str, attributes: dict[str, str]) -> None:
        nonlocal depth
        depth += 1
        if depth > MAX_NFO_DEPTH:
            message = "nfo_too_deep"
            raise ValueError(message)
        builder.start(name, attributes)

    def end_element(name: str) -> None:
        nonlocal depth
        builder.end(name)
        depth -= 1

    parser.StartElementHandler = start_element
    parser.EndElementHandler = end_element
    parser.CharacterDataHandler = builder.data
    parser.StartDoctypeDeclHandler = reject_declaration
    parser.EntityDeclHandler = reject_declaration
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    complete_document = True
    parser.Parse(data, complete_document)
    return builder.close()


def read_nfo(path: Path) -> ET.Element | None:
    """Read an optional bounded NFO sidecar, ignoring malformed input."""
    try:
        if path.is_file() and path.stat().st_size <= 1024 * 1024:
            return parse_nfo(path.read_bytes())
    except (OSError, ET.ParseError, ValueError, LookupError, expat.ExpatError):
        pass
    return None


FILENAME_EPISODE_RANGE = re.compile(
    r"(?i)(?:^|[ ._\-\[(])(?:s\d{1,2}[ ._\-]*e\d{1,3}|\d{1,2}x\d{1,3})"
    r"(?:(?:[ ._]*[-+&\u2013\u2014][ ._]*(?:(?:s\d{1,2})?e|\d{1,2}x)?|[ ._]*e)"
    r"\d{1,3})+(?=$|[ ._\-\])])"
)


def multiple_filename_episodes(name: str, episode_pattern: re.Pattern[str]) -> bool:
    """Reject combined episodes before any containing-folder fallback can apply."""
    identities = {
        (int(match[1] or match[3]), int(match[2] or match[4]))
        for match in episode_pattern.finditer(name)
    }
    return len(identities) > 1 or bool(FILENAME_EPISODE_RANGE.search(name))


def _episode_from_context(
    filename: Path,
    context: re.Match[str] | None,
    *,
    season: re.Match[str] | None,
    ranged: bool,
) -> tuple[int, int] | None:
    """Resolve a numbered filename or a single-episode containing folder."""
    if context and not ranged:
        return int(context[1] or context[3]), int(context[2] or context[4])
    numbered = re.match(r"^(\d{1,3})(?:[ ._\-]|$)", filename.stem)
    if numbered and (season or ranged):
        season_number = season[1] if season else context[1] or context[3]
        return int(season_number), int(numbered[1])
    return None


def _one_context_season(name: str, episode_pattern: re.Pattern[str]) -> bool:
    """Require a single explicit season before using a pack child's number."""
    seasons = {int(match[1] or match[3]) for match in episode_pattern.finditer(name)}
    return len(seasons) == 1


def episode_number(
    relative: str,
    torrent_name: str,
    *,
    episode_pattern: re.Pattern[str],
    season_pattern: re.Pattern[str],
) -> tuple[int, int] | None:
    """Read an individual episode number without inheriting a pack range's start."""
    filename = Path(relative)
    if multiple_filename_episodes(filename.name, episode_pattern):
        return None
    match = episode_pattern.search(filename.name)
    if match:
        return int(match[1] or match[3]), int(match[2] or match[4])
    context, season = _nearest_numbering_context(
        filename, torrent_name, episode_pattern, season_pattern
    )
    combined = context is not None and multiple_filename_episodes(
        context.string, episode_pattern
    )
    if combined and not _one_context_season(context.string, episode_pattern):
        return None
    ranged = context and re.match(
        r"[ ._]*[-\u2013\u2014][ ._]*"
        r"(?:(?:s(?P<season>\d{1,2}))?e|(?P<alternate>\d{1,2})x)?"
        r"\d{1,3}(?=$|[ ._\-\])])",
        context.string[context.end() :],
        re.IGNORECASE,
    )
    if ranged:
        final_season = ranged["season"] or ranged["alternate"]
        if (
            final_season
            and int(final_season) != int(context[1] or context[3])
            and season is None
        ):
            return None
    return _episode_from_context(
        filename, context, season=season, ranged=bool(ranged) or combined
    )


def nfo_ids(root: Any, providers: tuple[str, ...]) -> dict[str, str]:
    """Read recognized provider identities from a local XML sidecar."""
    if root is None:
        return {}
    return {
        node.get("type"): (node.text or "").strip()
        for node in root.findall("uniqueid")
        if node.get("type") in providers and (node.text or "").strip()
    }


def nfo_text(root: Any, tag: str, default: str = "") -> str:
    """Read an optional NFO scalar while preserving an explicit fallback."""
    value = root.findtext(tag, "") if root is not None else ""
    return value.strip() or default


def read_show_nfo(path: Path, download_dir: Any) -> ET.Element | None:
    """Find the nearest show sidecar without leaving the download directory."""
    for parent in list(path.parents)[:4]:
        if not within(parent, download_dir):
            break
        found = read_nfo(parent / "tvshow.nfo")
        if found is not None:
            return found
    return None


class _MetainfoReader:
    """Bounded bencode validation, retaining only the original info byte span."""

    def __init__(self, data: bytes) -> None:
        """Retain bounded metainfo bytes for validation."""
        self.data = data
        self.info = None

    def _integer(self, index: int) -> tuple[int, Any]:
        end = self.data.index(b"e", index + 1)
        if not re.fullmatch(rb"-?(?:0|[1-9][0-9]{0,30})", self.data[index + 1 : end]):
            msg = "invalid_integer"
            raise ValueError(msg)
        return end + 1, None

    def _string(self, index: int) -> tuple[int, Any]:
        colon = self.data.index(b":", index)
        number = self.data[index:colon]
        if not re.fullmatch(rb"(?:0|[1-9][0-9]{0,8})", number):
            msg = "invalid_string_length"
            raise ValueError(msg)
        end = colon + 1 + int(number)
        if end > len(self.data):
            msg = "incomplete_string"
            raise ValueError(msg)
        return end, self.data[colon + 1 : end]

    def _sequence(self, index: int, depth: int) -> tuple[int, Any]:
        cursor = index + 1
        while cursor < len(self.data) and self.data[cursor : cursor + 1] != b"e":
            cursor, _ = self.parse(cursor, depth + 1)
        if cursor >= len(self.data):
            msg = "incomplete_metainfo"
            raise ValueError(msg)
        return cursor + 1, None

    def _dictionary(self, index: int, depth: int) -> tuple[int, Any]:
        cursor, keys = index + 1, set()
        while cursor < len(self.data) and self.data[cursor : cursor + 1] != b"e":
            cursor, key = self._string(cursor)
            if key in keys:
                msg = "duplicate_dictionary_key"
                raise ValueError(msg)
            keys.add(key)
            start = cursor
            cursor, _ = self.parse(cursor, depth + 1)
            if depth == 0 and key == b"info":
                self._capture_info(start, cursor)
        if cursor >= len(self.data):
            msg = "incomplete_metainfo"
            raise ValueError(msg)
        return cursor + 1, None

    def _capture_info(self, start: int, end: int) -> None:
        if self.data[start : start + 1] != b"d":
            msg = "invalid_info"
            raise ValueError(msg)
        self.info = self.data[start:end]

    def parse(self, index: int, depth: int = 0) -> tuple[int, Any]:
        """Decode one bencode value and retain the original info span."""
        if depth > MAX_METAINFO_DEPTH or index >= len(self.data):
            msg = "invalid_metainfo"
            raise ValueError(msg)
        token = self.data[index : index + 1]
        if token == b"i":
            return self._integer(index)
        if token == b"d":
            return self._dictionary(index, depth)
        if token == b"l":
            return self._sequence(index, depth)
        return self._string(index)


def metainfo_matches(data: bytes, digest: str) -> Any:
    """Validate bounded bencoding and the exact original info dictionary hash."""
    reader = _MetainfoReader(data)
    try:
        if (
            not data.startswith(b"d")
            or reader.parse(0)[0] != len(data)
            or reader.info is None
        ):
            return False
        hasher = hashlib.sha256 if len(digest) == SHA256_HEX_LENGTH else hashlib.sha1
        return hasher(reader.info, usedforsecurity=False).hexdigest() == digest
    except (ValueError, IndexError):
        return False


def valid_metainfo_file(path: Path, digest: str) -> bool:
    """Check a local torrent file against its exact original info hash."""
    try:
        return (
            path.is_file()
            and 0 < path.stat().st_size <= 16 * 1024 * 1024
            and metainfo_matches(path.read_bytes(), digest)
        )
    except OSError:
        return False


def within(path: Path, parent: Path) -> bool:
    """Return whether a resolved local path stays within its parent."""
    try:
        return path.resolve().is_relative_to(parent.resolve())
    except (OSError, RuntimeError):
        return False


def existing_parent(directory: str | Path) -> Path:
    """Find an existing path on the target filesystem without creating downloads."""
    path = Path(directory).resolve()
    while not path.exists() and path.parent != path:
        path = path.parent
    return path


def filesystem(directory: str) -> int:
    """Identify the filesystem of a directory or its nearest existing parent."""
    return existing_parent(directory).stat().st_dev


def _nfo_provider_ids(
    identifiers: dict[str, Any], providers: tuple[str, ...], canonical: str
) -> dict[str, str]:
    """Retain supported identity evidence with the catalogue's provider priority."""
    values = {
        name: str(identifiers[name]).strip()
        for name in providers
        if isinstance(identifiers.get(name), (str, int))
        and str(identifiers[name]).strip()
    }
    provider, _, identifier = canonical.partition(":")
    if provider in providers and identifier:
        values.setdefault(provider, identifier)
    return values


def sync_uniqueids(
    root: ET.Element,
    identifiers: dict[str, Any],
    providers: tuple[str, ...],
    *,
    fallback: str,
    canonical: str = "",
) -> None:
    """Update owned identity tags while preserving unrelated NFO descriptions."""
    aliases = _nfo_provider_ids(identifiers, providers, canonical) or {"ha": fallback}
    current = list(root)
    identity_nodes = [node for node in current if node.tag in {"id", "uniqueid"}]
    offset = current.index(identity_nodes[0]) if identity_nodes else len(current)
    for node in identity_nodes:
        if node.tag == "id" or node.get("type") in (*providers, "ha"):
            root.remove(node)
        else:
            node.set("default", "false")
    preferred = canonical.partition(":")[0]
    if preferred not in aliases:
        preferred = next(iter(aliases))
    for index, (provider, identifier) in enumerate(aliases.items()):
        node = ET.Element(
            "uniqueid",
            {"type": provider, "default": "true" if provider == preferred else "false"},
        )
        node.text = xml_scalar(identifier)
        root.insert(offset + index, node)


def show_nfo_bytes(
    item: dict[str, Any],
    providers: tuple[str, ...],
    existing: ET.Element | None = None,
) -> bytes:
    """Refresh a generated show's title and all current provider identities."""
    show = (
        existing
        if existing is not None and existing.tag == "tvshow"
        else ET.Element("tvshow")
    )
    put(show, "title", item["show_title"])
    sync_uniqueids(
        show,
        item.get("show_provider_ids") or {},
        providers,
        fallback=item["show_key"],
        canonical=item["show_key"],
    )
    return ET.tostring(show, encoding="utf-8", xml_declaration=True)


def played_at(value: Any) -> float:
    """Parse Kodi local wall time or an explicitly offset timestamp."""
    try:
        return datetime.fromisoformat(str(value)).timestamp()
    except (ValueError, TypeError):
        return 0


def _nearest_numbering_context(
    filename: Path,
    torrent_name: str,
    episode_pattern: re.Pattern[str],
    season_pattern: re.Pattern[str],
) -> tuple[re.Match[str] | None, re.Match[str] | None]:
    """Use the nearest episode or season folder before the release name."""
    components = [parent.name for parent in filename.parents]
    components.append(torrent_name)
    for component in components:
        context = episode_pattern.search(component)
        if context:
            return context, None
        if season_pattern.search(component):
            return None, _single_season(component, season_pattern)
    return None, None


def _single_season(
    component: str, season_pattern: re.Pattern[str]
) -> re.Match[str] | None:
    """Reject ranges or competing season labels in one directory component."""
    matches = list(season_pattern.finditer(component))
    if len(matches) != 1:
        return None
    match = matches[0]
    tail = component[match.end() :]
    ranged = re.match(
        r"[ ._]*[-\u2013\u2014][ ._]*(?:s(?:eason)?|сезон)?[ ._]*\d{1,2}(?!\d)",
        tail,
        re.IGNORECASE,
    )
    return None if ranged else match


def xml_scalar(value: object) -> str:
    """Preserve XML 1.0 text while removing forbidden controls and surrogates."""
    return XML_FORBIDDEN.sub("", str(value))


XML_FORBIDDEN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")


def local_context(
    path: Path, kind: str, *, season_pattern: re.Pattern[str]
) -> tuple[Path, str, str]:
    """Use a whole season label without discarding a show's release directory."""
    if kind != "series":
        return path.parent, path.name, path.stem
    season = next(
        (
            parent
            for parent in list(path.parents)[:4]
            if season_pattern.fullmatch(parent.name.strip())
        ),
        None,
    )
    show = season.parent if season else path.parent
    base = show.parent
    return base, str(path.relative_to(base)), show.name


LEGACY_TITLE_PREFIX_MIN = 3


def sanitize_path_part(value: str, fallback: str) -> str:
    """Normalize a legacy library name to one bounded filesystem component."""
    text = re.sub(r"[._]+", " ", value).strip()
    text = re.sub(r"[/:\\\0]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" .")
    return (text or fallback)[:120].strip(" .") or fallback


def clean_media_title(value: str, fallback: str, cut_pattern: re.Pattern[str]) -> str:
    """Clean a legacy media title with its caller-selected release pattern."""
    text = Path(value).stem if "/" in value else value
    text = re.sub(r"[._]+", " ", text)
    cut = cut_pattern.search(text)
    if cut and cut.start() >= LEGACY_TITLE_PREFIX_MIN:
        text = text[: cut.start()]
    text = re.sub(r"\[[^\]]*\]|\([^\)]*\)", " ", text)
    return sanitize_path_part(text, fallback)


def trailing_slash(path: Path) -> str:
    """Keep one trailing slash for legacy library directory paths."""
    return str(path) if str(path).endswith("/") else f"{path}/"


def video_candidates(root: Path, suffixes: set[str], minimum_size: int) -> list[Path]:
    """Discover local video paths using the existing bridge thresholds."""
    files = [root] if root.is_file() else list(root.rglob("*"))
    candidates: list[Path] = []
    for path in files:
        if not path.is_file():
            continue
        name = path.name.lower()
        if name.endswith(".part") or path.suffix.lower() not in suffixes:
            continue
        try:
            if path.stat().st_size < minimum_size:
                continue
        except OSError:
            continue
        candidates.append(path)
    return candidates


def native_episode_metadata(metadata: JsonObject, row: JsonObject) -> JsonObject:
    """Use file identity until native episode numbering or provider evidence exists."""
    numbers = {
        field: row[field] if type(row.get(field)) is int and row[field] >= 0 else None
        for field in ("season", "episode")
    }
    identified = all(value is not None for value in numbers.values())
    metadata.update(
        numbers, ambiguous=not identified, native_episode_identified=identified
    )
    provider = metadata.get("provider_key")
    if provider or identified:
        identity = (
            provider
            or f"{metadata['show_key']}:"
            f"s{numbers['season']:02d}e{numbers['episode']:03d}"
        )
        metadata["content_key"] = "episode:" + identity
    else:
        metadata["content_key"] = (
            "file:" + hashlib.sha256(row["file"].encode()).hexdigest()
        )
    return metadata


def native_metadata(
    row: JsonObject,
    kind: str,
    show_map: dict[int, JsonObject],
    number: Callable[[Any], int],
    identity: Any,
) -> JsonObject:
    """Project native rows with the existing catalogue metadata semantics."""
    aliases = identity.provider_ids(row.get("uniqueid"))
    provider = identity.preferred_id(aliases)
    metadata = {
        "media_type": kind,
        "title": row.get("title") or Path(row["file"]).stem,
        "provider_key": provider,
        "provider_ids": aliases,
        "identity_basis": "provider" if provider else "normalized_title",
    }
    if kind == "movies":
        metadata["year"] = number(row.get("year"))
        metadata["content_key"] = "movie:" + (
            provider or identity.movie_key(metadata["title"], metadata["year"])
        )
        return metadata
    show = show_map.get(row.get("tvshowid"), {})
    show_title = show.get("title") or row.get("showtitle") or "Unknown show"
    show_key = identity.preferred_id(
        show.get("uniqueid") or {}
    ) or "title:" + identity.normal(show_title)
    if not provider and not show_key.startswith("title:"):
        metadata["identity_basis"] = "show_provider"
    metadata.update(
        show_key=show_key,
        show_provider_ids=identity.provider_ids(show.get("uniqueid")),
        show_title=show_title,
        aired=row.get("firstaired") or "",
    )
    return native_episode_metadata(metadata, row)


def native_progress(
    row: JsonObject,
    number: Callable[[Any], int],
    played_at: Callable[[Any], float],
) -> JsonObject:
    """Project native progress using the unchanged conversion functions."""
    resume = row.get("resume") or {}
    return {
        "position": float(resume.get("position") or 0),
        "total": float(resume.get("total") or 0),
        "playcount": number(row.get("playcount")),
        "lastplayed": played_at(row.get("lastplayed")),
    }


def native_key(row: JsonObject, kind: str) -> str:
    """Preserve the exact native ID or fallback file-observation key."""
    identifier = row.get("movieid" if kind == "movies" else "episodeid")
    if type(identifier) is int:
        return f"{kind}:{identifier}"
    file = row.get("file")
    return (
        "file:" + hashlib.sha256(file.encode("utf-8")).hexdigest()[:24]
        if isinstance(file, str) and file.startswith("/")
        else ""
    )


def native_observation_changed(
    row: JsonObject, observed: JsonObject, native: JsonObject
) -> bool:
    """Recognize a changed observation only for the same native file."""
    return bool(
        observed.get("file") == row.get("file")
        and any(
            native[field] != observed.get("progress", {}).get(field)
            for field in ("position", "playcount", "lastplayed")
        )
    )


def native_progress_reset(
    row: JsonObject,
    observed: JsonObject,
    native: JsonObject,
    *,
    edited: bool,
) -> bool:
    """Recognize an observed count decrease or explicit bookmark clear."""
    if (
        row.get("_native_history_reset") is True
        and native["playcount"] == 0
        and native["position"] == 0
        and (not observed or edited)
    ):
        return True
    if not edited:
        return False
    previous = observed.get("progress", {})
    return native["playcount"] < previous.get("playcount", 0) or (
        native["position"] == 0 < previous.get("position", 0)
        and native["playcount"] <= previous.get("playcount", 0)
    )


def native_edit_wins_batch(
    batch: dict[str, tuple[bool, float]] | None,
    content_key: str,
    lastplayed: float,
    *,
    reset: bool = False,
) -> bool:
    """Rank explicit resets first and preserve chronology within each kind."""
    if batch is None:
        return True
    previous_reset, previous_time = batch.get(content_key, (False, 0))
    if previous_reset and not reset:
        return False
    if reset != previous_reset:
        previous_time = 0
    if 0 < lastplayed < previous_time:
        return False
    # Equal or unknown times remain eligible without erasing known chronology.
    batch[content_key] = (reset, max(previous_time, lastplayed))
    return True


def native_final_progress(
    saved: JsonObject,
    native: JsonObject,
    observations: list[JsonObject],
    *,
    has_position: bool,
    current_lastplayed: float,
) -> JsonObject | None:
    """Require exact-file evidence before accepting an unconfirmed final zero."""
    position, count = native["position"], native["playcount"]
    increased = count > saved.get("playcount", 0)
    valid_resume = has_position and native["total"] > 0
    if not (valid_resume or position > 0 or increased):
        return None
    changed = any(
        any(
            native[field] != observed.get("progress", {}).get(field, native[field])
            for field in ("position", "playcount")
        )
        for observed in observations
    )
    newer = native["lastplayed"] > current_lastplayed and all(
        native["lastplayed"] > observed.get("progress", {}).get("lastplayed", 0)
        for observed in observations
    )
    if position == 0 and not (
        increased
        or changed
        or newer
        or saved.get("clock_confirmed")
        or saved.get("position", 0) > 0
    ):
        return None
    return {
        "position": position,
        "total": native["total"] or saved["total"],
        "playcount": count,
    }


def normal(value: str) -> str:
    """Normalize a fallback display name without treating it as provider proof."""
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", value).casefold()))


def movie_key(title: str, year: Any) -> str:
    """Keep same-title remakes separate when a reliable year is available."""
    clean = re.sub(rf"(?<![0-9]){year}(?![0-9])", "", title) if year else title
    return "title:" + normal(clean) + (f":year:{year}" if year else ":year:unknown")


def provider_ids(value: Any) -> dict[str, str]:
    """Retain every recognized identifier instead of only the preferred one."""
    if not isinstance(value, dict):
        return {}
    return {
        name: str(value[name]).strip()
        for name in PROVIDERS
        if isinstance(value.get(name), (str, int))
        and not isinstance(value[name], bool)
        and str(value[name]).strip()
    }


def preferred_id(ids: JsonObject) -> str:
    """Choose a display/key preference while preserving the full identifier map."""
    return next((f"{name}:{ids[name]}" for name in PROVIDERS if ids.get(name)), "")


def _legacy_id(value: Any) -> dict[str, str]:
    if not isinstance(value, str):
        return {}
    match = re.fullmatch(r"(tmdb|tvdb|imdb):([^:]+)", value)
    return {match[1]: match[2]} if match else {}


def content_ids(item: JsonObject) -> dict[str, str]:
    """Read full evidence and migrate the older single-provider representation."""
    stored = provider_ids(item.get("provider_ids"))
    legacy = _legacy_id(item.get("provider_key")) or _legacy_id(
        item.get("content_key", "").partition(":")[2]
    )
    return {**legacy, **stored}


def content_provider(item: JsonObject) -> str:
    """Return a preferred provider independently of a retained canonical key."""
    return preferred_id(content_ids(item))


def show_ids(item: JsonObject) -> dict[str, str]:
    """Read show evidence independently of its stable catalogue grouping key."""
    return {
        **_legacy_id(item.get("show_key")),
        **provider_ids(item.get("show_provider_ids")),
    }


def _compatible_ids(left: dict[str, str], right: dict[str, str]) -> bool:
    if not left or not right:
        return True
    shared = left.keys() & right.keys()
    return bool(shared) and all(left[name] == right[name] for name in shared)


def _positive_number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    return max(0, value) if math.isfinite(value) else 0


def file_history_metadata(file: str, known: JsonObject | None) -> JsonObject:
    """Preserve the existing exact field projection for native file history."""
    if known and known.get("identity_basis") != "native_file":
        fields = {
            "media_type",
            "title",
            "content_key",
            "identity_basis",
            "year",
            "show_key",
            "show_title",
            "season",
            "episode",
            "aired",
            "provider_key",
            "provider_ids",
            "show_provider_ids",
            "ambiguous",
            "automatic_select",
        }
        return {field: value for field, value in known.items() if field in fields}
    return {
        "media_type": "movies",
        "title": Path(file).stem,
        "content_key": "file:" + hashlib.sha256(file.encode("utf-8")).hexdigest()[:24],
        "identity_basis": "native_file",
    }


def native_label_observation(item: JsonObject, file: str) -> JsonObject:
    """Read retained file history independently of transient native row IDs."""
    histories = [
        item.get("progress") or {},
        *(
            row.get("progress") or {}
            for row in item.get("native_observations", {}).values()
            if row.get("file") == file
        ),
    ]
    return {
        "had_history": any(histories),
        "lastplayed": max(
            _positive_number(history.get("lastplayed")) for history in histories
        ),
    }


def native_label_batch(items: JsonObject) -> JsonObject:
    """Freeze canonical and exact-file history before native rows change progress."""
    return {
        "history": [
            (key, row.get("file"), _positive_number(row["progress"].get("lastplayed")))
            for key, item in items.items()
            for row in (
                {"progress": item.get("progress")},
                *item.get("native_observations", {}).values(),
            )
            if row.get("progress")
        ],
        "pending": [],
        "plans": {},
    }


def native_label_candidate_batch(batch: JsonObject, plan: JsonObject) -> JsonObject:
    """Keep frozen observation evidence separate from eligible label candidates."""
    return {
        "history": [
            (plan["target"], file, played)
            if key == plan["origin"]
            else (key, file, played)
            for key, file, played in batch["history"]
        ],
        "pending": [],
        "evidence": [],
    }


def _native_plan_history(item: JsonObject) -> JsonObject:
    """Copy file history without sharing any mutable observation with a probe."""
    return {
        field: copy.deepcopy(item[field])
        for field in ("progress", "native_observations", "native_edit_at")
        if field in item
    }


def native_row_claim(row: JsonObject, metadata: JsonObject, native: JsonObject) -> str:
    """Bind one batch admission to its native identity, source and progress."""
    observed = {
        "file": row.get("file"),
        "native_key": native_key(row, metadata["media_type"]),
        "history_reset": row.get("_native_history_reset") is True,
        "metadata": metadata,
        "progress": native,
    }
    encoded = json.dumps(
        observed, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def native_row_context(
    batch: JsonObject | None, row: JsonObject, metadata: JsonObject, native: JsonObject
) -> JsonObject | None:
    """Carry immutable row evidence without changing the shared batch plan."""
    if batch is None:
        return None
    return {**batch, "observation": native_row_claim(row, metadata, native)}


def _native_label_duplicate_progress(observations: list[JsonObject]) -> bool:
    """Refuse contradictory progress for one native observation and frozen rank."""
    seen = {}
    for row in observations:
        key = (
            row["native_key"],
            row["file"],
            row["native"]["lastplayed"],
            row["reset_rank"],
        )
        progress = tuple(
            row["native"][field]
            for field in ("position", "total", "playcount", "lastplayed")
        )
        if key in seen and seen[key] != progress:
            return True
        seen[key] = progress
    return False


def native_label_refusals(
    rows: list[JsonObject], approved: list[JsonObject], services: JsonObject
) -> set[str]:
    """Refuse same-source claims that contradict the elected label's IDs."""
    evidence = {}
    for observation in approved:
        evidence.update(observation["show_ids"])
    refused = set()
    for row in rows:
        metadata = services["metadata"](row)
        incoming = show_ids(metadata)
        if any(
            evidence[name] != incoming[name]
            for name in evidence.keys() & incoming.keys()
        ):
            refused.add(native_row_claim(row, metadata, services["native"](row)))
    return refused


def _native_label_provider_conflict(observations: list[JsonObject]) -> bool:
    """Detect contradictory provider IDs among the eligible observations."""
    evidence = {}
    for row in observations:
        incoming = row["show_ids"]
        if any(
            evidence[name] != incoming[name]
            for name in evidence.keys() & incoming.keys()
        ):
            return True
        evidence.update(incoming)
    return False


def _native_label_rank(
    observations: list[JsonObject], progress: JsonObject, *, reset_rank: bool
) -> tuple[list[JsonObject], list[JsonObject]]:
    """Select the existing final timestamp and frozen reset class."""
    same_time = [
        row
        for row in observations
        if row["native"]["lastplayed"] == progress.get("lastplayed", 0)
    ]
    eligible = [row for row in same_time if row["reset_rank"] == reset_rank]
    return eligible, same_time


def native_label_approval(
    observations: list[JsonObject],
    progress: JsonObject,
    *,
    reset_rank: bool,
    duplicate_evidence: list[JsonObject],
) -> tuple[list[JsonObject], bool]:
    """Refuse raw duplicate ambiguity before approving eligible label winners."""
    eligible, _same_time = _native_label_rank(
        observations, progress, reset_rank=reset_rank
    )
    duplicate_eligible, duplicate_time = _native_label_rank(
        duplicate_evidence, progress, reset_rank=reset_rank
    )
    if _native_label_duplicate_progress(duplicate_eligible or duplicate_time):
        return [], True
    if _native_label_provider_conflict(eligible):
        return [], True
    return [
        row
        for row in eligible
        if all(
            row["native"][field] == progress.get(field, 0)
            for field in ("position", "total", "playcount", "lastplayed")
        )
    ], False


def native_plan_target(plan: JsonObject, file: str | Path) -> bool:
    """Resolve current paths before using fresh absence for a retained alias."""
    target = Path(plan["canonical_source"])
    probe = Path(file)
    try:
        if Path(plan["source"]).resolve() != target:
            return False
        if probe.resolve() == target:
            return True
        owned = plan["owned_link"]
        owned_target = owned.get("target") if isinstance(owned, dict) else None
        owned_alias = (
            str(file) == plan["library_path"]
            and isinstance(owned_target, str)
            and owned_target in plan["retained_sources"]
        )
        return (
            (str(file) in plan["continuing"] or owned_alias)
            and not probe.exists()
            and not probe.is_symlink()
        )
    except (OSError, RuntimeError):
        return False


def native_source_plan(batch: JsonObject | None, source: str) -> JsonObject | None:
    """Find a frozen plan without resolving a potentially changed source again."""
    plans = (batch or {}).get("plans", {})
    if source in plans:
        return plans[source]
    matched = [plan for plan in plans.values() if plan["canonical_source"] == source]
    return matched[0] if len(matched) == 1 else None


legacy_id = _legacy_id


compatible_ids = _compatible_ids


positive_number = _positive_number


native_plan_history = _native_plan_history


def native_row_reset(row: JsonObject, item: JsonObject, native: JsonObject) -> bool:
    """Read this row's reset intent before the unchanged progress transition."""
    key = native_key(row, item["media_type"])
    observed = item.get("native_observations", {}).get(key, {})
    edited = native_observation_changed(row, observed, native)
    return native_progress_reset(row, observed, native, edited=edited)


def native_label_continuation(plan: JsonObject, file: str, native: JsonObject) -> bool:
    """Admit existing receipt evidence only at its unchanged frozen progress."""
    progress = plan["initial_history"].get("progress", {})
    return file in plan["continuing"] and all(
        native[field] == progress.get(field, 0)
        for field in ("position", "total", "playcount", "lastplayed")
    )


def _retained_split_observation(asset: JsonObject, historical: JsonObject) -> bool:
    current = asset.get("torrent_instance")
    previous = historical.get("torrent_instance")
    source = historical.get("source_path")
    if source == asset.get("source_path") and previous == current:
        return True
    if (
        not previous
        or not current
        or previous.get("added_at") != current.get("added_at")
    ):
        return False
    if previous.get("daemon_epoch") == current.get("daemon_epoch") and previous.get(
        "id"
    ) != current.get("id"):
        return False
    return {**previous, "source_path": source} in asset.get("retired_instances", [])


retained_split_observation = _retained_split_observation


def _renewed_label_witness(
    current: JsonObject, asset: JsonObject, binding: Any
) -> bool:
    """Validate a label receipt against the retained current-instance evidence."""
    fields = {
        "source_path",
        "library_path",
        "torrent_hash",
        "file_index",
        "torrent_instance",
    }
    if not isinstance(binding, dict) or set(binding) != fields:
        return False
    previous = binding["torrent_instance"]
    if not isinstance(previous, dict) or set(previous) != {
        "id",
        "daemon_epoch",
        "added_at",
    }:
        return False
    return (
        asset.get("legacy") is True
        and isinstance(binding["source_path"], str)
        and Path(binding["source_path"]).is_absolute()
        and binding["source_path"] == asset.get("source_path")
        and binding["library_path"] == asset.get("library_path")
        and isinstance(binding["torrent_hash"], str)
        and binding["torrent_hash"] == current.get("torrent_hash")
        and type(binding["file_index"]) is int
        and binding["file_index"] == current.get("file_index")
        and type(previous["id"]) is int
        and previous["id"] >= 0
        and type(previous["added_at"]) is int
        and previous["added_at"] > 0
        and isinstance(previous["daemon_epoch"], str)
        and _retained_split_observation(current, binding)
    )


renewed_label_witness = _renewed_label_witness


def _bound_label_current(assets: JsonObject, asset: JsonObject) -> JsonObject | None:
    """Keep accepted label authority on its current proven torrent incarnation."""
    current = assets.get(asset.get("superseded_asset_id"), asset)
    if (
        asset.get("superseded_by")
        or current.get("superseded_by")
        or current.get("superseded_asset_id")
        or not _renewed_label_witness(current, asset, asset.get("native_label_binding"))
    ):
        return None
    return current


bound_label_current = _bound_label_current


def _retained_movie_paths(asset: JsonObject) -> set[str]:
    """Retain only source paths proved by the existing incarnation receipt guard."""
    paths = {asset["source_path"]}
    for row in asset.get("retired_instances", []):
        source = row.get("source_path")
        historical = {
            "source_path": source,
            "torrent_instance": {
                field: row.get(field) for field in ("id", "daemon_epoch", "added_at")
            },
        }
        if isinstance(source, str) and _retained_split_observation(asset, historical):
            paths.add(source)
    return paths


retained_movie_paths = _retained_movie_paths


def native_receipt_keys(items: JsonObject, file: str) -> set[str]:
    """Select exact current receipt candidates without scanning path ownership."""
    return {
        key
        for key, item in items.items()
        if any(
            row.get("library_path") == file
            and _bound_label_current(item["assets"], row) is not None
            for row in item.get("assets", {}).values()
        )
    }


def native_file_asset(file: str, *, library_path: str | None = None) -> JsonObject:
    """Retain the observed alias and its frozen raw target as existing provenance."""
    return {
        "source_path": file,
        "library_path": library_path or file,
        "torrent_hash": "",
        "torrent_name": "Kodi",
        "file_index": 0,
        "completed_at": 0,
        "available": False,
        "legacy": True,
    }


def native_retired_history_match(
    metadata: JsonObject,
    retained: JsonObject,
    path: str | Path,
    request: JsonObject,
    *,
    previous_matches: Callable[[JsonObject, JsonObject], bool],
) -> bool:
    """Keep explicit conflicting history separate from a missing receipt's owner."""
    if previous_matches(metadata, retained):
        return True
    probe = Path(path)
    if metadata.get("ambiguous") is not False or probe.exists() or probe.is_symlink():
        return False
    incoming = show_ids(metadata)
    pending = request["pending"] or {}
    return any(
        plan["origin"] == retained["content_key"]
        and str(path) in plan["continuing"]
        and str(path) in plan["files"]
        and not plan["conflict"]
        and pending.get("observation") in plan["refused"]
        and any(
            incoming[key] != plan["initial_show_ids"][key]
            for key in incoming.keys() & plan["initial_show_ids"].keys()
        )
        for plan in pending.get("plans", {}).values()
    )


def metainfo_preview(data: bytes) -> dict[str, Any]:
    """Validate original torrent bytes and return a safe native-add preview."""
    reader = _MetainfoReader(data)
    if (
        not data.startswith(b"d")
        or reader.parse(0)[0] != len(data)
        or reader.info is None
    ):
        message = "invalid_torrent_file"
        raise ValueError(message)
    info = _MetainfoReader(reader.info)
    cursor, name = 1, b""
    while info.data[cursor : cursor + 1] != b"e":
        cursor, key = info.parse(cursor, 1)
        cursor, value = info.parse(cursor, 1)
        if key in {b"name", b"name.utf-8"} and isinstance(value, bytes):
            name = value
    digest = hashlib.sha1(reader.info, usedforsecurity=False).hexdigest()
    title = re.sub(r"[\\x00-\\x1f\\x7f]", "", name.decode("utf-8", errors="replace"))[
        :300
    ]
    return {"infohash": digest, "title": title or digest}
