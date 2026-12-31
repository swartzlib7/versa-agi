"""A call on VersaVoice AI's voice (state_live_voice_call.md §3.17, LVC-54).

VersaVoice AI's Cloud Functions hold the voice session; the phone passes on what the voice
asks and says, and hands the voice what the machine sends. Here the call bridge is a stand-in
for VersaVoice AI's routes and for the phone: no network, no voice service, nobody is rung.
The tests follow the rows of the table "What of today's call carries over".
"""

import json
import threading
import time
import types
import unittest

from harness import live_call as lc

CARD = ("You are the voice of {AGENT}. You placed this call to {PU}. Reason: {REASON}"
        "{STYLE_NOTES}\nBackend tools: {BACKEND}.\nOnly the backend can hang up.{DELEGATING}\n"
        "{LANGUAGE_RULE}")
ASK = "Did last night's backup finish?"
# The turn that asks the voice to open the call, as the machine sends it (LVC-82).
OPENING = lc.VersaVoiceWire._say([lc.VERSAVOICE_OPENING])
SERVICES = {"versavoice": "VersaVoice AI (Gemini Live 1)",
            "openai": "the Primary User's own OpenAI key (GPT-Live 1.2)"}


def _settings(**more):
    values = dict(enabled=True, call_model="grok-4.6", voice_model="gpt-live-1.2", max_minutes=15,
                  join_timeout_seconds=45, calls_per_cycle=1, narrate_progress=False)
    values.update(more)
    return types.SimpleNamespace(**values)


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class VersaVoice:
    """VersaVoice AI as the call bridge shows it, and the phone behind it."""

    def __init__(self, app_voices=("openai", "versavoice")):
        self.calls: list[tuple[list[str], str | None]] = []
        self.app_voices = list(app_voices)
        self.callee_language = ""
        self.callee_call_language = ""
        self.session_answer = {"success": True, "status": "connecting", "session_id": "v1_abc",
                               "model": "gemini-live-1", "voice": "Fola", "thinking": "medium",
                               "language": "", "longest_seconds": 900}
        self.status = "live"
        self.at = 1_700_000_000_000       # the time VersaVoice AI stores with an event
        self.up: list[dict] = []          # what the phone passed on, numbered
        self.commands: list[dict] = []    # what the machine sent after the opening, in order
        self.opening: dict | None = None  # the turn that asks the voice to open the call
        self.opening_turn = OPENING       # what that turn is on this call
        self.opening_refused = False      # VersaVoice AI does not take the opening
        self.requests: list[list[dict]] = []
        self.batches: list[str] = []      # the name of every batch that reached VersaVoice AI
        self.lost_answers = 0             # this many sends arrive, and their answer is lost
        self.events_answer: dict | None = None
        self.commands_answers: list[dict] = []
        self.after_say: list[list[dict]] = []   # what the phone passes on after each text turn
        self.hangs_up = True              # the phone obeys the command `end`
        self.open_answers: list[dict] = []     # what VersaVoice AI says to the next calls placed
        self.moved_answer = {"success": True, "switched": True, "told": True}   # D59, no call to move
        self._cond = threading.Condition()

    # the phone
    def phone(self, *events):
        with self._cond:
            for event in events:
                self.up.append({**event, "n": len(self.up) + 1, "at": self.at})
            self._cond.notify_all()

    def said(self, who, text, more=False):
        self.phone({"kind": "words", "who": who, "text": text, **({"more": True} if more else {})})

    def asks(self, call_id, request=ASK):
        self.phone({"kind": "function_call", "callId": call_id, "name": "ask_coa",
                    "arguments": {"request": request}, "t": 4200})

    # the bridge
    def __call__(self, args, stdin, timeout):
        self.calls.append((list(args), stdin))
        op = args[0]
        if op == "open":
            if self.open_answers:
                return self.open_answers.pop(0)
            return {"success": True, "call_id": "call_v", "status": "calling",
                    "callee_language": self.callee_language,
                    "callee_call_language": self.callee_call_language}
        if op == "wait-offer":
            return {"success": True, "status": "offered", "sdp_offer": "v=0 offer",
                    "app_voices": list(self.app_voices)}
        if op == "voice-session":
            return dict(self.session_answer)
        if op == "events":
            if self.events_answer is not None:
                time.sleep(0.01)
                return dict(self.events_answer)
            after = int(args[args.index("--after") + 1])
            with self._cond:
                if len(self.up) <= after:
                    self._cond.wait(timeout=0.03)
                new = [dict(e) for e in self.up if e["n"] > after]
            return {"success": True, "status": self.status, "events": new,
                    "next": new[-1]["n"] if new else after}
        if op == "commands":
            body = json.loads(stdin)
            sent = body["commands"]
            if self.opening is None and sent == [self.opening_turn]:
                # The first thing sent on a call. Kept apart: `commands` is what follows it.
                self.opening = sent[0]
                if self.opening_refused:
                    return {"success": False, "code": "refused"}
                self.batches.append(body["batch"])
                return {"success": True, "n": 0}
            if self.commands_answers:
                answer = self.commands_answers.pop(0)
                if not answer.get("success"):
                    return answer
            # As VersaVoice AI does: a batch that comes again under a name it has stored
            # is stored once.
            again = body["batch"] in self.batches
            self.batches.append(body["batch"])
            if again:
                return {"success": True, "n": len(self.commands)}
            self.requests.append(sent)
            self.commands.extend(sent)
            for command in sent:
                if command["kind"] == "say" and self.after_say:
                    self.phone(*self.after_say.pop(0))
                if command["kind"] == "end" and self.hangs_up:
                    self.at += 61_000
                    self.phone({"kind": "usage", "usage": {"total_tokens": 17830}},
                               {"kind": "state", "state": "closed", "detail": command["reason"]})
            if self.lost_answers:
                self.lost_answers -= 1
                return {"success": False, "code": "vv_unreachable"}
            return {"success": True, "n": len(self.commands)}
        if op == "status":
            return {"success": True, "status": self.status}
        if op == "moved":
            return dict(self.moved_answer)
        return {"success": True}

    def ops(self):
        """What was asked of the bridge, in order; the reads of the events are left out."""
        return [a[0] for a, _ in self.calls if a[0] != "events"]

    def of(self, op):
        return [(a, s) for a, s in self.calls if a[0] == op]

    def kinds(self):
        return [c["kind"] for c in self.commands]

    def results(self):
        return [c for c in self.commands if c["kind"] == "function_result"]

    def says(self):
        return [c["text"] for c in self.commands if c["kind"] == "say"]


def _wait_for(condition, seconds=3.0):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if condition():
            return True
        time.sleep(0.005)
    return False


class _Call(unittest.TestCase):
    def _runtime(self, vv, *, key="sk-test", context=None, tools=("agictl_task", "agictl_search")):
        self.clock = Clock()
        self.posted = []
        self.sidebands = []
        self.keys_read = []
        self.logged = []

        def sleep(seconds):
            self.clock.now += seconds
            time.sleep(0.004)

        def http_post(url, body, headers):
            self.posted.append((url, body, headers))
            answer = getattr(self, "openai_answer", None)      # what OpenAI says, when not yes
            if isinstance(answer, Exception):
                raise answer
            if answer is not None:
                return answer
            return 201, json.dumps({"session": {"id": "live_abc"},
                                    "transport": {"type": "webrtc", "sdp": "v=0 answer"}})

        class Socket:
            def recv(self, timeout=None):
                time.sleep(0.01)
                raise TimeoutError()

            def send(self, raw):
                pass

            def close(self):
                pass

        def sideband(api_key, session_id):
            self.sidebands.append(session_id)
            if getattr(self, "sideband_error", None) is not None:
                raise self.sideband_error
            return Socket()

        def resolve_key():
            self.keys_read.append(1)
            return key

        rt = lc.LiveCallRuntime(
            agent_label="Nova", pu_name="Jo", api_key_resolver=resolve_key, bridge=vv,
            sideband_factory=sideband, http_post=http_post, log=self.logged.append,
            clock=self.clock, sleep=sleep,
            context_provider=(lambda: context) if context is not None else None,
            tool_names=list(tools))
        self.addCleanup(self._hang_up, rt)
        return rt

    @staticmethod
    def _hang_up(rt):
        if rt.session is not None and not rt.session.closed.is_set():
            rt.session.ended("test_over")

    def _connected(self, vv=None, settings=None, **more):
        vv = vv or VersaVoice()
        rt = self._runtime(vv, **more)
        with unittest.mock.patch.object(lc, "load_voice_card", return_value=CARD):
            result = rt.place("The backup report", settings or _settings(), brief="Keep it short.",
                              voice_route=lc.VERSAVOICE_ROUTE, voice_services=SERVICES)
        self.assertEqual(result.get("status"), "connected", result)
        self.placed = result
        vv.phone({"kind": "state", "state": "connected"})
        return rt, vv

    def _request(self, rt, vv, call_id="fc-1", words=ASK, request=ASK):
        """The person asks, the voice hands it over: the message COA gets."""
        vv.said("person", words)
        vv.said("voice", "Let me check.")
        vv.asks(call_id, request)
        return rt.next_injection("")

    @staticmethod
    def _then_asks(vv, when, call_id="fc-next", words="And the one before?"):
        """Once `when` holds, the person asks for something new: the turn after this one."""
        def later():
            _wait_for(when)
            time.sleep(0.03)
            vv.said("person", words)
            vv.asks(call_id, words)

        threading.Thread(target=later, daemon=True).start()


