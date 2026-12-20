"""An agent's own sign-in to Versa - Business Admin (state_versa_business_admin.md §11).

What must hold:
  - one agent cannot obtain another's values by any command;
  - no command prints the password;
  - nothing lands on a command line.

Stand-in files only: a key-file folder, an agents.db and a settings file in a
temporary folder. Nothing of an installed system is read or written.

Run:  cd core-infra
      python3 -m unittest harness.tests.test_business_admin_sign_in
"""

from __future__ import annotations

import contextlib
import getpass
import io
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.dirname(CORE_INFRA)
sys.path.insert(0, CORE_INFRA)
sys.path.insert(0, os.path.join(CORE_INFRA, "agictl"))

import agent_paths  # noqa: E402
import business_admin_sign_in as signin  # noqa: E402
import caller_script  # noqa: E402

try:  # click and rich are not installed on every interpreter the suite runs on
    from click.testing import CliRunner
    import agictl.cli as agictl_cli
except Exception:  # noqa: BLE001
    CliRunner = agictl_cli = None

BASH = shutil.which("bash")

# Passwords a shell would change, cut or run if one step forgot to quote.
HARD = [
    "Abc123!x",
    "a b'c\"d$e`f\\g;h&i|j*k!~#%(){}[]<>?",
    "  space at both ends  ",
    "pä55wörd-ключ-密码",
    "$(touch run-by-mistake)",
    "'; touch run-by-mistake; '",
    "-n",
    "=x=y=",
    "$HOME ${PATH} \\n",
]
SECRET = "Zx9!secret-Value-7"


def _read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as fh:
        return fh.read()


class Case(unittest.TestCase):
    """A stand-in machine: COA and two subagents, `jo` and `joan` (one name starts the other)."""

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.tmp = self._dir.name
        self.etc = os.path.join(self.tmp, "etc")
        os.makedirs(os.path.join(self.etc, "agents"))
        self.db = os.path.join(self.tmp, "agents.db")
        conn = sqlite3.connect(self.db)
        conn.execute("CREATE TABLE agents (name TEXT, os_user TEXT, workspace TEXT)")
        conn.executemany("INSERT INTO agents VALUES (?, ?, '')",
                         [("coa", "coa"), ("jo", "agi-jo"), ("joan", "agi-joan"),
                          ("watchdog", "watchdog")])
        conn.commit()
        conn.close()
        for name, text in (("coa", "GEMINI_API_KEY=stand-in\nTZ=UTC\n"), ("jo", "TZ=UTC\n")):
            with open(agent_paths.env_file(name, self.etc), "w", encoding="utf-8") as fh:
                fh.write(text)
        self.ini = os.path.join(self.tmp, "setup.ini")
        with open(self.ini, "w", encoding="utf-8") as fh:
            fh.write("[features]\nbusiness_admin=true\n\n[business_admin]\n# the address\nurl=\n")
        env = patch.dict(os.environ, {"VERSA_ETC_DIR": self.etc})
        env.start()
        self.addCleanup(env.stop)
        for name in ("AGICTL_AGENT_USER", "VERSA_AGENT_NAME", "SUDO_USER"):
            os.environ.pop(name, None)

    def file_of(self, name):
        return _read(agent_paths.env_file(name, self.etc))


class TestValues(unittest.TestCase):
    def test_the_address_is_checked_as_business_admin_checks_it(self):
        for good in ("http://localhost:3200", "https://admin.example.com",
                     "http://192.0.2.7:8080", "https://admin.example.com:443"):
            self.assertEqual(signin.address_error(good), "", good)
        for bad in ("localhost:3200", "ftp://admin.example.com", "https://",
                    "https://jo:pw@admin.example.com", "https://jo@admin.example.com",
                    "https://admin.example.com/api", "https://admin.example.com?x=1",
                    "https://admin.example.com#top", "https://admin.example.com:0",
                    "https://admin example.com", "https://admin.example.com\tx", ""):
            self.assertTrue(signin.address_error(bad), bad)

    def test_a_refused_address_is_not_repeated(self):
        self.assertNotIn("hunter2", signin.address_error("https://jo:hunter2@admin.example.com"))

    def test_the_address_is_stored_without_a_slash_at_the_end(self):
        self.assertEqual(signin.clean_address(" http://localhost:3200/ "), "http://localhost:3200")

    def test_the_email_is_one_address(self):
        for good in ("jo@example.com", "coa+ba@mail.example.org"):
            self.assertEqual(signin.email_error(good), "", good)
        for bad in ("", "jo", "jo@", "jo@example", "jo @example.com", "jo@example.com x",
                    "jo'@example.com", "jo@exa\"mple.com", "a@b.c\nVBA_URL=x", "jo@example.com;id"):
            self.assertTrue(signin.email_error(bad), bad)

    def test_a_password_with_a_control_character_is_refused_and_not_repeated(self):
        for bad in ("", "abc\tdef", "abc\x00def", "abc\x1bdef", "abc\x85def", "abc\u2028def",
                    "x" * 1025):
            problem = signin.password_error(bad)
            self.assertTrue(problem)
            if bad:
                self.assertNotIn(bad, problem)
        for good in HARD:
            self.assertEqual(signin.password_error(good), "", good)


