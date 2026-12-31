#!/usr/bin/env bash
# uxplay registers with Avahi through the dns_sd compatibility library and never reads the answers, so the system
# dbus-daemon queues every Avahi signal for it (8 days: about 800 MB on a 4 GB board). Ending the idle receiver
# drops the queue; ha-airplay.service (Restart=on-failure) starts it again. Run at night by ha-airplay-recycle.timer,
# a user timer of the user the receiver runs as, so no root is needed.
set -u

# only the child of the service's supervisor, never another uxplay of this user
main=$(systemctl show ha-airplay.service -p MainPID --value) || exit 1
[ "${main:-0}" -gt 0 ] || exit 0   # not running: nothing queued
pid=$(pgrep -x -P "$main" uxplay) || exit 0

# idle twice, a minute apart: video playback over HLS can be between connections for a moment
for look in 1 2; do
  [ "$look" = 1 ] || sleep "${RECYCLE_GAP_S:-60}"
  # -p names only our own processes, which is what uxplay is; unknown socket state is not idle
  sockets=$(ss -Htnp state established) || { echo "cannot list sockets, not restarting" >&2; exit 1; }
  if grep -q "pid=$pid," <<<"$sockets"; then
    echo "AirPlay session in progress, not restarting"
    exit 0
  fi
done
kill "$pid"
