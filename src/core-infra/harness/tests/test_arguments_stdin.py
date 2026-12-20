"""What an agent runs is on no command line (state_security.md §1.7).

`sudo` writes every command line it runs to the system log, and the arguments
of a running command can be read by every account. So the harness starts
`agictl --arguments-stdin` and hands the arguments on standard input.

Held here:
- the record is read back whole, and a broken one is refused with none of it repeated;
- what follows the record is the command's own standard input;
- the real `agictl/cli.py`, started as a program, runs the command of the record;
- a stand-in `agictl` that writes down its command line and its standard input
  shows the one fixed word and nothing else, for a tool call, a script, a
  browser step and the harness's own calls;
- the code is read: one file of the harness starts a program, and its command
  line is fixed.

Run:  python -m unittest harness.tests.test_arguments_stdin   (from core-infra)
"""

from __future__ import annotations

import ast
import importlib.util
import json
import os
import pty
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)

import arguments_frame  # noqa: E402
from harness import agent_mailbox, agictl_call, live_call, project_skill_block  # noqa: E402

CLI = os.path.join(CORE_INFRA, "agictl", "cli.py")
HARNESS = os.path.join(CORE_INFRA, "harness")

# Arguments a shell, a JSON writer or a byte count could get wrong.
HARD = [
    "",
    "two words",
    'a "quoted" word and a \'single\' one',
    "$(touch run-by-mistake) `id` $HOME ; rm -rf * | & > <",
    "line one\nline two\r\nline three\ttab",
    "back\\slash and a ] bracket [ and a , comma",
    "é ü ß — 日本語 — العربية — 😀",
    "--an-option=that looks like one",
    "-",
    "x" * 300_000,
]
# Stands in for a key or a password in a tool call. An invented value.
SECRET = "Jo-Invented-Secret-9!"


def _have(*modules) -> bool:
    return all(importlib.util.find_spec(name) is not None for name in modules)


def _source(*parts) -> str:
    with open(os.path.join(CORE_INFRA, *parts), encoding="utf-8") as handle:
        return handle.read()


