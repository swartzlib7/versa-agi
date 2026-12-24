"""A person who asks for work is answered first, before the work starts.

3.17.0 shortened `communication_basic` and its numbered steps ("reply with what you
understood and what you will do", then track, then do) went with it. The rule is back
in both poise files and in the triage's advice for a work request (3.17.2).

The rule as text was followed in 3 of 73 measured wakes, so the harness keeps it:
a person who has waited 20 seconds of the agent's work is named in one reminder
(state_live_chat.md P10, LCH-39). The poise names a question beside work (LCH-40).

Run:  python -m unittest harness.tests.test_reply_first   (from core-infra)
"""

import os
import sys
import unittest

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)

RULE = ("**A person asks for work, or asks a question you have to look up: "
        "reply first, before you start**")


def _read(*parts):
    with open(os.path.join(CORE_INFRA, *parts), encoding="utf-8") as handle:
        return handle.read()


class TestReplyFirst(unittest.TestCase):
    def test_both_poise_files_say_it_in_the_inbound_order(self):
        for path in (("config", "coa_poise.md"), ("config", "roles", "agent_poise.md")):
            text = _read(*path)
            order = text[text.index("### Inbound message order"):]
            self.assertIn(RULE, order[:order.index("3. **mark-processed last**")], path)

    def test_an_agents_ack_gets_no_reply(self):
        """The inter-agent protocol that 3.17.0's shortened communication skill dropped."""
        for path in (("config", "coa_poise.md"), ("config", "roles", "agent_poise.md")):
            text = _read(*path)
            step1 = text[text.index("1. **Decide reply vs silence**"):text.index("2. **When a reply is needed**")]
            for words in ("never ack an ack", "an exchange is two messages", 'no "Thanks", "Great" or "Keep me posted"',
                          "Reply to an agent only for a question", "**A person's plain acknowledgment**",
                          "the Primary User's included: mark it processed and send nothing"):
                self.assertIn(words, step1, (path, words))

    def test_the_triage_does_not_ask_for_a_reply_to_a_persons_plain_ack(self):
        source = _read("harness", "triage.py")
        self.assertIn("a plain ok / thanks / got it with no question and no new", source)
        self.assertNotIn("prefer a brief \"\n            \"warm acknowledgment unless", source)

    def test_the_triage_advises_it_for_a_work_request(self):
        from harness import triage
        source = _read("harness", "triage.py")
        block = source[source.index('if result.classification == "work_request":'):]
        self.assertIn("Reply to them first, before you", block[:600])
        self.assertTrue(hasattr(triage, "TriageResult"))


PU = "Pu1Example2Uid3For4Docs56789"
JO = "Jo1Example2Uid3For4Docs56789"
OWN_AGENT = "Ag1Example2Uid3For4Docs56789"


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def _row(sender, message_id, name="", channel="vv"):
    return {"from_user_id": sender, "message_id": message_id, "display_name": name, "channel": channel}


