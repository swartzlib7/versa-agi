"""Listening window: keep a cycle open while people chat (state_live_chat.md §1.4).

Lifeline passes ``--listen-minutes`` (what VersaVoice granted; 0 = one-shot
cycle). The window opens the first time the cycle handles a message from a
person: the Primary User, or a VersaVoice sender who is not one of this
instance's agents (``VERSA_AGENT_IDS``). Agent-to-agent mail never opens it.
One exception (D21, LCH-35): a send to a person marked ``--await-reply``
opens it too. When nobody replies, the agent is told once and may send one
follow-up; the next quiet spell closes the window as usual.

While open, the harness waits for new mail between turns instead of ending
the cycle. Idle time resets on every person message injected and on every
message the agent sends. The window closes when nobody has written for the
granted minutes, or when Lifeline's hard stop is near; the agent then gets one
closing message and ends the cycle.

``VERSA_LISTENING`` (``open`` / ``closing``) and ``VERSA_LISTEN_MINUTES`` are
set in this process's environment so ``agictl cycle end`` (a child process)
answers positively while the window is open. ``VERSA_LISTEN_MINUTES`` is set
from the start of a cycle that holds a grant, so ``agictl message send
--await-reply`` can say whether the cycle will wait.
"""

from __future__ import annotations

import json
import os
import shlex
import time
from typing import Callable, Iterable

WAIT_POLL_SECONDS = 3.0
# How often the listening wait looks at the mail signal file.
SIGNAL_CHECK_SECONDS = 0.25
# Close the window this long before the time limit: the last time warning
# (state_long_cycles.md §1.7), so `cycle end` is accepted from then on. The
# harness passes the warning's real lead, which is longer for slow steps.
CLOSE_LEAD_SECONDS = 480
ENV_STATE = "VERSA_LISTENING"
ENV_MINUTES = "VERSA_LISTEN_MINUTES"
# Close requests that stop the cycle at its next safe point, in any cycle: the
# computer shutting down (the shutdown guard) and an update of Versa AGi
# (setup.sh U3, state_install_update.md IU-D8).
STOP_REASONS = ("shutdown", "update")
CLOSE_REASONS = ("requested", "backup", "shutdown", "sleep", "update")
# A send that waits for the person's reply (state_live_chat.md LCH-35).
AWAIT_REPLY_FLAG = "--await-reply"


def agent_ids_from_env(env=None) -> set[str]:
    """This instance's agent sub-account ids and names (Lifeline export)."""
    raw = (env if env is not None else os.environ).get("VERSA_AGENT_IDS", "")
    return {part.strip() for part in raw.split(",") if part.strip()}


def is_person(row: dict, pu_ids: set[str], agent_ids: set[str]) -> bool:
    """A message from the Primary User, or from a VersaVoice user who is not our agent."""
    sender = str(row.get("from_user_id") or "").strip()
    if not sender:
        return False
    if sender in pu_ids:
        return True
    if (row.get("channel") or "vv") != "vv":
        return False  # internal mail from anyone but the PU is agent-to-agent
    return sender not in agent_ids


def conversations_block(pu_first_name: str, coa: bool = False, minutes: int = 0) -> str:
    """Fixed CONVERSATIONS rules for the system prompt (§1.6). Byte-stable per install.

    ``coa`` adds rule 7 (D23): when a chat closes and where the instructions
    for changing the time limit are. ``minutes`` is the listening time granted.
    """
    pu = (pu_first_name or "").strip() or "the Primary User"
    rule_7 = ""
    if coa and minutes > 0:
        rule_7 = (
            f"7. This chat closes when nobody has written for {int(minutes)} minutes, or a few minutes "
            "before your time limit. Your time limit counts again from each message or call from a "
            f"person; a cycle is never longer than 4 hours. When {pu} asks how long a chat can last, "
            "or asks you to change it, load the skill `versa_agi_operations_guide.md` (Live chat) "
            "and follow it.\n"
        )
    return (
        "\n\n## ── CONVERSATIONS ──\n"
        "1. When a person writes to you, your cycle stays open for a while after you reply, "
        "so they can keep chatting. Reply promptly and keep replies short enough for a chat.\n"
        "2. More than one person may write while you are working. Keep each conversation "
        "separate and always be clear who you are replying to.\n"
        f"3. The Primary User comes first. When a message from {pu} arrives while you are "
        "talking with someone else, first send that person a short, friendly hold note "
        f"(\"Just a second — {pu} sent me a message. I'll be right back.\"), answer {pu}, "
        "then return.\n"
        "4. Coordinate work for the Primary User with other people where it helps; share one "
        "person's matters with another only when that serves the Primary User's purpose.\n"
        "5. A task that falls due while your chat is open is handed to you when your turn ends. "
        "Work on it without announcing it in the chat. Tell a person about it only when the task "
        "says to, or when it keeps them waiting for your reply.\n"
        "6. Anything unfinished — work or conversation — can continue in your next spawn.\n"
        + rule_7 +
        "── END CONVERSATIONS ──\n"
    )


