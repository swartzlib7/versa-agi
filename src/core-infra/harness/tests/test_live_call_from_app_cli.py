"""A call the Primary User starts in the VersaVoice app, on the agictl side
(state_live_voice_call.md §3.17, LVC-59): the bridge's `accept`, the link service's
`app-call settle`, and what the machine says of itself. VersaVoice AI is a stand-in:
nothing is sent."""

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
import sqlite3
import unittest
from unittest.mock import patch

import call_log_store
import live_call_config
from harness.tests.test_live_call_versavoice_cli import _Bridge

import agictl.cli as agictl_cli
import comms
from agictl import decision_notices

ACCEPTED = {"success": True, "data": {
    "callId": "call_a", "status": "offered", "sdpOffer": "v=0 offer", "appVoices": ["openai", "versavoice"],
    "channelId": "ch", "voiceRoute": "versavoice", "puUid": "pu_1", "calleeUid": "pu_1",
    "calleeName": "Jo Reed", "calleeFirstName": "Jo", "calleeLanguage": "en", "calleeCallLanguage": "",
    "liveCallVoice": {"offered": True, "reason": ""}}}


class TestAccept(_Bridge):
    def accept(self, *args, answer=ACCEPTED):
        with self.ready_gate(), patch.object(comms, "call_accept", return_value=answer) as asked:
            res, out = self.bridge("accept", "call_a", *args)
        return res, out, asked

    def test_the_call_is_taken_and_the_harness_gets_what_a_placed_call_gives(self):
        res, out, asked = self.accept("--voice-route", "versavoice")
        self.assertEqual(res.exit_code, 0, res.output)
        asked.assert_called_once_with("tok", "sub_1", "call_a", "versavoice")
        self.assertEqual(out["call_id"], "call_a")
        self.assertEqual(out["status"], "offered")
        self.assertEqual(out["sdp_offer"], "v=0 offer")
        self.assertEqual(out["app_voices"], ["openai", "versavoice"])
        self.assertEqual(out["callee_first_name"], "Jo")
        self.assertEqual(out["callee_name"], "Jo Reed")
        self.assertEqual(out["voice_route"], "versavoice")
        row = call_log_store.get_call(self.messages, "call_a")
        self.assertEqual(row["status"], "calling")
        self.assertEqual(row["reason"], live_call_config.APP_CALL_REASON)
        self.assertEqual(row["pu_uid"], "pu_1")
        self.assertEqual(row["call_model"], "grok-4.6")
        # On VersaVoice AI's voice the model is VersaVoice AI's, known at the voice session.
        self.assertFalse(row["voice_model"])
        self.assertTrue(self.offer().offered)

    def test_on_the_openai_key_the_voice_model_is_the_machines(self):
        res, out, asked = self.accept()
        self.assertEqual(res.exit_code, 0, res.output)
        asked.assert_called_once_with("tok", "sub_1", "call_a", "openai")
        self.assertEqual(out["voice_route"], "openai")
        self.assertEqual(call_log_store.get_call(self.messages, "call_a")["voice_model"], "gpt-live-1.2")

    def test_a_call_nobody_took_in_time_is_named_as_missed(self):
        res, out, _ = self.accept(answer={"success": False, "error": "invalid_state", "status": "missed",
                                          "message": "Nobody accepted this call in time."})
        self.assertNotEqual(res.exit_code, 0)
        self.assertEqual(out["code"], "invalid_state")
        self.assertEqual(out["status"], "missed")
        self.assertIsNone(call_log_store.get_call(self.messages, "call_a"))

    def test_versavoice_ais_refusal_is_kept_and_named(self):
        res, out, _ = self.accept("--voice-route", "versavoice", answer={
            "success": False, "error": "voice_not_offered", "message": "not offered",
            "liveCallVoice": {"offered": False, "reason": "not_open"}})
        self.assertNotEqual(res.exit_code, 0)
        self.assertEqual(out["code"], "voice_not_offered")
        self.assertFalse(self.offer().offered)

    def test_too_little_on_the_balance_is_named(self):
        res, out, _ = self.accept("--voice-route", "versavoice", answer={
            "success": False, "error": "insufficient_balance", "message": "too low"})
        self.assertEqual(out["code"], "insufficient_balance")

    def test_no_answer_from_versavoice_ai(self):
        res, out, _ = self.accept(answer=None)
        self.assertNotEqual(res.exit_code, 0)
        self.assertEqual(out["code"], "vv_unreachable")

    def test_not_taken_while_a_call_is_open_on_this_machine(self):
        self.open_row("call_other")
        res, out, asked = self.accept()
        self.assertNotEqual(res.exit_code, 0)
        self.assertEqual(out["code"], "busy")
        asked.assert_not_called()

    def test_not_taken_when_live_call_cannot_run(self):
        gate = live_call_config.GateResult(ok=False, settings=None, call_model="")
        with patch.object(live_call_config, "evaluate_gate", return_value=gate), \
                patch.object(comms, "call_accept") as asked:
            res, out = self.bridge("accept", "call_a")
        self.assertNotEqual(res.exit_code, 0)
        self.assertEqual(out["code"], "gate")
        asked.assert_not_called()

    def test_only_the_harness_takes_a_call(self):
        with self.ready_gate(), patch.object(comms, "call_accept") as asked:
            res = self.invoke(["message", "call-bridge", "accept", "call_a"],
                              env={**self.env(), "VERSA_CALL_BRIDGE": ""})
        self.assertNotEqual(res.exit_code, 0)
        asked.assert_not_called()

    def test_a_name_that_is_not_a_call_id_is_refused(self):
        with self.ready_gate(), patch.object(comms, "call_accept") as asked:
            res, out = self.bridge("accept", "../x")
        self.assertNotEqual(res.exit_code, 0)
        asked.assert_not_called()


