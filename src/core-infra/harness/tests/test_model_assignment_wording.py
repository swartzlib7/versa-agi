"""An agent's model is the Primary User's choice (3.14.1).

Agents were told, in the view tools' refusal, both poise files and two skills,
to reassign a model themselves when it could not view an image. A COA did so
and kept undoing the Primary User's choice. Nothing an agent reads may tell it
to change a model on its own.
"""

import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
READ_BY_AGENTS = (
    "harness/agent_harness.py",
    "config/coa_poise.md",
    "config/roles/agent_poise.md",
    "skills/agent_model_management.md",
    "skills/cli_reference_agent.md",
)
WITHDRAWN = (
    "set-model to assign",
    "Reassign persistently",
    "Change model if needed",
    "respawn on the new model",
    "respawns on the vision model",
    "vision fallback",
)


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as handle:
        return handle.read()


class TestModelAssignmentWording(unittest.TestCase):
    def test_nothing_tells_an_agent_to_change_a_model_on_its_own(self):
        for rel in READ_BY_AGENTS:
            text = _read(rel)
            for phrase in WITHDRAWN:
                self.assertNotIn(phrase, text, f"{rel}: {phrase!r}")

    def test_each_place_says_whose_choice_the_model_is(self):
        for rel in READ_BY_AGENTS:
            self.assertIn("Primary User's choice", _read(rel), rel)

    def test_the_update_note_withdraws_the_old_instruction(self):
        note = _read("config/update_notes/3.14.1.md")
        self.assertIn("That is withdrawn", note)
        self.assertIn("never change it back", note)

    def test_coa_is_told_to_look_for_a_rule_of_the_primary_users_first(self):
        # COA may change a model under a standing rule the Primary User gave.
        for rel in ("config/coa_poise.md", "skills/agent_model_management.md",
                    "harness/agent_harness.py", "config/update_notes/3.14.1.md"):
            self.assertIn("standing rule", _read(rel), rel)


if __name__ == "__main__":
    unittest.main()
