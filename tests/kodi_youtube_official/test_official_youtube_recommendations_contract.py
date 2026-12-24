# Copyright (C) 2026 alex-mextner
"""Exercise pinned upstream recommendation parsing and real fallback consumers."""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import os
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any

REPOSITORY = Path(__file__).resolve().parents[2]
_REPAIR_SPEC = importlib.util.spec_from_file_location(
    "youtube_official_repair",
    REPOSITORY / "scripts/host/build_youtube_official_repair.py",
)
if _REPAIR_SPEC is None or _REPAIR_SPEC.loader is None:
    message = "Pinned repair builder loader is unavailable"
    raise ImportError(message)
repair = importlib.util.module_from_spec(_REPAIR_SPEC)
_REPAIR_SPEC.loader.exec_module(repair)

PREFIX = "plugin.video.youtube/resources/lib/youtube_plugin/"
UPSTREAM_SHA = "2baa7f389816e961f2a509f639c5788ea1a8f9ce95bcd551916bb34df82e2da3"
HASHES = {
    "youtube/client/request_client.py": {
        "816df34a46408456e4f3e95a24c6f4d8c3d267dfd737dfba9a2a3194c42aec0e",
        "37cde90c2e01c629d1c20809f17110fba5ef8c19d0d1aa6b7236a645f52b30da",
    },
    "youtube/client/data_client.py": {
        "afc4fb046bfb65a3a78241ed0449756ef273ec6d0f7b56d26df32b8e08b5a127",
        "d658a04acfa1e881b192e7a3174ca4222cf25f4022fb4c0ededfa8c25ffc8a19",
    },
    "youtube/helper/resource_manager.py": {
        "e8c2bd0c5e573f35c24db5f3a022d5c232302fcf6e1ce12c6fd62bf334b04e90",
        "0adee28678f0911cd09581bdb0815fdafb5bcb4841dc8bd3c43869fe8b3f33da",
        "0d1f74cdfd7ed4e4d39aa782e7cb3ac7325ef51365fca17ed0088e674bbb922d",
    },
    "youtube/helper/utils.py": {
        "3ca9d11556340828be10582056fe62afb0ff87bc4b354a14ddcfc1e1e9269259",
        "7c9bde60f65ee8b13ed947c770cf93b274ba668fc09b9d7ef1564a9359b2f96a",
    },
    "kodion/items/xbmc/xbmc_items.py": {
        "e972638558a10405beb6a90a6217b2940e909c07e237862dc6b14aea44afdb0b"
    },
    "kodion/constants/__init__.py": {
        "71d0bec6e5755220107c37d7f411ba01dcabfd6c1a392b32e4afcd17c319d152"
    },
}


class FixtureLog:
    """External logging has no effect on the metadata contract."""

    debugging = False

    def debug(self, *_args: object, **_kwargs: object) -> None:
        pass


class FixtureMedia:
    """Only neutral optional metadata; channel identity remains unmodified."""

    playable = True
    live = False
    subscription_id = None
    playlist_id = None
    playlist_item_id = None
    bookmark_id = None
    subtitles = None

    def __init__(self, video_id: str, channel_id: object, title: str) -> None:
        self.video_id = video_id
        self.channel_id = channel_id
        self.title = title

    def get_uri(self) -> str:
        return "plugin://plugin.video.youtube/play/?video_id=" + self.video_id

    def get_name(self) -> str:
        return self.title

    def get_duration(self) -> int:
        return 0

    def __getattr__(self, name: str) -> Any:
        """Return absent optional metadata, without altering identity fields."""
        if name.startswith("get_"):
            return lambda *_args, **_kwargs: None
        raise AttributeError(name)


class FixtureVideoInfoTag:
    """Kodi stores the title separately from the ListItem properties."""

    title = None

    def setTitle(self, title: str) -> None:  # noqa: N802 - exact Kodi API spelling.
        self.title = title


