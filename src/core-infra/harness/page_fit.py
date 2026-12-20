"""Make a page reply fit the agent's tool output limit (state_web_access.md §1.6).

`search read`, `browser goto`, `browser run` and `knowledge page` answer with one
JSON object: the page text in `content`, then the fields that say how to read on
(`truncated`, `next_offset`) and what else was made (`links`, `screenshot`, the
picture paths). A tool result is cut at the agent's limit, and the text comes first,
so a plain cut removed exactly those fields.

`fit` shortens `content` instead, so that the whole reply arrives: `truncated` is set
and `next_offset` names the first character that was left out. The agent reads on
with `--offset <next_offset>`, as if it had asked for fewer characters.

Pure: no clock, no file, no process.
"""

from __future__ import annotations

import json

# Text kept when a list of links alone would fill the reply.
MIN_CONTENT_CHARS = 1000


def _size(reply: dict) -> int:
    return len(json.dumps(reply))


def _is_page(reply) -> bool:
    return (isinstance(reply, dict)
            and isinstance(reply.get("content"), str)
            and isinstance(reply.get("offset"), int)
            and not isinstance(reply.get("offset"), bool))


def _with_text(reply: dict, kept: int) -> dict:
    """`reply` with the first `kept` characters of its text and the fields to read on."""
    text = reply["content"]
    if kept >= len(text):
        return reply
    shorter = dict(reply)
    shorter["content"] = text[:kept]
    shorter["truncated"] = True
    shorter["next_offset"] = reply["offset"] + kept
    return shorter


def _most_text_that_fits(reply: dict, cap: int) -> int:
    """How many characters of the text fit in `cap`; -1 when the reply does not fit without any."""
    if _size(_with_text(reply, 0)) > cap:
        return -1
    low, high = 0, len(reply["content"])
    while low < high:
        middle = (low + high + 1) // 2
        if _size(_with_text(reply, middle)) <= cap:
            low = middle
        else:
            high = middle - 1
    return low


def fit(output: str, cap: int) -> str | None:
    """The reply shortened to at most `cap` characters, or None when this is not the job.

    None when `output` already fits, is not a page reply, or cannot be made to fit
    by shortening its text and its list of links. The caller then cuts as before.
    """
    if cap <= 0 or len(output) <= cap:
        return None
    try:
        reply = json.loads(output)
    except ValueError:
        return None
    if not _is_page(reply):
        return None

    links = reply.get("links")
    if isinstance(links, list) and links:
        # Room for the text first; the list of links gives way from its end.
        room = min(MIN_CONTENT_CHARS, cap // 4, len(reply["content"]))

        def fits(shown: int) -> bool:
            return _most_text_that_fits({**reply, "links": links[:shown]}, cap) >= room

        if not fits(len(links)):
            low, high = 0, len(links) - 1
            while low < high:
                middle = (low + high + 1) // 2
                if fits(middle):
                    low = middle
                else:
                    high = middle - 1
            reply = {**reply, "links": links[:low], "links_total": len(links)}

    kept = _most_text_that_fits(reply, cap)
    if kept < 0:
        return None
    return json.dumps(_with_text(reply, kept))
