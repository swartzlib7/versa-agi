"""PERM-D1: who may switch an agent's external comms, activate, deactivate or approve it.

state_agent_account_permissions.md §1.3 and PERM-D1 (the Primary User, 2026-12-19):
`toggle-comms`, `activate` and `deactivate` run for the Primary User and for COA;
`approve` for the Primary User only. Every other account is refused, a subagent
acting on itself included. The caller is the account sudo names.
"""

from __future__ import annotations

import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from decision_case import DecisionCase, cli  # noqa: E402

try:
    from click.testing import CliRunner
except ImportError:  # the harness interpreter has no click
    CliRunner = None


@unittest.skipIf(cli is None, "click not installed in this interpreter")
class TestAgentSwitches(DecisionCase):
    def comms(self, name):
        return self.agents("SELECT can_message_connections FROM agents WHERE name=?", (name,))[0][0]

    def inactive(self, name):
        return self.agents("SELECT inactive FROM agents WHERE name=?", (name,))[0][0]

    def as_account(self, args, account):
        """Run a command for an account that is no agent's (a person's own login)."""
        env = {k: v for k, v in os.environ.items()
               if k not in ("AGICTL_AGENT_USER", "VERSA_AGENT_NAME", "AGICTL_CONFIG")}
        env["AGICTL_AGENT_USER"] = account
        try:
            runner = CliRunner(mix_stderr=False)
        except TypeError:
            runner = CliRunner()
        with mock.patch.dict(os.environ, env, clear=True):
            return runner.invoke(cli.cli, args)

    # ── a subagent is refused ──

    def test_a_subagent_cannot_switch_its_own_comms_on(self):
        result = self.invoke(["agent", "toggle-comms", "iris", "--on"], caller="iris")
        self.assertEqual(result.exit_code, 1, result.stdout)
        self.assertIn("only COA or the Primary User can switch an agent's external comms", result.stdout)
        self.assertEqual(self.comms("iris"), 0)

    def test_a_subagent_cannot_switch_another_agents_comms(self):
        result = self.invoke(["agent", "toggle-comms", "otto"], caller="iris")
        self.assertEqual(result.exit_code, 1, result.stdout)
        self.assertEqual(self.comms("otto"), 0)

    def test_a_subagent_cannot_activate_or_deactivate(self):
        self.set_agent("otto", None, 1)
        result = self.invoke(["agent", "activate", "otto"], caller="iris")
        self.assertEqual(result.exit_code, 1, result.stdout)
        self.assertIn("only COA or the Primary User can activate an agent", result.stdout)
        self.assertEqual(self.inactive("otto"), 1)
        result = self.invoke(["agent", "deactivate", "iris"], caller="otto")
        self.assertEqual(result.exit_code, 1, result.stdout)
        self.assertIn("only COA or the Primary User can deactivate an agent", result.stdout)
        self.assertEqual(self.inactive("iris"), 0)

    def test_an_account_that_is_no_agents_is_refused(self):
        result = self.as_account(["agent", "toggle-comms", "iris", "--on"], "someone")
        self.assertEqual(result.exit_code, 1, result.stdout)
        self.assertEqual(self.comms("iris"), 0)
        result = self.as_account(["agent", "deactivate", "iris"], "someone")
        self.assertEqual(result.exit_code, 1, result.stdout)
        self.assertEqual(self.inactive("iris"), 0)

    def test_a_name_the_caller_passes_does_not_make_it_coa(self):
        """The agent is looked up from the account; VERSA_AGENT_NAME is not asked."""
        env = {"AGICTL_AGENT_USER": "agi-iris", "VERSA_AGENT_NAME": "coa"}
        with mock.patch.dict(os.environ, env):
            result = self.as_account(["agent", "toggle-comms", "iris", "--on"], "agi-iris")
        self.assertEqual(result.exit_code, 1, result.stdout)
        self.assertEqual(self.comms("iris"), 0)

    # ── COA and the Primary User ──

    def test_coa_switches_comms_on_and_off(self):
        out = self.answer(["agent", "toggle-comms", "iris", "--on"], caller="coa")
        self.assertTrue(out["success"], out)
        self.assertEqual((out["state"], self.comms("iris")), ("enabled", 1))
        out = self.answer(["agent", "toggle-comms", "iris", "--off"], caller="coa")
        self.assertEqual((out["state"], self.comms("iris")), ("disabled", 0))

    def test_off_stays_off_and_on_stays_on(self):
        """An emergency "off" must never turn comms on (the bare command flips)."""
        for _ in range(2):
            self.answer(["agent", "toggle-comms", "iris", "--off"], caller="coa")
            self.assertEqual(self.comms("iris"), 0)
        for _ in range(2):
            self.answer(["agent", "toggle-comms", "iris", "--on"])
            self.assertEqual(self.comms("iris"), 1)

    def test_without_on_or_off_it_flips(self):
        self.answer(["agent", "toggle-comms", "iris"])
        self.assertEqual(self.comms("iris"), 1)
        self.answer(["agent", "toggle-comms", "iris"])
        self.assertEqual(self.comms("iris"), 0)

    def test_coa_deactivates_and_activates(self):
        out = self.answer(["agent", "deactivate", "iris"], caller="coa")
        self.assertTrue(out["success"], out)
        self.assertEqual(self.inactive("iris"), 1)
        out = self.answer(["agent", "activate", "iris"], caller="coa")
        self.assertTrue(out["success"], out)
        self.assertEqual(self.inactive("iris"), 0)

    def test_the_primary_user_deactivates_and_activates(self):
        self.answer(["agent", "deactivate", "otto"])
        self.assertEqual(self.inactive("otto"), 1)
        self.answer(["agent", "activate", "otto"])
        self.assertEqual(self.inactive("otto"), 0)

    def test_the_system_account_is_the_primary_user(self):
        """A request from the VersaVoice app is applied by the system account."""
        result = self.as_account(["agent", "toggle-comms", "iris", "--on"], "watchdog")
        self.assertEqual(result.exit_code, 0, result.stdout)
        self.assertEqual(self.comms("iris"), 1)

    def test_coa_always_has_comms(self):
        out = self.answer(["agent", "toggle-comms", "coa", "--off"], caller="coa")
        self.assertFalse(out["success"], out)
        self.assertIn("always has comms enabled", out["error"])

    # ── approve is the Primary User's alone ──

    def test_coa_cannot_approve(self):
        self.set_agent("iris", "pending_approval", 1)
        result = self.invoke(["agent", "approve", "iris"], caller="coa")
        self.assertEqual(result.exit_code, 1, result.stdout)
        self.assertIn("only the Primary User can approve an agent", result.stdout)
        self.assertEqual(self.agents("SELECT status FROM agents WHERE name='iris'")[0][0], "pending_approval")

    def test_a_subagent_cannot_approve(self):
        self.set_agent("otto", "pending_approval", 1)
        result = self.invoke(["agent", "approve", "otto"], caller="iris")
        self.assertEqual(result.exit_code, 1, result.stdout)
        self.assertIn("only the Primary User can approve an agent", result.stdout)

    def test_the_primary_user_gets_past_the_check(self):
        out = self.answer(["agent", "approve", "nobody"])
        self.assertNotIn("Permission denied", json.dumps(out))
        self.assertIn("not found", out["error"])


if __name__ == "__main__":
    unittest.main()
