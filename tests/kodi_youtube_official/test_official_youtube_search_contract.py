# Copyright (C) 2026 alex-mextner
"""Pinned public search/client/pagination behavior with invented server data."""

from __future__ import annotations

import ast
import copy
import hashlib
import importlib.util
import inspect
import json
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
    "youtube_search_fixture",
    Path(__file__).with_name("test_official_youtube_recommendations_contract.py"),
)
if _SPEC is None or _SPEC.loader is None:
    message = "Recommendation fixture is unavailable"
    raise ImportError(message)
fixture = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(fixture)
PREFIX = fixture.PREFIX
EXTRA_HASHES = {
    "youtube/provider.py": {
        "7cc8c4c161cde7d5abfc2d2fef440e784c1b51635f9e64739feaa779035e958a",
        "97e89428aeb5843ffe9cfd5833162594c710f23a3fcb70cb4412674743382cfe",
    },
    "youtube/helper/v3.py": {
        "e7acac1aded2e0182ee7b32c71569cc07b05e38da040ea63ba22d2d67a1e7b80"
    },
    "kodion/items/next_page_item.py": {
        "24d8e07e6d199a8c94f62b09ab6d7ae0788935629567c377b3c397332828eeb4"
    },
    "kodion/context/xbmc/xbmc_context.py": {
        "323f8d58dccc6379efa7c5a5303914e9f7210c9a14f39545007651daf80f38d6"
    },
}


class DirectoryBoundary:
    """Capture Kodi directory objects while retaining the real page constructor."""

    def __init__(self, name: str, uri: Any, **_kwargs: Any) -> None:
        self.name, self.uri = name, uri

    def add_context_menu(self, _items: Any) -> None:
        pass


class Menus:
    """Replace unrelated GUI menu construction."""

    def __getattr__(self, _name: str) -> Any:
        """Ignore only unrelated GUI menu construction."""
        return lambda *_args, **_kwargs: None


class MediaBoundary(fixture.FixtureMedia):
    """Represent final Kodi media at the existing renderer boundary."""

    short = False
    live = False
    upcoming = False
    completed = False
    vod = True
    callback = None

    def set_filter_reason(self, value: str) -> None:
        self.filter_reason = value


class NullLog:
    """Allow the normal upstream logger without producing fixture log output."""

    debugging = False
    verbose_logging = False

    def __getattr__(self, _name: str) -> Any:
        """Accept upstream logging methods without side effects."""
        return lambda *_args, **_kwargs: None


def definition_names(node: ast.AST) -> set[str]:
    """Names bound by the pinned source definitions used by the harness."""
    if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
        return {node.name}
    if isinstance(node, ast.Assign):
        return {target.id for target in node.targets if isinstance(target, ast.Name)}
    return set()


def definition_map(nodes: list[ast.stmt]) -> dict[str, ast.AST]:
    return {name: node for node in nodes for name in definition_names(node)}


def loaded_names(node: ast.AST) -> set[str]:
    return {
        child.id
        for child in ast.walk(node)
        if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load)
    }


def member_references(node: ast.AST) -> set[str]:
    return {
        child.attr
        for child in ast.walk(node)
        if isinstance(child, ast.Attribute)
        and isinstance(child.value, ast.Name)
        and child.value.id in {"self", "cls"}
    }


def source_closure(
    tree: ast.Module,
    original: ast.ClassDef,
    roots: set[str],
    boundaries: set[str],
    namespace: dict[str, Any],
) -> tuple[set[str], set[str]]:
    """Follow the actual class and module dependencies without fixed helper names."""
    members, module = definition_map(original.body), definition_map(tree.body)
    module.pop(original.name, None)
    wanted, top_wanted = set(roots), set()
    pending = [members[key] for key in roots]
    while pending:
        node = pending.pop()
        member_deps = (member_references(node) & members.keys()) - wanted - boundaries
        top_deps = (loaded_names(node) & module.keys()) - top_wanted - namespace.keys()
        wanted.update(member_deps)
        top_wanted.update(top_deps)
        pending.extend(members[key] for key in member_deps)
        pending.extend(module[key] for key in top_deps)
    return wanted, top_wanted


