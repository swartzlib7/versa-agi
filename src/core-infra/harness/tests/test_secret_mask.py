"""A key or password is not written into the harness's own words for a tool
call (state_security.md §1.7.4).

The last tool call is put into words for the check-in line, the notice of a
repeated call and the handoff the harness writes. For the commands whose
argument is itself a secret, `[hidden]` stands in its place.

Run:  python -m unittest harness.tests.test_secret_mask   (from core-infra)
"""

from __future__ import annotations

import os
import shlex
import sys
import unittest

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)
sys.path.insert(0, os.path.join(CORE_INFRA, "agictl"))

from harness import secret_mask  # noqa: E402
from harness.repeat_guard import call_label  # noqa: E402

try:  # click and rich are not installed on every interpreter the suite runs on
    import click
    import agictl.cli as agictl_cli
except Exception:  # noqa: BLE001
    click = agictl_cli = None

# Invented values.
SECRET = "Jo-Invented-Secret-9!"
SETTINGS = '{"host": "mail.example.com", "user": "jo@example.com", "password": "' + SECRET + '"}'

WITH_A_SECRET = [
    f"search set-key brave {SECRET}",
    f"search set-key exa '{SECRET}'",
    f"system set-key openrouter {SECRET}",
    f"system set-key business_admin {shlex.quote(SECRET)} --email jo@example.com",
    f"system set-key business_admin --email jo@example.com {SECRET}",
    f"system set-key business_admin --agent jo --email jo@example.com {SECRET}",
    f"project update 7 --access-token {SECRET}",
    f"project update 7 --name Shop --access-token={SECRET} --status active",
    f"organization credential add --name Mailbox --type email --configuration {shlex.quote(SETTINGS)}",
    f"organization credential update 3 --configuration {shlex.quote(SETTINGS)}",
    f"organization credential update 3 --configuration={shlex.quote(SETTINGS)}",
    f"identity provision agi-jo --token {SECRET}",
    f"system activity start --sub-account s-1 --token {SECRET} --cycle-id jo-4711",
]
WITHOUT_ONE = [
    "search set-key brave off",
    "system set-key business_admin off",
    "system set-key business_admin OFF --agent jo",
    "search set-key brave --stdin",
    "system set-key business_admin --email jo@example.com --stdin",
    "project update 7 --name Shop",
    "project update 7 --access-token-stdin",
    "organization credential add --name Mailbox --type email --configuration-stdin",
    "organization credential list",
    'task add "Renew the key" --project 7',
    'message send jo "the access token is due"',
    "system whoami",
    "",
]


class TestTheFourCommands(unittest.TestCase):
    def test_the_secret_is_not_in_the_words(self):
        for command in WITH_A_SECRET:
            with self.subTest(command):
                shown = secret_mask.command_text(command)
                self.assertNotIn(SECRET, shown)
                self.assertIn(secret_mask.HIDDEN, shown)
                # Everything else stays where it was.
                given, masked = shlex.split(command), shlex.split(shown)
                self.assertEqual(len(given), len(masked))
                changed = [index for index in range(len(given)) if given[index] != masked[index]]
                self.assertEqual(len(changed), 1)

    def test_the_rest_of_the_command_can_still_be_read(self):
        shown = secret_mask.command_text(f"system set-key business_admin {SECRET} --email jo@example.com")
        self.assertEqual(shown, "system set-key business_admin '[hidden]' --email jo@example.com")
        shown = secret_mask.command_text(f"project update 7 --access-token={SECRET}")
        self.assertEqual(shown, "project update 7 '--access-token=[hidden]'")

    def test_a_command_without_a_secret_comes_back_as_it_was_written(self):
        for command in WITHOUT_ONE:
            with self.subTest(command):
                self.assertEqual(secret_mask.command_text(command), command)

    def test_text_that_cannot_be_split_comes_back_as_it_is(self):
        for text in ('system set-key exa "no closing quote', "it's one quote"):
            self.assertEqual(secret_mask.command_text(text), text)

    def test_the_arguments_given_are_not_changed(self):
        given = ["search", "set-key", "brave", SECRET]
        self.assertEqual(secret_mask.arguments(given), ["search", "set-key", "brave", secret_mask.HIDDEN])
        self.assertEqual(given[3], SECRET)


