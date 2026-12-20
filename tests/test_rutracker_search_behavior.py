# The repository runs these checks with stdlib unittest; preserve its assertions.
# Keep the existing nonpackage pytest/unittest import convention.
# ruff: noqa: INP001, PT009, PT027
"""Small offline regression checks; no Home Assistant process or network required."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
import uuid
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, Mock, patch

import yaml
from jinja2 import StrictUndefined
from jinja2.nativetypes import NativeEnvironment

ROOT = Path(__file__).resolve().parents[1]
_MISSING = object()


class SchemaMarker:
    """Isolated SchemaMarker test boundary."""

    def __init__(self, name, default=_MISSING, *, required=False) -> None:
        self.name, self.default, self.required = name, default, required


class BoundarySchema:
    """External voluptuous boundary for valid-input defaults, not its full validator."""

    def __init__(self, schema, **kwargs: Any) -> None:
        self.schema = schema

    def __call__(self, values) -> Any:
        result = dict(values)
        for marker, validator in self.schema.items():
            if not isinstance(marker, SchemaMarker):
                continue
            if marker.name not in result and marker.default is not _MISSING:
                result[marker.name] = marker.default
            if marker.required and marker.name not in result:
                raise ValueError(marker.name)
            if marker.name in result and callable(validator):
                result[marker.name] = validator(result[marker.name])
        return result


def load_subject() -> Any:
    """Import the complete production module, stubbing only external boundaries."""

    def module(name, **exports: Any) -> Any:
        result = types.ModuleType(name)
        result.__dict__.update(exports)
        result.__path__ = []
        return result

    modules = {
        "aiohttp": module("aiohttp", ClientTimeout=lambda **kwargs: kwargs),
        "voluptuous": module(
            "voluptuous",
            Schema=BoundarySchema,
            Optional=lambda name, default=_MISSING: SchemaMarker(name, default),
            Required=lambda name, default=_MISSING: SchemaMarker(
                name, default, required=True
            ),
            All=lambda *_validators: lambda value: value,
            Any=lambda *_validators: lambda value: value,
            In=lambda _options: lambda value: value,
            Coerce=lambda constructor: constructor,
            Range=lambda **_kwargs: lambda value: value,
            ALLOW_EXTRA=object(),
        ),
        "transmission_rpc": module(
            "transmission_rpc", TransmissionError=ConnectionError
        ),
        "homeassistant.components": module("homeassistant.components"),
        "homeassistant.components.select": module(
            "homeassistant.components.select", SelectEntity=object
        ),
        "homeassistant.helpers.entity_platform": module(
            "homeassistant.helpers.entity_platform", AddEntitiesCallback=object
        ),
        "homeassistant.components.transmission": module(
            "homeassistant.components.transmission"
        ),
        "homeassistant.components.transmission.helpers": module(
            "homeassistant.components.transmission.helpers",
            format_torrent=lambda torrent: torrent.formatted,
        ),
        "homeassistant.exceptions": module(
            "homeassistant.exceptions",
            HomeAssistantError=RuntimeError,
            ServiceValidationError=ValueError,
        ),
        "homeassistant.helpers.service": module(
            "homeassistant.helpers.service", async_get_config_entry=Mock()
        ),
        "homeassistant": module("homeassistant"),
        "homeassistant.const": module(
            "homeassistant.const", CONF_HOST="host", CONF_PORT="port", CONF_PATH="path"
        ),
        "homeassistant.core": module(
            "homeassistant.core",
            HomeAssistant=object,
            ServiceCall=object,
            SupportsResponse=types.SimpleNamespace(ONLY="only"),
            callback=lambda function: function,
        ),
        "homeassistant.helpers": module("homeassistant.helpers"),
        "homeassistant.helpers.config_validation": module(
            "homeassistant.helpers.config_validation",
            string=str,
            port=int,
            boolean=bool,
        ),
        "homeassistant.helpers.discovery": module(
            "homeassistant.helpers.discovery", async_load_platform=AsyncMock()
        ),
        "homeassistant.helpers.aiohttp_client": module(
            "homeassistant.helpers.aiohttp_client", async_get_clientsession=Mock()
        ),
        "homeassistant.helpers.dispatcher": module(
            "homeassistant.helpers.dispatcher",
            async_dispatcher_send=Mock(),
            async_dispatcher_connect=Mock(),
        ),
        "homeassistant.helpers.typing": module(
            "homeassistant.helpers.typing", ConfigType=dict, DiscoveryInfoType=dict
        ),
    }
    path = ROOT / "custom_components/rutracker_transmission/__init__.py"
    spec = importlib.util.spec_from_file_location(
        "rutracker_behavior_subject",
        path,
        submodule_search_locations=[str(path.parent)],
    )
    subject = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = subject
    sys.modules.pop("rutracker_behavior_subject.transmission_snapshot", None)
    sys.modules.pop("rutracker_behavior_subject.authentication", None)
    sys.modules.pop("rutracker_behavior_subject.unified_input", None)
    sys.modules.pop("rutracker_behavior_subject.piratebay", None)
    with (
        patch.dict(sys.modules, modules),
        patch.object(sys, "dont_write_bytecode", new=True),
    ):
        spec.loader.exec_module(subject)
        select_spec = importlib.util.spec_from_file_location(
            spec.name + ".select", path.parent / "select.py"
        )
        selected = importlib.util.module_from_spec(select_spec)
        select_spec.loader.exec_module(selected)
        subject.result_select = selected
    return subject


class SearchBehaviorTests(unittest.IsolatedAsyncioTestCase):
    """Isolated SearchBehaviorTests test boundary."""

    def setUp(self) -> None:
        self.m = load_subject()
        self.hass = types.SimpleNamespace(data={self.m.DOMAIN: {"config": {}}})
        self.call = types.SimpleNamespace(
            data={
                "query": "Example",
                "media_type": "movies",
                "max_results": 8,
                "verify_mode": "quick",
                "verify_limit": 5,
                "verify_timeout": 25,
                "min_seeders": 1,
            }
        )
        self.m.async_read_request_session = AsyncMock(
            side_effect=lambda _hass, cfg: (dict(cfg), "session-present")
        )
        self.publish_progress = self.m._publish_progress
        self.m._publish_progress = Mock()
        self.m._search_tracker_page = AsyncMock(return_value=[])
        self.m._search_feed = AsyncMock(return_value=[])
        self.m._fetch_topic_details = AsyncMock()

    async def test_disabled_transmission_verification_has_no_external_effects(
        self,
    ) -> None:
        self.call.data["verify_mode"] = "transmission"
        self.m._transmission_rpc = AsyncMock()
        response = await self.m._handle_search(self.hass, self.call)
        self.assertEqual(response["status"], "error")
        self.assertEqual(response["error_code"], "verification_mode_disabled")
        self.assertIn("quick", response["message"])
        self.m.async_get_clientsession.assert_not_called()
        self.m.async_read_request_session.assert_not_awaited()
        self.m._search_tracker_page.assert_not_awaited()
        self.m._fetch_topic_details.assert_not_awaited()
        self.m._transmission_rpc.assert_not_awaited()

    async def test_stale_displayed_release_is_rejected_before_add(self) -> None:
        row = self.m.Candidate(
            "20",
            "Preferred 1080p",
            size="8 GB",
            magnet="magnet:?xt=urn:btih:" + "a" * 40,
        ).as_dict(include_magnet=True)
        row["release_token"] = "a" * 64
        runtime = self.hass.data[self.m.DOMAIN]
        runtime["cache"] = {"rt-20": row}
        runtime["last_response"] = {"status": "done", "searched_at": "new-search"}
        self.m._transmission_rpc = AsyncMock(
            return_value={"result": {"torrent_added": {"id": 2}}}
        )
        self.m._record_media_source = AsyncMock(return_value={"ok": True})
        for timestamp, token in (("old-search", "a" * 64), ("new-search", "b" * 64)):
            with self.subTest(timestamp=timestamp, token=token):
                response = await self.m._handle_add(
                    self.hass,
                    types.SimpleNamespace(
                        data={
                            "result_id": "rt-20",
                            "paused": False,
                            "search_timestamp": timestamp,
                            "release_token": token,
                        }
                    ),
                )
                self.assertFalse(response["ok"])
                self.assertEqual(response["error_code"], "stale_selection")
        self.m._transmission_rpc.assert_not_awaited()
        self.m._fetch_topic_details.assert_not_awaited()

    async def test_displayed_release_identity_adds_the_captured_magnet(self) -> None:
        candidate = self.m.Candidate(
            "20",
            "Preferred 1080p",
            size="8 GB",
            magnet="magnet:?xt=urn:btih:" + "a" * 40,
        )
        row = candidate.as_dict(include_magnet=True)
        self.assertEqual(row["release_token"], candidate.as_dict()["release_token"])
        candidate.magnet = "magnet:?xt=urn:btih:" + "b" * 40
        self.assertNotEqual(row["release_token"], candidate.as_dict()["release_token"])
        runtime = self.hass.data[self.m.DOMAIN]
        runtime["cache"] = {"rt-20": row}
        runtime["last_response"] = {"status": "done", "searched_at": "same-search"}
        self.m._transmission_rpc = AsyncMock(
            return_value={"result": {"torrent_added": {"id": 2}}}
        )
        self.m._record_media_source = AsyncMock(return_value={"ok": True})
        response = await self.m._handle_add(
            self.hass,
            types.SimpleNamespace(
                data={
                    "result_id": "rt-20",
                    "paused": False,
                    "search_timestamp": "same-search",
                    "release_token": row["release_token"],
                }
            ),
        )
        self.assertTrue(response["ok"])
        self.assertEqual(
            self.m._transmission_rpc.await_args.args[3]["filename"], row["magnet"]
        )

    async def test_busy_source_registration_is_reported_without_retry(self) -> None:
        self.hass.data[self.m.DOMAIN]["config"].update(
            host="bridge.invalid",
            port=9091,
            path="/transmission/rpc",
            media_bridge_url="http://bridge.invalid:8787",
            media_bridge_token=uuid.uuid4().hex,
        )
        context = AsyncMock()
        context.__aenter__.return_value = types.SimpleNamespace(
            status=409,
            json=AsyncMock(
                return_value={"ok": False, "error": "source_registration_busy"}
            ),
        )
        session = types.SimpleNamespace(post=Mock(return_value=context))
        response = await self.m._record_media_source(
            self.hass, session, {"hash": "a" * 40}
        )
        self.assertEqual(
            response,
            {"ok": False, "error": "source_registration_busy", "retryable": True},
        )
        session.post.assert_called_once()
        self.assertIn(
            "не выполнена",
            self.m._media_queue_warning(
                response, new_series=True, requested_paused=False
            ),
        )

    def test_movie_titles_do_not_become_series_from_ordinary_words(self) -> None:
        for title in (
            "Сезон охоты / Open Season (2006) 1080p",
            "The Last Season (2020) 1080p",
        ):
            candidate = self.m.Candidate("101", title, forum_id=313)
            with self.subTest(title=title):
                self.assertTrue(self.m._looks_like_requested_media(candidate, "movies"))
                self.assertEqual(self.m._candidate_media_type(candidate), "movies")

    def test_direct_topic_requires_the_actual_tracker_origin_and_path(self) -> None:
        for value in (
            "https://downloads.example/download.torrent?source=https://rutracker.org/forum/viewtopic.php?t=123",
            "https://rutracker.org.example/forum/viewtopic.php?t=123",
            "https://rutracker.org/forum/viewtopic.php?t=123&t=456",
        ):
            with self.subTest(value=value):
                selected = self.m._resolve_add_selection(self.hass, {"magnet": value})
                self.assertEqual(selected["magnet"], value)
                self.assertEqual(selected["topic_id"], "")
        selected = self.m._resolve_add_selection(
            self.hass, {"magnet": "https://rutracker.org/forum/viewtopic.php?t=123"}
        )
        self.assertEqual(selected["topic_id"], "123")

    async def test_blocked_request_is_one_attempt_and_terminal_error(self) -> None:
        self.m._search_tracker_page.side_effect = (
            self.m.TrackerRequestError.from_status(403)
        )
        response = await self.m._handle_search(self.hass, self.call)
        self.assertEqual(response["status"], "error")
        self.assertEqual(response["error_code"], "access_blocked")
        self.assertEqual(self.m._search_tracker_page.await_count, 1)
        self.m._search_feed.assert_not_awaited()

    async def test_missing_session_is_not_empty_success(self) -> None:
        self.m.async_read_request_session.side_effect = lambda _hass, cfg: (
            dict(cfg),
            "",
        )
        response = await self.m._handle_search(self.hass, self.call)
        self.assertEqual(response["status"], "error")
        self.assertEqual(response["error_code"], "login_required")
        self.m._search_tracker_page.assert_not_awaited()
        self.m._search_feed.assert_not_awaited()

    def test_html_challenge_does_not_invent_http_status(self) -> None:
        for html, code in (
            ("<title>Just a moment...</title>", "challenge_required"),
            (
                '<input name="login_username"><input name="login_password">',
                "login_required",
            ),
        ):
            with self.subTest(code=code):
                with self.assertRaises(self.m.TrackerRequestError) as failure:
                    self.m._validate_topic_page(
                        html, "https://example.invalid/tracker.php"
                    )
                response = self.m._search_error_response("Example", failure.exception)
                self.assertEqual(response["error_code"], code)
                self.assertNotIn("http_status", response)
                self.assertNotIn("HTTP", response["message"])

    async def test_actual_http_failures_keep_the_observed_status(self) -> None:
        for status, code in (
            (401, "login_required"),
            (403, "access_blocked"),
            (429, "rate_limited"),
        ):
            response = types.SimpleNamespace(
                status=status, read=AsyncMock(return_value=b"denied")
            )

            class ResponseContext:
                """Isolated ResponseContext test boundary."""

                def __init__(self, value) -> None:
                    self.value = value

                async def __aenter__(self) -> Any:
                    return self.value

                async def __aexit__(self, *args: object) -> Any:
                    return False

            session = types.SimpleNamespace(
                get=Mock(return_value=ResponseContext(response))
            )
            with self.subTest(status=status):
                with self.assertRaises(self.m.TrackerRequestError) as failure:
                    await self.m._http_get_text(session, {}, "https://example.invalid")
                error = self.m._search_error_response("Example", failure.exception)
                self.assertEqual(error["http_status"], status)
                self.assertEqual(error["error_code"], code)

    def assert_partial_search_card_contract(
        self, subject: types.ModuleType, response: dict[str, Any]
    ) -> None:
        payload = {key: value for key, value in response.items() if key != "_cache"}
        CardBehaviorTests.run_card_case(
            self,
            "const payload="
            + json.dumps(payload)
            + ";\n"
            + r"""
