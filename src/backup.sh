#!/bin/bash
# ─────────────────────────────────────────────────────
# Versa AGi — System Backup
#
# ⛔ MANIFEST: This script is governed by:
#    design/spec/state/state_backup_restore.md (§1.2 to §1.5)
#    All capture/exclude changes MUST be reflected there first.
#
# Creates a complete system-level backup of all Versa AGi
# infrastructure, enabling hardware migration without data loss.
#
# Captures entire directories with a global exclude list.
# Warns and aborts if any home directory exceeds 200MB (after excludes).
#
# POST-RESTORE: sudo ./setup.sh MUST be re-run to rebuild
# excluded platform-specific artifacts (venvs, models, deps).
#
# Usage:
#   sudo versa-agi-backup                           # Default output
#   sudo versa-agi-backup --output /path/backup.tar.gz
#   sudo versa-agi-backup --dry-run                 # Preview only
#   sudo versa-agi-backup --wait-minutes 30         # Give up if a cycle runs longer
#   sudo versa-agi-backup --keep-paused             # Moving to new hardware
#
# The backup stops Lifeline from starting agents, waits for the cycles that
# are running, and puts the schedule back as it found it when it exits:
# finished, failed or cut off. It never stops an agent.
#
# © 2026 VersaVoice AI LLC — Licensed under BSL-1.1
# ─────────────────────────────────────────────────────

set -euo pipefail

VERSION="2.0"

# ─── Global Exclude List ────────────────────────────
# See: design/spec/state/state_backup_restore.md §1.3 Global exclude list
# These patterns are excluded from ALL home directory captures.
GLOBAL_EXCLUDES=".ollama .gemini .cache .npm node_modules __pycache__ .local venv .vagrant .vagrant.d VirtualBox VMs"

# ─── Extra Excludes ─────────────────────────────────
# Operator-supplied paths/patterns to omit from the backup, seeded via
# repeatable --exclude flags and/or chosen interactively at the size gate.
# Merged with GLOBAL_EXCLUDES for both size calculation and capture.
EXTRA_EXCLUDES=""

# Echoes the effective exclude list (global + operator extras).
effective_excludes() {
  echo "${GLOBAL_EXCLUDES}${EXTRA_EXCLUDES:+ ${EXTRA_EXCLUDES}}"
}

# ─── Size Gate Threshold ────────────────────────────
SIZE_GATE_MB=200

# ─── UI Library ──────────────────────────────────────
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
UI_LIB="${SCRIPT_DIR}/core-infra/ui_lib.sh"
# Fallback: deployed location (when running from /usr/local/bin/)
[ ! -f "${UI_LIB}" ] && UI_LIB="/usr/local/lib/versa-agi/ui_lib.sh"
if [ -f "${UI_LIB}" ]; then
  source "${UI_LIB}"
else
  BOLD='\033[1m'
  DIM='\033[2m'
  RESET='\033[0m'
  RED='\033[0;31m'
  GREEN='\033[0;32m'
  YELLOW='\033[1;33m'
  CYAN='\033[0;36m'
  BCYAN='\033[1;36m'
  NC='\033[0m'
  info()  { echo -e "  ${CYAN}●${NC} $*"; }
  ok()    { echo -e "  ${GREEN}✓${NC} $*"; }
  warn()  { echo -e "  ${YELLOW}!${NC} $*"; }
  error() { echo -e "  ${RED}✗${NC} $*"; exit 1; }
  section() { echo -e "\n  ${BOLD}═══ $* ═══${RESET}\n"; }
  banner()  { echo -e "\n  ${BCYAN}${BOLD}V E R S A   A G i${RESET}  ${BCYAN}v${2:-1.0}${RESET}\n  ${DIM}Agentic General infrastructure${RESET}\n\n  ${DIM}─── ${BCYAN}${1:-Backup}${DIM} ──────────────────────────────────${RESET}\n"; }
fi

# ─── Root Check ─────────────────────────────────────
if [ "$(id -u)" -ne 0 ]; then
  error "This script must be run as root (sudo versa-agi-backup)"
fi

# ─── Parse Arguments ────────────────────────────────
OUTPUT_PATH=""
DRY_RUN=false
KEEP_PAUSED=false
WAIT_MINUTES=0

