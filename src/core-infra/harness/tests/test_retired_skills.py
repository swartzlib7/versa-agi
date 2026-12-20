"""A shipped skill that left the product is taken off an updated machine.

Deploy never deletes, so a removed skill file would stay loadable. The names are in
`config/retired_skills.txt`, read by `setup.sh` (the deployed tree and COA's skills
folder, on every run) and by `scripts/sync_skills.py`.

Run:  python -m unittest harness.tests.test_retired_skills   (from core-infra)
"""

import importlib.util
import os
import re
import subprocess
import sys
import tempfile
import unittest

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.dirname(CORE_INFRA)
sys.path.insert(0, CORE_INFRA)

LIST = os.path.join(CORE_INFRA, "config", "retired_skills.txt")
SKILLS = os.path.join(CORE_INFRA, "skills")

# Skills that left the product, by the release that took them out.
EXPECTED = {
    "feature_statefold", "local_media_krea2_turbo", "task_completion_acknowledgment",
    "work_initiation", "communication", "connection_request_approval", "agent_onboarding",
    "remote_sentinel", "local_media_flux1_dev", "local_media_ltx_2_5_distilled",
    "local_media_qwen_image_2512", "email_admin", "email_technical", "README",
}


def _read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as handle:
        return handle.read()


def _names():
    names = []
    for line in _read(LIST).splitlines():
        name = line.split("#", 1)[0].strip()
        if name:
            names.append(name)
    return names


def _sync_skills():
    spec = importlib.util.spec_from_file_location(
        "sync_skills_under_test", os.path.join(CORE_INFRA, "scripts", "sync_skills.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestTheList(unittest.TestCase):
    def test_every_name_is_plain_and_listed_once(self):
        names = _names()
        self.assertEqual(len(names), len(set(names)))
        for name in names:
            self.assertRegex(name, r"^[A-Za-z0-9_]+$")

    def test_it_holds_every_skill_that_left(self):
        self.assertEqual(EXPECTED - set(_names()), set())

    def test_no_retired_name_is_a_shipped_skill(self):
        for name in _names():
            self.assertFalse(os.path.exists(os.path.join(SKILLS, f"{name}.md")),
                             f"{name}.md is shipped again: take the name off the retired list")

    def test_no_retired_name_has_a_scope_line(self):
        scope = _read(CORE_INFRA, "config", "skills_scope.ini")
        for name in _names():
            self.assertIsNone(re.search(rf"(?m)^{re.escape(name)}\s*=", scope), name)

    def test_both_readers_read_this_file(self):
        self.assertEqual(_sync_skills().retired_shipped_skills(CORE_INFRA), _names())
        setup = _read(SRC, "setup.sh")
        self.assertIn('"${SRC_CORE_INFRA}/config/retired_skills.txt"', setup)
        self.assertNotIn("for _retired in ", setup, "a second list in setup.sh would fall behind the file")
        self.assertNotIn('"feature_statefold"', _read(CORE_INFRA, "scripts", "sync_skills.py"))


class TestSetupRemovesThem(unittest.TestCase):
    """Runs setup.sh's own lines against temp folders."""

    def setUp(self):
        self.setup = _read(SRC, "setup.sh")
        start = self.setup.index("retired_shipped_skills() {")
        self.deployed_part = self.setup[start:self.setup.index("done < <(retired_shipped_skills)", start)
                                        + len("done < <(retired_shipped_skills)")]
        start = self.setup.index("  # Retired shipped skills: the copy above never deletes")
        self.coa_part = self.setup[start:self.setup.index("done < <(retired_shipped_skills)", start)
                                   + len("done < <(retired_shipped_skills)")]

    def _run(self, watchdog_user):
        with tempfile.TemporaryDirectory() as tmp:
            source, deployed, coa = (os.path.join(tmp, n) for n in ("src", "deployed", "coa"))
            os.makedirs(os.path.join(source, "config"))
            os.makedirs(os.path.join(source, "skills"))
            os.makedirs(os.path.join(deployed, "skills", "email_admin"))
            os.makedirs(os.path.join(coa, "email_admin"))
            os.makedirs(os.path.join(coa, "remote_sentinel"))       # a folder whose file is gone
            with open(os.path.join(source, "config", "retired_skills.txt"), "w", encoding="utf-8") as out:
                out.write("# a comment\nemail_admin\nremote_sentinel  # with a note\n../outside\ngit_operations\n\nwork_initiation")
            for path in (os.path.join(source, "skills", "git_operations.md"),      # shipped again: kept
                         os.path.join(deployed, "skills", "git_operations.md"),
                         os.path.join(deployed, "skills", "email_admin.md"),
                         os.path.join(deployed, "skills", "work_initiation.md"),
                         os.path.join(deployed, "skills", "task_scheduling.md"),
                         os.path.join(coa, "email_admin.md"),
                         os.path.join(coa, "work_initiation.md"),
                         os.path.join(coa, "git_operations.md"),
                         os.path.join(coa, "my_own_skill.md"),
                         os.path.join(tmp, "outside.md")):
                with open(path, "w", encoding="utf-8") as out:
                    out.write("x")
            script = (f'set -euo pipefail\nSRC_CORE_INFRA="{source}"; DEPLOYED_CORE_INFRA="{deployed}"\n'
                      f'SKILLS_DEST="{coa}"; WATCHDOG_USER="{watchdog_user}"\n'
                      + self.deployed_part + "\n" + self.coa_part + "\n")
            done = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertTrue(os.path.exists(os.path.join(tmp, "outside.md")))
            return sorted(os.listdir(os.path.join(deployed, "skills"))), sorted(os.listdir(coa))

    def test_the_deployed_tree_and_coas_folder_lose_them(self):
        import getpass
        deployed, coa = self._run(getpass.getuser())               # the copies are "setup's own"
        self.assertEqual(deployed, ["git_operations.md", "task_scheduling.md"])
        self.assertEqual(coa, ["git_operations.md", "my_own_skill.md"])

    def test_a_skill_coa_wrote_under_a_retired_name_stays(self):
        deployed, coa = self._run("someone-else")                  # the files in COA's folder are not setup's
        self.assertEqual(deployed, ["git_operations.md", "task_scheduling.md"])
        self.assertEqual(coa, ["email_admin", "email_admin.md", "git_operations.md", "my_own_skill.md",
                               "work_initiation.md"])

    def test_it_runs_at_install_and_at_update(self):
        """Source check: neither removal sits inside a block that only a new install runs."""
        lines = self.setup.splitlines()
        install_only, opened = [], None
        for number, line in enumerate(lines):
            if line.startswith('if [ "${UPDATE_MODE}" = false ]'):
                opened = number
            elif line.startswith("fi") and "UPDATE_MODE=false guard" in line and opened is not None:
                install_only.append((opened, number))
                opened = None
        self.assertTrue(install_only)
        uses = [n for n, line in enumerate(lines) if "done < <(retired_shipped_skills)" in line]
        self.assertEqual(len(uses), 2)
        for use in uses:
            self.assertFalse(any(a < use < b for a, b in install_only), f"line {use + 1}")


if __name__ == "__main__":
    unittest.main()
