"""Requests from the VersaVoice app, applied on the machine (state_realtime_link.md §3.3, RL-23)."""

from __future__ import annotations

import importlib.util
import json
import os
import tempfile
import unittest

CORE_INFRA = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_spec = importlib.util.spec_from_file_location(
    "vv_requests_under_test", os.path.join(CORE_INFRA, "agictl", "vv_requests.py"))
vv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vv)

AGENTS = {"coa": {"protected": True}, "clerk": {"protected": False}}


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

    def test_live_call_is_not_switched_on_where_it_cannot_run(self):
        # Live Call needs an OpenAI key and a call model on the machine.
        on = req("r", "setting", setting="features.live_call", value=True)
        off = req("r", "setting", setting="features.live_call", value=False)
        commands, why = vv.commands_for(on, AGENTS, "OpenAI provider has no API key (GPT-Live voice)")
        self.assertIsNone(commands)
        self.assertIn("OpenAI provider has no API key", why)
        self.assertEqual(vv.commands_for(off, AGENTS, "no key")[0],
                         [["system", "config", "set-ini", "features", "live_call", "false"]])
        self.assertEqual(vv.commands_for(on, AGENTS, "")[0],
                         [["system", "config", "set-ini", "features", "live_call", "true"]])

    def test_being_off_is_not_a_reason_live_call_cannot_run(self):
        self.assertEqual(vv.live_call_blocked(["Live Call is off ([features] live_call)"]), "")
        self.assertEqual(
            vv.live_call_blocked(["Live Call is off ([features] live_call)",
                                  "OpenAI provider has no API key (GPT-Live voice)",
                                  "no call model set ([live_call] call_model)"]),
            "OpenAI provider has no API key (GPT-Live voice); no call model set ([live_call] call_model)")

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

    def test_only_the_four_settings_with_values_that_fit(self):
        good = (("features.live_link", True, ["features", "live_link", "true"]),
                ("features.live_call", False, ["features", "live_call", "false"]),
                ("live_chat.idle_minutes", 0, ["live_chat", "idle_minutes", "0"]),
                ("live_chat.idle_minutes", 15, ["live_chat", "idle_minutes", "15"]),
                ("versavoice.sync_interval", "6hr", ["versavoice", "sync_interval", "6hr"]),
                ("versavoice.sync_interval", "off", ["versavoice", "sync_interval", "off"]))
        for key, value, tail in good:
            self.assertEqual(vv.commands_for(req("r", "setting", setting=key, value=value), AGENTS)[0],
                             [["system", "config", "set-ini"] + tail], key)
        bad = (("coa.autonomous", True), ("features.reply_drafts", True), ("third_party.openai_api_key", "x"),
               ("features.live_link", "true"), ("features.live_link", 1), ("live_chat.idle_minutes", -1),
               ("live_chat.idle_minutes", 9999), ("live_chat.idle_minutes", True), ("live_chat.idle_minutes", "5"),
               ("versavoice.sync_interval", "2min"), ("versavoice.sync_interval", "1hr\nautonomous=true"),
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
        rows = [("coa", "idle", 0, 1), ("clerk", "circuit_breaker", 0, 0), ("newbie", "pending_approval", 1, 0),
                ("gone", "removal_requested", 1, 0)]
        states = vv.agent_states(rows, {"coa": "uid-coa", "clerk": "uid-clerk"}, {"clerk": 2000})
        self.assertEqual(states[0], {"name": "coa", "uid": "uid-coa", "status": "idle", "inactive": False,
                                     "protected": True, "pausedUntil": None})
        self.assertEqual(states[1]["pausedUntil"], 2000)
        self.assertEqual((states[2]["uid"], states[2]["status"], states[2]["inactive"]), ("", "pending_approval", True))
        self.assertEqual(states[3]["status"], "removal_requested")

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
        self.assertEqual(set(vv.KINDS), set(vv.AGENT_KINDS) | {"lifeline", "setting", "refresh"})


if __name__ == "__main__":
    unittest.main()
