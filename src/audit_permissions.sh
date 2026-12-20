#!/bin/bash
# ─────────────────────────────────────────────────────
# Versa AGi — OPS Manifest Permissions Audit
# Audits deployed file system against the permissions manifest
# (design/spec/state/state_paths_permissions.md)
# Run as: sudo ./audit_permissions.sh
# ─────────────────────────────────────────────────────

set -euo pipefail

# Where an agent's files are (state_agent_folders.md): beside this script once
# installed, under core-infra/scripts in the repo.
_SELF_DIR="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")"
for _paths_lib in "${_SELF_DIR}/agent_paths.sh" "${_SELF_DIR}/core-infra/scripts/agent_paths.sh" \
                  "/usr/local/lib/versa-agi/agent_paths.sh"; do
  if [ -f "${_paths_lib}" ]; then
    # shellcheck source=core-infra/scripts/agent_paths.sh
    source "${_paths_lib}"
    break
  fi
done
declare -F agent_state_dir >/dev/null || { echo "agent_paths.sh not found: run setup.sh --update" >&2; exit 1; }
# The two system accounts, as setup.ini [users] names them (system_accounts.sh, beside agent_paths.sh).
if [ -f "$(dirname "${_paths_lib}")/system_accounts.sh" ]; then
  # shellcheck source=core-infra/scripts/system_accounts.sh
  source "$(dirname "${_paths_lib}")/system_accounts.sh"
fi
declare -F system_watchdog_user >/dev/null || { echo "system_accounts.sh not found: run setup.sh --update" >&2; exit 1; }
WD_USER="$(system_watchdog_user)"
COA_USER="$(system_coa_user)"

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'
BOLD='\033[1m'
DIM='\033[2m'

PASS=0
FAIL=0
WARN=0

check() {
  local path="$1"
  local expected_owner="$2"
  local expected_mode="$3"
  local label="${4:-}"

  if [ ! -e "${path}" ]; then
    echo -e "  ${YELLOW}SKIP${NC}  ${path} — does not exist ${DIM}(${label})${NC}"
    WARN=$((WARN + 1))
    return
  fi

  local actual_owner actual_mode
  # Use stat -L to dereference symlinks (Linux symlinks always report 777)
  actual_owner=$(stat -L -c '%U:%G' "${path}" 2>/dev/null)
  actual_mode=$(stat -L -c '%a' "${path}" 2>/dev/null)

  local owner_ok=true
  local mode_ok=true

  if [ "${actual_owner}" != "${expected_owner}" ]; then
    owner_ok=false
  fi
  if [ "${actual_mode}" != "${expected_mode}" ]; then
    mode_ok=false
  fi

  if [ "${owner_ok}" = true ] && [ "${mode_ok}" = true ]; then
    echo -e "  ${GREEN}PASS${NC}  ${path} ${DIM}(${expected_owner} ${expected_mode})${NC}"
    PASS=$((PASS + 1))
  else
    echo -e "  ${RED}FAIL${NC}  ${path}"
    if [ "${owner_ok}" = false ]; then
      echo -e "        owner: expected ${BOLD}${expected_owner}${NC}, got ${RED}${actual_owner}${NC}"
    fi
    if [ "${mode_ok}" = false ]; then
      echo -e "        mode:  expected ${BOLD}${expected_mode}${NC}, got ${RED}${actual_mode}${NC}"
    fi
    if [ -n "${label}" ]; then
      echo -e "        ${DIM}(${label})${NC}"
    fi
    FAIL=$((FAIL + 1))
  fi
}

echo ""
echo -e "${BOLD}═══ Versa AGi OPS Manifest Audit ═══${NC}"
echo ""