while [ $# -gt 0 ]; do
  case "$1" in
    --output|-o)  OUTPUT_PATH="$2"; shift 2 ;;
    --exclude|-x)
      if [ -z "${2:-}" ]; then echo "--exclude requires a path or pattern"; exit 1; fi
      EXTRA_EXCLUDES="${EXTRA_EXCLUDES:+${EXTRA_EXCLUDES} }$2"; shift 2 ;;
    --dry-run)    DRY_RUN=true; shift ;;
    --keep-paused) KEEP_PAUSED=true; shift ;;
    --wait-minutes)
      case "${2:-}" in
        ''|*[!0-9]*) echo "--wait-minutes requires a whole number of minutes"; exit 1 ;;
      esac
      WAIT_MINUTES="$2"; shift 2 ;;
    --help|-h)
      echo "Usage: sudo versa-agi-backup [--output /path/backup.tar.gz] [--exclude PATTERN]... [--dry-run]"
      echo "                             [--wait-minutes N] [--keep-paused]"
      echo ""
      echo "  --output, -o    Output archive path (default: ~/versa-agi-backup-TIMESTAMP.tar.gz)"
      echo "  --exclude, -x   Path or pattern to omit from the backup (repeatable). Applied to both"
      echo "                  the size-gate calculation and the captured archive. e.g. -x Downloads -x '*.iso'"
      echo "  --dry-run       Preview what would be captured without creating archive"
      echo "  --wait-minutes  Minutes to wait for running agent cycles before the backup gives up."
      echo "                  Default 0: wait until they end (a cycle's own time limit ends it)."
      echo "                  The backup never stops an agent."
      echo "  --keep-paused   Leave the schedule off when the backup ends (moving to new hardware)."
      echo "                  Without it the schedule is put back as it was found."
      exit 0
      ;;
    *) echo "Unknown option: $1. Use --help for usage."; exit 1 ;;
  esac
done

# ─── Read Configuration ────────────────────────────
INI_FILE="/etc/versa-agi/setup.ini"
if [ ! -f "${INI_FILE}" ]; then
  error "setup.ini not found at ${INI_FILE}. Is Versa AGi installed?"
fi

