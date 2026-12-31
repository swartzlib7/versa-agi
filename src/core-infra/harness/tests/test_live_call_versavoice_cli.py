"""The call bridge's commands for a call on VersaVoice AI's voice
(state_live_voice_call.md §3.17, LVC-54), and the requests behind them.
VersaVoice AI is a stand-in: nothing is sent."""

from __future__ import annotations

# This module needs click. An interpreter without it skips the whole module with that
# reason instead of failing to load; the agictl interpreter has it and runs it.
import importlib.util as _importlib_util
import unittest as _unittest

if _importlib_util.find_spec("click") is None:
    raise _unittest.SkipTest("click is not installed in this interpreter; "
                             "the agictl interpreter runs this module")

import json
import os
import unittest
from unittest.mock import patch

import call_log_store
import live_call_config
from harness.tests.test_live_call_cli import _Base

import agictl.cli as agictl_cli
import comms


class _Bridge(_Base):
    def env(self):
        conf = os.path.join(self.tmp.name, "coa_config.json")
        with open(conf, "w") as f:
            json.dump({"versavoice": {"api_token": "tok", "sub_account_id": "sub_1"}}, f)
        return {"AGICTL_AGENT_USER": "coa", "VERSA_CALL_BRIDGE": "harness", "AGICTL_CONFIG": conf,
                "AGICTL_VV_VOICE_OFFER": self.offer_path()}

    def offer_path(self):
        return os.path.join(self.tmp.name, "offer")

    def offer(self):
        """VersaVoice AI's answer as the machine keeps it."""
        return live_call_config.read_voice_offer(self.offer_path())

    def ready_gate(self):
        settings = live_call_config.LiveCallSettings(
            enabled=True, call_model="grok-4.6", voice_model="gpt-live-1.2",
            max_minutes=15, join_timeout_seconds=45)
        return patch.object(
            live_call_config, "evaluate_gate",
            return_value=live_call_config.GateResult(ok=True, settings=settings, call_model="grok-4.6"))

    def bridge(self, *args, stdin=None):
        res = self.invoke(["message", "call-bridge", *args], env=self.env(), stdin=stdin)
        lines = [ln for ln in res.output.strip().splitlines() if ln.startswith("{")]
        return res, (json.loads(lines[-1]) if lines else {})

    def open_row(self, call_id="call_v", status="calling"):
        call_log_store.insert_attempt(self.messages, call_id=call_id, agent_name="coa",
                                      status=status, reason="x")


OPENED = {"success": True, "data": {"callId": "call_v", "status": "calling", "puUid": "pu_1",
                                    "channelId": "ch", "voiceRoute": "versavoice",
                                    "liveCallVoice": {"offered": True, "reason": ""}}}


