"""Deterministic Script Task runner (TD-SCRIPT-001).

Executes an agent-authored ``.sh`` from the shared **AGi-Tools** repository and
captures the return code + output tail. **No LangGraph, no LLM, no agent wake** —
this is pure subprocess execution with return-code-driven alerting.

The script never runs as the account this code runs as (the system account).
The runner starts no process itself: it hands one line of start text to the
function it is given, which runs it as the Linux account of the task's agent.
The lock, the run stamp and everything stored about a run are written here.

A script is started only when its file belongs to an owner the caller allows
and no other account can write it. The file is opened once, as the agent, and
that open file is the one that is checked and the one that runs.

Mirrors the structure of ``harness/utility_runner.py`` (run-lock + containment)
but the payload is a script file, not a Utility Model run. Kept dependency-light
(no harness/langchain imports) so lifeline can invoke it cheaply per tick.
"""
from __future__ import annotations

import db_connect


import os
import pwd
import shlex
import sqlite3
import subprocess
from datetime import datetime, timezone
from typing import Any

from model_catalog import read_setup_value

_RUN_LOCK_DIR = "/var/lib/versa-agi/script-runs"

# Default execution bounds — overridable via setup.ini [script_tasks].
_DEFAULT_MAX_RUNTIME = 600
_DEFAULT_TAIL_LINES = 20

# Exit code stamped when the runtime budget is exceeded (mirrors `timeout(1)`).
TIMEOUT_RC = 124
# What `timeout` returns when it had to kill the script.
KILLED_RC = 137
# Seconds between the stop signal and the kill, at the time limit.
KILL_AFTER = 10
# Seconds this code waits beyond that for the output, before it reports a timeout itself.
OUTPUT_WAIT = 20

# Return code of a script that was not started.
NOT_STARTED_RC = 126
# What the script's own name ($0) is: the open file that was checked.
HELD = "/proc/self/fd/9"
# The first word of the line that says a file was refused.
REFUSED = "agictl-script-refused"

# Run with bash as the task's agent, under the time limit. Fixed text.
# $1 the script's real path, $2 the owners allowed ("0,1001"), the rest the
# script's arguments. The file is opened once. Its path, owner, type and mode
# are asked of that open file, and bash then reads the script from it: a file
# put in its place in between is the one that is checked, or is never run.
CHECK_AND_START = """\
{ exec 9<"$1"; } 2>/dev/null || { echo "%(refused)s unreadable 0 0" >&2; exit %(rc)d; }
_f="$(stat -L -c '%%u %%f' %(held)s 2>/dev/null)"; _u="${_f%%%% *}"; _m=$((16#${_f##* }))
_o="$(printf %%o $((_m & 07777)))"
[ -n "$_f" ] && [ "$(readlink %(held)s)" = "$1" ] && [ $((_m & 0170000)) -eq $((0100000)) ] \
  || { echo "%(refused)s changed ${_u:-0} $_o" >&2; exit %(rc)d; }
case ",$2," in *",$_u,"*) ;; *) echo "%(refused)s owner $_u $_o" >&2; exit %(rc)d;; esac
[ $((_m & 022)) -eq 0 ] || { echo "%(refused)s mode $_u $_o" >&2; exit %(rc)d; }
unset _f _u _m _o
exec /bin/bash %(held)s "${@:3}"
""" % {"refused": REFUSED, "rc": NOT_STARTED_RC, "held": HELD}

# Why a file was refused, as a sentence that says what to do. {file} is quoted for a shell.
FILE_SENTENCES = {
    "file_owner": (
        "The script file belongs to {owner}. A script task starts a file only when the task's agent, "
        "COA or root owns it. The task's agent or COA reads the file, then puts its own copy in its "
        "place: cp {file} {file}.new && chmod 750 {file}.new && mv {file}.new {file}"
    ),
    "file_mode": (
        "Other accounts can write the script file (mode {mode}, owner {owner}). A script task starts "
        "a file only when nobody but its owner can change it. {owner} reads the file, then takes "
        "that away: chmod go-w {file}"
    ),
    "file_unreadable": (
        "The account of the task's agent cannot read the script file. Its owner lets the group "
        "read it: chmod g+r {file}"
    ),
    "file_changed": (
        "The script file was replaced while it was being started, or is not a plain file, so it "
        "was not run: {file}. Find out who changes it. The next run tries again."
    ),
}
FILE_CODES = frozenset(FILE_SENTENCES)


class ScriptRunError(Exception):
    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(message)