ini_get() {
  local section=$1 key=$2 default=${3:-}
  local value
  value=$(awk -F '=' -v section="${section}" -v key="${key}" '
    /^\[/ { current = substr($0, 2, length($0)-2) }
    current == section && $1 ~ "^"key"$" {
      val = substr($0, index($0,"=")+1)
      gsub(/^[[:space:]]+|[[:space:]]+$/, "", val)
      print val
      exit
    }
  ' "${INI_FILE}" 2>/dev/null)
  echo "${value:-${default}}"
}

WATCHDOG_USER="$(ini_get users watchdog watchdog)"
COA_USER="$(ini_get users coa coa)"
TOPOLOGY="$(ini_get local_ai topology local)"
PRIMARY_USER="${SUDO_USER:-}"
TIMESTAMP=$(date -u '+%Y%m%dT%H%M%SZ')

# Derive home directories
WATCHDOG_HOME="/home/${WATCHDOG_USER}"
COA_HOME="/home/${COA_USER}"

# Default output path
if [ -z "${OUTPUT_PATH}" ]; then
  if [ -n "${PRIMARY_USER}" ]; then
    PU_HOME=$(eval echo "~${PRIMARY_USER}")
    OUTPUT_PATH="${PU_HOME}/.versa-agi-backups/versa-agi-backup-${TIMESTAMP}.tar.gz"
  else
    OUTPUT_PATH="/root/.versa-agi-backups/versa-agi-backup-${TIMESTAMP}.tar.gz"
  fi
fi

# ─── Discover Sub-Agents ───────────────────────────
AGENTS_DB="/var/lib/versa-agi/agents.db"
SUB_AGENT_USERS=()
SUB_AGENT_NAMES=()

if [ -f "${AGENTS_DB}" ]; then
  while IFS='|' read -r ag_name ag_user; do
    [ -z "${ag_name}" ] && continue
    # Skip protected system agents (coa, watchdog)
    if [ "${ag_name}" != "coa" ] && [ "${ag_name}" != "watchdog" ]; then
      SUB_AGENT_NAMES+=("${ag_name}")
      SUB_AGENT_USERS+=("${ag_user}")
    fi
  done < <(sqlite3 "${AGENTS_DB}" "SELECT name, os_user FROM agents;" 2>/dev/null || true)
fi

# ─── Banner ─────────────────────────────────────────
banner "Backup" "${VERSION}"

echo ""
echo -e "  ${DIM:-}Timestamp:   ${TIMESTAMP}${RESET:-}"
echo -e "  ${DIM:-}Output:      ${OUTPUT_PATH}${RESET:-}"
echo -e "  ${DIM:-}Watchdog:    ${WATCHDOG_USER}${RESET:-}"
echo -e "  ${DIM:-}COA:         ${COA_USER}${RESET:-}"
echo -e "  ${DIM:-}Sub-Agents:  ${#SUB_AGENT_NAMES[@]} (${SUB_AGENT_NAMES[*]:-none})${RESET:-}"
echo -e "  ${DIM:-}Topology:    ${TOPOLOGY}${RESET:-}"
echo -e "  ${DIM:-}Dry Run:     ${DRY_RUN}${RESET:-}"
echo ""

if [ "${DRY_RUN}" = true ]; then
  warn "DRY-RUN MODE — no changes will be made"
  echo ""
fi

# ─── Schedule pause ─────────────────────────────────
# Everything between this line and "End schedule pause" is also sourced on its
# own by test_backup_schedule.py. The VERSA_* variables exist for that test.
CRONTAB_BIN="${VERSA_CRONTAB_BIN:-crontab}"
PGREP_BIN="${VERSA_PGREP_BIN:-pgrep}"
SLEEP_BIN="${VERSA_SLEEP_BIN:-sleep}"
AGICTL_BIN="${VERSA_AGICTL_BIN:-/usr/local/bin/agictl}"
# Lifeline, the file monitor and the link all honour this flag. The crontab
# line alone does not stop the link from starting an agent for new mail.
LIFELINE_DISABLED_FLAG="${VERSA_LIFELINE_DISABLED_FLAG:-/var/lib/versa-agi/lifeline.disabled}"
# The harness's own Python process (as in shutdown_guard.sh).
HARNESS_PATTERN='^[^ ]*python[0-9.]* -m harness\.agent_harness --agent '
# Seconds Lifeline gets to record a cycle's end once its harness is gone.
LIFELINE_END_WAIT_SECONDS="${VERSA_BACKUP_END_WAIT:-120}"

SCHEDULE_CRON_FOUND=""       # the crontab as this run found it
SCHEDULE_CRON_PAUSED=false   # this run commented the Lifeline line out
SCHEDULE_FLAG_SET=false      # this run made the off flag
STAGING_DIR=""

# Stop Lifeline from starting agents. Only what this run changes is recorded,
# so a schedule the Primary User had switched off stays off afterwards.
schedule_pause() {
  SCHEDULE_CRON_FOUND=$("${CRONTAB_BIN}" -u "${WATCHDOG_USER}" -l 2>/dev/null || true)
  # The flag first, so a Lifeline run that starts now cannot spawn.
  if [ ! -e "${LIFELINE_DISABLED_FLAG}" ]; then
    mkdir -p "$(dirname "${LIFELINE_DISABLED_FLAG}")"
    touch "${LIFELINE_DISABLED_FLAG}"
    chown "${WATCHDOG_USER}:${WATCHDOG_USER}" "${LIFELINE_DISABLED_FLAG}" 2>/dev/null || true
    SCHEDULE_FLAG_SET=true
  fi
  if printf '%s\n' "${SCHEDULE_CRON_FOUND}" | grep -q '^[^#].*lifeline\.sh'; then
    printf '%s\n' "${SCHEDULE_CRON_FOUND}" | sed 's|^\([^#].*lifeline\.sh.*\)$|#\1|' | \
      "${CRONTAB_BIN}" -u "${WATCHDOG_USER}" -
    SCHEDULE_CRON_PAUSED=true
  fi
}

# Put back what schedule_pause changed. Safe to call twice.
schedule_restore() {
  if [ "${SCHEDULE_CRON_PAUSED}" = true ]; then
    if printf '%s\n' "${SCHEDULE_CRON_FOUND}" | "${CRONTAB_BIN}" -u "${WATCHDOG_USER}" -; then
      SCHEDULE_CRON_PAUSED=false
    else
      warn "The schedule could not be put back. Switch it on: sudo agitop → Controls → LIFELINE ON"
    fi
  fi
  if [ "${SCHEDULE_FLAG_SET}" = true ]; then
    rm -f "${LIFELINE_DISABLED_FLAG}" && SCHEDULE_FLAG_SET=false
  fi
}

# Runs however the backup ends.
backup_exit() {
  local code=$?
  trap - EXIT
  if [ -n "${STAGING_DIR}" ] && [ -d "${STAGING_DIR}" ]; then
    rm -rf "${STAGING_DIR}"
  fi
  if [ "${KEEP_PAUSED}" = true ] && [ "${code}" -eq 0 ]; then
    exit "${code}"
  fi
  if [ "${SCHEDULE_CRON_PAUSED}" = true ] || [ "${SCHEDULE_FLAG_SET}" = true ]; then
    schedule_restore
    if [ "${code}" -ne 0 ]; then
      warn "The backup did not finish. The schedule is back as it was."
    fi
  fi
  exit "${code}"
}

# Names of the agents with a running harness, one per line.
running_agents() {
  "${PGREP_BIN}" -af "${HARNESS_PATTERN}" 2>/dev/null \
    | sed -nE "s/^[0-9]+ [^ ]*python[0-9.]* -m harness\.agent_harness --agent '?([A-Za-z0-9][A-Za-z0-9_-]*)'?( .*)?$/\1/p" | sort -u
}

# The agent whose cycle started this backup, or nothing. Such a backup would
# wait for the cycle that is waiting for it.
started_by_agent() {
  local pid=$$ cmd
  while [ -n "${pid}" ] && [ "${pid}" -gt 1 ] 2>/dev/null; do
    cmd=$(tr '\0' ' ' < "${VERSA_PROC_DIR:-/proc}/${pid}/cmdline" 2>/dev/null || true)
    if printf '%s\n' "${cmd}" | grep -qE "${HARNESS_PATTERN}"; then
      printf '%s\n' "${cmd}" | sed -nE "s/^[^ ]*python[0-9.]* -m harness\.agent_harness --agent '?([A-Za-z0-9][A-Za-z0-9_-]*)'?( .*)?$/\1/p"
      return 0
    fi
    pid=$(awk '/^PPid:/ {print $2}' "${VERSA_PROC_DIR:-/proc}/${pid}/status" 2>/dev/null || true)
  done
  return 1
}

lifeline_running() {
  "${PGREP_BIN}" -f '^[^ ]*(ba)?sh [^ ]*lifeline\.sh( |$)' > /dev/null 2>&1
}

# Wait for the running cycles to end. An agent that is only waiting in an open
# chat is asked to close it; an agent that is working is left to finish.
# Returns 1 when --wait-minutes passed with a cycle still running.
cycles_wait() {
  local agents agent waited=0 limit=$(( WAIT_MINUTES * 60 ))
  agents=$(running_agents)
  if [ -z "${agents}" ]; then
    ok "No agent is in a cycle"
  else
    for agent in ${agents}; do
      "${AGICTL_BIN}" agent chat-close "${agent}" --reason backup > /dev/null 2>&1 \
        || warn "${agent} could not be asked to close its chat; waiting for its cycle to end"
    done
    info "In a cycle: $(printf '%s\n' "${agents}" | paste -sd' ' -). Open chats were asked to close; waiting for the cycles to end..."
    while agents=$(running_agents); [ -n "${agents}" ]; do
      if [ "${limit}" -gt 0 ] && [ "${waited}" -ge "${limit}" ]; then
        warn "Still in a cycle after ${WAIT_MINUTES} min: $(printf '%s\n' "${agents}" | paste -sd' ' -)"
        return 1
      fi
      "${SLEEP_BIN}" 10
      waited=$(( waited + 10 ))
      if [ $(( waited % 300 )) -eq 0 ]; then
        info "  Still waiting ($(( waited / 60 )) min): $(printf '%s\n' "${agents}" | paste -sd' ' -)"
      fi
    done
    ok "Every cycle has ended"
  fi
  # Lifeline writes the cycle's end to cycles.db after the harness is gone.
  waited=0
  while lifeline_running && [ "${waited}" -lt "${LIFELINE_END_WAIT_SECONDS}" ]; do
    "${SLEEP_BIN}" 2
    waited=$(( waited + 2 ))
  done
  if lifeline_running; then
    warn "Lifeline is still running after ${LIFELINE_END_WAIT_SECONDS} s; the last cycle's record may be incomplete in this backup"
  fi
  return 0
}
# ─── End schedule pause ─────────────────────────────

# ─── Step 1: Pause the schedule ────────────────────
section "Step 1 — Pause the schedule"

if _own_agent=$(started_by_agent); then
  error "This backup was started from inside ${_own_agent:-an agent}'s cycle, so it would wait for the cycle that is waiting for it. Start it from a terminal or a root timer instead."
fi

if [ "${DRY_RUN}" = true ]; then
  info "Would stop Lifeline from starting agents, and put the schedule back at the end"
else
  trap backup_exit EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM HUP
  schedule_pause
  if [ "${SCHEDULE_CRON_PAUSED}" = true ] || [ "${SCHEDULE_FLAG_SET}" = true ]; then
    ok "Lifeline starts no agents until the backup ends"
  else
    warn "The schedule was already off; it stays off after the backup"
  fi
fi

echo ""

# ─── Step 2: Wait for running cycles ───────────────
section "Step 2 — Wait for running cycles"

if [ "${DRY_RUN}" = true ]; then
  _running=$(running_agents)
  info "Would wait for running cycles to end (now in a cycle: $(printf '%s\n' "${_running:-none}" | paste -sd' ' -))"
else
  if ! cycles_wait; then
    error "Backup stopped: a cycle was still running after ${WAIT_MINUTES} min. Nothing was copied and no agent was stopped."
  fi
fi

echo ""

# ─── Step 3: Stage Backup ─────────────────────────
section "Step 3 — Stage Data"

if [ "${DRY_RUN}" = false ]; then
  STAGING_DIR="/tmp/versa-agi-backup-${TIMESTAMP}"
  mkdir -p "${STAGING_DIR}"
fi

# Helper: capture a path into the staging directory
# Preserves full path structure under staging dir
capture() {
  local src_path="$1"
  local label="${2:-}"
  local excludes="${3:-}"

  if [ ! -e "${src_path}" ]; then
    if [ -n "${label}" ]; then info "Skipped (not found): ${label}"; fi
    return 0
  fi

  if [ "${DRY_RUN}" = true ]; then
    if [ -d "${src_path}" ]; then
      local size
      size=$(du -sh "${src_path}" 2>/dev/null | cut -f1)
      info "Would capture: ${src_path} (${size})"
    elif [ -L "${src_path}" ]; then
      info "Would capture: ${src_path} → $(readlink "${src_path}")"
    else
      info "Would capture: ${src_path}"
    fi
    return 0
  fi

  # Create the parent directory structure in staging
  local dest="${STAGING_DIR}${src_path}"
  mkdir -p "$(dirname "${dest}")"

  if [ -L "${src_path}" ]; then
    # Preserve symlinks as symlinks
    cp -a "${src_path}" "${dest}"
  elif [ -d "${src_path}" ]; then
    # Build rsync --exclude flags from space-separated list
    local rsync_args=()
    if [ -n "${excludes}" ]; then
      for _exc in ${excludes}; do
        rsync_args+=(--exclude="${_exc}")
      done
    fi
    rsync -a "${rsync_args[@]+${rsync_args[@]}}" "${src_path}/" "${dest}/"
  else
    cp -a "${src_path}" "${dest}"
  fi

  if [ -n "${label}" ]; then ok "Captured: ${label}"; fi
  return 0
}

# Helper: size gate — warns and aborts if a home directory is too large.
# Uses the effective exclude list (global + operator extras), so paths omitted
# via --exclude or the interactive prompt are reflected in the reported size.
# Usage: size_gate "/home/coa" "coa"
size_gate() {
  local dir_path="$1"
  local user_label="$2"

  if [ ! -d "${dir_path}" ]; then
    return 0
  fi

  while true; do
    # Build du excludes from the current effective list (recomputed each pass
    # so interactive omits take effect immediately).
    local du_excludes=()
    local _exc
    for _exc in $(effective_excludes); do
      du_excludes+=(--exclude="${_exc}")
    done

    local size_bytes
    size_bytes=$(du -sb "${du_excludes[@]+${du_excludes[@]}}" "${dir_path}" 2>/dev/null | tail -1 | cut -f1)
    size_bytes=${size_bytes:-0}

    local size_mb=$(( size_bytes / 1048576 ))
    local size_human
    size_human=$(numfmt --to=iec "${size_bytes}" 2>/dev/null || echo "${size_mb}MB")

    if [ "${size_mb}" -le "${SIZE_GATE_MB}" ]; then
      ok "${user_label} home: ${size_human} (within ${SIZE_GATE_MB}MB threshold)"
      return 0
    fi

    echo ""
    warn "${user_label} home is ${size_human} (after excludes) — exceeds ${SIZE_GATE_MB}MB threshold"
    info "Top 5 largest subdirectories:"
    du -h "${du_excludes[@]+${du_excludes[@]}}" --max-depth=2 "${dir_path}" 2>/dev/null | \
      sort -rh | head -6 | tail -5 | while read -r _sz _dir; do
        info "  ${_sz}  ${_dir}"
      done
    echo ""

    if [ "${DRY_RUN}" = true ]; then
      warn "DRY-RUN: Would prompt for confirmation here"
      return 0
    fi

    info "[y] continue   [n] abort   [o] omit a path from the backup and recheck"
    read -p "  Your choice? [y/N/o]: " -n 1 -r
    echo ""
    case "${REPLY}" in
      [Yy])
        return 0
        ;;
      [Oo])
        local _omit
        read -r -p "  Path or pattern to omit (e.g. Downloads or '*.iso'): " _omit
        _omit="$(echo "${_omit}" | xargs)"  # trim surrounding whitespace
        if [ -n "${_omit}" ]; then
          EXTRA_EXCLUDES="${EXTRA_EXCLUDES:+${EXTRA_EXCLUDES} }${_omit}"
          ok "Omitting '${_omit}' from the backup — rechecking size..."
        else
          warn "No path entered; nothing omitted."
        fi
        # Loop re-evaluates with the updated exclude list.
        ;;
      *)
        echo ""
        error "Backup ABORTED. Please investigate and free space in ${dir_path}, then re-run the backup."
        ;;
    esac
  done
}

