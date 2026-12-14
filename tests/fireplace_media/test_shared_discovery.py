# Copyright (C) 2026 alex-mextner
"""Connect the real guinea-pig and fireplace adapters to shared discovery."""

import hashlib
import importlib.util
import io
import json
import os
import re
import unittest
from fnmatch import fnmatchcase
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import test_discover_fireplace_media as fixtures


class FireplaceSeedControls(unittest.TestCase):
    """Exercise the real CI entry point when its public indexes are unavailable."""

    def test_all_lena_references_reach_review_without_metadata_approval(self) -> None:
        identifiers = ("WEwmnDa2s9k", "nHLrPFCkhN4", "q87NJ-696WM")
        client = fixtures.FixtureMetadata(
            {
                "https://www.youtube.com/watch?v="
                + ident
                + "&hl=en": fixtures.watch_page(
                    ident, initial=fixtures.complete_initial()
                )
                for ident in identifiers
            }
        )
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            previous, catalog, output = (
                folder / name
                for name in ("previous.json", "catalog.json", "queue.json")
            )
            previous.write_text("{}")
            catalog.write_text('{"sources":[]}')
            output_text = io.StringIO()
            with (
                patch("sys.stdout", output_text),
                patch.object(fixtures.discovery, "PublicMetadata", return_value=client),
                patch.object(fixtures.discovery, "index_sources", return_value=[]),
                patch(
                    "sys.argv",
                    [
                        "discover",
                        "--previous",
                        str(previous),
                        "--catalog",
                        str(catalog),
                        "--output",
                        str(output),
                    ],
                ),
            ):
                self.assertEqual(fixtures.discovery.main(), 0)
            log_path = Path(json.loads(output_text.getvalue())["autolog"])
            self.addCleanup(log_path.unlink, missing_ok=True)
            self.assertEqual(
                json.loads(log_path.read_text().splitlines()[-1])["returncode"], 0
            )
            queue = json.loads(output.read_text())
        self.assertEqual(
            {row["youtube_id"] for row in queue["candidates"]}, set(identifiers)
        )
        self.assertTrue(all(row["selectable"] is False for row in queue["candidates"]))
        self.assertTrue(
            all(
                row["verification"]["real_recording"] is None
                for row in queue["candidates"]
            )
        )

    def test_saved_cursor_moves_the_extra_discovery_turn_to_next_origin(self) -> None:
        groups = [[f"origin{i}{j:04d}" for j in range(12)] for i in range(5)]
        helper = fixtures.DiscoveryOriginDiversity()
        queue, _, origins = helper.discover_groups(groups)
        next_queue, _, _ = helper.discover_groups(groups, queue)
        new_rows = next_queue["candidates"][len(queue["candidates"]) :]
        self.assertEqual(
            [row["discovery_origin"] for row in new_rows],
            [*origins[1:], origins[0], origins[1]],
        )
        self.assertEqual(next_queue["last_run"]["query_cursor"], 2)


# Credentials are only read by the real command's main().

spec = importlib.util.spec_from_file_location(
    "guinea_discovery",
    Path(__file__).parents[2] / "scripts/host/guinea_pig_discover.py",
)
guinea = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guinea)


def guinea_page(
    ident, *, channel="Cavy Calm", views=1, title="Guinea pigs eating 4K", asr=False
) -> str:
    """Native metadata fixture using the fields read on the home host."""
    player = {
        "playabilityStatus": {"status": "OK"},
        "videoDetails": {
            "videoId": ident,
            "title": title,
            "author": channel,
            "channelId": guinea.ambient.GUINEA_TRUSTED_CHANNELS.get(
                channel, "UC" + "0" * 22
            ),
            "lengthSeconds": "600",
            "viewCount": str(views),
            "shortDescription": "",
        },
        "streamingData": {"adaptiveFormats": [{"width": 3840, "height": 2160}]},
        "captions": {
            "playerCaptionsTracklistRenderer": {
                "captionTracks": [{"kind": "asr"}] if asr else []
            }
        },
    }
    return "var ytInitialPlayerResponse = " + json.dumps(player) + ";"


