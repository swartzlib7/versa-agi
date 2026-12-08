"""`agictl project add` writes docs/production/state/_project.yml into a new project.

agictl runs as the system account and writes into COA's workspace as the COA
account. The COA account cannot read the system's code folder, so the template
is read by agictl and only its text is handed over (it was copied with `cp` run
as COA before 3.13.0, which failed with "Permission denied" on every install).
"""

import getpass
import os
import sys
import tempfile
import unittest
from unittest import mock

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)

try:
    sys.path.insert(0, os.path.join(CORE_INFRA, "agictl"))
    import agictl.cli as cli  # noqa: E402
except ImportError:  # no click in this interpreter; run under /opt/versa-agi/venv
    cli = None

TEMPLATE = os.path.join(CORE_INFRA, "skills", "production_statefold", "templates", "_project.yml")


@unittest.skipIf(cli is None, "click not installed in this interpreter")
class TestProjectScaffold(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.project = os.path.join(self._tmp.name, "proj")
        os.makedirs(self.project)
        self.dest = os.path.join(self.project, "docs", "production", "state", "_project.yml")
        patcher = mock.patch.object(cli.system_accounts, "coa_user", return_value=getpass.getuser())
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_file_has_the_shipped_template_text(self):
        cli._scaffold_production_statefold(self.project)
        with open(TEMPLATE, encoding="utf-8") as handle:
            shipped = handle.read()
        with open(self.dest, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), shipped)
        self.assertIn("doc_home: docs/production/state/", shipped)

    def test_the_writing_account_is_never_given_the_template_path(self):
        real = cli.subprocess.run
        seen = []

        def run(cmd, *args, **kwargs):
            seen.append(list(cmd))
            return real(cmd, *args, **kwargs)

        with mock.patch.object(cli.subprocess, "run", side_effect=run):
            cli._scaffold_production_statefold(self.project)
        self.assertTrue(seen)
        for cmd in seen:
            self.assertNotIn(TEMPLATE, cmd)
            self.assertFalse(any("production_statefold" in part for part in cmd), cmd)

    def test_without_a_template_the_same_stub_is_written(self):
        real_open = open

        def no_template(path, *args, **kwargs):
            if str(path).endswith(os.path.join("templates", "_project.yml")):
                raise PermissionError(13, "Permission denied", path)
            return real_open(path, *args, **kwargs)

        with mock.patch("builtins.open", side_effect=no_template):
            cli._scaffold_production_statefold(self.project)
        with open(self.dest, encoding="utf-8") as handle:
            text = handle.read()
        with open(TEMPLATE, encoding="utf-8") as handle:
            self.assertEqual(text, handle.read(), "the stub in cli.py and the shipped template must agree")

    def test_a_file_that_is_there_is_left_alone(self):
        os.makedirs(os.path.dirname(self.dest))
        with open(self.dest, "w", encoding="utf-8") as handle:
            handle.write("doc_home: design/state/\n")
        cli._scaffold_production_statefold(self.project)
        with open(self.dest, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "doc_home: design/state/\n")


if __name__ == "__main__":
    unittest.main()
