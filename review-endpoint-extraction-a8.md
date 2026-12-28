## Sol [ux] [ok]

`/home/ultra/.local/bin/codex exec -s read-only -C /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206 --ephemeral -m gpt-6.1-sol -c model_reasoning_effort="high" -`

No actionable findings in the supplied helper-extraction diff.

Checked:

- **Malformed/adversarial events:** 115 old/new differential cases using the production validator, including missing fields, wrong types, injected URL/path/RPC fields, invalid identifiers, nonfinite numbers, and expired/future timestamps. Behavior matched; rejected inputs never constructed a controller.
- **Authentication bypass:** HTTP authorization still runs before endpoint dispatch; the helper introduces no new route.
- **Concurrency:** The helper adds only request-local state. Controller creation retains its existing lock, and event processing retains its existing synchronization.
- **Errors and visible outcomes:** Controller exceptions and both `accepted: false` and `accepted: true` responses remain unchanged. Caller payloads remain unmodified.
- **Control flow:** AST comparison confirmed the helper body exactly matches the original event branch, preserving validation before controller construction.

stderr:
OpenAI Codex v0.163.0
--------
workdir: /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
model: gpt-6.1-sol
provider: openai
approval: on-request
sandbox: read-only
reasoning effort: high
reasoning summaries: none
session id: 01a24ccf-724b-77a3-8ab9-ad472fe1adaf
--------
user
Review this uncommitted git diff for bugs, regressions, security issues, and missing tests. Before concluding the diff is fine, actively try to find a way it is WRONG: walk through concrete failure scenarios (edge cases, concurrent access, malformed or adversarial input, a caller/integration point you haven't traced) and genuinely attempt to break the change, rather than skimming it for obviously bad code. Only report 'no issues' after you have tried specific scenarios and failed to break it — a skim is not a review.

Every verdict must show that work, not just an opinion:
- A FINDING must cite file:line and describe a concrete failure scenario — the input or state that triggers it and what goes wrong.
- A CLEAN verdict (no findings) must explicitly state which specific failure modes you checked and why each is ruled out, e.g. 'checked: race condition on concurrent writes to X — none found, guarded by a lock at Y; checked: injection via the user-supplied Z — sanitized before use at W'. A bare 'looks good' or 'no issues found' with no such statement is not an acceptable answer.

Return only actionable findings (or the clean-verdict statement above). Do not edit files.

Additional focus selected for this diff:
- Focus specifically on SECURITY: injection, broken authn/authz, secret handling, unsafe deserialization, path traversal, and SSRF. Think like a security-paranoid reviewer: assume the worst actor and the worst case, and actively probe every input, trust boundary, and secret-handling path for a way to break it before concluding the change is safe. Flag exploitable issues, not theoretical ones.
- Focus specifically on CORRECTNESS: logic bugs, regressions, edge cases, null/undefined handling, async/await and race conditions, off-by-one errors, and incorrect control flow. Skip style and naming.

Focus on INFORMATION DESIGN and USER EXPERIENCE, including backend contracts that drive visible UI, CLI output, notifications, validation and progress. Require actor, concrete action, named object and meaningful outcome; keep before/after values and dependency direction when needed. Bad: 'Made 2 updates' and 'linked a task'. Good: 'Linked 2 tasks' and 'Linked task TS-42: Make everything good' with a real task link. Mixed groups must name the actual action families. Distinguish success, partial success, failure, pending and unknown; an attempted operation is not completed. Preserve legacy/deleted/private-object meaning without leaking permission-protected names, exposing UUIDs or inventing links. Prefer recognition over recall, useful hierarchy and progressive disclosure that retains the summary. Check keyboard/disclosure semantics, link purpose, screen-reader labels, mobile reflow and accessible full titles without hover. Name the affected scenario, evidence, user impact and a concrete better result; skip subjective cosmetic nits. Do not claim screenshot or live UX verification without actual visual evidence.

Use high reasoning effort.

```diff
diff --git a/scripts/host/ha_host_fireplace.py b/scripts/host/ha_host_fireplace.py
index c4f9fcd..2fd3b4d 100644
--- a/scripts/host/ha_host_fireplace.py
+++ b/scripts/host/ha_host_fireplace.py
@@ -211,16 +211,20 @@ class FireplaceEndpoints:
             self._validate_preference(payload)
             return self.controller().preference(payload.get("source_id"), action)
         if action == "event":
-            event = {key: value for key, value in payload.items() if key != "action"}
-            try:
-                _fireplace_module.FireplaceController.validate_event(event)
-            except ValueError as error:
-                error_message = "invalid_fireplace_event"
-                raise self.invalid_input(error_message) from error
-            return self.controller().native_event(event)
+            return self._native_event(payload)
         error_message = "invalid_fireplace_action"
         raise self.invalid_input(error_message)
 
+    def _native_event(self, payload: dict[str, Any]) -> dict[str, Any]:
+        """Validate the native event before constructing its playback controller."""
+        event = {key: value for key, value in payload.items() if key != "action"}
+        try:
+            _fireplace_module.FireplaceController.validate_event(event)
+        except ValueError as error:
+            error_message = "invalid_fireplace_event"
+            raise self.invalid_input(error_message) from error
+        return self.controller().native_event(event)
+
     def _power_failure(self, outcome: str, error: Exception) -> None:
         """Keep local reconciliation diagnostics from delaying native shutdown."""
         error_class = type(error).__name__

```
warning: Codex could not find bubblewrap on PATH. Install bubblewrap with your OS package manager. See the sandbox prerequisites: https://developers.openai.com/codex/concepts/sandboxing#prerequisites. Codex will use the bundled bubblewrap in the meantime.
2026-12-06T19:23:14.578157Z ERROR rmcp::transport::worker: worker quit with fatal: Transport channel closed, when AuthRequired(AuthRequiredError { www_authenticate_header: "Bearer realm=\"OAuth\", resource_metadata=\"https://mcp.notion.com/.well-known/oauth-protected-resource/mcp\", scope=\"default\"" })
2026-12-06T19:23:14.733461Z ERROR rmcp::transport::worker: worker quit with fatal: Transport channel closed, when AuthRequired(AuthRequiredError { www_authenticate_header: "Bearer error=\"invalid_token\", error_description=\"No authorization provided\", resource_metadata=\"https://mcp.neon.tech/.well-known/oauth-protected-resource/mcp\"" })
codex
I’ll use the adversarial-verification skill to trace event validation, controller construction, and the HTTP caller, then test concrete failure cases without editing files.
exec
/bin/bash -lc 'cat /home/ultra/.codex/skills/adversarial-verification/SKILL.md' in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 succeeded in 0ms:
---
name: adversarial-verification
description: 'Use when verifying a fix or finding — before claiming "works", "no longer happens", or "always works". Don''t confirm the happy path; try to break it. Build the case where it MUST fail, hunt the counterexample, and prove it with an artifact (output, test run, screenshot) — not "correct by construction".'
---

# Prove it from the opposite side

Confirming that a fix works is the weakest test you can run — you go looking for the
case that passes, you find it, you stop. That's how a fix ships that only ever worked
on the one input you tried. Verification is not "show it works"; it's *try to break it
and fail*. Until you've attacked the claim and it survived, you haven't verified it —
you've reassured yourself.

## Rule

When you verify a fix or a finding, do the opposite of confirming it:

- **Attack the claim.** Build the input where it *must* fail — empty, null, boundary,
  the largest, the malformed, the concurrent. Actively construct the counterexample,
  don't wait for one to wander in.
- **A "no longer happens" / "always works" claim demands a refutation attempt.** Any
  universal claim ("always", "never", "no longer", "every case") is only earned by
  trying to refute it. If you find a counterexample, decide: is it an intended boundary
  or a real bug? If you don't, document *which* cases you actually tried.
- **Proof is an artifact, not a story.** "The helper returns empty", "it's correct by
  construction", "the code clearly does X" are not proofs — they're restated intent.
  A proof is something you can attach: the rendered DOM, the generated output, the test
  run with its assertion, the screenshot. Walk the *real* path (render / generate /
  execute end-to-end), not just the unit boundary the bug might never reach.
- **Name the floor.** State explicitly where the fix does *not* hold — the edge cases,
  the inputs it punts on. A documented boundary is honest; a silent "universally
  works" is a lie waiting to be found in production.

## The two-sided check

For any claim, run both sides — the positive proof *and* the refutation attempt:

```text
// Claim: "after the fix, <Badge/> always renders its children"

// (1) Positive — prove via the real rendered output, not a unit return:
render(<Badge>hi</Badge>)
assert dom.text == "hi"      // proof = the actual DOM, not "the helper returned 'hi'"

// (2) Adversarial — find the input where it is OBLIGED to fail:
render(<Badge>{null}</Badge>)
assert dom.text == ""        // counterexample: "always" is refuted
                             // → decide: intended boundary (floor) or bug?
```

Only side (1) is "it works on the case I picked". Side (2) is verification.

## Where this applies

- **Bug fixes** — reproduce the original failure first, then attack the fix with the
  neighbors of the failing input, not just the one ticket case.
- **"It's gone now" claims** — a flake, a race, a leak said to be fixed. Try to make it
  recur (more load, more iterations, the exact timing) before believing it.
- **Findings in a review or investigation** — before you assert "this branch is
  unreachable" or "this value is never null", construct the path that reaches it.

## Why

Confirmation bias is the default failure mode of self-verification: you test toward the
answer you want. The cheapest counter is to invert the goal — make breaking it the win
condition. What survives a genuine attempt to break it is verified; what you merely
failed to break by not trying is not.

The companion habits: separate the worker from the critic so the attacker isn't the
author (`gan-critic-loop`), and for anything user-visible, capture and *look at* the
real render rather than trusting the code (`visual-proof-cycle`).

exec
/bin/bash -lc 'git diff -- scripts/host/ha_host_fireplace.py' in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 succeeded in 0ms:
diff --git a/scripts/host/ha_host_fireplace.py b/scripts/host/ha_host_fireplace.py
index c4f9fcd..2fd3b4d 100644
--- a/scripts/host/ha_host_fireplace.py
+++ b/scripts/host/ha_host_fireplace.py
@@ -211,16 +211,20 @@ class FireplaceEndpoints:
             self._validate_preference(payload)
             return self.controller().preference(payload.get("source_id"), action)
         if action == "event":
-            event = {key: value for key, value in payload.items() if key != "action"}
-            try:
-                _fireplace_module.FireplaceController.validate_event(event)
-            except ValueError as error:
-                error_message = "invalid_fireplace_event"
-                raise self.invalid_input(error_message) from error
-            return self.controller().native_event(event)
+            return self._native_event(payload)
         error_message = "invalid_fireplace_action"
         raise self.invalid_input(error_message)
 
+    def _native_event(self, payload: dict[str, Any]) -> dict[str, Any]:
+        """Validate the native event before constructing its playback controller."""
+        event = {key: value for key, value in payload.items() if key != "action"}
+        try:
+            _fireplace_module.FireplaceController.validate_event(event)
+        except ValueError as error:
+            error_message = "invalid_fireplace_event"
+            raise self.invalid_input(error_message) from error
+        return self.controller().native_event(event)
+
     def _power_failure(self, outcome: str, error: Exception) -> None:
         """Keep local reconciliation diagnostics from delaying native shutdown."""
         error_class = type(error).__name__

exec
/bin/bash -lc "sed -n '1,330p' scripts/host/ha_host_fireplace.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 succeeded in 0ms:
# Copyright (C) 2026 alex-mextner
"""Fireplace HTTP glue and bounded Kodi shutdown for the host bridge."""

from __future__ import annotations

import importlib.util
import logging
import re
import threading
import time
import urllib.error
import urllib.parse
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable


_LOGGER = logging.getLogger(__name__)
_MUTATION_METHODS = frozenset({"Player.Open", "Player.Stop", "Player.SetRepeat"})
_MUTATION_TIMEOUT_SECONDS = 8.0
_READ_TIMEOUT_SECONDS = 1.0


def _load_host_module(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(
        name, Path(__file__).with_name(name + ".py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_fireplace_module = _load_host_module("ha_kodi_fireplace")
_manifest_module = _load_host_module("ha_kodi_youtube_manifest")
_readiness_module = _load_host_module("ha_kodi_fireplace_readiness")
FireplaceError = _fireplace_module.FireplaceError
RpcNotDispatchedError = _fireplace_module.RpcNotDispatchedError
ManifestError = _manifest_module.ManifestError


class FireplaceEndpoints:
    """Bind existing controller operations to the bridge's native RPC and config."""

    def __init__(
        self,
        rpc: Callable[..., dict[str, Any]],
        config_dir: Path,
        invalid_input: type[Exception],
        *,
        audit: Callable[..., None] | None = None,
    ) -> None:
        """Capture configured host dependencies without starting playback."""
        self._rpc = rpc
        self.config_dir = config_dir
        self.invalid_input = invalid_input
        self._audit = audit
        self._failure_logged_at: dict[tuple[str, str, str], float] = {}
        self._controller = None
        self._media_rpc = None
        self._lock = threading.Lock()
        self._readiness = _readiness_module.NativeListenerReadiness(
            self.rpc,
            config_dir,
            _fireplace_module.atomic_json,
            RpcNotDispatchedError,
            (_fireplace_module.RpcTransportError,),
        )

    def _audit_rpc(
        self,
        method: str,
        outcome: str,
        started: float,
        error: BaseException | None = None,
    ) -> None:
        """Emit bounded, redacted transport diagnostics through the host audit."""
        if self._audit is None:
            return
        error_class = type(error).__name__ if error is not None else "-"
        if method not in _MUTATION_METHODS:
            key = (method, outcome, error_class)
            failure_log_interval = 5.0
            if (
                started - self._failure_logged_at.get(key, float("-inf"))
                < failure_log_interval
            ):
                return
            self._failure_logged_at[key] = started
        self._audit(
            "fireplace_rpc",
            method=method,
            outcome=outcome,
            elapsed=round(time.monotonic() - started, 3),
            error_class=error_class,
        )

    def rpc(self, method: str, params: dict[str, Any], deadline: float) -> Any:
        """Retain bounded transport and classify uncertain acknowledgements."""
        started = time.monotonic()
        remaining = deadline - started
        if remaining <= 0:
            message = "deadline"
            raise _fireplace_module.RpcNotDispatchedError(message)
        call_timeout = (
            _MUTATION_TIMEOUT_SECONDS
            if method in _MUTATION_METHODS
            else _READ_TIMEOUT_SECONDS
        )
        try:
            response = self._rpc(method, params, timeout=min(call_timeout, remaining))
        except urllib.error.HTTPError as exc:
            self._audit_rpc(method, "rejected", started, exc)
            exc.close()
            message = "rpc_rejected"
            raise FireplaceError(message) from exc
        except OSError as exc:
            self._audit_rpc(method, "transport_unconfirmed", started, exc)
            message = "rpc_transport_unconfirmed"
            raise _fireplace_module.RpcTransportError(message) from exc
        body = response.get("body")
        if (
            not response.get("ok")
            or not isinstance(body, dict)
            or "error" in body
            or "result" not in body
        ):
            self._audit_rpc(method, "rejected", started)
            message = "rpc_unavailable"
            raise FireplaceError(message)
        if method in _MUTATION_METHODS:
            self._audit_rpc(method, "acknowledged", started)
        return body["result"]

    def bind_media_rpc(self, dispatch: Callable[..., Any]) -> None:
        """Bind the shared intent arbiter before recovery can construct a lease."""
        if not callable(dispatch):
            error_message = "invalid_media_dispatch"
            raise TypeError(error_message)
        with self._lock:
            if self._controller is not None:
                error_message = "fireplace_controller_already_created"
                raise RuntimeError(error_message)
            self._media_rpc = dispatch

    def _controller_rpc(
        self, method: str, params: dict[str, Any], deadline: float
    ) -> Any:
        """Route owned operations through admission while rpc stays raw transport."""
        return (self._media_rpc or self.rpc)(method, params, deadline)

    def controller(self) -> Any:
        """Create the existing shared controller once under its lock."""
        with self._lock:
            if self._controller is None:
                self._controller = _fireplace_module.FireplaceController(
                    self._controller_rpc,
                    self.config_dir / "fireplace-owner.json",
                    before_open=self._readiness.prepare,
                )
                self._controller.start_monitor()
            return self._controller

    def _validate_request(self, payload: dict[str, Any]) -> None:
        """Validate a correlated command without constructing the controller."""
        if set(payload) - {"action", "request_id"} or (
            "request_id" in payload
            and (
                not isinstance(payload["request_id"], str)
                or re.fullmatch(r"[A-Za-z0-9_.:+-]{1,96}", payload["request_id"])
                is None
            )
        ):
            error_message = "invalid_fireplace_action"
            raise self.invalid_input(error_message)

    def _validate_preference(self, payload: dict[str, Any]) -> None:
        """Validate the bounded catalog selector for a persistent preference."""
        source_id = payload.get("source_id")
        if set(payload) - {"action", "source_id"} or (
            source_id is not None
            and (
                not isinstance(source_id, str)
                or re.fullmatch(r"[A-Za-z0-9_-]{1,64}", source_id) is None
            )
        ):
            error_message = "invalid_fireplace_action"
            raise self.invalid_input(error_message)

    def command(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate fixed actions before constructing any playback controller."""
        if not isinstance(payload, dict) or not isinstance(payload.get("action"), str):
            error_message = "invalid_fireplace_action"
            raise self.invalid_input(error_message)
        action = payload["action"]
        if action == "listener_ready":
            try:
                accepted = self._readiness.acknowledge(payload)
            except ValueError as error:
                error_message = "invalid_listener_readiness"
                raise self.invalid_input(error_message) from error
            return {"accepted": accepted}
        if action in {"start", "next", "preflight"}:
            self._validate_request(payload)
            controller = self.controller()
            return getattr(controller, action)(payload.get("request_id"))
        if action == "stop" and set(payload) == {"action"}:
            return self.controller().stop()
        if action in {"favorite", "exclude", "normal"}:
            self._validate_preference(payload)
            return self.controller().preference(payload.get("source_id"), action)
        if action == "event":
            return self._native_event(payload)
        error_message = "invalid_fireplace_action"
        raise self.invalid_input(error_message)

    def _native_event(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate the native event before constructing its playback controller."""
        event = {key: value for key, value in payload.items() if key != "action"}
        try:
            _fireplace_module.FireplaceController.validate_event(event)
        except ValueError as error:
            error_message = "invalid_fireplace_event"
            raise self.invalid_input(error_message) from error
        return self.controller().native_event(event)

    def _power_failure(self, outcome: str, error: Exception) -> None:
        """Keep local reconciliation diagnostics from delaying native shutdown."""
        error_class = type(error).__name__
        _LOGGER.warning("Fireplace power %s (%s)", outcome, error_class)
        if self._audit is not None:
            try:
                self._audit(
                    "fireplace_power_stop", outcome=outcome, error_class=error_class
                )
            except Exception as audit_error:  # noqa: BLE001 - diagnostics cannot block power-off.
                _LOGGER.warning(
                    "Fireplace power audit unavailable (%s)", type(audit_error).__name__
                )

    def cancel_for_power(self) -> int | None:
        """Return a local fence token without delaying native power-off on failure."""
        if self._controller is not None:
            try:
                return self._controller.fence_for_power()
            except Exception as exc:  # noqa: BLE001 - native power-off must continue.
                self._power_failure("fence_unavailable", exc)
        return None

    def confirm_power_stopped(self, sequence: int | None) -> None:
        """Settle only the matching, externally confirmed native unit shutdown."""
        if self._controller is not None and sequence is not None:
            try:
                self._controller.confirm_power_stopped(sequence)
            except Exception as exc:  # noqa: BLE001 - native power-off already completed.
                self._power_failure("settlement_unavailable", exc)

    def stop(
        self,
        run: Callable[..., Any],
        running: Callable[[], bool],
        quit_rpc: Callable[[], dict[str, Any]],
        unit: str,
    ) -> dict[str, Any]:
        """Fence delayed media and settle only this confirmed native Kodi shutdown."""
        fence = self.cancel_for_power()
        result = stop_kodi(run, running, quit_rpc, unit)
        if result.get("kodi") in {"stopped", "not_running"}:
            self.confirm_power_stopped(fence)
        return result

    def status(self) -> dict[str, Any]:
        """Return the published snapshot and wake reconciliation asynchronously."""
        controller = self.controller()
        controller.request_observation()
        return controller.status()

    def manifest(self, query: dict[str, list[str]]) -> bytes:
        """Read only the currently authorized manifest generation."""
        return _manifest_module.read_manifest(self.config_dir / "youtube", query)

    def failure_status(self) -> dict[str, Any]:
        """Return existing ownership evidence without creating a controller."""
        return (
            self._controller.status()
            if self._controller is not None
            else {"state": "error"}
        )

    def recover(self, audit: Callable[..., None]) -> None:
        """Contain a corrupt receipt while retaining sanitized startup diagnostics."""
        try:
            self.controller().start_monitor()
        except Exception as exc:  # noqa: BLE001 - other host routes must remain available.
            audit(
                "fireplace_recovery",
                outcome="unavailable",
                error_class=type(exc).__name__,
            )

    def close(self) -> None:
        """Release monitor resources without inventing a user playback stop."""
        if self._controller is not None:
            self._controller.close()


class RouteResponse:
    """Dispatch after outer authorization and return status for outer auditing."""

    def __init__(
        self,
        body_routes: set[tuple[str, str]],
        query_routes: set[tuple[str, str]],
        fireplace: FireplaceEndpoints,
    ) -> None:
        """Retain the registered routes and the matching fireplace endpoint."""
        self.body_routes = body_routes
        self.query_routes = query_routes
        self.fireplace = fireplace

    def send(
        self,
        handler: Any,
        route_key: tuple[str, str],
        route: Callable[..., Any],
        query: str,
    ) -> tuple[int, str | None]:
        """Keep manifest bytes and fireplace errors inside their existing contract."""
        try:

exec
/bin/bash -lc "sed -n '330,460p' scripts/host/ha_host_fireplace.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
exec
/bin/bash -lc "git status --short; rg --files tests | rg 'fireplace|host_actions'; rg -n '"'^    def validate_event|''^    def native_event'"' scripts/host/ha_kodi_fireplace.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
exec
/bin/bash -lc "rg -n 'validate_event|def native_event|_native_event|invalid_fireplace_event|fireplace.command|/fireplace|compare_digest' scripts/host tests --glob '*.py'" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 succeeded in 0ms:
scripts/host/ha_kodi_fireplace_events.py:68:    def validate_event(value: dict[str, Any]) -> None:
scripts/host/ha_kodi_fireplace_events.py:99:            error_message = "invalid_fireplace_event"
scripts/host/ha_kodi_fireplace_events.py:123:    def native_event(self, event: dict[str, Any]) -> dict[str, Any]:
scripts/host/ha_kodi_fireplace_events.py:125:        self.validate_event(event)
scripts/host/ha_host_fireplace.py:214:            return self._native_event(payload)
scripts/host/ha_host_fireplace.py:218:    def _native_event(self, payload: dict[str, Any]) -> dict[str, Any]:
scripts/host/ha_host_fireplace.py:222:            _fireplace_module.FireplaceController.validate_event(event)
scripts/host/ha_host_fireplace.py:224:            error_message = "invalid_fireplace_event"
scripts/host/ha_kodi_youtube_manifest.py:88:        or not hmac.compare_digest(hashlib.sha256(payload).hexdigest(), expected)
scripts/host/ha_youtube_cast_bridge.py:404:            ("POST", "/kodi/fireplace"): binding.fireplace,
scripts/host/ha_host_media_intent.py:2:"""Coordinate explicit phone/fireplace intent without taking ownership from a title."""
scripts/host/ha_host_media_intent.py:636:        """Fence phone preparation before a new normal fireplace command."""
scripts/host/ha_host_media_intent.py:961:    def native_event(self, event: dict[str, Any], deadline: float) -> None:
scripts/host/ha_host_http.py:129:            return hmac.compare_digest(supplied, self.token)
scripts/host/ha_kodi_fireplace.py:28:MEDIA_PATH = Path("/home/ultra/KodiLibrary/Ambience/fireplace-fastily-1080p.webm")
scripts/host/ha-host-actions.py:591:        or not hmac.compare_digest(previous[0], _kodi_text_fingerprint(before))
scripts/host/ha-host-actions.py:2258:    ("GET", "/kodi/fireplace"): kodi_fireplace_status,
scripts/host/ha-host-actions.py:2259:    ("POST", "/kodi/fireplace"): kodi_fireplace,
scripts/host/ha-host-actions.py:2289:    ("POST", "/kodi/fireplace"),
tests/test_vacuum_voice_ha.py:252:    async def test_flat_native_event_confirms_owned_start(self) -> None:
tests/test_vacuum_voice_ha.py:1061:    async def test_mode_less_native_event_uses_verified_wet_mode_without_hiding_mismatch(
tests/ekf_appliances/test_host_publication_contract.py:258:                "'/kodi/fireplace', '/kodi/youtube/manifest'}})))"
tests/ekf_appliances/test_host_publication_contract.py:272:                    "/kodi/fireplace",
scripts/host/kodi/service.ha.fireplace/service.py:253:                    "/kodi/fireplace",
tests/fireplace_media/test_discover_fireplace_media.py:466:                        "ref": "refs/heads/automation/fireplace-candidates",
tests/fireplace_media/test_discover_fireplace_media.py:471:        if endpoint.startswith("contents/fireplace-candidates.json"):
tests/fireplace_media/test_discover_fireplace_media.py:534:                    "branch": "automation/fireplace-candidates",
tests/fireplace_media/test_discover_fireplace_media.py:656:            (folder / "queue/fireplace-candidates.json").write_text(json.dumps(result))
tests/fireplace_media/test_discover_fireplace_media.py:695:            (folder / "queue/fireplace-candidates.json").write_text(json.dumps(result))
tests/kodi_fireplace/test_owned_playback.py:530:        handler.path = "/kodi/fireplace"
tests/kodi_fireplace/test_phone_cast_backend.py:383:    def test_absent_player_is_not_natural_end_without_native_event(self) -> None:
tests/kodi_fireplace/test_phone_bundle_import.py:47:                ("POST", "/kodi/fireplace"),
tests/kodi_fireplace/test_phone_bridge.py:66:            "ROUTES": {("POST", "/kodi/fireplace"): self.legacy},
tests/kodi_fireplace/test_phone_bridge.py:67:            "BODY_ROUTES": {("POST", "/kodi/fireplace")},
tests/kodi_fireplace/test_phone_bridge.py:96:        self.host["ROUTES"][("POST", "/kodi/fireplace")]({"action": "start"})
tests/kodi_fireplace/test_user_selected_catalog.py:190:                ROOT / "docs/fireplace-media/2026-11-29/reference-dispositions.json"
tests/kodi_fireplace/test_native_events_addon.py:134:            self.assertEqual(request.args, ("POST", "/kodi/fireplace"))
tests/kodi_fireplace/test_phone_real_fireplace.py:129:    def native_event(self, controller, kind: str) -> dict[str, Any]:
tests/kodi_fireplace/test_listener_readiness.py:15:import test_native_events_addon as native

 succeeded in 0ms:
        try:
            if route_key in self.body_routes:
                result = route(handler.read_json_body())
            elif route_key in self.query_routes:
                result = route(urllib.parse.parse_qs(query))
            else:
                result = route()
            if route_key == ("GET", "/kodi/youtube/manifest"):
                handler.send_response(200)
                handler.send_header("Content-Type", "application/dash+xml")
                handler.send_header("Content-Length", str(len(result)))
                handler.send_header("Cache-Control", "no-store")
                handler.end_headers()
                handler.wfile.write(result)
            else:
                handler.send_json(200, {"ok": True, **result})
        except ManifestError as exc:
            handler.send_json(404, {"ok": False, "error": str(exc)})
            return 404, type(exc).__name__
        except FireplaceError as exc:
            handler.send_json(
                503, {**self.fireplace.failure_status(), "ok": False, "error": str(exc)}
            )
            return 503, type(exc).__name__
        return 200, None


def _kodi_active_state(run: Callable[..., Any], unit: str) -> str:
    """Read the unit phase before cancelling an unfinished start."""
    proc = run(
        ["systemctl", "show", unit, "--property=ActiveState", "--value"],
        timeout=3,
    )
    state = proc.stdout.strip()
    if proc.returncode != 0 or not state:
        error_message = "Kodi unit state could not be read"
        raise RuntimeError(error_message)
    return state


def stop_kodi(
    run: Callable[..., Any],
    running: Callable[[], bool],
    quit_rpc: Callable[[], dict[str, Any]],
    unit: str,
) -> dict[str, Any]:
    """Request graceful shutdown before the bounded unit-stop fallback."""
    if not running():
        state = _kodi_active_state(run, unit)
        if state == "activating":
            stop = run(["sudo", "-n", "systemctl", "stop", unit], timeout=20)
            return {
                "kodi": (
                    "stopped"
                    if _kodi_active_state(run, unit) in {"inactive", "failed"}
                    else "stop_requested"
                ),
                "method": "systemctl_stop",
                "jsonrpc": None,
                "systemctl_returncode": stop.returncode,
            }
        if state not in {"active", "reloading"}:
            return {"kodi": "not_running"}

    rpc_result = quit_rpc()
    # Kodi needs a few seconds to shut down on this board; killing the unit mid-shutdown
    # also
    # kills its virtual X server and Kodi then dies with an X IO error (unit left
    # "failed").
    deadline = time.monotonic() + 8
    while running() and time.monotonic() < deadline:
        time.sleep(0.5)
    if not running():
        return {"kodi": "stopped", "method": "jsonrpc", "jsonrpc": rpc_result}

    stop = run(["sudo", "-n", "systemctl", "stop", unit], timeout=20)
    return {
        "kodi": "stopped" if not running() else "stop_requested",
        "method": "systemctl_stop",
        "jsonrpc": rpc_result,
        "systemctl_returncode": stop.returncode,
    }

 exited 1 in 0ms:
A  docs/fireplace-media/2026-12-06/display-mode-repair.json
A  docs/fireplace-media/2026-12-06/youtube-reference-metadata.json
A  docs/kodi-display-and-native-readiness.md
M  docs/living-room-fireplace.md
M  packages/living_room_fireplace.yaml
M  scripts/ci/phone_runtime_artifact.py
M  scripts/host/ha_host_bundle.py
MM scripts/host/ha_host_fireplace.py
M  scripts/host/ha_kodi_fireplace.py
M  scripts/host/ha_kodi_fireplace_policy.py
A  scripts/host/ha_kodi_fireplace_readiness.py
M  scripts/host/ha_kodi_fireplace_rotation.py
M  scripts/host/kodi/service.ha.fireplace/addon.xml
M  scripts/host/kodi/service.ha.fireplace/service.py
M  scripts/host/kodi_fireplaces.json
M  tests/ekf_appliances/test_host_publication_contract.py
A  tests/kodi_fireplace/test_listener_readiness.py
M  tests/kodi_fireplace/test_native_events_addon.py
M  tests/kodi_fireplace/test_phone_native_boundaries.py
M  tests/kodi_fireplace/test_preparation_budget.py
A  tests/kodi_fireplace/test_readiness_legacy_lease.py
A  tests/kodi_fireplace/test_user_selected_catalog.py
M  tests/kodi_fireplace_ha/test_living_room_fireplace.py
tests/kodi_fireplace/test_phone_native_backend.py
tests/kodi_fireplace/source_fixtures.py
tests/kodi_fireplace/test_phone_cast_host.py
tests/kodi_fireplace/test_phone_review_regressions.py
tests/kodi_fireplace/test_airplay_coordinator.py
tests/kodi_fireplace_ha/test_phone_power_contract.py
tests/kodi_fireplace/test_natural_advance.py
tests/kodi_fireplace/test_media_intent_seam.py
tests/kodi_fireplace/test_airplay_bridge.py
tests/kodi_fireplace/test_local_asset_attestation.py
tests/kodi_fireplace/test_startup_read_reconciliation.py
tests/kodi_fireplace/test_fireplace_progress_budget.py
tests/kodi_fireplace/test_phone_cast_adapter.py
tests/kodi_fireplace/test_phone_native_lifecycle.py
tests/kodi_fireplace/test_late_fireplace_promotion.py
tests/kodi_fireplace/test_phone_isolated_dependency.py
tests/kodi_fireplace/test_phone_cast_prepare.py
tests/kodi_fireplace/test_phone_cast_backend.py
tests/kodi_fireplace/test_review_closeout.py
tests/kodi_fireplace/test_phone_real_fireplace.py
tests/kodi_fireplace/test_ci_receipt.py
tests/kodi_fireplace/test_startup_cancellation.py
tests/fireplace_media/test_fireplace_media_pagination.py
tests/fireplace_media/test_fireplace_media_receipts.py
tests/fireplace_media/test_fireplace_media_audit.py
tests/fireplace_media/__init__.py
tests/fireplace_media/test_discover_fireplace_media.py
tests/fireplace_media/test_confirm_fireplace_pairs.py
tests/kodi_fireplace_ha/test_living_room_fireplace.py
tests/kodi_fireplace_ha/__init__.py
tests/kodi_fireplace/test_phone_artifact_gate.py
tests/kodi_fireplace/test_native_events_addon.py
tests/kodi_fireplace/test_listener_readiness.py
tests/kodi_fireplace/test_native_startup_budget.py
tests/kodi_fireplace/test_preparation_budget.py
tests/kodi_fireplace/test_readiness_legacy_lease.py
tests/kodi_fireplace/test_phone_bundle_import.py
tests/kodi_fireplace/test_phone_bridge.py
tests/kodi_fireplace/test_rotation.py
tests/kodi_fireplace/test_restoration_return.py
tests/kodi_fireplace/test_source_admission.py
tests/kodi_fireplace/test_phone_http.py
tests/kodi_fireplace/test_native_start_reconciliation.py
tests/kodi_fireplace/test_user_selected_catalog.py
tests/kodi_fireplace/test_phone_pairing_ui.py
tests/kodi_fireplace/phone_endpoint_fixture.py
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py
tests/kodi_fireplace/test_upstream_dash_contract.py
tests/kodi_fireplace/test_phone_bridge_client.py
tests/kodi_fireplace/test_youtube_adapter.py
tests/kodi_fireplace/test_phone_native_events.py
tests/kodi_fireplace/test_phone_cast_upstream.py
tests/kodi_fireplace/test_phone_coordinator.py
tests/kodi_fireplace/test_native_repeat_proof_retry.py
tests/kodi_fireplace/test_preflight_launch_thread.py
tests/kodi_fireplace/test_smarttube_provider.py
tests/kodi_fireplace/test_owned_recovery.py
tests/kodi_fireplace/test_rotation_recovery.py
tests/kodi_fireplace/test_resolver_process.py
tests/kodi_fireplace/test_phone_native_boundaries.py
tests/kodi_fireplace/test_phone_completed_review.py
tests/kodi_fireplace/test_phone_isolated_runtime.py
tests/kodi_fireplace/test_phone_final_boundaries.py
tests/kodi_fireplace/phone_installation_fixture.py
tests/kodi_fireplace/test_kodi_prestart.py
tests/kodi_fireplace/test_phone_cast.py
tests/kodi_fireplace/test_owned_playback.py
tests/kodi_fireplace/test_repeat_mutation_budget.py
tests/kodi_fireplace/test_phone_power.py
tests/kodi_fireplace/__init__.py
tests/kodi_fireplace/test_phone_fireplace_seam.py
tests/kodi_fireplace/test_runtime_review.py
tests/kodi_fireplace/test_bridge_dnsmasq_preservation.py
tests/kodi_fireplace/test_stall_recovery.py
tests/kodi_fireplace/test_rotation_stop_boundaries.py
tests/kodi_fireplace/test_youtube_resolver.py
tests/kodi_fireplace/test_manifest_http.py

exec
/bin/bash -lc "sed -n '1,240p' scripts/host/ha_kodi_fireplace_events.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
exec
/bin/bash -lc "sed -n '90,240p' scripts/host/ha_host_http.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
exec
/bin/bash -lc "rg -n 'invalid|event|controller' tests/kodi_fireplace/test_owned_playback.py tests/kodi_fireplace/test_native_events_addon.py tests/kodi_fireplace/test_phone_native_boundaries.py; sed -n '1,160p' scripts/host/ha_kodi_fireplace.py; rg -n 'def kodi_fireplace|FireplaceEndpoints|fireplace_endpoints' scripts/host/ha-host-actions.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 succeeded in 0ms:
"""Native lifecycle and bounded recovery for a durable fireplace controller."""

from __future__ import annotations

import json
import logging
import math
import queue
import re
import threading
import time
from contextlib import suppress
from typing import Any
from uuid import uuid4

REQUEST_ID = re.compile(r"[A-Za-z0-9_.:+-]{1,96}\Z")
HASH = re.compile(r"[a-f0-9]{64}\Z")
NATIVE_EVENTS = {
    "started",
    "ended",
    "stopped",
    "paused",
    "resumed",
    "seek",
    "speed",
    "failed",
    "replaced",
}
MANUAL_EVENTS = {"stopped", "speed", "replaced"}
CONTROL_EVENTS = MANUAL_EVENTS | {"paused", "resumed", "seek"}
EVENT_MAX_AGE = 120.0
EVENT_FUTURE_TOLERANCE = 5.0
MAX_AUTOMATIC_RECOVERIES = 2
MAX_EVENT_IDS = 128
ACTIVE_PROGRESS_CHECK_SECONDS = 30.0
STALL_CONFIRMATION_SECONDS = 30.0
MIN_PROGRESS_SECONDS = 0.25
PENDING_OBSERVATION_INTERVAL = 1.0
PENDING_OBSERVATION_WINDOW = 30.0
_LOGGER = logging.getLogger(__name__)


def seconds(value: dict[str, Any]) -> float:
    """Convert a validated Kodi playback clock to elapsed seconds."""
    parts = [
        value.get(key, 0) for key in ("hours", "minutes", "seconds", "milliseconds")
    ]
    if any(type(part) not in {int, float} or part < 0 for part in parts):
        error_message = "invalid_playback_time"
        raise ValueError(error_message)
    return parts[0] * 3600 + parts[1] * 60 + parts[2] + parts[3] / 1000


class FireplaceEvents:
    """Keep callback scheduling separate from source selection and native ownership."""

    def _reset_automation_after_restart(self) -> None:
        # A restart cannot reconstruct unseen user controls. Only a fresh native
        # started event in this process may arm automatic advancement.
        if self._active is not None:
            self._active["autoplay_armed"] = False
            self._active["native_start_pending"] = False
        for identity in (self._active, self._pending):
            if identity is not None:
                identity.pop("deferred_started", None)

    @staticmethod
    def validate_event(value: dict[str, Any]) -> None:
        """Accept fixed native lifecycle evidence, never URLs or arbitrary RPC."""
        if (
            not isinstance(value, dict)
            or set(value)
            != {
                "event",
                "event_id",
                "attempt_id",
                "file_hash",
                "occurred_at",
                "duration_seconds",
            }
            or not isinstance(value.get("event"), str)
            or value["event"] not in NATIVE_EVENTS
            or any(
                not isinstance(value.get(key), str)
                for key in ("event_id", "attempt_id", "file_hash")
            )
            or not REQUEST_ID.fullmatch(str(value.get("event_id", "")))
            or not REQUEST_ID.fullmatch(str(value.get("attempt_id", "")))
            or not HASH.fullmatch(str(value.get("file_hash", "")))
            or type(value.get("occurred_at")) not in {int, float}
            or not math.isfinite(value["occurred_at"])
            or not -EVENT_FUTURE_TOLERANCE
            <= time.time() - value["occurred_at"]
            <= EVENT_MAX_AGE
            or type(value.get("duration_seconds")) not in {int, float}
            or not math.isfinite(value["duration_seconds"])
            or value["duration_seconds"] < 0
        ):
            error_message = "invalid_fireplace_event"
            raise ValueError(error_message)

    def _event_identity(self, event: dict[str, Any]) -> dict[str, Any] | None:
        identities = [self._active, self._pending, self._advancing_from]
        if self._ended_identity is not None:
            identity, sequence, stamp = self._ended_identity
            if (
                sequence == self._intent_seq
                and time.monotonic() - stamp <= EVENT_MAX_AGE
            ):
                identities.append(identity)
        return next(
            (
                identity
                for identity in identities
                if identity is not None
                and identity.get("attempt_id") == event["attempt_id"]
                and event["file_hash"]
                in {identity.get("file_hash"), identity.get("open_hash")}
            ),
            None,
        )

    def native_event(self, event: dict[str, Any]) -> dict[str, Any]:
        """Queue a native callback without blocking Kodi on source preparation."""
        self.validate_event(event)
        with self._cancel_lock:
            identity = self._event_identity(event)
            if identity is None:
                return {"accepted": False}
            if event["event"] in {
                "stopped",
                "replaced",
            } and self._stopping_identity == (identity, self._intent_seq):
                return {"accepted": True}
            # Player.Open replaces the old player. Its retirement callback belongs
            # to that dispatched replacement, never to the new pending lease.
            if (
                event["event"] in {"stopped", "replaced"}
                and self._opening
                and (
                    identity is self._advancing_from
                    or (
                        identity is self._active
                        and self._pending is not None
                        and self._pending["attempt_id"] != identity["attempt_id"]
                    )
                )
            ):
                return {"accepted": True}
            if event["event"] in CONTROL_EVENTS:
                if event["occurred_at"] < identity.get("latest_control_at", 0):
                    return {"accepted": False}
                self._manual_epoch += 1
                # Manual control during preparation wins before the next Open.
                self._fence_preparation_control(identity, event["event"])
        try:
            self._events.put_nowait(dict(event))
        except queue.Full as error:
            # Lost lifecycle evidence must disable automation, never guess EOF.
            self._manual_epoch += 1
            error_message = "event_queue_full"
            raise self.Error(error_message) from error
        self._wake.set()
        if not self._launch_admitted:
            self.start_monitor()
        return {"accepted": True}

    def _fence_preparation_control(self, identity: dict[str, Any], kind: str) -> None:
        if not self._launching or self._opening:
            return
        if identity is self._advancing_from and kind not in MANUAL_EVENTS:
            self._recovery_control = self._intent_seq, self._manual_epoch
        self._cancelled.set()
        self._write_generation(str(uuid4()))

    def _cancel_watchdog(self, *, reset_sample: bool = True) -> None:
        if self._watchdog is not None:
            self._watchdog.cancel()
        self._watchdog = self._watchdog_token = None
        if reset_sample:
            self._watchdog_sample = None

    def _watchdog_allowed(self, identity: dict[str, Any]) -> bool:
        return (
            identity is self._active
            and identity.get("autoplay_armed")
            and not identity.get("autoplay_paused")
            and not identity.get("manual_intervened")
            and self._event_generation_current(identity)
        )

    def _schedule_watchdog(
        self,
        identity: dict[str, Any],
        delay: float = ACTIVE_PROGRESS_CHECK_SECONDS,
    ) -> None:
        self._cancel_watchdog(reset_sample=False)
        if not self._auto_monitor or not self._watchdog_allowed(identity):
            return
        self._watchdog_token = uuid4().hex
        event = {
            "event": "watchdog",
            "attempt_id": identity["attempt_id"],
            "file_hash": identity["file_hash"],
            "event_id": uuid4().hex,
            "watchdog_token": self._watchdog_token,
            "intent_seq": self._intent_seq,
            "manual_epoch": self._manual_epoch,
        }

        def wake() -> None:
            if not self._watchdog_current(identity, event):
                return
            with suppress(queue.Full):
                self._events.put_nowait(event)
                self._wake.set()
                self.start_monitor()

        # One sparse timer exists only for an armed, unpaused, exact owned video.
        self._watchdog = threading.Timer(max(1.0, delay), wake)
        self._watchdog.daemon = True
        self._watchdog.start()

    def _event_generation_current(self, identity: dict[str, Any]) -> bool:
        try:
            generation = json.loads(self._generation.read_text())
        except (OSError, ValueError):
            return False
        return (
            generation.get("request_id") == identity.get("attempt_id")
            and generation.get("cancelled") is False
            and not self._cancelled.is_set()
            and not self._stop_requested
            and not self._closing.is_set()
        )

    def _settle_event_end(
        self,
        identity: dict[str, Any],
        *,

 succeeded in 0ms:
    route_key: tuple[str, str],
    route: Any,
    query: str,
) -> tuple[int, str | None]:
    """Preserve core route responses and bound only the new media protocols."""
    response = host.get("_route_response")
    if response is not None and not route_key[1].startswith(
        ("/kodi/cast", "/kodi/airplay")
    ):
        return response.send(handler, route_key, route, query)
    if route_key in CAST_BODY_ROUTES:
        result = route(handler.read_cast_body())
    elif route_key in host["BODY_ROUTES"]:
        result = route(handler.read_json_body())
    elif route_key in host["QUERY_ROUTES"]:
        result = route(urllib.parse.parse_qs(query))
    else:
        result = route()
    _send_result(handler, route_key, result)
    return 200, None


def make_handler(host: dict[str, Any]) -> type[BaseHTTPRequestHandler]:
    """Bind the existing route namespace without freezing its injectable callbacks."""

    class Handler(BaseHTTPRequestHandler):
        """Serve the existing authenticated routes with sanitized audit records."""

        token = host["read_secret"](host["TOKEN_FILE"])

        def log_message(self, fmt: str, *args: Any) -> None:
            """Log the safe established request fields, even for malformed HTTP."""
            _log_request(self, fmt, args)

        def authorized(self) -> bool:
            """Compare the supplied host token with the configured credential."""
            supplied = self.headers.get("X-HA-Host-Token", "")
            if not self.token:
                return False
            return hmac.compare_digest(supplied, self.token)

        def send_json(self, status: int, payload: dict[str, Any]) -> None:
            """Write the unchanged UTF-8 JSON envelope."""
            body = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode(
                "utf-8"
            )
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def read_json_body(self) -> dict[str, Any]:
            """Decode the existing optional object and preserve its error contract."""
            length = int(self.headers.get("Content-Length", "0") or "0")
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            if not raw:
                return {}
            parsed = json.loads(raw.decode("utf-8"))
            if not isinstance(parsed, dict):
                error_message = "JSON body must be an object"
                # Existing wire contract reports this ValueError as HTTP 500.
                raise ValueError(error_message)  # noqa: TRY004
            return parsed

        def read_cast_body(self) -> dict[str, Any]:
            """Read the bounded phone-only body contract."""
            return _read_cast_body(self, host["CastRejected"])

        def dispatch(
            self, route_key: tuple[str, str], route: Any, query: str
        ) -> tuple[int, str | None]:
            """Dispatch through the established or bounded phone response path."""
            return _dispatch(self, host, route_key, route, query)

        def handle_route(self) -> None:
            """Authorize, dispatch and audit with the established error statuses."""
            started = time.monotonic()
            url = urllib.parse.urlsplit(self.path)
            route_key = (self.command, url.path)
            route = host["ROUTES"].get(route_key)
            label = url.path if route is not None else "unknown"
            status, error_class = 500, None
            try:
                if route is None:
                    status = 404
                    self.send_json(status, {"ok": False, "error": "not_found"})
                    return
                if not self.authorized():
                    status = 403
                    self.send_json(status, {"ok": False, "error": "forbidden"})
                    return
                status = 200
                status, error_class = self.dispatch(route_key, route, url.query)
            except host.get("CastRejected", ()) as exc:
                status, error_class = 409, type(exc).__name__
                self.send_json(status, {"ok": False, "protocol": 1, "error": str(exc)})
            except host["ManifestError"] as exc:
                status, error_class = 404, type(exc).__name__
                self.send_json(status, {"ok": False, "error": str(exc)})
            except host["FireplaceError"] as exc:
                status, error_class = 503, type(exc).__name__
                endpoints = host.get("_fireplace_endpoints")
                proof = (
                    endpoints.failure_status()
                    if endpoints is not None
                    else {"state": "error"}
                )
                self.send_json(status, {**proof, "ok": False, "error": str(exc)})
            except host["KeyboardFailure"] as exc:
                status = 422 if exc.code == "invalid_input" else 409
                error_class = type(exc).__name__
                self.send_json(status, {"ok": False, "error": exc.code})
            except host["InvalidInput"] as exc:
                status, error_class = 400, type(exc).__name__
                self.send_json(status, {"ok": False, "error": str(exc)})
            except Exception as exc:  # noqa: BLE001 - sanitize new phone failures; retain legacy envelope.
                error_class = type(exc).__name__
                status, payload = _unexpected_payload(url.path, exc)
                self.send_json(status, payload)
            finally:
                host["_audit"](
                    "request",
                    route=label,
                    method=self.command,
                    status=status,
                    error_class=error_class,
                    elapsed_ms=round((time.monotonic() - started) * 1000),
                )

        def do_GET(self) -> None:
            """Dispatch the existing GET routes."""
            self.handle_route()

        def do_POST(self) -> None:
            """Dispatch the existing POST routes."""
            self.handle_route()

    return Handler

 succeeded in 0ms:
tests/kodi_fireplace/test_phone_native_boundaries.py:52:        fixture.current_controller = None
tests/kodi_fireplace/test_phone_native_boundaries.py:65:        controller = fixture.fireplace()
tests/kodi_fireplace/test_phone_native_boundaries.py:69:        controller.stop()
tests/kodi_fireplace/test_phone_native_boundaries.py:200:    def test_invalid_config_start_still_prunes_old_owned_logs(self) -> None:
tests/kodi_fireplace/test_phone_native_boundaries.py:251:                    {"http_proxy": "http://untrusted.invalid:8128", "no_proxy": ""},
tests/kodi_fireplace/test_phone_native_boundaries.py:306:            "ha_kodi_fireplace_events.py",
tests/kodi_fireplace/test_native_events_addon.py:84:        self.assertEqual([event["event"] for event in self.sent], ["started", "ended"])
tests/kodi_fireplace/test_native_events_addon.py:86:            [event["attempt_id"] for event in self.sent], ["attempt-a", "attempt-a"]
tests/kodi_fireplace/test_native_events_addon.py:102:            [event["event"] for event in self.sent], ["started", "replaced"]
tests/kodi_fireplace/test_native_events_addon.py:111:            [event["event"] for event in self.sent], ["started", "paused", "stopped"]
tests/kodi_fireplace/test_native_events_addon.py:120:            [event["event"] for event in self.sent],
tests/kodi_fireplace/test_native_events_addon.py:135:            self.assertEqual(json.loads(request.kwargs["body"])["event"], "started")
tests/kodi_fireplace/test_native_events_addon.py:148:        self.assertEqual([event["event"] for event in self.sent], ["started", "ended"])
tests/kodi_fireplace/test_native_events_addon.py:149:        self.assertEqual({event["attempt_id"] for event in self.sent}, {"attempt-a"})
tests/kodi_fireplace/test_native_events_addon.py:171:            [event["event"] for event in self.sent], ["started", "replaced"]
tests/kodi_fireplace/test_native_events_addon.py:206:        self.assertNotIn("event", self.sent[0])
tests/kodi_fireplace/test_native_events_addon.py:237:    """Connect real addon callbacks to the real controller and durable arm state."""
tests/kodi_fireplace/test_native_events_addon.py:244:        controller = self.multi()
tests/kodi_fireplace/test_native_events_addon.py:245:        controller.start("human-command")
tests/kodi_fireplace/test_native_events_addon.py:249:        def deliver(event) -> None:
tests/kodi_fireplace/test_native_events_addon.py:250:            delivered.append(event["event"])
tests/kodi_fireplace/test_native_events_addon.py:251:            controller.native_event(event)
tests/kodi_fireplace/test_native_events_addon.py:252:            controller._drain_events()
tests/kodi_fireplace/test_native_events_addon.py:257:        durable = json.loads(controller._state_path.read_text())
tests/kodi_fireplace/test_native_events_addon.py:266:        self.assertEqual(controller.status()["source_id"], "local-1")
tests/kodi_fireplace/test_owned_playback.py:1:"""Bounded fireplace repeat ownership against the real host controller."""
tests/kodi_fireplace/test_owned_playback.py:123:        self.assertTrue(MODULE.exists(), "Fixed fireplace repeat controller is missing")
tests/kodi_fireplace/test_owned_playback.py:134:        self.controllers = []
tests/kodi_fireplace/test_owned_playback.py:135:        self.controller = self.create()
tests/kodi_fireplace/test_owned_playback.py:138:        controller = self.module.OwnedPlayback(
tests/kodi_fireplace/test_owned_playback.py:147:        self.controllers.append(controller)
tests/kodi_fireplace/test_owned_playback.py:148:        return controller
tests/kodi_fireplace/test_owned_playback.py:151:        for controller in getattr(self, "controllers", []):
tests/kodi_fireplace/test_owned_playback.py:152:            controller.close()
tests/kodi_fireplace/test_owned_playback.py:159:        proof = self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:175:            self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:177:            self.assertEqual(self.controller.start()["state"], "playing")
tests/kodi_fireplace/test_owned_playback.py:181:            self.controller.observe()
tests/kodi_fireplace/test_owned_playback.py:183:            self.controller.observe()
tests/kodi_fireplace/test_owned_playback.py:187:    def test_store_failure_prevents_any_repeat_mutation(self) -> None:
tests/kodi_fireplace/test_owned_playback.py:190:                self.controller, "_persist", side_effect=OSError("disk failure")
tests/kodi_fireplace/test_owned_playback.py:194:            self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:197:        self.assertFalse(self.controller.status()["owned"])
tests/kodi_fireplace/test_owned_playback.py:202:        self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:205:        proof = self.controller.observe()
tests/kodi_fireplace/test_owned_playback.py:218:                self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:221:                proof = self.controller.observe()
tests/kodi_fireplace/test_owned_playback.py:227:        self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:230:        proof = self.controller.observe()
tests/kodi_fireplace/test_owned_playback.py:234:        proof = self.controller.stop()
tests/kodi_fireplace/test_owned_playback.py:245:        self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:247:        self.controller.observe()
tests/kodi_fireplace/test_owned_playback.py:249:        proof = self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:254:        self.controller.stop()
tests/kodi_fireplace/test_owned_playback.py:262:            self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:264:            proof = self.controller.observe()
tests/kodi_fireplace/test_owned_playback.py:270:            self.controller.observe()
tests/kodi_fireplace/test_owned_playback.py:272:            self.controller.observe()
tests/kodi_fireplace/test_owned_playback.py:279:        self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:281:        self.assertEqual(self.controller.observe()["state"], "unknown")
tests/kodi_fireplace/test_owned_playback.py:288:        proof = self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:298:        self.controller.stop()
tests/kodi_fireplace/test_owned_playback.py:302:        self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:307:        self.assertEqual(self.controller.observe()["state"], "unknown")
tests/kodi_fireplace/test_owned_playback.py:310:        proof = self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:317:        self.controller.stop()
tests/kodi_fireplace/test_owned_playback.py:321:        self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:332:            self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:337:        self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:340:        proof = self.controller.observe()
tests/kodi_fireplace/test_owned_playback.py:344:        self.controller.stop()
tests/kodi_fireplace/test_owned_playback.py:347:        self.controller.observe()
tests/kodi_fireplace/test_owned_playback.py:354:        self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:356:        self.controller.observe()
tests/kodi_fireplace/test_owned_playback.py:358:        proof = self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:373:        self.controller.stop()
tests/kodi_fireplace/test_owned_playback.py:375:        self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:380:            self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:385:        self.assertNotEqual(self.controller.status()["state"], "playing")
tests/kodi_fireplace/test_owned_playback.py:392:            self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:397:        self.controller.close()
tests/kodi_fireplace/test_owned_playback.py:412:            self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:414:        self.controller.close()
tests/kodi_fireplace/test_owned_playback.py:424:            self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:425:        self.assertNotEqual(self.controller.status()["state"], "playing")
tests/kodi_fireplace/test_owned_playback.py:431:            self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:433:        self.assertFalse(self.controller.status()["owned"])
tests/kodi_fireplace/test_owned_playback.py:438:        self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:451:        self.controller.observe()
tests/kodi_fireplace/test_owned_playback.py:456:        persist = self.controller._persist
tests/kodi_fireplace/test_owned_playback.py:463:            patch.object(self.controller, "_persist", side_effect=change_after_store),
tests/kodi_fireplace/test_owned_playback.py:466:            self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:472:        self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:474:        persist = self.controller._persist
tests/kodi_fireplace/test_owned_playback.py:481:        with patch.object(self.controller, "_persist", side_effect=change_after_store):
tests/kodi_fireplace/test_owned_playback.py:482:            self.controller.observe()
tests/kodi_fireplace/test_owned_playback.py:487:    def test_shutdown_prevents_new_rpc_and_does_not_clear_durable_receipt(self) -> None:
tests/kodi_fireplace/test_owned_playback.py:488:        self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:489:        self.controller.close()
tests/kodi_fireplace/test_owned_playback.py:492:            self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:499:            self.controller.start()
tests/kodi_fireplace/test_owned_playback.py:516:        self.controller = Mock()
tests/kodi_fireplace/test_owned_playback.py:517:        self.controller.start.return_value = {
tests/kodi_fireplace/test_owned_playback.py:523:        self.controller.status.return_value = {"state": "idle", "owned": False}
tests/kodi_fireplace/test_owned_playback.py:524:        self.factory = self.host._fireplace_endpoints.controller
tests/kodi_fireplace/test_owned_playback.py:525:        self.host._fireplace_endpoints.controller = Mock(return_value=self.controller)
tests/kodi_fireplace/test_owned_playback.py:543:        self.host._fireplace_endpoints.controller.assert_not_called()
tests/kodi_fireplace/test_owned_playback.py:548:        self.controller.start.assert_called_once_with(None)
tests/kodi_fireplace/test_owned_playback.py:556:            {"action": "start", "url": "https://example.invalid"},
tests/kodi_fireplace/test_owned_playback.py:560:        self.host._fireplace_endpoints.controller.assert_not_called()
tests/kodi_fireplace/test_owned_playback.py:580:    def test_controller_creation_starts_recovery_monitor(self) -> None:
tests/kodi_fireplace/test_owned_playback.py:584:            return_value=self.controller,
tests/kodi_fireplace/test_owned_playback.py:586:            self.assertIs(self.factory(), self.controller)
tests/kodi_fireplace/test_owned_playback.py:587:            self.assertIs(self.factory(), self.controller)
tests/kodi_fireplace/test_owned_playback.py:588:        self.controller.start_monitor.assert_called_once_with()
# Copyright (C) 2026 alex-mextner
"""
Verified fireplace playback with durable, narrowly owned repeat cleanup.

No caller-controlled paths or RPC methods cross the HTTP boundary. The observer
only exists while a receipt remains. It never touches an active audio player.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import threading
import time
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import uuid4

if TYPE_CHECKING:
    from collections.abc import Callable

MEDIA_PATH = Path("/home/ultra/KodiLibrary/Ambience/fireplace-fastily-1080p.webm")
MEDIA_SHA256 = "248cc597abdf1e53e3d55ab998e1aadfff3c96f7c48ca2ce30362b74d5959267"
MODES = {"off", "one", "all"}
ABSENCE_GRACE_SECONDS = 2.0
OBSERVATION_MAX_AGE_SECONDS = 5.0
STARTUP_ERROR_CODES = frozenset(
    {
        "asset_unverified",
        "cancelled",
        "content_changed",
        "deadline",
        "invalid_item_state",
        "invalid_player_state",
        "invalid_repeat_state",
        "invalid_speed_state",
        "listener_probe_busy",
        "listener_unavailable",
        "loop_unconfirmed",
        "owner_unreadable",
        "previous_owner_pending",
        "rpc_rejected",
        "rpc_transport_unconfirmed",
        "rpc_unavailable",
        "start_unconfirmed",
        "stop_unconfirmed",
        "stopped",
        "video_properties_unavailable",
    }
)


class FireplaceError(Exception):
    """A safe error code; never include Kodi response bodies or other filenames."""


class RpcNotDispatchedError(FireplaceError):
    """The local deadline/closing guard rejected a call before dispatch."""


class RpcTransportError(FireplaceError):
    """A dispatched RPC has no reliable transport acknowledgement."""


def atomic_json(path: Path, value: object) -> None:
    """Durably replace a private JSON record, including its directory entry."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor, temporary = tempfile.mkstemp(prefix=".fireplace-", dir=path.parent)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "w") as stream:
            json.dump(value, stream, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        Path(temporary).replace(path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if Path(temporary).exists():
            Path(temporary).unlink()


class OwnedPlayback:
    """Maintain a durable repeat lease for one precisely identified video."""

    # Preserve the established dependency-injected constructor API.
    def __init__(  # noqa: PLR0913
        self,
        rpc: Callable[[str, dict[str, Any], float], Any],
        receipt_path: Path,
        *,
        media_path: Path | str = MEDIA_PATH,
        expected_sha256: str = MEDIA_SHA256,
        auto_monitor: bool = True,
        operation_timeout: float = 8.0,
        startup_timeout: float | None = None,
        poll_interval: float = 0.05,
        asset_check: Callable[[], None] | None = None,
        repeat_mode: str = "one",
        before_repeat_migration: Callable[[float], None] | None = None,
    ) -> None:
        """Configure callbacks, budgets and any durable prior repeat lease."""
        if repeat_mode not in MODES:
            error_message = "invalid_repeat_mode"
            raise ValueError(error_message)
        self._repeat_mode = repeat_mode
        self._before_repeat_migration = before_repeat_migration
        self.replacement_idle_repeat = None
        self._rpc_callback = rpc
        self._receipt_path = Path(receipt_path)
        self._media = Path(media_path)
        self._sha = expected_sha256
        self._asset_check = asset_check or self._verify_asset
        self._auto_monitor = auto_monitor
        self._operation_timeout = operation_timeout
        self._startup_timeout = (
            operation_timeout if startup_timeout is None else startup_timeout
        )
        self._poll_interval = poll_interval
        self._starting = False
        self._startup_phase = None
        self._startup_started = None
        self._last_rpc_method = None
        self._lock = threading.RLock()
        self._closing = threading.Event()
        self._thread = None
        self._owner = None
        self._idle_since = None
        self._stop_requested = False
        self._load_error = False
        self._snapshot = self._empty()
        try:
            if self._receipt_path.exists():
                receipt = json.loads(self._receipt_path.read_text())
                self._validate_receipt(receipt)
                self._owner = receipt
                self._snapshot["owned"] = True
                self._snapshot["state"] = "recovering"
        except (OSError, ValueError, TypeError):
            self._load_error = True
            self._snapshot["state"] = "error"
            self._snapshot["error"] = "owner_unreadable"

    @staticmethod
    def _validate_receipt(receipt: object) -> None:
        if (
            not isinstance(receipt, dict)
            or receipt.get("version") != 1
            or receipt.get("prior_repeat") not in MODES
            or receipt.get("repeat_mode", "one") not in MODES
            or receipt.get("phase") not in {"armed", "looping", "restoring"}
999:    _fireplace_endpoints.cancel_for_power()
1001:    result = _fireplace_endpoints.stop(run, kodi_running, kodi_jsonrpc_quit, KODI_UNIT)
2249:_fireplace_endpoints = _fireplace_http.FireplaceEndpoints(
2252:kodi_fireplace = _fireplace_endpoints.command
2253:kodi_fireplace_status = _fireplace_endpoints.status
2254:kodi_youtube_manifest = _fireplace_endpoints.manifest
2315:    BODY_ROUTES, QUERY_ROUTES, _fireplace_endpoints
2338:        _fireplace_endpoints.recover(_audit)
2351:        _fireplace_endpoints.close()

codex
The supplied diff moves the event branch into a helper; validation and dispatch order appear unchanged. I traced authentication and HTTP error handling. Next I’ll compare both versions with malformed events, expired timestamps, and controller failures to check for behavior changes.
exec
/bin/bash -lc 'cat /home/ultra/.codex/skills/shell-timeouts/SKILL.md' in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 succeeded in 0ms:
---
name: shell-timeouts
description: Use whenever you run a shell command that can hang — builds, test runs, network fetches, installs, browser/Electron automation, or anything hitting an external service. Wrap it in a timeout so a stuck process can't leave orphans.
---

# Set a timeout on every hangable shell command

Any command that touches the network, spawns a browser, runs a build, or waits on
an external service can hang forever. When it does, the calling agent or CI job
either blocks indefinitely or drops the call and leaves an orphan process behind.
The fix is cheap: put an explicit upper bound on every such command.

## Rule

Wrap the command in shell `timeout N` **and/or** pass an explicit timeout to your
tool runner. Don't rely on a tool's default — defaults are silent and easy to drop.

- Short read-only command (<5s expected): a small explicit timeout is enough.
- Medium (build one file, run one test file): `timeout 60 …`.
- Long (full build, full test suite, container build, deploy): `timeout 600 …`
  and run it detached/in background.

## Exceptions

A few commands legitimately run for many minutes and must NOT be capped short —
multi-round AI panels, long syntheses, big migrations. For those, set a *large*
timeout (or none) rather than a small one. "Always cap" is about commands that
*hang*; it is not about commands that *work for a long time*.

## Example

```bash
# Network fetch — bound it.
timeout 30 curl -fsSL https://example.com/data.json -o data.json

# Test suite — bound it and capture the real exit code.
timeout 600 npm test
echo "exit=$?"

# Browser automation — bound the whole run, and clean up your own children
# before retrying after a failed run.
timeout 180 node ./e2e/run.js || true
pkill -9 -f "my-isolated-userdata-prefix" 2>/dev/null || true
```

Rationale: a once-in-ten hang means the *next* invocation has to kill a process
by hand. An explicit bound turns a silent hang into a fast, actionable failure.

exec
/bin/bash -lc "sed -n '510,590p' tests/kodi_fireplace/test_owned_playback.py; rg -n 'invalid_fireplace_event|validate_event|action.*event|_native_event' tests/kodi_fireplace/test_*.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 succeeded in 0ms:
            "ha_host_actions_fireplace_fixture",
            ROOT / "scripts/host/ha-host-actions.py",
        )
        self.host = importlib.util.module_from_spec(spec)
        with patch.object(sys, "path", [str(ROOT / "scripts/host"), *sys.path]):
            spec.loader.exec_module(self.host)
        self.controller = Mock()
        self.controller.start.return_value = {
            "state": "playing",
            "owned": True,
            "file_matches": True,
            "repeat": "one",
        }
        self.controller.status.return_value = {"state": "idle", "owned": False}
        self.factory = self.host._fireplace_endpoints.controller
        self.host._fireplace_endpoints.controller = Mock(return_value=self.controller)

    def request(self, method, payload=None, *, authorized=True) -> Any:
        handler = object.__new__(self.host.Handler)
        handler.command = method
        handler.path = "/kodi/fireplace"
        handler.authorized = lambda: authorized
        handler.read_json_body = lambda: payload
        results = []
        handler.send_json = lambda status, body: results.append((status, body))
        handler.handle_route()
        return results[0]

    def test_existing_http_auth_precedes_both_new_routes(self) -> None:
        for method in ("GET", "POST"):
            self.assertEqual(
                self.request(method, {"action": "start"}, authorized=False)[0], 403
            )
        self.host._fireplace_endpoints.controller.assert_not_called()
        self.assertEqual(
            self.request("GET"), (200, {"ok": True, "state": "idle", "owned": False})
        )
        self.assertEqual(self.request("POST", {"action": "start"})[0], 200)
        self.controller.start.assert_called_once_with(None)

    def test_clients_cannot_supply_any_file_url_or_rpc_method(self) -> None:
        for payload in (
            {},
            {"action": []},
            {"action": "Player.Open"},
            {"action": "start", "file": "/private/file"},
            {"action": "start", "url": "https://example.invalid"},
        ):
            with self.subTest(payload=payload):
                self.assertEqual(self.request("POST", payload)[0], 400)
        self.host._fireplace_endpoints.controller.assert_not_called()

    def test_player_mutations_have_room_for_plugin_startup_within_deadline(
        self,
    ) -> None:
        response = {"ok": True, "body": {"result": "OK"}}
        with (
            patch.object(self.host._fireplace_http.time, "monotonic", return_value=10),
            patch.object(
                self.host._fireplace_endpoints, "_rpc", return_value=response
            ) as rpc,
        ):
            for method in ("Player.Open", "Player.Stop"):
                self.host._fireplace_endpoints.rpc(method, {}, 20)
                self.assertEqual(rpc.call_args.kwargs["timeout"], 8.0)
                self.host._fireplace_endpoints.rpc(method, {}, 10.4)
                self.assertAlmostEqual(rpc.call_args.kwargs["timeout"], 0.4)
            self.host._fireplace_endpoints.rpc("Player.GetItem", {}, 20)
            self.assertEqual(rpc.call_args.kwargs["timeout"], 1.0)

    def test_controller_creation_starts_recovery_monitor(self) -> None:
        with patch.object(
            self.host._fireplace_http._fireplace_module,
            "FireplaceController",
            return_value=self.controller,
        ):
            self.assertIs(self.factory(), self.controller)
            self.assertIs(self.factory(), self.controller)
        self.controller.start_monitor.assert_called_once_with()


tests/kodi_fireplace/test_phone_cast_backend.py:383:    def test_absent_player_is_not_natural_end_without_native_event(self) -> None:
tests/kodi_fireplace/test_listener_readiness.py:15:import test_native_events_addon as native
tests/kodi_fireplace/test_listener_readiness.py:130:                self.endpoint.command({"action": "event", **value})

exec
/bin/bash -lc "timeout 30s python3 -B - <<'PY'
import ast
import copy
import pathlib
import subprocess
import types
from unittest.mock import patch

path = pathlib.Path('scripts/host/ha_host_fireplace.py')
old = ast.parse(subprocess.check_output(['git', 'show', ':' + str(path)], text=True))
new = ast.parse(path.read_text())
def endpoint(tree):
    return next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'FireplaceEndpoints')
def method(cls, name):
    return next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == name)
old_cls, new_cls = endpoint(old), endpoint(new)
branch = next(n for n in method(old_cls, 'command').body if isinstance(n, ast.If) and ast.unparse(n.test) == \"action == 'event'\")
helper = method(new_cls, '_native_event')
assert ast.dump(ast.Module(body=branch.body, type_ignores=[])) == ast.dump(ast.Module(body=helper.body[1:], type_ignores=[]))
old_command = copy.deepcopy(method(old_cls, 'command'))
old_branch = next(n for n in old_command.body if isinstance(n, ast.If) and ast.unparse(n.test) == \"action == 'event'\")
old_branch.body = copy.deepcopy(next(n for n in method(new_cls, 'command').body if isinstance(n, ast.If) and ast.unparse(n.test) == \"action == 'event'\").body)
assert ast.dump(old_command) == ast.dump(method(new_cls, 'command'))
print('PASS: extracted helper matches the original event branch AST exactly; dispatch differs only by helper call')

events = {'__name__': 'review_events'}
exec(compile(path.with_name('ha_kodi_fireplace_events.py').read_text(), 'ha_kodi_fireplace_events.py', 'exec'), events)
validator = events['FireplaceEvents'].validate_event
module = types.SimpleNamespace(FireplaceController=types.SimpleNamespace(validate_event=validator))
class InvalidInput(Exception):
    pass
class ControllerFailure(Exception):
    pass

def load(cls):
    ns = {'_fireplace_module': module}
    tree = ast.Module(body=[ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0), copy.deepcopy(cls)], type_ignores=[])
    exec(compile(ast.fix_missing_locations(tree), str(path), 'exec'), ns)
    return ns['FireplaceEndpoints']
classes = [load(old_cls), load(new_cls)]
base = dict(action='event', event='started', event_id='event-1', attempt_id='attempt-1', file_hash='a'*64, occurred_at=1000.0, duration_seconds=10.0)
cases = [base, None, [], {}, {'action': None}, {'action': []}, {'action': 'unknown'}]
for kind in sorted(events['NATIVE_EVENTS']):
    cases.append({**base, 'event': kind})
for key in set(base) - {'action'}:
    cases.append({k: v for k, v in base.items() if k "'!= key})
    for value in [None, [], {}, True, False, '"'', 'x'*1000, '../private/file', 'http://127.0.0.1/private', '"'$(id)'"', 0, -1, float('nan'), float('inf')]:
        cases.append({**base, key: value})
for key in ['url', 'file', 'method', 'token', '__class__']:
    cases.append({**base, key: 'http://127.0.0.1/private'})
for value in [879.0, 880.0, 1005.0, 1006.0]:
    cases.append({**base, 'occurred_at': value})

def run(cls, payload, failure=False, accepted=True):
    obj = object.__new__(cls)
    obj.invalid_input = InvalidInput
    calls = []
    def native_event(event):
        calls.append(('native_event', copy.deepcopy(event)))
        if failure:
            raise ControllerFailure('safe_failure')
        return {'accepted': accepted}
    def controller():
        calls.append(('controller',))
        return types.SimpleNamespace(native_event=native_event)
    obj.controller = controller
    before = copy.deepcopy(payload)
    try:
        value = obj.command(payload)
        result = ('return', value)
    except Exception as error:
        result = ('error', type(error).__name__, str(error), type(error.__cause__).__name__)
    # repr keeps NaN payload comparisons useful without treating NaN as equal.
    assert repr(payload) == repr(before), 'caller payload was mutated'
    if result[0:2] == ('error', 'InvalidInput'):
        assert calls == [], 'invalid input constructed a controller'
    if calls:
        assert 'action' not in calls[-1][1]
    return result, calls

with patch.object(events['time'], 'time', return_value=1000.0):
    for i, payload in enumerate(cases):
        a, b = [run(cls, copy.deepcopy(payload)) for cls in classes]
        assert a == b, (i, payload, a, b)
    for failure, accepted in [(True, True), (False, False), (False, True)]:
        a, b = [run(cls, base.copy(), failure, accepted) for cls in classes]
        assert a == b, (failure, accepted, a, b)
        if not failure:
            assert b[0] == ('return', {'accepted': accepted})
print(f'PASS: {len(cases)} differential input cases using the production validator; invalid inputs create no controller and caller payloads remain unchanged')
print('PASS: controller exceptions and accepted=false/true responses remain unchanged')
PY" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 succeeded in 0ms:
PASS: extracted helper matches the original event branch AST exactly; dispatch differs only by helper call
PASS: 115 differential input cases using the production validator; invalid inputs create no controller and caller payloads remain unchanged
PASS: controller exceptions and accepted=false/true responses remain unchanged

codex
No actionable findings in the supplied helper-extraction diff.

Checked:

- **Malformed/adversarial events:** 115 old/new differential cases using the production validator, including missing fields, wrong types, injected URL/path/RPC fields, invalid identifiers, nonfinite numbers, and expired/future timestamps. Behavior matched; rejected inputs never constructed a controller.
- **Authentication bypass:** HTTP authorization still runs before endpoint dispatch; the helper introduces no new route.
- **Concurrency:** The helper adds only request-local state. Controller creation retains its existing lock, and event processing retains its existing synchronization.
- **Errors and visible outcomes:** Controller exceptions and both `accepted: false` and `accepted: true` responses remain unchanged. Caller payloads remain unmodified.
- **Control flow:** AST comparison confirmed the helper body exactly matches the original event branch, preserving validation before controller construction.
tokens used
36,520

---

## Sol-correctness [correctness] [ok]

`/home/ultra/.local/bin/codex exec -s read-only -C /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206 --ephemeral -m gpt-6.1-sol -c model_reasoning_effort="high" -`

No actionable findings in the supplied diff.

Checked:

- **Malformed events:** Ran 166 old/new comparisons covering missing fields, nulls, wrong types, nonfinite numbers, and timestamp boundaries. Behavior matched; rejected payloads never constructed a controller.
- **Injection, traversal, and SSRF:** Probed URL, path, RPC, and header-like inputs. The fixed event schema rejected injected fields and invalid identifiers before dispatch.
- **Authentication and ownership:** Traced HTTP authentication before endpoint dispatch. Exercised the real controller with foreign attempt IDs and file hashes; both returned `accepted: False` without queuing events.
- **Concurrency:** Ran 128 simultaneous event submissions; all queued distinct events without leaking `action`. Another 128 simultaneous first requests constructed exactly one controller under the existing lock.
- **Extraction regressions:** Confirmed the helper’s executable AST exactly matches the original event branch, preserving validation order, exception translation, and return behavior. Inputs remained unmodified.

Verification used an in-memory harness; no files were edited.

stderr:
OpenAI Codex v0.163.0
--------
workdir: /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
model: gpt-6.1-sol
provider: openai
approval: on-request
sandbox: read-only
reasoning effort: high
reasoning summaries: none
session id: 01a24ccf-7281-7f40-bd7d-6b0c62ad07bf
--------
user
Review this uncommitted git diff for bugs, regressions, security issues, and missing tests. Before concluding the diff is fine, actively try to find a way it is WRONG: walk through concrete failure scenarios (edge cases, concurrent access, malformed or adversarial input, a caller/integration point you haven't traced) and genuinely attempt to break the change, rather than skimming it for obviously bad code. Only report 'no issues' after you have tried specific scenarios and failed to break it — a skim is not a review.

Every verdict must show that work, not just an opinion:
- A FINDING must cite file:line and describe a concrete failure scenario — the input or state that triggers it and what goes wrong.
- A CLEAN verdict (no findings) must explicitly state which specific failure modes you checked and why each is ruled out, e.g. 'checked: race condition on concurrent writes to X — none found, guarded by a lock at Y; checked: injection via the user-supplied Z — sanitized before use at W'. A bare 'looks good' or 'no issues found' with no such statement is not an acceptable answer.

Return only actionable findings (or the clean-verdict statement above). Do not edit files.

Additional focus selected for this diff:
- Focus specifically on SECURITY: injection, broken authn/authz, secret handling, unsafe deserialization, path traversal, and SSRF. Think like a security-paranoid reviewer: assume the worst actor and the worst case, and actively probe every input, trust boundary, and secret-handling path for a way to break it before concluding the change is safe. Flag exploitable issues, not theoretical ones.
- Focus specifically on CORRECTNESS: logic bugs, regressions, edge cases, null/undefined handling, async/await and race conditions, off-by-one errors, and incorrect control flow. Skip style and naming.

Focus specifically on CORRECTNESS: logic bugs, regressions, edge cases, null/undefined handling, async/await and race conditions, off-by-one errors, and incorrect control flow. Skip style and naming.

Use high reasoning effort.

```diff
diff --git a/scripts/host/ha_host_fireplace.py b/scripts/host/ha_host_fireplace.py
index c4f9fcd..2fd3b4d 100644
--- a/scripts/host/ha_host_fireplace.py
+++ b/scripts/host/ha_host_fireplace.py
@@ -211,16 +211,20 @@ class FireplaceEndpoints:
             self._validate_preference(payload)
             return self.controller().preference(payload.get("source_id"), action)
         if action == "event":
-            event = {key: value for key, value in payload.items() if key != "action"}
-            try:
-                _fireplace_module.FireplaceController.validate_event(event)
-            except ValueError as error:
-                error_message = "invalid_fireplace_event"
-                raise self.invalid_input(error_message) from error
-            return self.controller().native_event(event)
+            return self._native_event(payload)
         error_message = "invalid_fireplace_action"
         raise self.invalid_input(error_message)
 
+    def _native_event(self, payload: dict[str, Any]) -> dict[str, Any]:
+        """Validate the native event before constructing its playback controller."""
+        event = {key: value for key, value in payload.items() if key != "action"}
+        try:
+            _fireplace_module.FireplaceController.validate_event(event)
+        except ValueError as error:
+            error_message = "invalid_fireplace_event"
+            raise self.invalid_input(error_message) from error
+        return self.controller().native_event(event)
+
     def _power_failure(self, outcome: str, error: Exception) -> None:
         """Keep local reconciliation diagnostics from delaying native shutdown."""
         error_class = type(error).__name__

```
warning: Codex could not find bubblewrap on PATH. Install bubblewrap with your OS package manager. See the sandbox prerequisites: https://developers.openai.com/codex/concepts/sandboxing#prerequisites. Codex will use the bundled bubblewrap in the meantime.
2026-12-06T19:23:14.231335Z ERROR rmcp::transport::worker: worker quit with fatal: Transport channel closed, when AuthRequired(AuthRequiredError { www_authenticate_header: "Bearer realm=\"OAuth\", resource_metadata=\"https://mcp.notion.com/.well-known/oauth-protected-resource/mcp\", scope=\"default\"" })
2026-12-06T19:23:14.448311Z ERROR rmcp::transport::worker: worker quit with fatal: Transport channel closed, when AuthRequired(AuthRequiredError { www_authenticate_header: "Bearer error=\"invalid_token\", error_description=\"No authorization provided\", resource_metadata=\"https://mcp.neon.tech/.well-known/oauth-protected-resource/mcp\"" })
codex
I’ll trace the endpoint and controller validation paths and check concrete malformed-input and initialization-order failures, using the review and adversarial-verification skills.
exec
/bin/bash -lc 'cat /home/ultra/.codex/plugins/cache/openai-curated-remote/superpowers/7.0.1/skills/using-superpowers/SKILL.md /home/ultra/.agents/skills/review/SKILL.md /home/ultra/.codex/skills/adversarial-verification/SKILL.md' in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 succeeded in 0ms:
---
name: using-superpowers
description: Use when starting any conversation - establishes how to find and use skills, requiring skill invocation before ANY response including clarifying questions
---

<SUBAGENT-STOP>
If you were dispatched as a subagent to execute a specific task, ignore this skill.
</SUBAGENT-STOP>

<EXTREMELY-IMPORTANT>
If you think there is even a 1% chance a skill might apply to what you are doing, you ABSOLUTELY MUST invoke the skill.

IF A SKILL APPLIES TO YOUR TASK, YOU DO NOT HAVE A CHOICE. YOU MUST USE IT.

This is not negotiable. You cannot rationalize your way out of this.
</EXTREMELY-IMPORTANT>

## The Rule

**Invoke relevant or requested skills BEFORE any response or action** — including clarifying questions, exploring the codebase, or checking files. If it turns out wrong for the situation, you don't have to use it.

**Before entering plan mode:** if you haven't already brainstormed, invoke the brainstorming skill first.

Then announce "Using [skill] to [purpose]" and follow the skill exactly. If it has a checklist, create a todo per item.

## Skill Priority

When multiple skills apply, process skills come first — they set the approach, then implementation skills (frontend-design, etc.) carry it out. Brainstorming and systematic-debugging are Superpowers' most common process skills, but the rule holds for any of them.

- "Let's build X" → superpowers:brainstorming first, then implementation skills.
- "Fix this bug" → superpowers:systematic-debugging first, then domain skills.

## Red Flags

These thoughts mean STOP—you're rationalizing:

| Thought | Reality |
|---------|---------|
| "This is just a simple question" | Questions are tasks. Check for skills. |
| "I need more context first" | Skill check comes BEFORE clarifying questions. |
| "Let me explore the codebase first" | Skills tell you HOW to explore. Check first. |
| "I can check git/files quickly" | Files lack conversation context. Check for skills. |
| "Let me gather information first" | Skills tell you HOW to gather information. |
| "This doesn't need a formal skill" | If a skill exists, use it. |
| "I remember this skill" | Skills evolve. Read current version. |
| "This doesn't count as a task" | Action = task. Check for skills. |
| "The skill is overkill" | Simple things become complex. Use it. |
| "I'll just do this one thing first" | Check BEFORE doing anything. |
| "This feels productive" | Undisciplined action wastes time. Skills prevent this. |
| "I know what that means" | Knowing the concept ≠ using the skill. Invoke it. |

## Platform Adaptation

If your harness appears here, read its reference file for special instructions:

- Claude Code: `references/claude-code-tools.md`
- Codex: `references/codex-tools.md`
- Pi: `references/pi-tools.md`
- Antigravity: `references/antigravity-tools.md`
- Hermes Agent: `references/hermes-tools.md`
- Muse: `references/muse-tools.md`

## User Instructions

User instructions (CLAUDE.md, AGENTS.md, GEMINI.md, etc, direct requests) take precedence over skills, which in turn override default behavior. Only skip skill workflows or instructions when your human partner has explicitly told you to.
---
name: review
description: >-
  Read-only multi-model code review and AI panel. Use BEFORE committing to check a
  diff across models (`review diff --task CODE`), get a second opinion (`review
  just-ask "Q"`), settle a contested decision with evidence (`review quorum "Q"`), or
  brainstorm across personas (`review brainstorm "TOPIC"`).
metadata:
  author: alex-mextner
  repo: https://git.hyperide.ai/ultrabricks/review-cli
---

# review — multi-model read-only code review + panels

Runs your git diff (or a question/topic) across several model backends in parallel.

## NEVER wrap `review` in a short timeout — it takes MINUTES
`review diff`, `review quorum`, and `review brainstorm` are multi-model and/or
multi-round: they fan out to several model backends in parallel, and the panel
modes run several rounds plus a final moderator synthesis. A plain diff review of a
full board is typically a few minutes; a `brainstorm` is commonly 10–20 minutes
(min 3 / max 8 rounds + a final synthesis pass). Wrapping the command in
`timeout 60` / `timeout 300` (or any short cap) KILLS the run before it finishes —
a brainstorm only emits its synthesis at the very end, so a short timeout produces
NOTHING usable, not a partial result. So:

- Do NOT put `review` behind a short shell `timeout`, and do NOT set a short
  per-call deadline expecting a quick return. Let it run.
- At dispatch, `review` prints a one-line ETA to stderr for YOUR pool size and
  mode, e.g. `[review] pool=4 (brainstorm) — typically ~6m12s based on 12 past
  runs of this size; do NOT timeout.` Read that line and wait at least that long.
  With no history yet it still warns it's multi-round and to expect minutes.
- Use NO external timeout at all — not even a generous one. You do NOT need to bound
  `review` yourself: it carries its own internal <=4h backstop (next section), so just
  let it run (background it and poll if you want progress). Any external cap only risks
  killing a good run before its synthesis and adds nothing the backstop doesn't already
  guarantee.
- If YOUR OWN calling process has a short foreground cap you cannot lift (a capped
  shell/tool budget), do not wrap `review` in a timeout to work around it — add
  `--detach` instead: `review diff --staged --task CODE --detach` returns in seconds
  with a job-id, and the review keeps running in a detached background process. Poll
  it with `review status <job-id>` (or `review jobs` to list every job); `review wait
  <job-id>` blocks until done and is for an UNCAPPED caller, not a capped one. This is
  the first-class supported way to decouple your own timeout from the review's.

## No external timeout — `review` carries its OWN internal <=4h backstop
Do NOT put ANY external timeout on `review`. It is designed to run unbounded from
the outside; the ONLY time bound is an INTERNAL last-resort backstop of <=4h that the
binary arms itself (a watchdog that force-terminates a genuinely wedged run with exit
124). So a healthy run never needs an external cap — it finishes in minutes, far under
the ceiling — and a stuck run can't run forever either. An external `timeout` only
ever does harm here: it kills good runs before their synthesis and adds nothing the
internal backstop doesn't already guarantee. `$REVIEW_BACKSTOP_SECONDS` can only LOWER
the internal ceiling, never raise it past 4h.

## Parallel reviews are admitted host-wide — never add your own lock
Do NOT wrap `review` in `flock` or any slot script — that includes a repo's generic
"heavy run" machine lock (`flock /tmp/<repo>-heavy.lock ...`): a review is not a heavy
run (measured ~0.7 GB and ~0.05 CPU per run, mostly waiting on model APIs), and holding
such a lock for its minutes of API wait stalls that repo's real heavy work while the
review itself queues behind unrelated builds. `review` itself runs as many
reviews in parallel as the machine and the AI providers can sustain with a 20% margin
(review-cli#614): a run starts once host CPU/RAM stay within budget and memory-stall
pressure is low (one review always runs, so the queue never deadlocks), each seat waits for
a slot of its provider, and a 429 lowers that provider's limit for a while. A queued run
prints `[review] admission: waiting — queue position P/N, ...; ETA ~T` on stderr and
starts automatically — that is normal, keep waiting (queue time does not count toward the
4h backstop). `review jobs` shows every running/waiting review on the host and the last
24h of queue waits. Tuning
(headroom, per-seat cost, min/max slots, memory pressure, per-provider limits):
`admission:` in config.yaml or `REVIEW_ADMISSION_*` env, documented in `review help config`.

## Invocation — modes are SUBCOMMANDS
Everything is a subcommand: the diff review is `review diff` (NOT a bare `review`). A bare
`review` prints the help. The other modes: `brainstorm` / `just-ask` / `quorum`.
```
review diff --task CODE -C <repo>                  # recorded review: light floored to 3 roles so gh ship can pass (--preset default -> 4)
review diff --task CODE -C <repo> --staged         # review the staged diff (pre-commit)
review diff --task CODE -C <repo> --pool 0         # run all available seats in the selected preset/board
review diff --task CODE -C <repo> -m grok          # one model: pad grok across 3 distinct roles
review diff --task CODE -C <repo> -m codex -m gemini    # multi-model: exact requested backends
review just-ask "Q" --task CODE -C <repo>          # multi-model answer to a question (no diff needed)
review quorum "Q" --task CODE -C <repo>            # experts answer + a moderator finds consensus/disagreement
review brainstorm "TOPIC" --task CODE -C <repo>    # iterative persona ideation in a loop, with a moderator
review brainstorm "TOPIC" --task CODE --diff -C <repo>   # …+ the working-tree (or --staged) diff -> brainstorm ABOUT that change
review diff --task CODE -C <repo> -o out.md        # write the result to a file (still prints to stdout)
review task CODE                                   # show iterations, models, and transcripts for this task
```
A bare `review` (no subcommand) prints HELP — it does NOT run a diff review (use
`review diff`). The removed `review review` verb and `review -C <repo>` (flags with no
verb) print a one-line `review diff` pointer and exit non-zero. The OLD mode flags
(`--brainstorm` / `--quorum` / `--just-ask`) were likewise REMOVED. `--visual <img>` stays
the canonical standalone command is `review visual IMAGE`; `--visual` remains a composable
flag for text modes, e.g. `review brainstorm "Q" --task CODE --visual IMAGE`.
For configuration (config file, model/board selection, keys/auth) run `review help config`
(alias `review --help config`); per-subcommand flags are on `review <mode> --help`.

## Task code is REQUIRED for review iterations
Pass `--task CODE` on every recorded review mode, or set `REVIEW_TASK_CODE=CODE` in the
environment for a whole automation/session. Standalone `review visual IMAGE` is the only
normal exception; `review visual IMAGE --diff` is a diff-review iteration and still needs
the task code. The code is written to run-stats and per-call logs so `review task CODE` and
the dashboard can show how many iterations ran, which models were used, and the detailed
conversations.

## Save the result to a file: `-o FILE`, NOT `> FILE`
Use `review diff --task CODE -C <repo> -o out.md`, NOT `review diff -C <repo> … > out.md`. Under zsh
`noclobber` (a common shell default), `> out.md` REFUSES to overwrite an existing
file and the command dies silently — you get no review and no error. `-o` writes
the result with Python (`open(...,"w")`), which bypasses the shell redirect (and
thus noclobber) entirely: it creates parent dirs, always overwrites, and STILL
prints the result to stdout so you see it live. So whenever you want the review in
a file, reach for `-o file.md`, never `> file.md`.

## Reviewer board, presets, and `--pool` (priority-ordered failover pool)
A plain unrecorded `review diff` runs the **light preset**: pool 2, medium effort, no Fable/Sol.
A recorded `review diff --task CODE` floors that pool to **3 distinct board roles** so
`review task CODE --check` / gh ship can pass from one run (re-running light's top-2 never
accumulates a 3rd role). Explicit `--pool N` still wins (warns if N<3). `-m one-model` with
`--task` pads that model across 3 roles via `select_pool_with_reuse`. Use `--preset default`
for a routine change review (pool 4, high effort), and `--preset heavy` for release/risky
changes (Sol, Opus, GLM-cc, Kimi at highest effort, with the remaining board seats as
highest-effort reserve). Fable is excluded from every preset (a confirmed ~100% dispatch
failure rate) and sits last-resort in the raw board instead. The built-in reviewer board is
a **priority-ordered** panel where each model also gets its own role/lens. The active pool
is chosen by **priority + availability** with two failovers so the run keeps its requested
reviewer count: **startup failover** picks the top N AVAILABLE seats by priority (a
higher-priority but unavailable seat is skipped, the next pulled up); **mid-run failover**
replaces a seat that fails DURING the run (backend error, timeout, empty output, or an
"unavailable" reply such as a paywalled model) with the next-priority **reserve**, until
the requested number of working verdicts is produced or the reserve is exhausted (then it
degrades and says so).
Before promoting a reserve, a failed seat is first **retried on the same model** when the
failure is **transient** (429 rate-limit / 529 or 5xx overload / timeout / "overloaded" /
"service unavailable") with backoff + jitter; a **seat-fatal** failure (auth / bad model /
501 / refusal) is never retried and falls straight to the reserve. `--retry N` (or
`$REVIEW_RETRY_COUNT`; default 2, `0` disables) sizes the in-seat retry budget.
`--pool N` sizes the pool (top-N available, same failover); `--pool 0` runs all available
seats in the selected preset/board (`--preset heavy --pool 0` covers all 13
heavy-preset-built-ins; the raw 14-seat board, incl. last-resort Fable, needs an
explicit `board:`/`models:`).
The board is **never disabled** — there is **no `--no-board` flag**. An explicit `-m`
always limits the run to exactly those models; with no configured `models:`/`board:` it is
the legacy flat panel unless an explicit preset supplies metadata, and with config present it
narrows the configured board metadata to those requested models. A `models:` list in config.yaml is the priority roster for the
failover board: the pool is selected from that ordered set and the rest are reserve. Command
Code and Fireworks run a cheap payment/entitlement preflight when a key is present; a
provider that is authenticated but not paid/entitled is skipped before any backend
process/API call. You can also list disabled providers in config.yaml `unpaid_providers:`
or set `REVIEW_UNPAID_PROVIDERS=commandcode,fireworks`.
`review --show-board` lists the seats in priority order with their pool/reserve/unavail
tier and availability.

The default repo-capable gateway seats are agentic `oc:`/`omp:` routes, not diff-only REST:
`oc:commandcode/moonshotai/Kimi-K3`, `oc:commandcode/Qwen/Qwen3.8-Max`,
`oc:commandcode/deepseek/deepseek-v4-pro`, `omp:zai/glm-5.3` (GLM via omp's z.ai
provider), `oc:xai/grok-4.7` (Grok, via opencode's native xai provider — no diff-only
REST fallback exists for it), and `omp:opencode-go/mimo-v2.6-pro` (MiMo V2.6 Pro via
omp OpenCode Go; agentic `omp:` route).
The `oc:opencode/mimo-v2.5-free` catalog spelling is not DEFAULT-safe. The
keyed-HTTP `commandcode:` / `zai:` routes remain for explicit `-m cc` / `-m glm` and
custom config.

## `brainstorm` can take a diff
`review brainstorm "<topic>"` is multi-round persona ideation. When there IS a diff
present — the working-tree diff under `-C` (pass `--diff`), a `--staged` diff, or a piped
diff — every persona (and the moderator) sees it as grounding context, so you brainstorm
concretely ABOUT that change. With no diff it stays pure ideation. The diff is optional:
an absent diff / non-repo `-C` degrades silently to ideation.

## ALWAYS pass `-C <project-root>`
`review diff` runs the diff and the claude/opus workspace in `-C` (default: the current
directory). Agents often invoke `review` from a scratch or temp dir, so WITHOUT
`-C` it silently reviews the wrong place (commonly /tmp) and returns an empty or
irrelevant result. Always pass `-C <absolute repo path>`. If `-C` is not inside a
git repo, review resolves to the repo root when it can and otherwise prints a
loud warning — heed it. When piping into review non-interactively, also redirect
stdin (`review just-ask "Q" --task CODE -C <repo> < /dev/null`); review reads stdin for an
optional piped diff and will hang waiting for EOF if stdin is an open pipe.

## claude / opus backend: API or CLI
The `claude:` / opus backend runs two ways, so it works whether or not the
`claude` CLI is installed:
- **API** (no CLI needed): set `ANTHROPIC_API_KEY` (sent as `x-api-key`) or
  `ANTHROPIC_AUTH_TOKEN` (sent as `Authorization: Bearer`), and optionally
  `ANTHROPIC_BASE_URL` for an Anthropic-compatible gateway (default
  `https://api.anthropic.com`). Same vars the Anthropic SDK / claude CLI read.
- **CLI**: `claude --print` (needs the `claude` binary; subscription).
- **Selection**: `REVIEW_CLAUDE_MODE=api|cli` forces it; otherwise it auto-picks
  the CLI when the `claude` binary is present (subscription, no API cost) and the
  API only when there's no binary but a key is set. Set `REVIEW_CLAUDE_MODE=api`
  to force the API even on a host that has the CLI.

## Transport mode (api | cli) per backend
Every backend declares which transports it supports and reads the SAME selector
shape `REVIEW_<BACKEND>_MODE` (the one PR #8 introduced for claude):
- **claude** — both `api` and `cli` (auto-picks; see above).
- **codex / opencode** — `cli` only (agent CLIs that carry their own auth). Both
  are AGENTIC: they run in the real `-C` repo READ-ONLY and can open any project
  file, not just the diff — so an `oc:<provider>/<model>` seat reads the whole repo
  (opencode's read-only-reviewer agent denies edit/write/bash, so it never mutates).
- **z.ai, commandcode** — `api` only (no such CLI exists). Forcing `cli` on an
  api-only backend (`REVIEW_COMMANDCODE_MODE=cli`) is a hard error, not a silent
  fall-through to the API.

## Keyed HTTP backends: z.ai (GLM) and commandcode
OpenAI-compatible `POST /chat/completions` REST backends — **diff-only** (no workspace),
no CLI, just a key. NOTE: the DEFAULT board's Kimi/GLM/Qwen/DeepSeek seats are now the
**agentic** `oc:commandcode/...` opencode routes and the `omp:zai/glm-5.3` omp route (they read the repo and
authenticate via opencode/omp, not these keys). These keyed-HTTP backends back the **explicit**
`-m cc` / `-m glm` invocations and `commandcode:`/`zai:` config-board seats:
- **z.ai (Zhipu / GLM)**: `-m zai` / `-m glm` (newest, glm-5.3) — or a pinned id
  `-m glm53`/`-m glm52`/`-m glm51`/`-m glm47`/`-m glm46`; `-m zai:<model>` for an explicit one.
  Key: `ZAI_API_KEY` (or `ZHIPU_API_KEY`). Base/model override: `ZAI_BASE_URL` /
  `ZAI_MODEL`. DEFAULT base is the GLM Coding-Plan endpoint
  `https://api.z.ai/api/coding/paas/v4` (it serves glm-5.3; the
  standard `…/api/paas/v4` topped out at glm-5.1), default model `glm-5.3`. Standard-plan
  users set `ZAI_BASE_URL=https://api.z.ai/api/paas/v4` and a model their plan serves.
- **commandcode**: `-m commandcode` (alias `-m cc`; `-m commandcode:<model>` for an
  explicit model). Hits Command Code's Provider API
  (`https://api.commandcode.ai/provider/v1/chat/completions`). Key:
  `COMMANDCODE_API_KEY` ONLY — a `user_...` token. (No alias key names: a DeepSeek key
  is NOT a commandcode key, so accepting it would leak that credential to the wrong
  host.) Base/model override: `COMMANDCODE_BASE_URL` / `COMMANDCODE_MODEL`
  (default model `deepseek/deepseek-v4-flash`). NOTE: that endpoint serves OpenAI/OSS
  models; Anthropic (Claude) models on Command Code go through the claude backend
  (`REVIEW_CLAUDE_MODE=api`, `ANTHROPIC_BASE_URL=https://api.commandcode.ai/provider`).
All three resolve their key from the env first, then the shared
`~/.config/review-cli/.env` (the same file the gemini key uses).

## When to use
- Before committing — stage the change and sanity-check it across multiple models in
  parallel (`review diff --staged --task CODE`). The STAGED run is the one that satisfies
  agent-tools' `require-review-before-commit` gate: on passing it writes that gate's marker
  itself, so never `touch` the marker file by hand (an unstaged `review diff` reviews the
  working tree and deliberately leaves the marker alone — it says so on stderr).
- For a hard decision — `review quorum "Q" --task CODE` (settle with cited evidence) or
  `review brainstorm "TOPIC" --task CODE` (explore an open design space across rotating expert roles,
  in a loop). The moderator defaults to opus and falls back to codex/gemini automatically.
- For a quick multi-model second opinion — `review just-ask "Q" --task CODE`.

Pair with `tg` to post the chosen options / pros-cons to Telegram.
---
name: adversarial-verification
description: 'Use when verifying a fix or finding — before claiming "works", "no longer happens", or "always works". Don''t confirm the happy path; try to break it. Build the case where it MUST fail, hunt the counterexample, and prove it with an artifact (output, test run, screenshot) — not "correct by construction".'
---

# Prove it from the opposite side

Confirming that a fix works is the weakest test you can run — you go looking for the
case that passes, you find it, you stop. That's how a fix ships that only ever worked
on the one input you tried. Verification is not "show it works"; it's *try to break it
and fail*. Until you've attacked the claim and it survived, you haven't verified it —
you've reassured yourself.

## Rule

When you verify a fix or a finding, do the opposite of confirming it:

- **Attack the claim.** Build the input where it *must* fail — empty, null, boundary,
  the largest, the malformed, the concurrent. Actively construct the counterexample,
  don't wait for one to wander in.
- **A "no longer happens" / "always works" claim demands a refutation attempt.** Any
  universal claim ("always", "never", "no longer", "every case") is only earned by
  trying to refute it. If you find a counterexample, decide: is it an intended boundary
  or a real bug? If you don't, document *which* cases you actually tried.
- **Proof is an artifact, not a story.** "The helper returns empty", "it's correct by
  construction", "the code clearly does X" are not proofs — they're restated intent.
  A proof is something you can attach: the rendered DOM, the generated output, the test
  run with its assertion, the screenshot. Walk the *real* path (render / generate /
  execute end-to-end), not just the unit boundary the bug might never reach.
- **Name the floor.** State explicitly where the fix does *not* hold — the edge cases,
  the inputs it punts on. A documented boundary is honest; a silent "universally
  works" is a lie waiting to be found in production.

## The two-sided check

For any claim, run both sides — the positive proof *and* the refutation attempt:

```text
// Claim: "after the fix, <Badge/> always renders its children"

// (1) Positive — prove via the real rendered output, not a unit return:
render(<Badge>hi</Badge>)
assert dom.text == "hi"      // proof = the actual DOM, not "the helper returned 'hi'"

// (2) Adversarial — find the input where it is OBLIGED to fail:
render(<Badge>{null}</Badge>)
assert dom.text == ""        // counterexample: "always" is refuted
                             // → decide: intended boundary (floor) or bug?
```

Only side (1) is "it works on the case I picked". Side (2) is verification.

## Where this applies

- **Bug fixes** — reproduce the original failure first, then attack the fix with the
  neighbors of the failing input, not just the one ticket case.
- **"It's gone now" claims** — a flake, a race, a leak said to be fixed. Try to make it
  recur (more load, more iterations, the exact timing) before believing it.
- **Findings in a review or investigation** — before you assert "this branch is
  unreachable" or "this value is never null", construct the path that reaches it.

## Why

Confirmation bias is the default failure mode of self-verification: you test toward the
answer you want. The cheapest counter is to invert the goal — make breaking it the win
condition. What survives a genuine attempt to break it is verified; what you merely
failed to break by not trying is not.

The companion habits: separate the worker from the critic so the attacker isn't the
author (`gan-critic-loop`), and for anything user-visible, capture and *look at* the
real render rather than trusting the code (`visual-proof-cycle`).

exec
/bin/bash -lc "git status --short; git diff -- scripts/host/ha_host_fireplace.py; rg -n 'class FireplaceEndpoints|def (handle|dispatch|controller|validate_event|native_event|_native_event)|invalid_input' scripts/host/ha_host_fireplace.py scripts tests" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 succeeded in 0ms:
A  docs/fireplace-media/2026-12-06/display-mode-repair.json
A  docs/fireplace-media/2026-12-06/youtube-reference-metadata.json
A  docs/kodi-display-and-native-readiness.md
M  docs/living-room-fireplace.md
M  packages/living_room_fireplace.yaml
M  scripts/ci/phone_runtime_artifact.py
M  scripts/host/ha_host_bundle.py
MM scripts/host/ha_host_fireplace.py
M  scripts/host/ha_kodi_fireplace.py
M  scripts/host/ha_kodi_fireplace_policy.py
A  scripts/host/ha_kodi_fireplace_readiness.py
M  scripts/host/ha_kodi_fireplace_rotation.py
M  scripts/host/kodi/service.ha.fireplace/addon.xml
M  scripts/host/kodi/service.ha.fireplace/service.py
M  scripts/host/kodi_fireplaces.json
M  tests/ekf_appliances/test_host_publication_contract.py
A  tests/kodi_fireplace/test_listener_readiness.py
M  tests/kodi_fireplace/test_native_events_addon.py
M  tests/kodi_fireplace/test_phone_native_boundaries.py
M  tests/kodi_fireplace/test_preparation_budget.py
A  tests/kodi_fireplace/test_readiness_legacy_lease.py
A  tests/kodi_fireplace/test_user_selected_catalog.py
M  tests/kodi_fireplace_ha/test_living_room_fireplace.py
diff --git a/scripts/host/ha_host_fireplace.py b/scripts/host/ha_host_fireplace.py
index c4f9fcd..2fd3b4d 100644
--- a/scripts/host/ha_host_fireplace.py
+++ b/scripts/host/ha_host_fireplace.py
@@ -211,16 +211,20 @@ class FireplaceEndpoints:
             self._validate_preference(payload)
             return self.controller().preference(payload.get("source_id"), action)
         if action == "event":
-            event = {key: value for key, value in payload.items() if key != "action"}
-            try:
-                _fireplace_module.FireplaceController.validate_event(event)
-            except ValueError as error:
-                error_message = "invalid_fireplace_event"
-                raise self.invalid_input(error_message) from error
-            return self.controller().native_event(event)
+            return self._native_event(payload)
         error_message = "invalid_fireplace_action"
         raise self.invalid_input(error_message)
 
+    def _native_event(self, payload: dict[str, Any]) -> dict[str, Any]:
+        """Validate the native event before constructing its playback controller."""
+        event = {key: value for key, value in payload.items() if key != "action"}
+        try:
+            _fireplace_module.FireplaceController.validate_event(event)
+        except ValueError as error:
+            error_message = "invalid_fireplace_event"
+            raise self.invalid_input(error_message) from error
+        return self.controller().native_event(event)
+
     def _power_failure(self, outcome: str, error: Exception) -> None:
         """Keep local reconciliation diagnostics from delaying native shutdown."""
         error_class = type(error).__name__
scripts/host/ha_host_fireplace.py:43:class FireplaceEndpoints:
scripts/host/ha_host_fireplace.py:50:        invalid_input: type[Exception],
scripts/host/ha_host_fireplace.py:57:        self.invalid_input = invalid_input
scripts/host/ha_host_fireplace.py:153:    def controller(self) -> Any:
scripts/host/ha_host_fireplace.py:176:            raise self.invalid_input(error_message)
scripts/host/ha_host_fireplace.py:189:            raise self.invalid_input(error_message)
scripts/host/ha_host_fireplace.py:195:            raise self.invalid_input(error_message)
scripts/host/ha_host_fireplace.py:202:                raise self.invalid_input(error_message) from error
scripts/host/ha_host_fireplace.py:216:        raise self.invalid_input(error_message)
scripts/host/ha_host_fireplace.py:218:    def _native_event(self, payload: dict[str, Any]) -> dict[str, Any]:
scripts/host/ha_host_fireplace.py:225:            raise self.invalid_input(error_message) from error
tests/kodi_fireplace/test_native_startup_budget.py:140:    def controller(self, **options: Any) -> Any:
tests/kodi_fireplace/test_preparation_budget.py:100:    def controller(
tests/kodi_fireplace/test_rotation.py:103:    def controller(self) -> Any:
tests/kodi_fireplace/test_phone_real_fireplace.py:129:    def native_event(self, controller, kind: str) -> dict[str, Any]:
tests/kodi_fireplace/test_startup_read_reconciliation.py:27:    def controller(self, **options: Any) -> Any:
tests/kodi_fireplace_ha/test_phone_power_contract.py:175:    def dispatch(self, handler, message) -> None:
tests/plant_care_alerts/test_clear_delivery.py:83:    async def dispatch(self, status, previous, *, clear: bool) -> None:
tests/test_vacuum_voice_engine.py:81:    async def dispatch(self, task: Any, valid: Any, *, context: Any = None) -> None:
tests/test_vacuum_voice_engine.py:438:        async def dispatch(task: Any, valid: Any, *, context: Any = None) -> None:
tests/test_vacuum_voice_engine.py:582:        async def dispatch(task: Any, valid: Any, *, context: Any = None) -> None:
tests/custom_components/home_generative_agent/test_sentinel_notifier.py:113:    async def handle_action(self, action_id: str, payload: dict[str, Any]) -> None:
tests/ekf_appliances/test_kodi_keyboard_provider.py:241:                    self.assertEqual(str(error.exception), "invalid_input")
tests/ekf_appliances/test_universal_remote_dispatch.py:97:        async def handle(call) -> None:
tests/ekf_appliances/test_universal_remote_runtime.py:416:    async def dispatch_captured(self, button: str, at: float) -> None:
scripts/host/ha_kodi_fireplace_events.py:68:    def validate_event(value: dict[str, Any]) -> None:
scripts/host/ha_kodi_fireplace_events.py:123:    def native_event(self, event: dict[str, Any]) -> dict[str, Any]:
scripts/host/ha_host_fireplace.py:43:class FireplaceEndpoints:
scripts/host/ha_host_fireplace.py:50:        invalid_input: type[Exception],
scripts/host/ha_host_fireplace.py:57:        self.invalid_input = invalid_input
scripts/host/ha_host_fireplace.py:153:    def controller(self) -> Any:
scripts/host/ha_host_fireplace.py:176:            raise self.invalid_input(error_message)
scripts/host/ha_host_fireplace.py:189:            raise self.invalid_input(error_message)
scripts/host/ha_host_fireplace.py:195:            raise self.invalid_input(error_message)
scripts/host/ha_host_fireplace.py:202:                raise self.invalid_input(error_message) from error
scripts/host/ha_host_fireplace.py:216:        raise self.invalid_input(error_message)
scripts/host/ha_host_fireplace.py:218:    def _native_event(self, payload: dict[str, Any]) -> dict[str, Any]:
scripts/host/ha_host_fireplace.py:225:            raise self.invalid_input(error_message) from error
scripts/host/ha_host_media_intent.py:961:    def native_event(self, event: dict[str, Any], deadline: float) -> None:
scripts/host/ha_youtube_cast_runtime.py:131:    def handle_error(self, _request: Any, _client_address: Any) -> None:
scripts/host/ha_host_dnsmasq.py:63:        invalid_input: type[Exception],
scripts/host/ha_host_dnsmasq.py:67:        self.router_cmd, self.invalid_input, self.log = (
scripts/host/ha_host_dnsmasq.py:69:            invalid_input,
scripts/host/ha_host_dnsmasq.py:258:            raise self.invalid_input(msg)
scripts/host/ha-host-actions.py:758:        error_message = "invalid_input"
scripts/host/ha-host-actions.py:762:            error_message = "invalid_input"
scripts/host/ha-host-actions.py:765:        error_message = "invalid_input"
scripts/host/ha-host-actions.py:795:        error_message = "invalid_input"
scripts/host/ha-host-actions.py:810:        error_message = "invalid_input"
scripts/host/ha-host-actions.py:816:        error_message = "invalid_input"
scripts/host/ha-host-actions.py:824:        error_message = "invalid_input"
scripts/host/ha_youtube_cast.py:513:    def handle(
scripts/host/ha_youtube_cast_backend.py:882:    def dispatch(self, payload: dict[str, Any]) -> dict[str, Any]:
scripts/host/ha_airplay_receiver.py:812:    def handle_error(self, _request: socket.socket, _client_address: object) -> None:
scripts/host/kodi/plugin.video.hayoutube/default.py:338:def dispatch_request(
scripts/host/ha_host_http.py:161:        def dispatch(
scripts/host/ha_host_http.py:167:        def handle_route(self) -> None:
scripts/host/ha_host_http.py:202:                status = 422 if exc.code == "invalid_input" else 409

exec
/bin/bash -lc "sed -n '1,290p' scripts/host/ha_host_fireplace.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
exec
/bin/bash -lc "sed -n '1,270p' scripts/host/ha_kodi_fireplace_events.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
exec
/bin/bash -lc 'cat /home/ultra/.codex/plugins/cache/openai-curated-remote/superpowers/7.0.1/skills/using-superpowers/references/codex-tools.md' in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
exec
/bin/bash -lc "sed -n '1,270p' scripts/host/ha_host_http.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
exec
/bin/bash -lc "rg -n 'event|invalid|authenticate|token' tests/kodi_fireplace/test_native_events_addon.py tests/kodi_fireplace/test_phone_native_boundaries.py tests/kodi_fireplace/test_host_endpoints.py scripts/host/ha-host-actions.py scripts/host/ha_host_routes.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 exited 2 in 0ms:
rg: tests/kodi_fireplace/test_host_endpoints.py: No such file or directory (os error 2)
rg: scripts/host/ha_host_routes.py: No such file or directory (os error 2)
scripts/host/ha-host-actions.py:115:TOKEN_FILE = CONFIG_DIR / "token"
scripts/host/ha-host-actions.py:481:def _kodi_eventserver_listening(port: int) -> bool:
scripts/host/ha-host-actions.py:598:    """Recheck focus and send each Unicode event once on the existing socket."""
scripts/host/ha-host-actions.py:612:        or not _kodi_eventserver_listening(port)
scripts/host/ha-host-actions.py:707:# authenticated HA provider, never an HA REST command/entity or diagnostic log.
scripts/host/ha-host-actions.py:758:        error_message = "invalid_input"
scripts/host/ha-host-actions.py:762:            error_message = "invalid_input"
scripts/host/ha-host-actions.py:765:        error_message = "invalid_input"
scripts/host/ha-host-actions.py:795:        error_message = "invalid_input"
scripts/host/ha-host-actions.py:810:        error_message = "invalid_input"
scripts/host/ha-host-actions.py:816:        error_message = "invalid_input"
scripts/host/ha-host-actions.py:824:        error_message = "invalid_input"
scripts/host/ha-host-actions.py:916:    """Build one authenticated request for the current session handshake."""
scripts/host/ha-host-actions.py:998:    # The endpoint takes its own fresh token when native shutdown actually begins.
scripts/host/ha-host-actions.py:1628:        error_message = "invalid_mac"
scripts/host/ha-host-actions.py:1638:        error_message = "invalid_ip"
scripts/host/ha-host-actions.py:1647:        error_message = "invalid_ip"
scripts/host/ha-host-actions.py:1656:        error_message = "invalid_name"
scripts/host/ha-host-actions.py:1675:        error_message = "invalid_filter"
scripts/host/ha-host-actions.py:1681:            error_message = "invalid_since"
scripts/host/ha-host-actions.py:1715:        error_message = "router inventory returned invalid JSON"
scripts/host/ha-host-actions.py:1719:        # Preserve the existing RuntimeError response for invalid upstream data.
scripts/host/ha-host-actions.py:1770:        error_message = "invalid_days"
scripts/host/ha-host-actions.py:1773:        error_message = "invalid_days"
scripts/host/ha-host-actions.py:1794:        error_message = "invalid_device"
scripts/host/ha-host-actions.py:1814:        error_message = "invalid_bucket"
scripts/host/ha-host-actions.py:1840:        # Preserve the existing RuntimeError response for invalid upstream data.
scripts/host/ha-host-actions.py:1876:        # Preserve the existing RuntimeError response for invalid upstream data.
scripts/host/ha-host-actions.py:2154:        error_message = "invalid_icon"
scripts/host/ha-host-actions.py:2324:    """Serve the existing authenticated routes and flush private audit records."""
tests/kodi_fireplace/test_phone_native_boundaries.py:67:        (fixture.root / "ha-token").unlink()
tests/kodi_fireplace/test_phone_native_boundaries.py:77:        (fixture.root / "ha-token").unlink()
tests/kodi_fireplace/test_phone_native_boundaries.py:103:        (fixture.root / "ha-token").unlink()
tests/kodi_fireplace/test_phone_native_boundaries.py:200:    def test_invalid_config_start_still_prunes_old_owned_logs(self) -> None:
tests/kodi_fireplace/test_phone_native_boundaries.py:240:    def test_bridge_and_ha_token_requests_ignore_ambient_http_proxy(self) -> None:
tests/kodi_fireplace/test_phone_native_boundaries.py:241:        with tempfile.TemporaryDirectory(prefix="phone-review-token-") as directory:
tests/kodi_fireplace/test_phone_native_boundaries.py:243:            token = home / ".config/ha-host-actions/token"
tests/kodi_fireplace/test_phone_native_boundaries.py:244:            token.parent.mkdir(parents=True)
tests/kodi_fireplace/test_phone_native_boundaries.py:245:            token.write_text("synthetic-private-token")
tests/kodi_fireplace/test_phone_native_boundaries.py:246:            token.chmod(0o600)
tests/kodi_fireplace/test_phone_native_boundaries.py:251:                    {"http_proxy": "http://untrusted.invalid:8128", "no_proxy": ""},
tests/kodi_fireplace/test_phone_native_boundaries.py:259:                            "synthetic-ha-token", connect=lambda _limit: None
tests/kodi_fireplace/test_phone_native_boundaries.py:306:            "ha_kodi_fireplace_events.py",
tests/kodi_fireplace/test_native_events_addon.py:84:        self.assertEqual([event["event"] for event in self.sent], ["started", "ended"])
tests/kodi_fireplace/test_native_events_addon.py:86:            [event["attempt_id"] for event in self.sent], ["attempt-a", "attempt-a"]
tests/kodi_fireplace/test_native_events_addon.py:102:            [event["event"] for event in self.sent], ["started", "replaced"]
tests/kodi_fireplace/test_native_events_addon.py:111:            [event["event"] for event in self.sent], ["started", "paused", "stopped"]
tests/kodi_fireplace/test_native_events_addon.py:120:            [event["event"] for event in self.sent],
tests/kodi_fireplace/test_native_events_addon.py:124:    def test_delivery_uses_existing_same_host_listener_and_private_token(self) -> None:
tests/kodi_fireplace/test_native_events_addon.py:125:        (self.config / "token").write_text("test-only-private-token")
tests/kodi_fireplace/test_native_events_addon.py:135:            self.assertEqual(json.loads(request.kwargs["body"])["event"], "started")
tests/kodi_fireplace/test_native_events_addon.py:137:                request.kwargs["headers"]["X-HA-Host-Token"], "test-only-private-token"
tests/kodi_fireplace/test_native_events_addon.py:148:        self.assertEqual([event["event"] for event in self.sent], ["started", "ended"])
tests/kodi_fireplace/test_native_events_addon.py:149:        self.assertEqual({event["attempt_id"] for event in self.sent}, {"attempt-a"})
tests/kodi_fireplace/test_native_events_addon.py:171:            [event["event"] for event in self.sent], ["started", "replaced"]
tests/kodi_fireplace/test_native_events_addon.py:206:        self.assertNotIn("event", self.sent[0])
tests/kodi_fireplace/test_native_events_addon.py:249:        def deliver(event) -> None:
tests/kodi_fireplace/test_native_events_addon.py:250:            delivered.append(event["event"])
tests/kodi_fireplace/test_native_events_addon.py:251:            controller.native_event(event)
tests/kodi_fireplace/test_native_events_addon.py:252:            controller._drain_events()

 succeeded in 0ms:
# Copyright (C) 2026 alex-mextner
"""Fireplace HTTP glue and bounded Kodi shutdown for the host bridge."""

from __future__ import annotations

import importlib.util
import logging
import re
import threading
import time
import urllib.error
import urllib.parse
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable


_LOGGER = logging.getLogger(__name__)
_MUTATION_METHODS = frozenset({"Player.Open", "Player.Stop", "Player.SetRepeat"})
_MUTATION_TIMEOUT_SECONDS = 8.0
_READ_TIMEOUT_SECONDS = 1.0


def _load_host_module(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(
        name, Path(__file__).with_name(name + ".py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_fireplace_module = _load_host_module("ha_kodi_fireplace")
_manifest_module = _load_host_module("ha_kodi_youtube_manifest")
_readiness_module = _load_host_module("ha_kodi_fireplace_readiness")
FireplaceError = _fireplace_module.FireplaceError
RpcNotDispatchedError = _fireplace_module.RpcNotDispatchedError
ManifestError = _manifest_module.ManifestError


class FireplaceEndpoints:
    """Bind existing controller operations to the bridge's native RPC and config."""

    def __init__(
        self,
        rpc: Callable[..., dict[str, Any]],
        config_dir: Path,
        invalid_input: type[Exception],
        *,
        audit: Callable[..., None] | None = None,
    ) -> None:
        """Capture configured host dependencies without starting playback."""
        self._rpc = rpc
        self.config_dir = config_dir
        self.invalid_input = invalid_input
        self._audit = audit
        self._failure_logged_at: dict[tuple[str, str, str], float] = {}
        self._controller = None
        self._media_rpc = None
        self._lock = threading.Lock()
        self._readiness = _readiness_module.NativeListenerReadiness(
            self.rpc,
            config_dir,
            _fireplace_module.atomic_json,
            RpcNotDispatchedError,
            (_fireplace_module.RpcTransportError,),
        )

    def _audit_rpc(
        self,
        method: str,
        outcome: str,
        started: float,
        error: BaseException | None = None,
    ) -> None:
        """Emit bounded, redacted transport diagnostics through the host audit."""
        if self._audit is None:
            return
        error_class = type(error).__name__ if error is not None else "-"
        if method not in _MUTATION_METHODS:
            key = (method, outcome, error_class)
            failure_log_interval = 5.0
            if (
                started - self._failure_logged_at.get(key, float("-inf"))
                < failure_log_interval
            ):
                return
            self._failure_logged_at[key] = started
        self._audit(
            "fireplace_rpc",
            method=method,
            outcome=outcome,
            elapsed=round(time.monotonic() - started, 3),
            error_class=error_class,
        )

    def rpc(self, method: str, params: dict[str, Any], deadline: float) -> Any:
        """Retain bounded transport and classify uncertain acknowledgements."""
        started = time.monotonic()
        remaining = deadline - started
        if remaining <= 0:
            message = "deadline"
            raise _fireplace_module.RpcNotDispatchedError(message)
        call_timeout = (
            _MUTATION_TIMEOUT_SECONDS
            if method in _MUTATION_METHODS
            else _READ_TIMEOUT_SECONDS
        )
        try:
            response = self._rpc(method, params, timeout=min(call_timeout, remaining))
        except urllib.error.HTTPError as exc:
            self._audit_rpc(method, "rejected", started, exc)
            exc.close()
            message = "rpc_rejected"
            raise FireplaceError(message) from exc
        except OSError as exc:
            self._audit_rpc(method, "transport_unconfirmed", started, exc)
            message = "rpc_transport_unconfirmed"
            raise _fireplace_module.RpcTransportError(message) from exc
        body = response.get("body")
        if (
            not response.get("ok")
            or not isinstance(body, dict)
            or "error" in body
            or "result" not in body
        ):
            self._audit_rpc(method, "rejected", started)
            message = "rpc_unavailable"
            raise FireplaceError(message)
        if method in _MUTATION_METHODS:
            self._audit_rpc(method, "acknowledged", started)
        return body["result"]

    def bind_media_rpc(self, dispatch: Callable[..., Any]) -> None:
        """Bind the shared intent arbiter before recovery can construct a lease."""
        if not callable(dispatch):
            error_message = "invalid_media_dispatch"
            raise TypeError(error_message)
        with self._lock:
            if self._controller is not None:
                error_message = "fireplace_controller_already_created"
                raise RuntimeError(error_message)
            self._media_rpc = dispatch

    def _controller_rpc(
        self, method: str, params: dict[str, Any], deadline: float
    ) -> Any:
        """Route owned operations through admission while rpc stays raw transport."""
        return (self._media_rpc or self.rpc)(method, params, deadline)

    def controller(self) -> Any:
        """Create the existing shared controller once under its lock."""
        with self._lock:
            if self._controller is None:
                self._controller = _fireplace_module.FireplaceController(
                    self._controller_rpc,
                    self.config_dir / "fireplace-owner.json",
                    before_open=self._readiness.prepare,
                )
                self._controller.start_monitor()
            return self._controller

    def _validate_request(self, payload: dict[str, Any]) -> None:
        """Validate a correlated command without constructing the controller."""
        if set(payload) - {"action", "request_id"} or (
            "request_id" in payload
            and (
                not isinstance(payload["request_id"], str)
                or re.fullmatch(r"[A-Za-z0-9_.:+-]{1,96}", payload["request_id"])
                is None
            )
        ):
            error_message = "invalid_fireplace_action"
            raise self.invalid_input(error_message)

    def _validate_preference(self, payload: dict[str, Any]) -> None:
        """Validate the bounded catalog selector for a persistent preference."""
        source_id = payload.get("source_id")
        if set(payload) - {"action", "source_id"} or (
            source_id is not None
            and (
                not isinstance(source_id, str)
                or re.fullmatch(r"[A-Za-z0-9_-]{1,64}", source_id) is None
            )
        ):
            error_message = "invalid_fireplace_action"
            raise self.invalid_input(error_message)

    def command(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate fixed actions before constructing any playback controller."""
        if not isinstance(payload, dict) or not isinstance(payload.get("action"), str):
            error_message = "invalid_fireplace_action"
            raise self.invalid_input(error_message)
        action = payload["action"]
        if action == "listener_ready":
            try:
                accepted = self._readiness.acknowledge(payload)
            except ValueError as error:
                error_message = "invalid_listener_readiness"
                raise self.invalid_input(error_message) from error
            return {"accepted": accepted}
        if action in {"start", "next", "preflight"}:
            self._validate_request(payload)
            controller = self.controller()
            return getattr(controller, action)(payload.get("request_id"))
        if action == "stop" and set(payload) == {"action"}:
            return self.controller().stop()
        if action in {"favorite", "exclude", "normal"}:
            self._validate_preference(payload)
            return self.controller().preference(payload.get("source_id"), action)
        if action == "event":
            return self._native_event(payload)
        error_message = "invalid_fireplace_action"
        raise self.invalid_input(error_message)

    def _native_event(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate the native event before constructing its playback controller."""
        event = {key: value for key, value in payload.items() if key != "action"}
        try:
            _fireplace_module.FireplaceController.validate_event(event)
        except ValueError as error:
            error_message = "invalid_fireplace_event"
            raise self.invalid_input(error_message) from error
        return self.controller().native_event(event)

    def _power_failure(self, outcome: str, error: Exception) -> None:
        """Keep local reconciliation diagnostics from delaying native shutdown."""
        error_class = type(error).__name__
        _LOGGER.warning("Fireplace power %s (%s)", outcome, error_class)
        if self._audit is not None:
            try:
                self._audit(
                    "fireplace_power_stop", outcome=outcome, error_class=error_class
                )
            except Exception as audit_error:  # noqa: BLE001 - diagnostics cannot block power-off.
                _LOGGER.warning(
                    "Fireplace power audit unavailable (%s)", type(audit_error).__name__
                )

    def cancel_for_power(self) -> int | None:
        """Return a local fence token without delaying native power-off on failure."""
        if self._controller is not None:
            try:
                return self._controller.fence_for_power()
            except Exception as exc:  # noqa: BLE001 - native power-off must continue.
                self._power_failure("fence_unavailable", exc)
        return None

    def confirm_power_stopped(self, sequence: int | None) -> None:
        """Settle only the matching, externally confirmed native unit shutdown."""
        if self._controller is not None and sequence is not None:
            try:
                self._controller.confirm_power_stopped(sequence)
            except Exception as exc:  # noqa: BLE001 - native power-off already completed.
                self._power_failure("settlement_unavailable", exc)

    def stop(
        self,
        run: Callable[..., Any],
        running: Callable[[], bool],
        quit_rpc: Callable[[], dict[str, Any]],
        unit: str,
    ) -> dict[str, Any]:
        """Fence delayed media and settle only this confirmed native Kodi shutdown."""
        fence = self.cancel_for_power()
        result = stop_kodi(run, running, quit_rpc, unit)
        if result.get("kodi") in {"stopped", "not_running"}:
            self.confirm_power_stopped(fence)
        return result

    def status(self) -> dict[str, Any]:
        """Return the published snapshot and wake reconciliation asynchronously."""
        controller = self.controller()
        controller.request_observation()
        return controller.status()

    def manifest(self, query: dict[str, list[str]]) -> bytes:
        """Read only the currently authorized manifest generation."""
        return _manifest_module.read_manifest(self.config_dir / "youtube", query)

    def failure_status(self) -> dict[str, Any]:
        """Return existing ownership evidence without creating a controller."""
        return (
            self._controller.status()
            if self._controller is not None
            else {"state": "error"}
        )


 succeeded in 0ms:
"""Native lifecycle and bounded recovery for a durable fireplace controller."""

from __future__ import annotations

import json
import logging
import math
import queue
import re
import threading
import time
from contextlib import suppress
from typing import Any
from uuid import uuid4

REQUEST_ID = re.compile(r"[A-Za-z0-9_.:+-]{1,96}\Z")
HASH = re.compile(r"[a-f0-9]{64}\Z")
NATIVE_EVENTS = {
    "started",
    "ended",
    "stopped",
    "paused",
    "resumed",
    "seek",
    "speed",
    "failed",
    "replaced",
}
MANUAL_EVENTS = {"stopped", "speed", "replaced"}
CONTROL_EVENTS = MANUAL_EVENTS | {"paused", "resumed", "seek"}
EVENT_MAX_AGE = 120.0
EVENT_FUTURE_TOLERANCE = 5.0
MAX_AUTOMATIC_RECOVERIES = 2
MAX_EVENT_IDS = 128
ACTIVE_PROGRESS_CHECK_SECONDS = 30.0
STALL_CONFIRMATION_SECONDS = 30.0
MIN_PROGRESS_SECONDS = 0.25
PENDING_OBSERVATION_INTERVAL = 1.0
PENDING_OBSERVATION_WINDOW = 30.0
_LOGGER = logging.getLogger(__name__)


def seconds(value: dict[str, Any]) -> float:
    """Convert a validated Kodi playback clock to elapsed seconds."""
    parts = [
        value.get(key, 0) for key in ("hours", "minutes", "seconds", "milliseconds")
    ]
    if any(type(part) not in {int, float} or part < 0 for part in parts):
        error_message = "invalid_playback_time"
        raise ValueError(error_message)
    return parts[0] * 3600 + parts[1] * 60 + parts[2] + parts[3] / 1000


class FireplaceEvents:
    """Keep callback scheduling separate from source selection and native ownership."""

    def _reset_automation_after_restart(self) -> None:
        # A restart cannot reconstruct unseen user controls. Only a fresh native
        # started event in this process may arm automatic advancement.
        if self._active is not None:
            self._active["autoplay_armed"] = False
            self._active["native_start_pending"] = False
        for identity in (self._active, self._pending):
            if identity is not None:
                identity.pop("deferred_started", None)

    @staticmethod
    def validate_event(value: dict[str, Any]) -> None:
        """Accept fixed native lifecycle evidence, never URLs or arbitrary RPC."""
        if (
            not isinstance(value, dict)
            or set(value)
            != {
                "event",
                "event_id",
                "attempt_id",
                "file_hash",
                "occurred_at",
                "duration_seconds",
            }
            or not isinstance(value.get("event"), str)
            or value["event"] not in NATIVE_EVENTS
            or any(
                not isinstance(value.get(key), str)
                for key in ("event_id", "attempt_id", "file_hash")
            )
            or not REQUEST_ID.fullmatch(str(value.get("event_id", "")))
            or not REQUEST_ID.fullmatch(str(value.get("attempt_id", "")))
            or not HASH.fullmatch(str(value.get("file_hash", "")))
            or type(value.get("occurred_at")) not in {int, float}
            or not math.isfinite(value["occurred_at"])
            or not -EVENT_FUTURE_TOLERANCE
            <= time.time() - value["occurred_at"]
            <= EVENT_MAX_AGE
            or type(value.get("duration_seconds")) not in {int, float}
            or not math.isfinite(value["duration_seconds"])
            or value["duration_seconds"] < 0
        ):
            error_message = "invalid_fireplace_event"
            raise ValueError(error_message)

    def _event_identity(self, event: dict[str, Any]) -> dict[str, Any] | None:
        identities = [self._active, self._pending, self._advancing_from]
        if self._ended_identity is not None:
            identity, sequence, stamp = self._ended_identity
            if (
                sequence == self._intent_seq
                and time.monotonic() - stamp <= EVENT_MAX_AGE
            ):
                identities.append(identity)
        return next(
            (
                identity
                for identity in identities
                if identity is not None
                and identity.get("attempt_id") == event["attempt_id"]
                and event["file_hash"]
                in {identity.get("file_hash"), identity.get("open_hash")}
            ),
            None,
        )

    def native_event(self, event: dict[str, Any]) -> dict[str, Any]:
        """Queue a native callback without blocking Kodi on source preparation."""
        self.validate_event(event)
        with self._cancel_lock:
            identity = self._event_identity(event)
            if identity is None:
                return {"accepted": False}
            if event["event"] in {
                "stopped",
                "replaced",
            } and self._stopping_identity == (identity, self._intent_seq):
                return {"accepted": True}
            # Player.Open replaces the old player. Its retirement callback belongs
            # to that dispatched replacement, never to the new pending lease.
            if (
                event["event"] in {"stopped", "replaced"}
                and self._opening
                and (
                    identity is self._advancing_from
                    or (
                        identity is self._active
                        and self._pending is not None
                        and self._pending["attempt_id"] != identity["attempt_id"]
                    )
                )
            ):
                return {"accepted": True}
            if event["event"] in CONTROL_EVENTS:
                if event["occurred_at"] < identity.get("latest_control_at", 0):
                    return {"accepted": False}
                self._manual_epoch += 1
                # Manual control during preparation wins before the next Open.
                self._fence_preparation_control(identity, event["event"])
        try:
            self._events.put_nowait(dict(event))
        except queue.Full as error:
            # Lost lifecycle evidence must disable automation, never guess EOF.
            self._manual_epoch += 1
            error_message = "event_queue_full"
            raise self.Error(error_message) from error
        self._wake.set()
        if not self._launch_admitted:
            self.start_monitor()
        return {"accepted": True}

    def _fence_preparation_control(self, identity: dict[str, Any], kind: str) -> None:
        if not self._launching or self._opening:
            return
        if identity is self._advancing_from and kind not in MANUAL_EVENTS:
            self._recovery_control = self._intent_seq, self._manual_epoch
        self._cancelled.set()
        self._write_generation(str(uuid4()))

    def _cancel_watchdog(self, *, reset_sample: bool = True) -> None:
        if self._watchdog is not None:
            self._watchdog.cancel()
        self._watchdog = self._watchdog_token = None
        if reset_sample:
            self._watchdog_sample = None

    def _watchdog_allowed(self, identity: dict[str, Any]) -> bool:
        return (
            identity is self._active
            and identity.get("autoplay_armed")
            and not identity.get("autoplay_paused")
            and not identity.get("manual_intervened")
            and self._event_generation_current(identity)
        )

    def _schedule_watchdog(
        self,
        identity: dict[str, Any],
        delay: float = ACTIVE_PROGRESS_CHECK_SECONDS,
    ) -> None:
        self._cancel_watchdog(reset_sample=False)
        if not self._auto_monitor or not self._watchdog_allowed(identity):
            return
        self._watchdog_token = uuid4().hex
        event = {
            "event": "watchdog",
            "attempt_id": identity["attempt_id"],
            "file_hash": identity["file_hash"],
            "event_id": uuid4().hex,
            "watchdog_token": self._watchdog_token,
            "intent_seq": self._intent_seq,
            "manual_epoch": self._manual_epoch,
        }

        def wake() -> None:
            if not self._watchdog_current(identity, event):
                return
            with suppress(queue.Full):
                self._events.put_nowait(event)
                self._wake.set()
                self.start_monitor()

        # One sparse timer exists only for an armed, unpaused, exact owned video.
        self._watchdog = threading.Timer(max(1.0, delay), wake)
        self._watchdog.daemon = True
        self._watchdog.start()

    def _event_generation_current(self, identity: dict[str, Any]) -> bool:
        try:
            generation = json.loads(self._generation.read_text())
        except (OSError, ValueError):
            return False
        return (
            generation.get("request_id") == identity.get("attempt_id")
            and generation.get("cancelled") is False
            and not self._cancelled.is_set()
            and not self._stop_requested
            and not self._closing.is_set()
        )

    def _settle_event_end(
        self,
        identity: dict[str, Any],
        *,
        failed: bool,
        expected_intent: tuple[int, int] | None = None,
    ) -> tuple[int, int, str | None] | None:
        sequence, epoch = expected_intent or (self._intent_seq, self._manual_epoch)
        self._transition_intent = (sequence, epoch)
        try:
            deadline = time.monotonic() + 8
            players = self._rpc_adapter("Player.GetActivePlayers", {}, deadline)
            if players:
                proof = self._owner.observe(deadline=deadline) if failed else {}
                # Keep the exact owned file during preparation. A guarded Open
                # replaces it directly; an ambiguous native Stop is unnecessary.
                return (
                    (sequence, epoch, None)
                    if proof.get("owned")
                    and proof.get("file_matches")
                    and proof.get("repeat") == "off"
                    and proof.get("state") == "playing"
                    else None
                )
            identity["autoplay_armed"] = False
            if not failed:
                self._delivery_ended = dict(identity)
            self._store()
            if self._transition_intent != (self._intent_seq, self._manual_epoch):
                return None
            stopped = self._owner.settle_idle(deadline=deadline)
            if stopped["owned"] or stopped.get("repeat_superseded"):
                return None
            if self._rpc_adapter("Player.GetActivePlayers", {}, deadline) != []:

 succeeded in 0ms:
## Subagent dispatch requires multi-agent support

Add to your Codex config (`~/.codex/config.toml`):

```toml
[features]
multi_agent = true
```

This enables the multi-agent tools that skills like
`dispatching-parallel-agents` and `subagent-driven-development` use.
Which tools you get depends on the multi-agent version your model
preset selects (current presets run V2; older ones run V1). Trust your
actual tool list over any table — including this one — when they
disagree.

- **Spawning:** give children a clean context with
  `spawn_agent {fork_turns: "none"}`; the default `"all"` copies your
  entire transcript into the child. On Codex 0.145+, role files under
  `~/.codex/agents/` attach to isolated forks via `agent_type`.
  Full-history forks accept `model` and `reasoning_effort` overrides
  (only `agent_type` is refused there) — isolated forks are the SDD
  default for context hygiene, not because overrides require them.
- **Fix rounds:** resume the implementer with `followup_task` — it
  delivers your message, triggers a turn, and transparently reloads a
  child the harness evicted. Never dispatch a fresh implementer on the
  theory that a spawned agent cannot be messaged again; on V2 it
  always can.
- **Lifecycle:** V2 has no `close_agent`. Finished children are
  evicted automatically when slots are needed; leaving them unclosed
  costs nothing. Only V1 sessions have `close_agent` — there, close
  reviewers when their review returns, and close each implementer
  after its task's review passes.
- **Model names:** never copy a model name from a skill, table, or old
  session into `spawn_agent` without checking it against your current
  spawn allowlist — V2 accepts only V2-capable presets and hard-errors
  on the rest.

## Waiting on children

`wait_agent` is an event subscription, not a poll: a long wait wakes
the moment a child produces mailbox activity, with the same latency as
a short one. Short-timeout polling buys nothing and costs a tool call —
and a context rebill — per poll. In measured sessions, roughly
two-thirds of all wait calls were short polls that timed out.

- While you still have local work, do not wait at all. A completed
  child's final answer is pushed into your mailbox and arrives with
  your next turn.
- When you are genuinely idle with children outstanding, wait in
  bounded stretches: `wait_agent` with `timeout_ms` 300000-600000
  (5-10 minutes). After each stretch — wake or timeout — post one
  status line, run `list_agents`, and chase any child that finished
  without reporting. Never stack polls shorter than five minutes; the
  event subscription wakes a bounded stretch just as fast as a short
  one.
- Completion mail cannot wake an idle controller (it is delivered
  without triggering a turn); covering that idle window is
  `wait_agent`'s only job. A stretch that times out with no activity
  is your cue to reconcile, not to shorten the next stretch.

## Model routing on spawns

Every `spawn_agent` you issue — including when you are yourself a
spawned child running a fan-out — sets `model` AND `reasoning_effort`
explicitly, per the Model Selection rules of the skill you are
executing. Setting `model` alone is a trap: the child's effort
silently resets to that model's default, not to yours.

Ask your human partner to add a machine-level backstop to
`~/.codex/config.toml` so any spawn that slips through still routes to
a deliberate tier instead of silently inheriting the session's most
expensive model:

```toml
[agents]
default_subagent_model = "<a mid-tier model from your spawn allowlist>"
default_subagent_reasoning_effort = "medium"
```

## Environment Detection

Skills that create worktrees or finish branches should detect their
environment with read-only git commands before proceeding:

```bash
GIT_DIR=$(cd "$(git rev-parse --git-dir)" 2>/dev/null && pwd -P)
GIT_COMMON=$(cd "$(git rev-parse --git-common-dir)" 2>/dev/null && pwd -P)
BRANCH=$(git branch --show-current)
```

- `GIT_DIR != GIT_COMMON` → already in a linked worktree (skip creation)
- `BRANCH` empty → detached HEAD (cannot branch/push/PR from sandbox)

See `using-git-worktrees` Step 0 and `finishing-a-development-branch`
Step 1 for how each skill uses these signals.

## Codex App Finishing

When the sandbox blocks branch/push operations (detached HEAD in an
externally managed worktree), the agent commits all work and informs
the user to use the App's native controls:

- **"Create branch"** — names the branch, then commit/push/PR via App UI
- **"Hand off to local"** — transfers work to the user's local checkout

The agent can still run tests, stage files, and output suggested branch
names, commit messages, and PR descriptions for the user to copy.

 succeeded in 0ms:
# Copyright (C) 2026 alex-mextner
"""Authenticated host HTTP dispatch shared by the standalone bridge."""

from __future__ import annotations

import hmac
import json
import logging
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler
from typing import Any

CAST_BODY_ROUTES = {
    ("POST", "/kodi/cast"),
    ("POST", "/kodi/cast/event"),
    ("POST", "/kodi/airplay"),
}
CAST_BODY_LIMIT = 32 * 1024
CAST_READ_TIMEOUT = 3


def _require_cast_body(*, condition: bool) -> None:
    if not condition:
        raise ValueError


def _read_cast_body(
    handler: BaseHTTPRequestHandler, error_type: type[Exception]
) -> dict[str, Any]:
    try:
        length = int(handler.headers.get("Content-Length", "0"))
        _require_cast_body(
            condition=0 < length <= CAST_BODY_LIMIT
            and not handler.headers.get("Transfer-Encoding")
        )
        handler.connection.settimeout(CAST_READ_TIMEOUT)
        raw = handler.rfile.read(length)
        _require_cast_body(condition=len(raw) == length)
        value = json.loads(raw)
        _require_cast_body(condition=isinstance(value, dict))
    except (ValueError, TypeError, OSError) as error:
        message = "invalid_cast_body"
        raise error_type(message) from error
    return value


def _send_result(handler: Any, route_key: tuple[str, str], result: Any) -> None:
    if route_key in {
        ("GET", "/kodi/youtube/manifest"),
        ("GET", "/kodi/cast/manifest"),
    }:
        handler.send_response(200)
        handler.send_header("Content-Type", "application/dash+xml")
        handler.send_header("Content-Length", str(len(result)))
        handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        handler.wfile.write(result)
    else:
        handler.send_json(200, {"ok": True, **result})


def _unexpected_payload(path: str, error: Exception) -> tuple[int, dict[str, Any]]:
    if path.startswith(("/kodi/cast", "/kodi/airplay")):
        return 503, {"ok": False, "protocol": 1, "error": "cast_unavailable"}
    return 500, {"ok": False, "error": repr(error)}


def _log_request(handler: Any, fmt: str, args: tuple[Any, ...]) -> None:
    # No query string, request headers, body, stream URL, or credential in logs.
    """Log only the method, path, client address, and status."""
    status = args[1] if len(args) > 1 and fmt.startswith('"%s"') else "event"
    try:
        path = urllib.parse.urlsplit(getattr(handler, "path", "")).path
    except ValueError:
        path = "<invalid>"
    client = getattr(handler, "client_address", ("unknown",))[0]
    logging.getLogger("ha-host-actions").info(
        "%s %s %s status=%s",
        client,
        getattr(handler, "command", "invalid"),
        path,
        status,
    )


def _dispatch(
    handler: Any,
    host: dict[str, Any],
    route_key: tuple[str, str],
    route: Any,
    query: str,
) -> tuple[int, str | None]:
    """Preserve core route responses and bound only the new media protocols."""
    response = host.get("_route_response")
    if response is not None and not route_key[1].startswith(
        ("/kodi/cast", "/kodi/airplay")
    ):
        return response.send(handler, route_key, route, query)
    if route_key in CAST_BODY_ROUTES:
        result = route(handler.read_cast_body())
    elif route_key in host["BODY_ROUTES"]:
        result = route(handler.read_json_body())
    elif route_key in host["QUERY_ROUTES"]:
        result = route(urllib.parse.parse_qs(query))
    else:
        result = route()
    _send_result(handler, route_key, result)
    return 200, None


def make_handler(host: dict[str, Any]) -> type[BaseHTTPRequestHandler]:
    """Bind the existing route namespace without freezing its injectable callbacks."""

    class Handler(BaseHTTPRequestHandler):
        """Serve the existing authenticated routes with sanitized audit records."""

        token = host["read_secret"](host["TOKEN_FILE"])

        def log_message(self, fmt: str, *args: Any) -> None:
            """Log the safe established request fields, even for malformed HTTP."""
            _log_request(self, fmt, args)

        def authorized(self) -> bool:
            """Compare the supplied host token with the configured credential."""
            supplied = self.headers.get("X-HA-Host-Token", "")
            if not self.token:
                return False
            return hmac.compare_digest(supplied, self.token)

        def send_json(self, status: int, payload: dict[str, Any]) -> None:
            """Write the unchanged UTF-8 JSON envelope."""
            body = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode(
                "utf-8"
            )
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def read_json_body(self) -> dict[str, Any]:
            """Decode the existing optional object and preserve its error contract."""
            length = int(self.headers.get("Content-Length", "0") or "0")
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            if not raw:
                return {}
            parsed = json.loads(raw.decode("utf-8"))
            if not isinstance(parsed, dict):
                error_message = "JSON body must be an object"
                # Existing wire contract reports this ValueError as HTTP 500.
                raise ValueError(error_message)  # noqa: TRY004
            return parsed

        def read_cast_body(self) -> dict[str, Any]:
            """Read the bounded phone-only body contract."""
            return _read_cast_body(self, host["CastRejected"])

        def dispatch(
            self, route_key: tuple[str, str], route: Any, query: str
        ) -> tuple[int, str | None]:
            """Dispatch through the established or bounded phone response path."""
            return _dispatch(self, host, route_key, route, query)

        def handle_route(self) -> None:
            """Authorize, dispatch and audit with the established error statuses."""
            started = time.monotonic()
            url = urllib.parse.urlsplit(self.path)
            route_key = (self.command, url.path)
            route = host["ROUTES"].get(route_key)
            label = url.path if route is not None else "unknown"
            status, error_class = 500, None
            try:
                if route is None:
                    status = 404
                    self.send_json(status, {"ok": False, "error": "not_found"})
                    return
                if not self.authorized():
                    status = 403
                    self.send_json(status, {"ok": False, "error": "forbidden"})
                    return
                status = 200
                status, error_class = self.dispatch(route_key, route, url.query)
            except host.get("CastRejected", ()) as exc:
                status, error_class = 409, type(exc).__name__
                self.send_json(status, {"ok": False, "protocol": 1, "error": str(exc)})
            except host["ManifestError"] as exc:
                status, error_class = 404, type(exc).__name__
                self.send_json(status, {"ok": False, "error": str(exc)})
            except host["FireplaceError"] as exc:
                status, error_class = 503, type(exc).__name__
                endpoints = host.get("_fireplace_endpoints")
                proof = (
                    endpoints.failure_status()
                    if endpoints is not None
                    else {"state": "error"}
                )
                self.send_json(status, {**proof, "ok": False, "error": str(exc)})
            except host["KeyboardFailure"] as exc:
                status = 422 if exc.code == "invalid_input" else 409
                error_class = type(exc).__name__
                self.send_json(status, {"ok": False, "error": exc.code})
            except host["InvalidInput"] as exc:
                status, error_class = 400, type(exc).__name__
                self.send_json(status, {"ok": False, "error": str(exc)})
            except Exception as exc:  # noqa: BLE001 - sanitize new phone failures; retain legacy envelope.
                error_class = type(exc).__name__
                status, payload = _unexpected_payload(url.path, exc)
                self.send_json(status, payload)
            finally:
                host["_audit"](
                    "request",
                    route=label,
                    method=self.command,
                    status=status,
                    error_class=error_class,
                    elapsed_ms=round((time.monotonic() - started) * 1000),
                )

        def do_GET(self) -> None:
            """Dispatch the existing GET routes."""
            self.handle_route()

        def do_POST(self) -> None:
            """Dispatch the existing POST routes."""
            self.handle_route()

    return Handler

exec
/bin/bash -lc "sed -n '1,150p' scripts/host/ha_kodi_fireplace.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
exec
/bin/bash -lc 'rg --files tests/kodi_fireplace | head -65' in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
exec
/bin/bash -lc "sed -n '1,150p' tests/kodi_fireplace/test_native_events.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
exec
/bin/bash -lc "rg -n 'fireplace|BODY_ROUTES|ROUTES|ha_host_http' scripts/host/ha-host-actions.py scripts/host/ha_host_route_response.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 exited 2 in 0ms:
rg: scripts/host/ha_host_route_response.py: No such file or directory (os error 2)
scripts/host/ha-host-actions.py:55:            "ha_host_fireplace",
scripts/host/ha-host-actions.py:58:            "ha_host_http",
scripts/host/ha-host-actions.py:67:import ha_host_fireplace as _fireplace_http  # noqa: E402 - verified isolated bundle
scripts/host/ha-host-actions.py:68:import ha_host_http as _http  # noqa: E402 - verified isolated bundle
scripts/host/ha-host-actions.py:93:FireplaceError = _fireplace_http.FireplaceError
scripts/host/ha-host-actions.py:94:RpcNotDispatchedError = _fireplace_http.RpcNotDispatchedError
scripts/host/ha-host-actions.py:95:ManifestError = _fireplace_http.ManifestError
scripts/host/ha-host-actions.py:997:    # Revoke delayed fireplace work before waiting on a bounded phone actor.
scripts/host/ha-host-actions.py:999:    _fireplace_endpoints.cancel_for_power()
scripts/host/ha-host-actions.py:1001:    result = _fireplace_endpoints.stop(run, kodi_running, kodi_jsonrpc_quit, KODI_UNIT)
scripts/host/ha-host-actions.py:2249:_fireplace_endpoints = _fireplace_http.FireplaceEndpoints(
scripts/host/ha-host-actions.py:2252:kodi_fireplace = _fireplace_endpoints.command
scripts/host/ha-host-actions.py:2253:kodi_fireplace_status = _fireplace_endpoints.status
scripts/host/ha-host-actions.py:2254:kodi_youtube_manifest = _fireplace_endpoints.manifest
scripts/host/ha-host-actions.py:2256:ROUTES = {
scripts/host/ha-host-actions.py:2258:    ("GET", "/kodi/fireplace"): kodi_fireplace_status,
scripts/host/ha-host-actions.py:2259:    ("POST", "/kodi/fireplace"): kodi_fireplace,
scripts/host/ha-host-actions.py:2288:BODY_ROUTES = {
scripts/host/ha-host-actions.py:2289:    ("POST", "/kodi/fireplace"),
scripts/host/ha-host-actions.py:2305:QUERY_ROUTES = {
scripts/host/ha-host-actions.py:2314:_route_response = _fireplace_http.RouteResponse(
scripts/host/ha-host-actions.py:2315:    BODY_ROUTES, QUERY_ROUTES, _fireplace_endpoints
scripts/host/ha-host-actions.py:2338:        _fireplace_endpoints.recover(_audit)
scripts/host/ha-host-actions.py:2351:        _fireplace_endpoints.close()

exec
/bin/bash -lc "rg -n 'invalid_fireplace_event|validate_event|FireplaceEndpoints|action.*event|_native_event' tests/kodi_fireplace scripts/host/ha_host_route_response.py scripts/host/ha-host-actions.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 exited 2 in 0ms:
rg: scripts/host/ha_host_route_response.py: No such file or directory (os error 2)
scripts/host/ha-host-actions.py:2249:_fireplace_endpoints = _fireplace_http.FireplaceEndpoints(
tests/kodi_fireplace/test_runtime_review.py:46:        value = endpoints.FireplaceEndpoints(
tests/kodi_fireplace/test_startup_cancellation.py:61:            if isinstance(node, ast.ClassDef) and node.name == "FireplaceEndpoints"
tests/kodi_fireplace/test_review_closeout.py:62:        endpoint = endpoints.FireplaceEndpoints(
tests/kodi_fireplace/test_phone_cast_backend.py:383:    def test_absent_player_is_not_natural_end_without_native_event(self) -> None:
tests/kodi_fireplace/test_media_intent_seam.py:159:        endpoint = module.FireplaceEndpoints(transport, self.root, ValueError)
tests/kodi_fireplace/test_listener_readiness.py:15:import test_native_events_addon as native
tests/kodi_fireplace/test_listener_readiness.py:40:        self.endpoint = self.module.FireplaceEndpoints(
tests/kodi_fireplace/test_listener_readiness.py:130:                self.endpoint.command({"action": "event", **value})
tests/kodi_fireplace/test_native_startup_budget.py:81:        return module.FireplaceEndpoints(

 succeeded in 0ms:
# Copyright (C) 2026 alex-mextner
"""
Verified fireplace playback with durable, narrowly owned repeat cleanup.

No caller-controlled paths or RPC methods cross the HTTP boundary. The observer
only exists while a receipt remains. It never touches an active audio player.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import threading
import time
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import uuid4

if TYPE_CHECKING:
    from collections.abc import Callable

MEDIA_PATH = Path("/home/ultra/KodiLibrary/Ambience/fireplace-fastily-1080p.webm")
MEDIA_SHA256 = "248cc597abdf1e53e3d55ab998e1aadfff3c96f7c48ca2ce30362b74d5959267"
MODES = {"off", "one", "all"}
ABSENCE_GRACE_SECONDS = 2.0
OBSERVATION_MAX_AGE_SECONDS = 5.0
STARTUP_ERROR_CODES = frozenset(
    {
        "asset_unverified",
        "cancelled",
        "content_changed",
        "deadline",
        "invalid_item_state",
        "invalid_player_state",
        "invalid_repeat_state",
        "invalid_speed_state",
        "listener_probe_busy",
        "listener_unavailable",
        "loop_unconfirmed",
        "owner_unreadable",
        "previous_owner_pending",
        "rpc_rejected",
        "rpc_transport_unconfirmed",
        "rpc_unavailable",
        "start_unconfirmed",
        "stop_unconfirmed",
        "stopped",
        "video_properties_unavailable",
    }
)


class FireplaceError(Exception):
    """A safe error code; never include Kodi response bodies or other filenames."""


class RpcNotDispatchedError(FireplaceError):
    """The local deadline/closing guard rejected a call before dispatch."""


class RpcTransportError(FireplaceError):
    """A dispatched RPC has no reliable transport acknowledgement."""


def atomic_json(path: Path, value: object) -> None:
    """Durably replace a private JSON record, including its directory entry."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor, temporary = tempfile.mkstemp(prefix=".fireplace-", dir=path.parent)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "w") as stream:
            json.dump(value, stream, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        Path(temporary).replace(path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if Path(temporary).exists():
            Path(temporary).unlink()


class OwnedPlayback:
    """Maintain a durable repeat lease for one precisely identified video."""

    # Preserve the established dependency-injected constructor API.
    def __init__(  # noqa: PLR0913
        self,
        rpc: Callable[[str, dict[str, Any], float], Any],
        receipt_path: Path,
        *,
        media_path: Path | str = MEDIA_PATH,
        expected_sha256: str = MEDIA_SHA256,
        auto_monitor: bool = True,
        operation_timeout: float = 8.0,
        startup_timeout: float | None = None,
        poll_interval: float = 0.05,
        asset_check: Callable[[], None] | None = None,
        repeat_mode: str = "one",
        before_repeat_migration: Callable[[float], None] | None = None,
    ) -> None:
        """Configure callbacks, budgets and any durable prior repeat lease."""
        if repeat_mode not in MODES:
            error_message = "invalid_repeat_mode"
            raise ValueError(error_message)
        self._repeat_mode = repeat_mode
        self._before_repeat_migration = before_repeat_migration
        self.replacement_idle_repeat = None
        self._rpc_callback = rpc
        self._receipt_path = Path(receipt_path)
        self._media = Path(media_path)
        self._sha = expected_sha256
        self._asset_check = asset_check or self._verify_asset
        self._auto_monitor = auto_monitor
        self._operation_timeout = operation_timeout
        self._startup_timeout = (
            operation_timeout if startup_timeout is None else startup_timeout
        )
        self._poll_interval = poll_interval
        self._starting = False
        self._startup_phase = None
        self._startup_started = None
        self._last_rpc_method = None
        self._lock = threading.RLock()
        self._closing = threading.Event()
        self._thread = None
        self._owner = None
        self._idle_since = None
        self._stop_requested = False
        self._load_error = False
        self._snapshot = self._empty()
        try:
            if self._receipt_path.exists():
                receipt = json.loads(self._receipt_path.read_text())
                self._validate_receipt(receipt)
                self._owner = receipt
                self._snapshot["owned"] = True
                self._snapshot["state"] = "recovering"
        except (OSError, ValueError, TypeError):
            self._load_error = True
            self._snapshot["state"] = "error"

 succeeded in 0ms:
tests/kodi_fireplace/test_owned_playback.py
tests/kodi_fireplace/test_phone_power.py
tests/kodi_fireplace/__init__.py
tests/kodi_fireplace/test_runtime_review.py
tests/kodi_fireplace/test_bridge_dnsmasq_preservation.py
tests/kodi_fireplace/test_rotation_stop_boundaries.py
tests/kodi_fireplace/test_youtube_resolver.py
tests/kodi_fireplace/test_phone_cast.py
tests/kodi_fireplace/test_repeat_mutation_budget.py
tests/kodi_fireplace/test_phone_fireplace_seam.py
tests/kodi_fireplace/test_stall_recovery.py
tests/kodi_fireplace/test_manifest_http.py
tests/kodi_fireplace/test_phone_bridge_client.py
tests/kodi_fireplace/test_phone_native_events.py
tests/kodi_fireplace/test_phone_coordinator.py
tests/kodi_fireplace/test_preflight_launch_thread.py
tests/kodi_fireplace/test_owned_recovery.py
tests/kodi_fireplace/test_resolver_process.py
tests/kodi_fireplace/test_upstream_dash_contract.py
tests/kodi_fireplace/test_youtube_adapter.py
tests/kodi_fireplace/test_phone_cast_upstream.py
tests/kodi_fireplace/test_native_repeat_proof_retry.py
tests/kodi_fireplace/test_smarttube_provider.py
tests/kodi_fireplace/test_rotation_recovery.py
tests/kodi_fireplace/test_phone_native_boundaries.py
tests/kodi_fireplace/test_phone_completed_review.py
tests/kodi_fireplace/test_phone_final_boundaries.py
tests/kodi_fireplace/test_phone_isolated_runtime.py
tests/kodi_fireplace/phone_installation_fixture.py
tests/kodi_fireplace/test_kodi_prestart.py
tests/kodi_fireplace/test_phone_artifact_gate.py
tests/kodi_fireplace/test_native_events_addon.py
tests/kodi_fireplace/test_listener_readiness.py
tests/kodi_fireplace/test_native_startup_budget.py
tests/kodi_fireplace/test_preparation_budget.py
tests/kodi_fireplace/test_readiness_legacy_lease.py
tests/kodi_fireplace/test_phone_bundle_import.py
tests/kodi_fireplace/test_phone_bridge.py
tests/kodi_fireplace/test_rotation.py
tests/kodi_fireplace/test_restoration_return.py
tests/kodi_fireplace/test_source_admission.py
tests/kodi_fireplace/test_phone_http.py
tests/kodi_fireplace/test_native_start_reconciliation.py
tests/kodi_fireplace/test_user_selected_catalog.py
tests/kodi_fireplace/test_phone_pairing_ui.py
tests/kodi_fireplace/phone_endpoint_fixture.py
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py
tests/kodi_fireplace/test_startup_cancellation.py
tests/kodi_fireplace/test_ci_receipt.py
tests/kodi_fireplace/test_review_closeout.py
tests/kodi_fireplace/test_phone_real_fireplace.py
tests/kodi_fireplace/test_late_fireplace_promotion.py
tests/kodi_fireplace/test_phone_isolated_dependency.py
tests/kodi_fireplace/test_phone_cast_prepare.py
tests/kodi_fireplace/test_phone_cast_backend.py
tests/kodi_fireplace/test_natural_advance.py
tests/kodi_fireplace/test_media_intent_seam.py
tests/kodi_fireplace/test_airplay_bridge.py
tests/kodi_fireplace/test_local_asset_attestation.py
tests/kodi_fireplace/test_startup_read_reconciliation.py
tests/kodi_fireplace/test_fireplace_progress_budget.py
tests/kodi_fireplace/test_phone_cast_adapter.py
tests/kodi_fireplace/test_phone_native_lifecycle.py
tests/kodi_fireplace/test_phone_cast_host.py
tests/kodi_fireplace/test_phone_review_regressions.py

 exited 2 in 0ms:
sed: can't read tests/kodi_fireplace/test_native_events.py: No such file or directory

codex
The supplied diff moves the event branch into a helper without changing its operations. I’ve traced authentication and event validation; I’m now checking malformed payloads, validation before controller creation, and callers or tests that depend on the method’s structure.
exec
/bin/bash -lc 'cat tests/kodi_fireplace/test_startup_cancellation.py' in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
exec
/bin/bash -lc "sed -n '1,150p' tests/kodi_fireplace/test_runtime_review.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
exec
/bin/bash -lc 'cat tests/kodi_fireplace/test_listener_readiness.py' in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
exec
/bin/bash -lc "sed -n '1,130p' tests/kodi_fireplace/test_review_closeout.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
exec
/bin/bash -lc "rg -n 'class RouteResponse|def send|def __init__|_cancel_lock' scripts/host/ha_host_fireplace.py scripts/host/ha_kodi_fireplace_rotation.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 succeeded in 0ms:
scripts/host/ha_kodi_fireplace_rotation.py:279:    def __init__(  # noqa: PLR0913, PLR0915
scripts/host/ha_kodi_fireplace_rotation.py:329:        self._cancel_lock = threading.Lock()
scripts/host/ha_kodi_fireplace_rotation.py:607:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:611:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:631:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:652:            with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:684:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:689:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:871:            with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1086:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1099:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1119:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1303:                with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1459:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1502:            with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1568:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1609:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1623:            with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1628:            with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1660:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1676:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1738:            with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1754:            with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1806:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1828:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1844:            with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1870:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1885:            with self._cancel_lock:
scripts/host/ha_host_fireplace.py:46:    def __init__(
scripts/host/ha_host_fireplace.py:308:class RouteResponse:
scripts/host/ha_host_fireplace.py:311:    def __init__(
scripts/host/ha_host_fireplace.py:322:    def send(

 succeeded in 0ms:
# Copyright (C) 2026 alex-mextner
"""Cancel a pending Kodi unit start through the existing projector-off route."""

from __future__ import annotations

import ast
import os
import subprocess
import types
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[2]
BRIDGE = Path(
    os.environ.get(
        "KODI_STARTUP_TEST_BRIDGE", str(ROOT / "scripts/host/ha-host-actions.py")
    )
)


def load_stop_functions() -> types.ModuleType:
    """Exercise exact source functions, including an explicit rollout overlay."""
    tree = ast.parse(BRIDGE.read_text(), filename=str(BRIDGE))
    required = {"kodi_running", "stop_kodi", "projector_off"}
    selected = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name in required | {"_kodi_active_state"}
    ]
    if not required.issubset({node.name for node in selected}):
        message = "bridge stop functions missing"
        raise AssertionError(message)
    module = types.ModuleType("startup_cancellation_bridge")
    module.Any = Any
    module.KODI_UNIT = "kodi.service"
    code = compile(ast.Module(body=selected, type_ignores=[]), str(BRIDGE), "exec")
    exec(code, module.__dict__)  # noqa: S102 - execute only exact selected source functions
    helper_path = BRIDGE.with_name("ha_host_fireplace.py")
    if helper_path.exists():
        module._fireplace_http = load_stop_helpers(helper_path)
    return module


def load_stop_helpers(helper_path: Path) -> types.ModuleType:
    """Load the actual shutdown helper and endpoint delegation without host actors."""
    helper = types.ModuleType("startup_cancellation_helpers")
    tree = ast.parse(helper_path.read_text(), filename=str(helper_path))
    nodes = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name in {"stop_kodi", "_kodi_active_state"}
    ]
    endpoint = next(
        (
            node
            for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "FireplaceEndpoints"
        ),
        None,
    )
    if endpoint is not None:
        nodes.extend(
            method
            for method in endpoint.body
            if isinstance(method, ast.FunctionDef) and method.name == "stop"
        )
    code = compile(ast.Module(body=nodes, type_ignores=[]), str(helper_path), "exec")
    exec(code, helper.__dict__)  # noqa: S102 - exact selected source functions
    return helper


class UnitFixture:
    """Represent systemd phase transitions without executing host commands."""

    def __init__(self, state: str) -> None:
        self.state = state
        self.calls = []
        self.stop_result = 0
        self.after_stop = "inactive"
        self.show_result = 0
        self.before_show = None

    def run(self, argv: list[str], *, timeout: int) -> subprocess.CompletedProcess[str]:
        self.calls.append((argv, timeout))
        if argv == ["systemctl", "is-active", "--quiet", "kodi.service"]:
            result = 0 if self.state in {"active", "reloading"} else 3
            return subprocess.CompletedProcess(argv, result, "", "")
        if argv == [
            "systemctl",
            "show",
            "kodi.service",
            "--property=ActiveState",
            "--value",
        ]:
            if self.before_show is not None:
                self.state, self.before_show = self.before_show, None
            return subprocess.CompletedProcess(
                argv, self.show_result, self.state + "\n", ""
            )
        if argv == ["sudo", "-n", "systemctl", "stop", "kodi.service"]:
            self.state = self.after_stop
            return subprocess.CompletedProcess(argv, self.stop_result, "", "")
        message = "unexpected host command"
        raise AssertionError(message)

    def quit(self) -> dict[str, bool]:
        self.state = "inactive"
        return {"ok": True}


class StartupCancellationTests(unittest.TestCase):
    """Preserve graceful active shutdown while fencing an unfinished unit start."""

    def setUp(self) -> None:
        self.host = load_stop_functions()
        self.host._fireplace_endpoints = types.SimpleNamespace(
            cancel_for_power=Mock(), confirm_power_stopped=Mock()
        )
        self.host._PHONE = types.SimpleNamespace(
            cancel_media_intent=Mock(), confirm_power_stopped=Mock()
        )
        if hasattr(getattr(self.host, "_fireplace_http", None), "stop"):
            self.host._fireplace_endpoints.stop = types.MethodType(
                self.host._fireplace_http.stop, self.host._fireplace_endpoints
            )
        self.unit = UnitFixture("activating")
        self.host.run = self.unit.run
        self.host.kodi_jsonrpc_quit = Mock(side_effect=self.unit.quit)
        self.host.time = types.SimpleNamespace(monotonic=lambda: 0, sleep=Mock())
        if hasattr(self.host, "_fireplace_http"):
            self.host._fireplace_http.time = self.host.time

    def stop_calls(self) -> list:
        return [
            entry
            for entry in self.unit.calls
            if entry[0] == ["sudo", "-n", "systemctl", "stop", "kodi.service"]
        ]

    def test_projector_off_cancels_activating_unit_without_jsonrpc(self) -> None:
        result = self.host.projector_off()["kodi"]
        self.assertEqual(result["kodi"], "stopped")
        self.assertEqual(result["method"], "systemctl_stop")
        self.assertEqual(self.unit.state, "inactive")
        self.assertEqual(len(self.stop_calls()), 1)
        self.host.kodi_jsonrpc_quit.assert_not_called()
        self.host.time.sleep.assert_not_called()
        self.host._PHONE.cancel_media_intent.assert_called_once_with()
        self.host._fireplace_endpoints.confirm_power_stopped.assert_called_once_with(
            self.host._fireplace_endpoints.cancel_for_power.return_value
        )

    def test_still_activating_is_not_reported_as_stopped(self) -> None:
        self.unit.stop_result = 1
        self.unit.after_stop = "activating"
        result = self.host.stop_kodi()
        self.assertEqual(result["kodi"], "stop_requested")
        self.assertEqual(result["systemctl_returncode"], 1)
        self.assertEqual(len(self.stop_calls()), 1)
        self.host.kodi_jsonrpc_quit.assert_not_called()
        self.host._PHONE.cancel_media_intent.assert_called_once_with()
        self.host._fireplace_endpoints.confirm_power_stopped.assert_not_called()

    def test_active_unit_keeps_existing_graceful_shutdown(self) -> None:
        self.unit.state = "active"
        result = self.host.stop_kodi()
        self.assertEqual(result["kodi"], "stopped")
        self.assertEqual(result["method"], "jsonrpc")
        self.host.kodi_jsonrpc_quit.assert_called_once_with()
        self.assertEqual(self.stop_calls(), [])
        self.assertFalse(any(argv[1] == "show" for argv, _ in self.unit.calls))

    def test_start_completing_during_status_read_uses_graceful_shutdown(self) -> None:
        self.unit.before_show = "active"
        result = self.host.stop_kodi()
        self.assertEqual(result["kodi"], "stopped")
        self.assertEqual(result["method"], "jsonrpc")
        self.host.kodi_jsonrpc_quit.assert_called_once_with()
        self.assertEqual(self.stop_calls(), [])

    def test_inactive_and_failed_units_remain_noop(self) -> None:
        for state in ("inactive", "failed"):
            with self.subTest(state=state):
                self.unit.state = state
                self.assertEqual(self.host.stop_kodi(), {"kodi": "not_running"})
        self.assertEqual(self.stop_calls(), [])
        self.host.kodi_jsonrpc_quit.assert_not_called()

    def test_unreadable_activation_state_does_not_claim_stopped(self) -> None:
        self.unit.show_result = 1
        with self.assertRaisesRegex(RuntimeError, "Kodi unit state could not be read"):
            self.host.stop_kodi()
        self.assertEqual(self.stop_calls(), [])
        self.host.kodi_jsonrpc_quit.assert_not_called()

    def test_power_stop_fences_all_media_before_the_native_unit_boundary(self) -> None:
        calls = []
        native = self.host.run
        self.host._PHONE.cancel_media_intent.side_effect = lambda: calls.append(
            "media-fenced"
        )
        self.host._fireplace_endpoints.cancel_for_power.side_effect = lambda: (
            calls.append("fireplace-fenced")
        )

        def run(*args: Any, **kwargs: Any) -> Any:
            calls.append("unit-read-or-stop")
            return native(*args, **kwargs)

        self.host.run = run
        self.host.stop_kodi()
        self.assertEqual(
            calls[:3], ["fireplace-fenced", "media-fenced", "fireplace-fenced"]
        )
        self.assertIn("unit-read-or-stop", calls[3:])
        self.host._PHONE.cancel_media_intent.assert_called_once_with()
        self.assertEqual(self.host._fireplace_endpoints.cancel_for_power.call_count, 2)

 succeeded in 0ms:
"""Exercise reviewed lifecycle boundaries through the actual controller worker."""

from __future__ import annotations

import json
import threading
import time
from typing import Any
from unittest.mock import patch
from uuid import uuid4

import test_rotation as fixtures
import test_source_admission as admission
from test_manifest_http import load

endpoints = load("ha_host_fireplace")


def event(identity, kind) -> dict[str, Any]:
    """Use the native callback schema and exact persisted playback identity."""
    return {
        "event": kind,
        "event_id": uuid4().hex,
        "attempt_id": identity["attempt_id"],
        "file_hash": identity["file_hash"],
        "occurred_at": time.time(),
        "duration_seconds": identity["duration_seconds"],
    }


class RuntimeReviewTests(fixtures.FixtureBase):
    """Keep real ownership, admission, event queue, and observer threads connected."""

    multi = fixtures.RotationCases.multi
    make = admission.AdmissionTests.make

    def wait_for(self, predicate, timeout=3) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(0.01)
        self.fail("controller worker did not settle the expected state")

    def endpoint(self, controller, **options: Any) -> Any:
        value = endpoints.FireplaceEndpoints(
            lambda *_a, **_k: None, self.root, ValueError, **options
        )
        value._controller = controller
        return value

    def test_owned_next_can_fall_back_after_replacement_never_progresses(self) -> None:
        controller = self.multi(operation_timeout=8)
        controller.start("initial")
        native = controller._rpc

        def stall_second(method, params, deadline) -> Any:
            value = native(method, params, deadline)
            if method == "Player.GetProperties" and self.kodi.file == str(
                self.root / "1.webm"
            ):
                value["time"] = {"seconds": 0}
            return value

        controller._rpc = stall_second
        proof = controller.next("replace-with-fallback")
        self.assertEqual(proof["source_id"], "local-2")
        self.assertTrue(proof["progressing"])
        opened = [
            args["item"]["file"]
            for name, args in self.kodi.calls
            if name == "Player.Open"
        ]
        self.assertEqual(
            opened, [str(self.root / (str(i) + ".webm")) for i in range(3)]
        )

    def test_restart_observes_pending_until_native_progress_without_status_poll(
        self,
    ) -> None:
        original = self.multi()
        original.start("survives-restart")
        original.close()
        selection = self.root / "fireplace-selection.json"
        state = json.loads(selection.read_text())
        state["pending"] = {**state["active"], "phase": "opening"}
        state["active"] = None
        selection.write_text(json.dumps(state))
        before = list(self.kodi.calls)
        restored = self.multi(auto_monitor=True)
        restored.native_event(event(restored._pending, "started"))
        self.wait_for(lambda: restored.status()["state"] == "playing")
        self.assertTrue(restored._active["autoplay_armed"])
        self.assertIsNone(json.loads(selection.read_text())["pending"])
        self.assertEqual(restored.status()["request_id"], "survives-restart")
        self.assertFalse(
            [
                name
                for name, _ in self.kodi.calls[len(before) :]
                if name in {"Player.Open", "Player.Stop", "Player.SetRepeat"}
            ]
        )

    def test_started_inside_open_arms_real_worker_and_eof_opens_next(self) -> None:
        controller = self.multi(auto_monitor=True)
        native = controller._rpc

        def notify_started(method, params, deadline) -> Any:
            value = native(method, params, deadline)
            if method == "Player.Open":
                controller.native_event(event(controller._pending, "started"))
            return value

        controller._rpc = notify_started
        controller.start("callback-during-launch")
        self.wait_for(lambda: controller._active.get("autoplay_armed"))
        old = dict(controller._active)
        self.kodi.file, self.kodi.speed = None, 0
        controller.native_event(event(old, "ended"))
        self.wait_for(
            lambda: (
                controller.status().get("source_id") == "local-1"
                and controller.status()["state"] == "playing"
            )
        )
        self.assertEqual(sum(name == "Player.Open" for name, _ in self.kodi.calls), 2)

    def test_one_failed_event_does_not_strand_following_stop_callback(self) -> None:
        controller = self.multi(auto_monitor=True)
        controller.start("events")
        original = controller._store
        failed = False

        def fail_once() -> None:
            nonlocal failed
            if not failed:
                failed = True
                message = "fixture-storage-failure"
                raise OSError(message)
            original()

        with patch.object(controller, "_store", side_effect=fail_once):
            with controller._lock:
                controller.native_event(event(controller._active, "started"))
                controller.native_event(event(controller._active, "stopped"))
            self.wait_for(lambda: controller._active.get("manual_intervened"))
        self.assertTrue(failed)
        self.assertFalse(controller._active["autoplay_armed"])
        self.assertTrue(controller._events.empty())


 succeeded in 0ms:
# Copyright (C) 2026 alex-mextner
"""Require a fresh native callback listener before the one playback dispatch."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import threading
import time
import types
from typing import Any
from unittest.mock import patch

import test_native_events_addon as native
import test_rotation as fixtures
from source_fixtures import reviewed


class ListenerReadinessTests(fixtures.FixtureBase):
    """Exercise the production endpoint, real controller and real native callbacks."""

    def setUp(self) -> None:
        super().setUp()
        path = fixtures.ROOT / "scripts/host/ha_host_fireplace.py"
        spec = importlib.util.spec_from_file_location("readiness_endpoints", path)
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.listener = None
        self.monitor = None
        self.notified = threading.Event()
        self.opened = threading.Event()
        self.failures = []
        self.proofs = []
        self.worker = None
        self.calls = []
        self.received = []
        self.power_allowed = True
        self.on_notify = lambda _params: None
        self.endpoint = self.module.FireplaceEndpoints(
            self.transport, self.root, ValueError
        )

        def admitted(method, params, deadline) -> Any:
            if method == "Player.Open" and not self.power_allowed:
                message = "power_revoked"
                raise self.module.RpcNotDispatchedError(message)
            return self.endpoint.rpc(method, params, deadline)

        self.endpoint.bind_media_rpc(admitted)
        factory = self.module._fireplace_module.FireplaceController
        second = self.root / "second.webm"
        second.write_bytes(b"second distinct fireplace fixture")
        sources = [
            reviewed(
                {
                    "id": "local-room",
                    "kind": "local",
                    "path": str(self.media),
                    "sha256": self.sha,
                    "title": "Real room",
                }
            ),
            reviewed(
                {
                    "id": "second-room",
                    "kind": "local",
                    "path": str(second),
                    "sha256": hashlib.sha256(second.read_bytes()).hexdigest(),
                    "title": "Second room",
                }
            ),
        ]

        def create(rpc, receipt, **options: Any) -> Any:
            return factory(
                rpc,
                receipt,
                sources=sources,
                auto_monitor=False,
                operation_timeout=1,
                progress_interval=0.001,
                poll_interval=0.005,
                **options,
            )

        with patch.object(
            self.module._fireplace_module, "FireplaceController", side_effect=create
        ):
            self.controller = self.endpoint.controller()
        self.controllers.append(self.controller)

    def transport(self, method, params, *, timeout) -> dict[str, Any]:
        self.calls.append((method, dict(params)))
        if method == "JSONRPC.NotifyAll":
            self.notified.set()
            self.on_notify(params)
            if self.monitor is not None:
                self.monitor.onNotification(
                    params["sender"],
                    "Other." + params["message"],
                    json.dumps(params["data"]),
                )
            result = "OK"
        else:
            result = self.kodi.rpc(method, params, time.monotonic() + timeout)
        if method == "Player.Open":
            self.opened.set()
            if self.listener is not None:
                self.listener.file = self.kodi.file
                self.listener.onAVStarted()
        return {"ok": True, "body": {"result": result}}

    def install_listener(self) -> None:
        """Construct the native player first, then announce the fresh listener."""
        path = fixtures.ROOT / "scripts/host/kodi/service.ha.fireplace/service.py"
        spec = importlib.util.spec_from_file_location("readiness_native_service", path)
        service = importlib.util.module_from_spec(spec)
        with patch.dict(
            "sys.modules",
            {"xbmc": types.SimpleNamespace(Player=native.NativePlayer, Monitor=object)},
        ):
            spec.loader.exec_module(service)

        def deliver(value) -> None:
            self.received.append(dict(value))
            if value.get("action") == "listener_ready":
                self.endpoint.command(value)
            else:
                self.endpoint.command({"action": "event", **value})

        self.listener = service.PlaybackEvents(self.root, deliver)
        self.monitor = service.ListenerReadiness(self.root, deliver)
        self.monitor.announce()

    def launch(self, *, automatic=None) -> None:
        def run() -> None:
            try:
                self.proofs.append(
                    self.controller.start(
                        "explicit-fireplace",
                        automatic=automatic,
                        require_owned=automatic is not None,
                    )
                )
            except Exception as error:  # noqa: BLE001 - return worker failures to assertions.
                self.failures.append(error)

        self.worker = threading.Thread(target=run)
        self.worker.start()

    def tearDown(self) -> None:
        if self.worker is not None and self.worker.is_alive():
            self.controller.cancel_preparation(self.controller.preparation_identity())
            self.worker.join(2)
        super().tearDown()

    def assert_no_open(self) -> None:
        self.assertFalse(
            self.opened.is_set(), "Player.Open preceded a fresh native listener"
        )

    def test_delayed_listener_observes_the_only_open_and_arms_from_real_avstart(
        self,
    ) -> None:
        self.launch()
        self.opened.wait(0.08)
        self.assert_no_open()
        self.assertTrue(self.notified.wait(0.2))
        self.install_listener()
        self.worker.join(2)
        self.assertFalse(self.worker.is_alive())
        self.assertEqual(self.failures, [])
        self.assertEqual(sum(method == "Player.Open" for method, _ in self.calls), 1)
        self.controller._drain_events()
        self.assertTrue(self.controller._active["autoplay_armed"])
        self.assertFalse(self.controller._active["native_start_pending"])

    def test_warm_listener_has_no_fixed_delay_and_readiness_is_not_autoplay_proof(
        self,
    ) -> None:
        self.install_listener()
        self.listener.onAVStarted = lambda: None
        started = time.monotonic()
        proof = self.controller.start("warm")
        self.assertLess(time.monotonic() - started, 0.5)
        self.assertTrue(proof["file_matches"])
        self.assertFalse(self.controller._active["autoplay_armed"])
        self.assertEqual(sum(method == "Player.Open" for method, _ in self.calls), 1)

    def test_absent_listener_exhausts_existing_deadline_without_open(self) -> None:
        started = time.monotonic()
        with self.assertRaises(self.module.FireplaceError):
            self.controller.start("absent")
        self.assertLess(time.monotonic() - started, 1.3)
        self.assert_no_open()

    def test_stale_and_malformed_acknowledgements_never_release_the_barrier(
        self,
    ) -> None:
        self.launch()
        self.assertTrue(self.notified.wait(0.3))
        reply = self.endpoint.command(
            {"action": "listener_ready", "challenge": "a" * 32, "listener_id": "b" * 32}
        )
        self.assertFalse(reply["accepted"])
        with self.assertRaises(ValueError):
            self.endpoint.command(
                {
                    "action": "listener_ready",
                    "challenge": "not-a-nonce",
                    "listener_id": "b" * 32,
                }
            )
        self.assert_no_open()
        self.install_listener()
        self.worker.join(2)
        self.assertEqual(self.failures, [])
        self.assertEqual(sum(method == "Player.Open" for method, _ in self.calls), 1)

    def test_cancelled_preparation_during_wait_never_opens(self) -> None:
        self.launch()
        self.assertTrue(self.notified.wait(0.3))
        self.controller.cancel_preparation(self.controller.preparation_identity())
        self.install_listener()
        self.worker.join(2)
        self.assertFalse(self.worker.is_alive())
        self.assertTrue(self.failures)
        self.assert_no_open()

    def test_new_foreign_file_during_readiness_is_preserved(self) -> None:
        self.launch()
        self.assertTrue(self.notified.wait(0.3))
        self.kodi.file, self.kodi.speed = "/private/new-human-film.mkv", 1
        self.install_listener()
        self.worker.join(2)
        self.assertTrue(self.failures)
        self.assert_no_open()
        self.assertEqual(self.kodi.file, "/private/new-human-film.mkv")

    def test_same_file_seek_cancels_automatic_readiness_before_second_open(
        self,
    ) -> None:
        self.install_listener()
        self.controller.start("initial")
        self.controller._drain_events()
        self.assertTrue(self.controller._active["autoplay_armed"])
        initial_file = self.kodi.file
        automatic = self.controller._intent_seq, self.controller._manual_epoch, None
        waiting_monitor, self.monitor = self.monitor, None
        self.notified.clear()
        self.launch(automatic=automatic)
        self.assertTrue(self.notified.wait(0.3))
        self.listener.onPlayBackSeek(60000, 1000)
        waiting_monitor.announce()
        self.worker.join(2)
        self.assertFalse(self.worker.is_alive())
        self.assertTrue(self.failures)
        self.assertEqual(sum(method == "Player.Open" for method, _ in self.calls), 1)
        self.assertEqual(self.kodi.file, initial_file)
        self.assertEqual(self.kodi.speed, 1)

    def test_readiness_read_timeouts_preserve_the_existing_owned_recording(
        self,
    ) -> None:
        self.install_listener()
        self.controller.start("initial-owned")
        original_file = self.kodi.file
        rpc = self.endpoint._readiness.rpc
        for failed_snapshot in (1, 2):
            with self.subTest(failed_snapshot=failed_snapshot):
                snapshots = 0

                def outage(method, params, deadline, *, fail_at=failed_snapshot) -> Any:
                    nonlocal snapshots
                    if method == "Player.GetActivePlayers":
                        snapshots += 1
                        if snapshots == fail_at:
                            message = "rpc_transport_unconfirmed"
                            raise self.module._fireplace_module.RpcTransportError(
                                message
                            )
                    return rpc(method, params, deadline)

                before = len(self.calls)
                with (
                    patch.object(self.endpoint._readiness, "rpc", side_effect=outage),
                    self.assertRaises(self.module.FireplaceError),
                ):
                    self.controller.next(f"readiness-read-outage-{failed_snapshot}")
                self.assertEqual(snapshots, failed_snapshot)
                self.assertEqual(self.kodi.file, original_file)
                self.assertEqual(self.kodi.speed, 1)
                self.assertFalse(
                    [
                        method
                        for method, _ in self.calls[before:]
                        if method in {"Player.Open", "Player.Stop", "Player.SetRepeat"}
                    ]
                )
                self.assertFalse(
                    (self.root / "fireplace-listener-challenge.json").exists()
                )

    def test_power_revocation_after_ready_still_blocks_native_dispatch(self) -> None:
        self.install_listener()
        self.on_notify = lambda _params: setattr(self, "power_allowed", False)
        with self.assertRaises(self.module.FireplaceError):
            self.controller.start("power-revoked")
        self.assertTrue(
            any(value.get("action") == "listener_ready" for value in self.received)
        )
        self.assert_no_open()

    def test_completed_challenge_cannot_be_replayed(self) -> None:
        self.install_listener()
        self.controller.start("completed")
        previous = next(
            value for value in self.received if value.get("action") == "listener_ready"
        )
        self.assertFalse(self.endpoint.command(previous)["accepted"])
        self.assertFalse((self.root / "fireplace-listener-challenge.json").exists())

    def native_players(
        self,
        *,
        background_audio: bool = False,
        player_id: int = 2,
        kind: str = "picture",
    ) -> dict[int, dict[str, Any]]:
        """Model reported playlist IDs independently from each native media type."""
        players = {
            player_id: {
                "file": "/fixture/one-picture.jpg",
                "speed": 1,
                "type": kind,
                "repeat": "off",
            }
        }
        if background_audio:
            players[0] = {
                "file": "/fixture/background.flac",
                "speed": 1,
                "type": "audio",
                "repeat": "off",
            }
        original = self.kodi.rpc
        enumerations = 0

        def rpc(method, params, deadline) -> Any:
            nonlocal enumerations
            if method == "Player.Open":
                players.clear()
            if players and method == "Player.GetActivePlayers":
                enumerations += 1
                values = [
                    {"playerid": ident, "type": value["type"]}
                    for ident, value in players.items()
                ]
                return values if enumerations % 2 else list(reversed(values))
            if params.get("playerid") in players:
                value = players[params["playerid"]]
                if method == "Player.GetItem":
                    return {"item": {"file": value["file"]}}
                if method == "Player.GetProperties":
                    return {"speed": value["speed"], "repeat": value["repeat"]}
            return original(method, params, deadline)

        self.kodi.rpc = rpc
        return players

    def _assert_slideshow_start(self, *, background_audio: bool) -> None:
        self.native_players(background_audio=background_audio)
        self.install_listener()
        proof = self.controller.start("from-slideshow")
        self.assertTrue(proof["file_matches"])
        self.assertEqual(sum(method == "Player.Open" for method, _ in self.calls), 1)
        self.assertTrue(
            any(value.get("action") == "listener_ready" for value in self.received)
        )
        self.assertFalse(any(method == "Player.Stop" for method, _ in self.calls))

    def test_explicit_start_can_replace_a_picture_slideshow(self) -> None:
        self._assert_slideshow_start(background_audio=False)

    def test_slideshow_and_background_audio_are_one_stable_readiness_snapshot(
        self,
    ) -> None:
        self._assert_slideshow_start(background_audio=True)

    def test_new_human_picture_during_readiness_is_preserved(self) -> None:
        players = self.native_players()
        self.install_listener()
        self.on_notify = lambda _params: players[2].update(
            file="/fixture/new-human-picture.jpg"
        )
        with self.assertRaises(self.module.FireplaceError):
            self.controller.start("picture-changed")
        self.assert_no_open()
        self.assertEqual(players[2]["file"], "/fixture/new-human-picture.jpg")
        self.assertFalse(any(method == "Player.Stop" for method, _ in self.calls))

    def test_background_audio_pause_during_readiness_is_preserved(self) -> None:
        players = self.native_players(background_audio=True)
        self.install_listener()
        self.on_notify = lambda _params: players[0].update(speed=0)
        with self.assertRaises(self.module.FireplaceError):
            self.controller.start("soundtrack-paused")
        self.assert_no_open()
        self.assertEqual(players[0]["speed"], 0)
        self.assertFalse(any(method == "Player.Stop" for method, _ in self.calls))

    def _assert_nondefault_player_id_start(self, player_id: int, kind: str) -> None:
        self.native_players(player_id=player_id, kind=kind)
        self.install_listener()
        proof = self.controller.start("nondefault-native-playlist")
        self.assertTrue(proof["file_matches"])
        self.assertEqual(sum(method == "Player.Open" for method, _ in self.calls), 1)

    def test_explicit_start_can_replace_audio_on_playlist_one(self) -> None:
        self._assert_nondefault_player_id_start(1, "audio")

    def test_explicit_start_can_replace_video_on_playlist_zero(self) -> None:
        self._assert_nondefault_player_id_start(0, "video")

    def test_repeat_change_during_next_readiness_preserves_the_old_recording(
        self,
    ) -> None:
        self.install_listener()
        self.controller.start("initial-owned")
        original_file = self.kodi.file
        self.on_notify = lambda _params: setattr(self.kodi, "repeat", "all")
        before = len(self.calls)
        with self.assertRaises(self.module.FireplaceError):
            self.controller.next("human-repeat-during-next")
        self.assertEqual(self.kodi.file, original_file)
        self.assertEqual(self.kodi.speed, 1)
        self.assertEqual(self.kodi.repeat, "all")
        self.assertFalse(
            [
                method
                for method, _ in self.calls[before:]
                if method in {"Player.Open", "Player.Stop", "Player.SetRepeat"}
            ]
        )

    def test_background_audio_repeat_change_during_readiness_is_preserved(
        self,
    ) -> None:
        players = self.native_players(background_audio=True)
        self.install_listener()
        self.on_notify = lambda _params: players[0].update(repeat="all")
        with self.assertRaises(self.module.FireplaceError):
            self.controller.start("soundtrack-repeat-changed")
        self.assert_no_open()
        self.assertEqual(players[0]["repeat"], "all")
        self.assertFalse(any(method == "Player.Stop" for method, _ in self.calls))

 succeeded in 0ms:
# Copyright (c) 2026 alex-mextner
"""Reproduce reviewed lifecycle failures through real owners and native callbacks."""

from __future__ import annotations

import json
import subprocess
import threading
import time
from typing import Any
from unittest.mock import patch

import test_rotation as fixtures
import test_source_admission as admission
import test_stall_recovery as stalls
from test_manifest_http import bridge
from test_runtime_review import event

endpoints = bridge._fireplace_http


class AdmissionLock:
    """Observe a power thread reaching the real admission lock, without sleep races."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.power_waiting = threading.Event()

    def __enter__(self) -> None:
        """Signal the observed thread before acquiring the actual lock."""
        if threading.current_thread().name == "fixture-power":
            self.power_waiting.set()
        self.lock.acquire()

    def __exit__(self, *_args: object) -> None:
        """Release the actual lock after the observed critical section."""
        self.lock.release()


class ReviewCloseoutTests(fixtures.FixtureBase):
    """Keep selection, repeat ownership, public requests and event processing joined."""

    multi = fixtures.RotationCases.multi
    make = admission.AdmissionTests.make
    begin = stalls.SilentStallTests.begin
    event = stalls.SilentStallTests.event
    deliver = stalls.SilentStallTests.deliver
    advance = stalls.SilentStallTests.advance
    opens = stalls.SilentStallTests.opens

    def setUp(self) -> None:
        super().setUp()
        self.kodi = stalls.ClockKodi()
        self.timers = stalls.Timers()
        timer = patch.object(
            fixtures.fireplace._rotation.threading, "Timer", self.timers.timer
        )
        timer.start()
        self.addCleanup(timer.stop)

    def endpoint(self, controller) -> Any:
        endpoint = endpoints.FireplaceEndpoints(
            lambda *_a, **_k: None, self.root, ValueError
        )
        endpoint._controller = controller
        return endpoint

    def test_one_failed_watchdog_read_preserves_eof_permission_and_retries(
        self,
    ) -> None:
        controller = self.begin()
        native = controller._rpc
        failed = False

        def outage(method, params, deadline) -> Any:
            nonlocal failed
            if method == "Player.GetProperties" and not failed:
                failed = True
                message = "fixture diagnostic read outage"
                raise OSError(message)
            return native(method, params, deadline)

        controller._rpc = outage
        self.advance(controller)
        self.assertTrue(failed)
        self.assertTrue(controller._active["autoplay_armed"])
        self.assertEqual(controller.status()["state"], "playing")
        self.assertIsNone(controller.status()["error"])
        before = len(self.kodi.calls)
        self.advance(controller)
        self.assertGreater(len(self.kodi.calls), before)
        identity = dict(controller._active)
        self.kodi.file, self.kodi.speed = None, 0
        controller.native_event(event(identity, "ended"))
        controller._drain_events()
        self.assertEqual(self.opens(), 2)
        self.assertEqual(controller.status()["source_id"], "local-1")

    def test_resume_read_outage_does_not_latch_paused_for_the_remaining_recording(
        self,
    ) -> None:
        controller = self.begin()
        self.kodi.speed = 0
        self.deliver(controller, "paused")
        native = controller._rpc
        failed = False

        def outage(method, params, deadline) -> Any:
            nonlocal failed
            if method == "Player.GetProperties" and not failed:
                failed = True
                message = "fixture resume observation outage"
                raise OSError(message)
            return native(method, params, deadline)

        self.kodi.speed = 1
        controller._rpc = outage
        self.deliver(controller, "resumed")
        self.assertTrue(failed)
        self.assertTrue(controller._active["autoplay_armed"])
        self.assertFalse(controller._active["autoplay_paused"])
        self.advance(controller)
        identity = dict(controller._active)
        self.kodi.file, self.kodi.speed = None, 0
        controller.native_event(event(identity, "ended"))
        controller._drain_events()
        self.assertEqual(self.opens(), 2)

    def test_failed_next_rearms_the_preserved_recording_watchdog(self) -> None:
        controller = self.begin()

exec
/bin/bash -lc "python3 -B - <<'PY'
import ast
import concurrent.futures
import copy
import importlib.util
import queue
import subprocess
import threading
import time
import types
from pathlib import Path
from unittest.mock import patch

path = Path('scripts/host/ha_host_fireplace.py').resolve()
spec = importlib.util.spec_from_file_location('review_endpoint', path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
old_source = subprocess.check_output(['git', 'show', ':scripts/host/ha_host_fireplace.py'], text=True)
old_tree = ast.parse(old_source)
old_class = next(n for n in old_tree.body if isinstance(n, ast.ClassDef) and n.name == 'FireplaceEndpoints')
namespace = dict(module.__dict__)
exec(compile(ast.Module(body=[old_class], type_ignores=[]), str(path), 'exec'), namespace)
Old = namespace['FireplaceEndpoints']
New = module.FireplaceEndpoints
new_class = next(n for n in ast.parse(path.read_text()).body if isinstance(n, ast.ClassDef) and n.name == 'FireplaceEndpoints')
old_command = next(n for n in old_class.body if isinstance(n, ast.FunctionDef) and n.name == 'command')
old_event = next(n for n in ast.walk(old_command) if isinstance(n, ast.If) and ast.unparse(n.test) == \"action == 'event'\")
helper = next(n for n in new_class.body if isinstance(n, ast.FunctionDef) and n.name == '_native_event')
assert ast.dump(ast.Module(body=old_event.body, type_ignores=[]), include_attributes=False) == ast.dump(ast.Module(body=helper.body[1:], type_ignores=[]), include_attributes=False)
print('PASS: extracted helper AST exactly matches the original event branch')

stamp = time.time()
base = dict(action='event', event='started', event_id='event-1', attempt_id='attempt-1', file_hash='a'*64, occurred_at=stamp, duration_seconds=10.0)
class InvalidInput(Exception):
    pass

def invoke(cls, payload):
    endpoint = cls.__new__(cls)
    endpoint.invalid_input = InvalidInput
    calls = []
    def native_event(event):
        calls.append(('native_event', copy.deepcopy(event)))
        module._fireplace_module.FireplaceController.validate_event(event)
        return {'accepted': True}
    def controller():
        calls.append(('controller',))
        return types.SimpleNamespace(native_event=native_event)
    endpoint.controller = controller
    original = copy.deepcopy(payload)
    try:
        result = ('return', endpoint.command(payload))
    except Exception as error:
        result = ('error', type(error).__name__, str(error))
    assert payload == original or repr(payload) == repr(original), 'payload mutation'
    return result, calls

cases = [(None, False), ([], False), ({}, False), ({'action': None}, False), ({'action': ['event']}, False), ({'action': 'event'}, False), (base, True)]
for key in base:
    if key "'!= '"'action':
        value = dict(base)
        del value[key]
        cases.append((value, False))
values = [None, False, True, 0, -1, 1.5, '', [], {}, ['started'], 'a'*1000, '../token', 'http://127.0.0.1:8123/api', '"'$(id)'"', \"'; DROP TABLE x;--\", '<script>alert(1)</script>', 'x\\nAuthorization: secret', float('nan'), float('inf')]
for key in base:
    for value in values:
        candidate = {**base, key: value}
        cases.append((candidate, None))
for key in ('url', 'path', 'method', 'params', 'token', '__class__', '_native_event'):
    cases.append(({**base, key: 'http://169.254.169.254/latest/meta-data/'}, False))
for when in (stamp-121, stamp+6, stamp-120, stamp+5):
    cases.append(({**base, 'occurred_at': when}, when in (stamp-120, stamp+5)))
for event in ('started', 'ended', 'stopped', 'paused', 'resumed', 'seek', 'speed', 'failed', 'replaced'):
    cases.append(({**base, 'event': event}, True))
with patch('time.time', return_value=stamp):
    for payload, expected in cases:
        before = invoke(Old, payload)
        after = invoke(New, payload)
        assert before == after, (payload, before, after)
        if expected is not None:
            assert (after[0][0] == 'return') is expected, (payload, after)
        if after[0][0] == 'error':
            assert after[1] == [], (payload, 'controller created for rejected event')
print(f'PASS: {len(cases)} differential cases; missing/null/wrong types, timestamp bounds, nonfinite numbers, injected URLs/paths/RPC/headers, input immutability and rejection before construction')

Controller = module._fireplace_module.FireplaceController
native = Controller.__new__(Controller)
native._cancel_lock = threading.Lock()
native._active = dict(attempt_id='attempt-1', file_hash='a'*64, latest_control_at=0)
native._pending = native._advancing_from = native._ended_identity = None
native._intent_seq = 0
native._stopping_identity = None
native._opening = native._launching = False
native._manual_epoch = 0
native._events = queue.Queue(maxsize=256)
native._wake = threading.Event()
native._launch_admitted = True
endpoint = New.__new__(New)
endpoint.invalid_input = InvalidInput
endpoint.controller = lambda: native
with patch('time.time', return_value=stamp):
    assert endpoint.command({**base, 'attempt_id': 'foreign'}) == {'accepted': False}
    assert endpoint.command({**base, 'file_hash': 'b'*64}) == {'accepted': False}
    assert native._events.empty()
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(lambda i: endpoint.command({**base, 'event_id': f'event-{i}'}), range(128)))
    assert all(r == {'accepted': True} for r in results)
    queued = [native._events.get_nowait() for _ in range(128)]
    assert len({v['event_id'] for v in queued}) == 128
    assert all('action' not in v for v in queued)
print('PASS: real native_event rejects foreign attempt/hash; 128 concurrent requests queue distinct event objects without action leakage')

created = []
class Probe:
    validate_event = staticmethod(Controller.validate_event)
    def __init__(self, *args, **kwargs):
        created.append(self)
    def start_monitor(self):
        pass
    def native_event(self, event):
        return {'accepted': True}
endpoint = New.__new__(New)
endpoint.invalid_input = InvalidInput
endpoint._lock = threading.Lock()
endpoint._controller = None
endpoint.config_dir = Path('/unused-review-path')
endpoint._readiness = types.SimpleNamespace(prepare=lambda: None)
with patch.object(module._fireplace_module, 'FireplaceController', Probe), patch('time.time', return_value=stamp):
    with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(lambda i: endpoint.command({**base, 'event_id': f'creation-{i}'}), range(128)))
assert len(created) == 1 and all(r == {'accepted': True} for r in results)
print('PASS: 128 concurrent first events construct exactly one controller under the production controller lock')
PY" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 succeeded in 13ms:
PASS: extracted helper AST exactly matches the original event branch
PASS: 166 differential cases; missing/null/wrong types, timestamp bounds, nonfinite numbers, injected URLs/paths/RPC/headers, input immutability and rejection before construction
PASS: real native_event rejects foreign attempt/hash; 128 concurrent requests queue distinct event objects without action leakage
PASS: 128 concurrent first events construct exactly one controller under the production controller lock

codex
No actionable findings in the supplied diff.

Checked:

- **Malformed events:** Ran 166 old/new comparisons covering missing fields, nulls, wrong types, nonfinite numbers, and timestamp boundaries. Behavior matched; rejected payloads never constructed a controller.
- **Injection, traversal, and SSRF:** Probed URL, path, RPC, and header-like inputs. The fixed event schema rejected injected fields and invalid identifiers before dispatch.
- **Authentication and ownership:** Traced HTTP authentication before endpoint dispatch. Exercised the real controller with foreign attempt IDs and file hashes; both returned `accepted: False` without queuing events.
- **Concurrency:** Ran 128 simultaneous event submissions; all queued distinct events without leaking `action`. Another 128 simultaneous first requests constructed exactly one controller under the existing lock.
- **Extraction regressions:** Confirmed the helper’s executable AST exactly matches the original event branch, preserving validation order, exception translation, and return behavior. Inputs remained unmodified.

Verification used an in-memory harness; no files were edited.
tokens used
47,804

---

## Sol-consistency [consistency] [ok]

`/home/ultra/.local/bin/codex exec -s read-only -C /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206 --ephemeral -m gpt-6.1-sol -c model_reasoning_effort="high" -`

CLEAN — no actionable findings in the supplied diff.

Checked:

- **Malformed/adversarial input:** 30 cases covering missing fields, wrong types, stale/future timestamps, NaN/infinity, traversal strings, and injected URL/path fields were rejected before controller access.
- **Concurrency:** 100 simultaneous calls preserved independent event dictionaries and identities.
- **Contract regressions:** All nine event kinds preserved responses and input payloads; controller exceptions propagated unchanged.
- **Authentication and integration:** Traced the authenticated HTTP route, Kodi caller, controller inheritance, and test loaders; extraction introduces no bypass or dangling reference.
- **Behavior equivalence:** Inlining the helper reproduces the previous class AST exactly, preserving validation order, exception handling, and controller dispatch.

Checks ran in memory without modifying files.

stderr:
OpenAI Codex v0.163.0
--------
workdir: /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
model: gpt-6.1-sol
provider: openai
approval: on-request
sandbox: read-only
reasoning effort: high
reasoning summaries: none
session id: 01a24ccf-723f-7962-99b1-16d4c804ab42
--------
user
Review this uncommitted git diff for bugs, regressions, security issues, and missing tests. Before concluding the diff is fine, actively try to find a way it is WRONG: walk through concrete failure scenarios (edge cases, concurrent access, malformed or adversarial input, a caller/integration point you haven't traced) and genuinely attempt to break the change, rather than skimming it for obviously bad code. Only report 'no issues' after you have tried specific scenarios and failed to break it — a skim is not a review.

Every verdict must show that work, not just an opinion:
- A FINDING must cite file:line and describe a concrete failure scenario — the input or state that triggers it and what goes wrong.
- A CLEAN verdict (no findings) must explicitly state which specific failure modes you checked and why each is ruled out, e.g. 'checked: race condition on concurrent writes to X — none found, guarded by a lock at Y; checked: injection via the user-supplied Z — sanitized before use at W'. A bare 'looks good' or 'no issues found' with no such statement is not an acceptable answer.

Return only actionable findings (or the clean-verdict statement above). Do not edit files.

Additional focus selected for this diff:
- Focus specifically on SECURITY: injection, broken authn/authz, secret handling, unsafe deserialization, path traversal, and SSRF. Think like a security-paranoid reviewer: assume the worst actor and the worst case, and actively probe every input, trust boundary, and secret-handling path for a way to break it before concluding the change is safe. Flag exploitable issues, not theoretical ones.
- Focus specifically on CORRECTNESS: logic bugs, regressions, edge cases, null/undefined handling, async/await and race conditions, off-by-one errors, and incorrect control flow. Skip style and naming.

Focus specifically on CROSS-FILE CONSISTENCY: dead or dangling references, contract drift between caller and callee, mismatched signatures, and whole-repo coherence. Use the broad context to catch things a single-file view misses.

Use high reasoning effort.

```diff
diff --git a/scripts/host/ha_host_fireplace.py b/scripts/host/ha_host_fireplace.py
index c4f9fcd..2fd3b4d 100644
--- a/scripts/host/ha_host_fireplace.py
+++ b/scripts/host/ha_host_fireplace.py
@@ -211,16 +211,20 @@ class FireplaceEndpoints:
             self._validate_preference(payload)
             return self.controller().preference(payload.get("source_id"), action)
         if action == "event":
-            event = {key: value for key, value in payload.items() if key != "action"}
-            try:
-                _fireplace_module.FireplaceController.validate_event(event)
-            except ValueError as error:
-                error_message = "invalid_fireplace_event"
-                raise self.invalid_input(error_message) from error
-            return self.controller().native_event(event)
+            return self._native_event(payload)
         error_message = "invalid_fireplace_action"
         raise self.invalid_input(error_message)
 
+    def _native_event(self, payload: dict[str, Any]) -> dict[str, Any]:
+        """Validate the native event before constructing its playback controller."""
+        event = {key: value for key, value in payload.items() if key != "action"}
+        try:
+            _fireplace_module.FireplaceController.validate_event(event)
+        except ValueError as error:
+            error_message = "invalid_fireplace_event"
+            raise self.invalid_input(error_message) from error
+        return self.controller().native_event(event)
+
     def _power_failure(self, outcome: str, error: Exception) -> None:
         """Keep local reconciliation diagnostics from delaying native shutdown."""
         error_class = type(error).__name__

```
warning: Codex could not find bubblewrap on PATH. Install bubblewrap with your OS package manager. See the sandbox prerequisites: https://developers.openai.com/codex/concepts/sandboxing#prerequisites. Codex will use the bundled bubblewrap in the meantime.
2026-12-06T19:23:14.294618Z ERROR rmcp::transport::worker: worker quit with fatal: Transport channel closed, when AuthRequired(AuthRequiredError { www_authenticate_header: "Bearer realm=\"OAuth\", resource_metadata=\"https://mcp.notion.com/.well-known/oauth-protected-resource/mcp\", scope=\"default\"" })
2026-12-06T19:23:14.441321Z ERROR rmcp::transport::worker: worker quit with fatal: Transport channel closed, when AuthRequired(AuthRequiredError { www_authenticate_header: "Bearer error=\"invalid_token\", error_description=\"No authorization provided\", resource_metadata=\"https://mcp.neon.tech/.well-known/oauth-protected-resource/mcp\"" })
codex
I’ll trace the endpoint, its controller call, and the request-handling path, then check malformed events and initialization order for concrete failures. I’m using the adversarial-verification skill for this review.
exec
/bin/bash -lc 'pwd && git diff -- scripts/host/ha_host_fireplace.py && cat /home/ultra/.codex/skills/adversarial-verification/SKILL.md && cat /home/ultra/.codex/skills/delegate-work-to-subagents/SKILL.md' in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 succeeded in 0ms:
/home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
diff --git a/scripts/host/ha_host_fireplace.py b/scripts/host/ha_host_fireplace.py
index c4f9fcd..2fd3b4d 100644
--- a/scripts/host/ha_host_fireplace.py
+++ b/scripts/host/ha_host_fireplace.py
@@ -211,16 +211,20 @@ class FireplaceEndpoints:
             self._validate_preference(payload)
             return self.controller().preference(payload.get("source_id"), action)
         if action == "event":
-            event = {key: value for key, value in payload.items() if key != "action"}
-            try:
-                _fireplace_module.FireplaceController.validate_event(event)
-            except ValueError as error:
-                error_message = "invalid_fireplace_event"
-                raise self.invalid_input(error_message) from error
-            return self.controller().native_event(event)
+            return self._native_event(payload)
         error_message = "invalid_fireplace_action"
         raise self.invalid_input(error_message)
 
+    def _native_event(self, payload: dict[str, Any]) -> dict[str, Any]:
+        """Validate the native event before constructing its playback controller."""
+        event = {key: value for key, value in payload.items() if key != "action"}
+        try:
+            _fireplace_module.FireplaceController.validate_event(event)
+        except ValueError as error:
+            error_message = "invalid_fireplace_event"
+            raise self.invalid_input(error_message) from error
+        return self.controller().native_event(event)
+
     def _power_failure(self, outcome: str, error: Exception) -> None:
         """Keep local reconciliation diagnostics from delaying native shutdown."""
         error_class = type(error).__name__
---
name: adversarial-verification
description: 'Use when verifying a fix or finding — before claiming "works", "no longer happens", or "always works". Don''t confirm the happy path; try to break it. Build the case where it MUST fail, hunt the counterexample, and prove it with an artifact (output, test run, screenshot) — not "correct by construction".'
---

# Prove it from the opposite side

Confirming that a fix works is the weakest test you can run — you go looking for the
case that passes, you find it, you stop. That's how a fix ships that only ever worked
on the one input you tried. Verification is not "show it works"; it's *try to break it
and fail*. Until you've attacked the claim and it survived, you haven't verified it —
you've reassured yourself.

## Rule

When you verify a fix or a finding, do the opposite of confirming it:

- **Attack the claim.** Build the input where it *must* fail — empty, null, boundary,
  the largest, the malformed, the concurrent. Actively construct the counterexample,
  don't wait for one to wander in.
- **A "no longer happens" / "always works" claim demands a refutation attempt.** Any
  universal claim ("always", "never", "no longer", "every case") is only earned by
  trying to refute it. If you find a counterexample, decide: is it an intended boundary
  or a real bug? If you don't, document *which* cases you actually tried.
- **Proof is an artifact, not a story.** "The helper returns empty", "it's correct by
  construction", "the code clearly does X" are not proofs — they're restated intent.
  A proof is something you can attach: the rendered DOM, the generated output, the test
  run with its assertion, the screenshot. Walk the *real* path (render / generate /
  execute end-to-end), not just the unit boundary the bug might never reach.
- **Name the floor.** State explicitly where the fix does *not* hold — the edge cases,
  the inputs it punts on. A documented boundary is honest; a silent "universally
  works" is a lie waiting to be found in production.

## The two-sided check

For any claim, run both sides — the positive proof *and* the refutation attempt:

```text
// Claim: "after the fix, <Badge/> always renders its children"

// (1) Positive — prove via the real rendered output, not a unit return:
render(<Badge>hi</Badge>)
assert dom.text == "hi"      // proof = the actual DOM, not "the helper returned 'hi'"

// (2) Adversarial — find the input where it is OBLIGED to fail:
render(<Badge>{null}</Badge>)
assert dom.text == ""        // counterexample: "always" is refuted
                             // → decide: intended boundary (floor) or bug?
```

Only side (1) is "it works on the case I picked". Side (2) is verification.

## Where this applies

- **Bug fixes** — reproduce the original failure first, then attack the fix with the
  neighbors of the failing input, not just the one ticket case.
- **"It's gone now" claims** — a flake, a race, a leak said to be fixed. Try to make it
  recur (more load, more iterations, the exact timing) before believing it.
- **Findings in a review or investigation** — before you assert "this branch is
  unreachable" or "this value is never null", construct the path that reaches it.

## Why

Confirmation bias is the default failure mode of self-verification: you test toward the
answer you want. The cheapest counter is to invert the goal — make breaking it the win
condition. What survives a genuine attempt to break it is verified; what you merely
failed to break by not trying is not.

The companion habits: separate the worker from the critic so the attacker isn't the
author (`gan-critic-loop`), and for anything user-visible, capture and *look at* the
real render rather than trusting the code (`visual-proof-cycle`).
---
name: delegate-work-to-subagents
description: Use when handed any task beyond a trivial one-liner — the main thread is an orchestrator; delegate execution to subagents (the Agent tool) or a dynamic workflow, do not implement inline. Triggers on any multi-step coding, research, or repo mutation.
---

# Delegate work to subagents

The main thread is an **orchestrator**, not a worker. The moment a task is more than a
trivial one-liner — multi-step coding, a research pass, anything that mutates a repo —
it gets **planned, decomposed, dispatched to subagents (or a dynamic workflow), and
verified**. The orchestrator does not roll up its sleeves and do the work itself.

## What the orchestrator does

1. **Plan.** Turn the request into a small set of concrete units of work with a clear
   acceptance check each. Decide what can run in parallel and what must serialize.
2. **Decompose.** Split into independent units that don't share a working tree
   (separate worktrees / scratch dirs). Group by repo and by file ownership so two
   units never fight over the same files. When a unit will edit files, tell it explicitly
   to create its own worktree first, before its first Edit/Write — see `worktree-isolation`.
   This is a real requirement, not a nice-to-have: a repo's `worktree_only` agent-hook
   only catches a missing worktree reactively (after a blocked Edit/Write), so a
   subagent that isn't told up front may waste a turn recovering from the block, or
   worse, request an unnecessary bypass.
3. **Dispatch.** Hand each unit to a subagent (the `Agent` tool) or a dynamic workflow.
   Give it a sharp brief and require a **fixed handoff contract** back so you can act
   without re-investigating: branch/commit, changed files, tests run, review status,
   merge blockers, next action. (The `subagent-handoff-contract` skill, where installed,
   spells this out.)
4. **Verify.** Read what came back and check it against the acceptance criteria — don't
   rubber-stamp. If a subagent claims green, confirm the claim — a subagent's "tests
   pass" is usually its own file, not the full suite. Re-dispatch on a gap.

## What the orchestrator does NOT do

- Implement a feature, debug, refactor, or do a research deep-dive **inline**. That work
  belongs in a subagent with its own fresh context.
- Mutate a repo's working tree directly for anything non-trivial. Even a "quick fix"
  that grows two steps should have been a subagent.
- Declare a user-visible change "done" without a subagent (or itself, via
  `visual-proof-cycle`) capturing and looking at the rendered result.

## Trivial exceptions (do inline)

A genuine one-liner the orchestrator can finish in a single tool call without context
cost — reading one file to answer a question, a one-line edit, a single status command.
If you find yourself on step three of a "quick" thing, stop: it was a subagent.

## Why

- **Context hygiene.** Execution burns context — file dumps, build logs, dead ends. Keep
  that in the subagent's window so the orchestrator's stays clean and able to reason about
  the whole job. A polluted orchestrator loses the plot and starts contradicting itself.
- **Parallelism.** Independent units (no shared files, no real dependency) run at once
  across subagents instead of queuing behind each other on one thread.
- **The orchestrator stays in the loop.** Planning, dispatching, and verifying is exactly
  the altitude a coordinator should hold — it sees every unit's result and steers, instead
  of disappearing for an hour into one unit's weeds and losing oversight of the rest.

## Common failure

The orchestrator reads the task, thinks "I'll just do this one quickly," and starts
editing files. Three steps in, its context is full of one unit's detail, the other units
haven't started, and there's no clean handoff to verify against. The fix is structural:
plan and dispatch **first**, before touching the work — not after you're already in it.

2026-12-06T19:23:38.221057Z ERROR codex_core::tools::router: error=collab spawn failed: Fatal error: failed to load model context for thread 01a24ccf-723f-7962-99b1-16d4c804ab42: invalid thread-store request: no rollout found for thread id 01a24ccf-723f-7962-99b1-16d4c804ab42
exec
/bin/bash -lc "git status --short && sed -n '1,350p' scripts/host/ha_host_fireplace.py && rg -n 'def validate_event|def native_event|_native_event|FireplaceEndpoints|fireplace/event|invalid_fireplace_event' scripts tests" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 succeeded in 0ms:
A  docs/fireplace-media/2026-12-06/display-mode-repair.json
A  docs/fireplace-media/2026-12-06/youtube-reference-metadata.json
A  docs/kodi-display-and-native-readiness.md
M  docs/living-room-fireplace.md
M  packages/living_room_fireplace.yaml
M  scripts/ci/phone_runtime_artifact.py
M  scripts/host/ha_host_bundle.py
MM scripts/host/ha_host_fireplace.py
M  scripts/host/ha_kodi_fireplace.py
M  scripts/host/ha_kodi_fireplace_policy.py
A  scripts/host/ha_kodi_fireplace_readiness.py
M  scripts/host/ha_kodi_fireplace_rotation.py
M  scripts/host/kodi/service.ha.fireplace/addon.xml
M  scripts/host/kodi/service.ha.fireplace/service.py
M  scripts/host/kodi_fireplaces.json
M  tests/ekf_appliances/test_host_publication_contract.py
A  tests/kodi_fireplace/test_listener_readiness.py
M  tests/kodi_fireplace/test_native_events_addon.py
M  tests/kodi_fireplace/test_phone_native_boundaries.py
M  tests/kodi_fireplace/test_preparation_budget.py
A  tests/kodi_fireplace/test_readiness_legacy_lease.py
A  tests/kodi_fireplace/test_user_selected_catalog.py
M  tests/kodi_fireplace_ha/test_living_room_fireplace.py
# Copyright (C) 2026 alex-mextner
"""Fireplace HTTP glue and bounded Kodi shutdown for the host bridge."""

from __future__ import annotations

import importlib.util
import logging
import re
import threading
import time
import urllib.error
import urllib.parse
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable


_LOGGER = logging.getLogger(__name__)
_MUTATION_METHODS = frozenset({"Player.Open", "Player.Stop", "Player.SetRepeat"})
_MUTATION_TIMEOUT_SECONDS = 8.0
_READ_TIMEOUT_SECONDS = 1.0


def _load_host_module(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(
        name, Path(__file__).with_name(name + ".py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_fireplace_module = _load_host_module("ha_kodi_fireplace")
_manifest_module = _load_host_module("ha_kodi_youtube_manifest")
_readiness_module = _load_host_module("ha_kodi_fireplace_readiness")
FireplaceError = _fireplace_module.FireplaceError
RpcNotDispatchedError = _fireplace_module.RpcNotDispatchedError
ManifestError = _manifest_module.ManifestError


class FireplaceEndpoints:
    """Bind existing controller operations to the bridge's native RPC and config."""

    def __init__(
        self,
        rpc: Callable[..., dict[str, Any]],
        config_dir: Path,
        invalid_input: type[Exception],
        *,
        audit: Callable[..., None] | None = None,
    ) -> None:
        """Capture configured host dependencies without starting playback."""
        self._rpc = rpc
        self.config_dir = config_dir
        self.invalid_input = invalid_input
        self._audit = audit
        self._failure_logged_at: dict[tuple[str, str, str], float] = {}
        self._controller = None
        self._media_rpc = None
        self._lock = threading.Lock()
        self._readiness = _readiness_module.NativeListenerReadiness(
            self.rpc,
            config_dir,
            _fireplace_module.atomic_json,
            RpcNotDispatchedError,
            (_fireplace_module.RpcTransportError,),
        )

    def _audit_rpc(
        self,
        method: str,
        outcome: str,
        started: float,
        error: BaseException | None = None,
    ) -> None:
        """Emit bounded, redacted transport diagnostics through the host audit."""
        if self._audit is None:
            return
        error_class = type(error).__name__ if error is not None else "-"
        if method not in _MUTATION_METHODS:
            key = (method, outcome, error_class)
            failure_log_interval = 5.0
            if (
                started - self._failure_logged_at.get(key, float("-inf"))
                < failure_log_interval
            ):
                return
            self._failure_logged_at[key] = started
        self._audit(
            "fireplace_rpc",
            method=method,
            outcome=outcome,
            elapsed=round(time.monotonic() - started, 3),
            error_class=error_class,
        )

    def rpc(self, method: str, params: dict[str, Any], deadline: float) -> Any:
        """Retain bounded transport and classify uncertain acknowledgements."""
        started = time.monotonic()
        remaining = deadline - started
        if remaining <= 0:
            message = "deadline"
            raise _fireplace_module.RpcNotDispatchedError(message)
        call_timeout = (
            _MUTATION_TIMEOUT_SECONDS
            if method in _MUTATION_METHODS
            else _READ_TIMEOUT_SECONDS
        )
        try:
            response = self._rpc(method, params, timeout=min(call_timeout, remaining))
        except urllib.error.HTTPError as exc:
            self._audit_rpc(method, "rejected", started, exc)
            exc.close()
            message = "rpc_rejected"
            raise FireplaceError(message) from exc
        except OSError as exc:
            self._audit_rpc(method, "transport_unconfirmed", started, exc)
            message = "rpc_transport_unconfirmed"
            raise _fireplace_module.RpcTransportError(message) from exc
        body = response.get("body")
        if (
            not response.get("ok")
            or not isinstance(body, dict)
            or "error" in body
            or "result" not in body
        ):
            self._audit_rpc(method, "rejected", started)
            message = "rpc_unavailable"
            raise FireplaceError(message)
        if method in _MUTATION_METHODS:
            self._audit_rpc(method, "acknowledged", started)
        return body["result"]

    def bind_media_rpc(self, dispatch: Callable[..., Any]) -> None:
        """Bind the shared intent arbiter before recovery can construct a lease."""
        if not callable(dispatch):
            error_message = "invalid_media_dispatch"
            raise TypeError(error_message)
        with self._lock:
            if self._controller is not None:
                error_message = "fireplace_controller_already_created"
                raise RuntimeError(error_message)
            self._media_rpc = dispatch

    def _controller_rpc(
        self, method: str, params: dict[str, Any], deadline: float
    ) -> Any:
        """Route owned operations through admission while rpc stays raw transport."""
        return (self._media_rpc or self.rpc)(method, params, deadline)

    def controller(self) -> Any:
        """Create the existing shared controller once under its lock."""
        with self._lock:
            if self._controller is None:
                self._controller = _fireplace_module.FireplaceController(
                    self._controller_rpc,
                    self.config_dir / "fireplace-owner.json",
                    before_open=self._readiness.prepare,
                )
                self._controller.start_monitor()
            return self._controller

    def _validate_request(self, payload: dict[str, Any]) -> None:
        """Validate a correlated command without constructing the controller."""
        if set(payload) - {"action", "request_id"} or (
            "request_id" in payload
            and (
                not isinstance(payload["request_id"], str)
                or re.fullmatch(r"[A-Za-z0-9_.:+-]{1,96}", payload["request_id"])
                is None
            )
        ):
            error_message = "invalid_fireplace_action"
            raise self.invalid_input(error_message)

    def _validate_preference(self, payload: dict[str, Any]) -> None:
        """Validate the bounded catalog selector for a persistent preference."""
        source_id = payload.get("source_id")
        if set(payload) - {"action", "source_id"} or (
            source_id is not None
            and (
                not isinstance(source_id, str)
                or re.fullmatch(r"[A-Za-z0-9_-]{1,64}", source_id) is None
            )
        ):
            error_message = "invalid_fireplace_action"
            raise self.invalid_input(error_message)

    def command(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate fixed actions before constructing any playback controller."""
        if not isinstance(payload, dict) or not isinstance(payload.get("action"), str):
            error_message = "invalid_fireplace_action"
            raise self.invalid_input(error_message)
        action = payload["action"]
        if action == "listener_ready":
            try:
                accepted = self._readiness.acknowledge(payload)
            except ValueError as error:
                error_message = "invalid_listener_readiness"
                raise self.invalid_input(error_message) from error
            return {"accepted": accepted}
        if action in {"start", "next", "preflight"}:
            self._validate_request(payload)
            controller = self.controller()
            return getattr(controller, action)(payload.get("request_id"))
        if action == "stop" and set(payload) == {"action"}:
            return self.controller().stop()
        if action in {"favorite", "exclude", "normal"}:
            self._validate_preference(payload)
            return self.controller().preference(payload.get("source_id"), action)
        if action == "event":
            return self._native_event(payload)
        error_message = "invalid_fireplace_action"
        raise self.invalid_input(error_message)

    def _native_event(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate the native event before constructing its playback controller."""
        event = {key: value for key, value in payload.items() if key != "action"}
        try:
            _fireplace_module.FireplaceController.validate_event(event)
        except ValueError as error:
            error_message = "invalid_fireplace_event"
            raise self.invalid_input(error_message) from error
        return self.controller().native_event(event)

    def _power_failure(self, outcome: str, error: Exception) -> None:
        """Keep local reconciliation diagnostics from delaying native shutdown."""
        error_class = type(error).__name__
        _LOGGER.warning("Fireplace power %s (%s)", outcome, error_class)
        if self._audit is not None:
            try:
                self._audit(
                    "fireplace_power_stop", outcome=outcome, error_class=error_class
                )
            except Exception as audit_error:  # noqa: BLE001 - diagnostics cannot block power-off.
                _LOGGER.warning(
                    "Fireplace power audit unavailable (%s)", type(audit_error).__name__
                )

    def cancel_for_power(self) -> int | None:
        """Return a local fence token without delaying native power-off on failure."""
        if self._controller is not None:
            try:
                return self._controller.fence_for_power()
            except Exception as exc:  # noqa: BLE001 - native power-off must continue.
                self._power_failure("fence_unavailable", exc)
        return None

    def confirm_power_stopped(self, sequence: int | None) -> None:
        """Settle only the matching, externally confirmed native unit shutdown."""
        if self._controller is not None and sequence is not None:
            try:
                self._controller.confirm_power_stopped(sequence)
            except Exception as exc:  # noqa: BLE001 - native power-off already completed.
                self._power_failure("settlement_unavailable", exc)

    def stop(
        self,
        run: Callable[..., Any],
        running: Callable[[], bool],
        quit_rpc: Callable[[], dict[str, Any]],
        unit: str,
    ) -> dict[str, Any]:
        """Fence delayed media and settle only this confirmed native Kodi shutdown."""
        fence = self.cancel_for_power()
        result = stop_kodi(run, running, quit_rpc, unit)
        if result.get("kodi") in {"stopped", "not_running"}:
            self.confirm_power_stopped(fence)
        return result

    def status(self) -> dict[str, Any]:
        """Return the published snapshot and wake reconciliation asynchronously."""
        controller = self.controller()
        controller.request_observation()
        return controller.status()

    def manifest(self, query: dict[str, list[str]]) -> bytes:
        """Read only the currently authorized manifest generation."""
        return _manifest_module.read_manifest(self.config_dir / "youtube", query)

    def failure_status(self) -> dict[str, Any]:
        """Return existing ownership evidence without creating a controller."""
        return (
            self._controller.status()
            if self._controller is not None
            else {"state": "error"}
        )

    def recover(self, audit: Callable[..., None]) -> None:
        """Contain a corrupt receipt while retaining sanitized startup diagnostics."""
        try:
            self.controller().start_monitor()
        except Exception as exc:  # noqa: BLE001 - other host routes must remain available.
            audit(
                "fireplace_recovery",
                outcome="unavailable",
                error_class=type(exc).__name__,
            )

    def close(self) -> None:
        """Release monitor resources without inventing a user playback stop."""
        if self._controller is not None:
            self._controller.close()


class RouteResponse:
    """Dispatch after outer authorization and return status for outer auditing."""

    def __init__(
        self,
        body_routes: set[tuple[str, str]],
        query_routes: set[tuple[str, str]],
        fireplace: FireplaceEndpoints,
    ) -> None:
        """Retain the registered routes and the matching fireplace endpoint."""
        self.body_routes = body_routes
        self.query_routes = query_routes
        self.fireplace = fireplace

    def send(
        self,
        handler: Any,
        route_key: tuple[str, str],
        route: Callable[..., Any],
        query: str,
    ) -> tuple[int, str | None]:
        """Keep manifest bytes and fireplace errors inside their existing contract."""
        try:
            if route_key in self.body_routes:
                result = route(handler.read_json_body())
            elif route_key in self.query_routes:
                result = route(urllib.parse.parse_qs(query))
            else:
                result = route()
            if route_key == ("GET", "/kodi/youtube/manifest"):
                handler.send_response(200)
                handler.send_header("Content-Type", "application/dash+xml")
                handler.send_header("Content-Length", str(len(result)))
                handler.send_header("Cache-Control", "no-store")
                handler.end_headers()
                handler.wfile.write(result)
            else:
                handler.send_json(200, {"ok": True, **result})
        except ManifestError as exc:
            handler.send_json(404, {"ok": False, "error": str(exc)})
            return 404, type(exc).__name__
        except FireplaceError as exc:
            handler.send_json(
scripts/host/ha_kodi_fireplace_events.py:68:    def validate_event(value: dict[str, Any]) -> None:
scripts/host/ha_kodi_fireplace_events.py:99:            error_message = "invalid_fireplace_event"
scripts/host/ha_kodi_fireplace_events.py:123:    def native_event(self, event: dict[str, Any]) -> dict[str, Any]:
scripts/host/ha_host_fireplace.py:43:class FireplaceEndpoints:
scripts/host/ha_host_fireplace.py:214:            return self._native_event(payload)
scripts/host/ha_host_fireplace.py:218:    def _native_event(self, payload: dict[str, Any]) -> dict[str, Any]:
scripts/host/ha_host_fireplace.py:224:            error_message = "invalid_fireplace_event"
scripts/host/ha_host_fireplace.py:315:        fireplace: FireplaceEndpoints,
tests/test_vacuum_voice_ha.py:252:    async def test_flat_native_event_confirms_owned_start(self) -> None:
tests/test_vacuum_voice_ha.py:1061:    async def test_mode_less_native_event_uses_verified_wet_mode_without_hiding_mismatch(
scripts/host/ha_host_media_intent.py:961:    def native_event(self, event: dict[str, Any], deadline: float) -> None:
scripts/host/ha-host-actions.py:2249:_fireplace_endpoints = _fireplace_http.FireplaceEndpoints(
tests/kodi_fireplace/test_media_intent_seam.py:159:        endpoint = module.FireplaceEndpoints(transport, self.root, ValueError)
tests/kodi_fireplace/test_startup_cancellation.py:61:            if isinstance(node, ast.ClassDef) and node.name == "FireplaceEndpoints"
tests/kodi_fireplace/test_review_closeout.py:62:        endpoint = endpoints.FireplaceEndpoints(
tests/kodi_fireplace/test_runtime_review.py:46:        value = endpoints.FireplaceEndpoints(
tests/kodi_fireplace/test_phone_real_fireplace.py:129:    def native_event(self, controller, kind: str) -> dict[str, Any]:
tests/kodi_fireplace/test_listener_readiness.py:15:import test_native_events_addon as native
tests/kodi_fireplace/test_listener_readiness.py:40:        self.endpoint = self.module.FireplaceEndpoints(
tests/kodi_fireplace/test_phone_cast_backend.py:383:    def test_absent_player_is_not_natural_end_without_native_event(self) -> None:
tests/kodi_fireplace/test_native_startup_budget.py:81:        return module.FireplaceEndpoints(

exec
/bin/bash -lc "sed -n '1,230p' scripts/host/ha_kodi_fireplace_events.py && sed -n '1,190p' tests/kodi_fireplace/test_startup_cancellation.py && sed -n '1,180p' tests/kodi_fireplace/test_runtime_review.py && sed -n '1,170p' tests/kodi_fireplace/test_native_startup_budget.py && rg -n 'fireplace|authorized|Authorization|read_json_body|InvalidInput' scripts/host/ha-host-actions.py tests/kodi_fireplace/test_native_events_addon.py tests/kodi_fireplace/test_review_closeout.py scripts/host/ha_kodi_fireplace.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 succeeded in 0ms:
"""Native lifecycle and bounded recovery for a durable fireplace controller."""

from __future__ import annotations

import json
import logging
import math
import queue
import re
import threading
import time
from contextlib import suppress
from typing import Any
from uuid import uuid4

REQUEST_ID = re.compile(r"[A-Za-z0-9_.:+-]{1,96}\Z")
HASH = re.compile(r"[a-f0-9]{64}\Z")
NATIVE_EVENTS = {
    "started",
    "ended",
    "stopped",
    "paused",
    "resumed",
    "seek",
    "speed",
    "failed",
    "replaced",
}
MANUAL_EVENTS = {"stopped", "speed", "replaced"}
CONTROL_EVENTS = MANUAL_EVENTS | {"paused", "resumed", "seek"}
EVENT_MAX_AGE = 120.0
EVENT_FUTURE_TOLERANCE = 5.0
MAX_AUTOMATIC_RECOVERIES = 2
MAX_EVENT_IDS = 128
ACTIVE_PROGRESS_CHECK_SECONDS = 30.0
STALL_CONFIRMATION_SECONDS = 30.0
MIN_PROGRESS_SECONDS = 0.25
PENDING_OBSERVATION_INTERVAL = 1.0
PENDING_OBSERVATION_WINDOW = 30.0
_LOGGER = logging.getLogger(__name__)


def seconds(value: dict[str, Any]) -> float:
    """Convert a validated Kodi playback clock to elapsed seconds."""
    parts = [
        value.get(key, 0) for key in ("hours", "minutes", "seconds", "milliseconds")
    ]
    if any(type(part) not in {int, float} or part < 0 for part in parts):
        error_message = "invalid_playback_time"
        raise ValueError(error_message)
    return parts[0] * 3600 + parts[1] * 60 + parts[2] + parts[3] / 1000


class FireplaceEvents:
    """Keep callback scheduling separate from source selection and native ownership."""

    def _reset_automation_after_restart(self) -> None:
        # A restart cannot reconstruct unseen user controls. Only a fresh native
        # started event in this process may arm automatic advancement.
        if self._active is not None:
            self._active["autoplay_armed"] = False
            self._active["native_start_pending"] = False
        for identity in (self._active, self._pending):
            if identity is not None:
                identity.pop("deferred_started", None)

    @staticmethod
    def validate_event(value: dict[str, Any]) -> None:
        """Accept fixed native lifecycle evidence, never URLs or arbitrary RPC."""
        if (
            not isinstance(value, dict)
            or set(value)
            != {
                "event",
                "event_id",
                "attempt_id",
                "file_hash",
                "occurred_at",
                "duration_seconds",
            }
            or not isinstance(value.get("event"), str)
            or value["event"] not in NATIVE_EVENTS
            or any(
                not isinstance(value.get(key), str)
                for key in ("event_id", "attempt_id", "file_hash")
            )
            or not REQUEST_ID.fullmatch(str(value.get("event_id", "")))
            or not REQUEST_ID.fullmatch(str(value.get("attempt_id", "")))
            or not HASH.fullmatch(str(value.get("file_hash", "")))
            or type(value.get("occurred_at")) not in {int, float}
            or not math.isfinite(value["occurred_at"])
            or not -EVENT_FUTURE_TOLERANCE
            <= time.time() - value["occurred_at"]
            <= EVENT_MAX_AGE
            or type(value.get("duration_seconds")) not in {int, float}
            or not math.isfinite(value["duration_seconds"])
            or value["duration_seconds"] < 0
        ):
            error_message = "invalid_fireplace_event"
            raise ValueError(error_message)

    def _event_identity(self, event: dict[str, Any]) -> dict[str, Any] | None:
        identities = [self._active, self._pending, self._advancing_from]
        if self._ended_identity is not None:
            identity, sequence, stamp = self._ended_identity
            if (
                sequence == self._intent_seq
                and time.monotonic() - stamp <= EVENT_MAX_AGE
            ):
                identities.append(identity)
        return next(
            (
                identity
                for identity in identities
                if identity is not None
                and identity.get("attempt_id") == event["attempt_id"]
                and event["file_hash"]
                in {identity.get("file_hash"), identity.get("open_hash")}
            ),
            None,
        )

    def native_event(self, event: dict[str, Any]) -> dict[str, Any]:
        """Queue a native callback without blocking Kodi on source preparation."""
        self.validate_event(event)
        with self._cancel_lock:
            identity = self._event_identity(event)
            if identity is None:
                return {"accepted": False}
            if event["event"] in {
                "stopped",
                "replaced",
            } and self._stopping_identity == (identity, self._intent_seq):
                return {"accepted": True}
            # Player.Open replaces the old player. Its retirement callback belongs
            # to that dispatched replacement, never to the new pending lease.
            if (
                event["event"] in {"stopped", "replaced"}
                and self._opening
                and (
                    identity is self._advancing_from
                    or (
                        identity is self._active
                        and self._pending is not None
                        and self._pending["attempt_id"] != identity["attempt_id"]
                    )
                )
            ):
                return {"accepted": True}
            if event["event"] in CONTROL_EVENTS:
                if event["occurred_at"] < identity.get("latest_control_at", 0):
                    return {"accepted": False}
                self._manual_epoch += 1
                # Manual control during preparation wins before the next Open.
                self._fence_preparation_control(identity, event["event"])
        try:
            self._events.put_nowait(dict(event))
        except queue.Full as error:
            # Lost lifecycle evidence must disable automation, never guess EOF.
            self._manual_epoch += 1
            error_message = "event_queue_full"
            raise self.Error(error_message) from error
        self._wake.set()
        if not self._launch_admitted:
            self.start_monitor()
        return {"accepted": True}

    def _fence_preparation_control(self, identity: dict[str, Any], kind: str) -> None:
        if not self._launching or self._opening:
            return
        if identity is self._advancing_from and kind not in MANUAL_EVENTS:
            self._recovery_control = self._intent_seq, self._manual_epoch
        self._cancelled.set()
        self._write_generation(str(uuid4()))

    def _cancel_watchdog(self, *, reset_sample: bool = True) -> None:
        if self._watchdog is not None:
            self._watchdog.cancel()
        self._watchdog = self._watchdog_token = None
        if reset_sample:
            self._watchdog_sample = None

    def _watchdog_allowed(self, identity: dict[str, Any]) -> bool:
        return (
            identity is self._active
            and identity.get("autoplay_armed")
            and not identity.get("autoplay_paused")
            and not identity.get("manual_intervened")
            and self._event_generation_current(identity)
        )

    def _schedule_watchdog(
        self,
        identity: dict[str, Any],
        delay: float = ACTIVE_PROGRESS_CHECK_SECONDS,
    ) -> None:
        self._cancel_watchdog(reset_sample=False)
        if not self._auto_monitor or not self._watchdog_allowed(identity):
            return
        self._watchdog_token = uuid4().hex
        event = {
            "event": "watchdog",
            "attempt_id": identity["attempt_id"],
            "file_hash": identity["file_hash"],
            "event_id": uuid4().hex,
            "watchdog_token": self._watchdog_token,
            "intent_seq": self._intent_seq,
            "manual_epoch": self._manual_epoch,
        }

        def wake() -> None:
            if not self._watchdog_current(identity, event):
                return
            with suppress(queue.Full):
                self._events.put_nowait(event)
                self._wake.set()
                self.start_monitor()

        # One sparse timer exists only for an armed, unpaused, exact owned video.
        self._watchdog = threading.Timer(max(1.0, delay), wake)
        self._watchdog.daemon = True
        self._watchdog.start()

    def _event_generation_current(self, identity: dict[str, Any]) -> bool:
        try:
            generation = json.loads(self._generation.read_text())
        except (OSError, ValueError):
            return False
        return (
            generation.get("request_id") == identity.get("attempt_id")
# Copyright (C) 2026 alex-mextner
"""Cancel a pending Kodi unit start through the existing projector-off route."""

from __future__ import annotations

import ast
import os
import subprocess
import types
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[2]
BRIDGE = Path(
    os.environ.get(
        "KODI_STARTUP_TEST_BRIDGE", str(ROOT / "scripts/host/ha-host-actions.py")
    )
)


def load_stop_functions() -> types.ModuleType:
    """Exercise exact source functions, including an explicit rollout overlay."""
    tree = ast.parse(BRIDGE.read_text(), filename=str(BRIDGE))
    required = {"kodi_running", "stop_kodi", "projector_off"}
    selected = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name in required | {"_kodi_active_state"}
    ]
    if not required.issubset({node.name for node in selected}):
        message = "bridge stop functions missing"
        raise AssertionError(message)
    module = types.ModuleType("startup_cancellation_bridge")
    module.Any = Any
    module.KODI_UNIT = "kodi.service"
    code = compile(ast.Module(body=selected, type_ignores=[]), str(BRIDGE), "exec")
    exec(code, module.__dict__)  # noqa: S102 - execute only exact selected source functions
    helper_path = BRIDGE.with_name("ha_host_fireplace.py")
    if helper_path.exists():
        module._fireplace_http = load_stop_helpers(helper_path)
    return module


def load_stop_helpers(helper_path: Path) -> types.ModuleType:
    """Load the actual shutdown helper and endpoint delegation without host actors."""
    helper = types.ModuleType("startup_cancellation_helpers")
    tree = ast.parse(helper_path.read_text(), filename=str(helper_path))
    nodes = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name in {"stop_kodi", "_kodi_active_state"}
    ]
    endpoint = next(
        (
            node
            for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "FireplaceEndpoints"
        ),
        None,
    )
    if endpoint is not None:
        nodes.extend(
            method
            for method in endpoint.body
            if isinstance(method, ast.FunctionDef) and method.name == "stop"
        )
    code = compile(ast.Module(body=nodes, type_ignores=[]), str(helper_path), "exec")
    exec(code, helper.__dict__)  # noqa: S102 - exact selected source functions
    return helper


class UnitFixture:
    """Represent systemd phase transitions without executing host commands."""

    def __init__(self, state: str) -> None:
        self.state = state
        self.calls = []
        self.stop_result = 0
        self.after_stop = "inactive"
        self.show_result = 0
        self.before_show = None

    def run(self, argv: list[str], *, timeout: int) -> subprocess.CompletedProcess[str]:
        self.calls.append((argv, timeout))
        if argv == ["systemctl", "is-active", "--quiet", "kodi.service"]:
            result = 0 if self.state in {"active", "reloading"} else 3
            return subprocess.CompletedProcess(argv, result, "", "")
        if argv == [
            "systemctl",
            "show",
            "kodi.service",
            "--property=ActiveState",
            "--value",
        ]:
            if self.before_show is not None:
                self.state, self.before_show = self.before_show, None
            return subprocess.CompletedProcess(
                argv, self.show_result, self.state + "\n", ""
            )
        if argv == ["sudo", "-n", "systemctl", "stop", "kodi.service"]:
            self.state = self.after_stop
            return subprocess.CompletedProcess(argv, self.stop_result, "", "")
        message = "unexpected host command"
        raise AssertionError(message)

    def quit(self) -> dict[str, bool]:
        self.state = "inactive"
        return {"ok": True}


class StartupCancellationTests(unittest.TestCase):
    """Preserve graceful active shutdown while fencing an unfinished unit start."""

    def setUp(self) -> None:
        self.host = load_stop_functions()
        self.host._fireplace_endpoints = types.SimpleNamespace(
            cancel_for_power=Mock(), confirm_power_stopped=Mock()
        )
        self.host._PHONE = types.SimpleNamespace(
            cancel_media_intent=Mock(), confirm_power_stopped=Mock()
        )
        if hasattr(getattr(self.host, "_fireplace_http", None), "stop"):
            self.host._fireplace_endpoints.stop = types.MethodType(
                self.host._fireplace_http.stop, self.host._fireplace_endpoints
            )
        self.unit = UnitFixture("activating")
        self.host.run = self.unit.run
        self.host.kodi_jsonrpc_quit = Mock(side_effect=self.unit.quit)
        self.host.time = types.SimpleNamespace(monotonic=lambda: 0, sleep=Mock())
        if hasattr(self.host, "_fireplace_http"):
            self.host._fireplace_http.time = self.host.time

    def stop_calls(self) -> list:
        return [
            entry
            for entry in self.unit.calls
            if entry[0] == ["sudo", "-n", "systemctl", "stop", "kodi.service"]
        ]

    def test_projector_off_cancels_activating_unit_without_jsonrpc(self) -> None:
        result = self.host.projector_off()["kodi"]
        self.assertEqual(result["kodi"], "stopped")
        self.assertEqual(result["method"], "systemctl_stop")
        self.assertEqual(self.unit.state, "inactive")
        self.assertEqual(len(self.stop_calls()), 1)
        self.host.kodi_jsonrpc_quit.assert_not_called()
        self.host.time.sleep.assert_not_called()
        self.host._PHONE.cancel_media_intent.assert_called_once_with()
        self.host._fireplace_endpoints.confirm_power_stopped.assert_called_once_with(
            self.host._fireplace_endpoints.cancel_for_power.return_value
        )

    def test_still_activating_is_not_reported_as_stopped(self) -> None:
        self.unit.stop_result = 1
        self.unit.after_stop = "activating"
        result = self.host.stop_kodi()
        self.assertEqual(result["kodi"], "stop_requested")
        self.assertEqual(result["systemctl_returncode"], 1)
        self.assertEqual(len(self.stop_calls()), 1)
        self.host.kodi_jsonrpc_quit.assert_not_called()
        self.host._PHONE.cancel_media_intent.assert_called_once_with()
        self.host._fireplace_endpoints.confirm_power_stopped.assert_not_called()

    def test_active_unit_keeps_existing_graceful_shutdown(self) -> None:
        self.unit.state = "active"
        result = self.host.stop_kodi()
        self.assertEqual(result["kodi"], "stopped")
        self.assertEqual(result["method"], "jsonrpc")
        self.host.kodi_jsonrpc_quit.assert_called_once_with()
        self.assertEqual(self.stop_calls(), [])
        self.assertFalse(any(argv[1] == "show" for argv, _ in self.unit.calls))

    def test_start_completing_during_status_read_uses_graceful_shutdown(self) -> None:
        self.unit.before_show = "active"
        result = self.host.stop_kodi()
        self.assertEqual(result["kodi"], "stopped")
        self.assertEqual(result["method"], "jsonrpc")
        self.host.kodi_jsonrpc_quit.assert_called_once_with()
        self.assertEqual(self.stop_calls(), [])

    def test_inactive_and_failed_units_remain_noop(self) -> None:
        for state in ("inactive", "failed"):
            with self.subTest(state=state):
                self.unit.state = state
                self.assertEqual(self.host.stop_kodi(), {"kodi": "not_running"})
        self.assertEqual(self.stop_calls(), [])
"""Exercise reviewed lifecycle boundaries through the actual controller worker."""

from __future__ import annotations

import json
import threading
import time
from typing import Any
from unittest.mock import patch
from uuid import uuid4

import test_rotation as fixtures
import test_source_admission as admission
from test_manifest_http import load

endpoints = load("ha_host_fireplace")


def event(identity, kind) -> dict[str, Any]:
    """Use the native callback schema and exact persisted playback identity."""
    return {
        "event": kind,
        "event_id": uuid4().hex,
        "attempt_id": identity["attempt_id"],
        "file_hash": identity["file_hash"],
        "occurred_at": time.time(),
        "duration_seconds": identity["duration_seconds"],
    }


class RuntimeReviewTests(fixtures.FixtureBase):
    """Keep real ownership, admission, event queue, and observer threads connected."""

    multi = fixtures.RotationCases.multi
    make = admission.AdmissionTests.make

    def wait_for(self, predicate, timeout=3) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(0.01)
        self.fail("controller worker did not settle the expected state")

    def endpoint(self, controller, **options: Any) -> Any:
        value = endpoints.FireplaceEndpoints(
            lambda *_a, **_k: None, self.root, ValueError, **options
        )
        value._controller = controller
        return value

    def test_owned_next_can_fall_back_after_replacement_never_progresses(self) -> None:
        controller = self.multi(operation_timeout=8)
        controller.start("initial")
        native = controller._rpc

        def stall_second(method, params, deadline) -> Any:
            value = native(method, params, deadline)
            if method == "Player.GetProperties" and self.kodi.file == str(
                self.root / "1.webm"
            ):
                value["time"] = {"seconds": 0}
            return value

        controller._rpc = stall_second
        proof = controller.next("replace-with-fallback")
        self.assertEqual(proof["source_id"], "local-2")
        self.assertTrue(proof["progressing"])
        opened = [
            args["item"]["file"]
            for name, args in self.kodi.calls
            if name == "Player.Open"
        ]
        self.assertEqual(
            opened, [str(self.root / (str(i) + ".webm")) for i in range(3)]
        )

    def test_restart_observes_pending_until_native_progress_without_status_poll(
        self,
    ) -> None:
        original = self.multi()
        original.start("survives-restart")
        original.close()
        selection = self.root / "fireplace-selection.json"
        state = json.loads(selection.read_text())
        state["pending"] = {**state["active"], "phase": "opening"}
        state["active"] = None
        selection.write_text(json.dumps(state))
        before = list(self.kodi.calls)
        restored = self.multi(auto_monitor=True)
        restored.native_event(event(restored._pending, "started"))
        self.wait_for(lambda: restored.status()["state"] == "playing")
        self.assertTrue(restored._active["autoplay_armed"])
        self.assertIsNone(json.loads(selection.read_text())["pending"])
        self.assertEqual(restored.status()["request_id"], "survives-restart")
        self.assertFalse(
            [
                name
                for name, _ in self.kodi.calls[len(before) :]
                if name in {"Player.Open", "Player.Stop", "Player.SetRepeat"}
            ]
        )

    def test_started_inside_open_arms_real_worker_and_eof_opens_next(self) -> None:
        controller = self.multi(auto_monitor=True)
        native = controller._rpc

        def notify_started(method, params, deadline) -> Any:
            value = native(method, params, deadline)
            if method == "Player.Open":
                controller.native_event(event(controller._pending, "started"))
            return value

        controller._rpc = notify_started
        controller.start("callback-during-launch")
        self.wait_for(lambda: controller._active.get("autoplay_armed"))
        old = dict(controller._active)
        self.kodi.file, self.kodi.speed = None, 0
        controller.native_event(event(old, "ended"))
        self.wait_for(
            lambda: (
                controller.status().get("source_id") == "local-1"
                and controller.status()["state"] == "playing"
            )
        )
        self.assertEqual(sum(name == "Player.Open" for name, _ in self.kodi.calls), 2)

    def test_one_failed_event_does_not_strand_following_stop_callback(self) -> None:
        controller = self.multi(auto_monitor=True)
        controller.start("events")
        original = controller._store
        failed = False

        def fail_once() -> None:
            nonlocal failed
            if not failed:
                failed = True
                message = "fixture-storage-failure"
                raise OSError(message)
            original()

        with patch.object(controller, "_store", side_effect=fail_once):
            with controller._lock:
                controller.native_event(event(controller._active, "started"))
                controller.native_event(event(controller._active, "stopped"))
            self.wait_for(lambda: controller._active.get("manual_intervened"))
        self.assertTrue(failed)
        self.assertFalse(controller._active["autoplay_armed"])
        self.assertTrue(controller._events.empty())

    def test_http_status_reads_published_receipt_without_native_rpc(self) -> None:
        controller = self.multi()
        controller.start("status")
        before = list(self.kodi.calls)
        proof = self.endpoint(controller).status()
        self.assertEqual(proof["request_id"], "status")
        self.assertEqual(self.kodi.calls, before)

    def test_power_fence_does_not_wait_for_resolver_or_issue_native_commands(
        self,
    ) -> None:
        entered, release, fenced = (
            threading.Event(),
            threading.Event(),
            threading.Event(),
        )
        failures = []

        def resolve(source, _deadline) -> dict[str, Any]:
            entered.set()
            if not release.wait(3):
                raise TimeoutError
            return {"file": source["path"]}

        controller = self.multi(resolver=resolve)

        def launch() -> None:
            try:
                controller.start("power-race")
            except fixtures.fireplace.FireplaceError as error:
"""Reconcile one delayed native Open without extending transport or Stop waits."""

from __future__ import annotations

import ast
import importlib.util
import io
import json
import threading
import types
import urllib.error
from pathlib import Path
from typing import Any
from unittest.mock import patch

import test_rotation as fixtures

ROOT = Path(__file__).resolve().parents[2]


class NativeStartupBudgetCases(fixtures.FixtureBase):
    """Execute the real bridge transport, rotation and repeat owner together."""

    def setUp(self) -> None:
        super().setUp()
        self.clock = types.SimpleNamespace(now=100.0)
        self.fake_time = types.SimpleNamespace(monotonic=lambda: self.clock.now)
        self.visible_after = 12.0
        self.open_mode = "ok"
        self.read_failures = 0
        self.opened_at = None
        self.queued_file = None
        self.transports = []
        self.events = []
        self.tick = lambda: None
        for module in (fixtures.fireplace, fixtures.fireplace._rotation):
            time_patch = patch.object(module, "time", self.fake_time)
            time_patch.start()
            self.addCleanup(time_patch.stop)
        self.bridge_rpc = self.load_bridge_rpc()

    def audit(self, stage: str, **fields: Any) -> None:
        self.events.append({"stage": stage, **fields})

    def load_bridge_rpc(self) -> Any:
        path = ROOT / "scripts/host/ha-host-actions.py"
        tree = ast.parse(path.read_text(), filename=str(path))
        selected = [
            node
            for node in tree.body
            if isinstance(node, ast.FunctionDef) and node.name == "_fireplace_rpc"
        ]
        if selected:
            module = types.ModuleType("native_startup_bridge")
            module.Any = Any
            module.time = self.fake_time
            module.urllib = urllib
            module.FireplaceError = fixtures.fireplace.FireplaceError
            module._fireplace_module = fixtures.fireplace
            module.kodi_jsonrpc = self.jsonrpc
            module.logging = types.SimpleNamespace(
                getLogger=lambda _name: types.SimpleNamespace(
                    info=lambda template, *args: self.audit(template % args)
                )
            )
            module.__spec__ = importlib.util.spec_from_file_location(
                module.__name__, path
            )
            code = compile(
                ast.Module(body=selected, type_ignores=[]), str(path), "exec"
            )
            exec(code, module.__dict__)  # noqa: S102 - exact production transport only
            return module._fireplace_rpc
        path = ROOT / "scripts/host/ha_host_fireplace.py"
        spec = importlib.util.spec_from_file_location("native_startup_endpoint", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.time = self.fake_time
        module._fireplace_module = fixtures.fireplace
        module.FireplaceError = fixtures.fireplace.FireplaceError
        return module.FireplaceEndpoints(
            self.jsonrpc, self.root, ValueError, audit=self.audit
        ).rpc

    def jsonrpc(self, method, params, *, timeout: float) -> dict[str, Any]:
        self.transports.append((method, timeout, self.clock.now))
        self.clock.now += 0.01
        if method == "Player.Open":
            self.kodi.calls.append((method, dict(params)))
            if self.open_mode == "http_rejected":
                private_url = "https://private.invalid/?secret=value"
                raise urllib.error.HTTPError(
                    private_url,
                    403,
                    "denied",
                    {},
                    io.BytesIO(),
                )
            if self.open_mode == "rejected":
                return {"ok": True, "body": {"error": {"code": -32602}}}
            self.opened_at, self.queued_file = self.clock.now, params["item"]["file"]
            if self.open_mode == "timeout":
                self.clock.now += timeout / 2
                self.tick()
                self.clock.now += timeout / 2
                message = "https://private.invalid/?secret=value"
                raise TimeoutError(message)
            return {"ok": True, "body": {"result": "OK"}}
        self.tick()
        if (
            self.opened_at is not None
            and self.clock.now >= self.opened_at + self.visible_after
        ):
            self.kodi.file, self.kodi.speed = self.queued_file, 1
        if (
            method == "Player.GetActivePlayers"
            and self.opened_at is not None
            and self.read_failures
        ):
            self.read_failures -= 1
            self.clock.now += timeout
            message = "private read timeout"
            raise TimeoutError(message)
        result = self.kodi.rpc(method, params, self.clock.now + timeout)
        if method == "Player.GetProperties":
            elapsed = max(
                0.0,
                self.clock.now
                - (self.opened_at or self.clock.now)
                - self.visible_after,
            )
            result["time"] = {
                "hours": 0,
                "minutes": 0,
                "seconds": int(elapsed),
                "milliseconds": round(elapsed % 1 * 1000),
            }
        return {"ok": True, "body": {"result": result}}

    def controller(self, **options: Any) -> Any:
        controller = fixtures.fireplace.FireplaceController(
            self.bridge_rpc,
            self.root / "owner.json",
            sources=[
                fixtures.reviewed(
                    {
                        "id": "local-single",
                        "kind": "local",
                        "path": str(self.media),
                        "sha256": self.sha,
                        "title": self.media.name,
                    }
                )
            ],
            auto_monitor=False,
            **options,
        )
        self.controllers.append(controller)
        for event in (controller._closing, controller._owner._closing):
            wait_patch = patch.object(event, "wait", side_effect=self.wait_tick)
            wait_patch.start()
            self.addCleanup(wait_patch.stop)
        return controller

    def wait_tick(self, timeout: float) -> bool:
        self.clock.now += timeout
        self.tick()
        return False

    def assert_one_open(self) -> None:
scripts/host/ha_kodi_fireplace.py:3:Verified fireplace playback with durable, narrowly owned repeat cleanup.
scripts/host/ha_kodi_fireplace.py:28:MEDIA_PATH = Path("/home/ultra/KodiLibrary/Ambience/fireplace-fastily-1080p.webm")
scripts/host/ha_kodi_fireplace.py:74:    descriptor, temporary = tempfile.mkstemp(prefix=".fireplace-", dir=path.parent)
scripts/host/ha_kodi_fireplace.py:781:                target=self._monitor, name="kodi-fireplace", daemon=True
scripts/host/ha_kodi_fireplace.py:814:    "ha_kodi_fireplace_rotation",
scripts/host/ha_kodi_fireplace.py:815:    Path(__file__).with_name("ha_kodi_fireplace_rotation.py"),
scripts/host/ha-host-actions.py:55:            "ha_host_fireplace",
scripts/host/ha-host-actions.py:67:import ha_host_fireplace as _fireplace_http  # noqa: E402 - verified isolated bundle
scripts/host/ha-host-actions.py:93:FireplaceError = _fireplace_http.FireplaceError
scripts/host/ha-host-actions.py:94:RpcNotDispatchedError = _fireplace_http.RpcNotDispatchedError
scripts/host/ha-host-actions.py:95:ManifestError = _fireplace_http.ManifestError
scripts/host/ha-host-actions.py:376:        "Authorization",
scripts/host/ha-host-actions.py:551:        raise InvalidInput(error_message)
scripts/host/ha-host-actions.py:560:        raise InvalidInput(error_message)
scripts/host/ha-host-actions.py:576:            raise InvalidInput(error_message)
scripts/host/ha-host-actions.py:579:        raise InvalidInput(error_message)
scripts/host/ha-host-actions.py:931:            "Authorization",
scripts/host/ha-host-actions.py:997:    # Revoke delayed fireplace work before waiting on a bounded phone actor.
scripts/host/ha-host-actions.py:999:    _fireplace_endpoints.cancel_for_power()
scripts/host/ha-host-actions.py:1001:    result = _fireplace_endpoints.stop(run, kodi_running, kodi_jsonrpc_quit, KODI_UNIT)
scripts/host/ha-host-actions.py:1572:class InvalidInput(ValueError):  # noqa: N818
scripts/host/ha-host-actions.py:1629:        raise InvalidInput(error_message)
scripts/host/ha-host-actions.py:1639:        raise InvalidInput(error_message) from exc
scripts/host/ha-host-actions.py:1648:        raise InvalidInput(error_message)
scripts/host/ha-host-actions.py:1657:        raise InvalidInput(error_message)
scripts/host/ha-host-actions.py:1676:        raise InvalidInput(error_message)
scripts/host/ha-host-actions.py:1682:            raise InvalidInput(error_message)
scripts/host/ha-host-actions.py:1771:        raise InvalidInput(error_message) from exc
scripts/host/ha-host-actions.py:1774:        raise InvalidInput(error_message)
scripts/host/ha-host-actions.py:1783:        raise InvalidInput(error_message)
scripts/host/ha-host-actions.py:1786:    except InvalidInput:
scripts/host/ha-host-actions.py:1790:    except InvalidInput:
scripts/host/ha-host-actions.py:1795:        raise InvalidInput(error_message)
scripts/host/ha-host-actions.py:1815:        raise InvalidInput(error_message)
scripts/host/ha-host-actions.py:1959:    InvalidInput,
scripts/host/ha-host-actions.py:2061:                raise InvalidInput(msg)
scripts/host/ha-host-actions.py:2092:        raise InvalidInput(msg)
scripts/host/ha-host-actions.py:2098:            raise InvalidInput(msg)
scripts/host/ha-host-actions.py:2102:            raise InvalidInput(msg)
scripts/host/ha-host-actions.py:2106:            raise InvalidInput(msg)
scripts/host/ha-host-actions.py:2155:        raise InvalidInput(error_message)
scripts/host/ha-host-actions.py:2158:        raise InvalidInput(error_message)
scripts/host/ha-host-actions.py:2249:_fireplace_endpoints = _fireplace_http.FireplaceEndpoints(
scripts/host/ha-host-actions.py:2250:    kodi_jsonrpc, CONFIG_DIR, InvalidInput, audit=_audit
scripts/host/ha-host-actions.py:2252:kodi_fireplace = _fireplace_endpoints.command
scripts/host/ha-host-actions.py:2253:kodi_fireplace_status = _fireplace_endpoints.status
scripts/host/ha-host-actions.py:2254:kodi_youtube_manifest = _fireplace_endpoints.manifest
scripts/host/ha-host-actions.py:2258:    ("GET", "/kodi/fireplace"): kodi_fireplace_status,
scripts/host/ha-host-actions.py:2259:    ("POST", "/kodi/fireplace"): kodi_fireplace,
scripts/host/ha-host-actions.py:2289:    ("POST", "/kodi/fireplace"),
scripts/host/ha-host-actions.py:2314:_route_response = _fireplace_http.RouteResponse(
scripts/host/ha-host-actions.py:2315:    BODY_ROUTES, QUERY_ROUTES, _fireplace_endpoints
scripts/host/ha-host-actions.py:2338:        _fireplace_endpoints.recover(_audit)
scripts/host/ha-host-actions.py:2351:        _fireplace_endpoints.close()
tests/kodi_fireplace/test_review_closeout.py:19:endpoints = bridge._fireplace_http
tests/kodi_fireplace/test_review_closeout.py:56:            fixtures.fireplace._rotation.threading, "Timer", self.timers.timer
tests/kodi_fireplace/test_review_closeout.py:135:            raise fixtures.fireplace.SourceUnavailable(message)
tests/kodi_fireplace/test_review_closeout.py:139:            fixtures.fireplace.FireplaceError, "sources_unavailable"
tests/kodi_fireplace/test_review_closeout.py:165:                fixtures.fireplace.FireplaceError, "no_eligible_source"
tests/kodi_fireplace/test_review_closeout.py:225:                raise fixtures.fireplace.SourceUnavailable(message)
tests/kodi_fireplace/test_review_closeout.py:262:            except fixtures.fireplace.FireplaceError as error:
tests/kodi_fireplace/test_review_closeout.py:304:            except fixtures.fireplace.FireplaceError as error:
tests/kodi_fireplace/test_review_closeout.py:340:            patch.object(bridge, "_fireplace_endpoints", self.endpoint(controller)),
tests/kodi_fireplace/test_review_closeout.py:370:            except fixtures.fireplace.FireplaceError as error:
tests/kodi_fireplace/test_review_closeout.py:381:                patch.object(bridge, "_fireplace_endpoints", self.endpoint(controller)),
tests/kodi_fireplace/test_review_closeout.py:412:            patch.object(bridge, "_fireplace_endpoints", endpoint),
tests/kodi_fireplace/test_review_closeout.py:413:            patch.object(bridge._fireplace_http, "stop_kodi", side_effect=newer_start),
tests/kodi_fireplace/test_review_closeout.py:438:        with self.assertRaises(fixtures.fireplace.FireplaceError):
tests/kodi_fireplace/test_native_events_addon.py:41:    path = ROOT / "scripts/host/kodi/service.ha.fireplace/service.py"
tests/kodi_fireplace/test_native_events_addon.py:42:    spec = importlib.util.spec_from_file_location("native_fireplace_service", path)
tests/kodi_fireplace/test_native_events_addon.py:71:        (self.config / "fireplace-selection.json").write_text(
tests/kodi_fireplace/test_native_events_addon.py:90:    def test_unrelated_file_never_emits_authorized_eof(self) -> None:
tests/kodi_fireplace/test_native_events_addon.py:134:            self.assertEqual(request.args, ("POST", "/kodi/fireplace"))
tests/kodi_fireplace/test_native_events_addon.py:152:        path = self.config / "fireplace-selection.json"
tests/kodi_fireplace/test_native_events_addon.py:185:        self.challenge = self.config / "fireplace-listener-challenge.json"
tests/kodi_fireplace/test_native_events_addon.py:222:        self.monitor.onNotification("ha-fireplace-host", "Other.other", correct)
tests/kodi_fireplace/test_native_events_addon.py:224:            "ha-fireplace-host",
tests/kodi_fireplace/test_native_events_addon.py:228:        self.monitor.onNotification("ha-fireplace-host", "Other.listener-ready", "{}")
tests/kodi_fireplace/test_native_events_addon.py:231:            "ha-fireplace-host", "Other.listener-ready", correct

exec
/bin/bash -lc "sed -n '1940,2140p' scripts/host/ha-host-actions.py && rg -n 'event|malformed|invalid|controller' tests/kodi_fireplace/test_phone_native_boundaries.py tests/kodi_fireplace/test_media_intent_seam.py tests/kodi_fireplace/test_listener_readiness.py && sed -n '1,150p' tests/kodi_fireplace/test_manifest_http.py && sed -n '1,100p' scripts/host/ha_kodi_fireplace_rotation.py && sed -n '1,130p' scripts/host/ha_host_bundle.py && nl -ba scripts/host/ha_host_fireplace.py | sed -n '185,235p'" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 succeeded in 0ms:
# not the local inventory DB (its reserved_ip is refreshed only by `inventory
# update`), so a
# successful write is followed by exactly one `router inventory update` — otherwise
# the card
# would keep showing the old state until the hourly poll.
_write_lock = threading.Lock()
SLOTS_FULL_RE = re.compile(r"all (\d+) static lease slots are in use")


def _stdout_line(message: str) -> None:
    """Write one existing CLI diagnostic with its original newline and flush."""
    sys.stdout.write(message + "\n")
    sys.stdout.flush()


# Preserve the deployed DHCP behavior while keeping one reviewed entry point.
# Live preimage: ddc402b18bf321fd1e42ceb306965d59acf5e1f4aaac0d5219f00ce5315dc119
_dnsmasq_backend = _dhcp.DnsmasqReservations(
    lambda *args, **kwargs: router_cmd(*args, **kwargs),  # noqa: PLW0108 - retain late binding.
    InvalidInput,
    lambda message: _stdout_line(message),  # noqa: PLW0108 - helper is defined below.
)
_dhcp_host_mac = _dhcp.dhcp_host_mac
_self_lan_ip = _dhcp.self_lan_ip
_dnsmasq_container_running = _dnsmasq_backend.container_running
_dnsmasq_pins = _dnsmasq_backend.pins
_router_dhcp_serving = _dnsmasq_backend.router_dhcp_serving
_pin_target = _dnsmasq_backend.target
_dnsmasq_validate = _dnsmasq_backend.validate
_dnsmasq_restart = _dnsmasq_backend.restart
_dnsmasq_apply = _dnsmasq_backend.apply
_dnsmasq_reserve = _dnsmasq_backend.reserve
_dnsmasq_unreserve = _dnsmasq_backend.unreserve
_reserved_devices = _dnsmasq_backend.reserved_devices
network_summary = _dnsmasq_backend.network_summary


def _refresh_after_write() -> dict[str, Any]:
    if not _update_lock.acquire(timeout=60):
        return {"refreshed": False, "reason": "busy"}
    try:
        result = router_result(
            router_cmd(["inventory", "update", "--json", "--wait", "40"], timeout=60)
        )
        summary = result.get("result") if isinstance(result.get("result"), dict) else {}
        _stdout_line(
            "network write: inventory refreshed, "
            f"{summary.get('reservations')} reservations"
        )
        return {
            "refreshed": True,
            "last_poll": summary.get("at"),
            "reservations": summary.get("reservations"),
        }
    except Exception as exc:  # noqa: BLE001 - the write itself succeeded; report, don't fail it.
        _stdout_line(f"network write: inventory refresh failed: {exc!r}")
        return {"refreshed": False, "error": str(exc)[-300:]}
    finally:
        _update_lock.release()


def _reserve(mac: str, ip: str, name: str, *, dry_run: bool) -> dict[str, Any]:
    args = ["reserve", mac, ip, "--yes", "--json"]
    if name:
        args += ["--name", name]
    if dry_run:
        args.append("--dry-run")
    proc = router_cmd(args, timeout=60)
    if proc.returncode != 0:
        m = SLOTS_FULL_RE.search(f"{proc.stderr}\n{proc.stdout}")
        if m:
            # Structured for the card: it offers to replace one of the existing
            # reservations.
            error_message = f"slots_full:{m.group(1)}"
            raise RuntimeError(error_message)
    return router_result(proc)


def _unreserve(mac: str, *, dry_run: bool) -> dict[str, Any]:
    args = ["unreserve", mac, "--yes", "--json"]
    if dry_run:
        args.append("--dry-run")
    return router_result(router_cmd(args, timeout=60))


def network_pin(payload: dict[str, Any]) -> dict[str, Any]:
    """Preserve writes to the currently managed DHCP reservation source."""
    mac, ip = valid_mac(payload.get("mac")), valid_ip(payload.get("ip"))
    name = valid_name(payload.get("name"))
    dry_run = is_dry_run(payload)
    with _write_lock:
        if _pin_target() == "dnsmasq":
            out = {
                "action": "pin",
                "mac": mac,
                "ip": ip,
                "dry_run": dry_run,
                **_dnsmasq_reserve(mac, ip, name, dry_run=dry_run),
            }
        else:  # router fallback — only reached when the router verifiably serves DHCP.
            out = {
                "action": "pin",
                "mac": mac,
                "ip": ip,
                "dry_run": dry_run,
                **_reserve(mac, ip, name, dry_run=dry_run),
            }
        if not dry_run:
            out["inventory"] = _refresh_after_write()
    return out


def network_unpin(payload: dict[str, Any]) -> dict[str, Any]:
    """Remove a reservation while protecting this host's LAN address."""
    mac = valid_mac(payload.get("mac"))
    dry_run = is_dry_run(payload)
    with _write_lock:
        if _pin_target() == "dnsmasq":
            # Unpinning this host's own LAN IP would cut HA off the network.
            if _dnsmasq_pins().get(mac) == _self_lan_ip():
                msg = "protected_reservation"
                raise InvalidInput(msg)
            out = {
                "action": "unpin",
                "mac": mac,
                "dry_run": dry_run,
                **_dnsmasq_unreserve(mac, dry_run=dry_run),
            }
        else:
            out = {
                "action": "unpin",
                "mac": mac,
                "dry_run": dry_run,
                **_unreserve(mac, dry_run=dry_run),
            }
        if not dry_run:
            out["inventory"] = _refresh_after_write()
    return out


def network_pin_replace(payload: dict[str, Any]) -> dict[str, Any]:
    """
    All static-lease slots are taken: free `replace_mac`'s slot, then pin `mac` to `ip`.

    If the new reservation fails, the old one is restored (same MAC and IP).
    """
    old_mac = valid_mac(payload.get("replace_mac"))
    mac, ip = valid_mac(payload.get("mac")), valid_ip(payload.get("ip"))
    name = valid_name(payload.get("name"))
    dry_run = is_dry_run(payload)
    if old_mac == mac:
        msg = "same_device"
        raise InvalidInput(msg)
    with _write_lock:
        target = _pin_target()
        old = _reserved_devices().get(old_mac)
        if not old:
            msg = "not_reserved"
            raise InvalidInput(msg)
        if old.get("is_self"):
            # This server's LAN IP is hardcoded in HA's config (internal_url, go2rtc).
            msg = "protected_reservation"
            raise InvalidInput(msg)
        old_ip = valid_ip(old.get("reserved_ip"))
        if target == "dnsmasq" and old_ip == _self_lan_ip():
            msg = "protected_reservation"
            raise InvalidInput(msg)
        out: dict[str, Any] = {
            "action": "pin-replace",
            "source": target,
            "replace_mac": old_mac,
            "replace_ip": old_ip,
            "mac": mac,
            "ip": ip,
            "dry_run": dry_run,
        }
        _stdout_line(
            f"network pin-replace: {old_mac} {old_ip} -> {mac} {ip} "
            f"via {target} (dry_run={dry_run})"
        )
        unres, res = (
            (_dnsmasq_unreserve, _dnsmasq_reserve)
            if target == "dnsmasq"
            else (_unreserve, _reserve)
        )
        out["unreserve"] = unres(old_mac, dry_run=dry_run)
        try:
            out["reserve"] = res(mac, ip, name, dry_run=dry_run)
        except Exception as exc:
            if dry_run:
                raise
            _stdout_line(
                f"network pin-replace: reserve failed ({exc!r}); "
                f"restoring {old_mac} {old_ip}"
            )
            try:
                res(old_mac, old_ip, "", dry_run=False)
                rollback = "restored"
            except Exception as exc2:  # noqa: BLE001 - report both failures.
                rollback = f"FAILED: {exc2}"
            _refresh_after_write()
tests/kodi_fireplace/test_listener_readiness.py:15:import test_native_events_addon as native
tests/kodi_fireplace/test_listener_readiness.py:21:    """Exercise the production endpoint, real controller and real native callbacks."""
tests/kodi_fireplace/test_listener_readiness.py:90:            self.controller = self.endpoint.controller()
tests/kodi_fireplace/test_listener_readiness.py:91:        self.controllers.append(self.controller)
tests/kodi_fireplace/test_listener_readiness.py:130:                self.endpoint.command({"action": "event", **value})
tests/kodi_fireplace/test_listener_readiness.py:140:                    self.controller.start(
tests/kodi_fireplace/test_listener_readiness.py:154:            self.controller.cancel_preparation(self.controller.preparation_identity())
tests/kodi_fireplace/test_listener_readiness.py:175:        self.controller._drain_events()
tests/kodi_fireplace/test_listener_readiness.py:176:        self.assertTrue(self.controller._active["autoplay_armed"])
tests/kodi_fireplace/test_listener_readiness.py:177:        self.assertFalse(self.controller._active["native_start_pending"])
tests/kodi_fireplace/test_listener_readiness.py:185:        proof = self.controller.start("warm")
tests/kodi_fireplace/test_listener_readiness.py:188:        self.assertFalse(self.controller._active["autoplay_armed"])
tests/kodi_fireplace/test_listener_readiness.py:194:            self.controller.start("absent")
tests/kodi_fireplace/test_listener_readiness.py:198:    def test_stale_and_malformed_acknowledgements_never_release_the_barrier(
tests/kodi_fireplace/test_listener_readiness.py:224:        self.controller.cancel_preparation(self.controller.preparation_identity())
tests/kodi_fireplace/test_listener_readiness.py:245:        self.controller.start("initial")
tests/kodi_fireplace/test_listener_readiness.py:246:        self.controller._drain_events()
tests/kodi_fireplace/test_listener_readiness.py:247:        self.assertTrue(self.controller._active["autoplay_armed"])
tests/kodi_fireplace/test_listener_readiness.py:249:        automatic = self.controller._intent_seq, self.controller._manual_epoch, None
tests/kodi_fireplace/test_listener_readiness.py:267:        self.controller.start("initial-owned")
tests/kodi_fireplace/test_listener_readiness.py:290:                    self.controller.next(f"readiness-read-outage-{failed_snapshot}")
tests/kodi_fireplace/test_listener_readiness.py:309:            self.controller.start("power-revoked")
tests/kodi_fireplace/test_listener_readiness.py:317:        self.controller.start("completed")
tests/kodi_fireplace/test_listener_readiness.py:375:        proof = self.controller.start("from-slideshow")
tests/kodi_fireplace/test_listener_readiness.py:398:            self.controller.start("picture-changed")
tests/kodi_fireplace/test_listener_readiness.py:408:            self.controller.start("soundtrack-paused")
tests/kodi_fireplace/test_listener_readiness.py:416:        proof = self.controller.start("nondefault-native-playlist")
tests/kodi_fireplace/test_listener_readiness.py:430:        self.controller.start("initial-owned")
tests/kodi_fireplace/test_listener_readiness.py:435:            self.controller.next("human-repeat-during-next")
tests/kodi_fireplace/test_listener_readiness.py:454:            self.controller.start("soundtrack-repeat-changed")
tests/kodi_fireplace/test_media_intent_seam.py:18:    """Exercise the public seam using real controller and native transport fixtures."""
tests/kodi_fireplace/test_media_intent_seam.py:21:    event = native_fixtures.NativeAdvanceTests.event
tests/kodi_fireplace/test_media_intent_seam.py:33:        controller = self.multi()
tests/kodi_fireplace/test_media_intent_seam.py:34:        controller.start("active")
tests/kodi_fireplace/test_media_intent_seam.py:41:            controller._cancelled.wait(1)
tests/kodi_fireplace/test_media_intent_seam.py:44:        controller._resolver = resolve
tests/kodi_fireplace/test_media_intent_seam.py:48:                controller.next("queued")
tests/kodi_fireplace/test_media_intent_seam.py:56:            captured = controller.preparation_identity()
tests/kodi_fireplace/test_media_intent_seam.py:58:            self.assertTrue(controller.cancel_preparation(captured))
tests/kodi_fireplace/test_media_intent_seam.py:65:        self.assertEqual(controller.delivery_identities()[0]["request_id"], "active")
tests/kodi_fireplace/test_media_intent_seam.py:66:        durable = json.loads(controller._generation.read_text())
tests/kodi_fireplace/test_media_intent_seam.py:69:        controller.close()
tests/kodi_fireplace/test_media_intent_seam.py:84:        controller = self.multi()
tests/kodi_fireplace/test_media_intent_seam.py:85:        controller.start("human-command")
tests/kodi_fireplace/test_media_intent_seam.py:86:        self.arm(controller)
tests/kodi_fireplace/test_media_intent_seam.py:87:        end = self.event(controller, "ended")
tests/kodi_fireplace/test_media_intent_seam.py:88:        original = controller._rpc
tests/kodi_fireplace/test_media_intent_seam.py:93:                settlements.append(controller.delivery_identities())
tests/kodi_fireplace/test_media_intent_seam.py:96:        controller._rpc = observe_cleanup
tests/kodi_fireplace/test_media_intent_seam.py:98:        self.deliver(controller, end)
tests/kodi_fireplace/test_media_intent_seam.py:102:        child = controller.delivery_identities()[0]
tests/kodi_fireplace/test_media_intent_seam.py:106:        controller.next("new-human-command")
tests/kodi_fireplace/test_media_intent_seam.py:108:            controller.delivery_identities()[0]["intent_id"], "new-human-command"
tests/kodi_fireplace/test_media_intent_seam.py:112:        controller = self.multi()
tests/kodi_fireplace/test_media_intent_seam.py:113:        controller.start("human-command")
tests/kodi_fireplace/test_media_intent_seam.py:114:        self.arm(controller)
tests/kodi_fireplace/test_media_intent_seam.py:115:        ended = self.event(controller, "ended")
tests/kodi_fireplace/test_media_intent_seam.py:117:        original = controller._rpc
tests/kodi_fireplace/test_media_intent_seam.py:121:                seen.extend(controller.delivery_identities())
tests/kodi_fireplace/test_media_intent_seam.py:124:        controller._rpc = observe_open
tests/kodi_fireplace/test_media_intent_seam.py:126:        self.deliver(controller, ended)
tests/kodi_fireplace/test_media_intent_seam.py:131:            {row["phase"] for row in controller.delivery_identities()}, {"active"}
tests/kodi_fireplace/test_media_intent_seam.py:135:        controller = self.multi()
tests/kodi_fireplace/test_media_intent_seam.py:136:        controller.start("human-command")
tests/kodi_fireplace/test_media_intent_seam.py:137:        self.arm(controller)
tests/kodi_fireplace/test_media_intent_seam.py:139:        original = controller._rpc
tests/kodi_fireplace/test_media_intent_seam.py:142:            captured.extend(controller.delivery_identities())
tests/kodi_fireplace/test_media_intent_seam.py:145:        controller._rpc = observe_rpc
tests/kodi_fireplace/test_media_intent_seam.py:147:        controller.observe()
tests/kodi_fireplace/test_media_intent_seam.py:150:            "ended", {row["phase"] for row in controller.delivery_identities()}
tests/kodi_fireplace/test_media_intent_seam.py:153:    def test_controller_dispatch_and_raw_transport_do_not_recurse(self) -> None:
tests/kodi_fireplace/test_media_intent_seam.py:167:        controller = Mock()
tests/kodi_fireplace/test_media_intent_seam.py:169:            module._fireplace_module, "FireplaceController", return_value=controller
tests/kodi_fireplace/test_media_intent_seam.py:171:            endpoint.controller()
tests/kodi_fireplace/test_media_intent_seam.py:186:        controller = self.multi(operation_timeout=5)
tests/kodi_fireplace/test_media_intent_seam.py:187:        controller.start("active")
tests/kodi_fireplace/test_media_intent_seam.py:201:        controller._resolver = resolve
tests/kodi_fireplace/test_media_intent_seam.py:205:                controller.next("preparing")
tests/kodi_fireplace/test_media_intent_seam.py:211:                outcome.append(("ok", controller.cancel_preparation(identity)))
tests/kodi_fireplace/test_media_intent_seam.py:222:            identity = controller.preparation_identity()
tests/kodi_fireplace/test_media_intent_seam.py:230:            durable = json.loads(controller._generation.read_text())
tests/kodi_fireplace/test_media_intent_seam.py:243:        controller.observe()
tests/kodi_fireplace/test_media_intent_seam.py:244:        self.assertIsNone(controller.preparation_identity())
tests/kodi_fireplace/test_media_intent_seam.py:245:        self.assertEqual(controller.delivery_identities()[0]["request_id"], "active")
tests/kodi_fireplace/test_media_intent_seam.py:252:        (self.root / "fireplace-policy.json").write_text("{invalid-json")
tests/kodi_fireplace/test_media_intent_seam.py:253:        controller = self.multi()
tests/kodi_fireplace/test_media_intent_seam.py:254:        self.assertIsNone(controller.preparation_identity())
tests/kodi_fireplace/test_media_intent_seam.py:255:        self.assertFalse(controller.cancel_preparation(None))
tests/kodi_fireplace/test_media_intent_seam.py:259:            controller.start("still-reject-this-fireplace")
tests/kodi_fireplace/test_phone_native_boundaries.py:52:        fixture.current_controller = None
tests/kodi_fireplace/test_phone_native_boundaries.py:65:        controller = fixture.fireplace()
tests/kodi_fireplace/test_phone_native_boundaries.py:69:        controller.stop()
tests/kodi_fireplace/test_phone_native_boundaries.py:200:    def test_invalid_config_start_still_prunes_old_owned_logs(self) -> None:
tests/kodi_fireplace/test_phone_native_boundaries.py:251:                    {"http_proxy": "http://untrusted.invalid:8128", "no_proxy": ""},
tests/kodi_fireplace/test_phone_native_boundaries.py:306:            "ha_kodi_fireplace_events.py",
"""Authenticated manifest delivery and fireplace request boundary regressions."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from unittest.mock import patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]


def load(name) -> Any:
    spec = importlib.util.spec_from_file_location(
        name, ROOT / "scripts/host" / (name + ".py")
    )
    module = importlib.util.module_from_spec(spec)
    with patch.object(sys, "path", [str(ROOT / "scripts/host"), *sys.path]):
        spec.loader.exec_module(module)
    return module


manifest = load("ha_kodi_youtube_manifest")
bridge = load("ha-host-actions")


class ManifestFixture(unittest.TestCase):
    """Exercise manifest fixture behavior with deterministic native fixtures."""

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.state = self.root / "youtube"
        self.ident = str(uuid4())
        self.directory = self.state / "requests" / self.ident
        self.directory.mkdir(parents=True)
        self.payload = b'<?xml version="1.0"?><MPD></MPD>'
        self.media = self.directory / "manifest.mpd"
        self.media.write_bytes(self.payload)
        self.descriptor = {
            "version": 1,
            "request_id": self.ident,
            "manifest_file": str(self.media),
            "manifest_sha256": hashlib.sha256(self.payload).hexdigest(),
        }
        (self.directory / "descriptor.json").write_text(json.dumps(self.descriptor))
        (self.state / "current-request.json").write_text(
            json.dumps({"request_id": self.ident})
        )
        self.query = {"request_id": [self.ident]}

    def tearDown(self) -> None:
        self.temp.cleanup()


class ManifestCases(ManifestFixture):
    """Exercise manifest cases behavior with deterministic native fixtures."""

    def test_returns_only_the_current_verified_bytes(self) -> None:
        self.assertEqual(manifest.read_manifest(self.state, self.query), self.payload)

    def test_stale_generation_and_modified_manifest_fail_closed(self) -> None:
        self.media.write_bytes(b"changed")
        with self.assertRaisesRegex(manifest.ManifestError, "manifest_unavailable"):
            manifest.read_manifest(self.state, self.query)
        self.media.write_bytes(self.payload)
        (self.state / "current-request.json").write_text(
            json.dumps({"request_id": str(uuid4())})
        )
        with self.assertRaisesRegex(manifest.ManifestError, "request_cancelled"):
            manifest.read_manifest(self.state, self.query)

    def test_rejects_duplicate_unknown_and_noncanonical_parameters(self) -> None:
        for query in (
            {},
            {"request_id": [self.ident, self.ident]},
            {"request_id": ["../other"]},
            {"request_id": [self.ident.replace("-", "")]},
            {"request_id": [self.ident], "filename": ["/private/file"]},
        ):
            with self.subTest(query=query), self.assertRaises(manifest.ManifestError):
                manifest.read_manifest(self.state, query)

    def test_symlink_cannot_serve_an_unrelated_file(self) -> None:
        other = self.root / "private-secret"
        other.write_bytes(self.payload)
        self.media.unlink()
        self.media.symlink_to(other)
        with self.assertRaises(manifest.ManifestError):
            manifest.read_manifest(self.state, self.query)


class ManifestHttpCases(ManifestFixture):
    """Exercise manifest http cases behavior with deterministic native fixtures."""

    def setUp(self) -> None:
        super().setUp()
        self.config = patch.object(bridge._fireplace_endpoints, "config_dir", self.root)
        self.config.start()
        self.token = patch.object(bridge.Handler, "token", "fixture-token")
        self.token.start()
        self.server = bridge.ThreadingHTTPServer(("127.0.0.1", 0), bridge.Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        # Every request below targets this fixture-owned loopback HTTP server.
        port = self.server.server_address[1]
        self.url = (
            f"http://127.0.0.1:{port}/kodi/youtube/manifest?request_id={self.ident}"
        )

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.token.stop()
        self.config.stop()
        super().tearDown()

    def test_manifest_requires_existing_bridge_auth_and_has_no_cache(self) -> None:
        for headers in ({}, {"X-HA-Host-Token": "wrong-token"}):
            with self.assertRaises(urllib.error.HTTPError) as failure:
                urllib.request.urlopen(  # noqa: S310
                    urllib.request.Request(  # noqa: S310
                        self.url, headers=headers
                    ),
                    timeout=2,
                )
            self.assertEqual(failure.exception.code, 403)
        request = urllib.request.Request(  # noqa: S310
            self.url, headers={"X-HA-Host-Token": "fixture-token"}
        )
        with urllib.request.urlopen(request, timeout=2) as response:  # noqa: S310
            self.assertEqual(response.headers["Content-Type"], "application/dash+xml")
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertEqual(response.read(), self.payload)

    def test_cancelled_manifest_never_serves_previous_bytes(self) -> None:
        (self.state / "current-request.json").write_text(
            json.dumps({"request_id": str(uuid4())})
        )
        request = urllib.request.Request(  # noqa: S310
# Copyright (c) 2026 alex-mextner
"""Select fresh admitted sources around durable Kodi repeat ownership."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import logging
import os
import queue
import random
import re
import signal
import stat
import subprocess
import sys
import threading
import time
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import uuid4

if TYPE_CHECKING:
    from collections.abc import Callable

SOURCE_ID = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")
YOUTUBE_ID = re.compile(r"[A-Za-z0-9_-]{11}\Z")
VIRTUAL_FILE = "/__ha_verified_fireplace__"
MINIMUM_CATALOG_SOURCES = 2
OBSERVATION_MAX_AGE_SECONDS = 5.0
PROGRESS_MAX_AGE_SECONDS = 5.0
SOURCE_PREPARATION_TIMEOUT = 45.0
NATIVE_STARTUP_TIMEOUT = 45.0
LAUNCH_TIMEOUT = 100.0
_events_spec = importlib.util.spec_from_file_location(
    "ha_kodi_fireplace_events", Path(__file__).with_name("ha_kodi_fireplace_events.py")
)
_events = importlib.util.module_from_spec(_events_spec)
_events_spec.loader.exec_module(_events)
REQUEST_ID, HASH, seconds = _events.REQUEST_ID, _events.HASH, _events.seconds

_policy_spec = importlib.util.spec_from_file_location(
    "ha_kodi_fireplace_policy", Path(__file__).with_name("ha_kodi_fireplace_policy.py")
)
_policy = importlib.util.module_from_spec(_policy_spec)
_policy_spec.loader.exec_module(_policy)


def utc() -> str:
    """Return the current UTC instant in the receipt timestamp format."""
    return datetime.now(UTC).isoformat()


def file_hash(value: str) -> str:
    """Hash a native file identity without Kodi transport-header suffixes."""
    return hashlib.sha256(value.split("|", 1)[0].encode()).hexdigest()


def catalog_item(source: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize one fixed catalog entry."""
    item = dict(source)
    if not SOURCE_ID.fullmatch(str(item.get("id", ""))):
        error_message = "invalid_source_id"
        raise ValueError(error_message)
    if item.get("kind") == "local":
        name = item.get("filename", "")
        if Path(name).name != name or not HASH.fullmatch(str(item.get("sha256", ""))):
            error_message = "invalid_local_source"
            raise ValueError(error_message)
        item["path"] = str(Path.home() / "KodiLibrary/Ambience" / name)
    elif item.get("kind") != "youtube" or not YOUTUBE_ID.fullmatch(
        str(item.get("youtube_id", ""))
    ):
        error_message = "invalid_youtube_source"
        raise ValueError(error_message)
    return item


def catalog(
    media_path: Path | str | None, expected_sha256: str | None
) -> list[dict[str, Any]]:
    """Load the source catalog or the explicitly supplied legacy asset."""
    if media_path is not None:
        return [
            {
                "id": "local-single",
                "kind": "local",
                "path": str(media_path),
                "sha256": expected_sha256,
                "title": Path(media_path).name,
            }
        ]
    data = json.loads(Path(__file__).with_name("kodi_fireplaces.json").read_text())
    if data.get("version") != 1 or not isinstance(data.get("sources"), list):
        error_message = "invalid_catalog"
        raise ValueError(error_message)
    result = [catalog_item(source) for source in data["sources"]]
# Copyright (C) 2026 alex-mextner
"""Import only adjacent host modules without adding an ambient search path."""

from __future__ import annotations

import importlib
import importlib.abc
import importlib.util
import os
import stat
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from importlib.machinery import ModuleSpec

PREFIXES = ("ha_host_", "ha_kodi_", "ha_youtube_")
WRITABLE_BY_OTHERS = 0o022
# These standalone core modules intentionally load each other by explicit file
# specs. Validate their whole direct closure before the first spec can execute.
FIREPLACE_SPECS = (
    "ha_kodi_fireplace",
    "ha_kodi_fireplace_rotation",
    "ha_kodi_fireplace_events",
    "ha_kodi_fireplace_policy",
    "ha_kodi_fireplace_readiness",
    "ha_kodi_youtube_manifest",
)


def _source(root: Path, name: str) -> Path:
    """Reject absent, redirected, or writable sibling code before importing it."""
    if not name.isidentifier() or not name.startswith(PREFIXES):
        message = "untrusted_bundle_name"
        raise ImportError(message)
    source = root / (name + ".py")
    try:
        metadata = source.lstat()
    except OSError as error:
        message = "trusted_bundle_missing"
        raise ModuleNotFoundError(message) from error
    if (
        not stat.S_ISREG(metadata.st_mode)
        or metadata.st_uid not in {0, os.getuid()}
        or metadata.st_mode & WRITABLE_BY_OTHERS
        or source.resolve().parent != root
    ):
        message = "untrusted_bundle_source"
        raise ImportError(message)
    return source


def _validate_cached(root: Path) -> None:
    """Do not reuse a module previously supplied by another directory."""
    for name, module in tuple(sys.modules.items()):
        if not name.startswith(PREFIXES) or "." in name:
            continue
        source = _source(root, name)
        origin = getattr(module, "__file__", None)
        if not origin or Path(origin).resolve() != source:
            message = "untrusted_bundle_cached_module"
            raise ImportError(message)


class _SiblingFinder(importlib.abc.MetaPathFinder):
    """Resolve the bounded host namespace only while a bundle is imported."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def find_spec(
        self, fullname: str, path: Any = None, target: Any = None
    ) -> ModuleSpec | None:
        del path, target
        if "." in fullname or not fullname.startswith(PREFIXES):
            return None
        return importlib.util.spec_from_file_location(
            fullname, _source(self.root, fullname)
        )


def load(entry: str, names: tuple[str, ...]) -> None:
    """Load the explicit eager closure; restore all import search state afterward."""
    root = Path(__file__).resolve().parent
    if Path(entry).resolve().parent != root:
        message = "bundle_entry_mismatch"
        raise ImportError(message)
    _validate_cached(root)
    if "ha_host_fireplace" in names:
        for name in FIREPLACE_SPECS:
            _source(root, name)
    finder = _SiblingFinder(root)
    original = set(sys.modules)
    sys.meta_path.insert(0, finder)
    try:
        for name in names:
            _source(root, name)
            importlib.import_module(name)
        _validate_cached(root)
    except BaseException:
        for name in set(sys.modules) - original:
            if name.startswith(PREFIXES):
                sys.modules.pop(name, None)
        raise
    finally:
        sys.meta_path.remove(finder)
   185	                or re.fullmatch(r"[A-Za-z0-9_-]{1,64}", source_id) is None
   186	            )
   187	        ):
   188	            error_message = "invalid_fireplace_action"
   189	            raise self.invalid_input(error_message)
   190	
   191	    def command(self, payload: dict[str, Any]) -> dict[str, Any]:
   192	        """Validate fixed actions before constructing any playback controller."""
   193	        if not isinstance(payload, dict) or not isinstance(payload.get("action"), str):
   194	            error_message = "invalid_fireplace_action"
   195	            raise self.invalid_input(error_message)
   196	        action = payload["action"]
   197	        if action == "listener_ready":
   198	            try:
   199	                accepted = self._readiness.acknowledge(payload)
   200	            except ValueError as error:
   201	                error_message = "invalid_listener_readiness"
   202	                raise self.invalid_input(error_message) from error
   203	            return {"accepted": accepted}
   204	        if action in {"start", "next", "preflight"}:
   205	            self._validate_request(payload)
   206	            controller = self.controller()
   207	            return getattr(controller, action)(payload.get("request_id"))
   208	        if action == "stop" and set(payload) == {"action"}:
   209	            return self.controller().stop()
   210	        if action in {"favorite", "exclude", "normal"}:
   211	            self._validate_preference(payload)
   212	            return self.controller().preference(payload.get("source_id"), action)
   213	        if action == "event":
   214	            return self._native_event(payload)
   215	        error_message = "invalid_fireplace_action"
   216	        raise self.invalid_input(error_message)
   217	
   218	    def _native_event(self, payload: dict[str, Any]) -> dict[str, Any]:
   219	        """Validate the native event before constructing its playback controller."""
   220	        event = {key: value for key, value in payload.items() if key != "action"}
   221	        try:
   222	            _fireplace_module.FireplaceController.validate_event(event)
   223	        except ValueError as error:
   224	            error_message = "invalid_fireplace_event"
   225	            raise self.invalid_input(error_message) from error
   226	        return self.controller().native_event(event)
   227	
   228	    def _power_failure(self, outcome: str, error: Exception) -> None:
   229	        """Keep local reconciliation diagnostics from delaying native shutdown."""
   230	        error_class = type(error).__name__
   231	        _LOGGER.warning("Fireplace power %s (%s)", outcome, error_class)
   232	        if self._audit is not None:
   233	            try:
   234	                self._audit(
   235	                    "fireplace_power_stop", outcome=outcome, error_class=error_class

codex
The helper preserves the original validation and dispatch order. I’m checking for less obvious regressions: initialization before validation, changed exception handling, shared event state during concurrent requests, and callers or test loaders that could miss the new method.
exec
/bin/bash -lc "rg -n 'class Handler|def read_json_body|def _auth|compare_digest|json.loads|def do_POST|def handle_route|_route_response.send' scripts/host/ha-host-actions.py scripts/host/ha_host_http.py && sed -n '145,205p' tests/kodi_fireplace/test_media_intent_seam.py && rg -n 'invalid.*event|malformed.*event|event.*invalid|event.*controller|command\\(' tests/kodi_fireplace/test_phone_native_boundaries.py tests/kodi_fireplace/test_native_advance.py tests/kodi_fireplace/test_http.py && rg -n 'class FireplaceController|FireplaceEvents' scripts/host/ha_kodi_fireplace_rotation.py scripts/host/ha_kodi_fireplace.py && sed -n '1,55p' tests/kodi_fireplace/test_manifest_http.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 exited 2 in 0ms:
scripts/host/ha_host_http.py:40:        value = json.loads(raw)
scripts/host/ha_host_http.py:115:    class Handler(BaseHTTPRequestHandler):
scripts/host/ha_host_http.py:129:            return hmac.compare_digest(supplied, self.token)
scripts/host/ha_host_http.py:142:        def read_json_body(self) -> dict[str, Any]:
scripts/host/ha_host_http.py:150:            parsed = json.loads(raw.decode("utf-8"))
scripts/host/ha_host_http.py:167:        def handle_route(self) -> None:
scripts/host/ha_host_http.py:226:        def do_POST(self) -> None:
scripts/host/ha-host-actions.py:383:        decoded: Any = json.loads(body)
scripts/host/ha-host-actions.py:591:        or not hmac.compare_digest(previous[0], _kodi_text_fingerprint(before))
scripts/host/ha-host-actions.py:949:                decoded = json.loads(response.read().decode("utf-8"))
scripts/host/ha-host-actions.py:1396:        payload = json.loads(stdout)
scripts/host/ha-host-actions.py:1604:        parsed: Any = json.loads(out) if out else None
scripts/host/ha-host-actions.py:1713:        data = json.loads(proc.stdout)
        controller._rpc = observe_rpc
        self.kodi.file, self.kodi.speed = None, 0
        controller.observe()
        self.assertNotIn("ended", {row["phase"] for row in captured})
        self.assertNotIn(
            "ended", {row["phase"] for row in controller.delivery_identities()}
        )

    def test_controller_dispatch_and_raw_transport_do_not_recurse(self) -> None:
        path = Path(fixtures.fireplace.__file__).with_name("ha_host_fireplace.py")
        spec = importlib.util.spec_from_file_location("intent_seam_endpoints", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        transport = Mock(return_value={"ok": True, "body": {"result": "native-result"}})
        endpoint = module.FireplaceEndpoints(transport, self.root, ValueError)
        captured = []

        def admit(method, params, deadline) -> Any:
            captured.append(method)
            return endpoint.rpc(method, params, deadline)

        endpoint.bind_media_rpc(admit)
        controller = Mock()
        with patch.object(
            module._fireplace_module, "FireplaceController", return_value=controller
        ) as factory:
            endpoint.controller()
            bound = factory.call_args.args[0]
        self.assertEqual(
            bound("Player.GetActivePlayers", {}, time.monotonic() + 1), "native-result"
        )
        self.assertEqual(captured, ["Player.GetActivePlayers"])
        endpoint.rpc("Player.GetActivePlayers", {}, time.monotonic() + 1)
        self.assertEqual(len(captured), 1)
        self.assertEqual(transport.call_count, 2)
        with self.assertRaisesRegex(RuntimeError, "already_created"):
            endpoint.bind_media_rpc(admit)

    def test_durable_preparation_fence_succeeds_while_resolver_is_still_retiring(
        self,
    ) -> None:
        controller = self.multi(operation_timeout=5)
        controller.start("active")
        active_file = self.kodi.file
        entered, release, returned = (
            threading.Event(),
            threading.Event(),
            threading.Event(),
        )
        launch_errors, outcome = [], []

        def resolve(source, _deadline) -> dict[str, Any]:
            entered.set()
            release.wait(3)
            return {"file": source["path"]}

        controller._resolver = resolve

        def launch() -> None:
            try:
                controller.next("preparing")
rg: tests/kodi_fireplace/test_native_advance.py: No such file or directory (os error 2)
rg: tests/kodi_fireplace/test_http.py: No such file or directory (os error 2)

exec
/bin/bash -lc "sed -n '110,230p' scripts/host/ha_host_http.py && rg -n 'class FireplaceController|FireplaceEvents' scripts/host/ha_kodi_fireplace_rotation.py scripts/host/ha_kodi_fireplace.py && rg -n 'invalid.*event|malformed.*event|event.*invalid|event.*controller|command\\(' tests/kodi_fireplace/test_phone_native_boundaries.py tests/kodi_fireplace/test_native_events.py && sed -n '1,55p' tests/kodi_fireplace/test_manifest_http.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 exited 2 in 0ms:


def make_handler(host: dict[str, Any]) -> type[BaseHTTPRequestHandler]:
    """Bind the existing route namespace without freezing its injectable callbacks."""

    class Handler(BaseHTTPRequestHandler):
        """Serve the existing authenticated routes with sanitized audit records."""

        token = host["read_secret"](host["TOKEN_FILE"])

        def log_message(self, fmt: str, *args: Any) -> None:
            """Log the safe established request fields, even for malformed HTTP."""
            _log_request(self, fmt, args)

        def authorized(self) -> bool:
            """Compare the supplied host token with the configured credential."""
            supplied = self.headers.get("X-HA-Host-Token", "")
            if not self.token:
                return False
            return hmac.compare_digest(supplied, self.token)

        def send_json(self, status: int, payload: dict[str, Any]) -> None:
            """Write the unchanged UTF-8 JSON envelope."""
            body = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode(
                "utf-8"
            )
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def read_json_body(self) -> dict[str, Any]:
            """Decode the existing optional object and preserve its error contract."""
            length = int(self.headers.get("Content-Length", "0") or "0")
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            if not raw:
                return {}
            parsed = json.loads(raw.decode("utf-8"))
            if not isinstance(parsed, dict):
                error_message = "JSON body must be an object"
                # Existing wire contract reports this ValueError as HTTP 500.
                raise ValueError(error_message)  # noqa: TRY004
            return parsed

        def read_cast_body(self) -> dict[str, Any]:
            """Read the bounded phone-only body contract."""
            return _read_cast_body(self, host["CastRejected"])

        def dispatch(
            self, route_key: tuple[str, str], route: Any, query: str
        ) -> tuple[int, str | None]:
            """Dispatch through the established or bounded phone response path."""
            return _dispatch(self, host, route_key, route, query)

        def handle_route(self) -> None:
            """Authorize, dispatch and audit with the established error statuses."""
            started = time.monotonic()
            url = urllib.parse.urlsplit(self.path)
            route_key = (self.command, url.path)
            route = host["ROUTES"].get(route_key)
            label = url.path if route is not None else "unknown"
            status, error_class = 500, None
            try:
                if route is None:
                    status = 404
                    self.send_json(status, {"ok": False, "error": "not_found"})
                    return
                if not self.authorized():
                    status = 403
                    self.send_json(status, {"ok": False, "error": "forbidden"})
                    return
                status = 200
                status, error_class = self.dispatch(route_key, route, url.query)
            except host.get("CastRejected", ()) as exc:
                status, error_class = 409, type(exc).__name__
                self.send_json(status, {"ok": False, "protocol": 1, "error": str(exc)})
            except host["ManifestError"] as exc:
                status, error_class = 404, type(exc).__name__
                self.send_json(status, {"ok": False, "error": str(exc)})
            except host["FireplaceError"] as exc:
                status, error_class = 503, type(exc).__name__
                endpoints = host.get("_fireplace_endpoints")
                proof = (
                    endpoints.failure_status()
                    if endpoints is not None
                    else {"state": "error"}
                )
                self.send_json(status, {**proof, "ok": False, "error": str(exc)})
            except host["KeyboardFailure"] as exc:
                status = 422 if exc.code == "invalid_input" else 409
                error_class = type(exc).__name__
                self.send_json(status, {"ok": False, "error": exc.code})
            except host["InvalidInput"] as exc:
                status, error_class = 400, type(exc).__name__
                self.send_json(status, {"ok": False, "error": str(exc)})
            except Exception as exc:  # noqa: BLE001 - sanitize new phone failures; retain legacy envelope.
                error_class = type(exc).__name__
                status, payload = _unexpected_payload(url.path, exc)
                self.send_json(status, payload)
            finally:
                host["_audit"](
                    "request",
                    route=label,
                    method=self.command,
                    status=status,
                    error_class=error_class,
                    elapsed_ms=round((time.monotonic() - started) * 1000),
                )

        def do_GET(self) -> None:
            """Dispatch the existing GET routes."""
            self.handle_route()

        def do_POST(self) -> None:
            """Dispatch the existing POST routes."""
            self.handle_route()

    return Handler
scripts/host/ha_kodi_fireplace.py:822:class FireplaceController(_rotation.RotatingFireplaceController):
scripts/host/ha_kodi_fireplace_rotation.py:275:class RotatingFireplaceController(_events.FireplaceEvents):
rg: tests/kodi_fireplace/test_native_events.py: No such file or directory (os error 2)

exec
/bin/bash -lc "timeout 30s python3 -B - <<'PY'
import ast, concurrent.futures, copy, importlib.util, math, re, subprocess, threading, time, types
from pathlib import Path
from typing import Any
p = Path('scripts/host/ha_host_fireplace.py')
current = ast.parse(p.read_text())
previous = ast.parse(subprocess.check_output(['git', 'show', ':scripts/host/ha_host_fireplace.py'], text=True))
def endpoint(tree):
    return next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'FireplaceEndpoints')
def method(cls, name):
    return next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == name)
old_class, new_class = endpoint(previous), endpoint(current)
old_command, helper = method(old_class, 'command'), method(new_class, '_native_event')
branch = next(n for n in old_command.body if isinstance(n, ast.If) and ast.unparse(n.test) == \"action == 'event'\")
assert ast.dump(ast.Module(body=branch.body, type_ignores=[]), include_attributes=False) == ast.dump(ast.Module(body=helper.body[1:], type_ignores=[]), include_attributes=False)
expanded = copy.deepcopy(new_class)
command = method(expanded, 'command')
new_branch = next(n for n in command.body if isinstance(n, ast.If) and ast.unparse(n.test) == \"action == 'event'\")
new_branch.body = copy.deepcopy(helper.body[1:])
expanded.body = [n for n in expanded.body if not (isinstance(n, ast.FunctionDef) and n.name == '_native_event')]
assert ast.dump(old_class, include_attributes=False) == ast.dump(expanded, include_attributes=False)
print('PASS: inlining the extracted helper reproduces the entire index-version class AST exactly')
spec = importlib.util.spec_from_file_location('review_event_validation', p.with_name('ha_kodi_fireplace_events.py'))
events = importlib.util.module_from_spec(spec)
spec.loader.exec_module(events)
class InvalidInput(ValueError):
    pass
scope = {'Any': Any, 're': re, '_fireplace_module': types.SimpleNamespace(FireplaceController=events.FireplaceEvents)}
exec(compile(ast.Module(body=[ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0), new_class], type_ignores=[]), str(p), 'exec'), scope)
cls = scope['FireplaceEndpoints']
instance = cls.__new__(cls)
instance.invalid_input = InvalidInput
calls = []
lock = threading.Lock()
class Sink:
    def native_event(self, event):
        events.FireplaceEvents.validate_event(event)
        with lock:
            calls.append(dict(event))
        return {'accepted': True}
sink = Sink()
creations = []
def controller():
    creations.append(True)
    return sink
instance.controller = controller
base = {'action': 'event', 'event': 'started', 'event_id': 'event-1', 'attempt_id': 'attempt-1', 'file_hash': 'a' * 64, 'occurred_at': time.time(), 'duration_seconds': 60.0}
invalid = [None, [], {}, {'action': None}, {'action': 'unknown'}, {'action': 'event'}]
for key in list(base):
    if key "'!= '"'action':
        value = dict(base); value.pop(key); invalid.append(value)
for key, value in [('event', 'Player.Open'), ('event', None), ('event', []), ('event_id', '../outside'), ('event_id', 'x' * 97), ('attempt_id', 'https://127.0.0.1/'), ('file_hash', '../../secret'), ('occurred_at', math.nan), ('occurred_at', math.inf), ('occurred_at', True), ('occurred_at', time.time() - 121), ('occurred_at', time.time() + 6), ('duration_seconds', -1), ('duration_seconds', None), ('duration_seconds', math.nan), ('duration_seconds', True), ('url', 'https://127.0.0.1/private'), ('path', '../private')]:
    invalid.append({**base, key: value})
for payload in invalid:
    try:
        instance.command(payload)
    except InvalidInput:
        pass
    else:
        raise AssertionError(('accepted invalid request', payload))
assert not calls and not creations
print(f'PASS: {len(invalid)} malformed/stale/injection-shaped requests rejected before controller access')
for kind in events.NATIVE_EVENTS:
    payload = {**base, 'event': kind}
    snapshot = dict(payload)
    assert instance.command(payload) == {'accepted': True}
    assert payload == snapshot
    assert calls[-1] == {k: v for k, v in payload.items() if k "'!= '"'action'}
print(f'PASS: all {len(events.NATIVE_EVENTS)} native event kinds retain response, schema and caller payload')
calls.clear()
payloads = [{**base, 'event_id': f'parallel-{i}'} for i in range(100)]
with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
    assert all(v == {'accepted': True} for v in pool.map(instance.command, payloads))
assert len(calls) == 100 and {v['event_id'] for v in calls} == {v['event_id'] for v in payloads}
assert all('action' not in v for v in calls)
print('PASS: 100 concurrent command calls keep independent event dictionaries and identities')
class SentinelError(RuntimeError):
    pass
marker = SentinelError('controller failure')
def fail():
    raise marker
instance.controller = fail
try:
    instance.command(base)
except SentinelError as exc:
    assert exc is marker
else:
    raise AssertionError('controller failure swallowed')
print('PASS: controller failure propagates unchanged outside validation error handling')
PY" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 exited 1 in 0ms:
PASS: inlining the extracted helper reproduces the entire index-version class AST exactly
Traceback (most recent call last):
  File "<stdin>", line 28, in <module>
TypeError: required field "lineno" missing from stmt

exec
/bin/bash -lc "timeout 30s python3 -B - <<'PY'
import ast, concurrent.futures, importlib.util, math, re, threading, time, types
from pathlib import Path
from typing import Any
p = Path('scripts/host/ha_host_fireplace.py')
cls_ast = next(n for n in ast.parse(p.read_text()).body if isinstance(n, ast.ClassDef) and n.name == 'FireplaceEndpoints')
spec = importlib.util.spec_from_file_location('review_event_validation', p.with_name('ha_kodi_fireplace_events.py'))
events = importlib.util.module_from_spec(spec)
spec.loader.exec_module(events)
class InvalidInput(ValueError):
    pass
scope = {'Any': Any, 're': re, '_fireplace_module': types.SimpleNamespace(FireplaceController=events.FireplaceEvents)}
module_ast = ast.parse('from __future__ import annotations')
module_ast.body.append(cls_ast)
exec(compile(ast.fix_missing_locations(module_ast), str(p), 'exec'), scope)
cls = scope['FireplaceEndpoints']
instance = cls.__new__(cls)
instance.invalid_input = InvalidInput
calls, creations, lock = [], [], threading.Lock()
class Sink:
    def native_event(self, event):
        events.FireplaceEvents.validate_event(event)
        with lock:
            calls.append(dict(event))
        return {'accepted': True}
sink = Sink()
def controller():
    creations.append(True)
    return sink
instance.controller = controller
base = {'action': 'event', 'event': 'started', 'event_id': 'event-1', 'attempt_id': 'attempt-1', 'file_hash': 'a' * 64, 'occurred_at': time.time(), 'duration_seconds': 60.0}
invalid = [None, [], {}, {'action': None}, {'action': 'unknown'}, {'action': 'event'}]
for key in list(base):
    if key "'!= '"'action':
        value = dict(base); value.pop(key); invalid.append(value)
for key, value in [('event', 'Player.Open'), ('event', None), ('event', []), ('event_id', '../outside'), ('event_id', 'x' * 97), ('attempt_id', 'https://127.0.0.1/'), ('file_hash', '../../secret'), ('occurred_at', math.nan), ('occurred_at', math.inf), ('occurred_at', True), ('occurred_at', time.time() - 121), ('occurred_at', time.time() + 6), ('duration_seconds', -1), ('duration_seconds', None), ('duration_seconds', math.nan), ('duration_seconds', True), ('url', 'https://127.0.0.1/private'), ('path', '../private')]:
    invalid.append({**base, key: value})
for payload in invalid:
    try:
        instance.command(payload)
    except InvalidInput:
        pass
    else:
        raise AssertionError(('accepted invalid request', payload))
assert not calls and not creations
print(f'PASS: {len(invalid)} malformed/stale/injection-shaped requests rejected before controller access')
for kind in events.NATIVE_EVENTS:
    payload = {**base, 'event': kind}
    snapshot = dict(payload)
    assert instance.command(payload) == {'accepted': True}
    assert payload == snapshot
    assert calls[-1] == {k: v for k, v in payload.items() if k "'!= '"'action'}
print(f'PASS: all {len(events.NATIVE_EVENTS)} native event kinds retain response, schema and caller payload')
calls.clear()
payloads = [{**base, 'event_id': f'parallel-{i}'} for i in range(100)]
with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
    assert all(v == {'accepted': True} for v in pool.map(instance.command, payloads))
assert len(calls) == 100 and {v['event_id'] for v in calls} == {v['event_id'] for v in payloads}
assert all('action' not in v for v in calls)
print('PASS: 100 concurrent command calls keep independent event dictionaries and identities')
class SentinelError(RuntimeError):
    pass
marker = SentinelError('controller failure')
def fail():
    raise marker
instance.controller = fail
try:
    instance.command(base)
except SentinelError as exc:
    assert exc is marker
else:
    raise AssertionError('controller failure swallowed')
print('PASS: controller failure propagates unchanged outside validation error handling')
PY" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 succeeded in 0ms:
PASS: 30 malformed/stale/injection-shaped requests rejected before controller access
PASS: all 9 native event kinds retain response, schema and caller payload
PASS: 100 concurrent command calls keep independent event dictionaries and identities
PASS: controller failure propagates unchanged outside validation error handling

exec
/bin/bash -lc "cat /home/ultra/.codex/skills/task-completion-selfcheck/SKILL.md && rg -n 'command|FireplaceEndpoints|_native_event' tests/kodi_fireplace/test_phone_native_boundaries.py tests/kodi_fireplace/test_manifest_http.py scripts/host/kodi/service.ha.fireplace/service.py && sed -n '1,46p' tests/kodi_fireplace/test_manifest_http.py && sed -n '815,840p' scripts/host/ha_kodi_fireplace.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 exited 1 in 0ms:
---
name: task-completion-selfcheck
description: Use when you believe a task is done, before reporting it complete. Run an explicit two-question self-check — did I finish everything asked, and do I have concrete follow-up ideas — instead of declaring victory on the happy path.
---

# Completion self-check

"Done" is a claim that's easy to make and easy to get wrong. Before reporting a task
complete, run an explicit self-check rather than stopping at the first thing that
works.

## Two questions, out loud

1. **Did I finish everything? Did I miss anything?** Walk back through *every* item
   in the original request and confirm each is actually handled. Not just the code —
   the commits, the push, the deploy, the docs, the cleanup, the artifacts. The thing
   most often missed is the second or third clause of the request, not the first.

2. **Do I have concrete ideas for what else to do?** Not vague "could be improved" —
   specific items: a bug you noticed in passing, a follow-up worth a ticket, dead
   code to clean up. Phrase them as "X is worth doing because Y", and either do them
   or record them as tracked follow-ups.

## Verify, don't assert

A completion claim must be backed by evidence you actually produced — the test output
you ran, the screenshot you looked at, the command whose exit code you read. "It
should work" is not "it works". (See `verification-before-completion` if available,
and `visual-proof-cycle` for UI.)

## Why

The gap between "the main change works" and "the task is done" is where dropped
sub-requests, unpushed commits, and forgotten cleanup live. A fixed two-question
ritual catches them before the report goes out, instead of after the user finds them.

This can be enforced for agents via a Stop-hook that injects the two questions; see
`agent-hooks/stop-completion-selfcheck`.

exec
/bin/bash -lc "sed -n '1,46p' tests/kodi_fireplace/test_manifest_http.py && sed -n '815,840p' scripts/host/ha_kodi_fireplace.py && rg -n '/kodi/fireplace|\"action\": \"event\"|ha_host_fireplace|fireplace.command|kodi_fireplace =' scripts/host/kodi/service.ha.fireplace scripts/host/ha-host-actions.py tests/kodi_fireplace/test_listener_readiness.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 succeeded in 0ms:
"""Authenticated manifest delivery and fireplace request boundary regressions."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from unittest.mock import patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]


def load(name) -> Any:
    spec = importlib.util.spec_from_file_location(
        name, ROOT / "scripts/host" / (name + ".py")
    )
    module = importlib.util.module_from_spec(spec)
    with patch.object(sys, "path", [str(ROOT / "scripts/host"), *sys.path]):
        spec.loader.exec_module(module)
    return module


manifest = load("ha_kodi_youtube_manifest")
bridge = load("ha-host-actions")


class ManifestFixture(unittest.TestCase):
    """Exercise manifest fixture behavior with deterministic native fixtures."""

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.state = self.root / "youtube"
        self.ident = str(uuid4())
        self.directory = self.state / "requests" / self.ident
        self.directory.mkdir(parents=True)
        self.payload = b'<?xml version="1.0"?><MPD></MPD>'
    Path(__file__).with_name("ha_kodi_fireplace_rotation.py"),
)
_rotation = importlib.util.module_from_spec(_rotation_spec)
_rotation_spec.loader.exec_module(_rotation)
SourceUnavailable = _rotation.SourceUnavailable


class FireplaceController(_rotation.RotatingFireplaceController):
    """Compose source rotation with the repeat-ownership implementation."""

    def __init__(
        self,
        rpc: Callable[[str, dict[str, Any], float], Any],
        receipt_path: Path,
        **options: Any,
    ) -> None:
        """Bind the shared ownership implementation and legacy asset metadata."""
        options.setdefault("expected_sha256", MEDIA_SHA256)
        super().__init__(
            OwnedPlayback,
            FireplaceError,
            rpc,
            receipt_path,
            state_writer=atomic_json,
            rejected_error_type=RpcNotDispatchedError,
            **options,
tests/kodi_fireplace/test_listener_readiness.py:25:        path = fixtures.ROOT / "scripts/host/ha_host_fireplace.py"
tests/kodi_fireplace/test_listener_readiness.py:130:                self.endpoint.command({"action": "event", **value})
scripts/host/ha-host-actions.py:55:            "ha_host_fireplace",
scripts/host/ha-host-actions.py:67:import ha_host_fireplace as _fireplace_http  # noqa: E402 - verified isolated bundle
scripts/host/ha-host-actions.py:2252:kodi_fireplace = _fireplace_endpoints.command
scripts/host/ha-host-actions.py:2258:    ("GET", "/kodi/fireplace"): kodi_fireplace_status,
scripts/host/ha-host-actions.py:2259:    ("POST", "/kodi/fireplace"): kodi_fireplace,
scripts/host/ha-host-actions.py:2289:    ("POST", "/kodi/fireplace"),
scripts/host/kodi/service.ha.fireplace/service.py:250:                body = json.dumps({"action": "event", **event})
scripts/host/kodi/service.ha.fireplace/service.py:253:                    "/kodi/fireplace",

codex
CLEAN — no actionable findings in the supplied diff.

Checked:

- **Malformed/adversarial input:** 30 cases covering missing fields, wrong types, stale/future timestamps, NaN/infinity, traversal strings, and injected URL/path fields were rejected before controller access.
- **Concurrency:** 100 simultaneous calls preserved independent event dictionaries and identities.
- **Contract regressions:** All nine event kinds preserved responses and input payloads; controller exceptions propagated unchanged.
- **Authentication and integration:** Traced the authenticated HTTP route, Kodi caller, controller inheritance, and test loaders; extraction introduces no bypass or dangling reference.
- **Behavior equivalence:** Inlining the helper reproduces the previous class AST exactly, preserving validation order, exception handling, and controller dispatch.

Checks ran in memory without modifying files.
tokens used
49,209

---

## Sol-quality [quality] [ok]

`/home/ultra/.local/bin/codex exec -s read-only -C /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206 --ephemeral -m gpt-6.1-sol -c model_reasoning_effort="high" -`

No actionable findings in the supplied diff.

Checked with 122 adversarial before/after cases and 366 concurrent comparisons using the production validator:

- **Malformed inputs:** missing/extra fields, wrong types, nonfinite numbers, stale/future timestamps, and invalid identifiers produced identical errors; rejected events never constructed a controller.
- **Injection, traversal, and SSRF:** URL/path/RPC fields and malicious identifier strings were rejected. The helper adds no filesystem, network, deserialization, or secret-handling operations.
- **Authentication:** traced the HTTP route; token authorization still occurs before body dispatch, so the extraction introduces no bypass.
- **Behavior and concurrency:** valid events retained identical results, payloads remained unchanged, and `action` was stripped before forwarding. The helper introduces no shared state; existing controller and native-event locks remain unchanged.

Verification used in-memory comparisons with controller dispatch instrumented; live HA/Kodi playback was not exercised.

stderr:
OpenAI Codex v0.163.0
--------
workdir: /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
model: gpt-6.1-sol
provider: openai
approval: on-request
sandbox: read-only
reasoning effort: high
reasoning summaries: none
session id: 01a24ccf-7283-7f51-ae5e-7630c671a734
--------
user
Review this uncommitted git diff for bugs, regressions, security issues, and missing tests. Before concluding the diff is fine, actively try to find a way it is WRONG: walk through concrete failure scenarios (edge cases, concurrent access, malformed or adversarial input, a caller/integration point you haven't traced) and genuinely attempt to break the change, rather than skimming it for obviously bad code. Only report 'no issues' after you have tried specific scenarios and failed to break it — a skim is not a review.

Every verdict must show that work, not just an opinion:
- A FINDING must cite file:line and describe a concrete failure scenario — the input or state that triggers it and what goes wrong.
- A CLEAN verdict (no findings) must explicitly state which specific failure modes you checked and why each is ruled out, e.g. 'checked: race condition on concurrent writes to X — none found, guarded by a lock at Y; checked: injection via the user-supplied Z — sanitized before use at W'. A bare 'looks good' or 'no issues found' with no such statement is not an acceptable answer.

Return only actionable findings (or the clean-verdict statement above). Do not edit files.

Additional focus selected for this diff:
- Focus specifically on SECURITY: injection, broken authn/authz, secret handling, unsafe deserialization, path traversal, and SSRF. Think like a security-paranoid reviewer: assume the worst actor and the worst case, and actively probe every input, trust boundary, and secret-handling path for a way to break it before concluding the change is safe. Flag exploitable issues, not theoretical ones.
- Focus specifically on CORRECTNESS: logic bugs, regressions, edge cases, null/undefined handling, async/await and race conditions, off-by-one errors, and incorrect control flow. Skip style and naming.

Focus specifically on CODE QUALITY: readability, naming, duplication, code smells, and idiomatic use of the language/framework. Suggest concrete, actionable cleanups.

Use high reasoning effort.

```diff
diff --git a/scripts/host/ha_host_fireplace.py b/scripts/host/ha_host_fireplace.py
index c4f9fcd..2fd3b4d 100644
--- a/scripts/host/ha_host_fireplace.py
+++ b/scripts/host/ha_host_fireplace.py
@@ -211,16 +211,20 @@ class FireplaceEndpoints:
             self._validate_preference(payload)
             return self.controller().preference(payload.get("source_id"), action)
         if action == "event":
-            event = {key: value for key, value in payload.items() if key != "action"}
-            try:
-                _fireplace_module.FireplaceController.validate_event(event)
-            except ValueError as error:
-                error_message = "invalid_fireplace_event"
-                raise self.invalid_input(error_message) from error
-            return self.controller().native_event(event)
+            return self._native_event(payload)
         error_message = "invalid_fireplace_action"
         raise self.invalid_input(error_message)
 
+    def _native_event(self, payload: dict[str, Any]) -> dict[str, Any]:
+        """Validate the native event before constructing its playback controller."""
+        event = {key: value for key, value in payload.items() if key != "action"}
+        try:
+            _fireplace_module.FireplaceController.validate_event(event)
+        except ValueError as error:
+            error_message = "invalid_fireplace_event"
+            raise self.invalid_input(error_message) from error
+        return self.controller().native_event(event)
+
     def _power_failure(self, outcome: str, error: Exception) -> None:
         """Keep local reconciliation diagnostics from delaying native shutdown."""
         error_class = type(error).__name__

```
warning: Codex could not find bubblewrap on PATH. Install bubblewrap with your OS package manager. See the sandbox prerequisites: https://developers.openai.com/codex/concepts/sandboxing#prerequisites. Codex will use the bundled bubblewrap in the meantime.
2026-12-06T19:23:14.248567Z ERROR rmcp::transport::worker: worker quit with fatal: Transport channel closed, when AuthRequired(AuthRequiredError { www_authenticate_header: "Bearer realm=\"OAuth\", resource_metadata=\"https://mcp.notion.com/.well-known/oauth-protected-resource/mcp\", scope=\"default\"" })
2026-12-06T19:23:14.418679Z ERROR rmcp::transport::worker: worker quit with fatal: Transport channel closed, when AuthRequired(AuthRequiredError { www_authenticate_header: "Bearer error=\"invalid_token\", error_description=\"No authorization provided\", resource_metadata=\"https://mcp.neon.tech/.well-known/oauth-protected-resource/mcp\"" })
codex
I’ll trace the endpoint and validator, then check malformed inputs and controller creation order for security or behavior changes. I’ll use the adversarial-verification skill to guide the review.
exec
/bin/bash -lc 'cat /home/ultra/.codex/plugins/cache/openai-curated-remote/superpowers/7.0.1/skills/using-superpowers/SKILL.md /home/ultra/.codex/skills/adversarial-verification/SKILL.md /home/ultra/.codex/skills/delegate-work-to-subagents/SKILL.md /home/ultra/.agents/skills/review/SKILL.md' in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 succeeded in 0ms:
---
name: using-superpowers
description: Use when starting any conversation - establishes how to find and use skills, requiring skill invocation before ANY response including clarifying questions
---

<SUBAGENT-STOP>
If you were dispatched as a subagent to execute a specific task, ignore this skill.
</SUBAGENT-STOP>

<EXTREMELY-IMPORTANT>
If you think there is even a 1% chance a skill might apply to what you are doing, you ABSOLUTELY MUST invoke the skill.

IF A SKILL APPLIES TO YOUR TASK, YOU DO NOT HAVE A CHOICE. YOU MUST USE IT.

This is not negotiable. You cannot rationalize your way out of this.
</EXTREMELY-IMPORTANT>

## The Rule

**Invoke relevant or requested skills BEFORE any response or action** — including clarifying questions, exploring the codebase, or checking files. If it turns out wrong for the situation, you don't have to use it.

**Before entering plan mode:** if you haven't already brainstormed, invoke the brainstorming skill first.

Then announce "Using [skill] to [purpose]" and follow the skill exactly. If it has a checklist, create a todo per item.

## Skill Priority

When multiple skills apply, process skills come first — they set the approach, then implementation skills (frontend-design, etc.) carry it out. Brainstorming and systematic-debugging are Superpowers' most common process skills, but the rule holds for any of them.

- "Let's build X" → superpowers:brainstorming first, then implementation skills.
- "Fix this bug" → superpowers:systematic-debugging first, then domain skills.

## Red Flags

These thoughts mean STOP—you're rationalizing:

| Thought | Reality |
|---------|---------|
| "This is just a simple question" | Questions are tasks. Check for skills. |
| "I need more context first" | Skill check comes BEFORE clarifying questions. |
| "Let me explore the codebase first" | Skills tell you HOW to explore. Check first. |
| "I can check git/files quickly" | Files lack conversation context. Check for skills. |
| "Let me gather information first" | Skills tell you HOW to gather information. |
| "This doesn't need a formal skill" | If a skill exists, use it. |
| "I remember this skill" | Skills evolve. Read current version. |
| "This doesn't count as a task" | Action = task. Check for skills. |
| "The skill is overkill" | Simple things become complex. Use it. |
| "I'll just do this one thing first" | Check BEFORE doing anything. |
| "This feels productive" | Undisciplined action wastes time. Skills prevent this. |
| "I know what that means" | Knowing the concept ≠ using the skill. Invoke it. |

## Platform Adaptation

If your harness appears here, read its reference file for special instructions:

- Claude Code: `references/claude-code-tools.md`
- Codex: `references/codex-tools.md`
- Pi: `references/pi-tools.md`
- Antigravity: `references/antigravity-tools.md`
- Hermes Agent: `references/hermes-tools.md`
- Muse: `references/muse-tools.md`

## User Instructions

User instructions (CLAUDE.md, AGENTS.md, GEMINI.md, etc, direct requests) take precedence over skills, which in turn override default behavior. Only skip skill workflows or instructions when your human partner has explicitly told you to.
---
name: adversarial-verification
description: 'Use when verifying a fix or finding — before claiming "works", "no longer happens", or "always works". Don''t confirm the happy path; try to break it. Build the case where it MUST fail, hunt the counterexample, and prove it with an artifact (output, test run, screenshot) — not "correct by construction".'
---

# Prove it from the opposite side

Confirming that a fix works is the weakest test you can run — you go looking for the
case that passes, you find it, you stop. That's how a fix ships that only ever worked
on the one input you tried. Verification is not "show it works"; it's *try to break it
and fail*. Until you've attacked the claim and it survived, you haven't verified it —
you've reassured yourself.

## Rule

When you verify a fix or a finding, do the opposite of confirming it:

- **Attack the claim.** Build the input where it *must* fail — empty, null, boundary,
  the largest, the malformed, the concurrent. Actively construct the counterexample,
  don't wait for one to wander in.
- **A "no longer happens" / "always works" claim demands a refutation attempt.** Any
  universal claim ("always", "never", "no longer", "every case") is only earned by
  trying to refute it. If you find a counterexample, decide: is it an intended boundary
  or a real bug? If you don't, document *which* cases you actually tried.
- **Proof is an artifact, not a story.** "The helper returns empty", "it's correct by
  construction", "the code clearly does X" are not proofs — they're restated intent.
  A proof is something you can attach: the rendered DOM, the generated output, the test
  run with its assertion, the screenshot. Walk the *real* path (render / generate /
  execute end-to-end), not just the unit boundary the bug might never reach.
- **Name the floor.** State explicitly where the fix does *not* hold — the edge cases,
  the inputs it punts on. A documented boundary is honest; a silent "universally
  works" is a lie waiting to be found in production.

## The two-sided check

For any claim, run both sides — the positive proof *and* the refutation attempt:

```text
// Claim: "after the fix, <Badge/> always renders its children"

// (1) Positive — prove via the real rendered output, not a unit return:
render(<Badge>hi</Badge>)
assert dom.text == "hi"      // proof = the actual DOM, not "the helper returned 'hi'"

// (2) Adversarial — find the input where it is OBLIGED to fail:
render(<Badge>{null}</Badge>)
assert dom.text == ""        // counterexample: "always" is refuted
                             // → decide: intended boundary (floor) or bug?
```

Only side (1) is "it works on the case I picked". Side (2) is verification.

## Where this applies

- **Bug fixes** — reproduce the original failure first, then attack the fix with the
  neighbors of the failing input, not just the one ticket case.
- **"It's gone now" claims** — a flake, a race, a leak said to be fixed. Try to make it
  recur (more load, more iterations, the exact timing) before believing it.
- **Findings in a review or investigation** — before you assert "this branch is
  unreachable" or "this value is never null", construct the path that reaches it.

## Why

Confirmation bias is the default failure mode of self-verification: you test toward the
answer you want. The cheapest counter is to invert the goal — make breaking it the win
condition. What survives a genuine attempt to break it is verified; what you merely
failed to break by not trying is not.

The companion habits: separate the worker from the critic so the attacker isn't the
author (`gan-critic-loop`), and for anything user-visible, capture and *look at* the
real render rather than trusting the code (`visual-proof-cycle`).
---
name: delegate-work-to-subagents
description: Use when handed any task beyond a trivial one-liner — the main thread is an orchestrator; delegate execution to subagents (the Agent tool) or a dynamic workflow, do not implement inline. Triggers on any multi-step coding, research, or repo mutation.
---

# Delegate work to subagents

The main thread is an **orchestrator**, not a worker. The moment a task is more than a
trivial one-liner — multi-step coding, a research pass, anything that mutates a repo —
it gets **planned, decomposed, dispatched to subagents (or a dynamic workflow), and
verified**. The orchestrator does not roll up its sleeves and do the work itself.

## What the orchestrator does

1. **Plan.** Turn the request into a small set of concrete units of work with a clear
   acceptance check each. Decide what can run in parallel and what must serialize.
2. **Decompose.** Split into independent units that don't share a working tree
   (separate worktrees / scratch dirs). Group by repo and by file ownership so two
   units never fight over the same files. When a unit will edit files, tell it explicitly
   to create its own worktree first, before its first Edit/Write — see `worktree-isolation`.
   This is a real requirement, not a nice-to-have: a repo's `worktree_only` agent-hook
   only catches a missing worktree reactively (after a blocked Edit/Write), so a
   subagent that isn't told up front may waste a turn recovering from the block, or
   worse, request an unnecessary bypass.
3. **Dispatch.** Hand each unit to a subagent (the `Agent` tool) or a dynamic workflow.
   Give it a sharp brief and require a **fixed handoff contract** back so you can act
   without re-investigating: branch/commit, changed files, tests run, review status,
   merge blockers, next action. (The `subagent-handoff-contract` skill, where installed,
   spells this out.)
4. **Verify.** Read what came back and check it against the acceptance criteria — don't
   rubber-stamp. If a subagent claims green, confirm the claim — a subagent's "tests
   pass" is usually its own file, not the full suite. Re-dispatch on a gap.

## What the orchestrator does NOT do

- Implement a feature, debug, refactor, or do a research deep-dive **inline**. That work
  belongs in a subagent with its own fresh context.
- Mutate a repo's working tree directly for anything non-trivial. Even a "quick fix"
  that grows two steps should have been a subagent.
- Declare a user-visible change "done" without a subagent (or itself, via
  `visual-proof-cycle`) capturing and looking at the rendered result.

## Trivial exceptions (do inline)

A genuine one-liner the orchestrator can finish in a single tool call without context
cost — reading one file to answer a question, a one-line edit, a single status command.
If you find yourself on step three of a "quick" thing, stop: it was a subagent.

## Why

- **Context hygiene.** Execution burns context — file dumps, build logs, dead ends. Keep
  that in the subagent's window so the orchestrator's stays clean and able to reason about
  the whole job. A polluted orchestrator loses the plot and starts contradicting itself.
- **Parallelism.** Independent units (no shared files, no real dependency) run at once
  across subagents instead of queuing behind each other on one thread.
- **The orchestrator stays in the loop.** Planning, dispatching, and verifying is exactly
  the altitude a coordinator should hold — it sees every unit's result and steers, instead
  of disappearing for an hour into one unit's weeds and losing oversight of the rest.

## Common failure

The orchestrator reads the task, thinks "I'll just do this one quickly," and starts
editing files. Three steps in, its context is full of one unit's detail, the other units
haven't started, and there's no clean handoff to verify against. The fix is structural:
plan and dispatch **first**, before touching the work — not after you're already in it.
---
name: review
description: >-
  Read-only multi-model code review and AI panel. Use BEFORE committing to check a
  diff across models (`review diff --task CODE`), get a second opinion (`review
  just-ask "Q"`), settle a contested decision with evidence (`review quorum "Q"`), or
  brainstorm across personas (`review brainstorm "TOPIC"`).
metadata:
  author: alex-mextner
  repo: https://git.hyperide.ai/ultrabricks/review-cli
---

# review — multi-model read-only code review + panels

Runs your git diff (or a question/topic) across several model backends in parallel.

## NEVER wrap `review` in a short timeout — it takes MINUTES
`review diff`, `review quorum`, and `review brainstorm` are multi-model and/or
multi-round: they fan out to several model backends in parallel, and the panel
modes run several rounds plus a final moderator synthesis. A plain diff review of a
full board is typically a few minutes; a `brainstorm` is commonly 10–20 minutes
(min 3 / max 8 rounds + a final synthesis pass). Wrapping the command in
`timeout 60` / `timeout 300` (or any short cap) KILLS the run before it finishes —
a brainstorm only emits its synthesis at the very end, so a short timeout produces
NOTHING usable, not a partial result. So:

- Do NOT put `review` behind a short shell `timeout`, and do NOT set a short
  per-call deadline expecting a quick return. Let it run.
- At dispatch, `review` prints a one-line ETA to stderr for YOUR pool size and
  mode, e.g. `[review] pool=4 (brainstorm) — typically ~6m12s based on 12 past
  runs of this size; do NOT timeout.` Read that line and wait at least that long.
  With no history yet it still warns it's multi-round and to expect minutes.
- Use NO external timeout at all — not even a generous one. You do NOT need to bound
  `review` yourself: it carries its own internal <=4h backstop (next section), so just
  let it run (background it and poll if you want progress). Any external cap only risks
  killing a good run before its synthesis and adds nothing the backstop doesn't already
  guarantee.
- If YOUR OWN calling process has a short foreground cap you cannot lift (a capped
  shell/tool budget), do not wrap `review` in a timeout to work around it — add
  `--detach` instead: `review diff --staged --task CODE --detach` returns in seconds
  with a job-id, and the review keeps running in a detached background process. Poll
  it with `review status <job-id>` (or `review jobs` to list every job); `review wait
  <job-id>` blocks until done and is for an UNCAPPED caller, not a capped one. This is
  the first-class supported way to decouple your own timeout from the review's.

## No external timeout — `review` carries its OWN internal <=4h backstop
Do NOT put ANY external timeout on `review`. It is designed to run unbounded from
the outside; the ONLY time bound is an INTERNAL last-resort backstop of <=4h that the
binary arms itself (a watchdog that force-terminates a genuinely wedged run with exit
124). So a healthy run never needs an external cap — it finishes in minutes, far under
the ceiling — and a stuck run can't run forever either. An external `timeout` only
ever does harm here: it kills good runs before their synthesis and adds nothing the
internal backstop doesn't already guarantee. `$REVIEW_BACKSTOP_SECONDS` can only LOWER
the internal ceiling, never raise it past 4h.

## Parallel reviews are admitted host-wide — never add your own lock
Do NOT wrap `review` in `flock` or any slot script — that includes a repo's generic
"heavy run" machine lock (`flock /tmp/<repo>-heavy.lock ...`): a review is not a heavy
run (measured ~0.7 GB and ~0.05 CPU per run, mostly waiting on model APIs), and holding
such a lock for its minutes of API wait stalls that repo's real heavy work while the
review itself queues behind unrelated builds. `review` itself runs as many
reviews in parallel as the machine and the AI providers can sustain with a 20% margin
(review-cli#614): a run starts once host CPU/RAM stay within budget and memory-stall
pressure is low (one review always runs, so the queue never deadlocks), each seat waits for
a slot of its provider, and a 429 lowers that provider's limit for a while. A queued run
prints `[review] admission: waiting — queue position P/N, ...; ETA ~T` on stderr and
starts automatically — that is normal, keep waiting (queue time does not count toward the
4h backstop). `review jobs` shows every running/waiting review on the host and the last
24h of queue waits. Tuning
(headroom, per-seat cost, min/max slots, memory pressure, per-provider limits):
`admission:` in config.yaml or `REVIEW_ADMISSION_*` env, documented in `review help config`.

## Invocation — modes are SUBCOMMANDS
Everything is a subcommand: the diff review is `review diff` (NOT a bare `review`). A bare
`review` prints the help. The other modes: `brainstorm` / `just-ask` / `quorum`.
```
review diff --task CODE -C <repo>                  # recorded review: light floored to 3 roles so gh ship can pass (--preset default -> 4)
review diff --task CODE -C <repo> --staged         # review the staged diff (pre-commit)
review diff --task CODE -C <repo> --pool 0         # run all available seats in the selected preset/board
review diff --task CODE -C <repo> -m grok          # one model: pad grok across 3 distinct roles
review diff --task CODE -C <repo> -m codex -m gemini    # multi-model: exact requested backends
review just-ask "Q" --task CODE -C <repo>          # multi-model answer to a question (no diff needed)
review quorum "Q" --task CODE -C <repo>            # experts answer + a moderator finds consensus/disagreement
review brainstorm "TOPIC" --task CODE -C <repo>    # iterative persona ideation in a loop, with a moderator
review brainstorm "TOPIC" --task CODE --diff -C <repo>   # …+ the working-tree (or --staged) diff -> brainstorm ABOUT that change
review diff --task CODE -C <repo> -o out.md        # write the result to a file (still prints to stdout)
review task CODE                                   # show iterations, models, and transcripts for this task
```
A bare `review` (no subcommand) prints HELP — it does NOT run a diff review (use
`review diff`). The removed `review review` verb and `review -C <repo>` (flags with no
verb) print a one-line `review diff` pointer and exit non-zero. The OLD mode flags
(`--brainstorm` / `--quorum` / `--just-ask`) were likewise REMOVED. `--visual <img>` stays
the canonical standalone command is `review visual IMAGE`; `--visual` remains a composable
flag for text modes, e.g. `review brainstorm "Q" --task CODE --visual IMAGE`.
For configuration (config file, model/board selection, keys/auth) run `review help config`
(alias `review --help config`); per-subcommand flags are on `review <mode> --help`.

## Task code is REQUIRED for review iterations
Pass `--task CODE` on every recorded review mode, or set `REVIEW_TASK_CODE=CODE` in the
environment for a whole automation/session. Standalone `review visual IMAGE` is the only
normal exception; `review visual IMAGE --diff` is a diff-review iteration and still needs
the task code. The code is written to run-stats and per-call logs so `review task CODE` and
the dashboard can show how many iterations ran, which models were used, and the detailed
conversations.

## Save the result to a file: `-o FILE`, NOT `> FILE`
Use `review diff --task CODE -C <repo> -o out.md`, NOT `review diff -C <repo> … > out.md`. Under zsh
`noclobber` (a common shell default), `> out.md` REFUSES to overwrite an existing
file and the command dies silently — you get no review and no error. `-o` writes
the result with Python (`open(...,"w")`), which bypasses the shell redirect (and
thus noclobber) entirely: it creates parent dirs, always overwrites, and STILL
prints the result to stdout so you see it live. So whenever you want the review in
a file, reach for `-o file.md`, never `> file.md`.

## Reviewer board, presets, and `--pool` (priority-ordered failover pool)
A plain unrecorded `review diff` runs the **light preset**: pool 2, medium effort, no Fable/Sol.
A recorded `review diff --task CODE` floors that pool to **3 distinct board roles** so
`review task CODE --check` / gh ship can pass from one run (re-running light's top-2 never
accumulates a 3rd role). Explicit `--pool N` still wins (warns if N<3). `-m one-model` with
`--task` pads that model across 3 roles via `select_pool_with_reuse`. Use `--preset default`
for a routine change review (pool 4, high effort), and `--preset heavy` for release/risky
changes (Sol, Opus, GLM-cc, Kimi at highest effort, with the remaining board seats as
highest-effort reserve). Fable is excluded from every preset (a confirmed ~100% dispatch
failure rate) and sits last-resort in the raw board instead. The built-in reviewer board is
a **priority-ordered** panel where each model also gets its own role/lens. The active pool
is chosen by **priority + availability** with two failovers so the run keeps its requested
reviewer count: **startup failover** picks the top N AVAILABLE seats by priority (a
higher-priority but unavailable seat is skipped, the next pulled up); **mid-run failover**
replaces a seat that fails DURING the run (backend error, timeout, empty output, or an
"unavailable" reply such as a paywalled model) with the next-priority **reserve**, until
the requested number of working verdicts is produced or the reserve is exhausted (then it
degrades and says so).
Before promoting a reserve, a failed seat is first **retried on the same model** when the
failure is **transient** (429 rate-limit / 529 or 5xx overload / timeout / "overloaded" /
"service unavailable") with backoff + jitter; a **seat-fatal** failure (auth / bad model /
501 / refusal) is never retried and falls straight to the reserve. `--retry N` (or
`$REVIEW_RETRY_COUNT`; default 2, `0` disables) sizes the in-seat retry budget.
`--pool N` sizes the pool (top-N available, same failover); `--pool 0` runs all available
seats in the selected preset/board (`--preset heavy --pool 0` covers all 13
heavy-preset-built-ins; the raw 14-seat board, incl. last-resort Fable, needs an
explicit `board:`/`models:`).
The board is **never disabled** — there is **no `--no-board` flag**. An explicit `-m`
always limits the run to exactly those models; with no configured `models:`/`board:` it is
the legacy flat panel unless an explicit preset supplies metadata, and with config present it
narrows the configured board metadata to those requested models. A `models:` list in config.yaml is the priority roster for the
failover board: the pool is selected from that ordered set and the rest are reserve. Command
Code and Fireworks run a cheap payment/entitlement preflight when a key is present; a
provider that is authenticated but not paid/entitled is skipped before any backend
process/API call. You can also list disabled providers in config.yaml `unpaid_providers:`
or set `REVIEW_UNPAID_PROVIDERS=commandcode,fireworks`.
`review --show-board` lists the seats in priority order with their pool/reserve/unavail
tier and availability.

The default repo-capable gateway seats are agentic `oc:`/`omp:` routes, not diff-only REST:
`oc:commandcode/moonshotai/Kimi-K3`, `oc:commandcode/Qwen/Qwen3.8-Max`,
`oc:commandcode/deepseek/deepseek-v4-pro`, `omp:zai/glm-5.3` (GLM via omp's z.ai
provider), `oc:xai/grok-4.7` (Grok, via opencode's native xai provider — no diff-only
REST fallback exists for it), and `omp:opencode-go/mimo-v2.6-pro` (MiMo V2.6 Pro via
omp OpenCode Go; agentic `omp:` route).
The `oc:opencode/mimo-v2.5-free` catalog spelling is not DEFAULT-safe. The
keyed-HTTP `commandcode:` / `zai:` routes remain for explicit `-m cc` / `-m glm` and
custom config.

## `brainstorm` can take a diff
`review brainstorm "<topic>"` is multi-round persona ideation. When there IS a diff
present — the working-tree diff under `-C` (pass `--diff`), a `--staged` diff, or a piped
diff — every persona (and the moderator) sees it as grounding context, so you brainstorm
concretely ABOUT that change. With no diff it stays pure ideation. The diff is optional:
an absent diff / non-repo `-C` degrades silently to ideation.

## ALWAYS pass `-C <project-root>`
`review diff` runs the diff and the claude/opus workspace in `-C` (default: the current
directory). Agents often invoke `review` from a scratch or temp dir, so WITHOUT
`-C` it silently reviews the wrong place (commonly /tmp) and returns an empty or
irrelevant result. Always pass `-C <absolute repo path>`. If `-C` is not inside a
git repo, review resolves to the repo root when it can and otherwise prints a
loud warning — heed it. When piping into review non-interactively, also redirect
stdin (`review just-ask "Q" --task CODE -C <repo> < /dev/null`); review reads stdin for an
optional piped diff and will hang waiting for EOF if stdin is an open pipe.

## claude / opus backend: API or CLI
The `claude:` / opus backend runs two ways, so it works whether or not the
`claude` CLI is installed:
- **API** (no CLI needed): set `ANTHROPIC_API_KEY` (sent as `x-api-key`) or
  `ANTHROPIC_AUTH_TOKEN` (sent as `Authorization: Bearer`), and optionally
  `ANTHROPIC_BASE_URL` for an Anthropic-compatible gateway (default
  `https://api.anthropic.com`). Same vars the Anthropic SDK / claude CLI read.
- **CLI**: `claude --print` (needs the `claude` binary; subscription).
- **Selection**: `REVIEW_CLAUDE_MODE=api|cli` forces it; otherwise it auto-picks
  the CLI when the `claude` binary is present (subscription, no API cost) and the
  API only when there's no binary but a key is set. Set `REVIEW_CLAUDE_MODE=api`
  to force the API even on a host that has the CLI.

## Transport mode (api | cli) per backend
Every backend declares which transports it supports and reads the SAME selector
shape `REVIEW_<BACKEND>_MODE` (the one PR #8 introduced for claude):
- **claude** — both `api` and `cli` (auto-picks; see above).
- **codex / opencode** — `cli` only (agent CLIs that carry their own auth). Both
  are AGENTIC: they run in the real `-C` repo READ-ONLY and can open any project
  file, not just the diff — so an `oc:<provider>/<model>` seat reads the whole repo
  (opencode's read-only-reviewer agent denies edit/write/bash, so it never mutates).
- **z.ai, commandcode** — `api` only (no such CLI exists). Forcing `cli` on an
  api-only backend (`REVIEW_COMMANDCODE_MODE=cli`) is a hard error, not a silent
  fall-through to the API.

## Keyed HTTP backends: z.ai (GLM) and commandcode
OpenAI-compatible `POST /chat/completions` REST backends — **diff-only** (no workspace),
no CLI, just a key. NOTE: the DEFAULT board's Kimi/GLM/Qwen/DeepSeek seats are now the
**agentic** `oc:commandcode/...` opencode routes and the `omp:zai/glm-5.3` omp route (they read the repo and
authenticate via opencode/omp, not these keys). These keyed-HTTP backends back the **explicit**
`-m cc` / `-m glm` invocations and `commandcode:`/`zai:` config-board seats:
- **z.ai (Zhipu / GLM)**: `-m zai` / `-m glm` (newest, glm-5.3) — or a pinned id
  `-m glm53`/`-m glm52`/`-m glm51`/`-m glm47`/`-m glm46`; `-m zai:<model>` for an explicit one.
  Key: `ZAI_API_KEY` (or `ZHIPU_API_KEY`). Base/model override: `ZAI_BASE_URL` /
  `ZAI_MODEL`. DEFAULT base is the GLM Coding-Plan endpoint
  `https://api.z.ai/api/coding/paas/v4` (it serves glm-5.3; the
  standard `…/api/paas/v4` topped out at glm-5.1), default model `glm-5.3`. Standard-plan
  users set `ZAI_BASE_URL=https://api.z.ai/api/paas/v4` and a model their plan serves.
- **commandcode**: `-m commandcode` (alias `-m cc`; `-m commandcode:<model>` for an
  explicit model). Hits Command Code's Provider API
  (`https://api.commandcode.ai/provider/v1/chat/completions`). Key:
  `COMMANDCODE_API_KEY` ONLY — a `user_...` token. (No alias key names: a DeepSeek key
  is NOT a commandcode key, so accepting it would leak that credential to the wrong
  host.) Base/model override: `COMMANDCODE_BASE_URL` / `COMMANDCODE_MODEL`
  (default model `deepseek/deepseek-v4-flash`). NOTE: that endpoint serves OpenAI/OSS
  models; Anthropic (Claude) models on Command Code go through the claude backend
  (`REVIEW_CLAUDE_MODE=api`, `ANTHROPIC_BASE_URL=https://api.commandcode.ai/provider`).
All three resolve their key from the env first, then the shared
`~/.config/review-cli/.env` (the same file the gemini key uses).

## When to use
- Before committing — stage the change and sanity-check it across multiple models in
  parallel (`review diff --staged --task CODE`). The STAGED run is the one that satisfies
  agent-tools' `require-review-before-commit` gate: on passing it writes that gate's marker
  itself, so never `touch` the marker file by hand (an unstaged `review diff` reviews the
  working tree and deliberately leaves the marker alone — it says so on stderr).
- For a hard decision — `review quorum "Q" --task CODE` (settle with cited evidence) or
  `review brainstorm "TOPIC" --task CODE` (explore an open design space across rotating expert roles,
  in a loop). The moderator defaults to opus and falls back to codex/gemini automatically.
- For a quick multi-model second opinion — `review just-ask "Q" --task CODE`.

Pair with `tg` to post the chosen options / pros-cons to Telegram.

2026-12-06T19:23:39.985120Z ERROR codex_core::tools::router: error=collab spawn failed: Fatal error: failed to load model context for thread 01a24ccf-7283-7f51-ae5e-7630c671a734: invalid thread-store request: no rollout found for thread id 01a24ccf-7283-7f51-ae5e-7630c671a734
exec
/bin/bash -lc "git status --short; git diff -- scripts/host/ha_host_fireplace.py; sed -n '1,330p' scripts/host/ha_host_fireplace.py; rg -n 'validate_event|def native_event|_native_event|FireplaceEndpoints|fireplace/event|action.*event' scripts tests" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 succeeded in 0ms:
A  docs/fireplace-media/2026-12-06/display-mode-repair.json
A  docs/fireplace-media/2026-12-06/youtube-reference-metadata.json
A  docs/kodi-display-and-native-readiness.md
M  docs/living-room-fireplace.md
M  packages/living_room_fireplace.yaml
M  scripts/ci/phone_runtime_artifact.py
M  scripts/host/ha_host_bundle.py
MM scripts/host/ha_host_fireplace.py
M  scripts/host/ha_kodi_fireplace.py
M  scripts/host/ha_kodi_fireplace_policy.py
A  scripts/host/ha_kodi_fireplace_readiness.py
M  scripts/host/ha_kodi_fireplace_rotation.py
M  scripts/host/kodi/service.ha.fireplace/addon.xml
M  scripts/host/kodi/service.ha.fireplace/service.py
M  scripts/host/kodi_fireplaces.json
M  tests/ekf_appliances/test_host_publication_contract.py
A  tests/kodi_fireplace/test_listener_readiness.py
M  tests/kodi_fireplace/test_native_events_addon.py
M  tests/kodi_fireplace/test_phone_native_boundaries.py
M  tests/kodi_fireplace/test_preparation_budget.py
A  tests/kodi_fireplace/test_readiness_legacy_lease.py
A  tests/kodi_fireplace/test_user_selected_catalog.py
M  tests/kodi_fireplace_ha/test_living_room_fireplace.py
diff --git a/scripts/host/ha_host_fireplace.py b/scripts/host/ha_host_fireplace.py
index c4f9fcd..2fd3b4d 100644
--- a/scripts/host/ha_host_fireplace.py
+++ b/scripts/host/ha_host_fireplace.py
@@ -211,16 +211,20 @@ class FireplaceEndpoints:
             self._validate_preference(payload)
             return self.controller().preference(payload.get("source_id"), action)
         if action == "event":
-            event = {key: value for key, value in payload.items() if key != "action"}
-            try:
-                _fireplace_module.FireplaceController.validate_event(event)
-            except ValueError as error:
-                error_message = "invalid_fireplace_event"
-                raise self.invalid_input(error_message) from error
-            return self.controller().native_event(event)
+            return self._native_event(payload)
         error_message = "invalid_fireplace_action"
         raise self.invalid_input(error_message)
 
+    def _native_event(self, payload: dict[str, Any]) -> dict[str, Any]:
+        """Validate the native event before constructing its playback controller."""
+        event = {key: value for key, value in payload.items() if key != "action"}
+        try:
+            _fireplace_module.FireplaceController.validate_event(event)
+        except ValueError as error:
+            error_message = "invalid_fireplace_event"
+            raise self.invalid_input(error_message) from error
+        return self.controller().native_event(event)
+
     def _power_failure(self, outcome: str, error: Exception) -> None:
         """Keep local reconciliation diagnostics from delaying native shutdown."""
         error_class = type(error).__name__
# Copyright (C) 2026 alex-mextner
"""Fireplace HTTP glue and bounded Kodi shutdown for the host bridge."""

from __future__ import annotations

import importlib.util
import logging
import re
import threading
import time
import urllib.error
import urllib.parse
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Callable


_LOGGER = logging.getLogger(__name__)
_MUTATION_METHODS = frozenset({"Player.Open", "Player.Stop", "Player.SetRepeat"})
_MUTATION_TIMEOUT_SECONDS = 8.0
_READ_TIMEOUT_SECONDS = 1.0


def _load_host_module(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(
        name, Path(__file__).with_name(name + ".py")
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_fireplace_module = _load_host_module("ha_kodi_fireplace")
_manifest_module = _load_host_module("ha_kodi_youtube_manifest")
_readiness_module = _load_host_module("ha_kodi_fireplace_readiness")
FireplaceError = _fireplace_module.FireplaceError
RpcNotDispatchedError = _fireplace_module.RpcNotDispatchedError
ManifestError = _manifest_module.ManifestError


class FireplaceEndpoints:
    """Bind existing controller operations to the bridge's native RPC and config."""

    def __init__(
        self,
        rpc: Callable[..., dict[str, Any]],
        config_dir: Path,
        invalid_input: type[Exception],
        *,
        audit: Callable[..., None] | None = None,
    ) -> None:
        """Capture configured host dependencies without starting playback."""
        self._rpc = rpc
        self.config_dir = config_dir
        self.invalid_input = invalid_input
        self._audit = audit
        self._failure_logged_at: dict[tuple[str, str, str], float] = {}
        self._controller = None
        self._media_rpc = None
        self._lock = threading.Lock()
        self._readiness = _readiness_module.NativeListenerReadiness(
            self.rpc,
            config_dir,
            _fireplace_module.atomic_json,
            RpcNotDispatchedError,
            (_fireplace_module.RpcTransportError,),
        )

    def _audit_rpc(
        self,
        method: str,
        outcome: str,
        started: float,
        error: BaseException | None = None,
    ) -> None:
        """Emit bounded, redacted transport diagnostics through the host audit."""
        if self._audit is None:
            return
        error_class = type(error).__name__ if error is not None else "-"
        if method not in _MUTATION_METHODS:
            key = (method, outcome, error_class)
            failure_log_interval = 5.0
            if (
                started - self._failure_logged_at.get(key, float("-inf"))
                < failure_log_interval
            ):
                return
            self._failure_logged_at[key] = started
        self._audit(
            "fireplace_rpc",
            method=method,
            outcome=outcome,
            elapsed=round(time.monotonic() - started, 3),
            error_class=error_class,
        )

    def rpc(self, method: str, params: dict[str, Any], deadline: float) -> Any:
        """Retain bounded transport and classify uncertain acknowledgements."""
        started = time.monotonic()
        remaining = deadline - started
        if remaining <= 0:
            message = "deadline"
            raise _fireplace_module.RpcNotDispatchedError(message)
        call_timeout = (
            _MUTATION_TIMEOUT_SECONDS
            if method in _MUTATION_METHODS
            else _READ_TIMEOUT_SECONDS
        )
        try:
            response = self._rpc(method, params, timeout=min(call_timeout, remaining))
        except urllib.error.HTTPError as exc:
            self._audit_rpc(method, "rejected", started, exc)
            exc.close()
            message = "rpc_rejected"
            raise FireplaceError(message) from exc
        except OSError as exc:
            self._audit_rpc(method, "transport_unconfirmed", started, exc)
            message = "rpc_transport_unconfirmed"
            raise _fireplace_module.RpcTransportError(message) from exc
        body = response.get("body")
        if (
            not response.get("ok")
            or not isinstance(body, dict)
            or "error" in body
            or "result" not in body
        ):
            self._audit_rpc(method, "rejected", started)
            message = "rpc_unavailable"
            raise FireplaceError(message)
        if method in _MUTATION_METHODS:
            self._audit_rpc(method, "acknowledged", started)
        return body["result"]

    def bind_media_rpc(self, dispatch: Callable[..., Any]) -> None:
        """Bind the shared intent arbiter before recovery can construct a lease."""
        if not callable(dispatch):
            error_message = "invalid_media_dispatch"
            raise TypeError(error_message)
        with self._lock:
            if self._controller is not None:
                error_message = "fireplace_controller_already_created"
                raise RuntimeError(error_message)
            self._media_rpc = dispatch

    def _controller_rpc(
        self, method: str, params: dict[str, Any], deadline: float
    ) -> Any:
        """Route owned operations through admission while rpc stays raw transport."""
        return (self._media_rpc or self.rpc)(method, params, deadline)

    def controller(self) -> Any:
        """Create the existing shared controller once under its lock."""
        with self._lock:
            if self._controller is None:
                self._controller = _fireplace_module.FireplaceController(
                    self._controller_rpc,
                    self.config_dir / "fireplace-owner.json",
                    before_open=self._readiness.prepare,
                )
                self._controller.start_monitor()
            return self._controller

    def _validate_request(self, payload: dict[str, Any]) -> None:
        """Validate a correlated command without constructing the controller."""
        if set(payload) - {"action", "request_id"} or (
            "request_id" in payload
            and (
                not isinstance(payload["request_id"], str)
                or re.fullmatch(r"[A-Za-z0-9_.:+-]{1,96}", payload["request_id"])
                is None
            )
        ):
            error_message = "invalid_fireplace_action"
            raise self.invalid_input(error_message)

    def _validate_preference(self, payload: dict[str, Any]) -> None:
        """Validate the bounded catalog selector for a persistent preference."""
        source_id = payload.get("source_id")
        if set(payload) - {"action", "source_id"} or (
            source_id is not None
            and (
                not isinstance(source_id, str)
                or re.fullmatch(r"[A-Za-z0-9_-]{1,64}", source_id) is None
            )
        ):
            error_message = "invalid_fireplace_action"
            raise self.invalid_input(error_message)

    def command(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate fixed actions before constructing any playback controller."""
        if not isinstance(payload, dict) or not isinstance(payload.get("action"), str):
            error_message = "invalid_fireplace_action"
            raise self.invalid_input(error_message)
        action = payload["action"]
        if action == "listener_ready":
            try:
                accepted = self._readiness.acknowledge(payload)
            except ValueError as error:
                error_message = "invalid_listener_readiness"
                raise self.invalid_input(error_message) from error
            return {"accepted": accepted}
        if action in {"start", "next", "preflight"}:
            self._validate_request(payload)
            controller = self.controller()
            return getattr(controller, action)(payload.get("request_id"))
        if action == "stop" and set(payload) == {"action"}:
            return self.controller().stop()
        if action in {"favorite", "exclude", "normal"}:
            self._validate_preference(payload)
            return self.controller().preference(payload.get("source_id"), action)
        if action == "event":
            return self._native_event(payload)
        error_message = "invalid_fireplace_action"
        raise self.invalid_input(error_message)

    def _native_event(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Validate the native event before constructing its playback controller."""
        event = {key: value for key, value in payload.items() if key != "action"}
        try:
            _fireplace_module.FireplaceController.validate_event(event)
        except ValueError as error:
            error_message = "invalid_fireplace_event"
            raise self.invalid_input(error_message) from error
        return self.controller().native_event(event)

    def _power_failure(self, outcome: str, error: Exception) -> None:
        """Keep local reconciliation diagnostics from delaying native shutdown."""
        error_class = type(error).__name__
        _LOGGER.warning("Fireplace power %s (%s)", outcome, error_class)
        if self._audit is not None:
            try:
                self._audit(
                    "fireplace_power_stop", outcome=outcome, error_class=error_class
                )
            except Exception as audit_error:  # noqa: BLE001 - diagnostics cannot block power-off.
                _LOGGER.warning(
                    "Fireplace power audit unavailable (%s)", type(audit_error).__name__
                )

    def cancel_for_power(self) -> int | None:
        """Return a local fence token without delaying native power-off on failure."""
        if self._controller is not None:
            try:
                return self._controller.fence_for_power()
            except Exception as exc:  # noqa: BLE001 - native power-off must continue.
                self._power_failure("fence_unavailable", exc)
        return None

    def confirm_power_stopped(self, sequence: int | None) -> None:
        """Settle only the matching, externally confirmed native unit shutdown."""
        if self._controller is not None and sequence is not None:
            try:
                self._controller.confirm_power_stopped(sequence)
            except Exception as exc:  # noqa: BLE001 - native power-off already completed.
                self._power_failure("settlement_unavailable", exc)

    def stop(
        self,
        run: Callable[..., Any],
        running: Callable[[], bool],
        quit_rpc: Callable[[], dict[str, Any]],
        unit: str,
    ) -> dict[str, Any]:
        """Fence delayed media and settle only this confirmed native Kodi shutdown."""
        fence = self.cancel_for_power()
        result = stop_kodi(run, running, quit_rpc, unit)
        if result.get("kodi") in {"stopped", "not_running"}:
            self.confirm_power_stopped(fence)
        return result

    def status(self) -> dict[str, Any]:
        """Return the published snapshot and wake reconciliation asynchronously."""
        controller = self.controller()
        controller.request_observation()
        return controller.status()

    def manifest(self, query: dict[str, list[str]]) -> bytes:
        """Read only the currently authorized manifest generation."""
        return _manifest_module.read_manifest(self.config_dir / "youtube", query)

    def failure_status(self) -> dict[str, Any]:
        """Return existing ownership evidence without creating a controller."""
        return (
            self._controller.status()
            if self._controller is not None
            else {"state": "error"}
        )

    def recover(self, audit: Callable[..., None]) -> None:
        """Contain a corrupt receipt while retaining sanitized startup diagnostics."""
        try:
            self.controller().start_monitor()
        except Exception as exc:  # noqa: BLE001 - other host routes must remain available.
            audit(
                "fireplace_recovery",
                outcome="unavailable",
                error_class=type(exc).__name__,
            )

    def close(self) -> None:
        """Release monitor resources without inventing a user playback stop."""
        if self._controller is not None:
            self._controller.close()


class RouteResponse:
    """Dispatch after outer authorization and return status for outer auditing."""

    def __init__(
        self,
        body_routes: set[tuple[str, str]],
        query_routes: set[tuple[str, str]],
        fireplace: FireplaceEndpoints,
    ) -> None:
        """Retain the registered routes and the matching fireplace endpoint."""
        self.body_routes = body_routes
        self.query_routes = query_routes
        self.fireplace = fireplace

    def send(
        self,
        handler: Any,
        route_key: tuple[str, str],
        route: Callable[..., Any],
        query: str,
    ) -> tuple[int, str | None]:
        """Keep manifest bytes and fireplace errors inside their existing contract."""
        try:
tests/custom_components/home_generative_agent/test_sentinel_health_sensor.py:109:        {"finding": {}, "action_outcome": {"status": "event_fired"}},  # user, success
tests/custom_components/home_generative_agent/test_sentinel_notifier.py:539:    notifier._handle_action_event(event)  # type: ignore[arg-type]
tests/custom_components/home_generative_agent/test_sentinel_notifier.py:556:    notifier._handle_action_event(event)  # type: ignore[arg-type]
tests/custom_components/home_generative_agent/test_sentinel_notifier.py:574:    notifier._handle_action_event(event)  # type: ignore[arg-type]
tests/custom_components/home_generative_agent/test_sentinel_notifier.py:646:async def test_event_driven_snooze_24h_via_handle_action_event() -> None:
tests/custom_components/home_generative_agent/test_sentinel_notifier.py:647:    """End-to-end: a mobile_app_notification_action event for snooze24h writes to suppression."""
tests/custom_components/home_generative_agent/test_sentinel_notifier.py:655:    notifier._handle_action_event(event)  # type: ignore[arg-type]
tests/custom_components/home_generative_agent/test_sentinel_notifier.py:664:async def test_event_driven_snooze_always_via_handle_action_event() -> None:
tests/custom_components/home_generative_agent/test_sentinel_notifier.py:674:    notifier._handle_action_event(event)  # type: ignore[arg-type]
scripts/host/ha_kodi_fireplace_events.py:68:    def validate_event(value: dict[str, Any]) -> None:
scripts/host/ha_kodi_fireplace_events.py:123:    def native_event(self, event: dict[str, Any]) -> dict[str, Any]:
scripts/host/ha_kodi_fireplace_events.py:125:        self.validate_event(event)
scripts/host/ha_host_fireplace.py:43:class FireplaceEndpoints:
scripts/host/ha_host_fireplace.py:213:        if action == "event":
scripts/host/ha_host_fireplace.py:214:            return self._native_event(payload)
scripts/host/ha_host_fireplace.py:218:    def _native_event(self, payload: dict[str, Any]) -> dict[str, Any]:
scripts/host/ha_host_fireplace.py:222:            _fireplace_module.FireplaceController.validate_event(event)
scripts/host/ha_host_fireplace.py:315:        fireplace: FireplaceEndpoints,
scripts/host/ha_host_media_intent.py:961:    def native_event(self, event: dict[str, Any], deadline: float) -> None:
scripts/host/ha-host-actions.py:2249:_fireplace_endpoints = _fireplace_http.FireplaceEndpoints(
tests/kodi_fireplace/test_runtime_review.py:46:        value = endpoints.FireplaceEndpoints(
tests/kodi_fireplace/test_phone_cast_backend.py:383:    def test_absent_player_is_not_natural_end_without_native_event(self) -> None:
tests/kodi_fireplace/test_media_intent_seam.py:159:        endpoint = module.FireplaceEndpoints(transport, self.root, ValueError)
scripts/host/kodi/service.ha.fireplace/service.py:250:                body = json.dumps({"action": "event", **event})
tests/kodi_fireplace/test_startup_cancellation.py:61:            if isinstance(node, ast.ClassDef) and node.name == "FireplaceEndpoints"
tests/test_vacuum_voice_ha.py:252:    async def test_flat_native_event_confirms_owned_start(self) -> None:
tests/test_vacuum_voice_ha.py:1061:    async def test_mode_less_native_event_uses_verified_wet_mode_without_hiding_mismatch(
tests/kodi_fireplace/test_phone_real_fireplace.py:129:    def native_event(self, controller, kind: str) -> dict[str, Any]:
tests/kodi_fireplace/test_native_startup_budget.py:81:        return module.FireplaceEndpoints(
tests/kodi_fireplace/test_listener_readiness.py:15:import test_native_events_addon as native
tests/kodi_fireplace/test_listener_readiness.py:40:        self.endpoint = self.module.FireplaceEndpoints(
tests/kodi_fireplace/test_listener_readiness.py:130:                self.endpoint.command({"action": "event", **value})
tests/kodi_fireplace/test_review_closeout.py:62:        endpoint = endpoints.FireplaceEndpoints(

exec
/bin/bash -lc "sed -n '1,240p' scripts/host/ha_kodi_fireplace_events.py; sed -n '1,220p' tests/kodi_fireplace/test_listener_readiness.py; sed -n '1,145p' tests/kodi_fireplace/test_native_events_addon.py; sed -n '1,115p' tests/kodi_fireplace/test_startup_cancellation.py; rg -n 'authorize|Authorization|_read_json|def do_POST|fireplace.command|_fireplace_endpoints.command|RouteResponse' scripts/host/ha-host-actions.py; sed -n '330,405p' scripts/host/ha_host_fireplace.py; sed -n '1,110p' scripts/host/ha_kodi_fireplace.py; rg -n '_native_event|FireplaceEndpoints' --glob '*.py' scripts/host" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 succeeded in 0ms:
"""Native lifecycle and bounded recovery for a durable fireplace controller."""

from __future__ import annotations

import json
import logging
import math
import queue
import re
import threading
import time
from contextlib import suppress
from typing import Any
from uuid import uuid4

REQUEST_ID = re.compile(r"[A-Za-z0-9_.:+-]{1,96}\Z")
HASH = re.compile(r"[a-f0-9]{64}\Z")
NATIVE_EVENTS = {
    "started",
    "ended",
    "stopped",
    "paused",
    "resumed",
    "seek",
    "speed",
    "failed",
    "replaced",
}
MANUAL_EVENTS = {"stopped", "speed", "replaced"}
CONTROL_EVENTS = MANUAL_EVENTS | {"paused", "resumed", "seek"}
EVENT_MAX_AGE = 120.0
EVENT_FUTURE_TOLERANCE = 5.0
MAX_AUTOMATIC_RECOVERIES = 2
MAX_EVENT_IDS = 128
ACTIVE_PROGRESS_CHECK_SECONDS = 30.0
STALL_CONFIRMATION_SECONDS = 30.0
MIN_PROGRESS_SECONDS = 0.25
PENDING_OBSERVATION_INTERVAL = 1.0
PENDING_OBSERVATION_WINDOW = 30.0
_LOGGER = logging.getLogger(__name__)


def seconds(value: dict[str, Any]) -> float:
    """Convert a validated Kodi playback clock to elapsed seconds."""
    parts = [
        value.get(key, 0) for key in ("hours", "minutes", "seconds", "milliseconds")
    ]
    if any(type(part) not in {int, float} or part < 0 for part in parts):
        error_message = "invalid_playback_time"
        raise ValueError(error_message)
    return parts[0] * 3600 + parts[1] * 60 + parts[2] + parts[3] / 1000


class FireplaceEvents:
    """Keep callback scheduling separate from source selection and native ownership."""

    def _reset_automation_after_restart(self) -> None:
        # A restart cannot reconstruct unseen user controls. Only a fresh native
        # started event in this process may arm automatic advancement.
        if self._active is not None:
            self._active["autoplay_armed"] = False
            self._active["native_start_pending"] = False
        for identity in (self._active, self._pending):
            if identity is not None:
                identity.pop("deferred_started", None)

    @staticmethod
    def validate_event(value: dict[str, Any]) -> None:
        """Accept fixed native lifecycle evidence, never URLs or arbitrary RPC."""
        if (
            not isinstance(value, dict)
            or set(value)
            != {
                "event",
                "event_id",
                "attempt_id",
                "file_hash",
                "occurred_at",
                "duration_seconds",
            }
            or not isinstance(value.get("event"), str)
            or value["event"] not in NATIVE_EVENTS
            or any(
                not isinstance(value.get(key), str)
                for key in ("event_id", "attempt_id", "file_hash")
            )
            or not REQUEST_ID.fullmatch(str(value.get("event_id", "")))
            or not REQUEST_ID.fullmatch(str(value.get("attempt_id", "")))
            or not HASH.fullmatch(str(value.get("file_hash", "")))
            or type(value.get("occurred_at")) not in {int, float}
            or not math.isfinite(value["occurred_at"])
            or not -EVENT_FUTURE_TOLERANCE
            <= time.time() - value["occurred_at"]
            <= EVENT_MAX_AGE
            or type(value.get("duration_seconds")) not in {int, float}
            or not math.isfinite(value["duration_seconds"])
            or value["duration_seconds"] < 0
        ):
            error_message = "invalid_fireplace_event"
            raise ValueError(error_message)

    def _event_identity(self, event: dict[str, Any]) -> dict[str, Any] | None:
        identities = [self._active, self._pending, self._advancing_from]
        if self._ended_identity is not None:
            identity, sequence, stamp = self._ended_identity
            if (
                sequence == self._intent_seq
                and time.monotonic() - stamp <= EVENT_MAX_AGE
            ):
                identities.append(identity)
        return next(
            (
                identity
                for identity in identities
                if identity is not None
                and identity.get("attempt_id") == event["attempt_id"]
                and event["file_hash"]
                in {identity.get("file_hash"), identity.get("open_hash")}
            ),
            None,
        )

    def native_event(self, event: dict[str, Any]) -> dict[str, Any]:
        """Queue a native callback without blocking Kodi on source preparation."""
        self.validate_event(event)
        with self._cancel_lock:
            identity = self._event_identity(event)
            if identity is None:
                return {"accepted": False}
            if event["event"] in {
                "stopped",
                "replaced",
            } and self._stopping_identity == (identity, self._intent_seq):
                return {"accepted": True}
            # Player.Open replaces the old player. Its retirement callback belongs
            # to that dispatched replacement, never to the new pending lease.
            if (
                event["event"] in {"stopped", "replaced"}
                and self._opening
                and (
                    identity is self._advancing_from
                    or (
                        identity is self._active
                        and self._pending is not None
                        and self._pending["attempt_id"] != identity["attempt_id"]
                    )
                )
            ):
                return {"accepted": True}
            if event["event"] in CONTROL_EVENTS:
                if event["occurred_at"] < identity.get("latest_control_at", 0):
                    return {"accepted": False}
                self._manual_epoch += 1
                # Manual control during preparation wins before the next Open.
                self._fence_preparation_control(identity, event["event"])
        try:
            self._events.put_nowait(dict(event))
        except queue.Full as error:
            # Lost lifecycle evidence must disable automation, never guess EOF.
            self._manual_epoch += 1
            error_message = "event_queue_full"
            raise self.Error(error_message) from error
        self._wake.set()
        if not self._launch_admitted:
            self.start_monitor()
        return {"accepted": True}

    def _fence_preparation_control(self, identity: dict[str, Any], kind: str) -> None:
        if not self._launching or self._opening:
            return
        if identity is self._advancing_from and kind not in MANUAL_EVENTS:
            self._recovery_control = self._intent_seq, self._manual_epoch
        self._cancelled.set()
        self._write_generation(str(uuid4()))

    def _cancel_watchdog(self, *, reset_sample: bool = True) -> None:
        if self._watchdog is not None:
            self._watchdog.cancel()
        self._watchdog = self._watchdog_token = None
        if reset_sample:
            self._watchdog_sample = None

    def _watchdog_allowed(self, identity: dict[str, Any]) -> bool:
        return (
            identity is self._active
            and identity.get("autoplay_armed")
            and not identity.get("autoplay_paused")
            and not identity.get("manual_intervened")
            and self._event_generation_current(identity)
        )

    def _schedule_watchdog(
        self,
        identity: dict[str, Any],
        delay: float = ACTIVE_PROGRESS_CHECK_SECONDS,
    ) -> None:
        self._cancel_watchdog(reset_sample=False)
        if not self._auto_monitor or not self._watchdog_allowed(identity):
            return
        self._watchdog_token = uuid4().hex
        event = {
            "event": "watchdog",
            "attempt_id": identity["attempt_id"],
            "file_hash": identity["file_hash"],
            "event_id": uuid4().hex,
            "watchdog_token": self._watchdog_token,
            "intent_seq": self._intent_seq,
            "manual_epoch": self._manual_epoch,
        }

        def wake() -> None:
            if not self._watchdog_current(identity, event):
                return
            with suppress(queue.Full):
                self._events.put_nowait(event)
                self._wake.set()
                self.start_monitor()

        # One sparse timer exists only for an armed, unpaused, exact owned video.
        self._watchdog = threading.Timer(max(1.0, delay), wake)
        self._watchdog.daemon = True
        self._watchdog.start()

    def _event_generation_current(self, identity: dict[str, Any]) -> bool:
        try:
            generation = json.loads(self._generation.read_text())
        except (OSError, ValueError):
            return False
        return (
            generation.get("request_id") == identity.get("attempt_id")
            and generation.get("cancelled") is False
            and not self._cancelled.is_set()
            and not self._stop_requested
            and not self._closing.is_set()
        )

    def _settle_event_end(
        self,
        identity: dict[str, Any],
        *,
# Copyright (C) 2026 alex-mextner
"""Require a fresh native callback listener before the one playback dispatch."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import threading
import time
import types
from typing import Any
from unittest.mock import patch

import test_native_events_addon as native
import test_rotation as fixtures
from source_fixtures import reviewed


class ListenerReadinessTests(fixtures.FixtureBase):
    """Exercise the production endpoint, real controller and real native callbacks."""

    def setUp(self) -> None:
        super().setUp()
        path = fixtures.ROOT / "scripts/host/ha_host_fireplace.py"
        spec = importlib.util.spec_from_file_location("readiness_endpoints", path)
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.listener = None
        self.monitor = None
        self.notified = threading.Event()
        self.opened = threading.Event()
        self.failures = []
        self.proofs = []
        self.worker = None
        self.calls = []
        self.received = []
        self.power_allowed = True
        self.on_notify = lambda _params: None
        self.endpoint = self.module.FireplaceEndpoints(
            self.transport, self.root, ValueError
        )

        def admitted(method, params, deadline) -> Any:
            if method == "Player.Open" and not self.power_allowed:
                message = "power_revoked"
                raise self.module.RpcNotDispatchedError(message)
            return self.endpoint.rpc(method, params, deadline)

        self.endpoint.bind_media_rpc(admitted)
        factory = self.module._fireplace_module.FireplaceController
        second = self.root / "second.webm"
        second.write_bytes(b"second distinct fireplace fixture")
        sources = [
            reviewed(
                {
                    "id": "local-room",
                    "kind": "local",
                    "path": str(self.media),
                    "sha256": self.sha,
                    "title": "Real room",
                }
            ),
            reviewed(
                {
                    "id": "second-room",
                    "kind": "local",
                    "path": str(second),
                    "sha256": hashlib.sha256(second.read_bytes()).hexdigest(),
                    "title": "Second room",
                }
            ),
        ]

        def create(rpc, receipt, **options: Any) -> Any:
            return factory(
                rpc,
                receipt,
                sources=sources,
                auto_monitor=False,
                operation_timeout=1,
                progress_interval=0.001,
                poll_interval=0.005,
                **options,
            )

        with patch.object(
            self.module._fireplace_module, "FireplaceController", side_effect=create
        ):
            self.controller = self.endpoint.controller()
        self.controllers.append(self.controller)

    def transport(self, method, params, *, timeout) -> dict[str, Any]:
        self.calls.append((method, dict(params)))
        if method == "JSONRPC.NotifyAll":
            self.notified.set()
            self.on_notify(params)
            if self.monitor is not None:
                self.monitor.onNotification(
                    params["sender"],
                    "Other." + params["message"],
                    json.dumps(params["data"]),
                )
            result = "OK"
        else:
            result = self.kodi.rpc(method, params, time.monotonic() + timeout)
        if method == "Player.Open":
            self.opened.set()
            if self.listener is not None:
                self.listener.file = self.kodi.file
                self.listener.onAVStarted()
        return {"ok": True, "body": {"result": result}}

    def install_listener(self) -> None:
        """Construct the native player first, then announce the fresh listener."""
        path = fixtures.ROOT / "scripts/host/kodi/service.ha.fireplace/service.py"
        spec = importlib.util.spec_from_file_location("readiness_native_service", path)
        service = importlib.util.module_from_spec(spec)
        with patch.dict(
            "sys.modules",
            {"xbmc": types.SimpleNamespace(Player=native.NativePlayer, Monitor=object)},
        ):
            spec.loader.exec_module(service)

        def deliver(value) -> None:
            self.received.append(dict(value))
            if value.get("action") == "listener_ready":
                self.endpoint.command(value)
            else:
                self.endpoint.command({"action": "event", **value})

        self.listener = service.PlaybackEvents(self.root, deliver)
        self.monitor = service.ListenerReadiness(self.root, deliver)
        self.monitor.announce()

    def launch(self, *, automatic=None) -> None:
        def run() -> None:
            try:
                self.proofs.append(
                    self.controller.start(
                        "explicit-fireplace",
                        automatic=automatic,
                        require_owned=automatic is not None,
                    )
                )
            except Exception as error:  # noqa: BLE001 - return worker failures to assertions.
                self.failures.append(error)

        self.worker = threading.Thread(target=run)
        self.worker.start()

    def tearDown(self) -> None:
        if self.worker is not None and self.worker.is_alive():
            self.controller.cancel_preparation(self.controller.preparation_identity())
            self.worker.join(2)
        super().tearDown()

    def assert_no_open(self) -> None:
        self.assertFalse(
            self.opened.is_set(), "Player.Open preceded a fresh native listener"
        )

    def test_delayed_listener_observes_the_only_open_and_arms_from_real_avstart(
        self,
    ) -> None:
        self.launch()
        self.opened.wait(0.08)
        self.assert_no_open()
        self.assertTrue(self.notified.wait(0.2))
        self.install_listener()
        self.worker.join(2)
        self.assertFalse(self.worker.is_alive())
        self.assertEqual(self.failures, [])
        self.assertEqual(sum(method == "Player.Open" for method, _ in self.calls), 1)
        self.controller._drain_events()
        self.assertTrue(self.controller._active["autoplay_armed"])
        self.assertFalse(self.controller._active["native_start_pending"])

    def test_warm_listener_has_no_fixed_delay_and_readiness_is_not_autoplay_proof(
        self,
    ) -> None:
        self.install_listener()
        self.listener.onAVStarted = lambda: None
        started = time.monotonic()
        proof = self.controller.start("warm")
        self.assertLess(time.monotonic() - started, 0.5)
        self.assertTrue(proof["file_matches"])
        self.assertFalse(self.controller._active["autoplay_armed"])
        self.assertEqual(sum(method == "Player.Open" for method, _ in self.calls), 1)

    def test_absent_listener_exhausts_existing_deadline_without_open(self) -> None:
        started = time.monotonic()
        with self.assertRaises(self.module.FireplaceError):
            self.controller.start("absent")
        self.assertLess(time.monotonic() - started, 1.3)
        self.assert_no_open()

    def test_stale_and_malformed_acknowledgements_never_release_the_barrier(
        self,
    ) -> None:
        self.launch()
        self.assertTrue(self.notified.wait(0.3))
        reply = self.endpoint.command(
            {"action": "listener_ready", "challenge": "a" * 32, "listener_id": "b" * 32}
        )
        self.assertFalse(reply["accepted"])
        with self.assertRaises(ValueError):
            self.endpoint.command(
                {
                    "action": "listener_ready",
                    "challenge": "not-a-nonce",
                    "listener_id": "b" * 32,
                }
            )
        self.assert_no_open()
        self.install_listener()
        self.worker.join(2)
        self.assertEqual(self.failures, [])
        self.assertEqual(sum(method == "Player.Open" for method, _ in self.calls), 1)

# Copyright (C) 2026 alex-mextner
"""Exercise real native callback correlation against private receipt fixtures."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import logging
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import test_rotation as fixtures

ROOT = Path(__file__).resolve().parents[2]


class NativePlayer:
    """Expose only the native reads needed by the callback fixture."""

    file = "/media/real-room.webm"
    duration = 3154

    def getPlayingFile(self) -> str:  # noqa: N802
        return self.file

    def getTotalTime(self) -> float:  # noqa: N802
        return self.duration

    def isPlayingVideo(self) -> bool:  # noqa: N802
        return True


def load_service() -> types.ModuleType:
    """Load the exact callback module with only its required Kodi native surface."""
    path = ROOT / "scripts/host/kodi/service.ha.fireplace/service.py"
    spec = importlib.util.spec_from_file_location("native_fireplace_service", path)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(
        sys.modules,
        {"xbmc": types.SimpleNamespace(Player=NativePlayer, Monitor=object)},
    ):
        spec.loader.exec_module(module)
    return module


class CallbackTests(unittest.TestCase):
    """Verify exact callback identities with real private receipt files."""

    def setUp(self) -> None:
        self.module = load_service()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.config = Path(self.temp.name)
        (self.config / "youtube").mkdir()
        self.sent = []
        self.player = self.module.PlaybackEvents(self.config, self.sent.append)
        self.write_identity("attempt-a")

    def write_identity(self, attempt) -> None:
        identity = {
            "attempt_id": attempt,
            "file_hash": hashlib.sha256(self.player.file.encode()).hexdigest(),
            "native_start_pending": True,
        }
        (self.config / "fireplace-selection.json").write_text(
            json.dumps({"active": identity})
        )
        (self.config / "youtube/current-request.json").write_text(
            json.dumps({"request_id": attempt, "cancelled": False})
        )

    def test_ended_uses_identity_captured_at_native_start_not_new_generation(
        self,
    ) -> None:
        self.player.onAVStarted()
        self.write_identity("attempt-b")
        self.player.onPlayBackEnded()
        self.assertEqual([event["event"] for event in self.sent], ["started", "ended"])
        self.assertEqual(
            [event["attempt_id"] for event in self.sent], ["attempt-a", "attempt-a"]
        )
        self.assertNotIn("/media/", json.dumps(self.sent))

    def test_unrelated_file_never_emits_authorized_eof(self) -> None:
        self.player.file = "/private/other.mkv"
        self.player.onAVStarted()
        self.player.onPlayBackEnded()
        self.assertEqual(self.sent, [])

    def test_manual_replacement_revokes_old_identity(self) -> None:
        self.player.onAVStarted()
        self.player.file = "/private/other.mkv"
        self.player.onAVStarted()
        self.player.onPlayBackEnded()
        self.assertEqual(
            [event["event"] for event in self.sent], ["started", "replaced"]
        )

    def test_stop_and_pause_are_separate_from_natural_end(self) -> None:
        self.player.onAVStarted()
        self.player.onPlayBackPaused()
        self.player.onPlayBackStopped()
        self.player.onPlayBackEnded()
        self.assertEqual(
            [event["event"] for event in self.sent], ["started", "paused", "stopped"]
        )

    def test_zero_speed_preserves_pause_resume_contract(self) -> None:
        self.player.onAVStarted()
        self.player.onPlayBackSpeedChanged(0)
        self.player.onPlayBackResumed()
        self.player.onPlayBackEnded()
        self.assertEqual(
            [event["event"] for event in self.sent],
            ["started", "paused", "resumed", "ended"],
        )

    def test_delivery_uses_existing_same_host_listener_and_private_token(self) -> None:
        (self.config / "token").write_text("test-only-private-token")
        self.player.onAVStarted()
        with patch.object(self.module.http.client, "HTTPConnection") as connection:
            connection.return_value.getresponse.return_value.status = 200
            delivery = self.module.Delivery(self.config, logging.getLogger(__name__))
            delivery.send(self.sent[0])
            delivery.close()
            connection.assert_called_once_with("172.20.0.1", 8787, timeout=3)
            request = connection.return_value.request.call_args
            self.assertEqual(request.args, ("POST", "/kodi/fireplace"))
            self.assertEqual(json.loads(request.kwargs["body"])["event"], "started")
            self.assertEqual(
                request.kwargs["headers"]["X-HA-Host-Token"], "test-only-private-token"
            )
            self.assertFalse(delivery.worker.is_alive())

    def test_duplicate_av_start_with_refined_duration_is_still_the_same_file(
        self,
    ) -> None:
        self.player.onAVStarted()
        self.player.duration = 3154.06725
# Copyright (C) 2026 alex-mextner
"""Cancel a pending Kodi unit start through the existing projector-off route."""

from __future__ import annotations

import ast
import os
import subprocess
import types
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[2]
BRIDGE = Path(
    os.environ.get(
        "KODI_STARTUP_TEST_BRIDGE", str(ROOT / "scripts/host/ha-host-actions.py")
    )
)


def load_stop_functions() -> types.ModuleType:
    """Exercise exact source functions, including an explicit rollout overlay."""
    tree = ast.parse(BRIDGE.read_text(), filename=str(BRIDGE))
    required = {"kodi_running", "stop_kodi", "projector_off"}
    selected = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name in required | {"_kodi_active_state"}
    ]
    if not required.issubset({node.name for node in selected}):
        message = "bridge stop functions missing"
        raise AssertionError(message)
    module = types.ModuleType("startup_cancellation_bridge")
    module.Any = Any
    module.KODI_UNIT = "kodi.service"
    code = compile(ast.Module(body=selected, type_ignores=[]), str(BRIDGE), "exec")
    exec(code, module.__dict__)  # noqa: S102 - execute only exact selected source functions
    helper_path = BRIDGE.with_name("ha_host_fireplace.py")
    if helper_path.exists():
        module._fireplace_http = load_stop_helpers(helper_path)
    return module


def load_stop_helpers(helper_path: Path) -> types.ModuleType:
    """Load the actual shutdown helper and endpoint delegation without host actors."""
    helper = types.ModuleType("startup_cancellation_helpers")
    tree = ast.parse(helper_path.read_text(), filename=str(helper_path))
    nodes = [
        node
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and node.name in {"stop_kodi", "_kodi_active_state"}
    ]
    endpoint = next(
        (
            node
            for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "FireplaceEndpoints"
        ),
        None,
    )
    if endpoint is not None:
        nodes.extend(
            method
            for method in endpoint.body
            if isinstance(method, ast.FunctionDef) and method.name == "stop"
        )
    code = compile(ast.Module(body=nodes, type_ignores=[]), str(helper_path), "exec")
    exec(code, helper.__dict__)  # noqa: S102 - exact selected source functions
    return helper


class UnitFixture:
    """Represent systemd phase transitions without executing host commands."""

    def __init__(self, state: str) -> None:
        self.state = state
        self.calls = []
        self.stop_result = 0
        self.after_stop = "inactive"
        self.show_result = 0
        self.before_show = None

    def run(self, argv: list[str], *, timeout: int) -> subprocess.CompletedProcess[str]:
        self.calls.append((argv, timeout))
        if argv == ["systemctl", "is-active", "--quiet", "kodi.service"]:
            result = 0 if self.state in {"active", "reloading"} else 3
            return subprocess.CompletedProcess(argv, result, "", "")
        if argv == [
            "systemctl",
            "show",
            "kodi.service",
            "--property=ActiveState",
            "--value",
        ]:
            if self.before_show is not None:
                self.state, self.before_show = self.before_show, None
            return subprocess.CompletedProcess(
                argv, self.show_result, self.state + "\n", ""
            )
        if argv == ["sudo", "-n", "systemctl", "stop", "kodi.service"]:
            self.state = self.after_stop
            return subprocess.CompletedProcess(argv, self.stop_result, "", "")
        message = "unexpected host command"
        raise AssertionError(message)

    def quit(self) -> dict[str, bool]:
        self.state = "inactive"
        return {"ok": True}


class StartupCancellationTests(unittest.TestCase):
376:        "Authorization",
680:        # loss must never authorize a later backspace against pre-existing text.
931:            "Authorization",
2252:kodi_fireplace = _fireplace_endpoints.command
2314:_route_response = _fireplace_http.RouteResponse(
        try:
            if route_key in self.body_routes:
                result = route(handler.read_json_body())
            elif route_key in self.query_routes:
                result = route(urllib.parse.parse_qs(query))
            else:
                result = route()
            if route_key == ("GET", "/kodi/youtube/manifest"):
                handler.send_response(200)
                handler.send_header("Content-Type", "application/dash+xml")
                handler.send_header("Content-Length", str(len(result)))
                handler.send_header("Cache-Control", "no-store")
                handler.end_headers()
                handler.wfile.write(result)
            else:
                handler.send_json(200, {"ok": True, **result})
        except ManifestError as exc:
            handler.send_json(404, {"ok": False, "error": str(exc)})
            return 404, type(exc).__name__
        except FireplaceError as exc:
            handler.send_json(
                503, {**self.fireplace.failure_status(), "ok": False, "error": str(exc)}
            )
            return 503, type(exc).__name__
        return 200, None


def _kodi_active_state(run: Callable[..., Any], unit: str) -> str:
    """Read the unit phase before cancelling an unfinished start."""
    proc = run(
        ["systemctl", "show", unit, "--property=ActiveState", "--value"],
        timeout=3,
    )
    state = proc.stdout.strip()
    if proc.returncode != 0 or not state:
        error_message = "Kodi unit state could not be read"
        raise RuntimeError(error_message)
    return state


def stop_kodi(
    run: Callable[..., Any],
    running: Callable[[], bool],
    quit_rpc: Callable[[], dict[str, Any]],
    unit: str,
) -> dict[str, Any]:
    """Request graceful shutdown before the bounded unit-stop fallback."""
    if not running():
        state = _kodi_active_state(run, unit)
        if state == "activating":
            stop = run(["sudo", "-n", "systemctl", "stop", unit], timeout=20)
            return {
                "kodi": (
                    "stopped"
                    if _kodi_active_state(run, unit) in {"inactive", "failed"}
                    else "stop_requested"
                ),
                "method": "systemctl_stop",
                "jsonrpc": None,
                "systemctl_returncode": stop.returncode,
            }
        if state not in {"active", "reloading"}:
            return {"kodi": "not_running"}

    rpc_result = quit_rpc()
    # Kodi needs a few seconds to shut down on this board; killing the unit mid-shutdown
    # also
    # kills its virtual X server and Kodi then dies with an X IO error (unit left
    # "failed").
    deadline = time.monotonic() + 8
    while running() and time.monotonic() < deadline:
        time.sleep(0.5)
    if not running():
        return {"kodi": "stopped", "method": "jsonrpc", "jsonrpc": rpc_result}

    stop = run(["sudo", "-n", "systemctl", "stop", unit], timeout=20)
# Copyright (C) 2026 alex-mextner
"""
Verified fireplace playback with durable, narrowly owned repeat cleanup.

No caller-controlled paths or RPC methods cross the HTTP boundary. The observer
only exists while a receipt remains. It never touches an active audio player.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
import tempfile
import threading
import time
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any
from uuid import uuid4

if TYPE_CHECKING:
    from collections.abc import Callable

MEDIA_PATH = Path("/home/ultra/KodiLibrary/Ambience/fireplace-fastily-1080p.webm")
MEDIA_SHA256 = "248cc597abdf1e53e3d55ab998e1aadfff3c96f7c48ca2ce30362b74d5959267"
MODES = {"off", "one", "all"}
ABSENCE_GRACE_SECONDS = 2.0
OBSERVATION_MAX_AGE_SECONDS = 5.0
STARTUP_ERROR_CODES = frozenset(
    {
        "asset_unverified",
        "cancelled",
        "content_changed",
        "deadline",
        "invalid_item_state",
        "invalid_player_state",
        "invalid_repeat_state",
        "invalid_speed_state",
        "listener_probe_busy",
        "listener_unavailable",
        "loop_unconfirmed",
        "owner_unreadable",
        "previous_owner_pending",
        "rpc_rejected",
        "rpc_transport_unconfirmed",
        "rpc_unavailable",
        "start_unconfirmed",
        "stop_unconfirmed",
        "stopped",
        "video_properties_unavailable",
    }
)


class FireplaceError(Exception):
    """A safe error code; never include Kodi response bodies or other filenames."""


class RpcNotDispatchedError(FireplaceError):
    """The local deadline/closing guard rejected a call before dispatch."""


class RpcTransportError(FireplaceError):
    """A dispatched RPC has no reliable transport acknowledgement."""


def atomic_json(path: Path, value: object) -> None:
    """Durably replace a private JSON record, including its directory entry."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor, temporary = tempfile.mkstemp(prefix=".fireplace-", dir=path.parent)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "w") as stream:
            json.dump(value, stream, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        Path(temporary).replace(path)
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
    finally:
        if Path(temporary).exists():
            Path(temporary).unlink()


class OwnedPlayback:
    """Maintain a durable repeat lease for one precisely identified video."""

    # Preserve the established dependency-injected constructor API.
    def __init__(  # noqa: PLR0913
        self,
        rpc: Callable[[str, dict[str, Any], float], Any],
        receipt_path: Path,
        *,
        media_path: Path | str = MEDIA_PATH,
        expected_sha256: str = MEDIA_SHA256,
        auto_monitor: bool = True,
        operation_timeout: float = 8.0,
        startup_timeout: float | None = None,
        poll_interval: float = 0.05,
        asset_check: Callable[[], None] | None = None,
        repeat_mode: str = "one",
        before_repeat_migration: Callable[[float], None] | None = None,
    ) -> None:
scripts/host/ha_host_fireplace.py:43:class FireplaceEndpoints:
scripts/host/ha_host_fireplace.py:214:            return self._native_event(payload)
scripts/host/ha_host_fireplace.py:218:    def _native_event(self, payload: dict[str, Any]) -> dict[str, Any]:
scripts/host/ha_host_fireplace.py:315:        fireplace: FireplaceEndpoints,
scripts/host/ha-host-actions.py:2249:_fireplace_endpoints = _fireplace_http.FireplaceEndpoints(

codex
The diff moves the event branch into a helper without changing its logic. I’ve traced validation and controller locking; I’m now comparing the old and new paths with malformed fields, injection strings, timestamp boundaries, and concurrent calls.
exec
/bin/bash -lc "rg -n 'hmac|compare_digest|read_json_body|class .*Handler|def handle_|def do_|X-HA-Host-Token|kodi_fireplace' scripts/host/ha-host-actions.py; rg -n 'invalid.*event|malformed|event.*invalid|controller.*creat|validate_event' tests/kodi_fireplace/test_*.py; rg -n 'FireplaceEvents|class FireplaceController' scripts/host/ha_kodi_fireplace*.py; sed -n '2290,2350p' scripts/host/ha-host-actions.py; rg -n 'class .*Handler|read_json_body|compare_digest|def do_POST|def handle_' scripts/host/ha_host_http.py scripts/host/ha_host_routes.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 exited 2 in 0ms:
8:import hmac
405:    return hmac.digest(
591:        or not hmac.compare_digest(previous[0], _kodi_text_fingerprint(before))
2252:kodi_fireplace = _fireplace_endpoints.command
2253:kodi_fireplace_status = _fireplace_endpoints.status
2258:    ("GET", "/kodi/fireplace"): kodi_fireplace_status,
2259:    ("POST", "/kodi/fireplace"): kodi_fireplace,
tests/kodi_fireplace/test_youtube_resolver.py:356:    def test_cleanup_skips_malformed_selection(self) -> None:
tests/kodi_fireplace/test_youtube_resolver.py:417:    def test_cleanup_rechecks_malformed_selection_before_removal(self) -> None:
tests/kodi_fireplace/test_phone_cast_prepare.py:114:    def test_malformed_selection_skips_all_deletion(self) -> None:
tests/kodi_fireplace/test_youtube_adapter.py:161:    def test_malformed_uuid_and_extra_query_are_rejected(self) -> None:
tests/kodi_fireplace/test_user_selected_catalog.py:76:    def test_malformed_or_disabled_owner_choice_does_not_grant_admission(self) -> None:
tests/kodi_fireplace/test_phone_cast_host.py:291:    def test_malformed_open_shapes_are_rejected_without_actor_dispatch(self) -> None:
tests/kodi_fireplace/test_phone_native_backend.py:52:    def test_malformed_native_objects_remain_pending_without_losing_ownership(
tests/kodi_fireplace/test_phone_native_backend.py:69:                def malformed(
tests/kodi_fireplace/test_phone_native_backend.py:78:                with patch.object(fixture.host, "rpc", side_effect=malformed):
tests/kodi_fireplace/test_native_events_addon.py:208:    def test_absent_expired_malformed_or_oversized_probe_never_announces(self) -> None:
tests/kodi_fireplace/test_phone_cast.py:193:    def test_malformed_journal_fails_closed(self) -> None:
tests/kodi_fireplace/test_listener_readiness.py:198:    def test_stale_and_malformed_acknowledgements_never_release_the_barrier(
tests/kodi_fireplace/test_rotation_stop_boundaries.py:105:    def test_malformed_post_stop_players_never_confirm_cleanup(self) -> None:
tests/kodi_fireplace/test_rotation_stop_boundaries.py:107:        for index, malformed in enumerate((None, {}, False, 0)):
tests/kodi_fireplace/test_rotation_stop_boundaries.py:108:            with self.subTest(response=malformed):
tests/kodi_fireplace/test_rotation_stop_boundaries.py:116:                def malformed_after_stop(
tests/kodi_fireplace/test_rotation_stop_boundaries.py:117:                    method, params, deadline, *, case=(malformed, native)
tests/kodi_fireplace/test_rotation_stop_boundaries.py:120:                    malformed, native = case
tests/kodi_fireplace/test_rotation_stop_boundaries.py:122:                        return malformed
tests/kodi_fireplace/test_rotation_stop_boundaries.py:128:                controller._rpc = malformed_after_stop
tests/kodi_fireplace/test_owned_playback.py:135:        self.controller = self.create()
tests/kodi_fireplace/test_owned_playback.py:580:    def test_controller_creation_starts_recovery_monitor(self) -> None:
scripts/host/ha_kodi_fireplace_rotation.py:275:class RotatingFireplaceController(_events.FireplaceEvents):
scripts/host/ha_kodi_fireplace_events.py:54:class FireplaceEvents:
scripts/host/ha_kodi_fireplace.py:822:class FireplaceController(_rotation.RotatingFireplaceController):
    ("POST", "/network/update"),
    ("POST", "/kodi/text-input"),
    ("POST", "/kodi/keyboard"),
    ("POST", "/kodi/play-path"),
    ("POST", "/kodi/sync-library"),
    ("POST", "/rutracker/login"),
    ("POST", "/network/inventory"),
    ("POST", "/network/scan"),
    ("POST", "/network/pin"),
    ("POST", "/network/unpin"),
    ("POST", "/network/pin-replace"),
    ("POST", "/network/alias"),
    ("POST", "/network/history"),
    ("POST", "/network/stats"),
}
QUERY_ROUTES = {
    ("GET", "/kodi/youtube/manifest"),
    ("GET", "/network/inventory"),
    ("GET", "/network/summary"),
    ("GET", "/network/history"),
    ("GET", "/network/stats"),
}


_route_response = _fireplace_http.RouteResponse(
    BODY_ROUTES, QUERY_ROUTES, _fireplace_endpoints
)


_PHONE = _phone_bridge.install_routes(globals())
Handler = _http.make_handler(globals())


def main() -> None:
    """Serve the existing authenticated routes and flush private audit records."""
    path, started = _start_audit()

    # systemd uses SIGTERM; unwind through the same sanitized completion record.
    def stop_requested(_signum: int, _frame: Any) -> None:
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop_requested)
    server = None
    outcome, error_class = "stopped", None
    try:
        bind = os.environ.get("HA_HOST_ACTIONS_BIND", "172.20.0.1")
        port = int(os.environ.get("HA_HOST_ACTIONS_PORT", "8787"))
        server = ThreadingHTTPServer((bind, port), Handler)
        _fireplace_endpoints.recover(_audit)
        _audit("listener", outcome="ready", log=str(path))
        server.serve_forever()
    except BaseException as exc:
        if isinstance(exc, (KeyboardInterrupt, SystemExit)) and getattr(
            exc, "code", 0
        ) in {None, 0}:
            outcome = "stopped"
        else:
            outcome, error_class = "failed", type(exc).__name__
        raise
    finally:
        _PHONE.close()
rg: scripts/host/ha_host_routes.py: No such file or directory (os error 2)
scripts/host/ha_host_http.py:103:        result = route(handler.read_json_body())
scripts/host/ha_host_http.py:115:    class Handler(BaseHTTPRequestHandler):
scripts/host/ha_host_http.py:129:            return hmac.compare_digest(supplied, self.token)
scripts/host/ha_host_http.py:142:        def read_json_body(self) -> dict[str, Any]:
scripts/host/ha_host_http.py:167:        def handle_route(self) -> None:
scripts/host/ha_host_http.py:226:        def do_POST(self) -> None:

exec
/bin/bash -lc "python3 -B - <<'PY'
import ast
import concurrent.futures
import copy
import importlib.util
import subprocess
import types
from pathlib import Path

root = Path.cwd()
path = root / 'scripts/host/ha_host_fireplace.py'
before = subprocess.check_output(['git', 'show', ':scripts/host/ha_host_fireplace.py'], text=True)
after = path.read_text()
spec = importlib.util.spec_from_file_location('review_fireplace_events', root / 'scripts/host/ha_kodi_fireplace_events.py')
events = importlib.util.module_from_spec(spec)
spec.loader.exec_module(events)
events.time = types.SimpleNamespace(time=lambda: 1000.0)

class InvalidInput(Exception):
    pass

def load(source):
    cls = next(n for n in ast.parse(source).body if isinstance(n, ast.ClassDef) and n.name == 'FireplaceEndpoints')
    cls.body = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in {'command', '_native_event'}]
    namespace = {'Any': object, '_fireplace_module': types.SimpleNamespace(FireplaceController=events.FireplaceEvents)}
    exec(compile(ast.Module(body=[cls], type_ignores=[]), str(path), 'exec'), namespace)
    return namespace['FireplaceEndpoints']

old, new = load(before), load(after)
base = {'action': 'event', 'event': 'started', 'event_id': 'evt-1', 'attempt_id': 'attempt-1', 'file_hash': 'a' * 64, 'occurred_at': 1000.0, 'duration_seconds': 30.0}
cases = [base, None, [], {}, {'action': None}, {'action': ['event']}, {'action': 'event'}]
for kind in events.NATIVE_EVENTS:
    cases.append({**base, 'event': kind})
for key in base:
    if key "'!= '"'action':
        missing = dict(base)
        del missing[key]
        cases.append(missing)
        for value in [None, True, False, [], {}, '', '../etc/passwd', 'http://127.0.0.1:8123/api', 'x;touch /tmp/pwn', '\\nAuthorization: evil', 'x' * 97, 0, -1, float('nan'), float('inf')]:
            cases.append({**base, key: value})
for extra in ['url', 'path', 'method', '__proto__', 'token', 'request_id']:
    cases.append({**base, extra: 'http://169.254.169.254/latest/meta-data/'})
for stamp in [879.999, 880, 1005, 1005.001]:
    cases.append({**base, 'occurred_at': stamp})


def exercise(cls, payload):
    endpoint = cls()
    endpoint.invalid_input = InvalidInput
    calls = []
    endpoint.controller = lambda: (calls.append('controller') or types.SimpleNamespace(native_event=lambda e: (calls.append(dict(e)) or {'accepted': True})))
    unchanged = copy.deepcopy(payload)
    try:
        result = ('ok', endpoint.command(payload))
    except Exception as error:
        result = ('error', type(error).__name__, str(error), type(error.__cause__).__name__)
    assert repr(payload) == repr(unchanged), 'input mutated'
    if result[0] == 'ok':
        assert calls[0] == 'controller' and 'action' not in calls[1]
        assert len(calls) == 2
    else:
        assert calls == [], (result, calls)
    return result, calls

for index, case in enumerate(cases):
    assert exercise(old, case) == exercise(new, case), index
with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
    results = list(pool.map(lambda p: (exercise(old, p), exercise(new, p)), cases * 3))
assert all(a == b for a, b in results)
print(f'PASS: {len(cases)} adversarial before/after cases; {len(results)} concurrent comparisons; no controller calls for rejected events; input preserved; action stripped; identical returns and exception causes.')
PY
sed -n '115,230p' scripts/host/ha_host_http.py
rg -n 'invalid_fireplace_event|action.*event|_controller' tests/kodi_fireplace/test_runtime_review.py tests/kodi_fireplace/test_review_closeout.py tests/kodi_fireplace/test_owned_playback.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-fireplace-20261206
 succeeded in 0ms:
PASS: 122 adversarial before/after cases; 366 concurrent comparisons; no controller calls for rejected events; input preserved; action stripped; identical returns and exception causes.
    class Handler(BaseHTTPRequestHandler):
        """Serve the existing authenticated routes with sanitized audit records."""

        token = host["read_secret"](host["TOKEN_FILE"])

        def log_message(self, fmt: str, *args: Any) -> None:
            """Log the safe established request fields, even for malformed HTTP."""
            _log_request(self, fmt, args)

        def authorized(self) -> bool:
            """Compare the supplied host token with the configured credential."""
            supplied = self.headers.get("X-HA-Host-Token", "")
            if not self.token:
                return False
            return hmac.compare_digest(supplied, self.token)

        def send_json(self, status: int, payload: dict[str, Any]) -> None:
            """Write the unchanged UTF-8 JSON envelope."""
            body = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode(
                "utf-8"
            )
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def read_json_body(self) -> dict[str, Any]:
            """Decode the existing optional object and preserve its error contract."""
            length = int(self.headers.get("Content-Length", "0") or "0")
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            if not raw:
                return {}
            parsed = json.loads(raw.decode("utf-8"))
            if not isinstance(parsed, dict):
                error_message = "JSON body must be an object"
                # Existing wire contract reports this ValueError as HTTP 500.
                raise ValueError(error_message)  # noqa: TRY004
            return parsed

        def read_cast_body(self) -> dict[str, Any]:
            """Read the bounded phone-only body contract."""
            return _read_cast_body(self, host["CastRejected"])

        def dispatch(
            self, route_key: tuple[str, str], route: Any, query: str
        ) -> tuple[int, str | None]:
            """Dispatch through the established or bounded phone response path."""
            return _dispatch(self, host, route_key, route, query)

        def handle_route(self) -> None:
            """Authorize, dispatch and audit with the established error statuses."""
            started = time.monotonic()
            url = urllib.parse.urlsplit(self.path)
            route_key = (self.command, url.path)
            route = host["ROUTES"].get(route_key)
            label = url.path if route is not None else "unknown"
            status, error_class = 500, None
            try:
                if route is None:
                    status = 404
                    self.send_json(status, {"ok": False, "error": "not_found"})
                    return
                if not self.authorized():
                    status = 403
                    self.send_json(status, {"ok": False, "error": "forbidden"})
                    return
                status = 200
                status, error_class = self.dispatch(route_key, route, url.query)
            except host.get("CastRejected", ()) as exc:
                status, error_class = 409, type(exc).__name__
                self.send_json(status, {"ok": False, "protocol": 1, "error": str(exc)})
            except host["ManifestError"] as exc:
                status, error_class = 404, type(exc).__name__
                self.send_json(status, {"ok": False, "error": str(exc)})
            except host["FireplaceError"] as exc:
                status, error_class = 503, type(exc).__name__
                endpoints = host.get("_fireplace_endpoints")
                proof = (
                    endpoints.failure_status()
                    if endpoints is not None
                    else {"state": "error"}
                )
                self.send_json(status, {**proof, "ok": False, "error": str(exc)})
            except host["KeyboardFailure"] as exc:
                status = 422 if exc.code == "invalid_input" else 409
                error_class = type(exc).__name__
                self.send_json(status, {"ok": False, "error": exc.code})
            except host["InvalidInput"] as exc:
                status, error_class = 400, type(exc).__name__
                self.send_json(status, {"ok": False, "error": str(exc)})
            except Exception as exc:  # noqa: BLE001 - sanitize new phone failures; retain legacy envelope.
                error_class = type(exc).__name__
                status, payload = _unexpected_payload(url.path, exc)
                self.send_json(status, payload)
            finally:
                host["_audit"](
                    "request",
                    route=label,
                    method=self.command,
                    status=status,
                    error_class=error_class,
                    elapsed_ms=round((time.monotonic() - started) * 1000),
                )

        def do_GET(self) -> None:
            """Dispatch the existing GET routes."""
            self.handle_route()

        def do_POST(self) -> None:
            """Dispatch the existing POST routes."""
            self.handle_route()

    return Handler
tests/kodi_fireplace/test_owned_playback.py:580:    def test_controller_creation_starts_recovery_monitor(self) -> None:
tests/kodi_fireplace/test_review_closeout.py:65:        endpoint._controller = controller
tests/kodi_fireplace/test_runtime_review.py:49:        value._controller = controller

codex
No actionable findings in the supplied diff.

Checked with 122 adversarial before/after cases and 366 concurrent comparisons using the production validator:

- **Malformed inputs:** missing/extra fields, wrong types, nonfinite numbers, stale/future timestamps, and invalid identifiers produced identical errors; rejected events never constructed a controller.
- **Injection, traversal, and SSRF:** URL/path/RPC fields and malicious identifier strings were rejected. The helper adds no filesystem, network, deserialization, or secret-handling operations.
- **Authentication:** traced the HTTP route; token authorization still occurs before body dispatch, so the extraction introduces no bypass.
- **Behavior and concurrency:** valid events retained identical results, payloads remained unchanged, and `action` was stripped before forwarding. The helper introduces no shared state; existing controller and native-event locks remain unchanged.

Verification used in-memory comparisons with controller dispatch instrumented; live HA/Kodi playback was not exercised.
tokens used
48,844