class TestTheWordsOfAToolCall(unittest.TestCase):
    """What the check-in line, the notice of a repeated call and the handoff show."""

    def test_the_label_of_a_call_has_no_secret(self):
        for command in WITH_A_SECRET:
            with self.subTest(command):
                label = call_label("agictl_" + command.split()[0], {"command": command})
                self.assertNotIn(SECRET, label)
                self.assertIn(secret_mask.HIDDEN, label)

    def test_another_call_is_labelled_as_before(self):
        self.assertEqual(call_label("agictl_task", {"command": "list --status in_progress"}),
                         "agictl_task list --status in_progress")
        self.assertEqual(call_label("agictl_system", {"command": "system set-key business_admin off"}),
                         "agictl_system system set-key business_admin off")

    def test_the_mask_is_put_on_before_the_label_is_cut(self):
        # A long secret must not show its first part where the label ends.
        long_secret = SECRET * 40
        label = call_label("agictl_search", {"command": f"search set-key brave {long_secret}"})
        self.assertNotIn(SECRET[:8], label)


@unittest.skipIf(agictl_cli is None, "click and rich are not in this Python")
class TestTheRulesFitTheRealCommands(unittest.TestCase):
    def command_of(self, words):
        found = agictl_cli.cli
        for word in words:
            self.assertIsInstance(found, click.Group, words)
            found = found.commands.get(word)
            self.assertIsNotNone(found, f"`agictl {' '.join(words)}` is no command")
        return found

    def test_every_option_rule_names_an_option_of_its_command(self):
        self.assertTrue(secret_mask._OPTION_RULES)
        for words, option in secret_mask._OPTION_RULES:
            params = [param for param in self.command_of(words).params if isinstance(param, click.Option)]
            options = [opt for param in params for opt in param.opts]
            self.assertIn(option, options, words)
            # A caller that has only a command line has another way beside it:
            # a standard-input form, or a name in the environment.
            from_environment = any(param.envvar for param in params if option in param.opts)
            self.assertTrue(option + "-stdin" in options or from_environment, words)

    def test_every_argument_rule_counts_the_commands_own_arguments(self):
        self.assertTrue(secret_mask._ARGUMENT_RULES)
        for words, place, with_value in secret_mask._ARGUMENT_RULES:
            command = self.command_of(words)
            plain = [param for param in command.params if isinstance(param, click.Argument)]
            self.assertGreater(len(plain), place, words)
            # An option that takes a value must be known, or its value is counted as an argument.
            taking = sorted(opt for param in command.params
                            if isinstance(param, click.Option) and not param.is_flag for opt in param.opts)
            self.assertEqual(taking, sorted(with_value), words)
            self.assertIn("--stdin", [opt for param in command.params
                                      if isinstance(param, click.Option) for opt in param.opts], words)

    def test_no_other_command_takes_a_secret_as_an_option(self):
        # A new command with such an option needs a rule here and a standard-input form.
        named = {(words, option) for words, option in secret_mask._OPTION_RULES}
        # Options with such a name whose value is a name and no secret.
        named |= {
            (("identity", "provision"), "--agent-key"),      # the agent's name at VersaVoice
            (("model", "feedback", "add"), "--key"),         # a model's name in the catalog
            (("model", "feedback", "list"), "--key"),
        }
        found = set()

        def walk(command, words):
            if isinstance(command, click.Group):
                for name, child in command.commands.items():
                    walk(child, words + (name,))
                return
            for param in command.params:
                if isinstance(param, click.Option) and not param.is_flag:
                    for opt in param.opts:
                        if opt.endswith(("-token", "-password", "-secret", "-key", "--configuration")):
                            found.add((words, opt))
        walk(agictl_cli.cli, ())
        self.assertEqual(found - named, set(),
                         "an option that takes a secret: add a rule to harness/secret_mask.py "
                         "(or, for a value that is no secret, name it above)")


if __name__ == "__main__":
    unittest.main()