import unittest.mock  # noqa: E402


class TestPlacingTheCall(_Call):
    def test_what_holds_for_a_call_is_asked_of_the_bridge(self):
        # The bridge reads the settings file as it is now; this process holds the copy
        # made when the cycle began (LVC-80, LVC-81).
        asked = []
        answer = {"success": True, "voice_route": "openai", "reasons": [],
                  "max_minutes": 25, "join_timeout_seconds": 45, "calls_per_cycle": 5}

        def bridge(args, stdin, timeout):
            asked.append((args, stdin))
            return answer

        rt = lc.LiveCallRuntime(agent_label="Nova", pu_name="Jo", api_key_resolver=lambda: "",
                                bridge=bridge)
        self.assertEqual(rt.settings_now(), answer)
        self.assertEqual(asked, [(["now"], None)])

    def test_the_voice_is_asked_to_open_the_call(self):
        # Gemini Live says nothing until it is given a turn: the call began in silence
        # (met by the Primary User 2026-12-29, LVC-82).
        rt, vv = self._connected()
        self.assertEqual(vv.opening, OPENING)
        self.assertTrue(vv.opening["text"].startswith(
            f"{lc.COA_MARK} The call is connected and they are on the line. Open the call now"))
        self.assertIn("hello and their first name, then one sentence on why you called",
                      vv.opening["text"])
        # Sent as soon as the voice is made: the phone keeps it until its line is open.
        ops = vv.ops()
        self.assertEqual(ops.index("commands"), ops.index("voice-session") + 1)
        self.assertEqual(vv.commands, [])

    def test_a_call_whose_opening_could_not_be_sent_still_runs(self):
        vv = VersaVoice()
        vv.opening_refused = True
        rt, vv = self._connected(vv)
        self.assertTrue(any("the opening could not be sent" in line for line in self.logged))
        message = self._request(rt, vv)
        self.assertIn("LIVE CALL — the Primary User needs something", message)

    def test_the_answer_names_the_service_the_call_runs_on(self):
        # The service can change from one call to the next (LVC-80): COA named the one its
        # prompt held from the cycle's start (met by the Primary User 2026-12-29, LVC-84).
        self._connected()
        self.assertEqual(self.placed["voice_service"], "VersaVoice AI (Gemini Live 1)")
        self.assertTrue(self.placed["note"].endswith(
            " This call's voice runs on VersaVoice AI (Gemini Live 1)."))

    def test_a_call_moved_to_the_openai_key_names_that_service(self):
        vv = VersaVoice(app_voices=("openai",))
        rt = self._runtime(vv)
        with unittest.mock.patch.object(lc, "load_voice_card", return_value=CARD):
            result = rt.place("The backup report", _settings(), voice_route=lc.VERSAVOICE_ROUTE,
                              voice_services=SERVICES)
        self.assertEqual(result.get("status"), "connected", result)
        self.assertEqual(result["voice_service"], SERVICES["openai"])
        self.assertIsNone(vv.opening)      # GPT-Live opens the call by itself

    def test_no_service_is_named_when_none_was_given(self):
        vv = VersaVoice()
        rt = self._runtime(vv)
        with unittest.mock.patch.object(lc, "load_voice_card", return_value=CARD):
            result = rt.place("The backup report", _settings(), voice_route=lc.VERSAVOICE_ROUTE)
        self.assertNotIn("voice_service", result)
        self.assertEqual(result["note"], lc.CONNECTED_TOOL_RESULT)

    def test_the_voice_is_made_at_versavoice_ai_and_openai_is_not_asked(self):
        rt, vv = self._connected()
        self.assertEqual(vv.ops()[:5], ["open", "wait-offer", "voice-session", "commands", "log"])
        self.assertEqual(vv.of("open")[0][0], ["open", "--reason", "The backup report",
                                               "--voice-route", "versavoice"])
        args, stdin = vv.of("voice-session")[0]
        self.assertEqual(args, ["voice-session", "call_v", "--longest", "900"])
        self.assertIsInstance(rt.session.wire, lc.VersaVoiceWire)
        self.assertEqual(rt.session.session_id, "v1_abc")
        # Nothing of OpenAI: no key read, no session made there, no side socket.
        self.assertEqual((self.keys_read, self.posted, self.sidebands), ([], [], []))
        self.assertNotIn("answer", vv.ops())
        self.assertTrue(any("voice=versavoice" in line for line in self.logged))
        # The voice is VersaVoice AI's choice, paired with the agent's voice: the log names it.
        self.assertIn("LIVE CALL: VersaVoice AI's voice — gemini-live-1, voice Fola, thinking medium",
                      self.logged)

    def test_the_instruction_goes_on_standard_input_with_the_start_context(self):
        rt, vv = self._connected(context={"pu_profile": "born in Lyon", "last_call": "Tuesday: the move"})
        args, stdin = vv.of("voice-session")[0]
        self.assertFalse(any("voice of Nova" in a for a in args))
        sent = json.loads(stdin)
        instruction = sent["instruction"]
        self.assertIn("You are the voice of Nova.", instruction)
        self.assertIn("call the function ask_coa", instruction)
        self.assertIn(f'starts with "{lc.COA_MARK}" comes from the backend', instruction)
        # This voice has no line for the voice alone: the start context is in the instruction.
        self.assertIn("For you alone, for this call:\n- COA's brief for this call: Keep it short.",
                      instruction)
        self.assertIn("What you know about Jo: born in Lyon", instruction)
        self.assertIn("Your last call with Jo: Tuesday: the move", instruction)
        self.assertNotRegex(instruction, r"\{[A-Z_]+\}")
        self.assertEqual(vv.commands, [])

    def test_one_function_is_declared_and_it_lists_what_coa_covers(self):
        rt, vv = self._connected()
        functions = json.loads(vv.of("voice-session")[0][1])["functions"]
        self.assertEqual(len(functions), 1)
        ask = functions[0]
        self.assertEqual((ask["type"], ask["name"]), ("function", "ask_coa"))
        self.assertIn("tasks and schedules, and searching the web", ask["description"])
        self.assertEqual(ask["parameters"]["required"], ["request"])
        self.assertEqual(ask["parameters"]["properties"]["request"]["type"], "string")

    def test_the_thinking_level_is_the_setting(self):
        rt, vv = self._connected(settings=_settings(voice_thinking="low"))
        self.assertEqual(vv.of("voice-session")[0][0],
                         ["voice-session", "call_v", "--longest", "900", "--thinking", "low"])

    def test_a_long_call_is_held_inside_the_voice_services_limit(self):
        rt, vv = self._connected(settings=_settings(max_minutes=60))
        args = vv.of("voice-session")[0][0]
        self.assertEqual(args[args.index("--longest") + 1],
                         str(lc.VOICE_SESSION_LIMIT_SECONDS - lc.VOICE_SESSION_MARGIN_SECONDS))

    def test_versavoice_ai_refuses_the_voice(self):
        vv = VersaVoice()
        vv.session_answer = {"success": False, "code": "voice_busy",
                             "error": "Too many calls are running. Try again in a moment."}
        rt = self._runtime(vv)
        with unittest.mock.patch.object(lc, "load_voice_card", return_value=CARD):
            result = rt.place("x", _settings(), voice_route=lc.VERSAVOICE_ROUTE)
        self.assertEqual((result["success"], result["status"]), (False, "failed"))
        self.assertEqual(result["error"], "Too many calls are running. Try again in a moment.")
        self.assertIsNone(rt.session)
        self.assertEqual(vv.of("end")[0][0],
                         ["end", "call_v", "--status", "failed", "--close-reason", "voice_busy"])
        self.assertEqual((self.keys_read, self.posted), ([], []))

    def test_an_app_that_cannot_carry_this_voice_and_a_key(self):
        """A7: the call runs on the OpenAI key."""
        vv = VersaVoice(app_voices=["openai"])
        rt = self._runtime(vv)
        with unittest.mock.patch.object(lc, "load_voice_card", return_value=CARD):
            result = rt.place("x", _settings(), voice_route=lc.VERSAVOICE_ROUTE)
        self.assertEqual(result["status"], "connected")
        self.assertIsInstance(rt.session.wire, lc.OpenAIWire)
        self.assertNotIn("voice-session", vv.ops())
        self.assertEqual(len(self.posted), 1)
        self.assertNotIn("ask_coa", self.posted[0][1]["session"]["instructions"])
        self.assertIn("answer", vv.ops())

    def test_an_app_that_cannot_carry_this_voice_and_no_key(self):
        vv = VersaVoice(app_voices=[])
        rt = self._runtime(vv, key="")
        with unittest.mock.patch.object(lc, "load_voice_card", return_value=CARD):
            result = rt.place("x", _settings(), voice_route=lc.VERSAVOICE_ROUTE)
        self.assertEqual((result["success"], result["status"]), (False, "failed"))
        self.assertIn("needs an update", result["error"])
        self.assertEqual(vv.of("end")[0][0],
                         ["end", "call_v", "--status", "failed", "--close-reason", "app_cannot"])
        self.assertNotIn("voice-session", vv.ops())


