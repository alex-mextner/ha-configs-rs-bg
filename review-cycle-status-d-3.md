## Sol [ux] [ok]

`/home/ultra/.local/bin/codex exec -s read-only -C /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206 --ephemeral -m gpt-6.1-sol -c model_reasoning_effort="high" -`

No actionable findings in the supplied diff.

Checked these concrete failure modes:

- **Cancellation during hashing, resolution, and fallback dispatch:** cancellation still propagates before failed footage is consumed; pause and stop regression tests passed.
- **Failed aliases and reordered local fallbacks:** alternate uploads remain available before dispatch; dispatched footage is skipped, and attempted footage is excluded from the second pass.
- **Expired deadlines and stalled playback:** both passes retain the original deadline; the final eligible candidate retains its remaining progress allowance.
- **Mixed preparation timeouts and playback failures:** accumulated flags preserve the distinction between `source_resolution_timeout` and `sources_unavailable`; success still requires confirmed progress.
- **Weighted-order regressions:** favorite weights, show counts, history ties, and persisted cycles retain their previous behavior.

Evidence: **38 regression tests passed**. An in-memory comparison of the actual old and new methods produced matching results and side-effect traces across **10,000 generated scenarios**, including empty candidates, aliases, cancellation, invalid targets, and dispatch failures.

stderr:
OpenAI Codex v0.163.0
--------
workdir: /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
model: gpt-6.1-sol
provider: openai
approval: on-request
sandbox: read-only
reasoning effort: high
reasoning summaries: none
session id: 01a24cda-fb32-7fc1-8c58-23b50454b558
--------
user
Review this uncommitted git diff for bugs, regressions, security issues, and missing tests. Before concluding the diff is fine, actively try to find a way it is WRONG: walk through concrete failure scenarios (edge cases, concurrent access, malformed or adversarial input, a caller/integration point you haven't traced) and genuinely attempt to break the change, rather than skimming it for obviously bad code. Only report 'no issues' after you have tried specific scenarios and failed to break it — a skim is not a review.

Every verdict must show that work, not just an opinion:
- A FINDING must cite file:line and describe a concrete failure scenario — the input or state that triggers it and what goes wrong.
- A CLEAN verdict (no findings) must explicitly state which specific failure modes you checked and why each is ruled out, e.g. 'checked: race condition on concurrent writes to X — none found, guarded by a lock at Y; checked: injection via the user-supplied Z — sanitized before use at W'. A bare 'looks good' or 'no issues found' with no such statement is not an acceptable answer.

Return only actionable findings (or the clean-verdict statement above). Do not edit files.

Additional focus selected for this diff:
- Focus specifically on CORRECTNESS: logic bugs, regressions, edge cases, null/undefined handling, async/await and race conditions, off-by-one errors, and incorrect control flow. Skip style and naming.

Focus on INFORMATION DESIGN and USER EXPERIENCE, including backend contracts that drive visible UI, CLI output, notifications, validation and progress. Require actor, concrete action, named object and meaningful outcome; keep before/after values and dependency direction when needed. Bad: 'Made 2 updates' and 'linked a task'. Good: 'Linked 2 tasks' and 'Linked task TS-42: Make everything good' with a real task link. Mixed groups must name the actual action families. Distinguish success, partial success, failure, pending and unknown; an attempted operation is not completed. Preserve legacy/deleted/private-object meaning without leaking permission-protected names, exposing UUIDs or inventing links. Prefer recognition over recall, useful hierarchy and progressive disclosure that retains the summary. Check keyboard/disclosure semantics, link purpose, screen-reader labels, mobile reflow and accessible full titles without hover. Name the affected scenario, evidence, user impact and a concrete better result; skip subjective cosmetic nits. Do not claim screenshot or live UX verification without actual visual evidence.

Use high reasoning effort.

```diff
diff --git a/scripts/host/ha_kodi_fireplace_rotation.py b/scripts/host/ha_kodi_fireplace_rotation.py
index 5247b22..3d38d20 100644
--- a/scripts/host/ha_kodi_fireplace_rotation.py
+++ b/scripts/host/ha_kodi_fireplace_rotation.py
@@ -113,6 +113,15 @@ def catalog(
     return result
 
 
+class _CandidateAttempts:
+    """Retain attempted and dispatched footage across the two launch passes."""
+
+    def __init__(self) -> None:
+        """Start with no footage prepared or dispatched for this request."""
+        self.dispatched: set[str] = set()
+        self.attempted: set[str] = set()
+
+
 class SourceUnavailableError(Exception):
     """Preparation failed without sending a playback command."""
 
@@ -1067,6 +1076,31 @@ class RotatingFireplaceController(_events.FireplaceEvents):
         favorite = self._policy.preferences.get(content, default) == "favorite"
         return 2.0 if favorite else 1.0
 
+    def _draw_cycle(self, contents: list[str]) -> list[str]:
+        """Draw the shared weighted order without reordering its result."""
+        rows = [{"content_id": content} for content in contents]
+        if self._shuffle is not None:
+            self._shuffle(rows)
+        # History only breaks exactly equal ES keys. Never sort the weighted
+        # result: doing so would erase the shared rarely-shown preference.
+        rows.sort(
+            key=lambda row: (
+                row["content_id"] in self._policy.history,
+                self._policy.history.get(row["content_id"], 0),
+            )
+        )
+        options = {"draw": self._draw} if self._draw is not None else {}
+        ranked = _ambient.weighted_order(
+            rows,
+            self._policy.shows,
+            identity=lambda row: row["content_id"],
+            multipliers={
+                content: self._content_multiplier(content) for content in contents
+            },
+            **options,
+        )
+        return [row["content_id"] for row in ranked]
+
     def _cycle_candidates(
         self, *, new_cycle: bool, excluded: set[str] | None = None
     ) -> list[dict[str, Any]]:
@@ -1079,28 +1113,7 @@ class RotatingFireplaceController(_events.FireplaceEvents):
             return []
         remaining = [content for content in self._policy.cycle if content in groups]
         if new_cycle or not remaining:
-            rows = [{"content_id": content} for content in groups]
-            if self._shuffle is not None:
-                self._shuffle(rows)
-            # History only breaks exactly equal ES keys. Never sort the weighted
-            # result: doing so would erase the shared rarely-shown preference.
-            rows.sort(
-                key=lambda row: (
-                    row["content_id"] in self._policy.history,
-                    self._policy.history.get(row["content_id"], 0),
-                )
-            )
-            options = {"draw": self._draw} if self._draw is not None else {}
-            ranked = _ambient.weighted_order(
-                rows,
-                self._policy.shows,
-                identity=lambda row: row["content_id"],
-                multipliers={
-                    content: self._content_multiplier(content) for content in groups
-                },
-                **options,
-            )
-            remaining = [row["content_id"] for row in ranked]
+            remaining = self._draw_cycle(list(groups))
         self._check_cancelled()
         if remaining != self._policy.cycle:
             self._policy.replace_cycle(remaining)
@@ -1464,6 +1477,73 @@ class RotatingFireplaceController(_events.FireplaceEvents):
             return local, None
         return source, None
 
+    def _prepare_candidate(
+        self,
+        source: dict[str, Any],
+        request: dict[str, Any],
+        deadline: float,
+        resolve_until: float | None,
+        remaining: list[dict[str, Any]],
+    ) -> tuple[dict[str, Any] | None, bool]:
+        """Prepare one alias, preserving its queue position when intent changes."""
+        try:
+            self._prepare(source, request, deadline, resolve_until=resolve_until)
+            return self._open_owned(deadline), False
+        except SourceUnavailable as error:
+            # A pause or seek may cancel the actual local digest or resolver.
+            # That is not evidence that this recording failed.
+            self._check_cancelled()
+            resolution_timed_out = isinstance(error, SourceResolutionTimeoutError)
+            self._cancel_attempt()
+            if not any(
+                item["content_id"] == source["content_id"] for item in remaining
+            ):
+                self._policy.consume(source["content_id"])
+            return None, resolution_timed_out
+
+    def _run_candidate_pass(
+        self,
+        candidates: list[dict[str, Any]],
+        request: dict[str, Any],
+        starting: dict[str, Any],
+        deadline: float,
+        attempts: _CandidateAttempts,
+    ) -> tuple[dict[str, Any] | None, bool, bool]:
+        """Try one finite candidate list within the original launch deadline."""
+        resolution_timed_out = opened_source = False
+        for index in range(len(candidates)):
+            source = candidates[index]
+            self._check_cancelled()
+            if time.monotonic() >= deadline:
+                break
+            if source["content_id"] in attempts.dispatched or not self._policy.eligible(
+                source, cooldown=self._automatic_epoch is not None
+            ):
+                continue
+            source, resolve_until = self._preparation_slot(
+                candidates, index, attempts.dispatched, deadline
+            )
+            attempts.attempted.add(source["content_id"])
+            opened, timed_out = self._prepare_candidate(
+                source, request, deadline, resolve_until, candidates[index + 1 :]
+            )
+            resolution_timed_out |= timed_out
+            if opened is None:
+                continue
+            opened_source = True
+            attempts.dispatched.add(source["content_id"])
+            value = self._await_progress(
+                opened,
+                deadline,
+                final=not self._has_remaining_candidate(
+                    candidates[index + 1 :], attempts.dispatched
+                ),
+            )
+            if value is not None:
+                return value, resolution_timed_out, opened_source
+            self._publish(starting)
+        return None, resolution_timed_out, opened_source
+
     def _run_candidates(
         self,
         candidates: list[dict[str, Any]],
@@ -1472,62 +1552,27 @@ class RotatingFireplaceController(_events.FireplaceEvents):
         deadline: float,
     ) -> dict[str, Any]:
         resolution_timed_out = opened_source = False
-        dispatched_content, attempted_content = set(), set()
+        attempts = _CandidateAttempts()
         candidates = list(candidates)
         # One exhausted remainder may lead to one fresh full draw. Both passes
         # retain the original deadline and never retry attempted footage.
         for cycle_pass in range(2):
-            for index in range(len(candidates)):
-                source = candidates[index]
-                self._check_cancelled()
-                if time.monotonic() >= deadline:
-                    break
-                if source[
-                    "content_id"
-                ] in dispatched_content or not self._policy.eligible(
-                    source, cooldown=self._automatic_epoch is not None
-                ):
-                    continue
-                source, resolve_until = self._preparation_slot(
-                    candidates, index, dispatched_content, deadline
-                )
-                attempted_content.add(source["content_id"])
-                try:
-                    self._prepare(
-                        source, request, deadline, resolve_until=resolve_until
-                    )
-                    opened = self._open_owned(deadline)
-                except SourceUnavailable as error:
-                    # A pause or seek may cancel the actual local digest or
-                    # resolver. That is not evidence that this recording failed.
-                    self._check_cancelled()
-                    resolution_timed_out |= isinstance(
-                        error, SourceResolutionTimeoutError
-                    )
-                    self._cancel_attempt()
-                    if not any(
-                        item["content_id"] == source["content_id"]
-                        for item in candidates[index + 1 :]
-                    ):
-                        self._policy.consume(source["content_id"])
-                    continue
-                opened_source = True
-                dispatched_content.add(source["content_id"])
-                value = self._await_progress(
-                    opened,
-                    deadline,
-                    final=not self._has_remaining_candidate(
-                        candidates[index + 1 :], dispatched_content
-                    ),
-                )
-                if value is not None:
-                    return value
-                self._publish(starting)
+            value, timed_out, opened = self._run_candidate_pass(
+                candidates,
+                request,
+                starting,
+                deadline,
+                attempts,
+            )
+            resolution_timed_out |= timed_out
+            opened_source |= opened
+            if value is not None:
+                return value
             self._check_cancelled()
             if cycle_pass or time.monotonic() >= deadline:
                 break
             candidates = self._cycle_candidates(
-                new_cycle=False, excluded=attempted_content
+                new_cycle=False, excluded=attempts.attempted
             )
             if not candidates:
                 break

```
warning: Codex could not find bubblewrap on PATH. Install bubblewrap with your OS package manager. See the sandbox prerequisites: https://developers.openai.com/codex/concepts/sandboxing#prerequisites. Codex will use the bundled bubblewrap in the meantime.
2026-12-06T19:35:50.281607Z ERROR rmcp::transport::worker: worker quit with fatal: Transport channel closed, when AuthRequired(AuthRequiredError { www_authenticate_header: "Bearer realm=\"OAuth\", resource_metadata=\"https://mcp.notion.com/.well-known/oauth-protected-resource/mcp\", scope=\"default\"" })
2026-12-06T19:35:50.441551Z ERROR rmcp::transport::worker: worker quit with fatal: Transport channel closed, when AuthRequired(AuthRequiredError { www_authenticate_header: "Bearer error=\"invalid_token\", error_description=\"No authorization provided\", resource_metadata=\"https://mcp.neon.tech/.well-known/oauth-protected-resource/mcp\"" })
codex
I’ll trace the extracted helpers and their callers, then check failure, cancellation, alias fallback, and second-pass behavior. I’m using the adversarial-verification and review skills; I won’t edit files.
exec
/bin/bash -lc 'pwd && git status --short && git diff --stat && cat /home/ultra/.codex/skills/adversarial-verification/SKILL.md /home/ultra/.agents/skills/review/SKILL.md /home/ultra/.codex/skills/delegate-work-to-subagents/SKILL.md' in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 0ms:
/home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
M  .github/workflows/discover-fireplace-media.yml
M  .github/workflows/kodi-phone-artifact.yml
A  docs/ambient-media-selection.md
M  docs/fireplace-discovery.md
M  docs/living-room-fireplace.md
A  packages/ambient_media.yaml
M  packages/living_room_fireplace.yaml
M  scripts/ci/discover_fireplace_media.py
M  scripts/ci/phone_runtime_artifact.py
A  scripts/ha/morskie_svinki_na_proektore.json
A  scripts/host/guinea_pig_discover.py
M  scripts/host/ha-host-actions.py
A  scripts/host/ha_host_ambient_media.py
M  scripts/host/ha_host_bundle.py
M  scripts/host/ha_host_fireplace.py
M  scripts/host/ha_host_http.py
M  scripts/host/ha_kodi_fireplace_events.py
M  scripts/host/ha_kodi_fireplace_policy.py
MM scripts/host/ha_kodi_fireplace_rotation.py
M  tests/ekf_appliances/test_host_publication_contract.py
A  tests/fireplace_media/fixtures/guinea-pig-playback-before.json
M  tests/fireplace_media/test_discover_fireplace_media.py
A  tests/fireplace_media/test_shared_discovery.py
A  tests/kodi_fireplace/test_ambient_order.py
A  tests/kodi_fireplace/test_fresh_status.py
M  tests/kodi_fireplace/test_phone_native_boundaries.py
M  tests/kodi_fireplace/test_user_selected_catalog.py
A  tests/kodi_fireplace/test_weighted_cycle.py
A  tests/kodi_fireplace_ha/test_fresh_status_rest.py
A  tests/kodi_fireplace_ha/test_guinea_pig_playback.py
 scripts/host/ha_kodi_fireplace_rotation.py | 185 ++++++++++++++++++-----------
 1 file changed, 115 insertions(+), 70 deletions(-)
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

2026-12-06T19:36:09.457517Z ERROR codex_core::tools::router: error=collab spawn failed: Fatal error: failed to load model context for thread 01a24cda-fb32-7fc1-8c58-23b50454b558: invalid thread-store request: no rollout found for thread id 01a24cda-fb32-7fc1-8c58-23b50454b558
exec
/bin/bash -lc "git diff -- scripts/host/ha_kodi_fireplace_rotation.py && sed -n '1,240p' scripts/host/ha_kodi_fireplace_rotation.py && sed -n '980,1180p' scripts/host/ha_kodi_fireplace_rotation.py && sed -n '1250,1625p' scripts/host/ha_kodi_fireplace_rotation.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 0ms:
diff --git a/scripts/host/ha_kodi_fireplace_rotation.py b/scripts/host/ha_kodi_fireplace_rotation.py
index 5247b22..3d38d20 100644
--- a/scripts/host/ha_kodi_fireplace_rotation.py
+++ b/scripts/host/ha_kodi_fireplace_rotation.py
@@ -113,6 +113,15 @@ def catalog(
     return result
 
 
+class _CandidateAttempts:
+    """Retain attempted and dispatched footage across the two launch passes."""
+
+    def __init__(self) -> None:
+        """Start with no footage prepared or dispatched for this request."""
+        self.dispatched: set[str] = set()
+        self.attempted: set[str] = set()
+
+
 class SourceUnavailableError(Exception):
     """Preparation failed without sending a playback command."""
 
@@ -1067,6 +1076,31 @@ class RotatingFireplaceController(_events.FireplaceEvents):
         favorite = self._policy.preferences.get(content, default) == "favorite"
         return 2.0 if favorite else 1.0
 
+    def _draw_cycle(self, contents: list[str]) -> list[str]:
+        """Draw the shared weighted order without reordering its result."""
+        rows = [{"content_id": content} for content in contents]
+        if self._shuffle is not None:
+            self._shuffle(rows)
+        # History only breaks exactly equal ES keys. Never sort the weighted
+        # result: doing so would erase the shared rarely-shown preference.
+        rows.sort(
+            key=lambda row: (
+                row["content_id"] in self._policy.history,
+                self._policy.history.get(row["content_id"], 0),
+            )
+        )
+        options = {"draw": self._draw} if self._draw is not None else {}
+        ranked = _ambient.weighted_order(
+            rows,
+            self._policy.shows,
+            identity=lambda row: row["content_id"],
+            multipliers={
+                content: self._content_multiplier(content) for content in contents
+            },
+            **options,
+        )
+        return [row["content_id"] for row in ranked]
+
     def _cycle_candidates(
         self, *, new_cycle: bool, excluded: set[str] | None = None
     ) -> list[dict[str, Any]]:
@@ -1079,28 +1113,7 @@ class RotatingFireplaceController(_events.FireplaceEvents):
             return []
         remaining = [content for content in self._policy.cycle if content in groups]
         if new_cycle or not remaining:
-            rows = [{"content_id": content} for content in groups]
-            if self._shuffle is not None:
-                self._shuffle(rows)
-            # History only breaks exactly equal ES keys. Never sort the weighted
-            # result: doing so would erase the shared rarely-shown preference.
-            rows.sort(
-                key=lambda row: (
-                    row["content_id"] in self._policy.history,
-                    self._policy.history.get(row["content_id"], 0),
-                )
-            )
-            options = {"draw": self._draw} if self._draw is not None else {}
-            ranked = _ambient.weighted_order(
-                rows,
-                self._policy.shows,
-                identity=lambda row: row["content_id"],
-                multipliers={
-                    content: self._content_multiplier(content) for content in groups
-                },
-                **options,
-            )
-            remaining = [row["content_id"] for row in ranked]
+            remaining = self._draw_cycle(list(groups))
         self._check_cancelled()
         if remaining != self._policy.cycle:
             self._policy.replace_cycle(remaining)
@@ -1464,6 +1477,73 @@ class RotatingFireplaceController(_events.FireplaceEvents):
             return local, None
         return source, None
 
+    def _prepare_candidate(
+        self,
+        source: dict[str, Any],
+        request: dict[str, Any],
+        deadline: float,
+        resolve_until: float | None,
+        remaining: list[dict[str, Any]],
+    ) -> tuple[dict[str, Any] | None, bool]:
+        """Prepare one alias, preserving its queue position when intent changes."""
+        try:
+            self._prepare(source, request, deadline, resolve_until=resolve_until)
+            return self._open_owned(deadline), False
+        except SourceUnavailable as error:
+            # A pause or seek may cancel the actual local digest or resolver.
+            # That is not evidence that this recording failed.
+            self._check_cancelled()
+            resolution_timed_out = isinstance(error, SourceResolutionTimeoutError)
+            self._cancel_attempt()
+            if not any(
+                item["content_id"] == source["content_id"] for item in remaining
+            ):
+                self._policy.consume(source["content_id"])
+            return None, resolution_timed_out
+
+    def _run_candidate_pass(
+        self,
+        candidates: list[dict[str, Any]],
+        request: dict[str, Any],
+        starting: dict[str, Any],
+        deadline: float,
+        attempts: _CandidateAttempts,
+    ) -> tuple[dict[str, Any] | None, bool, bool]:
+        """Try one finite candidate list within the original launch deadline."""
+        resolution_timed_out = opened_source = False
+        for index in range(len(candidates)):
+            source = candidates[index]
+            self._check_cancelled()
+            if time.monotonic() >= deadline:
+                break
+            if source["content_id"] in attempts.dispatched or not self._policy.eligible(
+                source, cooldown=self._automatic_epoch is not None
+            ):
+                continue
+            source, resolve_until = self._preparation_slot(
+                candidates, index, attempts.dispatched, deadline
+            )
+            attempts.attempted.add(source["content_id"])
+            opened, timed_out = self._prepare_candidate(
+                source, request, deadline, resolve_until, candidates[index + 1 :]
+            )
+            resolution_timed_out |= timed_out
+            if opened is None:
+                continue
+            opened_source = True
+            attempts.dispatched.add(source["content_id"])
+            value = self._await_progress(
+                opened,
+                deadline,
+                final=not self._has_remaining_candidate(
+                    candidates[index + 1 :], attempts.dispatched
+                ),
+            )
+            if value is not None:
+                return value, resolution_timed_out, opened_source
+            self._publish(starting)
+        return None, resolution_timed_out, opened_source
+
     def _run_candidates(
         self,
         candidates: list[dict[str, Any]],
@@ -1472,62 +1552,27 @@ class RotatingFireplaceController(_events.FireplaceEvents):
         deadline: float,
     ) -> dict[str, Any]:
         resolution_timed_out = opened_source = False
-        dispatched_content, attempted_content = set(), set()
+        attempts = _CandidateAttempts()
         candidates = list(candidates)
         # One exhausted remainder may lead to one fresh full draw. Both passes
         # retain the original deadline and never retry attempted footage.
         for cycle_pass in range(2):
-            for index in range(len(candidates)):
-                source = candidates[index]
-                self._check_cancelled()
-                if time.monotonic() >= deadline:
-                    break
-                if source[
-                    "content_id"
-                ] in dispatched_content or not self._policy.eligible(
-                    source, cooldown=self._automatic_epoch is not None
-                ):
-                    continue
-                source, resolve_until = self._preparation_slot(
-                    candidates, index, dispatched_content, deadline
-                )
-                attempted_content.add(source["content_id"])
-                try:
-                    self._prepare(
-                        source, request, deadline, resolve_until=resolve_until
-                    )
-                    opened = self._open_owned(deadline)
-                except SourceUnavailable as error:
-                    # A pause or seek may cancel the actual local digest or
-                    # resolver. That is not evidence that this recording failed.
-                    self._check_cancelled()
-                    resolution_timed_out |= isinstance(
-                        error, SourceResolutionTimeoutError
-                    )
-                    self._cancel_attempt()
-                    if not any(
-                        item["content_id"] == source["content_id"]
-                        for item in candidates[index + 1 :]
-                    ):
-                        self._policy.consume(source["content_id"])
-                    continue
-                opened_source = True
-                dispatched_content.add(source["content_id"])
-                value = self._await_progress(
-                    opened,
-                    deadline,
-                    final=not self._has_remaining_candidate(
-                        candidates[index + 1 :], dispatched_content
-                    ),
-                )
-                if value is not None:
-                    return value
-                self._publish(starting)
+            value, timed_out, opened = self._run_candidate_pass(
+                candidates,
+                request,
+                starting,
+                deadline,
+                attempts,
+            )
+            resolution_timed_out |= timed_out
+            opened_source |= opened
+            if value is not None:
+                return value
             self._check_cancelled()
             if cycle_pass or time.monotonic() >= deadline:
                 break
             candidates = self._cycle_candidates(
-                new_cycle=False, excluded=attempted_content
+                new_cycle=False, excluded=attempts.attempted
             )
             if not candidates:
                 break
# Copyright (c) 2026 alex-mextner
"""Select fresh admitted sources around durable Kodi repeat ownership."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import logging
import os
import queue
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
FRESH_STATUS_TIMEOUT = 2.0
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

_ambient_spec = importlib.util.spec_from_file_location(
    "ha_host_ambient_media", Path(__file__).with_name("ha_host_ambient_media.py")
)
_ambient = importlib.util.module_from_spec(_ambient_spec)
_ambient_spec.loader.exec_module(_ambient)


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
    if (
        len({item["id"] for item in result}) != len(result)
        or len(result) < MINIMUM_CATALOG_SOURCES
    ):
        error_message = "invalid_catalog"
        raise ValueError(error_message)
    return result


class _CandidateAttempts:
    """Retain attempted and dispatched footage across the two launch passes."""

    def __init__(self) -> None:
        """Start with no footage prepared or dispatched for this request."""
        self.dispatched: set[str] = set()
        self.attempted: set[str] = set()


class SourceUnavailableError(Exception):
    """Preparation failed without sending a playback command."""


class SourceResolutionTimeoutError(SourceUnavailableError):
    """Preparation exhausted its allowance before any playback command."""


# Keep the public exception import used by existing callers.
SourceUnavailable = SourceUnavailableError


def _local_deadline(deadline: float, cancelled: threading.Event) -> None:
    if time.monotonic() >= deadline or cancelled.is_set():
        error_message = "asset_deadline"
        raise SourceUnavailable(error_message)


def _local_digest(stream: Any, deadline: float, cancelled: threading.Event) -> str:
    digest = hashlib.sha256()
    while True:
        _local_deadline(deadline, cancelled)
        chunk = stream.read(1024 * 1024)
        if not chunk:
            break
        digest.update(chunk)
    _local_deadline(deadline, cancelled)
    return digest.hexdigest()


def resolve_local(
    source: dict[str, Any],
    deadline: float,
    cancelled: threading.Event,
    *,
    cache: Any = None,
) -> dict[str, Any]:
    """Verify unchanged local bytes once, with cancellation and final path checks."""
    _local_deadline(deadline, cancelled)
    path = Path(source["path"])
    expected = source["sha256"]
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode):
                error_message = "asset_unavailable"
                raise SourceUnavailable(error_message)
            stamp = _policy.local_stamp(before)
            cached = cache is not None and cache.verified(path, expected, stamp)
            if not cached and _local_digest(stream, deadline, cancelled) != expected:
                error_message = "asset_unverified"
                raise SourceUnavailable(error_message)
            if _policy.local_stamp(os.fstat(stream.fileno())) != stamp:
                error_message = "asset_changed"
                raise SourceUnavailable(error_message)
        if not _policy.local_identity_matches(path, stamp):
            error_message = "asset_changed"
            raise SourceUnavailable(error_message)
    except OSError as error:
        error_message = "asset_unavailable"
        raise SourceUnavailable(error_message) from error
    _local_deadline(deadline, cancelled)
    if not cached and cache is not None:
        cache.remember(path, expected, stamp)
    _local_deadline(deadline, cancelled)
    return {"file": str(path), "title": source.get("title"), "local_stamp": stamp}


def resolver_output(
    process: subprocess.Popen[str], deadline: float, cancelled: threading.Event
) -> str:
    """Collect one resolver result while observing the shared deadline."""
    while True:
        remaining = deadline - time.monotonic()
        if cancelled.is_set():
            error_message = "youtube_deadline_or_cancelled"
            raise SourceUnavailable(error_message)
        if remaining <= 0:
            error_message = "source_resolution_timeout"
            raise SourceResolutionTimeoutError(error_message)
        try:
            output, _ = process.communicate(timeout=min(0.2, remaining))
        except subprocess.TimeoutExpired:
            continue
        else:
            if process.returncode:
                error_message = "youtube_unavailable"
                raise SourceUnavailable(error_message)
            return output


def reap_resolver(process: subprocess.Popen[str]) -> None:
    """Kill and reap the resolver process group and close its pipes."""
    with suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)
    try:
        process.wait(timeout=2)
    except subprocess.TimeoutExpired as error:
        error_message = "resolver_cleanup_unconfirmed"
        raise SourceUnavailable(error_message) from error
    finally:
        for stream in (process.stdout, process.stderr):
            if stream is not None:
                stream.close()


def resolve_source(
    source: dict[str, Any],
    deadline: float,
    attempt_id: str,
    cancelled: threading.Event | None = None,
    *,
    cache: Any = None,
) -> dict[str, Any]:
    """Prepare a catalog source with a bounded, isolated resolver process."""
                {
                    key: identity.get(key)
                    for key in (
                        "source_id",
                        "source_kind",
                        "request_id",
                        "launch_started_at",
                    )
                }
            )
            basis, assessment = (
                identity.get("selection_basis"),
                identity.get("verification_status"),
            )
            value["selection_basis"] = (
                basis if basis in ("verified", "user_selected") else "unknown"
            )
            value["verification_status"] = (
                assessment
                if assessment in ("approved", "candidate", "rejected")
                else "unknown"
            )
            if proof["file_matches"]:
                value["title"] = self._last_title or identity.get("title")
        value["progressing"] = self._progressing(proof)
        if value["state"] == "playing" and not value["progressing"]:
            value.update(state="recovering", error="progress_unconfirmed")
        return value

    def _refresh_catalog(self) -> None:
        if self._catalog_loader is not None:
            try:
                sources = self._catalog_loader()
            except (OSError, ValueError, TypeError, AttributeError) as error:
                error_message = "catalog_unavailable"
                raise self.Error(error_message) from error
            self._sources = sources
            self._ids.update(source["id"] for source in sources)

    def _approved_sources(self) -> list[dict[str, Any]]:
        self._refresh_catalog()
        return [source for source in self._sources if _policy.admitted(source)]

    def _candidates(self, *, automatic: bool | None = None) -> list[dict[str, Any]]:
        if automatic is None:
            automatic = self._automatic_epoch is not None
        approved = self._approved_sources()
        excluded = {
            value.get("content_id", value["source_id"])
            for value in (self._active, self._pending)
            if value is not None
        }
        # Manual commands may cycle the recordings, but an alternate upload or
        # cache alias must never turn the last recording into apparent variety.
        last_content = self._last_recording_content()
        if last_content is not None:
            stamp = self._policy.history.get(last_content)
            if stamp is None or self._policy.clock() - stamp < _policy.REPLAY_INTERVAL:
                excluded.add(last_content)
        eligible = [
            source
            for source in approved
            if source["content_id"] not in excluded
            and self._policy.eligible(source, cooldown=automatic)
        ]
        if not automatic:
            eligible = self._prefer_other_recording(eligible, last_content)
        return eligible

    def _last_recording_content(self) -> str | None:
        """Map the durable previous source to its shared footage identity."""
        previous = next(
            (item for item in self._sources if item["id"] == self._last_source), None
        )
        return previous.get("content_id", previous["id"]) if previous else None

    @staticmethod
    def _prefer_other_recording(
        eligible: list[dict[str, Any]], last_content: str | None
    ) -> list[dict[str, Any]]:
        """Keep manual footage distinct even after a long quiet gap."""
        # Choose an available alternative before applying favorite weighting.
        alternatives = [
            source for source in eligible if source["content_id"] != last_content
        ]
        return alternatives or eligible

    def _content_multiplier(self, content: str) -> float:
        """Apply an explicit preference to the recording and all local aliases."""
        selected = any(
            _policy.admitted(source)
            and source["content_id"] == content
            and _policy.user_selected(source)
            for source in self._sources
        )
        default = "favorite" if selected else "normal"
        favorite = self._policy.preferences.get(content, default) == "favorite"
        return 2.0 if favorite else 1.0

    def _draw_cycle(self, contents: list[str]) -> list[str]:
        """Draw the shared weighted order without reordering its result."""
        rows = [{"content_id": content} for content in contents]
        if self._shuffle is not None:
            self._shuffle(rows)
        # History only breaks exactly equal ES keys. Never sort the weighted
        # result: doing so would erase the shared rarely-shown preference.
        rows.sort(
            key=lambda row: (
                row["content_id"] in self._policy.history,
                self._policy.history.get(row["content_id"], 0),
            )
        )
        options = {"draw": self._draw} if self._draw is not None else {}
        ranked = _ambient.weighted_order(
            rows,
            self._policy.shows,
            identity=lambda row: row["content_id"],
            multipliers={
                content: self._content_multiplier(content) for content in contents
            },
            **options,
        )
        return [row["content_id"] for row in ranked]

    def _cycle_candidates(
        self, *, new_cycle: bool, excluded: set[str] | None = None
    ) -> list[dict[str, Any]]:
        """Consume one durable ES permutation; keep aliases inside its position."""
        groups: dict[str, list[dict[str, Any]]] = {}
        for source in self._candidates():
            if excluded is None or source["content_id"] not in excluded:
                groups.setdefault(source["content_id"], []).append(source)
        if not groups:
            return []
        remaining = [content for content in self._policy.cycle if content in groups]
        if new_cycle or not remaining:
            remaining = self._draw_cycle(list(groups))
        self._check_cancelled()
        if remaining != self._policy.cycle:
            self._policy.replace_cycle(remaining)
        return [
            source
            for content in remaining
            for source in sorted(
                groups[content], key=lambda row: row["kind"] != "local"
            )
        ]

    def preflight(self, request_id: str | None = None) -> dict[str, Any]:
        """Check admission before any device power intent or Kodi RPC."""
        if request_id is not None and (
            not isinstance(request_id, str) or not REQUEST_ID.fullmatch(request_id)
        ):
            error_message = "invalid_request_id"
            raise self.Error(error_message)
        if not self._lock.acquire(blocking=False):
            return {
                "request_id": request_id,
                "available": False,
                "eligible_count": 0,
                "checked_at": utc(),
                "error": "busy",
            }
        try:
            if self._load_error:
                raise self.Error(self._load_error)
            candidates = self._candidates(automatic=False)
            return {
                "request_id": request_id,
                "available": bool(candidates),
                "eligible_count": len(candidates),
                "checked_at": utc(),
                "error": None if candidates else self._no_source_error(),
            }
        finally:
            self._lock.release()

    def _no_source_error(self) -> str:
        return (
            "no_eligible_source" if self._approved_sources() else "no_approved_source"
        )

    def preference(self, source_id: str | None, value: str) -> dict[str, Any]:
        """Save an explicit preference for this recording and its alternate uploads."""
        if not self._lock.acquire(blocking=False):
            error_message = "busy"
            raise self.Error(error_message)
        try:
            if self._load_error:
                raise self.Error(self._load_error)
            self._refresh_catalog()
            source_id = source_id or (self._active or {}).get("source_id")
            source = next(
                (item for item in self._sources if item["id"] == source_id), None
            )
            if source is None or not _policy.admitted(source):
                error_message = "unknown_source"
                raise self.Error(error_message)
            try:
                self._policy.preference(source["content_id"], value)
            except ValueError as error:
        }
        print(json.dumps(value, sort_keys=True), file=sys.stderr, flush=True)  # noqa: T201

    def _prepare(
        self,
        source: dict[str, Any],
        request: dict[str, Any],
        deadline: float,
        *,
        resolve_until: float | None = None,
    ) -> None:
        self._check_deadline(deadline)
        attempt_id = str(uuid4())
        # Recovery must know this is pre-Open before the generation changes.
        self._pending = {
            **request,
            "source_id": source["id"],
            "source_kind": source["kind"],
            "selection_basis": "user_selected"
            if _policy.user_selected(source)
            else "verified",
            "verification_status": _policy.assessment(source),
            "content_id": source["content_id"],
            "duration_seconds": source["duration_seconds"],
            "autoplay_armed": False,
            "native_start_pending": True,
            "automatic_recoveries": self._session_recoveries,
            "attempt_id": attempt_id,
            "phase": "preparing",
        }
        self._store()
        self._set_generation(attempt_id)
        resolve_deadline = min(
            deadline - min(3.0, self._timeout / 3),
            time.monotonic() + SOURCE_PREPARATION_TIMEOUT,
        )
        if resolve_until is not None:
            resolve_deadline = min(resolve_deadline, resolve_until)
        started = time.monotonic()
        self._preparation_diagnostic(
            "source_preparation_started", started, resolve_deadline
        )
        try:
            target = (
                self._resolver(source, resolve_deadline)
                if self._resolver
                else resolve_source(
                    source,
                    resolve_deadline,
                    attempt_id,
                    self._cancelled,
                    cache=self._local_cache,
                )
            )
        except SourceUnavailable as error:
            code = (
                "source_resolution_timeout"
                if isinstance(error, SourceResolutionTimeoutError)
                else "source_resolution_cancelled"
                if self._cancelled.is_set()
                else "source_unavailable"
            )
            self._preparation_diagnostic(
                "source_preparation_failed", started, resolve_deadline, error_code=code
            )
            raise
        self._check_deadline(deadline)
        if not isinstance(target, dict) or not isinstance(target.get("file"), str):
            error_message = "invalid_target"
            raise self.Error(error_message)
        self._preparation_diagnostic(
            "source_preparation_ready", started, resolve_deadline
        )
        self._target = target
        self._pending.update(
            file_hash=file_hash(target["file"]),
            open_hash=file_hash(target.get("open_file", target["file"])),
            title=target.get("title") or source.get("title"),
            phase="prepared",
        )
        self._store()
        self._progress = self._last_time = self._last_title = None
        self._opening = False

    def _open_owned(self, deadline: float) -> dict[str, Any]:
        self._check_deadline(deadline)
        try:
            return self._owner.start(force_new=True, deadline=deadline)
        except Exception as error:
            if str(error) == "playback_changed":
                self._active = self._pending = None
                self._store()
                raise
            self._cancel_attempt()
            self._check_cancelled()
            if not self._opening:
                error_message = "sources_unavailable"
                raise self.Error(error_message) from error
            error_message = "open_unconfirmed"
            raise self.Error(error_message) from error
        finally:
            self._repeat_migration = False

    def _promote(self) -> None:
        self._active = {
            key: value for key, value in self._pending.items() if key != "phase"
        }
        self._last_source = self._active["source_id"]
        if not self._active.get("content_id"):
            source = next(
                (item for item in self._sources if item["id"] == self._last_source), {}
            )
            self._active["content_id"] = source.get("content_id", self._last_source)
        self._policy.remember(self._active["content_id"])
        self._pending = None
        self._store()

    def _release_superseded(self, proof: dict[str, Any]) -> bool:
        if proof.get("repeat_superseded") is not True:
            return False
        self._active = self._pending = None
        self._store()
        return True

    def _require_progress_ownership(self, proof: dict[str, Any]) -> None:
        if self._release_superseded(proof):
            error_message = "playback_changed"
            raise self.Error(error_message)
        if not proof["owned"]:
            self._cancel_attempt()
            if proof.get("active") is not True:
                # Absence is not proof that a delayed native Open was cancelled.
                error_message = "open_unconfirmed"
                raise self.Error(error_message)
            self._active = self._pending = None
            self._store()
            error_message = "playback_changed"
            raise self.Error(error_message)

    def _await_progress(
        self, proof: dict[str, Any], deadline: float, *, final: bool = False
    ) -> dict[str, Any] | None:
        now = time.monotonic()
        # Reserve time for fallback only while another candidate remains.
        progress_deadline = (
            deadline if final else min(deadline, now + max(3.0, (deadline - now) / 2))
        )
        while time.monotonic() < progress_deadline:
            self._require_progress_ownership(proof)
            self._check_cancelled()
            value = self._proof(proof)
            if (
                value["state"] == "playing"
                and value["progressing"]
                and self._matched is self._pending
            ):
                self._promote()
                with self._cancel_lock:
                    self._check_cancelled()
                    self._publish(value)
                self.start_monitor()
                return value
            if self._closing.wait(self._poll):
                error_message = "cancelled"
                raise self.Error(error_message)
            proof = self._owner.observe(deadline=progress_deadline)
        self._require_progress_ownership(proof)
        self._cancel_attempt()
        try:
            stopped = self._owner.stop(deadline=deadline + 8.0)
        except Exception as error:
            error_message = "stop_unconfirmed"
            raise self.Error(error_message) from error
        if self._release_superseded(stopped):
            error_message = "playback_changed"
            raise self.Error(error_message)
        if stopped["owned"] or stopped.get("stopped") is not True:
            error_message = "stop_unconfirmed"
            raise self.Error(error_message)
        self._fallback_repeat = stopped["repeat"]
        # This exact dispatched replacement is now confirmed stopped. A fallback
        # must guard that idle/repeat proof, not the file it already replaced.
        self._required_file = None
        self._active = self._pending = None
        self._store()
        return None

    def _has_remaining_candidate(
        self, candidates: list[dict[str, Any]], dispatched: set[str]
    ) -> bool:
        """Count further recordings while retaining aliases before dispatch."""
        return any(
            source["content_id"] not in dispatched
            and self._policy.eligible(
                source, cooldown=self._automatic_epoch is not None
            )
            for source in candidates
        )

    def _preparation_slot(
        self,
        candidates: list[dict[str, Any]],
        index: int,
        dispatched: set[str],
        deadline: float,
    ) -> tuple[dict[str, Any], float | None]:
        """Reserve a normal preparation allowance for an eligible local fallback."""
        source = candidates[index]
        if source["kind"] == "local":
            return source, None
        for local_index in range(index + 1, len(candidates)):
            local = candidates[local_index]
            if (
                local["kind"] != "local"
                or local["content_id"] in dispatched
                or not self._policy.eligible(
                    local, cooldown=self._automatic_epoch is not None
                )
            ):
                continue
            reserve = min(SOURCE_PREPARATION_TIMEOUT, self._timeout / 2)
            fallback_start = deadline - reserve
            if time.monotonic() < fallback_start:
                return source, fallback_start
            # Try the local source now without discarding untried online sources;
            # they can still succeed if this local file is missing or has changed.
            candidates.insert(index, candidates.pop(local_index))
            return local, None
        return source, None

    def _prepare_candidate(
        self,
        source: dict[str, Any],
        request: dict[str, Any],
        deadline: float,
        resolve_until: float | None,
        remaining: list[dict[str, Any]],
    ) -> tuple[dict[str, Any] | None, bool]:
        """Prepare one alias, preserving its queue position when intent changes."""
        try:
            self._prepare(source, request, deadline, resolve_until=resolve_until)
            return self._open_owned(deadline), False
        except SourceUnavailable as error:
            # A pause or seek may cancel the actual local digest or resolver.
            # That is not evidence that this recording failed.
            self._check_cancelled()
            resolution_timed_out = isinstance(error, SourceResolutionTimeoutError)
            self._cancel_attempt()
            if not any(
                item["content_id"] == source["content_id"] for item in remaining
            ):
                self._policy.consume(source["content_id"])
            return None, resolution_timed_out

    def _run_candidate_pass(
        self,
        candidates: list[dict[str, Any]],
        request: dict[str, Any],
        starting: dict[str, Any],
        deadline: float,
        attempts: _CandidateAttempts,
    ) -> tuple[dict[str, Any] | None, bool, bool]:
        """Try one finite candidate list within the original launch deadline."""
        resolution_timed_out = opened_source = False
        for index in range(len(candidates)):
            source = candidates[index]
            self._check_cancelled()
            if time.monotonic() >= deadline:
                break
            if source["content_id"] in attempts.dispatched or not self._policy.eligible(
                source, cooldown=self._automatic_epoch is not None
            ):
                continue
            source, resolve_until = self._preparation_slot(
                candidates, index, attempts.dispatched, deadline
            )
            attempts.attempted.add(source["content_id"])
            opened, timed_out = self._prepare_candidate(
                source, request, deadline, resolve_until, candidates[index + 1 :]
            )
            resolution_timed_out |= timed_out
            if opened is None:
                continue
            opened_source = True
            attempts.dispatched.add(source["content_id"])
            value = self._await_progress(
                opened,
                deadline,
                final=not self._has_remaining_candidate(
                    candidates[index + 1 :], attempts.dispatched
                ),
            )
            if value is not None:
                return value, resolution_timed_out, opened_source
            self._publish(starting)
        return None, resolution_timed_out, opened_source

    def _run_candidates(
        self,
        candidates: list[dict[str, Any]],
        request: dict[str, Any],
        starting: dict[str, Any],
        deadline: float,
    ) -> dict[str, Any]:
        resolution_timed_out = opened_source = False
        attempts = _CandidateAttempts()
        candidates = list(candidates)
        # One exhausted remainder may lead to one fresh full draw. Both passes
        # retain the original deadline and never retry attempted footage.
        for cycle_pass in range(2):
            value, timed_out, opened = self._run_candidate_pass(
                candidates,
                request,
                starting,
                deadline,
                attempts,
            )
            resolution_timed_out |= timed_out
            opened_source |= opened
            if value is not None:
                return value
            self._check_cancelled()
            if cycle_pass or time.monotonic() >= deadline:
                break
            candidates = self._cycle_candidates(
                new_cycle=False, excluded=attempts.attempted
            )
            if not candidates:
                break
        self._check_cancelled()
        error_message = (
            "source_resolution_timeout"
            if resolution_timed_out and not opened_source
            else "sources_unavailable"
        )
        raise self.Error(error_message)

    def _require_current_ownership(
        self, deadline: float, *, require_owned: bool, preserve_ended: bool
    ) -> None:
        """Capture the exact current file before an admitted replacement begins."""
        self._required_file = None
        if not preserve_ended:
            self._delivery_ended = None
        if not require_owned:
            return
        proof = self._owner.observe(deadline=deadline)
        if not proof["owned"] or not proof["file_matches"] or self._active is None:
            error_message = "not_playing"
            raise self.Error(error_message)
        self._required_file = {
            self._active.get("file_hash"),
            self._active.get("open_hash"),
        }

    def start(
        self,
        request_id: str | None = None,
        *,
        automatic: tuple[int, int, str | None] | None = None,
        require_owned: bool = False,
        intent_id: str | None = None,
    ) -> dict[str, Any]:
        """Admit one explicit command and select a distinct progressing source."""
        request_id = uuid4().hex if request_id is None else request_id
        if not isinstance(request_id, str) or not REQUEST_ID.fullmatch(request_id):
            error_message = "invalid_request_id"
            raise self.Error(error_message)
        deadline = time.monotonic() + self._timeout
        # Only another admitted launch is busy. A bounded monitor/stop operation
        # may finish first; it must not randomly reject the next voice command.
        with self._cancel_lock:
            if automatic is not None and (
                automatic[0] != self._intent_seq
                or automatic[1] != self._manual_epoch
                or self._stop_requested

codex
The diff matches the pasted patch and consists of helper extraction. I’m checking for behavior changes around reordered candidates, cancellation, and failure reporting. A parallel review could not start because the agent service returned “no rollout found”; I’ve continued with direct caller tracing and test inspection.
exec
/bin/bash -lc "rg -n '(_run_candidates|_run_candidate_pass|_prepare_candidate|_draw_cycle|_open_owned|_cycle_candidates|SourceResolutionTimeout|source_resolution_timeout|alias|cancel|fallback|deadline)' tests/kodi_fireplace/test_weighted_cycle.py tests/kodi_fireplace/test_ambient_order.py tests/kodi_fireplace/test_user_selected_catalog.py tests/kodi_fireplace/test_phone_native_boundaries.py scripts/host/ha_kodi_fireplace_rotation.py && sed -n '1,240p' tests/kodi_fireplace/test_weighted_cycle.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
exec
/bin/bash -lc "sed -n '1600,1810p' scripts/host/ha_kodi_fireplace_rotation.py && sed -n '1,190p' scripts/host/ha_host_ambient_media.py && rg -n '(def eligible|def consume|def remember|def replace_cycle|def _check_cancelled|def _cancel_attempt|def _candidates|_cancel_lock|_lock =)' scripts/host/ha_kodi_fireplace_policy.py scripts/host/ha_kodi_fireplace_rotation.py && rg --files -g '*pytest*' -g '*rig.yaml' -g 'conftest.py' -g 'pyproject.toml' -g '*venv*/bin/python*' && ls -d .venv* /home/ultra/work/ha-ambient-review-20261206/.venv* 2>/dev/null" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 0ms:
tests/kodi_fireplace/test_phone_native_boundaries.py:130:        fixture.backend.cancel.reset_mock()
tests/kodi_fireplace/test_phone_native_boundaries.py:133:        fixture.backend.cancel.assert_called_once_with(request)
tests/kodi_fireplace/test_phone_native_boundaries.py:135:        self.assertTrue(fixture.player.cancellation_requested)
scripts/host/ha_kodi_fireplace_rotation.py:129:class SourceResolutionTimeoutError(SourceUnavailableError):
scripts/host/ha_kodi_fireplace_rotation.py:137:def _local_deadline(deadline: float, cancelled: threading.Event) -> None:
scripts/host/ha_kodi_fireplace_rotation.py:138:    if time.monotonic() >= deadline or cancelled.is_set():
scripts/host/ha_kodi_fireplace_rotation.py:139:        error_message = "asset_deadline"
scripts/host/ha_kodi_fireplace_rotation.py:143:def _local_digest(stream: Any, deadline: float, cancelled: threading.Event) -> str:
scripts/host/ha_kodi_fireplace_rotation.py:146:        _local_deadline(deadline, cancelled)
scripts/host/ha_kodi_fireplace_rotation.py:151:    _local_deadline(deadline, cancelled)
scripts/host/ha_kodi_fireplace_rotation.py:157:    deadline: float,
scripts/host/ha_kodi_fireplace_rotation.py:158:    cancelled: threading.Event,
scripts/host/ha_kodi_fireplace_rotation.py:162:    """Verify unchanged local bytes once, with cancellation and final path checks."""
scripts/host/ha_kodi_fireplace_rotation.py:163:    _local_deadline(deadline, cancelled)
scripts/host/ha_kodi_fireplace_rotation.py:175:            if not cached and _local_digest(stream, deadline, cancelled) != expected:
scripts/host/ha_kodi_fireplace_rotation.py:187:    _local_deadline(deadline, cancelled)
scripts/host/ha_kodi_fireplace_rotation.py:190:    _local_deadline(deadline, cancelled)
scripts/host/ha_kodi_fireplace_rotation.py:195:    process: subprocess.Popen[str], deadline: float, cancelled: threading.Event
scripts/host/ha_kodi_fireplace_rotation.py:197:    """Collect one resolver result while observing the shared deadline."""
scripts/host/ha_kodi_fireplace_rotation.py:199:        remaining = deadline - time.monotonic()
scripts/host/ha_kodi_fireplace_rotation.py:200:        if cancelled.is_set():
scripts/host/ha_kodi_fireplace_rotation.py:201:            error_message = "youtube_deadline_or_cancelled"
scripts/host/ha_kodi_fireplace_rotation.py:204:            error_message = "source_resolution_timeout"
scripts/host/ha_kodi_fireplace_rotation.py:205:            raise SourceResolutionTimeoutError(error_message)
scripts/host/ha_kodi_fireplace_rotation.py:234:    deadline: float,
scripts/host/ha_kodi_fireplace_rotation.py:236:    cancelled: threading.Event | None = None,
scripts/host/ha_kodi_fireplace_rotation.py:241:    cancelled = cancelled or threading.Event()
scripts/host/ha_kodi_fireplace_rotation.py:243:        return resolve_local(source, deadline, cancelled, cache=cache)
scripts/host/ha_kodi_fireplace_rotation.py:266:                min(deadline, time.monotonic() + SOURCE_PREPARATION_TIMEOUT),
scripts/host/ha_kodi_fireplace_rotation.py:267:                cancelled,
scripts/host/ha_kodi_fireplace_rotation.py:350:        self._cancel_lock = threading.Lock()
scripts/host/ha_kodi_fireplace_rotation.py:352:        self._closing, self._cancelled = threading.Event(), threading.Event()
scripts/host/ha_kodi_fireplace_rotation.py:379:        self._fallback_repeat = None
scripts/host/ha_kodi_fireplace_rotation.py:382:        self._preparation_cancelled = False
scripts/host/ha_kodi_fireplace_rotation.py:418:        if self._preparation_cancelled and not self._load_error:
scripts/host/ha_kodi_fireplace_rotation.py:419:            self._retire_cancelled_preparation()
scripts/host/ha_kodi_fireplace_rotation.py:427:        cancelled: object, sequence: object, *, preparation_cancelled: object = False
scripts/host/ha_kodi_fireplace_rotation.py:430:            type(cancelled) is not bool
scripts/host/ha_kodi_fireplace_rotation.py:433:            or type(preparation_cancelled) is not bool
scripts/host/ha_kodi_fireplace_rotation.py:443:            cancelled, sequence = (
scripts/host/ha_kodi_fireplace_rotation.py:444:                value.get("cancelled", False),
scripts/host/ha_kodi_fireplace_rotation.py:447:            preparation_cancelled = value.get("preparation_cancelled", False)
scripts/host/ha_kodi_fireplace_rotation.py:449:                cancelled, sequence, preparation_cancelled=preparation_cancelled
scripts/host/ha_kodi_fireplace_rotation.py:451:            self._preparation_cancelled = preparation_cancelled
scripts/host/ha_kodi_fireplace_rotation.py:452:            self._stop_requested, self._intent_seq = cancelled, sequence
scripts/host/ha_kodi_fireplace_rotation.py:453:            if cancelled or preparation_cancelled:
scripts/host/ha_kodi_fireplace_rotation.py:454:                self._cancelled.set()
scripts/host/ha_kodi_fireplace_rotation.py:573:        deadline = started + FRESH_STATUS_TIMEOUT
scripts/host/ha_kodi_fireplace_rotation.py:579:                remaining = deadline - time.monotonic()
scripts/host/ha_kodi_fireplace_rotation.py:598:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:635:    def _check_cancelled(self) -> None:
scripts/host/ha_kodi_fireplace_rotation.py:638:            or self._cancelled.is_set()
scripts/host/ha_kodi_fireplace_rotation.py:644:            error_message = "cancelled"
scripts/host/ha_kodi_fireplace_rotation.py:652:                "cancelled": self._stop_requested,
scripts/host/ha_kodi_fireplace_rotation.py:655:                    {"preparation_cancelled": True}
scripts/host/ha_kodi_fireplace_rotation.py:656:                    if self._preparation_cancelled
scripts/host/ha_kodi_fireplace_rotation.py:664:            self._cancelled.is_set()
scripts/host/ha_kodi_fireplace_rotation.py:674:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:677:    def _retire_cancelled_preparation(self) -> None:
scripts/host/ha_kodi_fireplace_rotation.py:678:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:680:                not self._preparation_cancelled
scripts/host/ha_kodi_fireplace_rotation.py:688:                self._load_error = "preparation_cancellation_conflict"
scripts/host/ha_kodi_fireplace_rotation.py:696:    def cancel_preparation(self, expected_identity: str | None) -> bool:
scripts/host/ha_kodi_fireplace_rotation.py:698:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:706:            self._preparation_cancelled = True
scripts/host/ha_kodi_fireplace_rotation.py:708:            self._cancelled.set()
scripts/host/ha_kodi_fireplace_rotation.py:715:            # after the lock is released, without cancelling the next owner.
scripts/host/ha_kodi_fireplace_rotation.py:719:            with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:722:            self._retire_cancelled_preparation()
scripts/host/ha_kodi_fireplace_rotation.py:751:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:752:            self._check_cancelled()
scripts/host/ha_kodi_fireplace_rotation.py:755:    def _cancel_attempt(self) -> None:
scripts/host/ha_kodi_fireplace_rotation.py:756:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:759:    def _check_deadline(self, deadline: float) -> None:
scripts/host/ha_kodi_fireplace_rotation.py:760:        self._check_cancelled()
scripts/host/ha_kodi_fireplace_rotation.py:761:        if time.monotonic() >= deadline:
scripts/host/ha_kodi_fireplace_rotation.py:762:            error_message = "deadline"
scripts/host/ha_kodi_fireplace_rotation.py:770:    def _check_listener_readiness(self, deadline: float) -> None:
scripts/host/ha_kodi_fireplace_rotation.py:772:            self._before_open(deadline, self._check_cancelled)
scripts/host/ha_kodi_fireplace_rotation.py:773:        self._check_deadline(deadline)
scripts/host/ha_kodi_fireplace_rotation.py:775:    def _before_repeat_migration(self, deadline: float) -> None:
scripts/host/ha_kodi_fireplace_rotation.py:777:        self._check_listener_readiness(deadline)
scripts/host/ha_kodi_fireplace_rotation.py:780:    def _open_candidate(self, params: dict[str, Any], deadline: float) -> Any:
scripts/host/ha_kodi_fireplace_rotation.py:781:        self._check_cancelled()
scripts/host/ha_kodi_fireplace_rotation.py:786:        self._check_listener_readiness(deadline)
scripts/host/ha_kodi_fireplace_rotation.py:792:            self._check_deadline(deadline)
scripts/host/ha_kodi_fireplace_rotation.py:794:            self._check_deadline(deadline)
scripts/host/ha_kodi_fireplace_rotation.py:795:            self._check_fallback_intent(deadline)
scripts/host/ha_kodi_fireplace_rotation.py:796:            self._check_required_file(deadline)
scripts/host/ha_kodi_fireplace_rotation.py:797:            self._check_recovery_speed(deadline)
scripts/host/ha_kodi_fireplace_rotation.py:799:            self._check_deadline(deadline)
scripts/host/ha_kodi_fireplace_rotation.py:812:                deadline,
scripts/host/ha_kodi_fireplace_rotation.py:821:    def _check_required_file(self, deadline: float) -> None:
scripts/host/ha_kodi_fireplace_rotation.py:824:        players = self._rpc("Player.GetActivePlayers", {}, deadline)
scripts/host/ha_kodi_fireplace_rotation.py:826:            self._fallback_repeat = self._owner.replacement_idle_repeat
scripts/host/ha_kodi_fireplace_rotation.py:827:            self._check_fallback_intent(deadline)
scripts/host/ha_kodi_fireplace_rotation.py:839:            "Player.GetItem", {"playerid": 1, "properties": ["file"]}, deadline
scripts/host/ha_kodi_fireplace_rotation.py:846:    def _check_recovery_speed(self, deadline: float) -> None:
scripts/host/ha_kodi_fireplace_rotation.py:852:            deadline,
scripts/host/ha_kodi_fireplace_rotation.py:863:    def _check_fallback_intent(self, deadline: float) -> None:
scripts/host/ha_kodi_fireplace_rotation.py:864:        if self._fallback_repeat is None:
scripts/host/ha_kodi_fireplace_rotation.py:866:        if self._rpc("Player.GetActivePlayers", {}, deadline) != []:
scripts/host/ha_kodi_fireplace_rotation.py:870:            "Player.GetProperties", {"playerid": 1, "properties": ["repeat"]}, deadline
scripts/host/ha_kodi_fireplace_rotation.py:872:        if not isinstance(mode, dict) or mode.get("repeat") != self._fallback_repeat:
scripts/host/ha_kodi_fireplace_rotation.py:911:    def _rpc_adapter(self, method: str, params: dict[str, Any], deadline: float) -> Any:
scripts/host/ha_kodi_fireplace_rotation.py:915:        if (self._launching and self._cancelled.is_set()) or (
scripts/host/ha_kodi_fireplace_rotation.py:919:            error_message = "cancelled"
scripts/host/ha_kodi_fireplace_rotation.py:923:            return self._open_candidate(params, deadline)
scripts/host/ha_kodi_fireplace_rotation.py:938:            with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:939:                self._check_cancelled()
scripts/host/ha_kodi_fireplace_rotation.py:941:        result = self._rpc(method, params, deadline)
scripts/host/ha_kodi_fireplace_rotation.py:1033:        # cache alias must never turn the last recording into apparent variety.
scripts/host/ha_kodi_fireplace_rotation.py:1068:        """Apply an explicit preference to the recording and all local aliases."""
scripts/host/ha_kodi_fireplace_rotation.py:1079:    def _draw_cycle(self, contents: list[str]) -> list[str]:
scripts/host/ha_kodi_fireplace_rotation.py:1104:    def _cycle_candidates(
scripts/host/ha_kodi_fireplace_rotation.py:1107:        """Consume one durable ES permutation; keep aliases inside its position."""
scripts/host/ha_kodi_fireplace_rotation.py:1116:            remaining = self._draw_cycle(list(groups))
scripts/host/ha_kodi_fireplace_rotation.py:1117:        self._check_cancelled()
scripts/host/ha_kodi_fireplace_rotation.py:1190:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1192:            if attempt_id and not self._cancelled.is_set():
scripts/host/ha_kodi_fireplace_rotation.py:1203:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1223:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1233:        deadline: float,
scripts/host/ha_kodi_fireplace_rotation.py:1248:            "remaining_ms": round(max(0.0, deadline - now) * 1000),
scripts/host/ha_kodi_fireplace_rotation.py:1257:        deadline: float,
scripts/host/ha_kodi_fireplace_rotation.py:1261:        self._check_deadline(deadline)
scripts/host/ha_kodi_fireplace_rotation.py:1282:        resolve_deadline = min(
scripts/host/ha_kodi_fireplace_rotation.py:1283:            deadline - min(3.0, self._timeout / 3),
scripts/host/ha_kodi_fireplace_rotation.py:1287:            resolve_deadline = min(resolve_deadline, resolve_until)
scripts/host/ha_kodi_fireplace_rotation.py:1290:            "source_preparation_started", started, resolve_deadline
scripts/host/ha_kodi_fireplace_rotation.py:1294:                self._resolver(source, resolve_deadline)
scripts/host/ha_kodi_fireplace_rotation.py:1298:                    resolve_deadline,
scripts/host/ha_kodi_fireplace_rotation.py:1300:                    self._cancelled,
scripts/host/ha_kodi_fireplace_rotation.py:1306:                "source_resolution_timeout"
scripts/host/ha_kodi_fireplace_rotation.py:1307:                if isinstance(error, SourceResolutionTimeoutError)
scripts/host/ha_kodi_fireplace_rotation.py:1308:                else "source_resolution_cancelled"
scripts/host/ha_kodi_fireplace_rotation.py:1309:                if self._cancelled.is_set()
scripts/host/ha_kodi_fireplace_rotation.py:1313:                "source_preparation_failed", started, resolve_deadline, error_code=code
scripts/host/ha_kodi_fireplace_rotation.py:1316:        self._check_deadline(deadline)
scripts/host/ha_kodi_fireplace_rotation.py:1321:            "source_preparation_ready", started, resolve_deadline
scripts/host/ha_kodi_fireplace_rotation.py:1334:    def _open_owned(self, deadline: float) -> dict[str, Any]:
scripts/host/ha_kodi_fireplace_rotation.py:1335:        self._check_deadline(deadline)
scripts/host/ha_kodi_fireplace_rotation.py:1337:            return self._owner.start(force_new=True, deadline=deadline)
scripts/host/ha_kodi_fireplace_rotation.py:1343:            self._cancel_attempt()
scripts/host/ha_kodi_fireplace_rotation.py:1344:            self._check_cancelled()
scripts/host/ha_kodi_fireplace_rotation.py:1379:            self._cancel_attempt()
scripts/host/ha_kodi_fireplace_rotation.py:1381:                # Absence is not proof that a delayed native Open was cancelled.
scripts/host/ha_kodi_fireplace_rotation.py:1390:        self, proof: dict[str, Any], deadline: float, *, final: bool = False
scripts/host/ha_kodi_fireplace_rotation.py:1393:        # Reserve time for fallback only while another candidate remains.
scripts/host/ha_kodi_fireplace_rotation.py:1394:        progress_deadline = (
scripts/host/ha_kodi_fireplace_rotation.py:1395:            deadline if final else min(deadline, now + max(3.0, (deadline - now) / 2))
scripts/host/ha_kodi_fireplace_rotation.py:1397:        while time.monotonic() < progress_deadline:
scripts/host/ha_kodi_fireplace_rotation.py:1399:            self._check_cancelled()
scripts/host/ha_kodi_fireplace_rotation.py:1407:                with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1408:                    self._check_cancelled()
scripts/host/ha_kodi_fireplace_rotation.py:1413:                error_message = "cancelled"
scripts/host/ha_kodi_fireplace_rotation.py:1415:            proof = self._owner.observe(deadline=progress_deadline)
scripts/host/ha_kodi_fireplace_rotation.py:1417:        self._cancel_attempt()
scripts/host/ha_kodi_fireplace_rotation.py:1419:            stopped = self._owner.stop(deadline=deadline + 8.0)
scripts/host/ha_kodi_fireplace_rotation.py:1429:        self._fallback_repeat = stopped["repeat"]
scripts/host/ha_kodi_fireplace_rotation.py:1430:        # This exact dispatched replacement is now confirmed stopped. A fallback
scripts/host/ha_kodi_fireplace_rotation.py:1440:        """Count further recordings while retaining aliases before dispatch."""
scripts/host/ha_kodi_fireplace_rotation.py:1454:        deadline: float,
scripts/host/ha_kodi_fireplace_rotation.py:1456:        """Reserve a normal preparation allowance for an eligible local fallback."""
scripts/host/ha_kodi_fireplace_rotation.py:1471:            fallback_start = deadline - reserve
scripts/host/ha_kodi_fireplace_rotation.py:1472:            if time.monotonic() < fallback_start:
scripts/host/ha_kodi_fireplace_rotation.py:1473:                return source, fallback_start
scripts/host/ha_kodi_fireplace_rotation.py:1480:    def _prepare_candidate(
scripts/host/ha_kodi_fireplace_rotation.py:1484:        deadline: float,
scripts/host/ha_kodi_fireplace_rotation.py:1488:        """Prepare one alias, preserving its queue position when intent changes."""
scripts/host/ha_kodi_fireplace_rotation.py:1490:            self._prepare(source, request, deadline, resolve_until=resolve_until)
scripts/host/ha_kodi_fireplace_rotation.py:1491:            return self._open_owned(deadline), False
scripts/host/ha_kodi_fireplace_rotation.py:1493:            # A pause or seek may cancel the actual local digest or resolver.
scripts/host/ha_kodi_fireplace_rotation.py:1495:            self._check_cancelled()
scripts/host/ha_kodi_fireplace_rotation.py:1496:            resolution_timed_out = isinstance(error, SourceResolutionTimeoutError)
scripts/host/ha_kodi_fireplace_rotation.py:1497:            self._cancel_attempt()
scripts/host/ha_kodi_fireplace_rotation.py:1504:    def _run_candidate_pass(
scripts/host/ha_kodi_fireplace_rotation.py:1509:        deadline: float,
scripts/host/ha_kodi_fireplace_rotation.py:1512:        """Try one finite candidate list within the original launch deadline."""
scripts/host/ha_kodi_fireplace_rotation.py:1516:            self._check_cancelled()
scripts/host/ha_kodi_fireplace_rotation.py:1517:            if time.monotonic() >= deadline:
scripts/host/ha_kodi_fireplace_rotation.py:1524:                candidates, index, attempts.dispatched, deadline
scripts/host/ha_kodi_fireplace_rotation.py:1527:            opened, timed_out = self._prepare_candidate(
scripts/host/ha_kodi_fireplace_rotation.py:1528:                source, request, deadline, resolve_until, candidates[index + 1 :]
scripts/host/ha_kodi_fireplace_rotation.py:1537:                deadline,
scripts/host/ha_kodi_fireplace_rotation.py:1547:    def _run_candidates(
scripts/host/ha_kodi_fireplace_rotation.py:1552:        deadline: float,
scripts/host/ha_kodi_fireplace_rotation.py:1558:        # retain the original deadline and never retry attempted footage.
scripts/host/ha_kodi_fireplace_rotation.py:1560:            value, timed_out, opened = self._run_candidate_pass(
scripts/host/ha_kodi_fireplace_rotation.py:1564:                deadline,
scripts/host/ha_kodi_fireplace_rotation.py:1571:            self._check_cancelled()
scripts/host/ha_kodi_fireplace_rotation.py:1572:            if cycle_pass or time.monotonic() >= deadline:
scripts/host/ha_kodi_fireplace_rotation.py:1574:            candidates = self._cycle_candidates(
scripts/host/ha_kodi_fireplace_rotation.py:1579:        self._check_cancelled()
scripts/host/ha_kodi_fireplace_rotation.py:1581:            "source_resolution_timeout"
scripts/host/ha_kodi_fireplace_rotation.py:1588:        self, deadline: float, *, require_owned: bool, preserve_ended: bool
scripts/host/ha_kodi_fireplace_rotation.py:1596:        proof = self._owner.observe(deadline=deadline)
scripts/host/ha_kodi_fireplace_rotation.py:1618:        deadline = time.monotonic() + self._timeout
scripts/host/ha_kodi_fireplace_rotation.py:1621:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1626:                or self._cancelled.is_set()
scripts/host/ha_kodi_fireplace_rotation.py:1643:            self._preparation_cancelled = False
scripts/host/ha_kodi_fireplace_rotation.py:1645:            self._cancelled.clear()
scripts/host/ha_kodi_fireplace_rotation.py:1649:                    deadline,
scripts/host/ha_kodi_fireplace_rotation.py:1661:                    deadline,
scripts/host/ha_kodi_fireplace_rotation.py:1665:            with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1686:        self, request: dict[str, Any], deadline: float, *, new_cycle: bool
scripts/host/ha_kodi_fireplace_rotation.py:1692:            candidates = self._cycle_candidates(new_cycle=new_cycle)
scripts/host/ha_kodi_fireplace_rotation.py:1694:            self._fallback_repeat = self._auto_idle_repeat
scripts/host/ha_kodi_fireplace_rotation.py:1703:            return self._run_candidates(candidates, request, starting, deadline)
scripts/host/ha_kodi_fireplace_rotation.py:1712:                    "deadline",
scripts/host/ha_kodi_fireplace_rotation.py:1713:                    "cancelled",
scripts/host/ha_kodi_fireplace_rotation.py:1731:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1732:            if not self._cancelled.is_set():
scripts/host/ha_kodi_fireplace_rotation.py:1749:            or self._cancelled.is_set()
scripts/host/ha_kodi_fireplace_rotation.py:1772:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1786:            with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1787:                if not self._observation_current(sequence) or self._cancelled.is_set():
scripts/host/ha_kodi_fireplace_rotation.py:1791:            with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1823:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1826:            if (self._failed_request or self._cancelled.is_set()) and value["owned"]:
scripts/host/ha_kodi_fireplace_rotation.py:1839:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1902:            with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1904:            self._retire_cancelled_preparation()
scripts/host/ha_kodi_fireplace_rotation.py:1920:            with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1935:        self, method: str, params: dict[str, Any], deadline: float
scripts/host/ha_kodi_fireplace_rotation.py:1940:        return self._rpc(method, params, deadline)
scripts/host/ha_kodi_fireplace_rotation.py:1945:        deadline = time.monotonic() + 3
scripts/host/ha_kodi_fireplace_rotation.py:1946:        players = self._recovery_rpc("Player.GetActivePlayers", {}, deadline)
scripts/host/ha_kodi_fireplace_rotation.py:1956:            "Player.GetItem", {"playerid": 1, "properties": ["file"]}, deadline
scripts/host/ha_kodi_fireplace_rotation.py:1962:        self._recovery_rpc("Player.Stop", {"playerid": 1}, deadline)
scripts/host/ha_kodi_fireplace_rotation.py:1963:        remaining = self._recovery_rpc("Player.GetActivePlayers", {}, deadline)
scripts/host/ha_kodi_fireplace_rotation.py:1972:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1974:            self._cancelled.set()
scripts/host/ha_kodi_fireplace_rotation.py:1975:            self._cancel_watchdog()
scripts/host/ha_kodi_fireplace_rotation.py:1994:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:2010:            with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:2036:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:2040:            self._cancelled.set()
scripts/host/ha_kodi_fireplace_rotation.py:2051:            with self._cancel_lock:
tests/kodi_fireplace/test_weighted_cycle.py:104:    def test_local_alias_stays_first_inside_one_content_position(self) -> None:
tests/kodi_fireplace/test_weighted_cycle.py:112:        def resolve(source, _deadline) -> dict[str, Any]:
tests/kodi_fireplace/test_weighted_cycle.py:128:        def resolve(source, _deadline) -> dict[str, Any]:
tests/kodi_fireplace/test_weighted_cycle.py:135:        self.assertEqual(controller.start("fallback")["source_id"], "b")
tests/kodi_fireplace/test_weighted_cycle.py:148:        def reject(method, params, deadline) -> Any:
tests/kodi_fireplace/test_weighted_cycle.py:152:            return original(method, params, deadline)
tests/kodi_fireplace/test_weighted_cycle.py:235:        def pause_hash(stream, deadline, cancelled) -> str:
tests/kodi_fireplace/test_weighted_cycle.py:239:            return digest(stream, deadline, cancelled)
tests/kodi_fireplace/test_user_selected_catalog.py:109:    def test_owner_choice_prefers_verified_local_alias_without_online_resolution(
tests/kodi_fireplace/test_user_selected_catalog.py:119:        def resolve(source, _deadline) -> dict[str, Any]:
tests/kodi_fireplace/test_user_selected_catalog.py:124:                "available local cache must precede its online alias",
tests/kodi_fireplace/test_user_selected_catalog.py:158:            sources, resolver=lambda _source, _deadline: {"file": str(self.media)}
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


 exited 2 in 0ms:
        self._required_file = {
            self._active.get("file_hash"),
            self._active.get("open_hash"),
        }

    def start(
        self,
        request_id: str | None = None,
        *,
        automatic: tuple[int, int, str | None] | None = None,
        require_owned: bool = False,
        intent_id: str | None = None,
    ) -> dict[str, Any]:
        """Admit one explicit command and select a distinct progressing source."""
        request_id = uuid4().hex if request_id is None else request_id
        if not isinstance(request_id, str) or not REQUEST_ID.fullmatch(request_id):
            error_message = "invalid_request_id"
            raise self.Error(error_message)
        deadline = time.monotonic() + self._timeout
        # Only another admitted launch is busy. A bounded monitor/stop operation
        # may finish first; it must not randomly reject the next voice command.
        with self._cancel_lock:
            if automatic is not None and (
                automatic[0] != self._intent_seq
                or automatic[1] != self._manual_epoch
                or self._stop_requested
                or self._cancelled.is_set()
            ):
                error_message = "playback_changed"
                raise self.Error(error_message)
            if self._launch_admitted:
                error_message = "busy"
                raise self.Error(error_message)
            self._launch_admitted = True
            self._automatic_epoch = automatic[1] if automatic else None
            self._auto_idle_repeat = automatic[2] if automatic else None
            if automatic is None:
                self._session_recoveries = 0
            self._intent_seq += 1
            self._launch_sequence = self._intent_seq
            self._stopping_identity = self._confirmed_power_stop = None
            self._stop_requested = False
            self._power_fenced = False
            self._preparation_cancelled = False
            self._preparation_retired = False
            self._cancelled.clear()
        try:
            with self._lock:
                self._require_current_ownership(
                    deadline,
                    require_owned=require_owned,
                    preserve_ended=automatic is not None,
                )
                return self._start_request(
                    {
                        "request_id": request_id,
                        "intent_id": (intent_id or request_id)
                        if automatic is not None
                        else request_id,
                        "launch_started_at": utc(),
                    },
                    deadline,
                    new_cycle=automatic is None and not require_owned,
                )
        finally:
            with self._cancel_lock:
                self._launch_admitted = False
                self._automatic_epoch = None
                self._auto_idle_repeat = None
                self._required_file = None
                self._stopping_identity = None
            self._settle_power_shutdown()
            if self._active is not None:
                # A rejected replacement must not orphan the existing timer's
                # previous intent sequence while the same recording continues.
                self._schedule_watchdog(self._active)
            # A callback may arrive while launch owns the lock. Wake only after
            # admission closes so the real worker can settle the queued evidence.
            self._wake.set()
            self.start_monitor()

    def next(self, request_id: str | None = None) -> dict[str, Any]:
        """Replace only the fireplace that still owns the current native video."""
        return self.start(request_id, require_owned=True)

    def _start_request(
        self, request: dict[str, Any], deadline: float, *, new_cycle: bool
    ) -> dict[str, Any]:
        # Keep admitted errors inside correlated failure publication.
        try:
            if self._closing.is_set() or self._load_error:
                raise self.Error(self._load_error or "stopped")  # noqa: TRY301
            candidates = self._cycle_candidates(new_cycle=new_cycle)
            self._failed_request = False
            self._fallback_repeat = self._auto_idle_repeat
            self._launching, self._opening = True, False
            if not candidates:
                error_message = self._no_source_error()
                raise self.Error(error_message)  # noqa: TRY301
            starting = {**self._empty(), **request, "state": "starting"}
            self._publish(starting)
            self._pending = None
            self._store()
            return self._run_candidates(candidates, request, starting, deadline)
        except self.Error as error:
            self._failure(
                request,
                str(error),
                uncertain=str(error)
                in {
                    "open_unconfirmed",
                    "stop_unconfirmed",
                    "deadline",
                    "cancelled",
                    "playback_changed",
                },
            )
            raise
        except Exception as error:
            self._failure(request, "start_unconfirmed", uncertain=True)
            error_message = "start_unconfirmed"
            raise self.Error(error_message) from error
        finally:
            self._launching = self._opening = False

    def _recover_prepared(self) -> None:
        if self._pending is None or self._pending.get("phase") not in {
            "preparing",
            "prepared",
        }:
            return
        with self._cancel_lock:
            if not self._cancelled.is_set():
                previous_attempt = (
                    self._active.get("attempt_id") if self._active else None
                )
                self._write_generation(previous_attempt or str(uuid4()))
        self._pending = None
        self._store()

    def _observation_current(self, sequence: int) -> bool:
        return sequence == self._intent_seq and not self._launch_admitted

    def _observed_success(
        self, value: dict[str, Any], sequence: int
    ) -> dict[str, Any] | None:
        identity = self._matched
        if (
            not self._observation_current(sequence)
            or self._cancelled.is_set()
            or self._closing.is_set()
            or not value["owned"]
            or value["state"] != "playing"
            or not value["progressing"]
            or identity is None
            or not identity.get("attempt_id")
        ):
            return None
        if identity is not self._pending and (
            self._pending is not None or identity is not self._active
        ):
            return None
        if self._failed_request and self.status()["request_id"] != identity.get(
            "request_id"
        ):
            return None
        return identity

    def _recover_observed_success(
        self, proof: dict[str, Any], sequence: int
    ) -> dict[str, Any]:
        value = self._proof(proof)
        with self._cancel_lock:
            identity = self._observed_success(value, sequence)
            if identity is None:
                return proof
        if identity is self._active and not self._failed_request:
            generation = json.loads(self._generation.read_text())
            if generation.get("request_id") == identity["attempt_id"]:
                return proof
        previous = self._active, self._pending, self._last_source
        promoted, committed = identity is self._pending, False
        try:
            if promoted:
                self._promote()
            # Admission stays responsive while durable storage and native reads run.
            with self._cancel_lock:
                if not self._observation_current(sequence) or self._cancelled.is_set():
                    return proof
            latest = self._owner.observe()
            value = self._proof(latest)
            with self._cancel_lock:
                confirmed = self._observed_success(value, sequence)
                if (
                    confirmed is not None
                    and confirmed.get("attempt_id") == identity["attempt_id"]
                ):
                    self._write_generation(identity["attempt_id"])
                    self._failed_request = False
                    self._publish(value)
                    committed = True
            return latest
        finally:
            if promoted and not committed:
                self._active, self._pending, self._last_source = previous
                self._store()

    def _finish_observation(
        self, proof: dict[str, Any], sequence: int
    ) -> dict[str, Any]:
        if not self._settlement_still_current(proof):
# Copyright (C) 2026 alex-mextner
"""Shared household media ordering and discovery, with separate content profiles."""

from __future__ import annotations

import html
import json
import math
import random
import re
import urllib.parse
from collections import deque
from typing import TYPE_CHECKING, Any, NamedTuple, TypeVar

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator, Mapping

VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
CHANNEL_ID = re.compile(r"UC[A-Za-z0-9_-]{22}")
GUINEA_MIN_SECONDS = 60
GUINEA_MAX_SECONDS = 40 * 60
GUINEA_MIN_WIDTH = 1920
GUINEA_TOPIC = re.compile(
    r"guinea\s*pig|cavy|cavies|морск\w*\s+свин|モルモット", re.IGNORECASE
)
GUINEA_BAD = re.compile(
    r"cat\s*tv|for cats|for dogs|to watch|music|jazz|lo-?fi|piano|sleep sounds|"
    r"\b360\b|\bvr\b|#?shorts|"
    r"\bai\b|how to|tips|care guide|guide|mistakes|facts|things you|review|"
    r"unboxing|diy|cage set ?up|"
    r"vet\b|sick|died|death|rip\b|vlog|q ?& ?a|storytime|reacts?|reaction|tier list|"
    r"hamster|rabbit|bunn|mouse|mice|bird|squirrel|turtle|live\s*cam|livestream",
    re.IGNORECASE,
)
NEGATIVE_AUDIO = re.compile(
    r"\bno\s+(music|talking|narration|voice|voices|ads|bgm)\b|без\s+(музыки|слов)",
    re.IGNORECASE,
)


GUINEA_TRUSTED_CHANNELS = {
    "Cavy Calm": "UCeatBLZ56lGmcBisvlIoWPw",
    "GuineaDad": "UCBnD6FWitIakVK8ID-QGT1A",
    "Animal ASMR": "UCOBZeasbz1kDUCSuQNUIcaw",
    "It's Pigs!": "UCVHZ6YNaSLE8fBiKMlIhPDA",
    "phoenixrisingharley": "UCtGPSSkGUMmC--gahwOUT3Q",
    "I C Cinnamon": "UCXX2GlzI3xPjp4dwtC1uTCw",
    "Yummy Celino": "UCc14t-crYpOSUoqJM8k9bLA",
}


class DiscoveryProfile(NamedTuple):
    """Keep source-specific requests and ranking separate from shared mechanics."""

    name: str
    queries: tuple[str, ...]
    channels: tuple[str, ...] = ()
    seeds: tuple[str, ...] = ()
    trusted_channel_ids: frozenset[str] = frozenset()
    four_k_search: bool = False
    maximum_additions: int = 6


GUINEA_PIGS = DiscoveryProfile(
    name="guinea-pigs",
    queries=(
        "guinea pigs eating 4k",
        "guinea pigs asmr 4k",
        "guinea pigs eating asmr no talking",
        "guinea pigs popcorning 4k",
        "guinea pigs playing 4k",
        "guinea pig eating vegetables 4k",
        "baby guinea pigs 4k",
        "морские свинки едят 4k",
    ),
    trusted_channel_ids=frozenset(GUINEA_TRUSTED_CHANNELS.values()),
    four_k_search=True,
    maximum_additions=2,
)
FIREPLACES = DiscoveryProfile(
    name="fireplaces",
    queries=(
        "real fireplace room no loop camera recording",
        "English pub fireplace real fire no music",
        "cabin fireplace full room real recording",
    ),
    channels=("UCZpe0xr8vHFKI7JgPH29xGg", "UCflxoE14C6zalJV8s4UXJJA"),
    seeds=("WEwmnDa2s9k", "nHLrPFCkhN4", "q87NJ-696WM"),
)


def mapping(value: Any) -> dict[str, Any]:
    """Treat unrecognized public-page containers as missing metadata."""
    return value if isinstance(value, dict) else {}


def objects(value: Any) -> Iterator[dict[str, Any]]:
    """Visit page objects in provider order without evaluating JavaScript."""
    pending = deque([value])
    while pending:
        item = pending.popleft()
        if isinstance(item, dict):
            yield item
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)


def embedded(page: str, marker: str) -> dict[str, Any]:
    """Read an embedded JSON assignment with the standard parser."""
    position = page.find(marker)
    if position < 0:
        return {}
    value, _ = json.JSONDecoder().raw_decode(page[position + len(marker) :].lstrip())
    return mapping(value)


def index_sources(profile: DiscoveryProfile) -> list[str]:
    """Keep fixed operator feeds and the profile's original search queries."""
    feeds = [
        "https://www.youtube.com/feeds/videos.xml?channel_id=" + channel
        for channel in profile.channels
    ]
    suffix = "&sp=EgJwAQ%3D%3D" if profile.four_k_search else ""
    return feeds + [
        "https://www.youtube.com/results?hl=en&search_query="
        + urllib.parse.quote(query)
        + suffix
        for query in profile.queries
    ]


def renderer_text(value: Any) -> str:
    """Treat incomplete provider text as unavailable, never a fabricated title."""
    runs = mapping(value).get("runs", [])
    if not isinstance(runs, list) or any(
        not isinstance(mapping(row).get("text"), str) for row in runs
    ):
        return ""
    return "".join(row["text"] for row in runs).strip()


def result_items(
    initial: dict[str, Any], origin: str, *, limit: int | None = 12
) -> list[dict[str, str]]:
    """Read both observed search layouts and deduplicate one index."""
    found = {}
    for obj in objects(initial):
        video, lockup = (
            mapping(obj.get("videoRenderer")),
            mapping(obj.get("lockupViewModel")),
        )
        ident = video.get("videoId") or lockup.get("contentId") or ""
        if not isinstance(ident, str) or VIDEO_ID.fullmatch(ident) is None:
            continue
        title = renderer_text(video.get("title"))
        metadata = mapping(
            mapping(lockup.get("metadata")).get("lockupMetadataViewModel")
        )
        fallback = mapping(metadata.get("title")).get("content")
        if not title and isinstance(fallback, str):
            title = fallback.strip()
        channel = renderer_text(video.get("ownerText"))
        found.setdefault(
            ident,
            {"id": ident, "title": title, "channel": channel, "origin": origin},
        )
    return list(found.values())[:limit]


def _recognized_empty_search(initial: dict[str, Any]) -> bool:
    """Accept explicit empty results or recognized non-video search results."""
    for obj in objects(initial):
        if mapping(obj.get("channelRenderer")).get("channelId"):
            return True
        if mapping(obj.get("playlistRenderer")).get("playlistId"):
            return True
        value = mapping(mapping(obj.get("messageRenderer")).get("text"))
        text = renderer_text(value) or value.get("simpleText", "")
        if isinstance(text, str) and text.casefold().strip().startswith(
            ("no results found", "no results for")
        ):
            return True
    return False


def _search_results(body: str, url: str, limit: int | None) -> list[dict[str, str]]:
    """Separate provider errors and incomplete roots from empty results."""
    initial = embedded(body, "ytInitialData =")
    rows = result_items(initial, url, limit=None)
scripts/host/ha_kodi_fireplace_rotation.py:347:        self._lock, self._snapshot_lock = threading.RLock(), threading.Lock()
scripts/host/ha_kodi_fireplace_rotation.py:350:        self._cancel_lock = threading.Lock()
scripts/host/ha_kodi_fireplace_rotation.py:351:        self._monitor_lock = threading.Lock()
scripts/host/ha_kodi_fireplace_rotation.py:598:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:635:    def _check_cancelled(self) -> None:
scripts/host/ha_kodi_fireplace_rotation.py:674:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:678:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:698:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:719:            with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:751:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:755:    def _cancel_attempt(self) -> None:
scripts/host/ha_kodi_fireplace_rotation.py:756:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:938:            with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1023:    def _candidates(self, *, automatic: bool | None = None) -> list[dict[str, Any]]:
scripts/host/ha_kodi_fireplace_rotation.py:1190:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1203:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1223:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1407:                with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1621:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1665:            with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1731:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1772:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1786:            with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1791:            with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1823:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1839:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1902:            with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1920:            with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1972:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:1994:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:2010:            with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:2036:        with self._cancel_lock:
scripts/host/ha_kodi_fireplace_rotation.py:2051:            with self._cancel_lock:
scripts/host/ha_kodi_fireplace_policy.py:208:    def eligible(self, source: dict[str, Any], *, cooldown: bool = True) -> bool:
scripts/host/ha_kodi_fireplace_policy.py:216:    def replace_cycle(self, contents: list[str]) -> None:
scripts/host/ha_kodi_fireplace_policy.py:229:    def consume(self, content: str) -> None:
scripts/host/ha_kodi_fireplace_policy.py:259:    def remember(
scripts/host/ha_kodi_fireplace_policy.py:393:    def remember(self, path: Path, digest: str, stamp: dict[str, int]) -> None:
pytest.ini
tests/chatgpt_native/conftest.py
tests/physical_desktop/conftest.py
tests/custom_components/entity_note/conftest.py

exec
/bin/bash -lc 'cat tests/kodi_fireplace/test_weighted_cycle.py && cat tests/kodi_fireplace/test_ambient_order.py' in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
exec
/bin/bash -lc "sed -n '620,765p' scripts/host/ha_kodi_fireplace_rotation.py && sed -n '1010,1080p' scripts/host/ha_kodi_fireplace_rotation.py && sed -n '195,280p' scripts/host/ha_kodi_fireplace_policy.py && rg -n -A 58 '"'^def weighted_order'"' scripts/host/ha_host_ambient_media.py && cat pytest.ini && rg --files tests/kodi_fireplace | head -40 && command -v python3 && command -v pytest && cat /home/ultra/.codex/skills/shell-timeouts/SKILL.md" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 0ms:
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
# Copyright (C) 2026 alex-mextner
"""Exercise the shared household algorithm through the actual host route."""

import http.client
import json
import random
import threading
import unittest
from unittest.mock import patch

import test_manifest_http as fixture

bridge = fixture.bridge
ambient = bridge._ambient


class WeightedOrderControls(unittest.TestCase):
    """The deployed guinea rule favours less-shown content without replacement."""

    def test_rare_recording_wins_more_than_unweighted_shuffle(self) -> None:
        generator = random.Random(1729)  # noqa: S311 - deterministic media sampling
        ids = ["rare", "frequent"]
        first = [
            ambient.weighted_order(
                ids, {"rare": 0, "frequent": 9}, identity=str, draw=generator.random
            )[0]
            for _ in range(1000)
        ]
        # Exact probability is about 0.969; these bounds reject an ordinary shuffle.
        self.assertGreater(first.count("rare"), 940)
        self.assertLess(first.count("rare"), 990)

    def test_identity_deduplication_uses_one_draw_and_keeps_each_item_once(
        self,
    ) -> None:
        calls = []

        def draw() -> float:
            calls.append(True)
            return 0.5

        result = ambient.weighted_order(
            ["a", "a", "b"], {"a": 8, "b": 0}, identity=str, draw=draw
        )
        self.assertEqual(result, ["b", "a"])
        self.assertEqual(len(calls), 2)

    def test_invalid_counts_and_draws_do_not_create_an_order(self) -> None:
        for count in (-1, True, 1.5, "1", ambient.MAX_SHOWS + 1):
            with self.subTest(count=count), self.assertRaises(ValueError):
                ambient.weighted_order(["a"], {"a": count}, identity=str)
        for value in (0, 1, float("nan"), True):
            with self.subTest(draw=value), self.assertRaises(ValueError):
                ambient.weighted_order(
                    ["a"], {}, identity=str, draw=lambda value=value: value
                )

    def test_preference_multiplier_biases_without_forcing_a_hard_priority(self) -> None:
        counts = {"normal": 0, "favorite": 0}
        weights = {"favorite": 2}
        self.assertEqual(
            ambient.weighted_order(
                ["normal", "favorite"],
                counts,
                identity=str,
                multipliers=weights,
                draw=lambda: 0.5,
            ),
            ["favorite", "normal"],
        )
        draws = iter([0.9, 0.1])
        self.assertEqual(
            ambient.weighted_order(
                ["normal", "favorite"],
                counts,
                identity=str,
                multipliers=weights,
                draw=lambda: next(draws),
            ),
            ["normal", "favorite"],
        )
        for value in (0, -1, True, float("inf"), float("nan")):
            with self.subTest(multiplier=value), self.assertRaises(ValueError):
                ambient.weighted_order(
                    ["favorite"], counts, identity=str, multipliers={"favorite": value}
                )


class AmbientOrderHTTP(unittest.TestCase):
    """Use real authenticated dispatch with forbidden actuator callbacks."""

    def setUp(self) -> None:
        self.token = patch.object(bridge.Handler, "token", "ambient-fixture")
        self.token.start()
        self.addCleanup(self.token.stop)
        self.rpc = patch.object(
            bridge, "kodi_jsonrpc", side_effect=AssertionError("No Kodi request")
        )
        self.rpc.start()
        self.addCleanup(self.rpc.stop)
        self.server = bridge.ThreadingHTTPServer(("127.0.0.1", 0), bridge.Handler)
        self.thread = threading.Thread(
            target=lambda: self.server.serve_forever(poll_interval=0.01), daemon=True
        )
        self.thread.start()
        self.addCleanup(self.close)

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def request(self, body, *, token=True, headers=None) -> tuple[int, dict]:
        values = dict(headers or {})
        if token:
            values["X-HA-Host-Token"] = "ambient-fixture"
        client = http.client.HTTPConnection(
            "127.0.0.1", self.server.server_port, timeout=2
        )
        try:
            client.request("POST", "/media/ambient/order", body=body, headers=values)
            response = client.getresponse()
            return response.status, json.loads(response.read())
        finally:
            client.close()

    def test_real_route_returns_weighted_permutation_without_side_effects(self) -> None:
        rows = [
            {"id": "source00001", "n": 9},
            {"id": "source00002", "n": 0},
            {"id": "source00001", "n": 0},
        ]
        with patch.object(ambient.random, "randrange", return_value=50000):
            status, result = self.request(json.dumps({"items": rows}))
        self.assertEqual(status, 200)
        self.assertEqual(
            result,
            {
                "ok": True,
                "protocol": 1,
                "order": [{"id": "source00002", "n": 0}, {"id": "source00001", "n": 9}],
            },
        )

    def test_existing_auth_and_bounded_body_are_checked_before_computation(
        self,
    ) -> None:
        with patch.object(
            ambient, "order_request", wraps=ambient.order_request
        ) as order:
            status, _ = self.request('{"items":[]}', token=False)
            self.assertEqual(status, 403)
            status, _ = self.request(b"{}", headers={"Content-Length": "32769"})
            self.assertEqual(status, 400)
            order.assert_not_called()
        for value in (
            [],
            {"items": [{"id": "bad", "n": 1}]},
            {"items": [{"id": "source00001", "n": True}]},
            {"items": [], "url": "unexpected"},
        ):
            status, result = self.request(json.dumps(value))
            self.assertEqual(status, 400)
            self.assertFalse(result["ok"])

 exited 1 in 0ms:
    def _asset_check(self) -> None:
        if (
            not self._target
            or not self._pending
            or file_hash(self._target["file"]) != self._pending["file_hash"]
        ):
            error_message = "selection_unverified"
            raise self.Error(error_message)
        stamp = self._target.get("local_stamp")
        if stamp is not None and not _policy.local_identity_matches(
            Path(self._target["file"]), stamp
        ):
            error_message = "asset_changed"
            raise self.Error(error_message)

    def _check_cancelled(self) -> None:
        if (
            self._closing.is_set()
            or self._cancelled.is_set()
            or (
                self._automatic_epoch is not None
                and self._automatic_epoch != self._manual_epoch
            )
        ):
            error_message = "cancelled"
            raise self.Error(error_message)

    def _write_generation(self, attempt_id: str) -> None:
        self._write_state(
            self._generation,
            {
                "request_id": attempt_id,
                "cancelled": self._stop_requested,
                "intent_seq": self._intent_seq,
                **(
                    {"preparation_cancelled": True}
                    if self._preparation_cancelled
                    else {}
                ),
            },
        )

    def _preparation_identity(self) -> str | None:
        if (
            self._cancelled.is_set()
            or self._opening
            or (self._pending and self._pending.get("phase") == "opening")
            or not (self._launch_admitted or self._pending)
        ):
            return None
        return f"{self._preparation_epoch}:{self._intent_seq}"

    def preparation_identity(self) -> str | None:
        """Read the current preparation independently of fireplace-only load errors."""
        with self._cancel_lock:
            return self._preparation_identity()

    def _retire_cancelled_preparation(self) -> None:
        with self._cancel_lock:
            if (
                not self._preparation_cancelled
                or self._stop_requested
                or self._preparation_retired
            ):
                return
            if self._pending and self._pending.get("phase") == "opening":
                # This cannot be produced by the synchronized pre-Open boundary.
                # Preserve ambiguous durable media rather than deleting its identity.
                self._load_error = "preparation_cancellation_conflict"
                return
            self._pending = self._target = None
            self._store()
            active = self._active.get("attempt_id") if self._active else None
            self._write_generation(active or str(uuid4()))
            self._preparation_retired = True

    def cancel_preparation(self, expected_identity: str | None) -> bool:
        """Fence only the captured preparation and preserve active playback delivery."""
        with self._cancel_lock:
            if (
                expected_identity is None
                or expected_identity != self._preparation_identity()
            ):
                return False
            self._intent_seq += 1
            sequence = self._intent_seq
            self._preparation_cancelled = True
            self._preparation_retired = False
            self._cancelled.set()
            # Persist before waiting: restart cannot revive this preparation.
            # This flag deliberately does not set the explicit Stop intent.
            self._write_generation(str(uuid4()))
        if not self._lock.acquire(blocking=False):
            # The durable fence is already authoritative. The resolver may still
            # be reaping its child; observation retires its local preparation
            # after the lock is released, without cancelling the next owner.
            self.request_observation()
            return True
        try:
            with self._cancel_lock:
                if self._intent_seq != sequence:
                    return False
            self._retire_cancelled_preparation()
            return True
        finally:
            self._lock.release()

    def _publish_delivery(self) -> None:
        """Expose durable delivery leases without taking the resolver lock."""
        rows = []
        if self._active is not None:
            rows.append({**self._active, "phase": "active"})
        if self._delivery_ended is not None:
            ended = {**self._delivery_ended, "phase": "ended"}
            rows = [
                row for row in rows if row.get("attempt_id") != ended.get("attempt_id")
            ]
            rows.append(ended)
        if self._pending is not None and self._pending.get("phase") == "opening":
            rows.append(dict(self._pending))
        for row in rows:
            row.setdefault("intent_id", row.get("request_id"))
        with self._snapshot_lock:
            self._delivery_snapshot = rows

    def delivery_identities(self) -> list[dict[str, Any]]:
        """Read durable delivery identities without waiting for preparation."""
        with self._snapshot_lock:
            return [dict(row) for row in self._delivery_snapshot]

    def _set_generation(self, attempt_id: str) -> None:
        with self._cancel_lock:
            self._check_cancelled()
            self._write_generation(attempt_id)

    def _cancel_attempt(self) -> None:
        with self._cancel_lock:
            self._write_generation(str(uuid4()))

    def _check_deadline(self, deadline: float) -> None:
        self._check_cancelled()
        if time.monotonic() >= deadline:
            error_message = "deadline"
            raise self.Error(error_message)

    def _reset_prepared_open(self) -> None:
        if self._catalog_loader is not None:
            try:
                sources = self._catalog_loader()
            except (OSError, ValueError, TypeError, AttributeError) as error:
                error_message = "catalog_unavailable"
                raise self.Error(error_message) from error
            self._sources = sources
            self._ids.update(source["id"] for source in sources)

    def _approved_sources(self) -> list[dict[str, Any]]:
        self._refresh_catalog()
        return [source for source in self._sources if _policy.admitted(source)]

    def _candidates(self, *, automatic: bool | None = None) -> list[dict[str, Any]]:
        if automatic is None:
            automatic = self._automatic_epoch is not None
        approved = self._approved_sources()
        excluded = {
            value.get("content_id", value["source_id"])
            for value in (self._active, self._pending)
            if value is not None
        }
        # Manual commands may cycle the recordings, but an alternate upload or
        # cache alias must never turn the last recording into apparent variety.
        last_content = self._last_recording_content()
        if last_content is not None:
            stamp = self._policy.history.get(last_content)
            if stamp is None or self._policy.clock() - stamp < _policy.REPLAY_INTERVAL:
                excluded.add(last_content)
        eligible = [
            source
            for source in approved
            if source["content_id"] not in excluded
            and self._policy.eligible(source, cooldown=automatic)
        ]
        if not automatic:
            eligible = self._prefer_other_recording(eligible, last_content)
        return eligible

    def _last_recording_content(self) -> str | None:
        """Map the durable previous source to its shared footage identity."""
        previous = next(
            (item for item in self._sources if item["id"] == self._last_source), None
        )
        return previous.get("content_id", previous["id"]) if previous else None

    @staticmethod
    def _prefer_other_recording(
        eligible: list[dict[str, Any]], last_content: str | None
    ) -> list[dict[str, Any]]:
        """Keep manual footage distinct even after a long quiet gap."""
        # Choose an available alternative before applying favorite weighting.
        alternatives = [
            source for source in eligible if source["content_id"] != last_content
        ]
        return alternatives or eligible

    def _content_multiplier(self, content: str) -> float:
        """Apply an explicit preference to the recording and all local aliases."""
        selected = any(
            _policy.admitted(source)
            and source["content_id"] == content
            and _policy.user_selected(source)
            for source in self._sources
        )
        default = "favorite" if selected else "normal"
        favorite = self._policy.preferences.get(content, default) == "favorite"
        return 2.0 if favorite else 1.0

    def _draw_cycle(self, contents: list[str]) -> list[str]:
        """Draw the shared weighted order without reordering its result."""
        """Atomically retain both preferences and recording cooldowns."""
        self.writer(
            self.path,
            {
                "version": 1,
                "history": self.history,
                "preferences": self.preferences,
                "shows": self.shows,
                "last_counted_attempt": self.last_counted_attempt,
                "cycle": self.cycle,
            },
        )

    def eligible(self, source: dict[str, Any], *, cooldown: bool = True) -> bool:
        """Apply exclusion and, for automation, the recording cooldown."""
        content = source["content_id"]
        stamp = self.history.get(content)
        return self.preferences.get(content) != "exclude" and (
            not cooldown or stamp is None or self.clock() - stamp >= REPLAY_INTERVAL
        )

    def replace_cycle(self, contents: list[str]) -> None:
        """Persist one permutation before preparing any of its recordings."""
        if not self._valid_cycle(contents):
            error_message = "invalid_rotation_cycle"
            raise ValueError(error_message)
        previous = self.cycle
        self.cycle = list(contents)
        try:
            self.save()
        except Exception:
            self.cycle = previous
            raise

    def consume(self, content: str) -> None:
        """Advance past an unavailable recording without inventing a show."""
        if content in self.cycle:
            self.replace_cycle([item for item in self.cycle if item != content])

    def record_started(self, content: str, attempt: str) -> bool:
        """Count one native-confirmed generation with atomic crash deduplication."""
        if not CONTENT_ID.fullmatch(content) or not self._valid_attempt(attempt):
            error_message = "invalid_native_count"
            raise ValueError(error_message)
        if self.last_counted_attempt.get(content) == attempt:
            return False
        previous_count = self.shows.get(content)
        previous_attempt = self.last_counted_attempt.get(content)
        self.shows[content] = min(MAX_SHOWS, (previous_count or 0) + 1)
        self.last_counted_attempt[content] = attempt
        try:
            self.save()
        except Exception:
            for target, previous in (
                (self.shows, previous_count),
                (self.last_counted_attempt, previous_attempt),
            ):
                if previous is None:
                    target.pop(content, None)
                else:
                    target[content] = previous
            raise
        return True

    def remember(
        self, content: str, *, consume: bool = False
    ) -> tuple[float | None, str, list[str] | None]:
        """Reserve footage durably; retain a token for proven no-dispatch rollback."""
        previous = self.history.get(content)
        token = uuid4().hex
        self.history[content] = self.clock()
        previous_cycle = list(self.cycle) if consume else None
        if consume:
            self.cycle = [item for item in self.cycle if item != content]
        self._reservations[content] = token
        try:
            self.save()
        except Exception:
            self._restore_history(content, previous)
            if previous_cycle is not None:
                self.cycle = previous_cycle
            self._reservations.pop(content, None)
            raise
        return previous, token, previous_cycle

    def _restore_history(self, content: str, previous: float | None) -> None:
396:def weighted_order(  # noqa: UP047 - keep standalone host Python compatibility
397-    items: Iterable[Item],
398-    shows: Mapping[str, int],
399-    *,
400-    identity: Callable[[Item], str],
401-    multipliers: Mapping[str, float] | None = None,
402-    draw: Callable[[], float] = _uniform,
403-) -> list[Item]:
404-    """
405-    Order distinct recordings by 1/(1+shows)^1.5 without replacement.
406-
407-    Efraimidis-Spirakis keys are log(U) * (1+shows)^1.5, descending.
408-    Optional positive multipliers apply caller-owned preferences to the weight.
409-    The caller owns eligibility, counts, persistence and playback confirmation.
410-    """
411-    ranked, seen = [], set()
412-    for item in items:
413-        ident = identity(item)
414-        if not isinstance(ident, str) or not ident:
415-            message = "Invalid media identity"
416-            raise ValueError(message)
417-        if ident in seen:
418-            continue
419-        seen.add(ident)
420-        key = _weighted_key(ident, shows, multipliers, draw)
421-        ranked.append((key, item))
422-    ranked.sort(key=lambda row: row[0], reverse=True)
423-    return [item for _, item in ranked]
424-
425-
426-MAX_ORDER_ITEMS = 512
427-
428-
429-def order_request(payload: dict[str, Any]) -> dict[str, Any]:
430-    """Return a bounded pure permutation for the existing guinea HA script."""
431-    items = payload.get("items")
432-    if (
433-        set(payload) != {"items"}
434-        or not isinstance(items, list)
435-        or len(items) > MAX_ORDER_ITEMS
436-    ):
437-        message = "Invalid ambient order request"
438-        raise ValueError(message)
439-    counts = {}
440-    for row in items:
441-        if (
442-            not isinstance(row, dict)
443-            or set(row) != {"id", "n"}
444-            or not isinstance(row["id"], str)
445-            or VIDEO_ID.fullmatch(row["id"]) is None
446-            or type(row["n"]) is not int
447-            or not 0 <= row["n"] <= MAX_SHOWS
448-        ):
449-            message = "Invalid ambient order item"
450-            raise ValueError(message)
451-        counts[row["id"]] = max(counts.get(row["id"], 0), row["n"])
452-    rows = [{"id": ident, "n": count} for ident, count in counts.items()]
453-    return {
454-        "protocol": 1,
[pytest]
asyncio_mode = auto
asyncio_default_fixture_loop_scope = function
tests/kodi_fireplace/source_fixtures.py
tests/kodi_fireplace/test_phone_cast_host.py
tests/kodi_fireplace/test_phone_review_regressions.py
tests/kodi_fireplace/test_airplay_coordinator.py
tests/kodi_fireplace/test_phone_native_backend.py
tests/kodi_fireplace/test_fireplace_progress_budget.py
tests/kodi_fireplace/test_phone_cast_adapter.py
tests/kodi_fireplace/test_phone_native_lifecycle.py
tests/kodi_fireplace/test_local_asset_attestation.py
tests/kodi_fireplace/test_startup_read_reconciliation.py
tests/kodi_fireplace/test_airplay_bridge.py
tests/kodi_fireplace/test_kodi_prestart.py
tests/kodi_fireplace/test_owned_playback.py
tests/kodi_fireplace/test_phone_artifact_gate.py
tests/kodi_fireplace/test_native_events_addon.py
tests/kodi_fireplace/test_listener_readiness.py
tests/kodi_fireplace/test_native_startup_budget.py
tests/kodi_fireplace/test_preparation_budget.py
tests/kodi_fireplace/test_readiness_legacy_lease.py
tests/kodi_fireplace/test_phone_bundle_import.py
tests/kodi_fireplace/test_phone_bridge.py
tests/kodi_fireplace/test_weighted_cycle.py
tests/kodi_fireplace/test_rotation.py
tests/kodi_fireplace/test_restoration_return.py
tests/kodi_fireplace/test_source_admission.py
tests/kodi_fireplace/test_phone_http.py
tests/kodi_fireplace/test_native_start_reconciliation.py
tests/kodi_fireplace/test_user_selected_catalog.py
tests/kodi_fireplace/test_phone_pairing_ui.py
tests/kodi_fireplace/test_fresh_status.py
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
/usr/bin/python3

exec
/bin/bash -lc "rg -n '(def test_|SourceUnavailable|source_resolution_timeout|deadline|resolver|final|fallback)' tests/kodi_fireplace/test_rotation_dispatch_boundaries.py tests/kodi_fireplace/test_startup_cancellation.py tests/kodi_fireplace/test_native_startup_budget.py tests/kodi_fireplace/test_fireplace_progress_budget.py && rg --files -g '*rig*' -g '*rdc*' -g '*spec*' docs . | head -60 && git diff --check && python3 --version" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
exec
/bin/bash -lc "cat /home/ultra/.agents/skills/dev/SKILL.md && sed -n '1,205p' tests/kodi_fireplace/test_rotation.py && cat tests/kodi_fireplace/test_preparation_budget.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 0ms:
tests/kodi_fireplace/test_fireplace_progress_budget.py:1:"""Share the launch deadline while allowing a cold HD stream to start."""
tests/kodi_fireplace/test_fireplace_progress_budget.py:23:        self.deadlines: list[tuple[str, float, float]] = []
tests/kodi_fireplace/test_fireplace_progress_budget.py:32:    def clocked_rpc(self, method, params, deadline) -> Any:
tests/kodi_fireplace/test_fireplace_progress_budget.py:33:        self.deadlines.append((method, self.now, deadline))
tests/kodi_fireplace/test_fireplace_progress_budget.py:34:        result = self.native_rpc(method, params, deadline)
tests/kodi_fireplace/test_fireplace_progress_budget.py:55:    def test_cold_video_progress_after_three_seconds_is_not_stopped(self) -> None:
tests/kodi_fireplace/test_fireplace_progress_budget.py:70:    def test_stalled_first_source_leaves_budget_for_delayed_second(self) -> None:
tests/kodi_fireplace/test_fireplace_progress_budget.py:74:            proof = controller.start("fallback-with-progress-budget")
tests/kodi_fireplace/test_fireplace_progress_budget.py:89:    def test_final_candidate_uses_remaining_global_progress_budget(self) -> None:
tests/kodi_fireplace/test_fireplace_progress_budget.py:96:            self.deadlines.clear()
tests/kodi_fireplace/test_fireplace_progress_budget.py:103:                    "Final cold source was stopped before its global deadline: "
tests/kodi_fireplace/test_fireplace_progress_budget.py:120:            for method, observed, _ in self.deadlines
tests/kodi_fireplace/test_fireplace_progress_budget.py:126:    def test_only_eligible_source_uses_remaining_global_progress_budget(self) -> None:
tests/kodi_fireplace/test_fireplace_progress_budget.py:146:                    "Only cold source was stopped before its global deadline: "
tests/kodi_fireplace/test_fireplace_progress_budget.py:159:    def test_stalled_candidates_remain_inside_global_deadline(self) -> None:
tests/kodi_fireplace/test_fireplace_progress_budget.py:173:        for method, observed, deadline in self.deadlines:
tests/kodi_fireplace/test_fireplace_progress_budget.py:176:                self.assertLessEqual(deadline, 108.0)
tests/kodi_fireplace/test_fireplace_progress_budget.py:178:                self.assertLessEqual(deadline, 116.0)
tests/kodi_fireplace/test_fireplace_progress_budget.py:181:    def test_new_stop_cancels_during_extended_progress_wait(self) -> None:
tests/kodi_fireplace/test_fireplace_progress_budget.py:211:        finally:
tests/kodi_fireplace/test_startup_cancellation.py:144:    def test_projector_off_cancels_activating_unit_without_jsonrpc(self) -> None:
tests/kodi_fireplace/test_startup_cancellation.py:157:    def test_still_activating_is_not_reported_as_stopped(self) -> None:
tests/kodi_fireplace/test_startup_cancellation.py:168:    def test_active_unit_keeps_existing_graceful_shutdown(self) -> None:
tests/kodi_fireplace/test_startup_cancellation.py:177:    def test_start_completing_during_status_read_uses_graceful_shutdown(self) -> None:
tests/kodi_fireplace/test_startup_cancellation.py:185:    def test_inactive_and_failed_units_remain_noop(self) -> None:
tests/kodi_fireplace/test_startup_cancellation.py:193:    def test_unreadable_activation_state_does_not_claim_stopped(self) -> None:
tests/kodi_fireplace/test_startup_cancellation.py:200:    def test_power_stop_fences_all_media_before_the_native_unit_boundary(self) -> None:
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:1:"""Observable cancellation and repeat intent at the final native dispatch boundary."""
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:23:        def prepare(source, _deadline) -> dict[str, Any]:
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:27:        controller = self.multi(operation_timeout=8, resolver=prepare)
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:30:        def callback(method, params, deadline) -> Any:
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:31:            result = native(method, params, deadline)
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:48:    def assert_repeat_supersedes_fallback(self, controller, prepared) -> None:
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:63:    def test_repeat_change_before_cleanup_preserves_the_matching_video(self) -> None:
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:72:            self.assert_repeat_supersedes_fallback(controller, prepared)
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:76:    def test_repeat_change_after_stop_cannot_be_adopted_even_if_it_matches_prior(
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:86:        self.assert_repeat_supersedes_fallback(controller, prepared)
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:89:    def test_repeat_change_after_restoration_cannot_be_adopted_for_fallback(
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:98:        self.assert_repeat_supersedes_fallback(controller, prepared)
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:101:    def test_cancellation_during_each_final_fallback_read_prevents_dispatch(
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:124:                            and controller._fallback_repeat is not None
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:154:    def test_actual_bridge_rejection_before_open_leaves_no_uncertain_journal(
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:171:        def callback(method, params, deadline) -> Any:
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:174:                now[0] = deadline
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:175:            return bridge._fireplace_endpoints.rpc(method, params, deadline)
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:200:    def test_repeat_supersession_during_pending_monitor_never_stops_the_video(
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:215:    def test_expiry_after_opening_journal_is_definitively_undispatched(self) -> None:
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:246:    def test_initial_repeat_arm_preserves_positive_supersession_through_failure(
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:254:        self.assert_repeat_supersedes_fallback(controller, prepared)
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:258:    def test_owned_replacement_does_not_rearm_after_repeat_supersession(self) -> None:
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:264:        def human_repeat(method, params, deadline) -> Any:
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:265:            result = native(method, params, deadline)
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:290:    def test_stop_delivers_supersession_without_a_failing_followup_read(self) -> None:
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:302:        final_reads = []
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:304:        def fail_after_supersession(deadline) -> Any:
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:306:                final_reads.append(True)
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:307:                error_message = "This final native read must not discard supersession"
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:309:            return read(deadline)
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:321:        self.assertEqual(final_reads, [])
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:331:    def test_repeat_change_during_durable_arm_is_returned_before_any_repeat_mutation(
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:343:            self.assert_repeat_supersedes_fallback(controller, prepared)
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:353:    def test_close_cannot_discard_supersession_before_restart_cleanup(self) -> None:
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:362:        def close_after_mode_observation(deadline, **options: Any) -> Any:
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:363:            proof = observe(deadline, **options)
tests/kodi_fireplace/test_native_startup_budget.py:188:    def test_cold_plugin_visible_after_twelve_seconds_can_play(self) -> None:
tests/kodi_fireplace/test_native_startup_budget.py:193:    def test_ambiguous_open_ack_reconciles_reads_without_resending(self) -> None:
tests/kodi_fireplace/test_native_startup_budget.py:199:    def test_transient_startup_reads_do_not_cancel_the_open(self) -> None:
tests/kodi_fireplace/test_native_startup_budget.py:204:    def test_shared_six_second_budget_still_limits_startup(self) -> None:
tests/kodi_fireplace/test_native_startup_budget.py:207:            controller.start("short-shared-deadline")
tests/kodi_fireplace/test_native_startup_budget.py:214:    def test_unconfirmed_startup_expires_without_a_second_open(self) -> None:
tests/kodi_fireplace/test_native_startup_budget.py:251:        finally:
tests/kodi_fireplace/test_native_startup_budget.py:264:    def test_stop_interrupts_extended_confirmation_without_repeat_mutation(
tests/kodi_fireplace/test_native_startup_budget.py:270:    def test_stop_during_ambiguous_ack_keeps_existing_transport_bound(self) -> None:
tests/kodi_fireplace/test_native_startup_budget.py:275:    def test_cancel_before_repeat_dispatch_drops_undispatched_arm(self) -> None:
tests/kodi_fireplace/test_native_startup_budget.py:280:        def cancel_before_dispatch(method, params, deadline) -> Any:
tests/kodi_fireplace/test_native_startup_budget.py:283:            return callback(method, params, deadline)
tests/kodi_fireplace/test_native_startup_budget.py:294:    def test_definite_jsonrpc_rejection_is_not_reconciled_as_success(self) -> None:
tests/kodi_fireplace/test_native_startup_budget.py:301:    def test_definite_http_rejection_is_not_transport_ambiguity(self) -> None:
tests/kodi_fireplace/test_native_startup_budget.py:308:    def test_pre_dispatch_deadline_sends_nothing(self) -> None:
tests/kodi_fireplace/test_native_startup_budget.py:315:    def test_open_stop_and_read_transport_caps_are_preserved(self) -> None:
tests/kodi_fireplace/test_native_startup_budget.py:326:    def test_transport_diagnostics_redact_private_error_and_payload(self) -> None:
./pyrightconfig.json
./tests/custom_components/home_generative_agent/test_trigger_scheduler.py
./tests/custom_components/home_generative_agent/test_event_driven_trigger.py
Python 3.14.4

 succeeded in 0ms:
---
name: dev
description: >-
  Project-scoped dev/e2e process runner. Runs a repo's `rig.yaml` scripts and manages
  background dev servers / e2e jobs, per project. Use INSTEAD of raw `pkill`/`lsof`/`ps` for
  dev-process cleanup and instead of hand-rolled test/e2e invocation. Commands:
  `dev start|list|status|logs|run <script>|has-script|stop|e2e|shot|env|finish|proc`. `dev finish`
  is the ONLY sanctioned cleanup of a finished task (worktrees, branches, scratch, browsers, dev
  servers): never hand-rolled `rm -rf` or process kills. `dev shot` captures a
  screenshot with a scroll sweep, refuses a blank or wrong-sized capture, and records
  machine-checked visual proof bound to the staged change (process discipline, not a
  security boundary) — use it to satisfy the visual-proof
  commit gate. `dev stop` is
  safe-by-default — it SIGTERMs only a known dev/e2e runner scoped to the current repo (or
  `DEV_PROJECT_PATHS`). Exit 2 = invalid args/unsafe stop target; 127 = missing platform helper.
metadata:
  author: alex-mextner
  repo: https://github.com/alex-mextner/dev-cli
---

# dev — project-scoped dev/e2e process runner

A small project-scoped front door for the development actions agents run constantly, without
widening permission to arbitrary shell or process control. It covers named `rig.yaml` scripts
plus configured dev-server and e2e-job lifecycle commands, and it validates every command shape
and stop target before acting.

## Commands
```
dev run [--repo-only] <script> [-- <args>...]   # run a named top-level rig.yaml scripts:<name>
dev has-script [--repo-only] <script>            # quiet existence check (exit 0 present / 1 absent)
dev start <target> [-- <args>...]                # start a configured dev.server / dev.e2e job
dev list                                          # configured + running/stale targets
dev status [target]                               # configured/running/stale + latest artifacts
dev logs <target> [--tail N]                      # tail a configured target log
dev e2e run|status|logs|stop <target>             # first-class e2e-job aliases
dev stop <target> | --pid | --port | --pgid       # validated SIGTERM (dev tool + project-scoped)
dev shot <url> --out <path.png>                   # capture + verify + record visual proof (exit 3 bad capture, 4 unbound)
dev env --add-project <path>                      # print an export line for a multi-project session
dev finish --this | --task <id> [--dry-run]       # task done: stop its registered processes, delete worktree/branch/scratch ONLY if merged or pushed
dev finish --task <id> --hold-on                  # task paused: push unsaved work to archive/hold-on/<id>-<ts>, record ~/.local/state/dev/hold-on/<id>.json, unload
dev finish --resume <id>                          # restore a held-on task from its pointer
dev finish ... --host bread                       # same on another machine (installs dev there if missing)
dev proc register|list|orphans|unregister         # registry of what a task started (browsers, servers); orphans never kills
dev --help                                        # full usage
```

## `dev finish` (read before deleting anything yourself)
Run `dev finish --this` (current worktree) or `dev finish --task <id>` when a task ends, and
`--dry-run` first when unsure. It classifies each item as merged / pushed / unsaved / in-use /
protected / scratch, deletes only merged, pushed and scratch ones, verifies the deletion and
reports `freed_bytes` + `leftovers`. Exit 3 = something refused (unsaved or in use): finish or
push it, or `--hold-on` to park it. It stops ONLY processes recorded in the `dev proc` registry
(agent-browser sessions and `dev start` servers register themselves). Never `rm -rf` by hand.

## Key facts
- **Safe-by-default `dev stop`**: it only SIGTERMs a process that (a) looks like a dev/e2e tool
  and (b) is scoped to the current repo or `DEV_PROJECT_PATHS`. Prefer it over raw
  `pkill`/`kill`/`lsof` for dev-process cleanup.
- **Command-shape validation**: destructive heads (`rm`, `git reset`, `docker system prune`, …),
  inline redirection, and command substitution are refused in `dev run`/`dev start` — put complex
  shell in a reviewed project-local wrapper script.
- **stdlib-only at import**; reading `rig.yaml` loads the (vendored) `agenttools_config` + PyYAML
  lazily, so `dev --help` stays fast and dependency-free.
- **Exit codes**: `0` ok, script exit for `dev run`, `2` invalid args/config/unsafe stop target,
  `127` a required platform helper (lsof/ps) is missing.
"""Durable fireplace selection and playback evidence regressions."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any, Self
from unittest.mock import Mock, patch
from uuid import UUID

from source_fixtures import reviewed

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "fireplace", ROOT / "scripts/host/ha_kodi_fireplace.py"
)
fireplace = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fireplace)


class Kodi:
    """Model kodi state and controlled responses for regression checks."""

    def __init__(self) -> None:
        self.file = None
        self.repeat = "off"
        self.speed = 0
        self.started = time.monotonic()
        self.calls = []

    def rpc(self, method, params, deadline) -> Any:
        self.calls.append((method, dict(params)))
        if method == "Player.GetActivePlayers":
            return (
                [{"playerid": 1, "type": "video", "playertype": "internal"}]
                if self.file
                else []
            )
        if method == "Player.GetItem":
            return {
                "item": {
                    "file": self.file,
                    "label": Path(self.file).name,
                    "title": Path(self.file).name,
                }
            }
        if method == "Player.GetProperties":
            elapsed = time.monotonic() - self.started
            return {
                "repeat": self.repeat,
                "speed": self.speed,
                "time": {
                    "hours": 0,
                    "minutes": 0,
                    "seconds": int(elapsed),
                    "milliseconds": int(elapsed % 1 * 1000),
                },
                "totaltime": {
                    "hours": 0,
                    "minutes": 10,
                    "seconds": 0,
                    "milliseconds": 0,
                },
            }
        if method == "Player.Open":
            self.file = params["item"]["file"]
            self.speed = 1
            self.started = time.monotonic()
            return "OK"
        if method == "Player.SetRepeat":
            self.repeat = params["repeat"]
            return "OK"
        if method == "Player.Stop":
            self.file = None
            self.speed = 0
            return "OK"
        raise AssertionError(method)


class FixtureBase(unittest.TestCase):
    """Exercise fixture base behavior with deterministic native fixtures."""

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.media = self.root / "one.webm"
        self.media.write_bytes(b"verified fireplace fixture")
        self.sha = hashlib.sha256(self.media.read_bytes()).hexdigest()
        self.kodi = Kodi()
        self.controllers = []

    def tearDown(self) -> None:
        for controller in self.controllers:
            controller.close()
        self.temp.cleanup()

    def controller(self) -> Any:
        controller = fireplace.FireplaceController(
            self.kodi.rpc,
            self.root / "owner.json",
            sources=[
                reviewed(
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
            operation_timeout=3,
            poll_interval=0.01,
        )
        self.controllers.append(controller)
        return controller


class RotationRegression(FixtureBase):
    """Exercise rotation regression behavior with deterministic native fixtures."""

    def test_a_second_success_cannot_reuse_the_only_source(self) -> None:
        controller = self.controller()
        self.assertEqual(controller.start()["state"], "playing")
        with self.assertRaises(
            fireplace.FireplaceError,
            msg="A second command must choose a different source or report failure",
        ):
            controller.start()

    def test_restart_cannot_forget_the_last_successful_source(self) -> None:
        controller = self.controller()
        self.assertEqual(controller.start()["state"], "playing")
        controller.close()
        recovered = self.controller()
        with self.assertRaises(
            fireplace.FireplaceError,
            msg="Restart must retain no-adjacent-repeat history",
        ):
            recovered.start()


class RotationCases(FixtureBase):
    """Exercise rotation cases behavior with deterministic native fixtures."""

    def multi(self, **options: Any) -> Any:
        sources = []
        for index in range(3):
            path = self.root / (str(index) + ".webm")
            path.write_bytes(("fireplace-" + str(index)).encode())
            sources.append(
                {
                    "id": "local-" + str(index),
                    "kind": "local",
                    "path": str(path),
                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    "title": path.name,
                }
            )
        defaults = {
            "sources": sources,
            "auto_monitor": False,
            "operation_timeout": 2,
            "poll_interval": 0.01,
            "progress_interval": 0.02,
            "chooser": lambda _items: None,
        }
        defaults.update(options)
        defaults["sources"] = [reviewed(source) for source in defaults["sources"]]
        controller = fireplace.FireplaceController(
            self.kodi.rpc, self.root / "owner.json", **defaults
        )
        self.controllers.append(controller)
        return controller

    def test_three_commands_advance_and_match_their_own_request(self) -> None:
        controller = self.multi()
        proofs = [controller.start("request-" + str(index)) for index in range(3)]
        self.assertEqual(
            [value["source_id"] for value in proofs], ["local-0", "local-1", "local-2"]
        )
        for index, value in enumerate(proofs):
            self.assertEqual(value["request_id"], "request-" + str(index))
            self.assertTrue(value["progressing"])
            self.assertTrue(value["file_matches"])
            self.assertEqual(value["repeat"], "off")
            self.assertGreaterEqual(value["observed_at"], value["launch_started_at"])

    def test_stop_and_restart_preserve_selection_history_and_prior_repeat(self) -> None:
        self.kodi.repeat = "all"
        controller = self.multi()
        first = controller.start("first")
        controller.stop()
        self.assertEqual(self.kodi.repeat, "all")
        controller.close()
        second = self.multi().start("second")
        self.assertNotEqual(first["source_id"], second["source_id"])

# Copyright (C) 2026 alex-mextner
"""Cold source preparation remains bounded without a premature rejection."""

from __future__ import annotations

import io
import json
import subprocess
import threading
import unittest
from contextlib import redirect_stderr
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import test_rotation as fixtures
from test_youtube_resolver import load_resolver


class DelayedResolver:
    """Model the subprocess protocol without wall-clock delay or public traffic."""

    def __init__(self, clock, delay: float | None, target: str, tick) -> None:
        self.clock, self.tick = clock, tick
        self.ready_at = None if delay is None else clock.now + delay
        self.target = target
        self.pid = 123456
        self.returncode = None
        self.stdout, self.stderr = io.StringIO(), io.StringIO()
        self.reaped = False

    def communicate(self, timeout: float) -> tuple[str, str]:
        remaining = (
            float("inf") if self.ready_at is None else self.ready_at - self.clock.now
        )
        self.clock.now += min(timeout, max(0.0, remaining))
        self.tick()
        if self.ready_at is not None and self.clock.now >= self.ready_at:
            self.returncode = 0
            return json.dumps({"file": self.target, "title": "one.webm"}), ""
        command = "fixture-resolver"
        raise subprocess.TimeoutExpired(command, timeout)

    def wait(self, timeout: float) -> int:
        self.reaped = True
        if self.returncode is None:
            self.returncode = -9
        return self.returncode


class PreparationBudgetCases(fixtures.FixtureBase):
    """Exercise controller state, actual wait logic and cancellation together."""

    def setUp(self) -> None:
        super().setUp()
        self.clock = SimpleNamespace(now=100.0)
        self.native_start = self.clock.now
        self.delays: list[float | None] = []
        self.processes: list[DelayedResolver] = []
        self.tick = lambda: None
        clock = SimpleNamespace(monotonic=lambda: self.clock.now)
        for module in (fixtures.fireplace, fixtures.fireplace._rotation):
            clock_patch = patch.object(module, "time", clock)
            clock_patch.start()
            self.addCleanup(clock_patch.stop)
        self.native_rpc = self.kodi.rpc
        self.kodi.rpc = self.clocked_rpc
        process_patch = patch.object(
            fixtures.fireplace._rotation.subprocess, "Popen", self.spawn
        )
        process_patch.start()
        self.addCleanup(process_patch.stop)
        kill_patch = patch.object(fixtures.fireplace._rotation.os, "killpg")
        kill_patch.start()
        self.addCleanup(kill_patch.stop)

    def spawn(self, command, **options: Any) -> DelayedResolver:
        self.assertEqual(command[2], "--video-id")
        self.assertTrue(options["start_new_session"])
        process = DelayedResolver(
            self.clock, self.delays.pop(0), str(self.media), self.tick
        )
        self.processes.append(process)
        return process

    def clocked_rpc(self, method, params, deadline) -> Any:
        result = self.native_rpc(method, params, deadline)
        if method == "Player.Open":
            self.native_start = self.clock.now
        if method == "Player.GetProperties":
            elapsed = self.clock.now - self.native_start
            result["time"] = {
                "hours": 0,
                "minutes": 0,
                "seconds": int(elapsed),
                "milliseconds": round(elapsed % 1 * 1000),
            }
        return result

    def controller(
        self,
        *,
        count: int = 1,
        sources: list[dict[str, Any]] | None = None,
        **options: Any,
    ) -> Any:
        controller = fixtures.fireplace.FireplaceController(
            self.kodi.rpc,
            self.root / "owner.json",
            sources=sources
            if sources is not None
            else [
                fixtures.reviewed(
                    {
                        "id": "youtube-" + str(index),
                        "kind": "youtube",
                        "youtube_id": "abcdefghij" + str(index),
                    }
                )
                for index in range(count)
            ],
            auto_monitor=False,
            chooser=lambda _items: None,
            progress_interval=0.25,
            **options,
        )
        self.controllers.append(controller)
        wait_patch = patch.object(
            controller._closing, "wait", side_effect=self.advance_wait
        )
        wait_patch.start()
        self.addCleanup(wait_patch.stop)
        return controller

    def advance_wait(self, timeout: float) -> bool:
        self.clock.now += timeout
        return False

    def assert_playing_once(self, controller, request_id: str) -> dict[str, Any]:
        try:
            proof = controller.start(request_id)
        except fixtures.fireplace.FireplaceError as error:
            self.fail("A viable cold source was rejected: " + str(error))
        self.assertEqual("playing", proof["state"])
        self.assertTrue(proof["owned"] and proof["progressing"])
        self.assertEqual(
            1, sum(method == "Player.Open" for method, _ in self.kodi.calls)
        )
        self.assertTrue(all(process.reaped for process in self.processes))
        return proof

    def test_thirty_second_source_preparation_can_play(self) -> None:
        self.delays = [30.0]
        controller = self.controller()
        self.assert_playing_once(controller, "cold-source")
        self.assertGreater(self.clock.now, 130.0)
        self.assertLess(self.clock.now, 200.0)
        self.assertFalse(any(method == "Player.Stop" for method, _ in self.kodi.calls))

    def test_resolver_wait_honors_the_callers_longer_preparation_deadline(self) -> None:
        self.delays = [30.0]
        try:
            target = fixtures.fireplace._rotation.resolve_source(
                {"kind": "youtube", "youtube_id": "abcdefghij0"},
                145.0,
                "cold-attempt",
            )
        except fixtures.fireplace.SourceUnavailable as error:
            self.fail("The helper imposed a hidden shorter deadline: " + str(error))
        self.assertEqual(str(self.media), target["file"])
        self.assertEqual(130.0, self.clock.now)
        self.assertTrue(self.processes[0].reaped)

    def test_fallback_preparation_shares_the_default_launch_budget(self) -> None:
        self.delays = [None, 40.0]
        controller = self.controller(count=2)
        proof = self.assert_playing_once(controller, "cold-fallback")
        self.assertEqual("youtube-1", proof["source_id"])
        self.assertEqual(2, len(self.processes))
        self.assertGreater(self.clock.now, 185.0)
        self.assertLess(self.clock.now, 200.0)

    def preferred_online_with_local(self, digest: str) -> list[dict[str, Any]]:
        """Mix the actual preferred-source policy with a real verified local file."""
        sources = [
            fixtures.reviewed(
                {
                    "id": f"youtube-{index}",
                    "kind": "youtube",
                    "youtube_id": f"abcdefghij{index}",
                    "selection": {
                        "basis": "user_selected",
                        "requested_on": "2026-12-06",
                        "evidence": ["Explicitly selected reference"],
                    },
                }
            )
            for index in range(3)
        ]
        sources.append(
            fixtures.reviewed(
                {
                    "id": "local-fallback",
                    "kind": "local",
                    "path": str(self.media),
                    "sha256": digest,
                }
            )
        )
        return sources

    def test_preferred_online_timeouts_leave_a_usable_local_fallback_budget(
        self,
    ) -> None:
        self.delays = [None, None, None]
        controller = self.controller(sources=self.preferred_online_with_local(self.sha))
        self.assertEqual(
            [row["kind"] for row in controller._candidates()],
            ["youtube"] * 3 + ["local"],
        )
        proof = self.assert_playing_once(controller, "preferred-online-outage")
        self.assertEqual("local-fallback", proof["source_id"])
        self.assertLess(self.clock.now, 200.0)
        self.assertGreater(self.clock.now, 145.0)

    def test_failed_local_fallback_returns_to_untried_online_source(self) -> None:
        self.delays = [None, None, 2.0]
        sources = self.preferred_online_with_local("0" * 64)
        controller = self.controller(sources=sources)
        local_resolver = fixtures.fireplace._rotation.resolve_local
        with patch.object(
            fixtures.fireplace._rotation, "resolve_local", wraps=local_resolver
        ) as local:
            proof = self.assert_playing_once(
                controller, "online-after-local-unavailable"
            )
        self.assertEqual(1, local.call_count)
        self.assertEqual("youtube-2", proof["source_id"])
        self.assertEqual(len(self.processes), 3)
        self.assertLess(self.clock.now, 200.0)

    def test_preparation_exhaustion_reports_timeout_without_opening(self) -> None:
        self.delays = [None, None]
        controller = self.controller(count=2, operation_timeout=60.0)
        with self.assertRaisesRegex(
            fixtures.fireplace.FireplaceError, "source_resolution_timeout"
        ):
            controller.start("bounded-cold-sources")
        self.assertLessEqual(self.clock.now, 160.0)
        self.assertEqual(2, len(self.processes))
        self.assertTrue(all(process.reaped for process in self.processes))
        self.assertFalse(any(method == "Player.Open" for method, _ in self.kodi.calls))
        self.assertEqual("source_resolution_timeout", controller.status()["error"])

    def test_stop_cancels_extended_preparation_without_opening(self) -> None:
        self.delays = [None]
        controller = self.controller()
        stopped, errors = [], []
        stopper = None

        def stop() -> None:
            try:
                stopped.append(controller.stop())
            except Exception as error:  # noqa: BLE001
                errors.append(error)

        def cancel_after_old_deadline() -> None:
            nonlocal stopper
            if self.clock.now >= 125.0 and stopper is None:
                stopper = threading.Thread(target=stop)
                stopper.start()
                self.assertTrue(controller._cancelled.wait(1))

        self.tick = cancel_after_old_deadline
        try:
            with self.assertRaisesRegex(fixtures.fireplace.FireplaceError, "cancelled"):
                controller.start("cancel-cold-preparation")
        finally:
            if stopper is not None:
                stopper.join(timeout=3)
        self.assertEqual([], errors)
        self.assertEqual(1, len(stopped))
        self.assertEqual("idle", stopped[0]["state"])
        self.assertLess(self.clock.now, 145.0)
        self.assertTrue(all(process.reaped for process in self.processes))
        self.assertFalse(any(method == "Player.Open" for method, _ in self.kodi.calls))

    def test_source_diagnostics_do_not_expose_private_target(self) -> None:
        self.delays = [0.0]
        controller = self.controller()
        logs = io.StringIO()
        with redirect_stderr(logs):
            self.assert_playing_once(controller, "safe-source-diagnostics")
        events = [json.loads(line) for line in logs.getvalue().splitlines()]
        self.assertEqual(
            ["source_preparation_started", "source_preparation_ready"],
            [event["stage"] for event in events],
        )
        self.assertEqual("youtube-0", events[0]["source_id"])
        self.assertNotIn(str(self.media), logs.getvalue())


class ProviderDiagnosticsCases(unittest.TestCase):
    """Report the network boundary without logging its private request."""

    def test_provider_request_logs_safe_stage_and_duration(self) -> None:
        module = load_resolver()
        messages: list[str] = []
        log = SimpleNamespace(write=messages.append)
        video_id = "abcdefghij0"

        def responses(_video_id, *, opener) -> Any:
            payload = opener(
                "https://www.youtube.com/private?signed=never-log-this",
                b"private-request",
                {"Authorization": "private-header"},
                15,
            )
            yield json.loads(payload), "fixture"

        inner = SimpleNamespace(player_responses=responses)
        raw = {
            "playabilityStatus": {"status": "OK"},
            "videoDetails": {"videoId": video_id},
        }
        with (
            patch.object(module, "smarttube_modules", return_value=(inner, None)),
            patch.object(
                module, "urlopen", return_value=io.BytesIO(json.dumps(raw).encode())
            ),
            patch.object(
                module,
                "build_smarttube_response",
                return_value={"width": 1920, "height": 1080},
            ),
        ):
            result = module.prepare_smarttube(video_id, fixtures.ROOT, log)
        self.assertEqual(1080, result["height"])
        self.assertTrue(
            any("player_request_started" in message for message in messages)
        )
        self.assertTrue(
            any("player_request_received" in message for message in messages)
        )
        self.assertTrue(any("elapsed_ms=" in message for message in messages))
        self.assertNotIn("private", " ".join(messages))
        self.assertNotIn("signed=", " ".join(messages))

exec
/bin/bash -lc "command -v dev || true
rg -n '"'^(scripts|dev):'"' rig.yaml .rig.yaml 2>/dev/null || true
PYTHONDONTWRITEBYTECODE=1 python3 -c 'import importlib.util; print(\"pytest available:\", importlib.util.find_spec(\"pytest\") is not None)'
if command -v dev >/dev/null; then timeout 15 dev has-script --repo-only test; fi" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 exited 1 in 0ms:
/home/ultra/.local/bin/dev
pytest available: False

codex
The extracted code still checks cancellation before consuming a failed recording and carries attempted and dispatched content across both passes. Existing tests cover pause during hashing, exhausted-cycle refill, and rejected opens. I’m now running focused regressions and comparing the old and new control flow across generated failure cases.
exec
/bin/bash -lc 'PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=tests/kodi_fireplace timeout 60 python3 -m unittest -q test_weighted_cycle' in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 78ms:
{"at": "2026-12-06T19:37:16.573354+00:00", "attempt_id": "2748ee12-b505-4d31-a24e-f4362d863eb8", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "first", "source_id": "a", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:16.573653+00:00", "attempt_id": "2748ee12-b505-4d31-a24e-f4362d863eb8", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "first", "source_id": "a", "source_kind": "local", "stage": "source_preparation_ready"}
Fireplace native start {"attempt_id": "2748ee12-b505-4d31-a24e-f4362d863eb8", "duration_seconds": 3154, "event_id": "907578f1-a84d-427e-9246-5fb5b4f26285", "expected_duration_seconds": 3154, "outcome": "armed", "reason": "owned_native_start", "request_id": "first"}
{"at": "2026-12-06T19:37:16.577796+00:00", "attempt_id": "4438fd20-3f60-4ccd-a44b-d17f1facc5fa", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "second", "source_id": "b", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:16.578053+00:00", "attempt_id": "4438fd20-3f60-4ccd-a44b-d17f1facc5fa", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "second", "source_id": "b", "source_kind": "local", "stage": "source_preparation_ready"}
Fireplace native start {"attempt_id": "4438fd20-3f60-4ccd-a44b-d17f1facc5fa", "duration_seconds": 3154, "event_id": "6834af2e-fea0-4fd6-9f4a-14caccf35b56", "expected_duration_seconds": 3154, "outcome": "armed", "reason": "owned_native_start", "request_id": "second"}
{"at": "2026-12-06T19:37:16.582539+00:00", "attempt_id": "bb534f24-7f10-4639-a04d-b8656437393a", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "auto-b342951b338341f090b2cea554fbc3e1", "source_id": "c", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:16.582578+00:00", "attempt_id": "bb534f24-7f10-4639-a04d-b8656437393a", "elapsed_ms": 0, "error": "source_unavailable", "remaining_ms": 666, "request_id": "auto-b342951b338341f090b2cea554fbc3e1", "source_id": "c", "source_kind": "local", "stage": "source_preparation_failed"}
{"at": "2026-12-06T19:37:16.583087+00:00", "attempt_id": "7e286b5b-b130-4421-ba98-62322d23717a", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "auto-b342951b338341f090b2cea554fbc3e1", "source_id": "a", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:16.583166+00:00", "attempt_id": "7e286b5b-b130-4421-ba98-62322d23717a", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "auto-b342951b338341f090b2cea554fbc3e1", "source_id": "a", "source_kind": "local", "stage": "source_preparation_ready"}
{"at": "2026-12-06T19:37:16.587039+00:00", "attempt_id": "e0ba4e5e-275a-4a40-8bb2-75f0769caf89", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "first", "source_id": "a", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:16.587214+00:00", "attempt_id": "e0ba4e5e-275a-4a40-8bb2-75f0769caf89", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "first", "source_id": "a", "source_kind": "local", "stage": "source_preparation_ready"}
Fireplace native start {"attempt_id": "e0ba4e5e-275a-4a40-8bb2-75f0769caf89", "duration_seconds": 3154, "event_id": "65dcba20-6f3f-4325-91fd-09d40fd5200c", "expected_duration_seconds": 3154, "outcome": "armed", "reason": "owned_native_start", "request_id": "first"}
{"at": "2026-12-06T19:37:16.591552+00:00", "attempt_id": "0d6e98f4-69b5-4f39-aa3a-2ede4601e324", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "auto-e9587a5806d9447a91c3b381a36b8866", "source_id": "b", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:16.591792+00:00", "attempt_id": "0d6e98f4-69b5-4f39-aa3a-2ede4601e324", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "auto-e9587a5806d9447a91c3b381a36b8866", "source_id": "b", "source_kind": "local", "stage": "source_preparation_ready"}
{"at": "2026-12-06T19:37:16.595772+00:00", "attempt_id": "26afdf97-feee-40bf-8ebc-6a75faa24a49", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "first", "source_id": "a", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:16.595946+00:00", "attempt_id": "26afdf97-feee-40bf-8ebc-6a75faa24a49", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "first", "source_id": "a", "source_kind": "local", "stage": "source_preparation_ready"}
Fireplace native start {"attempt_id": "26afdf97-feee-40bf-8ebc-6a75faa24a49", "duration_seconds": 3154, "event_id": "8b8b2451-ce8e-4d2b-bc56-09a105605e7b", "expected_duration_seconds": 3154, "outcome": "armed", "reason": "owned_native_start", "request_id": "first"}
{"at": "2026-12-06T19:37:16.600690+00:00", "attempt_id": "b94713a0-4c73-4563-aaf6-50cdd2a44b01", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "first", "source_id": "a", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:16.600860+00:00", "attempt_id": "b94713a0-4c73-4563-aaf6-50cdd2a44b01", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "first", "source_id": "a", "source_kind": "local", "stage": "source_preparation_ready"}
{"at": "2026-12-06T19:37:16.604372+00:00", "attempt_id": "55fbad16-16e4-4027-a987-28fba4baff56", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "new-cycle", "source_id": "b", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:16.604615+00:00", "attempt_id": "55fbad16-16e4-4027-a987-28fba4baff56", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "new-cycle", "source_id": "b", "source_kind": "local", "stage": "source_preparation_ready"}
{"at": "2026-12-06T19:37:16.608478+00:00", "attempt_id": "15b25b48-8bda-4f46-ab72-4827ef485b35", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "fallback", "source_id": "a", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:16.608509+00:00", "attempt_id": "15b25b48-8bda-4f46-ab72-4827ef485b35", "elapsed_ms": 0, "error": "source_unavailable", "remaining_ms": 666, "request_id": "fallback", "source_id": "a", "source_kind": "local", "stage": "source_preparation_failed"}
{"at": "2026-12-06T19:37:16.608877+00:00", "attempt_id": "5c555ed4-efde-4abd-85cb-f521ade9c08c", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "fallback", "source_id": "b", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:16.608903+00:00", "attempt_id": "5c555ed4-efde-4abd-85cb-f521ade9c08c", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "fallback", "source_id": "b", "source_kind": "local", "stage": "source_preparation_ready"}
Fireplace native start {"attempt_id": "5c555ed4-efde-4abd-85cb-f521ade9c08c", "duration_seconds": 3154, "event_id": "e5722396-ba5c-4dfc-aa47-39519dd9b3bd", "expected_duration_seconds": 3154, "outcome": "armed", "reason": "owned_native_start", "request_id": "fallback"}
{"at": "2026-12-06T19:37:16.612684+00:00", "attempt_id": "6daf879f-1a03-4c9b-b6d2-e2e6894ef4a8", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "next", "source_id": "c", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:16.612712+00:00", "attempt_id": "6daf879f-1a03-4c9b-b6d2-e2e6894ef4a8", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "next", "source_id": "c", "source_kind": "local", "stage": "source_preparation_ready"}
{"at": "2026-12-06T19:37:16.616286+00:00", "attempt_id": "379d3edb-f67c-43a9-8bd5-4634f4b7e477", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "local-first", "source_id": "local", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:16.616314+00:00", "attempt_id": "379d3edb-f67c-43a9-8bd5-4634f4b7e477", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "local-first", "source_id": "local", "source_kind": "local", "stage": "source_preparation_ready"}
Fireplace native start {"attempt_id": "379d3edb-f67c-43a9-8bd5-4634f4b7e477", "duration_seconds": 3154, "event_id": "906185cf-4efc-48c8-b559-8199bda2c061", "expected_duration_seconds": 3154, "outcome": "armed", "reason": "owned_native_start", "request_id": "local-first"}
{"at": "2026-12-06T19:37:16.620465+00:00", "attempt_id": "27fc8067-0efb-4399-ade1-c5c108d3ae8b", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "first", "source_id": "a", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:16.620652+00:00", "attempt_id": "27fc8067-0efb-4399-ade1-c5c108d3ae8b", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "first", "source_id": "a", "source_kind": "local", "stage": "source_preparation_ready"}
Fireplace native start {"attempt_id": "27fc8067-0efb-4399-ade1-c5c108d3ae8b", "duration_seconds": 3154, "event_id": "ce7bc113-818a-4210-a842-e0ce14e68cb6", "expected_duration_seconds": 3154, "outcome": "armed", "reason": "owned_native_start", "request_id": "first"}
{"at": "2026-12-06T19:37:16.624998+00:00", "attempt_id": "c49efa5d-a7b4-4eb9-9561-56f5a315d714", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "auto-5d27377c0a4f479b819f12081ca23737", "source_id": "b", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:16.625217+00:00", "attempt_id": "c49efa5d-a7b4-4eb9-9561-56f5a315d714", "elapsed_ms": 0, "error": "source_resolution_cancelled", "remaining_ms": 666, "request_id": "auto-5d27377c0a4f479b819f12081ca23737", "source_id": "b", "source_kind": "local", "stage": "source_preparation_failed"}
Fireplace event unavailable (FireplaceError)
{"at": "2026-12-06T19:37:16.626552+00:00", "attempt_id": "18e4ba39-4fa1-46a9-a808-f4c532beaa79", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "auto-78cb20079d28482b9fe9b9275550eb95", "source_id": "b", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:16.626785+00:00", "attempt_id": "18e4ba39-4fa1-46a9-a808-f4c532beaa79", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "auto-78cb20079d28482b9fe9b9275550eb95", "source_id": "b", "source_kind": "local", "stage": "source_preparation_ready"}
{"at": "2026-12-06T19:37:16.630528+00:00", "attempt_id": "760857e8-4d80-4da3-b15d-d4e5f9a1e43e", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "first", "source_id": "a", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:16.630716+00:00", "attempt_id": "760857e8-4d80-4da3-b15d-d4e5f9a1e43e", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "first", "source_id": "a", "source_kind": "local", "stage": "source_preparation_ready"}
Fireplace native start {"attempt_id": "760857e8-4d80-4da3-b15d-d4e5f9a1e43e", "duration_seconds": 3154, "event_id": "6a10d9ee-1c96-434c-9337-0e514ee15a98", "expected_duration_seconds": 3154, "outcome": "armed", "reason": "owned_native_start", "request_id": "first"}
Fireplace native start {"attempt_id": "760857e8-4d80-4da3-b15d-d4e5f9a1e43e", "duration_seconds": 3154, "event_id": "1258fd01-a319-40f6-8365-d76268b7fe35", "expected_duration_seconds": 3154, "outcome": "ignored", "reason": "start_no_longer_current", "request_id": "first"}
{"at": "2026-12-06T19:37:16.635306+00:00", "attempt_id": "7b3a8c81-c795-44ae-9761-d637d7b21dd5", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "after-restart", "source_id": "b", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:16.635532+00:00", "attempt_id": "7b3a8c81-c795-44ae-9761-d637d7b21dd5", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "after-restart", "source_id": "b", "source_kind": "local", "stage": "source_preparation_ready"}
Fireplace native start {"attempt_id": "7b3a8c81-c795-44ae-9761-d637d7b21dd5", "duration_seconds": 3154, "event_id": "35ddf098-6eed-457b-990e-122bbc9d82ec", "expected_duration_seconds": 3154, "outcome": "armed", "reason": "owned_native_start", "request_id": "after-restart"}
{"at": "2026-12-06T19:37:16.639269+00:00", "attempt_id": "ab8b9fa7-c194-41a7-9b8b-cda86b975fbb", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "last", "source_id": "c", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:16.639497+00:00", "attempt_id": "ab8b9fa7-c194-41a7-9b8b-cda86b975fbb", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "last", "source_id": "c", "source_kind": "local", "stage": "source_preparation_ready"}
{"at": "2026-12-06T19:37:16.643754+00:00", "attempt_id": "2bb1f5f9-c379-4587-8cfe-1d4426a296da", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "first", "source_id": "a", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:16.643924+00:00", "attempt_id": "2bb1f5f9-c379-4587-8cfe-1d4426a296da", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "first", "source_id": "a", "source_kind": "local", "stage": "source_preparation_ready"}
{"at": "2026-12-06T19:37:16.647291+00:00", "attempt_id": "82570624-bea4-4e74-8220-e8d124c8d088", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "rejected", "source_id": "b", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:16.647507+00:00", "attempt_id": "82570624-bea4-4e74-8220-e8d124c8d088", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "rejected", "source_id": "b", "source_kind": "local", "stage": "source_preparation_ready"}
{"at": "2026-12-06T19:37:16.648104+00:00", "cause_class": null, "elapsed_ms": 0, "error_class": "RpcNotDispatchedError", "error_code": null, "lease_phase": "looping", "method": "Player.Open", "phase": "open_dispatch", "remaining_ms": 999, "stage": "native_startup_failed"}
{"at": "2026-12-06T19:37:16.649463+00:00", "attempt_id": "e5fabe45-186a-4f7c-bcbc-eee946c311d0", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "weighted", "source_id": "rare", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:16.649652+00:00", "attempt_id": "e5fabe45-186a-4f7c-bcbc-eee946c311d0", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "weighted", "source_id": "rare", "source_kind": "local", "stage": "source_preparation_ready"}
----------------------------------------------------------------------
Ran 11 tests in 0.081s

OK

exec
/bin/bash -lc "PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=tests/kodi_fireplace timeout 60 python3 - <<'PY'
import contextlib
import io
import unittest
import test_preparation_budget
capture = io.StringIO()
with contextlib.redirect_stderr(capture):
    suite = unittest.defaultTestLoader.loadTestsFromModule(test_preparation_budget)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
for line in capture.getvalue().splitlines():
    if not line.startswith('{'):
        print(line)
raise SystemExit(not result.wasSuccessful())
PY" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
exec
/bin/bash -lc "PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=tests/kodi_fireplace timeout 60 python3 - <<'PY'
import contextlib
import io
import unittest
import test_fireplace_progress_budget
capture = io.StringIO()
with contextlib.redirect_stderr(capture):
    suite = unittest.defaultTestLoader.loadTestsFromModule(test_fireplace_progress_budget)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
for line in capture.getvalue().splitlines():
    if not line.startswith('{'):
        print(line)
raise SystemExit(not result.wasSuccessful())
PY" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 25ms:
test_failed_local_fallback_returns_to_untried_online_source (test_preparation_budget.PreparationBudgetCases.test_failed_local_fallback_returns_to_untried_online_source) ... {"at": "2026-12-06T19:37:43.528793+00:00", "attempt_id": "5a55bd92-d3f5-4b70-9946-3eb57f362557", "elapsed_ms": 0, "error": null, "remaining_ms": 45000, "request_id": "online-after-local-unavailable", "source_id": "youtube-0", "source_kind": "youtube", "stage": "source_preparation_started"}
ok
test_fallback_preparation_shares_the_default_launch_budget (test_preparation_budget.PreparationBudgetCases.test_fallback_preparation_shares_the_default_launch_budget) ... {"at": "2026-12-06T19:37:43.533055+00:00", "attempt_id": "6eef46c2-bfb6-4f1e-afed-78299dc73e97", "elapsed_ms": 0, "error": null, "remaining_ms": 45000, "request_id": "cold-fallback", "source_id": "youtube-0", "source_kind": "youtube", "stage": "source_preparation_started"}
ok
test_preferred_online_timeouts_leave_a_usable_local_fallback_budget (test_preparation_budget.PreparationBudgetCases.test_preferred_online_timeouts_leave_a_usable_local_fallback_budget) ... {"at": "2026-12-06T19:37:43.535757+00:00", "attempt_id": "cb03c4c4-900f-40c9-a3f6-b498959e968d", "elapsed_ms": 0, "error": null, "remaining_ms": 45000, "request_id": "preferred-online-outage", "source_id": "youtube-0", "source_kind": "youtube", "stage": "source_preparation_started"}
ok
test_preparation_exhaustion_reports_timeout_without_opening (test_preparation_budget.PreparationBudgetCases.test_preparation_exhaustion_reports_timeout_without_opening) ... {"at": "2026-12-06T19:37:43.539096+00:00", "attempt_id": "c93c9b7c-aecd-408c-8e68-734ee96cb221", "elapsed_ms": 0, "error": null, "remaining_ms": 45000, "request_id": "bounded-cold-sources", "source_id": "youtube-0", "source_kind": "youtube", "stage": "source_preparation_started"}
ok
test_resolver_wait_honors_the_callers_longer_preparation_deadline (test_preparation_budget.PreparationBudgetCases.test_resolver_wait_honors_the_callers_longer_preparation_deadline) ... ok
test_source_diagnostics_do_not_expose_private_target (test_preparation_budget.PreparationBudgetCases.test_source_diagnostics_do_not_expose_private_target) ... ok
test_stop_cancels_extended_preparation_without_opening (test_preparation_budget.PreparationBudgetCases.test_stop_cancels_extended_preparation_without_opening) ... {"at": "2026-12-06T19:37:43.545008+00:00", "attempt_id": "ce7e03f7-182f-4d68-a1bc-494b84e54294", "elapsed_ms": 0, "error": null, "remaining_ms": 45000, "request_id": "cancel-cold-preparation", "source_id": "youtube-0", "source_kind": "youtube", "stage": "source_preparation_started"}
ok
test_thirty_second_source_preparation_can_play (test_preparation_budget.PreparationBudgetCases.test_thirty_second_source_preparation_can_play) ... {"at": "2026-12-06T19:37:43.547496+00:00", "attempt_id": "1c26c1bd-1ce7-4bab-b022-32a3c84f215b", "elapsed_ms": 0, "error": null, "remaining_ms": 45000, "request_id": "cold-source", "source_id": "youtube-0", "source_kind": "youtube", "stage": "source_preparation_started"}
ok
test_provider_request_logs_safe_stage_and_duration (test_preparation_budget.ProviderDiagnosticsCases.test_provider_request_logs_safe_stage_and_duration) ... ok

----------------------------------------------------------------------
Ran 9 tests in 0.030s

OK

 succeeded in 10ms:
test_cold_video_progress_after_three_seconds_is_not_stopped (test_fireplace_progress_budget.ProgressBudgetCases.test_cold_video_progress_after_three_seconds_is_not_stopped) ... {"at": "2026-12-06T19:37:44.433521+00:00", "attempt_id": "182de0a3-dd87-4360-8854-f68c3777a778", "elapsed_ms": 0, "error": null, "remaining_ms": 45000, "request_id": "cold-delayed-progress", "source_id": "local-0", "source_kind": "local", "stage": "source_preparation_started"}
ok
test_final_candidate_uses_remaining_global_progress_budget (test_fireplace_progress_budget.ProgressBudgetCases.test_final_candidate_uses_remaining_global_progress_budget) ... {"at": "2026-12-06T19:37:44.436105+00:00", "attempt_id": "e37aad72-d443-4840-8f67-f97e030d4359", "elapsed_ms": 0, "error": null, "remaining_ms": 45000, "request_id": "seed-previous-success", "source_id": "local-0", "source_kind": "local", "stage": "source_preparation_started"}
ok
test_new_stop_cancels_during_extended_progress_wait (test_fireplace_progress_budget.ProgressBudgetCases.test_new_stop_cancels_during_extended_progress_wait) ... {"at": "2026-12-06T19:37:44.443812+00:00", "attempt_id": "a05ebba1-2d84-41b8-b61c-5d4e3120a3ce", "elapsed_ms": 0, "error": null, "remaining_ms": 45000, "request_id": "cancel-delayed-progress", "source_id": "local-0", "source_kind": "local", "stage": "source_preparation_started"}
ok
test_only_eligible_source_uses_remaining_global_progress_budget (test_fireplace_progress_budget.ProgressBudgetCases.test_only_eligible_source_uses_remaining_global_progress_budget) ... {"at": "2026-12-06T19:37:44.447800+00:00", "attempt_id": "8e4a8df5-8049-46c1-8a8e-ec116a4f8f9d", "elapsed_ms": 0, "error": null, "remaining_ms": 45000, "request_id": "only-candidate-cold-progress", "source_id": "local-only", "source_kind": "local", "stage": "source_preparation_started"}
ok
test_stalled_candidates_remain_inside_global_deadline (test_fireplace_progress_budget.ProgressBudgetCases.test_stalled_candidates_remain_inside_global_deadline) ... {"at": "2026-12-06T19:37:44.451552+00:00", "attempt_id": "8caa2db0-fd5c-45fc-a5d5-8ac79098c655", "elapsed_ms": 0, "error": null, "remaining_ms": 5333, "request_id": "bounded-stalls", "source_id": "local-0", "source_kind": "local", "stage": "source_preparation_started"}
ok
test_stalled_first_source_leaves_budget_for_delayed_second (test_fireplace_progress_budget.ProgressBudgetCases.test_stalled_first_source_leaves_budget_for_delayed_second) ... {"at": "2026-12-06T19:37:44.456119+00:00", "attempt_id": "e392d835-8b70-4f76-95b0-24e2d1727aac", "elapsed_ms": 0, "error": null, "remaining_ms": 45000, "request_id": "fallback-with-progress-budget", "source_id": "local-0", "source_kind": "local", "stage": "source_preparation_started"}
ok

----------------------------------------------------------------------
Ran 6 tests in 0.028s

OK

exec
/bin/bash -lc "PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=tests/kodi_fireplace timeout 60 python3 - <<'PY'
import ast
import copy
import random
import subprocess
from pathlib import Path
from types import SimpleNamespace
import test_rotation as fixtures

path = 'scripts/host/ha_kodi_fireplace_rotation.py'
old = subprocess.run(['git', 'show', ':' + path], check=True, capture_output=True, text=True, timeout=10).stdout
new = Path(path).read_text()
production = fixtures.fireplace._rotation

class Policy:
    def __init__(self, owner, spec):
        self.owner = owner
        self.cycle = list(spec['cycle'])
        self.history = dict(spec['history'])
        self.shows = dict(spec['shows'])
    def eligible(self, source, *, cooldown=True):
        return source.get('eligible', True) and (not cooldown or not source.get('cooling', False))
    def replace_cycle(self, contents):
        self.owner.log.append(('replace_cycle', tuple(contents)))
        self.cycle = list(contents)
    def consume(self, content):
        self.owner.log.append(('consume', content))
        self.cycle = [item for item in self.cycle if item "'!= content]

class Base:
    class Error(Exception):
        pass
    def __init__(self, spec):
        self.spec = spec
        self.log = []
        self.clock = SimpleNamespace(now=0)
        self._sources = copy.deepcopy(spec['"'sources'])
        self._policy = Policy(self, spec)
        self._automatic_epoch = spec['automatic']
        self._timeout = max(1, spec['deadline'])
        self._shuffle = None
        self._draw = random.Random(spec['seed']).random
        self.checks = 0
        self.cancelled = False
    def _check_cancelled(self):
        self.checks += 1
        self.log.append(('check_cancelled', self.checks))
        if self.cancelled or self.checks == self.spec['cancel_at']:
            raise self.Error('cancelled')
    def _candidates(self):
        return [s for s in self._sources if self._policy.eligible(s, cooldown=self._automatic_epoch is not None)]
    def _content_multiplier(self, content):
        return self.spec['multipliers'][content]
    def _prepare(self, source, request, deadline, *, resolve_until=None):
        self.current = source
        self.log.append(('prepare', source['id'], deadline, resolve_until))
        self.clock.now += source['prepare_cost']
        mode = source['mode']
        if mode == 'cancel':
            self.cancelled = True
            raise production.SourceUnavailable('cancelled')
        if mode == 'unavailable':
            raise production.SourceUnavailable('unavailable')
        if mode == 'timeout':
            raise production.SourceResolutionTimeoutError('timeout')
        if mode == 'malformed':
            raise self.Error('invalid_target')
    def _open_owned(self, deadline):
        self.log.append(('open', self.current['id'], deadline))
        if self.current['mode'] == 'open_error':
            raise self.Error('open_unconfirmed')
        self._policy.consume(self.current['content_id'])
        return {'source_id': self.current['id']}
    def _cancel_attempt(self):
        self.log.append(('cancel_attempt',))
    def _await_progress(self, opened, deadline, *, final=False):
        self.log.append(('await_progress', opened['source_id'], deadline, final))
        self.clock.now += self.current['progress_cost']
        if self.current['mode'] == 'progress_error':
            raise self.Error('playback_changed')
        if self.current['mode'] == 'stall':
            return None
        return {} if self.spec['empty_success'] else {'state': 'playing', **opened}
    def _publish(self, value):
        self.log.append(('publish', value))

def make_class(text, name):
    tree = ast.parse(text)
    controller = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'RotatingFireplaceController')
    wanted = {'_run_candidates', '_cycle_candidates', '_prepare_candidate', '_run_candidate_pass', '_draw_cycle', '_preparation_slot', '_has_remaining_candidate'}
    nodes = [n for n in controller.body if isinstance(n, ast.FunctionDef) and n.name in wanted]
    nodes.extend(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == '_CandidateAttempts')
    future = ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0)
    code = ast.fix_missing_locations(ast.Module(body=[future, *nodes], type_ignores=[]))
    ns = {'_ambient': production._ambient, 'SourceUnavailable': production.SourceUnavailable, 'SourceResolutionTimeoutError': production.SourceResolutionTimeoutError, 'SOURCE_PREPARATION_TIMEOUT': production.SOURCE_PREPARATION_TIMEOUT}
    exec(compile(code, path, 'exec'), ns)
    return type(name, (Base,), {key: value for key, value in ns.items() if key in wanted}), ns

Old, old_ns = make_class(old, 'Old')
New, new_ns = make_class(new, 'New')

def run(cls, ns, spec):
    obj = cls(spec)
    ns['time'] = SimpleNamespace(monotonic=lambda: obj.clock.now)
    try:
        candidates = obj._cycle_candidates(new_cycle=spec['new_cycle'])
        result = ('return', obj._run_candidates(candidates, {'request_id': 'review'}, {'state': 'starting'}, spec['deadline']))
    except Exception as error:
        result = ('raise', type(error).__name__, str(error))
    return result, obj.log, obj._policy.cycle, obj.clock.now

rng = random.Random(20261206)
modes = ['success', 'unavailable', 'timeout', 'cancel', 'malformed', 'open_error', 'progress_error', 'stall']
for case in range(10000):
    sources = []
    for i in range(rng.randrange(9)):
        source = {'id': f's{i}', 'content_id': rng.choice('abcd'), 'kind': rng.choice(['local', 'youtube']), 'mode': rng.choice(modes), 'prepare_cost': rng.choice([0, 0.1, 1, 4, 20, 45]), 'progress_cost': rng.choice([0, 1, 10, 50]), 'eligible': rng.random() > 0.15, 'cooling': rng.random() < 0.2}
        sources.append(source)
    contents = list(dict.fromkeys(source['content_id'] for source in sources))
    cycle = rng.sample(contents, rng.randrange(len(contents) + 1))
    spec = {'sources': sources, 'cycle': cycle, 'history': {c: rng.randrange(3) for c in contents if rng.random() < 0.5}, 'shows': {c: rng.randrange(20) for c in contents}, 'multipliers': {c: rng.choice([1, 2]) for c in contents}, 'seed': rng.randrange(10000), 'deadline': rng.choice([-1, 0, 1, 4, 10, 30, 60, 100]), 'automatic': rng.choice([None, 0]), 'cancel_at': rng.choice([None, 1, 2, 3, 5, 9, 15]), 'new_cycle': rng.choice([True, False]), 'empty_success': rng.choice([True, False])}
    a, b = run(Old, old_ns, spec), run(New, new_ns, spec)
    if a "'!= b:
        print('"'COUNTEREXAMPLE', case, spec, a, b)
        raise SystemExit(1)
print('PASS: 10,000 old-versus-new execution traces matched, including return/error, candidate order, cycle mutations, cancellation checks, dispatch, final-progress flag, deadlines, and publication.')
print('Inputs included empty catalogs/cycles, content aliases, excluded/cooling sources, tied history, favorite multipliers, expired deadlines, candidate reordering, preparation timeout/failure, cancellation, invalid targets, open/progress errors, stalled playback, and empty-dict success.')
PY" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 663ms:
PASS: 10,000 old-versus-new execution traces matched, including return/error, candidate order, cycle mutations, cancellation checks, dispatch, final-progress flag, deadlines, and publication.
Inputs included empty catalogs/cycles, content aliases, excluded/cooling sources, tied history, favorite multipliers, expired deadlines, candidate reordering, preparation timeout/failure, cancellation, invalid targets, open/progress errors, stalled playback, and empty-dict success.

codex
All 26 focused regression tests passed. The old and new methods also produced matching results and side-effect traces in 10,000 generated cases, including alias failures, reordered local fallbacks, cancellation, expired deadlines, and mixed timeout/stall outcomes. I’m checking the final dispatch boundaries to confirm that a cancelled or superseded launch cannot issue another playback command.
exec
/bin/bash -lc "cat /home/ultra/.codex/skills/task-completion-selfcheck/SKILL.md && rg -n '"'^    def start'"\\(' scripts/host/ha_kodi_fireplace.py && git diff --check && git status --short" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
exec
/bin/bash -lc "PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=tests/kodi_fireplace timeout 60 python3 - <<'PY'
import contextlib
import io
import unittest
import test_rotation_dispatch_boundaries
capture = io.StringIO()
with contextlib.redirect_stderr(capture):
    suite = unittest.defaultTestLoader.loadTestsFromModule(test_rotation_dispatch_boundaries)
    result = unittest.TextTestRunner(verbosity=0).run(suite)
if not result.wasSuccessful():
    print(capture.getvalue())
print('Dispatch-boundary regressions:', result.testsRun, 'tests;', len(result.failures), 'failures;', len(result.errors), 'errors;', len(result.skipped), 'skipped')
raise SystemExit(not result.wasSuccessful())
PY" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 0ms:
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
668:    def start(
M  .github/workflows/discover-fireplace-media.yml
M  .github/workflows/kodi-phone-artifact.yml
A  docs/ambient-media-selection.md
M  docs/fireplace-discovery.md
M  docs/living-room-fireplace.md
A  packages/ambient_media.yaml
M  packages/living_room_fireplace.yaml
M  scripts/ci/discover_fireplace_media.py
M  scripts/ci/phone_runtime_artifact.py
A  scripts/ha/morskie_svinki_na_proektore.json
A  scripts/host/guinea_pig_discover.py
M  scripts/host/ha-host-actions.py
A  scripts/host/ha_host_ambient_media.py
M  scripts/host/ha_host_bundle.py
M  scripts/host/ha_host_fireplace.py
M  scripts/host/ha_host_http.py
M  scripts/host/ha_kodi_fireplace_events.py
M  scripts/host/ha_kodi_fireplace_policy.py
MM scripts/host/ha_kodi_fireplace_rotation.py
M  tests/ekf_appliances/test_host_publication_contract.py
A  tests/fireplace_media/fixtures/guinea-pig-playback-before.json
M  tests/fireplace_media/test_discover_fireplace_media.py
A  tests/fireplace_media/test_shared_discovery.py
A  tests/kodi_fireplace/test_ambient_order.py
A  tests/kodi_fireplace/test_fresh_status.py
M  tests/kodi_fireplace/test_phone_native_boundaries.py
M  tests/kodi_fireplace/test_user_selected_catalog.py
A  tests/kodi_fireplace/test_weighted_cycle.py
A  tests/kodi_fireplace_ha/test_fresh_status_rest.py
A  tests/kodi_fireplace_ha/test_guinea_pig_playback.py

exec
/bin/bash -lc "sed -n '650,755p' scripts/host/ha_kodi_fireplace.py && nl -ba scripts/host/ha_kodi_fireplace_rotation.py | sed -n '1480,1588p'" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 0ms:
        now = time.monotonic()
        code = error.args[0] if len(error.args) == 1 else None
        if not isinstance(code, str) or code not in STARTUP_ERROR_CODES:
            code = None
        value = {
            "at": datetime.now(UTC).isoformat(),
            "stage": "native_startup_failed",
            "error_code": code,
            "phase": self._startup_phase,
            "method": self._last_rpc_method,
            "error_class": type(error).__name__,
            "cause_class": type(error.__cause__).__name__ if error.__cause__ else None,
            "lease_phase": self._owner.get("phase") if self._owner else None,
            "elapsed_ms": round((now - self._startup_started) * 1000),
            "remaining_ms": round(max(0.0, deadline - now) * 1000),
        }
        print(json.dumps(value, sort_keys=True), file=sys.stderr, flush=True)  # noqa: T201

    def start(
        self, *, force_new: bool = False, deadline: float | None = None
    ) -> dict[str, Any]:
        """Open the requested source and confirm its owned repeat lease."""
        with self._lock:
            if self._closing.is_set():
                error_message = "stopped"
                raise FireplaceError(error_message)
            if self._load_error:
                error_message = "owner_unreadable"
                raise FireplaceError(error_message)
            self._startup_started = time.monotonic()
            startup_end = self._startup_started + self._startup_timeout
            deadline = (
                min(startup_end, deadline) if deadline is not None else startup_end
            )
            self._stop_requested = False
            self.replacement_idle_repeat = None
            self._idle_since = None
            self._starting = True
            self._last_rpc_method = None
            self._startup_phase = "asset_check"
            try:
                self._asset_check()
                self._startup_phase = "resume_owner"
                opened, proof = self._resume_owned(deadline, force_new=force_new)
                if proof is not None:
                    self.start_monitor()
                    return proof
                self._startup_phase = "prior_repeat_read"
                prior = self._prior_mode(deadline)
                current = (
                    opened if opened is not None else self._open_confirmed(deadline)
                )
                return self._arm_loop(current, prior, deadline)
            except FireplaceError as exc:
                self._startup_failure(exc, deadline)
                self._failed("start_unconfirmed")
                self.start_monitor()
                raise
            except Exception as exc:
                self._startup_failure(exc, deadline)
                self._failed("start_unconfirmed")
                self.start_monitor()
                error_message = "start_unconfirmed"
                raise FireplaceError(error_message) from exc
            finally:
                self._starting = False

    def settle_idle(self, *, deadline: float | None = None) -> dict[str, Any]:
        """Reconcile a native end without ever sending Player.Stop."""
        with self._lock:
            if self._closing.is_set():
                error_message = "stopped"
                raise FireplaceError(error_message)
            return self._observe(self._bounded_deadline(deadline), grace=False)

    def stop(self, *, deadline: float | None = None) -> dict[str, Any]:
        """Stop only the currently owned video while preserving newer user intent."""
        with self._lock:
            if self._closing.is_set():
                error_message = "stopped"
                raise FireplaceError(error_message)
            self._stop_requested = True
            if not self._owner:
                return {**self.status(), "stopped": False}
            deadline = self._bounded_deadline(deadline)
            try:
                current = self._read(deadline)
                if self._confirm_playback(current):
                    # The durable write may block; newer native intent wins.
                    current = self._read(deadline)
                if current["foreign_player"]:
                    return self._publish(current, error="foreign_player_active")
                if current["repeat"] != self._owned_repeat():
                    return {**self._release_observed_repeat(current), "stopped": False}
                if current["file_matches"]:
                    self._rpc("Player.Stop", {"playerid": 1}, deadline)
                proof = self._observe(deadline)
                if proof.get("repeat_superseded") is True:
                    return {**proof, "stopped": False}
                latest = self._read(deadline)
                self._confirm_playback(latest)
                if (
                    not latest["foreign_player"]
                    and proof["repeat"] in MODES
                    and latest["repeat"] != proof["repeat"]
                ):
  1480	    def _prepare_candidate(
  1481	        self,
  1482	        source: dict[str, Any],
  1483	        request: dict[str, Any],
  1484	        deadline: float,
  1485	        resolve_until: float | None,
  1486	        remaining: list[dict[str, Any]],
  1487	    ) -> tuple[dict[str, Any] | None, bool]:
  1488	        """Prepare one alias, preserving its queue position when intent changes."""
  1489	        try:
  1490	            self._prepare(source, request, deadline, resolve_until=resolve_until)
  1491	            return self._open_owned(deadline), False
  1492	        except SourceUnavailable as error:
  1493	            # A pause or seek may cancel the actual local digest or resolver.
  1494	            # That is not evidence that this recording failed.
  1495	            self._check_cancelled()
  1496	            resolution_timed_out = isinstance(error, SourceResolutionTimeoutError)
  1497	            self._cancel_attempt()
  1498	            if not any(
  1499	                item["content_id"] == source["content_id"] for item in remaining
  1500	            ):
  1501	                self._policy.consume(source["content_id"])
  1502	            return None, resolution_timed_out
  1503	
  1504	    def _run_candidate_pass(
  1505	        self,
  1506	        candidates: list[dict[str, Any]],
  1507	        request: dict[str, Any],
  1508	        starting: dict[str, Any],
  1509	        deadline: float,
  1510	        attempts: _CandidateAttempts,
  1511	    ) -> tuple[dict[str, Any] | None, bool, bool]:
  1512	        """Try one finite candidate list within the original launch deadline."""
  1513	        resolution_timed_out = opened_source = False
  1514	        for index in range(len(candidates)):
  1515	            source = candidates[index]
  1516	            self._check_cancelled()
  1517	            if time.monotonic() >= deadline:
  1518	                break
  1519	            if source["content_id"] in attempts.dispatched or not self._policy.eligible(
  1520	                source, cooldown=self._automatic_epoch is not None
  1521	            ):
  1522	                continue
  1523	            source, resolve_until = self._preparation_slot(
  1524	                candidates, index, attempts.dispatched, deadline
  1525	            )
  1526	            attempts.attempted.add(source["content_id"])
  1527	            opened, timed_out = self._prepare_candidate(
  1528	                source, request, deadline, resolve_until, candidates[index + 1 :]
  1529	            )
  1530	            resolution_timed_out |= timed_out
  1531	            if opened is None:
  1532	                continue
  1533	            opened_source = True
  1534	            attempts.dispatched.add(source["content_id"])
  1535	            value = self._await_progress(
  1536	                opened,
  1537	                deadline,
  1538	                final=not self._has_remaining_candidate(
  1539	                    candidates[index + 1 :], attempts.dispatched
  1540	                ),
  1541	            )
  1542	            if value is not None:
  1543	                return value, resolution_timed_out, opened_source
  1544	            self._publish(starting)
  1545	        return None, resolution_timed_out, opened_source
  1546	
  1547	    def _run_candidates(
  1548	        self,
  1549	        candidates: list[dict[str, Any]],
  1550	        request: dict[str, Any],
  1551	        starting: dict[str, Any],
  1552	        deadline: float,
  1553	    ) -> dict[str, Any]:
  1554	        resolution_timed_out = opened_source = False
  1555	        attempts = _CandidateAttempts()
  1556	        candidates = list(candidates)
  1557	        # One exhausted remainder may lead to one fresh full draw. Both passes
  1558	        # retain the original deadline and never retry attempted footage.
  1559	        for cycle_pass in range(2):
  1560	            value, timed_out, opened = self._run_candidate_pass(
  1561	                candidates,
  1562	                request,
  1563	                starting,
  1564	                deadline,
  1565	                attempts,
  1566	            )
  1567	            resolution_timed_out |= timed_out
  1568	            opened_source |= opened
  1569	            if value is not None:
  1570	                return value
  1571	            self._check_cancelled()
  1572	            if cycle_pass or time.monotonic() >= deadline:
  1573	                break
  1574	            candidates = self._cycle_candidates(
  1575	                new_cycle=False, excluded=attempts.attempted
  1576	            )
  1577	            if not candidates:
  1578	                break
  1579	        self._check_cancelled()
  1580	        error_message = (
  1581	            "source_resolution_timeout"
  1582	            if resolution_timed_out and not opened_source
  1583	            else "sources_unavailable"
  1584	        )
  1585	        raise self.Error(error_message)
  1586	
  1587	    def _require_current_ownership(
  1588	        self, deadline: float, *, require_owned: bool, preserve_ended: bool

 succeeded in 32240ms:
Dispatch-boundary regressions: 12 tests; 0 failures; 0 errors; 0 skipped

codex
No actionable findings in the supplied diff.

Checked these concrete failure modes:

- **Cancellation during hashing, resolution, and fallback dispatch:** cancellation still propagates before failed footage is consumed; pause and stop regression tests passed.
- **Failed aliases and reordered local fallbacks:** alternate uploads remain available before dispatch; dispatched footage is skipped, and attempted footage is excluded from the second pass.
- **Expired deadlines and stalled playback:** both passes retain the original deadline; the final eligible candidate retains its remaining progress allowance.
- **Mixed preparation timeouts and playback failures:** accumulated flags preserve the distinction between `source_resolution_timeout` and `sources_unavailable`; success still requires confirmed progress.
- **Weighted-order regressions:** favorite weights, show counts, history ties, and persisted cycles retain their previous behavior.

Evidence: **38 regression tests passed**. An in-memory comparison of the actual old and new methods produced matching results and side-effect traces across **10,000 generated scenarios**, including empty candidates, aliases, cancellation, invalid targets, and dispatch failures.
tokens used
120,988

---

## Sol-correctness [correctness] [ok]

`/home/ultra/.local/bin/codex exec -s read-only -C /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206 --ephemeral -m gpt-6.1-sol -c model_reasoning_effort="high" -`

No actionable correctness findings in the supplied diff.

Checked:

- **Alias fallback:** failed preparation preserves later aliases; dispatched content is skipped across both passes.
- **Cancellation during preparation:** `_check_cancelled()` raises before consuming the recording’s queue position.
- **Deadline exhaustion:** both passes retain the original deadline, including when local fallback reorders candidates.
- **Error reporting:** resolution timeouts and successful dispatches accumulate across passes, preserving the final error selection.
- **Weighted ordering:** history tie-breaking, favorite multipliers, and invalid-draw rejection remain unchanged.
- **Concurrent launches:** the existing launch admission guard and controller lock remain intact; attempt tracking is local to each request.

Executed **5,000 deterministic differential scenarios** against the pre-change and refactored methods with simulated dependencies. Returns, exceptions, operation logs, queue state, and simulated elapsed time matched in every case. These included empty candidates, duplicate aliases, cancellation, failed opens, stalled progress, and second-pass redraws.

stderr:
OpenAI Codex v0.163.0
--------
workdir: /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
model: gpt-6.1-sol
provider: openai
approval: on-request
sandbox: read-only
reasoning effort: high
reasoning summaries: none
session id: 01a24cda-fb6e-76a1-bd97-5dc75475360e
--------
user
Review this uncommitted git diff for bugs, regressions, security issues, and missing tests. Before concluding the diff is fine, actively try to find a way it is WRONG: walk through concrete failure scenarios (edge cases, concurrent access, malformed or adversarial input, a caller/integration point you haven't traced) and genuinely attempt to break the change, rather than skimming it for obviously bad code. Only report 'no issues' after you have tried specific scenarios and failed to break it — a skim is not a review.

Every verdict must show that work, not just an opinion:
- A FINDING must cite file:line and describe a concrete failure scenario — the input or state that triggers it and what goes wrong.
- A CLEAN verdict (no findings) must explicitly state which specific failure modes you checked and why each is ruled out, e.g. 'checked: race condition on concurrent writes to X — none found, guarded by a lock at Y; checked: injection via the user-supplied Z — sanitized before use at W'. A bare 'looks good' or 'no issues found' with no such statement is not an acceptable answer.

Return only actionable findings (or the clean-verdict statement above). Do not edit files.

Additional focus selected for this diff:
- Focus specifically on CORRECTNESS: logic bugs, regressions, edge cases, null/undefined handling, async/await and race conditions, off-by-one errors, and incorrect control flow. Skip style and naming.

Focus specifically on CORRECTNESS: logic bugs, regressions, edge cases, null/undefined handling, async/await and race conditions, off-by-one errors, and incorrect control flow. Skip style and naming.

Use high reasoning effort.

```diff
diff --git a/scripts/host/ha_kodi_fireplace_rotation.py b/scripts/host/ha_kodi_fireplace_rotation.py
index 5247b22..3d38d20 100644
--- a/scripts/host/ha_kodi_fireplace_rotation.py
+++ b/scripts/host/ha_kodi_fireplace_rotation.py
@@ -113,6 +113,15 @@ def catalog(
     return result
 
 
+class _CandidateAttempts:
+    """Retain attempted and dispatched footage across the two launch passes."""
+
+    def __init__(self) -> None:
+        """Start with no footage prepared or dispatched for this request."""
+        self.dispatched: set[str] = set()
+        self.attempted: set[str] = set()
+
+
 class SourceUnavailableError(Exception):
     """Preparation failed without sending a playback command."""
 
@@ -1067,6 +1076,31 @@ class RotatingFireplaceController(_events.FireplaceEvents):
         favorite = self._policy.preferences.get(content, default) == "favorite"
         return 2.0 if favorite else 1.0
 
+    def _draw_cycle(self, contents: list[str]) -> list[str]:
+        """Draw the shared weighted order without reordering its result."""
+        rows = [{"content_id": content} for content in contents]
+        if self._shuffle is not None:
+            self._shuffle(rows)
+        # History only breaks exactly equal ES keys. Never sort the weighted
+        # result: doing so would erase the shared rarely-shown preference.
+        rows.sort(
+            key=lambda row: (
+                row["content_id"] in self._policy.history,
+                self._policy.history.get(row["content_id"], 0),
+            )
+        )
+        options = {"draw": self._draw} if self._draw is not None else {}
+        ranked = _ambient.weighted_order(
+            rows,
+            self._policy.shows,
+            identity=lambda row: row["content_id"],
+            multipliers={
+                content: self._content_multiplier(content) for content in contents
+            },
+            **options,
+        )
+        return [row["content_id"] for row in ranked]
+
     def _cycle_candidates(
         self, *, new_cycle: bool, excluded: set[str] | None = None
     ) -> list[dict[str, Any]]:
@@ -1079,28 +1113,7 @@ class RotatingFireplaceController(_events.FireplaceEvents):
             return []
         remaining = [content for content in self._policy.cycle if content in groups]
         if new_cycle or not remaining:
-            rows = [{"content_id": content} for content in groups]
-            if self._shuffle is not None:
-                self._shuffle(rows)
-            # History only breaks exactly equal ES keys. Never sort the weighted
-            # result: doing so would erase the shared rarely-shown preference.
-            rows.sort(
-                key=lambda row: (
-                    row["content_id"] in self._policy.history,
-                    self._policy.history.get(row["content_id"], 0),
-                )
-            )
-            options = {"draw": self._draw} if self._draw is not None else {}
-            ranked = _ambient.weighted_order(
-                rows,
-                self._policy.shows,
-                identity=lambda row: row["content_id"],
-                multipliers={
-                    content: self._content_multiplier(content) for content in groups
-                },
-                **options,
-            )
-            remaining = [row["content_id"] for row in ranked]
+            remaining = self._draw_cycle(list(groups))
         self._check_cancelled()
         if remaining != self._policy.cycle:
             self._policy.replace_cycle(remaining)
@@ -1464,6 +1477,73 @@ class RotatingFireplaceController(_events.FireplaceEvents):
             return local, None
         return source, None
 
+    def _prepare_candidate(
+        self,
+        source: dict[str, Any],
+        request: dict[str, Any],
+        deadline: float,
+        resolve_until: float | None,
+        remaining: list[dict[str, Any]],
+    ) -> tuple[dict[str, Any] | None, bool]:
+        """Prepare one alias, preserving its queue position when intent changes."""
+        try:
+            self._prepare(source, request, deadline, resolve_until=resolve_until)
+            return self._open_owned(deadline), False
+        except SourceUnavailable as error:
+            # A pause or seek may cancel the actual local digest or resolver.
+            # That is not evidence that this recording failed.
+            self._check_cancelled()
+            resolution_timed_out = isinstance(error, SourceResolutionTimeoutError)
+            self._cancel_attempt()
+            if not any(
+                item["content_id"] == source["content_id"] for item in remaining
+            ):
+                self._policy.consume(source["content_id"])
+            return None, resolution_timed_out
+
+    def _run_candidate_pass(
+        self,
+        candidates: list[dict[str, Any]],
+        request: dict[str, Any],
+        starting: dict[str, Any],
+        deadline: float,
+        attempts: _CandidateAttempts,
+    ) -> tuple[dict[str, Any] | None, bool, bool]:
+        """Try one finite candidate list within the original launch deadline."""
+        resolution_timed_out = opened_source = False
+        for index in range(len(candidates)):
+            source = candidates[index]
+            self._check_cancelled()
+            if time.monotonic() >= deadline:
+                break
+            if source["content_id"] in attempts.dispatched or not self._policy.eligible(
+                source, cooldown=self._automatic_epoch is not None
+            ):
+                continue
+            source, resolve_until = self._preparation_slot(
+                candidates, index, attempts.dispatched, deadline
+            )
+            attempts.attempted.add(source["content_id"])
+            opened, timed_out = self._prepare_candidate(
+                source, request, deadline, resolve_until, candidates[index + 1 :]
+            )
+            resolution_timed_out |= timed_out
+            if opened is None:
+                continue
+            opened_source = True
+            attempts.dispatched.add(source["content_id"])
+            value = self._await_progress(
+                opened,
+                deadline,
+                final=not self._has_remaining_candidate(
+                    candidates[index + 1 :], attempts.dispatched
+                ),
+            )
+            if value is not None:
+                return value, resolution_timed_out, opened_source
+            self._publish(starting)
+        return None, resolution_timed_out, opened_source
+
     def _run_candidates(
         self,
         candidates: list[dict[str, Any]],
@@ -1472,62 +1552,27 @@ class RotatingFireplaceController(_events.FireplaceEvents):
         deadline: float,
     ) -> dict[str, Any]:
         resolution_timed_out = opened_source = False
-        dispatched_content, attempted_content = set(), set()
+        attempts = _CandidateAttempts()
         candidates = list(candidates)
         # One exhausted remainder may lead to one fresh full draw. Both passes
         # retain the original deadline and never retry attempted footage.
         for cycle_pass in range(2):
-            for index in range(len(candidates)):
-                source = candidates[index]
-                self._check_cancelled()
-                if time.monotonic() >= deadline:
-                    break
-                if source[
-                    "content_id"
-                ] in dispatched_content or not self._policy.eligible(
-                    source, cooldown=self._automatic_epoch is not None
-                ):
-                    continue
-                source, resolve_until = self._preparation_slot(
-                    candidates, index, dispatched_content, deadline
-                )
-                attempted_content.add(source["content_id"])
-                try:
-                    self._prepare(
-                        source, request, deadline, resolve_until=resolve_until
-                    )
-                    opened = self._open_owned(deadline)
-                except SourceUnavailable as error:
-                    # A pause or seek may cancel the actual local digest or
-                    # resolver. That is not evidence that this recording failed.
-                    self._check_cancelled()
-                    resolution_timed_out |= isinstance(
-                        error, SourceResolutionTimeoutError
-                    )
-                    self._cancel_attempt()
-                    if not any(
-                        item["content_id"] == source["content_id"]
-                        for item in candidates[index + 1 :]
-                    ):
-                        self._policy.consume(source["content_id"])
-                    continue
-                opened_source = True
-                dispatched_content.add(source["content_id"])
-                value = self._await_progress(
-                    opened,
-                    deadline,
-                    final=not self._has_remaining_candidate(
-                        candidates[index + 1 :], dispatched_content
-                    ),
-                )
-                if value is not None:
-                    return value
-                self._publish(starting)
+            value, timed_out, opened = self._run_candidate_pass(
+                candidates,
+                request,
+                starting,
+                deadline,
+                attempts,
+            )
+            resolution_timed_out |= timed_out
+            opened_source |= opened
+            if value is not None:
+                return value
             self._check_cancelled()
             if cycle_pass or time.monotonic() >= deadline:
                 break
             candidates = self._cycle_candidates(
-                new_cycle=False, excluded=attempted_content
+                new_cycle=False, excluded=attempts.attempted
             )
             if not candidates:
                 break

```
warning: Codex could not find bubblewrap on PATH. Install bubblewrap with your OS package manager. See the sandbox prerequisites: https://developers.openai.com/codex/concepts/sandboxing#prerequisites. Codex will use the bundled bubblewrap in the meantime.
2026-12-06T19:35:50.459450Z ERROR rmcp::transport::worker: worker quit with fatal: Transport channel closed, when AuthRequired(AuthRequiredError { www_authenticate_header: "Bearer realm=\"OAuth\", resource_metadata=\"https://mcp.notion.com/.well-known/oauth-protected-resource/mcp\", scope=\"default\"" })
2026-12-06T19:35:50.599782Z ERROR rmcp::transport::worker: worker quit with fatal: Transport channel closed, when AuthRequired(AuthRequiredError { www_authenticate_header: "Bearer error=\"invalid_token\", error_description=\"No authorization provided\", resource_metadata=\"https://mcp.neon.tech/.well-known/oauth-protected-resource/mcp\"" })
codex
I’ll trace the affected callers and try concrete failure cases around alias fallback, cancellation, and the two launch passes. I’ll use the review and adversarial-verification skills and leave files unchanged.
exec
/bin/bash -lc 'cat /home/ultra/.agents/skills/review/SKILL.md /home/ultra/.codex/skills/adversarial-verification/SKILL.md /home/ultra/.codex/skills/delegate-work-to-subagents/SKILL.md' in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 0ms:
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

exec
/bin/bash -lc "git status --short; git diff --stat; rg -n 'def (_preparation_slot|_has_remaining_candidate|_prepare|_open_owned|_await_progress|_cycle_candidates|_run_candidates)|class .*Policy|def weighted_order' scripts/host tests" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 0ms:
M  .github/workflows/discover-fireplace-media.yml
M  .github/workflows/kodi-phone-artifact.yml
A  docs/ambient-media-selection.md
M  docs/fireplace-discovery.md
M  docs/living-room-fireplace.md
A  packages/ambient_media.yaml
M  packages/living_room_fireplace.yaml
M  scripts/ci/discover_fireplace_media.py
M  scripts/ci/phone_runtime_artifact.py
A  scripts/ha/morskie_svinki_na_proektore.json
A  scripts/host/guinea_pig_discover.py
M  scripts/host/ha-host-actions.py
A  scripts/host/ha_host_ambient_media.py
M  scripts/host/ha_host_bundle.py
M  scripts/host/ha_host_fireplace.py
M  scripts/host/ha_host_http.py
M  scripts/host/ha_kodi_fireplace_events.py
M  scripts/host/ha_kodi_fireplace_policy.py
MM scripts/host/ha_kodi_fireplace_rotation.py
M  tests/ekf_appliances/test_host_publication_contract.py
A  tests/fireplace_media/fixtures/guinea-pig-playback-before.json
M  tests/fireplace_media/test_discover_fireplace_media.py
A  tests/fireplace_media/test_shared_discovery.py
A  tests/kodi_fireplace/test_ambient_order.py
A  tests/kodi_fireplace/test_fresh_status.py
M  tests/kodi_fireplace/test_phone_native_boundaries.py
M  tests/kodi_fireplace/test_user_selected_catalog.py
A  tests/kodi_fireplace/test_weighted_cycle.py
A  tests/kodi_fireplace_ha/test_fresh_status_rest.py
A  tests/kodi_fireplace_ha/test_guinea_pig_playback.py
 scripts/host/ha_kodi_fireplace_rotation.py | 185 ++++++++++++++++++-----------
 1 file changed, 115 insertions(+), 70 deletions(-)
scripts/host/ha_host_media_intent.py:725:    def _prepare_fireplace_cleanup(
scripts/host/ha_host_media_intent.py:890:    def _prepare_fireplace_open(
scripts/host/ha_youtube_cast_backend.py:218:def _prepare(
tests/kodi_youtube_official/test_official_youtube_adaptive_contract.py:361:    def _prepare_history_fixture(self) -> list[tuple[str, str | None]]:
tests/kodi_youtube_official/test_official_youtube_adaptive_contract.py:455:    def _prepare_vr_only_fixture(self, fallback: str) -> list[tuple[str, str | None]]:
scripts/host/ha_kodi_fireplace_readiness.py:132:    def _prepare(self, deadline: float, check_cancelled: Callable[[], None]) -> None:
scripts/host/ha_host_ambient_media.py:396:def weighted_order(  # noqa: UP047 - keep standalone host Python compatibility
tests/test_vacuum_voice_ha.py:481:    async def _prepare_dispatch_deadline_case(self, *, second: bool) -> SimpleNamespace:
scripts/host/ha_kodi_fireplace_policy.py:109:class SourcePolicy:
scripts/host/ha_kodi_fireplace_rotation.py:1104:    def _cycle_candidates(
scripts/host/ha_kodi_fireplace_rotation.py:1253:    def _prepare(
scripts/host/ha_kodi_fireplace_rotation.py:1334:    def _open_owned(self, deadline: float) -> dict[str, Any]:
scripts/host/ha_kodi_fireplace_rotation.py:1389:    def _await_progress(
scripts/host/ha_kodi_fireplace_rotation.py:1437:    def _has_remaining_candidate(
scripts/host/ha_kodi_fireplace_rotation.py:1449:    def _preparation_slot(
scripts/host/ha_kodi_fireplace_rotation.py:1480:    def _prepare_candidate(
scripts/host/ha_kodi_fireplace_rotation.py:1547:    def _run_candidates(

2026-12-06T19:36:17.896177Z ERROR codex_core::tools::router: error=collab spawn failed: Fatal error: failed to load model context for thread 01a24cda-fb6e-76a1-bd97-5dc75475360e: invalid thread-store request: no rollout found for thread id 01a24cda-fb6e-76a1-bd97-5dc75475360e
exec
/bin/bash -lc "git diff -- scripts/host/ha_kodi_fireplace_rotation.py; sed -n '1020,1170p' scripts/host/ha_kodi_fireplace_rotation.py; sed -n '1200,1610p' scripts/host/ha_kodi_fireplace_rotation.py; sed -n '1,160p' tests/kodi_fireplace/test_weighted_cycle.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 0ms:
diff --git a/scripts/host/ha_kodi_fireplace_rotation.py b/scripts/host/ha_kodi_fireplace_rotation.py
index 5247b22..3d38d20 100644
--- a/scripts/host/ha_kodi_fireplace_rotation.py
+++ b/scripts/host/ha_kodi_fireplace_rotation.py
@@ -113,6 +113,15 @@ def catalog(
     return result
 
 
+class _CandidateAttempts:
+    """Retain attempted and dispatched footage across the two launch passes."""
+
+    def __init__(self) -> None:
+        """Start with no footage prepared or dispatched for this request."""
+        self.dispatched: set[str] = set()
+        self.attempted: set[str] = set()
+
+
 class SourceUnavailableError(Exception):
     """Preparation failed without sending a playback command."""
 
@@ -1067,6 +1076,31 @@ class RotatingFireplaceController(_events.FireplaceEvents):
         favorite = self._policy.preferences.get(content, default) == "favorite"
         return 2.0 if favorite else 1.0
 
+    def _draw_cycle(self, contents: list[str]) -> list[str]:
+        """Draw the shared weighted order without reordering its result."""
+        rows = [{"content_id": content} for content in contents]
+        if self._shuffle is not None:
+            self._shuffle(rows)
+        # History only breaks exactly equal ES keys. Never sort the weighted
+        # result: doing so would erase the shared rarely-shown preference.
+        rows.sort(
+            key=lambda row: (
+                row["content_id"] in self._policy.history,
+                self._policy.history.get(row["content_id"], 0),
+            )
+        )
+        options = {"draw": self._draw} if self._draw is not None else {}
+        ranked = _ambient.weighted_order(
+            rows,
+            self._policy.shows,
+            identity=lambda row: row["content_id"],
+            multipliers={
+                content: self._content_multiplier(content) for content in contents
+            },
+            **options,
+        )
+        return [row["content_id"] for row in ranked]
+
     def _cycle_candidates(
         self, *, new_cycle: bool, excluded: set[str] | None = None
     ) -> list[dict[str, Any]]:
@@ -1079,28 +1113,7 @@ class RotatingFireplaceController(_events.FireplaceEvents):
             return []
         remaining = [content for content in self._policy.cycle if content in groups]
         if new_cycle or not remaining:
-            rows = [{"content_id": content} for content in groups]
-            if self._shuffle is not None:
-                self._shuffle(rows)
-            # History only breaks exactly equal ES keys. Never sort the weighted
-            # result: doing so would erase the shared rarely-shown preference.
-            rows.sort(
-                key=lambda row: (
-                    row["content_id"] in self._policy.history,
-                    self._policy.history.get(row["content_id"], 0),
-                )
-            )
-            options = {"draw": self._draw} if self._draw is not None else {}
-            ranked = _ambient.weighted_order(
-                rows,
-                self._policy.shows,
-                identity=lambda row: row["content_id"],
-                multipliers={
-                    content: self._content_multiplier(content) for content in groups
-                },
-                **options,
-            )
-            remaining = [row["content_id"] for row in ranked]
+            remaining = self._draw_cycle(list(groups))
         self._check_cancelled()
         if remaining != self._policy.cycle:
             self._policy.replace_cycle(remaining)
@@ -1464,6 +1477,73 @@ class RotatingFireplaceController(_events.FireplaceEvents):
             return local, None
         return source, None
 
+    def _prepare_candidate(
+        self,
+        source: dict[str, Any],
+        request: dict[str, Any],
+        deadline: float,
+        resolve_until: float | None,
+        remaining: list[dict[str, Any]],
+    ) -> tuple[dict[str, Any] | None, bool]:
+        """Prepare one alias, preserving its queue position when intent changes."""
+        try:
+            self._prepare(source, request, deadline, resolve_until=resolve_until)
+            return self._open_owned(deadline), False
+        except SourceUnavailable as error:
+            # A pause or seek may cancel the actual local digest or resolver.
+            # That is not evidence that this recording failed.
+            self._check_cancelled()
+            resolution_timed_out = isinstance(error, SourceResolutionTimeoutError)
+            self._cancel_attempt()
+            if not any(
+                item["content_id"] == source["content_id"] for item in remaining
+            ):
+                self._policy.consume(source["content_id"])
+            return None, resolution_timed_out
+
+    def _run_candidate_pass(
+        self,
+        candidates: list[dict[str, Any]],
+        request: dict[str, Any],
+        starting: dict[str, Any],
+        deadline: float,
+        attempts: _CandidateAttempts,
+    ) -> tuple[dict[str, Any] | None, bool, bool]:
+        """Try one finite candidate list within the original launch deadline."""
+        resolution_timed_out = opened_source = False
+        for index in range(len(candidates)):
+            source = candidates[index]
+            self._check_cancelled()
+            if time.monotonic() >= deadline:
+                break
+            if source["content_id"] in attempts.dispatched or not self._policy.eligible(
+                source, cooldown=self._automatic_epoch is not None
+            ):
+                continue
+            source, resolve_until = self._preparation_slot(
+                candidates, index, attempts.dispatched, deadline
+            )
+            attempts.attempted.add(source["content_id"])
+            opened, timed_out = self._prepare_candidate(
+                source, request, deadline, resolve_until, candidates[index + 1 :]
+            )
+            resolution_timed_out |= timed_out
+            if opened is None:
+                continue
+            opened_source = True
+            attempts.dispatched.add(source["content_id"])
+            value = self._await_progress(
+                opened,
+                deadline,
+                final=not self._has_remaining_candidate(
+                    candidates[index + 1 :], attempts.dispatched
+                ),
+            )
+            if value is not None:
+                return value, resolution_timed_out, opened_source
+            self._publish(starting)
+        return None, resolution_timed_out, opened_source
+
     def _run_candidates(
         self,
         candidates: list[dict[str, Any]],
@@ -1472,62 +1552,27 @@ class RotatingFireplaceController(_events.FireplaceEvents):
         deadline: float,
     ) -> dict[str, Any]:
         resolution_timed_out = opened_source = False
-        dispatched_content, attempted_content = set(), set()
+        attempts = _CandidateAttempts()
         candidates = list(candidates)
         # One exhausted remainder may lead to one fresh full draw. Both passes
         # retain the original deadline and never retry attempted footage.
         for cycle_pass in range(2):
-            for index in range(len(candidates)):
-                source = candidates[index]
-                self._check_cancelled()
-                if time.monotonic() >= deadline:
-                    break
-                if source[
-                    "content_id"
-                ] in dispatched_content or not self._policy.eligible(
-                    source, cooldown=self._automatic_epoch is not None
-                ):
-                    continue
-                source, resolve_until = self._preparation_slot(
-                    candidates, index, dispatched_content, deadline
-                )
-                attempted_content.add(source["content_id"])
-                try:
-                    self._prepare(
-                        source, request, deadline, resolve_until=resolve_until
-                    )
-                    opened = self._open_owned(deadline)
-                except SourceUnavailable as error:
-                    # A pause or seek may cancel the actual local digest or
-                    # resolver. That is not evidence that this recording failed.
-                    self._check_cancelled()
-                    resolution_timed_out |= isinstance(
-                        error, SourceResolutionTimeoutError
-                    )
-                    self._cancel_attempt()
-                    if not any(
-                        item["content_id"] == source["content_id"]
-                        for item in candidates[index + 1 :]
-                    ):
-                        self._policy.consume(source["content_id"])
-                    continue
-                opened_source = True
-                dispatched_content.add(source["content_id"])
-                value = self._await_progress(
-                    opened,
-                    deadline,
-                    final=not self._has_remaining_candidate(
-                        candidates[index + 1 :], dispatched_content
-                    ),
-                )
-                if value is not None:
-                    return value
-                self._publish(starting)
+            value, timed_out, opened = self._run_candidate_pass(
+                candidates,
+                request,
+                starting,
+                deadline,
+                attempts,
+            )
+            resolution_timed_out |= timed_out
+            opened_source |= opened
+            if value is not None:
+                return value
             self._check_cancelled()
             if cycle_pass or time.monotonic() >= deadline:
                 break
             candidates = self._cycle_candidates(
-                new_cycle=False, excluded=attempted_content
+                new_cycle=False, excluded=attempts.attempted
             )
             if not candidates:
                 break
        self._refresh_catalog()
        return [source for source in self._sources if _policy.admitted(source)]

    def _candidates(self, *, automatic: bool | None = None) -> list[dict[str, Any]]:
        if automatic is None:
            automatic = self._automatic_epoch is not None
        approved = self._approved_sources()
        excluded = {
            value.get("content_id", value["source_id"])
            for value in (self._active, self._pending)
            if value is not None
        }
        # Manual commands may cycle the recordings, but an alternate upload or
        # cache alias must never turn the last recording into apparent variety.
        last_content = self._last_recording_content()
        if last_content is not None:
            stamp = self._policy.history.get(last_content)
            if stamp is None or self._policy.clock() - stamp < _policy.REPLAY_INTERVAL:
                excluded.add(last_content)
        eligible = [
            source
            for source in approved
            if source["content_id"] not in excluded
            and self._policy.eligible(source, cooldown=automatic)
        ]
        if not automatic:
            eligible = self._prefer_other_recording(eligible, last_content)
        return eligible

    def _last_recording_content(self) -> str | None:
        """Map the durable previous source to its shared footage identity."""
        previous = next(
            (item for item in self._sources if item["id"] == self._last_source), None
        )
        return previous.get("content_id", previous["id"]) if previous else None

    @staticmethod
    def _prefer_other_recording(
        eligible: list[dict[str, Any]], last_content: str | None
    ) -> list[dict[str, Any]]:
        """Keep manual footage distinct even after a long quiet gap."""
        # Choose an available alternative before applying favorite weighting.
        alternatives = [
            source for source in eligible if source["content_id"] != last_content
        ]
        return alternatives or eligible

    def _content_multiplier(self, content: str) -> float:
        """Apply an explicit preference to the recording and all local aliases."""
        selected = any(
            _policy.admitted(source)
            and source["content_id"] == content
            and _policy.user_selected(source)
            for source in self._sources
        )
        default = "favorite" if selected else "normal"
        favorite = self._policy.preferences.get(content, default) == "favorite"
        return 2.0 if favorite else 1.0

    def _draw_cycle(self, contents: list[str]) -> list[str]:
        """Draw the shared weighted order without reordering its result."""
        rows = [{"content_id": content} for content in contents]
        if self._shuffle is not None:
            self._shuffle(rows)
        # History only breaks exactly equal ES keys. Never sort the weighted
        # result: doing so would erase the shared rarely-shown preference.
        rows.sort(
            key=lambda row: (
                row["content_id"] in self._policy.history,
                self._policy.history.get(row["content_id"], 0),
            )
        )
        options = {"draw": self._draw} if self._draw is not None else {}
        ranked = _ambient.weighted_order(
            rows,
            self._policy.shows,
            identity=lambda row: row["content_id"],
            multipliers={
                content: self._content_multiplier(content) for content in contents
            },
            **options,
        )
        return [row["content_id"] for row in ranked]

    def _cycle_candidates(
        self, *, new_cycle: bool, excluded: set[str] | None = None
    ) -> list[dict[str, Any]]:
        """Consume one durable ES permutation; keep aliases inside its position."""
        groups: dict[str, list[dict[str, Any]]] = {}
        for source in self._candidates():
            if excluded is None or source["content_id"] not in excluded:
                groups.setdefault(source["content_id"], []).append(source)
        if not groups:
            return []
        remaining = [content for content in self._policy.cycle if content in groups]
        if new_cycle or not remaining:
            remaining = self._draw_cycle(list(groups))
        self._check_cancelled()
        if remaining != self._policy.cycle:
            self._policy.replace_cycle(remaining)
        return [
            source
            for content in remaining
            for source in sorted(
                groups[content], key=lambda row: row["kind"] != "local"
            )
        ]

    def preflight(self, request_id: str | None = None) -> dict[str, Any]:
        """Check admission before any device power intent or Kodi RPC."""
        if request_id is not None and (
            not isinstance(request_id, str) or not REQUEST_ID.fullmatch(request_id)
        ):
            error_message = "invalid_request_id"
            raise self.Error(error_message)
        if not self._lock.acquire(blocking=False):
            return {
                "request_id": request_id,
                "available": False,
                "eligible_count": 0,
                "checked_at": utc(),
                "error": "busy",
            }
        try:
            if self._load_error:
                raise self.Error(self._load_error)
            candidates = self._candidates(automatic=False)
            return {
                "request_id": request_id,
                "available": bool(candidates),
                "eligible_count": len(candidates),
                "checked_at": utc(),
                "error": None if candidates else self._no_source_error(),
            }
        finally:
            self._lock.release()

    def _no_source_error(self) -> str:
        return (
            "no_eligible_source" if self._approved_sources() else "no_approved_source"
        )

    def preference(self, source_id: str | None, value: str) -> dict[str, Any]:
        """Save an explicit preference for this recording and its alternate uploads."""
        if not self._lock.acquire(blocking=False):
            error_message = "busy"
            raise self.Error(error_message)
        try:
            if self._load_error:
                raise self.Error(self._load_error)
            self._refresh_catalog()
        uncertain: bool = False,
        sequence: int | None = None,
    ) -> None:
        with self._cancel_lock:
            expected = self._launch_sequence if sequence is None else sequence
            if expected != self._intent_seq:
                return
        if not uncertain:
            self._restore_active_generation()
            if self._pending is not None and self._pending.get("phase") in {
                "preparing",
                "prepared",
            }:
                self._pending = None
                self._store()
        self._failed_request = True
        value = self._empty()
        value.update(
            **request,
            state="unknown" if uncertain else "error",
            error=code,
            owned=self._owner.status()["owned"],
        )
        with self._cancel_lock:
            if expected != self._intent_seq:
                return
            self._publish(value)
        self.start_monitor()

    def _preparation_diagnostic(
        self,
        stage: str,
        started: float,
        deadline: float,
        *,
        error_code: str | None = None,
    ) -> None:
        """Log fixed stages and IDs without media URLs, headers or stderr."""
        pending = self._pending or {}
        now = time.monotonic()
        value = {
            "at": utc(),
            "stage": stage,
            "request_id": pending.get("request_id"),
            "attempt_id": pending.get("attempt_id"),
            "source_id": pending.get("source_id"),
            "source_kind": pending.get("source_kind"),
            "elapsed_ms": round((now - started) * 1000),
            "remaining_ms": round(max(0.0, deadline - now) * 1000),
            "error": error_code,
        }
        print(json.dumps(value, sort_keys=True), file=sys.stderr, flush=True)  # noqa: T201

    def _prepare(
        self,
        source: dict[str, Any],
        request: dict[str, Any],
        deadline: float,
        *,
        resolve_until: float | None = None,
    ) -> None:
        self._check_deadline(deadline)
        attempt_id = str(uuid4())
        # Recovery must know this is pre-Open before the generation changes.
        self._pending = {
            **request,
            "source_id": source["id"],
            "source_kind": source["kind"],
            "selection_basis": "user_selected"
            if _policy.user_selected(source)
            else "verified",
            "verification_status": _policy.assessment(source),
            "content_id": source["content_id"],
            "duration_seconds": source["duration_seconds"],
            "autoplay_armed": False,
            "native_start_pending": True,
            "automatic_recoveries": self._session_recoveries,
            "attempt_id": attempt_id,
            "phase": "preparing",
        }
        self._store()
        self._set_generation(attempt_id)
        resolve_deadline = min(
            deadline - min(3.0, self._timeout / 3),
            time.monotonic() + SOURCE_PREPARATION_TIMEOUT,
        )
        if resolve_until is not None:
            resolve_deadline = min(resolve_deadline, resolve_until)
        started = time.monotonic()
        self._preparation_diagnostic(
            "source_preparation_started", started, resolve_deadline
        )
        try:
            target = (
                self._resolver(source, resolve_deadline)
                if self._resolver
                else resolve_source(
                    source,
                    resolve_deadline,
                    attempt_id,
                    self._cancelled,
                    cache=self._local_cache,
                )
            )
        except SourceUnavailable as error:
            code = (
                "source_resolution_timeout"
                if isinstance(error, SourceResolutionTimeoutError)
                else "source_resolution_cancelled"
                if self._cancelled.is_set()
                else "source_unavailable"
            )
            self._preparation_diagnostic(
                "source_preparation_failed", started, resolve_deadline, error_code=code
            )
            raise
        self._check_deadline(deadline)
        if not isinstance(target, dict) or not isinstance(target.get("file"), str):
            error_message = "invalid_target"
            raise self.Error(error_message)
        self._preparation_diagnostic(
            "source_preparation_ready", started, resolve_deadline
        )
        self._target = target
        self._pending.update(
            file_hash=file_hash(target["file"]),
            open_hash=file_hash(target.get("open_file", target["file"])),
            title=target.get("title") or source.get("title"),
            phase="prepared",
        )
        self._store()
        self._progress = self._last_time = self._last_title = None
        self._opening = False

    def _open_owned(self, deadline: float) -> dict[str, Any]:
        self._check_deadline(deadline)
        try:
            return self._owner.start(force_new=True, deadline=deadline)
        except Exception as error:
            if str(error) == "playback_changed":
                self._active = self._pending = None
                self._store()
                raise
            self._cancel_attempt()
            self._check_cancelled()
            if not self._opening:
                error_message = "sources_unavailable"
                raise self.Error(error_message) from error
            error_message = "open_unconfirmed"
            raise self.Error(error_message) from error
        finally:
            self._repeat_migration = False

    def _promote(self) -> None:
        self._active = {
            key: value for key, value in self._pending.items() if key != "phase"
        }
        self._last_source = self._active["source_id"]
        if not self._active.get("content_id"):
            source = next(
                (item for item in self._sources if item["id"] == self._last_source), {}
            )
            self._active["content_id"] = source.get("content_id", self._last_source)
        self._policy.remember(self._active["content_id"])
        self._pending = None
        self._store()

    def _release_superseded(self, proof: dict[str, Any]) -> bool:
        if proof.get("repeat_superseded") is not True:
            return False
        self._active = self._pending = None
        self._store()
        return True

    def _require_progress_ownership(self, proof: dict[str, Any]) -> None:
        if self._release_superseded(proof):
            error_message = "playback_changed"
            raise self.Error(error_message)
        if not proof["owned"]:
            self._cancel_attempt()
            if proof.get("active") is not True:
                # Absence is not proof that a delayed native Open was cancelled.
                error_message = "open_unconfirmed"
                raise self.Error(error_message)
            self._active = self._pending = None
            self._store()
            error_message = "playback_changed"
            raise self.Error(error_message)

    def _await_progress(
        self, proof: dict[str, Any], deadline: float, *, final: bool = False
    ) -> dict[str, Any] | None:
        now = time.monotonic()
        # Reserve time for fallback only while another candidate remains.
        progress_deadline = (
            deadline if final else min(deadline, now + max(3.0, (deadline - now) / 2))
        )
        while time.monotonic() < progress_deadline:
            self._require_progress_ownership(proof)
            self._check_cancelled()
            value = self._proof(proof)
            if (
                value["state"] == "playing"
                and value["progressing"]
                and self._matched is self._pending
            ):
                self._promote()
                with self._cancel_lock:
                    self._check_cancelled()
                    self._publish(value)
                self.start_monitor()
                return value
            if self._closing.wait(self._poll):
                error_message = "cancelled"
                raise self.Error(error_message)
            proof = self._owner.observe(deadline=progress_deadline)
        self._require_progress_ownership(proof)
        self._cancel_attempt()
        try:
            stopped = self._owner.stop(deadline=deadline + 8.0)
        except Exception as error:
            error_message = "stop_unconfirmed"
            raise self.Error(error_message) from error
        if self._release_superseded(stopped):
            error_message = "playback_changed"
            raise self.Error(error_message)
        if stopped["owned"] or stopped.get("stopped") is not True:
            error_message = "stop_unconfirmed"
            raise self.Error(error_message)
        self._fallback_repeat = stopped["repeat"]
        # This exact dispatched replacement is now confirmed stopped. A fallback
        # must guard that idle/repeat proof, not the file it already replaced.
        self._required_file = None
        self._active = self._pending = None
        self._store()
        return None

    def _has_remaining_candidate(
        self, candidates: list[dict[str, Any]], dispatched: set[str]
    ) -> bool:
        """Count further recordings while retaining aliases before dispatch."""
        return any(
            source["content_id"] not in dispatched
            and self._policy.eligible(
                source, cooldown=self._automatic_epoch is not None
            )
            for source in candidates
        )

    def _preparation_slot(
        self,
        candidates: list[dict[str, Any]],
        index: int,
        dispatched: set[str],
        deadline: float,
    ) -> tuple[dict[str, Any], float | None]:
        """Reserve a normal preparation allowance for an eligible local fallback."""
        source = candidates[index]
        if source["kind"] == "local":
            return source, None
        for local_index in range(index + 1, len(candidates)):
            local = candidates[local_index]
            if (
                local["kind"] != "local"
                or local["content_id"] in dispatched
                or not self._policy.eligible(
                    local, cooldown=self._automatic_epoch is not None
                )
            ):
                continue
            reserve = min(SOURCE_PREPARATION_TIMEOUT, self._timeout / 2)
            fallback_start = deadline - reserve
            if time.monotonic() < fallback_start:
                return source, fallback_start
            # Try the local source now without discarding untried online sources;
            # they can still succeed if this local file is missing or has changed.
            candidates.insert(index, candidates.pop(local_index))
            return local, None
        return source, None

    def _prepare_candidate(
        self,
        source: dict[str, Any],
        request: dict[str, Any],
        deadline: float,
        resolve_until: float | None,
        remaining: list[dict[str, Any]],
    ) -> tuple[dict[str, Any] | None, bool]:
        """Prepare one alias, preserving its queue position when intent changes."""
        try:
            self._prepare(source, request, deadline, resolve_until=resolve_until)
            return self._open_owned(deadline), False
        except SourceUnavailable as error:
            # A pause or seek may cancel the actual local digest or resolver.
            # That is not evidence that this recording failed.
            self._check_cancelled()
            resolution_timed_out = isinstance(error, SourceResolutionTimeoutError)
            self._cancel_attempt()
            if not any(
                item["content_id"] == source["content_id"] for item in remaining
            ):
                self._policy.consume(source["content_id"])
            return None, resolution_timed_out

    def _run_candidate_pass(
        self,
        candidates: list[dict[str, Any]],
        request: dict[str, Any],
        starting: dict[str, Any],
        deadline: float,
        attempts: _CandidateAttempts,
    ) -> tuple[dict[str, Any] | None, bool, bool]:
        """Try one finite candidate list within the original launch deadline."""
        resolution_timed_out = opened_source = False
        for index in range(len(candidates)):
            source = candidates[index]
            self._check_cancelled()
            if time.monotonic() >= deadline:
                break
            if source["content_id"] in attempts.dispatched or not self._policy.eligible(
                source, cooldown=self._automatic_epoch is not None
            ):
                continue
            source, resolve_until = self._preparation_slot(
                candidates, index, attempts.dispatched, deadline
            )
            attempts.attempted.add(source["content_id"])
            opened, timed_out = self._prepare_candidate(
                source, request, deadline, resolve_until, candidates[index + 1 :]
            )
            resolution_timed_out |= timed_out
            if opened is None:
                continue
            opened_source = True
            attempts.dispatched.add(source["content_id"])
            value = self._await_progress(
                opened,
                deadline,
                final=not self._has_remaining_candidate(
                    candidates[index + 1 :], attempts.dispatched
                ),
            )
            if value is not None:
                return value, resolution_timed_out, opened_source
            self._publish(starting)
        return None, resolution_timed_out, opened_source

    def _run_candidates(
        self,
        candidates: list[dict[str, Any]],
        request: dict[str, Any],
        starting: dict[str, Any],
        deadline: float,
    ) -> dict[str, Any]:
        resolution_timed_out = opened_source = False
        attempts = _CandidateAttempts()
        candidates = list(candidates)
        # One exhausted remainder may lead to one fresh full draw. Both passes
        # retain the original deadline and never retry attempted footage.
        for cycle_pass in range(2):
            value, timed_out, opened = self._run_candidate_pass(
                candidates,
                request,
                starting,
                deadline,
                attempts,
            )
            resolution_timed_out |= timed_out
            opened_source |= opened
            if value is not None:
                return value
            self._check_cancelled()
            if cycle_pass or time.monotonic() >= deadline:
                break
            candidates = self._cycle_candidates(
                new_cycle=False, excluded=attempts.attempted
            )
            if not candidates:
                break
        self._check_cancelled()
        error_message = (
            "source_resolution_timeout"
            if resolution_timed_out and not opened_source
            else "sources_unavailable"
        )
        raise self.Error(error_message)

    def _require_current_ownership(
        self, deadline: float, *, require_owned: bool, preserve_ended: bool
    ) -> None:
        """Capture the exact current file before an admitted replacement begins."""
        self._required_file = None
        if not preserve_ended:
            self._delivery_ended = None
        if not require_owned:
            return
        proof = self._owner.observe(deadline=deadline)
        if not proof["owned"] or not proof["file_matches"] or self._active is None:
            error_message = "not_playing"
            raise self.Error(error_message)
        self._required_file = {
            self._active.get("file_hash"),
            self._active.get("open_hash"),
        }

    def start(
        self,
        request_id: str | None = None,
        *,
        automatic: tuple[int, int, str | None] | None = None,
        require_owned: bool = False,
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

codex
The diff extracts existing logic into helpers. I’m checking whether that changes exception handling, alias order, timeout reporting, or retry behavior across the two passes, including comparison against the pre-change code.
exec
/bin/bash -lc "sed -n '160,520p' tests/kodi_fireplace/test_weighted_cycle.py; sed -n '1,180p' scripts/host/ha_kodi_fireplace_rotation.py; sed -n '1610,1780p' scripts/host/ha_kodi_fireplace_rotation.py; sed -n '396,455p' scripts/host/ha_host_ambient_media.py; rg -n 'def _check_cancelled|def _cancel_attempt|def start|with self._lock|self._lock.acquire|def consume|def eligible|class SourceResolutionTimeout' scripts/host/ha_kodi_fireplace_rotation.py scripts/host/ha_kodi_fireplace_policy.py; rg -n 'source_resolution_timeout|alias|cancel|fallback|deadline|preparation_slot' tests/kodi_fireplace/test_source_admission.py tests/kodi_fireplace/test_weighted_cycle.py tests/kodi_fireplace/test_rotation.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 0ms:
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
# Copyright (c) 2026 alex-mextner
"""Select fresh admitted sources around durable Kodi repeat ownership."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import logging
import os
import queue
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
FRESH_STATUS_TIMEOUT = 2.0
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

_ambient_spec = importlib.util.spec_from_file_location(
    "ha_host_ambient_media", Path(__file__).with_name("ha_host_ambient_media.py")
)
_ambient = importlib.util.module_from_spec(_ambient_spec)
_ambient_spec.loader.exec_module(_ambient)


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
    if (
        len({item["id"] for item in result}) != len(result)
        or len(result) < MINIMUM_CATALOG_SOURCES
    ):
        error_message = "invalid_catalog"
        raise ValueError(error_message)
    return result


class _CandidateAttempts:
    """Retain attempted and dispatched footage across the two launch passes."""

    def __init__(self) -> None:
        """Start with no footage prepared or dispatched for this request."""
        self.dispatched: set[str] = set()
        self.attempted: set[str] = set()


class SourceUnavailableError(Exception):
    """Preparation failed without sending a playback command."""


class SourceResolutionTimeoutError(SourceUnavailableError):
    """Preparation exhausted its allowance before any playback command."""


# Keep the public exception import used by existing callers.
SourceUnavailable = SourceUnavailableError


def _local_deadline(deadline: float, cancelled: threading.Event) -> None:
    if time.monotonic() >= deadline or cancelled.is_set():
        error_message = "asset_deadline"
        raise SourceUnavailable(error_message)


def _local_digest(stream: Any, deadline: float, cancelled: threading.Event) -> str:
    digest = hashlib.sha256()
    while True:
        _local_deadline(deadline, cancelled)
        chunk = stream.read(1024 * 1024)
        if not chunk:
            break
        digest.update(chunk)
    _local_deadline(deadline, cancelled)
    return digest.hexdigest()


def resolve_local(
    source: dict[str, Any],
    deadline: float,
    cancelled: threading.Event,
    *,
    cache: Any = None,
) -> dict[str, Any]:
    """Verify unchanged local bytes once, with cancellation and final path checks."""
    _local_deadline(deadline, cancelled)
    path = Path(source["path"])
    expected = source["sha256"]
    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, "rb") as stream:
            before = os.fstat(stream.fileno())
            if not stat.S_ISREG(before.st_mode):
                error_message = "asset_unavailable"
                raise SourceUnavailable(error_message)
            stamp = _policy.local_stamp(before)
            cached = cache is not None and cache.verified(path, expected, stamp)
            if not cached and _local_digest(stream, deadline, cancelled) != expected:
                error_message = "asset_unverified"
                raise SourceUnavailable(error_message)
            if _policy.local_stamp(os.fstat(stream.fileno())) != stamp:
                error_message = "asset_changed"
                raise SourceUnavailable(error_message)
        require_owned: bool = False,
        intent_id: str | None = None,
    ) -> dict[str, Any]:
        """Admit one explicit command and select a distinct progressing source."""
        request_id = uuid4().hex if request_id is None else request_id
        if not isinstance(request_id, str) or not REQUEST_ID.fullmatch(request_id):
            error_message = "invalid_request_id"
            raise self.Error(error_message)
        deadline = time.monotonic() + self._timeout
        # Only another admitted launch is busy. A bounded monitor/stop operation
        # may finish first; it must not randomly reject the next voice command.
        with self._cancel_lock:
            if automatic is not None and (
                automatic[0] != self._intent_seq
                or automatic[1] != self._manual_epoch
                or self._stop_requested
                or self._cancelled.is_set()
            ):
                error_message = "playback_changed"
                raise self.Error(error_message)
            if self._launch_admitted:
                error_message = "busy"
                raise self.Error(error_message)
            self._launch_admitted = True
            self._automatic_epoch = automatic[1] if automatic else None
            self._auto_idle_repeat = automatic[2] if automatic else None
            if automatic is None:
                self._session_recoveries = 0
            self._intent_seq += 1
            self._launch_sequence = self._intent_seq
            self._stopping_identity = self._confirmed_power_stop = None
            self._stop_requested = False
            self._power_fenced = False
            self._preparation_cancelled = False
            self._preparation_retired = False
            self._cancelled.clear()
        try:
            with self._lock:
                self._require_current_ownership(
                    deadline,
                    require_owned=require_owned,
                    preserve_ended=automatic is not None,
                )
                return self._start_request(
                    {
                        "request_id": request_id,
                        "intent_id": (intent_id or request_id)
                        if automatic is not None
                        else request_id,
                        "launch_started_at": utc(),
                    },
                    deadline,
                    new_cycle=automatic is None and not require_owned,
                )
        finally:
            with self._cancel_lock:
                self._launch_admitted = False
                self._automatic_epoch = None
                self._auto_idle_repeat = None
                self._required_file = None
                self._stopping_identity = None
            self._settle_power_shutdown()
            if self._active is not None:
                # A rejected replacement must not orphan the existing timer's
                # previous intent sequence while the same recording continues.
                self._schedule_watchdog(self._active)
            # A callback may arrive while launch owns the lock. Wake only after
            # admission closes so the real worker can settle the queued evidence.
            self._wake.set()
            self.start_monitor()

    def next(self, request_id: str | None = None) -> dict[str, Any]:
        """Replace only the fireplace that still owns the current native video."""
        return self.start(request_id, require_owned=True)

    def _start_request(
        self, request: dict[str, Any], deadline: float, *, new_cycle: bool
    ) -> dict[str, Any]:
        # Keep admitted errors inside correlated failure publication.
        try:
            if self._closing.is_set() or self._load_error:
                raise self.Error(self._load_error or "stopped")  # noqa: TRY301
            candidates = self._cycle_candidates(new_cycle=new_cycle)
            self._failed_request = False
            self._fallback_repeat = self._auto_idle_repeat
            self._launching, self._opening = True, False
            if not candidates:
                error_message = self._no_source_error()
                raise self.Error(error_message)  # noqa: TRY301
            starting = {**self._empty(), **request, "state": "starting"}
            self._publish(starting)
            self._pending = None
            self._store()
            return self._run_candidates(candidates, request, starting, deadline)
        except self.Error as error:
            self._failure(
                request,
                str(error),
                uncertain=str(error)
                in {
                    "open_unconfirmed",
                    "stop_unconfirmed",
                    "deadline",
                    "cancelled",
                    "playback_changed",
                },
            )
            raise
        except Exception as error:
            self._failure(request, "start_unconfirmed", uncertain=True)
            error_message = "start_unconfirmed"
            raise self.Error(error_message) from error
        finally:
            self._launching = self._opening = False

    def _recover_prepared(self) -> None:
        if self._pending is None or self._pending.get("phase") not in {
            "preparing",
            "prepared",
        }:
            return
        with self._cancel_lock:
            if not self._cancelled.is_set():
                previous_attempt = (
                    self._active.get("attempt_id") if self._active else None
                )
                self._write_generation(previous_attempt or str(uuid4()))
        self._pending = None
        self._store()

    def _observation_current(self, sequence: int) -> bool:
        return sequence == self._intent_seq and not self._launch_admitted

    def _observed_success(
        self, value: dict[str, Any], sequence: int
    ) -> dict[str, Any] | None:
        identity = self._matched
        if (
            not self._observation_current(sequence)
            or self._cancelled.is_set()
            or self._closing.is_set()
            or not value["owned"]
            or value["state"] != "playing"
            or not value["progressing"]
            or identity is None
            or not identity.get("attempt_id")
        ):
            return None
        if identity is not self._pending and (
            self._pending is not None or identity is not self._active
        ):
            return None
        if self._failed_request and self.status()["request_id"] != identity.get(
            "request_id"
        ):
            return None
        return identity

    def _recover_observed_success(
        self, proof: dict[str, Any], sequence: int
    ) -> dict[str, Any]:
        value = self._proof(proof)
        with self._cancel_lock:
            identity = self._observed_success(value, sequence)
            if identity is None:
                return proof
        if identity is self._active and not self._failed_request:
            generation = json.loads(self._generation.read_text())
            if generation.get("request_id") == identity["attempt_id"]:
                return proof
        previous = self._active, self._pending, self._last_source
def weighted_order(  # noqa: UP047 - keep standalone host Python compatibility
    items: Iterable[Item],
    shows: Mapping[str, int],
    *,
    identity: Callable[[Item], str],
    multipliers: Mapping[str, float] | None = None,
    draw: Callable[[], float] = _uniform,
) -> list[Item]:
    """
    Order distinct recordings by 1/(1+shows)^1.5 without replacement.

    Efraimidis-Spirakis keys are log(U) * (1+shows)^1.5, descending.
    Optional positive multipliers apply caller-owned preferences to the weight.
    The caller owns eligibility, counts, persistence and playback confirmation.
    """
    ranked, seen = [], set()
    for item in items:
        ident = identity(item)
        if not isinstance(ident, str) or not ident:
            message = "Invalid media identity"
            raise ValueError(message)
        if ident in seen:
            continue
        seen.add(ident)
        key = _weighted_key(ident, shows, multipliers, draw)
        ranked.append((key, item))
    ranked.sort(key=lambda row: row[0], reverse=True)
    return [item for _, item in ranked]


MAX_ORDER_ITEMS = 512


def order_request(payload: dict[str, Any]) -> dict[str, Any]:
    """Return a bounded pure permutation for the existing guinea HA script."""
    items = payload.get("items")
    if (
        set(payload) != {"items"}
        or not isinstance(items, list)
        or len(items) > MAX_ORDER_ITEMS
    ):
        message = "Invalid ambient order request"
        raise ValueError(message)
    counts = {}
    for row in items:
        if (
            not isinstance(row, dict)
            or set(row) != {"id", "n"}
            or not isinstance(row["id"], str)
            or VIDEO_ID.fullmatch(row["id"]) is None
            or type(row["n"]) is not int
            or not 0 <= row["n"] <= MAX_SHOWS
        ):
            message = "Invalid ambient order item"
            raise ValueError(message)
        counts[row["id"]] = max(counts.get(row["id"], 0), row["n"])
    rows = [{"id": ident, "n": count} for ident, count in counts.items()]
    return {
        "protocol": 1,
        "order": weighted_order(rows, counts, identity=lambda row: row["id"]),
scripts/host/ha_kodi_fireplace_policy.py:208:    def eligible(self, source: dict[str, Any], *, cooldown: bool = True) -> bool:
scripts/host/ha_kodi_fireplace_policy.py:229:    def consume(self, content: str) -> None:
scripts/host/ha_kodi_fireplace_rotation.py:129:class SourceResolutionTimeoutError(SourceUnavailableError):
scripts/host/ha_kodi_fireplace_rotation.py:635:    def _check_cancelled(self) -> None:
scripts/host/ha_kodi_fireplace_rotation.py:712:        if not self._lock.acquire(blocking=False):
scripts/host/ha_kodi_fireplace_rotation.py:755:    def _cancel_attempt(self) -> None:
scripts/host/ha_kodi_fireplace_rotation.py:1135:        if not self._lock.acquire(blocking=False):
scripts/host/ha_kodi_fireplace_rotation.py:1164:        if not self._lock.acquire(blocking=False):
scripts/host/ha_kodi_fireplace_rotation.py:1605:    def start(
scripts/host/ha_kodi_fireplace_rotation.py:1647:            with self._lock:
scripts/host/ha_kodi_fireplace_rotation.py:1897:            or not self._lock.acquire(blocking=False)
scripts/host/ha_kodi_fireplace_rotation.py:2007:        if self._confirmed_power_stop is None or not self._lock.acquire(blocking=False):
scripts/host/ha_kodi_fireplace_rotation.py:2050:        with self._lock:
tests/kodi_fireplace/test_rotation.py:37:    def rpc(self, method, params, deadline) -> Any:
tests/kodi_fireplace/test_rotation.py:209:        def resolve(source, _deadline) -> dict[str, Any]:
tests/kodi_fireplace/test_rotation.py:217:        proof = controller.start("fallback")
tests/kodi_fireplace/test_rotation.py:230:        def unavailable(_source, _deadline) -> None:
tests/kodi_fireplace/test_rotation.py:247:        def resolve(source, _deadline) -> dict[str, Any]:
tests/kodi_fireplace/test_rotation.py:286:        def uncertain(method, params, deadline) -> Any:
tests/kodi_fireplace/test_rotation.py:287:            result = original(method, params, deadline)
tests/kodi_fireplace/test_rotation.py:332:        def stalled_first(method, params, deadline) -> Any:
tests/kodi_fireplace/test_rotation.py:333:            result = original(method, params, deadline)
tests/kodi_fireplace/test_rotation.py:349:        proof = controller.start("stalled-fallback")
tests/kodi_fireplace/test_rotation.py:367:        def resolve(source, _deadline) -> dict[str, Any]:
tests/kodi_fireplace/test_rotation.py:439:        def crash_after_open(method, params, deadline) -> Any:
tests/kodi_fireplace/test_rotation.py:440:            result = original(method, params, deadline)
tests/kodi_fireplace/test_rotation.py:462:        def lost_stop(method, params, deadline) -> Any:
tests/kodi_fireplace/test_rotation.py:463:            result = original(method, params, deadline)
tests/kodi_fireplace/test_rotation.py:478:        def delayed(source, _deadline) -> dict[str, Any]:
tests/kodi_fireplace/test_rotation.py:492:        def native_title(method, params, deadline) -> Any:
tests/kodi_fireplace/test_rotation.py:493:            result = original(method, params, deadline)
tests/kodi_fireplace/test_rotation.py:513:        def unavailable(_source, _deadline) -> None:
tests/kodi_fireplace/test_rotation.py:539:        def lost_open(method, params, deadline) -> Any:
tests/kodi_fireplace/test_rotation.py:540:            result = original_rpc(method, params, deadline)
tests/kodi_fireplace/test_rotation.py:559:        def resolve(source, _deadline) -> dict[str, Any]:
tests/kodi_fireplace/test_rotation.py:570:                controller.start("cancel-me")
tests/kodi_fireplace/test_rotation.py:580:            self.assertTrue(controller._cancelled.wait(0.5))
tests/kodi_fireplace/test_rotation.py:589:        self.assertEqual(errors, ["cancelled"])
tests/kodi_fireplace/test_rotation.py:628:                controller._cancelled.wait(1), "Admitted launch erased the newer stop"
tests/kodi_fireplace/test_rotation.py:651:            controller._cancelled.wait(0.1)
tests/kodi_fireplace/test_rotation.py:659:        self.assertEqual(errors, ["cancelled"])
tests/kodi_fireplace/test_rotation.py:715:    def test_prepared_recovery_never_reverses_a_newer_cancellation(self) -> None:
tests/kodi_fireplace/test_rotation.py:721:        controller._cancelled.set()
tests/kodi_fireplace/test_rotation.py:722:        controller._cancel_attempt()
tests/kodi_fireplace/test_rotation.py:724:        cancellation = json.loads(generation.read_text())
tests/kodi_fireplace/test_rotation.py:726:        self.assertEqual(json.loads(generation.read_text()), cancellation)
tests/kodi_fireplace/test_rotation.py:752:        self.assertFalse(observed_generation["cancelled"])
tests/kodi_fireplace/test_rotation.py:775:        controller._cancelled.set()
tests/kodi_fireplace/test_source_admission.py:152:    def test_three_manual_commands_cycle_two_recordings_without_cache_alias_repeat(
tests/kodi_fireplace/test_source_admission.py:156:        alias = {**first, "id": "cache-alias"}
tests/kodi_fireplace/test_source_admission.py:158:        controller = self.make([first, alias, second])
tests/kodi_fireplace/test_source_admission.py:174:        alias = {**second, "id": "cached-second"}
tests/kodi_fireplace/test_source_admission.py:175:        sources = [first, second, alias]
tests/kodi_fireplace/test_weighted_cycle.py:104:    def test_local_alias_stays_first_inside_one_content_position(self) -> None:
tests/kodi_fireplace/test_weighted_cycle.py:112:        def resolve(source, _deadline) -> dict[str, Any]:
tests/kodi_fireplace/test_weighted_cycle.py:128:        def resolve(source, _deadline) -> dict[str, Any]:
tests/kodi_fireplace/test_weighted_cycle.py:135:        self.assertEqual(controller.start("fallback")["source_id"], "b")
tests/kodi_fireplace/test_weighted_cycle.py:148:        def reject(method, params, deadline) -> Any:
tests/kodi_fireplace/test_weighted_cycle.py:152:            return original(method, params, deadline)
tests/kodi_fireplace/test_weighted_cycle.py:235:        def pause_hash(stream, deadline, cancelled) -> str:
tests/kodi_fireplace/test_weighted_cycle.py:239:            return digest(stream, deadline, cancelled)

exec
/bin/bash -lc "sed -n '620,675p' scripts/host/ha_kodi_fireplace_rotation.py; sed -n '748,785p' scripts/host/ha_kodi_fireplace_rotation.py; sed -n '195,250p' scripts/host/ha_kodi_fireplace_policy.py; sed -n '1,65p' scripts/host/ha_host_ambient_media.py; sed -n '355,396p' scripts/host/ha_host_ambient_media.py; rg -n '"'^    def start|''^        return|''^            return'"' scripts/host/ha_kodi_fireplace.py | head -55; sed -n '1,130p' tests/kodi_fireplace/test_rotation.py; rg -n '_draw_cycle|_run_candidate_pass|_prepare_candidate|_run_candidates' scripts tests" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 0ms:
    def _asset_check(self) -> None:
        if (
            not self._target
            or not self._pending
            or file_hash(self._target["file"]) != self._pending["file_hash"]
        ):
            error_message = "selection_unverified"
            raise self.Error(error_message)
        stamp = self._target.get("local_stamp")
        if stamp is not None and not _policy.local_identity_matches(
            Path(self._target["file"]), stamp
        ):
            error_message = "asset_changed"
            raise self.Error(error_message)

    def _check_cancelled(self) -> None:
        if (
            self._closing.is_set()
            or self._cancelled.is_set()
            or (
                self._automatic_epoch is not None
                and self._automatic_epoch != self._manual_epoch
            )
        ):
            error_message = "cancelled"
            raise self.Error(error_message)

    def _write_generation(self, attempt_id: str) -> None:
        self._write_state(
            self._generation,
            {
                "request_id": attempt_id,
                "cancelled": self._stop_requested,
                "intent_seq": self._intent_seq,
                **(
                    {"preparation_cancelled": True}
                    if self._preparation_cancelled
                    else {}
                ),
            },
        )

    def _preparation_identity(self) -> str | None:
        if (
            self._cancelled.is_set()
            or self._opening
            or (self._pending and self._pending.get("phase") == "opening")
            or not (self._launch_admitted or self._pending)
        ):
            return None
        return f"{self._preparation_epoch}:{self._intent_seq}"

    def preparation_identity(self) -> str | None:
        """Read the current preparation independently of fireplace-only load errors."""
        with self._cancel_lock:
            return self._preparation_identity()
            return [dict(row) for row in self._delivery_snapshot]

    def _set_generation(self, attempt_id: str) -> None:
        with self._cancel_lock:
            self._check_cancelled()
            self._write_generation(attempt_id)

    def _cancel_attempt(self) -> None:
        with self._cancel_lock:
            self._write_generation(str(uuid4()))

    def _check_deadline(self, deadline: float) -> None:
        self._check_cancelled()
        if time.monotonic() >= deadline:
            error_message = "deadline"
            raise self.Error(error_message)

    def _reset_prepared_open(self) -> None:
        self._opening = False
        self._pending["phase"] = "prepared"
        self._store()

    def _check_listener_readiness(self, deadline: float) -> None:
        if self._before_open is not None:
            self._before_open(deadline, self._check_cancelled)
        self._check_deadline(deadline)

    def _before_repeat_migration(self, deadline: float) -> None:
        """Validate the listener before legacy Stop/SetRepeat can change playback."""
        self._check_listener_readiness(deadline)
        self._repeat_migration = True

    def _open_candidate(self, params: dict[str, Any], deadline: float) -> Any:
        self._check_cancelled()
        self._asset_check()
        if params != {"item": {"file": VIRTUAL_FILE}}:
            error_message = "invalid_open"
            raise self.Error(error_message)
        """Atomically retain both preferences and recording cooldowns."""
        self.writer(
            self.path,
            {
                "version": 1,
                "history": self.history,
                "preferences": self.preferences,
                "shows": self.shows,
                "last_counted_attempt": self.last_counted_attempt,
                "cycle": self.cycle,
            },
        )

    def eligible(self, source: dict[str, Any], *, cooldown: bool = True) -> bool:
        """Apply exclusion and, for automation, the recording cooldown."""
        content = source["content_id"]
        stamp = self.history.get(content)
        return self.preferences.get(content) != "exclude" and (
            not cooldown or stamp is None or self.clock() - stamp >= REPLAY_INTERVAL
        )

    def replace_cycle(self, contents: list[str]) -> None:
        """Persist one permutation before preparing any of its recordings."""
        if not self._valid_cycle(contents):
            error_message = "invalid_rotation_cycle"
            raise ValueError(error_message)
        previous = self.cycle
        self.cycle = list(contents)
        try:
            self.save()
        except Exception:
            self.cycle = previous
            raise

    def consume(self, content: str) -> None:
        """Advance past an unavailable recording without inventing a show."""
        if content in self.cycle:
            self.replace_cycle([item for item in self.cycle if item != content])

    def record_started(self, content: str, attempt: str) -> bool:
        """Count one native-confirmed generation with atomic crash deduplication."""
        if not CONTENT_ID.fullmatch(content) or not self._valid_attempt(attempt):
            error_message = "invalid_native_count"
            raise ValueError(error_message)
        if self.last_counted_attempt.get(content) == attempt:
            return False
        previous_count = self.shows.get(content)
        previous_attempt = self.last_counted_attempt.get(content)
        self.shows[content] = min(MAX_SHOWS, (previous_count or 0) + 1)
        self.last_counted_attempt[content] = attempt
        try:
            self.save()
        except Exception:
            for target, previous in (
                (self.shows, previous_count),
                (self.last_counted_attempt, previous_attempt),
# Copyright (C) 2026 alex-mextner
"""Shared household media ordering and discovery, with separate content profiles."""

from __future__ import annotations

import html
import json
import math
import random
import re
import urllib.parse
from collections import deque
from typing import TYPE_CHECKING, Any, NamedTuple, TypeVar

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Iterator, Mapping

VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
CHANNEL_ID = re.compile(r"UC[A-Za-z0-9_-]{22}")
GUINEA_MIN_SECONDS = 60
GUINEA_MAX_SECONDS = 40 * 60
GUINEA_MIN_WIDTH = 1920
GUINEA_TOPIC = re.compile(
    r"guinea\s*pig|cavy|cavies|морск\w*\s+свин|モルモット", re.IGNORECASE
)
GUINEA_BAD = re.compile(
    r"cat\s*tv|for cats|for dogs|to watch|music|jazz|lo-?fi|piano|sleep sounds|"
    r"\b360\b|\bvr\b|#?shorts|"
    r"\bai\b|how to|tips|care guide|guide|mistakes|facts|things you|review|"
    r"unboxing|diy|cage set ?up|"
    r"vet\b|sick|died|death|rip\b|vlog|q ?& ?a|storytime|reacts?|reaction|tier list|"
    r"hamster|rabbit|bunn|mouse|mice|bird|squirrel|turtle|live\s*cam|livestream",
    re.IGNORECASE,
)
NEGATIVE_AUDIO = re.compile(
    r"\bno\s+(music|talking|narration|voice|voices|ads|bgm)\b|без\s+(музыки|слов)",
    re.IGNORECASE,
)


GUINEA_TRUSTED_CHANNELS = {
    "Cavy Calm": "UCeatBLZ56lGmcBisvlIoWPw",
    "GuineaDad": "UCBnD6FWitIakVK8ID-QGT1A",
    "Animal ASMR": "UCOBZeasbz1kDUCSuQNUIcaw",
    "It's Pigs!": "UCVHZ6YNaSLE8fBiKMlIhPDA",
    "phoenixrisingharley": "UCtGPSSkGUMmC--gahwOUT3Q",
    "I C Cinnamon": "UCXX2GlzI3xPjp4dwtC1uTCw",
    "Yummy Celino": "UCc14t-crYpOSUoqJM8k9bLA",
}


class DiscoveryProfile(NamedTuple):
    """Keep source-specific requests and ranking separate from shared mechanics."""

    name: str
    queries: tuple[str, ...]
    channels: tuple[str, ...] = ()
    seeds: tuple[str, ...] = ()
    trusted_channel_ids: frozenset[str] = frozenset()
    four_k_search: bool = False
    maximum_additions: int = 6


GUINEA_PIGS = DiscoveryProfile(
    name="guinea-pigs",

Item = TypeVar("Item")
SHOWS_ALPHA = 1.5
MAX_SHOWS = 1_000_000_000


def _uniform() -> float:
    """Use the same nonzero uniform grid as the deployed HA template."""
    return random.randrange(1, 100000) / 100000  # noqa: S311 - media order only


def _weighted_key(
    ident: str,
    shows: Mapping[str, int],
    multipliers: Mapping[str, float] | None,
    draw: Callable[[], float],
) -> float:
    """Validate one recording's inputs in the original draw order."""
    count = shows.get(ident, 0)
    if type(count) is not int or not 0 <= count <= MAX_SHOWS:
        message = "Invalid media show count"
        raise ValueError(message)
    uniform = draw()
    if type(uniform) not in {int, float} or not 0 < uniform < 1:
        message = "Invalid media ordering draw"
        raise ValueError(message)
    multiplier = 1 if multipliers is None else multipliers.get(ident, 1)
    if (
        type(multiplier) not in {int, float}
        or not math.isfinite(multiplier)
        or multiplier <= 0
    ):
        message = "Invalid media preference multiplier"
        raise ValueError(message)
    key = math.log(uniform) * (1 + count) ** SHOWS_ALPHA / multiplier
    if not math.isfinite(key):
        message = "Unrepresentable media ordering weight"
        raise ValueError(message)
    return key


def weighted_order(  # noqa: UP047 - keep standalone host Python compatibility
168:        return {
178:        return (
190:        return self._rpc_callback(method, params, deadline)
210:            return None
222:        return item
256:            return {
283:        return {
319:        return dict(self._snapshot)
332:        return dict(self._snapshot)
337:            return False
341:        return now - self._idle_since < ABSENCE_GRACE_SECONDS
346:        return {**self._publish(current), "repeat_superseded": True}
355:            return self._publish(current)
356:        return self._repeat_superseded(current)
363:            return True
364:        return False
374:            return self._confirm_looping()
375:        return False
388:        return self._publish(latest)
394:            return self._publish(current)
397:            return self._publish(current, error="foreign_player_active")
401:            return self._release_observed_repeat(current)
406:            return self._publish(current)
408:            return self._publish(current)
413:            return self._publish(latest, error="foreign_player_active")
415:            return self._repeat_superseded(latest)
417:            return self._publish(latest)
426:            return self._publish(latest, error="foreign_player_active")
428:            return self._repeat_superseded(latest)
430:            return self._publish(latest)
431:        return self._restore_repeat(latest, prior, deadline)
439:        return min(end, deadline) if deadline is not None else end
476:            return snapshot
516:            return None, self._observe(deadline)
524:            return opened, self._observe(deadline)
528:        return (
544:            return None, proof
549:        return None, None
555:            return None, None
557:            return self._release_previous_repeat(deadline)
572:            return opened, proof
577:            return opened, proof
581:        return opened, None
586:            return previous["repeat"] if previous["repeat"] in MODES else "off"
589:            return "off"
641:            return proof
646:        return proof
668:    def start(
723:            return self._observe(self._bounded_deadline(deadline), grace=False)
770:    def start_monitor(self) -> None:
"""Durable fireplace selection and playback evidence regressions."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any, Self
from unittest.mock import Mock, patch
from uuid import UUID

from source_fixtures import reviewed

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "fireplace", ROOT / "scripts/host/ha_kodi_fireplace.py"
)
fireplace = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fireplace)


class Kodi:
    """Model kodi state and controlled responses for regression checks."""

    def __init__(self) -> None:
        self.file = None
        self.repeat = "off"
        self.speed = 0
        self.started = time.monotonic()
        self.calls = []

    def rpc(self, method, params, deadline) -> Any:
        self.calls.append((method, dict(params)))
        if method == "Player.GetActivePlayers":
            return (
                [{"playerid": 1, "type": "video", "playertype": "internal"}]
                if self.file
                else []
            )
        if method == "Player.GetItem":
            return {
                "item": {
                    "file": self.file,
                    "label": Path(self.file).name,
                    "title": Path(self.file).name,
                }
            }
        if method == "Player.GetProperties":
            elapsed = time.monotonic() - self.started
            return {
                "repeat": self.repeat,
                "speed": self.speed,
                "time": {
                    "hours": 0,
                    "minutes": 0,
                    "seconds": int(elapsed),
                    "milliseconds": int(elapsed % 1 * 1000),
                },
                "totaltime": {
                    "hours": 0,
                    "minutes": 10,
                    "seconds": 0,
                    "milliseconds": 0,
                },
            }
        if method == "Player.Open":
            self.file = params["item"]["file"]
            self.speed = 1
            self.started = time.monotonic()
            return "OK"
        if method == "Player.SetRepeat":
            self.repeat = params["repeat"]
            return "OK"
        if method == "Player.Stop":
            self.file = None
            self.speed = 0
            return "OK"
        raise AssertionError(method)


class FixtureBase(unittest.TestCase):
    """Exercise fixture base behavior with deterministic native fixtures."""

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.media = self.root / "one.webm"
        self.media.write_bytes(b"verified fireplace fixture")
        self.sha = hashlib.sha256(self.media.read_bytes()).hexdigest()
        self.kodi = Kodi()
        self.controllers = []

    def tearDown(self) -> None:
        for controller in self.controllers:
            controller.close()
        self.temp.cleanup()

    def controller(self) -> Any:
        controller = fireplace.FireplaceController(
            self.kodi.rpc,
            self.root / "owner.json",
            sources=[
                reviewed(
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
            operation_timeout=3,
            poll_interval=0.01,
        )
        self.controllers.append(controller)
        return controller


class RotationRegression(FixtureBase):
    """Exercise rotation regression behavior with deterministic native fixtures."""

    def test_a_second_success_cannot_reuse_the_only_source(self) -> None:
        controller = self.controller()
scripts/host/ha_kodi_fireplace_rotation.py:1079:    def _draw_cycle(self, contents: list[str]) -> list[str]:
scripts/host/ha_kodi_fireplace_rotation.py:1116:            remaining = self._draw_cycle(list(groups))
scripts/host/ha_kodi_fireplace_rotation.py:1480:    def _prepare_candidate(
scripts/host/ha_kodi_fireplace_rotation.py:1504:    def _run_candidate_pass(
scripts/host/ha_kodi_fireplace_rotation.py:1527:            opened, timed_out = self._prepare_candidate(
scripts/host/ha_kodi_fireplace_rotation.py:1547:    def _run_candidates(
scripts/host/ha_kodi_fireplace_rotation.py:1560:            value, timed_out, opened = self._run_candidate_pass(
scripts/host/ha_kodi_fireplace_rotation.py:1703:            return self._run_candidates(candidates, request, starting, deadline)

exec
/bin/bash -lc "python3 -B - <<'PY'
import ast, copy, importlib.util, random, subprocess, types
from pathlib import Path
from typing import Any
path = 'scripts/host/ha_kodi_fireplace_rotation.py'
old = subprocess.run(['git', 'show', ':' + path], check=True, text=True, capture_output=True).stdout
new = Path(path).read_text()
spec = importlib.util.spec_from_file_location('ambient_review', 'scripts/host/ha_host_ambient_media.py')
ambient = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ambient)
class Unavailable(Exception): pass
class ResolutionTimeout(Unavailable): pass
class LaunchError(Exception): pass
methods = {'_content_multiplier', '_draw_cycle', '_cycle_candidates', '_has_remaining_candidate', '_preparation_slot', '_prepare_candidate', '_run_candidate_pass', '_run_candidates'}
class Policy:
    def __init__(self, owner, cfg):
        self.owner=owner; self.cycle=list(cfg['cycle']); self.history=dict(cfg['history']); self.shows=dict(cfg['shows']); self.preferences=dict(cfg['preferences'])
    def eligible(self, source, *, cooldown=True):
        return source['eligible'] and self.preferences.get(source['content_id']) "'!= '"'exclude'
    def replace_cycle(self, contents):
        self.cycle=list(contents); self.owner.log.append(('cycle', tuple(contents)))
    def consume(self, content):
        self.owner.log.append(('consume', content)); self.cycle=[c for c in self.cycle if c "'!= content]
class Base:
    Error=LaunchError
    def __init__(self, cfg, clock):
        self.cfg=cfg; self.clock=clock; self.clock.now=cfg['"'now']; self.log=[]; self.cancelled=False
        self._sources=copy.deepcopy(cfg['sources']); self._policy=Policy(self, cfg)
        self._automatic_epoch=1 if cfg['automatic'] else None; self._timeout=10; self._shuffle=lambda rows: rows.reverse()
        self._draw=lambda: cfg['draw']; self.current=None
    def _candidates(self): return [s for s in self._sources if self._policy.eligible(s)]
    def _check_cancelled(self):
        if self.cancelled: raise LaunchError('cancelled')
    def _prepare(self, source, request, deadline, *, resolve_until):
        self.current=source; self.log.append(('prepare', source['id'], deadline, resolve_until)); self.clock.now += source['prepare_cost']
        if source['prepare'] == 'cancel': self.cancelled=True; raise Unavailable('cancelled')
        if source['prepare'] == 'unavailable': raise Unavailable('offline')
        if source['prepare'] == 'timeout': raise ResolutionTimeout('timeout')
        if source['prepare'] == 'fatal': raise LaunchError('invalid_target')
    def _open_owned(self, deadline):
        self.log.append(('open', self.current['id'], deadline)); self.clock.now += self.current['open_cost']
        if self.current['open'] == 'fatal': raise LaunchError('open_unconfirmed')
        if self.current['open'] == 'unavailable': raise Unavailable('offline')
        return {'owned': True, 'id': self.current['id']}
    def _cancel_attempt(self): self.log.append(('cancel_attempt',))
    def _await_progress(self, proof, deadline, *, final):
        self.log.append(('progress', proof['id'], deadline, final)); self.clock.now += self.current['progress_cost']
        if self.current['progress'] == 'fatal': raise LaunchError('stop_unconfirmed')
        if self.current['progress'] == 'cancel': self.cancelled=True; raise LaunchError('cancelled')
        return {'state':'playing','id':proof['id']} if self.current['progress'] == 'ok' else None
    def _publish(self, value): self.log.append(('publish', value))
def build(text):
    clock=types.SimpleNamespace(now=0); clock.monotonic=lambda: clock.now
    ns={'Any':Any,'SourceUnavailable':Unavailable,'SourceResolutionTimeoutError':ResolutionTimeout,'time':clock,'SOURCE_PREPARATION_TIMEOUT':45.,'_ambient':ambient,'_policy':types.SimpleNamespace(admitted=lambda s:True,user_selected=lambda s:s['selected'])}
    tree=ast.parse(text)
    selected=[]
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == '_CandidateAttempts': selected.append(node)
        if isinstance(node, ast.ClassDef) and node.name == 'RotatingFireplaceController':
            selected += [n for n in node.body if isinstance(n, ast.FunctionDef) and n.name in methods]
    module=ast.Module(body=[ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0)]+selected,type_ignores=[])
    exec(compile(ast.fix_missing_locations(module),path,'exec'),ns)
    return type('Controller',(Base,),{k:v for k,v in ns.items() if k in methods}),clock
Old,oc=build(old); New,nc=build(new)
rng=random.Random(271828)
scenarios=5000
for case in range(scenarios):
    sources=[{'id':str(i),'kind':rng.choice(['local','youtube']),'content_id':rng.choice(['a','b','c','d']),'eligible':rng.choice([True,True,True,False]),'selected':rng.choice([True,False]),'prepare':rng.choice(['ok','ok','unavailable','timeout','cancel','fatal']),'open':rng.choice(['ok','ok','ok','fatal','unavailable']),'progress':rng.choice(['ok','stalled','cancel','fatal']),'prepare_cost':rng.choice([0,1,6]),'open_cost':rng.choice([0,1]),'progress_cost':rng.choice([0,2,9])} for i in range(rng.randrange(9))]
    cfg={'sources':sources,'cycle':rng.sample(['a','b','c','d'],rng.randrange(5)),'now':rng.choice([0,4,5,9,10,11]),'automatic':rng.choice([True,False]),'history':{c:rng.randrange(100) for c in ['a','b']},'shows':{c:rng.randrange(20) for c in ['a','b','c','d']},'preferences':{'a':rng.choice(['favorite','normal','exclude'])},'draw':rng.choice([.001,.5,.999,0,1])}
    outputs=[]
    for cls,clock in [(Old,oc),(New,nc)]:
        obj=cls(cfg,clock)
        try:
            candidates=obj._cycle_candidates(new_cycle=case%2==0)
            result=('return',obj._run_candidates(candidates,{'request_id':'test'},{'state':'starting'},10.))
        except Exception as e: result=('raise',type(e).__name__,str(e))
        outputs.append((result,obj.log,obj._policy.cycle,clock.now))
    if outputs[0] "'!= outputs[1]:
        print('"'MISMATCH',case,cfg,outputs); raise SystemExit(1)
print(f'PASS: {scenarios} seeded differential scenarios; identical returns, exceptions, command/consume/publish logs, cycles, and elapsed clocks.')
print('Inputs included empty catalogs, repeated content aliases, ineligible sources, expired deadlines, local fallback reorder, preparation cancellation/unavailability/timeouts, failed opens, stalled progress, second-pass redraws, weighted ties, and invalid draws.')
PY" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 196ms:
PASS: 5000 seeded differential scenarios; identical returns, exceptions, command/consume/publish logs, cycles, and elapsed clocks.
Inputs included empty catalogs, repeated content aliases, ineligible sources, expired deadlines, local fallback reorder, preparation cancellation/unavailability/timeouts, failed opens, stalled progress, second-pass redraws, weighted ties, and invalid draws.

exec
/bin/bash -lc "sed -n '660,730p' scripts/host/ha_kodi_fireplace.py; sed -n '1253,1336p' scripts/host/ha_kodi_fireplace_rotation.py; cat /home/ultra/.codex/skills/task-completion-selfcheck/SKILL.md; git diff --numstat -- scripts/host/ha_kodi_fireplace_rotation.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 0ms:
            "error_class": type(error).__name__,
            "cause_class": type(error.__cause__).__name__ if error.__cause__ else None,
            "lease_phase": self._owner.get("phase") if self._owner else None,
            "elapsed_ms": round((now - self._startup_started) * 1000),
            "remaining_ms": round(max(0.0, deadline - now) * 1000),
        }
        print(json.dumps(value, sort_keys=True), file=sys.stderr, flush=True)  # noqa: T201

    def start(
        self, *, force_new: bool = False, deadline: float | None = None
    ) -> dict[str, Any]:
        """Open the requested source and confirm its owned repeat lease."""
        with self._lock:
            if self._closing.is_set():
                error_message = "stopped"
                raise FireplaceError(error_message)
            if self._load_error:
                error_message = "owner_unreadable"
                raise FireplaceError(error_message)
            self._startup_started = time.monotonic()
            startup_end = self._startup_started + self._startup_timeout
            deadline = (
                min(startup_end, deadline) if deadline is not None else startup_end
            )
            self._stop_requested = False
            self.replacement_idle_repeat = None
            self._idle_since = None
            self._starting = True
            self._last_rpc_method = None
            self._startup_phase = "asset_check"
            try:
                self._asset_check()
                self._startup_phase = "resume_owner"
                opened, proof = self._resume_owned(deadline, force_new=force_new)
                if proof is not None:
                    self.start_monitor()
                    return proof
                self._startup_phase = "prior_repeat_read"
                prior = self._prior_mode(deadline)
                current = (
                    opened if opened is not None else self._open_confirmed(deadline)
                )
                return self._arm_loop(current, prior, deadline)
            except FireplaceError as exc:
                self._startup_failure(exc, deadline)
                self._failed("start_unconfirmed")
                self.start_monitor()
                raise
            except Exception as exc:
                self._startup_failure(exc, deadline)
                self._failed("start_unconfirmed")
                self.start_monitor()
                error_message = "start_unconfirmed"
                raise FireplaceError(error_message) from exc
            finally:
                self._starting = False

    def settle_idle(self, *, deadline: float | None = None) -> dict[str, Any]:
        """Reconcile a native end without ever sending Player.Stop."""
        with self._lock:
            if self._closing.is_set():
                error_message = "stopped"
                raise FireplaceError(error_message)
            return self._observe(self._bounded_deadline(deadline), grace=False)

    def stop(self, *, deadline: float | None = None) -> dict[str, Any]:
        """Stop only the currently owned video while preserving newer user intent."""
        with self._lock:
            if self._closing.is_set():
                error_message = "stopped"
                raise FireplaceError(error_message)
    def _prepare(
        self,
        source: dict[str, Any],
        request: dict[str, Any],
        deadline: float,
        *,
        resolve_until: float | None = None,
    ) -> None:
        self._check_deadline(deadline)
        attempt_id = str(uuid4())
        # Recovery must know this is pre-Open before the generation changes.
        self._pending = {
            **request,
            "source_id": source["id"],
            "source_kind": source["kind"],
            "selection_basis": "user_selected"
            if _policy.user_selected(source)
            else "verified",
            "verification_status": _policy.assessment(source),
            "content_id": source["content_id"],
            "duration_seconds": source["duration_seconds"],
            "autoplay_armed": False,
            "native_start_pending": True,
            "automatic_recoveries": self._session_recoveries,
            "attempt_id": attempt_id,
            "phase": "preparing",
        }
        self._store()
        self._set_generation(attempt_id)
        resolve_deadline = min(
            deadline - min(3.0, self._timeout / 3),
            time.monotonic() + SOURCE_PREPARATION_TIMEOUT,
        )
        if resolve_until is not None:
            resolve_deadline = min(resolve_deadline, resolve_until)
        started = time.monotonic()
        self._preparation_diagnostic(
            "source_preparation_started", started, resolve_deadline
        )
        try:
            target = (
                self._resolver(source, resolve_deadline)
                if self._resolver
                else resolve_source(
                    source,
                    resolve_deadline,
                    attempt_id,
                    self._cancelled,
                    cache=self._local_cache,
                )
            )
        except SourceUnavailable as error:
            code = (
                "source_resolution_timeout"
                if isinstance(error, SourceResolutionTimeoutError)
                else "source_resolution_cancelled"
                if self._cancelled.is_set()
                else "source_unavailable"
            )
            self._preparation_diagnostic(
                "source_preparation_failed", started, resolve_deadline, error_code=code
            )
            raise
        self._check_deadline(deadline)
        if not isinstance(target, dict) or not isinstance(target.get("file"), str):
            error_message = "invalid_target"
            raise self.Error(error_message)
        self._preparation_diagnostic(
            "source_preparation_ready", started, resolve_deadline
        )
        self._target = target
        self._pending.update(
            file_hash=file_hash(target["file"]),
            open_hash=file_hash(target.get("open_file", target["file"])),
            title=target.get("title") or source.get("title"),
            phase="prepared",
        )
        self._store()
        self._progress = self._last_time = self._last_title = None
        self._opening = False

    def _open_owned(self, deadline: float) -> dict[str, Any]:
        self._check_deadline(deadline)
        try:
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
115	70	scripts/host/ha_kodi_fireplace_rotation.py

codex
No actionable correctness findings in the supplied diff.

Checked:

- **Alias fallback:** failed preparation preserves later aliases; dispatched content is skipped across both passes.
- **Cancellation during preparation:** `_check_cancelled()` raises before consuming the recording’s queue position.
- **Deadline exhaustion:** both passes retain the original deadline, including when local fallback reorders candidates.
- **Error reporting:** resolution timeouts and successful dispatches accumulate across passes, preserving the final error selection.
- **Weighted ordering:** history tie-breaking, favorite multipliers, and invalid-draw rejection remain unchanged.
- **Concurrent launches:** the existing launch admission guard and controller lock remain intact; attempt tracking is local to each request.

Executed **5,000 deterministic differential scenarios** against the pre-change and refactored methods with simulated dependencies. Returns, exceptions, operation logs, queue state, and simulated elapsed time matched in every case. These included empty candidates, duplicate aliases, cancellation, failed opens, stalled progress, and second-pass redraws.
tokens used
53,305

---

## Sol-consistency [consistency] [ok]

`/home/ultra/.local/bin/codex exec -s read-only -C /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206 --ephemeral -m gpt-6.1-sol -c model_reasoning_effort="high" -`

No actionable findings in the supplied diff.

Checked concrete failure modes:

- **Exhausted cycle with unavailable footage:** fallback refills the cycle while retaining attempted-content exclusions and the original deadline.
- **Resolver timeouts and local fallback:** moving a local candidate forward preserves untried online candidates; timeout reporting remains correct.
- **Pause/stop during preparation:** cancellation propagates before consuming the recording’s queue position or dispatching playback.
- **Duplicate dispatch and concurrent launches:** attempt tracking remains request-local and shared across both passes; existing launch admission and locking remain intact.
- **Weighted-order regression:** history ordering still occurs before weighted selection, preserving favorite and rarely-shown weighting.
- **Cross-file contract drift:** traced `_open_owned()` through the owner’s `start()` paths; successful calls return dictionaries, so the new `None` failure sentinel does not discard a valid result.

Validation: all **20 tests passed** across `test_weighted_cycle.py` and `test_preparation_budget.py`. No files edited.

stderr:
OpenAI Codex v0.163.0
--------
workdir: /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
model: gpt-6.1-sol
provider: openai
approval: on-request
sandbox: read-only
reasoning effort: high
reasoning summaries: none
session id: 01a24cda-fb5b-73a0-975e-7e8654e88425
--------
user
Review this uncommitted git diff for bugs, regressions, security issues, and missing tests. Before concluding the diff is fine, actively try to find a way it is WRONG: walk through concrete failure scenarios (edge cases, concurrent access, malformed or adversarial input, a caller/integration point you haven't traced) and genuinely attempt to break the change, rather than skimming it for obviously bad code. Only report 'no issues' after you have tried specific scenarios and failed to break it — a skim is not a review.

Every verdict must show that work, not just an opinion:
- A FINDING must cite file:line and describe a concrete failure scenario — the input or state that triggers it and what goes wrong.
- A CLEAN verdict (no findings) must explicitly state which specific failure modes you checked and why each is ruled out, e.g. 'checked: race condition on concurrent writes to X — none found, guarded by a lock at Y; checked: injection via the user-supplied Z — sanitized before use at W'. A bare 'looks good' or 'no issues found' with no such statement is not an acceptable answer.

Return only actionable findings (or the clean-verdict statement above). Do not edit files.

Additional focus selected for this diff:
- Focus specifically on CORRECTNESS: logic bugs, regressions, edge cases, null/undefined handling, async/await and race conditions, off-by-one errors, and incorrect control flow. Skip style and naming.

Focus specifically on CROSS-FILE CONSISTENCY: dead or dangling references, contract drift between caller and callee, mismatched signatures, and whole-repo coherence. Use the broad context to catch things a single-file view misses.

Use high reasoning effort.

```diff
diff --git a/scripts/host/ha_kodi_fireplace_rotation.py b/scripts/host/ha_kodi_fireplace_rotation.py
index 5247b22..3d38d20 100644
--- a/scripts/host/ha_kodi_fireplace_rotation.py
+++ b/scripts/host/ha_kodi_fireplace_rotation.py
@@ -113,6 +113,15 @@ def catalog(
     return result
 
 
+class _CandidateAttempts:
+    """Retain attempted and dispatched footage across the two launch passes."""
+
+    def __init__(self) -> None:
+        """Start with no footage prepared or dispatched for this request."""
+        self.dispatched: set[str] = set()
+        self.attempted: set[str] = set()
+
+
 class SourceUnavailableError(Exception):
     """Preparation failed without sending a playback command."""
 
@@ -1067,6 +1076,31 @@ class RotatingFireplaceController(_events.FireplaceEvents):
         favorite = self._policy.preferences.get(content, default) == "favorite"
         return 2.0 if favorite else 1.0
 
+    def _draw_cycle(self, contents: list[str]) -> list[str]:
+        """Draw the shared weighted order without reordering its result."""
+        rows = [{"content_id": content} for content in contents]
+        if self._shuffle is not None:
+            self._shuffle(rows)
+        # History only breaks exactly equal ES keys. Never sort the weighted
+        # result: doing so would erase the shared rarely-shown preference.
+        rows.sort(
+            key=lambda row: (
+                row["content_id"] in self._policy.history,
+                self._policy.history.get(row["content_id"], 0),
+            )
+        )
+        options = {"draw": self._draw} if self._draw is not None else {}
+        ranked = _ambient.weighted_order(
+            rows,
+            self._policy.shows,
+            identity=lambda row: row["content_id"],
+            multipliers={
+                content: self._content_multiplier(content) for content in contents
+            },
+            **options,
+        )
+        return [row["content_id"] for row in ranked]
+
     def _cycle_candidates(
         self, *, new_cycle: bool, excluded: set[str] | None = None
     ) -> list[dict[str, Any]]:
@@ -1079,28 +1113,7 @@ class RotatingFireplaceController(_events.FireplaceEvents):
             return []
         remaining = [content for content in self._policy.cycle if content in groups]
         if new_cycle or not remaining:
-            rows = [{"content_id": content} for content in groups]
-            if self._shuffle is not None:
-                self._shuffle(rows)
-            # History only breaks exactly equal ES keys. Never sort the weighted
-            # result: doing so would erase the shared rarely-shown preference.
-            rows.sort(
-                key=lambda row: (
-                    row["content_id"] in self._policy.history,
-                    self._policy.history.get(row["content_id"], 0),
-                )
-            )
-            options = {"draw": self._draw} if self._draw is not None else {}
-            ranked = _ambient.weighted_order(
-                rows,
-                self._policy.shows,
-                identity=lambda row: row["content_id"],
-                multipliers={
-                    content: self._content_multiplier(content) for content in groups
-                },
-                **options,
-            )
-            remaining = [row["content_id"] for row in ranked]
+            remaining = self._draw_cycle(list(groups))
         self._check_cancelled()
         if remaining != self._policy.cycle:
             self._policy.replace_cycle(remaining)
@@ -1464,6 +1477,73 @@ class RotatingFireplaceController(_events.FireplaceEvents):
             return local, None
         return source, None
 
+    def _prepare_candidate(
+        self,
+        source: dict[str, Any],
+        request: dict[str, Any],
+        deadline: float,
+        resolve_until: float | None,
+        remaining: list[dict[str, Any]],
+    ) -> tuple[dict[str, Any] | None, bool]:
+        """Prepare one alias, preserving its queue position when intent changes."""
+        try:
+            self._prepare(source, request, deadline, resolve_until=resolve_until)
+            return self._open_owned(deadline), False
+        except SourceUnavailable as error:
+            # A pause or seek may cancel the actual local digest or resolver.
+            # That is not evidence that this recording failed.
+            self._check_cancelled()
+            resolution_timed_out = isinstance(error, SourceResolutionTimeoutError)
+            self._cancel_attempt()
+            if not any(
+                item["content_id"] == source["content_id"] for item in remaining
+            ):
+                self._policy.consume(source["content_id"])
+            return None, resolution_timed_out
+
+    def _run_candidate_pass(
+        self,
+        candidates: list[dict[str, Any]],
+        request: dict[str, Any],
+        starting: dict[str, Any],
+        deadline: float,
+        attempts: _CandidateAttempts,
+    ) -> tuple[dict[str, Any] | None, bool, bool]:
+        """Try one finite candidate list within the original launch deadline."""
+        resolution_timed_out = opened_source = False
+        for index in range(len(candidates)):
+            source = candidates[index]
+            self._check_cancelled()
+            if time.monotonic() >= deadline:
+                break
+            if source["content_id"] in attempts.dispatched or not self._policy.eligible(
+                source, cooldown=self._automatic_epoch is not None
+            ):
+                continue
+            source, resolve_until = self._preparation_slot(
+                candidates, index, attempts.dispatched, deadline
+            )
+            attempts.attempted.add(source["content_id"])
+            opened, timed_out = self._prepare_candidate(
+                source, request, deadline, resolve_until, candidates[index + 1 :]
+            )
+            resolution_timed_out |= timed_out
+            if opened is None:
+                continue
+            opened_source = True
+            attempts.dispatched.add(source["content_id"])
+            value = self._await_progress(
+                opened,
+                deadline,
+                final=not self._has_remaining_candidate(
+                    candidates[index + 1 :], attempts.dispatched
+                ),
+            )
+            if value is not None:
+                return value, resolution_timed_out, opened_source
+            self._publish(starting)
+        return None, resolution_timed_out, opened_source
+
     def _run_candidates(
         self,
         candidates: list[dict[str, Any]],
@@ -1472,62 +1552,27 @@ class RotatingFireplaceController(_events.FireplaceEvents):
         deadline: float,
     ) -> dict[str, Any]:
         resolution_timed_out = opened_source = False
-        dispatched_content, attempted_content = set(), set()
+        attempts = _CandidateAttempts()
         candidates = list(candidates)
         # One exhausted remainder may lead to one fresh full draw. Both passes
         # retain the original deadline and never retry attempted footage.
         for cycle_pass in range(2):
-            for index in range(len(candidates)):
-                source = candidates[index]
-                self._check_cancelled()
-                if time.monotonic() >= deadline:
-                    break
-                if source[
-                    "content_id"
-                ] in dispatched_content or not self._policy.eligible(
-                    source, cooldown=self._automatic_epoch is not None
-                ):
-                    continue
-                source, resolve_until = self._preparation_slot(
-                    candidates, index, dispatched_content, deadline
-                )
-                attempted_content.add(source["content_id"])
-                try:
-                    self._prepare(
-                        source, request, deadline, resolve_until=resolve_until
-                    )
-                    opened = self._open_owned(deadline)
-                except SourceUnavailable as error:
-                    # A pause or seek may cancel the actual local digest or
-                    # resolver. That is not evidence that this recording failed.
-                    self._check_cancelled()
-                    resolution_timed_out |= isinstance(
-                        error, SourceResolutionTimeoutError
-                    )
-                    self._cancel_attempt()
-                    if not any(
-                        item["content_id"] == source["content_id"]
-                        for item in candidates[index + 1 :]
-                    ):
-                        self._policy.consume(source["content_id"])
-                    continue
-                opened_source = True
-                dispatched_content.add(source["content_id"])
-                value = self._await_progress(
-                    opened,
-                    deadline,
-                    final=not self._has_remaining_candidate(
-                        candidates[index + 1 :], dispatched_content
-                    ),
-                )
-                if value is not None:
-                    return value
-                self._publish(starting)
+            value, timed_out, opened = self._run_candidate_pass(
+                candidates,
+                request,
+                starting,
+                deadline,
+                attempts,
+            )
+            resolution_timed_out |= timed_out
+            opened_source |= opened
+            if value is not None:
+                return value
             self._check_cancelled()
             if cycle_pass or time.monotonic() >= deadline:
                 break
             candidates = self._cycle_candidates(
-                new_cycle=False, excluded=attempted_content
+                new_cycle=False, excluded=attempts.attempted
             )
             if not candidates:
                 break

```
warning: Codex could not find bubblewrap on PATH. Install bubblewrap with your OS package manager. See the sandbox prerequisites: https://developers.openai.com/codex/concepts/sandboxing#prerequisites. Codex will use the bundled bubblewrap in the meantime.
2026-12-06T19:35:50.475460Z ERROR rmcp::transport::worker: worker quit with fatal: Transport channel closed, when AuthRequired(AuthRequiredError { www_authenticate_header: "Bearer realm=\"OAuth\", resource_metadata=\"https://mcp.notion.com/.well-known/oauth-protected-resource/mcp\", scope=\"default\"" })
2026-12-06T19:35:50.623062Z ERROR rmcp::transport::worker: worker quit with fatal: Transport channel closed, when AuthRequired(AuthRequiredError { www_authenticate_header: "Bearer error=\"invalid_token\", error_description=\"No authorization provided\", resource_metadata=\"https://mcp.neon.tech/.well-known/oauth-protected-resource/mcp\"" })
codex
I’ll trace the refactor through candidate selection, playback, and cancellation, then check concrete failure cases against the existing tests.
exec
/bin/bash -lc 'pwd; git status --short; git diff --stat; cat /home/ultra/.codex/skills/adversarial-verification/SKILL.md /home/ultra/.codex/skills/delegate-work-to-subagents/SKILL.md /home/ultra/.codex/skills/gan-critic-loop/SKILL.md /home/ultra/.agents/skills/review/SKILL.md' in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 0ms:
/home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
M  .github/workflows/discover-fireplace-media.yml
M  .github/workflows/kodi-phone-artifact.yml
A  docs/ambient-media-selection.md
M  docs/fireplace-discovery.md
M  docs/living-room-fireplace.md
A  packages/ambient_media.yaml
M  packages/living_room_fireplace.yaml
M  scripts/ci/discover_fireplace_media.py
M  scripts/ci/phone_runtime_artifact.py
A  scripts/ha/morskie_svinki_na_proektore.json
A  scripts/host/guinea_pig_discover.py
M  scripts/host/ha-host-actions.py
A  scripts/host/ha_host_ambient_media.py
M  scripts/host/ha_host_bundle.py
M  scripts/host/ha_host_fireplace.py
M  scripts/host/ha_host_http.py
M  scripts/host/ha_kodi_fireplace_events.py
M  scripts/host/ha_kodi_fireplace_policy.py
MM scripts/host/ha_kodi_fireplace_rotation.py
M  tests/ekf_appliances/test_host_publication_contract.py
A  tests/fireplace_media/fixtures/guinea-pig-playback-before.json
M  tests/fireplace_media/test_discover_fireplace_media.py
A  tests/fireplace_media/test_shared_discovery.py
A  tests/kodi_fireplace/test_ambient_order.py
A  tests/kodi_fireplace/test_fresh_status.py
M  tests/kodi_fireplace/test_phone_native_boundaries.py
M  tests/kodi_fireplace/test_user_selected_catalog.py
A  tests/kodi_fireplace/test_weighted_cycle.py
A  tests/kodi_fireplace_ha/test_fresh_status_rest.py
A  tests/kodi_fireplace_ha/test_guinea_pig_playback.py
 scripts/host/ha_kodi_fireplace_rotation.py | 185 ++++++++++++++++++-----------
 1 file changed, 115 insertions(+), 70 deletions(-)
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
name: gan-critic-loop
description: Use when an agent generates work and then judges its own quality — code review, output verification, "is this good enough". The generator and the critic must be separate agents/models; self-evaluation is biased and passes its own mistakes.
---

# Separate the worker from the critic

A model evaluating its own output is grading its own homework. It shares the same
blind spots that produced the work, so it systematically misses the same mistakes and
rates its output higher than an independent judge would. To get an honest verdict, the
critic must be a *different* agent — ideally a different model.

## Rule

- The agent that **produces** the work and the agent that **judges** it are
  distinct. Don't ask one model "is your answer correct?" and trust the yes.
- For meaningful checks, use a *different model* as the critic — different training,
  different blind spots, so it catches what the generator can't see in itself.
- For high-stakes calls, use **several** critics and look at where they agree and
  disagree (a quorum), rather than trusting any single verdict.
- Treat the critic's feedback as peer review, not gospel: verify its claims, push
  back on the ones that are wrong. (See `requesting-code-review` /
  `receiving-code-review` if available.)

## Where this applies

- **Code review before merge** — a separate review model on the diff, not the author
  re-reading their own work. See the `review` CLI and `pre-commit-gate`.
- **Visual verification** — a vision model judging a render the generator produced.
  See `visual-proof-cycle`.
- **Brainstorming / design** — rotating expert personas critiquing each other beats
  one model arguing with itself.

## Why

The whole value of review is an outside perspective. Self-review keeps the
perspective inside, where the bug already hid. Separating worker and critic is the
cheapest way to import a perspective the generator structurally cannot have.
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

codex
I’m applying the adversarial-verification and delegation skills for this review. I’ll compare behavior before and after the extraction, with a separate agent checking cross-file contracts.
2026-12-06T19:36:11.909460Z ERROR codex_core::tools::router: error=collab spawn failed: Fatal error: failed to load model context for thread 01a24cda-fb5b-73a0-975e-7e8654e88425: invalid thread-store request: no rollout found for thread id 01a24cda-fb5b-73a0-975e-7e8654e88425
exec
/bin/bash -lc "git diff -- scripts/host/ha_kodi_fireplace_rotation.py; rg -n '_prepare_candidate|_run_candidate_pass|_run_candidates|_draw_cycle|_cycle_candidates|_preparation_slot|_has_remaining_candidate|SourceUnavailable' scripts/host tests/kodi_fireplace; sed -n '1000,1180p' scripts/host/ha_kodi_fireplace_rotation.py; sed -n '1330,1640p' scripts/host/ha_kodi_fireplace_rotation.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 0ms:
diff --git a/scripts/host/ha_kodi_fireplace_rotation.py b/scripts/host/ha_kodi_fireplace_rotation.py
index 5247b22..3d38d20 100644
--- a/scripts/host/ha_kodi_fireplace_rotation.py
+++ b/scripts/host/ha_kodi_fireplace_rotation.py
@@ -113,6 +113,15 @@ def catalog(
     return result
 
 
+class _CandidateAttempts:
+    """Retain attempted and dispatched footage across the two launch passes."""
+
+    def __init__(self) -> None:
+        """Start with no footage prepared or dispatched for this request."""
+        self.dispatched: set[str] = set()
+        self.attempted: set[str] = set()
+
+
 class SourceUnavailableError(Exception):
     """Preparation failed without sending a playback command."""
 
@@ -1067,6 +1076,31 @@ class RotatingFireplaceController(_events.FireplaceEvents):
         favorite = self._policy.preferences.get(content, default) == "favorite"
         return 2.0 if favorite else 1.0
 
+    def _draw_cycle(self, contents: list[str]) -> list[str]:
+        """Draw the shared weighted order without reordering its result."""
+        rows = [{"content_id": content} for content in contents]
+        if self._shuffle is not None:
+            self._shuffle(rows)
+        # History only breaks exactly equal ES keys. Never sort the weighted
+        # result: doing so would erase the shared rarely-shown preference.
+        rows.sort(
+            key=lambda row: (
+                row["content_id"] in self._policy.history,
+                self._policy.history.get(row["content_id"], 0),
+            )
+        )
+        options = {"draw": self._draw} if self._draw is not None else {}
+        ranked = _ambient.weighted_order(
+            rows,
+            self._policy.shows,
+            identity=lambda row: row["content_id"],
+            multipliers={
+                content: self._content_multiplier(content) for content in contents
+            },
+            **options,
+        )
+        return [row["content_id"] for row in ranked]
+
     def _cycle_candidates(
         self, *, new_cycle: bool, excluded: set[str] | None = None
     ) -> list[dict[str, Any]]:
@@ -1079,28 +1113,7 @@ class RotatingFireplaceController(_events.FireplaceEvents):
             return []
         remaining = [content for content in self._policy.cycle if content in groups]
         if new_cycle or not remaining:
-            rows = [{"content_id": content} for content in groups]
-            if self._shuffle is not None:
-                self._shuffle(rows)
-            # History only breaks exactly equal ES keys. Never sort the weighted
-            # result: doing so would erase the shared rarely-shown preference.
-            rows.sort(
-                key=lambda row: (
-                    row["content_id"] in self._policy.history,
-                    self._policy.history.get(row["content_id"], 0),
-                )
-            )
-            options = {"draw": self._draw} if self._draw is not None else {}
-            ranked = _ambient.weighted_order(
-                rows,
-                self._policy.shows,
-                identity=lambda row: row["content_id"],
-                multipliers={
-                    content: self._content_multiplier(content) for content in groups
-                },
-                **options,
-            )
-            remaining = [row["content_id"] for row in ranked]
+            remaining = self._draw_cycle(list(groups))
         self._check_cancelled()
         if remaining != self._policy.cycle:
             self._policy.replace_cycle(remaining)
@@ -1464,6 +1477,73 @@ class RotatingFireplaceController(_events.FireplaceEvents):
             return local, None
         return source, None
 
+    def _prepare_candidate(
+        self,
+        source: dict[str, Any],
+        request: dict[str, Any],
+        deadline: float,
+        resolve_until: float | None,
+        remaining: list[dict[str, Any]],
+    ) -> tuple[dict[str, Any] | None, bool]:
+        """Prepare one alias, preserving its queue position when intent changes."""
+        try:
+            self._prepare(source, request, deadline, resolve_until=resolve_until)
+            return self._open_owned(deadline), False
+        except SourceUnavailable as error:
+            # A pause or seek may cancel the actual local digest or resolver.
+            # That is not evidence that this recording failed.
+            self._check_cancelled()
+            resolution_timed_out = isinstance(error, SourceResolutionTimeoutError)
+            self._cancel_attempt()
+            if not any(
+                item["content_id"] == source["content_id"] for item in remaining
+            ):
+                self._policy.consume(source["content_id"])
+            return None, resolution_timed_out
+
+    def _run_candidate_pass(
+        self,
+        candidates: list[dict[str, Any]],
+        request: dict[str, Any],
+        starting: dict[str, Any],
+        deadline: float,
+        attempts: _CandidateAttempts,
+    ) -> tuple[dict[str, Any] | None, bool, bool]:
+        """Try one finite candidate list within the original launch deadline."""
+        resolution_timed_out = opened_source = False
+        for index in range(len(candidates)):
+            source = candidates[index]
+            self._check_cancelled()
+            if time.monotonic() >= deadline:
+                break
+            if source["content_id"] in attempts.dispatched or not self._policy.eligible(
+                source, cooldown=self._automatic_epoch is not None
+            ):
+                continue
+            source, resolve_until = self._preparation_slot(
+                candidates, index, attempts.dispatched, deadline
+            )
+            attempts.attempted.add(source["content_id"])
+            opened, timed_out = self._prepare_candidate(
+                source, request, deadline, resolve_until, candidates[index + 1 :]
+            )
+            resolution_timed_out |= timed_out
+            if opened is None:
+                continue
+            opened_source = True
+            attempts.dispatched.add(source["content_id"])
+            value = self._await_progress(
+                opened,
+                deadline,
+                final=not self._has_remaining_candidate(
+                    candidates[index + 1 :], attempts.dispatched
+                ),
+            )
+            if value is not None:
+                return value, resolution_timed_out, opened_source
+            self._publish(starting)
+        return None, resolution_timed_out, opened_source
+
     def _run_candidates(
         self,
         candidates: list[dict[str, Any]],
@@ -1472,62 +1552,27 @@ class RotatingFireplaceController(_events.FireplaceEvents):
         deadline: float,
     ) -> dict[str, Any]:
         resolution_timed_out = opened_source = False
-        dispatched_content, attempted_content = set(), set()
+        attempts = _CandidateAttempts()
         candidates = list(candidates)
         # One exhausted remainder may lead to one fresh full draw. Both passes
         # retain the original deadline and never retry attempted footage.
         for cycle_pass in range(2):
-            for index in range(len(candidates)):
-                source = candidates[index]
-                self._check_cancelled()
-                if time.monotonic() >= deadline:
-                    break
-                if source[
-                    "content_id"
-                ] in dispatched_content or not self._policy.eligible(
-                    source, cooldown=self._automatic_epoch is not None
-                ):
-                    continue
-                source, resolve_until = self._preparation_slot(
-                    candidates, index, dispatched_content, deadline
-                )
-                attempted_content.add(source["content_id"])
-                try:
-                    self._prepare(
-                        source, request, deadline, resolve_until=resolve_until
-                    )
-                    opened = self._open_owned(deadline)
-                except SourceUnavailable as error:
-                    # A pause or seek may cancel the actual local digest or
-                    # resolver. That is not evidence that this recording failed.
-                    self._check_cancelled()
-                    resolution_timed_out |= isinstance(
-                        error, SourceResolutionTimeoutError
-                    )
-                    self._cancel_attempt()
-                    if not any(
-                        item["content_id"] == source["content_id"]
-                        for item in candidates[index + 1 :]
-                    ):
-                        self._policy.consume(source["content_id"])
-                    continue
-                opened_source = True
-                dispatched_content.add(source["content_id"])
-                value = self._await_progress(
-                    opened,
-                    deadline,
-                    final=not self._has_remaining_candidate(
-                        candidates[index + 1 :], dispatched_content
-                    ),
-                )
-                if value is not None:
-                    return value
-                self._publish(starting)
+            value, timed_out, opened = self._run_candidate_pass(
+                candidates,
+                request,
+                starting,
+                deadline,
+                attempts,
+            )
+            resolution_timed_out |= timed_out
+            opened_source |= opened
+            if value is not None:
+                return value
             self._check_cancelled()
             if cycle_pass or time.monotonic() >= deadline:
                 break
             candidates = self._cycle_candidates(
-                new_cycle=False, excluded=attempted_content
+                new_cycle=False, excluded=attempts.attempted
             )
             if not candidates:
                 break
tests/kodi_fireplace/test_weighted_cycle.py:131:                raise rotation.SourceUnavailable(message)
tests/kodi_fireplace/test_resolver_process.py:44:            self.assertRaisesRegex(rotation.SourceUnavailable, "youtube_unavailable"),
tests/kodi_fireplace/test_resolver_process.py:58:                rotation.SourceUnavailable, "resolver_cleanup_unconfirmed"
tests/kodi_fireplace/test_resolver_process.py:94:                except rotation.SourceUnavailable as error:
tests/kodi_fireplace/test_rotation.py:213:                raise fireplace.SourceUnavailable(error_message)
tests/kodi_fireplace/test_rotation.py:232:            raise fireplace.SourceUnavailable(error_message)
tests/kodi_fireplace/test_rotation.py:251:                raise fireplace.SourceUnavailable(error_message)
tests/kodi_fireplace/test_rotation.py:375:                raise fireplace.SourceUnavailable(error_message)
tests/kodi_fireplace/test_rotation.py:515:            raise fireplace.SourceUnavailable(error_message)
tests/kodi_fireplace/test_rotation.py:563:                raise fireplace.SourceUnavailable(error_message)
scripts/host/ha_kodi_fireplace_rotation.py:125:class SourceUnavailableError(Exception):
scripts/host/ha_kodi_fireplace_rotation.py:129:class SourceResolutionTimeoutError(SourceUnavailableError):
scripts/host/ha_kodi_fireplace_rotation.py:134:SourceUnavailable = SourceUnavailableError
scripts/host/ha_kodi_fireplace_rotation.py:140:        raise SourceUnavailable(error_message)
scripts/host/ha_kodi_fireplace_rotation.py:172:                raise SourceUnavailable(error_message)
scripts/host/ha_kodi_fireplace_rotation.py:177:                raise SourceUnavailable(error_message)
scripts/host/ha_kodi_fireplace_rotation.py:180:                raise SourceUnavailable(error_message)
scripts/host/ha_kodi_fireplace_rotation.py:183:            raise SourceUnavailable(error_message)
scripts/host/ha_kodi_fireplace_rotation.py:186:        raise SourceUnavailable(error_message) from error
scripts/host/ha_kodi_fireplace_rotation.py:202:            raise SourceUnavailable(error_message)
scripts/host/ha_kodi_fireplace_rotation.py:213:                raise SourceUnavailable(error_message)
scripts/host/ha_kodi_fireplace_rotation.py:225:        raise SourceUnavailable(error_message) from error
scripts/host/ha_kodi_fireplace_rotation.py:272:            raise SourceUnavailable(error_message)
scripts/host/ha_kodi_fireplace_rotation.py:275:        raise SourceUnavailable(error_message) from error
scripts/host/ha_kodi_fireplace_rotation.py:284:                raise SourceUnavailable(error_message) from error
scripts/host/ha_kodi_fireplace_rotation.py:1079:    def _draw_cycle(self, contents: list[str]) -> list[str]:
scripts/host/ha_kodi_fireplace_rotation.py:1104:    def _cycle_candidates(
scripts/host/ha_kodi_fireplace_rotation.py:1116:            remaining = self._draw_cycle(list(groups))
scripts/host/ha_kodi_fireplace_rotation.py:1304:        except SourceUnavailable as error:
scripts/host/ha_kodi_fireplace_rotation.py:1437:    def _has_remaining_candidate(
scripts/host/ha_kodi_fireplace_rotation.py:1449:    def _preparation_slot(
scripts/host/ha_kodi_fireplace_rotation.py:1480:    def _prepare_candidate(
scripts/host/ha_kodi_fireplace_rotation.py:1492:        except SourceUnavailable as error:
scripts/host/ha_kodi_fireplace_rotation.py:1504:    def _run_candidate_pass(
scripts/host/ha_kodi_fireplace_rotation.py:1523:            source, resolve_until = self._preparation_slot(
scripts/host/ha_kodi_fireplace_rotation.py:1527:            opened, timed_out = self._prepare_candidate(
scripts/host/ha_kodi_fireplace_rotation.py:1538:                final=not self._has_remaining_candidate(
scripts/host/ha_kodi_fireplace_rotation.py:1547:    def _run_candidates(
scripts/host/ha_kodi_fireplace_rotation.py:1560:            value, timed_out, opened = self._run_candidate_pass(
scripts/host/ha_kodi_fireplace_rotation.py:1574:            candidates = self._cycle_candidates(
scripts/host/ha_kodi_fireplace_rotation.py:1692:            candidates = self._cycle_candidates(new_cycle=new_cycle)
scripts/host/ha_kodi_fireplace_rotation.py:1703:            return self._run_candidates(candidates, request, starting, deadline)
scripts/host/ha_kodi_fireplace.py:819:SourceUnavailable = _rotation.SourceUnavailable
tests/kodi_fireplace/test_review_closeout.py:135:            raise fixtures.fireplace.SourceUnavailable(message)
tests/kodi_fireplace/test_review_closeout.py:225:                raise fixtures.fireplace.SourceUnavailable(message)
tests/kodi_fireplace/test_preparation_budget.py:168:        except fixtures.fireplace.SourceUnavailable as error:
tests/kodi_fireplace/test_late_fireplace_promotion.py:232:            raise fixtures.fireplace.SourceUnavailable(message)
tests/kodi_fireplace/test_local_asset_attestation.py:190:        with self.assertRaises(rotation.SourceUnavailable):
                else "unknown"
            )
            if proof["file_matches"]:
                value["title"] = self._last_title or identity.get("title")
        value["progressing"] = self._progressing(proof)
        if value["state"] == "playing" and not value["progressing"]:
            value.update(state="recovering", error="progress_unconfirmed")
        return value

    def _refresh_catalog(self) -> None:
        if self._catalog_loader is not None:
            try:
                sources = self._catalog_loader()
            except (OSError, ValueError, TypeError, AttributeError) as error:
                error_message = "catalog_unavailable"
                raise self.Error(error_message) from error
            self._sources = sources
            self._ids.update(source["id"] for source in sources)

    def _approved_sources(self) -> list[dict[str, Any]]:
        self._refresh_catalog()
        return [source for source in self._sources if _policy.admitted(source)]

    def _candidates(self, *, automatic: bool | None = None) -> list[dict[str, Any]]:
        if automatic is None:
            automatic = self._automatic_epoch is not None
        approved = self._approved_sources()
        excluded = {
            value.get("content_id", value["source_id"])
            for value in (self._active, self._pending)
            if value is not None
        }
        # Manual commands may cycle the recordings, but an alternate upload or
        # cache alias must never turn the last recording into apparent variety.
        last_content = self._last_recording_content()
        if last_content is not None:
            stamp = self._policy.history.get(last_content)
            if stamp is None or self._policy.clock() - stamp < _policy.REPLAY_INTERVAL:
                excluded.add(last_content)
        eligible = [
            source
            for source in approved
            if source["content_id"] not in excluded
            and self._policy.eligible(source, cooldown=automatic)
        ]
        if not automatic:
            eligible = self._prefer_other_recording(eligible, last_content)
        return eligible

    def _last_recording_content(self) -> str | None:
        """Map the durable previous source to its shared footage identity."""
        previous = next(
            (item for item in self._sources if item["id"] == self._last_source), None
        )
        return previous.get("content_id", previous["id"]) if previous else None

    @staticmethod
    def _prefer_other_recording(
        eligible: list[dict[str, Any]], last_content: str | None
    ) -> list[dict[str, Any]]:
        """Keep manual footage distinct even after a long quiet gap."""
        # Choose an available alternative before applying favorite weighting.
        alternatives = [
            source for source in eligible if source["content_id"] != last_content
        ]
        return alternatives or eligible

    def _content_multiplier(self, content: str) -> float:
        """Apply an explicit preference to the recording and all local aliases."""
        selected = any(
            _policy.admitted(source)
            and source["content_id"] == content
            and _policy.user_selected(source)
            for source in self._sources
        )
        default = "favorite" if selected else "normal"
        favorite = self._policy.preferences.get(content, default) == "favorite"
        return 2.0 if favorite else 1.0

    def _draw_cycle(self, contents: list[str]) -> list[str]:
        """Draw the shared weighted order without reordering its result."""
        rows = [{"content_id": content} for content in contents]
        if self._shuffle is not None:
            self._shuffle(rows)
        # History only breaks exactly equal ES keys. Never sort the weighted
        # result: doing so would erase the shared rarely-shown preference.
        rows.sort(
            key=lambda row: (
                row["content_id"] in self._policy.history,
                self._policy.history.get(row["content_id"], 0),
            )
        )
        options = {"draw": self._draw} if self._draw is not None else {}
        ranked = _ambient.weighted_order(
            rows,
            self._policy.shows,
            identity=lambda row: row["content_id"],
            multipliers={
                content: self._content_multiplier(content) for content in contents
            },
            **options,
        )
        return [row["content_id"] for row in ranked]

    def _cycle_candidates(
        self, *, new_cycle: bool, excluded: set[str] | None = None
    ) -> list[dict[str, Any]]:
        """Consume one durable ES permutation; keep aliases inside its position."""
        groups: dict[str, list[dict[str, Any]]] = {}
        for source in self._candidates():
            if excluded is None or source["content_id"] not in excluded:
                groups.setdefault(source["content_id"], []).append(source)
        if not groups:
            return []
        remaining = [content for content in self._policy.cycle if content in groups]
        if new_cycle or not remaining:
            remaining = self._draw_cycle(list(groups))
        self._check_cancelled()
        if remaining != self._policy.cycle:
            self._policy.replace_cycle(remaining)
        return [
            source
            for content in remaining
            for source in sorted(
                groups[content], key=lambda row: row["kind"] != "local"
            )
        ]

    def preflight(self, request_id: str | None = None) -> dict[str, Any]:
        """Check admission before any device power intent or Kodi RPC."""
        if request_id is not None and (
            not isinstance(request_id, str) or not REQUEST_ID.fullmatch(request_id)
        ):
            error_message = "invalid_request_id"
            raise self.Error(error_message)
        if not self._lock.acquire(blocking=False):
            return {
                "request_id": request_id,
                "available": False,
                "eligible_count": 0,
                "checked_at": utc(),
                "error": "busy",
            }
        try:
            if self._load_error:
                raise self.Error(self._load_error)
            candidates = self._candidates(automatic=False)
            return {
                "request_id": request_id,
                "available": bool(candidates),
                "eligible_count": len(candidates),
                "checked_at": utc(),
                "error": None if candidates else self._no_source_error(),
            }
        finally:
            self._lock.release()

    def _no_source_error(self) -> str:
        return (
            "no_eligible_source" if self._approved_sources() else "no_approved_source"
        )

    def preference(self, source_id: str | None, value: str) -> dict[str, Any]:
        """Save an explicit preference for this recording and its alternate uploads."""
        if not self._lock.acquire(blocking=False):
            error_message = "busy"
            raise self.Error(error_message)
        try:
            if self._load_error:
                raise self.Error(self._load_error)
            self._refresh_catalog()
            source_id = source_id or (self._active or {}).get("source_id")
            source = next(
                (item for item in self._sources if item["id"] == source_id), None
            )
            if source is None or not _policy.admitted(source):
                error_message = "unknown_source"
                raise self.Error(error_message)
            try:
                self._policy.preference(source["content_id"], value)
            except ValueError as error:
        self._store()
        self._progress = self._last_time = self._last_title = None
        self._opening = False

    def _open_owned(self, deadline: float) -> dict[str, Any]:
        self._check_deadline(deadline)
        try:
            return self._owner.start(force_new=True, deadline=deadline)
        except Exception as error:
            if str(error) == "playback_changed":
                self._active = self._pending = None
                self._store()
                raise
            self._cancel_attempt()
            self._check_cancelled()
            if not self._opening:
                error_message = "sources_unavailable"
                raise self.Error(error_message) from error
            error_message = "open_unconfirmed"
            raise self.Error(error_message) from error
        finally:
            self._repeat_migration = False

    def _promote(self) -> None:
        self._active = {
            key: value for key, value in self._pending.items() if key != "phase"
        }
        self._last_source = self._active["source_id"]
        if not self._active.get("content_id"):
            source = next(
                (item for item in self._sources if item["id"] == self._last_source), {}
            )
            self._active["content_id"] = source.get("content_id", self._last_source)
        self._policy.remember(self._active["content_id"])
        self._pending = None
        self._store()

    def _release_superseded(self, proof: dict[str, Any]) -> bool:
        if proof.get("repeat_superseded") is not True:
            return False
        self._active = self._pending = None
        self._store()
        return True

    def _require_progress_ownership(self, proof: dict[str, Any]) -> None:
        if self._release_superseded(proof):
            error_message = "playback_changed"
            raise self.Error(error_message)
        if not proof["owned"]:
            self._cancel_attempt()
            if proof.get("active") is not True:
                # Absence is not proof that a delayed native Open was cancelled.
                error_message = "open_unconfirmed"
                raise self.Error(error_message)
            self._active = self._pending = None
            self._store()
            error_message = "playback_changed"
            raise self.Error(error_message)

    def _await_progress(
        self, proof: dict[str, Any], deadline: float, *, final: bool = False
    ) -> dict[str, Any] | None:
        now = time.monotonic()
        # Reserve time for fallback only while another candidate remains.
        progress_deadline = (
            deadline if final else min(deadline, now + max(3.0, (deadline - now) / 2))
        )
        while time.monotonic() < progress_deadline:
            self._require_progress_ownership(proof)
            self._check_cancelled()
            value = self._proof(proof)
            if (
                value["state"] == "playing"
                and value["progressing"]
                and self._matched is self._pending
            ):
                self._promote()
                with self._cancel_lock:
                    self._check_cancelled()
                    self._publish(value)
                self.start_monitor()
                return value
            if self._closing.wait(self._poll):
                error_message = "cancelled"
                raise self.Error(error_message)
            proof = self._owner.observe(deadline=progress_deadline)
        self._require_progress_ownership(proof)
        self._cancel_attempt()
        try:
            stopped = self._owner.stop(deadline=deadline + 8.0)
        except Exception as error:
            error_message = "stop_unconfirmed"
            raise self.Error(error_message) from error
        if self._release_superseded(stopped):
            error_message = "playback_changed"
            raise self.Error(error_message)
        if stopped["owned"] or stopped.get("stopped") is not True:
            error_message = "stop_unconfirmed"
            raise self.Error(error_message)
        self._fallback_repeat = stopped["repeat"]
        # This exact dispatched replacement is now confirmed stopped. A fallback
        # must guard that idle/repeat proof, not the file it already replaced.
        self._required_file = None
        self._active = self._pending = None
        self._store()
        return None

    def _has_remaining_candidate(
        self, candidates: list[dict[str, Any]], dispatched: set[str]
    ) -> bool:
        """Count further recordings while retaining aliases before dispatch."""
        return any(
            source["content_id"] not in dispatched
            and self._policy.eligible(
                source, cooldown=self._automatic_epoch is not None
            )
            for source in candidates
        )

    def _preparation_slot(
        self,
        candidates: list[dict[str, Any]],
        index: int,
        dispatched: set[str],
        deadline: float,
    ) -> tuple[dict[str, Any], float | None]:
        """Reserve a normal preparation allowance for an eligible local fallback."""
        source = candidates[index]
        if source["kind"] == "local":
            return source, None
        for local_index in range(index + 1, len(candidates)):
            local = candidates[local_index]
            if (
                local["kind"] != "local"
                or local["content_id"] in dispatched
                or not self._policy.eligible(
                    local, cooldown=self._automatic_epoch is not None
                )
            ):
                continue
            reserve = min(SOURCE_PREPARATION_TIMEOUT, self._timeout / 2)
            fallback_start = deadline - reserve
            if time.monotonic() < fallback_start:
                return source, fallback_start
            # Try the local source now without discarding untried online sources;
            # they can still succeed if this local file is missing or has changed.
            candidates.insert(index, candidates.pop(local_index))
            return local, None
        return source, None

    def _prepare_candidate(
        self,
        source: dict[str, Any],
        request: dict[str, Any],
        deadline: float,
        resolve_until: float | None,
        remaining: list[dict[str, Any]],
    ) -> tuple[dict[str, Any] | None, bool]:
        """Prepare one alias, preserving its queue position when intent changes."""
        try:
            self._prepare(source, request, deadline, resolve_until=resolve_until)
            return self._open_owned(deadline), False
        except SourceUnavailable as error:
            # A pause or seek may cancel the actual local digest or resolver.
            # That is not evidence that this recording failed.
            self._check_cancelled()
            resolution_timed_out = isinstance(error, SourceResolutionTimeoutError)
            self._cancel_attempt()
            if not any(
                item["content_id"] == source["content_id"] for item in remaining
            ):
                self._policy.consume(source["content_id"])
            return None, resolution_timed_out

    def _run_candidate_pass(
        self,
        candidates: list[dict[str, Any]],
        request: dict[str, Any],
        starting: dict[str, Any],
        deadline: float,
        attempts: _CandidateAttempts,
    ) -> tuple[dict[str, Any] | None, bool, bool]:
        """Try one finite candidate list within the original launch deadline."""
        resolution_timed_out = opened_source = False
        for index in range(len(candidates)):
            source = candidates[index]
            self._check_cancelled()
            if time.monotonic() >= deadline:
                break
            if source["content_id"] in attempts.dispatched or not self._policy.eligible(
                source, cooldown=self._automatic_epoch is not None
            ):
                continue
            source, resolve_until = self._preparation_slot(
                candidates, index, attempts.dispatched, deadline
            )
            attempts.attempted.add(source["content_id"])
            opened, timed_out = self._prepare_candidate(
                source, request, deadline, resolve_until, candidates[index + 1 :]
            )
            resolution_timed_out |= timed_out
            if opened is None:
                continue
            opened_source = True
            attempts.dispatched.add(source["content_id"])
            value = self._await_progress(
                opened,
                deadline,
                final=not self._has_remaining_candidate(
                    candidates[index + 1 :], attempts.dispatched
                ),
            )
            if value is not None:
                return value, resolution_timed_out, opened_source
            self._publish(starting)
        return None, resolution_timed_out, opened_source

    def _run_candidates(
        self,
        candidates: list[dict[str, Any]],
        request: dict[str, Any],
        starting: dict[str, Any],
        deadline: float,
    ) -> dict[str, Any]:
        resolution_timed_out = opened_source = False
        attempts = _CandidateAttempts()
        candidates = list(candidates)
        # One exhausted remainder may lead to one fresh full draw. Both passes
        # retain the original deadline and never retry attempted footage.
        for cycle_pass in range(2):
            value, timed_out, opened = self._run_candidate_pass(
                candidates,
                request,
                starting,
                deadline,
                attempts,
            )
            resolution_timed_out |= timed_out
            opened_source |= opened
            if value is not None:
                return value
            self._check_cancelled()
            if cycle_pass or time.monotonic() >= deadline:
                break
            candidates = self._cycle_candidates(
                new_cycle=False, excluded=attempts.attempted
            )
            if not candidates:
                break
        self._check_cancelled()
        error_message = (
            "source_resolution_timeout"
            if resolution_timed_out and not opened_source
            else "sources_unavailable"
        )
        raise self.Error(error_message)

    def _require_current_ownership(
        self, deadline: float, *, require_owned: bool, preserve_ended: bool
    ) -> None:
        """Capture the exact current file before an admitted replacement begins."""
        self._required_file = None
        if not preserve_ended:
            self._delivery_ended = None
        if not require_owned:
            return
        proof = self._owner.observe(deadline=deadline)
        if not proof["owned"] or not proof["file_matches"] or self._active is None:
            error_message = "not_playing"
            raise self.Error(error_message)
        self._required_file = {
            self._active.get("file_hash"),
            self._active.get("open_hash"),
        }

    def start(
        self,
        request_id: str | None = None,
        *,
        automatic: tuple[int, int, str | None] | None = None,
        require_owned: bool = False,
        intent_id: str | None = None,
    ) -> dict[str, Any]:
        """Admit one explicit command and select a distinct progressing source."""
        request_id = uuid4().hex if request_id is None else request_id
        if not isinstance(request_id, str) or not REQUEST_ID.fullmatch(request_id):
            error_message = "invalid_request_id"
            raise self.Error(error_message)
        deadline = time.monotonic() + self._timeout
        # Only another admitted launch is busy. A bounded monitor/stop operation
        # may finish first; it must not randomly reject the next voice command.
        with self._cancel_lock:
            if automatic is not None and (
                automatic[0] != self._intent_seq
                or automatic[1] != self._manual_epoch
                or self._stop_requested
                or self._cancelled.is_set()
            ):
                error_message = "playback_changed"
                raise self.Error(error_message)
            if self._launch_admitted:
                error_message = "busy"
                raise self.Error(error_message)
            self._launch_admitted = True
            self._automatic_epoch = automatic[1] if automatic else None
            self._auto_idle_repeat = automatic[2] if automatic else None
            if automatic is None:
                self._session_recoveries = 0
            self._intent_seq += 1
            self._launch_sequence = self._intent_seq
            self._stopping_identity = self._confirmed_power_stop = None

exec
/bin/bash -lc "sed -n '1190,1350p' scripts/host/ha_kodi_fireplace_rotation.py; sed -n '1640,1750p' scripts/host/ha_kodi_fireplace_rotation.py; sed -n '1,260p' tests/kodi_fireplace/test_weighted_cycle.py; cat rig.yaml; sed -n '1,220p' tests/kodi_fireplace/test_preparation_budget.py; rg -n '"'^    def start|''^    def _check_cancelled|''^    def _cancel_attempt|weighted_order|_draw_cycle|_run_candidate_pass|_prepare_candidate'"' scripts/host/ha_kodi_fireplace.py scripts/host/ha_host_ambient_media.py scripts/host/ha_kodi_fireplace_rotation.py tests" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 0ms:
        with self._cancel_lock:
            attempt_id = self._active.get("attempt_id")
            if attempt_id and not self._cancelled.is_set():
                self._write_generation(attempt_id)

    def _failure(
        self,
        request: dict[str, Any],
        code: str,
        *,
        uncertain: bool = False,
        sequence: int | None = None,
    ) -> None:
        with self._cancel_lock:
            expected = self._launch_sequence if sequence is None else sequence
            if expected != self._intent_seq:
                return
        if not uncertain:
            self._restore_active_generation()
            if self._pending is not None and self._pending.get("phase") in {
                "preparing",
                "prepared",
            }:
                self._pending = None
                self._store()
        self._failed_request = True
        value = self._empty()
        value.update(
            **request,
            state="unknown" if uncertain else "error",
            error=code,
            owned=self._owner.status()["owned"],
        )
        with self._cancel_lock:
            if expected != self._intent_seq:
                return
            self._publish(value)
        self.start_monitor()

    def _preparation_diagnostic(
        self,
        stage: str,
        started: float,
        deadline: float,
        *,
        error_code: str | None = None,
    ) -> None:
        """Log fixed stages and IDs without media URLs, headers or stderr."""
        pending = self._pending or {}
        now = time.monotonic()
        value = {
            "at": utc(),
            "stage": stage,
            "request_id": pending.get("request_id"),
            "attempt_id": pending.get("attempt_id"),
            "source_id": pending.get("source_id"),
            "source_kind": pending.get("source_kind"),
            "elapsed_ms": round((now - started) * 1000),
            "remaining_ms": round(max(0.0, deadline - now) * 1000),
            "error": error_code,
        }
        print(json.dumps(value, sort_keys=True), file=sys.stderr, flush=True)  # noqa: T201

    def _prepare(
        self,
        source: dict[str, Any],
        request: dict[str, Any],
        deadline: float,
        *,
        resolve_until: float | None = None,
    ) -> None:
        self._check_deadline(deadline)
        attempt_id = str(uuid4())
        # Recovery must know this is pre-Open before the generation changes.
        self._pending = {
            **request,
            "source_id": source["id"],
            "source_kind": source["kind"],
            "selection_basis": "user_selected"
            if _policy.user_selected(source)
            else "verified",
            "verification_status": _policy.assessment(source),
            "content_id": source["content_id"],
            "duration_seconds": source["duration_seconds"],
            "autoplay_armed": False,
            "native_start_pending": True,
            "automatic_recoveries": self._session_recoveries,
            "attempt_id": attempt_id,
            "phase": "preparing",
        }
        self._store()
        self._set_generation(attempt_id)
        resolve_deadline = min(
            deadline - min(3.0, self._timeout / 3),
            time.monotonic() + SOURCE_PREPARATION_TIMEOUT,
        )
        if resolve_until is not None:
            resolve_deadline = min(resolve_deadline, resolve_until)
        started = time.monotonic()
        self._preparation_diagnostic(
            "source_preparation_started", started, resolve_deadline
        )
        try:
            target = (
                self._resolver(source, resolve_deadline)
                if self._resolver
                else resolve_source(
                    source,
                    resolve_deadline,
                    attempt_id,
                    self._cancelled,
                    cache=self._local_cache,
                )
            )
        except SourceUnavailable as error:
            code = (
                "source_resolution_timeout"
                if isinstance(error, SourceResolutionTimeoutError)
                else "source_resolution_cancelled"
                if self._cancelled.is_set()
                else "source_unavailable"
            )
            self._preparation_diagnostic(
                "source_preparation_failed", started, resolve_deadline, error_code=code
            )
            raise
        self._check_deadline(deadline)
        if not isinstance(target, dict) or not isinstance(target.get("file"), str):
            error_message = "invalid_target"
            raise self.Error(error_message)
        self._preparation_diagnostic(
            "source_preparation_ready", started, resolve_deadline
        )
        self._target = target
        self._pending.update(
            file_hash=file_hash(target["file"]),
            open_hash=file_hash(target.get("open_file", target["file"])),
            title=target.get("title") or source.get("title"),
            phase="prepared",
        )
        self._store()
        self._progress = self._last_time = self._last_title = None
        self._opening = False

    def _open_owned(self, deadline: float) -> dict[str, Any]:
        self._check_deadline(deadline)
        try:
            return self._owner.start(force_new=True, deadline=deadline)
        except Exception as error:
            if str(error) == "playback_changed":
                self._active = self._pending = None
                self._store()
                raise
            self._cancel_attempt()
            self._check_cancelled()
            if not self._opening:
                error_message = "sources_unavailable"
                raise self.Error(error_message) from error
            error_message = "open_unconfirmed"
            raise self.Error(error_message) from error
        finally:
            self._stopping_identity = self._confirmed_power_stop = None
            self._stop_requested = False
            self._power_fenced = False
            self._preparation_cancelled = False
            self._preparation_retired = False
            self._cancelled.clear()
        try:
            with self._lock:
                self._require_current_ownership(
                    deadline,
                    require_owned=require_owned,
                    preserve_ended=automatic is not None,
                )
                return self._start_request(
                    {
                        "request_id": request_id,
                        "intent_id": (intent_id or request_id)
                        if automatic is not None
                        else request_id,
                        "launch_started_at": utc(),
                    },
                    deadline,
                    new_cycle=automatic is None and not require_owned,
                )
        finally:
            with self._cancel_lock:
                self._launch_admitted = False
                self._automatic_epoch = None
                self._auto_idle_repeat = None
                self._required_file = None
                self._stopping_identity = None
            self._settle_power_shutdown()
            if self._active is not None:
                # A rejected replacement must not orphan the existing timer's
                # previous intent sequence while the same recording continues.
                self._schedule_watchdog(self._active)
            # A callback may arrive while launch owns the lock. Wake only after
            # admission closes so the real worker can settle the queued evidence.
            self._wake.set()
            self.start_monitor()

    def next(self, request_id: str | None = None) -> dict[str, Any]:
        """Replace only the fireplace that still owns the current native video."""
        return self.start(request_id, require_owned=True)

    def _start_request(
        self, request: dict[str, Any], deadline: float, *, new_cycle: bool
    ) -> dict[str, Any]:
        # Keep admitted errors inside correlated failure publication.
        try:
            if self._closing.is_set() or self._load_error:
                raise self.Error(self._load_error or "stopped")  # noqa: TRY301
            candidates = self._cycle_candidates(new_cycle=new_cycle)
            self._failed_request = False
            self._fallback_repeat = self._auto_idle_repeat
            self._launching, self._opening = True, False
            if not candidates:
                error_message = self._no_source_error()
                raise self.Error(error_message)  # noqa: TRY301
            starting = {**self._empty(), **request, "state": "starting"}
            self._publish(starting)
            self._pending = None
            self._store()
            return self._run_candidates(candidates, request, starting, deadline)
        except self.Error as error:
            self._failure(
                request,
                str(error),
                uncertain=str(error)
                in {
                    "open_unconfirmed",
                    "stop_unconfirmed",
                    "deadline",
                    "cancelled",
                    "playback_changed",
                },
            )
            raise
        except Exception as error:
            self._failure(request, "start_unconfirmed", uncertain=True)
            error_message = "start_unconfirmed"
            raise self.Error(error_message) from error
        finally:
            self._launching = self._opening = False

    def _recover_prepared(self) -> None:
        if self._pending is None or self._pending.get("phase") not in {
            "preparing",
            "prepared",
        }:
            return
        with self._cancel_lock:
            if not self._cancelled.is_set():
                previous_attempt = (
                    self._active.get("attempt_id") if self._active else None
                )
                self._write_generation(previous_attempt or str(uuid4()))
        self._pending = None
        self._store()

    def _observation_current(self, sequence: int) -> bool:
        return sequence == self._intent_seq and not self._launch_admitted

    def _observed_success(
        self, value: dict[str, Any], sequence: int
    ) -> dict[str, Any] | None:
        identity = self._matched
        if (
            not self._observation_current(sequence)
            or self._cancelled.is_set()
            or self._closing.is_set()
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
cat: rig.yaml: No such file or directory
# Copyright (C) 2026 alex-mextner
"""Cold source preparation remains bounded without a premature rejection."""

from __future__ import annotations

import io
import json
import subprocess
import threading
import unittest
from contextlib import redirect_stderr
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import test_rotation as fixtures
from test_youtube_resolver import load_resolver


class DelayedResolver:
    """Model the subprocess protocol without wall-clock delay or public traffic."""

    def __init__(self, clock, delay: float | None, target: str, tick) -> None:
        self.clock, self.tick = clock, tick
        self.ready_at = None if delay is None else clock.now + delay
        self.target = target
        self.pid = 123456
        self.returncode = None
        self.stdout, self.stderr = io.StringIO(), io.StringIO()
        self.reaped = False

    def communicate(self, timeout: float) -> tuple[str, str]:
        remaining = (
            float("inf") if self.ready_at is None else self.ready_at - self.clock.now
        )
        self.clock.now += min(timeout, max(0.0, remaining))
        self.tick()
        if self.ready_at is not None and self.clock.now >= self.ready_at:
            self.returncode = 0
            return json.dumps({"file": self.target, "title": "one.webm"}), ""
        command = "fixture-resolver"
        raise subprocess.TimeoutExpired(command, timeout)

    def wait(self, timeout: float) -> int:
        self.reaped = True
        if self.returncode is None:
            self.returncode = -9
        return self.returncode


class PreparationBudgetCases(fixtures.FixtureBase):
    """Exercise controller state, actual wait logic and cancellation together."""

    def setUp(self) -> None:
        super().setUp()
        self.clock = SimpleNamespace(now=100.0)
        self.native_start = self.clock.now
        self.delays: list[float | None] = []
        self.processes: list[DelayedResolver] = []
        self.tick = lambda: None
        clock = SimpleNamespace(monotonic=lambda: self.clock.now)
        for module in (fixtures.fireplace, fixtures.fireplace._rotation):
            clock_patch = patch.object(module, "time", clock)
            clock_patch.start()
            self.addCleanup(clock_patch.stop)
        self.native_rpc = self.kodi.rpc
        self.kodi.rpc = self.clocked_rpc
        process_patch = patch.object(
            fixtures.fireplace._rotation.subprocess, "Popen", self.spawn
        )
        process_patch.start()
        self.addCleanup(process_patch.stop)
        kill_patch = patch.object(fixtures.fireplace._rotation.os, "killpg")
        kill_patch.start()
        self.addCleanup(kill_patch.stop)

    def spawn(self, command, **options: Any) -> DelayedResolver:
        self.assertEqual(command[2], "--video-id")
        self.assertTrue(options["start_new_session"])
        process = DelayedResolver(
            self.clock, self.delays.pop(0), str(self.media), self.tick
        )
        self.processes.append(process)
        return process

    def clocked_rpc(self, method, params, deadline) -> Any:
        result = self.native_rpc(method, params, deadline)
        if method == "Player.Open":
            self.native_start = self.clock.now
        if method == "Player.GetProperties":
            elapsed = self.clock.now - self.native_start
            result["time"] = {
                "hours": 0,
                "minutes": 0,
                "seconds": int(elapsed),
                "milliseconds": round(elapsed % 1 * 1000),
            }
        return result

    def controller(
        self,
        *,
        count: int = 1,
        sources: list[dict[str, Any]] | None = None,
        **options: Any,
    ) -> Any:
        controller = fixtures.fireplace.FireplaceController(
            self.kodi.rpc,
            self.root / "owner.json",
            sources=sources
            if sources is not None
            else [
                fixtures.reviewed(
                    {
                        "id": "youtube-" + str(index),
                        "kind": "youtube",
                        "youtube_id": "abcdefghij" + str(index),
                    }
                )
                for index in range(count)
            ],
            auto_monitor=False,
            chooser=lambda _items: None,
            progress_interval=0.25,
            **options,
        )
        self.controllers.append(controller)
        wait_patch = patch.object(
            controller._closing, "wait", side_effect=self.advance_wait
        )
        wait_patch.start()
        self.addCleanup(wait_patch.stop)
        return controller

    def advance_wait(self, timeout: float) -> bool:
        self.clock.now += timeout
        return False

    def assert_playing_once(self, controller, request_id: str) -> dict[str, Any]:
        try:
            proof = controller.start(request_id)
        except fixtures.fireplace.FireplaceError as error:
            self.fail("A viable cold source was rejected: " + str(error))
        self.assertEqual("playing", proof["state"])
        self.assertTrue(proof["owned"] and proof["progressing"])
        self.assertEqual(
            1, sum(method == "Player.Open" for method, _ in self.kodi.calls)
        )
        self.assertTrue(all(process.reaped for process in self.processes))
        return proof

    def test_thirty_second_source_preparation_can_play(self) -> None:
        self.delays = [30.0]
        controller = self.controller()
        self.assert_playing_once(controller, "cold-source")
        self.assertGreater(self.clock.now, 130.0)
        self.assertLess(self.clock.now, 200.0)
        self.assertFalse(any(method == "Player.Stop" for method, _ in self.kodi.calls))

    def test_resolver_wait_honors_the_callers_longer_preparation_deadline(self) -> None:
        self.delays = [30.0]
        try:
            target = fixtures.fireplace._rotation.resolve_source(
                {"kind": "youtube", "youtube_id": "abcdefghij0"},
                145.0,
                "cold-attempt",
            )
        except fixtures.fireplace.SourceUnavailable as error:
            self.fail("The helper imposed a hidden shorter deadline: " + str(error))
        self.assertEqual(str(self.media), target["file"])
        self.assertEqual(130.0, self.clock.now)
        self.assertTrue(self.processes[0].reaped)

    def test_fallback_preparation_shares_the_default_launch_budget(self) -> None:
        self.delays = [None, 40.0]
        controller = self.controller(count=2)
        proof = self.assert_playing_once(controller, "cold-fallback")
        self.assertEqual("youtube-1", proof["source_id"])
        self.assertEqual(2, len(self.processes))
        self.assertGreater(self.clock.now, 185.0)
        self.assertLess(self.clock.now, 200.0)

    def preferred_online_with_local(self, digest: str) -> list[dict[str, Any]]:
        """Mix the actual preferred-source policy with a real verified local file."""
        sources = [
            fixtures.reviewed(
                {
                    "id": f"youtube-{index}",
                    "kind": "youtube",
                    "youtube_id": f"abcdefghij{index}",
                    "selection": {
                        "basis": "user_selected",
                        "requested_on": "2026-12-06",
                        "evidence": ["Explicitly selected reference"],
                    },
                }
            )
            for index in range(3)
        ]
        sources.append(
            fixtures.reviewed(
                {
                    "id": "local-fallback",
                    "kind": "local",
                    "path": str(self.media),
                    "sha256": digest,
                }
            )
        )
        return sources

    def test_preferred_online_timeouts_leave_a_usable_local_fallback_budget(
        self,
    ) -> None:
        self.delays = [None, None, None]
        controller = self.controller(sources=self.preferred_online_with_local(self.sha))
        self.assertEqual(
            [row["kind"] for row in controller._candidates()],
            ["youtube"] * 3 + ["local"],
        )
scripts/host/ha_kodi_fireplace.py:668:    def start(
scripts/host/ha_kodi_fireplace.py:770:    def start_monitor(self) -> None:
scripts/host/ha_host_ambient_media.py:396:def weighted_order(  # noqa: UP047 - keep standalone host Python compatibility
scripts/host/ha_host_ambient_media.py:455:        "order": weighted_order(rows, counts, identity=lambda row: row["id"]),
scripts/host/ha_kodi_fireplace_rotation.py:635:    def _check_cancelled(self) -> None:
scripts/host/ha_kodi_fireplace_rotation.py:755:    def _cancel_attempt(self) -> None:
scripts/host/ha_kodi_fireplace_rotation.py:1079:    def _draw_cycle(self, contents: list[str]) -> list[str]:
scripts/host/ha_kodi_fireplace_rotation.py:1093:        ranked = _ambient.weighted_order(
scripts/host/ha_kodi_fireplace_rotation.py:1116:            remaining = self._draw_cycle(list(groups))
scripts/host/ha_kodi_fireplace_rotation.py:1480:    def _prepare_candidate(
scripts/host/ha_kodi_fireplace_rotation.py:1504:    def _run_candidate_pass(
scripts/host/ha_kodi_fireplace_rotation.py:1527:            opened, timed_out = self._prepare_candidate(
scripts/host/ha_kodi_fireplace_rotation.py:1560:            value, timed_out, opened = self._run_candidate_pass(
scripts/host/ha_kodi_fireplace_rotation.py:1605:    def start(
tests/kodi_fireplace/test_weighted_cycle.py:72:            "weighted_order",
tests/kodi_fireplace/test_weighted_cycle.py:86:        order = rotation._ambient.weighted_order
tests/kodi_fireplace/test_weighted_cycle.py:87:        with patch.object(rotation._ambient, "weighted_order", wraps=order) as weighted:
tests/airplay_bridge/test_receiver_process.py:235:    def start(self, session: str = NONCE) -> None:
tests/kodi_fireplace/test_phone_real_fireplace.py:126:    def start_fireplace(self, identity: str) -> dict:
tests/kodi_fireplace/test_local_asset_attestation.py:75:    def start_pair(self, controller) -> None:
tests/ekf_appliances/test_kodi_keyboard_provider.py:85:    def started(self, fn, kind="keyboard") -> dict[str, Any]:
tests/ekf_appliances/test_projector_power_context.py:176:    def start_call(self, service, data, *, domain=DOMAIN) -> asyncio.Task:
tests/ekf_appliances/test_projector_power_context.py:195:    def start_on(self) -> asyncio.Task:
tests/kodi_fireplace/test_ambient_order.py:24:            ambient.weighted_order(
tests/kodi_fireplace/test_ambient_order.py:42:        result = ambient.weighted_order(
tests/kodi_fireplace/test_ambient_order.py:51:                ambient.weighted_order(["a"], {"a": count}, identity=str)
tests/kodi_fireplace/test_ambient_order.py:54:                ambient.weighted_order(
tests/kodi_fireplace/test_ambient_order.py:62:            ambient.weighted_order(
tests/kodi_fireplace/test_ambient_order.py:73:            ambient.weighted_order(
tests/kodi_fireplace/test_ambient_order.py:84:                ambient.weighted_order(
tests/kodi_fireplace/test_phone_cast.py:33:    def start(self, sequence=1, video_id="L_LUpnjgPso") -> cast.CastRequest:
tests/kodi_fireplace/test_phone_fireplace_seam.py:21:    def start_background(self, controller, request_id) -> tuple[threading.Thread, list]:
tests/kodi_fireplace/test_phone_bridge.py:46:    def start(self, payload) -> dict:
tests/kodi_fireplace/test_stall_recovery.py:23:    def start(self) -> None:

exec
/bin/bash -lc "cat /home/ultra/.codex/skills/shell-timeouts/SKILL.md /home/ultra/.agents/skills/dev/SKILL.md /home/ultra/.codex/skills/test-discipline/SKILL.md; sed -n '650,755p' scripts/host/ha_kodi_fireplace.py; sed -n '380,450p' scripts/host/ha_host_ambient_media.py; sed -n '620,666p' scripts/host/ha_kodi_fireplace_rotation.py; sed -n '742,790p' scripts/host/ha_kodi_fireplace_rotation.py; sed -n '1,100p' tests/kodi_fireplace/test_rotation.py; rg -n 'kodi_fireplace|unittest|pytest' Makefile pyproject.toml .github/workflows/test*; command -v dev; command -v python3" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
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
---
name: dev
description: >-
  Project-scoped dev/e2e process runner. Runs a repo's `rig.yaml` scripts and manages
  background dev servers / e2e jobs, per project. Use INSTEAD of raw `pkill`/`lsof`/`ps` for
  dev-process cleanup and instead of hand-rolled test/e2e invocation. Commands:
  `dev start|list|status|logs|run <script>|has-script|stop|e2e|shot|env|finish|proc`. `dev finish`
  is the ONLY sanctioned cleanup of a finished task (worktrees, branches, scratch, browsers, dev
  servers): never hand-rolled `rm -rf` or process kills. `dev shot` captures a
  screenshot with a scroll sweep, refuses a blank or wrong-sized capture, and records
  machine-checked visual proof bound to the staged change (process discipline, not a
  security boundary) — use it to satisfy the visual-proof
  commit gate. `dev stop` is
  safe-by-default — it SIGTERMs only a known dev/e2e runner scoped to the current repo (or
  `DEV_PROJECT_PATHS`). Exit 2 = invalid args/unsafe stop target; 127 = missing platform helper.
metadata:
  author: alex-mextner
  repo: https://github.com/alex-mextner/dev-cli
---

# dev — project-scoped dev/e2e process runner

A small project-scoped front door for the development actions agents run constantly, without
widening permission to arbitrary shell or process control. It covers named `rig.yaml` scripts
plus configured dev-server and e2e-job lifecycle commands, and it validates every command shape
and stop target before acting.

## Commands
```
dev run [--repo-only] <script> [-- <args>...]   # run a named top-level rig.yaml scripts:<name>
dev has-script [--repo-only] <script>            # quiet existence check (exit 0 present / 1 absent)
dev start <target> [-- <args>...]                # start a configured dev.server / dev.e2e job
dev list                                          # configured + running/stale targets
dev status [target]                               # configured/running/stale + latest artifacts
dev logs <target> [--tail N]                      # tail a configured target log
dev e2e run|status|logs|stop <target>             # first-class e2e-job aliases
dev stop <target> | --pid | --port | --pgid       # validated SIGTERM (dev tool + project-scoped)
dev shot <url> --out <path.png>                   # capture + verify + record visual proof (exit 3 bad capture, 4 unbound)
dev env --add-project <path>                      # print an export line for a multi-project session
dev finish --this | --task <id> [--dry-run]       # task done: stop its registered processes, delete worktree/branch/scratch ONLY if merged or pushed
dev finish --task <id> --hold-on                  # task paused: push unsaved work to archive/hold-on/<id>-<ts>, record ~/.local/state/dev/hold-on/<id>.json, unload
dev finish --resume <id>                          # restore a held-on task from its pointer
dev finish ... --host bread                       # same on another machine (installs dev there if missing)
dev proc register|list|orphans|unregister         # registry of what a task started (browsers, servers); orphans never kills
dev --help                                        # full usage
```

## `dev finish` (read before deleting anything yourself)
Run `dev finish --this` (current worktree) or `dev finish --task <id>` when a task ends, and
`--dry-run` first when unsure. It classifies each item as merged / pushed / unsaved / in-use /
protected / scratch, deletes only merged, pushed and scratch ones, verifies the deletion and
reports `freed_bytes` + `leftovers`. Exit 3 = something refused (unsaved or in use): finish or
push it, or `--hold-on` to park it. It stops ONLY processes recorded in the `dev proc` registry
(agent-browser sessions and `dev start` servers register themselves). Never `rm -rf` by hand.

## Key facts
- **Safe-by-default `dev stop`**: it only SIGTERMs a process that (a) looks like a dev/e2e tool
  and (b) is scoped to the current repo or `DEV_PROJECT_PATHS`. Prefer it over raw
  `pkill`/`kill`/`lsof` for dev-process cleanup.
- **Command-shape validation**: destructive heads (`rm`, `git reset`, `docker system prune`, …),
  inline redirection, and command substitution are refused in `dev run`/`dev start` — put complex
  shell in a reviewed project-local wrapper script.
- **stdlib-only at import**; reading `rig.yaml` loads the (vendored) `agenttools_config` + PyYAML
  lazily, so `dev --help` stays fast and dependency-free.
- **Exit codes**: `0` ok, script exit for `dev run`, `2` invalid args/config/unsafe stop target,
  `127` a required platform helper (lsof/ps) is missing.
---
name: test-discipline
description: Use when writing, fixing, or reviewing tests. A trustworthy test exercises real production code, has pristine output, never tests a mock's own behavior, and is never deleted to make a suite go green.
---

# Test discipline: trustworthy tests only

A test suite is only worth running if its green means something. These rules keep
green honest.

## Never delete or neuter a failing test to get green

A failing test is a signal. Deleting it, commenting it out, or loosening its
assertion until it passes destroys the signal and hides the bug. Investigate the
root cause instead. **Changing the test to match the (wrong) code is a red flag**,
not a fix — the test encodes intended behavior; if reality disagrees, find out why.

## Tests must exercise production code

A test that re-implements the logic it's testing, or that asserts on a mock's
configured return value, proves nothing — it tests itself. Drive the *real* code
path and assert on its real output. Mock only at genuine boundaries (network, clock,
filesystem), never the unit under test.

```ts
// BAD — tests the mock, not the code.
const calc = { add: mock(() => 5) };
expect(calc.add(2, 3)).toBe(5);      // asserts the mock returns what you told it to

// GOOD — tests the real implementation.
expect(add(2, 3)).toBe(5);
```

## Never raise a timeout to make a flaky test pass

An inflated `timeout` or poll interval *masks* the real bug — a flake, a race, a
slow start — instead of fixing it. Never "fix" a failing or flaky test by bumping
the bound; that just moves the failure to a worse day. Find and fix the root cause.
If you bump a timeout *temporarily* only to unblock, immediately file a ticket to
restore the tight bound, and tighten it the moment the root cause is closed. Keep
tight bounds deliberately — a tight bound is what makes a real regression surface.

## Pristine output

Warnings and errors printed during a test run are failures unless the test
explicitly asserts on them. Noise in the logs hides real regressions and trains
people to ignore output. If code under test is *supposed* to log an error, capture
and assert it; otherwise the run should be clean.

## Why

The cost of a bad test isn't zero — it's negative. It gives false confidence,
slows the suite, and breaks for the wrong reasons. Fewer honest tests beat many
that test mocks or tolerate noise.
        now = time.monotonic()
        code = error.args[0] if len(error.args) == 1 else None
        if not isinstance(code, str) or code not in STARTUP_ERROR_CODES:
            code = None
        value = {
            "at": datetime.now(UTC).isoformat(),
            "stage": "native_startup_failed",
            "error_code": code,
            "phase": self._startup_phase,
            "method": self._last_rpc_method,
            "error_class": type(error).__name__,
            "cause_class": type(error.__cause__).__name__ if error.__cause__ else None,
            "lease_phase": self._owner.get("phase") if self._owner else None,
            "elapsed_ms": round((now - self._startup_started) * 1000),
            "remaining_ms": round(max(0.0, deadline - now) * 1000),
        }
        print(json.dumps(value, sort_keys=True), file=sys.stderr, flush=True)  # noqa: T201

    def start(
        self, *, force_new: bool = False, deadline: float | None = None
    ) -> dict[str, Any]:
        """Open the requested source and confirm its owned repeat lease."""
        with self._lock:
            if self._closing.is_set():
                error_message = "stopped"
                raise FireplaceError(error_message)
            if self._load_error:
                error_message = "owner_unreadable"
                raise FireplaceError(error_message)
            self._startup_started = time.monotonic()
            startup_end = self._startup_started + self._startup_timeout
            deadline = (
                min(startup_end, deadline) if deadline is not None else startup_end
            )
            self._stop_requested = False
            self.replacement_idle_repeat = None
            self._idle_since = None
            self._starting = True
            self._last_rpc_method = None
            self._startup_phase = "asset_check"
            try:
                self._asset_check()
                self._startup_phase = "resume_owner"
                opened, proof = self._resume_owned(deadline, force_new=force_new)
                if proof is not None:
                    self.start_monitor()
                    return proof
                self._startup_phase = "prior_repeat_read"
                prior = self._prior_mode(deadline)
                current = (
                    opened if opened is not None else self._open_confirmed(deadline)
                )
                return self._arm_loop(current, prior, deadline)
            except FireplaceError as exc:
                self._startup_failure(exc, deadline)
                self._failed("start_unconfirmed")
                self.start_monitor()
                raise
            except Exception as exc:
                self._startup_failure(exc, deadline)
                self._failed("start_unconfirmed")
                self.start_monitor()
                error_message = "start_unconfirmed"
                raise FireplaceError(error_message) from exc
            finally:
                self._starting = False

    def settle_idle(self, *, deadline: float | None = None) -> dict[str, Any]:
        """Reconcile a native end without ever sending Player.Stop."""
        with self._lock:
            if self._closing.is_set():
                error_message = "stopped"
                raise FireplaceError(error_message)
            return self._observe(self._bounded_deadline(deadline), grace=False)

    def stop(self, *, deadline: float | None = None) -> dict[str, Any]:
        """Stop only the currently owned video while preserving newer user intent."""
        with self._lock:
            if self._closing.is_set():
                error_message = "stopped"
                raise FireplaceError(error_message)
            self._stop_requested = True
            if not self._owner:
                return {**self.status(), "stopped": False}
            deadline = self._bounded_deadline(deadline)
            try:
                current = self._read(deadline)
                if self._confirm_playback(current):
                    # The durable write may block; newer native intent wins.
                    current = self._read(deadline)
                if current["foreign_player"]:
                    return self._publish(current, error="foreign_player_active")
                if current["repeat"] != self._owned_repeat():
                    return {**self._release_observed_repeat(current), "stopped": False}
                if current["file_matches"]:
                    self._rpc("Player.Stop", {"playerid": 1}, deadline)
                proof = self._observe(deadline)
                if proof.get("repeat_superseded") is True:
                    return {**proof, "stopped": False}
                latest = self._read(deadline)
                self._confirm_playback(latest)
                if (
                    not latest["foreign_player"]
                    and proof["repeat"] in MODES
                    and latest["repeat"] != proof["repeat"]
                ):
        raise ValueError(message)
    multiplier = 1 if multipliers is None else multipliers.get(ident, 1)
    if (
        type(multiplier) not in {int, float}
        or not math.isfinite(multiplier)
        or multiplier <= 0
    ):
        message = "Invalid media preference multiplier"
        raise ValueError(message)
    key = math.log(uniform) * (1 + count) ** SHOWS_ALPHA / multiplier
    if not math.isfinite(key):
        message = "Unrepresentable media ordering weight"
        raise ValueError(message)
    return key


def weighted_order(  # noqa: UP047 - keep standalone host Python compatibility
    items: Iterable[Item],
    shows: Mapping[str, int],
    *,
    identity: Callable[[Item], str],
    multipliers: Mapping[str, float] | None = None,
    draw: Callable[[], float] = _uniform,
) -> list[Item]:
    """
    Order distinct recordings by 1/(1+shows)^1.5 without replacement.

    Efraimidis-Spirakis keys are log(U) * (1+shows)^1.5, descending.
    Optional positive multipliers apply caller-owned preferences to the weight.
    The caller owns eligibility, counts, persistence and playback confirmation.
    """
    ranked, seen = [], set()
    for item in items:
        ident = identity(item)
        if not isinstance(ident, str) or not ident:
            message = "Invalid media identity"
            raise ValueError(message)
        if ident in seen:
            continue
        seen.add(ident)
        key = _weighted_key(ident, shows, multipliers, draw)
        ranked.append((key, item))
    ranked.sort(key=lambda row: row[0], reverse=True)
    return [item for _, item in ranked]


MAX_ORDER_ITEMS = 512


def order_request(payload: dict[str, Any]) -> dict[str, Any]:
    """Return a bounded pure permutation for the existing guinea HA script."""
    items = payload.get("items")
    if (
        set(payload) != {"items"}
        or not isinstance(items, list)
        or len(items) > MAX_ORDER_ITEMS
    ):
        message = "Invalid ambient order request"
        raise ValueError(message)
    counts = {}
    for row in items:
        if (
            not isinstance(row, dict)
            or set(row) != {"id", "n"}
            or not isinstance(row["id"], str)
            or VIDEO_ID.fullmatch(row["id"]) is None
            or type(row["n"]) is not int
            or not 0 <= row["n"] <= MAX_SHOWS
        ):
            message = "Invalid ambient order item"
            raise ValueError(message)
    def _asset_check(self) -> None:
        if (
            not self._target
            or not self._pending
            or file_hash(self._target["file"]) != self._pending["file_hash"]
        ):
            error_message = "selection_unverified"
            raise self.Error(error_message)
        stamp = self._target.get("local_stamp")
        if stamp is not None and not _policy.local_identity_matches(
            Path(self._target["file"]), stamp
        ):
            error_message = "asset_changed"
            raise self.Error(error_message)

    def _check_cancelled(self) -> None:
        if (
            self._closing.is_set()
            or self._cancelled.is_set()
            or (
                self._automatic_epoch is not None
                and self._automatic_epoch != self._manual_epoch
            )
        ):
            error_message = "cancelled"
            raise self.Error(error_message)

    def _write_generation(self, attempt_id: str) -> None:
        self._write_state(
            self._generation,
            {
                "request_id": attempt_id,
                "cancelled": self._stop_requested,
                "intent_seq": self._intent_seq,
                **(
                    {"preparation_cancelled": True}
                    if self._preparation_cancelled
                    else {}
                ),
            },
        )

    def _preparation_identity(self) -> str | None:
        if (
            self._cancelled.is_set()
            or self._opening
            or (self._pending and self._pending.get("phase") == "opening")
        with self._snapshot_lock:
            self._delivery_snapshot = rows

    def delivery_identities(self) -> list[dict[str, Any]]:
        """Read durable delivery identities without waiting for preparation."""
        with self._snapshot_lock:
            return [dict(row) for row in self._delivery_snapshot]

    def _set_generation(self, attempt_id: str) -> None:
        with self._cancel_lock:
            self._check_cancelled()
            self._write_generation(attempt_id)

    def _cancel_attempt(self) -> None:
        with self._cancel_lock:
            self._write_generation(str(uuid4()))

    def _check_deadline(self, deadline: float) -> None:
        self._check_cancelled()
        if time.monotonic() >= deadline:
            error_message = "deadline"
            raise self.Error(error_message)

    def _reset_prepared_open(self) -> None:
        self._opening = False
        self._pending["phase"] = "prepared"
        self._store()

    def _check_listener_readiness(self, deadline: float) -> None:
        if self._before_open is not None:
            self._before_open(deadline, self._check_cancelled)
        self._check_deadline(deadline)

    def _before_repeat_migration(self, deadline: float) -> None:
        """Validate the listener before legacy Stop/SetRepeat can change playback."""
        self._check_listener_readiness(deadline)
        self._repeat_migration = True

    def _open_candidate(self, params: dict[str, Any], deadline: float) -> Any:
        self._check_cancelled()
        self._asset_check()
        if params != {"item": {"file": VIRTUAL_FILE}}:
            error_message = "invalid_open"
            raise self.Error(error_message)
        self._check_listener_readiness(deadline)
        self._pending["phase"] = "opening"
        self._store()
        reservation = None
        content = self._pending["content_id"]
"""Durable fireplace selection and playback evidence regressions."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any, Self
from unittest.mock import Mock, patch
from uuid import UUID

from source_fixtures import reviewed

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "fireplace", ROOT / "scripts/host/ha_kodi_fireplace.py"
)
fireplace = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fireplace)


class Kodi:
    """Model kodi state and controlled responses for regression checks."""

    def __init__(self) -> None:
        self.file = None
        self.repeat = "off"
        self.speed = 0
        self.started = time.monotonic()
        self.calls = []

    def rpc(self, method, params, deadline) -> Any:
        self.calls.append((method, dict(params)))
        if method == "Player.GetActivePlayers":
            return (
                [{"playerid": 1, "type": "video", "playertype": "internal"}]
                if self.file
                else []
            )
        if method == "Player.GetItem":
            return {
                "item": {
                    "file": self.file,
                    "label": Path(self.file).name,
                    "title": Path(self.file).name,
                }
            }
        if method == "Player.GetProperties":
            elapsed = time.monotonic() - self.started
            return {
                "repeat": self.repeat,
                "speed": self.speed,
                "time": {
                    "hours": 0,
                    "minutes": 0,
                    "seconds": int(elapsed),
                    "milliseconds": int(elapsed % 1 * 1000),
                },
                "totaltime": {
                    "hours": 0,
                    "minutes": 10,
                    "seconds": 0,
                    "milliseconds": 0,
                },
            }
        if method == "Player.Open":
            self.file = params["item"]["file"]
            self.speed = 1
            self.started = time.monotonic()
            return "OK"
        if method == "Player.SetRepeat":
            self.repeat = params["repeat"]
            return "OK"
        if method == "Player.Stop":
            self.file = None
            self.speed = 0
            return "OK"
        raise AssertionError(method)


class FixtureBase(unittest.TestCase):
    """Exercise fixture base behavior with deterministic native fixtures."""

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.media = self.root / "one.webm"
        self.media.write_bytes(b"verified fireplace fixture")
        self.sha = hashlib.sha256(self.media.read_bytes()).hexdigest()
        self.kodi = Kodi()
        self.controllers = []

    def tearDown(self) -> None:
        for controller in self.controllers:
            controller.close()
rg: pyproject.toml: No such file or directory (os error 2)
.github/workflows/test-airplay-relay.yml:50:          python -m unittest discover -s tests/airplay_bridge -p 'test_*.py' -v
Makefile:8:PYTEST := $(VENV)/bin/pytest
Makefile:11:ENTITY_NOTE_PYTEST := $(ENTITY_NOTE_VENV)/bin/pytest
Makefile:82:# gate; this repo's HA pytest plugin blocks the sockets and threads they use (alex-mextner/3d-cli#156).
/home/ultra/.local/bin/dev
/usr/bin/python3

codex
The extracted helpers appear to preserve the original order of operations. I’m checking alias fallback after preparation failure, timeout reporting across both passes, and pause/stop cancellation. The separate-agent attempt failed before starting because its context could not load; I’ve continued tracing those paths directly and will verify them with the focused tests.
exec
/bin/bash -lc "timeout 10 dev has-script --repo-only test; sed -n '70,105p' Makefile; rg -n '"'^    def test_'"' tests/kodi_fireplace/test_weighted_cycle.py; sed -n '255,460p' tests/kodi_fireplace/test_weighted_cycle.py; rg -n 'def _arm_loop|return.*_publish|def _resume_owned' scripts/host/ha_kodi_fireplace.py; rg -n '_prepare\\s*=|_open_owned\\s*=|_run_candidates\\s*=|patch.object.*(_prepare|_open_owned|_run_candidates)' tests scripts" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 0ms:
MACHINES_TEST_IMAGE ?= debian:trixie
MACHINES_TEST_PACKAGES := git python3 jq gpg curl ca-certificates zsh vim python3-yaml gh openssh-client procps sudo
test-machines:
	if command -v docker >/dev/null; then \
		docker run --rm -v "$(CURDIR)/machines:/machines:ro" $(MACHINES_TEST_IMAGE) bash -c \
			'apt-get update -qq && apt-get install -y -qq --no-install-recommends $(MACHINES_TEST_PACKAGES) >/dev/null && /machines/tests/run.sh'; \
	else \
		echo "test-machines: no docker, running on this host"; \
		machines/tests/run.sh; \
	fi

# The U1 inspector/ghost tests live in 3d-cli (integrations/homeassistant/tests) and run in its
# gate; this repo's HA pytest plugin blocks the sockets and threads they use (alex-mextner/3d-cli#156).

$(ENTITY_NOTE_VENV)/bin/python:
	$(UV) venv --python $(PYTHON_BIN) $(ENTITY_NOTE_VENV)

test-entity-note-deps: $(ENTITY_NOTE_VENV)/bin/python
	$(UV) pip install --python $(ENTITY_NOTE_VENV)/bin/python -r requirements/test-entity-note.txt

test-entity-note: test-entity-note-deps
	PYTHONPATH=$(CURDIR) $(ENTITY_NOTE_PYTEST) $(PYTEST_ARGS) tests/custom_components/entity_note

test-home-generative-agent-deps: venv
	test -f $(HGA_ROOT)/requirements/test.txt
	$(UV) pip install --python $(PY) -c requirements/hga-ci-constraints.txt \
		-r $(HGA_ROOT)/requirements/test.txt -r $(HGA_ROOT)/requirements_runtime_manifest.txt

test-home-generative-agent: test-home-generative-agent-deps
	mkdir -p $(TEST_LOG_DIR)
	cd $(HGA_ROOT) && PYTHONPATH=$(CURDIR)/$(HGA_ROOT) $(CURDIR)/$(PYTEST) $(PYTEST_ARGS) tests/custom_components/home_generative_agent > $(CURDIR)/$(TEST_LOG_DIR)/hga-source.log 2>&1; status=$$?; tail -n 40 $(CURDIR)/$(TEST_LOG_DIR)/hga-source.log; exit $$status

# Keep the strict copied-test diagnostic; do not hide existing failures.
test-copied-home-generative-agent: test-home-generative-agent-deps
	mkdir -p $(TEST_LOG_DIR)
	cd $(HGA_ROOT) && PYTHONPATH=$(CURDIR)/$(HGA_ROOT) $(CURDIR)/$(PYTEST) $(PYTEST_ARGS) $(CURDIR)/$(LOCAL_HGA_TESTS) > $(CURDIR)/$(TEST_LOG_DIR)/hga-copied.log 2>&1; status=$$?; tail -n 40 $(CURDIR)/$(TEST_LOG_DIR)/hga-copied.log; exit $$status
42:    def test_native_start_counts_once_and_next_consumes_persisted_permutation(
64:    def test_eof_uses_the_existing_cycle_without_a_new_random_draw(self) -> None:
80:    def test_explicit_start_draws_again_but_preflight_does_not_write_or_draw(
94:    def test_shared_es_counts_and_favorite_are_weights_without_post_sort(self) -> None:
104:    def test_local_alias_stays_first_inside_one_content_position(self) -> None:
123:    def test_failed_preparation_does_not_count_and_does_not_recur_in_cycle(
142:    def test_rejected_open_restores_cycle_and_does_not_count(self) -> None:
160:    def test_excluded_and_cooling_recordings_cannot_enter_automatic_cycle(self) -> None:
173:    def test_policy_migration_keeps_history_and_atomic_native_deduplication(
202:    def test_eof_refills_an_exhausted_unavailable_remainder_within_the_same_request(
225:    def test_native_pause_during_actual_hashing_preserves_the_next_position(
        self.deliver(controller, ended)
        self.assertEqual(controller.status()["source_id"], "b")
        self.assertEqual(controller._policy.shows, {"a": 1})
346:        return {**self._publish(current), "repeat_superseded": True}
355:            return self._publish(current)
384:                return self._publish(latest, error="restore_unconfirmed")
388:        return self._publish(latest)
394:            return self._publish(current)
397:            return self._publish(current, error="foreign_player_active")
406:            return self._publish(current)
408:            return self._publish(current)
413:            return self._publish(latest, error="foreign_player_active")
417:            return self._publish(latest)
426:            return self._publish(latest, error="foreign_player_active")
430:            return self._publish(latest)
551:    def _resume_owned(
591:    def _arm_loop(
741:                    return self._publish(current, error="foreign_player_active")
tests/ekf_appliances/test_universal_remote_dispatch.py:600:                with patch.object(self.controller, "async_prepare", prepare):
tests/ekf_appliances/test_universal_remote_dispatch.py:704:                    patch.object(self.controller, "async_prepare", after_prepare),

exec
/bin/bash -lc 'PYTHONDONTWRITEBYTECODE=1 timeout 60 python3 -m unittest discover -s tests/kodi_fireplace -p test_weighted_cycle.py -v' in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 57ms:
test_eof_refills_an_exhausted_unavailable_remainder_within_the_same_request (test_weighted_cycle.WeightedCycleTests.test_eof_refills_an_exhausted_unavailable_remainder_within_the_same_request) ... {"at": "2026-12-06T19:36:54.885837+00:00", "attempt_id": "04a7b954-b754-4c8c-8e57-5cfa71a99444", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "first", "source_id": "a", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:36:54.886115+00:00", "attempt_id": "04a7b954-b754-4c8c-8e57-5cfa71a99444", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "first", "source_id": "a", "source_kind": "local", "stage": "source_preparation_ready"}
Fireplace native start {"attempt_id": "04a7b954-b754-4c8c-8e57-5cfa71a99444", "duration_seconds": 3154, "event_id": "730984e3-3322-4378-bc68-9dbb2351c441", "expected_duration_seconds": 3154, "outcome": "armed", "reason": "owned_native_start", "request_id": "first"}
{"at": "2026-12-06T19:36:54.890280+00:00", "attempt_id": "e72d4f44-a103-434c-a104-15b57e833254", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "second", "source_id": "b", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:36:54.890553+00:00", "attempt_id": "e72d4f44-a103-434c-a104-15b57e833254", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "second", "source_id": "b", "source_kind": "local", "stage": "source_preparation_ready"}
Fireplace native start {"attempt_id": "e72d4f44-a103-434c-a104-15b57e833254", "duration_seconds": 3154, "event_id": "60e2f285-b9da-4f40-a6b3-c1281648823e", "expected_duration_seconds": 3154, "outcome": "armed", "reason": "owned_native_start", "request_id": "second"}
{"at": "2026-12-06T19:36:54.895078+00:00", "attempt_id": "f8a06728-90bf-4b53-aff0-4413266cebb8", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "auto-2ccabed789d2400d93724ab7cbf1fbc1", "source_id": "c", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:36:54.895108+00:00", "attempt_id": "f8a06728-90bf-4b53-aff0-4413266cebb8", "elapsed_ms": 0, "error": "source_unavailable", "remaining_ms": 666, "request_id": "auto-2ccabed789d2400d93724ab7cbf1fbc1", "source_id": "c", "source_kind": "local", "stage": "source_preparation_failed"}
{"at": "2026-12-06T19:36:54.895610+00:00", "attempt_id": "fa9cd752-6d54-400f-9c83-84c736bc49cd", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "auto-2ccabed789d2400d93724ab7cbf1fbc1", "source_id": "a", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:36:54.895687+00:00", "attempt_id": "fa9cd752-6d54-400f-9c83-84c736bc49cd", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "auto-2ccabed789d2400d93724ab7cbf1fbc1", "source_id": "a", "source_kind": "local", "stage": "source_preparation_ready"}
ok
test_eof_uses_the_existing_cycle_without_a_new_random_draw (test_weighted_cycle.WeightedCycleTests.test_eof_uses_the_existing_cycle_without_a_new_random_draw) ... {"at": "2026-12-06T19:36:54.899579+00:00", "attempt_id": "00b645dd-7ea5-4db9-82b0-cc51e0a47bec", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "first", "source_id": "a", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:36:54.899761+00:00", "attempt_id": "00b645dd-7ea5-4db9-82b0-cc51e0a47bec", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "first", "source_id": "a", "source_kind": "local", "stage": "source_preparation_ready"}
Fireplace native start {"attempt_id": "00b645dd-7ea5-4db9-82b0-cc51e0a47bec", "duration_seconds": 3154, "event_id": "7ea897bd-c89f-4e94-b90d-66939d5e149f", "expected_duration_seconds": 3154, "outcome": "armed", "reason": "owned_native_start", "request_id": "first"}
{"at": "2026-12-06T19:36:54.904109+00:00", "attempt_id": "2d49efeb-c519-4143-a17c-e5bc6b7db04f", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "auto-bed5a4b5326647d5ba9aef39bcf19702", "source_id": "b", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:36:54.904330+00:00", "attempt_id": "2d49efeb-c519-4143-a17c-e5bc6b7db04f", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "auto-bed5a4b5326647d5ba9aef39bcf19702", "source_id": "b", "source_kind": "local", "stage": "source_preparation_ready"}
ok
test_excluded_and_cooling_recordings_cannot_enter_automatic_cycle (test_weighted_cycle.WeightedCycleTests.test_excluded_and_cooling_recordings_cannot_enter_automatic_cycle) ... {"at": "2026-12-06T19:36:54.908434+00:00", "attempt_id": "671be0b9-dad0-45af-ba18-df2e7e6d658c", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "first", "source_id": "a", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:36:54.908641+00:00", "attempt_id": "671be0b9-dad0-45af-ba18-df2e7e6d658c", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "first", "source_id": "a", "source_kind": "local", "stage": "source_preparation_ready"}
Fireplace native start {"attempt_id": "671be0b9-dad0-45af-ba18-df2e7e6d658c", "duration_seconds": 3154, "event_id": "f99bce95-d07a-4bdc-944f-7a096737a62d", "expected_duration_seconds": 3154, "outcome": "armed", "reason": "owned_native_start", "request_id": "first"}
ok
test_explicit_start_draws_again_but_preflight_does_not_write_or_draw (test_weighted_cycle.WeightedCycleTests.test_explicit_start_draws_again_but_preflight_does_not_write_or_draw) ... {"at": "2026-12-06T19:36:54.913405+00:00", "attempt_id": "187e85c7-8733-4f92-acbf-c165f220127d", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "first", "source_id": "a", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:36:54.913577+00:00", "attempt_id": "187e85c7-8733-4f92-acbf-c165f220127d", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "first", "source_id": "a", "source_kind": "local", "stage": "source_preparation_ready"}
{"at": "2026-12-06T19:36:54.917144+00:00", "attempt_id": "181fa6bc-a046-4bb4-8a5c-d9a2921474aa", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "new-cycle", "source_id": "b", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:36:54.917367+00:00", "attempt_id": "181fa6bc-a046-4bb4-8a5c-d9a2921474aa", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "new-cycle", "source_id": "b", "source_kind": "local", "stage": "source_preparation_ready"}
ok
test_failed_preparation_does_not_count_and_does_not_recur_in_cycle (test_weighted_cycle.WeightedCycleTests.test_failed_preparation_does_not_count_and_does_not_recur_in_cycle) ... {"at": "2026-12-06T19:36:54.921259+00:00", "attempt_id": "b9dfde51-980e-4020-867d-f214b1db979b", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "fallback", "source_id": "a", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:36:54.921289+00:00", "attempt_id": "b9dfde51-980e-4020-867d-f214b1db979b", "elapsed_ms": 0, "error": "source_unavailable", "remaining_ms": 666, "request_id": "fallback", "source_id": "a", "source_kind": "local", "stage": "source_preparation_failed"}
{"at": "2026-12-06T19:36:54.921676+00:00", "attempt_id": "df2c99db-7464-48d5-9cb9-359b42d67330", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "fallback", "source_id": "b", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:36:54.921701+00:00", "attempt_id": "df2c99db-7464-48d5-9cb9-359b42d67330", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "fallback", "source_id": "b", "source_kind": "local", "stage": "source_preparation_ready"}
Fireplace native start {"attempt_id": "df2c99db-7464-48d5-9cb9-359b42d67330", "duration_seconds": 3154, "event_id": "b02096f6-d8d0-4b72-8f9a-2f2651ba8eab", "expected_duration_seconds": 3154, "outcome": "armed", "reason": "owned_native_start", "request_id": "fallback"}
{"at": "2026-12-06T19:36:54.925473+00:00", "attempt_id": "73c0f761-90d4-4a10-823f-d0ac63158785", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "next", "source_id": "c", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:36:54.925500+00:00", "attempt_id": "73c0f761-90d4-4a10-823f-d0ac63158785", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "next", "source_id": "c", "source_kind": "local", "stage": "source_preparation_ready"}
ok
test_local_alias_stays_first_inside_one_content_position (test_weighted_cycle.WeightedCycleTests.test_local_alias_stays_first_inside_one_content_position) ... {"at": "2026-12-06T19:36:54.929143+00:00", "attempt_id": "81462d14-2942-414e-8618-5d6ba2d45c9c", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "local-first", "source_id": "local", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:36:54.929171+00:00", "attempt_id": "81462d14-2942-414e-8618-5d6ba2d45c9c", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "local-first", "source_id": "local", "source_kind": "local", "stage": "source_preparation_ready"}
Fireplace native start {"attempt_id": "81462d14-2942-414e-8618-5d6ba2d45c9c", "duration_seconds": 3154, "event_id": "eec0079c-5e41-462d-8e96-a62e574345fe", "expected_duration_seconds": 3154, "outcome": "armed", "reason": "owned_native_start", "request_id": "local-first"}
ok
test_native_pause_during_actual_hashing_preserves_the_next_position (test_weighted_cycle.WeightedCycleTests.test_native_pause_during_actual_hashing_preserves_the_next_position) ... {"at": "2026-12-06T19:36:54.933350+00:00", "attempt_id": "b36c6d05-b901-40a7-b458-9bfb4f016202", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "first", "source_id": "a", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:36:54.933524+00:00", "attempt_id": "b36c6d05-b901-40a7-b458-9bfb4f016202", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "first", "source_id": "a", "source_kind": "local", "stage": "source_preparation_ready"}
Fireplace native start {"attempt_id": "b36c6d05-b901-40a7-b458-9bfb4f016202", "duration_seconds": 3154, "event_id": "1a6fdcb5-7586-46ba-8cc4-2fc009de3dfd", "expected_duration_seconds": 3154, "outcome": "armed", "reason": "owned_native_start", "request_id": "first"}
{"at": "2026-12-06T19:36:54.937932+00:00", "attempt_id": "b7d0023b-dda8-4820-91af-720d073904e9", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "auto-437cd1bf7f5548e6b1fa109cd91bc631", "source_id": "b", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:36:54.938154+00:00", "attempt_id": "b7d0023b-dda8-4820-91af-720d073904e9", "elapsed_ms": 0, "error": "source_resolution_cancelled", "remaining_ms": 666, "request_id": "auto-437cd1bf7f5548e6b1fa109cd91bc631", "source_id": "b", "source_kind": "local", "stage": "source_preparation_failed"}
Fireplace event unavailable (FireplaceError)
{"at": "2026-12-06T19:36:54.939522+00:00", "attempt_id": "df94a87f-7964-4ad8-9c54-aa92ca0543d8", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "auto-9c72af1559904140ab766db57c97fcfb", "source_id": "b", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:36:54.939755+00:00", "attempt_id": "df94a87f-7964-4ad8-9c54-aa92ca0543d8", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "auto-9c72af1559904140ab766db57c97fcfb", "source_id": "b", "source_kind": "local", "stage": "source_preparation_ready"}
ok
test_native_start_counts_once_and_next_consumes_persisted_permutation (test_weighted_cycle.WeightedCycleTests.test_native_start_counts_once_and_next_consumes_persisted_permutation) ... {"at": "2026-12-06T19:36:54.943568+00:00", "attempt_id": "d47daf30-242d-4ab1-9b51-8d07d6c45826", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "first", "source_id": "a", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:36:54.943752+00:00", "attempt_id": "d47daf30-242d-4ab1-9b51-8d07d6c45826", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "first", "source_id": "a", "source_kind": "local", "stage": "source_preparation_ready"}
Fireplace native start {"attempt_id": "d47daf30-242d-4ab1-9b51-8d07d6c45826", "duration_seconds": 3154, "event_id": "5ffc123b-ba15-4abd-8f0a-573338ade02f", "expected_duration_seconds": 3154, "outcome": "armed", "reason": "owned_native_start", "request_id": "first"}
Fireplace native start {"attempt_id": "d47daf30-242d-4ab1-9b51-8d07d6c45826", "duration_seconds": 3154, "event_id": "1deb6f11-4494-4ca1-9bee-29c7eeb4bbe7", "expected_duration_seconds": 3154, "outcome": "ignored", "reason": "start_no_longer_current", "request_id": "first"}
{"at": "2026-12-06T19:36:54.948464+00:00", "attempt_id": "216365cb-3add-4e6c-b2da-d821dc4e283f", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "after-restart", "source_id": "b", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:36:54.948705+00:00", "attempt_id": "216365cb-3add-4e6c-b2da-d821dc4e283f", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "after-restart", "source_id": "b", "source_kind": "local", "stage": "source_preparation_ready"}
Fireplace native start {"attempt_id": "216365cb-3add-4e6c-b2da-d821dc4e283f", "duration_seconds": 3154, "event_id": "c3206299-5bed-4a2a-956a-b5ecffed2018", "expected_duration_seconds": 3154, "outcome": "armed", "reason": "owned_native_start", "request_id": "after-restart"}
{"at": "2026-12-06T19:36:54.952381+00:00", "attempt_id": "d4ecde1c-6445-4fe3-bf61-cc5b8ef5fa10", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "last", "source_id": "c", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:36:54.952619+00:00", "attempt_id": "d4ecde1c-6445-4fe3-bf61-cc5b8ef5fa10", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "last", "source_id": "c", "source_kind": "local", "stage": "source_preparation_ready"}
ok
test_policy_migration_keeps_history_and_atomic_native_deduplication (test_weighted_cycle.WeightedCycleTests.test_policy_migration_keeps_history_and_atomic_native_deduplication) ... ok
test_rejected_open_restores_cycle_and_does_not_count (test_weighted_cycle.WeightedCycleTests.test_rejected_open_restores_cycle_and_does_not_count) ... {"at": "2026-12-06T19:36:54.957277+00:00", "attempt_id": "2ff054c9-eafd-46c5-b2b2-9b92f2d1b877", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "first", "source_id": "a", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:36:54.957450+00:00", "attempt_id": "2ff054c9-eafd-46c5-b2b2-9b92f2d1b877", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "first", "source_id": "a", "source_kind": "local", "stage": "source_preparation_ready"}
{"at": "2026-12-06T19:36:54.960854+00:00", "attempt_id": "2ab99fc7-c875-4fb0-b3c2-a1af01387349", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "rejected", "source_id": "b", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:36:54.961074+00:00", "attempt_id": "2ab99fc7-c875-4fb0-b3c2-a1af01387349", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "rejected", "source_id": "b", "source_kind": "local", "stage": "source_preparation_ready"}
{"at": "2026-12-06T19:36:54.961662+00:00", "cause_class": null, "elapsed_ms": 0, "error_class": "RpcNotDispatchedError", "error_code": null, "lease_phase": "looping", "method": "Player.Open", "phase": "open_dispatch", "remaining_ms": 999, "stage": "native_startup_failed"}
ok
test_shared_es_counts_and_favorite_are_weights_without_post_sort (test_weighted_cycle.WeightedCycleTests.test_shared_es_counts_and_favorite_are_weights_without_post_sort) ... {"at": "2026-12-06T19:36:54.963086+00:00", "attempt_id": "b3c4eb80-ea2b-47f7-845b-174b54869555", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "weighted", "source_id": "rare", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:36:54.963257+00:00", "attempt_id": "b3c4eb80-ea2b-47f7-845b-174b54869555", "elapsed_ms": 0, "error": null, "remaining_ms": 666, "request_id": "weighted", "source_id": "rare", "source_kind": "local", "stage": "source_preparation_ready"}
ok

----------------------------------------------------------------------
Ran 11 tests in 0.082s

OK

exec
/bin/bash -lc 'PYTHONDONTWRITEBYTECODE=1 timeout 60 python3 -m unittest discover -s tests/kodi_fireplace -p test_preparation_budget.py -q' in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 0ms:
{"at": "2026-12-06T19:37:02.888734+00:00", "attempt_id": "538d5c6c-ba43-4c4c-8f2e-1e1fe18aa87f", "elapsed_ms": 0, "error": null, "remaining_ms": 45000, "request_id": "online-after-local-unavailable", "source_id": "youtube-0", "source_kind": "youtube", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:02.889067+00:00", "attempt_id": "538d5c6c-ba43-4c4c-8f2e-1e1fe18aa87f", "elapsed_ms": 45000, "error": "source_resolution_timeout", "remaining_ms": 0, "request_id": "online-after-local-unavailable", "source_id": "youtube-0", "source_kind": "youtube", "stage": "source_preparation_failed"}
{"at": "2026-12-06T19:37:02.889503+00:00", "attempt_id": "30b80241-99bf-424e-b502-f386be42a2a2", "elapsed_ms": 0, "error": null, "remaining_ms": 10000, "request_id": "online-after-local-unavailable", "source_id": "youtube-1", "source_kind": "youtube", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:02.889630+00:00", "attempt_id": "30b80241-99bf-424e-b502-f386be42a2a2", "elapsed_ms": 10000, "error": "source_resolution_timeout", "remaining_ms": 0, "request_id": "online-after-local-unavailable", "source_id": "youtube-1", "source_kind": "youtube", "stage": "source_preparation_failed"}
{"at": "2026-12-06T19:37:02.890017+00:00", "attempt_id": "560fa498-ceaa-4065-ac80-a75511d2702c", "elapsed_ms": 0, "error": null, "remaining_ms": 42000, "request_id": "online-after-local-unavailable", "source_id": "local-fallback", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:02.890161+00:00", "attempt_id": "560fa498-ceaa-4065-ac80-a75511d2702c", "elapsed_ms": 0, "error": "source_unavailable", "remaining_ms": 42000, "request_id": "online-after-local-unavailable", "source_id": "local-fallback", "source_kind": "local", "stage": "source_preparation_failed"}
{"at": "2026-12-06T19:37:02.890881+00:00", "attempt_id": "7c38bc61-10fc-4150-9bad-3e3b76c901fb", "elapsed_ms": 0, "error": null, "remaining_ms": 42000, "request_id": "online-after-local-unavailable", "source_id": "youtube-2", "source_kind": "youtube", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:02.890990+00:00", "attempt_id": "7c38bc61-10fc-4150-9bad-3e3b76c901fb", "elapsed_ms": 2000, "error": null, "remaining_ms": 40000, "request_id": "online-after-local-unavailable", "source_id": "youtube-2", "source_kind": "youtube", "stage": "source_preparation_ready"}
{"at": "2026-12-06T19:37:02.892940+00:00", "attempt_id": "b2bd9306-a629-4fbe-9212-aff7290826d4", "elapsed_ms": 0, "error": null, "remaining_ms": 45000, "request_id": "cold-fallback", "source_id": "youtube-0", "source_kind": "youtube", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:02.893226+00:00", "attempt_id": "b2bd9306-a629-4fbe-9212-aff7290826d4", "elapsed_ms": 45000, "error": "source_resolution_timeout", "remaining_ms": 0, "request_id": "cold-fallback", "source_id": "youtube-0", "source_kind": "youtube", "stage": "source_preparation_failed"}
{"at": "2026-12-06T19:37:02.893618+00:00", "attempt_id": "6ff23e73-b5fe-4141-9c76-1c6b468e85c8", "elapsed_ms": 0, "error": null, "remaining_ms": 45000, "request_id": "cold-fallback", "source_id": "youtube-1", "source_kind": "youtube", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:02.893817+00:00", "attempt_id": "6ff23e73-b5fe-4141-9c76-1c6b468e85c8", "elapsed_ms": 40000, "error": null, "remaining_ms": 5000, "request_id": "cold-fallback", "source_id": "youtube-1", "source_kind": "youtube", "stage": "source_preparation_ready"}
{"at": "2026-12-06T19:37:02.895628+00:00", "attempt_id": "96e34c71-fec9-41ac-8889-dd8504ba05cd", "elapsed_ms": 0, "error": null, "remaining_ms": 45000, "request_id": "preferred-online-outage", "source_id": "youtube-0", "source_kind": "youtube", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:02.895915+00:00", "attempt_id": "96e34c71-fec9-41ac-8889-dd8504ba05cd", "elapsed_ms": 45000, "error": "source_resolution_timeout", "remaining_ms": 0, "request_id": "preferred-online-outage", "source_id": "youtube-0", "source_kind": "youtube", "stage": "source_preparation_failed"}
{"at": "2026-12-06T19:37:02.896497+00:00", "attempt_id": "a90a0cec-d9eb-4348-8057-f4a51f3ef2b4", "elapsed_ms": 0, "error": null, "remaining_ms": 10000, "request_id": "preferred-online-outage", "source_id": "youtube-1", "source_kind": "youtube", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:02.896588+00:00", "attempt_id": "a90a0cec-d9eb-4348-8057-f4a51f3ef2b4", "elapsed_ms": 10000, "error": "source_resolution_timeout", "remaining_ms": 0, "request_id": "preferred-online-outage", "source_id": "youtube-1", "source_kind": "youtube", "stage": "source_preparation_failed"}
{"at": "2026-12-06T19:37:02.896973+00:00", "attempt_id": "5eeaeeca-d6d5-496c-872b-4de878be133b", "elapsed_ms": 0, "error": null, "remaining_ms": 42000, "request_id": "preferred-online-outage", "source_id": "local-fallback", "source_kind": "local", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:02.897172+00:00", "attempt_id": "5eeaeeca-d6d5-496c-872b-4de878be133b", "elapsed_ms": 0, "error": null, "remaining_ms": 42000, "request_id": "preferred-online-outage", "source_id": "local-fallback", "source_kind": "local", "stage": "source_preparation_ready"}
{"at": "2026-12-06T19:37:02.898989+00:00", "attempt_id": "1223f0bb-a656-4930-b200-ea5c9e33b356", "elapsed_ms": 0, "error": null, "remaining_ms": 45000, "request_id": "bounded-cold-sources", "source_id": "youtube-0", "source_kind": "youtube", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:02.899273+00:00", "attempt_id": "1223f0bb-a656-4930-b200-ea5c9e33b356", "elapsed_ms": 45000, "error": "source_resolution_timeout", "remaining_ms": 0, "request_id": "bounded-cold-sources", "source_id": "youtube-0", "source_kind": "youtube", "stage": "source_preparation_failed"}
{"at": "2026-12-06T19:37:02.899671+00:00", "attempt_id": "7238c0cc-4321-4e2f-9a47-51d219e512d4", "elapsed_ms": 0, "error": null, "remaining_ms": 12000, "request_id": "bounded-cold-sources", "source_id": "youtube-1", "source_kind": "youtube", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:02.899769+00:00", "attempt_id": "7238c0cc-4321-4e2f-9a47-51d219e512d4", "elapsed_ms": 12000, "error": "source_resolution_timeout", "remaining_ms": 0, "request_id": "bounded-cold-sources", "source_id": "youtube-1", "source_kind": "youtube", "stage": "source_preparation_failed"}
{"at": "2026-12-06T19:37:02.903422+00:00", "attempt_id": "8f7cd36c-872e-4e60-a2d6-d81d0bd5e53c", "elapsed_ms": 0, "error": null, "remaining_ms": 45000, "request_id": "cancel-cold-preparation", "source_id": "youtube-0", "source_kind": "youtube", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:02.903884+00:00", "attempt_id": "8f7cd36c-872e-4e60-a2d6-d81d0bd5e53c", "elapsed_ms": 25000, "error": "source_resolution_cancelled", "remaining_ms": 20000, "request_id": "cancel-cold-preparation", "source_id": "youtube-0", "source_kind": "youtube", "stage": "source_preparation_failed"}
{"at": "2026-12-06T19:37:02.905079+00:00", "attempt_id": "b7ddbff0-a583-4869-8f09-fb8e6b12e90c", "elapsed_ms": 0, "error": null, "remaining_ms": 45000, "request_id": "cold-source", "source_id": "youtube-0", "source_kind": "youtube", "stage": "source_preparation_started"}
{"at": "2026-12-06T19:37:02.905310+00:00", "attempt_id": "b7ddbff0-a583-4869-8f09-fb8e6b12e90c", "elapsed_ms": 30000, "error": null, "remaining_ms": 15000, "request_id": "cold-source", "source_id": "youtube-0", "source_kind": "youtube", "stage": "source_preparation_ready"}
----------------------------------------------------------------------
Ran 9 tests in 0.028s

OK

exec
/bin/bash -lc "cat /home/ultra/.codex/skills/task-completion-selfcheck/SKILL.md; sed -n '545,650p' scripts/host/ha_kodi_fireplace.py; sed -n '275,345p' tests/kodi_fireplace/test_preparation_budget.py; git diff --numstat" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 0ms:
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
        if self._owner or proof.get("stopped") is not True:
            error_message = "previous_owner_pending"
            raise FireplaceError(error_message)
        self.replacement_idle_repeat = proof["repeat"]
        return None, None

    def _resume_owned(
        self, deadline: float, *, force_new: bool
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        if not self._owner:
            return None, None
        if force_new and self._owned_repeat() != self._repeat_mode:
            return self._release_previous_repeat(deadline)
        opened, proof = self._existing_observation(deadline)
        if (
            opened is None
            and proof.get("error") == "foreign_player_active"
            and self._only_audio_active(deadline)
        ):
            opened = self._open_confirmed(deadline)
            proof = self._observe(deadline)
        if force_new and opened is None and proof["state"] in {"playing", "paused"}:
            # Explicit replacement retains the existing prior-repeat lease.
            # The callback atomically records the pending source before Open.
            opened = self._open_confirmed(deadline)
            proof = self._observe(deadline)
        if opened is not None and proof.get("repeat_superseded") is True:
            return opened, proof
        if proof["state"] == "paused":
            self._rpc("Player.PlayPause", {"playerid": 1, "play": True}, deadline)
            proof = self._observe(deadline)
        if proof["state"] == "playing":
            return opened, proof
        if self._owner:
            error_message = "previous_owner_pending"
            raise FireplaceError(error_message)
        return opened, None

    def _prior_mode(self, deadline: float) -> str:
        try:
            previous = self._read(deadline)
            return previous["repeat"] if previous["repeat"] in MODES else "off"
        # An unavailable callback cannot supply a reliable prior repeat mode.
        except Exception:  # noqa: BLE001
            return "off"

    def _arm_loop(
        self, current: dict[str, Any], prior: str, deadline: float
    ) -> dict[str, Any]:
        prior = current["repeat"] if current["repeat"] in MODES else prior
        receipt = {
            "version": 1,
            "token": uuid4().hex,
            "prior_repeat": prior,
            "repeat_mode": self._repeat_mode,
            "phase": "armed",
        }
        self._startup_phase = "arm_persist"
        self._persist(receipt)
        self._owner = receipt
        # Keep validation inside the shared pre-mutation lease cleanup boundary.
        try:
            self._startup_phase = "arm_validation"
            latest = self._read(deadline)
            if (
                not latest["foreign_player"]
                and latest["file_matches"]
                and latest["repeat"] != current["repeat"]
            ):
                return self._repeat_superseded(latest)
            if (
                latest["foreign_player"]
                or not latest["file_matches"]
                or latest["speed"] <= 0
                or latest["repeat"] != current["repeat"]
            ):
                error_message = "content_changed"
                raise FireplaceError(error_message)  # noqa: TRY301
        except Exception:
            # No repeat mutation has been sent. A failed/expired durable arm
            # must not leave a receipt that can later reclaim unrelated repeat.
            self._forget()
            raise
        try:
            self._startup_phase = "repeat_dispatch"
            self._rpc(
                "Player.SetRepeat",
                {"playerid": 1, "repeat": self._repeat_mode},
                deadline,
            )
        except RpcNotDispatchedError:
            self._forget()
            raise
        self._startup_phase = "repeat_proof"
        proof = self._observe(deadline)
        if proof.get("repeat_superseded") is True:
            return proof
        self.start_monitor()
        if proof["state"] != "playing":
            error_message = "loop_unconfirmed"
            raise FireplaceError(error_message)
        return proof

    def _startup_failure(self, error: Exception, deadline: float) -> None:
        """Record only fixed phase labels, codes and types, never payloads."""
        now = time.monotonic()
        try:
            with self.assertRaisesRegex(fixtures.fireplace.FireplaceError, "cancelled"):
                controller.start("cancel-cold-preparation")
        finally:
            if stopper is not None:
                stopper.join(timeout=3)
        self.assertEqual([], errors)
        self.assertEqual(1, len(stopped))
        self.assertEqual("idle", stopped[0]["state"])
        self.assertLess(self.clock.now, 145.0)
        self.assertTrue(all(process.reaped for process in self.processes))
        self.assertFalse(any(method == "Player.Open" for method, _ in self.kodi.calls))

    def test_source_diagnostics_do_not_expose_private_target(self) -> None:
        self.delays = [0.0]
        controller = self.controller()
        logs = io.StringIO()
        with redirect_stderr(logs):
            self.assert_playing_once(controller, "safe-source-diagnostics")
        events = [json.loads(line) for line in logs.getvalue().splitlines()]
        self.assertEqual(
            ["source_preparation_started", "source_preparation_ready"],
            [event["stage"] for event in events],
        )
        self.assertEqual("youtube-0", events[0]["source_id"])
        self.assertNotIn(str(self.media), logs.getvalue())


class ProviderDiagnosticsCases(unittest.TestCase):
    """Report the network boundary without logging its private request."""

    def test_provider_request_logs_safe_stage_and_duration(self) -> None:
        module = load_resolver()
        messages: list[str] = []
        log = SimpleNamespace(write=messages.append)
        video_id = "abcdefghij0"

        def responses(_video_id, *, opener) -> Any:
            payload = opener(
                "https://www.youtube.com/private?signed=never-log-this",
                b"private-request",
                {"Authorization": "private-header"},
                15,
            )
            yield json.loads(payload), "fixture"

        inner = SimpleNamespace(player_responses=responses)
        raw = {
            "playabilityStatus": {"status": "OK"},
            "videoDetails": {"videoId": video_id},
        }
        with (
            patch.object(module, "smarttube_modules", return_value=(inner, None)),
            patch.object(
                module, "urlopen", return_value=io.BytesIO(json.dumps(raw).encode())
            ),
            patch.object(
                module,
                "build_smarttube_response",
                return_value={"width": 1920, "height": 1080},
            ),
        ):
            result = module.prepare_smarttube(video_id, fixtures.ROOT, log)
        self.assertEqual(1080, result["height"])
        self.assertTrue(
            any("player_request_started" in message for message in messages)
        )
        self.assertTrue(
            any("player_request_received" in message for message in messages)
        )
        self.assertTrue(any("elapsed_ms=" in message for message in messages))
115	70	scripts/host/ha_kodi_fireplace_rotation.py

codex
No actionable findings in the supplied diff.

Checked concrete failure modes:

- **Exhausted cycle with unavailable footage:** fallback refills the cycle while retaining attempted-content exclusions and the original deadline.
- **Resolver timeouts and local fallback:** moving a local candidate forward preserves untried online candidates; timeout reporting remains correct.
- **Pause/stop during preparation:** cancellation propagates before consuming the recording’s queue position or dispatching playback.
- **Duplicate dispatch and concurrent launches:** attempt tracking remains request-local and shared across both passes; existing launch admission and locking remain intact.
- **Weighted-order regression:** history ordering still occurs before weighted selection, preserving favorite and rarely-shown weighting.
- **Cross-file contract drift:** traced `_open_owned()` through the owner’s `start()` paths; successful calls return dictionaries, so the new `None` failure sentinel does not discard a valid result.

Validation: all **20 tests passed** across `test_weighted_cycle.py` and `test_preparation_budget.py`. No files edited.
tokens used
60,144

---

## Sol-quality [quality] [ok]

`/home/ultra/.local/bin/codex exec -s read-only -C /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206 --ephemeral -m gpt-6.1-sol -c model_reasoning_effort="high" -`

No actionable findings in the supplied diff.

Checked these concrete failure modes:

- **Alias fallback and local-source reordering:** the remainder is sliced after reordering; failed preparation preserves remaining aliases, while dispatched content is skipped.
- **Pause/stop during preparation:** cancellation still propagates before consuming the cycle position. Existing cancellation and dispatch-boundary tests passed.
- **Exhausted first pass:** attempted identities remain shared across passes, preventing retries of the same footage.
- **Timeout followed by failed playback:** timeout/opened flags accumulate across passes, preserving error classification and the original deadline.
- **Weighted-order regression:** shuffle, history tie-breaking, weights, and returned order remain unchanged.
- **Empty/ineligible candidates and preparation/open errors:** old and new implementations produced identical results, exceptions, and side-effect traces.

Verification: **32 regression tests passed**; **3,064 old/new differential scenarios** with injected failures, deadline advances, and cancellation produced identical behavior.

stderr:
OpenAI Codex v0.163.0
--------
workdir: /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
model: gpt-6.1-sol
provider: openai
approval: on-request
sandbox: read-only
reasoning effort: high
reasoning summaries: none
session id: 01a24cda-fb1d-7812-a198-70d113ee34ec
--------
user
Review this uncommitted git diff for bugs, regressions, security issues, and missing tests. Before concluding the diff is fine, actively try to find a way it is WRONG: walk through concrete failure scenarios (edge cases, concurrent access, malformed or adversarial input, a caller/integration point you haven't traced) and genuinely attempt to break the change, rather than skimming it for obviously bad code. Only report 'no issues' after you have tried specific scenarios and failed to break it — a skim is not a review.

Every verdict must show that work, not just an opinion:
- A FINDING must cite file:line and describe a concrete failure scenario — the input or state that triggers it and what goes wrong.
- A CLEAN verdict (no findings) must explicitly state which specific failure modes you checked and why each is ruled out, e.g. 'checked: race condition on concurrent writes to X — none found, guarded by a lock at Y; checked: injection via the user-supplied Z — sanitized before use at W'. A bare 'looks good' or 'no issues found' with no such statement is not an acceptable answer.

Return only actionable findings (or the clean-verdict statement above). Do not edit files.

Additional focus selected for this diff:
- Focus specifically on CORRECTNESS: logic bugs, regressions, edge cases, null/undefined handling, async/await and race conditions, off-by-one errors, and incorrect control flow. Skip style and naming.

Focus specifically on CODE QUALITY: readability, naming, duplication, code smells, and idiomatic use of the language/framework. Suggest concrete, actionable cleanups.

Use high reasoning effort.

```diff
diff --git a/scripts/host/ha_kodi_fireplace_rotation.py b/scripts/host/ha_kodi_fireplace_rotation.py
index 5247b22..3d38d20 100644
--- a/scripts/host/ha_kodi_fireplace_rotation.py
+++ b/scripts/host/ha_kodi_fireplace_rotation.py
@@ -113,6 +113,15 @@ def catalog(
     return result
 
 
+class _CandidateAttempts:
+    """Retain attempted and dispatched footage across the two launch passes."""
+
+    def __init__(self) -> None:
+        """Start with no footage prepared or dispatched for this request."""
+        self.dispatched: set[str] = set()
+        self.attempted: set[str] = set()
+
+
 class SourceUnavailableError(Exception):
     """Preparation failed without sending a playback command."""
 
@@ -1067,6 +1076,31 @@ class RotatingFireplaceController(_events.FireplaceEvents):
         favorite = self._policy.preferences.get(content, default) == "favorite"
         return 2.0 if favorite else 1.0
 
+    def _draw_cycle(self, contents: list[str]) -> list[str]:
+        """Draw the shared weighted order without reordering its result."""
+        rows = [{"content_id": content} for content in contents]
+        if self._shuffle is not None:
+            self._shuffle(rows)
+        # History only breaks exactly equal ES keys. Never sort the weighted
+        # result: doing so would erase the shared rarely-shown preference.
+        rows.sort(
+            key=lambda row: (
+                row["content_id"] in self._policy.history,
+                self._policy.history.get(row["content_id"], 0),
+            )
+        )
+        options = {"draw": self._draw} if self._draw is not None else {}
+        ranked = _ambient.weighted_order(
+            rows,
+            self._policy.shows,
+            identity=lambda row: row["content_id"],
+            multipliers={
+                content: self._content_multiplier(content) for content in contents
+            },
+            **options,
+        )
+        return [row["content_id"] for row in ranked]
+
     def _cycle_candidates(
         self, *, new_cycle: bool, excluded: set[str] | None = None
     ) -> list[dict[str, Any]]:
@@ -1079,28 +1113,7 @@ class RotatingFireplaceController(_events.FireplaceEvents):
             return []
         remaining = [content for content in self._policy.cycle if content in groups]
         if new_cycle or not remaining:
-            rows = [{"content_id": content} for content in groups]
-            if self._shuffle is not None:
-                self._shuffle(rows)
-            # History only breaks exactly equal ES keys. Never sort the weighted
-            # result: doing so would erase the shared rarely-shown preference.
-            rows.sort(
-                key=lambda row: (
-                    row["content_id"] in self._policy.history,
-                    self._policy.history.get(row["content_id"], 0),
-                )
-            )
-            options = {"draw": self._draw} if self._draw is not None else {}
-            ranked = _ambient.weighted_order(
-                rows,
-                self._policy.shows,
-                identity=lambda row: row["content_id"],
-                multipliers={
-                    content: self._content_multiplier(content) for content in groups
-                },
-                **options,
-            )
-            remaining = [row["content_id"] for row in ranked]
+            remaining = self._draw_cycle(list(groups))
         self._check_cancelled()
         if remaining != self._policy.cycle:
             self._policy.replace_cycle(remaining)
@@ -1464,6 +1477,73 @@ class RotatingFireplaceController(_events.FireplaceEvents):
             return local, None
         return source, None
 
+    def _prepare_candidate(
+        self,
+        source: dict[str, Any],
+        request: dict[str, Any],
+        deadline: float,
+        resolve_until: float | None,
+        remaining: list[dict[str, Any]],
+    ) -> tuple[dict[str, Any] | None, bool]:
+        """Prepare one alias, preserving its queue position when intent changes."""
+        try:
+            self._prepare(source, request, deadline, resolve_until=resolve_until)
+            return self._open_owned(deadline), False
+        except SourceUnavailable as error:
+            # A pause or seek may cancel the actual local digest or resolver.
+            # That is not evidence that this recording failed.
+            self._check_cancelled()
+            resolution_timed_out = isinstance(error, SourceResolutionTimeoutError)
+            self._cancel_attempt()
+            if not any(
+                item["content_id"] == source["content_id"] for item in remaining
+            ):
+                self._policy.consume(source["content_id"])
+            return None, resolution_timed_out
+
+    def _run_candidate_pass(
+        self,
+        candidates: list[dict[str, Any]],
+        request: dict[str, Any],
+        starting: dict[str, Any],
+        deadline: float,
+        attempts: _CandidateAttempts,
+    ) -> tuple[dict[str, Any] | None, bool, bool]:
+        """Try one finite candidate list within the original launch deadline."""
+        resolution_timed_out = opened_source = False
+        for index in range(len(candidates)):
+            source = candidates[index]
+            self._check_cancelled()
+            if time.monotonic() >= deadline:
+                break
+            if source["content_id"] in attempts.dispatched or not self._policy.eligible(
+                source, cooldown=self._automatic_epoch is not None
+            ):
+                continue
+            source, resolve_until = self._preparation_slot(
+                candidates, index, attempts.dispatched, deadline
+            )
+            attempts.attempted.add(source["content_id"])
+            opened, timed_out = self._prepare_candidate(
+                source, request, deadline, resolve_until, candidates[index + 1 :]
+            )
+            resolution_timed_out |= timed_out
+            if opened is None:
+                continue
+            opened_source = True
+            attempts.dispatched.add(source["content_id"])
+            value = self._await_progress(
+                opened,
+                deadline,
+                final=not self._has_remaining_candidate(
+                    candidates[index + 1 :], attempts.dispatched
+                ),
+            )
+            if value is not None:
+                return value, resolution_timed_out, opened_source
+            self._publish(starting)
+        return None, resolution_timed_out, opened_source
+
     def _run_candidates(
         self,
         candidates: list[dict[str, Any]],
@@ -1472,62 +1552,27 @@ class RotatingFireplaceController(_events.FireplaceEvents):
         deadline: float,
     ) -> dict[str, Any]:
         resolution_timed_out = opened_source = False
-        dispatched_content, attempted_content = set(), set()
+        attempts = _CandidateAttempts()
         candidates = list(candidates)
         # One exhausted remainder may lead to one fresh full draw. Both passes
         # retain the original deadline and never retry attempted footage.
         for cycle_pass in range(2):
-            for index in range(len(candidates)):
-                source = candidates[index]
-                self._check_cancelled()
-                if time.monotonic() >= deadline:
-                    break
-                if source[
-                    "content_id"
-                ] in dispatched_content or not self._policy.eligible(
-                    source, cooldown=self._automatic_epoch is not None
-                ):
-                    continue
-                source, resolve_until = self._preparation_slot(
-                    candidates, index, dispatched_content, deadline
-                )
-                attempted_content.add(source["content_id"])
-                try:
-                    self._prepare(
-                        source, request, deadline, resolve_until=resolve_until
-                    )
-                    opened = self._open_owned(deadline)
-                except SourceUnavailable as error:
-                    # A pause or seek may cancel the actual local digest or
-                    # resolver. That is not evidence that this recording failed.
-                    self._check_cancelled()
-                    resolution_timed_out |= isinstance(
-                        error, SourceResolutionTimeoutError
-                    )
-                    self._cancel_attempt()
-                    if not any(
-                        item["content_id"] == source["content_id"]
-                        for item in candidates[index + 1 :]
-                    ):
-                        self._policy.consume(source["content_id"])
-                    continue
-                opened_source = True
-                dispatched_content.add(source["content_id"])
-                value = self._await_progress(
-                    opened,
-                    deadline,
-                    final=not self._has_remaining_candidate(
-                        candidates[index + 1 :], dispatched_content
-                    ),
-                )
-                if value is not None:
-                    return value
-                self._publish(starting)
+            value, timed_out, opened = self._run_candidate_pass(
+                candidates,
+                request,
+                starting,
+                deadline,
+                attempts,
+            )
+            resolution_timed_out |= timed_out
+            opened_source |= opened
+            if value is not None:
+                return value
             self._check_cancelled()
             if cycle_pass or time.monotonic() >= deadline:
                 break
             candidates = self._cycle_candidates(
-                new_cycle=False, excluded=attempted_content
+                new_cycle=False, excluded=attempts.attempted
             )
             if not candidates:
                 break

```
warning: Codex could not find bubblewrap on PATH. Install bubblewrap with your OS package manager. See the sandbox prerequisites: https://developers.openai.com/codex/concepts/sandboxing#prerequisites. Codex will use the bundled bubblewrap in the meantime.
2026-12-06T19:35:50.274067Z ERROR rmcp::transport::worker: worker quit with fatal: Transport channel closed, when AuthRequired(AuthRequiredError { www_authenticate_header: "Bearer realm=\"OAuth\", resource_metadata=\"https://mcp.notion.com/.well-known/oauth-protected-resource/mcp\", scope=\"default\"" })
2026-12-06T19:35:50.438025Z ERROR rmcp::transport::worker: worker quit with fatal: Transport channel closed, when AuthRequired(AuthRequiredError { www_authenticate_header: "Bearer error=\"invalid_token\", error_description=\"No authorization provided\", resource_metadata=\"https://mcp.neon.tech/.well-known/oauth-protected-resource/mcp\"" })
codex
I’ll compare the diff with the surrounding launch and retry logic, then check alias fallback, cancellation, deadline handling, and state carried between passes.
exec
/bin/bash -lc 'cat /home/ultra/.codex/skills/adversarial-verification/SKILL.md /home/ultra/.codex/skills/delegate-work-to-subagents/SKILL.md /home/ultra/.codex/skills/gan-critic-loop/SKILL.md' in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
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
name: gan-critic-loop
description: Use when an agent generates work and then judges its own quality — code review, output verification, "is this good enough". The generator and the critic must be separate agents/models; self-evaluation is biased and passes its own mistakes.
---

# Separate the worker from the critic

A model evaluating its own output is grading its own homework. It shares the same
blind spots that produced the work, so it systematically misses the same mistakes and
rates its output higher than an independent judge would. To get an honest verdict, the
critic must be a *different* agent — ideally a different model.

## Rule

- The agent that **produces** the work and the agent that **judges** it are
  distinct. Don't ask one model "is your answer correct?" and trust the yes.
- For meaningful checks, use a *different model* as the critic — different training,
  different blind spots, so it catches what the generator can't see in itself.
- For high-stakes calls, use **several** critics and look at where they agree and
  disagree (a quorum), rather than trusting any single verdict.
- Treat the critic's feedback as peer review, not gospel: verify its claims, push
  back on the ones that are wrong. (See `requesting-code-review` /
  `receiving-code-review` if available.)

## Where this applies

- **Code review before merge** — a separate review model on the diff, not the author
  re-reading their own work. See the `review` CLI and `pre-commit-gate`.
- **Visual verification** — a vision model judging a render the generator produced.
  See `visual-proof-cycle`.
- **Brainstorming / design** — rotating expert personas critiquing each other beats
  one model arguing with itself.

## Why

The whole value of review is an outside perspective. Self-review keeps the
perspective inside, where the bug already hid. Separating worker and critic is the
cheapest way to import a perspective the generator structurally cannot have.

exec
/bin/bash -lc "git status --short; git diff --stat; sed -n '1390,1640p' scripts/host/ha_kodi_fireplace_rotation.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 0ms:
M  .github/workflows/discover-fireplace-media.yml
M  .github/workflows/kodi-phone-artifact.yml
A  docs/ambient-media-selection.md
M  docs/fireplace-discovery.md
M  docs/living-room-fireplace.md
A  packages/ambient_media.yaml
M  packages/living_room_fireplace.yaml
M  scripts/ci/discover_fireplace_media.py
M  scripts/ci/phone_runtime_artifact.py
A  scripts/ha/morskie_svinki_na_proektore.json
A  scripts/host/guinea_pig_discover.py
M  scripts/host/ha-host-actions.py
A  scripts/host/ha_host_ambient_media.py
M  scripts/host/ha_host_bundle.py
M  scripts/host/ha_host_fireplace.py
M  scripts/host/ha_host_http.py
M  scripts/host/ha_kodi_fireplace_events.py
M  scripts/host/ha_kodi_fireplace_policy.py
MM scripts/host/ha_kodi_fireplace_rotation.py
M  tests/ekf_appliances/test_host_publication_contract.py
A  tests/fireplace_media/fixtures/guinea-pig-playback-before.json
M  tests/fireplace_media/test_discover_fireplace_media.py
A  tests/fireplace_media/test_shared_discovery.py
A  tests/kodi_fireplace/test_ambient_order.py
A  tests/kodi_fireplace/test_fresh_status.py
M  tests/kodi_fireplace/test_phone_native_boundaries.py
M  tests/kodi_fireplace/test_user_selected_catalog.py
A  tests/kodi_fireplace/test_weighted_cycle.py
A  tests/kodi_fireplace_ha/test_fresh_status_rest.py
A  tests/kodi_fireplace_ha/test_guinea_pig_playback.py
 scripts/host/ha_kodi_fireplace_rotation.py | 185 ++++++++++++++++++-----------
 1 file changed, 115 insertions(+), 70 deletions(-)
        self, proof: dict[str, Any], deadline: float, *, final: bool = False
    ) -> dict[str, Any] | None:
        now = time.monotonic()
        # Reserve time for fallback only while another candidate remains.
        progress_deadline = (
            deadline if final else min(deadline, now + max(3.0, (deadline - now) / 2))
        )
        while time.monotonic() < progress_deadline:
            self._require_progress_ownership(proof)
            self._check_cancelled()
            value = self._proof(proof)
            if (
                value["state"] == "playing"
                and value["progressing"]
                and self._matched is self._pending
            ):
                self._promote()
                with self._cancel_lock:
                    self._check_cancelled()
                    self._publish(value)
                self.start_monitor()
                return value
            if self._closing.wait(self._poll):
                error_message = "cancelled"
                raise self.Error(error_message)
            proof = self._owner.observe(deadline=progress_deadline)
        self._require_progress_ownership(proof)
        self._cancel_attempt()
        try:
            stopped = self._owner.stop(deadline=deadline + 8.0)
        except Exception as error:
            error_message = "stop_unconfirmed"
            raise self.Error(error_message) from error
        if self._release_superseded(stopped):
            error_message = "playback_changed"
            raise self.Error(error_message)
        if stopped["owned"] or stopped.get("stopped") is not True:
            error_message = "stop_unconfirmed"
            raise self.Error(error_message)
        self._fallback_repeat = stopped["repeat"]
        # This exact dispatched replacement is now confirmed stopped. A fallback
        # must guard that idle/repeat proof, not the file it already replaced.
        self._required_file = None
        self._active = self._pending = None
        self._store()
        return None

    def _has_remaining_candidate(
        self, candidates: list[dict[str, Any]], dispatched: set[str]
    ) -> bool:
        """Count further recordings while retaining aliases before dispatch."""
        return any(
            source["content_id"] not in dispatched
            and self._policy.eligible(
                source, cooldown=self._automatic_epoch is not None
            )
            for source in candidates
        )

    def _preparation_slot(
        self,
        candidates: list[dict[str, Any]],
        index: int,
        dispatched: set[str],
        deadline: float,
    ) -> tuple[dict[str, Any], float | None]:
        """Reserve a normal preparation allowance for an eligible local fallback."""
        source = candidates[index]
        if source["kind"] == "local":
            return source, None
        for local_index in range(index + 1, len(candidates)):
            local = candidates[local_index]
            if (
                local["kind"] != "local"
                or local["content_id"] in dispatched
                or not self._policy.eligible(
                    local, cooldown=self._automatic_epoch is not None
                )
            ):
                continue
            reserve = min(SOURCE_PREPARATION_TIMEOUT, self._timeout / 2)
            fallback_start = deadline - reserve
            if time.monotonic() < fallback_start:
                return source, fallback_start
            # Try the local source now without discarding untried online sources;
            # they can still succeed if this local file is missing or has changed.
            candidates.insert(index, candidates.pop(local_index))
            return local, None
        return source, None

    def _prepare_candidate(
        self,
        source: dict[str, Any],
        request: dict[str, Any],
        deadline: float,
        resolve_until: float | None,
        remaining: list[dict[str, Any]],
    ) -> tuple[dict[str, Any] | None, bool]:
        """Prepare one alias, preserving its queue position when intent changes."""
        try:
            self._prepare(source, request, deadline, resolve_until=resolve_until)
            return self._open_owned(deadline), False
        except SourceUnavailable as error:
            # A pause or seek may cancel the actual local digest or resolver.
            # That is not evidence that this recording failed.
            self._check_cancelled()
            resolution_timed_out = isinstance(error, SourceResolutionTimeoutError)
            self._cancel_attempt()
            if not any(
                item["content_id"] == source["content_id"] for item in remaining
            ):
                self._policy.consume(source["content_id"])
            return None, resolution_timed_out

    def _run_candidate_pass(
        self,
        candidates: list[dict[str, Any]],
        request: dict[str, Any],
        starting: dict[str, Any],
        deadline: float,
        attempts: _CandidateAttempts,
    ) -> tuple[dict[str, Any] | None, bool, bool]:
        """Try one finite candidate list within the original launch deadline."""
        resolution_timed_out = opened_source = False
        for index in range(len(candidates)):
            source = candidates[index]
            self._check_cancelled()
            if time.monotonic() >= deadline:
                break
            if source["content_id"] in attempts.dispatched or not self._policy.eligible(
                source, cooldown=self._automatic_epoch is not None
            ):
                continue
            source, resolve_until = self._preparation_slot(
                candidates, index, attempts.dispatched, deadline
            )
            attempts.attempted.add(source["content_id"])
            opened, timed_out = self._prepare_candidate(
                source, request, deadline, resolve_until, candidates[index + 1 :]
            )
            resolution_timed_out |= timed_out
            if opened is None:
                continue
            opened_source = True
            attempts.dispatched.add(source["content_id"])
            value = self._await_progress(
                opened,
                deadline,
                final=not self._has_remaining_candidate(
                    candidates[index + 1 :], attempts.dispatched
                ),
            )
            if value is not None:
                return value, resolution_timed_out, opened_source
            self._publish(starting)
        return None, resolution_timed_out, opened_source

    def _run_candidates(
        self,
        candidates: list[dict[str, Any]],
        request: dict[str, Any],
        starting: dict[str, Any],
        deadline: float,
    ) -> dict[str, Any]:
        resolution_timed_out = opened_source = False
        attempts = _CandidateAttempts()
        candidates = list(candidates)
        # One exhausted remainder may lead to one fresh full draw. Both passes
        # retain the original deadline and never retry attempted footage.
        for cycle_pass in range(2):
            value, timed_out, opened = self._run_candidate_pass(
                candidates,
                request,
                starting,
                deadline,
                attempts,
            )
            resolution_timed_out |= timed_out
            opened_source |= opened
            if value is not None:
                return value
            self._check_cancelled()
            if cycle_pass or time.monotonic() >= deadline:
                break
            candidates = self._cycle_candidates(
                new_cycle=False, excluded=attempts.attempted
            )
            if not candidates:
                break
        self._check_cancelled()
        error_message = (
            "source_resolution_timeout"
            if resolution_timed_out and not opened_source
            else "sources_unavailable"
        )
        raise self.Error(error_message)

    def _require_current_ownership(
        self, deadline: float, *, require_owned: bool, preserve_ended: bool
    ) -> None:
        """Capture the exact current file before an admitted replacement begins."""
        self._required_file = None
        if not preserve_ended:
            self._delivery_ended = None
        if not require_owned:
            return
        proof = self._owner.observe(deadline=deadline)
        if not proof["owned"] or not proof["file_matches"] or self._active is None:
            error_message = "not_playing"
            raise self.Error(error_message)
        self._required_file = {
            self._active.get("file_hash"),
            self._active.get("open_hash"),
        }

    def start(
        self,
        request_id: str | None = None,
        *,
        automatic: tuple[int, int, str | None] | None = None,
        require_owned: bool = False,
        intent_id: str | None = None,
    ) -> dict[str, Any]:
        """Admit one explicit command and select a distinct progressing source."""
        request_id = uuid4().hex if request_id is None else request_id
        if not isinstance(request_id, str) or not REQUEST_ID.fullmatch(request_id):
            error_message = "invalid_request_id"
            raise self.Error(error_message)
        deadline = time.monotonic() + self._timeout
        # Only another admitted launch is busy. A bounded monitor/stop operation
        # may finish first; it must not randomly reject the next voice command.
        with self._cancel_lock:
            if automatic is not None and (
                automatic[0] != self._intent_seq
                or automatic[1] != self._manual_epoch
                or self._stop_requested
                or self._cancelled.is_set()
            ):
                error_message = "playback_changed"
                raise self.Error(error_message)
            if self._launch_admitted:
                error_message = "busy"
                raise self.Error(error_message)
            self._launch_admitted = True
            self._automatic_epoch = automatic[1] if automatic else None
            self._auto_idle_repeat = automatic[2] if automatic else None
            if automatic is None:
                self._session_recoveries = 0
            self._intent_seq += 1
            self._launch_sequence = self._intent_seq
            self._stopping_identity = self._confirmed_power_stop = None

codex
I’m applying the adversarial-verification skill and delegating an independent check of the retry logic. The sandbox failed to initialize; read-only commands now work through the escalation path.
2026-12-06T19:36:15.816967Z ERROR codex_core::tools::router: error=collab spawn failed: Fatal error: failed to load model context for thread 01a24cda-fb1d-7812-a198-70d113ee34ec: invalid thread-store request: no rollout found for thread id 01a24cda-fb1d-7812-a198-70d113ee34ec
2026-12-06T19:36:21.883649Z ERROR rmcp::transport::worker: worker quit with fatal: Transport channel closed, when AuthRequired(AuthRequiredError { www_authenticate_header: "Bearer realm=\"OAuth\", resource_metadata=\"https://mcp.notion.com/.well-known/oauth-protected-resource/mcp\", scope=\"default\"" })
2026-12-06T19:36:22.025259Z ERROR rmcp::transport::worker: worker quit with fatal: Transport channel closed, when AuthRequired(AuthRequiredError { www_authenticate_header: "Bearer error=\"invalid_token\", error_description=\"No authorization provided\", resource_metadata=\"https://mcp.neon.tech/.well-known/oauth-protected-resource/mcp\"" })
exec
/bin/bash -lc "git diff -- scripts/host/ha_kodi_fireplace_rotation.py; rg -n 'candidate|resolution_timeout|cancel|alias|cycle|draw' tests/kodi_fireplace/test_weighted_cycle.py; sed -n '1040,1170p' scripts/host/ha_kodi_fireplace_rotation.py; sed -n '1,150p' scripts/host/ha_kodi_fireplace_rotation.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 0ms:
diff --git a/scripts/host/ha_kodi_fireplace_rotation.py b/scripts/host/ha_kodi_fireplace_rotation.py
index 5247b22..3d38d20 100644
--- a/scripts/host/ha_kodi_fireplace_rotation.py
+++ b/scripts/host/ha_kodi_fireplace_rotation.py
@@ -113,6 +113,15 @@ def catalog(
     return result
 
 
+class _CandidateAttempts:
+    """Retain attempted and dispatched footage across the two launch passes."""
+
+    def __init__(self) -> None:
+        """Start with no footage prepared or dispatched for this request."""
+        self.dispatched: set[str] = set()
+        self.attempted: set[str] = set()
+
+
 class SourceUnavailableError(Exception):
     """Preparation failed without sending a playback command."""
 
@@ -1067,6 +1076,31 @@ class RotatingFireplaceController(_events.FireplaceEvents):
         favorite = self._policy.preferences.get(content, default) == "favorite"
         return 2.0 if favorite else 1.0
 
+    def _draw_cycle(self, contents: list[str]) -> list[str]:
+        """Draw the shared weighted order without reordering its result."""
+        rows = [{"content_id": content} for content in contents]
+        if self._shuffle is not None:
+            self._shuffle(rows)
+        # History only breaks exactly equal ES keys. Never sort the weighted
+        # result: doing so would erase the shared rarely-shown preference.
+        rows.sort(
+            key=lambda row: (
+                row["content_id"] in self._policy.history,
+                self._policy.history.get(row["content_id"], 0),
+            )
+        )
+        options = {"draw": self._draw} if self._draw is not None else {}
+        ranked = _ambient.weighted_order(
+            rows,
+            self._policy.shows,
+            identity=lambda row: row["content_id"],
+            multipliers={
+                content: self._content_multiplier(content) for content in contents
+            },
+            **options,
+        )
+        return [row["content_id"] for row in ranked]
+
     def _cycle_candidates(
         self, *, new_cycle: bool, excluded: set[str] | None = None
     ) -> list[dict[str, Any]]:
@@ -1079,28 +1113,7 @@ class RotatingFireplaceController(_events.FireplaceEvents):
             return []
         remaining = [content for content in self._policy.cycle if content in groups]
         if new_cycle or not remaining:
-            rows = [{"content_id": content} for content in groups]
-            if self._shuffle is not None:
-                self._shuffle(rows)
-            # History only breaks exactly equal ES keys. Never sort the weighted
-            # result: doing so would erase the shared rarely-shown preference.
-            rows.sort(
-                key=lambda row: (
-                    row["content_id"] in self._policy.history,
-                    self._policy.history.get(row["content_id"], 0),
-                )
-            )
-            options = {"draw": self._draw} if self._draw is not None else {}
-            ranked = _ambient.weighted_order(
-                rows,
-                self._policy.shows,
-                identity=lambda row: row["content_id"],
-                multipliers={
-                    content: self._content_multiplier(content) for content in groups
-                },
-                **options,
-            )
-            remaining = [row["content_id"] for row in ranked]
+            remaining = self._draw_cycle(list(groups))
         self._check_cancelled()
         if remaining != self._policy.cycle:
             self._policy.replace_cycle(remaining)
@@ -1464,6 +1477,73 @@ class RotatingFireplaceController(_events.FireplaceEvents):
             return local, None
         return source, None
 
+    def _prepare_candidate(
+        self,
+        source: dict[str, Any],
+        request: dict[str, Any],
+        deadline: float,
+        resolve_until: float | None,
+        remaining: list[dict[str, Any]],
+    ) -> tuple[dict[str, Any] | None, bool]:
+        """Prepare one alias, preserving its queue position when intent changes."""
+        try:
+            self._prepare(source, request, deadline, resolve_until=resolve_until)
+            return self._open_owned(deadline), False
+        except SourceUnavailable as error:
+            # A pause or seek may cancel the actual local digest or resolver.
+            # That is not evidence that this recording failed.
+            self._check_cancelled()
+            resolution_timed_out = isinstance(error, SourceResolutionTimeoutError)
+            self._cancel_attempt()
+            if not any(
+                item["content_id"] == source["content_id"] for item in remaining
+            ):
+                self._policy.consume(source["content_id"])
+            return None, resolution_timed_out
+
+    def _run_candidate_pass(
+        self,
+        candidates: list[dict[str, Any]],
+        request: dict[str, Any],
+        starting: dict[str, Any],
+        deadline: float,
+        attempts: _CandidateAttempts,
+    ) -> tuple[dict[str, Any] | None, bool, bool]:
+        """Try one finite candidate list within the original launch deadline."""
+        resolution_timed_out = opened_source = False
+        for index in range(len(candidates)):
+            source = candidates[index]
+            self._check_cancelled()
+            if time.monotonic() >= deadline:
+                break
+            if source["content_id"] in attempts.dispatched or not self._policy.eligible(
+                source, cooldown=self._automatic_epoch is not None
+            ):
+                continue
+            source, resolve_until = self._preparation_slot(
+                candidates, index, attempts.dispatched, deadline
+            )
+            attempts.attempted.add(source["content_id"])
+            opened, timed_out = self._prepare_candidate(
+                source, request, deadline, resolve_until, candidates[index + 1 :]
+            )
+            resolution_timed_out |= timed_out
+            if opened is None:
+                continue
+            opened_source = True
+            attempts.dispatched.add(source["content_id"])
+            value = self._await_progress(
+                opened,
+                deadline,
+                final=not self._has_remaining_candidate(
+                    candidates[index + 1 :], attempts.dispatched
+                ),
+            )
+            if value is not None:
+                return value, resolution_timed_out, opened_source
+            self._publish(starting)
+        return None, resolution_timed_out, opened_source
+
     def _run_candidates(
         self,
         candidates: list[dict[str, Any]],
@@ -1472,62 +1552,27 @@ class RotatingFireplaceController(_events.FireplaceEvents):
         deadline: float,
     ) -> dict[str, Any]:
         resolution_timed_out = opened_source = False
-        dispatched_content, attempted_content = set(), set()
+        attempts = _CandidateAttempts()
         candidates = list(candidates)
         # One exhausted remainder may lead to one fresh full draw. Both passes
         # retain the original deadline and never retry attempted footage.
         for cycle_pass in range(2):
-            for index in range(len(candidates)):
-                source = candidates[index]
-                self._check_cancelled()
-                if time.monotonic() >= deadline:
-                    break
-                if source[
-                    "content_id"
-                ] in dispatched_content or not self._policy.eligible(
-                    source, cooldown=self._automatic_epoch is not None
-                ):
-                    continue
-                source, resolve_until = self._preparation_slot(
-                    candidates, index, dispatched_content, deadline
-                )
-                attempted_content.add(source["content_id"])
-                try:
-                    self._prepare(
-                        source, request, deadline, resolve_until=resolve_until
-                    )
-                    opened = self._open_owned(deadline)
-                except SourceUnavailable as error:
-                    # A pause or seek may cancel the actual local digest or
-                    # resolver. That is not evidence that this recording failed.
-                    self._check_cancelled()
-                    resolution_timed_out |= isinstance(
-                        error, SourceResolutionTimeoutError
-                    )
-                    self._cancel_attempt()
-                    if not any(
-                        item["content_id"] == source["content_id"]
-                        for item in candidates[index + 1 :]
-                    ):
-                        self._policy.consume(source["content_id"])
-                    continue
-                opened_source = True
-                dispatched_content.add(source["content_id"])
-                value = self._await_progress(
-                    opened,
-                    deadline,
-                    final=not self._has_remaining_candidate(
-                        candidates[index + 1 :], dispatched_content
-                    ),
-                )
-                if value is not None:
-                    return value
-                self._publish(starting)
+            value, timed_out, opened = self._run_candidate_pass(
+                candidates,
+                request,
+                starting,
+                deadline,
+                attempts,
+            )
+            resolution_timed_out |= timed_out
+            opened_source |= opened
+            if value is not None:
+                return value
             self._check_cancelled()
             if cycle_pass or time.monotonic() >= deadline:
                 break
             candidates = self._cycle_candidates(
-                new_cycle=False, excluded=attempted_content
+                new_cycle=False, excluded=attempts.attempted
             )
             if not candidates:
                 break
52:        cycle = list(controller._policy.cycle)
53:        self.assertEqual(cycle, ["b", "c"])
56:        self.assertEqual(restarted._policy.cycle, cycle)
60:        self.assertEqual(restarted._policy.cycle, [])
64:    def test_eof_uses_the_existing_cycle_without_a_new_random_draw(self) -> None:
77:        self.assertEqual(controller._policy.cycle, ["c"])
80:    def test_explicit_start_draws_again_but_preflight_does_not_write_or_draw(
91:            controller.start("new-cycle")
101:        controller._draw = lambda: 0.5
104:    def test_local_alias_stays_first_inside_one_content_position(self) -> None:
120:        self.assertEqual(controller._policy.cycle, ["other"])
123:    def test_failed_preparation_does_not_count_and_does_not_recur_in_cycle(
137:        self.assertEqual(controller._policy.cycle, ["c"])
142:    def test_rejected_open_restores_cycle_and_does_not_count(self) -> None:
145:        before = list(controller._policy.cycle)
157:        self.assertEqual(controller._policy.cycle, before)
160:    def test_excluded_and_cooling_recordings_cannot_enter_automatic_cycle(self) -> None:
212:        self.assertEqual(controller._policy.cycle, ["c"])
235:        def pause_hash(stream, deadline, cancelled) -> str:
239:            return digest(stream, deadline, cancelled)
246:        self.assertEqual(controller._policy.cycle, ["b", "c"])
248:            json.loads(controller._policy.path.read_text())["cycle"], ["b", "c"]
            source
            for source in approved
            if source["content_id"] not in excluded
            and self._policy.eligible(source, cooldown=automatic)
        ]
        if not automatic:
            eligible = self._prefer_other_recording(eligible, last_content)
        return eligible

    def _last_recording_content(self) -> str | None:
        """Map the durable previous source to its shared footage identity."""
        previous = next(
            (item for item in self._sources if item["id"] == self._last_source), None
        )
        return previous.get("content_id", previous["id"]) if previous else None

    @staticmethod
    def _prefer_other_recording(
        eligible: list[dict[str, Any]], last_content: str | None
    ) -> list[dict[str, Any]]:
        """Keep manual footage distinct even after a long quiet gap."""
        # Choose an available alternative before applying favorite weighting.
        alternatives = [
            source for source in eligible if source["content_id"] != last_content
        ]
        return alternatives or eligible

    def _content_multiplier(self, content: str) -> float:
        """Apply an explicit preference to the recording and all local aliases."""
        selected = any(
            _policy.admitted(source)
            and source["content_id"] == content
            and _policy.user_selected(source)
            for source in self._sources
        )
        default = "favorite" if selected else "normal"
        favorite = self._policy.preferences.get(content, default) == "favorite"
        return 2.0 if favorite else 1.0

    def _draw_cycle(self, contents: list[str]) -> list[str]:
        """Draw the shared weighted order without reordering its result."""
        rows = [{"content_id": content} for content in contents]
        if self._shuffle is not None:
            self._shuffle(rows)
        # History only breaks exactly equal ES keys. Never sort the weighted
        # result: doing so would erase the shared rarely-shown preference.
        rows.sort(
            key=lambda row: (
                row["content_id"] in self._policy.history,
                self._policy.history.get(row["content_id"], 0),
            )
        )
        options = {"draw": self._draw} if self._draw is not None else {}
        ranked = _ambient.weighted_order(
            rows,
            self._policy.shows,
            identity=lambda row: row["content_id"],
            multipliers={
                content: self._content_multiplier(content) for content in contents
            },
            **options,
        )
        return [row["content_id"] for row in ranked]

    def _cycle_candidates(
        self, *, new_cycle: bool, excluded: set[str] | None = None
    ) -> list[dict[str, Any]]:
        """Consume one durable ES permutation; keep aliases inside its position."""
        groups: dict[str, list[dict[str, Any]]] = {}
        for source in self._candidates():
            if excluded is None or source["content_id"] not in excluded:
                groups.setdefault(source["content_id"], []).append(source)
        if not groups:
            return []
        remaining = [content for content in self._policy.cycle if content in groups]
        if new_cycle or not remaining:
            remaining = self._draw_cycle(list(groups))
        self._check_cancelled()
        if remaining != self._policy.cycle:
            self._policy.replace_cycle(remaining)
        return [
            source
            for content in remaining
            for source in sorted(
                groups[content], key=lambda row: row["kind"] != "local"
            )
        ]

    def preflight(self, request_id: str | None = None) -> dict[str, Any]:
        """Check admission before any device power intent or Kodi RPC."""
        if request_id is not None and (
            not isinstance(request_id, str) or not REQUEST_ID.fullmatch(request_id)
        ):
            error_message = "invalid_request_id"
            raise self.Error(error_message)
        if not self._lock.acquire(blocking=False):
            return {
                "request_id": request_id,
                "available": False,
                "eligible_count": 0,
                "checked_at": utc(),
                "error": "busy",
            }
        try:
            if self._load_error:
                raise self.Error(self._load_error)
            candidates = self._candidates(automatic=False)
            return {
                "request_id": request_id,
                "available": bool(candidates),
                "eligible_count": len(candidates),
                "checked_at": utc(),
                "error": None if candidates else self._no_source_error(),
            }
        finally:
            self._lock.release()

    def _no_source_error(self) -> str:
        return (
            "no_eligible_source" if self._approved_sources() else "no_approved_source"
        )

    def preference(self, source_id: str | None, value: str) -> dict[str, Any]:
        """Save an explicit preference for this recording and its alternate uploads."""
        if not self._lock.acquire(blocking=False):
            error_message = "busy"
            raise self.Error(error_message)
        try:
            if self._load_error:
                raise self.Error(self._load_error)
            self._refresh_catalog()
# Copyright (c) 2026 alex-mextner
"""Select fresh admitted sources around durable Kodi repeat ownership."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import logging
import os
import queue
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
FRESH_STATUS_TIMEOUT = 2.0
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

_ambient_spec = importlib.util.spec_from_file_location(
    "ha_host_ambient_media", Path(__file__).with_name("ha_host_ambient_media.py")
)
_ambient = importlib.util.module_from_spec(_ambient_spec)
_ambient_spec.loader.exec_module(_ambient)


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
    if (
        len({item["id"] for item in result}) != len(result)
        or len(result) < MINIMUM_CATALOG_SOURCES
    ):
        error_message = "invalid_catalog"
        raise ValueError(error_message)
    return result


class _CandidateAttempts:
    """Retain attempted and dispatched footage across the two launch passes."""

    def __init__(self) -> None:
        """Start with no footage prepared or dispatched for this request."""
        self.dispatched: set[str] = set()
        self.attempted: set[str] = set()


class SourceUnavailableError(Exception):
    """Preparation failed without sending a playback command."""


class SourceResolutionTimeoutError(SourceUnavailableError):
    """Preparation exhausted its allowance before any playback command."""


# Keep the public exception import used by existing callers.
SourceUnavailable = SourceUnavailableError


def _local_deadline(deadline: float, cancelled: threading.Event) -> None:
    if time.monotonic() >= deadline or cancelled.is_set():
        error_message = "asset_deadline"
        raise SourceUnavailable(error_message)


def _local_digest(stream: Any, deadline: float, cancelled: threading.Event) -> str:
    digest = hashlib.sha256()
    while True:
        _local_deadline(deadline, cancelled)
        chunk = stream.read(1024 * 1024)
        if not chunk:
            break
        digest.update(chunk)

exec
/bin/bash -lc "rg -n 'def (_open_owned|_prepare|_check_cancelled|_cancel_attempt)|_run_candidates\\(|_preparation_slot|_run_candidate_pass' scripts/host tests/kodi_fireplace; sed -n '1200,1395p' scripts/host/ha_kodi_fireplace_rotation.py; sed -n '1630,1760p' scripts/host/ha_kodi_fireplace_rotation.py; cat tests/kodi_fireplace/test_weighted_cycle.py; cat /home/ultra/.codex/skills/shell-timeouts/SKILL.md /home/ultra/.agents/skills/dev/SKILL.md" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 0ms:
scripts/host/ha_host_media_intent.py:725:    def _prepare_fireplace_cleanup(
scripts/host/ha_host_media_intent.py:890:    def _prepare_fireplace_open(
scripts/host/ha_youtube_cast_backend.py:218:def _prepare(
scripts/host/ha_kodi_fireplace_rotation.py:635:    def _check_cancelled(self) -> None:
scripts/host/ha_kodi_fireplace_rotation.py:755:    def _cancel_attempt(self) -> None:
scripts/host/ha_kodi_fireplace_rotation.py:1253:    def _prepare(
scripts/host/ha_kodi_fireplace_rotation.py:1334:    def _open_owned(self, deadline: float) -> dict[str, Any]:
scripts/host/ha_kodi_fireplace_rotation.py:1449:    def _preparation_slot(
scripts/host/ha_kodi_fireplace_rotation.py:1480:    def _prepare_candidate(
scripts/host/ha_kodi_fireplace_rotation.py:1504:    def _run_candidate_pass(
scripts/host/ha_kodi_fireplace_rotation.py:1523:            source, resolve_until = self._preparation_slot(
scripts/host/ha_kodi_fireplace_rotation.py:1547:    def _run_candidates(
scripts/host/ha_kodi_fireplace_rotation.py:1560:            value, timed_out, opened = self._run_candidate_pass(
scripts/host/ha_kodi_fireplace_rotation.py:1703:            return self._run_candidates(candidates, request, starting, deadline)
scripts/host/ha_kodi_fireplace_readiness.py:132:    def _prepare(self, deadline: float, check_cancelled: Callable[[], None]) -> None:
        uncertain: bool = False,
        sequence: int | None = None,
    ) -> None:
        with self._cancel_lock:
            expected = self._launch_sequence if sequence is None else sequence
            if expected != self._intent_seq:
                return
        if not uncertain:
            self._restore_active_generation()
            if self._pending is not None and self._pending.get("phase") in {
                "preparing",
                "prepared",
            }:
                self._pending = None
                self._store()
        self._failed_request = True
        value = self._empty()
        value.update(
            **request,
            state="unknown" if uncertain else "error",
            error=code,
            owned=self._owner.status()["owned"],
        )
        with self._cancel_lock:
            if expected != self._intent_seq:
                return
            self._publish(value)
        self.start_monitor()

    def _preparation_diagnostic(
        self,
        stage: str,
        started: float,
        deadline: float,
        *,
        error_code: str | None = None,
    ) -> None:
        """Log fixed stages and IDs without media URLs, headers or stderr."""
        pending = self._pending or {}
        now = time.monotonic()
        value = {
            "at": utc(),
            "stage": stage,
            "request_id": pending.get("request_id"),
            "attempt_id": pending.get("attempt_id"),
            "source_id": pending.get("source_id"),
            "source_kind": pending.get("source_kind"),
            "elapsed_ms": round((now - started) * 1000),
            "remaining_ms": round(max(0.0, deadline - now) * 1000),
            "error": error_code,
        }
        print(json.dumps(value, sort_keys=True), file=sys.stderr, flush=True)  # noqa: T201

    def _prepare(
        self,
        source: dict[str, Any],
        request: dict[str, Any],
        deadline: float,
        *,
        resolve_until: float | None = None,
    ) -> None:
        self._check_deadline(deadline)
        attempt_id = str(uuid4())
        # Recovery must know this is pre-Open before the generation changes.
        self._pending = {
            **request,
            "source_id": source["id"],
            "source_kind": source["kind"],
            "selection_basis": "user_selected"
            if _policy.user_selected(source)
            else "verified",
            "verification_status": _policy.assessment(source),
            "content_id": source["content_id"],
            "duration_seconds": source["duration_seconds"],
            "autoplay_armed": False,
            "native_start_pending": True,
            "automatic_recoveries": self._session_recoveries,
            "attempt_id": attempt_id,
            "phase": "preparing",
        }
        self._store()
        self._set_generation(attempt_id)
        resolve_deadline = min(
            deadline - min(3.0, self._timeout / 3),
            time.monotonic() + SOURCE_PREPARATION_TIMEOUT,
        )
        if resolve_until is not None:
            resolve_deadline = min(resolve_deadline, resolve_until)
        started = time.monotonic()
        self._preparation_diagnostic(
            "source_preparation_started", started, resolve_deadline
        )
        try:
            target = (
                self._resolver(source, resolve_deadline)
                if self._resolver
                else resolve_source(
                    source,
                    resolve_deadline,
                    attempt_id,
                    self._cancelled,
                    cache=self._local_cache,
                )
            )
        except SourceUnavailable as error:
            code = (
                "source_resolution_timeout"
                if isinstance(error, SourceResolutionTimeoutError)
                else "source_resolution_cancelled"
                if self._cancelled.is_set()
                else "source_unavailable"
            )
            self._preparation_diagnostic(
                "source_preparation_failed", started, resolve_deadline, error_code=code
            )
            raise
        self._check_deadline(deadline)
        if not isinstance(target, dict) or not isinstance(target.get("file"), str):
            error_message = "invalid_target"
            raise self.Error(error_message)
        self._preparation_diagnostic(
            "source_preparation_ready", started, resolve_deadline
        )
        self._target = target
        self._pending.update(
            file_hash=file_hash(target["file"]),
            open_hash=file_hash(target.get("open_file", target["file"])),
            title=target.get("title") or source.get("title"),
            phase="prepared",
        )
        self._store()
        self._progress = self._last_time = self._last_title = None
        self._opening = False

    def _open_owned(self, deadline: float) -> dict[str, Any]:
        self._check_deadline(deadline)
        try:
            return self._owner.start(force_new=True, deadline=deadline)
        except Exception as error:
            if str(error) == "playback_changed":
                self._active = self._pending = None
                self._store()
                raise
            self._cancel_attempt()
            self._check_cancelled()
            if not self._opening:
                error_message = "sources_unavailable"
                raise self.Error(error_message) from error
            error_message = "open_unconfirmed"
            raise self.Error(error_message) from error
        finally:
            self._repeat_migration = False

    def _promote(self) -> None:
        self._active = {
            key: value for key, value in self._pending.items() if key != "phase"
        }
        self._last_source = self._active["source_id"]
        if not self._active.get("content_id"):
            source = next(
                (item for item in self._sources if item["id"] == self._last_source), {}
            )
            self._active["content_id"] = source.get("content_id", self._last_source)
        self._policy.remember(self._active["content_id"])
        self._pending = None
        self._store()

    def _release_superseded(self, proof: dict[str, Any]) -> bool:
        if proof.get("repeat_superseded") is not True:
            return False
        self._active = self._pending = None
        self._store()
        return True

    def _require_progress_ownership(self, proof: dict[str, Any]) -> None:
        if self._release_superseded(proof):
            error_message = "playback_changed"
            raise self.Error(error_message)
        if not proof["owned"]:
            self._cancel_attempt()
            if proof.get("active") is not True:
                # Absence is not proof that a delayed native Open was cancelled.
                error_message = "open_unconfirmed"
                raise self.Error(error_message)
            self._active = self._pending = None
            self._store()
            error_message = "playback_changed"
            raise self.Error(error_message)

    def _await_progress(
        self, proof: dict[str, Any], deadline: float, *, final: bool = False
    ) -> dict[str, Any] | None:
        now = time.monotonic()
        # Reserve time for fallback only while another candidate remains.
        progress_deadline = (
            deadline if final else min(deadline, now + max(3.0, (deadline - now) / 2))
            if self._launch_admitted:
                error_message = "busy"
                raise self.Error(error_message)
            self._launch_admitted = True
            self._automatic_epoch = automatic[1] if automatic else None
            self._auto_idle_repeat = automatic[2] if automatic else None
            if automatic is None:
                self._session_recoveries = 0
            self._intent_seq += 1
            self._launch_sequence = self._intent_seq
            self._stopping_identity = self._confirmed_power_stop = None
            self._stop_requested = False
            self._power_fenced = False
            self._preparation_cancelled = False
            self._preparation_retired = False
            self._cancelled.clear()
        try:
            with self._lock:
                self._require_current_ownership(
                    deadline,
                    require_owned=require_owned,
                    preserve_ended=automatic is not None,
                )
                return self._start_request(
                    {
                        "request_id": request_id,
                        "intent_id": (intent_id or request_id)
                        if automatic is not None
                        else request_id,
                        "launch_started_at": utc(),
                    },
                    deadline,
                    new_cycle=automatic is None and not require_owned,
                )
        finally:
            with self._cancel_lock:
                self._launch_admitted = False
                self._automatic_epoch = None
                self._auto_idle_repeat = None
                self._required_file = None
                self._stopping_identity = None
            self._settle_power_shutdown()
            if self._active is not None:
                # A rejected replacement must not orphan the existing timer's
                # previous intent sequence while the same recording continues.
                self._schedule_watchdog(self._active)
            # A callback may arrive while launch owns the lock. Wake only after
            # admission closes so the real worker can settle the queued evidence.
            self._wake.set()
            self.start_monitor()

    def next(self, request_id: str | None = None) -> dict[str, Any]:
        """Replace only the fireplace that still owns the current native video."""
        return self.start(request_id, require_owned=True)

    def _start_request(
        self, request: dict[str, Any], deadline: float, *, new_cycle: bool
    ) -> dict[str, Any]:
        # Keep admitted errors inside correlated failure publication.
        try:
            if self._closing.is_set() or self._load_error:
                raise self.Error(self._load_error or "stopped")  # noqa: TRY301
            candidates = self._cycle_candidates(new_cycle=new_cycle)
            self._failed_request = False
            self._fallback_repeat = self._auto_idle_repeat
            self._launching, self._opening = True, False
            if not candidates:
                error_message = self._no_source_error()
                raise self.Error(error_message)  # noqa: TRY301
            starting = {**self._empty(), **request, "state": "starting"}
            self._publish(starting)
            self._pending = None
            self._store()
            return self._run_candidates(candidates, request, starting, deadline)
        except self.Error as error:
            self._failure(
                request,
                str(error),
                uncertain=str(error)
                in {
                    "open_unconfirmed",
                    "stop_unconfirmed",
                    "deadline",
                    "cancelled",
                    "playback_changed",
                },
            )
            raise
        except Exception as error:
            self._failure(request, "start_unconfirmed", uncertain=True)
            error_message = "start_unconfirmed"
            raise self.Error(error_message) from error
        finally:
            self._launching = self._opening = False

    def _recover_prepared(self) -> None:
        if self._pending is None or self._pending.get("phase") not in {
            "preparing",
            "prepared",
        }:
            return
        with self._cancel_lock:
            if not self._cancelled.is_set():
                previous_attempt = (
                    self._active.get("attempt_id") if self._active else None
                )
                self._write_generation(previous_attempt or str(uuid4()))
        self._pending = None
        self._store()

    def _observation_current(self, sequence: int) -> bool:
        return sequence == self._intent_seq and not self._launch_admitted

    def _observed_success(
        self, value: dict[str, Any], sequence: int
    ) -> dict[str, Any] | None:
        identity = self._matched
        if (
            not self._observation_current(sequence)
            or self._cancelled.is_set()
            or self._closing.is_set()
            or not value["owned"]
            or value["state"] != "playing"
            or not value["progressing"]
            or identity is None
            or not identity.get("attempt_id")
        ):
            return None
        if identity is not self._pending and (
            self._pending is not None or identity is not self._active
        ):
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
---
name: dev
description: >-
  Project-scoped dev/e2e process runner. Runs a repo's `rig.yaml` scripts and manages
  background dev servers / e2e jobs, per project. Use INSTEAD of raw `pkill`/`lsof`/`ps` for
  dev-process cleanup and instead of hand-rolled test/e2e invocation. Commands:
  `dev start|list|status|logs|run <script>|has-script|stop|e2e|shot|env|finish|proc`. `dev finish`
  is the ONLY sanctioned cleanup of a finished task (worktrees, branches, scratch, browsers, dev
  servers): never hand-rolled `rm -rf` or process kills. `dev shot` captures a
  screenshot with a scroll sweep, refuses a blank or wrong-sized capture, and records
  machine-checked visual proof bound to the staged change (process discipline, not a
  security boundary) — use it to satisfy the visual-proof
  commit gate. `dev stop` is
  safe-by-default — it SIGTERMs only a known dev/e2e runner scoped to the current repo (or
  `DEV_PROJECT_PATHS`). Exit 2 = invalid args/unsafe stop target; 127 = missing platform helper.
metadata:
  author: alex-mextner
  repo: https://github.com/alex-mextner/dev-cli
---

# dev — project-scoped dev/e2e process runner

A small project-scoped front door for the development actions agents run constantly, without
widening permission to arbitrary shell or process control. It covers named `rig.yaml` scripts
plus configured dev-server and e2e-job lifecycle commands, and it validates every command shape
and stop target before acting.

## Commands
```
dev run [--repo-only] <script> [-- <args>...]   # run a named top-level rig.yaml scripts:<name>
dev has-script [--repo-only] <script>            # quiet existence check (exit 0 present / 1 absent)
dev start <target> [-- <args>...]                # start a configured dev.server / dev.e2e job
dev list                                          # configured + running/stale targets
dev status [target]                               # configured/running/stale + latest artifacts
dev logs <target> [--tail N]                      # tail a configured target log
dev e2e run|status|logs|stop <target>             # first-class e2e-job aliases
dev stop <target> | --pid | --port | --pgid       # validated SIGTERM (dev tool + project-scoped)
dev shot <url> --out <path.png>                   # capture + verify + record visual proof (exit 3 bad capture, 4 unbound)
dev env --add-project <path>                      # print an export line for a multi-project session
dev finish --this | --task <id> [--dry-run]       # task done: stop its registered processes, delete worktree/branch/scratch ONLY if merged or pushed
dev finish --task <id> --hold-on                  # task paused: push unsaved work to archive/hold-on/<id>-<ts>, record ~/.local/state/dev/hold-on/<id>.json, unload
dev finish --resume <id>                          # restore a held-on task from its pointer
dev finish ... --host bread                       # same on another machine (installs dev there if missing)
dev proc register|list|orphans|unregister         # registry of what a task started (browsers, servers); orphans never kills
dev --help                                        # full usage
```

## `dev finish` (read before deleting anything yourself)
Run `dev finish --this` (current worktree) or `dev finish --task <id>` when a task ends, and
`--dry-run` first when unsure. It classifies each item as merged / pushed / unsaved / in-use /
protected / scratch, deletes only merged, pushed and scratch ones, verifies the deletion and
reports `freed_bytes` + `leftovers`. Exit 3 = something refused (unsaved or in use): finish or
push it, or `--hold-on` to park it. It stops ONLY processes recorded in the `dev proc` registry
(agent-browser sessions and `dev start` servers register themselves). Never `rm -rf` by hand.

## Key facts
- **Safe-by-default `dev stop`**: it only SIGTERMs a process that (a) looks like a dev/e2e tool
  and (b) is scoped to the current repo or `DEV_PROJECT_PATHS`. Prefer it over raw
  `pkill`/`kill`/`lsof` for dev-process cleanup.
- **Command-shape validation**: destructive heads (`rm`, `git reset`, `docker system prune`, …),
  inline redirection, and command substitution are refused in `dev run`/`dev start` — put complex
  shell in a reviewed project-local wrapper script.
- **stdlib-only at import**; reading `rig.yaml` loads the (vendored) `agenttools_config` + PyYAML
  lazily, so `dev --help` stays fast and dependency-free.
- **Exit codes**: `0` ok, script exit for `dev run`, `2` invalid args/config/unsafe stop target,
  `127` a required platform helper (lsof/ps) is missing.

exec
/bin/bash -lc "cat rig.yaml; sed -n '600,675p' scripts/host/ha_kodi_fireplace_rotation.py; sed -n '740,790p' scripts/host/ha_kodi_fireplace_rotation.py; sed -n '1,160p' tests/kodi_fireplace/test_rotation.py; rg -n 'unittest|pytest|kodi_fireplace' scripts/ci rig.yaml pyproject.toml" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 exited 2 in 0ms:
cat: rig.yaml: No such file or directory
                with self._observation_ready:
                    if self._snapshot == value:
                        self._snapshot_observed_since = started
                        self._observation_ready.notify_all()
        return value

    def _store(self) -> None:
        if self._load_error:
            raise self.Error(self._load_error)
        self._write_state(
            self._state_path,
            {
                "version": 1,
                "last_successful_source_id": self._last_source,
                "active": self._active,
                "pending": self._pending,
            },
        )
        self._publish_delivery()

    def _asset_check(self) -> None:
        if (
            not self._target
            or not self._pending
            or file_hash(self._target["file"]) != self._pending["file_hash"]
        ):
            error_message = "selection_unverified"
            raise self.Error(error_message)
        stamp = self._target.get("local_stamp")
        if stamp is not None and not _policy.local_identity_matches(
            Path(self._target["file"]), stamp
        ):
            error_message = "asset_changed"
            raise self.Error(error_message)

    def _check_cancelled(self) -> None:
        if (
            self._closing.is_set()
            or self._cancelled.is_set()
            or (
                self._automatic_epoch is not None
                and self._automatic_epoch != self._manual_epoch
            )
        ):
            error_message = "cancelled"
            raise self.Error(error_message)

    def _write_generation(self, attempt_id: str) -> None:
        self._write_state(
            self._generation,
            {
                "request_id": attempt_id,
                "cancelled": self._stop_requested,
                "intent_seq": self._intent_seq,
                **(
                    {"preparation_cancelled": True}
                    if self._preparation_cancelled
                    else {}
                ),
            },
        )

    def _preparation_identity(self) -> str | None:
        if (
            self._cancelled.is_set()
            or self._opening
            or (self._pending and self._pending.get("phase") == "opening")
            or not (self._launch_admitted or self._pending)
        ):
            return None
        return f"{self._preparation_epoch}:{self._intent_seq}"

    def preparation_identity(self) -> str | None:
        """Read the current preparation independently of fireplace-only load errors."""
        with self._cancel_lock:
            return self._preparation_identity()
        for row in rows:
            row.setdefault("intent_id", row.get("request_id"))
        with self._snapshot_lock:
            self._delivery_snapshot = rows

    def delivery_identities(self) -> list[dict[str, Any]]:
        """Read durable delivery identities without waiting for preparation."""
        with self._snapshot_lock:
            return [dict(row) for row in self._delivery_snapshot]

    def _set_generation(self, attempt_id: str) -> None:
        with self._cancel_lock:
            self._check_cancelled()
            self._write_generation(attempt_id)

    def _cancel_attempt(self) -> None:
        with self._cancel_lock:
            self._write_generation(str(uuid4()))

    def _check_deadline(self, deadline: float) -> None:
        self._check_cancelled()
        if time.monotonic() >= deadline:
            error_message = "deadline"
            raise self.Error(error_message)

    def _reset_prepared_open(self) -> None:
        self._opening = False
        self._pending["phase"] = "prepared"
        self._store()

    def _check_listener_readiness(self, deadline: float) -> None:
        if self._before_open is not None:
            self._before_open(deadline, self._check_cancelled)
        self._check_deadline(deadline)

    def _before_repeat_migration(self, deadline: float) -> None:
        """Validate the listener before legacy Stop/SetRepeat can change playback."""
        self._check_listener_readiness(deadline)
        self._repeat_migration = True

    def _open_candidate(self, params: dict[str, Any], deadline: float) -> Any:
        self._check_cancelled()
        self._asset_check()
        if params != {"item": {"file": VIRTUAL_FILE}}:
            error_message = "invalid_open"
            raise self.Error(error_message)
        self._check_listener_readiness(deadline)
        self._pending["phase"] = "opening"
        self._store()
        reservation = None
        content = self._pending["content_id"]
"""Durable fireplace selection and playback evidence regressions."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any, Self
from unittest.mock import Mock, patch
from uuid import UUID

from source_fixtures import reviewed

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "fireplace", ROOT / "scripts/host/ha_kodi_fireplace.py"
)
fireplace = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fireplace)


class Kodi:
    """Model kodi state and controlled responses for regression checks."""

    def __init__(self) -> None:
        self.file = None
        self.repeat = "off"
        self.speed = 0
        self.started = time.monotonic()
        self.calls = []

    def rpc(self, method, params, deadline) -> Any:
        self.calls.append((method, dict(params)))
        if method == "Player.GetActivePlayers":
            return (
                [{"playerid": 1, "type": "video", "playertype": "internal"}]
                if self.file
                else []
            )
        if method == "Player.GetItem":
            return {
                "item": {
                    "file": self.file,
                    "label": Path(self.file).name,
                    "title": Path(self.file).name,
                }
            }
        if method == "Player.GetProperties":
            elapsed = time.monotonic() - self.started
            return {
                "repeat": self.repeat,
                "speed": self.speed,
                "time": {
                    "hours": 0,
                    "minutes": 0,
                    "seconds": int(elapsed),
                    "milliseconds": int(elapsed % 1 * 1000),
                },
                "totaltime": {
                    "hours": 0,
                    "minutes": 10,
                    "seconds": 0,
                    "milliseconds": 0,
                },
            }
        if method == "Player.Open":
            self.file = params["item"]["file"]
            self.speed = 1
            self.started = time.monotonic()
            return "OK"
        if method == "Player.SetRepeat":
            self.repeat = params["repeat"]
            return "OK"
        if method == "Player.Stop":
            self.file = None
            self.speed = 0
            return "OK"
        raise AssertionError(method)


class FixtureBase(unittest.TestCase):
    """Exercise fixture base behavior with deterministic native fixtures."""

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.media = self.root / "one.webm"
        self.media.write_bytes(b"verified fireplace fixture")
        self.sha = hashlib.sha256(self.media.read_bytes()).hexdigest()
        self.kodi = Kodi()
        self.controllers = []

    def tearDown(self) -> None:
        for controller in self.controllers:
            controller.close()
        self.temp.cleanup()

    def controller(self) -> Any:
        controller = fireplace.FireplaceController(
            self.kodi.rpc,
            self.root / "owner.json",
            sources=[
                reviewed(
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
            operation_timeout=3,
            poll_interval=0.01,
        )
        self.controllers.append(controller)
        return controller


class RotationRegression(FixtureBase):
    """Exercise rotation regression behavior with deterministic native fixtures."""

    def test_a_second_success_cannot_reuse_the_only_source(self) -> None:
        controller = self.controller()
        self.assertEqual(controller.start()["state"], "playing")
        with self.assertRaises(
            fireplace.FireplaceError,
            msg="A second command must choose a different source or report failure",
        ):
            controller.start()

    def test_restart_cannot_forget_the_last_successful_source(self) -> None:
        controller = self.controller()
        self.assertEqual(controller.start()["state"], "playing")
        controller.close()
        recovered = self.controller()
        with self.assertRaises(
            fireplace.FireplaceError,
            msg="Restart must retain no-adjacent-repeat history",
        ):
            recovered.start()


class RotationCases(FixtureBase):
    """Exercise rotation cases behavior with deterministic native fixtures."""

    def multi(self, **options: Any) -> Any:
        sources = []
        for index in range(3):
            path = self.root / (str(index) + ".webm")
            path.write_bytes(("fireplace-" + str(index)).encode())
            sources.append(
                {
                    "id": "local-" + str(index),
rg: rig.yaml: No such file or directory (os error 2)
rg: pyproject.toml: No such file or directory (os error 2)
scripts/ci/phone_runtime_artifact.py:23:import unittest
scripts/ci/phone_runtime_artifact.py:65:    "ha_kodi_fireplace.py",
scripts/ci/phone_runtime_artifact.py:66:    "ha_kodi_fireplace_rotation.py",
scripts/ci/phone_runtime_artifact.py:67:    "ha_kodi_fireplace_policy.py",
scripts/ci/phone_runtime_artifact.py:68:    "ha_kodi_fireplace_readiness.py",
scripts/ci/phone_runtime_artifact.py:69:    "ha_kodi_fireplace_events.py",
scripts/ci/phone_runtime_artifact.py:72:    "kodi_fireplaces.json",
scripts/ci/phone_runtime_artifact.py:106:    "tests/kodi_fireplace/",
scripts/ci/phone_runtime_artifact.py:107:    "tests/kodi_fireplace_ha/",
scripts/ci/phone_runtime_artifact.py:199:def test_ids(suite: unittest.TestSuite) -> list[str]:
scripts/ci/phone_runtime_artifact.py:203:        if isinstance(item, unittest.TestSuite):
scripts/ci/phone_runtime_artifact.py:223:    """Run the real unittest loader and runner; record their observed counts."""
scripts/ci/phone_runtime_artifact.py:230:    directory = "tests/kodi_fireplace" if kind == "host" else "tests/kodi_fireplace_ha"
scripts/ci/phone_runtime_artifact.py:231:    suite = unittest.defaultTestLoader.discover(
scripts/ci/phone_runtime_artifact.py:242:    result = unittest.TextTestRunner(verbosity=2).run(suite)
scripts/ci/phone_runtime_artifact.py:523:    source = ROOT / "tests/kodi_fireplace/test_phone_isolated_runtime.py"

codex
The extracted helpers appear to preserve alias ordering, cancellation-before-consumption, and the original deadline across both passes. I’m now checking old versus new execution traces under injected failures and cancellation; the independent reviewer is also running the existing regression tests.
exec
/bin/bash -lc "timeout 60 python3 -B - <<'PY'
import ast
import itertools
import random
import subprocess
import types
from pathlib import Path

path = 'scripts/host/ha_kodi_fireplace_rotation.py'
old_text = subprocess.check_output(['git', 'show', ':' + path], text=True)
new_text = Path(path).read_text()

class Unavailable(Exception): pass
class ResolutionTimeout(Unavailable): pass

class Clock:
    def __init__(self): self.now = 0.0
    def monotonic(self): return self.now

names = {'_CandidateAttempts', '_draw_cycle', '_cycle_candidates', '_prepare_candidate', '_run_candidate_pass', '_run_candidates', '_preparation_slot', '_has_remaining_candidate'}

def load(text, clock):
    tree = ast.parse(text)
    methods = []
    extra = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            if node.name == '_CandidateAttempts': extra.append(node)
            if node.name == 'RotatingFireplaceController':
                methods = [n for n in node.body if isinstance(n, ast.FunctionDef) and n.name in names]
    module = ast.Module(body=[ast.ImportFrom(module='__future__', names=[ast.alias(name='annotations')], level=0), *extra, ast.ClassDef(name='Controller', bases=[], keywords=[], body=methods, decorator_list=[])], type_ignores=[])
    ast.fix_missing_locations(module)
    namespace = {'time': clock, 'SourceUnavailable': Unavailable, 'SourceResolutionTimeoutError': ResolutionTimeout, 'SOURCE_PREPARATION_TIMEOUT': 45.0}
    exec(compile(module, '<production-extraction>', 'exec'), namespace)
    return namespace['Controller']

class Policy:
    def __init__(self, h): self.h = h
    def eligible(self, source, cooldown):
        self.h.record('eligible', source['id'], cooldown)
        return source['eligible']
    def consume(self, content): self.h.record('consume', content)

class Harness:
    Error = RuntimeError
    def __init__(self, cls, clock, cancel_at, fresh, automatic):
        self.clock = clock
        self.trace = []
        self._automatic_epoch = 1 if automatic else None
        self._timeout = 20
        self._policy = Policy(self)
        self.cancel_at = cancel_at
        self.cancelled = False
        self.fresh = fresh
        self.pending = None
        for name in names:
            if hasattr(cls, name): setattr(self, name, types.MethodType(getattr(cls, name), self))
        # Full _cycle_candidates is tested separately; feed a fixed fresh draw here.
        self._cycle_candidates = self.fresh_candidates
    def record(self, *event):
        self.trace.append(event)
        if self.cancel_at is not None and len(self.trace) >= self.cancel_at: self.cancelled = True
    def _check_cancelled(self):
        self.record('check')
        if self.cancelled: raise self.Error('cancelled')
    def _prepare(self, source, request, deadline, *, resolve_until):
        self.pending = source
        self.record('prepare', source['id'], deadline, resolve_until)
        self.clock.now += source['cost']
        if source['outcome'] == 'unavailable': raise Unavailable('offline')
        if source['outcome'] == 'timeout': raise ResolutionTimeout('timeout')
        if source['outcome'] == 'error': raise self.Error('invalid_target')
    def _open_owned(self, deadline):
        self.record('open', self.pending['id'], deadline)
        if self.pending['outcome'] == 'open_error': raise self.Error('open_unconfirmed')
        return {'source': self.pending}
    def _cancel_attempt(self): self.record('cancel_attempt')
    def _await_progress(self, proof, deadline, *, final):
        source = proof['source']
        self.record('progress', source['id'], deadline, final)
        self._check_cancelled()
        if source['outcome'] == 'stalled':
            self.clock.now += 3
            return None
        return {'source_id': source['id']}
    def _publish(self, starting): self.record('publish')
    def fresh_candidates(self, *, new_cycle, excluded):
        self.record('fresh', new_cycle, tuple(sorted(excluded)))
        return [s.copy() for s in self.fresh if s['content_id'] not in excluded]

rng = random.Random(20261206)
scenarios = []
# Explicit exhausted-remainder, alias fallback and cross-pass flag cases.
for outcomes in itertools.product(['unavailable', 'timeout', 'stalled', 'ok'], repeat=3):
    rows = [dict(id=str(i), content_id='a' if i < 2 else 'b', kind='youtube' if i "'!= 1 else '"'local', eligible=True, outcome=o, cost=0) for i,o in enumerate(outcomes)]
    scenarios.append((rows, [dict(id='fresh', content_id='c', kind='local', eligible=True, outcome='unavailable', cost=0)], None, False))
for _ in range(3000):
    rows = [dict(id=str(i), content_id=rng.choice('abcd'), kind=rng.choice(['local','youtube']), eligible=rng.choice([True, True, False]), outcome=rng.choice(['unavailable','timeout','stalled','ok','error','open_error']), cost=rng.choice([0, 1, 8, 21])) for i in range(rng.randrange(7))]
    fresh = [dict(id='fresh'+str(i), content_id=rng.choice('abcdef'), kind=rng.choice(['local','youtube']), eligible=True, outcome=rng.choice(['unavailable','timeout','stalled','ok']), cost=rng.choice([0, 1, 8])) for i in range(rng.randrange(4))]
    scenarios.append((rows, fresh, rng.choice([None, 1, 3, 5, 9, 15, 25]), rng.choice([True,False])))
for n, (rows, fresh, cancel_at, automatic) in enumerate(scenarios):
    results = []
    for source in [old_text, new_text]:
        clock = Clock()
        cls = load(source, clock)
        h = Harness(cls, clock, cancel_at, fresh, automatic)
        try: result = ('result', h._run_candidates([r.copy() for r in rows], {}, {}, 20))
        except Exception as e: result = ('exception', type(e).__name__, str(e))
        results.append((result, h.trace, clock.now))
    if results[0] "'!= results[1]:
        print('"'DIFFERENCE', n, rows, fresh, cancel_at, results)
        raise SystemExit(1)
print(f'PASS: {len(scenarios)} old/new candidate executions have identical results, exceptions, side-effect traces and clock values.')
print('Checked: repeated content aliases, local fallback reorder, ineligible sources, empty passes, preparation failure/timeout, unconfirmed open, stalled playback, deadlines crossed during preparation, cancellation at seven trace positions, fresh-pass exclusions, automatic/manual cooldown flags.')
PY" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
exec
/bin/bash -lc "cat /home/ultra/.codex/skills/task-completion-selfcheck/SKILL.md; rg -n '"'^    def test_'"' tests/kodi_fireplace/test_preparation_budget.py tests/kodi_fireplace/test_rotation_dispatch_boundaries.py; nl -ba scripts/host/ha_kodi_fireplace_rotation.py | sed -n '1480,1595p'" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 0ms:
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
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:63:    def test_repeat_change_before_cleanup_preserves_the_matching_video(self) -> None:
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:76:    def test_repeat_change_after_stop_cannot_be_adopted_even_if_it_matches_prior(
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:89:    def test_repeat_change_after_restoration_cannot_be_adopted_for_fallback(
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:101:    def test_cancellation_during_each_final_fallback_read_prevents_dispatch(
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:154:    def test_actual_bridge_rejection_before_open_leaves_no_uncertain_journal(
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:200:    def test_repeat_supersession_during_pending_monitor_never_stops_the_video(
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:215:    def test_expiry_after_opening_journal_is_definitively_undispatched(self) -> None:
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:246:    def test_initial_repeat_arm_preserves_positive_supersession_through_failure(
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:258:    def test_owned_replacement_does_not_rearm_after_repeat_supersession(self) -> None:
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:290:    def test_stop_delivers_supersession_without_a_failing_followup_read(self) -> None:
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:331:    def test_repeat_change_during_durable_arm_is_returned_before_any_repeat_mutation(
tests/kodi_fireplace/test_rotation_dispatch_boundaries.py:353:    def test_close_cannot_discard_supersession_before_restart_cleanup(self) -> None:
tests/kodi_fireplace/test_preparation_budget.py:152:    def test_thirty_second_source_preparation_can_play(self) -> None:
tests/kodi_fireplace/test_preparation_budget.py:160:    def test_resolver_wait_honors_the_callers_longer_preparation_deadline(self) -> None:
tests/kodi_fireplace/test_preparation_budget.py:174:    def test_fallback_preparation_shares_the_default_launch_budget(self) -> None:
tests/kodi_fireplace/test_preparation_budget.py:212:    def test_preferred_online_timeouts_leave_a_usable_local_fallback_budget(
tests/kodi_fireplace/test_preparation_budget.py:226:    def test_failed_local_fallback_returns_to_untried_online_source(self) -> None:
tests/kodi_fireplace/test_preparation_budget.py:242:    def test_preparation_exhaustion_reports_timeout_without_opening(self) -> None:
tests/kodi_fireplace/test_preparation_budget.py:255:    def test_stop_cancels_extended_preparation_without_opening(self) -> None:
tests/kodi_fireplace/test_preparation_budget.py:288:    def test_source_diagnostics_do_not_expose_private_target(self) -> None:
tests/kodi_fireplace/test_preparation_budget.py:306:    def test_provider_request_logs_safe_stage_and_duration(self) -> None:
  1480	    def _prepare_candidate(
  1481	        self,
  1482	        source: dict[str, Any],
  1483	        request: dict[str, Any],
  1484	        deadline: float,
  1485	        resolve_until: float | None,
  1486	        remaining: list[dict[str, Any]],
  1487	    ) -> tuple[dict[str, Any] | None, bool]:
  1488	        """Prepare one alias, preserving its queue position when intent changes."""
  1489	        try:
  1490	            self._prepare(source, request, deadline, resolve_until=resolve_until)
  1491	            return self._open_owned(deadline), False
  1492	        except SourceUnavailable as error:
  1493	            # A pause or seek may cancel the actual local digest or resolver.
  1494	            # That is not evidence that this recording failed.
  1495	            self._check_cancelled()
  1496	            resolution_timed_out = isinstance(error, SourceResolutionTimeoutError)
  1497	            self._cancel_attempt()
  1498	            if not any(
  1499	                item["content_id"] == source["content_id"] for item in remaining
  1500	            ):
  1501	                self._policy.consume(source["content_id"])
  1502	            return None, resolution_timed_out
  1503	
  1504	    def _run_candidate_pass(
  1505	        self,
  1506	        candidates: list[dict[str, Any]],
  1507	        request: dict[str, Any],
  1508	        starting: dict[str, Any],
  1509	        deadline: float,
  1510	        attempts: _CandidateAttempts,
  1511	    ) -> tuple[dict[str, Any] | None, bool, bool]:
  1512	        """Try one finite candidate list within the original launch deadline."""
  1513	        resolution_timed_out = opened_source = False
  1514	        for index in range(len(candidates)):
  1515	            source = candidates[index]
  1516	            self._check_cancelled()
  1517	            if time.monotonic() >= deadline:
  1518	                break
  1519	            if source["content_id"] in attempts.dispatched or not self._policy.eligible(
  1520	                source, cooldown=self._automatic_epoch is not None
  1521	            ):
  1522	                continue
  1523	            source, resolve_until = self._preparation_slot(
  1524	                candidates, index, attempts.dispatched, deadline
  1525	            )
  1526	            attempts.attempted.add(source["content_id"])
  1527	            opened, timed_out = self._prepare_candidate(
  1528	                source, request, deadline, resolve_until, candidates[index + 1 :]
  1529	            )
  1530	            resolution_timed_out |= timed_out
  1531	            if opened is None:
  1532	                continue
  1533	            opened_source = True
  1534	            attempts.dispatched.add(source["content_id"])
  1535	            value = self._await_progress(
  1536	                opened,
  1537	                deadline,
  1538	                final=not self._has_remaining_candidate(
  1539	                    candidates[index + 1 :], attempts.dispatched
  1540	                ),
  1541	            )
  1542	            if value is not None:
  1543	                return value, resolution_timed_out, opened_source
  1544	            self._publish(starting)
  1545	        return None, resolution_timed_out, opened_source
  1546	
  1547	    def _run_candidates(
  1548	        self,
  1549	        candidates: list[dict[str, Any]],
  1550	        request: dict[str, Any],
  1551	        starting: dict[str, Any],
  1552	        deadline: float,
  1553	    ) -> dict[str, Any]:
  1554	        resolution_timed_out = opened_source = False
  1555	        attempts = _CandidateAttempts()
  1556	        candidates = list(candidates)
  1557	        # One exhausted remainder may lead to one fresh full draw. Both passes
  1558	        # retain the original deadline and never retry attempted footage.
  1559	        for cycle_pass in range(2):
  1560	            value, timed_out, opened = self._run_candidate_pass(
  1561	                candidates,
  1562	                request,
  1563	                starting,
  1564	                deadline,
  1565	                attempts,
  1566	            )
  1567	            resolution_timed_out |= timed_out
  1568	            opened_source |= opened
  1569	            if value is not None:
  1570	                return value
  1571	            self._check_cancelled()
  1572	            if cycle_pass or time.monotonic() >= deadline:
  1573	                break
  1574	            candidates = self._cycle_candidates(
  1575	                new_cycle=False, excluded=attempts.attempted
  1576	            )
  1577	            if not candidates:
  1578	                break
  1579	        self._check_cancelled()
  1580	        error_message = (
  1581	            "source_resolution_timeout"
  1582	            if resolution_timed_out and not opened_source
  1583	            else "sources_unavailable"
  1584	        )
  1585	        raise self.Error(error_message)
  1586	
  1587	    def _require_current_ownership(
  1588	        self, deadline: float, *, require_owned: bool, preserve_ended: bool
  1589	    ) -> None:
  1590	        """Capture the exact current file before an admitted replacement begins."""
  1591	        self._required_file = None
  1592	        if not preserve_ended:
  1593	            self._delivery_ended = None
  1594	        if not require_owned:
  1595	            return

 exited 124 in 59883ms:
exec
/bin/bash -lc "timeout 30 python3 -B - <<'PY'
import ast, itertools, random, subprocess, types
from pathlib import Path
path='scripts/host/ha_kodi_fireplace_rotation.py'
class Unavailable(Exception): pass
class ResolutionTimeout(Unavailable): pass
class Clock:
    now=0
    def monotonic(self): return self.now
clock=Clock()
names={'_prepare_candidate','_run_candidate_pass','_run_candidates','_preparation_slot','_has_remaining_candidate'}
def load(text):
    tree=ast.parse(text)
    extra=[n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='_CandidateAttempts']
    ctrl=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='RotatingFireplaceController')
    methods=[n for n in ctrl.body if isinstance(n,ast.FunctionDef) and n.name in names]
    module=ast.Module(body=[ast.ImportFrom(module='__future__',names=[ast.alias(name='annotations')],level=0),*extra,ast.ClassDef(name='Controller',bases=[],keywords=[],body=methods,decorator_list=[])],type_ignores=[])
    ast.fix_missing_locations(module)
    ns={'time':clock,'SourceUnavailable':Unavailable,'SourceResolutionTimeoutError':ResolutionTimeout,'SOURCE_PREPARATION_TIMEOUT':45}
    exec(compile(module,'<production-methods>','exec'),ns)
    return ns['Controller']
classes=[load(subprocess.check_output(['git','show',':'+path],text=True)),load(Path(path).read_text())]
class Policy:
    def __init__(self,h): self.h=h
    def eligible(self,s,*,cooldown): self.h.record('eligible',s['id'],cooldown); return s['eligible']
    def consume(self,c): self.h.record('consume',c)
class Harness:
    Error=RuntimeError
    def __init__(self,cls,cancel_at,fresh,automatic):
        self.trace=[]; self.cancel_at=cancel_at; self.cancelled=False; self.fresh=fresh
        self._automatic_epoch=1 if automatic else None; self._timeout=20; self._policy=Policy(self)
        for n in names:
            if hasattr(cls,n): setattr(self,n,types.MethodType(getattr(cls,n),self))
    def record(self,*event):
        self.trace.append(event)
        if self.cancel_at is not None and len(self.trace)>=self.cancel_at: self.cancelled=True
    def _check_cancelled(self):
        self.record('check')
        if self.cancelled: raise self.Error('cancelled')
    def _prepare(self,s,request,deadline,*,resolve_until):
        self.pending=s; self.record('prepare',s['id'],deadline,resolve_until); clock.now+=s['cost']
        if s['outcome']=='unavailable': raise Unavailable('offline')
        if s['outcome']=='timeout': raise ResolutionTimeout('timeout')
        if s['outcome']=='error': raise self.Error('invalid_target')
    def _open_owned(self,deadline):
        self.record('open',self.pending['id'],deadline)
        if self.pending['outcome']=='open_error': raise self.Error('open_unconfirmed')
        return {'source':self.pending}
    def _cancel_attempt(self): self.record('cancel_attempt')
    def _await_progress(self,proof,deadline,*,final):
        s=proof['source']; self.record('progress',s['id'],deadline,final); self._check_cancelled()
        if s['outcome']=='stalled': clock.now+=3; return None
        return {'source_id':s['id']}
    def _publish(self,starting): self.record('publish')
    def _cycle_candidates(self,*,new_cycle,excluded):
        self.record('fresh',new_cycle,tuple(sorted(excluded)))
        return [s.copy() for s in self.fresh if s['content_id'] not in excluded]
rng=random.Random(20261206)
scenarios=[]
for outcomes in itertools.product(['unavailable','timeout','stalled','ok'],repeat=3):
    rows=[dict(id=str(i),content_id='a' if i<2 else 'b',kind='local' if i==1 else 'youtube',eligible=True,outcome=o,cost=0) for i,o in enumerate(outcomes)]
    scenarios.append((rows,[dict(id='fresh',content_id='c',kind='local',eligible=True,outcome='unavailable',cost=0)],None,False))
for _ in range(3000):
    rows=[dict(id=str(i),content_id=rng.choice('abcd'),kind=rng.choice(['local','youtube']),eligible=rng.choice([True,True,False]),outcome=rng.choice(['unavailable','timeout','stalled','ok','error','open_error']),cost=rng.choice([0,1,8,21])) for i in range(rng.randrange(7))]
    fresh=[dict(id='fresh'+str(i),content_id=rng.choice('abcdef'),kind=rng.choice(['local','youtube']),eligible=True,outcome=rng.choice(['unavailable','timeout','stalled','ok']),cost=rng.choice([0,1,8])) for i in range(rng.randrange(4))]
    scenarios.append((rows,fresh,rng.choice([None,1,3,5,9,15,25]),rng.choice([True,False])))
for n,(rows,fresh,cancel_at,automatic) in enumerate(scenarios):
    results=[]
    for cls in classes:
        clock.now=0
        h=Harness(cls,cancel_at,fresh,automatic)
        try: result=('result',h._run_candidates([s.copy() for s in rows],{},{},20))
        except Exception as e: result=('exception',type(e).__name__,str(e))
        results.append((result,h.trace,clock.now))
    assert results[0]==results[1],(n,rows,fresh,cancel_at,results)
print(f'PASS: {len(scenarios)} old/new candidate executions have identical results, exceptions, side-effect traces and clock values.')
print('Checked: repeated content aliases, local fallback reorder, ineligible sources, empty passes, preparation failure/timeout, unconfirmed open, stalled playback, deadlines crossed during preparation, cancellation at seven trace positions, fresh-pass exclusions, automatic/manual cooldown flags.')
PY" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-integrated-review3-20261206
 succeeded in 0ms:
PASS: 3064 old/new candidate executions have identical results, exceptions, side-effect traces and clock values.
Checked: repeated content aliases, local fallback reorder, ineligible sources, empty passes, preparation failure/timeout, unconfirmed open, stalled playback, deadlines crossed during preparation, cancellation at seven trace positions, fresh-pass exclusions, automatic/manual cooldown flags.

codex
No actionable findings in the supplied diff.

Checked these concrete failure modes:

- **Alias fallback and local-source reordering:** the remainder is sliced after reordering; failed preparation preserves remaining aliases, while dispatched content is skipped.
- **Pause/stop during preparation:** cancellation still propagates before consuming the cycle position. Existing cancellation and dispatch-boundary tests passed.
- **Exhausted first pass:** attempted identities remain shared across passes, preventing retries of the same footage.
- **Timeout followed by failed playback:** timeout/opened flags accumulate across passes, preserving error classification and the original deadline.
- **Weighted-order regression:** shuffle, history tie-breaking, weights, and returned order remain unchanged.
- **Empty/ineligible candidates and preparation/open errors:** old and new implementations produced identical results, exceptions, and side-effect traces.

Verification: **32 regression tests passed**; **3,064 old/new differential scenarios** with injected failures, deadline advances, and cancellation produced identical behavior.
tokens used
53,383
