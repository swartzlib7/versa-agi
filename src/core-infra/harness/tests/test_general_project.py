"""The reserved project `General`, for tasks that belong to no project.

Setup makes it on every run, a new install and an update alike. It cannot be
renamed or archived, it holds no documents, and a reminder goes into it
(state_project_skills.md §1.4).
"""

import json
import os
import re
import unittest

from harness.tests.project_case import ProjectCase

import project_docs
import project_workspace

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class TestSeed(ProjectCase):
    def general(self):
        rows = self.sql("SELECT * FROM projects WHERE name='General'")
        return dict(rows[0]) if rows else None

    def test_a_new_install_gets_the_project(self):
        out = self.answer(["project", "seed-general"])
        self.assertEqual((out["success"], out["created"], out["reactivated"]), (True, True, False))
        row = self.general()
        self.assertEqual(out["project_id"], row["id"])
        self.assertEqual((row["type"], row["status"], row["description"]),
                         ("local", "active", project_docs.GENERAL_DESCRIPTION))
        self.assertEqual(row["workspace_path"], os.path.join(self.workspace, "General"))
        self.assertTrue(os.path.isfile(os.path.join(row["workspace_path"], "README.md")))

    def test_coa_is_its_owner_and_its_only_member(self):
        project_id = self.answer(["project", "seed-general"])["project_id"]
        rows = self.sql("SELECT member_id, roles FROM project_members WHERE project_id=?", (project_id,))
        self.assertEqual([tuple(r) for r in rows], [("coa", "owner")])

    def test_it_has_no_document_home(self):
        self.answer(["project", "seed-general"])
        self.assertFalse(os.path.exists(os.path.join(self.workspace, "General", "docs")))

    def test_every_later_run_changes_nothing(self):
        first = self.answer(["project", "seed-general"])
        again = self.answer(["project", "seed-general"])
        self.assertEqual((again["project_id"], again["created"], again["reactivated"]),
                         (first["project_id"], False, False))
        self.assertEqual(len(self.sql("SELECT id FROM projects WHERE name='General'")), 1)

    def test_a_project_of_that_name_that_is_already_there_is_kept_as_it_is(self):
        project_id, path = self.bare_project("General", "our-general")
        self.put(os.path.join(path, "notes.md"), "ours\n")
        self.member(project_id, "iris")
        task_id = self.task(project_id, "iris")
        out = self.answer(["project", "seed-general"])
        self.assertEqual((out["project_id"], out["created"], out["reactivated"]), (project_id, False, False))
        row = self.general()
        self.assertEqual((row["workspace_path"], row["description"]), (path, None))
        self.assertEqual(self.read(os.path.join(path, "notes.md")), "ours\n")
        self.assertEqual(len(self.sql("SELECT 1 FROM project_members WHERE project_id=?", (project_id,))), 2)
        self.assertEqual(self.sql("SELECT project_id FROM tasks WHERE id=?", (task_id,))[0][0], project_id)

    def test_one_that_was_paused_or_archived_is_set_active(self):
        project_id, _ = self.bare_project("General", "General")
        for status in ("paused", "archived"):
            self.sql("UPDATE projects SET status=? WHERE id=?", (status, project_id))
            out = self.answer(["project", "seed-general"])
            self.assertTrue(out["reactivated"], status)
            self.assertEqual(self.general()["status"], "active")

    def test_a_folder_of_that_name_without_a_project_does_not_stop_it(self):
        os.makedirs(os.path.join(self.workspace, "General"))
        out = self.answer(["project", "seed-general"])
        self.assertTrue(out["created"], out)
        self.assertEqual(self.general()["workspace_path"], os.path.join(self.workspace, "general"))

    def test_a_project_that_differs_only_in_capitals_is_another_project(self):
        other, _ = self.add_project("general")
        out = self.answer(["project", "seed-general"])
        self.assertTrue(out["created"])
        self.assertNotEqual(out["project_id"], other)
        self.assertEqual(self.sql("SELECT status FROM projects WHERE id=?", (other,))[0][0], "active")

    def test_an_agent_cannot_run_it(self):
        result = self.invoke(["project", "seed-general"], caller="iris")
        self.assertEqual(result.exit_code, 1)
        self.assertIsNone(self.general())


