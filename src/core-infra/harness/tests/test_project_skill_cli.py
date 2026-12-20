"""`agictl project skill`, the checklist when a task closes, and the IDE seed's list.

state_project_skills.md §1.1 and §3.1. Real commands against the shipped
schema in a temp instance (harness/tests/project_case.py).
"""

import json
import os
import unittest
from unittest import mock

from harness.tests.project_case import STATE, ProjectCase, cli

import project_docs

CHECKLIST_START = "Before you move on: did this task show a pitfall"


class TestProjectSkill(ProjectCase):
    def setUp(self):
        super().setUp()
        self.project_id, self.path = self.add_project("Atlas")
        self.file = os.path.join(self.path, STATE, "_project_skill.md")
        self.put(self.file, "# Project skill: Atlas\n\nRun `make test` before a hand-over.\n")
        self.member(self.project_id, "iris", os.path.join(self.homes["iris"], "workspace", "atlas"))

    def test_a_member_is_given_the_text(self):
        result = self.invoke(["project", "skill", self.project_id], caller="iris")
        self.assertEqual(result.exit_code, 0, result.stdout)
        self.assertEqual(result.stdout, "# Project skill: Atlas\n\nRun `make test` before a hand-over.\n")

    def test_coa_and_the_primary_user_read_every_projects(self):
        self.sql("DELETE FROM project_members WHERE project_id=? AND member_id='coa'", (self.project_id,))
        for caller in ("coa", None):
            result = self.invoke(["project", "skill", self.project_id], caller=caller)
            self.assertEqual(result.exit_code, 0, caller)
            self.assertIn("make test", result.stdout)

    def test_an_agent_that_is_not_a_member_is_refused(self):
        result = self.invoke(["project", "skill", self.project_id], caller="otto")
        self.assertEqual(result.exit_code, 1)
        out = json.loads(result.stdout)
        self.assertEqual(out["error"], "Agent 'otto' is not a member of project 'Atlas'. "
                                       "A project skill is given to the project's members only.")
        self.assertNotIn("make test", result.stdout + result.stderr)

    def test_a_non_member_is_refused_the_path_and_the_harness_form_too(self):
        for option in ("--path", "--harness"):
            result = self.invoke(["project", "skill", self.project_id, option], caller="otto")
            self.assertEqual(result.exit_code, 1, option)
            self.assertNotIn("make test", result.stdout)
            self.assertNotIn(self.file, result.stdout)

    def test_an_agent_whose_name_starts_a_members_name_is_not_that_member(self):
        self.member(self.project_id, "otto-two")
        self.assertEqual(self.invoke(["project", "skill", self.project_id], caller="otto").exit_code, 1)

    def test_a_project_without_the_file_says_how_it_gets_one(self):
        os.remove(self.file)
        result = self.invoke(["project", "skill", self.project_id], caller="coa")
        self.assertEqual(result.exit_code, 1)
        out = json.loads(result.stdout)
        self.assertTrue(out["missing"])
        self.assertEqual(out["error"], f"Project 'Atlas' has no project skill yet (looked for {self.file}). "
                                       f"Its lead writes the missing documents with: "
                                       f"agictl project scaffold {self.project_id}")

    def test_a_file_over_the_limit_is_cut_with_the_closing_line(self):
        self.put(self.file, "é" * 9000 + "TAIL")
        result = self.invoke(["project", "skill", self.project_id], caller="iris")
        self.assertTrue(result.stdout.startswith("é" * 8000))
        self.assertNotIn("TAIL", result.stdout)
        self.assertTrue(result.stdout.endswith(f"[Cut at 8,000 characters. The whole file: {self.file}]\n"))
        self.assertLess(len(result.stdout), 8200)

    def test_a_file_at_the_limit_is_given_whole(self):
        self.put(self.file, "a" * 8000)
        result = self.invoke(["project", "skill", self.project_id], caller="iris")
        self.assertEqual(result.stdout.strip(), "a" * 8000)

    def test_path_says_where_it_is_and_whether_it_is_there(self):
        out = self.answer(["project", "skill", self.project_id, "--path"], caller="iris")
        self.assertEqual(out, {"success": True, "project_id": self.project_id, "project": "Atlas",
                               "lead": "coa", "file": self.file, "exists": True})
        os.remove(self.file)
        self.assertFalse(self.answer(["project", "skill", self.project_id, "--path"])["exists"])

    def test_the_harness_form_carries_the_text_and_the_file(self):
        out = self.answer(["project", "skill", self.project_id, "--harness"], caller="iris")
        self.assertEqual(out["text"], "# Project skill: Atlas\n\nRun `make test` before a hand-over.\n")
        self.assertEqual((out["success"], out["lead"], out["file"], out["cut"], out["chars"]),
                         (True, "coa", self.file, False, len(out["text"])))
        self.put(self.file, "a" * 9000)
        out = self.answer(["project", "skill", self.project_id, "--harness"], caller="iris")
        self.assertTrue(out["cut"])
        self.assertIn("[Cut at 8,000 characters.", out["text"])

    def test_on_a_git_project_a_member_is_given_the_leads_copy_not_its_own(self):
        clone = os.path.join(self.homes["iris"], "workspace", "atlas")
        self.put(os.path.join(clone, STATE, "_project_skill.md"), "the member's own branch\n")
        result = self.invoke(["project", "skill", self.project_id], caller="iris")
        self.assertIn("make test", result.stdout)
        self.assertNotIn("own branch", result.stdout)

    def test_the_lead_is_the_owner_member_and_its_clone_is_read(self):
        clone = os.path.join(self.homes["iris"], "workspace", "atlas")
        self.put(os.path.join(clone, STATE, "_project_skill.md"), "iris leads this one\n")
        self.sql("UPDATE project_members SET roles='contributor' WHERE project_id=? AND member_id='coa'",
                 (self.project_id,))
        self.sql("UPDATE project_members SET roles='developer,owner' WHERE project_id=? AND member_id='iris'",
                 (self.project_id,))
        out = self.answer(["project", "skill", self.project_id, "--harness"], caller="coa")
        self.assertEqual((out["lead"], out["text"]), ("iris", "iris leads this one\n"))
        self.assertEqual(out["file"], os.path.join(clone, STATE, "_project_skill.md"))

    def test_the_config_may_name_a_file_the_project_already_has(self):
        self.put(os.path.join(self.path, "AGENTS.md"), "the door this repository came with\n")
        self.put(os.path.join(self.path, STATE, "_project.yml"), "project_skill: AGENTS.md\n")
        out = self.answer(["project", "skill", self.project_id, "--harness"], caller="iris")
        self.assertEqual(out["text"], "the door this repository came with\n")
        self.assertEqual(out["file"], os.path.join(self.path, "AGENTS.md"))

    def test_a_config_cannot_send_the_read_out_of_the_project(self):
        secret = os.path.join(self.homes["coa"], "private.key")
        self.put(secret, "SECRET-KEY")
        self.put(os.path.join(self.path, STATE, "_project.yml"), f"project_skill: {secret}\n")
        self.assertIn("make test", self.invoke(["project", "skill", self.project_id], caller="iris").stdout)
        self.put(os.path.join(self.path, STATE, "_project.yml"), "project_skill: ../../private.key\n")
        self.assertIn("make test", self.invoke(["project", "skill", self.project_id], caller="iris").stdout)

    def test_a_link_out_of_the_project_is_refused_and_its_content_is_not_printed(self):
        secret = os.path.join(self.homes["coa"], "private.key")
        self.put(secret, "SECRET-KEY")
        os.remove(self.file)
        os.symlink(secret, self.file)
        for option in ((), ("--harness",)):
            result = self.invoke(["project", "skill", self.project_id, *option], caller="iris")
            self.assertEqual(result.exit_code, 1)
            self.assertNotIn("SECRET-KEY", result.stdout + result.stderr)
            self.assertIn("is not a file inside the project folder", json.loads(result.stdout)["error"])

    def test_the_general_project_has_none(self):
        general, _ = self.bare_project("General", "General")
        result = self.invoke(["project", "skill", general], caller="coa")
        self.assertEqual(result.exit_code, 1)
        self.assertEqual(json.loads(result.stdout)["error"],
                         "'General' holds tasks that belong to no project. It has no project skill.")

    def test_a_project_that_does_not_exist(self):
        result = self.invoke(["project", "skill", 999], caller="coa")
        self.assertEqual(result.exit_code, 1)
        self.assertIn("Project id 999 not found", result.stdout)

    def test_no_output_of_these_commands_carries_the_git_access_token(self):
        self.sql("UPDATE projects SET access_token='tok-SECRET-123' WHERE id=?", (self.project_id,))
        for args in (["project", "skill", self.project_id], ["project", "skill", self.project_id, "--path"],
                     ["project", "skill", self.project_id, "--harness"],
                     ["project", "scaffold", self.project_id], ["project", "skill-list", "coa"],
                     ["task", "triage-registry", "--agent", "coa"]):
            result = self.invoke(args, caller="coa")
            self.assertNotIn("tok-SECRET-123", result.stdout + result.stderr, args)