class Handed(unittest.TestCase):
    """Reads a record from a file, as `agictl` reads it from standard input."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="arguments_stdin_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        keep = arguments_frame._handed
        self.addCleanup(setattr, arguments_frame, "_handed", keep)
        arguments_frame._handed = False

    def opened(self, content: bytes) -> int:
        path = os.path.join(self.tmp, "standard-input")
        with open(path, "wb") as out:
            out.write(content)
        fd = os.open(path, os.O_RDONLY)
        self.addCleanup(os.close, fd)
        return fd

    def refusal(self, content: bytes) -> str:
        with self.assertRaises(arguments_frame.Malformed) as caught:
            arguments_frame.read(self.opened(content))
        self.assertFalse(arguments_frame.handed())
        return str(caught.exception)


class TestTheRecord(Handed):
    def test_every_argument_comes_back_as_it_was_written(self):
        self.assertEqual(arguments_frame.read(self.opened(arguments_frame.pack(HARD))), HARD)
        self.assertTrue(arguments_frame.handed())

    def test_no_arguments_is_a_record_too(self):
        self.assertEqual(arguments_frame.read(self.opened(arguments_frame.pack([]))), [])

    def test_the_record_is_plain_bytes_with_its_length_in_front(self):
        record = arguments_frame.pack(["task", "list"])
        header, body = record.split(b"\n", 1)
        self.assertEqual(header, b"agictl-arguments 1 " + str(len(body)).encode())
        self.assertEqual(json.loads(body), ["task", "list"])
        self.assertNotIn(b"\n", body)
        # Nothing but ASCII, whatever the arguments hold.
        arguments_frame.pack(HARD).decode("ascii")

    def test_what_follows_the_record_is_left_for_the_command(self):
        own = "The summary of a frame.\nSecond line, é.\n".encode("utf-8") + bytes(range(256))
        fd = self.opened(arguments_frame.pack(HARD) + own)
        self.assertEqual(arguments_frame.read(fd), HARD)
        rest = b""
        while True:
            part = os.read(fd, 65536)
            if not part:
                break
            rest += part
        self.assertEqual(rest, own)

    def test_a_programs_own_reader_gets_only_what_follows(self):
        # As in `agictl`: the record is taken from the file descriptor first, then the
        # command reads `sys.stdin` in the usual way and must find its own input whole.
        code = ("import sys, json; sys.path.insert(0, %r); import arguments_frame; "
                "given = arguments_frame.read(0); "
                "print(json.dumps([given, sys.stdin.read(), arguments_frame.handed()]))" % CORE_INFRA)
        own = "one line\nand é\n" * 20_000
        done = subprocess.run([sys.executable, "-c", code], capture_output=True, timeout=60,
                              input=arguments_frame.pack(HARD) + own.encode("utf-8"))
        self.assertEqual(done.returncode, 0, done.stderr[-400:])
        self.assertEqual(json.loads(done.stdout), [HARD, own, True])

    def test_an_argument_with_a_zero_byte_cannot_be_packed(self):
        with self.assertRaises(ValueError) as caught:
            arguments_frame.pack(["message", "send", SECRET + "\0tail"])
        self.assertNotIn(SECRET, str(caught.exception))


class TestABrokenRecordIsRefused(Handed):
    def test_and_none_of_it_is_repeated(self):
        whole = arguments_frame.pack(["system", "set-key", "exa", SECRET])
        body = json.dumps(["system", "set-key", "exa", SECRET]).encode()
        broken = {
            "nothing at all": b"",
            "the arguments as plain text": f"system set-key exa {SECRET}\n".encode(),
            "another mark": b"agictl-arguments 2 " + str(len(body)).encode() + b"\n" + body,
            "no length": b"agictl-arguments 1 \n" + body,
            "a length that is no number": b"agictl-arguments 1 -5\n" + body,
            "a header without an end": b"agictl-arguments 1 " + b"9" * 80,
            "shorter than its length says": whole[:-4],
            "more than the limit": b"agictl-arguments 1 " + str(arguments_frame.SIZE_MAX + 1).encode() + b"\n",
            "not JSON": b"agictl-arguments 1 5\n" + SECRET.encode()[:5],
            "not a list": b"agictl-arguments 1 " + str(len(json.dumps(SECRET))).encode() + b"\n"
                          + json.dumps(SECRET).encode(),
            "a list with a number in it": b"agictl-arguments 1 9\n" + b'["a", 12]',
            "a zero byte in an argument": b"agictl-arguments 1 10\n" + b'["a\\u0000b"]',
            "bytes that are not ASCII": b"agictl-arguments 1 6\n" + '["é"]'.encode("utf-8"),
        }
        for what, content in broken.items():
            with self.subTest(what):
                text = self.refusal(content)
                self.assertTrue(text)
                self.assertNotIn(SECRET, text)
                self.assertNotIn("set-key", text)

    def test_a_terminal_is_not_read(self):
        controller, terminal = pty.openpty()
        self.addCleanup(os.close, controller)
        self.addCleanup(os.close, terminal)
        with self.assertRaises(arguments_frame.Malformed) as caught:
            arguments_frame.read(terminal)
        self.assertIn("terminal", str(caught.exception))
        self.assertFalse(arguments_frame.handed())


@unittest.skipUnless(_have("click", "rich"), "click and rich are not in this Python")
class TestTheProgramReadsIt(unittest.TestCase):
    """`agictl/cli.py` started as a program, as the installed `agictl` starts it."""

    def started(self, handed: bytes):
        environment = dict(os.environ, PYTHONPATH=CORE_INFRA, PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run([sys.executable, CLI, arguments_frame.FLAG], input=handed,
                              capture_output=True, env=environment, timeout=120)

    def test_the_command_of_the_record_is_the_one_that_runs(self):
        done = self.started(arguments_frame.pack(["task", "add", "--help"]))
        self.assertEqual(done.returncode, 0, done.stderr[-600:])
        shown = done.stdout.decode()
        self.assertIn("task add", shown)
        self.assertIn("--project", shown)

    def test_the_version_is_answered_as_the_launcher_scripts_answer_it(self):
        # The launcher scripts answer --version and -V from their own command line,
        # which a cycle's call does not have: the program answers both itself.
        for word in ("--version", "-V"):
            done = self.started(arguments_frame.pack([word]))
            self.assertEqual(done.returncode, 0, done.stderr[-300:])
            self.assertRegex(done.stdout.decode().strip(), r"^agictl \S+$")

    def test_an_unknown_command_in_the_record_is_refused_as_from_a_command_line(self):
        done = self.started(arguments_frame.pack(["no-such-command", SECRET]))
        self.assertEqual(done.returncode, 2)
        self.assertIn("No such command", (done.stdout + done.stderr).decode())

    def test_a_broken_record_ends_with_one_line_that_repeats_nothing(self):
        for handed in (b"", f"system set-key exa {SECRET}\n".encode()):
            done = self.started(handed)
            self.assertEqual(done.returncode, 2)
            answer = json.loads(done.stdout.decode().strip())
            self.assertFalse(answer["success"])
            self.assertNotIn(SECRET, (done.stdout + done.stderr).decode())

    def test_the_record_is_read_before_the_caller_is_settled(self):
        # The caller check and the list of what watchdog may run as root must
        # see the real arguments, never the one fixed word.
        source = _source("agictl", "cli.py")
        read = source.index("sys.argv[1:] = arguments_frame.read(0)")
        settle = source.index("caller_identity.settle(")
        self.assertLess(read, settle)
        self.assertLess(settle, source.index("import agent_paths"))
        self.assertEqual(source.count("arguments_frame.read("), 1)


class StandIn(unittest.TestCase):
    """A program named `agictl`, first on the PATH, that writes down its
    command line and its standard input and answers `{}`."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="agictl_stand_in_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        # Reading a record back marks this process as one that was handed its arguments.
        self.addCleanup(setattr, arguments_frame, "_handed", arguments_frame._handed)
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        self.seen = os.path.join(self.tmp, "seen")
        os.makedirs(self.seen)
        path = os.path.join(self.bin, "agictl")
        with open(path, "w", encoding="utf-8") as out:
            out.write(
                f"#!{sys.executable}\n"
                "import json, os, sys\n"
                f"folder = {self.seen!r}\n"
                "number = len(os.listdir(folder)) // 2\n"
                "with open(os.path.join(folder, '%03d.argv' % number), 'w') as out:\n"
                "    json.dump(sys.argv[1:], out)\n"
                "with open(os.path.join(folder, '%03d.stdin' % number), 'wb') as out:\n"
                "    out.write(sys.stdin.buffer.read())\n"
                "print('{}')\n"
            )
        os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
        patched = mock.patch.dict(os.environ, {"PATH": self.bin + os.pathsep + os.environ.get("PATH", "")})
        patched.start()
        self.addCleanup(patched.stop)

    def calls(self) -> list:
        """Each call the stand-in got: (command line, arguments of the record, the rest of standard input)."""
        out = []
        for name in sorted(n for n in os.listdir(self.seen) if n.endswith(".argv")):
            with open(os.path.join(self.seen, name), encoding="utf-8") as handle:
                argv = json.load(handle)
            record = os.open(os.path.join(self.seen, name[:-5] + ".stdin"), os.O_RDONLY)
            try:
                arguments = arguments_frame.read(record)
                rest = b""
                while True:
                    part = os.read(record, 65536)
                    if not part:
                        break
                    rest += part
            finally:
                os.close(record)
            out.append((argv, arguments, rest))
        return out

    def one_call(self):
        calls = self.calls()
        self.assertEqual(len(calls), 1, calls)
        return calls[0]


