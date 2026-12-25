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
and sends nothing. `RESTART_WAIT_SEC` bounds an ambiguous `deactivating` hold:
without it a dry run that finds one waits the full default 900 s before it
reports what it would do:

```sh
sudo env WAIT_SEC=0 SETTLE_SEC=1 RESTART_WAIT_SEC=5 /usr/local/sbin/odroid-disk-recover --dry-run
sudo journalctl -b -u odroid-disk-recover.service
```

A dry run still returns failure for a missing WD500. Normal operation may start
inactive services and send the configured alert; use
`sudo systemctl start odroid-disk-recover.service` only when that recovery is
intended. `--test-alert` sends a real alert and does not test disk recovery.

The timing defaults are `WAIT_SEC=900`, `POLL_SEC=5`, `SETTLE_SEC=600`,
`RESTART_WAIT_SEC=900` and `WATCHED_HOLD_ROUNDS=4`.
Disk discovery and boot settling have separate wait budgets. `WAIT_SEC` accepts
integers from 0 through 86400; zero performs an immediate disk check. `POLL_SEC`, `SETTLE_SEC` and `RESTART_WAIT_SEC` accept 1 through 86400, `WATCHED_HOLD_ROUNDS` 1 through 9999. The final discovery poll is capped by
the remaining discovery budget while a disk is still missing; once every disk
is found, polls continue at their full interval only as long as a `Restart=`
wait runs. Invalid values fail before service or alert operations.

Start clients have two additional bounds: `START_TIMEOUT_SEC=600`
per call and `START_BUDGET_SEC=900` shared across calls. Both accept decimal
integers from 1 through 86400. The budget counts seconds actually spent inside
start clients, measured with Linux `/proc/uptime` so wall-clock corrections
cannot change it — not wall-clock time between calls: polls, `RestartSec`
delays and lifted holds never spend the budget, and a late start still gets a
fresh `START_TIMEOUT_SEC` limit capped by what the budget leaves. Integer-second
clock precision permits less than one second of rounding slack per start call.
An unreadable kernel clock before a call prevents the start and is reported as
failure; one after a call logs a warning and that call's time goes uncounted.

GNU timeout sends KILL once to its disposable client process group at the wait
limit, including any client helpers. It uses no TERM grace: a client accepting
TERM could otherwise exit before an ignored-TERM helper, causing GNU timeout to
discard its later KILL while the helper holds the log pipes open. The boot-settle
client uses the same hard deadline. PID 1 owns actual service jobs outside those
client groups; the guard sends no stop, cancel or kill request to systemd.

A management action — a queued job of any kind other than start/restart (stop,
reload, …) — is left alone: the guard never replaces it, and every start uses
`--job-mode=fail`, so a conflicting stop queued after inspection also remains
intact. A compatible start (a queued start or restart job) may still be
joined until a management action is observed. After one, this invocation stops
requesting starts for all remaining inactive units in the WD500 chain, ends the
`Restart=` waits of the units already waiting, and continues their state
checks; units the `Restart=` has brought back in the meantime are still
reported normally. This conservative barrier prevents a later consumer from
restarting a dependency whose observed stop has since completed. A later
intentional recovery invocation begins with fresh state; it cannot infer
management actions that finished before that invocation began. A unit already
up at the check joins the same barrier only while it stays up: before releasing
any held start the guard re-inspects those units, because a stop that arrives
on one of them later is invisible to the polls and a resumed dependent's
`Requires=` would undo it. `deactivating` without a stop-family job is not a
management action but is ambiguous — the unit's own cleanup (`Restart=` to
follow) or a stop queued between the two reads — so the guard never starts on
it: the unit joins the `Restart=` wait, and every later start request of the
run is *held*, because starting a dependent would pull the
possibly-just-stopped unit back up. The only reading that resolves the hold is
the unit coming back up by itself (its own cleanup — the hold lifts and the
held starts go through in the same run). Any settled reading — `inactive` or
`failed` — or never coming back keeps the hold: a clean stop leaves `inactive`,
but a stop that ran past `TimeoutStopSec` (killed) or whose `ExecStop` failed
leaves the unit `failed` exactly like its own crash does, so nothing at rest
tells the two apart. While a hold is waited out, the starts parked behind it are inspected on every
pass too (jobs first): one that comes up during the hold — the chain's own jobs
— moves onto the watched list, so its later stop is caught by the release
re-check instead of being released as "the chain missed it". A resume round
re-inspects every unit this run saw up —
at a check, through a start of its own, or through a wait that came up —
before releasing any held start, and a unit it finds down joins the hold; the
units after it in the watch list keep their re-check for the next round — a
stop two units later is still caught before anything is released.
The unresolved case has its own alert section, "start held" — unless the run
really did observe a stop, in which case the held starts join the honest
management-action section instead. A watched unit (one the run saw up but never
started) that is found down again when the run ends — the hold never lifted, or
no hold ever existed and no resume round re-read it — gets a third section,
"went down again after this run saw them up": a crash and a stop with no
observable job cannot be told apart from one reading, and the run says only
what it knows. A start request systemd reports as canceled or
refused as destructive is likewise an arriving stop, not a failed job: the unit
is deferred and the barrier latches. Before the alert is built, every deferred
and held unit is re-read once — jobs first — and dropped from the report when
it is up with no stop job queued: its own restart, the chain, or the operator
brought it back. The only exception is a unit this run itself requested a
chain-missed start for — a request that reached a job and whose unit is up at
the end is reported as started, because that request was the recovery the
chain missed; only requests a stop canceled (the job never ran the unit) or the
fail mode refused (no job at all) earn no such credit — a request whose job did
run keeps it even when a stop was observed afterwards.

