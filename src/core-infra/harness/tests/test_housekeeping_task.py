"""The monthly housekeeping task is made by code: setup for the agents that are there, the approval for a new one."""

from __future__ import annotations

import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from datetime import date

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)

from agictl import housekeeping_task as hk  # noqa: E402
from harness.tests.decision_case import DecisionCase, cli  # noqa: E402

SCRIPTS = os.path.join(CORE_INFRA, "scripts")
DUE = "2027-01-01 08:00:00"


class TestTheDate(unittest.TestCase):
    def test_first_friday_of_a_month(self):
        self.assertEqual(hk.first_friday(2027, 1), date(2027, 1, 1))    # the 1st is a Friday
        self.assertEqual(hk.first_friday(2027, 2), date(2027, 2, 5))
        self.assertEqual(hk.first_friday(2026, 8), date(2026, 8, 7))    # the 1st is a Saturday
        for month in range(1, 13):
            day = hk.first_friday(2027, month)
            self.assertEqual(day.weekday(), 4)
            self.assertLessEqual(day.day, 7)

    def test_the_first_run_is_next_month_never_this_one(self):
        self.assertEqual(hk.first_run(date(2026, 12, 19)), "2027-01-01 03:00")
        self.assertEqual(hk.first_run(date(2027, 1, 1)), "2027-02-05 03:00")   # made on a first Friday
        self.assertEqual(hk.first_run(date(2027, 1, 31)), "2027-02-05 03:00")
        self.assertEqual(hk.first_run(date(2027, 11, 30)), "2027-12-03 03:00")

    def test_coa_is_told_of_the_digest_and_a_subagent_is_not(self):
        self.assertIn("workspace_housekeeping", hk.description(False))
        self.assertIn("do not close this task", hk.description(False))
        self.assertNotIn("digest", hk.description(False))
        self.assertIn("digest", hk.description(True))
        self.assertTrue(hk.description(True).startswith(hk.description(False)))


