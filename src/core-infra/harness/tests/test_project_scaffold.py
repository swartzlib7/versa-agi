"""`agictl project add` writes a project's documents, and `project scaffold` the missing ones.

Three files in docs/production/state/: _project.yml, the index shape_<dir>.md
and the project skill _project_skill.md (state_project_skills.md §1.1).

agictl runs as the system account and writes into the project as the account
that owns the folder. That account cannot read the system's code folder, so
the templates are read by agictl and only their text is handed over (a
template was copied with `cp` run as COA before 3.13.0, which failed with
"Permission denied" on every install).
"""

import os
import subprocess
import unittest
from unittest import mock

from harness.tests.project_case import STATE, TEMPLATES, ProjectCase, cli

import project_docs

FILES = ("_project.yml", "shape_atlas.md", "_project_skill.md")


class TestTheScaffold(ProjectCase):
    def setUp(self):
        super().setUp()
        self.project = os.path.join(self.workspace, "atlas")
        os.makedirs(self.project)
        self.state = os.path.join(self.project, STATE)

    def test_it_writes_the_three_files_from_the_shipped_templates(self):
        result = cli._scaffold_production_statefold(self.project, "Atlas Site")
        self.assertEqual(result, {"written": [STATE + name for name in FILES], "kept": [], "failed": []})
        for name, template in zip(FILES, ("_project.yml", "shape_solution.md", "_project_skill.md")):
            shipped = project_docs.fill(self.read(os.path.join(TEMPLATES, template)), "Atlas Site", "atlas")
            self.assertEqual(self.read(os.path.join(self.state, name)), shipped, name)

    def test_the_config_names_the_index_and_the_project_skill(self):
        cli._scaffold_production_statefold(self.project, "Atlas Site")
        config = project_docs.parse_config(self.read(os.path.join(self.state, "_project.yml")))
        self.assertEqual(config["shape_file"], STATE + "shape_atlas.md")
        self.assertEqual(config["project_skill"], STATE + "_project_skill.md")
        self.assertIn("# Shape: Atlas Site", self.read(os.path.join(self.state, "shape_atlas.md")))
        self.assertIn("# Project skill: Atlas Site", self.read(os.path.join(self.state, "_project_skill.md")))

    def test_the_writing_account_is_never_given_a_template_path(self):
        real = cli.subprocess.run
        seen = []

        def run(cmd, *args, **kwargs):
            seen.append(list(cmd))
            return real(cmd, *args, **kwargs)

        with mock.patch.object(cli.subprocess, "run", side_effect=run):
            cli._scaffold_production_statefold(self.project)
        self.assertTrue(seen)
        for cmd in seen:
            self.assertFalse(any("production_statefold" in part for part in cmd), cmd)

    def test_without_a_config_template_the_same_stub_is_written(self):
        real_open = open

        def no_template(path, *args, **kwargs):
            if str(path).endswith(os.path.join("templates", "_project.yml")):
                raise PermissionError(13, "Permission denied", path)
            return real_open(path, *args, **kwargs)

        with mock.patch("builtins.open", side_effect=no_template):
            cli._scaffold_production_statefold(self.project, "Atlas Site")
        self.assertEqual(
            self.read(os.path.join(self.state, "_project.yml")),
            project_docs.fill(self.read(os.path.join(TEMPLATES, "_project.yml")), "Atlas Site", "atlas"),
            "the stub in project_docs.py and the shipped template must agree")

    def test_a_template_that_cannot_be_read_is_reported_and_the_others_are_written(self):
        real_open = open

        def no_skill(path, *args, **kwargs):
            if str(path).endswith(os.path.join("templates", "_project_skill.md")):
                raise PermissionError(13, "Permission denied", path)
            return real_open(path, *args, **kwargs)

        with mock.patch("builtins.open", side_effect=no_skill):
            result = cli._scaffold_production_statefold(self.project)
        self.assertEqual(result["failed"], [STATE + "_project_skill.md"])
        self.assertEqual(result["written"], [STATE + "_project.yml", STATE + "shape_atlas.md"])
        self.assertFalse(os.path.exists(os.path.join(self.state, "_project_skill.md")))

    def test_files_that_are_there_are_left_alone(self):
        self.put(os.path.join(self.state, "_project.yml"), "doc_home: docs/production/state/\n")
        self.put(os.path.join(self.state, "_project_skill.md"), "ours\n")
        result = cli._scaffold_production_statefold(self.project)
        self.assertEqual(result["kept"], [STATE + "_project.yml", STATE + "_project_skill.md"])
        self.assertEqual(result["written"], [STATE + "shape_atlas.md"])
        self.assertEqual(self.read(os.path.join(self.state, "_project.yml")), "doc_home: docs/production/state/\n")
        self.assertEqual(self.read(os.path.join(self.state, "_project_skill.md")), "ours\n")

    def test_an_existing_config_decides_where_the_other_two_go(self):
        self.put(os.path.join(self.state, "_project.yml"),
                 "doc_home: design/state/\nshape_file:\nproject_skill: AGENTS.md\n")
        self.put(os.path.join(self.project, "AGENTS.md"), "the door this repository came with\n")
        result = cli._scaffold_production_statefold(self.project)
        self.assertEqual(result["written"], ["design/state/shape_atlas.md"])
        self.assertEqual(result["kept"], [STATE + "_project.yml", "AGENTS.md"])
        self.assertFalse(os.path.exists(os.path.join(self.project, "design/state/_project_skill.md")),
                         "a project that names its own door gets no second file")