const card=resultsCard("error"),calls=[];card._selectResult=async()=>{};
card._hass.states[card.config.entity].attributes=payload;
card._hass.callService=async(domain,service,data)=>{calls.push({service,data});return {response:{ok:true}};};
card._render();assert.equal(card._resultData().status,"error");
assert.ok(card.shadowRoot.innerHTML.includes(payload.message));
const actions=card.shadowRoot.innerHTML.match(/<button[^>]*data-action="download"[^>]*>/g);
assert.doesNotMatch(actions.find(x=>x.includes('data-id="rt-1"')),/ disabled/);
assert.match(actions.find(x=>x.includes('data-id="rt-2"')),/ disabled/);
await card._downloadResult("rt-1");await card._downloadResult("rt-2");assert.equal(calls.length,1);
assert.equal(calls[0].data.search_timestamp,payload.searched_at);
assert.equal(calls[0].data.release_token,payload.results.find(x=>x.id==="rt-1").release_token);
for(const status of ["error","running"]){
 card._hass.states[card.config.entity].attributes={...payload,status,partial_results:status==="running"};
 card._render();const button=card.shadowRoot.innerHTML.match(/<button[^>]*data-action="download"[^>]*data-id="rt-1"[^>]*>/)[0];
 assert.match(button,/ disabled/);await card._downloadResult("rt-1");assert.equal(calls.length,1);
}
""",
        )
        self.assertTrue(response["partial_results"])
        runtime = {"last_response": response, "cache": response["_cache"]}
        captured = {
            "search_timestamp": response["searched_at"],
            "release_token": response["_cache"]["rt-1"]["release_token"],
        }
        self.assertTrue(
            subject._captured_selection_is_current(runtime, captured, "rt-1")
        )
        runtime["last_response"] = {**response, "partial_results": False}
        self.assertFalse(
            subject._captured_selection_is_current(runtime, captured, "rt-1")
        )

    async def test_partial_results_preserve_typed_access_failures(self) -> None:
        for code, http_status in (
            ("access_blocked", 403),
            ("login_required", 401),
            ("rate_limited", 429),
            ("challenge_required", None),
        ):
            with self.subTest(code=code):
                subject = load_subject()
                hass = types.SimpleNamespace(
                    data={
                        subject.DOMAIN: {
                            "config": {
                                subject.CONF_RUTRACKER_URL: "https://example.invalid"
                            }
                        }
                    }
                )
                subject.async_read_request_session = AsyncMock(
                    side_effect=lambda _hass, cfg: (dict(cfg), "session-present")
                )
                subject._publish_progress = Mock()
                ready = subject.Candidate(
                    "1",
                    "Example 1080p",
                    forum_id=313,
                    size="8 GB",
                    seeders=10,
                    magnet="magnet:?xt=urn:btih:" + "a" * 40,
                )
                blocked = subject.Candidate(
                    "2",
                    "Example alternate 1080p",
                    forum_id=313,
                    size="7 GB",
                    seeders=10,
                )
                subject._search_tracker_page = AsyncMock(return_value=[ready, blocked])
                if http_status is None:
                    subject._http_get_text = AsyncMock(
                        return_value="<title>Just a moment</title> cf-chl-check"
                    )
                else:
                    subject._http_get_text = AsyncMock(
                        side_effect=subject.TrackerRequestError(
                            code, http_status=http_status
                        )
                    )
                subject._transmission_rpc = AsyncMock()
                response = await subject._handle_search(hass, self.call)
                self.assertEqual(response["status"], "error")
                self.assertEqual(response["error_code"], code)
                self.assertIn(response["message"], response["notes"])
                self.assertEqual(response.get("http_status"), http_status)
                rows = {row["id"]: row for row in response["results"]}
                self.assertTrue(rows["rt-1"]["downloadable"])
                self.assertFalse(rows["rt-2"]["downloadable"])
                self.assertEqual(response["selected_result_id"], "rt-1")
                self.assertEqual(response["_cache"]["rt-1"]["magnet"], ready.magnet)
                subject._http_get_text.assert_awaited_once()
                subject._transmission_rpc.assert_not_awaited()
                self.assert_partial_search_card_contract(subject, response)

    async def test_details_access_failure_is_terminal_not_done_zero(self) -> None:
        self.m._search_tracker_page.return_value = [
            self.m.Candidate("1", "Example 1080p", forum_id=313, size="8 GB")
        ]
        self.m._fetch_topic_details.side_effect = self.m.TrackerRequestError(
            "challenge_required"
        )
        response = await self.m._handle_search(self.hass, self.call)
        self.assertEqual(response["status"], "error")
        self.assertEqual(response["error_code"], "challenge_required")

    async def test_series_category_and_standalone_season_keep_queue_safety(
        self,
    ) -> None:
        for title, category in (
            ("Example 1080p", "Зарубежные сериалы"),
            ("Example S01 WEB-DL 1080p", ""),
        ):
            candidate = self.m.Candidate(
                "30", title, forum_id=9999, forum_name=category, size="8 GB"
            )
            self.m._search_tracker_page.return_value = [candidate]
            self.call.data["media_type"] = "both"
            response = await self.m._handle_search(self.hass, self.call)
            with self.subTest(title=title):
                self.assertEqual(response["results"][0]["media_type"], "series")
                parameters = self.m._add_parameters(
                    {"paused": False},
                    {
                        "media_type": self.m._candidate_media_type(candidate),
                        "magnet": "magnet:fixture",
                    },
                )
                self.assertTrue(parameters["paused"])

    async def test_omitted_verification_mode_never_probes_transmission(self) -> None:
        values = self.m.SEARCH_SCHEMA({"query": "Example"})
        self.assertEqual(values["verify_mode"], "quick")
        self.m._transmission_rpc = AsyncMock()
        await self.m._handle_search(self.hass, types.SimpleNamespace(data=values))
        self.m._transmission_rpc.assert_not_awaited()

    async def test_concurrent_timeout_cannot_clear_access_denial(self) -> None:
        waiting = asyncio.Event()
        denied = asyncio.Event()
        calls = []

        async def get(_session, _cfg, url, **_kwargs: Any) -> Any:
            calls.append(url)
            if url == "a":
                await waiting.wait()
                denied.set()
                raise subject.TrackerRequestError.from_status(403)
            if url == "b":
                waiting.set()
                await denied.wait()
                raise TimeoutError
            await asyncio.sleep(0.01)
            return '<a href="magnet:?xt=urn:btih:' + "a" * 40 + '">link</a>'

        self.m._http_get_text = get
        candidates = [
            self.m.Candidate(str(n), "Example", url=url)
            for n, url in enumerate("abcdef")
        ]
        # Use the production function, not this fixture's normal detail-fetch stub.
        subject = load_subject()
        subject._http_get_text = get
        async with asyncio.timeout(0.5):
            with self.assertRaises(subject.TrackerRequestError) as caught:
                await subject._fetch_topic_details(None, {}, candidates, 1, [])
        self.assertEqual(caught.exception.code, "access_blocked")
        self.assertEqual(caught.exception.http_status, 403)
        self.assertLessEqual(len(calls), 3)
        self.assertNotIn("d", calls)

    async def test_quality_filter_precedes_result_limit(self) -> None:
        candidates = [
            self.m.Candidate(
                str(n), "Example 2160p", forum_id=313, size="25 GB", seeders=500
            )
            for n in range(12)
        ]
        candidates.append(
            self.m.Candidate(
                "100", "Example 1080p", forum_id=313, size="7.5 GB", seeders=3
            )
        )
        self.m._search_tracker_page.return_value = candidates
        self.call.data["max_results"] = 1
        response = await self.m._handle_search(self.hass, self.call)
        self.assertEqual([item["id"] for item in response["results"]], ["rt-100"])
        self.assertEqual(len(response["alternatives"]), 1)
        self.assertEqual(response["alternatives"][0]["resolution"], "2160p")

    async def test_unknown_size_remains_available_as_alternative(self) -> None:
        self.m._search_tracker_page.return_value = [
            self.m.Candidate("1", "Example 1080p", forum_id=313, seeders=5)
        ]
        response = await self.m._handle_search(self.hass, self.call)
        self.assertEqual(response["results"], [])
        self.assertEqual(response["alternatives"][0]["id"], "rt-1")
        self.assertIsNone(response["alternatives"][0]["size_bytes"])

    async def test_alternative_only_search_adds_the_displayed_selection(self) -> None:
        handlers = {}
        self.hass.services = types.SimpleNamespace(
            async_register=lambda _domain, name, handler, **_kwargs: handlers.update(
                {name: handler}
            )
        )
        await self.m.async_setup(self.hass, {})
        magnet = "magnet:?xt=urn:btih:" + "a" * 40
        self.m._search_tracker_page.return_value = [
            self.m.Candidate(
                "1", "Example 720p", forum_id=313, size="2 GB", seeders=5, magnet=magnet
            )
        ]
        self.m._transmission_rpc = AsyncMock(
            return_value={
                "result": {"torrent_added": {"id": 2, "hash_string": "a" * 40}}
            }
        )
        self.m._record_media_source = AsyncMock(return_value={"ok": True})
        result = await handlers["search"](self.call)
        selector = self.m.result_select.RuTrackerResultSelect(self.hass)
        self.assertEqual(result["results"], [])
        self.assertTrue(selector.current_option.startswith("rt-1 |"))
        await handlers["add"](types.SimpleNamespace(data=self.m.ADD_SCHEMA({})))
        self.m._transmission_rpc.assert_awaited_once()
        self.assertEqual(
            self.m._transmission_rpc.await_args.args[3]["filename"], magnet
        )
        self.assertEqual(result["selected_result_id"], "rt-1")

    async def test_global_movie_and_both_search_exclude_non_video(self) -> None:
        self.m._search_tracker_page.return_value = [
            self.m.Candidate(
                "1", "Example FLAC discography", forum_id=9999, size="7 GB", seeders=500
            ),
            self.m.Candidate(
                "2", "Example PDF EPUB", forum_id=9998, size="1 GB", seeders=500
            ),
            self.m.Candidate(
                "3", "Example software x64", forum_id=9997, size="4 GB", seeders=500
            ),
            self.m.Candidate(
                "4", "Example 1080p", forum_id=313, size="8 GB", seeders=4
            ),
        ]
        for media_type in ("movies", "both"):
            self.call.data["media_type"] = media_type
            result = await self.m._handle_search(self.hass, self.call)
            self.assertEqual(
                [item["id"] for item in result["results"] + result["alternatives"]],
                ["rt-4"],
            )
        self.assertTrue(
            self.m._looks_like_video(
                self.m.Candidate("5", "Example BDRip 1080p", forum_id=9996)
            )
        )
        self.assertFalse(
            self.m._looks_like_video(
                self.m.Candidate("6", "Example BDRip 1080p", forum_name="Музыка")
            )
        )

    def test_size_boundary_and_resolution(self) -> None:
        self.assertTrue(
            self.m._preferred_quality(self.m.Candidate("1", "Film 1080p", size="10 GB"))
        )
        self.assertFalse(
            self.m._preferred_quality(
                self.m.Candidate("1", "Film 1080p", size="10.1 GB")
            )
        )
        self.assertFalse(
            self.m._preferred_quality(self.m.Candidate("1", "Film 2160p", size="5 GB"))
        )
        self.assertEqual(self.m._size_bytes("1 024 MB"), 1024**3)

    def test_seeders_and_leechers_are_not_conflated(self) -> None:
        row = '<td class="seedmed">12</td><td class="leechmed">3</td>'
        self.assertEqual(self.m._extract_count(row, "Seeders"), 12)
        self.assertEqual(self.m._extract_count(row, "Leechers"), 3)

    def test_http_login_requires_visible_authenticated_evidence(self) -> None:
        self.assertFalse(
            self.m._has_authenticated_page('<script>const logout="logout";</script>')
        )
        self.assertFalse(
            self.m._has_authenticated_page("<title>Just a moment...</title>")
        )
        self.assertTrue(
            self.m._has_authenticated_page('<a href="login.php?logout=true">Logout</a>')
        )
        self.assertFalse(
            self.m._has_authenticated_page(
                '<a href="login.php?logout=true">Logout</a><input name="login_password">'
            )
        )
        self.assertTrue(
            self.m._has_authenticated_page(
                '<a id="logged-in-username" href="profile.php">fixture-user</a>'
                '<img onclick="fixtureLogout()">'
            )
        )
        self.assertFalse(
            self.m._has_authenticated_page(
                '<a id="logged-in-username">fixture-user</a>'
                '<input name="login_password">'
            )
        )
        self.assertFalse(
            self.m._has_authenticated_page(
                '<a data-id="logged-in-username">Anonymous fixture</a>'
            )
        )

    async def test_browser_challenge_does_not_mean_login_succeeded(self) -> None:
        response = types.SimpleNamespace(
            status=200,
            text=AsyncMock(
                return_value=json.dumps(
                    {
                        "ok": True,
                        "cookie_header": "opaque-value",
                        "title": "Just a moment...",
                        "url": "https://rutracker.org/forum/login.php",
                    }
                )
            ),
        )

        class ResponseContext:
            """Isolated ResponseContext test boundary."""

            async def __aenter__(self) -> Any:
                return response

            async def __aexit__(self, *args: object) -> Any:
                return False

        self.m.async_get_clientsession.return_value = types.SimpleNamespace(
            post=Mock(return_value=ResponseContext())
        )
        result = await self.m._login_with_host_browser(
            self.hass,
            {
                "host_login_url": "http://bridge.invalid/rutracker/login",
                "host_actions_token": "test-only",
            },
            "user",
            "test-only",
        )
        self.assertFalse(result["ok"])
        self.assertNotIn("cookie_header", result)

    async def test_late_search_cannot_overwrite_newer_results(self) -> None:
        handlers = {}
        self.hass.services = types.SimpleNamespace(
            async_register=lambda _domain, name, handler, **_kwargs: handlers.update(
                {name: handler}
            )
        )
        await self.m.async_setup(self.hass, {})
        released = asyncio.Event()
        started = asyncio.Event()

        async def search(_hass, call) -> Any:
            if call.data["query"] == "old":
                started.set()
                await released.wait()
            return self.m._response(call.data["query"], "tracker", [], [])

        self.m._handle_search = search
        old = asyncio.create_task(
            handlers["search"](types.SimpleNamespace(data={"query": "old"}))
        )
        try:
            async with asyncio.timeout(0.5):
                await started.wait()
                await handlers["search"](types.SimpleNamespace(data={"query": "new"}))
                released.set()
                await old
        finally:
            released.set()
            old.cancel()
            await asyncio.gather(old, return_exceptions=True)
        self.assertEqual(self.hass.data[self.m.DOMAIN]["last_response"]["query"], "new")

    async def test_progress_selection_cannot_use_a_previous_search_cache(self) -> None:
        handlers = {}
        self.hass.services = types.SimpleNamespace(
            async_register=lambda _domain, name, handler, **_kwargs: handlers.update(
                {name: handler}
            )
        )
        await self.m.async_setup(self.hass, {})
        old = {
            "id": "rt-1",
            "title": "Example 1080p",
            "downloadable": True,
            "magnet": "magnet:?xt=urn:btih:" + "a" * 40,
        }
        fresh = {**old, "magnet": "magnet:?xt=urn:btih:" + "b" * 40}
        runtime = self.hass.data[self.m.DOMAIN]
        runtime["cache"] = {"rt-1": old}
        runtime["selected_result_id"] = "rt-1"
        started, release = asyncio.Event(), asyncio.Event()

        async def search(_hass: Any, call: Any) -> dict[str, Any]:
            self.publish_progress(
                self.hass,
                call.data["query"],
                "running",
                "Fixture progress",
                results=[fresh],
            )
            started.set()
            await release.wait()
            response = self.m._response(call.data["query"], "tracker", [fresh], [])
            response["_cache"] = {"rt-1": fresh}
            return response

        self.m._handle_search = search
        self.m._transmission_rpc = AsyncMock(
            return_value={
                "result": {"torrent_added": {"id": 2, "hash_string": "b" * 40}}
            }
        )
        self.m._record_media_source = AsyncMock(return_value={"ok": True})
        pending = asyncio.create_task(handlers["search"](self.call))
        try:
            async with asyncio.timeout(0.5):
                await started.wait()
                selector = self.m.result_select.RuTrackerResultSelect(self.hass)
                selector.async_write_ha_state = Mock()
                await selector.async_select_option(selector.current_option)
                response = await handlers["add"](
                    types.SimpleNamespace(data=self.m.ADD_SCHEMA({}))
                )
                self.assertFalse(response["ok"])
                self.m._transmission_rpc.assert_not_awaited()
                release.set()
                await pending
                await handlers["add"](types.SimpleNamespace(data=self.m.ADD_SCHEMA({})))
        finally:
            release.set()
            pending.cancel()
            await asyncio.gather(pending, return_exceptions=True)
        self.m._transmission_rpc.assert_awaited_once()
        self.assertEqual(
            self.m._transmission_rpc.await_args.args[3]["filename"], fresh["magnet"]
        )

    async def test_one_deadline_always_publishes_terminal_state(self) -> None:
        handlers = {}
        self.hass.services = types.SimpleNamespace(
            async_register=lambda _domain, name, handler, **_kwargs: handlers.update(
                {name: handler}
            )
        )
        await self.m.async_setup(self.hass, {})
        self.m.SEARCH_TIMEOUT_SECONDS = 0.01

        async def stalled(_hass, _call) -> Any:
            await asyncio.Event().wait()

        self.m._handle_search = stalled
        response = await asyncio.wait_for(handlers["search"](self.call), timeout=0.25)
        self.assertEqual(response["error_code"], "timeout")
        self.assertEqual(
            self.hass.data[self.m.DOMAIN]["last_response"]["status"], "error"
        )

    async def test_series_queue_setup_precedes_start_and_preserves_duplicate(
        self,
    ) -> None:
        self.m._prepare_creation_context = AsyncMock(
            return_value={
                "daemon_epoch": "00000000-0000-4000-8000-000000000001:123:456"
            }
        )
        self.hass.data[self.m.DOMAIN]["cache"] = {
            "rt-20": {
                "id": "rt-20",
                "topic_id": "20",
                "title": "Series season 1",
                "media_type": "series",
                "magnet": "magnet:?xt=urn:btih:" + "a" * 40,
                "downloadable": True,
            }
        }
        self.m._record_media_source = AsyncMock(
            return_value={"ok": True, "status": "awaiting_metadata"}
        )
        self.m._transmission_rpc = AsyncMock(
            return_value={
                "result": {"torrent_added": {"id": 2, "hash_string": "a" * 40}}
            }
        )
        call = types.SimpleNamespace(data={"result_id": "rt-20", "paused": False})
        result = await self.m._handle_add(self.hass, call)
        self.assertTrue(self.m._transmission_rpc.await_args.args[3]["paused"])
        source = self.m._record_media_source.await_args.args[2]
        self.assertTrue(source["managed_queue"])
        self.assertTrue(source["start_after_setup"])
        self.assertIn("паузе", result["warning"])
        self.assertIn(
            "настраивается",
            self.m._media_queue_warning(
                {"ok": True, "queue_status": "setup_pending"},
                new_series=True,
                requested_paused=False,
            ),
        )
        self.m._transmission_rpc.return_value = {
            "result": {"torrent_duplicate": {"id": 2, "hash_string": "a" * 40}}
        }
        await self.m._handle_add(self.hass, call)
        duplicate_source = self.m._record_media_source.await_args.args[2]
        self.assertNotIn("managed_queue", duplicate_source)
        self.assertNotIn("start_after_setup", duplicate_source)

    async def test_direct_topic_uses_series_evidence_and_keeps_unknown_type_unknown(
        self,
    ) -> None:
        self.m._prepare_creation_context = AsyncMock(
            return_value={
                "daemon_epoch": "00000000-0000-4000-8000-000000000001:123:456"
            }
        )
        self.hass.data[self.m.DOMAIN]["config"] = {
            "rutracker_url": "https://example.invalid/forum"
        }

        async def details(_session, _cfg, candidates, **_kwargs: Any) -> Any:
            candidates[0].title = "Example [Сезон: 1 / Серии: 01-10]"
            candidates[0].magnet = "magnet:?xt=urn:btih:" + "b" * 40

        self.m._fetch_topic_details = details
        self.m._transmission_rpc = AsyncMock(
            return_value={
                "result": {"torrent_added": {"id": 3, "hash_string": "b" * 40}}
            }
        )
        self.m._record_media_source = AsyncMock(return_value={"ok": True})
        call = types.SimpleNamespace(data={"topic_id": "21", "paused": False})
        await self.m._handle_add(self.hass, call)
        source = self.m._record_media_source.await_args.args[2]
        self.assertEqual(source["media_type"], "series")
        self.assertTrue(source["managed_queue"])

        async def unknown_details(_session, _cfg, candidates, **_kwargs: Any) -> Any:
            candidates[0].magnet = "magnet:?xt=urn:btih:" + "b" * 40

        self.m._fetch_topic_details = unknown_details
        await self.m._handle_add(self.hass, call)
        self.assertNotIn("media_type", self.m._record_media_source.await_args.args[2])

    async def test_browser_cookies_without_positive_auth_evidence_are_rejected(
        self,
    ) -> None:
        response = types.SimpleNamespace(
            status=200,
            text=AsyncMock(
                return_value=json.dumps(
                    {
                        "ok": True,
                        "cookie_header": "opaque-value",
                        "title": "RuTracker.org",
                        "url": "https://rutracker.org/forum/index.php",
                    }
                )
            ),
        )

        class ResponseContext:
            """Isolated ResponseContext test boundary."""

            async def __aenter__(self) -> Any:
                return response

            async def __aexit__(self, *args: object) -> Any:
                return False

        self.m.async_get_clientsession.return_value = types.SimpleNamespace(
            post=Mock(return_value=ResponseContext())
        )
        result = await self.m._login_with_host_browser(
            self.hass,
            {
                "host_login_url": "http://bridge.invalid/rutracker/login",
                "host_actions_token": "test-only",
            },
            "user",
            "test-only",
        )
        self.assertFalse(result["ok"])
        self.assertNotIn("cookie_header", result)


class ScriptAddResponseTests(unittest.TestCase):
    """Exercise the bundled YAML add/notification/return contract without HA calls."""

    def _run_script(
        self, receipt: dict[str, Any]
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        text = (ROOT / "packages/transmission.yaml").read_text()
        section = text.split("  rutracker_add_selected:\n", 1)[1].split(
            "\nautomation:", 1
        )[0]
        script = yaml.safe_load("  rutracker_add_selected:\n" + section)[
            "rutracker_add_selected"
        ]
        environment = NativeEnvironment(undefined=StrictUndefined)
        context = {
            "result_id": "rt-20",
            "search_timestamp": "displayed-search",
            "release_token": "a" * 64,
            "states": lambda _entity: "",
            "state_attr": lambda _entity, _attribute: "",
        }
        submitted = {}
        for step in script["sequence"]:
            if "variables" in step:
                for name, template in step["variables"].items():
                    context[name] = environment.from_string(template).render(**context)
            elif step.get("action") == "rutracker_transmission.add":
                submitted = self._render_fields(environment, step["data"], context)
                context[step["response_variable"]] = receipt
            elif step.get("action") == "persistent_notification.create":
                environment.from_string(step["data"]["message"]).render(**context)
            elif "stop" in step:
                return submitted, context[step["response_variable"]]
            else:
                self.fail("Unexpected action in the actual add script")
        return self.fail("The add script must return the actual service receipt")

    @staticmethod
    def _render_fields(
        environment: NativeEnvironment, fields: dict[str, Any], context: dict[str, Any]
    ) -> dict[str, Any]:
        """Render the actual action payload through the same native template boundary."""
        return {
            key: environment.from_string(value).render(**context)
            if isinstance(value, str)
            else value
            for key, value in fields.items()
        }

    def test_add_script_returns_failure_and_partial_success_receipts(self) -> None:
        for receipt in (
            {"ok": False, "error": "stale_selection"},
            {"ok": True, "title": "Movie", "warning": "Queue setup pending"},
        ):
            with self.subTest(receipt=receipt):
                sent, returned = self._run_script(receipt)
                self.assertIs(returned, receipt)
                self.assertEqual(sent["result_id"].strip(), "rt-20")
                self.assertEqual(sent["search_timestamp"], "displayed-search")
                self.assertEqual(sent["release_token"], "a" * 64)


class TransmissionSnapshotTests(unittest.IsolatedAsyncioTestCase):
    """Exercise the native entry boundary with immutable daemon identities."""

    def setUp(self) -> None:
        self.m = load_subject().transmission_snapshot
        self.api = Mock()
        self.coordinator = types.SimpleNamespace(api=self.api)
        self.m.async_get_config_entry = Mock(
            return_value=types.SimpleNamespace(runtime_data=self.coordinator)
        )
        self.hass = types.SimpleNamespace(
            async_add_executor_job=AsyncMock(side_effect=lambda job: job())
        )
        self.call = types.SimpleNamespace(
            hass=self.hass, data={"entry_id": "intended-native-entry"}
        )

    async def test_snapshot_preserves_duplicate_names_and_matching_hashes(self) -> None:
        self.api.get_torrents.return_value = [
            types.SimpleNamespace(
                formatted={"id": index, "name": "Same title"},
                hashString=letter * 40,
                error_string="Disk unavailable" if index == 7 else "",
            )
            for index, letter in [(7, "A"), (8, "b")]
        ]
        response = await self.m.async_get_torrents(self.call)
        self.assertEqual(len(response["torrents"]), 2)
        self.assertEqual(response["torrents"][0]["hash_string"], "a" * 40)
        self.assertEqual(response["torrents"][1]["hash_string"], "b" * 40)
        self.assertEqual(response["torrents"][0]["error_string"], "Disk unavailable")
        self.assertEqual(response["torrents"][1]["error_string"], "")
        self.m.async_get_config_entry.assert_called_once_with(
            self.hass, "transmission", "intended-native-entry"
        )
        self.api.get_torrents.assert_called_once_with(timeout=self.m.RPC_TIMEOUT)

    async def test_missing_or_unloaded_entry_never_selects_another_connection(
        self,
    ) -> None:
        self.call.data = {"entry_id": ""}
        with self.assertRaisesRegex(ValueError, "transmission_entry_required"):
            await self.m.async_get_torrents(self.call)
        self.m.async_get_config_entry.assert_not_called()
        self.call.data = {"entry_id": "not-loaded"}
        self.m.async_get_config_entry.side_effect = ValueError("entry_not_loaded")
        with self.assertRaisesRegex(ValueError, "entry_not_loaded"):
            await self.m.async_torrent_action(self.call)
        self.hass.async_add_executor_job.assert_not_called()

    async def test_mutations_pass_full_hash_without_numeric_lookup(self) -> None:
        for action in ("start", "stop", "remove"):
            with self.subTest(action=action):
                self.call.data.update(action=action, torrent_hash="A" * 40, id=7)
                response = await self.m.async_torrent_action(self.call)
                self.assertTrue(response["ok"])
                self.assertEqual(response["torrent_hash"], "a" * 40)
        self.api.start_torrent.assert_called_once_with(
            "a" * 40, timeout=self.m.RPC_TIMEOUT
        )
        self.api.stop_torrent.assert_called_once_with(
            "a" * 40, timeout=self.m.RPC_TIMEOUT
        )
        self.api.remove_torrent.assert_called_once_with(
            "a" * 40, timeout=self.m.RPC_TIMEOUT, delete_data=False
        )
        self.api.get_torrents.assert_not_called()
        self.api.get_torrent.assert_not_called()

    async def test_numeric_or_partial_ids_cannot_mutate(self) -> None:
        for value in (7, "7", "all", "", "a" * 39, "g" * 40):
            with self.subTest(value=value):
                self.call.data.update(action="remove", torrent_hash=value)
                with self.assertRaisesRegex(ValueError, "transmission_hash_required"):
                    await self.m.async_torrent_action(self.call)
        self.hass.async_add_executor_job.assert_not_called()

    async def test_native_failure_is_terminal_and_sanitized(self) -> None:
        self.api.get_torrents.side_effect = ConnectionError("private RPC body")
        with self.assertRaisesRegex(RuntimeError, "^transmission_request_failed$"):
            await self.m.async_get_torrents(self.call)


CARD_HARNESS = r"""
const fs = require("fs");
const vm = require("vm");
const assert = require("node:assert/strict");
const registry = new Map();
class Element {
  attachShadow() { this.shadowRoot = {innerHTML:"", addEventListener(){}, getElementById(){return undefined;}}; }
}
const context = {
  HTMLElement: Element,
  customElements: {get:(name)=>registry.get(name),define:(name,value)=>registry.set(name,value)},
  window: {dispatchEvent(){},addEventListener(){},removeEventListener(){},setTimeout(){},setInterval(){},clearTimeout(){},clearInterval(){},confirm(){return true;}},
  CustomEvent: class {}, console, URL,
};
vm.runInNewContext(fs.readFileSync(process.argv[2],"utf8"),context);
const click = (button) => ({target:{closest:()=>button}});
const deferred = () => {
  let resolve; const promise = new Promise((done)=>{resolve=done;});
  return {promise, resolve};
};
const resultsCard = (status="done") => {
  const Card=registry.get("rutracker-results-card");
  const card=new Card(); card.setConfig({});
  card._hass={states:{"sensor.ruttracker_search_results":{state:"1",attributes:{
    query:"Example",status,searched_at:"fixture-search",results:[{id:"rt-1",title:"Preferred 1080p",size:"8 GB",release_token:"a".repeat(64)}],
    alternatives:[{id:"rt-2",title:"Alternate 2160p",size:"20 GB",release_token:"c".repeat(64)}],
  }}}};
  return card;
};
"""


class CardBehaviorTests(unittest.TestCase):
    """Isolated CardBehaviorTests test boundary."""

    def run_card_case(self, body) -> None:
        script = (
            CARD_HARNESS
            + "\nconst watchdog = setTimeout(() => {\n"
            + '  console.error("Card fixture did not complete"); process.exitCode = 1;\n'
            + "}, 1500);\n(async () => {\n"
            + body
            + r"""
})().then(() => {
  clearTimeout(watchdog); console.log("CARD_CASE_COMPLETED");
}).catch(error => {
  clearTimeout(watchdog); console.error(error); process.exitCode = 1;
});
"""
        )
        node = shutil.which("node")
        if node is None:
            self.skipTest("The offline card fixture requires Node.js.")
        # Fixed resolved Node binary and repository fixture argv; no shell or user input.
        result = subprocess.run(  # noqa: S603 - isolated offline repository fixture.
            [
                node,
                "-",
                str(
                    ROOT
                    / "www/community/rutracker-results-card/rutracker-results-card.js"
                ),
            ],
            input=script,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout.splitlines().count("CARD_CASE_COMPLETED"), 1)

    def test_unfinished_async_case_is_rejected(self) -> None:
        with self.assertRaisesRegex(AssertionError, "Card fixture did not complete"):
            self.run_card_case("await new Promise(() => {});")

    def test_changed_release_during_selection_cannot_be_added(self) -> None:
        self.run_card_case(r"""
