"""Local media: one shared skill, and a part of it for each model.

state_local_media.md §2.5 (the Primary User, 2026-12-23): each local media
model has its own guidance beside the steps every model shares. A model is
named to an agent only where it is installed, with the part that is its own.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)

import model_media_ingest as media  # noqa: E402
from harness.skill_loader import read_skill  # noqa: E402

SKILLS = os.path.join(CORE_INFRA, "skills")


def models_ini(folder, bundles):
    path = os.path.join(folder, "models.ini")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("[media_bundles]\n")
        for key, recipe in bundles.items():
            fh.write(f"{key} = {json.dumps({'recipe': recipe, 'class': 'media'})}\n")
    return path


class TestParts(unittest.TestCase):
    def test_every_shipped_recipe_has_a_part(self):
        self.assertEqual(set(media.MEDIA_PARTS),
                         {media.RECIPE_QWEN_IMAGE, media.RECIPE_FLUX, media.RECIPE_LTX_25})
        for recipe in set(media._STOCK_KEY_RECIPES.values()):
            self.assertTrue(media.media_part(recipe), recipe)

    def test_every_stock_key_has_a_recipe(self):
        self.assertEqual(set(media._STOCK_KEY_RECIPES), set(media.STOCK_MEDIA_CATALOG_KEYS))

    def test_a_part_is_a_file_the_agent_can_load_by_that_name(self):
        for recipe, part in media.MEDIA_PARTS.items():
            self.assertEqual(part, f"local_media/{recipe}")
            text = read_skill(part, SKILLS)
            self.assertFalse(text.startswith("ERROR:"), text[:120])
            self.assertIn("Part of `local_media`.", text)

    def test_no_part_file_without_a_recipe(self):
        files = {name[:-3] for name in os.listdir(os.path.join(SKILLS, "local_media")) if name.endswith(".md")}
        self.assertEqual(files, set(media.MEDIA_PARTS))

    def test_a_part_names_its_keys_and_its_sheet(self):
        for key, recipe in media._STOCK_KEY_RECIPES.items():
            text = read_skill(media.MEDIA_PARTS[recipe], SKILLS)
            self.assertIn(f"`{key}`", text, key)
        for recipe, key in ((media.RECIPE_QWEN_IMAGE, media.CATALOG_KEY_QWEN_IMAGE),
                            (media.RECIPE_FLUX, media.CATALOG_KEY_FLUX),
                            (media.RECIPE_LTX_25, media.CATALOG_KEY_LTX)):
            self.assertIn(f"agictl model media usage {key}", read_skill(media.MEDIA_PARTS[recipe], SKILLS))

    def test_a_part_says_the_licence(self):
        self.assertIn("Apache-2.0", read_skill("local_media/qwen_image_2512", SKILLS))
        self.assertIn("**Licence: non-commercial.**", read_skill("local_media/flux1_dev", SKILLS))
        self.assertIn("LTX-2 community licence", read_skill("local_media/ltx_2_5_distilled", SKILLS))

    def test_a_part_gives_the_agent_no_command_for_root(self):
        # Importing a model is the Primary User's, in agitop.
        for part in media.MEDIA_PARTS.values():
            text = read_skill(part, SKILLS)
            self.assertNotIn("sudo", text)
            self.assertNotIn("model media import", text)

    def test_one_machines_figures_are_not_the_rule(self):
        # TD-ME-03: a measurement names the machine it was made on.
        self.assertIn("On the one machine this was measured on", read_skill("local_media/qwen_image_2512", SKILLS))
        self.assertIn("Measured on one machine with a 32 GB card", read_skill("local_media/ltx_2_5_distilled", SKILLS))

    def test_the_sheet_names_the_skill_and_the_part(self):
        for key, recipe in media._STOCK_KEY_RECIPES.items():
            sheet = media.media_usage(key)
            self.assertEqual(sheet["skill"], "local_media")
            self.assertEqual(sheet["part"], media.MEDIA_PARTS[recipe])


class TestInstalled(unittest.TestCase):
    def installed(self, bundles, topology="local"):
        with tempfile.TemporaryDirectory() as folder:
            return media.installed_media(models_ini(folder, bundles), topology)

    def test_only_what_is_installed_is_named(self):
        got = self.installed({media.CATALOG_KEY_FLUX: media.RECIPE_FLUX})
        self.assertEqual(got["where"], "this machine")
        self.assertEqual([m["key"] for m in got["models"]], ["flux1-dev"])
        row = got["models"][0]
        self.assertEqual(row["part"], "local_media/flux1_dev")
        self.assertEqual(row["makes"], "picture")
        self.assertEqual(row["sheet"], "agictl model media usage flux1-dev")
        self.assertNotIn("note", row)
        self.assertNotIn("qwen", json.dumps(got))

    def test_three_ltx_keys_share_one_part(self):
        got = self.installed({media.CATALOG_KEY_LTX: media.RECIPE_LTX_25,
                              media.CATALOG_KEY_LTX_Q8: media.RECIPE_LTX_25})
        self.assertEqual({m["part"] for m in got["models"]}, {"local_media/ltx_2_5_distilled"})
        self.assertEqual({m["makes"] for m in got["models"]}, {"film with sound"})

    def test_a_model_the_owner_added_has_no_part_and_says_what_to_do(self):
        got = self.installed({"my-model": "unknown"})
        row = got["models"][0]
        self.assertIsNone(row["part"])
        self.assertIsNone(row["sheet"])
        self.assertIn("COA can write a skill for this model", row["note"])

    def test_a_stock_key_recorded_without_a_recipe_still_gets_its_part(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "models.ini")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write('[media_bundles]\nqwen-image-2512 = {"class":"media"}\n')
            got = media.installed_media(path, "local")
        self.assertEqual(got["models"][0]["part"], "local_media/qwen_image_2512")

    def test_nothing_installed_says_who_adds_one(self):
        got = self.installed({})
        self.assertEqual(got["models"], [])
        self.assertIn("Model Manager, Media Import", got["note"])
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(media.installed_media(os.path.join(folder, "none.ini"), "local")["models"], [])

    def test_a_client_of_a_gpu_host_is_told_the_models_are_there(self):
        got = self.installed({}, topology="client")
        self.assertEqual(got["where"], "gpu host")
        self.assertEqual([m["key"] for m in got["models"]], list(media._STOCK_KEY_RECIPES))
        self.assertIn("recorded there", got["note"])

    def test_a_client_with_its_own_record_lists_that(self):
        got = self.installed({media.CATALOG_KEY_FLUX: media.RECIPE_FLUX}, topology="client")
        self.assertEqual([m["key"] for m in got["models"]], ["flux1-dev"])
        self.assertNotIn("note", got)


class TestSharedSkill(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = read_skill("local_media", SKILLS)

    def test_it_names_no_model(self):
        # The machine says which models are here; the skill does not.
        for key in media.STOCK_MEDIA_CATALOG_KEYS:
            self.assertNotIn(key, self.text)

    def test_it_sends_the_agent_to_the_list_and_the_part(self):
        self.assertIn("agictl model media installed", self.text)
        self.assertIn('**Load it before you write the brief:** `agictl_load_skill("<part>")`', self.text)
        self.assertLess(self.text.index("agictl model media installed"), self.text.index("## 2. Write the brief"))

    def test_it_says_what_to_do_with_a_model_that_has_no_part(self):
        self.assertIn("tell COA, who can write a skill for that model (`skill_authoring`)", self.text)


class TestCommand(unittest.TestCase):
    def test_the_command_reads_this_machines_record(self):
        with open(os.path.join(CORE_INFRA, "agictl", "cli.py"), encoding="utf-8") as fh:
            source = fh.read()
        self.assertIn('@model_media.command("installed")', source)
        self.assertIn("installed_media(_resolve_models_ini_path(), _resolve_topology())", source)


if __name__ == "__main__":
    unittest.main()
