"""Harness call mode with fake VersaVoice bridge, GPT-Live HTTP, and sideband socket.

Scenarios follow state_live_voice_call.md §4 test data.
"""

# This module needs langchain_core. An interpreter without it skips the whole module with that
# reason instead of failing to load; the harness interpreter has it and runs it. run_tests.py
# checks that every test passes on at least one interpreter.
import importlib.util as _importlib_util
import unittest as _unittest

if _importlib_util.find_spec("langchain_core") is None:
    raise _unittest.SkipTest("langchain_core is not installed in this interpreter; "
                             "the harness interpreter runs this module")

import dataclasses
import json
import os
import queue
import re
import threading
import time
import unittest
import unittest.mock

from langchain_core.messages import AIMessage, HumanMessage

from harness import live_call as lc
from live_call_config import LiveCallSettings

SETTINGS = LiveCallSettings(enabled=True, call_model="gemini-3.7-flash", voice_model="gpt-live-1.2",
                            max_minutes=15, join_timeout_seconds=45, calls_per_cycle=1)


class FakeSocket:
    def __init__(self):
        self.inbox: queue.Queue = queue.Queue()
        self.sent: list[dict] = []
        self.closed = False
        self.voice: list[list[dict]] = []   # events pushed after each "Tell Sam now" report

    def push(self, event: dict):
        self.inbox.put(json.dumps(event))

    def recv(self, timeout=None):
        try:
            return self.inbox.get(timeout=timeout or 0.05)
        except queue.Empty:
            raise TimeoutError()

    def send(self, raw: str):
        event = json.loads(raw)
        self.sent.append(event)
        if event["type"] == "session.close":
            self.push({"type": "session.closed", "reason": "close_requested", "usage": {"seconds": 61}})
        if event["type"] == "session.instructions.append" and "Tell Sam now" in event["content"] and self.voice:
            for scripted in self.voice.pop(0):
                self.push(scripted)

    def close(self):
        self.closed = True

    def sent_types(self):
        return [e["type"] for e in self.sent]


class FakeBridge:
    def __init__(self, open_status="calling", offers=None, refuse=False, end_failures=0):
        self.calls: list[tuple[list[str], str | None]] = []
        self.open_status = open_status
        self.refuse = refuse
        self.offers = list(offers if offers is not None else [{"status": "offered", "sdp_offer": "v=0 offer"}])
        self.phone_status = "live"
        self.end_failures = end_failures
        self.end_attempts = 0

    def __call__(self, args, stdin, timeout):
        self.calls.append((args, stdin))
        op = args[0]
        if op == "open":
            if self.refuse:
                return {"success": False, "error": "Sub-account is not connected to this recipient."}
            out = {"success": True, "call_id": "call_1", "status": self.open_status}
            if "--recipient" in args:
                out["callee_uid"] = args[args.index("--recipient") + 1]
                out["callee_name"] = "Ashok Patel"
                out["callee_language"] = "en|English"
            return out
        if op == "wait-offer":
            nxt = self.offers.pop(0) if self.offers else {"status": "calling"}
            return {"success": True, **nxt}
        if op == "status":
            return {"success": True, "status": self.phone_status}
        if op == "end":
            self.end_attempts += 1
            if self.end_attempts <= self.end_failures:
                return {"success": False, "error": "VersaVoice did not close the call",
                        "code": "vv_close_failed"}
        return {"success": True}

    def ops(self):
        return [a[0] for a, _ in self.calls]


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def _fake_time():
    """Clock + sleep for speech waits: fake seconds pass, real time barely does."""
    clock = FakeClock()

    def sleep(seconds):
        clock.now += seconds
        time.sleep(0.005)

    return {"clock": clock, "sleep": sleep}


def _runtime(bridge, sock, clock=None, http_status=201, sleep=None):
    posted = []

    def http_post(url, body, headers):
        posted.append((url, body, headers))
        return http_status, json.dumps({"session": {"id": "live_abc"}, "transport": {"type": "webrtc", "sdp": "v=0 answer"}})

    rt = lc.LiveCallRuntime(
        agent_label="Versa", pu_name="Sam", api_key_resolver=lambda: "sk-test",
        bridge=bridge, sideband_factory=lambda key, sid: sock, http_post=http_post,
        log=lambda msg: None, clock=clock or time.monotonic, sleep=sleep or time.sleep,
    )
    return rt, posted


class TestTranscript(unittest.TestCase):
    def test_segments_and_cursor(self):
        t = lc.Transcript()
        t.add_delta("pu", "Can you ")
        t.add_delta("pu", "check task 12?")
        first = t.since_cursor()
        self.assertEqual(first, [{"speaker": "pu", "text": "Can you check task 12?", "start_ms": None, "end_ms": None}])
        t.add_delta("pu", "Actually task 13.")
        second = t.since_cursor()
        self.assertEqual([s["text"] for s in second], ["Actually task 13."])
        self.assertEqual(len(t.all()), 2)

    def test_clip_for_speech_sentence_boundary(self):
        text = "First sentence is here. " * 200
        clipped = lc.clip_for_speech(text, limit=100)
        self.assertLessEqual(len(clipped), 100)
        self.assertTrue(clipped.endswith("."))

    def test_message_text_from_parts(self):
        self.assertEqual(lc.message_text([{"type": "text", "text": "a"}, {"type": "image_url"}, "b"]), "a\nb")


class TestPlace(unittest.TestCase):
    def test_connected_flow(self):
        bridge, sock = FakeBridge(), FakeSocket()
        rt, posted = _runtime(bridge, sock)
        result = rt.place("Task 12 is blocked on a decision.", SETTINGS)
        self.assertEqual(result["status"], "connected")
        self.assertEqual(bridge.ops(), ["open", "wait-offer", "answer", "log"])
        answer_args, answer_stdin = bridge.calls[2]
        self.assertEqual(answer_args, ["answer", "call_1", "--session-id", "live_abc"])
        self.assertEqual(answer_stdin, "v=0 answer")
        url, body, headers = posted[0]
        self.assertTrue(url.endswith("/live/sessions"))
        self.assertEqual(body["session"]["delegation"], {"type": "client"})
        self.assertEqual(body["session"]["model"], "gpt-live-1.2")
        self.assertEqual(body["transport"], {"type": "webrtc", "sdp": "v=0 offer"})
        self.assertIn("never", body["session"]["instructions"].lower())
        self.assertEqual(headers["Authorization"], "Bearer sk-test")
        rt.shutdown()

    def test_offline_no_session(self):
        bridge, sock = FakeBridge(open_status="offline"), FakeSocket()
        rt, posted = _runtime(bridge, sock)
        self.assertEqual(rt.place("x", SETTINGS)["status"], "offline")
        self.assertEqual(posted, [])
        self.assertIsNone(rt.session)

    def test_declined(self):
        bridge = FakeBridge(offers=[{"status": "calling"}, {"status": "declined"}])
        rt, posted = _runtime(bridge, FakeSocket())
        self.assertEqual(rt.place("x", SETTINGS)["status"], "declined")
        self.assertEqual(posted, [])

    def test_join_timeout_is_missed(self):
        clock = FakeClock()
        bridge = FakeBridge(offers=[])
        orig = bridge.__call__

        def advancing(args, stdin, timeout):
            if args[0] == "wait-offer":
                clock.now += 30
            return orig(args, stdin, timeout)

        rt, posted = _runtime(advancing, FakeSocket(), clock=clock)
        self.assertEqual(rt.place("x", SETTINGS)["status"], "missed")
        self.assertIn(["end", "call_1", "--status", "missed", "--close-reason", "join_timeout"],
                      [a for a, _ in bridge.calls])
        self.assertEqual(posted, [])

    def test_session_create_failure_ends_call(self):
        bridge = FakeBridge()
        rt, _ = _runtime(bridge, FakeSocket(), http_status=429)
        result = rt.place("x", SETTINGS)
        self.assertEqual(result["status"], "failed")
        self.assertIn("429", result["error"])
        self.assertEqual(bridge.calls[-1][0][:4], ["end", "call_1", "--status", "failed"])

    def test_one_call_per_cycle(self):
        bridge = FakeBridge(open_status="offline")
        rt, _ = _runtime(bridge, FakeSocket())
        rt.place("x", SETTINGS)
        refused = rt.place("again", SETTINGS)
        self.assertEqual(refused["status"], "refused")
        self.assertIn("1 call per cycle", refused["error"])

    def test_a_number_raised_during_the_cycle_lets_the_next_call_through(self):
        # The call tool hands over the settings as they are when the call is placed
        # (LVC-81): Calls per cycle raised from 1 to 2 after the first call.
        bridge = FakeBridge(open_status="offline")
        rt, _ = _runtime(bridge, FakeSocket())
        rt.place("x", SETTINGS)
        refused = rt.place("again", SETTINGS)
        self.assertEqual(refused["status"], "refused")
        self.assertIn("the new number holds from the next call", refused["error"])
        two = dataclasses.replace(SETTINGS, calls_per_cycle=2)
        self.assertEqual(rt.place("again", two)["status"], "offline")
        self.assertEqual(rt.place("third", two)["status"], "refused")

    def test_calls_per_cycle_setting_allows_a_second_call(self):
        two = dataclasses.replace(SETTINGS, calls_per_cycle=2)
        bridge = FakeBridge(offers=[{"status": "offered", "sdp_offer": "v=0 offer"},
                                    {"status": "offered", "sdp_offer": "v=0 offer"}])
        sock = FakeSocket()
        rt, _ = _runtime(bridge, sock)
        self.assertEqual(rt.place("first", two)["status"], "connected")
        self.assertEqual(rt.place("during", two)["status"], "refused")   # already on a call
        sock.push({"type": "session.closed", "reason": "remote_hangup"})
        self.assertIn("LIVE CALL ENDED", rt.next_injection(""))
        self.assertTrue(rt.awaiting_summary)

        no_summary = rt.place("second", two)
        self.assertEqual(no_summary["status"], "refused")
        self.assertIn("last_call_summary", no_summary["error"])

        second = rt.place("second", two, last_call_summary="Agreed QA on Friday.")
        self.assertEqual(second["status"], "connected")
        self.assertIn((["summary", "call_1"], "Agreed QA on Friday."), bridge.calls)
        self.assertFalse(rt.awaiting_summary)
        self.assertEqual(rt.reason, "second")
        self.assertEqual(rt.delegations, {})
        self.assertEqual(rt.place("third", two, last_call_summary="x")["status"], "refused")
        rt.shutdown()


