"""What an agent is told when the Primary User has decided something it asked for.

The Primary User decides in the VersaVoice app or in agitop: a subagent is
approved, a removal is confirmed or taken back, a package is approved or not.
The agent that asked is told once, by a notice from Lifeline in its inbox.
An unread notice is mail, so the agent wakes for it on Lifeline's next pass.

Pure text, and one insert on a database path the caller gives.
"""

from __future__ import annotations

import sqlite3
import uuid

import db_connect

SENDER = "lifeline"
SENDER_NAME = "Lifeline"
REASON_MAX = 300


def subagent_approved(name: str, role: str, housekeeping_task_id=None) -> str:
    lines = [
        f"The Primary User approved the subagent '{name}' (role: {role or 'not set'}). "
        "Its account and its home are made, and it is active.",
        "Next, in this order (the skill agent_management, \"Add a subagent\", step 6): "
        "its duties, its projects, its first task, then its brief. "
        "Its first cycle starts with its first message or its first task that is due.",
    ]
    if housekeeping_task_id:
        lines.append(f"Its monthly housekeeping task is made (task #{housekeeping_task_id}). Do not add one.")
    lines.append("If you kept a task while you waited for this approval, close it.")
    return "\n".join(lines)


def registration_declined(name: str) -> str:
    return (
        f"The Primary User did not approve the subagent '{name}'. Its registration is removed.\n"
        "Do not register it again unless they ask. "
        "If you kept a task while you waited for the approval, close it."
    )


def removal_confirmed(name: str, archived: bool = True) -> str:
    kept = ("Its home was archived where only the Primary User can reach it."
            if archived else "Its home was not archived.")
    return (
        f"The Primary User removed the subagent '{name}'. "
        f"Its account, its home and the tasks assigned to it are gone. {kept}\n"
        "If you kept a task while you waited for this, close it."
    )


def removal_cancelled(name: str) -> str:
    return (
        f"The Primary User took back the removal of the subagent '{name}'. It is active again.\n"
        "Tell it what to work on now. If you kept a task while you waited for the removal, close it."
    )


def package_approved(package: str) -> str:
    return (
        f"The Primary User approved the system package '{package}' that you asked for.\n"
        f"Install it now: agictl pkg install {package}. Then go on with the work that needed it."
    )


def clean_reason(reason: str) -> str:
    """The Primary User's reason as it is stored and sent: one line, cut to REASON_MAX."""
    return " ".join((reason or "").split())[:REASON_MAX]


def package_denied(package: str, reason: str = "") -> str:
    reason = clean_reason(reason)
    why = f"Their reason: {reason}" if reason else "No reason was given."
    return (
        f"The Primary User did not approve the system package '{package}' that you asked for. {why}\n"
        "Do not ask for it again. Do the work another way (the skill system_packages, the order of means). "
        "If there is no other way, tell the Primary User once what cannot be done without it."
    )


def deliver(db_path: str, agent: str, text: str, message_id: str = "") -> bool:
    """Put one notice from Lifeline in the agent's inbox. True when it is stored.

    Inbox only: there is no copy among the messages the agent sent. With a
    ``message_id`` the notice is stored once: a second delivery under the same id
    stores nothing and is true.
    """
    agent = (agent or "").strip().lower()
    if not db_path or not agent or not (text or "").strip():
        return False
    try:
        conn = db_connect.connect_compat(db_path, timeout=5)
        try:
            if message_id and conn.execute(
                    "SELECT 1 FROM messages WHERE message_id=? LIMIT 1", (message_id,)).fetchone():
                return True
            conn.execute(
                "INSERT INTO messages (direction, from_user_id, to_user_id, display_name, "
                "message_id, text, mode, status, channel) "
                "VALUES ('received', ?, ?, ?, ?, ?, 'typed', 'unprocessed', 'internal')",
                (SENDER, agent, SENDER_NAME, message_id or f"int_{uuid.uuid4().hex[:16]}", text),
            )
            conn.commit()
        finally:
            conn.close()
        return True
    except sqlite3.Error:
        return False
