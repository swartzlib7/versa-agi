"""A credential's secrets are not printed unless one record is asked for with --secret
(state_organization.md §1.2).

Run:  python -m unittest harness.tests.test_organization_secrets   (from core-infra)
"""

from __future__ import annotations

# This module needs click. An interpreter without it skips the whole module with that
# reason instead of failing to load; the agictl interpreter has it and runs it.
import importlib.util as _importlib_util
import unittest as _unittest

if _importlib_util.find_spec("click") is None:
    raise _unittest.SkipTest("click is not installed in this interpreter; "
                             "the agictl interpreter runs this module")

import json
import os
import sys
import unittest

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)

import organization_store as store  # noqa: E402
from agictl import organization_cli  # noqa: E402
from harness.tests.test_organization_db import OrgDBTestBase  # noqa: E402

PASSWORD = "correct-horse-battery"
MAIL = {
    "email_address": "jo@example.com",
    "imap": {"host": "imap.example.com", "port": 993},
    "auth": {"user": "jo@example.com", "password": PASSWORD},
    "sorting": {"keep_days": 30},
}


class TestWhichValueIsASecret(unittest.TestCase):
    def hidden(self, settings):
        text, hidden = organization_cli.hide_secrets(json.dumps(settings))
        return json.loads(text), hidden

    def test_a_mailbox_keeps_its_settings_and_loses_its_password(self):
        shown, hidden = self.hidden(MAIL)
        self.assertTrue(hidden)
        self.assertEqual(shown["auth"], {"user": "jo@example.com", "password": "[hidden]"})
        self.assertEqual(shown["imap"], MAIL["imap"])
        self.assertEqual(shown["email_address"], "jo@example.com")
        self.assertEqual(shown["sorting"], MAIL["sorting"])

    def test_names_that_hold_a_secret(self):
        for name in ("password", "Password", "app_password", "smtp-pass", "pwd", "api_key", "apiKey",
                     "access_token", "refresh_token", "client_secret", "private_key", "Authorization",
                     "session_cookie", "credentials"):
            shown, hidden = self.hidden({name: "value", "host": "example.com"})
            self.assertEqual(shown, {name: "[hidden]", "host": "example.com"}, name)
            self.assertTrue(hidden)

    def test_names_that_do_not(self):
        settings = {"host": "example.com", "port": 993, "user": "jo", "email_address": "jo@example.com",
                    "auth": {"method": "plain"}, "use_tls": True, "folder": "INBOX"}
        self.assertEqual(self.hidden(settings), (settings, False))

    def test_everything_below_a_secret_name_is_hidden(self):
        shown, _ = self.hidden({"tokens": {"access": "a", "refresh": "b", "expires": 3600},
                                "keys": ["one", "two"], "servers": [{"host": "a", "password": "p"}]})
        self.assertEqual(shown, {"tokens": {"access": "[hidden]", "refresh": "[hidden]", "expires": "[hidden]"},
                                 "keys": ["[hidden]", "[hidden]"],
                                 "servers": [{"host": "a", "password": "[hidden]"}]})

    def test_an_empty_value_stays_empty_so_not_set_can_be_told_from_set(self):
        self.assertEqual(self.hidden({"password": "", "token": None}), ({"password": "", "token": None}, False))

    def test_what_is_not_a_json_object_is_hidden_whole(self):
        self.assertEqual(organization_cli.hide_secrets("user:pass@host"), ("[hidden]", True))
        self.assertEqual(organization_cli.hide_secrets('["a", "b"]'), ("[hidden]", True))
        self.assertEqual(organization_cli.hide_secrets(""), ("", False))
        self.assertEqual(organization_cli.hide_secrets(None), (None, False))