class TestTurns(unittest.TestCase):
    def _connected(self):
        bridge, sock = FakeBridge(), FakeSocket()
        rt, _ = _runtime(bridge, sock)
        self.assertEqual(rt.place("Package request pending.", SETTINGS)["status"], "connected")
        return rt, bridge, sock

    def test_delegation_answer_then_hangup(self):
        rt, bridge, sock = self._connected()
        sock.push({"type": "session.output_transcript.delta", "delta": "Hi Sam, a package needs you."})
        sock.push({"type": "session.input_transcript.delta", "delta": "Yes approve it."})
        sock.push({"type": "session.delegation.created", "delegation": {"id": "item_1", "target": "client"}})

        text = rt.next_injection("Calling now.")
        self.assertIn("item_1", text)
        self.assertIn("PU: Yes approve it.", text)
        self.assertIn("never an approval", text)
        self.assertTrue(rt.in_turn())

        rt.note_tool_calls(["agictl_system"])
        self.assertIn("session.thinking.append", sock.sent_types())

        sock.push({"type": "session.closed", "reason": "remote_hangup", "usage": {"seconds": 75}})
        ended = rt.next_injection("I can't approve by voice — please use the Packages toggle in the app.")
        commentary = [e for e in sock.sent if e["type"] == "session.commentary.append"]
        self.assertEqual(commentary[0]["delegation_id"], "item_1")
        self.assertIn("Packages toggle", commentary[0]["content"])
        self.assertIn("LIVE CALL ENDED (remote_hangup", ended)
        self.assertIn("agictl_message", ended)
        self.assertFalse(rt.live)
        self.assertIsNone(rt.next_injection("Summary sent."))

        end_calls = [(a, s) for a, s in bridge.calls if a[0] == "end"]
        self.assertEqual(len(end_calls), 1)
        args, stdin = end_calls[0]
        self.assertIn("--voice-seconds", args)
        self.assertEqual(args[args.index("--voice-seconds") + 1], "75")
        snap = json.loads(stdin)
        self.assertEqual(snap["delegations"][0]["tools"], ["agictl_system"])
        self.assertTrue(snap["delegations"][0]["spoken"])

    def test_queued_delegations_merge_into_one_turn(self):
        rt, _, sock = self._connected()
        sock.push({"type": "session.delegation.created", "delegation": {"id": "item_a"}})
        sock.push({"type": "session.delegation.created", "delegation": {"id": "item_b"}})
        time.sleep(0.2)
        text = rt.next_injection("")
        self.assertIn("item_a, item_b", text)
        sock.push({"type": "session.closed", "reason": "remote_hangup"})
        rt.next_injection("Both done.")
        commentary = [e for e in sock.sent if e["type"] == "session.commentary.append"]
        self.assertEqual(commentary[-1]["delegation_id"], "item_b")
        rt.shutdown()

    def test_duration_cap_wraps_then_closes(self):
        clock = FakeClock()
        bridge, sock = FakeBridge(), FakeSocket()
        rt, _ = _runtime(bridge, sock, clock=clock)
        rt.place("x", SETTINGS)
        clock.now += SETTINGS.max_minutes * 60 - 30
        rt.session.enforce_duration()
        self.assertIn("session.instructions.append", sock.sent_types())
        clock.now += 40
        text = rt.next_injection("")
        self.assertIn("LIVE CALL ENDED (close_requested", text)
        self.assertIn("session.close", sock.sent_types())

    def test_five_minute_notice_once_before_wrap_up(self):
        clock = FakeClock()
        bridge, sock = FakeBridge(), FakeSocket()
        rt, _ = _runtime(bridge, sock, clock=clock)
        rt.place("x", SETTINGS)  # 15-minute cap
        appends = lambda: [e for e in sock.sent if e["type"] == "session.instructions.append"]
        before = len(appends())
        clock.now += SETTINGS.max_minutes * 60 - lc.TIME_LEFT_NOTICE_SECONDS - 5
        rt.session.enforce_duration()
        self.assertEqual(len(appends()), before)
        clock.now += 10
        rt.session.enforce_duration()
        rt.session.enforce_duration()
        notices = appends()[before:]
        self.assertEqual(len(notices), 1)
        self.assertIn("five minutes", notices[0]["content"])
        clock.now += lc.TIME_LEFT_NOTICE_SECONDS - lc.WRAP_UP_LEAD_SECONDS
        rt.session.enforce_duration()
        self.assertIn("Wrap up now", appends()[-1]["content"])
        self.assertEqual(len(appends()[before:]), 2)
        rt.shutdown()

    def test_late_first_check_gives_wrap_up_only(self):
        clock = FakeClock()
        sock = FakeSocket()
        session = lc.LiveSession("sess_late", sock, max_minutes=15, clock=clock)
        clock.now += 15 * 60 - 30
        session.enforce_duration()
        contents = [e["content"] for e in sock.sent if e["type"] == "session.instructions.append"]
        self.assertEqual(len(contents), 1)
        self.assertIn("Wrap up now", contents[0])
        session.closed.set()

    def test_no_five_minute_notice_on_a_five_minute_call(self):
        clock = FakeClock()
        sock = FakeSocket()
        session = lc.LiveSession("sess_5", sock, max_minutes=5, clock=clock)
        session.enforce_duration()
        clock.now += 5 * 60 - lc.WRAP_UP_LEAD_SECONDS
        session.enforce_duration()
        contents = [e["content"] for e in sock.sent if e["type"] == "session.instructions.append"]
        self.assertEqual(len(contents), 1)
        self.assertIn("Wrap up now", contents[0])
        session.closed.set()

    def test_a_sixty_minute_call_closes_inside_the_voice_service_limit(self):
        self.assertEqual(lc.call_seconds(25), 25 * 60)
        self.assertEqual(lc.call_seconds(45), 45 * 60)
        self.assertEqual(lc.call_seconds(60), lc.VOICE_SESSION_LIMIT_SECONDS - lc.VOICE_SESSION_MARGIN_SECONDS)
        clock = FakeClock()
        sock = FakeSocket()
        session = lc.LiveSession("sess_60", sock, max_minutes=60, clock=clock)
        self.assertLess(session.deadline - session.started_at, lc.VOICE_SESSION_LIMIT_SECONDS)
        clock.now += lc.call_seconds(60) - lc.WRAP_UP_LEAD_SECONDS
        session.enforce_duration()
        contents = [e["content"] for e in sock.sent if e["type"] == "session.instructions.append"]
        self.assertIn("Wrap up now", contents[-1])
        session.closed.set()

    def test_phone_hangup_without_sideband_close_ends_call(self):
        clock = FakeClock()
        bridge, sock = FakeBridge(), FakeSocket()
        rt, _ = _runtime(bridge, sock, clock=clock)
        rt.place("x", SETTINGS, recipient_id="uid_ashok")
        bridge.phone_status = "ended"
        clock.now += lc.PHONE_STATUS_POLL_SECONDS + 1
        text = rt.next_injection("Connected to Ashok.")
        self.assertIn("LIVE CALL ENDED (phone_ended", text)
        self.assertIn("session.close", sock.sent_types())
        args = [a for a, _ in bridge.calls if a[0] == "end"][0]
        self.assertEqual(args[args.index("--close-reason") + 1], "phone_ended")
        self.assertIsNone(rt.next_injection("CALL SUMMARY: done"))

    def test_failed_end_update_is_retried(self):
        logs = []
        bridge, sock = FakeBridge(end_failures=1), FakeSocket()
        rt, _ = _runtime(bridge, sock)
        rt._log = logs.append
        rt.place("x", SETTINGS)
        sock.push({"type": "session.closed", "reason": "connection_lost", "usage": {"seconds": 117}})
        text = rt.next_injection("Connected.")
        self.assertIn("LIVE CALL ENDED (connection_lost", text)
        self.assertEqual(bridge.end_attempts, 2)
        self.assertFalse(any("close unfinished" in line for line in logs))

    def test_failed_end_update_stays_unfinished(self):
        logs = []
        bridge, sock = FakeBridge(end_failures=5), FakeSocket()
        rt, _ = _runtime(bridge, sock)
        rt._log = logs.append
        rt.place("x", SETTINGS)
        sock.push({"type": "session.closed", "reason": "connection_lost", "usage": {"seconds": 117}})
        text = rt.next_injection("Connected.")
        self.assertIn("LIVE CALL ENDED (connection_lost", text)
        self.assertEqual(bridge.end_attempts, lc.END_CLOSE_ATTEMPTS)
        self.assertTrue(any("VersaVoice close unfinished" in line for line in logs))

    def test_phone_status_live_keeps_waiting(self):
        clock = FakeClock()
        bridge, sock = FakeBridge(), FakeSocket()
        rt, _ = _runtime(bridge, sock, clock=clock)
        rt.place("x", SETTINGS)
        clock.now += lc.PHONE_STATUS_POLL_SECONDS + 1
        self.assertFalse(rt.session.phone_ended())
        self.assertIn("status", bridge.ops())
        self.assertNotIn("session.close", sock.sent_types())
        rt.shutdown()

    def test_shutdown_closes_open_call(self):
        rt, bridge, sock = self._connected()
        rt.shutdown("failed")
        self.assertIn("session.close", sock.sent_types())
        end_args = [a for a, _ in bridge.calls if a[0] == "end"][0]
        self.assertEqual(end_args[:4], ["end", "call_1", "--status", "failed"])


