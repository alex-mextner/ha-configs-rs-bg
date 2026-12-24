# Copyright (C) 2026 alex-mextner
"""Pinned TV parsing, specialized routing and metadata without account data."""

from __future__ import annotations

import ast
import copy
import hashlib
import importlib.util
import os
import re
import unittest
import zipfile
from contextlib import nullcontext
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from typing import Any, ClassVar

_SPEC = importlib.util.spec_from_file_location(
    "youtube_subscription_fixture",
    Path(__file__).with_name("test_official_youtube_subscriptions_contract.py"),
)
if _SPEC is None or _SPEC.loader is None:
    message = "Subscription fixture is unavailable"
    raise ImportError(message)
subs = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(subs)
fixture = subs.fixture
PREFIX = fixture.PREFIX


class Menus:
    """Replace only Kodi context-menu construction."""

    CHANNEL_ID_INFOLABEL = "channel"
    ARTIST_INFOLABEL = "artist"

    def __getattr__(self, _name: str) -> Any:
        """Return neutral menu entries."""
        return lambda *_args, **_kwargs: None


class DirectoryBoundary:
    """Capture native next-page URI at the Kodi directory boundary."""

    def __init__(self, name: str, uri: Any, **_kwargs: Any) -> None:
        self.name, self.uri = name, uri

    def add_context_menu(self, _items: Any) -> None:
        pass


class MediaBoundary(fixture.FixtureMedia):
    """Hold real metadata flags with unrelated GUI setters ignored."""

    short = False
    live = False
    upcoming = False
    completed = False
    vod = False
    callback = None

    def set_name(self, value: str) -> None:
        self.title = value

    def __getattr__(self, name: str) -> Any:
        """Keep metadata values real and ignore optional GUI setters."""
        if name.startswith(("set_", "add_")):
            return lambda *_args, **_kwargs: None
        return super().__getattr__(name)


def typed_tile(video: str, kind: str = "ordinary") -> dict[str, Any]:
    """Observed select/overlay paths with entirely invented values."""
    row = fixture.tile(video, ["UCfixture"])
    tile = row["tileRenderer"]
    if kind == "short":
        tile["onSelectCommand"] = {
            "reelWatchEndpoint": {
                "videoId": video,
                "overlay": {
                    "reelPlayerOverlayRenderer": {
                        "reelPlayerNavigationModel": "fixture"
                    }
                },
            }
        }
    else:
        tile["header"]["tileHeaderRenderer"]["thumbnailOverlays"] = [
            {"thumbnailOverlayResumePlaybackRenderer": {"percentDurationWatched": 1}},
            {
                "thumbnailOverlayTimeStatusRenderer": {
                    "style": {
                        "ordinary": "DEFAULT",
                        "live": "LIVE",
                        "upcoming": "UPCOMING",
                    }[kind],
                    "text": {"simpleText": "0:20"},
                }
            },
        ]
    return row


def listing(data: dict[str, Any]) -> dict[str, Any]:
    tabs = data["contents"]["tvBrowseRenderer"]["content"]["tvSecondaryNavRenderer"][
        "sections"
    ][1]["tvSecondaryNavSectionRenderer"]["tabs"]
    return tabs[1]["tabRenderer"]["content"]["tvSurfaceContentRenderer"]["content"][
        "sectionListRenderer"
    ]["contents"][0]["shelfRenderer"]["content"]["horizontalListRenderer"]


def page(
    rows: list[dict[str, Any]], cursor: str | None = "server-next"
) -> dict[str, Any]:
    data = subs.nested_response([])
    shelf = listing(data)
    shelf["items"] = rows
    shelf["continuations"] = (
        [
            {
                "nextContinuationData": {
                    "continuation": cursor,
                    "clickTrackingParams": "server-click",
                }
            }
        ]
        if cursor
        else []
    )
    data["responseContext"] = {"visitorData": "server-visitor"}
    return data


def flat_page(
    rows: list[dict[str, Any]], cursor: str | None = "server-next"
) -> dict[str, Any]:
    """Use the known older wrapper to isolate normalization from tab selection."""
    data = page(rows, cursor)
    content = data["contents"]["tvBrowseRenderer"]["content"]
    selected = content["tvSecondaryNavRenderer"]["sections"][1][
        "tvSecondaryNavSectionRenderer"
    ]["tabs"][1]["tabRenderer"]["content"]
    data["contents"]["tvBrowseRenderer"]["content"] = selected
    return data


def continuation(
    rows: list[dict[str, Any]], cursor: str | None = "server-later"
) -> dict[str, Any]:
    return {
        "continuationContents": {
            "horizontalListContinuation": listing(page(rows, cursor))
        },
        "responseContext": {"visitorData": "server-visitor"},
    }


