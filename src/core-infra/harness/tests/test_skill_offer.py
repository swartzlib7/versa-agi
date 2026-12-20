"""An agent is offered the skills it can load (state_skill_load_paths.md §1.2).

Run:  python -m unittest harness.tests.test_skill_offer   (from core-infra)
"""

from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)

from harness import skill_offer, triage  # noqa: E402

# What Lifeline writes: every registry row that is not a draft, one list for the machine.
CATALOG = ('- "git_operations.md" — Git in a project\n'
           '- "price_list.md" — Answer a question about prices\n'
           '- "price_list_override.md" — Override: answer a question about prices\n'
           '- "agent_management.md" — Add, change or remove a subagent\n'
           '- "invoice_copies.md" — A contact asks for a copy of an invoice\n'
           '- "board_minutes.md" — Write the minutes of a board meeting\n')

ROWS = [  # name, type, scope, status
    ("git_operations", "system", "all", "synced"),
    ("price_list", "system", "all", "synced"),
    ("price_list_override", "override", "all", "synced"),
    ("agent_management", "system", "coa_only", "synced"),
    ("invoice_copies", "agent_created", "all", "synced"),
    ("board_minutes", "agent_created", "coa_only", "synced"),
]


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "agents.db")
        self.catalog = os.path.join(self.tmp.name, "skills_catalog.md")
        with open(self.catalog, "w", encoding="utf-8") as out:
            out.write(CATALOG)
        self.write_rows(ROWS)
        self.coa = self.folder("coa", "git_operations", "price_list", "price_list_override",
                               "agent_management", "invoice_copies", "board_minutes")
        self.jo = self.folder("jo", "git_operations", "price_list", "invoice_copies")
        self.new = self.folder("sam", "git_operations", "price_list")   # approved before any share arrived

    def write_rows(self, rows):
        if os.path.exists(self.db):
            os.remove(self.db)
        with sqlite3.connect(self.db) as conn:
            conn.execute("CREATE TABLE skills (name TEXT, type TEXT, scope TEXT, status TEXT, description TEXT)")
            conn.executemany("INSERT INTO skills (name, type, scope, status) VALUES (?, ?, ?, ?)", rows)

    def folder(self, agent, *names):
        path = os.path.join(self.tmp.name, agent, ".agent", "skills")
        os.makedirs(path)
        for name in names:
            with open(os.path.join(path, name + ".md"), "w", encoding="utf-8") as out:
                out.write(f"# {name}\n")
        return path

    def offered(self, agent, folder, db=None):
        env = {"AGICTL_AGENTS_DB": self.db if db is None else db,
               "AGICTL_AGENT_DIR": os.path.dirname(folder) if folder else "",
               "AGICTL_SETUP_INI": os.path.join(self.tmp.name, "setup.ini"),
               "VERSA_DESKTOP_INSTALLED": "0"}
        with patch.dict(os.environ, env), \
                patch.object(triage, "_SKILLS_CATALOG_PATH", self.catalog), \
                patch.object(triage, "already_loaded_skill_names", return_value=set()), \
                patch.object(triage, "_gated_skill_filenames", return_value=set()):
            text = triage.loadable_skills_catalog(agent)
        return [line.split('"')[1] for line in text.splitlines() if line.startswith('- "')]


