"""What COA is told of the Primary User's decisions on a subagent, and what the agent commands refuse."""

from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)

from agictl import decision_notices as notices  # noqa: E402
from harness.tests.decision_case import DecisionCase, cli  # noqa: E402


class TestTheTexts(unittest.TestCase):
    def test_an_approval_says_what_to_do_next_and_gives_the_job_an_end(self):
        text = notices.subagent_approved("iris", "Developer", 41)
        self.assertIn("approved the subagent 'iris'", text)
        self.assertIn("role: Developer", text)
        self.assertIn("agent_management", text)
        self.assertIn("its duties, its projects, its first task, then its brief", text)
        self.assertIn("task #41", text)
        self.assertIn("Do not add one", text)
        self.assertIn("close it", text)

    def test_an_approval_without_a_housekeeping_task_does_not_name_one(self):
        self.assertNotIn("housekeeping", notices.subagent_approved("iris", "", None))
        self.assertIn("role: not set", notices.subagent_approved("iris", "", None))

    def test_a_removal_says_what_is_gone(self):
        self.assertIn("removed the subagent 'iris'", notices.removal_confirmed("iris"))
        self.assertIn("archived where only the Primary User can reach it", notices.removal_confirmed("iris"))
        self.assertIn("was not archived", notices.removal_confirmed("iris", archived=False))

    def test_a_registration_that_was_not_approved(self):
        text = notices.registration_declined("iris")
        self.assertIn("did not approve the subagent 'iris'", text)
        self.assertIn("Do not register it again unless they ask", text)

    def test_a_removal_taken_back(self):
        self.assertIn("active again", notices.removal_cancelled("iris"))

    def test_package_texts(self):
        self.assertIn("agictl pkg install ffmpeg", notices.package_approved("ffmpeg"))
        self.assertIn("No reason was given.", notices.package_denied("ffmpeg"))
        self.assertIn("Their reason: Too large for this disk", notices.package_denied("ffmpeg", " Too large\nfor   this disk "))
        self.assertIn("Do not ask for it again", notices.package_denied("ffmpeg"))

    def test_a_reason_is_one_line_and_cut(self):
        self.assertEqual(notices.clean_reason("a\n b\t c"), "a b c")
        self.assertEqual(len(notices.clean_reason("x" * 1000)), notices.REASON_MAX)
        self.assertEqual(notices.clean_reason(None), "")

    def test_no_text_names_a_command_for_the_primary_user_or_uses_the_old_words(self):
        texts = [notices.subagent_approved("iris", "Developer", 1), notices.removal_confirmed("iris"),
                 notices.registration_declined("iris"), notices.removal_cancelled("iris"),
                 notices.package_approved("ffmpeg"), notices.package_denied("ffmpeg", "no")]
        for text in texts:
            for word in ("sudo", "further agent", "sub-agent", "dashboard", "—", "every cycle", "keep checking"):
                self.assertNotIn(word, text)


class TestDeliver(DecisionCase):
    def test_one_unread_inbox_row_from_lifeline(self):
        self.assertTrue(notices.deliver(self.messages_db, "COA", "Hello"))
        with sqlite3.connect(self.messages_db) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("SELECT * FROM messages").fetchall()
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual((row["direction"], row["from_user_id"], row["to_user_id"], row["display_name"]),
                         ("received", "lifeline", "coa", "Lifeline"))
        self.assertEqual((row["mode"], row["status"], row["channel"], row["text"]),
                         ("typed", "unprocessed", "internal", "Hello"))
        self.assertRegex(row["message_id"], r"^int_[0-9a-f]{16}$")

    def test_lifeline_counts_it_as_unread_mail(self):
        """The count Lifeline wakes an agent on (`agictl message count-unprocessed`)."""
        notices.deliver(self.messages_db, "coa", "Hello")
        with sqlite3.connect(self.messages_db) as conn:
            count = conn.execute(
                "SELECT COUNT(*) FROM messages WHERE direction='received' AND status='unprocessed' "
                "AND to_user_id='coa'").fetchone()[0]
        self.assertEqual(count, 1)

    def test_nothing_is_stored_without_an_agent_a_text_or_a_database(self):
        self.assertFalse(notices.deliver(self.messages_db, "", "Hello"))
        self.assertFalse(notices.deliver(self.messages_db, "coa", "  "))
        self.assertFalse(notices.deliver("", "coa", "Hello"))
        self.assertEqual(self.inbox("coa"), [])

    def test_a_database_that_cannot_be_written_is_false_not_an_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertFalse(notices.deliver(os.path.join(tmp, "missing", "messages.db"), "coa", "Hello"))
            empty = os.path.join(tmp, "empty.db")
            sqlite3.connect(empty).close()
            self.assertFalse(notices.deliver(empty, "coa", "Hello"))   # no messages table