def read_close_request(path: str | None, cycle_id: str | None) -> str | None:
    """Reason from `agictl agent chat-close` for this cycle (one of CLOSE_REASONS), else None.

    The file holds "<cycleId> <reason>"; a request for an earlier cycle is ignored.
    """
    if not path or not cycle_id:
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            parts = fh.read().split()
    except OSError:
        return None
    if len(parts) >= 2 and parts[0] == cycle_id and parts[1] in CLOSE_REASONS:
        return parts[1]
    return None


def read_close_deadline(path: str | None, cycle_id: str | None) -> float | None:
    """Epoch seconds by which this cycle must be closed, when the close request names one.

    The shutdown guard writes "<cycleId> shutdown <epoch>" (state_host_services.md §1.4.1),
    an update "<cycleId> update <epoch>" (state_install_update.md IU-D8).
    """
    if not path or not cycle_id:
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            parts = fh.read().split()
    except OSError:
        return None
    if len(parts) >= 3 and parts[0] == cycle_id:
        try:
            return float(parts[2])
        except ValueError:
            return None
    return None


def shutdown_message(seconds_left: float | None = None, reason: str = "shutdown") -> str:
    """Told once, at a safe point, when the computer is shutting down mid-cycle (§1.4.1 rule 5),
    or when Versa AGi is being updated (reason "update", state_install_update.md IU-D8)."""
    left = ""
    if seconds_left is not None:
        left = f" You have about {max(10, int(round(seconds_left / 10.0)) * 10)} seconds."
    if reason == "update":
        head, tell = ("⏻ UPDATE — Versa AGi is being updated now.",
                      "Versa AGi is being updated and you will carry on in a few minutes")
    else:
        head, tell = ("⏻ SHUTDOWN — This computer is shutting down now.",
                      "the computer is shutting down and you will carry on when it is back")
    return (
        f"{head} Stop the work you are doing; do not start anything new. If a person is waiting "
        f"for your reply, send them one short message saying {tell}. Then close "
        "your cycle at once: run `agictl cycle end \"summary\" --handoff \"Open: … | Next: …\"`."
        + left +
        " Anything unfinished continues in your next spawn."
    )


def sleep_message() -> str:
    """Told once, at a safe point, when the person asked for sleep mid-cycle (§1.6.6)."""
    return (
        "🌙 SLEEP — The Primary User asked this computer to sleep, and it is waiting for you. "
        "Pause your work: finish the step you are in if it would otherwise be left half done, and "
        "start nothing new. Write your handover in the task's progress journal (done, next, "
        "blockers). If a person is waiting for your reply, send them one short message saying the "
        "computer is going to sleep and you will carry on when it is awake. Then close your cycle: "
        "run `agictl cycle end \"summary\" --handoff \"Open: … | Next: …\"`. You carry on from "
        "that handover when the computer wakes."
    )


def closing_message(reason: str, minutes: int) -> str:
    if reason == "deadline":
        why = "This session is close to its time limit"
    elif reason == "requested":
        why = "The Primary User closed this chat"
    elif reason == "shutdown":
        why = "This computer is shutting down"
    elif reason == "update":
        why = "Versa AGi is being updated"
    elif reason == "sleep":
        # A chat that was open and quiet: the same notice a working cycle gets.
        return sleep_message()
    elif reason == "backup":
        # backup.sh waits for this cycle to end before it copies anything.
        return (
            "💤 LIVE CHAT CLOSED — A backup of this system is waiting to start, so the listening "
            "window is now closed. If a person is in this chat, send them one short message saying "
            "a backup is running and that their next message wakes you when it is done. Then close "
            "your cycle: run `agictl cycle end \"summary\" --handoff \"Open: … | Next: …\"`. "
            "Anything unfinished continues in your next spawn."
        )
    else:
        why = f"The chat has been quiet for {minutes} minutes"
    return (
        f"💤 LIVE CHAT CLOSED — {why}, so the listening window is now closed. Close your cycle "
        "now: run `agictl cycle end \"summary\" --handoff \"Open: … | Next: …\"`. You do not need "
        "to message anyone about it. Anything unfinished continues in your next spawn; a new "
        "message wakes you again."
    )


