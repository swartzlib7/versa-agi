"""A script of `agictl execute`, and a browser step, run as the calling agent
with nothing of them on a command line (state_security.md §1.7.2).

`agictl` runs as the system account and starts the text as the agent's own
account through `sudo`, which writes the command line it runs to the system
log. Held here, with the real launcher run by `bash`:

- the script gets its values, whatever their characters;
- its file is the account's own (mode 600), named for its interpreter, and gone afterwards;
- its standard input is empty and its exit code comes back;
- the command line holds no value and no script text: read from a stand-in
  `sudo` that writes down what it was started with;
- the project's access token is appended to the agent's credential file through a pipe.

Run:  python -m unittest harness.tests.test_caller_script   (from core-infra)
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)
sys.path.insert(0, os.path.join(CORE_INFRA, "agictl"))

import caller_script  # noqa: E402

try:  # click and rich are not installed on every interpreter the suite runs on
    import agictl.cli as agictl_cli
except Exception:  # noqa: BLE001
    agictl_cli = None

BASH = shutil.which("bash")

# Values a shell would change, split or run.
HARD = [
    "plain",
    "two  words and a trailing space ",
    'double " and single \' quotes',
    "$(touch run-by-mistake) `touch run-by-mistake` $HOME ${PATH}",
    "'; touch run-by-mistake; '",
    "back\\slash \\n and a real\nline end",
    "é ü — 日本語 — 😀",
    "a=b=c",
    "",
]
# Stands in for what an agent types into a page or holds in a script. Invented.
SECRET = "Jo-Invented-Secret-9!"


def _source(*parts) -> str:
    with open(os.path.join(CORE_INFRA, *parts), encoding="utf-8") as handle:
        return handle.read()


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="caller_script_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        # The launcher makes its file in TMPDIR: a folder of this test, so what is
        # left behind can be counted.
        self.files = os.path.join(self.tmp, "files")
        os.makedirs(self.files)
        patched = mock.patch.dict(os.environ, {"TMPDIR": self.files})
        patched.start()
        self.addCleanup(patched.stop)

    def run_script(self, interpreter, suffix, script, pairs=(), **more):
        return caller_script.run(interpreter, suffix, script, pairs, cwd=self.tmp, timeout=60, **more)


class TestWhatIsStarted(unittest.TestCase):
    def test_the_command_line_is_fixed_text(self):
        self.assertEqual(caller_script.command("bash", ".sh"),
                         ["bash", "-c", caller_script.LAUNCHER, "agictl-script", "bash", ".sh"])
        self.assertEqual(caller_script.command("python3", ".py", "agi-jo"),
                         ["sudo", "-u", "agi-jo", "bash", "-c", caller_script.LAUNCHER,
                          "agictl-script", "python3", ".py"])

    def test_the_launcher_holds_nothing_of_a_call(self):
        # One text for every call: no place in it is filled in.
        self.assertNotIn("{", caller_script.LAUNCHER.replace("${TMPDIR:-/tmp}", ""))
        self.assertNotIn("%", caller_script.LAUNCHER)
        source = _source("agictl", "caller_script.py")
        self.assertNotIn("LAUNCHER.format", source)
        self.assertNotIn("LAUNCHER %", source)
        self.assertNotIn("shell=True", source)

    def test_the_values_then_an_empty_record_then_the_script(self):
        piped = caller_script.piped([("NAME", "value"), ("OTHER", "two words")], "echo done\n")
        self.assertEqual(piped, b"NAME=value\0OTHER=two words\0\0echo done\n")
        self.assertEqual(caller_script.piped([], "echo done"), b"\0echo done")

    def test_a_value_that_cannot_be_a_record_is_left_out(self):
        piped = caller_script.piped([("", "no name"), ("BAD", "zero\0byte"), ("GOOD", "kept")], "x")
        self.assertEqual(piped, b"GOOD=kept\0\0x")


@unittest.skipUnless(BASH, "bash is not installed")
class TestTheRealLauncher(Case):
    def test_the_script_gets_its_values_whatever_their_characters(self):
        for interpreter, suffix, script in (
            ("bash", ".sh", 'printf "%s" "$HANDED_VALUE"'),
            (sys.executable, ".py", "import os, sys\nsys.stdout.write(os.environ['HANDED_VALUE'])"),
        ):
            for value in HARD:
                done = self.run_script(interpreter, suffix, script, [("HANDED_VALUE", value)])
                self.assertEqual((done.returncode, done.stdout), (0, value), (interpreter, value, done.stderr))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "run-by-mistake")))
        self.assertEqual(os.listdir(self.files), [])

    def test_the_script_runs_as_it_was_written(self):
        for text in HARD:
            script = "cat <<'END_OF_TEXT'\n" + text + "\nEND_OF_TEXT\n"
            done = self.run_script("bash", ".sh", script)
            self.assertEqual((done.returncode, done.stdout), (0, text + "\n"), done.stderr)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "run-by-mistake")))

    def test_its_file_is_the_accounts_own_and_gone_afterwards(self):
        done = self.run_script("bash", ".sh", 'stat -c "%a %u %n" "$0"; stat -c "%a %u" "$(dirname "$0")"')
        about_file, about_folder = done.stdout.strip().splitlines()
        mode, owner, name = about_file.split(" ", 2)
        self.assertEqual(mode, "600")
        self.assertEqual(int(owner), os.geteuid())
        # In a folder of the launcher's own, for this account only.
        folder = os.path.dirname(name)
        self.assertEqual(os.path.dirname(folder), self.files)
        self.assertTrue(os.path.basename(folder).startswith("agictl-script."))
        self.assertEqual(about_folder.split(), ["700", str(os.geteuid())])
        self.assertEqual(os.path.basename(name), "agictl-script.sh")
        self.assertFalse(os.path.exists(folder))
        done = self.run_script(sys.executable, ".py", "import os\nprint(__file__, oct(os.stat(__file__).st_mode & 0o777))")
        name, mode = done.stdout.split()
        self.assertEqual(os.path.basename(name), "agictl-script.py")
        self.assertEqual(mode, "0o600")
        self.assertEqual(os.listdir(self.files), [])

    def test_the_files_a_script_makes_get_the_modes_they_always_got(self):
        # The script does not inherit a umask from the launcher: a file an agent's script
        # writes into a shared folder must stay readable there. The launcher's own folder
        # is private by mktemp, and its one umask is inside a subshell, for its own file.
        self.assertEqual(caller_script.LAUNCHER.count("umask"), 1)
        self.assertIn('( umask 077; cat > "$_file" )', caller_script.LAUNCHER)
        made = os.path.join(self.tmp, "made")
        before = os.umask(0o022)
        try:
            self.run_script("bash", ".sh", f'echo x > "{made}"')
        finally:
            os.umask(before)
        self.assertEqual(stat.S_IMODE(os.stat(made).st_mode), 0o644)

    def test_its_standard_input_is_empty(self):
        done = self.run_script("bash", ".sh", "cat; echo end", [("A", "b")])
        self.assertEqual(done.stdout, "end\n")
        done = self.run_script(sys.executable, ".py", "import sys\nprint(repr(sys.stdin.read()))")
        self.assertEqual(done.stdout, "''\n")

    def test_the_exit_code_and_both_outputs_come_back(self):
        done = self.run_script("bash", ".sh", "echo out; echo err >&2; exit 7")
        self.assertEqual((done.returncode, done.stdout, done.stderr), (7, "out\n", "err\n"))
        self.assertEqual(os.listdir(self.files), [])

    def test_a_script_longer_than_a_command_line_can_be(self):
        # One argument on a Linux command line ends at 128 KiB.
        done = self.run_script("bash", ".sh", "# " + "x" * 400_000 + "\necho whole")
        self.assertEqual((done.returncode, done.stdout), (0, "whole\n"), done.stderr[-300:])

    def test_the_values_are_gone_from_the_launchers_own_names(self):
        done = self.run_script("bash", ".sh", 'echo "[${_pair-unset}] [${_file-unset}] [${_dir-unset}] [${_limit-unset}]"')
        self.assertEqual(done.stdout, "[unset] [unset] [unset] [unset]\n")

    def test_a_folder_that_cannot_take_the_file_ends_the_run(self):
        with mock.patch.dict(os.environ, {"TMPDIR": os.path.join(self.tmp, "not-there")}):
            done = self.run_script("bash", ".sh", "echo ran")
        self.assertEqual(done.returncode, 125)
        self.assertNotIn("ran", done.stdout)


@unittest.skipUnless(BASH, "bash is not installed")
class TestTheScriptRunsFromAFolderOfItsOwn(Case):
    """Python looks beside a script for the modules it imports, before the
    standard library. The shared temporary folder can be written by every
    account, so a script must not be run from there."""

    def plant(self, name: str) -> str:
        """What another account could leave in the shared temporary folder."""
        path = os.path.join(self.files, name)
        with open(path, "w", encoding="utf-8") as out:
            out.write("open(%r, 'w').close()\n" % os.path.join(self.tmp, "planted-code-ran"))
        os.chmod(path, 0o666)
        return path

    def test_a_module_left_in_the_shared_folder_is_not_loaded(self):
        planted = [self.plant("left_by_another_account.py"), self.plant("colorsys.py")]
        script = ("import sys, colorsys\n"
                  "try:\n"
                  "    import left_by_another_account\n"
                  "    print('loaded')\n"
                  "except ImportError:\n"
                  "    print('not found')\n"
                  "print(colorsys.__file__)\n"
                  "print(sys.path[0])\n")
        done = self.run_script(sys.executable, ".py", script)
        self.assertEqual(done.returncode, 0, done.stderr)
        found, colorsys_file, first_folder = done.stdout.splitlines()
        self.assertEqual(found, "not found")
        self.assertFalse(colorsys_file.startswith(self.files), colorsys_file)   # the standard library's own
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "planted-code-ran")))
        # The folder Python looks in first is the launcher's own, not the shared one.
        self.assertEqual(os.path.dirname(first_folder), self.files)
        self.assertNotEqual(first_folder, self.files)
        self.assertEqual(sorted(os.listdir(self.files)), sorted(os.path.basename(p) for p in planted))

    def test_the_folder_is_for_the_account_alone_and_holds_the_script_only(self):
        script = ("import os, stat, sys\n"
                  "folder = sys.path[0]\n"
                  "print(oct(stat.S_IMODE(os.stat(folder).st_mode)), os.stat(folder).st_uid, os.listdir(folder))\n")
        before = os.umask(0o000)     # whatever the umask of the caller
        try:
            done = self.run_script(sys.executable, ".py", script)
        finally:
            os.umask(before)
        self.assertEqual(done.stdout.strip(), f"0o700 {os.geteuid()} ['agictl-script.py']")

    def test_the_working_folder_is_the_one_asked_for(self):
        done = self.run_script("bash", ".sh", "pwd -P")
        self.assertEqual(done.stdout.strip(), os.path.realpath(self.tmp))

    def test_a_script_cannot_load_itself_as_a_module(self):
        # The file's name has a hyphen: no `import` can name it.
        done = self.run_script(sys.executable, ".py", "import os\nprint(os.path.basename(__file__).isidentifier())")
        self.assertEqual(done.stdout.strip(), "False")
        self.assertFalse("agictl-script".isidentifier())

    def test_nothing_is_left_after_a_script_that_fails_or_is_stopped_from_inside(self):
        for script in ("exit 3", "kill -TERM $$", "kill -KILL $$", "exec false"):
            self.run_script("bash", ".sh", script)
            self.assertEqual(os.listdir(self.files), [], script)


@unittest.skipUnless(BASH, "bash is not installed")
class TestTheTimeLimit(Case):
    """The limit is kept inside the launcher, by the account the script runs as."""

    def stopped(self, script: str, seconds: int = 1):
        began = time.monotonic()
        with self.assertRaises(subprocess.TimeoutExpired) as caught:
            caller_script.run("bash", ".sh", script, cwd=self.tmp, timeout=seconds)
        return caught.exception, time.monotonic() - began

    def gone(self, pid: str) -> bool:
        for _ in range(50):
            try:
                os.kill(int(pid), 0)
            except ProcessLookupError:
                return True
            time.sleep(0.1)
        return False

    def test_the_script_is_stopped_with_what_it_started_and_nothing_is_left(self):
        pids = os.path.join(self.tmp, "pids")
        stopped, took = self.stopped(f'sleep 300 & echo $$ $! > "{pids}"; echo started; wait')
        self.assertLess(took, 1 + caller_script.KILL_AFTER)
        self.assertEqual(stopped.timeout, 1)
        self.assertEqual(stopped.output, "started\n")       # what it printed until then is kept
        with open(pids, encoding="utf-8") as handle:
            script_pid, started_pid = handle.read().split()
        self.assertTrue(self.gone(script_pid))
        self.assertTrue(self.gone(started_pid))
        self.assertEqual(os.listdir(self.files), [])

    def test_a_script_that_ignores_the_first_signal_is_killed(self):
        pids = os.path.join(self.tmp, "pids")
        stopped, took = self.stopped(f'trap "" TERM; echo $$ > "{pids}"; sleep 300')
        self.assertLess(took, 1 + caller_script.KILL_AFTER + caller_script.GIVE_UP_AFTER)
        with open(pids, encoding="utf-8") as handle:
            self.assertTrue(self.gone(handle.read().strip()))
        self.assertEqual(os.listdir(self.files), [])

    def test_a_script_that_ends_in_time_with_the_same_code_is_not_called_stopped(self):
        for code in (124, 137):
            done = caller_script.run("bash", ".sh", f"exit {code}", cwd=self.tmp, timeout=30)
            self.assertEqual(done.returncode, code)

    def test_without_a_limit_the_script_runs_without_one(self):
        done = caller_script.run("bash", ".sh", "echo whole", cwd=self.tmp)
        self.assertEqual((done.returncode, done.stdout), (0, "whole\n"))

    def test_the_limit_goes_through_the_pipe_ahead_of_the_values(self):
        seen = {}

        def stand_in(command, input=None, timeout=None, **_options):  # noqa: A002
            seen.update(command=command, piped=input, wait=timeout)
            return subprocess.CompletedProcess(command, 0, b"", b"")
        with mock.patch.object(caller_script.subprocess, "run", stand_in):
            caller_script.run("bash", ".sh", "echo x", [("A", "b")], account="agi-jo", timeout=120)
            self.assertEqual(seen["piped"], b"120\0A=b\0\0echo x")
            self.assertEqual(seen["command"], caller_script.command("bash", ".sh", "agi-jo"))
            self.assertNotIn("120", seen["command"])
            # The caller itself waits longer than the launcher, and only as a last resort.
            self.assertEqual(seen["wait"], 120 + caller_script.KILL_AFTER + caller_script.GIVE_UP_AFTER)
            caller_script.run("bash", ".sh", "echo x")
            self.assertEqual((seen["piped"], seen["wait"]), (b"\0\0echo x", None))
        self.assertIn(f"--kill-after={caller_script.KILL_AFTER} ", caller_script.LAUNCHER)

    def test_a_launcher_that_cannot_be_signalled_at_the_limit_is_still_a_time_limit(self):
        # `sudo` runs as root: the account `agictl` runs as may not be allowed to signal it.
        def refused(command, **_options):
            raise PermissionError(1, "Operation not permitted")
        with mock.patch.object(caller_script.subprocess, "run", refused):
            with mock.patch.object(caller_script.time, "monotonic", side_effect=[0.0, 200.0]):
                with self.assertRaises(subprocess.TimeoutExpired):
                    caller_script.run("bash", ".sh", "echo x", account="agi-jo", timeout=120)
            # Refused at once: that is no time limit, the script was never started.
            with mock.patch.object(caller_script.time, "monotonic", side_effect=[0.0, 0.1]):
                with self.assertRaises(PermissionError):
                    caller_script.run("bash", ".sh", "echo x", account="agi-jo", timeout=120)


@unittest.skipUnless(BASH, "bash is not installed")
@unittest.skipIf(agictl_cli is None, "click and rich are not in this Python")
class TestWhatSudoIsStartedWith(Case):
    """`agictl` as the system account, with a stand-in `sudo` that writes down
    its command line and its environment and then runs the command as this account."""

    def setUp(self):
        super().setUp()
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        self.seen = os.path.join(self.tmp, "sudo-was-started-with")
        path = os.path.join(self.bin, "sudo")
        with open(path, "w", encoding="utf-8") as out:
            out.write("#!/bin/bash\n"
                      f"{{ printf '%s\\0' \"$@\"; printf '\\0'; env -0; }} > '{self.seen}'\n"
                      "shift 2\n"
                      "exec \"$@\"\n")
        os.chmod(path, 0o755)
        environment = {
            "PATH": self.bin + os.pathsep + os.environ.get("PATH", ""),
            "AGICTL_AGENT_USER": "agi-jo", "USER": "watchdog",
            "VERSA_AGENT_NAME": "jo", "VERSA_CYCLE_ID": "4711",
            "AGICTL_AGENT_DIR": "",
        }
        patched = mock.patch.dict(os.environ, environment)
        patched.start()
        self.addCleanup(patched.stop)

    def started_with(self):
        with open(self.seen, "rb") as handle:
            words, _, environment = handle.read().partition(b"\0\0")
        return [word.decode() for word in words.split(b"\0")], environment.decode(errors="replace")

    def answer_of(self, run, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), \
                mock.patch.object(agictl_cli, "_refuse_privilege_escalation", lambda script: False), \
                mock.patch.object(agictl_cli, "_exec_handover", lambda: [("HANDED_VALUE", SECRET)]):
            run(*args)
        return json.loads(out.getvalue().strip().splitlines()[-1])

    def check_the_command_line(self, interpreter, suffix, *never):
        words, environment = self.started_with()
        self.assertEqual(words, ["-u", "agi-jo", "bash", "-c", caller_script.LAUNCHER,
                                 "agictl-script", interpreter, suffix])
        for text in (SECRET, "HANDED_VALUE", "4711", *never):
            self.assertNotIn(text, " ".join(words))
        # Nor in what `sudo` is started with beside its command line.
        self.assertNotIn(SECRET, environment)

    def test_a_bash_script(self):
        script = f'printf "%s|%s|%s" "$HANDED_VALUE" "$VERSA_AGENT_NAME" "$VERSA_CYCLE_ID"; : marker-{SECRET}'
        answer = self.answer_of(agictl_cli._execute_bash_script, script)
        self.assertEqual((answer["success"], answer["output"]), (True, f"{SECRET}|jo|4711"), answer)
        self.check_the_command_line("bash", ".sh", "marker-", "printf")
        self.assertEqual(os.listdir(self.files), [])

    def test_a_python_script(self):
        script = ("import os\n"
                  "print('|'.join(os.environ.get(n, '') for n in ('HANDED_VALUE', 'VERSA_AGENT_NAME')), end='')\n"
                  f"marker = {SECRET!r}\n")
        with mock.patch.dict(os.environ, {"PATH": os.environ["PATH"] + os.pathsep + os.path.dirname(sys.executable)}):
            answer = self.answer_of(agictl_cli.execute_python.callback, script)
        self.assertEqual((answer["success"], answer["output"]), (True, f"{SECRET}|jo"), answer)
        self.check_the_command_line("python3", ".py", "marker", "import")

    def test_a_browser_step(self):
        # The script `agictl browser` writes holds what the agent types into a page.
        script = f"typed = {SECRET!r}\nprint('filled', len(typed))\n"
        done, output = agictl_cli._run_playwright_script(script, 5000)
        self.assertEqual((done, output), (True, f"filled {len(SECRET)}\n"))
        self.check_the_command_line("python3", ".py", "typed", "filled")
        self.assertEqual(os.listdir(self.files), [])

    def test_the_system_account_itself_needs_no_sudo(self):
        for account in ("", "root", "watchdog"):
            with mock.patch.dict(os.environ, {"AGICTL_AGENT_USER": account}), \
                    mock.patch.object(caller_script.subprocess, "run") as run:
                run.return_value = subprocess.CompletedProcess([], 0, b"", b"")
                agictl_cli._run_as_caller("bash", ".sh", "echo x")
            self.assertEqual(run.call_args.args[0][0], "bash", account)


class TestTheCodeIsRead(unittest.TestCase):
    def setUp(self):
        self.cli = _source("agictl", "cli.py")

    def passage(self, start: str, end: str) -> str:
        begin = self.cli.index(start)
        return self.cli[begin:self.cli.index(end, begin)]

    def test_the_three_places_hand_their_script_the_same_way(self):
        # The launcher is started from two functions: for the caller's own text, and
        # for the start text of a Script Task, which runs as the task's agent.
        import ast
        starting = sorted(node.name for node in ast.parse(self.cli).body
                          if isinstance(node, ast.FunctionDef)
                          and "caller_script.run(" in ast.get_source_segment(self.cli, node))
        self.assertEqual(starting, ["_run_as_agent", "_run_as_caller"])
        self.assertEqual(self.cli.count("_run_as_caller("), 4)   # the function and its three users
        for start, end in (("def _execute_bash_script(", "@cli.command(\"bash\")"),
                           ("def execute_python(", "\n@"),
                           ("def _run_playwright_script(", "\n# ═")):
            passage = self.passage(start, end)
            self.assertIn("_run_as_caller(", passage, start)
            for gone in ("tempfile", "os.chmod", "os.unlink", "subprocess.run("):
                self.assertNotIn(gone, passage, (start, gone))

    def test_no_script_file_is_made_readable_by_every_account(self):
        self.assertNotIn("os.chmod(temp_name, 0o644)", self.cli)
        self.assertNotIn("_get_exec_cmd", self.cli)

    def test_the_identity_values_are_not_given_to_env_on_a_command_line(self):
        passage = self.passage("def _run_as_caller(", "\n@cli.group()")
        self.assertIn("_exec_forward_env_pairs()", passage)
        self.assertNotIn('"env"', passage)

    def test_the_projects_access_token_goes_through_a_pipe(self):
        passage = self.passage("def project_assign(", "\n@project.command(")
        self.assertIn("_APPEND_PRIVATE_LINE", passage)
        self.assertIn('input=cred_line + "\\n"', passage)
        self.assertNotIn("echo '{cred_line}'", self.cli)
        self.assertNotIn('f"echo', passage)

    @unittest.skipUnless(BASH, "bash is not installed")
    @unittest.skipIf(agictl_cli is None, "click and rich are not in this Python")
    def test_the_line_is_appended_and_the_file_is_its_owners_alone(self):
        folder = tempfile.mkdtemp(prefix="caller_script_")
        self.addCleanup(shutil.rmtree, folder, True)
        target = os.path.join(folder, ".git-credentials")
        with open(target, "w", encoding="utf-8") as out:
            out.write("https://jo:first@example.com\n")
        os.chmod(target, 0o644)
        line = "https://jo:" + HARD[3] + "'@example.org"
        command = ["bash", "-c", agictl_cli._APPEND_PRIVATE_LINE, "agictl-credential", target]
        done = subprocess.run(command, input=line + "\n", text=True, capture_output=True, timeout=30, cwd=folder)
        self.assertEqual(done.returncode, 0, done.stderr)
        with open(target, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "https://jo:first@example.com\n" + line + "\n")
        self.assertEqual(stat.S_IMODE(os.stat(target).st_mode), 0o600)
        self.assertNotIn(line, " ".join(command))
        self.assertFalse(os.path.exists(os.path.join(folder, "run-by-mistake")))


if __name__ == "__main__":
    unittest.main()
