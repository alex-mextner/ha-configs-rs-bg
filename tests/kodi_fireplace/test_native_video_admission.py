# Copyright (C) 2026 alex-mextner
"""Exercise legacy producers against the shared gallery admission boundary."""

from __future__ import annotations

import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest import mock
from uuid import uuid4

import test_gallery_video_handoff as gallery_fixture
from ha_host_native_video import NativeVideoEndpoints
from test_phone_coordinator import backend, cast, intent


class NativeVideoKodi(gallery_fixture.PictureNative):
    """Retain exact original media identity despite resolved plugin streams."""

    def __init__(self) -> None:
        super().__init__()
        self.playlist = []
        self.mediapath = None
        self.episode_id = None
        self.before_add = None
        self.ack_only = False
        self.skip_first = False
        self.stop_ack_only = False

    def rpc(self, method, params, deadline) -> Any:
        if method in {"Playlist.Clear", "Playlist.Add", "Playlist.GetItems"}:
            return self._playlist_rpc(method, params)
        if method == "VideoLibrary.GetEpisodeDetails":
            return {
                "episodedetails": {
                    "file": f"/library/episode-{params['episodeid']}.mkv"
                }
            }
        if method == "Player.GetItem" and params["playerid"] == 1:
            self.calls.append((method, params))
            return {
                "item": {
                    "file": self.file,
                    "mediapath": self.mediapath or self.file,
                    "type": "episode" if self.episode_id else "unknown",
                    "id": self.episode_id,
                }
            }
        if method == "Player.GetProperties":
            result = super().rpc(method, params, deadline)
            if self.playlist:
                result.update(repeat="all", shuffled=False, playlistid=1)
            return result
        if method in {"Player.Open", "Player.Stop"}:
            return self._player_actor(method, params, deadline)
        return super().rpc(method, params, deadline)

    def actors(self) -> list[tuple[str, dict[str, Any]]]:
        return [row for row in super().actors() if row[0] != "Playlist.GetItems"]

    def _player_actor(self, method, params, deadline) -> Any:
        if method == "Player.Open":
            return self._open(params, deadline)
        if params["playerid"] == 1 and self.stop_ack_only:
            self.calls.append((method, params))
            return "OK"
        return super().rpc(method, params, deadline)

    def _playlist_rpc(self, method, params) -> Any:
        self.calls.append((method, params))
        if method == "Playlist.Clear":
            self.playlist = []
            return "OK"
        if method == "Playlist.Add":
            if self.before_add:
                self.before_add()
            self.playlist.extend(params["item"])
            return "OK"
        return {"items": [{"mediapath": item["file"]} for item in self.playlist]}

    def _open(self, params, deadline) -> Any:
        method = "Player.Open"
        if self.ack_only:
            self.calls.append((method, params))
            return "OK"
        if "playlistid" in params["item"]:
            self.calls.append((method, params))
            self.picture = None
            self.episode_id = None
            position = 1 if self.skip_first else params["item"]["position"]
            self.mediapath = self.playlist[position]["file"]
            self.file = "https://synthetic.invalid/resolved-stream"
            return "OK"
        if "episodeid" in params["item"]:
            self.calls.append((method, params))
            self.picture = None
            self.episode_id = params["item"]["episodeid"]
            self.file = f"/library/episode-{self.episode_id}.mkv"
            self.mediapath = self.file
            return "OK"
        result = super().rpc(method, params, deadline)
        if method == "Player.Open":
            self.mediapath = self.file
        return result


