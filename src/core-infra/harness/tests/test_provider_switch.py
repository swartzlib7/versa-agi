"""A provider's on/off switch is kept in one place (state_coa_first_login.md COA-MDL-17).

The place is models.ini `[providers_site] enabled = a,b`. Until 3.15.0 setup and
the provider scripts also kept `<provider>_enabled` lines in setup.ini. The
stock template has no such lines, so every update dropped them from the
installed file and setup's keyed-provider step put them back, printing
"Healed" for four providers that had been on all along.

Now nothing writes those lines, setup reads the switch from models.ini, and
the lines still in a setup.ini are removed once.

Every file here is a temporary one, and `agictl` is a stand-in script. Nothing
on this machine is read or written.

Run:  python3 -m unittest harness.tests.test_provider_switch   (from core-infra)
"""
from __future__ import annotations

import json
import os
import re
import stat
import subprocess
import tempfile
import unittest

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.dirname(CORE_INFRA)
SETUP_SH = os.path.join(SRC, "setup.sh")
PROVIDERS = os.path.join(SRC, "providers")
COMMON_SH = os.path.join(PROVIDERS, "_common.sh")
SLUGS = ("xai", "openai", "anthropic", "openrouter")

MODELS = """# models
[providers]
xai = true|xAI|ChatXAI

[providers_site]
# SITE: providers the operator turned on.
enabled = google,xai

[catalog_custom]
grok-9 = xai|Grok 9
"""