# ── 3a: SQLite Databases ──
info "3a: Databases..."
capture "/var/lib/versa-agi/" "Persistent data (/var/lib/versa-agi/)"

# ── 3b: Configuration ──
info "3b: Configuration..."
capture "/etc/versa-agi/" "System config (/etc/versa-agi/)"

# ── 3c: Log files ──
info "3c: Logs..."
capture "/var/log/versa-agi-lifeline.log" "Lifeline log"
capture "/var/log/versa-agi-sentinel.log" "Sentinel log"
capture "/var/log/versa-agi-archive/" "Archived logs"

# ── 3d: Watchdog home ──
info "3d: Watchdog home..."
size_gate "${WATCHDOG_HOME}" "Watchdog"
capture "${WATCHDOG_HOME}/" "Watchdog home (${WATCHDOG_HOME}/)" "$(effective_excludes)"

# ── 3e: COA home ──
info "3e: COA home..."
size_gate "${COA_HOME}" "COA"
capture "${COA_HOME}/" "COA home (${COA_HOME}/)" "$(effective_excludes)"

# ── 3f: Sub-agent homes ──
info "3f: Sub-agent homes..."
for sa_user in "${SUB_AGENT_USERS[@]+${SUB_AGENT_USERS[@]}}"; do
  SA_HOME="/home/${sa_user}"
  [ -d "${SA_HOME}" ] || continue  # Skip if home doesn't exist
  size_gate "${SA_HOME}" "Sub-agent ${sa_user}"
  capture "${SA_HOME}/" "Sub-agent: ${sa_user} (${SA_HOME}/)" "$(effective_excludes)"
