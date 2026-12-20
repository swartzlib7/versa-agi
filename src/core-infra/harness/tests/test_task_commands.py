"""Task and project commands that say what they did: snooze, the callback values that were taken out, pausing a system project."""

from __future__ import annotations

import os
import sys
import unittest

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)

import local_time  # noqa: E402
from harness.tests.decision_case import DecisionCase  # noqa: E402


class TaskCase(DecisionCase):
    def setUp(self):
        super().setUp()
        self.general = self.tasks("SELECT id FROM projects WHERE name='General'")[0][0]

    def add(self, *options):
        out = self.answer(["task", "add", "Do it", "--project", self.general, "--due-date", "now", *options],
                          caller="iris")
        self.assertTrue(out["success"], out)
        return out


class TestSnooze(TaskCase):
    def minutes_ahead(self, task_id):
        return self.tasks("SELECT CAST(ROUND((julianday(due_date) - julianday('now')) * 1440) AS INTEGER) "
                          "FROM tasks WHERE id=?", (task_id,))[0][0]

    def test_inside_the_range_the_reply_gives_the_wake_time_and_no_note(self):
        task_id = self.add()["task_id"]
        out = self.answer(["task", "snooze", task_id, 30], caller="iris")
        self.assertTrue(out["success"], out)
        self.assertEqual(out["snoozed_minutes"], 30)
        self.assertNotIn("note", out)
        self.assertNotIn("asked_minutes", out)
        stored = self.tasks("SELECT due_date FROM tasks WHERE id=?", (task_id,))[0][0]
        # the same minute, give or take the second the two clocks were read in
        shown = {local_time.show(stored), out["wakes_at"]}
        self.assertLessEqual(len(shown), 2)
        self.assertEqual(out["wakes_at"][:13], local_time.show(stored)[:13])
        self.assertEqual(self.minutes_ahead(task_id), 30)

    def test_more_than_seven_days_is_cut_and_said(self):
        task_id = self.add()["task_id"]
        out = self.answer(["task", "snooze", task_id, 43200], caller="iris")
        self.assertEqual((out["snoozed_minutes"], out["asked_minutes"]), (10080, 43200))
        self.assertIn("Snoozed for 10080 minutes, not 43200", out["note"])
        self.assertIn(f"agictl task update {task_id} --due-date", out["note"])
        self.assertEqual(self.minutes_ahead(task_id), 10080)

    def test_less_than_five_minutes_is_raised_and_said(self):
        task_id = self.add()["task_id"]
        out = self.answer(["task", "snooze", task_id, 1], caller="iris")
        self.assertEqual((out["snoozed_minutes"], out["asked_minutes"]), (5, 1))
        self.assertIn("5 to 10080 minutes", out["note"])


class TestCallbackValuesTakenOut(TaskCase):
    """Three values of --callback were stored and read by nothing. They are refused."""

    def refuse(self, *args):
        out = self.answer(["task", "add", "A task", "--project", self.general, "--due-date", "now", *args],
                          caller="iris")
        self.assertFalse(out["success"], out)
        return out["error"]

    def test_a_value_that_was_taken_out_is_refused_and_no_task_is_made(self):
        before = self.tasks("SELECT COUNT(*) FROM tasks")[0][0]
        for value in ("notify_sponsor", "notify_connection", "await_reply"):
            error = self.refuse("--callback", value)
            self.assertIn(f"--callback {value} is no longer an option", error)
            self.assertIn("agictl message send", error)
        self.assertEqual(self.tasks("SELECT COUNT(*) FROM tasks")[0][0], before)

    def test_an_unknown_value_is_refused(self):
        self.assertIn("check_connection or none", self.refuse("--callback", "anything"))

    def test_the_values_that_stay_are_taken_without_a_note(self):
        self.assertNotIn("note", self.add())
        self.assertNotIn("note", self.add("--callback", "none"))
        out = self.add("--callback", "check_connection")
        self.assertNotIn("note", out)
        stored = self.tasks("SELECT callback_action FROM tasks WHERE id=?", (out["task_id"],))[0][0]
        self.assertEqual(stored, "check_connection")

    def test_no_shipped_code_names_the_three_values_beyond_the_known_places(self):
        """If code starts to act on one of the values, the refusal for it must go."""
        known = {os.path.join("agictl", "cli.py"),      # the refusal
                 os.path.join("scripts", "init_tasks_db.sh")}   # the column's CHECK (stored rows keep their value)
        found = set()
        for folder, _dirs, files in os.walk(CORE_INFRA):
            if "tests" in folder.split(os.sep) or "__pycache__" in folder:
                continue
            for name in files:
                if not name.endswith((".py", ".sh")):
                    continue
                with open(os.path.join(folder, name), encoding="utf-8", errors="replace") as handle:
                    text = handle.read()
                if any(value in text for value in ("notify_sponsor", "notify_connection", "await_reply")):
                    found.add(os.path.relpath(os.path.join(folder, name), CORE_INFRA))
        self.assertEqual(found, known)


