"""Whose Linux account the script of a Script Task runs as.

Lifeline's command (`agictl task run-due-scripts`) runs as the system account.
A script an agent wrote never does: it is started as the account of the agent
the task is assigned to, the way `agictl execute` starts a caller's script
(caller_script.py). This file says which account that is, and refuses a task
whose agent has no account a script can be started as.

The account is read from the agents table by the agent's name. Who called the
command is not asked: the script runs as the task's agent whoever that was.

Two more rules keep one agent's script from running as another agent:

- A Script Task is added or changed by its own agent, by COA or by the Primary
  User (`caller`, `manage_problem`).
- A script is started only when its file belongs to the task's agent, to COA
  or to root (`file_owners`). The runner checks the file itself.

Lookups only: the agents table and the operating system's account lists.
"""

from __future__ import annotations

import grp
import os
import pwd
import sqlite3
from typing import NamedTuple

import agent_paths
import caller_identity
import system_accounts

# The accounts the system account may start programs as (setup.sh, ensure_spawn_group).
SPAWN_GROUP = "agi_spawn"

NO_AGENT = "'{name}' is not an agent of this machine."
INACTIVE = "'{name}' is inactive. Its Script Tasks wait until it is active again."


class NotStartable(Exception):
    """No script can be started for this agent. `message` is a sentence an agent can act on."""

    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(message)


class Agent(NamedTuple):
    name: str
    account: str
    workspace: str
    inactive: bool


def row(name: str, agents_db: str) -> Agent | None:
    """The agent's row, or None when there is no such agent. The system's own
    row is not an agent. Raises sqlite3.Error when the table cannot be read."""
    name = (name or "").strip().lower()
    if not agent_paths.name_has_files(name) or name == agent_paths.SYSTEM_ROW:
        return None
    conn = sqlite3.connect(f"file:{agents_db}?mode=ro", uri=True, timeout=5)
    try:
        found = conn.execute(
            "SELECT os_user, workspace, inactive FROM agents WHERE name = ? LIMIT 1", (name,)
        ).fetchone()
    finally:
        conn.close()
    if not found:
        return None
    return Agent(name, str(found[0] or "").strip(), str(found[1] or ""), bool(found[2]))


def assignee_problem(name: str, agents_db: str) -> str:
    """Why a Script Task cannot be given to `name` ("" when it can). Nothing
    is refused on a machine whose agents table cannot be read."""
    try:
        found = row(name, agents_db)
    except sqlite3.Error:
        return ""
    if found is None:
        return (NO_AGENT.format(name=name) + " A Script Task runs as the account of its agent: "
                "give it to an agent (agictl agent list).")
    return ""


def account_problem(name: str, account: str) -> tuple[str, str] | None:
    """(code, sentence) when no script can be started as `account`, else None.

    Asked of the operating system's account lists, which every account can read.
    """
    try:
        entry = pwd.getpwnam(account) if account else None
    except KeyError:
        entry = None
    if entry is None:
        return ("no_account", f"The agent '{name}' has no Linux account yet ({account or 'none is stored'}). "
                              "It gets one when the Primary User approves it.")
    if entry.pw_uid == 0 or account == system_accounts.watchdog_user():
        return ("system_account", f"The account stored for '{name}' is root or the system account. "
                                  "No script runs as either.")
    try:
        allowed = grp.getgrnam(SPAWN_GROUP).gr_gid in os.getgrouplist(account, entry.pw_gid)
    except (KeyError, OSError):
        allowed = False
    if not allowed:
        return ("not_startable", f"The system may not start programs as {account}: the account is not in "
                                 f"the group {SPAWN_GROUP}. An update of Versa AGi puts it back.")
    return None


def find(name: str, agents_db: str) -> Agent:
    """The agent a script of `name` runs as, with its account. Raises NotStartable.

    An inactive agent is returned: the caller decides that its tasks wait.
    """
    try:
        found = row(name, agents_db)
    except sqlite3.Error:
        raise NotStartable("no_registry", "The list of agents could not be read, so no script was "
                                          "started. Tell the Primary User.") from None
    if found is None:
        raise NotStartable("no_agent", NO_AGENT.format(name=name))
    problem = account_problem(found.name, found.account)
    if problem:
        raise NotStartable(*problem)
    return found


def caller(environ, agents_db: str) -> tuple:
    """Who is asking, from the account `caller_identity.settle()` took from sudo.

    ("system", "")    the system itself, or the Primary User (root)
    ("agent", name)   an agent's account; COA is the agent named agent_paths.COA
    ("other", name)   an account that is no agent's

    A name the caller passes is not asked: the agent is looked up from the account.
    """
    account = (environ.get("AGICTL_AGENT_USER") or "").strip()
    if not account or account == system_accounts.watchdog_user():
        return ("system", "")
    found = caller_identity.lookup_agent(account, agents_db)
    if found and found[0] != agent_paths.SYSTEM_ROW:
        return ("agent", found[0])
    return ("other", account)


def manage_problem(who: tuple, before: str | None, after: str, task_id=None) -> str:
    """Why this caller may not add or change a Script Task ("" when it may).

    `before`: whose task it is now (None for a task that is being added).
    `after`: whose it is once the command is done.
    A script runs as the account of the task's agent. So a Script Task is its
    own agent's to add and to change, and COA's, which manages the team's.
    """
    kind, name = who
    if kind == "system" or (kind == "agent" and name == agent_paths.COA):
        return ""
    before = None if before is None else (before or "").strip().lower()
    after = (after or "").strip().lower()
    if kind != "agent":
        return (f"The account {name} is not an agent's. A Script Task is added or changed by its "
                "own agent, by COA or by the Primary User: run the command with sudo.")
    if before is None:
        if after == name:
            return ""
        return (f"A Script Task runs as the Linux account of its agent, so you add one for yourself "
                f"only. COA adds one for another agent: ask COA to add this one for '{after}'.")
    if before != name:
        return (f"Script task #{task_id} belongs to '{before}'. A Script Task is changed by its own "
                "agent, by COA or by the Primary User. Ask COA.")
    if after != name:
        return (f"You may not give your Script Task to '{after}': its script would run as that "
                "agent's account. COA moves a Script Task from one agent to another: ask COA.")
    return ""


def file_owners(agent: Agent, agents_db: str) -> tuple:
    """The numbers of the accounts whose file a Script Task of `agent` starts:
    the agent's own, COA's, and root. Never the system account."""
    accounts = [agent.account]
    try:
        coa = row(agent_paths.COA, agents_db)
    except sqlite3.Error:
        coa = None
    accounts.append(coa.account if coa and coa.account else system_accounts.coa_user())
    uids = {0}
    for account in accounts:
        try:
            if account and account != system_accounts.watchdog_user():
                uids.add(pwd.getpwnam(account).pw_uid)
        except KeyError:
            pass
    return tuple(sorted(uids))


def identity(agent: Agent) -> list:
    """(name, value) pairs for the script's environment: who it runs for.

    The values `agictl execute` gives a caller's script. An `agictl` call
    inside the script does not rely on them: it takes the caller from sudo.
    """
    home = agent.workspace or os.path.expanduser(f"~{agent.account}")
    pairs = [("VERSA_AGENT_NAME", agent.name), ("AGICTL_AGENT_USER", agent.account)]
    try:
        pairs.append(("AGICTL_CONFIG", agent_paths.config_file(agent.name)))
    except ValueError:
        pass
    pairs.append(("AGICTL_AGENT_DIR", os.path.join(home, ".agent")))
    return pairs
