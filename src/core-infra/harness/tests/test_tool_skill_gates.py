"""A tool's skill is offered only where the tool can be used.

- `local_media.md`: a media bundle is installed on this machine, or generation runs on
  the owner's GPU host (topology=client).
- `knowledge_search.md`: the knowledge tool is switched on ([knowledge] enabled).

Run:  python -m unittest harness.tests.test_tool_skill_gates   (from core-infra)
"""

import os
import sys
import tempfile
import unittest
from unittest.mock import patch

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)

from harness import triage  # noqa: E402

CATALOG = ('- "git_operations.md" — Git in a project\n'
           '- "knowledge_search.md" — Knowledge collections\n'
           '- "local_media.md" — Make a picture or a short film\n')


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.setup_ini = os.path.join(self.tmp.name, "setup.ini")
        self.models_ini = os.path.join(self.tmp.name, "models.ini")
        self.store = os.path.join(self.tmp.name, "media-models")
        env = {"AGICTL_SETUP_INI": self.setup_ini, "VERSA_MODELS_INI": self.models_ini,
               "VERSA_LOCAL_MEDIA_INSTALLED": "", "VERSA_DESKTOP_INSTALLED": "0",
               "AGICTL_AGENTS_DB": os.path.join(self.tmp.name, "none.db")}
        for item in (patch.dict(os.environ, env), patch.object(triage, "LOCAL_MEDIA_STORE", self.store)):
            item.start()
            self.addCleanup(item.stop)

    def _write(self, path, text):
        with open(path, "w", encoding="utf-8") as out:
            out.write(text)

    def _catalog(self, agent="coa"):
        path = os.path.join(self.tmp.name, "skills_catalog.md")
        self._write(path, CATALOG)
        with patch.object(triage, "_SKILLS_CATALOG_PATH", path), \
                patch.object(triage, "already_loaded_skill_names", return_value=set()):
            return triage.loadable_skills_catalog(agent)


class TestLocalMedia(Case):
    def test_not_offered_on_a_machine_with_no_bundle(self):
        self._write(self.setup_ini, "[local_ai]\ntopology=local\n")
        self._write(self.models_ini, "[catalog]\nsome-model = x\n\n[media_bundles]\n# none yet\n")
        self.assertFalse(triage.local_media_installed())
        catalog = self._catalog()
        self.assertNotIn("local_media", catalog)
        self.assertIn("git_operations.md", catalog)

    def test_not_offered_when_neither_file_is_there(self):
        self.assertFalse(triage.local_media_installed())

    def test_offered_once_a_bundle_is_recorded(self):
        self._write(self.models_ini, '[media_bundles]\nqwen-image-2512 = {"recipe": "qwen-image"}\n')
        self.assertTrue(triage.local_media_installed())
        self.assertIn("local_media.md", self._catalog())

    def test_a_row_in_another_section_is_not_a_bundle(self):
        self._write(self.models_ini, "[sycl_models]\nqwen = a,b,c\n[media_bundles]\n\n[other]\nx = 1\n")
        self.assertFalse(triage.local_media_installed())

    def test_offered_when_the_store_holds_a_bundle_the_record_lacks(self):
        os.makedirs(os.path.join(self.store, "flux1-dev"))
        self.assertFalse(triage.local_media_installed())      # a folder alone is not a bundle
        self._write(os.path.join(self.store, "flux1-dev", "bundle.json"), "{}")
        self.assertTrue(triage.local_media_installed())

    def test_offered_where_generation_runs_on_the_gpu_host(self):
        self._write(self.setup_ini, "[local_ai]\ntopology = client\n")
        self.assertTrue(triage.local_media_installed())

    def test_the_override_wins_both_ways(self):
        self._write(self.models_ini, '[media_bundles]\nflux1-dev = {}\n')
        with patch.dict(os.environ, {"VERSA_LOCAL_MEDIA_INSTALLED": "0"}):
            self.assertFalse(triage.local_media_installed())
        os.remove(self.models_ini)
        with patch.dict(os.environ, {"VERSA_LOCAL_MEDIA_INSTALLED": "1"}):
            self.assertTrue(triage.local_media_installed())

    def test_the_usage_sheets_name_the_skill_that_ships(self):
        import model_media_ingest
        for key in ("qwen-image-2512", "flux1-dev", "ltx-2.5-distilled"):
            skill = model_media_ingest.media_usage(key)["skill"]
            self.assertTrue(os.path.isfile(os.path.join(CORE_INFRA, "skills", skill + ".md")), skill)
            # And the model's own part of it (state_local_media.md §2.5).
            part = model_media_ingest.media_usage(key)["part"]
            self.assertTrue(os.path.isfile(os.path.join(CORE_INFRA, "skills", part + ".md")), part)


class TestKnowledge(Case):
    def test_offered_by_default(self):
        self.assertTrue(triage.knowledge_enabled())               # no settings file
        self._write(self.setup_ini, "[knowledge]\n# enabled is not set\n")
        self.assertTrue(triage.knowledge_enabled())
        self.assertIn("knowledge_search.md", self._catalog())

    def test_not_offered_while_the_tool_is_switched_off(self):
        self._write(self.setup_ini, "[browser]\nenabled=true\n[knowledge]\nenabled = false\n")
        self.assertFalse(triage.knowledge_enabled())
        catalog = self._catalog()
        self.assertNotIn("knowledge_search", catalog)
        self.assertIn("git_operations.md", catalog)

    def test_another_sections_switch_is_not_read(self):
        self._write(self.setup_ini, "[browser]\nenabled=false\n[knowledge]\nenabled=true\n")
        self.assertTrue(triage.knowledge_enabled())


if __name__ == "__main__":
    unittest.main()
