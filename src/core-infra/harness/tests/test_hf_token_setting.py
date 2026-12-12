"""The Hugging Face token can be set, changed and removed after install
(state_coa_first_login.md §11, COA-MDL-11).

`sudo agictl system set-key huggingface` writes `[local_ai] hf_token`, after
asking Hugging Face whose token it is. agitop API Keys has a field for it. Every
download hands the saved token to the Hugging Face tool.

No test here reads or writes this machine's own files: the setup file is a
temporary one, and Hugging Face is never asked.

Run:  cd core-infra
      python3 -m unittest harness.tests.test_hf_token_setting
"""

import configparser
import importlib.util
import json
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)
sys.path.insert(0, os.path.join(CORE_INFRA, "agictl"))

try:
    from click.testing import CliRunner
    import agictl.cli as agictl_cli  # noqa: E402
    import model_hf_ingest  # noqa: E402
except ImportError as exc:  # pragma: no cover
    raise unittest.SkipTest(f"click is not installed in this interpreter ({exc})")

OLD = "hf_" + "A" * 34
NEW = "hf_" + "b1" * 17

INI = """[system]
model=some-model

[local_ai]
gpu_backend=intel
hf_token={token}
sycl_port=8080

[search]
brave_api_key=
"""


class _SetKey(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.ini = os.path.join(self.dir.name, "setup.ini")
        self.write(INI.format(token=OLD))

    def write(self, text):
        with open(self.ini, "w") as f:
            f.write(text)

    def saved(self):
        cfg = configparser.ConfigParser()
        cfg.read(self.ini)
        return cfg.get("local_ai", "hf_token", fallback=None)

    def run_set_key(self, args, stdin=None, check=(True, "some-account"), euid=0):
        with mock.patch.object(agictl_cli.os, "geteuid", return_value=euid), \
                mock.patch.object(agictl_cli, "SETUP_INI_CANONICAL", self.ini), \
                mock.patch.object(agictl_cli, "_sync_ini_to_source") as self.sync, \
                mock.patch.object(agictl_cli, "_check_hf_token", return_value=check) as self.check, \
                mock.patch.object(agictl_cli, "_hf_sign_out") as self.sign_out:
            result = CliRunner().invoke(agictl_cli.cli, ["system", "set-key", "huggingface", *args], input=stdin)
        try:
            return result, json.loads(result.output)
        except ValueError:
            return result, {}


class TheTokenIsSavedChangedAndRemoved(_SetKey):
    def test_a_new_token_replaces_the_one_on_the_machine(self):
        result, out = self.run_set_key(["--stdin"], stdin=NEW + "\n")
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(self.saved(), NEW)
        self.assertTrue(out["success"])
        self.assertTrue(out["key_set"])
        self.assertIn("some-account", out["note"])
        self.check.assert_called_once_with(NEW)

    def test_the_answer_never_holds_the_token(self):
        result, _ = self.run_set_key(["--stdin"], stdin=NEW + "\n")
        self.assertNotIn(NEW, result.output)
        self.assertNotIn(OLD, result.output)

    def test_the_rest_of_the_file_is_left_as_it_was(self):
        self.run_set_key(["--stdin"], stdin=NEW + "\n")
        with open(self.ini) as f:
            self.assertEqual(f.read(), INI.format(token=NEW))

    def test_a_machine_without_the_line_gets_it(self):
        self.write(INI.replace("hf_token={token}\n", ""))
        result, _ = self.run_set_key(["--stdin"], stdin=NEW + "\n")
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(self.saved(), NEW)

    def test_the_file_beside_setup_is_brought_in_step(self):
        # An update takes its settings from that file; it must not put the old token back.
        self.run_set_key(["--stdin"], stdin=NEW + "\n")
        self.sync.assert_called_once_with(self.ini)

    def test_off_removes_the_token_and_the_sign_in_kept_from_setup(self):
        result, out = self.run_set_key(["off"])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(self.saved(), "")
        self.assertFalse(out["key_set"])
        self.check.assert_not_called()
        self.sign_out.assert_called_once_with()

    def test_saving_a_token_keeps_the_sign_in(self):
        self.run_set_key(["--stdin"], stdin=NEW + "\n")
        self.sign_out.assert_not_called()

    def test_the_argument_form_works_as_for_every_other_key(self):
        result, _ = self.run_set_key([NEW])
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(self.saved(), NEW)


class AWrongTokenChangesNothing(_SetKey):
    def test_a_token_hugging_face_refuses_is_not_saved(self):
        result, out = self.run_set_key(["--stdin"], stdin=NEW + "\n", check=(False, ""))
        self.assertEqual(result.exit_code, 1)
        self.assertIn("refused", out["error"])
        self.assertEqual(self.saved(), OLD)
        self.sync.assert_not_called()

    def test_something_that_is_not_a_token_is_refused_before_anyone_is_asked(self):
        for bad in ("not-a-token", "hf_short", "hf_" + "A" * 20 + " x", 'hf_AAAAAAAAAAAA"; rm'):
            with self.subTest(value=bad):
                result, out = self.run_set_key([bad])
                self.assertEqual(result.exit_code, 1)
                self.assertIn("does not look like", out["error"])
                self.assertEqual(self.saved(), OLD)
                self.check.assert_not_called()

    def test_a_token_is_saved_when_hugging_face_cannot_be_reached_and_the_answer_says_so(self):
        result, out = self.run_set_key(["--stdin"], stdin=NEW + "\n", check=(None, ""))
        self.assertEqual(result.exit_code, 0, result.output)
        self.assertEqual(self.saved(), NEW)
        self.assertIn("could not be reached", out["note"])

    def test_a_machine_without_local_models_gets_a_plain_refusal(self):
        self.write("[system]\nmodel=some-model\n")
        result, out = self.run_set_key(["--stdin"], stdin=NEW + "\n")
        self.assertEqual(result.exit_code, 1)
        self.assertIn("[local_ai]", json.dumps(out))
        self.assertNotIn(NEW, result.output)

    def test_root_is_still_required(self):
        result, out = self.run_set_key(["--stdin"], stdin=NEW + "\n", euid=1000)
        self.assertEqual(result.exit_code, 1)
        self.assertIn("requires root", out["error"])
        self.assertEqual(self.saved(), OLD)


class AskingHuggingFace(unittest.TestCase):
    """`_check_hf_token` with the network call replaced."""

    def _answer(self, side_effect=None, body=b'{"name": "some-account"}'):
        import urllib.request

        class _Resp:
            def __enter__(self_inner):
                return self_inner

            def __exit__(self_inner, *a):
                return False

            def read(self_inner):
                return body

        opener = mock.Mock(side_effect=side_effect) if side_effect else mock.Mock(return_value=_Resp())
        with mock.patch.object(urllib.request, "urlopen", opener):
            return agictl_cli._check_hf_token(NEW), opener

    def test_an_accepted_token_gives_the_account(self):
        answer, opener = self._answer()
        self.assertEqual(answer, (True, "some-account"))
        request = opener.call_args.args[0]
        self.assertEqual(request.full_url, "https://huggingface.co/api/whoami-v2")
        self.assertEqual(request.get_header("Authorization"), f"Bearer {NEW}")

    def test_a_refused_token(self):
        import urllib.error
        refused = urllib.error.HTTPError("u", 401, "Unauthorized", {}, None)
        self.assertEqual(self._answer(side_effect=refused)[0], (False, ""))

    def test_no_answer_is_not_a_refusal(self):
        import urllib.error
        for failure in (OSError("no route"), urllib.error.HTTPError("u", 503, "Unavailable", {}, None)):
            with self.subTest(failure=repr(failure)):
                self.assertEqual(self._answer(side_effect=failure)[0], (None, ""))


class EveryDownloadUsesTheSavedToken(unittest.TestCase):
    def test_the_download_environment_carries_the_token(self):
        with mock.patch.object(model_hf_ingest, "read_hf_token", return_value=NEW):
            env = model_hf_ingest.hf_download_env()
        self.assertEqual(env["HF_TOKEN"], NEW)
        self.assertEqual(env["HUGGING_FACE_HUB_TOKEN"], NEW)

    def test_without_a_token_nothing_is_added(self):
        with mock.patch.object(model_hf_ingest, "read_hf_token", return_value=""), \
                mock.patch.dict(os.environ, {}, clear=True):
            env = model_hf_ingest.hf_download_env()
        self.assertNotIn("HF_TOKEN", env)

    def test_the_token_is_read_from_the_setup_file_of_the_machine(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "setup.ini")
            with open(path, "w") as f:
                f.write(INI.format(token=NEW))
            clean = {k: v for k, v in os.environ.items() if k not in ("HF_TOKEN", "HUGGING_FACE_HUB_TOKEN")}
            with mock.patch.dict(os.environ, {**clean, "AGICTL_SETUP_INI": path}, clear=True):
                self.assertEqual(model_hf_ingest.read_hf_token(), NEW)

    def test_the_import_download_runs_with_that_environment(self):
        ran = {}

        def fake_run(cmd, **kwargs):
            ran.update(kwargs, cmd=cmd)
            return mock.Mock(returncode=0)

        with tempfile.TemporaryDirectory() as d:
            open(os.path.join(d, "model.gguf"), "w").close()
            with mock.patch.object(model_hf_ingest, "read_hf_token", return_value=NEW), \
                    mock.patch.object(model_hf_ingest.subprocess, "run", fake_run):
                model_hf_ingest.default_hf_download("some/repo", "model.gguf", d, "hf")
        self.assertEqual(ran["env"]["HF_TOKEN"], NEW)
        self.assertNotIn(NEW, " ".join(ran["cmd"]))

    def test_no_download_in_agictl_runs_without_it(self):
        with open(os.path.join(CORE_INFRA, "agictl", "cli.py")) as f:
            source = f.read()
        calls = [m.start() for m in re.finditer(r'\[hf_cmd, "download"', source)]
        self.assertTrue(calls)
        for at in calls:
            self.assertIn("env=hf_download_env()", source[at:at + 300])


@unittest.skipIf(importlib.util.find_spec("textual") is None,
                 "textual is not installed in this interpreter; agitop's interpreter runs this")
class TheFieldInApiKeys(unittest.TestCase):
    def setUp(self):
        from agitop.panels import api_keys_modal as akm
        self.akm = akm

    def test_the_status_line(self):
        self.assertIn("off to remove", self.akm.hf_token_status(OLD))
        self.assertNotIn(OLD, self.akm.hf_token_status(OLD))
        self.assertIn("Not set", self.akm.hf_token_status(""))

    def test_the_token_is_read_from_the_setup_file(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "setup.ini")
            with open(path, "w") as f:
                f.write(INI.format(token=OLD))
            self.assertEqual(self.akm._read_hf_token(path), OLD)
            self.assertEqual(self.akm._read_hf_token(os.path.join(d, "missing.ini")), "")

    def _on_screen(self, check):
        import asyncio
        from textual.app import App
        akm = self.akm

        class _Host(App):
            def on_mount(self):
                self.push_screen(akm.ApiKeysModal())

        async def run():
            empty = lambda *a, **k: ""  # noqa: E731
            patches = [mock.patch.object(akm, name, empty) for name in (
                "_read_gemini_key", "_read_vv_token", "_read_xai_key", "_read_openai_key",
                "_read_anthropic_key", "_read_openrouter_key", "_read_search_key")]
            patches += [
                mock.patch.object(akm, "_read_hf_token", lambda *a, **k: OLD),
                mock.patch.object(akm, "_read_management_keys", lambda: {}),
                mock.patch.object(akm, "_read_balance_settings",
                                  lambda: {"check_minutes": 60, "warn_usd": 10.0, "low_usd": 5.0, "problems": []}),
                mock.patch.object(akm, "_is_proxy_enabled", lambda: False),
            ]
            for p in patches:
                p.start()
            try:
                app = _Host()
                async with app.run_test(size=(220, 90)) as pilot:
                    await pilot.pause()
                    await check(app.screen)
            finally:
                for p in patches:
                    p.stop()
        asyncio.run(run())

    def test_the_field_shows_what_is_saved_without_showing_it(self):
        from textual.widgets import Input, Static

        async def check(screen):
            status = str(screen.query_one("#status-hf", Static).render())
            self.assertIn("Set", status)
            self.assertNotIn(OLD, status)
            self.assertTrue(screen.query_one("#input-hf-token", Input).password)
        self._on_screen(check)

    def test_a_typed_token_off_and_nothing(self):
        from textual.widgets import Input

        async def check(screen):
            field = screen.query_one("#input-hf-token", Input)
            self.assertEqual(screen._pending_key_changes(), [])
            field.value = NEW
            self.assertEqual(screen._pending_key_changes(), [("huggingface", NEW)])
            field.value = "off"
            self.assertEqual(screen._pending_key_changes(), [("huggingface", "off")])
            field.value = OLD
            self.assertEqual(screen._pending_key_changes(), [])
        self._on_screen(check)

    def test_the_token_is_sent_on_standard_input_and_the_note_is_shown(self):
        answer = mock.Mock(stdout=json.dumps({"success": True, "note": "Token saved."}), stderr="")
        with mock.patch.object(self.akm.subprocess, "run", return_value=answer) as run:
            results, errors = self.akm.ApiKeysModal._persist_key_changes(None, [("huggingface", NEW)])
        self.assertEqual(errors, [])
        self.assertIn("Token saved.", results[0])
        self.assertEqual(run.call_args.args[0], ["sudo", "agictl", "system", "set-key", "huggingface", "--stdin"])
        self.assertEqual(run.call_args.kwargs["input"], NEW + "\n")


if __name__ == "__main__":
    unittest.main()
