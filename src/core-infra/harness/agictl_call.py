"""The one way the harness starts `agictl` (state_security.md §1.7).

An agent's `agictl` goes through `sudo`, which writes the command line it runs
to the system log, and a running command's arguments can be read by every
account. So no argument is put on the command line here: not a command an
agent wrote, not a script, not a key. The command line is always

    agictl --arguments-stdin

and the arguments go to standard input as one record (arguments_frame.py).
What a command reads from standard input itself follows the record.

Nothing else in the harness starts `agictl`.
"""

from __future__ import annotations

import os
import subprocess
import sys

_CORE_INFRA = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _CORE_INFRA not in sys.path:
    sys.path.insert(0, _CORE_INFRA)

import arguments_frame  # noqa: E402

PROGRAM = "agictl"
# The whole command line of every call. It holds nothing of the call.
COMMAND_LINE = (PROGRAM, arguments_frame.FLAG)


def run(arguments, *, timeout=None, env=None, input=None) -> subprocess.CompletedProcess:  # noqa: A002
    """Run `agictl <arguments>` and return what it printed, as text.

    `input` is the command's own standard input, for the few commands that
    read one. Raises what `subprocess.run` raises (`OSError`,
    `subprocess.TimeoutExpired`), and `ValueError` for arguments that cannot be
    handed over.
    """
    handed = arguments_frame.pack(arguments)
    if input:
        handed += input.encode("utf-8") if isinstance(input, str) else bytes(input)
    done = subprocess.run(list(COMMAND_LINE), input=handed, capture_output=True, timeout=timeout, env=env)
    return subprocess.CompletedProcess(
        done.args, done.returncode,
        (done.stdout or b"").decode("utf-8", errors="replace"),
        (done.stderr or b"").decode("utf-8", errors="replace"),
    )
