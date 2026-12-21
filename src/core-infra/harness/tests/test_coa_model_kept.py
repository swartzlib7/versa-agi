"""COA keeps the model it was given (state_coa_first_login.md §11, COA-MDL-01 to COA-MDL-05).

Reported 2026-12-11 from a client's machine: after each update the COA's model
was Grok 4.7 again. Nothing in setup assigns a model on an update, but three
things on the machine could put a COA back on the system default or on the
first Recommended model, and nothing recorded who had changed it:

  1. agitop's COA Setup asked again for a COA whose model could run, because the
     provider was guessed from the key; its one primary button assigned the
     model that stood first in the list (for an xAI key: Grok 4.7).
  2. agitop's agent settings cleared the model on any Save when the assigned
     model was not in the list offered (test_coa_model_kept_ui.py).
  3. An update wrote the default model from the file beside setup.sh, which
     can be older than the one the machine runs on.

Run:  python3 -m unittest harness.tests.test_coa_model_kept   (from core-infra)
"""
from __future__ import annotations

# This module needs click. An interpreter without it skips the whole module with that
# reason instead of failing to load; the agictl interpreter has it and runs it. run_tests.py
# checks that every test passes on at least one interpreter.
import importlib.util as _importlib_util
import unittest as _unittest

if _importlib_util.find_spec("click") is None:
    raise _unittest.SkipTest("click is not installed in this interpreter; "
                             "the agictl interpreter runs this module")

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from click.testing import CliRunner

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)
sys.path.insert(0, os.path.join(CORE_INFRA, "agictl"))

from agitop import coa_bootstrap as cb  # noqa: E402
import agictl.cli as cli  # noqa: E402
import model_change_log  # noqa: E402

SETUP_SH = os.path.join(os.path.dirname(CORE_INFRA), "setup.sh")

CATALOG = {
    "grok-4.7": {"class": "cloud", "provider": "xai", "coa": True},
    "x-ai/grok-4.7": {"class": "cloud", "provider": "openrouter", "coa": True},
    "qwen3.6:35b": {"class": "local", "provider": "llamacpp", "coa": True},
    # A key that starts with no vendor's name and has no slash: the old guess had no answer for it.
    "deepseek-v4.1-flash": {"class": "cloud", "provider": "openrouter", "coa": True},
    # A key that looks like one vendor's and is served by another.
    "claude-opus-5.5": {"class": "cloud", "provider": "openrouter", "coa": True},
}


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


class TheProviderComesFromTheCatalog(unittest.TestCase):
    def _route(self, model):
        with patch.object(cb, "_catalog_row", side_effect=lambda key: CATALOG.get(key)):
            return cb.model_route(model)

    def test_the_catalog_row_is_the_authority(self):
        self.assertEqual(self._route("grok-4.7"), ("cloud", "xai"))
        self.assertEqual(self._route("qwen3.6:35b"), ("local", "llamacpp"))
        self.assertEqual(self._route("deepseek-v4.1-flash"), ("cloud", "openrouter"))
        self.assertEqual(self._route("claude-opus-5.5"), ("cloud", "openrouter"),
                         "the row, not the look of the key")

    def test_a_model_with_no_row_is_guessed_from_its_key_as_before(self):
        self.assertEqual(self._route("gpt-9"), ("", "openai"))
        self.assertEqual(self._route("some-model"), ("", ""))