class TestTheFile(Case):
    def test_the_other_lines_are_kept_and_the_file_is_for_its_owner_only(self):
        os.chmod(agent_paths.env_file("coa", self.etc), 0o640)
        signin.write("coa", "coa@example.com", SECRET, self.etc)
        text = self.file_of("coa")
        self.assertTrue(text.startswith("GEMINI_API_KEY=stand-in\nTZ=UTC\n"), text)
        self.assertEqual(signin.read("coa", self.etc),
                         {"VBA_EMAIL": "coa@example.com", "VBA_PASSWORD": SECRET})
        mode = stat.S_IMODE(os.stat(agent_paths.env_file("coa", self.etc)).st_mode)
        self.assertEqual(mode, 0o600)

    def test_a_line_of_another_key_is_never_cut_in_two(self):
        """Only a line feed ends a line: a value with another separator stays one line."""
        path = agent_paths.env_file("jo", self.etc)
        with open(path, "w", encoding="utf-8") as out:
            out.write("NOTE='one\u2028two\x0cthree'\nTZ=UTC")
        signin.write("jo", "jo@example.com", SECRET, self.etc)
        signin.remove("jo", self.etc)
        self.assertEqual(self.file_of("jo"), "NOTE='one\u2028two\x0cthree'\nTZ=UTC\n")

    def test_a_second_write_replaces_the_first(self):
        signin.write("jo", "jo@example.com", "First-One-1!", self.etc)
        signin.write("jo", "jo2@example.com", "Second-One-2!", self.etc)
        text = self.file_of("jo")
        self.assertEqual(text.count("VBA_EMAIL="), 1)
        self.assertEqual(text.count("VBA_PASSWORD="), 1)
        self.assertNotIn("First-One-1!", text)
        self.assertEqual(signin.read("jo", self.etc)["VBA_EMAIL"], "jo2@example.com")

    def test_an_agent_without_a_key_file_gets_one(self):
        path = agent_paths.env_file("joan", self.etc)
        self.assertFalse(os.path.exists(path))
        signin.write("joan", "joan@example.com", SECRET, self.etc)
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        self.assertEqual(signin.read("joan", self.etc)["VBA_PASSWORD"], SECRET)

    def test_remove_takes_both_lines_and_nothing_else(self):
        signin.write("coa", "coa@example.com", SECRET, self.etc)
        self.assertTrue(signin.remove("coa", self.etc))
        self.assertEqual(self.file_of("coa"), "GEMINI_API_KEY=stand-in\nTZ=UTC\n")
        self.assertFalse(signin.remove("coa", self.etc))
        self.assertFalse(signin.remove("joan", self.etc))
        self.assertFalse(os.path.exists(agent_paths.env_file("joan", self.etc)))

    def test_a_link_in_place_of_the_file_is_refused(self):
        path = agent_paths.env_file("joan", self.etc)
        os.symlink(agent_paths.env_file("coa", self.etc), path)
        with self.assertRaises(signin.Refused):
            signin.write("joan", "joan@example.com", SECRET, self.etc)
        self.assertNotIn("VBA_", self.file_of("coa"))

    def test_a_refusal_never_holds_a_value(self):
        for email, password in (("not an address", SECRET), ("jo@example.com", "bad\tone-" + SECRET)):
            with self.assertRaises(signin.Refused) as refused:
                signin.write("jo", email, password, self.etc)
            self.assertNotIn(SECRET, str(refused.exception))
        self.assertNotIn("VBA_", self.file_of("jo"))

    def test_a_file_that_cannot_be_read_gives_nothing(self):
        self.assertEqual(signin.read("joan", self.etc), {})
        self.assertEqual(signin.read("../coa", self.etc), {})

    @unittest.skipUnless(BASH, "bash is not installed")
    def test_the_cycle_shell_reads_back_exactly_what_was_stored(self):
        """Lifeline: `sed 's/^/export /'` over the file, then the cycle's shell sources it."""
        for password in HARD:
            signin.write("jo", "jo@example.com", password, self.etc)
            script = os.path.join(self.tmp, "env.sh")
            with open(script, "w", encoding="utf-8") as out:
                subprocess.run(["sed", "s/^/export /", agent_paths.env_file("jo", self.etc)],
                               stdout=out, check=True)
            seen = subprocess.run(
                [BASH, "-c", 'source "$1" && printf "%s\\n%s" "$VBA_EMAIL" "$VBA_PASSWORD"', "x", script],
                capture_output=True, text=True, cwd=self.tmp, timeout=20)
            self.assertEqual(seen.returncode, 0, seen.stderr)
            self.assertEqual(seen.stdout, "jo@example.com\n" + password, password)
            self.assertEqual(signin.read("jo", self.etc)["VBA_PASSWORD"], password)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "run-by-mistake")))

    def test_a_new_agents_copy_of_coas_file_has_no_sign_in(self):
        signin.write("coa", "coa@example.com", SECRET, self.etc)
        dest = agent_paths.env_file("joan", self.etc)
        signin.copy_without_sign_in(agent_paths.env_file("coa", self.etc), dest)
        self.assertEqual(_read(dest), "GEMINI_API_KEY=stand-in\nTZ=UTC\n")
        self.assertEqual(signin.read("joan", self.etc), {})
        self.assertEqual(stat.S_IMODE(os.stat(dest).st_mode), 0o600)

    def test_agent_add_copies_coas_file_that_way(self):
        cli = _read(CORE_INFRA, "agictl", "cli.py")
        self.assertIn("business_admin_sign_in.copy_without_sign_in(coa_env_path, agent_env_path)", cli)
        self.assertNotIn("shutil.copy2(coa_env_path", cli)


