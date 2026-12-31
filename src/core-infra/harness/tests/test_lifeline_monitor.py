"""Lifeline side of long-running cycles (state_long_cycles.md §1.1–§1.4, §1.8).

The monitor and the exit handling are bash. These tests run the real text
from lifeline.sh with fast polls and stand-ins for `log` and `pkill`.
"""

import os
import subprocess
import tempfile
import time
import unittest
import uuid

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _lifeline() -> str:
    with open(os.path.join(CORE_INFRA, "lifeline.sh"), encoding="utf-8") as handle:
        return handle.read()


def _monitor_function(text: str) -> str:
    start = text.index("monitor_runaway() {")
    return text[start:text.index("\n}\n", start) + 3]


class _Monitor:
    """monitor_runaway from lifeline.sh, running in the background with fast polls."""

    def __init__(self, test, lines=100, size_kb=2048, stall_limit=0, old_heartbeat=False,
                 limit=None, moved=None, cycle="coa-7", grace=0, env=None):
        """``limit``: what Lifeline writes at the spawn, "<limit> <longest cycle>" in epoch
        seconds. ``moved``: what the harness wrote when a person moved the limit."""
        self.tmp = tempfile.TemporaryDirectory()
        test.addCleanup(self.close)
        self.name = f"t-{uuid.uuid4().hex[:10]}"
        self.result = os.path.join(self.tmp.name, "result.json")
        self.heartbeat = os.path.join(self.tmp.name, "heartbeat")
        self.log = os.path.join(self.tmp.name, "log")
        self.runaway = f"/tmp/versa-agi-runaway-{self.name}"
        self.stall = f"/tmp/versa-agi-stall-{self.name}"
        self.timeout = f"/tmp/versa-agi-timeout-{self.name}"
        self.limit_start = os.path.join(self.tmp.name, "limit_start")
        self.limit = os.path.join(self.tmp.name, "limit")
        if limit is not None:
            with open(self.limit_start, "w", encoding="utf-8") as handle:
                handle.write(limit)
        if moved is not None:
            with open(self.limit, "w", encoding="utf-8") as handle:
                handle.write(moved)
        open(self.result, "w").close()
        if old_heartbeat:
            open(self.heartbeat, "w").close()
            os.utime(self.heartbeat, (1000, 1000))
        script = (
            f"log() {{ echo \"LOG $*\" >> '{self.log}'; }}\n"
            f"pkill() {{ echo \"PKILL $*\" >> '{self.log}'; }}\n"
            + _monitor_function(_lifeline())
            + f"monitor_runaway '{self.result}' agi-x '{self.name}' {lines} {size_kb} "
              f"'{self.heartbeat}' {stall_limit} '' '{self.limit_start}' '{self.limit}' '{cycle}' {grace}\n"
        )
        env = dict(os.environ, VERSA_MONITOR_POLL_SECONDS="0.05", VERSA_MONITOR_SAMPLE_POLLS="2",
                   **(env or {}))
        self.proc = subprocess.Popen(["bash", "-c", script], env=env)

    def write_lines(self, count, width=10):
        with open(self.result, "a", encoding="utf-8") as handle:
            handle.write(("x" * width + "\n") * count)

    def beat(self):
        open(self.heartbeat, "a").close()
        os.utime(self.heartbeat, None)

    def wait_for(self, path, seconds=4.0) -> bool:
        end = time.time() + seconds
        while time.time() < end:
            if os.path.exists(path):
                return True
            time.sleep(0.05)
        return False

    def read(self, path) -> str:
        with open(path, encoding="utf-8") as handle:
            return handle.read()

    def close(self):
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait()
        for path in (self.runaway, self.stall, self.timeout):
            try:
                os.remove(path)
            except OSError:
                pass
        self.tmp.cleanup()


