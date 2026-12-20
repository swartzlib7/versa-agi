"""A secret is not written into the product's own record of a tool call
(state_security.md §1.7).

The last tool call is put into words for the check-in line, the notice of a
repeated call and the handoff the harness writes. For the commands whose
argument is itself a secret, that argument is replaced here by `[hidden]`.

Pure. Text inside a script or a browser step is not looked into: nothing can
tell which part of it is a secret.
"""

from __future__ import annotations

import shlex

HIDDEN = "[hidden]"

# Commands whose option takes a secret: (the words the command starts with, the option).
_OPTION_RULES = (
    (("project", "update"), "--access-token"),
    (("organization", "credential", "add"), "--configuration"),
    (("organization", "credential", "update"), "--configuration"),
    # Commands of Lifeline and setup, which hand the token another way. Named
    # here so that it is hidden whoever writes it out.
    (("identity", "provision"), "--token"),
    (("message", "sync-inbox"), "--token"),
    (("system", "activity"), "--token"),
    (("system", "activity-backfill"), "--token"),
)
# Commands whose plain argument is a secret: (the words, its place among the plain
# arguments that follow them, the options of the command that take a value).
_ARGUMENT_RULES = (
    (("search", "set-key"), 1, ()),
    (("system", "set-key"), 1, ("--email", "--agent")),
)
# A word in the secret's place that is part of the command and no secret.
_COMMAND_WORDS = ("off",)


def _starts_with(arguments: list, words: tuple) -> bool:
    return tuple(arguments[:len(words)]) == words


def _mask_option(arguments: list, start: int, option: str) -> list:
    out = list(arguments)
    for index in range(start, len(out)):
        if out[index] == option and index + 1 < len(out):
            out[index + 1] = HIDDEN
        elif out[index].startswith(option + "="):
            out[index] = option + "=" + HIDDEN
    return out


def _mask_argument(arguments: list, start: int, place: int, with_value: tuple) -> list:
    out = list(arguments)
    seen = 0
    index = start
    while index < len(out):
        item = out[index]
        if item in with_value:
            index += 2          # the option and its value
            continue
        if item.startswith("-") and len(item) > 1:
            index += 1
            continue
        if seen == place:
            if item.strip().lower() not in _COMMAND_WORDS:
                out[index] = HIDDEN
            return out
        seen += 1
        index += 1
    return out


def arguments(given: list) -> list:
    """The arguments as they may be written down."""
    given = list(given)
    for words, option in _OPTION_RULES:
        if _starts_with(given, words):
            return _mask_option(given, len(words), option)
    for words, place, with_value in _ARGUMENT_RULES:
        if _starts_with(given, words):
            return _mask_argument(given, len(words), place, with_value)
    return given


def command_text(text: str) -> str:
    """A command as the agent wrote it, as it may be written down. Text that is
    no such command, or cannot be split into arguments, comes back as it is."""
    try:
        given = shlex.split(text)
    except ValueError:
        return text
    masked = arguments(given)
    return text if masked == given else shlex.join(masked)
