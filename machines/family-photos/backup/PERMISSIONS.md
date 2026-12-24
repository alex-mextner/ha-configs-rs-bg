# Database backup access

The source directory `/mnt/models/family-photos/data/backups` is owned by
1000:1000 and has mode 0700. The copier enforces this before validation or a
manual snapshot. It rejects a symbolic-link or missing source directory.

Manual snapshots and checksum sidecars created by the copier are mode 0600.
The built-in automatic dump job is disabled in this deployment. If re-enabled,
automatic Immich dumps use upstream file-creation defaults and can be root-owned
with a more permissive file mode. Their private parent directory prevents access
by other local users while allowing the operator to copy readable dumps.
Changing the entire application's umask is unnecessary and could make new
root-owned dumps unreadable to the operator.

The Odroid destination directory remains root-owned mode 0700; its received
dumps and checksums are mode 0600. Existing backups are preserved. These copies
contain database state and do not replace backups of original photographs.
