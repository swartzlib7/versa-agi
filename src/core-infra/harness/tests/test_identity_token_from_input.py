"""`agictl identity provision --token-stdin`: the VersaVoice API token reaches the
command without being part of a command line (state_coa_first_login.md §10.6,
SETUP-TOK-04).

`sudo` records every command line it runs. Setup gave the token as `--token` on a
`sudo` command line at every run, so it stayed in the machine's journal. It now
sends it on standard input, as `system set-key --stdin` takes a key.

Run:  cd core-infra
      python3 -m unittest harness.tests.test_identity_token_from_input

Nothing here reads a file of the machine or calls VersaVoice AI: the registration
itself, the agents database and the renaming of further agents are stand-ins.
"""

import json
import os
import re
import sys
import unittest
from unittest.mock import patch

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SETUP_SH = os.path.join(os.path.dirname(CORE_INFRA), "setup.sh")


def _setup_call() -> str:
    """The `identity provision` command in setup.sh, with its continuation lines."""
    with open(SETUP_SH, encoding="utf-8") as f:
        text = f.read()
    at = text.index("agictl identity provision")
    start = text.rfind("\n  if ", 0, at)
    return text[start:text.index("; then", at)]


class SetupSendsTheTokenOnInput(unittest.TestCase):
    def test_the_token_is_not_an_argument(self):
        call = _setup_call()
        self.assertNotIn("--token \"", call)
        self.assertNotIn("VV_TOKEN}\" \\", call.split("|", 1)[1])
        self.assertIn("--token-stdin", call)

    def test_it_is_sent_by_the_shells_own_printf(self):
        call = _setup_call().strip()
        self.assertTrue(call.startswith("if printf '%s\\n' \"${VV_TOKEN}\" | sudo -u"), call[:80])

    def test_no_variable_holding_the_token_is_set_on_the_sudo_line(self):
        # sudo records a variable set on its command line with the command.
        after_sudo = _setup_call().split("| sudo", 1)[1]
        self.assertEqual(re.findall(r"\b[A-Z_]*TOKEN[A-Z_]*=", after_sudo), [])

    def test_setup_has_one_call_only(self):
        with open(SETUP_SH, encoding="utf-8") as f:
            self.assertEqual(f.read().count("agictl identity provision"), 1)


try:
    sys.path.insert(0, CORE_INFRA)
    sys.path.insert(0, os.path.join(CORE_INFRA, "agictl"))
    from click.testing import CliRunner
    import agictl.cli as agictl_cli  # noqa: E402
    HAVE_CLICK = True
except ImportError:  # pragma: no cover
    HAVE_CLICK = False

TOKEN = "vv-test-token-0123456789"
NAMES = ["--first-name", "Versa", "--last-name", "(abc123)"]


@unittest.skipUnless(HAVE_CLICK, "click is not installed in this interpreter")
class ProvisionReadsTheTokenFromInput(unittest.TestCase):
    def _run(self, args, stdin=None, result=True):
        with patch.object(agictl_cli, "provision_identity", return_value=result) as provision, \
                patch.object(agictl_cli, "get_agent_name", return_value="watchdog"), \
                patch.object(agictl_cli.db_connect, "connect_compat", side_effect=OSError("no database")), \
                patch.object(agictl_cli, "_coa_os_user", return_value="another-user"), \
                patch.object(agictl_cli, "rename_further_agents", return_value=[]):
            out = CliRunner().invoke(
                agictl_cli.cli, ["identity", "provision", "coa", *args, *NAMES], input=stdin,
            )
        return out, provision

    def _token_given(self, provision) -> str:
        return provision.call_args.args[1]

    def test_the_token_is_read_from_input(self):
        out, provision = self._run(["--token-stdin"], stdin=TOKEN + "\n")
        self.assertEqual(out.exit_code, 0, out.output)
        self.assertEqual(self._token_given(provision), TOKEN)

    def test_only_one_line_is_read(self):
        out, provision = self._run(["--token-stdin"], stdin=TOKEN + "\r\nsomething else\n")
        self.assertEqual(out.exit_code, 0, out.output)
        self.assertEqual(self._token_given(provision), TOKEN)

    def test_the_token_as_an_option_still_works(self):
        out, provision = self._run(["--token", TOKEN])
        self.assertEqual(out.exit_code, 0, out.output)
        self.assertEqual(self._token_given(provision), TOKEN)

    def test_input_and_the_option_together_are_refused(self):
        out, provision = self._run(["--token", TOKEN, "--token-stdin"], stdin="other\n")
        self.assertEqual(out.exit_code, 1)
        self.assertIn("not both", json.loads(out.output)["error"])
        provision.assert_not_called()

    def test_no_token_at_all_is_refused(self):
        out, provision = self._run([])
        self.assertEqual(out.exit_code, 1)
        self.assertIn("No token given", json.loads(out.output)["error"])
        provision.assert_not_called()

    def test_empty_input_is_refused(self):
        for stdin in ("", "\n", "   \n"):
            out, provision = self._run(["--token-stdin"], stdin=stdin)
            self.assertEqual(out.exit_code, 1, stdin)
            provision.assert_not_called()

    def test_the_token_is_not_printed(self):
        out, _ = self._run(["--token-stdin"], stdin=TOKEN + "\n")
        self.assertNotIn(TOKEN, out.output)

    def test_a_failed_registration_still_fails_the_command(self):
        out, _ = self._run(["--token-stdin"], stdin=TOKEN + "\n", result=False)
        self.assertEqual(out.exit_code, 1)


if __name__ == "__main__":
    unittest.main()
