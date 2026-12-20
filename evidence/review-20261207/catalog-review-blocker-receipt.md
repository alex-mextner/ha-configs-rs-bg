# Catalog native review blocker

Prepared source remains **unreviewed**.

## Canonical tasks

- [review-cli#781](https://git.hyperide.ai/ultrabricks/review-cli/issues/781) — TODO. Supported health recheck unimplemented; historical manual cooldown clear not reused.
- [review-cli#848](https://git.hyperide.ai/ultrabricks/review-cli/issues/848) — TODO/P1. Unified availability/stale-window fix open; PR860 implemented the current unpinned fallback.

## Source and installed route

Patch: `/run/media/ultra/backups/home-ultra/work/ha-catalog-growth-20261206/evidence/review-20261207/staged-catalog-final-pending-review.patch`

SHA256: `03a8f730f548803c3e46e43c3d72df14df2368349f331e65d68fd4a16c906111`

Preserved unreviewed checkpoint: `bc434251c9ce3a2dc59ccd86586fe17b58d9d228`. Installed Home review 0.89.0 source: `/home/ultra/work/chatgpt-callers/3d453d2df2a7866b7b5b64391ff7a0896f950de9/review/lib/python3.13/site-packages/reviewlib`. omp_codex_pool.py:254-259 refuses any held peer; backends_omp.py:593-600 preserves this guard; 714-720 strips inherited OMP_CREDENTIAL_ID.

## Guard outcomes

Observed 00:23:21Z: credential 9 weekly 2%, credential 14 weekly 80%, cap 80%. The unpinned caller can select held 14 and fails closed. Capacity 9 exists; no new key is required. Both recorded clvm/Home dispatches exited 10 before any model call, imported record or stamp. Direct-seat health respected its hold until 2026-12-10T07:39:00Z with probed:false.

The pre-existing Ubuntu esb-352-review DB contains zero auth credential rows. Scoped usage reports are empty for both providers; no-probe health at 00:46:16Z reports both unauthenticated. The normal deep+UX four-role plan exits 10 and dispatches nothing. The installed shared resolver binds probe and backend to that same profile. Home had no profile DB; clvm has no named profile. No owner restriction was inferred or bypassed.

## Normal resume

A real supported route-state change or separately authorized native caller repair; unchanged commands remain blocked. Empty profile is not eligible.

```sh
REVIEW_REMOTE=home review-remote diff --staged --task 197 --ux --level deep --json --detach -C /run/media/ultra/backups/home-ultra/work/ha-catalog-growth-20261206/.worktrees/fireplace-catalog-reviewed-20261207 -o /run/media/ultra/backups/home-ultra/work/ha-catalog-growth-20261206/evidence/review-20261207/catalog-review-resumed.json
```

Full combined staged review, normal P0-P2 fixes/review, reviewed commit, exact-commit CI. No branch-specific source dispatch now.

## Shared lock API

```python
with catalog_lock(state_path) as held: install_under_lock(held, catalog_path, staged_source_path, ReviewedCatalog(source_sha, run_id, catalog_sha256), fresh_previous_sha256)
```

ReviewedCatalog fields are str,int,str. Return: baseline dict: schema, source_sha, catalog_sha256, catalog_generation, catalog_contract_version, run_id, at. Optional deadline_monotonic; bounded/reaped read-only HTTP proof including lineage; writer/journal not killed. Separate operator-owned delta, excluded from patch SHA above.

## Effects

No account, profile, credential, configuration, cap, exclusion, hold or live-system mutation. No new source-review dispatch. Newly verified recordings: 0. Only local evidence receipts and a private autolog are written.

Preserved private route evidence: `/run/media/ultra/backups/home-ultra/work/ha-catalog-growth-20261206/evidence/review-20261207/route-blocker-private`. Owned temporary logs were copied, byte-verified and removed from `/tmp`.
