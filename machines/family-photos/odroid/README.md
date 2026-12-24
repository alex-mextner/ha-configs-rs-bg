# Existing family photos: read-only SMB source

Deployed on odroidn2 on 2026-12-07 for the Immich external catalogue on ubuntu-pc.

## Source and endpoints

- Disk: Seagate Expansion NAAS1XZJ, NTFS UUID `3E72E49772E454E5`.
- Mount: `/mnt/family-photos`, always `ro,norecover,nosuid,nodev,noexec`.
- `//100.116.57.66/family-photographs` serves only `фотографии`.
- `//100.116.57.66/family-snaps` serves only `фотки`.
- Credentials: `/etc/family-photos/smb-credentials` on Odroid, root-owned mode 0600; never commit or print this file.
- Dedicated system user: `familyphotosro`, no home and `/usr/sbin/nologin`.
- CIFS clients must use SMB 3 (`vers=3.1.1`), encryption (`seal`), and a read-only mount (`ro`).

## Access boundaries

The dedicated smbd instance listens only on `127.0.0.1:445` and `100.116.57.66:445`.
It accepts only localhost and the Ubuntu Tailscale address `100.75.131.84`.
Anonymous access, writes and following symbolic links are disabled. No share exposes the disk root.
`interfaces = 100.116.57.66/10` creates an explicit Samba interface definition for the exact host address;
`/32` and the interface name are ignored by Samba because Tailscale is point-to-point. This does not bind
other addresses or widen `hosts allow`.

## Installed files and state

- `family-photos.conf` -> `/etc/samba/family-photos.conf`.
- `family-photos-share-guard` -> `/usr/local/libexec/family-photos-share-guard`, mode 0755.
- mount and service units -> `/etc/systemd/system/` with the supplied filenames.
- Native mount is wanted by its exact UUID device; the SMB service is wanted by the mount.
- `BindsTo` links device -> mount -> service, so device/mount loss stops the share.
- The guard independently rejects a missing mount, wrong UUID, writable mount or absent photo directories.
- Dedicated Samba data: `/var/lib/family-photos-samba`, `/var/cache/family-photos-samba`,
  `/var/log/family-photos-samba`, `/run/family-photos-samba`.
- Default distribution `smbd`, `nmbd`, and `samba-ad-dc` units are masked. They were absent before setup;
  masks prevented package installation from opening unrelated listeners.
- Debian Samba/smbclient version at deployment: 4.22.11-Debian-4.22.11+dfsg-0+deb13u1.

## Verification and limits

Authenticated directory reads pass for both shares. Anonymous access and another source IP are rejected.
A write attempt was rejected with ACCESS_DENIED and left no directory. The absent-mount guard fails closed.
The photo source remains read-only and unmodified. Diagnostics are under
`/root/storage-diagnostics-20261207-photos/` on Odroid.

Capacity is blocked: only 10.38 GB free. The existing disk is not approved as an upload target.
SMART passthrough was initially unavailable in UAS mode. A controlled switch of only the
Seagate Expansion (0bc2:231a, enclosure serial NAAS1XZJ) to USB-storage/BOT enabled it.
Persistent Armbian and modprobe settings preserve the existing two 2537 entries and append
0bc2:231a:u. No reboot, hub reset, or module unload was performed.

SMART now identifies ST1000LM035-1RK172, disk serial WKP9VZBN, 4394 power-on hours.
Overall SMART passes; reallocated/pending/offline-uncorrectable counters are zero.
Historical reported-uncorrectable=2, UDMA-CRC=7 and four ATA error-log entries include
uncorrectable reads. A past thermal threshold event is recorded. Full media health is
unverified. No self-test was started; photo copying has priority over a full surface test.
Full SMART JSON/text and a corrected summary are in the diagnostics subdirectory.
The source is still the same UUID mounted read-only; it re-enumerated from sdf1 to sde1.