class TestRollingRunawayWindow(unittest.TestCase):
    """LRC-05: growth in the last 15 samples, not the cycle total."""

    def test_a_long_cycle_passes_the_total_without_tripping(self):
        m = _Monitor(self, lines=100)
        m.write_lines(60)
        time.sleep(2.2)                 # more than 15 samples: the 60 lines leave the window
        m.write_lines(60)               # 120 in total, 60 in the window
        time.sleep(0.6)
        self.assertFalse(os.path.exists(m.runaway))
        self.assertIsNone(m.proc.poll())

    def test_a_flood_inside_the_window_trips(self):
        m = _Monitor(self, lines=100)
        m.write_lines(60)
        time.sleep(2.2)
        m.write_lines(150)
        self.assertTrue(m.wait_for(m.runaway))
        self.assertIn("result_lines:lines=", m.read(m.runaway))
        self.assertIn("in 15 min", m.read(m.runaway))
        m.proc.wait(timeout=3)
        log = m.read(m.log)
        self.assertIn("PKILL -u agi-x -f harness.agent_harness", log)
        self.assertIn("RUNAWAY:", log)

    def test_size_growth_trips(self):
        m = _Monitor(self, lines=100000, size_kb=1)
        m.write_lines(3, width=600)
        self.assertTrue(m.wait_for(m.runaway))
        self.assertIn("result_size:size=", m.read(m.runaway))

    def test_session_files_and_turn_marker_are_gone(self):
        text = _lifeline()
        self.assertNotIn("session-*", text)
        self.assertNotIn("TURN_MARKER", text)
        self.assertNotIn("BASELINE_SESSION_SIZE", text)


class TestStallTimer(unittest.TestCase):
    """LRC-04, Lifeline side."""

    def test_a_beating_harness_is_left_alone_then_stopped_when_it_goes_quiet(self):
        m = _Monitor(self, stall_limit=1)
        end = time.time() + 2.5
        while time.time() < end:
            m.beat()
            time.sleep(0.2)
        self.assertFalse(os.path.exists(m.stall))
        self.assertTrue(m.wait_for(m.stall, seconds=5))
        self.assertIn("no heartbeat for", m.read(m.stall))
        m.proc.wait(timeout=3)
        log = m.read(m.log)
        self.assertIn("PKILL -u agi-x -f harness.agent_harness", log)
        self.assertIn("STALL:", log)
        self.assertFalse(os.path.exists(m.runaway))

    def test_a_heartbeat_left_by_an_earlier_cycle_does_not_trip_at_once(self):
        m = _Monitor(self, stall_limit=2, old_heartbeat=True)
        time.sleep(0.8)
        self.assertFalse(os.path.exists(m.stall))
        self.assertTrue(m.wait_for(m.stall, seconds=5))     # still stalls once the limit passes

    def test_limit_zero_is_off(self):
        m = _Monitor(self, stall_limit=0)
        time.sleep(1.5)
        self.assertFalse(os.path.exists(m.stall))
        self.assertIsNone(m.proc.poll())


