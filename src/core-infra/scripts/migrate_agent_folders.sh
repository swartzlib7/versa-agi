#!/usr/bin/env bash
# ─────────────────────────────────────────────────────
# Versa AGi — move further agents' files into the agents/ folders (3.13)
#
# Before 3.13 a further agent's files were beside the system's own:
#
#     /var/lib/versa-agi/<name>/            →  /var/lib/versa-agi/agents/<name>/
#     /etc/versa-agi/<name>.env             →  /etc/versa-agi/agents/<name>.env
#     /etc/versa-agi/<name>_config.json     →  /etc/versa-agi/agents/<name>_config.json
#     /etc/versa-agi/poise/<name>.md        →  /etc/versa-agi/poise/agents/<name>.md
#
# COA's files and the system's own files stay where they are
# (state_agent_folders.md §6). This script is the only code that names the old
# paths; where the new ones are it asks agent_paths.sh.
#
# Run by setup.sh, from the repo copy, before any new code is deployed. Safe
# to run again: what is already moved is left alone, and each move is one
# rename, so a run that was cut short is finished by the next one.
#
# Usage (root):
#   migrate_agent_folders.sh [--dry-run] [--grace SECONDS] [--leave-link-stopped]
#                            [--keep-lifeline-held] [--no-hold] [--agents-db FILE]
#
#   --dry-run             say what would be moved; change nothing
#   --grace SECONDS       how long to wait for a running cycle (default 60)
#   --leave-link-stopped  do not start the link service again (setup does, with the new code)
#   --keep-lifeline-held  leave Lifeline off afterwards (setup turns it on again at its end,
#                         once the new Lifeline is installed: the old one does not know the new folders)
#   --no-hold             do not stop anything first (tests; nothing is running there)
#   --agents-db FILE      the registry to read the agents' names from
#
# Exit: 0 nothing to move, or everything moved · 1 something could not be moved
#       (each is named) · 2 wrong use
# ─────────────────────────────────────────────────────

set -uo pipefail

_SELF_DIR="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
# shellcheck source=agent_paths.sh
source "${_SELF_DIR}/agent_paths.sh"
# shellcheck source=system_accounts.sh
source "${_SELF_DIR}/system_accounts.sh"

DRY_RUN=false
GRACE=60
LEAVE_LINK_STOPPED=false
KEEP_LIFELINE_HELD=false
HOLD=true
AGENTS_DB=""
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run)            DRY_RUN=true; shift ;;
    --grace)              GRACE="${2:-}"; shift 2 ;;
    --leave-link-stopped) LEAVE_LINK_STOPPED=true; shift ;;
    --keep-lifeline-held) KEEP_LIFELINE_HELD=true; shift ;;
    --no-hold)            HOLD=false; shift ;;
    --agents-db)          AGENTS_DB="${2:-}"; shift 2 ;;
    *) echo "migrate_agent_folders.sh: unknown option: $1" >&2; exit 2 ;;
  esac
done
[[ "${GRACE}" =~ ^[0-9]+$ ]] || { echo "migrate_agent_folders.sh: --grace takes a number of seconds" >&2; exit 2; }

STATE="$(agent_state_root)"
ETC="$(agent_etc_root)"
AGENTS_DB="${AGENTS_DB:-${STATE}/agents.db}"
WD_USER="$(system_watchdog_user)"
COA_ACCOUNT="$(system_coa_user)"
IS_ROOT=false; [ "$(id -u)" -eq 0 ] && IS_ROOT=true

# The folder an agent named `agents` had is in the way of the new agents/
# folder: it waits under this name while the new folder is made.
ASIDE="${STATE}/.agents-moving"

# The system's own files. An agent from before 3.11 can have one of these
# names; the file with that name is the system's and is never moved.
SYSTEM_ENV_NAMES=" balance_keys inference_endpoint litellm paths provider_keys sdcpp coa "
SYSTEM_CONFIG_NAMES=" server client system coa "
SYSTEM_POISE_NAMES=" task_protocol anchor_full ide_session AGENTS coa ${WD_USER} "

