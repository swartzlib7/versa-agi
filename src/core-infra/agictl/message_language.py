"""An agent writes in its own language; VersaVoice AI translates (COMMS-LANG-01).

Primary User, 2026-12-13. The aim is that an agent does not have to be
multilingual: nobody knows how well the model chosen for an agent writes a given
language, and the VersaVoice AI app has the strong translation pipeline. So an
agent writes in its own language (`[agent] language`, English unless someone set
another) and, for a person of another language, sends with a translated mode
(`translate` for text, `speak_translated` for voice).

Two things stand above that rule:

- The Primary User's word. Told to write to someone in a given language, the
  agent does, in plain text.
- The send command changes nothing. An agent at `agictl message send` is a
  person at a keyboard: what it chose is what is sent. (For one day the command
  turned `typed` into `translate` for a person of another language; the Primary
  User withdrew that the same day.)

So this module only answers the question the `[PROFILE]` block asks: is this
person's language the agent's own? Nothing here reads a file or calls a service.
"""

from __future__ import annotations


def base_language(code: str | None) -> str:
    """`pt-BR`, `pt_br` and ` PT ` are all `pt`; nothing known is ``""``."""
    text = (code or "").strip().lower().replace("_", "-")
    return text.split("-", 1)[0]


def languages_differ(own: str | None, other: str | None) -> bool:
    """True only when both languages are known and are not the same language."""
    mine, theirs = base_language(own), base_language(other)
    return bool(mine) and bool(theirs) and mine != theirs
