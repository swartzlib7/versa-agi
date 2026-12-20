"""A Script Task's script runs as the Linux account of the agent the task is
assigned to, never as the account agictl runs as (state_script_tasks.md §1.8).

No test here starts `sudo` or touches an installed system: the real launcher
is run under the test's own account, and the account that was asked for is
written down (script_task_case.py).

Run:  python -m unittest harness.tests.test_script_agent   (from core-infra)
"""

from __future__ import annotations

import inspect
import os
import re
import shlex
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace
from unittest import mock

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)

from harness.tests import script_task_case  # noqa: E402
from harness.tests.script_task_case import caller_script, own_account, script_agent  # noqa: E402
from harness.tests.decision_case import DecisionCase, cli  # noqa: E402
from agictl import run_notices  # noqa: E402
import script_runner  # noqa: E402

SRC = os.path.dirname(CORE_INFRA)


def _read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as handle:
        return handle.read()


# ── which account ─────────────────────────────────────────────────────────────

class TestWhichAccount(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.db = os.path.join(self._tmp.name, "agents.db")
        with sqlite3.connect(self.db) as conn:
            conn.execute("CREATE TABLE agents (name TEXT, os_user TEXT, workspace TEXT, inactive BOOLEAN DEFAULT 0)")
            conn.executemany("INSERT INTO agents VALUES (?, ?, ?, ?)", [
                ("coa", "lead", "/srv/lead/env", 0),
                ("watchdog", "keeper", "", 0),
                ("web", "agi-web", "/srv/agi-web", 0),
                ("web-dev", "agi-web-dev", "/srv/agi-web-dev", 0),
                ("resting", "agi-resting", "/srv/agi-resting", 1),
                ("waiting", "", "", 0),
            ])
        patcher = mock.patch.object(script_agent, "account_problem", return_value=None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_it_is_the_account_stored_for_the_agent(self):
        self.assertEqual(script_agent.find("web", self.db).account, "agi-web")
        # COA's account is read, not taken from its name.
        self.assertEqual(script_agent.find("coa", self.db).account, "lead")

    def test_an_agent_whose_name_starts_anothers_has_its_own(self):
        self.assertEqual(script_agent.find("web-dev", self.db).account, "agi-web-dev")
        self.assertEqual(script_agent.find("web", self.db).workspace, "/srv/agi-web")

    def test_a_name_that_is_no_agent_is_refused(self):
        for name in ("ghost", "", "watchdog", "../coa", "web dev", "WEB;id"):
            with self.assertRaises(script_agent.NotStartable) as refused:
                script_agent.find(name, self.db)
            self.assertEqual(refused.exception.code, "no_agent", name)
            self.assertIn("is not an agent of this machine", refused.exception.message)

    def test_the_account_is_checked_for_every_agent(self):
        script_agent.account_problem.return_value = ("no_account", "It has none.")
        with self.assertRaises(script_agent.NotStartable) as refused:
            script_agent.find("waiting", self.db)
        self.assertEqual((refused.exception.code, refused.exception.message), ("no_account", "It has none."))
        script_agent.account_problem.assert_called_with("waiting", "")

    def test_an_inactive_agent_is_found_and_marked(self):
        self.assertTrue(script_agent.find("resting", self.db).inactive)
        self.assertFalse(script_agent.find("web", self.db).inactive)

    def test_a_list_of_agents_that_cannot_be_read(self):
        missing = os.path.join(self._tmp.name, "none.db")
        with self.assertRaises(script_agent.NotStartable) as refused:
            script_agent.find("web", missing)
        self.assertEqual(refused.exception.code, "no_registry")
        # Adding a task refuses nothing on such a machine.
        self.assertEqual(script_agent.assignee_problem("web", missing), "")

    def test_who_a_script_task_can_be_given_to(self):
        self.assertEqual(script_agent.assignee_problem("web", self.db), "")
        self.assertEqual(script_agent.assignee_problem("waiting", self.db), "")     # its account comes with approval
        for name in ("ghost", "watchdog"):
            self.assertIn("is not an agent of this machine", script_agent.assignee_problem(name, self.db))

    def test_the_values_a_script_gets_about_its_agent(self):
        pairs = dict(script_agent.identity(script_agent.find("web-dev", self.db)))
        self.assertEqual(pairs["VERSA_AGENT_NAME"], "web-dev")
        self.assertEqual(pairs["AGICTL_AGENT_USER"], "agi-web-dev")
        self.assertEqual(pairs["AGICTL_AGENT_DIR"], "/srv/agi-web-dev/.agent")
        self.assertTrue(pairs["AGICTL_CONFIG"].endswith("web-dev_config.json"))
        self.assertEqual(len(pairs), 4)


class TestTheAccountItself(unittest.TestCase):
    """account_problem, with the operating system's account lists stood in."""

    ACCOUNTS = {
        "agi-iris": SimpleNamespace(pw_uid=1201, pw_gid=1201),
        "agi-loose": SimpleNamespace(pw_uid=1202, pw_gid=1202),
        "keeper": SimpleNamespace(pw_uid=990, pw_gid=990),
        "toor": SimpleNamespace(pw_uid=0, pw_gid=0),
    }
    GROUPS = {"agi-iris": [1201, 1500, 1501], "agi-loose": [1202, 1500], "keeper": [990, 1501], "toor": [0, 1501]}

    def setUp(self):
        def getpwnam(name):
            return self.ACCOUNTS[name]

        for patcher in (
            mock.patch.object(script_agent.pwd, "getpwnam", side_effect=getpwnam),
            mock.patch.object(script_agent.grp, "getgrnam", return_value=SimpleNamespace(gr_gid=1501)),
            mock.patch.object(script_agent.os, "getgrouplist", side_effect=lambda name, gid: self.GROUPS[name]),
            mock.patch.object(script_agent.system_accounts, "watchdog_user", return_value="keeper"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def code(self, account):
        problem = script_agent.account_problem("iris", account)
        return problem[0] if problem else None

    def test_an_agents_account_in_the_group(self):
        self.assertIsNone(script_agent.account_problem("iris", "agi-iris"))

    def test_no_account(self):
        self.assertEqual(self.code(""), "no_account")
        self.assertEqual(self.code("agi-nobody"), "no_account")
        self.assertIn("none is stored", script_agent.account_problem("iris", "")[1])
        self.assertIn("(agi-nobody)", script_agent.account_problem("iris", "agi-nobody")[1])

    def test_never_root_and_never_the_system_account(self):
        # Both are in the group here, so only the rule itself can refuse them.
        self.assertEqual(self.code("toor"), "system_account")
        self.assertEqual(self.code("keeper"), "system_account")

    def test_an_account_outside_the_group(self):
        self.assertEqual(self.code("agi-loose"), "not_startable")
        self.assertIn("agi_spawn", script_agent.account_problem("iris", "agi-loose")[1])

    def test_a_machine_without_the_group(self):
        script_agent.grp.getgrnam.side_effect = KeyError("agi_spawn")
        self.assertEqual(self.code("agi-iris"), "not_startable")

    def test_every_refusal_is_a_sentence(self):
        for account in ("", "toor", "agi-loose"):
            sentence = script_agent.account_problem("iris", account)[1]
            self.assertTrue(sentence.endswith("."), sentence)
            self.assertNotIn("\n", sentence)


# ── the start text and the runner ─────────────────────────────────────────────

class RunnerCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = os.path.realpath(os.path.join(self._tmp.name, "AGi-Tools"))
        os.makedirs(self.root)
        patcher = mock.patch.object(script_runner, "_RUN_LOCK_DIR", os.path.join(self._tmp.name, "script-runs"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def script(self, name, body):
        script_task_case.write(self.root, name, body)
        return name

    def run_it(self, name, limit=30, **more):
        return script_runner.run_script_task(name, agitools_root=self.root, run_as=more.pop("run_as", own_account),
                                             owners=more.pop("owners", script_task_case.OWN),
                                             max_runtime_seconds=limit, output_tail_lines=10, **more)

    def locks(self):
        folder = script_runner._RUN_LOCK_DIR
        return [name for name in (os.listdir(folder) if os.path.isdir(folder) else []) if name.endswith(".lock")]


class TestTheStartText(RunnerCase):
    def test_the_script_under_its_time_limit(self):
        text = script_runner.start_text("/srv/tools/nightly export.sh", ["--region", "eu"], 600, (0, 1001))
        words = shlex.split(text)
        self.assertEqual(words[:8], ["exec", "timeout", "--signal=TERM", "--kill-after=10", "600",
                                     "/bin/bash", "-c", script_runner.CHECK_AND_START])
        self.assertEqual(words[8:], ["agictl-script", "/srv/tools/nightly export.sh", "0,1001", "--region", "eu"])

    def test_arguments_reach_the_script_as_they_were_written(self):
        self.script("args.sh", 'printf "<%s>" "$@"')
        hard = "one two"
        result = self.run_it("args.sh", parameters=f"'{hard}' '$(id)' '`id`' ';id' 'a\"b' --flag")
        self.assertEqual(result["stdout_tail"], '<one two><$(id)><`id`><;id><a"b><--flag>')

    def test_what_the_script_finds_around_it(self):
        self.script("where.sh", 'echo "$0"; pwd; if read -r -t 2 line; then echo "input:$line"; else echo no-input; fi')
        result = self.run_it("where.sh")
        self.assertEqual(result["stdout_tail"].splitlines(),
                         [os.path.join(self.root, "where.sh"), self.root, "no-input"])


class TestTheRunner(RunnerCase):
    def test_it_cannot_run_a_script_without_being_told_as_whom(self):
        self.script("ok.sh", "exit 0")
        with self.assertRaises(TypeError):
            script_runner.run_script_task("ok.sh", agitools_root=self.root, owners=script_task_case.OWN)
        self.assertIs(inspect.signature(script_runner.run_script_task).parameters["run_as"].default,
                      inspect.Parameter.empty)

    def test_it_starts_no_process_itself(self):
        source = _read(CORE_INFRA, "script_runner.py")
        self.assertIsNone(re.search(r"subprocess\.(run|Popen|call|check_output|check_call)\(", source))
        self.assertNotIn("os.system(", source)
        self.assertIsNone(re.search(r"os\.(exec|spawn|posix_spawn|fork)", source))

    def test_what_it_hands_over(self):
        self.script("ok.sh", "exit 0")
        seen = []

        def run_as(text, timeout, cwd):
            seen.append((text, timeout, cwd))
            return subprocess.CompletedProcess([], 0, "done\n", "")
        result = self.run_it("ok.sh", limit=600, run_as=run_as, parameters="--full")
        text, timeout, cwd = seen[0]
        self.assertEqual(text, script_runner.start_text(os.path.join(self.root, "ok.sh"), ["--full"], 600,
                                                        script_task_case.OWN))
        self.assertEqual(timeout, 600 + script_runner.KILL_AFTER + script_runner.OUTPUT_WAIT)
        self.assertEqual(cwd, self.root)
        self.assertEqual((result["success"], result["returncode"], result["stdout_tail"]), (True, 0, "done"))
        self.assertEqual(self.locks(), [])

    def test_the_limit_stops_the_script_and_what_it_started(self):
        mark = os.path.join(self._tmp.name, "child.pid")
        self.script("slow.sh", f'sleep 60 &\necho $! > "{mark}"\nsleep 60')
        result = self.run_it("slow.sh", limit=1)
        self.assertEqual((result["timed_out"], result["returncode"], result["success"]), (True, 124, False))
        with open(mark, encoding="utf-8") as handle:
            child = int(handle.read())
        for _ in range(50):     # the signal is sent to the group; give the child a moment to go
            try:
                os.kill(child, 0)
            except ProcessLookupError:
                break
            time.sleep(0.1)
        else:
            os.kill(child, 9)
            self.fail("what the script started was still running after the time limit")
        self.assertEqual(self.locks(), [])

    def test_a_script_that_ignores_the_stop_signal_is_killed(self):
        self.script("deaf.sh", "trap '' TERM\nwhile true; do sleep 0.2; done")
        with mock.patch.object(script_runner, "KILL_AFTER", 1):
            result = self.run_it("deaf.sh", limit=1)
        self.assertEqual((result["timed_out"], result["returncode"]), (True, 124))

    def test_a_script_that_returns_124_or_137_itself_did_not_time_out(self):
        for code in (124, 137):
            self.script("own.sh", f"exit {code}")
            result = self.run_it("own.sh")
            self.assertEqual((result["timed_out"], result["returncode"]), (False, code))

    def test_a_limit_below_one_second_starts_nothing(self):
        self.script("ok.sh", "exit 0")
        for limit in (0, -5):
            started = []
            with self.assertRaises(script_runner.ScriptRunError) as refused:
                self.run_it("ok.sh", limit=limit, run_as=lambda *a: started.append(a))
            self.assertEqual(refused.exception.code, "bad_limit")
            self.assertIn("max_runtime_seconds", refused.exception.message)
            self.assertEqual((started, self.locks()), ([], []))

    def test_a_start_that_fails_is_a_script_that_was_not_started(self):
        self.script("ok.sh", "exit 0")

        def run_as(text, timeout, cwd):
            raise FileNotFoundError("sudo")
        with self.assertRaises(script_runner.ScriptRunError) as refused:
            self.run_it("ok.sh", run_as=run_as)
        self.assertEqual(refused.exception.code, "not_started")
        self.assertEqual(self.locks(), [])

    def test_output_that_never_ends_is_a_timeout(self):
        self.script("ok.sh", "exit 0")

        def run_as(text, timeout, cwd):
            raise subprocess.TimeoutExpired(["bash"], timeout, output=b"half a line", stderr=b"")
        result = self.run_it("ok.sh", run_as=run_as)
        self.assertEqual((result["timed_out"], result["returncode"], result["stdout_tail"]),
                         (True, 124, "half a line"))
        self.assertEqual(self.locks(), [])


# ── Lifeline's command on a temp instance ─────────────────────────────────────

class CommandCase(DecisionCase):
    def setUp(self):
        super().setUp()
        tmp = self._tmp.name
        self.tools = os.path.join(tmp, "AGi-Tools")
        os.makedirs(self.tools)
        self.tasks("INSERT INTO projects (name, workspace_path) VALUES ('AGi-Tools', ?)", (self.tools,))
        self.alerts, self.ran_as, self.piped = [], [], []
        self.sign_ins = {}
        for patcher in (
            mock.patch.dict(os.environ, {"AGICTL_TASKS_DB": self.tasks_db}),
            mock.patch.object(script_runner, "_RUN_LOCK_DIR", os.path.join(tmp, "script-runs")),
            mock.patch("agictl.utility_cli._vv_utility_alert", side_effect=self.alerts.append),
            *script_task_case.patchers(self.ran_as, self.piped),
            # The agents' key files and the settings file are the installed system's: never read from a test.
            mock.patch.object(cli.business_admin_sign_in, "read",
                              side_effect=lambda name, root=None: dict(self.sign_ins.get(name, {}))),
            mock.patch.object(cli, "_read_ini_value", return_value="http://127.0.0.1:3200"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def script(self, name, body):
        script_task_case.write(self.tools, name, body)
        return name

    def add(self, name, *options, assignee="iris", caller="iris"):
        out = self.answer(["task", "add", "Check the shop", "--assignee", assignee, "--due-date", "now",
                           "--script-task", "--script-path", name, *options], caller=caller)
        self.assertTrue(out["success"], out)
        return out["task_id"]

    def run_due(self, agent="iris", caller=None, task_id=None):
        if task_id is not None:
            self.tasks("UPDATE tasks SET due_date=datetime('now', '-1 minute') WHERE id=?", (task_id,))
        return self.answer(["task", "run-due-scripts", "--agent", agent], caller=caller)

    def task(self, task_id):
        return dict(self.tasks("SELECT status, script_last_rc, script_last_run_at FROM tasks WHERE id=?",
                               (task_id,))[0])

    def note(self, task_id):
        return self.tasks("SELECT note FROM task_progress WHERE task_id=? ORDER BY id DESC", (task_id,))[0][0]

    def out_file(self):
        return os.path.join(self._tmp.name, "seen.txt")


class TestTheScriptRunsAsItsAgent(CommandCase):
    def test_it_is_started_for_the_assignees_account(self):
        self.script("who.sh", "exit 0")
        self.add("who.sh")
        runs = self.run_due()["runs"]
        self.assertEqual(self.ran_as, ["agi-iris"])
        self.assertEqual((runs[0]["success"], runs[0]["ran_as"]), (True, "agi-iris"))

    def test_whoever_calls_the_command(self):
        self.script("who.sh", "exit 0")
        task_id = self.add("who.sh", "--script-interval", "300")
        for caller in (None, "iris", "otto", "coa"):
            self.run_due(caller=caller, task_id=task_id)
        self.assertEqual(self.ran_as, ["agi-iris"] * 4)

    def test_coa_s_script_runs_as_the_account_stored_for_coa(self):
        self.agents("UPDATE agents SET os_user='lead' WHERE name='coa'")
        self.script("who.sh", "exit 0")
        self.add("who.sh", assignee="coa", caller="coa")
        self.run_due(agent="coa")
        self.assertEqual(self.ran_as, ["lead"])

    def test_the_command_line_holds_the_account_and_fixed_text_only(self):
        self.script("who.sh", "exit 0")
        self.add("who.sh", "--script-parameters", "--customer 4711")
        self.run_due()
        line = script_task_case._real_command("bash", ".sh", self.ran_as[0])
        self.assertEqual(line[:3], ["sudo", "-u", "agi-iris"])
        self.assertEqual(line[3:], ["bash", "-c", caller_script.LAUNCHER, caller_script.NAME, "bash", ".sh"])
        pairs, text = self.piped[0]
        self.assertEqual(text, script_runner.start_text(os.path.join(os.path.realpath(self.tools), "who.sh"),
                                                        ["--customer", "4711"], 600, script_task_case.OWN))
        for word in line:
            self.assertNotIn("who.sh", word)
            self.assertNotIn("4711", word)
        for word in line[3:]:       # after the account's name, which holds the agent's
            for _name, value in pairs:
                self.assertNotIn(value, word)

    def test_the_script_knows_which_agent_it_runs_for(self):
        self.script("who.sh", f'echo "$VERSA_AGENT_NAME|$AGICTL_AGENT_USER|$AGICTL_AGENT_DIR" > "{self.out_file()}"')
        self.add("who.sh")
        self.assertTrue(self.run_due(caller="otto")["runs"][0]["success"])
        self.assertEqual(_read(self.out_file()).strip(),
                         f"iris|agi-iris|{os.path.join(self._tmp.name, 'iris', '.agent')}")

    def test_nothing_is_started_as_the_system_s_own_row(self):
        self.tasks("INSERT INTO tasks (title, assigned_to, status, due_date, task_kind, script_path) "
                   "VALUES ('Old', 'watchdog', 'planned', datetime('now', '-1 minute'), 'script', 'who.sh')")
        self.script("who.sh", f'touch "{self.out_file()}"')
        runs = self.run_due(agent="watchdog")["runs"]
        self.assertEqual((runs[0]["success"], runs[0]["returncode"]), (False, run_notices.NOT_RUN_RC))
        self.assertEqual(self.ran_as, [])
        self.assertFalse(os.path.exists(self.out_file()))


class TestTheAgentsOwnSignIn(CommandCase):
    """The script of a Script Task gets what `agictl execute` hands its agent, and no other agent's."""

    NAMES = cli.business_admin_sign_in.NAMES if cli else ("", "", "")

    def setUp(self):
        super().setUp()
        _url, email, password = self.NAMES
        self.sign_ins = {"iris": {email: "iris@example.com", password: "p4ss 'iris' $HOME"},
                         "otto": {email: "otto@example.com", password: "otto-only"}}
        self.script("values.sh", "printf '%s|%s|%s' " + " ".join(f'"${name}"' for name in self.NAMES)
                    + f' > "{self.out_file()}"')

    def test_the_task_s_agent_gets_its_own(self):
        self.add("values.sh")
        self.run_due()
        self.assertEqual(_read(self.out_file()), "http://127.0.0.1:3200|iris@example.com|p4ss 'iris' $HOME")

    def test_never_the_caller_s(self):
        self.add("values.sh")
        self.run_due(caller="otto")
        seen = _read(self.out_file())
        self.assertIn("iris@example.com", seen)
        self.assertNotIn("otto", seen)

    def test_an_agent_with_none_stored_gets_the_address_only(self):
        self.sign_ins = {"otto": self.sign_ins["otto"]}
        self.add("values.sh")
        self.assertTrue(self.run_due()["runs"][0]["success"])
        self.assertEqual(_read(self.out_file()), "http://127.0.0.1:3200||")

    def test_no_value_is_in_the_start_text(self):
        self.add("values.sh")
        self.run_due()
        pairs, text = self.piped[0]
        handed = dict(pairs)
        self.assertEqual(handed[self.NAMES[1]], "iris@example.com")
        for value in ("iris@example.com", "p4ss", "127.0.0.1"):
            self.assertNotIn(value, text)

    def test_execute_and_the_script_task_use_the_same_functions(self):
        source = _read(CORE_INFRA, "agictl", "cli.py")
        for name in ("_run_as_caller", "_run_as_agent"):
            body = source[source.index(f"def {name}("):]
            body = body[:body.index("\n\n\n")]
            self.assertIn("caller_script.run(", body, name)
        self.assertIn("_exec_handover(agent.name)", source)
        sign_in = _read(CORE_INFRA, "agictl", "business_admin_sign_in.py")
        handover = sign_in[sign_in.index("def handover("):]
        self.assertIn("return pairs_for(name, address, root)", handover)


class TestATaskWhoseAgentHasNoAccount(CommandCase):
    def refuse(self, code="no_account", sentence="The agent 'iris' has no Linux account yet (agi-iris). "
                                                 "It gets one when the Primary User approves it."):
        script_agent.account_problem.return_value = (code, sentence)

    def test_a_task_that_runs_once(self):
        self.script("check.sh", f'touch "{self.out_file()}"')
        task_id = self.add("check.sh")
        self.refuse()
        run = self.run_due()["runs"][0]
        self.assertEqual((run["success"], run["returncode"], run["agent_told"], run["told"]),
                         (False, run_notices.NOT_RUN_RC, True, "coa"))
        self.assertNotIn("ran_as", run)
        self.assertEqual((self.ran_as, os.path.exists(self.out_file())), ([], False))
        self.assertEqual(self.task(task_id)["status"], "blocked")
        self.assertEqual(self.task(task_id)["script_last_rc"], run_notices.NOT_RUN_RC)
        self.assertIn("Script preflight failed (no_account): The agent 'iris' has no Linux account yet",
                      self.note(task_id))
        self.assertEqual(self.inbox("iris"), [])
        notices = self.inbox("coa")
        self.assertEqual(len(notices), 1)
        self.assertIn(f'Script task #{task_id} "Check the shop", assigned to iris, was not started: '
                      "The agent 'iris' has no Linux account yet (agi-iris).", notices[0])
        self.assertIn("check.sh was not run", notices[0])
        self.assertIn(f"agictl task update {task_id} --assignee <agent>", notices[0])

    def test_a_task_that_repeats_is_told_once(self):
        self.script("check.sh", "exit 0")
        task_id = self.add("check.sh", "--script-interval", "300")
        self.refuse("not_startable", "The system may not start programs as agi-iris.")
        self.assertTrue(self.run_due()["runs"][0]["agent_told"])
        self.assertFalse(self.run_due(task_id=task_id)["runs"][0]["agent_told"])
        self.assertEqual(self.task(task_id)["status"], "planned")
        self.assertEqual(len(self.inbox("coa")), 1)
        self.assertIn("The task repeats every 5 minutes", self.inbox("coa")[0])
        # The account is there again: the script runs, and a later failure is told to its agent.
        script_agent.account_problem.return_value = None
        self.assertTrue(self.run_due(task_id=task_id)["runs"][0]["success"])
        self.assertEqual(self.ran_as, ["agi-iris"])

    def test_an_assignee_that_is_no_agent(self):
        self.tasks("INSERT INTO tasks (title, assigned_to, status, due_date, task_kind, script_path) "
                   "VALUES ('Old', 'ghost', 'planned', datetime('now', '-1 minute'), 'script', 'check.sh')")
        self.script("check.sh", "exit 0")
        run = self.run_due(agent="ghost")["runs"][0]
        self.assertEqual((run["returncode"], run["told"]), (run_notices.NOT_RUN_RC, "coa"))
        self.assertEqual(self.ran_as, [])
        self.assertIn("assigned to ghost, was not started: 'ghost' is not an agent of this machine.",
                      self.inbox("coa")[0])

    def test_an_inactive_agent_s_tasks_wait(self):
        self.script("check.sh", f'touch "{self.out_file()}"')
        task_id = self.add("check.sh")
        self.set_agent("iris", "idle", 1)
        out = self.run_due()
        self.assertFalse(out["success"])
        self.assertEqual(out["error"], "'iris' is inactive. Its Script Tasks wait until it is active again.")
        self.assertEqual(self.task(task_id), {"status": "planned", "script_last_rc": None, "script_last_run_at": None})
        self.assertEqual((self.ran_as, self.alerts, self.inbox("iris"), self.inbox("coa")), ([], [], [], []))
        self.assertFalse(os.path.exists(self.out_file()))
        # Active again: it runs at the next pass.
        self.set_agent("iris", "idle", 0)
        self.assertTrue(self.run_due()["runs"][0]["success"])

    def test_a_script_task_is_given_to_an_agent(self):
        self.script("check.sh", "exit 0")
        for assignee in ("ghost", "watchdog"):
            out = self.answer(["task", "add", "Check", "--assignee", assignee, "--due-date", "now",
                               "--script-task", "--script-path", "check.sh"], caller="iris")
            self.assertFalse(out["success"], assignee)
            self.assertIn("is not an agent of this machine", out["error"])
        self.assertEqual(self.tasks("SELECT COUNT(*) FROM tasks")[0][0], 0)
        self.add("check.sh", assignee="otto", caller="coa")     # COA gives one to an agent


class TestAScriptThatLostARight(CommandCase):
    def test_it_fails_like_any_script_and_the_notice_says_whose_rights_it_has(self):
        self.script("old.sh", "echo 'cat: /srv/keys/settings: Permission denied' >&2; exit 1")
        task_id = self.add("old.sh")
        run = self.run_due()["runs"][0]
        self.assertEqual((run["success"], run["returncode"], run["agent_told"]), (False, 1, True))
        self.assertNotIn("told", run)
        self.assertEqual(self.task(task_id)["status"], "blocked")
        notice = self.inbox("iris")[0]
        self.assertIn("It ran as the Linux account agi-iris, with that account's rights.", notice)
        self.assertIn("Its output says access was refused. Scripts once ran as the system account.", notice)
        self.assertIn("change the script so that it works as agi-iris", notice)
        self.assertNotIn("/srv/keys", notice)
        self.assertIn("/srv/keys/settings: Permission denied", self.note(task_id))
        self.assertEqual(self.inbox("coa"), [])

    def test_another_failure_gets_the_account_and_not_the_hint(self):
        self.script("bad.sh", "echo 'no route to host' >&2; exit 4")
        self.add("bad.sh")
        self.run_due()
        notice = self.inbox("iris")[0]
        self.assertIn("It ran as the Linux account agi-iris", notice)
        self.assertNotIn("access was refused", notice)


# ── the texts ─────────────────────────────────────────────────────────────────

class TestTheNotices(unittest.TestCase):
    def test_output_that_says_access_was_refused(self):
        for text in ("bash: /etc/x: Permission denied", "rm: cannot remove 'a': Operation not permitted",
                     "PERMISSION DENIED"):
            self.assertTrue(run_notices.output_says_refused(text), text)
        for text in ("", None, "no route to host", "permission granted"):
            self.assertFalse(run_notices.output_says_refused(text), text)

    def test_a_script_that_was_not_started_names_no_account(self):
        text = run_notices.script_failed(3, "t", "gone.sh", run_notices.NOT_RUN_RC, account="agi-iris",
                                         access_refused=True, not_run="not_found: Script not found")
        self.assertNotIn("It ran as", text)
        self.assertNotIn("access was refused", text)

    def test_without_an_account_the_notice_is_what_it_was(self):
        self.assertNotIn("Linux account", run_notices.script_failed(3, "t", "s.sh", 2))

    def test_the_notice_to_coa(self):
        once = run_notices.script_not_startable(9, "Nightly  export", "export.sh", "iris", "It has no account.")
        self.assertEqual(once.splitlines()[0],
                         'Script task #9 "Nightly export", assigned to iris, was not started: It has no account.')
        self.assertIn("The task ran once. It is blocked now.", once)
        self.assertIn("agictl task cancel 9", once)
        self.assertIn("agictl task update 9 --status planned --due-date now", once)
        again = run_notices.script_not_startable(9, "t", "export.sh", "iris", "It has no account.",
                                                 recurring=True, interval_seconds=3600)
        self.assertIn("The task repeats every hour.", again)
        self.assertNotIn("--status planned", again)

    def test_every_command_the_notice_names_exists(self):
        if cli is None:
            self.skipTest("click not installed in this interpreter")
        task = cli.cli.commands["task"].commands
        self.assertIn("cancel", task)
        update = {name for param in task["update"].params for name in param.opts}
        self.assertTrue({"--assignee", "--status", "--due-date"} <= update)
        self.assertIn("list", cli.cli.commands["agent"].commands)


# ── what a machine needs for it: already there ────────────────────────────────

class TestWhatSetupWrites(unittest.TestCase):
    def setUp(self):
        self.setup = _read(SRC, "setup.sh")

    def test_the_system_account_may_start_commands_as_the_agents(self):
        rule = "${WATCHDOG_USER} ALL=(%agi_spawn, ${WATCHDOG_USER}) NOPASSWD: ALL"
        self.assertIn("\n" + rule + "\n", self.setup)
        # Written at the top level of the script: on an install and on every update.
        self.assertIn('\nwrite_sudoers "${SUDOERS_WATCHDOG}" <<EOF_SUDOERS', self.setup)
        self.assertIn("\nensure_spawn_group\n", self.setup)

    def test_the_group_holds_coa_and_every_subagent(self):
        body = self.setup[self.setup.index("ensure_spawn_group() {"):]
        body = body[:body.index("\n}\n")]
        self.assertIn('usermod -aG agi_spawn "${COA_USER}"', body)
        self.assertIn('usermod -aG agi_spawn "${_u}"', body)
        self.assertEqual(script_agent.SPAWN_GROUP, "agi_spawn")
        # A subagent that is approved later gets the group with its account.
        self.assertIn('"--groups", "agi_agents,agi_spawn"', _read(CORE_INFRA, "agictl", "cli.py"))

    def test_lifeline_calls_the_command_once_for_each_agent(self):
        lifeline = _read(CORE_INFRA, "lifeline.sh")
        self.assertIn('/usr/local/bin/agictl task run-due-scripts --agent "${_agent_name}"', lifeline)


if __name__ == "__main__":
    unittest.main()
