"""An agent writes in its own language; VersaVoice AI translates (COMMS-LANG-01).

PU 2026-12-13: an agent does not have to be multilingual. It writes in its own
language (English unless set) and uses the translated text or translated voice
mode for a person of another language. The Primary User's word comes first, and
the send command changes nothing the agent chose.

Run from core-infra::

    python -m unittest harness.tests.test_message_language

`agictl/message_language.py` reads no file. What the agents are told, and that
`message send` leaves the mode alone, are read from source text, so these run without click or langchain installed.
"""

from __future__ import annotations

import glob
import os
import sys
import unittest

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(CORE_INFRA, "agictl"))

import message_language as ml  # noqa: E402

SKILLS = os.path.join(CORE_INFRA, "skills")
CLI = os.path.join(CORE_INFRA, "agictl", "cli.py")


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def _send_command_source() -> str:
    text = _read(CLI)
    start = text.index('@message.command("send")')
    return text[start:text.index("@message.command(", start + 1)]


class IsThisPersonsLanguageTheAgentsOwn(unittest.TestCase):
    def test_another_language_differs(self) -> None:
        self.assertTrue(ml.languages_differ("en", "af"))
        self.assertTrue(ml.languages_differ("es", "en"))

    def test_a_dialect_of_the_same_language_does_not(self) -> None:
        self.assertFalse(ml.languages_differ("en", "en-GB"))
        self.assertFalse(ml.languages_differ("EN", " en_us "))
        self.assertFalse(ml.languages_differ("pt-BR", "pt"))

    def test_a_dialect_of_another_language_differs(self) -> None:
        self.assertTrue(ml.languages_differ("en-US", "pt_br"))

    def test_a_language_not_known_never_differs(self) -> None:
        for other in ("", None, "   "):
            self.assertFalse(ml.languages_differ("en", other))
            self.assertFalse(ml.languages_differ(other, "af"))


class MessageSendSendsWhatTheAgentChose(unittest.TestCase):
    """An agent at the send command is a person at a keyboard (PU 2026-12-13)."""

    def setUp(self) -> None:
        self.source = _send_command_source()

    def test_the_command_does_not_ask_about_language(self) -> None:
        self.assertNotIn("message_language", self.source)
        self.assertNotIn("recipient_language", self.source)
        self.assertNotIn("asked_mode", self.source)

    def test_the_mode_given_is_the_mode_sent(self) -> None:
        self.assertIn("send_message(token, sub_account_id, contact_uid, text, mode,", self.source)
        self.assertEqual(self.source.count("mode ="), 0)

    def test_the_module_has_no_way_to_change_a_mode(self) -> None:
        for name in ("outgoing_mode", "changed_note", "TRANSLATED_MODE"):
            self.assertFalse(hasattr(ml, name), name)


class WhatTheAgentsAreTold(unittest.TestCase):
    def test_the_profile_block_speaks_of_the_agents_own_language(self) -> None:
        text = _read(CLI)
        self.assertNotIn("Communicate in {lang}. Translate if needed", text)
        self.assertNotIn("in English only", text)
        self.assertIn("message_language.languages_differ(own_language, lang)", text)
        self.assertIn("Write to them in your own language", text)
        self.assertIn("Primary User told you to.", text)

    def test_the_agents_own_language_is_the_one_set_at_setup(self) -> None:
        text = _read(CLI)
        self.assertIn('own_language = str((config.get("identity") or {}).get("language") or "en")', text)

    def test_the_rules_every_agent_carries(self) -> None:
        basic = _read(os.path.join(SKILLS, "communication_basic.md"))
        self.assertIn("**Your own language.** You write every message in your own language", basic)
        self.assertIn("**Your Primary User's word comes first:**", basic)
        self.assertIn("`agictl message send` sends exactly the mode you chose.", basic)
        self.assertIn("A failed `translate` has no fallback", basic)

    def test_no_shipped_text_says_english_only(self) -> None:
        paths = glob.glob(os.path.join(SKILLS, "*.md"))
        paths += glob.glob(os.path.join(CORE_INFRA, "config", "**", "*.md"), recursive=True)
        paths.append(os.path.join(CORE_INFRA, "lifeline.sh"))
        for path in paths:
            if os.sep + "update_notes" + os.sep in path:
                continue
            text = _read(path)
            self.assertNotIn("English only", text, path)
            self.assertNotIn("Write every message in English", text, path)
            self.assertNotIn("goes out as `translate`", text, path)

    def test_no_skill_sends_an_untranslated_fallback_after_translate(self) -> None:
        for path in glob.glob(os.path.join(SKILLS, "*.md")):
            text = _read(path)
            self.assertNotIn("If `speak`/`translate` fails, try once in `typed`", text, path)
            self.assertNotIn("`speak_translated`, or `translate` message **fails**", text, path)

    def test_no_shipped_text_tells_an_agent_to_match_the_persons_language(self) -> None:
        paths = glob.glob(os.path.join(SKILLS, "*.md"))
        paths += glob.glob(os.path.join(CORE_INFRA, "config", "**", "*.md"), recursive=True)
        paths.append(os.path.join(CORE_INFRA, "lifeline.sh"))
        for path in paths:
            text = _read(path)
            self.assertNotIn("Consider the recipient's language", text, path)
            self.assertNotIn("differs from your own", text, path)


if __name__ == "__main__":
    unittest.main()
