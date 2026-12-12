"""Headless agitop test: System Settings → Live Link is a tab of its own and saves only
its own setting; Live Chat saves only the listening time (state_realtime_link.md RL-34).

Run:  cd core-infra
      /opt/versa-agi/venv/bin/python3 -m unittest harness.tests.test_live_link_settings_ui
"""

# This module needs textual. An interpreter without it skips the whole module with that
# reason instead of failing to load; the agictl interpreter has it and runs it.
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
from textual.widgets import Button, Select, TabbedContent  # noqa: E402

from agitop.panels import system_settings_modal as ssm  # noqa: E402


class _Host(App):
    def on_mount(self):
        self.push_screen(ssm.SystemSettingsModal())


class TestLiveLinkTab(unittest.TestCase):
    def _run(self, act, link_on=True):
        writes = []

        def fake_write(section, key, value):
            writes.append((section, key, value))
            return True, ""

        async def run():
            with patch.object(ssm, "_live_link_on", return_value=link_on), \
                    patch.object(ssm, "_live_chat_minutes", return_value=15), \
                    patch.object(ssm, "_write_ini_value_err", side_effect=fake_write):
                app = _Host()
                async with app.run_test(size=(160, 60)) as pilot:
                    await pilot.pause()
                    await act(app.screen, pilot)

        asyncio.run(run())
        return writes

    def test_the_tab_shows_the_stored_value_and_saves_only_live_link(self):
        async def act(screen, pilot):
            screen.query_one("#settings-tabs", TabbedContent).active = "settings-live-link-tab"
            await pilot.pause()
            pane = screen.query_one("#settings-live-link-pane")
            select = pane.query_one("#select-live-link", Select)
            self.assertEqual(select.value, "true")
            self.assertEqual(len(pane.query("#btn-save-settings-live-link")), 1)
            self.assertEqual(len(pane.query("#select-live-chat-minutes")), 0)
            select.value = "false"
            await pilot.pause()
            self.assertTrue(screen._save_live_link())

        self.assertEqual(self._run(act), [("features", "live_link", "false")])

    def test_switching_it_on(self):
        async def act(screen, pilot):
            screen.query_one("#select-live-link", Select).value = "true"
            await pilot.pause()
            self.assertTrue(screen._save_live_link())

        self.assertEqual(self._run(act, link_on=False), [("features", "live_link", "true")])

    def test_live_chat_saves_only_the_listening_time(self):
        async def act(screen, pilot):
            screen.query_one("#settings-tabs", TabbedContent).active = "settings-live-chat-tab"
            await pilot.pause()
            pane = screen.query_one("#settings-live-chat-pane")
            self.assertEqual(len(pane.query("#select-live-link")), 0)
            pane.query_one("#select-live-chat-minutes", Select).value = "30"
            await pilot.pause()
            self.assertTrue(screen._save_live_chat())

        self.assertEqual(self._run(act), [("live_chat", "idle_minutes", "30")])

    def test_the_save_button_of_the_tab_is_wired(self):
        async def act(screen, pilot):
            screen.query_one("#settings-tabs", TabbedContent).active = "settings-live-link-tab"
            await pilot.pause()
            screen.query_one("#select-live-link", Select).value = "false"
            await pilot.pause()
            screen.query_one("#btn-save-settings-live-link", Button).press()
            await pilot.pause()

        self.assertEqual(self._run(act), [("features", "live_link", "false")])


class TestSyncOffIsExplainedAtTheSetting(unittest.TestCase):
    """Off stays strict (Primary User, 2026-12-11): the setting says what Off means (RL-35)."""

    def test_the_general_tab_says_what_off_means(self):
        from textual.widgets import Static
        seen = {}

        async def run():
            with patch.object(ssm, "_live_link_on", return_value=True), \
                    patch.object(ssm, "_live_chat_minutes", return_value=15):
                app = _Host()
                async with app.run_test(size=(160, 60)) as pilot:
                    await pilot.pause()
                    seen["note"] = str(app.screen.query_one("#vv-sync-off-note", Static).render())
                    seen["select"] = app.screen.query_one("#select-vv-sync-interval", Select)

        asyncio.run(run())
        self.assertIn("nothing is sent on a schedule or after a change made on this machine", seen["note"])
        self.assertIsNotNone(seen["select"])


if __name__ == "__main__":
    unittest.main()