def verify_injected_import_origins(tree: ast.Module, names: set[str]) -> None:
    """Reject import-origin mistakes hidden by the Kodi boundary namespace."""
    for name, origin in {
        "NextPageItem": (3, "kodion.items"),
        "HIDE_NEXT_PAGE": (3, "kodion.constants"),
    }.items():
        if name not in names:
            continue
        imported_from = {
            (node.level, node.module)
            for node in tree.body
            if isinstance(node, ast.ImportFrom)
            and any((alias.asname or alias.name) == name for alias in node.names)
        }
        if imported_from != {origin}:
            message = "Production import has unexpected origin: " + name
            raise AssertionError(message)


def loaded_names(node: ast.AST) -> set[str]:
    """Collect actual loaded names for source closure and import checks."""
    return {
        child.id
        for child in ast.walk(node)
        if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load)
    }


def reachable_definitions(tree: ast.Module, entry: str) -> list[ast.AST]:
    """Keep the real source dependency closure in original definition order."""
    available = {
        node.name: node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.ClassDef))
    }
    wanted = {entry}
    pending = [entry]
    while pending:
        dependencies = loaded_names(available[pending.pop()]) & available.keys()
        newly_required = dependencies - wanted
        wanted.update(newly_required)
        pending.extend(newly_required)
    return [node for name, node in available.items() if name in wanted]


def verify_injected_bindings(
    tree: ast.Module, definitions: list[ast.AST], namespace: dict[str, Any]
) -> None:
    """Require source bindings for every supplied Kodi boundary actually used."""
    bindings = {
        node.name
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.ClassDef))
    }
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            bindings.update(
                alias.asname or alias.name.split(".")[0] for alias in node.names
            )
    used = set().union(*(loaded_names(node) for node in definitions)) & namespace.keys()
    missing_imports = used - bindings
    if missing_imports:
        message = (
            "Production source references injected names without imports: "
            + repr(sorted(missing_imports))
        )
        raise AssertionError(message)
    verify_injected_import_origins(tree, used)


