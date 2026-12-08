"""The KNOWLEDGE COLLECTIONS block of an agent's prompt (state_knowledge_search.md §1.7).

Pure: text in, text out. The harness asks `agictl knowledge list` and passes
the answer here. Each collection's one-line description is what tells the
agent when the collection is worth searching, so nothing has to be remembered
in a memory note.
"""

from __future__ import annotations

import json

MAX_SHOWN = 30


def collections_from(answer: str) -> list[dict]:
    """The collections in an `agictl knowledge list` answer; [] when it is not one."""
    try:
        data = json.loads(answer or "")
    except ValueError:
        return []
    if not isinstance(data, dict) or not data.get("success"):
        return []
    rows = data.get("collections")
    return [r for r in rows if isinstance(r, dict) and r.get("name")] if isinstance(rows, list) else []


def block(collections: list[dict]) -> str:
    """The prompt block, or "" when there is no collection (then nothing is added)."""
    if not collections:
        return ""
    lines = ["", "", "## KNOWLEDGE COLLECTIONS",
             "Documents you can search with the tool `agictl_knowledge`. "
             "Before you answer a question one of these covers, search it: "
             "`knowledge search \"<question>\" --collection <name>`, then read the whole page "
             "(`knowledge page <name> <document> <page>`) before you answer. "
             "Say which document and page an answer comes from. "
             "If the search finds nothing, try the words the document itself would use.", ""]
    for item in collections[:MAX_SHOWN]:
        documents = int(item.get("documents") or 0)
        unit = "document" if documents == 1 else "documents"
        lines.append(f"- **{item['name']}** — {item.get('about', '')} "
                     f"({documents} {unit}, {int(item.get('passages') or 0)} pages or sections)")
    if len(collections) > MAX_SHOWN:
        lines.append(f"- … and {len(collections) - MAX_SHOWN} more: `knowledge list`")
    return "\n".join(lines) + "\n"
