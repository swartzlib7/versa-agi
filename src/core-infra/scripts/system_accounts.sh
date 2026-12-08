#!/usr/bin/env bash
# Sourced by the agictl, agitop and vcoa launchers, audit_permissions.sh,
# rekey.sh, health_checks.sh and watchdog.sh.
#
# The two system accounts and their folders. The only shell code that reads
# their names for a running system. system_accounts.py gives the same answers
# to Python; test_system_accounts.py compares the two.
#
# The names are set once, at install, in setup.ini:
#
#     [users]
#     watchdog=watchdog
#     coa=coa
#
# setup.sh writes them to /etc/versa-agi/paths.env (VERSA_WATCHDOG_USER,
# VERSA_COA_USER). setup.sh, backup.sh and uninstall.sh read setup.ini itself,
# and restore.sh reads the backup's manifest, because they run when paths.env
# may not be there.
#
# These are account names. The agent named `coa` in agents.db is COA whatever
# its account is called (agent_paths.sh).
#
# The environment is never asked: an agent sets its own, and paths.env is
# watchdog's file. A test sets SYSTEM_PATHS_ENV after sourcing this file.

SYSTEM_PATHS_ENV="/etc/versa-agi/paths.env"

# The value of a key in paths.env; nothing when the file or the key is not there.
system_paths_value() {
  [ -r "${SYSTEM_PATHS_ENV}" ] || return 0
  sed -n "s/^${1}=//p" "${SYSTEM_PATHS_ENV}" 2>/dev/null | head -1 | sed -e 's/^["'\'']//' -e 's/["'\'']$//'
}

_system_account() {
  local LC_ALL=C name
  name="$(system_paths_value "$1")"
  if [[ "${name}" =~ ^[a-z_][a-z0-9_-]{0,31}$ ]]; then printf '%s\n' "${name}"; else printf '%s\n' "$2"; fi
}

# The account that runs the system, and the account that runs COA's cycles.
system_watchdog_user() { _system_account VERSA_WATCHDOG_USER watchdog; }
system_coa_user()      { _system_account VERSA_COA_USER coa; }

system_watchdog_home() { printf '/home/%s\n' "$(system_watchdog_user)"; }
system_coa_home()      { printf '/home/%s\n' "$(system_coa_user)"; }

# Where the system's own code is installed.
system_core_infra() {
  local dir; dir="$(system_paths_value VERSA_CORE_INFRA)"
  printf '%s\n' "${dir:-$(system_watchdog_home)/core-infra}"
}

# COA's workspace.
system_coa_env() {
  local dir; dir="$(system_paths_value VERSA_COA_ENV)"
  printf '%s\n' "${dir:-$(system_coa_home)/coa-env}"
}