class FixtureListItem:
    """Capture the real upstream property assignment at the Kodi API boundary."""

    def __init__(self, **kwargs: object) -> None:
        self.arguments = kwargs
        self.properties: dict[str, object] = {}
        self.art: dict[str, object] = {}
        self.video_info = FixtureVideoInfoTag()

    def getVideoInfoTag(self) -> FixtureVideoInfoTag:  # noqa: N802 - exact external Kodi API spelling.
        return self.video_info

    def setArt(self, art: dict[str, object]) -> None:  # noqa: N802 - exact external Kodi API spelling.
        self.art = art

    def setProperties(self, properties: dict[str, object]) -> None:  # noqa: N802 - exact external Kodi API spelling.
        self.properties = properties


def selected_class(
    tree: ast.Module,
    name: str,
    fields: set[str],
    methods: set[str],
    namespace: dict[str, Any],
) -> type:
    """Execute exact pinned methods, replacing only unrelated inheritance."""
    original = next(
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == name
    )
    body = [
        node
        for node in original.body
        if (
            isinstance(node, ast.Assign)
            and any(
                isinstance(target, ast.Name) and target.id in fields
                for target in node.targets
            )
        )
        or (isinstance(node, ast.FunctionDef) and node.name in methods)
    ]
    wrapped = ast.Module(
        body=[
            ast.ClassDef(
                name=name,
                bases=[],
                keywords=[],
                body=body,
                decorator_list=[],
                type_params=[],
            )
        ],
        type_ignores=[],
    )
    code = compile(
        ast.fix_missing_locations(wrapped), "pinned-upstream/" + name, "exec"
    )
    exec(code, namespace)  # noqa: S102 - all input files have exact allowlisted source hashes.
    return namespace[name]


def source_trees(archive_path: Path) -> dict[str, ast.Module]:
    """Reject any changed source not explicitly included in the fixture pins."""
    trees = {}
    with zipfile.ZipFile(archive_path) as archive:
        for relative, allowed in HASHES.items():
            raw = archive.read(PREFIX + relative)
            if hashlib.sha256(raw).hexdigest() not in allowed:
                message = "Unrecognized upstream source: " + relative
                raise ValueError(message)
            trees[relative] = ast.parse(raw)
    return trees


def load_upstream(archive_path: Path) -> SimpleNamespace:
    """Keep parser, browse producer, cache fallback and both consumers real."""
    trees = source_trees(archive_path)
    namespace: dict[str, Any] = {
        "range_type": range,
        "logging": FixtureLog(),
        "MediaItem": FixtureMedia,
        "VideoItem": FixtureMedia,
        "AudioItem": type("FixtureAudio", (), {}),
        "xbmc": SimpleNamespace(PLAYLIST_MUSIC=0, PLAYLIST_VIDEO=1),
        "xbmcgui": SimpleNamespace(ListItem=FixtureListItem),
        "current_system_version": SimpleNamespace(compatible=lambda _version: True),
    }
    parser = selected_class(
        trees["youtube/client/request_client.py"],
        "YouTubeRequestClient",
        {"BASE_URL", "V1_API_URL"},
        {"json_traverse"},
        namespace,
    )
    data = selected_class(
        trees["youtube/client/data_client.py"],
        "YouTubeDataClient",
        {"JSON_PATHS"},
        {"get_browse_items"},
        namespace,
    )
    data.json_traverse = parser.json_traverse
    data.V1_API_URL = parser.V1_API_URL
    manager = selected_class(
        trees["youtube/helper/resource_manager.py"],
        "ResourceManager",
        set(),
        {"get_videos", "_list_batch"},
        namespace,
    )
    constants = {
        "CHANNEL_ID",
        "VIDEO_ID",
        "BOOKMARK_ID",
        "PLAYLIST_ID",
        "PLAYLIST_ITEM_ID",
        "SUBSCRIPTION_ID",
        "VALUE_TO_STR",
        "PLAY_COUNT_PROP",
    }
    definitions = [
        node
        for node in trees["kodion/constants/__init__.py"].body
        if isinstance(node, ast.Assign)
        and any(
            isinstance(target, ast.Name) and target.id in constants
            for target in node.targets
        )
    ]
    for relative, names in (
        ("youtube/helper/utils.py", {"update_duplicate_items"}),
        ("kodion/items/xbmc/xbmc_items.py", {"media_listitem", "set_info"}),
    ):
        definitions.extend(
            node
            for node in trees[relative].body
            if isinstance(node, ast.FunctionDef) and node.name in names
        )
    code = compile(
        ast.Module(body=definitions, type_ignores=[]),
        "pinned-upstream/consumers",
        "exec",
    )
    exec(code, namespace)  # noqa: S102 - exact pinned upstream functions; no live imports or credentials.
    return SimpleNamespace(
        parser=parser,
        data=data,
        manager=manager,
        duplicate=namespace["update_duplicate_items"],
        list_item=namespace["media_listitem"],
    )


