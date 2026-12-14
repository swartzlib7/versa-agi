"""VersaVoice identity reuse: Normal COA vs Sentinel host-stable key.

Run from core-infra::

    python -m unittest harness.tests.test_identity_provision
"""

from __future__ import annotations

# This module needs rich. An interpreter without it skips the whole module with that
# reason instead of failing to load; the agictl interpreter has it and runs it. run_tests.py
# checks that every test passes on at least one interpreter.
import importlib.util as _importlib_util
import unittest as _unittest

if _importlib_util.find_spec("rich") is None:
    raise _unittest.SkipTest("rich is not installed in this interpreter; "
                             "the agictl interpreter runs this module")

import json
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

CORE_INFRA = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
sys.path.insert(0, CORE_INFRA)
sys.path.insert(0, os.path.join(CORE_INFRA, "agictl"))

import identity  # noqa: E402
from identity import (  # noqa: E402
    SENTINEL_AGENT_KEY_RE,
    SHARED_COA_AGENT_KEY,
    _api_unavailable,
    _bound_agent_key,
    _connect_waiting_agent,
    _find_sub_account,
    _registration_body,
    _should_reuse_config_id,
    derive_sentinel_agent_key,
    provision_identity,
    read_host_material,
)


HOME = {
    "subAccountId": "home-uid",
    "firstName": "Versa",
    "lastName": "(abc123)",
    "agiInstallEmail": "pu@example.com",
    "agiAgentKey": "coa",
}


class TestSentinelAgentKey(unittest.TestCase):
    def test_derive_is_stable_and_prefixed(self) -> None:
        a = derive_sentinel_agent_key("machine-one")
        b = derive_sentinel_agent_key("machine-one")
        self.assertEqual(a, b)
        self.assertTrue(SENTINEL_AGENT_KEY_RE.match(a), a)
        self.assertNotEqual(a, derive_sentinel_agent_key("machine-two"))

    def test_derive_rejects_empty(self) -> None:
        with self.assertRaises(ValueError):
            derive_sentinel_agent_key("  ")

    def test_read_host_material_prefers_machine_id(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "machine-id")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("  abcdef0123456789\n")
            self.assertEqual(read_host_material(path), "abcdef0123456789")
            self.assertTrue(
                SENTINEL_AGENT_KEY_RE.match(
                    derive_sentinel_agent_key(read_host_material(path))
                )
            )

    def test_read_host_material_fallback_is_nonempty(self) -> None:
        missing = os.path.join(tempfile.gettempdir(), "no-such-machine-id")
        self.assertTrue(read_host_material(missing))


class TestFindSubAccount(unittest.TestCase):
    def test_normal_coa_reuses_email_plus_coa_key(self) -> None:
        found = _find_sub_account(
            {"subAccounts": [HOME]},
            "Office",
            "(abc123)",
            "pu@example.com",
            SHARED_COA_AGENT_KEY,
        )
        self.assertEqual(found, "home-uid")

    def test_sentinel_key_does_not_reuse_home_coa(self) -> None:
        found = _find_sub_account(
            {"subAccounts": [HOME]},
            "Office",
            "(abc123)",
            "pu@example.com",
            derive_sentinel_agent_key("other-host"),
        )
        self.assertIsNone(found)

    def test_normal_coa_name_fallback_when_email_differs(self) -> None:
        found = _find_sub_account(
            {"subAccounts": [HOME]},
            "Versa",
            "(abc123)",
            "other@example.com",
            SHARED_COA_AGENT_KEY,
        )
        self.assertEqual(found, "home-uid")

    def test_sentinel_skips_name_fallback(self) -> None:
        found = _find_sub_account(
            {"subAccounts": [HOME]},
            "Versa",
            "(abc123)",
            "other@example.com",
            derive_sentinel_agent_key("other-host"),
        )
        self.assertIsNone(found)

    def test_sentinel_reuses_own_email_plus_host_key(self) -> None:
        host_key = derive_sentinel_agent_key("sentinel-box")
        sent = {
            "subAccountId": "sent-uid",
            "firstName": "Office",
            "lastName": "(abc123)",
            "agiInstallEmail": "pu@example.com",
            "agiAgentKey": host_key,
        }
        found = _find_sub_account(
            {"subAccounts": [HOME, sent]},
            "Office",
            "(abc123)",
            "pu@example.com",
            host_key,
        )
        self.assertEqual(found, "sent-uid")