class TestLanguage(unittest.TestCase):
    TABLE = {
        "en": {"name": "English", "coverage": "voice"},
        "es": {"name": "Spanish", "coverage": "supported"},
        "zu": {"name": "Zulu", "coverage": "english"},
    }

    def test_supported_language_is_spoken(self):
        lang = lc.resolve_call_language("es|Spanish", self.TABLE)
        self.assertEqual((lang.code, lang.name, lang.coverage), ("es", "Spanish", "supported"))
        rule = lc.language_rule(lang)
        self.assertTrue(rule.startswith("Speak English."), rule)       # every call starts in English
        self.assertIn("offer once to continue in Spanish, and switch only if they say yes", rule)

    def test_uncovered_language_falls_back_to_english(self):
        lang = lc.resolve_call_language("zu|Zulu", self.TABLE)
        self.assertEqual((lang.code, lang.requested), ("en", "Zulu"))
        self.assertIn("not available in Zulu", lc.language_rule(lang))

    def test_unknown_and_auto(self):
        self.assertEqual(lc.resolve_call_language("xx|Klingon", self.TABLE).code, "en")
        auto = lc.resolve_call_language("auto|Auto-detect", self.TABLE)
        self.assertEqual(lc.language_rule(auto), "Speak English unless they ask to switch.")

    def test_a_chosen_language_is_spoken_without_an_offer(self):
        # LVC-43: the person chose it for calls (VersaVoice callLanguage).
        lang = lc.resolve_call_language("zu|Zulu", self.TABLE, chosen="es")
        self.assertEqual((lang.code, lang.chosen), ("es", True))
        rule = lc.language_rule(lang)
        self.assertTrue(rule.startswith("Speak Spanish"), rule)
        self.assertNotIn("offer", rule)

    def test_chosen_english_ends_the_offer(self):
        lang = lc.resolve_call_language("es|Spanish", self.TABLE, chosen="en")
        self.assertEqual((lang.code, lang.chosen), ("en", True))
        rule = lc.language_rule(lang)
        self.assertTrue(rule.startswith("Speak English: they chose it"), rule)
        self.assertNotIn("Spanish", rule)

    def test_a_chosen_language_the_voice_does_not_speak(self):
        lang = lc.resolve_call_language("es|Spanish", self.TABLE, chosen="zu")
        self.assertEqual((lang.code, lang.requested, lang.chosen), ("en", "Zulu", True))
        self.assertIn("They chose Zulu for calls, but calls are not available in it", lc.language_rule(lang))

    def test_the_call_ended_message_asks_to_keep_a_choice(self):
        offered = lc.resolve_call_language("es|Spanish", self.TABLE)
        text = lc.call_ended_message("remote_hangup", 60, [], offered, call_id="call_9")
        self.assertIn("yes or no to the offered language", text)
        self.assertIn("`message calls language call_9 <code>`", text)
        chosen = lc.resolve_call_language("", self.TABLE, chosen="es")
        text = lc.call_ended_message("remote_hangup", 60, [], chosen, call_id="call_9")
        self.assertIn("another language on calls from now on", text)
        # No call id (or a call that never reached VersaVoice): nothing to keep.
        self.assertNotIn("message calls language", lc.call_ended_message("remote_hangup", 60, [], offered))
        self.assertNotIn("message calls language",
                         lc.call_ended_message("remote_hangup", 60, [], offered, call_id="local_ab12"))

    def test_shipped_map_covers_the_93_versavoice_languages(self):
        table = lc.load_language_map()
        self.assertEqual(len(table), 93)
        self.assertEqual({k for k, v in table.items() if v["coverage"] == "voice"}, {"en", "pt"})
        app_langs = os.path.join(os.path.dirname(__file__), *[".."] * 5,
                                 "app", "lib", "features", "profile", "domain", "languages.dart")
        if os.path.isfile(app_langs):
            text = open(app_langs, encoding="utf-8").read()
            body = text[text.index("static const List<AppLanguage> all"):]
            codes = set(re.findall(r"code:\s*'([^']+)'", body))
            self.assertEqual(codes, set(table))