class TestTheRouteWhenVersaVoiceAiRefuses(_Call):
    """The route table again, with VersaVoice AI's answer at the call itself (LVC-55)."""

    NOT_OFFERED = {"success": False, "code": "voice_not_offered",
                   "error": "VersaVoice AI's live calling is not offered to this account."}

    def test_not_offered_and_a_key_the_call_runs_on_openai(self):
        vv = VersaVoice()
        vv.open_answers = [dict(self.NOT_OFFERED)]
        rt = self._runtime(vv)
        with unittest.mock.patch.object(lc, "load_voice_card", return_value=CARD):
            result = rt.place("The backup report", _settings(), voice_route=lc.VERSAVOICE_ROUTE)
        self.assertEqual(result["status"], "connected", result)
        self.assertEqual([a for a, _ in vv.of("open")],
                         [["open", "--reason", "The backup report", "--voice-route", "versavoice"],
                          ["open", "--reason", "The backup report"]])
        self.assertIsInstance(rt.session.wire, lc.OpenAIWire)
        self.assertNotIn("voice-session", vv.ops())
        self.assertNotIn("ask_coa", self.posted[0][1]["session"]["instructions"])
        self.assertTrue(any("not offered to this account" in line for line in self.logged))
        self.assertEqual(rt.calls_placed, 1)

    def test_not_offered_and_no_key_no_call(self):
        vv = VersaVoice()
        vv.open_answers = [dict(self.NOT_OFFERED)]
        rt = self._runtime(vv, key="")
        with unittest.mock.patch.object(lc, "load_voice_card", return_value=CARD):
            result = rt.place("x", _settings(), voice_route=lc.VERSAVOICE_ROUTE)
        self.assertEqual((result["success"], result["status"]), (False, "failed"))
        self.assertIn("not offered to the Primary User's account", result["error"])
        self.assertIn("Send a chat message instead", result["error"])
        self.assertEqual(vv.ops(), ["open"])       # nobody was rung
        self.assertIsNone(rt.session)

    def test_another_refusal_is_not_moved_to_openai(self):
        vv = VersaVoice()
        vv.open_answers = [{"success": False, "code": "busy", "error": "A call is already in progress."}]
        rt = self._runtime(vv)
        with unittest.mock.patch.object(lc, "load_voice_card", return_value=CARD):
            result = rt.place("x", _settings(), voice_route=lc.VERSAVOICE_ROUTE)
        self.assertEqual((result["status"], result["error"]), ("failed", "A call is already in progress."))
        self.assertEqual(vv.ops(), ["open"])
        self.assertEqual(self.posted, [])

    def test_a_balance_too_low_places_no_call_and_is_not_moved_to_openai(self):
        """D54, LVC-58: nobody is rung, COA gets VersaVoice AI's sentence, and the call does
        not move to the OpenAI key by itself."""
        said = ("The VersaVoice AI balance is too low for a live call: one minute takes 11.02 "
                "Neural Credits and the balance holds 4.10. No call was placed. Send your Primary "
                "User a chat message instead; they can top up in the VersaVoice app.")
        vv = VersaVoice()
        vv.open_answers = [{"success": False, "code": "vv_refused", "error": said}]
        rt = self._runtime(vv)          # an OpenAI key is there
        with unittest.mock.patch.object(lc, "load_voice_card", return_value=CARD):
            result = rt.place("x", _settings(), voice_route=lc.VERSAVOICE_ROUTE)
        self.assertEqual((result["success"], result["status"], result["error"]), (False, "failed", said))
        self.assertEqual(vv.ops(), ["open"])
        self.assertEqual(self.posted, [])
        self.assertIsNone(rt.session)

    def test_a_refusal_on_the_openai_route_is_not_asked_twice(self):
        vv = VersaVoice()
        vv.open_answers = [dict(self.NOT_OFFERED)]
        rt = self._runtime(vv)
        with unittest.mock.patch.object(lc, "load_voice_card", return_value=CARD):
            result = rt.place("x", _settings())
        self.assertEqual(result["status"], "failed")
        self.assertEqual(vv.ops(), ["open"])

    def test_a_call_to_a_connection_with_no_key_is_refused_before_anyone_is_rung(self):
        """A5: a call to a connection runs on the OpenAI key only."""
        for route in (lc.VERSAVOICE_ROUTE, lc.OPENAI_ROUTE):
            vv = VersaVoice()
            rt = self._runtime(vv, key="")
            with unittest.mock.patch.object(lc, "load_voice_card", return_value=CARD):
                result = rt.place("x", _settings(), recipient_id="uid_9", voice_route=route)
            self.assertEqual((result["success"], result["status"]), (False, "refused"))
            self.assertIn("runs on the Primary User's own OpenAI key", result["error"])
            self.assertEqual(vv.calls, [])
            self.assertEqual(rt.calls_placed, 0)

    def test_a_call_to_a_connection_with_a_key_runs_on_openai_whatever_is_chosen(self):
        vv = VersaVoice()
        rt = self._runtime(vv)
        with unittest.mock.patch.object(lc, "load_voice_card", return_value=CARD):
            result = rt.place("x", _settings(), recipient_id="uid_9", voice_route=lc.VERSAVOICE_ROUTE)
        self.assertEqual(result["status"], "connected", result)
        self.assertEqual(vv.of("open")[0][0], ["open", "--reason", "x", "--recipient", "uid_9"])
        self.assertIsInstance(rt.session.wire, lc.OpenAIWire)