def import_bindings(tree: ast.Module) -> set[str]:
    return {
        alias.asname or alias.name.split(".")[0]
        for node in tree.body
        if isinstance(node, (ast.Import, ast.ImportFrom))
        for alias in node.names
    }


def verify_injected_bindings(
    tree: ast.Module, definitions: list[ast.AST], namespace: dict[str, Any]
) -> None:
    """Injected external boundaries cannot mask missing production names."""
    used = set().union(*(loaded_names(node) for node in definitions)) & namespace.keys()
    bindings = definition_map(tree.body).keys() | import_bindings(tree)
    missing = used - bindings - {"__name__", "__builtins__"}
    if missing:
        message = "Unbound injected production names: " + repr(sorted(missing))
        raise AssertionError(message)


def import_origins(tree: ast.Module, name: str) -> set[tuple[int, str | None]]:
    return {
        (node.level, node.module)
        for node in tree.body
        if isinstance(node, ast.ImportFrom)
        and any((alias.asname or alias.name) == name for alias in node.names)
    }


def load_class(
    tree: ast.Module,
    name: str,
    roots: set[str],
    boundaries: set[str],
    namespace: dict[str, Any],
) -> type:
    """Load the actual source closure; external effects remain supplied boundaries."""
    original = next(
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == name
    )
    wanted, top_wanted = source_closure(tree, original, roots, boundaries, namespace)
    selected = copy.deepcopy(original)
    selected.bases = [
        base
        for base in original.bases
        if isinstance(base, ast.Name) and base.id in namespace
    ]
    selected.keywords, selected.decorator_list = [], []
    selected.body = [node for node in original.body if definition_names(node) & wanted]
    top_nodes = [node for node in tree.body if definition_names(node) & top_wanted]
    definitions = [*top_nodes, selected]
    verify_injected_bindings(tree, definitions, namespace)
    exec(  # noqa: S102 - hash-pinned upstream definitions; external boundaries only.
        compile(
            ast.Module(body=definitions, type_ignores=[]),
            "pinned/search-class",
            "exec",
        ),
        namespace,
    )
    return namespace[name]


def api_request_signature(tree: ast.Module) -> inspect.Signature:
    """Bind call spelling to the real public API without executing its body."""
    method = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == "api_request"
    )
    signature_only = copy.deepcopy(method)
    signature_only.body, signature_only.decorator_list = [ast.Pass()], []
    module = ast.fix_missing_locations(
        ast.Module(body=[signature_only], type_ignores=[])
    )
    namespace: dict[str, Any] = {}
    exec(  # noqa: S102 - pinned signature with a pass body and literal defaults.
        compile(module, "pinned/api-request-signature", "exec"), namespace
    )
    return inspect.signature(namespace["api_request"])


def load_paging(tree: ast.Module, namespace: dict[str, Any]) -> Any:
    """Keep real response iteration and native next-page decisions."""
    allowed = {"response_to_items", "_parse_kind", "pre_fill", "post_fill"}
    definitions = [
        node
        for node in tree.body
        if (
            (isinstance(node, ast.FunctionDef) and node.name in allowed)
            or (
                isinstance(node, ast.Assign)
                and any(
                    isinstance(target, ast.Name)
                    and target.id == "_KNOWN_RESPONSE_KINDS"
                    for target in node.targets
                )
            )
        )
    ]
    exec(  # noqa: S102 - pinned paging functions; Kodi item creation is the boundary.
        compile(
            ast.Module(body=definitions, type_ignores=[]),
            "pinned/search-paging",
            "exec",
        ),
        namespace,
    )
    return namespace["response_to_items"]


def video_id(item: dict[str, Any]) -> str | None:
    identifier = item.get("id")
    if item.get("kind") == "youtube#searchResult":
        if (
            not isinstance(identifier, dict)
            or identifier.get("kind") != "youtube#video"
        ):
            return None
        identifier = identifier.get("videoId")
    elif item.get("kind") != "youtube#video":
        return None
    return identifier if isinstance(identifier, str) else None


