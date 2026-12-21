"""A sleep that waits for an agent: the agents are asked to pause (§1.6.6).

state_host_services.md §1.6.6; the desktop's side is state_versa_desktop.md
§4.105. Run from core-infra:
  python -m unittest harness.tests.test_sleep_notice
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from unittest.mock import patch

CORE_INFRA = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
SRC = os.path.dirname(CORE_INFRA)
sys.path.insert(0, CORE_INFRA)
sys.path.insert(0, os.path.join(CORE_INFRA, "agictl"))

NOTICE = os.path.join(CORE_INFRA, "scripts", "sleep_notice.sh")
SLEEP_LIB = os.path.join(CORE_INFRA, "scripts", "sleep_hold.sh")
LIFELINE = os.path.join(CORE_INFRA, "lifeline.sh")

from harness.listening import (  # noqa: E402
    ListeningWindow, closing_message, read_close_request, sleep_message,
)


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _write_exec(path: str, body: str) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("#!/usr/bin/env bash\n" + textwrap.dedent(body))
    os.chmod(path, 0o755)


class TestSleepNoticeScript(unittest.TestCase):
    """sleep_notice.sh with a fake pgrep and agictl."""

    PROC = {
        "coa": "4101 /usr/local/lib/versa-agi/venv/bin/python -m harness.agent_harness --agent coa --system-file /x",
        "outreach": "4102 /usr/local/lib/versa-agi/venv/bin/python3.12 -m harness.agent_harness --agent outreach --model m",
    }

    def _run(self, agents=("coa",), asleep="40"):
        tmp = tempfile.mkdtemp()
        state_dir = os.path.join(tmp, "state")
        os.makedirs(state_dir)
        procs, calls, susp = (os.path.join(tmp, n) for n in ("procs", "calls", "susp"))
        with open(procs, "w", encoding="utf-8") as handle:
            handle.write("".join(self.PROC[a] + "\n" for a in agents))
        with open(susp, "w", encoding="utf-8") as handle:
            handle.write(asleep + "\n")
        open(calls, "w").close()
        _write_exec(os.path.join(tmp, "pgrep"), f"""
            if [ "$1" = "-af" ]; then cat {procs}; fi
            [ -s {procs} ]
        """)
        _write_exec(os.path.join(tmp, "agictl"), f"""
            echo "agictl $*" >> {calls}
        """)
        log = os.path.join(tmp, "lifeline.log")
        env = {**os.environ, "VERSA_STATE_DIR": state_dir, "VERSA_LIFELINE_LOG": log,
               "VERSA_SUSPENDED_FILE": susp, "VERSA_PGREP_BIN": os.path.join(tmp, "pgrep"),
               "VERSA_AGICTL_BIN": os.path.join(tmp, "agictl")}
        result = subprocess.run(["bash", NOTICE], env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        flag = os.path.join(state_dir, "sleep_wanted")
        return {
            "calls": _read(calls).splitlines(),
            "log": _read(log) if os.path.exists(log) else "",
            "flag": _read(flag).split() if os.path.exists(flag) else None,
        }

    def test_each_running_agent_is_asked_once_to_pause(self):
        out = self._run(agents=("coa", "outreach"))
        self.assertEqual(out["calls"], [
            "agictl agent chat-close coa --reason sleep",
            "agictl agent chat-close outreach --reason sleep",
        ])
        self.assertIn("asking coa outreach to pause and hand over", out["log"])

    def test_the_flag_holds_the_time_and_the_seconds_asleep_so_far(self):
        out = self._run(asleep="77")
        self.assertEqual(len(out["flag"]), 2)
        self.assertLess(abs(int(out["flag"][0]) - time.time()), 10)
        self.assertEqual(out["flag"][1], "77")

    def test_no_agent_in_a_cycle_only_sets_the_flag(self):
        out = self._run(agents=())
        self.assertEqual(out["calls"], [])
        self.assertIsNotNone(out["flag"])
        self.assertIn("no agent is in a cycle", out["log"])

    def test_it_stops_nothing_and_does_not_sleep_the_computer(self):
        text = _read(NOTICE)
        for word in ("pkill", "kill ", "systemctl suspend", "poweroff"):
            self.assertNotIn(word, text)


class TestSleepWantedInLifeline(unittest.TestCase):
    """Lifeline's block, run on its own with a fake flag, uptime, sleep count and pgrep."""

    @classmethod
    def setUpClass(cls):
        text = _read(LIFELINE)
        start = text.index("# ─── Sleep wanted")
        cls.block = text[start:text.index("# ─── End sleep wanted", start)]
        cls.text = text

    def _run(self, flag_age=None, asleep_then=10, asleep_now=10, uptime=50000, running=True,
             ide=False, raw=None):
        tmp = tempfile.mkdtemp()
        uptime_file, flag, susp = (os.path.join(tmp, n) for n in ("uptime", "sleep_wanted", "susp"))
        with open(uptime_file, "w", encoding="utf-8") as handle:
            handle.write(f"{uptime}.42 100.00\n")
        with open(susp, "w", encoding="utf-8") as handle:
            handle.write(f"{asleep_now}\n")
        if raw is not None:
            with open(flag, "w", encoding="utf-8") as handle:
                handle.write(raw)
        elif flag_age is not None:
            with open(flag, "w", encoding="utf-8") as handle:
                handle.write(f"{int(time.time()) - flag_age} {asleep_then}\n")
        _write_exec(os.path.join(tmp, "pgrep"), f"exit {0 if running else 1}\n")
        script = (
            "set -euo pipefail\nlog() { echo \"LOG $*\"; }\n"
            f"IDE_GENERATE={'true' if ide else 'false'}\n{self.block}\necho CONTINUED\n"
        )
        env = {**os.environ, "VERSA_UPTIME_FILE": uptime_file, "VERSA_SLEEP_FLAG": flag,
               "VERSA_SUSPENDED_FILE": susp, "VERSA_PGREP_BIN": os.path.join(tmp, "pgrep")}
        result = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout, os.path.exists(flag)

    def test_while_a_sleep_is_wanted_no_agent_is_started(self):
        out, kept = self._run(flag_age=30)
        self.assertIn("LOG SLEEP: a sleep is wanted — no agents are started", out)
        self.assertNotIn("CONTINUED", out)
        self.assertTrue(kept)

    def test_a_cycle_still_running_keeps_the_hold_past_two_minutes(self):
        out, kept = self._run(flag_age=1800, running=True)
        self.assertNotIn("CONTINUED", out)
        self.assertTrue(kept)

    def test_after_the_wake_agents_start_again(self):
        out, kept = self._run(flag_age=30, asleep_then=10, asleep_now=3610)
        self.assertIn("has slept and is awake again", out)
        self.assertIn("CONTINUED", out)
        self.assertFalse(kept)

    def test_a_sleep_taken_back_is_dropped_two_minutes_after_the_last_cycle(self):
        out, kept = self._run(flag_age=60, running=False)
        self.assertNotIn("CONTINUED", out)
        self.assertTrue(kept)
        out, kept = self._run(flag_age=130, running=False)
        self.assertIn("the sleep was taken back", out)
        self.assertIn("CONTINUED", out)
        self.assertFalse(kept)

    def test_a_flag_from_before_the_boot_or_too_old_or_unreadable_is_dropped(self):
        for kwargs in ({"flag_age": 9000, "uptime": 600}, {"flag_age": 16000}, {"raw": "nonsense\n"}):
            out, kept = self._run(**kwargs)
            self.assertIn("CONTINUED", out, kwargs)
            self.assertFalse(kept, kwargs)

    def test_no_flag_and_ide_prompt_runs_continue(self):
        self.assertEqual(self._run()[0].strip(), "CONTINUED")
        out, kept = self._run(flag_age=30, ide=True)
        self.assertEqual(out.strip(), "CONTINUED")
        self.assertTrue(kept)

    def test_it_comes_after_the_shutdown_hold_and_before_any_work(self):
        self.assertLess(self.text.index("# ─── End shutdown hold"), self.text.index("# ─── Sleep wanted"))
        self.assertLess(self.text.index("# ─── Sleep wanted"), self.text.index("# ─── Cycle Monitor"))


