"""A change made on this machine reaches the VersaVoice app (state_realtime_link.md RL-35),
and Live Link has a Settings tab of its own in agitop (RL-34).

Found by the Primary User 2026-12-11: Live Link switched off in the app, on
again in agitop, and the app kept showing off. The machine sent its state at
the sync interval, on new mail and on a request from the app, never after a
change made on the machine itself. Now Lifeline and the link service run
`agictl system sync-instance --if-changed` every minute: it compares what the
app shows with what was sent last and syncs only when they differ.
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

import importlib.util
import json
import os
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from click.testing import CliRunner

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)
sys.path.insert(0, os.path.join(CORE_INFRA, "agictl"))

import agictl.cli as cli  # noqa: E402
import vv_requests  # noqa: E402

LIFELINE = os.path.join(CORE_INFRA, "lifeline.sh")
RUNNER = os.path.join(CORE_INFRA, "scripts", "versa_agi_link.py")
MODAL = os.path.join(CORE_INFRA, "agitop", "panels", "system_settings_modal.py")
STYLES = os.path.join(CORE_INFRA, "agitop", "agitop.tcss")

_spec = importlib.util.spec_from_file_location("versa_agi_link_state_change", RUNNER)
link = importlib.util.module_from_spec(_spec)
sys.modules["versa_agi_link_state_change"] = link
_spec.loader.exec_module(link)


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _system(**changes) -> dict:
    state = {
        "version": "3.14.4",
        "requests": ["agent_approve", "lifeline", "setting"],
        "lifeline": "on",
        "link": {"state": "up", "detail": "3 agents"},
        "settings": {"features.live_link": True, "features.live_call": False,
                     "live_chat.idle_minutes": 15, "versavoice.sync_interval": "1hr"},
        "liveCallBlocked": "",
        "credit": [{"provider": "openai", "balanceUsd": 12.5}],
    }
    state.update(changes)
    return state


def _agents(**changes) -> list:
    amy = {"name": "amy", "uid": "u-amy", "status": "idle", "inactive": False,
           "protected": False, "pausedUntil": None, "externalComms": False}
    amy.update(changes)
    return [{"name": "coa", "uid": "u-coa", "status": "idle", "inactive": False,
             "protected": True, "pausedUntil": None, "externalComms": True}, amy]


class TheFingerprint(unittest.TestCase):
    def setUp(self):
        self.base = vv_requests.shown_state_fingerprint(_system(), _agents())

    def test_the_same_state_gives_the_same_text(self):
        self.assertEqual(self.base, vv_requests.shown_state_fingerprint(_system(), _agents()))
        self.assertEqual(self.base, vv_requests.shown_state_fingerprint(_system(), list(reversed(_agents()))),
                         "the order of the agents does not matter")

    def test_what_changes_by_itself_is_left_out(self):
        same = [
            (_system(credit=[]), _agents()),
            (_system(link={"state": "up", "detail": "4 agents"}), _agents()),
            (_system(), _agents(status="active")),       # resting ↔ working, every cycle
            (_system(), _agents(status="reviewing")),    # a word the agent wrote with `agent status set`
            (_system(), _agents(uid="")),
        ]
        for system, agents in same:
            self.assertEqual(self.base, vv_requests.shown_state_fingerprint(system, agents))

    def test_a_switch_or_setting_the_app_shows_changes_it(self):
        settings = dict(_system()["settings"])
        changed = [
            (_system(lifeline="off"), _agents()),
            (_system(link={"state": "off", "detail": ""}), _agents()),
            (_system(link={"state": "down", "detail": "x"}), _agents()),
            (_system(settings=dict(settings, **{"features.live_link": False})), _agents()),
            (_system(settings=dict(settings, **{"features.live_call": True})), _agents()),
            (_system(settings=dict(settings, **{"live_chat.idle_minutes": 30})), _agents()),
            (_system(settings=dict(settings, **{"versavoice.sync_interval": "6hr"})), _agents()),
            (_system(liveCallBlocked="no call model set"), _agents()),
            # What calls run on: the choice, and what each of the two can do here.
            (_system(settings=dict(settings, **{"live_call.voice_route": "openai"})), _agents()),
            (_system(liveCallVoice={"route": "versavoice", "routes": {
                "versavoice": {"usable": True, "reason": ""}, "openai": {"usable": True, "reason": ""}}}), _agents()),
            (_system(liveCallVoice={"route": "versavoice", "routes": {
                "versavoice": {"usable": True, "reason": ""}, "openai": {"usable": False, "reason": "no_key"}}}),
             _agents()),
            (_system(liveCallVoice={"route": "openai", "routes": {
                "versavoice": {"usable": False, "reason": "not_offered"}, "openai": {"usable": True, "reason": ""}}}),
             _agents()),
            (_system(version="3.14.5"), _agents()),
            (_system(), _agents(inactive=True)),
            (_system(), _agents(status="circuit_breaker")),
            (_system(), _agents(status="halted")),
            (_system(), _agents(status="pending_approval")),
            (_system(), _agents(status="removal_requested")),
            (_system(), _agents(status="ide")),
            (_system(), _agents(status="invalid_config")),
            # IDE mode: turned on, turned on again (a new session), a loop armed, changed, run out.
            (_system(ide=vv_requests.ide_state("ide", {"last_on": "2026-12-14T09:00:00Z"})), _agents()),
            (_system(ide=vv_requests.ide_state("ide", {"last_on": "2026-12-14T11:00:00Z"})), _agents()),
            (_system(ide=vv_requests.ide_state("ide", {"last_on": "2026-12-14T11:00:00Z", "loop": {
                "every_minutes": 15, "ends_at": "2026-12-14T19:00:00Z", "max_idle": 0}})), _agents()),
            (_system(ide=vv_requests.ide_state("ide", {"last_on": "2026-12-14T11:00:00Z", "loop": {
                "every_minutes": 30, "ends_at": "2026-12-14T19:00:00Z", "max_idle": 0}})), _agents()),
            (_system(ide=vv_requests.ide_state("ide", {"last_on": "2026-12-14T11:00:00Z", "loop": {
                "every_minutes": 30, "ended_at": "2026-12-14T19:00:00Z"}})), _agents()),
            (_system(), _agents(pausedUntil=1797000000)),
            # RL-38: a subagent's External Comms switched in agitop or by COA.
            (_system(), _agents(externalComms=True)),
            (_system(), _agents()[:1]),
        ]
        seen = {self.base}
        for system, agents in changed:
            text = vv_requests.shown_state_fingerprint(system, agents)
            self.assertNotIn(text, seen, (system, agents))
            seen.add(text)

    def test_a_state_with_parts_missing_never_raises(self):
        for system, agents in ((None, None), ({}, []), ({"link": "up"}, ["x", None])):
            self.assertEqual(len(vv_requests.shown_state_fingerprint(system, agents)), 32)


class WhenItIsSent(unittest.TestCase):
    def test_same_wait_send(self):
        due = vv_requests.shown_state_due
        self.assertEqual(due("a", {"sent": "a"}, 1000), "same")
        self.assertEqual(due("b", {"sent": "a"}, 1000), "send")
        self.assertEqual(due("a", {}, 1000), "send", "nothing sent yet, as after the update")
        self.assertEqual(due("b", {"sent": "a", "tried": "b", "triedAt": 900}, 1000), "wait")
        self.assertEqual(due("b", {"sent": "a", "tried": "b", "triedAt": 700}, 1000), "send",
                         "five minutes after a failed try it is tried again")
        self.assertEqual(due("c", {"sent": "a", "tried": "b", "triedAt": 990}, 1000), "send",
                         "a further change is not held back by the earlier failure")
        self.assertEqual(due("b", {"sent": "a", "tried": "b", "triedAt": "x"}, 1000), "send")
        self.assertEqual(due("b", {"sent": "a", "tried": "b", "triedAt": 2000}, 1000), "send",
                         "a time in the future (a clock set back) does not hold it for ever")

    def test_the_file_is_replaced_whoever_wrote_it_last(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, vv_requests.SHOWN_STATE_FILE)
            self.assertEqual(vv_requests.read_shown_state(path), {})
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("not json")
            os.chmod(path, 0o444)          # as if another account had written it
            self.assertEqual(vv_requests.read_shown_state(path), {})
            self.assertTrue(vv_requests.write_shown_state(path, {"sent": "a"}))
            self.assertEqual(vv_requests.read_shown_state(path), {"sent": "a"})
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o644)
            self.assertEqual(os.listdir(folder), [vv_requests.SHOWN_STATE_FILE], "no temporary file is left")

    def test_a_folder_that_cannot_be_written_is_reported(self):
        self.assertFalse(vv_requests.write_shown_state("/proc/no-such-folder/state", {"sent": "a"}))


class TheCommand(unittest.TestCase):
    """`agictl system sync-instance --if-changed`."""

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = os.path.join(self.folder.name, vv_requests.SHOWN_STATE_FILE)
        self.api = []
        self.payload = {"system": _system(), "agents": _agents(), "coaAutonomous": False}
        self.put_ok = True
        self.put_more = {}
        # VersaVoice AI's answer on its live calling, as the machine keeps it.
        self.offer = os.path.join(self.folder.name, "offer")
        kept = patch.dict(os.environ, {"AGICTL_VV_VOICE_OFFER": self.offer})
        kept.start()
        self.addCleanup(kept.stop)

    def _api(self, path, token, method="GET", body=None, **kw):
        self.api.append((method, path))
        if method == "PUT":
            return {"success": self.put_ok, "counts": {}, **self.put_more}
        return {"decisions": []}

    def _invoke(self, *args, interval="1hr", token="tok", now_state=None):
        now_state = now_state or vv_requests.shown_state_fingerprint(_system(), _agents())
        config = {"versavoice": {"api_token": token, "coa_autonomous_synced": False}}
        with patch.object(cli, "get_config", return_value=config), \
                patch("comms.hold_instance_sync_lock", return_value=True), \
                patch("comms.api_request", side_effect=self._api), \
                patch.object(cli, "_vv_read_sync_interval", return_value=interval), \
                patch.object(cli, "_vv_shown_state_now", return_value=now_state), \
                patch.object(cli, "_vv_shown_state_path", return_value=self.path), \
                patch.object(cli, "_vv_instance_id", return_value="sha256:abc"), \
                patch.object(cli, "_vv_instance_label", return_value="box"), \
                patch.object(cli, "_vv_apply_app_requests", return_value=None), \
                patch.object(cli, "_collect_instance_payload", return_value=(dict(self.payload), None)), \
                patch.object(cli, "_local_coa_autonomous", return_value=False), \
                patch.object(cli, "_vv_write_last_sync"):
            done = CliRunner().invoke(cli.system_sync_instance, list(args))
        lines = [line for line in done.output.splitlines() if line.strip()]
        return done.exit_code, json.loads(lines[-1])

    def test_the_first_check_sends_and_the_next_one_does_not(self):
        code, out = self._invoke("--if-changed")
        self.assertEqual((code, out["success"], out["changed"], out["sent"]), (0, True, True, True))
        self.assertEqual([method for method, _ in self.api], ["PUT", "GET"])
        self.api.clear()
        code, out = self._invoke("--if-changed")
        self.assertEqual((code, out), (0, {"success": True, "changed": False}))
        self.assertEqual(self.api, [], "no API call when nothing changed")

    def test_a_change_on_the_machine_sends_once(self):
        self._invoke("--if-changed")
        self.api.clear()
        settings = dict(_system()["settings"], **{"features.live_link": False})
        self.payload = {"system": _system(settings=settings), "agents": _agents(), "coaAutonomous": False}
        changed = vv_requests.shown_state_fingerprint(self.payload["system"], _agents())
        code, out = self._invoke("--if-changed", now_state=changed)
        self.assertTrue(out["sent"])
        self.assertEqual(len(self.api), 2)
        self.api.clear()
        _, out = self._invoke("--if-changed", now_state=changed)
        self.assertEqual(out, {"success": True, "changed": False})

    def test_any_sync_keeps_what_it_sent(self):
        # The hourly sync, or one started by a request from the app: the next check finds nothing to do.
        code, out = self._invoke()
        self.assertEqual(code, 0)
        self.assertNotIn("changed", out)
        self.api.clear()
        _, out = self._invoke("--if-changed")
        self.assertEqual(out, {"success": True, "changed": False})
        self.assertEqual(self.api, [])

    def test_every_sync_keeps_versavoice_ais_answer_on_its_live_calling(self):
        import live_call_config as lcc
        self.put_more = {"liveCallVoice": {"offered": True, "reason": "", "thinkingLevels": ["low", "medium"],
                                           "model": "gemini-live-1", "modelName": "Gemini Live 1"}}
        code, _ = self._invoke()
        self.assertEqual(code, 0)
        kept = lcc.read_voice_offer(self.offer)
        self.assertEqual((kept.offered, kept.model_name, kept.thinking_levels),
                         (True, "Gemini Live 1", ("low", "medium")))
        self.put_more = {"liveCallVoice": {"offered": False, "reason": "not_open"}}
        self._invoke()
        self.assertIs(lcc.read_voice_offer(self.offer).offered, False)

    def test_a_versavoice_api_that_says_nothing_about_it_leaves_what_is_kept(self):
        import live_call_config as lcc
        self._invoke()
        self.assertFalse(os.path.exists(self.offer))
        lcc.write_voice_offer({"offered": True, "reason": ""}, self.offer)
        self._invoke()
        self.assertIs(lcc.read_voice_offer(self.offer).offered, True)

    def test_a_sync_that_failed_keeps_nothing(self):
        self.put_ok = False
        self.put_more = {"liveCallVoice": {"offered": True, "reason": ""}}
        self._invoke()
        self.assertFalse(os.path.exists(self.offer))

    def test_a_failed_send_is_tried_again_after_five_minutes_not_every_minute(self):
        self.put_ok = False
        code, out = self._invoke("--if-changed")
        self.assertEqual((code, out["success"]), (1, False))
        self.api.clear()
        code, out = self._invoke("--if-changed")
        self.assertEqual((code, out["changed"], out["sent"]), (0, True, False))
        self.assertEqual(self.api, [], "held back: no API call")
        state = vv_requests.read_shown_state(self.path)
        state["triedAt"] -= vv_requests.SHOWN_STATE_RETRY_SECONDS
        vv_requests.write_shown_state(self.path, state)
        self.put_ok = True
        code, out = self._invoke("--if-changed")
        self.assertTrue(out["sent"])

    def test_with_sync_to_vv_off_nothing_is_sent(self):
        code, out = self._invoke("--if-changed", interval="off")
        self.assertEqual((code, out["changed"]), (0, False))
        self.assertEqual(self.api, [])
        self.assertFalse(os.path.exists(self.path))

    def test_without_a_token_the_check_is_quiet_and_the_plain_sync_still_says_so(self):
        code, out = self._invoke("--if-changed", token="")
        self.assertEqual((code, out["success"], out["changed"]), (0, True, False))
        code, out = self._invoke(token="")
        self.assertEqual((code, out["success"]), (1, False))

    def test_a_state_file_that_cannot_be_written_sends_nothing_and_says_why(self):
        self.path = "/proc/no-such-folder/state"
        code, out = self._invoke("--if-changed")
        self.assertEqual((code, out["success"]), (1, False))
        self.assertIn("/proc/no-such-folder/state", out["error"])
        self.assertEqual(self.api, [], "otherwise every check would sync again")

    def test_the_check_asks_no_provider_for_credit(self):
        source = _read(os.path.join(CORE_INFRA, "agictl", "cli.py"))
        start = source.index("def _vv_machine_state():")
        body = source[start:source.index("\ndef ", start + 10)]
        self.assertNotIn("provider_balances", body)
        start = source.index("def _vv_shown_state_now():")
        body = source[start:source.index("\ndef ", start + 10)]
        self.assertIn("_vv_machine_state()", body)
        self.assertNotIn("_vv_system_state()", body)


class Lifeline(unittest.TestCase):
    """The check on Lifeline's pass, with a stand-in for agictl."""

    def _function(self, name: str = "_vv_sync_if_changed") -> str:
        text = _read(LIFELINE)
        start = text.index(f"\n{name}() {{\n") + 1
        return text[start:text.index("\n}\n", start) + 3]

    def _run(self, answer: str, exit_code: int = 0, *, enabled="true", synced="false", config=True,
             ide_generate=None, name="_vv_sync_if_changed", call="_vv_sync_if_changed"):
        with tempfile.TemporaryDirectory() as folder:
            agictl = os.path.join(folder, "agictl")
            with open(agictl, "w", encoding="utf-8") as handle:
                handle.write(f"#!/bin/sh\necho \"$@\" >> {folder}/calls\ncat <<'EOF'\n{answer}\nEOF\nexit {exit_code}\n")
            os.chmod(agictl, 0o755)
            ini = os.path.join(folder, "setup.ini")
            with open(ini, "w", encoding="utf-8") as handle:
                handle.write(f"[versavoice]\nenabled={enabled}\nsync_interval=1hr\n")
            cfg = os.path.join(folder, "coa_config.json")
            if config:
                open(cfg, "w", encoding="utf-8").close()
            stamp = os.path.join(folder, "stamp")
            function = (self._function(name)
                        .replace("/usr/local/bin/agictl", agictl)
                        .replace("/etc/versa-agi/coa_config.json", cfg)
                        .replace("/var/lib/versa-agi/coa/.vv_instance_sync_at", stamp))
            mode = "" if ide_generate is None else f"IDE_GENERATE={ide_generate}\n"
            script = (f"set -u\nlog() {{ echo \"LOG $*\"; }}\nSETUP_INI={ini}\nAGENTS_DB={folder}/agents.db\n{mode}"
                      f"_VV_INSTANCE_SYNCED_THIS_TICK={synced}\n{function}\n{call}\n"
                      "echo \"SYNCED ${_VV_INSTANCE_SYNCED_THIS_TICK}\"\n")
            done = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30)
            calls = _read(os.path.join(folder, "calls")) if os.path.exists(os.path.join(folder, "calls")) else ""
            return done.stdout, calls, os.path.exists(stamp)

    def test_nothing_changed_is_silent(self):
        out, calls, stamped = self._run('{"success": true, "changed": false}')
        self.assertEqual(calls.strip(), "system sync-instance --if-changed")
        self.assertEqual(out.strip(), "SYNCED false")
        self.assertFalse(stamped)

    def test_a_sent_change_is_logged_and_counts_as_this_pass_sync(self):
        out, _, stamped = self._run('{"success": true, "counts": {}, "changed": true, "sent": true}')
        self.assertIn("LOG VV instance sync (changed on this machine) — sent", out)
        self.assertIn("SYNCED true", out)
        self.assertTrue(stamped, "the interval starts again, as after any sync")

    def test_a_change_held_back_after_a_failure_is_silent(self):
        out, _, stamped = self._run('{"success": true, "changed": true, "sent": false, "reason": "x"}')
        self.assertEqual(out.strip(), "SYNCED false")
        self.assertFalse(stamped)

    def test_a_failure_is_logged_with_its_reason(self):
        out, _, stamped = self._run('{"success": false, "error": "instance upsert failed"}', 1)
        self.assertIn("WARN: VV instance sync (changed on this machine) failed", out)
        self.assertIn("instance upsert failed", out)
        self.assertIn("SYNCED false", out)
        self.assertFalse(stamped)

    def test_not_run_when_this_pass_already_synced_messaging_is_off_or_there_is_no_config(self):
        for kw in ({"synced": "true"}, {"enabled": "false"}, {"config": False}):
            _, calls, _ = self._run('{"success": true, "changed": false}', **kw)
            self.assertEqual(calls, "", kw)

    def test_a_pass_that_only_writes_the_ide_session_file_never_syncs(self):
        """state_coa_ide_mode.md IDE-46. "IDE mode on" asked in the VersaVoice app is applied inside an
        instance sync, which holds the sync lock while Lifeline writes the session file. A sync started
        by that pass would wait on the lock until the session file timed out, and the mode would never
        come on from the app."""
        answer = '{"success": true, "counts": {}, "changed": true, "sent": true}'
        for name, call in (("_vv_sync_if_changed", "_vv_sync_if_changed"),
                           ("_vv_run_instance_sync", "_vv_run_instance_sync inbox"),
                           ("_vv_run_instance_sync", "_vv_run_instance_sync force")):
            out, calls, stamped = self._run(answer, ide_generate="true", name=name, call=call)
            self.assertEqual(calls, "", call)
            self.assertIn("SYNCED false", out, call)
            self.assertFalse(stamped, call)
            # Every other pass syncs as before, the mode named or not.
            for mode in ("false", None):
                _, calls, _ = self._run(answer, ide_generate=mode, name=name, call=call)
                self.assertIn("system sync-instance", calls, (call, mode))

    def test_it_runs_on_the_minute_pass_only_and_not_with_sync_off(self):
        text = _read(LIFELINE)
        self.assertIn('if [ -z "${ONLY_AGENT}" ] && [ -n "${_vv_sync_interval}" ] '
                      '&& [ "${_vv_sync_interval}" != "off" ]; then\n  _vv_sync_if_changed\nfi', text)
        self.assertLess(text.index('_vv_run_instance_sync "${_vv_sync_interval}"'),
                        text.index("\n  _vv_sync_if_changed\n"),
                        "after the interval sync, so one pass never syncs twice")


