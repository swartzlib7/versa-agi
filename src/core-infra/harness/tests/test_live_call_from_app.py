"""A call the Primary User starts in the VersaVoice app (state_live_voice_call.md §3.17,
LVC-59): the note of the waiting call, the link service's part, Lifeline's wake (the real
bash), and the harness taking the call. VersaVoice AI, the phone and Lifeline's pass are
stand-ins: nothing is sent and nobody is woken."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
import unittest
import unittest.mock
import urllib.parse

import live_call_config as lcc
from harness import live_call as lc
from harness.tests.test_link_service import COA, AMY, LIFELINE, Recorder, _read, _shell_function, link
from harness.tests.test_live_call_versavoice import CARD, SERVICES, VersaVoice, _Call, _settings

CORE_INFRA = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
HARNESS = os.path.join(CORE_INFRA, "harness", "agent_harness.py")
NOW = 1_798_000_000.0


class TestTheNoteOfAWaitingCall(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.path = os.path.join(self._dir.name, "call_waiting")

    def note(self, record):
        with open(self.path, "w", encoding="utf-8") as out:
            out.write(record if isinstance(record, str) else json.dumps(record))

    def test_a_call_that_can_still_be_answered_is_read(self):
        self.note({"call_id": "call_a", "at": NOW - 5})
        self.assertEqual(lcc.read_call_waiting(self.path, NOW), {"call_id": "call_a", "at": NOW - 5})
        self.assertEqual(lcc.read_call_waiting(self.path, NOW + 54)["call_id"], "call_a")

    def test_a_call_whose_time_is_over_is_not(self):
        self.note({"call_id": "call_a", "at": NOW - 60})
        self.assertIsNone(lcc.read_call_waiting(self.path, NOW))
        # A time far ahead of this machine's clock is not a call to answer either.
        self.note({"call_id": "call_a", "at": NOW + 61})
        self.assertIsNone(lcc.read_call_waiting(self.path, NOW))

    def test_the_file_is_read_as_untrusted_input(self):
        for record in ("", "not json", "[]", {"call_id": "../x", "at": NOW}, {"call_id": "", "at": NOW},
                       {"call_id": "call_a"}, {"call_id": "call_a", "at": "now"},
                       {"call_id": "call_a", "at": True}, {"call_id": "c" * 65, "at": NOW},
                       {"call_id": "call_a", "at": NOW, "pad": "x" * 5000}):
            self.note(record)
            self.assertIsNone(lcc.read_call_waiting(self.path, NOW), record)
        self.assertIsNone(lcc.read_call_waiting(os.path.join(self._dir.name, "none"), NOW))

    def test_the_harness_reads_the_file_lifeline_names(self):
        with unittest.mock.patch.dict(os.environ, {"VERSA_CALL_WAITING_FILE": self.path}):
            self.assertEqual(lcc.call_waiting_path(), self.path)
        self.assertEqual(lcc.call_waiting_path("/var/lib/x"), "/var/lib/x/coa/call_waiting")

    def test_a_call_id_is_plain(self):
        self.assertEqual(lcc.plain_call_id("Ab3_-z"), "Ab3_-z")
        for bad in ("", "a b", "a/b", "é", None, 7, "x" * 65):
            self.assertEqual(lcc.plain_call_id(bad), "")

    def test_the_link_service_holds_the_same_values(self):
        self.assertEqual(link.CALL_WAITING_NAME, lcc.CALL_WAITING_NAME)
        self.assertEqual(link.APP_CALL_ANSWER_SECONDS, lcc.APP_CALL_ANSWER_SECONDS)
        # Lifeline wakes COA for a note under this age; the harness reads the call's own time.
        self.assertIn(f"-lt {lcc.CALL_WAITING_FRESH_SECONDS} ]", _shell_function("_call_waiting"))

    def test_what_coa_finds_in_its_inbox(self):
        text = lcc.app_call_notice(NOW)
        self.assertTrue(text.startswith("The Primary User called you from the VersaVoice app at "))
        self.assertIn("and the call was not answered in time. The app told them that you know they "
                      "called and will call them back.", text)
        self.assertTrue(text.endswith("Call them back with your call tool as soon as you can take a call, "
                                      "or write to them in chat when a call cannot be placed."))
        hung = lcc.app_call_notice(NOW, hung_up=True)
        self.assertIn("and hung up before the call was answered.", hung)
        self.assertNotIn("will call them back.", hung.splitlines()[0])


class Machine(Recorder):
    """The link service's stand-ins, with those of a call from the app."""

    def __init__(self, **more):
        super().__init__(**more)
        self.wall = NOW
        self.settles: list[dict] = []     # what `settle` answers, in order; the last one repeats
        self.slept: list[float] = []

    def call_waiting(self, agent, call_id, at):
        self.calls.append(("note", agent.name, call_id, at))

    def clear_call(self, agent, call_id):
        self.calls.append(("clear", agent.name, call_id))

    def settle(self, agent, call_id, at):
        self.calls.append(("settle", agent.name, call_id, at))
        return self.settles.pop(0) if len(self.settles) > 1 else dict(self.settles[0]) if self.settles else {}

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.wall += seconds

    def service(self, instance="sha256:this-machine"):
        return link.LinkService(
            "/core/lifeline.sh", fetch=self.fetch, running=self.running, wake=self.wake, sync=self.sync,
            touch=self.touch, state=lambda *a: self.states.append(a), log=self.logs.append,
            clock=lambda: self.now, instance=lambda: instance, instance_sync=self.instance_sync,
            call_waiting=self.call_waiting, clear_call=self.clear_call, settle=self.settle,
            wall=lambda: self.wall, sleep=self.sleep)


