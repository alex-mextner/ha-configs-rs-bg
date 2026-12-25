#!/usr/bin/env bash
# Boot guard for odroidn2's WD500: report a missing runtime disk and recover its units.
# The storage disk and ExpenseSyncBot services are hosted by bananapi-m4.
#
# Installed as /usr/local/sbin/odroid-disk-recover and run once per boot by
# odroid-disk-recover.service; see docs/odroid-disk-recovery.md in
# alex-mextner/ha-configs-rs-bg-spomenik for installation and operation.
#
# What starts the units is systemd itself: each disk's device unit wants its mount
# (fstab x-systemd.wanted-by= / a .device.wants link), each mount wants the binds and
# services on it (*.mount.wants), and none of them is pulled in by local-fs.target or
# multi-user.target. So a disk that appears at any time - at boot, 40 minutes later,
# after a replug - brings its chain up, and a missing disk neither fails nor delays boot.
# Before that (2026-10-16), a disk detected after the fstab device timeout failed its mount
# and every dependent for good: prod was down for 85 minutes. The healthcheck alert lives
# on the WD500 itself, so this script carries its own alert, with credentials read from
# the SD card.
#
# Per disk: wait up to WAIT_SEC for /dev/disk/by-uuid/<uuid>, let the boot transaction
# finish, then check every listed unit. Active: fine. A job already on it (the chain's own
# start, still queued or activating): wait for that job. Down with no job: the chain missed
# it - start it, log a warning and report it. A start that fails while the unit has not
# settled (its Restart= waiting to retry, or a new start job on it) is not a failure yet:
# the unit is polled, alongside the disk wait, for up to RESTART_WAIT_SEC after that start,
# and counts as failed only if it does not come up (#254). On a normal boot
# everything is active and the run changes nothing, so it is safe to re-run any time
# (`systemctl start odroid-disk-recover`). A disk that never appears, a unit that will not
# start, or an alert that cannot be delivered: logged at err, exit 1 (the unit then shows in
# `systemctl --failed`).
#
# Usage: odroid-disk-recover [--dry-run | --test-alert]
#   --dry-run     wait and check as usual, but start nothing and send nothing; print the
#                 units it would start and the message it would send
#   --test-alert  send one test message through the alert path and exit
#
# Env (tests and drills):
#   WD500_UUID      filesystem UUID to wait for
#   WAIT_SEC        how long to wait for a disk                (default: 900)
#   POLL_SEC        seconds between checks for a missing disk
#                   or a unit coming up                        (default: 5)
#   RESTART_WAIT_SEC  how long Restart= gets to bring up a unit whose
#                   start failed                               (default: 900)
#   SETTLE_SEC      max wait for the boot transaction to end   (default: 600)
#   START_TIMEOUT_SEC  per-client start wait, seconds          (default: 600)
#   START_BUDGET_SEC   shared start-wait budget, seconds       (default: 900)
#   WATCHED_HOLD_ROUNDS  max wait rounds opened by a watched unit
#                   found down at the release re-check          (default: 4)
#   BY_UUID_DIR     where the UUID links appear                (default: /dev/disk/by-uuid)
#   ALERT_ENV_FILE  env file with BOT_TOKEN and BOT_ADMIN_ID   (default: /opt/hypercal/.env)
#
# Requires: Linux /proc/uptime, bash >= 4.4, systemctl, GNU coreutils timeout, curl, jq.
set -uo pipefail

# >>> odroid-disk-recover private run log >>>
case "${TMPDIR:-/tmp}" in
  /tmp|/tmp/*) odroid_log_parent="${TMPDIR:-/tmp}" ;;
  *) odroid_log_parent=/tmp ;;
esac
odroid_log_file=journal
odroid_log_stdout_pid=
odroid_log_stderr_pid=
odroid_log_started=$SECONDS
if odroid_log_dir=$(mktemp -d "$odroid_log_parent/odroid-disk-recover.XXXXXXXX") &&
  (umask 077; : > "$odroid_log_dir/run.log"); then
  odroid_log_file="$odroid_log_dir/run.log"
  exec {odroid_saved_stdout}>&1 {odroid_saved_stderr}>&2
  exec > >(tee -a "$odroid_log_file")
  odroid_log_stdout_pid=$!
  exec 2> >(tee -a "$odroid_log_file" >&"$odroid_saved_stderr")
  odroid_log_stderr_pid=$!
else
  printf 'WARNING: private run log unavailable; continuing with journal output\n' >&2
fi
# shellcheck disable=SC2329 # Invoked indirectly by the EXIT trap below.
odroid_log_finish() {
  local odroid_log_status=$?
  printf '%s complete exit=%s elapsed=%ss log=%s\n' "$(date -Is)" "$odroid_log_status" "$((SECONDS - odroid_log_started))" "$odroid_log_file"
  if [[ -n "$odroid_log_stdout_pid" ]]; then
    # Close both writers before waiting, so tee sees EOF while this service is alive.
    exec 1>&"$odroid_saved_stdout" 2>&"$odroid_saved_stderr"
    exec {odroid_saved_stdout}>&- {odroid_saved_stderr}>&-
    wait "$odroid_log_stdout_pid" || printf 'WARNING: stdout log writer failed\n' >&2
    wait "$odroid_log_stderr_pid" || printf 'WARNING: stderr log writer failed\n' >&2
  fi
  # A start killed mid-call (unit stop, KILL) leaves its stderr capture behind
  # otherwise; the variable is the only reference (the directory is private).
  [[ -n ${odroid_start_err_keep:-} ]] && rm -f "$odroid_start_err_keep"
  return "$odroid_log_status"
}
printf '%s start log=%s\n' "$(date -Is)" "$odroid_log_file"
trap 'odroid_log_finish' EXIT
# <<< odroid-disk-recover private run log <<<

WD500_UUID="${WD500_UUID:-83c5bd3c-2cfa-494e-b0a5-17d3c92d0925}"
WAIT_SEC="${WAIT_SEC:-900}"
POLL_SEC="${POLL_SEC:-5}"
# ha-compose, the slowest unit, retries 30 s after a failure, the delay growing to at most
# 5 min (the host-wide RestartMaxDelaySec drop-in), and each start may take its full 300 s
# TimeoutStartSec; 900 s covers one retry at the longest delay plus a whole start, with
# margin for the polls and for waiting on an After= dependency. Longer would only delay the
# alert for a unit that is really down. It counts polling time plus the time other units'
# starts block in between, not the settle wait.
RESTART_WAIT_SEC="${RESTART_WAIT_SEC:-900}"
SETTLE_SEC="${SETTLE_SEC:-600}"
START_TIMEOUT_SEC="${START_TIMEOUT_SEC:-600}"
START_BUDGET_SEC="${START_BUDGET_SEC:-900}"
BY_UUID_DIR="${BY_UUID_DIR:-/dev/disk/by-uuid}"
# HyperCalendarBot's env: on the SD card, so readable when the WD500 is missing, and its
# BOT_ADMIN_ID is the same chat as ExpenseSyncBot's BOT_ADMIN_CHAT_ID.
ALERT_ENV_FILE="${ALERT_ENV_FILE:-/opt/hypercal/.env}"
ALERT_ATTEMPTS=3
ALERT_RETRY_SEC=30

# Start order matters only for how soon each unit is back: mounts, then the docker stack,
# whose ha-compose can take minutes. ExpenseSyncBot (caddy, pm2, its runner) moved to
# bananapi-m4 on 2026-11-20: starting it here would run a second copy of the bot.
WD500_UNITS=(
  mnt-wd500.mount
  var-www-ExpenseSyncBot.mount
  'var-www-ExpenseSyncBot\x2dstage.mount'
  'var-www-actions\x2drunner.mount'
  var-lib-containerd.mount
  var-lib-docker.mount
  home-ultra.mount
  containerd.service
  docker.service
  ha-compose.service
  'mnt-wd500-odroid\x2drt-swapfile.swap'
)

MODE=run
case "$#:${1:-}" in
  0:) ;;
  1:--dry-run) MODE=dry-run ;;
  1:--test-alert) MODE=test-alert ;;
  *)
    echo "usage: $0 [--dry-run | --test-alert]" >&2
    exit 2
    ;;
esac
DRY_RUN=false
[[ $MODE == dry-run ]] && DRY_RUN=true

HOST=$(hostname)

# Under systemd the <N> prefix sets the journal priority (3 err, 4 warning, 6 info);
# warnings and errors go to stderr, which the journal reads the same way.
log() {
  local prio=$1
  shift
  if [[ -n "${INVOCATION_ID:-}" ]]; then
    printf '<%s>%s\n' "$prio" "$*"
  else
    printf '%s\n' "$*"
  fi
}
info() { log 6 "$*"; }
warn() { log 4 "WARNING: $*" >&2; }
err() { log 3 "ERROR: $*" >&2; }

env_value() {
  grep -m1 "^$1=" "$ALERT_ENV_FILE" 2>/dev/null | cut -d= -f2- | tr -d "\"'\r"
}

send_alert() {
  local text="$1"
  if $DRY_RUN; then
    info "[dry-run] would alert: $text"
    return 0
  fi
  local token chat config payload response status attempt
  token=$(env_value BOT_TOKEN)
  chat=$(env_value BOT_ADMIN_ID)
  if [[ -z "$token" || -z "$chat" ]]; then
    err "cannot alert: BOT_TOKEN or BOT_ADMIN_ID missing in $ALERT_ENV_FILE"
    return 1
  fi
  # The URL (with the token) goes in through a curl config on stdin, not argv:
  # /proc/*/cmdline is readable by every local user.
  config=$(printf 'url = "https://api.telegram.org/bot%s/sendMessage"' "$token")
  payload=$(jq -cn --arg chat_id "$chat" --arg text "$text" '{chat_id: $chat_id, text: $text}')
  # The network may still be coming up when a disk is reported missing early. Only
  # Telegram's own `"ok": true` counts as delivered: a proxy or portal can answer 200 too.
  # A description is not a verdict: Telegram answers {"ok": false, "description": ...}.
  local body delivered reason
  for ((attempt = 1; attempt <= ALERT_ATTEMPTS; attempt++)); do
    response=$(printf '%s\n' "$config" |
      curl -K - -s -w '\n%{http_code}' --max-time 15 -X POST \
        -H 'Content-Type: application/json' -d "$payload")
    status=${response##*$'\n'}
    body=${response%$'\n'*}
    # A string compare, not `jq -e`: that exits 0 on an empty body.
    delivered=$(jq -r '.ok == true' <<<"$body" 2>/dev/null)
    [[ "$status" == 200 && "$delivered" == true ]] && return 0
    ((attempt < ALERT_ATTEMPTS)) && sleep "$ALERT_RETRY_SEC"
  done
  reason=$(jq -r '.description // empty' <<<"$body" 2>/dev/null)
  [[ -n "$reason" ]] || reason="no Telegram answer"
  err "Telegram alert failed (HTTP $status, $reason, after $ALERT_ATTEMPTS attempts): $text"
  return 1
}