class TestWhoMayWrite(Case):
    def who(self, account, euid=1000, claimed_name=""):
        environ = {"AGICTL_AGENT_USER": account, "VERSA_AGENT_NAME": claimed_name}
        return signin.caller(environ, euid, self.db)

    def test_the_caller_is_the_account_sudo_names(self):
        self.assertEqual(self.who("agi-jo"), ("agent", "jo"))
        self.assertEqual(self.who("agi-joan"), ("agent", "joan"))
        self.assertEqual(self.who("coa"), ("agent", "coa"))
        self.assertEqual(self.who(""), ("system", ""))
        self.assertEqual(self.who("agi-jo", euid=0), ("owner", ""))

    def test_a_name_the_caller_claims_is_not_asked(self):
        self.assertEqual(self.who("agi-jo", claimed_name="coa"), ("agent", "jo"))
        self.assertEqual(self.who("sam", claimed_name="coa"), ("other", ""))

    def test_an_agent_writes_its_own_only(self):
        self.assertEqual(signin.target("agent", "jo", None, self.db, self.etc), "jo")
        self.assertEqual(signin.target("agent", "jo", "JO", self.db, self.etc), "jo")
        for other in ("joan", "coa"):
            with self.assertRaises(signin.Refused):
                signin.target("agent", "jo", other, self.db, self.etc)

    def test_coa_writes_a_subagents_and_root_any(self):
        self.assertEqual(signin.target("agent", "coa", None, self.db, self.etc), "coa")
        self.assertEqual(signin.target("agent", "coa", "joan", self.db, self.etc), "joan")
        self.assertEqual(signin.target("owner", "", "jo", self.db, self.etc), "jo")
        self.assertEqual(signin.target("system", "", "coa", self.db, self.etc), "coa")

    def test_refused(self):
        for kind, own, wanted in (("owner", "", None), ("system", "", ""), ("other", "", "jo"),
                                  ("other", "", None), ("agent", "coa", "nobody"),
                                  ("owner", "", "watchdog"), ("owner", "", "../coa"),
                                  ("agent", "coa", "jo/../coa")):
            with self.assertRaises(signin.Refused, msg=(kind, own, wanted)):
                signin.target(kind, own, wanted, self.db, self.etc)