# A key file, config or poise in the old place that is no agent's and not the
# system's is most likely what a removed agent left (before 3.13 removal left
# its key file and poise). It is not deleted and not left beside the system's
# files: it goes here, for the Primary User to look at. Only watchdog can enter.
UNKNOWN="${ETC}/unknown"
SET_ASIDE=0
MOVED=0
LEFT=0
PROBLEMS=0
say()     { printf '  %s\n' "$*"; }
moved()   { MOVED=$((MOVED + 1)); if [ "${DRY_RUN}" = true ]; then say "would move: $1 → $2"; else say "moved: $1 → $2"; fi; }
left()    { LEFT=$((LEFT + 1)); say "left: $1 ($2)"; }
problem() { PROBLEMS=$((PROBLEMS + 1)); say "NOT MOVED: $1 ($2)"; }

# ─── The agents ──────────────────────────────────────
# name|account of every further agent the registry has ever had (removed and
# pending rows too: their files are moved if they are still there).
NAMES=()
ACCOUNTS=()
if [ -f "${AGENTS_DB}" ] && command -v sqlite3 >/dev/null 2>&1; then
  while IFS='|' read -r _name _account; do
    [ -n "${_name}" ] || continue
    agent_name_has_files "${_name}" || { say "left: agent '${_name}' (not a name that can have files)"; continue; }
    NAMES+=("${_name}")
    ACCOUNTS+=("${_account:-agi-${_name}}")
  done < <(sqlite3 "file:${AGENTS_DB}?mode=ro" \
             "SELECT name, COALESCE(os_user, '') FROM agents WHERE name NOT IN ('${AGENT_COA_NAME}', '${AGENT_SYSTEM_ROW}') ORDER BY name;" 2>/dev/null || true)
fi

_account_of() {
  local i
  for i in "${!NAMES[@]}"; do
    [ "${NAMES[$i]}" = "$1" ] && { printf '%s\n' "${ACCOUNTS[$i]}"; return 0; }
  done
  return 1
}

_is_agent() { _account_of "$1" >/dev/null; }

# True when the folder is that agent's data folder in the old layout: its group
# is the agent's account (as approve and setup set it), or it holds cycles/.
# A system folder of the same name is neither, so it stays.
#
# For the agent named `agents` the path is also where the new agents/ folder
# is. That one is told apart by what it is like once this script has made it:
# the agent's own folder is inside it (agents/agents) or still waiting to be
# put there, and it is never judged by cycles/, which could be the folder of
# an agent named `cycles`.
_is_old_agent_folder() {
  local dir="$1" name="$2" group
  [ -d "${dir}" ] && [ ! -L "${dir}" ] || return 1
  group="$(stat -c '%G' "${dir}" 2>/dev/null || true)"
  if [ "${name}" = "agents" ]; then
    [ "${group}" = "$(_account_of "${name}")" ] && [ ! -d "${dir}/agents" ] && [ ! -d "${ASIDE}" ]
    return
  fi
  [ "${group}" = "$(_account_of "${name}")" ] && return 0
  [ -d "${dir}/cycles" ] && return 0
  return 1
}

# Where an agent's old data folder is now: the old path, or the waiting name
# for the agent called `agents`. Prints nothing when there is none.
_old_state_dir() {
  local name="$1"
  if [ "${name}" = "agents" ] && [ -d "${ASIDE}" ]; then printf '%s\n' "${ASIDE}"; return 0; fi
  _is_old_agent_folder "${STATE}/${name}" "${name}" && printf '%s\n' "${STATE}/${name}"
  return 0
}

# A config the 3.12 sponsor change wrote under the account name (agi-<name>)
# beside the agent's real config. Not one when an agent is really named agi-<name>.
_stray_config() {
  local name="$1" stray="${ETC}/agi-$1_config.json"
  [ -f "${stray}" ] && ! _is_agent "agi-${name}" && printf '%s\n' "${stray}"
  return 0
}