for (const generationChanged of [false,true]) {
  const card=resultsCard(); const waiting=deferred(); let adds=0;
  card._selectResult=()=>waiting.promise;
  card._hass.callService=async()=>{adds++; return {response:{ok:true}};};
  const pending=card._downloadResult("rt-1");
  const attrs=card._hass.states[card.config.entity].attributes;
  if (generationChanged) attrs.searched_at="new-search";
  else {
    attrs.results=[];
    attrs.alternatives=[{id:"rt-1",title:"Different 2160p",size:"20 GB",release_token:"b".repeat(64)}];
  }
  waiting.resolve(); await pending;
  assert.equal(adds,0);
  assert.equal(card._resultFeedback("rt-1"),undefined);
}
""")

    def test_known_add_script_returns_failure_without_false_success(self) -> None:
        self.run_card_case(r"""
const card=resultsCard(); card.setConfig({add_service:"script.rutracker_add_selected"});
card._selectResult=async()=>{}; let call;
card._hass.callService=async(...args)=>{call=args;return {response:{ok:false,error:"Rejected by add"}};};
await card._downloadResult("rt-1");
assert.equal(call[5],true);
assert.equal(call[2].search_timestamp,"fixture-search");
assert.equal(call[2].release_token,"a".repeat(64));
assert.equal(card._resultFeedback("rt-1").kind,"error");
assert.equal(card._resultFeedback("rt-1").message,"Rejected by add");
""")

    def test_custom_script_without_add_receipt_is_submission_only(self) -> None:
        self.run_card_case(r"""
