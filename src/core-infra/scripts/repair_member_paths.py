#!/usr/bin/env python3
"""Repair project folder paths left from an old layout (state_project_members.md PM-D14).

A project's path (`projects.workspace_path`, COA's copy) and an agent member's
path (`project_members.workspace_path`) are written once, when the project is
made or the agent assigned. When an agent's folder later moved (COA's
environment was once under the watchdog account's home), the stored path still
named the old place, and `agictl project skill <id> --path` looked there.

A stored path that lies outside the agent's own folder (`agents.workspace`) is
set to the same project folder inside it, `<workspace>/workspace/<folder name>`,
when that folder is there. A path inside the agent's folder, or one whose new
place is not there, is left as it is; the second is reported.

Run by setup.sh as root, on every install and update, after tasks.db is
initialized. Idempotent.

Usage: repair_member_paths.py [--tasks-db PATH] [--agents-db PATH]
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys

_CORE_INFRA = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _CORE_INFRA not in sys.path:
    sys.path.insert(0, _CORE_INFRA)
import db_connect  # noqa: E402

COA = "coa"


def _inside(path: str, root: str) -> bool:
    path, root = os.path.normpath(path), os.path.normpath(root)
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def new_place(path: str, agent_root: str, isdir=os.path.isdir) -> tuple[str | None, str]:
    """(new path or None, why). None: leave the stored path as it is."""
    if not path or not agent_root:
        return None, "no path or no agent folder"
    if _inside(path, agent_root):
        return None, "inside the agent's folder"
    name = os.path.basename(os.path.normpath(path))
    if not name:
        return None, "no folder name"
    candidate = os.path.join(agent_root, "workspace", name)
    if not isdir(candidate):
        return None, f"{candidate} is not there"
    return candidate, "moved"


def repair(tasks_db: str, agents_db: str, isdir=os.path.isdir) -> list[str]:
    """Rewrite stale paths; return one line per path changed or left with a fault."""
    lines: list[str] = []
    aconn = db_connect.connect_compat(agents_db, timeout=10)
    try:
        roots = {str(name): str(workspace or "")
                 for name, workspace in aconn.execute("SELECT name, workspace FROM agents")}
    finally:
        aconn.close()
    conn = db_connect.connect_compat(tasks_db, timeout=10)
    try:
        coa_root = roots.get(COA, "")
        for pid, name, path in conn.execute(
                "SELECT id, name, workspace_path FROM projects").fetchall():
            target, why = new_place(path or "", coa_root, isdir)
            if target:
                conn.execute("UPDATE projects SET workspace_path=? WHERE id=?", (target, pid))
                lines.append(f"project {pid} ({name}): {path} -> {target}")
            elif why.endswith("is not there"):
                lines.append(f"project {pid} ({name}): left {path}; {why}")
        for rowid, pid, agent, path in conn.execute(
                "SELECT rowid, project_id, member_id, workspace_path FROM project_members "
                "WHERE member_type='agent'").fetchall():
            target, why = new_place(path or "", roots.get(str(agent), ""), isdir)
            if target:
                conn.execute("UPDATE project_members SET workspace_path=? WHERE rowid=?", (target, rowid))
                lines.append(f"project {pid}, member {agent}: {path} -> {target}")
            elif why.endswith("is not there"):
                lines.append(f"project {pid}, member {agent}: left {path}; {why}")
        conn.commit()
    finally:
        conn.close()
    return lines


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tasks-db", default="/var/lib/versa-agi/coa/tasks.db")
    parser.add_argument("--agents-db", default="/var/lib/versa-agi/agents.db")
    args = parser.parse_args(argv)
    if not (os.path.isfile(args.tasks_db) and os.path.isfile(args.agents_db)):
        print("Project paths: no database yet, nothing to check")
        return 0
    try:
        lines = repair(args.tasks_db, args.agents_db)
    except sqlite3.Error as e:
        print(f"Project paths could not be checked: {e}", file=sys.stderr)
        return 1
    for line in lines:
        print(line)
    if not lines:
        print("Project paths: every stored folder is in its agent's folder")
    return 0


if __name__ == "__main__":
    sys.exit(main())