if [[ $MODE == test-alert ]]; then
  if send_alert "🧪 $HOST: odroid-disk-recover alert path test — no action needed."; then
    info "test alert sent"
    exit 0
  fi
  exit 1
fi

# Positive, bounded decimal integers keep timeout=0 from disabling protection and
# avoid shell-arithmetic overflow. The start budget counts only time spent blocked
# inside start clients; the retry waits count polling time from each failed start.
for odroid_budget_name in POLL_SEC SETTLE_SEC RESTART_WAIT_SEC START_TIMEOUT_SEC START_BUDGET_SEC; do
  odroid_budget_value=${!odroid_budget_name}
  if [[ ! $odroid_budget_value =~ ^[1-9][0-9]{0,4}$ ]] || ((odroid_budget_value > 86400)); then
    err "$odroid_budget_name must be an integer from 1 to 86400"
    exit 2
  fi
done
if [[ ! $WAIT_SEC =~ ^(0|[1-9][0-9]{0,4})$ ]] || ((WAIT_SEC > 86400)); then
  err "WAIT_SEC must be an integer from 0 to 86400"
  exit 2
fi
odroid_start_outcome=failed
odroid_job_kind=
odroid_state_after_start=
odroid_management_unit=
# Set by start_unit: the request reached a systemd job (as opposed to being
# canceled or refused as destructive, where it never became a job). Only requests
# that never reached a job lose the truth-pass credit.
odroid_start_reached_job=false
# The start client's stderr capture of the call in flight, removed by the EXIT
# trap so a run killed mid-start cannot leave it behind.
odroid_start_err_keep=
# Set when a start ran without the stderr capture: a canceled or refused request
# cannot be recognized, so a failed start whose unit rests `inactive` with no
# job is judged conservatively (see start_outcome_verdict).
odroid_start_err_missing=false
# Set by start_unit on a non-zero client exit: without the captured words a
# failed request whose unit rests `inactive` with no job cannot be told from a
# stop that canceled or refused it (see start_outcome_verdict). A zero exit
# printed nothing to capture either way, so a success is never "blind".
odroid_start_client_failed=false
# Bare `deactivating` readings seen with no job cannot be told apart from stops
# that completed between the two reads. Their units are waited on, never started,
# and every later start request of the run is held (in hold_wait, as "<unit>
# <disk>") until each held unit comes back up by itself - the only reading that
# resolves the ambiguity and lets the held starts through - or the wait or the
# run ends, which reports them as held (`hold_deferred`). Settling `failed` does
# NOT resolve it: a stop that times out (TimeoutStopSec kill) or whose ExecStop
# fails also leaves the unit `failed`, so a failed settle is not proof of a crash.
odroid_held=()
hold_wait=()
# Units this run saw up that went down again with no start of this run behind
# them and no management job to explain it: a crash or an invisible completed
# stop, told apart only in the journal. Reported as what they are, never under
# the hold's or the management action's wording.
unresolved=()
# Rounds opened by a watched unit found down at the resume re-check (they wait
# without consuming a held start). Bounded so out-of-phase crash-looping watched
# units cannot delay the single end-of-run alert without limit.
watched_hold_rounds=0
WATCHED_HOLD_ROUNDS="${WATCHED_HOLD_ROUNDS:-4}"
if [[ ! $WATCHED_HOLD_ROUNDS =~ ^[1-9][0-9]{0,3}$ ]]; then
  err "WATCHED_HOLD_ROUNDS must be an integer from 1 to 9999"
  exit 2
fi
# Units this run requested a chain-missed start for: if one is up by the end of the
# run, its recovery was this run's request, and the report must say so even when a
# management barrier swept the unit into `deferred` before its wait judged it.
odroid_missed_starts=()
# Units this run saw up and left out of the retry set: already up at a check, or
# brought up by a start of this run. Their later stop is invisible to the polls, so
# resume_held re-inspects every one of them before releasing any held start.
watched_up=()

