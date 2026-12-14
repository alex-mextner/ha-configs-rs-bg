# Copyright (c) 2026 alex-mextner
"""Protect candidate-only discovery and the user's 52-minute recordings."""

import base64
import copy
import http.client
import importlib.util
import json
import os
import unittest
from contextlib import chdir
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "fireplace_discovery",
    Path(__file__).parents[2] / "scripts/ci/discover_fireplace_media.py",
)
discovery = importlib.util.module_from_spec(spec)
spec.loader.exec_module(discovery)


class CandidateDiscoveryControls(unittest.TestCase):
    """Check that source claims never become automatic playback permission."""

    def test_52_minute_recording_is_preserved_without_approval(self) -> None:
        player = {
            "videoDetails": {
                "lengthSeconds": "3154",
                "title": "No AI real fireplace",
                "author": "Camera operator",
                "channelId": "UCtest",
            }
        }
        item = discovery.candidate_from_metadata("nHLrPFCkhN4", player, {}, "operator")
        self.assertEqual(item["duration_seconds"], 3154)
        self.assertEqual(item["verification"]["status"], "candidate")
        self.assertIsNone(item["verification"]["real_recording"])
        self.assertIsNone(item["verification"]["room_visible"])
        self.assertIsNone(item["verification"]["video_loop_seconds"])
        self.assertIsNone(item["verification"]["audio_loop_seconds"])
        self.assertFalse(item["selectable"])

    def test_creator_ai_disclosure_is_rejected_even_with_real_title(self) -> None:
        player = {"videoDetails": {"lengthSeconds": "7200", "title": "REAL fireplace"}}
        initial = {
            "nested": [
                {
                    "howThisWasMadeSectionViewModel": {
                        "bodyHeader": {"content": "Made with AI"}
                    }
                }
            ]
        }
        item = discovery.candidate_from_metadata(
            "q87NJ-696WM", player, initial, "search"
        )
        self.assertEqual(item["verification"]["status"], "rejected")
        self.assertIn("creator_ai_disclosure", item["reasons"])
        self.assertFalse(item["selectable"])

    def test_queue_keeps_review_history_and_ignores_catalog_ids(self) -> None:
        previous = {
            "candidates": [
                {
                    "youtube_id": "Loo-v-Jbnwg",
                    "notes": "needs room proof",
                    "verification": {"status": "candidate"},
                }
            ]
        }
        found = [
            {"youtube_id": "hxIOUY-lYls"},
            {"youtube_id": "Loo-v-Jbnwg"},
            {"youtube_id": "newVideoID1"},
        ]
        queue = discovery.merge_candidates(previous, found, {"hxIOUY-lYls"})
        self.assertEqual(
            {x["youtube_id"] for x in queue["candidates"]},
            {"Loo-v-Jbnwg", "newVideoID1"},
        )
        kept = next(x for x in queue["candidates"] if x["youtube_id"] == "Loo-v-Jbnwg")
        self.assertEqual(kept["notes"], "needs room proof")


def watch_page(
    ident: str, *, initial: dict | None = None, duration: object = "3154"
) -> str:
    """Build inert public page assignments with independently controlled panels."""
    player = {
        "videoDetails": {
            "videoId": ident,
            "lengthSeconds": duration,
            "title": "Filmed room",
            "author": "Camera operator",
            "shortDescription": "One camera recording.",
        }
    }
    page = "var ytInitialPlayerResponse = " + json.dumps(player) + ";"
    if initial is not None:
        page += "var ytInitialData = " + json.dumps(initial) + ";"
    return page


def complete_initial() -> dict:
    """Represent the public watch-page root, with no AI disclosure panel."""
    return {"contents": {"twoColumnWatchNextResults": {"results": {}}}}


def search_page(*identifiers: str) -> str:
    """Preserve the provider's original relevance order in a nested response."""
    initial = {
        "contents": [
            {"videoRenderer": {"videoId": ident, "title": {"runs": [{"text": ident}]}}}
            for ident in identifiers
        ]
    }
    if not identifiers:
        initial["contents"] = [
            {"messageRenderer": {"text": {"runs": [{"text": "No results found"}]}}}
        ]
    return "var ytInitialData = " + json.dumps(initial) + ";"