def _event(call_id="call_a", sub="sub-coa", at=NOW - 2):
    return {"kind": "app_call", "callId": call_id, "subAccountId": sub, "at": at * 1000}


def _idle(service, seconds=5.0):
    end = time.monotonic() + seconds
    while not service.app_calls.idle():
        if time.monotonic() > end:
            raise AssertionError("the call was not handled")
        time.sleep(0.01)


class TestTheLinkService(unittest.TestCase):
    def test_every_request_says_which_calls_the_machine_has(self):
        query = urllib.parse.parse_qs(urllib.parse.urlparse(
            link.wait_url(["sub-coa"], "", known_calls=[])).query, keep_blank_values=True)
        self.assertEqual(query["knownCalls"], [""])
        query = urllib.parse.parse_qs(urllib.parse.urlparse(
            link.wait_url(["sub-coa"], "", known_calls=["a1", "b2"])).query)
        self.assertEqual(query["knownCalls"], ["a1,b2"])
        self.assertNotIn("knownCalls", link.wait_url(["sub-coa"], ""))

    def test_coa_asleep_is_woken_for_the_call(self):
        m = Machine()
        m.settles = [{"settled": True, "accepted": True}]
        service = m.service()
        service.take_app_call(COA, "call_a", NOW - 2)
        self.assertEqual(m.calls, [("note", "coa", "call_a", NOW - 2), ("wake", "coa", "/core/lifeline.sh"),
                                   ("settle", "coa", "call_a", NOW - 2), ("clear", "coa", "call_a")])
        # What became of it is asked once the call's time is over, with a margin.
        self.assertEqual(m.slept, [link.APP_CALL_ANSWER_SECONDS + link.APP_CALL_SETTLE_MARGIN_SECONDS - 2])
        self.assertTrue(any("is calling from the app, waking" in line for line in m.logs))
        self.assertTrue(any("call from the app: taken" in line for line in m.logs))

    def test_coa_awake_gets_its_mail_signal(self):
        m = Machine(awake={"coa"})
        m.settles = [{"settled": True, "accepted": True}]
        m.service().take_app_call(COA, "call_a", NOW - 2)
        self.assertEqual([c[0] for c in m.calls], ["note", "touch", "settle", "clear"])
        self.assertTrue(any("agent is awake" in line for line in m.logs))

    def test_a_call_nobody_took_is_settled_until_coa_is_told(self):
        m = Machine()
        m.settles = [{}, {"settled": False, "status": "waking"}, {"settled": True, "told": True}]
        m.service().take_app_call(COA, "call_a", NOW - 2)
        self.assertEqual([c[0] for c in m.calls], ["note", "wake", "settle", "settle", "settle", "clear"])
        self.assertEqual(m.slept[1:], [link.APP_CALL_SETTLE_GAP_SECONDS] * 2)
        self.assertTrue(any("not taken, the agent is told in its inbox" in line for line in m.logs))

    def test_it_gives_up_asking_and_takes_the_note_away(self):
        m = Machine()
        m.settles = [{}]
        m.service().take_app_call(COA, "call_a", NOW - 2)
        self.assertEqual([c[0] for c in m.calls].count("settle"), link.APP_CALL_SETTLE_TRIES)
        self.assertEqual(m.calls[-1], ("clear", "coa", "call_a"))
        self.assertTrue(any("could not be read" in line for line in m.logs))

    def test_a_call_that_is_over_wakes_nobody(self):
        # The machine was away: it learns of the call later, and COA is told of it.
        m = Machine()
        m.settles = [{"settled": True, "told": True}]
        m.service().take_app_call(COA, "call_a", NOW - 3600)
        self.assertEqual([c[0] for c in m.calls], ["settle", "clear"])
        self.assertEqual(m.slept, [])

    def test_the_signal_is_handled_once_and_named_in_the_next_request(self):
        m = Machine(answers=[{"events": [_event()], "cursor": "5.000000001"},
                             {"events": [_event()], "cursor": "5.000000001"},
                             {"events": [], "cursor": "5.000000001"}])
        m.settles = [{"settled": True, "accepted": True}]
        service = m.service()
        self.assertEqual(service.wait_once([COA, AMY]), 0.0)
        _idle(service)
        self.assertIn("knownCalls=&", m.urls[0] + "&")
        self.assertEqual([c for c in m.calls if c[0] == "note"], [("note", "coa", "call_a", NOW - 2)])
        # The same call comes again before VersaVoice AI has marked it: nothing new starts.
        service.wait_once([COA, AMY])
        _idle(service)
        self.assertIn("knownCalls=call_a", m.urls[1])
        self.assertEqual(len([c for c in m.calls if c[0] == "note"]), 1)
        # A call is named for ten minutes, then no more.
        m.now += link.KNOWN_CALL_SECONDS + 1
        service.wait_once([COA, AMY])
        self.assertIn("knownCalls=&", m.urls[2] + "&")

    def test_only_coas_own_call_with_a_plain_id_is_taken(self):
        events = [_event(sub="sub-amy"), _event(sub="sub-else"), _event(call_id="../x"),
                  _event(call_id=""), {"kind": "app_call", "callId": "call_b", "subAccountId": "sub-coa"},
                  {"kind": "app_call", "callId": "call_c", "subAccountId": "sub-coa", "at": "soon"},
                  {"kind": "app_call", "callId": 7, "subAccountId": "sub-coa", "at": NOW * 1000}]
        m = Machine(answers=[{"events": events, "cursor": "5.000000001"}])
        service = m.service()
        service.wait_once([COA, AMY])
        _idle(service)
        self.assertEqual(m.calls, [])
        self.assertEqual(service.known_calls, {})

    def test_a_call_that_cannot_be_handled_does_not_stop_the_service(self):
        m = Machine(answers=[{"events": [_event()], "cursor": "5.000000001"}])

        def broken(agent, call_id, at):
            raise OSError("disk full")

        service = m.service()
        service._call_waiting = broken
        service.wait_once([COA])
        _idle(service)
        self.assertTrue(any("call from the app not handled (OSError)" in line for line in m.logs))

    def test_at_most_ten_calls_are_named(self):
        m = Machine()
        service = m.service()
        for n in range(14):
            service.known_calls[f"c{n:02d}"] = m.now + n
        self.assertEqual(service._known_calls(), [f"c{n:02d}" for n in range(4, 14)])