class TestSleepNoticeSetup(unittest.TestCase):
    """install_sleep_notice: the script, the unit, the one-unit permission."""

    def _sh(self, body, tmp, rules=True):
        stub = os.path.join(tmp, "bin")
        os.makedirs(stub, exist_ok=True)
        _write_exec(os.path.join(stub, "systemctl"), """
            echo "$*" >> "$CALLS"
        """)
        if rules:
            os.makedirs(os.path.join(tmp, "rules.d"), exist_ok=True)
        env = dict(os.environ, PATH=f"{stub}:{os.environ['PATH']}", CALLS=os.path.join(tmp, "calls"),
                   SLEEP_NOTICE_SCRIPT=os.path.join(tmp, "lib", "sleep_notice.sh"),
                   SLEEP_NOTICE_UNIT_FILE=os.path.join(tmp, "system", "versa-agi-sleep-notice.service"),
                   SLEEP_NOTICE_RULE_FILE=os.path.join(tmp, "rules.d", "50-versa-agi-sleep-notice.rules"))
        os.makedirs(os.path.join(tmp, "system"), exist_ok=True)
        return subprocess.run(["bash", "-c", f'source "{SLEEP_LIB}"\n{body}\n'], env=env,
                              capture_output=True, text=True, timeout=30)

    def test_installs_all_three_and_removes_all_three(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self._sh(f'install_sleep_notice "{CORE_INFRA}" true', tmp).returncode, 0)
            unit = _read(os.path.join(tmp, "system", "versa-agi-sleep-notice.service"))
            self.assertIn("Type=oneshot", unit)
            self.assertIn(f"ExecStart={os.path.join(tmp, 'lib', 'sleep_notice.sh')}", unit)
            self.assertNotIn("[Install]", unit)  # started on demand, never at boot
            self.assertEqual(_read(os.path.join(tmp, "lib", "sleep_notice.sh")), _read(NOTICE))
            self.assertTrue(os.access(os.path.join(tmp, "lib", "sleep_notice.sh"), os.X_OK))
            self.assertEqual(self._sh(f'install_sleep_notice "{CORE_INFRA}" true', tmp).returncode, 1, "already current")
            self.assertEqual(self._sh(f'install_sleep_notice "{CORE_INFRA}" false', tmp).returncode, 0)
            for path in (("system", "versa-agi-sleep-notice.service"), ("lib", "sleep_notice.sh"),
                         ("rules.d", "50-versa-agi-sleep-notice.rules")):
                self.assertFalse(os.path.exists(os.path.join(tmp, *path)), path)
            self.assertEqual(self._sh(f'install_sleep_notice "{CORE_INFRA}" false', tmp).returncode, 1)

    def test_the_rule_allows_starting_that_one_unit_from_an_active_local_session(self):
        with tempfile.TemporaryDirectory() as tmp:
            self._sh(f'install_sleep_notice "{CORE_INFRA}" true', tmp)
            rule = _read(os.path.join(tmp, "rules.d", "50-versa-agi-sleep-notice.rules"))
            self.assertIn('action.id == "org.freedesktop.systemd1.manage-units"', rule)
            self.assertIn('action.lookup("unit") == "versa-agi-sleep-notice.service"', rule)
            self.assertIn('action.lookup("verb") == "start"', rule)
            self.assertIn("subject.local && subject.active", rule)
            self.assertEqual(rule.count("polkit.Result.YES"), 1)

    def test_without_a_rules_folder_the_unit_is_still_installed(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self._sh(f'install_sleep_notice "{CORE_INFRA}" true', tmp, rules=False).returncode, 0)
            self.assertTrue(os.path.exists(os.path.join(tmp, "system", "versa-agi-sleep-notice.service")))
            self.assertFalse(os.path.exists(os.path.join(tmp, "rules.d")))

    def test_setup_uninstall_and_backup_know_it(self):
        setup = _read(os.path.join(SRC, "setup.sh"))
        self.assertIn('install_sleep_notice "${SRC_CORE_INFRA}" "${_SLEEP_HOLD}"', setup)
        uninstall = _read(os.path.join(SRC, "uninstall.sh"))
        backup = _read(os.path.join(SRC, "backup.sh"))
        for name in ("versa-agi-sleep-notice.service", "50-versa-agi-sleep-notice.rules"):
            self.assertIn(name, uninstall)
            self.assertIn(name, backup)


