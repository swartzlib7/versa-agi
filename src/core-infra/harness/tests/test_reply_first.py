"""A person who asks for work is answered first, before the work starts.

3.17.0 shortened `communication_basic` and its numbered steps ("reply with what you
understood and what you will do", then track, then do) went with it. The rule is back
in both poise files and in the triage's advice for a work request (3.17.2).

Run:  python -m unittest harness.tests.test_reply_first   (from core-infra)
"""

import os
import sys
import unittest

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)

RULE = "**A person asks for work: reply first, before you start**"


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


if __name__ == "__main__":
    unittest.main()