started=()  # units the boot left down and this run brought up
hold_deferred=() # starts never requested: an ambiguity no reading resolved
failed=()   # units whose start failed or stayed inactive
timed_out=() # client deadline expired; manager job outcome remains unknown
budget_exhausted=() # no start requested because the shared deadline was reached
deferred=() # a stop-family job was seen; the administrator's action is left intact
missing=()  # "<disk> (<uuid>)" that never appeared
unstarted=() # units left down because their disk is missing
# "<unit> <disk> <state before> <failed at> <origin>": the unit is waited on for
# Restart=; <origin> is the chain-missed start ("true"), a start this run only waits
# on ("joined"), or a hold whose only release is the unit coming back up ("held").
retrying=()

declare -A uuid_of=([wd500]="$WD500_UUID")
# units_of <disk> <array name>: fills the named array with the units that live on <disk>.
# shellcheck disable=SC2034 # `into` is a nameref: the assignments fill the caller's array
units_of() {
  local -n into=$2
  case $1 in
    wd500) into=("${WD500_UNITS[@]}") ;;
    *)
      err "units_of: unknown disk '$1'"
      exit 2
      ;;
  esac
}

# list-jobs has one job per unit; start and restart jobs are eligible to be joined.
read_unit_job() {
  local unit=$1 jobs _id _name _state
  odroid_job_kind=
  jobs=$(systemctl list-jobs --no-legend --plain "$unit") || return 1
  read -r _id _name odroid_job_kind _state <<< "$jobs" || true
}

# One definition of a management action at every inspection point: a queued job of a
# kind other than start/restart (stop, reload, ...; systemd resolves a queued
# try-restart into restart or nothing, so the kind list stays this simple). A `start`
# job is recovery already in flight, and a `restart` job is not an operator action
# either: on systemd 254+ the auto-restart of a `Requires=` dependency propagates a
# restart job onto the unit, and an explicit `systemctl restart` brings the unit back
# on its own. Treating either as an operator action would re-create the false failure
# #254 removed. A bare `deactivating` (no job) is not a management action either, but
# it is ambiguous - the unit's own cleanup with Restart= to follow, or a stop queued
# right after this job read - so callers wait such a unit out and hold later starts
# rather than starting or deferring on it.
is_management_job() { [[ -n $odroid_job_kind && $odroid_job_kind != start && $odroid_job_kind != restart ]]; }

# Inspect the job queue and defer on a management action. Call in the current shell so
# the latched barrier survives the helper, and read the jobs BEFORE any `is-active` of
# the same inspection: a stop queued before this read always shows its job here, while
# a stop queued between this read and the state read can only show its state. That
# ordering keeps the ambiguous reading narrow - a bare `deactivating` means the stop
# (if any) arrived only after the job list was taken - and the callers hold later
# starts on it so no dependent's Requires= can undo a stop that has just completed.
observe_management() {
  local unit=$1
  read_unit_job "$unit"
  if is_management_job; then
    odroid_management_unit=$unit
    warn "$unit recovery deferred: job=$odroid_job_kind"
    return 0
  fi
  return 1
}

# Kernel uptime is monotonic across wall-clock corrections during early boot; every
# elapsed-time bound (start budget and retry waits) is measured with it, never the wall clock.
uptime_now() {
  local uptime _idle
  if read -r uptime _idle < /proc/uptime && [[ $uptime =~ ^[0-9]+[.][0-9]+$ ]]; then
    echo "$((10#${uptime%%.*}))"
    return 0
  fi
  return 1
}

# A condition-skipped start returns success but leaves the unit inactive.
start_unit() {
  local unit=$1 state remaining limit rc now ended start_err client_err
  odroid_start_outcome=failed
  odroid_state_after_start=
  odroid_start_reached_job=false
  odroid_start_client_failed=false
  if ! now=$(uptime_now); then
    err "cannot read kernel uptime before $unit; no new start requested"
    return 1
  fi
  # The budget counts time actually spent inside start clients (blocked), not wall
  # clock: waits between starts - polls, RestartSec delays, holds - never spend
  # it, so a hold that lifts late can still start its units with a fresh limit.
  remaining=$((START_BUDGET_SEC - blocked))
  if ((remaining <= 0)); then
    odroid_start_outcome=budget
    err "shared start budget exhausted before $unit; no new start requested"
    return 1
  fi
  limit=$START_TIMEOUT_SEC
  ((remaining < limit)) && limit=$remaining
  # A single KILL deadline cleans the disposable client group atomically. TERM
  # followed by -k is insufficient: an exiting client can leave a helper alive
  # with our log pipes while timeout drops its scheduled KILL. PID 1 owns the real
  # service jobs outside this group. fail mode never replaces a conflicting stop.
  # A blocked start counts against the retry waits too (blocked), on the same
  # monotonic clock; the pre-start reading above is the deadline check itself.
  rc=0
  # The client's own words tell a canceled or refused request (a stop took the
  # request out from under us, or `--job-mode=fail` refused it as destructive) from
  # a job that genuinely failed. Capture stderr through a file, never a command
  # substitution: a command substitution also waits for end-of-file on the pipe,
  # which an escaped descendant holding stderr open could delay past the deadline.
  # The file lives inside the run's private 0700 directory when it exists (and
  # under a prefix the documented log glob does not match when it does not), and
  # the EXIT trap removes it: a start killed mid-call must not leave it behind.
  if [[ -d ${odroid_log_dir:-} ]]; then
    start_err=$(mktemp "$odroid_log_dir/start.XXXXXX") || start_err=
  else
    start_err=$(mktemp "$odroid_log_parent/odroid-start-output.XXXXXX") || start_err=
  fi
  odroid_start_err_keep=$start_err
  if [[ -z $start_err ]]; then
    warn "no private temp file for $unit start output; canceled-start detection off for this call"
  fi
  if [[ -n $start_err ]]; then
    odroid_start_err_missing=false
    timeout --signal=KILL "$limit" systemctl start "$unit" --job-mode=fail 2>"$start_err" || rc=$?
    client_err=$(<"$start_err") || client_err=
    rm -f "$start_err"
    odroid_start_err_keep=
  else
    odroid_start_err_missing=true
    timeout --signal=KILL "$limit" systemctl start "$unit" --job-mode=fail || rc=$?
    client_err=
  fi
  # Any words the client left belong in the journal, success included (systemd
  # warns there, for example about unit files changed on disk).
  [[ -n $client_err ]] && printf '%s\n' "$client_err" >&2
  if ended=$(uptime_now); then
    blocked=$((blocked + ended - now))
  else
    # The clock was readable before the start but not after it; this call's time
    # cannot be counted against the budget. Log it - the budget is an upper bound
    # on client time only while every reading succeeds.
    warn "cannot read kernel uptime after $unit start; its time was not counted against the budget"
  fi
  if ((rc != 0)); then
    if [[ $rc == 124 || $rc == 137 ]]; then
      odroid_start_outcome=timeout
      err "$unit start timed out after ${limit}s; service job outcome unknown, no cancellation requested"
    elif [[ $client_err == *"Job for $unit canceled."* ||
      $client_err == *"is destructive ("* ]]; then
      # systemd's own words - "Job for <unit> canceled." or the fail-mode refusal
      # "Transaction ... is destructive (... has 'stop' job queued ...)": a stop
      # arrived and this run's start is not the unit's last word - a management
      # action, deferred like any other, whatever the job queue shows by now. The
      # job either was canceled before it ran the unit or was never created (the
      # refusal), so this run's request did not bring the unit up: its later
      # coming-up earns no credit (odroid_start_reached_job stays false). (A
      # "conflicting jobs" transaction error is NOT matched: that is a broken
      # unit configuration, not an arriving stop.)
      odroid_management_unit=$unit
      odroid_start_outcome=deferred
      warn "$unit start blocked by an arriving stop: management action"
    else
      # A stop can arrive after the earlier inspection and still be observable;
      # preserve it and never retry with replace. Only a stop-family job defers
      # (observe_management's one rule, read before the state); a `deactivating`
      # with no job is the failed start's own cleanup with Restart= to follow, and
      # a `restart` job a propagated or explicit restart - both belong to the
      # Restart= wait (retry_done judges them alike).
      odroid_start_reached_job=true
      # The client exited non-zero: with no stderr capture its words cannot tell
      # a canceled/refused request from a job that genuinely failed, so the
      # at-rest `inactive` verdict in start_outcome_verdict must stay
      # conservative. A client that exited 0 (below) printed nothing anyway - a
      # successful request cannot be an arriving stop, capture or no capture.
      odroid_start_client_failed=true
      if observe_management "$unit"; then
        odroid_start_outcome=deferred
      else
        # The job itself failed and the unit is not under a management action: this
        # is the outcome a Restart= may still reverse (odroid_state_after_start is
        # this same reading; recover must not probe again and race a second verdict).
        state=$(systemctl is-active "$unit")
        odroid_start_outcome=startfailed
        odroid_state_after_start=$state
      fi
    fi
    return 1
  fi
  # The request reached a job and the job ran; whether the operator stopped the
  # unit afterwards, a unit up at the end still has this run's start in its
  # history (odroid_start_reached_job keeps the truth-pass credit). A stop queued
  # by the time the client returns is a management action whatever the start did.
  odroid_start_reached_job=true
  if observe_management "$unit"; then odroid_start_outcome=deferred; return 1; fi
  state=$(systemctl is-active "$unit")
  is_up "$state" && return 0
  # A start can return success while the unit is already falling over again (a crash
  # straight into cleanup). Judge that reading like a failed start: recover decides
  # from odroid_state_after_start whether it joins the wait or has settled. No ERROR
  # here - the wait may still end "came up"; a bare `deactivating` hold is logged by
  # recover from the same fresh reading, on both start paths alike.
  odroid_start_outcome=startfailed
  odroid_state_after_start=$state
  warn "$unit not up after start (state=$state)"
  return 1
}