class TestTheCommandLineOfTheHarness(StandIn):
    def test_the_command_line_is_one_fixed_word(self):
        done = agictl_call.run(HARD, timeout=60)
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "{}"))
        argv, arguments, rest = self.one_call()
        self.assertEqual(argv, [arguments_frame.FLAG])
        self.assertEqual(arguments, HARD)
        self.assertEqual(rest, b"")

    def test_the_commands_own_standard_input_follows_the_record(self):
        agictl_call.run(["cycle", "frames", "add", "--thread", "t-1"], input="A summary.\nSecond line, é.", timeout=60)
        argv, arguments, rest = self.one_call()
        self.assertEqual(argv, [arguments_frame.FLAG])
        self.assertEqual(arguments, ["cycle", "frames", "add", "--thread", "t-1"])
        self.assertEqual(rest.decode("utf-8"), "A summary.\nSecond line, é.")

    def test_the_harness_reads_of_its_own_go_the_same_way(self):
        agent_mailbox.load_received_unread("jo")
        agent_mailbox.load_registry("jo")
        project_skill_block.default_read(7)
        live_call.run_bridge(["turn", "--call", "c-1"], stdin='{"text": "' + SECRET + '"}', timeout=60)
        calls = self.calls()
        self.assertEqual([argv for argv, _, _ in calls], [[arguments_frame.FLAG]] * 4)
        self.assertEqual([arguments for _, arguments, _ in calls], [
            ["message", "received-unread", "--agent", "jo"],
            ["task", "triage-registry", "--agent", "jo"],
            ["project", "skill", "7", "--harness"],
            ["message", "call-bridge", "turn", "--call", "c-1"],
        ])
        self.assertIn(SECRET.encode(), calls[3][2])


@unittest.skipUnless(_have("langchain_core"), "langchain_core is not installed in this interpreter; "
                                              "the harness interpreter runs this class")