# ─── Is there anything to do? ────────────────────────
anything_to_move() {
  local name
  for name in "${NAMES[@]+${NAMES[@]}}"; do
    [ -n "$(_old_state_dir "${name}")" ] && return 0
    [[ "${SYSTEM_ENV_NAMES}" != *" ${name} "* ]] && [ -f "${ETC}/${name}.env" ] && return 0
    [[ "${SYSTEM_CONFIG_NAMES}" != *" ${name} "* ]] && [ -f "${ETC}/${name}_config.json" ] && return 0
    [[ "${SYSTEM_POISE_NAMES}" != *" ${name} "* ]] && [ -f "${ETC}/poise/${name}.md" ] && return 0
    [ -n "$(_stray_config "${name}")" ] && return 0
  done
  return 1
}

# The three folders, as setup.sh makes them (state_paths_permissions.md §1.3). Only on a
# machine that has the two roots: a new machine gets them from setup.
ensure_agents_folders() {
  local dir owner mode
  while IFS='|' read -r dir owner mode; do
    [ -d "$(dirname "${dir}")" ] || continue
    if [ ! -d "${dir}" ]; then
      [ "${DRY_RUN}" = true ] && { say "would make: ${dir} (${owner} ${mode})"; continue; }
      mkdir -p "${dir}" || { problem "${dir}" "could not be made"; continue; }
    fi
    [ "${DRY_RUN}" = true ] && continue
    [ "${IS_ROOT}" = true ] && chown "${owner}" "${dir}" 2>/dev/null
    chmod "${mode}" "${dir}" 2>/dev/null
  done <<EOF
$(agent_state_agents_dir)|${WD_USER}:agi_agents|710
$(agent_etc_agents_dir)|${WD_USER}:${WD_USER}|750
$(agent_poise_agents_dir)|${WD_USER}:${WD_USER}|750
EOF
}

# ─── Hold: nothing may write into an agent's folder while it is moved ──
LIFELINE_FLAG="${STATE}/lifeline.disabled"
FLAG_SET_HERE=false
LINK_WAS_RUNNING=false

_running_as() { pgrep -u "$1" -f "$2" >/dev/null 2>&1; }

_wait_for() {   # account, what to look for, what to call it
  local account="$1" pattern="$2" label="$3" waited=0
  id "${account}" >/dev/null 2>&1 || return 0
  _running_as "${account}" "${pattern}" || return 0
  say "waiting for ${label} (${account}), up to ${GRACE} s"
  while _running_as "${account}" "${pattern}" && [ "${waited}" -lt "${GRACE}" ]; do
    sleep 5; waited=$((waited + 5))
  done
  if _running_as "${account}" "${pattern}"; then
    say "stopping ${label} (${account}): still running after ${GRACE} s"
    pkill -u "${account}" -f "${pattern}" 2>/dev/null || true
    sleep 2
    pkill -9 -u "${account}" -f "${pattern}" 2>/dev/null || true
  fi
}

hold() {
  local i
  if [ ! -f "${LIFELINE_FLAG}" ]; then
    touch "${LIFELINE_FLAG}" && FLAG_SET_HERE=true
    [ "${IS_ROOT}" = true ] && chown "${WD_USER}:${WD_USER}" "${LIFELINE_FLAG}" 2>/dev/null
  fi
  if command -v systemctl >/dev/null 2>&1 && systemctl is-active --quiet versa-agi-link 2>/dev/null; then
    LINK_WAS_RUNNING=true
    systemctl stop versa-agi-link 2>/dev/null || true
    say "link service stopped"
  fi
  # A Lifeline pass that began before the flag was set, then every agent's cycle.
  _wait_for "${WD_USER}" 'core-infra/lifeline[.]sh' "Lifeline's running pass"
  _wait_for "${COA_ACCOUNT}" 'harness[.]agent_harness' "COA's cycle"
  for i in "${!NAMES[@]}"; do
    _wait_for "${ACCOUNTS[$i]}" 'harness[.]agent_harness' "${NAMES[$i]}'s cycle"
  done
}

