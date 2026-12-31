"""The cycle's time limit, and how a person moves it (state_live_chat.md P11).

Lifeline passes the limit as ``--deadline-epoch``: the start of the cycle plus
the agent's time limit. A message from a person that the cycle takes in, and a
live call with a person (its start and its end), move the limit to that moment
plus the agent's time limit. It is never moved back, and never past the longest
cycle (``--ceiling-epoch``, 4 hours from the start), which Lifeline's
``timeout`` command holds.

Each time the limit moves it is written to a file beside the heartbeat file as
``<cycleId> <epoch>``. Lifeline's monitor reads it and stops the harness when
that limit plus the grace has passed.

Standard library only. The clock is passed in, so a test sets it.
"""

from __future__ import annotations

import os
import time
from typing import Callable

NO_CYCLE = "-"


def limit_line(cycle_id: str | None, deadline_epoch: float) -> str:
    return f"{(cycle_id or '').strip() or NO_CYCLE} {int(deadline_epoch)}\n"


def read_limit(path: str | None, cycle_id: str | None) -> int | None:
    """The limit a cycle wrote, or None when the file is not this cycle's."""
    if not path:
        return None
    try:
        with open(path, encoding="utf-8") as handle:
            parts = handle.read().split()
    except OSError:
        return None
    if len(parts) < 2 or parts[0] != ((cycle_id or "").strip() or NO_CYCLE):
        return None
    return int(parts[1]) if parts[1].isdigit() else None


class CycleLimit:
    """The time limit in force for this cycle.

    ``limit_minutes``: the agent's time limit, the distance a person moves it.
    ``ceiling_epoch``: the longest cycle. ``path``: the file Lifeline reads.
    Without all three the limit never moves.
    ``on_move`` callbacks get the new limit: the warnings and the chat window
    follow it.
    """

    def __init__(self, deadline_epoch: float | None, limit_minutes: float | None = 0,
                 ceiling_epoch: float | None = None, path: str | None = None,
                 cycle_id: str | None = None, clock: Callable[[], float] = time.time):
        self.deadline = float(deadline_epoch) if deadline_epoch else None
        self.first = self.deadline
        try:
            self.span = max(0.0, float(limit_minutes or 0) * 60.0)
        except (TypeError, ValueError):
            self.span = 0.0
        self.ceiling = float(ceiling_epoch) if ceiling_epoch else None
        self.path = path or ""
        self.cycle_id = cycle_id
        self._clock = clock
        self._listeners: list[Callable[[float], None]] = []
        self.moves = 0
        self.write_failed = False

    @property
    def movable(self) -> bool:
        return (self.deadline is not None and self.span > 0 and self.ceiling is not None
                and bool(self.path))

    def on_move(self, listener: Callable[[float], None]) -> None:
        self._listeners.append(listener)

    def if_moved(self) -> float | None:
        """Where the limit stands once a person has come in now (rule 2, rule 11)."""
        if not self.movable:
            return self.deadline
        return max(self.deadline, min(self._clock() + self.span, self.ceiling))

    def minutes_left(self, margin_seconds: float = 0.0, moved: bool = False) -> int | None:
        """Whole minutes before the limit, less a margin. ``moved``: as if a person came in now."""
        limit = self.if_moved() if moved else self.deadline
        if limit is None:
            return None
        return int((limit - self._clock() - margin_seconds) // 60)

    def move(self) -> bool:
        """A person is in the cycle now. True when the limit moved.

        The file is written first: Lifeline's stop follows the file (rule 9), so a
        limit that could not be written is not moved, and ``write_failed`` says so."""
        target = self.if_moved()
        if not self.movable or int(target) <= int(self.deadline):
            return False
        if not self._write(target):
            self.write_failed = True
            return False
        self.write_failed = False
        self.deadline = target
        self.moves += 1
        for listener in self._listeners:
            listener(target)
        return True

    def at_ceiling(self) -> bool:
        return self.movable and int(self.deadline) >= int(self.ceiling)

    def _write(self, deadline_epoch: float) -> bool:
        tmp = f"{self.path}.{os.getpid()}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as handle:
                handle.write(limit_line(self.cycle_id, deadline_epoch))
            # Lifeline's monitor runs under another account and reads this file.
            os.chmod(tmp, 0o644)
            os.replace(tmp, self.path)
            return True
        except OSError:
            try:
                os.remove(tmp)
            except OSError:
                pass
            return False
