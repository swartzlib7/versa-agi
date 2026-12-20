"""One agent's script never runs as another agent (state_script_tasks.md §1.9).

Two rules: a Script Task is added or changed by its own agent, by COA or by
the Primary User; and a script is started only when its file belongs to the
task's agent, to COA or to root, and no other account can write it.

No test here starts `sudo` or touches an installed system (script_task_case.py).

Run:  python -m unittest harness.tests.test_script_owner   (from core-infra)
"""

from __future__ import annotations

import os
import pwd
import shlex
import sqlite3
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)

from harness.tests import script_task_case  # noqa: E402
from harness.tests.script_task_case import OWN, own_account, script_agent  # noqa: E402
from harness.tests.decision_case import cli  # noqa: E402
from harness.tests.test_script_agent import CommandCase  # noqa: E402
from agictl import run_notices  # noqa: E402
import script_runner  # noqa: E402

REAL_FILE_OWNERS = script_agent.file_owners
ME = pwd.getpwuid(os.getuid()).pw_name
ELSE = 424242       # the number of an account that owns no file here
ROOT = os.getuid() == 0


def _agents_db(folder):
    path = os.path.join(folder, "agents.db")
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE agents (name TEXT, os_user TEXT, workspace TEXT, inactive BOOLEAN DEFAULT 0)")
        conn.executemany("INSERT INTO agents VALUES (?, ?, ?, 0)", [
            ("coa", "lead", "/srv/lead/env"),
            ("watchdog", "keeper", ""),
            ("web", "agi-web", "/srv/agi-web"),
            ("web-dev", "agi-web-dev", "/srv/agi-web-dev"),
        ])
    return path


class AccountsCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.db = _agents_db(self._tmp.name)
        for patcher in (mock.patch.object(script_agent.system_accounts, "watchdog_user", return_value="keeper"),
                        mock.patch.object(script_agent.system_accounts, "coa_user", return_value="lead")):
            patcher.start()
            self.addCleanup(patcher.stop)


# ── who is asking ─────────────────────────────────────────────────────────────

class TestWhoIsAsking(AccountsCase):
    def who(self, account, **more):
        return script_agent.caller({"AGICTL_AGENT_USER": account, **more}, self.db)

    def test_no_calling_account_is_the_system_or_the_primary_user(self):
        self.assertEqual(script_agent.caller({}, self.db), ("system", ""))
        self.assertEqual(self.who(""), ("system", ""))
        self.assertEqual(self.who("keeper"), ("system", ""))

    def test_an_agent_is_found_by_its_account(self):
        self.assertEqual(self.who("agi-web"), ("agent", "web"))
        self.assertEqual(self.who("agi-web-dev"), ("agent", "web-dev"))
        # COA by its row, whatever its account is called.
        self.assertEqual(self.who("lead"), ("agent", "coa"))

    def test_a_name_the_caller_passes_is_not_asked(self):
        self.assertEqual(self.who("agi-web", VERSA_AGENT_NAME="coa"), ("agent", "web"))
        self.assertEqual(self.who("jo", VERSA_AGENT_NAME="coa"), ("other", "jo"))

    def test_an_account_that_is_no_agents(self):
        self.assertEqual(self.who("jo"), ("other", "jo"))


