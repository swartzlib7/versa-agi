"""The files Contact Watch keeps for an instance: settings, state, log, lock, and the start script.

All of them are in the shared project, never in the shipped folder:
`workspace/AGi-Tools/contact_watch/`. An update leaves them alone. No secret is
in them. Every file is written through the email library's `write_file`, so its
mode is set here and a file first written by another account can be replaced.
"""
from __future__ import annotations

import contextlib
import fcntl
import json
import os
import shlex

import contact_watch_rules as rules  # sets the search path for the email library
import email_sources as sources
from email_rules import EmailError

SETTINGS_FILE = "settings.json"
STATE_FILE = "state.json"
LOG_FILE = "contact_watch.log"
LOCK_FILE = ".lock"
START_SCRIPT = "contact_watch_run.sh"
START_SCRIPT_MODE = 0o750
LOG_LIMIT = 512 * 1024


def data_folder(environ=None):
    """`workspace/AGi-Tools/contact_watch`, beside the email library's folder.

    The variable CONTACT_WATCH_DATA names another folder.
    """
    environ = os.environ if environ is None else environ
    named = (environ.get("CONTACT_WATCH_DATA") or "").strip()
    if named:
        return named
    return os.path.join(os.path.dirname(sources.data_folder(environ)), "contact_watch")


def _read_json(path, what):
    text = sources.read_file(path)
    if not text.strip():
        return None
    try:
        stored = json.loads(text)
        if not isinstance(stored, dict):
            raise ValueError
        return stored
    except ValueError:
        raise EmailError(f"{what} {path} is not readable as written.",
                         "Nothing was changed. Tell COA: the file is moved aside, then Contact Watch is "
                         "set up again (skill contact_watch).")


def read_settings(folder):
    """The instance's settings, with the stock value for whatever was never set."""
    settings = rules.default_settings()
    stored = _read_json(os.path.join(folder, SETTINGS_FILE), "The settings file") or {}
    for name in settings:
        if name in stored:
            settings[name] = stored[name]
    try:
        for box in settings["mailboxes"]:
            box.setdefault("label", box["address"])
            box.setdefault("inbound_folders", ["INBOX"])
            box.setdefault("sent_folders", ["Sent"])
            box.setdefault("every_person", rules.OFF)
        rules.check(settings)
    except (KeyError, TypeError, AttributeError):
        raise EmailError(f"The settings file {os.path.join(folder, SETTINGS_FILE)} is not readable as written.",
                         "Nothing was changed. Tell COA: the file is moved aside, then Contact Watch is "
                         "set up again (skill contact_watch).")
    return settings


def write_settings(folder, settings):
    sources.write_file(os.path.join(folder, SETTINGS_FILE), json.dumps(settings, indent=2, sort_keys=True) + "\n")


def read_state(folder):
    state = rules.empty_state()
    stored = _read_json(os.path.join(folder, STATE_FILE), "The state file") or {}
    for name, empty in state.items():
        if name in stored and (empty is None or isinstance(stored[name], type(empty))):
            state[name] = stored[name]
    return state


def write_state(folder, state):
    sources.write_file(os.path.join(folder, STATE_FILE), json.dumps(state, indent=1, sort_keys=True) + "\n")


@contextlib.contextmanager
def lock(folder):
    """Hold the one-run-at-a-time lock. Yields False when another run holds it."""
    path = os.path.join(folder, LOCK_FILE)
    if not os.path.exists(path):
        sources.write_file(path, "")
    try:
        handle = open(path, "a")
    except OSError as exc:
        raise EmailError(f"The lock file {path} could not be opened ({exc.strerror}).",
                         "Tell COA. The folder must be writable by the group of all agents.")
    try:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        yield True
    finally:
        handle.close()


def add_to_log(folder, lines):
    """Add lines to the program's own log. Past its limit the log keeps its newer half."""
    path = os.path.join(folder, LOG_FILE)
    try:
        if not os.path.exists(path):
            sources.write_file(path, "")
        elif os.path.getsize(path) > LOG_LIMIT:
            text = sources.read_file(path)
            sources.write_file(path, text[len(text) // 2:].partition("\n")[2])
        with open(path, "a", encoding="utf-8") as handle:
            handle.write("".join(line + "\n" for line in lines))
    except (OSError, EmailError):
        pass    # a log that cannot be written must not stop a run


def start_script_path(folder):
    """The top-level script of the shared project that a Script Task runs."""
    return os.path.join(os.path.dirname(folder.rstrip(os.sep)), START_SCRIPT)


def start_script_text(entry_script):
    return (
        "#!/bin/bash\n"
        f"# {START_SCRIPT}: starts one run of Contact Watch, the mailbox watcher that ships\n"
        "# with Versa AGi (skill contact_watch). A Script Task runs this file; it takes no\n"
        '# arguments. Written by "contact_watch.sh install", not by hand: to change it,\n'
        "# run install again. It holds no setting. The settings: contact_watch.sh status\n"
        f"exec /bin/bash {shlex.quote(entry_script)} run \"$@\"\n")


def install_start_script(folder, entry_script):
    """Write the start script. Returns its path.

    A Script Task starts a file only when no account but its owner can write
    it, so the file is new (it belongs to the account that runs this) and its
    mode gives the group and others no write permission.
    """
    path = start_script_path(folder)
    sources.write_file(path, start_script_text(entry_script))
    try:
        os.chmod(path, START_SCRIPT_MODE)
    except OSError as exc:
        raise EmailError(f"The mode of {path} could not be set ({exc.strerror}).",
                         f"Its owner runs: chmod {START_SCRIPT_MODE:o} {path}")
    return path


def start_script_open_to_others(folder):
    """True when another account can write the start script. A Script Task does not start such a file."""
    try:
        return bool(os.stat(start_script_path(folder)).st_mode & 0o022)
    except OSError:
        return False


def start_script_target(folder):
    """The entry script the start script runs, or None when there is no start script."""
    try:
        with open(start_script_path(folder), encoding="utf-8") as handle:
            words = shlex.split(handle.read().strip().splitlines()[-1])
        return words[2] if words[:2] == ["exec", "/bin/bash"] else ""
    except (OSError, ValueError, IndexError):
        return None
