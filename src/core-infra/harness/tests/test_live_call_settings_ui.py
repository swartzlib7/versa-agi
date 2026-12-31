"""Headless agitop test: System Settings → Live Call tab renders and saves.

Run:  cd core-infra
      /opt/versa-agi/venv/bin/python3 -m unittest harness.tests.test_live_call_settings_ui
"""

# This module needs textual. An interpreter without it skips the whole module with that
# reason instead of failing to load; the agictl interpreter has it and runs it. run_tests.py
# checks that every test passes on at least one interpreter.
import importlib.util as _importlib_util
import unittest as _unittest

if _importlib_util.find_spec("textual") is None:
    raise _unittest.SkipTest("textual is not installed in this interpreter; "
                             "the agictl interpreter runs this module")

import asyncio
import os
import sys
import unittest
from unittest.mock import patch

_CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, _CORE_INFRA)

from textual.app import App  # noqa: E402
from textual.widgets import Checkbox, Input, RadioButton, RadioSet, Select, Static, TabbedContent, TextArea  # noqa: E402

import live_call_config as lcc  # noqa: E402
from agitop.panels import system_settings_modal as ssm  # noqa: E402

VIEW = {
    "enabled": False,
    "call_model": "",
    "max_minutes": 15,
    "join_timeout_seconds": 45,
    "calls_per_cycle": 1,
    "narrate_progress": True,
    "reasoning_effort": "auto",
    "reasoning_choices": ("auto", "low", "medium", "high"),
    "options": [("(none)", ""), ("Google — Gemini 3.7 Flash (suggested)", "gemini-3.7-flash")],
    "voice_route": "versavoice",
    "voice_routes": [
        ("versavoice", "VersaVoice AI", "Gemini Live 1 · paid from your VersaVoice AI balance", True),
        ("openai", "Your own OpenAI key", "GPT-Live 1.2 · paid on your OpenAI account", True),
    ],
    "voice_thinking": "medium",
    "voice_thinking_options": [("Minimal", "minimal"), ("Low", "low"), ("Medium", "medium"), ("High", "high")],
    "voice_shown": True,
    "status": "[bold yellow]● Not ready:[/] Live Call is off",
    "last_call": ssm._format_last_call({
        "created_at": "2026-09-26T04:41:10Z", "voice_seconds": 252, "status": "ended",
        "reason": "Task 12 is blocked", "summary": "Moved QA to Friday.",
    }),
    "last_transcript": "COA: Hi, a quick one about task 12.\nYou: Friday works.",
}


class _Host(App):
    def on_mount(self):
        self.push_screen(ssm.SystemSettingsModal())


