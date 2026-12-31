"""Live Chat listening window (state_live_chat.md §1.4–§1.6, LCH-12/13/15)."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)

from harness.deadline import CLOSE_NOW, WRAP_UP, DeadlineWarnings  # noqa: E402
from harness.listening import (  # noqa: E402
    CLOSE_LEAD_SECONDS,
    STOP_REASONS,
    ListeningWindow,
    closing_message,
    agent_ids_from_env,
    conversations_block,
    is_person,
    message_send_target,
    no_reply_message,
    read_close_deadline,
    read_close_request,
    send_succeeded,
    shutdown_message,
    wait_for_mail,
)
from harness.midcycle_mail import format_arrival_block  # noqa: E402

PU = "pu_uid"
AGENTS = {"sub_coa", "sub_clerk", "coa", "clerk"}


class Clock:
    def __init__(self, now=1_000_000.0):
        self.now = now

    def __call__(self):
        return self.now


def _row(sender, channel="vv", mid="m1"):
    return {"from_user_id": sender, "channel": channel, "message_id": mid}


class TestPerson(unittest.TestCase):
    def test_person_rules(self):
        self.assertTrue(is_person(_row(PU), {PU}, AGENTS))
        self.assertTrue(is_person(_row(PU, "internal"), {PU}, AGENTS))  # agitop mail from the PU
        self.assertTrue(is_person(_row("steve"), {PU}, AGENTS))
        self.assertFalse(is_person(_row("sub_clerk"), {PU}, AGENTS))
        self.assertFalse(is_person(_row("clerk", "internal"), {PU}, AGENTS))
        self.assertFalse(is_person(_row("steve", "internal"), {PU}, AGENTS))
        self.assertFalse(is_person(_row(""), {PU}, AGENTS))

    def test_agent_ids_from_env(self):
        self.assertEqual(agent_ids_from_env({"VERSA_AGENT_IDS": "a, b,,c"}), {"a", "b", "c"})
        self.assertEqual(agent_ids_from_env({}), set())


class TestWindow(unittest.TestCase):
    def _window(self, minutes=15, deadline_in=45 * 60):
        clock = Clock()
        env = {}
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        w = ListeningWindow(minutes, clock.now + deadline_in, pu_ids={PU}, agent_ids=AGENTS,
                            clock=clock, env=env)
        return w, clock, env, None

    def test_off_never_opens(self):
        w, _, env, _ = self._window(minutes=0)
        self.assertFalse(w.note_rows([_row(PU)]))
        self.assertFalse(w.should_wait())
        self.assertNotIn("VERSA_LISTENING", env)

    def test_a_call_from_the_app_opens_the_window_as_a_message_does(self):
        # state_live_voice_call.md LVC-91: after a call the person started, the agent stays.
        w, clock, env, _ = self._window(minutes=15)
        self.assertTrue(w.note_person_called())
        self.assertTrue(w.should_wait())
        self.assertEqual(env["VERSA_LISTENING"], "open")
        self.assertFalse(w.awaiting)
        self.assertIsNone(w.close_reason())
        # The quiet time counts from the call's end.
        clock.now += 10 * 60
        w.note_activity()
        clock.now += 14 * 60
        self.assertIsNone(w.close_reason())
        clock.now += 60
        self.assertEqual(w.close_reason(), "idle")

    def test_a_call_opens_nothing_with_no_listening_time(self):
        w, _, env, _ = self._window(minutes=0)
        self.assertFalse(w.note_person_called())
        self.assertFalse(w.should_wait())
        self.assertNotIn("VERSA_LISTENING", env)

    def test_agent_mail_does_not_open(self):
        w, _, _, _ = self._window()
        self.assertFalse(w.note_rows([_row("sub_clerk"), _row("clerk", "internal")]))
        self.assertFalse(w.opened)

    def test_person_opens_and_sets_env(self):
        w, _, env, _ = self._window()
        self.assertTrue(w.note_rows([_row("sub_clerk"), _row("steve")]))
        self.assertTrue(w.should_wait())
        self.assertEqual(env, {"VERSA_LISTENING": "open", "VERSA_LISTEN_MINUTES": "15"})

    def test_idle_closes_and_activity_resets(self):
        w, clock, _, _ = self._window(minutes=5)
        w.note_rows([_row(PU)])
        clock.now += 4 * 60
        self.assertIsNone(w.close_reason())
        w.note_activity()  # the agent replied
        clock.now += 4 * 60
        self.assertIsNone(w.close_reason())
        clock.now += 61
        self.assertEqual(w.close_reason(), "idle")

    def test_deadline_closes_first(self):
        w, clock, _, _ = self._window(minutes=30, deadline_in=20 * 60)
        w.note_rows([_row(PU)])
        clock.now += 20 * 60 - CLOSE_LEAD_SECONDS
        self.assertEqual(w.close_reason(), "deadline")

    def test_window_closes_at_the_last_warning_for_slow_steps(self):
        # state_long_cycles.md §1.1 rule 3: the close follows the warning's real lead.
        clock = Clock()
        w = ListeningWindow(30, clock.now + 60 * 60, pu_ids={PU}, agent_ids=AGENTS,
                            clock=clock, env={}, close_lead=lambda: 12 * 60)
        w.note_rows([_row(PU)])
        clock.now += 47 * 60
        w.note_activity()
        self.assertIsNone(w.close_reason())
        clock.now += 61
        self.assertEqual(w.close_reason(), "deadline")

    def test_close_lead_is_never_shorter_than_eight_minutes(self):
        w = ListeningWindow(30, 0, close_lead=lambda: 10)
        self.assertEqual(w.close_lead(), CLOSE_LEAD_SECONDS)
        self.assertEqual(CLOSE_LEAD_SECONDS, 480)

    def test_closing_sets_env_and_stops_waiting(self):
        w, _, env, _ = self._window()
        w.note_rows([_row(PU)])
        text = w.begin_closing("idle")
        self.assertIn("cycle end", text)
        self.assertIn("15 minutes", text)
        self.assertEqual(env["VERSA_LISTENING"], "closing")
        self.assertFalse(w.should_wait())
        self.assertFalse(w.note_rows([_row(PU)]))  # no reopening once closing


class TestWaitForMail(unittest.TestCase):
    def _setup(self, minutes=5):
        clock = Clock()
        w = ListeningWindow(minutes, clock.now + 45 * 60, pu_ids={PU}, agent_ids=AGENTS,
                            clock=clock, env={})
        w.note_rows([_row(PU)])
        return w, clock

    def test_mail_arrives(self):
        w, clock = self._setup()
        polls = []

        def inject():
            polls.append(clock.now)
            return len(polls) == 3

        result = wait_for_mail(w, inject, sleep=lambda s: setattr(clock, "now", clock.now + s),
                               poll_seconds=3)
        self.assertEqual(result, "mail")
        self.assertEqual(len(polls), 3)

    def test_idle_without_mail(self):
        w, clock = self._setup(minutes=5)
        result = wait_for_mail(w, lambda: False,
                               sleep=lambda s: setattr(clock, "now", clock.now + s), poll_seconds=30)
        self.assertEqual(result, "idle")
        self.assertGreaterEqual(clock.now - 1_000_000.0, 5 * 60)

    def test_deadline_without_mail(self):
        clock = Clock()
        w = ListeningWindow(30, clock.now + 10 * 60, pu_ids={PU}, agent_ids=AGENTS, clock=clock, env={})
        w.note_rows([_row(PU)])
        result = wait_for_mail(w, lambda: False,
                               sleep=lambda s: setattr(clock, "now", clock.now + s), poll_seconds=30)
        self.assertEqual(result, "deadline")


class TestPromptCopy(unittest.TestCase):
    def test_block_is_stable_and_names_pu(self):
        a = conversations_block("Steven")
        self.assertEqual(a, conversations_block("Steven"))
        self.assertIn("Just a second — Steven sent me a message", a)
        self.assertIn("next spawn", a)
        # A due task no longer waits for the end of the chat (state_live_chat.md P11 rule 7).
        self.assertNotIn("Lifeline will wake you", a)
        self.assertIn("5. A task that falls due while your chat is open is handed to you when your turn "
                      "ends. Work on it without announcing it in the chat. Tell a person about it only "
                      "when the task says to, or when it keeps them waiting for your reply.", a)
        self.assertIn("the Primary User comes first".split()[1], a)

    def test_coa_is_told_when_a_chat_closes_and_where_to_look(self):
        """state_live_chat.md D23: rule 7 is for COA only and names the listening time."""
        plain = conversations_block("Steven")
        self.assertNotIn("7. ", plain)
        self.assertEqual(plain, conversations_block("Steven", coa=False, minutes=15))
        coa = conversations_block("Steven", coa=True, minutes=15)
        self.assertIn("7. This chat closes when nobody has written for 15 minutes", coa)
        # P11: what moves the time limit, and the longest cycle.
        self.assertIn("Your time limit counts again from each message or call from a person; a cycle "
                      "is never longer than 4 hours.", coa)
        self.assertIn("versa_agi_operations_guide.md", coa)
        self.assertTrue(coa.rstrip().endswith("── END CONVERSATIONS ──"))
        self.assertEqual(coa, conversations_block("Steven", coa=True, minutes=15))
        # No window granted: nothing to explain.
        self.assertEqual(conversations_block("Steven", coa=True, minutes=0), plain)

    def test_pu_rows_flagged_first(self):
        rows = [
            {"message_id": "a", "from_user_id": "steve", "display_name": "Steve", "text": "hi"},
            {"message_id": "b", "from_user_id": PU, "display_name": "Steven", "text": "quick one"},
        ]
        text, ids = format_arrival_block(rows, set(), {PU})
        self.assertEqual(ids, {"a", "b"})
        self.assertIn("(pu_uid) [PRIMARY USER — answer first]: quick one", text)
        self.assertNotIn("(steve) [PRIMARY USER", text)


class TestDeadlineWhileListening(unittest.TestCase):
    def test_wrap_up_listening_variant(self):
        clock = Clock()
        w = DeadlineWarnings(clock.now + 45 * 60, started_epoch=clock.now, clock=clock)
        clock.now += 30 * 60
        stage, text = w.due(listening=True)
        self.assertEqual(stage, WRAP_UP)
        self.assertIn("Keep chatting", text)
        self.assertNotIn("cycle end", text)
        stage, text = w.due(listening=False)
        self.assertIn("cycle end", text)
        w.mark(WRAP_UP)
        clock.now += 7 * 60
        self.assertEqual(w.due(listening=True)[0], CLOSE_NOW)


try:
    from click.testing import CliRunner
    sys.path.insert(0, os.path.join(CORE_INFRA, "agictl"))
    import agictl.cli as agictl_cli  # noqa: E402
except ImportError:
    agictl_cli = None


@unittest.skipIf(agictl_cli is None, "click not installed in this interpreter")
class TestCycleEndWhileListening(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "cycles.db")
        with sqlite3.connect(self.db) as conn:
            conn.execute("CREATE TABLE cycles (id TEXT PRIMARY KEY, started_at TEXT, ended_at TEXT, "
                         "summary TEXT, handoff TEXT, session_start_ts TEXT, last_awareness_ts TEXT)")
            conn.execute("INSERT INTO cycles (id, started_at) VALUES ('coa-1', datetime('now'))")

    def tearDown(self):
        self.tmp.cleanup()

    def _end(self, env):
        with patch.object(agictl_cli, "cycles_db", self.db), \
                patch.dict(os.environ, {"AGICTL_AGENTS_DB": os.path.join(self.tmp.name, "none.db")} | env):
            return CliRunner().invoke(agictl_cli.cli, [
                "cycle", "end", "Chatted with Steve", "--handoff", "Open: x | Next: y", "--agent", "coa"])

    def _row(self):
        with sqlite3.connect(self.db) as conn:
            return conn.execute("SELECT ended_at, summary, handoff FROM cycles WHERE id='coa-1'").fetchone()

    def test_open_window_saves_and_stays_open(self):
        result = self._end({"VERSA_LISTENING": "open", "VERSA_LISTEN_MINUTES": "15"})
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("Thank you", result.output)
        self.assertIn("15 minutes", result.output)
        self.assertNotIn("Cycle ended:", result.output)
        ended_at, summary, handoff = self._row()
        self.assertIsNone(ended_at)
        self.assertEqual((summary, handoff), ("Chatted with Steve", "Open: x | Next: y"))

    def test_closing_window_ends_normally(self):
        result = self._end({"VERSA_LISTENING": "closing"})
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertIn("🛑 Cycle ended: Chatted with Steve", result.output)
        self.assertIsNotNone(self._row()[0])


class TestCallClamp(unittest.TestCase):
    """§1.7 rule 3: a call gets only the time left before the hard stop."""

    def setUp(self):
        try:
            import harness.agent_harness as ah
        except ImportError as e:  # agitop venv has no langchain
            self.skipTest(f"harness deps missing: {e}")
        import time as _time
        from live_call_config import LiveCallSettings
        self.ah = ah
        self.time = _time
        self.placed = []
        self.minutes_now = 15      # the longest call as the settings file holds it now
        test = self

        class Runtime:
            def settings_now(self):
                return {"success": True, "voice_route": "openai", "reasons": [],
                        "max_minutes": test.minutes_now, "join_timeout_seconds": 45,
                        "calls_per_cycle": 1}

            def place(self, reason, settings, **kw):
                test.placed.append(settings.max_minutes)
                return {"success": True, "status": "connected"}

            def shutdown(self, *a):
                pass

        class Gate:
            ok = True
            settings = LiveCallSettings(enabled=True, call_model="m", voice_model="v",
                                        max_minutes=15, join_timeout_seconds=45)

        self.saved = (ah._LIVE_CALL_RUNTIME, ah._LIVE_CALL_GATE, ah._CYCLE_LIMIT)
        ah._LIVE_CALL_RUNTIME, ah._LIVE_CALL_GATE = Runtime(), Gate()

    def tearDown(self):
        if hasattr(self, "saved"):
            self.ah._LIVE_CALL_RUNTIME, self.ah._LIVE_CALL_GATE, self.ah._CYCLE_LIMIT = self.saved

    def _call(self, minutes_left):
        from harness.cycle_limit import CycleLimit
        self.ah._CYCLE_LIMIT = CycleLimit(self.time.time() + minutes_left * 60 if minutes_left else None)
        return json.loads(self.ah.agictl_call_pu.func(reason="x"))

    def _movable(self, minutes_left, limit_minutes=90, ceiling_minutes=200):
        """A cycle whose limit a person moves (state_live_chat.md P11)."""
        from harness.cycle_limit import CycleLimit
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        now = self.time.time()
        self.ah._CYCLE_LIMIT = CycleLimit(
            now + minutes_left * 60, limit_minutes, now + ceiling_minutes * 60,
            path=os.path.join(tmp.name, "limit"), cycle_id="coa-7")
        return self.ah._CYCLE_LIMIT

    def test_a_call_with_a_person_gets_its_full_length_and_moves_the_limit(self):
        # 7 minutes left was "no time" before; the call moves the limit by the agent's 90 minutes.
        limit = self._movable(7)
        first = limit.deadline
        self.assertEqual(json.loads(self.ah.agictl_call_pu.func(reason="x"))["status"], "connected")
        self.assertEqual(self.placed, [15])
        self.assertGreater(limit.deadline, first + 80 * 60)
        with open(limit.path, encoding="utf-8") as handle:
            self.assertEqual(handle.read().split(), ["coa-7", str(int(limit.deadline))])

    def test_a_call_that_does_not_connect_moves_nothing(self):
        limit = self._movable(40)
        first = limit.deadline
        self.ah._LIVE_CALL_RUNTIME.place = lambda reason, settings, **kw: {"success": True, "status": "missed"}
        self.assertEqual(json.loads(self.ah.agictl_call_pu.func(reason="x"))["status"], "missed")
        self.assertEqual(limit.deadline, first)
        self.assertFalse(os.path.exists(limit.path))

    def test_near_the_longest_cycle_a_call_is_cut_and_then_refused(self):
        self._movable(7, ceiling_minutes=12)      # the limit can move to 12 minutes from now, no further
        self.assertEqual(json.loads(self.ah.agictl_call_pu.func(reason="x"))["status"], "connected")
        self.assertEqual(self.placed, [8])        # 12 min − 3 min margin, whole minutes
        self._movable(5, ceiling_minutes=7)
        self.assertEqual(json.loads(self.ah.agictl_call_pu.func(reason="x"))["status"], "no_time")

    def test_plenty_of_time_keeps_setting(self):
        self.assertEqual(self._call(40)["status"], "connected")
        self.assertEqual(self.placed, [15])

    def test_late_call_is_cut(self):
        self.assertEqual(self._call(12)["status"], "connected")
        self.assertEqual(self.placed, [8])  # 12 min − 3 min margin, whole minutes

    def test_too_late_is_refused(self):
        out = self._call(7)
        self.assertEqual(out["status"], "no_time")
        self.assertEqual(self.placed, [])

    def test_no_deadline_keeps_setting(self):
        self._call(None)
        self.assertEqual(self.placed, [15])

    def test_the_longest_call_saved_during_the_cycle_is_the_one_cut(self):
        # The cycle began with 15 minutes; 45 was saved since. With 40 minutes left the
        # call gets the time left, not the old 15.
        self.minutes_now = 45
        self.assertEqual(self._call(40)["status"], "connected")
        self.assertEqual(self.placed, [36])  # 40 min − 3 min margin, whole minutes
        self.placed.clear()
        self.minutes_now = 10
        self._call(40)
        self.assertEqual(self.placed, [10])

    def test_too_late_is_refused_before_anything_is_asked(self):
        asked = []
        self.ah._LIVE_CALL_RUNTIME.settings_now = lambda: asked.append(1) or {}
        self.assertEqual(self._call(7)["status"], "no_time")
        self.assertEqual(asked, [])


class TestCallRoute(unittest.TestCase):
    """What holds for a call is asked of the call bridge when the call is placed: the
    service, the longest call, the ring time and the calls per cycle
    (state_live_voice_call.md §3.17, LVC-80, LVC-81). The bridge's own answers are tested in
    test_live_call_versavoice_cli."""

    def setUp(self):
        try:
            import harness.agent_harness as ah
        except ImportError as e:  # agitop venv has no langchain
            self.skipTest(f"harness deps missing: {e}")
        import live_call_config
        self.ah, self.lcc = ah, live_call_config
        self.routed = dict(self.NOW)
        self.asked = 0
        self.placed = []
        self.limits = []
        self.services = []
        test = self

        class Runtime:
            def settings_now(self):
                test.asked += 1
                return test.routed

            def place(self, reason, settings, **kw):
                test.placed.append(kw.get("voice_route"))
                test.services.append(kw.get("voice_services"))
                test.limits.append((settings.max_minutes, settings.join_timeout_seconds,
                                    settings.calls_per_cycle))
                return {"success": True, "status": "connected"}

            def shutdown(self, *a):
                pass

        from harness.cycle_limit import CycleLimit
        self.saved = (ah._LIVE_CALL_RUNTIME, ah._LIVE_CALL_GATE, ah._CYCLE_LIMIT)
        ah._LIVE_CALL_RUNTIME, ah._CYCLE_LIMIT = Runtime(), CycleLimit(None)
        # The settings as they were when the cycle began: VersaVoice AI chosen.
        ah._LIVE_CALL_GATE = type("Gate", (), {"ok": True, "settings": live_call_config.LiveCallSettings(
            enabled=True, call_model="m", voice_model="gpt-live-1.2", max_minutes=15,
            join_timeout_seconds=45, voice_route="versavoice")})

    def tearDown(self):
        if hasattr(self, "saved"):
            self.ah._LIVE_CALL_RUNTIME, self.ah._LIVE_CALL_GATE, self.ah._CYCLE_LIMIT = self.saved

    # What the settings file holds when the call is placed. The cycle began with a longest
    # call of 15 minutes, a ring time of 45 seconds and 1 call per cycle (the gate below).
    NOW = {"success": True, "voice_route": "versavoice", "reasons": [],
           "max_minutes": 15, "join_timeout_seconds": 45, "calls_per_cycle": 1}

    def _call(self, **routed):
        self.routed = dict(self.NOW, **routed)
        return json.loads(self.ah.agictl_call_pu.func(reason="x"))

    def test_the_three_limits_saved_during_the_cycle_go_to_the_next_call(self):
        self._call()
        self._call(max_minutes=45, join_timeout_seconds=90, calls_per_cycle=4)
        self.assertEqual(self.limits, [(15, 45, 1), (45, 90, 4)])
        # The settings the cycle started with are left as they were.
        self.assertEqual(self.ah._LIVE_CALL_GATE.settings.max_minutes, 15)

    def test_a_limit_that_is_missing_or_no_number_places_no_call(self):
        for broken in ({"max_minutes": None}, {"join_timeout_seconds": "soon"}):
            out = self._call(**broken)
            self.assertEqual((out["success"], out["status"]), (False, "failed"), broken)
        with patch.object(self, "NOW", {k: v for k, v in self.NOW.items() if k != "calls_per_cycle"}):
            out = self._call()
        self.assertEqual(out["status"], "failed")
        self.assertNotIn("calls_per_cycle", out["error"])
        self.assertEqual(self.placed, [])

    def test_the_route_the_bridge_names_goes_to_the_call(self):
        for route in ("versavoice", "openai"):
            self.placed.clear()
            self.assertEqual(self._call(voice_route=route)["status"], "connected")
            self.assertEqual(self.placed, [route])

    def test_the_services_in_words_go_to_the_call(self):
        # The call's answer names the service it runs on, from the bridge's words (LVC-84).
        named = {"versavoice": "VersaVoice AI (Gemini Live 1)",
                 "openai": "the Primary User's own OpenAI key (GPT-Live 1.2)"}
        self._call(services=named)
        self._call()                       # a bridge that names none: the call is still placed
        self._call(services="VersaVoice AI")
        self.assertEqual(self.services, [named, None, None])

    def test_a_choice_saved_during_the_cycle_is_the_next_calls_route(self):
        # The cycle began with VersaVoice AI chosen; "Calls run on" was then saved as the
        # OpenAI key. The call after that runs on the key, in the same cycle.
        self._call(voice_route="versavoice")
        self._call(voice_route="openai")
        self.assertEqual(self.placed, ["versavoice", "openai"])
        self.assertEqual(self.asked, 2)     # asked at every call

    def test_neither_route_no_call_is_placed(self):
        out = self._call(voice_route="", reasons=["VersaVoice AI is not offered to this account yet",
                                                  "OpenAI provider has no API key (GPT-Live)"])
        self.assertEqual((out["success"], out["status"]), (False, "unavailable"))
        self.assertIn("VersaVoice AI is not offered to this account yet; "
                      "OpenAI provider has no API key (GPT-Live)", out["error"])
        self.assertIn("Send a chat message instead", out["error"])
        self.assertEqual(self.placed, [])

    def test_a_voice_thinking_level_versavoice_ai_does_not_take(self):
        out = self._call(voice_route="versavoice", reasons=["Voice thinking 'high' is not a level"])
        self.assertEqual(out["status"], "unavailable")
        self.assertIn("Voice thinking 'high'", out["error"])
        self.assertEqual(self.placed, [])

    def test_a_bridge_that_did_not_answer_places_no_call(self):
        out = self._call(success=False, error="call bridge timed out", code="bridge_timeout")
        self.assertEqual((out["success"], out["status"]), (False, "failed"))
        self.assertNotIn("timed out", out["error"])
        self.assertIn("Send a chat message instead", out["error"])
        self.assertEqual(self.placed, [])

    def test_a_route_that_is_neither_places_no_call(self):
        out = self._call(voice_route="other")
        self.assertEqual(out["status"], "failed")
        self.assertEqual(self.placed, [])


class TestShutdownNoticeWiring(unittest.TestCase):
    """state_host_services.md §1.4.1 rule 5: where the harness loop reads a shutdown request."""

    @classmethod
    def setUpClass(cls):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "agent_harness.py")
        with open(path, encoding="utf-8") as fh:
            cls.text = fh.read()

    def test_told_once_at_the_safe_point_before_any_other_notice(self):
        notice = self.text.index("_stop = _shutdown_requested() if gate_open and not shutdown_told else None")
        # After every other notice is chosen, so it replaces them; before the one place that sends.
        self.assertLess(self.text.index("warning, warn_tag = checkin_message(checkin_minutes)"), notice)
        self.assertLess(notice, self.text.index('tlog(f"{warn_tag} Injecting warning into agent conversation'))
        self.assertIn('warning = shutdown_message(_shutdown_seconds_left(), _stop)', self.text)
        self.assertIn('warn_tag, time_stage, on_sent = f"[{_stop.upper()}]", None, _mark_shutdown_told', self.text)
        self.assertIn("gate_open = not pending_tool_calls and not _in_call_turn()", self.text)

    def test_an_update_is_told_as_a_shutdown_is(self):
        """state_install_update.md IU-D8: setup.sh's drain writes the reason "update"."""
        self.assertEqual(STOP_REASONS, ("shutdown", "update"))
        self.assertIn("return reason if reason in STOP_REASONS else None", self.text)

    def test_an_open_window_is_closed_so_cycle_end_is_accepted(self):
        mark = self.text[self.text.index("def _mark_shutdown_told()"):self.text.index("def _inject_midcycle_mail()")]
        self.assertIn("shutdown_told = True", mark)
        self.assertIn('listening.begin_closing("shutdown")', mark)

    def test_no_new_mail_turn_starts_once_the_agent_was_told(self):
        inject = self.text[self.text.index("def _inject_midcycle_mail()"):self.text.index("found = midcycle_inbox.poll()")]
        self.assertIn("if shutdown_told:\n            return False", inject)

    def test_a_shutdown_between_turns_is_not_told_twice(self):
        self.assertIn('if close_reason in STOP_REASONS:\n                        shutdown_told = True', self.text)

    def test_there_is_no_sigterm_handler(self):
        # `timeout` stops a cycle with SIGTERM and waits for the process to go (§1.4.1).
        self.assertNotIn("signal.signal(", self.text)