class SpecializedContract(unittest.TestCase):
    """Catch lost reel IDs/types, unrelated shelves and exhausted-looking pages."""

    rendered: ClassVar[list[tuple[dict[str, Any], dict[str, Any]]]] = []

    @classmethod
    def setUpClass(cls) -> None:
        configured = os.environ.get("KODI_YOUTUBE_SPECIALIZED_ZIP")
        if not configured:
            message = "Dedicated hosted contract archive is required"
            raise unittest.SkipTest(message)
        archive_path = Path(configured)
        cls.upstream = fixture.load_upstream(archive_path)
        with zipfile.ZipFile(archive_path) as archive:
            raw = archive.read(subs.SPECIALS)
            utils_raw = archive.read(PREFIX + "youtube/helper/utils.py")
            next_raw = archive.read(PREFIX + "kodion/items/next_page_item.py")
        if (
            hashlib.sha256(next_raw).hexdigest()
            != "24d8e07e6d199a8c94f62b09ab6d7ae0788935629567c377b3c397332828eeb4"
        ):
            message = "Unrecognized upstream next-page item"
            raise ValueError(message)
        if hashlib.sha256(raw).hexdigest() not in subs.SPECIALS_HASHES:
            message = "Unrecognized upstream subscriptions helper"
            raise ValueError(message)
        next_namespace = {
            "DirectoryItem": DirectoryBoundary,
            "PAGE": "page",
            "ITEMS_PER_PAGE": "items_per_page",
            "PATHS": SimpleNamespace(
                RECOMMENDATIONS="/recommendations",
                RELATED_VIDEOS="/related",
                VIRTUAL_PLAYLIST="/playlist",
                SEARCH="/search",
            ),
            "menu_items": Menus(),
        }
        definitions = [
            node
            for node in ast.parse(next_raw).body
            if isinstance(node, ast.ClassDef) and node.name == "NextPageItem"
        ]
        exec(  # noqa: S102 - exact pinned public source; Kodi boundary only.
            compile(
                ast.Module(body=definitions, type_ignores=[]),
                "pinned/next-page",
                "exec",
            ),
            next_namespace,
        )
        cls.next_item = next_namespace["NextPageItem"]
        namespace = {
            "partial": partial,
            "v3": SimpleNamespace(response_to_items=cls.capture),
            "CONTENT": SimpleNamespace(VIDEO_CONTENT="videos"),
            "PATHS": SimpleNamespace(
                MY_SUBSCRIPTIONS="/subscriptions", MY_SUBSCRIPTIONS_FILTERED="/filtered"
            ),
            "PAGE": "page",
            "HIDE_FOLDERS": "hide_folders",
            "HIDE_VIDEOS": "hide_videos",
            "HIDE_SHORTS": "hide_shorts",
            "HIDE_LIVE": "hide_live",
            "HIDE_NEXT_PAGE": "hide_next_page",
            "NextPageItem": cls.next_item,
        }
        # Follow actual source references, not predicted private helper names.
        tree = ast.parse(raw)
        definitions = reachable_definitions(tree, "_process_my_subscriptions")
        verify_injected_bindings(tree, definitions, namespace)
        exec(  # noqa: S102 - exact pinned public source; Kodi boundary only.
            compile(
                ast.Module(body=definitions, type_ignores=[]),
                "pinned/specialized",
                "exec",
            ),
            namespace,
        )
        cls.process = staticmethod(namespace["_process_my_subscriptions"])
        utils_namespace = {
            "AudioItem": type("AudioBoundary", (), {}),
            "CONTENT": SimpleNamespace(AUDIO_TYPE="audio", VIDEO_TYPE="video"),
            "FANART_TYPE": "fanart_type",
            "PLAYLIST_ID": "playlist_id",
            "CHANNEL_ID": "channel_id",
            "PATHS": SimpleNamespace(
                MY_SUBSCRIPTIONS="/subscriptions",
                WATCH_LATER="/watchlater",
                BOOKMARKS="/bookmarks",
                VIRTUAL_PLAYLIST="/playlist",
                LIKED_VIDEOS="/liked",
                DISLIKED_VIDEOS="/disliked",
                CHANNEL="/channel",
            ),
            "menu_items": Menus(),
            "__RE_PLAYLIST": re.compile(r"(?!)"),
            "__RE_SEASON_EPISODE": re.compile(r"(?!)"),
            "get_thumb_timestamp": lambda: "fixture",
            "get_thumbnail": lambda *_args: None,
            "strip_html_from_text": lambda value: value,
            "string_type": str,
            "parse_to_dt": lambda value: SimpleNamespace(seconds={"PT21S": 21}[value]),
            "update_duplicate_items": cls.upstream.duplicate,
        }
        definitions = [
            node
            for node in ast.parse(utils_raw).body
            if isinstance(node, ast.FunctionDef)
            and node.name in {"update_video_items", "filter_videos"}
        ]
        exec(  # noqa: S102 - exact pinned public source; Kodi boundary only.
            compile(
                ast.Module(body=definitions, type_ignores=[]),
                "pinned/video-metadata",
                "exec",
            ),
            utils_namespace,
        )
        cls.update = staticmethod(utils_namespace["update_video_items"])
        cls.filter_items = staticmethod(utils_namespace["filter_videos"])

    @classmethod
    def capture(
        cls, _provider: Any, _context: Any, json_data: dict[str, Any], **kwargs: Any
    ) -> list[Any]:
        cls.rendered.append((copy.deepcopy(json_data), kwargs))
        return [row for row in json_data["items"] if row is not None]

    def setUp(self) -> None:
        type(self).rendered = []

    def route(
        self,
        payload: dict[str, Any],
        feed: str,
        **route_options: Any,
    ) -> tuple[list[Any], list[dict[str, Any]], list[dict[str, Any]]]:
        api = route_options.get("api", False)
        login = route_options.get("login", True)
        filtered = route_options.get("filtered", False)
        params = route_options.get("params")
        client = self.upstream.data()
        client.logged_in = login
        client.v3_api_available = lambda: api
        calls, legacy = [], []
        self.browse_paths = []

        def request(*args: Any, **kwargs: Any) -> dict[str, Any]:
            calls.append({"args": args, **kwargs})
            return copy.deepcopy(payload)

        def original(**kwargs: Any) -> dict[str, Any]:
            legacy.append(kwargs)
            return {"kind": "youtube#videoListResponse", "items": [{"id": "legacy"}]}

        def cached(fn: Any, _ttl: int, **kwargs: Any) -> Any:
            kwargs.pop("_refresh", None)
            if "json_path" in kwargs:
                self.browse_paths.append(kwargs["json_path"])
                self.assertNotIn("0x", repr(kwargs["json_path"]))
            return fn(**kwargs)

        client.api_request, client.get_my_subscriptions = request, original
        values = {"hide_folders": True, **(params or {})}
        original_values = copy.deepcopy(values)
        context = SimpleNamespace(
            refresh_requested=lambda: False,
            get_params=lambda: values,
            get_param=lambda name, default=None: values.get(name, default),
            get_function_cache=lambda: SimpleNamespace(ONE_HOUR=3600, run=cached),
            get_ui=lambda: SimpleNamespace(
                create_progress_dialog=lambda **_kwargs: nullcontext(None)
            ),
            get_path=lambda: "/subscriptions/" + feed,
            localize=lambda value, *_args: value,
            create_uri=lambda path, parameters=None: {
                "path": path,
                "params": dict(parameters or {}),
            },
        )
        result, _options = self.process(
            SimpleNamespace(CONTENT_TYPE="content"),
            context,
            client,
            filtered=filtered,
            feed_type=feed,
        )
        for call in calls:
            expected = {"browseId": "FEsubscriptions"}
            if original_values.get("page_token"):
                expected["continuation"] = original_values["page_token"]
            tracking_context = {}
            if original_values.get("visitor"):
                tracking_context["client"] = {"visitorData": original_values["visitor"]}
            if original_values.get("click_tracking"):
                tracking_context["clickTracking"] = {
                    "clickTrackingParams": original_values["click_tracking"]
                }
            if tracking_context:
                expected["context"] = tracking_context
            self.assertEqual(call["args"], ("tv", "POST"))
            self.assertIs(call["do_auth"], expr2=True)
            self.assertEqual(call["post_data"], expected)
            self.assertEqual(call["path"], "browse")
        return result, calls, legacy

    def ids(self, result: list[Any]) -> list[str]:
        return [row["id"] for row in result if isinstance(row, dict) and "id" in row]

    def next_pages(self, result: list[Any]) -> list[Any]:
        return [row for row in result if isinstance(row, self.next_item)]

    def normalize(
        self,
        payload: dict[str, Any],
        token: str | None = None,
        *,
        paths: dict[str, Any] | None = None,
        feed: str = "shorts",
    ) -> dict[str, Any]:
        """Use paths actually supplied by the route, without fixing its helper API."""
        client = self.upstream.data()
        if paths is None:
            self.route({}, feed)
            paths = (
                self.browse_paths[-1]
                if self.browse_paths
                else client.JSON_PATHS["tv_shelf_horizontal"]
            )
        client.api_request = lambda *_args, **_kwargs: copy.deepcopy(payload)
        return client.get_browse_items(
            browse_id="FEsubscriptions",
            client="tv",
            do_auth=True,
            page_token=token,
            json_path=paths,
        )

    def metadata(self, item: dict[str, Any]) -> MediaBoundary:
        settings = SimpleNamespace(
            support_alternative_player=lambda: False,
            default_player_web_urls=lambda: False,
            ask_for_video_quality=lambda: False,
            audio_only=lambda: False,
            show_detailed_description=lambda: False,
            shorts_duration=lambda: 60,
            get_subtitle_selection=lambda: 1,
            use_local_history=lambda: False,
            fanart_selection=lambda: 0,
            get_thumbnail_size=lambda *_args: 0,
            get_int=lambda _key: 0,
            THUMB_SIZE="thumb",
            THUMB_SIZE_BEST=1,
            FANART_THUMBNAIL=1,
        )
        context = SimpleNamespace(
            LOCAL_MAP={},
            get_settings=lambda: settings,
            get_params=dict,
            get_path=lambda: "/subscriptions",
            localize=lambda value: value,
            create_path=lambda *args: "/".join(args),
            get_ui=lambda: SimpleNamespace(italic=lambda value: value),
        )
        provider = SimpleNamespace(
            get_client=lambda _context: SimpleNamespace(logged_in=False)
        )
        media = MediaBoundary(item["id"], None, "Fixture title")
        self.update(provider, context, {item["id"]: [media]}, data={item["id"]: item})
        return media

    def cache_lookup(
        self, cached: dict[str, Any], incoming: dict[str, Any]
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """Run the real normal-navigation merge with storage and client boundaries."""
        writes = []
        manager = self.upstream.manager()
        manager._client = SimpleNamespace(v3_api_available=lambda: False)
        manager._context = SimpleNamespace(
            refresh_requested=lambda: False,
            get_data_cache=lambda: SimpleNamespace(
                ONE_MONTH=30, get_items=lambda *_args: dict(cached)
            ),
            get_settings=lambda: SimpleNamespace(use_local_history=lambda: False),
        )
        manager._progress_dialog = None
        manager.log = fixture.FixtureLog()
        manager.cache_data = lambda data, **_kwargs: writes.append(copy.deepcopy(data))
        result = manager.get_videos(
            list(incoming), suppress_errors=True, yt_items_dict=incoming
        )
        return result, writes

    def test_mixed_partial_cache_keeps_new_browse_items(self) -> None:
        cached = {"old": {"id": "old", "_partial": True, "snippet": {"title": "Old"}}}
        incoming = {
            "new": {"id": "new", "_partial": True, "snippet": {"isShort": True}},
            "old": {"id": "old", "_partial": True, "snippet": {"isShort": False}},
        }
        result, writes = self.cache_lookup(cached, incoming)
        self.assertEqual(list(result), ["new", "old"])
        self.assertIs(result["new"]["snippet"]["isShort"], expr2=True)
        self.assertEqual(result["old"]["snippet"]["title"], "Old")
        self.assertTrue(any("new" in write for write in writes))

    def test_fresh_partial_cache_updates_broadcast_kind(self) -> None:
        cached = {
            "event": {
                "id": "event",
                "_partial": True,
                "snippet": {"title": "Old", "channelId": "UCfixture"},
                "statistics": {"viewCount": "7"},
            }
        }
        row = typed_tile("event", "upcoming")
        tile = row["tileRenderer"]
        tile["metadata"]["tileMetadataRenderer"]["title"]["simpleText"] = "Fresh"
        tile["header"]["tileHeaderRenderer"]["thumbnail"]["thumbnails"] = None
        tile["onLongPressCommand"] = fixture.tile("ignored", [None, None])[
            "tileRenderer"
        ]["onLongPressCommand"]
        data = self.normalize(flat_page([row]), feed="live")
        self.assertEqual([item["id"] for item in data["items"]], ["event"])
        incoming = {item["id"]: item for item in data["items"]}
        self.assertIsNone(incoming["event"]["snippet"]["channelId"])
        result, writes = self.cache_lookup(cached, incoming)
        item = result["event"]
        self.assertIs(item.get("_partial"), expr2=True)
        self.assertEqual(item["snippet"].get("title"), "Fresh")
        self.assertEqual(item["snippet"].get("channelId"), "UCfixture")
        self.assertEqual(item["snippet"].get("liveBroadcastContent"), "upcoming")
        self.assertIs(item["snippet"].get("isShort"), expr2=False)
        self.assertEqual(item["statistics"], {"viewCount": "7"})
        self.assertTrue(any(write.get("event") == item for write in writes))

        ordinary = self.normalize(
            flat_page([typed_tile("event", "ordinary")]), feed="videos"
        )
        incoming = {entry["id"]: entry for entry in ordinary["items"]}
        self.assertNotIn("liveBroadcastContent", incoming["event"]["snippet"])
        for previous in ("live", "upcoming"):
            with self.subTest(previous=previous):
                stale = copy.deepcopy(result)
                stale["event"]["snippet"]["liveBroadcastContent"] = previous
                refreshed, writes = self.cache_lookup(stale, incoming)
                self.assertNotIn("liveBroadcastContent", refreshed["event"]["snippet"])
                media = self.metadata(refreshed["event"])
                self.assertEqual(
                    (media.live, media.upcoming, media.vod), (False, False, True)
                )
                self.assertTrue(
                    any(write.get("event") == refreshed["event"] for write in writes)
                )

    def test_full_cache_is_not_downgraded_by_partial_feed(self) -> None:
        cached = {
            "full": {
                "id": "full",
                "snippet": {"title": "Authoritative", "liveBroadcastContent": "none"},
                "contentDetails": {"duration": "PT90M"},
            }
        }
        incoming = {
            "full": {"id": "full", "_partial": True, "snippet": {"title": "Partial"}}
        }
        expected = copy.deepcopy(cached)
        result, writes = self.cache_lookup(cached, incoming)
        self.assertEqual(result, expected)
        self.assertFalse(writes)

    def test_partial_cache_merge_keeps_input_dictionaries_unchanged(self) -> None:
        cached = {"old": {"id": "old", "_partial": True, "snippet": {"title": "Old"}}}
        incoming = {
            "old": {"id": "old", "_partial": True, "snippet": {"isShort": False}},
            "new": {"id": "new", "_partial": True, "snippet": {"isShort": True}},
        }
        before_incoming = copy.deepcopy(incoming)
        self.cache_lookup(cached, incoming)
        self.assertEqual(incoming, before_incoming)

    def test_ordinary_feed_keeps_reels_in_their_own_section(self) -> None:
        result, calls, legacy = self.route(
            page(
                [
                    typed_tile("ordinary"),
                    typed_tile("short", "short"),
                    typed_tile("live", "live"),
                    typed_tile("upcoming", "upcoming"),
                ]
            ),
            "videos",
        )
        self.assertEqual(self.ids(result), ["ordinary", "live", "upcoming"])
        self.assertEqual(len(calls), 1)
        self.assertFalse(legacy)
        filler_paths = self.rendered[-1][0]["_post_filler"].keywords["json_path"]
        later = self.normalize(
            continuation([typed_tile("later-reel", "short"), typed_tile("later")]),
            "server-next",
            paths=filler_paths,
        )
        self.assertEqual([item["id"] for item in later["items"]], ["later"])

    def test_reel_endpoint_becomes_a_playable_normalized_item(self) -> None:
        data = self.normalize(flat_page([typed_tile("reel", "short")]))
        self.assertEqual([item["id"] for item in data["items"]], ["reel"])
        self.assertIs(data["items"][0]["snippet"].get("isShort"), expr2=True)
        self.assertIsInstance(data["items"][0]["snippet"].get("channelId"), str)
        self.assertNotIn("contentDetails", data["items"][0])
        self.assertNotIn("liveStreamingDetails", data["items"][0])

    def test_upcoming_overlay_survives_normalization(self) -> None:
        for kind in ("live", "upcoming"):
            with self.subTest(kind=kind):
                data = self.normalize(flat_page([typed_tile(kind, kind)]), feed="live")
                self.assertEqual([item["id"] for item in data["items"]], [kind])
                item = data["items"][0]
                self.assertEqual(item["snippet"].get("liveBroadcastContent"), kind)
                self.assertIs(item["snippet"].get("isShort"), expr2=False)
                self.assertNotIn("contentDetails", item)
                self.assertNotIn("liveStreamingDetails", item)

    def test_shorts_filter_uses_reel_identity_not_duration_text(self) -> None:
        result, calls, legacy = self.route(
            page([typed_tile("ordinary"), typed_tile("short", "short")]), "shorts"
        )
        self.assertEqual(self.ids(result), ["short"])
        self.assertFalse(legacy)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["post_data"]["browseId"], "FEsubscriptions")
        self.assertTrue(calls[0]["do_auth"])
        options = self.rendered[-1][1]
        self.assertEqual(
            options["item_filter"], {"live_folder": True, "shorts": True, "vod": True}
        )

    def test_live_filter_keeps_live_and_upcoming_only(self) -> None:
        result, calls, _legacy = self.route(
            page(
                [
                    typed_tile("ordinary"),
                    typed_tile("short", "short"),
                    typed_tile("live", "live"),
                    typed_tile("upcoming", "upcoming"),
                ]
            ),
            "live",
        )
        self.assertEqual(self.ids(result), ["live", "upcoming"])
        self.assertEqual(len(calls), 1)

    def test_inactive_tab_cannot_supply_specialized_items(self) -> None:
        for feed, kind in (("shorts", "short"), ("live", "upcoming")):
            with self.subTest(feed=feed):
                payload = page([typed_tile("selected")])
                tabs = payload["contents"]["tvBrowseRenderer"]["content"][
                    "tvSecondaryNavRenderer"
                ]["sections"][1]["tvSecondaryNavSectionRenderer"]["tabs"]
                tabs[0]["tabRenderer"]["content"] = subs.surface([])
                tabs[0]["tabRenderer"]["content"]["tvSurfaceContentRenderer"][
                    "content"
                ]["sectionListRenderer"]["contents"][0]["shelfRenderer"]["content"][
                    "horizontalListRenderer"
                ]["items"] = [typed_tile("unselected", kind)]
                result, calls, _legacy = self.route(payload, feed)
                self.assertEqual(self.ids(result), [])
                self.assertEqual(len(calls), 1)
                self.assertEqual(len(self.next_pages(result)), 1)
                self.assertEqual(
                    self.next_pages(result)[0].uri["params"]["page_token"],
                    "server-next",
                )

    def test_empty_filtered_page_preserves_server_continuation(self) -> None:
        for feed in ("shorts", "live"):
            with self.subTest(feed=feed):
                result, calls, _legacy = self.route(
                    page([typed_tile("ordinary")]), feed
                )
                self.assertEqual(self.ids(result), [])
                self.assertEqual(len(calls), 1)
                pages = self.next_pages(result)
                self.assertEqual(len(pages), 1)
                self.assertEqual(pages[0].uri["params"]["page_token"], "server-next")
                self.assertEqual(pages[0].uri["params"]["page"], 2)
                self.assertEqual(pages[0].uri["path"], "/subscriptions/" + feed)
                self.assertEqual(pages[0].uri["params"]["visitor"], "server-visitor")
                self.assertEqual(
                    pages[0].uri["params"]["click_tracking"], "server-click"
                )

    def test_empty_wire_page_preserves_server_continuation(self) -> None:
        for feed in ("shorts", "live"):
            with self.subTest(feed=feed):
                data = self.normalize(
                    continuation([], "server-later"), "server-next", feed=feed
                )
                self.assertEqual(data.get("nextPageToken"), "server-later")

    def test_next_page_reuses_server_token_and_scope(self) -> None:
        for feed, kind in (("shorts", "short"), ("live", "upcoming")):
            with self.subTest(feed=feed):
                result, calls, _legacy = self.route(
                    continuation([typed_tile("next-short", kind)]),
                    feed,
                    params={
                        "page": 2,
                        "page_token": "server-next",
                        "visitor": "previous-visitor",
                        "click_tracking": "previous-click",
                    },
                )
                self.assertEqual(self.ids(result), ["next-short"])
                self.assertEqual(calls[0]["post_data"]["continuation"], "server-next")
                self.assertEqual(
                    calls[0]["post_data"]["context"]["client"]["visitorData"],
                    "previous-visitor",
                )
                pages = self.next_pages(result)
                self.assertEqual(len(pages), 1)
                self.assertEqual(pages[0].uri["params"]["page_token"], "server-later")
                self.assertEqual(pages[0].uri["params"]["page"], 3)
                self.assertEqual(pages[0].uri["params"]["visitor"], "server-visitor")
                self.assertEqual(
                    pages[0].uri["params"]["click_tracking"], "server-click"
                )
                self.assertEqual(pages[0].uri["path"], "/subscriptions/" + feed)

    def test_exhausted_page_has_no_synthetic_next_page(self) -> None:
        for feed, kind in (("shorts", "short"), ("live", "upcoming")):
            with self.subTest(feed=feed):
                result, calls, _legacy = self.route(
                    page([typed_tile("short", kind)], None), feed
                )
                self.assertEqual(self.ids(result), ["short"])
                self.assertEqual(len(calls), 1)
                self.assertFalse(self.next_pages(result))

    def test_repeated_server_token_does_not_loop(self) -> None:
        for feed, kind in (("shorts", "short"), ("live", "upcoming")):
            with self.subTest(feed=feed):
                result, calls, _legacy = self.route(
                    continuation([typed_tile("short", kind)], "same"),
                    feed,
                    params={"page": 2, "page_token": "same"},
                )
                self.assertEqual(self.ids(result), ["short"])
                self.assertEqual(len(calls), 1)
                self.assertFalse(self.next_pages(result))

    def test_user_hiding_next_page_is_preserved(self) -> None:
        for feed, kind in (("shorts", "short"), ("live", "upcoming")):
            with self.subTest(feed=feed):
                result, _calls, _legacy = self.route(
                    page([typed_tile("short", kind)]),
                    feed,
                    params={"hide_next_page": True},
                )
                self.assertEqual(self.ids(result), ["short"])
                self.assertFalse(self.next_pages(result))

    def test_existing_api_specialized_routes_remain_unchanged(self) -> None:
        for feed in ("shorts", "live"):
            with self.subTest(feed=feed):
                result, calls, legacy = self.route({}, feed, api=True)
                self.assertEqual(self.ids(result), ["legacy"])
                self.assertFalse(calls)
                self.assertEqual(legacy[0]["feed_type"], feed)
                self.assertFalse(legacy[0]["do_filter"])

    def test_signed_out_and_custom_filtered_routes_remain_unchanged(self) -> None:
        for options in ({"login": False}, {"filtered": True}):
            for feed in ("shorts", "live"):
                with self.subTest(options=options, feed=feed):
                    result, calls, legacy = self.route({}, feed, **options)
                    self.assertEqual(self.ids(result), ["legacy"])
                    self.assertFalse(calls)
                    self.assertEqual(len(legacy), 1)
                    self.assertEqual(legacy[0]["feed_type"], feed)
                    self.assertEqual(
                        legacy[0]["do_filter"], options.get("filtered", False)
                    )

    def test_reel_metadata_reaches_real_video_filter(self) -> None:
        data = self.normalize(flat_page([typed_tile("short", "short")]))
        self.assertEqual([item["id"] for item in data["items"]], ["short"])
        media = self.metadata(data["items"][0])
        self.assertTrue(media.short)
        accepted, rejected = self.filter_items([media], shorts=False)
        self.assertFalse(accepted)
        self.assertEqual(rejected, [media])

    def test_explicit_non_reel_does_not_become_short_from_duration(self) -> None:
        data = self.normalize(flat_page([typed_tile("ordinary")]))
        self.assertEqual([item["id"] for item in data["items"]], ["ordinary"])
        item = data["items"][0]
        self.assertIs(item["snippet"].get("isShort"), expr2=False)
        self.assertEqual(item["snippet"].get("liveBroadcastContent"), "none")
        self.assertNotIn("contentDetails", item)
        self.assertNotIn("liveStreamingDetails", item)
        item["contentDetails"] = {"duration": "PT21S"}
        media = self.metadata(item)
        self.assertFalse(media.short)
        self.assertEqual((media.live, media.upcoming, media.vod), (False, False, True))

    def test_partial_live_and_upcoming_flags_are_not_reset_without_start_time(
        self,
    ) -> None:
        for kind in ("live", "upcoming"):
            with self.subTest(kind=kind):
                data = self.normalize(flat_page([typed_tile(kind, kind)]), feed="live")
                self.assertEqual([item["id"] for item in data["items"]], [kind])
                item = data["items"][0]
                self.assertNotIn("liveStreamingDetails", item)
                media = self.metadata(item)
                self.assertEqual(
                    (media.live, media.upcoming, media.vod),
                    (kind == "live", kind == "upcoming", False),
                )
                result, _calls, _legacy = self.route(
                    page([typed_tile(kind, kind)]), "live"
                )
                self.assertEqual(self.ids(result), [kind])
                options = self.rendered[-1][1]
                self.assertEqual(
                    options["item_filter"], {"live_folder": True, "shorts": True}
                )

    def test_full_api_duration_behavior_remains_unchanged(self) -> None:
        item = {"id": "legacy", "snippet": {}, "contentDetails": {"duration": "PT21S"}}
        self.assertTrue(self.metadata(item).short)
        for kind in ("live", "upcoming"):
            with self.subTest(kind=kind):
                item = {"id": "legacy", "snippet": {"liveBroadcastContent": kind}}
                media = self.metadata(item)
                self.assertEqual(
                    (media.live, media.upcoming, media.vod), (False, False, True)
                )
        media = self.metadata({"id": "rss", "_partial": True, "snippet": {}})
        self.assertEqual((media.live, media.upcoming, media.vod), (False, False, True))
        self.assertEqual(self.filter_items([media], vod=False), ([], [media]))

    def test_specialized_page_does_not_install_unfiltered_fillers(self) -> None:
        for feed, kind in (("shorts", "short"), ("live", "upcoming")):
            with self.subTest(feed=feed):
                result, _calls, _legacy = self.route(
                    page([typed_tile("short", kind)]), feed
                )
                self.assertEqual(self.ids(result), ["short"])
                data, options = self.rendered[-1]
                self.assertNotIn("_pre_filler", data)
                self.assertNotIn("_post_filler", data)
                self.assertIs(options.get("process_next_page"), expr2=False)

    def test_missing_reel_channel_remains_absent_scalar(self) -> None:
        row = typed_tile("reel-no-channel", "short")
        row["tileRenderer"]["onLongPressCommand"] = fixture.tile(
            "ignored", [None, None]
        )["tileRenderer"]["onLongPressCommand"]
        data = self.normalize(flat_page([row]))
        self.assertEqual([item["id"] for item in data["items"]], ["reel-no-channel"])
        self.assertIsNone(data["items"][0]["snippet"]["channelId"])

    def test_selected_tab_takes_precedence_across_navigation_sections(self) -> None:
        for feed, kind in (("videos", "ordinary"), ("shorts", "short")):
            with self.subTest(feed=feed):
                payload = page([typed_tile("selected", kind)])
                sections = payload["contents"]["tvBrowseRenderer"]["content"][
                    "tvSecondaryNavRenderer"
                ]["sections"]
                unrelated = page([typed_tile("unrelated", kind)], "unrelated-next")
                other_tab = unrelated["contents"]["tvBrowseRenderer"]["content"][
                    "tvSecondaryNavRenderer"
                ]["sections"][1]["tvSecondaryNavSectionRenderer"]["tabs"][1]
                other_tab["tabRenderer"].pop("selected")
                sections[0]["tvSecondaryNavSectionRenderer"]["tabs"] = [other_tab]
                result, _calls, _legacy = self.route(payload, feed)
                self.assertEqual(self.ids(result), ["selected"])
                if feed == "shorts":
                    next_items = self.next_pages(result)
                    self.assertEqual(len(next_items), 1)
                    self.assertEqual(
                        next_items[0].uri["params"]["page_token"], "server-next"
                    )
                else:
                    self.assertEqual(
                        self.rendered[-1][0]["nextPageToken"], "server-next"
                    )