class TestMoveToAProject(TaskCase):
    """`task update --project`: the one way to give a task another project."""

    def project(self, name, status="active"):
        self.tasks("INSERT INTO projects (name, workspace_path, status) VALUES (?, ?, ?)",
                   (name, os.path.join(self._tmp.name, name), status))
        return self.tasks("SELECT id FROM projects WHERE name=?", (name,))[0][0]

    def project_of(self, task_id):
        return self.tasks("SELECT project_id FROM tasks WHERE id=?", (task_id,))[0][0]

    def test_a_task_with_no_project_is_moved_to_general(self):
        task_id = self.add()["task_id"]
        self.tasks("UPDATE tasks SET project_id=NULL WHERE id=?", (task_id,))   # as a task made before General
        out = self.answer(["task", "update", task_id, "--project", self.general], caller="iris")
        self.assertTrue(out["success"], out)
        self.assertEqual(out["project_id"], self.general)
        self.assertEqual(self.project_of(task_id), self.general)

    def test_a_task_is_moved_to_another_project_and_nothing_else_changes(self):
        atlas = self.project("Atlas")
        task_id = self.add("--priority", "high")["task_id"]
        before = self.tasks("SELECT title, priority, status, due_date, assigned_to FROM tasks WHERE id=?",
                            (task_id,))[0]
        self.assertTrue(self.answer(["task", "update", task_id, "--project", atlas], caller="iris")["success"])
        after = self.tasks("SELECT title, priority, status, due_date, assigned_to FROM tasks WHERE id=?",
                           (task_id,))[0]
        self.assertEqual(tuple(before), tuple(after))
        self.assertEqual(self.project_of(task_id), atlas)

    def test_a_project_that_does_not_exist_is_refused(self):
        task_id = self.add()["task_id"]
        result = self.invoke(["task", "update", task_id, "--project", 99999], caller="iris")
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("No project has the id 99999", result.stdout)
        self.assertEqual(self.project_of(task_id), self.general)

    def test_an_archived_project_is_refused(self):
        old = self.project("Oldwork", status="archived")
        task_id = self.add()["task_id"]
        result = self.invoke(["task", "update", task_id, "--project", old], caller="iris")
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("'Oldwork' is archived", result.stdout)
        self.assertEqual(self.project_of(task_id), self.general)

    def test_a_paused_project_takes_a_task(self):
        held = self.project("Held", status="paused")
        task_id = self.add()["task_id"]
        self.assertTrue(self.answer(["task", "update", task_id, "--project", held], caller="iris")["success"])
        self.assertEqual(self.project_of(task_id), held)


class TestPause(TaskCase):
    def project(self, name):
        self.tasks("INSERT INTO projects (name, workspace_path) VALUES (?, ?)",
                   (name, os.path.join(self._tmp.name, name)))
        return self.tasks("SELECT id FROM projects WHERE name=?", (name,))[0][0]

    def status(self, project_id):
        return self.tasks("SELECT status FROM projects WHERE id=?", (project_id,))[0][0]

    def test_general_and_agi_tools_cannot_be_paused_by_anyone(self):
        tools = self.project("AGi-Tools")
        for project_id, name in ((self.general, "General"), (tools, "AGi-Tools")):
            for caller in ("coa", "iris", None):
                result = self.invoke(["project", "pause", project_id], caller=caller)
                self.assertNotEqual(result.exit_code, 0)
                self.assertIn(f"'{name}' is a system project that every agent uses and cannot be paused",
                              result.stdout)
            self.assertEqual(self.status(project_id), "active")

    def test_business_admin_and_an_ordinary_project_can_be_paused(self):
        for name in ("Versa-BusinessAdmin", "Atlas"):
            project_id = self.project(name)
            out = self.answer(["project", "pause", project_id], caller="coa")
            self.assertTrue(out["success"], out)
            self.assertEqual(self.status(project_id), "paused")


if __name__ == "__main__":
    unittest.main()