class TestTheNoteOnDisk(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.root = self._dir.name
        os.makedirs(os.path.join(self.root, "coa"))
        self.path = os.path.join(self.root, "coa", "call_waiting")

    def test_written_whole_readable_and_read_by_the_harness(self):
        link.write_call_waiting(COA, "call_a", NOW - 1, self.root)
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o644)
        self.assertEqual(lcc.read_call_waiting(self.path, NOW), {"call_id": "call_a", "at": NOW - 1})
        self.assertEqual(os.listdir(os.path.join(self.root, "coa")), ["call_waiting"])

    def test_taken_away_when_the_call_is_over_unless_it_names_a_later_call(self):
        link.write_call_waiting(COA, "call_b", NOW, self.root)
        link.clear_call_waiting(COA, "call_a", self.root)
        self.assertTrue(os.path.exists(self.path))
        link.clear_call_waiting(COA, "call_b", self.root)
        self.assertFalse(os.path.exists(self.path))
        link.clear_call_waiting(COA, "call_b", self.root)      # nothing there: nothing happens
        with open(self.path, "w") as out:
            out.write("not json")
        link.clear_call_waiting(COA, "call_b", self.root)
        self.assertFalse(os.path.exists(self.path))

    def test_settle_runs_the_command_with_coas_identity_in_the_environment(self):
        done = subprocess.CompletedProcess([], 0, stdout='{"success": true, "settled": true, "told": true}\n')
        with unittest.mock.patch.object(link.subprocess, "run", return_value=done) as ran:
            answer = link.settle_call(COA, "call_a", NOW, self.root, "/etc/x")
        self.assertEqual(answer, {"success": True, "settled": True, "told": True})
        args, kwargs = ran.call_args
        self.assertEqual(args[0], [link.AGICTL, "message", "app-call", "settle", "call_a", "--at", f"{NOW:.3f}"])
        self.assertEqual(kwargs["env"]["AGICTL_MESSAGES_DB"], os.path.join(self.root, "messages.db"))
        self.assertTrue(kwargs["env"]["AGICTL_CONFIG"].startswith("/etc/x"))
        # The token is not on the command line.
        self.assertNotIn(COA.token, " ".join(args[0]))
        for out in ("", "not json", "[]"):
            done = subprocess.CompletedProcess([], 1, stdout=out)
            with unittest.mock.patch.object(link.subprocess, "run", return_value=done):
                self.assertEqual(link.settle_call(COA, "call_a", NOW, self.root, "/etc/x"), {})