class TestConfigIdReuse(unittest.TestCase):
    def test_normal_coa_always_reuses_live_config_id(self) -> None:
        self.assertTrue(_should_reuse_config_id(SHARED_COA_AGENT_KEY, "coa"))
        self.assertTrue(_should_reuse_config_id(SHARED_COA_AGENT_KEY, None))
        self.assertTrue(_should_reuse_config_id(SHARED_COA_AGENT_KEY, "other"))

    def test_sentinel_rejects_home_coa_config_id(self) -> None:
        host_key = derive_sentinel_agent_key("sentinel-box")
        self.assertFalse(_should_reuse_config_id(host_key, SHARED_COA_AGENT_KEY))
        self.assertFalse(_should_reuse_config_id(host_key, None))

    def test_sentinel_reuses_own_config_id(self) -> None:
        host_key = derive_sentinel_agent_key("sentinel-box")
        self.assertTrue(_should_reuse_config_id(host_key, host_key))

    def test_bound_agent_key_reads_listed_sub(self) -> None:
        host_key = derive_sentinel_agent_key("sentinel-box")
        account = {"subAccounts": [HOME, {"subAccountId": "sent-uid", "agiAgentKey": host_key}]}
        self.assertEqual(_bound_agent_key(account, "home-uid"), "coa")
        self.assertEqual(_bound_agent_key(account, "sent-uid"), host_key)
        self.assertIsNone(_bound_agent_key(account, "missing"))