class TestWhoMayAddOrChange(unittest.TestCase):
    def ok(self, who, before, after):
        self.assertEqual(script_agent.manage_problem(who, before, after, 7), "", (who, before, after))

    def refused(self, who, before, after, *words):
        said = script_agent.manage_problem(who, before, after, 7)
        for word in words:
            self.assertIn(word, said, (who, before, after))

    def test_the_tasks_own_agent(self):
        self.ok(("agent", "iris"), None, "iris")
        self.ok(("agent", "iris"), "iris", "iris")
        self.ok(("agent", "iris"), "Iris ", "IRIS")

    def test_coa_manages_every_agents(self):
        for before, after in ((None, "iris"), (None, "coa"), ("iris", "iris"), ("iris", "otto"), ("otto", "coa")):
            self.ok(("agent", "coa"), before, after)

    def test_the_system_and_the_primary_user(self):
        for before, after in ((None, "iris"), ("iris", "otto"), ("coa", "coa")):
            self.ok(("system", ""), before, after)

    def test_a_subagent_for_coa_or_another_subagent(self):
        self.refused(("agent", "iris"), None, "coa", "add one for yourself only", "ask COA to add this one for 'coa'")
        self.refused(("agent", "iris"), None, "otto", "for 'otto'")
        self.refused(("agent", "iris"), "coa", "coa", "Script task #7 belongs to 'coa'", "Ask COA")
        self.refused(("agent", "iris"), "otto", "iris", "belongs to 'otto'")
        self.refused(("agent", "iris"), "", "iris", "belongs to ''")

    def test_an_agent_does_not_give_its_own_away(self):
        self.refused(("agent", "iris"), "iris", "coa", "You may not give your Script Task to 'coa'", "ask COA")
        self.refused(("agent", "iris"), "iris", "", "You may not give")

    def test_an_account_that_is_no_agents(self):
        for before, after in ((None, "coa"), ("coa", "coa"), (None, "jo")):
            self.refused(("other", "jo"), before, after, "The account jo is not an agent's", "with sudo")


# ── the commands ──────────────────────────────────────────────────────────────

class TasksCase(CommandCase):
    def setUp(self):
        super().setUp()
        self.script("check.sh", "exit 0")
        self.script("other.sh", "exit 0")

    def as_account(self, args, account, name=None):
        """A command by an account the temp instance has no agent for, or with a name it passes."""
        env = {key: value for key, value in os.environ.items()
               if key not in ("AGICTL_AGENT_USER", "VERSA_AGENT_NAME", "AGICTL_CONFIG")}
        env.update({"AGICTL_AGENTS_DB": self.agents_db, "AGICTL_AGENT_USER": account})
        if name:
            env["VERSA_AGENT_NAME"] = name
        from click.testing import CliRunner
        import json
        with (mock.patch.dict(os.environ, env, clear=True),
              mock.patch.object(cli, "get_agent_name", return_value=name or "coa")):
            return json.loads(CliRunner().invoke(cli.cli, [str(a) for a in args]).stdout)

    def row(self, task_id):
        return dict(self.tasks(
            "SELECT status, assigned_to, task_kind, script_path, script_parameters, script_interval_seconds, "
            "utility_stop_alert, description, due_date FROM tasks WHERE id=?", (task_id,))[0])

    def ordinary(self, assignee):
        out = self.answer(["task", "add", "Write the report", "--assignee", assignee, "--due-date", "now",
                           "--project", 1], caller="coa")
        self.assertTrue(out["success"], out)
        return out["task_id"]

    CHANGES = (
        ["--script-path", "other.sh"],
        ["--script-parameters", "--full"],
        ["--script-interval", 3600],
        ["--utility-stop-alert"],
        ["--no-utility-stop-alert"],
        ["--utility-start-alert"],
        ["--status", "blocked"],
        ["--due-date", "now"],
        ["--desc", "Changed"],
        ["--no-script-task"],
    )

    def change(self, task_id, options, caller):
        return self.answer(["task", "update", task_id, *options], caller=caller)