class TestAnOverride(Case):
    def test_coa_has_the_override_and_is_offered_it_in_place_of_the_shipped_skill(self):
        offered = self.offered("coa", self.coa)
        self.assertIn("price_list_override.md", offered)
        self.assertNotIn("price_list.md", offered)

    def test_a_subagent_keeps_the_shipped_skill_and_is_not_offered_the_override(self):
        # The fault: the override hid the shipped skill from every agent, and
        # every agent was offered a file only COA has.
        for folder in (self.jo, self.new):
            offered = self.offered("jo", folder)
            self.assertIn("price_list.md", offered)
            self.assertNotIn("price_list_override.md", offered)

    def test_a_draft_override_changes_nothing_for_anyone(self):
        rows = [r if r[0] != "price_list_override" else (r[0], r[1], r[2], "draft") for r in ROWS]
        self.write_rows(rows)
        self.assertEqual(skill_offer.active_overrides(skill_offer.registry(self.db), self.coa), set())
        self.assertIn("price_list.md", self.offered("coa", self.coa))
        self.assertIn("price_list.md", self.offered("jo", self.jo))

    def test_an_override_whose_file_is_gone_does_not_hide_the_shipped_skill(self):
        os.remove(os.path.join(self.coa, "price_list_override.md"))
        offered = self.offered("coa", self.coa)
        self.assertIn("price_list.md", offered)
        self.assertNotIn("price_list_override.md", offered)

    def test_a_shipped_skill_whose_name_only_holds_the_word_is_left_alone(self):
        # `replace("_override", "")` would have read this row as an override of `price_list`.
        rows = skill_offer.registry(self.db) + [
            {"name": "price_override_rules", "type": "system", "scope": "all", "status": "synced"}]
        self.assertEqual(skill_offer.active_overrides(rows, self.coa), {"price_list"})
        self.assertNotIn("price_override_rules", skill_offer.not_offered(rows, self.coa, "coa"))


class TestASkillCoaWrote(Case):
    def test_offered_to_the_agent_that_has_the_file(self):
        self.assertIn("invoice_copies.md", self.offered("jo", self.jo))
        self.assertIn("invoice_copies.md", self.offered("coa", self.coa))

    def test_not_offered_to_an_agent_the_file_has_not_reached(self):
        self.assertNotIn("invoice_copies.md", self.offered("sam", self.new))

    def test_a_coa_only_one_is_for_coa(self):
        self.assertIn("board_minutes.md", self.offered("coa", self.coa))
        self.assertNotIn("board_minutes.md", self.offered("jo", self.jo))


class TestTheOtherRulesStand(Case):
    def test_a_shipped_coa_only_skill_is_not_offered_to_a_subagent(self):
        self.assertIn("agent_management.md", self.offered("coa", self.coa))
        self.assertNotIn("agent_management.md", self.offered("jo", self.jo))

    def test_a_shipped_skill_is_offered_to_everyone(self):
        for agent, folder in (("coa", self.coa), ("jo", self.jo), ("sam", self.new)):
            self.assertIn("git_operations.md", self.offered(agent, folder))


class TestWhenSomethingCannotBeRead(Case):
    def test_folder_not_known(self):
        # No override is active; a skill COA wrote is not judged by its file.
        offered = self.offered("jo", "")
        self.assertIn("price_list.md", offered)
        self.assertNotIn("price_list_override.md", offered)
        self.assertIn("invoice_copies.md", offered)
        self.assertNotIn("board_minutes.md", offered)        # coa_only still holds

    def test_registry_not_readable(self):
        missing = os.path.join(self.tmp.name, "none.db")
        self.assertIsNone(skill_offer.registry(missing))
        self.assertIsNone(skill_offer.registry(""))
        self.assertEqual(skill_offer.not_offered(None, self.jo, "jo"), set())
        self.assertEqual(len(self.offered("jo", self.jo, db=missing)), 6)

    def test_a_file_that_is_not_a_database(self):
        with open(self.db, "w", encoding="utf-8") as out:
            out.write("not a database")
        self.assertIsNone(skill_offer.registry(self.db))


