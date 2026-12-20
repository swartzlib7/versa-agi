"""What a test that runs a Script Task needs, so that no test starts `sudo`.

Not a test module. On a machine a script is started as the Linux account of
the task's agent (`sudo -u <account>`). In a test the agents of the temp
instance have no accounts and nothing may run as another account, so:

- every agent of the temp instance counts as having an account,
- the launcher is started as the test's own account, and the account that was
  asked for is written down, and
- the owner whose script file is started is the test's own account.

The launcher itself, the pipe, the check of the file and the time limit are
the real ones. A script a test writes gets a mode the check allows: `write`.
"""

from __future__ import annotations

import os
import sys
from unittest import mock

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)
sys.path.insert(0, os.path.join(CORE_INFRA, "agictl"))

import caller_script  # noqa: E402  (the module agictl/cli.py itself imports)
from agictl import script_agent  # noqa: E402

_real_command = caller_script.command


OWN = (os.getuid(),)   # `owners` for a test of the runner alone


def write(folder: str, name: str, body: str, mode: int = 0o750) -> str:
    """Write a script no other account can change. Returns its path."""
    path = os.path.join(folder, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as out:
        out.write("#!/bin/bash\n" + body + "\n")
    os.chmod(path, mode)
    return path


def own_account(text: str, timeout, cwd):
    """`run_as` for a test of the runner alone: the real launcher, no change of account."""
    return caller_script.run("bash", ".sh", text, account=None, timeout=timeout, cwd=cwd)


def patchers(asked: list, piped: list | None = None):
    """The patches. `asked` gets the account of each start; `piped` what went through the pipe."""
    def command(interpreter, suffix, account=None):
        asked.append(account)
        return _real_command(interpreter, suffix, None)

    real_piped = caller_script.piped

    def write_down(pairs, script):
        if piped is not None:
            piped.append((list(pairs), script))
        return real_piped(pairs, script)

    return (
        mock.patch.object(script_agent, "account_problem", return_value=None),
        mock.patch.object(script_agent, "file_owners", return_value=OWN),
        mock.patch.object(caller_script, "command", side_effect=command),
        mock.patch.object(caller_script, "piped", side_effect=write_down),
    )