def guinea_search(*identifiers: str) -> str:
    """Use topic-bearing provider titles."""
    data = {
        "contents": [
            {
                "videoRenderer": {
                    "videoId": ident,
                    "title": {"runs": [{"text": "Guinea pigs eating 4K"}]},
                }
            }
            for ident in identifiers
        ]
    }
    if not identifiers:
        data["contents"] = [
            {"messageRenderer": {"text": {"runs": [{"text": "No results found"}]}}}
        ]
    return "var ytInitialData = " + json.dumps(data) + ";"


def guinea_client(groups, pages) -> fixtures.FixtureMetadata:
    """Serve the real eight fixed query URLs and explicit watch pages."""
    urls = guinea.ambient.index_sources(guinea.ambient.GUINEA_PIGS)
    data = {
        url: guinea_search(*(groups[i] if i < len(groups) else []))
        for i, url in enumerate(urls)
    }
    data.update(
        {
            "https://www.youtube.com/watch?v=" + ident + "&hl=en": page
            for ident, page in pages.items()
        }
    )
    return fixtures.FixtureMetadata(data)


class TodoFixture(guinea.HomeAssistant):
    """Exercise the real known/add adapters against a stateful HA service."""

    def __init__(self, items=(), *, lose_ack=False) -> None:
        self.items = list(items)
        self.added = []
        self.lose_ack = lose_ack

    def call(self, path, body) -> dict | list:
        if path.startswith("/api/services/todo/get_items"):
            if body != {
                "entity_id": guinea.TODO,
                "status": ["needs_action", "completed"],
            }:
                message = "Completed todo history must be included"
                raise AssertionError(message)
            return {"service_response": {guinea.TODO: {"items": self.items}}}
        if path != "/api/services/todo/add_item":
            message = "Unexpected Home Assistant service"
            raise AssertionError(message)
        self.added.append(body)
        self.items.append(
            {"description": body["description"], "status": "needs_action"}
        )
        if self.lose_ack:
            self.lose_ack = False
            message = "Fixture lost add acknowledgement"
            raise TimeoutError(message)
        return []