def resolve_agitools_path(tasks_db: str) -> str | None:
    """Resolve the physical AGi-Tools workspace path from the projects table.

    The path is **dynamic** — never hardcoded. Today it deploys to
    ``workspace/AGi-Tools`` in COA's workspace but it is always read from the DB
    so a relocated COA home still resolves correctly. Read-only connect: only
    the path is needed here.
    """
    if not tasks_db or not os.path.isfile(tasks_db):
        return None
    try:
        con = db_connect.connect_compat(f"file:{tasks_db}?mode=ro", uri=True, timeout=5)
        try:
            row = con.execute(
                "SELECT workspace_path FROM projects WHERE name='AGi-Tools'"
            ).fetchone()
        finally:
            con.close()
        if row and row[0]:
            return os.path.realpath(str(row[0]))
    except Exception:
        pass
    return None


def contain_script_path(script_path: str, agitools_root: str) -> str:
    """Resolve ``script_path`` against AGi-Tools and assert it stays inside.

    Rejects path traversal and symlinked escapes (realpath containment) and
    enforces the ``.sh`` policy (flat scan offers ``.sh`` only). Returns the
    resolved real path on success; raises ``ScriptRunError`` otherwise.
    """
    raw = (script_path or "").strip()
    if not raw:
        raise ScriptRunError("path_missing", "No script_path set on task")
    if "://" in raw:
        raise ScriptRunError("path_invalid", f"Remote URLs are not allowed: {raw}")
    if not agitools_root:
        raise ScriptRunError("agitools_missing", "AGi-Tools project path could not be resolved")

    root_real = os.path.realpath(agitools_root)
    candidate = raw if os.path.isabs(raw) else os.path.join(root_real, raw)
    real = os.path.realpath(candidate)

    # Containment: real must equal root or sit beneath it.
    if real != root_real and not real.startswith(root_real + os.sep):
        raise ScriptRunError("path_escape", f"Script must live inside AGi-Tools: {raw}")
    if not os.path.isfile(real):
        raise ScriptRunError("not_found", f"Script not found: {real}")
    if not real.endswith(".sh"):
        raise ScriptRunError("not_shell", "Only .sh scripts are supported")
    return real


def _acquire_run_lock(task_id: int | None, real_path: str) -> str | None:
    os.makedirs(_RUN_LOCK_DIR, exist_ok=True)
    key = f"task-{task_id}" if task_id else f"script-{abs(hash(real_path))}"
    lock_path = os.path.join(_RUN_LOCK_DIR, f"{key}.lock")
    if os.path.exists(lock_path):
        return None
    with open(lock_path, "w", encoding="utf-8") as f:
        f.write(datetime.now(timezone.utc).isoformat())
    return lock_path


def _release_run_lock(lock_path: str | None) -> None:
    if lock_path and os.path.isfile(lock_path):
        try:
            os.remove(lock_path)
        except OSError:
            pass


def _stamp_last_run() -> None:
    """Record the completion time of the most recent real Script run.

    Written by the runner (always elevated to ``watchdog`` via the ``agictl``
    wrapper, the owner of ``_RUN_LOCK_DIR``) as a single world-readable marker so
    the dashboard can show a "last run" timestamp without elevation. Best-effort.
    """
    try:
        os.makedirs(_RUN_LOCK_DIR, exist_ok=True)
        with open(os.path.join(_RUN_LOCK_DIR, ".last"), "w", encoding="utf-8") as f:
            f.write(datetime.now(timezone.utc).isoformat())
    except OSError:
        pass


def _tail(text: str | None, max_lines: int) -> str:
    if not text:
        return ""
    lines = text.rstrip("\n").splitlines()
    if len(lines) <= max_lines:
        return "\n".join(lines)
    return "\n".join(lines[-max_lines:])


def start_text(real_path: str, arg_list: list, max_runtime_seconds: int, owners) -> str:
    """The one line that is run as the task's agent: the check of the file and
    the script, under the time limit.

    `timeout` runs as the agent, so it can stop the script and what the script
    started. This code runs as another account and may not signal them.
    `owners`: the numbers of the accounts whose file may be started.
    """
    return "exec " + shlex.join([
        "timeout", "--signal=TERM", f"--kill-after={KILL_AFTER}", str(int(max_runtime_seconds)),
        "/bin/bash", "-c", CHECK_AND_START, "agictl-script",
        real_path, ",".join(str(int(uid)) for uid in owners), *arg_list,
    ])


def file_refusal(returncode, stderr: str, real_path: str) -> ScriptRunError | None:
    """The refusal the start text reported, or None when the script was started."""
    if returncode != NOT_STARTED_RC:
        return None
    for line in (stderr or "").splitlines():
        words = line.split()
        if len(words) == 4 and words[0] == REFUSED and f"file_{words[1]}" in FILE_CODES:
            break
    else:
        return None
    try:
        owner = pwd.getpwuid(int(words[2])).pw_name
    except (KeyError, ValueError, OverflowError):
        owner = f"the account with the number {words[2]}"
    code = f"file_{words[1]}"
    return ScriptRunError(code, FILE_SENTENCES[code].format(
        owner=owner, mode=words[3], file=shlex.quote(real_path)))


