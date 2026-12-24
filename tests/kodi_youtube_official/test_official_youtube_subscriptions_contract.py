# Copyright (C) 2026 alex-mextner
"""Exercise real subscription routing and TV browse parsing without account data."""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import os
import unittest
import zipfile
from contextlib import nullcontext
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from typing import Any, ClassVar

_SPEC = importlib.util.spec_from_file_location(
    "youtube_recommendation_fixture",
    Path(__file__).with_name("test_official_youtube_recommendations_contract.py"),
)
if _SPEC is None or _SPEC.loader is None:
    message = "Recommendation fixture is unavailable"
    raise ImportError(message)
fixture = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(fixture)
repair = fixture.repair
SPECIALS = fixture.PREFIX + "youtube/helper/yt_specials.py"
SPECIALS_HASHES = {repair.SPECIALS_BEFORE_SHA256, repair.SPECIALS_AFTER_SHA256}


def surface(rows: list[tuple[str, list[str | None]]]) -> dict[str, Any]:
    """Model a public TV shelf shape with invented titles and identifiers."""
    return {
        "tvSurfaceContentRenderer": {
            "content": {
                "sectionListRenderer": {
                    "contents": [
                        {
                            "shelfRenderer": {
                                "content": {
                                    "horizontalListRenderer": {
                                        "items": [
                                            fixture.tile(video, channels)
                                            for video, channels in rows
                                        ],
                                        "continuations": [
                                            {
                                                "nextContinuationData": {
                                                    "continuation": "fixture-next"
                                                }
                                            }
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


def nested_response(rows: list[tuple[str, list[str | None]]]) -> dict[str, Any]:
    """Place the current subscription feed behind a secondary-navigation tab."""
    return {
        "contents": {
            "tvBrowseRenderer": {
                "content": {
                    "tvSecondaryNavRenderer": {
                        "sections": [
                            {"tvSecondaryNavSectionRenderer": {"tabs": []}},
                            {
                                "tvSecondaryNavSectionRenderer": {
                                    "tabs": [
                                        {"tabRenderer": {"selected": False}},
                                        {
                                            "tabRenderer": {
                                                "selected": True,
                                                "content": surface(rows),
                                            }
                                        },
                                    ]
                                }
                            },
                        ]
                    }
                }
            }
        }
    }


class SubscriptionContract(unittest.TestCase):
    """Require the real UI route to keep the saved TV login and continuation."""

    rendered: ClassVar[list[tuple[dict[str, Any], dict[str, Any]]]] = []

    @classmethod
    def setUpClass(cls) -> None:
        configured = os.environ.get("KODI_YOUTUBE_SUBSCRIPTIONS_ZIP")
        if not configured:
            message = "Dedicated hosted contract archive is required"
            raise unittest.SkipTest(message)
        archive_path = Path(configured)
        cls.upstream = fixture.load_upstream(archive_path)
        with zipfile.ZipFile(archive_path) as archive:
            raw = archive.read(SPECIALS)
        if hashlib.sha256(raw).hexdigest() not in SPECIALS_HASHES:
            message = "Unrecognized upstream subscriptions helper"
            raise ValueError(message)
        definitions = [
            node
            for node in ast.parse(raw).body
            if isinstance(node, (ast.FunctionDef, ast.ClassDef))
            and node.name
            in {
                "_process_recommendations",
                "_process_my_subscriptions",
                "_get_browse_data",
                "_SelectedTvTabs",
                "_subscription_browse_paths",
            }
        ]
        namespace = {
            "partial": partial,
            "v3": SimpleNamespace(response_to_items=cls.capture_response),
            "CONTENT": SimpleNamespace(VIDEO_CONTENT="videos"),
            "PATHS": SimpleNamespace(
                MY_SUBSCRIPTIONS="/subscriptions", MY_SUBSCRIPTIONS_FILTERED="/filtered"
            ),
            "PAGE": "page",
            "HIDE_FOLDERS": "hide_folders",
            "HIDE_VIDEOS": "hide_videos",
            "HIDE_SHORTS": "hide_shorts",
            "HIDE_LIVE": "hide_live",
        }
        code = compile(
            ast.Module(body=definitions, type_ignores=[]),
            "pinned-upstream/subscriptions",
            "exec",
        )
        exec(code, namespace)  # noqa: S102 - exact source hashes; only external Kodi boundaries replaced.
        cls.process = staticmethod(namespace["_process_my_subscriptions"])
        cls.recommendations = staticmethod(namespace["_process_recommendations"])
        cls.paths = staticmethod(
            namespace.get(
                "_subscription_browse_paths",
                lambda client: client.JSON_PATHS["tv_shelf_horizontal"],
            )
        )

    @classmethod
    def capture_response(
        cls, _provider: Any, _context: Any, data: dict[str, Any], **kwargs: Any
    ) -> list[dict[str, Any]]:
        cls.rendered.append((data, kwargs))
        return [item for item in data["items"] if item is not None]

    def setUp(self) -> None:
        type(self).rendered = []

    def route(
        self,
        payload: dict[str, Any],
        *,
        api_available: bool = False,
        logged_in: bool = True,
        page: str | None = None,
        **route_options: Any,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
        filtered = route_options.get("filtered", False)
        feed_type = route_options.get("feed_type")
        client = self.upstream.data()
        client.logged_in = logged_in
        client.v3_api_available = lambda: api_available
        calls = []
        legacy_calls = []

        def api_request(*args: object, **kwargs: Any) -> dict[str, Any]:
            calls.append({"args": args, **kwargs})
            return payload

        def legacy(**kwargs: Any) -> dict[str, Any]:
            legacy_calls.append(kwargs)
            return {
                "kind": "youtube#videoListResponse",
                "items": [{"id": "legacy-feed"}]
                if api_available or not logged_in or filtered
                else [],
            }

        def cache_run(function: Any, _ttl: int, **kwargs: Any) -> dict[str, Any]:
            kwargs.pop("_refresh", None)
            return function(**kwargs)

        client.api_request = api_request
        client.get_my_subscriptions = legacy
        params = {"hide_folders": True, "page_token": page}
        params.update(route_options.get("params", {}))
        if route_options.get("root"):
            params.pop("hide_folders", None)
        context = SimpleNamespace(
            refresh_requested=lambda: False,
            get_params=lambda: params,
            get_param=lambda name, default=None: params.get(name, default),
            get_function_cache=lambda: SimpleNamespace(ONE_HOUR=3600, run=cache_run),
            get_ui=lambda: SimpleNamespace(
                create_progress_dialog=lambda **_kwargs: nullcontext(None)
            ),
            localize=lambda value: value,
            create_uri=lambda path: path,
        )
        provider = SimpleNamespace(CONTENT_TYPE="content")
        if route_options.get("recommendations"):
            result, options = self.recommendations(provider, context, client)
        else:
            result, options = self.process(
                provider, context, client, filtered=filtered, feed_type=feed_type
            )
        self.assertEqual(options["content"]["content_type"], "videos")
        return result, calls, legacy_calls

    def test_missing_api_key_routes_authenticated_subscriptions(self) -> None:
        result, calls, legacy = self.route(
            nested_response([("video-one", ["UCfixture"])])
        )
        self.assertEqual([item["id"] for item in result], ["video-one"])
        self.assertFalse(legacy)
        self.assertEqual(calls[0]["args"], ("tv", "POST"))
        self.assertEqual(calls[0]["post_data"]["browseId"], "FEsubscriptions")
        self.assertTrue(calls[0]["do_auth"])

    def test_subscription_continuation_keeps_server_token(self) -> None:
        payload = {
            "continuationContents": {
                "horizontalListContinuation": {
                    "items": [fixture.tile("video-next", ["UCfixture"])],
                    "continuations": [
                        {"nextContinuationData": {"continuation": "fixture-later"}}
                    ],
                }
            }
        }
        result, calls, _legacy = self.route(payload, page="fixture-next")
        self.assertEqual([item["id"] for item in result], ["video-next"])
        self.assertEqual(calls[0]["post_data"]["continuation"], "fixture-next")
        self.assertEqual(self.rendered[-1][0]["nextPageToken"], "fixture-later")

    def test_older_subscription_shelf_remains_compatible(self) -> None:
        payload = {
            "contents": {
                "tvBrowseRenderer": {"content": surface([("video-old", ["UCfixture"])])}
            }
        }
        result, _calls, _legacy = self.route(payload)
        self.assertEqual([item["id"] for item in result], ["video-old"])

    def test_inactive_tabs_and_absent_channel_do_not_hide_the_feed(self) -> None:
        result, _calls, _legacy = self.route(
            nested_response([("video-no-channel", [None])])
        )
        self.assertEqual([item["id"] for item in result], ["video-no-channel"])
        self.assertIsNone(result[0]["snippet"]["channelId"])

    def test_existing_personal_api_keeps_original_rss_route(self) -> None:
        result, calls, legacy = self.route({}, api_available=True)
        self.assertEqual(result, [{"id": "legacy-feed"}])
        self.assertFalse(calls)
        self.assertEqual(len(legacy), 1)

    def test_signed_out_bookmarks_keep_original_route(self) -> None:
        result, calls, legacy = self.route({}, logged_in=False)
        self.assertEqual(result, [{"id": "legacy-feed"}])
        self.assertFalse(calls)
        self.assertEqual(len(legacy), 1)

    def test_channel_filtered_feeds_keep_original_route(self) -> None:
        for kwargs in (
            {"filtered": True},
            {"filtered": True, "feed_type": "shorts"},
            {"filtered": True, "feed_type": "live"},
        ):
            with self.subTest(kwargs=kwargs):
                result, calls, legacy = self.route({}, **kwargs)
                self.assertEqual(result, [{"id": "legacy-feed"}])
                self.assertFalse(calls)
                self.assertEqual(len(legacy), 1)

    def test_root_feed_keeps_short_and_live_folders(self) -> None:
        payload = nested_response([("video-root", ["UCfixture"])])
        for options in ({"root": True}, {"params": {"hide_folders": False}}):
            with self.subTest(options=options):
                result, _calls, _legacy = self.route(payload, **options)
                self.assertEqual(
                    [item["kind"] for item in result[:2]],
                    ["plugin#shortsFolder", "plugin#liveFolder"],
                )
                self.assertEqual(
                    [item["_params"]["uri"] for item in result[:2]],
                    [("/subscriptions", "shorts"), ("/subscriptions", "live")],
                )
                self.assertEqual(
                    [item.get("id") for item in result[2:]], ["video-root"]
                )
                self.assertEqual(
                    self.rendered[-1][1]["item_filter"],
                    {"live_folder": True, "shorts": True, "vod": True},
                )

    def test_both_layouts_extract_continuation_and_preserve_browse_fillers(
        self,
    ) -> None:
        older = {
            "contents": {
                "tvBrowseRenderer": {"content": surface([("video-old", ["UCfixture"])])}
            }
        }
        for payload in (older, nested_response([("video-new", ["UCfixture"])])):
            with self.subTest(secondary=payload is not older):
                result, calls, _legacy = self.route(payload)
                self.assertTrue(result)
                data = self.rendered[-1][0]
                self.assertEqual(data["nextPageToken"], "fixture-next")
                for key in ("_pre_filler", "_post_filler"):
                    filler = data[key]
                    self.assertEqual(filler.keywords["browse_id"], "FEsubscriptions")
                    filler(page_token=data["nextPageToken"])
                    self.assertEqual(
                        calls[-1]["post_data"]["browseId"], "FEsubscriptions"
                    )
                    self.assertEqual(
                        calls[-1]["post_data"]["continuation"], "fixture-next"
                    )
                    self.assertTrue(calls[-1]["do_auth"])
                self.assertNotIn("0x", repr(data["_post_filler"].keywords["json_path"]))

    def test_inactive_non_shelf_content_cannot_hide_selected_tab(self) -> None:
        payload = nested_response([("video-selected", ["UCfixture"])])
        tabs = payload["contents"]["tvBrowseRenderer"]["content"][
            "tvSecondaryNavRenderer"
        ]["sections"][1]["tvSecondaryNavSectionRenderer"]["tabs"]
        tabs[0]["tabRenderer"]["content"] = {
            "tvSurfaceContentRenderer": {
                "content": {
                    "sectionListRenderer": {
                        "contents": [{"itemSectionRenderer": {"contents": []}}]
                    }
                }
            }
        }
        result, _calls, _legacy = self.route(payload)
        self.assertEqual([item["id"] for item in result], ["video-selected"])
        self.assertEqual(self.rendered[-1][0]["nextPageToken"], "fixture-next")

    def test_navigation_without_selected_flag_uses_content_tab(self) -> None:
        payload = nested_response([("video-default-tab", ["UCfixture"])])
        tabs = payload["contents"]["tvBrowseRenderer"]["content"][
            "tvSecondaryNavRenderer"
        ]["sections"][1]["tvSecondaryNavSectionRenderer"]["tabs"]
        for tab in tabs:
            tab["tabRenderer"].pop("selected")
        result, _calls, _legacy = self.route(payload)
        self.assertEqual([item["id"] for item in result], ["video-default-tab"])
        self.assertEqual(self.rendered[-1][0]["nextPageToken"], "fixture-next")

    def test_default_recommendations_entry_keeps_feed_and_continuation(self) -> None:
        payload = {
            "contents": {
                "tvBrowseRenderer": {
                    "content": surface([("recommendation", ["UCfixture"])])
                }
            }
        }
        reel = fixture.tile("recommendation-reel", ["UCfixture"])
        reel["tileRenderer"]["onSelectCommand"] = {
            "reelWatchEndpoint": {"videoId": "recommendation-reel"}
        }
        payload["contents"]["tvBrowseRenderer"]["content"]["tvSurfaceContentRenderer"][
            "content"
        ]["sectionListRenderer"]["contents"][0]["shelfRenderer"]["content"][
            "horizontalListRenderer"
        ]["items"].append(reel)
        result, calls, legacy = self.route(payload, recommendations=True)
        self.assertEqual([item["id"] for item in result], ["recommendation"])
        self.assertFalse(legacy)
        self.assertEqual(calls[0]["post_data"]["browseId"], "FEwhat_to_watch")
        self.assertTrue(calls[0]["do_auth"])
        self.assertEqual(self.rendered[-1][0]["nextPageToken"], "fixture-next")
        for key in ("_pre_filler", "_post_filler"):
            self.assertEqual(
                self.rendered[-1][0][key].keywords["browse_id"], "FEwhat_to_watch"
            )

    def test_subscription_path_prefix_is_checked(self) -> None:
        client = self.upstream.data()
        original = client.JSON_PATHS["tv_shelf_horizontal"]
        self.assertEqual(
            original["items"][:3], ("contents", "tvBrowseRenderer", "content")
        )
        self.assertEqual(
            original["continuation"][:3], ("contents", "tvBrowseRenderer", "content")
        )
        paths = self.paths(client)
        self.assertEqual(paths["continuation_items"], original["continuation_items"])
        self.assertEqual(
            paths["continuation_continuation"], original["continuation_continuation"]
        )
