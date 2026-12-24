# Database backups and private HTTPS

## Private access

Odroid Tailscale Serve proxies <https://odroidn2.tailbfe8ea.ts.net:8443/> to Ubuntu <http://192.168.0.56:2283/>. It is private to the tailnet; Funnel is not enabled. The existing HTTPS 443 mapping to Home Assistant remains unchanged. HTTPS ping was verified with normal certificate validation.

To remove only this mapping on Odroid: `tailscale serve --https=8443 off`. Do not reset all Serve configuration.

## Daily database backup

The persistent Ubuntu user timer runs at **03:00 Europe/Belgrade**. It invokes the owned copier with `--snapshot`, creates a fresh `pg_dump`, compresses it, verifies it, then copies it to the Odroid system disk. Missed runs catch up when Ubuntu starts. The existing user manager has lingering enabled.

Immich's built-in backup job is disabled because its default retention rotates old files. The owned job never deletes or overwrites existing backups on either host. Only its private transfer temporary files are removed after successful publication. The required SSD guard runs before creating or reading operational files; snapshots need 2 GiB free locally and the receiver preserves 5 GiB on Odroid.

| Item | Location |
| --- | --- |
| Runtime copier | `/mnt/models/family-photos/ops/copy-database-backups.py` |
| Local dumps | `/mnt/models/family-photos/data/backups/*.sql.gz` |
| Receiver | Odroid `/usr/local/libexec/family-photos-backup-receive` |
| Second-device copies | Odroid system disk `/var/backups/family-photos` |
| Status | `/mnt/models/family-photos/ops/backup-status.json` |

SSH uses the existing operator key for `root@odroidn2`; credentials are never stored in source. Both backup directories are mode 0700. Owned snapshots and checksum files are 0600. See `PERMISSIONS.md` for upstream dump permissions if the built-in writer is ever enabled again.

Both ends verify gzip, SQL structure, the required `public.asset`, `public.album` and `public.user` tables, and full SHA-256. The copier rejects source files that change during validation, requires a completed dump newer than 30 hours, and normally skips files younger than two minutes except the snapshot it just completed. Publication is atomic and never overwrites a prior copy.

```sh
systemctl --user status family-photos-backup-copy.timer
systemctl --user start family-photos-backup-copy.service
journalctl --user -u family-photos-backup-copy.service
```

The initial manual snapshot contained 85 tables and its compressed 19,136,812 bytes matched on both devices. A repeated copy verified the existing destination without rewriting it. A restore into the live database was not performed.

These are database backups. Original photographs require their own separate copies; the existing archive-copy job supplies that for Lena's two source folders. Free-space failures remain visible in the service journal and status file, with no automatic backup deletion.
