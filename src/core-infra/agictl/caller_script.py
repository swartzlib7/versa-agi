"""Run text as the calling agent: a script of `agictl execute`, a browser step.

`agictl` runs as the system account and the text must run as the agent that
asked. Two things are kept true here (state_security.md §1.7):

- Nothing of the text, and no value handed to it, is on a command line. `sudo`
  writes every command line it runs to the system log, and a running command's
  arguments can be read by every account.
- The text is in no file another account can read, and it runs from a folder
  no other account can write. The launcher, running as the agent's own
  account, makes a folder for that account only, puts the script in it and
  removes the folder when the script ends. Python looks beside a script for
  the modules it imports before it looks anywhere else: beside a script in the
  shared temporary folder, any account could leave a file to be loaded.
- The time limit is kept by the agent's own account (`timeout`, inside the
  launcher). `agictl` runs as another account and may not be allowed to signal
  what `sudo` started.

So the command line is fixed text: the launcher below, the interpreter's name
and the file ending. Everything else goes through a pipe: the time limit in
seconds (may be empty), the values for the script's environment (`NAME=value`),
each ended by a zero byte, then one empty record, then the script.
"""

from __future__ import annotations

import subprocess
import time

# What the agent's account runs. $1 is the interpreter, $2 the file ending.
# It reads the time limit, exports the values, makes a folder of its own
# (mktemp -d: mode 700 whatever the umask), writes the script into it, runs it
# with an empty standard input and removes the folder, also when the time
# limit stops the script. The umask is left alone for the script: the files a
# script makes get the modes they always got. The file's name cannot be the
# name of a module, so a script cannot import itself by mistake.
LAUNCHER = (
    "IFS= read -r -d '' _limit; "
    "while IFS= read -r -d '' _pair && [ -n \"$_pair\" ]; do export \"$_pair\"; done; unset _pair; "
    "_dir=\"$(mktemp -d \"${TMPDIR:-/tmp}/agictl-script.XXXXXXXX\")\" || exit 125; "
    "trap 'rm -rf \"$_dir\"' EXIT; "
    "_file=\"$_dir/agictl-script$2\"; "
    "( umask 077; cat > \"$_file\" ) || exit 125; "
    "case \"$_limit\" in "
    "''|*[!0-9]*) \"$1\" \"$_file\" </dev/null ;; "
    "*) timeout --signal=TERM --kill-after=5 \"$_limit\" \"$1\" \"$_file\" </dev/null ;; "
    "esac"
)
# The name the launcher runs under (its $0). Fixed.
NAME = "agictl-script"
# `timeout` ends a script that ignores the first signal after this many seconds.
KILL_AFTER = 5
# How long the caller waits past that before it gives up on the launcher itself.
GIVE_UP_AFTER = 10
# What `timeout` answers when it stopped the script (the second: it had to kill it).
_STOPPED = (124, 128 + 9)


def command(interpreter: str, suffix: str, account: str | None = None) -> list:
    """The whole command line. `account`: the agent's account to run as, or
    None to run as the account `agictl` itself runs as."""
    start = ["bash", "-c", LAUNCHER, NAME, interpreter, suffix]
    return ["sudo", "-u", account, *start] if account else start


def piped(pairs, script: str) -> bytes:
    """What goes through the pipe: the values, an empty record, the script."""
    out = b""
    for name, value in pairs:
        record = f"{name}={value}".encode("utf-8", errors="surrogateescape")
        if name and b"\0" not in record:
            out += record + b"\0"
    return out + b"\0" + (script or "").encode("utf-8", errors="surrogateescape")


def run(interpreter: str, suffix: str, script: str, pairs=(), account: str | None = None,
        timeout=None, cwd=None) -> subprocess.CompletedProcess:
    """Run `script` and return what it printed, as text.

    `timeout`: seconds. The launcher stops the script then, and what the
    script started with it; `subprocess.TimeoutExpired` is raised, as when the
    launcher itself does not end.
    """
    start = command(interpreter, suffix, account)
    limit = max(1, int(timeout)) if timeout else None
    handed = (str(limit) if limit else "").encode("ascii") + b"\0" + piped(pairs, script)
    began = time.monotonic()
    try:
        done = subprocess.run(start, input=handed, capture_output=True, cwd=cwd,
                              timeout=limit + KILL_AFTER + GIVE_UP_AFTER if limit else None)
    except PermissionError:
        # The wait ran out and the program `sudo` started could not be signalled
        # from this account. That is the time limit, not a failure to start.
        if limit and time.monotonic() - began >= limit:
            raise subprocess.TimeoutExpired(start, timeout) from None
        raise
    out = (done.stdout or b"").decode("utf-8", errors="replace")
    err = (done.stderr or b"").decode("utf-8", errors="replace")
    if limit and done.returncode in _STOPPED and time.monotonic() - began >= limit:
        raise subprocess.TimeoutExpired(start, timeout, output=out, stderr=err)
    return subprocess.CompletedProcess(done.args, done.returncode, out, err)
