"""A shipped skill that left the product is taken off an updated machine.

Deploy never deletes, so a removed skill file would stay loadable. The names are in
`config/retired_skills.txt`, read by `setup.sh` (the deployed tree and COA's skills
folder, on every run) and by `scripts/sync_skills.py`. In COA's folder the registry
decides: a skill COA wrote under a retired name stays. The owner decides only when
the registry cannot be read, because setup's deploy of the COA environment used to
re-own the whole folder to COA (SLP-10).

Run:  python -m unittest harness.tests.test_retired_skills   (from core-infra)
"""

import importlib.util
import os
import re
import sqlite3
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


def _registry(path, rows):
    """An agents.db with the skills table and these (name, origin) rows."""
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE skills (name TEXT NOT NULL UNIQUE, origin TEXT NOT NULL DEFAULT 'shipped')")
    conn.executemany("INSERT INTO skills (name, origin) VALUES (?, ?)", rows)
    conn.commit()
    conn.close()


def _bash_function(text, name):
    start = text.index(f"{name}() {{")
    return text[start:text.index("\n}\n", start) + 3]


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

    def _run(self, watchdog_user, registry=()):
        """registry: (name, origin) rows of an agents.db, or None for no agents.db."""
        with tempfile.TemporaryDirectory() as tmp:
            source, deployed, coa = (os.path.join(tmp, n) for n in ("src", "deployed", "coa"))
            agents_db = os.path.join(tmp, "agents.db")
            if registry is not None:
                _registry(agents_db, registry)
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
                      f'SKILLS_DEST="{coa}"; WATCHDOG_USER="{watchdog_user}"; AGENTS_DB="{agents_db}"\n'
                      + self.deployed_part + "\n" + self.coa_part + "\n")
            done = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertTrue(os.path.exists(os.path.join(tmp, "outside.md")))
            self.assertEqual(os.path.exists(agents_db), registry is not None)   # never made
            return sorted(os.listdir(os.path.join(deployed, "skills"))), sorted(os.listdir(coa))

    def test_the_deployed_tree_and_coas_folder_lose_them(self):
        import getpass
        deployed, coa = self._run(getpass.getuser())               # the copies are "setup's own"
        self.assertEqual(deployed, ["git_operations.md", "task_scheduling.md"])
        self.assertEqual(coa, ["git_operations.md", "my_own_skill.md"])

    def test_copies_owned_by_coa_go_too(self):
        """SLP-10: the COA environment deploy had re-owned setup's copies to COA."""
        deployed, coa = self._run("someone-else", registry=[("email_admin", "shipped")])
        self.assertEqual(deployed, ["git_operations.md", "task_scheduling.md"])
        self.assertEqual(coa, ["git_operations.md", "my_own_skill.md"])

    def test_a_skill_coa_wrote_under_a_retired_name_stays(self):
        deployed, coa = self._run("someone-else", registry=[("email_admin", "coa")])
        self.assertEqual(deployed, ["git_operations.md", "task_scheduling.md"])
        self.assertEqual(coa, ["email_admin", "email_admin.md", "git_operations.md", "my_own_skill.md"])

    def test_without_a_registry_the_owner_decides(self):
        import getpass
        _, coa = self._run(getpass.getuser(), registry=None)
        self.assertEqual(coa, ["git_operations.md", "my_own_skill.md"])
        _, coa = self._run("someone-else", registry=None)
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


class TestSyncSkillsRemovesThem(unittest.TestCase):
    """The same rule in scripts/sync_skills.py, which an update runs after setup's copy."""

    def _run(self, watchdog_user, registry=()):
        module = _sync_skills()
        with tempfile.TemporaryDirectory() as tmp:
            core_infra, coa = os.path.join(tmp, "core-infra"), os.path.join(tmp, "coa")
            agents_db = os.path.join(tmp, "agents.db")
            if registry is not None:
                _registry(agents_db, registry)
            os.makedirs(os.path.join(core_infra, "config"))
            os.makedirs(os.path.join(coa, "email_admin"))
            os.makedirs(os.path.join(coa, "remote_sentinel"))
            with open(os.path.join(core_infra, "config", "retired_skills.txt"), "w", encoding="utf-8") as out:
                out.write("email_admin\nremote_sentinel\ngit_operations\nwork_initiation\n")
            for name in ("email_admin.md", "work_initiation.md", "git_operations.md", "my_own_skill.md"):
                with open(os.path.join(coa, name), "w", encoding="utf-8") as out:
                    out.write("x")
            removed = module.remove_retired_coa_copies(coa, core_infra, {"git_operations.md"}, set(),
                                                       agents_db, watchdog_user)
            self.assertEqual(os.path.exists(agents_db), registry is not None)
            return sorted(removed), sorted(os.listdir(coa))

    def test_copies_owned_by_coa_go(self):
        removed, coa = self._run("someone-else")
        self.assertEqual(removed, ["email_admin", "remote_sentinel", "work_initiation"])
        self.assertEqual(coa, ["git_operations.md", "my_own_skill.md"])

    def test_a_skill_coa_wrote_stays(self):
        removed, coa = self._run("someone-else", registry=[("email_admin", "coa"), ("work_initiation", "shipped")])
        self.assertEqual(removed, ["remote_sentinel", "work_initiation"])
        self.assertEqual(coa, ["email_admin", "email_admin.md", "git_operations.md", "my_own_skill.md"])

    def test_without_a_registry_the_owner_decides(self):
        import getpass
        self.assertEqual(self._run(getpass.getuser(), registry=None)[1], ["git_operations.md", "my_own_skill.md"])
        removed, coa = self._run("someone-else", registry=None)
        self.assertEqual(removed, ["remote_sentinel"])              # a folder whose file is gone
        self.assertEqual(coa, ["email_admin", "email_admin.md", "git_operations.md", "my_own_skill.md",
                               "work_initiation.md"])