class TestSleepInTheCycle(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "chat_close")

    def _write(self, text):
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write(text)

    def test_the_request_is_read_for_this_cycle_only(self):
        self._write("coa-7 sleep\n")
        self.assertEqual(read_close_request(self.path, "coa-7"), "sleep")
        self.assertIsNone(read_close_request(self.path, "coa-8"))

    def test_the_message_says_pause_hand_over_and_end(self):
        text = sleep_message()
        for part in ("asked this computer to sleep", "start nothing new", "progress journal",
                     "done, next, blockers", "agictl cycle end", "when the computer wakes"):
            self.assertIn(part, text)
        # A quiet open chat gets the same words when its window is closed for sleep.
        self.assertEqual(closing_message("sleep", 15), text)

    def test_an_open_chat_closes_for_it(self):
        self._write("coa-7 sleep\n")
        window = ListeningWindow(15, close_file=self.path, cycle_id="coa-7", env={})
        self.assertEqual(window.close_reason(), "sleep")

    def test_the_harness_tells_it_once_at_a_safe_point(self):
        text = _read(os.path.join(CORE_INFRA, "harness", "agent_harness.py"))
        self.assertIn('elif gate_open and not sleep_told and _sleep_requested():', text)
        self.assertLess(text.index("_shutdown_requested() if gate_open and not shutdown_told"),
                        text.index("not sleep_told and _sleep_requested()"), "shutdown comes first")
        self.assertIn('if close_reason == "sleep":\n                        sleep_told = True', text)


