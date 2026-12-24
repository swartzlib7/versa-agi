"""Reply first: a person who wrote hears from the agent before the work is done
(state_live_chat.md P10, LCH-39).

The rule is in every agent's poise (inbound message order, step 2). This module
is what keeps it. When a person's message reaches the agent, at the wake or in
the middle of a cycle, a wait starts for that person. It ends when the agent
sends them a message, or marks their message processed (the agent decided that
it needs no reply). A person who has waited ``REMIND_AFTER_SECONDS`` of the
agent's work is named in one reminder, which the harness puts into the
conversation at its next safe point. An answer that goes out sooner needs no
reminder and gets none.

One reminder per person and wait: a new message from the same person after the
agent has answered starts a new wait.
"""

from __future__ import annotations

import shlex
import time
from typing import Callable, Iterable

from harness.listening import is_person

REMIND_AFTER_SECONDS = 20


def mark_processed_id(command) -> str | None:
    """The message id of an ``agictl message mark-processed <id>`` tool command, else None."""
    text = str(command or "").strip()
    try:
        parts = shlex.split(text)
    except ValueError:
        parts = text.split()
    if parts[:1] == ["message"]:
        parts = parts[1:]
    if len(parts) < 2 or parts[0] != "mark-processed":
        return None
    return parts[1]


def reminder_message(names: list[str], seconds: int) -> str:
    """Told once per person who has waited (LCH-39)."""
    who = _join(names) if names else "A person"
    them = "them" if len(names) != 1 else names[0]
    has = "have" if len(names) > 1 else "has"
    return (
        f"⏱ REPLY FIRST — {who} wrote to you about {seconds} seconds ago and {has} not had a "
        f"message from you yet. Send {them} one short message now with `agictl message send`: "
        "that you have their message and what you are doing about it. Then carry on; the full "
        "answer follows in a later message. If you already answered, or the message needs no "
        "reply (a plain ok or thanks), carry on without sending."
    )


def _join(names: list[str]) -> str:
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


class ReplyFirst:
    def __init__(self, pu_ids: Iterable[str] = (), agent_ids: Iterable[str] = (),
                 after: float = REMIND_AFTER_SECONDS,
                 clock: Callable[[], float] = time.time):
        self.pu_ids = {p for p in pu_ids if p}
        self.agent_ids = {a for a in agent_ids if a}
        self.after = after
        self._clock = clock
        # sender id → {"since": epoch, "name": shown name, "messages": ids not yet handled}
        self._waiting: dict[str, dict] = {}
        self._reminded: set[str] = set()

    def note_rows(self, rows: Iterable[dict]) -> int:
        """Messages handed to the agent. Each person among the senders starts to wait,
        unless they wait already. Returns how many people wait."""
        now = self._clock()
        for row in rows or []:
            if not is_person(row, self.pu_ids, self.agent_ids):
                continue
            sender = str(row.get("from_user_id") or "").strip()
            entry = self._waiting.get(sender)
            if entry is None:
                entry = {"since": now, "name": "", "messages": set()}
                self._waiting[sender] = entry
                self._reminded.discard(sender)
            name = str(row.get("display_name") or "").strip()
            if name and not entry["name"]:
                entry["name"] = name
            message_id = str(row.get("message_id") or "").strip()
            if message_id:
                entry["messages"].add(message_id)
        return len(self._waiting)

    def note_send(self, recipient: str) -> None:
        """A message from the agent to this person went out: they wait no longer."""
        self._waiting.pop(str(recipient or "").strip(), None)

    def note_processed(self, message_id: str) -> None:
        """The agent marked a message processed. A person whose messages are all
        marked gets no reminder: the agent decided that no reply is needed."""
        message_id = str(message_id or "").strip()
        if not message_id:
            return
        for sender in list(self._waiting):
            held = self._waiting[sender]["messages"]
            if message_id in held:
                held.discard(message_id)
                if not held:
                    del self._waiting[sender]

    def due(self) -> str | None:
        """The reminder, when a person has waited long enough and was not named
        before. Call ``mark`` once it is in the conversation."""
        names, longest = self._overdue()
        if longest is None:
            return None
        return reminder_message(names, int(round(longest)))

    def mark(self) -> None:
        """The reminder went into the conversation: nobody named in it is named again."""
        now = self._clock()
        for sender, entry in self._waiting.items():
            if now - entry["since"] >= self.after:
                self._reminded.add(sender)

    def _overdue(self) -> tuple[list[str], float | None]:
        now = self._clock()
        names: list[str] = []
        longest = None
        for sender, entry in self._waiting.items():
            waited = now - entry["since"]
            if waited < self.after or sender in self._reminded:
                continue
            if entry["name"]:
                names.append(entry["name"])
            longest = waited if longest is None else max(longest, waited)
        return names, longest