def _text(output) -> str:
    if isinstance(output, bytes):
        return output.decode("utf-8", errors="replace")
    return output or ""


def run_script_task(
    script_path: str,
    *,
    agitools_root: str,
    run_as,
    owners,
    parameters: str | None = None,
    task_id: int | None = None,
    max_runtime_seconds: int | None = None,
    output_tail_lines: int | None = None,
) -> dict[str, Any]:
    """Execute a Script Task. Returns a result dict (never raises on non-zero rc).

    ``run_as(text, timeout, cwd)`` runs a line of bash as the Linux account of
    the task's agent and returns its return code and output
    (``caller_script.run``, the way ``agictl execute`` runs a caller's script).
    It is required: no script is started as the account this code runs as.

    ``owners``: the numbers of the accounts whose file may be started (the
    task's agent, COA, root). A file of another owner, or one another account
    can write, is refused (a code of ``FILE_CODES``).

    Raises ``ScriptRunError`` only for pre-flight failures (containment, lock,
    a file that is refused).
    A non-zero return code or a timeout is reported in the result dict so the
    caller can drive ``done`` / ``blocked`` routing and rc-based alerting.
    """
    if max_runtime_seconds is None:
        max_runtime_seconds = int(
            read_setup_value("script_tasks", "max_runtime_seconds", str(_DEFAULT_MAX_RUNTIME))
            or _DEFAULT_MAX_RUNTIME
        )
    if output_tail_lines is None:
        output_tail_lines = int(
            read_setup_value("script_tasks", "output_tail_lines", str(_DEFAULT_TAIL_LINES))
            or _DEFAULT_TAIL_LINES
        )

    real = contain_script_path(script_path, agitools_root)

    # `timeout` reads 0 as "no limit". A setting that leaves no time is told, not turned into that.
    if max_runtime_seconds < 1:
        raise ScriptRunError(
            "bad_limit",
            "The time limit for scripts is below 1 second ([script_tasks] max_runtime_seconds), "
            "so no script can run. The Primary User sets it; the stock value is 600",
        )

    lock = _acquire_run_lock(task_id, real)
    if lock is None:
        raise ScriptRunError("running", "A run is already in progress for this script/task")

    # Parameters are split into argv (shell=False) — no shell injection surface.
    try:
        arg_list = shlex.split(parameters or "")
    except ValueError as e:
        _release_run_lock(lock)
        raise ScriptRunError("bad_params", f"Invalid parameters: {e}") from e

    started = datetime.now(timezone.utc)
    timed_out = False
    try:
        proc = run_as(
            start_text(real, arg_list, max_runtime_seconds, owners),
            max_runtime_seconds + KILL_AFTER + OUTPUT_WAIT,
            agitools_root,
        )
        rc = proc.returncode
        stdout, stderr = _text(proc.stdout), _text(proc.stderr)
    except subprocess.TimeoutExpired as e:
        # The limit is kept by `timeout`. This is reached when something the
        # script started still holds its output open after that.
        timed_out = True
        rc = TIMEOUT_RC
        stdout, stderr = _text(e.stdout), _text(e.stderr)
    except OSError as e:
        raise ScriptRunError(
            "not_started", f"The script could not be started ({type(e).__name__})"
        ) from e
    finally:
        _stamp_last_run()
        _release_run_lock(lock)

    refused = file_refusal(rc, stderr, real)
    if refused is not None:
        raise refused
    # The script's own name is the open file. What is kept names the path again.
    stdout, stderr = stdout.replace(HELD, real), stderr.replace(HELD, real)

    duration = (datetime.now(timezone.utc) - started).total_seconds()
    # 124, or 137 when the script had to be killed, is the time limit only when
    # the limit was reached. A script may return either code itself.
    if rc in (TIMEOUT_RC, KILLED_RC) and duration >= max_runtime_seconds:
        timed_out, rc = True, TIMEOUT_RC
    return {
        "success": rc == 0,
        "returncode": rc,
        "script_path": real,
        "timed_out": timed_out,
        "duration_seconds": round(duration, 3),
        "stdout_tail": _tail(stdout, output_tail_lines),
        "stderr_tail": _tail(stderr, output_tail_lines),
        "task_id": task_id,
        "ran_at": started.strftime("%Y-%m-%d %H:%M:%S"),
    }
