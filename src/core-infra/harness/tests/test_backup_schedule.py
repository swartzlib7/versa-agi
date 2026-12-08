"""versa-agi-backup: the schedule comes back, and no agent is stopped (state_host_services.md §1.9)."""

from __future__ import annotations

import os
import stat
import subprocess
import sys
import tempfile
import unittest

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)
BACKUP_SH = os.path.join(os.path.dirname(CORE_INFRA), "backup.sh")

from harness.listening import ListeningWindow, closing_message, read_close_request  # noqa: E402

CRON_ON = "TZ=UTC\n*/5 * * * * /home/watchdog/core-infra/lifeline.sh > /dev/null 2>&1\n0 3 * * * /usr/bin/other\n"
CRON_OFF = "TZ=UTC\n#*/5 * * * * /home/watchdog/core-infra/lifeline.sh > /dev/null 2>&1\n0 3 * * * /usr/bin/other\n"


def _block() -> str:
    with open(BACKUP_SH, encoding="utf-8") as fh:
        text = fh.read()
    start = text.index("# ─── Schedule pause")
    end = text.index("# ─── End schedule pause")
    return text[start:end]


class Sandbox:
    """The pause block of backup.sh, run with stand-ins for crontab, pgrep, sleep and agictl."""

    def __init__(self, cron: str, flag: bool = False, busy_polls: int = 0, agents: tuple = ("coa",)):
        self.dir = tempfile.mkdtemp(prefix="backup_sched_")
        self.cron = os.path.join(self.dir, "crontab.txt")
        self.flag = os.path.join(self.dir, "lifeline.disabled")
        self.calls = os.path.join(self.dir, "agictl_calls")
        self.kills = os.path.join(self.dir, "kills")
        self.polls = os.path.join(self.dir, "polls")
        with open(self.cron, "w", encoding="utf-8") as fh:
            fh.write(cron)
        if flag:
            open(self.flag, "w").close()
        with open(self.polls, "w") as fh:
            fh.write(str(busy_polls))
        lines = "\n".join(
            f"echo \"{100 + i} /opt/versa-agi/venv/bin/python -m harness.agent_harness --agent '{a}' --model x\""
            for i, a in enumerate(agents))
        self._tool("crontab", f'if [ "$3" = "-l" ]; then cat "{self.cron}"; else cat > "{self.cron}"; fi\n')
        self._tool("pgrep", f'''case "$1" in
  -af) left=$(cat "{self.polls}"); [ "$left" -gt 0 ] || exit 1
       echo $(( left - 1 )) > "{self.polls}"
{lines}
       ;;
  *) exit 1 ;;
esac
''')
        self._tool("sleep", "exit 0\n")
        self._tool("agictl", f'echo "$*" >> "{self.calls}"\n')
        self._tool("pkill", f'echo "$*" >> "{self.kills}"\n')

    def _tool(self, name: str, body: str) -> None:
        path = os.path.join(self.dir, name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("#!/bin/bash\n" + body)
        os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)

    def run(self, script: str, keep_paused: bool = False, wait_minutes: int = 0):
        env = dict(os.environ, PATH=self.dir + os.pathsep + os.environ["PATH"],
                   VERSA_CRONTAB_BIN=os.path.join(self.dir, "crontab"),
                   VERSA_PGREP_BIN=os.path.join(self.dir, "pgrep"),
                   VERSA_SLEEP_BIN=os.path.join(self.dir, "sleep"),
                   VERSA_AGICTL_BIN=os.path.join(self.dir, "agictl"),
                   VERSA_LIFELINE_DISABLED_FLAG=self.flag)
        prelude = (
            "set -euo pipefail\n"
            "info() { echo \"info: $*\"; }; ok() { echo \"ok: $*\"; }; warn() { echo \"warn: $*\"; }\n"
            "error() { echo \"error: $*\"; exit 1; }\n"
            f"WATCHDOG_USER=$(id -un)\nKEEP_PAUSED={'true' if keep_paused else 'false'}\n"
            f"WAIT_MINUTES={wait_minutes}\nDRY_RUN=false\n")
        return subprocess.run(["bash", "-c", prelude + _block() + "\n" + script], env=env,
                              capture_output=True, text=True, timeout=60)

    def crontab(self) -> str:
        with open(self.cron, encoding="utf-8") as fh:
            return fh.read()

    def read(self, path: str) -> str:
        try:
            with open(path, encoding="utf-8") as fh:
                return fh.read()
        except OSError:
            return ""