class TestTheOpenAiRouteStaysAsItIs(_Call):
    def test_a_call_that_names_no_route_runs_on_openai(self):
        vv = VersaVoice()
        rt = self._runtime(vv)
        with unittest.mock.patch.object(lc, "load_voice_card", return_value=CARD):
            result = rt.place("The backup report", _settings())
        self.assertEqual(result["status"], "connected")
        self.assertEqual(vv.of("open")[0][0], ["open", "--reason", "The backup report"])
        self.assertEqual(vv.ops(), ["open", "wait-offer", "answer", "log"])
        self.assertIsInstance(rt.session.wire, lc.OpenAIWire)
        self.assertEqual(self.posted[0][2]["Authorization"], "Bearer sk-test")
        self.assertNotIn("ask_coa", self.posted[0][1]["session"]["instructions"])

    def test_a_call_to_a_connection_runs_on_openai_whatever_is_asked(self):
        """A5."""
        vv = VersaVoice()
        rt = self._runtime(vv)
        result = rt.place("The invoice", _settings(), recipient_id="uid_ana",
                          voice_route=lc.VERSAVOICE_ROUTE)
        self.assertEqual(result["status"], "connected")
        self.assertEqual(vv.of("open")[0][0], ["open", "--reason", "The invoice",
                                               "--recipient", "uid_ana"])
        self.assertNotIn("voice-session", vv.ops())
        self.assertEqual(len(self.posted), 1)

    def test_the_card_for_openai_has_no_word_of_the_function(self):
        shipped = lc.voice_instructions("Nova", "Jo", "x")
        self.assertNotIn("ask_coa", shipped)
        self.assertNotIn(lc.COA_MARK, shipped)
        self.assertNotRegex(shipped, r"\{[A-Z_]+\}")
        on_versavoice = lc.voice_instructions("Nova", "Jo", "x", route=lc.VERSAVOICE_ROUTE)
        # The two cards differ in how a call ends and in how a request is handed over, and
        # in nothing else.
        self.assertEqual(on_versavoice.replace(f"\n\n{lc.VERSAVOICE_DELEGATING}", "")
                         .replace(lc.VERSAVOICE_CARD_ENDING, lc.CARD_ENDING), shipped)
        self.assertNotRegex(on_versavoice, r"\{[A-Z_]+\}")

    def test_the_card_for_openai_ends_a_call_as_it_always_did(self):
        # Written out here, not taken from the code: not one letter of it changes (LVC-112).
        shipped = lc.voice_instructions("Nova", "Jo", "x")
        self.assertIn(
            "\nEnding the call: when the reason for the call is handled and they have nothing "
            'else, or they say goodbye, say a short goodbye and then delegate "end the call" to '
            "the backend. Only the backend can hang up; never say you will hang up without "
            "delegating it.\n\nApprovals cannot be given by voice.", shipped)
        self.assertEqual(shipped.count("Ending the call:"), 1)

    def test_on_versavoice_the_function_comes_before_the_goodbye(self):
        # The voice said a call was ending and handed nothing over, said goodbye twice, and
        # asked "anything else?" after a goodbye (met by the Primary User 2026-12-31, LVC-112).
        card = lc.voice_instructions("Nova", "Jo", "x", route=lc.VERSAVOICE_ROUTE)
        self.assertEqual(card.count("Ending the call:"), 1)
        self.assertNotIn("say a short goodbye and then delegate", card)
        self.assertNotIn("when the reason for the call is handled and they have nothing else",
                         card)
        self.assertIn('you call ask_coa with the request "end the call"', card)
        self.assertIn("Call it first: no goodbye before it, and say nothing while it works.",
                      card)
        self.assertIn("You do not decide that a call is over.", card)
        self.assertIn("Never say that the call is ending", card)
        # The paragraph on the function follows it, as before.
        self.assertIn(f"{lc.VERSAVOICE_CARD_ENDING}\n\n{lc.VERSAVOICE_DELEGATING}", card)

    def test_the_closing_notes_stop_the_voice_after_its_goodbye(self):
        self.assertTrue(lc.VERSAVOICE_ENDING_NOW.startswith(lc.ENDING_NOTE))
        self.assertIn("do not ask whether there is anything else", lc.VERSAVOICE_ENDING_NOW)
        self.assertIn("These are COA's closing words", lc.VERSAVOICE_ENDING_AFTER_WORDS)
        self.assertIn("Do not check whether this answers what they needed",
                      lc.VERSAVOICE_ENDING_AFTER_WORDS)

    def test_a_request_message_with_no_wording_is_todays(self):
        segments = [{"speaker": "pu", "text": "Check task 12.", "start_ms": None, "end_ms": None}]
        plain = lc.delegation_message(["d1"], segments, "x")
        self.assertEqual(lc.delegation_message(["d1"], segments, "x", requests=["", ""]), plain)
        self.assertNotIn("handed it over in these words", plain)


class TestACallThatCannotStartOnTheOpenAiKey(_Call):
    """D59 (LVC-74): on a machine whose calls run on the OpenAI key, a call with the Primary
    User that cannot start there gets its voice from VersaVoice AI."""

    OPENAI_SAID = "Incorrect API key provided: sk-abc. You can find your key at platform."

    def _place(self, *, key="sk-test", vv=None, recipient=""):
        vv = vv or VersaVoice()
        if "switched" not in vv.session_answer:
            vv.session_answer = {**vv.session_answer, "switched": True, "told": True}
        rt = self._runtime(vv, key=key)
        with unittest.mock.patch.object(lc, "load_voice_card", return_value=CARD):
            result = rt.place("The backup report", _settings(), voice_route=lc.OPENAI_ROUTE,
                              voice_services=SERVICES, recipient_id=recipient)
        return rt, vv, result

    def _everything_handed_on(self, vv, result):
        """All that left the harness: the bridge's arguments and inputs, and COA's answer."""
        return json.dumps([vv.calls, result])

    def test_no_key_the_same_call_gets_its_voice_from_versavoice_ai(self):
        rt, vv, result = self._place(key="")
        self.assertEqual(result["status"], "connected", result)
        self.assertEqual(vv.ops(), ["open", "wait-offer", "voice-session", "commands", "log"])
        self.assertEqual(vv.of("open")[0][0], ["open", "--reason", "The backup report"])
        args, payload = vv.of("voice-session")[0]
        self.assertEqual(args[args.index("--moved-for") + 1], "no_key")
        # The voice gets VersaVoice AI's card, with the function that hands a request to COA.
        self.assertEqual([f["name"] for f in json.loads(payload)["functions"]], ["ask_coa"])
        self.assertIn(lc.VERSAVOICE_DELEGATING, json.loads(payload)["instruction"])
        self.assertIsInstance(rt.session.wire, lc.VersaVoiceWire)
        self.assertEqual(self.posted, [])
        self.assertEqual(result["voice_service"], SERVICES["versavoice"])
        self.assertTrue(result["note"].endswith(
            f"This call's voice runs on {SERVICES['versavoice']}. It could not start on the Primary "
            "User's own OpenAI key (no OpenAI key is set), so it runs on VersaVoice AI's live calling. "
            "Calls are now set to run on VersaVoice AI, and the Primary User has been told in chat."))
        self.assertTrue(any("could not start on the OpenAI key (no_key)" in line for line in self.logged))

    def test_openai_refuses_the_session_each_answer_has_its_code(self):
        for answer, code in (((401, self.OPENAI_SAID), "key_refused"),
                             ((403, "forbidden"), "key_refused"),
                             ((429, "insufficient_quota"), "over_limit"),
                             ((402, "billing"), "over_limit"),
                             ((500, "server error"), "no_answer"),
                             ((408, "timeout"), "no_answer"),
                             ((400, "bad request"), "refused"),
                             ((201, "not json"), "refused"),
                             (TimeoutError("timed out"), "no_answer"),
                             (OSError("no route to host"), "no_answer")):
            self.openai_answer = answer
            rt, vv, result = self._place()
            self.assertEqual(result["status"], "connected", (answer, result))
            args = vv.of("voice-session")[0][0]
            self.assertEqual(args[args.index("--moved-for") + 1], code, answer)
            self.assertIsInstance(rt.session.wire, lc.VersaVoiceWire)
            self.assertNotIn("answer", vv.ops())       # OpenAI gave no answer to relay
            self._hang_up(rt)

    def test_openais_own_text_goes_to_the_cycle_log_and_nowhere_else(self):
        self.openai_answer = (401, self.OPENAI_SAID)
        rt, vv, result = self._place()
        self.assertEqual(result["status"], "connected")
        self.assertIn("(OpenAI did not accept the key)", result["note"])
        self.assertNotIn("Incorrect API key", self._everything_handed_on(vv, result))
        self.assertTrue(any("Incorrect API key provided" in line for line in self.logged))

    def test_the_message_could_not_be_sent_coa_is_asked_to_tell_them(self):
        vv = VersaVoice()
        vv.session_answer = {**vv.session_answer, "switched": True, "told": False}
        rt, vv, result = self._place(key="", vv=vv)
        self.assertTrue(result["note"].endswith(
            "Calls are now set to run on VersaVoice AI; the message to the Primary User could not "
            "be sent, so tell them in your chat summary."))

    def test_the_setting_was_not_the_openai_key_nothing_is_said_of_a_switch(self):
        vv = VersaVoice()
        vv.session_answer = {**vv.session_answer, "switched": False, "told": False}
        rt, vv, result = self._place(key="", vv=vv)
        self.assertTrue(result["note"].endswith("so it runs on VersaVoice AI's live calling."))

    def test_versavoice_ai_cannot_carry_it_either_the_call_fails_with_both_reasons(self):
        for answer, close in (((401, self.OPENAI_SAID), "session_create"), (None, "no_openai_key")):
            self.openai_answer = answer
            vv = VersaVoice()
            vv.session_answer = {"success": False, "code": "insufficient_balance",
                                 "error": "The VersaVoice AI balance is too low for a live call."}
            rt, vv, result = self._place(key="sk-test" if answer else "", vv=vv)
            self.assertEqual((result["success"], result["status"]), (False, "failed"))
            reason = "OpenAI did not accept the key" if answer else "no OpenAI key is set"
            self.assertEqual(result["error"],
                             f"The call could not start on the Primary User's own OpenAI key ({reason}), "
                             "and VersaVoice AI's live calling could not carry it either: The VersaVoice "
                             "AI balance is too low for a live call. Send a chat message instead.")
            self.assertEqual(vv.of("end")[0][0],
                             ["end", "call_v", "--status", "failed", "--close-reason", close])
            self.assertNotIn("moved", vv.ops())
            self.assertIsNone(rt.session)
            self.assertNotIn("Incorrect API key", self._everything_handed_on(vv, result))

    def test_the_side_connection_fails_the_call_ends_and_the_next_runs_on_versavoice_ai(self):
        for error, code in ((OSError("connection reset"), "no_answer"),
                            (TimeoutError("timed out"), "no_answer"),
                            (RuntimeError("server rejected WebSocket connection: HTTP 401"), "refused")):
            self.sideband_error = error
            rt, vv, result = self._place()
            self.assertEqual((result["success"], result["status"]), (False, "failed"))
            self.assertEqual(vv.ops(), ["open", "wait-offer", "answer", "end", "moved"])
            self.assertEqual(vv.of("end")[0][0],
                             ["end", "call_v", "--status", "failed", "--close-reason", "sideband"])
            self.assertEqual(vv.of("moved")[0][0], ["moved", "call_v", "--moved-for", code])
            self.assertTrue(result["error"].endswith(
                "Calls are now set to run on VersaVoice AI's live calling, and the Primary User has "
                "been told in chat. Call again to use it."))
            self.assertNotIn("voice-session", vv.ops())

    def test_the_side_connection_fails_and_nothing_was_switched(self):
        self.sideband_error = OSError("connection reset")
        vv = VersaVoice()
        vv.moved_answer = {"success": True, "switched": False, "told": False}
        rt, vv, result = self._place(vv=vv)
        self.assertEqual(result["error"], "sideband attach failed: connection reset")

    # What switches nothing.
    def test_a_call_to_a_connection_fails_as_it_did(self):
        """A5: a connection's call runs on the OpenAI key only."""
        self.openai_answer = (401, self.OPENAI_SAID)
        rt, vv, result = self._place(recipient="uid_ana")
        self.assertEqual((result["success"], result["status"]), (False, "failed"))
        self.assertIn("GPT-Live session create failed (401)", result["error"])
        self.assertEqual(vv.of("end")[0][0][-1], "session_create")
        self.assertNotIn("voice-session", vv.ops())
        self.assertNotIn("moved", vv.ops())
        self.sideband_error = OSError("connection reset")
        self.openai_answer = None
        rt, vv, result = self._place(recipient="uid_ana")
        self.assertEqual(result["error"], "sideband attach failed: connection reset")
        self.assertNotIn("moved", vv.ops())

    def test_an_app_that_cannot_carry_versavoice_ais_voice_is_not_moved(self):
        for answer, error, close in (((429, "insufficient_quota"), "GPT-Live session create failed (429)",
                                      "session_create"),
                                     (None, "OpenAI API key unavailable", "no_openai_key")):
            self.openai_answer = answer
            vv = VersaVoice(app_voices=("openai",))
            rt, vv, result = self._place(key="sk-test" if answer else "", vv=vv)
            self.assertEqual((result["success"], result["status"]), (False, "failed"))
            self.assertIn(error, result["error"])
            self.assertEqual(vv.of("end")[0][0][-1], close)
            self.assertNotIn("voice-session", vv.ops())
            self.assertNotIn("moved", vv.ops())

    def test_versavoice_ais_own_relay_failing_is_no_failure_of_openai(self):
        vv = VersaVoice()
        real = vv.__call__

        def bridge(args, stdin=None, timeout=0):
            if args[0] == "answer":
                vv.calls.append((list(args), stdin))
                return {"success": False, "error": "VersaVoice call service unreachable"}
            return real(args, stdin, timeout)

        rt = self._runtime(vv)
        rt._bridge = bridge
        with unittest.mock.patch.object(lc, "load_voice_card", return_value=CARD):
            result = rt.place("The backup report", _settings(), voice_route=lc.OPENAI_ROUTE)
        self.assertEqual((result["status"], result["error"]),
                         ("failed", "VersaVoice call service unreachable"))
        self.assertNotIn("voice-session", vv.ops())
        self.assertNotIn("moved", vv.ops())

    def test_a_call_that_starts_on_openai_is_left_alone(self):
        rt, vv, result = self._place()
        self.assertEqual(result["status"], "connected")
        self.assertIsInstance(rt.session.wire, lc.OpenAIWire)
        self.assertEqual(vv.ops(), ["open", "wait-offer", "answer", "log"])
        self.assertTrue(result["note"].endswith(f"This call's voice runs on {SERVICES['openai']}."))