def message_send_target(command) -> tuple[str, bool] | None:
    """``(recipient, awaits_reply)`` of an ``agictl message send`` tool command, else None.

    The tool's command is ``message send <uid> "<text>" …``; a bare ``send …``
    is taken too."""
    text = str(command or "").strip()
    try:
        parts = shlex.split(text)
    except ValueError:
        parts = text.split()
    if parts[:1] == ["message"]:
        parts = parts[1:]
    if len(parts) < 2 or parts[0] != "send":
        return None
    return parts[1], AWAIT_REPLY_FLAG in parts[2:]


def send_succeeded(result) -> bool:
    """agictl's one-line JSON answer says the send went out."""
    for line in reversed(str(result or "").strip().splitlines()):
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            return json.loads(line).get("success") is True
        except (ValueError, AttributeError):
            return False
    return False


def no_reply_message(minutes: int) -> str:
    """Told once when nobody replied to an awaited send (LCH-35)."""
    return (
        f"⏳ NO REPLY YET — Nobody has replied in {minutes} minutes to the message you sent with "
        f"`{AWAIT_REPLY_FLAG}`. If your task has a follow-up for this, send it now, again with "
        f"`{AWAIT_REPLY_FLAG}`. If it has none, do nothing more: the chat closes and you are asked "
        "to end your cycle."
    )


class ListeningWindow:
    def __init__(self, minutes: int, deadline_epoch: float | None = None,
                 pu_ids: Iterable[str] = (), agent_ids: Iterable[str] = (),
                 clock: Callable[[], float] = time.time, env=None,
                 close_file: str | None = None, cycle_id: str | None = None,
                 close_lead: Callable[[], float] | None = None):
        try:
            self.minutes = max(0, int(minutes or 0))
        except (TypeError, ValueError):
            self.minutes = 0
        self.deadline = float(deadline_epoch) if deadline_epoch else None
        self.pu_ids = {p for p in pu_ids if p}
        self.agent_ids = {a for a in agent_ids if a}
        self._clock = clock
        self._env = env if env is not None else os.environ
        self.close_file = close_file
        self.cycle_id = cycle_id
        self._close_lead = close_lead
        self.opened = False
        self.closing = False
        self.last_activity: float | None = None
        self.turns = 0
        # Opened by a send marked --await-reply and no person has written yet;
        # told once that nobody replied; a follow-up sent after that (LCH-35).
        self.awaiting = False
        self.nudged = False
        self.followed_up = False
        # Opened for planned hours (P10 rule 8), with or without a person.
        self.planned = False
        if self.enabled:
            self._env[ENV_MINUTES] = str(self.minutes)

    @property
    def enabled(self) -> bool:
        return self.minutes > 0

    def _set_env(self, state: str) -> None:
        self._env[ENV_STATE] = state
        self._env[ENV_MINUTES] = str(self.minutes)

    def note_rows(self, rows: Iterable[dict]) -> bool:
        """Person rows open the window or reset idle. True when a person row was seen."""
        if not self.enabled or self.closing:
            return False
        if not any(is_person(r, self.pu_ids, self.agent_ids) for r in rows or []):
            return False
        if not self.opened:
            self.opened = True
            self._set_env("open")
        self.awaiting = False  # a person wrote: the usual live chat from here
        self._touch()
        self.turns += 1
        return True

    def has_person(self, rows: Iterable[dict]) -> bool:
        """A row from a person is among these: who the window opens for (§1.4 rule 1)."""
        return any(is_person(r, self.pu_ids, self.agent_ids) for r in rows or [])

    def move_deadline(self, deadline_epoch: float) -> None:
        """The cycle's time limit moved (P11): the window closes before the moved limit."""
        self.deadline = float(deadline_epoch)

    def person_here(self) -> bool:
        """The window is open and a person has written or called in this cycle."""
        return self.opened and not self.closing and self.turns > 0

    def note_person_called(self) -> bool:
        """The Primary User started a live call with this agent from the app
        (state_live_voice_call.md LVC-91): the window opens as it does when a
        person writes, so the agent stays for the chat after the call. The
        quiet time counts from the call's end (``note_activity``)."""
        if not self.enabled or self.closing:
            return False
        if not self.opened:
            self.opened = True
            self._set_env("open")
        self.awaiting = False
        self._touch()
        self.turns += 1
        return True

    def open_planned(self, planned_epoch: float) -> bool:
        """Planned hours (state_live_chat.md P10 rule 8): the window opens at the
        start of the cycle, without a message. The quiet time counts from the
        planned time, so a cycle woken 5 minutes before it stays for the full
        listening time after it; a cycle woken late counts from its own start.
        Nobody is awaited: when no one writes, the window closes as usual."""
        try:
            planned = float(planned_epoch or 0)
        except (TypeError, ValueError):
            planned = 0.0
        if not self.enabled or self.closing or planned <= 0:
            return False
        if not self.opened:
            self.opened = True
            self._set_env("open")
        self.planned = True
        self.last_activity = max(self._clock(), planned, self.last_activity or 0.0)
        return True

    def unattended(self) -> bool:
        """Open for planned hours and no person has written in this cycle: nobody
        is chatting, so the agent's due work does not wait (P10 rule 9)."""
        return self.planned and self.opened and not self.closing and self.turns == 0

    def _touch(self) -> None:
        """Activity now. Never moves the quiet time back from a planned time still ahead."""
        self.last_activity = max(self._clock(), self.last_activity or 0.0)

    def note_awaited_send(self, recipient: str) -> bool:
        """A send to a person marked --await-reply went out (D21's exception, LCH-35):
        opens the window, or resets idle when it is open. False for an agent."""
        if not self.enabled or self.closing or not recipient:
            return False
        if recipient in self.agent_ids and recipient not in self.pu_ids:
            return False
        if not self.opened:
            self.opened = True
            self.awaiting = True
            self._set_env("open")
        if self.nudged:
            self.followed_up = True
        self._touch()
        return True

    def no_reply_turn(self, reason: str | None) -> str | None:
        """Instead of closing on the first quiet spell after an awaited send, tell the
        agent once that nobody replied. None when the window closes as usual."""
        if reason != "idle" or not self.awaiting or self.nudged or self.closing:
            return None
        self.nudged = True
        self.last_activity = self._clock()
        return no_reply_message(self.minutes)

    def note_activity(self) -> None:
        """The agent sent a message (or a call ran): reset idle."""
        if self.opened and not self.closing:
            self._touch()
            if self.nudged:
                self.followed_up = True

    def should_wait(self) -> bool:
        return self.opened and not self.closing

    def close_reason(self) -> str | None:
        """One of CLOSE_REASONS, "deadline" or "idle" when the window must close now, else None."""
        requested = read_close_request(self.close_file, self.cycle_id)
        if requested:
            return requested
        now = self._clock()
        if self.deadline is not None and self.deadline - now <= self.close_lead():
            return "deadline"
        if self.awaiting and self.nudged and not self.followed_up:
            return "idle"  # told nobody replied, and no follow-up went out
        if self.last_activity is not None and now - self.last_activity >= self.minutes * 60:
            return "idle"
        return None

    def close_lead(self) -> float:
        """Seconds before the time limit at which the window closes."""
        if self._close_lead is not None:
            try:
                return max(float(CLOSE_LEAD_SECONDS), float(self._close_lead()))
            except (TypeError, ValueError):
                pass
        return float(CLOSE_LEAD_SECONDS)

    def begin_closing(self, reason: str) -> str:
        self.closing = True
        self._set_env("closing")
        return closing_message(reason, self.minutes)