class TestOpen(_Bridge):
    def test_the_route_is_named_for_versavoice_ais_voice(self):
        with self.ready_gate(), patch.object(comms, "call_open", return_value=OPENED) as opened:
            res, out = self.bridge("open", "--reason", "The backup", "--voice-route", "versavoice")
        self.assertEqual(res.exit_code, 0, res.output)
        opened.assert_called_once_with("tok", "sub_1", "The backup", 45, recipient_id="",
                                       voice_route="versavoice")
        self.assertEqual(out["voice_route"], "versavoice")
        # The model is VersaVoice AI's: not known before the voice session.
        self.assertIsNone(call_log_store.get_call(self.messages, "call_v")["voice_model"])

    def test_a_call_on_openai_is_asked_for_as_it_always_was(self):
        asked = (("call_o1", ["open", "--reason", "x"]),
                 ("call_o2", ["open", "--reason", "x", "--voice-route", "openai"]))
        for call_id, args in asked:
            answer = {"success": True, "data": {"callId": call_id, "status": "calling"}}
            with self.ready_gate(), patch.object(comms, "call_open", return_value=answer) as opened:
                res, out = self.bridge(*args)
            self.assertEqual(res.exit_code, 0, res.output)
            opened.assert_called_once_with("tok", "sub_1", "x", 45, recipient_id="")
            self.assertEqual(out["voice_route"], "openai")
            self.assertEqual(call_log_store.get_call(self.messages, call_id)["voice_model"],
                             "gpt-live-1.2")
            call_log_store.update_call(self.messages, call_id, status="ended")

    def test_a_route_that_is_neither_is_refused_before_anything_is_sent(self):
        with self.ready_gate(), patch.object(comms, "call_open") as opened:
            res, _ = self.bridge("open", "--reason", "x", "--voice-route", "other")
        self.assertNotEqual(res.exit_code, 0)
        opened.assert_not_called()

    def test_versavoice_ais_refusal_of_its_voice_keeps_its_name(self):
        refused = {"success": False, "error": "voice_not_offered",
                   "message": "VersaVoice AI's live calling is not open to this account yet."}
        with self.ready_gate(), patch.object(comms, "call_open", return_value=refused):
            res, out = self.bridge("open", "--reason", "x", "--voice-route", "versavoice")
        self.assertNotEqual(res.exit_code, 0)
        self.assertEqual(out["code"], "voice_not_offered")
        self.assertIn("not open to this account", out["error"])

    def test_the_answer_of_every_call_placed_is_kept(self):
        """Whether VersaVoice AI's voice is offered comes with the answer, on both routes."""
        self.assertIsNone(self.offer().offered)
        told = {"offered": True, "reason": "", "thinkingLevels": ["low", "medium"],
                "model": "gemini-live-1", "modelName": "Gemini Live 1"}
        answer = {"success": True, "data": {"callId": "call_k1", "status": "calling", "liveCallVoice": told}}
        with self.ready_gate(), patch.object(comms, "call_open", return_value=answer):
            res, _ = self.bridge("open", "--reason", "x")            # a call on the OpenAI key
        self.assertEqual(res.exit_code, 0, res.output)
        kept = self.offer()
        self.assertEqual((kept.offered, kept.model_name, kept.thinking_levels),
                         (True, "Gemini Live 1", ("low", "medium")))
        call_log_store.update_call(self.messages, "call_k1", status="ended")
        closed = {"success": True, "data": {"callId": "call_k2", "status": "calling",
                                            "liveCallVoice": {**told, "offered": False, "reason": "not_open"}}}
        with self.ready_gate(), patch.object(comms, "call_open", return_value=closed):
            self.bridge("open", "--reason", "x")
        self.assertIs(self.offer().offered, False)

    def test_an_answer_with_nothing_about_the_voice_changes_nothing_kept(self):
        live_call_config.write_voice_offer({"offered": True, "reason": ""}, self.offer_path())
        answer = {"success": True, "data": {"callId": "call_k3", "status": "calling"}}   # an older API
        with self.ready_gate(), patch.object(comms, "call_open", return_value=answer):
            self.bridge("open", "--reason", "x")
        self.assertIs(self.offer().offered, True)

    def test_a_refusal_as_not_offered_is_kept(self):
        live_call_config.write_voice_offer(
            {"offered": True, "reason": "", "model": "gemini-live-1", "modelName": "Gemini Live 1"},
            self.offer_path())
        refused = {"success": False, "error": "voice_not_offered",
                   "message": "VersaVoice AI's live calling is not offered to this account."}
        with self.ready_gate(), patch.object(comms, "call_open", return_value=refused):
            res, out = self.bridge("open", "--reason", "x", "--voice-route", "versavoice")
        self.assertEqual(out["code"], "voice_not_offered")
        kept = self.offer()
        self.assertEqual((kept.offered, kept.reason, kept.model_name), (False, "not_open", "Gemini Live 1"))

    def test_another_refusal_changes_nothing_kept(self):
        live_call_config.write_voice_offer({"offered": True, "reason": ""}, self.offer_path())
        refused = {"success": False, "error": "voice_route", "message": "A call to a connection runs on the OpenAI route."}
        with self.ready_gate(), patch.object(comms, "call_open", return_value=refused):
            res, out = self.bridge("open", "--reason", "x", "--voice-route", "versavoice")
        self.assertEqual(out["code"], "voice_route")
        self.assertIs(self.offer().offered, True)

    def test_the_join_tells_which_voices_the_app_can_carry(self):
        self.open_row(status="calling")
        joined = {"success": True, "data": {"status": "offered", "sdpOffer": "v=0 offer",
                                            "appVoices": ["openai", "versavoice"]}}
        with patch.object(comms, "call_wait_offer", return_value=joined):
            res, out = self.bridge("wait-offer", "call_v")
        self.assertEqual(out["app_voices"], ["openai", "versavoice"])
        older = {"success": True, "data": {"status": "offered", "sdpOffer": "v=0 offer"}}
        with patch.object(comms, "call_wait_offer", return_value=older):
            res, out = self.bridge("wait-offer", "call_v")
        self.assertEqual(out["app_voices"], [])