class FixtureMetadata:
    """Allow only the explicitly supplied public index and watch requests."""

    def __init__(self, responses: dict) -> None:
        self.responses = responses
        self.requested = []
        self.bytes = 0

    def get(self, url: str) -> str:
        self.requested.append(url)
        value = self.responses[url]
        if isinstance(value, Exception):
            raise value
        self.bytes += len(value.encode())
        return value


class DiscoveryFailureBoundaries(unittest.TestCase):
    """Exercise the real discover/merge path through recoverable provider failures."""

    first = "nHLrPFCkhN4"
    second = "hxIOUY-lYls"
    index = "https://www.youtube.com/results?search_query=fireplace"

    def run_discovery(self, responses: dict, previous: dict | None = None) -> tuple:
        client = FixtureMetadata(responses)
        with (
            patch.object(discovery, "PublicMetadata", return_value=client),
            patch.object(discovery, "index_sources", return_value=[self.index]),
        ):
            queue = discovery.discover(previous or {}, set())
        return queue, client

    def watch(self, ident: str) -> str:
        return "https://www.youtube.com/watch?v=" + ident + "&hl=en"

    def test_previous_review_rows_survive_id_only_and_catalog_promotion(self) -> None:
        rows = [
            {"id": self.first, "notes": "operator review pending"},
            {"id": "local-reviewed", "notes": "keep this non-YouTube evidence"},
            {
                "youtube_id": self.second,
                "verification": {"status": "verified", "reviewed_at": "2026-11-28"},
                "selectable": False,
                "notes": "admitted elsewhere, retain its history",
            },
        ]
        queue = discovery.merge_candidates({"candidates": rows}, [], {self.second})
        self.assertEqual(queue["candidates"], rows)

    def test_public_search_retains_the_first_twelve_relevant_results(self) -> None:
        ids = [f"source{i:05d}" for i in range(20)]
        items = discovery.scan_index(search_page(*ids), self.index)
        self.assertEqual([item["id"] for item in items], ids[:12])

    def test_missing_ai_panel_metadata_is_explicitly_retryable(self) -> None:
        queue, _ = self.run_discovery(
            {
                self.index: search_page(self.first),
                self.watch(self.first): watch_page(self.first),
            }
        )
        item = queue["candidates"][0]
        self.assertEqual(item["duration_seconds"], 3154)
        self.assertIn("ai_disclosure_unchecked", item["reasons"])
        self.assertFalse(item["selectable"])

    def test_transient_candidate_is_reinspected_and_ai_disclosure_rejects_it(
        self,
    ) -> None:
        previous = discovery.candidate_from_metadata(self.first, {}, {}, "operator")
        previous["reasons"].append("watch_metadata_unavailable")
        previous["first_seen_at"] = "2026-10-01T00:00:00+00:00"
        previous["notes"] = "Retain my review note"
        panel = complete_initial()
        panel["engagementPanels"] = [
            {
                "howThisWasMadeSectionViewModel": {
                    "bodyHeader": {"content": "Made with AI"}
                }
            }
        ]
        queue, client = self.run_discovery(
            {
                self.index: search_page(self.first),
                self.watch(self.first): watch_page(self.first, initial=panel),
            },
            {"candidates": [previous]},
        )
        self.assertIn(self.watch(self.first), client.requested)
        item = queue["candidates"][0]
        self.assertEqual(item["verification"]["status"], "rejected")
        self.assertIn("creator_ai_disclosure", item["reasons"])
        self.assertNotIn("watch_metadata_unavailable", item["reasons"])
        self.assertNotIn("ai_disclosure_unchecked", item["reasons"])
        self.assertEqual(item["first_seen_at"], previous["first_seen_at"])
        self.assertEqual(item["notes"], previous["notes"])

    def test_human_review_is_never_reinspected_or_overwritten(self) -> None:
        previous = {
            "youtube_id": self.first,
            "selectable": False,
            "reasons": ["watch_metadata_unavailable"],
            "verification": {"status": "rejected", "reviewed_at": "2026-11-28"},
            "notes": "Native frames confirmed a short loop",
        }
        queue, client = self.run_discovery(
            {self.index: search_page(self.first)}, {"candidates": [previous]}
        )
        self.assertEqual(queue["candidates"], [previous])
        self.assertEqual(client.requested, [self.index])

    def test_truncated_watch_response_keeps_the_next_candidate(self) -> None:
        queue, _ = self.run_discovery(
            {
                self.index: search_page(self.first, self.second),
                self.watch(self.first): http.client.IncompleteRead(b"partial", 100),
                self.watch(self.second): watch_page(
                    self.second, initial=complete_initial()
                ),
            }
        )
        self.assertEqual(
            {item["youtube_id"] for item in queue["candidates"]},
            {self.first, self.second},
        )
        failed = next(
            item for item in queue["candidates"] if item["youtube_id"] == self.first
        )
        self.assertIn("watch_metadata_unavailable", failed["reasons"])
        self.assertEqual(queue["last_run"]["status"], "completed")

    def test_changed_watch_shape_is_isolated_per_recording(self) -> None:
        queue, _ = self.run_discovery(
            {
                self.index: search_page(self.first, self.second),
                self.watch(self.first): watch_page(
                    self.first, initial=complete_initial(), duration=[]
                ),
                self.watch(self.second): watch_page(
                    self.second, initial=complete_initial()
                ),
            }
        )
        items = {item["youtube_id"]: item for item in queue["candidates"]}
        self.assertIn("watch_metadata_unavailable", items[self.first]["reasons"])
        self.assertEqual(items[self.second]["duration_seconds"], 3154)

    def test_truncated_index_does_not_discard_other_indexes(self) -> None:
        second_index = "https://www.youtube.com/results?search_query=room"
        client = FixtureMetadata(
            {
                self.index: http.client.IncompleteRead(b"partial", 20),
                second_index: search_page(self.first),
                self.watch(self.first): watch_page(
                    self.first, initial=complete_initial()
                ),
            }
        )
        with (
            patch.object(discovery, "PublicMetadata", return_value=client),
            patch.object(
                discovery, "index_sources", return_value=[self.index, second_index]
            ),
        ):
            queue = discovery.discover({}, set())
        self.assertEqual(queue["candidates"][0]["youtube_id"], self.first)
        self.assertEqual(queue["last_run"]["status"], "completed")
        self.assertEqual(len(queue["last_run"]["errors"]), 1)

    def test_id_only_history_does_not_become_a_duplicate_watch_request(self) -> None:
        old = {"id": self.first, "notes": "Already under operator review"}
        queue, client = self.run_discovery(
            {self.index: search_page(self.first)}, {"candidates": [old]}
        )
        self.assertEqual(queue["candidates"], [old])
        self.assertEqual(client.requested, [self.index])

    def test_retry_budget_keeps_the_oldest_three_and_preserves_every_other_row(
        self,
    ) -> None:
        identifiers = [f"source{i:05d}" for i in range(5)]
        previous = []
        responses = {self.index: search_page()}
        for index, ident in enumerate(identifiers):
            item = discovery.candidate_from_metadata(ident, {}, {}, "operator")
            item["reasons"].append("watch_metadata_unavailable")
            item["metadata_checked_at"] = f"2026-10-{index + 1:02d}T00:00:00+00:00"
            previous.append(item)
            if index < 3:
                responses[self.watch(ident)] = OSError("ordinary public failure")
        queue, client = self.run_discovery(responses, {"candidates": previous})
        self.assertEqual(client.requested[1:], [self.watch(i) for i in identifiers[:3]])
        self.assertEqual(queue["last_run"]["metadata_retries"], 3)
        self.assertEqual(queue["last_run"]["new_candidates"], 0)
        self.assertEqual(queue["candidates"][3:], previous[3:])
        self.assertEqual(len(queue["candidates"]), len(previous))

    def test_documented_altered_content_label_is_not_a_clean_result(self) -> None:
        panel = {
            "howThisWasMadeSectionViewModel": {
                "bodyHeader": {"content": "Altered or synthetic content"}
            }
        }
        self.assertTrue(discovery.creator_discloses_ai(panel))


