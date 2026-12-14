"""The closing tip of setup about the Chief agent's connection request.

VersaVoice AI connects the machine's Chief agent as setup registers it, so setup
no longer tells every Primary User to accept a request. The tip is printed only
where the registration step stored that the agent is still waiting.

Run from core-infra::

    python -m unittest harness.tests.test_coa_connection_tip

Nothing here reads a file of the machine: the function is taken out of setup.sh
and run on files in a temporary folder.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import unittest

SRC = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)
))))
SETUP_SH = os.path.join(SRC, "setup.sh")


def _function(name: str) -> str:
    with open(SETUP_SH, encoding="utf-8") as f:
        text = f.read()
    found = re.search(rf"^{name}\(\) \{{\n.*?^\}}\n", text, re.S | re.M)
    if not found:
        raise AssertionError(f"{name}() not found in setup.sh")
    return found.group(0)


class TheTipIsForAWaitingAgentOnly(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.script = os.path.join(self.tmp.name, "fn.sh")
        with open(self.script, "w", encoding="utf-8") as f:
            f.write(_function("coa_connection_waiting"))

    def _waiting(self, content: str | None) -> bool:
        cfg = os.path.join(self.tmp.name, "coa_config.json")
        if content is None:
            if os.path.exists(cfg):
                os.remove(cfg)
        else:
            with open(cfg, "w", encoding="utf-8") as f:
                f.write(content)
        run = subprocess.run(
            ["bash", "-c", '. "$1"; coa_connection_waiting "$2"', "t", self.script, cfg],
            capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(run.stdout, "")
        self.assertEqual(run.stderr, "")
        return run.returncode == 0

    def _config(self, status) -> str:
        return json.dumps({"versavoice": {"sub_account_id": "uid", "status": status}})

    def test_an_agent_still_waiting_gets_the_tip(self) -> None:
        self.assertTrue(self._waiting(self._config("registered")))

    def test_a_connected_agent_gets_no_tip(self) -> None:
        self.assertFalse(self._waiting(self._config("active")))

    def test_an_agent_not_registered_gets_no_tip(self) -> None:
        for status in (None, "", "pending_setup"):
            self.assertFalse(self._waiting(self._config(status)), status)
        self.assertFalse(self._waiting(json.dumps({})))
        self.assertFalse(self._waiting(json.dumps({"versavoice": None})))

    def test_a_file_that_cannot_be_read_gets_no_tip_and_no_noise(self) -> None:
        self.assertFalse(self._waiting(None))
        self.assertFalse(self._waiting("not json"))
        self.assertFalse(self._waiting(""))

    def test_setup_prints_the_tip_only_behind_the_check(self) -> None:
        with open(SETUP_SH, encoding="utf-8") as f:
            text = f.read()
        tips = [m.start() for m in re.finditer(r"accept its connection request", text)]
        self.assertEqual(len(tips), 1)
        # The line above the one that holds the tip.
        before = text[:tips[0]].splitlines()[-2].strip()
        self.assertEqual(before, "if coa_connection_waiting; then")
        self.assertNotIn("if you have not already accepted", text)

    def test_the_accept_step_of_next_steps_is_behind_the_check_too(self) -> None:
        with open(SETUP_SH, encoding="utf-8") as f:
            lines = f.read().splitlines()
        steps = [i for i, line in enumerate(lines) if "Accept the Connection Request" in line]
        self.assertEqual(len(steps), 1)
        above = [line.strip() for line in lines[steps[0] - 6:steps[0]]]
        self.assertIn("if coa_connection_waiting; then", above)
        # No step number is written by hand: the steps count themselves.
        for line in lines:
            if line.startswith("step_arrow") or line.strip().startswith("step_arrow"):
                if "Open the dashboard" in line or "The First Pulse" in line:
                    self.assertIn("${_next_step}.", line)


if __name__ == "__main__":
    unittest.main()
