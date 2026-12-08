"""The two system accounts and their folders. The only Python code that knows their names.

The watchdog account runs the system; the COA account runs COA's cycles. Their
names are set once, at install, in setup.ini:

    [users]
    watchdog=watchdog
    coa=coa

setup.sh writes them to /etc/versa-agi/paths.env (VERSA_WATCHDOG_USER,
VERSA_COA_USER), which is what running code reads. No other code writes
`watchdog` or `coa` where it means an account (test_system_accounts_scan.py).

These are account names. The agent named `coa` in agents.db is COA whatever
its account is called (agent_paths.py), and the agents.db row named `watchdog`
is the system's own row.

`scripts/system_accounts.sh` gives the same answers to shell code;
test_system_accounts.py compares the two.

The environment is never asked: an agent sets its own, and paths.env is
watchdog's file.
"""

import os
import re

PATHS_ENV_FILE = "/etc/versa-agi/paths.env"
DEFAULT_WATCHDOG = "watchdog"
DEFAULT_COA = "coa"
AGENTS_GROUP = "agi_agents"
AGICTL_BIN = "/usr/local/lib/versa-agi/agictl"
_ACCOUNT = re.compile(r"[a-z_][a-z0-9_-]{0,31}")

_cache = {}


def paths_env_value(key, path=None):
    """The value of `key` in paths.env; "" when the file or the key is not there."""
    path = path or PATHS_ENV_FILE
    try:
        stamp = os.stat(path).st_mtime_ns
    except OSError:
        return ""
    cached = _cache.get(path)
    if not cached or cached[0] != stamp:
        values = {}
        try:
            with open(path, encoding="utf-8") as handle:
                for line in handle:
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    name, value = line.split("=", 1)
                    values.setdefault(name.strip(), value.strip().strip('"').strip("'"))
        except OSError:
            return ""
        cached = (stamp, values)
        _cache[path] = cached
    return cached[1].get(key, "")


def _account(key, default, path):
    name = paths_env_value(key, path)
    return name if _ACCOUNT.fullmatch(name) else default


def watchdog_user(path=None):
    """The account that runs the system."""
    return _account("VERSA_WATCHDOG_USER", DEFAULT_WATCHDOG, path)


def coa_user(path=None):
    """The account that runs COA's cycles."""
    return _account("VERSA_COA_USER", DEFAULT_COA, path)


def watchdog_home(path=None):
    return "/home/" + watchdog_user(path)


def coa_home(path=None):
    return "/home/" + coa_user(path)


def core_infra(path=None):
    """Where the system's own code is installed."""
    return paths_env_value("VERSA_CORE_INFRA", path) or watchdog_home(path) + "/core-infra"


def coa_env(path=None):
    """COA's workspace."""
    return paths_env_value("VERSA_COA_ENV", path) or coa_home(path) + "/coa-env"


def owned_by_watchdog(group=None, path=None):
    """The `owner:group` chown takes for a file of watchdog's; the group is watchdog's unless given."""
    watchdog = watchdog_user(path)
    return f"{watchdog}:{group or watchdog}"


def as_watchdog(path=None):
    """The start of a command line that runs as watchdog."""
    return ["sudo", "-u", watchdog_user(path)]


def as_coa(path=None):
    """The start of a command line that runs as the COA account."""
    return ["sudo", "-u", coa_user(path)]


def agictl_as_watchdog(path=None):
    """The start of an agictl command line run as watchdog (agitop's way in)."""
    return as_watchdog(path) + [AGICTL_BIN]
