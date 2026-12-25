# Copyright (c) 2026 Alex Mextner
"""
Drive the Odroid disk guard with fake systemd, disks and Telegram.

The original 35 cases preserve the regression coverage from ExpenseSyncBot commit
92ca12d1; deadline regressions cover the later bounded-start repair, and a third
group drives the bounded `Restart=` wait, the start holds and their release
rules. All service and network operations use temporary stand-ins.
"""

from __future__ import annotations

import contextlib
import functools
import json
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/host/odroid-disk-recover.sh"
WD500 = "wd500-uuid"
CONTAINERD = "containerd.service"
DOCKER = "docker.service"
HA_COMPOSE = "ha-compose.service"
HOME_MOUNT = "home-ultra.mount"
SWAP = r"mnt-wd500-odroid\x2drt-swapfile.swap"
MOUNT = "var-lib-docker.mount"

# Restart= timeline step shared by the stubs: `apply <unit> <line>` puts the unit into the
# line's first word (default activating) and queues the job named by the second word
# ("job" = a start job, or "stop"/"restart" for the management jobs of a stop request).
APPLY_STEP = """#!/usr/bin/env bash
apply() {
  state=${2%% *}
  printf '%s\\n' "${state:-activating}" > "$FIX/units/$1"
  case ${2#* } in
    job) printf 'start\\n' > "$FIX/jobs/$1" ;;
    stop) printf 'stop\\n' > "$FIX/jobs/$1" ;;
    restart) printf 'restart\\n' > "$FIX/jobs/$1" ;;
    *) rm -f "$FIX/jobs/$1" ;;
  esac
}
"""

SYSTEMCTL_STUB = (
    APPLY_STEP
    + r"""printf '%s\n' "$*" >> "$FIX/systemctl.log"
apply_post_start() {
  local unit=$1
  if [ -f "$FIX/after-start-state/$unit" ]; then cat "$FIX/after-start-state/$unit" > "$FIX/units/$unit"; fi
  if [ -f "$FIX/after-start-job/$unit" ]; then cat "$FIX/after-start-job/$unit" > "$FIX/jobs/$unit"; fi
  return 0
}
case "$1" in
  is-system-running)
    if [ -n "$SETTLE_DELAY" ]; then command -p sleep "$SETTLE_DELAY"; fi
    echo running ;;
  is-active)
    if [ "$2" = ha-compose.service ] && [ -f "$FIX/finish-docker-stop" ]; then
      echo inactive > "$FIX/units/docker.service"
      rm -f "$FIX/jobs/docker.service"
      mv "$FIX/finish-docker-stop" "$FIX/finished-docker-stop"
    fi
    # A restart completing between two inspections: after N is-active reads of
    # <trigger>, the named unit comes up with its job cleared (one-shot).
    if [ -f "$FIX/revive/$2" ]; then
      read -r target left <<<"$(cat "$FIX/revive/$2")"
      if [ "$left" -le 1 ]; then
        echo active > "$FIX/units/$target"
        rm -f "$FIX/jobs/$target"
        rm -f "$FIX/revive/$2"
      else
        echo "$target $((left - 1))" > "$FIX/revive/$2"
      fi
    fi
    # An invisible operator stop completing between two inspections: after N
    # is-active reads of <trigger>, the named unit rests inactive with no job.
    if [ -f "$FIX/went-down/$2" ]; then
      read -r target left <<<"$(cat "$FIX/went-down/$2")"
      if [ "$left" -le 1 ]; then
        echo inactive > "$FIX/units/$target"
        rm -f "$FIX/jobs/$target"
        rm -f "$FIX/went-down/$2"
      else
        echo "$target $((left - 1))" > "$FIX/went-down/$2"
      fi
    fi
    s=$(cat "$FIX/units/$2" 2>/dev/null || echo active)
    # A query that fails prints nothing.
    [ "$s" = unreadable ] && s=
    echo "$s"
    [ "$s" = active ] ;;
  list-jobs)
    for u; do :; done
    # An operator action completing between inspections: after N list-jobs reads
    # of <trigger>, the named unit reads as <state> with its job cleared (one-shot).
    if [ -f "$FIX/revive-job/$u" ]; then
      read -r target state left <<<"$(cat "$FIX/revive-job/$u")"
      if [ "$left" -le 1 ]; then
        echo "$state" > "$FIX/units/$target"
        rm -f "$FIX/jobs/$target"
        rm -f "$FIX/revive-job/$u"
      else
        echo "$target $state $((left - 1))" > "$FIX/revive-job/$u"
      fi
    fi
    if [ -f "$FIX/jobs/$u" ]; then echo "7 $u $(cat "$FIX/jobs/$u") waiting"; fi ;;
  start)
    if [ -f "$FIX/racing-stop/$2" ]; then echo stop > "$FIX/jobs/$2"; fi
    if [ -f "$FIX/cancel-start/$2" ]; then
      echo "Job for $2 canceled." >&2
      exit 1
    fi
    if [ "$(cat "$FIX/jobs/$2" 2>/dev/null)" = stop ] && [[ "$*" == *--job-mode=fail* ]]; then
      # systemd's real fail-mode refusal wording.
      echo "Failed to start $2: Transaction for $2/start is destructive ($2 has 'stop' job queued, but 'start' is included in transaction)." >&2
      exit 1
    fi
    rm -f "$FIX/jobs/$2"
    if [ -f "$FIX/block/$2" ]; then
      exec "$TEST_PYTHON" "$FIX/block-client.py" "$FIX" "$2"
    fi
    if [ -f "$FIX/restart/$2" ]; then
      apply "$2" "$(sed -n 1p "$FIX/restart/$2")"
      echo "$(cat "$FIX/sleeps" 2>/dev/null || echo 0)" > "$FIX/failed-at/$2"
      apply_post_start "$2"; echo "Job for $2 failed." >&2; exit 1
    fi
    if [ -f "$FIX/fail/$2" ]; then
      # A settled failed start leaves the unit failed, not on its way somewhere.
      echo failed > "$FIX/units/$2"
      apply_post_start "$2"; echo "Job for $2 failed." >&2; exit 1
    fi
    if [ -f "$FIX/skipped/$2" ]; then exit 0; fi
    if [ -f "$FIX/start-delay/$2" ]; then command -p sleep "$(cat "$FIX/start-delay/$2")"; fi
    # Model ha-compose's real Requires=docker.service after the stop completed.
    if [ "$2" = ha-compose.service ] && [ -f "$FIX/finished-docker-stop" ]; then
      echo active > "$FIX/units/docker.service"
    fi
    echo active > "$FIX/units/$2"
    apply_post_start "$2" ;;
  *) exit 1 ;;
esac
"""
)

SLEEP_STUB = (
    APPLY_STEP
    + r"""n=$(( $(cat "$FIX/sleeps" 2>/dev/null || echo 0) + 1 ))
echo "$n" > "$FIX/sleeps"
if [ -n "$APPEAR_AFTER" ] && [ "$n" -ge "$APPEAR_AFTER" ]; then touch "$BY_UUID_DIR/$APPEAR_UUID"; fi
# A timeline not tied to a failed start (a unit the run never started): step n at sleep n.
for timeline in "$FIX"/sleep-steps/*; do
  [ -f "$timeline" ] || continue
  unit=${timeline##*/}
  step=$(sed -n "${n}p" "$timeline")
  [ -n "$step" ] && apply "$unit" "$step"
done
# An invisible operator stop completing at sleep n: inactive with no job.
for stopfile in "$FIX"/sleep-stops/*; do
  [ -f "$stopfile" ] || continue
  unit=${stopfile##*/}
  [ "$n" -ge "$(cat "$stopfile")" ] && echo inactive > "$FIX/units/$unit" && rm -f "$FIX/jobs/$unit"
done
# A stop job queued at sleep n (the stop itself still running at that moment).
for jobfile in "$FIX"/sleep-stop-jobs/*; do
  [ -f "$jobfile" ] || continue
  unit=${jobfile##*/}
  [ "$n" -ge "$(cat "$jobfile")" ] && echo stop > "$FIX/jobs/$unit"
done
for record in "$FIX"/failed-at/*; do
  [ -f "$record" ] || continue
  unit=${record##*/}
  step=$(sed -n "$((n - $(cat "$record") + 1))p" "$FIX/restart/$unit")
  [ -n "$step" ] && apply "$unit" "$step"
done
"""
)

CURL_STUB = r"""#!/usr/bin/env bash
printf '%s\n' "$*" >> "$FIX/curl-argv"
cat >> "$FIX/curl-config"
prev=""
for arg in "$@"; do
  if [ "$prev" = "-d" ]; then printf '%s' "$arg" | jq -c '.text' >> "$FIX/telegram"; fi
  prev="$arg"
done
status="$TG_STATUS"
body="$TG_BODY"
[ -n "$body" ] || body='{"ok":true}'
[ "$status" = 000 ] && body=''
printf '%s\n%s' "$body" "$status"
"""

SLOW_TEE_STUB = r"""#!/usr/bin/env bash
/usr/bin/tee "$@"
command -p sleep 0.1
parent_state=$(ps -o stat= -p "$PPID" 2>/dev/null)
case "$parent_state" in
  ""|Z*) echo exited >> "$FIX/log-writers" ;;
  *) echo alive >> "$FIX/log-writers" ;;
esac
"""


BLOCKING_CLIENT = r"""
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

fixture = Path(sys.argv[1])
with (fixture / "client-pids").open("a") as record:
    record.write(str(os.getpid()) + "\n")
ignore_client = (fixture / "ignore-term" / sys.argv[2]).exists()
if ignore_client:
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
if ignore_client or (fixture / "helper-only" / sys.argv[2]).exists():
    child = subprocess.Popen([
        sys.executable,
        "-c",
        "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(60)",
    ])
    with (fixture / "client-pids").open("a") as record:
        record.write(str(child.pid) + "\n")
time.sleep(60)
"""


@dataclass(frozen=True)
class Scenario:
    """Describe one isolated disk, systemd and alert outcome."""

    present: tuple[str, ...] = ()
    units: Mapping[str, str] = field(default_factory=dict)
    failing: tuple[str, ...] = ()
    queued: tuple[str, ...] = ()
    skipped: tuple[str, ...] = ()
    blocking: tuple[str, ...] = ()
    ignoring_term: tuple[str, ...] = ()
    helper_only_ignores_term: tuple[str, ...] = ()
    racing_stops: tuple[str, ...] = ()
    cancel_starts: tuple[str, ...] = ()
    """Starts whose job systemd canceled ("Job for X canceled.") with no stop job
    left in the queue - only the client's words mark the arriving stop."""
    completed_stop_before_dependent: bool = False
    job_types: Mapping[str, str] = field(default_factory=dict)
    start_delays: Mapping[str, int] = field(default_factory=dict)
    after_start_states: Mapping[str, str] = field(default_factory=dict)
    after_start_jobs: Mapping[str, str] = field(default_factory=dict)
    restarting: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    """Units whose `systemctl start` fails while Restart= is at it: the step each takes
    right after the failed start, then after the 1st, 2nd, ... sleep; past the end it stays
    as it is ((): activating for good). A step is a state, optionally followed by the job
    queued on it: "job" for a start job, "stop"/"restart" for a management job."""
    sleep_steps: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    """Units whose state timeline is driven by the sleep count alone (a unit the run
    never started, e.g. one held as a bare `deactivating`): the step at sleep n."""
    sleep_stops: Mapping[str, int] = field(default_factory=dict)
    """Units that an invisible operator stop takes down (inactive, no job) at the
    given sleep number: a stop on a unit the guard already passed as up."""
    sleep_stop_jobs: Mapping[str, int] = field(default_factory=dict)
    """Units whose stop job gets queued (unit still active, job visible) at the
    given sleep number; finish it with revive_after_job_reads."""
    revive_after_job_reads: Mapping[str, tuple[str, str, int]] = field(
        default_factory=dict
    )
    """After N list-jobs reads of the trigger unit, the named unit takes the given
    state and its queued job is cleared: an operator action completing unseen."""
    revive_on_read: Mapping[str, tuple[str, int]] = field(default_factory=dict)
    """After N is-active reads of the trigger unit, the named unit comes up with its
    job cleared: a restart completing between two inspections of the guard."""
    went_down_on_read: Mapping[str, tuple[str, int]] = field(default_factory=dict)
    """Mirror of revive_on_read: after N is-active reads of the trigger unit, the
    named unit rests inactive with no job: an invisible stop completing."""
    restart_wait_sec: str = "20"
    watched_hold_rounds: str = ""
    start_timeout_sec: str = "600"
    start_budget_sec: str = "900"
    process_timeout: int = 20
    late_uuid: str = ""
    after_sleeps: int = 0
    args: tuple[str, ...] = ()
    wait_sec: int = 20
    poll_sec: int = 5
    settle_delay: int = 0
    settle_sec: int = 600
    telegram_status: str = "200"
    telegram_body: str = ""
    alert_env: str = 'BOT_TOKEN="test-token"\r\nBOT_ADMIN_ID=42\r\n'
    log_creation_fails: bool = False
    slow_log_writers: bool = False