class TestNow(_Bridge):
    """What holds for a call placed now is read by the bridge, from the settings file as it
    is at that moment: the service, the longest call, the ring time and the calls per
    cycle (LVC-80, LVC-81)."""

    def setUp(self):
        super().setUp()
        self.ini = os.path.join(self.tmp.name, "setup.ini")
        self.keyed = True
        p = patch.object(live_call_config, "default_key_check", lambda slug: self.keyed)
        p.start()
        self._patches.append(p)

    def env(self):
        return dict(super().env(), AGICTL_SETUP_INI=self.ini)

    def save(self, voice_route, voice_thinking="medium", **limits):
        """The settings file as agitop's Save leaves it."""
        with open(self.ini, "w") as f:
            f.write(f"[live_call]\nvoice_route={voice_route}\nvoice_thinking={voice_thinking}\n"
                    + "".join(f"{key}={value}\n" for key, value in limits.items()))

    def said(self, offered):
        if os.path.exists(self.offer_path()):
            os.unlink(self.offer_path())
        if offered is not None:
            live_call_config.write_voice_offer(
                {"offered": offered, "reason": "" if offered else "not_open",
                 "thinkingLevels": ["low", "medium"]}, self.offer_path())

    def route(self):
        res, out = self.bridge("now")
        self.assertEqual(res.exit_code, 0, res.output)
        return out

    def test_each_service_is_named_in_words(self):
        # For the call tool's answer: COA is told the service each call runs on (LVC-84).
        self.save("versavoice")
        self.said(True)
        named = self.route()["services"]
        self.assertEqual(sorted(named), ["openai", "versavoice"])
        self.assertTrue(named["versavoice"].startswith("VersaVoice AI"), named)
        self.assertEqual(named["openai"], "the Primary User's own OpenAI key (GPT-Live 1.2)")

    def test_the_route_of_the_table(self):
        cases = [
            # VersaVoice AI offered, OpenAI key, chosen → a call placed now runs on
            (True, True, "versavoice", "versavoice"),
            (True, False, "versavoice", "versavoice"),
            (False, True, "versavoice", "openai"),
            (True, True, "openai", "openai"),
            (True, False, "openai", "versavoice"),
            (None, False, "versavoice", "versavoice"),
        ]
        for offered, keyed, chosen, expected in cases:
            self.keyed = keyed
            self.said(offered)
            self.save(chosen)
            out = self.route()
            self.assertEqual((out["voice_route"], out["reasons"]), (expected, []), (offered, keyed, chosen))

    def test_a_choice_saved_between_two_calls_is_the_next_calls_route(self):
        self.said(True)
        self.save("versavoice")
        self.assertEqual(self.route()["voice_route"], "versavoice")
        self.save("openai")           # "Calls run on" saved while the cycle runs
        self.assertEqual(self.route()["voice_route"], "openai")
        self.save("versavoice")
        self.assertEqual(self.route()["voice_route"], "versavoice")

    def test_the_three_limits_saved_between_two_calls_are_the_next_calls(self):
        self.said(True)
        self.save("versavoice", max_minutes=15, join_timeout_seconds=45, calls_per_cycle=1)
        out = self.route()
        self.assertEqual((out["max_minutes"], out["join_timeout_seconds"], out["calls_per_cycle"]),
                         (15, 45, 1))
        # Saved while the cycle runs, in agitop or from the app.
        self.save("versavoice", max_minutes=45, join_timeout_seconds=90, calls_per_cycle=4)
        out = self.route()
        self.assertEqual((out["max_minutes"], out["join_timeout_seconds"], out["calls_per_cycle"]),
                         (45, 90, 4))

    def test_a_stored_limit_outside_its_range_is_given_as_the_machine_uses_it(self):
        self.said(True)
        self.save("versavoice", max_minutes=45, join_timeout_seconds=900, calls_per_cycle=40)
        out = self.route()
        whole = live_call_config.read_settings(self.ini)
        self.assertEqual((out["join_timeout_seconds"], out["calls_per_cycle"]),
                         (whole.join_timeout_seconds, whole.calls_per_cycle))
        self.assertLessEqual(out["join_timeout_seconds"], live_call_config.JOIN_TIMEOUT_RANGE[1])
        self.assertLessEqual(out["calls_per_cycle"], live_call_config.CALLS_PER_CYCLE_RANGE[1])

    def test_neither_can_be_used_the_reasons_are_given(self):
        self.keyed = False
        self.said(False)
        self.save("versavoice")
        out = self.route()
        self.assertEqual(out["voice_route"], "")
        self.assertEqual(out["reasons"], ["VersaVoice AI is not offered to this account yet",
                                          "OpenAI provider has no API key (GPT-Live)"])

    def test_a_voice_thinking_level_versavoice_ai_does_not_take(self):
        self.said(True)
        self.save("versavoice", voice_thinking="high")
        out = self.route()
        self.assertEqual(out["voice_route"], "versavoice")
        self.assertEqual(len(out["reasons"]), 1)
        self.assertIn("Voice thinking 'high'", out["reasons"][0])

    def test_only_the_harness_call_tool_may_ask(self):
        self.save("openai")
        env = {k: v for k, v in self.env().items() if k != "VERSA_CALL_BRIDGE"}
        res = self.invoke(["message", "call-bridge", "now"], env=env)
        self.assertNotEqual(res.exit_code, 0)