class TestApproval(DecisionCase):
    def test_coa_is_told_once_with_the_role_and_the_task(self):
        task_id, told = cli._after_subagent_approved("iris", "Developer")
        self.assertTrue(told)
        self.assertEqual(len(self.inbox("coa")), 1)
        self.assertIn("approved the subagent 'iris' (role: Developer)", self.inbox("coa")[0])
        self.assertIn(f"task #{task_id}", self.inbox("coa")[0])
        self.assertEqual(self.inbox("iris"), [])

    def test_a_notice_that_cannot_be_stored_does_not_stop_the_approval_step(self):
        with mock.patch.object(cli, "messages_db", os.path.join(self._tmp.name, "none", "m.db")):
            task_id, told = cli._after_subagent_approved("iris", "Developer")
        self.assertFalse(told)
        self.assertIsNotNone(task_id)

    def test_a_task_that_cannot_be_made_does_not_stop_the_notice(self):
        with mock.patch.object(cli, "tasks_db", os.path.join(self._tmp.name, "none", "t.db")):
            task_id, told = cli._after_subagent_approved("iris", "Developer")
        self.assertIsNone(task_id)
        self.assertTrue(told)
        self.assertNotIn("housekeeping", self.inbox("coa")[0])

    def test_the_approve_command_runs_the_step_only_on_a_first_approval(self):
        """Source check: `agent approve` needs root and makes an account, so it is not run here."""
        with open(os.path.join(CORE_INFRA, "agictl", "cli.py"), encoding="utf-8") as handle:
            text = handle.read()
        body = text[text.index("def agent_approve(name, force):"):text.index('@agent.command("activate")')]
        self.assertIn('first_approval = (row["status"] or "") == "pending_approval"', body)
        activate = body.index("UPDATE agents SET os_user=?, inactive=0, status='idle'")
        step = body.index("_after_subagent_approved(name, role_label)")
        self.assertLess(activate, step)
        self.assertIn("if first_approval:", body[activate:step])
        self.assertNotIn("_request_instance_sync", body)


class TestRemoval(DecisionCase):
    def test_taken_back_by_the_primary_user_coa_is_told(self):
        self.set_agent("iris", "removal_requested", 1)
        out = self.answer(["agent", "cancel-remove", "iris"])
        self.assertTrue(out["success"], out)
        self.assertTrue(out["coa_notified"])
        self.assertEqual(len(self.inbox("coa")), 1)
        self.assertIn("took back the removal of the subagent 'iris'", self.inbox("coa")[0])
        self.assertEqual(tuple(self.agents("SELECT status, inactive FROM agents WHERE name='iris'")[0]), ("idle", 0))

    def test_taken_back_by_coa_itself_no_notice(self):
        self.set_agent("iris", "removal_requested", 1)
        out = self.answer(["agent", "cancel-remove", "iris"], caller="coa")
        self.assertTrue(out["success"], out)
        self.assertNotIn("coa_notified", out)
        self.assertEqual(self.inbox("coa"), [])

    def test_nothing_to_take_back_no_notice(self):
        result = self.invoke(["agent", "cancel-remove", "iris"])
        self.assertNotEqual(result.exit_code, 0)
        self.assertEqual(self.inbox("coa"), [])

    def test_the_confirm_command_tells_coa_after_the_row_is_gone(self):
        """Source check: `agent confirm-remove` needs root and deletes an account."""
        with open(os.path.join(CORE_INFRA, "agictl", "cli.py"), encoding="utf-8") as handle:
            text = handle.read()
        body = text[text.index("def agent_confirm_remove(name):"):text.index('@agent.command("cancel-remove")')]
        deleted = body.index('conn.execute("DELETE FROM agents WHERE name=?", (name,))')
        told = body.index("_tell_coa(notice)")
        self.assertLess(deleted, told)
        self.assertIn("registration_declined(name)", body)
        self.assertIn("removal_confirmed(name, archived=bool(archive_path))", body)
        self.assertNotIn("_request_instance_sync", body)

    def test_the_message_to_the_primary_user_names_where_they_confirm(self):
        with open(os.path.join(CORE_INFRA, "agictl", "cli.py"), encoding="utf-8") as handle:
            text = handle.read()
        body = text[text.index("def agent_request_remove(name, reason):"):text.index('@agent.command("confirm-remove"')]
        self.assertIn('" Confirm it in the VersaVoice app or in agitop."', body)
        self.assertNotIn("via the dashboard", body)