class TestLifelineWakesCoaForACall(unittest.TestCase):
    """The real bash, on the function as it stands in lifeline.sh."""

    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.path = os.path.join(self._dir.name, "call_waiting")

    def waiting(self):
        return subprocess.run(["bash", "-c", _shell_function("_call_waiting") + '\n_call_waiting "$1"',
                               "bash", self.path]).returncode == 0

    def test_a_fresh_note_is_a_call_to_wake_for(self):
        self.assertFalse(self.waiting())
        with open(self.path, "w") as out:
            out.write("{}")
        self.assertTrue(self.waiting())
        old = time.time() - 74
        os.utime(self.path, (old, old))
        self.assertTrue(self.waiting())

    def test_an_old_note_is_not(self):
        with open(self.path, "w") as out:
            out.write("{}")
        old = time.time() - 76
        os.utime(self.path, (old, old))
        self.assertFalse(self.waiting())

    def test_the_wake_and_the_file_handed_to_the_harness(self):
        text = _read(LIFELINE)
        self.assertIn('if [ "${AGENT_NAME}" = "coa" ] && _call_waiting "${AGENT_STATE_DIR}/call_waiting"; then',
                      text)
        self.assertIn('WAKE_REASON="the Primary User is calling from the VersaVoice app"', text)
        self.assertIn("""echo "export VERSA_CALL_WAITING_FILE='${AGENT_STATE_DIR}/call_waiting'\"""", text)
        # The check stands with the other work checks, before a cycle is spawned.
        self.assertLess(text.index("_call_waiting \"${AGENT_STATE_DIR}"), text.index("log \"SPAWN: ${AGENT_NAME}"))


