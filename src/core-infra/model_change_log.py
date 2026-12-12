"""A record of every model assignment (state_coa_first_login.md §11, COA-MDL-04).

Found 2026-12-11: a COA's model changed after updates on a client's machine and
nothing said what had changed it. Every route that assigns a model to an agent
(`agictl agent set-model`, agitop's COA Setup, agitop's agent settings) now
leaves one `[MODEL]` line: which agent, from what, to what, by whom, through
what. The line goes to the Lifeline log when this account may write it, and to
the system journal (`journalctl -t versa-agi`) in every case.

Standard library only. Nothing here may stop an assignment.
"""

from __future__ import annotations

import os
import re
import subprocess
import time

LOG_FILE = "/var/log/versa-agi-lifeline.log"
JOURNAL_TAG = "versa-agi"
DEFAULT_WORDS = "(system default)"


def who() -> str:
    """The agent that asked, else the person behind sudo, else this account."""
    agent = (os.environ.get("AGICTL_AGENT_USER") or "").strip()
    if agent:
        return f"agent {agent}"
    person = (os.environ.get("SUDO_USER") or "").strip()
    if person:
        return person
    try:
        import pwd
        return pwd.getpwuid(os.geteuid()).pw_name
    except Exception:  # noqa: BLE001
        return str(os.geteuid())


def line(name: str, old: str, new: str, source: str = "", by: str | None = None) -> str:
    """`coa: x-ai/grok-4.6 → grok-4.7 by pat via agitop COA Setup`."""
    source = re.sub(r"[^A-Za-z0-9 _.-]", "", source or "")[:40].strip()
    text = f"{name}: {old or DEFAULT_WORDS} → {new or DEFAULT_WORDS} by {by or who()}"
    return text + (f" via {source}" if source else "")


def note(name: str, old: str, new: str, source: str = "", *, log_file: str | None = None,
         journal: bool = True) -> str:
    """Write the line; returns it. An assignment that changes nothing writes nothing."""
    old, new = (old or "").strip(), (new or "").strip()
    if old == new:
        return ""
    text = line(name, old, new, source)
    try:
        with open(log_file or LOG_FILE, "a", encoding="utf-8") as handle:
            handle.write(f"[{time.strftime('%Y-%m-%dT%H:%M:%S%z')}] [MODEL] {text}\n")
    except OSError:
        pass
    if journal:
        try:
            subprocess.run(["logger", "-t", JOURNAL_TAG, f"[MODEL] {text}"], timeout=5,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:  # noqa: BLE001
            pass
    return text