# ──────────────────────────────────────────────────────
# §IX.2 — /etc/versa-agi/
# ──────────────────────────────────────────────────────
echo -e "${BOLD}── /etc/versa-agi/ — Configuration & Security ──${NC}"
check "/etc/versa-agi"                      "${WD_USER}:${WD_USER}"  "751"  "Config root dir"
check "/etc/versa-agi/coa_config.json"      "${WD_USER}:${WD_USER}"  "600"  "COA runtime config (holds the VersaVoice API token)"
check "/etc/versa-agi/paths.env"            "${WD_USER}:${COA_USER}"       "644"  "System paths"
check "/etc/versa-agi/setup.ini"            "${WD_USER}:${WD_USER}"  "600"  "Setup config (holds keys: no agent account reads it)"
check "/etc/versa-agi/models.ini"           "${WD_USER}:agi_agents"  "640"  "Model catalog"
check "/etc/versa-agi/install-acceptance.json" "${WD_USER}:${WD_USER}" "640" "Install acceptance"
check "/etc/versa-agi/registration.conf"    "${WD_USER}:${WD_USER}"  "640"  "Registration infra"
check "/etc/versa-agi/provider_keys.env"    "${WD_USER}:${WD_USER}"  "600"  "Provider API keys"
[ -f "/etc/versa-agi/balance_keys.env" ] && check "/etc/versa-agi/balance_keys.env" "${WD_USER}:${WD_USER}" "600" "Management keys (balance only)"

# The folders that hold further agents' key files, configs and poise: watchdog alone.
check "$(agent_etc_agents_dir)"             "${WD_USER}:${WD_USER}"  "750"  "Further agents' key files and configs"
check "$(agent_poise_agents_dir)"           "${WD_USER}:${WD_USER}"  "750"  "Further agents' poise"
# Files of no agent that the 3.13 move found in the old place. There only when it found some.
[ -d "$(agent_etc_root)/unknown" ] && check "$(agent_etc_root)/unknown" "${WD_USER}:${WD_USER}"  "700"  "Files of no agent, set aside by the 3.13 move"
# Further agents' key files (watchdog alone, 600)
while IFS= read -r envf; do
  [ "${envf}" = "/etc/versa-agi/coa.env" ] && continue
  check "${envf}" "${WD_USER}:${WD_USER}" "600" "Agent env: $(basename "${envf%.env}")"
done < <(agent_env_files)
check "/etc/versa-agi/coa.env"              "${WD_USER}:${WD_USER}"  "600"  "COA env vars"

# Topology configs (not per-agent registry entries)
check "/etc/versa-agi/server_config.json" "${WD_USER}:${WD_USER}" "640" "Server topology config"
check "/etc/versa-agi/client_config.json" "${WD_USER}:${WD_USER}" "640" "Client topology config"

# Sub-agent configs: watchdog alone, 600. Each holds the VersaVoice API token.
AGENTS_DB="/var/lib/versa-agi/agents.db"
if [ -f "${AGENTS_DB}" ]; then
  while IFS='|' read -r agent_name os_user; do
    [ -n "${agent_name}" ] || continue
    cfg="$(agent_config_file "${agent_name}")" || continue
    check "${cfg}" "${WD_USER}:${WD_USER}" "600" "Sub-agent ${agent_name} config"
    [ -f "$(agent_poise_file "${agent_name}")" ] && check "$(agent_poise_file "${agent_name}")" "${WD_USER}:${WD_USER}" "640" "Sub-agent ${agent_name} poise"
  done < <(sqlite3 "${AGENTS_DB}" "SELECT name, os_user FROM agents WHERE name NOT IN ('watchdog','coa') AND status != 'removed';" 2>/dev/null || true)
fi

check "/etc/versa-agi/poise"              "${WD_USER}:${WD_USER}"  "750"  "Poise dir"
check "/etc/versa-agi/poise/coa.md"       "${WD_USER}:${WD_USER}"  "640"  "COA poise"
check "/etc/versa-agi/poise/task_protocol.md" "${WD_USER}:${WD_USER}" "640" "Task protocol"
check "/etc/versa-agi/vault"              "${WD_USER}:${COA_USER}"       "750"  "Vault dir"