class TestVoiceSessionShortened(_Bridge):
    """LVC-58: VersaVoice AI says when the balance, not the setting, sets the length."""

    def test_the_reason_for_the_length_is_passed_on(self):
        self.open_row()
        made = {"success": True, "data": {**TestVoiceSession.MADE["data"],
                                          "longestSeconds": 272, "longestBy": "balance"}}
        with patch.object(comms, "call_voice_session", return_value=made):
            res, out = self.bridge("voice-session", "call_v", "--longest", "900",
                                   stdin=TestVoiceSession.PAYLOAD)
        self.assertEqual(res.exit_code, 0, res.output)
        self.assertEqual((out["longest_seconds"], out["longest_by"]), (272, "balance"))

    def test_a_balance_too_low_is_refused_in_versavoice_ais_words(self):
        self.open_row()
        refused = {"success": False, "error": "insufficient_balance",
                   "message": "The VersaVoice AI balance is too low for a live call."}
        with patch.object(comms, "call_voice_session", return_value=refused):
            res, out = self.bridge("voice-session", "call_v", "--longest", "900",
                                   stdin=TestVoiceSession.PAYLOAD)
        self.assertNotEqual(res.exit_code, 0)
        self.assertEqual((out["code"], out["error"]),
                         ("insufficient_balance", "The VersaVoice AI balance is too low for a live call."))


