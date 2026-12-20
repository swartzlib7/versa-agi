"""The agent that asked for a system package is told the Primary User's decision, once, whichever way it was made."""

from __future__ import annotations

import os
import sqlite3
import sys
import unittest
from unittest import mock

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)

from harness.tests.decision_case import DecisionCase, cli  # noqa: E402


class PackageCase(DecisionCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(cli, "_request_instance_sync")
        patcher.start()
        self.addCleanup(patcher.stop)

    def request(self, name="ffmpeg", by="iris"):
        out = self.answer(["pkg", "request", name, "--reason", "To cut video"], caller=by)
        self.assertTrue(out["success"], out)

    def package(self, name="ffmpeg"):
        return self.agents("SELECT * FROM system_packages WHERE name=?", (name,))[0]

    def remote(self, name, status):
        """A decision made in the VersaVoice app, as the instance sync applies it."""
        with mock.patch.dict(os.environ, {"AGICTL_AGENTS_DB": self.agents_db}):
            return cli._apply_remote_package_decision(name, status)


class TestApprove(PackageCase):
    def test_the_agent_that_asked_is_told_and_nobody_else(self):
        self.request()
        out = self.answer(["pkg", "approve", "ffmpeg"])
        self.assertTrue(out["success"], out)
        self.assertTrue(out["requester_notified"])
        self.assertEqual(len(self.inbox("iris")), 1)
        self.assertIn("approved the system package 'ffmpeg'", self.inbox("iris")[0])
        self.assertIn("agictl pkg install ffmpeg", self.inbox("iris")[0])
        self.assertEqual(self.inbox("coa"), [])
        self.assertEqual(self.inbox("otto"), [])

    def test_a_told_approval_is_marked_so_the_prompt_line_does_not_repeat_it(self):
        self.request()
        self.answer(["pkg", "approve", "ffmpeg"])
        row = self.package()
        self.assertEqual(row["status"], "approved")
        self.assertIsNotNone(row["notified_at"])
        # The query Lifeline's prompt block runs.
        waiting = self.agents("SELECT name FROM system_packages WHERE status='approved' "
                              "AND requested_by='iris' AND notified_at IS NULL")
        self.assertEqual(waiting, [])

    def test_a_second_approve_is_refused_and_sends_nothing(self):
        self.request()
        self.answer(["pkg", "approve", "ffmpeg"])
        out = self.answer(["pkg", "approve", "ffmpeg"])
        self.assertFalse(out["success"])
        self.assertIn("already approved", out["error"])
        self.assertEqual(len(self.inbox("iris")), 1)

    def test_a_notice_that_cannot_be_stored_leaves_the_prompt_line_as_the_net(self):
        self.request()
        with mock.patch.object(cli, "messages_db", os.path.join(self._tmp.name, "none", "m.db")):
            out = self.answer(["pkg", "approve", "ffmpeg"])
        self.assertTrue(out["success"], out)
        self.assertFalse(out["requester_notified"])
        row = self.package()
        self.assertEqual(row["status"], "approved")
        self.assertIsNone(row["notified_at"])

    def test_a_package_the_primary_user_added_has_nobody_to_tell(self):
        self.agents("INSERT INTO system_packages (name, status, requested_by) VALUES ('htop', 'requested', 'pu')")
        out = self.answer(["pkg", "approve", "htop"])
        self.assertTrue(out["success"], out)
        self.assertFalse(out["requester_notified"])
        self.assertEqual(self._rows(self.messages_db, "SELECT COUNT(*) FROM messages", ())[0][0], 0)

    def test_an_agent_that_is_gone_is_not_written_to(self):
        self.agents("INSERT INTO system_packages (name, status, requested_by) VALUES ('htop', 'requested', 'nova')")
        self.assertFalse(self.answer(["pkg", "approve", "htop"])["requester_notified"])
        self.assertEqual(self._rows(self.messages_db, "SELECT COUNT(*) FROM messages", ())[0][0], 0)

    def test_an_agent_cannot_decide(self):
        self.request()
        for command in (["pkg", "approve", "ffmpeg"], ["pkg", "deny", "ffmpeg", "--reason", "no"]):
            result = self.invoke(command, caller="coa")
            self.assertNotEqual(result.exit_code, 0)
        self.assertEqual(self.package()["status"], "requested")
        self.assertEqual(self.inbox("iris"), [])


class TestDeny(PackageCase):
    def test_with_a_reason_the_agent_is_told_it_and_it_is_stored(self):
        self.request()
        out = self.answer(["pkg", "deny", "ffmpeg", "--reason", "Too large\nfor this disk"])
        self.assertTrue(out["success"], out)
        self.assertTrue(out["requester_notified"])
        notice = self.inbox("iris")
        self.assertEqual(len(notice), 1)
        self.assertIn("did not approve the system package 'ffmpeg'", notice[0])
        self.assertIn("Their reason: Too large for this disk", notice[0])
        row = self.package()
        self.assertEqual((row["status"], row["decision_reason"]), ("denied", "Too large for this disk"))
        self.assertIsNone(row["notified_at"])

    def test_without_a_reason(self):
        self.request()
        self.answer(["pkg", "deny", "ffmpeg"])
        self.assertIn("No reason was given.", self.inbox("iris")[0])
        self.assertIsNone(self.package()["decision_reason"])

    def test_a_second_deny_is_refused_and_sends_nothing(self):
        self.request()
        self.answer(["pkg", "deny", "ffmpeg", "--reason", "No"])
        out = self.answer(["pkg", "deny", "ffmpeg", "--reason", "Still no"])
        self.assertFalse(out["success"])
        self.assertIn("already denied", out["error"])
        self.assertEqual(len(self.inbox("iris")), 1)
        self.assertEqual(self.package()["decision_reason"], "No")

    def test_approved_after_a_denial_the_reason_is_cleared_and_the_agent_is_told(self):
        self.request()
        self.answer(["pkg", "deny", "ffmpeg", "--reason", "No"])
        self.answer(["pkg", "approve", "ffmpeg"])
        self.assertIsNone(self.package()["decision_reason"])
        self.assertEqual(len(self.inbox("iris")), 2)
        self.assertIn("approved", self.inbox("iris")[1])

    def test_the_list_shows_the_reason(self):
        self.request()
        self.answer(["pkg", "deny", "ffmpeg", "--reason", "Too large"])
        result = self.invoke(["pkg", "list"], caller="iris")
        self.assertEqual(result.exit_code, 0, result.stdout)
        self.assertIn("Decision", result.stdout)
        self.assertIn("Too large", result.stdout)

    def test_on_a_table_without_the_new_column_the_decision_and_the_notice_still_work(self):
        self.request()
        with sqlite3.connect(self.agents_db) as conn:
            conn.execute("ALTER TABLE system_packages DROP COLUMN decision_reason")
        out = self.answer(["pkg", "deny", "ffmpeg", "--reason", "Too large"])
        self.assertTrue(out["success"], out)
        self.assertEqual(self.package()["status"], "denied")
        self.assertIn("Their reason: Too large", self.inbox("iris")[0])
        self.assertEqual(self.invoke(["pkg", "list"], caller="iris").exit_code, 0)
        self.request("htop")
        self.assertTrue(self.answer(["pkg", "approve", "htop"])["requester_notified"])


class TestTheDecisionFromTheApp(PackageCase):
    def test_approved_and_denied_send_the_same_notices(self):
        self.request("ffmpeg", by="iris")
        self.request("htop", by="otto")
        self.assertEqual(self.remote("ffmpeg", "approved"), "approved")
        self.assertEqual(self.remote("htop", "denied"), "denied")
        self.assertIn("approved the system package 'ffmpeg'", self.inbox("iris")[0])
        self.assertIn("did not approve the system package 'htop'", self.inbox("otto")[0])
        self.assertIn("No reason was given.", self.inbox("otto")[0])
        self.assertIsNotNone(self.package("ffmpeg")["notified_at"])

    def test_a_decision_that_is_already_in_place_sends_nothing(self):
        self.request()
        self.remote("ffmpeg", "approved")
        self.assertEqual(self.remote("ffmpeg", "approved"), "unchanged")
        self.assertEqual(len(self.inbox("iris")), 1)

    def test_taken_back_to_requested_sends_nothing(self):
        self.request()
        self.remote("ffmpeg", "approved")
        self.assertEqual(self.remote("ffmpeg", "requested"), "requested")
        self.assertEqual(len(self.inbox("iris")), 1)
        self.assertEqual(self.package()["status"], "requested")

    def test_it_starts_no_instance_sync(self):
        self.request()
        cli._request_instance_sync.reset_mock()
        self.remote("ffmpeg", "denied")
        self.answer(["pkg", "approve", "ffmpeg"])
        cli._request_instance_sync.assert_not_called()


class TestTheSchema(unittest.TestCase):
    def test_the_column_is_added_on_install_and_on_update(self):
        with open(os.path.join(CORE_INFRA, "scripts", "init_agents_db.sh"), encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn('"ALTER TABLE system_packages ADD COLUMN decision_reason TEXT;" 2>/dev/null || true', text)


if __name__ == "__main__":
    unittest.main()