const card=resultsCard(); card.setConfig({add_service:"script.custom_add"});
card._selectResult=async()=>{};
card._hass.callService=async()=>undefined;
await card._downloadResult("rt-1");
assert.equal(card._resultFeedback("rt-1").kind,"info");
assert.doesNotMatch(card._resultFeedback("rt-1").message,/Добавлено/);
""")

    def test_entry_change_clears_previous_daemon_rows_even_if_refresh_fails(
        self,
    ) -> None:
        self.run_card_case(r"""
const Card=registry.get("transmission-torrents-card");const card=new Card();card.setConfig({entry_id:"first"});
card._hass={states:{
  [card.config.status_entity]:{state:"idle"},
  [card.config.total_entity]:{attributes:{torrent_info:{"Old fallback":{id:1}}}},
},callService:async(_domain,_service,data)=>{
  if(data.entry_id==="first") return {response:{torrents:[{id:7,name:"Old private title",hash_string:"a".repeat(40),percent_done:0.75}]}};
  throw new Error("Second daemon unavailable");
}};
await card._refreshTorrents(true);
card._actionErrors=new Map([["a".repeat(40),{name:"Old private title",message:"Old failure"}]]);
card.setConfig({entry_id:"second"});
await card._refreshTorrents(true);
assert.equal(card._torrents().length,0);
assert.equal(card._actionErrors.size,0);
assert.equal(card._snapshotReady,false);
assert.doesNotMatch(card.shadowRoot.innerHTML,/Old private title|Old fallback|Old failure|75.00%/);
""")

    def test_search_envelope_error_and_quick_default(self) -> None:
        self.run_card_case(r"""