def menu_channel(channel_id: str | None) -> dict[str, object]:
    """Real TV menu schema, including a non-channel action when unavailable."""
    if channel_id is None:
        return {"menuServiceItemRenderer": {"text": {"simpleText": "Not interested"}}}
    return {
        "menuNavigationItemRenderer": {
            "navigationEndpoint": {"browseEndpoint": {"browseId": channel_id}}
        }
    }


def tile(video_id: str, channel_ids: list[str | None]) -> dict[str, object]:
    return {
        "tileRenderer": {
            "onSelectCommand": {"watchEndpoint": {"videoId": video_id}},
            "onLongPressCommand": {
                "showMenuCommand": {
                    "menu": {
                        "menuRenderer": {
                            "items": [menu_channel(value) for value in channel_ids]
                        }
                    }
                }
            },
            "metadata": {
                "tileMetadataRenderer": {"title": {"simpleText": "Title " + video_id}}
            },
            "header": {"tileHeaderRenderer": {"thumbnail": {"thumbnails": []}}},
        }
    }


class RecommendationContract(unittest.TestCase):
    """Guard the actual missing-channel producer and quota/missing-key fallback."""

    @classmethod
    def setUpClass(cls) -> None:
        configured = os.environ.get("KODI_YOUTUBE_RECOMMENDATIONS_ZIP")
        if not configured:
            message = "Dedicated hosted contract archive is required"
            raise unittest.SkipTest(message)
        cls.upstream = load_upstream(Path(configured))

    def browse(self, rows: list[tuple[str, list[str | None]]]) -> dict[str, Any]:
        result = {
            "contents": {
                "tvBrowseRenderer": {
                    "content": {
                        "tvSurfaceContentRenderer": {
                            "content": {
                                "sectionListRenderer": {
                                    "contents": [
                                        {
                                            "shelfRenderer": {
                                                "content": {
                                                    "horizontalListRenderer": {
                                                        "continuations": [
                                                            {
                                                                "nextContinuationData": {
                                                                    "continuation": "fixture-next-page"
                                                                }
                                                            }
                                                        ],
                                                        "items": [
                                                            tile(video_id, channels)
                                                            for video_id, channels in rows
                                                        ],
                                                    }
                                                }
                                            }
                                        }
                                    ]
                                }
                            }
                        }
                    }
                }
            }
        }
        client = self.upstream.data()
        client.api_request = lambda *_args, **_kwargs: result
        return client.get_browse_items(
            browse_id="FEwhat_to_watch",
            json_path=client.JSON_PATHS["tv_shelf_horizontal"],
            do_auth=True,
        )

    def fallback(
        self, rows: list[tuple[str, list[str | None]]], *, api_available: bool
    ) -> dict[str, Any]:
        original = self.browse(rows)
        items = {item["id"]: item for item in original["items"]}
        calls = []
        cache = []
        settings = SimpleNamespace(use_local_history=lambda: False)
        context = SimpleNamespace(
            refresh_requested=lambda: False,
            get_data_cache=lambda: SimpleNamespace(
                ONE_MONTH=30, get_items=lambda *_args: {}
            ),
            get_function_cache=lambda: SimpleNamespace(
                ONE_MINUTE=60, run=lambda fn, *_args, **_kwargs: fn()
            ),
            get_settings=lambda: settings,
        )

        def unavailable(*args: object, **kwargs: object) -> None:
            calls.append((args, kwargs))

        manager = self.upstream.manager()
        manager._context = context
        manager._client = SimpleNamespace(
            v3_api_available=lambda: api_available,
            internet_available=lambda: True,
            get_videos=unavailable,
        )
        manager._progress_dialog = None
        manager.log = FixtureLog()
        manager.cache_data = lambda data, **_kwargs: cache.append(data)
        result = manager.get_videos(
            list(items),
            suppress_errors=True,
            yt_items_dict=items,
        )
        self.assertEqual(list(result), [video_id for video_id, _channels in rows])
        self.assertEqual(len(calls), int(api_available))
        if calls:
            self.assertFalse(calls[0][1]["notify"])
            self.assertFalse(calls[0][1]["raise_exc"])
        self.assertEqual(cache, [items])
        return result

    def render(
        self, items: dict[str, Any], *, group: bool = True
    ) -> tuple[list[FixtureListItem], dict[str, list[FixtureMedia]]]:
        rendered = []
        channels: dict[str, list[FixtureMedia]] = {}
        for video_id, row in items.items():
            snippet = row["snippet"]
            media = FixtureMedia(video_id, snippet.get("channelId"), snippet["title"])
            if group:
                try:
                    self.upstream.duplicate(media, [media], media.channel_id, channels)
                except TypeError as error:
                    self.fail(
                        "Recommendation grouping rejected its channel metadata: "
                        + str(error)
                    )
            _uri, list_item, _folder = self.upstream.list_item(
                SimpleNamespace(),
                media,
                show_fanart=False,
            )
            rendered.append(list_item)
        return rendered, channels

    def test_missing_channel_keeps_video_with_absent_identity(self) -> None:
        response = self.browse([("video000001", [None, None])])
        self.assertEqual([item["id"] for item in response["items"]], ["video000001"])
        self.assertIsNone(response["items"][0]["snippet"]["channelId"])

    def test_first_valid_channel_after_unrelated_menu_is_scalar(self) -> None:
        response = self.browse([("video000001", [None, "UCfixtureA", "UCfixtureA"])])
        self.assertEqual(response["items"][0]["snippet"]["channelId"], "UCfixtureA")

    def test_duplicate_channel_preserves_every_video_and_groups_them(self) -> None:
        rows = [
            ("video000001", ["UCfixtureA"]),
            ("video000002", ["UCfixtureB"]),
            ("video000003", ["UCfixtureA", "UCfixtureA"]),
        ]
        items = self.fallback(rows, api_available=False)
        rendered, channels = self.render(items)
        self.assertEqual(
            [entry.properties["video_id"] for entry in rendered],
            ["video000001", "video000002", "video000003"],
        )
        self.assertEqual(
            [media.video_id for media in channels["UCfixtureA"]],
            ["video000001", "video000003"],
        )

    def test_missing_api_key_fallback_keeps_unenriched_videos_renderable(self) -> None:
        items = self.fallback(
            [("video000001", [None]), ("video000002", ["UCfixtureA"])],
            api_available=False,
        )
        rendered, _channels = self.render(items)
        self.assertEqual(
            [entry.arguments["label"] for entry in rendered],
            ["Title video000001", "Title video000002"],
        )
        self.assertNotIn("channel_id", rendered[0].properties)
        self.assertEqual(rendered[1].properties["channel_id"], "UCfixtureA")

    def test_failed_quota_enrichment_keeps_unenriched_videos_renderable(self) -> None:
        items = self.fallback(
            [("video000001", [None]), ("video000002", ["UCfixtureA"])],
            api_available=True,
        )
        rendered, _channels = self.render(items)
        self.assertEqual(
            [entry.properties["video_id"] for entry in rendered],
            ["video000001", "video000002"],
        )
        self.assertNotIn("channel_id", rendered[0].properties)

    def test_missing_channel_never_reaches_kodi_as_list_property(self) -> None:
        response = self.browse([("video000001", [None, None])])
        items = {item["id"]: item for item in response["items"]}
        rendered, _channels = self.render(items, group=False)
        self.assertNotIn("channel_id", rendered[0].properties)

    def test_exhausted_first_match_returns_default_without_changing_collect_mode(
        self,
    ) -> None:
        traverse = self.upstream.parser.json_traverse
        missing = [{"other": "a"}, {"other": "b"}]
        self.assertEqual(
            traverse(missing, (slice(None), None, "id"), "absent"), "absent"
        )
        values = [{"id": "A"}, {"id": "B"}]
        self.assertEqual(traverse(values, (slice(None), "id")), ["A", "B"])
        self.assertEqual(traverse(values, (slice(None), range(1), "id")), ["A"])