@dataclass(frozen=True)
class PrivateLog:
    """Keep private log metadata before the fixture is removed."""

    directory_mode: int
    file_mode: int
    content: str


@dataclass(frozen=True)
class Result:
    """Capture the script's observable outcome."""

    status: int
    stdout: str
    stderr: str
    calls: list[str]
    start_calls: list[str]
    telegram: list[str]
    curl_argv: list[str]
    curl_config: list[str]
    log_writers: list[str]
    private_logs: list[PrivateLog]
    sleeps: int
    remaining_jobs: dict[str, str]
    unit_states: dict[str, str]
    elapsed: float


def _write_executable(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")
    path.chmod(0o755)


def _read_lines(path: Path) -> list[str]:
    return (
        [line for line in path.read_text(encoding="utf-8").splitlines() if line]
        if path.exists()
        else []
    )


@functools.cache
def _gnu_timeout() -> str:
    # Exercise the declared production dependency even on uutils workstations.
    for name in ("gnutimeout", "timeout"):
        candidate = shutil.which(name)
        if candidate:
            version = subprocess.run(  # noqa: S603
                [candidate, "--version"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            if version.returncode == 0 and "GNU coreutils" in version.stdout:
                return candidate
    message = "Odroid recovery tests require GNU coreutils timeout; no compatible binary found"
    raise RuntimeError(message)


def _write_post_start_fixture(root: Path, scenario: Scenario) -> None:
    for category, outcomes in (
        ("after-start-state", scenario.after_start_states),
        ("after-start-job", scenario.after_start_jobs),
    ):
        for unit, outcome in outcomes.items():
            (root / "fixtures" / category / unit).write_text(
                f"{outcome}\n", encoding="utf-8"
            )


def _write_binaries(root: Path, scenario: Scenario) -> None:
    """Install the stand-in executables and the fixtures that swap them out."""
    for name, content in (
        ("systemctl", SYSTEMCTL_STUB),
        ("sleep", SLEEP_STUB),
        ("curl", CURL_STUB),
    ):
        _write_executable(root / "bin" / name, content)
    (root / "bin/timeout").symlink_to(_gnu_timeout())
    for marker, path, content in (
        (
            scenario.completed_stop_before_dependent,
            "fixtures/finish-docker-stop",
            "",
        ),
        (scenario.log_creation_fails, "bin/mktemp", "#!/bin/sh\nexit 1\n"),
        (scenario.slow_log_writers, "bin/tee", SLOW_TEE_STUB),
    ):
        if not marker:
            continue
        if content:
            _write_executable(root / path, content)
        else:
            (root / path).touch()


def _write_event_fixtures(root: Path, scenario: Scenario) -> None:
    """Install fixtures for events that unfold during the run."""
    for unit, steps in scenario.sleep_steps.items():
        (root / "fixtures/sleep-steps" / unit).write_text(
            "".join(f"{step}\n" for step in steps), encoding="utf-8"
        )
    for unit, at_sleep in scenario.sleep_stops.items():
        (root / "fixtures/sleep-stops" / unit).write_text(
            f"{at_sleep}\n", encoding="utf-8"
        )
    for unit, at_sleep in scenario.sleep_stop_jobs.items():
        (root / "fixtures/sleep-stop-jobs" / unit).write_text(
            f"{at_sleep}\n", encoding="utf-8"
        )
    for trigger, (unit, reads) in scenario.revive_on_read.items():
        (root / "fixtures/revive" / trigger).write_text(
            f"{unit} {reads}\n", encoding="utf-8"
        )
    for trigger, (unit, reads) in scenario.went_down_on_read.items():
        (root / "fixtures/went-down" / trigger).write_text(
            f"{unit} {reads}\n", encoding="utf-8"
        )
    for trigger, (unit, state, reads) in scenario.revive_after_job_reads.items():
        (root / "fixtures/revive-job" / trigger).write_text(
            f"{unit} {state} {reads}\n", encoding="utf-8"
        )


def _make_fixture(root: Path, scenario: Scenario) -> None:
    for relative in (
        "bin",
        "fixtures",
        "by-uuid",
        "fixtures/units",
        "fixtures/sleep-steps",
        "fixtures/sleep-stops",
        "fixtures/sleep-stop-jobs",
        "fixtures/revive",
        "fixtures/went-down",
        "fixtures/revive-job",
        "fixtures/fail",
        "fixtures/jobs",
        "fixtures/skipped",
        "fixtures/block",
        "fixtures/ignore-term",
        "fixtures/helper-only",
        "fixtures/racing-stop",
        "fixtures/cancel-start",
        "fixtures/start-delay",
        "fixtures/after-start-state",
        "fixtures/after-start-job",
        "fixtures/restart",
        "fixtures/failed-at",
    ):
        (root / relative).mkdir()
    _write_binaries(root, scenario)
    for uuid in scenario.present:
        (root / "by-uuid" / uuid).touch()
    for unit, state in scenario.units.items():
        (root / "fixtures/units" / unit).write_text(f"{state}\n", encoding="utf-8")
    for category, units in (
        ("fail", scenario.failing),
        ("jobs", scenario.queued),
        ("skipped", scenario.skipped),
        ("block", scenario.blocking),
        ("ignore-term", scenario.ignoring_term),
        ("helper-only", scenario.helper_only_ignores_term),
        ("racing-stop", scenario.racing_stops),
        ("cancel-start", scenario.cancel_starts),
    ):
        for unit in units:
            (root / "fixtures" / category / unit).touch()
    for unit in scenario.queued:
        (root / "fixtures/jobs" / unit).write_text("start\n", encoding="utf-8")
    for unit, job_type in scenario.job_types.items():
        (root / "fixtures/jobs" / unit).write_text(f"{job_type}\n", encoding="utf-8")
    for unit, delay in scenario.start_delays.items():
        (root / "fixtures/start-delay" / unit).write_text(str(delay), encoding="utf-8")
    for unit, steps in scenario.restarting.items():
        (root / "fixtures/restart" / unit).write_text(
            "".join(f"{step}\n" for step in steps), encoding="utf-8"
        )
    _write_event_fixtures(root, scenario)
    _write_post_start_fixture(root, scenario)
    (root / "alert.env").write_text(scenario.alert_env, encoding="utf-8")
    (root / "fixtures/block-client.py").write_text(BLOCKING_CLIENT, encoding="utf-8")


def _environment(root: Path, scenario: Scenario) -> dict[str, str]:
    # Never inherit credentials, live UUID overrides or systemd invocation metadata.
    return {
        "PATH": f"{root / 'bin'}:{os.environ['PATH']}",
        "FIX": str(root / "fixtures"),
        "BY_UUID_DIR": str(root / "by-uuid"),
        "WD500_UUID": WD500,
        "TMPDIR": str(root),
        "START_TIMEOUT_SEC": scenario.start_timeout_sec,
        "START_BUDGET_SEC": scenario.start_budget_sec,
        "TEST_PYTHON": sys.executable,
        "WAIT_SEC": str(scenario.wait_sec),
        "POLL_SEC": str(scenario.poll_sec),
        "RESTART_WAIT_SEC": scenario.restart_wait_sec,
        "WATCHED_HOLD_ROUNDS": scenario.watched_hold_rounds or "4",
        "SETTLE_DELAY": str(scenario.settle_delay) if scenario.settle_delay else "",
        "SETTLE_SEC": str(scenario.settle_sec),
        "ALERT_ENV_FILE": str(root / "alert.env"),
        "TG_STATUS": scenario.telegram_status,
        "TG_BODY": scenario.telegram_body,
        "APPEAR_AFTER": str(scenario.after_sleeps) if scenario.late_uuid else "",
        "APPEAR_UUID": scenario.late_uuid,
    }


def _kill_fixture_session(process: subprocess.Popen[str], root: Path) -> None:
    # Every candidate PID is checked against this test's private session first.
    for text_pid in _read_lines(root / "fixtures/client-pids"):
        try:
            pid = int(text_pid)
            if os.getsid(pid) == process.pid:
                os.killpg(os.getpgid(pid), signal.SIGKILL)
        except ProcessLookupError:
            pass
    with contextlib.suppress(ProcessLookupError):
        os.killpg(process.pid, signal.SIGKILL)


def _run(scenario: Scenario) -> Result:
    # Runtime logs must be beneath /tmp; TemporaryDirectory creates a private,
    # unpredictable name and cleans only this test's own fixture on exit.
    with tempfile.TemporaryDirectory(
        prefix="odroid-disk-recover-fixture-",
        dir="/tmp",
    ) as directory:
        root = Path(directory)
        _make_fixture(root, scenario)
        started = time.monotonic()
        # This session owns only fixture processes, never host services. Clean up
        # its blocked-client groups too if a regression defeats the script bound.
        with subprocess.Popen(  # noqa: S603
            ["bash", str(SCRIPT), *scenario.args],  # noqa: S607
            env=_environment(root, scenario),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        ) as process:
            try:
                stdout, stderr = process.communicate(timeout=scenario.process_timeout)
            except subprocess.TimeoutExpired:
                _kill_fixture_session(process, root)
                process.communicate()
                raise
            status = process.returncode
        elapsed = time.monotonic() - started
        fixture = root / "fixtures"
        calls = _read_lines(fixture / "systemctl.log")
        logs = [
            PrivateLog(
                directory_mode=stat.S_IMODE(path.stat().st_mode),
                file_mode=stat.S_IMODE((path / "run.log").stat().st_mode),
                content=(path / "run.log").read_text(encoding="utf-8"),
            )
            for path in sorted(root.glob("odroid-disk-recover.*"))
        ]
        return Result(
            status=status,
            stdout=stdout,
            stderr=stderr,
            calls=calls,
            start_calls=[
                line.split()[1] for line in calls if line.startswith("start ")
            ],
            telegram=[json.loads(line) for line in _read_lines(fixture / "telegram")],
            curl_argv=_read_lines(fixture / "curl-argv"),
            curl_config=_read_lines(fixture / "curl-config"),
            log_writers=_read_lines(fixture / "log-writers"),
            private_logs=logs,
            sleeps=int("".join(_read_lines(fixture / "sleeps")) or "0"),
            remaining_jobs={
                path.name: path.read_text().strip()
                for path in (fixture / "jobs").iterdir()
            },
            unit_states={
                path.name: path.read_text().strip()
                for path in (fixture / "units").iterdir()
            },
            elapsed=elapsed,
        )


class DiskRecoveryTests(unittest.TestCase):
    """Preserve deployed coverage and bound otherwise indefinitely blocked clients."""

    def test_retired_storage_and_migrated_services_are_ignored(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={
                    "pm2-www-data.service": "inactive",
                    "actions.runner.alex-mextner-ExpenseSyncBot.odroid.service": "inactive",
                    "caddy.service": "inactive",
                    "mnt-storage.mount": "inactive",
                    "odroid-storage-sftp.service": "inactive",
                },
            )
        )
        self.assertEqual(result.status, 0)
        self.assertEqual(result.start_calls, [])
        self.assertEqual(result.telegram, [])
        self.assertEqual(result.sleeps, 0)
        self.assertNotRegex(
            "\n".join(result.calls), r"storage|sftp|pm2|caddy|actions\.runner"
        )

    def test_all_local_units_active_changes_nothing(self) -> None:
        result = _run(Scenario(present=(WD500,)))
        self.assertEqual(result.status, 0)
        self.assertEqual(result.start_calls, [])
        self.assertEqual(result.telegram, [])
        self.assertEqual(result.sleeps, 0)
        self.assertIn("nothing to do", result.stdout)

    def test_run_log_is_private_and_contains_outcome_without_credentials(self) -> None:
        result = _run(Scenario())
        self.assertEqual(result.status, 1)
        self.assertEqual(len(result.private_logs), 1)
        log = result.private_logs[0]
        self.assertEqual(log.directory_mode, 0o700)
        self.assertEqual(log.file_mode, 0o600)
        self.assertIn("start log=", log.content)
        self.assertIn("complete exit=1", log.content)
        self.assertNotIn("test-token", log.content)

    def test_log_failure_keeps_recovery_and_alert_delivery(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,), units={DOCKER: "failed"}, log_creation_fails=True
            )
        )
        self.assertEqual(result.status, 0)
        self.assertEqual(result.start_calls, [DOCKER])
        self.assertEqual(len(result.telegram), 1)
        self.assertIn("private run log unavailable", result.stderr)
        self.assertEqual(result.private_logs, [])

    def test_process_waits_for_both_log_writers(self) -> None:
        result = _run(Scenario(present=(WD500,), slow_log_writers=True))
        self.assertEqual(result.status, 0)
        self.assertEqual(result.log_writers, ["alive", "alive"])
        self.assertIn("complete exit=0", result.private_logs[0].content)

    def _assert_skipped_swap_fails(self, *, queued: bool) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={SWAP: "inactive"},
                skipped=(SWAP,),
                queued=(SWAP,) if queued else (),
            )
        )
        self.assertEqual(result.status, 1)
        # A unit with a start job queued is joined by waiting, never with a second
        # start request; a unit without a job gets the skipped request.
        self.assertEqual(result.start_calls, [] if queued else [SWAP])
        self.assertEqual(len(result.telegram), 1)
        self.assertIn(
            f"would not start after the disk appeared: {SWAP}", result.telegram[0]
        )
        self.assertNotIn("started them:", result.telegram[0])
        # A condition-skipped start returns success but leaves the unit inactive at
        # rest: it has settled, so it is reported as a failed start without a wait.
        # The queued case joins the chain's own start, whose wait ends the same way.
        if not queued:
            self.assertIn("not up after start (state=inactive)", result.stderr)

    def test_condition_skipped_swap_without_job_fails(self) -> None:
        self._assert_skipped_swap_fails(queued=False)

    def test_condition_skipped_swap_with_queued_job_is_joined_not_started(self) -> None:
        self._assert_skipped_swap_fails(queued=True)

    def test_late_disk_joins_queued_chain_without_alert(self) -> None:
        result = _run(
            Scenario(
                late_uuid=WD500,
                after_sleeps=2,
                units={
                    "mnt-wd500.mount": "inactive",
                    DOCKER: "inactive",
                    HA_COMPOSE: "inactive",
                },
                queued=("mnt-wd500.mount", DOCKER, HA_COMPOSE),
                # The queued chain jobs complete on their own at poll 1.
                sleep_steps={
                    "mnt-wd500.mount": ("active",),
                    DOCKER: ("active",),
                    HA_COMPOSE: ("active",),
                },
            )
        )
        self.assertEqual(result.status, 0)
        # The whole chain was joined by waiting: no start request of this run.
        self.assertEqual(result.start_calls, [])
        self.assertEqual(result.telegram, [])
        self.assertEqual(result.stderr, "")

    def test_units_without_jobs_are_started_and_reported(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={
                    "mnt-wd500.mount": "failed",
                    DOCKER: "inactive",
                    HA_COMPOSE: "inactive",
                },
            )
        )
        self.assertEqual(result.status, 0)
        self.assertEqual(result.start_calls, ["mnt-wd500.mount", DOCKER, HA_COMPOSE])
        self.assertEqual(len(result.telegram), 1)
        self.assertIn(
            "the disk's unit chain missed these, started them: mnt-wd500.mount docker.service",
            result.telegram[0],
        )
        self.assertIn(f"WARNING: started {DOCKER}", result.stderr)

    def test_failed_queued_job_is_named_and_fails(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={DOCKER: "inactive"},
                queued=(DOCKER,),
                failing=(DOCKER,),
            )
        )
        self.assertEqual(result.status, 1)
        self.assertIn(
            f"would not start after the disk appeared: {DOCKER}", result.telegram[0]
        )

    def test_units_are_checked_after_boot_transaction(self) -> None:
        result = _run(Scenario(present=(WD500,), units={DOCKER: "failed"}))
        settle = result.calls.index("is-system-running --wait")
        self.assertGreaterEqual(settle, 0)
        first_active = next(
            i for i, call in enumerate(result.calls) if call.startswith("is-active ")
        )
        self.assertLess(settle, first_active)
        self.assertEqual(
            len(
                [call for call in result.calls if call.startswith("is-system-running")]
            ),
            1,
        )

    def test_late_discovery_and_boot_settling_have_independent_budgets(self) -> None:
        result = _run(
            Scenario(
                late_uuid=WD500, after_sleeps=2, wait_sec=2, poll_sec=1, settle_delay=1
            )
        )
        self.assertNotIn("never appeared", result.stderr)
        self.assertEqual(result.telegram, [])
        self.assertEqual(result.sleeps, 2)
        self.assertEqual(result.status, 0)

    # A unit whose start is already in flight is joined by WAITING only - never
    # with a second `start` request, which after a completed stop would bring the
    # unit back against the operator's action. Its own restart comes up at poll 1.
    def test_activating_unit_is_joined_without_alert(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={HA_COMPOSE: "activating"},
                sleep_steps={HA_COMPOSE: ("active",)},
            )
        )
        self.assertEqual(result.status, 0)
        self.assertEqual(result.start_calls, [])
        self.assertEqual(result.telegram, [])

    def test_reloading_unit_is_left_alone(self) -> None:
        result = _run(Scenario(present=(WD500,), units={HA_COMPOSE: "reloading"}))
        self.assertEqual(result.status, 0)
        self.assertEqual(result.start_calls, [])
        self.assertEqual(result.telegram, [])

    def test_joined_start_that_fails_is_reported(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={HA_COMPOSE: "activating"},
                # The chain's own start exhausts its retries and the unit settles
                # failed: the run joined the start (never issued one) and reports
                # the outcome it observed.
                sleep_steps={HA_COMPOSE: ("failed",)},
            )
        )
        self.assertEqual(result.status, 1)
        self.assertEqual(result.start_calls, [])
        self.assertIn(
            "ha-compose.service (wd500) rests failed after the chain's own start",
            result.stderr,
        )
        self.assertEqual(len(result.telegram), 1)
        self.assertIn(
            "would not start after the disk appeared: ha-compose.service",
            result.telegram[0],
        )

    # ExpenseSyncBot #254: on the 2026-11-14 boot ha-compose's job failed twice, its own
    # Restart= had it up 40 s later, and the guard, having judged it by the failed job,
    # stayed failed itself.
    def test_joined_job_fails_but_restart_brings_the_unit_up_not_reported(
        self,
    ) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={HA_COMPOSE: "activating"},
                sleep_steps={HA_COMPOSE: ("activating", "activating", "active")},
            )
        )
        self.assertEqual(result.status, 0)
        self.assertEqual(result.start_calls, [])
        self.assertEqual(result.sleeps, 3)
        self.assertIn(
            "ha-compose.service (wd500) came up during the Restart= wait", result.stdout
        )
        self.assertNotIn("ERROR", result.stderr)
        self.assertEqual(result.telegram, [])

    def test_unit_already_up_again_when_failed_start_returns_not_reported(
        self,
    ) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={HA_COMPOSE: "activating"},
                sleep_steps={HA_COMPOSE: ("active",)},
            )
        )
        self.assertEqual(result.status, 0)
        self.assertEqual(result.sleeps, 1)
        self.assertNotIn("ERROR", result.stderr)
        self.assertEqual(result.telegram, [])

    def test_retry_that_fails_and_cleans_up_before_success_not_reported(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={HA_COMPOSE: "activating"},
                sleep_steps={
                    HA_COMPOSE: ("activating", "deactivating", "activating", "active")
                },
            )
        )
        self.assertEqual(result.status, 0)
        self.assertEqual(result.sleeps, 4)
        self.assertEqual(result.telegram, [])

    def test_restart_gives_up_after_a_few_tries_alert_names_unit_fails(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={HA_COMPOSE: "activating"},
                sleep_steps={HA_COMPOSE: ("activating", "activating", "failed")},
            )
        )
        self.assertEqual(result.status, 1)
        self.assertEqual(result.sleeps, 3)
        self.assertIn(
            "ERROR: ha-compose.service (wd500) rests failed after the chain's own start",
            result.stderr,
        )
        self.assertIn(
            "would not start after the disk appeared: ha-compose.service",
            result.telegram[0],
        )

    def test_unit_still_activating_after_restart_wait_alert_fails(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={HA_COMPOSE: "activating"},
                restarting={HA_COMPOSE: ()},
                restart_wait_sec="20",
                process_timeout=30,
            )
        )
        self.assertEqual(result.status, 1)
        self.assertEqual(result.sleeps, 4)
        self.assertIn(
            "ERROR: ha-compose.service (wd500) is still activating after the chain's"
            " own start and the 20s wait",
            result.stderr,
        )
        self.assertIn(
            "would not start after the disk appeared: ha-compose.service",
            result.telegram[0],
        )

    def test_units_stuck_in_restart_are_waited_for_together(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={
                    CONTAINERD: "activating",
                    DOCKER: "activating",
                    HA_COMPOSE: "inactive",
                },
                restarting={CONTAINERD: (), DOCKER: ()},
                restart_wait_sec="20",
                process_timeout=30,
            )
        )
        self.assertEqual(result.status, 1)
        # containerd and docker are joined by waiting (their start is in flight);
        # only the missed dependent gets a start of this run.
        self.assertEqual(result.start_calls, [HA_COMPOSE])
        # ha-compose is started right after the first check, not after the joined
        # units' waits. This is the ordering proof: before ha-compose was started,
        # containerd was read once - the first check. A poll-driven retry judgement
        # before the start would have added a read only after a sleep.
        ha_start = next(
            i
            for i, call in enumerate(result.calls)
            if call.startswith(f"start {HA_COMPOSE}")
        )
        self.assertEqual(
            sum(
                1
                for call in result.calls[:ha_start]
                if call == f"is-active {CONTAINERD}"
            ),
            1,
        )
        self.assertEqual(result.sleeps, 4)
        self.assertIn(
            f"would not start after the disk appeared: {CONTAINERD} {DOCKER}",
            result.telegram[0],
        )
        self.assertIn(f"started them: {HA_COMPOSE}", result.telegram[0])

    def test_missed_unit_whose_restart_brings_it_up_reported_as_started(
        self,
    ) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={CONTAINERD: "failed"},
                restarting={CONTAINERD: ("activating", "active")},
            )
        )
        self.assertEqual(result.status, 0)
        self.assertEqual(result.start_calls, [CONTAINERD])
        self.assertIn(f"WARNING: started {CONTAINERD}", result.stderr)
        self.assertEqual(len(result.telegram), 1)
        self.assertIn(f"started them: {CONTAINERD}", result.telegram[0])
        self.assertNotIn("would not start", result.telegram[0])

    # A systemd 254+ auto-restart queues a plain `start` job; this models the unit
    # waiting with that job queued when the failed start returns.
    def test_joined_unit_with_start_job_queued_is_waited_for(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={HA_COMPOSE: "activating"},
                sleep_steps={HA_COMPOSE: ("inactive job", "inactive job", "active")},
            )
        )
        self.assertEqual(result.status, 0)
        self.assertEqual(result.start_calls, [])
        self.assertEqual(result.sleeps, 3)
        self.assertEqual(result.telegram, [])

    # A joined start (the unit already had a start job) that is brought up by the
    # chain is not this run's recovery: it must never be reported as a unit the
    # chain missed, only the joined outcome itself matters.
    def test_joined_queued_start_recovered_by_restart_is_not_reported(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={HA_COMPOSE: "inactive"},
                job_types={HA_COMPOSE: "start"},
                sleep_steps={HA_COMPOSE: ("activating", "active")},
            )
        )
        self.assertEqual(result.status, 0)
        self.assertEqual(result.start_calls, [])
        self.assertNotIn("started them", "\n".join(result.telegram))
        self.assertNotIn("WARNING: started", result.stderr)
        self.assertEqual(result.telegram, [])

    # A stop job that appears during the wait is a management action, not a start that
    # would not come up: the unit is deferred, never reported as a failed start.
    def test_stop_job_during_restart_wait_defers_not_fails(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={HA_COMPOSE: "activating"},
                sleep_steps={HA_COMPOSE: ("activating", "inactive stop")},
            )
        )
        self.assertEqual(result.status, 1)
        self.assertEqual(result.sleeps, 2)
        self.assertIn(
            "WARNING: ha-compose.service recovery deferred during"
            " the Restart= wait: job=stop",
            result.stderr,
        )
        self.assertNotIn("could not start ha-compose.service", result.stderr)
        self.assertIn("deferred", result.telegram[0])
        self.assertNotIn("would not start", result.telegram[0])

    # A unit at rest `inactive` with no job failed its last start on a dependency (a
    # dependency failure leaves the unit dead, not failed) or was stopped between polls:
    # nothing can tell the two apart, so it is reported as a start that would not come
    # up, never as a stop nobody ran.
    def test_joined_unit_that_cleans_up_and_stops_for_good_alert_fails(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={HA_COMPOSE: "activating"},
                sleep_steps={HA_COMPOSE: ("activating", "deactivating", "inactive")},
            )
        )
        self.assertEqual(result.status, 1)
        self.assertEqual(result.sleeps, 3)
        self.assertIn("rests inactive after the chain's own start", result.stderr)
        self.assertNotIn("deferred", result.stderr)

    # A `restart` job during the wait is not a management action: on systemd 254+ the
    # auto-restart of a Required dependency propagates a restart job onto the unit, and
    # treating it as an operator action would re-create the false failure #254 removed.
    def test_restart_job_during_wait_is_waited_out_not_deferred(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={HA_COMPOSE: "activating"},
                sleep_steps={
                    HA_COMPOSE: ("activating", "activating restart", "active")
                },
            )
        )
        self.assertEqual(result.status, 0)
        self.assertEqual(result.sleeps, 3)
        self.assertNotIn("deferred", result.stderr)
        self.assertEqual(result.telegram, [])

    # The same rule at the first check: a queued `restart` job is not deferred; the
    # guard joins it with its own start (fail mode keeps it intact).
    def test_restart_job_at_first_check_is_joined_not_deferred(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={DOCKER: "inactive"},
                job_types={DOCKER: "restart"},
                # The propagated restart brings the unit up on poll 1.
                sleep_steps={DOCKER: ("active",)},
            )
        )
        self.assertEqual(result.status, 0)
        # Joined by waiting: the run never issued a start for it.
        self.assertEqual(result.start_calls, [])
        self.assertNotIn("deferred", result.stderr)
        # A joined start is never reported as one the chain missed: nothing is alerted.
        self.assertEqual(result.telegram, [])
        self.assertNotIn("WARNING: started", result.stderr)

    # A failed start that returns while the unit is still `deactivating` (its own
    # cleanup, Restart= to follow) joins the wait like any other unsettled reading;
    # deferring here would latch the barrier and defer the whole chain on the unit's
    # own cleanup.
    def test_failed_start_returning_deactivating_joins_the_wait(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={DOCKER: "inactive"},
                restarting={DOCKER: ("deactivating", "activating", "active")},
            )
        )
        self.assertEqual(result.status, 0)
        self.assertEqual(result.start_calls, [DOCKER])
        self.assertEqual(result.sleeps, 2)
        self.assertNotIn("deferred", result.stderr)
        # A chain-missed unit the Restart= brought up: reported as started, not failed.
        self.assertIn(f"started them: {DOCKER}", result.telegram[0])

    # A management action seen by any path ends all retry waits: the guard stops
    # judging units while an operator's action is the reason things are down.
    def test_management_action_during_wait_ends_other_retry_waits(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={CONTAINERD: "activating", DOCKER: "activating"},
                sleep_steps={
                    CONTAINERD: ("activating",),  # stays activating through the wait
                    DOCKER: ("activating", "activating stop"),  # stop job on poll 1
                },
                restart_wait_sec="60",
            )
        )
        self.assertEqual(result.status, 1)
        # docker's stop job defers it and latches the barrier; containerd's wait is
        # cut short by the barrier on the very next poll: three polls for the
        # stop to arrive and both waits to end, not the 12 the full 60 s would take.
        self.assertEqual(result.sleeps, 3)
        self.assertNotIn("could not start", result.stderr)
        self.assertIn("deferred", result.telegram[0])
        self.assertIn(CONTAINERD, result.telegram[0])
        self.assertIn(DOCKER, result.telegram[0])

    def test_another_unit_slow_start_counts_against_restart_wait(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={CONTAINERD: "activating", HA_COMPOSE: "inactive"},
                sleep_steps={CONTAINERD: ("activating",)},
                start_delays={HA_COMPOSE: 2},
                restart_wait_sec="2",
                poll_sec=1,
            )
        )
        self.assertEqual(result.status, 1)
        # ha-compose's start blocked for 2 real seconds: containerd's wait was over
        # before any poll.
        self.assertEqual(result.sleeps, 0)
        self.assertIn(
            f"{CONTAINERD} (wd500) is still activating after the chain's own start"
            " and the 2s wait",
            result.stderr,
        )

    def test_missed_unit_whose_restart_gives_up_reported_failed_only(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={CONTAINERD: "failed"},
                restarting={CONTAINERD: ("activating", "failed")},
            )
        )
        self.assertEqual(result.status, 1)
        self.assertIn(
            f"ERROR: could not start {CONTAINERD} (wd500), it was failed and is now failed",
            result.stderr,
        )
        self.assertNotIn("WARNING: started", result.stderr)
        self.assertIn(
            f"would not start after the disk appeared: {CONTAINERD}",
            result.telegram[0],
        )
        self.assertNotIn("started them", result.telegram[0])

    def test_late_disk_whose_unit_needs_a_restart_is_started_not_failed(self) -> None:
        result = _run(
            Scenario(
                late_uuid=WD500,
                after_sleeps=2,
                units={HA_COMPOSE: "inactive"},
                restarting={HA_COMPOSE: ("activating", "activating", "active")},
            )
        )
        self.assertEqual(result.status, 0)
        self.assertEqual(result.start_calls, [HA_COMPOSE])
        self.assertEqual(result.sleeps, 4)
        self.assertEqual(len(result.telegram), 1)
        self.assertIn("started them: ha-compose.service", result.telegram[0])
        self.assertNotIn("would not start", result.telegram[0])

    def test_retry_wait_runs_past_the_disk_wait(self) -> None:
        result = _run(
            Scenario(
                late_uuid=WD500,
                after_sleeps=2,
                wait_sec=15,
                units={HA_COMPOSE: "inactive"},
                restarting={HA_COMPOSE: ("activating",)},
                restart_wait_sec="60",
            )
        )
        # The disk appears on sleep 2 and its recovery start fails; the retry wait
        # outlives WAIT_SEC, and the recovered disk is never reported missing.
        self.assertNotIn("never appeared", result.stderr)
        self.assertEqual(result.status, 1)
        self.assertEqual(result.sleeps, 14)  # polls to 70s, the wait ends at 70
        self.assertEqual(len(result.telegram), 1)
        self.assertIn(
            "would not start after the disk appeared: ha-compose.service",
            result.telegram[0],
        )

    # A dry run that finds an ambiguous bare `deactivating` really waits it out
    # and lets the hold lift, so it describes what a real run would start - the
    # wait is bounded by RESTART_WAIT_SEC (docs), never left at the 900 s default.
    def test_dry_run_waits_out_hold_then_describes_the_starts(self) -> None:
        result = _run(
            Scenario(
                args=("--dry-run",),
                present=(WD500,),
                units={CONTAINERD: "deactivating", DOCKER: "inactive"},
                sleep_steps={CONTAINERD: ("deactivating", "active")},
                restart_wait_sec="10",
            )
        )
        self.assertEqual(result.start_calls, [])  # a dry run never starts
        self.assertIn("would wait for containerd.service", result.stdout)
        self.assertIn("would start docker.service", result.stdout)
        # The dry-run alert is only described on stdout, never sent.
        self.assertIn("would alert", result.stdout)
        self.assertIn("would start: docker.service", result.stdout)
        self.assertNotIn("start held", result.stdout)
        self.assertEqual(result.telegram, [])
        self.assertEqual(result.status, 0)

    def test_missing_disk_starts_nothing_alerts_and_fails(self) -> None:
        result = _run(
            Scenario(
                units={"mnt-wd500.mount": "failed", DOCKER: "inactive"}, wait_sec=20
            )
        )
        self.assertEqual(result.status, 1)
        self.assertEqual(result.start_calls, [])
        self.assertEqual(result.sleeps, 4)
        self.assertIn(
            f"ERROR: wd500 never appeared: no /dev/disk/by-uuid/{WD500} after 20s",
            result.stderr,
        )
        self.assertEqual(len(result.telegram), 1)
        self.assertIn(
            f"USB disk did not appear at boot (waited 20s): wd500 ({WD500})",
            result.telegram[0],
        )
        self.assertIn(DOCKER, result.telegram[0])
        self.assertIn(SWAP, result.telegram[0])
        self.assertIn("systemctl start odroid-disk-recover", result.telegram[0])

    def test_missing_disk_alert_names_only_current_local_units(self) -> None:
        result = _run(Scenario(wait_sec=10))
        self.assertEqual(result.status, 1)
        self.assertEqual(result.calls, [])
        self.assertEqual(len(result.telegram), 1)
        self.assertIn(f"wd500 ({WD500})", result.telegram[0])
        self.assertNotRegex(
            result.telegram[0], r"storage|sftp|pm2|caddy|actions\.runner"
        )
        self.assertIn(DOCKER, result.telegram[0])
        self.assertIn(SWAP, result.telegram[0])

    def test_failed_unit_does_not_prevent_remaining_recovery(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={DOCKER: "failed", HA_COMPOSE: "failed"},
                failing=(DOCKER,),
            )
        )
        self.assertEqual(result.status, 1)
        self.assertEqual(result.start_calls, [DOCKER, HA_COMPOSE])
        self.assertIn(f"ERROR: could not start {DOCKER}", result.stderr)
        self.assertEqual(len(result.telegram), 1)
        self.assertIn(
            f"would not start after the disk appeared: {DOCKER}", result.telegram[0]
        )
        self.assertIn(f"started them: {HA_COMPOSE}", result.telegram[0])
        self.assertEqual(
            result.telegram[0].count("journalctl -b -u odroid-disk-recover"), 1
        )

    def test_inactive_swap_is_started_without_restarting_other_units(self) -> None:
        result = _run(Scenario(present=(WD500,), units={SWAP: "inactive"}))
        self.assertEqual(result.status, 0)
        self.assertEqual(result.start_calls, [SWAP])
        self.assertEqual(len(result.telegram), 1)

    def test_dry_run_missing_disk_only_prints_alert(self) -> None:
        result = _run(Scenario(args=("--dry-run",)))
        self.assertEqual(result.status, 1)
        self.assertEqual(result.start_calls, [])
        self.assertEqual(result.telegram, [])
        self.assertIn("[dry-run] would alert: 🚨", result.stdout)
        self.assertIn(f"wd500 ({WD500})", result.stdout)
        self.assertNotIn("would start", result.stdout)
        self.assertNotIn("journalctl -b", result.stdout)

    def test_dry_run_local_gap_only_describes_recovery(self) -> None:
        result = _run(
            Scenario(
                args=("--dry-run",),
                present=(WD500,),
                units={SWAP: "inactive", DOCKER: "failed"},
            )
        )
        self.assertEqual(result.status, 0)
        self.assertEqual(result.start_calls, [])
        self.assertEqual(result.telegram, [])
        self.assertIn(f"[dry-run] would start {SWAP}", result.stdout)
        self.assertIn(f"[dry-run] would start {DOCKER}", result.stdout)
        self.assertIn("[dry-run] would alert: ⚠️", result.stdout)
        self.assertNotIn("journalctl -b", result.stdout)

    def test_dry_run_all_active_does_nothing(self) -> None:
        result = _run(Scenario(args=("--dry-run",), present=(WD500,)))
        self.assertEqual(result.status, 0)
        self.assertIn("nothing to do", result.stdout)

    def test_dry_run_activating_unit_only_describes_wait(self) -> None:
        result = _run(
            Scenario(
                args=("--dry-run",), present=(WD500,), units={HA_COMPOSE: "activating"}
            )
        )
        self.assertEqual(result.status, 0)
        self.assertEqual(result.start_calls, [])
        self.assertIn(
            "[dry-run] ha-compose.service (wd500) has a job running", result.stdout
        )

    def test_token_stays_out_of_argv_and_crlf_env_is_supported(self) -> None:
        result = _run(Scenario(wait_sec=5))
        self.assertNotIn("test-token", "\n".join(result.curl_argv))
        self.assertEqual(
            result.curl_config,
            ['url = "https://api.telegram.org/bottest-token/sendMessage"'],
        )
        self.assertRegex("\n".join(result.curl_argv), r'"chat_id": ?"42"')

    def test_telegram_connection_failure_retries_and_fails(self) -> None:
        result = _run(Scenario(telegram_status="000"))
        self.assertEqual(result.status, 1)
        self.assertEqual(len(result.telegram), 3)
        self.assertIn(
            "ERROR: Telegram alert failed (HTTP 000, no Telegram answer, after 3 attempts)",
            result.stderr,
        )

    def test_http_200_portal_is_not_delivered(self) -> None:
        result = _run(Scenario(telegram_body="<html>portal</html>"))
        self.assertEqual(result.status, 1)
        self.assertEqual(len(result.telegram), 3)
        self.assertIn(
            "ERROR: Telegram alert failed (HTTP 200, no Telegram answer, after 3 attempts)",
            result.stderr,
        )

    def test_http_200_false_with_ok_description_is_not_delivered(self) -> None:
        result = _run(Scenario(telegram_body='{"ok":false,"description":"ok"}'))
        self.assertEqual(result.status, 1)
        self.assertEqual(len(result.telegram), 3)
        self.assertIn(
            "ERROR: Telegram alert failed (HTTP 200, ok, after 3 attempts)",
            result.stderr,
        )

    def test_telegram_refusal_reason_is_reported(self) -> None:
        result = _run(
            Scenario(
                telegram_status="400",
                telegram_body='{"ok":false,"description":"Bad Request: chat not found"}',
            )
        )
        self.assertEqual(result.status, 1)
        self.assertIn(
            "(HTTP 400, Bad Request: chat not found, after 3 attempts)", result.stderr
        )

    def test_recovery_with_lost_alert_still_fails(self) -> None:
        result = _run(
            Scenario(present=(WD500,), units={DOCKER: "failed"}, telegram_status="000")
        )
        self.assertEqual(result.start_calls, [DOCKER])
        self.assertEqual(result.status, 1)

    def test_missing_alert_credentials_are_reported(self) -> None:
        result = _run(Scenario(alert_env="OTHER=1\n"))
        self.assertEqual(result.status, 1)
        self.assertEqual(result.telegram, [])
        self.assertIn(
            "ERROR: cannot alert: BOT_TOKEN or BOT_ADMIN_ID missing", result.stderr
        )

    def test_test_alert_sends_once_without_touching_units(self) -> None:
        result = _run(Scenario(args=("--test-alert",)))
        self.assertEqual(result.status, 0)
        self.assertEqual(result.calls, [])
        self.assertEqual(len(result.telegram), 1)
        self.assertIn("alert path test", result.telegram[0])

    def test_test_alert_delivery_failure_fails(self) -> None:
        result = _run(Scenario(args=("--test-alert",), telegram_status="500"))
        self.assertEqual(result.status, 1)

    def _assert_bad_arguments(self, args: tuple[str, ...]) -> None:
        result = _run(Scenario(args=args, present=(WD500,)))
        self.assertEqual(result.status, 2)
        self.assertIn("usage:", result.stderr)
        self.assertEqual(result.calls, [])
        self.assertEqual(result.telegram, [])

    def test_unknown_argument_is_rejected(self) -> None:
        self._assert_bad_arguments(("--bogus",))

    def test_dry_run_and_test_alert_are_rejected(self) -> None:
        self._assert_bad_arguments(("--dry-run", "--test-alert"))

    def test_test_alert_and_dry_run_are_rejected(self) -> None:
        self._assert_bad_arguments(("--test-alert", "--dry-run"))

    def _assert_blocked_start_is_bounded(self, *, queued: bool) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={DOCKER: "inactive", HA_COMPOSE: "failed"},
                blocking=(DOCKER,),
                queued=(DOCKER,) if queued else (),
                start_timeout_sec="1",
                start_budget_sec="8",
                restart_wait_sec="1" if queued else "30",
                poll_sec=1,
                process_timeout=8,
            )
        )
        self.assertEqual(result.status, 1)
        if queued:
            # A start of the chain's own, still in flight, is joined by WAITING -
            # bounded by the Restart= wait, not the client timeout.
            self.assertEqual(result.start_calls, [HA_COMPOSE])
            self.assertIn(
                f"{DOCKER} (wd500) is still inactive after the chain's own start and"
                " the 1s wait",
                result.stderr,
            )
            self.assertIn(
                f"would not start after the disk appeared: {DOCKER}",
                result.telegram[0],
            )
        else:
            self.assertEqual(result.start_calls, [DOCKER, HA_COMPOSE])
            self.assertIn("docker.service start timed out after 1s", result.stderr)
            self.assertIn(
                f"service jobs were left untouched and may still be running: {DOCKER}",
                result.telegram[0],
            )
            self.assertIn(f"started them: {HA_COMPOSE}", result.telegram[0])
            self.assertNotIn("would not start", result.telegram[0])
        self.assertTrue(
            all(
                call.split()[0]
                in {"is-system-running", "is-active", "list-jobs", "start"}
                for call in result.calls
            )
        )
        self.assertIn("complete exit=1", result.private_logs[0].content)

    def test_blocked_new_start_is_bounded_and_other_units_continue(self) -> None:
        self._assert_blocked_start_is_bounded(queued=False)

    def test_in_flight_queued_start_is_bounded_and_other_units_continue(self) -> None:
        self._assert_blocked_start_is_bounded(queued=True)

    def test_client_and_helper_ignoring_term_are_bounded_and_logs_finish(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={DOCKER: "inactive"},
                blocking=(DOCKER,),
                ignoring_term=(DOCKER,),
                start_timeout_sec="1",
                start_budget_sec="3",
                process_timeout=10,
            )
        )
        self.assertEqual(result.status, 1)
        self.assertIn("docker.service start timed out after 1s", result.stderr)
        self.assertEqual(len(result.telegram), 1)
        self.assertLess(result.elapsed, 10)
        self.assertIn("complete exit=1", result.private_logs[0].content)

    def test_shared_start_budget_limits_later_waits_without_skipping_checks(
        self,
    ) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={DOCKER: "inactive", HA_COMPOSE: "failed"},
                blocking=(DOCKER,),
                start_timeout_sec="600",
                start_budget_sec="1",
                process_timeout=5,
            )
        )
        self.assertEqual(result.status, 1)
        self.assertEqual(result.start_calls, [DOCKER])
        self.assertIn(f"is-active {HA_COMPOSE}", result.calls)
        self.assertIn(
            f"shared start budget exhausted before {HA_COMPOSE}", result.stderr
        )
        self.assertIn(HA_COMPOSE, result.telegram[0])
        self.assertIn(DOCKER, result.telegram[0])
        self.assertIn(
            "start not requested because the shared budget was exhausted",
            result.telegram[0],
        )
        self.assertNotIn("would not start", result.telegram[0])

    def test_invalid_start_budgets_fail_before_service_or_alert_operations(
        self,
    ) -> None:
        for name in ("START_TIMEOUT_SEC", "START_BUDGET_SEC"):
            for value in ("0", "-1", "infinity", "86401", "999999999999999999999"):
                with self.subTest(name=name, value=value):
                    result = _run(
                        Scenario(
                            present=(WD500,),
                            units={DOCKER: "failed"},
                            start_timeout_sec=value
                            if name == "START_TIMEOUT_SEC"
                            else "600",
                            start_budget_sec=value
                            if name == "START_BUDGET_SEC"
                            else "900",
                        )
                    )
                    self.assertEqual(result.status, 2)
                    self.assertEqual(result.calls, [])
                    self.assertEqual(result.telegram, [])
                    self.assertIn(
                        f"{name} must be an integer from 1 to 86400", result.stderr
                    )

    # A stop of an auto-restarting unit leaves no job for a poll to see: a waited-on
    # unit found at rest down may be that stop, so no held start is released behind
    # it (a dependent's mount or Requires= dependency would undo the stop).
    def test_held_start_is_not_released_behind_a_joined_unit_resting_down(self) -> None:
        mount = "mnt-wd500.mount"
        for rest in ("inactive", "failed"):
            with self.subTest(rest=rest):
                result = _run(
                    Scenario(
                        present=(WD500,),
                        units={
                            mount: "activating",
                            CONTAINERD: "deactivating",
                            HA_COMPOSE: "inactive",
                        },
                        sleep_steps={
                            mount: (rest,),
                            CONTAINERD: ("deactivating", "active"),
                        },
                    )
                )
                self.assertEqual(result.start_calls, [])
                self.assertEqual(result.status, 1)
                held = next(
                    line
                    for line in result.telegram[0].splitlines()
                    if "start held" in line
                )
                self.assertIn(HA_COMPOSE, held)

    def test_released_in_flight_unit_is_waited_on_not_started(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={CONTAINERD: "deactivating", DOCKER: "activating"},
                sleep_steps={
                    CONTAINERD: ("active",),
                    DOCKER: ("activating", "active"),
                },
            )
        )
        self.assertEqual(result.start_calls, [])
        self.assertEqual(result.telegram, [])
        self.assertEqual(result.status, 0)

    def test_management_action_ends_a_resting_hold_wait(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={CONTAINERD: "deactivating", DOCKER: "inactive"},
                sleep_steps={
                    CONTAINERD: ("failed",),
                    DOCKER: ("inactive", "inactive stop"),
                },
                restart_wait_sec="60",
            )
        )
        self.assertEqual(result.sleeps, 3)
        self.assertEqual(result.start_calls, [])
        self.assertIn("deferred after a management action", result.telegram[0])
        self.assertIn(CONTAINERD, result.telegram[0])
        self.assertNotIn("start held", result.telegram[0])

    def test_timed_out_start_that_later_fails_does_not_hold_released_starts(
        self,
    ) -> None:
        mount = "mnt-wd500.mount"
        result = _run(
            Scenario(
                present=(WD500,),
                units={
                    mount: "inactive",
                    CONTAINERD: "deactivating",
                    HA_COMPOSE: "inactive",
                },
                blocking=(mount,),
                sleep_steps={mount: ("failed",), CONTAINERD: ("active",)},
                start_timeout_sec="1",
                start_budget_sec="30",
            )
        )
        self.assertEqual(result.start_calls, [mount, HA_COMPOSE])
        self.assertIn("start wait timed out", result.telegram[0])
        self.assertNotIn("start held", result.telegram[0])

    def test_round_cap_during_a_resume_does_not_report_processed_starts(self) -> None:
        mount = "mnt-wd500.mount"
        result = _run(
            Scenario(
                present=(WD500,),
                units={
                    CONTAINERD: "deactivating",
                    DOCKER: "inactive",
                    HA_COMPOSE: "inactive",
                },
                failing=(DOCKER,),
                sleep_steps={CONTAINERD: ("active",), mount: ("inactive", "active")},
                went_down_on_read={DOCKER: (mount, 4)},
                watched_hold_rounds="1",
            )
        )
        self.assertEqual(result.start_calls, [DOCKER])
        self.assertIn("watched hold rounds exhausted", result.stderr)
        held = next(
            line for line in result.telegram[0].splitlines() if "start held" in line
        )
        self.assertIn(HA_COMPOSE, held)
        self.assertNotIn(DOCKER, held)

    def test_watched_unit_with_unreadable_state_and_a_start_job_is_waited_for(
        self,
    ) -> None:
        mount = "mnt-wd500.mount"
        result = _run(
            Scenario(
                present=(WD500,),
                units={CONTAINERD: "deactivating", HA_COMPOSE: "inactive"},
                sleep_steps={
                    mount: ("unreadable job", "unreadable job", "active"),
                    CONTAINERD: ("active",),
                },
            )
        )
        self.assertNotIn("unbound variable", result.stderr)
        self.assertEqual(result.start_calls, [HA_COMPOSE])
        self.assertEqual(result.status, 0)

    def test_helper_ignoring_term_outlives_client_but_not_deadline(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={DOCKER: "inactive"},
                blocking=(DOCKER,),
                helper_only_ignores_term=(DOCKER,),
                start_timeout_sec="1",
                start_budget_sec="3",
                process_timeout=5,
            )
        )
        self.assertEqual(result.status, 1)
        self.assertEqual(result.start_calls, [DOCKER])
        self.assertIn("docker.service start timed out after 1s", result.stderr)
        self.assertLess(result.elapsed, 5)
        self.assertEqual(len(result.telegram), 1)
        self.assertIn("complete exit=1", result.private_logs[0].content)

    def test_pending_non_start_job_and_stopping_state_are_left_alone(self) -> None:
        # Only the stop family defers. A queued `restart` job is joined, not
        # deferred; a bare `deactivating` (no job at all) is the ambiguous reading
        # the hold tests cover - with a stop job queued it is a management action.
        for state, job in (("inactive", "stop"), ("deactivating", "stop")):
            with self.subTest(state=state, job=job):
                result = _run(
                    Scenario(
                        present=(WD500,),
                        units={DOCKER: state},
                        job_types={DOCKER: job},
                    )
                )
                self.assertEqual(result.status, 1)
                self.assertEqual(result.start_calls, [])
                self.assertEqual(result.remaining_jobs, {DOCKER: job})
                self.assertIn("deferred", result.telegram[0])

    # A unit `deactivating` with no job at the first check is ambiguous: its own
    # cleanup or a stop whose job vanished between the reads. Never start on it -
    # it joins the Restart= wait, and starting a later dependent (a Requires= would
    # pull the possibly-just-stopped unit back up) is held for the rest of the run.
    def test_bare_deactivating_at_first_check_joins_wait_and_holds_starts(
        self,
    ) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={CONTAINERD: "deactivating", DOCKER: "inactive"},
            )
        )
        self.assertEqual(result.start_calls, [])
        # The bare `deactivating` is waited out (RESTART_WAIT_SEC=20, POLL_SEC=5).
        self.assertEqual(result.sleeps, 4)
        self.assertEqual(result.status, 1)
        self.assertIn("its own cleanup or a completed stop", result.stderr)
        # The ambiguous unit's reading stayed unresolved: it is reported as held,
        # never as a start that could not come up, and the later unit is held and
        # reported the same way.
        self.assertIn(f"{CONTAINERD} (wd500) is still deactivating", result.stderr)
        self.assertIn("reading stayed unresolved", result.stderr)
        self.assertNotIn("could not start", result.stderr)
        self.assertIn(CONTAINERD, result.telegram[0])
        self.assertIn(DOCKER, result.telegram[0])
        # Held starts get their own honest section, not the "a stop was observed" one.
        self.assertIn("start held", result.telegram[0])
        self.assertNotIn("was observed", result.telegram[0])
        self.assertNotIn("started them", result.telegram[0])

    # A held unit that comes back by itself resolves the ambiguity: the starts held
    # on it go through in the same run.
    def test_held_unit_coming_back_resumes_the_held_starts(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={CONTAINERD: "deactivating", DOCKER: "inactive"},
                # Sleep 1 still cleaning up, sleep 2 auto-restarting, sleep 3 up.
                sleep_steps={CONTAINERD: ("deactivating", "activating", "active")},
            )
        )
        self.assertEqual(result.status, 0)
        self.assertIn("start hold on containerd.service lifted", result.stdout)
        self.assertEqual(result.sleeps, 3)
        self.assertEqual(result.start_calls, [DOCKER])
        self.assertIn("started them: docker.service", result.telegram[0])
        self.assertNotIn("deferred", result.telegram[0])

    # A failed start that leaves the unit a bare `deactivating` holds later starts
    # too (the old `error-deactivating-no-job` successor): the unit is waited out,
    # and the dependent starts only once the ambiguity resolves.
    def test_failed_start_bare_deactivating_holds_then_resumes_dependent(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={DOCKER: "inactive", HA_COMPOSE: "inactive"},
                restarting={DOCKER: ("deactivating", "activating", "active")},
            )
        )
        # No dependent start before the hold lifted.
        self.assertIn(
            "is deactivating with no job after its start: waiting it out, holding starts",
            result.stderr,
        )
        self.assertEqual(result.status, 0)
        # Sleep 2 lifts the hold; resume starts ha-compose in the same run. Both
        # are reported once, in the single started-them alert.
        self.assertEqual(result.start_calls, [DOCKER, HA_COMPOSE])
        self.assertIn(f"started them: {DOCKER} {HA_COMPOSE}", result.telegram[0])
        self.assertNotIn("deferred", result.telegram[0])

    # End-of-run safety sweep: a unit the hold polling saw come up, with the hold
    # never lifting afterwards, must not vanish from the report if it fell again.
    def test_unit_seen_up_during_hold_that_falls_while_hold_never_lifts(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={CONTAINERD: "deactivating", DOCKER: "inactive"},
                # containerd: cleanup, settles `inactive` at sleep 2 (the hold
                # never lifts); docker (parked behind it) the chain brings up at
                # sleep 1, and a stop with no observable job takes it down at
                # sleep 2 - the watched sweep is the only path that can see it.
                sleep_steps={
                    CONTAINERD: ("deactivating", "inactive"),
                    DOCKER: ("active", "inactive"),
                },
            )
        )
        self.assertEqual(result.start_calls, [])
        self.assertIn("went down after this run saw it up", result.stderr)
        self.assertIn(DOCKER, result.telegram[0])
        self.assertIn(CONTAINERD, result.telegram[0])
        # It went down on its own, not under a hold: the honest section, never
        # the hold's claim.
        self.assertIn("went down again after this run saw them up", result.telegram[0])
        self.assertNotIn("start held — docker", result.telegram[0])
        self.assertEqual(result.status, 1)

    # The fail-mode refusal ("Transaction ... is destructive"): the stop's job is
    # still queued when the start arrives, and the client's own words say the
    # request was refused - a management action, deferred and the barrier latched
    # (the dependent is deferred by it, never started). The sibling case where the
    # stop's job has already left the queue and only the words remain ("Job ...
    # canceled.") is test_canceled_job_wording_defers_and_latches_barrier.
    def test_destructive_refusal_defers_later_units_through_the_barrier(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={DOCKER: "inactive", HA_COMPOSE: "inactive"},
                racing_stops=(DOCKER,),
            )
        )
        self.assertEqual(result.status, 1)
        # One request for docker, none for ha-compose: the barrier latches on the
        # canceled start, and the dependent is deferred, not started.
        self.assertEqual(result.start_calls, [DOCKER])
        self.assertIn("start blocked by an arriving stop", result.stderr)
        self.assertIn(DOCKER, result.telegram[0])
        self.assertIn(HA_COMPOSE, result.telegram[0])
        self.assertIn("deferred", result.telegram[0])

    # The other half of systemd's stop wording: the request reached a job and the
    # stop canceled it ("Job ... canceled.") after the stop's own job had already
    # left the queue - only the client's words still say it was a stop, not a
    # failed service job.
    def test_canceled_job_wording_defers_and_latches_barrier(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={DOCKER: "inactive", HA_COMPOSE: "inactive"},
                cancel_starts=(DOCKER,),
            )
        )
        self.assertEqual(result.status, 1)
        self.assertEqual(result.start_calls, [DOCKER])
        self.assertIn("start blocked by an arriving stop", result.stderr)
        self.assertIn("recovery deferred after a management action", result.telegram[0])
        self.assertIn(DOCKER, result.telegram[0])
        self.assertIn(HA_COMPOSE, result.telegram[0])

    # `deactivating` explained by a queued restart job is not ambiguous: the unit is
    # joined, never held - the chain's later units are started, not deferred.
    def test_deactivating_with_restart_job_is_joined_not_held(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={DOCKER: "deactivating", HA_COMPOSE: "inactive"},
                job_types={DOCKER: "restart"},
                # The propagated restart job brings docker up on poll 1.
                sleep_steps={DOCKER: ("active",)},
            )
        )
        self.assertEqual(result.status, 0)
        # docker was joined by waiting (no second start); the missed dependent got
        # the run's start.
        self.assertEqual(result.start_calls, [HA_COMPOSE])
        self.assertNotIn("holding starts", result.stderr)
        # The joined restart is not reported as started; the missed dependent is.
        self.assertIn("started them: ha-compose.service", result.telegram[0])
        self.assertNotIn(DOCKER, result.telegram[0])

    # P2 (#18): a holder that rests `inactive` during the wait keeps its record
    # (and its hold) until the wait's bound - a `Restart=on-failure` unit rests
    # inactive while it waits out `RestartSec`. When it comes back on a later
    # poll, its hold lifts and the starts parked behind it are released, not
    # stranded behind a holder that recovered.
    def test_settled_holder_that_comes_back_later_lifts_its_hold(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={
                    CONTAINERD: "deactivating",  # holder 1
                    DOCKER: "deactivating",  # holder 2
                    HA_COMPOSE: "inactive",  # parked behind both
                },
                # Both holders rest inactive on poll 1 (their cleanup finished,
                # RestartSec pending) and come back on poll 2.
                sleep_steps={
                    CONTAINERD: ("inactive", "active"),
                    DOCKER: ("inactive", "active"),
                },
            )
        )
        # The parked start went through once both holds resolved (the lift lines
        # are info-level, recorded in the private run log).
        self.assertEqual(result.start_calls, [HA_COMPOSE])
        log = result.private_logs[0].content
        self.assertIn("start hold on containerd.service lifted", log)
        self.assertIn("start hold on docker.service lifted", log)
        self.assertIn(f"started them: {HA_COMPOSE}", result.telegram[0])
        self.assertNotIn("start held", result.telegram[0])
        self.assertEqual(result.status, 0)

    # P1 (#18): a join is a pure wait. A unit whose sampled reading said "start
    # already in flight" may have been stopped by the time the run acts on it -
    # a stop completing inside that window leaves `inactive` with no job, and
    # `start --job-mode=fail` would then have no conflicting job left to refuse.
    # The run must never have issued a start for the joined unit at all.
    def test_joined_unit_whose_restart_becomes_a_completed_stop_is_never_started(
        self,
    ) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={DOCKER: "inactive"},
                job_types={DOCKER: "restart"},
                # The operator's stop completes at poll 1: the sampled restart job
                # is stale and the unit rests inactive with no job.
                sleep_stops={DOCKER: 1},
            )
        )
        # No start of this run - then or later: the wait judges the new reading.
        self.assertEqual(result.start_calls, [])
        self.assertEqual(result.status, 1)
        self.assertIn("rests inactive after the chain's own start", result.stderr)
        self.assertIn(DOCKER, result.telegram[0])

    # P1 (#18): the watched re-check runs again before EVERY released start, not
    # once before the release loop. The first released start blocks for seconds
    # (its own dependency's retry); an invisible operator stop completing during
    # it must stop the next release - that start's Requires= dependent would pull
    # the just-stopped unit back up.
    def test_resume_rechecks_watched_units_before_each_released_start(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={
                    CONTAINERD: "deactivating",  # the holder
                    DOCKER: "inactive",  # first parked start (blocks 2 s)
                    HA_COMPOSE: "inactive",  # must stay parked
                    SWAP: "active",  # watched; stopped behind the blocked start
                },
                # containerd settles at poll 1; the resume runs on pass 2.
                sleep_steps={CONTAINERD: ("active",)},
                start_delays={DOCKER: 2},
                # swap (watched, up) is read by every re-check; the completed stop
                # lands on the re-check before ha-compose's start, inside the window
                # docker's blocked client opened.
                went_down_on_read={SWAP: (SWAP, 3)},
            )
        )
        # docker (the start that was already released) ran; ha-compose never did.
        self.assertEqual(result.start_calls, [DOCKER])
        self.assertIn("went down since the check", result.stderr)
        self.assertIn("started them: docker.service", result.telegram[0])
        self.assertNotIn(
            "started them: docker.service ha-compose.service", result.telegram[0]
        )
        self.assertIn("start held", result.telegram[0])
        self.assertEqual(result.status, 1)

    # A unit held by an earlier hold, seen as a bare `deactivating` when the hold
    # lifts, is never started: it joins the wait and the rest stay held.
    def test_resume_never_starts_a_bare_deactivating_unit(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={CONTAINERD: "deactivating", DOCKER: "inactive"},
                # containerd comes back at sleep 2; docker itself now reads as a
                # bare deactivating at the resume check.
                sleep_steps={
                    CONTAINERD: ("deactivating", "active"),
                    DOCKER: ("deactivating", "deactivating", "inactive"),
                },
            )
        )
        # Nothing was ever started for docker; both land in the "start held"
        # section, never the "a stop was observed" one.
        self.assertEqual(result.start_calls, [])
        self.assertEqual(result.status, 1)
        self.assertIn("docker.service is deactivating with no job", result.stderr)
        self.assertIn("later starts stay held", result.stderr)
        self.assertIn(DOCKER, result.telegram[0])
        self.assertIn("start held", result.telegram[0])
        self.assertNotIn("started them", result.telegram[0])

    # A chain-missed unit whose start failed and that was swept into `deferred` by
    # a management barrier is reported as STARTED when it is up at the end of the
    # run - this run's request was the recovery the chain missed.
    def test_barrier_deferred_missed_unit_up_at_end_is_reported_started(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={CONTAINERD: "activating", DOCKER: "inactive"},
                # containerd is joined (its own start in flight); docker's start of
                # this run fails mid-restart and joins the wait. On the first poll
                # containerd takes a stop job (the barrier latches there), which
                # sweeps docker - still activating - into `deferred`. Between that
                # pass and the end-of-run report docker's Restart= brings it up.
                sleep_steps={CONTAINERD: ("activating", "activating stop")},
                restarting={DOCKER: ("activating",)},
                # Docker's queue is read four times before the truth pass has
                # reason to believe it (first check, post-start read, and the two
                # wait polls before and at its deferral under the barrier): it comes
                # back only for the fifth, the truth-pass read after its deferral.
                revive_on_read={DOCKER: (DOCKER, 6)},
            )
        )
        self.assertEqual(result.start_calls, [DOCKER])
        # Docker was never judged up by the wait; the truth pass must credit this
        # run with the missed start of a unit that is up at the end.
        self.assertIn(
            "the disk's unit chain missed it; it came up after this run's start request",
            result.stderr,
        )
        self.assertIn(DOCKER, result.telegram[0])
        # containerd stays reported: it really is under a stop job.
        self.assertIn(CONTAINERD, result.telegram[0])
        self.assertNotIn("would not start", result.telegram[0])
        self.assertEqual(result.status, 1)

    # A unit that was up at the check and an operator stops while a hold is waited
    # out: the resume re-inspects it, takes its own hold, and the held dependent is
    # never started (its Requires= would undo the completed stop).
    def test_resume_reinspects_units_that_went_down_during_the_hold(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={
                    CONTAINERD: "deactivating",
                    DOCKER: "active",
                    HA_COMPOSE: "inactive",
                },
                # containerd comes back at sleep 2; docker gets stopped (invisible,
                # no job seen) while the hold is waited out, before ha-compose
                # would be released.
                sleep_steps={CONTAINERD: ("deactivating", "active")},
                sleep_stops={DOCKER: 2},
            )
        )
        self.assertEqual(result.start_calls, [])
        self.assertEqual(result.status, 1)
        self.assertIn("docker.service went down since the check", result.stderr)
        self.assertIn("start held", result.telegram[0])
        self.assertNotIn("started them", result.telegram[0])

    # A chain-missed start the client refused (destructive transaction) is not a
    # recovery this run performed: even if the unit is up at the end, the run must
    # not credit itself with starting it.
    def test_refused_missed_start_gets_no_truth_pass_credit(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={DOCKER: "inactive", HA_COMPOSE: "inactive"},
                racing_stops=(DOCKER,),
                # The refused start defers docker; the operator's stop completes
                # and their own start brings docker back before the truth pass,
                # which inspects docker twice (first check, truth pass).
                revive_after_job_reads={DOCKER: (DOCKER, "active", 2)},
            )
        )
        self.assertEqual(result.start_calls, [DOCKER])
        self.assertNotIn(
            "came up after this run's start request",
            result.stderr,
        )
        # Docker is up at the end: dropped, not credited, not held.
        self.assertNotIn(DOCKER, result.telegram[0])
        self.assertNotIn("started them", result.telegram[0])

    # Settling `failed` is NOT proof of a crash: a stop that ran past
    # TimeoutStopSec (killed) or whose ExecStop failed also leaves the unit
    # `failed`. A held unit that settles `failed` stays held - the only reading
    # that lifts the hold is the unit coming back up by itself.
    def test_held_unit_settling_failed_stays_held(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={CONTAINERD: "deactivating", DOCKER: "inactive"},
                # containerd: cleanup, then settles `failed` at sleep 2.
                sleep_steps={CONTAINERD: ("deactivating", "failed")},
            )
        )
        self.assertEqual(result.start_calls, [])
        self.assertIn("settled to failed with no job", result.stderr)
        self.assertIn("start held", result.telegram[0])
        self.assertIn(CONTAINERD, result.telegram[0])
        self.assertIn(DOCKER, result.telegram[0])
        self.assertNotIn("started them", result.telegram[0])
        self.assertEqual(result.status, 1)

    # Two held units settling down (one `inactive`, one `failed`) both stay held:
    # neither at-rest reading disproves the stop, and the dependent behind them is
    # reported under the same hold, never started.
    def test_two_units_settling_down_both_hold(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={
                    CONTAINERD: "deactivating",
                    DOCKER: "deactivating",
                    HA_COMPOSE: "inactive",
                },
                sleep_steps={
                    CONTAINERD: ("deactivating", "inactive"),
                    DOCKER: ("deactivating", "failed"),
                },
            )
        )
        self.assertEqual(result.start_calls, [])
        self.assertIn("start held", result.telegram[0])
        self.assertIn(CONTAINERD, result.telegram[0])
        self.assertIn(DOCKER, result.telegram[0])
        self.assertIn(HA_COMPOSE, result.telegram[0])
        self.assertEqual(result.status, 1)

    # The resume re-check covers every unit the run passed as up, not just the
    # ones before the first that went down: units after it keep their re-check in
    # the next round, so a later stop cannot slip through and be undone.
    def test_resume_recheck_keeps_units_after_the_first_down_unit(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={
                    CONTAINERD: "deactivating",
                    DOCKER: "active",
                    HA_COMPOSE: "inactive",
                    SWAP: "active",
                },
                # containerd comes back at sleep 2; an invisible stop takes docker
                # down at sleep 2 (the resume takes its hold and returns) and swap
                # - which sits after docker in the watch list - at sleep 3; docker
                # comes back at sleep 3, so the second resume round must still
                # re-check swap before releasing ha-compose.
                sleep_steps={
                    CONTAINERD: ("deactivating", "active"),
                    DOCKER: ("deactivating", "inactive", "active"),
                },
                sleep_stops={SWAP: 3},
            )
        )
        self.assertEqual(result.start_calls, [])
        self.assertIn("docker.service went down since the check", result.stderr)
        self.assertIn(f"{SWAP} went down since the check", result.stderr)
        self.assertIn("start held", result.telegram[0])
        self.assertIn(SWAP, result.telegram[0])
        self.assertNotIn("started them", result.telegram[0])
        self.assertEqual(result.status, 1)

    # A unit that was UP at the check and ends `failed` during a hold is the same
    # ambiguity: a stop that times out or fails in ExecStop leaves `failed` too,
    # so the resume holds on it instead of treating it as a crash and releasing.
    def test_resume_recheck_holds_on_watched_unit_found_failed(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={
                    CONTAINERD: "deactivating",
                    DOCKER: "active",
                    HA_COMPOSE: "inactive",
                },
                # containerd comes back at sleep 2; at the same poll docker is
                # found `failed` (the way a timed-out stop leaves it).
                sleep_steps={
                    CONTAINERD: ("deactivating", "active"),
                    DOCKER: ("active", "failed"),
                },
            )
        )
        self.assertEqual(result.start_calls, [])
        self.assertIn(
            "docker.service went down since the check (failed)", result.stderr
        )
        self.assertIn("start held", result.telegram[0])
        self.assertIn(HA_COMPOSE, result.telegram[0])
        self.assertNotIn("started them", result.telegram[0])
        self.assertEqual(result.status, 1)

    # A unit this run itself started counts as seen-up: an invisible stop on it
    # during a hold is caught by the resume re-check, so the released dependent
    # cannot pull it back up through its Requires=.
    def test_resume_recheck_covers_units_this_run_started(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={
                    MOUNT: "inactive",
                    CONTAINERD: "deactivating",
                    DOCKER: "inactive",
                    HA_COMPOSE: "inactive",
                },
                # The run starts the mount (before the chain reaches containerd),
                # holds on containerd's bare `deactivating` (cleanup at sleep 1,
                # back up at sleep 2), and holds docker and ha-compose behind it.
                # An invisible stop takes the mount down at sleep 2, exactly while
                # the hold is waited out.
                sleep_stops={MOUNT: 2},
                sleep_steps={CONTAINERD: ("deactivating", "active")},
            )
        )
        # The mount was started first; the resume must re-read it, find it down
        # and hold the rest instead of starting docker behind it. The mount's own
        # start stays credited (the run really did bring it up at the time).
        self.assertEqual(result.start_calls, [MOUNT])
        self.assertIn(f"{MOUNT} went down since the check", result.stderr)
        self.assertIn("start held", result.telegram[0])
        self.assertIn(DOCKER, result.telegram[0])
        self.assertIn(HA_COMPOSE, result.telegram[0])
        self.assertIn(f"started them: {MOUNT}", result.telegram[0])
        self.assertNotIn(f"started them: {MOUNT} {DOCKER}", result.telegram[0])
        self.assertEqual(result.status, 1)

    # Without the stderr temp file (mktemp fails), a condition-skipped start -
    # exit 0, unit left inactive - is NOT a stop: the client's words never said
    # "canceled"/"destructive" for a success anyway. It stays a failed start;
    # the run-wide management barrier must not latch.
    def test_skipped_start_without_stderr_capture_is_failed_not_deferred(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={SWAP: "inactive", DOCKER: "inactive"},
                skipped=(SWAP,),
                log_creation_fails=True,
            )
        )
        # docker comes first in the chain, swap last: both really get started.
        self.assertEqual(result.start_calls, [DOCKER, SWAP])
        self.assertIn("would not start after the disk appeared", result.telegram[0])
        self.assertNotIn("management action", result.telegram[0])
        self.assertEqual(result.status, 1)

    # The other half of the blind path: without the stderr capture, a start that
    # exited non-zero and left the unit `inactive` with no job is what a stop
    # canceling the request also leaves - it is judged as a management action and
    # deferred, never as a confirmed failed start.
    def test_canceled_start_without_stderr_capture_is_blind_deferred(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={SWAP: "inactive", DOCKER: "inactive"},
                cancel_starts=(SWAP,),
                log_creation_fails=True,
            )
        )
        self.assertEqual(result.start_calls, [DOCKER, SWAP])
        self.assertIn(
            "the client's words were unreadable: judged as an arriving stop",
            result.stderr,
        )
        # Judged a management action, so it lands in the deferral section, never
        # as a confirmed failed start.
        self.assertIn("recovery deferred", result.telegram[0])
        self.assertIn(SWAP, result.telegram[0])
        self.assertNotIn("could not start", result.stderr)
        self.assertEqual(result.status, 1)

    # A unit that was up at the check and reads `activating` when the hold lifts
    # (its own `Restart=` brought it back mid-cleanup) is recovery already
    # underway, never a completed stop's residue: the resume re-check keeps it on
    # the watched list unjudged - no hold round, no "went down" claim, and the
    # held start proceeds.
    def test_resume_recheck_leaves_in_flight_start_unjudged(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={
                    CONTAINERD: "deactivating",
                    DOCKER: "inactive",
                    HA_COMPOSE: "active",  # up at the check: watched, not started
                },
                # containerd settles its cleanup at sleep 2 - the hold lifts and
                # the re-check runs there. ha-compose is mid-auto-restart exactly
                # then (`activating`), and comes back at sleep 3.
                sleep_steps={
                    CONTAINERD: ("deactivating", "active"),
                    HA_COMPOSE: ("active", "activating", "active"),
                },
            )
        )
        # The branch under test: without it this unit would be judged a possible
        # completed stop and would open a hold round instead.
        self.assertNotIn("went down since the check", result.stderr)
        # The held start was released and really ran; the watched unit was up at
        # the end and earned no report.
        self.assertEqual(result.start_calls, [DOCKER])
        self.assertNotIn(HA_COMPOSE, result.telegram[0])
        self.assertEqual(result.status, 0)

    # A unit parked in hold_wait that comes up during the hold (the chain's own
    # jobs) and is then stopped by the operator: the per-pass hold polling must
    # see it come up, so the resume re-check catches its going down and holds -
    # releasing it as "the chain missed it" would undo the completed stop.
    def test_held_unit_up_then_stopped_during_hold_is_held_not_started(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={
                    CONTAINERD: "deactivating",
                    DOCKER: "inactive",
                    HA_COMPOSE: "inactive",
                },
                # containerd: cleanup for two polls, comes back at sleep 3.
                # ha-compose: the chain brings it up at sleep 1; the operator
                # stops it (invisible, no job seen) at sleep 2.
                sleep_steps={
                    CONTAINERD: ("deactivating", "deactivating", "active"),
                    HA_COMPOSE: ("active",),
                },
                sleep_stops={HA_COMPOSE: 2},
            )
        )
        self.assertEqual(result.start_calls, [])
        self.assertIn("went down since the check", result.stderr)
        self.assertIn("start held", result.telegram[0])
        self.assertIn(HA_COMPOSE, result.telegram[0])
        self.assertNotIn("started them", result.telegram[0])
        self.assertEqual(result.status, 1)

    # Out-of-phase watched units cannot open wait rounds without limit: past
    # WATCHED_HOLD_ROUNDS the run reports the new ambiguity and the still-held
    # starts as held instead of waiting another full window for the alert.
    def test_watched_hold_rounds_are_capped(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={
                    CONTAINERD: "deactivating",
                    MOUNT: "active",
                    HOME_MOUNT: "active",
                    HA_COMPOSE: "inactive",
                },
                # containerd comes back at sleep 2 (first resume). MOUNT is down
                # at sleep 2 (opens the one allowed round) and back at sleep 3;
                # HOME_MOUNT goes down at sleep 3, when the second resume
                # re-checks - past the cap now.
                sleep_steps={
                    CONTAINERD: ("deactivating", "active"),
                    MOUNT: ("active", "deactivating", "active"),
                    HOME_MOUNT: ("active", "active", "deactivating"),
                },
                watched_hold_rounds="1",
            )
        )
        self.assertEqual(result.start_calls, [])
        self.assertIn("watched hold rounds exhausted", result.stderr)
        self.assertIn("start held", result.telegram[0])
        self.assertIn(HOME_MOUNT, result.telegram[0])
        self.assertIn(HA_COMPOSE, result.telegram[0])
        self.assertEqual(result.status, 1)

    # A unit credited as started, then deferred by a stop job seen at the resume
    # re-check, then up again at the truth pass: it must appear once in the
    # alert, not twice in "started them".
    def test_started_then_deferred_then_up_is_reported_started_once(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={
                    DOCKER: "inactive",
                    HA_COMPOSE: "deactivating",
                    # Parked behind the held ha-compose, so the resume round
                    # really runs (a resume only happens while starts are held).
                    SWAP: "inactive",
                },
                # The start succeeds, then a stop job gets queued on docker at
                # sleep 2, just before the resume re-check reads it (the stop is
                # observed, docker is deferred, the barrier sweeps swap too). The
                # stop completes before the truth pass: its 4th list-jobs read
                # (check, post-start, re-check, truth pass) finds docker up.
                sleep_stop_jobs={DOCKER: 2},
                revive_after_job_reads={DOCKER: (DOCKER, "active", 4)},
                # ha-compose's bare deactivating lifts at sleep 2, which is when
                # the resume re-check runs.
                sleep_steps={HA_COMPOSE: ("deactivating", "active")},
            )
        )
        self.assertEqual(result.start_calls, [DOCKER])
        self.assertIn("recovery deferred: job=stop", result.stderr)
        # The dedup branch, pinned: credited once, not re-credited in the truth
        # pass (an info line, so it lives in the run log, not on stderr).
        self.assertIn("already reported as started", result.private_logs[0].content)
        self.assertNotIn("came up after this run's start request", result.stderr)
        self.assertEqual(result.telegram[0].count(DOCKER), 1)
        self.assertIn(f"started them: {DOCKER}", result.telegram[0])
        self.assertEqual(result.remaining_jobs, {})
        self.assertEqual(result.status, 1)

    # A start whose job ran and succeeded keeps its truth-pass credit even when a
    # stop job is observed right after it: the unit's up-at-the-end state still
    # carries this run's request. (Only a request canceled or refused before it
    # became a job loses the credit - see the canceled/refused tests.)
    def test_success_then_observed_stop_keeps_truth_pass_credit(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={DOCKER: "inactive"},
                # After the successful start, a stop job is queued (observed by
                # the post-start inspection); it completes before the truth pass,
                # which reads docker's queue once and finds it up again.
                after_start_jobs={DOCKER: "stop"},
                # The stop completes between inspections: the third list-jobs
                # read of docker (the first check and the post-start inspection
                # consume two; the truth pass makes the third) finds the unit up
                # with the job gone.
                revive_after_job_reads={DOCKER: (DOCKER, "active", 3)},
            )
        )
        self.assertEqual(result.start_calls, [DOCKER])
        self.assertIn("recovery deferred: job=stop", result.stderr)
        self.assertIn(
            "came up after this run's start request",
            result.stderr,
        )
        self.assertIn(f"started them: {DOCKER}", result.telegram[0])
        self.assertNotIn("deferred after a management action", result.telegram[0])
        self.assertEqual(result.status, 0)

    # A hold created by a failed start (the bare `deactivating` it left) judges the
    # at-rest `failed` like any other: the unit is reported as a failed start (the
    # request was this run's), but the hold does not lift - `failed` does not
    # disprove a timed-out stop - so the dependent behind it stays held.
    def test_failed_start_holding_unit_settling_failed_keeps_hold(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={DOCKER: "inactive", HA_COMPOSE: "inactive"},
                restarting={DOCKER: ("deactivating", "failed")},
            )
        )
        self.assertIn("could not start docker.service", result.stderr)
        self.assertEqual(result.start_calls, [DOCKER])
        self.assertIn("start held", result.telegram[0])
        self.assertIn(HA_COMPOSE, result.telegram[0])
        self.assertNotIn("started them", result.telegram[0])
        self.assertEqual(result.status, 1)

    def test_stop_queued_after_inspection_is_not_replaced(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={DOCKER: "inactive"},
                racing_stops=(DOCKER,),
            )
        )
        self.assertEqual(result.status, 1)
        self.assertEqual(result.start_calls, [DOCKER])
        self.assertEqual(result.remaining_jobs, {DOCKER: "stop"})
        self.assertIn(f"start {DOCKER} --job-mode=fail", result.calls)

    def test_invalid_recovery_timing_fails_and_zero_disk_wait_remains_valid(
        self,
    ) -> None:
        for name, values, minimum in (
            ("POLL_SEC", (0, -1, 86401), 1),
            ("SETTLE_SEC", (0, -1, 86401), 1),
            ("RESTART_WAIT_SEC", (0, -1, 86401), 1),
            ("WAIT_SEC", (-1, 86401), 0),
        ):
            for value in values:
                with self.subTest(name=name, value=value):
                    result = _run(
                        Scenario(
                            poll_sec=value if name == "POLL_SEC" else 5,
                            settle_sec=value if name == "SETTLE_SEC" else 600,
                            wait_sec=value if name == "WAIT_SEC" else 20,
                            restart_wait_sec=(
                                str(value) if name == "RESTART_WAIT_SEC" else "20"
                            ),
                            process_timeout=2,
                        )
                    )
                    self.assertEqual(result.status, 2)
                    self.assertEqual(result.calls, [])
                    self.assertEqual(result.telegram, [])
                    self.assertEqual(result.sleeps, 0)
                    self.assertIn(
                        f"{name} must be an integer from {minimum} to 86400",
                        result.stderr,
                    )
        for value in ("0", "-1", "10000"):
            with self.subTest(name="WATCHED_HOLD_ROUNDS", value=value):
                result = _run(Scenario(watched_hold_rounds=value, process_timeout=2))
                self.assertEqual(result.status, 2)
                self.assertEqual(result.calls, [])
                self.assertIn(
                    "WATCHED_HOLD_ROUNDS must be an integer from 1 to 9999",
                    result.stderr,
                )
        immediate = _run(Scenario(wait_sec=0))
        self.assertEqual(immediate.status, 1)
        self.assertEqual(immediate.sleeps, 0)
        self.assertIn("waited 0s", immediate.telegram[0])

    def test_later_start_wait_uses_remaining_shared_budget(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={DOCKER: "inactive", HA_COMPOSE: "inactive"},
                start_delays={DOCKER: 2},
                blocking=(HA_COMPOSE,),
                start_timeout_sec="3",
                start_budget_sec="4",
                process_timeout=7,
            )
        )
        self.assertEqual(result.status, 1)
        self.assertEqual(result.start_calls, [DOCKER, HA_COMPOSE])
        self.assertRegex(
            result.stderr, r"ha-compose[.]service start timed out after [12]s"
        )
        self.assertLess(result.elapsed, 6)

    def test_completed_observed_stop_does_not_restart_through_dependent(self) -> None:
        base = Scenario(
            present=(WD500,),
            units={DOCKER: "inactive", HA_COMPOSE: "inactive"},
            completed_stop_before_dependent=True,
        )
        cases = (
            (
                "deactivating",
                replace(
                    base,
                    units={DOCKER: "deactivating", HA_COMPOSE: "inactive"},
                    job_types={DOCKER: "stop"},
                ),
                [],
            ),
            (
                "active",
                replace(
                    base,
                    units={DOCKER: "active", HA_COMPOSE: "inactive"},
                    job_types={DOCKER: "stop"},
                ),
                [],
            ),
            ("racing", replace(base, racing_stops=(DOCKER,)), [DOCKER]),
            (
                "post-start-deactivating",
                replace(
                    base,
                    after_start_states={DOCKER: "deactivating"},
                    after_start_jobs={DOCKER: "stop"},
                ),
                [DOCKER],
            ),
            (
                "post-start-active-job",
                replace(base, after_start_jobs={DOCKER: "stop"}),
                [DOCKER],
            ),
        )
        for origin, scenario, expected_starts in cases:
            with self.subTest(origin=origin):
                result = _run(scenario)
                self.assertEqual(result.unit_states[DOCKER], "inactive")
                self.assertEqual(result.unit_states[HA_COMPOSE], "inactive")
                self.assertEqual(result.status, 1)
                self.assertEqual(result.start_calls, expected_starts)
                self.assertEqual(result.remaining_jobs, {})
                self.assertIn(f"is-active {HA_COMPOSE}", result.calls)
                self.assertIn(DOCKER, result.telegram[0])
                self.assertIn(HA_COMPOSE, result.telegram[0])
                self.assertIn("deferred", result.telegram[0])


if __name__ == "__main__":
    unittest.main()
