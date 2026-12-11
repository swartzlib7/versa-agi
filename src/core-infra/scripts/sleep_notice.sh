#!/usr/bin/env bash
# ─────────────────────────────────────────────────────
# Versa AGi — sleep notice
#
# ExecStart of versa-agi-sleep-notice.service (state_host_services.md §1.6.6).
# The desktop starts that unit once when the person at the computer asked for
# sleep and Versa AGi's sleep hold is in the way. Every agent in a cycle is
# asked to pause: stop at the next safe point, write its handover, end the
# cycle. The hold ends with the last cycle and the computer sleeps. While the
# sleep is wanted, Lifeline starts no new cycle.
#
# It only asks. It stops no agent and it does not put the computer to sleep.
#
# Installed to /usr/local/lib/versa-agi/sleep_notice.sh by
# scripts/sleep_hold.sh (install_sleep_notice).
#
# The VERSA_* variables below exist for the tests.
# ─────────────────────────────────────────────────────

set -u

STATE_DIR="${VERSA_STATE_DIR:-/var/lib/versa-agi}"
LOG_FILE="${VERSA_LIFELINE_LOG:-/var/log/versa-agi-lifeline.log}"
AGICTL_BIN="${VERSA_AGICTL_BIN:-/usr/local/bin/agictl}"
PGREP_BIN="${VERSA_PGREP_BIN:-pgrep}"
# The harness's own Python process, as the shutdown guard reads it.
HARNESS_PATTERN='^[^ ]*python[0-9.]* -m harness\.agent_harness --agent '
FLAG="${STATE_DIR}/sleep_wanted"

log() {
  printf '[%s] [SLEEP-NOTICE] %s\n' "$(date '+%Y-%m-%dT%H:%M:%S%z')" "$*" >> "${LOG_FILE}" 2>/dev/null || true
}

# Seconds this computer has spent asleep since it booted. Lifeline compares
# it with the figure in the flag to see that the computer has slept and woken.
suspended_seconds() {
  if [ -n "${VERSA_SUSPENDED_FILE:-}" ]; then
    cat "${VERSA_SUSPENDED_FILE}"
    return
  fi
  python3 -c 'import time; print(int(time.clock_gettime(time.CLOCK_BOOTTIME) - time.clock_gettime(time.CLOCK_MONOTONIC)))' 2>/dev/null || echo 0
}

running_agents() {
  "${PGREP_BIN}" -af "${HARNESS_PATTERN}" 2>/dev/null \
    | sed -nE "s/^[0-9]+ [^ ]*python[0-9.]* -m harness\.agent_harness --agent '?([A-Za-z0-9][A-Za-z0-9_-]*)'?( .*)?$/\1/p" | sort -u
}

# Lifeline starts no agent while this flag stands (lifeline.sh, "Sleep wanted").
printf '%s %s\n' "$(date +%s)" "$(suspended_seconds)" > "${FLAG}" 2>/dev/null || true
chmod 644 "${FLAG}" 2>/dev/null || true

AGENTS=$(running_agents)
if [ -z "${AGENTS}" ]; then
  log "SLEEP: a sleep is wanted — no agent is in a cycle"
  exit 0
fi

log "SLEEP: a sleep is wanted — asking $(printf '%s\n' "${AGENTS}" | paste -sd' ' -) to pause and hand over"
for agent in ${AGENTS}; do
  "${AGICTL_BIN}" agent chat-close "${agent}" --reason sleep > /dev/null 2>&1 \
    || log "SLEEP: ${agent} could not be asked to pause"
done
exit 0