# reloading: the unit is up; `start` would not wait for the reload anyway.
is_up() { [[ $1 == active || $1 == reloading ]]; }

recover() {
  local disk=$1 unit state missed
  local -a units
  units_of "$disk" units
  for unit in "${units[@]}"; do
    # A completed stop no longer conflicts with fail mode. Remember management
    # actions observed in this run so a dependent start cannot undo them later.
    if [[ -n $odroid_management_unit ]]; then
      state=$(systemctl is-active "$unit")
      is_up "$state" && continue
      warn "$unit recovery deferred after management action on $odroid_management_unit"
      deferred+=("$unit")
      continue
    fi
    # Job queue first, then the state: an in-flight stop always shows its job, and
    # only after the job is gone could the state alone mislead (observe_management).
    # Inspect jobs even for an active unit: its stop may already be queued.
    if observe_management "$unit"; then
      deferred+=("$unit")
      continue
    fi
    # With no such job, active/reloading units need no recovery request.
    state=$(systemctl is-active "$unit")
    if is_up "$state"; then
      watched_up+=("$unit $disk")
      continue
    fi
    # A bare `deactivating` (no job) is ambiguous: the unit's own cleanup (Restart=
    # to follow) or a stop queued just after the job read - nothing can tell them
    # apart. Never start on it: the unit joins the Restart= wait, and starting any
    # later unit (a dependent's Requires= would pull this one back up) is held
    # until the ambiguity resolves. A `deactivating` that does have a start/restart
    # job is not ambiguous - the job explains it - and the join below handles it.
    if [[ $state == deactivating && -z $odroid_job_kind ]]; then
      odroid_held+=("$unit")
      warn "$unit is deactivating with no job: its own cleanup or a completed stop; waiting it out, holding starts"
      if $DRY_RUN; then
        info "[dry-run] would wait for $unit ($disk) and hold later starts"
      fi
      # The dry run waits too: only a wait can lift the hold, and without the lift
      # a dry run would report later units as deferred when a real run would start
      # them. A dry run never starts anything.
      retrying+=("$unit $disk ${state:-unknown} $((waited + blocked)) held")
      continue
    fi
    if ((${#odroid_held[@]} > 0)); then
      warn "$unit start held: possible completed stop on ${odroid_held[*]}"
      hold_wait+=("$unit $disk")
      continue
    fi
    # A start still in flight is waited on; only a unit with no job at all needed
    # this run's start: it is the one the chain missed.
    if [[ $state == activating || $odroid_job_kind == start || $odroid_job_kind == restart ]]; then
      # Join the in-flight start by WAITING for it, never by submitting another
      # start: the job this reading sampled already brings the unit up, and a
      # second request could only be destructive. The sampled reading is a moment
      # old by the time the next line runs - a stop can arrive and complete inside
      # that window, and then fail mode has no conflicting job left to refuse, so
      # a start here could bring back a unit the operator has just stopped.
      if $DRY_RUN; then
        info "[dry-run] $unit ($disk) has a job running — would wait for it"
        continue
      fi
      retrying+=("$unit $disk ${state:-unknown} $((waited + blocked)) joined")
      continue
    fi
    if $DRY_RUN; then
      info "[dry-run] would start $unit ($disk; now $state)"
      started+=("$unit")
      continue
    fi
    odroid_missed_starts+=("$unit")
    if start_unit "$unit"; then
      warn "started $unit ($disk) — it was $state with no job, the disk's unit chain missed it"
      started+=("$unit")
      watch_up "$unit" "$disk"
      continue
    fi
    start_outcome_verdict "$unit" "$disk" "$state"
  done
}

# start_outcome_verdict <unit> <disk> <state>: place a unit whose start
# request this run made and lost (odroid_start_outcome=startfailed, or a timeout,
# budget or deferral the client reported). A failed job is not the unit's last word
# while its Restart= is still at it (#254: the boot's first ha-compose jobs failed,
# Restart= had it up 40 s later): retry_done judges it on the later polls, and the
# units after it are started without waiting for that. The state and job are the
# reading start_unit took right after the job - judging from it avoids a second
# probe racing a changed verdict. A unit at rest (inactive/failed, no job) has
# settled and earns no Restart= wait; one still moving - activating, deactivating
# or with a start/restart job - joins the wait. A bare `deactivating` here is as
# ambiguous as at the first check: the unit is waited out and later starts are held.
# The clock (waited + blocked) counts from this moment.
start_outcome_verdict() {
  local unit=$1 disk=$2 state=$3 after kind blind_defer=false
  case $odroid_start_outcome in
    timeout)
      # Its job may still run and even bring the unit up during a later hold, so
      # a resume round must re-read it before releasing a held start. It is
      # watched as `unseen` until a reading finds it up: its job failing later is
      # that start's own outcome, not a unit that went down.
      timed_out+=("$unit")
      watched_up+=("$unit $disk unseen")
      ;;
    budget) budget_exhausted+=("$unit") ;;
    deferred)
      # A request whose job never completed (canceled by an arriving stop) or was
      # never created (refused as destructive) loses its credit: the run must not
      # claim such a unit's later coming-up as its own recovery. A request whose
      # job ran keeps the credit even when a stop arrived afterwards - the unit's
      # up-at-the-end state still carries this run's request.
      if ! $odroid_start_reached_job; then drop_missed_credit "$unit"; fi
      deferred+=("$unit")
      ;;
    startfailed)
      after=$odroid_state_after_start kind=$odroid_job_kind
      blind_defer=false
      if [[ -z $after ]]; then
        # The post-start query itself failed (empty output): outcome unknown, and
        # the Restart= wait is exactly the bounded way to learn it (#254). One
        # transient query error must not skip the wait and report a false failure.
        warn "$unit state unknown after its start (query failed): waiting it out"
      elif [[ -z $kind && $after == inactive ]] && $odroid_start_err_missing &&
        $odroid_start_client_failed; then
        # The client exited non-zero and its words are unreadable (no temp file): a
        # start canceled or refused by an arriving stop cannot be told from a job
        # that genuinely failed, and `inactive` with no job is what both leave.
        # Judge it as a management action: deferring one more unit is cheap,
        # undoing an operator stop is not. A client that exited 0 printed nothing
        # to capture either way - a successful request (a condition-skipped unit
        # left inactive) is never an arriving stop and never lands here.
        odroid_management_unit=$unit
        blind_defer=true
        warn "$unit start failed to rest inactive with no job and the client's words were unreadable: judged as an arriving stop"
      elif [[ $after == deactivating && -z $kind ]]; then
        odroid_held+=("$unit")
        warn "$unit is deactivating with no job after its start: waiting it out, holding starts"
      fi
      if is_up "$after" || [[ -z $after ]] ||
        [[ $after == activating || $after == deactivating ||
           $kind == start || $kind == restart ]]; then
        retrying+=("$unit $disk ${state:-unknown} $((waited + blocked)) true")
      elif $blind_defer; then
        # Judged as a canceled request, so like the other canceled paths it loses
        # the truth-pass credit: its later coming-up must not be claimed as this
        # run's recovery.
        drop_missed_credit "$unit"
        deferred+=("$unit")
      else
        err "could not start $unit ($disk), it was ${state:-unknown}: journalctl -u '$unit'"
        failed+=("$unit")
      fi
      ;;
    *)
      err "could not start $unit ($disk), it was ${state:-unknown}: journalctl -u '$unit'"
      failed+=("$unit")
      ;;
  esac
}