class WhenCoaSetupIsAskedFor(unittest.TestCase):
    """`needs_coa_bootstrap` for a COA that has a model."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.db = root / "agents.db"
        self.kwargs = dict(state_path=root / "coa_bootstrap.json", agents_db=self.db,
                           paths_env=root / "paths.env", setup_ini=root / "setup.ini",
                           coa_env=root / "coa.env", vault=root / "vault.json")
        (root / "paths.env").write_text('VERSA_DEFAULT_MODEL="grok-4.7"\n', encoding="utf-8")

    def _coa(self, model):
        con = sqlite3.connect(self.db)
        con.execute("CREATE TABLE IF NOT EXISTS agents (name TEXT PRIMARY KEY, model TEXT)")
        con.execute("DELETE FROM agents")
        con.execute("INSERT INTO agents (name, model) VALUES ('coa', ?)", (model,))
        con.commit()
        con.close()

    def _needs(self, model, usable, in_catalog=True):
        self._coa(model)
        with patch.object(cb, "usable_providers", return_value=list(usable)), \
                patch.object(cb, "_catalog_row", side_effect=lambda key: CATALOG.get(key)), \
                patch.object(cb, "_model_in_live_catalog", return_value=in_catalog):
            return cb.needs_coa_bootstrap(**self.kwargs), cb.coa_setup_reason(**self.kwargs)

    def test_a_coa_on_a_local_model_is_not_asked_again(self):
        # The fault: no key starts a local model's name, so COA Setup opened at every start of agitop.
        needs, (current, reason) = self._needs("qwen3.6:35b", ["xai"])
        self.assertFalse(needs)
        self.assertEqual((current, reason), ("qwen3.6:35b", ""))

    def test_a_coa_on_a_model_the_old_guess_did_not_know_is_not_asked_again(self):
        needs, (_, reason) = self._needs("deepseek-v4.1-flash", ["openrouter", "xai"])
        self.assertFalse(needs)
        self.assertEqual(reason, "")

    def test_a_key_that_looks_like_another_vendors_follows_its_row(self):
        needs, _ = self._needs("claude-opus-5.5", ["openrouter"])
        self.assertFalse(needs, "served through OpenRouter, whose key is saved")
        needs, (_, reason) = self._needs("claude-opus-5.5", ["anthropic"])
        self.assertTrue(needs)
        self.assertIn("OpenRouter", reason)

    def test_no_key_for_the_models_provider_is_asked_and_says_why(self):
        needs, (current, reason) = self._needs("grok-4.7", ["openrouter"])
        self.assertTrue(needs)
        self.assertEqual(current, "grok-4.7")
        self.assertEqual(reason, "COA is on grok-4.7, and no API key is saved for its provider (xAI).")

    def test_a_model_that_is_not_in_the_catalog_is_asked_and_says_why(self):
        needs, (_, reason) = self._needs("grok-4.5", ["xai"], in_catalog=False)
        self.assertTrue(needs)
        self.assertEqual(reason, "COA is on grok-4.5, which is not in the model catalog.")

    def test_a_catalog_that_cannot_be_read_is_no_reason_to_ask(self):
        self._coa("some-model")
        with patch.object(cb, "usable_providers", return_value=["xai"]), \
                patch.object(cb, "_catalog_row", return_value=None), \
                patch.object(cb, "_model_in_live_catalog", return_value=True):
            self.assertFalse(cb.needs_coa_bootstrap(**self.kwargs))

    def test_a_coa_without_a_model_is_still_asked(self):
        self._coa("")
        with patch.object(cb, "usable_providers", return_value=[]):
            self.assertTrue(cb.needs_coa_bootstrap(**self.kwargs))
            self.assertEqual(cb.coa_setup_reason(**self.kwargs),
                             ("", "COA has no model yet, and no provider API key is saved."))
        with patch.object(cb, "usable_providers", return_value=["xai"]):
            self.assertTrue(cb.needs_coa_bootstrap(**self.kwargs))
            self.assertEqual(cb.coa_setup_reason(**self.kwargs), ("", "COA has no model yet."))

    def test_coa_setup_names_itself_when_it_assigns(self):
        calls = []

        def run(argv, **kw):
            calls.append(argv)
            return subprocess.CompletedProcess(argv, 0, json.dumps({"success": True}), "")

        with patch("subprocess.run", side_effect=run), \
                patch.object(cb, "sync_system_default_model"), patch.object(cb, "mark_bootstrap_done"):
            ok, _ = cb.assign_coa_model("grok-4.7")
        self.assertTrue(ok)
        self.assertEqual(calls, [["sudo", "agictl", "agent", "set-model", "coa", "grok-4.7",
                                  "--source", "agitop COA Setup"]])


class EveryAssignmentIsRecorded(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.log = os.path.join(self.tmp.name, "lifeline.log")

    def test_the_line_names_agent_models_person_and_route(self):
        with patch.dict(os.environ, {"SUDO_USER": "pat"}, clear=False):
            os.environ.pop("AGICTL_AGENT_USER", None)
            text = model_change_log.note("coa", "x-ai/grok-4.6", "grok-4.7", "agitop COA Setup",
                                         log_file=self.log, journal=False)
        self.assertEqual(text, "coa: x-ai/grok-4.6 → grok-4.7 by pat via agitop COA Setup")
        written = _read(self.log)
        self.assertIn("[MODEL] coa: x-ai/grok-4.6 → grok-4.7 by pat via agitop COA Setup", written)
        self.assertRegex(written, r"^\[\d{4}-\d\d-\d\dT")

    def test_an_agent_is_named_as_an_agent_and_no_model_as_the_default(self):
        with patch.dict(os.environ, {"AGICTL_AGENT_USER": "coa", "SUDO_USER": "pat"}, clear=False):
            self.assertEqual(model_change_log.line("amy", "", "grok-4.7"),
                             "amy: (system default) → grok-4.7 by agent coa")
            self.assertEqual(model_change_log.line("amy", "grok-4.7", ""),
                             "amy: grok-4.7 → (system default) by agent coa")

    def test_an_assignment_that_changes_nothing_writes_nothing(self):
        self.assertEqual(model_change_log.note("coa", "grok-4.7", "grok-4.7", log_file=self.log, journal=False), "")
        self.assertEqual(model_change_log.note("coa", None, "", log_file=self.log, journal=False), "")
        self.assertFalse(os.path.exists(self.log))

    def test_a_log_that_cannot_be_written_never_stops_it_and_the_source_is_kept_plain(self):
        text = model_change_log.note("coa", "a", "b", "x\n[MODEL] forged; rm -rf",
                                     log_file="/proc/no-such-folder/log", journal=False)
        self.assertIn("coa: a → b by ", text)
        self.assertNotIn("\n", text)
        self.assertNotIn("[", text.split(" via ")[1])
        self.assertNotIn(";", text)

    def test_the_journal_gets_the_same_line(self):
        calls = []
        with patch.object(model_change_log.subprocess, "run", side_effect=lambda argv, **kw: calls.append(argv)):
            text = model_change_log.note("coa", "a", "b", log_file=self.log)
        self.assertEqual(calls, [["logger", "-t", "versa-agi", f"[MODEL] {text}"]])


class SetModelRecordsWhatItReplaced(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = os.path.join(self.tmp.name, "agents.db")
        con = sqlite3.connect(self.db)
        con.execute("CREATE TABLE agents (name TEXT PRIMARY KEY, model TEXT, protected INTEGER, status TEXT, "
                    "status_message TEXT, num_ctx INTEGER, updated_at TEXT)")
        con.execute("INSERT INTO agents (name, model, protected, status) VALUES ('coa', 'x-ai/grok-4.7', 1, 'idle')")
        con.commit()
        con.close()

    def _set(self, *args, env=None):
        notes = []
        with patch.object(cli, "agents_db", self.db), \
                patch.object(cli, "_load_catalog", return_value=CATALOG), \
                patch.object(model_change_log, "note", side_effect=lambda *a, **k: notes.append(a)), \
                patch.dict(os.environ, env or {}, clear=False):
            os.environ.pop("AGICTL_AGENT_USER", None)
            if env:
                os.environ.update(env)
            done = CliRunner().invoke(cli.agent_set_model, list(args))
        out = json.loads([line for line in done.output.splitlines() if line.strip()][-1])
        con = sqlite3.connect(self.db)
        model = con.execute("SELECT model FROM agents WHERE name='coa'").fetchone()[0]
        con.close()
        return out, notes, model

    def test_the_assignment_is_recorded_with_the_old_model_and_the_route(self):
        out, notes, model = self._set("coa", "grok-4.7", "--source", "agitop COA Setup")
        self.assertTrue(out["success"])
        self.assertEqual(out["was"], "x-ai/grok-4.7")
        self.assertEqual(model, "grok-4.7")
        self.assertEqual(notes, [("coa", "x-ai/grok-4.7", "grok-4.7", "agitop COA Setup")])

    def test_a_refused_assignment_records_nothing(self):
        out, notes, model = self._set("coa", "not-in-the-catalog")
        self.assertFalse(out["success"])
        self.assertEqual(notes, [])
        self.assertEqual(model, "x-ai/grok-4.7")

    def test_the_source_option_is_not_shown_in_the_help(self):
        done = CliRunner().invoke(cli.agent_set_model, ["--help"])
        self.assertNotIn("--source", done.output)
        self.assertIn("[MODEL]", done.output)


class TheRecordReachesAnInstalledMachine(unittest.TestCase):
    def test_setup_copies_the_record_beside_the_installed_agictl(self):
        # The installed agictl imports its helpers from the shared list; a module
        # left off it is not found there, and the assignment would leave no line.
        shared = _read(SETUP_SH).split("_VERSA_LIB_SHARED_PY=(", 1)[1].split(")", 1)[0].split()
        self.assertIn("model_change_log.py", shared)


class AgitopsOwnWriteIsRecordedToo(unittest.TestCase):
    def test_a_model_written_by_the_agent_settings_leaves_the_line(self):
        from agitop.data.agent_reader import AgentReader
        with tempfile.TemporaryDirectory() as folder:
            db = os.path.join(folder, "agents.db")
            con = sqlite3.connect(db)
            con.execute("CREATE TABLE agents (name TEXT PRIMARY KEY, model TEXT, timeout_minutes INTEGER, updated_at TEXT)")
            con.execute("INSERT INTO agents (name, model) VALUES ('coa', 'claude-opus-5.5')")
            con.commit()
            con.close()
            reader = AgentReader(db, os.path.join(folder, "cycles.db"))
            notes = []
            with patch.object(model_change_log, "note", side_effect=lambda *a, **k: notes.append(a)):
                self.assertTrue(reader.update_agent_field("coa", "model", None))
                self.assertTrue(reader.update_agent_field("coa", "model", "grok-4.7"))
                self.assertTrue(reader.update_agent_field("coa", "timeout_minutes", 60))
            self.assertEqual(notes, [("coa", "claude-opus-5.5", "", "agitop agent settings"),
                                     ("coa", "", "grok-4.7", "agitop agent settings")])


class AnUpdateKeepsTheMachinesDefaultModel(unittest.TestCase):
    """`resolve_update_default_model` in setup.sh, run on sample files."""

    def _function(self) -> str:
        text = _read(SETUP_SH)
        start = text.index("\nresolve_update_default_model() {\n") + 1
        return text[start:text.index("\n}\n", start) + 3]

    def _resolve(self, from_source, ini_text=None, env_text=None):
        with tempfile.TemporaryDirectory() as folder:
            ini, env = os.path.join(folder, "setup.ini"), os.path.join(folder, "paths.env")
            if ini_text is not None:
                Path(ini).write_text(ini_text, encoding="utf-8")
            if env_text is not None:
                Path(env).write_text(env_text, encoding="utf-8")
            script = f'{self._function()}\nresolve_update_default_model "$1" "$2" "$3"\n'
            done = subprocess.run(["bash", "-c", script, "x", from_source, ini, env],
                                  capture_output=True, text=True, timeout=30)
            return done.stdout.strip()

    def test_the_deployed_file_wins_over_the_file_beside_setup(self):
        ini = "[versavoice]\nmodel=not-this\n[system]\nmode=cloud\nmodel= claude-opus-5.5 \n[other]\nmodel=nor-this\n"
        self.assertEqual(self._resolve("grok-4.7", ini, 'VERSA_DEFAULT_MODEL="gpt-6-sol"\n'), "claude-opus-5.5")

    def test_then_the_default_the_machine_runs_on_now(self):
        # COA Setup writes the deployed file only when it has a `model=` line; paths.env always.
        self.assertEqual(self._resolve("grok-4.7", "[system]\nmodel=\n", 'A="1"\nVERSA_DEFAULT_MODEL="gpt-6-sol"\n'),
                         "gpt-6-sol")
        self.assertEqual(self._resolve("grok-4.7", "[system]\nmode=cloud\n", "VERSA_DEFAULT_MODEL='gpt-6-sol'\n"),
                         "gpt-6-sol")

    def test_then_the_file_beside_setup_as_before(self):
        self.assertEqual(self._resolve("grok-4.7"), "grok-4.7")
        self.assertEqual(self._resolve("grok-4.7", "[system]\nmodel=\n", 'VERSA_DEFAULT_MODEL=""\n'), "grok-4.7")
        self.assertEqual(self._resolve("", "[system]\nmodel=\n"), "")

    def test_it_is_used_for_an_update_only_before_paths_env_is_written(self):
        text = _read(SETUP_SH)
        block = text.index('if [ "${UPDATE_MODE}" = true ]; then\n  _upd_default_model="$(resolve_update_default_model "${INI_SYSTEM_MODEL}")"')
        self.assertLess(text.index("INI_SYSTEM_MODEL=\"$(ini_get system model '')\""), block)
        self.assertLess(block, text.index('VERSA_DEFAULT_MODEL="${INI_SYSTEM_MODEL}"'))

    def test_an_update_assigns_no_model_to_coa(self):
        # The one statement in setup.sh that writes COA's model is for a new install and an empty model.
        text = _read(SETUP_SH)
        writes = [line for line in text.splitlines() if "UPDATE agents SET model" in line]
        self.assertEqual(len(writes), 1)
        self.assertIn("WHERE name='coa' AND (model IS NULL OR TRIM(model)='')", writes[0])
        guard_open = text.rindex("\nif [ \"${UPDATE_MODE}\" = false ]; then", 0, text.index(writes[0]))
        guard_close = text.index("fi  # end UPDATE_MODE=false guard (Step 9)")
        self.assertLess(guard_open, text.index(writes[0]))
        self.assertLess(text.index(writes[0]), guard_close)
        self.assertNotIn("set-model", text)


if __name__ == "__main__":
    unittest.main()
