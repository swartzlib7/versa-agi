"""Lifeline on and off through one command (state_realtime_link.md RL-24).

agitop's LIFELINE switch and a request from the VersaVoice app both run
`agictl system lifeline on|off`. Off sets the flag lifeline.sh honours and
comments out the crontab line; on undoes both.
"""

from __future__ import annotations

import importlib.util
import os
import tempfile
import unittest

CORE_INFRA = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_spec = importlib.util.spec_from_file_location(
    "lifeline_switch_under_test", os.path.join(CORE_INFRA, "agictl", "lifeline_switch.py"))
switch = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(switch)

ON = "MAILTO=\n* * * * * /home/watchdog/core-infra/lifeline.sh >> /var/log/x 2>&1\n0 3 * * * /usr/local/bin/other\n"
OFF = "MAILTO=\n#* * * * * /home/watchdog/core-infra/lifeline.sh >> /var/log/x 2>&1\n0 3 * * * /usr/local/bin/other\n"


def _read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


class Crontab:
    def __init__(self, text, fail_write=False):
        self.text = text
        self.fail_write = fail_write
        self.writes = 0

    def read(self, user):
        return self.text

    def write(self, user, text):
        if self.fail_write:
            raise OSError("crontab write failed")
        self.writes += 1
        self.text = text


class TestCrontabText(unittest.TestCase):
    def test_off_comments_the_lifeline_line_and_leaves_the_rest(self):
        self.assertEqual(switch.switched(ON, False), OFF)
        self.assertEqual(switch.switched(OFF, False), OFF)

    def test_on_takes_one_hash_off(self):
        self.assertEqual(switch.switched(OFF, True), ON)
        self.assertEqual(switch.switched(ON, True), ON)

    def test_which_it_is(self):
        self.assertTrue(switch.schedule_on(ON))
        self.assertFalse(switch.schedule_on(OFF))
        self.assertFalse(switch.schedule_on(""))


class TestSwitch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.flag = os.path.join(self.tmp.name, "lifeline.disabled")

    def _switch(self, on, tab):
        return switch.switch(on, "watchdog", flag=self.flag, read=tab.read, write=tab.write)

    def test_off_sets_the_flag_and_the_line(self):
        tab = Crontab(ON)
        self.assertFalse(self._switch(False, tab))
        self.assertTrue(os.path.exists(self.flag))
        self.assertEqual(tab.text, OFF)

    def test_on_removes_the_flag_and_restores_the_line(self):
        tab = Crontab(OFF)
        open(self.flag, "w").close()
        self.assertTrue(self._switch(True, tab))
        self.assertFalse(os.path.exists(self.flag))
        self.assertEqual(tab.text, ON)

    def test_a_flag_alone_means_off_and_on_clears_it_without_a_write(self):
        tab = Crontab(ON)
        open(self.flag, "w").close()
        self.assertFalse(switch.is_on(ON, self.flag))
        self.assertTrue(self._switch(True, tab))
        self.assertEqual(tab.writes, 0)

    def test_switching_to_the_state_it_has_changes_nothing(self):
        tab = Crontab(ON)
        self.assertTrue(self._switch(True, tab))
        self.assertEqual((tab.writes, tab.text), (0, ON))

    def test_a_crontab_that_cannot_be_written_leaves_no_half_switch(self):
        tab = Crontab(ON, fail_write=True)
        with self.assertRaises(OSError):
            self._switch(False, tab)
        self.assertFalse(os.path.exists(self.flag), "the flag is put back as it was")
        tab = Crontab(OFF, fail_write=True)
        open(self.flag, "w").close()
        with self.assertRaises(OSError):
            self._switch(True, tab)
        self.assertTrue(os.path.exists(self.flag))

    def test_no_lifeline_line_cannot_be_switched_on(self):
        tab = Crontab("MAILTO=\n")
        self.assertFalse(self._switch(True, tab))


class TestOneWayIn(unittest.TestCase):
    def test_the_flag_is_the_one_lifeline_honours(self):
        self.assertIn(f'LIFELINE_DISABLED_FLAG="{switch.FLAG}"', _read(os.path.join(CORE_INFRA, "lifeline.sh")))

    def test_the_command_refuses_an_agent_but_answers_status(self):
        source = _read(os.path.join(CORE_INFRA, "agictl", "cli.py"))
        start = source.index('@system.command("lifeline")')
        body = source[start:source.index('@system.command("whoami")')]
        self.assertLess(body.index('if state == "status":'), body.index("_config_caller_is_agent()"))
        self.assertIn("Only the Primary User can switch Lifeline", body)

    def test_agitop_runs_the_command_and_edits_no_crontab_itself(self):
        source = _read(os.path.join(CORE_INFRA, "agitop", "data", "system_reader.py"))
        start = source.index("def toggle_cron(self)")
        body = source[start:source.index("def kill_agents(self")]
        self.assertIn('agictl_as_watchdog(), "system", "lifeline"', body)
        self.assertNotIn('"crontab"', body)
        self.assertNotIn("_set_lifeline_disabled_flag", source)


if __name__ == "__main__":
    unittest.main()