class GuineaDiscoveryControls(unittest.TestCase):
    """Exercise durable state and the actual HA todo adapter."""

    def test_completed_rejected_and_duplicate_ids_preserve_trusted_ranking(
        self,
    ) -> None:
        completed, rejected, best, next_best, popular = (
            f"source{i:05d}" for i in range(5)
        )
        ha = TodoFixture(
            [{"description": "youtube:" + completed, "status": "completed"}]
        )
        client = guinea_client(
            [[completed, rejected, best, popular], [best, next_best]],
            {
                best: guinea_page(best, views=2),
                next_best: guinea_page(next_best, views=1),
                popular: guinea_page(popular, channel="Unknown", views=999999),
            },
        )
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "rejected.json").write_text(json.dumps([rejected]))
            receipt = guinea.run(
                ha, client, folder, dry_run=False, limit=2, pause=lambda _: None
            )
        self.assertEqual(receipt["selected"], [best, next_best])
        self.assertEqual(len(ha.added), 2)
        watched = [url for url in client.requested if "/watch?" in url]
        self.assertEqual(len(watched), 3)
        self.assertEqual(len(watched), len(set(watched)))
        self.assertFalse(any(completed in url or rejected in url for url in watched))

    def test_provider_auth_block_retries_without_content_blacklist(self) -> None:
        ident = "source00001"
        blocked = 'var ytInitialPlayerResponse = {"playabilityStatus":{"status":"LOGIN_REQUIRED"}};'
        ha = TodoFixture()
        first = guinea_client([[ident]], {ident: blocked})
        second = guinea_client([], {ident: guinea_page(ident)})
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            receipt = guinea.run(
                ha, first, folder, dry_run=False, limit=2, pause=lambda _: None
            )
            self.assertEqual(receipt["retry_pending"], 1)
            self.assertEqual(json.loads((folder / "rejected.json").read_text()), [])
            receipt = guinea.run(
                ha, second, folder, dry_run=False, limit=2, pause=lambda _: None
            )
            self.assertEqual(receipt["selected"], [ident])
            self.assertEqual(receipt["retry_pending"], 0)
        self.assertEqual(len(ha.added), 1)

    def test_raw_no_talking_promise_survives_normalization_before_asr_rule(
        self,
    ) -> None:
        info = guinea.ambient.video_metadata(
            guinea.ambient.embedded(
                guinea_page(
                    "source00001",
                    channel="Unknown",
                    title="Guinea pigs eating no talking no music",
                    asr=True,
                ),
                "ytInitialPlayerResponse =",
            )
        )
        self.assertIsNone(guinea.ambient.guinea_verdict(info))
        self.assertEqual(
            guinea.ambient.guinea_verdict({**info, "title": "Guinea pigs eating"}),
            "speech detected",
        )

    def test_dry_run_retains_state_bytes_and_never_adds(self) -> None:
        ident = "source00001"
        client = guinea_client([[ident]], {ident: guinea_page(ident)})
        ha = TodoFixture()
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            original = {
                "rejected.json": b"[ ]\n",
                "discovery.json": b'{"version":1,"retry":[]}\n',
            }
            for name, data in original.items():
                (folder / name).write_bytes(data)
            receipt = guinea.run(
                ha, client, folder, dry_run=True, limit=2, pause=lambda _: None
            )
            self.assertEqual(receipt["selected"], [ident])
            self.assertEqual(
                {name: (folder / name).read_bytes() for name in original}, original
            )
        self.assertEqual(ha.added, [])

    def test_unknown_todo_history_fails_before_public_fetch_or_write(self) -> None:
        ha = TodoFixture()
        ha.known = lambda: guinea.known_ids({"service_response": {}})
        client = guinea_client([], {})
        with TemporaryDirectory() as directory, self.assertRaises(ValueError):
            guinea.run(
                ha,
                client,
                Path(directory),
                dry_run=False,
                limit=2,
                pause=lambda _: None,
            )
        self.assertEqual(client.requested, [])
        self.assertEqual(ha.added, [])

    def test_lost_add_ack_stops_run_and_next_run_reads_actual_ha_history(self) -> None:
        first, second = "source00001", "source00002"
        pages = {first: guinea_page(first, views=2), second: guinea_page(second)}
        ha = TodoFixture(lose_ack=True)
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            receipt = guinea.run(
                ha,
                guinea_client([[first, second]], pages),
                folder,
                dry_run=False,
                limit=2,
                pause=lambda _: None,
            )
            self.assertEqual(receipt["outcome"], "unconfirmed")
            self.assertEqual(receipt["added"], 0)
            self.assertEqual(len(receipt["uncertain"]), 1)
            self.assertEqual(len(ha.added), 1)
            followup = guinea_client([[first, second]], {second: pages[second]})
            guinea.run(
                ha, followup, folder, dry_run=False, limit=2, pause=lambda _: None
            )
        self.assertEqual(
            [row["description"].splitlines()[0] for row in ha.added],
            ["youtube:" + first, "youtube:" + second],
        )

    def test_retry_failures_move_behind_other_pending_candidates(self) -> None:
        ids = [f"source{i:05d}" for i in range(5)]
        previous = {
            "retry": [
                {"id": ident, "title": "Guinea pigs", "origin": "prior"}
                for ident in ids
            ]
        }
        first = guinea_client(
            [], {ident: OSError("public failure") for ident in ids[:3]}
        )
        one = guinea.discover(first, set(), set(), previous, pause=lambda _: None)
        self.assertEqual(
            [row["id"] for row in one["state"]["retry"]], ids[3:] + ids[:3]
        )