class TestVoiceCardAndSummary(unittest.TestCase):
    def test_voice_card_sections(self):
        card = lc.voice_instructions("Versa", "Sam", "Task 12 needs a day.",
                                     language=lc.CallLanguage("es", "Spanish", "supported", "Spanish"),
                                     style_notes="prefers short updates")
        for part in ("Delegation policy:", "Backend tools:", "Delegate to the backend when:",
                     "Do not delegate to the backend when:", "Approvals cannot be given by voice",
                     "offer once to continue in Spanish", "prefers short updates", "not a simulated personality",
                     "Purpose:", "Duty: safeguard Sam", "Understanding Sam:", "Plain language:",
                     "Stay within what is true:"):
            self.assertIn(part, card)
        self.assertNotRegex(card, r"\{[A-Z_]+\}")
        self.assertNotIn("<!--", card)
        self.assertIn("first name, Sam", card)
        self.assertNotIn("full name", card)
        self.assertIn("never say a placeholder", card)
        # 520 until the two lines on an acknowledgement and on waiting (LVC-89, LVC-90);
        # 560 until the acknowledgement rule was made exact (D65).
        self.assertLess(len(card.split()), 575)   # ≈ 770 tokens

    def test_pu_call_name_is_first_name_only(self):
        self.assertEqual(lc.pu_call_name({"first_name": "Alex", "display_name": "Alex Morgan"}), "Alex")
        self.assertEqual(lc.pu_call_name({"display_name": "Alex Morgan"}), "Alex")
        self.assertEqual(lc.pu_call_name({"first_name": "  ", "display_name": "Alex"}), "Alex")
        self.assertEqual(lc.pu_call_name({}), "")
        self.assertEqual(lc.pu_call_name(None), "")

    def test_call_name_prefers_stored_first_name(self):
        self.assertEqual(lc.call_name("Mary Anne", "Mary Anne Smith"), "Mary Anne")
        self.assertEqual(lc.call_name("", "Ashok Patel"), "Ashok")
        self.assertEqual(lc.call_name(None, None), "")

    def test_connection_call_uses_bridge_first_name(self):
        bridge, sock = FakeBridge(), FakeSocket()
        real_call = bridge.__call__

        def with_first_name(args, stdin, timeout):
            out = real_call(args, stdin, timeout)
            if args[0] == "open":
                out["callee_name"] = "Mary Anne Smith"
                out["callee_first_name"] = "Mary Anne"
            return out

        rt, posted = _runtime(with_first_name, sock)
        result = rt.place("Checking in.", SETTINGS, recipient_id="contact_1")
        self.assertEqual(result["status"], "connected")
        instructions = posted[0][1]["session"]["instructions"]
        self.assertIn("first name, Mary Anne", instructions)
        self.assertNotIn("Smith", instructions)
        rt.shutdown()

    def test_missing_voice_card_fails_before_ringing(self):
        bridge, sock = FakeBridge(), FakeSocket()
        rt, posted = _runtime(bridge, sock)
        with unittest.mock.patch.object(lc, "VOICE_CARD_PATH", "/nonexistent/live_call_voice.md"):
            result = rt.place("x", SETTINGS)
        self.assertEqual(result["status"], "failed")
        self.assertIn("voice card", result["error"])
        self.assertEqual(bridge.calls, [])
        self.assertEqual(posted, [])

    def test_start_context_brief_profile_games(self):
        items = lc.call_start_context(
            pu_name="Sam", brief="Need a yes or no on moving QA to Friday; web-dev is free then.",
            profile="timezone: America/New_York; role: founder",
            games=[{"name": "Ship 2.4", "postulate": "Live calls in the stores", "posture": "aggressive"},
                   {"name": "Health", "postulate": "", "posture": "defensive"}],
            last_call="2026-09-26 (4.2 min, ended) — Chose Friday.",
        )
        self.assertEqual(len(items), 2)
        self.assertTrue(items[0].startswith("COA's brief for this call: Need a yes or no"))
        self.assertIn("What you know about Sam: timezone", items[1])
        self.assertIn("Ship 2.4 (Live calls in the stores) — tone: brisk and decisive", items[1])
        self.assertIn("Health — tone: calm, reassuring", items[1])
        self.assertIn("Your last call with Sam", items[1])
        self.assertNotIn("posture", " ".join(items).lower())
        self.assertEqual(lc.call_start_context(pu_name="Sam"), [])

    def test_account_profile_from_versavoice(self):
        abilities = [{"name": f"Skill {i}", "level": i} for i in range(1, 12)]
        abilities.append({"name": "Cooking", "level": 9})
        line = lc.account_profile_line({
            "dateOfBirth": "1980-05-12T00:00:00.000Z",
            "countryOfBirth": "South Africa",
            "nearestCity": "Austin",
            "stateOrProvince": "Texas",
            "countryOfResidence": "United States",
            "chromosome": "XY",
            "abilities": abilities,
        })
        self.assertIn("born 12 May 1980 in South Africa", line)
        self.assertIn("lives in Austin, Texas, United States", line)
        self.assertIn("voice setting: male voice", line)
        self.assertNotIn("chromosome", line.lower())
        self.assertNotRegex(line, r"\bXY?\b")
        shown = line.split("abilities: ", 1)[1].split(", ")
        self.assertEqual(len(shown), 10)
        self.assertEqual(shown[0], "Skill 10 (strong)")
        self.assertIn("Cooking (strong)", shown)
        self.assertNotIn("Skill 1 (some)", line)
        self.assertNotIn("Skill 11", line)
        self.assertEqual(lc.account_profile_line({"chromosome": "XX"}), "voice setting: female voice")
        # Legacy values cached from older syncs still map
        self.assertEqual(lc.account_profile_line({"chromosome": "X"}), "voice setting: male voice")
        self.assertEqual(lc.account_profile_line({"chromosome": "Y"}), "voice setting: female voice")
        self.assertEqual(lc.account_profile_line({"chromosome": "Reflective"}), "voice setting: your voice")
        self.assertEqual(lc.account_profile_line({}), "")
        self.assertEqual(lc.account_profile_line({"abilities": "not json"}), "")

    def test_a_chosen_call_language_from_versavoice_wins(self):
        # LVC-43: the open answer carries callee_call_language; no offer is made.
        bridge, sock = FakeBridge(), FakeSocket()
        opened = bridge.__call__

        def bridge_with_choice(args, stdin, timeout):
            out = opened(args, stdin, timeout)
            if args[0] == "open":
                out["callee_call_language"] = "en"
            return out

        posted = []

        def http_post(url, body, headers):
            posted.append(body)
            return 201, json.dumps({"session": {"id": "live_x"}, "transport": {"sdp": "ans"}})

        lines = []
        rt = lc.LiveCallRuntime(
            agent_label="Versa", pu_name="Sam", api_key_resolver=lambda: "k", bridge=bridge_with_choice,
            sideband_factory=lambda k, s: sock, http_post=http_post, log=lines.append,
            context_provider=lambda: {"language": lc.CallLanguage("fr", "French", "supported", "French")},
        )
        self.assertEqual(rt.place("x", SETTINGS)["status"], "connected")
        instructions = posted[0]["session"]["instructions"]
        self.assertIn("Speak English: they chose it for calls", instructions)
        self.assertNotIn("French", instructions)
        self.assertTrue(any("language=en chosen" in line for line in lines), lines)
        rt.shutdown()

    def test_context_drives_session_and_last_call(self):
        bridge, sock = FakeBridge(), FakeSocket()
        posted = []

        def http_post(url, body, headers):
            posted.append(body)
            return 201, json.dumps({"session": {"id": "live_x"}, "transport": {"sdp": "ans"}})

        rt = lc.LiveCallRuntime(
            agent_label="Versa", pu_name="Sam", api_key_resolver=lambda: "k", bridge=bridge,
            sideband_factory=lambda k, s: sock, http_post=http_post, log=lambda m: None,
            context_provider=lambda: {
                "language": lc.CallLanguage("fr", "French", "supported", "French"),
                "style_notes": "", "last_call": "2026-09-26 04:41 UTC (4.2 min, ended) — Chose Friday.",
                "pu_profile": "role: founder",
                "games": [{"name": "Ship 2.4", "postulate": "", "posture": "steady"}],
            },
        )
        self.assertEqual(rt.place("x", SETTINGS, brief="QA date: Friday or Monday?")["status"], "connected")
        self.assertIn("Speak English. Their profile language is French", posted[0]["session"]["instructions"])
        self.assertNotIn("Speak French", posted[0]["session"]["instructions"])
        thinking = [e["content"] for e in sock.sent if e["type"] == "session.thinking.append"]
        self.assertEqual(thinking[0], "COA's brief for this call: QA date: Friday or Monday?")
        self.assertIn("role: founder", thinking[1])
        self.assertIn("Ship 2.4 — tone: calm and methodical", thinking[1])
        self.assertIn("Chose Friday", thinking[1])
        rt.shutdown()

    def test_connection_call_omits_pu_profile(self):
        bridge, sock = FakeBridge(), FakeSocket()
        posted = []

        def http_post(url, body, headers):
            posted.append(body)
            return 201, json.dumps({"session": {"id": "live_x"}, "transport": {"sdp": "ans"}})

        rt = lc.LiveCallRuntime(
            agent_label="Versa", pu_name="Sam", api_key_resolver=lambda: "k", bridge=bridge,
            sideband_factory=lambda k, s: sock, http_post=http_post, log=lambda m: None,
            context_provider=lambda: {
                "language": lc.CallLanguage("fr", "French", "supported", "French"),
                "style_notes": "short updates", "last_call": "Chose Friday.",
                "pu_profile": "role: founder",
                "games": [{"name": "Ship 2.4", "postulate": "", "posture": "steady"}],
            },
        )
        result = rt.place("Checking in.", SETTINGS, brief="The invoice is ready.",
                          recipient_id="contact_1")
        self.assertEqual(result["status"], "connected")
        self.assertEqual(bridge.calls[0][0],
                         ["open", "--reason", "Checking in.", "--recipient", "contact_1"])
        instructions = posted[0]["session"]["instructions"]
        self.assertIn("first name, Ashok", instructions)
        self.assertNotIn("Patel", instructions)
        self.assertNotIn("full name", instructions)
        self.assertIn("Do not mention the Primary User", instructions)
        self.assertNotIn("role: founder", instructions)
        self.assertNotIn("Speak French", instructions)
        thinking = [e["content"] for e in sock.sent if e["type"] == "session.thinking.append"]
        self.assertEqual(len(thinking), 1)
        self.assertIn("The invoice is ready.", thinking[0])
        self.assertNotIn("founder", thinking[0])
        rt.shutdown()

    def test_unconnected_recipient_does_not_ring(self):
        bridge, sock = FakeBridge(refuse=True), FakeSocket()
        rt, posted = _runtime(bridge, sock)
        result = rt.place("Hello.", SETTINGS, recipient_id="stranger")
        self.assertEqual(result["status"], "failed")
        self.assertIn("not connected", result["error"])
        self.assertEqual(bridge.ops(), ["open"])
        self.assertEqual(posted, [])
        self.assertIsNone(rt.session)

    def test_summary_captured_after_call_ended(self):
        bridge, sock = FakeBridge(), FakeSocket()
        rt, _ = _runtime(bridge, sock)
        rt.place("x", SETTINGS)
        sock.push({"type": "session.closed", "reason": "remote_hangup", "usage": {"seconds": 30}})
        ended = rt.next_injection("")
        self.assertIn("CALL SUMMARY:", ended)
        self.assertIn("Create a task", ended)
        self.assertTrue(rt.awaiting_summary)
        rt.capture_summary("Sent the summary.\nCALL SUMMARY: Discussed task 12; QA moved to Friday. Next: web-dev runs QA.")
        args, stdin = bridge.calls[-1]
        self.assertEqual(args, ["summary", "call_1"])
        self.assertEqual(stdin, "Discussed task 12; QA moved to Friday. Next: web-dev runs QA.")
        self.assertFalse(rt.awaiting_summary)
        rt.capture_summary("again")
        self.assertEqual(bridge.calls[-1][0], ["summary", "call_1"])
        self.assertEqual(len([a for a, _ in bridge.calls if a[0] == "summary"]), 1)

    def _narrating_runtime(self, narrate=True):
        clock = FakeClock()
        bridge, sock = FakeBridge(), FakeSocket()
        rt, _ = _runtime(bridge, sock, clock=clock)
        settings = LiveCallSettings(**{**SETTINGS.__dict__, "narrate_progress": narrate})
        rt.place("x", settings)
        sock.push({"type": "session.delegation.created", "delegation": {"id": "item_n"}})
        text = rt.next_injection("")
        return rt, sock, clock, text

    def test_narration_is_spoken_with_pacing(self):
        rt, sock, clock, text = self._narrating_runtime()
        self.assertIn("spoken while they wait", text)
        rt.note_tool_calls(["agictl_task"], "Let me look at your tasks.")          # too soon
        clock.now += 4
        rt.note_tool_calls(["agictl_task"], "Let me pull up the QA schedule.")     # spoken
        clock.now += 3
        rt.note_tool_calls(["agictl_project"], "Checking the project too.")        # gap too short
        clock.now += 9
        rt.note_tool_calls(["agictl_task"], [{"type": "text", "text": "Almost there."}])  # spoken
        rt.note_tool_calls(["agictl_task"], "")                                    # no text → quiet
        spoken = [e["content"] for e in sock.sent if e["type"] == "session.commentary.append"]
        quiet = [e["content"] for e in sock.sent if e["type"] == "session.thinking.append"]
        self.assertEqual(spoken, ["Let me pull up the QA schedule.", "Almost there."])
        self.assertIn("Let me look at your tasks.", quiet)
        self.assertIn("Checking the project too.", quiet)
        self.assertIn("Working on it: checking the tasks.", quiet)
        self.assertFalse([q for q in quiet if "agictl_" in q])
        rt.shutdown()

    def test_narration_off_keeps_progress_quiet(self):
        rt, sock, clock, text = self._narrating_runtime(narrate=False)
        self.assertNotIn("spoken while they wait", text)
        clock.now += 10
        rt.note_tool_calls(["agictl_task"], "Let me pull up the QA schedule.")
        self.assertFalse([e for e in sock.sent if e["type"] == "session.commentary.append"])
        rt.shutdown()

    def test_parse_reply(self):
        reply = lc.parse_reply(
            "Friday is set.\nNOTE: QA owner is web-dev\n`STEER: ask whether Friday also works for web-dev`\n"
            "FOLLOW UP: check web-dev's queue and report back"
        )
        self.assertEqual(reply.spoken, "Friday is set.")
        self.assertEqual(reply.note, "QA owner is web-dev")
        self.assertEqual(reply.steer, "ask whether Friday also works for web-dev")
        self.assertEqual(reply.follow_up, "check web-dev's queue and report back")
        self.assertEqual(lc.parse_reply("Plain answer.").spoken, "Plain answer.")

    def _one_delegation(self, rt, sock, did="item_s"):
        sock.push({"type": "session.delegation.created", "delegation": {"id": did}})
        return rt.next_injection("")

    def test_steer_note_and_unprompted_follow_up(self):
        bridge, sock = FakeBridge(), FakeSocket()
        rt, _ = _runtime(bridge, sock, **_fake_time())
        rt.place("x", SETTINGS)
        first = self._one_delegation(rt, sock)
        self.assertIn("FOLLOW UP:", first)
        follow = rt.next_injection(
            "One moment, I'll check with web-dev.\nNOTE: web-dev owns QA\n"
            "STEER: keep them company briefly while you check\nFOLLOW UP: check web-dev's queue"
        )
        sent = sock.sent
        commentary = [e for e in sent if e["type"] == "session.commentary.append"]
        self.assertEqual(commentary[-1], {**commentary[-1], "delegation_id": "item_s",
                                          "content": "One moment, I'll check with web-dev."})
        self.assertTrue(any(e["type"] == "session.thinking.append" and e["content"] == "web-dev owns QA"
                            for e in sent))
        steer = [e for e in sent if e["type"] == "session.instructions.append"]
        self.assertEqual(steer[-1]["content"],
                         "Guidance from COA (the backend): keep them company briefly while you check")
        self.assertIn("follow-up you promised", follow)
        self.assertIn("check web-dev's queue", follow)
        self.assertTrue(rt.in_turn())
        rt.note_tool_calls(["agictl_task"], "")
        self.assertIsNone([e for e in sock.sent if e["type"] == "session.thinking.append"][-1]["delegation_id"])

        threading.Timer(0.3, sock.push, args=({"type": "session.closed", "reason": "remote_hangup"},)).start()
        rt.next_injection("web-dev can run QA Friday morning.")
        report = [e for e in sock.sent if e["type"] == "session.instructions.append"][-1]
        self.assertIsNone(report["delegation_id"])
        self.assertIn("Tell Sam now", report["content"])
        self.assertIn("web-dev can run QA Friday morning.", report["content"])
        self.assertNotIn("web-dev can run QA Friday morning.",
                         [e["content"] for e in sock.sent if e["type"] == "session.commentary.append"])
        self.assertTrue(rt.delegations["follow_up_1"].spoken)
        snap = json.loads([s for a, s in bridge.calls if a[0] == "end"][0])
        self.assertEqual([d["delegation_id"] for d in snap["delegations"]], ["item_s", "follow_up_1"])
        self.assertEqual(snap["delegations"][0]["follow_up"], "check web-dev's queue")

    def _hang_up_soon(self, sock, delay=0.3):
        threading.Timer(delay, sock.push, args=({"type": "session.closed", "reason": "remote_hangup"},)).start()

    def test_follow_ups_are_capped_at_two(self):
        bridge, sock = FakeBridge(), FakeSocket()
        rt, _ = _runtime(bridge, sock, **_fake_time())
        rt.place("x", SETTINGS)
        self._one_delegation(rt, sock, "item_1")
        nxt = rt.next_injection("Checking.\nFOLLOW UP: look at the build logs")
        self.assertIn("Follow-up: look at the build logs", nxt)
        self.assertIn("FOLLOW UP:", nxt)
        nxt = rt.next_injection("Logs are clean.\nFOLLOW UP: second")
        self.assertIn("Follow-up: second", nxt)
        self.assertNotIn("FOLLOW UP:", nxt)                # last one: this reply is the report
        self.assertIn("No follow-ups are left on this call", nxt)
        self._hang_up_soon(sock)
        ended = rt.next_injection("Second done.\nFOLLOW UP: third")
        self.assertIn("LIVE CALL ENDED", ended)           # third not run: cap of 2
        self.assertIn("did not run: third", ended)
        self.assertEqual(rt.follow_ups_used, 2)

    def test_delegation_offers_follow_up_only_while_under_cap(self):
        self.assertIn("FOLLOW UP:", lc.delegation_message(["d"], [], "x", follow_ups_left=1))
        spent = lc.delegation_message(["d"], [], "x", follow_ups_left=0)
        self.assertNotIn("FOLLOW UP:", spent)
        self.assertIn("No follow-ups are left on this call", spent)

    def test_correction_mid_turn_keeps_stale_answer_quiet(self):
        bridge, sock = FakeBridge(), FakeSocket()
        rt, _ = _runtime(bridge, sock, **_fake_time())
        rt.place("x", SETTINGS)
        self._one_delegation(rt, sock, "item_1")
        sock.push({"type": "session.input_transcript.delta", "delta": "Actually, make it Thursday."})
        sock.push({"type": "session.delegation.created", "delegation": {"id": "item_2"}})
        time.sleep(0.2)
        nxt = rt.next_injection("QA is set for Friday.\nFOLLOW UP: tell web-dev")
        self.assertIn("item_2", nxt)
        self.assertIn("was NOT spoken", nxt)
        self.assertIn("QA is set for Friday.", nxt)
        self.assertIn("PU: Actually, make it Thursday.", nxt)
        self.assertIn("Delivery check — your report \"QA is set for Friday.\"", nxt)
        spoken = [e["content"] for e in sock.sent if e["type"] == "session.commentary.append"]
        self.assertNotIn("QA is set for Friday.", spoken)
        handed = [e["content"] for e in sock.sent if e["type"] == "session.instructions.append"]
        self.assertTrue(any("If this still answers" in c and "QA is set for Friday." in c for c in handed))
        self.assertEqual(rt.pending_follow_up, "")
        self._hang_up_soon(sock)
        rt.next_injection("QA is set for Thursday.")
        spoken = [e["content"] for e in sock.sent if e["type"] == "session.commentary.append"]
        self.assertEqual(spoken[-1], "QA is set for Thursday.")

    def test_repeat_delegation_is_answered_quietly(self):
        bridge, sock = FakeBridge(), FakeSocket()
        rt, _ = _runtime(bridge, sock)
        rt.place("x", SETTINGS)
        sock.push({"type": "session.input_transcript.delta", "delta": "What's task 12 about?"})
        self._one_delegation(rt, sock, "item_1")
        sock.push({"type": "session.delegation.created", "delegation": {"id": "item_1b"}})
        self._hang_up_soon(sock, delay=2.5)
        ended = rt.next_injection("Task 12 is the Live Call POC.")
        self.assertIn("LIVE CALL ENDED", ended)
        repeat = [e for e in sock.sent if e["type"] == "session.thinking.append" and e["delegation_id"] == "item_1b"]
        self.assertIn("already answered: Task 12 is the Live Call POC.", repeat[0]["content"])
        self.assertTrue(rt.delegations["item_1b"].duplicate)
        spoken = [e["content"] for e in sock.sent if e["type"] == "session.commentary.append"]
        self.assertEqual(spoken.count("Task 12 is the Live Call POC."), 1)

    def test_prompt_block_and_last_call_line(self):
        line = lc.last_call_line({"created_at": "2026-09-26T04:41:10Z", "voice_seconds": 252,
                                  "status": "ended", "summary": "Chose Friday.", "reason": "x"})
        # Stored in UTC, shown in the machine's zone with its name (state_time_display.md).
        import local_time
        self.assertEqual(line, f"{local_time.show('2026-09-26T04:41:10Z')} (4.2 min, ended) — Chose Friday.")
        self.assertNotIn(" UTC (", line.replace(local_time.zone_label('2026-09-26T04:41:10Z') + " (", ""))
        self.assertEqual(lc.last_call_line(None), "")
        ready = lc.prompt_block(ready=True, reasons="ready", call_model="Google — Gemini 3.7 Flash",
                                language=lc.ENGLISH, last_call=line)
        self.assertIn("## ── LIVE CALL", ready)
        self.assertIn("agictl_call_pu", ready)
        self.assertIn("Last live call: 2026-09-26", ready)
        self.assertIn("up to 1 call per cycle as set now; the tool goes by the number set when "
                      "a call is placed", ready)
        self.assertIn("up to 3 calls per cycle",
                      lc.prompt_block(ready=True, reasons="ready", call_model="m", language=lc.ENGLISH,
                                      last_call="", calls_per_cycle=3))
        # What calls run on, and a machine with no OpenAI key: a connection cannot be
        # called from it (§3.17, A5), so the prompt does not offer that call.
        on_vv = lc.prompt_block(ready=True, reasons="ready", call_model="m", language=lc.ENGLISH,
                                last_call="", calls_run_on="calls run on VersaVoice AI (Gemini Live 1)")
        # The line holds what was set when the cycle started; each call's answer names its
        # own service (LVC-84).
        self.assertIn("Call language: English. Calls run on VersaVoice AI (Gemini Live 1). That is "
                      "the service as set when this cycle started. The Primary User can change it "
                      "at any time: the tool's answer names the service each call runs on.\n", on_vv)
        self.assertIn("the Primary User, or a VersaVoice connection, with the `agictl_call_pu` tool", on_vv)
        moved = lc.prompt_block(ready=True, reasons="ready", call_model="m", language=lc.ENGLISH, last_call="",
                                calls_run_on="calls run on your own OpenAI key (GPT-Live 1.2). VersaVoice AI is "
                                             "chosen and is not offered to this account yet.")
        self.assertIn("is not offered to this account yet. That is the service as set when this "
                      "cycle started.", moved)
        no_key = lc.prompt_block(ready=True, reasons="ready", call_model="m", language=lc.ENGLISH,
                                 last_call="", calls_run_on="calls run on VersaVoice AI (Gemini Live 1)",
                                 connection_calls=False)
        self.assertIn("you can call the Primary User with the `agictl_call_pu` tool", no_key)
        self.assertNotIn("or a VersaVoice connection", no_key)
        self.assertIn("A connection cannot be called from this machine: that call runs on the Primary "
                      "User's own OpenAI key, and there is none. Send them a chat message.\n", no_key)
        off = lc.prompt_block(ready=False, reasons="no call model set", call_model="none",
                              language=lc.ENGLISH, last_call="")
        self.assertIn("Do not offer calls", off)
        self.assertIn("Last live call: none yet", off)