class FromTheApp(VersaVoice):
    """VersaVoice AI's side of a call the person started: `accept` in place of `open`."""

    def __init__(self, **more):
        super().__init__(**more)
        self.accept_answers: list[dict] = []
        # They called: the voice is asked to pick up (LVC-92).
        self.opening_turn = lc.VersaVoiceWire._say([lc.VERSAVOICE_OPENING_FROM_APP])

    def __call__(self, args, stdin, timeout):
        if args[0] == "accept":
            self.calls.append((list(args), stdin))
            if self.accept_answers:
                return self.accept_answers.pop(0)
            return {"success": True, "call_id": args[1], "status": "offered", "sdp_offer": "v=0 offer",
                    "app_voices": list(self.app_voices), "callee_first_name": "Jo", "callee_name": "Jo Reed",
                    "callee_language": self.callee_language,
                    "callee_call_language": self.callee_call_language,
                    "voice_route": args[args.index("--voice-route") + 1]}
        return super().__call__(args, stdin, timeout)


class TestTheHarnessTakesTheCall(_Call):
    def _answer(self, vv=None, route=lc.VERSAVOICE_ROUTE, settings=None, rt=None, **more):
        vv = vv or FromTheApp()
        rt = rt or self._runtime(vv, **more)
        with unittest.mock.patch.object(lc, "load_voice_card", return_value=CARD):
            result = rt.answer("call_a", settings or _settings(), voice_route=route, voice_services=SERVICES)
        return rt, vv, result

    def test_taken_on_versavoice_ai_nobody_is_rung(self):
        rt, vv, result = self._answer()
        self.assertEqual(result["status"], "connected", result)
        self.assertEqual(vv.ops(), ["accept", "voice-session", "commands", "log"])
        self.assertEqual(vv.of("accept")[0][0], ["accept", "call_a", "--voice-route", "versavoice"])
        self.assertEqual(rt.call_id, "call_a")
        self.assertEqual(rt.reason, lcc.APP_CALL_REASON)
        self.assertEqual(rt.callee_name, "Jo")
        self.assertIsInstance(rt.session.wire, lc.VersaVoiceWire)
        self.assertEqual(result["voice_service"], SERVICES["versavoice"])
        # The voice is told that the person started the call, in place of a brief of COA's.
        instruction = json.loads(vv.of("voice-session")[0][1])["instruction"]
        self.assertIn(lcc.APP_CALL_REASON, instruction)
        self.assertTrue(rt.live)

    def test_the_voice_is_asked_to_pick_up_not_to_say_why_it_called(self):
        rt, vv, _ = self._answer()
        self.assertEqual(vv.opening, lc.VersaVoiceWire._say([lc.VERSAVOICE_OPENING_FROM_APP]))
        self.assertIn("They called you. Pick up now", vv.opening["text"])
        self.assertNotIn("why you called", vv.opening["text"])

    def test_taken_on_the_owners_openai_key(self):
        rt, vv, result = self._answer(route=lc.OPENAI_ROUTE)
        self.assertEqual(result["status"], "connected", result)
        self.assertEqual(vv.of("accept")[0][0], ["accept", "call_a", "--voice-route", "openai"])
        self.assertEqual(vv.ops(), ["accept", "answer", "log"])
        self.assertEqual(len(self.posted), 1)
        self.assertEqual(result["voice_service"], SERVICES["openai"])

    def test_not_counted_in_the_calls_per_cycle(self):
        rt, vv, result = self._answer(settings=_settings(calls_per_cycle=1))
        self.assertEqual(result["status"], "connected", result)
        self.assertEqual(rt.calls_placed, 0)
        self.assertEqual(rt.calls_answered, 1)
        self._hang_up(rt)
        ended = rt.next_injection("") or ""
        self.assertIn("LIVE CALL ENDED", ended)
        # The cycle's model placed nothing: it is told whose call this was.
        self.assertIn("The Primary User started this call themselves, from the VersaVoice app, and it "
                      "was answered for you.", ended)
        # COA still has its one call of the cycle, and writes the answered call's note first.
        with unittest.mock.patch.object(lc, "load_voice_card", return_value=CARD):
            first = rt.place("The backup report", _settings(calls_per_cycle=1),
                             voice_route=lc.VERSAVOICE_ROUTE, voice_services=SERVICES)
            self.assertIn("last_call_summary", first["error"])
            placed = rt.place("The backup report", _settings(calls_per_cycle=1),
                              last_call_summary="Jo asked about the backup.",
                              voice_route=lc.VERSAVOICE_ROUTE, voice_services=SERVICES)
            self.assertEqual(placed["status"], "connected", placed)
            self.assertEqual(rt.calls_placed, 1)
            self._hang_up(rt)
            self.assertNotIn("started this call themselves", rt.next_injection("") or "")
            again = rt.place("Once more", _settings(calls_per_cycle=1), last_call_summary="Done.",
                             voice_route=lc.VERSAVOICE_ROUTE, voice_services=SERVICES)
        self.assertIn("1 call per cycle already placed", again["error"])
        self.assertEqual(vv.of("summary")[0][0], ["summary", "call_a"])

    def test_the_first_request_reaches_the_call_model(self):
        rt, vv, result = self._answer()
        vv.phone({"kind": "state", "state": "connected"})
        message = self._request(rt, vv)
        self.assertIn("Did last night's backup finish?", message)
        self.assertTrue(rt.in_turn())

    def test_a_call_whose_time_is_over_is_not_taken(self):
        vv = FromTheApp()
        vv.accept_answers = [{"success": False, "code": "invalid_state", "status": "missed",
                              "error": "Nobody accepted this call in time."}]
        rt, vv, result = self._answer(vv)
        self.assertEqual(result, {"success": False, "status": "missed",
                                  "error": "Nobody accepted this call in time."})
        self.assertEqual(vv.ops(), ["accept"])
        self.assertFalse(rt.live)

    def test_a_refusal_that_is_not_an_ended_call_is_a_failure(self):
        vv = FromTheApp()
        vv.accept_answers = [{"success": False, "code": "busy", "error": "A call is already in progress."}]
        rt, vv, result = self._answer(vv)
        self.assertEqual(result["status"], "failed")
        self.assertFalse(rt.live)

    def test_versavoice_ai_not_offered_the_call_runs_on_the_openai_key(self):
        vv = FromTheApp()
        vv.accept_answers = [{"success": False, "code": "voice_not_offered", "error": "not offered"}]
        rt, vv, result = self._answer(vv)
        self.assertEqual(result["status"], "connected", result)
        self.assertEqual([a[0][-1] for a in vv.of("accept")], ["versavoice", "openai"])
        self.assertEqual(result["voice_service"], SERVICES["openai"])

    def test_versavoice_ai_not_offered_and_no_key_no_call(self):
        vv = FromTheApp()
        vv.accept_answers = [{"success": False, "code": "voice_not_offered", "error": "not offered"}]
        rt, vv, result = self._answer(vv, key="")
        self.assertEqual(result["status"], "failed")
        self.assertEqual(len(vv.of("accept")), 1)

    def test_a_call_without_an_offer_is_closed(self):
        vv = FromTheApp()
        vv.accept_answers = [{"success": True, "call_id": "call_a", "status": "offered", "sdp_offer": ""}]
        rt, vv, result = self._answer(vv)
        self.assertEqual(result["status"], "failed")
        self.assertIn("end", vv.ops())

    def test_a_call_from_the_app_that_cannot_start_on_the_openai_key_moves_too(self):
        # D59 holds for a call the person started as for one COA placed.
        vv = FromTheApp()
        vv.session_answer = {**vv.session_answer, "switched": True, "told": True}
        rt, vv, result = self._answer(vv, route=lc.OPENAI_ROUTE, key="")
        self.assertEqual(result["status"], "connected", result)
        args = vv.of("voice-session")[0][0]
        self.assertEqual(args[args.index("--moved-for") + 1], "no_key")

    def test_not_taken_while_a_call_runs(self):
        rt, vv, result = self._answer()
        again = rt.answer("call_b", _settings(), voice_route=lc.VERSAVOICE_ROUTE)
        self.assertEqual(again["status"], "refused")
        self.assertEqual(len(vv.of("accept")), 1)

    def test_what_holds_now_is_read_through_the_bridge(self):
        vv = FromTheApp()
        rt = self._runtime(vv)
        now = {"success": True, "voice_route": "versavoice", "reasons": [], "services": SERVICES,
               "max_minutes": 20, "join_timeout_seconds": 30, "calls_per_cycle": 3}
        import dataclasses

        @dataclasses.dataclass(frozen=True)
        class Settings:
            max_minutes: int = 15
            join_timeout_seconds: int = 45
            calls_per_cycle: int = 1

        with unittest.mock.patch.object(rt, "settings_now", return_value=now):
            settings, route, services, why = rt.terms_now(Settings())
        self.assertEqual((settings.max_minutes, settings.join_timeout_seconds, settings.calls_per_cycle),
                         (20, 30, 3))
        self.assertEqual((route, services, why), ("versavoice", SERVICES, ""))
        with unittest.mock.patch.object(rt, "settings_now", return_value={
                "success": True, "voice_route": "", "reasons": ["no call model is set"]}):
            self.assertEqual(rt.terms_now(Settings())[3],
                             "Live Call cannot run right now: no call model is set")
        for unread in ({"success": False}, {"success": True, "voice_route": "x"},
                       {"success": True, "voice_route": "openai", "max_minutes": "long"}):
            with unittest.mock.patch.object(rt, "settings_now", return_value=unread):
                self.assertEqual(rt.terms_now(Settings())[3], "the Live Call settings could not be read")