class TestVoiceSession(_Bridge):
    PAYLOAD = json.dumps({"instruction": "You are the voice of Nova.",
                          "functions": [{"type": "function", "name": "ask_coa"}]})
    MADE = {"success": True, "data": {"status": "connecting", "sessionId": "v1_abc",
                                      "model": "gemini-live-1", "voice": "Fola",
                                      "thinking": "medium", "language": "",
                                      "longestSeconds": 900}}

    def test_the_voice_is_asked_for_and_the_call_log_is_kept(self):
        self.open_row()
        with patch.object(comms, "call_voice_session", return_value=self.MADE) as made:
            res, out = self.bridge("voice-session", "call_v", "--thinking", "low", "--longest", "900",
                                   "--language", "pt-BR", stdin=self.PAYLOAD)
        self.assertEqual(res.exit_code, 0, res.output)
        made.assert_called_once_with(
            "tok", "sub_1", "call_v", "You are the voice of Nova.",
            [{"type": "function", "name": "ask_coa"}], thinking="low", longest=900, language="pt-BR",
            moved_for="")
        self.assertEqual((out["session_id"], out["model"], out["voice"], out["longest_seconds"]),
                         ("v1_abc", "gemini-live-1", "Fola", 900))
        self.assertEqual(out["longest_by"], "")
        row = call_log_store.get_call(self.messages, "call_v")
        self.assertEqual((row["status"], row["openai_session_id"], row["voice_model"]),
                         ("connecting", "v1_abc", "gemini-live-1"))
        self.assertTrue(row["joined_at"])

    def test_the_instruction_never_comes_on_the_command_line(self):
        self.open_row()
        with patch.object(comms, "call_voice_session") as made:
            res, out = self.bridge("voice-session", "call_v", "--longest", "900")
            self.assertNotEqual(res.exit_code, 0)
            self.assertIn("required on stdin", out["error"])
            res, _ = self.bridge("voice-session", "call_v", "--instruction", "x", stdin=self.PAYLOAD)
            self.assertNotEqual(res.exit_code, 0)
        made.assert_not_called()

    def test_a_refusal_keeps_its_name_and_the_log_is_left(self):
        self.open_row()
        busy = {"success": False, "error": "voice_busy", "message": "Too many calls are running."}
        with patch.object(comms, "call_voice_session", return_value=busy):
            res, out = self.bridge("voice-session", "call_v", stdin=self.PAYLOAD)
        self.assertNotEqual(res.exit_code, 0)
        self.assertEqual((out["code"], out["error"]), ("voice_busy", "Too many calls are running."))
        self.assertEqual(call_log_store.get_call(self.messages, "call_v")["status"], "calling")
        with patch.object(comms, "call_voice_session", return_value=None):
            res, out = self.bridge("voice-session", "call_v", stdin=self.PAYLOAD)
        self.assertEqual(out["code"], "vv_unreachable")

    def test_only_the_harness_in_call_mode(self):
        for name, extra in (("voice-session", []), ("events", []), ("commands", [])):
            res = self.invoke(["message", "call-bridge", name, "call_v", *extra],
                              env={"AGICTL_AGENT_USER": "coa"}, stdin=self.PAYLOAD)
            self.assertNotEqual(res.exit_code, 0, name)
            self.assertIn("no terminal command", res.output)


class TestEventsAndCommands(_Bridge):
    def test_what_the_phone_passed_on_is_read_after_a_number(self):
        events = [{"n": 4, "at": 1700000000000, "kind": "words", "who": "person", "text": "Hello"}]
        answer = {"success": True, "data": {"status": "live", "events": events, "next": 4}}
        with patch.object(comms, "call_events", return_value=answer) as read:
            res, out = self.bridge("events", "call_v", "--after", "3", "--wait", "20")
        self.assertEqual(res.exit_code, 0, res.output)
        read.assert_called_once_with("tok", "sub_1", "call_v", after=3, wait_seconds=20)
        self.assertEqual((out["status"], out["events"], out["next"]), ("live", events, 4))

    def test_the_wait_is_held_inside_what_versavoice_ai_takes(self):
        quiet = {"success": True, "data": {"status": "live", "events": []}}
        with patch.object(comms, "call_events", return_value=quiet) as read:
            res, out = self.bridge("events", "call_v", "--after", "7", "--wait", "300")
        read.assert_called_once_with("tok", "sub_1", "call_v", after=7, wait_seconds=30)
        # Nothing new: the number stays where it was.
        self.assertEqual((out["events"], out["next"]), ([], 7))

    def test_a_call_versavoice_ai_has_let_go_of(self):
        gone = {"success": False, "error": "not_found", "message": "No such call."}
        with patch.object(comms, "call_events", return_value=gone):
            res, out = self.bridge("events", "call_v")
        self.assertNotEqual(res.exit_code, 0)
        self.assertEqual(out["code"], "not_found")

    def test_commands_go_from_standard_input(self):
        commands = [{"kind": "function_result", "callId": "fc-1", "name": "ask_coa",
                     "result": {"answer": "It finished at 02:14."}, "isError": False},
                    {"kind": "say", "text": "[COA] Five minutes are left."}]
        with patch.object(comms, "call_commands",
                          return_value={"success": True, "data": {"n": 6}}) as sent:
            res, out = self.bridge("commands", "call_v",
                                   stdin=json.dumps({"batch": "9f2c41aa-3", "commands": commands}))
        self.assertEqual(res.exit_code, 0, res.output)
        sent.assert_called_once_with("tok", "sub_1", "call_v", commands, "9f2c41aa-3")
        self.assertEqual(out["n"], 6)

    def test_no_commands_and_a_refusal(self):
        with patch.object(comms, "call_commands") as sent:
            res, out = self.bridge("commands", "call_v", stdin="{}")
        self.assertNotEqual(res.exit_code, 0)
        sent.assert_not_called()
        over = {"success": False, "error": "invalid_state", "message": "The call is not running."}
        with patch.object(comms, "call_commands", return_value=over):
            res, out = self.bridge("commands", "call_v", stdin=json.dumps(
                {"batch": "9f2c41aa-4", "commands": [{"kind": "end", "reason": "x"}]}))
        self.assertEqual(out["code"], "invalid_state")

    def test_commands_with_no_name_for_the_batch_are_not_sent(self):
        commands = [{"kind": "end", "reason": "x"}]
        for batch in (None, "", 7, "two words", "a" * 41, "9f2c41aa/4"):
            sent_in = {"commands": commands} if batch is None else {"batch": batch,
                                                                    "commands": commands}
            with patch.object(comms, "call_commands") as sent:
                res, out = self.bridge("commands", "call_v", stdin=json.dumps(sent_in))
            self.assertNotEqual(res.exit_code, 0, batch)
            self.assertFalse(out["success"], batch)
            sent.assert_not_called()