class TestTimeLimitStop(unittest.TestCase):
    """state_live_chat.md P11 rule 9, rule 11: the monitor stops a harness still running
    past the time limit in force plus the grace. The limit is the one Lifeline set at the
    spawn, or the later one the harness wrote when a person moved it, never past the
    longest cycle."""

    def setUp(self):
        self.now = int(time.time())

    def _stopped(self, m, seconds=2.0):
        return m.wait_for(m.timeout, seconds)

    def test_a_harness_past_its_limit_and_the_grace_is_stopped(self):
        m = _Monitor(self, limit=f"{self.now - 10} {self.now + 5000}")
        self.assertTrue(self._stopped(m))
        m.proc.wait(timeout=3)
        self.assertRegex(m.read(m.timeout), r"^time limit \d\d:\d\d \+ 0m grace$")
        log = m.read(m.log)
        self.assertIn("PKILL -u agi-x -f harness.agent_harness", log)
        self.assertIn("still running past its time limit", log)

    def test_before_the_limit_plus_the_grace_it_runs_on(self):
        m = _Monitor(self, limit=f"{self.now - 10} {self.now + 5000}", grace=300)
        time.sleep(0.5)
        self.assertFalse(os.path.exists(m.timeout))
        self.assertIsNone(m.proc.poll())

    def test_a_limit_a_person_moved_holds(self):
        m = _Monitor(self, limit=f"{self.now - 10} {self.now + 5000}",
                     moved=f"coa-7 {self.now + 3000}\n")
        time.sleep(0.5)
        self.assertFalse(os.path.exists(m.timeout))
        self.assertIsNone(m.proc.poll())

    def test_the_moved_limit_is_read_at_every_check(self):
        m = _Monitor(self, limit=f"{self.now + 1} {self.now + 5000}")
        with open(m.limit, "w", encoding="utf-8") as handle:       # the harness moves it in time
            handle.write(f"coa-7 {self.now + 3}\n")
        time.sleep(1.6)
        self.assertFalse(os.path.exists(m.timeout))
        self.assertTrue(self._stopped(m, 4.0))                      # and is stopped at the moved limit
        self.assertIn("moved from", m.read(m.timeout))
        self.assertIn("by a person in the cycle", m.read(m.timeout))

    def test_never_past_the_longest_cycle(self):
        m = _Monitor(self, limit=f"{self.now - 100} {self.now - 10}",
                     moved=f"coa-7 {self.now + 3000}\n")
        self.assertTrue(self._stopped(m))

    def test_a_file_of_another_cycle_moves_nothing(self):
        m = _Monitor(self, limit=f"{self.now - 10} {self.now + 5000}",
                     moved=f"coa-6 {self.now + 3000}\n")
        self.assertTrue(self._stopped(m))

    def test_a_cycle_without_an_id_reads_its_own_file(self):
        m = _Monitor(self, limit=f"{self.now - 10} {self.now + 5000}",
                     moved=f"- {self.now + 3000}\n", cycle="")
        time.sleep(0.5)
        self.assertFalse(os.path.exists(m.timeout))

    def test_a_moved_limit_is_never_earlier_than_the_first(self):
        m = _Monitor(self, limit=f"{self.now + 3000} {self.now + 5000}",
                     moved=f"coa-7 {self.now - 500}\n")
        time.sleep(0.5)
        self.assertFalse(os.path.exists(m.timeout))

    def test_anything_but_a_number_in_the_harness_file_moves_nothing(self):
        # The file is written under the agent's account: it is read as two words and never run.
        marker = os.path.join(tempfile.gettempdir(), f"versa-agi-test-{uuid.uuid4().hex}")
        self.addCleanup(lambda: os.path.exists(marker) and os.remove(marker))
        for text in ("coa-7 soon\n", f"coa-7 $(touch {marker})\n", "coa-7 99999999999999999999\n",
                     "coa-7\n", ""):
            m = _Monitor(self, limit=f"{self.now - 10} {self.now + 5000}", moved=text)
            self.assertTrue(self._stopped(m), text)
            m.close()
        self.assertFalse(os.path.exists(marker))

    def test_without_lifelines_file_nothing_is_stopped_for_time(self):
        # Before the spawn is counted, or when the file could not be written: `timeout` holds.
        for limit in (None, "", "soon later", "100"):
            m = _Monitor(self, limit=limit, moved=f"coa-7 {self.now - 500}\n")
            time.sleep(0.4)
            self.assertFalse(os.path.exists(m.timeout), limit)
            self.assertIsNone(m.proc.poll())
            m.close()

    def test_after_a_sleep_the_grace_counts_from_the_wake(self):
        # The harness closes the cycle itself at its first step after the wake.
        m = _Monitor(self, limit=f"{self.now - 10} {self.now + 5000}", grace=300,
                     env={"VERSA_MONITOR_SLEEP_GAP": "-1"})      # every check counts as a wake
        time.sleep(0.5)
        self.assertFalse(os.path.exists(m.timeout))
        self.assertIn("the machine slept", m.read(m.log))

    def test_the_other_checks_still_run(self):
        m = _Monitor(self, lines=100, limit=f"{self.now + 3000} {self.now + 5000}")
        m.write_lines(150)
        self.assertTrue(m.wait_for(m.runaway))
        self.assertFalse(os.path.exists(m.timeout))


