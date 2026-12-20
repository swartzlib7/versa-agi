"""Watchdog-side mail and registry reads stay on the named agent.

Run from core-infra:
  python -m unittest harness.tests.test_agent_reads
"""

from __future__ import annotations

import os
import sqlite3
import subprocess
import tempfile
import unittest

from agent_reads import ids_for_spawned_agent, received_unread, registry_for_agent

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _messages(path: str) -> None:
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE messages ("
        "message_id TEXT, from_user_id TEXT, to_user_id TEXT, display_name TEXT, "
        "text TEXT, original_text TEXT, created_at TEXT, raw_payload TEXT, "
        "status TEXT, direction TEXT, has_attachments INTEGER, attachment_path TEXT)"
    )
    conn.executemany(
        "INSERT INTO messages (message_id, from_user_id, to_user_id, display_name, "
        "text, original_text, created_at, raw_payload, status, direction, "
        "has_attachments, attachment_path) VALUES (?, ?, ?, ?, ?, NULL, ?, NULL, ?, ?, 0, NULL)",
        [
            ("s-new", "pu", "iris-sub", "Alex", "for iris", "2026-09-29 01:00:00", "unprocessed", "received"),
            ("s-name", "clerk", "iris", "Clerk", "internal", "2026-09-29 01:01:00", "unprocessed", "received"),
            ("s-done", "pu", "iris-sub", "Alex", "old", "2026-09-29 00:00:00", "processed", "received"),
            ("s-out", "iris-sub", "pu", "Iris", "outbound", "2026-09-29 01:02:00", "unprocessed", "sent"),
            ("c-new", "pu", "coa", "Alex", "for coa", "2026-09-29 01:03:00", "unprocessed", "received"),
        ],
    )
    conn.commit()
    conn.close()


