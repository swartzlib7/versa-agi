"""The PROJECT SKILL part of an agent's prompt (state_project_skills.md §3.1).

A project skill is the one file of a project that says how it is worked. An
agent is given it when its cycle is on that project: it has a task there that
is in progress or due now, or triage matched the incoming message to it.
Nothing is chosen by a model.

Pure but for the default reader: the registry and a reader in, text and log
lines out. The registry is what `agictl task triage-registry` answers; the
reader asks `agictl project skill <id> --harness`, which checks membership,
reads the lead's copy and cuts it at the limit.
"""

from __future__ import annotations

import json
import subprocess

from harness import agictl_call

MAX_PASTED = 2      # project skills pasted into one prompt
MAX_NAMED = 5       # further projects named with the command that prints theirs
MAX_READS = 4       # reader calls in one cycle


def default_read(project_id: int) -> str:
    """What `agictl project skill <id> --harness` prints; "" when it cannot be run."""
    try:
        done = agictl_call.run(["project", "skill", str(project_id), "--harness"], timeout=20)
        return done.stdout or ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _project_id(value) -> int | None:
    try:
        number = int(str(value).strip().lstrip("#"))
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def choose(registry: dict | None, triage_project_id=None) -> list[dict]:
    """The projects this cycle is on, most pressing first: id, name, reason.

    Projects with a task in progress or due now come first, in the registry's
    order of urgency; then the project triage matched, when it is another one.
    A project that keeps no documents (General) is never chosen.
    """
    projects = [p for p in (registry or {}).get("projects") or [] if isinstance(p, dict)]
    by_id = {p.get("id"): p for p in projects}
    chosen: list[dict] = []

    def with_task(project: dict) -> bool:
        return isinstance(project.get("task_now"), dict) and project.get("documents") is not False

    for project in sorted((p for p in projects if with_task(p)),
                          key=lambda p: int(p["task_now"].get("rank") or 0)):
        task = project["task_now"]
        state = "in progress" if task.get("status") == "in_progress" else "due"
        chosen.append({"id": project.get("id"), "name": project.get("name") or "",
                       "reason": f"task #{task.get('id')} is {state}"})

    matched = by_id.get(_project_id(triage_project_id))
    if matched and matched.get("documents") is not False and all(c["id"] != matched.get("id") for c in chosen):
        chosen.append({"id": matched.get("id"), "name": matched.get("name") or "",
                       "reason": "triage matched this message to the project"})
    return chosen


def answer_of(raw: str) -> dict:
    """The reader's JSON answer; {"success": False, "error": ...} when it is not one."""
    try:
        data = json.loads(raw or "")
    except ValueError:
        data = None
    if not isinstance(data, dict):
        return {"success": False, "error": "no answer from agictl"}
    return data


def pasted(project: dict, answer: dict) -> str:
    """One project skill as it stands in the prompt."""
    return (
        f"\n\n## ── PROJECT SKILL: {project['name']} (#{project['id']}) ──\n"
        f"Why: {project['reason']}\n"
        f"File: {answer.get('file', '')} (the lead's copy; the lead is {answer.get('lead', '')})\n\n"
        f"{str(answer.get('text') or '').rstrip()}\n"
    )


def named(projects: list[dict]) -> str:
    """The projects whose project skill is not pasted, each with the command that prints it."""
    if not projects:
        return ""
    lines = [
        "", "", "## ── PROJECT SKILLS NOT PASTED ──",
        f"At most {MAX_PASTED} project skills are pasted in a cycle. Before you work on one of these "
        "projects, read its project skill with the tool `agictl_project`:",
    ]
    for project in projects[:MAX_NAMED]:
        lines.append(f"- {project['name']} (#{project['id']}), {project['reason']}: "
                     f"`project skill {project['id']}`")
    return "\n".join(lines) + "\n"


def build(registry: dict | None, triage_project_id=None, read=default_read) -> tuple[str, list[str]]:
    """(text to add to the prompt, lines for the cycle log).

    The text is "" when the cycle is on no project. There is always at least
    one log line, so a cycle log shows what was given and why, or that nothing was.
    """
    if registry is None:
        return "", ["registry not read; none given"]
    chosen = choose(registry, triage_project_id)
    if not chosen:
        return "", ["none: no task in progress or due on a project, and no triage match"]

    text, log = "", []
    given, reads, left_over = 0, 0, []
    for project in chosen:
        label = f"\"{project['name']}\" (#{project['id']}), {project['reason']}"
        if given >= MAX_PASTED or reads >= MAX_READS:
            left_over.append(project)
            continue
        reads += 1
        answer = answer_of(read(project["id"]))
        if not answer.get("success") or not str(answer.get("text") or "").strip():
            log.append(f"not given {label}: {answer.get('error') or 'the file is empty'}")
            continue
        text += pasted(project, answer)
        given += 1
        log.append(f"given {label}, {len(str(answer.get('text') or '')):,} chars"
                   + (", cut" if answer.get("cut") else ""))
    for project in left_over[:MAX_NAMED]:
        log.append(f"named only \"{project['name']}\" (#{project['id']}), {project['reason']} "
                   f"(limit of {MAX_PASTED})")
    return text + named(left_over), log
