"""Headless agitop tests: COA Setup and the agent settings never replace a model the
person did not choose (state_coa_first_login.md §11, COA-MDL-02 and COA-MDL-03).

Run:  cd core-infra
      /opt/versa-agi/venv/bin/python3 -m unittest harness.tests.test_coa_model_kept_ui
"""

# This module needs textual. An interpreter without it skips the whole module with that
# reason instead of failing to load; the agictl interpreter has it and runs it.
import importlib.util as _importlib_util
import unittest as _unittest

if _importlib_util.find_spec("textual") is None:
    raise _unittest.SkipTest("textual is not installed in this interpreter; "
                             "the agictl interpreter runs this module")

import asyncio
import contextlib
import os
import sys
import unittest
from unittest.mock import patch

_CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, _CORE_INFRA)

from textual.app import App  # noqa: E402
from textual.widgets import Button, Select, Static  # noqa: E402

from agitop import coa_bootstrap as cb  # noqa: E402
from agitop.panels import api_keys_modal as akm  # noqa: E402
from agitop.panels.agents import with_assigned_model  # noqa: E402

RECOMMENDED = [("xAI — Grok 4.7", "grok-4.7"), ("xAI — Grok 4.6", "grok-4.6")]


class _Host(App):
    def on_mount(self):
        self.push_screen(akm.ApiKeysModal(bootstrap=True))


class CoaSetupNeverChoosesForThePerson(unittest.TestCase):
    def _run(self, current, reason, act):
        assigned = []

        def assign(model):
            assigned.append(model)
            return True, f"COA model set to {model}"

        async def run():
            with contextlib.ExitStack() as stack:
                # Nothing of the machine the test runs on is read: no key, no setting.
                for name in ("_read_gemini_key", "_read_vv_token", "_read_xai_key", "_read_openai_key",
                             "_read_anthropic_key", "_read_openrouter_key"):
                    stack.enter_context(patch.object(akm, name, return_value=""))
                stack.enter_context(patch.object(akm, "_read_search_key", return_value=""))
                stack.enter_context(patch.object(akm, "_read_management_keys", return_value={}))
                stack.enter_context(patch.object(akm, "_read_balance_settings", return_value={
                    "warn_usd": 10.0, "low_usd": 5.0, "check_minutes": 60}))
                stack.enter_context(patch.object(cb, "usable_providers", return_value=["xai"]))
                stack.enter_context(patch.object(cb, "recommended_options", return_value=list(RECOMMENDED)))
                stack.enter_context(patch.object(cb, "coa_setup_reason", return_value=(current, reason)))
                stack.enter_context(patch.object(cb, "assign_coa_model", side_effect=assign))
                app = _Host()
                async with app.run_test(size=(160, 60)) as pilot:
                    await pilot.pause()
                    await act(app.screen, pilot)

        asyncio.run(run())
        return assigned

    def test_a_coa_that_has_a_model_gets_no_model_chosen_for_it(self):
        seen = {}

        async def act(screen, pilot):
            select = screen.query_one("#coa-model-select", Select)
            # Nothing chosen is a value that is not text (the name of it differs by Textual version).
            seen["blank"] = not isinstance(select.value, str)
            seen["reason"] = str(screen.query_one("#coa-bootstrap-reason", Static).render())
            # The one primary button, pressed without choosing: the fault assigned Grok 4.7 here.
            screen.query_one("#btn-coa-set-model", Button).press()
            await pilot.pause()
            seen["feedback"] = str(screen.query_one("#api-keys-feedback", Static).render())

        reason = "COA is on claude-opus-5.5, and no API key is saved for its provider (Anthropic)."
        assigned = self._run("claude-opus-5.5", reason, act)
        self.assertEqual(assigned, [], "nothing is assigned until a model is chosen")
        self.assertTrue(seen["blank"])
        self.assertIn(reason, seen["reason"])
        self.assertIn("Remind later keeps claude-opus-5.5", seen["reason"])
        self.assertIn("Choose a model first. COA stays on claude-opus-5.5.", seen["feedback"])

    def test_a_model_the_person_chooses_is_assigned(self):
        async def act(screen, pilot):
            screen.query_one("#coa-model-select", Select).value = "grok-4.6"
            await pilot.pause()
            screen.query_one("#btn-coa-set-model", Button).press()
            await pilot.pause()

        self.assertEqual(self._run("claude-opus-5.5", "why", act), ["grok-4.6"])

    def test_a_first_login_still_offers_the_first_recommended_model(self):
        seen = {}

        async def act(screen, pilot):
            seen["value"] = screen.query_one("#coa-model-select", Select).value
            seen["reason"] = str(screen.query_one("#coa-bootstrap-reason", Static).render())
            screen.query_one("#btn-coa-set-model", Button).press()
            await pilot.pause()

        assigned = self._run("", "COA has no model yet.", act)
        self.assertEqual(seen["value"], "grok-4.7")
        self.assertIn("COA has no model yet.", seen["reason"])
        self.assertEqual(assigned, ["grok-4.7"])


class TheAgentSettingsKeepTheAssignedModel(unittest.TestCase):
    OFFERED = [("xAI — Grok 4.7", "grok-4.7"), ("xAI — Grok 4.6", "grok-4.6")]

    def test_a_model_outside_the_list_offered_is_listed_and_marked(self):
        options = with_assigned_model(self.OFFERED, "claude-opus-5.5")
        self.assertEqual(options[0][1], "claude-opus-5.5")
        self.assertIn("assigned", options[0][0])
        self.assertEqual(options[1:], self.OFFERED)
        self.assertEqual(self.OFFERED, [("xAI — Grok 4.7", "grok-4.7"), ("xAI — Grok 4.6", "grok-4.6")],
                         "the caller's list is not changed")

    def test_a_model_in_the_list_and_no_model_add_nothing(self):
        self.assertEqual(with_assigned_model(self.OFFERED, "grok-4.6"), self.OFFERED)
        self.assertEqual(with_assigned_model(self.OFFERED, ""), self.OFFERED)
        self.assertEqual(with_assigned_model(None, ""), [])

    def test_both_selects_use_it_and_stand_on_the_assigned_model(self):
        for name in ("agents.py", "agent_prompt_menu.py"):
            with open(os.path.join(_CORE_INFRA, "agitop", "panels", name), encoding="utf-8") as handle:
                text = handle.read()
            self.assertIn('model_options = with_assigned_model(model_options, current_model)\n'
                          '        if current_model:\n'
                          '            model_kwargs["value"] = current_model\n', text, name)
            self.assertNotIn("if current_model and any(k == current_model for _, k in model_options):", text, name)

    def test_the_select_then_shows_the_assigned_model_not_system_default(self):
        seen = {}

        class Host(App):
            def compose(self):
                options = with_assigned_model(TheAgentSettingsKeepTheAssignedModel.OFFERED, "claude-opus-5.5")
                yield Select(options, id="select-model", allow_blank=True, prompt="System default",
                             value="claude-opus-5.5")

        async def run():
            app = Host()
            async with app.run_test(size=(100, 30)) as pilot:
                await pilot.pause()
                seen["value"] = app.query_one("#select-model", Select).value

        asyncio.run(run())
        # What Save writes is the select's value: the assigned model, so nothing is cleared.
        self.assertEqual(seen["value"], "claude-opus-5.5")


if __name__ == "__main__":
    unittest.main()