# already_verdicted <unit>: true when the unit has a settled verdict that a later
# down reading cannot add to (a start that timed out, failed or was never made:
# the run asked and the outcome is known - reporting the same unit a second time
# from a watched-list path would claim it twice, once with a false story). A
# start this run SUCCEEDED with is different: its later stop is exactly what the
# watched re-check exists to catch, so `started` is not a verdict here.
already_verdicted() {
  local lst
  for lst in "${failed[@]}" "${timed_out[@]}" "${budget_exhausted[@]}" \
    "${deferred[@]}" "${hold_deferred[@]}" "${unresolved[@]}"; do
    [[ $lst == "$1" ]] && return 0
  done
  return 1
}

# watch_up <unit> <disk>: remember that this run saw the unit up, once. Units on
# this list are re-inspected by resume_held before any held start is released.
watch_up() {
  local w
  for w in "${watched_up[@]}"; do [[ $w == "$1 $2" ]] && return 0; done
  watched_up+=("$1 $2")
}

# poll_holds: while a hold is being waited out, inspect the units parked in
# hold_wait too - jobs first, exactly as everywhere else. Their coming up during
# the hold (the chain's own jobs) and an operator's stop of them are both
# invisible to the resume re-check if nobody looks now: a unit seen up moves onto
# watched_up, so a later down reading before its own release takes a hold instead
# of a start; one under a management job is deferred and latches the barrier.
poll_holds() {
  local rec unit disk state
  local -a kept=()
  for rec in "${hold_wait[@]}"; do
    read -r unit disk <<<"$rec"
    if observe_management "$unit"; then
      deferred+=("$unit")
      continue
    fi
    state=$(systemctl is-active "$unit")
    if is_up "$state"; then
      watch_up "$unit" "$disk"
      continue
    fi
    kept+=("$rec")
  done
  hold_wait=("${kept[@]}")
}

# recheck_watched: re-read every unit this run saw up (at a check, through a start
# of its own, or through a wait that came up), job queue first. A stop that
# arrived on one of them is invisible to the polls (they are not in the retry
# set), and starting a dependent would undo it. A `failed` settle does NOT prove
# a crash: a stop that timed out or whose ExecStop failed also ends `failed`, so
# any down reading of a unit this run saw up is the same ambiguity a bare
# `deactivating` carries. Succeeds when no new ambiguity appeared; fails when a
# hold was opened or the management barrier latched - the caller must not release
# any start then. Called before the release loop AND again before every single
# released start: an earlier start's client can block for minutes (a dependency's
# own retry), and a stop arriving during it must not be undone by the next start.
recheck_watched() {
  local i rec unit disk seen state
  local -a kept_up=()
  for i in "${!watched_up[@]}"; do
    rec=${watched_up[i]}
    read -r unit disk seen <<<"$rec"
    if observe_management "$unit"; then
      # A stop job queued: the barrier defers the resume whatever the unit's
      # report state; only a unit without a verdict yet joins `deferred` - one
      # the run already reported (its start timed out or failed) would be named
      # by two sections for the same unit.
      already_verdicted "$unit" || deferred+=("$unit")
      watched_up=("${kept_up[@]}" "${watched_up[@]:i}")
      return 1
    fi
    state=$(systemctl is-active "$unit")
    if is_up "$state"; then
      kept_up+=("$unit $disk")
      continue
    fi
    # A start still in flight (a start/restart job, or `activating` - its own
    # restart, a propagated Requires= restart, or a start of this run whose client
    # timed out) is recovery already underway, never a completed stop's residue.
    # A unit the run already reported (timed out, failed) has its verdict and
    # stays on the list unjudged. One it never reported must not be left waiting
    # outside every bounded wait - the loop could exit green while the unit is
    # still not up: it joins the Restart= wait with the `joined` origin, whose
    # outcome ends the wait silently when it comes up and is reported as an
    # unresolved reading at the bound, never dropped.
    if [[ $state == activating || $odroid_job_kind == start || $odroid_job_kind == restart ]]; then
      if already_verdicted "$unit"; then
        kept_up+=("$rec")
        continue
      fi
      retrying+=("$unit $disk ${state:-unknown} $((waited + blocked)) joined")
      continue
    fi
    # A timed-out start whose job has since failed, on a unit never seen up: the
    # `timed_out` verdict stands and there is no stop to protect.
    [[ $seen == unseen && $state == failed ]] && continue
    # Down with no job: this unit now carries the ambiguity itself; from here the
    # retry set and the hold rules track it, not watched_up. A watched unit found
    # down opens a fresh wait window without using up any held start, so those
    # rounds are capped: past the cap the run stops waiting (its single alert
    # must not be delayed without limit by out-of-phase crash-looping watched
    # units; see the unit file's comment) and reports the unit and every start
    # still held as held, never starts under the unresolved ambiguity.
    if ((watched_hold_rounds >= WATCHED_HOLD_ROUNDS)); then
      warn "$unit went down since the check ($state): possible completed stop; start held" \
        "(watched hold rounds exhausted): journalctl -u '$unit'"
      local hw_unit
      for hw_unit in "$unit" "${hold_wait[@]%% *}"; do
        if [[ -n $odroid_management_unit ]]; then deferred+=("$hw_unit"); else hold_deferred+=("$hw_unit"); fi
      done
      hold_wait=()
      watched_up=("${kept_up[@]}" "${watched_up[@]:i + 1}")
      return 1
    fi
    watched_hold_rounds=$((watched_hold_rounds + 1))
    odroid_held+=("$unit")
    warn "$unit went down since the check ($state): possible completed stop; later starts stay held"
    retrying+=("$unit $disk ${state:-unknown} $((waited + blocked)) held")
    # The units after this one were not examined yet: they keep their re-check in
    # the next resume round, exactly as the ones kept above it.
    watched_up=("${kept_up[@]}" "${watched_up[@]:i + 1}")
    return 1
  done
  # Every watched unit was re-examined: the ones still up stay on the list.
  watched_up=("${kept_up[@]}")
  # A unit reported down may have been stopped between polls (a stop of an
  # auto-restarting unit leaves no job to see): nothing is released behind it.
  for unit in "${failed[@]}"; do
    is_up "$(systemctl is-active "$unit")" || return 1
  done
  return 0
}