class TestProvisionApiStatus(unittest.TestCase):
    """Bound config id vs VersaVoice API outage (SETUP-TOK-01)."""

    BOUND = "bound-uid"

    def setUp(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.written: list[str] = []
        self.responses: dict[tuple[str, str], tuple[object, int]] = {}
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE agents (name TEXT, os_user TEXT)")
        conn.execute("INSERT INTO agents VALUES ('coa', 'coa')")
        config = json.dumps({"versavoice": {"sub_account_id": self.BOUND}})
        patches = [
            mock.patch.object(identity.os.path, "exists", return_value=True),
            mock.patch.object(identity.db_connect, "connect_compat", return_value=conn),
            mock.patch("builtins.open", mock.mock_open(read_data=config)),
            mock.patch.object(identity, "api_request", side_effect=self._api),
            mock.patch.object(identity, "_sync_display_name"),
            mock.patch.object(
                identity, "_write_identity",
                side_effect=lambda sub_id, *a, **k: self.written.append(sub_id),
            ),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def _api(self, endpoint, token, method="GET", body=None, with_status=False):
        self.calls.append((method, endpoint))
        result, status = self.responses.get((method, endpoint), (None, 404))
        return (result, status) if with_status else result

    def _provision(self) -> bool:
        return provision_identity(
            "coa", "tok", "Versa", "(abc123)", "en", "", "female",
            "/fake/agents.db", install_email="pu@example.com", agent_key="coa",
        )

    def _registered(self) -> bool:
        return ("POST", "/accounts/register") in self.calls

    def test_throttled_keeps_bound_id_and_never_registers(self) -> None:
        self.responses[("GET", f"/accounts/{self.BOUND}")] = (None, 429)
        self.assertFalse(self._provision())
        self.assertFalse(self._registered())
        self.assertNotIn(("GET", "/account"), self.calls)
        self.assertEqual(self.written, [])

    def test_network_error_keeps_bound_id(self) -> None:
        self.responses[("GET", f"/accounts/{self.BOUND}")] = (None, 0)
        self.assertFalse(self._provision())
        self.assertFalse(self._registered())

    def test_deleted_sub_account_scans_then_registers(self) -> None:
        self.responses[("GET", "/account")] = ({"subAccounts": []}, 200)
        self.responses[("POST", "/accounts/register")] = ({"subAccountId": "new-uid"}, 201)
        self.assertTrue(self._provision())
        self.assertTrue(self._registered())
        self.assertEqual(self.written, ["new-uid"])

    def test_scan_outage_after_404_does_not_register(self) -> None:
        self.responses[("GET", "/account")] = (None, 503)
        self.assertFalse(self._provision())
        self.assertFalse(self._registered())

    def test_live_bound_id_resolves(self) -> None:
        self.responses[("GET", f"/accounts/{self.BOUND}")] = (
            {"firstName": "Versa", "lastName": "(abc123)"}, 200,
        )
        self.assertTrue(self._provision())
        self.assertEqual(self.written, [self.BOUND])
        self.assertFalse(self._registered())

    def test_unavailable_codes(self) -> None:
        for code in (0, 408, 429, 500, 503):
            self.assertTrue(_api_unavailable(code), code)
        for code in (200, 401, 403, 404):
            self.assertFalse(_api_unavailable(code), code)

    def _provision_update(self) -> bool:
        return provision_identity(
            "coa", "tok", "Versa", "(abc123)", "en", "", "female",
            "/fake/agents.db", install_email="pu@example.com", agent_key="coa",
            update=True,
        )

    def test_update_does_not_replace_gone_bound_id(self) -> None:
        """Wrong token owner: bound id 404s, scan empty — stop, keep config."""
        self.responses[("GET", "/account")] = (
            {"uid": "other", "displayName": "Other Sponsor", "subAccounts": []}, 200,
        )
        self.responses[("POST", "/accounts/register")] = ({"subAccountId": "new-uid"}, 201)
        self.assertFalse(self._provision_update())
        self.assertFalse(self._registered())
        self.assertEqual(self.written, [])

    def test_update_reuses_scan_match_when_bound_id_gone(self) -> None:
        self.responses[("GET", "/account")] = ({"subAccounts": [HOME]}, 200)
        self.assertTrue(self._provision_update())
        self.assertFalse(self._registered())
        self.assertEqual(self.written, ["home-uid"])

    def test_update_keeps_live_bound_id(self) -> None:
        self.responses[("GET", f"/accounts/{self.BOUND}")] = (
            {"firstName": "Versa", "lastName": "(abc123)"}, 200,
        )
        self.assertTrue(self._provision_update())
        self.assertEqual(self.written, [self.BOUND])

    def test_pending_bound_id_is_kept_not_refused(self) -> None:
        self.responses[("GET", f"/accounts/{self.BOUND}")] = (None, 403)
        self.responses[("GET", "/account")] = (
            {"displayName": "Owner", "subAccounts": [{"subAccountId": self.BOUND}]}, 200,
        )
        with mock.patch.object(identity, "last_error_code", return_value="api_account_pending"):
            self.assertTrue(self._provision_update())
        self.assertEqual(self.written, [self.BOUND])
        self.assertFalse(self._registered())

    def test_other_403_still_refuses(self) -> None:
        self.responses[("GET", f"/accounts/{self.BOUND}")] = (None, 403)
        with mock.patch.object(identity, "last_error_code", return_value="forbidden"):
            self.assertFalse(self._provision())
        self.assertFalse(self._registered())
        self.assertEqual(self.written, [])


class TestAgentConnectedAsItRegisters(unittest.TestCase):
    """VersaVoice AI connects a Versa AGi agent to its Primary User as it registers.

    The Primary User typed their own API token into setup, so there is no
    connection request to accept: for the Chief agent or an agent created later.
    """

    BOUND = "bound-uid"
    SENTINEL_KEY = "coa-s-0123456789ab"

    def setUp(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.bodies: list[dict] = []
        self.written: list[tuple[str, str]] = []
        self.said: list[str] = []
        self.responses: dict[tuple[str, str], tuple[object, int]] = {}
        self.bound: str | None = None
        self.error_code = ""

        def agents(*a, **k):
            # A run closes its connection, so each run gets its own.
            conn = sqlite3.connect(":memory:")
            conn.execute("CREATE TABLE agents (name TEXT, os_user TEXT)")
            conn.execute("INSERT INTO agents VALUES ('coa', 'coa')")
            conn.execute("INSERT INTO agents VALUES ('patrick', 'patrick')")
            return conn

        patches = [
            mock.patch.object(identity.os.path, "exists", return_value=True),
            mock.patch.object(identity.db_connect, "connect_compat", side_effect=agents),
            mock.patch("builtins.open", side_effect=self._open),
            mock.patch.object(identity, "api_request", side_effect=self._api),
            mock.patch.object(identity, "last_error_code", side_effect=lambda: self.error_code),
            mock.patch.object(identity, "_sync_display_name"),
            mock.patch.object(
                identity, "_write_identity",
                side_effect=lambda sub_id, status, *a, **k: self.written.append((sub_id, status)),
            ),
            mock.patch.object(
                identity.console, "print",
                side_effect=lambda *a, **k: self.said.append(" ".join(str(x) for x in a)),
            ),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def _open(self, *a, **k):
        config = json.dumps({"versavoice": {"sub_account_id": self.bound}})
        return mock.mock_open(read_data=config)()

    def _api(self, endpoint, token, method="GET", body=None, with_status=False):
        self.calls.append((method, endpoint))
        if body is not None:
            self.bodies.append(body)
        result, status = self.responses.get((method, endpoint), (None, 404))
        return (result, status) if with_status else result

    def _provision(self, agent="coa", key="coa", email="pu@example.com", update=False) -> bool:
        return provision_identity(
            agent, "tok", "Versa", "(abc123)", "en", "", "female",
            "/fake/agents.db", install_email=email, agent_key=key, update=update,
        )

    def _registrations(self) -> int:
        return self.calls.count(("POST", "/accounts/register"))

    def _text(self) -> str:
        return "\n".join(self.said)

    def _listed(self, **over) -> dict:
        sub = {
            "subAccountId": self.BOUND, "status": "pending",
            "agiInstallEmail": "pu@example.com", "agiAgentKey": "coa",
            "firstName": "Versa", "lastName": "(abc123)",
        }
        sub.update(over)
        return {"displayName": "Owner", "subAccounts": [sub]}

    # ── which agent ──

    def test_the_registration_body_is_what_it_was(self) -> None:
        body = _registration_body("Versa", "(abc123)", "en", "", "male", "coa", "pu@example.com")
        self.assertEqual(body, {
            "firstName": "Versa", "lastName": "(abc123)", "spokenLanguage": "en",
            "countryOfBirth": None, "chromosome": "XY", "voiceSelection": "male",
            "role": None, "abilities": [], "agiAgentKey": "coa",
            "agiInstallEmail": "pu@example.com", "agiCallSign": "abc123",
        })
        plain = _registration_body("Pat", "Harbor", "af", "ZA", "reflective", "patrick", "")
        self.assertEqual(plain["chromosome"], "Reflective")
        self.assertIsNone(plain["voiceSelection"])
        self.assertEqual(plain["countryOfBirth"], "ZA")
        self.assertNotIn("agiInstallEmail", plain)
        self.assertNotIn("agiCallSign", plain)

    # ── a new installation ──

    def test_a_new_chief_agent_is_connected_and_nothing_is_asked(self) -> None:
        self.responses[("GET", "/account")] = ({"displayName": "Owner", "subAccounts": []}, 200)
        self.responses[("POST", "/accounts/register")] = (
            {"subAccountId": "new-uid", "status": "active", "autoAccepted": True}, 201,
        )
        self.assertTrue(self._provision())
        self.assertEqual(self.written, [("new-uid", "active")])
        self.assertIn("is connected to Owner", self._text())
        self.assertIn("no connection request to accept", self._text())
        self.assertNotIn("Attention Primary User", self._text())
        self.assertEqual(self.bodies[-1]["agiAgentKey"], "coa")

    def test_a_sentinel_chief_agent_is_connected_too(self) -> None:
        self.responses[("GET", "/account")] = ({"displayName": "Owner", "subAccounts": []}, 200)
        self.responses[("POST", "/accounts/register")] = (
            {"subAccountId": "s-uid", "status": "active", "autoAccepted": True}, 201,
        )
        self.assertTrue(self._provision(key=self.SENTINEL_KEY))
        self.assertEqual(self.written, [("s-uid", "active")])
        self.assertNotIn("Attention Primary User", self._text())

    def test_a_versavoice_that_still_sends_a_request_is_still_reported(self) -> None:
        """VersaVoice AI before this rule answers "pending": the request is real."""
        self.responses[("GET", "/account")] = ({"displayName": "Owner", "subAccounts": []}, 200)
        self.responses[("POST", "/accounts/register")] = (
            {"subAccountId": "new-uid", "status": "pending"}, 201,
        )
        self.assertTrue(self._provision())
        self.assertEqual(self.written, [("new-uid", "registered")])
        self.assertIn("Attention Primary User", self._text())
        self.assertIn("sent to Owner", self._text())
        self.assertNotIn("is connected to", self._text())

    def test_an_answer_with_no_status_is_a_request(self) -> None:
        self.responses[("GET", "/account")] = ({"subAccounts": []}, 200)
        self.responses[("POST", "/accounts/register")] = ({"subAccountId": "new-uid"}, 201)
        self.assertTrue(self._provision())
        self.assertEqual(self.written, [("new-uid", "registered")])
        self.assertIn("Attention Primary User", self._text())

    def test_an_agent_created_later_is_connected_too(self) -> None:
        self.responses[("GET", "/account")] = ({"displayName": "Owner", "subAccounts": []}, 200)
        self.responses[("POST", "/accounts/register")] = (
            {"subAccountId": "p-uid", "status": "active", "autoAccepted": True}, 201,
        )
        self.assertTrue(self._provision(agent="patrick", key=None))
        self.assertEqual(self.bodies[-1]["agiAgentKey"], "patrick")
        self.assertEqual(self.written, [("p-uid", "active")])
        self.assertIn("no connection request to accept", self._text())
        self.assertNotIn("Attention Primary User", self._text())

    def test_its_request_is_still_reported_where_versavoice_sends_one(self) -> None:
        self.responses[("GET", "/account")] = ({"displayName": "Owner", "subAccounts": []}, 200)
        self.responses[("POST", "/accounts/register")] = (
            {"subAccountId": "p-uid", "status": "pending"}, 201,
        )
        self.assertTrue(self._provision(agent="patrick", key=None))
        self.assertEqual(self.written, [("p-uid", "registered")])
        self.assertIn("Attention Primary User", self._text())

    # ── a Chief agent left waiting by an earlier installation ──

    def test_a_waiting_chief_agent_is_connected_by_the_next_run(self) -> None:
        self.bound = self.BOUND
        self.error_code = "api_account_pending"
        self.responses[("GET", f"/accounts/{self.BOUND}")] = (None, 403)
        self.responses[("GET", "/account")] = (self._listed(), 200)
        self.responses[("POST", "/accounts/register")] = (
            {"subAccountId": self.BOUND, "status": "active", "reused": True,
             "autoAccepted": True}, 200,
        )
        self.assertTrue(self._provision(update=True))
        self.assertEqual(self._registrations(), 1)
        self.assertEqual(self.written, [(self.BOUND, "active")])
        self.assertIn("is connected to Owner", self._text())
        self.assertNotIn("waiting for", self._text())

    def test_it_keeps_waiting_where_versavoice_still_holds_the_request(self) -> None:
        self.bound = self.BOUND
        self.error_code = "api_account_pending"
        self.responses[("GET", f"/accounts/{self.BOUND}")] = (None, 403)
        self.responses[("GET", "/account")] = (self._listed(), 200)
        self.responses[("POST", "/accounts/register")] = (
            {"subAccountId": self.BOUND, "status": "pending", "reused": True}, 200,
        )
        self.assertTrue(self._provision(update=True))
        self.assertEqual(self.written, [(self.BOUND, "registered")])
        self.assertIn("waiting for Owner", self._text())

    def test_no_second_account_can_come_from_asking(self) -> None:
        """Asked only when the listed account has this email and this key."""
        self.bound = self.BOUND
        self.error_code = "api_account_pending"
        self.responses[("GET", f"/accounts/{self.BOUND}")] = (None, 403)
        self.responses[("POST", "/accounts/register")] = (
            {"subAccountId": "another-uid", "status": "active"}, 201,
        )
        cases = [
            ("another email", self._listed(agiInstallEmail="other@example.com"), "pu@example.com"),
            ("no email on the account", self._listed(agiInstallEmail=None), "pu@example.com"),
            ("no email on this install", self._listed(), ""),
            ("another key", self._listed(agiAgentKey=self.SENTINEL_KEY), "pu@example.com"),
            ("not listed", {"displayName": "Owner", "subAccounts": []}, "pu@example.com"),
        ]
        for name, listing, email in cases:
            with self.subTest(name):
                self.calls.clear()
                self.written.clear()
                self.responses[("GET", "/account")] = (listing, 200)
                self.assertTrue(self._provision(email=email, update=True))
                self.assertEqual(self._registrations(), 0)
                self.assertEqual(self.written, [(self.BOUND, "registered")])

    def test_an_answer_for_another_account_is_not_taken_as_connected(self) -> None:
        self.responses[("POST", "/accounts/register")] = (
            {"subAccountId": "another-uid", "status": "active"}, 201,
        )
        body = _registration_body("Versa", "(abc123)", "en", "", "female", "coa", "pu@example.com")
        self.assertFalse(_connect_waiting_agent("tok", self.BOUND, self._listed(), body))
        self.responses[("POST", "/accounts/register")] = (None, 503)
        self.assertFalse(_connect_waiting_agent("tok", self.BOUND, self._listed(), body))

    def test_a_waiting_agent_created_later_is_connected_too(self) -> None:
        self.responses[("POST", "/accounts/register")] = (
            {"subAccountId": self.BOUND, "status": "active", "reused": True, "autoAccepted": True}, 200,
        )
        body = _registration_body("Pat", "(abc123)", "en", "", "female", "patrick", "pu@example.com")
        listing = self._listed(agiAgentKey="patrick")
        self.assertTrue(_connect_waiting_agent("tok", self.BOUND, listing, body))
        self.assertEqual(self._registrations(), 1)

    def test_an_agent_with_no_key_or_no_install_email_is_never_asked_for(self) -> None:
        listing = self._listed(agiAgentKey="patrick")
        no_email = _registration_body("Pat", "(abc123)", "en", "", "female", "patrick", "")
        self.assertFalse(_connect_waiting_agent("tok", self.BOUND, listing, no_email))
        no_key = _registration_body("Pat", "(abc123)", "en", "", "female", "", "pu@example.com")
        self.assertFalse(_connect_waiting_agent("tok", self.BOUND, self._listed(agiAgentKey=""), no_key))
        self.assertEqual(self._registrations(), 0)

    def test_a_waiting_chief_agent_found_by_the_scan_is_connected(self) -> None:
        """A reinstall: no id in the config, the account is found in the listing."""
        self.responses[("GET", "/account")] = (self._listed(), 200)
        self.responses[("POST", "/accounts/register")] = (
            {"subAccountId": self.BOUND, "status": "active", "reused": True,
             "autoAccepted": True}, 200,
        )
        self.assertTrue(self._provision())
        self.assertEqual(self._registrations(), 1)
        self.assertEqual(self.written, [(self.BOUND, "active")])
        self.assertIn("is connected to Owner", self._text())

    def test_a_waiting_account_found_by_the_scan_is_recorded_as_waiting(self) -> None:
        self.responses[("GET", "/account")] = (self._listed(), 200)
        self.responses[("POST", "/accounts/register")] = (
            {"subAccountId": self.BOUND, "status": "pending", "reused": True}, 200,
        )
        self.assertTrue(self._provision())
        self.assertEqual(self.written, [(self.BOUND, "registered")])
        self.assertIn("waiting for Owner", self._text())

    def test_an_active_account_found_by_the_scan_is_not_registered_again(self) -> None:
        self.responses[("GET", "/account")] = (self._listed(status="active"), 200)
        self.assertTrue(self._provision())
        self.assertEqual(self._registrations(), 0)
        self.assertEqual(self.written, [(self.BOUND, "active")])


class TestTokenOwner(unittest.TestCase):
    def test_api_request_records_error_code(self) -> None:
        import io
        import urllib.error

        err = urllib.error.HTTPError(
            "u", 403, "Forbidden", {},
            io.BytesIO(b'{"error": "api_account_pending", "message": "x"}'),
        )
        with mock.patch.object(identity.urllib.request, "urlopen", side_effect=err):
            body, status = identity.api_request("/accounts/x", "tok", with_status=True)
        self.assertIsNone(body)
        self.assertEqual(status, 403)
        self.assertEqual(identity.last_error_code(), "api_account_pending")
        with mock.patch.object(identity.urllib.request, "urlopen", side_effect=OSError("down")):
            identity.api_request("/account", "tok", with_status=True)
        self.assertEqual(identity.last_error_code(), "")

    def test_name_and_email(self) -> None:
        self.assertEqual(
            identity._token_owner({"displayName": "Pat", "email": "p@x.com", "uid": "u"}),
            "Pat (p@x.com)",
        )

    def test_falls_back_to_uid(self) -> None:
        self.assertEqual(identity._token_owner({"uid": "u1"}), "u1")
        self.assertEqual(identity._token_owner(None), "unknown")


class TestUpdateWithoutBind(unittest.TestCase):
    """No bound id (fresh, or the user cleared it on purpose): update may register."""

    def test_update_registers_when_config_has_no_id(self) -> None:
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE agents (name TEXT, os_user TEXT)")
        conn.execute("INSERT INTO agents VALUES ('coa', 'coa')")
        calls: list[tuple[str, str]] = []
        written: list[str] = []
        responses = {
            ("GET", "/account"): ({"subAccounts": []}, 200),
            ("POST", "/accounts/register"): ({"subAccountId": "new-uid"}, 201),
        }

        def api(endpoint, token, method="GET", body=None, with_status=False):
            calls.append((method, endpoint))
            result, status = responses.get((method, endpoint), (None, 404))
            return (result, status) if with_status else result

        config = json.dumps({"versavoice": {"sub_account_id": None}})
        with mock.patch.object(identity.os.path, "exists", return_value=True), \
                mock.patch.object(identity.db_connect, "connect_compat", return_value=conn), \
                mock.patch("builtins.open", mock.mock_open(read_data=config)), \
                mock.patch.object(identity, "api_request", side_effect=api), \
                mock.patch.object(
                    identity, "_write_identity",
                    side_effect=lambda sub_id, *a, **k: written.append(sub_id),
                ):
            ok = provision_identity(
                "coa", "tok", "Versa", "(abc123)", "en", "", "female",
                "/fake/agents.db", install_email="pu@example.com", agent_key="coa",
                update=True,
            )
        self.assertTrue(ok)
        self.assertIn(("POST", "/accounts/register"), calls)
        self.assertEqual(written, ["new-uid"])


if __name__ == "__main__":
    unittest.main()
