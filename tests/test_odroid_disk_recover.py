# Copyright (c) 2026 Alex Mextner
"""
Drive the Odroid disk guard with fake systemd, disks and Telegram.

The original 35 cases preserve the regression coverage from ExpenseSyncBot commit
92ca12d1; deadline regressions cover the later bounded-start repair. All service
and network operations use temporary stand-ins.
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
DOCKER = "docker.service"
HA_COMPOSE = "ha-compose.service"
SWAP = r"mnt-wd500-odroid\x2drt-swapfile.swap"

SYSTEMCTL_STUB = r"""#!/usr/bin/env bash
printf '%s\n' "$*" >> "$FIX/systemctl.log"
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
    s=$(cat "$FIX/units/$2" 2>/dev/null || echo active)
    echo "$s"
    [ "$s" = active ] ;;
  list-jobs)
    for u; do :; done
    if [ -f "$FIX/jobs/$u" ]; then echo "7 $u $(cat "$FIX/jobs/$u") waiting"; fi ;;
  show)
    for u; do :; done
    cat "$FIX/invocation/$u" 2>/dev/null || echo first-run ;;
  start)
    if [ -f "$FIX/racing-stop/$2" ]; then echo stop > "$FIX/jobs/$2"; fi
    if [ "$(cat "$FIX/jobs/$2" 2>/dev/null)" = stop ] && [[ "$*" == *--job-mode=fail* ]]; then
      echo "Conflicting stop job for $2." >&2
      exit 1
    fi
    rm -f "$FIX/jobs/$2"
    if [ -f "$FIX/block/$2" ]; then
      exec "$TEST_PYTHON" "$FIX/block-client.py" "$FIX" "$2"
    fi
    if [ -f "$FIX/fail/$2" ]; then apply_post_start "$2"; echo "Job for $2 failed." >&2; exit 1; fi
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

SLEEP_STUB = r"""#!/usr/bin/env bash
n=$(( $(cat "$FIX/sleeps" 2>/dev/null || echo 0) + 1 ))
echo "$n" > "$FIX/sleeps"
if [ -n "$APPEAR_AFTER" ] && [ "$n" -ge "$APPEAR_AFTER" ]; then touch "$BY_UUID_DIR/$APPEAR_UUID"; fi
# Units move on while the guard sleeps; an empty job file ends the unit's job.
for f in "$FIX/later-state/$n."*; do
  [ -f "$f" ] && cat "$f" > "$FIX/units/${f#"$FIX/later-state/$n."}"
done
for f in "$FIX/later-invocation/$n."*; do
  [ -f "$f" ] && cat "$f" > "$FIX/invocation/${f#"$FIX/later-invocation/$n."}"
done
for f in "$FIX/later-job/$n."*; do
  [ -f "$f" ] || continue
  u=${f#"$FIX/later-job/$n."}
  if [ -s "$f" ]; then cat "$f" > "$FIX/jobs/$u"; else rm -f "$FIX/jobs/$u"; fi
done
exit 0
"""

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
    completed_stop_before_dependent: bool = False
    job_types: Mapping[str, str] = field(default_factory=dict)
    start_delays: Mapping[str, int] = field(default_factory=dict)
    after_start_states: Mapping[str, str] = field(default_factory=dict)
    after_start_jobs: Mapping[str, str] = field(default_factory=dict)
    later_states: Mapping[int, Mapping[str, str]] = field(default_factory=dict)
    later_jobs: Mapping[int, Mapping[str, str]] = field(default_factory=dict)
    later_invocations: Mapping[int, Mapping[str, str]] = field(default_factory=dict)
    restart_wait_sec: int = 20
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


def _write_later_fixture(root: Path, scenario: Scenario) -> None:
    for category, steps in (
        ("later-state", scenario.later_states),
        ("later-job", scenario.later_jobs),
        ("later-invocation", scenario.later_invocations),
    ):
        for sleep_number, outcomes in steps.items():
            for unit, outcome in outcomes.items():
                (root / "fixtures" / category / f"{sleep_number}.{unit}").write_text(
                    f"{outcome}\n" if outcome else "", encoding="utf-8"
                )