release() {
  [ "${FLAG_SET_HERE}" = true ] && [ "${KEEP_LIFELINE_HELD}" != true ] && rm -f "${LIFELINE_FLAG}"
  if [ "${LINK_WAS_RUNNING}" = true ] && [ "${LEAVE_LINK_STOPPED}" != true ]; then
    systemctl start versa-agi-link 2>/dev/null || true
    say "link service started again"
  fi
}

# ─── The moves ───────────────────────────────────────
_move() {   # old path, new path
  local old="$1" new="$2"
  if [ -e "${new}" ]; then
    problem "${old}" "${new} is already there: look at both, keep one, and run this again"
    return 1
  fi
  if [ "${DRY_RUN}" = true ]; then moved "${old}" "${new}"; return 0; fi
  if mv -T "${old}" "${new}" 2>/dev/null; then moved "${old}" "${new}"; else problem "${old}" "mv to ${new} failed"; return 1; fi
}

# The newer binding goes into the agent's real config, then the stray file is
# deleted (D10). Nothing of either file is printed: they hold an API token.
_fold_stray_config() {   # stray, real
  local stray="$1" real="$2"
  if [ "${DRY_RUN}" = true ]; then
    say "would fold: ${stray} into ${real}, then delete it"
    return 0
  fi
  if [ ! -f "${real}" ]; then
    mv -T "${stray}" "${real}" && say "moved: ${stray} → ${real} (the agent had no other config)" && MOVED=$((MOVED + 1))
    return 0
  fi
  if python3 - "${stray}" "${real}" <<'PY'
import json, os, sys, tempfile
stray, real = sys.argv[1], sys.argv[2]
with open(stray, encoding="utf-8") as handle:
    new = json.load(handle)
with open(real, encoding="utf-8") as handle:
    old = json.load(handle)
if not isinstance(new, dict) or not isinstance(old, dict):
    sys.exit(3)
if os.path.getmtime(stray) > os.path.getmtime(real):
    for key, value in new.items():
        if isinstance(value, dict) and isinstance(old.get(key), dict):
            old[key].update({k: v for k, v in value.items() if v not in (None, "")})
        elif value not in (None, ""):
            old[key] = value
    info = os.stat(real)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(real), prefix=".config-")
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(old, handle, indent=2)
    os.chmod(tmp, info.st_mode & 0o777)
    if os.geteuid() == 0:
        os.chown(tmp, info.st_uid, info.st_gid)
    os.replace(tmp, real)
PY
  then
    rm -f "${stray}"
    say "folded: ${stray} into ${real}, and deleted it"
    MOVED=$((MOVED + 1))
  else
    problem "${stray}" "could not be read as a config: it is left beside ${real}"
  fi
}

move_agent() {
  local name="$1" old new stray
  old="$(_old_state_dir "${name}")"
  if [ -n "${old}" ]; then
    _move "${old}" "$(agent_state_dir "${name}")"
  elif [ -e "${STATE}/${name}" ] && [ "${name}" != "agents" ]; then
    left "${STATE}/${name}" "not ${name}'s data folder: the system's own, or made by something else"
  fi

  old="${ETC}/${name}.env"
  if [ -f "${old}" ]; then
    if [[ "${SYSTEM_ENV_NAMES}" == *" ${name} "* ]]; then left "${old}" "the system's own key file"
    else _move "${old}" "$(agent_env_file "${name}")"; fi
  fi

  old="${ETC}/${name}_config.json"
  new="$(agent_config_file "${name}")"
  if [ -f "${old}" ]; then
    if [[ "${SYSTEM_CONFIG_NAMES}" == *" ${name} "* ]]; then left "${old}" "the system's own config"
    else _move "${old}" "${new}"; fi
  fi
  stray="$(_stray_config "${name}")"
  [ -n "${stray}" ] && _fold_stray_config "${stray}" "${new}"

  old="${ETC}/poise/${name}.md"
  if [ -f "${old}" ]; then
    if [[ "${SYSTEM_POISE_NAMES}" == *" ${name} "* ]]; then left "${old}" "the system's own poise: the agent's is written fresh by setup"
    else _move "${old}" "$(agent_poise_file "${name}")"; fi
  fi
}