done

# ── 3g: System binaries ──
info "3g: System binaries..."
for bin_path in \
  /usr/local/bin/agictl \
  /usr/local/bin/agitop \
  /usr/local/bin/vcoa \
  /usr/local/bin/versa-agi-uninstall \
  /usr/local/bin/versa-agi-backup \
  /usr/local/bin/versa-agi-update \
  /usr/local/bin/versa-agi-rekey; do
  capture "${bin_path}"
done
capture "/usr/local/lib/versa-agi/" "Persisted lib (/usr/local/lib/versa-agi/)" "$(effective_excludes)"
ok "System binaries captured"

# ── 3h: Systemd units ──
info "3h: Systemd units..."
capture "/etc/systemd/system/versa-agi-sentinel.service" "Sentinel service unit"
capture "/etc/systemd/system/versa-agi-tunnel.service" "SSH tunnel service unit"
capture "/etc/systemd/system/versa-agi-link.service" "Link service unit"
capture "/etc/systemd/system/versa-agi-shutdown-guard.service" "Shutdown guard unit"
capture "/etc/polkit-1/rules.d/50-versa-agi-sleep.rules" "Sleep hold permission (polkit rule)"
capture "/etc/systemd/system/versa-agi-sleep-notice.service" "Sleep notice unit"
capture "/etc/polkit-1/rules.d/50-versa-agi-sleep-notice.rules" "Sleep notice permission (polkit rule)"
capture "/etc/systemd/logind.conf.d/50-versa-agi-lid.conf" "Lid setting (logind)"
capture "/etc/logrotate.d/versa-agi" "Lifeline / Sentinel log rotation"