class TestHandOver(Case):
    def setUp(self):
        super().setUp()
        signin.write("coa", "coa@example.com", "Coa-Secret-1!", self.etc)
        signin.write("jo", "jo@example.com", "Jo-Secret-2!", self.etc)

    def handed(self, account, euid=1000, claimed_name="", address="http://localhost:3200/"):
        environ = {"AGICTL_AGENT_USER": account, "VERSA_AGENT_NAME": claimed_name}
        return signin.handover(environ, euid, self.db, address, self.etc)

    def test_each_agent_gets_its_own(self):
        self.assertEqual(self.handed("agi-jo"), [("VBA_URL", "http://localhost:3200"),
                                                 ("VBA_EMAIL", "jo@example.com"),
                                                 ("VBA_PASSWORD", "Jo-Secret-2!")])
        self.assertEqual(dict(self.handed("coa"))["VBA_PASSWORD"], "Coa-Secret-1!")

    def test_claiming_another_name_changes_nothing(self):
        for claimed in ("coa", "joan", "../coa"):
            got = dict(self.handed("agi-jo", claimed_name=claimed))
            self.assertEqual(got["VBA_PASSWORD"], "Jo-Secret-2!")
            self.assertNotIn("Coa-Secret-1!", got.values())

    def test_an_agent_whose_name_starts_anothers_gets_only_its_own(self):
        self.assertEqual(self.handed("agi-joan"), [("VBA_URL", "http://localhost:3200")])

    def test_a_caller_that_is_no_agent_gets_none(self):
        self.assertEqual(self.handed(""), [])                 # watchdog itself: Lifeline, a Script Task
        self.assertEqual(self.handed("agi-jo", euid=0), [])   # root
        self.assertEqual(self.handed("sam", claimed_name="coa"), [])

    def test_what_is_not_stored_is_not_handed(self):
        self.assertEqual(dict(self.handed("agi-jo", address="")),
                         {"VBA_EMAIL": "jo@example.com", "VBA_PASSWORD": "Jo-Secret-2!"})
        signin.remove("jo", self.etc)
        self.assertEqual(self.handed("agi-jo", address=""), [])

    def test_no_value_is_in_the_command_that_starts_the_script(self):
        command = caller_script.command("bash", ".sh", "agi-jo")
        self.assertEqual(command[-2:], ["bash", ".sh"])
        joined = " ".join(command)
        for _, value in self.handed("agi-jo"):
            self.assertNotIn(value, joined)
        sent = caller_script.piped(self.handed("agi-jo"), "echo stand-in")
        self.assertEqual(sent.count(b"\0"), 4)   # three values, then the empty record
        self.assertTrue(sent.endswith(b"\0\0echo stand-in"))

    @unittest.skipUnless(BASH, "bash is not installed")
    def test_the_script_reads_the_three_values_whatever_their_characters(self):
        for interpreter, suffix, body in (
            ("bash", ".sh", 'printf "%s\\n%s\\n%s" "$VBA_URL" "$VBA_EMAIL" "$VBA_PASSWORD"; cat\n'),
            (sys.executable, ".py", "import os, sys\nsys.stdout.write('\\n'.join(os.environ.get(n, '') "
                                    "for n in ('VBA_URL', 'VBA_EMAIL', 'VBA_PASSWORD')) + sys.stdin.read())\n"),
        ):
            for password in HARD:
                pairs = [("VBA_URL", "http://localhost:3200"), ("VBA_EMAIL", "jo@example.com"),
                         ("VBA_PASSWORD", password)]
                done = caller_script.run(interpreter, suffix, body, pairs, cwd=self.tmp, timeout=30)
                self.assertEqual(done.returncode, 0, done.stderr)
                # The script's own standard input is empty: `cat` and `read()` add nothing.
                self.assertEqual(done.stdout, "http://localhost:3200\njo@example.com\n" + password,
                                 (interpreter, password))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "run-by-mistake")))


