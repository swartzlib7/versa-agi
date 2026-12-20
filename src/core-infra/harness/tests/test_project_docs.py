"""The rules for a project's own documents (project_docs.py).

Where the documents are, who keeps them, who may read the project skill, how
it is cut, and the two fixed programs that read and create a project's files
without ever leaving the project folder.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)

import project_docs as pd  # noqa: E402

TEMPLATES = os.path.join(CORE_INFRA, "skills", "production_statefold", "templates")


def template(name: str) -> str:
    with open(os.path.join(TEMPLATES, name), encoding="utf-8") as handle:
        return handle.read()


class TestWhereTheDocumentsAre(unittest.TestCase):
    def test_defaults_when_there_is_no_config(self):
        self.assertEqual(pd.doc_paths(None, "atlas"), {
            "doc_home": "docs/production/state/",
            "index": "docs/production/state/shape_atlas.md",
            "skill": "docs/production/state/_project_skill.md",
        })

    def test_an_older_config_without_the_new_keys_means_the_default_names(self):
        old = "doc_home: docs/production/state/\narchive_home: docs/production/state/__archive/\nshape_file:          # optional\n"
        paths = pd.doc_paths(pd.parse_config(old), "atlas")
        self.assertEqual(paths["index"], "docs/production/state/shape_atlas.md")
        self.assertEqual(paths["skill"], "docs/production/state/_project_skill.md")

    def test_another_document_home_moves_the_defaults_with_it(self):
        paths = pd.doc_paths(pd.parse_config("doc_home: design/state\n"), "atlas")
        self.assertEqual(paths["doc_home"], "design/state/")
        self.assertEqual(paths["index"], "design/state/shape_atlas.md")
        self.assertEqual(paths["skill"], "design/state/_project_skill.md")

    def test_the_key_may_name_a_file_the_project_already_has(self):
        config = pd.parse_config("project_skill: AGENTS.md   # the door this repository came with\n")
        self.assertEqual(pd.doc_paths(config, "atlas")["skill"], "AGENTS.md")

    def test_a_path_that_leaves_the_project_means_the_default(self):
        for bad in ("/etc/passwd", "../other/secret.md", "docs/../../x.md", "~/x.md", "a\\b.md"):
            config = {"project_skill": bad, "shape_file": bad, "doc_home": bad}
            self.assertEqual(pd.doc_paths(config, "atlas"), pd.doc_paths(None, "atlas"), bad)

    def test_the_config_is_read_line_by_line(self):
        config = pd.parse_config(
            "# comment\n\ndoc_home: 'docs/state/'\nshape_file: \"docs/state/shape_x.md\"  # index\n"
            "not a key line\nbad key!: x\nproject_skill:\n")
        self.assertEqual(config, {"doc_home": "docs/state/", "shape_file": "docs/state/shape_x.md",
                                  "project_skill": ""})

    def test_the_shipped_config_template_names_both_files(self):
        text = pd.fill(template(pd.TEMPLATE_CONFIG), "Atlas Site", "atlas-site")
        self.assertNotIn("{", text)
        self.assertEqual(pd.doc_paths(pd.parse_config(text), "atlas-site"), pd.doc_paths(None, "atlas-site"))
        self.assertEqual(pd.parse_config(text)["shape_file"], "docs/production/state/shape_atlas-site.md")

    def test_the_stub_in_the_code_equals_the_shipped_template(self):
        self.assertEqual(pd.CONFIG_STUB, template(pd.TEMPLATE_CONFIG))


class TestTheTemplates(unittest.TestCase):
    def test_no_token_is_left_after_filling(self):
        for name in (pd.TEMPLATE_CONFIG, pd.TEMPLATE_INDEX, pd.TEMPLATE_SKILL):
            text = pd.fill(template(name), "Atlas Site", "atlas-site")
            self.assertNotIn("{PROJECT", text, name)

    def test_the_index_is_an_index(self):
        text = pd.fill(template(pd.TEMPLATE_INDEX), "Atlas Site", "atlas-site")
        self.assertTrue(text.startswith("# Shape: Atlas Site\n"))
        for part in ("## State documents", "## Not built yet", "🟢 done", "🟡 in progress",
                     "🔴 not started", "🔵 needs the Primary User"):
            self.assertIn(part, text)
        for gone in ("Harvest", "extracted"):
            self.assertNotIn(gone, text)

    def test_the_project_skill_has_its_parts(self):
        text = pd.fill(template(pd.TEMPLATE_SKILL), "Atlas Site", "atlas-site")
        self.assertTrue(text.startswith("# Project skill: Atlas Site\n"))
        for part in ("## What this is, and who it is for", "## Build, run and test", "## Conventions",
                     "## Pitfalls", "## Always do", "## Release: who does it, and how",
                     "## Where the documents are", "## Who decides what, and who to ask",
                     "docs/production/state/shape_atlas-site.md"):
            self.assertIn(part, text)
        self.assertLess(len(text), pd.SKILL_LIMIT // 4, "an empty template must stay small: it is given as it is")

    def test_the_state_document_template_has_the_four_symbols_and_a_status_board(self):
        text = template("state_feature.md")
        for part in ("## Status board", "🟢 done", "🟡 in progress", "🔴 not started",
                     "🔵 needs the Primary User"):
            self.assertIn(part, text)
        for old in ("🔧", "✅", "⬜"):
            self.assertNotIn(old, text)

    def test_nothing_of_this_environment_is_in_a_template(self):
        for name in os.listdir(TEMPLATES):
            text = template(name)
            for word in ("versa-agi/design", "Cursor", "monorepo", "eng-admin"):
                self.assertNotIn(word, text, name)


class TestTheCut(unittest.TestCase):
    def test_a_file_within_the_limit_is_given_whole(self):
        text = "a" * pd.SKILL_LIMIT
        self.assertEqual(pd.cut(text, "/p/f.md"), (text, False))

    def test_a_longer_file_is_cut_and_says_so(self):
        given, was_cut = pd.cut("a" * (pd.SKILL_LIMIT + 1) + "TAIL", "/p/f.md")
        self.assertTrue(was_cut)
        self.assertTrue(given.startswith("a" * pd.SKILL_LIMIT))
        self.assertNotIn("TAIL", given)
        self.assertTrue(given.endswith("[Cut at 8,000 characters. The whole file: /p/f.md]\n"))

    def test_the_limit_is_8000_characters_and_two_pasted(self):
        self.assertEqual((pd.SKILL_LIMIT, pd.MAX_PASTED), (8000, 2))
        self.assertGreater(pd.READ_BYTES, pd.SKILL_LIMIT * 4, "8,000 characters can be 32,000 bytes")


class TestWhoLeadsAndWhoMayRead(unittest.TestCase):
    MEMBERS = [
        {"member_id": "iris", "roles": "developer,reviewer", "workspace_path": "/home/agi-iris/workspace/atlas"},
        {"member_id": "noor", "roles": "owner", "workspace_path": "/home/agi-noor/workspace/atlas"},
    ]

    def test_the_owner_member_leads_and_its_copy_counts(self):
        self.assertEqual(pd.lead_of("/coa/workspace/atlas", self.MEMBERS),
                         ("noor", "/home/agi-noor/workspace/atlas"))

    def test_without_an_owner_coa_leads(self):
        self.assertEqual(pd.lead_of("/coa/workspace/atlas", self.MEMBERS[:1]), ("coa", "/coa/workspace/atlas"))
        self.assertEqual(pd.lead_of("/coa/workspace/atlas", []), ("coa", "/coa/workspace/atlas"))

    def test_a_role_that_only_contains_the_word_is_not_the_owner(self):
        members = [{"member_id": "iris", "roles": "co-owner-helper", "workspace_path": "/x"}]
        self.assertEqual(pd.lead_of("/coa/p", members)[0], "coa")

    def test_members_coa_and_the_primary_user_may_read(self):
        self.assertTrue(pd.may_read("iris", False, self.MEMBERS))
        self.assertTrue(pd.may_read("coa", False, []))
        self.assertTrue(pd.may_read("", True, []))

    def test_nobody_else_may_and_a_name_is_matched_whole(self):
        self.assertFalse(pd.may_read("web", False, [{"member_id": "web-dev"}]))
        self.assertFalse(pd.may_read("otto", False, self.MEMBERS))
        self.assertFalse(pd.may_read("", False, self.MEMBERS))


class TestGeneral(unittest.TestCase):
    def test_only_the_reserved_project_has_no_documents(self):
        self.assertFalse(pd.has_documents("General"))
        for name in ("general", "General work", "AGi-Tools", "Atlas", ""):
            self.assertTrue(pd.has_documents(name), name)


class TestWording(unittest.TestCase):
    def test_the_checklist(self):
        self.assertEqual(
            pd.checklist("/p/_project_skill.md"),
            "Before you move on: did this task show a pitfall, a step or a convention worth keeping for "
            "the project? If so, and you lead the project, add it to the project skill "
            "(/p/_project_skill.md); if not, note it in the task journal for the lead. "
            "If you already did, ignore this.")

    def test_the_ide_list(self):
        self.assertEqual(pd.ide_list([]), "")
        text = pd.ide_list([
            {"project_id": 3, "project": "Atlas", "file": "/p/_project_skill.md", "exists": True},
            {"project_id": 5, "project": "Beta", "file": "/q/_project_skill.md", "exists": False},
        ])
        self.assertTrue(text.startswith("## Project skills\n"))
        self.assertIn("- Atlas (#3): `agictl project skill 3` (file: /p/_project_skill.md)", text)
        self.assertIn("- Beta (#5): no project skill yet. `agictl project scaffold 5` writes the missing documents.",
                      text)

    def test_the_ide_list_stops_at_its_limit(self):
        rows = [{"project_id": n, "project": f"P{n}", "file": "/f", "exists": True} for n in range(1, 14)]
        text = pd.ide_list(rows)
        self.assertEqual(text.count("agictl project skill "), pd.IDE_LIST_MAX)
        self.assertIn("- and 3 more: `agictl project list`", text)


class TestTheReaderAndTheWriter(unittest.TestCase):
    """The two fixed programs, run as this account in a temp folder."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = os.path.join(self._tmp.name, "atlas")
        self.outside = os.path.join(self._tmp.name, "private")
        os.makedirs(os.path.join(self.root, "docs"))
        os.makedirs(self.outside)
        with open(os.path.join(self.outside, "key"), "w", encoding="utf-8") as handle:
            handle.write("SECRET")

    def read(self, rel, limit=1000, root=None):
        done = subprocess.run(["python3", "-I", "-c", pd.READER, root or self.root, rel, str(limit)],
                              capture_output=True, check=False)
        return done.returncode, done.stdout.decode("utf-8")

    def write(self, rel, text="new\n", root=None):
        done = subprocess.run(["python3", "-I", "-c", pd.WRITER, root or self.root, rel],
                              input=text.encode("utf-8"), capture_output=True, check=False)
        return done.returncode

    def put(self, rel, text):
        with open(os.path.join(self.root, rel), "w", encoding="utf-8") as handle:
            handle.write(text)

    def test_a_file_in_the_project_is_read_up_to_the_limit(self):
        self.put("docs/skill.md", "é" * 10)
        self.assertEqual(self.read("docs/skill.md"), (pd.READ_OK, "é" * 10))
        self.assertEqual(self.read("docs/skill.md", limit=4), (pd.READ_OK, "éé"))

    def test_a_limit_of_zero_only_says_the_file_is_there(self):
        self.put("docs/skill.md", "text")
        self.assertEqual(self.read("docs/skill.md", limit=0), (pd.READ_OK, ""))
        self.assertEqual(self.read("docs/none.md", limit=0), (pd.MISSING, ""))

    def test_a_missing_file_or_folder(self):
        self.assertEqual(self.read("docs/none.md"), (pd.MISSING, ""))
        self.assertEqual(self.read("x.md", root=os.path.join(self._tmp.name, "no-project")), (pd.MISSING, ""))

    def test_a_link_out_of_the_project_is_refused_and_nothing_is_printed(self):
        os.symlink(os.path.join(self.outside, "key"), os.path.join(self.root, "docs", "skill.md"))
        self.assertEqual(self.read("docs/skill.md"), (pd.OUTSIDE, ""))

    def test_a_linked_folder_out_of_the_project_is_refused(self):
        os.symlink(self.outside, os.path.join(self.root, "state"))
        self.assertEqual(self.read("state/key"), (pd.OUTSIDE, ""))

    def test_dots_in_the_path_are_refused_by_the_same_check(self):
        self.assertEqual(self.read("../private/key"), (pd.OUTSIDE, ""))

    def test_a_folder_is_not_a_file(self):
        self.assertEqual(self.read("docs"), (pd.OUTSIDE, ""))

    def test_a_link_that_stays_inside_the_project_is_read(self):
        self.put("AGENTS.md", "door")
        os.symlink(os.path.join(self.root, "AGENTS.md"), os.path.join(self.root, "docs", "skill.md"))
        self.assertEqual(self.read("docs/skill.md"), (pd.READ_OK, "door"))

    def test_a_new_file_is_written_with_its_folders_and_the_group_may_write(self):
        self.assertEqual(self.write("docs/production/state/_project.yml", "doc_home: x\n"), pd.WRITTEN)
        path = os.path.join(self.root, "docs/production/state/_project.yml")
        with open(path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "doc_home: x\n")
        self.assertEqual(os.stat(path).st_mode & 0o777, 0o664)
        self.assertEqual(os.stat(os.path.dirname(path)).st_mode & 0o070, 0o070)

    def test_a_file_that_is_there_is_never_changed(self):
        self.put("docs/skill.md", "mine")
        self.assertEqual(self.write("docs/skill.md", "template"), pd.KEPT)
        self.assertEqual(self.read("docs/skill.md"), (pd.READ_OK, "mine"))

    def test_nothing_is_written_through_a_link(self):
        target = os.path.join(self.outside, "made-here")
        os.symlink(target, os.path.join(self.root, "docs", "skill.md"))
        self.assertNotEqual(self.write("docs/skill.md"), pd.WRITTEN)
        self.assertFalse(os.path.exists(target))

    def test_nothing_is_written_outside_the_project(self):
        os.symlink(self.outside, os.path.join(self.root, "state"))
        self.assertEqual(self.write("state/new.md"), pd.OUTSIDE)
        self.assertEqual(self.write("state/deeper/new.md"), pd.OUTSIDE)
        self.assertEqual(self.write("../private/new.md"), pd.OUTSIDE)
        self.assertEqual(sorted(os.listdir(self.outside)), ["key"])

    def test_no_project_folder_no_file(self):
        gone = os.path.join(self._tmp.name, "no-project")
        self.assertEqual(self.write("docs/x.md", root=gone), pd.MISSING)
        self.assertFalse(os.path.exists(gone))


if __name__ == "__main__":
    unittest.main()
