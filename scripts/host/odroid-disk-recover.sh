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
# it - start it, log a warning and report it. A failed start is judged only after the unit
# had RESTART_WAIT_SEC to come up through its own Restart=. On a normal boot everything is
# active and the run changes nothing, so it is safe to re-run any time (`systemctl start
# odroid-disk-recover`). A disk that never appears, a unit that will not start, or an alert
# that cannot be delivered: logged at err, exit 1 (the unit then shows in `systemctl --failed`).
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
#                   or a restarting unit                       (default: 5)
#   RESTART_WAIT_SEC  shared wait for Restart= after failed starts (default: 600)
#   SETTLE_SEC      max wait for the boot transaction to end   (default: 600)
#   START_TIMEOUT_SEC  per-client start wait, seconds          (default: 600)
#   START_BUDGET_SEC   shared start-wait budget, seconds       (default: 900)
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
  return "$odroid_log_status"
}
printf '%s start log=%s\n' "$(date -Is)" "$odroid_log_file"
trap 'odroid_log_finish' EXIT
# <<< odroid-disk-recover private run log <<<

WD500_UUID="${WD500_UUID:-83c5bd3c-2cfa-494e-b0a5-17d3c92d0925}"
WAIT_SEC="${WAIT_SEC:-900}"
POLL_SEC="${POLL_SEC:-5}"
# Covers ha-compose's longest retry delay (RestartMaxDelaySec, 5 min) plus a whole start
# (TimeoutStartSec, 300 s); longer would only delay the alert for a unit that is down.
RESTART_WAIT_SEC="${RESTART_WAIT_SEC:-600}"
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
# avoid shell-arithmetic overflow. The shared clock starts at the first real start.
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
odroid_start_deadline=0
odroid_start_outcome=failed
odroid_job_kind=
odroid_management_unit=

started=()  # units the boot left down and this run brought up
failed=()   # units whose start failed or stayed inactive
timed_out=() # client deadline expired; manager job outcome remains unknown
budget_exhausted=() # no start requested because the shared deadline was reached
deferred=() # administrator stop or another non-start job is left intact
missing=()  # "<disk> (<uuid>)" that never appeared
unstarted=() # units left down because their disk is missing
declare -A missed=() # unit -> state, for units that had no job when this run started them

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

# list-jobs has one job per unit; only a start is eligible to be joined.
read_unit_job() {
  local unit=$1 jobs _id _name _state
  odroid_job_kind=
  jobs=$(systemctl list-jobs --no-legend --plain "$unit") || return 1
  read -r _id _name odroid_job_kind _state <<< "$jobs" || true
}

# Every observed management state, including post-start checks, latches the same
# run-wide barrier. Call in the current shell so that state survives the helper.
observe_management() {
  local unit=$1 state=$2
  read_unit_job "$unit"
  if [[ $state == deactivating || ( -n $odroid_job_kind && $odroid_job_kind != start ) ]]; then
    odroid_management_unit=$unit
    odroid_start_outcome=deferred
    warn "$unit recovery deferred: state=$state job=${odroid_job_kind:-none}"
    return 0
  fi
  return 1
}

# A condition-skipped start returns success but leaves the unit inactive.
start_unit() {
  local unit=$1 state remaining limit status uptime _idle now
  odroid_start_outcome=failed
  # Kernel uptime is monotonic across wall-clock corrections during early boot.
  if ! read -r uptime _idle < /proc/uptime || [[ ! $uptime =~ ^[0-9]+[.][0-9]+$ ]]; then
    err "cannot read kernel uptime before $unit; no new start requested"
    return 1
  fi
  now=$((10#${uptime%%.*}))
  if ((odroid_start_deadline == 0)); then
    odroid_start_deadline=$((now + START_BUDGET_SEC))
  fi
  remaining=$((odroid_start_deadline - now))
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
  if timeout --signal=KILL "$limit" systemctl start "$unit" --job-mode=fail; then
    :
  else
    status=$?
    if [[ $status == 124 || $status == 137 ]]; then
      odroid_start_outcome=timeout
      err "$unit start timed out after ${limit}s; service job outcome unknown, no cancellation requested"
    else
      # A stop can arrive after the earlier inspection. Preserve it and make the
      # deferral explicit when it is still observable; never retry with replace.
      state=$(systemctl is-active "$unit")
      observe_management "$unit" "$state" || true
    fi
    return 1
  fi
  state=$(systemctl is-active "$unit")
  observe_management "$unit" "$state" && return 1
  [[ $state == active || $state == reloading ]] && return 0
  err "$unit remains $state after start; unit conditions are unchanged"
  return 1
}

recover() {
  local disk=$1 unit state
  local -a units
  units_of "$disk" units
  for unit in "${units[@]}"; do
    state=$(systemctl is-active "$unit")
    # A completed stop no longer conflicts with fail mode. Remember management
    # actions observed in this run so a dependent start cannot undo them later.
    if [[ -n $odroid_management_unit ]]; then
      [[ $state == active || $state == reloading ]] && continue
      warn "$unit recovery deferred after management action on $odroid_management_unit"
      deferred+=("$unit")
      continue
    fi
    if observe_management "$unit" "$state"; then
      deferred+=("$unit")
      continue
    fi
    # Inspect jobs even for an active unit: its stop may already be queued.
    # With no such job, active/reloading units need no recovery request.
    [[ $state == active || $state == reloading ]] && continue
    if [[ $state == activating || $odroid_job_kind == start ]]; then
      # Join compatible starts; fail mode also preserves a stop queued after the
      # inspection. Restart-policy recovery after a failed start is separate work.
      if $DRY_RUN; then
        info "[dry-run] $unit ($disk) has a job running — would wait for it"
        continue
      fi
      start_unit "$unit" && continue
    else
      if $DRY_RUN; then
        info "[dry-run] would start $unit ($disk; now $state)"
        started+=("$unit")
        continue
      fi
      missed[$unit]=$state
      if start_unit "$unit"; then
        warn "started $unit ($disk) — it was $state with no job, the disk's unit chain missed it"
        started+=("$unit")
        continue
      fi
    fi
    case $odroid_start_outcome in
      timeout) timed_out+=("$unit") ;;
      budget) budget_exhausted+=("$unit") ;;
      deferred) deferred+=("$unit") ;;
      *)
        warn "start of $unit ($disk) failed, it was $state"
        failed+=("$unit")
        ;;
    esac
  done
}