SETUP_INI = """[system]
mode=cloud
xai_enabled=stays: not in third_party

[third_party]
# Credential store only.
enabled=true
xai_api_key=xai-sample-AAAA1111
openai_api_key=
anthropic_api_key=
openrouter_api_key=

[search]
enabled=true
"""


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _write(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _site(path: str) -> list[str]:
    """The provider names switched on in a models.ini, in file order."""
    on: list[str] = []
    inside = False
    for line in _read(path).splitlines():
        if line.startswith("["):
            inside = line.strip() == "[providers_site]"
        elif inside and re.match(r"\s*enabled\s*=", line):
            on += [p.strip() for p in line.split("=", 1)[1].split(",") if p.strip()]
    return on


def _functions(*names: str) -> str:
    """setup.sh's own top-level functions, as written there."""
    text = _read(SETUP_SH)
    out = []
    for name in names:
        found = re.search(rf"^{re.escape(name)}\(\) \{{\n.*?^\}}\n", text, re.S | re.M)
        if found is None:
            raise AssertionError(f"setup.sh no longer has {name}")
        out.append(found.group(0))
    return "\n".join(out)


class TheSwitchHelpers(unittest.TestCase):
    """The provider scripts' helpers (providers/_common.sh) and setup's reader."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.models = os.path.join(self.tmp.name, "models.ini")
        _write(self.models, MODELS)

    def _common(self, body: str) -> subprocess.CompletedProcess:
        script = f'set -euo pipefail\nsource "{COMMON_SH}"\n{body}\n'
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=60)

    def _is_on(self, slug: str) -> bool:
        done = self._common(f'provider_site_enabled {slug} "{self.models}" && echo on || echo off')
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip() == "on"

    def test_on_adds_the_provider_and_keeps_every_other_line(self):
        done = self._common(f'provider_site_set openrouter on "{self.models}"')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(_site(self.models), ["google", "xai", "openrouter"])
        after = _read(self.models)
        for kept in ("xai = true|xAI|ChatXAI", "# SITE: providers the operator turned on.",
                     "[catalog_custom]", "grok-9 = xai|Grok 9"):
            self.assertIn(kept, after)

    def test_on_twice_is_the_same_as_once(self):
        self._common(f'provider_site_set xai on "{self.models}"')
        self.assertEqual(_site(self.models), ["google", "xai"])

    def test_off_takes_the_provider_out_and_leaves_the_others(self):
        done = self._common(f'provider_site_set xai off "{self.models}"')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(_site(self.models), ["google"])
        self.assertFalse(self._is_on("xai"))
        self.assertTrue(self._is_on("google"))

    def test_off_for_the_last_provider_leaves_an_empty_list(self):
        self._common(f'provider_site_set xai off "{self.models}"; provider_site_set google off "{self.models}"')
        self.assertEqual(_site(self.models), [])
        self.assertIn("[providers_site]", _read(self.models))

    def test_several_enabled_lines_become_one(self):
        _write(self.models, MODELS.replace("enabled = google,xai", "enabled=google\nenabled = xai , google"))
        self._common(f'provider_site_set openai on "{self.models}"')
        self.assertEqual(_site(self.models), ["google", "xai", "openai"])
        self.assertEqual(len(re.findall(r"^\s*enabled\s*=", _read(self.models), re.M)), 1)

    def test_a_file_without_the_section_gets_it_on_on_and_is_left_alone_on_off(self):
        plain = "[providers]\nxai = true|xAI|ChatXAI\n"
        _write(self.models, plain)
        self._common(f'provider_site_set xai off "{self.models}"')
        self.assertEqual(_read(self.models), plain)
        self._common(f'provider_site_set xai on "{self.models}"')
        self.assertEqual(_site(self.models), ["xai"])

    def test_a_missing_file_is_not_an_error(self):
        gone = os.path.join(self.tmp.name, "none.ini")
        done = self._common(f'provider_site_set xai on "{gone}"; provider_site_enabled xai "{gone}" || echo off')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), "off")
        self.assertFalse(os.path.exists(gone))

    def test_the_file_keeps_its_mode(self):
        os.chmod(self.models, 0o640)
        self._common(f'provider_site_set openai on "{self.models}"')
        self.assertEqual(stat.S_IMODE(os.stat(self.models).st_mode), 0o640)

    def test_both_files_are_written_when_both_are_named(self):
        second = os.path.join(self.tmp.name, "source-models.ini")
        _write(second, MODELS)
        self._common(f'provider_site_set anthropic on "{self.models}" "{second}"')
        self.assertIn("anthropic", _site(self.models))
        self.assertIn("anthropic", _site(second))

    def test_setup_reads_the_switch_the_same_way(self):
        script = "\n".join([
            "set -euo pipefail",
            _functions("enable_site_provider", "site_provider_enabled"),
            f'for s in google xai openai; do site_provider_enabled "$s" "{self.models}" && echo "$s on" || echo "$s off"; done',
            f'enable_site_provider openai "{self.models}"',
            f'site_provider_enabled openai "{self.models}" && echo "openai on"',
        ])
        done = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.split("\n")[:4], ["google on", "xai on", "openai off", "openai on"])
        self.assertTrue(self._is_on("openai"), "what setup writes, the provider scripts read")

    def test_a_name_that_is_part_of_another_is_not_on(self):
        _write(self.models, MODELS.replace("enabled = google,xai", "enabled = openrouter"))
        self.assertFalse(self._is_on("open"))
        self.assertFalse(self._is_on("router"))
        self.assertTrue(self._is_on("openrouter"))


class TheKeyedProviderStep(unittest.TestCase):
    """setup.sh `_heal_keyed_third_party_providers`: a provider with a key is on."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        t = self.tmp.name
        self.installed = os.path.join(t, "etc-setup.ini")
        self.keys_env = os.path.join(t, "provider_keys.env")
        self.models = os.path.join(t, "etc-models.ini")
        self.src = os.path.join(t, "src")
        os.makedirs(self.src)
        self.source = os.path.join(self.src, "setup.ini")
        self.source_models = os.path.join(self.src, "models.ini")
        _write(self.installed, SETUP_INI)
        _write(self.source, SETUP_INI)
        _write(self.models, MODELS)
        _write(self.source_models, MODELS)
        _write(self.keys_env, "XAI_API_KEY=xai-sample-AAAA1111\n")
        self.bin = os.path.join(t, "bin")
        os.makedirs(self.bin)
        self.calls = os.path.join(t, "agictl.calls")
        self.listing = os.path.join(t, "providers.json")
        self._agictl_reports(xai=True, openai=False, anthropic=False, openrouter=False)
        _write(os.path.join(self.bin, "agictl"), "\n".join([
            "#!/bin/bash",
            f'echo "$*" >> "{self.calls}"',
            f'if [ "$1 $2" = "provider list" ]; then cat "{self.listing}"; fi',
            "exit 0", ""]))
        os.chmod(os.path.join(self.bin, "agictl"), 0o755)

    def _agictl_reports(self, **on: bool) -> None:
        _write(self.listing, json.dumps(
            {"success": True, "providers": [{"slug": s, "enabled": v} for s, v in on.items()]}))

    def _run(self, *steps: str) -> subprocess.CompletedProcess:
        script = "\n".join([
            "set -euo pipefail",
            'ok() { echo "OK: $*"; }',
            'info() { echo "INFO: $*"; }',
            f'SETUP_INI_INSTALLED="{self.installed}"',
            f'SETUP_INI_KEYS_ENV="{self.keys_env}"',
            f'MODELS_INI_INSTALLED="{self.models}"',
            f'INI_FILE="{self.source}"',
            f'SCRIPT_DIR="{self.src}"',
            _functions("enable_site_provider", "site_provider_enabled",
                       "_heal_keyed_third_party_providers", "_retire_provider_enabled_lines"),
            *(steps or ("_heal_keyed_third_party_providers",)),
        ])
        env = dict(os.environ)
        env["PATH"] = self.bin + os.pathsep + env.get("PATH", "")
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=env, timeout=60)

    def _enable_calls(self) -> list[str]:
        if not os.path.exists(self.calls):
            return []
        return [c for c in _read(self.calls).splitlines() if c.startswith("provider enable")]

    def test_a_keyed_provider_that_is_on_is_left_alone_and_nothing_is_said(self):
        before = {p: _read(p) for p in (self.installed, self.source, self.models, self.source_models)}
        done = self._run()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout, "")
        self.assertEqual(self._enable_calls(), [])
        for path, text in before.items():
            self.assertEqual(_read(path), text, path)

    def test_an_update_that_rewrote_the_installed_file_changes_nothing(self):
        # What every update does: the installed setup.ini comes back from the
        # template, which has no <provider>_enabled line. This printed
        # "Healed xai" at each update before.
        self.assertNotIn("xai_enabled", _read(self.installed).split("[third_party]")[1])
        for _ in range(3):
            done = self._run()
            self.assertEqual(done.stdout, "")
        self.assertEqual(self._enable_calls(), [])

    def test_a_keyed_provider_that_is_off_is_switched_on_in_models_ini(self):
        _write(self.keys_env, "XAI_API_KEY=xai-sample-AAAA1111\nOPENROUTER_API_KEY=or-sample-BBBB2222\n")
        done = self._run()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("openrouter", _site(self.models))
        self.assertIn("openrouter", _site(self.source_models))
        self.assertEqual(self._enable_calls(), ["provider enable openrouter --no-sync"])
        self.assertIn("OK: openrouter switched on: it has a key", done.stdout)
        self.assertNotIn("xai switched on", done.stdout)
        self.assertNotIn("or-sample-BBBB2222", done.stdout)

    def test_it_writes_no_switch_line_into_any_setup_ini(self):
        _write(self.keys_env, "OPENROUTER_API_KEY=or-sample-BBBB2222\nOPENAI_API_KEY=sk-sample-CCCC3333\n")
        self._run()
        for path in (self.installed, self.source):
            text = _read(path)
            for slug in SLUGS:
                self.assertNotIn(f"\n{slug}_enabled=true", text, path)

    def test_the_third_party_section_is_switched_on_with_it(self):
        off = SETUP_INI.replace("# Credential store only.\nenabled=true", "# Credential store only.\nenabled=false")
        _write(self.installed, off)
        _write(self.source, off)
        done = self._run()
        self.assertIn("xai switched on", done.stdout, "the section's own switch was off")
        for path in (self.installed, self.source):
            section = _read(path).split("[third_party]")[1].split("[search]")[0]
            self.assertIn("\nenabled=true\n", section, path)
        self.assertIn("[search]\nenabled=true", _read(self.installed), "another section's line is not touched")
        self.assertEqual(self._run().stdout, "", "and the next run is quiet")

    def test_a_provider_without_a_key_stays_off(self):
        _write(self.keys_env, "")
        _write(self.installed, SETUP_INI.replace("xai_api_key=xai-sample-AAAA1111", "xai_api_key="))
        _write(self.models, MODELS.replace("enabled = google,xai", "enabled = google"))
        done = self._run()
        self.assertEqual(done.stdout, "")
        self.assertEqual(_site(self.models), ["google"])
        self.assertEqual(self._enable_calls(), [])

    def test_an_empty_key_line_is_not_a_key(self):
        # Until this change an empty `openai_api_key=` came back as the word
        # "false", which counted as a key: the provider was switched on.
        _write(self.keys_env, "")
        self.assertIn("\nopenai_api_key=\n", _read(self.installed))
        done = self._run()
        self.assertNotIn("openai switched on", done.stdout)
        self.assertNotIn("openai", _site(self.models))

    def test_a_key_in_the_installed_setup_ini_counts(self):
        _write(self.keys_env, "")
        _write(self.models, MODELS.replace("enabled = google,xai", "enabled = google"))
        done = self._run()
        self.assertIn("xai switched on", done.stdout)
        self.assertIn("xai", _site(self.models))

    def test_a_key_only_in_the_file_beside_setup_does_not_count(self):
        _write(self.keys_env, "")
        _write(self.installed, SETUP_INI.replace("xai_api_key=xai-sample-AAAA1111", "xai_api_key="))
        _write(self.models, MODELS.replace("enabled = google,xai", "enabled = google"))
        done = self._run()
        self.assertEqual(done.stdout, "")
        self.assertEqual(_site(self.models), ["google"])

    def test_agictl_saying_off_is_enough_to_switch_it_on_again(self):
        self._agictl_reports(xai=False)
        done = self._run()
        self.assertIn("xai switched on", done.stdout)
        self.assertEqual(self._enable_calls(), ["provider enable xai --no-sync"])

    def test_the_count_is_given_once_at_the_end(self):
        _write(self.keys_env, "XAI_API_KEY=a-sample-1\nOPENAI_API_KEY=b-sample-2\nANTHROPIC_API_KEY=c-sample-3\n")
        done = self._run()
        self.assertEqual(done.stdout.count("switched on: it has a key"), 2)
        self.assertIn("INFO: Providers switched on because they hold a key: 2", done.stdout)
        self.assertNotIn("Healed", done.stdout)
        self.assertNotIn("out of sync", done.stdout)

    # ── the retired lines ──

    OLD = ("openrouter_enabled=true\nanthropic_enabled=true\nopenai_enabled = false\nxai_enabled=true\n")

    def _with_old_lines(self, path: str) -> None:
        _write(path, SETUP_INI.replace("xai_api_key=xai-sample-AAAA1111\n",
                                       "xai_api_key=xai-sample-AAAA1111\n" + self.OLD))

    def test_the_retired_lines_leave_both_files_and_the_person_is_told_once(self):
        self._with_old_lines(self.installed)
        self._with_old_lines(self.source)
        done = self._run("_retire_provider_enabled_lines")
        self.assertEqual(done.returncode, 0, done.stderr)
        for path in (self.installed, self.source):
            self.assertEqual(_read(path), SETUP_INI, path)
        self.assertEqual(done.stdout.count("INFO:"), 1)
        self.assertIn("8 retired provider switch line(s) removed", done.stdout)

    def test_the_same_named_line_in_another_section_stays(self):
        self._with_old_lines(self.source)
        self._run("_retire_provider_enabled_lines")
        self.assertIn("xai_enabled=stays: not in third_party", _read(self.source))
        self.assertIn("[third_party]\n# Credential store only.\nenabled=true\n", _read(self.source))

    def test_a_file_named_twice_is_counted_once(self):
        self._with_old_lines(self.source)   # INI_FILE and SCRIPT_DIR/setup.ini are this one file
        done = self._run("_retire_provider_enabled_lines")
        self.assertIn("4 retired provider switch line(s) removed", done.stdout)

    def test_files_without_the_lines_are_not_rewritten_and_nothing_is_said(self):
        before = (os.stat(self.installed).st_mtime_ns, os.stat(self.source).st_mtime_ns)
        done = self._run("_retire_provider_enabled_lines")
        self.assertEqual(done.stdout, "")
        self.assertEqual((os.stat(self.installed).st_mtime_ns, os.stat(self.source).st_mtime_ns), before)

    def test_after_the_lines_are_gone_the_keyed_step_is_still_quiet(self):
        self._with_old_lines(self.source)
        done = self._run("_heal_keyed_third_party_providers", "_retire_provider_enabled_lines",
                         "_heal_keyed_third_party_providers", "_heal_keyed_third_party_providers")
        self.assertEqual(done.stdout.count("INFO:"), 1, done.stdout)
        self.assertNotIn("switched on", done.stdout)