const Search=registry.get("rutracker-search-card");
const search=new Search(); search.setConfig({});
search._field=name=>name==="query"?"Example":"movies";
search._setTextHelper=search._setSelectHelper=async()=>{};
let status; search._setStatus=(kind,message)=>{status={kind,message};};
search._hass={callService:async()=>({context:{},response:{status:"error",message:"Access denied",results:[]}})};
const button={disabled:false};
await search._handleClick(click(button));
assert.equal(status.kind,"error"); assert.equal(status.message,"Access denied");
assert.equal(button.disabled,false); assert.equal(search.config.verify_mode,"quick");
""")

    def test_preferred_results_and_other_variants_toggle(self) -> None:
        self.run_card_case(r"""
const card=resultsCard(); card._render();
assert.match(card.shadowRoot.innerHTML,/Preferred 1080p/);
assert.doesNotMatch(card.shadowRoot.innerHTML,/Alternate 2160p/);
await card._handleClick(click({disabled:false,dataset:{action:"variants"}}));
assert.match(card.shadowRoot.innerHTML,/Alternate 2160p/);
assert.match(card.shadowRoot.innerHTML,/раздач/);
""")

    def test_service_rejection_is_visible(self) -> None:
        self.run_card_case(r"""
const card=resultsCard(); card._selectResult=async()=>{};
card._hass.callService=async()=>({context:{},response:{ok:false,error:"Rejected"}});
await card._downloadResult("rt-1");
assert.equal(card._resultFeedback("rt-1").kind,"error"); assert.equal(card._resultFeedback("rt-1").message,"Rejected");
""")

    def test_provisional_and_failed_results_never_allow_actions(self) -> None:
        self.run_card_case(r"""
