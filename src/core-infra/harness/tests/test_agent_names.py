"""What an agent may be named, and what a new agent may find already there
(state_agent_folders.md D6, PERM-C4, PERM-C5, PERM-C7).

From 3.13.0 a further agent's files are in the agents/ folders, apart from the system's, so a
name can no longer be one of the system's own folders or key files: the refused-name list of
3.11.0 is gone. `agents` is refused (it is the name of those folders), and so is the name of a
system account. A new agent must start with nothing: `agent add` and `agent approve` refuse when
its account, home, data folder, key file, config or poise is already there, and `agent
confirm-remove` deletes all of them.

Run:  cd core-infra
      /opt/versa-agi/venv/bin/python3 -m unittest harness.tests.test_agent_names
"""

import os
import re
import sys
import unittest

_CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_SRC = os.path.dirname(_CORE_INFRA)
sys.path.insert(0, _CORE_INFRA)

try:
    import click  # noqa: F401
    HAVE_CLICK = True
except ImportError:
    HAVE_CLICK = False

@unittest.skipUnless(HAVE_CLICK, "click is not installed in this interpreter; the agictl interpreter runs this")
class TestAgentNames(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, os.path.join(_CORE_INFRA, "agictl"))
        import agictl.cli as cli
        self.cli = cli

    def test_the_refused_name_list_is_gone(self):
        self.assertFalse(hasattr(self.cli, "RESERVED_AGENT_NAMES"))
        with open(os.path.join(_CORE_INFRA, "agictl", "cli.py"), encoding="utf-8") as handle:
            self.assertNotIn("RESERVED_AGENT_NAMES", handle.read())

    def test_the_names_that_are_refused_and_why(self):
        problem = self.cli.agent_name_problem
        self.assertIn("folders that hold every agent's files", problem("agents"))
        for name in ("", "-x", "_x", "a/b", "..", "a.b", "a b", "Café"):
            self.assertIn("Invalid agent name", problem(name), name)
        self.assertIn("too long", problem("a" * 29))
        # Names the system uses for its own folders and key files are an agent's to have now.
        for name in ("clerk", "web-dev", "knowledge-clerk", "agent_2", "a" * 28,
                     "knowledge", "archive", "search-cache", "cache", "utility-runs", "balance_keys",
                     "provider_keys", "paths", "server", "task_protocol"):
            self.assertEqual(problem(name), "", name)

    def test_a_system_accounts_name_is_refused_when_it_is_not_the_default(self):
        from unittest import mock
        problem = self.cli.agent_name_problem
        with mock.patch.object(self.cli.system_accounts, "coa_user", return_value="chief"), \
                mock.patch.object(self.cli.system_accounts, "watchdog_user", return_value="guard"):
            self.assertIn("system's own accounts", problem("chief"))
            self.assertIn("system's own accounts", problem("guard"))
            self.assertEqual(problem("clerk"), "")
        # With the default names, `coa` and `watchdog` are in the registry and are answered there.
        self.assertEqual(problem("coa"), "")
        self.assertEqual(problem("watchdog"), "")

    def test_agent_add_refuses_before_it_opens_the_database(self):
        from unittest import mock
        from click.testing import CliRunner
        with mock.patch.object(self.cli.db_connect, "connect_compat",
                               side_effect=AssertionError("agents.db was opened")) as opened:
            res = CliRunner().invoke(self.cli.cli, ["agent", "add", "Agents"])
        self.assertEqual(res.exit_code, 1, res.output)
        self.assertIn("folders that hold every agent's files", res.output)
        opened.assert_not_called()