class TestAToolCallOfACycle(StandIn):
    """The real tools of the harness, with the stand-in for the command."""

    @classmethod
    def setUpClass(cls):
        from harness import agent_harness
        cls.harness = agent_harness

    def called(self, tool, command: str):
        answer = tool.func(command)
        self.assertEqual(answer.strip(), "{}", answer)
        argv, arguments, rest = self.one_call()
        self.assertEqual(argv, [arguments_frame.FLAG])
        self.assertEqual(rest, b"")
        return arguments

    def test_a_key_in_a_command(self):
        command = f"system set-key business_admin {shlex.quote(SECRET)} --email jo@example.com"
        self.assertEqual(self.called(self.harness.agictl_system, command),
                         ["system", "set-key", "business_admin", SECRET, "--email", "jo@example.com"])

    def test_a_script(self):
        script = f"export TOKEN={shlex.quote(SECRET)}\ncurl -s https://example.com/ | head -n 3\n"
        with mock.patch("privilege_guard.coa_autonomous_allowed", return_value=False):
            arguments = self.called(self.harness.agictl_execute, "bash " + shlex.quote(script))
        self.assertEqual(arguments, ["execute", "bash", script])

    def test_a_browser_step(self):
        steps = json.dumps([{"do": "fill", "selector": "#password", "value": SECRET},
                            {"do": "click", "selector": "button[type=submit]"}])
        command = f'browser run "https://example.com/login" --steps {shlex.quote(steps)}'
        self.assertEqual(self.called(self.harness.agictl_browser, command),
                         ["browser", "run", "https://example.com/login", "--steps", steps])

    def test_a_command_longer_than_a_command_line_can_be(self):
        # One argument on a Linux command line ends at 128 KiB.
        script = "echo " + "x" * 400_000
        with mock.patch("privilege_guard.coa_autonomous_allowed", return_value=False):
            arguments = self.called(self.harness.agictl_execute, "execute bash " + shlex.quote(script))
        self.assertEqual(arguments, ["execute", "bash", script])

    def test_a_call_of_the_harness_itself(self):
        self.harness._agictl_json(["task", "list", "--status", "in_progress"])
        argv, arguments, _ = self.one_call()
        self.assertEqual(argv, [arguments_frame.FLAG])
        self.assertEqual(arguments, ["task", "list", "--status", "in_progress"])


class TestTheCodeIsRead(unittest.TestCase):
    """No file of the harness builds a command line from what an agent wrote."""

    STARTS = {("subprocess", name) for name in ("run", "Popen", "call", "check_call", "check_output",
                                                "getoutput", "getstatusoutput")}
    STARTS |= {("os", name) for name in ("system", "popen", "execv", "execve", "execvp", "execvpe", "execl",
                                         "execle", "execlp", "posix_spawn", "posix_spawnp", "spawnv",
                                         "spawnve", "spawnvp", "spawnl", "spawnlp", "fork", "forkpty")}
    STARTS |= {("pty", "spawn"), ("asyncio", "create_subprocess_exec"), ("asyncio", "create_subprocess_shell")}

    def harness_files(self) -> list:
        found = []
        for folder, folders, names in os.walk(HARNESS):
            folders[:] = [name for name in folders if name not in ("tests", "__pycache__")]
            found += [os.path.join(folder, name) for name in names if name.endswith(".py")]
        self.assertGreater(len(found), 20)
        return found

    def starts_in(self, path: str) -> list:
        with open(path, encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
        found = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                    and isinstance(node.func.value, ast.Name) \
                    and (node.func.value.id, node.func.attr) in self.STARTS:
                found.append(node)
            if isinstance(node, ast.ImportFrom) and node.module in ("subprocess", "os", "pty"):
                for alias in node.names:
                    if (node.module, alias.name) in self.STARTS:
                        found.append(node)
        return found

    def test_one_file_of_the_harness_starts_a_program(self):
        starting = sorted(os.path.relpath(path, HARNESS) for path in self.harness_files() if self.starts_in(path))
        self.assertEqual(starting, ["agictl_call.py"],
                         "the harness starts `agictl` through harness/agictl_call.py only: "
                         "a command line built anywhere else is written to the system log")

    def test_its_command_line_is_fixed(self):
        path = os.path.join(HARNESS, "agictl_call.py")
        starts = self.starts_in(path)
        self.assertEqual(len(starts), 1)
        self.assertEqual(ast.unparse(starts[0].args[0]), "list(COMMAND_LINE)")
        self.assertNotIn("shell", [keyword.arg for keyword in starts[0].keywords])
        assigned = [node for node in ast.parse(_source("harness", "agictl_call.py")).body
                    if isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) == "COMMAND_LINE"]
        self.assertEqual(len(assigned), 1)
        self.assertEqual(ast.unparse(assigned[0].value), "(PROGRAM, arguments_frame.FLAG)")
        self.assertEqual(agictl_call.COMMAND_LINE, ("agictl", "--arguments-stdin"))

    def test_no_other_file_writes_the_program_name_into_a_list(self):
        found = []
        for path in self.harness_files():
            with open(path, encoding="utf-8") as handle:
                for number, line in enumerate(handle, 1):
                    if '"agictl",' in line or "'agictl'," in line or '["agictl"' in line:
                        found.append((os.path.relpath(path, HARNESS), line.strip()))
        # The one line: what a test's stand-in is given in place of the program.
        self.assertEqual(found, [("agent_mailbox.py", 'raw = runner(["agictl", *arguments])')])

    def test_the_second_mechanism_is_gone(self):
        self.assertFalse(os.path.exists(os.path.join(HARNESS, "secret_args.py")))
        for path in self.harness_files():
            with open(path, encoding="utf-8") as handle:
                self.assertNotIn("secret_args", handle.read(), path)

    def test_the_word_is_one_text_in_one_place(self):
        # The harness and the command take the word from the same file.
        for parts in (("harness", "agictl_call.py"), ("agictl", "cli.py")):
            self.assertNotIn("--arguments-stdin", _source(*parts).replace("agictl --arguments-stdin", ""), parts)
        self.assertEqual(arguments_frame.FLAG, "--arguments-stdin")

    def test_the_shared_file_is_installed_with_the_command(self):
        setup = _source("..", "setup.sh")
        listed = setup[setup.index("_VERSA_LIB_SHARED_PY=("):]
        self.assertIn("arguments_frame.py", listed[:listed.index(")")])