class TestSchedulePause(unittest.TestCase):
    def test_the_schedule_is_off_during_the_backup_and_back_after_it(self):
        box = Sandbox(CRON_ON)
        result = box.run("trap backup_exit EXIT\nschedule_pause\n"
                         f"cat '{box.cron}'; test -e '{box.flag}' && echo FLAG\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("#*/5 * * * * /home/watchdog/core-infra/lifeline.sh", result.stdout)
        self.assertIn("0 3 * * * /usr/bin/other", result.stdout, "other lines are left alone")
        self.assertIn("FLAG", result.stdout, "the off flag stops the link and the file monitor too")
        self.assertEqual(box.crontab(), CRON_ON)
        self.assertFalse(os.path.exists(box.flag))

    def test_a_backup_that_fails_puts_the_schedule_back(self):
        box = Sandbox(CRON_ON)
        result = box.run("trap backup_exit EXIT\nschedule_pause\nerror 'folder too large'\n")
        self.assertEqual(result.returncode, 1)
        self.assertIn("The schedule is back as it was", result.stdout)
        self.assertEqual(box.crontab(), CRON_ON)
        self.assertFalse(os.path.exists(box.flag))

    def test_a_backup_that_is_cut_off_puts_the_schedule_back(self):
        box = Sandbox(CRON_ON)
        result = box.run("trap backup_exit EXIT\ntrap 'exit 143' TERM HUP\nschedule_pause\nkill -TERM $$\n"
                         "/bin/sleep 5\n")
        self.assertEqual(result.returncode, 143)
        self.assertEqual(box.crontab(), CRON_ON)
        self.assertFalse(os.path.exists(box.flag))

    def test_a_schedule_that_was_off_stays_off(self):
        box = Sandbox(CRON_OFF, flag=True)
        result = box.run("trap backup_exit EXIT\nschedule_pause\n"
                         "echo \"paused=${SCHEDULE_CRON_PAUSED} flag=${SCHEDULE_FLAG_SET}\"\n")
        self.assertIn("paused=false flag=false", result.stdout)
        self.assertEqual(box.crontab(), CRON_OFF)
        self.assertTrue(os.path.exists(box.flag))

    def test_keep_paused_leaves_it_off_only_when_the_backup_finished(self):
        box = Sandbox(CRON_ON)
        box.run("trap backup_exit EXIT\nschedule_pause\n", keep_paused=True)
        self.assertEqual(box.crontab(), CRON_OFF)
        self.assertTrue(os.path.exists(box.flag))
        box = Sandbox(CRON_ON)
        box.run("trap backup_exit EXIT\nschedule_pause\nexit 1\n", keep_paused=True)
        self.assertEqual(box.crontab(), CRON_ON)
        self.assertFalse(os.path.exists(box.flag))

    def test_a_failed_backup_leaves_no_staging_folder(self):
        box = Sandbox(CRON_ON)
        staging = os.path.join(box.dir, "staging")
        box.run(f"trap backup_exit EXIT\nschedule_pause\nSTAGING_DIR='{staging}'\nmkdir -p \"$STAGING_DIR\"\nexit 1\n")
        self.assertFalse(os.path.exists(staging))


class TestCyclesWait(unittest.TestCase):
    def test_it_asks_open_chats_to_close_and_waits_for_the_cycle(self):
        box = Sandbox(CRON_ON, busy_polls=4, agents=("coa", "researcher"))
        result = box.run("cycles_wait && echo WAITED\n")
        self.assertIn("WAITED", result.stdout, result.stdout + result.stderr)
        self.assertIn("Every cycle has ended", result.stdout)
        self.assertEqual(box.read(box.calls).splitlines(),
                         ["agent chat-close coa --reason backup", "agent chat-close researcher --reason backup"])
        self.assertEqual(box.read(box.kills), "", "the backup never stops an agent")

    def test_nothing_running_is_not_a_wait(self):
        box = Sandbox(CRON_ON, busy_polls=0)
        result = box.run("cycles_wait && echo WAITED\n")
        self.assertIn("No agent is in a cycle", result.stdout)
        self.assertEqual(box.read(box.calls), "")

    def test_the_wait_limit_stops_the_backup_and_no_agent(self):
        box = Sandbox(CRON_ON, busy_polls=10_000)
        result = box.run("cycles_wait || echo GAVE_UP\n", wait_minutes=1)
        self.assertIn("GAVE_UP", result.stdout, result.stdout + result.stderr)
        self.assertIn("Still in a cycle after 1 min: coa", result.stdout)
        self.assertEqual(box.read(box.kills), "")

    def test_without_a_limit_it_waits_as_long_as_the_cycle_runs(self):
        box = Sandbox(CRON_ON, busy_polls=2_000)  # far past the old 60 seconds
        result = box.run("cycles_wait && echo WAITED\n")
        self.assertIn("WAITED", result.stdout, result.stdout + result.stderr)


class TestBackupScript(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(BACKUP_SH, encoding="utf-8") as fh:
            cls.text = fh.read()

    def test_no_agent_is_stopped_anywhere_in_the_backup(self):
        self.assertNotIn("pkill", self.text)
        self.assertNotIn("kill -9", self.text)

    def test_the_exit_handler_is_set_before_the_pause(self):
        self.assertLess(self.text.index("trap backup_exit EXIT"), self.text.index("\n  schedule_pause\n"))
        self.assertLess(self.text.index("\n  schedule_pause\n"), self.text.index("if ! cycles_wait; then"))
        self.assertLess(self.text.index("if ! cycles_wait; then"), self.text.index("# ─── Step 3: Stage Backup"))

    def test_the_archive_holds_the_crontab_as_it_was_found(self):
        self.assertIn('_cron_out="${SCHEDULE_CRON_FOUND}"', self.text)

    def test_it_refuses_to_run_inside_an_agents_own_cycle(self):
        self.assertLess(self.text.index("if _own_agent=$(started_by_agent); then"),
                        self.text.index("trap backup_exit EXIT"))
        proc = tempfile.mkdtemp(prefix="backup_proc_")
        parent = "4100"
        for pid, cmd, ppid in ((parent, "/opt/venv/bin/python\0-m\0harness.agent_harness\0--agent\0coa\0", "1"),):
            os.makedirs(os.path.join(proc, pid))
            with open(os.path.join(proc, pid, "cmdline"), "w") as fh:
                fh.write(cmd)
            with open(os.path.join(proc, pid, "status"), "w") as fh:
                fh.write(f"Name:\tpython\nPPid:\t{ppid}\n")
        box = Sandbox(CRON_ON)
        # $$ inside the test shell is not 4242, so walk from a made-up child of the harness.
        script = (f"mkdir -p '{proc}'/$$ && printf 'bash\\0' > '{proc}'/$$/cmdline && "
                  f"printf 'PPid:\\t{parent}\\n' > '{proc}'/$$/status\n"
                  f"VERSA_PROC_DIR='{proc}' started_by_agent && echo INSIDE\n")
        result = box.run(script)
        self.assertEqual(result.stdout.split(), ["coa", "INSIDE"], result.stdout + result.stderr)
        result = box.run("started_by_agent || echo OUTSIDE\n")
        self.assertIn("OUTSIDE", result.stdout)


class TestBackupCloseReason(unittest.TestCase):
    def test_the_harness_reads_a_backup_close_request(self):
        with tempfile.NamedTemporaryFile("w", suffix="chat_close", delete=False) as fh:
            fh.write("coa-1796719682 backup\n")
        self.addCleanup(os.unlink, fh.name)
        self.assertEqual(read_close_request(fh.name, "coa-1796719682"), "backup")
        self.assertIsNone(read_close_request(fh.name, "coa-1796719999"), "a request for another cycle")

    def test_only_an_open_chat_is_closed(self):
        with tempfile.NamedTemporaryFile("w", suffix="chat_close", delete=False) as fh:
            fh.write("coa-1 backup\n")
        self.addCleanup(os.unlink, fh.name)
        window = ListeningWindow(15, None, pu_ids={"pu"}, agent_ids=set(), env={}, close_file=fh.name, cycle_id="coa-1")
        self.assertFalse(window.should_wait(), "a cycle woken by a task has no window to close")
        window.note_rows([{"from_user_id": "pu", "direction": "received"}])
        self.assertTrue(window.should_wait())
        self.assertEqual(window.close_reason(), "backup")

    def test_the_agent_is_told_why_and_not_that_the_primary_user_closed_it(self):
        text = closing_message("backup", 15)
        self.assertIn("backup", text)
        self.assertNotIn("Primary User closed", text)
        self.assertIn("agictl cycle end", text)


if __name__ == "__main__":
    unittest.main()
