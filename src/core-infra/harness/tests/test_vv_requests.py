"""Requests from the VersaVoice app, applied on the machine (state_realtime_link.md §3.3, RL-23)."""

from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import unittest
import unittest.mock

CORE_INFRA = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_spec = importlib.util.spec_from_file_location(
    "vv_requests_under_test", os.path.join(CORE_INFRA, "agictl", "vv_requests.py"))
vv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vv)

AGENTS = {"coa": {"protected": True}, "clerk": {"protected": False}}

NEEDS_CLICK = unittest.skipUnless(
    importlib.util.find_spec("click"),
    "click is not installed in this interpreter; the agictl interpreter runs this test")


def _cli():
    """agictl's command module, loadable whichever test ran before this one."""
    import sys
    for folder in (os.path.join(CORE_INFRA, "agictl"), CORE_INFRA):
        if folder not in sys.path:
            sys.path.insert(0, folder)
    import agictl.cli as cli
    return cli


def req(rid, kind, age=5, **more):
    return {"id": rid, "kind": kind, "ageSeconds": age, **more}


class TestKindToCommand(unittest.TestCase):
    def test_each_agent_kind_is_one_fixed_command(self):
        for kind, argv in (("agent_approve", ["agent", "approve", "clerk"]),
                           ("agent_activate", ["agent", "activate", "clerk"]),
                           ("agent_halt", ["agent", "kill", "clerk"]),
                           ("agent_chat_close", ["agent", "chat-close", "clerk"]),
                           ("agent_remove_confirm", ["agent", "confirm-remove", "clerk"]),
                           ("agent_remove_cancel", ["agent", "cancel-remove", "clerk"])):
            self.assertEqual(vv.commands_for(req("r", kind, agent="clerk"), AGENTS), ([argv], ""), kind)

    def test_external_comms_is_set_on_or_off_never_flipped(self):
        """RL-38: the request carries the value; the command sets it."""
        on = vv.commands_for(req("r", "agent_comms", agent="clerk", value=True), AGENTS)
        off = vv.commands_for(req("r", "agent_comms", agent="clerk", value=False), AGENTS)
        self.assertEqual(on, ([["agent", "toggle-comms", "clerk", "--on"]], ""))
        self.assertEqual(off, ([["agent", "toggle-comms", "clerk", "--off"]], ""))

    def test_external_comms_refusals(self):
        for request, why in (
                (req("r", "agent_comms", agent="coa", value=False), "always has External Comms"),
                (req("r", "agent_comms", agent="nobody", value=True), "no agent of that name"),
                (req("r", "agent_comms", agent="clerk", value="yes"), "on or off only"),
                (req("r", "agent_comms", agent="clerk"), "on or off only")):
            commands, text = vv.commands_for(request, AGENTS)
            self.assertIsNone(commands, request)
            self.assertIn(why, text)

    def test_the_machine_lists_the_external_comms_kind(self):
        self.assertIn("agent_comms", vv.KINDS)

    def test_live_call_is_not_switched_on_where_it_cannot_run(self):
        # Live Call needs a call model on the machine, and something calls can run on.
        on = req("r", "setting", setting="features.live_call", value=True)
        off = req("r", "setting", setting="features.live_call", value=False)
        commands, why = vv.commands_for(on, AGENTS, "no call model set ([live_call] call_model)")
        self.assertIsNone(commands)
        self.assertIn("no call model set", why)
        self.assertEqual(vv.commands_for(off, AGENTS, "no key")[0],
                         [["system", "config", "set-ini", "features", "live_call", "false"]])
        self.assertEqual(vv.commands_for(on, AGENTS, "")[0],
                         [["system", "config", "set-ini", "features", "live_call", "true"]])

    def test_being_off_is_not_a_reason_live_call_cannot_run(self):
        self.assertEqual(vv.live_call_blocked(["Live Call is off ([features] live_call)"]), "")
        self.assertEqual(
            vv.live_call_blocked(["Live Call is off ([features] live_call)",
                                  "VersaVoice AI is not offered to this account yet",
                                  "OpenAI provider has no API key (GPT-Live)",
                                  "no call model set ([live_call] call_model)"]),
            "VersaVoice AI is not offered to this account yet; OpenAI provider has no API key (GPT-Live); "
            "no call model set ([live_call] call_model)")

    def test_the_gates_own_words_for_off_are_the_ones_left_out(self):
        import live_call_config as lcc
        off = lcc.LiveCallSettings(enabled=False, call_model="", voice_model="gpt-live-1.2",
                                   max_minutes=25, join_timeout_seconds=45)
        reasons = lcc.evaluate_gate("coa", settings=off, catalog={}, key_check=lambda slug: False,
                                    offer=lcc.VoiceOffer(False)).reasons
        self.assertTrue(any(r.startswith("Live Call is off") for r in reasons))
        self.assertEqual(vv.live_call_blocked(reasons),
                         "VersaVoice AI is not offered to this account yet; "
                         "OpenAI provider has no API key (GPT-Live); no call model set ([live_call] call_model)")

    def test_what_calls_run_on_is_one_of_the_two(self):
        import live_call_config as lcc
        self.assertEqual(set(vv.VOICE_ROUTES), set(lcc.VOICE_ROUTES))
        for route in vv.VOICE_ROUTES:
            self.assertTrue(lcc.validate_setting("live_call", "voice_route", route)[0])
            self.assertEqual(
                vv.commands_for(req("r", "setting", setting="live_call.voice_route", value=route), AGENTS)[0],
                [["system", "config", "set-ini", "live_call", "voice_route", route]])
        for value in ("google", "OpenAI", "", True, 1, None, ["openai"]):
            commands, why = vv.commands_for(req("r", "setting", setting="live_call.voice_route", value=value), AGENTS)
            self.assertIsNone(commands, value)
            self.assertEqual(why, "That value does not fit this setting.")

    def test_one_that_cannot_be_used_here_is_not_chosen(self):
        routes = {"versavoice": "", "openai": "Calls cannot run on your own OpenAI key on this machine: "
                                              "OpenAI provider has no API key."}
        commands, why = vv.commands_for(
            req("r", "setting", setting="live_call.voice_route", value="openai"), AGENTS, "", routes)
        self.assertIsNone(commands)
        self.assertEqual(why, routes["openai"])
        self.assertEqual(vv.commands_for(
            req("r", "setting", setting="live_call.voice_route", value="versavoice"), AGENTS, "", routes)[0],
            [["system", "config", "set-ini", "live_call", "voice_route", "versavoice"]])
        # Not known what can be used (the routes could not be read): the machine's own check decides.
        self.assertIsNotNone(vv.commands_for(
            req("r", "setting", setting="live_call.voice_route", value="openai"), AGENTS, "", None)[0])

    def test_apply_refuses_one_that_cannot_be_used_and_runs_nothing(self):
        ran = []
        routes = {"versavoice": "Calls cannot run on VersaVoice AI on this machine: not offered to this account yet.",
                  "openai": ""}
        with tempfile.TemporaryDirectory() as folder:
            out = vv.apply([dict(req("r1", "setting", setting="live_call.voice_route", value="versavoice"),
                                 ageSeconds=5),
                            dict(req("r2", "setting", setting="live_call.voice_route", value="openai"),
                                 ageSeconds=5)],
                           AGENTS, lambda argv: (ran.append(argv), (True, ""))[1],
                           os.path.join(folder, "done"), voice_routes=routes)
        self.assertEqual([(o["id"], o["status"]) for o in out], [("r1", "failed"), ("r2", "done")])
        self.assertEqual(out[0]["message"], routes["versavoice"])
        self.assertEqual(ran, [["system", "config", "set-ini", "live_call", "voice_route", "openai"]])

    @NEEDS_CLICK
    def test_the_reasons_the_machine_gives_for_each(self):
        cli = _cli()
        import live_call_config as lcc
        settings = lcc.LiveCallSettings(enabled=True, call_model="m", voice_model="gpt-live-1.2",
                                        max_minutes=25, join_timeout_seconds=45)
        for offered, keyed, expected in (
                (True, True, {"versavoice": "", "openai": ""}),
                (False, False, {
                    "versavoice": "Calls cannot run on VersaVoice AI on this machine: "
                                  "not offered to this account yet.",
                    "openai": "Calls cannot run on your own OpenAI key on this machine: "
                              "OpenAI provider has no API key."})):
            routing = lcc.voice_routing(settings, offer=lcc.VoiceOffer(offered), key_check=lambda slug: keyed)
            with unittest.mock.patch.object(lcc, "voice_routing", return_value=routing):
                self.assertEqual(cli._vv_voice_routes(), expected)
        with unittest.mock.patch.object(lcc, "voice_routing", side_effect=OSError("x")):
            self.assertIsNone(cli._vv_voice_routes())

    def test_chat_listening_takes_only_the_values_agitop_offers(self):
        import agent_limits
        self.assertEqual(vv.LISTEN_MINUTES, agent_limits.LISTEN_MINUTES_CHOICES)
        commands, why = vv.commands_for(
            req("r", "setting", setting="live_chat.idle_minutes", value=7), AGENTS)
        self.assertIsNone(commands)
        self.assertIn("does not fit", why)

    def test_disable_only_deactivates_and_is_refused_for_a_protected_agent(self):
        # Halt is the hard stop; disable lets the running cycle finish.
        self.assertEqual(vv.commands_for(req("r", "agent_disable", agent="clerk"), AGENTS)[0],
                         [["agent", "deactivate", "clerk"]])
        commands, why = vv.commands_for(req("r", "agent_disable", agent="coa"), AGENTS)
        self.assertIsNone(commands)
        self.assertIn("Switch Lifeline off", why)

    def test_an_agent_that_is_not_in_the_registry_is_refused(self):
        for name in ("ghost", "clerk; rm -rf /", "../coa", "", None, 7, ["clerk"]):
            commands, why = vv.commands_for(req("r", "agent_halt", agent=name), AGENTS)
            self.assertIsNone(commands, name)
            self.assertIn("no agent of that name", why)

    def test_lifeline_takes_on_or_off_only(self):
        self.assertEqual(vv.commands_for(req("r", "lifeline", value=False), AGENTS)[0], [["system", "lifeline", "off"]])
        self.assertEqual(vv.commands_for(req("r", "lifeline", value=True), AGENTS)[0], [["system", "lifeline", "on"]])
        for value in ("off", 0, None):
            self.assertIsNone(vv.commands_for(req("r", "lifeline", value=value), AGENTS)[0])

    def test_ide_mode_is_turned_on_or_off_for_coa_and_nothing_else(self):
        """state_coa_ide_mode.md §3.3: one fixed command each way, always for COA."""
        self.assertEqual(vv.commands_for(req("r", "ide", value=True), AGENTS), ([["agent", "ide", "on", "coa"]], ""))
        self.assertEqual(vv.commands_for(req("r", "ide", value=False), AGENTS),
                         ([["agent", "ide", "off", "coa"]], ""))
        # A name sent along is not used: nothing typed in the app reaches a command.
        self.assertEqual(vv.commands_for(req("r", "ide", value=True, agent="clerk; rm -rf /"), AGENTS)[0],
                         [["agent", "ide", "on", "coa"]])
        for value in ("on", 1, 0, None):
            commands, why = vv.commands_for(req("r", "ide", value=value), AGENTS)
            self.assertIsNone(commands, value)
            self.assertIn("on or off only", why)

    def test_coa_is_named_as_the_registry_names_it(self):
        import sys
        sys.path.insert(0, CORE_INFRA)
        import agent_paths
        self.assertEqual(vv.COA_AGENT, agent_paths.COA)

    def test_turning_ide_mode_on_is_given_the_time_it_can_take(self):
        self.assertEqual(vv.command_seconds(["agent", "ide", "on", "coa"]), vv.IDE_ON_SECONDS)
        self.assertGreater(vv.IDE_ON_SECONDS, 180 + 20, "Lifeline's three minutes for the session file, and the login try")
        for argv in (["agent", "ide", "off", "coa"], ["system", "lifeline", "on"], ["agent", "kill", "clerk"], []):
            self.assertEqual(vv.command_seconds(argv), vv.COMMAND_SECONDS, argv)
        with open(os.path.join(CORE_INFRA, "agictl", "cli.py"), encoding="utf-8") as handle:
            source = handle.read()
        runner = source[source.index("def _vv_run_request_command("):source.index("def _vv_apply_app_requests_as_root(")]
        self.assertIn("timeout=vv_requests.command_seconds(argv)", runner)
        # The sync waits longer for the whole batch than one command may take.
        self.assertIn("timeout=900", source[source.index("def _vv_apply_app_requests("):source.index("def quote_request_id(")])

    def test_the_settings_list_is_exactly_these(self):
        self.assertEqual(set(vv.SETTINGS), {
            "features.live_link", "features.live_call", "live_chat.idle_minutes",
            "versavoice.sync_interval", "live_call.max_minutes", "live_call.calls_per_cycle",
            "live_call.voice_route",
        })

    def test_live_call_values_match_what_the_machine_accepts(self):
        import live_call_config as lcc
        self.assertEqual(vv.CALL_MINUTES, lcc.MAX_MINUTES_CHOICES)
        self.assertEqual(vv.CALLS_PER_CYCLE, lcc.CALLS_PER_CYCLE_RANGE)
        for minutes in vv.CALL_MINUTES:
            self.assertTrue(lcc.validate_setting("live_call", "max_minutes", str(minutes))[0])
        for count in range(vv.CALLS_PER_CYCLE[0], vv.CALLS_PER_CYCLE[1] + 1):
            self.assertTrue(lcc.validate_setting("live_call", "calls_per_cycle", str(count))[0])

    def test_the_machine_sends_up_the_two_live_call_values(self):
        with open(os.path.join(CORE_INFRA, "agictl", "cli.py"), encoding="utf-8") as handle:
            source = handle.read()
        block = source[source.index("def _vv_machine_state("):source.index("def _vv_live_call_blocked(")]
        self.assertIn('"live_call.max_minutes": int(call.max_minutes)', block)
        self.assertIn('"live_call.calls_per_cycle": int(call.calls_per_cycle)', block)

    @NEEDS_CLICK
    def test_the_machine_sends_up_what_calls_run_on(self):
        cli = _cli()
        import live_call_config as lcc
        settings = lcc.LiveCallSettings(enabled=True, call_model="m", voice_model="gpt-live-1.2",
                                        max_minutes=25, join_timeout_seconds=45, voice_route="openai")
        routing = lcc.voice_routing(
            settings, offer=lcc.VoiceOffer(True, "", "gemini-live-1", "Gemini Live 1", (), 1),
            key_check=lambda slug: False)
        with unittest.mock.patch.object(lcc, "read_settings", return_value=settings), \
                unittest.mock.patch.object(lcc, "voice_routing", return_value=routing):
            sent_settings, sent_voice = cli._vv_live_call_state()
        self.assertEqual(sent_settings, {"live_call.max_minutes": 25, "live_call.calls_per_cycle": 5,
                                         "live_call.voice_route": "openai"})
        with open(os.path.join(CORE_INFRA, "agictl", "cli.py"), encoding="utf-8") as handle:
            source = handle.read()
        block = source[source.index("def _vv_machine_state("):source.index("def _vv_live_call_state(")]
        self.assertIn("call_settings, call_voice = _vv_live_call_state()", block)
        self.assertIn('state["liveCallVoice"] = call_voice', block)
        self.assertEqual(sent_voice, {
            "route": "versavoice",
            "routes": {"versavoice": {"usable": True, "reason": "", "model": "gemini-live-1",
                                      "modelName": "Gemini Live 1"},
                       "openai": {"usable": False, "reason": "no_key", "model": "gpt-live-1.2",
                                  "modelName": "GPT-Live 1.2"}},
        })

    def test_only_the_listed_settings_with_values_that_fit(self):
        good = (("features.live_link", True, ["features", "live_link", "true"]),
                ("features.live_call", False, ["features", "live_call", "false"]),
                ("live_chat.idle_minutes", 0, ["live_chat", "idle_minutes", "0"]),
                ("live_chat.idle_minutes", 15, ["live_chat", "idle_minutes", "15"]),
                ("versavoice.sync_interval", "6hr", ["versavoice", "sync_interval", "6hr"]),
                ("versavoice.sync_interval", "off", ["versavoice", "sync_interval", "off"]),
                ("live_call.max_minutes", 5, ["live_call", "max_minutes", "5"]),
                ("live_call.max_minutes", 60, ["live_call", "max_minutes", "60"]),
                ("live_call.calls_per_cycle", 1, ["live_call", "calls_per_cycle", "1"]),
                ("live_call.calls_per_cycle", 5, ["live_call", "calls_per_cycle", "5"]))
        for key, value, tail in good:
            self.assertEqual(vv.commands_for(req("r", "setting", setting=key, value=value), AGENTS)[0],
                             [["system", "config", "set-ini"] + tail], key)
        bad = (("coa.autonomous", True), ("features.reply_drafts", True), ("third_party.openai_api_key", "x"),
               ("features.live_link", "true"), ("features.live_link", 1), ("live_chat.idle_minutes", -1),
               ("live_chat.idle_minutes", 9999), ("live_chat.idle_minutes", True), ("live_chat.idle_minutes", "5"),
               ("versavoice.sync_interval", "2min"), ("versavoice.sync_interval", "1hr\nautonomous=true"),
               ("live_call.max_minutes", 20), ("live_call.max_minutes", 90), ("live_call.max_minutes", "25"),
               ("live_call.max_minutes", True), ("live_call.max_minutes", 25.0),
               ("live_call.calls_per_cycle", 0), ("live_call.calls_per_cycle", 6),
               ("live_call.calls_per_cycle", "3"), ("live_call.calls_per_cycle", True),
               ("live_call.call_model", "x"), ("live_call.voice_model", "x"),
               ("live_call.voice_thinking", "low"), ("live_call.voice_route", "gemini"),
               ("live_call.join_timeout_seconds", 45),
               (None, True), ("features", True))
        for key, value in bad:
            self.assertIsNone(vv.commands_for(req("r", "setting", setting=key, value=value), AGENTS)[0], (key, value))

    def test_an_unknown_kind_is_refused_and_refresh_runs_nothing(self):
        commands, why = vv.commands_for(req("r", "shell", value="id"), AGENTS)
        self.assertIsNone(commands)
        self.assertIn("does not know this request", why)
        self.assertEqual(vv.commands_for(req("r", "refresh"), AGENTS), ([], ""))


