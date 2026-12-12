"""The two setup.ini files agree before setup reads either (state_coa_first_login.md §11.10).

A machine has the installed file (agitop and agictl write it) and the file
beside setup.sh (a person may edit it; setup reads it first). Until 3.15.0 a
run that started with the two apart used the file's value without a word: a
key changed in agitop was put back to the old one by the next update.

Now, for every setting that differs, the side that changed since the two last
agreed is taken, written to the other file, and named to the person.

Every file here is a temporary one. Nothing on this machine is read or written.

Run:  python3 -m unittest harness.tests.test_setup_ini_compare   (from core-infra)
"""
from __future__ import annotations

import io
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)

import setup_ini_compare as sic  # noqa: E402

SETUP_SH = os.path.join(os.path.dirname(CORE_INFRA), "setup.sh")
MODULE = os.path.join(CORE_INFRA, "setup_ini_compare.py")

OLD_KEY = "xai-sample-OLDOLDOLD-1111"
NEW_KEY = "xai-sample-NEWNEWNEW-2222"
HAND_KEY = "xai-sample-BYHANDBYHAND-3333"

BASE = f"""# Versa AGi setup
[versavoice]
api_token=vv-sample-token-AAAA

[system]
# the model new agents get
model=grok-4.7
mode=cloud

[third_party]
xai_api_key={OLD_KEY}
xai_enabled=true

[local_ai]
hf_token=
"""