class GuineaRecoveryControls(unittest.TestCase):
    """Recovered metadata remains queued until HA confirms the item exists."""

    def test_three_recovered_items_survive_two_item_limit_and_missing_indexes(
        self,
    ) -> None:
        ids = [f"source{i:05d}" for i in range(3)]
        ha = TodoFixture()
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "discovery.json").write_text(
                json.dumps(
                    {
                        "version": 1,
                        "retry": [
                            {"id": ident, "title": "Guinea pigs", "origin": "prior"}
                            for ident in ids
                        ],
                    }
                )
            )
            guinea.run(
                ha,
                guinea_client([], {ident: guinea_page(ident) for ident in ids}),
                folder,
                dry_run=False,
                limit=2,
                pause=lambda _: None,
            )
            remaining = json.loads((folder / "discovery.json").read_text())["retry"]
            self.assertEqual([row["id"] for row in remaining], [ids[2]])
            guinea.run(
                ha,
                guinea_client([], {ids[2]: guinea_page(ids[2])}),
                folder,
                dry_run=False,
                limit=2,
                pause=lambda _: None,
            )
            self.assertEqual(
                json.loads((folder / "discovery.json").read_text())["retry"], []
            )
        self.assertEqual(len(ha.added), 3)

    def test_lost_ack_preserves_other_recovered_items_without_new_search_hits(
        self,
    ) -> None:
        ids = ["source00001", "source00002"]
        ha = TodoFixture(lose_ack=True)
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "discovery.json").write_text(
                json.dumps(
                    {
                        "version": 1,
                        "retry": [
                            {"id": ident, "title": "Guinea pigs", "origin": "prior"}
                            for ident in ids
                        ],
                    }
                )
            )
            receipt = guinea.run(
                ha,
                guinea_client([], {ident: guinea_page(ident) for ident in ids}),
                folder,
                dry_run=False,
                limit=2,
                pause=lambda _: None,
            )
            self.assertEqual(receipt["outcome"], "unconfirmed")
            self.assertEqual(receipt["added"], 0)
            self.assertEqual(len(receipt["uncertain"]), 1)
            guinea.run(
                ha,
                guinea_client([], {ids[1]: guinea_page(ids[1])}),
                folder,
                dry_run=False,
                limit=2,
                pause=lambda _: None,
            )
        self.assertEqual(len(ha.added), 2)

    def test_missing_native_policy_fields_remain_retryable(self) -> None:
        ident = "source00001"
        for field in ("title", "lengthSeconds", "author", "videoId", "channelId"):
            player = guinea.ambient.embedded(
                guinea_page(ident), "ytInitialPlayerResponse ="
            )
            del player["videoDetails"][field]
            page = "var ytInitialPlayerResponse = " + json.dumps(player) + ";"
            with self.subTest(field=field):
                result = guinea.discover(
                    guinea_client([[ident]], {ident: page}),
                    set(),
                    set(),
                    {},
                    pause=lambda _: None,
                )
                self.assertEqual(result["rejected"], set())
                self.assertEqual(
                    [row["id"] for row in result["state"]["retry"]], [ident]
                )

    def test_first_complete_hit_wins_over_later_inconsistent_duplicate_title(
        self,
    ) -> None:
        ident = "source00001"
        client = guinea_client([[ident], [ident]], {ident: guinea_page(ident)})
        urls = guinea.ambient.index_sources(guinea.ambient.GUINEA_PIGS)
        client.responses[urls[1]] = guinea_search(ident).replace(
            "Guinea pigs eating 4K", "Guinea pigs care guide"
        )
        result = guinea.discover(client, set(), set(), {}, pause=lambda _: None)
        self.assertEqual([row[0] for row in result["picks"]], [ident])
        self.assertEqual(result["rejected"], set())

    def test_missing_search_title_uses_native_metadata_instead_of_blacklist(
        self,
    ) -> None:
        ident = "source00001"
        client = guinea_client([], {ident: guinea_page(ident)})
        url = guinea.ambient.index_sources(guinea.ambient.GUINEA_PIGS)[0]
        client.responses[url] = (
            "var ytInitialData = "
            + json.dumps({"contents": [{"lockupViewModel": {"contentId": ident}}]})
            + ";"
        )
        result = guinea.discover(client, set(), set(), {}, pause=lambda _: None)
        self.assertEqual([row[0] for row in result["picks"]], [ident])
        self.assertEqual(result["rejected"], set())


