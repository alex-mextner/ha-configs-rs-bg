# Guarded upload storage activation

The controller moves the managed Immich upload store from SSD to one dedicated encrypted SMB volume only after the existing archive copy is verified and the storage host confirms a newly completed successful extended SMART test, exact disk identity, and unchanged critical counters. Missing evidence exits with status 3 and leaves the running app and its actual quotas unchanged. One user timer checks every 15 minutes.

## Service window and data layout

The controller snapshots actual human quotas, freezes new uploads, stops the existing startup owner plus the main server and photo display companion, and invokes the independently guarded storage-host provisioning helper. Only that helper performs the previously authorized bounded cleanup. Database and Redis containers remain on their existing SSD mounts.

Before provisioning or copying, the existing database backup script must successfully create a fresh snapshot with the app stopped. This pairs a coherent database backup with the unchanged old SSD media. The activation service clears inherited generic automatic-repair handlers; recovery is owned by this transaction alone.

Install `activation-safety.conf` with the exact filename `family-photos-upload-activation.service.d/15-failover-repair.conf` under the user unit directory. This shadows the inherited global drop-in of that name. Verify `systemctl --user show family-photos-upload-activation.service -p OnFailure` is empty; an arbitrary later drop-in with an empty assignment did not clear the inherited dependency on this host.

One CIFS volume becomes `/data`: both `upload` and `library` stay on the same filesystem. Nested bind mounts retain `thumbs`, `encoded-video`, `profile`, and `backups` on SSD. Existing read-only external libraries and the generated-films bind are preserved. All old SSD originals remain intact.

The isolated migration worker copies regular files and directories outside the four derived directories, including unfamiliar root files and Immich markers. Each file is hashed and read back. Matching existing destination files can be reused; differing files and symbolic links cause a stop. Renames and directories are flushed, with a mandatory filesystem flush on the storage host before the app can start on the new store. Private manifests contain the per-file evidence and are never committed to source control.

The independent SSD UUID guard runs before state creation, journal writes, copy, configuration switching, and recovery. A persistent startup `ExecCondition` prevents the normal startup owner from racing an interrupted activation, including across a reboot. After activation, the container startup guard checks the exact writable CIFS source, private store ID, same-device original directories, six Immich markers, and four separate writable local filesystem mounts. It performs a bounded create/fsync/remove probe before executing `start.sh`.

## Two durable safety boundaries

Before publishing the new compose configuration, the controller fsyncs a **storage-switched barrier**. From that point automatic rollback to old SSD originals is forbidden: background jobs can change database original paths as soon as the new app starts, even while human upload quotas are zero. Failures after this barrier recover in place on the verified new store.

The controller then uploads a generated tiny PNG through a new isolated diagnostic account, downloads and compares its bytes, verifies its filesystem device, deletes only that diagnostic asset, confirms the file is gone, and retires only the diagnostic account. It needs no human passwords.

After fresh capacity, SMART, and smoke checks, a separate **quota-commit barrier** is fsynced before enabling any human quota. If one quota update succeeds and another fails, the new store remains authoritative. Future runs recheck health and retry only outstanding quota updates. Once active, the timer does not overwrite subsequent manual quota changes.

All final human quota ceilings are read back from the API before the phase is marked active.

Failures before the storage-switched barrier restore only the saved Ubuntu app configuration and actual previous quotas. They leave original media intact and require review before another disruptive attempt. The authorized remote cleanup is not undone. No user originals or cloud photos are deleted by the Ubuntu controller.

## Capacity

Measured physical free space after cleanup and copying is authoritative. Existing managed usage is added back when computing total quota ceilings, because those originals already consume space. The existing external archive is reflected in free space and is not counted twice.

Reserve: the larger of 64 GiB and 10% of the physical filesystem. Primary minimum: **600,000,000,000 bytes, or 600 decimal GB**. Secondary minimum: current managed usage and current finite quota, at least 5 GiB; target 50 decimal GB when space permits. For example, 734.47 GB free on a 1 TB filesystem supports 600 GB plus 34.47 GB while reserving 100 GB. Actual ceilings are recorded privately; insufficient measured capacity blocks activation.

## Installation and operation

Scripts belong in the persistent operations directory named by the supplied user service. Keep the filled `config.example.json` outside Git with mode 0600. The API key needs only `adminUser.read`, `adminUser.create`, `adminUser.update`, and `adminUser.delete`. SMB credentials are fetched through authenticated SSH into memory and passed to Docker through its local Unix socket, never as command arguments. Install `startup-interlock.conf` as a drop-in for the existing startup owner. The operator's user manager must have lingering enabled.

Install the executable copy of `startup-interlock.py` at `~/.local/libexec/family-photos-upload-interlock.py`, alongside the independent SSD guard and outside the SSD mount. Otherwise a missing SSD would prevent the interlock itself from running. It exits 255 for unavailable storage/state so the startup owner's failure retry remains effective, and exits 1 only for a confirmed unfinished migration that owns the service window.

```sh
python3 /mnt/models/family-photos-upload-ops/activate-upload-storage.py check --config "$HOME/.config/family-photos/upload-storage.json"
python3 /mnt/models/family-photos-upload-ops/activate-upload-storage.py status --config "$HOME/.config/family-photos/upload-storage.json"
systemctl --user status family-photos-upload-activation.timer
```

`check` changes no quotas, containers, or media; it may save private readiness evidence. `run` requires `armed: true` in the private configuration. Stop the timer to cancel pending activation. Never clear a switched/committed state or restore old compose blindly: reconcile new originals and database paths first.

`test-policy.py` covers capacity accounting, retained quotas and both irreversible boundaries. The isolated container fixture verifies copy/resume, preservation of unknown files, exclusion of derived files, conflict and symlink rejection, and refusal to start on the wrong filesystem. Production upload verification is intentionally deferred until the disk passes all gates.

Official references: [custom locations](https://docs.immich.app/guides/custom-locations/), [backup and restore](https://docs.immich.app/administration/backup-and-restore/), and [deployed v3.4.2 API schema](https://github.com/immich-app/immich/blob/v3.4.2/open-api/immich-openapi-specs.json).