@unittest.skipUnless(HAVE_CLICK, "click is not installed in this interpreter; the agictl interpreter runs this")
class TestNothingOfAnyoneElses(unittest.TestCase):
    """PERM-C4 and PERM-C5, in a copy of the two roots."""

    def setUp(self):
        import grp
        import shutil
        import tempfile
        from unittest import mock
        sys.path.insert(0, os.path.join(_CORE_INFRA, "agictl"))
        import agictl.cli as cli
        self.cli = cli
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.state = os.path.join(self.tmp, "var")
        self.etc = os.path.join(self.tmp, "etc")
        os.makedirs(os.path.join(self.state, "agents"))
        os.makedirs(os.path.join(self.etc, "agents"))
        os.makedirs(os.path.join(self.etc, "poise", "agents"))
        patcher = mock.patch.dict(os.environ, {"VERSA_STATE_DIR": self.state, "VERSA_ETC_DIR": self.etc})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.my_group = grp.getgrgid(os.getgid()).gr_name
        self.mock = mock

    def _write(self, *parts):
        path = os.path.join(*parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("x")
        return path

    def test_nothing_there_is_no_clash(self):
        self.assertEqual(self.cli.agent_clashes("clerk", "agi-no-such-account"), [])

    def test_each_thing_already_there_is_a_clash(self):
        cases = {
            "data folder": os.path.join(self.state, "agents", "clerk"),
            "key file": os.path.join(self.etc, "agents", "clerk.env"),
            "config": os.path.join(self.etc, "agents", "clerk_config.json"),
            "poise": os.path.join(self.etc, "poise", "agents", "clerk.md"),
        }
        for what, path in cases.items():
            if what == "data folder":
                os.makedirs(path)
            else:
                self._write(path)
            self.assertEqual(self.cli.agent_clashes("clerk", "agi-no-such-account"), [path], what)
            if os.path.isdir(path):
                os.rmdir(path)
            else:
                os.remove(path)

    def test_an_account_already_there_is_a_clash(self):
        with self.mock.patch.object(self.cli, "_account_exists", return_value=True):
            self.assertEqual(self.cli.agent_clashes("clerk", "agi-no-such-account"),
                             ["the account agi-no-such-account"])

    def test_a_link_where_the_data_folder_would_be_is_a_clash(self):
        link = os.path.join(self.state, "agents", "clerk")
        os.symlink("/nonexistent", link)
        self.assertEqual(self.cli.agent_clashes("clerk", "agi-no-such-account"), [link])
        self.assertEqual(self.cli.agent_clashes("clerk", self.my_group, own=True), [link])

    def test_the_same_agents_own_things_are_not_a_clash_when_it_is_approved_again(self):
        folder = os.path.join(self.state, "agents", "clerk")
        os.makedirs(folder)
        self._write(self.etc, "agents", "clerk.env")
        with self.mock.patch.object(self.cli, "_account_exists", return_value=True):
            # Its group is the agent's account (here: this user's own group).
            self.assertEqual(self.cli.agent_clashes("clerk", self.my_group, own=True), [])
            # Another account's folder stays a clash even then.
            self.assertEqual(self.cli.agent_clashes("clerk", "agi-someone-else", own=True), [folder])

    def test_agent_add_refuses_and_writes_no_row(self):
        import sqlite3
        from click.testing import CliRunner
        db = os.path.join(self.tmp, "agents.db")
        conn = sqlite3.connect(db)
        conn.execute("CREATE TABLE agents (name TEXT, inactive INTEGER, protected INTEGER, status TEXT)")
        conn.commit()
        conn.close()
        leftover = self._write(self.etc, "agents", "clerk.env")
        with self.mock.patch.object(self.cli, "agents_db", db):
            res = CliRunner().invoke(self.cli.cli, ["agent", "add", "clerk"])
        self.assertEqual(res.exit_code, 1, res.output)
        self.assertIn("cannot be added", res.output)
        self.assertIn(leftover, res.output)
        conn = sqlite3.connect(db)
        self.assertEqual(conn.execute("SELECT count(*) FROM agents").fetchone()[0], 0)
        conn.close()

    def test_approve_checks_before_it_makes_the_account(self):
        with open(os.path.join(_CORE_INFRA, "agictl", "cli.py"), encoding="utf-8") as handle:
            source = handle.read()
        approve = source[source.index("def agent_approve(name, force):"):]
        approve = approve[:approve.index("\n@agent.command(")]
        self.assertLess(approve.index("clashes = agent_clashes(name, os_user, own=force)"),
                        approve.index('"useradd"'))
        self.assertLess(approve.index("clashes = agent_clashes(name, os_user, own=force)"),
                        approve.index("os.makedirs("))

    # ── remove (PERM-C5) ──
    def test_remove_deletes_the_four_things(self):
        folder = os.path.join(self.state, "agents", "clerk")
        self._write(folder, "cycles", "checkpoints.db")
        env = self._write(self.etc, "agents", "clerk.env")
        config = self._write(self.etc, "agents", "clerk_config.json")
        poise = self._write(self.etc, "poise", "agents", "clerk.md")
        other = self._write(self.etc, "agents", "clerk-two.env")
        removed, left = self.cli.remove_agent_files("clerk", self.my_group)
        self.assertEqual(sorted(removed), sorted([folder, env, config, poise]))
        self.assertEqual(left, [])
        for path in (folder, env, config, poise):
            self.assertFalse(os.path.lexists(path), path)
        self.assertTrue(os.path.exists(other))

    def test_remove_leaves_a_folder_of_another_group(self):
        folder = os.path.join(self.state, "agents", "clerk")
        self._write(folder, "duties.md")
        removed, left = self.cli.remove_agent_files("clerk", "agi-clerk")
        self.assertEqual(removed, [])
        self.assertEqual(len(left), 1)
        self.assertIn("not agi-clerk", left[0])
        self.assertTrue(os.path.exists(os.path.join(folder, "duties.md")))

    def test_remove_never_follows_a_link(self):
        outside = os.path.join(self.tmp, "outside")
        self._write(outside, "keep.txt")
        os.symlink(outside, os.path.join(self.state, "agents", "clerk"))
        target = self._write(self.tmp, "system.env")
        os.symlink(target, os.path.join(self.etc, "agents", "clerk.env"))
        removed, left = self.cli.remove_agent_files("clerk", self.my_group)
        self.assertEqual(removed, [])
        self.assertEqual(len(left), 2)
        self.assertTrue(os.path.exists(os.path.join(outside, "keep.txt")))
        self.assertTrue(os.path.exists(target))

    def test_remove_never_touches_coa_or_a_name_that_is_not_one(self):
        coa_env = self._write(self.etc, "coa.env")
        self._write(self.state, "coa", "tasks.db")
        for name in ("coa", "../coa", "", "a/b"):
            self.assertEqual(self.cli.remove_agent_files(name, self.my_group), ([], []), name)
        self.assertTrue(os.path.exists(coa_env))
        self.assertTrue(os.path.exists(os.path.join(self.state, "coa", "tasks.db")))

    def test_confirm_remove_uses_it_and_says_what_was_left(self):
        with open(os.path.join(_CORE_INFRA, "agictl", "cli.py"), encoding="utf-8") as handle:
            source = handle.read()
        remove = source[source.index("def agent_confirm_remove(name):"):]
        remove = remove[:remove.index("\n@agent.command(")]
        self.assertIn("files_removed, files_left = remove_agent_files(name, os_user)", remove)
        self.assertIn('result["files_left"] = files_left', remove)
        self.assertNotIn("shutil.rmtree(agent_data_dir", remove)


if __name__ == "__main__":
    unittest.main()
