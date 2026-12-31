"""A task that comes due while the chat window is open is handed to the agent
(state_live_chat.md P10 rule 9, P11 rules 6 to 8).

A cycle that waits for mail would otherwise keep its due work behind the chat
until the chat ends. So while the window is open the harness looks once a
minute, between turns, and hands over what came due since it last looked:
with nobody chatting (planned hours) and with a person in the chat. The agent
does the task without announcing it in the chat; a person hears of it only
when the task says so, or when it keeps them waiting for a reply.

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
    """One message, whether or not a person is in the chat (P11 rule 7, the Primary
    User 2026-12-30): the task is done without a word in the chat about it. A person
    hears of it only when the task says so, or when it keeps them waiting."""
    rows = list(rows)
    lines = []
    for row in rows:
        due = f" (due {row['due_date']})" if row.get("due_date") else ""
        lines.append(f"- #{row.get('id')} {str(row.get('title') or '').strip()}{due}")
    one = len(rows) == 1
    count = "A task" if one else f"{len(rows)} tasks"
    it = "it" if one else "them"
    return (
        f"⏰ TASK DUE — {count} came due while your chat is open:\n" + "\n".join(lines) + "\n"
        f"Work on {it} now, as in any cycle (the task protocol). Do not announce {it} in the chat "
        f"and do not report the outcome there: tell a person about {it} only when the task itself "
        "says to. Your chat stays open, and a message from a person still comes first: answer it. "
        "Only when the task then keeps that person waiting, tell them in one line, or move the "
        "task's due time (`agictl task snooze <id> <minutes>`)."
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
