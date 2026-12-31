#!/usr/bin/env bash
# Fails while the ODROID is under sustained resource pressure. Run by ha-resource-check.timer (user units of
# ultra). A failed run is what service-failover-scan on the PC looks for: it starts one repair session (at most one
# per 12 h) and sends nothing to the owner. A later healthy run clears the failed state.
#
# Only trouble that lasts counts: an episode that is over before the PC looks needs no repair. Busy cores with nothing
# waiting for them are work, not a fault (HA still shows its own dashboard notification for high CPU).
#
# Repairing it: find what is using memory or disk IO (`ps`, `docker stats`, /proc/*/status VmSwap, /proc/pressure)
# and fix that service's limits or schedule in its repository. Do not reboot the host and do not raise these limits
# to silence the check. RESOURCE_CHECK_TEST=1 fails on purpose (drill: no action needed, say so and end).
set -u

proc=${PROC_DIR:-/proc}
io_max=${IO_FULL_MAX:-30}
io_some_max=${IO_SOME_MAX:-40}
mem_max=${MEM_FULL_MAX:-20}
mem_some_max=${MEM_SOME_MAX:-50}
swap_max=${SWAP_USED_MAX:-90}
load_max=${LOAD_MAX:-8}
cpu_max=${CPU_SOME_MAX:-60}

# the lower of the 1 and 5 minute averages: high only when the stall has lasted AND is still going on (avg300 alone stays
# high for minutes after it ended)
psi() { awk -v kind="$2" '$1==kind { sub("avg60=","",$3); sub("avg300=","",$4); print ($3+0 < $4+0) ? $3 : $4 }' "$proc/pressure/$1" 2>/dev/null; }
over() { awk -v a="$1" -v b="$2" 'BEGIN { exit !(a+0 > b+0) }'; }

io=$(psi io full)
io_some=$(psi io some)   # one service (Home Assistant) can wait on the disk while others still run
mem=$(psi memory full)
mem_some=$(psi memory some)
cpu=$(psi cpu some)   # tasks waiting for a core: the load average misses a busy board that stays under its limit
swap=$(awk '/^SwapTotal:/ { t=$2; seen=1 } /^SwapFree:/ { f=$2 } END { if (seen) printf "%.1f", t ? (t-f)*100/t : 0 }' "$proc/meminfo" 2>/dev/null)
# the lower of the 1 and 5 minute averages, as above: load15 stays high long after a backlog has cleared
load=$(awk '{ print ($1+0 < $2+0) ? $1 : $2 }' "$proc/loadavg" 2>/dev/null)

bad=()
# a reading that is missing is not a healthy one
for reading in "mem_some=$mem_some" "io=$io" "io_some=$io_some" "memory=$mem" "swap=$swap" "load=$load" "cpu=$cpu"; do
  [[ "${reading#*=}" =~ ^[0-9]+([.][0-9]+)?$ ]] || bad+=("cannot read ${reading%%=*}")
done
[ "${RESOURCE_CHECK_TEST:-0}" = 1 ] && bad+=("test alert (drill)")
over "$io" "$io_max" && bad+=("IO stalled ${io}% for 5 min and still (limit ${io_max})")
over "$io_some" "$io_some_max" && bad+=("some task waited on IO ${io_some}% for 5 min and still (limit ${io_some_max})")
over "$mem" "$mem_max" && bad+=("memory stalled ${mem}% for 5 min and still (limit ${mem_max})")
# cold pages stay in swap long after a spike: a full swap is a fault only while something still waits for memory
over "$swap" "$swap_max" && over "$mem_some" "${SWAP_MEM_MIN:-5}" && bad+=("swap ${swap}% used while memory stalls (limit ${swap_max})")
over "$mem_some" "$mem_some_max" && bad+=("some task waited on memory ${mem_some}% for 5 min and still (limit ${mem_some_max})")
over "$load" "$load_max" && bad+=("load ${load} for 5 min and still (limit ${load_max})")
over "$cpu" "$cpu_max" && bad+=("tasks waited for a CPU ${cpu}% for 5 min and still (limit ${cpu_max})")

echo "io_full=$io io_some=$io_some mem_some=$mem_some mem_full=$mem swap_used=$swap load=$load cpu_some=$cpu"
[ "${#bad[@]}" -eq 0 ] && exit 0
printf 'resource alert: %s\n' "${bad[@]}" >&2
exit 1