class TestTheCommands(OrgDBTestBase):
    def setUp(self):
        super().setUp()
        self.record = store.insert("credential", {
            "name": "Mail of Jo", "auth_type": "imap", "configuration": json.dumps(MAIL), "notes": "Support"})
        store.insert("credential", {"name": "Plain", "auth_type": "api", "configuration": '{"host": "example.com"}'})

    def cli_in(self, text, *args):
        """Like `cli`, with text on standard input."""
        from click.testing import CliRunner
        import click

        def json_response(success, **kw):
            print(json.dumps({"success": success, **kw}))
            return success

        @click.group()
        def root():
            pass
        organization_cli.register(root, json_response=json_response)
        return CliRunner().invoke(root, list(args), input=text, catch_exceptions=False)

    def test_a_list_never_prints_a_secret(self):
        result = self.cli("organization", "credential", "list")
        self.assertNotIn(PASSWORD, result.output)
        rows = self.last_json(result)["rows"]
        self.assertEqual(len(rows), 2)
        mail = next(row for row in rows if row["name"] == "Mail of Jo")
        settings = json.loads(mail["configuration"])
        self.assertEqual(settings["auth"]["password"], "[hidden]")
        self.assertEqual(settings["email_address"], "jo@example.com")      # what `email_cli.py credentials` reads
        # No option of the list prints one.
        refused = self.cli("organization", "credential", "list", "--secret")
        self.assertNotEqual(refused.exit_code, 0)
        self.assertNotIn(PASSWORD, refused.output)

    def test_get_hides_and_says_so(self):
        result = self.cli("organization", "credential", "get", str(self.record))
        self.assertNotIn(PASSWORD, result.output)
        reply = self.last_json(result)
        self.assertTrue(reply["secrets_hidden"])
        self.assertEqual(reply["row"]["notes"], "Support")
        self.assertEqual(json.loads(reply["row"]["configuration"])["imap"]["host"], "imap.example.com")

    def test_get_with_secret_prints_the_row_as_stored(self):
        reply = self.last_json(self.cli("organization", "credential", "get", str(self.record), "--secret"))
        self.assertNotIn("secrets_hidden", reply)
        self.assertEqual(json.loads(reply["row"]["configuration"]), MAIL)

    def test_a_record_with_no_secret_is_not_marked(self):
        reply = self.last_json(self.cli("organization", "credential", "get", "2"))
        self.assertNotIn("secrets_hidden", reply)
        self.assertEqual(json.loads(reply["row"]["configuration"]), {"host": "example.com"})

    def test_other_entities_are_printed_as_before_and_take_no_secret_option(self):
        org = store.insert("org", {"name": "Example Ltd"})
        reply = self.last_json(self.cli("organization", "org", "get", str(org)))
        self.assertEqual(reply["row"]["name"], "Example Ltd")
        self.assertNotIn("secrets_hidden", reply)
        self.assertNotEqual(self.cli("organization", "org", "get", str(org), "--secret").exit_code, 0)
        self.assertNotEqual(self.cli("organization", "org", "add", "--name", "x",
                                     "--configuration-stdin").exit_code, 0)

    def test_the_email_library_reads_the_password_through_the_real_command(self):
        sys.path.insert(0, os.path.join(CORE_INFRA, "skills", "email_access"))
        import email_sources

        def run(arguments, timeout=30):
            return self.cli(*arguments).output
        self.assertEqual(email_sources.organization_settings(self.record, run=run)["auth"]["password"], PASSWORD)
        listed = email_sources.organization_credentials(run=run)
        self.assertIn({"reference": f"organization:{self.record}", "name": "Mail of Jo", "auth_type": "imap",
                       "mailbox": "jo@example.com"}, listed)
        self.assertNotIn(PASSWORD, json.dumps(listed))

    def test_the_settings_can_come_on_standard_input(self):
        added = self.last_json(self.cli_in(json.dumps(MAIL) + "\n", "organization", "credential", "add",
                                           "--name", "Second", "--auth-type", "imap", "--configuration-stdin"))
        self.assertTrue(added["success"], added)
        self.assertEqual(json.loads(store.get("credential", added["id"])["configuration"]), MAIL)

        changed = dict(MAIL, auth={"user": "jo@example.com", "password": "another-one"})
        updated = self.last_json(self.cli_in(json.dumps(changed), "organization", "credential", "update",
                                             str(added["id"]), "--configuration-stdin"))
        self.assertTrue(updated["success"], updated)
        self.assertEqual(json.loads(store.get("credential", added["id"])["configuration"]), changed)

    def test_both_forms_at_once_are_refused_and_nothing_is_stored(self):
        reply = self.last_json(self.cli_in("{}", "organization", "credential", "update", str(self.record),
                                           "--configuration", "{}", "--configuration-stdin"))
        self.assertFalse(reply["success"])
        self.assertEqual(json.loads(store.get("credential", self.record)["configuration"]), MAIL)

    def test_the_argument_form_still_works(self):
        reply = self.last_json(self.cli("organization", "credential", "update", str(self.record),
                                        "--notes", "Sales"))
        self.assertTrue(reply["success"])
        self.assertEqual(store.get("credential", self.record)["notes"], "Sales")


if __name__ == "__main__":
    unittest.main()