def _write(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


class _Files(unittest.TestCase):
    """A file beside setup.sh, an installed file and the record, all temporary."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.source = os.path.join(self.tmp.name, "src-setup.ini")
        self.installed = os.path.join(self.tmp.name, "etc-setup.ini")
        self.agreed = os.path.join(self.tmp.name, "setup.ini.agreed")
        _write(self.source, BASE)
        _write(self.installed, BASE)
        self._clock = 1_800_000_000
        self._stamp(self.source)
        self._stamp(self.installed)

    def _stamp(self, path: str, later: bool = False) -> None:
        """Give the file a modification time; `later` makes it the newest so far."""
        if later:
            self._clock += 100
        os.utime(path, (self._clock, self._clock))

    def _change(self, path: str, old: str, new: str) -> None:
        text = _read(path)
        self.assertIn(old, text)
        _write(path, text.replace(old, new))
        self._stamp(path, later=True)

    def _last_run_agreed(self) -> None:
        sic.record(self.installed, self.agreed, self.source)

    def _compare(self, dry_run: bool = False) -> list:
        return sic.compare(self.source, self.installed, self.agreed, dry_run)

    def _value(self, path: str, section: str, key: str):
        return sic.read_ini(path).get((section, key))


class WhichSideIsTaken(_Files):
    def test_nothing_differs_nothing_is_said_or_written(self):
        self._last_run_agreed()
        before = (_read(self.source), _read(self.installed),
                  os.path.getmtime(self.source), os.path.getmtime(self.installed))
        self.assertEqual(self._compare(), [])
        self.assertEqual(before, (_read(self.source), _read(self.installed),
                                  os.path.getmtime(self.source), os.path.getmtime(self.installed)))

    def test_a_key_changed_in_agitop_is_kept_and_reaches_the_file(self):
        """The case reported: the next update put the old key back."""
        self._last_run_agreed()
        self._change(self.installed, OLD_KEY, NEW_KEY)
        # The file beside setup.sh is then touched for another reason: it is the newer file.
        self._stamp(self.source, later=True)
        lines = self._compare()
        self.assertEqual(self._value(self.installed, "third_party", "xai_api_key"), NEW_KEY)
        self.assertEqual(self._value(self.source, "third_party", "xai_api_key"), NEW_KEY)
        self.assertTrue(any("changed on this machine" in line and "kept" in line for line in lines), lines)

    def test_a_value_edited_in_the_file_is_taken_and_reaches_the_machine(self):
        self._last_run_agreed()
        self._change(self.source, "model=grok-4.7", "model=qwen3.6:35b")
        # agitop then saves something else: the installed file is the newer one.
        self._stamp(self.installed, later=True)
        lines = self._compare()
        self.assertEqual(self._value(self.installed, "system", "model"), "qwen3.6:35b")
        self.assertEqual(self._value(self.source, "system", "model"), "qwen3.6:35b")
        self.assertTrue(any("changed in the file beside setup.sh" in line and "taken" in line
                            for line in lines), lines)

    def test_each_setting_is_decided_on_its_own(self):
        self._last_run_agreed()
        self._change(self.installed, OLD_KEY, NEW_KEY)
        self._change(self.source, "model=grok-4.7", "model=qwen3.6:35b")
        self._compare()
        for path in (self.source, self.installed):
            self.assertEqual(self._value(path, "third_party", "xai_api_key"), NEW_KEY)
            self.assertEqual(self._value(path, "system", "model"), "qwen3.6:35b")

    def test_changed_on_both_sides_the_file_written_last_wins(self):
        self._last_run_agreed()
        self._change(self.installed, OLD_KEY, NEW_KEY)
        self._change(self.source, OLD_KEY, HAND_KEY)          # the file is written last
        lines = self._compare()
        self.assertEqual(self._value(self.installed, "third_party", "xai_api_key"), HAND_KEY)
        self.assertTrue(any("changed on both sides" in line and "written last" in line for line in lines))

        self._last_run_agreed()
        self._change(self.source, HAND_KEY, OLD_KEY)
        self._change(self.installed, HAND_KEY, NEW_KEY)       # the machine is written last
        self._compare()
        self.assertEqual(self._value(self.source, "third_party", "xai_api_key"), NEW_KEY)

    def test_changed_on_both_sides_at_the_same_moment_the_machine_wins(self):
        self._last_run_agreed()
        self._change(self.installed, OLD_KEY, NEW_KEY)
        self._change(self.source, OLD_KEY, HAND_KEY)
        os.utime(self.installed, (self._clock, self._clock))
        self._compare()
        self.assertEqual(self._value(self.source, "third_party", "xai_api_key"), NEW_KEY)

    def test_with_no_record_the_file_written_last_wins(self):
        """The first run of this version on a machine: nothing was noted yet."""
        self._change(self.installed, OLD_KEY, NEW_KEY)
        lines = self._compare()
        self.assertEqual(self._value(self.source, "third_party", "xai_api_key"), NEW_KEY)
        self.assertTrue(any("no record" in line for line in lines), lines)

        self._change(self.source, "mode=cloud", "mode=local")
        os.remove(self.agreed) if os.path.exists(self.agreed) else None
        self._compare()
        self.assertEqual(self._value(self.installed, "system", "mode"), "local")

    def test_with_no_record_an_empty_value_never_replaces_a_filled_one(self):
        self._change(self.installed, "hf_token=", "hf_token=hf_sampleSAMPLEsample")
        self._change(self.source, "mode=cloud", "mode=local")      # the file is the newer one
        lines = self._compare()
        self.assertEqual(self._value(self.source, "local_ai", "hf_token"), "hf_sampleSAMPLEsample")
        self.assertEqual(self._value(self.installed, "local_ai", "hf_token"), "hf_sampleSAMPLEsample")
        self.assertTrue(any("holds a value" in line for line in lines), lines)

    def test_with_a_record_a_value_cleared_on_purpose_stays_cleared(self):
        self._last_run_agreed()
        self._change(self.source, f"xai_api_key={OLD_KEY}", "xai_api_key=")
        self._compare()
        self.assertEqual(self._value(self.installed, "third_party", "xai_api_key"), "")

    def test_a_record_that_cannot_be_read_counts_as_no_record(self):
        _write(self.agreed, "{ not json")
        self._change(self.installed, OLD_KEY, NEW_KEY)
        self._compare()
        self.assertEqual(self._value(self.source, "third_party", "xai_api_key"), NEW_KEY)


class WhatIsWritten(_Files):
    def test_only_the_changed_line_changes(self):
        self._last_run_agreed()
        self._change(self.installed, OLD_KEY, NEW_KEY)
        self._compare()
        self.assertEqual(_read(self.source), BASE.replace(OLD_KEY, NEW_KEY),
                         "comments, order and every other line stay")

    def test_a_setting_only_the_machine_holds_is_added_to_the_file(self):
        self._last_run_agreed()
        self._change(self.installed, "xai_enabled=true\n",
                     "xai_enabled=true\ngroq_api_key=gsk-sample-ZZZZ9999\n")
        _write(self.installed, _read(self.installed) + "\n[features]\nremote_ide=false\n")
        lines = self._compare()
        self.assertEqual(self._value(self.source, "third_party", "groq_api_key"), "gsk-sample-ZZZZ9999")
        self.assertEqual(self._value(self.source, "features", "remote_ide"), "false")
        text = _read(self.source)
        self.assertLess(text.index("groq_api_key="), text.index("[local_ai]"),
                        "added inside its own section")
        self.assertTrue(any("2 setting(s) only this machine holds" in line for line in lines), lines)

    def test_a_setting_only_the_file_holds_is_left_alone(self):
        self._last_run_agreed()
        self._change(self.source, "mode=cloud\n", "mode=cloud\nnote_to_self=kept\n")
        self.assertEqual(self._compare(), [])
        self.assertIsNone(self._value(self.installed, "system", "note_to_self"))

    def test_the_same_key_name_in_two_sections_is_not_mixed_up(self):
        both = BASE + "\n[openrouter]\nenabled=true\n\n[groq]\nenabled=true\n"
        _write(self.source, both)
        _write(self.installed, both)
        self._last_run_agreed()
        self._change(self.installed, "[groq]\nenabled=true", "[groq]\nenabled=false")
        self._compare()
        self.assertEqual(self._value(self.source, "openrouter", "enabled"), "true")
        self.assertEqual(self._value(self.source, "groq", "enabled"), "false")

    def test_a_dry_run_reports_and_changes_nothing(self):
        self._last_run_agreed()
        self._change(self.installed, OLD_KEY, NEW_KEY)
        before = (_read(self.source), _read(self.installed))
        lines = self._compare(dry_run=True)
        self.assertEqual(before, (_read(self.source), _read(self.installed)))
        self.assertTrue(any("would be kept" in line for line in lines), lines)
        self.assertIn("Nothing was changed (dry run).", lines)

    def test_one_file_missing_or_both_the_same_file_is_no_comparison(self):
        """A new installation has no installed file: the file beside setup.sh is used as it is."""
        os.remove(self.installed)
        self.assertEqual(self._compare(), [])
        self.assertEqual(_read(self.source), BASE)
        self.assertEqual(sic.compare(self.source, self.source, self.agreed), [])


class WhatThePersonIsTold(_Files):
    def test_no_key_or_token_is_printed(self):
        self._last_run_agreed()
        self._change(self.installed, OLD_KEY, NEW_KEY)
        self._change(self.source, "api_token=vv-sample-token-AAAA", "api_token=vv-sample-token-BBBB")
        text = "\n".join(self._compare())
        for secret in (OLD_KEY, NEW_KEY, "vv-sample-token-AAAA", "vv-sample-token-BBBB"):
            self.assertNotIn(secret, text)
        self.assertIn("…2222", text)
        self.assertIn("…1111", text)
        self.assertIn("[third_party] xai_api_key", text)
        self.assertIn("[versavoice] api_token", text)

    def test_a_short_secret_shows_nothing_of_itself(self):
        self.assertEqual(sic.shown("api_key", "abc12345"), "(set)")
        self.assertEqual(sic.shown("api_key", ""), "(empty)")

    def test_an_ordinary_setting_is_shown_as_it_is(self):
        self._last_run_agreed()
        self._change(self.source, "model=grok-4.7", "model=qwen3.6:35b")
        text = "\n".join(self._compare())
        self.assertIn("qwen3.6:35b", text)
        self.assertIn("grok-4.7", text)
        self.assertIn("Both files now agree.", text)


class TheRecord(_Files):
    def test_it_holds_hashes_and_never_a_value(self):
        self._last_run_agreed()
        text = _read(self.agreed)
        self.assertNotIn(OLD_KEY, text)
        self.assertNotIn("vv-sample-token-AAAA", text)
        self.assertNotIn("grok-4.7", text)
        values = json.loads(text)["values"]
        self.assertEqual(values["third_party\x1fxai_api_key"], sic.value_hash(OLD_KEY))

    def test_only_its_owner_can_read_it(self):
        self._last_run_agreed()
        self.assertEqual(stat.S_IMODE(os.stat(self.agreed).st_mode), 0o600)

    def test_at_the_end_of_a_run_the_file_takes_what_was_installed(self):
        """What a run writes goes to the installed file; the two must still end the same."""
        self._change(self.installed, "mode=cloud", "mode=local")
        self._change(self.installed, "xai_enabled=true\n", "xai_enabled=true\nnew_in_stock=1\n")
        self._last_run_agreed()
        self.assertEqual(self._value(self.source, "system", "mode"), "local")
        self.assertEqual(self._value(self.source, "third_party", "new_in_stock"), "1")
        self.assertEqual(self._compare(), [], "the next run starts with nothing to report")

    def test_run_after_run(self):
        self._last_run_agreed()
        self._change(self.installed, OLD_KEY, NEW_KEY)                    # agitop
        self._compare()
        self._last_run_agreed()
        self._change(self.source, "model=grok-4.7", "model=qwen3.6:35b")  # by hand
        self._compare()
        self._last_run_agreed()
        self.assertEqual(self._compare(), [])
        self.assertEqual(sic.read_ini(self.source), sic.read_ini(self.installed))
        self.assertEqual(self._value(self.installed, "third_party", "xai_api_key"), NEW_KEY)
        self.assertEqual(self._value(self.installed, "system", "model"), "qwen3.6:35b")

    def test_a_restored_backup_is_a_change_on_this_machine(self):
        self._last_run_agreed()
        self._change(self.installed, OLD_KEY, NEW_KEY)
        self._compare()
        self._last_run_agreed()
        self._change(self.installed, NEW_KEY, OLD_KEY)     # restore.sh puts the older file back
        self._compare()
        self.assertEqual(self._value(self.source, "third_party", "xai_api_key"), OLD_KEY)


class AsSetupRunsIt(_Files):
    def test_the_two_commands(self):
        self._last_run_agreed()
        self._change(self.installed, OLD_KEY, NEW_KEY)
        out = io.StringIO()
        with redirect_stdout(out):
            code = sic.main(["compare", "--source", self.source, "--installed", self.installed,
                             "--agreed", self.agreed])
        self.assertEqual(code, 0)
        self.assertIn("changed on this machine", out.getvalue())
        self.assertNotIn(NEW_KEY, out.getvalue())
        os.remove(self.agreed)
        self.assertEqual(sic.main(["record", "--source", self.source, "--installed", self.installed,
                                   "--agreed", self.agreed]), 0)
        self.assertTrue(os.path.isfile(self.agreed))

    def test_record_with_no_installed_file_does_nothing(self):
        os.remove(self.installed)
        self.assertEqual(sic.main(["record", "--installed", self.installed, "--agreed", self.agreed]), 0)
        self.assertFalse(os.path.exists(self.agreed))

    def _run_hook(self, dry_run: bool = False, module: str = MODULE) -> subprocess.CompletedProcess:
        """setup.sh's own `_setup_ini_compare`, on the sample files."""
        text = _read(SETUP_SH)
        found = re.search(r"^_setup_ini_compare\(\) \{\n.*?^\}\n", text, re.S | re.M)
        self.assertIsNotNone(found, "setup.sh no longer has _setup_ini_compare")
        script = "\n".join([
            "set -euo pipefail",
            'warn() { echo "WARN: $*"; }',
            "chown_repo_config() { :; }",
            f'SRC_CORE_INFRA="{os.path.dirname(module)}"',
            f'INI_FILE="{self.source}"',
            f'INI_FILE_FALLBACK="{self.installed}"',
            f'SETUP_INI_AGREED="{self.agreed}"',
            f'SETUP_INI_PENDING="{os.path.join(self.tmp.name, "setup.ini.pending")}"',
            f'DRY_RUN={"true" if dry_run else "false"}',
            'SETUP_INI_COMPARE_NOTICE="${SETUP_INI_COMPARE_NOTICE:-}"',
            found.group(0),
            "_setup_ini_compare",
            'echo "NOTICE<<${SETUP_INI_COMPARE_NOTICE}>>"',
            "echo REACHED_THE_END",
        ])
        env = {k: v for k, v in os.environ.items() if k != "SETUP_INI_COMPARE_NOTICE"}
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=env, timeout=60)

    def test_setups_own_step_brings_the_files_to_agree_and_keeps_the_notice(self):
        self._last_run_agreed()
        self._change(self.installed, OLD_KEY, NEW_KEY)
        done = self._run_hook()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("did not agree", done.stdout)
        self.assertEqual(self._value(self.source, "third_party", "xai_api_key"), NEW_KEY)
        notice = done.stdout.split("NOTICE<<", 1)[1]
        self.assertIn("changed on this machine", notice, "kept for the closing summary")
        self.assertNotIn(NEW_KEY, done.stdout)

    def test_setups_own_step_says_nothing_when_they_agree(self):
        self._last_run_agreed()
        done = self._run_hook()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("WARN", done.stdout)
        self.assertIn("NOTICE<<>>", done.stdout)

    def test_setups_own_step_changes_nothing_on_a_dry_run(self):
        self._last_run_agreed()
        self._change(self.installed, OLD_KEY, NEW_KEY)
        done = self._run_hook(dry_run=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self._value(self.source, "third_party", "xai_api_key"), OLD_KEY)
        self.assertIn("would be kept", done.stdout)

    def test_a_failure_is_a_warning_and_setup_goes_on(self):
        self._change(self.installed, OLD_KEY, NEW_KEY)
        done = self._run_hook(module=os.path.join(self.tmp.name, "nowhere", "setup_ini_compare.py"))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("could not be compared", done.stdout)
        self.assertIn("REACHED_THE_END", done.stdout)
        self.assertEqual(self._value(self.source, "third_party", "xai_api_key"), OLD_KEY)