class TestAddIsBlockedOnlyByAPendingApproval(DecisionCase):
    def test_a_pending_subagent_blocks_and_is_named(self):
        self.set_agent("iris", "pending_approval", 1)
        result = self.invoke(["agent", "add", "nova", "--role", "dev"], caller="coa")
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("'iris' is still pending approval", result.stdout)
        self.assertEqual(self.agents("SELECT COUNT(*) FROM agents WHERE name='nova'")[0][0], 0)

    def test_a_deactivated_halted_or_removal_waiting_subagent_does_not_block(self):
        """`add` of a name that exists answers after the guard, so it shows the guard let it by."""
        for status, inactive in ((None, 1), ("halted", 1), ("removal_requested", 1), ("circuit_breaker", 1)):
            self.set_agent("iris", status, inactive)
            out = self.answer(["agent", "add", "otto", "--role", "dev"], caller="coa")
            self.assertTrue(out.get("success"), (status, out))
            self.assertEqual(out.get("note"), "Agent already exists")

    def test_adding_the_pending_one_again_says_it_exists(self):
        self.set_agent("iris", "pending_approval", 1)
        out = self.answer(["agent", "add", "iris", "--role", "dev"], caller="coa")
        self.assertEqual(out.get("note"), "Agent already exists")
        self.assertEqual(out.get("status"), "pending_approval")

    def test_the_answer_says_where_the_primary_user_approves(self):
        with open(os.path.join(CORE_INFRA, "agictl", "cli.py"), encoding="utf-8") as handle:
            text = handle.read()
        body = text[text.index("def agent_add(name, role):"):text.index('@agent.command("list-roles")')]
        self.assertIn("in the VersaVoice app or in agitop", body)
        self.assertNotIn("via the agitop dashboard \"", body)


class TestActivateAndDuties(DecisionCase):
    def test_activate_refuses_a_subagent_with_no_account(self):
        self.set_agent("iris", "pending_approval", 1)
        result = self.invoke(["agent", "activate", "iris"], caller="coa")
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("waits for the Primary User's approval and has no account yet", result.stdout)
        self.assertEqual(tuple(self.agents("SELECT status, inactive FROM agents WHERE name='iris'")[0]),
                         ("pending_approval", 1))

    def test_activate_still_activates_a_deactivated_subagent(self):
        self.set_agent("iris", None, 1)
        out = self.answer(["agent", "activate", "iris"], caller="coa")
        self.assertTrue(out["success"], out)
        self.assertEqual(self.agents("SELECT inactive FROM agents WHERE name='iris'")[0][0], 0)

    def test_set_duties_refuses_before_approval_and_makes_no_folder(self):
        self.set_agent("iris", "pending_approval", 1)
        duties = os.path.join(self._tmp.name, "duties.md")
        with open(duties, "w", encoding="utf-8") as out:
            out.write("### Duties\n")
        state = os.path.join(self._tmp.name, "state")
        with mock.patch.object(cli.agent_paths, "state_dir", return_value=os.path.join(state, "iris")):
            result = self.invoke(["agent", "set-duties", "iris", duties], caller="coa")
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("'iris' is not approved yet", result.stdout)
        self.assertFalse(os.path.exists(state))

    def test_set_duties_works_after_approval(self):
        duties = os.path.join(self._tmp.name, "duties.md")
        with open(duties, "w", encoding="utf-8") as out:
            out.write("### Duties\n")
        folder = os.path.join(self._tmp.name, "state", "iris")
        with (mock.patch.object(cli.agent_paths, "state_dir", return_value=folder),
              mock.patch.object(cli.subprocess, "run")):
            out = self.answer(["agent", "set-duties", "iris", duties], caller="coa")
        self.assertTrue(out["success"], out)
        self.assertTrue(os.path.isfile(os.path.join(folder, "duties.md")))


class TestSetModelClear(DecisionCase):
    def setUp(self):
        super().setUp()
        self.agents("UPDATE agents SET model='some-model' WHERE name='iris'")
        import model_change_log
        patcher = mock.patch.object(model_change_log, "note", return_value="")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_clear_alone_clears(self):
        out = self.answer(["agent", "set-model", "iris", "--clear"], caller="coa")
        self.assertTrue(out["success"], out)
        self.assertEqual((out["model"], out["was"]), ("", "some-model"))
        self.assertIsNone(self.agents("SELECT model FROM agents WHERE name='iris'")[0][0])

    def test_a_model_with_clear_is_refused(self):
        result = self.invoke(["agent", "set-model", "iris", "other-model", "--clear"], caller="coa")
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("Give a model or --clear, not both.", result.stdout)
        self.assertEqual(self.agents("SELECT model FROM agents WHERE name='iris'")[0][0], "some-model")

    def test_neither_is_refused_as_before(self):
        result = self.invoke(["agent", "set-model", "iris"], caller="coa")
        self.assertNotEqual(result.exit_code, 0)
        self.assertIn("Model argument required (or pass --clear)", result.stdout)


if __name__ == "__main__":
    unittest.main()