class TestReserved(ProjectCase):
    def setUp(self):
        super().setUp()
        self.project_id = self.answer(["project", "seed-general"])["project_id"]

    def test_the_name_is_on_the_reserved_list(self):
        self.assertIn("General", project_workspace.RESERVED_SYSTEM_PROJECTS)
        self.assertTrue(project_workspace.is_reserved_system_project(project_docs.GENERAL))

    def test_the_copies_of_the_reserved_list_say_the_same(self):
        # Used only where project_workspace cannot be imported.
        for file in ("agictl/cli.py", "agitop/data/tasks_reader.py", "agitop/panels/projects.py"):
            with open(os.path.join(CORE_INFRA, file), encoding="utf-8") as handle:
                found = re.search(r"^\s+RESERVED(?:_SYSTEM_PROJECTS)? = \{([^}]*)\}", handle.read(), re.M)
            self.assertIsNotNone(found, file)
            names = {name.strip().strip('"') for name in found.group(1).split(",")}
            self.assertEqual(names, set(project_workspace.RESERVED_SYSTEM_PROJECTS), file)

    def test_it_cannot_be_archived(self):
        for caller in ("coa", "iris", None):
            for extra in ((), ("--zip",)):
                result = self.invoke(["project", "archive", self.project_id, *extra], caller=caller)
                self.assertEqual(result.exit_code, 1)
                self.assertIn("'General' is a protected system project and cannot be archived", result.stdout)
        self.assertEqual(self.sql("SELECT status FROM projects WHERE id=?", (self.project_id,))[0][0], "active")
        self.assertTrue(os.path.isdir(os.path.join(self.workspace, "General")))

    def test_it_cannot_be_renamed(self):
        result = self.invoke(["project", "update", self.project_id, "--name", "Misc"], caller="coa")
        self.assertEqual(result.exit_code, 1)
        self.assertIn("'General' is a protected system project and cannot be renamed", result.stdout)
        self.assertEqual(self.sql("SELECT name FROM projects WHERE id=?", (self.project_id,))[0][0], "General")

    def test_no_other_project_can_take_the_name(self):
        other, _ = self.add_project("Atlas")
        result = self.invoke(["project", "update", other, "--name", "General"], caller="coa")
        self.assertEqual(result.exit_code, 1)
        self.assertIn("'General' is reserved for a system project", result.stdout)

    def test_agitop_refuses_the_rename_and_the_delete(self):
        from agitop.data.tasks_reader import TasksReader
        reader = TasksReader(self.tasks_db)
        self.assertFalse(reader.update_project(self.project_id, {"name": "Misc"}))
        self.sql("UPDATE projects SET status='archived' WHERE id=?", (self.project_id,))
        ok, message = reader.delete_project(self.project_id)
        self.assertFalse(ok)
        self.assertIn("protected system project", message)

    def test_its_description_may_still_be_changed(self):
        out = self.answer(["project", "update", self.project_id, "--desc", "Loose ends"], caller="coa")
        self.assertTrue(out["success"])

    def test_any_agent_adds_a_task_to_it_without_being_a_member(self):
        out = self.answer(["task", "add", "Relay a message", "--project", self.project_id,
                           "--due-date", "now"], caller="iris")
        self.assertTrue(out["success"], out)
        registry = self.answer(["task", "triage-registry", "--agent", "iris"])
        general = [p for p in registry["projects"] if p["name"] == "General"]
        self.assertEqual(len(general), 1, "the registry shows the project while the agent holds a task there")
        self.assertFalse(general[0]["documents"])
        self.assertEqual(general[0]["task_now"]["status"], "due")

    def test_task_add_still_requires_a_project(self):
        result = self.invoke(["task", "add", "Relay a message", "--due-date", "now"], caller="iris")
        self.assertEqual(result.exit_code, 1)
        self.assertIn("--project is required", result.stdout)


