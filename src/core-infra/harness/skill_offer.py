"""Which skills one agent is offered (state_skill_load_paths.md §1.2).

The catalog file Lifeline writes is one list for the whole machine. An agent can
load only what is in its own skills folder, and a machine's own replacement of a
shipped skill (`<name>_override.md`) is kept on COA alone. So what one agent is
offered is settled here, per agent, by its own folder:

- an override is offered where it is active: its registry row is not a draft and
  its file is in that agent's folder. The shipped skill is left out there, and
  nowhere else;
- a skill COA wrote is offered to an agent that has the file;
- a COA-only skill is not offered to a subagent.
"""

from __future__ import annotations

import os

OVERRIDE_SUFFIX = "_override"
SKILL_SUFFIX = ".md"


def registry(agents_db: str) -> list[dict] | None:
    """The skills registry as rows of name, type, scope, status.

    None when it cannot be read: the caller then decides without it.
    """
    if not agents_db or not os.path.isfile(agents_db):
        return None
    try:
        import db_connect
        conn = db_connect.connect_compat(f"file:{agents_db}?mode=ro", uri=True, timeout=3)
        try:
            found = conn.execute("SELECT name, type, scope, status FROM skills").fetchall()
        finally:
            conn.close()
    except Exception:
        return None
    return [{"name": row[0], "type": row[1], "scope": row[2], "status": row[3]} for row in found]


def _has_file(folder: str, name: str) -> bool:
    return bool(folder) and os.path.isfile(os.path.join(folder, name + SKILL_SUFFIX))


def active_overrides(rows: list[dict] | None, folder: str) -> set[str]:
    """Names of the shipped skills this agent has an active override of.

    Active: the override's row is not a draft and `<name>_override.md` is in `folder`.
    """
    active = set()
    for row in rows or ():
        name = row.get("name") or ""
        if row.get("type") != "override" or not name.endswith(OVERRIDE_SUFFIX):
            continue
        if row.get("status") != "draft" and _has_file(folder, name):
            active.add(name.removesuffix(OVERRIDE_SUFFIX))
    return active


def not_offered(rows: list[dict] | None, folder: str, agent_name: str) -> set[str]:
    """Skill names, without `.md`, that are left out of this agent's list.

    `folder` is the agent's own skills folder; "" when it is not known. Then no
    override is active, and skills COA wrote are not judged by their file.
    """
    out = set()
    subagent = bool(agent_name) and agent_name != "coa"
    active = active_overrides(rows, folder)
    for row in rows or ():
        name = row.get("name") or ""
        kind = row.get("type")
        if subagent and row.get("scope") == "coa_only":
            out.add(name)
        elif kind == "override":
            if name.removesuffix(OVERRIDE_SUFFIX) not in active:
                out.add(name)
        elif kind == "agent_created":
            if folder and not _has_file(folder, name):
                out.add(name)
    return out | active


def override_applies(shipped_name: str, rows: list[dict] | None, folder: str) -> bool:
    """True when `<shipped_name>_override.md` takes the place of the shipped skill for this agent.

    With no registry to read, the file being there decides, as it did before the
    registry was asked.
    """
    if rows is None:
        return _has_file(folder, shipped_name + OVERRIDE_SUFFIX)
    return shipped_name in active_overrides(rows, folder)