class TestCoaManagesTheTeamsScriptTasks(TasksCase):
    def test_coa_adds_one_for_a_subagent_and_it_runs_as_that_subagent(self):
        self.add("check.sh", assignee="iris", caller="coa")
        self.assertTrue(self.run_due()["runs"][0]["success"])
        self.assertEqual(self.ran_as, ["agi-iris"])

    def test_coa_changes_every_field_of_a_subagents_task(self):
        for options in self.CHANGES:
            task_id = self.add("check.sh", assignee="iris", caller="iris")
            self.assertTrue(self.change(task_id, options, "coa")["success"], options)
        row = self.row(self.add("check.sh", "--script-interval", 60, assignee="iris", caller="iris"))
        self.assertEqual((row["script_path"], row["script_interval_seconds"]), ("check.sh", 60))

    def test_coa_moves_one_from_one_agent_to_another(self):
        task_id = self.add("check.sh", assignee="iris", caller="iris")
        self.assertTrue(self.change(task_id, ["--assignee", "otto"], "coa")["success"])
        self.assertEqual(self.run_due()["count"], 0)
        self.assertTrue(self.run_due(agent="otto")["runs"][0]["success"])
        self.assertEqual(self.ran_as, ["agi-otto"])
        # And to itself.
        task_id = self.add("check.sh", assignee="otto", caller="coa")
        self.assertTrue(self.change(task_id, ["--assignee", "coa"], "coa")["success"])
        self.assertEqual(self.row(task_id)["assigned_to"], "coa")

    def test_coa_ends_and_snoozes_a_subagents_task(self):
        for command in (["task", "done"], ["task", "cancel"], ["task", "snooze"]):
            task_id = self.add("check.sh", assignee="iris", caller="iris")
            self.assertTrue(self.answer([*command, task_id], caller="coa")["success"], command)

    def test_a_script_task_is_given_only_to_an_agent_by_coa_and_the_primary_user_too(self):
        task_id = self.add("check.sh", assignee="iris", caller="iris")
        plain = self.ordinary("iris")
        self.tasks("UPDATE tasks SET assigned_to='ghost' WHERE id=?", (plain,))
        for caller in ("coa", None):
            out = self.change(task_id, ["--assignee", "ghost"], caller)
            self.assertIn("'ghost' is not an agent of this machine", out["error"], caller)
            out = self.change(plain, ["--script-task", "--script-path", "check.sh"], caller)
            self.assertIn("'ghost' is not an agent of this machine", out["error"], caller)
        self.assertEqual((self.row(task_id)["assigned_to"], self.row(plain)["task_kind"]), ("iris", "standard"))


class TestAnAgentsOwnScriptTask(TasksCase):
    def test_it_adds_and_changes_its_own(self):
        for options in self.CHANGES:
            task_id = self.add("check.sh", assignee="iris", caller="iris")
            self.assertTrue(self.change(task_id, options, "iris")["success"], options)
        for command in (["task", "done"], ["task", "cancel"], ["task", "snooze"]):
            task_id = self.add("check.sh", assignee="iris", caller="iris")
            self.assertTrue(self.answer([*command, task_id], caller="iris")["success"], command)

    def test_it_makes_its_own_ordinary_task_a_script_task(self):
        task_id = self.ordinary("iris")
        self.assertTrue(self.change(task_id, ["--script-task", "--script-path", "check.sh"], "iris")["success"])
        self.assertEqual(self.row(task_id)["task_kind"], "script")

    def test_it_does_not_give_its_own_to_another_agent(self):
        task_id = self.add("check.sh", assignee="iris", caller="iris")
        for other in ("coa", "otto"):
            out = self.change(task_id, ["--assignee", other], "iris")
            self.assertIn(f"You may not give your Script Task to '{other}'", out["error"])
        self.assertEqual(self.row(task_id)["assigned_to"], "iris")


class TestASubagentAndAnotherAgentsScriptTask(TasksCase):
    def test_it_adds_none_for_coa_or_for_another_subagent(self):
        for other in ("coa", "otto"):
            out = self.answer(["task", "add", "Check", "--assignee", other, "--due-date", "now",
                               "--script-task", "--script-path", "check.sh"], caller="iris")
            self.assertFalse(out["success"])
            self.assertIn(f"ask COA to add this one for '{other}'", out["error"])
        self.assertEqual(self.tasks("SELECT COUNT(*) FROM tasks")[0][0], 0)

    def test_it_changes_nothing_of_one(self):
        for owner in ("coa", "otto"):
            task_id = self.add("check.sh", "--script-parameters", "--safe", assignee=owner, caller="coa")
            before = self.row(task_id)
            for options in (*self.CHANGES, ["--assignee", "iris"], ["--assignee", "otto"], ["--project", 1]):
                out = self.change(task_id, options, "iris")
                self.assertFalse(out["success"], options)
                self.assertIn(f"Script task #{task_id} belongs to '{owner}'", out["error"], options)
            for command in (["task", "done"], ["task", "cancel"], ["task", "snooze"]):
                out = self.answer([*command, task_id], caller="iris")
                self.assertIn(f"belongs to '{owner}'", out.get("error", ""), command)
            self.assertEqual(self.row(task_id), before)

    def test_it_does_not_make_another_agents_ordinary_task_a_script_task(self):
        for owner in ("coa", "otto"):
            task_id = self.ordinary(owner)
            for options in (["--script-task", "--script-path", "check.sh"], ["--script-task"],
                            ["--script-path", "check.sh"], ["--script-parameters", "x"], ["--script-interval", 60]):
                out = self.change(task_id, options, "iris")
                self.assertIn(f"belongs to '{owner}'", out.get("error", ""), options)
            row = self.row(task_id)
            self.assertEqual((row["task_kind"], row["script_path"]), ("standard", None))
            # An ordinary task stays as open to a change as it was.
            self.assertTrue(self.change(task_id, ["--desc", "A note"], "iris")["success"])

    def test_a_name_it_passes_does_not_make_it_coa(self):
        task_id = self.add("check.sh", assignee="coa", caller="coa")
        out = self.as_account(["task", "update", task_id, "--script-path", "other.sh"], "agi-iris", name="coa")
        self.assertIn("belongs to 'coa'", out["error"])
        out = self.as_account(["task", "add", "Check", "--assignee", "coa", "--due-date", "now",
                               "--script-task", "--script-path", "check.sh"], "agi-iris", name="coa")
        self.assertIn("add one for yourself only", out["error"])