class TestAgentHangup(unittest.TestCase):
    """§3.6 P3-D: COA ends the call with END CALL once the voice has finished."""

    def _connected(self):
        clock = FakeClock()

        def sleep(seconds):
            clock.now += seconds
            time.sleep(0.005)

        bridge, sock = FakeBridge(), FakeSocket()
        rt, _ = _runtime(bridge, sock, clock=clock, sleep=sleep)
        self.assertEqual(rt.place("QA date needs confirming.", SETTINGS)["status"], "connected")
        sock.push({"type": "session.input_transcript.delta", "delta": "That's all, thanks. Bye!"})
        sock.push({"type": "session.delegation.created", "delegation": {"id": "item_bye"}})
        self.assertIn("END CALL", rt.next_injection(""))
        return rt, bridge, sock, clock

    def _end_args(self, bridge):
        return [a for a, _ in bridge.calls if a[0] == "end"][0]

    def test_parse_end_call_variants(self):
        for text in ("Bye Sam!\nEND CALL", "Bye Sam!\n`END CALL`", "Bye Sam!\nend call.", "Bye Sam!\nEND CALL:"):
            reply = lc.parse_reply(text)
            self.assertTrue(reply.end_call, text)
            self.assertEqual(reply.spoken, "Bye Sam!")
        self.assertFalse(lc.parse_reply("I'll end call notes later.").end_call)

    def test_voice_card_lists_what_the_call_model_can_do(self):
        """LVC-38: the card's backend list comes from the call model's tools, in plain words."""
        tools = ["agictl_system", "agictl_task", "agictl_search", "agictl_knowledge", "agictl_browser",
                 "agictl_call_pu", "agictl_load_skill"]
        card = lc.voice_instructions("Versa", "Sam", "x", backend=lc.backend_abilities(tools))
        for part in ("tasks and schedules", "the documents they gave it", "searching the web",
                     "reading and using web pages", "the system and its settings",
                     "want something looked up", "Do not answer those from your own knowledge"):
            self.assertIn(part, card)
        self.assertNotIn("agictl", card)
        self.assertEqual(lc.backend_abilities([]), lc.DEFAULT_BACKEND)
        self.assertIn(lc.DEFAULT_BACKEND, lc.voice_instructions("Versa", "Sam", "x"))
        connection = lc.voice_instructions("Versa", "Ana", "x", connection=True,
                                           backend=lc.backend_abilities(tools))
        self.assertIn("searching the web", connection)
        self.assertNotRegex(connection, r"\{[A-Z_]+\}")

    def test_the_full_card_stays_short(self):
        everything = lc.backend_abilities(list(lc.TOOL_WORDS))
        card = lc.voice_instructions("Versa", "Sam", "Task 12 needs a day.", backend=everything,
                                     style_notes="prefers short updates")
        self.assertLess(len(card.split()), 600)

    def test_every_harness_tool_has_plain_words_or_is_never_named(self):
        """A new tool gets a TOOL_WORDS row, or the voice would not know the backend can do it."""
        harness = os.path.join(os.path.dirname(lc.__file__), "agent_harness.py")
        with open(harness, encoding="utf-8") as handle:
            names = set(re.findall(r"^def (agictl_[a-z_]+)\(", handle.read(), re.M))
        never_named = {"agictl_call_pu", "agictl_load_skill"}
        self.assertEqual(sorted(names - set(lc.TOOL_WORDS) - never_named), [])

    def test_step_and_done_lines_are_plain_words(self):
        self.assertEqual(lc.step_line(["agictl_task", "agictl_search", "agictl_task"]),
                         "Working on it: checking the tasks, searching the web.")
        self.assertEqual(lc.step_line(["agictl_load_skill"]), "Working on it.")
        done = lc.done_line([
            ("agictl_task", {"command": "task list --mine"}),
            ("agictl_task", {"command": "task create \"QA on Friday\" --due 2026-12-11"}),
            ("agictl_search", {"query": "weather Friday"}),
            ("agictl_memory", {"command": "memory system set pu.tone short"}),
            ("agictl_load_skill", {"name": "live_call"}),
        ])
        self.assertEqual(done, "What COA (the backend) did for this request: looked at the tasks; "
                               "changed the tasks; searched the web; saved a note. "
                               "Its answer says what came of it.")
        self.assertEqual(lc.done_line([("agictl_load_skill", {})]), "")

    def test_the_voice_hears_what_coa_did_after_each_answer(self):
        bridge, sock = FakeBridge(), FakeSocket()
        rt, _ = _runtime(bridge, sock, **_fake_time())
        rt.place("x", SETTINGS)
        sock.push({"type": "session.delegation.created", "delegation": {"id": "item_d"}})
        rt.next_injection("")
        rt.note_tool_calls(["agictl_task"], "", calls=[("agictl_task", {"command": "task update 12 --status done"})])
        rt.note_tool_calls(["agictl_message"], "", calls=[("agictl_message", {"command": "message inbox"})])
        threading.Timer(0.3, sock.push, args=({"type": "session.closed", "reason": "remote_hangup"},)).start()
        rt.next_injection("Task 12 is marked done.")
        quiet = [e for e in sock.sent if e["type"] == "session.thinking.append"]
        done = [e for e in quiet if e["content"].startswith("What COA (the backend) did")]
        self.assertEqual(len(done), 1)
        self.assertEqual(done[0]["delegation_id"], "item_d")
        self.assertIn("changed the tasks; read messages", done[0]["content"])
        rec = rt.delegations["item_d"]
        self.assertNotIn("actions", rec.as_dict())          # arguments never go to the call log
        rt.shutdown()

    def test_voice_card_says_only_backend_hangs_up(self):
        card = lc.voice_instructions("Versa", "Sam", "x")
        self.assertIn('delegate "end the call"', card)
        self.assertIn("never say you will hang up", card)

    def test_goodbye_then_close_as_agent_hangup(self):
        rt, bridge, sock, clock = self._connected()
        ended = rt.next_injection("Great, talk soon Sam!\nEND CALL")
        spoken = [e["content"] for e in sock.sent if e["type"] == "session.commentary.append"]
        self.assertEqual(spoken[-1], "Great, talk soon Sam!")
        self.assertIn("session.close", sock.sent_types())
        self.assertIn("LIVE CALL ENDED (agent_hangup", ended)
        self.assertGreaterEqual(clock.now - 1000.0, lc.HANGUP_SPEECH_START_SECONDS)
        args = self._end_args(bridge)
        self.assertEqual(args[args.index("--close-reason") + 1], "agent_hangup")
        snap = json.loads([s for a, s in bridge.calls if a[0] == "end"][0])
        self.assertTrue(snap["delegations"][-1]["end_call"])
        self.assertIsNone(rt.next_injection("CALL SUMMARY: done"))

    def test_bare_end_call_closes_without_speaking(self):
        rt, bridge, sock, clock = self._connected()
        before = len([e for e in sock.sent if e["type"] == "session.commentary.append"])
        ended = rt.next_injection("END CALL")
        after = len([e for e in sock.sent if e["type"] == "session.commentary.append"])
        self.assertEqual(before, after)
        self.assertTrue(any(e["type"] == "session.thinking.append" and "ending the call" in e["content"]
                            for e in sock.sent))
        self.assertIn("agent_hangup", ended)
        self.assertLess(clock.now - 1000.0, lc.HANGUP_SPEECH_START_SECONDS)

    def test_waits_for_goodbye_to_trail_off(self):
        rt, bridge, sock, clock = self._connected()
        sock.push({"type": "session.output_transcript.delta", "delta": "Bye for now,"})
        time.sleep(0.1)
        rt.next_injection("END CALL")
        self.assertGreaterEqual(clock.now - 1000.0, lc.HANGUP_QUIET_SECONDS - 0.01)
        self.assertLess(clock.now - 1000.0, lc.HANGUP_MAX_WAIT_SECONDS)

    def test_end_call_waits_for_follow_up_report(self):
        rt, bridge, sock, clock = self._connected()
        nxt = rt.next_injection("One moment, I'll check the logs.\nFOLLOW UP: check the build logs\nEND CALL")
        self.assertIn("Follow-up: check the build logs", nxt)
        self.assertIn("last report before the hang-up", nxt)
        self.assertNotIn("FOLLOW UP:", nxt)
        self.assertNotIn("session.close", sock.sent_types())
        self.assertTrue(rt.end_after_follow_up)
        ended = rt.next_injection("The build logs are clean.\nFOLLOW UP: rerun the suite")
        report = [e for e in sock.sent if e["type"] == "session.instructions.append"][-1]
        self.assertIn("The build logs are clean.", report["content"])
        self.assertIn("session.close", sock.sent_types())
        self.assertIn("LIVE CALL ENDED (agent_hangup", ended)
        self.assertIn("did not run: rerun the suite", ended)
        self.assertEqual(rt.follow_ups_used, 1)

    def test_follow_up_goes_to_chat_when_pu_hangs_up_first(self):
        rt, bridge, sock, clock = self._connected()
        sock.push({"type": "session.closed", "reason": "remote_hangup"})
        time.sleep(0.2)
        ended = rt.next_injection("I'll check the logs and message you.\nFOLLOW UP: check the build logs\nEND CALL")
        self.assertIn("did not run: check the build logs", ended)
        self.assertEqual(rt.follow_ups_used, 0)

    def test_report_ready_after_close_goes_to_chat(self):
        bridge, sock = FakeBridge(), FakeSocket()
        rt, _ = _runtime(bridge, sock)
        rt.place("x", SETTINGS)
        sock.push({"type": "session.delegation.created", "delegation": {"id": "item_1"}})
        rt.next_injection("")
        rt.next_injection("Checking.\nFOLLOW UP: look at the build logs")
        sock.push({"type": "session.closed", "reason": "remote_hangup"})
        time.sleep(0.2)
        ended = rt.next_injection("The build logs are clean.")
        self.assertIn("they did not hear it: The build logs are clean.", ended)

    def test_superseded_end_call_is_ignored(self):
        rt, bridge, sock, clock = self._connected()
        sock.push({"type": "session.input_transcript.delta", "delta": "Oh wait, one more thing."})
        sock.push({"type": "session.delegation.created", "delegation": {"id": "item_more"}})
        time.sleep(0.2)
        nxt = rt.next_injection("Bye!\nEND CALL")
        self.assertIn("item_more", nxt)
        self.assertNotIn("session.close", sock.sent_types())
        self.assertFalse(rt.hangup_requested)
        rt.shutdown()