class TheLinkService(unittest.TestCase):
    """The same check once a minute, with Live Link on or off (a machine whose Lifeline is off)."""

    def test_it_runs_with_live_link_off_and_logs_only_what_was_sent(self):
        stop = threading.Event()
        logs, checks = [], []
        answers = ["", "done", "failed (instance upsert failed)"]
        ran = threading.Event()

        def check():
            checks.append(1)
            line = answers[len(checks) - 1]
            if len(checks) == len(answers):
                ran.set()
            return line

        def state(name, detail):
            if len(checks) >= len(answers):
                ran.wait(5)
                stop.set()

        with patch.object(link, "OFF_RECHECK_SECONDS", 0.05):
            link.run("/core/lifeline.sh", stop=stop, agents_of=lambda: [], enabled=lambda: False,
                     state=state, log=logs.append, state_check=check)
        for _ in range(100):
            if len([line for line in logs if "changed on this machine" in line]) >= 2:
                break
            stop.wait(0.05)
        self.assertGreaterEqual(len(checks), 3)
        self.assertIn("changed on this machine — instance sync done", logs)
        self.assertIn("changed on this machine — instance sync failed (instance upsert failed)", logs)
        self.assertEqual(len([line for line in logs if "changed on this machine" in line]), 2,
                         "a check that sent nothing writes no line")

    def test_a_check_that_raises_does_not_stop_the_service(self):
        stop = threading.Event()
        logs = []
        done = threading.Event()

        def check():
            done.set()
            raise OSError("no agictl")

        def state(name, detail):
            done.wait(5)
            stop.set()

        link.run("/core/lifeline.sh", stop=stop, agents_of=lambda: [], enabled=lambda: False,
                 state=state, log=logs.append, state_check=check)
        for _ in range(100):
            if any("changed on this machine" in line for line in logs):
                break
            stop.wait(0.05)
        self.assertIn("changed on this machine — instance sync failed (OSError)", logs)

    def test_without_a_check_nothing_is_run(self):
        # The tests of the service itself start no agictl of the machine they run on.
        stop = threading.Event()
        link.run("/core/lifeline.sh", stop=stop, agents_of=lambda: [], enabled=lambda: False,
                 state=lambda *a: stop.set(), log=lambda message: None)
        self.assertIn("state_check=sync_instance_if_changed", _read(RUNNER))

    def test_the_result_line(self):
        with tempfile.TemporaryDirectory() as folder:
            quiet = [json.dumps({"success": True, "changed": False}),
                     json.dumps({"success": True, "changed": True, "sent": False, "reason": "x"})]
            for answer in quiet:
                self.assertEqual(link.changed_sync_result(0, answer, folder), "")
            self.assertFalse(os.path.exists(os.path.join(folder, link.INSTANCE_SYNC_STAMP)))
            sent = json.dumps({"success": True, "changed": True, "sent": True, "applied": {}})
            self.assertEqual(link.changed_sync_result(0, sent, folder), "done")
            self.assertTrue(os.path.exists(os.path.join(folder, link.INSTANCE_SYNC_STAMP)),
                            "Lifeline's interval starts again")
            failed = json.dumps({"success": False, "error": "instance upsert failed"})
            self.assertEqual(link.changed_sync_result(1, failed, folder), "failed (instance upsert failed)")
            self.assertEqual(link.changed_sync_result(1, "", folder), "failed (exit 1)")

    def test_the_command_it_runs(self):
        calls = []

        def run(argv, **kw):
            calls.append((argv, kw))
            return subprocess.CompletedProcess(argv, 0, json.dumps({"success": True, "changed": False}), "")

        with tempfile.TemporaryDirectory() as folder, patch.object(link.subprocess, "run", side_effect=run):
            self.assertEqual(link.sync_instance_if_changed(folder, folder), "")
        [(argv, kw)] = calls
        self.assertEqual(argv, [link.AGICTL, "system", "sync-instance", "--if-changed"])
        self.assertIn("AGICTL_CONFIG", kw["env"])