def lockup(
    identifier: str, *, short: bool = False, live: bool = False
) -> dict[str, Any]:
    """Observed lockup paths; every identifier, title and URL here is invented."""
    endpoint = "reelWatchEndpoint" if short else "watchEndpoint"
    return {
        "lockupViewModel": {
            "contentId": "unselected-content-id",
            "contentType": "LOCKUP_CONTENT_TYPE_SHORT"
            if short
            else "LOCKUP_CONTENT_TYPE_VIDEO",
            "metadata": {
                "lockupMetadataViewModel": {
                    "title": {"content": "Fixture " + identifier},
                    "metadata": {"contentMetadataViewModel": {"metadataRows": []}},
                }
            },
            "contentImage": {
                "thumbnailViewModel": {
                    "image": {
                        "sources": [
                            {
                                "url": "https://example.invalid/" + identifier + ".jpg",
                                "width": 640,
                                "height": 360,
                            }
                        ]
                    },
                    "overlays": [
                        {
                            "thumbnailBottomOverlayViewModel": {
                                "badges": [
                                    {
                                        "thumbnailBadgeViewModel": {
                                            "badgeStyle": (
                                                "THUMBNAIL_OVERLAY_BADGE_STYLE_LIVE"
                                                if live
                                                else "THUMBNAIL_OVERLAY_BADGE_STYLE_DEFAULT"
                                            ),
                                            "text": "Fixture badge",
                                        }
                                    }
                                ]
                            }
                        }
                    ]
                    if not short
                    else [],
                }
            },
            "rendererContext": {
                "commandContext": {
                    "onTap": {"innertubeCommand": {endpoint: {"videoId": identifier}}},
                    "onLongPress": {
                        "innertubeCommand": {
                            "watchEndpoint": {"videoId": "unselected-menu-id"}
                        }
                    },
                }
            },
        }
    }


def page(
    rows: list[dict[str, Any]],
    cursor: str | None = "server-next",
    *,
    later: bool = False,
) -> dict[str, Any]:
    shelf = {
        "shelfRenderer": {
            "content": {
                "horizontalListRenderer": {
                    "items": rows,
                    "continuations": [
                        {
                            "nextContinuationData": {
                                "continuation": cursor,
                                "clickTrackingParams": "fixture-click",
                            }
                        }
                    ]
                    if cursor
                    else [],
                }
            }
        }
    }
    section = {
        "contents": [
            {
                "unrelatedRenderer": {
                    "nested": lockup("unselected-unrelated-id"),
                    "nextContinuationData": {"continuation": "unrelated-cursor"},
                }
            },
            shelf,
        ]
    }
    return (
        {"continuationContents": {"sectionListContinuation": section}}
        if later
        else {"contents": {"sectionListRenderer": section}}
    )