class TestProjectAdd(ProjectCase):
    """The real command, in a temp workspace with real git."""

    def test_a_local_project_has_the_three_files_with_no_further_step(self):
        project_id, path = self.add_project("Atlas", "--desc", "A site")
        self.assertEqual(path, os.path.join(self.workspace, "atlas"))
        for name in FILES:
            self.assertTrue(os.path.isfile(os.path.join(path, STATE, name)), name)
        self.assertIn("# Project skill: Atlas", self.read(os.path.join(path, STATE, "_project_skill.md")))
        self.assertEqual(self.sql("SELECT type FROM projects WHERE id=?", (project_id,))[0]["type"], "local")

    def test_the_index_is_named_after_the_folder_not_the_display_name(self):
        _, path = self.add_project("Atlas Site 2027", "--dir", "atlas27")
        self.assertTrue(os.path.isfile(os.path.join(path, STATE, "shape_atlas27.md")))
        self.assertIn("# Shape: Atlas Site 2027", self.read(os.path.join(path, STATE, "shape_atlas27.md")))

    def test_git_init_commits_the_three_files_with_the_first_commit(self):
        _, path = self.add_project("Atlas", "--git-init")
        log = subprocess.run(["git", "-C", path, "log", "--format=%s", "--name-only"],
                             capture_output=True, text=True, check=True).stdout
        self.assertIn("Initial commit: Atlas", log)
        for name in FILES:
            self.assertIn(STATE + name, log)
        status = subprocess.run(["git", "-C", path, "status", "--porcelain"],
                                capture_output=True, text=True, check=True).stdout
        self.assertEqual(status.strip(), "", "nothing is left uncommitted")

    def test_a_cloned_remote_gets_nothing_written(self):
        origin = os.path.join(self._tmp.name, "origin")
        os.makedirs(origin)
        for cmd in (["init", "-b", "main"], ["commit", "--allow-empty", "-m", "first"]):
            subprocess.run(["git", "-C", origin, *cmd], check=True, capture_output=True)
        _, path = self.add_project("Theirs", "--remote", origin)
        self.assertTrue(os.path.isdir(os.path.join(path, ".git")))
        self.assertFalse(os.path.exists(os.path.join(path, "docs")))

    def test_the_caller_is_the_owner(self):
        project_id, path = self.add_project("Atlas")
        rows = self.sql("SELECT member_id, roles, workspace_path FROM project_members WHERE project_id=?",
                        (project_id,))
        self.assertEqual([tuple(r) for r in rows], [("coa", "owner", path)])