# cycles.db keeps the path of each cycle's output file. Run as the database's
# owner, so no file of root's is left beside it.
rewrite_cycle_paths() {
  local db="${STATE}/coa/cycles.db" name old_prefix new_prefix sql="" owner
  [ -f "${db}" ] && command -v sqlite3 >/dev/null 2>&1 || return 0
  for name in "${NAMES[@]+${NAMES[@]}}"; do
    if [ ! -d "$(agent_state_dir "${name}")" ]; then
      # A dry run has moved nothing: say what the real run would rewrite.
      [ "${DRY_RUN}" = true ] && [ -n "$(_old_state_dir "${name}")" ] || continue
    fi
    if [ "${name}" = "agents" ] && _is_agent "cycles"; then
      left "cycle output paths of the agent 'agents'" "cannot be told from those of the agent 'cycles': old cycles of 'agents' keep the old path"
      continue
    fi
    old_prefix="${STATE}/${name}/cycles/"
    new_prefix="$(agent_state_dir "${name}")/cycles/"
    sql+="UPDATE cycles SET json_output_path = '${new_prefix//\'/\'\'}' || substr(json_output_path, ${#old_prefix} + 1) WHERE substr(json_output_path, 1, ${#old_prefix}) = '${old_prefix//\'/\'\'}';"$'\n'
  done
  [ -n "${sql}" ] || return 0
  sql="BEGIN;"$'\n'"${sql}SELECT total_changes();"$'\n'"COMMIT;"
  if [ "${DRY_RUN}" = true ]; then say "would rewrite: cycle output paths in ${db}"; return 0; fi
  local changed
  owner="$(stat -c '%U' "${db}" 2>/dev/null || true)"
  if [ "${IS_ROOT}" = true ] && [ -n "${owner}" ] && [ "${owner}" != "root" ] && command -v runuser >/dev/null 2>&1; then
    changed="$(printf '%s\n' "${sql}" | runuser -u "${owner}" -- sqlite3 -cmd '.timeout 20000' "${db}" 2>/dev/null | tail -1)"
  else
    changed="$(printf '%s\n' "${sql}" | sqlite3 -cmd '.timeout 20000' "${db}" 2>/dev/null | tail -1)"
  fi
  if [[ "${changed}" =~ ^[0-9]+$ ]]; then
    [ "${changed}" -gt 0 ] && say "rewrote: ${changed} cycle output path(s) in ${db}"
  else
    problem "${db}" "the cycle output paths could not be rewritten: run this again"
  fi
}

# Nothing of an agent's may be left at an old path.
check_nothing_left() {
  local name
  [ "${DRY_RUN}" = true ] && return 0
  [ -d "${ASIDE}" ] && problem "${ASIDE}" "the folder of the agent 'agents' is still waiting to be moved"
  for name in "${NAMES[@]+${NAMES[@]}}"; do
    _is_old_agent_folder "${STATE}/${name}" "${name}" && problem "${STATE}/${name}" "still at the old path"
    [[ "${SYSTEM_ENV_NAMES}" != *" ${name} "* ]] && [ -f "${ETC}/${name}.env" ] && problem "${ETC}/${name}.env" "still at the old path"
    [[ "${SYSTEM_CONFIG_NAMES}" != *" ${name} "* ]] && [ -f "${ETC}/${name}_config.json" ] && problem "${ETC}/${name}_config.json" "still at the old path"
    [[ "${SYSTEM_POISE_NAMES}" != *" ${name} "* ]] && [ -f "${ETC}/poise/${name}.md" ] && problem "${ETC}/poise/${name}.md" "still at the old path"
  done
  return 0
}