class TestARequestAndItsAnswer(_Call):
    def test_the_voice_hands_a_request_over_in_its_own_words(self):
        rt, vv = self._connected()
        message = self._request(rt, vv)
        self.assertIn("LIVE CALL — the Primary User needs something (delegation fc-1)", message)
        self.assertIn(f"PU: {ASK}", message)
        self.assertIn("You (voice): Let me check.", message)
        self.assertIn(f'The voice handed it over in these words: "{ASK}"', message)
        self.assertEqual(rt.delegations["fc-1"].request, ASK)

    def test_the_answer_is_the_functions_result(self):
        rt, vv = self._connected()
        self._request(rt, vv)
        self._then_asks(vv, lambda: bool(vv.results()), "fc-2")
        nxt = rt.next_injection("It finished at 02:14 without errors.")
        self.assertEqual(vv.requests[0], [{
            "kind": "function_result", "callId": "fc-1", "name": "ask_coa", "isError": False,
            "result": {"answer": "It finished at 02:14 without errors."},
        }])
        self.assertIn("delegation fc-2", nxt)
        rec = rt.delegations["fc-1"].as_dict()
        self.assertEqual((rec["spoken"], rec["result_text"], rec["request"]),
                         (True, "It finished at 02:14 without errors.", ASK))

    def test_what_coa_did_its_note_and_its_guidance_are_fields_of_the_same_result(self):
        rt, vv = self._connected()
        self._request(rt, vv)
        rt.note_tool_calls(["agictl_task"], calls=[("agictl_task", {"command": "list"})])
        self._then_asks(vv, lambda: bool(vv.results()))
        rt.next_injection("It finished at 02:14.\nNOTE: the disk is at 81 percent\n"
                          "STEER: ask whether Friday works for the restore test")
        self.assertEqual(len(vv.requests), 1)
        result = vv.results()[0]["result"]
        self.assertEqual(result["answer"], "It finished at 02:14.")
        self.assertEqual(result["keep_in_mind"], [
            "What COA (the backend) did for this request: looked at the tasks. "
            "Its answer says what came of it.",
            "the disk is at 81 percent"])
        self.assertEqual(result["guidance"], "ask whether Friday works for the restore test")
        self.assertEqual(vv.says(), [])

    def test_two_calls_for_one_request_each_get_a_result_and_one_turn(self):
        rt, vv = self._connected()
        vv.said("person", ASK)
        vv.phone({"kind": "function_call", "callId": "fc-1", "name": "ask_coa",
                  "arguments": {"request": ASK}},
                 {"kind": "function_call", "callId": "fc-2", "name": "ask_coa",
                  "arguments": {"request": "The backup of last night: did it finish?"}})
        self.assertTrue(_wait_for(lambda: len(rt_session_ids(rt)) == 2))
        message = rt.next_injection("")
        self.assertIn("delegation fc-1, fc-2", message)
        self._then_asks(vv, lambda: bool(vv.results()))
        rt.next_injection("It finished at 02:14.")
        self.assertEqual([(r["callId"], r["result"]) for r in vv.results()], [
            ("fc-1", {"answer": "It finished at 02:14."}),
            ("fc-2", {"keep_in_mind": [lc.ANSWERED_ELSEWHERE]}),
        ])
        self.assertEqual(len(vv.requests), 1)

    def test_the_same_request_again_is_answered_without_a_second_turn(self):
        rt, vv = self._connected()
        self._request(rt, vv)
        # The voice calls again for the same words, three seconds on; then a new request.
        threading.Timer(0.05, vv.asks, args=("fc-2",)).start()

        def later():
            _wait_for(lambda: len(vv.results()) == 2)
            vv.said("person", "And the one before?")
            vv.asks("fc-3", "And the one before?")

        threading.Thread(target=later, daemon=True).start()
        nxt = rt.next_injection("It finished at 02:14.")
        self.assertEqual([r["callId"] for r in vv.results()], ["fc-1", "fc-2"])
        self.assertEqual(vv.results()[1]["result"], {
            "keep_in_mind": ["Same request as before — already answered: It finished at 02:14."]})
        self.assertTrue(rt.delegations["fc-2"].duplicate)
        self.assertIn("delegation fc-3", nxt)

    def test_an_answer_overtaken_by_new_words_is_marked(self):
        rt, vv = self._connected()
        self._request(rt, vv)
        vv.said("person", "No wait, I meant the one on Sunday.")
        vv.asks("fc-2", "The backup on Sunday: did it finish?")
        self.assertTrue(_wait_for(lambda: rt.session.has_pending_events()))
        nxt = rt.next_injection("Last night's finished at 02:14.")
        self.assertEqual(vv.results()[0], {
            "kind": "function_result", "callId": "fc-1", "name": "ask_coa", "isError": False,
            "result": {"answer": "Last night's finished at 02:14.", "only_if_it_still_fits": True},
        })
        self.assertEqual(vv.says(), [])
        self.assertIn("delegation fc-2", nxt)
        self.assertIn("it was NOT spoken as your reply", nxt)
        self.assertTrue(rt.delegations["fc-1"].superseded)

    def test_an_answer_that_does_not_reach_versavoice_ai_was_not_heard(self):
        rt, vv = self._connected()
        self._request(rt, vv)
        refused = {"success": False, "code": "invalid_state", "error": "The call is not running."}
        vv.commands_answers = [refused]
        vv.hangs_up = False
        threading.Timer(0.05, vv.phone, args=({"kind": "state", "state": "closed",
                                               "detail": "hangup"},)).start()
        ended = rt.next_injection("It finished at 02:14.")
        self.assertEqual(vv.results(), [])
        self.assertFalse(rt.delegations["fc-1"].spoken)
        self.assertIn("they did not hear it: It finished at 02:14.", ended)
        self.assertIn("send function_result: invalid_state", rt.session.errors)


