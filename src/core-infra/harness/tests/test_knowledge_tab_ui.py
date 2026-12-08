"""Headless agitop test: System Settings → Knowledge tab (state_knowledge_search.md KNOW-09).

Run:  cd core-infra
      /opt/versa-agi/venv/bin/python3 -m unittest harness.tests.test_knowledge_tab_ui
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
from textual.widgets import DataTable, Select, Static, TabbedContent  # noqa: E402

from agitop.panels import knowledge_tab as kt  # noqa: E402
from agitop.panels import system_settings_modal as ssm  # noqa: E402

SHIPPED = "qwen/qwen3-embedding-8b"


def status(model=None, embedded=0):
    return {
        "success": True,
        "store": {"path": "/var/lib/versa-agi/knowledge/knowledge.db", "bytes": 4_300_000, "free_bytes": 310_000,
                  "text_bytes": 1_200_000, "vector_bytes": 3_300_000},
        "totals": {"collections": 1, "documents": 2, "passages": 196, "embedded": embedded,
                   "to_embed": 196 - embedded, "to_embed_chars": 0 if embedded else 164_000, "from_another_model": 0,
                   "files": {"unchanged": 1, "changed": 1, "missing": 0, "problem": 0}},
        "collections": [{
            "name": "acme-policies", "about": "Made-up policies.", "shared_with": "COA only", "documents": 2,
            "passages": 196, "embedded": embedded, "updated": "2026-12-05 10:00",
            "files": [
                {"document": "Benefits.pdf", "kind": "pdf", "passages": 146, "embedded": 0, "chars": 120_000, "bytes": 2_000_000,
                 "file_dated": "2026-12-01 09:00", "file": "unchanged", "reason": "", "path": "/x/Benefits.pdf"},
                {"document": "Handbook.pdf", "kind": "pdf", "passages": 50, "embedded": 0, "chars": 44_000, "bytes": 900_000,
                 "file_dated": "2026-12-01 09:00", "file": "changed", "reason": "newer", "path": "/x/Handbook.pdf"},
            ]}],
        "embedding": {"model": model, "provider": "openrouter", "shipped_model": SHIPPED, "provider_key_set": True},
    }


MODELS = {"success": True, "models": [
    {"model": SHIPPED, "usd_per_million_tokens": 0.01, "longest_passage_tokens": 32000, "open_weights": True,
     "shipped": True},
    {"model": "baai/bge-m3", "usd_per_million_tokens": 0.01, "longest_passage_tokens": 8192, "open_weights": True,
     "shipped": False},
    {"model": "openai/text-embedding-3-small", "usd_per_million_tokens": 0.02, "longest_passage_tokens": 8192,
     "open_weights": False, "shipped": False},
]}


class FakeAgictl:
    def __init__(self):
        self.calls = []
        self.model = None
        self.embedded = 0

    def __call__(self, *args, timeout=60):
        self.calls.append(args)
        if args == ("status",):
            return status(self.model, self.embedded if self.model else 0)
        if args == ("embedding", "models"):
            return MODELS
        if args[:2] == ("embedding", "set"):
            self.model = args[2]
            return {"success": True, "embedding_model": args[2], "to_embed": 196}
        if args == ("embed",):
            self.embedded = 196
            return {"success": True, "embedded": 196, "embedding_tokens": 41000, "counts": {"to_embed": 0}}
        if args[0] == "drop":
            return {"success": True, "dropped": args[2]}
        if args == ("vacuum",):
            return {"success": True, "given_back": 310_000, "bytes_after": 3_990_000}
        if args[0] == "refresh":
            return {"success": True, "indexed": [{"document": "Handbook.pdf"}], "unchanged": 1}
        if args == ("embedding", "off"):
            self.model = None
            return {"success": True, "embedding_model": None}
        return {"success": False, "error": f"unexpected {args}"}


class _Host(App):
    def on_mount(self):
        self.push_screen(ssm.SystemSettingsModal())


class TestKnowledgeTab(unittest.TestCase):
    def test_shows_the_store_and_does_its_upkeep(self):
        fake = FakeAgictl()

        async def settle(pilot):
            for _ in range(20):
                await pilot.pause()
                await pilot.app.workers.wait_for_complete()

        async def run():
            with patch.object(kt, "run_agictl", fake):
                app = _Host()
                async with app.run_test(size=(180, 60)) as pilot:
                    await pilot.pause()
                    screen = app.screen
                    self.assertNotIn(("status",), fake.calls, "nothing is read before the tab is opened")
                    screen.query_one("#settings-tabs", TabbedContent).active = "settings-knowledge-tab"
                    await settle(pilot)

                    summary = str(screen.query_one("#kn-summary", Static).render())
                    self.assertIn("4.1 MB", summary)
                    self.assertIn("302.7 KB can be given back", summary)
                    self.assertIn("1 changed", summary)
                    cols = screen.query_one("#kn-collections", DataTable)
                    self.assertEqual((cols.row_count, cols.get_row_at(0)[0]), (1, "acme-policies"))
                    docs = screen.query_one("#kn-documents", DataTable)
                    self.assertEqual(docs.row_count, 2)
                    self.assertIn("changed", str(docs.get_row_at(1)[6]))
                    info = str(screen.query_one("#kn-model-info", Static).render())
                    self.assertIn("search is by words only", info)

                    # Choosing a closed model says what that means before anything is set.
                    select = screen.query_one("#kn-model-select", Select)
                    select.value = "openai/text-embedding-3-small"
                    await settle(pilot)
                    self.assertIn("closed", str(screen.query_one("#kn-model-info", Static).render()))
                    select.value = SHIPPED
                    await settle(pilot)
                    self.assertIn("open weights", str(screen.query_one("#kn-model-info", Static).render()))

                    def message():
                        return str(screen.query_one("#kn-message", Static).render())

                    async def press(button, answer):
                        """Press a tab button; it must ask first. Answer the window with Yes or Cancel."""
                        before = len(fake.calls)
                        screen.query_one(button).press()
                        await settle(pilot)
                        self.assertIsInstance(app.screen, kt.KnowledgeConfirmModal, button)
                        self.assertEqual(len(fake.calls), before, f"{button} ran something before asking")
                        body = str(app.screen.query_one("#kn-confirm-dialog").query(Static).last().render())
                        app.screen.query_one("#kn-confirm-yes" if answer else "#kn-confirm-no").press()
                        await settle(pilot)
                        return body

                    self.assertIn("asks first", message())

                    # Set asks first, says what is sent and roughly what Embed then costs; Cancel sets nothing.
                    body = await press("#kn-btn-model-set", False)
                    self.assertIn("open weights", body)
                    self.assertIn("about 300,000 tokens", body)  # 1.2 MB of text / 4
                    self.assertFalse(any(c[:2] == ("embedding", "set") for c in fake.calls))
                    await press("#kn-btn-model-set", True)
                    self.assertIn(("embedding", "set", SHIPPED), fake.calls)
                    self.assertIn("Press Embed to make", message())

                    # Embed names the passages, the provider and the cost before anything is sent.
                    body = await press("#kn-btn-embed", False)
                    self.assertIn("196 passages is sent to OpenRouter", body)
                    self.assertIn("about 41,000 tokens, about $0.0004", body)
                    self.assertNotIn(("embed",), fake.calls)
                    await press("#kn-btn-embed", True)
                    self.assertIn(("embed",), fake.calls)
                    self.assertIn("Embedded 196 passages", message())
                    self.assertIn("196 of 196", str(screen.query_one("#kn-model-info", Static).render()))
                    screen.query_one("#kn-btn-embed").press()
                    await settle(pilot)
                    self.assertNotIsInstance(app.screen, kt.KnowledgeConfirmModal)
                    self.assertIn("nothing to send", message())

                    # Re-read lists the changed file and what its text costs to embed again.
                    body = await press("#kn-btn-refresh", False)
                    self.assertIn("Handbook.pdf", body)
                    self.assertNotIn("Benefits.pdf", body)
                    self.assertIn("about 11,000 tokens", body)
                    self.assertFalse(any(c[0] == "refresh" for c in fake.calls))
                    await press("#kn-btn-refresh", True)
                    self.assertIn(("refresh", "acme-policies"), fake.calls)
                    self.assertIn("1 read again", message())

                    # Vacuum says how much goes back and that nothing is deleted.
                    body = await press("#kn-btn-vacuum", True)
                    self.assertIn("302.7 KB", body)
                    self.assertIn("Nothing is deleted", body)
                    self.assertIn(("vacuum",), fake.calls)
                    self.assertIn("Gave back", message())

                    docs.move_cursor(row=1)
                    await settle(pilot)
                    body = await press("#kn-btn-drop", True)
                    self.assertIn("The file itself is not touched", body)
                    self.assertIn(("drop", "acme-policies", "Handbook.pdf"), fake.calls)

                    # Off says the numbers are kept.
                    body = await press("#kn-btn-model-off", True)
                    self.assertIn("are kept", body)
                    self.assertIn(("embedding", "off"), fake.calls)

                    # Reload is the one button that does not ask.
                    screen.query_one("#kn-btn-reload").press()
                    await settle(pilot)
                    self.assertNotIsInstance(app.screen, kt.KnowledgeConfirmModal)

        asyncio.run(run())

    def test_a_failed_call_is_said_in_its_own_words(self):
        self.assertEqual(kt.cost_text(4_000_000, 0.01), "about 1,000,000 tokens, about $0.01")
        self.assertEqual(kt.cost_text(400_000_000, 0.02), "about 100,000,000 tokens, about $2.00")
        self.assertIn("no price", kt.cost_text(400, None))
        self.assertEqual(kt.human_bytes(512), "512 bytes")
        self.assertEqual(kt.human_bytes(3 * 1024 * 1024), "3.0 MB")
        with patch.object(kt.subprocess, "run", side_effect=FileNotFoundError("no agictl")):
            self.assertEqual(kt.run_agictl("status"), {"success": False, "error": "no agictl"})


if __name__ == "__main__":
    unittest.main()
