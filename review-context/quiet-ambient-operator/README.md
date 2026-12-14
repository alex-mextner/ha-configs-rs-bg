# Static-only operational review

Review the runner and operator instructions. Product HEAD is exact4875858; no
product source is changed. No runner/helper execution, live/API probes, service or
device actions, negative-case reproduction, race/fault injection or credentials
access is authorized for this review. Read source only. The separate pin manifest
stays prepared-unreleased until independent native helper and runner reviews are
CLEAN; then only metadata is bound. Do not mark acceptance from static review.

Existing ambient helper CLI: verify|install --home /home/ultra --manifest <plan>
--bundle <stage>/install-files; install also --backup <new absolute path>.
rollback --home /home/ultra --backup <exact operation backup> is archive-independent.
The helper owns all runtime writes, private backups, journal, and guarded rollback.
verify checks PREimages; installed postimages require hash/mode/owner readback.
Plan installing state is reviewed-green-ci, 15 exact Odroid rows, >=3 genuine CI refs.
Its final v4 review is pending, so no final helper or plan hash is fabricated here.

Existing independently reviewed YouTube helper SHAa9143e9b7c78c8132b78c849983c71d4b034127c1b95f5b3d77975924385ff12.
check|apply --spec <spec> --spec-sha256 <pinned SHA> --archive <ZIP>.
verify-after uses same spec args without archive; rollback adds --backup <exact
emitted operation backup>. apply/rollback require UID/GID1000, Odroid, Kodi
inactive/failed with PID0 and no detached process, bridge inactive with PID0.
check/verify-after are read-only source identity checks. JSON stdout events:
start(log), prepared(backup,journal), applied(backup,journal), complete(return_code).
The helper retains a private log, checks7 source files, replaces5, and preserves
profile/account/history. Do not infer newest backup. Its source is not changed.

Root confirmed stage has15 files under install-files; known credentials ha-token
and token under ~/.config/ha-host-actions, private0600 owner1000. Native bridge
GET /kodi/status is a read-only systemd/process query, no Kodi RPC. HA projector
GET is read-only. Root observed an independent HA restart: projector OFF,
last_power_intent=null, new revision:0. Null is not ON: actualOFF and settled state
plus unchanged revision are required. Media intent owner none/phase cancelled is
normal after shutdown; deliveries are empty/retired. No ownership record may change.

Root additionally authorized a separate native sudo -v before the fresh guard.
Resource actions are only sudo -n systemctl stop/start ha-host-actions.service;
helpers run UID/GID1000. No root shell, sudoers/credential changes, Kodi/projector
start, HA reload, or discovery. Before service actions require exact hashes,
final release state, freshOFF/Kodiinactive/no-owner. Recheck after manual sudo
prompt before runtime writes. Start only after complete after-readback. On failure
no unconditional restart; record phase and exact backup/log recovery paths. Private
automatic /tmp logs must show path at start/success/error and must not contain secrets.

Root independently checked the real production bind: bridge URL is
http://172.20.0.1:8787/kodi/status (127.0.0.1:8787 is not listening).
HA loopback8123 and all owner/token/OFF predicates were read-only confirmed.

Committed scripts/host/ha-host-actions.service is Type=simple. Root identified
startup-active-before-HTTP as a real lifecycle concern. The runner now uses bounded
read-only HTTP readiness with same PID and repeated unchanged OFF checks.

## Incremental correction of actual review1 findings

Keep the previous reviewed snapshot in the index; this working diff contains only
corrections. Actual review1 job20261206T210928Z-1bb2bc had4 completed role texts.
The delayed sudo start concern is P1 in consistency, P2 in UX/correctness; preserve
those severities. Separate sudo -v followed by a fresh guard and stop/start -n also
closes the root-observed stop-prompt ordering problem. Other P2 corrections: named
sanitized failure diagnostics; expected bridge PID after HTTP/final guard; durable
media intent presence/digest stability; drain/reap an existing helper before error
handoff. Single unit snapshots are part of the state/PID correction. Quality's P3
streaming ZIP hashing remains unchanged and is explicitly deferred by root to the
canonical task69 follow-up. It is not waived or claimed fixed. Do not execute
interrupt/logging/fault scenarios: source reading only, with honest severities.