class TestQuietCheck(unittest.TestCase):
    """§3.14: the voice answers by itself, hands COA nothing, and the line goes quiet."""

    def _connected(self):
        clock = FakeClock()

        def sleep(seconds):
            clock.now += seconds
            time.sleep(0.005)

        bridge, sock = FakeBridge(), FakeSocket()
        rt, _ = _runtime(bridge, sock, clock=clock, sleep=sleep)
        self.assertEqual(rt.place("Calling works again.", SETTINGS)["status"], "connected")
        sock.push({"type": "session.input_transcript.delta", "delta": "Is calling fixed?"})
        sock.push({"type": "session.delegation.created", "delegation": {"id": "item_1"}})
        self.assertIn("item_1", rt.next_injection(""))
        return rt, bridge, sock, clock

    def _say(self, sock, *events):
        for speaker, text in events:
            kind = "input" if speaker == "pu" else "output"
            sock.push({"type": f"session.{kind}_transcript.delta", "delta": text})
            time.sleep(0.08)   # the reader thread files each delta before the next speaker

    def _answer_then(self, rt, sock, clock, *events, quiet=lc.QUIET_CHECK_SECONDS + 1):
        """COA answers item_1; the exchange follows while the harness waits; then quiet."""
        import threading
        out = {}
        worker = threading.Thread(target=lambda: out.update(next=rt.next_injection("Yes, it is fixed.")))
        worker.start()
        time.sleep(0.15)       # the harness is now waiting for work
        self._say(sock, *events)
        clock.now += quiet
        worker.join(timeout=8)
        self.assertFalse(worker.is_alive(), "the harness is still waiting")
        return out["next"]

    def test_voice_says_it_is_ending_the_call_and_coa_closes_it(self):
        rt, bridge, sock, clock = self._connected()
        check = self._answer_then(rt, sock, clock, ("pu", "You can hang up."),
                                  ("voice", "Okay, ending the call."))
        self.assertIn("quiet check", check)
        self.assertIn("PU: You can hang up.", check)
        self.assertIn("You (voice): Okay, ending the call.", check)
        self.assertIn("only `END CALL`", check)
        self.assertIn("only `NO REPLY`", check)
        self.assertNotIn("session.close", sock.sent_types())
        ended = rt.next_injection("END CALL")
        self.assertIn("session.close", sock.sent_types())
        self.assertIn("LIVE CALL ENDED (agent_hangup", ended)
        snap = json.loads([s for a, s in bridge.calls if a[0] == "end"][0])
        self.assertEqual(snap["delegations"][-1]["delegation_id"], "quiet_check_1")
        self.assertTrue(snap["delegations"][-1]["end_call"])

    # ── The staged ending of a quiet call (D62, the Primary User 2026-12-29) ──

    @staticmethod
    def _said(sock):
        return [e["content"] for e in sock.sent if e["type"] == "session.instructions.append"]

    @staticmethod
    def _they_speak_when(sock, told, words="Yes, I'm here. What is due today?"):
        """The person speaks, and the voice hands it over, as soon as the voice is told ``told``."""
        real = sock.send

        def send(raw):
            real(raw)
            event = json.loads(raw)
            if event["type"] == "session.instructions.append" and event.get("content") == told:
                sock.push({"type": "session.input_transcript.delta", "delta": words})
                sock.push({"type": "session.delegation.created", "delegation": {"id": "item_2"}})
        sock.send = send

    def test_check_line_is_a_line_of_its_own_and_never_spoken(self):
        for text in ("CHECK LINE", "`CHECK LINE`", "check line."):
            reply = lc.parse_reply(text)
            self.assertTrue(reply.check_line, text)
            self.assertEqual(reply.spoken, "", text)
            self.assertFalse(reply.end_call, text)
        self.assertFalse(lc.parse_reply("I will check the line of the report.").check_line)

    def test_quiet_the_voice_asks_then_says_it_closes_then_the_call_closes(self):
        rt, bridge, sock, clock = self._connected()
        check = self._answer_then(rt, sock, clock, ("pu", "Thanks."), ("voice", "You're welcome."))
        self.assertIn("only `CHECK LINE`", check)
        before = clock.now
        ended = rt.next_injection("CHECK LINE")
        self.assertEqual(self._said(sock)[-2:], [lc.LINE_CHECK_ASK, lc.LINE_CHECK_CLOSING])
        self.assertIn("session.close", sock.sent_types())
        self.assertIn("LIVE CALL ENDED (agent_hangup", ended)
        self.assertIn("The call closed because nobody answered", ended)
        # Six seconds for an answer, then three more after the voice said the call closes.
        self.assertGreaterEqual(
            clock.now - before, lc.LINE_CHECK_ANSWER_SECONDS + lc.LINE_CHECK_CLOSING_SECONDS)

    def test_an_answer_to_the_question_keeps_the_call(self):
        rt, bridge, sock, clock = self._connected()
        self._answer_then(rt, sock, clock, ("pu", "Hold on."), ("voice", "Sure."))
        self._they_speak_when(sock, lc.LINE_CHECK_ASK)
        nxt = rt.next_injection("CHECK LINE")
        self.assertIn("item_2", nxt)
        self.assertIn("What is due today?", nxt)
        self.assertNotIn(lc.LINE_CHECK_CLOSING, self._said(sock))
        self.assertNotIn("session.close", sock.sent_types())
        self.assertFalse(rt.closed_quiet)
        rt.shutdown()

    def test_a_word_after_the_voice_said_it_closes_keeps_the_call_too(self):
        rt, bridge, sock, clock = self._connected()
        self._answer_then(rt, sock, clock, ("pu", "Hold on."), ("voice", "Sure."))
        self._they_speak_when(sock, lc.LINE_CHECK_CLOSING)
        nxt = rt.next_injection("CHECK LINE")
        self.assertIn("item_2", nxt)
        self.assertNotIn("session.close", sock.sent_types())
        quiet = [e["content"] for e in sock.sent if e["type"] == "session.thinking.append"]
        self.assertIn(lc.LINE_CHECK_STAYS, quiet)
        rt.shutdown()

    # ── No call waits on a line nobody looks at (LVC-95, the Primary User 2026-12-29) ──

    def _wait_after(self, rt, reply):
        """COA answers ``reply`` and the harness waits for work again, in a thread."""
        import threading
        out = {}
        worker = threading.Thread(target=lambda: out.update(next=rt.next_injection(reply)))
        worker.start()
        time.sleep(0.2)
        return worker, out

    def test_a_held_call_nobody_speaks_on_is_asked_after_a_minute_then_closes(self):
        rt, bridge, sock, clock = self._connected()
        self._answer_then(rt, sock, clock, ("pu", "Hold on."), ("voice", "Sure."))
        worker, out = self._wait_after(rt, "NO REPLY")
        self.assertNotIn(lc.LINE_CHECK_ASK, self._said(sock))
        before = clock.now
        clock.now += lc.LINE_IDLE_SECONDS + 1
        worker.join(timeout=10)
        self.assertFalse(worker.is_alive(), "the held call is still waiting")
        self.assertEqual(self._said(sock)[-2:], [lc.LINE_CHECK_ASK, lc.LINE_CHECK_CLOSING])
        self.assertIn("session.close", sock.sent_types())
        self.assertIn("LIVE CALL ENDED (agent_hangup", out["next"])
        self.assertIn("The call closed because nobody answered", out["next"])
        # The harness ran it by itself: COA was asked once, at the quiet check.
        self.assertEqual((rt.quiet_checks, rt.idle_checks), (1, 1))
        self.assertGreaterEqual(
            clock.now - before,
            lc.LINE_IDLE_SECONDS + lc.LINE_CHECK_ANSWER_SECONDS + lc.LINE_CHECK_CLOSING_SECONDS)

    def test_a_word_at_the_one_minute_question_keeps_the_held_call(self):
        rt, bridge, sock, clock = self._connected()
        self._answer_then(rt, sock, clock, ("pu", "Hold on."), ("voice", "Sure."))
        self._they_speak_when(sock, lc.LINE_CHECK_ASK)
        worker, out = self._wait_after(rt, "NO REPLY")
        clock.now += lc.LINE_IDLE_SECONDS + 1
        worker.join(timeout=10)
        self.assertFalse(worker.is_alive())
        self.assertIn("item_2", out["next"])
        self.assertIn("What is due today?", out["next"])
        self.assertNotIn(lc.LINE_CHECK_CLOSING, self._said(sock))
        self.assertNotIn("session.close", sock.sent_types())
        self.assertFalse(rt.closed_quiet)
        rt.shutdown()

    def test_an_answer_nobody_replies_to_is_asked_after_a_minute_too(self):
        rt, bridge, sock, clock = self._connected()
        worker, out = self._wait_after(rt, "Yes, it is fixed.")
        self._say(sock, ("voice", "Yes, it is fixed. Does that answer it?"))
        clock.now += lc.LINE_IDLE_SECONDS + 1
        worker.join(timeout=10)
        self.assertFalse(worker.is_alive())
        self.assertEqual(self._said(sock)[-2:], [lc.LINE_CHECK_ASK, lc.LINE_CHECK_CLOSING])
        self.assertIn("The call closed because nobody answered", out["next"])
        self.assertEqual((rt.quiet_checks, rt.idle_checks), (0, 1))

    def test_the_minute_counts_from_the_last_word_and_from_the_start_of_the_wait(self):
        rt, bridge, sock, clock = self._connected()
        session = rt.session
        since = clock.now
        clock.now += lc.LINE_IDLE_SECONDS - 1
        self.assertFalse(session.line_left_quiet(since))
        clock.now += 1
        self.assertTrue(session.line_left_quiet(since))
        # A word from either side starts the minute again.
        self._say(sock, ("pu", "Still here."))
        self.assertFalse(session.line_left_quiet(since))
        clock.now += lc.LINE_IDLE_SECONDS
        self.assertTrue(session.line_left_quiet(since))
        # A wait that begins after a long silent piece of work does not count that work.
        self.assertFalse(session.line_left_quiet(clock.now))
        # A request in hand is never a quiet line.
        sock.push({"type": "session.delegation.created", "delegation": {"id": "item_9"}})
        time.sleep(0.1)
        self.assertFalse(session.line_left_quiet(since))
        rt.shutdown()

    def test_the_quiet_check_tells_coa_the_line_is_looked_at_again(self):
        rt, bridge, sock, clock = self._connected()
        check = self._answer_then(rt, sock, clock, ("pu", "Hold on."), ("voice", "Sure."))
        self.assertIn(f"nobody speaks for {int(lc.LINE_IDLE_SECONDS)} seconds", check)
        self.assertEqual(lc.LINE_IDLE_SECONDS, 30)
        rt.shutdown()

    def test_no_line_check_when_they_spoke_while_coa_looked(self):
        rt, bridge, sock, clock = self._connected()
        self._answer_then(rt, sock, clock, ("pu", "Hold on."), ("voice", "Sure."))
        self._say(sock, ("pu", "I'm back."))
        sock.push({"type": "session.closed", "reason": "remote_hangup"})
        rt.next_injection("CHECK LINE")
        self.assertNotIn(lc.LINE_CHECK_ASK, self._said(sock))

    def test_end_call_at_a_quiet_check_waits_three_seconds_for_a_word(self):
        rt, bridge, sock, clock = self._connected()
        self._answer_then(rt, sock, clock, ("pu", "Hold on."), ("voice", "Sure."))
        real = rt.session.ending

        def ending(wire, spoken):
            told = real(wire, spoken)
            sock.push({"type": "session.input_transcript.delta", "delta": "Wait, I'm still here."})
            sock.push({"type": "session.delegation.created", "delegation": {"id": "item_2"}})
            return told
        rt.session.ending = ending
        nxt = rt.next_injection("END CALL")
        self.assertIn("item_2", nxt)
        self.assertNotIn("session.close", sock.sent_types())
        self.assertFalse(rt.hangup_requested)
        rt.shutdown()

    def test_no_reply_says_nothing_and_the_call_goes_on(self):
        rt, bridge, sock, clock = self._connected()
        self._answer_then(rt, sock, clock, ("pu", "Hmm, let me think."),
                          ("voice", "Sure, take your time."))
        before = list(sock.sent)
        sock.push({"type": "session.input_transcript.delta", "delta": "Okay, what is due today?"})
        sock.push({"type": "session.delegation.created", "delegation": {"id": "item_2"}})
        nxt = rt.next_injection("NO REPLY")
        self.assertEqual([e for e in sock.sent[len(before):]
                          if e["type"] in ("session.commentary.append", "session.instructions.append")], [])
        self.assertNotIn("session.close", sock.sent_types())
        self.assertIn("item_2", nxt)
        # Words COA only looked at are shown again with the request that follows them.
        self.assertIn("Hmm, let me think.", nxt)
        self.assertIn("what is due today", nxt)
        rt.shutdown()

    def test_no_reply_variants_are_never_spoken(self):
        for text in ("NO REPLY", "`NO REPLY`", "no reply.", "NO REPLY\nNOTE: they are thinking"):
            self.assertEqual(lc.parse_reply(text).spoken, "", text)
        self.assertEqual(lc.parse_reply("There was no reply from Matt yet.").spoken,
                         "There was no reply from Matt yet.")

    def test_one_check_per_exchange(self):
        rt, bridge, sock, clock = self._connected()
        self._answer_then(rt, sock, clock, ("pu", "Thanks."), ("voice", "You're welcome."))
        import threading
        out = {}
        worker = threading.Thread(target=lambda: out.update(next=rt.next_injection("NO REPLY")))
        worker.start()
        time.sleep(0.2)
        clock.now += lc.LINE_IDLE_SECONDS - 10   # a long silence, no new words
        time.sleep(0.3)
        self.assertTrue(worker.is_alive(), "a second check ran with no new exchange")
        self.assertEqual(rt.quiet_checks, 1)
        sock.push({"type": "session.closed", "reason": "remote_hangup"})
        worker.join(timeout=8)
        self.assertIn("LIVE CALL ENDED", out["next"])

    def test_no_check_while_the_voice_only_speaks_coas_answer(self):
        rt, bridge, sock, clock = self._connected()
        import threading
        out = {}
        worker = threading.Thread(target=lambda: out.update(next=rt.next_injection("Yes, it is fixed.")))
        worker.start()
        time.sleep(0.15)
        self._say(sock, ("voice", "Yes, it is fixed. Does that answer it?"))
        clock.now += lc.LINE_IDLE_SECONDS - 10
        time.sleep(0.3)
        self.assertTrue(worker.is_alive())
        self.assertEqual(rt.quiet_checks, 0)
        sock.push({"type": "session.closed", "reason": "remote_hangup"})
        worker.join(timeout=8)

    def test_no_check_when_the_pu_has_the_last_word(self):
        rt, bridge, sock, clock = self._connected()
        import threading
        out = {}
        worker = threading.Thread(target=lambda: out.update(next=rt.next_injection("Yes, it is fixed.")))
        worker.start()
        time.sleep(0.15)
        self._say(sock, ("voice", "Anything else?"), ("pu", "Let me see."))
        clock.now += lc.LINE_IDLE_SECONDS - 10
        time.sleep(0.3)
        self.assertTrue(worker.is_alive())
        self.assertEqual(rt.quiet_checks, 0)
        sock.push({"type": "session.closed", "reason": "remote_hangup"})
        worker.join(timeout=8)

    def test_no_check_before_the_line_has_been_quiet_long_enough(self):
        rt, bridge, sock, clock = self._connected()
        import threading
        out = {}
        worker = threading.Thread(target=lambda: out.update(next=rt.next_injection("Yes, it is fixed.")))
        worker.start()
        time.sleep(0.15)
        self._say(sock, ("pu", "Bye."), ("voice", "Bye for now."))
        clock.now += lc.QUIET_CHECK_SECONDS - 1
        time.sleep(0.3)
        self.assertTrue(worker.is_alive())
        self.assertEqual(rt.quiet_checks, 0)
        clock.now += 2
        worker.join(timeout=8)
        self.assertIn("quiet check", out["next"])
        rt.shutdown()

    def test_a_delegation_wins_over_the_check(self):
        rt, bridge, sock, clock = self._connected()
        import threading
        out = {}
        worker = threading.Thread(target=lambda: out.update(next=rt.next_injection("Yes, it is fixed.")))
        worker.start()
        time.sleep(0.15)
        self._say(sock, ("pu", "Bye."), ("voice", "Bye for now."))
        sock.push({"type": "session.delegation.created", "delegation": {"id": "item_bye"}})
        clock.now += lc.LINE_IDLE_SECONDS - 10
        worker.join(timeout=8)
        self.assertIn("item_bye", out["next"])
        self.assertEqual(rt.quiet_checks, 0)
        rt.shutdown()

    def test_coa_answers_what_the_voice_kept_and_a_late_delegation_is_a_repeat(self):
        rt, bridge, sock, clock = self._connected()
        check = self._answer_then(rt, sock, clock, ("pu", "And what is due today?"),
                                  ("voice", "Good question."))
        self.assertIn("And what is due today?", check)
        sock.voice.append([_voice("Two tasks are due today.")])
        import threading
        out = {}
        worker = threading.Thread(target=lambda: out.update(next=rt.next_injection("Two tasks are due today.")))
        worker.start()
        time.sleep(0.4)
        told = [e for e in sock.sent if e["type"] == "session.instructions.append"][-1]
        self.assertIn("Two tasks are due today.", told["content"])
        # The voice hands the same words over late: answered quietly, COA is not run again.
        sock.push({"type": "session.delegation.created", "delegation": {"id": "item_late"}})
        time.sleep(2.4)
        self.assertTrue(any(e["type"] == "session.thinking.append" and "already answered" in e["content"]
                            for e in sock.sent))
        sock.push({"type": "session.closed", "reason": "remote_hangup"})
        worker.join(timeout=10)
        self.assertIn("LIVE CALL ENDED", out["next"])

    def test_end_call_in_a_check_is_dropped_when_the_voice_hands_over_after_all(self):
        rt, bridge, sock, clock = self._connected()
        self._answer_then(rt, sock, clock, ("pu", "Bye."), ("voice", "Bye for now."))
        sock.push({"type": "session.input_transcript.delta", "delta": "Oh wait, one more thing."})
        sock.push({"type": "session.delegation.created", "delegation": {"id": "item_more"}})
        time.sleep(0.2)
        nxt = rt.next_injection("END CALL")
        self.assertIn("item_more", nxt)
        self.assertNotIn("session.close", sock.sent_types())
        rt.shutdown()

    def test_reply_help_says_a_steer_cannot_end_the_call(self):
        self.assertIn("The voice cannot hang up", lc.reply_lines_help())


