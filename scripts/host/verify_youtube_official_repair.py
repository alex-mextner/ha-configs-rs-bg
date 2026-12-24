# Copyright (C) 2026 alex-mextner
"""Verify the exact checked-out YouTube repair source and its pinned upstream ZIP."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

CONTRACTS = {
    "personal": (
        "test_official_youtube_personal_contract.py",
        "KODI_YOUTUBE_PERSONAL_ZIP",
        {
            "test_history_without_api_uses_existing_authenticated_history_handler",
            "test_watch_later_without_api_keeps_authentication",
            "test_liked_videos_without_api_keeps_authentication",
            "test_personal_continuation_uses_server_token_and_authentication",
            "test_related_mine_metadata_does_not_call_unavailable_data_api",
            "test_mine_library_without_api_uses_existing_authenticated_aggregation",
            "test_mine_library_continuation_preserves_server_token",
            "test_private_ordinary_playlist_fallback_uses_available_login",
            "test_logged_out_mine_library_never_sends_a_personal_request",
        },
        15,
    ),
    "adaptive": (
        "test_official_youtube_adaptive_contract.py",
        "KODI_YOUTUBE_CONTRACT_ZIP",
        {
            "test_android_vr_adaptive_streams_are_excluded",
            "test_later_android_vr_cannot_replace_good_audio_and_video",
            "test_vr_only_login_required_others_uses_available_hls",
            "test_vr_only_login_required_others_uses_progressive_without_adaptive_audio",
            "test_vr_only_without_hls_or_progressive_fails_without_selecting_adaptive_audio",
        },
        10,
    ),
    "recommendations": (
        "test_official_youtube_recommendations_contract.py",
        "KODI_YOUTUBE_RECOMMENDATIONS_ZIP",
        {
            "test_missing_channel_keeps_video_with_absent_identity",
            "test_missing_api_key_fallback_keeps_unenriched_videos_renderable",
            "test_failed_quota_enrichment_keeps_unenriched_videos_renderable",
            "test_missing_channel_never_reaches_kodi_as_list_property",
            "test_exhausted_first_match_returns_default_without_changing_collect_mode",
        },
        7,
    ),
    "subscriptions": (
        "test_official_youtube_subscriptions_contract.py",
        "KODI_YOUTUBE_SUBSCRIPTIONS_ZIP",
        {
            "test_missing_api_key_routes_authenticated_subscriptions",
            "test_subscription_continuation_keeps_server_token",
            "test_older_subscription_shelf_remains_compatible",
            "test_inactive_tabs_and_absent_channel_do_not_hide_the_feed",
            "test_root_feed_keeps_short_and_live_folders",
            "test_both_layouts_extract_continuation_and_preserve_browse_fillers",
            "test_inactive_non_shelf_content_cannot_hide_selected_tab",
            "test_navigation_without_selected_flag_uses_content_tab",
        },
        13,
    ),
    "specialized": (
        "test_official_youtube_specialized_contract.py",
        "KODI_YOUTUBE_SPECIALIZED_ZIP",
        {
            "test_mixed_partial_cache_keeps_new_browse_items",
            "test_fresh_partial_cache_updates_broadcast_kind",
            "test_ordinary_feed_keeps_reels_in_their_own_section",
            "test_empty_filtered_page_preserves_server_continuation",
            "test_empty_wire_page_preserves_server_continuation",
            "test_exhausted_page_has_no_synthetic_next_page",
            "test_explicit_non_reel_does_not_become_short_from_duration",
            "test_inactive_tab_cannot_supply_specialized_items",
            "test_live_filter_keeps_live_and_upcoming_only",
            "test_missing_reel_channel_remains_absent_scalar",
            "test_next_page_reuses_server_token_and_scope",
            "test_partial_live_and_upcoming_flags_are_not_reset_without_start_time",
            "test_reel_endpoint_becomes_a_playable_normalized_item",
            "test_reel_metadata_reaches_real_video_filter",
            "test_repeated_server_token_does_not_loop",
            "test_selected_tab_takes_precedence_across_navigation_sections",
            "test_shorts_filter_uses_reel_identity_not_duration_text",
            "test_specialized_page_does_not_install_unfiltered_fillers",
            "test_upcoming_overlay_survives_normalization",
            "test_user_hiding_next_page_is_preserved",
        },
        25,
    ),
    "search": (
        "test_official_youtube_search_contract.py",
        "KODI_YOUTUBE_SEARCH_ZIP",
        {
            "test_default_query_uses_existing_authenticated_tv_client",
            "test_lockup_fields_use_only_selected_playback_endpoints",
            "test_continuation_uses_server_token_without_query",
            "test_provider_preserves_empty_page_continuation",
            "test_provider_next_page_keeps_query_and_scope",
            "test_provider_exhausted_page_has_no_synthetic_next",
            "test_provider_repeated_cursor_has_no_next",
            "test_provider_honors_hidden_next_page",
        },
        14,
    ),
}


def run_contract(archive: Path, pattern: str, variable: str) -> dict:
    """Execute hash-pinned upstream methods with the selected archive."""
    os.environ[variable] = str(archive)
    suite = unittest.defaultTestLoader.discover(
        "tests/kodi_youtube_official", pattern=pattern
    )
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return {
        "tests": result.testsRun,
        "failures": [
            test.id().split(" (")[0].rsplit(".", 1)[-1] for test, _ in result.failures
        ],
        "errors": [test.id() for test, _ in result.errors],
        "skips": len(result.skipped),
    }


def verify_contracts(original: Path, repaired: Path) -> dict:
    """Require the exact known failures before repair and every candidate pass."""
    baselines, candidates = {}, {}
    for name, (pattern, variable, expected, count) in CONTRACTS.items():
        baseline = run_contract(original, pattern, variable)
        baselines[name] = baseline
        if (
            baseline["tests"] != count
            or set(baseline["failures"]) != expected
            or baseline["errors"]
            or baseline["skips"]
        ):
            raise SystemExit(
                "Unexpected " + name + " baseline: " + json.dumps(baseline)
            )
        candidate = run_contract(repaired, pattern, variable)
        candidates[name] = candidate
        if (
            candidate["tests"] != count
            or candidate["failures"]
            or candidate["errors"]
            or candidate["skips"]
        ):
            raise SystemExit(
                "Candidate " + name + " contract failed: " + json.dumps(candidate)
            )
    return {"baseline": baselines, "candidate": candidates}


def verify_archives(
    original: Path, repaired: Path, reviewed: dict, receipt: dict
) -> dict:
    """Compare membership, source maps and unchanged license against actual bytes."""
    with zipfile.ZipFile(original) as before, zipfile.ZipFile(repaired) as after:
        if before.namelist() != after.namelist():
            message = "Archive membership changed"
            raise SystemExit(message)
        changed = [
            name for name in before.namelist() if before.read(name) != after.read(name)
        ]
        if changed != receipt["changed_members"] or set(changed) != set(
            reviewed["AFTER_MEMBER_SHA256S"]
        ):
            raise SystemExit("Unexpected changed members: " + repr(changed))
        before_hashes = {
            name: hashlib.sha256(before.read(name)).hexdigest() for name in changed
        }
        after_hashes = {
            name: hashlib.sha256(after.read(name)).hexdigest() for name in changed
        }
        if (
            before_hashes != reviewed["BEFORE_MEMBER_SHA256S"]
            or after_hashes != reviewed["AFTER_MEMBER_SHA256S"]
            or before_hashes != receipt["before_member_sha256s"]
            or after_hashes != receipt["after_member_sha256s"]
        ):
            message = "Tested member hashes disagree with reviewed constants or receipt"
            raise SystemExit(message)
        license_name = "plugin.video.youtube/LICENSES/GPL-2.0-only"
        if before.read(license_name) != after.read(license_name):
            message = "GPL license changed"
            raise SystemExit(message)
        compiled = 0
        for name in after.namelist():
            if name.endswith(".py"):
                compile(after.read(name), name, "exec")
                compiled += 1
    return {
        "changed_members": changed,
        "before_member_sha256s": before_hashes,
        "after_member_sha256s": after_hashes,
        "license_unchanged": True,
        "compiled_python_members": compiled,
    }


def verify_publication(original: Path, reviewed: dict, receipt: dict) -> dict:
    """Reach the atomic link when another publisher wins after the precheck."""
    with tempfile.TemporaryDirectory(prefix="youtube-publish-contract-") as temporary:
        failed_output = Path(temporary) / "failed"
        with patch.object(
            zipfile.ZipFile, "writestr", side_effect=OSError("fixture write failure")
        ):
            try:
                reviewed["build"](original, failed_output)
            except OSError:
                pass
            else:
                message = "Injected archive write failure did not fail"
                raise SystemExit(message)
        if list(failed_output.iterdir()):
            message = "Failed archive write left a published or temporary artifact"
            raise SystemExit(message)
        existing_output = Path(temporary) / "existing"
        existing_output.mkdir()
        existing = existing_output / receipt["artifact_name"]
        existing.write_bytes(b"existing artifact must survive")
        # A concurrent publisher may win after build() checked exists(). Force that
        # exact interleaving so only os.link's no-clobber contract can protect bytes.
        with patch.object(Path, "exists", return_value=False):
            try:
                reviewed["build"](original, existing_output)
            except FileExistsError:
                pass
            else:
                message = "Atomic publish overwrote a racing existing artifact"
                raise SystemExit(message)
        if existing.read_bytes() != b"existing artifact must survive":
            message = "Existing artifact bytes changed"
            raise SystemExit(message)
        if list(existing_output.iterdir()) != [existing]:
            message = "Failed atomic publication left a temporary artifact"
            raise SystemExit(message)
    return {"atomic_publication_checked": True, "atomic_publication_race_checked": True}


def verify_bad_inputs(original: Path, reviewed: dict) -> dict:
    """Prove an altered release or any altered source preimage is rejected."""
    with tempfile.TemporaryDirectory(prefix="youtube-input-contract-") as temporary:
        changed_archive = Path(temporary) / "changed.zip"
        changed_archive.write_bytes(original.read_bytes() + b"untrusted trailing bytes")
        output = Path(temporary) / "output"
        try:
            reviewed["build"](changed_archive, output)
        except ValueError as error:
            if str(error) != "Upstream release archive checksum mismatch":
                raise
        else:
            message = "Altered release archive passed checksum gate"
            raise SystemExit(message)
        if output.exists():
            message = "Untrusted input created an output directory"
            raise SystemExit(message)
        preimages = [
            ("TARGET", "repaired_source"),
            ("PLAYER_TARGET", "repaired_player_source"),
            ("SPECIALS_TARGET", "repaired_specials_source"),
            ("RESOURCE_TARGET", "repaired_resource_source"),
            ("DATA_TARGET", "repaired_data_source"),
            ("PROVIDER_TARGET", "repaired_provider_source"),
            ("UTILS_TARGET", "repaired_utils_source"),
        ]
        with zipfile.ZipFile(original) as archive:
            for target, function in preimages:
                try:
                    reviewed[function](
                        archive.read(reviewed[target]) + b"\n# altered preimage\n"
                    )
                except ValueError:
                    pass
                else:
                    raise SystemExit("Altered source preimage accepted: " + target)
    return {
        "archive_checksum_rejection_checked": True,
        "member_preimage_rejections_checked": len(preimages),
    }


def main() -> int:
    """Write a receipt only after all exact-source contracts have succeeded."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-zip", type=Path, required=True)
    parser.add_argument("--directory", type=Path, required=True)
    args = parser.parse_args()
    receipt = json.loads((args.directory / "repair-provenance.json").read_text())
    reviewed = runpy.run_path("scripts/host/build_youtube_official_repair.py")
    repaired = args.directory / receipt["artifact_name"]
    proof = verify_contracts(args.source_zip, repaired)
    proof.update(verify_archives(args.source_zip, repaired, reviewed, receipt))
    proof.update(verify_publication(args.source_zip, reviewed, receipt))
    proof.update(verify_bad_inputs(args.source_zip, reviewed))
    artifact_hash = hashlib.sha256(repaired.read_bytes()).hexdigest()
    if artifact_hash != receipt["artifact_sha256"]:
        message = "Tested archive differs from builder receipt"
        raise SystemExit(message)
    proof.update(
        {
            "repository": os.environ["GITHUB_REPOSITORY"],
            "event": os.environ["GITHUB_EVENT_NAME"],
            "workflow": "kodi-youtube-official-repair.yml",
            "workflow_ref": os.environ["GITHUB_WORKFLOW_REF"],
            "workflow_sha": os.environ["GITHUB_WORKFLOW_SHA"],
            "gate_source_sha256": hashlib.sha256(
                Path(__file__).read_bytes()
            ).hexdigest(),
            "head_sha": subprocess.check_output(  # noqa: S603 - fixed git argv in the reviewed hosted workspace
                [shutil.which("git") or "/usr/bin/git", "rev-parse", "HEAD"], text=True
            ).strip(),
            "run_id": os.environ["GITHUB_RUN_ID"],
            "run_attempt": os.environ["GITHUB_RUN_ATTEMPT"],
            "artifact_sha256": artifact_hash,
        }
    )
    (args.directory / "native-contract-receipt.json").write_text(
        json.dumps(proof, indent=2) + "\n"
    )
    sys.stdout.write(json.dumps(proof) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