class TestTheRequests(unittest.TestCase):
    def _sent(self, call, *args, **kwargs):
        with patch.object(comms, "api_request", return_value={"success": True}) as request:
            call(*args, **kwargs)
        (endpoint, token), options = request.call_args
        return endpoint, token, options

    def test_a_call_names_its_route_only_for_versavoice_ais_voice(self):
        _, _, options = self._sent(comms.call_open, "tok", "sub_1", "The backup", 45)
        self.assertEqual(options["body"], {"subAccountId": "sub_1", "reason": "The backup",
                                           "ttlSeconds": 45})
        _, _, options = self._sent(comms.call_open, "tok", "sub_1", "The backup", 45,
                                   voice_route="versavoice")
        self.assertEqual(options["body"]["voiceRoute"], "versavoice")

    def test_the_voice_session(self):
        endpoint, token, options = self._sent(
            comms.call_voice_session, "tok", "sub_1", "call/v 1", "Be brief.", [{"name": "ask_coa"}],
            thinking="medium", longest=900, language="pt-BR")
        self.assertEqual((endpoint, token, options["method"]),
                         ("/calls/call%2Fv%201/voice-session", "tok", "POST"))
        self.assertEqual(options["body"], {
            "subAccountId": "sub_1", "instruction": "Be brief.", "functions": [{"name": "ask_coa"}],
            "thinking": "medium", "longest": 900, "language": "pt-BR"})
        _, _, options = self._sent(comms.call_voice_session, "tok", "sub_1", "c1", "Be brief.", [])
        self.assertEqual(sorted(options["body"]), ["functions", "instruction", "subAccountId"])

    def test_the_events_are_a_held_request(self):
        endpoint, token, options = self._sent(comms.call_events, "tok", "sub_1", "c1", after=12,
                                              wait_seconds=20)
        self.assertEqual(endpoint, "/calls/c1/events?subAccountId=sub_1&after=12&timeout=20")
        self.assertEqual((options["method"], options["timeout"], options["quiet"]), ("GET", 30, True))

    def test_the_commands(self):
        endpoint, token, options = self._sent(comms.call_commands, "tok", "sub_1", "c1",
                                              [{"kind": "end", "reason": "agent_hangup"}],
                                              "9f2c41aa-5")
        self.assertEqual((endpoint, options["method"]), ("/calls/c1/commands", "POST"))
        self.assertEqual(options["body"], {"subAccountId": "sub_1", "batch": "9f2c41aa-5",
                                           "commands": [{"kind": "end", "reason": "agent_hangup"}]})


if __name__ == "__main__":
    unittest.main()