class TestReminder(unittest.TestCase):
    """harness/reply_first.py: who waits, and when the agent is reminded."""

    def setUp(self):
        from harness.reply_first import ReplyFirst
        self.clock = Clock()
        self.wait = ReplyFirst(pu_ids={PU}, agent_ids={OWN_AGENT, "dev"}, clock=self.clock)

    def test_nothing_before_twenty_seconds(self):
        self.wait.note_rows([_row(PU, "m1", "Jo")])
        self.clock.now += 19
        self.assertIsNone(self.wait.due())

    def test_a_person_who_waited_is_named_once(self):
        self.wait.note_rows([_row(PU, "m1", "Jo")])
        self.clock.now += 21
        text = self.wait.due()
        self.assertIn("Jo wrote to you about 21 seconds ago and has not had", text)
        self.assertIn("Send Jo one short message now", text)
        self.assertIn("`agictl message send`", text)
        self.assertIsNotNone(self.wait.due(), "stays due until it is in the conversation")
        self.wait.mark()
        self.clock.now += 300
        self.assertIsNone(self.wait.due())

    def test_an_answer_sent_sooner_needs_no_reminder(self):
        self.wait.note_rows([_row(PU, "m1", "Jo")])
        self.clock.now += 12
        self.wait.note_send(PU)
        self.clock.now += 60
        self.assertIsNone(self.wait.due())

    def test_a_message_marked_processed_is_a_decision_for_silence(self):
        self.wait.note_rows([_row(JO, "m1", "Jo"), _row(JO, "m2", "Jo")])
        self.wait.note_processed("m1")
        self.clock.now += 30
        self.assertIsNotNone(self.wait.due(), "one of the two messages is still open")
        self.wait.note_processed("m2")
        self.assertIsNone(self.wait.due())

    def test_mail_from_an_agent_of_this_machine_starts_no_wait(self):
        self.wait.note_rows([_row(OWN_AGENT, "m1", "Dev"), _row("dev", "m2", "Dev", channel="internal")])
        self.clock.now += 60
        self.assertIsNone(self.wait.due())

    def test_two_people_are_named_together(self):
        self.wait.note_rows([_row(PU, "m1", "Jo"), _row(JO, "m2", "Sam")])
        self.clock.now += 25
        text = self.wait.due()
        self.assertIn("Jo and Sam wrote to you", text)
        self.assertIn("have not had", text)
        self.assertIn("Send them one short message", text)

    def test_a_person_with_no_name_is_still_reminded_of(self):
        self.wait.note_rows([_row(JO, "m1")])
        self.clock.now += 25
        text = self.wait.due()
        self.assertIn("A person wrote to you about 25 seconds ago and has not had", text)
        self.assertIn("Send them one short message", text)

    def test_a_new_message_after_the_answer_starts_a_new_wait(self):
        self.wait.note_rows([_row(PU, "m1", "Jo")])
        self.clock.now += 25
        self.assertIsNotNone(self.wait.due())
        self.wait.mark()
        self.wait.note_send(PU)
        self.clock.now += 100
        self.wait.note_rows([_row(PU, "m2", "Jo")])
        self.assertIsNone(self.wait.due())
        self.clock.now += 21
        self.assertIsNotNone(self.wait.due())

    def test_a_second_message_while_waiting_does_not_restart_the_wait(self):
        self.wait.note_rows([_row(PU, "m1", "Jo")])
        self.clock.now += 15
        self.wait.note_rows([_row(PU, "m2", "Jo")])
        self.clock.now += 6
        self.assertIsNotNone(self.wait.due())

    def test_the_mark_processed_command_is_read(self):
        from harness.reply_first import mark_processed_id
        self.assertEqual(mark_processed_id("message mark-processed m1"), "m1")
        self.assertEqual(mark_processed_id("mark-processed m1"), "m1")
        self.assertIsNone(mark_processed_id('message send Jo1 "hello"'))
        self.assertIsNone(mark_processed_id("message mark-processed"))
        self.assertIsNone(mark_processed_id(None))


class TestReminderWiring(unittest.TestCase):
    """Where the harness starts the wait, ends it and puts the reminder in. Source checks:
    the step loop needs a model."""

    @classmethod
    def setUpClass(cls):
        cls.text = _read("harness", "agent_harness.py")

    def test_the_wait_starts_with_the_wake_and_with_mail_in_the_cycle(self):
        self.assertIn("reply_first.note_rows(midcycle_inbox.unread_rows())", self.text)
        self.assertIn("reply_first.note_rows(midcycle_inbox.last_rows)", self.text)

    def test_a_send_or_a_mark_processed_that_went_through_ends_it(self):
        self.assertIn("if _sent_to and send_succeeded(content):\n"
                      "                                        reply_first.note_send(_sent_to[0])", self.text)
        self.assertIn("elif mark_processed_id(_cmd) and send_succeeded(content):", self.text)

    def test_the_reminder_waits_for_the_safe_point_and_is_marked_when_sent(self):
        at = self.text.index("_remind = reply_first.due()")
        gate = self.text.rindex("if not warning and gate_open and not shutdown_told and not sleep_told:", 0, at)
        self.assertLess(at - gate, 200)
        self.assertIn('warning, warn_tag, on_sent = _remind, "[REPLY FIRST]", reply_first.mark', self.text)
        # A shutdown or sleep notice in the same step replaces it and its mark.
        self.assertLess(at, self.text.index("_stop = _shutdown_requested() if gate_open"))


if __name__ == "__main__":
    unittest.main()
