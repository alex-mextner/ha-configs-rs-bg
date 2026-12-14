# Copyright (c) 2026 alex-mextner
"""Explicit owner choices coexist with truthful, independent media assessments."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import test_rotation as fixtures
from test_source_admission import approved_source

rotation = fixtures.fireplace._rotation
policy = rotation._policy
ROOT = Path(__file__).resolve().parents[2]
REFERENCES = {"WEwmnDa2s9k", "q87NJ-696WM", "nHLrPFCkhN4"}


def owner_selected(source: dict[str, Any]) -> dict[str, Any]:
    """Model a catalog choice, not a claim that footage passed media analysis."""
    value = copy.deepcopy(source)
    value["verification"].update(
        status="candidate",
        real_recording=None,
        video_loop_seconds=None,
        audio_loop_seconds=None,
    )
    value["selection"] = {
        "basis": "user_selected",
        "requested_on": "2026-12-06",
        "evidence": ["Owner explicitly requested this recording for the home playlist"],
    }
    return value


class UserSelectedCatalogTests(fixtures.FixtureBase):
    """Exercise the real controller without granting discovery playback approval."""

    def make(self, sources, **options: Any) -> Any:
        controller = fixtures.fireplace.FireplaceController(
            self.kodi.rpc,
            self.root / "owner.json",
            sources=sources,
            auto_monitor=False,
            operation_timeout=1,
            poll_interval=0.001,
            progress_interval=0.002,
            chooser=lambda _items: None,
            **options,
        )
        self.controllers.append(controller)
        return controller

    def test_owner_choice_does_not_rewrite_quality_assessment(self) -> None:
        source = owner_selected(approved_source(self.root))
        source["verification"].update(status="rejected", video_loop_seconds=82.15)
        original = copy.deepcopy(source["verification"])
        controller = self.make([source])
        self.assertTrue(controller.preflight("explicit-choice")["available"])
        proof = controller.start("explicit-choice")
        self.assertEqual(proof["state"], "playing")
        self.assertEqual(proof["selection_basis"], "user_selected")
        self.assertEqual(proof["verification_status"], "rejected")
        self.assertEqual(source["verification"], original)
        self.assertEqual(controller._active["selection_basis"], "user_selected")
        self.assertEqual(self.kodi.repeat, "off")

    def test_unknown_discovery_candidate_is_still_not_selectable(self) -> None:
        source = owner_selected(approved_source(self.root))
        source.pop("selection")
        self.assertFalse(policy.admitted(source))
        self.assertFalse(self.make([source]).preflight("unknown")["available"])
        self.assertEqual(self.kodi.calls, [])

    def test_malformed_or_disabled_owner_choice_does_not_grant_admission(self) -> None:
        for field, value in (
            ("basis", "candidate"),
            ("requested_on", "unknown"),
            ("evidence", []),
            ("evidence", [""]),
        ):
            with self.subTest(field=field):
                source = owner_selected(approved_source(self.root, field))
                source["selection"][field] = value
                self.assertFalse(policy.admitted(source))
        source = owner_selected(approved_source(self.root, "disabled"))
        source["selectable"] = False
        self.assertFalse(policy.admitted(source))

    def test_reference_boost_keeps_one_cycle_without_starving_unseen_recordings(
        self,
    ) -> None:
        sources = [approved_source(self.root, "verified-a")]
        sources.extend(
            owner_selected(approved_source(self.root, f"reference-{index}"))
            for index in range(3)
        )
        sources.append(approved_source(self.root, "verified-b"))
        controller = self.make(sources)
        chosen = [controller.start("turn-0")["source_id"]]
        chosen.extend(
            controller.next(f"turn-{index}")["source_id"] for index in range(1, 5)
        )
        self.assertEqual(set(chosen[:3]), {f"reference-{index}" for index in range(3)})
        self.assertEqual(set(chosen), {source["id"] for source in sources})
        self.assertEqual(len(chosen), len(set(chosen)))

    def test_owner_choice_prefers_verified_local_alias_without_online_resolution(
        self,
    ) -> None:
        local = approved_source(self.root, "cached-choice", content_id="same-footage")
        online = owner_selected(
            approved_source(self.root, "online-choice", content_id="same-footage")
        )
        online.update(kind="youtube", youtube_id="abcdefghij0")
        resolved = []

        def resolve(source, _deadline) -> dict[str, Any]:
            resolved.append(source["kind"])
            self.assertEqual(
                source["kind"],
                "local",
                "available local cache must precede its online alias",
            )
            return {"file": source["path"], "title": source["title"]}

        controller = self.make([online, local], resolver=resolve)
        proof = controller.start("cached-explicit-choice")
        self.assertEqual(proof["source_id"], "cached-choice")
        self.assertEqual(resolved, ["local"])
        self.assertEqual(
            sum(method == "Player.Open" for method, _ in self.kodi.calls), 1
        )

    def test_user_selected_exclusion_and_cooldown_survive_restart(self) -> None:
        now = [1000.0]
        sources = [
            owner_selected(approved_source(self.root, name)) for name in ("a", "b")
        ]
        controller = self.make(sources, wall_clock=lambda: now[0])
        controller.preference("b", "exclude")
        self.assertEqual(controller.start("a")["source_id"], "a")
        controller.stop()
        controller.close()
        restarted = self.make(sources, wall_clock=lambda: now[0])
        self.assertFalse(restarted.preflight("same-recording")["available"])
        self.assertEqual(restarted._candidates(automatic=True), [])
        now[0] += 3600
        self.assertEqual(restarted.start("after-hour")["source_id"], "a")

    def test_complete_production_catalog_preflight_and_start_ignore_legacy_rows(
        self,
    ) -> None:
        sources = rotation.catalog(None, None)
        self.assertTrue(any("content_id" not in source for source in sources))
        controller = self.make(
            sources, resolver=lambda _source, _deadline: {"file": str(self.media)}
        )
        preflight = controller.preflight("production-catalog")
        self.assertTrue(preflight["available"])
        self.assertEqual(
            preflight["eligible_count"],
            sum(policy.admitted(source) for source in sources),
        )
        self.assertEqual(self.kodi.calls, [])
        self.assertEqual(controller.start("production-catalog")["state"], "playing")

    def test_all_three_lena_references_are_real_selectable_catalog_entries(
        self,
    ) -> None:
        sources = rotation.catalog(None, None)
        references = {source.get("youtube_id"): source for source in sources}
        for video_id in REFERENCES:
            with self.subTest(video_id=video_id):
                self.assertIn(video_id, references)
                source = references[video_id]
                self.assertTrue(policy.admitted(source))
                self.assertEqual(source["selection"]["basis"], "user_selected")
                self.assertNotEqual(source["verification"]["status"], "approved")
                self.assertEqual(
                    source["source"], f"https://www.youtube.com/watch?v={video_id}"
                )
        self.assertEqual(
            references["WEwmnDa2s9k"]["verification"]["video_loop_seconds"], 82.15
        )
        self.assertIsNone(references["nHLrPFCkhN4"]["verification"]["real_recording"])
        self.assertEqual(
            references["q87NJ-696WM"]["verification"]["disclosure"],
            "altered_or_generated_sound_or_visuals",
        )
        # Historical rejection evidence remains immutable and separate from choice.
        dispositions = json.loads(
            (
                ROOT / "docs/fireplace-media/2026-11-29/reference-dispositions.json"
            ).read_text()
        )
        self.assertTrue(
            all(row["approved_for_catalog"] is False for row in dispositions["records"])
        )
