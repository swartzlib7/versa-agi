"""Planned hours: a task that comes due while the chat is open and nobody is
chatting is handed to the agent (state_live_chat.md P10 rule 9).

In a live chat, due tasks wait until the chat ends (§1.4 rule 8). A window
opened for planned hours can stand open with nobody there, and without this
the agent's due work would wait behind an empty chat. So while no person has
written, the harness looks once a minute and hands over what came due since
it last looked. Once a person writes, it is the usual live chat and tasks wait.

Standard library only. The clock is passed in, so a test sets it.
"""

from __future__ import annotations

import json
import time
from typing import Callable, Iterable

LOOK_EVERY_SECONDS = 60


def rows_from(output: str) -> list[dict] | None:
    """The rows `agictl task due-now` printed, or None when it could not be read."""
    try:
        rows = json.loads((output or "").strip() or "null")
    except ValueError:
        return None
    if not isinstance(rows, list):
        return None
    return [row for row in rows if isinstance(row, dict) and row.get("id") is not None]


def due_message(rows: Iterable[dict]) -> str:
    rows = list(rows)
    lines = []
    for row in rows:
        due = f" (due {row['due_date']})" if row.get("due_date") else ""
        lines.append(f"- #{row.get('id')} {str(row.get('title') or '').strip()}{due}")
    count = "A task" if len(rows) == 1 else f"{len(rows)} tasks"
    return (
        f"⏰ TASK DUE — {count} came due while your chat is open for planned hours and nobody is "
        "chatting:\n" + "\n".join(lines) + "\n"
        "Work on " + ("it" if len(rows) == 1 else "them") + " now, as in any cycle (the task "
        "protocol). Your chat stays open: a message from a person still comes first."
    )


class DueWatch:
    """Which due tasks are news since the last look."""

    def __init__(self, every: float = LOOK_EVERY_SECONDS, clock: Callable[[], float] = time.time):
        self.every = float(every)
        self._clock = clock
        self._known: set | None = None   # ids due at the last look; None until the first read
        self._looked_at: float | None = None

    def time_to_look(self) -> bool:
        now = self._clock()
        if self._looked_at is not None and now - self._looked_at < self.every:
            return False
        self._looked_at = now
        return True

    def news(self, rows: Iterable[dict]) -> list[dict]:
        """The tasks that came due since the last look. The first look only notes
        what is due: those tasks were in the agent's prompt when it woke. A task
        the agent is working on (`in_progress`) is never news."""
        rows = list(rows or [])
        current = {row.get("id") for row in rows}
        if self._known is None:
            self._known = current
            return []
        fresh = [row for row in rows
                 if row.get("id") not in self._known and row.get("status") != "in_progress"]
        self._known = current
        return fresh

    def forget(self, rows: Iterable[dict]) -> None:
        """These could not be handed over: they are news again at the next look."""
        if self._known is not None:
            self._known -= {row.get("id") for row in rows}
        self._looked_at = None
