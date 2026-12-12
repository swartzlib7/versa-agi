"""`agictl system set-key --stdin`: a key reaches the command without being part
of a command line (state_coa_first_login.md §11, COA-MDL-09).

`sudo` records every command line it runs. A key given as an argument stays in
the machine's journal; one sent on standard input does not.

Run:  cd core-infra
      python3 -m unittest harness.tests.test_set_key_from_input
"""

import json
import os
import sys
import unittest
from unittest.mock import patch

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)
sys.path.insert(0, os.path.join(CORE_INFRA, "agictl"))

try:
    from click.testing import CliRunner
    import agictl.cli as agictl_cli  # noqa: E402
except ImportError as exc:  # pragma: no cover
    raise unittest.SkipTest(f"click is not installed in this interpreter ({exc})")

KEY = "sk-or-test-0123456789"


class SetKeyReadsTheKeyFromInput(unittest.TestCase):
    """The management-key branch stands in for every type: the value is settled
    before the command branches on the type, and this branch touches no file."""

    def _run(self, args, stdin=None, euid=0):
        with patch.object(agictl_cli.os, "geteuid", return_value=euid), \
                patch.object(agictl_cli, "_set_balance_key") as save:
            result = CliRunner().invoke(agictl_cli.cli, ["system", "set-key", *args], input=stdin)
        return result, save

    def test_the_key_is_read_from_input(self):
        result, save = self._run(["xai_management", "--stdin"], stdin=KEY + "\n")
        self.assertEqual(result.exit_code, 0, result.output)
        save.assert_called_once_with("xai_management", KEY)

    def test_only_one_line_is_read(self):
        result, save = self._run(["xai_management", "--stdin"], stdin=KEY + "\r\nsomething else\n")
        self.assertEqual(result.exit_code, 0, result.output)
        save.assert_called_once_with("xai_management", KEY)

    def test_the_key_as_an_argument_still_works(self):
        result, save = self._run(["xai_management", KEY])
        self.assertEqual(result.exit_code, 0, result.output)
        save.assert_called_once_with("xai_management", KEY)

    def test_input_and_an_argument_together_are_refused(self):
        result, save = self._run(["xai_management", KEY, "--stdin"], stdin="other\n")
        self.assertEqual(result.exit_code, 1)
        self.assertIn("not both", json.loads(result.output)["error"])
        save.assert_not_called()

    def test_no_value_at_all_is_refused(self):
        result, save = self._run(["xai_management"])
        self.assertEqual(result.exit_code, 1)
        self.assertIn("No value given", json.loads(result.output)["error"])
        save.assert_not_called()

    def test_empty_input_is_refused(self):
        for empty in ("", "\n", "   \n"):
            result, save = self._run(["xai_management", "--stdin"], stdin=empty)
            self.assertEqual(result.exit_code, 1, repr(empty))
            self.assertIn("cannot be empty", json.loads(result.output)["error"])
            save.assert_not_called()

    def test_root_is_still_required_and_the_key_is_not_read(self):
        result, save = self._run(["xai_management", "--stdin"], stdin=KEY + "\n", euid=1000)
        self.assertEqual(result.exit_code, 1)
        self.assertIn("requires root", json.loads(result.output)["error"])
        self.assertNotIn(KEY, result.output)
        save.assert_not_called()


class NothingInTheProductPutsAKeyOnACommandLine(unittest.TestCase):
    def test_coa_setting_a_search_key_sends_it_on_input(self):
        class Proc:
            returncode = 0
            stderr = ""
            stdout = json.dumps({"success": True, "key_set": True, "applied": True, "note": ""})

        with patch.object(agictl_cli, "get_agent_name", return_value="coa"), \
                patch.object(agictl_cli.os, "geteuid", return_value=1001), \
                patch.object(agictl_cli, "_agictl_root_bin", return_value="/usr/local/lib/versa-agi/agictl"), \
                patch.object(agictl_cli.subprocess, "run", return_value=Proc()) as run:
            result = CliRunner().invoke(agictl_cli.cli, ["search", "set-key", "brave", KEY])
        self.assertEqual(result.exit_code, 0, result.output)
        cmd = run.call_args.args[0]
        self.assertNotIn(KEY, cmd)
        self.assertEqual(cmd[-2:], ["brave_search", "--stdin"])
        self.assertEqual(run.call_args.kwargs["input"], KEY + "\n")

    def test_the_api_keys_screen_sends_a_key_on_input(self):
        import importlib.util
        if importlib.util.find_spec("textual") is None:
            self.skipTest("textual is not installed in this interpreter; the agictl interpreter runs this")
        from agitop.panels import api_keys_modal as akm

        class Proc:
            returncode = 0
            stderr = ""
            stdout = json.dumps({"success": True, "files_updated": 2})

        with patch.object(akm.subprocess, "run", return_value=Proc()) as run:
            results, errors = akm.ApiKeysModal._persist_key_changes(None, [("xai", KEY)])
        self.assertEqual(errors, [])
        self.assertEqual(len(results), 1)
        cmd = run.call_args.args[0]
        self.assertEqual(cmd, ["sudo", "agictl", "system", "set-key", "xai", "--stdin"])
        self.assertEqual(run.call_args.kwargs["input"], KEY + "\n")


if __name__ == "__main__":
    unittest.main()