class _FakeSetKey:
    """Stands in for `agictl system set-key`. Nothing on this machine is run."""

    def __init__(self, answer=None, code=0, raises=None):
        self.calls = []
        self.answer = {"success": True} if answer is None else answer
        self.code = code
        self.raises = raises

    def __call__(self, argv, input="", **kwargs):
        self.calls.append((list(argv), input))
        if self.raises:
            raise self.raises
        return subprocess.CompletedProcess(argv, self.code, stdout=json.dumps(self.answer) + "\n", stderr="")


class AKeyReachesThePlacesAgentsRead(_Files):
    """§11.12: setup.ini is not where an agent's cycle gets a key. `set-key` is given it."""

    def setUp(self):
        super().setUp()
        self.pending = os.path.join(self.tmp.name, "setup.ini.pending")
        self.keys_env = os.path.join(self.tmp.name, "provider_keys.env")
        _write(self.keys_env, f"XAI_API_KEY={OLD_KEY}\n")
        self.set_key = _FakeSetKey()

    def _compare(self, dry_run: bool = False) -> list:
        return sic.compare(self.source, self.installed, self.agreed, dry_run, self.pending)

    def _apply(self, keys_env=None) -> list:
        return sic.apply(self.installed, self.pending, self.keys_env if keys_env is None else keys_env,
                         "/nowhere/agictl", runner=self.set_key)

    def test_a_key_changed_in_the_file_is_noted_by_name_only(self):
        self._last_run_agreed()
        self._change(self.source, OLD_KEY, HAND_KEY)
        self._compare()
        self.assertEqual(sic.load_pending(self.pending), [("third_party", "xai_api_key")])
        self.assertNotIn(HAND_KEY, _read(self.pending))
        self.assertEqual(stat.S_IMODE(os.stat(self.pending).st_mode), 0o600)

    def test_it_is_given_to_set_key_on_standard_input_and_never_as_an_argument(self):
        self._last_run_agreed()
        self._change(self.source, OLD_KEY, HAND_KEY)
        self._compare()
        lines = self._apply()
        self.assertEqual(len(self.set_key.calls), 1)
        argv, sent = self.set_key.calls[0]
        self.assertEqual(argv, ["/nowhere/agictl", "system", "set-key", "xai", "--stdin"])
        self.assertEqual(sent, HAND_KEY + "\n")
        self.assertNotIn(HAND_KEY, " ".join(argv))
        text = "\n".join(lines)
        self.assertIn("now in use on this machine", text)
        self.assertIn("…3333", text)
        self.assertNotIn(HAND_KEY, text)
        self.assertFalse(os.path.exists(self.pending), "nothing left noted")

    def test_a_key_changed_on_the_machine_is_not_given_again(self):
        """agitop and set-key already wrote every place."""
        self._last_run_agreed()
        self._change(self.installed, OLD_KEY, NEW_KEY)
        _write(self.keys_env, f"XAI_API_KEY={NEW_KEY}\n")
        self._compare()
        self.assertEqual(self._apply(), [])
        self.assertEqual(self.set_key.calls, [])
        self.assertFalse(os.path.exists(self.pending))

    def test_an_ordinary_setting_changed_in_the_file_is_not_given_to_set_key(self):
        self._last_run_agreed()
        self._change(self.source, "model=grok-4.7", "model=qwen3.6:35b")
        self._compare()
        self.assertEqual(self._apply(), [])
        self.assertEqual(self.set_key.calls, [])

    def test_a_dry_run_notes_nothing(self):
        self._last_run_agreed()
        self._change(self.source, OLD_KEY, HAND_KEY)
        self._compare(dry_run=True)
        self.assertFalse(os.path.exists(self.pending))

    def test_a_key_set_key_refuses_stays_noted_and_the_person_is_told_how(self):
        self._last_run_agreed()
        self._change(self.source, OLD_KEY, HAND_KEY)
        self._compare()
        self.set_key = _FakeSetKey({"success": False, "error": f"refused {HAND_KEY}"}, code=1)
        text = "\n".join(self._apply())
        self.assertIn("could NOT be put in use", text)
        self.assertIn("sudo agictl system set-key xai --stdin", text)
        self.assertNotIn(HAND_KEY, text, "not even when set-key repeats it")
        self.assertEqual(sic.load_pending(self.pending), [("third_party", "xai_api_key")])
        # The next run tries again, and this time it is taken.
        self.set_key = _FakeSetKey()
        self.assertIn("now in use", "\n".join(self._apply()))
        self.assertFalse(os.path.exists(self.pending))

    def test_agictl_missing_is_a_line_and_not_a_crash(self):
        self._last_run_agreed()
        self._change(self.source, OLD_KEY, HAND_KEY)
        self._compare()
        self.set_key = _FakeSetKey(raises=FileNotFoundError(2, "No such file or directory"))
        text = "\n".join(self._apply())
        self.assertIn("could NOT be put in use", text)
        self.assertTrue(os.path.exists(self.pending))

    def test_a_key_cleared_in_the_file_is_not_sent_and_agents_keep_theirs(self):
        self._last_run_agreed()
        self._change(self.source, f"xai_api_key={OLD_KEY}", "xai_api_key=")
        self._compare()
        text = "\n".join(self._apply())
        self.assertEqual(self.set_key.calls, [])
        self.assertIn("cleared in the file", text)
        self.assertFalse(os.path.exists(self.pending))

    def test_a_key_switches_its_provider_on_as_everywhere_else(self):
        """The system's rule: a provider with a key is on (setup's heal step, set-key, agitop)."""
        off = BASE.replace("xai_enabled=true", "xai_enabled=false")
        _write(self.source, off)
        _write(self.installed, off)
        self._last_run_agreed()
        self._change(self.source, OLD_KEY, HAND_KEY)
        self._compare()
        self._apply()
        self.assertEqual([(c[0][3], c[1]) for c in self.set_key.calls], [("xai", HAND_KEY + "\n")])

    def test_a_key_setup_ini_holds_and_the_keys_file_lacks_is_given_too(self):
        """COA-MDL-16: xai.sh wrote setup.ini only, so the agents never had the key."""
        _write(self.keys_env, "OPENAI_API_KEY=sk-sample-other\n")
        text = "\n".join(self._apply())
        self.assertEqual([c[0][3] for c in self.set_key.calls], ["xai"])
        self.assertEqual(self.set_key.calls[0][1], OLD_KEY + "\n")
        self.assertIn("in setup.ini but not in the keys file agents use", text)
        self.assertNotIn(OLD_KEY, text)

    def test_no_keys_file_at_all_counts_as_lacking(self):
        self._apply(keys_env=os.path.join(self.tmp.name, "none.env"))
        self.assertEqual([c[0][3] for c in self.set_key.calls], ["xai"])

    def test_a_key_the_keys_file_holds_is_left_alone(self):
        self.assertEqual(self._apply(), [])
        self.assertEqual(self.set_key.calls, [])

    def test_the_gemini_key_changed_in_the_file_is_given_to_set_key(self):
        both = BASE.replace("[third_party]\n", "[third_party]\ngoogle_api_key=AIza-sample-OLD-7777\n")
        _write(self.source, both)
        _write(self.installed, both)
        self._last_run_agreed()
        self._change(self.source, "AIza-sample-OLD-7777", "AIza-sample-NEW-8888")
        self._compare()
        self._apply()
        self.assertEqual([(c[0][3], c[1]) for c in self.set_key.calls], [("gemini", "AIza-sample-NEW-8888\n")])

    def test_the_versavoice_token_is_left_to_the_updates_own_step(self):
        self._last_run_agreed()
        self._change(self.source, "api_token=vv-sample-token-AAAA", "api_token=vv-sample-token-BBBB")
        self._compare()
        self.assertFalse(os.path.exists(self.pending))

    def _run_apply_hook(self, fake_agictl_body: str) -> subprocess.CompletedProcess:
        """setup.sh's own `_setup_ini_apply_keys`, with a stand-in `agictl` first on PATH."""
        text = _read(SETUP_SH)
        found = re.search(r"^_setup_ini_apply_keys\(\) \{\n.*?^\}\n", text, re.S | re.M)
        self.assertIsNotNone(found, "setup.sh no longer has _setup_ini_apply_keys")
        bin_dir = os.path.join(self.tmp.name, "bin")
        os.makedirs(bin_dir)
        fake = os.path.join(bin_dir, "agictl")
        _write(fake, "#!/bin/bash\n" + fake_agictl_body)
        os.chmod(fake, 0o755)
        script = "\n".join([
            "set -euo pipefail",
            'warn() { echo "WARN: $*"; }',
            'info() { echo "INFO: $*"; }',
            f'SRC_CORE_INFRA="{CORE_INFRA}"',
            f'SETUP_INI_INSTALLED="{self.installed}"',
            f'SETUP_INI_PENDING="{self.pending}"',
            f'SETUP_INI_KEYS_ENV="{self.keys_env}"',
            "DRY_RUN=false",
            'SETUP_INI_COMPARE_NOTICE=""',
            found.group(0),
            "_setup_ini_apply_keys",
            'echo "NOTICE<<${SETUP_INI_COMPARE_NOTICE}>>"',
        ])
        env = {k: v for k, v in os.environ.items() if k != "SETUP_INI_COMPARE_NOTICE"}
        env["PATH"] = bin_dir + os.pathsep + env.get("PATH", "")
        return subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=env, timeout=60)

    def test_setups_own_step_sends_the_key_on_standard_input(self):
        self._last_run_agreed()
        self._change(self.source, OLD_KEY, HAND_KEY)
        self._compare()
        seen = os.path.join(self.tmp.name, "seen")
        done = self._run_apply_hook(
            f'echo "$*" > "{seen}.args"\nread -r line\necho "$line" > "{seen}.stdin"\n'
            'echo \'{"success": true}\'\n')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(_read(seen + ".args").strip(), "system set-key xai --stdin")
        self.assertEqual(_read(seen + ".stdin").strip(), HAND_KEY)
        self.assertIn("now in use on this machine", done.stdout)
        self.assertNotIn(HAND_KEY, done.stdout)
        self.assertIn("Keys from setup.ini:", done.stdout.split("NOTICE<<", 1)[1], "kept for the closing summary")

    def test_setups_own_step_is_silent_when_there_is_nothing_to_give(self):
        done = self._run_apply_hook('echo "must not run" >&2; exit 9\n')
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertNotIn("INFO", done.stdout)
        self.assertIn("NOTICE<<>>", done.stdout)