def rt_session_ids(rt):
    with rt.session.wire._lock:
        return list(rt.session.wire._open)


class TestWhatCoaSaysUnprompted(_Call):
    def _follow_up(self, rt, vv, reply, after_say):
        self._request(rt, vv)
        task = rt.next_injection("One moment, I'll look.\nFOLLOW UP: read the backup log")
        self.assertIn("follow-up you promised", task)
        vv.after_say = after_say
        self._then_asks(vv, lambda: bool(vv.says()), "fc-9", "Thanks, that is all.")
        return rt.next_injection(reply)

    def test_a_follow_up_report_is_a_text_turn_marked_as_the_backends(self):
        rt, vv = self._connected()
        voice = [{"kind": "words", "who": "voice", "text": "The log shows no errors, Jo."}]
        nxt = self._follow_up(rt, vv, "The log shows no errors.", [voice])
        self.assertEqual(vv.kinds(), ["function_result", "say"])
        said = vv.says()[0]
        self.assertTrue(said.startswith(f"{lc.COA_MARK} COA (the backend) has the result Jo is "
                                        "waiting for. Tell Jo now, in your own words: "
                                        "The log shows no errors."))
        self.assertIn("Delivery check", nxt)
        self.assertIn("the voice spoke after it was sent and was not interrupted", nxt)
        self.assertIn('The voice said: "The log shows no errors, Jo."', nxt)

    def test_a_report_and_its_guidance_go_as_one_text_turn(self):
        rt, vv = self._connected()
        voice = [{"kind": "words", "who": "voice", "text": "No errors."}]
        self._follow_up(rt, vv, "The log shows no errors.\nSTEER: ask whether to run it again",
                        [voice])
        self.assertEqual(len(vv.says()), 1)
        self.assertIn("The log shows no errors.", vv.says()[0])
        self.assertTrue(vv.says()[0].endswith(
            "Guidance from COA (the backend): ask whether to run it again"))

    def test_a_report_they_spoke_over_is_told_as_cut_off(self):
        rt, vv = self._connected()
        cut = [{"kind": "words", "who": "voice", "text": "The log", "more": True},
               {"kind": "interrupted"},
               {"kind": "words", "who": "person", "text": "Hold on."}]
        nxt = self._follow_up(rt, vv, "The log shows no errors.", [cut])
        self.assertIn("the voice started, and they spoke over it", nxt)

    def test_the_time_left_is_told_in_text_turns(self):
        rt, vv = self._connected()
        session = rt.session
        self.clock.now = session.deadline - lc.TIME_LEFT_NOTICE_SECONDS
        session.enforce_duration()
        self.clock.now = session.deadline - lc.WRAP_UP_LEAD_SECONDS
        session.enforce_duration()
        self.assertEqual(vv.kinds(), ["say", "say"])
        self.assertTrue(vv.says()[0].startswith(f"{lc.COA_MARK} About five minutes are left"))
        self.assertTrue(vv.says()[1].startswith(f"{lc.COA_MARK} About a minute is left"))

    # LVC-58: a call VersaVoice AI made shorter because the balance pays for no more.
    def _shortened(self, seconds=400):
        vv = VersaVoice()
        vv.session_answer = {**vv.session_answer, "longest_seconds": seconds, "longest_by": "balance"}
        return self._connected(vv)

    def test_a_call_the_balance_shortens_closes_at_that_length(self):
        rt, vv = self._shortened(400)
        session = rt.session
        self.assertTrue(session.balance_ends)
        self.assertEqual(session.deadline - session.started_at, 400)
        self.assertTrue(any("the VersaVoice AI balance pays for 400s" in line for line in self.logged))
        self.clock.now = session.deadline - lc.TIME_LEFT_NOTICE_SECONDS
        session.enforce_duration()
        self.clock.now = session.deadline - lc.WRAP_UP_LEAD_SECONDS
        session.enforce_duration()
        five, wrap = vv.says()
        self.assertIn("their VersaVoice AI balance pays for no more", five)
        self.assertIn("the balance leaves about five minutes", five)
        self.assertIn("the call ends because the balance has run out", wrap)
        self.assertIn("they can top up in the VersaVoice app", wrap)
        self.clock.now = session.deadline
        session.enforce_duration()
        self.assertEqual(vv.commands[-1], {"kind": "end", "reason": "balance_ended"})
        self.assertTrue(_wait_for(session.closed.is_set))
        ended = rt.next_injection("")
        self.assertIn("LIVE CALL ENDED (balance_ended", ended)
        self.assertIn("The call closed because their VersaVoice AI balance paid for no more. "
                      "Say so in your chat summary: they can top up in the VersaVoice app.", ended)
        self.assertEqual(vv.of("end")[0][0][:6],
                         ["end", "call_v", "--status", "ended", "--close-reason", "balance_ended"])

    def test_a_short_call_the_balance_pays_for_gets_the_wrap_up_only(self):
        rt, vv = self._shortened(90)
        session = rt.session
        self.clock.now = session.started_at + 30
        session.enforce_duration()
        self.assertEqual(len(vv.says()), 1)
        self.assertIn("the call ends because the balance has run out", vv.says()[0])

    def test_a_call_as_long_as_asked_is_told_as_before(self):
        for answer in ({"longest_seconds": 900, "longest_by": "asked"},
                       {"longest_seconds": 400},                           # no reason: not the balance
                       {"longest_seconds": 5000, "longest_by": "balance"},  # never longer than the setting
                       {"longest_seconds": "272", "longest_by": "balance"},
                       {"longest_seconds": 0, "longest_by": "balance"}):
            vv = VersaVoice()
            vv.session_answer = {**vv.session_answer, **answer}
            rt, vv = self._connected(vv)
            session = rt.session
            self.assertFalse(session.balance_ends, answer)
            self.assertEqual(session.deadline - session.started_at, lc.call_seconds(15), answer)
            self.clock.now = session.deadline - lc.WRAP_UP_LEAD_SECONDS
            session.enforce_duration()
            self.assertTrue(vv.says()[-1].startswith(f"{lc.COA_MARK} About a minute is left on this call. "),
                            answer)
            self.clock.now = session.deadline
            session.enforce_duration()
            self.assertEqual(vv.commands[-1], {"kind": "end", "reason": "close_requested"}, answer)
            _wait_for(session.closed.is_set)

    def test_spoken_progress_is_a_text_turn_when_the_owner_wants_it(self):
        rt, vv = self._connected(settings=_settings(narrate_progress=True))
        self._request(rt, vv)
        self.clock.now += lc.NARRATE_MIN_DELAY_SECONDS
        rt.note_tool_calls(["agictl_search"], remark="Let me look that up.")
        self.assertEqual(len(vv.says()), 1)
        self.assertTrue(vv.says()[0].startswith(lc.COA_MARK))
        self.assertIn("Let me look that up.", vv.says()[0])
        self.assertEqual(vv.results(), [])

    def test_quiet_progress_lines_are_dropped(self):
        rt, vv = self._connected()
        self._request(rt, vv)
        rt.note_tool_calls(["agictl_search"], remark="Let me look that up.")
        rt.note_tool_calls(["agictl_task"])
        self.assertEqual(vv.commands, [])
        # They are not kept for the result either.
        self._then_asks(vv, lambda: bool(vv.results()))
        rt.next_injection("Found it.")
        result = vv.results()[0]["result"]
        self.assertEqual(result["answer"], "Found it.")
        # What COA did is told with the answer; the lines said on the way are not.
        self.assertEqual(result["keep_in_mind"], [
            "What COA (the backend) did for this request: searched the web; looked at the tasks. "
            "Its answer says what came of it."])


