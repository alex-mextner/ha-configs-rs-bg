# Guarded Odroid upload storage

The user authorized deletion of exactly the two existing root directories `Games` and `Игры` on 2026-12-07. Preparation installs inactive helpers, private config backups, rendered future configuration and a dedicated SMB account. It leaves the current disk read-only and services running. One Ubuntu orchestrator owns scheduling and the application window; there is no independent cleanup timer here.

## Controller contract

Invoke `/usr/local/libexec/family-photos-upload-provision check` via existing root SSH, sending JSON stdin with `verification` and `completed` objects read from `/mnt/models/family-photos/ops/archive-finalization/verification.json` and `completed.json` on Ubuntu. For `apply`, also supply `quiesced:true` and `operation_id:"family-photo-upload-20261207"` after the controller verifies its SSD/copy state and stops its Immich/photo readers. Allow 3600 seconds for metadata inventory and unlink operations.

Exit 0 means ready/provisioned, 3 is blocked with reason codes, 1 is an operation error. Response fields include `status`, `ready`, `reason_codes`, `operation_id`, `free_bytes`, `total_bytes`, `media_root`, `share`, `credential_file`, `backup_path` and `journal_path`. Idempotent retries still recheck SMART and protected mounts.

Missing archive proof blocks before SMART. A successful `verification.data_sync` receipt with matching copy-status digest is also required: the exact SSD filesystem must have completed `sync -f` after the copy became idle. Success additionally requires matching verified-copy/completion digests and sample hashes, UUID `3E72E49772E454E5`, exact Seagate model `ST1000LM035-1RK172`/serial `WKP9VZBN`, and an actual new extended self-test log entry: type 2, status 0, passed true, increased count and appropriate lifetime/launch timestamp. Default completed status without a new log entry fails. Command/transport errors, tests still running, failed health, nonzero/missing 5/197/198, or increased 187/199 counters block admission. Historical flags remain preserved in JSON.

## Service window and isolation

After gates pass, only the photo SMB/views/health services are stopped. The old source is cleanly unmounted, then NTFS is mounted `rw,norecover,nosuid,nodev,noexec` at `/mnt/family-photos-storage`. There is no forced/lazy unmount, filesystem repair or formatting. Existing archive paths under `/mnt/family-photos` become separate read-only bind views; old SMB share names and the source-guard executable path remain unchanged.

Deletion uses a fixed two-name tuple, a directory descriptor for the exact filesystem, same-volume metadata checks, nested-mount refusal and symlink-safe `shutil.rmtree(dir_fd=...)`. Links are unlinked without following their targets. No other existing roots, backup files, archive files or upload files are removed.

New uploads use only `/mnt/family-photos-storage/ImmichMedia`, share `//100.116.57.66/family-uploads`, user `familyphotosupload`. SMB3 encryption and Ubuntu-only host allowlist remain mandatory. The Samba sandbox permits data writes only in that directory; old shares remain read-only and exclude the upload account. Credentials are `/etc/family-photos/upload-smb-credentials`, root-owned 0600, with a URL-safe random password containing no commas/newlines/spaces. Never print or commit it.

Original config backups and hashes live under `/root/storage-diagnostics-20261207-photos/upload-provision/before`. Existing partial backups are reused only when identical and never overwritten. Failure restores the coherent legacy read-only configuration when clean unmount is possible; already completed authorized deletions cannot be undone. All other data is preserved.

## Persistent health status

`/usr/local/libexec/family-photos-disk-health` only reads the exact disk's SMART identity/counters/temperature, matching kernel errors, archive protection and free capacity. It never scans other disks or starts tests. `-n standby,3,5` uses the installed smartctl 7.4 documented distinct exit statuses: 3 means skipped standby/sleep, 5 means unsupported/unknown power query. These are distinguished from collected data and command errors. Deferred power states skip filesystem stats/inode checks too, and never claim fresh SMART or capacity values. The first valid counter baseline is retained, so later increases remain visible across skipped samples.

After successful provisioning, `family-photos-disk-health.timer` runs at minute 17 of each hour in Europe/Belgrade, persistent across reboots. It is not enabled during preparation. The service filesystem is read-only except its private evidence directory. It produces local JSON/journal status only, adding no notification channel. Existing monitoring can read `health-status.json`, `health-smart.json`, and `health-kernel.json` in the private operation directory or invoke the helper directly.

## Validation and limits

Preparation validates Python syntax, renders concrete future units/configs, checks Samba with testparm, and runs only an empty-receipt `check` that must block before SMART/data mutation. Evidence records unchanged live config hashes, SMB PID and copy PID. The real read/write window, removal, new CIFS writes and rollback remain deferred until the verified-copy and successful-long-test gates pass. Root's independent SMART admission tests are preserved separately under `review/`; they use recorded data and isolated fixtures and do not touch devices/services.