class TestSeed(unittest.TestCase):
    """Real SQL on a database made by the product's schema script."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.db = os.path.join(self._tmp.name, "tasks.db")
        subprocess.run(["bash", os.path.join(SCRIPTS, "init_tasks_db.sh"), self.db],
                       check=True, capture_output=True)
        self.conn = sqlite3.connect(self.db)
        self.conn.row_factory = sqlite3.Row
        self.addCleanup(self.conn.close)
        self.conn.execute("INSERT INTO projects (name, workspace_path) VALUES ('General', '/tmp/general')")
        self.general = self.conn.execute("SELECT id FROM projects WHERE name='General'").fetchone()[0]

    def task(self, task_id):
        return self.conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()

    def add(self, agent, title, status="planned", tags=None):
        return self.conn.execute(
            "INSERT INTO tasks (title, status, assigned_to, tags, due_date) VALUES (?, ?, ?, ?, ?)",
            (title, status, agent, tags, DUE)).lastrowid

    def test_the_task_that_is_made(self):
        task_id, made = hk.seed(self.conn, "iris", is_coa=False, due_utc=DUE)
        self.assertTrue(made)
        row = self.task(task_id)
        self.assertEqual(row["title"], "Workspace housekeeping")
        self.assertEqual((row["status"], row["priority"]), ("planned", "normal"))
        self.assertEqual((row["assigned_to"], row["requested_by"], row["tags"]), ("iris", "system", "housekeeping"))
        self.assertEqual(row["due_date"], DUE)
        self.assertEqual(row["project_id"], self.general)
        self.assertEqual(row["task_kind"], "standard")
        self.assertEqual(row["description"], hk.description(False))

    def test_it_wakes_its_agent_when_it_comes_due(self):
        from agitop.data.tasks_reader import TasksReader
        task_id, _ = hk.seed(self.conn, "iris", is_coa=False, due_utc=DUE)
        self.conn.commit()
        reader = TasksReader(self.db)
        self.assertEqual(reader.count_pending("iris"), 0)   # due in the future
        self.conn.execute("UPDATE tasks SET due_date=datetime('now', '-1 minute') WHERE id=?", (task_id,))
        self.conn.commit()
        self.assertEqual(reader.count_pending("iris"), 1)

    def test_one_per_agent(self):
        first, made = hk.seed(self.conn, "iris", is_coa=False, due_utc=DUE)
        again, made_again = hk.seed(self.conn, "iris", is_coa=False, due_utc=DUE)
        self.assertEqual((made, made_again, again), (True, False, first))
        other, made_other = hk.seed(self.conn, "coa", is_coa=True, due_utc=DUE)
        self.assertTrue(made_other)
        self.assertNotEqual(other, first)
        self.assertIn("digest", self.task(other)["description"])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0], 2)

    def test_a_task_coa_made_by_hand_counts(self):
        by_hand = self.add("iris", "Monthly workspace Housekeeping (first Friday)")
        self.assertEqual(hk.seed(self.conn, "iris", is_coa=False, due_utc=DUE), (by_hand, False))

    def test_a_hand_made_task_counts_in_every_open_state(self):
        for status in ("planned", "in_progress", "waiting", "blocked", "frozen"):
            agent = f"a-{status}"
            by_hand = self.add(agent, "Workspace housekeeping", status=status)
            self.assertEqual(hk.seed(self.conn, agent, is_coa=False, due_utc=DUE), (by_hand, False), status)

    def test_a_hand_made_task_that_is_closed_or_cancelled_does_not_count(self):
        self.add("iris", "Workspace housekeeping", status="done")
        self.add("iris", "Workspace housekeeping", status="cancelled")
        _task_id, made = hk.seed(self.conn, "iris", is_coa=False, due_utc=DUE)
        self.assertTrue(made)

    def test_cancelling_the_code_made_task_switches_it_off(self):
        task_id, _ = hk.seed(self.conn, "iris", is_coa=False, due_utc=DUE)
        self.conn.execute("UPDATE tasks SET status='cancelled' WHERE id=?", (task_id,))
        self.assertEqual(hk.seed(self.conn, "iris", is_coa=False, due_utc=DUE), (task_id, False))

    def test_a_code_made_task_closed_as_done_is_replaced(self):
        task_id, _ = hk.seed(self.conn, "iris", is_coa=False, due_utc=DUE)
        self.conn.execute("UPDATE tasks SET status='done' WHERE id=?", (task_id,))
        new_id, made = hk.seed(self.conn, "iris", is_coa=False, due_utc=DUE)
        self.assertTrue(made)
        self.assertNotEqual(new_id, task_id)

    def test_the_tag_is_found_among_other_tags_and_not_inside_another_word(self):
        tagged = self.add("iris", "Tidy", tags="monthly,Housekeeping,keep")
        self.assertEqual(hk.existing(self.conn, "iris"), tagged)
        self.add("otto", "Tidy", tags="nohousekeepingtag")
        self.assertIsNone(hk.existing(self.conn, "otto"))

    def test_another_agents_task_does_not_count(self):
        self.add("otto", "Workspace housekeeping")
        _task_id, made = hk.seed(self.conn, "iris", is_coa=False, due_utc=DUE)
        self.assertTrue(made)

    def test_without_the_general_project_the_task_has_no_project(self):
        self.conn.execute("DELETE FROM projects")
        task_id, made = hk.seed(self.conn, "iris", is_coa=False, due_utc=DUE)
        self.assertTrue(made)
        self.assertIsNone(self.task(task_id)["project_id"])


class TestSetupCommand(DecisionCase):
    """`agictl task seed-housekeeping`, the command setup runs."""

    def test_coa_and_every_approved_subagent_get_one(self):
        out = self.answer(["task", "seed-housekeeping"])
        self.assertTrue(out["success"], out)
        self.assertEqual(out["made"], ["coa", "iris", "otto"])
        self.assertEqual(out["kept"], [])
        rows = self.tasks("SELECT assigned_to, description, due_date, project_id FROM tasks ORDER BY assigned_to")
        self.assertEqual([row["assigned_to"] for row in rows], ["coa", "iris", "otto"])
        self.assertIn("digest", rows[0]["description"])
        self.assertNotIn("digest", rows[1]["description"])
        general = self.tasks("SELECT id FROM projects WHERE name='General'")[0][0]
        self.assertEqual({row["project_id"] for row in rows}, {general})

    def test_the_due_date_is_a_first_friday_at_three_local_stored_in_utc(self):
        import local_time
        self.answer(["task", "seed-housekeeping"])
        stored = self.tasks("SELECT due_date FROM tasks WHERE assigned_to='coa'")[0][0]
        local = local_time.to_local(stored)
        self.assertEqual((local.weekday(), local.hour, local.minute), (4, 3, 0))
        self.assertLessEqual(local.day, 7)
        self.assertEqual(stored, local_time.typed_to_store(hk.first_run(hk.today_local())))

    def test_a_second_run_makes_nothing(self):
        self.answer(["task", "seed-housekeeping"])
        out = self.answer(["task", "seed-housekeeping"])
        self.assertEqual(out["made"], [])
        self.assertEqual(out["kept"], ["coa", "iris", "otto"])
        self.assertEqual(self.tasks("SELECT COUNT(*) FROM tasks")[0][0], 3)

    def test_no_task_for_the_system_row_a_pending_subagent_or_one_being_removed(self):
        self.set_agent("iris", "pending_approval", 1)
        self.set_agent("otto", "removal_requested", 1)
        out = self.answer(["task", "seed-housekeeping"])
        self.assertEqual(out["made"], ["coa"])
        self.assertEqual(self.tasks("SELECT COUNT(*) FROM tasks")[0][0], 1)

    def test_a_deactivated_or_stopped_subagent_still_gets_one(self):
        self.set_agent("iris", None, 1)
        self.set_agent("otto", "circuit_breaker", 0)
        self.assertEqual(self.answer(["task", "seed-housekeeping"])["made"], ["coa", "iris", "otto"])

    def test_coa_gets_one_even_where_its_row_is_missing(self):
        self.agents("DELETE FROM agents WHERE name='coa'")
        self.assertIn("coa", self.answer(["task", "seed-housekeeping"])["made"])

    def test_an_agent_cannot_run_it(self):
        for caller in ("coa", "iris"):
            result = self.invoke(["task", "seed-housekeeping"], caller=caller)
            self.assertNotEqual(result.exit_code, 0)
            self.assertIn("Setup runs this command.", result.stdout)
        self.assertEqual(self.tasks("SELECT COUNT(*) FROM tasks")[0][0], 0)

    def test_the_command_is_hidden(self):
        self.assertTrue(cli.task.commands["seed-housekeeping"].hidden)


class TestApprovalMakesTheSubagentsTask(DecisionCase):
    """The step `agictl agent approve` runs once the subagent is active."""

    def test_the_new_subagent_gets_its_task_and_coa_is_told_its_id(self):
        task_id, told = cli._after_subagent_approved("iris", "Developer")
        self.assertTrue(told)
        row = self.tasks("SELECT assigned_to, tags, status FROM tasks WHERE id=?", (task_id,))[0]
        self.assertEqual(tuple(row), ("iris", "housekeeping", "planned"))
        notice = self.inbox("coa")
        self.assertEqual(len(notice), 1)
        self.assertIn(f"task #{task_id}", notice[0])
        self.assertIn("Do not add one", notice[0])

    def test_setup_after_the_approval_makes_no_second_one(self):
        task_id, _ = cli._after_subagent_approved("iris", "Developer")
        out = self.answer(["task", "seed-housekeeping"])
        self.assertIn("iris", out["kept"])
        self.assertEqual(out["tasks"]["iris"], task_id)


class TestSetupMakesItOnInstallAndOnUpdate(unittest.TestCase):
    """Source check of setup.sh: the step is not under the install-only guard."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(os.path.dirname(CORE_INFRA), "setup.sh"), encoding="utf-8") as handle:
            cls.lines = handle.read().splitlines()
        cls.call = next(i for i, line in enumerate(cls.lines) if "task seed-housekeeping" in line)

    def test_setup_calls_the_command_as_watchdog_after_general_is_made(self):
        self.assertIn('sudo -u "${WATCHDOG_USER}" "${AGICTL_PATH}" task seed-housekeeping', self.lines[self.call])
        general = next(i for i, text in enumerate(self.lines) if "project seed-general" in text)
        self.assertLess(general, self.call)
        self.assertLess(self.call - general, 20)

    def test_the_call_is_before_the_install_only_steps(self):
        step9 = next(i for i, line in enumerate(self.lines) if line.startswith("# ─── Step 9:"))
        self.assertLess(self.call, step9)
        self.assertRegex(self.lines[step9 + 1], r'^if \[ "\$\{UPDATE_MODE\}" = false \]')

    def test_no_enclosing_condition_tests_the_update_mode(self):
        """Walk back from the call: every `if` still open at the call is listed."""
        depth, enclosing = 0, []
        for line in reversed(self.lines[:self.call]):
            text = line.strip()
            if re.fullmatch(r"fi(\s+#.*)?", text):
                depth += 1
            elif re.fullmatch(r"if .*; then(\s+#.*)?", text):   # a shell `if`, not one in an embedded program
                if depth:
                    depth -= 1
                else:
                    enclosing.append(text)
        self.assertEqual(enclosing, ['if [ -f "${AGICTL_PATH}" ]; then'], enclosing)

    def test_a_failure_is_said_and_does_not_stop_setup(self):
        passage = "\n".join(self.lines[self.call:self.call + 5])
        self.assertTrue(self.lines[self.call].lstrip().startswith("if sudo "))
        self.assertIn('warn "Monthly housekeeping task could not be made"', passage)

    def test_the_seed_uses_no_column_newer_than_the_update_it_runs_in(self):
        """Step 8d runs before the update refreshes the schema: old columns only."""
        with open(os.path.join(CORE_INFRA, "agictl", "housekeeping_task.py"), encoding="utf-8") as handle:
            text = handle.read()
        insert = text[text.index('"INSERT INTO tasks'):text.index("VALUES (?, ?, 'planned'")]
        columns = set(re.findall(r"[a-z_]+", insert.replace("INSERT INTO tasks", "")))
        self.assertEqual(columns, {"title", "description", "status", "priority", "tags", "assigned_to",
                                   "requested_by", "due_date", "project_id"})


if __name__ == "__main__":
    unittest.main()