# Key files, configs and poise in the old places that belong to no agent in the
# registry and are not the system's. Before 3.13 removing an agent left its key
# file and its poise behind, so these are most likely a removed agent's. They
# are named, never deleted: the script cannot know whose they are.
set_aside_unknown() {
  local path name kind target n
  for path in "${ETC}"/*.env "${ETC}"/*_config.json "${ETC}"/poise/*.md; do
    [ -f "${path}" ] || continue
    name="$(basename "${path}")"
    kind=""
    case "${path}" in
      *_config.json) name="${name%_config.json}"; [[ "${SYSTEM_CONFIG_NAMES}" == *" ${name} "* ]] && continue ;;
      *.env)         name="${name%.env}";         [[ "${SYSTEM_ENV_NAMES}" == *" ${name} "* ]] && continue ;;
      *.md)          name="${name%.md}"; kind="poise/"; [[ "${SYSTEM_POISE_NAMES}" == *" ${name} "* ]] && continue ;;
    esac
    _is_agent "${name}" && continue
    _is_agent "${name#agi-}" && continue
    # Never over a file set aside by an earlier run: the later one gets a number.
    target="${UNKNOWN}/${kind}$(basename "${path}")"
    n=1
    while [ -e "${target}" ]; do n=$((n + 1)); target="${UNKNOWN}/${kind}$(basename "${path}").${n}"; done
    if [ "${DRY_RUN}" = true ]; then
      SET_ASIDE=$((SET_ASIDE + 1)); say "would set aside: ${path} → ${target} (no agent has this name)"
      continue
    fi
    if mkdir -p "$(dirname "${target}")" 2>/dev/null && chmod 700 "${UNKNOWN}" "$(dirname "${target}")" 2>/dev/null \
        && mv -T "${path}" "${target}" 2>/dev/null; then
      [ "${IS_ROOT}" = true ] && chown -R "${WD_USER}:${WD_USER}" "${UNKNOWN}" 2>/dev/null
      SET_ASIDE=$((SET_ASIDE + 1)); say "set aside: ${path} → ${target} (no agent has this name)"
    else
      left "${path}" "no agent has this name, and it could not be set aside in ${UNKNOWN}"
    fi
  done
}

# ─── Run ─────────────────────────────────────────────
if [ "${IS_ROOT}" != true ]; then
  say "not run as root: files only root can see (poise, for one) are not listed, and owners are not set"
fi
if ! anything_to_move && [ ! -d "${ASIDE}" ]; then
  ensure_agents_folders
  rewrite_cycle_paths
  set_aside_unknown
  say "agent folders: nothing to move"
  [ "${PROBLEMS}" -eq 0 ] && exit 0
  exit 1
fi

if [ "${DRY_RUN}" != true ] && [ "${HOLD}" = true ]; then
  trap release EXIT
  hold
fi

# The agent named `agents`: its folder steps aside first.
if _is_agent "agents" && [ ! -d "${ASIDE}" ] && _is_old_agent_folder "${STATE}/agents" "agents"; then
  if [ "${DRY_RUN}" = true ]; then
    say "would move: ${STATE}/agents → $(agent_state_dir agents) (by way of ${ASIDE})"
    MOVED=$((MOVED + 1))
  else
    mv -T "${STATE}/agents" "${ASIDE}" || { problem "${STATE}/agents" "could not be set aside"; }
  fi
fi

ensure_agents_folders
for _name in "${NAMES[@]+${NAMES[@]}}"; do
  move_agent "${_name}"
done
rewrite_cycle_paths
check_nothing_left
set_aside_unknown

if [ "${DRY_RUN}" = true ]; then
  say "agent folders: ${MOVED} to move, ${SET_ASIDE} of no agent to set aside in ${UNKNOWN}, ${LEFT} left in place, ${PROBLEMS} that cannot be moved (dry run: nothing was changed)"
else
  say "agent folders: ${MOVED} moved, ${SET_ASIDE} of no agent set aside in ${UNKNOWN}, ${LEFT} left in place, ${PROBLEMS} not moved"
fi
[ "${PROBLEMS}" -eq 0 ] && exit 0
exit 1