class TheProviderStep(unittest.TestCase):
    """§11.12: no "Update API key?"; every provider script writes the keys file and clears it."""

    @classmethod
    def setUpClass(cls):
        cls.setup = _read(SETUP_SH)
        cls.providers = os.path.join(os.path.dirname(SETUP_SH), "providers")

    def test_setup_no_longer_asks_update_api_key(self):
        self.assertNotIn('confirm "Update API key?"', self.setup)

    def test_a_provider_that_stays_on_has_its_script_run(self):
        found = re.search(r"^  _provider_prompt\(\) \{\n.*?^  \}\n", self.setup, re.S | re.M)
        self.assertIsNotNone(found)
        body = found.group(0)
        keep = body.index('confirm "Keep ${display} enabled?"')
        enable = body.index('confirm "Enable ${display}?"')
        run = body.index('bash "${script}"\n')
        between = body[keep:enable]
        self.assertEqual(between.count("return"), 1, "only a no to Keep leaves before the script runs")
        self.assertLess(enable, run)

    def test_every_provider_script_writes_its_key_where_agents_read_it(self):
        for name, var in (("xai", "XAI"), ("openai", "OPENAI"), ("anthropic", "ANTHROPIC"),
                          ("openrouter", "OPENROUTER")):
            text = _read(os.path.join(self.providers, f"{name}.sh"))
            self.assertIn("/etc/versa-agi/provider_keys.env", text, name)
            self.assertIn(f'echo "{var}_API_KEY=${{api_key}}"', text, name)
            self.assertIn(f"'/^{var}_API_KEY=/d'", text, f"{name}: the key goes when the provider is removed")
            done = subprocess.run(["bash", "-n", os.path.join(self.providers, f"{name}.sh")],
                                  capture_output=True, text=True, timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)

    def test_the_keys_are_given_after_the_provider_step_and_before_the_catalog_is_rebuilt(self):
        call = self.setup.index("\n_setup_ini_apply_keys\n")
        self.assertLess(self.setup.index('section "Step 9d — Providers"'), call)
        self.assertLess(self.setup.index('section "Update — VV Token Injection"'), call)
        self.assertLess(call, self.setup.index('section "Model Catalog — Reconcile, Baseline & Sync"'))
        self.assertLess(call, self.setup.index("setup_ini_compare.py\" record"))