@unittest.skipIf(agictl_cli is None, "click or rich is not installed in this interpreter")
class TestTheCommands(Case):
    def run_cli(self, args, account="", euid=1000, typed=None, claimed_name="", handed=False):
        with (
            # `handed`: the arguments came on standard input, as a tool call of a cycle sends them.
            patch.object(agictl_cli.arguments_frame, "_handed", handed),
            patch.object(agictl_cli, "agents_db", self.db),
            patch.object(agictl_cli, "SETUP_INI_CANONICAL", self.ini),
            patch.object(agictl_cli, "_sync_ini_to_source", lambda path: None),
            patch.object(agictl_cli.os, "geteuid", lambda: euid),
            patch.dict(os.environ, {"AGICTL_AGENT_USER": account, "VERSA_AGENT_NAME": claimed_name}),
        ):
            result = CliRunner().invoke(agictl_cli.cli, args, input=typed)
        answer = json.loads(result.output.strip().splitlines()[-1])
        return result, answer

    def store(self, account, email, password, *more, **kwargs):
        return self.run_cli(["system", "set-key", "business_admin", "--email", email, "--stdin", *more],
                            account=account, typed=password + "\n", **kwargs)

    # ── the write ──

    def test_an_agent_stores_its_own_and_the_answer_has_no_password(self):
        result, answer = self.store("agi-jo", "jo@example.com", SECRET)
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertTrue(answer["success"])
        self.assertEqual((answer["agent"], answer["email"], answer["password_set"]),
                         ("jo", "jo@example.com", True))
        self.assertNotIn(SECRET, result.output)
        self.assertEqual(signin.read("jo", self.etc)["VBA_PASSWORD"], SECRET)
        self.assertNotIn("VBA_", self.file_of("coa"))

    def test_spaces_inside_the_password_are_kept(self):
        self.store("agi-jo", "jo@example.com", "  two  spaces  ")
        self.assertEqual(signin.read("jo", self.etc)["VBA_PASSWORD"], "  two  spaces  ")

    def test_an_agent_cannot_write_anothers(self):
        for other in ("coa", "joan"):
            result, answer = self.store("agi-jo", "x@example.com", SECRET, "--agent", other,
                                        claimed_name=other)
            self.assertEqual(result.exit_code, 1)
            self.assertFalse(answer["success"])
            self.assertNotIn(SECRET, result.output)
        self.assertNotIn("VBA_", self.file_of("coa"))
        self.assertFalse(os.path.exists(agent_paths.env_file("joan", self.etc)))

    def test_coa_stores_a_subagents_and_root_names_the_agent(self):
        result, answer = self.store("coa", "joan@example.com", SECRET, "--agent", "joan")
        self.assertEqual((result.exit_code, answer["agent"]), (0, "joan"))
        self.assertEqual(signin.read("joan", self.etc)["VBA_EMAIL"], "joan@example.com")
        result, answer = self.store("", "jo@example.com", SECRET, euid=0)
        self.assertEqual(result.exit_code, 1)
        self.assertIn("--agent", answer["error"])
        result, answer = self.store("", "jo@example.com", SECRET, "--agent", "jo", euid=0)
        self.assertEqual((result.exit_code, answer["agent"]), (0, "jo"))

    def test_an_account_that_is_no_agent_is_refused(self):
        result, answer = self.store("sam", "sam@example.com", SECRET, claimed_name="coa")
        self.assertEqual(result.exit_code, 1)
        self.assertNotIn("VBA_", self.file_of("coa"))

    def test_the_password_as_an_argument_is_refused_and_not_repeated(self):
        for args in (["system", "set-key", "business_admin", SECRET, "--email", "jo@example.com"],
                     ["system", "set-key", "business_admin", SECRET, "--email", "jo@example.com", "--stdin"]):
            result, answer = self.run_cli(args, account="agi-jo", typed="\n")
            self.assertEqual(result.exit_code, 1)
            self.assertIn("standard input", answer["error"])
            self.assertNotIn(SECRET, result.output)
        self.assertNotIn("VBA_", self.file_of("jo"))

    def test_a_password_that_came_with_the_arguments_on_standard_input_is_stored(self):
        # A tool call of a cycle: the arguments were handed on standard input
        # (arguments_frame.py), so the password was never on a command line.
        args = ["system", "set-key", "business_admin", SECRET, "--email", "jo@example.com"]
        result, answer = self.run_cli(args, account="agi-jo", handed=True)
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertTrue(answer["password_set"])
        self.assertNotIn(SECRET, result.output)
        self.assertEqual(signin.read("jo", self.etc)["VBA_PASSWORD"], SECRET)
        # With --stdin beside it the argument is still refused: two passwords are none.
        result, answer = self.run_cli(args + ["--stdin"], account="agi-jo", typed="x\n", handed=True)
        self.assertEqual(result.exit_code, 1)
        self.assertNotIn(SECRET, result.output)
        # `off` is the command's own word there too.
        result, answer = self.run_cli(["system", "set-key", "business_admin", "off"], account="agi-jo",
                                      handed=True)
        self.assertEqual((result.exit_code, answer["key_set"]), (0, False))
        self.assertNotIn("VBA_", self.file_of("jo"))

    def test_nothing_on_standard_input_and_a_bad_email_are_refused(self):
        result, answer = self.store("agi-jo", "jo@example.com", "")
        self.assertEqual(result.exit_code, 1)
        result, answer = self.run_cli(["system", "set-key", "business_admin", "--email", "jo@example.com"],
                                      account="agi-jo")
        self.assertEqual(result.exit_code, 1)
        result, answer = self.run_cli(["system", "set-key", "business_admin", "--stdin"],
                                      account="agi-jo", typed=SECRET + "\n")
        self.assertEqual(result.exit_code, 1)
        self.assertIn("--email", answer["error"])
        self.assertNotIn(SECRET, result.output)
        self.assertNotIn("VBA_", self.file_of("jo"))

    def test_off_removes_it(self):
        self.store("agi-jo", "jo@example.com", SECRET)
        result, answer = self.run_cli(["system", "set-key", "business_admin", "off"], account="agi-jo")
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertFalse(answer["key_set"])
        self.assertEqual(self.file_of("jo"), "TZ=UTC\n")
        self.store("agi-jo", "jo@example.com", SECRET)
        result, answer = self.run_cli(["system", "set-key", "business_admin", "--stdin"],
                                      account="agi-jo", typed="off\n")
        self.assertEqual(self.file_of("jo"), "TZ=UTC\n")

    def test_the_other_key_types_still_need_root_and_take_no_agent(self):
        result, answer = self.run_cli(["system", "set-key", "exa", "--stdin"], account="coa", typed="k\n")
        self.assertEqual(result.exit_code, 1)
        self.assertIn("requires root", answer["error"])
        result, answer = self.run_cli(["system", "set-key", "exa", "--stdin", "--agent", "jo"],
                                      euid=0, typed="k\n")
        self.assertEqual(result.exit_code, 1)
        self.assertIn("business_admin only", answer["error"])

    # ── the address ──

    def set_address(self, value, **kwargs):
        return self.run_cli(["system", "config", "set-ini", "business_admin", "url", value], **kwargs)

    def test_coa_and_the_primary_user_store_the_address(self):
        result, answer = self.set_address("http://localhost:3200/", account="coa")
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("url=http://localhost:3200\n", _read(self.ini))
        self.assertIn("# the address\n", _read(self.ini), "comments are kept")
        result, answer = self.set_address("https://admin.example.com", euid=0)
        self.assertIn("url=https://admin.example.com\n", _read(self.ini))
        result, answer = self.set_address("", account="coa")
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("url=\n", _read(self.ini))

    def test_a_subagent_and_a_bad_address_are_refused(self):
        for account, value in (("agi-jo", "http://localhost:3200"), ("sam", "http://localhost:3200"),
                               ("coa", "localhost:3200"), ("coa", "https://jo:hunter2@admin.example.com")):
            result, answer = self.set_address(value, account=account)
            self.assertEqual(result.exit_code, 1, (account, value))
            self.assertNotIn("hunter2", result.output)
        self.assertIn("url=\n", _read(self.ini))

    def test_an_older_settings_file_without_the_section_still_stores_it(self):
        with open(self.ini, "w", encoding="utf-8") as out:
            out.write("[features]\nbusiness_admin=true\n")
        result, answer = self.set_address("http://localhost:3200", account="coa")
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(agictl_cli.__dict__["_read_ini_value"].__name__, "_read_ini_value")
        with patch.object(agictl_cli, "SETUP_INI_CANONICAL", self.ini):
            self.assertEqual(agictl_cli._read_ini_value("business_admin", "url", ""), "http://localhost:3200")

    # ── the hand-over, through agictl execute ──

    def exec_env(self, account):
        return (
            patch.object(agictl_cli, "agents_db", self.db),
            patch.object(agictl_cli, "SETUP_INI_CANONICAL", self.ini),
            patch.dict(os.environ, {"AGICTL_AGENT_USER": account, "VERSA_AGENT_NAME": "coa",
                                    "USER": getpass.getuser()}),
        )

    def started_by_execute(self, script, handed):
        """What `agictl execute bash` would start: the command line and what it pipes in."""
        seen = {}

        def stand_in(command, input=None, **_options):  # noqa: A002
            seen.update(command=command, piped=input)
            return subprocess.CompletedProcess(command, 0, b"", b"")
        with patch.object(caller_script.subprocess, "run", stand_in):
            agictl_cli._run_as_caller("bash", ".sh", script, handed)
        return seen

    def test_the_command_line_for_the_script_holds_no_value(self):
        self.store("agi-jo", "jo@example.com", SECRET)
        self.set_address("http://localhost:3200", account="coa")
        with contextlib.ExitStack() as stack:
            for item in self.exec_env("agi-jo"):
                stack.enter_context(item)
            handed = agictl_cli._exec_handover()
            started = self.started_by_execute("echo stand-in", handed)
        self.assertEqual(dict(handed), {"VBA_URL": "http://localhost:3200",
                                        "VBA_EMAIL": "jo@example.com", "VBA_PASSWORD": SECRET})
        command = started["command"]
        self.assertEqual(command[:3], ["sudo", "-u", "agi-jo"])
        self.assertEqual(command[-2:], ["bash", ".sh"])
        for word in command:
            for value in dict(handed).values():
                self.assertNotIn(value, word)
            self.assertNotIn("VBA_", word)
            self.assertNotIn("stand-in", word)
        # The values and the script are in what goes through the pipe.
        for value in dict(handed).values():
            self.assertIn(value.encode(), started["piped"])
        self.assertTrue(started["piped"].endswith(b"\0echo stand-in"))

    def test_with_nothing_to_hand_the_command_is_what_it_was(self):
        with contextlib.ExitStack() as stack:
            for item in self.exec_env("agi-joan"):
                stack.enter_context(item)
            handed = agictl_cli._exec_handover()
            started = self.started_by_execute("echo stand-in", handed)
        self.assertEqual(handed, [])
        # One way, with or without values to hand: the same fixed command line.
        self.assertEqual(started["command"][:3], ["sudo", "-u", "agi-joan"])
        self.assertEqual(started["command"][-2:], ["bash", ".sh"])
        self.assertNotIn(b"VBA_", started["piped"])

    @unittest.skipUnless(BASH, "bash is not installed")
    def test_a_script_run_by_execute_reads_the_callers_own_values(self):
        """The whole way, with this account standing in for the agent `jo` (no sudo hop)."""
        me = getpass.getuser()
        conn = sqlite3.connect(self.db)
        conn.execute("UPDATE agents SET os_user = ? WHERE name = 'jo'", (me,))
        conn.commit()
        conn.close()
        self.store(me, "jo@example.com", HARD[1])
        self.store("coa", "coa@example.com", "Coa-Secret-1!")
        self.set_address("http://localhost:3200", account="coa")
        for run, script in (
            (agictl_cli._execute_bash_script,
             'printf "%s|%s|%s" "$VBA_URL" "$VBA_EMAIL" "$VBA_PASSWORD"'),
            (agictl_cli.execute_python.callback,
             "import os\nprint('|'.join(os.environ.get(n, '') for n in "
             "('VBA_URL', 'VBA_EMAIL', 'VBA_PASSWORD')), end='')"),
        ):
            out = io.StringIO()
            with contextlib.ExitStack() as stack:
                for item in self.exec_env(me):
                    stack.enter_context(item)
                stack.enter_context(patch.object(agictl_cli, "_refuse_privilege_escalation", lambda s: False))
                stack.enter_context(contextlib.redirect_stdout(out))
                run(script)
            answer = json.loads(out.getvalue().strip().splitlines()[-1])
            self.assertTrue(answer["success"], answer)
            self.assertEqual(answer["output"], "http://localhost:3200|jo@example.com|" + HARD[1])
            self.assertNotIn("Coa-Secret-1!", out.getvalue())