class TestTheVoiceOnACallFromTheApp(unittest.TestCase):
    """What the voice is told, with the shipped card (LVC-89, LVC-90, LVC-92)."""

    def _card(self, **more):
        return lc.voice_instructions("Nova", "Jo", more.pop("reason", lcc.APP_CALL_REASON),
                                     route=lc.VERSAVOICE_ROUTE, **more)

    def test_the_person_called_and_the_voice_picks_up(self):
        card = self._card(from_app=True)
        self.assertIn("Jo called you from the VersaVoice app, and you are picking up.", card)
        self.assertIn("a short, warm hello with their first name, Jo,", card)
        self.assertIn("Then ask what they need, and listen. Use only that first name, as written.", card)
        self.assertNotIn("You placed this call", card)
        self.assertNotIn("why you called", card)
        for left in ("{OPENING}", "{PU}", "{REASON}"):
            self.assertNotIn(left, card)

    def test_a_call_coa_places_opens_as_before(self):
        card = self._card(reason="The backup report")
        self.assertIn("You placed this call to Jo. Reason: The backup report\n"
                      "Open with hello and their first name, Jo, then one sentence on why you called, "
                      "and listen. Use only that first name, as written.", card)
        self.assertNotIn("called you from the VersaVoice app", card)
        self.assertNotIn("{OPENING}", card)

    def test_an_acknowledgement_gets_no_answer_and_hold_on_is_a_wait(self):
        # Met by the Primary User 2026-12-29: "okay" was acknowledged again, without end.
        # Made exact the same day (D65): what they tell the voice is acknowledged, an answer
        # to its own question included ("oh yeah, sorry, I'm here" got nothing); only an
        # acknowledgement of what the voice said gets none.
        cards = [self._card(from_app=True), self._card(reason="The backup report"),
                 lc.voice_instructions("Nova", "Sam", "The quote", connection=True)]
        for card in cards:
            self.assertIn("Acknowledge what they tell you, an answer to your question included.", card)
            self.assertIn("When they only acknowledge what you said (okay, good, thanks), say nothing: "
                          "never acknowledge an acknowledgement.", card)
            self.assertNotIn("it needs no answer", card)
            self.assertIn("When they ask you to wait or hold on, say a short okay and stay quiet "
                          "until they speak again.", card)

    def test_the_line_check_has_the_voice_acknowledge_the_answer(self):
        # Met by the Primary User 2026-12-29: asked whether they were still there, they said
        # "oh yeah, sorry, I'm here", and the voice said nothing.
        self.assertIn("whether they are still there", lc.LINE_CHECK_ASK)
        self.assertIn("When they answer, acknowledge their answer in a few words and go on.",
                      lc.LINE_CHECK_ASK)

    def test_the_quiet_check_does_not_end_a_call_that_waits(self):
        # Met by the Primary User 2026-12-29: "hold on", "sure", and the call was closed.
        text = lc.quiet_check_message([], "The backup report")
        self.assertIn("they asked you to wait or hold on", text)
        self.assertLess(text.index(lc.NO_REPLY_MARKER), text.index("they asked you to wait or hold on"))
        # Quiet alone never closes a call at once: the voice asks first (D62).
        self.assertIn("only `CHECK LINE`", text)
        self.assertIn("Quiet alone is never a reason for `END CALL`: use this.", text)