class TestThePrimaryUserAndOtherAccounts(TasksCase):
    def test_the_primary_user_does_everything(self):
        self.add("check.sh", assignee="iris", caller=None)
        self.add("check.sh", assignee="coa", caller=None)
        for options in (*self.CHANGES, ["--assignee", "otto"]):
            task_id = self.add("check.sh", assignee="iris", caller="iris")
            self.assertTrue(self.change(task_id, options, None)["success"], options)
        for command in (["task", "done"], ["task", "cancel"], ["task", "snooze"]):
            task_id = self.add("check.sh", assignee="coa", caller="coa")
            self.assertTrue(self.answer([*command, task_id])["success"], command)

    def test_an_account_that_is_no_agents_is_sent_to_sudo(self):
        task_id = self.add("check.sh", assignee="coa", caller="coa")
        with mock.patch.object(script_agent.system_accounts, "coa_user", return_value="coa"):
            for args in (["task", "update", task_id, "--script-path", "other.sh"], ["task", "cancel", task_id],
                         ["task", "add", "Check", "--assignee", "coa", "--due-date", "now",
                          "--script-task", "--script-path", "check.sh"]):
                out = self.as_account(args, "jo", name="coa")
                self.assertIn("The account jo is not an agent's", out["error"], args)
                self.assertIn("with sudo", out["error"])
        self.assertEqual(self.row(task_id)["script_path"], "check.sh")


# ── the file ──────────────────────────────────────────────────────────────────

class FileCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = os.path.realpath(os.path.join(self._tmp.name, "AGi-Tools"))
        self.outside = os.path.realpath(os.path.join(self._tmp.name, "elsewhere"))
        os.makedirs(self.root)
        os.makedirs(self.outside)
        self.mark = os.path.join(self._tmp.name, "ran.txt")
        patcher = mock.patch.object(script_runner, "_RUN_LOCK_DIR", os.path.join(self._tmp.name, "script-runs"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def script(self, name, body=None, mode=0o750, folder=None):
        body = body if body is not None else f"echo {name} >> {shlex.quote(self.mark)}"
        return script_task_case.write(folder or self.root, name, body, mode)

    def run_it(self, name, limit=30, **more):
        return script_runner.run_script_task(
            name, agitools_root=self.root, run_as=more.pop("run_as", own_account),
            owners=more.pop("owners", OWN), max_runtime_seconds=limit, output_tail_lines=10, **more)

    def refused(self, name, code, **more):
        with self.assertRaises(script_runner.ScriptRunError) as error:
            self.run_it(name, **more)
        self.assertEqual(error.exception.code, code, error.exception.message)
        self.assertFalse(os.path.exists(self.mark), "the script ran")
        folder = script_runner._RUN_LOCK_DIR
        self.assertEqual([n for n in os.listdir(folder) if n.endswith(".lock")], [])
        return error.exception.message

    def ran(self):
        with open(self.mark, encoding="utf-8") as handle:
            return handle.read().split()


class TestWhoseFileIsStarted(FileCase):
    def test_a_file_of_an_owner_that_is_allowed_which_nobody_else_can_write(self):
        for number, mode in enumerate((0o750, 0o700, 0o755, 0o644, 0o500)):
            self.script(f"ok{number}.sh", mode=mode)
            self.assertTrue(self.run_it(f"ok{number}.sh")["success"], oct(mode))
        self.assertEqual(len(self.ran()), 5)

    def test_a_file_the_group_or_others_can_write_is_not_started(self):
        for mode in (0o770, 0o664, 0o775, 0o757, 0o646, 0o777):
            path = self.script("open.sh", mode=mode)
            said = self.refused("open.sh", "file_mode")
            self.assertIn(f"Other accounts can write the script file (mode {mode:o}, owner {ME}).", said)
            self.assertTrue(said.endswith(f"{ME} reads the file, then takes that away: chmod go-w {path}"), said)

    def test_a_file_of_another_owner_is_not_started(self):
        path = self.script("theirs.sh")
        said = self.refused("theirs.sh", "file_owner", owners=(0, ELSE) if not ROOT else (ELSE,))
        self.assertIn(f"The script file belongs to {ME}.", said)
        self.assertIn("only when the task's agent, COA or root owns it", said)
        self.assertTrue(said.endswith(f"cp {path} {path}.new && chmod 750 {path}.new && mv {path}.new {path}"), said)

    def test_the_owner_is_asked_before_the_mode(self):
        self.script("both.sh", mode=0o777)
        self.refused("both.sh", "file_owner", owners=(ELSE,))

    @unittest.skipIf(ROOT, "root reads every file")
    def test_a_file_the_agent_cannot_read_is_not_started(self):
        path = self.script("closed.sh", mode=0o000)
        said = self.refused("closed.sh", "file_unreadable")
        self.assertTrue(said.endswith(f"chmod g+r {path}"), said)

    def test_the_command_in_the_sentence_holds_a_name_with_a_space(self):
        path = self.script("my check.sh", mode=0o775)
        self.assertTrue(self.refused("my check.sh", "file_mode").endswith(f"chmod go-w '{path}'"))

    def test_a_script_that_ends_with_126_itself_was_started(self):
        self.script("own.sh", "echo not for me >&2; exit 126")
        result = self.run_it("own.sh")
        self.assertEqual((result["returncode"], result["stderr_tail"]), (126, "not for me"))

    def test_what_is_kept_names_the_scripts_path(self):
        path = self.script("named.sh", 'echo "I am $0"; no-such-command; echo "$(dirname "$0")/beside.txt"')
        result = self.run_it("named.sh")
        self.assertEqual(result["stdout_tail"].splitlines(), [f"I am {path}", "/proc/self/fd/beside.txt"])
        self.assertTrue(result["stderr_tail"].startswith(f"{path}: line 2: no-such-command"))
        self.assertTrue(run_notices.output_says_own_path(result["stdout_tail"]))
        self.assertFalse(run_notices.output_says_own_path(result["stderr_tail"]))

    def test_the_script_gets_its_arguments_and_the_working_folder(self):
        self.script("args.sh", f'printf "%s|" "$@" "$PWD" > {shlex.quote(self.mark)}')
        self.run_it("args.sh", parameters="'one two' --flag '$(id)'")
        with open(self.mark, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), f"one two|--flag|$(id)|{self.root}|")


class TestTheCheckAndTheStartAreOneFile(FileCase):
    """What another account does to the folder between the path check and the start."""

    def after_the_path_check(self, swap):
        def run_as(text, timeout, cwd):
            swap()
            return own_account(text, timeout, cwd)
        return run_as

    def test_a_link_to_a_file_elsewhere_put_in_its_place(self):
        path = self.script("job.sh")
        target = self.script("private.sh", folder=self.outside)

        def swap():
            os.rename(path, path + ".away")
            os.symlink(target, path)
        said = self.refused("job.sh", "file_changed", run_as=self.after_the_path_check(swap))
        self.assertIn(f"was not run: {path}.", said)

    def test_a_folder_on_the_way_made_a_link(self):
        os.makedirs(os.path.join(self.root, "jobs"))
        self.script("jobs/job.sh")
        self.script("job.sh", folder=os.path.join(self.outside, "jobs"))

        def swap():
            os.rename(os.path.join(self.root, "jobs"), os.path.join(self.root, "jobs.away"))
            os.symlink(os.path.join(self.outside, "jobs"), os.path.join(self.root, "jobs"))
        self.refused("jobs/job.sh", "file_changed", run_as=self.after_the_path_check(swap))

    def test_another_file_swapped_in_is_the_one_that_is_checked(self):
        path = self.script("job.sh")

        def swap():
            self.script("job.sh.new", "echo swapped >> " + shlex.quote(self.mark), mode=0o775)
            os.rename(path + ".new", path)
        self.refused("job.sh", "file_mode", run_as=self.after_the_path_check(swap))

    def test_and_the_one_that_runs(self):
        path = self.script("job.sh")

        def swap():
            self.script("job.sh.new", "echo swapped >> " + shlex.quote(self.mark))
            os.rename(path + ".new", path)
        self.assertTrue(self.run_it("job.sh", run_as=self.after_the_path_check(swap))["success"])
        self.assertEqual(self.ran(), ["swapped"])

    def test_a_file_moved_away_after_it_was_opened_changes_nothing(self):
        path = self.script("job.sh", f"mv {{path}} {{path}}.gone; echo still >> {shlex.quote(self.mark)}"
                           .format(path=shlex.quote(os.path.join(self.root, "job.sh"))))
        self.assertTrue(self.run_it("job.sh")["success"])
        self.assertEqual((self.ran(), os.path.exists(path)), (["still"], False))

    def test_a_folder_in_its_place(self):
        path = self.script("job.sh")

        def swap():
            os.remove(path)
            os.makedirs(path)
        self.refused("job.sh", "file_changed", run_as=self.after_the_path_check(swap))

    def test_a_pipe_in_its_place_is_ended_by_the_time_limit(self):
        path = self.script("job.sh")

        def swap():
            os.remove(path)
            os.mkfifo(path, 0o700)
        result = self.run_it("job.sh", limit=1, run_as=self.after_the_path_check(swap))
        self.assertEqual((result["timed_out"], result["returncode"]), (True, 124))
        self.assertFalse(os.path.exists(self.mark))

    def test_no_file_there_any_more(self):
        path = self.script("job.sh")
        self.refused("job.sh", "file_unreadable", run_as=self.after_the_path_check(lambda: os.remove(path)))

    def test_the_check_is_fixed_text_and_holds_nothing_of_the_task(self):
        text = script_runner.start_text("/srv/tools/job.sh", ["--customer", "4711"], 600, (0, 1001))
        words = shlex.split(text)
        self.assertEqual(words[7], script_runner.CHECK_AND_START)
        for word in ("job.sh", "4711", "1001"):
            self.assertNotIn(word, script_runner.CHECK_AND_START)
        # It reads the file's owner and mode from the open file, and starts that file.
        self.assertIn(f"stat -L -c '%u %f' {script_runner.HELD}", script_runner.CHECK_AND_START)
        self.assertIn(f'exec /bin/bash {script_runner.HELD} "${{@:3}}"', script_runner.CHECK_AND_START)


class TestTheOwnersAllowed(AccountsCase):
    NUMBERS = {"lead": 1001, "agi-web": 1005, "agi-web-dev": 1006, "keeper": 990, "root": 0}

    def setUp(self):
        super().setUp()

        def getpwnam(name):
            if name not in self.NUMBERS:
                raise KeyError(name)
            return SimpleNamespace(pw_uid=self.NUMBERS[name])
        patcher = mock.patch.object(script_agent.pwd, "getpwnam", side_effect=getpwnam)
        patcher.start()
        self.addCleanup(patcher.stop)

    def owners(self, name):
        return REAL_FILE_OWNERS(script_agent.row(name, self.db), self.db)

    def test_the_tasks_agent_coa_and_root(self):
        self.assertEqual(self.owners("web"), (0, 1001, 1005))
        self.assertEqual(self.owners("web-dev"), (0, 1001, 1006))

    def test_coas_own_task_coa_and_root(self):
        self.assertEqual(self.owners("coa"), (0, 1001))

    def test_never_the_system_account(self):
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE agents SET os_user='keeper' WHERE name='coa'")
        self.assertEqual(self.owners("web"), (0, 1005))

    def test_an_account_the_machine_does_not_have_is_left_out(self):
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE agents SET os_user='agi-gone' WHERE name='web'")
        self.assertEqual(self.owners("web"), (0, 1001))

    def test_coa_without_a_row_is_the_account_the_system_names(self):
        with sqlite3.connect(self.db) as conn:
            conn.execute("DELETE FROM agents WHERE name='coa'")
        self.assertEqual(self.owners("web"), (0, 1001, 1005))


# ── whose file, through Lifeline's command ────────────────────────────────────

class TestAFileIsStartedForItsOwnersTaskOnly(CommandCase):
    """The scripts a test writes belong to the test's own account. Which agent that
    account stands for is set here; every other agent's account has another number."""

    def files_belong_to(self, agent):
        account = "coa" if agent == "coa" else f"agi-{agent}"

        def getpwnam(name):
            return SimpleNamespace(pw_uid=os.getuid() if name == account else ELSE + len(name))
        for patcher in (mock.patch.object(script_agent, "file_owners", side_effect=REAL_FILE_OWNERS),
                        mock.patch.object(script_agent.pwd, "getpwnam", side_effect=getpwnam),
                        mock.patch.object(script_agent.system_accounts, "watchdog_user", return_value="keeper")):
            patcher.start()
            self.addCleanup(patcher.stop)

    @unittest.skipIf(ROOT, "root's file is started for every agent")
    def test_a_file_coa_owns_runs_for_coa_and_for_a_subagent(self):
        self.files_belong_to("coa")
        self.script("tool.sh", "exit 0")
        self.add("tool.sh", assignee="coa", caller="coa")
        self.add("tool.sh", assignee="iris", caller="coa")
        self.assertTrue(self.run_due(agent="coa")["runs"][0]["success"])
        self.assertTrue(self.run_due(agent="iris")["runs"][0]["success"])
        self.assertEqual(self.ran_as, ["coa", "agi-iris"])

    @unittest.skipIf(ROOT, "root's file is started for every agent")
    def test_a_file_a_subagent_owns_runs_for_that_subagent_only(self):
        self.files_belong_to("iris")
        self.script("tool.sh", f"echo ran >> {shlex.quote(self.out_file())}")
        mine = self.add("tool.sh", assignee="iris", caller="iris")
        coas = self.add("tool.sh", assignee="coa", caller="coa")
        ottos = self.add("tool.sh", assignee="otto", caller="coa")
        self.assertTrue(self.run_due()["runs"][0]["success"])
        for agent, task_id in (("coa", coas), ("otto", ottos)):
            run = self.run_due(agent=agent)["runs"][0]
            self.assertEqual((run["success"], run["returncode"]), (False, run_notices.NOT_RUN_RC), agent)
            self.assertNotIn("ran_as", run)
            self.assertIn("Script preflight failed (file_owner): The script file belongs to", self.note(task_id))
            self.assertEqual(self.task(task_id)["status"], "blocked")
        with open(self.out_file(), encoding="utf-8") as handle:
            self.assertEqual(handle.read().split(), ["ran"])
        self.assertEqual(self.task(mine)["status"], "done")


class TestWhoIsToldOfARefusedFile(CommandCase):
    def open_to_others(self, name):
        os.chmod(os.path.join(self.tools, name), 0o775)

    def test_the_tasks_agent_and_coa_once_each(self):
        self.script("job.sh", f"echo ran >> {shlex.quote(self.out_file())}")
        task_id = self.add("job.sh")
        self.open_to_others("job.sh")
        run = self.run_due()["runs"][0]
        self.assertEqual((run["success"], run["returncode"], run["agent_told"], run["told"]),
                         (False, run_notices.NOT_RUN_RC, True, "coa"))
        self.assertFalse(os.path.exists(self.out_file()))
        self.assertEqual(self.task(task_id)["status"], "blocked")
        self.assertIn("Script preflight failed (file_mode): Other accounts can write", self.note(task_id))
        (theirs,), (coas,) = self.inbox("iris"), self.inbox("coa")
        path = os.path.join(os.path.realpath(self.tools), "job.sh")
        for text in (theirs, coas):
            self.assertIn(f"chmod go-w {path}", text)
            self.assertIn("job.sh was not run.", text)
            self.assertIn(f"agictl task update {task_id} --status planned --due-date now", text)
        self.assertIn(f'Script task #{task_id} "Check the shop" was not started: Other accounts', theirs)
        self.assertNotIn("You are told because", theirs)
        self.assertIn(f'Script task #{task_id} "Check the shop", assigned to iris, was not started', coas)
        self.assertIn(f"You are told because you manage the team's script tasks. See that the file is put right, "
                      f"or cancel the task: agictl task cancel {task_id}.", coas)

    def test_coa_is_told_once_of_its_own(self):
        self.script("job.sh", "exit 0")
        self.add("job.sh", assignee="coa", caller="coa")
        self.open_to_others("job.sh")
        run = self.run_due(agent="coa")["runs"][0]
        self.assertEqual((run["agent_told"], "told" in run), (True, False))
        self.assertEqual((len(self.inbox("coa")), self.inbox("iris")), (1, []))
        self.assertNotIn("assigned to coa", self.inbox("coa")[0])

    def test_a_repeating_task_is_told_once_per_streak_and_runs_when_the_file_is_right(self):
        self.script("job.sh", f"echo ran >> {shlex.quote(self.out_file())}")
        task_id = self.add("job.sh", "--script-interval", 60)
        self.assertTrue(self.run_due()["runs"][0]["success"])
        self.open_to_others("job.sh")
        self.assertTrue(self.run_due(task_id=task_id)["runs"][0]["agent_told"])
        self.assertFalse(self.run_due(task_id=task_id)["runs"][0]["agent_told"])
        self.assertEqual((len(self.inbox("iris")), len(self.inbox("coa"))), (1, 1))
        self.assertIn("When the file is right, the next run starts it.", self.inbox("iris")[0])
        self.assertEqual(self.task(task_id)["status"], "planned")
        os.chmod(os.path.join(self.tools, "job.sh"), 0o750)
        run = self.run_due(task_id=task_id)["runs"][0]
        self.assertEqual((run["success"], run["ran_as"]), (True, "agi-iris"))

    def test_a_script_that_looked_beside_itself_is_told_why(self):
        self.script("job.sh", 'cat "$(dirname "$0")/beside.txt"')
        self.add("job.sh")
        self.assertFalse(self.run_due()["runs"][0]["success"])
        (text,) = self.inbox("iris")
        self.assertIn("$0 is not the script's path. The script starts in the AGi-Tools folder", text)
        self.assertNotIn("beside.txt", text)


class TestTheNoticeOfARefusedFile(unittest.TestCase):
    def test_it_holds_the_sentence_whole(self):
        path = "/srv/lead/env/workspace/AGi-Tools/" + "a" * 60 + ".sh"
        reason = script_runner.FILE_SENTENCES["file_owner"].format(owner="agi-otto", mode="775", file=path)
        text = run_notices.script_file_refused(7, "Nightly export", "x.sh", "iris", reason)
        self.assertIn(reason, text)
        self.assertTrue(text.splitlines()[0].startswith('Script task #7 "Nightly export" was not started: The script'))

    def test_every_sentence_says_what_to_do(self):
        for code, sentence in script_runner.FILE_SENTENCES.items():
            self.assertIn("{file}", sentence, code)
        self.assertEqual(set(script_runner.FILE_CODES),
                         {"file_owner", "file_mode", "file_unreadable", "file_changed"})

    def test_a_script_that_ran_is_not_told_about_its_name_without_cause(self):
        said = run_notices.script_failed(7, "Check", "x.sh", 1, account="agi-iris")
        self.assertNotIn("$0", said)
        said = run_notices.script_failed(7, "Check", "x.sh", 1, account="agi-iris", own_path=True)
        self.assertIn("Its output names /proc/self/fd: the script looked for a file beside itself through $0.", said)


if __name__ == "__main__":
    unittest.main()