# ── 3i: Sudoers ──
info "3i: Sudoers..."
capture "/etc/sudoers.d/versa_agi_watchdog" "Watchdog sudoers"
capture "/etc/sudoers.d/versa_agi_agictl" "agictl sudoers"

# ── 3j: CRON tab ──
info "3j: CRON tab..."
if [ "${DRY_RUN}" = true ]; then
  info "Would capture watchdog CRON tab"
else
  # As it was before this backup paused it.
  _cron_out="${SCHEDULE_CRON_FOUND}"
  if [ -n "${_cron_out}" ]; then
    echo "${_cron_out}" > "${STAGING_DIR}/cron_watchdog.txt"
    ok "Captured: watchdog CRON tab → cron_watchdog.txt"
  else
    info "No CRON tab for ${WATCHDOG_USER}"
  fi
fi


# ── 3k: Primary User data ──
info "3k: Primary User data..."
if [ -n "${PRIMARY_USER}" ]; then
  PU_HOME=$(eval echo "~${PRIMARY_USER}")

  # ~/.versa-agi/ — repo clone and setup.ini symlink
  capture "${PU_HOME}/.versa-agi/" "~/.versa-agi/"

  # Convenience symlinks (workspace, attachments)
  for link_name in agi-workspace agi-attachments; do
    if [ -L "${PU_HOME}/${link_name}" ]; then
      capture "${PU_HOME}/${link_name}"
    fi
  done
  ok "Primary User data captured"
else
  warn "No SUDO_USER — Primary User data skipped"
fi

echo ""

# ─── Step 4: Generate Manifest ─────────────────────
section "Step 4 — Manifest"

if [ "${DRY_RUN}" = true ]; then
  info "Would generate manifest.json"