class TestTheHarnessLoop(unittest.TestCase):
    """The loop itself is not run here: these hold where a waiting call is looked for."""

    def setUp(self):
        self.text = _read(HARNESS)

    def test_a_waiting_call_is_taken_before_the_models_first_step(self):
        start = self.text.index("_inject_waiting_call(at_start=True)")
        self.assertLess(start, self.text.index(
            "while (step_count - call_steps - turn_base) < max_steps and not cycle_ended:"))

    def test_and_at_the_next_safe_point_of_a_cycle_that_runs(self):
        # After a turn ends, before mail; and while the cycle waits for mail.
        after_turn = self.text.index("if _inject_waiting_call():\n                    continue")
        self.assertLess(after_turn, self.text.index("if _inject_midcycle_mail():\n                    continue"))
        self.assertIn("return _inject_waiting_call() or _inject_midcycle_mail() or _inject_due_tasks()",
                      self.text)

    def test_a_person_who_called_keeps_the_cycle_for_the_chat(self):
        # Met by the Primary User 2026-12-29: the cycle ended a minute after the call (LVC-91).
        body = self.text[self.text.index("def _inject_waiting_call("):self.text.index("# A call from the app that woke")]
        taken = body.index("took the Primary User's call from the app")
        self.assertLess(taken, body.index("listening.note_person_called()"))

    def test_never_inside_a_call_turn_or_with_a_tool_call_open(self):
        body = self.text[self.text.index("def _inject_waiting_call("):self.text.index("# A call from the app that woke")]
        self.assertIn("live_runtime.live or _in_call_turn() or _unresolved_tool_call_ids(messages)", body)
        self.assertIn('waiting["call_id"] in calls_seen', body)


if __name__ == "__main__":
    unittest.main()