class DiscoveryOriginDiversity(unittest.TestCase):
    """Keep a busy feed from consuming the entire candidate review budget."""

    def discover_groups(
        self,
        groups: list[list[str]],
        previous: dict | None = None,
        known: set[str] | None = None,
    ) -> tuple:
        """Serve the real five indexes and watch pages without network access."""
        origins = discovery.index_sources()
        self.assertEqual(len(groups), len(origins))
        responses = {}
        for origin, identifiers in zip(origins, groups, strict=True):
            if "/feeds/" in origin:
                responses[origin] = (
                    "<feed>"
                    + "".join(
                        "<entry><yt:videoId>"
                        + ident
                        + "</yt:videoId><title>"
                        + ident
                        + "</title></entry>"
                        for ident in identifiers
                    )
                    + "</feed>"
                )
            else:
                responses[origin] = search_page(*identifiers)
            for ident in identifiers:
                responses["https://www.youtube.com/watch?v=" + ident + "&hl=en"] = (
                    watch_page(ident, initial=complete_initial())
                )
        client = FixtureMetadata(responses)
        with patch.object(discovery, "PublicMetadata", return_value=client):
            queue = discovery.discover(previous or {}, known or set())
        return queue, client, origins

    def test_busy_feed_cannot_starve_available_room_searches(self) -> None:
        groups = [[f"origin{i}{j:04d}" for j in range(12)] for i in range(5)]
        queue, client, origins = self.discover_groups(groups)
        rows = queue["candidates"]
        self.assertEqual(
            [row["youtube_id"] for row in rows],
            [group[0] for group in groups] + [groups[0][1]],
        )
        self.assertEqual(
            [row["discovery_origin"] for row in rows], [*origins, origins[0]]
        )
        self.assertEqual(client.requested[:5], origins)
        self.assertEqual(len(client.requested), 11)
        self.assertEqual(queue["last_run"]["indexed"], 60)
        self.assertEqual(queue["last_run"]["new_candidates"], 6)
        self.assertEqual(queue["last_run"]["metadata_retries"], 0)
        self.assertTrue(all(not row["selectable"] for row in rows))
        self.assertTrue(
            all(row["verification"]["status"] == "candidate" for row in rows)
        )

    def test_known_and_shared_ids_do_not_spend_other_origins_turns(self) -> None:
        known, old, shared = "catalog0001", "history0001", "shared00001"
        feed = [f"feednew{i:04d}" for i in range(8)]
        groups = [
            [known, old, shared, *feed],
            [shared, "second00001"],
            [old, known, "third000001"],
            [],
            [known, "fourth00001"],
        ]
        history = {"id": old, "notes": "Preserve the existing manual review"}
        queue, client, origins = self.discover_groups(
            groups, {"candidates": [history]}, {known}
        )
        self.assertEqual(queue["candidates"][0], history)
        self.assertEqual(
            [row["youtube_id"] for row in queue["candidates"][1:]],
            [shared, "second00001", "third000001", "fourth00001", *feed[:2]],
        )
        self.assertEqual(
            [row["discovery_origin"] for row in queue["candidates"][1:]],
            [origins[0], origins[1], origins[2], origins[4], origins[0], origins[0]],
        )
        watched = client.requested[5:]
        self.assertEqual(len(watched), len(set(watched)))
        self.assertEqual(len(watched), 6)
        self.assertNotIn("https://www.youtube.com/watch?v=" + old + "&hl=en", watched)
        self.assertNotIn("https://www.youtube.com/watch?v=" + known + "&hl=en", watched)