# A failed start job is not the unit's last word while its Restart= is still at it: a boot's
# first ha-compose job can fail and a retry bring the unit up a minute later. Watches all of
# `failed` in one shared window and keeps there only what stays down. It only looks: nothing
# is started or stopped, so an administrator's stop is never undone; one seen here is
# reported as deferred. A unit counts as up only when two polls in a row see the same run
# of it: one that comes up and dies again must still alert. Every poll is a full step
# apart, so the window ends on the first poll at or past it, and a unit first seen up
# there gets its second look one step later.
await_restarts() {
  local unit state run waited=0
  local step=$((POLL_SEC < RESTART_WAIT_SEC ? POLL_SEC : RESTART_WAIT_SEC))
  local -A seen_up=()
  local -a watching=("${failed[@]}") left
  failed=()
  while :; do
    left=()
    for unit in "${watching[@]}"; do
      # Jobs first: one that runs and ends between the two reads shows up in the state.
      read_unit_job "$unit"
      state=$(systemctl is-active "$unit")
      # A stop in flight, or one that ran between two looks at a running unit. Inactive
      # with a job queued is the middle of a restart: keep watching.
      if [[ $odroid_job_kind == stop ||
        ($state == inactive && -z $odroid_job_kind && -n ${seen_up[$unit]:-}) ]]; then
        warn "$unit recovery deferred: state=$state job=${odroid_job_kind:-none}"
        deferred+=("$unit")
      elif [[ $state == active || $state == reloading ]]; then
        # InvocationID changes on every start: a new one means it died in between.
        run=up:$(systemctl show --property=InvocationID --value "$unit")
        if [[ ${seen_up[$unit]:-} == "$run" ]]; then
          info "$unit came up after a failed start"
          if [[ -n ${missed[$unit]:-} ]]; then
            warn "started $unit — it was ${missed[$unit]} with no job, the disk's unit chain missed it"
            started+=("$unit")
          fi
        elif [[ -n ${seen_up[$unit]:-} ]] && ((waited >= RESTART_WAIT_SEC)); then
          err "could not start $unit, it keeps restarting after ${waited}s: journalctl -u '$unit'"
          failed+=("$unit")
        else
          seen_up[$unit]=$run
          left+=("$unit")
        fi
      else
        unset 'seen_up[$unit]'
        # activating includes the auto-restart delay; deactivating, a failed retry's cleanup.
        if [[ -z $odroid_job_kind && $state != activating && $state != deactivating ]]; then
          err "could not start $unit, it is $state: journalctl -u '$unit'"
          failed+=("$unit")
        elif ((waited >= RESTART_WAIT_SEC)); then
          err "could not start $unit, it is still $state after ${waited}s: journalctl -u '$unit'"
          failed+=("$unit")
        else
          left+=("$unit")
        fi
      fi
    done
    ((${#left[@]} > 0)) || break
    watching=("${left[@]}")
    sleep "$step"
    waited=$((waited + step))
  done
}

pending=(wd500)
waited=0 # seconds spent polling for a missing disk; the settle wait has its own SETTLE_SEC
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
  ((${#pending[@]} == 0 || waited >= WAIT_SEC)) && break
  poll_wait=$POLL_SEC
  ((poll_wait > WAIT_SEC - waited)) && poll_wait=$((WAIT_SEC - waited))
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

((${#failed[@]} == 0)) || await_restarts

incomplete=$((${#failed[@]} + ${#timed_out[@]} + ${#budget_exhausted[@]} + ${#deferred[@]}))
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
  msg+="⚠️ $HOST: recovery deferred after a stop or other non-start job was observed: ${deferred[*]}"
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