def _tasks(path: str) -> None:
    """The shipped tasks database (scripts/init_tasks_db.sh) with three projects."""
    script = os.path.join(CORE_INFRA, "scripts", "init_tasks_db.sh")
    subprocess.run(["bash", script, path], check=True, capture_output=True)
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        INSERT INTO projects (id, name, description, status, workspace_path)
          VALUES (1, 'Iris work', 'hers', 'active', '/s');
        INSERT INTO projects (id, name, description, status, workspace_path)
          VALUES (2, 'Other', 'not hers', 'active', '/o');
        INSERT INTO projects (id, name, description, status, workspace_path)
          VALUES (3, 'Old', 'archived', 'archived', '/a');
        INSERT INTO project_members (project_id, member_type, member_id) VALUES (1, 'agent', 'iris');
        INSERT INTO tasks (id, title, description, project_id, status, assigned_to, due_date)
          VALUES (10, 'Open', 'do it', 1, 'planned', 'iris', datetime('now', '+1 day'));
        INSERT INTO tasks (id, title, description, project_id, status, assigned_to, due_date)
          VALUES (11, 'Coa task', 'fleet', 2, 'planned', 'coa', datetime('now', '+1 day'));
        INSERT INTO tasks (id, title, description, project_id, status, assigned_to)
          VALUES (12, 'Done', 'finished', 1, 'done', 'iris');
        """
    )
    conn.commit()
    conn.close()


class TestAgentReads(unittest.TestCase):
    def test_sub_account_follows_the_config_agent_only(self) -> None:
        self.assertEqual(
            ids_for_spawned_agent("iris", "iris", "iris-sub"),
            ["iris-sub", "iris"],
        )
        self.assertEqual(
            ids_for_spawned_agent("iris", "coa", "coa-sub"),
            ["iris"],
        )

    def test_received_unread_is_only_this_agent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "messages.db")
            _messages(db)
            rows = received_unread(db, ["iris-sub", "iris"])
            self.assertEqual([r["message_id"] for r in rows], ["s-new", "s-name"])

    def test_registry_is_only_this_agent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "tasks.db")
            _tasks(db)
            data = registry_for_agent(db, "iris")
            self.assertEqual([p["id"] for p in data["projects"]], [1])
            self.assertEqual([t["id"] for t in data["tasks"]], [10])
            fleet = registry_for_agent(db, "coa")
            self.assertEqual(sorted(p["id"] for p in fleet["projects"]), [1, 2])
            self.assertEqual(sorted(t["id"] for t in fleet["tasks"]), [10, 11])


class TestProjectOfTheCycle(unittest.TestCase):
    """Per project, the registry names the task that puts the agent's cycle on
    it: in progress, or due now. The rule is the one Lifeline wakes on."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.db = os.path.join(self._tmp.name, "tasks.db")
        _tasks(self.db)

    def sql(self, statement: str) -> None:
        conn = sqlite3.connect(self.db)
        conn.executescript(statement)
        conn.commit()
        conn.close()

    def projects(self, agent: str) -> dict:
        return {p["id"]: p for p in registry_for_agent(self.db, agent)["projects"]}

    def test_a_task_due_later_puts_no_cycle_on_the_project(self) -> None:
        self.assertIsNone(self.projects("iris")[1]["task_now"])
        self.assertIsNone(self.projects("coa")[2]["task_now"])

    def test_a_task_in_progress_or_due_now_is_named(self) -> None:
        self.sql("UPDATE tasks SET status='in_progress' WHERE id=10;"
                 "UPDATE tasks SET due_date=datetime('now', '-1 minute') WHERE id=11;")
        self.assertEqual(self.projects("iris")[1]["task_now"], {"id": 10, "status": "in_progress", "rank": 0})
        self.assertEqual(self.projects("coa")[2]["task_now"], {"id": 11, "status": "due", "rank": 0})

    def test_another_agents_task_does_not_count(self) -> None:
        self.sql("UPDATE tasks SET status='in_progress' WHERE id=10;")
        self.assertIsNone(self.projects("coa")[1]["task_now"])

    def test_a_snoozed_or_frozen_or_script_task_does_not_count(self) -> None:
        self.sql(
            "UPDATE tasks SET due_date=datetime('now', '-1 hour'), wake_after=datetime('now', '+1 hour') WHERE id=10;"
            "INSERT INTO tasks (id, title, project_id, status, assigned_to, due_date) "
            "  VALUES (20, 'Frozen', 1, 'frozen', 'iris', datetime('now', '-1 hour'));"
            "INSERT INTO tasks (id, title, project_id, status, assigned_to, due_date, task_kind) "
            "  VALUES (21, 'Script', 1, 'planned', 'iris', datetime('now', '-1 hour'), 'script');"
        )
        self.assertIsNone(self.projects("iris")[1]["task_now"])

    def test_the_most_pressing_project_has_rank_zero(self) -> None:
        self.sql(
            "INSERT INTO project_members (project_id, member_type, member_id) VALUES (2, 'agent', 'iris');"
            "UPDATE tasks SET due_date=datetime('now', '-1 hour'), priority='urgent' WHERE id=10;"
            "INSERT INTO tasks (id, title, project_id, status, assigned_to) VALUES (30, 'Busy', 2, 'in_progress', 'iris');"
            "INSERT INTO tasks (id, title, project_id, status, assigned_to, due_date) "
            "  VALUES (31, 'Later one', 1, 'planned', 'iris', datetime('now', '-2 hours'));"
        )
        seen = self.projects("iris")
        self.assertEqual(seen[2]["task_now"], {"id": 30, "status": "in_progress", "rank": 0})
        # Two tasks are due on project 1: the urgent one names it.
        self.assertEqual(seen[1]["task_now"], {"id": 10, "status": "due", "rank": 1})

    def test_it_agrees_with_the_count_lifeline_wakes_on(self) -> None:
        from agitop.data.tasks_reader import TasksReader
        self.sql("UPDATE tasks SET due_date=datetime('now', '-1 minute') WHERE id IN (10, 11);")
        reader = TasksReader(self.db)
        for agent in ("iris", "coa"):
            marked = [p for p in self.projects(agent).values() if p["task_now"]]
            self.assertEqual(len(marked), reader.count_pending(agent), agent)

    def test_the_general_project_is_marked_as_having_no_documents(self) -> None:
        self.sql("INSERT INTO projects (id, name, workspace_path) VALUES (9, 'General', '/g');")
        seen = self.projects("coa")
        self.assertFalse(seen[9]["documents"])
        self.assertTrue(seen[1]["documents"])


if __name__ == "__main__":
    unittest.main()
