"""Connection invitation follow-up (state_live_voice_call.md §3.11, LVC-26).

`agictl connection request` creates one check_connection task per contact,
first check in 15 minutes, carrying the reason.
"""

from __future__ import annotations

# This module needs click. An interpreter without it skips the whole module with that
# reason instead of failing to load; the agictl interpreter has it and runs it. run_tests.py
# checks that every test passes on at least one interpreter.
import importlib.util as _importlib_util
import unittest as _unittest

if _importlib_util.find_spec("click") is None:
    raise _unittest.SkipTest("click is not installed in this interpreter; "
                             "the agictl interpreter runs this module")

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from click.testing import CliRunner

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)
sys.path.insert(0, os.path.join(CORE_INFRA, "agictl"))

import agictl.cli as agictl_cli  # noqa: E402
import comms  # noqa: E402
from agitop.data.tasks_reader import (  # noqa: E402
    CONNECTION_CHECK_MINUTES, TasksReader,
)

DANA = "testUidDana00000000000000001"
SAM = "testUidSam000000000000000002"


class _Db(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "tasks.db")
        subprocess.run(["bash", os.path.join(CORE_INFRA, "scripts", "init_tasks_db.sh"), self.db],
                       check=True, capture_output=True)
        self.reader = TasksReader(self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def rows(self):
        con = sqlite3.connect(self.db)
        con.row_factory = sqlite3.Row
        out = [dict(r) for r in con.execute(
            "SELECT id, title, description, status, assigned_to, tags, callback_action, "
            "(julianday(wake_after) - julianday('now')) * 1440 AS wake_in_min, "
            "(julianday(due_date) - julianday('now')) * 1440 AS due_in_min "
            "FROM tasks ORDER BY id")]
        con.close()
        return out


class TestScheduleConnectionCheck(_Db):
    def test_first_check_in_15_minutes_with_reason(self):
        task_id = self.reader.schedule_connection_check(
            "coa", DANA, "Dana Example", "Live call: test call the Primary User asked for")
        self.assertIsNotNone(task_id)
        [row] = self.rows()
        self.assertEqual(row["title"], "Check connection: Dana Example")
        self.assertEqual(row["status"], "blocked")
        self.assertEqual(row["assigned_to"], "coa")
        self.assertEqual(row["tags"], f"connection:{DANA}")
        self.assertEqual(row["callback_action"], "check_connection")
        self.assertAlmostEqual(row["wake_in_min"], CONNECTION_CHECK_MINUTES, delta=1)
        self.assertAlmostEqual(row["due_in_min"], CONNECTION_CHECK_MINUTES, delta=1)
        self.assertIn("Live call: test call the Primary User asked for", row["description"])
        self.assertIn(f"recipient_id={DANA}", row["description"])
        self.assertIn("snooze <this_task_id> 30", row["description"])
        self.assertIn("snooze <this_task_id> 1440", row["description"])

    def test_same_contact_reuses_open_task(self):
        first = self.reader.schedule_connection_check("coa", DANA, "Dana Example")
        again = self.reader.schedule_connection_check("coa", DANA, "Dana Example", "second ask")
        self.assertEqual(first, again)
        self.assertEqual(len(self.rows()), 1)

    def test_second_contact_gets_its_own_task(self):
        self.reader.schedule_connection_check("coa", DANA, "Dana Example")
        self.reader.schedule_connection_check("coa", SAM, "Sam")
        self.assertEqual([r["tags"] for r in self.rows()],
                         [f"connection:{DANA}", f"connection:{SAM}"])

    def test_done_task_does_not_block_a_new_invitation(self):
        first = self.reader.schedule_connection_check("coa", DANA, "Dana Example")
        self.reader.update_task_status(first, "done")
        second = self.reader.schedule_connection_check("coa", DANA, "Dana Example")
        self.assertNotEqual(first, second)


class TestConnectionRequestCommand(_Db):
    def setUp(self):
        super().setUp()
        conf = os.path.join(self.tmp.name, "coa_config.json")
        with open(conf, "w") as f:
            json.dump({"versavoice": {"api_token": "tok", "sub_account_id": "sub_1"}}, f)
        self.env = {"AGICTL_CONFIG": conf}
        # COA is in the registry: the External Comms check refuses when it
        # cannot read the registry (SEC-TD-13).
        agents_db = os.path.join(self.tmp.name, "agents.db")
        with sqlite3.connect(agents_db) as conn:
            conn.execute("CREATE TABLE agents (name TEXT, protected INTEGER, can_message_connections INTEGER)")
            conn.execute("INSERT INTO agents VALUES ('coa', 1, 1)")
        self._patches = [
            patch.object(agictl_cli, "tasks_db", self.db),
            patch.object(agictl_cli, "tasks_reader", self.reader),
            patch.object(agictl_cli, "agents_db", agents_db),
        ]
        for p in self._patches:
            p.start()

    def tearDown(self):
        for p in reversed(self._patches):
            p.stop()
        super().tearDown()

    def invoke(self, link_response):
        def api(endpoint, token, method="GET", body=None, timeout=None):
            if endpoint == "/connections":
                return {"connections": [{"uid": DANA, "displayName": "Dana Example"}]}
            return link_response

        with patch.object(comms, "api_request", side_effect=api), patch.dict(os.environ, self.env):
            return CliRunner().invoke(agictl_cli.cli, [
                "connection", "request", DANA, "--reason", "Live call: test call",
            ])

    def test_invitation_creates_follow_up(self):
        res = self.invoke({"success": True, "data": {"displayName": "Dana Example"}})
        self.assertEqual(res.exit_code, 0, res.output)
        out = json.loads(res.output.strip().splitlines()[-1])
        self.assertEqual(out["status"], "invitation_sent")
        [row] = self.rows()
        self.assertEqual(out["follow_up_task_id"], row["id"])
        self.assertEqual(row["assigned_to"], "coa")
        self.assertIn("Live call: test call", row["description"])
        self.assertIn("15 minutes", out["follow_up"])

    def test_an_agent_is_connected_at_once_with_no_follow_up(self):
        # Another agent (own or a contact's): the server links it and says
        # "accepted". Nothing to wait for, so no check_connection task.
        for status, kind in (("accepted", "own_agent"),
                             ("accepted", "foreign_agent"),
                             ("already_connected", None)):
            res = self.invoke({"success": True, "status": status, "kind": kind})
            self.assertEqual(res.exit_code, 0, res.output)
            out = json.loads(res.output.strip().splitlines()[-1])
            self.assertEqual(out["status"], "connected")
            self.assertNotIn("follow_up_task_id", out)
            self.assertEqual(self.rows(), [])

    def test_a_person_still_gets_the_follow_up(self):
        res = self.invoke({"success": True, "status": "pending"})
        out = json.loads(res.output.strip().splitlines()[-1])
        self.assertEqual(out["status"], "invitation_sent")
        self.assertEqual(len(self.rows()), 1)

    def test_asked_again_before_they_answer(self):
        # IA-17: VersaVoice gives back the open invitation; the same task.
        first = self.invoke({"success": True, "status": "pending", "invitationId": "inv_1"})
        first_out = json.loads(first.output.strip().splitlines()[-1])
        again = self.invoke({"success": True, "status": "pending", "invitationId": "inv_1",
                             "alreadyInvited": True})
        self.assertEqual(again.exit_code, 0, again.output)
        out = json.loads(again.output.strip().splitlines()[-1])
        self.assertEqual(out["status"], "already_invited")
        self.assertEqual(out["follow_up_task_id"], first_out["follow_up_task_id"])
        self.assertIn("No second invitation", out["note"])
        self.assertEqual(len(self.rows()), 1)

    def test_asked_after_they_declined(self):
        # The Primary User, 2026-12-20: a new invitation goes out, and the agent is told.
        res = self.invoke({"success": True, "status": "pending", "invitationId": "inv_2",
                           "declinedBefore": "2026-12-18"})
        self.assertEqual(res.exit_code, 0, res.output)
        out = json.loads(res.output.strip().splitlines()[-1])
        self.assertEqual(out["status"], "invitation_sent")
        self.assertEqual(out["declined_before"], "2026-12-18")
        self.assertIn("declined your last invitation on 2026-12-18", out["note"])
        self.assertIn("Tell whoever asked", out["note"])
        self.assertTrue(out["follow_up_task_id"])
        self.assertEqual(len(self.rows()), 1)

    def test_refused_invitation_creates_nothing(self):
        res = self.invoke({"success": False, "message": "Forbidden"})
        self.assertNotIn("invitation_sent", res.output)
        self.assertEqual(self.rows(), [])


class TestNotConnectedHint(unittest.TestCase):
    """VersaVoice's refusal names no command; agictl adds its own where it fits (IA-18)."""

    PERSON = {"error": "not_connected", "reason": "not_an_agent",
              "message": "Not connected to this recipient."}

    def test_a_person_gets_the_connection_request_command(self):
        hint = comms.not_connected_hint(self.PERSON, DANA)
        self.assertEqual(hint, "To reach a person, send a connection request first: "
                               f"agictl connection request {DANA}")

    def test_no_hint_for_an_agent_or_another_error(self):
        for response in ({"error": "not_connected", "reason": "agent_not_open"},
                         {"error": "not_connected", "reason": "owner_not_connected"},
                         {"error": "agent_not_open"},
                         {"error": "api_account_pending"},
                         None, "text"):
            self.assertEqual(comms.not_connected_hint(response, DANA), "", response)

    def test_send_message_prints_it_after_the_refusal(self):
        lines = []
        with patch.object(comms, "api_request", return_value=dict(self.PERSON)), \
                patch.object(comms.console, "print", side_effect=lambda text, *a, **k: lines.append(str(text))):
            ok = comms.send_message("token", "agent-1", DANA, "hello", "typed", ":memory:")
        self.assertFalse(ok)
        self.assertIn("Failed to send message", lines[0])
        self.assertEqual(lines[1], comms.not_connected_hint(self.PERSON, DANA))


if __name__ == "__main__":
    unittest.main()
