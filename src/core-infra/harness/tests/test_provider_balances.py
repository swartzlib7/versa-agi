"""Provider balances: credit left on OpenRouter and xAI (state_provider_balances.md).

Run:  cd core-infra
      /opt/versa-agi/venv/bin/python3 -m unittest harness.tests.test_provider_balances
"""

import io
import json
import os
import stat
import sys
import tempfile
import unittest
import urllib.error
from unittest import mock

_CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, _CORE_INFRA)

import provider_balances as pb  # noqa: E402

OR_KEY = "sk-or-v1-management-0000000000000000"
XAI_KEY = "xai-mgmt-0000000000000000"
DEFAULTS = {"check_minutes": 60, "warn_usd": 10.0, "low_usd": 5.0, "problems": []}


def http_error(url, code):
    return urllib.error.HTTPError(url, code, "x", {}, io.BytesIO(b"{}"))


class FakeProviders:
    """Recorded answers, shaped as the providers' API references give them."""

    def __init__(self, credits=(100.5, 25.75), xai_total="-1000", xai_who=None, fail=None):
        self.credits, self.xai_total, self.fail, self.calls = credits, xai_total, fail or {}, []
        self.xai_who = xai_who if xai_who is not None else {"scope": "SCOPE_TEAM", "scopeId": "team-1",
                                                            "teamId": "team-1"}

    def __call__(self, url, key):
        self.calls.append(url)
        for part, err in self.fail.items():
            if part in url:
                raise err(url) if callable(err) else err
        if url == pb.OPENROUTER_CREDITS:
            return {"data": {"total_credits": self.credits[0], "total_usage": self.credits[1]}}
        if url.endswith("/auth/management-keys/validation"):
            return self.xai_who
        if "/prepaid/balance" in url:
            return {"changes": [], "total": {"val": self.xai_total}}
        raise AssertionError(url)


def setUpModule():
    """No test here may reach a provider: the real network call is replaced for the whole module."""
    global _NO_NETWORK
    _NO_NETWORK = mock.patch.object(pb, "_get", side_effect=AssertionError("a test reached the network"))
    _NO_NETWORK.start()


def tearDownModule():
    _NO_NETWORK.stop()


class TestReading(unittest.TestCase):
    def test_openrouter_left_is_bought_minus_used(self):
        self.assertEqual(pb.read_openrouter(OR_KEY, get=FakeProviders()), 74.75)

    def test_xai_team_comes_from_the_key_and_cents_are_dollars(self):
        fake = FakeProviders(xai_total="-1234")
        self.assertEqual(pb.read_xai(XAI_KEY, get=fake), 12.34)
        self.assertTrue(fake.calls[1].endswith("/v1/billing/teams/team-1/prepaid/balance"))
        # An older key answer with only teamId.
        fake = FakeProviders(xai_who={"teamId": "team-9"})
        pb.read_xai(XAI_KEY, get=fake)
        self.assertIn("/teams/team-9/", fake.calls[1])
        with self.assertRaises(pb.BalanceError):
            pb.read_xai(XAI_KEY, get=FakeProviders(xai_who={"scope": "SCOPE_ORGANIZATION", "scopeId": "org"}))

    def test_a_refused_key_is_said_so_and_no_key_is_ever_in_an_error(self):
        for code in (401, 403):
            fake = FakeProviders(fail={"openrouter": http_error(pb.OPENROUTER_CREDITS, code)})
            with self.assertRaises(pb.BalanceError) as caught:
                pb.read_openrouter(OR_KEY, get=fake)
            self.assertTrue(caught.exception.refused)
            self.assertIn("management key", str(caught.exception))
            self.assertNotIn(OR_KEY, str(caught.exception))
        fake = FakeProviders(fail={"x.ai": urllib.error.URLError("no route")})
        with self.assertRaises(pb.BalanceError) as caught:
            pb.read_xai(XAI_KEY, get=fake)
        self.assertFalse(caught.exception.refused)
        self.assertIn("could not be reached", str(caught.exception))
        with self.assertRaises(pb.BalanceError):
            pb.read_openrouter(OR_KEY, get=lambda url, key: {"data": {}})

    def test_colour_levels(self):
        self.assertEqual([pb.level(v, DEFAULTS) for v in (20, 10.01, 10, 5.01, 5, 0, -3, None)],
                         ["ok", "ok", "warn", "warn", "low", "low", "low", ""])