else
  # Collect OS user metadata
  USER_ACCOUNTS="[]"
  for user in "${WATCHDOG_USER}" "${COA_USER}" "${SUB_AGENT_USERS[@]+${SUB_AGENT_USERS[@]}}"; do
    if id "${user}" &>/dev/null; then
      _uid=$(id -u "${user}")
      _gid=$(id -g "${user}")
      _groups=$(id -Gn "${user}" | tr ' ' ',')
      _shell=$(getent passwd "${user}" | cut -d: -f7)
      _home=$(getent passwd "${user}" | cut -d: -f6)
      USER_ACCOUNTS=$(echo "${USER_ACCOUNTS}" | jq \
        --arg name "${user}" \
        --arg uid "${_uid}" \
        --arg gid "${_gid}" \
        --arg groups "${_groups}" \
        --arg shell "${_shell}" \
        --arg home "${_home}" \
        '. += [{"name": $name, "uid": ($uid | tonumber), "gid": ($gid | tonumber), "groups": $groups, "shell": $shell, "home": $home}]')
    fi
  done

  # Collect agent metadata
  AGENT_LIST="[]"
  if [ -f "${AGENTS_DB}" ]; then
    while IFS='|' read -r ag_name ag_user ag_status ag_model; do
      [ -z "${ag_name}" ] && continue
      AGENT_LIST=$(echo "${AGENT_LIST}" | jq \
        --arg name "${ag_name}" \
        --arg os_user "${ag_user}" \
        --arg status "${ag_status}" \
        --arg model "${ag_model}" \
        '. += [{"name": $name, "os_user": $os_user, "status": $status, "model": $model}]')
    done < <(sqlite3 "${AGENTS_DB}" "SELECT name, os_user, status, model FROM agents;" 2>/dev/null || true)
  fi

  # Primary User symlinks
  PU_SYMLINKS="[]"
  if [ -n "${PRIMARY_USER}" ]; then
    PU_HOME=$(eval echo "~${PRIMARY_USER}")
    for link_name in agi-workspace agi-attachments; do
      if [ -L "${PU_HOME}/${link_name}" ]; then
        _target=$(readlink "${PU_HOME}/${link_name}")
        PU_SYMLINKS=$(echo "${PU_SYMLINKS}" | jq \
          --arg path "${PU_HOME}/${link_name}" \
          --arg target "${_target}" \
          '. += [{"path": $path, "target": $target}]')
      fi
    done
  fi

  # Build manifest
  _os_string=$(lsb_release -d -s 2>/dev/null || grep PRETTY_NAME /etc/os-release 2>/dev/null | cut -d= -f2 | tr -d '"' || echo "unknown")
  jq -n \
    --arg version "${VERSION}" \
    --arg timestamp "${TIMESTAMP}" \
    --arg hostname "$(hostname)" \
    --arg os "${_os_string}" \
    --arg kernel "$(uname -r)" \
    --arg watchdog_user "${WATCHDOG_USER}" \
    --arg coa_user "${COA_USER}" \
    --arg primary_user "${PRIMARY_USER}" \
    --arg primary_user_home "$(eval echo "~${PRIMARY_USER}" 2>/dev/null || echo "")" \
    --arg topology "${TOPOLOGY}" \
    --arg extra_excludes "${EXTRA_EXCLUDES}" \
    --argjson agents "${AGENT_LIST}" \
    --argjson users "${USER_ACCOUNTS}" \
    --argjson pu_symlinks "${PU_SYMLINKS}" \
    '{
      backup_version: $version,
      created_at: $timestamp,
      source_hostname: $hostname,
      os: $os,
      kernel: $kernel,
      watchdog_user: $watchdog_user,
      coa_user: $coa_user,
      primary_user: $primary_user,
      primary_user_home: $primary_user_home,
      topology: $topology,
      omitted_excludes: ($extra_excludes | if . == "" then [] else (. / " ") end),
      agents: $agents,
      os_users: $users,
      primary_user_symlinks: $pu_symlinks
    }' > "${STAGING_DIR}/manifest.json"

  ok "Manifest generated → manifest.json"
  info "  Agents: $(echo "${AGENT_LIST}" | jq length)"
  info "  OS Users: $(echo "${USER_ACCOUNTS}" | jq length)"
fi

echo ""

# ─── Step 5: Embed Restore Script ──────────────────
section "Step 5 — Embed Restore"

RESTORE_SOURCE="${SCRIPT_DIR}/restore.sh"
# Fallback: if running from deployed location, try system library
[ ! -f "${RESTORE_SOURCE}" ] && RESTORE_SOURCE="/usr/local/lib/versa-agi/restore.sh"
# Fallback: try source tree
[ ! -f "${RESTORE_SOURCE}" ] && RESTORE_SOURCE="/home/${WATCHDOG_USER}/core-infra/../restore.sh"

if [ "${DRY_RUN}" = true ]; then
  if [ -f "${RESTORE_SOURCE}" ]; then
    info "Would embed restore.sh into archive"
  else
    warn "restore.sh not found at ${RESTORE_SOURCE} — would skip embedding"
  fi
else
  if [ -f "${RESTORE_SOURCE}" ]; then
    cp "${RESTORE_SOURCE}" "${STAGING_DIR}/restore.sh"
    chmod +x "${STAGING_DIR}/restore.sh"
    ok "restore.sh embedded in archive"
  else
    warn "restore.sh not found — archive will not include self-contained restore"
    info "Place restore.sh alongside this archive for restoration."
  fi
fi

echo ""

# ─── Step 6: Create Archive ───────────────────────
section "Step 6 — Archive"

if [ "${DRY_RUN}" = true ]; then
  info "Would create archive at: ${OUTPUT_PATH}"
  # Show estimated size
  TOTAL_SIZE=0
  for path in /var/lib/versa-agi /etc/versa-agi /var/log/versa-agi-lifeline.log \
    /var/log/versa-agi-sentinel.log /var/log/versa-agi-archive \
    "${WATCHDOG_HOME}" "${COA_HOME}" /usr/local/lib/versa-agi; do
    if [ -e "${path}" ]; then
      _s=$(du -sb "${path}" 2>/dev/null | cut -f1)
      TOTAL_SIZE=$((TOTAL_SIZE + ${_s:-0}))
    fi
  done
  for sa_user in "${SUB_AGENT_USERS[@]+${SUB_AGENT_USERS[@]}}"; do
    SA_HOME="/home/${sa_user}"
    if [ -d "${SA_HOME}" ]; then
      _s=$(du -sb "${SA_HOME}" 2>/dev/null | cut -f1)
      TOTAL_SIZE=$((TOTAL_SIZE + ${_s:-0}))
    fi
  done
  info "Estimated uncompressed size: $(numfmt --to=iec ${TOTAL_SIZE} 2>/dev/null || echo "${TOTAL_SIZE} bytes")"