class TestApply(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.done = os.path.join(self.tmp.name, ".vv_requests_done")
        self.ran = []
        self.fail = set()

    def run_(self, argv):
        self.ran.append(argv)
        return (False, "agent is protected") if tuple(argv) in self.fail else (True, "")

    def apply(self, requests):
        return vv.apply(requests, AGENTS, self.run_, self.done)

    def test_a_request_runs_its_command_and_is_reported_done(self):
        self.assertEqual(self.apply([req("a1", "agent_halt", agent="clerk")]),
                         [{"id": "a1", "status": "done", "message": ""}])
        self.assertEqual(self.ran, [["agent", "kill", "clerk"]])

    def test_a_request_seen_again_is_reported_again_and_not_run_again(self):
        first = self.apply([req("a1", "agent_approve", agent="clerk")])
        again = self.apply([req("a1", "agent_approve", agent="clerk")])
        self.assertEqual(first, again)
        self.assertEqual(len(self.ran), 1)

    def test_a_request_cut_short_is_not_run_again(self):
        with open(self.done, "w", encoding="utf-8") as handle:
            json.dump({"a1": None}, handle)      # started, no result kept
        result = self.apply([req("a1", "lifeline", value=False)])
        self.assertEqual(result[0]["status"], "failed")
        self.assertIn("interrupted", result[0]["message"])
        self.assertEqual(self.ran, [])

    def test_the_id_is_kept_before_the_command_runs(self):
        seen = []

        def run(argv):
            seen.append(vv.load_done(self.done))
            return True, ""

        vv.apply([req("a1", "agent_halt", agent="clerk")], AGENTS, run, self.done)
        self.assertEqual(seen, [{"a1": None}])

    def test_no_record_no_command(self):
        result = vv.apply([req("a1", "agent_halt", agent="clerk")], AGENTS, self.run_,
                          os.path.join(self.tmp.name, "missing", "done"))
        self.assertEqual(result[0]["status"], "failed")
        self.assertIn("could not keep a record", result[0]["message"])
        self.assertEqual(self.ran, [])

    def test_older_than_an_hour_is_expired_and_never_run(self):
        result = self.apply([req("old", "lifeline", age=3601, value=False), req("noage", "lifeline", age=None, value=False),
                             req("edge", "agent_halt", age=3600, agent="clerk")])
        self.assertEqual([r["status"] for r in result], ["expired", "expired", "done"])
        self.assertEqual(self.ran, [["agent", "kill", "clerk"]])
        self.assertEqual(self.apply([req("old", "lifeline", age=1, value=False)])[0]["status"], "expired")

    def test_a_failed_command_stops_the_rest_and_carries_the_reason(self):
        self.fail.add(("agent", "kill", "clerk"))
        result = self.apply([req("a1", "agent_halt", agent="clerk")])
        self.assertEqual(result, [{"id": "a1", "status": "failed", "message": "agent is protected"}])
        self.assertEqual(self.ran, [["agent", "kill", "clerk"]])

    def test_a_refused_request_is_reported_and_runs_nothing(self):
        result = self.apply([req("a1", "agent_halt", agent="ghost"), req("a2", "format_disk")])
        self.assertEqual([r["status"] for r in result], ["failed", "failed"])
        self.assertEqual(self.ran, [])

    def test_things_that_are_not_requests_are_skipped(self):
        self.assertEqual(self.apply(["x", {"kind": "refresh"}, {"id": "../../etc", "kind": "refresh", "ageSeconds": 1},
                                     {"id": 5, "kind": "refresh", "ageSeconds": 1}]), [])
        self.assertEqual(self.apply(None), [])

    def test_the_record_keeps_the_last_ids_only(self):
        vv.save_done(self.done, {f"r{i}": {"status": "done", "message": ""} for i in range(vv.KEPT_IDS + 50)})
        kept = vv.load_done(self.done)
        self.assertEqual(len(kept), vv.KEPT_IDS)
        self.assertIn(f"r{vv.KEPT_IDS + 49}", kept)
        self.assertNotIn("r0", kept)

    def test_the_intervals_are_the_ones_set_ini_takes(self):
        with open(os.path.join(CORE_INFRA, "agictl", "cli.py"), encoding="utf-8") as handle:
            source = handle.read()
        start = source.index("_VV_SYNC_INTERVALS = (")
        listed = tuple(part.strip().strip('"') for part in
                       source[start:source.index(")", start)].split("(", 1)[1].replace("\n", " ").split(",") if part.strip())
        self.assertEqual(vv.SYNC_INTERVALS, listed)


class TestWhatGoesUp(unittest.TestCase):
    """RL-21: what the app shows about the machine."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _file(self, name, text, age=0):
        path = os.path.join(self.tmp.name, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        if age:
            old = os.stat(path).st_mtime - age
            os.utime(path, (old, old))
        return path

    def test_the_link_state_is_the_service_report_and_goes_stale(self):
        self.assertEqual(vv.link_state(self._file("a", "up 1796752287 8 agents\n")), {"state": "up", "detail": "8 agents"})
        self.assertEqual(vv.link_state(self._file("b", "off 1 Live Link is off\n"))["state"], "off")
        stale = vv.link_state(self._file("c", "up 1 8 agents\n", age=600))
        self.assertEqual(stale["state"], "down")
        self.assertIn("no report for", stale["detail"])
        self.assertEqual(vv.link_state(os.path.join(self.tmp.name, "none")), {"state": "none", "detail": ""})
        self.assertEqual(vv.link_state(self._file("d", "banana\n"))["state"], "none")

    def test_the_link_limit_is_lifelines_and_agitops(self):
        with open(os.path.join(CORE_INFRA, "agitop", "data", "system_reader.py"), encoding="utf-8") as handle:
            source = handle.read()
        self.assertIn(f"LINK_FRESH_SECONDS = {vv.LINK_FRESH_SECONDS}", source)
        self.assertIn(f'LINK_STATE_FILE = "{vv.LINK_STATE_FILE}"', source)

    def test_pauses_still_running_are_listed_by_agent(self):
        self._file("versa_agi_clerk.cooldown", "2000\n")
        self._file("versa_agi_old.cooldown", "900\n")
        self._file("versa_agi_bad.cooldown", "soon\n")
        self._file("versa_agi_..cooldown", "2000\n")
        self.assertEqual(vv.spawn_holds(self.tmp.name, now=1000), {"clerk": 2000})

    def test_an_agent_waiting_for_approval_is_listed_by_name_without_an_account(self):
        rows = [("coa", "idle", 0, 1, 0), ("clerk", "circuit_breaker", 0, 0, 0),
                ("newbie", "pending_approval", 1, 0, 0), ("gone", "removal_requested", 1, 0, 0)]
        states = vv.agent_states(rows, {"coa": "uid-coa", "clerk": "uid-clerk"}, {"clerk": 2000})
        self.assertEqual(states[0], {"name": "coa", "uid": "uid-coa", "status": "idle", "inactive": False,
                                     "protected": True, "pausedUntil": None, "externalComms": True})
        self.assertEqual(states[1]["pausedUntil"], 2000)
        self.assertEqual((states[2]["uid"], states[2]["status"], states[2]["inactive"]), ("", "pending_approval", True))
        self.assertEqual(states[3]["status"], "removal_requested")

    def test_external_comms_goes_up_for_each_agent(self):
        rows = [("coa", "idle", 0, 1, 0), ("clerk", "idle", 0, 0, 1), ("scout", "idle", 0, 0, 0),
                ("legacy", "idle", 0, 0, None)]
        states = {s["name"]: s["externalComms"] for s in vv.agent_states(rows, {}, {})}
        self.assertEqual(states, {"coa": True, "clerk": True, "scout": False, "legacy": False})

    def test_credit_carries_figures_and_never_a_key(self):
        view = {"checked_at": 5, "providers": {
            "openrouter": {"name": "OpenRouter", "balance_usd": 12.5, "read_at": 4, "error": "", "level": "ok",
                           "where": "x", "key": "sk-secret"},
            "xai": {"name": "xAI", "balance_usd": None, "read_at": None, "error": "refused", "level": ""}}}
        out = vv.credit(view)
        self.assertEqual(out[0], {"provider": "openrouter", "balanceUsd": 12.5, "level": "ok", "name": "OpenRouter",
                                  "checkedAt": 4, "error": ""})
        self.assertEqual((out[1]["balanceUsd"], out[1]["error"]), (None, "refused"))
        self.assertNotIn("sk-secret", json.dumps(out))
        self.assertEqual(vv.credit({}), [])

    def test_ide_mode_goes_up_whole(self):
        """Every field every time: the VersaVoice API merges, so a field left out would stay from before."""
        loop = {"at_end": "off", "ended_at": "", "every_minutes": 15, "started_at": "2026-12-14T09:00:00Z",
                "ends_at": "2026-12-14T17:00:00Z", "max_idle": 4, "ticks": 3, "idle_in_a_row": 1,
                "last_tick_at": "2026-12-14T09:45:00Z", "warned_at": ""}
        state = {"last_on": "2026-12-14T09:00:00Z", "last_off": "2026-12-13T18:00:00Z", "loop": loop,
                 "session_minutes": 30, "resume_pending": False}
        on = vv.ide_state("ide", state)
        self.assertEqual(on, {"mode": "on", "since": 1797238800,
                              "loop": {"armed": True, "ended": False, "everyMinutes": 15,
                                       "endsAt": 1797267600, "idleLimit": 4}})
        # No end time and no idle limit are None, not 0 and not "".
        open_ended = vv.ide_state("ide", dict(state, loop=dict(loop, ends_at="", max_idle=0)))
        self.assertEqual((open_ended["loop"]["endsAt"], open_ended["loop"]["idleLimit"]), (None, None))
        # A loop that ran out is kept until the mode is off (rule 29): said, without its terms.
        ended = vv.ide_state("ide", dict(state, loop=dict(loop, ended_at="2026-12-14T12:00:00Z")))
        self.assertEqual(ended["loop"], {"armed": False, "ended": True, "everyMinutes": None,
                                         "endsAt": None, "idleLimit": None})
        self.assertEqual(vv.ide_state("ide", {"last_on": "2026-12-14T09:00:00Z"})["loop"]["armed"], False)
        # Off: the same keys, all empty, whatever the last session left in the file.
        off = {"mode": "off", "since": None,
               "loop": {"armed": False, "ended": False, "everyMinutes": None, "endsAt": None, "idleLimit": None}}
        for status in ("idle", "active", "halted", "", None):
            self.assertEqual(vv.ide_state(status, state), off, status)
        for broken in (None, [], "x", {"last_on": "yesterday", "loop": "x"}, {"loop": {"every_minutes": "15"}}):
            out = vv.ide_state("ide", broken)
            self.assertEqual((out["mode"], out["since"], out["loop"]["everyMinutes"]), ("on", None, None), broken)
        # Nothing that names a person, an account or a place on the machine, and no time of the last check.
        self.assertEqual(set(on), {"mode", "since", "loop"})
        self.assertEqual(set(on["loop"]), {"armed", "ended", "everyMinutes", "endsAt", "idleLimit"})

    def test_the_machine_reads_ide_mode_where_it_reads_its_switches(self):
        with open(os.path.join(CORE_INFRA, "agictl", "cli.py"), encoding="utf-8") as handle:
            source = handle.read()
        machine = source[source.index("def _vv_machine_state("):source.index("def _vv_shown_state_path(")]
        self.assertIn('state["ide"] = ide_cli.app_view()', machine)

    def test_the_sync_applies_requests_before_it_sends_the_mirror_and_not_on_the_disarm_hop(self):
        with open(os.path.join(CORE_INFRA, "agictl", "cli.py"), encoding="utf-8") as handle:
            source = handle.read()
        start = source.index("def system_sync_instance(")
        body = source[start:source.index("\n@", start)]
        self.assertLess(body.index("_vv_apply_app_requests("), body.index("_collect_instance_payload()"))
        self.assertIn("if not skip_coa_autonomous_apply:\n        try:\n            app_requests = _vv_apply_app_requests(", body)
        helper = source[source.index("def _vv_apply_app_requests_as_root("):source.index("def quote_request_id(")]
        self.assertEqual(helper.count("quiet=True"), 2, "an API without the routes must not print into the answer")

    def test_requests_are_applied_by_one_root_command_that_takes_no_arguments(self):
        """RL-31. Watchdog may run a short list of commands as root, and the ones
        behind a request are not on it. The sync starts `system apply-requests`
        instead; that command decides nothing from its command line."""
        with open(os.path.join(CORE_INFRA, "agictl", "cli.py"), encoding="utf-8") as handle:
            source = handle.read()
        runner = source[source.index("def _vv_run_request_command("):source.index("def _vv_apply_app_requests_as_root(")]
        self.assertIn("if os.geteuid() != 0:", runner)
        self.assertIn("[_agictl_root_bin(), *argv]", runner)
        self.assertNotIn('"sudo"', runner, "as root already; a second sudo would carry watchdog's name")
        self.assertIn('not k.startswith("SUDO_")', runner)
        self.assertIn('k != "AGICTL_AGENT_USER"', runner)
        hop = source[source.index("def _vv_apply_app_requests("):source.index("def quote_request_id(")]
        self.assertIn('["sudo", "-n", _agictl_root_bin(), "system", "apply-requests",]', hop)
        command = source[source.index('@system.command("apply-requests"'):source.index('@system.command("sync-instance")')]
        self.assertNotIn("@click.option", command)
        self.assertNotIn("@click.argument", command)
        self.assertIn('os.geteuid() != 0 or os.getenv("AGICTL_AGENT_USER")', command)
        self.assertIn('os.environ.pop("AGICTL_CONFIG", None)', command)
        self.assertIn("_vv_apply_app_requests_as_root(quote(_vv_instance_id(), safe=\"\"), token)", command)

    def test_the_kinds_the_machine_names_are_the_ones_it_applies(self):
        self.assertEqual(set(vv.KINDS), set(vv.AGENT_KINDS) | {"agent_comms", "lifeline", "setting", "ide", "refresh"})


if __name__ == "__main__":
    unittest.main()