class TestChecklistWhenATaskCloses(ProjectCase):
    def setUp(self):
        super().setUp()
        self.project_id, self.path = self.add_project("Atlas")
        self.file = os.path.join(self.path, STATE, "_project_skill.md")

    def status(self, task_id):
        return self.sql("SELECT status FROM tasks WHERE id=?", (task_id,))[0]["status"]

    def test_task_done_on_a_project_shows_it_on_stderr_and_closes(self):
        task_id = self.task(self.project_id)
        result = self.invoke(["task", "done", task_id], caller="coa")
        self.assertEqual(json.loads(result.stdout), {"success": True, "task_id": task_id, "status": "done"})
        self.assertEqual(result.stderr.strip(), project_docs.checklist(self.file))
        self.assertEqual(self.status(task_id), "done")

    def test_task_update_status_done_shows_it_too(self):
        task_id = self.task(self.project_id)
        result = self.invoke(["task", "update", task_id, "--status", "done"], caller="coa")
        self.assertEqual(json.loads(result.stdout),
                         {"success": True, "task_id": task_id, "updated_fields": ["status"]})
        self.assertEqual(result.stderr.strip(), project_docs.checklist(self.file))
        self.assertEqual(self.status(task_id), "done")

    def test_the_reply_on_stdout_is_the_same_with_and_without_a_project(self):
        with_project = self.invoke(["task", "done", self.task(self.project_id)]).stdout
        without = self.invoke(["task", "done", self.task(None)]).stdout
        strip = lambda text: {k: v for k, v in json.loads(text).items() if k != "task_id"}
        self.assertEqual(strip(with_project), strip(without))

    def test_a_task_without_a_project_shows_nothing(self):
        task_id = self.task(None)
        for args in (["task", "done", task_id], ["task", "update", task_id, "--status", "done"]):
            result = self.invoke(args, caller="coa")
            self.assertEqual(result.stderr, "")
        self.assertEqual(self.status(task_id), "done")

    def test_another_status_change_shows_nothing(self):
        task_id = self.task(self.project_id)
        for args in (["task", "update", task_id, "--status", "in_progress"],
                     ["task", "update", task_id, "--priority", "high"], ["task", "cancel", task_id]):
            self.assertEqual(self.invoke(args, caller="coa").stderr, "", args)

    def test_a_task_in_the_general_project_shows_nothing(self):
        general, _ = self.bare_project("General", "General")
        task_id = self.task(general)
        self.assertEqual(self.invoke(["task", "done", task_id], caller="coa").stderr, "")
        self.assertEqual(self.status(task_id), "done")

    def test_it_names_the_file_the_config_names(self):
        self.put(os.path.join(self.path, STATE, "_project.yml"), "project_skill: AGENTS.md\n")
        result = self.invoke(["task", "done", self.task(self.project_id)], caller="coa")
        self.assertIn(f"({os.path.join(self.path, 'AGENTS.md')})", result.stderr)

    def test_a_member_is_told_the_leads_file(self):
        self.member(self.project_id, "iris", os.path.join(self.homes["iris"], "workspace", "atlas"))
        result = self.invoke(["task", "done", self.task(self.project_id, "iris")], caller="iris")
        self.assertIn(f"({self.file})", result.stderr)

    def test_when_the_file_cannot_be_worked_out_the_task_still_closes_and_the_command_is_named(self):
        task_id = self.task(self.project_id)
        with mock.patch.object(cli, "_project_documents", side_effect=OSError("gone")):
            result = self.invoke(["task", "done", task_id], caller="coa")
        self.assertEqual(self.status(task_id), "done")
        self.assertTrue(result.stderr.startswith(CHECKLIST_START))
        self.assertIn(f"`agictl project skill {self.project_id} --path` names the file", result.stderr)

    def test_a_task_that_does_not_exist_shows_nothing(self):
        result = self.invoke(["task", "done", 999], caller="coa")
        self.assertEqual(result.stderr, "")