class TestProjectScaffoldCommand(ProjectCase):
    """How a cloned remote and a project older than the documents get them."""

    def test_an_older_project_gets_what_is_missing(self):
        project_id, path = self.bare_project()
        out = self.answer(["project", "scaffold", project_id], caller="coa")
        self.assertTrue(out["success"], out)
        self.assertEqual(out["written"], [STATE + "_project.yml", STATE + "shape_old-one.md",
                                          STATE + "_project_skill.md"])
        self.assertEqual((out["lead"], out["folder"], out["kept"], out["failed"]), ("coa", path, [], []))
        self.assertIn("Nothing was committed", out["note"])
        self.assertIn("ask the Primary User before the first commit", out["note"])
        self.assertIn("# Shape: Old one", self.read(os.path.join(path, STATE, "shape_old-one.md")))

    def test_a_second_run_changes_nothing(self):
        project_id, path = self.bare_project()
        self.answer(["project", "scaffold", project_id])
        self.put(os.path.join(path, STATE, "_project_skill.md"), "filled in\n")
        out = self.answer(["project", "scaffold", project_id])
        self.assertEqual((out["written"], len(out["kept"])), ([], 3))
        self.assertEqual(self.read(os.path.join(path, STATE, "_project_skill.md")), "filled in\n")

    def test_an_old_config_with_an_empty_index_key_is_kept_and_the_index_gets_the_default_name(self):
        project_id, path = self.bare_project()
        old = ("doc_home: docs/production/state/\narchive_home: docs/production/state/__archive/\n"
               "shape_file:          # optional; a shape_<solution>.md map, leave empty if none\n")
        self.put(os.path.join(path, STATE, "_project.yml"), old)
        out = self.answer(["project", "scaffold", project_id])
        self.assertEqual(out["kept"], [STATE + "_project.yml"])
        self.assertEqual(out["written"], [STATE + "shape_old-one.md", STATE + "_project_skill.md"])
        self.assertEqual(self.read(os.path.join(path, STATE, "_project.yml")), old)

    def test_it_writes_into_the_leads_copy_and_commits_nothing(self):
        project_id, coa_path = self.bare_project("Shared repo", "shared")
        clone = os.path.join(self.homes["iris"], "workspace", "shared")
        os.makedirs(clone)
        subprocess.run(["git", "-C", clone, "init", "-b", "main"], check=True, capture_output=True)
        self.sql("UPDATE project_members SET roles='contributor' WHERE project_id=?", (project_id,))
        self.member(project_id, "iris", clone, "owner")
        out = self.answer(["project", "scaffold", project_id], caller="iris")
        self.assertEqual((out["lead"], out["folder"]), ("iris", clone))
        self.assertTrue(os.path.isfile(os.path.join(clone, STATE, "_project_skill.md")))
        self.assertFalse(os.path.exists(os.path.join(coa_path, "docs")))
        staged = subprocess.run(["git", "-C", clone, "status", "--porcelain"],
                                capture_output=True, text=True, check=True).stdout
        self.assertIn("?? docs/", staged)

    def test_a_member_who_does_not_lead_is_refused(self):
        project_id, path = self.bare_project()
        self.member(project_id, "iris")
        out = self.answer(["project", "scaffold", project_id], caller="iris")
        self.assertFalse(out["success"])
        self.assertIn("Only the lead of project 'Old one' (coa), COA or the Primary User", out["error"])
        self.assertFalse(os.path.exists(os.path.join(path, "docs")))

    def test_the_general_project_gets_no_documents(self):
        project_id, path = self.bare_project("General", "General")
        result = self.invoke(["project", "scaffold", project_id])
        self.assertEqual(result.exit_code, 1)
        self.assertIn("It has no documents", result.stdout)
        self.assertFalse(os.path.exists(os.path.join(path, "docs")))

    def test_a_project_whose_folder_is_gone_reports_each_file_as_failed(self):
        project_id, path = self.bare_project()
        os.rmdir(path)
        result = self.invoke(["project", "scaffold", project_id])
        self.assertEqual(result.exit_code, 1)
        self.assertIn('"success": false', result.stdout)
        self.assertFalse(os.path.exists(path))


class TestTheModuleShipsWhereAgictlRuns(unittest.TestCase):
    def test_project_docs_is_on_the_shared_module_list(self):
        """agictl imports it at the top, also on an install that has only the model commands."""
        core = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with open(os.path.join(os.path.dirname(core), "setup.sh"), encoding="utf-8") as handle:
            setup = handle.read()
        start = setup.index("_VERSA_LIB_SHARED_PY=(")
        self.assertIn("project_docs.py", setup[start:setup.index(")", start)].split())


if __name__ == "__main__":
    unittest.main()