# Poise roles
if [ -d "/etc/versa-agi/poise/roles" ]; then
  check "/etc/versa-agi/poise/roles"      "${WD_USER}:${COA_USER}"       "750"  "Roles dir"
  for role_dir in /etc/versa-agi/poise/roles/*/; do
    [ -d "${role_dir}" ] || continue
    role_name=$(basename "${role_dir}")
    check "${role_dir}" "${WD_USER}:${COA_USER}" "750" "Role dir: ${role_name}"
    check "${role_dir}poise.md" "${WD_USER}:${COA_USER}" "440" "Role poise: ${role_name}"
    check "${role_dir}role.ini" "${WD_USER}:${COA_USER}" "440" "Role ini: ${role_name}"
  done
fi

echo ""

# ──────────────────────────────────────────────────────
# §IX.2 — /var/lib/versa-agi/
# ──────────────────────────────────────────────────────
echo -e "${BOLD}── /var/lib/versa-agi/ — Persistent Data ──${NC}"
check "/var/lib/versa-agi"                "${WD_USER}:${WD_USER}"  "755"  "Data root"
check "$(agent_state_agents_dir)"         "${WD_USER}:agi_agents" "710" "Further agents' data folders (agents pass through, cannot list)"
check "/var/lib/versa-agi/agents.db"      "${WD_USER}:${COA_USER}"       "640"  "Agent registry"
check "/var/lib/versa-agi/messages.db"    "${WD_USER}:${COA_USER}"       "640"  "Messages DB"
check "/var/lib/versa-agi/coa/tasks.db"   "${WD_USER}:${COA_USER}"       "640"  "Tasks DB"
check "/var/lib/versa-agi/coa/cycles.db"  "${WD_USER}:${COA_USER}"       "640"  "Cycles DB"
check "/var/lib/versa-agi/organization.db" "${WD_USER}:${COA_USER}"      "640"  "Organization DB"
check "/var/lib/versa-agi/coa"            "${WD_USER}:${COA_USER}"       "750"  "COA data dir"
check "/var/lib/versa-agi/search-cache"   "${WD_USER}:${WD_USER}"  "700"  "Web search answers kept for a few minutes"
check "/var/lib/versa-agi/knowledge"      "${WD_USER}:${WD_USER}"  "700"  "Knowledge collections: the index of documents COA was given"
check "/var/lib/versa-agi/coa/cycles"     "${COA_USER}:${COA_USER}"            "755"  "COA cycles dir"
check "/var/lib/versa-agi/coa/run"        "${WD_USER}:agi_agents" "2750" "COA per-cycle files (setgid: files take agi_agents)"
check "/var/lib/versa-agi/coa/status.json" "${WD_USER}:${COA_USER}"      "640"  "COA status (§IX.2)"
check "/var/lib/versa-agi/coa/last_prompt.txt" "${WD_USER}:${COA_USER}"  "660"  "Last prompt (§IX.2 — group-write for harness)"
check "/var/lib/versa-agi/archive"           "${WD_USER}:${WD_USER}"  "700"  "Archive dir (removed agents' homes)"
check "/var/lib/versa-agi/registration-status.json" "${WD_USER}:${WD_USER}" "640" "Registration status cache"

echo ""

# ──────────────────────────────────────────────────────
# §IX.2 — /var/log/
# ──────────────────────────────────────────────────────
echo -e "${BOLD}── /var/log/ — Logs ──${NC}"
check "/var/log/versa-agi-lifeline.log"   "${WD_USER}:${WD_USER}"  "644"  "Lifeline log"
echo ""

# ──────────────────────────────────────────────────────
# §IX.2 — /usr/local/
# ──────────────────────────────────────────────────────
echo -e "${BOLD}── /usr/local/ — System Binaries ──${NC}"
check "/usr/local/bin/agictl"             "root:root"          "755"  "agictl wrapper"
check "/usr/local/lib/versa-agi/agictl"   "root:root"          "755"  "agictl binary"
check "/usr/local/bin/agitop"             "root:root"          "755"  "agitop launcher"
check "/usr/local/bin/versa-agi-backup"   "root:root"          "755"  "Backup symlink"
check "/usr/local/bin/versa-agi-uninstall" "root:root"         "755"  "Uninstall symlink"
check "/usr/local/bin/versa-agi-update"   "root:root"          "755"  "Update symlink"
check "/usr/local/bin/versa-agi-rekey"    "root:root"          "755"  "Rekey symlink"
echo ""

# ──────────────────────────────────────────────────────
# §IX.3 — Core Infrastructure
# ──────────────────────────────────────────────────────
echo -e "${BOLD}── /home/${WD_USER}/core-infra/ — Core Infrastructure ──${NC}"
CI="$(system_core_infra)"
check "${CI}"                              "${WD_USER}:${WD_USER}"  "755"  "Core infra root"
check "${CI}/lifeline.sh"                  "${WD_USER}:${WD_USER}"  "755"  "Lifeline script"
check "${CI}/watchdog.sh"                  "${WD_USER}:${WD_USER}"  "755"  "Watchdog script"
check "${CI}/config/coa_poise.md"          "${WD_USER}:${WD_USER}"  "640"  "Poise source"
check "${CI}/config/task_protocol.md"      "${WD_USER}:${WD_USER}"  "640"  "Task protocol source"
check "${CI}/bin/agictl"                   "${WD_USER}:${WD_USER}"  "755"  "agictl source"
check "${CI}/bin/agictl-wrapper"           "${WD_USER}:${WD_USER}"  "755"  "agictl wrapper source"
echo ""

# ──────────────────────────────────────────────────────
# §IX.4 — COA Environment
# ──────────────────────────────────────────────────────
echo -e "${BOLD}── /home/${COA_USER}/coa-env/ — COA Environment ──${NC}"
COA="$(system_coa_env)"
# Traversal chain: sub-agents must be able to reach workspace/ via symlinks
check "/home/${COA_USER}"                          "${COA_USER}:${COA_USER}"            "755"  "COA home (traversable by agi_agents)"
check "${COA}"                             "${COA_USER}:${COA_USER}"            "755"  "COA env (traversable by agi_agents)"
check "${COA}/.agent"                      "${COA_USER}:${COA_USER}"            "770"  ".agent dir (closed to the other agents)"
check "${COA}/.agent/poise.md"             "${WD_USER}:${COA_USER}"       "640"  ".agent/poise.md (copied by Lifeline)"
check "${COA}/.agent/docs"                 "${COA_USER}:agi_agents"     "755"  "COA docs dir"
check "${COA}/.agent/docs/versa_agi_readme.md" "${WD_USER}:agi_agents" "440" "Product README (COA consult)"
check "${COA}/.agent/skills"               "${COA_USER}:agi_agents"     "775"  "Skills dir"
check "${COA}/workspace"                   "${COA_USER}:agi_agents"     "2770"  "Workspace dir (setgid for cross-agent collaboration §3.6)"
check "${COA}/attachments"                "${COA_USER}:agi_agents"     "2770" "Attachments dir (setgid, matches workspace/)"
echo ""

# ──────────────────────────────────────────────────────
# §IX.4 — Sub-Agent Environments
# ──────────────────────────────────────────────────────
echo -e "${BOLD}── Sub-Agent Environments ──${NC}"
# Find sub-agents from agents.db (AGENTS_DB set in §IX.2 block above)
if [ -f "${AGENTS_DB:-/var/lib/versa-agi/agents.db}" ]; then
  AGENTS_DB="${AGENTS_DB:-/var/lib/versa-agi/agents.db}"
  SUB_AGENTS=$(sqlite3 "${AGENTS_DB}" "SELECT name || '|' || os_user FROM agents WHERE name NOT IN ('watchdog','coa') AND status != 'removed';" 2>/dev/null || true)
  for agent_row in ${SUB_AGENTS}; do
    agent="${agent_row%%|*}"
    os_user="${agent_row##*|}"
    echo -e "  ${BOLD}[${agent}]${NC}  (os_user: ${os_user})"
    AHOME="/home/${os_user}"
    check "${AHOME}"                        "${os_user}:agi_govern"   "770"  "Home dir (closed to the other agents)"
    check "${AHOME}/.agent"                 "${os_user}:agi_agents"   "770"  ".agent dir"
    check "${AHOME}/.agent/skills"          "${os_user}:agi_agents"   "775"  "Skills dir"
    check "${AHOME}/workspace"              "${os_user}:agi_agents"   "2770" "Workspace dir (setgid)"
    # §IX.2 the agent's data folder (under agents/, apart from the system's folders)
    VDATA="$(agent_state_dir "${agent}")" || continue
    check "${VDATA}"                 "${WD_USER}:${os_user}"     "750"  "Data dir"
    check "${VDATA}/cycles"          "${os_user}:${os_user}"   "755"  "Cycles dir"
    check "${VDATA}/run"             "${WD_USER}:agi_agents"     "2750" "Per-cycle files (setgid: files take agi_agents)"
    check "${VDATA}/last_prompt.txt" "${WD_USER}:${os_user}"     "660"  "Last prompt (group-write for harness)"
    check "${VDATA}/poise.md"        "${WD_USER}:${os_user}"     "640"  "Poise template"
    check "${VDATA}/duties.md"       "${WD_USER}:${os_user}"     "640"  "Duties file"
    # §IX.4 Sub-agent files — git identity, SSH keypair
    check "${AHOME}/README.md"              "${os_user}:agi_agents"   "664"  "README"
    check "${AHOME}/.gitconfig"             "${os_user}:agi_agents"   "644"  "Git config"
    check "${AHOME}/.git-credentials"       "${os_user}:agi_agents"   "600"  "Git credentials"
    check "${AHOME}/.ssh"                   "${os_user}:agi_agents"   "700"  "SSH dir (keys enforced by restab: private=600, pub=644)"
    echo ""
  done
else
  echo -e "  ${YELLOW}SKIP${NC}  agents.db not found — cannot enumerate sub-agents"
fi

# ──────────────────────────────────────────────────────
# §IX.5 — CRON & Sudoers
# ──────────────────────────────────────────────────────
echo -e "${BOLD}── CRON & Sudoers ──${NC}"
check "/etc/sudoers.d/versa_agi_agictl"   "root:root"          "440"  "agictl sudoers"
check "/etc/sudoers.d/versa_agi_watchdog" "root:root"          "440"  "watchdog sudoers"
check "/etc/sudoers.d/versa_agi_watchdog_root" "root:root"     "440"  "watchdog root sudoers"
# The rule that let watchdog run apt-get with any arguments must be gone.
if [ -e /etc/sudoers.d/versa_agi_pkg_installer ]; then
  echo -e "  ${RED}FAIL${NC}  /etc/sudoers.d/versa_agi_pkg_installer is still present"
  FAIL=$((FAIL + 1))
else
  echo -e "  ${GREEN}PASS${NC}  no apt-get sudoers rule"
  PASS=$((PASS + 1))
fi

# Check agi_agents group membership
echo ""
echo -e "${BOLD}── agi_agents Group Membership ──${NC}"
AGI_MEMBERS=$(getent group agi_agents 2>/dev/null | cut -d: -f4 || true)
echo -e "  Members: ${AGI_MEMBERS:-<none>}"
for expected in "${COA_USER}" "${WD_USER}"; do
  if echo ",${AGI_MEMBERS}," | grep -q ",${expected},"; then
    echo -e "  ${GREEN}PASS${NC}  ${expected} is in agi_agents"
    PASS=$((PASS + 1))
  else
    echo -e "  ${RED}FAIL${NC}  ${expected} is NOT in agi_agents"
    FAIL=$((FAIL + 1))
  fi
done
for agent_row in ${SUB_AGENTS:-}; do
  _os_user="${agent_row##*|}"
  if echo ",${AGI_MEMBERS}," | grep -q ",${_os_user},"; then
    echo -e "  ${GREEN}PASS${NC}  ${_os_user} is in agi_agents"
    PASS=$((PASS + 1))
  else
    echo -e "  ${RED}FAIL${NC}  ${_os_user} is NOT in agi_agents"
    FAIL=$((FAIL + 1))
  fi
done

# Check SUDO_USER in agi_agents
SUDO_USER_CHECK="${SUDO_USER:-}"
if [ -n "${SUDO_USER_CHECK}" ]; then
  if echo ",${AGI_MEMBERS}," | grep -q ",${SUDO_USER_CHECK},"; then
    echo -e "  ${GREEN}PASS${NC}  ${SUDO_USER_CHECK} (Primary User) is in agi_agents"
    PASS=$((PASS + 1))
  else
    echo -e "  ${RED}FAIL${NC}  ${SUDO_USER_CHECK} (Primary User) is NOT in agi_agents"
    FAIL=$((FAIL + 1))
  fi
fi

# agi_govern: who may enter every agent's home. COA and watchdog must be in;
# no agent other than COA may be.
echo ""
echo -e "${BOLD}── agi_govern Group Membership ──${NC}"
GOVERN_MEMBERS=$(getent group agi_govern 2>/dev/null | cut -d: -f4 || true)
echo -e "  Members: ${GOVERN_MEMBERS:-<none>}"
for _must in "${COA_USER}" "${WD_USER}"; do
  if echo ",${GOVERN_MEMBERS}," | grep -q ",${_must},"; then
    echo -e "  ${GREEN}PASS${NC}  ${_must} is in agi_govern"
    PASS=$((PASS + 1))
  else
    echo -e "  ${RED}FAIL${NC}  ${_must} is NOT in agi_govern (it cannot enter the agents' homes)"
    FAIL=$((FAIL + 1))
  fi
done
for _member in ${GOVERN_MEMBERS//,/ }; do
  case "${_member}" in
    agi-*)
      echo -e "  ${RED}FAIL${NC}  ${_member} is in agi_govern (it can enter the other agents' homes)"
      FAIL=$((FAIL + 1))
      ;;
  esac
done

# watchdog's own group opens its home, the poise folder and config files: no
# agent account may be a member.
echo ""
echo -e "${BOLD}── ${WD_USER} Group Membership ──${NC}"
WD_MEMBERS=$(getent group "${WD_USER}" 2>/dev/null | cut -d: -f4 || true)
echo -e "  Members: ${WD_MEMBERS:-<none>}"
_wd_bad=""
for _member in ${WD_MEMBERS//,/ }; do
  case "${_member}" in "${COA_USER}"|agi-*) _wd_bad="${_wd_bad} ${_member}" ;; esac
done
if [ -z "${_wd_bad}" ]; then
  echo -e "  ${GREEN}PASS${NC}  no agent account is in group ${WD_USER}"
  PASS=$((PASS + 1))
else
  echo -e "  ${RED}FAIL${NC}  agent account(s) in group ${WD_USER}:${_wd_bad}"
  FAIL=$((FAIL + 1))
fi

# agi_spawn: the accounts watchdog may run commands as. Agents only.
echo ""
echo -e "${BOLD}── agi_spawn Group Membership ──${NC}"
SPAWN_MEMBERS=$(getent group agi_spawn 2>/dev/null | cut -d: -f4 || true)
echo -e "  Members: ${SPAWN_MEMBERS:-<none>}"
for _must in "${COA_USER}" $(for agent_row in ${SUB_AGENTS:-}; do echo "${agent_row##*|}"; done); do
  if echo ",${SPAWN_MEMBERS}," | grep -q ",${_must},"; then
    echo -e "  ${GREEN}PASS${NC}  ${_must} is in agi_spawn"
    PASS=$((PASS + 1))
  else
    echo -e "  ${RED}FAIL${NC}  ${_must} is NOT in agi_spawn (watchdog cannot start its cycles)"
    FAIL=$((FAIL + 1))
  fi
done
for _member in ${SPAWN_MEMBERS//,/ }; do
  case "${_member}" in
    "${COA_USER}"|agi-*) ;;
    *)
      echo -e "  ${RED}FAIL${NC}  ${_member} is in agi_spawn and is not an agent (watchdog can run commands as it)"
      FAIL=$((FAIL + 1))
      ;;
  esac
done

echo ""
echo -e "${BOLD}═══════════════════════════════════════════${NC}"
echo -e "  ${GREEN}PASS${NC}: ${PASS}  ${RED}FAIL${NC}: ${FAIL}  ${YELLOW}SKIP${NC}: ${WARN}"
echo -e "${BOLD}═══════════════════════════════════════════${NC}"
echo ""

if [ "${FAIL}" -gt 0 ]; then
  exit 1
fi