class NativeVideoAdmissionTests(unittest.TestCase):
    """Fence HA waiting and host preparation without accessing real devices."""

    def setUp(self) -> None:
        self.fixture = gallery_fixture.GalleryVideoHandoffTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.native = NativeVideoKodi()
        self.native.picture = "/verified/one/one.jpg"
        self.fixture.native = self.native
        self.media = self.fixture.coordinator
        self.media.raw_rpc = self.native.rpc
        self.files = [
            {"file": "plugin://plugin.video.youtube/play/?video_id=L_LUpnjgPso"},
            {"file": "plugin://plugin.video.youtube/play/?video_id=q87NJ-696WM"},
        ]
        self.video = Path(self.fixture.temporary.name) / "episode.mkv"
        self.video.write_bytes(b"synthetic completed local media")
        self.host = {
            "completed_video_files_for_payload": lambda _payload, _root: (
                [self.video],
                None,
                None,
            ),
            "video_candidates": lambda _root: [self.video],
            "detect_media_type": lambda *_args: "series",
            "choose_video_file_from_candidates": lambda *_args: self.video,
            "sync_completed_files_to_kodi": lambda _payload: {
                "linked_count": 1,
                "known_count": 1,
            },
        }
        self.api = NativeVideoEndpoints(self.host, lambda: self.media)
        self.deadline = time.monotonic() + 10

    def begin(self, kind: str) -> str:
        return self.api.command({"action": "begin", "kind": kind})["lease"]

    def show_new_gallery(self) -> None:
        self.fixture.begin_gallery()
        self.fixture.gallery_open(self.fixture.epoch)

    def test_begin_fences_prepared_gallery_without_native_or_power_io(self) -> None:
        epoch = self.fixture.epoch
        self.begin("guinea")
        self.assertEqual(self.native.calls, [])
        self.assertEqual(self.fixture.power.calls, [])
        with self.assertRaisesRegex(cast.CastRejected, "gallery_superseded"):
            self.fixture.gallery_open(epoch)
        self.assertEqual(self.native.actors(), [])

    def test_new_gallery_rejects_all_three_old_receipts_before_mutation(self) -> None:
        for kind in ["guinea", "local", "episode"]:
            with self.subTest(kind=kind):
                lease = self.begin(kind)
                self.show_new_gallery()
                actors = list(self.native.actors())
                with self.assertRaisesRegex(cast.CastRejected, "media_intent_changed"):
                    if kind == "local":
                        self.api.play_path({"path": str(self.video), "lease": lease})
                    elif kind == "episode":
                        self.api.command(
                            {"action": "episode", "lease": lease, "episodeid": 14}
                        )
                    else:
                        self.api.command(
                            {"action": "guinea", "lease": lease, "files": self.files}
                        )
                self.assertEqual(self.native.actors(), actors)

    def test_local_selection_cannot_re_admit_after_new_gallery(self) -> None:
        lease = self.begin("local")

        def selected(*_args: Any) -> Path:
            self.show_new_gallery()
            return self.video

        self.host["choose_video_file_from_candidates"] = selected
        with self.assertRaisesRegex(cast.CastRejected, "media_intent_changed"):
            self.api.play_path({"path": str(self.video), "lease": lease})
        self.assertEqual(
            [method for method, _ in self.native.actors()], ["Player.Open"]
        )

    def test_guinea_keeps_weighted_order_repeat_and_original_plugin_identity(
        self,
    ) -> None:
        lease = self.begin("guinea")
        result = self.api.command(
            {"action": "guinea", "lease": lease, "files": self.files}
        )
        self.assertEqual(result["phase"], "opening")
        self.assertEqual(self.native.playlist, self.files)
        self.assertEqual(
            [method for method, _ in self.native.actors()],
            ["Playlist.Clear", "Playlist.Add", "Player.Stop", "Player.Open"],
        )
        self.assertEqual(
            self.native.actors()[-1][1],
            {
                "item": {"playlistid": 1, "position": 0},
                "options": {"shuffled": False, "repeat": "all"},
            },
        )
        self.assertNotEqual(self.native.file, self.native.mediapath)
        self.show_new_gallery()
        self.assertEqual(self.native.picture, "/verified/two/one.jpg")
        with self.assertRaises(cast.CastRejected):
            self.api.command({"action": "guinea", "lease": lease, "files": self.files})

    def test_natural_end_before_next_action_does_not_block_gallery(self) -> None:
        for kind in ["local", "episode"]:
            with self.subTest(kind=kind):
                lease = self.begin(kind)
                if kind == "local":
                    self.api.play_path({"path": str(self.video), "lease": lease})
                else:
                    self.api.command(
                        {"action": "episode", "lease": lease, "episodeid": 14}
                    )
                self.assertTrue(
                    backend.private_json(self.media.path)["deliveries"][-1]["matched"]
                )
                # The video was visible, then ended without another media action.
                self.native.file = self.native.mediapath = None
                self.native.episode_id = None
                self.show_new_gallery()
                self.assertEqual(self.native.picture, "/verified/two/one.jpg")

    def test_guinea_advance_before_next_action_does_not_block_gallery(self) -> None:
        self.api.command(
            {"action": "guinea", "lease": self.begin("guinea"), "files": self.files}
        )
        self.native.mediapath = self.files[1]["file"]
        self.native.file = "https://synthetic.invalid/resolved-second"
        self.show_new_gallery()
        self.assertEqual(self.native.picture, "/verified/two/one.jpg")

    def test_delayed_ack_is_witnessed_before_public_endpoint_returns(self) -> None:
        original_rpc = self.native.rpc
        submitted = False
        polls = 0
        self.native.ack_only = True

        def delayed_rpc(method, params, deadline) -> Any:
            nonlocal submitted, polls
            if method == "Player.GetActivePlayers" and submitted:
                polls += 1
                if polls == 2:
                    self.native.file = self.native.mediapath = str(self.video)
            result = original_rpc(method, params, deadline)
            if method == "Player.Open":
                submitted = True
            return result

        self.media.raw_rpc = delayed_rpc
        with ThreadPoolExecutor(max_workers=1) as executor:

            def observe_unlocked_wait(_delay: float) -> None:
                # A concurrent read must acquire the actor lock between probes.
                status = executor.submit(self.media.delivery_status).result(timeout=1)
                self.assertEqual(status["pending"], 1)

            with mock.patch(
                "ha_host_native_video.time.sleep", side_effect=observe_unlocked_wait
            ):
                self.api.play_path(
                    {"path": str(self.video), "lease": self.begin("local")}
                )
        self.assertEqual(polls, 2)
        self.assertTrue(self.media.record["deliveries"][-1]["matched"])
        self.native.file = self.native.mediapath = None
        self.native.ack_only = False
        self.show_new_gallery()
        self.assertEqual(self.native.picture, "/verified/two/one.jpg")

    def test_playlist_failure_preserves_the_current_picture(self) -> None:
        lease = self.begin("guinea")

        def unavailable() -> None:
            message = "synthetic playlist failure"
            raise OSError(message)

        self.native.before_add = unavailable
        with self.assertRaises(OSError):
            self.api.command({"action": "guinea", "lease": lease, "files": self.files})
        self.assertEqual(self.native.picture, "/verified/one/one.jpg")
        self.assertFalse(
            any(
                method in {"Player.Stop", "Player.Open"}
                for method, _ in self.native.actors()
            )
        )

    def test_episode_is_strict_and_foreign_picture_never_replaced(self) -> None:
        lease = self.begin("episode")
        for bad in [True, 0, -1, "14", {"file": "untrusted"}]:
            with (
                self.subTest(value=bad),
                self.assertRaisesRegex(
                    cast.CastRejected, "native_video_episode_invalid"
                ),
            ):
                self.api.command(
                    {"action": "episode", "lease": lease, "episodeid": bad}
                )
        self.native.picture = "/unrelated/picture.jpg"
        with self.assertRaisesRegex(cast.CastRejected, "native_owner_changed"):
            self.api.command({"action": "episode", "lease": lease, "episodeid": 14})
        self.assertEqual(self.native.actors(), [])

    def test_local_and_episode_open_the_admitted_item(self) -> None:
        lease = self.begin("local")
        result = self.api.play_path({"path": str(self.video), "lease": lease})
        self.assertEqual(result["kodi"], "opening")
        self.assertEqual(self.native.file, str(self.video))
        self.show_new_gallery()
        lease = self.begin("episode")
        result = self.api.command(
            {"action": "episode", "lease": lease, "episodeid": 14}
        )
        self.assertEqual(result["phase"], "opening")
        self.assertEqual(self.native.file, "/library/episode-14.mkv")

    def test_native_ack_does_not_let_gallery_or_other_video_pass_empty_player(
        self,
    ) -> None:
        lease = self.begin("local")
        self.native.ack_only = True
        with mock.patch("ha_host_native_video.ACTION_TIMEOUT", 0.1):
            self.api.play_path({"path": str(self.video), "lease": lease})
        receipt = self.media.record["deliveries"][-1]
        self.assertFalse(receipt["matched"])
        self.assertEqual(receipt["phase"], "opening")
        self.assertFalse(
            backend.private_json(self.media.path)["deliveries"][-1]["matched"]
        )
        actors = list(self.native.actors())
        with self.assertRaisesRegex(cast.CastRejected, "video_open_pending"):
            self.show_new_gallery()
        next_lease = self.begin("episode")
        with self.assertRaisesRegex(cast.CastRejected, "video_open_pending"):
            self.api.command(
                {"action": "episode", "lease": next_lease, "episodeid": 14}
            )
        self.assertEqual(self.native.actors(), actors)
        self.native.ack_only = False
        self.native.file = self.native.mediapath = str(self.video)
        self.show_new_gallery()
        self.assertEqual(self.native.picture, "/verified/two/one.jpg")

    def test_cast_ack_uses_the_same_gallery_settlement_guard(self) -> None:
        request = self.fixture.request
        lease = self.media.claim(request, self.deadline)
        self.native.ack_only = True
        self.fixture.cast_open(lease)
        actors = list(self.native.actors())
        with self.assertRaisesRegex(cast.CastRejected, "video_open_pending"):
            self.show_new_gallery()
        self.assertEqual(self.native.actors(), actors)
        self.native.ack_only = False
        self.native.file = backend.adapter_url(request.request_id)
        self.show_new_gallery()
        self.assertEqual(self.native.picture, "/verified/two/one.jpg")

    def test_duplicate_current_native_modes_do_not_open_again_or_block_gallery(
        self,
    ) -> None:
        for kind in ["local", "episode", "guinea"]:
            with self.subTest(kind=kind):

                def play(lease: str, kind: str = kind) -> dict[str, Any]:
                    if kind == "local":
                        return self.api.play_path(
                            {"path": str(self.video), "lease": lease}
                        )
                    if kind == "episode":
                        return self.api.command(
                            {"action": "episode", "lease": lease, "episodeid": 14}
                        )
                    return self.api.command(
                        {"action": "guinea", "lease": lease, "files": self.files}
                    )

                play(self.begin(kind))
                opens = sum(method == "Player.Open" for method, _ in self.native.calls)
                result = play(self.begin(kind))
                self.assertTrue(result["already_playing"])
                self.assertEqual(
                    sum(method == "Player.Open" for method, _ in self.native.calls),
                    opens,
                )
                self.show_new_gallery()
                self.assertEqual(self.native.picture, "/verified/two/one.jpg")

    def test_persisted_unknown_same_file_receipt_is_not_hidden_by_duplicate(
        self,
    ) -> None:
        self.api.play_path({"path": str(self.video), "lease": self.begin("local")})
        # Recover an older same-file ACK whose source departure was never witnessed.
        row = self.media.record["deliveries"][-1]
        row["request"].update(
            prior_hash=backend.digest(str(self.video)), departed=False
        )
        row.update(matched=False, phase="opening")
        self.media._save()
        with self.assertRaisesRegex(cast.CastRejected, "video_open_pending"):
            self.api.play_path({"path": str(self.video), "lease": self.begin("local")})
        with self.assertRaisesRegex(cast.CastRejected, "video_open_pending"):
            self.show_new_gallery()
        self.native.file = self.native.mediapath = None
        with self.assertRaisesRegex(cast.CastRejected, "video_open_pending"):
            self.show_new_gallery()
        self.native.file = self.native.mediapath = str(self.video)
        self.show_new_gallery()
        self.assertEqual(self.native.picture, "/verified/two/one.jpg")

    def test_native_receipt_remains_validated_and_fenced_across_restart(self) -> None:
        lease = self.begin("episode")
        restored = intent.MediaIntentCoordinator(
            self.media.path,
            self.fixture.power,
            self.native.rpc,
            fireplace_identity=lambda: "preparation",
            cancel_fireplace=lambda _identity: None,
        )
        self.assertTrue(restored.ready())
        restored.check_native_video(lease, "episode", self.deadline)
        restored.gallery_begin(
            lambda: None,
            request_id=self.fixture.gallery_request,
            deadline=self.deadline,
        )
        with self.assertRaisesRegex(cast.CastRejected, "media_intent_changed"):
            restored.check_native_video(lease, "episode", self.deadline)

    def play_native(self, kind: str, lease: str) -> dict[str, Any]:
        if kind == "local":
            return self.api.play_path({"path": str(self.video), "lease": lease})
        if kind == "episode":
            return self.api.command(
                {"action": "episode", "lease": lease, "episodeid": 14}
            )
        return self.api.command(
            {"action": "guinea", "lease": lease, "files": self.files}
        )

    def test_reuse_rejects_a_cancelled_unsettled_picture_open(self) -> None:
        def pending(_deadline) -> None:
            cast.reject("gallery_open_pending")

        for kind in ["local", "episode", "guinea"]:
            with self.subTest(kind=kind):
                self.media.bind_gallery(
                    owns_picture_file=lambda file: file in self.fixture.files,
                    fence_pending_video=self.fixture.fence,
                    yield_to_video=self.fixture.yield_gallery,
                )
                self.play_native(kind, self.begin(kind))
                self.media.bind_gallery(
                    owns_picture_file=lambda file: file in self.fixture.files,
                    fence_pending_video=self.fixture.fence,
                    yield_to_video=pending,
                )
                before = list(self.native.actors())
                with self.assertRaisesRegex(cast.CastRejected, "gallery_open_pending"):
                    self.play_native(kind, self.begin(kind))
                self.assertEqual(self.native.actors(), before)
                self.media.bind_gallery(
                    owns_picture_file=lambda file: file in self.fixture.files,
                    fence_pending_video=self.fixture.fence,
                    yield_to_video=self.fixture.yield_gallery,
                )
                self.show_new_gallery()

    def test_changed_guinea_queue_confirms_departure_before_shared_first_item(
        self,
    ) -> None:
        self.play_native("guinea", self.begin("guinea"))
        replacement = [
            self.files[0],
            {"file": "plugin://plugin.video.youtube/play/?video_id=abcdefghijk"},
        ]
        self.native.calls.clear()
        result = self.api.command(
            {"action": "guinea", "lease": self.begin("guinea"), "files": replacement}
        )
        self.assertFalse(result["already_playing"])
        self.assertEqual(self.native.playlist, replacement)
        actors = self.native.actors()
        stop = actors.index(("Player.Stop", {"playerid": 1}))
        opened = next(i for i, row in enumerate(actors) if row[0] == "Player.Open")
        self.assertLess(stop, opened)
        self.assertTrue(self.media.record["deliveries"][-1]["matched"])
        self.show_new_gallery()
        self.assertEqual(self.native.picture, "/verified/two/one.jpg")

    def test_skipped_first_guinea_item_is_witnessed_before_return(self) -> None:
        self.native.skip_first = True
        with mock.patch("ha_host_native_video.ACTION_TIMEOUT", 0.1):
            self.play_native("guinea", self.begin("guinea"))
        self.assertEqual(self.native.mediapath, self.files[1]["file"])
        self.assertTrue(
            backend.private_json(self.media.path)["deliveries"][-1]["matched"]
        )
        self.show_new_gallery()
        self.assertEqual(self.native.picture, "/verified/two/one.jpg")

    def test_failed_native_preparation_preserves_active_cast_controls(self) -> None:
        request = self.fixture.request
        active = self.media.claim(request, self.deadline)
        self.fixture.cast_open(active)
        self.assertTrue(self.media.current(request, active, self.deadline))

        def failed(*_args: Any) -> None:
            message = "synthetic selection failed"
            raise RuntimeError(message)

        self.host["choose_video_file_from_candidates"] = failed
        with self.assertRaisesRegex(RuntimeError, "synthetic selection failed"):
            self.api.play_path({"path": str(self.video), "lease": self.begin("local")})
        self.assertTrue(self.media.current(request, active, self.deadline))
        self.media.mutate(
            request,
            active,
            backend.digest(self.native.file),
            "Player.PlayPause",
            {"playerid": 1, "play": False},
            deadline=self.deadline,
        )
        self.assertEqual(self.native.actors()[-1][0], "Player.PlayPause")

    def test_stop_ack_without_departure_blocks_this_and_later_open(self) -> None:
        self.play_native("guinea", self.begin("guinea"))
        self.native.stop_ack_only = True
        replacement = [self.files[0], self.files[0]]
        before = sum(method == "Player.Open" for method, _ in self.native.calls)
        with (
            mock.patch("ha_host_native_video.STOP_CONFIRM_TIMEOUT", 0.05),
            self.assertRaises(cast.CastRejected),
        ):
            self.api.command(
                {
                    "action": "guinea",
                    "lease": self.begin("guinea"),
                    "files": replacement,
                }
            )
        self.assertEqual(
            sum(method == "Player.Open" for method, _ in self.native.calls), before
        )
        receipt = backend.private_json(self.media.path)["deliveries"][-1]
        self.assertEqual(receipt["phase"], "stopping")
        self.assertFalse(receipt["matched"])
        with self.assertRaisesRegex(cast.CastRejected, "video_open_pending"):
            self.show_new_gallery()
        # Knowing the old target played is distinct from observing Stop completion.
        self.media.record["deliveries"][-1]["matched"] = True
        self.media._save()
        self.media = intent.MediaIntentCoordinator(
            self.media.path,
            self.fixture.power,
            self.native.rpc,
            fireplace_identity=lambda: "preparation",
            cancel_fireplace=lambda _identity: None,
        )
        self.assertTrue(self.media.ready())
        self.media.bind_gallery(
            owns_picture_file=lambda file: file in self.fixture.files,
            fence_pending_video=self.fixture.fence,
            yield_to_video=self.fixture.yield_gallery,
        )
        self.fixture.coordinator = self.media
        with self.assertRaisesRegex(cast.CastRejected, "video_open_pending"):
            self.show_new_gallery()
        with self.assertRaisesRegex(cast.CastRejected, "video_open_pending"):
            self.play_native("local", self.begin("local"))
        self.native.file = self.native.mediapath = None
        self.native.stop_ack_only = False
        self.show_new_gallery()
        self.assertEqual(self.native.picture, "/verified/two/one.jpg")

    def test_unknown_stop_survives_natural_end_and_restart(self) -> None:
        self.play_native("guinea", self.begin("guinea"))
        original = self.media.raw_rpc

        def failed_stop(method, params, deadline) -> Any:
            if method == "Player.Stop" and params == {"playerid": 1}:
                self.native.calls.append((method, params))
                message = "Stop transport unknown"
                raise OSError(message)
            return original(method, params, deadline)

        self.media.raw_rpc = failed_stop
        with self.assertRaisesRegex(OSError, "Stop transport unknown"):
            self.api.command(
                {
                    "action": "guinea",
                    "lease": self.begin("guinea"),
                    "files": [self.files[0], self.files[0]],
                }
            )
        # Natural EOF is not proof that the delayed Stop reached Kodi.
        self.native.file = self.native.mediapath = None
        self.media.observe_native_file(None)
        self.media = intent.MediaIntentCoordinator(
            self.media.path,
            self.fixture.power,
            self.native.rpc,
            fireplace_identity=lambda: "preparation",
            cancel_fireplace=lambda _identity: None,
        )
        self.assertTrue(self.media.ready())
        self.media.bind_gallery(
            owns_picture_file=lambda file: file in self.fixture.files,
            fence_pending_video=self.fixture.fence,
            yield_to_video=self.fixture.yield_gallery,
        )
        self.fixture.coordinator = self.media
        actors = list(self.native.actors())
        with self.assertRaisesRegex(cast.CastRejected, "video_open_pending"):
            self.show_new_gallery()
        with self.assertRaisesRegex(cast.CastRejected, "video_open_pending"):
            self.play_native("local", self.begin("local"))
        with self.assertRaisesRegex(cast.CastRejected, "video_open_pending"):
            self.play_native("guinea", self.begin("guinea"))
        self.assertEqual(self.native.actors(), actors)
        receipt = backend.private_json(self.media.path)["deliveries"][-1]
        self.assertEqual(receipt["phase"], "stopping")
        self.assertFalse(receipt["stop_acknowledged"])
        # Legacy rows without acknowledgement remain conservatively unknown.
        self.media.record["deliveries"][-1].pop("stop_acknowledged")
        self.media._save()
        with self.assertRaisesRegex(cast.CastRejected, "video_open_pending"):
            self.show_new_gallery()
        fence = self.media.cancel_media_intent()
        self.assertTrue(self.media.confirm_power_stopped(fence))
        self.show_new_gallery()
        self.assertEqual(self.native.picture, "/verified/two/one.jpg")

    def test_guinea_new_ack_cannot_match_the_old_shared_first_item(self) -> None:
        self.play_native("guinea", self.begin("guinea"))
        self.native.ack_only = True
        with mock.patch("ha_host_native_video.ACTION_TIMEOUT", 0.1):
            self.api.command(
                {
                    "action": "guinea",
                    "lease": self.begin("guinea"),
                    "files": [self.files[0], self.files[0]],
                }
            )
        self.assertIsNone(self.native.file)
        self.assertFalse(self.media.record["deliveries"][-1]["matched"])
        with self.assertRaisesRegex(cast.CastRejected, "video_open_pending"):
            self.show_new_gallery()
        self.native.ack_only = False
        self.native.file = "https://synthetic.invalid/new-stream"
        self.native.mediapath = self.files[0]["file"]
        self.show_new_gallery()
        self.assertEqual(self.native.picture, "/verified/two/one.jpg")

    def test_definite_native_rejection_keeps_active_cast_and_has_no_unknown_open(
        self,
    ) -> None:
        request = self.fixture.request
        active = self.media.claim(request, self.deadline)
        self.fixture.cast_open(active)
        self.media.current(request, active, self.deadline)
        original = self.media.raw_rpc

        def rejected(method, params, deadline) -> Any:
            if method == "Player.Open":
                message = "rpc_open_rejected"
                raise intent.MediaNotDispatched(message)
            return original(method, params, deadline)

        self.media.raw_rpc = rejected
        with self.assertRaisesRegex(intent.MediaNotDispatched, "rpc_open_rejected"):
            self.play_native("local", self.begin("local"))
        self.assertTrue(self.media.current(request, active, self.deadline))
        self.assertFalse(
            any(row["owner"] == "native" for row in self.media.record["deliveries"])
        )
        self.media.raw_rpc = original
        self.show_new_gallery()
        self.assertEqual(self.native.picture, "/verified/two/one.jpg")

    def open_ready_local(self, lease: str) -> Any:
        """Complete the prepared public actor without claiming its lease twice."""
        return self.media.open_native_video(
            lease,
            "local",
            {"item": {"file": str(self.video)}},
            prepare=lambda: None,
            hashes=[backend.digest(str(self.video))],
            current=lambda value: value == backend.digest(str(self.video)),
            deadline=self.deadline,
        )

    def test_retiring_predecessor_preserves_pending_native_lease(self) -> None:
        for owner in ("cast", "airplay"):
            with self.subTest(owner=owner):
                if owner == "cast":
                    active = self.media.claim(self.fixture.request, self.deadline)
                    self.fixture.cast_open(active)
                else:
                    active = self.media.reserve_airplay(
                        gallery_fixture.SESSION, gallery_fixture.URL
                    )
                    self.media.activate_airplay(
                        gallery_fixture.SESSION, active, self.deadline
                    )
                self.media.observe_native_file(backend.digest(self.native.file))
                pending = self.begin("local")
                if owner == "cast":
                    self.media.cancel(self.fixture.request, active)
                else:
                    self.media.cancel_airplay(gallery_fixture.SESSION, active)
                self.media.check_native_video(pending, "local", self.deadline)
                self.play_native("local", pending)
                self.assertEqual(self.native.file, str(self.video))

    def test_correlated_cast_eof_fences_child_and_completes_pending_native(
        self,
    ) -> None:
        request = self.fixture.request
        active = self.media.claim(request, self.deadline)
        self.fixture.cast_open(active)
        expected = backend.digest(self.native.file)
        self.media.observe_native_file(expected)
        pending = self.begin("local")
        self.media.claim_native_video(pending, "local", self.deadline)
        self.media.wake_native_video(pending, "local", self.deadline)
        self.native.file = self.native.mediapath = None
        self.media.native_event(
            {
                "event": "ended",
                "request_id": request.request_id,
                "session_id": request.session_id,
                "file_sha256": expected,
            },
            self.deadline,
        )
        child = replace(
            request,
            request_id=str(uuid4()),
            command_id="e" * 64,
            parent_request_id=request.request_id,
        )
        actors = list(self.native.actors())
        with self.assertRaisesRegex(cast.CastRejected, "queue_parent_superseded"):
            self.media.claim(child, self.deadline)
        self.assertEqual(self.native.actors(), actors)
        self.open_ready_local(pending)
        self.assertEqual(self.native.file, str(self.video))

    def test_correlated_cast_eof_does_not_clear_unknown_stop(self) -> None:
        request = self.fixture.request
        active = self.media.claim(request, self.deadline)
        self.fixture.cast_open(active)
        expected = backend.digest(self.native.file)
        self.media.observe_native_file(expected)
        pending = self.begin("local")
        self.media.claim_native_video(pending, "local", self.deadline)
        self.media.wake_native_video(pending, "local", self.deadline)
        original = self.media.raw_rpc

        def uncertain(method, params, deadline) -> Any:
            if method == "Player.Stop":
                message = "synthetic uncertain Stop"
                raise TimeoutError(message)
            return original(method, params, deadline)

        self.media.raw_rpc = uncertain
        with self.assertRaises(TimeoutError):
            self.media.settle(request, active, self.deadline)
        self.native.file = self.native.mediapath = None
        self.media.native_event(
            {
                "event": "ended",
                "request_id": request.request_id,
                "session_id": request.session_id,
                "file_sha256": expected,
            },
            self.deadline,
        )
        self.assertEqual(self.media.record["native_pending"]["baseline"], expected)
        before = list(self.native.actors())
        with self.assertRaises(cast.CastRejected):
            self.open_ready_local(pending)
        self.assertEqual(self.native.actors(), before)
        self.assertFalse(self.media.record["deliveries"][0]["stop_acknowledged"])