class GuineaMetadataRaceControls(unittest.TestCase):
    """Incomplete provider fields and concurrent todo changes stay recoverable."""

    def test_non_string_search_titles_require_native_inspection(self) -> None:
        ident = "source00001"
        for layout, title in product(
            ("lockup", "renderer"), (None, {}, 42, ["Guinea pigs"])
        ):
            with self.subTest(layout=layout, title=title):
                if layout == "lockup":
                    row = {
                        "lockupViewModel": {
                            "contentId": ident,
                            "metadata": {
                                "lockupMetadataViewModel": {"title": {"content": title}}
                            },
                        }
                    }
                else:
                    row = {
                        "videoRenderer": {
                            "videoId": ident,
                            "title": {"runs": [{"text": title}]},
                        }
                    }
                client = guinea_client([], {ident: guinea_page(ident)})
                url = guinea.ambient.index_sources(guinea.ambient.GUINEA_PIGS)[0]
                client.responses[url] = (
                    "var ytInitialData = " + json.dumps({"contents": [row]}) + ";"
                )
                result = guinea.discover(
                    client,
                    set(),
                    set(),
                    {"retry": [{"id": ident, "title": "", "origin": "prior"}]},
                    pause=lambda _: None,
                )
                self.assertEqual([row[0] for row in result["picks"]], [ident])
                self.assertEqual(result["rejected"], set())
                self.assertEqual(
                    len([url for url in client.requested if "/watch?" in url]), 1
                )

    def test_malformed_description_retries_and_next_candidate_still_runs(
        self,
    ) -> None:
        first, second = "source00001", "source00002"
        for description in (None, {}, [], 42):
            with self.subTest(description=description):
                player = guinea.ambient.embedded(
                    guinea_page(first), "ytInitialPlayerResponse ="
                )
                player["videoDetails"]["shortDescription"] = description
                result = guinea.discover(
                    guinea_client(
                        [[first, second]],
                        {
                            first: "var ytInitialPlayerResponse = "
                            + json.dumps(player)
                            + ";",
                            second: guinea_page(second),
                        },
                    ),
                    set(),
                    set(),
                    {},
                    pause=lambda _: None,
                )
                self.assertEqual([row[0] for row in result["picks"]], [second])
                self.assertEqual(result["rejected"], set())
                self.assertIn(first, [row["id"] for row in result["state"]["retry"]])

    def test_todo_insertions_and_completions_during_discovery_are_not_readded(
        self,
    ) -> None:
        ids = ["source00001", "source00002", "source00003"]
        for status in ("needs_action", "completed"):
            with self.subTest(status=status), TemporaryDirectory() as directory:
                ha = TodoFixture()
                client = guinea_client(
                    [ids],
                    {
                        ident: guinea_page(ident, views=3 - i)
                        for i, ident in enumerate(ids)
                    },
                )
                original_get = client.get

                def concurrent_get(
                    url, fixture=ha, current_status=status, get=original_get
                ) -> str:
                    if "/watch?v=" + ids[0] in url:
                        fixture.items.append(
                            {
                                "description": "youtube:" + ids[0],
                                "status": current_status,
                            }
                        )
                    return get(url)

                client.get = concurrent_get
                receipt = guinea.run(
                    ha,
                    client,
                    Path(directory),
                    dry_run=False,
                    limit=2,
                    pause=lambda _: None,
                )
                self.assertEqual(receipt["selected"], ids[1:])
                self.assertEqual(receipt["added"], 2)
                self.assertEqual(
                    [row["description"].splitlines()[0] for row in ha.added],
                    ["youtube:" + ident for ident in ids[1:]],
                )
                self.assertEqual(
                    json.loads((Path(directory) / "discovery.json").read_text())[
                        "retry"
                    ],
                    [],
                )

    def cli(self, ha, client) -> tuple[int, dict]:
        """Execute the real command boundary with only its external I/O replaced."""
        original_run = guinea.run
        with TemporaryDirectory() as directory:
            stdout, stderr = io.StringIO(), io.StringIO()
            with (
                patch.object(guinea, "STATE", Path(directory)),
                patch.object(guinea, "env_token", return_value="fixture"),
                patch.object(guinea, "HomeAssistant", return_value=ha),
                patch.object(guinea, "PublicMetadata", return_value=client),
                patch.object(
                    guinea,
                    "run",
                    side_effect=lambda *args, **kw: original_run(
                        *args, **kw, pause=lambda _: None
                    ),
                ),
                patch("sys.argv", ["guinea-pig-discover"]),
                patch("sys.stdout", stdout),
                patch("sys.stderr", stderr),
            ):
                code = guinea.main()
            receipt = json.loads(stdout.getvalue())
            autolog = Path(receipt["autolog"])
            self.addCleanup(autolog.unlink, missing_ok=True)
            self.assertEqual(json.loads(autolog.read_text().splitlines()[-1]), receipt)
        return code, receipt

    def test_cli_distinguishes_unavailable_partial_and_unconfirmed_results(
        self,
    ) -> None:
        urls = guinea.ambient.index_sources(guinea.ambient.GUINEA_PIGS)
        cases = [
            (
                "unavailable",
                1,
                fixtures.FixtureMetadata(
                    {url: OSError("provider unavailable") for url in urls}
                ),
                TodoFixture(),
            ),
            ("partial", 2, guinea_client([], {}), TodoFixture()),
            (
                "unconfirmed",
                1,
                guinea_client(
                    [["source00001"]], {"source00001": guinea_page("source00001")}
                ),
                TodoFixture(),
            ),
        ]
        cases[1][2].responses[urls[0]] = OSError("one search unavailable")
        cases[2][3].add = lambda _ident, _info: None
        for outcome, expected_code, client, ha in cases:
            with self.subTest(outcome=outcome):
                code, receipt = self.cli(ha, client)
                self.assertEqual(code, expected_code)
                self.assertEqual(receipt["returncode"], expected_code)
                self.assertEqual(receipt["outcome"], outcome)
                self.assertEqual(
                    receipt["stage"], "partial" if outcome == "partial" else "failed"
                )

    def test_error_only_search_roots_are_provider_failures(self) -> None:
        roots = (
            {},
            None,
            {"contents": []},
            {
                "alerts": [
                    {
                        "alertRenderer": {
                            "type": "ERROR",
                            "text": {"runs": [{"text": "Try again later"}]},
                        }
                    }
                ]
            },
        )
        urls = guinea.ambient.index_sources(guinea.ambient.GUINEA_PIGS)
        for initial in roots:
            with self.subTest(initial=initial):
                page = "var ytInitialData = " + json.dumps(initial) + ";"
                ha = TodoFixture()
                code, receipt = self.cli(
                    ha, fixtures.FixtureMetadata(dict.fromkeys(urls, page))
                )
                self.assertEqual(code, 1)
                self.assertEqual(receipt["outcome"], "unavailable")
                self.assertEqual(len(receipt["errors"]), len(urls))
                self.assertEqual(ha.added, [])

    def test_later_add_timeout_receipt_retains_confirmed_progress(self) -> None:
        ids = ["source00001", "source00002", "source00003"]

        class LaterTimeoutTodo(TodoFixture):
            def add(self, ident, info) -> None:
                super().add(ident, info)
                if len(self.added) == 2:
                    message = "Second acknowledgement lost"
                    raise TimeoutError(message)

        ha = LaterTimeoutTodo()
        code, receipt = self.cli(
            ha,
            guinea_client(
                [ids],
                {ident: guinea_page(ident, views=3 - i) for i, ident in enumerate(ids)},
            ),
        )
        self.assertEqual(code, 1)
        self.assertEqual(receipt["outcome"], "unconfirmed")
        self.assertEqual(receipt["added"], 1)
        self.assertEqual(receipt["selected"], ids[:2])
        self.assertEqual(receipt["uncertain"], [ids[1]])
        self.assertIn(
            {"stage": "todo_add", "id": ids[1], "error_class": "TimeoutError"},
            receipt["errors"],
        )
        self.assertEqual(len(ha.added), 2)

    def test_pending_candidate_ignores_stale_bad_search_title(self) -> None:
        ident = "source00001"
        client = guinea_client([[ident]], {ident: guinea_page(ident)})
        url = guinea.ambient.index_sources(guinea.ambient.GUINEA_PIGS)[0]
        client.responses[url] = guinea_search(ident).replace(
            "Guinea pigs eating 4K", "Guinea pigs care guide"
        )
        result = guinea.discover(
            client,
            set(),
            set(),
            {"retry": [{"id": ident, "title": "Guinea pigs", "origin": "prior"}]},
            pause=lambda _: None,
        )
        self.assertEqual([row[0] for row in result["picks"]], [ident])
        self.assertEqual(result["rejected"], set())
        self.assertTrue(any("/watch?" in url for url in client.requested))

    def test_trusted_display_name_cannot_impersonate_the_verified_channel(
        self,
    ) -> None:
        player = guinea.ambient.embedded(
            guinea_page("source00001", asr=True), "ytInitialPlayerResponse ="
        )
        player["videoDetails"]["shortDescription"] = "Care guide with narration"
        player["videoDetails"]["channelId"] = "UC" + "0" * 22
        impostor = guinea.ambient.video_metadata(player)
        self.assertIsNotNone(guinea.ambient.guinea_verdict(impostor))
        self.assertFalse(guinea.ambient.rank(guinea.ambient.GUINEA_PIGS, impostor)[0])
        player["videoDetails"]["channelId"] = "UCeatBLZ56lGmcBisvlIoWPw"
        trusted = guinea.ambient.video_metadata(player)
        self.assertIsNone(guinea.ambient.guinea_verdict(trusted))
        self.assertTrue(guinea.ambient.rank(guinea.ambient.GUINEA_PIGS, trusted)[0])


