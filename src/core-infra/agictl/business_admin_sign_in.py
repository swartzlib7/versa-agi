"""An agent's own sign-in to Versa - Business Admin, for the scripts it runs.

A script gets three values in its environment:

    VBA_URL       the install's address       setup.ini [business_admin] url
    VBA_EMAIL     the agent's own account     the agent's key file
    VBA_PASSWORD  its password                the agent's key file

One write: `agictl system set-key business_admin --email <address> --stdin`,
the password as one line on standard input. No command reads the password
back. `agictl execute` hands the three values to the calling agent's script
through a pipe (caller_script.py), so no value is ever on a command line: sudo
records every command line it runs, and `ps` shows them.

Each agent gets only its own. The caller is the account sudo names
(AGICTL_AGENT_USER, set by caller_identity.settle()), looked up in agents.db.
VERSA_AGENT_NAME is not asked: an account that is no agent can set it.

Lifeline turns every line of a key file into an `export` and the cycle's
shell sources it, so both values are written quoted for the shell.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import sqlite3
import urllib.parse

import agent_paths
import caller_identity
import system_accounts

NAMES = ("VBA_URL", "VBA_EMAIL", "VBA_PASSWORD")
SECTION, KEY = "business_admin", "url"
OFF = "off"
_OWN_LINE = re.compile(r"\s*(?:export\s+)?(VBA_EMAIL|VBA_PASSWORD)=(.*)$")
_EMAIL = re.compile(r"[^@\s'\"\\<>,;]+@[^@\s'\"\\<>,;]+\.[^@\s'\"\\<>,;]+")
_VALUE_MAX = 1024


class Refused(Exception):
    """The request is not carried out. The text says what to do; it holds no value."""


def _has_control(value: str) -> bool:
    """True for a control character or a line separator: none can be in a stored line."""
    return any(ord(ch) < 32 or 127 <= ord(ch) <= 159 or ch in "\u2028\u2029" for ch in value)


def address_error(value: str) -> str:
    """Why `value` cannot be the install's address ("" when it can). Business
    Admin's own helper refuses the same values (BAD_URL)."""
    try:
        parts = urllib.parse.urlsplit(value)
        good = parts.scheme in ("http", "https") and bool(parts.hostname) and "@" not in parts.netloc
        good = good and not parts.path.strip("/") and not parts.query and not parts.fragment
        good = good and parts.port != 0 and not _has_control(value) and " " not in value
    except ValueError:
        good = False
    if good and len(value) <= _VALUE_MAX:
        return ""
    return ("The address of Business Admin starts with http:// or https:// and has no user "
            "name, password or path. Example: http://localhost:3200")


def clean_address(value: str) -> str:
    """The address as it is stored: no slash at the end."""
    return (value or "").strip().rstrip("/")


def email_error(value: str) -> str:
    if value and len(value) <= 254 and _EMAIL.fullmatch(value) and not _has_control(value):
        return ""
    return ("--email takes the address of the Business Admin account, for example "
            "jo@example.com.")


def password_error(value: str) -> str:
    if not value:
        return ("No password on standard input. Send it as one line: the command reads it "
                "there and nowhere else.")
    if _has_control(value) or len(value) > _VALUE_MAX:
        return ("The password has a character that cannot be stored (a tab or another control "
                "character), or it is longer than 1,024 characters. Set another one in "
                "Business Admin.")
    return ""


def caller(environ, euid: int, agents_db: str) -> tuple[str, str]:
    """Who runs this command: ("owner", "") for root, ("system", "") for
    watchdog itself, ("agent", <name>) for an agent's account, ("other", "")
    for an account that came through sudo and is no agent."""
    if euid == 0:
        return "owner", ""
    account = (environ.get("AGICTL_AGENT_USER") or "").strip()
    if not account:
        return "system", ""
    found = caller_identity.lookup_agent(account, agents_db)
    if not found or not agent_paths.name_has_files(found[0]):
        return "other", ""
    return "agent", found[0]


def agent_known(name: str, agents_db: str, root: str | None = None) -> bool:
    """True when `name` is an agent of this machine."""
    if not agent_paths.name_has_files(name) or name == agent_paths.SYSTEM_ROW:
        return False
    try:
        conn = sqlite3.connect(f"file:{agents_db}?mode=ro", uri=True, timeout=5)
        try:
            row = conn.execute("SELECT 1 FROM agents WHERE name = ? LIMIT 1", (name,)).fetchone()
        finally:
            conn.close()
        if row:
            return True
    except sqlite3.Error:
        pass
    return os.path.isfile(agent_paths.config_file(name, root))