else
  # Create the archive
  mkdir -p "$(dirname "${OUTPUT_PATH}")"

  # Clean up orphaned staging dirs from previously cancelled runs
  for _old_staging in /tmp/versa-agi-backup-*/; do
    [ -d "${_old_staging}" ] && [ "${_old_staging%/}" != "${STAGING_DIR}" ] && \
      rm -rf "${_old_staging}" && info "Cleaned orphan: ${_old_staging}"
  done

  # Show staging size so the user knows what to expect
  STAGING_SIZE=$(du -sh "${STAGING_DIR}" | cut -f1)
  info "Staging: ${STAGING_SIZE} (${STAGING_DIR}) → compressing..."

  # Archive with progress feedback
  _tar_start=$(date +%s)
  if command -v pv &>/dev/null; then
    # pv gives a real progress bar
    tar cf - -C "${STAGING_DIR}" . | pv -s "$(du -sb "${STAGING_DIR}" | cut -f1)" | gzip > "${OUTPUT_PATH}"
  else
    # Fallback: verbose tar piped through a dot counter
    tar czf "${OUTPUT_PATH}" -C "${STAGING_DIR}" . --checkpoint=500 \
      --checkpoint-action=exec='printf "."' 2>/dev/null
    echo ""  # newline after dots
  fi
  _tar_end=$(date +%s)
  _tar_elapsed=$(( _tar_end - _tar_start ))

  # Set ownership to Primary User if available
  if [ -n "${PRIMARY_USER}" ]; then
    chown "${PRIMARY_USER}:${PRIMARY_USER}" "${OUTPUT_PATH}"
  fi

  ARCHIVE_SIZE=$(du -sh "${OUTPUT_PATH}" | cut -f1)
  ok "Archive created: ${OUTPUT_PATH} (${ARCHIVE_SIZE}, ${_tar_elapsed}s)"

  # Cleanup staging
  rm -rf "${STAGING_DIR}"
  ok "Staging directory cleaned"
fi

echo ""

# ─── Summary ──────────────────────────────────────
echo ""
echo -e "  ${BCYAN:-}${BOLD:-}╭────────────────────────────────────────╮${RESET:-}"
echo -e "  ${BCYAN:-}${BOLD:-}│  Backup Complete                       │${RESET:-}"
echo -e "  ${BCYAN:-}${BOLD:-}├────────────────────────────────────────┤${RESET:-}"
echo -e "  ${BCYAN:-}${BOLD:-}│${RESET:-}  Timestamp        ${TIMESTAMP}"
echo -e "  ${BCYAN:-}${BOLD:-}│${RESET:-}  Agents            ${#SUB_AGENT_NAMES[@]} sub-agents + COA + Watchdog"
if [ "${DRY_RUN}" = false ]; then
echo -e "  ${BCYAN:-}${BOLD:-}│${RESET:-}  Archive           ${OUTPUT_PATH}"
echo -e "  ${BCYAN:-}${BOLD:-}│${RESET:-}  Size              ${ARCHIVE_SIZE:-n/a}"
fi
echo -e "  ${BCYAN:-}${BOLD:-}├────────────────────────────────────────┤${RESET:-}"
if [ "${DRY_RUN}" = true ]; then
  :
elif [ "${KEEP_PAUSED}" = true ]; then
echo -e "  ${BCYAN:-}${BOLD:-}│${RESET:-}  ${YELLOW:-}⚠ The schedule is OFF (--keep-paused).${RESET:-}"
echo -e "  ${BCYAN:-}${BOLD:-}│${RESET:-}  ${DIM:-}Switch on: sudo agitop → Controls → LIFELINE ON${RESET:-}"
else
echo -e "  ${BCYAN:-}${BOLD:-}│${RESET:-}  ${DIM:-}The schedule is back as it was found.${RESET:-}"
fi
echo -e "  ${BCYAN:-}${BOLD:-}├────────────────────────────────────────┤${RESET:-}"
echo -e "  ${BCYAN:-}${BOLD:-}│${RESET:-}  ${YELLOW:-}⚠ POST-RESTORE: You MUST re-run${RESET:-}"
echo -e "  ${BCYAN:-}${BOLD:-}│${RESET:-}  ${BOLD:-}  sudo ./setup.sh${RESET:-}"
echo -e "  ${BCYAN:-}${BOLD:-}│${RESET:-}  ${DIM:-}  to rebuild venvs, models, and deps.${RESET:-}"
echo -e "  ${BCYAN:-}${BOLD:-}╰────────────────────────────────────────╯${RESET:-}"

echo ""

if [ "${DRY_RUN}" = false ]; then
  echo -e "  ${DIM:-}To restore on new hardware:${RESET:-}"
  echo -e "  ${BOLD:-}  sudo tar -xzpf $(basename "${OUTPUT_PATH}") -C /tmp/restore && cd /tmp/restore && sudo ./restore.sh${RESET:-}"
fi
echo ""