def _make_fixture(root: Path, scenario: Scenario) -> None:
    for relative in (
        "bin",
        "fixtures",
        "by-uuid",
        "fixtures/units",
        "fixtures/fail",
        "fixtures/jobs",
        "fixtures/skipped",
        "fixtures/block",
        "fixtures/ignore-term",
        "fixtures/helper-only",
        "fixtures/racing-stop",
        "fixtures/start-delay",
        "fixtures/after-start-state",
        "fixtures/after-start-job",
        "fixtures/later-state",
        "fixtures/later-job",
        "fixtures/later-invocation",
        "fixtures/invocation",
    ):
        (root / relative).mkdir()
    for name, content in (
        ("systemctl", SYSTEMCTL_STUB),
        ("sleep", SLEEP_STUB),
        ("curl", CURL_STUB),
    ):
        _write_executable(root / "bin" / name, content)
    (root / "bin/timeout").symlink_to(_gnu_timeout())
    if scenario.completed_stop_before_dependent:
        (root / "fixtures/finish-docker-stop").touch()
    if scenario.log_creation_fails:
        _write_executable(root / "bin/mktemp", "#!/bin/sh\nexit 1\n")
    if scenario.slow_log_writers:
        _write_executable(root / "bin/tee", SLOW_TEE_STUB)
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
    ):
        for unit in units:
            (root / "fixtures" / category / unit).touch()
    for unit in scenario.queued:
        (root / "fixtures/jobs" / unit).write_text("start\n", encoding="utf-8")
    for unit, job_type in scenario.job_types.items():
        (root / "fixtures/jobs" / unit).write_text(f"{job_type}\n", encoding="utf-8")
    for unit, delay in scenario.start_delays.items():
        (root / "fixtures/start-delay" / unit).write_text(str(delay), encoding="utf-8")
    _write_post_start_fixture(root, scenario)
    _write_later_fixture(root, scenario)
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
        "RESTART_WAIT_SEC": str(scenario.restart_wait_sec),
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
        self.assertEqual(result.start_calls, [SWAP])
        self.assertEqual(len(result.telegram), 1)
        self.assertIn(
            f"would not start after the disk appeared: {SWAP}", result.telegram[0]
        )
        self.assertNotIn("started them:", result.telegram[0])
        self.assertIn("remains inactive", result.stderr)

    def test_condition_skipped_swap_without_job_fails(self) -> None:
        self._assert_skipped_swap_fails(queued=False)

    def test_condition_skipped_swap_with_queued_job_fails(self) -> None:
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
            )
        )
        self.assertEqual(result.status, 0)
        self.assertEqual(result.start_calls, ["mnt-wd500.mount", DOCKER, HA_COMPOSE])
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

    def test_activating_unit_is_joined_without_alert(self) -> None:
        result = _run(Scenario(present=(WD500,), units={HA_COMPOSE: "activating"}))
        self.assertEqual(result.status, 0)
        self.assertEqual(result.start_calls, [HA_COMPOSE])
        self.assertEqual(result.telegram, [])

    def test_reloading_unit_is_left_alone(self) -> None:
        result = _run(Scenario(present=(WD500,), units={HA_COMPOSE: "reloading"}))
        self.assertEqual(result.status, 0)
        self.assertEqual(result.start_calls, [])
        self.assertEqual(result.telegram, [])

    def test_activating_unit_failure_is_reported(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={HA_COMPOSE: "activating"},
                failing=(HA_COMPOSE,),
            )
        )
        self.assertEqual(result.status, 1)
        self.assertIn("ERROR: could not start ha-compose.service", result.stderr)
        self.assertEqual(len(result.telegram), 1)
        self.assertIn(
            "would not start after the disk appeared: ha-compose.service",
            result.telegram[0],
        )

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
                process_timeout=5,
            )
        )
        self.assertEqual(result.status, 1)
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

    def test_blocked_queued_start_is_bounded_and_other_units_continue(self) -> None:
        self._assert_blocked_start_is_bounded(queued=True)

    def test_client_and_helper_ignoring_term_are_bounded_and_logs_finish(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={DOCKER: "activating"},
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

    def test_helper_ignoring_term_outlives_client_but_not_deadline(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={DOCKER: "activating"},
                blocking=(DOCKER,),
                helper_only_ignores_term=(DOCKER,),
                start_timeout_sec="1",
                start_budget_sec="3",
                process_timeout=5,
            )
        )
        self.assertEqual(result.status, 1)
        self.assertLess(result.elapsed, 5)
        self.assertEqual(len(result.telegram), 1)
        self.assertIn("complete exit=1", result.private_logs[0].content)

    def test_pending_non_start_job_and_stopping_state_are_left_alone(self) -> None:
        for state, job in (
            ("inactive", "stop"),
            ("inactive", "restart"),
            ("deactivating", ""),
        ):
            with self.subTest(state=state, job=job):
                result = _run(
                    Scenario(
                        present=(WD500,),
                        units={DOCKER: state},
                        job_types={DOCKER: job} if job else {},
                    )
                )
                self.assertEqual(result.status, 1)
                self.assertEqual(result.start_calls, [])
                self.assertEqual(result.remaining_jobs, {DOCKER: job} if job else {})
                self.assertIn("deferred", result.telegram[0])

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
                            restart_wait_sec=value
                            if name == "RESTART_WAIT_SEC"
                            else 20,
                            poll_sec=value if name == "POLL_SEC" else 5,
                            settle_sec=value if name == "SETTLE_SEC" else 600,
                            wait_sec=value if name == "WAIT_SEC" else 20,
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

    def test_failed_start_recovered_by_restart_policy_is_not_reported(self) -> None:
        # The 2026-12-22 boot: the joined job failed, Restart= had the unit up later.
        result = _run(
            Scenario(
                present=(WD500,),
                units={HA_COMPOSE: "activating"},
                failing=(HA_COMPOSE,),
                later_states={
                    1: {HA_COMPOSE: "deactivating"},
                    2: {HA_COMPOSE: "activating"},
                    3: {HA_COMPOSE: "active"},
                },
            )
        )
        self.assertEqual(result.status, 0, result.stderr)
        self.assertEqual(result.telegram, [])
        self.assertEqual(result.start_calls, [HA_COMPOSE])
        # Up after the third sleep, confirmed by one more look.
        self.assertEqual(result.sleeps, 4)

    def test_unit_which_dies_again_after_coming_up_is_reported(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={HA_COMPOSE: "activating"},
                failing=(HA_COMPOSE,),
                later_states={
                    1: {HA_COMPOSE: "active"},
                    2: {HA_COMPOSE: "activating"},
                    3: {HA_COMPOSE: "failed"},
                },
            )
        )
        self.assertEqual(result.status, 1)
        self.assertIn(
            f"would not start after the disk appeared: {HA_COMPOSE}",
            result.telegram[0],
        )

    def test_unit_first_seen_up_when_the_window_closes_gets_one_more_look(
        self,
    ) -> None:
        for later, status, sleeps in (
            ({1: {HA_COMPOSE: "active"}}, 0, 2),
            ({1: {HA_COMPOSE: "active"}, 2: {HA_COMPOSE: "activating"}}, 1, 2),
        ):
            with self.subTest(later=later):
                result = _run(
                    Scenario(
                        present=(WD500,),
                        units={HA_COMPOSE: "activating"},
                        failing=(HA_COMPOSE,),
                        later_states=later,
                        restart_wait_sec=5,
                    )
                )
                self.assertEqual(result.status, status, result.stderr)
                self.assertEqual(result.sleeps, sleeps)

    def test_reloading_unit_with_its_reload_job_counts_as_up(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={HA_COMPOSE: "activating"},
                failing=(HA_COMPOSE,),
                later_states={1: {HA_COMPOSE: "reloading"}},
                later_jobs={1: {HA_COMPOSE: "reload"}},
                restart_wait_sec=5,
            )
        )
        self.assertEqual(result.status, 0, result.stderr)
        self.assertEqual(result.telegram, [])

    def test_stop_seen_during_the_watch_is_reported_as_deferred(self) -> None:
        for name, states, jobs in (
            (
                "stop job in flight",
                {1: {HA_COMPOSE: "deactivating"}},
                {1: {HA_COMPOSE: "stop"}},
            ),
            (
                "stop finished between two looks",
                {1: {HA_COMPOSE: "active"}, 2: {HA_COMPOSE: "inactive"}},
                {},
            ),
        ):
            with self.subTest(name):
                result = _run(
                    Scenario(
                        present=(WD500,),
                        units={HA_COMPOSE: "activating"},
                        failing=(HA_COMPOSE,),
                        later_states=states,
                        later_jobs=jobs,
                    )
                )
                self.assertEqual(result.status, 1)
                self.assertIn("recovery deferred after a stop", result.telegram[0])
                self.assertNotIn("would not start", result.telegram[0])

    def test_running_unit_caught_mid_restart_stays_watched(self) -> None:
        # Stopped half of a restart done, the start still queued behind a dependency.
        result = _run(
            Scenario(
                present=(WD500,),
                units={HA_COMPOSE: "activating"},
                failing=(HA_COMPOSE,),
                later_states={
                    1: {HA_COMPOSE: "active"},
                    2: {HA_COMPOSE: "inactive"},
                    3: {HA_COMPOSE: "active"},
                },
                later_jobs={2: {HA_COMPOSE: "start"}, 3: {HA_COMPOSE: ""}},
                later_invocations={3: {HA_COMPOSE: "second-run"}},
            )
        )
        self.assertEqual(result.status, 0, result.stderr)
        self.assertEqual(result.telegram, [])

    def test_restart_between_two_looks_is_not_counted_as_up(self) -> None:
        for name, later_states, wait, status in (
            ("settles down", {1: "active", 3: "failed"}, 20, 1),
            ("stays up in the second run", {1: "active"}, 20, 0),
            ("still restarting as the window closes", {1: "active"}, 5, 1),
        ):
            with self.subTest(name):
                result = _run(
                    Scenario(
                        present=(WD500,),
                        units={HA_COMPOSE: "activating"},
                        failing=(HA_COMPOSE,),
                        later_states={
                            n: {HA_COMPOSE: state} for n, state in later_states.items()
                        },
                        later_invocations={2: {HA_COMPOSE: "second-run"}},
                        restart_wait_sec=wait,
                    )
                )
                self.assertEqual(result.status, status, result.stderr)
                if status:
                    self.assertIn(
                        f"would not start after the disk appeared: {HA_COMPOSE}",
                        result.telegram[0],
                    )

    def test_retries_that_end_down_are_reported_once_they_settle(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={HA_COMPOSE: "activating"},
                failing=(HA_COMPOSE,),
                later_states={2: {HA_COMPOSE: "failed"}},
            )
        )
        self.assertEqual(result.status, 1)
        self.assertEqual(result.sleeps, 2)
        self.assertIn(
            f"would not start after the disk appeared: {HA_COMPOSE}",
            result.telegram[0],
        )

    def test_restart_wait_is_bounded_and_shared_by_all_failed_units(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={
                    DOCKER: "activating",
                    HA_COMPOSE: "activating",
                    SWAP: "inactive",
                },
                failing=(DOCKER, HA_COMPOSE),
                restart_wait_sec=12,
            )
        )
        self.assertEqual(result.status, 1)
        # Three full polls once, not once per unit: none is shortened to fit the window.
        self.assertEqual(result.sleeps, 3)
        self.assertEqual(result.start_calls, [DOCKER, HA_COMPOSE, SWAP])
        self.assertIn(
            f"would not start after the disk appeared: {DOCKER} {HA_COMPOSE}",
            result.telegram[0],
        )
        self.assertIn("still activating after 15s", result.stderr)

    def test_missed_unit_brought_up_by_restart_is_reported_as_started(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={DOCKER: "inactive"},
                failing=(DOCKER,),
                after_start_states={DOCKER: "activating"},
                later_states={1: {DOCKER: "active"}},
            )
        )
        self.assertEqual(result.status, 0, result.stderr)
        self.assertEqual(result.start_calls, [DOCKER])
        self.assertEqual(result.sleeps, 2)
        self.assertEqual(len(result.telegram), 1)
        self.assertIn(f"started them: {DOCKER}", result.telegram[0])
        self.assertNotIn("would not start", result.telegram[0])

    def test_queued_retry_job_is_waited_for(self) -> None:
        result = _run(
            Scenario(
                present=(WD500,),
                units={HA_COMPOSE: "activating"},
                failing=(HA_COMPOSE,),
                after_start_states={HA_COMPOSE: "failed"},
                after_start_jobs={HA_COMPOSE: "start"},
                later_states={2: {HA_COMPOSE: "active"}},
                later_jobs={2: {HA_COMPOSE: ""}},
            )
        )
        self.assertEqual(result.status, 0, result.stderr)
        self.assertEqual(result.telegram, [])
        self.assertEqual(result.sleeps, 3)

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
            (
                "error-deactivating-no-job",
                replace(
                    base, failing=(DOCKER,), after_start_states={DOCKER: "deactivating"}
                ),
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
