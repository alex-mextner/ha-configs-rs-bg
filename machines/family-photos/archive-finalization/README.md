# Guarded completion of the existing photo archive

Installed 2026-12-07. This job completes the current `family-photo-archive-copy-20261207.service` without restarting or interrupting it.

## Deployment

- Ubuntu: `/mnt/models/family-photos/ops/finalize-existing-archive.py`.
- User units: `family-photos-archive-finalize.service` and `.timer`.
- Copy unit drop-in `90-photo-finalize.conf` adds `OnSuccess=` to the running transient service. A persistent five-minute timer also handles a disappeared transient unit.
- Odroid: `/usr/local/libexec/family-photos-archive-inspect`.
- The exact-unit `15-failover-repair.conf` shadows the inherited generic OnFailure hook. The finalizer reports private status and uses its own timer. No other services are changed.
- `copy_existing_archive.py` contains an additional destination mount guard for future starts only. The existing process retains its original loaded code.

## Safety sequence

1. Verify the real SSD mount with `/home/ultra/.local/libexec/family-photos-storage-guard.py`: UUID `7b6533f4-9421-4c6f-85e1-e3d92d8e25a5`, ext4, filesystem root `/`, mounted read/write at `/mnt/models`, correct block device and paths without symlink components. No fallback writes under an absent/wrong mount.
2. While the copy unit or matching Python/rsync process is active, record `waiting` and stop. No source scan, SMART command, or queue API request occurs. Both unique `snaps` and `photographs` status entries must finish with exit code zero; failure blocks finalization.
3. Run the existing Odroid source guard: UUID `3E72E49772E454E5` must still be mounted read-only at `/mnt/family-photos`. Check Immich queue credentials before expensive verification.
4. Compare all relative regular-file names and byte sizes for `фотки` → `snaps` and `фотографии` → `photographs`. Reject symlinks, special files and nested mounts.
5. Compare SHA-256 of up to three JPEGs per folder: first, middle and last sorted eligible names, at most 16 MiB each. This is a bounded sample, not a checksum of all 49 GB. Save private counts, byte totals, manifest digests and sample hashes. Check guards and copy state again.
6. Check Seagate model `ST1000LM035-1RK172`, serial `WKP9VZBN`, using `/dev/disk/by-id/ata-ST1000LM035-1RK172_WKP9VZBN`. The smartctl binary is `/root/storage-diagnostics-20261207-photos/tools/extracted/usr/sbin/smartctl`, with `-d sat`. Preserve JSON and exit bitmasks; historical error/self-test flags are accepted. Missing self-test status or command/transport failure bits block a new launch.
7. Start one non-captive `-t long` self-test, estimated 166 minutes, or adopt an already running test without a duplicate. Durable intent/result markers and an Odroid lock prevent repeats. An uncertain start fails closed. No formatting, filesystem repair, deletion or direct surface read occurs.
8. Resume only `library`, `metadataExtraction` and `thumbnailGeneration`; verify their `isPaused` flags are false. Do not wait for SMART completion: the overnight monitor checks its result. A completion marker makes later timer invocations no-ops.

## Credentials, retries and evidence

Immich v3.4.2 dedicated API key permissions are exactly `queue.read` and `queue.update`. Its JSON is `/home/ultra/.config/family-photos/archive-finalizer-api-key.json`, owner Ultra, mode 0600, outside source. The secret is sent in `x-api-key` only to localhost. If the dedicated file is missing, the existing private admin session is supported. HTTP failures are logged without credentials; the timer retries without restarting SMART. Verified-copy proof can be reused on retries only with unchanged copy-status digest. Do not edit the private copied archive during finalization.

Local evidence: `/mnt/models/family-photos/ops/archive-finalization/` (0700; JSON 0600): `status.json`, `verification.json`, SMART before/start JSON, and `completed.json`. The Odroid marker is `/root/storage-diagnostics-20261207-photos/archive-finalizer-smart.json` (0600). Never delete the SMART markers merely to retry an uncertain launch.

## Installation checks and operation

Python syntax, live SSD guards, scoped-key GET access, actual OnSuccess/drop-in/timer state and unchanged copy PID were checked. Only the safe active-copy/readiness path was run; it did not scan source data, run SMART, or change queues. Full verification is intentionally deferred until the current copy succeeds.

Check `systemctl --user status family-photos-archive-finalize.timer family-photos-archive-finalize.service` and private `status.json`. Waiting is normal while either copy is incomplete. A failed guard or copy leaves a failed service with an explicit reason. Inspect `verification.json` and `smart-start-response.json` for eventual proof; SMART exit history flags are retained rather than discarded.


## Destination durability

Before a new verification receipt can become verified, the finalizer checks the exact SSD and idle/successful copy, runs `sync -f` on the destination filesystem with a 180-second timeout, and repeats the guards. The successful `data_sync` receipt carries the same copy-status digest; cleanup admission requires it. JSON checkpoint writes also fsync their parent directory.

The initial copy finished while this change was being prepared. Its original verification time was preserved, a private original-verification snapshot was kept, and a guarded catch-up filesystem flush completed on 2026-12-07 at 21:25:30 CET. The supplemental receipt records this ordering explicitly. Existing completion and SMART markers were unchanged, and no copy or self-test was restarted.