const card=resultsCard("running");
let calls=0; card._hass.callService=async()=>{calls++;};
for (const status of ["running","error"]) {
  card._hass.states[card.config.entity].attributes.status=status;
  card._render();
  const buttons=card.shadowRoot.innerHTML.match(/<button[^>]*data-action="(?:select|download)"[^>]*>/g);
  assert.equal(buttons.length,2);
  assert.ok(buttons.every(value=>value.includes(" disabled")));
  await card._handleClick(click({disabled:false,dataset:{action:"select",id:"rt-1"}}));
  await card._downloadResult("rt-1");
}
assert.equal(calls,0);
""")

    def test_overlapping_adds_keep_each_pending_id_until_its_completion(self) -> None:
        self.run_card_case(r"""
const card=resultsCard(); card._selectResult=async()=>{};
const waiting={"rt-1":deferred(),"rt-2":deferred()};
const calls=[];
card._hass.callService=async(domain,service,data)=>{calls.push(data.result_id); return waiting[data.result_id].promise;};
const first=card._downloadResult("rt-1");
const second=card._downloadResult("rt-2");
await Promise.resolve();
await card._downloadResult("rt-1");
assert.equal(calls.join(","),"rt-1,rt-2");
waiting["rt-2"].resolve({response:{ok:true}});
await second;
assert.equal(card._pendingDownloads.has(card._captureSelection("rt-1").stamp),true);
await card._downloadResult("rt-1");
assert.equal(calls.length,2);
waiting["rt-1"].resolve({response:{ok:true}});
await first; assert.equal(card._pendingDownloads.size,0);
""")

    def test_long_magnet_is_not_truncated_by_helper_limit(self) -> None:
        self.run_card_case(r"""
const Add=registry.get("transmission-add-card"); const add=new Add(); add.setConfig({});
const magnet="magnet:?xt=urn:btih:"+"a".repeat(40)+"&dn="+"x".repeat(300);
add._field=name=>name==="torrent"?magnet:name==="downloadPath"?"/downloads":"";
add._setField=()=>{}; add._setStatus=()=>{};
let sent; add._hass={states:{},callService:async(domain,service,data)=>{
  if(domain==="input_text" && data.value.length>255) throw Error("Helper limit");
  if(domain==="script") sent=data.torrent;
}};
await add._addTorrent({disabled:false}); assert.equal(sent,magnet);
""")

    def test_nested_tracker_url_preserves_the_requested_direct_torrent(self) -> None:
        self.run_card_case(r"""
