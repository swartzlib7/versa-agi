"""Watchdog-side reads for one spawned agent's mail and registry.

The harness runs as the agent user and must not open messages.db or tasks.db.
agictl calls these after the wrapper has elevated to watchdog.
"""

from __future__ import annotations

import os
import sqlite3

import db_connect
import project_docs
from agitop.data.tasks_reader import TasksReader

_MESSAGE_COLS = (
    "message_id, from_user_id, to_user_id, display_name, text, original_text, "
    "created_at, raw_payload, status, direction, has_attachments, attachment_path"
)
_MESSAGE_COLS_NO_PAYLOAD = (
    "message_id, from_user_id, to_user_id, display_name, text, original_text, "
    "created_at, status, direction, has_attachments, attachment_path"
)


def ids_for_spawned_agent(agent_name: str, config_agent: str, sub_account: str) -> list[str]:
    """Identity union for one agent.

    The VersaVoice sub-account is included only when the loaded config belongs
    to that same agent. A coa config must not attach coa's UID to another agent.
    """
    name = (agent_name or "").strip()
    ids: list[str] = []
    if name and (config_agent or "").strip().lower() == name.lower():
        sub = (sub_account or "").strip()
        if sub and sub not in ids:
            ids.append(sub)
    if name and name not in ids:
        ids.append(name)
    return ids


def received_unread(db_path: str, ids: list[str]) -> list[dict]:
    """Unprocessed received rows addressed to these ids, oldest first."""
    wanted = [i for i in ids if i]
    if not db_path or not wanted or not os.path.isfile(db_path):
        return []
    placeholders = ",".join("?" * len(wanted))
    where = (
        "WHERE status='unprocessed' AND direction='received' "
        f"AND to_user_id IN ({placeholders}) ORDER BY created_at ASC"
    )
    conn = db_connect.connect(db_path, timeout=5, row_factory=True)
    try:
        # `channel` (vv / internal) lets the listening window tell people from
        # agents (state_live_chat.md §1.4.1); older tables may lack it or raw_payload.
        attempts = (f"{_MESSAGE_COLS}, channel", _MESSAGE_COLS, _MESSAGE_COLS_NO_PAYLOAD)
        for i, cols in enumerate(attempts):
            try:
                rows = conn.execute(f"SELECT {cols} FROM messages {where}", tuple(wanted)).fetchall()
                return [dict(row) for row in rows]
            except sqlite3.OperationalError:
                if i == len(attempts) - 1:
                    raise
        return []
    finally:
        conn.close()


def registry_for_agent(db_path: str, agent_name: str) -> dict:
    """Projects and open tasks for this agent. COA sees the fleet."""
    empty = {"projects": [], "tasks": []}
    name = (agent_name or "").strip()
    if not db_path or not name or not os.path.isfile(db_path):
        return empty
    is_coa = name.lower() == "coa"
    conn = db_connect.connect(db_path, timeout=5, row_factory=True)
    try:
        if is_coa:
            projects = conn.execute(
                "SELECT id, name, COALESCE(description, '') AS description FROM projects "
                "WHERE status NOT IN ('archived') ORDER BY id"
            ).fetchall()
            tasks = conn.execute(
                "SELECT id, title, COALESCE(description, '') AS description, project_id, status, assigned_to "
                "FROM tasks WHERE status NOT IN ('done', 'cancelled', 'frozen') ORDER BY id"
            ).fetchall()
        else:
            projects = conn.execute(
                "SELECT DISTINCT p.id, p.name, COALESCE(p.description, '') AS description "
                "FROM projects p "
                "LEFT JOIN project_members pm ON pm.project_id = p.id "
                "  AND pm.member_type='agent' AND pm.member_id=? "
                "LEFT JOIN tasks t ON t.project_id = p.id AND t.assigned_to=? "
                "  AND t.status NOT IN ('done', 'cancelled', 'frozen') "
                "WHERE p.status NOT IN ('archived') AND (pm.member_id IS NOT NULL OR t.id IS NOT NULL) "
                "ORDER BY p.id",
                (name, name),
            ).fetchall()
            tasks = conn.execute(
                "SELECT id, title, COALESCE(description, '') AS description, project_id, status, assigned_to "
                "FROM tasks WHERE assigned_to=? AND status NOT IN ('done', 'cancelled', 'frozen') "
                "ORDER BY id",
                (name,),
            ).fetchall()
        now = _tasks_now_by_project(conn, name)
        listed = []
        for row in projects:
            project = dict(row)
            project["task_now"] = now.get(project["id"])
            project["documents"] = project_docs.has_documents(project["name"])
            listed.append(project)
        return {
            "projects": listed,
            "tasks": [dict(row) for row in tasks],
        }
    finally:
        conn.close()


def _tasks_now_by_project(conn, agent_name: str) -> dict:
    """Per project, the task that puts this agent's cycle on it: one that is in
    progress or due now. The rule is the one Lifeline wakes on. `rank` 0 is the
    most pressing: in progress before due, then priority, then the older due date.
    """
    rows = conn.execute(
        f"SELECT id, project_id, status FROM tasks WHERE {TasksReader._PENDING_WHERE} "
        "AND project_id IS NOT NULL "
        "ORDER BY CASE status WHEN 'in_progress' THEN 0 ELSE 1 END, "
        "CASE priority WHEN 'urgent' THEN 1 WHEN 'high' THEN 2 WHEN 'normal' THEN 3 ELSE 4 END, "
        "due_date ASC, id ASC",
        (agent_name,),
    ).fetchall()
    first: dict = {}
    for row in rows:
        if row["project_id"] not in first:
            first[row["project_id"]] = {
                "id": row["id"],
                "status": "in_progress" if row["status"] == "in_progress" else "due",
                "rank": len(first),
            }
    return first
