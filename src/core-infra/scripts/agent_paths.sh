#!/usr/bin/env bash
# Sourced by lifeline.sh, setup.sh, restore.sh, audit_permissions.sh, rekey.sh,
# health_checks.sh, shutdown_guard.sh and migrate_agent_folders.sh.
#
# Where an agent's files are. The only shell code that knows the layout
# (state_agent_folders.md). agent_paths.py gives the same answers to Python;
# test_agent_paths.py compares the two.
#
#     COA                                  a further agent
#     /var/lib/versa-agi/coa/              /var/lib/versa-agi/agents/<name>/
#     /etc/versa-agi/coa.env               /etc/versa-agi/agents/<name>.env
#     /etc/versa-agi/coa_config.json       /etc/versa-agi/agents/<name>_config.json
#     /etc/versa-agi/poise/coa.md          /etc/versa-agi/poise/agents/<name>.md
#
# COA is the agent whose agents.db name is `coa`. Its OS account can have
# another name (setup.ini [users] coa=); that never decides a path.
# The watchdog account is part of the system and has no files here.
#
# A function given something that is not an agent name prints nothing and
# returns 1. VERSA_STATE_DIR and VERSA_ETC_DIR move the two roots for the tests.

AGENT_NAME_MAX=28  # "agi-" + name must fit Linux's 32-character user name
AGENT_COA_NAME="coa"            # COA, whatever its account is called
AGENT_SYSTEM_ROW="watchdog"     # the system's own row in agents.db: not an agent, no files here

agent_state_root() { printf '%s\n' "${VERSA_STATE_DIR:-/var/lib/versa-agi}"; }
agent_etc_root()   { printf '%s\n' "${VERSA_ETC_DIR:-/etc/versa-agi}"; }

# A new agent's name: the rule `agictl agent add` applies.
agent_name_ok() {
  local LC_ALL=C  # [a-z] must not match capitals, whatever the locale
  [[ "${1:-}" =~ ^[a-z0-9][a-z0-9_-]*$ ]] && [ "${#1}" -le "${AGENT_NAME_MAX}" ]
}

# The name of an agent that exists, so has files here. Before 3.11.0 the only
# rule was the one Linux has for the account agi-<name>, so an agent from then
# can have a name that starts with "-" or "_". Nothing that could leave the
# folder is ever a name.
agent_name_has_files() {
  local LC_ALL=C
  [[ "${1:-}" =~ ^[a-z0-9_-]+$ ]] && [ "${#1}" -le "${AGENT_NAME_MAX}" ]
}

# The folders that hold every further agent's data folder, key file and config, and poise.
agent_state_agents_dir() { printf '%s/agents\n' "$(agent_state_root)"; }
agent_etc_agents_dir()   { printf '%s/agents\n' "$(agent_etc_root)"; }
agent_poise_agents_dir() { printf '%s/poise/agents\n' "$(agent_etc_root)"; }

# The agent's data folder.
agent_state_dir() {
  agent_name_has_files "${1:-}" || return 1
  if [ "$1" = "coa" ]; then printf '%s/coa\n' "$(agent_state_root)"
  else printf '%s/%s\n' "$(agent_state_agents_dir)" "$1"; fi
}

# The key file Lifeline loads into the agent's cycle.
agent_env_file() {
  agent_name_has_files "${1:-}" || return 1
  if [ "$1" = "coa" ]; then printf '%s/coa.env\n' "$(agent_etc_root)"
  else printf '%s/%s.env\n' "$(agent_etc_agents_dir)" "$1"; fi
}

# The agent's config: identity, VersaVoice account, Primary User.
agent_config_file() {
  agent_name_has_files "${1:-}" || return 1
  if [ "$1" = "coa" ]; then printf '%s/coa_config.json\n' "$(agent_etc_root)"
  else printf '%s/%s_config.json\n' "$(agent_etc_agents_dir)" "$1"; fi
}

# The poise Lifeline puts into the agent's system prompt.
agent_poise_file() {
  agent_name_has_files "${1:-}" || return 1
  if [ "$1" = "coa" ]; then printf '%s/poise/coa.md\n' "$(agent_etc_root)"
  else printf '%s/%s.md\n' "$(agent_poise_agents_dir)" "$1"; fi
}

# One path a line: every agent config that exists, COA's first. The system's
# own files (server_config.json, client_config.json) are never in this list.
agent_config_files() {
  local f name
  f="$(agent_config_file coa)"; [ -f "${f}" ] && printf '%s\n' "${f}"
  for f in "$(agent_etc_agents_dir)"/*_config.json; do
    [ -f "${f}" ] || continue
    name="$(basename "${f}" _config.json)"
    agent_name_has_files "${name}" && [ "${name}" != "coa" ] && printf '%s\n' "${f}"
  done
  return 0
}

# One path a line: every agent key file that exists, COA's first. The system's
# own key files (provider_keys.env and the others) are never in this list.
agent_env_files() {
  local f name
  f="$(agent_env_file coa)"; [ -f "${f}" ] && printf '%s\n' "${f}"
  for f in "$(agent_etc_agents_dir)"/*.env; do
    [ -f "${f}" ] || continue
    name="$(basename "${f}" .env)"
    agent_name_has_files "${name}" && [ "${name}" != "coa" ] && printf '%s\n' "${f}"
  done
  return 0
}

# One path a line: every agent data folder that exists, COA's first.
agent_state_dirs() {
  local d name
  d="$(agent_state_dir coa)"; [ -d "${d}" ] && printf '%s\n' "${d}"
  for d in "$(agent_state_agents_dir)"/*; do
    [ -d "${d}" ] || continue
    name="$(basename "${d}")"
    agent_name_has_files "${name}" && [ "${name}" != "coa" ] && printf '%s\n' "${d}"
  done
  return 0
}

# The agent a config file belongs to, from its file name; nothing when it is not an agent config.
agent_name_from_config() {
  local base name
  base="$(basename "${1:-}")"
  case "${base}" in *_config.json) ;; *) return 1 ;; esac
  name="${base%_config.json}"
  agent_name_has_files "${name}" && printf '%s\n' "${name}"
}