const Add=registry.get("transmission-add-card"); const add=new Add(); add.setConfig({});
const url="https://downloads.example/download.torrent?source=https://rutracker.org/forum/viewtopic.php?t=123";
let sent; add._setStatus=()=>{};
add._hass={callService:async(domain,service,data)=>{sent={domain,service,data};return {response:{ok:true}};}};
await add._sendTorrent(url,"","/downloads");
assert.equal(sent.domain,"script"); assert.equal(sent.data.torrent,url);
await add._sendTorrent("https://rutracker.org/forum/viewtopic.php?t=123","","/downloads");
assert.equal(sent.domain,"rutracker_transmission");
""")

    def test_hashless_native_response_cannot_trigger_playback(self) -> None:
        self.run_card_case(r"""
const Card=registry.get("transmission-torrents-card"); const card=new Card(); card.setConfig({});
let calls=0; card._hass={states:{[card.config.status_entity]:{state:"idle"}},callService:async()=>{calls++;}};
card._snapshotReady=true;card._snapshotEntry=card.config.entry_id;card._lastRefresh=Date.now();card._playbackSupported=true;
card._serviceTorrents=[{id:7,name:"Film A",status:"stopped",download_dir:"/downloads"}];
card._refreshTorrents=async()=>{}; card._render();
const play=card.shadowRoot.innerHTML.match(/<button[^>]*data-action="play"[^>]*>/)[0];
assert.match(play,/ disabled/);
await card._handleClick(click({disabled:false,dataset:{action:"play",id:"7",name:"Film A"}}));
assert.equal(calls,0);
""")

    def test_old_entry_response_cannot_enable_new_entry_actions(self) -> None:
        self.run_card_case(r"""
const Card=registry.get("transmission-torrents-card"); const card=new Card(); card.setConfig({entry_id:"first"});
const waiting=deferred();
card._hass={states:{[card.config.status_entity]:{state:"idle"}},callService:async(_domain,_service,data)=>{
  if(data.entry_id==="first") return waiting.promise;
  throw new Error("Second daemon unavailable");
}};
const refresh=card._refreshTorrents(true);
card.setConfig({entry_id:"second"});
waiting.resolve({response:{torrents:[{id:7,name:"First daemon",hash_string:"a".repeat(40)}]}});
await refresh;
assert.equal(card._snapshotReady,false);
assert.equal(card._serviceTorrents.length,0);
""")

    def test_speed_display_preserves_each_native_sensor_unit(self) -> None:
        self.run_card_case(r"""
const Card=registry.get("transmission-torrents-card");const card=new Card();card.setConfig({});
card._hass={states:{
  [card.config.download_speed_entity]:{state:"1000",attributes:{unit_of_measurement:"kB/s"}},
  [card.config.upload_speed_entity]:{state:"100",attributes:{unit_of_measurement:"B/s"}}
}};
card._render();
assert.equal(card._speed(card.config.download_speed_entity),"1000.00 kB/s");
assert.equal(card._speed(card.config.upload_speed_entity),"100.00 B/s");
assert.equal(card.shadowRoot.innerHTML.includes("1000.00 MB/s"),false);
""")

    def test_initial_torrent_refresh_is_immediate(self) -> None:
        self.run_card_case(r"""
const Card=registry.get("transmission-torrents-card"); const card=new Card(); card.setConfig({});
let delay; card._render=()=>{}; card._scheduleRefresh=value=>{delay=value;};
card.hass={states:{}}; assert.equal(delay,0);
""")

    def test_keyed_torrent_response_preserves_name_and_hash(self) -> None:
        self.run_card_case(r"""
const Card=registry.get("transmission-torrents-card"); const card=new Card(); card.setConfig({});
card._hass={states:{[card.config.status_entity]:{state:"idle"}},callService:async()=>({
  response:{torrents:{"Named film":{id:7,hash_string:"a".repeat(40),status:"stopped"}}}
})};
await card._refreshTorrents(true);
assert.equal(card._torrents()[0].name,"Named film");
assert.match(card.shadowRoot.innerHTML,/Named film/);
assert.match(card.shadowRoot.innerHTML,/data-hash="a{40}"/);
""")

    def test_pending_play_survives_hass_render_and_cannot_duplicate(self) -> None:
        self.run_card_case(r"""
const Card=registry.get("transmission-torrents-card"); const card=new Card(); card.setConfig({});
const waiting=deferred(); let calls=0; let payload;
card._hass={states:{[card.config.status_entity]:{state:"idle"}},callService:async(domain,service,data)=>{calls++;payload=data;await waiting.promise;}};
card._snapshotReady=true; card._snapshotEntry=card.config.entry_id; card._lastRefresh=Date.now();
card._playbackSupported=true;
card._serviceTorrents=[{id:7,name:"Named film",hash_string:"a".repeat(40),status:"stopped"}];
card._scheduleRefresh=()=>{}; card._refreshTorrents=async()=>{};
const button=()=>({disabled:false,dataset:{action:"play",id:"7",name:"Named film",hash:"a".repeat(40)}});
const first=card._handleClick(click(button()));
card.hass=card._hass;
const playButton=card.shadowRoot.innerHTML.match(/<button[^>]*data-action="play"[^>]*>/)[0];
assert.match(playButton,/ disabled/);
await card._handleClick(click(button())); assert.equal(calls,1);
assert.equal(payload.torrent_hash,"a".repeat(40));
waiting.resolve(); await first;
assert.equal(card._pendingActions.size,0);
""")

    def test_concurrent_download_failure_remains_visible(self) -> None:
        self.run_card_case(r"""
const card=resultsCard(); card._render(); card._showAll=true; card._selectResult=async()=>{};
const waiting={"rt-1":deferred(),"rt-2":deferred()};
card._hass.callService=async(domain,service,data)=>waiting[data.result_id].promise;
const a=card._downloadResult("rt-1"); const b=card._downloadResult("rt-2");
await Promise.resolve();
waiting["rt-1"].resolve({response:{ok:false,error:"First request rejected"}});
waiting["rt-2"].resolve({response:{ok:true,title:"Second accepted"}});
await Promise.all([a,b]);
assert.match(card.shadowRoot.innerHTML,/First request rejected/);
assert.match(card.shadowRoot.innerHTML,/Second accepted/);
""")

    def test_pending_add_preserves_new_input(self) -> None:
        self.run_card_case(r"""
const Add=registry.get("transmission-add-card"); const add=new Add(); add.setConfig({});
add._hass={states:{}};
const fields={torrent:"magnet:?xt=urn:btih:"+"a".repeat(40),labels:"",downloadPath:"/downloads"};
const original=fields.torrent; const waiting=deferred(); const sent=[];
add._field=name=>fields[name]; add._setField=(name,value)=>{fields[name]=value;};
add._setStatus=()=>{}; add._setHelper=async()=>{};
add._sendTorrent=async value=>{sent.push(value);await waiting.promise;};
const adding=add._addTorrent({disabled:false});
await Promise.resolve();
fields.torrent="magnet:?xt=urn:btih:"+"b".repeat(40);
waiting.resolve(); await adding;
assert.equal(sent.join(),original);
assert.equal(fields.torrent,"magnet:?xt=urn:btih:"+"b".repeat(40));
""")

    def test_duplicate_names_do_not_share_errors(self) -> None:
        self.run_card_case(r"""
const Card=registry.get("transmission-torrents-card"); const card=new Card(); card.setConfig({});
card._hass={states:{[card.config.error_entity]:{attributes:{errors:[
  {id:1,name:"Same title",hash_string:"a".repeat(40),error_string:"Permission denied"}
]}}}};
const rows=card._mergeTorrentErrors([
  {id:1,name:"Same title",hash_string:"a".repeat(40)},
  {id:2,name:"Same title",hash_string:"b".repeat(40)}
]);
assert.equal(rows[0].transmission_error,"Permission denied");
assert.equal(rows[1].transmission_error,undefined);
""")

    def test_hashless_error_cannot_follow_reused_numeric_id(self) -> None:
        self.run_card_case(r"""
const Card=registry.get("transmission-torrents-card"); const card=new Card(); card.setConfig({});
card._hass={states:{[card.config.error_entity]:{state:"1",attributes:{errors:[
  {id:1,name:"Old film",error_string:"Old disk error"}
]}}}};
card._serviceTorrents=[{id:1,name:"New film",hash_string:"b".repeat(40),status:"stopped",error_string:""}];
card._render();
assert.equal(card._torrents()[0].transmission_error,undefined);
assert.doesNotMatch(card.shadowRoot.innerHTML,/Old disk error/);
assert.match(card._errorSummary(),/^Transmission .*: 1$/);
""")

    def test_concurrent_torrent_action_failure_survives_other_success(self) -> None:
        self.run_card_case(r"""