class TestCallsMoved(_Bridge):
    """D59 (LVC-74): a call that could not start on the OpenAI key. Once VersaVoice AI's
    voice session exists the bridge switches "Calls run on", tells the Primary User once
    and writes a Lifeline log line."""

    def setUp(self):
        super().setUp()
        self.ini = os.path.join(self.tmp.name, "setup.ini")
        self.lifeline = os.path.join(self.tmp.name, "lifeline.log")
        self.sent = []
        self.send_ok = True
        self.write_ok = True

        def write(section, key, value):
            if not self.write_ok:
                return False, "setup.ini not found"
            with open(self.ini) as f:
                lines = [ln for ln in f.read().splitlines() if not ln.startswith(f"{key}=")]
            with open(self.ini, "w") as f:
                f.write("\n".join(lines + [f"{key}={value}"]) + "\n")
            return True, ""

        def send(token, sub, recipient, text, mode, messages_db, attachments=None):
            self.sent.append((token, sub, recipient, text, mode))
            return self.send_ok

        for p in (patch.object(agictl_cli, "_write_setup_ini_value", write),
                  patch.object(comms, "send_message", send)):
            p.start()
            self._patches.append(p)
        self.save("openai")

    def env(self):
        return dict(super().env(), AGICTL_SETUP_INI=self.ini, VERSA_LIFELINE_LOG=self.lifeline)

    def save(self, voice_route):
        with open(self.ini, "w") as f:
            f.write(f"[live_call]\nvoice_route={voice_route}\n")

    def chosen(self):
        return live_call_config.read_settings(self.ini).voice_route

    def log(self):
        if not os.path.exists(self.lifeline):
            return ""
        with open(self.lifeline) as f:
            return f.read()

    def open_row(self, call_id="call_v"):
        call_log_store.insert_attempt(self.messages, call_id=call_id, agent_name="coa",
                                      status="calling", reason="x", pu_uid="pu_1")

    def moved_session(self, code="key_refused", made=None):
        made = made or {"success": True, "data": {**TestVoiceSession.MADE["data"], "movedFor": code}}
        with patch.object(comms, "call_voice_session", return_value=made) as asked:
            res, out = self.bridge("voice-session", "call_v", "--longest", "900", "--moved-for", code,
                                   stdin=TestVoiceSession.PAYLOAD)
        return res, out, asked

    def test_the_setting_is_switched_and_the_primary_user_told_once(self):
        self.open_row()
        res, out, asked = self.moved_session("key_refused")
        self.assertEqual(res.exit_code, 0, res.output)
        self.assertEqual(asked.call_args.kwargs["moved_for"], "key_refused")
        self.assertEqual((out["switched"], out["told"], out["session_id"]), (True, True, "v1_abc"))
        self.assertEqual(self.chosen(), "versavoice")
        self.assertEqual(self.sent, [(
            "tok", "sub_1", "pu_1",
            "A live call could not start on your OpenAI key: OpenAI did not accept the key. The call "
            "ran on VersaVoice AI's live calling instead, and your calls now run on VersaVoice AI. A "
            "call there takes Neural Credits from your balance. To use your OpenAI key again, put the "
            "key right and choose it under \"Calls run on\", in agitop or in the app.", "typed")])
        self.assertIn("[LIVE CALL] a call could not start on the OpenAI key (key_refused): "
                      "\"Calls run on\" switched to VersaVoice AI; the Primary User was told", self.log())

    def test_each_reason_is_one_of_ours(self):
        words = {"no_key": "no OpenAI key is set", "key_refused": "OpenAI did not accept the key",
                 "over_limit": "the OpenAI account is out of credit or over its limit",
                 "no_answer": "OpenAI did not answer", "refused": "OpenAI refused the request"}
        self.assertEqual(live_call_config.OPENAI_START_FAILURES, words)
        self.open_row()
        for code, reason in words.items():
            self.save("openai")
            self.sent.clear()
            res, out, _ = self.moved_session(code)
            self.assertEqual(res.exit_code, 0, res.output)
            self.assertIn(f"could not start on your OpenAI key: {reason}. The call ran on", self.sent[0][3])

    def test_a_reason_that_is_not_ours_is_refused_before_anything_is_asked(self):
        self.open_row()
        with patch.object(comms, "call_voice_session") as asked:
            res, out = self.bridge("voice-session", "call_v", "--longest", "900",
                                   "--moved-for", "insufficient_quota: You exceeded your quota",
                                   stdin=TestVoiceSession.PAYLOAD)
        self.assertNotEqual(res.exit_code, 0)
        asked.assert_not_called()
        self.assertEqual((self.chosen(), self.sent), ("openai", []))

    def test_versavoice_ai_cannot_carry_the_call_nothing_is_switched(self):
        self.open_row()
        refused = {"success": False, "error": "insufficient_balance",
                   "message": "The VersaVoice AI balance is too low for a live call."}
        res, out, _ = self.moved_session("no_key", made=refused)
        self.assertNotEqual(res.exit_code, 0)
        self.assertEqual(out["code"], "insufficient_balance")
        self.assertEqual((self.chosen(), self.sent, self.log()), ("openai", [], ""))

    def test_a_setting_that_is_not_the_openai_key_is_left_and_nobody_is_told(self):
        self.open_row()
        self.save("versavoice")
        res, out, _ = self.moved_session("no_key")
        self.assertEqual(res.exit_code, 0, res.output)
        self.assertEqual((out["switched"], out["told"]), (False, False))
        self.assertEqual((self.sent, self.log()), ([], ""))

    def test_a_setting_that_cannot_be_written_tells_nobody(self):
        self.open_row()
        self.write_ok = False
        res, out, _ = self.moved_session("no_key")
        self.assertEqual(res.exit_code, 0, res.output)       # the call itself is connected
        self.assertEqual((out["switched"], out["told"]), (False, False))
        self.assertEqual((self.chosen(), self.sent), ("openai", []))
        self.assertIn("could not be switched to VersaVoice AI: setup.ini not found", self.log())

    def test_a_message_that_cannot_be_sent_is_reported(self):
        self.open_row()
        self.send_ok = False
        res, out, _ = self.moved_session("no_answer")
        self.assertEqual((out["switched"], out["told"]), (True, False))
        self.assertEqual(self.chosen(), "versavoice")
        self.assertIn("the Primary User was not told: the message could not be sent", self.log())

    def test_a_call_on_this_voice_from_the_start_switches_nothing(self):
        self.open_row()
        with patch.object(comms, "call_voice_session", return_value=TestVoiceSession.MADE):
            res, out = self.bridge("voice-session", "call_v", "--longest", "900",
                                   stdin=TestVoiceSession.PAYLOAD)
        self.assertEqual(res.exit_code, 0, res.output)
        self.assertNotIn("switched", out)
        self.assertEqual((self.chosen(), self.sent, self.log()), ("openai", [], ""))

    # The phone already held OpenAI's answer: nothing to move, the next call runs here.
    def offered(self, offered):
        live_call_config.write_voice_offer(
            {"offered": offered, "reason": "" if offered else "not_open"}, self.offer_path())

    def test_no_call_to_move_the_setting_is_switched_for_the_next_one(self):
        self.open_row()
        self.offered(True)
        res, out = self.bridge("moved", "call_v", "--moved-for", "no_answer")
        self.assertEqual(res.exit_code, 0, res.output)
        self.assertEqual((out["switched"], out["told"]), (True, True))
        self.assertEqual(self.chosen(), "versavoice")
        self.assertIn("could not start on your OpenAI key: OpenAI did not answer. The call could not "
                      "be connected, and your calls now run on VersaVoice AI. A call there takes",
                      self.sent[0][3])

    def test_no_call_to_move_and_the_voice_is_not_offered_nothing_is_switched(self):
        self.open_row()
        for offered in (False, None):
            if offered is not None:
                self.offered(offered)
            res, out = self.bridge("moved", "call_v", "--moved-for", "no_answer")
            self.assertEqual(res.exit_code, 0, res.output)
            self.assertEqual((out["switched"], out["told"]), (False, False))
            self.assertEqual((self.chosen(), self.sent), ("openai", []))

    def test_the_switch_is_the_harnesss_alone(self):
        env = {k: v for k, v in self.env().items() if k != "VERSA_CALL_BRIDGE"}
        res = self.invoke(["message", "call-bridge", "moved", "call_v", "--moved-for", "no_key"], env=env)
        self.assertNotEqual(res.exit_code, 0)
        self.assertEqual((self.chosen(), self.sent), ("openai", []))