class TestTheQuietCheck(_Call):
    def test_words_the_voice_kept_and_then_a_quiet_line(self):
        rt, vv = self._connected()

        def spoken_while_the_harness_waits():
            time.sleep(0.05)
            vv.said("person", "That is all for today, bye.")
            vv.said("voice", "Goodbye Jo!")
            _wait_for(lambda: rt.session.transcript.count() == 2)
            self.clock.now += lc.QUIET_CHECK_SECONDS + 0.1

        threading.Thread(target=spoken_while_the_harness_waits, daemon=True).start()
        message = rt.next_injection("")
        self.assertIn("LIVE CALL — quiet check", message)
        self.assertIn("PU: That is all for today, bye.", message)
        self.assertIn("You (voice): Goodbye Jo!", message)


class TestEndingTheCall(_Call):
    def test_a_call_closed_with_no_words_tells_the_voice_to_say_goodbye(self):
        # COA closed a call on a request that was not a goodbye: the voice was told nothing
        # it acts on, said it was "getting that set up", and the line dropped (met by the
        # Primary User 2026-12-29, LVC-83).
        rt, vv = self._connected()
        self._request(rt, vv, words="Drop the call and call me back.",
                      request="Drop the call and call them back.")

        def voice_says_goodbye():
            _wait_for(lambda: bool(vv.results()))
            vv.said("voice", "I am dropping the call now. Talk soon, Jo.")

        threading.Thread(target=voice_says_goodbye, daemon=True).start()
        asked = self.clock.now
        ended = rt.next_injection("END CALL")
        self.assertEqual(vv.kinds(), ["function_result", "end"])
        self.assertEqual(vv.results()[0]["result"], {"guidance": lc.VERSAVOICE_ENDING_NOW})
        self.assertIn("Say one short goodbye, unless you have just said one",
                      lc.VERSAVOICE_ENDING_NOW)
        self.assertIn("You: I am dropping the call now. Talk soon, Jo.", ended)
        # The goodbye was waited for: the hang-up did not come while it was being said.
        self.assertGreaterEqual(self.clock.now - asked, lc.HANGUP_QUIET_SECONDS)

    def test_coas_own_guidance_joins_the_word_that_the_call_closes(self):
        rt, vv = self._connected()
        self._request(rt, vv, words="That is all, bye.", request="end the call")
        rt.next_injection("Goodbye Jo!\nSTEER: wish them a good trip\nEND CALL")
        self.assertEqual(vv.results()[0]["result"], {
            "answer": "Goodbye Jo!",
            "guidance": f"{lc.VERSAVOICE_ENDING_AFTER_WORDS} wish them a good trip"})

    def _quiet_check(self, rt, vv, person, voice):
        """They speak, the voice answers by itself, and the line goes quiet: COA's message."""
        def spoken_while_the_harness_waits():
            time.sleep(0.05)
            vv.said("person", person)
            vv.said("voice", voice)
            _wait_for(lambda: rt.session.transcript.count() == 2)
            self.clock.now += lc.QUIET_CHECK_SECONDS + 0.1

        threading.Thread(target=spoken_while_the_harness_waits, daemon=True).start()
        message = rt.next_injection("")
        self.assertIn("LIVE CALL — quiet check", message)
        return message

    def test_closing_words_after_a_quiet_check_carry_that_the_call_closes(self):
        # No request is open: the words go as a text turn. The voice said them, then asked
        # "anything else?" as the line dropped (met by the Primary User 2026-12-29, LVC-83).
        rt, vv = self._connected()
        self._quiet_check(rt, vv, "Yes, it works. Thank you.", "Glad to hear it.")
        vv.after_say = [[{"kind": "words", "who": "voice", "text": "The test is done. Goodbye Jo!"}]]
        rt.next_injection("The test is done, so I will end the call now.\nEND CALL")
        self.assertEqual(vv.kinds(), ["say", "end"])
        said = vv.says()[0]
        self.assertTrue(said.startswith(f"{lc.COA_MARK} "))
        self.assertIn("Tell Jo now, in your own words: The test is done, so I will end the "
                      "call now.", said)
        self.assertTrue(said.endswith(
            f"Guidance from COA (the backend): {lc.VERSAVOICE_ENDING_AFTER_WORDS}"))

    def test_a_goodbye_the_voice_said_by_itself_is_followed_by_the_hang_up_alone(self):
        rt, vv = self._connected()
        self._quiet_check(rt, vv, "That is all for today, bye.", "Goodbye Jo!")
        rt.next_injection("END CALL")
        self.assertEqual(vv.commands, [{"kind": "end", "reason": "agent_hangup"}])

    def test_coa_ends_the_call_with_a_command_to_the_phone(self):
        rt, vv = self._connected()
        self._request(rt, vv, words="That is all, bye.", request="end the call")
        vv.at += 5_000

        def voice_says_goodbye():
            _wait_for(lambda: bool(vv.results()))
            vv.said("voice", "Goodbye Jo!")

        threading.Thread(target=voice_says_goodbye, daemon=True).start()
        ended = rt.next_injection("Goodbye Jo!\nEND CALL")
        self.assertEqual(vv.kinds(), ["function_result", "end"])
        # The voice is told that the call closes after its words (LVC-83).
        self.assertEqual(vv.results()[0]["result"], {
            "answer": "Goodbye Jo!", "guidance": lc.VERSAVOICE_ENDING_AFTER_WORDS})
        self.assertEqual(vv.commands[-1], {"kind": "end", "reason": "agent_hangup"})
        self.assertIn("LIVE CALL ENDED (agent_hangup, 1.1 min, spoken in English, "
                      "voice on VersaVoice AI (Gemini Live 1)).", ended)
        self.assertEqual(rt.session.voice_seconds, 66)
        end_args = vv.of("end")[0][0]
        self.assertEqual(end_args, ["end", "call_v", "--status", "ended",
                                    "--close-reason", "agent_hangup", "--voice-seconds", "66"])
        self.assertTrue(any("the voice service's totals" in line and "17830" in line
                            for line in self.logged))

    def test_the_person_hangs_up(self):
        rt, vv = self._connected()
        vv.said("person", "Bye.")
        vv.at += 30_000
        vv.phone({"kind": "state", "state": "closed", "detail": "hangup"})
        ended = rt.next_injection("")
        self.assertIn("LIVE CALL ENDED (phone_ended, 0.5 min", ended)
        self.assertNotIn("end", vv.kinds())

    def test_the_voice_service_ends_the_session(self):
        rt, vv = self._connected()
        vv.phone({"kind": "state", "state": "closed", "detail": "voice"})
        self.assertIn("LIVE CALL ENDED (voice_ended", rt.next_injection(""))

    def test_a_phone_that_passes_nothing_on_for_thirty_seconds_is_gone(self):
        rt, vv = self._connected()
        vv.hangs_up = False
        self.assertTrue(_wait_for(lambda: rt.session.wire._connected_ms is not None))
        self.clock.now += lc.PHONE_SILENT_SECONDS - 1
        time.sleep(0.1)
        self.assertFalse(rt.session.closed.is_set())
        vv.phone({"kind": "alive"})
        self.assertTrue(_wait_for(lambda: rt.session.wire._after == 2))
        self.clock.now += lc.PHONE_SILENT_SECONDS - 1
        time.sleep(0.1)
        self.assertFalse(rt.session.closed.is_set())
        self.clock.now += 2
        self.assertTrue(_wait_for(rt.session.closed.is_set))
        self.assertEqual(rt.session.close_reason, "phone_ended")
        self.assertEqual(vv.commands, [{"kind": "end", "reason": "close_requested"}])

    def test_the_call_document_is_final_and_the_phone_never_said_so(self):
        rt, vv = self._connected()
        self.assertTrue(_wait_for(lambda: rt.session.wire._after == 1))
        vv.status = "ended"
        self.assertTrue(_wait_for(rt.session.closed.is_set))
        self.assertEqual(rt.session.close_reason, "phone_ended")

    def test_events_that_cannot_be_read_any_more_lose_the_call(self):
        rt, vv = self._connected()
        vv.events_answer = {"success": False, "code": "vv_unreachable",
                            "error": "VersaVoice call service unreachable"}
        self.assertTrue(_wait_for(rt.session.closed.is_set))
        self.assertEqual(rt.session.close_reason, "connection_lost")
        self.assertIn("the call's events could not be read", rt.session.errors)

    def test_versavoice_ai_has_let_go_of_the_call(self):
        rt, vv = self._connected()
        vv.events_answer = {"success": False, "code": "not_found", "error": "No such call."}
        self.assertTrue(_wait_for(rt.session.closed.is_set))
        self.assertEqual(rt.session.close_reason, "phone_ended")


