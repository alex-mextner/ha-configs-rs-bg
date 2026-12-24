# Odroid WD500 recovery

The canonical source for the current Armbian host `odroidn2` is
[`scripts/host/odroid-disk-recover.sh`](../scripts/host/odroid-disk-recover.sh), with
its [systemd unit](../scripts/host/odroid-disk-recover.service). Keep changes and
regressions in this repository; ExpenseSyncBot no longer owns this host utility.

## Scope and behaviour

The guard waits for the local WD500, checks the systemd mount/service chain and
starts units which the chain left inactive. It preserves systemd conditions,
reports units that still fail, and exits unsuccessfully when recovery or alert
delivery fails. The mount configuration remains the source of the unit dependency
chain; this script does not rewrite fstab, repair a filesystem or format a disk.

- WD500 UUID: `83c5bd3c-2cfa-494e-b0a5-17d3c92d0925`, mounted at `/mnt/wd500`.
- The checked units cover existing WD500 bind mounts, containerd, Docker,
  `ha-compose.service` and the local WD500 swapfile.
- Some bind unit names still contain old bot paths. They are existing local
  mounts, not instructions to run bots. This source relocation does not remove
  their data or change their mount definitions.
- The migrated storage/SFTP service and bot processes on Banana Pi are outside
  this guard. A missing disk on Banana Pi cannot trigger this recovery loop.
- This imperative Armbian utility is separate from the future NixOS configuration
  under `machines/odroid-n2plus/`. A source merge does not rebuild or switch a host.

The service uses `Type=exec`, has no dependency on the WD500 mount, and watches
without making the boot transaction wait for the whole discovery timeout.
Each invocation prints its private log path under `/tmp/odroid-disk-recover.*`.
If private log creation fails, it continues through journal output. It waits for
both log writers before exiting and preserves the original exit status.

## Install the reviewed source

From a checkout of the reviewed commit, on the intended Odroid host:

```sh
sudo install -m 0755 scripts/host/odroid-disk-recover.sh /usr/local/sbin/odroid-disk-recover
sudo install -m 0644 scripts/host/odroid-disk-recover.service /etc/systemd/system/odroid-disk-recover.service
sudo systemd-analyze verify /etc/systemd/system/odroid-disk-recover.service
sudo systemctl daemon-reload
sudo systemctl enable odroid-disk-recover.service
```

These commands install the source and enable the existing boot hook; they do not
start the recovery process or restart Home Assistant. Coordinate installation
with any active host maintenance and compare the installed file with the reviewed
source before declaring deployment complete:

```sh
sha256sum scripts/host/odroid-disk-recover.sh /usr/local/sbin/odroid-disk-recover
sudo systemctl cat odroid-disk-recover.service
```

Existing alert credentials stay outside Git. The compatibility default remains
`ALERT_ENV_FILE=/opt/hypercal/.env`, reading `BOT_TOKEN` and `BOT_ADMIN_ID`; an
existing systemd override may select another file on the system disk. The source
relocation does not create, copy, rotate or test-send those credentials. Check the
intended host's current credential configuration separately when commissioning
the alert path. Do not print or commit its values.

## Inspection and intentional recovery

A bounded dry run checks the current units, prints the proposed starts/alert,
and sends nothing:

```sh
sudo env WAIT_SEC=0 SETTLE_SEC=1 /usr/local/sbin/odroid-disk-recover --dry-run
sudo journalctl -b -u odroid-disk-recover.service
```

A dry run still returns failure for a missing WD500. Normal operation may start
inactive services and send the configured alert; use
`sudo systemctl start odroid-disk-recover.service` only when that recovery is
intended. `--test-alert` sends a real alert and does not test disk recovery.

The timing defaults are `WAIT_SEC=900`, `POLL_SEC=5` and `SETTLE_SEC=600`.
Disk discovery and boot settling have separate wait budgets. `WAIT_SEC` accepts
integers from 0 through 86400; zero performs an immediate disk check. `POLL_SEC`
and `SETTLE_SEC` accept 1 through 86400. The final poll is capped by the remaining
discovery budget. Invalid values fail before service or alert operations.