class ArtifactLayoutControls(unittest.TestCase):
    """The actual queue upload must match preserve's flat download paths."""

    def test_queue_artifact_keeps_flat_files_when_logs_live_under_tmp(self) -> None:
        workflow = (
            Path(__file__).parents[2] / ".github/workflows/discover-fireplace-media.yml"
        ).read_text()
        block = workflow.split(
            "      - name: Keep the candidate queue and run receipt\n", 1
        )[1].split("\n      - ", 1)[0]
        paths = []
        collecting = False
        for line in block.splitlines():
            if line.strip() == "path: |":
                collecting = True
            elif collecting and line.startswith("            "):
                paths.append(
                    line.strip().replace(
                        "${{ runner.temp }}", "/home/runner/work/_temp"
                    )
                )
            elif collecting:
                break
        parents = [str(Path(path).parent) for path in paths]
        root = Path(os.path.commonpath(parents))
        names = {str(Path(path).relative_to(root)) for path in paths}
        self.assertEqual(names, {"fireplace-candidates.json", "queue-base.json"})
        self.assertIn("queue/queue-base.json", workflow)
        self.assertIn("queue/fireplace-candidates.json", workflow)

    def test_packaged_guinea_playback_test_includes_its_source_fixture(self) -> None:
        root = Path(__file__).parents[2]
        spec = importlib.util.spec_from_file_location(
            "ambient_artifact", root / "scripts/ci/phone_runtime_artifact.py"
        )
        artifact = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(artifact)
        fixture = "tests/fireplace_media/fixtures/guinea-pig-playback-before.json"
        paths = (
            artifact.EXTRA_SOURCE
            | {"scripts/host/" + name for name in artifact.HOST_MODULES}
            | {fixture, "tests/kodi_fireplace_ha/test_guinea_pig_playback.py"}
        )
        manifest = {
            "files": [
                {
                    "path": name,
                    "mode": "100644",
                    "sha256": hashlib.sha256((root / name).read_bytes()).hexdigest(),
                }
                for name in paths
            ]
        }
        selected = artifact.selected_source(manifest)
        self.assertTrue(
            "source/" + fixture in selected, "packaged playback fixture missing"
        )

    def test_runtime_workflow_triggers_for_each_new_packaged_ha_input(self) -> None:
        workflow = (
            Path(__file__).parents[2] / ".github/workflows/kodi-phone-artifact.yml"
        ).read_text()
        paths = (
            "packages/ambient_media.yaml",
            "scripts/ha/morskie_svinki_na_proektore.json",
            "tests/fireplace_media/fixtures/guinea-pig-playback-before.json",
        )
        for event in ("push", "pull_request"):
            block = re.search(
                r"(?ms)^  " + event + r":\n(.*?)(?=^  [a-z_]+:|\Z)", workflow
            )[1]
            patterns = re.findall(r'^\s+- "([^"]+)"$', block, re.MULTILINE)
            for path in paths:
                with self.subTest(event=event, path=path):
                    self.assertTrue(any(fnmatchcase(path, value) for value in patterns))
