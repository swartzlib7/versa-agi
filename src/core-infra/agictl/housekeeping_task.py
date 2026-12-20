"""The monthly housekeeping task of an agent. Pure: SQL on a connection the caller opens.

Every agent tidies its own home and workspace once a month (the skill
`workspace_housekeeping`). The task that starts that work is made by code:

- setup makes it for COA and for each approved subagent that has none, on a
  new install and on every update (`agictl task seed-housekeeping`);
- approving a subagent makes that subagent's task (`agictl agent approve`).

One task per agent. The agent moves it to the next month itself when a run is
done. A task that was cancelled is the agent's or the Primary User's "not
wanted": no new one is made while it is there.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

TITLE = "Workspace housekeeping"
TAG = "housekeeping"
HOUR = "03:00"                 # local time, typed into the task as it is
GENERAL = "General"            # the reserved project for tasks that belong to no project

_FOR_ALL = (
    "Monthly tidy-up of your own home and workspace. "
    "Load the skill workspace_housekeeping and follow it. "
    "When the run is done, do not close this task: move it to the first Friday of next month "
    "(the skill, section 8)."
)
_FOR_COA = (
    " You also read the reports of the subagents and send the Primary User one digest: "
    "make that a task of your own for the same day (the skill, section 7)."
)

# A task of this agent that already is its housekeeping task:
# - one made by code (the tag), in any state but done. Done does not count: the
#   monthly task is moved, never closed, so a closed one is replaced. Cancelled
#   counts: it says the monthly task is not wanted for this agent.
# - an open one made by COA before code made them (the word in the title).
_HAS_ONE = (
    "SELECT id FROM tasks WHERE assigned_to = ? AND ("
    "  (',' || LOWER(COALESCE(tags, '')) || ',' LIKE '%,housekeeping,%' AND status != 'done') "
    "  OR (LOWER(title) LIKE '%housekeeping%' AND status NOT IN ('done', 'cancelled'))"
    ") ORDER BY id LIMIT 1"
)


def description(is_coa: bool) -> str:
    return _FOR_ALL + (_FOR_COA if is_coa else "")


def first_friday(year: int, month: int) -> date:
    """The first Friday of a month."""
    first = date(year, month, 1)
    return first + timedelta(days=(4 - first.weekday()) % 7)


def first_run(today: date) -> str:
    """When a task made today first comes due: the first Friday of next month, typed as local time."""
    year, month = (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1)
    return f"{first_friday(year, month).isoformat()} {HOUR}"


def existing(conn, agent: str):
    """The id of the agent's housekeeping task, or None."""
    row = conn.execute(_HAS_ONE, (agent,)).fetchone()
    return row[0] if row else None


def seed(conn, agent: str, *, is_coa: bool, due_utc: str):
    """Make the agent's housekeeping task unless it has one. Returns (task_id, made).

    `due_utc` is the due date as the database stores it. The caller commits.
    """
    found = existing(conn, agent)
    if found is not None:
        return found, False
    cursor = conn.execute(
        "INSERT INTO tasks (title, description, status, priority, tags, assigned_to, requested_by, "
        "due_date, project_id) "
        "VALUES (?, ?, 'planned', 'normal', ?, ?, 'system', ?, (SELECT id FROM projects WHERE name = ?))",
        (TITLE, description(is_coa), TAG, agent, due_utc, GENERAL),
    )
    return cursor.lastrowid, True


def today_local() -> date:
    return datetime.now().date()