A failed start is not judged at once: the unit's own `Restart=` may still bring
it up. After the recovery pass the guard watches every such unit in one shared
window of `RESTART_WAIT_SEC=600` seconds (1 through 86400). A unit counts as up
only when two polls in a row see it active or reloading with the same
`InvocationID`, so a restart between them does not pass; a unit that dies after
that is not watched further. Polls are `POLL_SEC` apart (never more than the
window), so the window is rounded up to whole polls and a second look may follow
it. A unit which settles down, keeps restarting, or is still activating when the
window closes, is reported. A stop seen during the watch (a stop job, or a running
unit found inactive) is reported as deferred. The watch starts and stops nothing.
A unit which stayed down because its dependency was still retrying is reported, not started again
([#196](https://github.com/alex-mextner/ha-configs-rs-bg/issues/196)).

Start and joined-start clients have two additional bounds: `START_TIMEOUT_SEC=600`
per call and `START_BUDGET_SEC=900` shared across calls. Both accept decimal
integers from 1 through 86400. The shared clock uses Linux `/proc/uptime`, so
wall-clock corrections cannot extend it, and starts at the first actual start
request. Later calls receive only the remaining budget; integer-second clock
precision permits less than one second of rounding slack. An unreadable kernel
clock prevents a new start and is reported as failure.

GNU timeout sends KILL once to its disposable client process group at the wait
limit, including any client helpers. It uses no TERM grace: a client accepting
TERM could otherwise exit before an ignored-TERM helper, causing GNU timeout to
discard its later KILL while the helper holds the log pipes open. The boot-settle
client uses the same hard deadline. PID 1 owns actual service jobs outside those
client groups; the guard sends no stop, cancel or kill request to systemd.

The guard leaves deactivating units and pending non-start jobs alone. Every start
uses `--job-mode=fail`, so a conflicting stop queued after inspection also remains
intact. A compatible start may still be joined until a management action is
observed. After observing deactivation or a non-start job, this invocation stops
requesting starts for all remaining inactive units in the WD500 chain while
continuing their state checks. This conservative barrier prevents a later
consumer from restarting a dependency whose observed stop has since completed.
A later intentional recovery invocation begins with fresh state; it cannot infer
management actions that finished before that invocation began.

Timeouts, exhausted budgets and deferred management jobs have distinct alert
sections. A client timeout means the service outcome is unknown and its job may
still finish in PID 1. Budget exhaustion means no further start was requested.
Neither is reported as proof that the service itself failed. The guard continues
checking other units, sends the resulting alert and exits unsuccessfully while
recovery remains incomplete. These bounds cover client waits, not every metadata
query or the separate disk-discovery phase.

These safeguards address concrete findings from the migration review. They do
not implement the separate restart-policy or dependency retry proposal below.

The fixture-only
`BY_UUID_DIR` and `WD500_UUID` overrides must not accidentally enter a live service
environment.

## Tests

The migrated tests use Python's standard library with fixture executables for
`systemctl`, `curl` and `sleep`. They use no live service, disk, credentials or
network endpoint. Bash, jq, GNU coreutils timeout and ps must be available on the
test runner. The deployed Armbian host uses GNU coreutils 9.7.

Each private fixture selects an installed GNU timeout (`gnutimeout` when
available, otherwise a verified GNU `timeout`) under its own `bin/timeout`. This
also works when the workstation defaults to uutils; no system alternative or
global PATH is changed. An absent GNU implementation fails with a clear error,
without skipping the deadline cases.

```sh
python3 -m unittest discover -s tests -p test_odroid_disk_recover.py -v
bash -n scripts/host/odroid-disk-recover.sh
shellcheck scripts/host/odroid-disk-recover.sh
```

`tests/test_odroid_disk_recover.py` retains the original 35 regression cases:
current WD500-only ownership, late/missing disks, queued and failed units, skipped
conditions, log permissions/writer completion, alert outcomes and CLI arguments.
Eleven further tests cover hung new/queued starts, client/helper TERM behavior,
shared-budget exhaustion and remaining time, pending/concurrent stops and an observed stop completing before its dependent,
invalid timing values and the valid immediate disk check. Fixtures use their own
process session and clean up their own clients if a regression defeats a deadline.
The existing `make test-standalone` discovery also includes this file, so the
normal maintained-regression workflow exercises it with the same fixture runtime
selection. Broad HA test suites and machine builds belong in the established CI,
not on the production Odroid.

## Provenance and outstanding work

The imported executable behaviour is the installed revision from
[ExpenseSyncBot commit `92ca12d1`](https://github.com/ULTRA-BOTS/ExpenseSyncBot/commit/92ca12d183854c15b1a8abf7a15d339abcfb77c1).
Its original shell SHA-256 was
`60d2916c8d22a4ef41479894db0adb0fe08333d00186da38847578f3e8389929`.
The initial relocation preserves that executable logic and updates the source
comment and the unit's `Documentation=` URL. A subsequent deep review found the
existing unbounded `systemctl start` call and then exposed surviving client
helpers, conflicting stop jobs and invalid polling intervals. The bounded waits,
conflict-safe starts, timing validation and accurate incomplete-outcome alerts
above are the intentional safety repairs included with this migration. The
original 35-case coverage stays intact alongside the eleven new regressions.

Earlier work remains explicitly outstanding:

- [ExpenseSyncBot #255](https://github.com/ULTRA-BOTS/ExpenseSyncBot/issues/255)
  tracks retrying a dependent unit after its dependency recovers.

The bounded `Restart=` wait asked for in
[ExpenseSyncBot #254](https://github.com/ULTRA-BOTS/ExpenseSyncBot/issues/254)
is implemented here as described above. Continue any future recovery changes
here, porting and reviewing the relevant cases before changing the installed script.