def _voice(text):
    return {"type": "session.output_transcript.delta", "delta": text}


def _pu(text):
    return {"type": "session.input_transcript.delta", "delta": text}


class TestDeliveryCheck(unittest.TestCase):
    """G25: a report handed to the voice is checked against what the voice said."""

    def _call(self, voice):
        bridge, sock = FakeBridge(), FakeSocket()
        sock.voice = voice
        rt, _ = _runtime(bridge, sock, **_fake_time())
        rt.place("x", SETTINGS)
        sock.push({"type": "session.delegation.created", "delegation": {"id": "item_1"}})
        rt.next_injection("")
        return rt, sock

    def _later(self, sock, *events, delay=0.4):
        def push():
            for event in events:
                sock.push(event)
        threading.Timer(delay, push).start()

    def _reports(self, sock):
        return [e for e in sock.sent
                if e["type"] == "session.instructions.append" and "Tell Sam now" in e["content"]]

    def test_spoken_report_is_confirmed_to_coa(self):
        rt, sock = self._call([[_voice("Build logs are clean, Sam. Does that answer it?")]])
        rt.next_injection("Checking.\nFOLLOW UP: look at the build logs")
        self._later(sock, _pu("Great. And QA?"),
                    {"type": "session.delegation.created", "delegation": {"id": "item_2"}})
        nxt = rt.next_injection("The build logs are clean.")
        self.assertIn("item_2", nxt)
        self.assertIn('your report "The build logs are clean.": the voice spoke after it was sent '
                      "and was not interrupted", nxt)
        self.assertIn('The voice said: "Build logs are clean, Sam. Does that answer it?"', nxt)
        self.assertIn("check briefly that it answers", self._reports(sock)[0]["content"])
        self.assertEqual(len(self._reports(sock)), 1)
        self.assertEqual(rt.delegations["follow_up_1"].delivery, lc.DELIVERY_SPOKEN)
        rt.shutdown()

    def test_unspoken_report_is_sent_again_then_flagged(self):
        rt, sock = self._call([[], []])
        rt.next_injection("Checking.\nFOLLOW UP: look at the build logs")
        self._later(sock, _pu("Hello?"),
                    {"type": "session.delegation.created", "delegation": {"id": "item_2"}})
        nxt = rt.next_injection("The build logs are clean.")
        self.assertEqual(len(self._reports(sock)), 2)
        self.assertIn("the voice said nothing after it was sent", nxt)
        self.assertIn("restate it first in your reply", nxt)
        self.assertEqual(rt.delegations["follow_up_1"].delivery, lc.DELIVERY_NOT_SPOKEN)
        rt.shutdown()

    def test_cut_off_report_goes_back_to_coa(self):
        rt, sock = self._call([[_voice("The build logs are"), _pu("Wait, which build?")]])
        rt.next_injection("Checking.\nFOLLOW UP: look at the build logs")
        self._later(sock, {"type": "session.delegation.created", "delegation": {"id": "item_2"}})
        nxt = rt.next_injection("The build logs are clean.")
        self.assertEqual(len(self._reports(sock)), 1)       # the PU spoke: COA decides, no resend
        self.assertIn("they spoke over it", nxt)
        self.assertIn('The voice said: "The build logs are"', nxt)
        self.assertIn("PU: Wait, which build?", nxt)
        rt.shutdown()

    def test_unheard_closing_report_goes_to_chat(self):
        rt, sock = self._call([[], []])
        nxt = rt.next_injection("One moment.\nFOLLOW UP: check the build logs\nEND CALL")
        self.assertIn("last report before the hang-up", nxt)
        ended = rt.next_injection("The build logs are clean.")
        self.assertEqual(len(self._reports(sock)), 2)
        self.assertIn("LIVE CALL ENDED (agent_hangup", ended)
        self.assertIn("they did not hear it: The build logs are clean.", ended)

    def test_spoken_closing_report_hangs_up_without_chat_note(self):
        rt, sock = self._call([[_voice("Build logs are clean. Bye, Sam!")]])
        rt.next_injection("One moment.\nFOLLOW UP: check the build logs\nEND CALL")
        ended = rt.next_injection("The build logs are clean.")
        self.assertIn("LIVE CALL ENDED (agent_hangup", ended)
        self.assertNotIn("did not hear it", ended)