def workflow_python(step_name: str) -> str:
    """Execute the actual workflow boundary, without copying its implementation."""
    path = Path(__file__).parents[2] / ".github/workflows/discover-fireplace-media.yml"
    lines = path.read_text().splitlines()
    start = next(
        i for i, line in enumerate(lines) if line.strip() == "- name: " + step_name
    )
    block, collecting = [], False
    for line in lines[start + 1 :]:
        if line.strip() == "python3 - <<'PY'":
            collecting = True
        elif collecting and line.strip() == "PY":
            return "\n".join(block) + "\n"
        elif collecting:
            block.append(line[10:])
    message = "workflow Python block was not found"
    raise AssertionError(message)


class GitHubQueueFixture:
    """Model only documented metadata/blob reads and guarded queue writes."""

    repo = "alex-mextner/ha-configs-rs-bg-spomenik"
    head = "a" * 40
    blob = "e" * 40

    def __init__(self, previous: dict) -> None:
        self.raw = json.dumps(previous, ensure_ascii=False).encode()
        self.writes = []

    def output(self, argv: list, **kwargs: object) -> str:
        endpoint = argv[2].removeprefix("repos/" + self.repo + "/")
        if "--method" in argv:
            body = json.loads(kwargs["input"])
            self.writes.append((endpoint, body))
            return json.dumps(
                {
                    "sha": {"git/blobs": "b", "git/trees": "c", "git/commits": "d"}[
                        endpoint
                    ]
                    * 40
                }
            )
        if endpoint.startswith("git/matching-refs/"):
            return json.dumps(
                [
                    {
                        "ref": "refs/heads/automation/fireplace-candidates",
                        "object": {"sha": self.head},
                    }
                ]
            )
        if endpoint.startswith("contents/fireplace-candidates.json"):
            inline = len(self.raw) <= 1024**2
            return json.dumps(
                {
                    "sha": self.blob,
                    "size": len(self.raw),
                    "encoding": "base64" if inline else "none",
                    "content": base64.b64encode(self.raw).decode() if inline else "",
                }
            )
        if endpoint == "git/blobs/" + self.blob:
            return json.dumps(
                {
                    "sha": self.blob,
                    "size": len(self.raw),
                    "encoding": "base64",
                    "content": base64.b64encode(self.raw).decode(),
                }
            )
        if endpoint == "git/commits/" + self.head:
            return json.dumps({"tree": {"sha": "f" * 40}})
        raise AssertionError("Unexpected API request: " + endpoint)

    def run(self, argv: list, **kwargs: object) -> SimpleNamespace:
        self.writes.append((argv[2], json.loads(kwargs["input"])))
        return SimpleNamespace(returncode=0)