class TestTheSwapBeforePasting(Case):
    def test_the_same_test_decides(self):
        rows = skill_offer.registry(self.db)
        self.assertTrue(skill_offer.override_applies("price_list", rows, self.coa))
        self.assertFalse(skill_offer.override_applies("price_list", rows, self.jo))
        self.assertFalse(skill_offer.override_applies("git_operations", rows, self.coa))

    def test_a_draft_is_not_pasted_in_place_of_the_shipped_text(self):
        rows = [dict(r, status="draft") if r["type"] == "override" else r for r in skill_offer.registry(self.db)]
        self.assertFalse(skill_offer.override_applies("price_list", rows, self.coa))

    def test_without_a_registry_the_file_decides_as_before(self):
        self.assertTrue(skill_offer.override_applies("price_list", None, self.coa))
        self.assertFalse(skill_offer.override_applies("price_list", None, self.jo))
        self.assertFalse(skill_offer.override_applies("price_list", None, ""))

    def test_the_harness_and_the_catalog_use_this_module(self):
        with open(os.path.join(CORE_INFRA, "harness", "agent_harness.py"), encoding="utf-8") as handle:
            harness = handle.read()
        with open(os.path.join(CORE_INFRA, "harness", "triage.py"), encoding="utf-8") as handle:
            catalog = handle.read()
        self.assertIn("skill_offer.override_applies(base, skill_rows, skills_dir)", harness)
        self.assertNotIn('f"{base}_override.md")\n            if os.path.isfile(override_path)', harness)
        self.assertIn("skill_offer.not_offered(", catalog)
        self.assertNotIn('replace("_override", "")', catalog)



class TestAFeatureSwitchThatIsNotSet(unittest.TestCase):
    """The skills of Versa - Business Admin are offered only where the switch says on.
    The feature line of the prompt reads a missing switch as off; so does this gate."""

    FILES = {"business_admin.md", "business_admin_override.md", "business_admin_operate.md"}

    def blocked(self, settings):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "settings.ini")
        if settings is not None:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(settings)
        with patch.dict(os.environ, {"AGICTL_SETUP_INI": path}):
            return self.FILES & triage._gated_skill_filenames()

    def test_on_only_when_the_setting_says_so(self):
        for value in ("true", "True", "1", "on", "yes"):
            self.assertEqual(self.blocked(f"[features]\nbusiness_admin={value}\n"), set(), value)
        self.assertEqual(self.blocked("[features]\nbusiness_admin = true\n"), set())

    def test_off_a_missing_key_and_unreadable_settings_are_all_off(self):
        for settings in ("[features]\nbusiness_admin=false\n",
                         "[features]\norganization_ui=true\n",        # the key is missing
                         "[business_admin]\nurl=http://localhost:3200\n",  # the section is missing
                         "[other]\nbusiness_admin=true\n",            # the key is in another section
                         "",
                         None):                                        # no settings to read
            self.assertEqual(self.blocked(settings), self.FILES, settings)


    def feature_line_says_on(self, settings):
        """The real block of lifeline.sh that writes the feature lines of the prompt."""
        import subprocess
        with open(os.path.join(CORE_INFRA, "lifeline.sh"), encoding="utf-8") as handle:
            text = handle.read()
        start = text.index('    FEATURE_AVAILABILITY_CONTENT=""', text.index("# Feature availability (setup.ini"))
        block = text[start:text.index("    # Fold feature availability into", start)]
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "setup.ini")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(settings + "[versavoice]\nenabled=true\n")
        script = (f'SETUP_INI="{path}"; AGENT_NAME="coa"; AGENT_COA_NAME="coa"; AGENTS_DB="/nonexistent"\n'
                  f'{block}\nprintf "%s" "${{_as_enabled}}"\n')
        done = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip().endswith("1")

    def test_the_prompt_and_the_catalog_read_the_switch_alike(self):
        for settings in ("[features]\nbusiness_admin=true\n",
                         "[features]\nbusiness_admin = true\n",
                         "[features]\nbusiness_admin =True\n",
                         "[features]\nbusiness_admin=false\n",
                         "[features]\nbusiness_admin = false\n",
                         "[features]\norganization_ui=true\n",
                         "[features]\n# business_admin=true\n",
                         "[other]\nbusiness_admin=true\n"):
            offered = self.blocked(settings) == set()
            self.assertEqual(self.feature_line_says_on(settings), offered, settings)


if __name__ == "__main__":
    unittest.main()