class TestTheRequest(unittest.TestCase):
    def test_accept_names_the_agent_and_the_service(self):
        with patch.object(comms, "api_request", return_value={"success": True}) as sent:
            comms.call_accept("tok", "sub_1", "call a", "versavoice")
        sent.assert_called_once_with("/calls/call%20a/accept", "tok", method="POST",
                                     body={"subAccountId": "sub_1", "voiceRoute": "versavoice"})


class TestSettle(_Bridge):
    """The link service asks what became of a call when its 60 seconds are over."""

    AT = 1798000000.0

    def setUp(self):
        super().setUp()
        self.lifeline = os.path.join(self.tmp.name, "lifeline.log")
        conn = sqlite3.connect(self.messages)
        conn.execute("CREATE TABLE IF NOT EXISTS messages (id INTEGER PRIMARY KEY, direction TEXT, "
                     "from_user_id TEXT, to_user_id TEXT, display_name TEXT, message_id TEXT, text TEXT, "
                     "mode TEXT, status TEXT, channel TEXT)")
        conn.commit()
        conn.close()

    def env(self):
        # As the link service runs it: watchdog, not an agent, and no call bridge.
        env = dict(super().env(), VERSA_LIFELINE_LOG=self.lifeline)
        env.pop("AGICTL_AGENT_USER")
        env.pop("VERSA_CALL_BRIDGE")
        return env

    def settle(self, data, caller=None):
        env = self.env()
        if caller:
            env["AGICTL_AGENT_USER"] = caller
        answer = None if data is None else {"success": True, "data": data}
        with patch.object(comms, "call_status", return_value=answer) as asked:
            res = self.invoke(["message", "app-call", "settle", "call_a", "--at", str(self.AT)], env=env)
        lines = [ln for ln in res.output.strip().splitlines() if ln.startswith("{")]
        return res, (json.loads(lines[-1]) if lines else {}), asked

    def inbox(self):
        conn = sqlite3.connect(self.messages)
        try:
            return conn.execute("SELECT from_user_id, to_user_id, message_id, text, status, channel "
                                "FROM messages").fetchall()
        finally:
            conn.close()

    def test_a_call_coa_did_not_take_becomes_one_notice_in_its_inbox(self):
        missed = {"status": "missed", "origin": "pu", "accepted": False, "closeReason": "no_answer"}
        res, out, asked = self.settle(missed)
        self.assertEqual(res.exit_code, 0, res.output)
        asked.assert_called_once_with("tok", "sub_1", "call_a")
        self.assertTrue(out["settled"])
        self.assertTrue(out["told"])
        self.assertFalse(out["hung_up"])
        rows = self.inbox()
        self.assertEqual(len(rows), 1)
        sender, to, message_id, text, status, channel = rows[0]
        self.assertEqual((sender, to, status, channel), ("lifeline", "coa", "unprocessed", "internal"))
        self.assertEqual(message_id, "int_call_call_a")
        self.assertEqual(text, live_call_config.app_call_notice(self.AT))
        self.assertIn("was not answered in time", text)
        with open(self.lifeline) as f:
            self.assertIn("[LIVE CALL] a call from the VersaVoice app was not taken (not answered)", f.read())
        # Asked again (the link service started again): told once.
        res, out, _ = self.settle(missed)
        self.assertTrue(out["told"])
        self.assertEqual(len(self.inbox()), 1)

    def test_the_person_hung_up_first(self):
        res, out, _ = self.settle({"status": "ended", "origin": "pu", "accepted": False,
                                   "closeReason": "pu_cancel"})
        self.assertTrue(out["told"])
        self.assertTrue(out["hung_up"])
        self.assertIn("hung up before the call was answered", self.inbox()[0][3])

    def test_a_call_coa_took_tells_nothing(self):
        for status in ("offered", "live", "ended", "failed"):
            res, out, _ = self.settle({"status": status, "origin": "pu", "accepted": True, "closeReason": ""})
            self.assertEqual(res.exit_code, 0, res.output)
            self.assertTrue(out["settled"])
            self.assertTrue(out["accepted"])
            self.assertFalse(out["told"])
        self.assertEqual(self.inbox(), [])

    def test_a_call_that_still_waits_is_not_settled_yet(self):
        res, out, _ = self.settle({"status": "waking", "origin": "pu", "accepted": False, "closeReason": ""})
        self.assertEqual(res.exit_code, 0, res.output)
        self.assertFalse(out["settled"])
        self.assertEqual(self.inbox(), [])

    def test_a_call_coa_placed_tells_nothing(self):
        res, out, _ = self.settle({"status": "missed"})
        self.assertTrue(out["settled"])
        self.assertFalse(out["told"])
        self.assertEqual(self.inbox(), [])

    def test_no_answer_from_versavoice_ai_settles_nothing(self):
        res, out, _ = self.settle(None)
        self.assertNotEqual(res.exit_code, 0)
        self.assertEqual(out["code"], "vv_unreachable")
        self.assertEqual(self.inbox(), [])

    def test_an_agent_cannot_run_it(self):
        res, out, asked = self.settle({"status": "missed", "origin": "pu"}, caller="coa")
        self.assertNotEqual(res.exit_code, 0)
        asked.assert_not_called()
        self.assertEqual(self.inbox(), [])


