"""A subagent that joins after a skill was shared receives it
(state_skill_load_paths.md §1.1, "A subagent that joins later").

Run:  python -m unittest harness.tests.test_skill_share_catch_up   (from core-infra)
"""

from __future__ import annotations

# This module needs click. An interpreter without it skips the whole module with that
# reason instead of failing to load; the agictl interpreter has it and runs it.
import importlib.util as _importlib_util
import unittest as _unittest

if _importlib_util.find_spec("click") is None:
    raise _unittest.SkipTest("click is not installed in this interpreter; "
                             "the agictl interpreter runs this module")

import os
import sys
import tempfile
import unittest
from unittest.mock import patch

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)
sys.path.insert(0, os.path.join(CORE_INFRA, "agictl"))

import agictl.cli as agictl_cli  # noqa: E402


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.coa = os.path.join(self.tmp.name, "coa-env", ".agent", "skills")
        os.makedirs(self.coa)
        item = patch.object(agictl_cli, "_subagent_skills_dir",
                            lambda os_user: os.path.join(self.tmp.name, os_user, ".agent", "skills"))
        item.start()
        self.addCleanup(item.stop)

    def write(self, folder, name, text):
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, name)
        with open(path, "w", encoding="utf-8") as out:
            out.write(text)
        return path

    def read(self, os_user, *parts):
        with open(os.path.join(self.tmp.name, os_user, ".agent", "skills", *parts), encoding="utf-8") as handle:
            return handle.read()


class TestCatchUp(Case):
    def test_a_new_subagent_gets_every_shared_skill_with_its_parts(self):
        self.write(self.coa, "invoice_copies.md", "# A contact asks for a copy of an invoice\n")
        self.write(os.path.join(self.coa, "invoice_copies"), "template.txt", "Dear {name}\n")
        self.write(self.coa, "price_list.md", "# Answer a question about prices\n")
        copied = agictl_cli._copy_missing_shares(self.coa, ["invoice_copies", "price_list"], "agi-jo")
        self.assertEqual(copied, ["invoice_copies", "price_list"])
        self.assertEqual(self.read("agi-jo", "invoice_copies.md"), "# A contact asks for a copy of an invoice\n")
        self.assertEqual(self.read("agi-jo", "invoice_copies", "template.txt"), "Dear {name}\n")
        self.assertEqual(self.read("agi-jo", "price_list.md"), "# Answer a question about prices\n")
        mode = os.stat(os.path.join(self.tmp.name, "agi-jo", ".agent", "skills", "invoice_copies.md")).st_mode
        self.assertEqual(mode & 0o777, 0o664)

    def test_a_copy_the_subagent_has_is_left_as_it_is(self):
        # COA may be half-way through an edit: a new text goes out when the status is set, not here.
        self.write(self.coa, "invoice_copies.md", "# Half edited\n")
        theirs = os.path.join(self.tmp.name, "agi-jo", ".agent", "skills")
        self.write(theirs, "invoice_copies.md", "# The text that was shared\n")
        self.assertEqual(agictl_cli._copy_missing_shares(self.coa, ["invoice_copies"], "agi-jo"), [])
        self.assertEqual(self.read("agi-jo", "invoice_copies.md"), "# The text that was shared\n")

    def test_a_share_with_no_file_on_coa_and_an_unknown_coa_folder_copy_nothing(self):
        self.assertEqual(agictl_cli._copy_missing_shares(self.coa, ["gone"], "agi-jo"), [])
        self.assertEqual(agictl_cli._copy_missing_shares(None, ["invoice_copies"], "agi-jo"), [])
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "agi-jo")))

    def test_one_skill_that_cannot_be_copied_does_not_stop_the_others(self):
        self.write(self.coa, "a_first.md", "# first\n")
        self.write(self.coa, "b_second.md", "# second\n")
        real = agictl_cli._copy_shared_skill

        def failing(path, os_user):
            if path.endswith("a_first.md"):
                raise OSError("disk")
            return real(path, os_user)
        with patch.object(agictl_cli, "_copy_shared_skill", failing):
            self.assertEqual(agictl_cli._copy_missing_shares(self.coa, ["a_first", "b_second"], "agi-jo"), ["b_second"])


class TestShareSkillUsesTheSameCopy(Case):
    def test_share_replaces_the_copy_and_its_parts(self):
        source = self.write(self.coa, "invoice_copies.md", "# New text\n")
        self.write(os.path.join(self.coa, "invoice_copies"), "template.txt", "new\n")
        theirs = os.path.join(self.tmp.name, "agi-jo", ".agent", "skills")
        self.write(theirs, "invoice_copies.md", "# Old text\n")
        self.write(os.path.join(theirs, "invoice_copies"), "old.txt", "old\n")
        self.assertTrue(agictl_cli._copy_shared_skill(source, "agi-jo"))
        self.assertEqual(self.read("agi-jo", "invoice_copies.md"), "# New text\n")
        self.assertEqual(self.read("agi-jo", "invoice_copies", "template.txt"), "new\n")
        self.assertFalse(os.path.exists(os.path.join(theirs, "invoice_copies", "old.txt")))

    def test_a_skill_without_parts(self):
        source = self.write(self.coa, "price_list.md", "# Prices\n")
        self.assertFalse(agictl_cli._copy_shared_skill(source, "agi-jo"))


class TestWiring(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(CORE_INFRA, "agictl", "cli.py"), encoding="utf-8") as handle:
            self.source = handle.read()

    def test_the_mirror_ends_with_the_catch_up_before_modes_are_set(self):
        mirror = self.source[self.source.index("def _rsync_skills_to_agent("):
                             self.source.index('@agent.command("deploy-skills"')]
        catch_up = mirror.index("_copy_missing_shares(coa_skills_dir, keep_share_names, os_user)")
        self.assertLess(mirror.index('result = subprocess.run(rsync_cmd'), catch_up)
        # After it, the pass that sets every file's owner and mode covers the new copies too.
        self.assertLess(catch_up, mirror.index("# Post-rsync: lock shipped only"))

    def test_approval_and_deploy_skills_both_run_the_mirror(self):
        self.assertGreaterEqual(self.source.count("_rsync_skills_to_agent(name, os_user)"), 3)   # def + two callers

    def test_share_skill_copies_through_the_one_routine(self):
        share = self.source[self.source.index("def agent_share_skill("):self.source.index('@agent.command("set-duties"')]
        self.assertIn("_copy_shared_skill(skill_path, ag_os_user)", share)
        self.assertNotIn("shutil.copy", share)


if __name__ == "__main__":
    unittest.main()