class TestChatCloseRequest(unittest.TestCase):
    """LCH-23: `agictl agent chat-close` → the window closes gracefully."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "chat_close")

    def tearDown(self):
        self.tmp.cleanup()

    def _write(self, text):
        with open(self.path, "w", encoding="utf-8") as fh:
            fh.write(text)

    def test_read_request(self):
        self.assertIsNone(read_close_request(self.path, "coa-1"))  # no file
        self._write("coa-1 requested\n")
        self.assertEqual(read_close_request(self.path, "coa-1"), "requested")
        self.assertIsNone(read_close_request(self.path, "coa-2"))  # earlier cycle's request
        self._write("coa-2 shutdown")
        self.assertEqual(read_close_request(self.path, "coa-2"), "shutdown")
        self._write("coa-2 bogus")
        self.assertIsNone(read_close_request(self.path, "coa-2"))
        self.assertIsNone(read_close_request(None, "coa-2"))

    def test_the_shutdown_guard_names_a_deadline(self):
        """state_host_services.md §1.4.1: "<cycleId> shutdown <epoch>"."""
        self.assertIsNone(read_close_deadline(self.path, "coa-2"))  # no file
        self._write("coa-2 shutdown 1792200120\n")
        self.assertEqual(read_close_request(self.path, "coa-2"), "shutdown")
        self.assertEqual(read_close_deadline(self.path, "coa-2"), 1792200120.0)
        self.assertIsNone(read_close_deadline(self.path, "coa-1"))  # another cycle's request
        self._write("coa-2 requested")
        self.assertIsNone(read_close_deadline(self.path, "coa-2"))
        self._write("coa-2 shutdown soon")
        self.assertIsNone(read_close_deadline(self.path, "coa-2"))

    def test_shutdown_message_tells_the_agent_what_to_do(self):
        text = shutdown_message(112.0)
        self.assertIn("This computer is shutting down now", text)
        self.assertIn("If a person is waiting for your reply, send them one short message", text)
        self.assertIn("agictl cycle end", text)
        self.assertIn("You have about 110 seconds.", text)
        self.assertIn("You have about 10 seconds.", shutdown_message(-4))
        self.assertNotIn("You have about", shutdown_message())

    def test_an_update_is_named_as_an_update(self):
        """IU-D8: the same steps as a shutdown; the agent and the person hear it is an update."""
        self._write("coa-2 update 1792200120\n")
        self.assertEqual(read_close_request(self.path, "coa-2"), "update")
        self.assertEqual(read_close_deadline(self.path, "coa-2"), 1792200120.0)
        text = shutdown_message(112.0, "update")
        self.assertIn("Versa AGi is being updated now", text)
        self.assertIn("saying Versa AGi is being updated and you will carry on in a few minutes", text)
        self.assertNotIn("shutting down", text)
        self.assertIn("agictl cycle end", text)
        self.assertIn("You have about 110 seconds.", text)
        self.assertIn("Versa AGi is being updated", closing_message("update", 15))
        self.assertIn("This computer is shutting down", closing_message("shutdown", 15))

    def test_window_closes_on_request(self):
        clock = Clock()

        def window():
            w = ListeningWindow(15, clock.now + 45 * 60, pu_ids={PU}, agent_ids=AGENTS,
                                clock=clock, env={}, close_file=self.path, cycle_id="coa-1")
            w.note_rows([_row(PU)])
            return w

        w = window()
        self.assertIsNone(w.close_reason())
        self._write("coa-1 requested")
        self.assertEqual(w.close_reason(), "requested")
        self.assertIn("The Primary User closed this chat", w.begin_closing("requested"))
        # The wait loop between turns returns at once with the request.
        self.assertEqual(wait_for_mail(window(), lambda: False, sleep=lambda s: None), "requested")


@unittest.skipIf(agictl_cli is None, "click not installed in this interpreter")
class TestChatCloseCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "cycles.db")
        os.makedirs(os.path.join(self.tmp.name, "coa"))
        os.makedirs(os.path.join(self.tmp.name, "agents", "clerk"))
        with sqlite3.connect(self.db) as conn:
            conn.execute("CREATE TABLE cycles (id TEXT PRIMARY KEY, started_at TEXT, ended_at TEXT)")
            conn.execute("INSERT INTO cycles VALUES ('coa-100', '2026-11-09 08:00:00', '2026-11-09 08:05:00')")
            conn.execute("INSERT INTO cycles VALUES ('coa-200', '2026-11-09 09:00:00', NULL)")
            conn.execute("INSERT INTO cycles VALUES ('coach-300', '2026-11-09 09:30:00', NULL)")
            conn.execute("INSERT INTO cycles VALUES ('clerk-7', '2026-11-09 09:40:00', NULL)")

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, args, env=None):
        with patch.object(agictl_cli, "cycles_db", self.db), \
                patch.dict(os.environ, {"AGICTL_AGENT_USER": "", "VERSA_STATE_DIR": self.tmp.name}
                           | (env or {})):
            return CliRunner().invoke(agictl_cli.cli, ["agent", "chat-close"] + args)

    def test_writes_request_for_open_cycle(self):
        result = self._run(["coa"])
        self.assertEqual(result.exit_code, 0, result.output)
        out = json.loads(result.output.strip().splitlines()[-1])
        self.assertTrue(out["closing"])
        self.assertEqual(out["cycleId"], "coa-200")  # not coach-300
        with open(os.path.join(self.tmp.name, "coa", "chat_close"), encoding="utf-8") as fh:
            self.assertEqual(fh.read().split(), ["coa-200", "requested"])

    def test_a_further_agents_request_goes_into_its_own_folder(self):
        result = self._run(["clerk"])
        self.assertEqual(result.exit_code, 0, result.output)
        with open(os.path.join(self.tmp.name, "agents", "clerk", "chat_close"), encoding="utf-8") as fh:
            self.assertEqual(fh.read().split(), ["clerk-7", "requested"])
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "clerk")))

    def test_shutdown_reason(self):
        self._run(["coa", "--reason", "shutdown"])
        with open(os.path.join(self.tmp.name, "coa", "chat_close"), encoding="utf-8") as fh:
            self.assertEqual(fh.read().split(), ["coa-200", "shutdown"])

    def test_shutdown_with_a_deadline(self):
        self._run(["coa", "--reason", "shutdown", "--deadline-epoch", "1792200120"])
        path = os.path.join(self.tmp.name, "coa", "chat_close")
        with open(path, encoding="utf-8") as fh:
            self.assertEqual(fh.read().split(), ["coa-200", "shutdown", "1792200120"])
        self.assertEqual(read_close_request(path, "coa-200"), "shutdown")
        self.assertEqual(read_close_deadline(path, "coa-200"), 1792200120.0)

    def test_update_with_a_deadline(self):
        result = self._run(["coa", "--reason", "update", "--deadline-epoch", "1792200120"])
        self.assertEqual(result.exit_code, 0, result.output)
        path = os.path.join(self.tmp.name, "coa", "chat_close")
        with open(path, encoding="utf-8") as fh:
            self.assertEqual(fh.read().split(), ["coa-200", "update", "1792200120"])
        self.assertEqual(read_close_request(path, "coa-200"), "update")

    def test_no_cycle_running(self):
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE cycles SET ended_at='2026-11-09 09:10:00' WHERE id='coa-200'")
        out = json.loads(self._run(["coa"]).output.strip().splitlines()[-1])
        self.assertFalse(out["closing"])
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "coa", "chat_close")))

    def test_agents_refused(self):
        result = self._run(["coa"], env={"AGICTL_AGENT_USER": "clerk"})
        self.assertEqual(result.exit_code, 1)
        self.assertIn("Only the Primary User", result.output)


class TestAwaitReply(unittest.TestCase):
    """state_live_chat.md LCH-35: a send to a person marked --await-reply opens the window."""

    def _window(self, minutes=15):
        clock = Clock()
        env = {}
        w = ListeningWindow(minutes, clock.now + 60 * 60, pu_ids={PU}, agent_ids=AGENTS,
                            clock=clock, env=env)
        return w, clock, env

    def test_the_send_command_is_read(self):
        self.assertEqual(message_send_target('message send pu_uid "Hello" --mode speak --await-reply'),
                         ("pu_uid", True))
        self.assertEqual(message_send_target('message send steve "Hi" --mode typed'), ("steve", False))
        self.assertEqual(message_send_target('send steve "Hi"'), ("steve", False))
        # The words inside the text are not the option.
        self.assertEqual(message_send_target('message send steve "use --await-reply next time"'),
                         ("steve", False))
        self.assertIsNone(message_send_target("message get sub_coa --unread"))
        self.assertIsNone(message_send_target('message internal clerk "hi"'))
        self.assertIsNone(message_send_target(None))
        self.assertEqual(message_send_target('message send steve "unclosed --await-reply'),
                         ("steve", True))  # cannot be parsed: split on spaces

    def test_only_a_send_that_went_out_counts(self):
        self.assertTrue(send_succeeded('{"success": true, "recipient": "steve"}'))
        self.assertTrue(send_succeeded('note\n{"success": true}'))
        self.assertFalse(send_succeeded('{"success": false, "error": "Failed to send message"}'))
        self.assertFalse(send_succeeded("ERROR: Command timed out after 60 seconds."))
        self.assertFalse(send_succeeded(""))

    def test_the_granted_minutes_are_known_from_the_start(self):
        _, _, env = self._window(minutes=15)
        self.assertEqual(env, {"VERSA_LISTEN_MINUTES": "15"})
        _, _, env = self._window(minutes=0)
        self.assertEqual(env, {})

    def test_an_awaited_send_to_a_person_opens_the_window(self):
        w, _, env = self._window()
        self.assertTrue(w.note_awaited_send(PU))
        self.assertTrue(w.should_wait())
        self.assertTrue(w.awaiting)
        self.assertEqual(env["VERSA_LISTENING"], "open")

    def test_not_for_an_agent_and_not_without_a_grant(self):
        w, _, _ = self._window()
        self.assertFalse(w.note_awaited_send("sub_clerk"))
        self.assertFalse(w.opened)
        w, _, env = self._window(minutes=0)
        self.assertFalse(w.note_awaited_send(PU))
        self.assertFalse(w.should_wait())
        self.assertNotIn("VERSA_LISTENING", env)

    def test_nobody_replies_told_once_then_closes(self):
        w, clock, _ = self._window(minutes=15)
        w.note_awaited_send(PU)
        clock.now += 14 * 60
        self.assertIsNone(w.close_reason())
        clock.now += 61
        reason = w.close_reason()
        self.assertEqual(reason, "idle")
        told = w.no_reply_turn(reason)
        self.assertEqual(told, no_reply_message(15))
        self.assertIn("--await-reply", told)
        # No follow-up went out in that turn: the window closes at once, as usual.
        self.assertEqual(w.close_reason(), "idle")
        self.assertIsNone(w.no_reply_turn("idle"))

    def test_a_follow_up_waits_one_more_idle_time(self):
        w, clock, _ = self._window(minutes=15)
        w.note_awaited_send(PU)
        clock.now += 15 * 60
        self.assertIsNotNone(w.no_reply_turn(w.close_reason()))
        self.assertTrue(w.note_awaited_send(PU))  # the follow-up
        self.assertIsNone(w.close_reason())
        clock.now += 15 * 60
        self.assertEqual(w.close_reason(), "idle")
        self.assertIsNone(w.no_reply_turn("idle"))  # told only once

    def test_a_follow_up_without_the_option_still_counts(self):
        w, clock, _ = self._window(minutes=5)
        w.note_awaited_send(PU)
        clock.now += 5 * 60
        w.no_reply_turn(w.close_reason())
        w.note_activity()
        self.assertIsNone(w.close_reason())

    def test_a_reply_makes_it_the_usual_live_chat(self):
        w, clock, _ = self._window(minutes=15)
        w.note_awaited_send(PU)
        clock.now += 3 * 60
        self.assertTrue(w.note_rows([_row(PU)]))
        self.assertFalse(w.awaiting)
        clock.now += 15 * 60
        self.assertEqual(w.close_reason(), "idle")
        self.assertIsNone(w.no_reply_turn("idle"))  # no nudge: they did reply

    def test_other_closes_are_not_turned_into_a_nudge(self):
        w, _, _ = self._window()
        w.note_awaited_send(PU)
        for reason in ("deadline", "requested", "shutdown", "update", "backup", "sleep", None):
            self.assertIsNone(w.no_reply_turn(reason))


class TestPlannedHours(unittest.TestCase):
    """state_live_chat.md P10 rule 8: the window opens without a message for planned hours."""

    def _window(self, minutes=30):
        clock = Clock()
        env = {}
        w = ListeningWindow(minutes, clock.now + 4 * 60 * 60, pu_ids={PU}, agent_ids=AGENTS,
                            clock=clock, env=env)
        return w, clock, env

    def test_the_window_opens_with_no_message(self):
        w, clock, env = self._window()
        self.assertTrue(w.open_planned(clock.now + 300))
        self.assertTrue(w.should_wait())
        self.assertEqual(env["VERSA_LISTENING"], "open")
        self.assertFalse(w.awaiting)

    def test_the_quiet_time_counts_from_the_planned_time(self):
        w, clock, _ = self._window(minutes=30)
        planned = clock.now + 300  # woken 5 minutes before
        w.open_planned(planned)
        clock.now = planned + 30 * 60 - 1
        self.assertIsNone(w.close_reason())
        clock.now = planned + 30 * 60
        self.assertEqual(w.close_reason(), "idle")

    def test_the_greeting_does_not_shorten_it(self):
        w, clock, _ = self._window(minutes=30)
        planned = clock.now + 300
        w.open_planned(planned)
        clock.now += 60
        w.note_activity()  # the greeting goes out 4 minutes before the planned time
        clock.now = planned + 30 * 60 - 1
        self.assertIsNone(w.close_reason())

    def test_a_cycle_woken_late_counts_from_its_own_start(self):
        w, clock, _ = self._window(minutes=30)
        w.open_planned(clock.now - 20 * 60)  # the machine came back 20 minutes late
        clock.now += 30 * 60 - 1
        self.assertIsNone(w.close_reason())
        clock.now += 1
        self.assertEqual(w.close_reason(), "idle")

    def test_nobody_is_awaited_so_there_is_no_nobody_replied_turn(self):
        w, clock, _ = self._window(minutes=30)
        w.open_planned(clock.now + 300)
        clock.now += 300 + 30 * 60
        self.assertEqual(w.close_reason(), "idle")
        self.assertIsNone(w.no_reply_turn("idle"))
        self.assertIn("LIVE CHAT CLOSED", w.begin_closing("idle"))

    def test_a_person_who_writes_makes_it_the_usual_live_chat(self):
        w, clock, _ = self._window(minutes=30)
        planned = clock.now + 300
        w.open_planned(planned)
        clock.now = planned + 20 * 60
        self.assertTrue(w.note_rows([_row(PU)]))
        self.assertEqual(w.turns, 1)
        clock.now += 30 * 60 - 1
        self.assertIsNone(w.close_reason())
        clock.now += 1
        self.assertEqual(w.close_reason(), "idle")

    def test_a_person_who_woke_the_cycle_keeps_the_planned_time_too(self):
        w, clock, _ = self._window(minutes=30)
        w.note_rows([_row(PU)])
        planned = clock.now + 300
        self.assertTrue(w.open_planned(planned))
        clock.now = planned + 30 * 60 - 1
        self.assertIsNone(w.close_reason())

    def test_no_window_without_granted_minutes_or_a_planned_time(self):
        w, clock, env = self._window(minutes=0)
        self.assertFalse(w.open_planned(clock.now + 300))
        self.assertFalse(w.should_wait())
        self.assertEqual(env, {})
        w, clock, _ = self._window(minutes=30)
        self.assertFalse(w.open_planned(0))
        self.assertFalse(w.open_planned(None))
        self.assertFalse(w.should_wait())

    def test_a_window_that_is_closing_is_not_opened_again(self):
        w, clock, _ = self._window()
        w.note_rows([_row(PU)])
        w.begin_closing("idle")
        self.assertFalse(w.open_planned(clock.now + 300))

    def test_nobody_chatting_until_a_person_writes(self):
        w, clock, _ = self._window()
        self.assertFalse(w.unattended())          # not open
        w.open_planned(clock.now + 300)
        self.assertTrue(w.unattended())
        w.note_activity()                         # the agent's own greeting
        self.assertTrue(w.unattended())
        w.note_rows([_row("sub_clerk")])          # another agent's mail is not a person
        self.assertTrue(w.unattended())
        w.note_rows([_row(PU)])
        self.assertFalse(w.unattended())          # the usual live chat from here

    def test_a_chat_a_person_opened_is_never_unattended(self):
        w, clock, _ = self._window()
        w.note_rows([_row(PU)])
        self.assertFalse(w.unattended())
        w.open_planned(clock.now + 300)
        self.assertFalse(w.unattended())
        w2, _, _ = self._window()
        w2.note_awaited_send(PU)
        self.assertFalse(w2.unattended())

    def test_a_closing_window_is_not_unattended(self):
        w, clock, _ = self._window()
        w.open_planned(clock.now + 300)
        w.begin_closing("idle")
        self.assertFalse(w.unattended())

    def test_activity_without_a_planned_time_counts_from_now_as_before(self):
        w, clock, _ = self._window(minutes=15)
        w.note_rows([_row(PU)])
        clock.now += 10 * 60
        w.note_activity()
        self.assertEqual(w.last_activity, clock.now)


class TestPlannedHoursWiring(unittest.TestCase):
    """Where the harness opens the window for planned hours."""

    @classmethod
    def setUpClass(cls):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "agent_harness.py")
        with open(path, encoding="utf-8") as fh:
            cls.text = fh.read()

    def test_the_planned_time_is_an_argument(self):
        self.assertIn('parser.add_argument("--listen-planned", type=int, default=0', self.text)

    def test_the_window_opens_at_the_start_of_the_cycle(self):
        opened = self.text.index("if listening.open_planned(args.listen_planned):")
        self.assertLess(self.text.index("listening = ListeningWindow("), opened)
        self.assertLess(opened, self.text.index("while (step_count - call_steps - turn_base) < max_steps"))

    def test_no_granted_window_is_logged(self):
        self.assertIn("LISTEN: planned hours, and no listening window granted", self.text)

    def test_the_wait_hands_over_mail_and_tasks_that_came_due(self):
        self.assertIn("listening, _inject_while_waiting, tick=_CACHE_KEEPALIVE.tick,", self.text)
        # A call the Primary User started in the app goes first (LVC-59).
        self.assertIn("return _inject_waiting_call() or _inject_midcycle_mail() or _inject_due_tasks()",
                      self.text)

    def test_tasks_are_handed_over_while_the_window_is_open(self):
        # With nobody chatting (P10 rule 9) and with a person in the chat (P11 rule 6):
        # between turns, never during a live call, never once a shutdown or sleep was told.
        body = self.text[self.text.index("def _inject_due_tasks() -> bool:"):
                         self.text.index("def _inject_while_waiting() -> bool:")]
        self.assertNotIn("listening.unattended()", body)
        self.assertLess(body.index("if not listening.should_wait() or shutdown_told or sleep_told:"),
                        body.index("rows = _due_now()"))
        self.assertLess(body.index("if live_runtime is not None and live_runtime.live:"),
                        body.index("rows = _due_now()"))
        self.assertIn("_in_call_turn() or _unresolved_tool_call_ids(messages)", body)
        self.assertIn("due_watch.forget(fresh)", body)
        # One message for both: the task is not announced in the chat (the Primary User, 2026-12-30).
        self.assertIn("due_message(fresh)", body)
        self.assertIn("[TASK DUE]", body)

    def test_the_turn_for_a_handed_over_task_gets_the_full_step_allowance(self):
        # P11 rule 8: as a turn a person starts.
        body = self.text[self.text.index("def _inject_due_tasks() -> bool:"):
                         self.text.index("def _inject_while_waiting() -> bool:")]
        handed = body.index("messages.append(handed)")
        self.assertIn("turn_base = step_count - call_steps", body[handed:])
        self.assertIn("warned_80 = warned_end_off = False", body[handed:])

    def test_what_is_due_at_the_wake_is_not_news(self):
        # In every cycle with a window, not only one opened for planned hours.
        opened = self.text.index("if listening.open_planned(args.listen_planned):")
        primed = self.text.index("if listening.enabled:\n        _due_at_wake = _due_now()", opened)
        self.assertLess(primed - opened, 900)
        self.assertIn("due_watch.news(_due_at_wake)", self.text[primed:primed + 200])

    def test_a_window_with_nobody_there_gets_the_working_cycles_time_warnings(self):
        self.assertIn("listening=listening.should_wait() and not listening.unattended())", self.text)


class TestAwaitReplyWiring(unittest.TestCase):
    """Where the harness reads an awaited send and tells the agent nobody replied."""

    @classmethod
    def setUpClass(cls):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "agent_harness.py")
        with open(path, encoding="utf-8") as fh:
            cls.text = fh.read()

    def test_an_agent_send_resets_idle(self):
        # LCH-36: the tool's command reads "message send …"; the old test for
        # a command starting with "send" never matched.
        self.assertIn('if tc.get("name") == "agictl_message" and message_send_target(cmd):', self.text)
        self.assertNotIn('cmd.startswith("send")', self.text)

    def test_the_window_opens_on_the_tool_result(self):
        self.assertIn("if _target and _target[1] and send_succeeded(content):", self.text)
        self.assertIn("listening.note_awaited_send(_target[0])", self.text)

    def test_nobody_replied_is_asked_before_the_window_closes(self):
        nudge = self.text.index("_no_reply = listening.no_reply_turn(close_reason)")
        self.assertLess(self.text.index('if close_reason == "mail":\n                        continue'), nudge)
        self.assertLess(nudge, self.text.index("closing = listening.begin_closing(close_reason)"))


@unittest.skipUnless(__import__("importlib.util").util.find_spec("click"), "agictl needs click")
class TestAwaitReplyNote(unittest.TestCase):
    """What `agictl message send --await-reply` answers."""

    def test_with_and_without_a_grant(self):
        from agictl import cli as agictl_cli
        with patch.dict(os.environ, {"VERSA_LISTEN_MINUTES": "15"}):
            self.assertIn("waits up to 15 minutes", agictl_cli._await_reply_note())
        for value in ("0", "", "x"):
            with patch.dict(os.environ, {"VERSA_LISTEN_MINUTES": value}):
                self.assertIn("No listening window", agictl_cli._await_reply_note())


if __name__ == "__main__":
    unittest.main()