class TestTheLanguage(_Call):
    def _instruction(self, vv):
        return json.loads(vv.of("voice-session")[0][1])["instruction"]

    def test_a_language_they_chose_is_named_to_the_voice_service(self):
        vv = VersaVoice()
        vv.callee_language, vv.callee_call_language = "pt|Portuguese", "pt"
        rt, vv = self._connected(vv)
        args = vv.of("voice-session")[0][0]
        self.assertEqual(args[-2:], ["--language", "pt-BR"])
        self.assertIn("Speak Portuguese: they chose it for calls.", self._instruction(vv))

    def test_without_a_choice_the_call_starts_in_english_and_offers_their_language(self):
        rt, vv = self._connected(context={"spoken_language": "sw|Swahili",
                                          "language": lc.ENGLISH})
        self.assertNotIn("--language", vv.of("voice-session")[0][0])
        self.assertEqual((rt.language.code, rt.language.coverage), ("sw", "supported"))
        self.assertIn("Swahili", self._instruction(vv))

    def test_a_language_this_voice_does_not_speak_is_not_offered(self):
        # GPT-Live speaks Afrikaans; this voice does not.
        self.assertEqual(lc.resolve_call_language("af|Afrikaans").code, "af")
        rt, vv = self._connected(context={"spoken_language": "af|Afrikaans"})
        self.assertEqual((rt.language.code, rt.language.coverage), ("en", "english"))
        self.assertNotIn("--language", vv.of("voice-session")[0][0])

    def test_chosen_english_names_no_language(self):
        vv = VersaVoice()
        vv.callee_language, vv.callee_call_language = "pt|Portuguese", "en"
        rt, vv = self._connected(vv)
        self.assertNotIn("--language", vv.of("voice-session")[0][0])

    def test_every_language_of_this_voice_is_a_versavoice_language(self):
        shipped = lc.load_language_map()
        self.assertEqual(sorted(set(lc.VERSAVOICE_VOICE_LANGUAGES) - set(shipped)), [])
        table = lc.versavoice_language_table()
        self.assertEqual(set(table), set(shipped))
        for code, google in lc.VERSAVOICE_VOICE_LANGUAGES.items():
            self.assertEqual(table[code]["coverage"], "supported")
            self.assertRegex(google, r"^[a-z]{2,3}-[A-Z0-9]{2,3}$")


class TestTheWire(unittest.TestCase):
    def _wire(self, vv=None):
        vv = vv or VersaVoice()
        clock = Clock()
        wire = lc.VersaVoiceWire("call_v", vv, clock=clock, sleep=lambda s: None)
        session = lc.LiveSession("v1_abc", None, max_minutes=15, clock=clock, wire=wire)
        self.addCleanup(lambda: session.closed.is_set() or session.ended("test_over"))
        return wire, session, vv, clock

    def test_words_arrive_in_parts_and_lines(self):
        wire, session, vv, clock = self._wire()
        vv.said("voice", "The backup finished", more=True)
        vv.said("voice", " at 02:14.")
        vv.said("voice", "Anything else?")
        vv.said("person", "No.")
        self.assertTrue(_wait_for(lambda: len(session.transcript.all()) == 2))
        self.assertEqual([(s["speaker"], s["text"]) for s in session.transcript.all()], [
            ("assistant", "The backup finished at 02:14. Anything else?"), ("pu", "No.")])

    def test_only_the_phone_says_when_the_person_spoke_over_the_voice(self):
        wire, session, vv, clock = self._wire()
        # An answer in the same batch as the voice's words is not speaking over it.
        vv.phone({"kind": "words", "who": "voice", "text": "Is Friday good?"},
                 {"kind": "words", "who": "person", "text": "Yes."})
        self.assertTrue(_wait_for(lambda: len(session.transcript.all()) == 2))
        self.assertEqual(session.barge_ins, [])
        vv.phone({"kind": "interrupted"})
        self.assertTrue(_wait_for(lambda: len(session.barge_ins) == 1))

    def test_a_line_for_the_voice_alone_with_no_request_is_dropped(self):
        wire, session, vv, clock = self._wire()
        self.assertFalse(session.thinking(None, "COA's brief for this call: keep it short."))
        self.assertFalse(session.progress(None, "Working on it.", spoken=False))
        self.assertEqual(vv.commands, [])

    def test_an_answer_for_a_request_that_is_not_open_is_a_text_turn(self):
        wire, session, vv, clock = self._wire()
        self.assertTrue(session.commentary("fc-gone", "It finished at 02:14."))
        self.assertEqual(vv.says(), [f"{lc.COA_MARK} Tell them now, in your own words: "
                                     "It finished at 02:14."])

    def test_a_command_that_did_not_get_through_is_sent_once_more(self):
        wire, session, vv, clock = self._wire()
        vv.commands_answers = [{"success": False, "code": "vv_unreachable"}]
        self.assertTrue(session.instructions("Say hello."))
        self.assertEqual(vv.says(), [f"{lc.COA_MARK} Say hello."])
        vv.commands_answers = [{"success": False, "code": "vv_unreachable"},
                               {"success": False, "code": "vv_unreachable"}]
        self.assertFalse(session.instructions("Say hello again."))
        self.assertEqual(len(vv.says()), 1)

    def test_the_second_try_is_the_same_batch_under_the_same_name(self):
        wire, session, vv, clock = self._wire()
        vv.commands_answers = [{"success": False, "code": "vv_unreachable"}]
        self.assertTrue(session.instructions("Say hello."))
        first, second = vv.of("commands")
        self.assertEqual(first, second)
        sent = json.loads(first[1])
        self.assertRegex(sent["batch"], r"^[0-9a-f]{8}-1$")
        self.assertEqual(sent["commands"], [{"kind": "say", "text": f"{lc.COA_MARK} Say hello."}])

    def test_a_command_that_arrived_with_its_answer_lost_is_said_once(self):
        wire, session, vv, clock = self._wire()
        vv.lost_answers = 1
        self.assertTrue(session.instructions("Say hello."))
        self.assertEqual(vv.says(), [f"{lc.COA_MARK} Say hello."])
        self.assertEqual(len(vv.batches), 2)
        self.assertEqual(len(set(vv.batches)), 1)
        self.assertEqual(session.errors, [])

    def test_every_send_has_a_name_of_its_own(self):
        wire, session, vv, clock = self._wire()
        self.assertTrue(session.instructions("Say hello."))
        self.assertTrue(session.instructions("Say hello again."))
        self.assertEqual(len(vv.says()), 2)
        run, first = vv.batches[0].rsplit("-", 1)
        self.assertEqual(vv.batches, [f"{run}-{first}", f"{run}-{int(first) + 1}"])
        other, _, vv_other, _ = self._wire()
        self.assertNotEqual(other._run, wire._run)

    def test_a_request_the_phone_passed_on_twice_is_one_request(self):
        wire, session, vv, clock = self._wire()
        vv.said("person", ASK)
        vv.asks("fc-1")
        vv.asks("fc-1")
        self.assertTrue(_wait_for(lambda: wire._after == 3))
        self.assertEqual(session.wait_for_work(poll_seconds=0.05), ("delegation", ["fc-1"]))
        self.assertFalse(session.has_pending_events())
        self.assertTrue(session.commentary("fc-1", "It finished at 02:14."))
        self.assertTrue(session.settle(["fc-1", "fc-1"]))
        self.assertEqual([r["callId"] for r in vv.results()], ["fc-1"])

    def test_an_error_of_the_voice_service_is_kept(self):
        wire, session, vv, clock = self._wire()
        vv.phone({"kind": "error", "text": "Unknown parameter 'x'.", "code": "p_unknown"})
        self.assertTrue(_wait_for(lambda: bool(session.errors)))
        self.assertEqual(session.errors, ["p_unknown: Unknown parameter 'x'."])

    def test_the_waits_for_speech_allow_for_the_phones_passing_on(self):
        wire, session, vv, clock = self._wire()
        self.assertEqual(wire.lag_seconds, lc.VERSAVOICE_LAG_SECONDS)
        self.assertEqual(lc.OpenAIWire.lag_seconds, 0.0)
        slept = []

        def sleep(seconds):
            slept.append(seconds)
            clock.now += seconds

        session.wait_for_speech(sleep, expect_speech=True)
        waited = sum(slept)
        self.assertGreaterEqual(waited, lc.HANGUP_SPEECH_START_SECONDS + lc.VERSAVOICE_LAG_SECONDS)
        self.assertLess(waited, lc.HANGUP_SPEECH_START_SECONDS + lc.VERSAVOICE_LAG_SECONDS + 0.5)

    def test_the_wire_names_no_event_of_gpt_live(self):
        import inspect
        source = inspect.getsource(lc.VersaVoiceWire)
        self.assertNotIn("session.", source.replace("self.session.", "").replace("session.asked", "")
                         .replace("session.person_spoke", "").replace("session.voice_spoke", "")
                         .replace("session.interrupted", "").replace("session.errors", "")
                         .replace("session.close()", "").replace("session.used", "")
                         .replace("session.ended", ""))
        self.assertNotIn("_ws", source)


if __name__ == "__main__":
    unittest.main()
