"""The public links are held in one file and read from there (state_coa_operations_guide.md §1.2).

Run:  python -m unittest harness.tests.test_public_links   (from core-infra)
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.dirname(CORE_INFRA)
sys.path.insert(0, CORE_INFRA)
sys.path.insert(0, os.path.join(CORE_INFRA, "agictl"))

import public_links  # noqa: E402

THE_FILE = os.path.join(CORE_INFRA, "public_links.py")
SKILLS = ("founder_story.md", "security_protocol.md", "versa_agi_operations_guide.md")


def read(path):
    with open(path, encoding="utf-8", errors="replace") as handle:
        return handle.read()


class TestTheOnePlace(unittest.TestCase):
    def test_three_links_by_name(self):
        links = public_links.as_dict()
        self.assertEqual(sorted(links), ["presentation", "vision", "website"])
        for name, link in links.items():
            self.assertRegex(link, r"^https://[a-z0-9.-]+(/[A-Za-z0-9/_-]*)?$", name)
        self.assertEqual((links["website"], links["vision"], links["presentation"]),
                         (public_links.WEBSITE, public_links.VISION, public_links.PRESENTATION))

    def test_no_other_shipped_file_holds_a_link(self):
        """A link typed anywhere else would go on pointing at the old address after a change here."""
        hosts = {re.sub(r"^https://", "", link).split("/")[0] for link in public_links.as_dict().values()}
        found = []
        for folder, dirs, files in os.walk(SRC):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", "tests", "node_modules", ".git")]
            for name in files:
                path = os.path.join(folder, name)
                if path == THE_FILE or not name.endswith((".py", ".sh", ".md", ".ini", ".stock", ".json", ".txt", ".service")):
                    continue
                if name in ("setup.ini", "models.ini"):       # a machine's own settings, not shipped
                    continue
                text = read(path)
                if any(host in text for host in hosts):
                    found.append(os.path.relpath(path, SRC))
        self.assertEqual(found, [])

    def test_a_script_reads_a_link_by_running_the_file(self):
        for name, link in public_links.as_dict().items():
            done = subprocess.run([sys.executable, THE_FILE, name], capture_output=True, text=True)
            self.assertEqual((done.returncode, done.stdout), (0, link + "\n"))
        self.assertEqual(subprocess.run([sys.executable, THE_FILE, "other"], capture_output=True).returncode, 2)
        self.assertEqual(subprocess.run([sys.executable, THE_FILE], capture_output=True).returncode, 2)


class TestTheReaders(unittest.TestCase):
    def test_the_file_is_copied_where_the_harness_imports_from(self):
        setup = read(os.path.join(SRC, "setup.sh"))
        shared = setup.split("_VERSA_LIB_SHARED_PY=(", 1)[1].split(")", 1)[0].split()
        self.assertIn("public_links.py", shared)
        self.assertIn("provider_runtime.py", shared)      # it imports the file, so both must be there

    def test_the_request_header_reads_it(self):
        import provider_runtime
        self.assertEqual(provider_runtime.OPENROUTER_HEADERS["HTTP-Referer"], public_links.WEBSITE)

    def test_the_skills_name_the_command_and_no_link(self):
        for name in SKILLS:
            text = read(os.path.join(CORE_INFRA, "skills", name))
            self.assertIn("agictl system links", text, name)
            self.assertNotIn("https://versa-agi", text, name)

    def test_the_command_prints_the_three_links(self):
        if importlib.util.find_spec("click") is None:
            self.skipTest("click is not installed in this interpreter")
        from click.testing import CliRunner
        import agictl.cli as cli
        for caller in ("coa", "agi-jo"):
            env = {"AGICTL_AGENT_USER": caller}
            result = CliRunner().invoke(cli.cli, ["system", "links"], env=env)
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertEqual(json.loads(result.output), {"success": True, **public_links.as_dict()})

    def test_the_provider_script_writes_the_link_from_the_file(self):
        """Its own function, cut out and run on a temp file."""
        script = read(os.path.join(SRC, "providers", "openrouter.sh"))
        start = script.index("_openrouter_site_url() {")
        end = script.index("\n}\n", script.index("_openrouter_write_attribution_env() {")) + 3
        with tempfile.TemporaryDirectory() as tmp:
            env_file = os.path.join(tmp, "provider_keys.env")
            with open(env_file, "w", encoding="utf-8") as out:
                out.write("OPENROUTER_API_KEY=x\nOR_SITE_URL=https://old.example.com\n")
            program = os.path.join(tmp, "providers", "run.sh")
            os.makedirs(os.path.dirname(program))
            os.symlink(CORE_INFRA, os.path.join(tmp, "core-infra"))
            with open(program, "w", encoding="utf-8") as out:
                out.write("warn() { echo \"WARN $*\"; }\n" + script[start:end]
                          + f"\n_openrouter_write_attribution_env '{env_file}'\n")
            done = subprocess.run(["bash", program], capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertNotIn("WARN", done.stdout)
            written = read(env_file).splitlines()
        self.assertIn(f"OR_SITE_URL={public_links.WEBSITE}", written)
        self.assertIn("OR_APP_NAME=Versa AGi", written)
        self.assertIn("OPENROUTER_API_KEY=x", written)
        self.assertEqual(len([line for line in written if line.startswith("OR_SITE_URL=")]), 1)


if __name__ == "__main__":
    unittest.main()