class SearchContract(unittest.TestCase):
    """Exercise public methods, actual v3 pagination and strict wire boundaries."""

    rendered: ClassVar[list[tuple[dict[str, Any], dict[str, Any]]]] = []

    @classmethod
    def setUpClass(cls) -> None:
        configured = os.environ.get("KODI_YOUTUBE_SEARCH_ZIP")
        if not configured:
            message = "Dedicated hosted contract archive is required"
            raise unittest.SkipTest(message)
        archive_path = Path(configured)
        cls.upstream = fixture.load_upstream(archive_path)
        trees = fixture.source_trees(archive_path)
        with zipfile.ZipFile(archive_path) as archive:
            for relative, accepted in EXTRA_HASHES.items():
                raw = archive.read(PREFIX + relative)
                if hashlib.sha256(raw).hexdigest() not in accepted:
                    message = "Unrecognized upstream search source: " + relative
                    raise ValueError(message)
                trees[relative] = ast.parse(raw)
        namespace = {
            "__name__": "pinned.search",
            "logging": SimpleNamespace(getLogger=lambda *_args: NullLog()),
            "partial": partial,
            "json": json,
            "string_type": str,
            "re_compile": re.compile,
            "DirectoryItem": DirectoryBoundary,
            "MediaItem": MediaBoundary,
            "PAGE": "page",
            "ITEMS_PER_PAGE": "items_per_page",
            "ITEM_FILTER": "item_filter",
            "HIDE_NEXT_PAGE": "hide_next_page",
            "HIDE_FOLDERS": "hide_folders",
            "HIDE_VIDEOS": "hide_videos",
            "HIDE_CHANNELS": "hide_channels",
            "HIDE_PLAYLISTS": "hide_playlists",
            "HIDE_LIVE": "hide_live",
            "CHANNEL_ID": "channel_id",
            "INCOGNITO": "incognito",
            "FOLDER_URI": "folder_uri",
            "CONTENT": SimpleNamespace(VIDEO_CONTENT="videos", LIST_CONTENT="files"),
            "PATHS": SimpleNamespace(
                RECOMMENDATIONS="/recommendations",
                RELATED_VIDEOS="/related",
                VIRTUAL_PLAYLIST="/playlist",
                SEARCH="/search",
            ),
            "menu_items": Menus(),
            "_log": fixture.FixtureLog(),
            "_process_list_response": cls.media_items,
        }
        definitions = [
            node
            for node in trees["youtube/helper/utils.py"].body
            if isinstance(node, ast.FunctionDef) and node.name == "filter_videos"
        ]
        exec(  # noqa: S102 - exact pinned filter with real media flags.
            compile(
                ast.Module(body=definitions, type_ignores=[]),
                "pinned/search-filter",
                "exec",
            ),
            namespace,
        )
        cls.next_item = load_class(
            trees["kodion/items/next_page_item.py"],
            "NextPageItem",
            {"__init__", "create_page_token"},
            set(),
            {**namespace},
        )
        namespace["NextPageItem"] = cls.next_item
        cls.real_paging = staticmethod(
            load_paging(trees["youtube/helper/v3.py"], namespace)
        )
        namespace["v3"] = SimpleNamespace(response_to_items=cls.capture)
        cls.data = load_class(
            trees["youtube/client/data_client.py"],
            "YouTubeDataClient",
            {"search_with_params"},
            {
                "get_channel_by_identifier",
                "api_request",
                "v3_api_available",
                "max_results",
            },
            {**namespace},
        )
        cls.request_signature = api_request_signature(
            trees["youtube/client/data_client.py"]
        )
        cls.data.json_traverse = cls.upstream.parser.json_traverse
        cls.data.V1_API_URL = cls.upstream.parser.V1_API_URL
        cls.provider = load_class(
            trees["youtube/provider.py"],
            "Provider",
            {"on_search_run"},
            {"get_client", "on_uri2addon"},
            namespace,
        )
        cls.search_params = ast.literal_eval(
            next(
                node.value
                for node in ast.walk(trees["kodion/context/xbmc/xbmc_context.py"])
                if isinstance(node, ast.Assign)
                and any(
                    isinstance(target, ast.Name) and target.id == "SEARCH_PARAMS"
                    for target in node.targets
                )
            )
        )
        cls.check_provider_imports(trees["youtube/provider.py"])

    @classmethod
    def check_provider_imports(cls, tree: ast.Module) -> None:
        """Do not let injected paging names hide missing production imports."""
        used = loaded_names(tree)
        for name, module in {
            "NextPageItem": "kodion.items",
            "HIDE_NEXT_PAGE": "kodion.constants",
        }.items():
            if name in used and import_origins(tree, name) != {(2, module)}:
                message = "Unexpected production import for " + name
                raise AssertionError(message)

    @classmethod
    def media_items(
        cls, _provider: Any, _context: Any, json_data: dict[str, Any], **_kwargs: Any
    ) -> tuple[list[MediaBoundary], bool]:
        """Replace final Kodi item/enrichment work; pagination remains upstream."""
        result = []
        for item in json_data.get("items") or []:
            identifier = video_id(item)
            if not identifier:
                continue
            snippet = item.get("snippet") or {}
            media = MediaBoundary(identifier, None, snippet.get("title", ""))
            media.short = snippet.get("isShort") is True
            media.live = snippet.get("liveBroadcastContent") == "live"
            media.upcoming = snippet.get("liveBroadcastContent") == "upcoming"
            media.vod = not (media.live or media.upcoming)
            result.append(media)
        return result, False

    @classmethod
    def capture(
        cls, provider: Any, context: Any, json_data: dict[str, Any], **kwargs: Any
    ) -> list[Any]:
        cls.rendered.append((copy.deepcopy(json_data), dict(kwargs)))
        return cls.real_paging(provider, context, json_data, **kwargs)

    def setUp(self) -> None:
        type(self).rendered = []
        self.calls = []
        self.history = []

    def prepare(
        self,
        payload: dict[str, Any],
        *,
        api: bool = False,
        safety: str = "moderate",
        params: dict[str, Any] | None = None,
        legacy: dict[str, Any] | None = None,
        **render_options: Any,
    ) -> tuple[Any, Any, Any]:
        unknown = render_options.keys() - {"user_filter", "container_uri"}
        if unknown:
            message = "Unknown renderer fixture option: " + repr(sorted(unknown))
            raise TypeError(message)
        user_filter = render_options.get("user_filter")
        container_uri = render_options.get("container_uri")
        values = {"q": "fireplace", "hide_folders": True, **(params or {})}
        legacy_response = (
            {
                "kind": "youtube#searchListResponse",
                "items": [
                    {
                        "kind": "youtube#searchResult",
                        "id": {"kind": "youtube#video", "videoId": "legacy"},
                        "snippet": {"title": "Legacy"},
                    }
                ],
            }
            if legacy is None
            else legacy
        )

        def request(*args: Any, **kwargs: Any) -> dict[str, Any]:
            bound = self.request_signature.bind(None, *args, **kwargs)
            call = copy.deepcopy(dict(bound.arguments))
            call.pop("self")
            call.update(call.pop("kwargs", {}))
            for name in ("client", "method"):
                call.setdefault(name, self.request_signature.parameters[name].default)
            self.calls.append(call)
            return copy.deepcopy(payload if call["client"] == "tv" else legacy_response)

        def cached(fn: Any, _ttl: int, **kwargs: Any) -> Any:
            kwargs.pop("_refresh", None)
            return fn(**kwargs)

        def item_filter(**kwargs: Any) -> dict[str, Any]:
            return {
                **(user_filter or {}),
                **(kwargs.get("update") or {}),
                "exclude": kwargs.get("exclude"),
            }

        settings = SimpleNamespace(
            safe_search=lambda: safety,
            items_per_page=lambda: 50,
            item_filter=item_filter,
        )
        context = SimpleNamespace(
            SEARCH_PARAMS=self.search_params,
            get_params=lambda: values,
            get_param=lambda name, default=None: values.get(name, default),
            get_settings=lambda: settings,
            get_path=lambda: "/search/",
            is_plugin_path=lambda value: value.startswith("plugin://"),
            localize=lambda value, *_args: value,
            refresh_requested=lambda: False,
            get_function_cache=lambda: SimpleNamespace(
                ONE_MINUTE=60, ONE_MONTH=30, run=cached
            ),
            get_search_history=lambda: SimpleNamespace(
                add_item=lambda data: self.history.append(copy.deepcopy(data))
            ),
            get_ui=lambda: SimpleNamespace(
                create_progress_dialog=lambda **_kwargs: nullcontext(None),
                get_container_info=lambda _name: container_uri,
                bold=lambda text: text,
            ),
            create_uri=lambda path, params=None: {
                "path": path,
                "params": dict(params or {}),
            },
        )
        client = self.data()
        client._context = context
        client._region, client._language = "RS", "ru_RU"
        client.logged_in = True
        client.v3_api_available = lambda: api
        client.max_results = lambda: 50
        client.api_request = request
        client.get_channel_by_identifier = lambda identifier, **_kwargs: identifier
        provider = self.provider()
        provider.get_client = lambda _context: client
        provider.CACHE_TO_DISC = "cache_to_disc"
        provider.CONTENT_TYPE = "content_type"
        provider.FALLBACK, provider.POST_RUN = "fallback", "post_run"
        return client, provider, context

    def search(
        self,
        payload: dict[str, Any],
        params: dict[str, Any] | None = None,
        **options: Any,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        client, _provider, _context = self.prepare(payload, **options)
        return client.search_with_params(
            {"q": "fireplace", "type": "video", **(params or {})}
        )

    def provider_search(self, payload: dict[str, Any], **options: Any) -> list[Any]:
        _client, provider, context = self.prepare(payload, **options)
        result, _options = provider.on_search_run(context)
        return result

    def assert_tv_request(self, body: dict[str, Any]) -> None:
        self.assertEqual(len(self.calls), 1)
        call = self.calls[0]
        self.assertEqual((call.get("client"), call.get("method")), ("tv", "POST"))
        self.assertEqual(call.get("path"), "search")
        self.assertIn(call.get("url"), (None, self.upstream.parser.V1_API_URL))
        self.assertIn(call.get("do_auth"), (None, True))
        self.assertEqual(call.get("post_data"), body)
        self.assertLessEqual(
            call.keys(),
            {"client", "method", "path", "url", "post_data", "do_auth", "cache"},
        )

    def assert_api_request(self) -> dict[str, Any]:
        self.assertEqual(len(self.calls), 1)
        call = self.calls[0]
        self.assertEqual((call.get("client"), call.get("method")), ("v3", "GET"))
        self.assertEqual(call.get("path"), "search")
        self.assertNotIn("post_data", call)
        return call["params"]

    def ids(self, result: list[Any]) -> list[str]:
        return [item.video_id for item in result if isinstance(item, MediaBoundary)]

    def next_pages(self, result: list[Any]) -> list[Any]:
        return [item for item in result if isinstance(item, self.next_item)]

    def test_default_query_uses_existing_authenticated_tv_client(self) -> None:
        query = "камин | fireplace"
        params, data = self.search(page([lockup("ordinary")]), {"q": query})
        self.assert_tv_request({"query": query})
        self.assertEqual(
            [video_id(item) for item in data.get("items", [])], ["ordinary"]
        )
        self.assertEqual(params.get("q"), query)

    def test_lockup_fields_use_only_selected_playback_endpoints(self) -> None:
        ignored = lockup("not-playable")
        ignored["lockupViewModel"]["rendererContext"]["commandContext"]["onTap"] = {
            "innertubeCommand": {"browseEndpoint": {"browseId": "UCfixture"}}
        }
        payload = page([lockup("ordinary"), ignored])
        shelves = payload["contents"]["sectionListRenderer"]["contents"]
        for row in (
            lockup("second"),
            lockup("broadcast", live=True),
            lockup("reel", short=True),
        ):
            shelves.append(
                page([row], None)["contents"]["sectionListRenderer"]["contents"][1]
            )
        _params, data = self.search(payload)
        self.assertEqual(
            [video_id(item) for item in data.get("items", [])],
            ["ordinary", "second", "broadcast", "reel"],
        )
        self.assertIn(
            data["kind"], {"youtube#videoListResponse", "youtube#searchListResponse"}
        )
        for item, identifier, short in zip(
            data["items"],
            ("ordinary", "second", "broadcast", "reel"),
            (False, False, False, True),
            strict=True,
        ):
            with self.subTest(identifier=identifier):
                self.assertIn(
                    (item["kind"], item["id"]),
                    (
                        ("youtube#video", identifier),
                        (
                            "youtube#searchResult",
                            {"kind": "youtube#video", "videoId": identifier},
                        ),
                    ),
                )
                self.assertIs(item.get("_partial"), expr2=True)
                self.assertEqual(item["snippet"]["title"], "Fixture " + identifier)
                self.assertIs(item["snippet"].get("isShort"), short)
                self.assertEqual(
                    item["snippet"].get("liveBroadcastContent") == "live",
                    identifier == "broadcast",
                )
                self.assertIsNone(item["snippet"].get("channelId"))
                self.assertEqual(
                    item["snippet"]["thumbnails"],
                    [
                        {
                            "url": "https://example.invalid/" + identifier + ".jpg",
                            "width": 640,
                            "height": 360,
                        }
                    ],
                )
                self.assertNotIn("contentDetails", item)
                self.assertNotIn("liveStreamingDetails", item)
        self.assertEqual(data.get("nextPageToken"), "server-next")

    def test_continuation_uses_server_token_without_query(self) -> None:
        _params, data = self.search(
            page([lockup("later")], "server-later", later=True),
            {"pageToken": "opaque/server+token=="},
        )
        self.assert_tv_request({"continuation": "opaque/server+token=="})
        self.assertEqual([video_id(item) for item in data.get("items", [])], ["later"])
        self.assertEqual(data.get("nextPageToken"), "server-later")

    def test_provider_preserves_empty_page_continuation(self) -> None:
        ignored = lockup("not-playable")
        ignored["lockupViewModel"]["rendererContext"]["commandContext"]["onTap"] = {}
        cases = (
            ([], {}, False),
            ([ignored], {}, False),
            ([lockup("ordinary")], {"params": {"exclude": ["ordinary"]}}, False),
            ([lockup("reel", short=True)], {"user_filter": {"shorts": False}}, False),
            ([], {"params": {"page": 2, "page_token": "server-previous"}}, True),
            ([], {"params": {"hide_folders": False}}, False),
        )
        for rows, options, later in cases:
            with self.subTest(options=options, later=later, rows=len(rows)):
                self.calls = []
                result = self.provider_search(page(rows, later=later), **options)
                self.assert_tv_request(
                    {"continuation": "server-previous"}
                    if later
                    else {"query": "fireplace"}
                )
                self.assertEqual(self.ids(result), [])
                pages = self.next_pages(result)
                self.assertEqual(len(pages), 1)
                self.assertEqual(pages[0].uri["params"]["page_token"], "server-next")
                self.assertEqual(pages[0].uri["params"]["page"], 3 if later else 2)
                self.assertEqual(pages[0].uri["params"]["q"], "fireplace")
                self.assertEqual(pages[0].uri["path"], "/search/")

    def test_provider_next_page_keeps_query_and_scope(self) -> None:
        for later, with_live in (
            (False, False),
            (False, True),
            (True, False),
            (True, True),
        ):
            with self.subTest(later=later, with_live=with_live):
                self.calls = []
                params = {"page": 2, "page_token": "server-previous"} if later else {}
                result = self.provider_search(
                    page(
                        ([lockup("broadcast", live=True)] if with_live else [])
                        + [lockup("ordinary")],
                        later=later,
                    ),
                    params=params,
                )
                self.assertEqual(self.ids(result), ["ordinary"])
                self.assert_tv_request(
                    {"continuation": "server-previous"}
                    if later
                    else {"query": "fireplace"}
                )
                pages = self.next_pages(result)
                self.assertEqual(len(pages), 1)
                self.assertEqual(pages[0].uri["params"]["page_token"], "server-next")
                self.assertEqual(pages[0].uri["params"]["page"], 3 if later else 2)
                self.assertEqual(pages[0].uri["params"]["q"], "fireplace")
                self.assertEqual(pages[0].uri["path"], "/search/")
                self.assertEqual(self.history[-1]["q"], "fireplace")

    def test_provider_exhausted_page_has_no_synthetic_next(self) -> None:
        for rows in ([lockup("ordinary")], []):
            for container in (None, "plugin://plugin.video.youtube/search/?q=fixture"):
                with self.subTest(rows=len(rows), container=container):
                    self.calls = []
                    result = self.provider_search(
                        page(rows, None, later=True),
                        params={"page": 2, "page_token": "server-previous"},
                        container_uri=container,
                    )
                    self.assertEqual(self.ids(result), ["ordinary"] if rows else [])
                    self.assertFalse(self.next_pages(result))
                    self.assert_tv_request({"continuation": "server-previous"})

    def test_provider_repeated_cursor_has_no_next(self) -> None:
        for rows in ([lockup("ordinary")], []):
            for container in (None, "plugin://plugin.video.youtube/search/?q=fixture"):
                with self.subTest(rows=len(rows), container=container):
                    self.calls = []
                    result = self.provider_search(
                        page(rows, "same", later=True),
                        params={"page": 2, "page_token": "same"},
                        container_uri=container,
                    )
                    self.assertEqual(self.ids(result), ["ordinary"] if rows else [])
                    self.assertFalse(self.next_pages(result))
                    self.assert_tv_request({"continuation": "same"})

    def test_provider_honors_hidden_next_page(self) -> None:
        for rows in ([lockup("ordinary")], []):
            with self.subTest(rows=len(rows)):
                self.calls = []
                result = self.provider_search(
                    page(rows), params={"hide_next_page": True}
                )
                self.assertEqual(self.ids(result), ["ordinary"] if rows else [])
                self.assertFalse(self.next_pages(result))
                self.assert_tv_request({"query": "fireplace"})

    def test_configured_data_api_search_remains_unchanged(self) -> None:
        _params, data = self.search({}, api=True)
        sent = self.assert_api_request()
        self.assertEqual(sent["q"], "fireplace")
        self.assertEqual(sent["type"], "video")
        self.assertEqual(sent["safeSearch"], "moderate")
        self.assertEqual([video_id(item) for item in data["items"]], ["legacy"])
        for items, params, visible in (
            ([], {}, False),
            (data["items"], {"exclude": ["legacy"]}, False),
            (data["items"], {}, True),
        ):
            with self.subTest(items=len(items), params=params, visible=visible):
                self.calls = []
                result = self.provider_search(
                    {},
                    api=True,
                    params=params,
                    legacy={
                        "kind": "youtube#searchListResponse",
                        "items": items,
                        "nextPageToken": "api-next",
                    },
                )
                if visible:
                    self.assertEqual(self.ids(result), ["legacy"])
                    pages = self.next_pages(result)
                    self.assertEqual(len(pages), 1)
                    self.assertEqual(pages[0].uri["params"]["page_token"], "api-next")
                    self.assertEqual(pages[0].uri["params"]["page"], 2)
                else:
                    self.assertEqual(result, [])
                self.assert_api_request()

    def test_explicit_unsupported_filters_remain_on_data_api(self) -> None:
        for params in (
            {"channelId": "UCfixture"},
            {"eventType": "live"},
            {"type": "channel"},
            {"type": "playlist"},
            {"order": "date"},
            {"videoDuration": "long"},
            {"publishedAfter": "2025-01-01T00:00:00Z"},
        ):
            with self.subTest(params=params):
                self.calls = []
                self.search({}, params)
                sent = self.assert_api_request()
                for key, value in params.items():
                    self.assertEqual(sent[key], value)

    def test_strict_setting_never_uses_tv_fallback(self) -> None:
        self.search({}, safety="strict")
        self.assertEqual(self.assert_api_request()["safeSearch"], "strict")

    def test_explicit_safety_parameters_remain_on_data_api(self) -> None:
        for safety in ("none", "moderate", "strict"):
            with self.subTest(safety=safety):
                self.calls = []
                self.search({}, {"safeSearch": safety})
                self.assertEqual(self.assert_api_request()["safeSearch"], safety)

    def test_input_query_parameters_are_not_mutated(self) -> None:
        client, _provider, _context = self.prepare(page([lockup("ordinary")]))
        params = {
            "q": "камин | fireplace",
            "type": "video",
            "pageToken": "server-previous",
        }
        before = copy.deepcopy(params)
        client.search_with_params(params)
        self.assertEqual(params, before)

    def test_absent_response_does_not_create_results(self) -> None:
        client, _provider, _context = self.prepare({}, legacy={})
        _params, data = client.search_with_params({"q": "fireplace", "type": "video"})
        self.assertFalse(data)
        self.assertEqual(len(self.calls), 1)