const Card=registry.get("transmission-torrents-card"); const card=new Card(); card.setConfig({});
const first=deferred(); const second=deferred(); const hashA="a".repeat(40); const hashB="b".repeat(40);
const torrents=[
  {id:1,hash_string:hashA,name:"Film A"},
  {id:2,hash_string:hashB,name:"Film B"},
];
card._serviceTorrents=torrents;
card._hass={states:{[card.config.status_entity]:{state:"idle"}},callService:async(domain,service,data)=>{
  if(service==="get_torrents") return {response:{torrents}};
  return data.torrent_hash===hashA ? first.promise : second.promise;
}};
card._snapshotReady=true;card._snapshotEntry=card.config.entry_id;card._lastRefresh=Date.now();
const action=(id,hash,name)=>card._handleClick(click({disabled:false,dataset:{action:"start",id,hash,name}}));
const a=action("1",hashA,"Film A");const b=action("2",hashB,"Film B");
first.resolve({response:{ok:false,error:"Film A failed"}});await a;
assert.match(card.shadowRoot.innerHTML,/Film A failed/);
second.resolve({response:{ok:true}});await b;
assert.match(card.shadowRoot.innerHTML,/Film A failed/);
assert.equal(card._pendingActions.size,0);
""")

    def test_disconnect_reconnect_schedules_an_immediate_refresh(self) -> None:
        self.run_card_case(r"""
const Card=registry.get("transmission-torrents-card"); const card=new Card(); card.setConfig({});
const timers=new Map();let nextId=0;
context.window.setTimeout=(callback,delay)=>{const id=++nextId;timers.set(id,{callback,delay});return id;};
context.window.clearTimeout=id=>timers.delete(id);
card.isConnected=true;card.connectedCallback();assert.equal(timers.size,1);
card.isConnected=false;card.disconnectedCallback();
assert.equal(timers.size,0);assert.equal(card._refreshTimer,undefined);
card.isConnected=true;card.connectedCallback();
assert.equal(timers.size,1);assert.equal([...timers.values()][0].delay,0);
""")

    def test_forced_refresh_awaits_a_new_snapshot_after_start_and_stop(self) -> None:
        self.run_card_case(r"""
for(const [action,before,after] of [["start","stopped","downloading"],["stop","downloading","stopped"]]) {
  const Card=registry.get("transmission-torrents-card"); const card=new Card(); card.setConfig({});
  const oldPoll=deferred();const freshPoll=deferred();const hash="a".repeat(40);let reads=0;
  const row=status=>({id:1,name:"Film",hash_string:hash,status});
  card._hass={states:{[card.config.status_entity]:{state:"idle"}},callService:async(domain,service)=>{
    if(service==="torrent_action") return {response:{ok:true}};
    reads++;return reads===1 ? oldPoll.promise : freshPoll.promise;
  }};
  card._serviceTorrents=[row(before)];card._snapshotReady=true;
  card._snapshotEntry=card.config.entry_id;card._lastRefresh=Date.now()-8000;
  const poll=card._refreshTorrents(false);
  let finished=false;
  const changed=card._handleClick(click({disabled:false,dataset:{action,id:"1",hash,name:"Film"}})).then(()=>{finished=true;});
  await Promise.resolve();await Promise.resolve();await Promise.resolve();
  assert.equal(card._snapshotReady,false);assert.equal(finished,false);
  oldPoll.resolve({response:{torrents:[row(before)]}});
  for(let n=0;n<8;n++) await Promise.resolve();
  assert.equal(reads,2);assert.equal(card._snapshotReady,false);assert.equal(finished,false);
  freshPoll.resolve({response:{torrents:[row(after)]}});
  await Promise.all([poll,changed]);
  assert.equal(card._torrents()[0].status,after);assert.equal(card._canAct(hash),true);
  const expected=action==="start"?"stop":"start";
  assert.ok(card.shadowRoot.innerHTML.includes('data-action="'+expected+'"'));
}
""")

    def test_actions_use_pinned_hash_after_numeric_id_reuse(self) -> None:
        self.run_card_case(r"""
const Card=registry.get("transmission-torrents-card"); const card=new Card(); card.setConfig({});
const original="a".repeat(40); const calls=[];
card._hass={states:{[card.config.status_entity]:{state:"idle"}},callService:async(domain,service,data)=>{
  calls.push({domain,service,data});return {response:{ok:true}};
}};
card._snapshotReady=true;card._snapshotEntry=card.config.entry_id;card._lastRefresh=Date.now();
card._serviceTorrents=[{id:7,name:"Replacement",hash_string:"b".repeat(40),status:"stopped"}];
card._refreshTorrents=async()=>{};
for(const action of ["start","stop","remove"]) {
  await card._handleClick(click({disabled:false,dataset:{action,id:"7",hash:original,name:"Original"}}));
}
assert.equal(calls.length,3);
for(const call of calls) {
  assert.equal(call.domain,"rutracker_transmission"); assert.equal(call.service,"torrent_action");
  assert.equal(call.data.torrent_hash,original);assert.equal("id" in call.data,false);
}
""")

    def test_failed_refresh_disables_old_hash_actions(self) -> None:
        self.run_card_case(r"""
const Card=registry.get("transmission-torrents-card"); const card=new Card(); card.setConfig({});
card._hass={states:{[card.config.status_entity]:{state:"idle"}},callService:async()=>{throw Error("Offline");}};
card._snapshotReady=true;card._snapshotEntry=card.config.entry_id;card._lastRefresh=Date.now();
card._serviceTorrents=[{id:7,name:"Film",hash_string:"a".repeat(40),status:"stopped"}];
await card._refreshTorrents(true);
assert.equal(card._snapshotReady,false);
const buttons=card.shadowRoot.innerHTML.match(/<button[^>]*data-action="(?:play|start|remove)"[^>]*>/g);
assert.equal(buttons.length,3);assert.ok(buttons.every(value=>value.includes(" disabled")));
let calls=0;card._hass.callService=async()=>{calls++;};
await card._handleClick(click({disabled:false,dataset:{action:"start",id:"7",hash:"a".repeat(40)}}));
assert.equal(calls,0);
""")

    def test_background_snapshot_never_requests_a_ha_error_popup(self) -> None:
        self.run_card_case(r"""
for (const failure of [false,true]) {
 const Card=registry.get("transmission-torrents-card"),card=new Card();card.setConfig({entry_id:"captured"});
 const calls=[],delays=[];card._scheduleRefresh=delay=>delays.push(delay);
 card._hass={states:{[card.config.status_entity]:{state:"idle"}},callService:async(...args)=>{
  calls.push(args);if(failure)throw new Error("transmission_request_failed");
  return {response:{torrents:[],playback_supported:true}};
 }};
 await card._fetchTorrentSnapshot();
 assert.equal(calls.length,1);assert.equal(calls[0][0],"rutracker_transmission");
 assert.equal(calls[0][1],"get_torrents");assert.equal(calls[0][2].entry_id,"captured");
 assert.equal(calls[0][4],false);assert.equal(calls[0][5],true);
 assert.equal(card._snapshotReady,!failure);
 if(failure){assert.ok(card._message);assert.deepEqual(delays,[12000]);}
 else assert.equal(card._message,"");
}
""")


if __name__ == "__main__":
    started = time.monotonic()
    directory = Path(tempfile.mkdtemp(prefix="ha-torrent-search-", dir="/tmp"))
    path = directory / (
        "regression-"
        + time.strftime("%Y%m%dT%H%M%S")
        + "-"
        + uuid.uuid4().hex[:6]
        + ".log"
    )

    class Tee:
        """Isolated Tee test boundary."""

        def __init__(self, file) -> None:
            self.file = file

        def write(self, text) -> None:
            sys.stderr.write(text)
            self.file.write(text)

        def flush(self) -> None:
            sys.stderr.flush()
            self.file.flush()

    with os.fdopen(
        os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w"
    ) as log:
        stream = Tee(log)
        stream.write(f"Log: {path}\nStage: offline regression checks\n")
        suite = unittest.TestSuite(
            [
                unittest.defaultTestLoader.loadTestsFromTestCase(SearchBehaviorTests),
                unittest.defaultTestLoader.loadTestsFromTestCase(CardBehaviorTests),
                unittest.defaultTestLoader.loadTestsFromTestCase(
                    ScriptAddResponseTests
                ),
                unittest.defaultTestLoader.loadTestsFromTestCase(
                    TransmissionSnapshotTests
                ),
            ]
        )
        result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
        status = 0 if result.wasSuccessful() else 1
        stream.write(
            f"Elapsed: {time.monotonic() - started:.3f}s; return code: {status}\nLog: {path}\n"
        )
    raise SystemExit(status)