class TestExitHandling(unittest.TestCase):
    """LRC-03, LRC-04, LRC-06, LRC-09: what Lifeline does with each exit code."""

    def setUp(self):
        self.text = _lifeline()

    def _outcomes(self, exit_code, stall=False):
        start = self.text.index("  # ─── Stall Handler")
        end = self.text.index("  _vv_activity end --outcome")
        with tempfile.TemporaryDirectory() as tmp:
            sentinel = os.path.join(tmp, "stall")
            if stall:
                with open(sentinel, "w", encoding="utf-8") as handle:
                    handle.write("no heartbeat for 700s (limit 600s)")
            script = (
                "set -uo pipefail\n"
                f"EXIT_CODE={exit_code}\nSTALL_SENTINEL='{sentinel}'\n"
                + self.text[start:end]
                + '\necho "${EXIT_CODE}|${ACTIVITY_OUTCOME}|${STALL_INFO}"\n'
            )
            out = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stderr)
            return out.stdout.strip().split("|")

    def test_outcomes_sent_to_versavoice(self):
        self.assertEqual(self._outcomes(0)[:2], ["0", "ok"])
        self.assertEqual(self._outcomes(53)[:2], ["53", "step_limit"])
        self.assertEqual(self._outcomes(54)[:2], ["54", "timeout"])
        self.assertEqual(self._outcomes(55)[:2], ["55", "loop"])
        self.assertEqual(self._outcomes(124)[:2], ["124", "timeout"])
        self.assertEqual(self._outcomes(99)[:2], ["99", "runaway"])
        self.assertEqual(self._outcomes(1)[:2], ["1", "crash"])

    def test_a_stall_becomes_exit_97_with_its_own_outcome(self):
        code, outcome, info = self._outcomes(143, stall=True)
        self.assertEqual((code, outcome), ("97", "stall"))
        self.assertIn("no heartbeat for 700s", info)

    def test_every_outcome_lifeline_sends_is_one_agictl_accepts(self):
        import re
        sent = set(re.findall(r'ACTIVITY_OUTCOME="(\w+)"', self.text))
        with open(os.path.join(CORE_INFRA, "agictl", "cli.py"), encoding="utf-8") as fh:
            cli = fh.read()
        listed = re.search(r'ACTIVITY_OUTCOMES = \(([^)]*)\)', cli).group(1)
        accepted = set(re.findall(r'"(\w+)"', listed))
        self.assertEqual(sent, accepted)
        self.assertEqual(accepted, {"ok", "timeout", "runaway", "step_limit", "stall", "loop", "shutdown", "crash"})

    def test_time_limit_queues_a_resume_and_logs(self):
        i = self.text.index('if [ "${EXIT_CODE}" -eq 54 ]; then')
        block = self.text[i:i + 300]
        self.assertIn('touch "${STEP_RESUME_SENTINEL}"', block)
        self.assertIn("LIMIT: ${AGENT_NAME} time limit reached", self.text)
        self.assertIn("LOOP: ${AGENT_NAME} stopped", self.text)
        self.assertIn("STALL: ${AGENT_NAME} stopped by the stall timer", self.text)

    def test_breaker_counts_loop_and_stall_but_not_the_time_limit(self):
        self.assertEqual(self.text.count("exit_code IN (1, 42, 55, 97, 99)"), 2)
        self.assertNotIn("exit_code IN (1, 42, 99)", self.text)

    def test_backstop_is_the_limit_plus_grace_and_the_range_is_30_to_240(self):
        self.assertIn('if [ "${AGENT_TIMEOUT_MIN}" -gt 240 ]; then AGENT_TIMEOUT_MIN=240; fi', self.text)
        self.assertIn("TIMEOUT_GRACE_MIN=5", self.text)
        # The harness still gets the limit itself, not the backstop.
        self.assertIn("DEADLINE_EPOCH=$(( SPAWN_EPOCH + AGENT_TIMEOUT_MIN * 60 ))", self.text)
        # The monitor holds the limit in force plus the grace (state_live_chat.md P11 rule 9).
        self.assertIn('"${LIMIT_START_FILE}" "${LIMIT_FILE}" "${CURRENT_CYCLE_ID:-}" '
                      '"$(( TIMEOUT_GRACE_MIN * 60 ))" &', self.text)

    def test_timeout_holds_the_longest_cycle(self):
        # P11 rule 11: 4 hours from the start, whatever the agent's limit and whoever writes.
        self.assertIn("LONGEST_CYCLE_MIN=240", self.text)
        self.assertIn('TIMEOUT_DURATION="$(( LONGEST_CYCLE_MIN + TIMEOUT_GRACE_MIN ))m"', self.text)
        self.assertNotIn('TIMEOUT_DURATION="$(( AGENT_TIMEOUT_MIN', self.text)
        self.assertIn("CEILING_EPOCH=$(( SPAWN_EPOCH + LONGEST_CYCLE_MIN * 60 ))", self.text)
        self.assertIn('echo "${DEADLINE_EPOCH} ${CEILING_EPOCH}" > "${LIMIT_START_FILE}"', self.text)

    def test_the_harness_gets_what_it_needs_to_move_the_limit(self):
        self.assertIn("--deadline-epoch '${DEADLINE_EPOCH}' --limit-minutes '${AGENT_TIMEOUT_MIN}' "
                      "--ceiling-epoch '${CEILING_EPOCH}'", self.text)
        self.assertIn("export VERSA_LIMIT_FILE='${LIMIT_FILE}'", self.text)
        self.assertIn('LIMIT_FILE="${CYCLES_DIR}/limit"', self.text)
        # Lifeline's own file is where the agent cannot write; neither is left from an earlier cycle.
        self.assertIn('LIMIT_START_FILE="${CYCLE_RUN_DIR}/limit_start"', self.text)
        start = self.text.index('LIMIT_START_FILE="${CYCLE_RUN_DIR}/limit_start"')
        before_monitor = self.text[start:self.text.index("monitor_runaway \"${RESULT_FILE}\"", start)]
        self.assertIn('rm -f "${LIMIT_START_FILE}"', before_monitor)
        self.assertIn('sudo -u "${AGENT_USER}" rm -f "${LIMIT_FILE}"', before_monitor)

    def test_versavoice_is_told_the_longest_cycle_as_the_latest_end(self):
        # The app and the API count a cycle past this time as asleep: it must not be the
        # first limit, which a person in the cycle moves.
        self.assertIn('--hard-cap-epoch "$(( CEILING_EPOCH + TIMEOUT_GRACE_MIN * 60 ))"', self.text)
        self.assertNotIn('--hard-cap-epoch "$(( DEADLINE_EPOCH', self.text)

    def _time_limit_stop(self, exit_code, info=None):
        start = self.text.index("  # ─── Time Limit Stop")
        end = self.text.index("  # ─── Stall Handler")
        i = self.text.index("    124) if [ -n \"${TIMEOUT_INFO}\" ]; then")
        log_case = self.text[i:self.text.index("fi ;;", i) + 5]
        with tempfile.TemporaryDirectory() as tmp:
            sentinel = os.path.join(tmp, "timeout")
            if info is not None:
                with open(sentinel, "w", encoding="utf-8") as handle:
                    handle.write(info)
            script = (
                "set -uo pipefail\nlog() { echo \"$*\"; }\n"
                f"EXIT_CODE={exit_code}\nTIMEOUT_SENTINEL='{sentinel}'\nAGENT_NAME=coa\n"
                "TIMEOUT_DURATION=245m\nLONGEST_CYCLE_MIN=240\n"
                + self.text[start:end]
                + 'echo "${EXIT_CODE}"\ncase ${EXIT_CODE} in\n' + log_case + "\nesac\n"
            )
            out = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stderr)
            self.assertFalse(os.path.exists(sentinel))
            return out.stdout.strip().splitlines()

    def test_a_stop_by_the_monitor_is_exit_124_with_the_limit_in_the_log(self):
        info = "time limit 23:20, moved from 22:11 by a person in the cycle + 5m grace"
        self.assertEqual(self._time_limit_stop(143, info),
                         ["124", f"TIMEOUT: coa stopped by the backstop ({info})"])

    def test_a_stop_by_timeout_names_the_longest_cycle(self):
        self.assertEqual(self._time_limit_stop(124), [
            "124", "TIMEOUT: coa stopped by the backstop after 245m (the longest cycle, 240m + grace)"])

    def test_another_exit_code_is_left_alone(self):
        self.assertEqual(self._time_limit_stop(54), ["54"])

    def test_stall_limit_is_ten_minutes_and_twenty_for_a_local_model(self):
        self.assertIn("STALL_LIMIT_SECONDS=600", self.text)
        self.assertIn('if [ "${IS_LOCAL_MODEL}" = true ]; then STALL_LIMIT_SECONDS=1200; fi', self.text)

    def test_harness_gets_the_heartbeat_file_and_the_local_flag(self):
        self.assertIn("export VERSA_HEARTBEAT_FILE='${HEARTBEAT_FILE}'", self.text)
        self.assertIn("export VERSA_LOCAL_MODEL='1'", self.text)
        self.assertIn('"${HEARTBEAT_FILE}" "${STALL_LIMIT_SECONDS}" "${ACTIVITY_OPEN_MARKER}" \\\n', self.text)


if __name__ == "__main__":
    unittest.main()