class TestTheNotice(unittest.TestCase):
    def test_a_notice_with_an_id_is_stored_once(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            db = os.path.join(tmp, "messages.db")
            conn = sqlite3.connect(db)
            conn.execute("CREATE TABLE messages (id INTEGER PRIMARY KEY, direction TEXT, from_user_id TEXT, "
                         "to_user_id TEXT, display_name TEXT, message_id TEXT, text TEXT, mode TEXT, "
                         "status TEXT, channel TEXT)")
            conn.commit()
            conn.close()
            self.assertTrue(decision_notices.deliver(db, "coa", "first", message_id="int_call_x"))
            self.assertTrue(decision_notices.deliver(db, "coa", "again", message_id="int_call_x"))
            self.assertTrue(decision_notices.deliver(db, "coa", "no id"))
            self.assertTrue(decision_notices.deliver(db, "coa", "no id"))
            conn = sqlite3.connect(db)
            texts = [row[0] for row in conn.execute("SELECT text FROM messages ORDER BY id")]
            conn.close()
            self.assertEqual(texts, ["first", "no id", "no id"])


class TestWhatTheMachineSays(unittest.TestCase):
    def test_the_machine_says_that_it_answers_a_call_from_the_app(self):
        with patch.object(agictl_cli, "_vv_live_call_state", side_effect=RuntimeError), \
                patch.object(agictl_cli, "_vv_live_call_blocked", return_value=None):
            state = agictl_cli._vv_machine_state()
        self.assertIs(state["appCalls"], True)


if __name__ == "__main__":
    unittest.main()
