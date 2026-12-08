"""Where an agent's files are. The only Python code that knows the layout.

COA's files are in the system's own folders. Every further agent's files are
in `agents/` folders, apart from the system's, so no agent name can share a
folder or a key file with the system (state_agent_folders.md):

    COA                                  a further agent
    /var/lib/versa-agi/coa/              /var/lib/versa-agi/agents/<name>/
    /etc/versa-agi/coa.env               /etc/versa-agi/agents/<name>.env
    /etc/versa-agi/coa_config.json       /etc/versa-agi/agents/<name>_config.json
    /etc/versa-agi/poise/coa.md          /etc/versa-agi/poise/agents/<name>.md

COA is the agent whose agents.db name is `coa`. Its OS account can have
another name (setup.ini [users] coa=); that never decides a path.

The watchdog account is part of the system and has no files here.

`scripts/agent_paths.sh` gives the same answers to shell code;
test_agent_paths.py compares the two. No other code builds these paths
(test_agent_paths_scan.py).

VERSA_STATE_DIR and VERSA_ETC_DIR move the two roots for the tests. sudo drops
both before agictl runs for an agent (they are not in env_keep).
"""

import glob
import os
import re

COA = "coa"
SYSTEM_ROW = "watchdog"  # the system's own row in agents.db: not an agent, no files here
AGENTS = "agents"
AGENT_NAME_MAX = 28  # "agi-" + name must fit Linux's 32-character user name
_NAME = re.compile(r"[a-z0-9][a-z0-9_-]*")
# Before 3.11.0 the only rule was the one Linux has for the account agi-<name>,
# so an agent from then can have a name that starts with "-" or "_". Its files
# are found all the same; nothing that could leave the folder is ever a name.
_EXISTING_NAME = re.compile(r"[a-z0-9_-]+")
_CONFIG_SUFFIX = "_config.json"
_ENV_SUFFIX = ".env"


def state_root():
    return os.environ.get("VERSA_STATE_DIR") or "/var/lib/versa-agi"


def etc_root():
    return os.environ.get("VERSA_ETC_DIR") or "/etc/versa-agi"


def name_ok(name):
    """True when `name` can be a new agent's name: the rule `agictl agent add` applies."""
    return (isinstance(name, str) and bool(_NAME.fullmatch(name))
            and len(name) <= AGENT_NAME_MAX)


def name_has_files(name):
    """True when `name` can be the name of an agent that exists, so has files here."""
    return (isinstance(name, str) and bool(_EXISTING_NAME.fullmatch(name))
            and len(name) <= AGENT_NAME_MAX)


def _checked(name):
    if not name_has_files(name):
        raise ValueError(f"not an agent name: {name!r}")
    return name


def state_agents_dir(root=None):
    """The folder that holds every further agent's data folder."""
    return os.path.join(root or state_root(), AGENTS)


def etc_agents_dir(root=None):
    """The folder that holds every further agent's key file and config."""
    return os.path.join(root or etc_root(), AGENTS)


def poise_agents_dir(root=None):
    """The folder that holds every further agent's poise."""
    return os.path.join(root or etc_root(), "poise", AGENTS)


def state_dir(name, root=None):
    """The agent's data folder. `root` stands in for /var/lib/versa-agi (tests)."""
    if _checked(name) == COA:
        return os.path.join(root or state_root(), COA)
    return os.path.join(state_agents_dir(root), name)


def env_file(name, root=None):
    """The key file Lifeline loads into the agent's cycle. `root` stands in for /etc/versa-agi."""
    if _checked(name) == COA:
        return os.path.join(root or etc_root(), COA + _ENV_SUFFIX)
    return os.path.join(etc_agents_dir(root), name + _ENV_SUFFIX)


def config_file(name, root=None):
    """The agent's config: identity, VersaVoice account, Primary User."""
    if _checked(name) == COA:
        return os.path.join(root or etc_root(), COA + _CONFIG_SUFFIX)
    return os.path.join(etc_agents_dir(root), name + _CONFIG_SUFFIX)


def poise_file(name, root=None):
    """The poise Lifeline puts into the agent's system prompt."""
    if _checked(name) == COA:
        return os.path.join(root or etc_root(), "poise", COA + ".md")
    return os.path.join(poise_agents_dir(root), name + ".md")


def _named(pattern, suffix):
    found = []
    for path in sorted(glob.glob(pattern)):
        name = os.path.basename(path)
        name = name[:-len(suffix)] if suffix else name
        if name_has_files(name) and name != COA:
            found.append((name, path))
    return found


def config_files():
    """[(name, path)] of every agent config that exists: COA's first, then the further agents'.

    The system's own files (server_config.json, client_config.json) are never in this list.
    """
    coa = config_file(COA)
    first = [(COA, coa)] if os.path.isfile(coa) else []
    return first + [(n, p) for n, p in
                    _named(os.path.join(etc_agents_dir(), "*" + _CONFIG_SUFFIX), _CONFIG_SUFFIX)
                    if os.path.isfile(p)]


def env_files():
    """[(name, path)] of every agent key file that exists: COA's first, then the further agents'.

    The system's own key files (provider_keys.env and the others) are never in this list.
    """
    coa = env_file(COA)
    first = [(COA, coa)] if os.path.isfile(coa) else []
    return first + [(n, p) for n, p in
                    _named(os.path.join(etc_agents_dir(), "*" + _ENV_SUFFIX), _ENV_SUFFIX)
                    if os.path.isfile(p)]


def state_dirs():
    """[(name, path)] of every agent data folder that exists: COA's first, then the further agents'."""
    coa = state_dir(COA)
    first = [(COA, coa)] if os.path.isdir(coa) else []
    return first + [(n, p) for n, p in _named(os.path.join(state_agents_dir(), "*"), "")
                    if os.path.isdir(p)]


def name_from_config(path):
    """The agent a config file belongs to, from its file name; "" when it is not an agent config."""
    base = os.path.basename(path or "")
    if not base.endswith(_CONFIG_SUFFIX):
        return ""
    name = base[:-len(_CONFIG_SUFFIX)]
    return name if name_has_files(name) else ""