class LiveLinkHasItsOwnTab(unittest.TestCase):
    def setUp(self):
        self.modal = _read(MODAL)

    def _pane(self, tab_id: str) -> str:
        start = self.modal.index(f'id="{tab_id}"')
        end = self.modal.find("with TabPane(", start)
        return self.modal[start:end]

    def test_the_tab_holds_the_switch_and_its_own_save(self):
        self.assertIn('with TabPane("Live Link", id="settings-live-link-tab"):', self.modal)
        pane = self._pane("settings-live-link-tab")
        self.assertIn('id="select-live-link"', pane)
        self.assertIn('id="btn-save-settings-live-link"', pane)
        self.assertIn('id="btn-settings-close-live-link"', pane)

    def test_the_live_chat_tab_no_longer_holds_it(self):
        pane = self._pane("settings-live-chat-tab")
        self.assertNotIn("select-live-link", pane)
        self.assertIn('id="select-live-chat-minutes"', pane)
        self.assertEqual(self.modal.count('id="select-live-link"'), 1)

    def test_the_tabs_come_live_call_live_chat_live_link(self):
        order = [self.modal.index(f'with TabPane("{name}"') for name in ("Live Call", "Live Chat", "Live Link")]
        self.assertEqual(order, sorted(order))

    def test_each_save_writes_its_own_setting(self):
        start = self.modal.index("def _save_live_chat(self)")
        chat = self.modal[start:self.modal.index("\n    def ", start + 10)]
        self.assertIn('"live_chat", "idle_minutes"', chat)
        self.assertNotIn("live_link", chat)
        start = self.modal.index("def _save_live_link(self)")
        own = self.modal[start:self.modal.index("\n    def ", start + 10)]
        self.assertIn('_write_ini_value_err("features", "live_link", link)', own)
        self.assertNotIn("idle_minutes", own)
        self.assertIn('event.button.id == "btn-save-settings-live-link"', self.modal)

    def test_the_tab_is_styled_like_the_other_two(self):
        styles = _read(STYLES)
        self.assertIn("#--content-tab-settings-live-link-tab {", styles)
        self.assertIn("#--content-tab-settings-live-link-tab.-active {", styles)
        self.assertIn("#settings-live-link-pane {", styles)
        self.assertIn("#settings-live-link-scroll {", styles)


if __name__ == "__main__":
    unittest.main()
