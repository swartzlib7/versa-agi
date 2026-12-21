"""The questions an update asks, and what Enter answers (state_install_update.md §1: the skills question, U5).

Both update questions answer yes when Enter is pressed: syncing the skills
(3.17.2) and resuming Lifeline (3.18.1). The tests read setup.sh as text.
"""

from __future__ import annotations

import pathlib
import re
import unittest

SRC = pathlib.Path(__file__).resolve().parents[3]


def _setup() -> str:
    return (SRC / "setup.sh").read_text(encoding="utf-8")


class TestUpdateQuestions(unittest.TestCase):
    def _default(self, question: str) -> str:
        found = re.findall(r'confirm_accent "' + re.escape(question) + r'"\s*(\w*)\s*;', _setup())
        self.assertEqual(len(found), 1, f"{question!r} should be asked once")
        return found[0]

    def test_resume_cron_is_yes_on_enter(self):
        self.assertEqual(self._default("Resume CRON (lifeline scheduler)?"), "y")

    def test_sync_skills_is_yes_on_enter(self):
        self.assertEqual(self._default("Do you want to sync updated skills to active agents?"), "y")

    def test_confirm_accent_takes_enter_as_the_default(self):
        ui_lib = (SRC / "core-infra" / "ui_lib.sh").read_text(encoding="utf-8")
        body = ui_lib.split("confirm_accent() {", 1)[1].split("\n}\n", 1)[0]
        self.assertIn('[ "${default}" = "y" ] && hint="[Y/n]"', body)
        self.assertIn('[[ ! ${REPLY} =~ ^[Nn]([Oo])?$ ]]', body)


if __name__ == "__main__":
    unittest.main()