# resume_held: a held unit came back by itself, resolving its ambiguity - start the
# units that were held only because of it (a dependent's Requires= can no longer
# undo a stop, because no stop completed).
resume_held() {
  local unit disk state
  # Each entry leaves `hold_wait` as it is judged, so the verdicts of a later
  # re-check (round cap) cover only the starts still parked.
  while ((${#hold_wait[@]} > 0)); do
    read -r unit disk <<<"${hold_wait[0]}"
    # The same rules as recover: a management action latched since the hold began
    # (an operator stop seen by a poll, or by an earlier unit here) ends the resume,
    # and every inspection reads the job queue before the state.
    if [[ -n $odroid_management_unit ]]; then
      hold_wait=("${hold_wait[@]:1}")
      state=$(systemctl is-active "$unit")
      if is_up "$state"; then
        watch_up "$unit" "$disk"
        continue
      fi
      warn "$unit recovery deferred after management action on $odroid_management_unit"
      deferred+=("$unit")
      continue
    fi
    # Nothing is released under a watched unit's new ambiguity or a freshly latched
    # barrier. Checked before EVERY start: the previous one's client may have
    # blocked for minutes, and a stop that arrived or completed meanwhile makes
    # this start (its Requires= dependent) undo the operator's action.
    recheck_watched || return 0
    hold_wait=("${hold_wait[@]:1}")
    if observe_management "$unit"; then
      deferred+=("$unit")
      continue
    fi
    state=$(systemctl is-active "$unit")
    if is_up "$state"; then
      watch_up "$unit" "$disk"
      continue
    fi
    # The bare-`deactivating` rule of recover applies here too: this unit may have
    # entered its own cleanup (or a stop arrived) while the previous hold was
    # waited out. Never start on it - it joins the wait and re-holds the rest.
    if [[ $state == deactivating && -z $odroid_job_kind ]]; then
      odroid_held+=("$unit")
      warn "$unit is deactivating with no job: waiting it out, later starts stay held"
      retrying+=("$unit $disk ${state:-unknown} $((waited + blocked)) held")
      return 0
    fi
    # A start already in flight is only waited on, as in recover.
    if [[ $state == activating || $odroid_job_kind == start || $odroid_job_kind == restart ]]; then
      if $DRY_RUN; then
        info "[dry-run] $unit ($disk) has a job running — would wait for it"
      else
        retrying+=("$unit $disk ${state:-unknown} $((waited + blocked)) joined")
      fi
      continue
    fi
    if $DRY_RUN; then
      info "[dry-run] would start $unit ($disk; now $state), its start had been held"
      started+=("$unit")
      continue
    fi
    odroid_missed_starts+=("$unit")
    if start_unit "$unit"; then
      warn "started $unit ($disk) — it was $state, the disk's unit chain missed it (its start had been held)"
      started+=("$unit")
      # From now on its stop is as invisible as the ones the re-check guards.
      watch_up "$unit" "$disk"
    else
      start_outcome_verdict "$unit" "$disk" "$state"
    fi
    # This resumed start may itself have produced a new ambiguous hold: the units
    # after it stay held, and the next resume round judges them.
    ((${#odroid_held[@]} == 0)) || return 0
  done
}

# lift_hold <unit>: remove the unit's start hold if it holds one; succeeds when it did.
lift_hold() {
  local drop=$1 h
  local -a kept=()
  local found=false
  for h in "${odroid_held[@]}"; do
    if [[ $h == "$drop" ]]; then found=true; else kept+=("$h"); fi
  done
  odroid_held=("${kept[@]}")
  $found
}

# drop_missed_credit <unit>: forget that this run requested the unit's missed start
# (the request was refused or canceled - its later coming-up is not this run's doing).
drop_missed_credit() {
  local drop=$1 m
  local -a kept=()
  for m in "${odroid_missed_starts[@]}"; do [[ $m != "$drop" ]] && kept+=("$m"); done
  odroid_missed_starts=("${kept[@]}")
}

# retry_done <record>: one look at a `retrying` unit. Succeeds once its fate is known -
# up (and, if this run's start had been what the chain missed, reported as started),
# settled down (reported failed, or held when the unit entered the wait through the
# ambiguous bare-`deactivating` reading), or deferred to a management job; fails while
# its Restart= still has time or the reading is transient. Jobs are read first, so a
# job that runs and ends between the two reads shows up in the state.
retry_done() {
  local unit disk was since missed now moving
  read -r unit disk was since missed <<<"$1"
  read_unit_job "$unit"
  # `is-active` exits non-zero for every non-active state but still prints it;
  # only an empty reading means the query itself failed. That reads as transient
  # below (the unknown-state rule), never as a final verdict.
  now=$(systemctl is-active "$unit") || true
  if is_management_job; then
    # A stop-family job, even on a unit that still reads active (its stop waits
    # behind an ordered dependent): a management action, exactly as recover defers
    # the same reading at the first check. Its stop must not be waited out or
    # undone. The barrier is the same one observe_management latches; with the
    # units of a disk all started or waiting by the time a poll sees this, it
    # guards later start requests too.
    odroid_management_unit=$unit
    warn "$unit recovery deferred during the Restart= wait: job=$odroid_job_kind"
    deferred+=("$unit")
    return 0
  fi
  if is_up "$now"; then
    # Reported normally even under a management barrier: the unit is up, its outcome
    # stands - exactly as recover reports an up unit while the barrier is latched.
    info "$unit ($disk) came up during the Restart= wait: its restart retried"
    # Coming back resolves a bare-deactivating ambiguity on THIS unit (no stop
    # completed): the starts held on it may go through, whatever kind of record
    # the unit entered the wait with.
    if lift_hold "$unit"; then info "start hold on $unit lifted: it came back by itself"; fi
    if [[ $missed == true ]]; then
      warn "started $unit ($disk) — it was $was with no job, the disk's unit chain missed it"
      started+=("$unit")
    fi
    # Its later stop is invisible to the polls like any watched unit's: keep it on
    # that list so resume_held re-inspects it before releasing held starts.
    watch_up "$unit" "$disk"
    return 0
  fi
  # Still on its way: activating (with its Restart= auto-restart wait), deactivating
  # (a failed retry cleaning up before the next attempt), a queued start/restart
  # job, or a reading systemctl does not define for the unit's lifecycle
  # (an empty or failed query, `refreshing`, `maintenance`) - a transient query
  # error must not become a final verdict. A `restart` job is not a management
  # action: on systemd 254+ a unit's own auto-restart queues a start job, and a
  # dependency's restart arrives here as a propagated restart job (Requires=) -
  # waiting the unit out still reports the outcome of whichever restart wins,
  # bounded by RESTART_WAIT_SEC.
  moving=false
  [[ -n $odroid_job_kind || $now == activating || $now == deactivating ]] && moving=true
  if [[ $now != active && $now != reloading && $now != inactive && $now != failed &&
    $now != activating && $now != deactivating ]]; then
    moving=true
  fi
  if $moving; then
    if [[ -n $odroid_management_unit ]]; then
      # A management action was observed this run: no restart is waited for any more,
      # the auto-restart must not undo the operator's action nor delay the alert after
      # a stop they chose. Only units still moving lose the wait - one whose Restart=
      # has already settled has a known outcome and is reported as failed below.
      warn "$unit Restart= wait not continued: management action on $odroid_management_unit"
      deferred+=("$unit")
      return 0
    fi
    if ((waited + blocked - since >= RESTART_WAIT_SEC)); then
      if [[ $missed == held ]]; then
        # The unit entered the wait through the ambiguous bare-`deactivating`
        # reading; reporting "could not start" would claim a verdict this reading
        # does not have - the unit may never have been requested at all, or its
        # request may predate the ambiguity. The ambiguity stayed unresolved;
        # report the hold (an incomplete outcome, never silence). A `joined` unit
        # is different: the run saw the chain's own start not bring it up, which
        # is an outcome to report plainly (the failed branch below).
        warn "$unit ($disk) is still $now after the ${RESTART_WAIT_SEC}s wait and the" \
          "reading stayed unresolved: start held"
        hold_deferred+=("$unit")
        return 0
      fi
      if [[ $missed == joined ]]; then
        err "$unit ($disk) is still $now after the chain's own start and the" \
          "${RESTART_WAIT_SEC}s wait: journalctl -u '$unit'"
      else
        err "could not start $unit ($disk), it was $was and is still $now after the" \
          "${RESTART_WAIT_SEC}s Restart= wait: journalctl -u '$unit'"
      fi
    else
      return 1
    fi
  else
    if [[ $missed == joined ]]; then
      # The unit this run only joined (the chain's own start was in flight when
      # this run saw it) is at rest down now: that start did not bring it up. The
      # run never requested a start for it, so the wording says what was observed.
      err "$unit ($disk) rests ${now:-unknown} after the chain's own start: it did not" \
        "bring the unit up: journalctl -u '$unit'"
      failed+=("$unit")
      return 0
    fi
    if [[ $missed == held ]]; then
      if [[ -n $odroid_management_unit ]]; then
        # Nothing can be started any more, so the hold has nothing left to wait for.
        warn "$unit wait not continued: management action on $odroid_management_unit"
        deferred+=("$unit")
        return 0
      fi
      # At rest with no job after an ambiguous entry: a completed stop leaves
      # `inactive`, and so does a unit's own cleanup whose `Restart=` had already
      # started when the bare `deactivating` was read - a `Restart=on-failure` unit
      # rests `inactive` while it waits out its `RestartSec`, and coming back after
      # that delay is the reading that would disprove the stop. So a resting
      # ambiguous reading is only FINAL at the wait's bound: before it, keep the
      # record (return 1) and the hold stands; when the unit comes back, the up
      # branch above lifts the hold and the starts held on it are released. At the
      # bound the ambiguity stays unresolved: report the hold honestly, and the
      # hold stays in place so the units held on it are reported too.
      if ((waited + blocked - since < RESTART_WAIT_SEC)); then
        info "$unit rests ${now:-unknown} with no job; the hold it carries stays until its" \
          "${RESTART_WAIT_SEC}s bound: later starts stay held"
        return 1
      fi
      warn "$unit ($disk) settled to ${now:-unknown} with no job after the ${RESTART_WAIT_SEC}s" \
        "wait: possible completed stop; start held: journalctl -u '$unit'"
      hold_deferred+=("$unit")
      return 0
    fi
    # At rest with no job: `failed` may be a Restart= that gave up; `inactive` here
    # is a start job that failed on a dependency (a dependency failure leaves the
    # unit dead, not failed) or a stop invisible between polls. Reported as a start
    # that would not come up - nothing here can tell them apart, and claiming a
    # stop nobody ran would send the operator looking for one. recheck_watched
    # still releases no held start while such a unit stays down.
    err "could not start $unit ($disk), it was $was and is now ${now:-unknown}: journalctl -u '$unit'"
  fi
  failed+=("$unit")
}

# check_retries: one look at every `retrying` unit; keeps those whose Restart= still has
# time. The list is rebuilt from the judged records first, so a record another verdict
# appended during the pass (a watched unit that went down joins the wait during a
# resume, and resume_held's starts add records) survives.
check_retries() {
  local rec
  local -a old=("${retrying[@]}")
  retrying=()
  for rec in "${old[@]}"; do
    retry_done "$rec" || retrying+=("$rec")
  done
}

pending=(wd500)
# Seconds of polling, shared by the disk wait (WAIT_SEC) and the retry waits
# (RESTART_WAIT_SEC, from each failed start, which also count `blocked`: seconds spent in
# `systemctl start`); the settle wait has its own SETTLE_SEC. A missing disk is looked for
# until the retries are over too: one that shows up meanwhile is recovered, not reported
# missing.
waited=0
blocked=0
settled=false
while :; do
  still=()
  for disk in "${pending[@]}"; do
    if [[ -e "$BY_UUID_DIR/${uuid_of[$disk]}" ]]; then
      # At boot the chain's jobs may still be queued; wait for the boot transaction once
      # so they are judged by their outcome. Later jobs are joined in recover().
      if ! $settled; then
        timeout --signal=KILL "$SETTLE_SEC" systemctl is-system-running --wait >/dev/null
        settled=true
      fi
      info "$disk is present (/dev/disk/by-uuid/${uuid_of[$disk]})"
      recover "$disk"
    else
      still+=("$disk")
    fi
  done
  pending=("${still[@]}")
  # Judged after the disk recovery so a unit already up again when its failed start
  # returned settles in this pass, before any poll.
  check_retries
  # While a hold is waited out, the parked starts are watched too (their up/down
  # history during the hold is what the release checks later need).
  if ((${#odroid_held[@]} > 0)) && ((${#hold_wait[@]} > 0)); then
    poll_holds
  fi
  # A held unit came back by itself: the ambiguity was only its cleanup. Start what
  # was held on it (after check_retries rebuilt `retrying`, so new records survive).
  if ((${#odroid_held[@]} == 0)) && ((${#hold_wait[@]} > 0)); then
    resume_held
  fi
  if ((${#retrying[@]} == 0)) && ((${#pending[@]} == 0 || waited >= WAIT_SEC)); then break; fi
  poll_wait=$POLL_SEC
  # Defensive: never poll past the disk deadline while a disk is still pending (with
  # several disks one of them could still be missing while another one's retry runs).
  if ((${#pending[@]} > 0)) && ((waited < WAIT_SEC)) && ((poll_wait > WAIT_SEC - waited)); then
    poll_wait=$((WAIT_SEC - waited))
  fi
  sleep "$poll_wait"
  waited=$((waited + poll_wait))
done

down=()
for disk in "${pending[@]}"; do
  missing+=("$disk (${uuid_of[$disk]})")
  units_of "$disk" down
  unstarted+=("${down[@]}")
  err "$disk never appeared: no /dev/disk/by-uuid/${uuid_of[$disk]} after ${waited}s"
done

# A hold that never resolved (the held unit never came back up by itself): the
# possibility of a completed stop was never disproved, so those starts were never
# requested. When this run did observe a stop, the honest section is the
# management-action one; the "settled as a completed stop" wording is only for the
# holds no reading ever confirmed or resolved.
if ((${#hold_wait[@]} > 0)); then
  for rec in "${hold_wait[@]}"; do
    read -r unit _ <<<"$rec"
    if [[ -n $odroid_management_unit ]]; then
      deferred+=("$unit")
    else
      hold_deferred+=("$unit")
    fi
  done
fi

# Safety sweep: the watched list holds every unit this run saw up, and only a
# resume round re-reads it. A unit that fell again between being seen up and the
# end of the run (a crash, or a stop nobody could see) would otherwise vanish
# from the report. Re-read every still-watched unit nobody reported, once. The
# only thing the run can say about such a unit is that it went down after this
# run saw it up - a crash and an invisible completed stop cannot be told apart
# here, so it gets its own honest section, never the hold's or the management
# one unless its own reading shows a management job.
if ((${#watched_up[@]} > 0)); then
  for rec in "${watched_up[@]}"; do
    read -r unit _ <<<"$rec"
    already_verdicted "$unit" && continue
    read_unit_job "$unit"
    state=$(systemctl is-active "$unit")
    if is_management_job; then
      warn "$unit under a ${odroid_job_kind} job at the end of the run: deferred"
      deferred+=("$unit")
    elif ! is_up "$state" && [[ $state != activating && $odroid_job_kind != start &&
      $odroid_job_kind != restart ]]; then
      # Down or still settling toward down with no start in flight. `deactivating`
      # counts: at the end of the run nothing is left to wait for, and it is what
      # a killed or just-stopped unit rests at. A unit this run reported as
      # started fell after its own start - still the run's last known word about
      # it, and the alert must not claim the opposite.
      if [[ " ${started[*]} " == *" $unit "* ]]; then
        warn "$unit went down again after this run started it ($state)"
      else
        warn "$unit went down after this run saw it up ($state): no start of this run behind it"
      fi
      unresolved+=("$unit")
    fi
  done
fi

# Truth pass: a deferred unit may be up by now - its own restart, the chain's job, or
# the operator's own restart brought it back. Report it as it is, not as deferred;
# but one that still has a stop-family job queued really is under a management action.
if ((${#deferred[@]} > 0)); then
  left=()
  for unit in "${deferred[@]}"; do
    read_unit_job "$unit"
    if is_management_job; then
      left+=("$unit")
    elif is_up "$(systemctl is-active "$unit")"; then
      # A unit whose chain-missed start this run requested came up: that request
      # was the recovery the chain missed - report it as started, not dropped.
      found=false
      for missed in "${odroid_missed_starts[@]}"; do
        [[ $missed == "$unit" ]] && found=true && break
      done
      if $found; then
        # The success may already be in `started` (started successfully, then a
        # stop job deferred it, now up again): report the start once.
        already=false
        for s in "${started[@]}"; do [[ $s == "$unit" ]] && already=true && break; done
        if $already; then
          info "$unit is up by the end of the run — already reported as started"
        else
          warn "started $unit — the disk's unit chain missed it; it came up after this run's start request"
          started+=("$unit")
        fi
      else
        info "$unit is up by the end of the run — not reported as deferred"
      fi
    else
      left+=("$unit")
    fi
  done
  deferred=("${left[@]}")
fi

# The same for the units whose start was only ever held: one that is up with no job
# at the end needed nobody's help and is not reported; none of them was started by
# this run, so nothing is credited.
if ((${#hold_deferred[@]} > 0)); then
  left=()
  for unit in "${hold_deferred[@]}"; do
    read_unit_job "$unit"
    if is_management_job; then
      left+=("$unit")
    elif is_up "$(systemctl is-active "$unit")"; then
      info "$unit is up by the end of the run — the hold was never needed"
    else
      left+=("$unit")
    fi
  done
  hold_deferred=("${left[@]}")
fi

incomplete=$((${#failed[@]} + ${#timed_out[@]} + ${#budget_exhausted[@]} +
  ${#deferred[@]} + ${#hold_deferred[@]} + ${#unresolved[@]}))
if ((${#missing[@]} == 0 && incomplete == 0 && ${#started[@]} == 0)); then
  info "all disks present and every unit on them active — nothing to do"
  exit 0
fi

msg=""
if ((${#missing[@]} > 0)); then
  msg+="🚨 $HOST: USB disk did not appear at boot (waited ${waited}s): ${missing[*]}."
  msg+=$'\n'"Down until it does: ${unstarted[*]}"
  msg+=$'\n'"They start by themselves when it appears. To check afterwards: systemctl start odroid-disk-recover"
fi
if ((${#failed[@]} > 0)); then
  [[ -n "$msg" ]] && msg+=$'\n\n'
  msg+="🚨 $HOST: would not start after the disk appeared: ${failed[*]}"
fi
if ((${#timed_out[@]} > 0)); then
  [[ -n "$msg" ]] && msg+=$'\n\n'
  msg+="⚠️ $HOST: start wait timed out; service jobs were left untouched and may still be running: ${timed_out[*]}"
fi
if ((${#budget_exhausted[@]} > 0)); then
  [[ -n "$msg" ]] && msg+=$'\n\n'
  msg+="⚠️ $HOST: start not requested because the shared budget was exhausted: ${budget_exhausted[*]}"
fi
if ((${#deferred[@]} > 0)); then
  [[ -n "$msg" ]] && msg+=$'\n\n'
  msg+="⚠️ $HOST: recovery deferred after a management action was observed: ${deferred[*]}"
fi
if ((${#hold_deferred[@]} > 0)); then
  [[ -n "$msg" ]] && msg+=$'\n\n'
  msg+="⚠️ $HOST: start held — a unit settled or stayed down exactly as a completed stop would leave it, and the guard never starts on that reading: ${hold_deferred[*]}"
fi
if ((${#unresolved[@]} > 0)); then
  [[ -n "$msg" ]] && msg+=$'\n\n'
  msg+="⚠️ $HOST: went down again after this run saw them up (a crash or a stop — the journal tells which): ${unresolved[*]}"
fi
if ((${#started[@]} > 0)); then
  [[ -n "$msg" ]] && msg+=$'\n\n'
  if $DRY_RUN; then
    msg+="⚠️ $HOST: down with nothing starting them, would start: ${started[*]}"
  else
    msg+="⚠️ $HOST: the disk's unit chain missed these, started them: ${started[*]}"
  fi
fi
# One pointer for the outcome sections: the journal names every unit this run touched.
if ((incomplete > 0)) || { ((${#started[@]} > 0)) && ! $DRY_RUN; }; then
  msg+=$'\n'"journalctl -b -u odroid-disk-recover"
fi
alerted=true
send_alert "$msg" || alerted=false

# A lost alert fails the unit too: after a recovery it is the only signal left.
if ((${#missing[@]} == 0 && incomplete == 0)) && $alerted; then
  exit 0
fi
exit 1
