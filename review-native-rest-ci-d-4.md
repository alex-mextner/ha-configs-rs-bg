## Sol [ux] [ok]

`/home/ultra/.local/bin/codex exec -s read-only -C /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206 --ephemeral -m gpt-6.1-sol -c model_reasoning_effort="high" -`

No actionable findings.

Checked these concrete failure modes:

- **Shell injection:** both install commands pass fixed, quoted package arguments. In-memory shell probes confirmed the exact arguments.
- **False success after installation failure:** simulated pip exit code 42 stopped subsequent execution in both workflows.
- **Dependency mismatch:** both pins exactly match [Home Assistant 2026.9.3’s REST manifest](https://raw.githubusercontent.com/home-assistant/core/2026.9.3/homeassistant/components/rest/manifest.json).
- **SSRF and secret leakage:** traced the newly enabled REST test; it replaces the configured endpoint with loopback and uses a fixture token, without loading real secrets.
- **Unsafe deserialization and path traversal:** the additions introduce no input-derived paths or parser expressions; the REST test receives fixed JSON.
- **Misleading artifact success:** traced receipt generation and packaging; test errors prevent a successful receipt and block downstream packaging.

Shell syntax and `git diff --check` passed. Full HA tests were not run because Home Assistant is absent locally; runtime compatibility remains unverified.

stderr:
OpenAI Codex v0.163.0
--------
workdir: /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
model: gpt-6.1-sol
provider: openai
approval: on-request
sandbox: read-only
reasoning effort: high
reasoning summaries: none
session id: 01a24cff-b5a5-7761-8430-0ebdf46cbec1
--------
user
Review this uncommitted git diff for bugs, regressions, security issues, and missing tests. Before concluding the diff is fine, actively try to find a way it is WRONG: walk through concrete failure scenarios (edge cases, concurrent access, malformed or adversarial input, a caller/integration point you haven't traced) and genuinely attempt to break the change, rather than skimming it for obviously bad code. Only report 'no issues' after you have tried specific scenarios and failed to break it — a skim is not a review.

Every verdict must show that work, not just an opinion:
- A FINDING must cite file:line and describe a concrete failure scenario — the input or state that triggers it and what goes wrong.
- A CLEAN verdict (no findings) must explicitly state which specific failure modes you checked and why each is ruled out, e.g. 'checked: race condition on concurrent writes to X — none found, guarded by a lock at Y; checked: injection via the user-supplied Z — sanitized before use at W'. A bare 'looks good' or 'no issues found' with no such statement is not an acceptable answer.

Return only actionable findings (or the clean-verdict statement above). Do not edit files.

Additional focus selected for this diff:
- Focus specifically on SECURITY: injection, broken authn/authz, secret handling, unsafe deserialization, path traversal, and SSRF. Think like a security-paranoid reviewer: assume the worst actor and the worst case, and actively probe every input, trust boundary, and secret-handling path for a way to break it before concluding the change is safe. Flag exploitable issues, not theoretical ones.

Focus on INFORMATION DESIGN and USER EXPERIENCE, including backend contracts that drive visible UI, CLI output, notifications, validation and progress. Require actor, concrete action, named object and meaningful outcome; keep before/after values and dependency direction when needed. Bad: 'Made 2 updates' and 'linked a task'. Good: 'Linked 2 tasks' and 'Linked task TS-42: Make everything good' with a real task link. Mixed groups must name the actual action families. Distinguish success, partial success, failure, pending and unknown; an attempted operation is not completed. Preserve legacy/deleted/private-object meaning without leaking permission-protected names, exposing UUIDs or inventing links. Prefer recognition over recall, useful hierarchy and progressive disclosure that retains the summary. Check keyboard/disclosure semantics, link purpose, screen-reader labels, mobile reflow and accessible full titles without hover. Name the affected scenario, evidence, user impact and a concrete better result; skip subjective cosmetic nits. Do not claim screenshot or live UX verification without actual visual evidence.

Use high reasoning effort.

```diff
diff --git a/.github/workflows/kodi-fireplace.yml b/.github/workflows/kodi-fireplace.yml
index 4b698e6..bc314ce 100644
--- a/.github/workflows/kodi-fireplace.yml
+++ b/.github/workflows/kodi-fireplace.yml
@@ -57,7 +57,9 @@ jobs:
           task_started=$SECONDS
           trap 'rc=$?; printf "%s completed rc=%s elapsed=%ss log=%s\n" "$(date -Is)" "$rc" "$((SECONDS-task_started))" "$task_log"; exit "$rc"' EXIT
           printf '%s starting log=%s\n' "$(date -Is)" "$task_log"
-          python3 -m pip install 'homeassistant==2026.9.3'
+          # Exact requirements of the REST component in the pinned HA version.
+          python3 -m pip install \
+            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
           python3 -m unittest discover -s tests/kodi_fireplace_ha -v
       - uses: actions/upload-artifact@v4
         if: always()
diff --git a/.github/workflows/kodi-phone-artifact.yml b/.github/workflows/kodi-phone-artifact.yml
index c91b0e6..294244c 100644
--- a/.github/workflows/kodi-phone-artifact.yml
+++ b/.github/workflows/kodi-phone-artifact.yml
@@ -89,7 +89,9 @@ jobs:
           task_started=$SECONDS
           printf '%s start log=%s\n' "$(date -Is)" "$task_log"
           trap 'rc=$?; printf "%s complete rc=%s elapsed=%ss log=%s\n" "$(date -Is)" "$rc" "$((SECONDS-task_started))" "$task_log"; exit "$rc"' EXIT
-          python3 -m pip install 'homeassistant==2026.9.3'
+          # Exact requirements of the REST component in the pinned HA version.
+          python3 -m pip install \
+            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
       - name: Execute the real power and fireplace scripts in Home Assistant
         run: python3 scripts/ci/phone_runtime_artifact.py receipt ha --out .ci/phone/ha
       - name: Collect automatic private diagnostic logs

```
warning: Codex could not find bubblewrap on PATH. Install bubblewrap with your OS package manager. See the sandbox prerequisites: https://developers.openai.com/codex/concepts/sandboxing#prerequisites. Codex will use the bundled bubblewrap in the meantime.
2026-12-06T20:15:57.749348Z ERROR rmcp::transport::worker: worker quit with fatal: Transport channel closed, when AuthRequired(AuthRequiredError { www_authenticate_header: "Bearer realm=\"OAuth\", resource_metadata=\"https://mcp.notion.com/.well-known/oauth-protected-resource/mcp\", scope=\"default\"" })
2026-12-06T20:15:57.900592Z ERROR rmcp::transport::worker: worker quit with fatal: Transport channel closed, when AuthRequired(AuthRequiredError { www_authenticate_header: "Bearer error=\"invalid_token\", error_description=\"No authorization provided\", resource_metadata=\"https://mcp.neon.tech/.well-known/oauth-protected-resource/mcp\"" })
codex
I’ll trace both CI workflows and their test entry points, then probe the added dependencies for security and compatibility failures. I’ll keep the review read-only.

exec
/bin/bash -lc 'cat /home/ultra/.codex/skills/delegate-work-to-subagents/SKILL.md /home/ultra/.codex/skills/adversarial-verification/SKILL.md /home/ultra/.codex/skills/gan-critic-loop/SKILL.md /home/ultra/.agents/skills/review/SKILL.md' in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
 succeeded in 0ms:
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
I’m applying the adversarial-verification skill and delegating an independent check of dependency compatibility. The initial shell read failed because the sandbox could not initialize; the read-only retry succeeded.

2026-12-06T20:16:24.521039Z ERROR codex_core::tools::router: error=collab spawn failed: Fatal error: failed to load model context for thread 01a24cff-b5a5-7761-8430-0ebdf46cbec1: invalid thread-store request: no rollout found for thread id 01a24cff-b5a5-7761-8430-0ebdf46cbec1
exec
/bin/bash -lc 'git status --short && git diff -- .github/workflows/kodi-fireplace.yml .github/workflows/kodi-phone-artifact.yml && nl -ba .github/workflows/kodi-fireplace.yml && nl -ba .github/workflows/kodi-phone-artifact.yml && rg --files tests/kodi_fireplace_ha scripts/ci | head -60' in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
 succeeded in 0ms:
 M .github/workflows/kodi-fireplace.yml
 M .github/workflows/kodi-phone-artifact.yml
diff --git a/.github/workflows/kodi-fireplace.yml b/.github/workflows/kodi-fireplace.yml
index 4b698e6..bc314ce 100644
--- a/.github/workflows/kodi-fireplace.yml
+++ b/.github/workflows/kodi-fireplace.yml
@@ -57,7 +57,9 @@ jobs:
           task_started=$SECONDS
           trap 'rc=$?; printf "%s completed rc=%s elapsed=%ss log=%s\n" "$(date -Is)" "$rc" "$((SECONDS-task_started))" "$task_log"; exit "$rc"' EXIT
           printf '%s starting log=%s\n' "$(date -Is)" "$task_log"
-          python3 -m pip install 'homeassistant==2026.9.3'
+          # Exact requirements of the REST component in the pinned HA version.
+          python3 -m pip install \
+            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
           python3 -m unittest discover -s tests/kodi_fireplace_ha -v
       - uses: actions/upload-artifact@v4
         if: always()
diff --git a/.github/workflows/kodi-phone-artifact.yml b/.github/workflows/kodi-phone-artifact.yml
index c91b0e6..294244c 100644
--- a/.github/workflows/kodi-phone-artifact.yml
+++ b/.github/workflows/kodi-phone-artifact.yml
@@ -89,7 +89,9 @@ jobs:
           task_started=$SECONDS
           printf '%s start log=%s\n' "$(date -Is)" "$task_log"
           trap 'rc=$?; printf "%s complete rc=%s elapsed=%ss log=%s\n" "$(date -Is)" "$rc" "$((SECONDS-task_started))" "$task_log"; exit "$rc"' EXIT
-          python3 -m pip install 'homeassistant==2026.9.3'
+          # Exact requirements of the REST component in the pinned HA version.
+          python3 -m pip install \
+            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
       - name: Execute the real power and fireplace scripts in Home Assistant
         run: python3 scripts/ci/phone_runtime_artifact.py receipt ha --out .ci/phone/ha
       - name: Collect automatic private diagnostic logs
     1	name: Kodi fireplace regressions
     2	
     3	on:
     4	  push:
     5	  pull_request:
     6	  workflow_dispatch:
     7	
     8	permissions:
     9	  contents: read
    10	
    11	jobs:
    12	  host-controller:
    13	    runs-on: ubuntu-24.04
    14	    timeout-minutes: 10
    15	    steps:
    16	      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
    17	        with:
    18	          persist-credentials: false
    19	      - uses: actions/setup-python@v6.2.0
    20	        with:
    21	          python-version: "3.13"
    22	      - name: Exercise rotation, ownership, cancellation, and authenticated manifest delivery
    23	        shell: bash
    24	        run: |
    25	          set -Eeuo pipefail
    26	          umask 077
    27	          task_log="/tmp/kodi-fireplace-host-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}.log"
    28	          exec > >(tee -a "$task_log") 2>&1
    29	          task_started=$SECONDS
    30	          trap 'rc=$?; printf "%s completed rc=%s elapsed=%ss log=%s\n" "$(date -Is)" "$rc" "$((SECONDS-task_started))" "$task_log"; exit "$rc"' EXIT
    31	          printf '%s starting log=%s\n' "$(date -Is)" "$task_log"
    32	          python3 -m unittest discover -s tests/kodi_fireplace -v
    33	      - uses: actions/upload-artifact@v4
    34	        if: always()
    35	        with:
    36	          name: kodi-fireplace-host-${{ github.run_id }}-${{ github.run_attempt }}
    37	          path: /tmp/kodi-fireplace-host-*.log
    38	          retention-days: 14
    39	
    40	  home-assistant-script:
    41	    runs-on: ubuntu-24.04
    42	    timeout-minutes: 15
    43	    steps:
    44	      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
    45	        with:
    46	          persist-credentials: false
    47	      - uses: actions/setup-python@v6.2.0
    48	        with:
    49	          python-version: "3.14"
    50	      - name: Execute the actual YAML in the production Home Assistant version
    51	        shell: bash
    52	        run: |
    53	          set -Eeuo pipefail
    54	          umask 077
    55	          task_log="/tmp/kodi-fireplace-ha-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}.log"
    56	          exec > >(tee -a "$task_log") 2>&1
    57	          task_started=$SECONDS
    58	          trap 'rc=$?; printf "%s completed rc=%s elapsed=%ss log=%s\n" "$(date -Is)" "$rc" "$((SECONDS-task_started))" "$task_log"; exit "$rc"' EXIT
    59	          printf '%s starting log=%s\n' "$(date -Is)" "$task_log"
    60	          # Exact requirements of the REST component in the pinned HA version.
    61	          python3 -m pip install \
    62	            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
    63	          python3 -m unittest discover -s tests/kodi_fireplace_ha -v
    64	      - uses: actions/upload-artifact@v4
    65	        if: always()
    66	        with:
    67	          name: kodi-fireplace-ha-${{ github.run_id }}-${{ github.run_attempt }}
    68	          path: /tmp/kodi-fireplace-ha-*.log
    69	          retention-days: 14
     1	name: Phone receiver artifact
     2	
     3	on:
     4	  push:
     5	    paths:
     6	      - ".github/workflows/kodi-phone-artifact.yml"
     7	      - "scripts/ci/phone_runtime_artifact.py"
     8	      - "scripts/host/**"
     9	      - "custom_components/ekf_appliances/**"
    10	      - "tests/kodi_fireplace/**"
    11	      - "tests/kodi_fireplace_ha/**"
    12	      - "requirements/kodi-phone-host.txt"
    13	      - "packages/living_room_fireplace.yaml"
    14	      - "packages/ambient_media.yaml"
    15	      - "scripts/ha/morskie_svinki_na_proektore.json"
    16	      - "tests/fireplace_media/fixtures/guinea-pig-playback-before.json"
    17	      - "docs/kodi-phone-*"
    18	  pull_request:
    19	    paths:
    20	      - ".github/workflows/kodi-phone-artifact.yml"
    21	      - "scripts/ci/phone_runtime_artifact.py"
    22	      - "scripts/host/**"
    23	      - "custom_components/ekf_appliances/**"
    24	      - "tests/kodi_fireplace/**"
    25	      - "tests/kodi_fireplace_ha/**"
    26	      - "requirements/kodi-phone-host.txt"
    27	      - "packages/living_room_fireplace.yaml"
    28	      - "packages/ambient_media.yaml"
    29	      - "scripts/ha/morskie_svinki_na_proektore.json"
    30	      - "tests/fireplace_media/fixtures/guinea-pig-playback-before.json"
    31	      - "docs/kodi-phone-*"
    32	  workflow_dispatch:
    33	
    34	permissions:
    35	  contents: read
    36	
    37	env:
    38	  PHONE_SOURCE_SHA: ${{ github.event.pull_request.head.sha || github.sha }}
    39	
    40	jobs:
    41	  host-contract:
    42	    runs-on: ubuntu-24.04
    43	    timeout-minutes: 15
    44	    steps:
    45	      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
    46	        with:
    47	          persist-credentials: false
    48	          ref: ${{ env.PHONE_SOURCE_SHA }}
    49	      - uses: actions/setup-python@a309ff8b426b58ec0e2a45f0f869d46889d02405 # v6.2.0
    50	        with:
    51	          python-version: "3.13.5"
    52	      - name: Run the complete host contracts on the deployed Python version
    53	        run: python3 scripts/ci/phone_runtime_artifact.py receipt host --out .ci/phone/host
    54	      - name: Collect automatic private diagnostic logs
    55	        if: always()
    56	        shell: bash
    57	        run: |
    58	          set -euo pipefail
    59	          mkdir -p .ci/phone/host
    60	          for task_log in /tmp/phone-runtime-artifact-*.log; do
    61	            if [ -f "$task_log" ]; then cp "$task_log" .ci/phone/host/; fi
    62	          done
    63	      - uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02 # v4
    64	        if: always()
    65	        with:
    66	          name: phone-host-${{ github.run_id }}-${{ github.run_attempt }}
    67	          path: .ci/phone/host/
    68	          if-no-files-found: error
    69	          retention-days: 14
    70	
    71	  native-ha-contract:
    72	    runs-on: ubuntu-24.04
    73	    timeout-minutes: 15
    74	    steps:
    75	      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
    76	        with:
    77	          persist-credentials: false
    78	          ref: ${{ env.PHONE_SOURCE_SHA }}
    79	      - uses: actions/setup-python@a309ff8b426b58ec0e2a45f0f869d46889d02405 # v6.2.0
    80	        with:
    81	          python-version: "3.14"
    82	      - name: Install the actual production Home Assistant version
    83	        shell: bash
    84	        run: |
    85	          set -Eeuo pipefail
    86	          umask 077
    87	          task_log="/tmp/phone-runtime-artifact-ha-install-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}.log"
    88	          exec > >(tee -a "$task_log") 2>&1
    89	          task_started=$SECONDS
    90	          printf '%s start log=%s\n' "$(date -Is)" "$task_log"
    91	          trap 'rc=$?; printf "%s complete rc=%s elapsed=%ss log=%s\n" "$(date -Is)" "$rc" "$((SECONDS-task_started))" "$task_log"; exit "$rc"' EXIT
    92	          # Exact requirements of the REST component in the pinned HA version.
    93	          python3 -m pip install \
    94	            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
    95	      - name: Execute the real power and fireplace scripts in Home Assistant
    96	        run: python3 scripts/ci/phone_runtime_artifact.py receipt ha --out .ci/phone/ha
    97	      - name: Collect automatic private diagnostic logs
    98	        if: always()
    99	        shell: bash
   100	        run: |
   101	          set -euo pipefail
   102	          mkdir -p .ci/phone/ha
   103	          for task_log in /tmp/phone-runtime-artifact-*.log; do
   104	            if [ -f "$task_log" ]; then cp "$task_log" .ci/phone/ha/; fi
   105	          done
   106	      - uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02 # v4
   107	        if: always()
   108	        with:
   109	          name: phone-ha-${{ github.run_id }}-${{ github.run_attempt }}
   110	          path: .ci/phone/ha/
   111	          if-no-files-found: error
   112	          retention-days: 14
   113	
   114	  complete-runtime:
   115	    needs: [host-contract, native-ha-contract]
   116	    runs-on: ubuntu-24.04
   117	    timeout-minutes: 10
   118	    steps:
   119	      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
   120	        with:
   121	          persist-credentials: false
   122	          ref: ${{ env.PHONE_SOURCE_SHA }}
   123	      - uses: actions/setup-python@a309ff8b426b58ec0e2a45f0f869d46889d02405 # v6.2.0
   124	        with:
   125	          python-version: "3.13.5"
   126	      - uses: actions/download-artifact@d3f86a106a0bac45b974a628896c90dbdf5c8093
   127	        with:
   128	          name: phone-host-${{ github.run_id }}-${{ github.run_attempt }}
   129	          path: .ci/phone-evidence/host
   130	      - uses: actions/download-artifact@d3f86a106a0bac45b974a628896c90dbdf5c8093
   131	        with:
   132	          name: phone-ha-${{ github.run_id }}-${{ github.run_attempt }}
   133	          path: .ci/phone-evidence/ha
   134	      - name: Verify both receipts and package every runtime dependency
   135	        run: python3 scripts/ci/phone_runtime_artifact.py package --evidence .ci/phone-evidence --out .ci/phone-dist
   136	      - uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02 # v4
   137	        with:
   138	          name: phone-runtime-${{ env.PHONE_SOURCE_SHA }}-${{ github.run_id }}-${{ github.run_attempt }}
   139	          path: |
   140	            .ci/phone-dist/*.tar.gz
   141	            .ci/phone-dist/artifact-receipt.json
   142	          if-no-files-found: error
   143	          retention-days: 30
   144	      - uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02 # v4
   145	        if: always()
   146	        with:
   147	          name: phone-packaging-log-${{ github.run_id }}-${{ github.run_attempt }}
   148	          path: /tmp/phone-runtime-artifact-*.log
   149	          if-no-files-found: error
   150	          retention-days: 14
scripts/ci/__init__.py
scripts/ci/audit_fireplace_media.py
scripts/ci/wait_ha_regressions.py
scripts/ci/record_airplay_runtime.py
scripts/ci/package_airplay_artifact.py
scripts/ci/uxplay-kodi-source.json
scripts/ci/discover_fireplace_media.py
scripts/ci/merge_fireplace_pages.py
scripts/ci/phone_runtime_artifact.py
scripts/ci/prepare_airplay_eld_fixture.py
scripts/ci/airplay_ci_logging.py
scripts/ci/fireplace-media-candidates.json
scripts/ci/confirm_fireplace_pairs.py
tests/kodi_fireplace_ha/__init__.py
tests/kodi_fireplace_ha/test_guinea_pig_playback.py
tests/kodi_fireplace_ha/test_fresh_status_rest.py
tests/kodi_fireplace_ha/test_living_room_fireplace.py
tests/kodi_fireplace_ha/test_phone_power_contract.py

exec
/bin/bash -lc "rg -n 'rest|jsonpath|xmltodict|requirements|skip_pip|pip|async_setup|http|localhost|127\\.0\\.0\\.1|receipt|subprocess|SOURCE_SHA|log' tests/kodi_fireplace_ha scripts/ci/phone_runtime_artifact.py && rg --files -g '*rest*manifest*' -g '*jsonpath*' -g '*xmltodict*' -g 'pyvenv.cfg' -g 'rig.yaml' -g 'AGENTS.md' -g '*ambient*' . /home/ultra/work/ha-ambient-review-20261206 2>/dev/null | head -80" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
 succeeded in 0ms:
scripts/ci/phone_runtime_artifact.py:17:import subprocess
scripts/ci/phone_runtime_artifact.py:39:    "https://files.pythonhosted.org/packages/5a/84/44687a29792a70e111c5c477230a72c4b957d88d16141199bf9acb7537a3/"
scripts/ci/phone_runtime_artifact.py:60:    "ha_host_http.py",
scripts/ci/phone_runtime_artifact.py:91:    "requirements/kodi-phone-host.txt",
scripts/ci/phone_runtime_artifact.py:117:        "test_phone_http",
scripts/ci/phone_runtime_artifact.py:147:    return subprocess.check_output([executable, *arguments], cwd=ROOT)  # noqa: S603 - fixed git inspection commands, never a shell.
scripts/ci/phone_runtime_artifact.py:158:    require(head == os.environ.get("PHONE_SOURCE_SHA"), "checkout_commit_mismatch")
scripts/ci/phone_runtime_artifact.py:222:def receipt(kind: str, destination: Path) -> None:
scripts/ci/phone_runtime_artifact.py:246:        "schema": "phone-ci-receipt/v1",
scripts/ci/phone_runtime_artifact.py:267:    (destination / (kind + "-receipt.json")).write_bytes(json_bytes(value))
scripts/ci/phone_runtime_artifact.py:291:def validate_receipt(
scripts/ci/phone_runtime_artifact.py:296:        "schema": "phone-ci-receipt/v1",
scripts/ci/phone_runtime_artifact.py:314:        "receipt_source_or_result_mismatch",
scripts/ci/phone_runtime_artifact.py:321:        "receipt_test_count_invalid",
scripts/ci/phone_runtime_artifact.py:325:        "receipt_module_missing",
scripts/ci/phone_runtime_artifact.py:330:        "receipt_module_count_invalid",
scripts/ci/phone_runtime_artifact.py:334:        require(versions.get("python") == HOST_PYTHON, "receipt_host_python_mismatch")
scripts/ci/phone_runtime_artifact.py:339:            "receipt_native_ha_mismatch",
scripts/ci/phone_runtime_artifact.py:345:    require(urlsplit(url).scheme == "https", "dependency_scheme_invalid")
scripts/ci/phone_runtime_artifact.py:394:    receipts = [
scripts/ci/phone_runtime_artifact.py:415:            "httpserve",
scripts/ci/phone_runtime_artifact.py:426:        url = f"https://raw.githubusercontent.com/{UPSTREAM_REPOSITORY}/{UPSTREAM_COMMIT}/{relative}"
scripts/ci/phone_runtime_artifact.py:431:    receipts.append(upstream)
scripts/ci/phone_runtime_artifact.py:442:        url = f"https://raw.githubusercontent.com/{SMARTTUBE_REPOSITORY}/{SMARTTUBE_COMMIT}/{relative}"
scripts/ci/phone_runtime_artifact.py:447:    license_url = f"https://raw.githubusercontent.com/{SMARTTUBE_REPOSITORY}/{SMARTTUBE_COMMIT}/{SMARTTUBE_LICENSE}"
scripts/ci/phone_runtime_artifact.py:452:    receipts.append(
scripts/ci/phone_runtime_artifact.py:460:    return files, receipts
scripts/ci/phone_runtime_artifact.py:543:            subprocess.run(  # noqa: S603 - exact interpreter and reviewed isolated probe
scripts/ci/phone_runtime_artifact.py:563:    """Bind both genuine receipts to one self-contained runtime archive."""
scripts/ci/phone_runtime_artifact.py:569:        receipt_path = evidence / kind / (kind + "-receipt.json")
scripts/ci/phone_runtime_artifact.py:571:        value = json.loads(receipt_path.read_bytes())
scripts/ci/phone_runtime_artifact.py:576:        validate_receipt(value, kind, manifest, context)
scripts/ci/phone_runtime_artifact.py:577:        files["evidence/" + kind + "-receipt.json"] = (receipt_path.read_bytes(), 0o644)
scripts/ci/phone_runtime_artifact.py:578:    dependencies_files, dependency_receipts = dependencies()
scripts/ci/phone_runtime_artifact.py:581:    files["evidence/dependencies.json"] = (json_bytes(dependency_receipts), 0o644)
scripts/ci/phone_runtime_artifact.py:620:    (destination / "artifact-receipt.json").write_bytes(json_bytes(proof))
scripts/ci/phone_runtime_artifact.py:621:    print(json.dumps(proof, sort_keys=True))  # noqa: T201 - public exact-artifact receipt, no runtime configuration.
scripts/ci/phone_runtime_artifact.py:628:    tests = sub.add_parser("receipt")
scripts/ci/phone_runtime_artifact.py:635:    if args.command == "receipt":
scripts/ci/phone_runtime_artifact.py:636:        receipt(args.kind, args.out)
scripts/ci/phone_runtime_artifact.py:644:    def __init__(self, stream: Any, log: Any) -> None:
scripts/ci/phone_runtime_artifact.py:645:        """Keep the terminal destination and automatic private diagnostic log."""
scripts/ci/phone_runtime_artifact.py:646:        self.stream, self.log = stream, log
scripts/ci/phone_runtime_artifact.py:650:        self.log.write(value)
scripts/ci/phone_runtime_artifact.py:655:        self.log.flush()
scripts/ci/phone_runtime_artifact.py:660:    """Record stages and the real result to a unique private automatic /tmp log."""
scripts/ci/phone_runtime_artifact.py:663:    fd, path = tempfile.mkstemp(prefix="phone-runtime-artifact-" + stamp, suffix=".log")
scripts/ci/phone_runtime_artifact.py:666:        os.fdopen(fd, "w", encoding="utf-8") as log,
scripts/ci/phone_runtime_artifact.py:667:        redirect_stdout(LoggedStream(sys.stdout, log)),
scripts/ci/phone_runtime_artifact.py:668:        redirect_stderr(LoggedStream(sys.stderr, log)),
scripts/ci/phone_runtime_artifact.py:670:        sys.stderr.write(f"{datetime.now(UTC).isoformat()} start log={path}\n")
scripts/ci/phone_runtime_artifact.py:676:        except subprocess.CalledProcessError as error:
scripts/ci/phone_runtime_artifact.py:684:                f"elapsed={time.monotonic() - started:.3f}s log={path}\n"
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:35:        loader.async_setup(self.hass)
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:36:        frame.async_setup(self.hass)
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:50:            ("rest_command", "host_ambient_media_order"),
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:83:        if name == "rest_command.host_ambient_media_order":
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:86:            payload = self.package["rest_command"]["host_ambient_media_order"][
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:114:                "rest_command.host_ambient_media_order",
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:143:                ["todo.get_items", "rest_command.host_ambient_media_order"],
tests/kodi_fireplace_ha/test_phone_power_contract.py:9:import logging
tests/kodi_fireplace_ha/test_phone_power_contract.py:38:        self.logger = logging.getLogger("phone-native-contract")
tests/kodi_fireplace_ha/test_phone_power_contract.py:143:        loader.async_setup(self.hass)
tests/kodi_fireplace_ha/test_phone_power_contract.py:232:            http=lambda _deadline: snapshot,
tests/kodi_fireplace_ha/test_fresh_status_rest.py:12:from aiohttp import web
tests/kodi_fireplace_ha/test_fresh_status_rest.py:14:from homeassistant.components.rest import create_rest_data_from_config
tests/kodi_fireplace_ha/test_fresh_status_rest.py:15:from homeassistant.components.rest.schema import CONFIG_SCHEMA
tests/kodi_fireplace_ha/test_fresh_status_rest.py:32:            loader.async_setup(hass)
tests/kodi_fireplace_ha/test_fresh_status_rest.py:33:            frame.async_setup(hass)
tests/kodi_fireplace_ha/test_fresh_status_rest.py:35:            raw = package["rest"][0]
tests/kodi_fireplace_ha/test_fresh_status_rest.py:36:            config = CONFIG_SCHEMA({"rest": package["rest"]})["rest"][0]
tests/kodi_fireplace_ha/test_fresh_status_rest.py:69:            site = web.TCPSite(runner, "127.0.0.1", 0)
tests/kodi_fireplace_ha/test_fresh_status_rest.py:73:                config["resource"] = f"http://127.0.0.1:{port}/kodi/fireplace"
tests/kodi_fireplace_ha/test_fresh_status_rest.py:74:                rest = create_rest_data_from_config(hass, config)
tests/kodi_fireplace_ha/test_fresh_status_rest.py:75:                await rest.async_update()
tests/kodi_fireplace_ha/test_fresh_status_rest.py:76:                self.assertIsNone(rest.last_exception)
tests/kodi_fireplace_ha/test_fresh_status_rest.py:77:                proof = json.loads(rest.data)
tests/kodi_fireplace_ha/test_living_room_fireplace.py:107:        loader.async_setup(self.hass)
tests/kodi_fireplace_ha/test_living_room_fireplace.py:108:        frame.async_setup(self.hass)
tests/kodi_fireplace_ha/test_living_room_fireplace.py:125:        self.rest_status = 200
tests/kodi_fireplace_ha/test_living_room_fireplace.py:126:        self.rest_overrides = {}
tests/kodi_fireplace_ha/test_living_room_fireplace.py:171:                "rest_command",
tests/kodi_fireplace_ha/test_living_room_fireplace.py:182:            "rest_command.host_kodi_fireplace": self.start_playback,
tests/kodi_fireplace_ha/test_living_room_fireplace.py:183:            "rest_command.host_kodi_fireplace_preflight": self.preflight,
tests/kodi_fireplace_ha/test_living_room_fireplace.py:184:            "rest_command.host_kodi_fireplace_control": self.control,
tests/kodi_fireplace_ha/test_living_room_fireplace.py:248:        payload = self.package["rest_command"]["host_kodi_fireplace"]["payload"]
tests/kodi_fireplace_ha/test_living_room_fireplace.py:262:            **self.rest_overrides,
tests/kodi_fireplace_ha/test_living_room_fireplace.py:268:        return {"status": self.rest_status, "content": response}
tests/kodi_fireplace_ha/test_living_room_fireplace.py:378:            if action == "rest_command.host_kodi_fireplace"
tests/kodi_fireplace_ha/test_living_room_fireplace.py:398:            "A valid REST receipt must reach the independent HA readback",
tests/kodi_fireplace_ha/test_living_room_fireplace.py:409:            ["rest_command.host_kodi_fireplace_preflight"],
tests/kodi_fireplace_ha/test_living_room_fireplace.py:421:            ["rest_command.host_kodi_fireplace_preflight"],
tests/kodi_fireplace_ha/test_living_room_fireplace.py:450:                    ("rest_command.host_kodi_fireplace_control", {"action": action}),
tests/kodi_fireplace_ha/test_living_room_fireplace.py:484:                if call[0] != "rest_command.host_kodi_fireplace_preflight"
tests/kodi_fireplace_ha/test_living_room_fireplace.py:490:                    "rest_command.host_kodi_fireplace",
tests/kodi_fireplace_ha/test_living_room_fireplace.py:577:                if call[0] != "rest_command.host_kodi_fireplace_preflight"
tests/kodi_fireplace_ha/test_living_room_fireplace.py:632:    async def test_http_success_without_the_observed_unique_title_is_failure_and_never_retried(
tests/kodi_fireplace_ha/test_living_room_fireplace.py:640:    async def test_http_200_without_actual_repeat_confirmation_is_an_error_stop(
tests/kodi_fireplace_ha/test_living_room_fireplace.py:643:        self.rest_overrides = {"repeat": "one"}
tests/kodi_fireplace_ha/test_living_room_fireplace.py:683:    async def test_fresh_previous_request_rest_receipt_is_rejected(self) -> None:
tests/kodi_fireplace_ha/test_living_room_fireplace.py:684:        self.rest_overrides = {"request_id": "previous-command"}
tests/kodi_fireplace_ha/test_living_room_fireplace.py:689:    async def test_rest_receipt_without_advancing_time_is_rejected(self) -> None:
tests/kodi_fireplace_ha/test_living_room_fireplace.py:690:        self.rest_overrides = {"progressing": False}
tests/kodi_fireplace_ha/test_living_room_fireplace.py:697:        self.rest_overrides = {"title": title}
tests/kodi_fireplace_ha/test_living_room_fireplace.py:711:        self.rest_overrides = dict(assessment)
tests/kodi_fireplace_ha/test_living_room_fireplace.py:717:        published = self.package["rest"][0]["sensor"][0]["json_attributes"]
tests/kodi_fireplace_ha/test_living_room_fireplace.py:728:    async def test_valid_rest_receipt_cannot_hide_invalid_sensor_proof(self) -> None:
tests/kodi_fireplace_ha/test_living_room_fireplace.py:750:    async def test_valid_rest_receipt_cannot_hide_unavailable_or_stopped_sensor(
tests/kodi_fireplace_ha/test_living_room_fireplace.py:824:                        if call[0] != "rest_command.host_kodi_fireplace_preflight"
/home/ultra/work/ha-ambient-review-20261206/ambient-review-d-context.patch
/home/ultra/work/ha-ambient-review-20261206/ambient-review-d3.patch
/home/ultra/work/ha-ambient-review-20261206/ambient-review-d3-context.patch
/home/ultra/work/ha-ambient-review-20261206/ambient-review-d2.patch
/home/ultra/work/ha-ambient-review-20261206/ambient-d4-native-rest-ci.patch
/home/ultra/work/ha-ambient-review-20261206/ambient-review-d.patch
/home/ultra/work/ha-ambient-review-20261206/ambient-review-d2-context.patch
./packages/ambient_media.yaml
./AGENTS.md
./docs/ambient-media-selection.md
./scripts/host/ha_host_ambient_media.py
./tests/kodi_fireplace/test_ambient_order.py

2026-12-06T20:16:49.265432Z ERROR rmcp::transport::worker: worker quit with fatal: Transport channel closed, when AuthRequired(AuthRequiredError { www_authenticate_header: "Bearer realm=\"OAuth\", resource_metadata=\"https://mcp.notion.com/.well-known/oauth-protected-resource/mcp\", scope=\"default\"" })
2026-12-06T20:16:49.411170Z ERROR rmcp::transport::worker: worker quit with fatal: Transport channel closed, when AuthRequired(AuthRequiredError { www_authenticate_header: "Bearer error=\"invalid_token\", error_description=\"No authorization provided\", resource_metadata=\"https://mcp.neon.tech/.well-known/oauth-protected-resource/mcp\"" })
exec
/bin/bash -lc "cat tests/kodi_fireplace_ha/test_fresh_status_rest.py && sed -n '1,350p' scripts/ci/phone_runtime_artifact.py && ls -d /home/ultra/work/ha-ambient-review-20261206/.venv* /home/ultra/.cache/uv /tmp/*ha*venv* /tmp/*ambient* 2>/dev/null" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
 exited 2 in 0ms:
# Copyright (c) 2026 alex-mextner
"""Validate the real YAML with HA's native REST schema and HTTP transport."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from aiohttp import web
from homeassistant import loader
from homeassistant.components.rest import create_rest_data_from_config
from homeassistant.components.rest.schema import CONFIG_SCHEMA
from homeassistant.core import HomeAssistant
from homeassistant.helpers import frame
from homeassistant.helpers.template import Template
from test_living_room_fireplace import load_package

ROOT = Path(__file__).resolve().parents[2]


class FreshRestTransportTests(unittest.IsolatedAsyncioTestCase):
    """One explicit sensor refresh must receive the fresh POST response itself."""

    async def test_actual_sensor_uses_bounded_status_post_with_native_ha_transport(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            hass = HomeAssistant(directory)
            loader.async_setup(hass)
            frame.async_setup(hass)
            package = load_package(ROOT / "packages/living_room_fireplace.yaml")
            raw = package["rest"][0]
            config = CONFIG_SCHEMA({"rest": package["rest"]})["rest"][0]
            calls = []

            async def status(request: web.Request) -> web.Response:
                payload = await request.text()
                calls.append((request.method, payload, dict(request.headers)))
                if request.method == "POST" and json.loads(payload) == {
                    "action": "status"
                }:
                    return web.json_response(
                        {
                            "state": "playing",
                            "owned": True,
                            "file_matches": True,
                            "progressing": True,
                            "repeat": "off",
                            "request_id": "ha-current",
                            "observed_at": datetime.now(UTC).isoformat(),
                            "error": None,
                        }
                    )
                return web.json_response(
                    {
                        "state": "unknown",
                        "progressing": False,
                        "error": "stale_observation",
                    }
                )

            app = web.Application()
            app.router.add_route("*", "/kodi/fireplace", status)
            runner = web.AppRunner(app)
            await runner.setup()
            site = web.TCPSite(runner, "127.0.0.1", 0)
            await site.start()
            try:
                port = site._server.sockets[0].getsockname()[1]
                config["resource"] = f"http://127.0.0.1:{port}/kodi/fireplace"
                rest = create_rest_data_from_config(hass, config)
                await rest.async_update()
                self.assertIsNone(rest.last_exception)
                proof = json.loads(rest.data)
                state = Template(raw["sensor"][0]["value_template"], hass).async_render(
                    {"value_json": proof}
                )
                self.assertEqual(state, "playing")
                self.assertTrue(
                    proof["owned"] and proof["file_matches"] and proof["progressing"]
                )
                self.assertEqual(len(calls), 1)
                method, payload, headers = calls[0]
                self.assertEqual(method, "POST")
                self.assertEqual(json.loads(payload), {"action": "status"})
                self.assertEqual(headers["X-HA-Host-Token"], "host_actions_token")
                self.assertEqual(headers["Content-Type"], "application/json")
                self.assertEqual(raw["timeout"], 3)
                self.assertEqual(raw["scan_interval"], 86400)
            finally:
                await runner.cleanup()
                await hass.async_stop(force=True)
# Copyright (C) 2026 alex-mextner
"""Run real hosted contracts and package their exact source/mode dependency closure."""

from __future__ import annotations

import argparse
import ast
import gzip
import hashlib
import importlib.metadata
import io
import json
import os
import platform
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import traceback
import unittest
import zipfile
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
HA_VERSION = "2026.9.3"
HOST_PYTHON = "3.13.5"
WHEEL = "websocket_client-1.8.0-py3-none-any.whl"
WHEEL_SHA256 = "17b44cc997f5c498e809b22cdf2d9c7a9e71c02c8cc2b6c56e7c2d1239bfa526"
WHEEL_URL = (
    "https://files.pythonhosted.org/packages/5a/84/44687a29792a70e111c5c477230a72c4b957d88d16141199bf9acb7537a3/"
    + WHEEL
)
UPSTREAM_REPOSITORY = "giaur500/plugin.video.ytdlpcast"
UPSTREAM_COMMIT = "d35a41e1f665570a7a8a2638377e391a476bd276"
SMARTTUBE_REPOSITORY = "primez-x/plugin.video.smarttube"
SMARTTUBE_COMMIT = "97520cdb1c37ad78a3c3346b867bfed68c12de2a"
SMARTTUBE_LICENSE = "LICENSES/GPL-2.0-only"
SMARTTUBE_LICENSE_SHA256 = (
    "39db8f9acf036595a2566ea3fe560bc7bd65d8749f088e0f4a4ef2f8a6cb4b34"
)
MAX_DEPENDENCY_BYTES = 1024 * 1024
MAX_SOURCE_BYTES = 128 * 1024
MIN_LICENSE_BYTES = 100
HOST_MODULES = (
    "ha-host-actions.py",
    "ha_host_bundle.py",
    "ha_host_ambient_media.py",
    "ha_host_dnsmasq.py",
    "ha_host_audit.py",
    "ha_host_media.py",
    "ha_host_http.py",
    "ha_host_fireplace.py",
    "ha_host_media_intent.py",
    "ha_host_airplay.py",
    "ha_host_airplay_intent.py",
    "ha_kodi_fireplace.py",
    "ha_kodi_fireplace_rotation.py",
    "ha_kodi_fireplace_policy.py",
    "ha_kodi_fireplace_readiness.py",
    "ha_kodi_fireplace_events.py",
    "ha_kodi_youtube_manifest.py",
    "ha_kodi_youtube_resolve.py",
    "kodi_fireplaces.json",
    "ha_youtube_cast.py",
    "ha_youtube_cast_backend.py",
    "ha_youtube_cast_bridge.py",
    "ha_youtube_cast_host.py",
    "ha_youtube_cast_installation.py",
    "ha_youtube_cast_installation.json",
    "ha_youtube_cast_power.py",
    "ha_youtube_cast_websocket.py",
    "ha_youtube_cast_prepare.py",
    "ha_youtube_cast_runtime.py",
    "ha_youtube_cast_service.py",
    "ha_youtube_cast_upstream.py",
    "ha_youtube_cast_upstream.json",
    "ha-host-actions.service",
    "ha-youtube-cast.service",
)
EXTRA_SOURCE = {
    "LICENSE",
    "requirements/kodi-phone-host.txt",
    "packages/living_room_fireplace.yaml",
    "packages/ambient_media.yaml",
    "scripts/ha/morskie_svinki_na_proektore.json",
    "tests/fireplace_media/fixtures/guinea-pig-playback-before.json",
    "scripts/host/guinea_pig_discover.py",
    "docs/kodi-phone-casting.md",
    "docs/kodi-phone-favourite.json",
    "scripts/ci/phone_runtime_artifact.py",
    ".github/workflows/kodi-phone-artifact.yml",
}
SOURCE_PREFIXES = (
    "scripts/host/kodi/plugin.video.hayoutube/",
    "scripts/host/kodi/service.ha.fireplace/",
    "custom_components/ekf_appliances/",
    "tests/kodi_fireplace/",
    "tests/kodi_fireplace_ha/",
)
REQUIRED_MODULES = {
    "host": {
        "test_phone_isolated_runtime",
        "test_phone_isolated_dependency",
        "test_phone_real_fireplace",
        "test_phone_cast_upstream",
        "test_airplay_coordinator",
        "test_airplay_bridge",
        "test_phone_http",
        "test_phone_artifact_gate",
    },
    "ha": {"test_phone_power_contract", "test_living_room_fireplace"},
}
MIN_TESTS = {"host": 500, "ha": 20}


def require(condition: Any, message: str) -> None:
    """Reject an unmet artifact contract with a fixed diagnostic."""
    if not condition:
        raise RuntimeError(message)


def json_bytes(value: Any) -> bytes:
    """Serialize evidence deterministically for byte and digest comparison."""
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    ).encode()


def sha256(payload: bytes) -> str:
    """Identify exact source, dependency, and artifact payload bytes."""
    return hashlib.sha256(payload).hexdigest()


def git(*arguments: str) -> bytes:
    """Inspect the checked out commit without executing shell text."""
    executable = shutil.which("git")
    require(executable, "git_missing")
    return subprocess.check_output([executable, *arguments], cwd=ROOT)  # noqa: S603 - fixed git inspection commands, never a shell.


def hosted_context() -> tuple[str, str]:
    """Require the actual hosted runner and the requested exact checkout."""
    require(os.environ.get("GITHUB_ACTIONS") == "true", "genuine_hosted_ci_required")
    require(
        os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted",
        "hosted_runner_required",
    )
    head = git("rev-parse", "HEAD").decode().strip()
    require(head == os.environ.get("PHONE_SOURCE_SHA"), "checkout_commit_mismatch")
    return os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"]


def source_manifest() -> dict[str, Any]:
    """Bind every tracked source byte and its actual filesystem mode before testing."""
    git("diff", "HEAD", "--exit-code", "--quiet")
    files = []
    for record in git("ls-files", "--stage", "-z").split(b"\0"):
        if not record:
            continue
        header, raw_path = record.split(b"\t", 1)
        mode, blob, stage = header.decode().split()
        require(stage == "0", "unmerged_source_index")
        relative = raw_path.decode()
        path = ROOT / relative
        if mode == "160000":
            digest = sha256(blob.encode())
        elif mode == "120000":
            require(path.is_symlink(), "source_symlink_mode_drift")
            digest = sha256(os.readlink(path).encode())  # noqa: PTH115 - preserve the exact unnormalized symlink target bytes.
        else:
            expected_mode = {"100644": 0o644, "100755": 0o755}.get(mode)
            metadata = path.lstat()
            require(
                stat.S_ISREG(metadata.st_mode)
                and stat.S_IMODE(metadata.st_mode) == expected_mode,
                "source_file_mode_drift:" + relative,
            )
            digest = sha256(path.read_bytes())
        files.append(
            {"path": relative, "mode": mode, "git_blob": blob, "sha256": digest}
        )
    return {
        "schema": "phone-source-manifest/v1",
        "head": git("rev-parse", "HEAD").decode().strip(),
        "tree": git("rev-parse", "HEAD^{tree}").decode().strip(),
        "files": files,
    }


def test_ids(suite: unittest.TestSuite) -> list[str]:
    """Record every discovered test identity before the runner consumes it."""
    result = []
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            result.extend(test_ids(item))
        else:
            result.append(item.id())
    return result


def runtime_versions(kind: str) -> dict[str, str]:
    """Check real installed versions before the relevant tests execute."""
    version = platform.python_version()
    if kind == "host":
        require(version == HOST_PYTHON, "wrong_host_python")
        return {"python": version}
    require(version.startswith("3.14."), "wrong_native_ha_python")
    actual_ha = importlib.metadata.version("homeassistant")
    require(actual_ha == HA_VERSION, "wrong_native_homeassistant")
    return {"python": version, "homeassistant": actual_ha}


def receipt(kind: str, destination: Path) -> None:
    """Run the real unittest loader and runner; record their observed counts."""
    run_id, attempt = hosted_context()
    versions = runtime_versions(kind)
    destination.mkdir(parents=True, exist_ok=True)
    before = source_manifest()
    started = datetime.now(UTC).isoformat()
    timer = time.monotonic()
    directory = "tests/kodi_fireplace" if kind == "host" else "tests/kodi_fireplace_ha"
    suite = unittest.defaultTestLoader.discover(
        str(ROOT / directory), pattern="test_*.py"
    )
    identities = test_ids(suite)
    modules = dict(
        sorted(Counter(name.split(".", 1)[0] for name in identities).items())
    )
    require(
        REQUIRED_MODULES[kind] <= modules.keys(), "required_contract_module_missing"
    )
    require(len(identities) >= MIN_TESTS[kind], "incomplete_contract_discovery")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    after = source_manifest()
    unchanged = before == after
    value = {
        "schema": "phone-ci-receipt/v1",
        "kind": kind,
        "head": before["head"],
        "tree": before["tree"],
        "source_manifest_sha256": sha256(json_bytes(before)),
        "run_id": run_id,
        "run_attempt": attempt,
        "versions": versions,
        "tests": result.testsRun,
        "discovered": len(identities),
        "modules": modules,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "skips": len(result.skipped),
        "success": result.wasSuccessful() and not result.skipped and unchanged,
        "source_unchanged": unchanged,
        "started_at": started,
        "finished_at": datetime.now(UTC).isoformat(),
        "seconds": round(time.monotonic() - timer, 3),
    }
    (destination / (kind + "-source-manifest.json")).write_bytes(json_bytes(before))
    (destination / (kind + "-receipt.json")).write_bytes(json_bytes(value))
    sys.stdout.write(
        json.dumps(
            {
                key: value[key]
                for key in (
                    "kind",
                    "head",
                    "tests",
                    "failures",
                    "errors",
                    "skips",
                    "success",
                )
            }
        )
        + "\n"
    )
    require(
        value["success"] and result.testsRun == len(identities),
        "actual_contract_failed",
    )


def validate_receipt(
    value: dict[str, Any], kind: str, manifest: dict[str, Any], context: tuple[str, str]
) -> None:
    """Require actual same-run host and native-HA success for this source and modes."""
    expected = {
        "schema": "phone-ci-receipt/v1",
        "kind": kind,
        "head": manifest["head"],
        "tree": manifest["tree"],
        "source_manifest_sha256": sha256(json_bytes(manifest)),
        "run_id": context[0],
        "run_attempt": context[1],
        "success": True,
        "source_unchanged": True,
        "failures": 0,
        "errors": 0,
        "skips": 0,
    }
    require(
        all(
            type(value.get(key)) is type(item) and value.get(key) == item
            for key, item in expected.items()
        ),
        "receipt_source_or_result_mismatch",
    )
    count, modules = value.get("tests"), value.get("modules")
    require(
        type(count) is int
        and count >= MIN_TESTS[kind]
        and value.get("discovered") == count,
        "receipt_test_count_invalid",
    )
    require(
        isinstance(modules, dict) and REQUIRED_MODULES[kind] <= modules.keys(),
        "receipt_module_missing",
    )
    require(
        all(type(number) is int and number > 0 for number in modules.values())
        and sum(modules.values()) == count,
        "receipt_module_count_invalid",
    )
    versions = value.get("versions", {})
    if kind == "host":
        require(versions.get("python") == HOST_PYTHON, "receipt_host_python_mismatch")
    else:
        require(
            versions.get("python", "").startswith("3.14.")
            and versions.get("homeassistant") == HA_VERSION,
            "receipt_native_ha_mismatch",
        )


def fetch(url: str, expected: str, maximum: int) -> bytes:
    """Download a bounded immutable dependency and require its exact digest."""
    require(urlsplit(url).scheme == "https", "dependency_scheme_invalid")
    with urlopen(url, timeout=20) as response:  # noqa: S310, RUF100 - exact HTTPS source plus mandatory reviewed SHA-256 and byte cap.
        require(
            urlsplit(response.url).hostname
            in {"raw.githubusercontent.com", "files.pythonhosted.org"},
            "dependency_redirect_invalid",
/home/ultra/.cache/uv

web search: 
web search: https://raw.githubusercontent.com/home-assistant/core/2026.9.3/homeassistant/components/rest/manifest.json
codex
The added pins match the REST component’s manifest in Home Assistant 2026.9.3. I’m now checking whether install failures could still produce a success artifact, and whether the REST test can reach real hosts or credentials.

exec
/bin/bash -lc "sed -n '1,135p' tests/kodi_fireplace_ha/test_living_room_fireplace.py && sed -n '1,130p' packages/living_room_fireplace.yaml && command -v python3 python3.14 uv && ls /home/ultra/.cache/uv/archive-v0 && git diff --check" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
 succeeded in 0ms:
# Copyright (c) 2026 alex-mextner
"""Run the actual fireplace YAML through HA Script at its power/playback boundaries."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from typing import Any
from unittest.mock import patch

import yaml
from homeassistant import loader
from homeassistant.core import Context, HomeAssistant, State, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import frame
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.script import Script, script_stack_cv
from homeassistant.helpers.template import Template
from homeassistant.helpers.trace import trace_clear, trace_get
from homeassistant.util import dt as dt_util

ROOT = Path(__file__).resolve().parents[2]
PROJECTOR = "media_player.projector"
KODI = "media_player.home"
READINESS = "sensor.living_room_fireplace"
TITLE = "fireplace-fastily-1080p.webm"


def load_package(path) -> Any:
    class SecretLoader(yaml.SafeLoader):
        """Resolve fixture secret scalars with SafeLoader and no object constructors."""

    SecretLoader.add_constructor(
        "!secret", lambda loader, node: loader.construct_scalar(node)
    )
    # SafeLoader is extended only with a scalar constructor for the fixture tag.
    return yaml.load(path.read_text(), Loader=SecretLoader)  # noqa: S506


def short_timeouts(value) -> Any:
    """Accelerate only wall-clock expiry; keep the real templates/actions."""
    if isinstance(value, dict):
        result = {key: short_timeouts(item) for key, item in value.items()}
        if "wait_template" in result:
            result["timeout"] = {"milliseconds": 120}
        return result
    if isinstance(value, list):
        return [short_timeouts(item) for item in value]
    return value


def playback_attributes(request_id) -> dict[str, Any]:
    """Build a fresh observation; REST and sensor overrides never share a dict."""
    stamp = dt_util.utcnow().isoformat()
    return {
        "owned": True,
        "file_matches": True,
        "repeat": "off",
        "observed_at": stamp,
        "launch_started_at": stamp,
        "error": None,
        "request_id": request_id,
        "source_id": "youtube-example",
        "source_kind": "youtube",
        "title": TITLE,
        "progressing": True,
    }


class ProjectorPublication(Entity):
    """Fake only the device update; HA handles errors and state publication."""

    def __init__(
        self,
        hass: HomeAssistant,
        current: State,
        attributes: dict[str, Any],
        *,
        fail_update: bool,
    ) -> None:
        self.hass = hass
        self.entity_id = PROJECTOR
        self._attr_state = current.state
        self._attr_extra_state_attributes = attributes
        self.fail_update = fail_update

    async def async_update(self) -> None:
        if self.fail_update:
            error_message = "Projector publication failed"
            raise HomeAssistantError(error_message)


class LivingRoomFireplaceTests(unittest.IsolatedAsyncioTestCase):
    """Exercise living room fireplace tests behavior with deterministic native fixtures."""

    async def asyncSetUp(self) -> None:
        package_path = ROOT / "packages/living_room_fireplace.yaml"
        self.assertTrue(package_path.exists(), "Projector fireplace action is missing")
        self.package = load_package(package_path)
        self.temp = tempfile.TemporaryDirectory()
        self.hass = HomeAssistant(self.temp.name)
        loader.async_setup(self.hass)
        frame.async_setup(self.hass)
        self.calls, self.scripts = [], {}
        self.completed, self.last_trace = [], []
        self.power_failure = False
        self.power_result = True
        self.projector_refresh_attributes = None
        self.projector_refresh_error = False
        self.projector_refresh_states = []
        self.power_release = asyncio.Event()
        self.power_release.set()
        self.power_entered = asyncio.Event()
        self.power_returned = asyncio.Event()
        self.ready = True
        self.counter = 0
        self.preflight_available = True
        self.preflight_status = 200
        self.preflight_overrides = {}
        self.rest_status = 200
        self.rest_overrides = {}
        self.sensor_state = "playing"
        self.sensor_overrides = {}
        self.native_state = "playing"
        self.native_title = TITLE
        self.current_request = None
        self.set_initial_states()
        self.register_boundaries()
        for name, config in self.package["script"].items():
            self.register_script(name, config)
# Source rotation, request correlation and durable repeat ownership live in the host bridge.
# Source/license/hash and recovery semantics: docs/living-room-fireplace.md.
rest_command:
  host_kodi_fireplace:
    url: http://172.20.0.1:8787/kodi/fireplace
    method: POST
    headers:
      X-HA-Host-Token: !secret host_actions_token
    content_type: application/json
    payload: >-
      {{ {'action': 'start', 'request_id': fireplace_request.id} | to_json }}
    timeout: 120

  host_kodi_fireplace_preflight:
    url: http://172.20.0.1:8787/kodi/fireplace
    method: POST
    headers:
      X-HA-Host-Token: !secret host_actions_token
    content_type: application/json
    payload: >-
      {{ {'action': 'preflight', 'request_id': fireplace_request.id} | to_json }}
    timeout: 5
  host_kodi_fireplace_control:
    url: http://172.20.0.1:8787/kodi/fireplace
    method: POST
    headers:
      X-HA-Host-Token: !secret host_actions_token
    content_type: application/json
    payload: >-
      {{ {'action': action} | to_json }}
    timeout: 120

rest:
  - resource: http://172.20.0.1:8787/kodi/fireplace
    method: POST
    payload: '{"action":"status"}'
    headers:
      X-HA-Host-Token: !secret host_actions_token
      Content-Type: application/json
    scan_interval: 86400
    timeout: 3
    sensor:
      - name: Living room fireplace
        unique_id: living_room_fireplace
        value_template: "{{ value_json.state }}"
        json_attributes:
          - owned
          - file_matches
          - repeat
          - observed_at
          - error
          - request_id
          - launch_started_at
          - source_id
          - source_kind
          - selection_basis
          - verification_status
          - title
          - progressing

homeassistant:
  customize:
    sensor.living_room_fireplace:
      friendly_name: Камин на проекторе
      icon: mdi:fireplace

script:
  living_room_fireplace:
    alias: Камин на проекторе
    description: Проверяет доступность выбранной записи, включает проектор и запускает камин без зацикливания.
    mode: queued
    max: 3
    max_exceeded: error
    sequence:
      - variables:
          # Keep the ID inside a mapping: HA must not coerce numeric-looking
          # caller strings into numbers when rendering scalar templates.
          fireplace_request: >-
            {{ {'id': request_id | default(now().strftime('%Y%m%dT%H%M%S%f') ~ '-' ~ (range(100000) | random), true) | string} }}
      - action: rest_command.host_kodi_fireplace_preflight
        data:
          fireplace_request: "{{ fireplace_request }}"
        response_variable: fireplace_preflight
      - if: >-
          {{ fireplace_preflight.status | default(0) == 200
             and fireplace_preflight.content is mapping
             and fireplace_preflight.content.get('ok') is true
             and fireplace_preflight.content.get('request_id') == fireplace_request.id
             and fireplace_preflight.content.get('error') == 'busy' }}
        then:
          - stop: Подготовка камина ещё не завершена. Повторите команду чуть позже.
            error: true
      - if: >-
          {{ fireplace_preflight.status | default(0) != 200
             or fireplace_preflight.content is not mapping
             or fireplace_preflight.content.get('ok') is not true
             or fireplace_preflight.content.get('available') is not true
             or fireplace_preflight.content.get('request_id') != fireplace_request.id }}
        then:
          - stop: Сейчас нет другой доступной записи камина. Проектор не включён.
            error: true
      # Publish an existing pair after cold startup before testing its contract.
      # A refresh does not issue a power intent; unavailable pairs still fail below.
      - variables:
          # Capture after preflight so an earlier unrelated report cannot stand in
          # for the explicit refresh below, including its swallowed device errors.
          projector_reported_before: >-
            {% set projector = states.media_player.projector %}
            {{ as_timestamp(projector.last_reported, 0) if projector is not none else 0 }}
      - action: homeassistant.update_entity
        target:
          entity_id: media_player.projector
      - if: >-
          {% set projector = states.media_player.projector %}
          {{ projector is none
             or as_timestamp(projector.last_reported, 0) <= (projector_reported_before | float(0))
             or state_attr('media_player.projector', 'power_intent_revision') is none
             or states('binary_sensor.projector_hdmi_connected') in ['unknown', 'unavailable']
             or states('sensor.kodi_service_state') in ['unknown', 'unavailable'] }}
        then:
          - stop: Не настроено подтверждённое совместное управление проектором и Kodi.
            error: true
      - action: script.projector_start_for_playback
        response_variable: projector_start
      - if: "{{ projector_start.ready | default(false) is not sameas true }}"
        then:
          - stop: Projector power was rejected
            error: true
      - variables:
          power_revision: "{{ state_attr('media_player.projector', 'power_intent_revision') }}"
/usr/bin/python3
/usr/bin/python3.14
/home/ultra/.local/bin/uv
-6cUCxhlXol3KlOs
-9wDvp7HEmEH-1Kr
-FFny3ALYRYP5Dp0
-SMiNTRzzLKN8QgS
-X2TawoI8euHgDqh
-kHkH918N3BCCkDZ
-pdl75H6kpmZ7NDH
-tX7C4MnuHc6swKO
-vuWOPx61iuN9DIE
070OpNQE9RyNxh97
0DeMzbHO0cEoKmIA
0EbmqG2i0adzvled
0G5IogOBU0KFnEr-
0I3Xp1ZenWj9Lmm7
0NVwfB2ZMliFoB7-
0Pu-5-ea4ZyIYbKD
0U1c47GZ-NCgYVFi
0Vh6Bx2e-12SPyU3
0Z8LjE7ysHCihJft
0_0D8e3wmy-jN2vi
0aZrFn06DxmWiVm-
0ii19Ao3H771migf
0oCshAjuh_9YnGKr
0qbvWovSFpuLYddm
0qfyyJVgVmRNO-ok
0wz1sFHAoZtFbJM5
18UyJE9Nn6Ze5ayT
19VwM4T_AR1khASx
1KvLKEpgGiz8icnV
1LJmoHPk7BwB3urA
1LKDgmuz5RRwwtsN
1PkywjcfIrxuEO-i
1dsulGpk4C_T1gsd
1eB-gaq4Bwm1wZ3N
1eYP5m7gsiZS8fJ3
1f-iSk44ykSKbPYu
1l6k9nakkJK2vMU7
1mbNN-p6b954oxSN
23nwsmIM2itahdeB
27axpsIMfPRK81Iq
2LPHhqWIUTJsrElE
2aXTy2affT_IHxvW
2ptz43mHZjhQKd7R
2uwOdpYFkBUjDv-_
2x3aXbQ2nO1xySGy
2z_bEXhi8etSRIqQ
318bdkMxc1tz2P9_
3UUy1Mum0YZ7wCh1
3ae-MNCBTkiqeZyW
3cpOYYR2MI-Zjnl9
3h56N4FuoNdswzCd
3kfjN7QoKPgEDEAs
3zf6wcAwrIKWmtA4
4-KyWRkqtAd5eYtQ
424KqJooFaaKadRX
4AMBLa5vF2m3zHjq
4CuHIIrohC5ROQxK
4FKyYL272AOX5Fef
4GJ0AfvriNeEeZS0
4Jcyw3e1TvJLghn0
4K1HJJs0oABYIwY0
4NBIUT33LjAw_Q81
4O1cGwgBPKxf-8_h
4Sb6jcun39WKXnO0
4WJpwOGJHcUyurz2
4a6Y4n8r3ZIaImub
4eS09KlV8OrQNhA-
4tjKDtrCNWIge7Rm
4w85ycHejFkwz130
5-eDhUmXi1wb8j_E
50NnJdhs3aEgnjRB
53SC1PEp0vZqP5nw
58vAZSTjUktvor18
5JCVXTpRKqtYucHj
5JY3fR3lRIKtQOc9
5SLTQPkz_FA_EKZ0
5Uy2N3JNxcSsKJrI
5WCM_guh9rMlw9ZQ
5exfWaeDas6XniPQ
5m1AXa_4VMn3MZ3c
5qC_fIp21eAMLXcT
5qbrDN1zfK1IFYCJ
5rmduwYtDhlGlehD
5tAdoirDJwR2BGcS
5uuiBT4IFhXRed2v
60UQnJkIQeJW4S-x
64baZhbSp5kvd_21
65QkjRHahTHG9TMy
6O9DmGefUl3CNe4p
6OingIFBTEJAv3jG
6ceWZwnWoXg_ee2J
6oAfVa6u_NmePXC7
6r96oQbU8ri3CVVQ
70Qhfmx2LhITyXZu
73eJBN8SZVUHo6Ad
7EQzbgA3EYv75wvb
7bDum_9jubIS6yR-
7ce2NWjwHqI9SJF6
7eatDR3-ZXKf8XrK
85_BTQ_-vICih9wa
87NewpFSjqB8UECy
89IWV5tMyzJ9M7Ay
8GlomXHBNJZrnwsY
8XpvTlRUhmsOc__F
8hRhnDZiIS3JwNH3
8iztuZq6wy71nGmM
8uRz1OubRtMy36mL
9-oeFuSnGPutTzRf
9HVdPDlYe3W4QKjF
9PvK6WfVGRzMNAxE
9mOI_RMjUCS82s-v
9o-bmdT17WUNbosT
A35sjc2541UhkIOA
A4Q769YHy7DfaXap
A5Gpz086W1eEXSXv
AA424CiTebkDowbj
ABDNEUZds-oEf7WQ
AJOW-bhFvyJ8GGrG
AT2kaoWd6G3Q0TS9
AgTTx3cibmRn1Pk1
AgsjEJYcyRGwG5pk
Alf3DJ9WZ2-GqyGc
AonY4DvSWNrtNa-2
ApoajoZt4mytZfD8
Ato556Bf50x8_Svu
AvQ_cIw0Jm0kCfrw
B-7Pg72v8uoCm8Ar
BHdX7JaO7iMp-Fic
BQqyLS3i-LIglHCD
BRuKzWt6jbjPTbOP
BUPqfX9ESkm7gX1p
Bh52ZC7mr_cEp42n
BpDY7p3--6DOLXTH
BrsMAbyLqD6zyWf-
BsP-XCsvKeAY0hEQ
BxjTNmx8A8E_4ccl
BzCB1ZgyT08Hy54k
C2_X43vxlTLXAZle
C45g-Wgh2ZDBbnfh
CAdTaS9FpBdf6mI5
CD_HevSON0MKEoQl
CJ2bGPW2m0bGWMUQ
Cd1AtyxhdhXlpwki
CnOidOVMUUxrq6Bx
CoDUtbtQ8cV1YZlT
CrK2zHhHHksEHM5s
Csa1JP95K93niB2u
D5VEqeDEjjkU61kN
D7dVZNioZvDzd8IV
DCBO0AzBNsxKIrjR
DVvTbx7RFT12R9dQ
Di-2qMxSI_24Pr__
Dm7qwpUdPnMeja9x
Dui3o0vrkLYolNMK
E0eb6wHe_xEyYVY3
E15pOJMdXIaigVnu
E5zCHiNFxLVCJsyj
E8CLCcS_NsyN5OnG
EP4ybpVlS8V6O0FH
ESxFG540AvdkFIMO
EiTChYZePio2TUGJ
EjUddrckRfbc2eUY
Et3_kDJuYECn0WS9
ExHOFPCj1FZt5aBR
F2TB5A8C0nja5Oit
FKyc30-HNfQWx4Xh
FLmP2MPZDC16An4L
FPpwE09RfdrDcyXv
FTy8Z_B-7bHOaTOO
FV8SD5CT5U7m7w9W
FViCGm0HFqJ06gF_
FcPNPV3IsIYZM26j
FhnMApjuk10roCNi
Fl2eJViB8oIDK2ch
Fqt_snG4rlOECh7a
Frbz8rQDsrsGbVzA
Frd77pqTmhwEdBE4
G1qU9VYY6ZTIDDsW
G7bqAhwLnMyYHd_S
G8vsalD6aFMBSIG1
G9ygq6TdgI1zT_wh
GO7_3NvKLHsvox_F
GUxMZXICGpVqwYhW
GZIMvJ4lW_ODiDVQ
GchhyqkT0B2n2yrd
GgT-hGvkARd-Ayki
Gi2WY7EW4t4U3FZF
GwwoVBhklSHW47Xu
H7Wx5EU4b8l-o4Zk
H9TF11S5UrzQzDqj
HEv8SJY0zfcrd-db
HGEpCbnuX_VxJVml
HLmiU1lrvIf25nlY
HUYRMEy8ikvYplJI
Hbypg8dwx5DIQz-v
HdPJeo31-ZA-0lkS
Hg6tdox_Y6Y_RUYi
HitbkSE1RlKpzc0i
HntzcfVYRtC4RRJZ
HpG1W88lZo-TlJyK
I-8_LsaqluMmDfcD
I6gavl1eJPtlOaPe
I7ZugLps3H1V--cx
IBBeVqkCnimaOtup
ICVrznHJTH3VEsFB
IIha-6FB4ifWWomm
IJdZJ0bLkFUV3_7u
IXY1ndDA628CRQBx
IdZhZMs-aRvaBj1t
IiNnfiGNBDul8P2N
IiWrf6B4Ehgi2ItW
Iq2ars1CgsHDR2Q5
Is18sI7wrM_xPatV
IsP8kzDb0wWblgYY
J5bL3s5cAkTwAE0v
J8fql46CglulErae
JC_GbKyn0xIGAF1L
JE4kQHbOVHf91v11
JGJw1jZYD9qJz8ln
JK4LLLdicFG6I63L
JKd4MSL1UcDXko8j
JLwpggmBwA5W1EjN
JnkmHhYZXRMJYhcd
JrCpe_mY0yZtjzNT
K1lRknHjKMeAjPIC
K5ZIzAKLwMgv18Qs
KCHnMdIVfDLNh8FV
KNY2jAaieTfgj-6c
KPs3O2xiPDK_Xav3
KeruZdnAhqBEMB3B
KsO0Bmw08AJIKNLL
KsrMOdgDCcAiYNwx
L5bPlKsEE6NErPH-
L5eVDHmbnoZCR76b
L9KyVbY5qBuGHMF-
LA9kTqBvDliqDdxL
LC489cKqOt0PsJ8X
LISxTyS9e-MZjujc
LIsk8ScsMabAqLY_
LMNkdrkco-rzE8YK
LQnLGsAcXE1vf_Gm
LRyNGECkTzin-qmu
LbSyzf4zWMD0p2pJ
LjqpB8c8Bkp11nwr
LnG7TjOZsrm8GiCX
M0saX71jydKEd6oZ
M2RVAxERfxBJjuBS
M6IgrcIZ7Jl_qjZk
M89XibGfP0T-y7UX
M8q0adYssSkBfrDr
MBkIrR466Z0Nulc9
MDJUBVkwtSjKemtQ
MIA71cIIVPuorD0z
MKUauI0Owx2lu3vb
MV1ALV_xR_rdLPUS
Mz0nW7zG0UYKWHoC
N01vT4zh6q68vRkb
N17ZV3Jb_OKoGe_p
NFoB9SHRsoLSj4kB
NPMJhmkSCN9KpJyZ
NQ8UGmjjlNiexGYw
NQiLA3P2cGEz44Hh
NVraJwDGvirjhwwg
NdCwdRQ5Ywbbe_M-
NdRfvqppqtn-HSwG
Nh8dN31Smft4YoIa
NiYMaKWLB0coShI0
Nj-Qp2BIvNg3Sqy0
Nuouw0At1gyOYrut
O51SYAa-nPSV0R3K
O5L3EKvQyh0MMzQ1
OGo2wpbwAVGUlTCs
OX93Uw5jO_xKX5Y4
OepxAePAMpKneFFQ
Olj22DGusq3bHjvJ
Oo0MME4mGwXj_PBb
OpQX5inHy0USKdin
OsGnZX655FMhHSt9
P19B-NVrLBLawVFM
PEVs79CKRdJdz4Ze
PHbRMj3oCcCsPi7z
Pa3uSSKOyFYak4nm
Pbd0gyrrlGcc81lH
Pn6bItMB2R922rLn
Q-MBQfpO8y3q2yhM
Q3ZviCYGjY5FsFAv
Q5vxUViUixI2DY1y
QFKdWrktXos0HDkn
QI5kDMLRhdO13kLp
QLiKEvBq6pgN3v9Z
QOybhd-2ZYCVi-pW
QZfp-GEyubxG7gnw
R03U_q4yGgvGjgI3
RHX9d0IE08aPXhVe
RJc5YZs7KYxbyoMU
Rb2NAh1mqu4-qp2j
ReswmGveSVD6NmsO
RjPOUuG_t-2qFM-M
Rjlur3lzOZLE9VAO
RlIWMUmHgRMMcZnv
RqZiIznQ3dTYCh7F
Rztm-t1Ay2xgwvKt
SB7MR7VRZbJ9FyPX
SLLJiSbwLpnfn61n
SNwGV4brkNJhZnHC
SQGPv53KaqlHW2mb
SaRp2wPFmaJLiE6Y
Sbuiw90Bt8XcT15z
SjMT7yMM_mCcBwC0
SoAfs5NefVQx9ZbT
SoI-uUO7-AMG3e1Q
T9SEEe_ASfmM45Rl
TMoufO9x2P4sG1pQ
TQHQX89eP7TaunH5
T_VESJEp4SGEmHJ5
Taf3jHxlNAd3DqFm
Td5kJjXFPwMb7dZ7
TdlySFVue4GGOxTK
TgmVqs5K-4fcXnih
TkyQN3YYJkC-K6mq
ToIkQkA6MnW45S-Q
TtDTA42TWkAQFttc
TwWFS1O_swCeNdLS
TznxCnIux4ULy8IH
U0EuQjAMUR1Rtoc2
UB1tzsXKHm5Wadtn
UVQgb9Zj9uCtG96C
UWOAxkhtHN8mIC_9
UbC_JX4O7VLKwbTy
UiQ0dky-MnH13Bk1
Ul0IuDMAJz_IzcoQ
V8o7I2dnfqRkAxus
V93w5ddGXgcXdtyK
V9jlP6Q7H65t-x-q
VA1nlVGGIK2uofQP
VCUiPmUAqmH40FCa
VER25kmwm8d66jtp
VPrQHYft7c-8Tt0F
VSBXbjxk2vMRgIEp
VTK2_9FjuIP09-q3
VUDBvfIjlElE3Swd
VWrDmxHu8nVzACNI
VbJ0JrqVa6jCUUrm
VngmYTt5_kSdcedR
VvfqoXSw9EF4TaSi
W0vkCQ7lwzOciO_W
W3kTAaJfKBVl1Api
W5AXcPSnttxxaRTP
WDOrGCb0KGnlxGzk
WGidEFfFNKGtZuBb
WKUDSQL_vcpsvgnS
WNQ0Q67JTYyPtAJB
WPbRpQWBXs7F-H0R
WQIhrqtG47AWEiaC
WSOEDZIr9cDrdFBr
WUF74DUAOa6cq1Wr
WZAxIbOaQBZ-TvPO
WddyPxEIkd3RILmg
WjFm5sLj0KSL1s1-
Wmgptc77Hq5Mhdeq
WmmhWunWrbqK8RYS
X21BXgnw0Kq-nKXc
XEbp1KmPs65gO6KI
XL-wv5N2QPexShhD
XXysGNyhWydMv7jn
XYV1xbGkJxGQO-hq
XZEvxWDuAO23pP8V
XneFKEMhA2ITk4Iq
Y-CzpHz_Pd4FBbP9
YDzb_YG1yqTEHlsX
YL8LYHTQVhwzXRPi
YTkO2fFqo6j1uAWY
YWqMluZ3uJwBSBUS
YmWIr9BivOODKbze
YnkgCTgJG66nKKCv
YwNVplv_iNuzqrEp
YyoQqMCsZwzXD0Fw
Z2SQCYlrEXmRiijf
ZEBlWoqwI1HVRLPY
ZFaQB82CAUU0p0hn
ZJBiR5wYqBSMWkgn
ZKOiT53d7XQEUfZu
ZKR3BH50s_HjB7o9
ZSaLlG-_CAEidTHa
ZYPyL-YJntRuvkGM
ZeFZLme9DIwnfVtG
ZuQuUcCHO5QzwqUZ
_BRP5-zknXiGE9Cn
_J3lC0GkgSSYv_ww
_LKaSixS9sJwOG9O
_U0FmH_dju4yk1o7
_UV3GHcPmLUKuM_X
_Yk1OmMU18b96YQN
_d2PMnZBRF4wD1Ex
_na0SFVm5QedyiAU
a5YPOU2gdzb1OSvO
a7vhmL3dIFJAtfXH
aBKYeg-dteeCScby
aEald1wgZXnjhD8d
aG5vhqnLGjBVOPzI
aXhgjLkw52esc8c4
af5ysw5XSqYRoYjC
agRuXWgyCb26MoCq
b3EgXpy-cA9PNrmK
b5HCiNOgUWRrT_ZB
b6eDEMYxh-mgGjwG
b7gX_s5E1n8vSiQA
bHvtle21G7ymCGjW
bVIQd2npvjCkxv26
bY52xn246cQRrhsU
bb2QldvKtuFUwHMX
bbLrZLm217sqlZ3O
bbWKrLnswZN9XDus
bdupd9VK3yuZxQ_k
bg80gp80IrHSSbpG
blXrDIA89eOyXyiS
c1R84iX8CAjPoUBU
c8PhUmRJi1UmCtLN
cLE2O440mpa-smQn
cPgQ3sz1O1mdKTsr
cTDWGmbH9220AKwd
c_5eW2B7kKkH76FR
ccJAoJxp3vpQNreI
cf5fL_MKyIc6SzD_
crVJrvPKkzNrGcV5
cw-ePvBnAHlpNiEL
d7mNz7fhJSXV7PlD
dG4QLXogiyYHAxRp
dSObVKm_YchRkiH_
dWJk7xwScYkJBp_j
dZ0_PVQjmjMO2YFM
dZ9rZMPVf1nfLL1r
dbYkEfEDT7S3kOB-
dpw1uX_qAQEruWTd
dw2K2yLHOcztURXb
dys1u64s-nfggZrw
e6_JDSFZ2R2t3JOK
e6hwXSaih5_yC81w
eg4Vy5bYpJzbhW0W
ehcoWKsRfKUuvnn-
ekIM7zhvHQT2aZON
emkCb9sIVCuwSqNF
eqSYBjBuY6YglSDm
ezBKhzpr_WZS9O_j
f-2pEBJIHFzncqzS
f716z1XZUBNtp4wK
fEMc2yMLRTDZSOuR
fVsjGqh8Y9eJadHx
fX1MDPDcqcZkb819
fiQJroWjWIcmr2jq
fk8jAseMuXAjrwtW
fpQmOBfbusEtPvCA
fql_769-rbsxa1B2
fsxr4rurEZpK1CUS
fxSS2ocnEtxdRKU_
fxzyNBv1M0tMBq78
g0exaZwTj3JiPmQv
gC6SnwmT4Z397zKg
gGUs_E8xz7go0ALm
gK4NSAoVKpTGYnIM
gPk-5yp9LjsYlTr3
gVlQ17ZTYuhmEwCM
gXb1WZLGPuK2hQhz
gb-s_Rqgis5QKiJ6
gr21rzeFvEI_lKbA
gx4NpnmkJ3uCzDq9
h5cPMdBV0kwiFCNz
hM2YKfdwZZTaCnk8
hN5KtiUukX40RZvc
hN8-ww3KYhHgYRiA
hUXaegcTJiH6-iVt
hdmDniVGOzLdHHtF
hgnUvOh6713uEB-o
hiV2HSh33O_ApJay
hmU4lbONBk8yPamS
huwyroyJ7JThr_fy
hwHslrJCCnPdJdeQ
hzohJVsvwXLpqZJ0
i0FlPiKB13wexcKR
i263Bd0bADxih3TG
iAjKxFZpeZAm0yp9
iHFufivZgOORDmFz
iL2DcBC2tJwPNbR3
iOuSFZASOE5flmyz
iUV6MbuOiQVY-ewt
iUoNIBrL6-6v8TX5
iVJOPpsVeYEOxDvC
iXycWcJQ5PZgoJKU
ifBSYpEKynO1df5J
ijFzgre9lmWML_PN
ioybMbPOIXnINxT4
ipPwDiOe41up51aZ
isdqXsrSt4pYJmw6
jDWI68ZP6gEBv6L2
jY2vg1w-c2_h4gR8
jfCHWaTqwOhMgi2A
jta2cSFHGBGg9F-e
k3S8EhWnMMueIj4l
k9Yd7nW8RsIuNAQI
kICfmrzbelpl-MJB
kXqNnAXx4_DD7MrK
khTJRMIc6RTfng8d
kmRX6c69OyTvKzxG
kyAn237cmf8pDhmZ
l4KTEBybRSPIa5eQ
l6o_8K59cJVhH-hC
l8-gD087iCO2AIYj
l9NZVwq5oet4KSQ6
lAAw0OqwdVqWbgFX
lJXbYgBsLcawwGCT
lSbeieors7U7e2-E
lWTQv3n9DqeLd6H-
lYH6pNY2dfSxR8sa
l_Hl0np7m3cZ6Sqp
leo5oUJGJEeTEpD1
lgkhOWlNREQ48Dz4
lo9wpmT271IEZSGz
lyXy2izCiDLHY0Ks
m4MRTENGnHpugZyU
m8oRxpy7KpOPUV2I
m8tYJ_gvHz1rMpwE
mTHbIMhmaZZU1LLr
mvFC3PGweYFpC_Ad
mwfMgufoNnzCaX5-
n0WK91gEsGPCFxwx
n0iKAY7BTp4M2oiZ
nAuSG0G2FVAqpB4y
nKl-abSC19LE0tAS
nLJeopOty2ZxPg5o
nMoiMU5yWFPDrkJK
nRchCgGmz8JMWQXZ
nZqKbS7SQiP1607k
nc55T0cOx3ibZ5s8
niUuGeqkbYXz-sEe
njmuH3i-KTrkClwr
nnGKPdAK_Psr0okO
nxORnuanfpNLeO4l
o-b4pRv-bcVPKolg
o6Zvc0X7Ln32Q999
oROPMT0wDIT94kgL
oTG5UR_dbjuNnmcU
oTUFNGroRChHP40O
oTWZWhYVFhNXKnK1
obkJLvid9jrobrG0
obr6OB5O_2Gt7Ig2
oj_WoEK4qjCDsZRp
orHqiaZkqpb1xy_v
owHymZHZxMcjECxY
p6lZXyRuxjh8cdku
p8_hF8JKIsiCuSk1
pHMNT3OQd2UrYFDo
pLuqW-P7DYy35WRT
pWOAzwsHMvaitQ_s
pgzvSVaC-LYYCK1Q
phEb-SFmhIWFBcRx
pwL5Jq1qGyjD30l_
q4oetEqQpCfLl8Yn
q8XG26LDRQunq5sz
qElbURkoLuT0oa1n
qINhu-CRsvBdnDpj
qTqudgGQLRV24nnB
qZLGwnl9G2PA1Ax3
qbXfBn8zPOhtn4Mg
qeizLtmkDCp0cuJS
qq2Rv-P3zFO6PfYd
qtzWUxpR5Qdb66bW
r3Eee2BilnTXNNUx
r7BzKb_qafFhqL1M
r9-k4HaJgspCQ_te
rLzWQlcz7cLAKf4s
rMFps92CMl4Z2DAO
rPYoRvYQSOLrVwqv
r_T_RiDhDmxklZMf
r_owwAblWkBFd5Yg
r_wSgcwKSBce4KaV
rfsNeAtMMlPOBgzc
rgidb9ASh6B__7gr
ri0VtkN7wgmoEHoa
sAKMeh2fLuWV-CWK
sFK20QQ3lXkdF99Y
sM4ksmrGRkB-RWiD
sM6A5VkYyKJjSo2N
sN5bT8fETvYQpAQO
sTRCVxeYIZ9_w3YC
sXR7_VoQAH9OUw_M
sXzqjvo2ftgmlJ-e
sbVWFCI7wA2xGyrU
see6-QfOhqJgWnpX
skaf2bIb8bXbWe-p
t6xLX-V6h-X1PTYO
tU6T_XCzWU29uv48
td5dJQWYMyeQeyyM
th5zj6nhfZvHs7UN
tiILBQpQwzCo5aKJ
tm8Sex1xUtcWEq5A
toNFPzKYNoK9cTg7
ttnQkufzc_MqGkmY
ty_iquMbrnjvosvo
tyiCWQgC_u8q4hiJ
u3Oc1kumvabJaOrA
uNa9NxhTNQGBt6pW
ue95uSdXs8Ydu4C_
uqWOblVBUcSY_5Y1
v9k5lkk6N56Ph36K
v9u4oWsB6qmXEUV_
vCHszy-rcfZoqVqM
vFE-wy9hAf0GOsNk
vI3ABvXzrCXK5X6u
vKqtVcdcTAAVBODj
vQlLXcgEE4HEzMzu
viht5lbBx-1u-mR2
vnvvt5CTyxbMuZqD
vp2g3TmhGCGVNfhU
vsQsgaanI6q2QzXN
vyNlR-yZ2XDr3g43
w3D8i-SF7bl0ifWC
w3EEsYl4WuX1zJQW
wFXr52mHPIlGLVP3
wXdWUJovadf1bzZB
w_uAAFvQtllnSMbf
weumEgdiw1DrSdGB
wfPxFqKtR-Vpw0Ju
wfiHkTy_64QQ1HX3
wjSNQmE5J5cxr5J9
wlQSFw4oHyVsxMeN
wtQoVI_Br-Q4OEJE
wu026bS8Spvo3UNP
wxxehnh4nfXHaazX
x1E72wNvBoY4dCo3
x1wJG6YlhIYsZeJn
x65LO2rKN8fcUKlK
xF30mN0IJinz0QQe
xMxGrFDpCmakwBn-
xSgr4Mvsd8KRIdL-
xc2b01fbqy8G4SnE
xcqWi78ShBxdllvv
xoy0szDTc9TH-1S2
xqOPvFBhzI3voNkC
y4JV5frcBg6ANueo
yLIaDxjkHvqacV93
yPsz3VWey049nFNY
yQuPn78VJynCcF0a
ySdzRkZ4ulpn5O4v
y_yjoWSi0oy3iILc
ycLIj9o3aOmUt5mb
yiAgXXoccRat6F2l
ynT5Sn92xQFNS-tR
ypKzYUNZVSItLhXw
ypqnrWt25TME5Z6h
yuV0yHNDUEpVrUWV
yxhPsdca8eGgeGgn
z-ZxhwIWJTF0OYsi
zTDKvOAfmS7GlWYG
zgejEV1aMPw6fp5Q
zvGhXBVvcF3DUJPS
zyDbvMqwbCQ8abNr
zzQFcMbKS9VTNKZ-

web search: 
web search: https://raw.githubusercontent.com/home-assistant/core/2026.9.3/homeassistant/components/rest/data.py
exec
/bin/bash -lc "python3 -B - <<'PY'
import importlib.util
import pathlib
import sys
print('python:', sys.version.split()[0])
for name in ('yaml', 'homeassistant', 'jsonpath', 'xmltodict'):
    spec = importlib.util.find_spec(name)
    print(name, spec.origin if spec else 'not installed')
cache = pathlib.Path('/home/ultra/.cache/uv/archive-v0')
for pattern in ('*/homeassistant/components/rest/manifest.json', '*/jsonpath_python-1.1.6.dist-info/METADATA', '*/xmltodict-1.0.4.dist-info/METADATA'):
    matches = list(cache.glob(pattern))
    print(pattern, [str(p) for p in matches])
PY" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
 succeeded in 0ms:
python: 3.14.4
yaml /home/ultra/work/chatgpt-callers/3d453d2df2a7866b7b5b64391ff7a0896f950de9/review/lib/python3.13/site-packages/yaml/__init__.py
homeassistant not installed
jsonpath not installed
xmltodict not installed
*/homeassistant/components/rest/manifest.json []
*/jsonpath_python-1.1.6.dist-info/METADATA []
*/xmltodict-1.0.4.dist-info/METADATA []

exec
/bin/bash -lc "python3 -B - <<'PY'
import pathlib
import subprocess
import yaml
files = ('.github/workflows/kodi-fireplace.yml', '.github/workflows/kodi-phone-artifact.yml')
expected = ['-m', 'pip', 'install', 'homeassistant==2026.9.3', 'jsonpath-python==1.1.6', 'xmltodict==1.0.4']
for filename in files:
    workflow = yaml.safe_load(pathlib.Path(filename).read_text())
    runs = [step['run'] for job in workflow['jobs'].values() for step in job['steps'] if 'run' in step and 'pip install' in step['run']]
    assert len(runs) == 1
    body = runs[0]
    syntax = subprocess.run(['bash', '-n'], input=body, text=True, capture_output=True, timeout=5)
    assert syntax.returncode == 0, syntax.stderr
    lines = body.splitlines()
    start = next(i for i, line in enumerate(lines) if 'python3 -m pip install' in line)
    install = '\\n'.join(lines[start:start+2])
    for status in (0, 42):
        stub = 'python3() { printf \"%s\\\\n\" \""'$@"; return '"' + str(status) + '; }\\n'
        probe = stub + 'set -Eeuo pipefail\\n' + install + '\\nprintf \"FOLLOW_ON\\\\n\"\\n'
        result = subprocess.run(['bash', '-c', probe], capture_output=True, text=True, timeout=5)
        actual = result.stdout.splitlines()
        assert result.returncode == status, (result.returncode, result.stderr)
        assert actual == expected + (['FOLLOW_ON'] if status == 0 else []), actual
    print(filename + ': bash syntax PASS; literal package argv PASS; simulated pip exit 42 stops follow-on command PASS')
PY" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
 succeeded in 0ms:
.github/workflows/kodi-fireplace.yml: bash syntax PASS; literal package argv PASS; simulated pip exit 42 stops follow-on command PASS
.github/workflows/kodi-phone-artifact.yml: bash syntax PASS; literal package argv PASS; simulated pip exit 42 stops follow-on command PASS

codex
No actionable findings.

Checked these concrete failure modes:

- **Shell injection:** both install commands pass fixed, quoted package arguments. In-memory shell probes confirmed the exact arguments.
- **False success after installation failure:** simulated pip exit code 42 stopped subsequent execution in both workflows.
- **Dependency mismatch:** both pins exactly match [Home Assistant 2026.9.3’s REST manifest](https://raw.githubusercontent.com/home-assistant/core/2026.9.3/homeassistant/components/rest/manifest.json).
- **SSRF and secret leakage:** traced the newly enabled REST test; it replaces the configured endpoint with loopback and uses a fixture token, without loading real secrets.
- **Unsafe deserialization and path traversal:** the additions introduce no input-derived paths or parser expressions; the REST test receives fixed JSON.
- **Misleading artifact success:** traced receipt generation and packaging; test errors prevent a successful receipt and block downstream packaging.

Shell syntax and `git diff --check` passed. Full HA tests were not run because Home Assistant is absent locally; runtime compatibility remains unverified.
tokens used
74,402

---

## Sol-correctness [correctness] [ok]

`/home/ultra/.local/bin/codex exec -s read-only -C /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206 --ephemeral -m gpt-6.1-sol -c model_reasoning_effort="high" -`

No actionable findings.

Checked specific failure modes:

- **Shell injection or option injection:** both install commands pass fixed, quoted package specifications; no attacker-controlled values enter them. Shell simulations confirmed the exact arguments.
- **Dependency incompatibility:** the pins match [Home Assistant 2026.9.3’s REST requirements](https://raw.githubusercontent.com/home-assistant/core/2026.9.3/homeassistant/components/rest/manifest.json). Both packages provide universal Python wheels, support Python 3.14, and introduce no runtime dependency conflicts.
- **False success after installation failure:** simulated pip exit code 42 stopped both shell blocks and preserved the failure status.
- **SSRF, secret exposure, and unsafe deserialization:** traced the affected REST test; it uses a loopback server and a placeholder token. The diff introduces no input-controlled URL, path, parser configuration, or credential handling.
- **Missing regression coverage:** both workflows discover the existing native REST transport test; discovery errors fail execution.

Full Home Assistant tests were not run because Home Assistant is unavailable locally.

stderr:
OpenAI Codex v0.163.0
--------
workdir: /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
model: gpt-6.1-sol
provider: openai
approval: on-request
sandbox: read-only
reasoning effort: high
reasoning summaries: none
session id: 01a24cff-b5aa-7511-b357-c4b7f027c30f
--------
user
Review this uncommitted git diff for bugs, regressions, security issues, and missing tests. Before concluding the diff is fine, actively try to find a way it is WRONG: walk through concrete failure scenarios (edge cases, concurrent access, malformed or adversarial input, a caller/integration point you haven't traced) and genuinely attempt to break the change, rather than skimming it for obviously bad code. Only report 'no issues' after you have tried specific scenarios and failed to break it — a skim is not a review.

Every verdict must show that work, not just an opinion:
- A FINDING must cite file:line and describe a concrete failure scenario — the input or state that triggers it and what goes wrong.
- A CLEAN verdict (no findings) must explicitly state which specific failure modes you checked and why each is ruled out, e.g. 'checked: race condition on concurrent writes to X — none found, guarded by a lock at Y; checked: injection via the user-supplied Z — sanitized before use at W'. A bare 'looks good' or 'no issues found' with no such statement is not an acceptable answer.

Return only actionable findings (or the clean-verdict statement above). Do not edit files.

Additional focus selected for this diff:
- Focus specifically on SECURITY: injection, broken authn/authz, secret handling, unsafe deserialization, path traversal, and SSRF. Think like a security-paranoid reviewer: assume the worst actor and the worst case, and actively probe every input, trust boundary, and secret-handling path for a way to break it before concluding the change is safe. Flag exploitable issues, not theoretical ones.

Focus specifically on CORRECTNESS: logic bugs, regressions, edge cases, null/undefined handling, async/await and race conditions, off-by-one errors, and incorrect control flow. Skip style and naming.

Use high reasoning effort.

```diff
diff --git a/.github/workflows/kodi-fireplace.yml b/.github/workflows/kodi-fireplace.yml
index 4b698e6..bc314ce 100644
--- a/.github/workflows/kodi-fireplace.yml
+++ b/.github/workflows/kodi-fireplace.yml
@@ -57,7 +57,9 @@ jobs:
           task_started=$SECONDS
           trap 'rc=$?; printf "%s completed rc=%s elapsed=%ss log=%s\n" "$(date -Is)" "$rc" "$((SECONDS-task_started))" "$task_log"; exit "$rc"' EXIT
           printf '%s starting log=%s\n' "$(date -Is)" "$task_log"
-          python3 -m pip install 'homeassistant==2026.9.3'
+          # Exact requirements of the REST component in the pinned HA version.
+          python3 -m pip install \
+            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
           python3 -m unittest discover -s tests/kodi_fireplace_ha -v
       - uses: actions/upload-artifact@v4
         if: always()
diff --git a/.github/workflows/kodi-phone-artifact.yml b/.github/workflows/kodi-phone-artifact.yml
index c91b0e6..294244c 100644
--- a/.github/workflows/kodi-phone-artifact.yml
+++ b/.github/workflows/kodi-phone-artifact.yml
@@ -89,7 +89,9 @@ jobs:
           task_started=$SECONDS
           printf '%s start log=%s\n' "$(date -Is)" "$task_log"
           trap 'rc=$?; printf "%s complete rc=%s elapsed=%ss log=%s\n" "$(date -Is)" "$rc" "$((SECONDS-task_started))" "$task_log"; exit "$rc"' EXIT
-          python3 -m pip install 'homeassistant==2026.9.3'
+          # Exact requirements of the REST component in the pinned HA version.
+          python3 -m pip install \
+            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
       - name: Execute the real power and fireplace scripts in Home Assistant
         run: python3 scripts/ci/phone_runtime_artifact.py receipt ha --out .ci/phone/ha
       - name: Collect automatic private diagnostic logs

```
warning: Codex could not find bubblewrap on PATH. Install bubblewrap with your OS package manager. See the sandbox prerequisites: https://developers.openai.com/codex/concepts/sandboxing#prerequisites. Codex will use the bundled bubblewrap in the meantime.
2026-12-06T20:15:57.702893Z ERROR rmcp::transport::worker: worker quit with fatal: Transport channel closed, when AuthRequired(AuthRequiredError { www_authenticate_header: "Bearer realm=\"OAuth\", resource_metadata=\"https://mcp.notion.com/.well-known/oauth-protected-resource/mcp\", scope=\"default\"" })
2026-12-06T20:15:57.873515Z ERROR rmcp::transport::worker: worker quit with fatal: Transport channel closed, when AuthRequired(AuthRequiredError { www_authenticate_header: "Bearer error=\"invalid_token\", error_description=\"No authorization provided\", resource_metadata=\"https://mcp.neon.tech/.well-known/oauth-protected-resource/mcp\"" })
codex
I’ll trace both workflows and the REST test setup, checking dependency compatibility and whether the change affects any input or secret-handling boundary. I’m applying the adversarial-verification skill to test concrete failure cases.
exec
/bin/bash -lc 'pwd && git diff -- .github/workflows/kodi-fireplace.yml .github/workflows/kodi-phone-artifact.yml && cat /home/ultra/.codex/skills/adversarial-verification/SKILL.md && cat /home/ultra/.agents/skills/review/SKILL.md' in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
 succeeded in 0ms:
/home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
diff --git a/.github/workflows/kodi-fireplace.yml b/.github/workflows/kodi-fireplace.yml
index 4b698e6..bc314ce 100644
--- a/.github/workflows/kodi-fireplace.yml
+++ b/.github/workflows/kodi-fireplace.yml
@@ -57,7 +57,9 @@ jobs:
           task_started=$SECONDS
           trap 'rc=$?; printf "%s completed rc=%s elapsed=%ss log=%s\n" "$(date -Is)" "$rc" "$((SECONDS-task_started))" "$task_log"; exit "$rc"' EXIT
           printf '%s starting log=%s\n' "$(date -Is)" "$task_log"
-          python3 -m pip install 'homeassistant==2026.9.3'
+          # Exact requirements of the REST component in the pinned HA version.
+          python3 -m pip install \
+            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
           python3 -m unittest discover -s tests/kodi_fireplace_ha -v
       - uses: actions/upload-artifact@v4
         if: always()
diff --git a/.github/workflows/kodi-phone-artifact.yml b/.github/workflows/kodi-phone-artifact.yml
index c91b0e6..294244c 100644
--- a/.github/workflows/kodi-phone-artifact.yml
+++ b/.github/workflows/kodi-phone-artifact.yml
@@ -89,7 +89,9 @@ jobs:
           task_started=$SECONDS
           printf '%s start log=%s\n' "$(date -Is)" "$task_log"
           trap 'rc=$?; printf "%s complete rc=%s elapsed=%ss log=%s\n" "$(date -Is)" "$rc" "$((SECONDS-task_started))" "$task_log"; exit "$rc"' EXIT
-          python3 -m pip install 'homeassistant==2026.9.3'
+          # Exact requirements of the REST component in the pinned HA version.
+          python3 -m pip install \
+            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
       - name: Execute the real power and fireplace scripts in Home Assistant
         run: python3 scripts/ci/phone_runtime_artifact.py receipt ha --out .ci/phone/ha
       - name: Collect automatic private diagnostic logs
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

exec
/bin/bash -lc "cat /home/ultra/.codex/skills/delegate-work-to-subagents/SKILL.md && cat /home/ultra/.codex/skills/shell-timeouts/SKILL.md && git status --short && nl -ba .github/workflows/kodi-fireplace.yml && nl -ba .github/workflows/kodi-phone-artifact.yml && rg -n 'rest|requirements|skip_pip|pip|HomeAssistant|xmltodict|jsonpath' tests/kodi_fireplace_ha scripts/ci/phone_runtime_artifact.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
 succeeded in 0ms:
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
 M .github/workflows/kodi-fireplace.yml
 M .github/workflows/kodi-phone-artifact.yml
     1	name: Kodi fireplace regressions
     2	
     3	on:
     4	  push:
     5	  pull_request:
     6	  workflow_dispatch:
     7	
     8	permissions:
     9	  contents: read
    10	
    11	jobs:
    12	  host-controller:
    13	    runs-on: ubuntu-24.04
    14	    timeout-minutes: 10
    15	    steps:
    16	      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
    17	        with:
    18	          persist-credentials: false
    19	      - uses: actions/setup-python@v6.2.0
    20	        with:
    21	          python-version: "3.13"
    22	      - name: Exercise rotation, ownership, cancellation, and authenticated manifest delivery
    23	        shell: bash
    24	        run: |
    25	          set -Eeuo pipefail
    26	          umask 077
    27	          task_log="/tmp/kodi-fireplace-host-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}.log"
    28	          exec > >(tee -a "$task_log") 2>&1
    29	          task_started=$SECONDS
    30	          trap 'rc=$?; printf "%s completed rc=%s elapsed=%ss log=%s\n" "$(date -Is)" "$rc" "$((SECONDS-task_started))" "$task_log"; exit "$rc"' EXIT
    31	          printf '%s starting log=%s\n' "$(date -Is)" "$task_log"
    32	          python3 -m unittest discover -s tests/kodi_fireplace -v
    33	      - uses: actions/upload-artifact@v4
    34	        if: always()
    35	        with:
    36	          name: kodi-fireplace-host-${{ github.run_id }}-${{ github.run_attempt }}
    37	          path: /tmp/kodi-fireplace-host-*.log
    38	          retention-days: 14
    39	
    40	  home-assistant-script:
    41	    runs-on: ubuntu-24.04
    42	    timeout-minutes: 15
    43	    steps:
    44	      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
    45	        with:
    46	          persist-credentials: false
    47	      - uses: actions/setup-python@v6.2.0
    48	        with:
    49	          python-version: "3.14"
    50	      - name: Execute the actual YAML in the production Home Assistant version
    51	        shell: bash
    52	        run: |
    53	          set -Eeuo pipefail
    54	          umask 077
    55	          task_log="/tmp/kodi-fireplace-ha-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}.log"
    56	          exec > >(tee -a "$task_log") 2>&1
    57	          task_started=$SECONDS
    58	          trap 'rc=$?; printf "%s completed rc=%s elapsed=%ss log=%s\n" "$(date -Is)" "$rc" "$((SECONDS-task_started))" "$task_log"; exit "$rc"' EXIT
    59	          printf '%s starting log=%s\n' "$(date -Is)" "$task_log"
    60	          # Exact requirements of the REST component in the pinned HA version.
    61	          python3 -m pip install \
    62	            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
    63	          python3 -m unittest discover -s tests/kodi_fireplace_ha -v
    64	      - uses: actions/upload-artifact@v4
    65	        if: always()
    66	        with:
    67	          name: kodi-fireplace-ha-${{ github.run_id }}-${{ github.run_attempt }}
    68	          path: /tmp/kodi-fireplace-ha-*.log
    69	          retention-days: 14
     1	name: Phone receiver artifact
     2	
     3	on:
     4	  push:
     5	    paths:
     6	      - ".github/workflows/kodi-phone-artifact.yml"
     7	      - "scripts/ci/phone_runtime_artifact.py"
     8	      - "scripts/host/**"
     9	      - "custom_components/ekf_appliances/**"
    10	      - "tests/kodi_fireplace/**"
    11	      - "tests/kodi_fireplace_ha/**"
    12	      - "requirements/kodi-phone-host.txt"
    13	      - "packages/living_room_fireplace.yaml"
    14	      - "packages/ambient_media.yaml"
    15	      - "scripts/ha/morskie_svinki_na_proektore.json"
    16	      - "tests/fireplace_media/fixtures/guinea-pig-playback-before.json"
    17	      - "docs/kodi-phone-*"
    18	  pull_request:
    19	    paths:
    20	      - ".github/workflows/kodi-phone-artifact.yml"
    21	      - "scripts/ci/phone_runtime_artifact.py"
    22	      - "scripts/host/**"
    23	      - "custom_components/ekf_appliances/**"
    24	      - "tests/kodi_fireplace/**"
    25	      - "tests/kodi_fireplace_ha/**"
    26	      - "requirements/kodi-phone-host.txt"
    27	      - "packages/living_room_fireplace.yaml"
    28	      - "packages/ambient_media.yaml"
    29	      - "scripts/ha/morskie_svinki_na_proektore.json"
    30	      - "tests/fireplace_media/fixtures/guinea-pig-playback-before.json"
    31	      - "docs/kodi-phone-*"
    32	  workflow_dispatch:
    33	
    34	permissions:
    35	  contents: read
    36	
    37	env:
    38	  PHONE_SOURCE_SHA: ${{ github.event.pull_request.head.sha || github.sha }}
    39	
    40	jobs:
    41	  host-contract:
    42	    runs-on: ubuntu-24.04
    43	    timeout-minutes: 15
    44	    steps:
    45	      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
    46	        with:
    47	          persist-credentials: false
    48	          ref: ${{ env.PHONE_SOURCE_SHA }}
    49	      - uses: actions/setup-python@a309ff8b426b58ec0e2a45f0f869d46889d02405 # v6.2.0
    50	        with:
    51	          python-version: "3.13.5"
    52	      - name: Run the complete host contracts on the deployed Python version
    53	        run: python3 scripts/ci/phone_runtime_artifact.py receipt host --out .ci/phone/host
    54	      - name: Collect automatic private diagnostic logs
    55	        if: always()
    56	        shell: bash
    57	        run: |
    58	          set -euo pipefail
    59	          mkdir -p .ci/phone/host
    60	          for task_log in /tmp/phone-runtime-artifact-*.log; do
    61	            if [ -f "$task_log" ]; then cp "$task_log" .ci/phone/host/; fi
    62	          done
    63	      - uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02 # v4
    64	        if: always()
    65	        with:
    66	          name: phone-host-${{ github.run_id }}-${{ github.run_attempt }}
    67	          path: .ci/phone/host/
    68	          if-no-files-found: error
    69	          retention-days: 14
    70	
    71	  native-ha-contract:
    72	    runs-on: ubuntu-24.04
    73	    timeout-minutes: 15
    74	    steps:
    75	      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
    76	        with:
    77	          persist-credentials: false
    78	          ref: ${{ env.PHONE_SOURCE_SHA }}
    79	      - uses: actions/setup-python@a309ff8b426b58ec0e2a45f0f869d46889d02405 # v6.2.0
    80	        with:
    81	          python-version: "3.14"
    82	      - name: Install the actual production Home Assistant version
    83	        shell: bash
    84	        run: |
    85	          set -Eeuo pipefail
    86	          umask 077
    87	          task_log="/tmp/phone-runtime-artifact-ha-install-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}.log"
    88	          exec > >(tee -a "$task_log") 2>&1
    89	          task_started=$SECONDS
    90	          printf '%s start log=%s\n' "$(date -Is)" "$task_log"
    91	          trap 'rc=$?; printf "%s complete rc=%s elapsed=%ss log=%s\n" "$(date -Is)" "$rc" "$((SECONDS-task_started))" "$task_log"; exit "$rc"' EXIT
    92	          # Exact requirements of the REST component in the pinned HA version.
    93	          python3 -m pip install \
    94	            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
    95	      - name: Execute the real power and fireplace scripts in Home Assistant
    96	        run: python3 scripts/ci/phone_runtime_artifact.py receipt ha --out .ci/phone/ha
    97	      - name: Collect automatic private diagnostic logs
    98	        if: always()
    99	        shell: bash
   100	        run: |
   101	          set -euo pipefail
   102	          mkdir -p .ci/phone/ha
   103	          for task_log in /tmp/phone-runtime-artifact-*.log; do
   104	            if [ -f "$task_log" ]; then cp "$task_log" .ci/phone/ha/; fi
   105	          done
   106	      - uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02 # v4
   107	        if: always()
   108	        with:
   109	          name: phone-ha-${{ github.run_id }}-${{ github.run_attempt }}
   110	          path: .ci/phone/ha/
   111	          if-no-files-found: error
   112	          retention-days: 14
   113	
   114	  complete-runtime:
   115	    needs: [host-contract, native-ha-contract]
   116	    runs-on: ubuntu-24.04
   117	    timeout-minutes: 10
   118	    steps:
   119	      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
   120	        with:
   121	          persist-credentials: false
   122	          ref: ${{ env.PHONE_SOURCE_SHA }}
   123	      - uses: actions/setup-python@a309ff8b426b58ec0e2a45f0f869d46889d02405 # v6.2.0
   124	        with:
   125	          python-version: "3.13.5"
   126	      - uses: actions/download-artifact@d3f86a106a0bac45b974a628896c90dbdf5c8093
   127	        with:
   128	          name: phone-host-${{ github.run_id }}-${{ github.run_attempt }}
   129	          path: .ci/phone-evidence/host
   130	      - uses: actions/download-artifact@d3f86a106a0bac45b974a628896c90dbdf5c8093
   131	        with:
   132	          name: phone-ha-${{ github.run_id }}-${{ github.run_attempt }}
   133	          path: .ci/phone-evidence/ha
   134	      - name: Verify both receipts and package every runtime dependency
   135	        run: python3 scripts/ci/phone_runtime_artifact.py package --evidence .ci/phone-evidence --out .ci/phone-dist
   136	      - uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02 # v4
   137	        with:
   138	          name: phone-runtime-${{ env.PHONE_SOURCE_SHA }}-${{ github.run_id }}-${{ github.run_attempt }}
   139	          path: |
   140	            .ci/phone-dist/*.tar.gz
   141	            .ci/phone-dist/artifact-receipt.json
   142	          if-no-files-found: error
   143	          retention-days: 30
   144	      - uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02 # v4
   145	        if: always()
   146	        with:
   147	          name: phone-packaging-log-${{ github.run_id }}-${{ github.run_attempt }}
   148	          path: /tmp/phone-runtime-artifact-*.log
   149	          if-no-files-found: error
   150	          retention-days: 14
scripts/ci/phone_runtime_artifact.py:91:    "requirements/kodi-phone-host.txt",
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:14:from homeassistant.core import Context, HomeAssistant, SupportsResponse
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:15:from homeassistant.exceptions import HomeAssistantError
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:34:        self.hass = HomeAssistant(self.temp.name)
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:50:            ("rest_command", "host_ambient_media_order"),
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:83:        if name == "rest_command.host_ambient_media_order":
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:86:            payload = self.package["rest_command"]["host_ambient_media_order"][
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:114:                "rest_command.host_ambient_media_order",
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:139:            with suppress(HomeAssistantError):
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:143:                ["todo.get_items", "rest_command.host_ambient_media_order"],
tests/kodi_fireplace_ha/test_fresh_status_rest.py:14:from homeassistant.components.rest import create_rest_data_from_config
tests/kodi_fireplace_ha/test_fresh_status_rest.py:15:from homeassistant.components.rest.schema import CONFIG_SCHEMA
tests/kodi_fireplace_ha/test_fresh_status_rest.py:16:from homeassistant.core import HomeAssistant
tests/kodi_fireplace_ha/test_fresh_status_rest.py:31:            hass = HomeAssistant(directory)
tests/kodi_fireplace_ha/test_fresh_status_rest.py:35:            raw = package["rest"][0]
tests/kodi_fireplace_ha/test_fresh_status_rest.py:36:            config = CONFIG_SCHEMA({"rest": package["rest"]})["rest"][0]
tests/kodi_fireplace_ha/test_fresh_status_rest.py:74:                rest = create_rest_data_from_config(hass, config)
tests/kodi_fireplace_ha/test_fresh_status_rest.py:75:                await rest.async_update()
tests/kodi_fireplace_ha/test_fresh_status_rest.py:76:                self.assertIsNone(rest.last_exception)
tests/kodi_fireplace_ha/test_fresh_status_rest.py:77:                proof = json.loads(rest.data)
tests/kodi_fireplace_ha/test_phone_power_contract.py:22:from homeassistant.core import Context, HomeAssistant
tests/kodi_fireplace_ha/test_phone_power_contract.py:84:    def __init__(self, hass: HomeAssistant) -> None:
tests/kodi_fireplace_ha/test_phone_power_contract.py:137:class HomeAssistantPhonePowerTests(unittest.IsolatedAsyncioTestCase):
tests/kodi_fireplace_ha/test_phone_power_contract.py:142:        self.hass = HomeAssistant(self.temp.name)
tests/kodi_fireplace_ha/test_living_room_fireplace.py:17:from homeassistant.core import Context, HomeAssistant, State, SupportsResponse
tests/kodi_fireplace_ha/test_living_room_fireplace.py:18:from homeassistant.exceptions import HomeAssistantError
tests/kodi_fireplace_ha/test_living_room_fireplace.py:80:        hass: HomeAssistant,
tests/kodi_fireplace_ha/test_living_room_fireplace.py:95:            raise HomeAssistantError(error_message)
tests/kodi_fireplace_ha/test_living_room_fireplace.py:106:        self.hass = HomeAssistant(self.temp.name)
tests/kodi_fireplace_ha/test_living_room_fireplace.py:125:        self.rest_status = 200
tests/kodi_fireplace_ha/test_living_room_fireplace.py:126:        self.rest_overrides = {}
tests/kodi_fireplace_ha/test_living_room_fireplace.py:171:                "rest_command",
tests/kodi_fireplace_ha/test_living_room_fireplace.py:182:            "rest_command.host_kodi_fireplace": self.start_playback,
tests/kodi_fireplace_ha/test_living_room_fireplace.py:183:            "rest_command.host_kodi_fireplace_preflight": self.preflight,
tests/kodi_fireplace_ha/test_living_room_fireplace.py:184:            "rest_command.host_kodi_fireplace_control": self.control,
tests/kodi_fireplace_ha/test_living_room_fireplace.py:197:            raise HomeAssistantError(error_message)
tests/kodi_fireplace_ha/test_living_room_fireplace.py:248:        payload = self.package["rest_command"]["host_kodi_fireplace"]["payload"]
tests/kodi_fireplace_ha/test_living_room_fireplace.py:262:            **self.rest_overrides,
tests/kodi_fireplace_ha/test_living_room_fireplace.py:268:        return {"status": self.rest_status, "content": response}
tests/kodi_fireplace_ha/test_living_room_fireplace.py:378:            if action == "rest_command.host_kodi_fireplace"
tests/kodi_fireplace_ha/test_living_room_fireplace.py:409:            ["rest_command.host_kodi_fireplace_preflight"],
tests/kodi_fireplace_ha/test_living_room_fireplace.py:421:            ["rest_command.host_kodi_fireplace_preflight"],
tests/kodi_fireplace_ha/test_living_room_fireplace.py:450:                    ("rest_command.host_kodi_fireplace_control", {"action": action}),
tests/kodi_fireplace_ha/test_living_room_fireplace.py:484:                if call[0] != "rest_command.host_kodi_fireplace_preflight"
tests/kodi_fireplace_ha/test_living_room_fireplace.py:490:                    "rest_command.host_kodi_fireplace",
tests/kodi_fireplace_ha/test_living_room_fireplace.py:577:                if call[0] != "rest_command.host_kodi_fireplace_preflight"
tests/kodi_fireplace_ha/test_living_room_fireplace.py:593:        with self.assertRaises(HomeAssistantError):
tests/kodi_fireplace_ha/test_living_room_fireplace.py:643:        self.rest_overrides = {"repeat": "one"}
tests/kodi_fireplace_ha/test_living_room_fireplace.py:683:    async def test_fresh_previous_request_rest_receipt_is_rejected(self) -> None:
tests/kodi_fireplace_ha/test_living_room_fireplace.py:684:        self.rest_overrides = {"request_id": "previous-command"}
tests/kodi_fireplace_ha/test_living_room_fireplace.py:689:    async def test_rest_receipt_without_advancing_time_is_rejected(self) -> None:
tests/kodi_fireplace_ha/test_living_room_fireplace.py:690:        self.rest_overrides = {"progressing": False}
tests/kodi_fireplace_ha/test_living_room_fireplace.py:697:        self.rest_overrides = {"title": title}
tests/kodi_fireplace_ha/test_living_room_fireplace.py:711:        self.rest_overrides = dict(assessment)
tests/kodi_fireplace_ha/test_living_room_fireplace.py:717:        published = self.package["rest"][0]["sensor"][0]["json_attributes"]
tests/kodi_fireplace_ha/test_living_room_fireplace.py:728:    async def test_valid_rest_receipt_cannot_hide_invalid_sensor_proof(self) -> None:
tests/kodi_fireplace_ha/test_living_room_fireplace.py:750:    async def test_valid_rest_receipt_cannot_hide_unavailable_or_stopped_sensor(
tests/kodi_fireplace_ha/test_living_room_fireplace.py:824:                        if call[0] != "rest_command.host_kodi_fireplace_preflight"

codex
Both changes add fixed package names and versions, with no interpolation from PR input. I’m now checking whether those versions match the pinned Home Assistant REST component and whether they could cause an import or dependency conflict.
2026-12-06T20:16:36.781394Z ERROR codex_core::tools::router: error=collab spawn failed: Fatal error: failed to load model context for thread 01a24cff-b5aa-7511-b357-c4b7f027c30f: invalid thread-store request: no rollout found for thread id 01a24cff-b5aa-7511-b357-c4b7f027c30f
exec
/bin/bash -lc "hostname && sed -n '1,150p' tests/kodi_fireplace_ha/test_fresh_status_rest.py && sed -n '1,230p' scripts/ci/phone_runtime_artifact.py && rg --files -uuu -g 'manifest.json' -g 'METADATA' -g 'data.py' -g 'xmltodict.py' -g 'jsonpath.py' .venv /home/ultra/work/ha-ambient-review-20261206/.venv /usr/local/lib/python3.14 /home/ultra/.cache/uv 2>/dev/null" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
 exited 2 in 0ms:
clvm
# Copyright (c) 2026 alex-mextner
"""Validate the real YAML with HA's native REST schema and HTTP transport."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from aiohttp import web
from homeassistant import loader
from homeassistant.components.rest import create_rest_data_from_config
from homeassistant.components.rest.schema import CONFIG_SCHEMA
from homeassistant.core import HomeAssistant
from homeassistant.helpers import frame
from homeassistant.helpers.template import Template
from test_living_room_fireplace import load_package

ROOT = Path(__file__).resolve().parents[2]


class FreshRestTransportTests(unittest.IsolatedAsyncioTestCase):
    """One explicit sensor refresh must receive the fresh POST response itself."""

    async def test_actual_sensor_uses_bounded_status_post_with_native_ha_transport(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            hass = HomeAssistant(directory)
            loader.async_setup(hass)
            frame.async_setup(hass)
            package = load_package(ROOT / "packages/living_room_fireplace.yaml")
            raw = package["rest"][0]
            config = CONFIG_SCHEMA({"rest": package["rest"]})["rest"][0]
            calls = []

            async def status(request: web.Request) -> web.Response:
                payload = await request.text()
                calls.append((request.method, payload, dict(request.headers)))
                if request.method == "POST" and json.loads(payload) == {
                    "action": "status"
                }:
                    return web.json_response(
                        {
                            "state": "playing",
                            "owned": True,
                            "file_matches": True,
                            "progressing": True,
                            "repeat": "off",
                            "request_id": "ha-current",
                            "observed_at": datetime.now(UTC).isoformat(),
                            "error": None,
                        }
                    )
                return web.json_response(
                    {
                        "state": "unknown",
                        "progressing": False,
                        "error": "stale_observation",
                    }
                )

            app = web.Application()
            app.router.add_route("*", "/kodi/fireplace", status)
            runner = web.AppRunner(app)
            await runner.setup()
            site = web.TCPSite(runner, "127.0.0.1", 0)
            await site.start()
            try:
                port = site._server.sockets[0].getsockname()[1]
                config["resource"] = f"http://127.0.0.1:{port}/kodi/fireplace"
                rest = create_rest_data_from_config(hass, config)
                await rest.async_update()
                self.assertIsNone(rest.last_exception)
                proof = json.loads(rest.data)
                state = Template(raw["sensor"][0]["value_template"], hass).async_render(
                    {"value_json": proof}
                )
                self.assertEqual(state, "playing")
                self.assertTrue(
                    proof["owned"] and proof["file_matches"] and proof["progressing"]
                )
                self.assertEqual(len(calls), 1)
                method, payload, headers = calls[0]
                self.assertEqual(method, "POST")
                self.assertEqual(json.loads(payload), {"action": "status"})
                self.assertEqual(headers["X-HA-Host-Token"], "host_actions_token")
                self.assertEqual(headers["Content-Type"], "application/json")
                self.assertEqual(raw["timeout"], 3)
                self.assertEqual(raw["scan_interval"], 86400)
            finally:
                await runner.cleanup()
                await hass.async_stop(force=True)
# Copyright (C) 2026 alex-mextner
"""Run real hosted contracts and package their exact source/mode dependency closure."""

from __future__ import annotations

import argparse
import ast
import gzip
import hashlib
import importlib.metadata
import io
import json
import os
import platform
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import traceback
import unittest
import zipfile
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
HA_VERSION = "2026.9.3"
HOST_PYTHON = "3.13.5"
WHEEL = "websocket_client-1.8.0-py3-none-any.whl"
WHEEL_SHA256 = "17b44cc997f5c498e809b22cdf2d9c7a9e71c02c8cc2b6c56e7c2d1239bfa526"
WHEEL_URL = (
    "https://files.pythonhosted.org/packages/5a/84/44687a29792a70e111c5c477230a72c4b957d88d16141199bf9acb7537a3/"
    + WHEEL
)
UPSTREAM_REPOSITORY = "giaur500/plugin.video.ytdlpcast"
UPSTREAM_COMMIT = "d35a41e1f665570a7a8a2638377e391a476bd276"
SMARTTUBE_REPOSITORY = "primez-x/plugin.video.smarttube"
SMARTTUBE_COMMIT = "97520cdb1c37ad78a3c3346b867bfed68c12de2a"
SMARTTUBE_LICENSE = "LICENSES/GPL-2.0-only"
SMARTTUBE_LICENSE_SHA256 = (
    "39db8f9acf036595a2566ea3fe560bc7bd65d8749f088e0f4a4ef2f8a6cb4b34"
)
MAX_DEPENDENCY_BYTES = 1024 * 1024
MAX_SOURCE_BYTES = 128 * 1024
MIN_LICENSE_BYTES = 100
HOST_MODULES = (
    "ha-host-actions.py",
    "ha_host_bundle.py",
    "ha_host_ambient_media.py",
    "ha_host_dnsmasq.py",
    "ha_host_audit.py",
    "ha_host_media.py",
    "ha_host_http.py",
    "ha_host_fireplace.py",
    "ha_host_media_intent.py",
    "ha_host_airplay.py",
    "ha_host_airplay_intent.py",
    "ha_kodi_fireplace.py",
    "ha_kodi_fireplace_rotation.py",
    "ha_kodi_fireplace_policy.py",
    "ha_kodi_fireplace_readiness.py",
    "ha_kodi_fireplace_events.py",
    "ha_kodi_youtube_manifest.py",
    "ha_kodi_youtube_resolve.py",
    "kodi_fireplaces.json",
    "ha_youtube_cast.py",
    "ha_youtube_cast_backend.py",
    "ha_youtube_cast_bridge.py",
    "ha_youtube_cast_host.py",
    "ha_youtube_cast_installation.py",
    "ha_youtube_cast_installation.json",
    "ha_youtube_cast_power.py",
    "ha_youtube_cast_websocket.py",
    "ha_youtube_cast_prepare.py",
    "ha_youtube_cast_runtime.py",
    "ha_youtube_cast_service.py",
    "ha_youtube_cast_upstream.py",
    "ha_youtube_cast_upstream.json",
    "ha-host-actions.service",
    "ha-youtube-cast.service",
)
EXTRA_SOURCE = {
    "LICENSE",
    "requirements/kodi-phone-host.txt",
    "packages/living_room_fireplace.yaml",
    "packages/ambient_media.yaml",
    "scripts/ha/morskie_svinki_na_proektore.json",
    "tests/fireplace_media/fixtures/guinea-pig-playback-before.json",
    "scripts/host/guinea_pig_discover.py",
    "docs/kodi-phone-casting.md",
    "docs/kodi-phone-favourite.json",
    "scripts/ci/phone_runtime_artifact.py",
    ".github/workflows/kodi-phone-artifact.yml",
}
SOURCE_PREFIXES = (
    "scripts/host/kodi/plugin.video.hayoutube/",
    "scripts/host/kodi/service.ha.fireplace/",
    "custom_components/ekf_appliances/",
    "tests/kodi_fireplace/",
    "tests/kodi_fireplace_ha/",
)
REQUIRED_MODULES = {
    "host": {
        "test_phone_isolated_runtime",
        "test_phone_isolated_dependency",
        "test_phone_real_fireplace",
        "test_phone_cast_upstream",
        "test_airplay_coordinator",
        "test_airplay_bridge",
        "test_phone_http",
        "test_phone_artifact_gate",
    },
    "ha": {"test_phone_power_contract", "test_living_room_fireplace"},
}
MIN_TESTS = {"host": 500, "ha": 20}


def require(condition: Any, message: str) -> None:
    """Reject an unmet artifact contract with a fixed diagnostic."""
    if not condition:
        raise RuntimeError(message)


def json_bytes(value: Any) -> bytes:
    """Serialize evidence deterministically for byte and digest comparison."""
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    ).encode()


def sha256(payload: bytes) -> str:
    """Identify exact source, dependency, and artifact payload bytes."""
    return hashlib.sha256(payload).hexdigest()


def git(*arguments: str) -> bytes:
    """Inspect the checked out commit without executing shell text."""
    executable = shutil.which("git")
    require(executable, "git_missing")
    return subprocess.check_output([executable, *arguments], cwd=ROOT)  # noqa: S603 - fixed git inspection commands, never a shell.


def hosted_context() -> tuple[str, str]:
    """Require the actual hosted runner and the requested exact checkout."""
    require(os.environ.get("GITHUB_ACTIONS") == "true", "genuine_hosted_ci_required")
    require(
        os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted",
        "hosted_runner_required",
    )
    head = git("rev-parse", "HEAD").decode().strip()
    require(head == os.environ.get("PHONE_SOURCE_SHA"), "checkout_commit_mismatch")
    return os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"]


def source_manifest() -> dict[str, Any]:
    """Bind every tracked source byte and its actual filesystem mode before testing."""
    git("diff", "HEAD", "--exit-code", "--quiet")
    files = []
    for record in git("ls-files", "--stage", "-z").split(b"\0"):
        if not record:
            continue
        header, raw_path = record.split(b"\t", 1)
        mode, blob, stage = header.decode().split()
        require(stage == "0", "unmerged_source_index")
        relative = raw_path.decode()
        path = ROOT / relative
        if mode == "160000":
            digest = sha256(blob.encode())
        elif mode == "120000":
            require(path.is_symlink(), "source_symlink_mode_drift")
            digest = sha256(os.readlink(path).encode())  # noqa: PTH115 - preserve the exact unnormalized symlink target bytes.
        else:
            expected_mode = {"100644": 0o644, "100755": 0o755}.get(mode)
            metadata = path.lstat()
            require(
                stat.S_ISREG(metadata.st_mode)
                and stat.S_IMODE(metadata.st_mode) == expected_mode,
                "source_file_mode_drift:" + relative,
            )
            digest = sha256(path.read_bytes())
        files.append(
            {"path": relative, "mode": mode, "git_blob": blob, "sha256": digest}
        )
    return {
        "schema": "phone-source-manifest/v1",
        "head": git("rev-parse", "HEAD").decode().strip(),
        "tree": git("rev-parse", "HEAD^{tree}").decode().strip(),
        "files": files,
    }


def test_ids(suite: unittest.TestSuite) -> list[str]:
    """Record every discovered test identity before the runner consumes it."""
    result = []
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            result.extend(test_ids(item))
        else:
            result.append(item.id())
    return result


def runtime_versions(kind: str) -> dict[str, str]:
    """Check real installed versions before the relevant tests execute."""
    version = platform.python_version()
    if kind == "host":
        require(version == HOST_PYTHON, "wrong_host_python")
        return {"python": version}
    require(version.startswith("3.14."), "wrong_native_ha_python")
    actual_ha = importlib.metadata.version("homeassistant")
    require(actual_ha == HA_VERSION, "wrong_native_homeassistant")
    return {"python": version, "homeassistant": actual_ha}


def receipt(kind: str, destination: Path) -> None:
    """Run the real unittest loader and runner; record their observed counts."""
    run_id, attempt = hosted_context()
    versions = runtime_versions(kind)
    destination.mkdir(parents=True, exist_ok=True)
    before = source_manifest()
    started = datetime.now(UTC).isoformat()
    timer = time.monotonic()
    directory = "tests/kodi_fireplace" if kind == "host" else "tests/kodi_fireplace_ha"
/home/ultra/.cache/uv/archive-v0/Gi2WY7EW4t4U3FZF/lib/python3.13/site-packages/networkx-3.7.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/z-ZxhwIWJTF0OYsi/shapely-2.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/VUDBvfIjlElE3Swd/hyper_review-0.84.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0Z8LjE7ysHCihJft/lib/python3.13/site-packages/trimesh-5.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/JE4kQHbOVHf91v11/frozenlist-1.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/27axpsIMfPRK81Iq/agenttools_visual_evidence-0.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/_BRP5-zknXiGE9Cn/aiohttp-3.13.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Hg6tdox_Y6Y_RUYi/hyper_review-0.90.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/SQGPv53KaqlHW2mb/lib/python3.13/site-packages/pyparsing-3.3.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/SQGPv53KaqlHW2mb/lib/python3.13/site-packages/ezdxf-1.4.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/LIsk8ScsMabAqLY_/hyper_review-0.89.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0Z8LjE7ysHCihJft/lib/python3.13/site-packages/pillow-13.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ZFaQB82CAUU0p0hn/hyper_computer-0.6.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/mvFC3PGweYFpC_Ad/tg_cli-1.78.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/bbLrZLm217sqlZ3O/markdown-3.10.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/NiYMaKWLB0coShI0/mypy-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/kICfmrzbelpl-MJB/pip_api-0.0.35.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FKyc30-HNfQWx4Xh/pillow-12.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0Z8LjE7ysHCihJft/lib/python3.13/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/hN5KtiUukX40RZvc/opencv_python_headless-5.1.0.95.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/X21BXgnw0Kq-nKXc/lib/python3.13/site-packages/pyproject_hooks-1.3.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/VA1nlVGGIK2uofQP/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/V9jlP6Q7H65t-x-q/hyper_review-0.78.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/X21BXgnw0Kq-nKXc/lib/python3.13/site-packages/setuptools-84.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/VA1nlVGGIK2uofQP/lib/python3.13/site-packages/pyyaml-6.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Gi2WY7EW4t4U3FZF/lib/python3.13/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Gi2WY7EW4t4U3FZF/lib/python3.13/site-packages/rtree-1.4.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/X21BXgnw0Kq-nKXc/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/VA1nlVGGIK2uofQP/lib/python3.13/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/VA1nlVGGIK2uofQP/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/X21BXgnw0Kq-nKXc/lib/python3.13/site-packages/wheel-0.48.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/VA1nlVGGIK2uofQP/lib/python3.13/site-packages/pytest-9.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/5uuiBT4IFhXRed2v/mapbox_earcut-2.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/VA1nlVGGIK2uofQP/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/5JCVXTpRKqtYucHj/hyper_task-0.37.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/VA1nlVGGIK2uofQP/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fEMc2yMLRTDZSOuR/numpy-2.2.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/X21BXgnw0Kq-nKXc/lib/python3.13/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/WPbRpQWBXs7F-H0R/typing_inspection-0.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/BRuKzWt6jbjPTbOP/iniconfig-2.3.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/X21BXgnw0Kq-nKXc/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/JGJw1jZYD9qJz8ln/tg_call_lib-0.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/VTK2_9FjuIP09-q3/wsproto-1.3.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/SQGPv53KaqlHW2mb/lib/python3.13/site-packages/ezdxf/addons/acisbrowser/data.py
/home/ultra/.cache/uv/archive-v0/MIA71cIIVPuorD0z/trame-4.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/X21BXgnw0Kq-nKXc/lib/python3.13/site-packages/pytest-9.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/SQGPv53KaqlHW2mb/lib/python3.13/site-packages/ezdxf/addons/browser/data.py
/home/ultra/.cache/uv/archive-v0/r3Eee2BilnTXNNUx/lib/python3.13/site-packages/nodeenv-1.12.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/X21BXgnw0Kq-nKXc/lib/python3.13/site-packages/setuptools/_vendor/tomli-2.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/X21BXgnw0Kq-nKXc/lib/python3.13/site-packages/setuptools/_vendor/platformdirs-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Gi2WY7EW4t4U3FZF/lib/python3.13/site-packages/trimesh-5.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/SQGPv53KaqlHW2mb/lib/python3.13/site-packages/shapely-2.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/X21BXgnw0Kq-nKXc/lib/python3.13/site-packages/setuptools/_vendor/importlib_metadata-8.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Gi2WY7EW4t4U3FZF/lib/python3.13/site-packages/lxml-6.1.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/NiYMaKWLB0coShI0/mypy/test/data.py
/home/ultra/.cache/uv/archive-v0/X21BXgnw0Kq-nKXc/lib/python3.13/site-packages/setuptools/_vendor/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Bh52ZC7mr_cEp42n/py_tgcalls-2.2.11.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/X21BXgnw0Kq-nKXc/lib/python3.13/site-packages/setuptools/_vendor/autocommand-2.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/X21BXgnw0Kq-nKXc/lib/python3.13/site-packages/setuptools/_vendor/more_itertools-10.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/K5ZIzAKLwMgv18Qs/hyper_rig-0.94.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fpQmOBfbusEtPvCA/hyper_review-0.85.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/hzohJVsvwXLpqZJ0/hyper_review-0.90.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/SQGPv53KaqlHW2mb/lib/python3.13/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Wmgptc77Hq5Mhdeq/hyper_review-0.90.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/SQGPv53KaqlHW2mb/lib/python3.13/site-packages/fonttools-4.68.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/6oAfVa6u_NmePXC7/pytest_timeout-2.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Pbd0gyrrlGcc81lH/hyper_review-0.89.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/SQGPv53KaqlHW2mb/lib/python3.13/site-packages/typing_extensions-4.16.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/dys1u64s-nfggZrw/ezdxf-1.4.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/X21BXgnw0Kq-nKXc/lib/python3.13/site-packages/setuptools/_vendor/backports.tarfile-1.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/X21BXgnw0Kq-nKXc/lib/python3.13/site-packages/setuptools/_vendor/wheel-0.46.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/YyoQqMCsZwzXD0Fw/hyper_review-0.89.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/nxORnuanfpNLeO4l/hyper_computer-0.6.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/X21BXgnw0Kq-nKXc/lib/python3.13/site-packages/setuptools/_vendor/jaraco_context-6.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/PEVs79CKRdJdz4Ze/hyper_rig-0.83.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/X21BXgnw0Kq-nKXc/lib/python3.13/site-packages/setuptools/_vendor/jaraco_functools-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/X21BXgnw0Kq-nKXc/lib/python3.13/site-packages/setuptools/_vendor/jaraco.text-4.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/X21BXgnw0Kq-nKXc/lib/python3.13/site-packages/setuptools/_vendor/zipp-3.23.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ypKzYUNZVSItLhXw/lib/python3.13/site-packages/trimesh-5.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ypKzYUNZVSItLhXw/lib/python3.13/site-packages/networkx-3.7.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/X21BXgnw0Kq-nKXc/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1mbNN-p6b954oxSN/playwright-1.65.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/X21BXgnw0Kq-nKXc/lib/python3.13/site-packages/build-1.6.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/_UV3GHcPmLUKuM_X/hyper_review-0.81.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/r_T_RiDhDmxklZMf/deptry-0.25.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/TMoufO9x2P4sG1pQ/hyper_rig-0.82.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/X21BXgnw0Kq-nKXc/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/bg80gp80IrHSSbpG/requests-2.34.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0Pu-5-ea4ZyIYbKD/lib/python3.13/site-packages/trimesh-5.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/dys1u64s-nfggZrw/ezdxf/addons/acisbrowser/data.py
/home/ultra/.cache/uv/archive-v0/0Pu-5-ea4ZyIYbKD/lib/python3.13/site-packages/pyparsing-3.3.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/dys1u64s-nfggZrw/ezdxf/addons/browser/data.py
/home/ultra/.cache/uv/archive-v0/7bDum_9jubIS6yR-/hyper_review-0.85.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/cPgQ3sz1O1mdKTsr/hyper_review-0.87.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0Pu-5-ea4ZyIYbKD/lib/python3.13/site-packages/ezdxf-1.4.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/r9-k4HaJgspCQ_te/cadquery_ocp-7.8.1.1.post1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ypKzYUNZVSItLhXw/lib/python3.13/site-packages/lxml-6.1.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/18UyJE9Nn6Ze5ayT/lib/python3.13/site-packages/numpy-2.4.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/tyiCWQgC_u8q4hiJ/pyright-1.1.414.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/YDzb_YG1yqTEHlsX/pycparser-3.12.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ypKzYUNZVSItLhXw/lib/python3.13/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ypKzYUNZVSItLhXw/lib/python3.13/site-packages/scipy-1.18.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ypKzYUNZVSItLhXw/lib/python3.13/site-packages/rtree-1.4.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/numpy-2.4.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/h11-0.16.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/18UyJE9Nn6Ze5ayT/lib/python3.13/site-packages/pytest-9.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/18UyJE9Nn6Ze5ayT/lib/python3.13/site-packages/scipy-1.17.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/18UyJE9Nn6Ze5ayT/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/0Pu-5-ea4ZyIYbKD/lib/python3.13/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0Pu-5-ea4ZyIYbKD/lib/python3.13/site-packages/scipy-1.18.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0Pu-5-ea4ZyIYbKD/lib/python3.13/site-packages/rtree-1.4.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/certifi-2026.5.20.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ypKzYUNZVSItLhXw/lib/python3.13/site-packages/pyyaml-6.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/httpx-0.28.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/18UyJE9Nn6Ze5ayT/lib/python3.13/site-packages/opencv_python_headless-4.13.0.92.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/annotated_types-0.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ypKzYUNZVSItLhXw/lib/python3.13/site-packages/pillow-13.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0Pu-5-ea4ZyIYbKD/lib/python3.13/site-packages/fonttools-4.68.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0Pu-5-ea4ZyIYbKD/lib/python3.13/site-packages/typing_extensions-4.16.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0Pu-5-ea4ZyIYbKD/lib/python3.13/site-packages/ezdxf/addons/acisbrowser/data.py
/home/ultra/.cache/uv/archive-v0/0Pu-5-ea4ZyIYbKD/lib/python3.13/site-packages/ezdxf/addons/browser/data.py
/home/ultra/.cache/uv/archive-v0/18UyJE9Nn6Ze5ayT/lib/python3.13/site-packages/packaging-26.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/18UyJE9Nn6Ze5ayT/lib/python3.13/site-packages/pluggy-1.6.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/18UyJE9Nn6Ze5ayT/lib/python3.13/site-packages/pygments-2.20.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/18UyJE9Nn6Ze5ayT/lib/python3.13/site-packages/pyyaml-6.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/r3Eee2BilnTXNNUx/lib/python3.13/site-packages/typing_extensions-4.16.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/r3Eee2BilnTXNNUx/lib/python3.13/site-packages/pyright-1.1.414.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/18UyJE9Nn6Ze5ayT/lib/python3.13/site-packages/iniconfig-2.3.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/kiwisolver-1.5.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/trame-4.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/pyparsing-3.3.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/cadquery-2.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/trame_vuetify-3.3.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ypKzYUNZVSItLhXw/lib/python3.13/site-packages/scipy/sparse/data.py
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/multidict-7.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/tzdata-2026.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/llvmlite-0.50.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/ezdxf-1.4.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/pytest-9.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/vtk-9.6.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/pytest_timeout-2.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0Pu-5-ea4ZyIYbKD/lib/python3.13/site-packages/scipy/sparse/data.py
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/pathspec-1.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/msgpack-1.2.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/trame_common-1.3.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/18UyJE9Nn6Ze5ayT/lib/python3.13/site-packages/scipy/sparse/data.py
/home/ultra/.cache/uv/archive-v0/kyAn237cmf8pDhmZ/hyper_review-0.89.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1LKDgmuz5RRwwtsN/wslink-2.6.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/ApoajoZt4mytZfD8/py_serializable-2.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/HdPJeo31-ZA-0lkS/kiwisolver-1.5.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/markdown-3.10.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/HEv8SJY0zfcrd-db/pyyaml-6.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/c_5eW2B7kKkH76FR/ruff-0.17.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aXhgjLkw52esc8c4/tomli-2.5.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Q-MBQfpO8y3q2yhM/hyper_rig-0.86.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/shapely-2.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/fastapi-0.136.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/lJXbYgBsLcawwGCT/lib/python3.13/site-packages/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/click-8.4.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4a6Y4n8r3ZIaImub/scikit_image-0.26.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/lJXbYgBsLcawwGCT/lib/python3.13/site-packages/setuptools-84.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/pydantic_core-2.46.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/pygments-2.20.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/pydantic-2.13.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/pyyaml-6.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/iniconfig-2.3.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/lJXbYgBsLcawwGCT/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/starlette-1.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/YWqMluZ3uJwBSBUS/lib/python3.13/site-packages/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/lJXbYgBsLcawwGCT/lib/python3.13/site-packages/wheel-0.48.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/lJXbYgBsLcawwGCT/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/9PvK6WfVGRzMNAxE/hyper_review-0.89.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/CJ2bGPW2m0bGWMUQ/reuse-6.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/qtzWUxpR5Qdb66bW/hyper_review-0.89.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/af5ysw5XSqYRoYjC/hyper_review-0.89.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/lJXbYgBsLcawwGCT/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G8vsalD6aFMBSIG1/hyper_review-0.86.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/idna-3.18.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/lgkhOWlNREQ48Dz4/tg_call_lib-0.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/YWqMluZ3uJwBSBUS/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/ynT5Sn92xQFNS-tR/axe_cli-0.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/httpcore-1.0.9.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/packaging-26.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/anyio-4.13.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/lJXbYgBsLcawwGCT/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/uvicorn-0.49.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0Pu-5-ea4ZyIYbKD/lib/python3.13/site-packages/shapely-2.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/73eJBN8SZVUHo6Ad/tokenizers-0.23.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/lJXbYgBsLcawwGCT/lib/python3.13/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/qElbURkoLuT0oa1n/anyio-4.16.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UWOAxkhtHN8mIC_9/cycler-0.12.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/typing_inspection-0.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/YWqMluZ3uJwBSBUS/lib/python3.13/site-packages/execnet-2.1.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/annotated_doc-0.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/tU6T_XCzWU29uv48/markdown_it_py-4.3.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/YWqMluZ3uJwBSBUS/lib/python3.13/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/typing_extensions-4.15.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/pluggy-1.6.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O5L3EKvQyh0MMzQ1/lib/python3.13/site-packages/yamllint-1.38.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/YWqMluZ3uJwBSBUS/lib/python3.13/site-packages/pytest_xdist-3.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0EbmqG2i0adzvled/pillow-13.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/lJXbYgBsLcawwGCT/lib/python3.13/site-packages/setuptools/_vendor/tomli-2.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/YWqMluZ3uJwBSBUS/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/lJXbYgBsLcawwGCT/lib/python3.13/site-packages/setuptools/_vendor/platformdirs-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/YWqMluZ3uJwBSBUS/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/YWqMluZ3uJwBSBUS/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/lJXbYgBsLcawwGCT/lib/python3.13/site-packages/setuptools/_vendor/importlib_metadata-8.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Pa3uSSKOyFYak4nm/hyper_review-0.77.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wFXr52mHPIlGLVP3/hyper_task-0.35.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/xSgr4Mvsd8KRIdL-/mypy_extensions-1.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/lJXbYgBsLcawwGCT/lib/python3.13/site-packages/setuptools/_vendor/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/yLIaDxjkHvqacV93/hyper_review-0.82.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Iq2ars1CgsHDR2Q5/multidict-6.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/bY52xn246cQRrhsU/agenttools_service-0.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ZYPyL-YJntRuvkGM/hyper_review-0.84.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/lJXbYgBsLcawwGCT/lib/python3.13/site-packages/setuptools/_vendor/autocommand-2.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/lJXbYgBsLcawwGCT/lib/python3.13/site-packages/setuptools/_vendor/more_itertools-10.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/OsGnZX655FMhHSt9/playwright-1.64.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/x65LO2rKN8fcUKlK/router_cli-0.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/K1lRknHjKMeAjPIC/ast_serialize-0.12.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O51SYAa-nPSV0R3K/lib/python3.13/site-packages/wcwidth-0.9.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1l6k9nakkJK2vMU7/hyper_review-0.89.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wxxehnh4nfXHaazX/lib/python3.13/site-packages/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/qeizLtmkDCp0cuJS/hyper_review-0.81.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/lJXbYgBsLcawwGCT/lib/python3.13/site-packages/setuptools/_vendor/backports.tarfile-1.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1LJmoHPk7BwB3urA/lib/python3.13/site-packages/setuptools-84.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/nnGKPdAK_Psr0okO/llvmlite-0.50.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O51SYAa-nPSV0R3K/lib/python3.13/site-packages/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/lJXbYgBsLcawwGCT/lib/python3.13/site-packages/setuptools/_vendor/wheel-0.46.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/l6o_8K59cJVhH-hC/hyper_task-0.30.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4GJ0AfvriNeEeZS0/lib/python3.13/site-packages/multidict-7.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/python_dateutil-4.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/trame_server-4.1.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4GJ0AfvriNeEeZS0/lib/python3.13/site-packages/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/trame_vtk-2.11.17.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/lJXbYgBsLcawwGCT/lib/python3.13/site-packages/setuptools/_vendor/jaraco_context-6.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/pillow-13.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1LJmoHPk7BwB3urA/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/O51SYAa-nPSV0R3K/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/lJXbYgBsLcawwGCT/lib/python3.13/site-packages/setuptools/_vendor/jaraco_functools-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/lJXbYgBsLcawwGCT/lib/python3.13/site-packages/setuptools/_vendor/jaraco.text-4.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1LJmoHPk7BwB3urA/lib/python3.13/site-packages/wheel-0.48.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wxxehnh4nfXHaazX/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/lJXbYgBsLcawwGCT/lib/python3.13/site-packages/setuptools/_vendor/zipp-3.23.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/ezdxf/addons/acisbrowser/data.py
/home/ultra/.cache/uv/archive-v0/O51SYAa-nPSV0R3K/lib/python3.13/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/ezdxf/addons/browser/data.py
/home/ultra/.cache/uv/archive-v0/1LJmoHPk7BwB3urA/lib/python3.13/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O51SYAa-nPSV0R3K/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1LJmoHPk7BwB3urA/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wxxehnh4nfXHaazX/lib/python3.13/site-packages/attrs-26.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1LJmoHPk7BwB3urA/lib/python3.13/site-packages/pytest-9.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wxxehnh4nfXHaazX/lib/python3.13/site-packages/jsonschema-4.26.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O51SYAa-nPSV0R3K/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/424KqJooFaaKadRX/playwright-1.63.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/O51SYAa-nPSV0R3K/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1LJmoHPk7BwB3urA/lib/python3.13/site-packages/setuptools/_vendor/tomli-2.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/TgmVqs5K-4fcXnih/numba-0.68.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1LJmoHPk7BwB3urA/lib/python3.13/site-packages/setuptools/_vendor/platformdirs-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/6O9DmGefUl3CNe4p/packaging-26.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1LJmoHPk7BwB3urA/lib/python3.13/site-packages/setuptools/_vendor/importlib_metadata-8.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/c1R84iX8CAjPoUBU/opencv_python_headless-5.0.0.93.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wxxehnh4nfXHaazX/lib/python3.13/site-packages/pyyaml-6.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1LJmoHPk7BwB3urA/lib/python3.13/site-packages/setuptools/_vendor/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wxxehnh4nfXHaazX/lib/python3.13/site-packages/pytest-9.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1LJmoHPk7BwB3urA/lib/python3.13/site-packages/setuptools/_vendor/autocommand-2.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/VER25kmwm8d66jtp/tifffile-2026.10.15.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1LJmoHPk7BwB3urA/lib/python3.13/site-packages/setuptools/_vendor/more_itertools-10.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/w3D8i-SF7bl0ifWC/trame_components-2.5.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wxxehnh4nfXHaazX/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wxxehnh4nfXHaazX/lib/python3.13/site-packages/jsonschema_specifications-2025.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wxxehnh4nfXHaazX/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1LJmoHPk7BwB3urA/lib/python3.13/site-packages/setuptools/_vendor/backports.tarfile-1.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4GJ0AfvriNeEeZS0/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/wxxehnh4nfXHaazX/lib/python3.13/site-packages/referencing-0.37.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1LJmoHPk7BwB3urA/lib/python3.13/site-packages/setuptools/_vendor/wheel-0.46.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/vsQsgaanI6q2QzXN/hyper_review-0.86.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/hdmDniVGOzLdHHtF/publicsuffixlist-1.1.0.20261010.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wxxehnh4nfXHaazX/lib/python3.13/site-packages/rpds_py-2026.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ty_iquMbrnjvosvo/dbus_fast-5.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4GJ0AfvriNeEeZS0/lib/python3.13/site-packages/attrs-26.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/e6_JDSFZ2R2t3JOK/h11-0.16.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4GJ0AfvriNeEeZS0/lib/python3.13/site-packages/idna-3.20.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/2LPHhqWIUTJsrElE/pyyaml-6.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1LJmoHPk7BwB3urA/lib/python3.13/site-packages/setuptools/_vendor/jaraco_context-6.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/propcache-0.5.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4GJ0AfvriNeEeZS0/lib/python3.13/site-packages/yarl-1.25.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wxxehnh4nfXHaazX/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/more_itertools-11.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/2ptz43mHZjhQKd7R/hyper_review-0.85.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1LJmoHPk7BwB3urA/lib/python3.13/site-packages/setuptools/_vendor/jaraco_functools-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1LJmoHPk7BwB3urA/lib/python3.13/site-packages/setuptools/_vendor/jaraco.text-4.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/vyNlR-yZ2XDr3g43/lib/python3.13/site-packages/types_pyyaml-6.0.12.20261113.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/scipy/sparse/data.py
/home/ultra/.cache/uv/archive-v0/1LJmoHPk7BwB3urA/lib/python3.13/site-packages/setuptools/_vendor/zipp-3.23.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Olj22DGusq3bHjvJ/pip-26.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/m8oRxpy7KpOPUV2I/lib/python3.13/site-packages/trimesh-5.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1LJmoHPk7BwB3urA/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/yPsz3VWey049nFNY/pynacl-1.6.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1LJmoHPk7BwB3urA/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/m8oRxpy7KpOPUV2I/lib/python3.13/site-packages/networkx-3.7.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/AgTTx3cibmRn1Pk1/secretstorage-3.5.0.dist-info/METADATA
/home/ultra/.cache/uv/git-v1/checkouts/174fdc025d863829/63f03fa/portal/manifest.json
/home/ultra/.cache/uv/archive-v0/4GJ0AfvriNeEeZS0/lib/python3.13/site-packages/playwright-1.65.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4GJ0AfvriNeEeZS0/lib/python3.13/site-packages/aiohappyeyeballs-2.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/nlopt-2.11.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4GJ0AfvriNeEeZS0/lib/python3.13/site-packages/frozenlist-1.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/E8CLCcS_NsyN5OnG/huggingface_hub-2.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gVlQ17ZTYuhmEwCM/hyper_review-0.83.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4GJ0AfvriNeEeZS0/lib/python3.13/site-packages/aiosignal-1.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4GJ0AfvriNeEeZS0/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/scipy-1.18.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/aiosignal-1.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/frozenlist-1.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4GJ0AfvriNeEeZS0/lib/python3.13/site-packages/aiohttp-3.14.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4GJ0AfvriNeEeZS0/lib/python3.13/site-packages/pyyaml-6.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/casadi-3.8.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4GJ0AfvriNeEeZS0/lib/python3.13/site-packages/pytest-9.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/trame_components-2.5.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/vyNlR-yZ2XDr3g43/lib/python3.13/site-packages/mypy/test/data.py
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/contourpy-1.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/cycler-0.12.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4GJ0AfvriNeEeZS0/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/fonttools-4.69.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/cadquery_ocp-7.9.3.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4GJ0AfvriNeEeZS0/lib/python3.13/site-packages/propcache-0.5.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/runtype-0.5.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4GJ0AfvriNeEeZS0/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4GJ0AfvriNeEeZS0/lib/python3.13/site-packages/greenlet-3.5.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/g0exaZwTj3JiPmQv/hyper_review-0.85.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/trame_vtk/modules/vtk/serializers/data.py
/home/ultra/.cache/uv/archive-v0/xqOPvFBhzI3voNkC/aiohappyeyeballs-2.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/2aXTy2affT_IHxvW/hyper_review-0.89.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/NVraJwDGvirjhwwg/axe_lite_ctl-0.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/matplotlib-3.11.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/attrs-26.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/idna-3.20.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/typing_extensions-4.16.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/yarl-1.25.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/dWJk7xwScYkJBp_j/idna-3.20.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/wslink-2.6.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/trame_client-4.1.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/A5Gpz086W1eEXSXv/uvicorn-0.49.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/cadquery_ocp_proxy-7.9.3.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/pyyaml-6.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gK4NSAoVKpTGYnIM/ezdxf-1.4.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/aiohappyeyeballs-2.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/numba-0.68.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/m8oRxpy7KpOPUV2I/lib/python3.13/site-packages/lxml-6.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gK4NSAoVKpTGYnIM/ezdxf/addons/acisbrowser/data.py
/home/ultra/.cache/uv/archive-v0/m8oRxpy7KpOPUV2I/lib/python3.13/site-packages/rtree-1.4.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gK4NSAoVKpTGYnIM/ezdxf/addons/browser/data.py
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/aiohttp-3.14.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/lyXy2izCiDLHY0Ks/hyper_review-0.77.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/vyNlR-yZ2XDr3g43/lib/python3.13/site-packages/pathspec-1.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/hUXaegcTJiH6-iVt/tg_cli-1.92.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/vyNlR-yZ2XDr3g43/lib/python3.13/site-packages/ast_serialize-0.5.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/H9TF11S5UrzQzDqj/coverage/data.py
/home/ultra/.cache/uv/archive-v0/dZ0_PVQjmjMO2YFM/cadquery_ocp_proxy-7.9.3.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ExHOFPCj1FZt5aBR/exceptiongroup-1.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/H9TF11S5UrzQzDqj/coverage-7.16.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/r_wSgcwKSBce4KaV/scipy-1.18.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/vyNlR-yZ2XDr3g43/lib/python3.13/site-packages/mypy-2.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/NPMJhmkSCN9KpJyZ/hyper_computer-0.6.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/contourpy/util/data.py
/home/ultra/.cache/uv/archive-v0/sM6A5VkYyKJjSo2N/lib/python3.13/site-packages/multimethod-1.12.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/m8oRxpy7KpOPUV2I/lib/python3.13/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1eB-gaq4Bwm1wZ3N/lxml-6.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/vyNlR-yZ2XDr3g43/lib/python3.13/site-packages/typing_extensions-4.15.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/vyNlR-yZ2XDr3g43/lib/python3.13/site-packages/librt-0.11.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/WSOEDZIr9cDrdFBr/pyyaml-6.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4tjKDtrCNWIge7Rm/tg_call_lib-0.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/vyNlR-yZ2XDr3g43/lib/python3.13/site-packages/mypy_extensions-1.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/vyNlR-yZ2XDr3g43/lib/python3.13/site-packages/pyyaml-6.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/mwfMgufoNnzCaX5-/pyaes-1.6.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/kXqNnAXx4_DD7MrK/librt-0.15.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/9o-bmdT17WUNbosT/hyper_review-0.90.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ZJBiR5wYqBSMWkgn/pip_audit-2.10.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/rLzWQlcz7cLAKf4s/packaging-26.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/phEb-SFmhIWFBcRx/trove_classifiers-2026.9.21.13.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/IsP8kzDb0wWblgYY/propcache-0.5.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/zTDKvOAfmS7GlWYG/lib/python3.13/site-packages/playwright-1.65.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/YnkgCTgJG66nKKCv/lib/python3.14/site-packages/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/zTDKvOAfmS7GlWYG/lib/python3.13/site-packages/greenlet-3.5.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0Vh6Bx2e-12SPyU3/lib/python3.12/site-packages/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/b3EgXpy-cA9PNrmK/trame_vtk/modules/vtk/serializers/data.py
/home/ultra/.cache/uv/archive-v0/YnkgCTgJG66nKKCv/lib/python3.14/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/YnkgCTgJG66nKKCv/lib/python3.14/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/b3EgXpy-cA9PNrmK/trame_vtk-2.11.17.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/YnkgCTgJG66nKKCv/lib/python3.14/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/YnkgCTgJG66nKKCv/lib/python3.14/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/m8tYJ_gvHz1rMpwE/httpx-0.28.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/JnkmHhYZXRMJYhcd/srp-1.0.22.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/w3EEsYl4WuX1zJQW/hyper_review-0.82.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/IIha-6FB4ifWWomm/ruff-0.17.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4AMBLa5vF2m3zHjq/coverage-7.14.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4AMBLa5vF2m3zHjq/coverage/data.py
/home/ultra/.cache/uv/archive-v0/YnkgCTgJG66nKKCv/lib/python3.14/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/q4oetEqQpCfLl8Yn/attrs-26.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/leo5oUJGJEeTEpD1/hyper_review-0.89.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/IiNnfiGNBDul8P2N/axe_cli-0.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/9HVdPDlYe3W4QKjF/pillow-12.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0Vh6Bx2e-12SPyU3/lib/python3.12/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/VPrQHYft7c-8Tt0F/click-8.4.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4O1cGwgBPKxf-8_h/hyper_harness-0.15.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/r_wSgcwKSBce4KaV/scipy/sparse/data.py
/home/ultra/.cache/uv/archive-v0/3cpOYYR2MI-Zjnl9/tinycss2-1.5.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/WNQ0Q67JTYyPtAJB/pip_requirements_parser-32.0.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Q3ZviCYGjY5FsFAv/lib/python3.13/site-packages/ada_url-4.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/58vAZSTjUktvor18/hyper_review-0.78.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/3ae-MNCBTkiqeZyW/agenttools_pr_metadata-0.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/NQiLA3P2cGEz44Hh/pillow-13.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0Vh6Bx2e-12SPyU3/lib/python3.12/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/MV1ALV_xR_rdLPUS/axe_cli-0.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/2x3aXbQ2nO1xySGy/hyper_review-0.78.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ijFzgre9lmWML_PN/starlette-1.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Q3ZviCYGjY5FsFAv/lib/python3.13/site-packages/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Q3ZviCYGjY5FsFAv/lib/python3.13/site-packages/cffi-2.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/xMxGrFDpCmakwBn-/ruff-0.15.13.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0Vh6Bx2e-12SPyU3/lib/python3.12/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/hN8-ww3KYhHgYRiA/cyclonedx_python_lib-11.12.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Q3ZviCYGjY5FsFAv/lib/python3.13/site-packages/referencing-0.37.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/jDWI68ZP6gEBv6L2/mypy-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Q3ZviCYGjY5FsFAv/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/BrsMAbyLqD6zyWf-/ruff-0.15.16.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Q3ZviCYGjY5FsFAv/lib/python3.13/site-packages/rpds_py-2026.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0Vh6Bx2e-12SPyU3/lib/python3.12/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/numpy-2.4.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0Vh6Bx2e-12SPyU3/lib/python3.12/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/h11-0.16.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Q3ZviCYGjY5FsFAv/lib/python3.13/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/E5zCHiNFxLVCJsyj/pyyaml-6.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Q3ZviCYGjY5FsFAv/lib/python3.13/site-packages/pycparser-3.12.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/LnG7TjOZsrm8GiCX/hyper_review-0.88.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Q3ZviCYGjY5FsFAv/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/Q3ZviCYGjY5FsFAv/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/5rmduwYtDhlGlehD/ruff-0.16.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/tiILBQpQwzCo5aKJ/PySocks-1.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Q3ZviCYGjY5FsFAv/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/I-8_LsaqluMmDfcD/hyper_review-0.78.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0qfyyJVgVmRNO-ok/annotated_doc-0.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UVQgb9Zj9uCtG96C/hyper_review-0.89.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Q3ZviCYGjY5FsFAv/lib/python3.13/site-packages/pyyaml-6.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wtQoVI_Br-Q4OEJE/lib/python3.13/site-packages/mdit_py_plugins-0.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-6cUCxhlXol3KlOs/flatbuffers-25.12.19.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wtQoVI_Br-Q4OEJE/lib/python3.13/site-packages/ada_url-4.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Q3ZviCYGjY5FsFAv/lib/python3.13/site-packages/jsonschema_specifications-2025.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wtQoVI_Br-Q4OEJE/lib/python3.13/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/JKd4MSL1UcDXko8j/passwords_app-0.3.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wtQoVI_Br-Q4OEJE/lib/python3.13/site-packages/pycparser-3.12.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Q3ZviCYGjY5FsFAv/lib/python3.13/site-packages/attrs-26.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Q3ZviCYGjY5FsFAv/lib/python3.13/site-packages/jsonschema-4.26.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wtQoVI_Br-Q4OEJE/lib/python3.13/site-packages/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wtQoVI_Br-Q4OEJE/lib/python3.13/site-packages/cffi-2.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/L9KyVbY5qBuGHMF-/ruff-0.15.18.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/wcwidth-0.9.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-X2TawoI8euHgDqh/hyper_qa-0.7.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wtQoVI_Br-Q4OEJE/lib/python3.13/site-packages/mdurl-0.1.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Rztm-t1Ay2xgwvKt/lib/python3.13/site-packages/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/r_owwAblWkBFd5Yg/hyper_review-0.90.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/t6xLX-V6h-X1PTYO/hyper_harness-0.15.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/jY2vg1w-c2_h4gR8/tomli-2.4.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wtQoVI_Br-Q4OEJE/lib/python3.13/site-packages/markdown_it_py-4.3.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/certifi-2026.5.20.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/vQlLXcgEE4HEzMzu/httpx-0.29.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Cd1AtyxhdhXlpwki/srcset-0.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/httpx-0.28.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/GO7_3NvKLHsvox_F/hyper_review-0.88.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ESxFG540AvdkFIMO/lib/python3.13/site-packages/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ESxFG540AvdkFIMO/lib/python3.13/site-packages/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/annotated_types-0.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/PHbRMj3oCcCsPi7z/lib3mf-2.5.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/x1wJG6YlhIYsZeJn/hyper_review-0.89.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/b5HCiNOgUWRrT_ZB/xenon-0.9.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QLiKEvBq6pgN3v9Z/hyper_review-0.81.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/packaging-26.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/uvicorn-0.49.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/VSBXbjxk2vMRgIEp/hyper_qa-0.7.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Rztm-t1Ay2xgwvKt/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/annotated_doc-0.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wtQoVI_Br-Q4OEJE/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Dui3o0vrkLYolNMK/hyper_review-0.89.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wtQoVI_Br-Q4OEJE/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/pluggy-1.6.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/typing_inspection-0.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ESxFG540AvdkFIMO/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/jDWI68ZP6gEBv6L2/mypy/test/data.py
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/typing_extensions-4.15.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ESxFG540AvdkFIMO/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/ESxFG540AvdkFIMO/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/yamllint-1.38.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/khTJRMIc6RTfng8d/lib/python3.13/site-packages/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/85_BTQ_-vICih9wa/pyflakes-3.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wtQoVI_Br-Q4OEJE/lib/python3.13/site-packages/attrs-26.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/E15pOJMdXIaigVnu/selenium-4.51.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ESxFG540AvdkFIMO/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/oTUFNGroRChHP40O/packageurl_python-0.17.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wtQoVI_Br-Q4OEJE/lib/python3.13/site-packages/jsonschema-4.26.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wtQoVI_Br-Q4OEJE/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wtQoVI_Br-Q4OEJE/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/khTJRMIc6RTfng8d/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/Rztm-t1Ay2xgwvKt/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wtQoVI_Br-Q4OEJE/lib/python3.13/site-packages/referencing-0.37.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/pygments-2.20.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/pyyaml-6.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wtQoVI_Br-Q4OEJE/lib/python3.13/site-packages/jsonschema_specifications-2025.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/6OingIFBTEJAv3jG/lib/python3.13/site-packages/usd_core-26.11.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wtQoVI_Br-Q4OEJE/lib/python3.13/site-packages/rpds_py-2026.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wtQoVI_Br-Q4OEJE/lib/python3.13/site-packages/pyyaml-6.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Rztm-t1Ay2xgwvKt/lib/python3.13/site-packages/pytest-9.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/khTJRMIc6RTfng8d/lib/python3.13/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Rztm-t1Ay2xgwvKt/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/iniconfig-2.3.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Rztm-t1Ay2xgwvKt/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iXycWcJQ5PZgoJKU/httpcore-1.0.9.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/khTJRMIc6RTfng8d/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/starlette-1.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Nj-Qp2BIvNg3Sqy0/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/khTJRMIc6RTfng8d/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/xoy0szDTc9TH-1S2/lib/python3.13/site-packages/trimesh-5.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/khTJRMIc6RTfng8d/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/xoy0szDTc9TH-1S2/lib/python3.13/site-packages/pyparsing-3.3.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Nj-Qp2BIvNg3Sqy0/lib/python3.13/site-packages/execnet-2.1.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Nj-Qp2BIvNg3Sqy0/lib/python3.13/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/shapely-2.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0qbvWovSFpuLYddm/yamllint-1.38.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Nj-Qp2BIvNg3Sqy0/lib/python3.13/site-packages/pytest_xdist-3.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Nj-Qp2BIvNg3Sqy0/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Nj-Qp2BIvNg3Sqy0/lib/python3.13/site-packages/pytest-9.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ZSaLlG-_CAEidTHa/hyper_review-0.89.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/pytest-9.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ccJAoJxp3vpQNreI/setuptools-84.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/pytest_timeout-2.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Nj-Qp2BIvNg3Sqy0/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/pathspec-1.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/xoy0szDTc9TH-1S2/lib/python3.13/site-packages/ezdxf-1.4.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Nj-Qp2BIvNg3Sqy0/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/xoy0szDTc9TH-1S2/lib/python3.13/site-packages/networkx-3.7.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/pyte-0.8.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/MBkIrR466Z0Nulc9/platformdirs-4.14.8.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ccJAoJxp3vpQNreI/setuptools/_vendor/tomli-2.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ccJAoJxp3vpQNreI/setuptools/_vendor/platformdirs-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1f-iSk44ykSKbPYu/tg_cli-1.89.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ccJAoJxp3vpQNreI/setuptools/_vendor/importlib_metadata-8.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ccJAoJxp3vpQNreI/setuptools/_vendor/autocommand-2.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/SLLJiSbwLpnfn61n/lib/python3.11/site-packages/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ccJAoJxp3vpQNreI/setuptools/_vendor/packaging-26.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4NBIUT33LjAw_Q81/license_expression-30.4.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ccJAoJxp3vpQNreI/setuptools/_vendor/more_itertools-10.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/IXY1ndDA628CRQBx/pillow-12.3.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ccJAoJxp3vpQNreI/setuptools/_vendor/backports.tarfile-1.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ccJAoJxp3vpQNreI/setuptools/_vendor/wheel-0.46.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/markdown-3.10.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/JK4LLLdicFG6I63L/lxml-6.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/SLLJiSbwLpnfn61n/lib/python3.11/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/ccJAoJxp3vpQNreI/setuptools/_vendor/jaraco_context-6.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/zgejEV1aMPw6fp5Q/cairosvg-2.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/vKqtVcdcTAAVBODj/defusedxml-0.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Csa1JP95K93niB2u/hyper_review-0.88.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ccJAoJxp3vpQNreI/setuptools/_vendor/jaraco_functools-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ccJAoJxp3vpQNreI/setuptools/_vendor/jaraco.text-4.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sbVWFCI7wA2xGyrU/bsdiff4-1.4.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/5WCM_guh9rMlw9ZQ/pyee-13.0.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ccJAoJxp3vpQNreI/setuptools/_vendor/zipp-3.23.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/y4JV5frcBg6ANueo/hyper_computer-0.6.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/WKUDSQL_vcpsvgnS/charset_normalizer-3.5.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/AonY4DvSWNrtNa-2/hyper_pm-0.14.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/A35sjc2541UhkIOA/tg_cli-1.78.1.dist-info/METADATA
/home/ultra/.cache/uv/git-v1/checkouts/174fdc025d863829/85501e9/portal/manifest.json
/home/ultra/.cache/uv/archive-v0/td5dJQWYMyeQeyyM/hyper_review-0.88.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/LQnLGsAcXE1vf_Gm/librt-0.17.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/5SLTQPkz_FA_EKZ0/hyper_review-0.84.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1eYP5m7gsiZS8fJ3/hyper_review-0.89.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Mz0nW7zG0UYKWHoC/outcome-1.3.0.post0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/fastapi-0.136.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-vuWOPx61iuN9DIE/hyper_rig-0.82.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/SLLJiSbwLpnfn61n/lib/python3.11/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/click-8.4.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/pydantic_core-2.46.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ipPwDiOe41up51aZ/tomlkit-0.15.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/SLLJiSbwLpnfn61n/lib/python3.11/site-packages/pyyaml-6.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/SLLJiSbwLpnfn61n/lib/python3.11/site-packages/pytest-9.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/rgidb9ASh6B__7gr/lib/python3.12/site-packages/trimesh-5.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/rgidb9ASh6B__7gr/lib/python3.12/site-packages/kiwisolver-1.5.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/pydantic-2.13.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/h5cPMdBV0kwiFCNz/hyper_review-0.86.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/rgidb9ASh6B__7gr/lib/python3.12/site-packages/pyparsing-3.3.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/th5zj6nhfZvHs7UN/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/markupsafe-3.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/w_uAAFvQtllnSMbf/mdit_py_plugins-0.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/SLLJiSbwLpnfn61n/lib/python3.11/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/th5zj6nhfZvHs7UN/lib/python3.13/site-packages/usd_core-26.11.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/th5zj6nhfZvHs7UN/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/rgidb9ASh6B__7gr/lib/python3.12/site-packages/tzdata-2026.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/SLLJiSbwLpnfn61n/lib/python3.11/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/rgidb9ASh6B__7gr/lib/python3.12/site-packages/networkx-3.7.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sM4ksmrGRkB-RWiD/hyper_dev-0.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/oROPMT0wDIT94kgL/pyrofork-2.3.69.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/5JY3fR3lRIKtQOc9/httpcore2-2.16.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/a5YPOU2gdzb1OSvO/lib/python3.13/site-packages/ada_url-4.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ReswmGveSVD6NmsO/ruff-0.17.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/a5YPOU2gdzb1OSvO/lib/python3.13/site-packages/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/a5YPOU2gdzb1OSvO/lib/python3.13/site-packages/cffi-2.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/pHMNT3OQd2UrYFDo/hyper_review-0.81.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sFK20QQ3lXkdF99Y/vulture-2.16.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/idna-3.18.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9u4oWsB6qmXEUV_/lib/python3.13/site-packages/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/a5YPOU2gdzb1OSvO/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/v9u4oWsB6qmXEUV_/lib/python3.13/site-packages/setuptools-84.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/jinja2-3.1.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/httpcore-1.0.9.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1KvLKEpgGiz8icnV/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/wXdWUJovadf1bzZB/lib/python3.13/site-packages/anyio-4.13.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9u4oWsB6qmXEUV_/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0DeMzbHO0cEoKmIA/hyper_review-0.90.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/zvGhXBVvcF3DUJPS/lib/python3.13/site-packages/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9u4oWsB6qmXEUV_/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/BHdX7JaO7iMp-Fic/axe_lite_ctl-0.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/zvGhXBVvcF3DUJPS/lib/python3.13/site-packages/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/zvGhXBVvcF3DUJPS/lib/python3.13/site-packages/setuptools-84.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1KvLKEpgGiz8icnV/lib/python3.13/site-packages/playwright-1.65.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9u4oWsB6qmXEUV_/lib/python3.13/site-packages/setuptools/_vendor/tomli-2.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9u4oWsB6qmXEUV_/lib/python3.13/site-packages/setuptools/_vendor/platformdirs-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9u4oWsB6qmXEUV_/lib/python3.13/site-packages/wheel-0.48.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1KvLKEpgGiz8icnV/lib/python3.13/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1KvLKEpgGiz8icnV/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9u4oWsB6qmXEUV_/lib/python3.13/site-packages/setuptools/_vendor/importlib_metadata-8.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/E0eb6wHe_xEyYVY3/platformdirs-4.14.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/toNFPzKYNoK9cTg7/lib/python3.13/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9u4oWsB6qmXEUV_/lib/python3.13/site-packages/setuptools/_vendor/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/toNFPzKYNoK9cTg7/lib/python3.13/site-packages/scipy-1.18.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9u4oWsB6qmXEUV_/lib/python3.13/site-packages/setuptools/_vendor/autocommand-2.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/zvGhXBVvcF3DUJPS/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/v9u4oWsB6qmXEUV_/lib/python3.13/site-packages/setuptools/_vendor/more_itertools-10.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1KvLKEpgGiz8icnV/lib/python3.13/site-packages/pytest-9.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9u4oWsB6qmXEUV_/lib/python3.13/site-packages/execnet-2.1.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9u4oWsB6qmXEUV_/lib/python3.13/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1KvLKEpgGiz8icnV/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/rgidb9ASh6B__7gr/lib/python3.12/site-packages/contourpy-1.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/zvGhXBVvcF3DUJPS/lib/python3.13/site-packages/wheel-0.48.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9u4oWsB6qmXEUV_/lib/python3.13/site-packages/setuptools/_vendor/backports.tarfile-1.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/rgidb9ASh6B__7gr/lib/python3.12/site-packages/cycler-0.12.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9u4oWsB6qmXEUV_/lib/python3.13/site-packages/pytest_xdist-3.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1KvLKEpgGiz8icnV/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/rgidb9ASh6B__7gr/lib/python3.12/site-packages/fonttools-4.69.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9u4oWsB6qmXEUV_/lib/python3.13/site-packages/setuptools/_vendor/wheel-0.46.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/zvGhXBVvcF3DUJPS/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1KvLKEpgGiz8icnV/lib/python3.13/site-packages/greenlet-3.5.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/zvGhXBVvcF3DUJPS/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/zvGhXBVvcF3DUJPS/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/a5YPOU2gdzb1OSvO/lib/python3.13/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9u4oWsB6qmXEUV_/lib/python3.13/site-packages/setuptools/_vendor/jaraco_context-6.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/viht5lbBx-1u-mR2/hyper_rig-0.80.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/a5YPOU2gdzb1OSvO/lib/python3.13/site-packages/pycparser-3.12.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9u4oWsB6qmXEUV_/lib/python3.13/site-packages/setuptools/_vendor/jaraco_functools-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/l4KTEBybRSPIa5eQ/tg_call_lib-0.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/k3S8EhWnMMueIj4l/tomlkit-0.15.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/xoy0szDTc9TH-1S2/lib/python3.13/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/zvGhXBVvcF3DUJPS/lib/python3.13/site-packages/setuptools/_vendor/tomli-2.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/toNFPzKYNoK9cTg7/lib/python3.13/site-packages/scipy/sparse/data.py
/home/ultra/.cache/uv/archive-v0/rgidb9ASh6B__7gr/lib/python3.12/site-packages/matplotlib-3.11.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9u4oWsB6qmXEUV_/lib/python3.13/site-packages/setuptools/_vendor/jaraco.text-4.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/a5YPOU2gdzb1OSvO/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/xoy0szDTc9TH-1S2/lib/python3.13/site-packages/scipy-1.18.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/TQHQX89eP7TaunH5/hyper_review-0.84.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9u4oWsB6qmXEUV_/lib/python3.13/site-packages/setuptools/_vendor/zipp-3.23.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/zvGhXBVvcF3DUJPS/lib/python3.13/site-packages/setuptools/_vendor/platformdirs-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/5qbrDN1zfK1IFYCJ/tg_cli-1.86.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/zvGhXBVvcF3DUJPS/lib/python3.13/site-packages/setuptools/_vendor/importlib_metadata-8.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/xoy0szDTc9TH-1S2/lib/python3.13/site-packages/rtree-1.4.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/zvGhXBVvcF3DUJPS/lib/python3.13/site-packages/setuptools/_vendor/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/zvGhXBVvcF3DUJPS/lib/python3.13/site-packages/setuptools/_vendor/autocommand-2.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ypqnrWt25TME5Z6h/lib/python3.14/site-packages/pyyaml-6.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/zvGhXBVvcF3DUJPS/lib/python3.13/site-packages/setuptools/_vendor/more_itertools-10.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/rgidb9ASh6B__7gr/lib/python3.12/site-packages/lxml-6.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/rgidb9ASh6B__7gr/lib/python3.12/site-packages/pillow-13.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sAKMeh2fLuWV-CWK/rtree-1.4.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/a5YPOU2gdzb1OSvO/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/eg4Vy5bYpJzbhW0W/axe_lite_ctl-0.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/zvGhXBVvcF3DUJPS/lib/python3.13/site-packages/setuptools/_vendor/backports.tarfile-1.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/rgidb9ASh6B__7gr/lib/python3.12/site-packages/contourpy/util/data.py
/home/ultra/.cache/uv/archive-v0/zvGhXBVvcF3DUJPS/lib/python3.13/site-packages/setuptools/_vendor/wheel-0.46.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/a5YPOU2gdzb1OSvO/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/rgidb9ASh6B__7gr/lib/python3.12/site-packages/python_dateutil-4.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9u4oWsB6qmXEUV_/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9u4oWsB6qmXEUV_/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/5exfWaeDas6XniPQ/stevedore-5.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/zvGhXBVvcF3DUJPS/lib/python3.13/site-packages/setuptools/_vendor/jaraco_context-6.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/zvGhXBVvcF3DUJPS/lib/python3.13/site-packages/setuptools/_vendor/jaraco_functools-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/KsrMOdgDCcAiYNwx/tg_cli-1.79.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/zvGhXBVvcF3DUJPS/lib/python3.13/site-packages/setuptools/_vendor/jaraco.text-4.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/zvGhXBVvcF3DUJPS/lib/python3.13/site-packages/setuptools/_vendor/zipp-3.23.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FLmP2MPZDC16An4L/lib/python3.13/site-packages/pyproject_hooks-1.3.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FLmP2MPZDC16An4L/lib/python3.13/site-packages/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/rgidb9ASh6B__7gr/lib/python3.12/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/xoy0szDTc9TH-1S2/lib/python3.13/site-packages/fonttools-4.68.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FLmP2MPZDC16An4L/lib/python3.13/site-packages/setuptools-84.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/rgidb9ASh6B__7gr/lib/python3.12/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/xoy0szDTc9TH-1S2/lib/python3.13/site-packages/typing_extensions-4.16.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/xoy0szDTc9TH-1S2/lib/python3.13/site-packages/shapely-2.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/rMFps92CMl4Z2DAO/pyee-14.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/OX93Uw5jO_xKX5Y4/librt-0.16.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/IJdZJ0bLkFUV3_7u/markdown_it_py-4.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UiQ0dky-MnH13Bk1/aiohttp-3.14.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FLmP2MPZDC16An4L/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/xoy0szDTc9TH-1S2/lib/python3.13/site-packages/ezdxf/addons/acisbrowser/data.py
/home/ultra/.cache/uv/archive-v0/HitbkSE1RlKpzc0i/six-1.17.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/xoy0szDTc9TH-1S2/lib/python3.13/site-packages/ezdxf/addons/browser/data.py
/home/ultra/.cache/uv/archive-v0/Alf3DJ9WZ2-GqyGc/hyper_review-0.79.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/NdRfvqppqtn-HSwG/hyper_review-0.77.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/VngmYTt5_kSdcedR/ast_serialize-0.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/DCBO0AzBNsxKIrjR/hyper_review-0.90.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/N01vT4zh6q68vRkb/hyper_review-0.91.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/6r96oQbU8ri3CVVQ/propcache-0.5.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/7EQzbgA3EYv75wvb/pycparser-3.11.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/I6gavl1eJPtlOaPe/pluggy-1.6.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/EP4ybpVlS8V6O0FH/hyper_review-0.90.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/SNwGV4brkNJhZnHC/rpds_py-2026.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wlQSFw4oHyVsxMeN/urllib3-2.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/W3kTAaJfKBVl1Api/pydantic-2.13.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/y_yjoWSi0oy3iILc/protobuf-7.36.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/XL-wv5N2QPexShhD/hyper_review-0.90.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FLmP2MPZDC16An4L/lib/python3.13/site-packages/wheel-0.48.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/obr6OB5O_2Gt7Ig2/idna-3.18.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/q8XG26LDRQunq5sz/zxcvbn-4.5.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/NdCwdRQ5Ywbbe_M-/opencv_python_headless-4.14.0.94.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/KPs3O2xiPDK_Xav3/hyper_review-0.88.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sXzqjvo2ftgmlJ-e/hatchling-1.33.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/2z_bEXhi8etSRIqQ/tifffile-2026.11.26.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/2uwOdpYFkBUjDv-_/hyper_review-0.78.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/pwL5Jq1qGyjD30l_/lib/python3.12/site-packages/wcwidth-0.9.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iVJOPpsVeYEOxDvC/hyper_review-0.88.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/pwL5Jq1qGyjD30l_/lib/python3.12/site-packages/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/LC489cKqOt0PsJ8X/hyper_review-0.89.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/pwL5Jq1qGyjD30l_/lib/python3.12/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/VWrDmxHu8nVzACNI/hyper_review-0.88.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/pwL5Jq1qGyjD30l_/lib/python3.12/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/cf5fL_MKyIc6SzD_/hyper_harness-0.13.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/pwL5Jq1qGyjD30l_/lib/python3.12/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/bbWKrLnswZN9XDus/pytest_benchmark-5.3.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/lWTQv3n9DqeLd6H-/hyper_review-0.82.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/65QkjRHahTHG9TMy/hyper_review-0.75.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/hwHslrJCCnPdJdeQ/mypy/test/data.py
/home/ultra/.cache/uv/archive-v0/o-b4pRv-bcVPKolg/hypothesis/internal/conjecture/data.py
/home/ultra/.cache/uv/archive-v0/M89XibGfP0T-y7UX/msgpack-1.2.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/o-b4pRv-bcVPKolg/hypothesis-6.168.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/hwHslrJCCnPdJdeQ/mypy-1.20.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/BQqyLS3i-LIglHCD/hyper_review-0.85.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/pwL5Jq1qGyjD30l_/lib/python3.12/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/pwL5Jq1qGyjD30l_/lib/python3.12/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Hbypg8dwx5DIQz-v/hyper_review-0.85.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/typing_extensions-4.15.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Di-2qMxSI_24Pr__/hyper_task-0.34.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/T9SEEe_ASfmM45Rl/execnet-2.1.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FLmP2MPZDC16An4L/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/rPYoRvYQSOLrVwqv/hyper_review-0.81.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/W0vkCQ7lwzOciO_W/lib/python3.13/site-packages/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4CuHIIrohC5ROQxK/bandit-1.9.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/shapely-2.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/U0EuQjAMUR1Rtoc2/cadquery-2.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FLmP2MPZDC16An4L/lib/python3.13/site-packages/pytest-9.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/b6eDEMYxh-mgGjwG/lib/python3.13/site-packages/multidict-7.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/numpy-2.4.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/pygments-2.20.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/h11-0.16.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/pyyaml-6.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/b6eDEMYxh-mgGjwG/lib/python3.13/site-packages/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/njmuH3i-KTrkClwr/hyper_rig-0.84.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/iniconfig-2.3.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FLmP2MPZDC16An4L/lib/python3.13/site-packages/setuptools/_vendor/tomli-2.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/xoy0szDTc9TH-1S2/lib/python3.13/site-packages/scipy/sparse/data.py
/home/ultra/.cache/uv/archive-v0/-pdl75H6kpmZ7NDH/python_debian-1.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/starlette-1.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/nc55T0cOx3ibZ5s8/hyper_computer-0.6.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FLmP2MPZDC16An4L/lib/python3.13/site-packages/setuptools/_vendor/platformdirs-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/wcwidth-0.9.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/W0vkCQ7lwzOciO_W/lib/python3.13/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FLmP2MPZDC16An4L/lib/python3.13/site-packages/setuptools/_vendor/importlib_metadata-8.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/W0vkCQ7lwzOciO_W/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/W0vkCQ7lwzOciO_W/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4-KyWRkqtAd5eYtQ/hyper_task-0.30.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/certifi-2026.5.20.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/anyio-4.13.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/BUPqfX9ESkm7gX1p/pytetwild-0.2.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/httpx-0.28.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/W0vkCQ7lwzOciO_W/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/W0vkCQ7lwzOciO_W/lib/python3.13/site-packages/playwright-1.65.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/W0vkCQ7lwzOciO_W/lib/python3.13/site-packages/greenlet-3.5.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/annotated_types-0.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FLmP2MPZDC16An4L/lib/python3.13/site-packages/setuptools/_vendor/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FLmP2MPZDC16An4L/lib/python3.13/site-packages/setuptools/_vendor/autocommand-2.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FLmP2MPZDC16An4L/lib/python3.13/site-packages/setuptools/_vendor/more_itertools-10.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/W0vkCQ7lwzOciO_W/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/b6eDEMYxh-mgGjwG/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/b6eDEMYxh-mgGjwG/lib/python3.13/site-packages/idna-3.20.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/b6eDEMYxh-mgGjwG/lib/python3.13/site-packages/yarl-1.25.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/b6eDEMYxh-mgGjwG/lib/python3.13/site-packages/propcache-0.5.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/b6eDEMYxh-mgGjwG/lib/python3.13/site-packages/aiosignal-1.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ZKOiT53d7XQEUfZu/pytest_asyncio-1.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/b6eDEMYxh-mgGjwG/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/b6eDEMYxh-mgGjwG/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/b6eDEMYxh-mgGjwG/lib/python3.13/site-packages/aiohttp-3.14.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/b6eDEMYxh-mgGjwG/lib/python3.13/site-packages/pytest-9.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ezBKhzpr_WZS9O_j/fsspec-2026.9.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/b6eDEMYxh-mgGjwG/lib/python3.13/site-packages/greenlet-3.5.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/b6eDEMYxh-mgGjwG/lib/python3.13/site-packages/aiohappyeyeballs-2.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/idna-3.18.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/b6eDEMYxh-mgGjwG/lib/python3.13/site-packages/frozenlist-1.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/jinja2-3.1.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/b6eDEMYxh-mgGjwG/lib/python3.13/site-packages/playwright-1.65.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/WmmhWunWrbqK8RYS/msgpack-1.2.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ezBKhzpr_WZS9O_j/fsspec/implementations/data.py
/home/ultra/.cache/uv/archive-v0/V93w5ddGXgcXdtyK/fonttools-4.69.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/httpcore-1.0.9.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/b6eDEMYxh-mgGjwG/lib/python3.13/site-packages/attrs-26.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/annotated_doc-0.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/BzCB1ZgyT08Hy54k/pytest-9.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/uvicorn-0.49.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/pluggy-1.6.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/packaging-26.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/typing_inspection-0.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/pytest-9.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/pydantic_core-2.46.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/markdown-3.10.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/pytest_timeout-2.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FLmP2MPZDC16An4L/lib/python3.13/site-packages/setuptools/_vendor/backports.tarfile-1.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/pyte-0.8.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FLmP2MPZDC16An4L/lib/python3.13/site-packages/setuptools/_vendor/wheel-0.46.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/pydantic-2.13.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/b6eDEMYxh-mgGjwG/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/markupsafe-3.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/fastapi-0.136.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/click-8.4.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FLmP2MPZDC16An4L/lib/python3.13/site-packages/setuptools/_vendor/jaraco_context-6.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/nLJeopOty2ZxPg5o/toml-0.10.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/KsO0Bmw08AJIKNLL/sortedcontainers-2.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Sbuiw90Bt8XcT15z/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/FLmP2MPZDC16An4L/lib/python3.13/site-packages/setuptools/_vendor/jaraco_functools-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/XXysGNyhWydMv7jn/multidict-7.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/P19B-NVrLBLawVFM/hyper_rig-0.83.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FLmP2MPZDC16An4L/lib/python3.13/site-packages/setuptools/_vendor/jaraco.text-4.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FLmP2MPZDC16An4L/lib/python3.13/site-packages/setuptools/_vendor/zipp-3.23.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/T_VESJEp4SGEmHJ5/hyper_rig-0.74.8.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/xF30mN0IJinz0QQe/boolean_py-5.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fiQJroWjWIcmr2jq/lib/python3.13/site-packages/multidict-7.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/B-7Pg72v8uoCm8Ar/markupsafe-3.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/HUYRMEy8ikvYplJI/vtk-9.6.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fiQJroWjWIcmr2jq/lib/python3.13/site-packages/attrs-26.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fiQJroWjWIcmr2jq/lib/python3.13/site-packages/idna-3.20.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fiQJroWjWIcmr2jq/lib/python3.13/site-packages/yarl-1.25.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/MKUauI0Owx2lu3vb/scikit_fem-12.0.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fiQJroWjWIcmr2jq/lib/python3.13/site-packages/aiohappyeyeballs-2.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ZuQuUcCHO5QzwqUZ/hyper_review-0.85.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FcPNPV3IsIYZM26j/hyper_review-0.90.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/lAAw0OqwdVqWbgFX/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QI5kDMLRhdO13kLp/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/fiQJroWjWIcmr2jq/lib/python3.13/site-packages/frozenlist-1.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/50NnJdhs3aEgnjRB/anyio-4.13.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/3h56N4FuoNdswzCd/cachecontrol-0.14.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Y-CzpHz_Pd4FBbP9/multidict-7.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/SaRp2wPFmaJLiE6Y/lib/python3.13/site-packages/pyyaml-6.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QI5kDMLRhdO13kLp/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/M8q0adYssSkBfrDr/aiosignal-1.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/HLmiU1lrvIf25nlY/hyper_review-0.88.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/vnvvt5CTyxbMuZqD/hyper_review-0.79.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/n0WK91gEsGPCFxwx/fastapi-0.136.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/k9Yd7nW8RsIuNAQI/types_pyyaml-6.0.12.20261113.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fiQJroWjWIcmr2jq/lib/python3.13/site-packages/aiosignal-1.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/WZAxIbOaQBZ-TvPO/ruff-0.16.10.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fiQJroWjWIcmr2jq/lib/python3.13/site-packages/aiohttp-3.14.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/qTqudgGQLRV24nnB/hyper_review-0.85.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/SaRp2wPFmaJLiE6Y/lib/python3.13/site-packages/pillow-12.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fiQJroWjWIcmr2jq/lib/python3.13/site-packages/pyyaml-6.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/i0FlPiKB13wexcKR/editables-0.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iUoNIBrL6-6v8TX5/markdown_it_py-3.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/vp2g3TmhGCGVNfhU/tomli_w-1.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/rfsNeAtMMlPOBgzc/axe_lite_ctl-0.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fiQJroWjWIcmr2jq/lib/python3.13/site-packages/propcache-0.5.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QI5kDMLRhdO13kLp/lib/python3.13/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/19VwM4T_AR1khASx/usd_core-26.11.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FLmP2MPZDC16An4L/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QI5kDMLRhdO13kLp/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/JC_GbKyn0xIGAF1L/mando-0.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/oTWZWhYVFhNXKnK1/agenttools_errors-0.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FLmP2MPZDC16An4L/lib/python3.13/site-packages/build-1.6.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ekIM7zhvHQT2aZON/trio_websocket-0.12.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/70Qhfmx2LhITyXZu/certifi-2026.5.20.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FViCGm0HFqJ06gF_/lib/python3.11/site-packages/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QI5kDMLRhdO13kLp/lib/python3.13/site-packages/pytest-9.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/BxjTNmx8A8E_4ccl/pillow_heif-1.9.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QI5kDMLRhdO13kLp/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ZKR3BH50s_HjB7o9/httpx2-2.16.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sXR7_VoQAH9OUw_M/librt-0.15.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/BpDY7p3--6DOLXTH/hyper_task-0.33.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Ato556Bf50x8_Svu/aiohttp-3.14.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/GZIMvJ4lW_ODiDVQ/lib/python3.12/site-packages/trimesh-5.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FLmP2MPZDC16An4L/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/owHymZHZxMcjECxY/platformdirs-4.14.9.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FViCGm0HFqJ06gF_/lib/python3.11/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/WUF74DUAOa6cq1Wr/hyper_review-0.85.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Pn6bItMB2R922rLn/fixture-1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/YTkO2fFqo6j1uAWY/axe_cli-0.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wfiHkTy_64QQ1HX3/hyper_review-0.86.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/nAuSG0G2FVAqpB4y/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/pgzvSVaC-LYYCK1Q/lib/python3.13/site-packages/trimesh-5.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FViCGm0HFqJ06gF_/lib/python3.11/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/hM2YKfdwZZTaCnk8/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G1qU9VYY6ZTIDDsW/tgcrypto-1.2.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FViCGm0HFqJ06gF_/lib/python3.11/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/8GlomXHBNJZrnwsY/msgpack-1.2.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/a7vhmL3dIFJAtfXH/cadquery-2.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FViCGm0HFqJ06gF_/lib/python3.11/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/GZIMvJ4lW_ODiDVQ/lib/python3.12/site-packages/networkx-3.7.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iL2DcBC2tJwPNbR3/runtype-0.5.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FViCGm0HFqJ06gF_/lib/python3.11/site-packages/pytest-9.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/zzQFcMbKS9VTNKZ-/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/CoDUtbtQ8cV1YZlT/numpy-2.3.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iOuSFZASOE5flmyz/hyper_task-0.36.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/8XpvTlRUhmsOc__F/router_cli-0.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0_0D8e3wmy-jN2vi/hyper_rig-0.82.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0aZrFn06DxmWiVm-/platformdirs-4.10.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/5qC_fIp21eAMLXcT/hyper_computer-0.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/D7dVZNioZvDzd8IV/hyper_computer-0.6.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/MDJUBVkwtSjKemtQ/qrcode-8.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/LISxTyS9e-MZjujc/filelock-4.2.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/pgzvSVaC-LYYCK1Q/lib/python3.13/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/87NewpFSjqB8UECy/pytest-9.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/pgzvSVaC-LYYCK1Q/lib/python3.13/site-packages/scipy-1.18.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Rb2NAh1mqu4-qp2j/pyparsing-3.3.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/BsP-XCsvKeAY0hEQ/python_magic-0.4.27.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Rjlur3lzOZLE9VAO/axe_cli-0.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/oTG5UR_dbjuNnmcU/pyyaml-6.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/vI3ABvXzrCXK5X6u/hyper_dev-0.3.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/XYV1xbGkJxGQO-hq/multidict-6.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/_Yk1OmMU18b96YQN/anyio-4.15.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/kmRX6c69OyTvKzxG/lib/python3.13/site-packages/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/6ceWZwnWoXg_ee2J/lib/python3.13/site-packages/networkx-3.7.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/GZIMvJ4lW_ODiDVQ/lib/python3.12/site-packages/pillow-13.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Is18sI7wrM_xPatV/sniffio-1.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/kmRX6c69OyTvKzxG/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/6ceWZwnWoXg_ee2J/lib/python3.13/site-packages/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/6ceWZwnWoXg_ee2J/lib/python3.13/site-packages/lazy_loader-0.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/kmRX6c69OyTvKzxG/lib/python3.13/site-packages/iniconfig-2.3.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/weumEgdiw1DrSdGB/truststore-0.10.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/kmRX6c69OyTvKzxG/lib/python3.13/site-packages/pluggy-1.6.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/kmRX6c69OyTvKzxG/lib/python3.13/site-packages/pytest-9.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/kmRX6c69OyTvKzxG/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gx4NpnmkJ3uCzDq9/lib/python3.13/site-packages/html5lib-1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Td5kJjXFPwMb7dZ7/fonttools-4.69.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gx4NpnmkJ3uCzDq9/lib/python3.13/site-packages/ada_url-4.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gx4NpnmkJ3uCzDq9/lib/python3.13/site-packages/webencodings-0.6.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/VbJ0JrqVa6jCUUrm/ast_serialize-0.5.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/GZIMvJ4lW_ODiDVQ/lib/python3.12/site-packages/shapely-2.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/IdZhZMs-aRvaBj1t/scipy-1.17.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gx4NpnmkJ3uCzDq9/lib/python3.13/site-packages/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/60UQnJkIQeJW4S-x/ast_serialize-0.11.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/GZIMvJ4lW_ODiDVQ/lib/python3.12/site-packages/lxml-6.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gx4NpnmkJ3uCzDq9/lib/python3.13/site-packages/cffi-2.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gx4NpnmkJ3uCzDq9/lib/python3.13/site-packages/mdurl-0.1.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gx4NpnmkJ3uCzDq9/lib/python3.13/site-packages/markdown_it_py-4.3.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/pgzvSVaC-LYYCK1Q/lib/python3.13/site-packages/scipy/sparse/data.py
/home/ultra/.cache/uv/archive-v0/AJOW-bhFvyJ8GGrG/wheel-0.48.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gx4NpnmkJ3uCzDq9/lib/python3.13/site-packages/pycparser-3.12.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/qq2Rv-P3zFO6PfYd/hyper_harness-0.12.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0NVwfB2ZMliFoB7-/hyper_review-0.89.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gx4NpnmkJ3uCzDq9/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/GZIMvJ4lW_ODiDVQ/lib/python3.12/site-packages/scipy/sparse/data.py
/home/ultra/.cache/uv/archive-v0/GZIMvJ4lW_ODiDVQ/lib/python3.12/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/8hRhnDZiIS3JwNH3/filelock-4.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/GZIMvJ4lW_ODiDVQ/lib/python3.12/site-packages/scipy-1.18.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gx4NpnmkJ3uCzDq9/lib/python3.13/site-packages/attrs-26.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gx4NpnmkJ3uCzDq9/lib/python3.13/site-packages/jsonschema-4.26.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gx4NpnmkJ3uCzDq9/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gx4NpnmkJ3uCzDq9/lib/python3.13/site-packages/jsonschema_specifications-2025.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gx4NpnmkJ3uCzDq9/lib/python3.13/site-packages/pyyaml-6.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/KCHnMdIVfDLNh8FV/pydantic_core-2.46.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/qZLGwnl9G2PA1Ax3/hyper_review-0.77.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/_J3lC0GkgSSYv_ww/lib/python3.13/site-packages/trimesh-5.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/pWOAzwsHMvaitQ_s/mdit_py_plugins-0.6.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/_J3lC0GkgSSYv_ww/lib/python3.13/site-packages/networkx-3.7.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ABDNEUZds-oEf7WQ/hyper_review-0.89.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fk8jAseMuXAjrwtW/lib/python3.13/site-packages/ruff-0.15.18.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/I7ZugLps3H1V--cx/hyper_task-0.29.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/YL8LYHTQVhwzXRPi/frozenlist-1.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gx4NpnmkJ3uCzDq9/lib/python3.13/site-packages/referencing-0.37.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gx4NpnmkJ3uCzDq9/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/jta2cSFHGBGg9F-e/hyper_stt-0.5.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gx4NpnmkJ3uCzDq9/lib/python3.13/site-packages/six-1.17.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wjSNQmE5J5cxr5J9/lib/python3.14/site-packages/multidict-7.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/x1E72wNvBoY4dCo3/hyper_review-0.91.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/o6Zvc0X7Ln32Q999/pyyaml-6.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gx4NpnmkJ3uCzDq9/lib/python3.13/site-packages/tinycss2-1.5.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gx4NpnmkJ3uCzDq9/lib/python3.13/site-packages/srcset-0.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wjSNQmE5J5cxr5J9/lib/python3.14/site-packages/pytest-9.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wjSNQmE5J5cxr5J9/lib/python3.14/site-packages/pillow-12.3.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gx4NpnmkJ3uCzDq9/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/AvQ_cIw0Jm0kCfrw/lib/python3.14/site-packages/multidict-7.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/IdZhZMs-aRvaBj1t/scipy/sparse/data.py
/home/ultra/.cache/uv/archive-v0/gx4NpnmkJ3uCzDq9/lib/python3.13/site-packages/rpds_py-2026.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1dsulGpk4C_T1gsd/hyper_review-0.82.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wjSNQmE5J5cxr5J9/lib/python3.14/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wjSNQmE5J5cxr5J9/lib/python3.14/site-packages/frozenlist-1.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wjSNQmE5J5cxr5J9/lib/python3.14/site-packages/qrcode-8.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gx4NpnmkJ3uCzDq9/lib/python3.13/site-packages/mdit_py_plugins-0.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/AvQ_cIw0Jm0kCfrw/lib/python3.14/site-packages/pillow-12.3.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/WQIhrqtG47AWEiaC/hyper_review-0.84.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wjSNQmE5J5cxr5J9/lib/python3.14/site-packages/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gx4NpnmkJ3uCzDq9/lib/python3.13/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wjSNQmE5J5cxr5J9/lib/python3.14/site-packages/opencv_python_headless-5.1.0.95.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/p8_hF8JKIsiCuSk1/hyper_task-0.43.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/TdlySFVue4GGOxTK/lib/python3.13/site-packages/attrs-26.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/TdlySFVue4GGOxTK/lib/python3.13/site-packages/jsonschema-4.26.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/AvQ_cIw0Jm0kCfrw/lib/python3.14/site-packages/qrcode-8.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wjSNQmE5J5cxr5J9/lib/python3.14/site-packages/propcache-0.5.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/TdlySFVue4GGOxTK/lib/python3.13/site-packages/jsonschema_specifications-2025.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/AvQ_cIw0Jm0kCfrw/lib/python3.14/site-packages/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wjSNQmE5J5cxr5J9/lib/python3.14/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/TdlySFVue4GGOxTK/lib/python3.13/site-packages/pyyaml-6.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wjSNQmE5J5cxr5J9/lib/python3.14/site-packages/aiosignal-1.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/TdlySFVue4GGOxTK/lib/python3.13/site-packages/referencing-0.37.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/LRyNGECkTzin-qmu/multimethod-1.12.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wjSNQmE5J5cxr5J9/lib/python3.14/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/TdlySFVue4GGOxTK/lib/python3.13/site-packages/rpds_py-2026.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wjSNQmE5J5cxr5J9/lib/python3.14/site-packages/aiohttp-3.14.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/V8o7I2dnfqRkAxus/click-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/89IWV5tMyzJ9M7Ay/hyper_review-0.88.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wjSNQmE5J5cxr5J9/lib/python3.14/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wjSNQmE5J5cxr5J9/lib/python3.14/site-packages/attrs-26.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wjSNQmE5J5cxr5J9/lib/python3.14/site-packages/pytest_asyncio-1.5.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wjSNQmE5J5cxr5J9/lib/python3.14/site-packages/idna-3.20.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/HGEpCbnuX_VxJVml/lib/python3.13/site-packages/trimesh-5.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wjSNQmE5J5cxr5J9/lib/python3.14/site-packages/ruff-0.17.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wjSNQmE5J5cxr5J9/lib/python3.14/site-packages/yarl-1.25.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wjSNQmE5J5cxr5J9/lib/python3.14/site-packages/aiohappyeyeballs-2.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/e6hwXSaih5_yC81w/wcwidth-0.9.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wjSNQmE5J5cxr5J9/lib/python3.14/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/FV8SD5CT5U7m7w9W/propcache-0.5.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4Sb6jcun39WKXnO0/annotated_types-0.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/p6lZXyRuxjh8cdku/hyper_review-0.90.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/HGEpCbnuX_VxJVml/lib/python3.13/site-packages/networkx-3.7.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/HGEpCbnuX_VxJVml/lib/python3.13/site-packages/lazy_loader-0.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/b7gX_s5E1n8vSiQA/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/_J3lC0GkgSSYv_ww/lib/python3.13/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/_J3lC0GkgSSYv_ww/lib/python3.13/site-packages/scipy-1.18.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/nMoiMU5yWFPDrkJK/lib/python3.13/site-packages/trimesh-5.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/N17ZV3Jb_OKoGe_p/lib/python3.13/site-packages/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/N17ZV3Jb_OKoGe_p/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/N17ZV3Jb_OKoGe_p/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/N17ZV3Jb_OKoGe_p/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/N17ZV3Jb_OKoGe_p/lib/python3.13/site-packages/pyyaml-6.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/HGEpCbnuX_VxJVml/lib/python3.13/site-packages/imageio-2.38.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/N17ZV3Jb_OKoGe_p/lib/python3.13/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/N17ZV3Jb_OKoGe_p/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Oo0MME4mGwXj_PBb/trimesh-4.12.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/HGEpCbnuX_VxJVml/lib/python3.13/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/HGEpCbnuX_VxJVml/lib/python3.13/site-packages/pyyaml-6.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/AvQ_cIw0Jm0kCfrw/lib/python3.14/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/AvQ_cIw0Jm0kCfrw/lib/python3.14/site-packages/pytest_asyncio-1.5.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/HGEpCbnuX_VxJVml/lib/python3.13/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/HGEpCbnuX_VxJVml/lib/python3.13/site-packages/scipy-1.18.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/HGEpCbnuX_VxJVml/lib/python3.13/site-packages/scikit_image-0.26.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/HGEpCbnuX_VxJVml/lib/python3.13/site-packages/rtree-1.4.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/AvQ_cIw0Jm0kCfrw/lib/python3.14/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/_J3lC0GkgSSYv_ww/lib/python3.13/site-packages/scipy/sparse/data.py
/home/ultra/.cache/uv/archive-v0/AvQ_cIw0Jm0kCfrw/lib/python3.14/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/HGEpCbnuX_VxJVml/lib/python3.13/site-packages/tifffile-2026.11.26.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/dG4QLXogiyYHAxRp/referencing-0.37.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/AvQ_cIw0Jm0kCfrw/lib/python3.14/site-packages/attrs-26.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/AvQ_cIw0Jm0kCfrw/lib/python3.14/site-packages/idna-3.20.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/HGEpCbnuX_VxJVml/lib/python3.13/site-packages/manifold3d-3.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/AvQ_cIw0Jm0kCfrw/lib/python3.14/site-packages/yarl-1.25.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-9wDvp7HEmEH-1Kr/setuptools-84.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-9wDvp7HEmEH-1Kr/setuptools/_vendor/tomli-2.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-9wDvp7HEmEH-1Kr/setuptools/_vendor/platformdirs-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/HGEpCbnuX_VxJVml/lib/python3.13/site-packages/pillow-13.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-9wDvp7HEmEH-1Kr/setuptools/_vendor/importlib_metadata-8.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-9wDvp7HEmEH-1Kr/setuptools/_vendor/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-9wDvp7HEmEH-1Kr/setuptools/_vendor/autocommand-2.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QZfp-GEyubxG7gnw/hyper_review-0.89.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-9wDvp7HEmEH-1Kr/setuptools/_vendor/more_itertools-10.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/pLuqW-P7DYy35WRT/hyper_review-0.78.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxSS2ocnEtxdRKU_/router_cli-0.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/skaf2bIb8bXbWe-p/hyper_review-0.89.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4w85ycHejFkwz130/networkx-3.7.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/bVIQd2npvjCkxv26/lazy_loader-0.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/cTDWGmbH9220AKwd/hyper_review-0.84.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-9wDvp7HEmEH-1Kr/setuptools/_vendor/backports.tarfile-1.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-9wDvp7HEmEH-1Kr/setuptools/_vendor/wheel-0.46.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/070OpNQE9RyNxh97/platformdirs-4.13.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fsxr4rurEZpK1CUS/lib/python3.13/site-packages/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gb-s_Rqgis5QKiJ6/hyper_review-0.81.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fsxr4rurEZpK1CUS/lib/python3.13/site-packages/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-9wDvp7HEmEH-1Kr/setuptools/_vendor/jaraco_context-6.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-9wDvp7HEmEH-1Kr/setuptools/_vendor/jaraco_functools-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-9wDvp7HEmEH-1Kr/setuptools/_vendor/jaraco.text-4.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-9wDvp7HEmEH-1Kr/setuptools/_vendor/zipp-3.23.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/HpG1W88lZo-TlJyK/pytest-9.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/AvQ_cIw0Jm0kCfrw/lib/python3.14/site-packages/aiohappyeyeballs-2.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/emkCb9sIVCuwSqNF/ruff-0.17.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fsxr4rurEZpK1CUS/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/OGo2wpbwAVGUlTCs/lib/python3.13/site-packages/trimesh-5.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/_LKaSixS9sJwOG9O/matplotlib-3.10.8.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/OGo2wpbwAVGUlTCs/lib/python3.13/site-packages/networkx-3.7.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/AvQ_cIw0Jm0kCfrw/lib/python3.14/site-packages/frozenlist-1.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/r7BzKb_qafFhqL1M/axe_lite_ctl-0.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/6ceWZwnWoXg_ee2J/lib/python3.13/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/mTHbIMhmaZZU1LLr/poetry_core-2.5.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/6ceWZwnWoXg_ee2J/lib/python3.13/site-packages/scipy-1.18.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/HGEpCbnuX_VxJVml/lib/python3.13/site-packages/shapely-2.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/6ceWZwnWoXg_ee2J/lib/python3.13/site-packages/scikit_image-0.26.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/AvQ_cIw0Jm0kCfrw/lib/python3.14/site-packages/aiosignal-1.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/6ceWZwnWoXg_ee2J/lib/python3.13/site-packages/rtree-1.4.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/YwNVplv_iNuzqrEp/pyyaml-6.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/AvQ_cIw0Jm0kCfrw/lib/python3.14/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/l_Hl0np7m3cZ6Sqp/hyper_rig-0.85.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/crVJrvPKkzNrGcV5/cffi-2.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/_na0SFVm5QedyiAU/lxml-6.1.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/eqSYBjBuY6YglSDm/lib/python3.13/site-packages/fonttools-4.69.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/dw2K2yLHOcztURXb/multidict-7.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FPpwE09RfdrDcyXv/typing_extensions-4.16.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/AvQ_cIw0Jm0kCfrw/lib/python3.14/site-packages/aiohttp-3.14.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fsxr4rurEZpK1CUS/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/AvQ_cIw0Jm0kCfrw/lib/python3.14/site-packages/pytest-9.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/HGEpCbnuX_VxJVml/lib/python3.13/site-packages/scipy/sparse/data.py
/home/ultra/.cache/uv/archive-v0/CAdTaS9FpBdf6mI5/requirements_parser-0.13.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9k5lkk6N56Ph36K/lib/python3.13/site-packages/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fsxr4rurEZpK1CUS/lib/python3.13/site-packages/pillow-13.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/nMoiMU5yWFPDrkJK/lib/python3.13/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/CrK2zHhHHksEHM5s/jinja2-3.1.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/TkyQN3YYJkC-K6mq/python_dateutil-4.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fsxr4rurEZpK1CUS/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fsxr4rurEZpK1CUS/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/AvQ_cIw0Jm0kCfrw/lib/python3.14/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/OGo2wpbwAVGUlTCs/lib/python3.13/site-packages/opencv_python_headless-5.1.0.95.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/AvQ_cIw0Jm0kCfrw/lib/python3.14/site-packages/opencv_python_headless-5.1.0.95.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/AvQ_cIw0Jm0kCfrw/lib/python3.14/site-packages/propcache-0.5.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/OGo2wpbwAVGUlTCs/lib/python3.13/site-packages/pillow-13.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/5Uy2N3JNxcSsKJrI/lib/python3.13/site-packages/qrcode-8.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/5Uy2N3JNxcSsKJrI/lib/python3.13/site-packages/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/LjqpB8c8Bkp11nwr/trimesh-5.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Et3_kDJuYECn0WS9/trame_server-4.1.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/3kfjN7QoKPgEDEAs/hyper_review-0.89.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/niUuGeqkbYXz-sEe/agenttools_pr_metadata-0.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/5Uy2N3JNxcSsKJrI/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/ICVrznHJTH3VEsFB/pillow-13.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/nMoiMU5yWFPDrkJK/lib/python3.13/site-packages/usd_core-26.11.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/OGo2wpbwAVGUlTCs/lib/python3.13/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/OGo2wpbwAVGUlTCs/lib/python3.13/site-packages/scipy-1.18.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9k5lkk6N56Ph36K/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/6ceWZwnWoXg_ee2J/lib/python3.13/site-packages/trimesh-5.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ySdzRkZ4ulpn5O4v/onnxruntime-1.31.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9k5lkk6N56Ph36K/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/6ceWZwnWoXg_ee2J/lib/python3.13/site-packages/manifold3d-3.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9k5lkk6N56Ph36K/lib/python3.13/site-packages/greenlet-3.5.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/l8-gD087iCO2AIYj/nodeenv-1.11.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9k5lkk6N56Ph36K/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/RlIWMUmHgRMMcZnv/hyper_rig-0.81.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ycLIj9o3aOmUt5mb/librt-0.11.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9k5lkk6N56Ph36K/lib/python3.13/site-packages/pyee-14.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/5Uy2N3JNxcSsKJrI/lib/python3.13/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9k5lkk6N56Ph36K/lib/python3.13/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/23nwsmIM2itahdeB/manifold3d-3.5.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/5Uy2N3JNxcSsKJrI/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9k5lkk6N56Ph36K/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9k5lkk6N56Ph36K/lib/python3.13/site-packages/playwright-1.64.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wfPxFqKtR-Vpw0Ju/mypy_extensions-1.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/TwWFS1O_swCeNdLS/lxml-6.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Fqt_snG4rlOECh7a/tzdata-2026.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/5Uy2N3JNxcSsKJrI/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/v9k5lkk6N56Ph36K/lib/python3.13/site-packages/typing_extensions-4.16.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/5Uy2N3JNxcSsKJrI/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/OGo2wpbwAVGUlTCs/lib/python3.13/site-packages/scipy/sparse/data.py
/home/ultra/.cache/uv/archive-v0/nRchCgGmz8JMWQXZ/cssselect2-0.10.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/318bdkMxc1tz2P9_/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/4FKyYL272AOX5Fef/lib/python3.12/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/6ceWZwnWoXg_ee2J/lib/python3.13/site-packages/imageio-2.38.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/318bdkMxc1tz2P9_/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/XneFKEMhA2ITk4Iq/lib/python3.13/site-packages/pyproject_hooks-1.3.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/6ceWZwnWoXg_ee2J/lib/python3.13/site-packages/tifffile-2026.11.16.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/XneFKEMhA2ITk4Iq/lib/python3.13/site-packages/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/XneFKEMhA2ITk4Iq/lib/python3.13/site-packages/setuptools-84.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4FKyYL272AOX5Fef/lib/python3.12/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/H7Wx5EU4b8l-o4Zk/pathspec-1.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gC6SnwmT4Z397zKg/casadi-3.8.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4FKyYL272AOX5Fef/lib/python3.12/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4FKyYL272AOX5Fef/lib/python3.12/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/librt-0.17.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/XneFKEMhA2ITk4Iq/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/Nuouw0At1gyOYrut/hyper_review-0.88.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/typing_extensions-4.16.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4FKyYL272AOX5Fef/lib/python3.12/site-packages/pytest-9.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/setuptools/_vendor/tomli-2.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4FKyYL272AOX5Fef/lib/python3.12/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/bb2QldvKtuFUwHMX/certifi-2026.10.23.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/setuptools/_vendor/platformdirs-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/setuptools/_vendor/importlib_metadata-8.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/XneFKEMhA2ITk4Iq/lib/python3.13/site-packages/wheel-0.48.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/EiTChYZePio2TUGJ/cadquery_ocp-7.9.3.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0I3Xp1ZenWj9Lmm7/hyper_rig-0.84.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/setuptools/_vendor/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/setuptools/_vendor/autocommand-2.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/setuptools/_vendor/more_itertools-10.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/rpds_py-2026.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/mypy_extensions-1.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/setuptools/_vendor/backports.tarfile-1.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/setuptools/_vendor/wheel-0.46.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/mypy/test/data.py
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/setuptools/_vendor/jaraco_context-6.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/mypy-2.4.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/XneFKEMhA2ITk4Iq/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/xcqWi78ShBxdllvv/hyper_rig-0.84.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/setuptools/_vendor/jaraco_functools-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/setuptools/_vendor/jaraco.text-4.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/setuptools/_vendor/zipp-3.23.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/hgnUvOh6713uEB-o/click-8.5.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/XneFKEMhA2ITk4Iq/lib/python3.13/site-packages/pyyaml-6.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/XneFKEMhA2ITk4Iq/lib/python3.13/site-packages/pytest-9.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/oj_WoEK4qjCDsZRp/ntgcalls-2.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/pyyaml-6.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/wu026bS8Spvo3UNP/numpy-2.4.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/nZqKbS7SQiP1607k/pyyaml-6.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/XneFKEMhA2ITk4Iq/lib/python3.13/site-packages/setuptools/_vendor/tomli-2.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/SoAfs5NefVQx9ZbT/lib/python3.13/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/cw-ePvBnAHlpNiEL/colorama-0.4.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/XneFKEMhA2ITk4Iq/lib/python3.13/site-packages/setuptools/_vendor/platformdirs-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/XneFKEMhA2ITk4Iq/lib/python3.13/site-packages/setuptools/_vendor/importlib_metadata-8.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/SoAfs5NefVQx9ZbT/lib/python3.13/site-packages/scipy-1.18.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/9mOI_RMjUCS82s-v/hyper_review-0.88.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/pyproject_hooks-1.3.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/XneFKEMhA2ITk4Iq/lib/python3.13/site-packages/setuptools/_vendor/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/XneFKEMhA2ITk4Iq/lib/python3.13/site-packages/setuptools/_vendor/autocommand-2.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/XneFKEMhA2ITk4Iq/lib/python3.13/site-packages/setuptools/_vendor/more_itertools-10.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-kHkH918N3BCCkDZ/aiohttp-3.14.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sN5bT8fETvYQpAQO/ada_url-4.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/SoAfs5NefVQx9ZbT/lib/python3.13/site-packages/pillow-13.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/setuptools-84.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/build-1.6.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/l9NZVwq5oet4KSQ6/pymediainfo_pyrofork-6.0.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/XneFKEMhA2ITk4Iq/lib/python3.13/site-packages/setuptools/_vendor/backports.tarfile-1.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/ast_serialize-0.13.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/XneFKEMhA2ITk4Iq/lib/python3.13/site-packages/setuptools/_vendor/wheel-0.46.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/AA424CiTebkDowbj/trame_common-1.3.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/XneFKEMhA2ITk4Iq/lib/python3.13/site-packages/setuptools/_vendor/jaraco_context-6.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/R03U_q4yGgvGjgI3/pytest_cov-7.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/XneFKEMhA2ITk4Iq/lib/python3.13/site-packages/setuptools/_vendor/jaraco_functools-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/pathspec-1.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/XneFKEMhA2ITk4Iq/lib/python3.13/site-packages/setuptools/_vendor/jaraco.text-4.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Fl2eJViB8oIDK2ch/cadquery_ocp-7.9.3.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/XneFKEMhA2ITk4Iq/lib/python3.13/site-packages/setuptools/_vendor/zipp-3.23.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/XneFKEMhA2ITk4Iq/lib/python3.13/site-packages/build-1.6.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/XneFKEMhA2ITk4Iq/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/RqZiIznQ3dTYCh7F/hyper_review-0.88.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/XneFKEMhA2ITk4Iq/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ri0VtkN7wgmoEHoa/lib/python3.12/site-packages/trimesh-5.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ri0VtkN7wgmoEHoa/lib/python3.12/site-packages/kiwisolver-1.5.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/attrs-26.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ri0VtkN7wgmoEHoa/lib/python3.12/site-packages/pyparsing-3.3.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/wheel-0.48.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/jsonschema-4.26.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ri0VtkN7wgmoEHoa/lib/python3.12/site-packages/tzdata-2026.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ri0VtkN7wgmoEHoa/lib/python3.12/site-packages/networkx-3.7.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FhnMApjuk10roCNi/hyper_computer-0.6.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/see6-QfOhqJgWnpX/matplotlib-3.11.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/KeruZdnAhqBEMB3B/deprecation-2.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/jsonschema_specifications-2025.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/JrCpe_mY0yZtjzNT/opencv_python_headless-4.13.0.92.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-SMiNTRzzLKN8QgS/lib/python3.13/site-packages/referencing-0.37.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/6ceWZwnWoXg_ee2J/lib/python3.13/site-packages/pyyaml-6.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0G5IogOBU0KFnEr-/shapely-2.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/SoAfs5NefVQx9ZbT/lib/python3.13/site-packages/scipy/sparse/data.py
/home/ultra/.cache/uv/archive-v0/6ceWZwnWoXg_ee2J/lib/python3.13/site-packages/pillow-13.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0U1c47GZ-NCgYVFi/pyyaml-6.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/blXrDIA89eOyXyiS/imageio-2.38.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ioybMbPOIXnINxT4/hyper_review-0.84.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/agRuXWgyCb26MoCq/yarl-1.25.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0wz1sFHAoZtFbJM5/tifffile-2026.11.16.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/5m1AXa_4VMn3MZ3c/pytest_xdist-3.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ZEBlWoqwI1HVRLPY/hyper_rig-0.82.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/bHvtle21G7ymCGjW/hyper_review-0.89.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/VvfqoXSw9EF4TaSi/jsonschema-4.26.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/WDOrGCb0KGnlxGzk/nodeenv-1.12.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/L5eVDHmbnoZCR76b/trame_client-4.1.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fX1MDPDcqcZkb819/hyper_review-0.88.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/M0saX71jydKEd6oZ/hyper_review-0.87.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Frd77pqTmhwEdBE4/hyper_review-0.79.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/yxhPsdca8eGgeGgn/lib/python3.13/site-packages/trimesh-5.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/f716z1XZUBNtp4wK/hf_xet-1.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/TznxCnIux4ULy8IH/hyper_review-0.78.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/yxhPsdca8eGgeGgn/lib/python3.13/site-packages/networkx-3.7.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/NFoB9SHRsoLSj4kB/kiwisolver-1.5.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0oCshAjuh_9YnGKr/numba-0.68.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/yuV0yHNDUEpVrUWV/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/ri0VtkN7wgmoEHoa/lib/python3.12/site-packages/matplotlib-3.11.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/yxhPsdca8eGgeGgn/lib/python3.13/site-packages/shapely-2.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4K1HJJs0oABYIwY0/cryptography-50.0.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/yuV0yHNDUEpVrUWV/pygments-2.20.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/yxhPsdca8eGgeGgn/lib/python3.13/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4Jcyw3e1TvJLghn0/hyper_review-0.91.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/yxhPsdca8eGgeGgn/lib/python3.13/site-packages/scipy-1.18.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/dZ9rZMPVf1nfLL1r/build-1.6.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/yxhPsdca8eGgeGgn/lib/python3.13/site-packages/opencv_python_headless-5.1.0.95.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/yxhPsdca8eGgeGgn/lib/python3.13/site-packages/pillow-13.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ri0VtkN7wgmoEHoa/lib/python3.12/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/yxhPsdca8eGgeGgn/lib/python3.13/site-packages/mapbox_earcut-2.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ri0VtkN7wgmoEHoa/lib/python3.12/site-packages/contourpy-1.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ri0VtkN7wgmoEHoa/lib/python3.12/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ri0VtkN7wgmoEHoa/lib/python3.12/site-packages/cycler-0.12.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ri0VtkN7wgmoEHoa/lib/python3.12/site-packages/fonttools-4.69.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/mypy/test/data.py
/home/ultra/.cache/uv/archive-v0/6ceWZwnWoXg_ee2J/lib/python3.13/site-packages/scipy/sparse/data.py
/home/ultra/.cache/uv/archive-v0/hmU4lbONBk8yPamS/lib/python3.13/site-packages/scipy-1.18.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/hmU4lbONBk8yPamS/lib/python3.13/site-packages/pillow_heif-1.9.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/hmU4lbONBk8yPamS/lib/python3.13/site-packages/opencv_python_headless-5.1.0.95.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/GUxMZXICGpVqwYhW/numpy-2.5.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iUV6MbuOiQVY-ewt/hyper_review-0.87.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/hmU4lbONBk8yPamS/lib/python3.13/site-packages/pillow-13.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/53SC1PEp0vZqP5nw/nlopt-2.11.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ToIkQkA6MnW45S-Q/rpds_py-2026.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4eS09KlV8OrQNhA-/path-17.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/4WJpwOGJHcUyurz2/vtk-9.6.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/yxhPsdca8eGgeGgn/lib/python3.13/site-packages/scipy/sparse/data.py
/home/ultra/.cache/uv/archive-v0/AgsjEJYcyRGwG5pk/iniconfig-2.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/obkJLvid9jrobrG0/pyproject_hooks-1.3.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aBKYeg-dteeCScby/pyyaml-6.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/RHX9d0IE08aPXhVe/types_requests-2.33.0.20261006.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/nKl-abSC19LE0tAS/ruff-0.16.8.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/DVvTbx7RFT12R9dQ/hyper_computer-0.6.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/lYH6pNY2dfSxR8sa/hyper_review-0.89.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/pyproject_hooks-1.3.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ifBSYpEKynO1df5J/certifi-2026.10.19.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/jfCHWaTqwOhMgi2A/lib/python3.13/site-packages/ada_url-4.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/setuptools-84.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/9-oeFuSnGPutTzRf/lib/python3.12/site-packages/trimesh-5.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/vCHszy-rcfZoqVqM/tqdm-4.70.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/ast_serialize-0.13.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/jfCHWaTqwOhMgi2A/lib/python3.13/site-packages/cffi-2.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/hmU4lbONBk8yPamS/lib/python3.13/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/9-oeFuSnGPutTzRf/lib/python3.12/site-packages/networkx-3.7.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/pathspec-1.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/jfCHWaTqwOhMgi2A/lib/python3.13/site-packages/rpds_py-2026.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/F2TB5A8C0nja5Oit/jeepney-0.9.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/hmU4lbONBk8yPamS/lib/python3.13/site-packages/scipy/sparse/data.py
/home/ultra/.cache/uv/archive-v0/jfCHWaTqwOhMgi2A/lib/python3.13/site-packages/attrs-26.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/jfCHWaTqwOhMgi2A/lib/python3.13/site-packages/pycparser-3.12.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/jfCHWaTqwOhMgi2A/lib/python3.13/site-packages/jsonschema-4.26.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/jfCHWaTqwOhMgi2A/lib/python3.13/site-packages/jsonschema_specifications-2025.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/isdqXsrSt4pYJmw6/linkify_it_py-2.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/jfCHWaTqwOhMgi2A/lib/python3.13/site-packages/pyyaml-6.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Taf3jHxlNAd3DqFm/hyper_review-0.88.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/setuptools/_vendor/tomli-2.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0ii19Ao3H771migf/lib/python3.13/site-packages/trimesh-5.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/jfCHWaTqwOhMgi2A/lib/python3.13/site-packages/referencing-0.37.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/lSbeieors7U7e2-E/pyyaml-6.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0ii19Ao3H771migf/lib/python3.13/site-packages/kiwisolver-1.5.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/setuptools/_vendor/platformdirs-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/librt-0.17.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/mypy_extensions-1.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0ii19Ao3H771migf/lib/python3.13/site-packages/pyparsing-3.3.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/setuptools/_vendor/importlib_metadata-8.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/typing_extensions-4.16.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/yiAgXXoccRat6F2l/exceptiongroup-1.3.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/setuptools/_vendor/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/setuptools/_vendor/autocommand-2.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/setuptools/_vendor/more_itertools-10.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/n0iKAY7BTp4M2oiZ/websocket_client-1.9.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/setuptools/_vendor/backports.tarfile-1.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/bdupd9VK3yuZxQ_k/hyper_review-0.83.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/rpds_py-2026.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/setuptools/_vendor/wheel-0.46.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/A4Q769YHy7DfaXap/tg_call_lib-0.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/5tAdoirDJwR2BGcS/more_itertools-11.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/wheel-0.48.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/mypy-2.4.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/M6IgrcIZ7Jl_qjZk/mypy/test/data.py
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/jsonschema-4.26.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/setuptools/_vendor/jaraco_context-6.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/lo9wpmT271IEZSGz/hyper_review-0.83.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ri0VtkN7wgmoEHoa/lib/python3.12/site-packages/contourpy/util/data.py
/home/ultra/.cache/uv/archive-v0/ri0VtkN7wgmoEHoa/lib/python3.12/site-packages/python_dateutil-4.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/setuptools/_vendor/jaraco_functools-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0ii19Ao3H771migf/lib/python3.13/site-packages/tzdata-2026.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/attrs-26.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/setuptools/_vendor/jaraco.text-4.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ri0VtkN7wgmoEHoa/lib/python3.12/site-packages/pillow-13.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fql_769-rbsxa1B2/lib/python3.13/site-packages/trimesh-5.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/VCUiPmUAqmH40FCa/pillow-12.3.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0ii19Ao3H771migf/lib/python3.13/site-packages/ezdxf-1.4.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/setuptools/_vendor/zipp-3.23.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0ii19Ao3H771migf/lib/python3.13/site-packages/networkx-3.7.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fql_769-rbsxa1B2/lib/python3.13/site-packages/networkx-3.7.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/referencing-0.37.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0ii19Ao3H771migf/lib/python3.13/site-packages/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gPk-5yp9LjsYlTr3/yarl-1.25.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/9-oeFuSnGPutTzRf/lib/python3.12/site-packages/pyyaml-6.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/jsonschema_specifications-2025.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/huwyroyJ7JThr_fy/webencodings-0.6.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/7ce2NWjwHqI9SJF6/ast_serialize-0.13.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/pyyaml-6.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/TtDTA42TWkAQFttc/websockets-17.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Dm7qwpUdPnMeja9x/trame_vuetify-3.3.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/_d2PMnZBRF4wD1Ex/lib/python3.13/site-packages/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/build-1.6.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/_d2PMnZBRF4wD1Ex/lib/python3.13/site-packages/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/RjPOUuG_t-2qFM-M/lib/python3.12/site-packages/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UB1tzsXKHm5Wadtn/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/WjFm5sLj0KSL1s1-/hyper_review-0.77.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/_d2PMnZBRF4wD1Ex/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/RjPOUuG_t-2qFM-M/lib/python3.12/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/XEbp1KmPs65gO6KI/hyper_task-0.41.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/64baZhbSp5kvd_21/hyper_computer-0.6.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/qINhu-CRsvBdnDpj/agenttools_visual_evidence-0.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/RjPOUuG_t-2qFM-M/lib/python3.12/site-packages/pyyaml-6.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/RjPOUuG_t-2qFM-M/lib/python3.12/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/RjPOUuG_t-2qFM-M/lib/python3.12/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/RjPOUuG_t-2qFM-M/lib/python3.12/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/RjPOUuG_t-2qFM-M/lib/python3.12/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/M6IgrcIZ7Jl_qjZk/mypy-2.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/_d2PMnZBRF4wD1Ex/lib/python3.13/site-packages/execnet-2.1.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/_d2PMnZBRF4wD1Ex/lib/python3.13/site-packages/pytest_xdist-3.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/_d2PMnZBRF4wD1Ex/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/EjUddrckRfbc2eUY/fonttools-4.68.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/sTRCVxeYIZ9_w3YC/vtk-9.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/m4MRTENGnHpugZyU/lib/python3.13/site-packages/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/m4MRTENGnHpugZyU/lib/python3.13/site-packages/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/_d2PMnZBRF4wD1Ex/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/m4MRTENGnHpugZyU/lib/python3.13/site-packages/jsonschema-4.26.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/_d2PMnZBRF4wD1Ex/lib/python3.13/site-packages/pillow-13.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/m4MRTENGnHpugZyU/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/_d2PMnZBRF4wD1Ex/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-tX7C4MnuHc6swKO/pyte-0.8.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/m4MRTENGnHpugZyU/lib/python3.13/site-packages/pyyaml-6.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/9-oeFuSnGPutTzRf/lib/python3.12/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/9-oeFuSnGPutTzRf/lib/python3.12/site-packages/scipy-1.18.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/6ceWZwnWoXg_ee2J/lib/python3.13/site-packages/shapely-2.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/m4MRTENGnHpugZyU/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/uqWOblVBUcSY_5Y1/hyper_review-0.88.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/m4MRTENGnHpugZyU/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/m4MRTENGnHpugZyU/lib/python3.13/site-packages/jsonschema_specifications-2025.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/m4MRTENGnHpugZyU/lib/python3.13/site-packages/referencing-0.37.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/J8fql46CglulErae/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ZeFZLme9DIwnfVtG/hyper_computer-0.6.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/m4MRTENGnHpugZyU/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/c8PhUmRJi1UmCtLN/trio-0.34.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/W5AXcPSnttxxaRTP/websockets-17.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/m4MRTENGnHpugZyU/lib/python3.13/site-packages/rpds_py-2026.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/C45g-Wgh2ZDBbnfh/hyper_review-0.90.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/m4MRTENGnHpugZyU/lib/python3.13/site-packages/attrs-26.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/IiWrf6B4Ehgi2ItW/frozenlist-1.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/FTy8Z_B-7bHOaTOO/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G7bqAhwLnMyYHd_S/lib/python3.10/site-packages/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/_U0FmH_dju4yk1o7/lib/python3.10/site-packages/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/CD_HevSON0MKEoQl/llvmlite-0.50.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G7bqAhwLnMyYHd_S/lib/python3.10/site-packages/setuptools-84.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G9ygq6TdgI1zT_wh/lib/python3.13/site-packages/trimesh-5.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/9-oeFuSnGPutTzRf/lib/python3.12/site-packages/lxml-6.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/9-oeFuSnGPutTzRf/lib/python3.12/site-packages/pillow-13.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/YmWIr9BivOODKbze/hyper_review-0.82.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fql_769-rbsxa1B2/lib/python3.13/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G7bqAhwLnMyYHd_S/lib/python3.10/site-packages/setuptools/_vendor/tomli-2.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G7bqAhwLnMyYHd_S/lib/python3.10/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/G7bqAhwLnMyYHd_S/lib/python3.10/site-packages/setuptools/_vendor/platformdirs-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Ul0IuDMAJz_IzcoQ/lib/python3.13/site-packages/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/_U0FmH_dju4yk1o7/lib/python3.10/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/G7bqAhwLnMyYHd_S/lib/python3.10/site-packages/setuptools/_vendor/importlib_metadata-8.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G7bqAhwLnMyYHd_S/lib/python3.10/site-packages/setuptools/_vendor/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G7bqAhwLnMyYHd_S/lib/python3.10/site-packages/wheel-0.48.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G7bqAhwLnMyYHd_S/lib/python3.10/site-packages/setuptools/_vendor/autocommand-2.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G9ygq6TdgI1zT_wh/lib/python3.13/site-packages/networkx-3.7.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G7bqAhwLnMyYHd_S/lib/python3.10/site-packages/setuptools/_vendor/more_itertools-10.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/D5VEqeDEjjkU61kN/onnxruntime-1.31.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G7bqAhwLnMyYHd_S/lib/python3.10/site-packages/setuptools/_vendor/backports.tarfile-1.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G7bqAhwLnMyYHd_S/lib/python3.10/site-packages/typing_extensions-4.16.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G7bqAhwLnMyYHd_S/lib/python3.10/site-packages/setuptools/_vendor/wheel-0.46.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G7bqAhwLnMyYHd_S/lib/python3.10/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Ul0IuDMAJz_IzcoQ/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/G7bqAhwLnMyYHd_S/lib/python3.10/site-packages/tomli-2.5.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Ul0IuDMAJz_IzcoQ/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/_U0FmH_dju4yk1o7/lib/python3.10/site-packages/exceptiongroup-1.3.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G7bqAhwLnMyYHd_S/lib/python3.10/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/_U0FmH_dju4yk1o7/lib/python3.10/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G7bqAhwLnMyYHd_S/lib/python3.10/site-packages/setuptools/_vendor/jaraco_context-6.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/_U0FmH_dju4yk1o7/lib/python3.10/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/_U0FmH_dju4yk1o7/lib/python3.10/site-packages/typing_extensions-4.16.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/GgT-hGvkARd-Ayki/contourpy-1.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G7bqAhwLnMyYHd_S/lib/python3.10/site-packages/setuptools/_vendor/jaraco_functools-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/_U0FmH_dju4yk1o7/lib/python3.10/site-packages/tomli-2.5.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/_U0FmH_dju4yk1o7/lib/python3.10/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G7bqAhwLnMyYHd_S/lib/python3.10/site-packages/setuptools/_vendor/jaraco.text-4.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/GgT-hGvkARd-Ayki/contourpy/util/data.py
/home/ultra/.cache/uv/archive-v0/_U0FmH_dju4yk1o7/lib/python3.10/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G7bqAhwLnMyYHd_S/lib/python3.10/site-packages/setuptools/_vendor/zipp-3.23.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/L5bPlKsEE6NErPH-/lib/python3.13/site-packages/pillow-13.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G9ygq6TdgI1zT_wh/lib/python3.13/site-packages/scipy-1.18.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G9ygq6TdgI1zT_wh/lib/python3.13/site-packages/manifold3d-3.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Ul0IuDMAJz_IzcoQ/lib/python3.13/site-packages/attrs-26.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0ii19Ao3H771migf/lib/python3.13/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G9ygq6TdgI1zT_wh/lib/python3.13/site-packages/mapbox_earcut-2.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0ii19Ao3H771migf/lib/python3.13/site-packages/scipy-1.18.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G9ygq6TdgI1zT_wh/lib/python3.13/site-packages/rtree-1.4.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Ul0IuDMAJz_IzcoQ/lib/python3.13/site-packages/jsonschema-4.26.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/vFE-wy9hAf0GOsNk/hyper_review-0.91.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0ii19Ao3H771migf/lib/python3.13/site-packages/rtree-1.4.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QOybhd-2ZYCVi-pW/lib/python3.13/site-packages/mypy/test/data.py
/home/ultra/.cache/uv/archive-v0/hiV2HSh33O_ApJay/rich-15.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/3UUy1Mum0YZ7wCh1/propcache-0.4.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/SB7MR7VRZbJ9FyPX/hyper_review-0.88.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/LbSyzf4zWMD0p2pJ/hyper_harness-0.12.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/NQ8UGmjjlNiexGYw/html5lib-1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G7bqAhwLnMyYHd_S/lib/python3.10/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G7bqAhwLnMyYHd_S/lib/python3.10/site-packages/exceptiongroup-1.3.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Ul0IuDMAJz_IzcoQ/lib/python3.13/site-packages/jsonschema_specifications-2025.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G7bqAhwLnMyYHd_S/lib/python3.10/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Ul0IuDMAJz_IzcoQ/lib/python3.13/site-packages/pyyaml-6.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/IBBeVqkCnimaOtup/hyper_review-0.88.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Ul0IuDMAJz_IzcoQ/lib/python3.13/site-packages/referencing-0.37.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/CnOidOVMUUxrq6Bx/axe_cli-0.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Ul0IuDMAJz_IzcoQ/lib/python3.13/site-packages/rpds_py-2026.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Ul0IuDMAJz_IzcoQ/lib/python3.13/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Frbz8rQDsrsGbVzA/lib/python3.13/site-packages/bsdiff4-1.4.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/J5bL3s5cAkTwAE0v/lib/python3.13/site-packages/trimesh-5.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/OpQX5inHy0USKdin/scipy-1.18.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Ul0IuDMAJz_IzcoQ/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/-FFny3ALYRYP5Dp0/ruff-0.17.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/OepxAePAMpKneFFQ/mdurl-0.1.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Ul0IuDMAJz_IzcoQ/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/J5bL3s5cAkTwAE0v/lib/python3.13/site-packages/networkx-3.7.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G9ygq6TdgI1zT_wh/lib/python3.13/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/9-oeFuSnGPutTzRf/lib/python3.12/site-packages/scipy/sparse/data.py
/home/ultra/.cache/uv/archive-v0/WGidEFfFNKGtZuBb/hyper_review-0.84.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/SoI-uUO7-AMG3e1Q/radon-6.0.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iHFufivZgOORDmFz/lib/python3.13/site-packages/pyyaml-6.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/dbYkEfEDT7S3kOB-/textual-8.2.8.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/XZEvxWDuAO23pP8V/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/SjMT7yMM_mCcBwC0/manifold3d-3.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G9ygq6TdgI1zT_wh/lib/python3.13/site-packages/opencv_python_headless-5.1.0.95.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/dbYkEfEDT7S3kOB-/textual/demo/data.py
/home/ultra/.cache/uv/archive-v0/G9ygq6TdgI1zT_wh/lib/python3.13/site-packages/pillow-13.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/M2RVAxERfxBJjuBS/yarl-1.25.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/yQuPn78VJynCcF0a/hyper_review-0.84.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/u3Oc1kumvabJaOrA/trimesh-5.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/7eatDR3-ZXKf8XrK/hyper_review-0.91.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0ii19Ao3H771migf/lib/python3.13/site-packages/fonttools-4.68.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0ii19Ao3H771migf/lib/python3.13/site-packages/typing_extensions-4.16.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/3zf6wcAwrIKWmtA4/hyper_qa-0.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0ii19Ao3H771migf/lib/python3.13/site-packages/matplotlib-3.11.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/JLwpggmBwA5W1EjN/hyper_review-0.88.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/zyDbvMqwbCQ8abNr/pytest_asyncio-1.5.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/OpQX5inHy0USKdin/scipy/sparse/data.py
/home/ultra/.cache/uv/archive-v0/orHqiaZkqpb1xy_v/certifi-2026.11.20.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QFKdWrktXos0HDkn/lib/python3.13/site-packages/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/KNY2jAaieTfgj-6c/mypy/test/data.py
/home/ultra/.cache/uv/archive-v0/QFKdWrktXos0HDkn/lib/python3.13/site-packages/setuptools-84.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aEald1wgZXnjhD8d/hyper_rig-0.93.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QFKdWrktXos0HDkn/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/GchhyqkT0B2n2yrd/greenlet-3.5.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/cLE2O440mpa-smQn/tg_cli-1.79.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/9-oeFuSnGPutTzRf/lib/python3.12/site-packages/shapely-2.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QFKdWrktXos0HDkn/lib/python3.13/site-packages/attrs-26.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ehcoWKsRfKUuvnn-/nlopt-2.11.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QFKdWrktXos0HDkn/lib/python3.13/site-packages/jsonschema-4.26.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0ii19Ao3H771migf/lib/python3.13/site-packages/contourpy-1.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QOybhd-2ZYCVi-pW/lib/python3.13/site-packages/pathspec-1.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0ii19Ao3H771migf/lib/python3.13/site-packages/cycler-0.12.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/dSObVKm_YchRkiH_/imageio-2.38.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QOybhd-2ZYCVi-pW/lib/python3.13/site-packages/librt-0.17.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QOybhd-2ZYCVi-pW/lib/python3.13/site-packages/typing_extensions-4.16.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QFKdWrktXos0HDkn/lib/python3.13/site-packages/jsonschema_specifications-2025.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QFKdWrktXos0HDkn/lib/python3.13/site-packages/referencing-0.37.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QFKdWrktXos0HDkn/lib/python3.13/site-packages/execnet-2.1.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QFKdWrktXos0HDkn/lib/python3.13/site-packages/rpds_py-2026.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G9ygq6TdgI1zT_wh/lib/python3.13/site-packages/scipy/sparse/data.py
/home/ultra/.cache/uv/archive-v0/QFKdWrktXos0HDkn/lib/python3.13/site-packages/pytest_xdist-3.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/8uRz1OubRtMy36mL/jsonschema_specifications-2025.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/J5bL3s5cAkTwAE0v/lib/python3.13/site-packages/shapely-2.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ue95uSdXs8Ydu4C_/hyper_rig-0.84.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/J5bL3s5cAkTwAE0v/lib/python3.13/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/J5bL3s5cAkTwAE0v/lib/python3.13/site-packages/scipy-1.18.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QFKdWrktXos0HDkn/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/J5bL3s5cAkTwAE0v/lib/python3.13/site-packages/rtree-1.4.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QOybhd-2ZYCVi-pW/lib/python3.13/site-packages/mypy-1.20.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/KNY2jAaieTfgj-6c/mypy-2.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QOybhd-2ZYCVi-pW/lib/python3.13/site-packages/mypy_extensions-1.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QFKdWrktXos0HDkn/lib/python3.13/site-packages/pytest-9.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QFKdWrktXos0HDkn/lib/python3.13/site-packages/setuptools/_vendor/tomli-2.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/J5bL3s5cAkTwAE0v/lib/python3.13/site-packages/scipy/sparse/data.py
/home/ultra/.cache/uv/archive-v0/QFKdWrktXos0HDkn/lib/python3.13/site-packages/setuptools/_vendor/platformdirs-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/cssselect2-0.10.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QFKdWrktXos0HDkn/lib/python3.13/site-packages/setuptools/_vendor/importlib_metadata-8.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/trimesh-5.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/LMNkdrkco-rzE8YK/pillow-12.3.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QFKdWrktXos0HDkn/lib/python3.13/site-packages/setuptools/_vendor/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QFKdWrktXos0HDkn/lib/python3.13/site-packages/setuptools/_vendor/autocommand-2.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/kiwisolver-1.5.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QFKdWrktXos0HDkn/lib/python3.13/site-packages/setuptools/_vendor/more_itertools-10.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/pyparsing-3.3.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QFKdWrktXos0HDkn/lib/python3.13/site-packages/setuptools/_vendor/backports.tarfile-1.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QFKdWrktXos0HDkn/lib/python3.13/site-packages/setuptools/_vendor/wheel-0.46.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/mypy/test/data.py
/home/ultra/.cache/uv/archive-v0/J5bL3s5cAkTwAE0v/lib/python3.13/site-packages/manifold3d-3.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gGUs_E8xz7go0ALm/aiohappyeyeballs-2.6.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QFKdWrktXos0HDkn/lib/python3.13/site-packages/setuptools/_vendor/jaraco_context-6.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/qbXfBn8zPOhtn4Mg/cairocffi-1.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/5-eDhUmXi1wb8j_E/lib/python3.13/site-packages/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QFKdWrktXos0HDkn/lib/python3.13/site-packages/setuptools/_vendor/jaraco_functools-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QFKdWrktXos0HDkn/lib/python3.13/site-packages/setuptools/_vendor/jaraco.text-4.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/tzdata-2026.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QFKdWrktXos0HDkn/lib/python3.13/site-packages/setuptools/_vendor/zipp-3.23.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/webencodings-0.6.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/ezdxf-1.4.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/trimesh-5.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/networkx-3.7.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/kiwisolver-1.5.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/cffi-2.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/trame-4.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/pyparsing-3.3.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/5-eDhUmXi1wb8j_E/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/cadquery-2.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/trame_vuetify-3.3.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/cairocffi-1.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/5-eDhUmXi1wb8j_E/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/5-eDhUmXi1wb8j_E/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/WddyPxEIkd3RILmg/usd_core-26.11.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/numpy-2.4.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/8iztuZq6wy71nGmM/platformdirs-4.14.7.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/5-eDhUmXi1wb8j_E/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/h11-0.16.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/5-eDhUmXi1wb8j_E/lib/python3.13/site-packages/pyyaml-6.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/5-eDhUmXi1wb8j_E/lib/python3.13/site-packages/pytest-9.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QFKdWrktXos0HDkn/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/multidict-7.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/QFKdWrktXos0HDkn/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/G9ygq6TdgI1zT_wh/lib/python3.13/site-packages/shapely-2.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/tzdata-2026.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/fonttools-4.68.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/llvmlite-0.50.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/wcwidth-0.9.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/typing_extensions-4.16.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/matplotlib-3.11.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/certifi-2026.5.20.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/httpx-0.28.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/contourpy/util/data.py
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/ezdxf-1.4.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/annotated_types-0.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/vtk-9.6.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/msgpack-1.2.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0ii19Ao3H771migf/lib/python3.13/site-packages/contourpy/util/data.py
/home/ultra/.cache/uv/archive-v0/dpw1uX_qAQEruWTd/matplotlib-3.11.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/UbC_JX4O7VLKwbTy/axe_lite_ctl-0.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/pyproject_hooks-1.3.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/pytest-8.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/setuptools-84.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/ezdxf/addons/acisbrowser/data.py
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/ezdxf/addons/browser/data.py
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/tinycss2-1.5.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/pycparser-3.12.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/python_dateutil-4.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0ii19Ao3H771migf/lib/python3.13/site-packages/ezdxf/addons/acisbrowser/data.py
/home/ultra/.cache/uv/archive-v0/0ii19Ao3H771migf/lib/python3.13/site-packages/ezdxf/addons/browser/data.py
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/pillow-13.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/contourpy-1.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/cycler-0.12.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0ii19Ao3H771migf/lib/python3.13/site-packages/python_dateutil-4.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0ii19Ao3H771migf/lib/python3.13/site-packages/pillow-13.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/ast_serialize-0.13.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/pathspec-1.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/attrs-26.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/trame_common-1.3.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/wheel-0.48.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/jsonschema-4.26.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/uNa9NxhTNQGBt6pW/pip-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/LA9kTqBvDliqDdxL/hyper_dev-0.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/pytest-9.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/pytest_timeout-2.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/cairosvg-2.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/pathspec-1.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/scipy-1.18.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/pyte-0.8.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/rtree-1.4.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/jsonschema_specifications-2025.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/scipy/sparse/data.py
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/referencing-0.37.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/librt-0.17.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/typing_extensions-4.16.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/playwright-1.65.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0ii19Ao3H771migf/lib/python3.13/site-packages/shapely-2.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/markdown-3.10.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/AT2kaoWd6G3Q0TS9/hyper_review-0.77.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/rpds_py-2026.9.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/0ii19Ao3H771migf/lib/python3.13/site-packages/scipy/sparse/data.py
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/mypy_extensions-1.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/C2_X43vxlTLXAZle/lib/python3.13/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/mypy-2.4.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/pluggy-1.6.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/C2_X43vxlTLXAZle/lib/python3.13/site-packages/pillow-13.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/typing_inspection-0.4.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/build-1.6.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/pyyaml-6.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/greenlet-3.5.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/typing_extensions-4.15.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/setuptools/_vendor/tomli-2.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/GwwoVBhklSHW47Xu/hyper_review-0.89.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/yamllint-1.38.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/setuptools/_vendor/platformdirs-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/fastapi-0.136.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/setuptools/_vendor/jaraco_functools-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/setuptools/_vendor/jaraco.text-4.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/setuptools/_vendor/importlib_metadata-8.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/click-8.4.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/xc2b01fbqy8G4SnE/py_cpuinfo2-10.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/setuptools/_vendor/zipp-3.23.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/setuptools/_vendor/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/setuptools/_vendor/autocommand-2.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/pydantic_core-2.46.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fVsjGqh8Y9eJadHx/codespell-2.4.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/setuptools/_vendor/more_itertools-10.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/trame_client-4.1.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/defusedxml-0.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/pydantic-2.13.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/ttnQkufzc_MqGkmY/typing_extensions-4.15.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/setuptools/_vendor/backports.tarfile-1.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/markupsafe-3.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/iAjKxFZpeZAm0yp9/lib/python3.13/site-packages/shapely-2.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/cadquery_ocp_proxy-7.9.3.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/setuptools/_vendor/wheel-0.46.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gXb1WZLGPuK2hQhz/lib/python3.13/site-packages/setuptools/_vendor/jaraco_context-6.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/1PkywjcfIrxuEO-i/hyper_review-0.81.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/pyyaml-6.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/shapely-2.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gr21rzeFvEI_lKbA/contourpy-1.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/pygments-2.20.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/gr21rzeFvEI_lKbA/contourpy/util/data.py
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/iniconfig-2.3.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/HntzcfVYRtC4RRJZ/mypy-2.4.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/starlette-1.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/multidict-7.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Nh8dN31Smft4YoIa/tg_call_lib-0.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/packaging-26.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/anyio-4.13.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/pytest_xdist-3.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/uvicorn-0.49.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/tm8Sex1xUtcWEq5A/aiohttp-3.14.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/pyproject_hooks-1.3.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/annotated_doc-0.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/httpcore-1.0.9.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/aiosignal-1.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/execnet-2.1.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/jinja2-3.1.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/setuptools-84.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/pygments-2.21.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/fxzyNBv1M0tMBq78/lib/python3.13/site-packages/idna-3.18.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/propcache-0.5.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/aiohttp-3.14.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/typing_extensions-4.16.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/more_itertools-11.2.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/pyyaml-6.0.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/lib3mf-2.5.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/pytest-9.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/aiohttp-3.14.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/wslink-2.6.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/matplotlib-3.11.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/f-2pEBJIHFzncqzS/opencv_python_headless-4.12.0.88.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/setuptools/_vendor/tomli-2.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/setuptools/_vendor/platformdirs-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/runtype-0.5.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/setuptools/_vendor/importlib_metadata-8.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/cadquery_ocp-7.9.3.1.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/i263Bd0bADxih3TG/hyper_harness-0.12.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/setuptools/_vendor/packaging-26.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/setuptools/_vendor/autocommand-2.2.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Q5vxUViUixI2DY1y/hyper_task-0.27.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/setuptools/_vendor/more_itertools-10.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/RJc5YZs7KYxbyoMU/hyper_review-0.78.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/casadi-3.8.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/HntzcfVYRtC4RRJZ/mypy/test/data.py
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/setuptools/_vendor/backports.tarfile-1.2.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/contourpy-1.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/setuptools/_vendor/wheel-0.46.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/cycler-0.12.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/contourpy/util/data.py
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/fonttools-4.69.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/ezdxf/addons/acisbrowser/data.py
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/multimethod-1.12.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/aiosignal-1.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/usd_core-26.11.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/ezdxf/addons/browser/data.py
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/setuptools/_vendor/jaraco_context-6.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/numba-0.68.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/setuptools/_vendor/jaraco_functools-4.4.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/aiohappyeyeballs-2.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/frozenlist-1.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/setuptools/_vendor/jaraco.text-4.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/trame_vtk/modules/vtk/serializers/data.py
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/setuptools/_vendor/zipp-3.23.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/packaging-26.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/pygments/lexers/data.py
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/attrs-26.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/pyyaml-6.0.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/idna-3.20.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/python_dateutil-4.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/yarl-1.25.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/trame_server-4.1.3.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/attrs-26.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/trame_vtk-2.11.17.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/idna-3.20.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/pillow-13.0.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/wheel-0.48.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/yarl-1.25.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/pluggy-1.7.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/scipy-1.18.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/build-1.6.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/propcache-0.5.4.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/trame_components-2.5.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/iniconfig-2.3.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/numpy-2.5.5.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/greenlet-3.5.6.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/playwright-1.65.2.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/nlopt-2.11.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/d7mNz7fhJSXV7PlD/agenttools_visual_evidence-0.1.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/frozenlist-1.8.0.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/aG5vhqnLGjBVOPzI/lib/python3.13/site-packages/aiohappyeyeballs-2.7.1.dist-info/METADATA
/home/ultra/.cache/uv/archive-v0/Z2SQCYlrEXmRiijf/lib/python3.13/site-packages/scipy/sparse/data.py

exec
/bin/bash -lc "python3 -B - <<'PY'
from pathlib import Path
root = Path('/home/ultra/.cache/uv/archive-v0')
for entry in root.iterdir():
    for suffix in ('homeassistant/components/rest/manifest.json', 'homeassistant-2026.9.3.dist-info/METADATA', 'xmltodict.py', 'jsonpath_python-1.1.6.dist-info/METADATA'):
        p = entry / suffix
        if p.exists():
            print(p)
            if p.name == 'manifest.json': print(p.read_text())
print('VENV', list(Path('/home/ultra/work/ha-ambient-review-20261206').glob('**/pyvenv.cfg')))
PY
sed -n '220,285p' scripts/ci/phone_runtime_artifact.py
rg -n 'def load_package|yaml|secret' tests/kodi_fireplace_ha/test_living_room_fireplace.py
command -v python3.14" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
 succeeded in 0ms:
VENV []


def receipt(kind: str, destination: Path) -> None:
    """Run the real unittest loader and runner; record their observed counts."""
    run_id, attempt = hosted_context()
    versions = runtime_versions(kind)
    destination.mkdir(parents=True, exist_ok=True)
    before = source_manifest()
    started = datetime.now(UTC).isoformat()
    timer = time.monotonic()
    directory = "tests/kodi_fireplace" if kind == "host" else "tests/kodi_fireplace_ha"
    suite = unittest.defaultTestLoader.discover(
        str(ROOT / directory), pattern="test_*.py"
    )
    identities = test_ids(suite)
    modules = dict(
        sorted(Counter(name.split(".", 1)[0] for name in identities).items())
    )
    require(
        REQUIRED_MODULES[kind] <= modules.keys(), "required_contract_module_missing"
    )
    require(len(identities) >= MIN_TESTS[kind], "incomplete_contract_discovery")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    after = source_manifest()
    unchanged = before == after
    value = {
        "schema": "phone-ci-receipt/v1",
        "kind": kind,
        "head": before["head"],
        "tree": before["tree"],
        "source_manifest_sha256": sha256(json_bytes(before)),
        "run_id": run_id,
        "run_attempt": attempt,
        "versions": versions,
        "tests": result.testsRun,
        "discovered": len(identities),
        "modules": modules,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "skips": len(result.skipped),
        "success": result.wasSuccessful() and not result.skipped and unchanged,
        "source_unchanged": unchanged,
        "started_at": started,
        "finished_at": datetime.now(UTC).isoformat(),
        "seconds": round(time.monotonic() - timer, 3),
    }
    (destination / (kind + "-source-manifest.json")).write_bytes(json_bytes(before))
    (destination / (kind + "-receipt.json")).write_bytes(json_bytes(value))
    sys.stdout.write(
        json.dumps(
            {
                key: value[key]
                for key in (
                    "kind",
                    "head",
                    "tests",
                    "failures",
                    "errors",
                    "skips",
                    "success",
                )
            }
        )
        + "\n"
    )
    require(
15:import yaml
34:def load_package(path) -> Any:
35:    class SecretLoader(yaml.SafeLoader):
36:        """Resolve fixture secret scalars with SafeLoader and no object constructors."""
39:        "!secret", lambda loader, node: loader.construct_scalar(node)
42:    return yaml.load(path.read_text(), Loader=SecretLoader)  # noqa: S506
102:        package_path = ROOT / "packages/living_room_fireplace.yaml"
/usr/bin/python3.14

web search: 
web search: https://raw.githubusercontent.com/home-assistant/core/2026.9.3/homeassistant/components/rest/manifest.json
exec
/bin/bash -lc "timeout 30 python3.14 -B - <<'PY'
import importlib.util
import sys
print(sys.version)
for name in ('homeassistant', 'xmltodict', 'jsonpath', 'yaml', 'aiohttp'):
    spec = importlib.util.find_spec(name)
    print(name, spec.origin if spec else 'NOT INSTALLED')
PY
rg --files -uuu /home/ultra/work/ha-ambient-review-20261206 /tmp -g '*homeassistant*' -g '*xmltodict*' -g '*jsonpath*' -g '*ambient-ci-deps*' -g '"'!*.log'"' -g '"'!node_modules/**'"' -g '"'!*.jsonl'"' -g '"'!*.db'"' -g '"'!*.tar*'"' -g '"'!*.gz'"'" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
 exited 2 in 541ms:
3.14.4 (main, Aug 20 2026, 10:41:58) [GCC 15.2.0]
homeassistant NOT INSTALLED
xmltodict NOT INSTALLED
jsonpath NOT INSTALLED
yaml /home/ultra/work/chatgpt-callers/3d453d2df2a7866b7b5b64391ff7a0896f950de9/review/lib/python3.13/site-packages/yaml/__init__.py
aiohttp NOT INSTALLED
rg: /tmp/snap-private-tmp: Permission denied (os error 13)
rg: /tmp/systemd-private-7d9a4b4061b747e7a21e20b257eb6dd9-systemd-logind.service-gwYHpn: Permission denied (os error 13)
rg: /tmp/systemd-private-7d9a4b4061b747e7a21e20b257eb6dd9-polkit.service-uF7RGX: Permission denied (os error 13)
rg: /tmp/systemd-private-7d9a4b4061b747e7a21e20b257eb6dd9-upower.service-9h91J9: Permission denied (os error 13)
rg: /tmp/systemd-private-7d9a4b4061b747e7a21e20b257eb6dd9-chrony.service-necwNm: Permission denied (os error 13)

codex
The pins exactly match Home Assistant 2026.9.3’s REST manifest. Both workflows discover the REST transport test, which uses a loopback server and a placeholder token. I’m checking shell argument parsing and whether an install failure reliably stops the job; the local environment has no Home Assistant installation, so I can’t run the integration test here.
exec
/bin/bash -lc "timeout 45 python3 -B - <<'PY'
import json
import subprocess
import urllib.request
from pathlib import Path
import yaml
for name, version in [('homeassistant', '2026.9.3'), ('jsonpath-python', '1.1.6'), ('xmltodict', '1.0.4')]:
    with urllib.request.urlopen(f'https://pypi.org/pypi/{name}/{version}/json', timeout=10) as response:
        data = json.load(response)
    info = data['info']
    print('PACKAGE', info['name'], info['version'], 'Requires-Python:', info['requires_python'])
    if name "'!= '"'homeassistant':
        print('REQUIRES-DIST', info['requires_dist'])
        print('WHEELS', [v['filename'] for v in data['urls'] if v['packagetype'] == 'bdist_wheel'])
    else:
        print('DIRECT OVERLAP', [v for v in info['requires_dist'] or [] if 'jsonpath' in v.lower() or 'xmltodict' in v.lower()])
for filename in ['.github/workflows/kodi-fireplace.yml', '.github/workflows/kodi-phone-artifact.yml']:
    data = yaml.load(Path(filename).read_text(), Loader=yaml.BaseLoader)
    for job in data['jobs'].values():
        for step in job['steps']:
            block = step.get('run', '')
            if 'jsonpath-python' not in block:
                continue
            result = subprocess.run(['bash','-n'],input=block,text=True,capture_output=True,timeout=5)
            print('SHELL_SYNTAX', filename, result.returncode, result.stderr.strip())
            lines = block.splitlines()
            start = next(i for i, line in enumerate(lines) if line.startswith('python3 -m pip install'))
            install = '\\n'.join(lines[start:start+2])
            for rc in [0,42]:
                script = '''set -Eeuo pipefail
python3() { printf 'ARG=<%s>\\\\n' \""'$@"; return '"'''+str(rc)+'''; }
trap 'rc="'$?; printf "EXIT=%s'"\\\\n\" \""'$rc"; exit "$rc"'"' EXIT
'''+install+'\\nprintf \"REACHED_TEST_STEP\\\\n\"\\n'
                result = subprocess.run(['bash'],input=script,text=True,capture_output=True,timeout=5)
                print('INSTALL_SIMULATION', filename, 'pip_rc', rc, 'shell_rc', result.returncode)
                print(result.stdout.strip())
                assert result.returncode == rc
                assert ('REACHED_TEST_STEP' in result.stdout) == (rc == 0)
PY" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
 succeeded in 166ms:
PACKAGE homeassistant 2026.9.3 Requires-Python: >=3.14.2
DIRECT OVERLAP []
PACKAGE jsonpath-python 1.1.6 Requires-Python: >=3.8
REQUIRES-DIST ['poethepoet; extra == "dev"', 'pytest-benchmark[histogram]>=4.0; extra == "dev"', 'pytest-cov>=5.0; extra == "dev"', 'pytest>=8.0; extra == "dev"', 'ruff>=0.3; extra == "dev"']
WHEELS ['jsonpath_python-1.1.6-py3-none-any.whl']
PACKAGE xmltodict 1.0.4 Requires-Python: >=3.9
REQUIRES-DIST ['pytest; extra == "test"', 'pytest-cov; extra == "test"']
WHEELS ['xmltodict-1.0.4-py3-none-any.whl']
SHELL_SYNTAX .github/workflows/kodi-fireplace.yml 0 
INSTALL_SIMULATION .github/workflows/kodi-fireplace.yml pip_rc 0 shell_rc 0
ARG=<-m>
ARG=<pip>
ARG=<install>
ARG=<homeassistant==2026.9.3>
ARG=<jsonpath-python==1.1.6>
ARG=<xmltodict==1.0.4>
REACHED_TEST_STEP
EXIT=0
INSTALL_SIMULATION .github/workflows/kodi-fireplace.yml pip_rc 42 shell_rc 42
ARG=<-m>
ARG=<pip>
ARG=<install>
ARG=<homeassistant==2026.9.3>
ARG=<jsonpath-python==1.1.6>
ARG=<xmltodict==1.0.4>
EXIT=42
SHELL_SYNTAX .github/workflows/kodi-phone-artifact.yml 0 
INSTALL_SIMULATION .github/workflows/kodi-phone-artifact.yml pip_rc 0 shell_rc 0
ARG=<-m>
ARG=<pip>
ARG=<install>
ARG=<homeassistant==2026.9.3>
ARG=<jsonpath-python==1.1.6>
ARG=<xmltodict==1.0.4>
REACHED_TEST_STEP
EXIT=0
INSTALL_SIMULATION .github/workflows/kodi-phone-artifact.yml pip_rc 42 shell_rc 42
ARG=<-m>
ARG=<pip>
ARG=<install>
ARG=<homeassistant==2026.9.3>
ARG=<jsonpath-python==1.1.6>
ARG=<xmltodict==1.0.4>
EXIT=42

codex
No actionable findings.

Checked specific failure modes:

- **Shell injection or option injection:** both install commands pass fixed, quoted package specifications; no attacker-controlled values enter them. Shell simulations confirmed the exact arguments.
- **Dependency incompatibility:** the pins match [Home Assistant 2026.9.3’s REST requirements](https://raw.githubusercontent.com/home-assistant/core/2026.9.3/homeassistant/components/rest/manifest.json). Both packages provide universal Python wheels, support Python 3.14, and introduce no runtime dependency conflicts.
- **False success after installation failure:** simulated pip exit code 42 stopped both shell blocks and preserved the failure status.
- **SSRF, secret exposure, and unsafe deserialization:** traced the affected REST test; it uses a loopback server and a placeholder token. The diff introduces no input-controlled URL, path, parser configuration, or credential handling.
- **Missing regression coverage:** both workflows discover the existing native REST transport test; discovery errors fail execution.

Full Home Assistant tests were not run because Home Assistant is unavailable locally.
tokens used
48,809

---

## Sol-consistency [consistency] [ok]

`/home/ultra/.local/bin/codex exec -s read-only -C /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206 --ephemeral -m gpt-6.1-sol -c model_reasoning_effort="high" -`

No actionable findings in this diff. Checked these concrete failure modes:

- **Dependency mismatch:** both workflows use the exact parser versions in [Home Assistant 2026.9.3’s REST manifest](https://raw.githubusercontent.com/home-assistant/core/2026.9.3/homeassistant/components/rest/manifest.json). Both packages provide universal Python wheels and add no runtime dependencies.
- **Shell injection:** validated both scripts with `bash -n` and captured their installation arguments without running pip. All package specifications remain literal arguments.
- **SSRF and secret leakage:** traced the REST test through configuration loading. It replaces the production URL with an ephemeral loopback endpoint; `!secret` resolves to the fixture key name without reading credentials.
- **Unsafe deserialization and parser injection:** tested Python-specific YAML tags against the fixture loader’s `SafeLoader` base; both were rejected. The exercised HTTP response is fixture-generated JSON, with no supplied XML or JSONPath expression.
- **Cross-file drift or skipped coverage:** both entry points discover `tests/kodi_fireplace_ha`, including the REST transport test; the artifact receipt still rejects unsuccessful tests.

Validation was read-only. The native HA suite was not executed because Home Assistant is unavailable locally.

stderr:
OpenAI Codex v0.163.0
--------
workdir: /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
model: gpt-6.1-sol
provider: openai
approval: on-request
sandbox: read-only
reasoning effort: high
reasoning summaries: none
session id: 01a24cff-b5c6-76f2-a813-652278351637
--------
user
Review this uncommitted git diff for bugs, regressions, security issues, and missing tests. Before concluding the diff is fine, actively try to find a way it is WRONG: walk through concrete failure scenarios (edge cases, concurrent access, malformed or adversarial input, a caller/integration point you haven't traced) and genuinely attempt to break the change, rather than skimming it for obviously bad code. Only report 'no issues' after you have tried specific scenarios and failed to break it — a skim is not a review.

Every verdict must show that work, not just an opinion:
- A FINDING must cite file:line and describe a concrete failure scenario — the input or state that triggers it and what goes wrong.
- A CLEAN verdict (no findings) must explicitly state which specific failure modes you checked and why each is ruled out, e.g. 'checked: race condition on concurrent writes to X — none found, guarded by a lock at Y; checked: injection via the user-supplied Z — sanitized before use at W'. A bare 'looks good' or 'no issues found' with no such statement is not an acceptable answer.

Return only actionable findings (or the clean-verdict statement above). Do not edit files.

Additional focus selected for this diff:
- Focus specifically on SECURITY: injection, broken authn/authz, secret handling, unsafe deserialization, path traversal, and SSRF. Think like a security-paranoid reviewer: assume the worst actor and the worst case, and actively probe every input, trust boundary, and secret-handling path for a way to break it before concluding the change is safe. Flag exploitable issues, not theoretical ones.

Focus specifically on CROSS-FILE CONSISTENCY: dead or dangling references, contract drift between caller and callee, mismatched signatures, and whole-repo coherence. Use the broad context to catch things a single-file view misses.

Use high reasoning effort.

```diff
diff --git a/.github/workflows/kodi-fireplace.yml b/.github/workflows/kodi-fireplace.yml
index 4b698e6..bc314ce 100644
--- a/.github/workflows/kodi-fireplace.yml
+++ b/.github/workflows/kodi-fireplace.yml
@@ -57,7 +57,9 @@ jobs:
           task_started=$SECONDS
           trap 'rc=$?; printf "%s completed rc=%s elapsed=%ss log=%s\n" "$(date -Is)" "$rc" "$((SECONDS-task_started))" "$task_log"; exit "$rc"' EXIT
           printf '%s starting log=%s\n' "$(date -Is)" "$task_log"
-          python3 -m pip install 'homeassistant==2026.9.3'
+          # Exact requirements of the REST component in the pinned HA version.
+          python3 -m pip install \
+            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
           python3 -m unittest discover -s tests/kodi_fireplace_ha -v
       - uses: actions/upload-artifact@v4
         if: always()
diff --git a/.github/workflows/kodi-phone-artifact.yml b/.github/workflows/kodi-phone-artifact.yml
index c91b0e6..294244c 100644
--- a/.github/workflows/kodi-phone-artifact.yml
+++ b/.github/workflows/kodi-phone-artifact.yml
@@ -89,7 +89,9 @@ jobs:
           task_started=$SECONDS
           printf '%s start log=%s\n' "$(date -Is)" "$task_log"
           trap 'rc=$?; printf "%s complete rc=%s elapsed=%ss log=%s\n" "$(date -Is)" "$rc" "$((SECONDS-task_started))" "$task_log"; exit "$rc"' EXIT
-          python3 -m pip install 'homeassistant==2026.9.3'
+          # Exact requirements of the REST component in the pinned HA version.
+          python3 -m pip install \
+            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
       - name: Execute the real power and fireplace scripts in Home Assistant
         run: python3 scripts/ci/phone_runtime_artifact.py receipt ha --out .ci/phone/ha
       - name: Collect automatic private diagnostic logs

```
warning: Codex could not find bubblewrap on PATH. Install bubblewrap with your OS package manager. See the sandbox prerequisites: https://developers.openai.com/codex/concepts/sandboxing#prerequisites. Codex will use the bundled bubblewrap in the meantime.
2026-12-06T20:15:57.864237Z ERROR rmcp::transport::worker: worker quit with fatal: Transport channel closed, when AuthRequired(AuthRequiredError { www_authenticate_header: "Bearer realm=\"OAuth\", resource_metadata=\"https://mcp.notion.com/.well-known/oauth-protected-resource/mcp\", scope=\"default\"" })
2026-12-06T20:15:58.010064Z ERROR rmcp::transport::worker: worker quit with fatal: Transport channel closed, when AuthRequired(AuthRequiredError { www_authenticate_header: "Bearer error=\"invalid_token\", error_description=\"No authorization provided\", resource_metadata=\"https://mcp.neon.tech/.well-known/oauth-protected-resource/mcp\"" })
codex
I’ll trace both workflows and their Home Assistant test entry points, then check dependency compatibility and security boundaries. I’m using the review and adversarial-verification skills; I won’t edit files.
exec
/bin/bash -lc 'cat /home/ultra/.agents/skills/review/SKILL.md /home/ultra/.codex/skills/adversarial-verification/SKILL.md /home/ultra/.codex/skills/delegate-work-to-subagents/SKILL.md' in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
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
/bin/bash -lc "pwd
hostname
git status --short
git diff -- .github/workflows/kodi-fireplace.yml .github/workflows/kodi-phone-artifact.yml
sed -n '1,220p' .github/workflows/kodi-fireplace.yml
sed -n '1,240p' .github/workflows/kodi-phone-artifact.yml
command -v rdc
rg --files -g '*rdc*' -g '*ambient*' -g 'AGENTS.md' -g '*kodi*' -g '*phone*' -g 'rig.yaml' -g '*SKILL*'" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
 succeeded in 0ms:
/home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
clvm
 M .github/workflows/kodi-fireplace.yml
 M .github/workflows/kodi-phone-artifact.yml
diff --git a/.github/workflows/kodi-fireplace.yml b/.github/workflows/kodi-fireplace.yml
index 4b698e6..bc314ce 100644
--- a/.github/workflows/kodi-fireplace.yml
+++ b/.github/workflows/kodi-fireplace.yml
@@ -57,7 +57,9 @@ jobs:
           task_started=$SECONDS
           trap 'rc=$?; printf "%s completed rc=%s elapsed=%ss log=%s\n" "$(date -Is)" "$rc" "$((SECONDS-task_started))" "$task_log"; exit "$rc"' EXIT
           printf '%s starting log=%s\n' "$(date -Is)" "$task_log"
-          python3 -m pip install 'homeassistant==2026.9.3'
+          # Exact requirements of the REST component in the pinned HA version.
+          python3 -m pip install \
+            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
           python3 -m unittest discover -s tests/kodi_fireplace_ha -v
       - uses: actions/upload-artifact@v4
         if: always()
diff --git a/.github/workflows/kodi-phone-artifact.yml b/.github/workflows/kodi-phone-artifact.yml
index c91b0e6..294244c 100644
--- a/.github/workflows/kodi-phone-artifact.yml
+++ b/.github/workflows/kodi-phone-artifact.yml
@@ -89,7 +89,9 @@ jobs:
           task_started=$SECONDS
           printf '%s start log=%s\n' "$(date -Is)" "$task_log"
           trap 'rc=$?; printf "%s complete rc=%s elapsed=%ss log=%s\n" "$(date -Is)" "$rc" "$((SECONDS-task_started))" "$task_log"; exit "$rc"' EXIT
-          python3 -m pip install 'homeassistant==2026.9.3'
+          # Exact requirements of the REST component in the pinned HA version.
+          python3 -m pip install \
+            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
       - name: Execute the real power and fireplace scripts in Home Assistant
         run: python3 scripts/ci/phone_runtime_artifact.py receipt ha --out .ci/phone/ha
       - name: Collect automatic private diagnostic logs
name: Kodi fireplace regressions

on:
  push:
  pull_request:
  workflow_dispatch:

permissions:
  contents: read

jobs:
  host-controller:
    runs-on: ubuntu-24.04
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
        with:
          persist-credentials: false
      - uses: actions/setup-python@v6.2.0
        with:
          python-version: "3.13"
      - name: Exercise rotation, ownership, cancellation, and authenticated manifest delivery
        shell: bash
        run: |
          set -Eeuo pipefail
          umask 077
          task_log="/tmp/kodi-fireplace-host-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}.log"
          exec > >(tee -a "$task_log") 2>&1
          task_started=$SECONDS
          trap 'rc=$?; printf "%s completed rc=%s elapsed=%ss log=%s\n" "$(date -Is)" "$rc" "$((SECONDS-task_started))" "$task_log"; exit "$rc"' EXIT
          printf '%s starting log=%s\n' "$(date -Is)" "$task_log"
          python3 -m unittest discover -s tests/kodi_fireplace -v
      - uses: actions/upload-artifact@v4
        if: always()
        with:
          name: kodi-fireplace-host-${{ github.run_id }}-${{ github.run_attempt }}
          path: /tmp/kodi-fireplace-host-*.log
          retention-days: 14

  home-assistant-script:
    runs-on: ubuntu-24.04
    timeout-minutes: 15
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
        with:
          persist-credentials: false
      - uses: actions/setup-python@v6.2.0
        with:
          python-version: "3.14"
      - name: Execute the actual YAML in the production Home Assistant version
        shell: bash
        run: |
          set -Eeuo pipefail
          umask 077
          task_log="/tmp/kodi-fireplace-ha-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}.log"
          exec > >(tee -a "$task_log") 2>&1
          task_started=$SECONDS
          trap 'rc=$?; printf "%s completed rc=%s elapsed=%ss log=%s\n" "$(date -Is)" "$rc" "$((SECONDS-task_started))" "$task_log"; exit "$rc"' EXIT
          printf '%s starting log=%s\n' "$(date -Is)" "$task_log"
          # Exact requirements of the REST component in the pinned HA version.
          python3 -m pip install \
            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
          python3 -m unittest discover -s tests/kodi_fireplace_ha -v
      - uses: actions/upload-artifact@v4
        if: always()
        with:
          name: kodi-fireplace-ha-${{ github.run_id }}-${{ github.run_attempt }}
          path: /tmp/kodi-fireplace-ha-*.log
          retention-days: 14
name: Phone receiver artifact

on:
  push:
    paths:
      - ".github/workflows/kodi-phone-artifact.yml"
      - "scripts/ci/phone_runtime_artifact.py"
      - "scripts/host/**"
      - "custom_components/ekf_appliances/**"
      - "tests/kodi_fireplace/**"
      - "tests/kodi_fireplace_ha/**"
      - "requirements/kodi-phone-host.txt"
      - "packages/living_room_fireplace.yaml"
      - "packages/ambient_media.yaml"
      - "scripts/ha/morskie_svinki_na_proektore.json"
      - "tests/fireplace_media/fixtures/guinea-pig-playback-before.json"
      - "docs/kodi-phone-*"
  pull_request:
    paths:
      - ".github/workflows/kodi-phone-artifact.yml"
      - "scripts/ci/phone_runtime_artifact.py"
      - "scripts/host/**"
      - "custom_components/ekf_appliances/**"
      - "tests/kodi_fireplace/**"
      - "tests/kodi_fireplace_ha/**"
      - "requirements/kodi-phone-host.txt"
      - "packages/living_room_fireplace.yaml"
      - "packages/ambient_media.yaml"
      - "scripts/ha/morskie_svinki_na_proektore.json"
      - "tests/fireplace_media/fixtures/guinea-pig-playback-before.json"
      - "docs/kodi-phone-*"
  workflow_dispatch:

permissions:
  contents: read

env:
  PHONE_SOURCE_SHA: ${{ github.event.pull_request.head.sha || github.sha }}

jobs:
  host-contract:
    runs-on: ubuntu-24.04
    timeout-minutes: 15
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
        with:
          persist-credentials: false
          ref: ${{ env.PHONE_SOURCE_SHA }}
      - uses: actions/setup-python@a309ff8b426b58ec0e2a45f0f869d46889d02405 # v6.2.0
        with:
          python-version: "3.13.5"
      - name: Run the complete host contracts on the deployed Python version
        run: python3 scripts/ci/phone_runtime_artifact.py receipt host --out .ci/phone/host
      - name: Collect automatic private diagnostic logs
        if: always()
        shell: bash
        run: |
          set -euo pipefail
          mkdir -p .ci/phone/host
          for task_log in /tmp/phone-runtime-artifact-*.log; do
            if [ -f "$task_log" ]; then cp "$task_log" .ci/phone/host/; fi
          done
      - uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02 # v4
        if: always()
        with:
          name: phone-host-${{ github.run_id }}-${{ github.run_attempt }}
          path: .ci/phone/host/
          if-no-files-found: error
          retention-days: 14

  native-ha-contract:
    runs-on: ubuntu-24.04
    timeout-minutes: 15
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
        with:
          persist-credentials: false
          ref: ${{ env.PHONE_SOURCE_SHA }}
      - uses: actions/setup-python@a309ff8b426b58ec0e2a45f0f869d46889d02405 # v6.2.0
        with:
          python-version: "3.14"
      - name: Install the actual production Home Assistant version
        shell: bash
        run: |
          set -Eeuo pipefail
          umask 077
          task_log="/tmp/phone-runtime-artifact-ha-install-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}.log"
          exec > >(tee -a "$task_log") 2>&1
          task_started=$SECONDS
          printf '%s start log=%s\n' "$(date -Is)" "$task_log"
          trap 'rc=$?; printf "%s complete rc=%s elapsed=%ss log=%s\n" "$(date -Is)" "$rc" "$((SECONDS-task_started))" "$task_log"; exit "$rc"' EXIT
          # Exact requirements of the REST component in the pinned HA version.
          python3 -m pip install \
            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
      - name: Execute the real power and fireplace scripts in Home Assistant
        run: python3 scripts/ci/phone_runtime_artifact.py receipt ha --out .ci/phone/ha
      - name: Collect automatic private diagnostic logs
        if: always()
        shell: bash
        run: |
          set -euo pipefail
          mkdir -p .ci/phone/ha
          for task_log in /tmp/phone-runtime-artifact-*.log; do
            if [ -f "$task_log" ]; then cp "$task_log" .ci/phone/ha/; fi
          done
      - uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02 # v4
        if: always()
        with:
          name: phone-ha-${{ github.run_id }}-${{ github.run_attempt }}
          path: .ci/phone/ha/
          if-no-files-found: error
          retention-days: 14

  complete-runtime:
    needs: [host-contract, native-ha-contract]
    runs-on: ubuntu-24.04
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
        with:
          persist-credentials: false
          ref: ${{ env.PHONE_SOURCE_SHA }}
      - uses: actions/setup-python@a309ff8b426b58ec0e2a45f0f869d46889d02405 # v6.2.0
        with:
          python-version: "3.13.5"
      - uses: actions/download-artifact@d3f86a106a0bac45b974a628896c90dbdf5c8093
        with:
          name: phone-host-${{ github.run_id }}-${{ github.run_attempt }}
          path: .ci/phone-evidence/host
      - uses: actions/download-artifact@d3f86a106a0bac45b974a628896c90dbdf5c8093
        with:
          name: phone-ha-${{ github.run_id }}-${{ github.run_attempt }}
          path: .ci/phone-evidence/ha
      - name: Verify both receipts and package every runtime dependency
        run: python3 scripts/ci/phone_runtime_artifact.py package --evidence .ci/phone-evidence --out .ci/phone-dist
      - uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02 # v4
        with:
          name: phone-runtime-${{ env.PHONE_SOURCE_SHA }}-${{ github.run_id }}-${{ github.run_attempt }}
          path: |
            .ci/phone-dist/*.tar.gz
            .ci/phone-dist/artifact-receipt.json
          if-no-files-found: error
          retention-days: 30
      - uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02 # v4
        if: always()
        with:
          name: phone-packaging-log-${{ github.run_id }}-${{ github.run_attempt }}
          path: /tmp/phone-runtime-artifact-*.log
          if-no-files-found: error
          retention-days: 14
scripts/ci/uxplay-kodi-source.json
scripts/ci/phone_runtime_artifact.py
scripts/host/ha_kodi_fireplace_events.py
scripts/host/ha_kodi_youtube_manifest.py
scripts/host/ha_kodi_fireplace_readiness.py
custom_components/ekf_appliances/keyboard_kodi.py
scripts/host/airplay/uxplay-kodi.patch
scripts/host/airplay/kodi_renderer.h
scripts/host/airplay/kodi_renderer.cpp
scripts/host/ha_kodi_fireplace.py
scripts/host/kodi-memory-prestart.conf
scripts/host/ha_kodi_fireplace_policy.py
scripts/host/ha_kodi_fireplace_rotation.py
scripts/host/ha_host_ambient_media.py
scripts/host/kodi_fireplaces.json
scripts/host/ha_kodi_prestart.py
scripts/host/ha_kodi_youtube_resolve.py
scripts/host/kodi/plugin.video.hayoutube/phone_pairing.py
AGENTS.md
packages/ambient_media.yaml
packages/kodi_lifecycle.yaml
docs/kodi-youtube-stock-repair.md
docs/kodi-startup-recovery.md
docs/uxplay-kodi-contract.md
docs/kodi-display-and-native-readiness.md
docs/kodi-phone-favourite.json
requirements/kodi-phone-host.txt
docs/ambient-media-selection.md
docs/kodi-phone-casting.md
tests/ekf_appliances/test_kodi_keyboard_client.py
tests/ekf_appliances/test_kodi_keyboard_provider.py
tests/ekf_appliances/test_host_kodi_power_status.py
tests/ekf_appliances/test_kodi_t9_contract.py
tests/ekf_appliances/test_kodi_text_bridge.py
tests/kodi_fireplace_ha/test_phone_power_contract.py
tests/kodi_fireplace/test_phone_native_lifecycle.py
tests/kodi_fireplace/test_phone_cast_host.py
tests/kodi_fireplace/test_phone_review_regressions.py
tests/kodi_fireplace/test_phone_native_backend.py
tests/kodi_fireplace/test_phone_cast_prepare.py
tests/kodi_fireplace/test_phone_cast_backend.py
tests/kodi_fireplace/test_phone_cast_adapter.py
tests/kodi_fireplace/test_phone_real_fireplace.py
tests/kodi_fireplace/test_phone_isolated_dependency.py
tests/kodi_fireplace/phone_endpoint_fixture.py
tests/kodi_fireplace/test_phone_bridge.py
tests/kodi_fireplace/test_phone_pairing_ui.py
tests/kodi_fireplace/test_phone_http.py
tests/kodi_fireplace/test_phone_bundle_import.py
tests/kodi_fireplace/test_phone_artifact_gate.py
tests/kodi_fireplace/test_phone_isolated_runtime.py
tests/kodi_fireplace/phone_installation_fixture.py
tests/kodi_fireplace/test_kodi_prestart.py
tests/kodi_fireplace/test_phone_completed_review.py
tests/kodi_fireplace/test_phone_final_boundaries.py
tests/kodi_fireplace/test_phone_cast_upstream.py
tests/kodi_fireplace/test_phone_native_boundaries.py
tests/kodi_fireplace/test_phone_coordinator.py
tests/kodi_fireplace/test_phone_power.py
tests/kodi_fireplace/test_phone_cast.py
tests/kodi_fireplace/test_phone_fireplace_seam.py
tests/kodi_fireplace/test_phone_bridge_client.py
tests/kodi_fireplace/test_phone_native_events.py
tests/kodi_fireplace/test_ambient_order.py

exec
/bin/bash -lc "rg -n 'homeassistant|jsonpath|xmltodict|requirements|skip_pip|rest|receipt|ha_tests' tests/kodi_fireplace_ha scripts/ci/phone_runtime_artifact.py tests/kodi_fireplace/test_phone_artifact_gate.py requirements .github/workflows
ls -la /home/ultra/.local/bin/rdc /home/ultra/.venvs /home/ultra/.config/rdc /home/ultra/.codex/skills 2>/dev/null
rg --files /home/ultra/.codex/skills /home/ultra/.agents/skills | rg 'rdc|remote|review'
sed -n '1,260p' tests/kodi_fireplace_ha/test_phone_power_contract.py
rg --files tests/kodi_fireplace_ha
sed -n '1,240p' tests/kodi_fireplace_ha/test_fireplace_script.py" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
 exited 2 in 0ms:
tests/kodi_fireplace/test_phone_artifact_gate.py:26:    """The package job must consume two complete receipts for this source and run."""
tests/kodi_fireplace/test_phone_artifact_gate.py:44:    def receipt(self, kind: str) -> dict:
tests/kodi_fireplace/test_phone_artifact_gate.py:45:        # These synthetic rows exercise the gate, never serve as actual CI receipts.
tests/kodi_fireplace/test_phone_artifact_gate.py:49:            "schema": "phone-ci-receipt/v1",
tests/kodi_fireplace/test_phone_artifact_gate.py:68:            else {"python": "3.14.0", "homeassistant": artifact.HA_VERSION},
tests/kodi_fireplace/test_phone_artifact_gate.py:71:    def test_matching_host_and_native_receipts_are_accepted(self) -> None:
tests/kodi_fireplace/test_phone_artifact_gate.py:74:                artifact.validate_receipt(
tests/kodi_fireplace/test_phone_artifact_gate.py:75:                    self.receipt(kind), kind, self.manifest, self.context
tests/kodi_fireplace/test_phone_artifact_gate.py:94:                artifact.validate_receipt(
tests/kodi_fireplace/test_phone_artifact_gate.py:95:                    self.receipt("host") | change, "host", self.manifest, self.context
tests/kodi_fireplace/test_phone_artifact_gate.py:98:    def test_receipts_from_another_commit_tree_run_or_attempt_are_rejected(
tests/kodi_fireplace/test_phone_artifact_gate.py:103:                artifact.validate_receipt(
tests/kodi_fireplace/test_phone_artifact_gate.py:104:                    self.receipt("host") | {key: "other"},
tests/kodi_fireplace/test_phone_artifact_gate.py:110:    def test_changed_source_bytes_or_executable_mode_invalidate_receipts(self) -> None:
tests/kodi_fireplace/test_phone_artifact_gate.py:115:                artifact.validate_receipt(
tests/kodi_fireplace/test_phone_artifact_gate.py:116:                    self.receipt("host"), "host", changed, self.context
tests/kodi_fireplace/test_phone_artifact_gate.py:120:        missing = self.receipt("host")
tests/kodi_fireplace/test_phone_artifact_gate.py:123:        invalid_count = self.receipt("host")
tests/kodi_fireplace/test_phone_artifact_gate.py:127:                artifact.validate_receipt(value, "host", self.manifest, self.context)
tests/kodi_fireplace/test_phone_artifact_gate.py:132:            ("ha", {"python": "3.13.5", "homeassistant": artifact.HA_VERSION}),
tests/kodi_fireplace/test_phone_artifact_gate.py:133:            ("ha", {"python": "3.14.0", "homeassistant": "2026.8.0"}),
tests/kodi_fireplace/test_phone_artifact_gate.py:139:                artifact.validate_receipt(
tests/kodi_fireplace/test_phone_artifact_gate.py:140:                    self.receipt(kind) | {"versions": versions},
scripts/ci/phone_runtime_artifact.py:91:    "requirements/kodi-phone-host.txt",
scripts/ci/phone_runtime_artifact.py:217:    actual_ha = importlib.metadata.version("homeassistant")
scripts/ci/phone_runtime_artifact.py:218:    require(actual_ha == HA_VERSION, "wrong_native_homeassistant")
scripts/ci/phone_runtime_artifact.py:219:    return {"python": version, "homeassistant": actual_ha}
scripts/ci/phone_runtime_artifact.py:222:def receipt(kind: str, destination: Path) -> None:
scripts/ci/phone_runtime_artifact.py:246:        "schema": "phone-ci-receipt/v1",
scripts/ci/phone_runtime_artifact.py:267:    (destination / (kind + "-receipt.json")).write_bytes(json_bytes(value))
scripts/ci/phone_runtime_artifact.py:291:def validate_receipt(
scripts/ci/phone_runtime_artifact.py:296:        "schema": "phone-ci-receipt/v1",
scripts/ci/phone_runtime_artifact.py:314:        "receipt_source_or_result_mismatch",
scripts/ci/phone_runtime_artifact.py:321:        "receipt_test_count_invalid",
scripts/ci/phone_runtime_artifact.py:325:        "receipt_module_missing",
scripts/ci/phone_runtime_artifact.py:330:        "receipt_module_count_invalid",
scripts/ci/phone_runtime_artifact.py:334:        require(versions.get("python") == HOST_PYTHON, "receipt_host_python_mismatch")
scripts/ci/phone_runtime_artifact.py:338:            and versions.get("homeassistant") == HA_VERSION,
scripts/ci/phone_runtime_artifact.py:339:            "receipt_native_ha_mismatch",
scripts/ci/phone_runtime_artifact.py:394:    receipts = [
scripts/ci/phone_runtime_artifact.py:431:    receipts.append(upstream)
scripts/ci/phone_runtime_artifact.py:452:    receipts.append(
scripts/ci/phone_runtime_artifact.py:460:    return files, receipts
scripts/ci/phone_runtime_artifact.py:563:    """Bind both genuine receipts to one self-contained runtime archive."""
scripts/ci/phone_runtime_artifact.py:569:        receipt_path = evidence / kind / (kind + "-receipt.json")
scripts/ci/phone_runtime_artifact.py:571:        value = json.loads(receipt_path.read_bytes())
scripts/ci/phone_runtime_artifact.py:576:        validate_receipt(value, kind, manifest, context)
scripts/ci/phone_runtime_artifact.py:577:        files["evidence/" + kind + "-receipt.json"] = (receipt_path.read_bytes(), 0o644)
scripts/ci/phone_runtime_artifact.py:578:    dependencies_files, dependency_receipts = dependencies()
scripts/ci/phone_runtime_artifact.py:581:    files["evidence/dependencies.json"] = (json_bytes(dependency_receipts), 0o644)
scripts/ci/phone_runtime_artifact.py:618:        "homeassistant": HA_VERSION,
scripts/ci/phone_runtime_artifact.py:620:    (destination / "artifact-receipt.json").write_bytes(json_bytes(proof))
scripts/ci/phone_runtime_artifact.py:621:    print(json.dumps(proof, sort_keys=True))  # noqa: T201 - public exact-artifact receipt, no runtime configuration.
scripts/ci/phone_runtime_artifact.py:628:    tests = sub.add_parser("receipt")
scripts/ci/phone_runtime_artifact.py:635:    if args.command == "receipt":
scripts/ci/phone_runtime_artifact.py:636:        receipt(args.kind, args.out)
.github/workflows/kodi-fireplace.yml:60:          # Exact requirements of the REST component in the pinned HA version.
.github/workflows/kodi-fireplace.yml:62:            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
.github/workflows/remote-routing.yml:75:          python3 -m pip install -r requirements/remote-routing-ci.txt
.github/workflows/discover-fireplace-media.yml:93:      - name: Keep the candidate queue and run receipt
.github/workflows/discover-fireplace-media.yml:201:          receipt = queue["last_run"]
.github/workflows/discover-fireplace-media.yml:202:          assert receipt["status"] == "completed" and receipt["full_media_downloaded"] is False
.github/workflows/discover-fireplace-media.yml:203:          assert receipt["source_sha"] == os.environ["GITHUB_SHA"] and str(receipt["run_id"]) == os.environ["GITHUB_RUN_ID"]
.github/workflows/build-uxplay-kodi.yml:70:          printf '{"status":"started","deployable":false}\n' > "$UXPLAY_OUTPUT/receipt.json"
.github/workflows/build-uxplay-kodi.yml:101:              raise ValueError("Unexpected packaged interface restriction")
.github/workflows/build-uxplay-kodi.yml:107:          receipt = {
.github/workflows/build-uxplay-kodi.yml:115:          (output / "avahi-config-check.json").write_text(json.dumps(receipt, indent=2) + "\n")
.github/workflows/build-uxplay-kodi.yml:116:          print(json.dumps(receipt), flush=True)
.github/workflows/build-uxplay-kodi.yml:175:          receipt = {
.github/workflows/build-uxplay-kodi.yml:183:          (output / "receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
.github/workflows/build-uxplay-kodi.yml:208:          receipt_path = output / "receipt.json"
.github/workflows/build-uxplay-kodi.yml:209:          receipt = json.loads(receipt_path.read_text())
.github/workflows/build-uxplay-kodi.yml:215:          receipt.update({
.github/workflows/build-uxplay-kodi.yml:226:          receipt_path.write_text(json.dumps(receipt, indent=2) + "\n")
.github/workflows/build-uxplay-kodi.yml:228:          print("Binary SHA256:", receipt["binary"]["sha256"], flush=True)
.github/workflows/build-uxplay-kodi.yml:256:          receipt = Path(os.environ["UXPLAY_OUTPUT"]) / "receipt.json"
.github/workflows/build-uxplay-kodi.yml:257:          value = json.loads(receipt.read_text())
.github/workflows/build-uxplay-kodi.yml:262:          receipt.write_text(json.dumps(value, indent=2) + "\n")
.github/workflows/plant-care.yml:41:          python3 -m pip install -r requirements/remote-routing-ci.txt
.github/workflows/kodi-phone-artifact.yml:12:      - "requirements/kodi-phone-host.txt"
.github/workflows/kodi-phone-artifact.yml:26:      - "requirements/kodi-phone-host.txt"
.github/workflows/kodi-phone-artifact.yml:53:        run: python3 scripts/ci/phone_runtime_artifact.py receipt host --out .ci/phone/host
.github/workflows/kodi-phone-artifact.yml:92:          # Exact requirements of the REST component in the pinned HA version.
.github/workflows/kodi-phone-artifact.yml:94:            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
.github/workflows/kodi-phone-artifact.yml:96:        run: python3 scripts/ci/phone_runtime_artifact.py receipt ha --out .ci/phone/ha
.github/workflows/kodi-phone-artifact.yml:134:      - name: Verify both receipts and package every runtime dependency
.github/workflows/kodi-phone-artifact.yml:141:            .ci/phone-dist/artifact-receipt.json
.github/workflows/vacuum-voice.yml:38:          python3 -m pip install 'ruff==0.15.13' 'homeassistant==2026.9.3'
.github/workflows/evening-scene.yml:50:          from homeassistant.core import HomeAssistant
.github/workflows/evening-scene.yml:51:          from homeassistant.components.script.config import SCRIPT_ENTITY_SCHEMA
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:13:from homeassistant import loader
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:14:from homeassistant.core import Context, HomeAssistant, SupportsResponse
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:15:from homeassistant.exceptions import HomeAssistantError
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:16:from homeassistant.helpers import config_validation as cv
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:17:from homeassistant.helpers import frame
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:18:from homeassistant.helpers.script import Script
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:19:from homeassistant.helpers.template import Template
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:50:            ("rest_command", "host_ambient_media_order"),
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:83:        if name == "rest_command.host_ambient_media_order":
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:86:            payload = self.package["rest_command"]["host_ambient_media_order"][
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:114:                "rest_command.host_ambient_media_order",
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:143:                ["todo.get_items", "rest_command.host_ambient_media_order"],
tests/kodi_fireplace_ha/test_living_room_fireplace.py:16:from homeassistant import loader
tests/kodi_fireplace_ha/test_living_room_fireplace.py:17:from homeassistant.core import Context, HomeAssistant, State, SupportsResponse
tests/kodi_fireplace_ha/test_living_room_fireplace.py:18:from homeassistant.exceptions import HomeAssistantError
tests/kodi_fireplace_ha/test_living_room_fireplace.py:19:from homeassistant.helpers import config_validation as cv
tests/kodi_fireplace_ha/test_living_room_fireplace.py:20:from homeassistant.helpers import frame
tests/kodi_fireplace_ha/test_living_room_fireplace.py:21:from homeassistant.helpers.entity import Entity
tests/kodi_fireplace_ha/test_living_room_fireplace.py:22:from homeassistant.helpers.script import Script, script_stack_cv
tests/kodi_fireplace_ha/test_living_room_fireplace.py:23:from homeassistant.helpers.template import Template
tests/kodi_fireplace_ha/test_living_room_fireplace.py:24:from homeassistant.helpers.trace import trace_clear, trace_get
tests/kodi_fireplace_ha/test_living_room_fireplace.py:25:from homeassistant.util import dt as dt_util
tests/kodi_fireplace_ha/test_living_room_fireplace.py:125:        self.rest_status = 200
tests/kodi_fireplace_ha/test_living_room_fireplace.py:126:        self.rest_overrides = {}
tests/kodi_fireplace_ha/test_living_room_fireplace.py:156:            ("homeassistant", "update_entity"),
tests/kodi_fireplace_ha/test_living_room_fireplace.py:171:                "rest_command",
tests/kodi_fireplace_ha/test_living_room_fireplace.py:182:            "rest_command.host_kodi_fireplace": self.start_playback,
tests/kodi_fireplace_ha/test_living_room_fireplace.py:183:            "rest_command.host_kodi_fireplace_preflight": self.preflight,
tests/kodi_fireplace_ha/test_living_room_fireplace.py:184:            "rest_command.host_kodi_fireplace_control": self.control,
tests/kodi_fireplace_ha/test_living_room_fireplace.py:185:            "homeassistant.update_entity": self.refresh_readiness,
tests/kodi_fireplace_ha/test_living_room_fireplace.py:248:        payload = self.package["rest_command"]["host_kodi_fireplace"]["payload"]
tests/kodi_fireplace_ha/test_living_room_fireplace.py:262:            **self.rest_overrides,
tests/kodi_fireplace_ha/test_living_room_fireplace.py:268:        return {"status": self.rest_status, "content": response}
tests/kodi_fireplace_ha/test_living_room_fireplace.py:378:            if action == "rest_command.host_kodi_fireplace"
tests/kodi_fireplace_ha/test_living_room_fireplace.py:396:            ("homeassistant.update_entity", {"entity_id": [READINESS]}),
tests/kodi_fireplace_ha/test_living_room_fireplace.py:398:            "A valid REST receipt must reach the independent HA readback",
tests/kodi_fireplace_ha/test_living_room_fireplace.py:409:            ["rest_command.host_kodi_fireplace_preflight"],
tests/kodi_fireplace_ha/test_living_room_fireplace.py:421:            ["rest_command.host_kodi_fireplace_preflight"],
tests/kodi_fireplace_ha/test_living_room_fireplace.py:450:                    ("rest_command.host_kodi_fireplace_control", {"action": action}),
tests/kodi_fireplace_ha/test_living_room_fireplace.py:484:                if call[0] != "rest_command.host_kodi_fireplace_preflight"
tests/kodi_fireplace_ha/test_living_room_fireplace.py:487:                ("homeassistant.update_entity", {"entity_id": [PROJECTOR]}),
tests/kodi_fireplace_ha/test_living_room_fireplace.py:490:                    "rest_command.host_kodi_fireplace",
tests/kodi_fireplace_ha/test_living_room_fireplace.py:493:                ("homeassistant.update_entity", {"entity_id": [READINESS]}),
tests/kodi_fireplace_ha/test_living_room_fireplace.py:524:                ("homeassistant.update_entity", {"entity_id": [PROJECTOR]}),
tests/kodi_fireplace_ha/test_living_room_fireplace.py:547:            self.assertLogs("homeassistant.helpers.entity", level="ERROR"),
tests/kodi_fireplace_ha/test_living_room_fireplace.py:561:        with self.assertLogs("homeassistant.helpers.entity", level="ERROR") as captured:
tests/kodi_fireplace_ha/test_living_room_fireplace.py:577:                if call[0] != "rest_command.host_kodi_fireplace_preflight"
tests/kodi_fireplace_ha/test_living_room_fireplace.py:579:            [("homeassistant.update_entity", {"entity_id": [PROJECTOR]})],
tests/kodi_fireplace_ha/test_living_room_fireplace.py:643:        self.rest_overrides = {"repeat": "one"}
tests/kodi_fireplace_ha/test_living_room_fireplace.py:683:    async def test_fresh_previous_request_rest_receipt_is_rejected(self) -> None:
tests/kodi_fireplace_ha/test_living_room_fireplace.py:684:        self.rest_overrides = {"request_id": "previous-command"}
tests/kodi_fireplace_ha/test_living_room_fireplace.py:689:    async def test_rest_receipt_without_advancing_time_is_rejected(self) -> None:
tests/kodi_fireplace_ha/test_living_room_fireplace.py:690:        self.rest_overrides = {"progressing": False}
tests/kodi_fireplace_ha/test_living_room_fireplace.py:697:        self.rest_overrides = {"title": title}
tests/kodi_fireplace_ha/test_living_room_fireplace.py:711:        self.rest_overrides = dict(assessment)
tests/kodi_fireplace_ha/test_living_room_fireplace.py:717:        published = self.package["rest"][0]["sensor"][0]["json_attributes"]
tests/kodi_fireplace_ha/test_living_room_fireplace.py:728:    async def test_valid_rest_receipt_cannot_hide_invalid_sensor_proof(self) -> None:
tests/kodi_fireplace_ha/test_living_room_fireplace.py:750:    async def test_valid_rest_receipt_cannot_hide_unavailable_or_stopped_sensor(
tests/kodi_fireplace_ha/test_living_room_fireplace.py:824:                        if call[0] != "rest_command.host_kodi_fireplace_preflight"
tests/kodi_fireplace_ha/test_living_room_fireplace.py:826:                    [("homeassistant.update_entity", {"entity_id": [PROJECTOR]})],
requirements/test-entity-note.txt:4:homeassistant==2026.9.3
requirements/test-entity-note.txt:5:pytest-homeassistant-custom-component==0.13.366
tests/kodi_fireplace_ha/test_fresh_status_rest.py:13:from homeassistant import loader
tests/kodi_fireplace_ha/test_fresh_status_rest.py:14:from homeassistant.components.rest import create_rest_data_from_config
tests/kodi_fireplace_ha/test_fresh_status_rest.py:15:from homeassistant.components.rest.schema import CONFIG_SCHEMA
tests/kodi_fireplace_ha/test_fresh_status_rest.py:16:from homeassistant.core import HomeAssistant
tests/kodi_fireplace_ha/test_fresh_status_rest.py:17:from homeassistant.helpers import frame
tests/kodi_fireplace_ha/test_fresh_status_rest.py:18:from homeassistant.helpers.template import Template
tests/kodi_fireplace_ha/test_fresh_status_rest.py:35:            raw = package["rest"][0]
tests/kodi_fireplace_ha/test_fresh_status_rest.py:36:            config = CONFIG_SCHEMA({"rest": package["rest"]})["rest"][0]
tests/kodi_fireplace_ha/test_fresh_status_rest.py:74:                rest = create_rest_data_from_config(hass, config)
tests/kodi_fireplace_ha/test_fresh_status_rest.py:75:                await rest.async_update()
tests/kodi_fireplace_ha/test_fresh_status_rest.py:76:                self.assertIsNone(rest.last_exception)
tests/kodi_fireplace_ha/test_fresh_status_rest.py:77:                proof = json.loads(rest.data)
requirements/remote-routing-ci.txt:3:homeassistant==2026.9.3
requirements/remote-routing-ci.txt:13:# HA command_line and rest imports used by the feedback freshness contracts.
requirements/remote-routing-ci.txt:14:jsonpath-python==1.1.6
requirements/remote-routing-ci.txt:15:xmltodict==1.0.4
.github/workflows/lint.yml:22:            cache-dependency-path: "requirements/dev.txt"
.github/workflows/lint.yml:24:        - name: "Install requirements"
.github/workflows/lint.yml:25:          run: python3 -m pip install -r requirements/dev.txt
.github/workflows/desktop-integration.yml:13:      - requirements/desktop-integration-ci.txt
.github/workflows/desktop-integration.yml:35:      - requirements/desktop-integration-ci.txt
.github/workflows/desktop-integration.yml:73:          python3 -m pip install -r requirements/desktop-integration-ci.txt
requirements/test.txt:2:-r ../submodules/home-generative-agent/requirements/test.txt
.github/workflows/audit-fireplace-media.yml:57:      - name: Preserve receipts and bounded review media
requirements/dev.txt:1:# Development requirements (editor / lint / local dev tools, etc.)
tests/kodi_fireplace_ha/test_phone_power_contract.py:20:from homeassistant import bootstrap, config_entries, loader
tests/kodi_fireplace_ha/test_phone_power_contract.py:21:from homeassistant.components.websocket_api import commands
tests/kodi_fireplace_ha/test_phone_power_contract.py:22:from homeassistant.core import Context, HomeAssistant
tests/kodi_fireplace_ha/test_phone_power_contract.py:23:from homeassistant.helpers import service
tests/kodi_fireplace_ha/test_phone_power_contract.py:24:from homeassistant.helpers.entity import Entity
tests/kodi_fireplace_ha/test_phone_power_contract.py:25:from homeassistant.helpers.json import ExtendedJSONEncoder
tests/kodi_fireplace_ha/test_phone_power_contract.py:26:from homeassistant.helpers.template import Template
requirements/desktop-integration-ci.txt:2:homeassistant==2026.9.3
/home/ultra/.codex/skills:
total 16
drwxrwxr-x  4 ultra ultra 4096 Nov 25 02:28 .
drwxrwxr-x 14 ultra ultra 4096 Dec  6 19:41 ..
drwxrwxr-x  7 ultra ultra 4096 Oct 23 12:17 .system
lrwxrwxrwx  1 ultra ultra   51 Nov  1 17:55 adversarial-verification -> /home/ultra/.agents/skills/adversarial-verification
lrwxrwxrwx  1 ultra ultra   52 Nov  1 17:55 agent-browser-concurrency -> /home/ultra/.agents/skills/agent-browser-concurrency
lrwxrwxrwx  1 ultra ultra   50 Nov  1 17:55 ai-review-before-commit -> /home/ultra/.agents/skills/ai-review-before-commit
lrwxrwxrwx  1 ultra ultra   44 Nov  1 17:55 anti-wedge-review -> /home/ultra/.agents/skills/anti-wedge-review
lrwxrwxrwx  1 ultra ultra   41 Nov  1 17:55 atomic-commits -> /home/ultra/.agents/skills/atomic-commits
lrwxrwxrwx  1 ultra ultra   42 Nov  1 17:55 autonomous-mode -> /home/ultra/.agents/skills/autonomous-mode
lrwxrwxrwx  1 ultra ultra   50 Nov  1 17:55 bump-version-on-release -> /home/ultra/.agents/skills/bump-version-on-release
lrwxrwxrwx  1 ultra ultra   40 Nov  1 17:55 ci-gate-suite -> /home/ultra/.agents/skills/ci-gate-suite
lrwxrwxrwx  1 ultra ultra   42 Nov  1 17:55 comment-hygiene -> /home/ultra/.agents/skills/comment-hygiene
lrwxrwxrwx  1 ultra ultra   50 Nov  1 17:55 dead-code-investigation -> /home/ultra/.agents/skills/dead-code-investigation
lrwxrwxrwx  1 ultra ultra   54 Nov  1 17:55 decision-request-discipline -> /home/ultra/.agents/skills/decision-request-discipline
lrwxrwxrwx  1 ultra ultra   53 Nov  1 17:55 deferred-findings-tracking -> /home/ultra/.agents/skills/deferred-findings-tracking
lrwxrwxrwx  1 ultra ultra   53 Nov  1 17:55 delegate-work-to-subagents -> /home/ultra/.agents/skills/delegate-work-to-subagents
lrwxrwxrwx  1 ultra ultra   52 Nov  1 17:55 dependency-version-ranges -> /home/ultra/.agents/skills/dependency-version-ranges
lrwxrwxrwx  1 ultra ultra   47 Nov  1 17:55 file-header-comments -> /home/ultra/.agents/skills/file-header-comments
lrwxrwxrwx  1 ultra ultra   42 Nov  1 17:55 gan-critic-loop -> /home/ultra/.agents/skills/gan-critic-loop
lrwxrwxrwx  1 ultra ultra   37 Nov  1 17:55 gh-graphql -> /home/ultra/.agents/skills/gh-graphql
lrwxrwxrwx  1 ultra ultra   49 Nov  1 17:55 git-merge-syntax-aware -> /home/ultra/.agents/skills/git-merge-syntax-aware
lrwxrwxrwx  1 ultra ultra   39 Nov  1 17:55 git-workflow -> /home/ultra/.agents/skills/git-workflow
lrwxrwxrwx  1 ultra ultra   43 Nov  1 17:55 global-git-hooks -> /home/ultra/.agents/skills/global-git-hooks
lrwxrwxrwx  1 ultra ultra   41 Nov  1 17:55 help-docs-sync -> /home/ultra/.agents/skills/help-docs-sync
lrwxrwxrwx  1 ultra ultra   47 Nov  1 17:55 idempotent-bootstrap -> /home/ultra/.agents/skills/idempotent-bootstrap
lrwxrwxrwx  1 ultra ultra   45 Nov  1 17:55 lazy-heavy-imports -> /home/ultra/.agents/skills/lazy-heavy-imports
lrwxrwxrwx  1 ultra ultra   46 Nov  1 17:55 learn-from-feedback -> /home/ultra/.agents/skills/learn-from-feedback
lrwxrwxrwx  1 ultra ultra   53 Nov  1 17:55 message-scope-verification -> /home/ultra/.agents/skills/message-scope-verification
lrwxrwxrwx  1 ultra ultra   41 Nov  1 17:55 model-fallback -> /home/ultra/.agents/skills/model-fallback
lrwxrwxrwx  1 ultra ultra   33 Nov  1 17:55 naming -> /home/ultra/.agents/skills/naming
lrwxrwxrwx  1 ultra ultra   47 Nov  1 17:55 no-npx-direct-binary -> /home/ultra/.agents/skills/no-npx-direct-binary
lrwxrwxrwx  1 ultra ultra   49 Nov  1 17:55 no-type-escape-hatches -> /home/ultra/.agents/skills/no-type-escape-hatches
lrwxrwxrwx  1 ultra ultra   42 Nov  1 17:55 pre-commit-gate -> /home/ultra/.agents/skills/pre-commit-gate
lrwxrwxrwx  1 ultra ultra   49 Nov  1 17:55 promise-durable-action -> /home/ultra/.agents/skills/promise-durable-action
lrwxrwxrwx  1 ultra ultra   41 Nov  1 17:55 push-regularly -> /home/ultra/.agents/skills/push-regularly
drwx------  2 ultra ultra 4096 Nov 25 02:28 qa-cli
lrwxrwxrwx  1 ultra ultra   51 Nov  1 17:55 queued-report-durability -> /home/ultra/.agents/skills/queued-report-durability
lrwxrwxrwx  1 ultra ultra   40 Nov  1 17:55 result-report -> /home/ultra/.agents/skills/result-report
lrwxrwxrwx  1 ultra ultra   30 Oct 28 07:51 rig -> /home/ultra/.agents/skills/rig
lrwxrwxrwx  1 ultra ultra   51 Nov  1 17:55 rig-detached-claude-code -> /home/ultra/.agents/skills/rig-detached-claude-code
lrwxrwxrwx  1 ultra ultra   45 Nov  1 17:55 rig-detached-codex -> /home/ultra/.agents/skills/rig-detached-codex
lrwxrwxrwx  1 ultra ultra   43 Nov  1 17:55 rig-detached-omp -> /home/ultra/.agents/skills/rig-detached-omp
lrwxrwxrwx  1 ultra ultra   48 Nov  1 17:55 rig-detached-opencode -> /home/ultra/.agents/skills/rig-detached-opencode
lrwxrwxrwx  1 ultra ultra   41 Nov  1 17:55 runpod-offload -> /home/ultra/.agents/skills/runpod-offload
lrwxrwxrwx  1 ultra ultra   42 Nov  1 17:55 secret-scanning -> /home/ultra/.agents/skills/secret-scanning
lrwxrwxrwx  1 ultra ultra   52 Nov  1 17:55 self-registering-commands -> /home/ultra/.agents/skills/self-registering-commands
lrwxrwxrwx  1 ultra ultra   47 Nov  1 17:55 semantic-code-search -> /home/ultra/.agents/skills/semantic-code-search
lrwxrwxrwx  1 ultra ultra   33 Nov  1 17:55 serena -> /home/ultra/.agents/skills/serena
lrwxrwxrwx  1 ultra ultra   52 Nov  1 17:55 shared-util-single-source -> /home/ultra/.agents/skills/shared-util-single-source
lrwxrwxrwx  1 ultra ultra   43 Nov  1 17:55 shell-exit-codes -> /home/ultra/.agents/skills/shell-exit-codes
lrwxrwxrwx  1 ultra ultra   41 Nov  1 17:55 shell-timeouts -> /home/ultra/.agents/skills/shell-timeouts
lrwxrwxrwx  1 ultra ultra   55 Nov  1 17:55 single-file-live-symlink-cli -> /home/ultra/.agents/skills/single-file-live-symlink-cli
lrwxrwxrwx  1 ultra ultra   37 Nov  1 17:55 slop-check -> /home/ultra/.agents/skills/slop-check
lrwxrwxrwx  1 ultra ultra   42 Nov  1 17:55 smallest-change -> /home/ultra/.agents/skills/smallest-change
lrwxrwxrwx  1 ultra ultra   50 Nov  1 17:55 specs-are-authoritative -> /home/ultra/.agents/skills/specs-are-authoritative
lrwxrwxrwx  1 ultra ultra   51 Nov  1 17:55 strict-ticket-discipline -> /home/ultra/.agents/skills/strict-ticket-discipline
lrwxrwxrwx  1 ultra ultra   48 Nov  1 17:55 structured-exit-codes -> /home/ultra/.agents/skills/structured-exit-codes
lrwxrwxrwx  1 ultra ultra   47 Nov  1 17:55 systematic-debugging -> /home/ultra/.agents/skills/systematic-debugging
lrwxrwxrwx  1 ultra ultra   52 Nov  1 17:55 task-completion-selfcheck -> /home/ultra/.agents/skills/task-completion-selfcheck
lrwxrwxrwx  1 ultra ultra   40 Nov  1 17:55 tdd-red-first -> /home/ultra/.agents/skills/tdd-red-first
lrwxrwxrwx  1 ultra ultra   42 Nov  1 17:55 test-discipline -> /home/ultra/.agents/skills/test-discipline
lrwxrwxrwx  1 ultra ultra   40 Nov  1 17:55 unused-params -> /home/ultra/.agents/skills/unused-params
lrwxrwxrwx  1 ultra ultra   45 Nov  1 17:55 visual-proof-cycle -> /home/ultra/.agents/skills/visual-proof-cycle
lrwxrwxrwx  1 ultra ultra   57 Nov  1 17:55 web-page-reading-agent-browser -> /home/ultra/.agents/skills/web-page-reading-agent-browser
lrwxrwxrwx  1 ultra ultra   45 Nov  1 17:55 worktree-base-trap -> /home/ultra/.agents/skills/worktree-base-trap
lrwxrwxrwx  1 ultra ultra   51 Nov  1 17:55 worktree-via-project-cli -> /home/ultra/.agents/skills/worktree-via-project-cli
lrwxrwxrwx  1 ultra ultra   41 Nov  1 17:55 yagni-kiss-dry -> /home/ultra/.agents/skills/yagni-kiss-dry
/home/ultra/.agents/skills/review/SKILL.md
/home/ultra/.agents/skills/ai-review-before-commit/SKILL.md
/home/ultra/.agents/skills/anti-wedge-review/SKILL.md
# Copyright (C) 2026 alex-mextner
# Native HA uses IsolatedAsyncioTestCase; unittest assertions remain active under -O.
"""Run the phone power contract against real Home Assistant message machinery."""

from __future__ import annotations

import asyncio
import json
import logging
import sys
import tempfile
import time
import traceback
import unittest
from collections import deque
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from homeassistant import bootstrap, config_entries, loader
from homeassistant.components.websocket_api import commands
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import service
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.json import ExtendedJSONEncoder
from homeassistant.helpers.template import Template

HOST = Path(__file__).resolve().parents[2] / "scripts/host"
sys.path.insert(0, str(HOST))
import ha_youtube_cast_power as power  # noqa: E402 - standalone discovery


class Connection:
    """Capture actual serialized HA responses without a real network listener."""

    def __init__(self) -> None:
        self.user = SimpleNamespace(is_admin=True)
        self.logger = logging.getLogger("phone-native-contract")
        self.subscriptions = {}
        self.messages = []
        self.exceptions = []
        self.updated = asyncio.Event()

    def context(self, _message) -> Context:
        return Context()

    def send_message(self, message) -> None:
        value = json.loads(message) if isinstance(message, str) else message
        self.messages.append(json.loads(json.dumps(value, cls=ExtendedJSONEncoder)))
        self.updated.set()

    def send_result(self, identity, result=None) -> None:
        self.send_message(
            {"id": identity, "type": "result", "success": True, "result": result}
        )

    def send_error(self, identity, code, message, **_options: Any) -> None:
        self.send_message(
            {
                "id": identity,
                "type": "result",
                "success": False,
                "error": {"code": code, "message": message},
            }
        )

    def async_handle_exception(self, message, error) -> None:
        self.exceptions.append("".join(traceback.format_exception(error)))
        self.send_error(message["id"], "unexpected", type(error).__name__)

    async def wait_for(self, identity: int) -> None:
        async with asyncio.timeout(5):
            while not any(
                row.get("id") == identity and row.get("type") == "result"
                for row in self.messages
            ):
                self.updated.clear()
                await self.updated.wait()


class Projector(Entity):
    """Fake the appliance only; HA entity services supply and publish context."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.entity_id = power.PROJECTOR
        self._attr_state = "off"
        self._attr_extra_state_attributes = {
            "power_intent_revision": "before",
            "last_power_intent": False,
            "power_sync_target": None,
            "power_sync_error": None,
        }

    async def async_wake_if_current(self, expected_revision: str) -> None:
        if (
            self._attr_extra_state_attributes["power_intent_revision"]
            != expected_revision
        ):
            message = "fixture revision changed"
            raise AssertionError(message)
        self._attr_state = "playing"
        self._attr_extra_state_attributes = {
            "power_intent_revision": "accepted",
            "last_power_intent": True,
            "power_sync_target": None,
            "power_sync_error": None,
        }
        self.async_write_ha_state()
        self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "on")
        self.hass.states.async_set("sensor.kodi_service_state", "on")


class RecordedSocket:
    """Feed real HA messages to the synchronous host client without live HA."""

    def __init__(self, messages) -> None:
        self.messages = deque(
            [{"type": "auth_required"}, {"type": "auth_ok"}, *messages]
        )
        self.sent = []
        self.closed = False

    def settimeout(self, _timeout) -> None:
        pass

    def send(self, text) -> None:
        self.sent.append(json.loads(text))

    def recv(self) -> str:
        return json.dumps(self.messages.popleft())

    def close(self) -> None:
        self.closed = True


class HomeAssistantPhonePowerTests(unittest.IsolatedAsyncioTestCase):
    """Verify template values and real entity service / trigger correlation."""

    async def asyncSetUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="phone-native-ha-")
        self.hass = HomeAssistant(self.temp.name)
        loader.async_setup(self.hass)
        self.hass.config_entries = config_entries.ConfigEntries(self.hass, {})
        await loader.async_get_custom_components(self.hass)
        self.assertTrue(await bootstrap.async_load_base_functionality(self.hass))
        self.projector = Projector(self.hass)
        self.projector.async_write_ha_state()
        self.hass.states.async_set("binary_sensor.projector_hdmi_connected", "off")
        self.hass.states.async_set("sensor.kodi_service_state", "off")
        self.connection = Connection()

        async def wake(call) -> Any:
            return await service.entity_service_call(
                self.hass,
                {power.PROJECTOR: self.projector},
                "async_wake_if_current",
                call,
            )

        self.hass.services.async_register("ekf_appliances", "wake_if_current", wake)

    async def asyncTearDown(self) -> None:
        for unsubscribe in self.connection.subscriptions.values():
            unsubscribe()
        await self.hass.async_stop()
        self.temp.cleanup()

    def snapshot(self) -> dict[str, Any]:
        value = Template(power.SNAPSHOT_TEMPLATE, self.hass).async_render(
            parse_result=False
        )
        return json.loads(value)

    def dispatch(self, handler, message) -> None:
        # ActiveConnection normally normalizes the wire payload before dispatch.
        schema = handler._ws_schema
        handler(self.hass, self.connection, schema(message) if schema else message)

    async def wake_messages(self) -> list[dict[str, Any]]:
        self.dispatch(
            commands.handle_subscribe_trigger,
            {
                "id": 1,
                "type": "subscribe_trigger",
                "trigger": {"platform": "state", "entity_id": power.PROJECTOR},
            },
        )
        await self.connection.wait_for(1)
        self.dispatch(
            commands.handle_call_service,
            {
                "id": 2,
                "type": "call_service",
                "domain": "ekf_appliances",
                "service": "wake_if_current",
                "service_data": {"expected_revision": "before"},
                "target": {"entity_id": power.PROJECTOR},
                "return_response": False,
            },
        )
        await self.connection.wait_for(2)
        await self.hass.async_block_till_done()
        self.assertTrue(
            all(row.get("success", True) for row in self.connection.messages),
            (self.connection.messages, self.connection.exceptions),
        )
        return self.connection.messages

    async def test_real_snapshot_template_preserves_off_without_actions(self) -> None:
        before = self.hass.states.get(power.PROJECTOR)
        observed = power.parse_snapshot(self.snapshot())
        self.assertEqual(observed.revision, "before")
        self.assertFalse(observed.ready)
        self.assertIs(self.hass.states.get(power.PROJECTOR), before)

    async def _assert_wake_order(self, *, result_first: bool) -> None:
        messages = await self.wake_messages()
        acknowledgement = next(
            row for row in messages if row.get("id") == 1 and row["type"] == "result"
        )
        event = next(row for row in messages if row["type"] == "event")
        result = next(row for row in messages if row.get("id") == 2)
        state = event["event"]["variables"]["trigger"]["to_state"]
        self.assertEqual(state["context"]["id"], result["result"]["context"]["id"])
        self.assertEqual(state["attributes"]["power_intent_revision"], "accepted")
        ordered = [result, event] if result_first else [event, result]
        socket = RecordedSocket([acknowledgement, *ordered])
        snapshot = self.snapshot()
        gate = power.PowerGate(
            "synthetic-token",
            http=lambda _deadline: snapshot,
            connect=lambda _timeout: socket,
        )
        ready = gate.wake_if_current("before", time.monotonic() + 5)
        self.assertTrue(ready.ready)
        self.assertEqual(ready.revision, "accepted")
        self.assertTrue(socket.closed)
        self.assertEqual(socket.sent[-1]["service"], "wake_if_current")

    async def test_real_result_before_trigger_is_correlated(self) -> None:
        await self._assert_wake_order(result_first=True)

    async def test_real_trigger_before_result_is_correlated(self) -> None:
        await self._assert_wake_order(result_first=False)
tests/kodi_fireplace_ha/test_living_room_fireplace.py
tests/kodi_fireplace_ha/__init__.py
tests/kodi_fireplace_ha/test_phone_power_contract.py
tests/kodi_fireplace_ha/test_fresh_status_rest.py
tests/kodi_fireplace_ha/test_guinea_pig_playback.py
sed: can't read tests/kodi_fireplace_ha/test_fireplace_script.py: No such file or directory

exec
/bin/bash -lc "sed -n '1,150p' tests/kodi_fireplace_ha/test_fresh_status_rest.py
sed -n '1,120p' scripts/ci/phone_runtime_artifact.py
sed -n '185,285p' scripts/ci/phone_runtime_artifact.py
sed -n '1,160p' tests/kodi_fireplace/test_phone_artifact_gate.py
cat requirements/remote-routing-ci.txt
ls -d .venv* /tmp/*ha* /tmp/*ambient* /home/ultra/work/ha-ambient-review-20261206/.venv* 2>/dev/null
command -v python3
command -v uv
rg -n 'rdc|remote review' /home/ultra/.agents/skills/ai-review-before-commit/SKILL.md /home/ultra/.agents/skills/review/SKILL.md AGENTS.md" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
 succeeded in 0ms:
# Copyright (c) 2026 alex-mextner
"""Validate the real YAML with HA's native REST schema and HTTP transport."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from aiohttp import web
from homeassistant import loader
from homeassistant.components.rest import create_rest_data_from_config
from homeassistant.components.rest.schema import CONFIG_SCHEMA
from homeassistant.core import HomeAssistant
from homeassistant.helpers import frame
from homeassistant.helpers.template import Template
from test_living_room_fireplace import load_package

ROOT = Path(__file__).resolve().parents[2]


class FreshRestTransportTests(unittest.IsolatedAsyncioTestCase):
    """One explicit sensor refresh must receive the fresh POST response itself."""

    async def test_actual_sensor_uses_bounded_status_post_with_native_ha_transport(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            hass = HomeAssistant(directory)
            loader.async_setup(hass)
            frame.async_setup(hass)
            package = load_package(ROOT / "packages/living_room_fireplace.yaml")
            raw = package["rest"][0]
            config = CONFIG_SCHEMA({"rest": package["rest"]})["rest"][0]
            calls = []

            async def status(request: web.Request) -> web.Response:
                payload = await request.text()
                calls.append((request.method, payload, dict(request.headers)))
                if request.method == "POST" and json.loads(payload) == {
                    "action": "status"
                }:
                    return web.json_response(
                        {
                            "state": "playing",
                            "owned": True,
                            "file_matches": True,
                            "progressing": True,
                            "repeat": "off",
                            "request_id": "ha-current",
                            "observed_at": datetime.now(UTC).isoformat(),
                            "error": None,
                        }
                    )
                return web.json_response(
                    {
                        "state": "unknown",
                        "progressing": False,
                        "error": "stale_observation",
                    }
                )

            app = web.Application()
            app.router.add_route("*", "/kodi/fireplace", status)
            runner = web.AppRunner(app)
            await runner.setup()
            site = web.TCPSite(runner, "127.0.0.1", 0)
            await site.start()
            try:
                port = site._server.sockets[0].getsockname()[1]
                config["resource"] = f"http://127.0.0.1:{port}/kodi/fireplace"
                rest = create_rest_data_from_config(hass, config)
                await rest.async_update()
                self.assertIsNone(rest.last_exception)
                proof = json.loads(rest.data)
                state = Template(raw["sensor"][0]["value_template"], hass).async_render(
                    {"value_json": proof}
                )
                self.assertEqual(state, "playing")
                self.assertTrue(
                    proof["owned"] and proof["file_matches"] and proof["progressing"]
                )
                self.assertEqual(len(calls), 1)
                method, payload, headers = calls[0]
                self.assertEqual(method, "POST")
                self.assertEqual(json.loads(payload), {"action": "status"})
                self.assertEqual(headers["X-HA-Host-Token"], "host_actions_token")
                self.assertEqual(headers["Content-Type"], "application/json")
                self.assertEqual(raw["timeout"], 3)
                self.assertEqual(raw["scan_interval"], 86400)
            finally:
                await runner.cleanup()
                await hass.async_stop(force=True)
# Copyright (C) 2026 alex-mextner
"""Run real hosted contracts and package their exact source/mode dependency closure."""

from __future__ import annotations

import argparse
import ast
import gzip
import hashlib
import importlib.metadata
import io
import json
import os
import platform
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import traceback
import unittest
import zipfile
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
HA_VERSION = "2026.9.3"
HOST_PYTHON = "3.13.5"
WHEEL = "websocket_client-1.8.0-py3-none-any.whl"
WHEEL_SHA256 = "17b44cc997f5c498e809b22cdf2d9c7a9e71c02c8cc2b6c56e7c2d1239bfa526"
WHEEL_URL = (
    "https://files.pythonhosted.org/packages/5a/84/44687a29792a70e111c5c477230a72c4b957d88d16141199bf9acb7537a3/"
    + WHEEL
)
UPSTREAM_REPOSITORY = "giaur500/plugin.video.ytdlpcast"
UPSTREAM_COMMIT = "d35a41e1f665570a7a8a2638377e391a476bd276"
SMARTTUBE_REPOSITORY = "primez-x/plugin.video.smarttube"
SMARTTUBE_COMMIT = "97520cdb1c37ad78a3c3346b867bfed68c12de2a"
SMARTTUBE_LICENSE = "LICENSES/GPL-2.0-only"
SMARTTUBE_LICENSE_SHA256 = (
    "39db8f9acf036595a2566ea3fe560bc7bd65d8749f088e0f4a4ef2f8a6cb4b34"
)
MAX_DEPENDENCY_BYTES = 1024 * 1024
MAX_SOURCE_BYTES = 128 * 1024
MIN_LICENSE_BYTES = 100
HOST_MODULES = (
    "ha-host-actions.py",
    "ha_host_bundle.py",
    "ha_host_ambient_media.py",
    "ha_host_dnsmasq.py",
    "ha_host_audit.py",
    "ha_host_media.py",
    "ha_host_http.py",
    "ha_host_fireplace.py",
    "ha_host_media_intent.py",
    "ha_host_airplay.py",
    "ha_host_airplay_intent.py",
    "ha_kodi_fireplace.py",
    "ha_kodi_fireplace_rotation.py",
    "ha_kodi_fireplace_policy.py",
    "ha_kodi_fireplace_readiness.py",
    "ha_kodi_fireplace_events.py",
    "ha_kodi_youtube_manifest.py",
    "ha_kodi_youtube_resolve.py",
    "kodi_fireplaces.json",
    "ha_youtube_cast.py",
    "ha_youtube_cast_backend.py",
    "ha_youtube_cast_bridge.py",
    "ha_youtube_cast_host.py",
    "ha_youtube_cast_installation.py",
    "ha_youtube_cast_installation.json",
    "ha_youtube_cast_power.py",
    "ha_youtube_cast_websocket.py",
    "ha_youtube_cast_prepare.py",
    "ha_youtube_cast_runtime.py",
    "ha_youtube_cast_service.py",
    "ha_youtube_cast_upstream.py",
    "ha_youtube_cast_upstream.json",
    "ha-host-actions.service",
    "ha-youtube-cast.service",
)
EXTRA_SOURCE = {
    "LICENSE",
    "requirements/kodi-phone-host.txt",
    "packages/living_room_fireplace.yaml",
    "packages/ambient_media.yaml",
    "scripts/ha/morskie_svinki_na_proektore.json",
    "tests/fireplace_media/fixtures/guinea-pig-playback-before.json",
    "scripts/host/guinea_pig_discover.py",
    "docs/kodi-phone-casting.md",
    "docs/kodi-phone-favourite.json",
    "scripts/ci/phone_runtime_artifact.py",
    ".github/workflows/kodi-phone-artifact.yml",
}
SOURCE_PREFIXES = (
    "scripts/host/kodi/plugin.video.hayoutube/",
    "scripts/host/kodi/service.ha.fireplace/",
    "custom_components/ekf_appliances/",
    "tests/kodi_fireplace/",
    "tests/kodi_fireplace_ha/",
)
REQUIRED_MODULES = {
    "host": {
        "test_phone_isolated_runtime",
        "test_phone_isolated_dependency",
        "test_phone_real_fireplace",
        "test_phone_cast_upstream",
        "test_airplay_coordinator",
        "test_airplay_bridge",
        "test_phone_http",
        "test_phone_artifact_gate",
    },
    "ha": {"test_phone_power_contract", "test_living_room_fireplace"},
                "source_file_mode_drift:" + relative,
            )
            digest = sha256(path.read_bytes())
        files.append(
            {"path": relative, "mode": mode, "git_blob": blob, "sha256": digest}
        )
    return {
        "schema": "phone-source-manifest/v1",
        "head": git("rev-parse", "HEAD").decode().strip(),
        "tree": git("rev-parse", "HEAD^{tree}").decode().strip(),
        "files": files,
    }


def test_ids(suite: unittest.TestSuite) -> list[str]:
    """Record every discovered test identity before the runner consumes it."""
    result = []
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            result.extend(test_ids(item))
        else:
            result.append(item.id())
    return result


def runtime_versions(kind: str) -> dict[str, str]:
    """Check real installed versions before the relevant tests execute."""
    version = platform.python_version()
    if kind == "host":
        require(version == HOST_PYTHON, "wrong_host_python")
        return {"python": version}
    require(version.startswith("3.14."), "wrong_native_ha_python")
    actual_ha = importlib.metadata.version("homeassistant")
    require(actual_ha == HA_VERSION, "wrong_native_homeassistant")
    return {"python": version, "homeassistant": actual_ha}


def receipt(kind: str, destination: Path) -> None:
    """Run the real unittest loader and runner; record their observed counts."""
    run_id, attempt = hosted_context()
    versions = runtime_versions(kind)
    destination.mkdir(parents=True, exist_ok=True)
    before = source_manifest()
    started = datetime.now(UTC).isoformat()
    timer = time.monotonic()
    directory = "tests/kodi_fireplace" if kind == "host" else "tests/kodi_fireplace_ha"
    suite = unittest.defaultTestLoader.discover(
        str(ROOT / directory), pattern="test_*.py"
    )
    identities = test_ids(suite)
    modules = dict(
        sorted(Counter(name.split(".", 1)[0] for name in identities).items())
    )
    require(
        REQUIRED_MODULES[kind] <= modules.keys(), "required_contract_module_missing"
    )
    require(len(identities) >= MIN_TESTS[kind], "incomplete_contract_discovery")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    after = source_manifest()
    unchanged = before == after
    value = {
        "schema": "phone-ci-receipt/v1",
        "kind": kind,
        "head": before["head"],
        "tree": before["tree"],
        "source_manifest_sha256": sha256(json_bytes(before)),
        "run_id": run_id,
        "run_attempt": attempt,
        "versions": versions,
        "tests": result.testsRun,
        "discovered": len(identities),
        "modules": modules,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "skips": len(result.skipped),
        "success": result.wasSuccessful() and not result.skipped and unchanged,
        "source_unchanged": unchanged,
        "started_at": started,
        "finished_at": datetime.now(UTC).isoformat(),
        "seconds": round(time.monotonic() - timer, 3),
    }
    (destination / (kind + "-source-manifest.json")).write_bytes(json_bytes(before))
    (destination / (kind + "-receipt.json")).write_bytes(json_bytes(value))
    sys.stdout.write(
        json.dumps(
            {
                key: value[key]
                for key in (
                    "kind",
                    "head",
                    "tests",
                    "failures",
                    "errors",
                    "skips",
                    "success",
                )
            }
        )
        + "\n"
    )
    require(
# Copyright (C) 2026 alex-mextner
"""Reject incomplete, stale, or altered evidence at the runtime artifact boundary."""

from __future__ import annotations

import copy
import importlib.util
import io
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "phone_runtime_artifact_gate", ROOT / "scripts/ci/phone_runtime_artifact.py"
)
artifact = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = artifact
SPEC.loader.exec_module(artifact)


class ArtifactReceiptTests(unittest.TestCase):
    """The package job must consume two complete receipts for this source and run."""

    def setUp(self) -> None:
        self.manifest = {
            "schema": "phone-source-manifest/v1",
            "head": "a" * 40,
            "tree": "b" * 40,
            "files": [
                {
                    "path": "entry.py",
                    "mode": "100755",
                    "git_blob": "c" * 40,
                    "sha256": "d" * 64,
                }
            ],
        }
        self.context = ("123", "1")

    def receipt(self, kind: str) -> dict:
        # These synthetic rows exercise the gate, never serve as actual CI receipts.
        modules = dict.fromkeys(sorted(artifact.REQUIRED_MODULES[kind]), 1)
        modules[next(iter(modules))] += artifact.MIN_TESTS[kind] - len(modules)
        return {
            "schema": "phone-ci-receipt/v1",
            "kind": kind,
            "head": self.manifest["head"],
            "tree": self.manifest["tree"],
            "source_manifest_sha256": artifact.sha256(
                artifact.json_bytes(self.manifest)
            ),
            "run_id": self.context[0],
            "run_attempt": self.context[1],
            "success": True,
            "source_unchanged": True,
            "tests": artifact.MIN_TESTS[kind],
            "discovered": artifact.MIN_TESTS[kind],
            "failures": 0,
            "errors": 0,
            "skips": 0,
            "modules": modules,
            "versions": {"python": artifact.HOST_PYTHON}
            if kind == "host"
            else {"python": "3.14.0", "homeassistant": artifact.HA_VERSION},
        }

    def test_matching_host_and_native_receipts_are_accepted(self) -> None:
        for kind in ("host", "ha"):
            with self.subTest(kind=kind):
                artifact.validate_receipt(
                    self.receipt(kind), kind, self.manifest, self.context
                )

    def test_failed_skipped_empty_or_partial_contracts_are_rejected(self) -> None:
        changes = (
            {"success": False},
            {"source_unchanged": False},
            {"failures": 1},
            {"errors": 1},
            {"skips": 1},
            {"tests": 0, "discovered": 0},
            {"discovered": 501},
            {"tests": True},
            {"success": 1},
            {"failures": False},
            {"schema": "different-schema"},
        )
        for change in changes:
            with self.subTest(change=change), self.assertRaises(RuntimeError):
                artifact.validate_receipt(
                    self.receipt("host") | change, "host", self.manifest, self.context
                )

    def test_receipts_from_another_commit_tree_run_or_attempt_are_rejected(
        self,
    ) -> None:
        for key in ("head", "tree", "run_id", "run_attempt", "source_manifest_sha256"):
            with self.subTest(key=key), self.assertRaises(RuntimeError):
                artifact.validate_receipt(
                    self.receipt("host") | {key: "other"},
                    "host",
                    self.manifest,
                    self.context,
                )

    def test_changed_source_bytes_or_executable_mode_invalidate_receipts(self) -> None:
        for field, value in (("sha256", "e" * 64), ("mode", "100644")):
            changed = copy.deepcopy(self.manifest)
            changed["files"][0][field] = value
            with self.subTest(field=field), self.assertRaises(RuntimeError):
                artifact.validate_receipt(
                    self.receipt("host"), "host", changed, self.context
                )

    def test_missing_required_module_or_invented_counts_are_rejected(self) -> None:
        missing = self.receipt("host")
        removed = missing["modules"].pop(next(iter(missing["modules"])))
        missing["modules"]["unrelated"] = removed
        invalid_count = self.receipt("host")
        invalid_count["modules"][next(iter(invalid_count["modules"]))] += 1
        for value in (missing, invalid_count):
            with self.subTest(value=value["modules"]), self.assertRaises(RuntimeError):
                artifact.validate_receipt(value, "host", self.manifest, self.context)

    def test_wrong_interpreter_or_home_assistant_version_is_rejected(self) -> None:
        for kind, versions in (
            ("host", {"python": "3.13.0"}),
            ("ha", {"python": "3.13.5", "homeassistant": artifact.HA_VERSION}),
            ("ha", {"python": "3.14.0", "homeassistant": "2026.8.0"}),
        ):
            with (
                self.subTest(kind=kind, versions=versions),
                self.assertRaises(RuntimeError),
            ):
                artifact.validate_receipt(
                    self.receipt(kind) | {"versions": versions},
                    kind,
                    self.manifest,
                    self.context,
                )

    def test_filesystem_mode_drift_cannot_enter_the_source_manifest(self) -> None:
        with tempfile.TemporaryDirectory(prefix="phone-manifest-mode-") as directory:
            root = Path(directory)
            entry = root / "entry.py"
            entry.write_bytes(b"pass\n")
            entry.chmod(0o600)
            inspections = {
                ("diff", "HEAD", "--exit-code", "--quiet"): b"",
                ("ls-files", "--stage", "-z"): b"100644 "
                + b"a" * 40
                + b" 0\tentry.py\0",
            }
            with (
                patch.object(artifact, "ROOT", root),
                patch.object(
# Home Assistant and Kodi transport match the running production container.
# Pytest versions match the isolated development checks.
homeassistant==2026.9.3
pytest==9.2.0
pytest-asyncio==1.5.0
PyYAML==6.0.3
pykodi==0.2.7
jsonrpc-base==2.2.0
jsonrpc-websocket==3.2.1
ha-ffmpeg==3.2.2
mutagen==1.48.1

# HA command_line and rest imports used by the feedback freshness contracts.
jsonpath-python==1.1.6
xmltodict==1.0.4

# Direct tests load the published Atom parser without HA dependency installation.
defusedxml==0.7.1
/tmp/brh-hermetic-44p5pnha
/tmp/chatapp-android-on-target-29w9cdva.log
/tmp/chatapp-android-on-target-kaj8lxsc.log
/tmp/chatapp-android-on-target-klwlgpp8.log
/tmp/chatapp-android-on-target-pui96p7o.log
/tmp/chatapp-build-input-qz6t8fdv.log
/tmp/chatapp-build-input-r_p536ty.log
/tmp/chatapp-build-input-yeybcs42.log
/tmp/chatapp-release-1jg1livs.log
/tmp/chatapp-release-1oh73v_v.log
/tmp/chatapp-release-1xrxe_hu.log
/tmp/chatapp-release-40twnvof.log
/tmp/chatapp-release-5jhvx5i0.log
/tmp/chatapp-release-6c53xdxy.log
/tmp/chatapp-release-8chehpon.log
/tmp/chatapp-release-_5ng34i0.log
/tmp/chatapp-release-as_3hl59.log
/tmp/chatapp-release-f50ri7_4.log
/tmp/chatapp-release-f_arggq7.log
/tmp/chatapp-release-fvus08f2.log
/tmp/chatapp-release-h3p4rk99.log
/tmp/chatapp-release-hnh5ib0n.log
/tmp/chatapp-release-my1gwk77.log
/tmp/chatapp-release-ng564d58.log
/tmp/chatapp-release-tf5cwvbl.log
/tmp/chatapp-release-zfiu6pb0.log
/tmp/chatapp-source-review-IGE5Lkx8
/tmp/chatgpt-caller-assets-cqfoupu_.log
/tmp/chatgpt-caller-prepare-i8sapeqf.log
/tmp/chatgpt-caller-runtime-1yihks64
/tmp/chatgpt-caller-runtime-32k6nqar
/tmp/chatgpt-caller-runtime-nu3xxyj4
/tmp/chatgpt-original-carrier-oqhxqm_7.log
/tmp/chatgpt-original-render-binding-5zjup87l.log
/tmp/chatgpt-policy-fixture-15tf6pk8
/tmp/chatgpt-policy-fixture-2ts9r_n4
/tmp/chatgpt-policy-fixture-2y9y9ds2
/tmp/chatgpt-policy-fixture-3wt6phpg
/tmp/chatgpt-policy-fixture-5lwyjkrl
/tmp/chatgpt-policy-fixture-6_2f1qvh
/tmp/chatgpt-policy-fixture-7xrk34z5
/tmp/chatgpt-policy-fixture-ef88a1_f
/tmp/chatgpt-policy-fixture-f81qb5rx
/tmp/chatgpt-policy-fixture-giwc514i
/tmp/chatgpt-policy-fixture-gmb2znfg
/tmp/chatgpt-policy-fixture-h_7jigvf
/tmp/chatgpt-policy-fixture-hvkg11h2
/tmp/chatgpt-policy-fixture-j_dzwqzw
/tmp/chatgpt-policy-fixture-khy5ipho
/tmp/chatgpt-policy-fixture-kohna18i
/tmp/chatgpt-policy-fixture-ou3z3k2p
/tmp/chatgpt-policy-fixture-pkuz5bl4
/tmp/chatgpt-policy-fixture-qlhvk131
/tmp/chatgpt-policy-fixture-rpncl4ns
/tmp/chatgpt-policy-fixture-smuo68yg
/tmp/chatgpt-policy-fixture-v0f8cvpn
/tmp/chatgpt-policy-fixture-wh0apr6s
/tmp/chatgpt-policy-fixture-wlkmikuc
/tmp/chatgpt-policy-fixture-wlzeg8rx
/tmp/chatgpt-policy-fixture-yq65euus
/tmp/chatgpt-policy-fixture-ytlrsxc7
/tmp/chatgpt-retained-source-43cizpuu.log
/tmp/chatgpt-retained-source-5lfpq_6y.log
/tmp/chatgpt-retained-source-8h5eroky.log
/tmp/chatgpt-retained-source-ft7fdfia.log
/tmp/chatgpt-retained-source-gh9b8et9.log
/tmp/chatgpt-retained-source-vry7n974.log
/tmp/chatgpt-rig-source-yb9ijjs_.log
/tmp/chatgpt-tg-bin-5w9Z4K
/tmp/chatgpt-tg-cfg-ShwxWE
/tmp/chats
/tmp/cvgate-test-2hphaqx_
/tmp/cvgate-test-6hwbwham
/tmp/cvgate-test-bsfyzha3
/tmp/cvgate-test-haosj1gs
/tmp/cvgate-test-o2ud2hai
/tmp/cvgate-test-plbfahai
/tmp/cvgate-test-shafe9dm
/tmp/cvgate-test-vcv7ikha
/tmp/e2e-kill-7havki3w
/tmp/guardian-pm-shadow-repro.py
/tmp/ha-airplay-20261206T191952-vmzmaat2
/tmp/ha-airplay-20261206T191953-w3i57iis
/tmp/ha-airplay-20261206T191954-pbpc2nyw
/tmp/ha-airplay-20261206T191955-9tbvrfss
/tmp/ha-airplay-20261206T192105-hhfloina
/tmp/ha-airplay-20261206T192240-v2i95ir4
/tmp/ha-airplay-20261206T192241-dmum8wb4
/tmp/ha-airplay-20261206T195034-v9sjqifk
/tmp/ha-airplay-20261206T195035-c3clasm5
/tmp/ha-airplay-20261206T195036-8ckmy2jr
/tmp/ha-airplay-20261206T195041-yq127svg
/tmp/ha-airplay-20261206T195044-9jpw16fl
/tmp/ha-airplay-20261206T195200-tpc1mjuz
/tmp/ha-airplay-20261206T195201-yq_2owvl
/tmp/ha-airplay-20261206T195203-yn_ed29q
/tmp/ha-airplay-20261206T195204-63tpz014
/tmp/ha-airplay-20261206T195208-6oyf7fzy
/tmp/ha-airplay-20261206T195749-ucg7fo1i
/tmp/ha-airplay-20261206T195750-w1c6nq9y
/tmp/ha-airplay-20261206T195751-54di_m0f
/tmp/ha-airplay-20261206T195755-clyurok7
/tmp/ha-airplay-20261206T195759-qrdkc7lg
/tmp/ha-host-actions-media-0rjemrsx
/tmp/ha-host-actions-media-0usww2f9
/tmp/ha-host-actions-media-264y93_v
/tmp/ha-host-actions-media-49ac72tu
/tmp/ha-host-actions-media-apbn0ipa
/tmp/ha-host-actions-media-bn2588v4
/tmp/ha-host-actions-media-l9ew0bl9
/tmp/ha-host-actions-media-qrr6fp4i
/tmp/ha-host-actions-media-tu56olh4
/tmp/ha-host-actions-media-zz3znyww
/tmp/ha-kodi-history-011nqjj8
/tmp/ha-kodi-history-08ymlsni
/tmp/ha-kodi-history-6ra4dvo6
/tmp/ha-kodi-history-7ettemla
/tmp/ha-kodi-history-7l03ckg7
/tmp/ha-kodi-history-89sptfvg
/tmp/ha-kodi-history-8ly2fja0
/tmp/ha-kodi-history-_w380cka
/tmp/ha-kodi-history-a6tk504z
/tmp/ha-kodi-history-bm426am6
/tmp/ha-kodi-history-d0f0yeek
/tmp/ha-kodi-history-damkadw0
/tmp/ha-kodi-history-di5wghrs
/tmp/ha-kodi-history-dpsjabbh
/tmp/ha-kodi-history-hx3g6n5h
/tmp/ha-kodi-history-ixlt7owq
/tmp/ha-kodi-history-k99u40ri
/tmp/ha-kodi-history-ovs8kfjm
/tmp/ha-kodi-history-p0r7537q
/tmp/ha-kodi-history-p3kzruhi
/tmp/ha-kodi-history-qco34ifh
/tmp/ha-kodi-history-rqwo9y6d
/tmp/ha-kodi-history-uyjaiz66
/tmp/ha-kodi-history-zao371q8
/tmp/ha-printer-card-correctness-pytest-20261118-uv
/tmp/ha-printer-cards-policy-20261118
/tmp/ha-review-cancel-ub187
/tmp/ha-review-final-extract-1jiyy1vk
/tmp/ha-review-final-extract-3veaww_h
/tmp/ha-review-final-extract-581gg_x0
/tmp/ha-review-final-extract-a8ivok12
/tmp/ha-review-final-extract-bkznuuw0
/tmp/ha-review-final-extract-f8c_ozj2
/tmp/ha-review-final-extract-qq8g3nib
/tmp/ha-review-final-extract-w1302n2q
/tmp/ha-review-final-extract-zqwyew4j
/tmp/ha-review-progress-07_dodko
/tmp/ha-review-progress-1h0210r1
/tmp/ha-review-progress-25i9u3g9
/tmp/ha-review-progress-3juav74i
/tmp/ha-review-progress-3qwgbfls
/tmp/ha-review-progress-3r_jyeuw
/tmp/ha-review-progress-5voiajjw
/tmp/ha-review-progress-6dgqouhn
/tmp/ha-review-progress-6ipa5k21
/tmp/ha-review-progress-7jkzvt38
/tmp/ha-review-progress-9yula0nr
/tmp/ha-review-progress-_la6i2c0
/tmp/ha-review-progress-_mbawu7d
/tmp/ha-review-progress-a6jn6arl
/tmp/ha-review-progress-dc0otc18
/tmp/ha-review-progress-fbdwywp9
/tmp/ha-review-progress-fer1e_tu
/tmp/ha-review-progress-idu5v580
/tmp/ha-review-progress-ieb6oomg
/tmp/ha-review-progress-il84y_dh
/tmp/ha-review-progress-jrou0usi
/tmp/ha-review-progress-lx_ls2nj
/tmp/ha-review-progress-nsbp3r89
/tmp/ha-review-progress-penycccx
/tmp/ha-review-progress-py24zz7t
/tmp/ha-review-progress-q2ppwur2
/tmp/ha-review-progress-qahcihlr
/tmp/ha-review-progress-qc3w51d7
/tmp/ha-review-progress-qkbmanry
/tmp/ha-review-progress-rcrs0ubc
/tmp/ha-review-progress-rdkebrmh
/tmp/ha-review-progress-s43w5k9r
/tmp/ha-review-progress-u58_elg5
/tmp/ha-review-progress-wgs25ml3
/tmp/ha-review-progress-whzj6ytf
/tmp/ha-review-progress-zwwavyf6
/tmp/ha-torrent-search-20261114
/tmp/ha-torrent-search-in9gi4zi
/tmp/hashes_after.txt
/tmp/hashes_before.txt
/tmp/hcb-stage1068-phase-sggd0rfb.log
/tmp/hsw-omp-test-7fThab
/tmp/hsw-omp-test-Sha5h6
/tmp/hsw-omp-test-ZhWbha
/tmp/hsw-omp-test-jhaPSQ
/tmp/hsw-omp-test-xs79ha
/tmp/hyp1012-containment-hafChy
/tmp/hyper-public-sync-20261205T000844Z-IahazdaT
/tmp/intent-ledger-9cha7I
/tmp/kg-cache-8dhalvrt
/tmp/playwright-artifacts-6DIZha
/tmp/playwright-artifacts-Fdha8i
/tmp/playwright-artifacts-TOhaZs
/tmp/playwright-artifacts-haEtEp
/tmp/playwright-artifacts-hajx7H
/tmp/playwright_chromiumdev_profile-AW5Jha
/tmp/playwright_chromiumdev_profile-Gj8bha
/tmp/playwright_chromiumdev_profile-haIN2r
/tmp/playwright_chromiumdev_profile-haIXpA
/tmp/playwright_chromiumdev_profile-haq4BI
/tmp/playwright_chromiumdev_profile-havHCf
/tmp/playwright_chromiumdev_profile-tFOhal
/tmp/playwright_chromiumdev_profile-y4haPf
/tmp/res_chain.py
/tmp/review-cli-codex-rdikyhap
/tmp/review-retry-log-9gqzbhae
/tmp/review-retry-log-a9jhab0t
/tmp/review-retry-log-hagppsa1
/tmp/review-retry-log-hbwhzhar
/tmp/review-retry-log-hl64jhaq
/tmp/review-retry-log-qgfc4ha7
/tmp/review-sessions-test-24h_ha5a
/tmp/review-sessions-test-4wu6b8ha
/tmp/review-sessions-test-fvjuxlha
/tmp/review-sessions-test-ha0p3fuk
/tmp/review-sessions-test-ha7clsrr
/tmp/review-sessions-test-haxjxjoz
/tmp/review-sessions-test-kce8g5ha
/tmp/review-sessions-test-lh_ha05j
/tmp/review-sessions-test-sqt025ha
/tmp/review-sessions-test-tp0py6ha
/tmp/review-smoke-home-6thadu_7
/tmp/review-smoke-home-rhas1tu4
/tmp/review-tui-pty-logs-2thaguy1
/tmp/review858-queue-handoff-218irt5n
/tmp/rig-detached-opencode-test-logs-rj32qhaa
/tmp/runner-watchdog-haz8Jg
/tmp/specweb-daemon-test-85shav0o
/tmp/specweb-daemon-test-ahayg0yh
/tmp/specweb-daemon-test-f4svha5p
/tmp/specweb-daemon-test-f5wshai_
/tmp/specweb-daemon-test-ghaag1yf
/tmp/specweb-daemon-test-haf98v3p
/tmp/specweb-daemon-test-ntudc5ha
/tmp/specweb-daemon-test-p2qkbhaf
/tmp/specweb-daemon-test-r2whalfy
/tmp/specweb-daemon-test-sjdihab5
/tmp/specweb-daemon-test-t8mdha4c
/tmp/specweb-test-2hafmgu5
/tmp/specweb-test-4ha259tf
/tmp/specweb-test-5fowhaoi
/tmp/specweb-test-5haq5k0g
/tmp/specweb-test-7hakw051
/tmp/specweb-test-7wdlhavr
/tmp/specweb-test-90qha_1v
/tmp/specweb-test-98r63ham
/tmp/specweb-test-chaie01p
/tmp/specweb-test-cyg5xhaw
/tmp/specweb-test-dhavgzm1
/tmp/specweb-test-ebhadspq
/tmp/specweb-test-f42cehaq
/tmp/specweb-test-f9ehafip
/tmp/specweb-test-g7fcb3ha
/tmp/specweb-test-h3ab3rha
/tmp/specweb-test-h_zhavg2
/tmp/specweb-test-ha_kqf_m
/tmp/specweb-test-hanfwu7x
/tmp/specweb-test-hayae8r0
/tmp/specweb-test-hayu10to
/tmp/specweb-test-hazs45hp
/tmp/specweb-test-l7ha1kp7
/tmp/specweb-test-mu9hayr9
/tmp/specweb-test-n25ha6uv
/tmp/specweb-test-orhah4n4
/tmp/specweb-test-r9had1zb
/tmp/specweb-test-rexiha6y
/tmp/specweb-test-ryhafw4w
/tmp/specweb-test-t_uomtha
/tmp/specweb-test-uhaxc3n4
/tmp/specweb-test-yl3hal1i
/tmp/specweb-test-zgwj9cha
/tmp/srb-behavior-analysis-bugjztu9
/tmp/srb-behavior-proof-20261106T173930-h0lw7brb
/tmp/srb-behavior-tail-fh2j51dx
/tmp/srb-changed-quality-wVVVXe
/tmp/srb-stage-zai-fixture-obhard_5
/tmp/srb-toolhash-20261113T195501Z-2450724
/tmp/srb-toolhash-20261113T195717Z-2452407
/tmp/stage-follow-main-NlHha2
/tmp/stage-qa-driver-U9haO8
/tmp/stage-qa-driver-zLErha
/tmp/stl.sha
/tmp/tg-routeslock-orphan-JbJXPr
/tmp/tgctl-chatgpt-qqCtaQ
/tmp/tgctl-chatgpt-topic-WXicfn
/tmp/tgctl-harness-9UZgGx
/tmp/tgctl-hatch-AkYjad
/tmp/tgctl-hatch-N1vSIV
/tmp/tgctl-hatch-critical-Lxc7tT
/tmp/tgctl-hatch-critical-bkuJOW
/tmp/tgctl-hatch-lBXRwF
/tmp/tgctl-hatch-proactive-d2Lh1Y
/tmp/tgctl-hatch-proactive-eyOD3t
/tmp/tgctl-hatch-proactive-oJkJte
/tmp/tgctl-sd-killhang-3nTWc3
/tmp/tgctl-sd-killhang-B5aZYo
/tmp/tgctl-sd-killhang-Nr0mmJ
/tmp/tgctl-sd-killhang-OGSHTp
/tmp/tgctl-unreachable-mHXamN
/tmp/tgr-pbk8han3
/tmp/tgr-ygvwaha1
/tmp/tlgihapusr
/tmp/tlt5w65hac
/tmp/tlxm5ha2ec
/tmp/tlxyo1zhag
/tmp/tly7ag7hay
/tmp/tmp1hacw_17
/tmp/tmp29hagyfo
/tmp/tmp2haopitf
/tmp/tmp5phavw7q
/tmp/tmp7bfdhafk
/tmp/tmp8dhai8yl
/tmp/tmp97__0hau
/tmp/tmp9uk15zha
/tmp/tmp9ztyhawj
/tmp/tmp_28hadvs
/tmp/tmp_ojmr0ha
/tmp/tmpa4hatg7d
/tmp/tmpahallt68
/tmp/tmpbe9hafmf
/tmp/tmpbl4halwb
/tmp/tmpbxa8cha8
/tmp/tmpcbshpha8
/tmp/tmpcxnht3ha
/tmp/tmpdhaxwokg
/tmp/tmpemioha1q
/tmp/tmpes6i_han
/tmp/tmpg9q6ha7s
/tmp/tmpgi0rhak_
/tmp/tmpha11q5ym
/tmp/tmpha8xx6a9
/tmp/tmphaa9onq6
/tmp/tmphaeo5w4s
/tmp/tmphaknkkw5
/tmp/tmphakrayyy
/tmp/tmphapo9_f6
/tmp/tmpharkbw14
/tmp/tmphaxm_mez
/tmp/tmpi75m80ha
/tmp/tmpjz8hab8h
/tmp/tmpk5z8ha5n
/tmp/tmpkpjha_zt
/tmp/tmpli0i7yha
/tmp/tmpm49g5kha
/tmp/tmpmalkfdha
/tmp/tmpmhak_pon
/tmp/tmpmwuha4yg
/tmp/tmpnbfhab45
/tmp/tmpphaxmc4p
/tmp/tmpr21zkhas
/tmp/tmprx290iha
/tmp/tmpsxqqha6_
/tmp/tmpthakjel5
/tmp/tmptz_pvaha
/tmp/tmpulha_rcc
/tmp/tmpv7phagwo
/tmp/tmpvsz5ha8d
/tmp/tmpvzidhamq
/tmp/tmpwa4hafww
/tmp/tmpwbgyhagz
/tmp/tmpxyk8paha
/tmp/tmpz6ha0nqv
/usr/bin/python3
/home/ultra/.local/bin/uv
AGENTS.md:177:- **LAN IP 192.168.0.39 must stay fixed** (wlo1, MAC `14:85:7f:cd:c2:4c`): it is hardcoded in
AGENTS.md:217:The fail-safe cron job (`*/5 * * * *`) previously had a **hardcoded wrong Dataplicity URL**,

web search: 
web search: https://raw.githubusercontent.com/home-assistant/core/2026.9.3/homeassistant/components/rest/manifest.json
codex
The added pins match Home Assistant 2026.9.3’s REST manifest and the repository’s existing CI requirements. Both workflows discover the new REST transport test. I’m checking whether installing these parsers exposes untrusted input or changes dependency resolution.
exec
/bin/bash -lc "ls -la /home/ultra/work/ha-ambient-review-20261206
ls -la /home/ultra/.local/share/uv/python
python3 -B - <<'PY'
import importlib.util
for name in ('homeassistant', 'xmltodict', 'jsonpath', 'yaml'):
    spec = importlib.util.find_spec(name)
    print(name, spec.origin if spec else 'not installed')
PY
sed -n '30,115p' tests/kodi_fireplace_ha/test_living_room_fireplace.py
rg -n 'rest:|resource:|json_attributes_path|jsonpath|xmltodict|"'!secret|headers:'"' packages/living_room_fireplace.yaml packages/ambient_media.yaml
rg -n 'RDC|rdc|review' /home/ultra/work/ha-ambient-review-20261206/AGENTS.md /home/ultra/.agents/MEMORY.md /home/ultra/.codex/MEMORY.md 2>/dev/null
cat /home/ultra/.codex/skills/task-completion-selfcheck/SKILL.md" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
 succeeded in 0ms:
total 13708
drwxrwxr-x   4 ultra ultra    4096 Dec  6 19:49 .
drwxr-xr-x 124 ultra ultra   12288 Dec  6 17:45 ..
drwxrwxr-x   8 ultra ultra    4096 Dec  6 19:49 .git
drwxrwxr-x   7 ultra ultra    4096 Dec  6 19:49 .worktrees
-rw-rw-r--   1 ultra ultra    1702 Dec  6 19:22 a-endpoint-extraction-review8.patch
-rw-rw-r--   1 ultra ultra    9416 Dec  6 19:13 a-public-contract-review7.patch
-rw-rw-r--   1 ultra ultra    1852 Dec  6 19:49 ambient-d4-native-rest-ci.patch
-rw-rw-r--   1 ultra ultra  214575 Dec  6 18:56 ambient-review-d-context.patch
-rw-rw-r--   1 ultra ultra   59632 Dec  6 18:56 ambient-review-d.patch
-rw-rw-r--   1 ultra ultra  226373 Dec  6 19:09 ambient-review-d2-context.patch
-rw-rw-r--   1 ultra ultra   66345 Dec  6 19:09 ambient-review-d2.patch
-rw-------   1 ultra ultra  194667 Dec  6 19:33 ambient-review-d3-context.patch
-rw-------   1 ultra ultra   10038 Dec  6 19:33 ambient-review-d3.patch
-rw-rw-r--   1 ultra ultra   91820 Dec  6 17:46 combined-review-2.patch
-rw-rw-r--   1 ultra ultra    1543 Dec  6 17:47 review-2-closure.patch
-rw-rw-r--   1 ultra ultra    4665 Dec  6 18:11 review-3-readiness.patch
-rw-rw-r--   1 ultra ultra 1609972 Dec  6 18:28 review-combined-final-3.md
-rw-rw-r--   1 ultra ultra 1469971 Dec  6 18:46 review-combined-final-4.md
-rw-rw-r--   1 ultra ultra 1713673 Dec  6 18:54 review-combined-final-5.md
-rw-rw-r--   1 ultra ultra 1871562 Dec  6 19:09 review-combined-final-6.md
-rw-------   1 ultra ultra 1777376 Dec  6 19:03 review-cycle-status-d-1.md
-rw-------   1 ultra ultra 1521237 Dec  6 19:16 review-cycle-status-d-2.md
-rw-rw-r--   1 ultra ultra  710782 Dec  6 19:41 review-cycle-status-d-3.md
-rw-rw-r--   1 ultra ultra  472966 Dec  6 19:26 review-endpoint-extraction-a8.md
-rw-rw-r--   1 ultra ultra 1936368 Dec  6 19:20 review-public-contract-a7.md
total 56
drwxr-xr-x 8 ultra ultra 4096 Nov  3 20:34 .
drwxr-xr-x 5 ultra ultra 4096 Oct 20 22:00 ..
-rw-rw-r-- 1 ultra ultra    1 Oct 20 17:11 .gitignore
-rw-rw-rw- 1 ultra ultra    0 Oct 20 17:11 .lock
drwxrwxr-x 2 ultra ultra 4096 Nov  3 20:34 .temp
lrwxrwxrwx 1 ultra ultra   67 Oct 28 07:20 cpython-3.10-linux-x86_64-gnu -> /home/ultra/.local/share/uv/python/cpython-3.10.22-linux-x86_64-gnu
drwxrwxr-x 6 ultra ultra 4096 Oct 28 07:20 cpython-3.10.22-linux-x86_64-gnu
lrwxrwxrwx 1 ultra ultra   67 Nov  3 20:34 cpython-3.11-linux-x86_64-gnu -> /home/ultra/.local/share/uv/python/cpython-3.11.17-linux-x86_64-gnu
drwxrwxr-x 6 ultra ultra 4096 Nov  3 20:34 cpython-3.11.17-linux-x86_64-gnu
lrwxrwxrwx 1 ultra ultra   67 Oct 20 17:11 cpython-3.12-linux-x86_64-gnu -> /home/ultra/.local/share/uv/python/cpython-3.12.15-linux-x86_64-gnu
drwxrwxr-x 6 ultra ultra 4096 Oct 20 17:11 cpython-3.12.15-linux-x86_64-gnu
lrwxrwxrwx 1 ultra ultra   67 Oct 20 19:46 cpython-3.13-linux-x86_64-gnu -> /home/ultra/.local/share/uv/python/cpython-3.13.16-linux-x86_64-gnu
drwx------ 6 ultra ultra 4096 Oct 20 19:46 cpython-3.13.16-linux-x86_64-gnu
lrwxrwxrwx 1 ultra ultra   66 Oct 27 22:05 cpython-3.9-linux-x86_64-gnu -> /home/ultra/.local/share/uv/python/cpython-3.9.25-linux-x86_64-gnu
drwxrwxr-x 6 ultra ultra 4096 Oct 27 22:05 cpython-3.9.25-linux-x86_64-gnu
homeassistant not installed
xmltodict not installed
jsonpath not installed
yaml /home/ultra/work/chatgpt-callers/3d453d2df2a7866b7b5b64391ff7a0896f950de9/review/lib/python3.13/site-packages/yaml/__init__.py
READINESS = "sensor.living_room_fireplace"
TITLE = "fireplace-fastily-1080p.webm"


def load_package(path) -> Any:
    class SecretLoader(yaml.SafeLoader):
        """Resolve fixture secret scalars with SafeLoader and no object constructors."""

    SecretLoader.add_constructor(
        "!secret", lambda loader, node: loader.construct_scalar(node)
    )
    # SafeLoader is extended only with a scalar constructor for the fixture tag.
    return yaml.load(path.read_text(), Loader=SecretLoader)  # noqa: S506


def short_timeouts(value) -> Any:
    """Accelerate only wall-clock expiry; keep the real templates/actions."""
    if isinstance(value, dict):
        result = {key: short_timeouts(item) for key, item in value.items()}
        if "wait_template" in result:
            result["timeout"] = {"milliseconds": 120}
        return result
    if isinstance(value, list):
        return [short_timeouts(item) for item in value]
    return value


def playback_attributes(request_id) -> dict[str, Any]:
    """Build a fresh observation; REST and sensor overrides never share a dict."""
    stamp = dt_util.utcnow().isoformat()
    return {
        "owned": True,
        "file_matches": True,
        "repeat": "off",
        "observed_at": stamp,
        "launch_started_at": stamp,
        "error": None,
        "request_id": request_id,
        "source_id": "youtube-example",
        "source_kind": "youtube",
        "title": TITLE,
        "progressing": True,
    }


class ProjectorPublication(Entity):
    """Fake only the device update; HA handles errors and state publication."""

    def __init__(
        self,
        hass: HomeAssistant,
        current: State,
        attributes: dict[str, Any],
        *,
        fail_update: bool,
    ) -> None:
        self.hass = hass
        self.entity_id = PROJECTOR
        self._attr_state = current.state
        self._attr_extra_state_attributes = attributes
        self.fail_update = fail_update

    async def async_update(self) -> None:
        if self.fail_update:
            error_message = "Projector publication failed"
            raise HomeAssistantError(error_message)


class LivingRoomFireplaceTests(unittest.IsolatedAsyncioTestCase):
    """Exercise living room fireplace tests behavior with deterministic native fixtures."""

    async def asyncSetUp(self) -> None:
        package_path = ROOT / "packages/living_room_fireplace.yaml"
        self.assertTrue(package_path.exists(), "Projector fireplace action is missing")
        self.package = load_package(package_path)
        self.temp = tempfile.TemporaryDirectory()
        self.hass = HomeAssistant(self.temp.name)
        loader.async_setup(self.hass)
        frame.async_setup(self.hass)
        self.calls, self.scripts = [], {}
        self.completed, self.last_trace = [], []
        self.power_failure = False
        self.power_result = True
        self.projector_refresh_attributes = None
        self.projector_refresh_error = False
        self.projector_refresh_states = []
packages/ambient_media.yaml:6:    headers:
packages/ambient_media.yaml:7:      X-HA-Host-Token: !secret host_actions_token
packages/living_room_fireplace.yaml:7:    headers:
packages/living_room_fireplace.yaml:8:      X-HA-Host-Token: !secret host_actions_token
packages/living_room_fireplace.yaml:17:    headers:
packages/living_room_fireplace.yaml:18:      X-HA-Host-Token: !secret host_actions_token
packages/living_room_fireplace.yaml:26:    headers:
packages/living_room_fireplace.yaml:27:      X-HA-Host-Token: !secret host_actions_token
packages/living_room_fireplace.yaml:33:rest:
packages/living_room_fireplace.yaml:34:  - resource: http://172.20.0.1:8787/kodi/fireplace
packages/living_room_fireplace.yaml:37:    headers:
packages/living_room_fireplace.yaml:38:      X-HA-Host-Token: !secret host_actions_token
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

web search: 
web search: https://raw.githubusercontent.com/home-assistant/core/2026.9.3/homeassistant/components/rest/data.py
exec
/bin/bash -lc "timeout 40s python3 -B - <<'PY'
import ast
import json
from pathlib import Path
import subprocess
import urllib.request
import yaml

root = Path.cwd()
expected = ['homeassistant==2026.9.3', 'jsonpath-python==1.1.6', 'xmltodict==1.0.4']
for relative in ('.github/workflows/kodi-fireplace.yml', '.github/workflows/kodi-phone-artifact.yml'):
    data = yaml.safe_load((root / relative).read_text())
    matches = []
    for job in data['jobs'].values():
        for step in job['steps']:
            script = step.get('run', '')
            if 'pip install' in script:
                lines = script.splitlines()
                start = next(i for i, line in enumerate(lines) if 'python3 -m pip install' in line)
                install = lines[start] + '\\n' + lines[start + 1] + '\\n'
                subprocess.run(['bash', '-n'], input=script, text=True, check=True, capture_output=True)
                probe = \"python3() { printf '%s\\\\n' \\\""'$@'"\\\"; };\\n\" + install
                observed = subprocess.run(['bash', '-eu'], input=probe, text=True, check=True, capture_output=True).stdout.splitlines()
                assert observed == ['-m', 'pip', 'install', *expected], observed
                matches.append(observed)
    assert len(matches) == 1, matches
    assert data['permissions'] == {'contents': 'read'}
    assert all(job['runs-on'] == 'ubuntu-24.04' for job in data['jobs'].values())
    print(relative + ': YAML valid; shell valid; exact literal pip argv verified; hosted runners and read-only token retained')

with urllib.request.urlopen('https://raw.githubusercontent.com/home-assistant/core/2026.9.3/homeassistant/components/rest/manifest.json', timeout=10) as response:
    manifest = json.load(response)
assert manifest['requirements'] == expected[1:], manifest
print('Pinned upstream REST manifest: exact match')
for requirement in expected[1:]:
    name, version = requirement.split('==')
    with urllib.request.urlopen(f'https://pypi.org/pypi/{name}/{version}/json', timeout=10) as response:
        metadata = json.load(response)
    assert not metadata['info']['requires_dist'], metadata['info']['requires_dist']
    wheels = [item['filename'] for item in metadata['urls'] if item['filename'].endswith('-py3-none-any.whl')]
    assert wheels, metadata['urls']
    print(requirement + ': no transitive dependencies; universal Python 3 wheel available; requires_python=' + str(metadata['info']['requires_python']))

source = ast.parse((root / 'scripts/ci/phone_runtime_artifact.py').read_text())
receipt = next(node for node in source.body if isinstance(node, ast.FunctionDef) and node.name == 'receipt')
assert any(isinstance(node, ast.Constant) and node.value == 'tests/kodi_fireplace_ha' for node in ast.walk(receipt))
assert any(isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'discover' for node in ast.walk(receipt))
assert any(isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'wasSuccessful' for node in ast.walk(receipt))
print('Phone artifact: HA discovery and unsuccessful-test rejection remain in actual receipt implementation')

fireplace = ast.parse((root / 'tests/kodi_fireplace_ha/test_living_room_fireplace.py').read_text())
loader = next(node for node in fireplace.body if isinstance(node, ast.FunctionDef) and node.name == 'load_package')
assert any(isinstance(node, ast.Attribute) and node.attr == 'SafeLoader' for node in ast.walk(loader))
for payload in ('"'!!python/object/apply:builtins.str [x]'"', '"'!!python/name:builtins.str'"'):
    try:
        yaml.safe_load(payload)
    except yaml.constructor.ConstructorError:
        continue
    raise AssertionError('unsafe YAML tag accepted')
print('Unsafe Python YAML tags rejected by underlying SafeLoader; fixture "'!secret constructor returns scalar names'"')
PY
git diff --check
git status --short" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
 succeeded in 72ms:
.github/workflows/kodi-fireplace.yml: YAML valid; shell valid; exact literal pip argv verified; hosted runners and read-only token retained
.github/workflows/kodi-phone-artifact.yml: YAML valid; shell valid; exact literal pip argv verified; hosted runners and read-only token retained
Pinned upstream REST manifest: exact match
Traceback (most recent call last):
  File "<stdin>", line 38, in <module>
AssertionError: ['poethepoet; extra == "dev"', 'pytest-benchmark[histogram]>=4.0; extra == "dev"', 'pytest-cov>=5.0; extra == "dev"', 'pytest>=8.0; extra == "dev"', 'ruff>=0.3; extra == "dev"']
 M .github/workflows/kodi-fireplace.yml
 M .github/workflows/kodi-phone-artifact.yml

exec
/bin/bash -lc "timeout 40s python3 -B - <<'PY'
import ast
import json
from pathlib import Path
import urllib.request
import yaml

root = Path.cwd()
for name, version in (('jsonpath-python', '1.1.6'), ('xmltodict', '1.0.4')):
    with urllib.request.urlopen(f'https://pypi.org/pypi/{name}/{version}/json', timeout=10) as response:
        metadata = json.load(response)
    dependencies = metadata['info']['requires_dist'] or []
    runtime = [dep for dep in dependencies if 'extra ==' not in dep]
    assert not runtime, runtime
    wheels = [item['filename'] for item in metadata['urls'] if item['filename'].endswith('-py3-none-any.whl')]
    assert wheels, metadata['urls']
    print(f'{name}=={version}: no runtime dependencies; universal wheel; requires_python={metadata[\"info\"][\"requires_python\"]}; optional extra dependencies={len(dependencies)}')
source = ast.parse((root / 'scripts/ci/phone_runtime_artifact.py').read_text())
receipt = next(node for node in source.body if isinstance(node, ast.FunctionDef) and node.name == 'receipt')
for check in (
    any(isinstance(node, ast.Constant) and node.value == 'tests/kodi_fireplace_ha' for node in ast.walk(receipt)),
    any(isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'discover' for node in ast.walk(receipt)),
    any(isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'wasSuccessful' for node in ast.walk(receipt)),
):
    assert check
print('Phone artifact: real HA test directory discovered; unsuccessful-test rejection retained')
fireplace = ast.parse((root / 'tests/kodi_fireplace_ha/test_living_room_fireplace.py').read_text())
loader = next(node for node in fireplace.body if isinstance(node, ast.FunctionDef) and node.name == 'load_package')
assert any(isinstance(node, ast.Attribute) and node.attr == 'SafeLoader' for node in ast.walk(loader))
for payload in ('"'!!python/object/apply:builtins.str [x]'"', '"'!!python/name:builtins.str'"'):
    try:
        yaml.safe_load(payload)
    except yaml.constructor.ConstructorError:
        continue
    raise AssertionError('unsafe YAML tag accepted')
print('Two Python-specific YAML tags rejected by fixture loader base; fixture "'!secret constructor returns scalar names'"')
rest = ast.parse((root / 'tests/kodi_fireplace_ha/test_fresh_status_rest.py').read_text())
strings = [node.value for node in ast.walk(rest) if isinstance(node, ast.Constant) and isinstance(node.value, str)]
assert '127.0.0.1' in strings
assert 'http://127.0.0.1:' in strings
assert 'host_actions_token' in strings
print('REST fixture: binds loopback and overrides resource to ephemeral loopback endpoint; asserts synthetic token name')
print('All read-only follow-up checks passed')
PY" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
 succeeded in 13ms:
jsonpath-python==1.1.6: no runtime dependencies; universal wheel; requires_python=>=3.8; optional extra dependencies=5
xmltodict==1.0.4: no runtime dependencies; universal wheel; requires_python=>=3.9; optional extra dependencies=2
Phone artifact: real HA test directory discovered; unsuccessful-test rejection retained
Two Python-specific YAML tags rejected by fixture loader base; fixture !secret constructor returns scalar names
REST fixture: binds loopback and overrides resource to ephemeral loopback endpoint; asserts synthetic token name
All read-only follow-up checks passed

web search: 
web search: https://raw.githubusercontent.com/home-assistant/core/2026.9.3/homeassistant/components/rest/util.py
codex
No actionable findings in this diff. Checked these concrete failure modes:

- **Dependency mismatch:** both workflows use the exact parser versions in [Home Assistant 2026.9.3’s REST manifest](https://raw.githubusercontent.com/home-assistant/core/2026.9.3/homeassistant/components/rest/manifest.json). Both packages provide universal Python wheels and add no runtime dependencies.
- **Shell injection:** validated both scripts with `bash -n` and captured their installation arguments without running pip. All package specifications remain literal arguments.
- **SSRF and secret leakage:** traced the REST test through configuration loading. It replaces the production URL with an ephemeral loopback endpoint; `!secret` resolves to the fixture key name without reading credentials.
- **Unsafe deserialization and parser injection:** tested Python-specific YAML tags against the fixture loader’s `SafeLoader` base; both were rejected. The exercised HTTP response is fixture-generated JSON, with no supplied XML or JSONPath expression.
- **Cross-file drift or skipped coverage:** both entry points discover `tests/kodi_fireplace_ha`, including the REST transport test; the artifact receipt still rejects unsuccessful tests.

Validation was read-only. The native HA suite was not executed because Home Assistant is unavailable locally.
tokens used
75,089

---

## Sol-quality [quality] [ok]

`/home/ultra/.local/bin/codex exec -s read-only -C /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206 --ephemeral -m gpt-6.1-sol -c model_reasoning_effort="high" -`

No actionable findings.

Checked specific failure modes:

- **Wrong pins or dependency conflicts:** both additions exactly match [HA 2026.9.3’s REST manifest](https://raw.githubusercontent.com/home-assistant/core/2026.9.3/homeassistant/components/rest/manifest.json). Both packages provide universal Python wheels and add no runtime dependencies.
- **Shell injection or swallowed installation failures:** executed the extracted commands with a stub installer; arguments remained literal, and a simulated installation failure stopped execution.
- **Secret leakage, SSRF, or unsafe deserialization:** traced the REST test—it substitutes secret names as fixture values, overrides the destination with a temporary localhost server, and consumes fixture-generated JSON. The additions introduce no attacker-controlled URL, path, XML, or JSONPath expression.
- **Missing regression coverage:** both workflows discover the existing native REST transport test, which exercises the import requiring these packages.
- **Code quality:** the two short, identical installation commands introduce no actionable readability or duplication issue.

Full HA tests were not run; Home Assistant is absent locally.

stderr:
OpenAI Codex v0.163.0
--------
workdir: /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
model: gpt-6.1-sol
provider: openai
approval: on-request
sandbox: read-only
reasoning effort: high
reasoning summaries: none
session id: 01a24cff-b5de-7cd2-b6c4-3e39c07056db
--------
user
Review this uncommitted git diff for bugs, regressions, security issues, and missing tests. Before concluding the diff is fine, actively try to find a way it is WRONG: walk through concrete failure scenarios (edge cases, concurrent access, malformed or adversarial input, a caller/integration point you haven't traced) and genuinely attempt to break the change, rather than skimming it for obviously bad code. Only report 'no issues' after you have tried specific scenarios and failed to break it — a skim is not a review.

Every verdict must show that work, not just an opinion:
- A FINDING must cite file:line and describe a concrete failure scenario — the input or state that triggers it and what goes wrong.
- A CLEAN verdict (no findings) must explicitly state which specific failure modes you checked and why each is ruled out, e.g. 'checked: race condition on concurrent writes to X — none found, guarded by a lock at Y; checked: injection via the user-supplied Z — sanitized before use at W'. A bare 'looks good' or 'no issues found' with no such statement is not an acceptable answer.

Return only actionable findings (or the clean-verdict statement above). Do not edit files.

Additional focus selected for this diff:
- Focus specifically on SECURITY: injection, broken authn/authz, secret handling, unsafe deserialization, path traversal, and SSRF. Think like a security-paranoid reviewer: assume the worst actor and the worst case, and actively probe every input, trust boundary, and secret-handling path for a way to break it before concluding the change is safe. Flag exploitable issues, not theoretical ones.

Focus specifically on CODE QUALITY: readability, naming, duplication, code smells, and idiomatic use of the language/framework. Suggest concrete, actionable cleanups.

Use high reasoning effort.

```diff
diff --git a/.github/workflows/kodi-fireplace.yml b/.github/workflows/kodi-fireplace.yml
index 4b698e6..bc314ce 100644
--- a/.github/workflows/kodi-fireplace.yml
+++ b/.github/workflows/kodi-fireplace.yml
@@ -57,7 +57,9 @@ jobs:
           task_started=$SECONDS
           trap 'rc=$?; printf "%s completed rc=%s elapsed=%ss log=%s\n" "$(date -Is)" "$rc" "$((SECONDS-task_started))" "$task_log"; exit "$rc"' EXIT
           printf '%s starting log=%s\n' "$(date -Is)" "$task_log"
-          python3 -m pip install 'homeassistant==2026.9.3'
+          # Exact requirements of the REST component in the pinned HA version.
+          python3 -m pip install \
+            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
           python3 -m unittest discover -s tests/kodi_fireplace_ha -v
       - uses: actions/upload-artifact@v4
         if: always()
diff --git a/.github/workflows/kodi-phone-artifact.yml b/.github/workflows/kodi-phone-artifact.yml
index c91b0e6..294244c 100644
--- a/.github/workflows/kodi-phone-artifact.yml
+++ b/.github/workflows/kodi-phone-artifact.yml
@@ -89,7 +89,9 @@ jobs:
           task_started=$SECONDS
           printf '%s start log=%s\n' "$(date -Is)" "$task_log"
           trap 'rc=$?; printf "%s complete rc=%s elapsed=%ss log=%s\n" "$(date -Is)" "$rc" "$((SECONDS-task_started))" "$task_log"; exit "$rc"' EXIT
-          python3 -m pip install 'homeassistant==2026.9.3'
+          # Exact requirements of the REST component in the pinned HA version.
+          python3 -m pip install \
+            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
       - name: Execute the real power and fireplace scripts in Home Assistant
         run: python3 scripts/ci/phone_runtime_artifact.py receipt ha --out .ci/phone/ha
       - name: Collect automatic private diagnostic logs

```
warning: Codex could not find bubblewrap on PATH. Install bubblewrap with your OS package manager. See the sandbox prerequisites: https://developers.openai.com/codex/concepts/sandboxing#prerequisites. Codex will use the bundled bubblewrap in the meantime.
2026-12-06T20:15:57.833110Z ERROR rmcp::transport::worker: worker quit with fatal: Transport channel closed, when AuthRequired(AuthRequiredError { www_authenticate_header: "Bearer realm=\"OAuth\", resource_metadata=\"https://mcp.notion.com/.well-known/oauth-protected-resource/mcp\", scope=\"default\"" })
2026-12-06T20:15:57.980118Z ERROR rmcp::transport::worker: worker quit with fatal: Transport channel closed, when AuthRequired(AuthRequiredError { www_authenticate_header: "Bearer error=\"invalid_token\", error_description=\"No authorization provided\", resource_metadata=\"https://mcp.neon.tech/.well-known/oauth-protected-resource/mcp\"" })
codex
I’ll trace both workflows and the HA tests they run, then check whether the added pins match the REST component’s requirements or introduce a concrete security or CI failure.
exec
/bin/bash -lc 'pwd; git diff -- .github/workflows/kodi-fireplace.yml .github/workflows/kodi-phone-artifact.yml; cat /home/ultra/.codex/skills/adversarial-verification/SKILL.md /home/ultra/.codex/skills/delegate-work-to-subagents/SKILL.md' in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
 succeeded in 0ms:
/home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
diff --git a/.github/workflows/kodi-fireplace.yml b/.github/workflows/kodi-fireplace.yml
index 4b698e6..bc314ce 100644
--- a/.github/workflows/kodi-fireplace.yml
+++ b/.github/workflows/kodi-fireplace.yml
@@ -57,7 +57,9 @@ jobs:
           task_started=$SECONDS
           trap 'rc=$?; printf "%s completed rc=%s elapsed=%ss log=%s\n" "$(date -Is)" "$rc" "$((SECONDS-task_started))" "$task_log"; exit "$rc"' EXIT
           printf '%s starting log=%s\n' "$(date -Is)" "$task_log"
-          python3 -m pip install 'homeassistant==2026.9.3'
+          # Exact requirements of the REST component in the pinned HA version.
+          python3 -m pip install \
+            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
           python3 -m unittest discover -s tests/kodi_fireplace_ha -v
       - uses: actions/upload-artifact@v4
         if: always()
diff --git a/.github/workflows/kodi-phone-artifact.yml b/.github/workflows/kodi-phone-artifact.yml
index c91b0e6..294244c 100644
--- a/.github/workflows/kodi-phone-artifact.yml
+++ b/.github/workflows/kodi-phone-artifact.yml
@@ -89,7 +89,9 @@ jobs:
           task_started=$SECONDS
           printf '%s start log=%s\n' "$(date -Is)" "$task_log"
           trap 'rc=$?; printf "%s complete rc=%s elapsed=%ss log=%s\n" "$(date -Is)" "$rc" "$((SECONDS-task_started))" "$task_log"; exit "$rc"' EXIT
-          python3 -m pip install 'homeassistant==2026.9.3'
+          # Exact requirements of the REST component in the pinned HA version.
+          python3 -m pip install \
+            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
       - name: Execute the real power and fireplace scripts in Home Assistant
         run: python3 scripts/ci/phone_runtime_artifact.py receipt ha --out .ci/phone/ha
       - name: Collect automatic private diagnostic logs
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

codex
I’m applying the adversarial-verification skill and delegating an independent read-only review under the delegation skill. The sandbox failed before running the first command; the read-only retry succeeded.
2026-12-06T20:16:23.379186Z ERROR codex_core::tools::router: error=collab spawn failed: Fatal error: failed to load model context for thread 01a24cff-b5de-7cd2-b6c4-3e39c07056db: invalid thread-store request: no rollout found for thread id 01a24cff-b5de-7cd2-b6c4-3e39c07056db
exec
/bin/bash -lc "git status --short; nl -ba .github/workflows/kodi-fireplace.yml; nl -ba .github/workflows/kodi-phone-artifact.yml; rg -n 'rest|requirements|skip_pip|pip_install|jsonpath|xmltodict|homeassistant|sys.path|PYTHONPATH' tests/kodi_fireplace_ha scripts/ci/phone_runtime_artifact.py; rg --files -g '*kodi*' -g '*phone*' -g '*requirements*' -g '*rig*' -g '*manifest*' -g '*AGENTS*' -g '*rest*' tests scripts .github .venv /home/ultra/work/ha-ambient-review-20261206/.venv" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
 exited 2 in 0ms:
 M .github/workflows/kodi-fireplace.yml
 M .github/workflows/kodi-phone-artifact.yml
     1	name: Kodi fireplace regressions
     2	
     3	on:
     4	  push:
     5	  pull_request:
     6	  workflow_dispatch:
     7	
     8	permissions:
     9	  contents: read
    10	
    11	jobs:
    12	  host-controller:
    13	    runs-on: ubuntu-24.04
    14	    timeout-minutes: 10
    15	    steps:
    16	      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
    17	        with:
    18	          persist-credentials: false
    19	      - uses: actions/setup-python@v6.2.0
    20	        with:
    21	          python-version: "3.13"
    22	      - name: Exercise rotation, ownership, cancellation, and authenticated manifest delivery
    23	        shell: bash
    24	        run: |
    25	          set -Eeuo pipefail
    26	          umask 077
    27	          task_log="/tmp/kodi-fireplace-host-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}.log"
    28	          exec > >(tee -a "$task_log") 2>&1
    29	          task_started=$SECONDS
    30	          trap 'rc=$?; printf "%s completed rc=%s elapsed=%ss log=%s\n" "$(date -Is)" "$rc" "$((SECONDS-task_started))" "$task_log"; exit "$rc"' EXIT
    31	          printf '%s starting log=%s\n' "$(date -Is)" "$task_log"
    32	          python3 -m unittest discover -s tests/kodi_fireplace -v
    33	      - uses: actions/upload-artifact@v4
    34	        if: always()
    35	        with:
    36	          name: kodi-fireplace-host-${{ github.run_id }}-${{ github.run_attempt }}
    37	          path: /tmp/kodi-fireplace-host-*.log
    38	          retention-days: 14
    39	
    40	  home-assistant-script:
    41	    runs-on: ubuntu-24.04
    42	    timeout-minutes: 15
    43	    steps:
    44	      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
    45	        with:
    46	          persist-credentials: false
    47	      - uses: actions/setup-python@v6.2.0
    48	        with:
    49	          python-version: "3.14"
    50	      - name: Execute the actual YAML in the production Home Assistant version
    51	        shell: bash
    52	        run: |
    53	          set -Eeuo pipefail
    54	          umask 077
    55	          task_log="/tmp/kodi-fireplace-ha-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}.log"
    56	          exec > >(tee -a "$task_log") 2>&1
    57	          task_started=$SECONDS
    58	          trap 'rc=$?; printf "%s completed rc=%s elapsed=%ss log=%s\n" "$(date -Is)" "$rc" "$((SECONDS-task_started))" "$task_log"; exit "$rc"' EXIT
    59	          printf '%s starting log=%s\n' "$(date -Is)" "$task_log"
    60	          # Exact requirements of the REST component in the pinned HA version.
    61	          python3 -m pip install \
    62	            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
    63	          python3 -m unittest discover -s tests/kodi_fireplace_ha -v
    64	      - uses: actions/upload-artifact@v4
    65	        if: always()
    66	        with:
    67	          name: kodi-fireplace-ha-${{ github.run_id }}-${{ github.run_attempt }}
    68	          path: /tmp/kodi-fireplace-ha-*.log
    69	          retention-days: 14
     1	name: Phone receiver artifact
     2	
     3	on:
     4	  push:
     5	    paths:
     6	      - ".github/workflows/kodi-phone-artifact.yml"
     7	      - "scripts/ci/phone_runtime_artifact.py"
     8	      - "scripts/host/**"
     9	      - "custom_components/ekf_appliances/**"
    10	      - "tests/kodi_fireplace/**"
    11	      - "tests/kodi_fireplace_ha/**"
    12	      - "requirements/kodi-phone-host.txt"
    13	      - "packages/living_room_fireplace.yaml"
    14	      - "packages/ambient_media.yaml"
    15	      - "scripts/ha/morskie_svinki_na_proektore.json"
    16	      - "tests/fireplace_media/fixtures/guinea-pig-playback-before.json"
    17	      - "docs/kodi-phone-*"
    18	  pull_request:
    19	    paths:
    20	      - ".github/workflows/kodi-phone-artifact.yml"
    21	      - "scripts/ci/phone_runtime_artifact.py"
    22	      - "scripts/host/**"
    23	      - "custom_components/ekf_appliances/**"
    24	      - "tests/kodi_fireplace/**"
    25	      - "tests/kodi_fireplace_ha/**"
    26	      - "requirements/kodi-phone-host.txt"
    27	      - "packages/living_room_fireplace.yaml"
    28	      - "packages/ambient_media.yaml"
    29	      - "scripts/ha/morskie_svinki_na_proektore.json"
    30	      - "tests/fireplace_media/fixtures/guinea-pig-playback-before.json"
    31	      - "docs/kodi-phone-*"
    32	  workflow_dispatch:
    33	
    34	permissions:
    35	  contents: read
    36	
    37	env:
    38	  PHONE_SOURCE_SHA: ${{ github.event.pull_request.head.sha || github.sha }}
    39	
    40	jobs:
    41	  host-contract:
    42	    runs-on: ubuntu-24.04
    43	    timeout-minutes: 15
    44	    steps:
    45	      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
    46	        with:
    47	          persist-credentials: false
    48	          ref: ${{ env.PHONE_SOURCE_SHA }}
    49	      - uses: actions/setup-python@a309ff8b426b58ec0e2a45f0f869d46889d02405 # v6.2.0
    50	        with:
    51	          python-version: "3.13.5"
    52	      - name: Run the complete host contracts on the deployed Python version
    53	        run: python3 scripts/ci/phone_runtime_artifact.py receipt host --out .ci/phone/host
    54	      - name: Collect automatic private diagnostic logs
    55	        if: always()
    56	        shell: bash
    57	        run: |
    58	          set -euo pipefail
    59	          mkdir -p .ci/phone/host
    60	          for task_log in /tmp/phone-runtime-artifact-*.log; do
    61	            if [ -f "$task_log" ]; then cp "$task_log" .ci/phone/host/; fi
    62	          done
    63	      - uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02 # v4
    64	        if: always()
    65	        with:
    66	          name: phone-host-${{ github.run_id }}-${{ github.run_attempt }}
    67	          path: .ci/phone/host/
    68	          if-no-files-found: error
    69	          retention-days: 14
    70	
    71	  native-ha-contract:
    72	    runs-on: ubuntu-24.04
    73	    timeout-minutes: 15
    74	    steps:
    75	      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
    76	        with:
    77	          persist-credentials: false
    78	          ref: ${{ env.PHONE_SOURCE_SHA }}
    79	      - uses: actions/setup-python@a309ff8b426b58ec0e2a45f0f869d46889d02405 # v6.2.0
    80	        with:
    81	          python-version: "3.14"
    82	      - name: Install the actual production Home Assistant version
    83	        shell: bash
    84	        run: |
    85	          set -Eeuo pipefail
    86	          umask 077
    87	          task_log="/tmp/phone-runtime-artifact-ha-install-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}.log"
    88	          exec > >(tee -a "$task_log") 2>&1
    89	          task_started=$SECONDS
    90	          printf '%s start log=%s\n' "$(date -Is)" "$task_log"
    91	          trap 'rc=$?; printf "%s complete rc=%s elapsed=%ss log=%s\n" "$(date -Is)" "$rc" "$((SECONDS-task_started))" "$task_log"; exit "$rc"' EXIT
    92	          # Exact requirements of the REST component in the pinned HA version.
    93	          python3 -m pip install \
    94	            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
    95	      - name: Execute the real power and fireplace scripts in Home Assistant
    96	        run: python3 scripts/ci/phone_runtime_artifact.py receipt ha --out .ci/phone/ha
    97	      - name: Collect automatic private diagnostic logs
    98	        if: always()
    99	        shell: bash
   100	        run: |
   101	          set -euo pipefail
   102	          mkdir -p .ci/phone/ha
   103	          for task_log in /tmp/phone-runtime-artifact-*.log; do
   104	            if [ -f "$task_log" ]; then cp "$task_log" .ci/phone/ha/; fi
   105	          done
   106	      - uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02 # v4
   107	        if: always()
   108	        with:
   109	          name: phone-ha-${{ github.run_id }}-${{ github.run_attempt }}
   110	          path: .ci/phone/ha/
   111	          if-no-files-found: error
   112	          retention-days: 14
   113	
   114	  complete-runtime:
   115	    needs: [host-contract, native-ha-contract]
   116	    runs-on: ubuntu-24.04
   117	    timeout-minutes: 10
   118	    steps:
   119	      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
   120	        with:
   121	          persist-credentials: false
   122	          ref: ${{ env.PHONE_SOURCE_SHA }}
   123	      - uses: actions/setup-python@a309ff8b426b58ec0e2a45f0f869d46889d02405 # v6.2.0
   124	        with:
   125	          python-version: "3.13.5"
   126	      - uses: actions/download-artifact@d3f86a106a0bac45b974a628896c90dbdf5c8093
   127	        with:
   128	          name: phone-host-${{ github.run_id }}-${{ github.run_attempt }}
   129	          path: .ci/phone-evidence/host
   130	      - uses: actions/download-artifact@d3f86a106a0bac45b974a628896c90dbdf5c8093
   131	        with:
   132	          name: phone-ha-${{ github.run_id }}-${{ github.run_attempt }}
   133	          path: .ci/phone-evidence/ha
   134	      - name: Verify both receipts and package every runtime dependency
   135	        run: python3 scripts/ci/phone_runtime_artifact.py package --evidence .ci/phone-evidence --out .ci/phone-dist
   136	      - uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02 # v4
   137	        with:
   138	          name: phone-runtime-${{ env.PHONE_SOURCE_SHA }}-${{ github.run_id }}-${{ github.run_attempt }}
   139	          path: |
   140	            .ci/phone-dist/*.tar.gz
   141	            .ci/phone-dist/artifact-receipt.json
   142	          if-no-files-found: error
   143	          retention-days: 30
   144	      - uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02 # v4
   145	        if: always()
   146	        with:
   147	          name: phone-packaging-log-${{ github.run_id }}-${{ github.run_attempt }}
   148	          path: /tmp/phone-runtime-artifact-*.log
   149	          if-no-files-found: error
   150	          retention-days: 14
scripts/ci/phone_runtime_artifact.py:91:    "requirements/kodi-phone-host.txt",
scripts/ci/phone_runtime_artifact.py:217:    actual_ha = importlib.metadata.version("homeassistant")
scripts/ci/phone_runtime_artifact.py:218:    require(actual_ha == HA_VERSION, "wrong_native_homeassistant")
scripts/ci/phone_runtime_artifact.py:219:    return {"python": version, "homeassistant": actual_ha}
scripts/ci/phone_runtime_artifact.py:338:            and versions.get("homeassistant") == HA_VERSION,
scripts/ci/phone_runtime_artifact.py:618:        "homeassistant": HA_VERSION,
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:13:from homeassistant import loader
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:14:from homeassistant.core import Context, HomeAssistant, SupportsResponse
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:15:from homeassistant.exceptions import HomeAssistantError
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:16:from homeassistant.helpers import config_validation as cv
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:17:from homeassistant.helpers import frame
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:18:from homeassistant.helpers.script import Script
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:19:from homeassistant.helpers.template import Template
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:50:            ("rest_command", "host_ambient_media_order"),
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:83:        if name == "rest_command.host_ambient_media_order":
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:86:            payload = self.package["rest_command"]["host_ambient_media_order"][
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:114:                "rest_command.host_ambient_media_order",
tests/kodi_fireplace_ha/test_guinea_pig_playback.py:143:                ["todo.get_items", "rest_command.host_ambient_media_order"],
tests/kodi_fireplace_ha/test_phone_power_contract.py:20:from homeassistant import bootstrap, config_entries, loader
tests/kodi_fireplace_ha/test_phone_power_contract.py:21:from homeassistant.components.websocket_api import commands
tests/kodi_fireplace_ha/test_phone_power_contract.py:22:from homeassistant.core import Context, HomeAssistant
tests/kodi_fireplace_ha/test_phone_power_contract.py:23:from homeassistant.helpers import service
tests/kodi_fireplace_ha/test_phone_power_contract.py:24:from homeassistant.helpers.entity import Entity
tests/kodi_fireplace_ha/test_phone_power_contract.py:25:from homeassistant.helpers.json import ExtendedJSONEncoder
tests/kodi_fireplace_ha/test_phone_power_contract.py:26:from homeassistant.helpers.template import Template
tests/kodi_fireplace_ha/test_phone_power_contract.py:29:sys.path.insert(0, str(HOST))
tests/kodi_fireplace_ha/test_fresh_status_rest.py:13:from homeassistant import loader
tests/kodi_fireplace_ha/test_fresh_status_rest.py:14:from homeassistant.components.rest import create_rest_data_from_config
tests/kodi_fireplace_ha/test_fresh_status_rest.py:15:from homeassistant.components.rest.schema import CONFIG_SCHEMA
tests/kodi_fireplace_ha/test_fresh_status_rest.py:16:from homeassistant.core import HomeAssistant
tests/kodi_fireplace_ha/test_fresh_status_rest.py:17:from homeassistant.helpers import frame
tests/kodi_fireplace_ha/test_fresh_status_rest.py:18:from homeassistant.helpers.template import Template
tests/kodi_fireplace_ha/test_fresh_status_rest.py:35:            raw = package["rest"][0]
tests/kodi_fireplace_ha/test_fresh_status_rest.py:36:            config = CONFIG_SCHEMA({"rest": package["rest"]})["rest"][0]
tests/kodi_fireplace_ha/test_fresh_status_rest.py:74:                rest = create_rest_data_from_config(hass, config)
tests/kodi_fireplace_ha/test_fresh_status_rest.py:75:                await rest.async_update()
tests/kodi_fireplace_ha/test_fresh_status_rest.py:76:                self.assertIsNone(rest.last_exception)
tests/kodi_fireplace_ha/test_fresh_status_rest.py:77:                proof = json.loads(rest.data)
tests/kodi_fireplace_ha/test_living_room_fireplace.py:16:from homeassistant import loader
tests/kodi_fireplace_ha/test_living_room_fireplace.py:17:from homeassistant.core import Context, HomeAssistant, State, SupportsResponse
tests/kodi_fireplace_ha/test_living_room_fireplace.py:18:from homeassistant.exceptions import HomeAssistantError
tests/kodi_fireplace_ha/test_living_room_fireplace.py:19:from homeassistant.helpers import config_validation as cv
tests/kodi_fireplace_ha/test_living_room_fireplace.py:20:from homeassistant.helpers import frame
tests/kodi_fireplace_ha/test_living_room_fireplace.py:21:from homeassistant.helpers.entity import Entity
tests/kodi_fireplace_ha/test_living_room_fireplace.py:22:from homeassistant.helpers.script import Script, script_stack_cv
tests/kodi_fireplace_ha/test_living_room_fireplace.py:23:from homeassistant.helpers.template import Template
tests/kodi_fireplace_ha/test_living_room_fireplace.py:24:from homeassistant.helpers.trace import trace_clear, trace_get
tests/kodi_fireplace_ha/test_living_room_fireplace.py:25:from homeassistant.util import dt as dt_util
tests/kodi_fireplace_ha/test_living_room_fireplace.py:125:        self.rest_status = 200
tests/kodi_fireplace_ha/test_living_room_fireplace.py:126:        self.rest_overrides = {}
tests/kodi_fireplace_ha/test_living_room_fireplace.py:156:            ("homeassistant", "update_entity"),
tests/kodi_fireplace_ha/test_living_room_fireplace.py:171:                "rest_command",
tests/kodi_fireplace_ha/test_living_room_fireplace.py:182:            "rest_command.host_kodi_fireplace": self.start_playback,
tests/kodi_fireplace_ha/test_living_room_fireplace.py:183:            "rest_command.host_kodi_fireplace_preflight": self.preflight,
tests/kodi_fireplace_ha/test_living_room_fireplace.py:184:            "rest_command.host_kodi_fireplace_control": self.control,
tests/kodi_fireplace_ha/test_living_room_fireplace.py:185:            "homeassistant.update_entity": self.refresh_readiness,
tests/kodi_fireplace_ha/test_living_room_fireplace.py:248:        payload = self.package["rest_command"]["host_kodi_fireplace"]["payload"]
tests/kodi_fireplace_ha/test_living_room_fireplace.py:262:            **self.rest_overrides,
tests/kodi_fireplace_ha/test_living_room_fireplace.py:268:        return {"status": self.rest_status, "content": response}
tests/kodi_fireplace_ha/test_living_room_fireplace.py:378:            if action == "rest_command.host_kodi_fireplace"
tests/kodi_fireplace_ha/test_living_room_fireplace.py:396:            ("homeassistant.update_entity", {"entity_id": [READINESS]}),
tests/kodi_fireplace_ha/test_living_room_fireplace.py:409:            ["rest_command.host_kodi_fireplace_preflight"],
tests/kodi_fireplace_ha/test_living_room_fireplace.py:421:            ["rest_command.host_kodi_fireplace_preflight"],
tests/kodi_fireplace_ha/test_living_room_fireplace.py:450:                    ("rest_command.host_kodi_fireplace_control", {"action": action}),
tests/kodi_fireplace_ha/test_living_room_fireplace.py:484:                if call[0] != "rest_command.host_kodi_fireplace_preflight"
tests/kodi_fireplace_ha/test_living_room_fireplace.py:487:                ("homeassistant.update_entity", {"entity_id": [PROJECTOR]}),
tests/kodi_fireplace_ha/test_living_room_fireplace.py:490:                    "rest_command.host_kodi_fireplace",
tests/kodi_fireplace_ha/test_living_room_fireplace.py:493:                ("homeassistant.update_entity", {"entity_id": [READINESS]}),
tests/kodi_fireplace_ha/test_living_room_fireplace.py:524:                ("homeassistant.update_entity", {"entity_id": [PROJECTOR]}),
tests/kodi_fireplace_ha/test_living_room_fireplace.py:547:            self.assertLogs("homeassistant.helpers.entity", level="ERROR"),
tests/kodi_fireplace_ha/test_living_room_fireplace.py:561:        with self.assertLogs("homeassistant.helpers.entity", level="ERROR") as captured:
tests/kodi_fireplace_ha/test_living_room_fireplace.py:577:                if call[0] != "rest_command.host_kodi_fireplace_preflight"
tests/kodi_fireplace_ha/test_living_room_fireplace.py:579:            [("homeassistant.update_entity", {"entity_id": [PROJECTOR]})],
tests/kodi_fireplace_ha/test_living_room_fireplace.py:643:        self.rest_overrides = {"repeat": "one"}
tests/kodi_fireplace_ha/test_living_room_fireplace.py:683:    async def test_fresh_previous_request_rest_receipt_is_rejected(self) -> None:
tests/kodi_fireplace_ha/test_living_room_fireplace.py:684:        self.rest_overrides = {"request_id": "previous-command"}
tests/kodi_fireplace_ha/test_living_room_fireplace.py:689:    async def test_rest_receipt_without_advancing_time_is_rejected(self) -> None:
tests/kodi_fireplace_ha/test_living_room_fireplace.py:690:        self.rest_overrides = {"progressing": False}
tests/kodi_fireplace_ha/test_living_room_fireplace.py:697:        self.rest_overrides = {"title": title}
tests/kodi_fireplace_ha/test_living_room_fireplace.py:711:        self.rest_overrides = dict(assessment)
tests/kodi_fireplace_ha/test_living_room_fireplace.py:717:        published = self.package["rest"][0]["sensor"][0]["json_attributes"]
tests/kodi_fireplace_ha/test_living_room_fireplace.py:728:    async def test_valid_rest_receipt_cannot_hide_invalid_sensor_proof(self) -> None:
tests/kodi_fireplace_ha/test_living_room_fireplace.py:750:    async def test_valid_rest_receipt_cannot_hide_unavailable_or_stopped_sensor(
tests/kodi_fireplace_ha/test_living_room_fireplace.py:824:                        if call[0] != "rest_command.host_kodi_fireplace_preflight"
tests/kodi_fireplace_ha/test_living_room_fireplace.py:826:                    [("homeassistant.update_entity", {"entity_id": [PROJECTOR]})],
rg: .venv: No such file or directory (os error 2)
rg: /home/ultra/work/ha-ambient-review-20261206/.venv: No such file or directory (os error 2)
.github/workflows/build-uxplay-kodi.yml
.github/workflows/kodi-youtube-official-repair.yml
.github/workflows/kodi-phone-artifact.yml
.github/workflows/kodi-fireplace.yml
.github/workflows/kodi-inputstream-portable.yml
scripts/gen_manifest_requirements.py
scripts/ci/uxplay-kodi-source.json
scripts/ci/phone_runtime_artifact.py
scripts/host/ha_kodi_fireplace_events.py
scripts/host/ha_kodi_youtube_manifest.py
scripts/host/ha_kodi_fireplace_readiness.py
scripts/host/airplay/uxplay-kodi.patch
scripts/host/airplay/kodi_renderer.h
scripts/host/airplay/kodi_renderer.cpp
scripts/host/ha_kodi_fireplace.py
scripts/host/kodi-memory-prestart.conf
scripts/host/ha_kodi_fireplace_policy.py
scripts/host/ha_kodi_fireplace_rotation.py
scripts/host/kodi_fireplaces.json
scripts/host/ha_kodi_prestart.py
scripts/host/ha_kodi_youtube_resolve.py
scripts/host/kodi/plugin.video.hayoutube/phone_pairing.py
tests/physical_desktop/test_manifest.py
tests/custom_components/home_generative_agent/test_trigger_scheduler.py
tests/custom_components/home_generative_agent/test_event_driven_trigger.py
tests/airplay/test_runtime_manifest.py
tests/kodi_fireplace/test_phone_isolated_dependency.py
tests/kodi_fireplace/test_phone_cast_prepare.py
tests/kodi_fireplace/test_phone_cast_backend.py
tests/kodi_fireplace/test_phone_cast_adapter.py
tests/kodi_fireplace/test_phone_native_lifecycle.py
tests/kodi_fireplace/test_phone_cast_host.py
tests/kodi_fireplace/test_phone_review_regressions.py
tests/kodi_fireplace/test_phone_native_backend.py
tests/kodi_fireplace/test_phone_isolated_runtime.py
tests/kodi_fireplace/phone_installation_fixture.py
tests/kodi_fireplace/test_kodi_prestart.py
tests/kodi_fireplace/test_phone_artifact_gate.py
tests/kodi_fireplace/test_phone_bundle_import.py
tests/kodi_fireplace/test_phone_bridge.py
tests/kodi_fireplace/test_restoration_return.py
tests/kodi_fireplace/test_phone_http.py
tests/kodi_fireplace/test_phone_pairing_ui.py
tests/kodi_fireplace/phone_endpoint_fixture.py
tests/kodi_fireplace/test_phone_real_fireplace.py
tests/kodi_fireplace/test_phone_coordinator.py
tests/kodi_fireplace/test_phone_cast_upstream.py
tests/kodi_fireplace/test_phone_native_boundaries.py
tests/kodi_fireplace/test_phone_completed_review.py
tests/kodi_fireplace/test_phone_final_boundaries.py
tests/ekf_appliances/test_kodi_text_bridge.py
tests/kodi_fireplace/test_manifest_http.py
tests/kodi_fireplace/test_phone_bridge_client.py
tests/kodi_fireplace/test_phone_native_events.py
tests/kodi_fireplace/test_phone_cast.py
tests/kodi_fireplace/test_phone_fireplace_seam.py
tests/kodi_fireplace/test_phone_power.py
tests/ekf_appliances/test_kodi_t9_contract.py
tests/ekf_appliances/test_host_kodi_power_status.py
tests/ekf_appliances/test_kodi_keyboard_provider.py
tests/ekf_appliances/test_kodi_keyboard_client.py
tests/kodi_fireplace_ha/test_fresh_status_rest.py
tests/kodi_fireplace_ha/test_phone_power_contract.py

exec
/bin/bash -lc "sed -n '1,150p' tests/kodi_fireplace_ha/test_fresh_status_rest.py; sed -n '1,270p' scripts/ci/phone_runtime_artifact.py; rg -n 'jsonpath-python|xmltodict|2026.9.3' .github requirements tests/kodi_fireplace/test_phone_artifact_gate.py /home/ultra/work/ha-ambient-review-20261206/rig.yaml; python3 -B -c 'import sys, importlib.metadata as m; print(sys.version); print([(n, [(d.version,str(d.locate_file(\"\"))) for d in m.distributions() if d.metadata[\"Name\"].lower()==n]) for n in (\"homeassistant\",\"jsonpath-python\",\"xmltodict\")])'; cat /home/ultra/.codex/skills/shell-timeouts/SKILL.md /home/ultra/.codex/skills/task-completion-selfcheck/SKILL.md; ls -d /tmp/*ha* /tmp/*ambient* /home/ultra/.cache/uv" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
 exited 2 in 30ms:
# Copyright (c) 2026 alex-mextner
"""Validate the real YAML with HA's native REST schema and HTTP transport."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from aiohttp import web
from homeassistant import loader
from homeassistant.components.rest import create_rest_data_from_config
from homeassistant.components.rest.schema import CONFIG_SCHEMA
from homeassistant.core import HomeAssistant
from homeassistant.helpers import frame
from homeassistant.helpers.template import Template
from test_living_room_fireplace import load_package

ROOT = Path(__file__).resolve().parents[2]


class FreshRestTransportTests(unittest.IsolatedAsyncioTestCase):
    """One explicit sensor refresh must receive the fresh POST response itself."""

    async def test_actual_sensor_uses_bounded_status_post_with_native_ha_transport(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as directory:
            hass = HomeAssistant(directory)
            loader.async_setup(hass)
            frame.async_setup(hass)
            package = load_package(ROOT / "packages/living_room_fireplace.yaml")
            raw = package["rest"][0]
            config = CONFIG_SCHEMA({"rest": package["rest"]})["rest"][0]
            calls = []

            async def status(request: web.Request) -> web.Response:
                payload = await request.text()
                calls.append((request.method, payload, dict(request.headers)))
                if request.method == "POST" and json.loads(payload) == {
                    "action": "status"
                }:
                    return web.json_response(
                        {
                            "state": "playing",
                            "owned": True,
                            "file_matches": True,
                            "progressing": True,
                            "repeat": "off",
                            "request_id": "ha-current",
                            "observed_at": datetime.now(UTC).isoformat(),
                            "error": None,
                        }
                    )
                return web.json_response(
                    {
                        "state": "unknown",
                        "progressing": False,
                        "error": "stale_observation",
                    }
                )

            app = web.Application()
            app.router.add_route("*", "/kodi/fireplace", status)
            runner = web.AppRunner(app)
            await runner.setup()
            site = web.TCPSite(runner, "127.0.0.1", 0)
            await site.start()
            try:
                port = site._server.sockets[0].getsockname()[1]
                config["resource"] = f"http://127.0.0.1:{port}/kodi/fireplace"
                rest = create_rest_data_from_config(hass, config)
                await rest.async_update()
                self.assertIsNone(rest.last_exception)
                proof = json.loads(rest.data)
                state = Template(raw["sensor"][0]["value_template"], hass).async_render(
                    {"value_json": proof}
                )
                self.assertEqual(state, "playing")
                self.assertTrue(
                    proof["owned"] and proof["file_matches"] and proof["progressing"]
                )
                self.assertEqual(len(calls), 1)
                method, payload, headers = calls[0]
                self.assertEqual(method, "POST")
                self.assertEqual(json.loads(payload), {"action": "status"})
                self.assertEqual(headers["X-HA-Host-Token"], "host_actions_token")
                self.assertEqual(headers["Content-Type"], "application/json")
                self.assertEqual(raw["timeout"], 3)
                self.assertEqual(raw["scan_interval"], 86400)
            finally:
                await runner.cleanup()
                await hass.async_stop(force=True)
# Copyright (C) 2026 alex-mextner
"""Run real hosted contracts and package their exact source/mode dependency closure."""

from __future__ import annotations

import argparse
import ast
import gzip
import hashlib
import importlib.metadata
import io
import json
import os
import platform
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import traceback
import unittest
import zipfile
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[2]
HA_VERSION = "2026.9.3"
HOST_PYTHON = "3.13.5"
WHEEL = "websocket_client-1.8.0-py3-none-any.whl"
WHEEL_SHA256 = "17b44cc997f5c498e809b22cdf2d9c7a9e71c02c8cc2b6c56e7c2d1239bfa526"
WHEEL_URL = (
    "https://files.pythonhosted.org/packages/5a/84/44687a29792a70e111c5c477230a72c4b957d88d16141199bf9acb7537a3/"
    + WHEEL
)
UPSTREAM_REPOSITORY = "giaur500/plugin.video.ytdlpcast"
UPSTREAM_COMMIT = "d35a41e1f665570a7a8a2638377e391a476bd276"
SMARTTUBE_REPOSITORY = "primez-x/plugin.video.smarttube"
SMARTTUBE_COMMIT = "97520cdb1c37ad78a3c3346b867bfed68c12de2a"
SMARTTUBE_LICENSE = "LICENSES/GPL-2.0-only"
SMARTTUBE_LICENSE_SHA256 = (
    "39db8f9acf036595a2566ea3fe560bc7bd65d8749f088e0f4a4ef2f8a6cb4b34"
)
MAX_DEPENDENCY_BYTES = 1024 * 1024
MAX_SOURCE_BYTES = 128 * 1024
MIN_LICENSE_BYTES = 100
HOST_MODULES = (
    "ha-host-actions.py",
    "ha_host_bundle.py",
    "ha_host_ambient_media.py",
    "ha_host_dnsmasq.py",
    "ha_host_audit.py",
    "ha_host_media.py",
    "ha_host_http.py",
    "ha_host_fireplace.py",
    "ha_host_media_intent.py",
    "ha_host_airplay.py",
    "ha_host_airplay_intent.py",
    "ha_kodi_fireplace.py",
    "ha_kodi_fireplace_rotation.py",
    "ha_kodi_fireplace_policy.py",
    "ha_kodi_fireplace_readiness.py",
    "ha_kodi_fireplace_events.py",
    "ha_kodi_youtube_manifest.py",
    "ha_kodi_youtube_resolve.py",
    "kodi_fireplaces.json",
    "ha_youtube_cast.py",
    "ha_youtube_cast_backend.py",
    "ha_youtube_cast_bridge.py",
    "ha_youtube_cast_host.py",
    "ha_youtube_cast_installation.py",
    "ha_youtube_cast_installation.json",
    "ha_youtube_cast_power.py",
    "ha_youtube_cast_websocket.py",
    "ha_youtube_cast_prepare.py",
    "ha_youtube_cast_runtime.py",
    "ha_youtube_cast_service.py",
    "ha_youtube_cast_upstream.py",
    "ha_youtube_cast_upstream.json",
    "ha-host-actions.service",
    "ha-youtube-cast.service",
)
EXTRA_SOURCE = {
    "LICENSE",
    "requirements/kodi-phone-host.txt",
    "packages/living_room_fireplace.yaml",
    "packages/ambient_media.yaml",
    "scripts/ha/morskie_svinki_na_proektore.json",
    "tests/fireplace_media/fixtures/guinea-pig-playback-before.json",
    "scripts/host/guinea_pig_discover.py",
    "docs/kodi-phone-casting.md",
    "docs/kodi-phone-favourite.json",
    "scripts/ci/phone_runtime_artifact.py",
    ".github/workflows/kodi-phone-artifact.yml",
}
SOURCE_PREFIXES = (
    "scripts/host/kodi/plugin.video.hayoutube/",
    "scripts/host/kodi/service.ha.fireplace/",
    "custom_components/ekf_appliances/",
    "tests/kodi_fireplace/",
    "tests/kodi_fireplace_ha/",
)
REQUIRED_MODULES = {
    "host": {
        "test_phone_isolated_runtime",
        "test_phone_isolated_dependency",
        "test_phone_real_fireplace",
        "test_phone_cast_upstream",
        "test_airplay_coordinator",
        "test_airplay_bridge",
        "test_phone_http",
        "test_phone_artifact_gate",
    },
    "ha": {"test_phone_power_contract", "test_living_room_fireplace"},
}
MIN_TESTS = {"host": 500, "ha": 20}


def require(condition: Any, message: str) -> None:
    """Reject an unmet artifact contract with a fixed diagnostic."""
    if not condition:
        raise RuntimeError(message)


def json_bytes(value: Any) -> bytes:
    """Serialize evidence deterministically for byte and digest comparison."""
    return (
        json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    ).encode()


def sha256(payload: bytes) -> str:
    """Identify exact source, dependency, and artifact payload bytes."""
    return hashlib.sha256(payload).hexdigest()


def git(*arguments: str) -> bytes:
    """Inspect the checked out commit without executing shell text."""
    executable = shutil.which("git")
    require(executable, "git_missing")
    return subprocess.check_output([executable, *arguments], cwd=ROOT)  # noqa: S603 - fixed git inspection commands, never a shell.


def hosted_context() -> tuple[str, str]:
    """Require the actual hosted runner and the requested exact checkout."""
    require(os.environ.get("GITHUB_ACTIONS") == "true", "genuine_hosted_ci_required")
    require(
        os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted",
        "hosted_runner_required",
    )
    head = git("rev-parse", "HEAD").decode().strip()
    require(head == os.environ.get("PHONE_SOURCE_SHA"), "checkout_commit_mismatch")
    return os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"]


def source_manifest() -> dict[str, Any]:
    """Bind every tracked source byte and its actual filesystem mode before testing."""
    git("diff", "HEAD", "--exit-code", "--quiet")
    files = []
    for record in git("ls-files", "--stage", "-z").split(b"\0"):
        if not record:
            continue
        header, raw_path = record.split(b"\t", 1)
        mode, blob, stage = header.decode().split()
        require(stage == "0", "unmerged_source_index")
        relative = raw_path.decode()
        path = ROOT / relative
        if mode == "160000":
            digest = sha256(blob.encode())
        elif mode == "120000":
            require(path.is_symlink(), "source_symlink_mode_drift")
            digest = sha256(os.readlink(path).encode())  # noqa: PTH115 - preserve the exact unnormalized symlink target bytes.
        else:
            expected_mode = {"100644": 0o644, "100755": 0o755}.get(mode)
            metadata = path.lstat()
            require(
                stat.S_ISREG(metadata.st_mode)
                and stat.S_IMODE(metadata.st_mode) == expected_mode,
                "source_file_mode_drift:" + relative,
            )
            digest = sha256(path.read_bytes())
        files.append(
            {"path": relative, "mode": mode, "git_blob": blob, "sha256": digest}
        )
    return {
        "schema": "phone-source-manifest/v1",
        "head": git("rev-parse", "HEAD").decode().strip(),
        "tree": git("rev-parse", "HEAD^{tree}").decode().strip(),
        "files": files,
    }


def test_ids(suite: unittest.TestSuite) -> list[str]:
    """Record every discovered test identity before the runner consumes it."""
    result = []
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            result.extend(test_ids(item))
        else:
            result.append(item.id())
    return result


def runtime_versions(kind: str) -> dict[str, str]:
    """Check real installed versions before the relevant tests execute."""
    version = platform.python_version()
    if kind == "host":
        require(version == HOST_PYTHON, "wrong_host_python")
        return {"python": version}
    require(version.startswith("3.14."), "wrong_native_ha_python")
    actual_ha = importlib.metadata.version("homeassistant")
    require(actual_ha == HA_VERSION, "wrong_native_homeassistant")
    return {"python": version, "homeassistant": actual_ha}


def receipt(kind: str, destination: Path) -> None:
    """Run the real unittest loader and runner; record their observed counts."""
    run_id, attempt = hosted_context()
    versions = runtime_versions(kind)
    destination.mkdir(parents=True, exist_ok=True)
    before = source_manifest()
    started = datetime.now(UTC).isoformat()
    timer = time.monotonic()
    directory = "tests/kodi_fireplace" if kind == "host" else "tests/kodi_fireplace_ha"
    suite = unittest.defaultTestLoader.discover(
        str(ROOT / directory), pattern="test_*.py"
    )
    identities = test_ids(suite)
    modules = dict(
        sorted(Counter(name.split(".", 1)[0] for name in identities).items())
    )
    require(
        REQUIRED_MODULES[kind] <= modules.keys(), "required_contract_module_missing"
    )
    require(len(identities) >= MIN_TESTS[kind], "incomplete_contract_discovery")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    after = source_manifest()
    unchanged = before == after
    value = {
        "schema": "phone-ci-receipt/v1",
        "kind": kind,
        "head": before["head"],
        "tree": before["tree"],
        "source_manifest_sha256": sha256(json_bytes(before)),
        "run_id": run_id,
        "run_attempt": attempt,
        "versions": versions,
        "tests": result.testsRun,
        "discovered": len(identities),
        "modules": modules,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "skips": len(result.skipped),
        "success": result.wasSuccessful() and not result.skipped and unchanged,
        "source_unchanged": unchanged,
        "started_at": started,
        "finished_at": datetime.now(UTC).isoformat(),
        "seconds": round(time.monotonic() - timer, 3),
    }
    (destination / (kind + "-source-manifest.json")).write_bytes(json_bytes(before))
    (destination / (kind + "-receipt.json")).write_bytes(json_bytes(value))
    sys.stdout.write(
        json.dumps(
            {
rg: /home/ultra/work/ha-ambient-review-20261206/rig.yaml: No such file or directory (os error 2)
.github/workflows/evening-scene.yml:32:      - name: Validate schema and behavior with Home Assistant 2026.9.3
.github/workflows/evening-scene.yml:44:            ghcr.io/home-assistant/home-assistant:2026.9.3 -c '
.github/workflows/evening-scene.yml:59:                      print(json.dumps({"home_assistant": "2026.9.3", "script": "living_room_evening", "actions": len(script["sequence"]), "schema": "passed"}))
.github/workflows/evening-scene.yml:69:            ghcr.io/home-assistant/home-assistant:2026.9.3 \
.github/workflows/kodi-phone-artifact.yml:94:            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
.github/workflows/plant-care.yml:89:          ghcr.io/home-assistant/home-assistant:2026.9.3
.github/workflows/kodi-fireplace.yml:62:            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
.github/workflows/vacuum-voice.yml:38:          python3 -m pip install 'ruff==0.15.13' 'homeassistant==2026.9.3'
requirements/desktop-integration-ci.txt:2:homeassistant==2026.9.3
requirements/remote-routing-ci.txt:3:homeassistant==2026.9.3
requirements/remote-routing-ci.txt:14:jsonpath-python==1.1.6
requirements/remote-routing-ci.txt:15:xmltodict==1.0.4
requirements/test-entity-note.txt:4:homeassistant==2026.9.3
3.14.4 (main, Aug 20 2026, 10:41:58) [GCC 15.2.0]
[('homeassistant', []), ('jsonpath-python', []), ('xmltodict', [])]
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
ls: cannot access '/tmp/*ambient*': No such file or directory
/home/ultra/.cache/uv
/tmp/brh-hermetic-44p5pnha
/tmp/chatapp-android-on-target-29w9cdva.log
/tmp/chatapp-android-on-target-kaj8lxsc.log
/tmp/chatapp-android-on-target-klwlgpp8.log
/tmp/chatapp-android-on-target-pui96p7o.log
/tmp/chatapp-build-input-qz6t8fdv.log
/tmp/chatapp-build-input-r_p536ty.log
/tmp/chatapp-build-input-yeybcs42.log
/tmp/chatapp-release-1jg1livs.log
/tmp/chatapp-release-1oh73v_v.log
/tmp/chatapp-release-1xrxe_hu.log
/tmp/chatapp-release-40twnvof.log
/tmp/chatapp-release-5jhvx5i0.log
/tmp/chatapp-release-6c53xdxy.log
/tmp/chatapp-release-8chehpon.log
/tmp/chatapp-release-_5ng34i0.log
/tmp/chatapp-release-as_3hl59.log
/tmp/chatapp-release-f50ri7_4.log
/tmp/chatapp-release-f_arggq7.log
/tmp/chatapp-release-fvus08f2.log
/tmp/chatapp-release-h3p4rk99.log
/tmp/chatapp-release-hnh5ib0n.log
/tmp/chatapp-release-my1gwk77.log
/tmp/chatapp-release-ng564d58.log
/tmp/chatapp-release-tf5cwvbl.log
/tmp/chatapp-release-zfiu6pb0.log
/tmp/chatapp-source-review-IGE5Lkx8
/tmp/chatgpt-caller-assets-cqfoupu_.log
/tmp/chatgpt-caller-prepare-i8sapeqf.log
/tmp/chatgpt-caller-runtime-1yihks64
/tmp/chatgpt-caller-runtime-32k6nqar
/tmp/chatgpt-caller-runtime-nu3xxyj4
/tmp/chatgpt-original-carrier-oqhxqm_7.log
/tmp/chatgpt-original-render-binding-5zjup87l.log
/tmp/chatgpt-policy-fixture-15tf6pk8
/tmp/chatgpt-policy-fixture-2ts9r_n4
/tmp/chatgpt-policy-fixture-2y9y9ds2
/tmp/chatgpt-policy-fixture-3wt6phpg
/tmp/chatgpt-policy-fixture-5lwyjkrl
/tmp/chatgpt-policy-fixture-6_2f1qvh
/tmp/chatgpt-policy-fixture-7xrk34z5
/tmp/chatgpt-policy-fixture-ef88a1_f
/tmp/chatgpt-policy-fixture-f81qb5rx
/tmp/chatgpt-policy-fixture-giwc514i
/tmp/chatgpt-policy-fixture-gmb2znfg
/tmp/chatgpt-policy-fixture-h_7jigvf
/tmp/chatgpt-policy-fixture-hvkg11h2
/tmp/chatgpt-policy-fixture-j_dzwqzw
/tmp/chatgpt-policy-fixture-khy5ipho
/tmp/chatgpt-policy-fixture-kohna18i
/tmp/chatgpt-policy-fixture-ou3z3k2p
/tmp/chatgpt-policy-fixture-pkuz5bl4
/tmp/chatgpt-policy-fixture-qlhvk131
/tmp/chatgpt-policy-fixture-rpncl4ns
/tmp/chatgpt-policy-fixture-smuo68yg
/tmp/chatgpt-policy-fixture-v0f8cvpn
/tmp/chatgpt-policy-fixture-wh0apr6s
/tmp/chatgpt-policy-fixture-wlkmikuc
/tmp/chatgpt-policy-fixture-wlzeg8rx
/tmp/chatgpt-policy-fixture-yq65euus
/tmp/chatgpt-policy-fixture-ytlrsxc7
/tmp/chatgpt-retained-source-43cizpuu.log
/tmp/chatgpt-retained-source-5lfpq_6y.log
/tmp/chatgpt-retained-source-8h5eroky.log
/tmp/chatgpt-retained-source-ft7fdfia.log
/tmp/chatgpt-retained-source-gh9b8et9.log
/tmp/chatgpt-retained-source-vry7n974.log
/tmp/chatgpt-rig-source-yb9ijjs_.log
/tmp/chatgpt-tg-bin-5w9Z4K
/tmp/chatgpt-tg-cfg-ShwxWE
/tmp/chats
/tmp/cvgate-test-2hphaqx_
/tmp/cvgate-test-6hwbwham
/tmp/cvgate-test-bsfyzha3
/tmp/cvgate-test-haosj1gs
/tmp/cvgate-test-o2ud2hai
/tmp/cvgate-test-plbfahai
/tmp/cvgate-test-shafe9dm
/tmp/cvgate-test-vcv7ikha
/tmp/e2e-kill-7havki3w
/tmp/guardian-pm-shadow-repro.py
/tmp/ha-airplay-20261206T191952-vmzmaat2
/tmp/ha-airplay-20261206T191953-w3i57iis
/tmp/ha-airplay-20261206T191954-pbpc2nyw
/tmp/ha-airplay-20261206T191955-9tbvrfss
/tmp/ha-airplay-20261206T192105-hhfloina
/tmp/ha-airplay-20261206T192240-v2i95ir4
/tmp/ha-airplay-20261206T192241-dmum8wb4
/tmp/ha-airplay-20261206T195034-v9sjqifk
/tmp/ha-airplay-20261206T195035-c3clasm5
/tmp/ha-airplay-20261206T195036-8ckmy2jr
/tmp/ha-airplay-20261206T195041-yq127svg
/tmp/ha-airplay-20261206T195044-9jpw16fl
/tmp/ha-airplay-20261206T195200-tpc1mjuz
/tmp/ha-airplay-20261206T195201-yq_2owvl
/tmp/ha-airplay-20261206T195203-yn_ed29q
/tmp/ha-airplay-20261206T195204-63tpz014
/tmp/ha-airplay-20261206T195208-6oyf7fzy
/tmp/ha-airplay-20261206T195749-ucg7fo1i
/tmp/ha-airplay-20261206T195750-w1c6nq9y
/tmp/ha-airplay-20261206T195751-54di_m0f
/tmp/ha-airplay-20261206T195755-clyurok7
/tmp/ha-airplay-20261206T195759-qrdkc7lg
/tmp/ha-host-actions-media-0rjemrsx
/tmp/ha-host-actions-media-0usww2f9
/tmp/ha-host-actions-media-264y93_v
/tmp/ha-host-actions-media-49ac72tu
/tmp/ha-host-actions-media-apbn0ipa
/tmp/ha-host-actions-media-bn2588v4
/tmp/ha-host-actions-media-l9ew0bl9
/tmp/ha-host-actions-media-qrr6fp4i
/tmp/ha-host-actions-media-tu56olh4
/tmp/ha-host-actions-media-zz3znyww
/tmp/ha-kodi-history-011nqjj8
/tmp/ha-kodi-history-08ymlsni
/tmp/ha-kodi-history-6ra4dvo6
/tmp/ha-kodi-history-7ettemla
/tmp/ha-kodi-history-7l03ckg7
/tmp/ha-kodi-history-89sptfvg
/tmp/ha-kodi-history-8ly2fja0
/tmp/ha-kodi-history-_w380cka
/tmp/ha-kodi-history-a6tk504z
/tmp/ha-kodi-history-bm426am6
/tmp/ha-kodi-history-d0f0yeek
/tmp/ha-kodi-history-damkadw0
/tmp/ha-kodi-history-di5wghrs
/tmp/ha-kodi-history-dpsjabbh
/tmp/ha-kodi-history-hx3g6n5h
/tmp/ha-kodi-history-ixlt7owq
/tmp/ha-kodi-history-k99u40ri
/tmp/ha-kodi-history-ovs8kfjm
/tmp/ha-kodi-history-p0r7537q
/tmp/ha-kodi-history-p3kzruhi
/tmp/ha-kodi-history-qco34ifh
/tmp/ha-kodi-history-rqwo9y6d
/tmp/ha-kodi-history-uyjaiz66
/tmp/ha-kodi-history-zao371q8
/tmp/ha-printer-card-correctness-pytest-20261118-uv
/tmp/ha-printer-cards-policy-20261118
/tmp/ha-review-cancel-ub187
/tmp/ha-review-final-extract-1jiyy1vk
/tmp/ha-review-final-extract-3veaww_h
/tmp/ha-review-final-extract-581gg_x0
/tmp/ha-review-final-extract-a8ivok12
/tmp/ha-review-final-extract-bkznuuw0
/tmp/ha-review-final-extract-f8c_ozj2
/tmp/ha-review-final-extract-qq8g3nib
/tmp/ha-review-final-extract-w1302n2q
/tmp/ha-review-final-extract-zqwyew4j
/tmp/ha-review-progress-07_dodko
/tmp/ha-review-progress-1h0210r1
/tmp/ha-review-progress-25i9u3g9
/tmp/ha-review-progress-3juav74i
/tmp/ha-review-progress-3qwgbfls
/tmp/ha-review-progress-3r_jyeuw
/tmp/ha-review-progress-5voiajjw
/tmp/ha-review-progress-6dgqouhn
/tmp/ha-review-progress-6ipa5k21
/tmp/ha-review-progress-7jkzvt38
/tmp/ha-review-progress-9yula0nr
/tmp/ha-review-progress-_la6i2c0
/tmp/ha-review-progress-_mbawu7d
/tmp/ha-review-progress-a6jn6arl
/tmp/ha-review-progress-dc0otc18
/tmp/ha-review-progress-fbdwywp9
/tmp/ha-review-progress-fer1e_tu
/tmp/ha-review-progress-idu5v580
/tmp/ha-review-progress-ieb6oomg
/tmp/ha-review-progress-il84y_dh
/tmp/ha-review-progress-jrou0usi
/tmp/ha-review-progress-lx_ls2nj
/tmp/ha-review-progress-nsbp3r89
/tmp/ha-review-progress-penycccx
/tmp/ha-review-progress-py24zz7t
/tmp/ha-review-progress-q2ppwur2
/tmp/ha-review-progress-qahcihlr
/tmp/ha-review-progress-qc3w51d7
/tmp/ha-review-progress-qkbmanry
/tmp/ha-review-progress-rcrs0ubc
/tmp/ha-review-progress-rdkebrmh
/tmp/ha-review-progress-s43w5k9r
/tmp/ha-review-progress-u58_elg5
/tmp/ha-review-progress-wgs25ml3
/tmp/ha-review-progress-whzj6ytf
/tmp/ha-review-progress-zwwavyf6
/tmp/ha-torrent-search-20261114
/tmp/ha-torrent-search-in9gi4zi
/tmp/hashes_after.txt
/tmp/hashes_before.txt
/tmp/hcb-stage1068-phase-sggd0rfb.log
/tmp/hsw-omp-test-7fThab
/tmp/hsw-omp-test-Sha5h6
/tmp/hsw-omp-test-ZhWbha
/tmp/hsw-omp-test-jhaPSQ
/tmp/hsw-omp-test-xs79ha
/tmp/hyp1012-containment-hafChy
/tmp/hyper-public-sync-20261205T000844Z-IahazdaT
/tmp/intent-ledger-9cha7I
/tmp/kg-cache-8dhalvrt
/tmp/playwright-artifacts-6DIZha
/tmp/playwright-artifacts-Fdha8i
/tmp/playwright-artifacts-TOhaZs
/tmp/playwright-artifacts-haEtEp
/tmp/playwright-artifacts-hajx7H
/tmp/playwright_chromiumdev_profile-AW5Jha
/tmp/playwright_chromiumdev_profile-Gj8bha
/tmp/playwright_chromiumdev_profile-haIN2r
/tmp/playwright_chromiumdev_profile-haIXpA
/tmp/playwright_chromiumdev_profile-haq4BI
/tmp/playwright_chromiumdev_profile-havHCf
/tmp/playwright_chromiumdev_profile-tFOhal
/tmp/playwright_chromiumdev_profile-y4haPf
/tmp/res_chain.py
/tmp/review-cli-codex-rdikyhap
/tmp/review-retry-log-9gqzbhae
/tmp/review-retry-log-a9jhab0t
/tmp/review-retry-log-hagppsa1
/tmp/review-retry-log-hbwhzhar
/tmp/review-retry-log-hl64jhaq
/tmp/review-retry-log-qgfc4ha7
/tmp/review-sessions-test-24h_ha5a
/tmp/review-sessions-test-4wu6b8ha
/tmp/review-sessions-test-fvjuxlha
/tmp/review-sessions-test-ha0p3fuk
/tmp/review-sessions-test-ha7clsrr
/tmp/review-sessions-test-haxjxjoz
/tmp/review-sessions-test-kce8g5ha
/tmp/review-sessions-test-lh_ha05j
/tmp/review-sessions-test-sqt025ha
/tmp/review-sessions-test-tp0py6ha
/tmp/review-smoke-home-6thadu_7
/tmp/review-smoke-home-rhas1tu4
/tmp/review-tui-pty-logs-2thaguy1
/tmp/review858-queue-handoff-218irt5n
/tmp/rig-detached-opencode-test-logs-rj32qhaa
/tmp/runner-watchdog-haz8Jg
/tmp/specweb-daemon-test-85shav0o
/tmp/specweb-daemon-test-ahayg0yh
/tmp/specweb-daemon-test-f4svha5p
/tmp/specweb-daemon-test-f5wshai_
/tmp/specweb-daemon-test-ghaag1yf
/tmp/specweb-daemon-test-haf98v3p
/tmp/specweb-daemon-test-ntudc5ha
/tmp/specweb-daemon-test-p2qkbhaf
/tmp/specweb-daemon-test-r2whalfy
/tmp/specweb-daemon-test-sjdihab5
/tmp/specweb-daemon-test-t8mdha4c
/tmp/specweb-test-2hafmgu5
/tmp/specweb-test-4ha259tf
/tmp/specweb-test-5fowhaoi
/tmp/specweb-test-5haq5k0g
/tmp/specweb-test-7hakw051
/tmp/specweb-test-7wdlhavr
/tmp/specweb-test-90qha_1v
/tmp/specweb-test-98r63ham
/tmp/specweb-test-chaie01p
/tmp/specweb-test-cyg5xhaw
/tmp/specweb-test-dhavgzm1
/tmp/specweb-test-ebhadspq
/tmp/specweb-test-f42cehaq
/tmp/specweb-test-f9ehafip
/tmp/specweb-test-g7fcb3ha
/tmp/specweb-test-h3ab3rha
/tmp/specweb-test-h_zhavg2
/tmp/specweb-test-ha_kqf_m
/tmp/specweb-test-hanfwu7x
/tmp/specweb-test-hayae8r0
/tmp/specweb-test-hayu10to
/tmp/specweb-test-hazs45hp
/tmp/specweb-test-l7ha1kp7
/tmp/specweb-test-mu9hayr9
/tmp/specweb-test-n25ha6uv
/tmp/specweb-test-orhah4n4
/tmp/specweb-test-r9had1zb
/tmp/specweb-test-rexiha6y
/tmp/specweb-test-ryhafw4w
/tmp/specweb-test-t_uomtha
/tmp/specweb-test-uhaxc3n4
/tmp/specweb-test-yl3hal1i
/tmp/specweb-test-zgwj9cha
/tmp/srb-behavior-analysis-bugjztu9
/tmp/srb-behavior-proof-20261106T173930-h0lw7brb
/tmp/srb-behavior-tail-fh2j51dx
/tmp/srb-changed-quality-wVVVXe
/tmp/srb-stage-zai-fixture-obhard_5
/tmp/srb-toolhash-20261113T195501Z-2450724
/tmp/srb-toolhash-20261113T195717Z-2452407
/tmp/stage-follow-main-NlHha2
/tmp/stage-qa-driver-U9haO8
/tmp/stage-qa-driver-zLErha
/tmp/stl.sha
/tmp/tg-routeslock-orphan-JbJXPr
/tmp/tgctl-chatgpt-qqCtaQ
/tmp/tgctl-chatgpt-topic-WXicfn
/tmp/tgctl-harness-9UZgGx
/tmp/tgctl-hatch-AkYjad
/tmp/tgctl-hatch-N1vSIV
/tmp/tgctl-hatch-critical-Lxc7tT
/tmp/tgctl-hatch-critical-bkuJOW
/tmp/tgctl-hatch-lBXRwF
/tmp/tgctl-hatch-proactive-d2Lh1Y
/tmp/tgctl-hatch-proactive-eyOD3t
/tmp/tgctl-hatch-proactive-oJkJte
/tmp/tgctl-sd-killhang-3nTWc3
/tmp/tgctl-sd-killhang-B5aZYo
/tmp/tgctl-sd-killhang-Nr0mmJ
/tmp/tgctl-sd-killhang-OGSHTp
/tmp/tgctl-unreachable-mHXamN
/tmp/tgr-pbk8han3
/tmp/tgr-ygvwaha1
/tmp/tlgihapusr
/tmp/tlt5w65hac
/tmp/tlxm5ha2ec
/tmp/tlxyo1zhag
/tmp/tly7ag7hay
/tmp/tmp1hacw_17
/tmp/tmp29hagyfo
/tmp/tmp2haopitf
/tmp/tmp5phavw7q
/tmp/tmp7bfdhafk
/tmp/tmp8dhai8yl
/tmp/tmp97__0hau
/tmp/tmp9uk15zha
/tmp/tmp9ztyhawj
/tmp/tmp_28hadvs
/tmp/tmp_ojmr0ha
/tmp/tmpa4hatg7d
/tmp/tmpahallt68
/tmp/tmpbe9hafmf
/tmp/tmpbl4halwb
/tmp/tmpbxa8cha8
/tmp/tmpcbshpha8
/tmp/tmpcxnht3ha
/tmp/tmpdhaxwokg
/tmp/tmpemioha1q
/tmp/tmpes6i_han
/tmp/tmpg9q6ha7s
/tmp/tmpgi0rhak_
/tmp/tmpha11q5ym
/tmp/tmpha8xx6a9
/tmp/tmphaa9onq6
/tmp/tmphaeo5w4s
/tmp/tmphaknkkw5
/tmp/tmphakrayyy
/tmp/tmphapo9_f6
/tmp/tmpharkbw14
/tmp/tmphaxm_mez
/tmp/tmpi75m80ha
/tmp/tmpjz8hab8h
/tmp/tmpk5z8ha5n
/tmp/tmpkpjha_zt
/tmp/tmpli0i7yha
/tmp/tmpm49g5kha
/tmp/tmpmalkfdha
/tmp/tmpmhak_pon
/tmp/tmpmwuha4yg
/tmp/tmpnbfhab45
/tmp/tmpphaxmc4p
/tmp/tmpr21zkhas
/tmp/tmprx290iha
/tmp/tmpsxqqha6_
/tmp/tmpthakjel5
/tmp/tmptz_pvaha
/tmp/tmpulha_rcc
/tmp/tmpv7phagwo
/tmp/tmpvsz5ha8d
/tmp/tmpvzidhamq
/tmp/tmpwa4hafww
/tmp/tmpwbgyhagz
/tmp/tmpxyk8paha
/tmp/tmpz6ha0nqv

codex
The added packages support a test that imports HA’s real REST component and sends a request to a temporary localhost server. I’m checking the exact pins and whether installing them exposes any untrusted input or secrets. The independent reviewer could not start because of a thread-store error, so I’m continuing the read-only review directly.
web search: 
exec
/bin/bash -lc "python3 -B -c 'import sys, importlib.metadata as m; print(sys.version); print([(n, [(d.version,str(d.locate_file(\"\"))) for d in m.distributions() if d.metadata[\"Name\"].lower()==n]) for n in (\"homeassistant\",\"jsonpath-python\",\"xmltodict\")])'; cat /home/ultra/.codex/skills/shell-timeouts/SKILL.md; rg -n 'def load_package|secret|SafeLoader|yaml.load' tests/kodi_fireplace_ha/test_living_room_fireplace.py; sed -n '25,85p' tests/kodi_fireplace_ha/test_living_room_fireplace.py; rg -n 'jsonpath-python|xmltodict|2026.9.3' .github requirements tests/kodi_fireplace/test_phone_artifact_gate.py; rg --files --hidden /home/ultra/.cache/uv | rg '/(rest/manifest.json|homeassistant-["'^/]+.dist-info/METADATA|xmltodict.py|jsonpath.py)$'"' " in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
web search: github home-assistant core 2026.9.3 rest manifest jsonpath-python xmltodict
 exited 1 in 89ms:
3.14.4 (main, Aug 20 2026, 10:41:58) [GCC 15.2.0]
[('homeassistant', []), ('jsonpath-python', []), ('xmltodict', [])]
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
34:def load_package(path) -> Any:
35:    class SecretLoader(yaml.SafeLoader):
36:        """Resolve fixture secret scalars with SafeLoader and no object constructors."""
39:        "!secret", lambda loader, node: loader.construct_scalar(node)
41:    # SafeLoader is extended only with a scalar constructor for the fixture tag.
42:    return yaml.load(path.read_text(), Loader=SecretLoader)  # noqa: S506
from homeassistant.util import dt as dt_util

ROOT = Path(__file__).resolve().parents[2]
PROJECTOR = "media_player.projector"
KODI = "media_player.home"
READINESS = "sensor.living_room_fireplace"
TITLE = "fireplace-fastily-1080p.webm"


def load_package(path) -> Any:
    class SecretLoader(yaml.SafeLoader):
        """Resolve fixture secret scalars with SafeLoader and no object constructors."""

    SecretLoader.add_constructor(
        "!secret", lambda loader, node: loader.construct_scalar(node)
    )
    # SafeLoader is extended only with a scalar constructor for the fixture tag.
    return yaml.load(path.read_text(), Loader=SecretLoader)  # noqa: S506


def short_timeouts(value) -> Any:
    """Accelerate only wall-clock expiry; keep the real templates/actions."""
    if isinstance(value, dict):
        result = {key: short_timeouts(item) for key, item in value.items()}
        if "wait_template" in result:
            result["timeout"] = {"milliseconds": 120}
        return result
    if isinstance(value, list):
        return [short_timeouts(item) for item in value]
    return value


def playback_attributes(request_id) -> dict[str, Any]:
    """Build a fresh observation; REST and sensor overrides never share a dict."""
    stamp = dt_util.utcnow().isoformat()
    return {
        "owned": True,
        "file_matches": True,
        "repeat": "off",
        "observed_at": stamp,
        "launch_started_at": stamp,
        "error": None,
        "request_id": request_id,
        "source_id": "youtube-example",
        "source_kind": "youtube",
        "title": TITLE,
        "progressing": True,
    }


class ProjectorPublication(Entity):
    """Fake only the device update; HA handles errors and state publication."""

    def __init__(
        self,
        hass: HomeAssistant,
        current: State,
        attributes: dict[str, Any],
        *,
        fail_update: bool,
    ) -> None:
requirements/remote-routing-ci.txt:3:homeassistant==2026.9.3
requirements/remote-routing-ci.txt:14:jsonpath-python==1.1.6
requirements/remote-routing-ci.txt:15:xmltodict==1.0.4
requirements/desktop-integration-ci.txt:2:homeassistant==2026.9.3
requirements/test-entity-note.txt:4:homeassistant==2026.9.3
.github/workflows/evening-scene.yml:32:      - name: Validate schema and behavior with Home Assistant 2026.9.3
.github/workflows/evening-scene.yml:44:            ghcr.io/home-assistant/home-assistant:2026.9.3 -c '
.github/workflows/evening-scene.yml:59:                      print(json.dumps({"home_assistant": "2026.9.3", "script": "living_room_evening", "actions": len(script["sequence"]), "schema": "passed"}))
.github/workflows/evening-scene.yml:69:            ghcr.io/home-assistant/home-assistant:2026.9.3 \
.github/workflows/kodi-phone-artifact.yml:94:            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
.github/workflows/plant-care.yml:89:          ghcr.io/home-assistant/home-assistant:2026.9.3
.github/workflows/kodi-fireplace.yml:62:            'homeassistant==2026.9.3' 'jsonpath-python==1.1.6' 'xmltodict==1.0.4'
.github/workflows/vacuum-voice.yml:38:          python3 -m pip install 'ruff==0.15.13' 'homeassistant==2026.9.3'

web search: 
web search: https://raw.githubusercontent.com/home-assistant/core/2026.9.3/homeassistant/components/rest/manifest.json
exec
/bin/bash -lc "timeout 45 python3 -B - <<'PY'
import json, pathlib, re, subprocess, urllib.request
root = pathlib.Path.cwd()
manifest_url = 'https://raw.githubusercontent.com/home-assistant/core/2026.9.3/homeassistant/components/rest/manifest.json'
with urllib.request.urlopen(manifest_url, timeout=10) as response:
    requirements = json.load(response)['requirements']
print('REST manifest requirements:', requirements)
for filename in ('.github/workflows/kodi-fireplace.yml', '.github/workflows/kodi-phone-artifact.yml'):
    text = (root / filename).read_text()
    match = re.search(r\"python3 -m pip install \\\\\\n\\s+(["'^'"\\n]+)\", text)
    command = match.group(0)
    args = re.findall(r\"'(["'^'"']+)'\", command)
    assert args == ['homeassistant==2026.9.3', *requirements], (filename, args)
    script = 'python3() { printf \"<%s>\\\\n\" \""'$@"; };'"\\n' + command
    result = subprocess.run(['bash', '-eu', '-o', 'pipefail', '-c', script], capture_output=True, text=True, timeout=5)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ['<-m>', '<pip>', '<install>', *['<' + arg + '>' for arg in args]], result.stdout
    failure_script = 'python3() { return 73; };\\n' + command + '\\nprintf unexpected-continuation'
    failed = subprocess.run(['bash', '-eu', '-o', 'pipefail', '-c', failure_script], capture_output=True, text=True, timeout=5)
    assert failed.returncode == 73 and not failed.stdout, failed
    print(filename, 'PASS: exact manifest pins; shell arguments preserved; failed installation aborts subsequent execution')
for name, version in [('jsonpath-python', '1.1.6'), ('xmltodict', '1.0.4')]:
    url = f'https://pypi.org/pypi/{name}/{version}/json'
    with urllib.request.urlopen(url, timeout=10) as response:
        data = json.load(response)
    print(name, version, 'requires_python=', data['info']['requires_python'], 'requires_dist=', data['info']['requires_dist'], 'wheels=', [u['filename'] for u in data['urls'] if u['packagetype']=='bdist_wheel'])
PY" in /home/ultra/work/ha-ambient-review-20261206/.worktrees/ambient-ci-deps-review-20261206
 succeeded in 318ms:
REST manifest requirements: ['jsonpath-python==1.1.6', 'xmltodict==1.0.4']
.github/workflows/kodi-fireplace.yml PASS: exact manifest pins; shell arguments preserved; failed installation aborts subsequent execution
.github/workflows/kodi-phone-artifact.yml PASS: exact manifest pins; shell arguments preserved; failed installation aborts subsequent execution
jsonpath-python 1.1.6 requires_python= >=3.8 requires_dist= ['poethepoet; extra == "dev"', 'pytest-benchmark[histogram]>=4.0; extra == "dev"', 'pytest-cov>=5.0; extra == "dev"', 'pytest>=8.0; extra == "dev"', 'ruff>=0.3; extra == "dev"'] wheels= ['jsonpath_python-1.1.6-py3-none-any.whl']
xmltodict 1.0.4 requires_python= >=3.9 requires_dist= ['pytest; extra == "test"', 'pytest-cov; extra == "test"'] wheels= ['xmltodict-1.0.4-py3-none-any.whl']

codex
No actionable findings.

Checked specific failure modes:

- **Wrong pins or dependency conflicts:** both additions exactly match [HA 2026.9.3’s REST manifest](https://raw.githubusercontent.com/home-assistant/core/2026.9.3/homeassistant/components/rest/manifest.json). Both packages provide universal Python wheels and add no runtime dependencies.
- **Shell injection or swallowed installation failures:** executed the extracted commands with a stub installer; arguments remained literal, and a simulated installation failure stopped execution.
- **Secret leakage, SSRF, or unsafe deserialization:** traced the REST test—it substitutes secret names as fixture values, overrides the destination with a temporary localhost server, and consumes fixture-generated JSON. The additions introduce no attacker-controlled URL, path, XML, or JSONPath expression.
- **Missing regression coverage:** both workflows discover the existing native REST transport test, which exercises the import requiring these packages.
- **Code quality:** the two short, identical installation commands introduce no actionable readability or duplication issue.

Full HA tests were not run; Home Assistant is absent locally.
tokens used
56,234