class TestFilesAndSettings(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.keys = os.path.join(self.tmp.name, "balance_keys.env")
        self.cache = os.path.join(self.tmp.name, "provider-balances.json")

    def test_keys_are_written_600_and_off_removes_one(self):
        pb.write_key("openrouter", OR_KEY, self.keys)
        pb.write_key("xai", XAI_KEY, self.keys)
        self.assertEqual(stat.S_IMODE(os.stat(self.keys).st_mode), 0o600)
        self.assertEqual(pb.read_keys(self.keys), {"openrouter": OR_KEY, "xai": XAI_KEY})
        pb.write_key("openrouter", "", self.keys)
        self.assertEqual(pb.read_keys(self.keys), {"xai": XAI_KEY})
        self.assertEqual(pb.read_keys(os.path.join(self.tmp.name, "none.env")), {})

    def test_settings_are_checked_and_a_bad_stored_value_is_reported(self):
        self.assertEqual(pb.setting_error("check_minutes", "60"), "")
        self.assertIn("5 to 1440", pb.setting_error("check_minutes", "2"))
        self.assertIn("whole number", pb.setting_error("check_minutes", "1.5"))
        self.assertIn("less than warn_usd", pb.setting_error("low_usd", "12", {"warn_usd": 10}))
        self.assertIn("more than low_usd", pb.setting_error("warn_usd", "4", {"low_usd": 5}))
        self.assertIn("no setting", pb.setting_error("colour", "1"))
        stored = {"check_minutes": "abc", "warn_usd": "20", "low_usd": "8"}
        got = pb.read_settings(lambda section, key, default: stored.get(key, default))
        self.assertEqual((got["check_minutes"], got["warn_usd"], got["low_usd"]), (60, 20.0, 8.0))
        self.assertIn("check_minutes", got["problems"][0])
        crossed = pb.read_settings(lambda s, k, d: {"warn_usd": "3", "low_usd": "4"}.get(k, d))
        self.assertEqual((crossed["warn_usd"], crossed["low_usd"]), (10.0, 5.0))
        self.assertTrue(crossed["problems"])

    def test_a_failed_check_keeps_the_last_figure_and_says_why(self):
        keys = {"openrouter": OR_KEY, "xai": XAI_KEY}
        first = pb.refresh(keys, DEFAULTS, {}, get=FakeProviders(), now=1000)
        self.assertEqual((first["providers"]["openrouter"]["balance_usd"], first["providers"]["xai"]["balance_usd"]),
                         (74.75, 10.0))
        broken = FakeProviders(fail={"openrouter": urllib.error.URLError("down")})
        second = pb.refresh(keys, DEFAULTS, first, get=broken, now=5000)
        entry = second["providers"]["openrouter"]
        self.assertEqual((entry["balance_usd"], entry["read_at"]), (74.75, 1000))
        self.assertIn("could not be reached", entry["error"])
        self.assertEqual(second["providers"]["xai"]["read_at"], 5000)
        view = pb.view(second, DEFAULTS)
        self.assertEqual((view["providers"]["openrouter"]["level"], view["providers"]["xai"]["level"]), ("ok", "warn"))
        pb.save_cache(second, self.cache)
        self.assertEqual(stat.S_IMODE(os.stat(self.cache).st_mode), 0o600)
        self.assertEqual(pb.load_cache(self.cache), json.loads(json.dumps(second)))

    def test_a_check_is_due_after_check_minutes_or_when_the_keys_change(self):
        keys = {"openrouter": OR_KEY}
        cache = {"checked_at": 1000, "providers": {"openrouter": {}}}
        self.assertFalse(pb.is_due(cache, keys, DEFAULTS, now=1000 + 59 * 60))
        self.assertTrue(pb.is_due(cache, keys, DEFAULTS, now=1000 + 60 * 60))
        self.assertTrue(pb.is_due(cache, {"openrouter": OR_KEY, "xai": XAI_KEY}, DEFAULTS, now=1001))
        self.assertTrue(pb.is_due({}, keys, DEFAULTS, now=1))


class TestAgentsNeverGetAManagementKey(unittest.TestCase):
    """Lifeline exports provider_keys.env into every cycle. balance_keys.env must not be read there,
    nor by the harness."""

    def test_only_the_balance_code_and_the_install_scripts_name_the_file(self):
        src = os.path.dirname(_CORE_INFRA)
        allowed = {"provider_balances.py", "setup.sh", "restore.sh", "audit_permissions.sh",
                   "uninstall_providers.sh", "cli.py", "balances.py", "api_keys_modal.py",
                   # Names it as one of the system's own files it never moves; it reads none of them.
                   "migrate_agent_folders.sh"}
        found = []
        for root, dirs, files in os.walk(src):
            dirs[:] = [d for d in dirs if d not in {"tests", "__pycache__", "node_modules", ".git"}]
            for name in files:
                if not name.endswith((".py", ".sh", ".service")):
                    continue
                with open(os.path.join(root, name), encoding="utf-8", errors="replace") as handle:
                    text = handle.read()
                if "balance_keys" in text or "MANAGEMENT_KEY" in text:
                    found.append(name)
        self.assertFalse(set(found) - allowed, sorted(set(found) - allowed))
        with open(os.path.join(_CORE_INFRA, "lifeline.sh"), encoding="utf-8") as handle:
            self.assertNotIn("balance_keys", handle.read())


try:
    import click  # noqa: F401
    HAVE_CLICK = True
except ImportError:
    HAVE_CLICK = False


@unittest.skipUnless(HAVE_CLICK, "click is not installed in this interpreter; the agictl interpreter runs this")
class TestCommands(unittest.TestCase):
    def setUp(self):
        from click.testing import CliRunner
        sys.path.insert(0, os.path.join(_CORE_INFRA, "agictl"))
        import agictl.cli as cli
        self.cli, self.runner = cli, CliRunner()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.fake = FakeProviders()
        keys = os.path.join(self.tmp.name, "balance_keys.env")
        cache = os.path.join(self.tmp.name, "provider-balances.json")
        for patcher in (mock.patch.object(pb, "KEYS_FILE", keys), mock.patch.object(pb, "CACHE_FILE", cache),
                        mock.patch.object(pb, "_get", self.fake),
                        mock.patch.object(pb, "read_settings", lambda read=None: dict(DEFAULTS, problems=[])),
                        mock.patch.object(cli, "_ensure_provider_keys_env_permissions", lambda path: None)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.keys = keys

    def run_cmd(self, *args, user=""):
        env = {"AGICTL_AGENT_USER": user} if user else {}
        res = self.runner.invoke(self.cli.cli, list(args), env=env)
        return res.exit_code, json.loads(res.output.strip().splitlines()[-1])

    def test_balance_for_the_primary_user_and_coa_not_for_other_agents(self):
        code, out = self.run_cmd("provider", "balance")
        self.assertEqual((code, out["providers"]), (0, {}))
        self.assertIn("No management key", out["note"])
        pb.write_key("openrouter", OR_KEY, self.keys)
        code, out = self.run_cmd("provider", "balance")
        self.assertEqual(out["providers"]["openrouter"]["balance_usd"], 74.75)
        self.assertEqual(out["providers"]["openrouter"]["level"], "ok")
        calls = len(self.fake.calls)
        self.run_cmd("provider", "balance", user="coa")
        self.assertEqual(len(self.fake.calls), calls, "not read again within check_minutes")
        self.run_cmd("provider", "balance", "--refresh", user="coa")
        self.assertEqual(len(self.fake.calls), calls + 1)
        code, out = self.run_cmd("provider", "balance", user="agi-clerk")
        self.assertEqual((code, out["success"]), (1, False))
        self.assertIn("Permission denied", out["error"])
        self.assertNotIn(OR_KEY, json.dumps(out))

    def test_saving_a_management_key_checks_it_first(self):
        with mock.patch.object(self.cli.os, "geteuid", lambda: 0):
            self.fake.fail = {"openrouter": http_error(pb.OPENROUTER_CREDITS, 401)}
            code, out = self.run_cmd("system", "set-key", "openrouter_management", OR_KEY)
            self.assertEqual(code, 1)
            self.assertIn("was not saved", out["error"])
            self.assertEqual(pb.read_keys(self.keys), {})
            self.fake.fail = {}
            code, out = self.run_cmd("system", "set-key", "openrouter_management", OR_KEY)
            self.assertEqual((code, out["balance_usd"]), (0, 74.75))
            self.assertEqual(pb.read_keys(self.keys), {"openrouter": OR_KEY})
            self.assertNotIn(OR_KEY, json.dumps(out))
            # Not reachable: saved, with a note.
            self.fake.fail = {"x.ai": urllib.error.URLError("down")}
            code, out = self.run_cmd("system", "set-key", "xai_management", XAI_KEY)
            self.assertEqual(code, 0)
            self.assertIn("could not be read now", out["note"])
            code, out = self.run_cmd("system", "set-key", "openrouter_management", "off")
            self.assertEqual(pb.read_keys(self.keys), {"xai": XAI_KEY})

    def test_balance_settings_are_checked_when_saved(self):
        ini = os.path.join(self.tmp.name, "setup.ini")
        with open(ini, "w", encoding="utf-8") as handle:
            handle.write("[balances]\ncheck_minutes=60\nwarn_usd=10\nlow_usd=5\n")
        with mock.patch.object(self.cli, "SETUP_INI_CANONICAL", ini), \
                mock.patch.object(self.cli, "_sync_ini_to_source", lambda path: None):
            code, out = self.run_cmd("system", "config", "set-ini", "balances", "low_usd", "12")
            self.assertEqual(code, 1)
            self.assertIn("less than warn_usd", out["error"])
            code, out = self.run_cmd("system", "config", "set-ini", "balances", "check_minutes", "1")
            self.assertEqual(code, 1)
            code, out = self.run_cmd("system", "config", "set-ini", "balances", "check_minutes", "30")
            self.assertEqual(code, 0, out)
            code, out = self.run_cmd("system", "config", "set-ini", "balances", "warn_usd", "15", user="coa")
            self.assertEqual(code, 1)
        with open(ini, encoding="utf-8") as handle:
            self.assertIn("check_minutes=30", handle.read())


if __name__ == "__main__":
    unittest.main()