class TestReminder(ProjectCase):
    WHEN = ("--due-date", "2031-03-04 15:00")

    def test_a_reminder_goes_into_the_general_project(self):
        project_id = self.answer(["project", "seed-general"])["project_id"]
        out = self.answer(["task", "reminder", "Call the bank", *self.WHEN], caller="iris")
        self.assertTrue(out["success"])
        self.assertEqual(out["project_id"], project_id)
        self.assertEqual(self.sql("SELECT project_id FROM tasks WHERE id=?", (out["task_id"],))[0][0], project_id)

    def test_without_the_project_a_reminder_has_none_as_before(self):
        out = self.answer(["task", "reminder", "Call the bank", *self.WHEN], caller="iris")
        self.assertTrue(out["success"])
        self.assertIsNone(out["project_id"])
        self.assertIsNone(self.sql("SELECT project_id FROM tasks WHERE id=?", (out["task_id"],))[0][0])

    def test_a_reminder_needs_a_time(self):
        self.answer(["project", "seed-general"])
        result = self.invoke(["task", "reminder", "Call the bank", "--category", "instruction"], caller="iris")
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("A reminder needs a time", result.stdout)
        self.assertIn("keep it in memory", result.stdout)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM tasks")[0][0], 0)

    def test_a_time_that_is_not_a_date_is_refused(self):
        result = self.invoke(["task", "reminder", "Call the bank", "--due-date", "soon"], caller="iris")
        self.assertNotEqual(result.exit_code, 0)
        self.assertEqual(self.sql("SELECT COUNT(*) FROM tasks")[0][0], 0)

    def test_it_is_stored_in_utc_and_wakes_its_agent_when_due(self):
        import local_time
        from agitop.data.tasks_reader import TasksReader
        out = self.answer(["task", "reminder", "Call the bank", *self.WHEN, "--requested-by", "uid-jo"],
                          caller="iris")
        row = self.sql("SELECT due_date, status, tags, requested_by, assigned_to, title FROM tasks WHERE id=?",
                       (out["task_id"],))[0]
        self.assertEqual(row["due_date"], local_time.typed_to_store("2031-03-04 15:00"))
        self.assertEqual(out["due_date"], local_time.show(row["due_date"]))
        self.assertEqual((row["status"], row["tags"], row["requested_by"], row["assigned_to"]),
                         ("planned", "reminder,general", "uid-jo", "iris"))
        self.assertEqual(row["title"], "[GENERAL] Call the bank")
        reader = TasksReader(self.tasks_db)
        self.assertEqual(reader.count_pending("iris"), 0)
        now = self.answer(["task", "reminder", "Now", "--due-date", "now"], caller="iris")
        self.assertTrue(now["success"])
        self.assertEqual(reader.count_pending("iris"), 1)

    def test_the_reply(self):
        self.answer(["project", "seed-general"])
        out = self.answer(["task", "reminder", "Call back", "--category", "instruction", *self.WHEN], caller="iris")
        self.assertEqual(sorted(out), ["category", "due_date", "project_id", "success", "task_id", "text", "type"])


class TestSetupMakesItOnInstallAndOnUpdate(unittest.TestCase):
    """Source check of setup.sh: the step is not under the install-only guard."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(os.path.dirname(CORE_INFRA), "setup.sh"), encoding="utf-8") as handle:
            cls.lines = handle.read().splitlines()
        cls.call = next(i for i, line in enumerate(cls.lines) if "project seed-general" in line)

    def test_setup_calls_the_command_as_watchdog_beside_agi_tools(self):
        line = self.lines[self.call]
        self.assertIn('sudo -u "${WATCHDOG_USER}" "${AGICTL_PATH}" project seed-general', line)
        tools = next(i for i, text in enumerate(self.lines) if 'project add "AGi-Tools"' in text)
        self.assertLess(tools, self.call)
        self.assertLess(self.call - tools, 20)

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
        self.assertIn('warn "General project could not be made"', passage)


if __name__ == "__main__":
    unittest.main()
