"""agictl changes files in folders that an agent or COA owns (3.13.1).

agictl runs as the system account. Two things went wrong without a word:

- a delete it had no right to make was ignored (`ignore_errors=True`) and the
  command still said the files were removed;
- `chown user:group` by an account that is not root changes nothing, so a new
  file kept the system account's primary group. That is `agi_agents` on some
  machines and the account's own on a normal install, where the agent could
  then not write the file.
"""

import getpass
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)

try:
    sys.path.insert(0, os.path.join(CORE_INFRA, "agictl"))
    import agictl.cli as cli  # noqa: E402
except ImportError:  # no click in this interpreter; run under /opt/versa-agi/venv
    cli = None


class _Done:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode, self.stdout, self.stderr = returncode, stdout, stderr


@unittest.skipIf(cli is None, "click not installed in this interpreter")
class TestRemoveOwned(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = self._tmp.name

    def _tree(self):
        path = os.path.join(self.root, "proj")
        os.makedirs(os.path.join(path, "sub"))
        with open(os.path.join(path, "sub", "f"), "w") as handle:
            handle.write("x")
        return path

    def test_what_it_can_delete_it_deletes_without_another_account(self):
        path = self._tree()
        with mock.patch.object(cli.subprocess, "run") as run:
            self.assertTrue(cli._remove_owned(path, "agi-clerk"))
        self.assertFalse(os.path.exists(path))
        run.assert_not_called()

    def test_a_file_and_a_link_are_deleted_and_the_link_target_is_kept(self):
        target = self._tree()
        link = os.path.join(self.root, "link")
        os.symlink(target, link)
        self.assertTrue(cli._remove_owned(link, "agi-clerk"))
        self.assertTrue(os.path.isdir(target))
        self.assertTrue(cli._remove_owned(os.path.join(target, "sub", "f"), "agi-clerk"))

    def test_nothing_there_counts_as_gone(self):
        self.assertTrue(cli._remove_owned(os.path.join(self.root, "none"), "agi-clerk"))
        self.assertTrue(cli._remove_owned("", "agi-clerk"))

    def test_what_it_cannot_delete_is_deleted_by_the_owning_account(self):
        path = self._tree()
        calls = []

        def run(cmd, **kwargs):
            calls.append(list(cmd))
            return _Done()

        with mock.patch.object(cli.shutil, "rmtree", side_effect=PermissionError(13, "denied")), \
                mock.patch.object(cli.os, "geteuid", return_value=1001), \
                mock.patch.object(cli.subprocess, "run", side_effect=run):
            gone = cli._remove_owned(path, "agi-clerk")
        self.assertEqual(calls, [["sudo", "-n", "-u", "agi-clerk", "rm", "-rf", "--", path]])
        self.assertFalse(gone, "still there: never reported as deleted")

    def test_the_owner_of_the_path_is_used_when_no_account_is_given(self):
        path = self._tree()
        calls = []
        with mock.patch.object(cli.shutil, "rmtree", side_effect=PermissionError(13, "denied")), \
                mock.patch.object(cli.os, "geteuid", return_value=1001), \
                mock.patch.object(cli, "_path_owner", return_value="agi-clerk"), \
                mock.patch.object(cli.subprocess, "run", side_effect=lambda cmd, **k: calls.append(list(cmd)) or _Done()):
            cli._remove_owned(path)
        self.assertEqual(calls[0][:4], ["sudo", "-n", "-u", "agi-clerk"])

    def test_it_never_runs_a_delete_as_root_or_as_the_system_account(self):
        path = self._tree()
        for owner in ("root", cli.system_accounts.watchdog_user()):
            with mock.patch.object(cli.shutil, "rmtree", side_effect=PermissionError(13, "denied")), \
                    mock.patch.object(cli.os, "geteuid", return_value=1001), \
                    mock.patch.object(cli, "_path_owner", return_value=owner), \
                    mock.patch.object(cli.subprocess, "run") as run:
                self.assertFalse(cli._remove_owned(path))
            run.assert_not_called()


@unittest.skipIf(cli is None, "click not installed in this interpreter")
class TestHandTo(unittest.TestCase):
    def _calls(self, euid, **kwargs):
        calls = []
        with mock.patch.object(cli.os, "geteuid", return_value=euid), \
                mock.patch.object(cli.subprocess, "run", side_effect=lambda cmd, **k: calls.append(list(cmd)) or _Done()):
            cli._hand_to("/x/skill.md", "agi-clerk", **kwargs)
        return calls

    def test_root_sets_owner_and_group(self):
        self.assertEqual(self._calls(0), [["chown", "agi-clerk:agi_agents", "/x/skill.md"]])
        self.assertEqual(self._calls(0, recursive=True), [["chown", "-R", "agi-clerk:agi_agents", "/x/skill.md"]])

    def test_the_system_account_sets_the_group_on_its_own(self):
        # chown user:group as a non-root account fails as a whole and leaves the group as it was.
        self.assertEqual(self._calls(1001), [["chgrp", "agi_agents", "/x/skill.md"]])
        self.assertEqual(self._calls(1001, recursive=True), [["chgrp", "-R", "agi_agents", "/x/skill.md"]])

    def test_the_group_really_changes_for_a_file_this_account_owns(self):
        import grp
        mine = [g for g in os.getgroups() if g != os.getegid()]
        if not mine or os.geteuid() == 0:
            self.skipTest("needs a second group and a non-root account")
        name = grp.getgrgid(mine[0]).gr_name
        with tempfile.NamedTemporaryFile() as handle:
            cli._hand_to(handle.name, getpass.getuser(), group=name)
            self.assertEqual(os.stat(handle.name).st_gid, mine[0])


@unittest.skipIf(cli is None, "click not installed in this interpreter")
class TestNoSilentDeletes(unittest.TestCase):
    """The commands that delete in an agent's or COA's folders go through `_remove_owned`."""

    def setUp(self):
        with open(os.path.join(CORE_INFRA, "agictl", "cli.py"), encoding="utf-8") as handle:
            self.source = handle.read()

    def _body(self, name):
        start = self.source.index(f"\ndef {name}(")
        end = re.compile(r"\n(?:def |@\w+\.command|@cli\.)").search(self.source, start + 5)
        return self.source[start:end.start() if end else len(self.source)]

    def test_each_of_them_uses_the_helper_and_ignores_no_error(self):
        for name in ("project_archive", "project_assign", "project_unassign",
                     "browser_disable", "skill_remove"):
            with self.subTest(command=name):
                body = self._body(name)
                self.assertIn("_remove_owned(", body)
                self.assertNotIn("ignore_errors=True", body)

    def test_git_setup_works_as_the_agents_own_account(self):
        body = self._body("project_git_setup")
        self.assertIn('["sudo", "-n", "-u", os_user, "-H"]', body)
        for direct in ('subprocess.run(["git"', "os.makedirs(ssh_dir", "os.chmod(", "open(ssh_config"):
            self.assertNotIn(direct, body)

    def test_a_new_agent_gets_its_last_prompt_file_from_root(self):
        # Lifeline cannot give the file the agent's group; without this the harness
        # of a new agent could not write its prompt until setup ran again.
        start = self.source.index('last_prompt_file = os.path.join(agent_data_dir, "last_prompt.txt")')
        block = self.source[start:start + 500]
        self.assertIn("owned_by_watchdog(os_user), last_prompt_file", block)
        self.assertIn('"chmod", "660", last_prompt_file', block)
        with open(os.path.join(CORE_INFRA, "lifeline.sh"), encoding="utf-8") as handle:
            lifeline = handle.read()
        self.assertIn('> "${_LAST_PROMPT}"', lifeline, "Lifeline writes over the file, which keeps its group")

    def test_new_skill_files_get_their_group_whoever_runs_the_command(self):
        for name in ("skill_new", "skill_override"):
            with self.subTest(command=name):
                body = self._body(name)
                self.assertIn("_hand_to(", body)
                self.assertNotIn('"chown"', body)


if __name__ == "__main__":
    unittest.main()
