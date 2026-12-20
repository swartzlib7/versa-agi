"""The watchdog has no poise file.

The watchdog account runs no model, so the product ships no prompt for it. A
machine updated from an earlier version still has the installed copy and its
source, and `scripts/sync_poise.py` deletes both on every setup run.
"""

import importlib.util
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.dirname(CORE_INFRA)
SCRIPTS = os.path.join(CORE_INFRA, "scripts")


def _load():
    for folder in (CORE_INFRA, SCRIPTS):
        if folder not in sys.path:
            sys.path.insert(0, folder)
    spec = importlib.util.spec_from_file_location("sync_poise_under_test",
                                                  os.path.join(SCRIPTS, "sync_poise.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as handle:
        return handle.read()


class TestAnUpdatedMachine(unittest.TestCase):
    def setUp(self):
        self.sync = _load()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.poise = os.path.join(folder.name, "poise")
        self.product = os.path.join(folder.name, "core-infra")
        os.makedirs(os.path.join(self.poise, "agents"))
        os.makedirs(os.path.join(self.product, "config"))
        for name in ("coa.md", "task_protocol.md", "anchor_full.md", "watchdog.md",
                     os.path.join("agents", "jo.md"), os.path.join("agents", "watchdog.md")):
            with open(os.path.join(self.poise, name), "w", encoding="utf-8") as handle:
                handle.write("text\n")
        for name in ("coa_poise.md", "task_protocol.md", "watchdog_poise.md"):
            with open(os.path.join(self.product, "config", name), "w", encoding="utf-8") as handle:
                handle.write("text\n")
        for patched in (mock.patch.object(self.sync, "POISE_DIR", self.poise),
                        mock.patch.object(self.sync, "print", create=True)):   # the step says what it deleted
            patched.start()
            self.addCleanup(patched.stop)

    def left(self):
        found = []
        for base in (self.poise, self.product):
            for folder, _folders, files in os.walk(base):
                found += [os.path.relpath(os.path.join(folder, name), os.path.dirname(base)) for name in files]
        return sorted(found)

    def test_both_copies_are_deleted_and_nothing_else(self):
        before = self.left()
        deleted = self.sync.retire_watchdog_poise(self.product, "watchdog", "coa")
        self.assertEqual(sorted(deleted), sorted([os.path.join(self.poise, "watchdog.md"),
                                                  os.path.join(self.product, "config", "watchdog_poise.md")]))
        self.assertEqual(sorted(set(before) - set(self.left())),
                         ["core-infra/config/watchdog_poise.md", "poise/watchdog.md"])

    def test_a_second_run_and_a_new_install_find_nothing(self):
        self.sync.retire_watchdog_poise(self.product, "watchdog", "coa")
        self.assertEqual(self.sync.retire_watchdog_poise(self.product, "watchdog", "coa"), [])

    def test_the_file_is_found_by_the_accounts_own_name(self):
        os.rename(os.path.join(self.poise, "watchdog.md"), os.path.join(self.poise, "keeper.md"))
        deleted = self.sync.retire_watchdog_poise(self.product, "keeper", "coa")
        self.assertIn(os.path.join(self.poise, "keeper.md"), deleted)

    def test_a_poise_file_of_the_system_is_never_deleted(self):
        for account, coa in (("coa", "coa"), ("coa", "chief"), ("task_protocol", "coa"),
                             ("anchor_full", "coa"), ("", "coa")):
            self.sync.retire_watchdog_poise(self.product, account, coa)
            for name in ("coa.md", "task_protocol.md", "anchor_full.md"):
                self.assertTrue(os.path.isfile(os.path.join(self.poise, name)), (account, name))
        self.assertTrue(os.path.isfile(os.path.join(self.poise, "watchdog.md")))

    def test_a_subagents_poise_is_left(self):
        self.sync.retire_watchdog_poise(self.product, "watchdog", "coa")
        self.assertTrue(os.path.isfile(os.path.join(self.poise, "agents", "jo.md")))
        self.assertTrue(os.path.isfile(os.path.join(self.poise, "agents", "watchdog.md")))


class TestTheProduct(unittest.TestCase):
    def test_the_source_file_is_gone(self):
        self.assertFalse(os.path.exists(os.path.join(CORE_INFRA, "config", "watchdog_poise.md")))

    def test_the_run_removes_and_no_longer_deploys(self):
        text = _read(SCRIPTS, "sync_poise.py")
        body = text[text.index("def main()"):]
        self.assertIn("retire_watchdog_poise(core_infra, watchdog_user, coa_user)", body)
        self.assertNotIn("deploy_watchdog_poise", text)
        # Between the registry and the agents' refresh, as the deploy step was: on install and on update.
        self.assertLess(body.index("deploy_roles_registry"), body.index("retire_watchdog_poise"))
        self.assertLess(body.index("retire_watchdog_poise"), body.index("refresh_agent_poises"))

    def test_setup_runs_the_step_on_install_and_on_update(self):
        setup = _read(SRC, "setup.sh")
        call = setup.index('python3 "${SYNC_POISE}"')
        # Not inside a block that only a new install or only an update enters.
        before = setup[:call]
        last_condition = max(before.rfind('if [ "${UPDATE_MODE}" = false ]'),
                             before.rfind('if [ "${UPDATE_MODE}" = true ]'))
        self.assertIn("\nfi\n", before[last_condition:])

    def test_setup_names_the_file_nowhere(self):
        setup = _read(SRC, "setup.sh")
        self.assertNotIn("watchdog_poise", setup)
        self.assertNotIn("poise/watchdog.md", setup)

    def test_nothing_shipped_reads_the_file(self):
        named = []
        for folder, folders, files in os.walk(SRC):
            folders[:] = [name for name in folders if name not in ("__pycache__", "node_modules", ".git", "tests")]
            for name in files:
                if name in ("setup.ini", "models.ini") or not name.endswith(
                        (".py", ".sh", ".md", ".ini", ".stock", ".json", ".txt", ".service", ".timer")):
                    continue
                path = os.path.join(folder, name)
                try:
                    text = _read(path)
                except (OSError, UnicodeDecodeError):
                    continue
                if re.search(r"watchdog_poise|poise/watchdog\.md", text):
                    named.append(os.path.relpath(path, SRC))
        self.assertEqual(named, ["core-infra/scripts/sync_poise.py"])


if __name__ == "__main__":
    unittest.main()