class NothingKeepsTheOldSwitch(unittest.TestCase):
    """Read from the shipped files: no writer and no reader of `<provider>_enabled` is left."""

    @classmethod
    def setUpClass(cls):
        cls.setup = _read(SETUP_SH)

    def _shell_files(self) -> dict[str, str]:
        files = {name: _read(os.path.join(PROVIDERS, f"{name}.sh")) for name in SLUGS}
        files["setup.sh"] = self.setup
        files["setup_providers.sh"] = _read(os.path.join(SRC, "setup_providers.sh"))
        files["uninstall_providers.sh"] = _read(os.path.join(SRC, "uninstall_providers.sh"))
        files["_common.sh"] = _read(COMMON_SH)
        return files

    def test_no_script_writes_a_provider_switch_into_setup_ini(self):
        writers = re.compile(
            r"(ini_set third_party \S*_enabled|s/\^\$?\{?\w*\}?_enabled=\.\*/|_enabled=true/\}|_enabled=false/\})")
        for name, text in self._shell_files().items():
            self.assertIsNone(writers.search(text), f"{name} still writes a <provider>_enabled line")

    def test_no_script_reads_a_provider_switch_from_setup_ini(self):
        readers = re.compile(r"ini_get third_party \"?\$?\{?\w*\}?_enabled")
        for name, text in self._shell_files().items():
            self.assertIsNone(readers.search(text), f"{name} still reads a <provider>_enabled line")

    def test_the_template_has_no_such_line(self):
        stock = _read(os.path.join(SRC, "setup.ini.stock"))
        for slug in SLUGS:
            self.assertNotIn(f"{slug}_enabled", stock)
        self.assertIn("Provider activation lives in models.ini [providers_site]", stock)

    def test_every_provider_script_sets_the_switch_in_models_ini(self):
        for slug in SLUGS:
            text = _read(os.path.join(PROVIDERS, f"{slug}.sh"))
            self.assertIn(f"\nprovider_site_set {slug} on\n", text, slug)
            self.assertIn(f"\n  provider_site_set {slug} off\n", text, f"{slug}: off when the provider is removed")
            done = subprocess.run(["bash", "-n", os.path.join(PROVIDERS, f"{slug}.sh")],
                                  capture_output=True, text=True, timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)

    def test_setups_questions_read_the_switch_from_models_ini(self):
        found = re.search(r"^  _provider_prompt\(\) \{\n.*?^  \}\n", self.setup, re.S | re.M)
        self.assertIsNotNone(found)
        body = found.group(0)
        self.assertIn('site_provider_enabled "${slug}" && current=true', body)
        self.assertNotIn("ini_key", body)
        self.assertNotIn("sed -i", body, "setup's question writes nothing into setup.ini")
        for slug in SLUGS:
            self.assertRegex(self.setup, rf'_provider_prompt "{slug}"\s+"[^"]+"\s+"\$\{{PROVIDERS_DIR\}}/{slug}\.sh"\n')

    def test_the_lines_are_retired_before_the_installed_file_is_rewritten(self):
        retire = self.setup.index("\n  _retire_provider_enabled_lines\n")
        self.assertLess(retire, self.setup.index("agictl system reconcile-config", retire - 1) + 1)
        self.assertLess(self.setup.index('section "Model Catalog — Reconcile, Baseline & Sync"'), retire)

    def test_the_scripts_are_valid_bash(self):
        for path in (SETUP_SH, COMMON_SH, os.path.join(SRC, "setup_providers.sh"),
                     os.path.join(SRC, "uninstall_providers.sh")):
            done = subprocess.run(["bash", "-n", path], capture_output=True, text=True, timeout=60)
            self.assertEqual(done.returncode, 0, f"{path}: {done.stderr}")

    def test_the_upgrade_reader_of_old_files_is_still_there(self):
        # A machine coming from a version that kept the lines: `agictl model
        # migrate` carries them into [providers_site] (catalog_compat).
        compat = _read(os.path.join(CORE_INFRA, "catalog_compat.py"))
        self.assertIn('_get(cfg, "third_party", f"{slug}_enabled")', compat)


if __name__ == "__main__":
    unittest.main()