class ActualWorkflowQueueBoundary(unittest.TestCase):
    """Run the real publication/read scripts with an immutable GitHub preimage."""

    def fresh(self) -> dict:
        return discovery.candidate_from_metadata(
            "nHLrPFCkhN4",
            {"videoDetails": {"title": "Room", "lengthSeconds": "3154"}},
            complete_initial(),
            "operator",
        )

    def execute(self, name: str, fixture: GitHubQueueFixture, folder: Path) -> None:
        with (
            chdir(folder),
            patch("subprocess.check_output", side_effect=fixture.output),
            patch("subprocess.run", side_effect=fixture.run),
            patch.dict(
                os.environ,
                {
                    "GITHUB_REPOSITORY": fixture.repo,
                    "GITHUB_RUN_ID": "123",
                    "GITHUB_SHA": "9" * 40,
                    "RUNNER_TEMP": str(folder),
                },
            ),
        ):
            code = workflow_python(name)
            exec(compile(code, "actual-discovery-workflow", "exec"), {})  # noqa: S102

    def prepare(self, folder: Path, rows: list) -> None:
        queue = folder / "queue"
        queue.mkdir()
        (queue / "queue-base.json").write_text(
            json.dumps(
                {
                    "branch": "automation/fireplace-candidates",
                    "head": GitHubQueueFixture.head,
                }
            )
        )
        (queue / "fireplace-candidates.json").write_text(
            json.dumps(
                {
                    "version": 1,
                    "candidates": rows,
                    "last_run": {
                        "status": "completed",
                        "full_media_downloaded": False,
                        "source_sha": "9" * 40,
                        "run_id": "123",
                    },
                }
            )
        )

    def test_reviewed_and_id_only_history_can_be_published_unchanged(self) -> None:
        previous = [
            {"id": "historic-local", "notes": "operator notes"},
            {
                "youtube_id": "hxIOUY-lYls",
                "verification": {"status": "verified", "reviewed_at": "2026-11-28"},
                "notes": "kept",
            },
        ]
        fixture = GitHubQueueFixture({"candidates": previous})
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            self.prepare(folder, [*previous, self.fresh()])
            self.execute(
                "Append reviewed-history-preserving queue on its own branch",
                fixture,
                folder,
            )
        self.assertEqual(len(fixture.writes), 4)

    def test_changed_human_history_is_rejected_before_any_github_write(self) -> None:
        previous = {
            "youtube_id": "hxIOUY-lYls",
            "selectable": False,
            "verification": {"status": "rejected"},
            "notes": "Native repeat evidence",
        }
        changed = {**previous, "notes": "Evidence silently overwritten"}
        fixture = GitHubQueueFixture({"candidates": [previous]})
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            self.prepare(folder, [changed, self.fresh()])
            with self.assertRaises((AssertionError, ValueError)):
                self.execute(
                    "Append reviewed-history-preserving queue on its own branch",
                    fixture,
                    folder,
                )
        self.assertEqual(fixture.writes, [])

    def test_queue_above_inline_limit_reads_the_full_documented_blob(self) -> None:
        previous = {"candidates": [{"id": "historical", "notes": "x" * 1100000}]}
        fixture = GitHubQueueFixture(previous)
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            self.execute("Read the existing review queue", fixture, folder)
            self.assertEqual(
                (folder / "fireplace-discovery/previous.json").read_bytes(), fixture.raw
            )
        self.assertEqual(fixture.writes, [])

    def test_oversize_queue_is_rejected_instead_of_becoming_empty(self) -> None:
        fixture = GitHubQueueFixture(
            {"candidates": [{"id": "historical", "notes": "x" * (2 * 1024**2)}]}
        )
        with (
            TemporaryDirectory() as temp,
            self.assertRaises((AssertionError, ValueError)),
        ):
            self.execute("Read the existing review queue", fixture, Path(temp))
        self.assertEqual(fixture.writes, [])

    def test_real_metadata_retry_publishes_without_losing_human_annotations(
        self,
    ) -> None:
        item = discovery.candidate_from_metadata("nHLrPFCkhN4", {}, {}, "operator")
        item["reasons"].append("watch_metadata_unavailable")
        item["notes"] = "Keep my camera provenance question"
        item["first_seen_at"] = "2026-10-01T00:00:00+00:00"
        previous = {
            "candidates": [item],
            "operator_notes": "Do not discard this history",
        }
        index = "https://www.youtube.com/results?search_query=fireplace"
        panel = complete_initial()
        panel["engagementPanels"] = [
            {
                "howThisWasMadeSectionViewModel": {
                    "bodyHeader": {"content": "Made with AI"}
                }
            }
        ]
        client = FixtureMetadata(
            {
                index: search_page("nHLrPFCkhN4"),
                "https://www.youtube.com/watch?v=nHLrPFCkhN4&hl=en": watch_page(
                    "nHLrPFCkhN4", initial=panel
                ),
            }
        )
        with (
            patch.object(discovery, "PublicMetadata", return_value=client),
            patch.object(discovery, "index_sources", return_value=[index]),
            patch.dict(os.environ, {"GITHUB_SHA": "9" * 40, "GITHUB_RUN_ID": "123"}),
        ):
            result = discovery.discover(previous, set())
        self.assertEqual(result["candidates"][0]["verification"]["status"], "rejected")
        self.assertEqual(result["candidates"][0]["notes"], item["notes"])
        fixture = GitHubQueueFixture(previous)
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            self.prepare(folder, result["candidates"])
            (folder / "queue/fireplace-candidates.json").write_text(json.dumps(result))
            self.execute(
                "Append reviewed-history-preserving queue on its own branch",
                fixture,
                folder,
            )
        self.assertEqual(len(fixture.writes), 4)
        published = json.loads(fixture.writes[0][1]["content"])
        self.assertEqual(published["operator_notes"], previous["operator_notes"])
        self.assertEqual(
            published["candidates"][0]["first_seen_at"], item["first_seen_at"]
        )

    def discover_with_history(self, previous: dict, retry_response: object) -> tuple:
        """Discover a new row while an existing incomplete row may be retried."""
        index = "https://www.youtube.com/results?search_query=fireplace"
        client = FixtureMetadata(
            {
                index: search_page("fresh000001"),
                "https://www.youtube.com/watch?v=fresh000001&hl=en": watch_page(
                    "fresh000001", initial=complete_initial()
                ),
                "https://www.youtube.com/watch?v=nHLrPFCkhN4&hl=en": retry_response,
            }
        )
        with (
            patch.object(discovery, "PublicMetadata", return_value=client),
            patch.object(discovery, "index_sources", return_value=[index]),
            patch.dict(os.environ, {"GITHUB_SHA": "9" * 40, "GITHUB_RUN_ID": "123"}),
        ):
            result = discovery.discover(previous, set())
        return result, client

    def publish_result(self, previous: dict, result: dict) -> dict:
        """Pass actual discovery output through the independent write boundary."""
        fixture = GitHubQueueFixture(previous)
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            self.prepare(folder, result["candidates"])
            (folder / "queue/fireplace-candidates.json").write_text(json.dumps(result))
            self.execute(
                "Append reviewed-history-preserving queue on its own branch",
                fixture,
                folder,
            )
        self.assertEqual(len(fixture.writes), 4)
        return json.loads(fixture.writes[0][1]["content"])

    def test_failed_retry_retains_last_metadata_and_still_publishes(self) -> None:
        player = {
            "videoDetails": {
                "title": "Recorded fireplace room",
                "lengthSeconds": "3154",
                "author": "Original camera operator",
                "channelId": "UCoperator",
                "shortDescription": "Original location and camera information",
            },
            "microformat": {"playerMicroformatRenderer": {"publishDate": "2015-12-01"}},
        }
        item = discovery.candidate_from_metadata("nHLrPFCkhN4", player, {}, "operator")
        item["metadata_checked_at"] = "2026-10-01T00:00:00+00:00"
        item["notes"] = "Preserve the camera provenance question"
        previous = {"candidates": [item]}
        original = copy.deepcopy(previous)
        failures = (
            OSError("ordinary public failure"),
            "Public page without videoDetails",
        )
        for failure in failures:
            with self.subTest(failure=type(failure).__name__):
                result, client = self.discover_with_history(previous, failure)
                updated = result["candidates"][0]
                for field in (
                    "title",
                    "uploader",
                    "channel_id",
                    "duration_seconds",
                    "published_at",
                    "source_description_sha256",
                    "first_seen_at",
                    "notes",
                ):
                    self.assertEqual(updated[field], item[field], field)
                self.assertGreater(
                    updated["metadata_checked_at"], item["metadata_checked_at"]
                )
                self.assertIn("watch_metadata_unavailable", updated["reasons"])
                self.assertEqual(updated["verification"], item["verification"])
                self.assertIn(
                    "https://www.youtube.com/watch?v=nHLrPFCkhN4&hl=en",
                    client.requested,
                )
                published = self.publish_result(previous, result)
                self.assertEqual(published["candidates"], result["candidates"])
                self.assertEqual(len(published["candidates"]), 2)
                self.assertEqual(previous, original)

    def test_incomplete_manual_rows_are_kept_without_retry_or_publish_stall(
        self,
    ) -> None:
        base = self.fresh()
        base["reasons"].append("ai_disclosure_unchecked")
        base["metadata_checked_at"] = "2026-10-01T00:00:00+00:00"
        base["notes"] = "Manual history must survive unchanged"
        cases = []
        for field in (
            "title",
            "uploader",
            "channel_id",
            "duration_seconds",
            "published_at",
            "source_description_sha256",
            "discovery_origin",
        ):
            item = copy.deepcopy(base)
            del item[field]
            cases.append(("missing_" + field, item))
        for label, field, value in (
            ("duration_string", "duration_seconds", "52:34"),
            ("duration_float", "duration_seconds", 3154.2),
            ("duration_boolean", "duration_seconds", True),
            ("reasons_null", "reasons", None),
            ("reasons_object", "reasons", [{"note": "manual"}]),
            ("reasons_mixed", "reasons", ["ai_disclosure_unchecked", None]),
            (
                "inconsistent_ai",
                "reasons",
                ["ai_disclosure_unchecked", "creator_ai_disclosure"],
            ),
            ("description_hash_missing", "source_description_sha256", None),
            ("description_hash_invalid", "source_description_sha256", "not-a-hash"),
        ):
            item = copy.deepcopy(base)
            item[field] = value
            cases.append((label, item))
        for label, item in cases:
            with self.subTest(case=label):
                previous = {"candidates": [item]}
                original = copy.deepcopy(previous)
                result, client = self.discover_with_history(
                    previous, watch_page("nHLrPFCkhN4", initial=complete_initial())
                )
                self.assertEqual(result["candidates"][0], item)
                self.assertNotIn(
                    "https://www.youtube.com/watch?v=nHLrPFCkhN4&hl=en",
                    client.requested,
                )
                self.assertEqual(result["last_run"]["metadata_retries"], 0)
                published = self.publish_result(previous, result)
                self.assertEqual(
                    published["candidates"], [item, result["candidates"][1]]
                )
                self.assertEqual(previous, original)

    def test_discovery_cannot_publish_new_claimed_verification(self) -> None:
        item = self.fresh()
        item["verification"]["real_recording"] = True
        fixture = GitHubQueueFixture({"candidates": []})
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            self.prepare(folder, [item])
            with self.assertRaises((AssertionError, ValueError)):
                self.execute(
                    "Append reviewed-history-preserving queue on its own branch",
                    fixture,
                    folder,
                )
        self.assertEqual(fixture.writes, [])


if __name__ == "__main__":
    unittest.main()