class TestLiveCallTab(unittest.TestCase):
    def test_renders_and_saves(self):
        writes = []

        def fake_write(section, key, value):
            writes.append((section, key, value))
            return True, ""

        async def run():
            with patch.object(ssm, "_live_call_view", return_value=dict(VIEW)), \
                    patch.object(ssm, "_write_ini_value_err", side_effect=fake_write):
                app = _Host()
                async with app.run_test(size=(160, 60)) as pilot:
                    await pilot.pause()
                    screen = app.screen
                    screen.query_one("#settings-tabs", TabbedContent).active = "settings-live-call-tab"
                    await pilot.pause()
                    status = screen.query_one("#live-call-status", Static)
                    self.assertIn("Not ready", str(status.render()))
                    last = str(screen.query_one("#live-call-last", Static).render())
                    self.assertIn("4 min 12 s", last)
                    self.assertIn("Moved QA to Friday.", last)
                    # Nobody picks a voice for calls: the tab says where it comes from.
                    words = " ".join(str(w.render()) for w in screen.query(Static))
                    self.assertIn("On a call COA speaks with the voice chosen for it in the "
                                  "VersaVoice app, or the one most like it.", words)
                    transcript = screen.query_one("#live-call-transcript", TextArea)
                    self.assertTrue(transcript.read_only)
                    self.assertIn("You: Friday works.", transcript.text)
                    screen.query_one("#chk-live-call-narrate", Checkbox).value = False
                    screen.query_one("#chk-live-call-enabled", Checkbox).value = True
                    screen.query_one("#select-live-call-model", Select).value = "gemini-3.7-flash"
                    minutes = screen.query_one("#select-live-call-max-minutes", Select)
                    self.assertEqual(minutes.value, "15")
                    minutes.value = "25"
                    per_cycle = screen.query_one("#input-live-call-per-cycle", Input)
                    self.assertEqual(per_cycle.value, "1")
                    per_cycle.value = "2"
                    reasoning = screen.query_one("#select-live-call-reasoning", Select)
                    self.assertEqual(reasoning.value, "auto")
                    reasoning.value = "low"
                    # Calls run on: VersaVoice AI is the one chosen; each has its model beside it.
                    routes = screen.query_one("#radio-live-call-route", RadioSet)
                    self.assertEqual(routes.pressed_button.id, "radio-live-call-route-versavoice")
                    labels = [str(button.label) for button in routes.query(RadioButton)]
                    self.assertIn("Gemini Live 1 · paid from your VersaVoice AI balance", labels[0])
                    self.assertTrue(labels[1].startswith("Your own OpenAI key"))
                    self.assertIn("GPT-Live 1.2 · paid on your OpenAI account", labels[1])
                    screen.query_one("#radio-live-call-route-openai", RadioButton).value = True
                    await pilot.pause()
                    thinking = screen.query_one("#select-live-call-voice-thinking", Select)
                    self.assertEqual(thinking.value, "medium")
                    thinking.value = "low"
                    self.assertTrue(screen._save_live_call())

        asyncio.run(run())
        self.assertEqual(writes, [
            ("live_call", "call_model", "gemini-3.7-flash"),
            ("live_call", "max_minutes", "25"),
            ("live_call", "join_timeout_seconds", "45"),
            ("live_call", "calls_per_cycle", "2"),
            ("live_call", "narrate_progress", "false"),
            ("live_call", "reasoning_effort", "low"),
            ("live_call", "voice_route", "openai"),
            ("live_call", "voice_thinking", "low"),
            ("features", "live_call", "true"),
        ])

    def _saved(self, view, act=None):
        """What Save writes for a view, as {(section, key): value}."""
        writes = {}

        async def run():
            with patch.object(ssm, "_live_call_view", return_value=dict(view)), \
                    patch.object(ssm, "_write_ini_value_err",
                                 side_effect=lambda s, k, v: writes.update({(s, k): v}) or (True, "")):
                app = _Host()
                async with app.run_test(size=(160, 60)) as pilot:
                    await pilot.pause()
                    screen = app.screen
                    screen.query_one("#settings-tabs", TabbedContent).active = "settings-live-call-tab"
                    await pilot.pause()
                    if act:
                        act(screen)
                        await pilot.pause()
                    self.assertTrue(screen._save_live_call())

        asyncio.run(run())
        return writes

    def test_the_chosen_one_is_told_by_its_mark(self):
        # (●) chosen, ( ) not: the mark differs in shape, not only in color.
        marks = []

        async def run():
            with patch.object(ssm, "_live_call_view", return_value=dict(VIEW)):
                app = _Host()
                async with app.run_test(size=(160, 60)) as pilot:
                    await pilot.pause()
                    screen = app.screen
                    screen.query_one("#settings-tabs", TabbedContent).active = "settings-live-call-tab"
                    await pilot.pause()
                    buttons = list(screen.query_one("#radio-live-call-route", RadioSet).query(RadioButton))
                    marks.append([str(button.render())[:3] for button in buttons])
                    screen.query_one("#radio-live-call-route-openai", RadioButton).value = True
                    await pilot.pause()
                    marks.append([str(button.render())[:3] for button in buttons])

        asyncio.run(run())
        self.assertEqual(marks, [["(●)", "( )"], ["( )", "(●)"]])

    def test_one_that_cannot_be_used_here_cannot_be_chosen(self):
        view = dict(VIEW, voice_routes=[
            VIEW["voice_routes"][0],
            ("openai", "Your own OpenAI key", "GPT-Live 1.2 · not available: OpenAI provider has no API key", False),
        ])
        seen = {}

        def look(screen):
            seen["disabled"] = [button.disabled for button in
                                screen.query_one("#radio-live-call-route", RadioSet).query(RadioButton)]
            seen["label"] = str(screen.query_one("#radio-live-call-route-openai", RadioButton).label)

        writes = self._saved(view, look)
        self.assertEqual(seen["disabled"], [False, True])
        self.assertIn("not available: OpenAI provider has no API key", seen["label"])
        self.assertEqual(writes[("live_call", "voice_route")], "versavoice")

    def test_the_stored_choice_stays_chosen_when_it_stopped_being_usable(self):
        # The OpenAI key was removed later: the route table decides, and nothing is rewritten.
        view = dict(VIEW, voice_route="openai", voice_routes=[
            VIEW["voice_routes"][0],
            ("openai", "Your own OpenAI key", "GPT-Live 1.2 · not available: OpenAI provider has no API key", False),
        ])
        self.assertEqual(self._saved(view)[("live_call", "voice_route")], "openai")
        picked = self._saved(view, lambda screen: setattr(
            screen.query_one("#radio-live-call-route-versavoice", RadioButton), "value", True))
        self.assertEqual(picked[("live_call", "voice_route")], "versavoice")

    def test_a_view_that_could_not_be_read_writes_neither(self):
        # The fields then hold stand-in values: a stored "high" must not become "medium".
        writes = self._saved(dict(VIEW, voice_shown=False, voice_routes=[],
                                  voice_thinking_options=[("Medium", "medium")]))
        self.assertNotIn(("live_call", "voice_route"), writes)
        self.assertNotIn(("live_call", "voice_thinking"), writes)

    def test_a_view_that_could_not_be_read_says_so(self):
        with patch.object(lcc, "read_settings", side_effect=OSError("no file")), \
                patch.object(ssm, "_live_call_last_row", return_value=None):
            view = ssm._live_call_view()
        self.assertFalse(view["voice_shown"])
        self.assertEqual(view["voice_routes"], [])
        self.assertIn("Live Call settings unavailable", view["status"])

    def _routing(self, offer, keyed=True, **settings):
        base = lcc.LiveCallSettings(enabled=True, call_model="m", voice_model="gpt-live-1.2",
                                    max_minutes=25, join_timeout_seconds=45, **settings)
        return lcc.voice_routing(base, offer=offer, key_check=lambda slug: keyed)

    def test_the_rows_of_the_choice(self):
        offered = lcc.VoiceOffer(True, "", "gemini-live-1", "Gemini Live 1", ("low", "medium"), 1)
        self.assertEqual(ssm._voice_route_rows(self._routing(offered)), VIEW["voice_routes"])
        not_offered = lcc.VoiceOffer(False, "not_open", "gemini-live-1", "Gemini Live 1", (), 1)
        self.assertEqual(ssm._voice_route_rows(self._routing(not_offered, keyed=False)), [
            ("versavoice", "VersaVoice AI", "Gemini Live 1 · not available: not offered to this account yet", False),
            ("openai", "Your own OpenAI key", "GPT-Live 1.2 · not available: OpenAI provider has no API key", False),
        ])

    def test_the_thinking_levels_are_the_ones_versavoice_ai_takes(self):
        narrowed = lcc.VoiceOffer(True, "", "gemini-live-1", "Gemini Live 1", ("low", "medium"), 1)
        self.assertEqual(ssm._voice_thinking_options(self._routing(narrowed)), [("Low", "low"), ("Medium", "medium")])
        # A stored level it does not take stays in the list, marked.
        self.assertEqual(ssm._voice_thinking_options(self._routing(narrowed, voice_thinking="high")),
                         [("Low", "low"), ("Medium", "medium"), ("High (not taken by VersaVoice AI)", "high")])
        # Before VersaVoice AI has named its levels: all four.
        self.assertEqual([value for _, value in ssm._voice_thinking_options(self._routing(lcc.VoiceOffer()))],
                         ["minimal", "low", "medium", "high"])

    def test_the_status_line_names_what_calls_run_on(self):
        settings = lcc.LiveCallSettings(enabled=True, call_model="gemini-3.7-flash", voice_model="gpt-live-1.2",
                                        max_minutes=25, join_timeout_seconds=45)
        offered = lcc.VoiceOffer(True, "", "gemini-live-1", "Gemini Live 1", (), 1)
        gate = lcc.GateResult(ok=True, settings=settings, call_model="gemini-3.7-flash",
                              routing=lcc.voice_routing(settings, offer=offered, key_check=lambda slug: False))
        with patch.object(lcc, "read_settings", return_value=settings), \
                patch.object(lcc, "selectable_call_models", return_value=[]), \
                patch.object(lcc, "load_catalog", return_value={}), \
                patch.object(lcc, "provider_labels", return_value={}), \
                patch.object(lcc, "evaluate_gate", return_value=gate), \
                patch.object(ssm, "_live_call_last_row", return_value=None):
            view = ssm._live_call_view()
        self.assertEqual(view["status"],
                         "[bold green]● COA can call you[/] · calls run on VersaVoice AI (Gemini Live 1)")
        self.assertEqual((view["voice_route"], view["voice_thinking"]), ("versavoice", "medium"))
        self.assertEqual([row[3] for row in view["voice_routes"]], [True, False])
        self.assertTrue(view["voice_shown"])

    def test_no_calls_yet(self):
        self.assertEqual(ssm._format_last_call(None), "[dim]No calls yet.[/]")

    def test_enabling_without_model_is_refused(self):
        writes = []

        async def run():
            with patch.object(ssm, "_live_call_view", return_value=dict(VIEW)), \
                    patch.object(ssm, "_write_ini_value_err", side_effect=lambda *a: writes.append(a) or (True, "")):
                app = _Host()
                async with app.run_test(size=(160, 60)) as pilot:
                    await pilot.pause()
                    screen = app.screen
                    screen.query_one("#chk-live-call-enabled", Checkbox).value = True
                    self.assertFalse(screen._save_live_call())

        asyncio.run(run())
        self.assertEqual(writes, [])


if __name__ == "__main__":
    unittest.main()