class TestCallSummaryRecipient(unittest.TestCase):
    def test_primary_user_call_summarizes_to_them(self):
        text = lc.call_ended_message("remote_hangup", 60, [])
        self.assertIn("Send the Primary User a short chat summary", text)
        self.assertNotIn("only to them", text)

    def test_connection_call_summarizes_only_to_the_callee(self):
        text = lc.call_ended_message(
            "remote_hangup", 60, [], callee_name="Sam", recipient_id="uid-sam",
        )
        self.assertIn("Send Sam a short chat summary", text)
        self.assertIn('message send uid-sam', text)
        self.assertIn("only to them", text)
        self.assertNotIn("Send the Primary User", text)

    def test_ended_injection_uses_the_stored_recipient(self):
        bridge, sock = FakeBridge(), FakeSocket()
        rt, _ = _runtime(bridge, sock, **_fake_time())
        rt.place("x", SETTINGS)
        rt.recipient_id = "uid-sam"
        rt.callee_name = "Sam"
        sock.push({"type": "session.closed", "reason": "remote_hangup"})
        time.sleep(0.2)
        ended = rt.next_injection("")
        self.assertIn("message send uid-sam", ended)
        self.assertNotIn("Send the Primary User", ended)


class TestSanitize(unittest.TestCase):
    def test_text_only_copies(self):
        human = HumanMessage(content=[{"type": "text", "text": "look"}, {"type": "image_url", "image_url": "data:..."}])
        ai = AIMessage(content=[{"type": "thinking", "thinking": "secret"}, {"type": "text", "text": "done"}])
        plain = HumanMessage(content="hi")
        out = lc.sanitize_for_call_model([human, ai, plain])
        self.assertEqual(out[0].content, "look\n" + lc.MEDIA_NOT_SHOWN)
        self.assertEqual(out[1].content, "done")
        self.assertIs(out[2], plain)
        self.assertIsInstance(human.content, list)

    def test_a_picture_viewed_on_the_call_goes_through(self):
        on_call = HumanMessage(
            content=[{"type": "text", "text": "view"}, {"type": "image_url", "image_url": "data:new"}],
            id="view-inject-call",
        )
        before = HumanMessage(
            content=[{"type": "text", "text": "old"}, {"type": "image_url", "image_url": "data:old"}],
            id="view-inject-cycle",
        )
        out = lc.sanitize_for_call_model([before, on_call], keep_ids={"view-inject-call"})
        self.assertEqual(out[0].content, "old\n" + lc.MEDIA_NOT_SHOWN)
        self.assertIs(out[1], on_call)
        self.assertIsInstance(out[1].content, list)

    def test_the_note_says_how_to_see_it_again(self):
        self.assertIn("agictl_view_image", lc.MEDIA_NOT_SHOWN)
        self.assertIn("before this call", lc.MEDIA_NOT_SHOWN)


if __name__ == "__main__":
    unittest.main()