class MailSignal:
    """The file the link service rewrites when it has stored new mail for this
    agent (state_realtime_link.md RL-07). ``raised()`` is true once per rewrite."""

    def __init__(self, path: str | None):
        self.path = path or ""
        self._seen = self._stamp()

    def _stamp(self) -> int:
        if not self.path:
            return 0
        try:
            return os.stat(self.path).st_mtime_ns
        except OSError:
            return 0

    def raised(self) -> bool:
        stamp = self._stamp()
        if stamp == self._seen:
            return False
        self._seen = stamp
        return True


def wait_for_mail(window: ListeningWindow, inject: Callable[[], bool],
                  sleep: Callable[[float], None] = time.sleep,
                  poll_seconds: float = WAIT_POLL_SECONDS,
                  tick: Callable[[], object] | None = None,
                  signal: Callable[[], bool] | None = None,
                  signal_seconds: float = SIGNAL_CHECK_SECONDS) -> str:
    """Block between turns until mail is injected or the window must close.

    Returns "mail" (``inject`` fed a new turn), or the close reason
    ("idle" / "deadline"). ``inject`` is the harness's mid-cycle mail hook.
    ``tick`` runs on every poll that brought no mail (the cache keep-alive).
    ``signal`` is looked at every ``signal_seconds``; when it is true the
    poll runs at once instead of at the end of ``poll_seconds``.
    """
    while True:
        reason = window.close_reason()
        if reason:
            return reason
        if signal is None:
            sleep(poll_seconds)
        else:
            waited = 0.0
            while waited < poll_seconds:
                step = min(signal_seconds, poll_seconds - waited)
                sleep(step)
                waited += step
                if signal():
                    break
        if inject():
            return "mail"
        if tick is not None:
            tick()
