# Family-photo startup ownership

The Ubuntu user service starts the existing Compose stack after storage is ready.
It works in the user manager without referring to system-only Docker or network
units. Ultra's existing lingering user manager starts it at boot.

## Files

| Source | Installed path |
|---|---|
| `family-photos-storage-guard.py` | `/home/ultra/.local/libexec/family-photos-storage-guard.py` |
| `family-photos-start.py` | `/home/ultra/.local/libexec/family-photos-start.py` |
| `family-photos.service` | `/home/ultra/.config/systemd/user/family-photos.service` |
| `copy-database-backups.py` | `/mnt/models/family-photos/ops/copy-database-backups.py` |

The private configuration directory has mode 0700. Its two environment files
have mode 0600 and different purposes:

- `server.env` supplies the application's database/Redis connection and runtime settings.
- `compose.env` supplies Compose interpolation, including DB_PASSWORD, SMB_USERNAME,
  and historical SMB_PASSWORD. The SSD archive binds do not use the SMB values.
  It is the file passed to `docker compose --env-file`.

Neither file belongs in Git. The startup helper checks ownership and permissions
without logging their contents. It also suppresses raw Compose errors because
CIFS mount errors can include credentials.

## Admission and retry

The independent storage guard verifies UUID
`7b6533f4-9421-4c6f-85e1-e3d92d8e25a5` mounted at `/mnt/models` as the writable
root of an ext4 filesystem. It compares the mount device number, visible device,
and UUID link. Optional paths must exist on that SSD without symbolic-link
components. It creates no directories and performs no mounts.

After the Seagate extended test failed, external archives use the verified SSD
copy at `/mnt/models/family-photos-original-backup-20261207/{photographs,snaps}`.
The helper checks that exact SSD, rejects symbolic links and other filesystems,
and requires matching completed-copy, verification and successful data-flush
receipts. It compares current relative paths and sizes with the recorded manifests
using SSD metadata only; it does not read all original file contents or contact
the failed USB disk. Both declared Compose bindings and actual container mounts
must be read-only binds at the existing `/external/lena/...` paths.

The helper also checks the local Docker socket and private environment files.
Container names must belong to the `family-photos` Compose project.
An explicitly paused container is left paused. The existing upload-activation
interlock remains in place; production activation is disarmed after the failed
disk test. A future storage migration must retain its durable-state protections.

An already healthy stack is only inspected. If containers need starting, the
helper uses the private compose.env and `up --detach --no-recreate --wait`.
It never replaces existing containers, runs `down`, or changes Immich queues.

Each activation has six attempts with bounded backoff. Temporary failures exit
nonzero and the user service retries after one minute. A wrong SSD, read-only
SSD, unexpected container ownership, or unsafe configuration exits 78 and needs
operator correction. systemd also bounds the complete activation to 15 minutes.

## Commands

Read-only checks, including optional archive destination validation:

```sh
python3 /home/ultra/.local/libexec/family-photos-storage-guard.py /mnt/models/family-photos-original-backup-20261207
python3 /home/ultra/.local/libexec/family-photos-start.py --check-only
```

Enable normal startup:

```sh
systemctl --user daemon-reload
systemctl --user enable family-photos.service
systemctl --user start family-photos.service
```

For diagnostics, stop the startup owner first:

```sh
systemctl --user stop family-photos.service
```

Explicit stop prevents its retries and leaves existing containers untouched.
The operator may then stop the required containers separately. For a deliberate
pause across reboots, disable the user unit as well. Resume with `start` after
the storage work is complete.

Logs are in `journalctl --user -u family-photos.service`. `active (exited)` means
the startup check succeeded; it is not continuous container health monitoring.

## Verified on 2026-12-07

The live SSD guard passed. A missing mount, a different actual block device,
and a nonexistent required directory were rejected without changing storage.
The startup check saw all three existing containers healthy and took no Compose
action. Unit verification passed. Starting and explicitly stopping the user
unit left the containers running; IDs and start timestamps were compared.
The backup copier successfully verified the existing remote dump after the
source directory was restricted to mode 0700.

## SSD archive recovery, deployed 2026-12-07

The candidate at `/mnt/models/family-photos-ssd-recovery-20261207` passed the real
SSD/receipt/path-size guard and Compose normalization in 0.163 seconds. Nine
bounded negative cases rejected missing/failed durability, mismatched copy state,
missing folders, unverified archives, writable sources, wrong paths, implicit
directory creation and the old CIFS binding type. No USB reads were required.

Deployment recreated only the Immich server with the two new mounts. The
normal startup command `up --no-recreate` deliberately cannot perform this deployment. Keep
the database and Redis running. Then verify healthy API responses, the actual
read-only mounts, existing originals and Home Assistant before restoring the
paused catalogue queues. Stopping the oneshot startup owner does not stop any
containers; stop Immich/Kiosk explicitly for a maintenance window.

Live follow-up verified healthy Immich and Kiosk, an existing original whose API
bytes matched the SSD copy, authenticated Kiosk image delivery and a read-only
startup check that took no action. Metadata work drained to zero; thumbnail work
resumed and its pending count declined. Both human accounts retain their 5 GiB
limits. See `ssd-recovery-verification.json`; no private media identifiers are
included in that evidence.
