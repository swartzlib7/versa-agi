"""agictl live call surfaces: model live-call, message calls, hidden call-bridge guard."""

from __future__ import annotations

# This module needs click. An interpreter without it skips the whole module with that
# reason instead of failing to load; the agictl interpreter has it and runs it. run_tests.py
# checks that every test passes on at least one interpreter.
import importlib.util as _importlib_util
import unittest as _unittest

if _importlib_util.find_spec("click") is None:
    raise _unittest.SkipTest("click is not installed in this interpreter; "
                             "the agictl interpreter runs this module")

import configparser
import json
import os
import sys
import tempfile
import textwrap
import unittest
from unittest.mock import patch

from click.testing import CliRunner

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)
sys.path.insert(0, os.path.join(CORE_INFRA, "agictl"))

import agictl.cli as agictl_cli  # noqa: E402
import call_log_store  # noqa: E402
import live_call_config  # noqa: E402

MODELS_INI = textwrap.dedent("""
    [catalog]
    gemini-3.7-flash = cloud|google|true|true|0|1048576|balanced|text,image,audio,video|text|true|Gemini 3.7 Flash
    grok-4.6         = cloud|xai|true|true|0|500000|reasoning|text,image|text|true|Grok 4.6
    gpt-5.6-luna     = cloud|openai|true|true|0|1050000|fast|text,image|text|true|GPT-5.6 Luna

    [catalog_live_call]
    gemini-3.7-flash = true
    grok-4.6         = true

    [catalog_live_call_custom]
""")


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.models = os.path.join(self.tmp.name, "models.ini")
        with open(self.models, "w") as f:
            f.write(MODELS_INI)
        self.messages = os.path.join(self.tmp.name, "messages.db")
        self.runner = CliRunner()
        self._patches = [
            patch.object(agictl_cli, "_MODELS_INI_PATHS", [self.models]),
            patch.object(agictl_cli, "messages_db", self.messages),
            patch.dict(os.environ, {"VERSA_MODELS_INI": self.models}),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in reversed(self._patches):
            p.stop()
        self.tmp.cleanup()

    def invoke(self, args, env=None, stdin=None):
        clean = {k: v for k, v in os.environ.items() if k not in ("AGICTL_AGENT_USER", "VERSA_CALL_BRIDGE")}
        clean.update(env or {})
        with patch.dict(os.environ, clean, clear=True):
            return self.runner.invoke(agictl_cli.cli, args, input=stdin)

    def site_section(self):
        cfg = configparser.ConfigParser(delimiters=("=",), strict=False)
        cfg.optionxform = str
        cfg.read(self.models)
        return dict(cfg.items("catalog_live_call_custom")) if cfg.has_section("catalog_live_call_custom") else {}


class TestModelLiveCall(_Base):
    def test_set_and_unset_write_site_layer(self):
        res = self.invoke(["model", "live-call", "set", "gpt-5.6-luna"])
        self.assertEqual(res.exit_code, 0, res.output)
        self.assertEqual(self.site_section(), {"gpt-5.6-luna": "true"})

        res = self.invoke(["model", "live-call", "unset", "grok-4.6"])
        self.assertEqual(res.exit_code, 0, res.output)
        payload = json.loads(res.output.strip().splitlines()[-1])
        self.assertEqual(payload["effective"], ["gemini-3.7-flash", "gpt-5.6-luna"])

        res = self.invoke(["model", "live-call", "set", "grok-4.6"])
        self.assertEqual(res.exit_code, 0, res.output)
        self.assertEqual(self.site_section(), {"gpt-5.6-luna": "true"})

    def test_agents_cannot_change_the_list(self):
        res = self.invoke(["model", "live-call", "set", "gpt-5.6-luna"], env={"AGICTL_AGENT_USER": "coa"})
        self.assertNotEqual(res.exit_code, 0)
        self.assertIn("Primary User", res.output)
        self.assertEqual(self.site_section(), {})

    def test_unknown_key_refused(self):
        res = self.invoke(["model", "live-call", "set", "nope-1"])
        self.assertNotEqual(res.exit_code, 0)
        self.assertIn("not in the live catalog", res.output)


class TestUseCallModel(_Base):
    """`agictl model live-call use`: the Primary User, root or COA chooses the call model."""

    def setUp(self):
        super().setUp()
        self.setup_ini = os.path.join(self.tmp.name, "setup.ini")
        with open(self.setup_ini, "w") as f:
            f.write("[features]\nlive_call=true\n\n[live_call]\ncall_model=gemini-3.7-flash\n"
                    "reasoning_effort=medium\n")

        def write(section, key, value):
            agictl_cli._update_ini_key(self.setup_ini, section, key, value)
            return True, ""

        self.keyed = {"google", "xai", "openai"}
        extra = [
            patch.object(live_call_config, "_setup_paths", lambda setup_ini: [setup_ini or self.setup_ini]),
            patch.object(live_call_config, "default_key_check", lambda slug: slug in self.keyed),
            patch.object(agictl_cli, "_write_setup_ini_value", side_effect=write),
        ]
        # selectable_call_models and evaluate_gate bind default_key_check as a default argument.
        extra.append(patch.object(live_call_config.selectable_call_models, "__kwdefaults__",
                                  {**live_call_config.selectable_call_models.__kwdefaults__,
                                   "key_check": lambda slug: slug in self.keyed}))
        extra.append(patch.object(live_call_config.evaluate_gate, "__kwdefaults__",
                                  {**live_call_config.evaluate_gate.__kwdefaults__,
                                   "key_check": lambda slug: slug in self.keyed}))
        for p in extra:
            p.start()
        self._patches.extend(extra)

    def stored(self, key):
        return live_call_config._setup_value("live_call", key, "", self.setup_ini)

    def payload(self, res):
        return json.loads(res.output[res.output.index("{"):])

    def test_coa_changes_the_call_model(self):
        res = self.invoke(["model", "live-call", "use", "grok-4.6"], env={"AGICTL_AGENT_USER": "coa"})
        self.assertEqual(res.exit_code, 0, res.output)
        out = self.payload(res)
        self.assertEqual(out["changed"]["call_model"]["was"], "gemini-3.7-flash")
        self.assertEqual(out["changed"]["call_model"]["now"], "grok-4.6")
        self.assertIn("Grok 4.6", out["changed"]["call_model"]["display"])
        self.assertIn("next cycle", out["applies"])
        self.assertEqual(self.stored("call_model"), "grok-4.6")

    def test_primary_user_changes_model_and_reasoning_together(self):
        res = self.invoke(["model", "live-call", "use", "grok-4.6", "--reasoning", "low"])
        self.assertEqual(res.exit_code, 0, res.output)
        self.assertEqual(self.stored("call_model"), "grok-4.6")
        self.assertEqual(self.stored("reasoning_effort"), "low")
        self.assertEqual(self.payload(res)["settings"]["reasoning_effort"], "low")

    def test_reasoning_alone(self):
        res = self.invoke(["model", "live-call", "use", "--reasoning", "high"], env={"AGICTL_AGENT_USER": "coa"})
        self.assertEqual(res.exit_code, 0, res.output)
        self.assertEqual(self.stored("call_model"), "gemini-3.7-flash")
        self.assertEqual(self.payload(res)["changed"], {"reasoning_effort": {"was": "medium", "now": "high"}})

    def test_sub_agents_are_refused(self):
        res = self.invoke(["model", "live-call", "use", "grok-4.6"], env={"AGICTL_AGENT_USER": "web-dev"})
        self.assertNotEqual(res.exit_code, 0)
        self.assertIn("Only the Primary User or COA", res.output)
        self.assertEqual(self.stored("call_model"), "gemini-3.7-flash")

    def test_a_model_that_is_not_call_capable_is_refused(self):
        res = self.invoke(["model", "live-call", "use", "gpt-5.6-luna"], env={"AGICTL_AGENT_USER": "coa"})
        self.assertNotEqual(res.exit_code, 0)
        self.assertIn("not a call-capable model", res.output)
        self.assertEqual(self.stored("call_model"), "gemini-3.7-flash")

    def test_a_model_whose_provider_has_no_key_is_refused(self):
        self.keyed.discard("xai")
        res = self.invoke(["model", "live-call", "use", "grok-4.6"], env={"AGICTL_AGENT_USER": "coa"})
        self.assertNotEqual(res.exit_code, 0)
        self.assertIn("its provider has no API key", res.output)
        self.assertEqual(self.payload(res)["selectable"], ["gemini-3.7-flash"])

    def test_nothing_given(self):
        res = self.invoke(["model", "live-call", "use"])
        self.assertNotEqual(res.exit_code, 0)
        self.assertIn("Give a call model key", res.output)

    def test_coa_still_cannot_mark_a_model_call_capable(self):
        res = self.invoke(["model", "live-call", "set", "gpt-5.6-luna"], env={"AGICTL_AGENT_USER": "coa"})
        self.assertNotEqual(res.exit_code, 0)

    def test_list_names_the_order_and_the_suggested_model(self):
        res = self.invoke(["model", "live-call", "list"])
        self.assertEqual(res.exit_code, 0, res.output)
        out = self.payload(res)
        self.assertEqual(out["order"], ["gemini-3.7-flash", "grok-4.6"])
        self.assertEqual(out["suggested"], "gemini-3.7-flash")
        self.assertEqual(out["settings"]["reasoning_effort"], "medium")


class TestCallsRead(_Base):
    def setUp(self):
        super().setUp()
        call_log_store.insert_attempt(self.messages, call_id="call_1", agent_name="coa", status="calling",
                                      reason="Blocked task")
        call_log_store.update_call(
            self.messages, "call_1", status="ended", close_reason="remote_hangup", voice_seconds=42,
            transcript_json=[{"speaker": "pu", "text": "Move it to Thursday."},
                             {"speaker": "assistant", "text": "Done — Thursday."}],
            delegations_json=[{"delegation_id": "item_1", "tools": ["agictl_task"]}],
        )

    def test_list_and_show_for_coa(self):
        res = self.invoke(["message", "calls", "list"], env={"AGICTL_AGENT_USER": "coa"})
        self.assertEqual(res.exit_code, 0, res.output)
        rows = json.loads(res.output)
        self.assertEqual(rows[0]["call_id"], "call_1")
        self.assertEqual(rows[0]["voice_seconds"], 42)

        res = self.invoke(["message", "calls", "show", "call_1"], env={"AGICTL_AGENT_USER": "coa"})
        self.assertEqual(res.exit_code, 0, res.output)
        shown = json.loads(res.output)
        self.assertEqual(shown["transcript"], "PU: Move it to Thursday.\nCOA: Done — Thursday.")
        self.assertEqual(shown["delegations"][0]["tools"], ["agictl_task"])

    def test_sub_agent_refused(self):
        res = self.invoke(["message", "calls", "list"], env={"AGICTL_AGENT_USER": "agi-web-dev"})
        self.assertNotEqual(res.exit_code, 0)
        self.assertIn("COA only", res.output)


class TestCallLanguage(_Base):
    """LVC-43: COA keeps the language a person chose on a call, on their VersaVoice profile."""

    def setUp(self):
        super().setUp()
        call_log_store.insert_attempt(self.messages, call_id="call_5", agent_name="coa", status="ended",
                                      reason="x", callee_uid="uid_ashok")
        conf = os.path.join(self.tmp.name, "coa_config.json")
        with open(conf, "w") as f:
            json.dump({"versavoice": {"api_token": "tok", "sub_account_id": "sub_1"}}, f)
        self.env = {"AGICTL_AGENT_USER": "coa", "AGICTL_CONFIG": conf}

    def test_saved_through_versavoice_for_the_callee(self):
        import comms
        with patch.object(comms, "call_language", return_value={"success": True, "data": {}}) as sent:
            res = self.invoke(["message", "calls", "language", "call_5", "AF"], env=self.env)
        self.assertEqual(res.exit_code, 0, res.output)
        out = json.loads(res.output.strip().splitlines()[-1])
        self.assertEqual(out["call_language"], "af")
        self.assertIn("VersaVoice profile", out["note"])
        sent.assert_called_once_with("tok", "sub_1", "call_5", "af", callee_uid="uid_ashok")

    def test_not_a_language_is_refused_before_anything_is_sent(self):
        import comms
        with patch.object(comms, "call_language") as sent:
            for bad in ("english", "pt-BR", "x", "a1"):
                res = self.invoke(["message", "calls", "language", "call_5", bad], env=self.env)
                self.assertNotEqual(res.exit_code, 0, bad)
        sent.assert_not_called()

    def test_versavoice_refusal_is_shown(self):
        import comms
        with patch.object(comms, "call_language", return_value={
                "success": False, "message": "Only a call the person was on can set their call language."}):
            res = self.invoke(["message", "calls", "language", "call_5", "en"], env=self.env)
        self.assertNotEqual(res.exit_code, 0)
        self.assertIn("Only a call the person was on", res.output)

    def test_unknown_call_and_sub_agents(self):
        res = self.invoke(["message", "calls", "language", "call_404", "en"], env=self.env)
        self.assertNotEqual(res.exit_code, 0)
        self.assertIn("not found", res.output)
        res = self.invoke(["message", "calls", "language", "call_5", "en"],
                          env={"AGICTL_AGENT_USER": "agi-web-dev"})
        self.assertNotEqual(res.exit_code, 0)
        self.assertIn("COA only", res.output)


class TestBridgeGuard(_Base):
    def test_refused_without_harness_marker(self):
        for env in ({"AGICTL_AGENT_USER": "coa"}, {"VERSA_CALL_BRIDGE": "harness"},
                    {"AGICTL_AGENT_USER": "agi-web-dev", "VERSA_CALL_BRIDGE": "harness"}):
            res = self.invoke(["message", "call-bridge", "open", "--reason", "x"], env=env)
            self.assertNotEqual(res.exit_code, 0)
            self.assertIn("no terminal command", res.output)

    def test_summary_saved_by_harness_bridge(self):
        call_log_store.insert_attempt(self.messages, call_id="call_9", agent_name="coa",
                                      status="calling", reason="x")
        env = {"AGICTL_AGENT_USER": "coa", "VERSA_CALL_BRIDGE": "harness"}
        res = self.invoke(["message", "call-bridge", "summary", "call_9"], env=env,
                          stdin="Discussed task 12;\n QA moved to Friday.")
        self.assertEqual(res.exit_code, 0, res.output)
        self.assertEqual(call_log_store.get_call(self.messages, "call_9")["summary"],
                         "Discussed task 12; QA moved to Friday.")
        res = self.invoke(["message", "call-bridge", "summary", "call_9"],
                          env={"AGICTL_AGENT_USER": "coa"}, stdin="forged")
        self.assertNotEqual(res.exit_code, 0)

    def test_status_reads_callee_call_document(self):
        call_log_store.insert_attempt(self.messages, call_id="call_7", agent_name="coa", status="live",
                                      reason="x", callee_uid="uid_ashok")
        conf = os.path.join(self.tmp.name, "coa_config.json")
        with open(conf, "w") as f:
            json.dump({"versavoice": {"api_token": "tok", "sub_account_id": "sub_1"}}, f)
        env = {"AGICTL_AGENT_USER": "coa", "VERSA_CALL_BRIDGE": "harness", "AGICTL_CONFIG": conf}
        import comms
        with patch.object(comms, "call_status",
                          return_value={"success": True, "data": {"status": "ended"}}) as read:
            res = self.invoke(["message", "call-bridge", "status", "call_7"], env=env)
        self.assertEqual(res.exit_code, 0, res.output)
        self.assertEqual(json.loads(res.output.strip().splitlines()[-1])["status"], "ended")
        read.assert_called_once_with("tok", "sub_1", "call_7", callee_uid="uid_ashok")
        self.assertEqual(call_log_store.get_call(self.messages, "call_7")["status"], "live")

    def _bridge_env(self):
        conf = os.path.join(self.tmp.name, "coa_config.json")
        with open(conf, "w") as f:
            json.dump({"versavoice": {"api_token": "tok", "sub_account_id": "sub_1"}}, f)
        return {"AGICTL_AGENT_USER": "coa", "VERSA_CALL_BRIDGE": "harness", "AGICTL_CONFIG": conf}

    def _ready_gate(self):
        settings = live_call_config.LiveCallSettings(
            enabled=True, call_model="gemini-3.7-flash", voice_model="gpt-live-1",
            max_minutes=15, join_timeout_seconds=45)
        return patch.object(
            live_call_config, "evaluate_gate",
            return_value=live_call_config.GateResult(
                ok=True, settings=settings, call_model="gemini-3.7-flash"))

    def test_end_records_local_row_when_versavoice_update_fails(self):
        call_log_store.insert_attempt(
            self.messages, call_id="call_z", agent_name="coa", status="live",
            reason="x", callee_uid="uid_alex")
        call_log_store.update_call(
            self.messages, "call_z",
            transcript_json=[{"speaker": "pu", "text": "hello"}])
        import comms
        with patch.object(comms, "call_update", return_value={"success": False, "error": "unavailable"}):
            res = self.invoke(
                ["message", "call-bridge", "end", "call_z", "--status", "ended",
                 "--close-reason", "connection_lost", "--voice-seconds", "117"],
                env=self._bridge_env())
        self.assertNotEqual(res.exit_code, 0)
        payload = json.loads(res.output.strip().splitlines()[-1])
        self.assertFalse(payload["success"])
        self.assertEqual(payload["code"], "vv_close_failed")
        row = call_log_store.get_call(self.messages, "call_z")
        self.assertEqual(row["status"], "ended")
        self.assertEqual(row["close_reason"], "connection_lost")
        self.assertEqual(row["voice_seconds"], 117)
        self.assertEqual(row["transcript"][0]["text"], "hello")
        with patch.object(comms, "call_update", return_value=None):
            res = self.invoke(
                ["message", "call-bridge", "end", "call_z", "--status", "ended",
                 "--close-reason", "connection_lost"],
                env=self._bridge_env())
        self.assertNotEqual(res.exit_code, 0)
        self.assertEqual(call_log_store.get_call(self.messages, "call_z")["transcript"][0]["text"], "hello")

    def test_end_succeeds_when_versavoice_update_succeeds(self):
        call_log_store.insert_attempt(
            self.messages, call_id="call_ok", agent_name="coa", status="live", reason="x")
        import comms
        with patch.object(comms, "call_update", return_value={"success": True, "data": {}}) as put:
            res = self.invoke(
                ["message", "call-bridge", "end", "call_ok", "--status", "ended",
                 "--close-reason", "phone_ended"],
                env=self._bridge_env())
        self.assertEqual(res.exit_code, 0, res.output)
        self.assertEqual(call_log_store.get_call(self.messages, "call_ok")["status"], "ended")
        put.assert_called_once()

    def test_busy_open_closes_finished_local_call_and_posts_again(self):
        call_log_store.insert_attempt(
            self.messages, call_id="call_old", agent_name="coa", status="ended",
            reason="earlier", close_reason="connection_lost", callee_uid="uid_alex")
        call_log_store.update_call(self.messages, "call_old", voice_seconds=117)
        import comms
        posts = []

        def open_side(*args, **kwargs):
            posts.append(args)
            if len(posts) == 1:
                return {"success": False, "error": "busy",
                        "message": "A call is already in progress."}
            return {"success": True, "data": {
                "callId": "call_new", "status": "calling", "calleeUid": "",
                "puUid": "pu_1", "channelId": "ch",
            }}

        with self._ready_gate(), \
                patch.object(comms, "call_open", side_effect=open_side), \
                patch.object(comms, "call_status",
                             return_value={"success": True, "data": {"status": "live"}}) as status, \
                patch.object(comms, "call_update",
                             return_value={"success": True, "data": {}}) as put:
            res = self.invoke(
                ["message", "call-bridge", "open", "--reason", "check in"],
                env=self._bridge_env())
        self.assertEqual(res.exit_code, 0, res.output)
        self.assertEqual(len(posts), 2)
        status.assert_called_once_with("tok", "sub_1", "call_old", callee_uid="uid_alex")
        put.assert_called_once_with(
            "tok", "sub_1", "call_old", callee_uid="uid_alex",
            status="ended", closeReason="connection_lost", durationSeconds=117)
        self.assertEqual(call_log_store.get_call(self.messages, "call_new")["status"], "calling")
        self.assertEqual(call_log_store.get_call(self.messages, "call_old")["status"], "ended")

    def test_busy_open_leaves_a_live_local_row(self):
        call_log_store.insert_attempt(
            self.messages, call_id="call_live", agent_name="coa", status="live", reason="x")
        import comms
        with self._ready_gate(), \
                patch.object(comms, "call_open",
                             return_value={"success": False, "error": "busy",
                                           "message": "A call is already in progress."}) as opened, \
                patch.object(comms, "call_update") as put:
            res = self.invoke(
                ["message", "call-bridge", "open", "--reason", "again"],
                env=self._bridge_env())
        self.assertNotEqual(res.exit_code, 0)
        self.assertIn("already in progress", res.output)
        opened.assert_not_called()
        put.assert_not_called()
        self.assertEqual(call_log_store.get_call(self.messages, "call_live")["status"], "live")

    def test_bridge_hidden_from_help(self):
        res = self.invoke(["message", "--help"])
        self.assertNotIn("call-bridge", res.output)
        self.assertIn("calls", res.output)


if __name__ == "__main__":
    unittest.main()