class TestIdeSeedList(ProjectCase):
    def test_it_lists_the_projects_the_agent_has_open_tasks_on(self):
        atlas, atlas_path = self.add_project("Atlas")
        beta, _ = self.bare_project("Beta", "beta")
        quiet, _ = self.add_project("Quiet")
        done, _ = self.add_project("Finished")
        general, _ = self.bare_project("General", "General")
        self.task(atlas, due="+3 days")          # open, due later: still listed
        self.task(beta, status="in_progress")
        self.task(done, status="done")
        self.task(general)
        self.task(quiet, agent="iris")
        result = self.invoke(["project", "skill-list", "coa"])
        self.assertEqual(result.exit_code, 0, result.stderr)
        file = os.path.join(atlas_path, STATE, "_project_skill.md")
        self.assertIn(f"- Atlas (#{atlas}): `agictl project skill {atlas}` (file: {file})", result.stdout)
        self.assertIn(f"- Beta (#{beta}): no project skill yet. `agictl project scaffold {beta}` "
                      "writes the missing documents.", result.stdout)
        for absent in ("Quiet", "Finished", "General"):
            self.assertNotIn(absent, result.stdout)

    def test_nothing_is_printed_when_there_is_no_such_project(self):
        result = self.invoke(["project", "skill-list", "coa"])
        self.assertEqual((result.exit_code, result.stdout), (0, ""))

    def test_a_subagent_is_shown_only_projects_it_is_a_member_of(self):
        atlas, _ = self.add_project("Atlas")
        other, _ = self.add_project("Other")
        self.member(atlas, "iris")
        self.task(atlas, agent="iris")
        self.task(other, agent="iris")
        out = self.invoke(["project", "skill-list", "iris"], caller="iris").stdout
        self.assertIn("Atlas", out)
        self.assertNotIn("Other", out)

    def test_another_subagent_cannot_ask_for_it(self):
        self.assertEqual(self.invoke(["project", "skill-list", "iris"], caller="otto").exit_code, 1)

    def test_lifeline_puts_it_into_the_seed_before_the_always_on_skills(self):
        core = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with open(os.path.join(core, "lifeline.sh"), encoding="utf-8") as handle:
            lifeline = handle.read()
        call = lifeline.index('agictl project skill-list "${AGENT_NAME}"')
        seed_start = lifeline.index('echo "# versa-agi_ide.md"')
        self.assertLess(seed_start, call)
        self.assertLess(call, lifeline.index('echo "## Always-on skills (IDE session)"'))
        self.assertLess(call, lifeline.index('} > "${_IDE_OUT}"'))

    def test_the_door_tells_coa_to_read_it(self):
        core = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with open(os.path.join(os.path.dirname(core), "coa-env", "AGENTS.md"), encoding="utf-8") as handle:
            door = handle.read()
        self.assertIn("Before you work on a project, read its project skill", door)
        self.assertIn("`agictl project skill <project_id>`", door)


if __name__ == "__main__":
    unittest.main()
