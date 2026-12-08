"""Headless agitop test: the footer's CREDIT part, the Balances window, and the management keys and
balance settings on API Keys & Credentials (state_provider_balances.md).

Run:  cd core-infra
      /opt/versa-agi/venv/bin/python3 -m unittest harness.tests.test_provider_balances_ui
"""

import importlib.util as _importlib_util
import unittest as _unittest

if _importlib_util.find_spec("textual") is None:
    raise _unittest.SkipTest("textual is not installed in this interpreter; "
                             "the agictl interpreter runs this module")

import asyncio
import os
import sys
import unittest
from unittest import mock

_CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, _CORE_INFRA)

from textual.app import App  # noqa: E402
from textual.widgets import Input, Static  # noqa: E402

import provider_balances as pb  # noqa: E402
from agitop.panels import api_keys_modal as akm  # noqa: E402
from agitop.panels import balances  # noqa: E402
from agitop.panels import footer_stats as fs  # noqa: E402

SETTINGS = {"check_minutes": 60, "warn_usd": 10.0, "low_usd": 5.0, "problems": []}
CACHE = {"checked_at": 1_700_000_000, "providers": {
    "openrouter": {"name": "OpenRouter", "balance_usd": 12.4, "read_at": 1_700_000_000, "error": ""},
    "xai": {"name": "xAI", "balance_usd": 3.1, "read_at": 1_699_000_000, "error": "xAI could not be reached (down)."},
}}
KEYS = {"openrouter": "or-mgmt-xxxx1234", "xai": "xai-mgmt-xxxx5678"}


class TestPieces(unittest.TestCase):
    def test_credit_text_colours_each_figure(self):
        text = balances.credit_text(pb.view(CACHE, SETTINGS))
        self.assertIn("CREDIT", text)
        self.assertIn("OpenRouter [bold green]$12.40[/]", text)
        self.assertIn("xAI [bold red]$3.10[/] ⚠", text)
        self.assertEqual(balances.credit_text(pb.view({}, SETTINGS)), "")

    def test_balances_text_says_when_and_why(self):
        text = balances.balances_text(pb.view(CACHE, SETTINGS))
        self.assertIn("Last check: xAI could not be reached", text)
        self.assertIn("console.x.ai → Billing", text)
        self.assertIn("Yellow at or under $10.00, red at or under $5.00", text)

    def test_a_background_check_starts_only_when_due_and_not_twice_in_a_row(self):
        started = []
        balances._last_spawn = 0.0
        with mock.patch.object(pb, "load_cache", lambda path="": {"checked_at": 0, "providers": {"openrouter": {}}}):
            self.assertTrue(balances.start_check_if_due({"openrouter": "k"}, SETTINGS, popen=lambda *a, **k: started.append(a),
                                                        now=10_000))
            self.assertFalse(balances.start_check_if_due({"openrouter": "k"}, SETTINGS, popen=lambda *a, **k: started.append(a),
                                                         now=10_060))
        self.assertEqual(started[0][0][-2:], ["provider", "balance"])
        self.assertFalse(balances.start_check_if_due({}, SETTINGS, popen=lambda *a, **k: started.append(a)))

    def test_balance_settings_are_saved_in_an_order_that_is_valid_at_each_step(self):
        current = dict(SETTINGS)
        changes, err = akm.balance_setting_changes({"warn_usd": "20", "low_usd": "12"}, current)
        self.assertEqual((changes, err), ([("warn_usd", "20"), ("low_usd", "12")], ""))
        changes, err = akm.balance_setting_changes({"warn_usd": "4", "low_usd": "2"}, current)
        self.assertEqual(changes, [("low_usd", "2"), ("warn_usd", "4")])
        changes, err = akm.balance_setting_changes({"low_usd": "11"}, current)
        self.assertIn("must be less than yellow", err)
        changes, err = akm.balance_setting_changes({"check_minutes": "60", "warn_usd": ""}, current)
        self.assertEqual((changes, err), ([], ""))
        changes, err = akm.balance_setting_changes({"check_minutes": "3"}, current)
        self.assertIn("5 to 1440", err)


class _FooterHost(App):
    CSS_PATH = os.path.join(_CORE_INFRA, "agitop", "agitop.tcss")
    CSS = "#footer-stats { height: 3; }"   # the app sizes the footer in its own layout

    def compose(self):
        yield fs.FooterStatsPanel(None, id="footer-stats")


class _KeysHost(App):
    def on_mount(self):
        self.push_screen(akm.ApiKeysModal())


class TestOnScreen(unittest.TestCase):
    def test_footer_shows_credit_and_opens_the_balances_window(self):
        async def run():
            with mock.patch.object(balances, "snapshot", lambda: (KEYS, SETTINGS, pb.view(CACHE, SETTINGS))), \
                    mock.patch.object(balances, "start_check_if_due", lambda keys, settings: False):
                app = _FooterHost()
                async with app.run_test(size=(240, 10)) as pilot:
                    await pilot.pause()
                    link = app.query_one("#footer-credit-link", Static)
                    self.assertIn("$12.40", str(link.render()))
                    await pilot.click("#footer-credit-link")
                    await pilot.pause()
                    self.assertIsInstance(app.screen, balances.BalancesModal)
                    body = str(app.screen.query_one("#balances-body", Static).render())
                    self.assertIn("OpenRouter", body)
                    self.assertIn("could not be reached", body)
        asyncio.run(run())

    def test_api_keys_page_has_the_management_keys_and_the_settings(self):
        async def run():
            with mock.patch.object(akm, "_read_management_keys", lambda: {"openrouter": KEYS["openrouter"]}), \
                    mock.patch.object(akm, "_read_balance_settings", lambda: dict(SETTINGS)):
                app = _KeysHost()
                async with app.run_test(size=(220, 80)) as pilot:
                    await pilot.pause()
                    screen = app.screen
                    status = str(screen.query_one("#status-openrouter-mgmt", Static).render())
                    self.assertIn("…1234", status.replace("***...", "…"))
                    self.assertIn("balance only", status)
                    self.assertIn("Optional", str(screen.query_one("#status-xai-mgmt", Static).render()))
                    self.assertEqual(screen.query_one("#input-balance-warn", Input).placeholder, "10")
                    self.assertEqual(screen.query_one("#input-balance-low", Input).placeholder, "5")
                    self.assertEqual(screen.query_one("#input-balance-minutes", Input).placeholder, "60")
                    self.assertTrue(screen.query_one("#input-xai-mgmt-key", Input).password)
                    screen.query_one("#input-xai-mgmt-key", Input).value = "xai-new"
                    self.assertIn(("xai_management", "xai-new"), screen._pending_key_changes())
        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