class TestTheRestOfTheSystem(unittest.TestCase):
    def test_the_names_never_pass_the_wrapper(self):
        """agictl reads the caller's own file as watchdog. A name in the wrapper's
        list or in env_keep would let a caller hand agictl a value of its choosing."""
        for parts in ((CORE_INFRA, "bin", "agictl-wrapper"), (CORE_INFRA, "caller_identity.py")):
            self.assertNotIn("VBA_", _read(*parts), parts[-1])
        setup = _read(SRC, "setup.sh")
        for line in setup.splitlines():
            if "env_keep" in line:
                self.assertNotIn("VBA_", line)

    def test_only_these_files_name_the_password(self):
        """Closing a file is half the job: a new reader of the password is a decision."""
        allowed = {
            "core-infra/agictl/business_admin_sign_in.py",
            "core-infra/agictl/cli.py",                               # the help text of set-key
            "core-infra/skills/email_access/email_sources.py",        # reads its own environment
            "core-infra/harness/tests/test_business_admin_sign_in.py",
            "core-infra/harness/tests/test_email_access.py",
            "setup.sh",                                               # keeps the two lines of COA's file
        }
        found = set()
        for folder, _dirs, names in os.walk(SRC):
            if "__pycache__" in folder or "/node_modules" in folder or "/.git" in folder:
                continue
            for name in names:
                if not name.endswith((".py", ".sh")):
                    continue
                path = os.path.join(folder, name)
                try:
                    text = _read(path)
                except (OSError, UnicodeDecodeError):
                    continue
                if "VBA_PASSWORD" in text or "VBA_(EMAIL|PASSWORD)" in text:
                    found.add(os.path.relpath(path, SRC))
        self.assertEqual(found - allowed, set())

    def test_cli_names_the_password_only_in_text_for_people(self):
        cli = _read(CORE_INFRA, "agictl", "cli.py")
        for line in cli.splitlines():
            if "VBA_PASSWORD" in line:
                self.assertNotIn("environ", line)
                self.assertNotIn("print", line)

    def test_the_stock_settings_have_the_address_empty(self):
        import configparser
        stock = configparser.ConfigParser(delimiters=("=",), strict=False, interpolation=None)
        stock.read_string(_read(SRC, "setup.ini.stock"))
        self.assertEqual(stock.get("business_admin", "url"), "")

    @unittest.skipUnless(BASH, "bash is not installed")
    def test_setup_keeps_the_sign_in_when_it_writes_coas_file_new(self):
        setup = _read(SRC, "setup.sh")
        start = setup.index("# ── agent key file, own lines: begin ──")
        end = setup.index("# ── agent key file, own lines: end ──")
        functions = setup[start:end]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "coa.env")
            with open(path, "w", encoding="utf-8") as out:
                out.write("GEMINI_API_KEY=old\nTZ=UTC\n")
            env = {"VERSA_ETC_DIR": tmp}
            with patch.dict(os.environ, env):
                os.makedirs(os.path.join(tmp, "agents"), exist_ok=True)
                signin.write("coa", "coa@example.com", HARD[1], tmp)
            script = functions + '''
own_lines="$(agent_env_own_lines "$1")"
printf 'GEMINI_API_KEY=new\\nTZ=UTC\\n' > "$1"
agent_env_put_back "$1" "${own_lines}"
none="$(agent_env_own_lines "$1.missing")"
agent_env_put_back "$1.other" "${none}"
[ ! -e "$1.other" ]
'''
            done = subprocess.run([BASH, "-euc", script, "x", path], capture_output=True, text=True, timeout=20)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertTrue(_read(path).startswith("GEMINI_API_KEY=new\nTZ=UTC\n"))
            self.assertEqual(signin.read("coa", tmp),
                             {"VBA_EMAIL": "coa@example.com", "VBA_PASSWORD": HARD[1]})

    def test_setup_puts_the_lines_back_wherever_it_writes_that_file_new(self):
        setup = _read(SRC, "setup.sh")
        body = setup[setup.index("configure_ai_auth() {"):]
        body = body[:body.index("\n}\n")]
        new_writes = len(re.findall(r'(?m)^\s*(?:cat|\}) > "\$\{env_file\}"', body))
        self.assertEqual(new_writes, 2)
        self.assertEqual(body.count('own_lines="$(agent_env_own_lines "${env_file}")"'), new_writes)
        self.assertEqual(body.count('agent_env_put_back "${env_file}" "${own_lines}"'), new_writes)


if __name__ == "__main__":
    unittest.main()