def target(kind: str, own: str, wanted: str | None, agents_db: str, root: str | None = None) -> str:
    """The agent whose sign-in this caller may write. Raises Refused."""
    wanted = (wanted or "").strip().lower()
    if kind == "other":
        raise Refused("An agent stores its own Business Admin sign-in. The Primary User stores "
                      "one with sudo: sudo agictl system set-key business_admin --agent <name> "
                      "--email <address> --stdin")
    if kind in ("owner", "system"):
        if not wanted:
            raise Refused("Say whose sign-in it is: --agent <name>.")
    elif not wanted or wanted == own:
        return own
    elif own != agent_paths.COA:
        raise Refused("You store your own Business Admin sign-in only. Leave --agent out. "
                      "COA stores a subagent's.")
    if not agent_known(wanted, agents_db, root):
        raise Refused("There is no agent with that name (agictl agent list).")
    return wanted


def _own_line(line: str):
    return _OWN_LINE.match(line)


def without_sign_in(text: str) -> str:
    """The key file's text without the two sign-in lines."""
    # Only a line feed ends a line here, as it does for the shell that sources the file.
    lines = text.replace("\r\n", "\n").split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    kept = [line for line in lines if not _own_line(line)]
    return "\n".join(kept) + "\n" if kept else ""


def _with_sign_in(text: str, email: str, password: str) -> str:
    return (without_sign_in(text)
            + f"VBA_EMAIL={shlex.quote(email)}\n"
            + f"VBA_PASSWORD={shlex.quote(password)}\n")


def read(name: str, root: str | None = None) -> dict:
    """The agent's stored VBA_EMAIL and VBA_PASSWORD. Empty when the file
    cannot be read: only watchdog and root can read it."""
    found: dict = {}
    try:
        with open(agent_paths.env_file(name, root), encoding="utf-8") as fh:
            for line in fh:
                match = _own_line(line.rstrip("\n"))
                if not match:
                    continue
                try:
                    words = shlex.split(match.group(2))
                except ValueError:
                    continue
                if len(words) == 1 and words[0] and not _has_control(words[0]):
                    found[match.group(1)] = words[0]
    except (OSError, ValueError, UnicodeDecodeError):
        return {}
    return found


def _rewrite(path: str, change) -> None:
    """Write `change(old text)` to the key file. One write of the whole text;
    the lines before the sign-in do not change, so a cycle that starts at the
    same moment still reads a whole file."""
    if os.path.islink(path) or (os.path.lexists(path) and not os.path.isfile(path)):
        raise Refused("The agent's key file is not a file. Tell the Primary User.")
    try:
        if os.path.exists(path):
            with open(path, "r+", encoding="utf-8") as fh:
                new = change(fh.read())
                fh.seek(0)
                fh.write(new)
                fh.truncate()
        else:
            new = change("")
            if not new:
                return
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(new)
            if os.geteuid() == 0:
                watchdog = system_accounts.watchdog_user()
                shutil.chown(path, watchdog, watchdog)
        os.chmod(path, 0o600)
    except (OSError, LookupError, UnicodeDecodeError) as exc:
        raise Refused("The agent's key file could not be written "
                      f"({type(exc).__name__}). Nothing was stored. Tell the Primary User.")


def write(name: str, email: str, password: str, root: str | None = None) -> None:
    """Store the agent's sign-in. Raises Refused; the text never holds a value."""
    problem = email_error(email) or password_error(password)
    if problem:
        raise Refused(problem)
    _rewrite(agent_paths.env_file(name, root), lambda old: _with_sign_in(old, email, password))


def remove(name: str, root: str | None = None) -> bool:
    """Take the agent's sign-in out of its key file. True when one was there."""
    had = bool(read(name, root))
    _rewrite(agent_paths.env_file(name, root), without_sign_in)
    return had


def copy_without_sign_in(source: str, dest: str) -> None:
    """Copy a key file for a new agent. A sign-in is its owner's alone and stays behind."""
    # Bytes that are not text pass through as they are: the copy never fails on them.
    with open(source, encoding="utf-8", errors="surrogateescape") as fh:
        text = without_sign_in(fh.read())
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8", errors="surrogateescape") as fh:
        fh.write(text)
    shutil.copystat(source, dest)


def pairs_for(name: str, address: str, root: str | None = None) -> list:
    """(name, value) pairs for a script of the agent `name`: the install's
    address and that agent's own sign-in. Whoever asks decides whose script
    it is: `handover` for the caller's, the Script Task runner for the agent
    the task is assigned to."""
    pairs = []
    address = clean_address(address)
    if address and not _has_control(address):
        pairs.append(("VBA_URL", address))
    stored = read(name, root)
    for key in ("VBA_EMAIL", "VBA_PASSWORD"):
        if stored.get(key):
            pairs.append((key, stored[key]))
    return pairs


def handover(environ, euid: int, agents_db: str, address: str, root: str | None = None) -> list:
    """(name, value) pairs for the calling agent's script: the install's
    address and that agent's own sign-in. Empty for a caller that is no agent."""
    kind, name = caller(environ, euid, agents_db)
    if kind != "agent":
        return []
    return pairs_for(name, address, root)