A held start is also not released while any unit this run reported down stays
down: a stop of an auto-restarting unit can finish between two polls and leave no
job to see, and a dependent's start could mount or pull the stopped unit back.
Those starts are reported as held.

Timeouts, exhausted budgets and deferred management jobs have distinct alert
sections. A client timeout means the service outcome is unknown and its job may
still finish in PID 1. Budget exhaustion means no further start was requested.
Neither is reported as proof that the service itself failed. The guard continues
checking other units, sends the resulting alert and exits unsuccessfully while
recovery remains incomplete. These bounds cover client waits, not every metadata
query or the separate disk-discovery phase.

A start that fails while the unit has not settled (its `Restart=` waiting to
retry, or a new start job on it) is not a failure yet. The unit joins the
`retrying` set and is polled, alongside the disk wait, for up to
`RESTART_WAIT_SEC` (default 900 s: one retry at the host-wide longest restart
delay plus a full `TimeoutStartSec`, with margin for the polls and for waiting
on an `After=` dependency) after its failed start; the wait counts poll ticks
plus the blocked-start seconds — the blocked time measured with the monotonic
kernel uptime, so early-boot wall-clock corrections cannot shorten it — not the
settle wait. A unit that comes up is logged and, when this run's own start was the
recovery that the chain missed, reported as started (a joined start never is);
one that settles down `failed`, or is still on its way after the wait, is
reported as failed. A unit that comes to rest `inactive`
with no job failed its last start on a dependency (a dependency failure leaves
the unit dead, not `failed`) or was stopped between polls — nothing can tell
the two apart, so it is reported as a start that would not come up, never as a
stop nobody ran. A management action is defined the same way at every
inspection point of the run: a queued job of any kind other than start/restart
(stop, reload, …; systemd resolves a queued try-restart into restart or
nothing). A `start` job is recovery already in flight, and a `restart`
job is never a management action: on systemd 254+ the auto-restart of a
`Requires=` dependency propagates a restart job onto the unit, and an explicit
`systemctl restart` brings the unit back on its own — both are joined or
waited out, never deferred. Other units are started without waiting for a
retry, so the guard never holds up the chain on a known-crashing unit (a
`systemctl start` of a dependent can still block behind the dependency's own
retry — that time is bounded by `START_TIMEOUT_SEC` and the shared budget).
The one exception is the ambiguous bare-`deactivating` reading described above:
a unit whose failed start left it `deactivating` with no job holds every later
start of the run, because that reading may be a just-arrived stop. After any management
action a restart is never waited for again: the retry waits of the units
already waiting end on the next poll, and the auto-restart must not undo the
operator's action. The single end-of-run alert is delayed by the retry waits:
`RESTART_WAIT_SEC` plus one `POLL_SEC` for the units of one recovery pass, and
one more such window per round of held starts a lifted hold releases — each
resumed start whose job fails earns its own wait, so the bound is the number of
hold rounds times `RESTART_WAIT_SEC + POLL_SEC`. A round opened by a watched
unit found down at the release re-check (it waits without using up any held
start) is capped by `WATCHED_HOLD_ROUNDS` (default 4): past the cap the unit
and every start still held are reported as held immediately, so crash-looping
watched units cannot delay the alert without limit.

These safeguards address concrete findings from the migration review and the
ported bounded `Restart=` wait above. The dependency-retry proposal below is
still separate work.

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
Further tests cover hung new/queued starts, client/helper TERM behavior,
shared-budget exhaustion and remaining time, pending/concurrent stops and an observed stop completing before its dependent,
invalid timing values and the valid immediate disk check. Others cover
the bounded `Restart=` wait ported from ExpenseSyncBot PR #256: a joined or
requested start that fails while the unit's `Restart=` retried and brings it up
is not reported (and a joined one is never reported as chain-missed even when
the wait succeeds); a retry that gives up `failed`, and one still activating
after `RESTART_WAIT_SEC`, are reported; a queued stop job seen during the wait
defers the retry, while a propagated `restart` job (at the first check or
during the wait) and an `inactive` at-rest unit are not mistaken for an
operator stop; a failed start returning while the unit is `deactivating`
joins the wait instead of deferring the chain; a management action seen by any
path ends the other retry waits; parallel
stuck retries do not hold up later units; another unit's slow blocked start
counts against the wait; the retry wait outlives a finished disk wait; a late
disk whose unit needs a retry is started and reported, not failed; and a dry
run requests no start and never waits on a joined or failed start — it waits
only on the ambiguous `deactivating` hold, so that its report shows the holds a
real run could lift. Fixtures use their own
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
original 35-case coverage stays alongside the later regressions: the eleven
bounded-start ones and the forty-four for the `Restart=` wait and the start holds. A few of the
early bounded-start subcases pin the old state-first reading order and were
replaced (not dropped) by the job-first rules above; every replaced behavior
has its successor case in the newer group.

Outstanding work:

- [ExpenseSyncBot #254](https://github.com/ULTRA-BOTS/ExpenseSyncBot/issues/254)
  and [ExpenseSyncBot PR #256](https://github.com/ULTRA-BOTS/ExpenseSyncBot/pull/256)
  (the bounded `Restart=` wait) are ported by the wait described above and its
  regression cases. The host re-observation on 2026-12-22 that reopened this
  (ticket #196): on that boot the guard started `ha-compose.service` while its
  own auto-restart was in flight, judged the failed job as final, and stayed
  `failed` although ha-compose came up about 80 s later by itself.
- Still separate: [ExpenseSyncBot #255](https://github.com/ULTRA-BOTS/ExpenseSyncBot/issues/255)
  tracks retrying a dependent unit after its dependency recovers.

Continue any future recovery changes here, porting and reviewing the relevant
cases before changing the installed script. Deploying the port means
re-installing the script on the host (see the install commands above); until
then the installed guard keeps the old behaviour.
