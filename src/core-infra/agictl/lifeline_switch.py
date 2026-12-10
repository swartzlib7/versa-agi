"""Lifeline's schedule: on, off, and which it is.

Two things switch Lifeline off, and both are set together:

- the flag file `/var/lib/versa-agi/lifeline.disabled`. `lifeline.sh` leaves at
  once when it is there, whatever started it (the schedule, a forced run, the
  link service waking an agent for new mail);
- Lifeline's line in the system account's crontab, commented out.

`agictl system lifeline on|off|status` is the one way in. agitop's LIFELINE
switch runs it, and so does a request from the VersaVoice app
(state_realtime_link.md §3.3, RL-24).
"""

import os
import subprocess

FLAG = "/var/lib/versa-agi/lifeline.disabled"
CRONTAB_BIN = "crontab"


def _is_lifeline_line(line: str) -> bool:
    return "lifeline" in line.lower()


def schedule_on(crontab_text: str) -> bool:
    """True when the crontab has a Lifeline line that is not commented out."""
    for line in (crontab_text or "").splitlines():
        line = line.strip()
        if line and _is_lifeline_line(line) and not line.startswith("#"):
            return True
    return False


def switched(crontab_text: str, on: bool) -> str:
    """The crontab with every Lifeline line commented out (off) or with one `#` taken off (on)."""
    lines = []
    for line in (crontab_text or "").splitlines():
        if _is_lifeline_line(line):
            if not on and not line.startswith("#"):
                line = "#" + line
            elif on and line.startswith("#"):
                line = line[1:]
        lines.append(line)
    return "\n".join(lines) + "\n"


def is_on(crontab_text: str, flag: str = FLAG) -> bool:
    return not os.path.exists(flag) and schedule_on(crontab_text)


def _crontab_command(watchdog_user: str) -> list:
    # Root names the account; the system account edits its own.
    return [CRONTAB_BIN, "-u", watchdog_user] if os.geteuid() == 0 else [CRONTAB_BIN]


def read_crontab(watchdog_user: str) -> str:
    done = subprocess.run(_crontab_command(watchdog_user) + ["-l"], capture_output=True, text=True, timeout=10)
    if done.returncode != 0:
        raise OSError((done.stderr or "crontab -l failed").strip()[:200])
    return done.stdout


def write_crontab(watchdog_user: str, text: str) -> None:
    done = subprocess.run(_crontab_command(watchdog_user) + ["-"], input=text, capture_output=True,
                          text=True, timeout=10)
    if done.returncode != 0:
        raise OSError((done.stderr or "crontab write failed").strip()[:200])


def _set_flag(off: bool, flag: str) -> None:
    if off:
        with open(flag, "a", encoding="utf-8"):
            pass
    else:
        try:
            os.remove(flag)
        except FileNotFoundError:
            pass


def switch(on: bool, watchdog_user: str, flag: str = FLAG, read=read_crontab, write=write_crontab) -> bool:
    """Switch Lifeline on or off. Returns the state afterwards (True = on).

    The flag goes first when switching off, so a pass that starts in between
    spawns nothing. If the crontab cannot be written the flag is put back as it
    was and the error is raised: half a switch is not left behind.
    """
    text = read(watchdog_user)
    flag_was_there = os.path.exists(flag)
    _set_flag(not on, flag)
    try:
        if schedule_on(text) != on:
            write(watchdog_user, switched(text, on))
    except Exception:
        _set_flag(flag_was_there, flag)
        raise
    return is_on(read(watchdog_user), flag)
