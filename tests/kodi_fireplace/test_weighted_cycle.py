# Copyright (c) 2026 alex-mextner
"""Reuse the actual guinea-pig ordering without losing native media ownership."""

from __future__ import annotations

import json
import time
from typing import Any
from unittest.mock import patch
from uuid import uuid4

import test_natural_advance as native
import test_rotation as fixtures
from test_source_admission import approved_source
from test_user_selected_catalog import owner_selected

rotation = fixtures.fireplace._rotation


class WeightedCycleTests(fixtures.FixtureBase):
    """Exercise durable queue and confirmed counts through real controller paths."""

    event = native.NativeAdvanceTests.event
    deliver = native.NativeAdvanceTests.deliver
    arm = native.NativeAdvanceTests.arm

    def make(self, names=("a", "b", "c"), *, sources=None, **options: Any) -> Any:
        controller = fixtures.fireplace.FireplaceController(
            self.kodi.rpc,
            self.root / "owner.json",
            sources=sources or [approved_source(self.root, name) for name in names],
            auto_monitor=False,
            operation_timeout=1,
            poll_interval=0.001,
            progress_interval=0.002,
            chooser=lambda _items: None,
            **options,
        )
        self.controllers.append(controller)
        return controller

    def test_native_start_counts_once_and_next_consumes_persisted_permutation(
        self,
    ) -> None:
        controller = self.make()
        first = controller.start("first")
        self.assertEqual(first["source_id"], "a")
        self.assertEqual(controller._policy.shows, {})
        self.arm(controller)
        self.arm(controller)  # A different event ID must not double-count AVStart.
        self.assertEqual(controller._policy.shows, {"a": 1})
        cycle = list(controller._policy.cycle)
        self.assertEqual(cycle, ["b", "c"])
        controller.close()
        restarted = self.make()
        self.assertEqual(restarted._policy.cycle, cycle)
        self.assertEqual(restarted.next("after-restart")["source_id"], "b")
        self.arm(restarted)
        self.assertEqual(restarted.next("last")["source_id"], "c")
        self.assertEqual(restarted._policy.cycle, [])
        self.assertEqual(restarted._policy.shows, {"a": 1, "b": 1})
        self.assertEqual(self.kodi.repeat, "off")

    def test_eof_uses_the_existing_cycle_without_a_new_random_draw(self) -> None:
        controller = self.make()
        controller.start("first")
        self.arm(controller)
        ended = self.event(controller, "ended")
        self.kodi.file, self.kodi.speed = None, 0
        with patch.object(
            rotation._ambient,
            "weighted_order",
            side_effect=AssertionError("EOF redrew order"),
        ):
            self.deliver(controller, ended)
        self.assertEqual(controller.status()["source_id"], "b")
        self.assertEqual(controller._policy.cycle, ["c"])
        self.assertEqual(controller._policy.shows, {"a": 1})

    def test_explicit_start_draws_again_but_preflight_does_not_write_or_draw(
        self,
    ) -> None:
        controller = self.make()
        controller.start("first")
        before = controller._policy.path.read_bytes()
        order = rotation._ambient.weighted_order
        with patch.object(rotation._ambient, "weighted_order", wraps=order) as weighted:
            self.assertTrue(controller.preflight("read-only")["available"])
            self.assertEqual(controller._policy.path.read_bytes(), before)
            weighted.assert_not_called()
            controller.start("new-cycle")
            self.assertEqual(weighted.call_count, 1)

    def test_shared_es_counts_and_favorite_are_weights_without_post_sort(self) -> None:
        # The rare recording wins the exact ES comparison even though its last
        # playback timestamp is newer. A timestamp sort would reverse this.
        controller = self.make(("rare", "frequent"))
        controller._policy.shows = {"rare": 0, "frequent": 10}
        controller._policy.history = {"rare": 200.0, "frequent": 100.0}
        controller.preference("frequent", "favorite")
        controller._draw = lambda: 0.5
        self.assertEqual(controller.start("weighted")["source_id"], "rare")

    def test_local_alias_stays_first_inside_one_content_position(self) -> None:
        local = approved_source(self.root, "local", content_id="shared")
        online = owner_selected(
            {**local, "id": "online", "kind": "youtube", "youtube_id": "abcdefghij0"}
        )
        other = approved_source(self.root, "other")
        resolved = []

        def resolve(source, _deadline) -> dict[str, Any]:
            resolved.append(source["id"])
            return {"file": source["path"], "title": source["title"]}

        controller = self.make(sources=[online, other, local], resolver=resolve)
        self.assertEqual(controller.start("local-first")["source_id"], "local")
        self.arm(controller)
        self.assertEqual(controller._policy.shows, {"shared": 1})
        self.assertEqual(controller._policy.cycle, ["other"])
        self.assertEqual(resolved, ["local"])

    def test_failed_preparation_does_not_count_and_does_not_recur_in_cycle(
        self,
    ) -> None:
        controller = self.make()

        def resolve(source, _deadline) -> dict[str, Any]:
            if source["id"] == "a":
                message = "offline"
                raise rotation.SourceUnavailable(message)
            return {"file": source["path"], "title": source["title"]}

        controller._resolver = resolve
        self.assertEqual(controller.start("fallback")["source_id"], "b")
        self.assertEqual(controller._policy.shows, {})
        self.assertEqual(controller._policy.cycle, ["c"])
        self.arm(controller)
        self.assertEqual(controller.next("next")["source_id"], "c")
        self.assertEqual(controller._policy.shows, {"b": 1})

    def test_rejected_open_restores_cycle_and_does_not_count(self) -> None:
        controller = self.make()
        controller.start("first")
        before = list(controller._policy.cycle)
        original = controller._rpc

        def reject(method, params, deadline) -> Any:
            if method == "Player.Open":
                message = "revoked"
                raise fixtures.fireplace.RpcNotDispatchedError(message)
            return original(method, params, deadline)

        controller._rpc = reject
        with self.assertRaises(fixtures.fireplace.FireplaceError):
            controller.next("rejected")
        self.assertEqual(controller._policy.cycle, before)
        self.assertEqual(controller._policy.shows, {})

    def test_excluded_and_cooling_recordings_cannot_enter_automatic_cycle(self) -> None:
        now = [1000.0]
        controller = self.make(wall_clock=lambda: now[0])
        controller.start("first")
        self.arm(controller)
        controller.preference("b", "exclude")
        controller._policy.remember("c")
        ended = self.event(controller, "ended")
        self.kodi.file, self.kodi.speed = None, 0
        self.deliver(controller, ended)
        self.assertEqual(controller.status()["state"], "idle")
        self.assertEqual(sum(call[0] == "Player.Open" for call in self.kodi.calls), 1)

    def test_policy_migration_keeps_history_and_atomic_native_deduplication(
        self,
    ) -> None:
        path = self.root / "fireplace-policy.json"
        path.write_text(
            json.dumps(
                {"version": 1, "history": {"a": 100.0}, "preferences": {"b": "exclude"}}
            )
        )
        controller = self.make()
        self.assertEqual(controller._policy.history, {"a": 100.0})
        self.assertEqual(controller._policy.preferences, {"b": "exclude"})
        attempt = str(uuid4())
        self.assertTrue(controller._policy.record_started("a", attempt))
        reloaded = rotation._policy.SourcePolicy(
            path, controller._write_state, time.time
        )
        self.assertFalse(reloaded.record_started("a", attempt))
        self.assertEqual(reloaded.shows, {"a": 1})
        original = reloaded.writer
        reloaded.writer = lambda _path, _value: (_ for _ in ()).throw(
            OSError("disk full")
        )
        with self.assertRaises(OSError):
            reloaded.record_started("a", str(uuid4()))
        self.assertEqual(reloaded.shows, {"a": 1})
        reloaded.writer = original
        self.assertEqual(json.loads(path.read_text())["shows"], {"a": 1})

    def test_eof_refills_an_exhausted_unavailable_remainder_within_the_same_request(
        self,
    ) -> None:
        now = [1000.0]
        controller = self.make(wall_clock=lambda: now[0])
        controller.start("first")
        self.arm(controller)
        now[0] += 1
        controller.next("second")
        self.arm(controller)
        self.assertEqual(controller._policy.cycle, ["c"])
        (self.root / "c.webm").unlink()
        now[0] += 3601
        ended = self.event(controller, "ended")
        self.kodi.file, self.kodi.speed = None, 0
        started = time.monotonic()
        self.deliver(controller, ended)
        self.assertLess(time.monotonic() - started, 1.3)
        self.assertEqual(controller.status()["state"], "playing")
        self.assertEqual(controller.status()["source_id"], "a")
        self.assertEqual(sum(call[0] == "Player.Open" for call in self.kodi.calls), 3)
        self.assertNotIn("c", controller._policy.shows)

    def test_native_pause_during_actual_hashing_preserves_the_next_position(
        self,
    ) -> None:
        controller = self.make()
        controller.start("first")
        self.arm(controller)
        original_file = self.kodi.file
        digest = rotation._local_digest
        interrupted = []

        def pause_hash(stream, deadline, cancelled) -> str:
            interrupted.append(controller._pending["source_id"])
            self.kodi.speed = 0
            controller.native_event(self.event(controller, "paused"))
            return digest(stream, deadline, cancelled)

        with patch.object(rotation, "_local_digest", side_effect=pause_hash):
            self.deliver(controller, self.event(controller, "failed"))
        self.assertEqual(interrupted, ["b"])
        self.assertEqual(self.kodi.file, original_file)
        self.assertEqual(self.kodi.speed, 0)
        self.assertEqual(controller._policy.cycle, ["b", "c"])
        self.assertEqual(
            json.loads(controller._policy.path.read_text())["cycle"], ["b", "c"]
        )
        self.assertEqual(sum(call[0] == "Player.Open" for call in self.kodi.calls), 1)
        self.kodi.speed = 1
        self.deliver(controller, self.event(controller, "resumed"))
        ended = self.event(controller, "ended")
        self.kodi.file, self.kodi.speed = None, 0
        self.deliver(controller, ended)
        self.assertEqual(controller.status()["source_id"], "b")
        self.assertEqual(controller._policy.shows, {"a": 1})