class TestTheWrapperLooksAtNoArgument(unittest.TestCase):
    """The wrapper sees `--arguments-stdin` and nothing of the call, so nothing
    it does may depend on what is asked."""

    def test_the_arguments_are_passed_on_and_read_for_the_version_only(self):
        wrapper = _source("bin", "agictl-wrapper")
        lines = [line.strip() for line in wrapper.splitlines() if '"$@"' in line]
        self.assertEqual(lines, ['for _arg in "$@"; do',
                                 'exec "${REAL_BINARY}" "$@"',
                                 'exec sudo -u "${_WD_USER}" "${REAL_BINARY}" "$@"'])
        version_loop = wrapper[wrapper.index('for _arg in "$@"; do'):wrapper.index("# Determine if the caller")]
        self.assertIn("--version|-V)", version_loop)
        for gone in ('"ide"', "rm -f", "$1", "$2", "$*"):
            self.assertNotIn(gone, wrapper.replace(version_loop, ""), gone)

    @unittest.skipUnless(_have("click", "rich"), "click and rich are not in this Python")
    @unittest.skipIf(os.geteuid() == 0, "root can delete the file itself")
    def test_agictl_removes_the_ide_door_as_coas_account(self):
        # The door is in COA's own folder: the system account cannot delete there.
        from pathlib import Path
        from agictl import ide_cli
        tmp = tempfile.mkdtemp(prefix="ide_door_")
        self.addCleanup(shutil.rmtree, tmp, True)
        door = Path(tmp) / "AGENTS.md"
        door.write_text("door")
        os.chmod(tmp, 0o555)
        self.addCleanup(os.chmod, tmp, 0o755)
        started = []

        def coas_account(command, **_options):
            started.append(command)
            os.chmod(tmp, 0o755)
            os.remove(command[-1])
            return subprocess.CompletedProcess(command, 0, b"", b"")

        nowhere = Path(tmp) / "not-there"
        with mock.patch.object(ide_cli, "IDE_FILE", nowhere), mock.patch.object(ide_cli, "AGENTS_STRAY", nowhere), \
                mock.patch.object(ide_cli, "AGENTS_DOOR", door), \
                mock.patch.object(ide_cli.system_accounts, "coa_user", lambda: "coa"):
            with mock.patch.object(ide_cli.subprocess, "run", coas_account):
                self.assertIsNone(ide_cli._remove_ide_session_files())
            self.assertEqual(started, [["sudo", "-n", "-u", "coa", "rm", "-f", "--", str(door)]])
            self.assertFalse(door.exists())
            # When that fails too, the command says which file is left.
            door.write_text("door")
            os.chmod(tmp, 0o555)
            with mock.patch.object(ide_cli.subprocess, "run",
                                   lambda command, **_o: subprocess.CompletedProcess(command, 1, b"", b"")):
                self.assertIn(str(door), ide_cli._remove_ide_session_files() or "")


if __name__ == "__main__":
    unittest.main()
