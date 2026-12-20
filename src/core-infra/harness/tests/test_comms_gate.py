"""The External Comms check (SEC-TD-13) and an awareness action without a conclusion.

state_security.md SEC-TD-13: a subagent writes to a contact or invites one only
with External Comms on; when the setting cannot be read the answer is no.
state_memory.md: `awareness add action` without `--action-conclusion-id`
crashed on a warning, so agents wrote conclusions only to carry an action.
"""

from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from decision_case import CORE_INFRA, DecisionCase, cli  # noqa: E402

SPONSOR = "uid-primary-user"


@unittest.skipIf(cli is None, "click not installed in this interpreter")
class TestCommsGate(DecisionCase):
    def setUp(self):
        super().setUp()
        self.agents("UPDATE agents SET can_message_connections=1 WHERE name='otto'")
        self.broken = os.path.join(self._tmp.name, "broken.db")
        with open(self.broken, "w", encoding="utf-8") as out:
            out.write("this is not a database\n")

    def refused(self, caller, contact="uid-contact", db=None):
        with mock.patch.object(cli, "agents_db", db or self.agents_db):
            return cli._comms_refused(caller, "Test.", contact, SPONSOR)

    def test_a_subagent_with_comms_off_is_refused(self):
        self.assertIn("External comms not enabled", self.refused("iris"))

    def test_a_subagent_with_comms_on_and_coa_may(self):
        self.assertEqual(self.refused("otto"), "")
        self.assertEqual(self.refused("coa"), "")

    def test_anyone_may_write_to_the_primary_user(self):
        self.assertEqual(self.refused("iris", contact=SPONSOR), "")
        self.assertEqual(self.refused("iris", contact=SPONSOR, db=self.broken), "")

    def test_an_unreadable_database_refuses_and_never_lets_through(self):
        for caller in ("iris", "otto", "coa"):
            text = self.refused(caller, db=self.broken)
            self.assertIn("External comms could not be checked", text, caller)
            self.assertIn("Nothing was sent", text)
        missing = os.path.join(self._tmp.name, "gone", "agents.db")
        self.assertIn("could not be checked", self.refused("iris", db=missing))

    def test_an_invitation_by_a_subagent_with_comms_off_is_refused(self):
        result = self.invoke(["connection", "request", "uid-contact"], caller="iris")
        self.assertEqual(result.exit_code, 1, result.stdout)
        self.assertIn("cannot send connection invitations", result.stdout)
        self.assertIn("External comms not enabled", result.stdout)

    def test_an_invitation_is_refused_when_the_setting_cannot_be_read(self):
        with mock.patch.object(cli, "agents_db", self.broken):
            result = self.invoke(["connection", "request", "uid-contact"], caller="otto")
        self.assertEqual(result.exit_code, 1, result.stdout)
        self.assertIn("could not be checked", result.stdout)

    def test_both_commands_use_the_one_check_and_none_fails_open(self):
        with open(os.path.join(CORE_INFRA, "agictl", "cli.py"), encoding="utf-8") as handle:
            source = handle.read()
        self.assertNotIn("Fail open — DB unavailable", source)
        send = source[source.index("def message_send("):source.index("def message_send(") + 20000]
        self.assertIn("_comms_refused(caller,", send)
        request = source[source.index("def connection_request("):]
        self.assertIn("_comms_refused(caller,", request[:4000])


@unittest.skipIf(cli is None, "click not installed in this interpreter")
class TestAwarenessAction(DecisionCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(cli, "cycles_db", os.path.join(self._tmp.name, "cycles.db"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_an_action_without_a_conclusion_is_saved(self):
        out = self.answer(["awareness", "add", "action", "--subject", "system",
                           "--content", "Check the backup every Monday"], caller="coa")
        self.assertTrue(out["success"], out)
        row = self.tasks("SELECT type, action_conclusion_id FROM agent_awareness WHERE id=?", (out["id"],))[0]
        self.assertEqual((row["type"], row["action_conclusion_id"]), ("action", None))

    def test_an_action_linked_to_its_conclusion_is_saved(self):
        conclusion = self.answer(["awareness", "add", "conclusion", "--subject", "self",
                                  "--content", "Long reports go unread"], caller="coa")
        action = self.answer(["awareness", "add", "action", "--subject", "self",
                              "--content", "Send a summary first",
                              "--action-conclusion-id", str(conclusion["id"])], caller="coa")
        self.assertTrue(action["success"], action)
        row = self.tasks("SELECT action_conclusion_id FROM agent_awareness WHERE id=?", (action["id"],))[0]
        self.assertEqual(row[0], conclusion["id"])

    def test_the_skill_says_an_action_may_stand_alone(self):
        with open(os.path.join(CORE_INFRA, "skills", "memory_management.md"), encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("Never write a conclusion only to carry an action", text)


if __name__ == "__main__":
    unittest.main()
