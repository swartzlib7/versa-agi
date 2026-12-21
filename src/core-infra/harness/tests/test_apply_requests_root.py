"""The app's requests are applied by one root command (state_realtime_link.md §3.3, RL-31).

Found on a machine 2026-12-11: the instance sync runs as watchdog and ran each
request's command through `sudo -n agictl …`; watchdog may run only a short
list of commands as root, so every request was refused. Now the sync starts
`agictl system apply-requests`, and that command runs the commands as root.
"""
from __future__ import annotations

# This module needs click. An interpreter without it skips the whole module with that
# reason instead of failing to load; the agictl interpreter has it and runs it. run_tests.py
# checks that every test passes on at least one interpreter.
import importlib.util as _importlib_util
import unittest as _unittest

if _importlib_util.find_spec("click") is None:
    raise _unittest.SkipTest("click is not installed in this interpreter; "
                             "the agictl interpreter runs this module")

import json
import os
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from click.testing import CliRunner

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)
sys.path.insert(0, os.path.join(CORE_INFRA, "agictl"))

import agictl.cli as cli  # noqa: E402


def _done(stdout="", returncode=0, stderr=""):
    return SimpleNamespace(stdout=stdout, returncode=returncode, stderr=stderr)


class TheSyncHandsOverToRoot(unittest.TestCase):
    def test_as_watchdog_it_starts_the_one_root_command(self):
        calls = []

        def run(argv, **kw):
            calls.append((argv, kw.get("env") or {}))
            return _done(json.dumps({"success": True, "applied": {"done": 2}}) + "\n")

        with patch.object(cli.os, "geteuid", return_value=1001), \
                patch.object(cli, "_agictl_root_bin", return_value="/x/agictl"), \
                patch.object(cli.subprocess, "run", side_effect=run), \
                patch.dict(os.environ, {"AGICTL_AGENT_USER": "agi-x"}, clear=False):
            self.assertEqual(cli._vv_apply_app_requests("sha256%3Aabc", "tok"), {"done": 2})
        [(argv, env)] = calls
        self.assertEqual(argv, ["sudo", "-n", "/x/agictl", "system", "apply-requests"])
        self.assertNotIn("AGICTL_AGENT_USER", env)
        self.assertNotIn("tok", " ".join(argv), "the token never goes on a command line")

    def test_a_refusal_or_a_broken_answer_is_reported_not_raised(self):
        for answer in (_done(json.dumps({"success": False, "error": "nope"}), 1),
                       _done("", 1, "sudo: a password is required"), _done("not json")):
            with patch.object(cli.os, "geteuid", return_value=1001), \
                    patch.object(cli.subprocess, "run", return_value=answer):
                out = cli._vv_apply_app_requests("x", "tok")
            self.assertIn("error", out, answer)

    def test_an_api_without_the_route_stays_none(self):
        with patch.object(cli.os, "geteuid", return_value=1001), \
                patch.object(cli.subprocess, "run",
                             return_value=_done(json.dumps({"success": True, "applied": None}))):
            self.assertIsNone(cli._vv_apply_app_requests("x", "tok"))

    def test_as_root_it_applies_them_itself(self):
        with patch.object(cli.os, "geteuid", return_value=0), \
                patch.object(cli, "_vv_apply_app_requests_as_root", return_value={"failed": 1}) as inner, \
                patch.object(cli.subprocess, "run") as run:
            self.assertEqual(cli._vv_apply_app_requests("x", "tok"), {"failed": 1})
        inner.assert_called_once_with("x", "tok")
        run.assert_not_called()


class ACommandForARequest(unittest.TestCase):
    def test_not_root_runs_nothing(self):
        with patch.object(cli.os, "geteuid", return_value=1001), \
                patch.object(cli.subprocess, "run") as run:
            ok, why = cli._vv_run_request_command(["system", "lifeline", "off"])
        self.assertFalse(ok)
        self.assertIn("as root", why)
        run.assert_not_called()

    def test_root_runs_it_as_the_system_not_as_watchdog(self):
        calls = []

        def run(argv, **kw):
            calls.append((argv, kw["env"]))
            return _done(json.dumps({"success": True}))

        with patch.object(cli.os, "geteuid", return_value=0), \
                patch.object(cli, "_agictl_root_bin", return_value="/x/agictl"), \
                patch.object(cli.subprocess, "run", side_effect=run), \
                patch.dict(os.environ, {"SUDO_USER": "watchdog", "SUDO_UID": "1001",
                                        "AGICTL_AGENT_USER": "agi-x"}, clear=False):
            self.assertEqual(cli._vv_run_request_command(["system", "lifeline", "off"]), (True, ""))
        [(argv, env)] = calls
        self.assertEqual(argv, ["/x/agictl", "system", "lifeline", "off"])
        for name in ("SUDO_USER", "SUDO_UID", "AGICTL_AGENT_USER"):
            self.assertNotIn(name, env)

    def test_the_machines_refusal_is_passed_on(self):
        with patch.object(cli.os, "geteuid", return_value=0), \
                patch.object(cli.subprocess, "run",
                             return_value=_done(json.dumps({"success": False, "error": "Agent 'x' not found"}), 1)):
            self.assertEqual(cli._vv_run_request_command(["agent", "approve", "x"]),
                             (False, "Agent 'x' not found"))


class TheRootCommand(unittest.TestCase):
    def _invoke(self, euid, env=None, applied=None, token="tok"):
        with patch.object(cli.os, "geteuid", return_value=euid), \
                patch.object(cli, "get_config", return_value={"versavoice": {"api_token": token}}), \
                patch.object(cli, "_vv_instance_id", return_value="sha256:abc"), \
                patch.object(cli, "_vv_apply_app_requests_as_root", return_value=applied) as inner, \
                patch.dict(os.environ, env or {}, clear=False):
            os.environ.pop("AGICTL_AGENT_USER", None) if not (env or {}).get("AGICTL_AGENT_USER") else None
            result = CliRunner().invoke(cli.cli, ["system", "apply-requests"])
            kept_config = os.environ.get("AGICTL_CONFIG")
        return result, inner, kept_config

    def test_refused_unless_root_and_never_for_an_agent(self):
        result, inner, _ = self._invoke(1001)
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("as root", result.output)
        inner.assert_not_called()
        result, inner, _ = self._invoke(0, env={"AGICTL_AGENT_USER": "agi-x"})
        self.assertNotEqual(result.exit_code, 0)
        inner.assert_not_called()

    def test_root_applies_this_machines_requests_and_says_what_happened(self):
        result, inner, kept = self._invoke(0, env={"AGICTL_CONFIG": "/tmp/someone-elses.json"},
                                           applied={"done": 1, "failed": 1})
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(json.loads(result.output.strip().splitlines()[-1]),
                         {"success": True, "applied": {"done": 1, "failed": 1}})
        inner.assert_called_once_with("sha256%3Aabc", "tok")
        self.assertIsNone(kept, "the caller's config name is not used")

    def test_it_takes_no_arguments(self):
        result, inner, _ = self._invoke(0)
        self.assertEqual(result.exit_code, 0, result.output)
        bad = CliRunner().invoke(cli.cli, ["system", "apply-requests", "agent", "approve", "x"])
        self.assertNotEqual(bad.exit_code, 0)

    def test_no_token_no_work(self):
        result, inner, _ = self._invoke(0, token="")
        self.assertNotEqual(result.exit_code, 0)
        inner.assert_not_called()


if __name__ == "__main__":
    unittest.main()