class WhereSetupCallsIt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = _read(SETUP_SH)

    def test_setup_sh_is_still_valid_bash(self):
        done = subprocess.run(["bash", "-n", SETUP_SH], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_the_comparison_runs_before_any_value_is_read(self):
        call = self.text.index("\n_setup_ini_compare\n")
        split = self.text.index('_split_gemini_section "${INI_FILE}"')
        self.assertLess(split, call, "the old [gemini] section is split first")
        reads = [m.start() for m in re.finditer(r"\$\(ini_get ", self.text)]
        self.assertTrue(reads)
        self.assertLess(call, min(reads), "no value is read before the two files agree")

    def test_the_comparison_runs_before_the_git_update_reruns_setup(self):
        self.assertLess(self.text.index("\n_setup_ini_compare\n"), self.text.index('exec "$0" "${_reexec_args[@]}"'))
        self.assertIn("export SETUP_INI_COMPARE_NOTICE", self.text, "the notice survives the re-run")

    def test_the_record_is_written_after_the_last_write_to_either_file(self):
        record = self.text.index("setup_ini_compare.py\" record")
        for earlier in ('cp -f "${SCRIPT_DIR}/setup.ini" "${INI_FILE}"',
                        "install_acceptance_persist_features \\",
                        "_install_acceptance_sync_source_ini\n"):
            self.assertIn(earlier, self.text)
            self.assertLess(self.text.rindex(earlier), record, earlier)
        guard = self.text.rfind("\nif ", 0, record)
        self.assertIn('"${DRY_RUN:-false}" != true', self.text[guard:record], "not on a dry run")

    def test_the_notice_is_repeated_in_the_closing_summary(self):
        summary = self.text.index("fi  # end install/update summary branch")
        again = self.text.index('echo "${SETUP_INI_COMPARE_NOTICE}"')
        self.assertLess(summary, again)
        self.assertLess(again, self.text.rindex("\nlicense_notice\n"))


if __name__ == "__main__":
    unittest.main()