@unittest.skipIf(importlib.util.find_spec("click") is None,
                 "click is not installed in this interpreter; the agictl interpreter runs these")
class TestToldAfterTheWake(unittest.TestCase):
    """The next cycle's wake block says the last one was paused for a sleep (S3)."""

    def test_only_for_the_cycle_the_notice_named(self):
        import agictl.cli as agictl_cli
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, "chat_close"), "w", encoding="utf-8") as handle:
                handle.write("web-dev-12 sleep\n")
            with patch.object(agictl_cli.agent_paths, "state_dir", return_value=tmp):
                self.assertTrue(agictl_cli._paused_for_sleep("web-dev", "web-dev-12"))
                self.assertFalse(agictl_cli._paused_for_sleep("web-dev", "web-dev-13"))
            with open(os.path.join(tmp, "chat_close"), "w", encoding="utf-8") as handle:
                handle.write("web-dev-12 backup\n")
            with patch.object(agictl_cli.agent_paths, "state_dir", return_value=tmp):
                self.assertFalse(agictl_cli._paused_for_sleep("web-dev", "web-dev-12"))
            with patch.object(agictl_cli.agent_paths, "state_dir", return_value=os.path.join(tmp, "none")):
                self.assertFalse(agictl_cli._paused_for_sleep("web-dev", "web-dev-12"))

    def test_the_wake_block_carries_the_line(self):
        import agictl.cli as agictl_cli
        text = _read(os.path.join(CORE_INFRA, "agictl", "cli.py"))
        self.assertIn('if _paused_for_sleep(agent_name, last["id"]):\n        lines.append(PAUSED_FOR_SLEEP_NOTE)', text)
        self.assertIn("PAUSED FOR A SLEEP", agictl_cli.PAUSED_FOR_SLEEP_NOTE)
        self.assertIn("Carry on from the handover", agictl_cli.PAUSED_FOR_SLEEP_NOTE)


if __name__ == "__main__":
    unittest.main()