class TestTheCoaDeployLeavesTheSkillsFolder(unittest.TestCase):
    """setup.sh's deploy_repo re-owns the COA environment, but not .agent/skills (SLP-10)."""

    def test_deploy_then_removal(self):
        setup = _read(SRC, "setup.sh")
        deploy_repo = _bash_function(setup, "deploy_repo")
        start = setup.index("retired_shipped_skills() {")
        retired = setup[start:setup.index("done < <(retired_shipped_skills)", start)
                        + len("done < <(retired_shipped_skills)")]
        start = setup.index("  # Retired shipped skills: the copy above never deletes")
        coa_part = setup[start:setup.index("done < <(retired_shipped_skills)", start)
                         + len("done < <(retired_shipped_skills)")]
        with tempfile.TemporaryDirectory() as tmp:
            fake_bin, source, dest, deployed = (os.path.join(tmp, n) for n in ("bin", "src", "dest", "deployed"))
            chown_log = os.path.join(tmp, "chown.log")
            os.makedirs(fake_bin)
            with open(os.path.join(fake_bin, "chown"), "w", encoding="utf-8") as out:
                out.write(f'#!/bin/sh\nfor a in "$@"; do echo "$a"; done >> "{chown_log}"\n')
            os.chmod(os.path.join(fake_bin, "chown"), 0o755)
            for folder in (os.path.join(source, ".agent", "skills"), os.path.join(source, ".agent", "utility"),
                           os.path.join(source, "workspace"), os.path.join(dest, ".agent", "skills"),
                           os.path.join(dest, "workspace"), os.path.join(deployed, "skills"),
                           os.path.join(tmp, "core", "config")):
                os.makedirs(folder, exist_ok=True)
            for path in (os.path.join(source, "README.md"), os.path.join(source, ".agent", "utility", "tool.sh"),
                         os.path.join(dest, ".agent", "skills", "communication.md"),
                         os.path.join(dest, ".agent", "skills", "git_operations.md"),
                         os.path.join(dest, "workspace", "notes.md")):
                with open(path, "w", encoding="utf-8") as out:
                    out.write("x")
            with open(os.path.join(tmp, "core", "config", "retired_skills.txt"), "w", encoding="utf-8") as out:
                out.write("communication\n")
            agents_db = os.path.join(tmp, "agents.db")
            _registry(agents_db, [])
            script = (f'set -euo pipefail\nexport PATH="{fake_bin}:$PATH"\nwarn() {{ :; }}\nok() {{ :; }}\n'
                      + deploy_repo + "\n"
                      + f'deploy_repo "{source}" "{dest}" coa "COA Environment"\n'
                      + f'SRC_CORE_INFRA="{os.path.join(tmp, "core")}"; DEPLOYED_CORE_INFRA="{deployed}"\n'
                      + f'SKILLS_DEST="{os.path.join(dest, ".agent", "skills")}"; WATCHDOG_USER="someone-else"\n'
                      + f'AGENTS_DB="{agents_db}"\n' + retired + "\n" + coa_part + "\n")
            done = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            with open(chown_log, encoding="utf-8") as handle:
                owned = handle.read().splitlines()
            self.assertIn(os.path.join(dest, ".agent", "utility", "tool.sh"), owned)
            self.assertFalse([p for p in owned if p.startswith(os.path.join(dest, ".agent", "skills"))], owned)
            self.assertFalse([p for p in owned if p.startswith(os.path.join(dest, "workspace"))], owned)
            self.assertEqual(sorted(os.listdir(os.path.join(dest, ".agent", "skills"))), ["git_operations.md"])


if __name__ == "__main__":
    unittest.main()
