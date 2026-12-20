"""
Versa AGi — Task Triage (pre-graph)

Purpose: analyse new inbound messages and VV project/task tags against the
project/task registry and loadable skills; advise ack/ack-loop posture and
inbound-media presence; attach a certainty to each finding.

Does not re-assess Games, awareness, or other poise-already-given data.
Low-altitude protocol (CLI, mark-processed) lives in poise/skills.
"""

import db_connect

import os
import json
from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class TriageResult:
    """Output of the triage node — consumed by the agent node or clarify_exit node."""
    classification: str = "informational"  # work_request, follow_up, informational, clarification_needed
    confidence: float = 0.5
    project_id: Optional[int] = None
    thread_id: str = ""
    task_actions: list = field(default_factory=list)
    skills_to_inject: list = field(default_factory=list)
    strategy_notes: str = ""
    parallel_work_viable: bool = False
    signal_results: dict = field(default_factory=dict)
    has_attachments: bool = False
    attachment_paths: list = field(default_factory=list)
    required_work_modality: Optional[str] = None
    recommended_model: Optional[str] = None
    correlations: list = field(default_factory=list)
    ack_advice: dict = field(default_factory=dict)
    media_certainty: Optional[float] = None
    # Provenance: which triage inputs were non-empty this cycle
    inputs_used: list = field(default_factory=list)


# ═══════════════════════════════════════════════════════
# Triage Prompt — Injected as a structured analysis request
# ═══════════════════════════════════════════════════════

TRIAGE_PROMPT = """You are a spawn triage system. Analyse **new inbound only**, then output JSON.

The execution agent already has poise, Games, awareness, and the full conversation on its system prompt. Do **not** re-assess those. Do **not** invent work from old history. Do **not** teach CLI / mark-processed / snooze protocol.

## NEW INBOUND (unread messages + VV App tags + media flags — this is what you analyse):
{inbox_context}

## PROJECT / TASK REGISTRY (ID, name, description — match tags and inbound text against these):
{registry_context}

## SKILLS AVAILABLE TO LOAD (already on the agent's system prompt; recommend from this list only):
{skills_catalog}

## WAKE (clock / reason only — not the analysis object):
{wake_prompt}

## What to produce
1. **Correlations** — each new message and each VV `agiProjects` / `agiTasks` tag vs the registry. Include project_id and/or task_id when matched. **certainty** 0–1 on every row.
2. **Ack advice** — natural acknowledgement vs detected ack-loop (peer-agent terminal ack / standing-by with no new question). Human social check-ins and intros prefer a brief warm ack; a human's plain ok/thanks/got-it with no question and no new work gets silence. Advisory wording only ("consider", "likely"). **certainty** 0–1.
3. **Recommended skills** — filenames from the loadable list the agent should load this cycle (not skills already in the system prompt). **certainty** 0–1 each.
4. **Media** — `has_attachments` from inbound flags only. Do not tell the agent to view. **media_certainty** 0–1.
5. **Classification** of the **new inbound** (or of the wake if inbound is empty):
   - work_request: new work in the inbound
   - follow_up: continuation with new substance
   - informational: ack / FYI / standing-by / social — may still need a light human ack
   - clarification_needed: cannot proceed without more information
6. Signals (only from inbound + registry — do not score memory or Games):
   - direction_clarity, purpose_clarity (true = clear)
   - contradiction_check (true = contradiction found)
   - task_correlation, project_correlation (true = matched a registry row)
   - pending_question (true = inbound asks something that should be answered)
   - parallel_work_viable, risk_assessment (true = high risk)

If NEW INBOUND is empty or "(none)", say so. Do **not** claim "no new human substance" when inbound messages from a human are present.

## OUTPUT RULES
- strategy_notes: short advisory (correlations, ack posture, why these skills). No CLI, no agictl, no mark-processed, no Games posture essays, no "continue task X" unless the **inbound** assigned that work.
- task_actions: outcome labels only.
- Never instruct viewing attachments.

Output ONLY valid JSON:
```json
{{
  "classification": "work_request|follow_up|informational|clarification_needed",
  "confidence": 0.0,
  "project_id": null,
  "task_actions": [],
  "skills_recommended": [{{"name": "example.md", "certainty": 0.0}}],
  "skills_to_inject": [],
  "strategy_notes": "Short advisory",
  "parallel_work_viable": true,
  "has_attachments": false,
  "media_certainty": 1.0,
  "correlations": [{{"project_id": null, "task_id": null, "note": "", "certainty": 0.0}}],
  "ack_advice": {{"posture": "reply|silent|ack-loop", "note": "", "certainty": 0.0}},
  "signal_results": {{
    "direction_clarity": true,
    "purpose_clarity": true,
    "contradiction_check": false,
    "task_correlation": false,
    "project_correlation": false,
    "pending_question": false,
    "parallel_work_viable": true,
    "risk_assessment": false
  }}
}}
```"""


ROUTING_APPENDIX = """
## MODEL ROUTING (optional — only when routing context is provided)
Assigned model: {assigned_model} (work_modality: {assigned_work_modality})
Required input modalities: {required_input_modalities}
Mode: {mode}
{candidates_block}
{feedback_block}
{coa_note}

Classify the cognitive work tier as required_work_modality: fast|balanced|reasoning|code|local
Pool mode only: set recommended_model to a candidate key or null to keep assigned model.
Deprioritize PU 'avoid' feedback; favor 'prefer' when task/modality matches.
Never override COA approval rules.

Add to your JSON output:
  "required_work_modality": "fast|balanced|reasoning|code|local",
  "recommended_model": null or "catalog_key"
"""

COA_ROUTING_NOTE = """
COA (Chief Orchestrator) — classify **this agent's** cognitive work, not work delegated to sub-agents.
Assigning tasks, routing to another agent, or discussing their implementation → balanced or reasoning, not code.
Use code only when COA will directly write, edit, or patch code in this cycle (not when merely mentioning coding work for others).
"""


def _format_routing_appendix(routing: dict, agent_name: str = "coa") -> str:
    if not routing:
        return ""
    candidates = routing.get("candidates") or []
    cand_lines = "\n".join(
        f"  - {c['key']}: work={c.get('work_modality')}, in={c.get('input')}, out={c.get('output')}"
        for c in candidates
    ) or "  (none — preferred-map mode)"
    feedback = routing.get("pu_feedback") or []
    fb_lines = "\n".join(
        f"  - {f['preference']} {f['catalog_key']} "
        f"(modality={f.get('work_modality') or 'any'}, hint={f.get('task_hint') or ''})"
        for f in feedback
    ) or "  (none)"
    coa_note = COA_ROUTING_NOTE if (agent_name or "").lower() == "coa" else ""
    return ROUTING_APPENDIX.format(
        assigned_model=routing.get("assigned_model", ""),
        assigned_work_modality=routing.get("assigned_work_modality", "balanced"),
        required_input_modalities=", ".join(routing.get("required_input_modalities") or ["text"]),
        mode=routing.get("mode", "pool"),
        candidates_block=f"Candidates:\n{cand_lines}",
        feedback_block=f"PU feedback:\n{fb_lines}",
        coa_note=coa_note,
    )


# ═══════════════════════════════════════════════════════
# Skills Catalog — Dynamic loading from DB-generated file
# ═══════════════════════════════════════════════════════

def _fallback_skills_catalog() -> List[str]:
    """Catalog lines read from the agent's own skills folder.

    Used when Lifeline has not written the catalog file yet. Each skill is named
    with its first line, as the catalog file names it, so this list cannot fall
    behind the skills that exist.
    """
    from harness.skill_loader import skills_folder
    folder = skills_folder()
    lines = []
    try:
        names = sorted(n for n in os.listdir(folder) if n.endswith(".md")) if folder else []
    except OSError:
        names = []
    for name in names:
        if name.lower() == "readme.md":
            continue
        described = name[:-3]
        try:
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                first_line = f.readline().strip()
            if first_line.startswith("# ") and first_line[2:].strip():
                described = first_line[2:].strip()
        except OSError:
            pass
        lines.append(f'- "{name}" — {described}')
    return lines


_SKILLS_CATALOG_PATH = "/var/lib/versa-agi/skills_catalog.md"

_NOT_USED_BY_TRIAGE = (
    "full poise, Games, awareness board, conversation history except unread inbox, "
    "workspace files, WBS/collaboration docs, operational memory dumps"
)

# The skills the harness pastes into every system prompt, in every skill mode.
# agent_harness.py reads these two sets (already_loaded_skill_names): one list,
# so the catalog never hides a skill that is not in the prompt.
_ALWAYS_IN_PROMPT = frozenset({
    "cli_reference_agent.md",
    "memory_management.md",
    "communication_basic.md",
})
# Pasted for COA only.
_ALWAYS_IN_PROMPT_COA = frozenset({
    "cli_reference_coa.md",
})
_FEATURE_GATED_SKILLS = {
    "business_admin": (
        "business_admin.md",
        "business_admin_override.md",
        "business_admin_operate.md",
    ),
}

# Signals where True means a problem (others: True = healthy / present).
_ADVERSE_WHEN_TRUE = frozenset({
    "contradiction_check",
    "memory_conflict",
    "risk_assessment",
    "pending_question",
})


def adverse_signals(signals: Optional[dict]) -> List[str]:
    """Return signal names that indicate a problem for this cycle.

    - Most signals: False is adverse (e.g. direction_clarity missing).
    - ``_ADVERSE_WHEN_TRUE``: True is adverse (e.g. pending_question present).
    """
    if not signals:
        return []
    out: List[str] = []
    for key, value in signals.items():
        if key in _ADVERSE_WHEN_TRUE:
            if value:
                out.append(key)
        elif not value:
            out.append(key)
    return out


def _feature_enabled(slug: str) -> bool:
    """[features] <slug>: on only when the setting says so.

    A missing key, or settings this process cannot read, is off. That is how
    the feature line of the prompt reads the same switch, so an agent is not
    offered the skills of a feature its prompt calls off.
    """
    return (_setting("features", slug) or "").strip().lower() in ("1", "true", "on", "yes")


def already_loaded_skill_names(agent_name: str = "coa") -> set:
    """Filenames already in this spawn's system prompt (do not re-offer)."""
    names = set(_ALWAYS_IN_PROMPT)
    if agent_name == "coa":
        names |= _ALWAYS_IN_PROMPT_COA
    return names


# Versa Desktop is not released (PU 2026-11-20). Its skill is offered only on a
# machine where the desktop is installed, or running (state_computer_use.md §1.0).
VERSA_DESKTOP_DIRS = ("/opt/heterosphere", "/tmp/heterosphere")
_VERSA_DESKTOP_SKILLS = ("computer_use.md",)


def versa_desktop_installed() -> bool:
    """True when this machine has Versa Desktop (HeteroSphere) installed or running."""
    forced = (os.environ.get("VERSA_DESKTOP_INSTALLED") or "").strip().lower()
    if forced in ("0", "false", "no"):
        return False
    if forced in ("1", "true", "yes"):
        return True
    return any(os.path.isdir(path) for path in VERSA_DESKTOP_DIRS)


def _setting(section: str, key: str) -> Optional[str]:
    """One value of the settings this process may read, or None when it is not set."""
    ini = os.environ.get("AGICTL_SETUP_INI") or "/etc/versa-agi/setup.ini"
    try:
        in_section = False
        with open(ini, encoding="utf-8") as f:
            for raw in f:
                line = raw.strip()
                if line.startswith("[") and line.endswith("]"):
                    in_section = line[1:-1].strip().lower() == section.lower()
                    continue
                if in_section and "=" in line and not line.startswith(("#", ";")):
                    name, _, val = line.partition("=")
                    if name.strip().lower() == key.lower():
                        return val.strip()
    except (OSError, ValueError):
        return None
    return None


# The knowledge tool is registered only while [knowledge] enabled is true (missing = on).
# Its skill follows the tool.
_KNOWLEDGE_SKILLS = ("knowledge_search.md",)


def knowledge_enabled() -> bool:
    value = _setting("knowledge", "enabled")
    return value is None or value.lower() == "true"


# Pictures and film from a model on this machine: the skill is offered only where a media
# bundle is installed, or where generation runs on the owner's GPU host (topology=client:
# the bundles are recorded there, not here).
LOCAL_MEDIA_STORE = "/opt/versa-agi/media-models"
_LOCAL_MEDIA_SKILLS = ("local_media.md",)


def local_media_installed() -> bool:
    """True when a local media bundle can be used from this machine."""
    forced = (os.environ.get("VERSA_LOCAL_MEDIA_INSTALLED") or "").strip().lower()
    if forced in ("0", "false", "no"):
        return False
    if forced in ("1", "true", "yes"):
        return True
    if (_setting("local_ai", "topology") or "").lower() == "client":
        return True
    models_ini = os.environ.get("VERSA_MODELS_INI") or "/etc/versa-agi/models.ini"
    if os.path.isfile(models_ini):
        try:
            in_section = False
            with open(models_ini, encoding="utf-8") as f:
                for raw in f:
                    line = raw.strip()
                    if line.startswith("[") and line.endswith("]"):
                        in_section = line[1:-1].strip().lower() == "media_bundles"
                        continue
                    if in_section and "=" in line and not line.startswith(("#", ";")):
                        return True
        except (OSError, ValueError):
            return True  # the record cannot be read: offer the skill, do not hide it
    try:
        return any(os.path.isfile(os.path.join(LOCAL_MEDIA_STORE, name, "bundle.json"))
                   for name in os.listdir(LOCAL_MEDIA_STORE))
    except OSError:
        return False


# A mailbox's settings are a credential record in Organization or in Versa - Business Admin.
# The email skill is offered where one of the two is switched on (missing = off, as the
# FEATURE AVAILABILITY block of the prompt reads the same two switches).
_EMAIL_SKILLS = ("email_access.md",)
_EMAIL_STORE_SWITCHES = ("organization_ui", "business_admin")


def email_access_available() -> bool:
    """True when this machine has a place that holds a mailbox's settings."""
    return any((_setting("features", key) or "").lower() in ("1", "true", "yes", "on")
               for key in _EMAIL_STORE_SWITCHES)


# Business records in agictl: the tool is registered only while [features]
# organization_ui is on (missing = off, as the FEATURE AVAILABILITY block of the
# prompt reads it). Its skill follows the tool.
_ORGANIZATION_SKILLS = ("organization.md",)


def organization_enabled() -> bool:
    return (_setting("features", "organization_ui") or "").lower() in ("1", "true", "yes", "on")


# Contact Watch reads a mailbox's settings from an Organization credential
# only. Its skill is offered where those exist.
_CONTACT_WATCH_SKILLS = ("contact_watch.md",)


def _gated_skill_filenames() -> set:
    blocked = set()
    for slug, files in _FEATURE_GATED_SKILLS.items():
        if not _feature_enabled(slug):
            blocked.update(files)
    if not versa_desktop_installed():
        blocked.update(_VERSA_DESKTOP_SKILLS)
    if not knowledge_enabled():
        blocked.update(_KNOWLEDGE_SKILLS)
    if not local_media_installed():
        blocked.update(_LOCAL_MEDIA_SKILLS)
    if not email_access_available():
        blocked.update(_EMAIL_SKILLS)
    if not organization_enabled():
        blocked.update(_ORGANIZATION_SKILLS)
        blocked.update(_CONTACT_WATCH_SKILLS)
    return blocked


def loadable_skills_catalog(agent_name: str = "coa") -> str:
    """Extras the agent can still load: DB rows minus already-loaded / gated / scope."""
    catalog_lines = []
    if os.path.isfile(_SKILLS_CATALOG_PATH):
        try:
            with open(_SKILLS_CATALOG_PATH, "r") as f:
                catalog_lines = [l for l in f.read().strip().splitlines() if l.strip()]
        except Exception:
            pass
    if not catalog_lines:
        catalog_lines = _fallback_skills_catalog()

    exclude_names = already_loaded_skill_names(agent_name) | _gated_skill_filenames()
    # The catalog file is one list for the machine. What this agent is offered goes
    # by its own skills folder: an override where it is active, a skill COA wrote
    # where the agent has the file (harness/skill_offer.py).
    from harness import skill_offer
    from harness.skill_loader import skills_folder
    not_for_this_agent = skill_offer.not_offered(
        skill_offer.registry(os.environ.get("AGICTL_AGENTS_DB", "/var/lib/versa-agi/agents.db")),
        skills_folder(), agent_name)

    filtered = []
    for line in catalog_lines:
        skip = False
        for skill_name in list(exclude_names) + [f"{n}.md" for n in not_for_this_agent]:
            key = skill_name if skill_name.endswith(".md") else f"{skill_name}.md"
            if f'"{key}"' in line or f'"{key[:-3]}"' in line:
                skip = True
                break
            bare = key[:-3] if key.endswith(".md") else key
            if f'"{bare}.md"' in line:
                skip = True
                break
        if not skip:
            filtered.append(line)
    return "\n".join(filtered) if filtered else "(none)"


def load_skills_catalog(agent_name: str = "coa") -> str:
    """Loadable-extras catalog (alias used by tests / triage prompt)."""
    return loadable_skills_catalog(agent_name)


def format_loadable_skills_block(agent_name: str = "coa") -> str:
    """System-prompt block: full loadable extras menu (Lifeline/harness inject)."""
    body = loadable_skills_catalog(agent_name)
    return (
        "\n\n---\n## ── SKILLS AVAILABLE TO LOAD ──\n\n"
        "These skills are **not** already in this prompt. Load one before related work with "
        "the tool **`agictl_load_skill`** (argument: the skill's name). It returns the whole "
        "skill. Do not `cat` a skill: that is cut at your tool output limit.\n\n"
        f"{body}\n"
    )


def _extract_json(text: str) -> dict:
    """Extract JSON from LLM response, handling markdown code fences."""
    # Try raw parse first
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    # Try extracting from code fence
    if "```" in text:
        parts = text.split("```")
        for part in parts:
            cleaned = part.strip()
            if cleaned.startswith("json"):
                cleaned = cleaned[4:].strip()
            try:
                return json.loads(cleaned)
            except json.JSONDecodeError:
                continue
    # Try finding JSON object boundaries
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end != -1 and end > start:
        try:
            return json.loads(text[start:end + 1])
        except json.JSONDecodeError:
            pass
    return {}


def _record_inputs_used(
    wake_prompt: str,
    inbox_context: str,
    registry_context: str,
    routing_context: Optional[dict],
) -> List[str]:
    used = ["wake", "skills-catalog"]
    if inbox_context and inbox_context.strip() and inbox_context.strip() != "(none)":
        used.append("inbox")
    if registry_context and registry_context.strip() and registry_context.strip() != "(none)":
        used.append("registry")
    if routing_context:
        used.append("routing")
    return used


def _agi_tag_ids(raw_payload):
    """Project and task IDs from VV App inbox particle fields (same as agictl)."""
    if not raw_payload:
        return [], []
    try:
        payload = json.loads(raw_payload) if isinstance(raw_payload, str) else raw_payload
    except (json.JSONDecodeError, TypeError):
        return [], []
    if not isinstance(payload, dict):
        return [], []
    project_ids = []
    for t in payload.get("agiProjects") or []:
        if isinstance(t, dict):
            pid = str(t.get("id") or "").strip()
            if pid and pid not in project_ids:
                project_ids.append(pid)
    task_ids = []
    for t in payload.get("agiTasks") or []:
        if isinstance(t, dict):
            tid = str(t.get("id") or "").strip()
            if tid and tid not in task_ids:
                task_ids.append(tid)
            pp = str(t.get("projectId") or "").strip()
            if pp and pp not in project_ids:
                project_ids.append(pp)
    return project_ids, task_ids


def _reply_to_message_id(raw_payload):
    """Inbound reply target (same id as inbox messageId / particle id)."""
    if not raw_payload:
        return ""
    try:
        payload = json.loads(raw_payload) if isinstance(raw_payload, str) else raw_payload
    except (json.JSONDecodeError, TypeError):
        return ""
    if not isinstance(payload, dict):
        return ""
    return str(payload.get("replyToMessageId") or "").strip()


def build_inbox_context(agent_name: str) -> str:
    """Unread inbound bodies + VV tags + media flag. No char cap.

    Read through agictl for this agent. A failed read is empty, not a crash.
    """
    from harness.agent_mailbox import identity_ids, load_received_unread, rows_for_agent

    rows = load_received_unread(agent_name)
    if rows is None:
        return "(none)"
    rows = rows_for_agent(rows, identity_ids(agent_name))
    if not rows:
        return "(none)"

    lines = [f"{len(rows)} unread inbound message(s):", ""]
    for row in rows:
        mid = row.get("message_id")
        created = row.get("created_at")
        from_uid = row.get("from_user_id")
        dname = row.get("display_name")
        body = row.get("original_text") or row.get("text") or ""
        has_att = row.get("has_attachments")
        att_path = row.get("attachment_path")
        raw = row.get("raw_payload")
        who = dname or from_uid or "?"
        lines.append(f"[{created}] FROM {who} ({from_uid}): {body}")
        try:
            project_ids, task_ids = _agi_tag_ids(raw)
        except Exception:
            project_ids, task_ids = [], []
        if project_ids:
            lines.append(f"  TAGGED PROJECT IDS: {', '.join(project_ids)}")
        if task_ids:
            lines.append(f"  TAGGED TASK IDS: {', '.join(task_ids)}")
        media = bool(has_att) or bool((att_path or "").strip() and not str(att_path).startswith("http"))
        if raw:
            try:
                payload = json.loads(raw) if isinstance(raw, str) else raw
                atts = payload.get("attachments") if isinstance(payload, dict) else None
                if isinstance(atts, list) and atts:
                    media = True
            except (json.JSONDecodeError, TypeError):
                pass
        lines.append(f"  media: {'yes' if media else 'no'}")
        lines.append(f"  message_id: {mid}")
        reply_to = _reply_to_message_id(raw)
        if reply_to:
            lines.append(f"  reply_to_message_id: {reply_to}")
        lines.append("")
    return "\n".join(lines).rstrip()


def build_registry_context(agent_name: str) -> str:
    """Projects and tasks: id, name/title, description. COA = all; else assigned.

    Read through agictl for this agent. A failed read is empty, not a crash.
    """
    from harness.agent_mailbox import load_registry

    data = load_registry(agent_name)
    if data is None:
        return "(none)"
    projects = data.get("projects") or []
    tasks = data.get("tasks") or []

    lines = ["PROJECTS (id | name | description):"]
    if projects:
        for row in projects:
            lines.append(f"  #{row.get('id')} | {row.get('name')} | {row.get('description') or ''}")
    else:
        lines.append("  (none)")
    lines.append("")
    lines.append("TASKS (id | title | project_id | status | assignee | description):")
    if tasks:
        for row in tasks:
            lines.append(
                f"  #{row.get('id')} | {row.get('title')} | project={row.get('project_id')} "
                f"| {row.get('status')} | {row.get('assigned_to')} | {row.get('description') or ''}"
            )
    else:
        lines.append("  (none)")
    return "\n".join(lines)


def run_triage(llm, wake_prompt: str, tasks_context: str = "",
               conversation_context: str = "", skills_dir: str = None,
               agent_name: str = "coa", routing_context: dict = None,
               games_context: str = "", inbox_context: str = "",
               registry_context: str = "") -> TriageResult:
    """Analyse new inbound + VV tags against the registry; recommend loadable skills."""
    from langchain_core.messages import HumanMessage as HMsg

    inbox_ctx = (inbox_context or "").strip() or "(none)"
    registry_ctx = (registry_context or "").strip() or "(none)"
    if inbox_ctx == "(none)":
        inbox_ctx = build_inbox_context(agent_name)
    if registry_ctx == "(none)":
        registry_ctx = build_registry_context(agent_name)

    inputs_used = _record_inputs_used(
        wake_prompt, inbox_ctx, registry_ctx, routing_context,
    )

    skills_catalog = loadable_skills_catalog(agent_name=agent_name)
    prompt = TRIAGE_PROMPT.format(
        wake_prompt=wake_prompt or "(none)",
        inbox_context=inbox_ctx,
        registry_context=registry_ctx,
        skills_catalog=skills_catalog,
    )
    if routing_context:
        prompt += _format_routing_appendix(routing_context, agent_name=agent_name)

    try:
        response = llm.invoke([HMsg(content=prompt)])
        raw = response.content if hasattr(response, "content") else str(response)
        # Gemini models may return content as a list of parts — normalize to string
        if isinstance(raw, list):
            raw = " ".join(
                p.get("text", str(p)) if isinstance(p, dict) else str(p)
                for p in raw
            )
        data = _extract_json(raw)
    except Exception as e:
        print(f"TRIAGE: LLM call failed — {e}. Defaulting to pass-through.", flush=True)
        return TriageResult(
            classification="follow_up",
            confidence=0.5,
            strategy_notes=f"Triage failed ({e}). Passing through to agent.",
            inputs_used=inputs_used,
        )

    if not data:
        # Say what came back, so an empty reply, a cut-off reply and plain prose can be told apart.
        _shown = " ".join(str(raw or "").split())[:300]
        print(f"TRIAGE: Could not parse JSON response ({len(str(raw or ''))} chars: {_shown!r}). "
              "Defaulting to pass-through.", flush=True)
        return TriageResult(
            classification="follow_up",
            confidence=0.5,
            strategy_notes="Triage JSON parse failed. Passing through to agent.",
            inputs_used=inputs_used,
        )

    skills = data.get("skills_to_inject") or []
    if isinstance(skills, str):
        skills = [skills]
    elif not isinstance(skills, list):
        skills = []
    skills = [s for s in skills if isinstance(s, str)]
    recommended = data.get("skills_recommended") or []
    for item in recommended if isinstance(recommended, list) else []:
        if isinstance(item, dict) and item.get("name"):
            name = item["name"]
            if name not in skills:
                skills.append(name)
        elif isinstance(item, str) and item not in skills:
            skills.append(item)
    already = already_loaded_skill_names(agent_name) | _gated_skill_filenames()
    skills = [s if s.endswith(".md") else f"{s}.md" for s in skills if s]
    skills = [s for s in skills if s not in already]

    media_c = data.get("media_certainty")
    try:
        media_c = float(media_c) if media_c is not None else None
    except (TypeError, ValueError):
        media_c = None

    try:
        confidence = float(data.get("confidence", 0.5))
    except (TypeError, ValueError):
        confidence = 0.5
    ack_advice = data.get("ack_advice") or {}
    if isinstance(ack_advice, str):
        ack_advice = {"posture": ack_advice}
    elif not isinstance(ack_advice, dict):
        ack_advice = {}

    def _list_or_empty(value):
        return value if isinstance(value, list) else []

    signal_results = data.get("signal_results")
    result = TriageResult(
        classification=data.get("classification", "follow_up"),
        confidence=confidence,
        project_id=data.get("project_id"),
        task_actions=_list_or_empty(data.get("task_actions")),
        skills_to_inject=skills,
        strategy_notes=data.get("strategy_notes", ""),
        parallel_work_viable=data.get("parallel_work_viable", False),
        has_attachments=data.get("has_attachments", False),
        signal_results=signal_results if isinstance(signal_results, dict) else {},
        required_work_modality=data.get("required_work_modality"),
        recommended_model=data.get("recommended_model"),
        correlations=_list_or_empty(data.get("correlations")),
        ack_advice=ack_advice,
        media_certainty=media_c,
        inputs_used=inputs_used,
    )

    print(f"TRIAGE: {result.classification} (confidence={result.confidence:.2f})", flush=True)
    adverse = adverse_signals(result.signal_results)
    if adverse:
        print(f"TRIAGE: Adverse signals: {', '.join(adverse)}", flush=True)
    if result.skills_to_inject:
        print(f"TRIAGE: Skills to inject: {', '.join(result.skills_to_inject)}", flush=True)
    if result.required_work_modality:
        print(f"TRIAGE: Work modality: {result.required_work_modality}", flush=True)
    if result.recommended_model:
        print(f"TRIAGE: Recommended model: {result.recommended_model}", flush=True)

    return result


def enrich_triage_from_inbox(result: TriageResult, agent_name: str) -> TriageResult:
    """Set has_attachments from unprocessed inbox rows (mechanics stay in poise/skills)."""
    if result.has_attachments:
        if "attachment-enrich" not in result.inputs_used:
            result.inputs_used = list(result.inputs_used) + ["attachment-enrich"]
        return result

    from harness.agent_mailbox import identity_ids, load_received_unread, rows_for_agent

    loaded = load_received_unread(agent_name)
    if not loaded:
        return result
    rows = rows_for_agent(loaded, identity_ids(agent_name))

    paths: list[str] = []
    for row in rows:
        has_flag = row.get("has_attachments")
        attach_path = row.get("attachment_path")
        raw_payload = row.get("raw_payload")
        path = (attach_path or "").strip()
        if path and not path.startswith("http"):
            paths.append(path)
        if has_flag and not paths:
            result.has_attachments = True
        if raw_payload:
            try:
                payload = json.loads(raw_payload) if isinstance(raw_payload, str) else raw_payload
                attachments = payload.get("attachments") if isinstance(payload, dict) else None
                if isinstance(attachments, list) and attachments:
                    result.has_attachments = True
            except (json.JSONDecodeError, TypeError):
                pass

    if paths:
        result.has_attachments = True
        result.attachment_paths = paths
    elif result.has_attachments:
        result.attachment_paths = []

    if result.has_attachments and "attachment-enrich" not in result.inputs_used:
        result.inputs_used = list(result.inputs_used) + ["attachment-enrich"]

    return result


def inject_skills(result: TriageResult, skills_dir: str) -> str:
    """Read and concatenate skill file contents for injection into the agent context.

    Args:
        result: The triage result with skills_to_inject list
        skills_dir: Path to the agent's skills directory

    Returns:
        Concatenated skill content as a single string, or empty string
    """
    if not skills_dir or not result.skills_to_inject:
        return ""

    # Map skill filenames to injection reasons based on classification
    skill_reasons = _get_skill_reasons(result)

    injected = []
    for skill_name in result.skills_to_inject:
        skill_path = os.path.join(skills_dir, skill_name)
        if os.path.isfile(skill_path):
            try:
                with open(skill_path, "r") as f:
                    content = f.read()
                reason = skill_reasons.get(skill_name, "Selected by triage for this cycle.")
                injected.append(
                    f"\n---\n## ── SKILL: {skill_name} (triage-selected) ──\n"
                    f"**Why injected:** {reason}\n\n{content}"
                )
                print(f"TRIAGE: Injected skill: {skill_name} ({len(content)} chars)", flush=True)
            except Exception as e:
                print(f"TRIAGE: Failed to read skill {skill_name}: {e}", flush=True)
        else:
            print(f"TRIAGE: Skill not found: {skill_path}", flush=True)

    return "\n".join(injected)


def _get_skill_reasons(result: TriageResult) -> dict:
    """Map skill filenames to short injection reasons (not protocol essays)."""
    reasons = {}

    if "task_scheduling.md" in result.skills_to_inject:
        reasons["task_scheduling.md"] = "Task create/update/progress may be needed; check duplicates first."
    if "git_operations.md" in result.skills_to_inject:
        reasons["git_operations.md"] = "Code/file changes likely; follow git protocols in this skill."
    if "project_management.md" in result.skills_to_inject:
        reasons["project_management.md"] = "Project setup, collaboration, or membership may be needed."
    if "requirements_elicitation.md" in result.skills_to_inject:
        reasons["requirements_elicitation.md"] = "Ambiguous scope — elicit 5W1H before committing."
    if "security_protocol.md" in result.skills_to_inject:
        reasons["security_protocol.md"] = "A question about system internals, or a secret from the owner, may be involved."
    if "connection_lifecycle.md" in result.skills_to_inject:
        reasons["connection_lifecycle.md"] = "Connection management actions may be needed."
    if "self_introduction.md" in result.skills_to_inject:
        reasons["self_introduction.md"] = "First welcome to the Primary User may be due."
    if "message_relay.md" in result.skills_to_inject:
        reasons["message_relay.md"] = "Relay between users/agents may be needed."
    if "solution_architect.md" in result.skills_to_inject:
        reasons["solution_architect.md"] = "Environment/stack setup guidance may be needed."
    if "system_packages.md" in result.skills_to_inject:
        reasons["system_packages.md"] = "System package request/install may be needed."
    if "versa_agi_operations_guide.md" in result.skills_to_inject:
        reasons["versa_agi_operations_guide.md"] = (
            "PU ops/how-Versa-AGi-works guidance; follow this skill, not dumps of design documents."
        )

    for skill in result.skills_to_inject:
        if skill not in reasons:
            reasons[skill] = "Selected by triage for this cycle."

    return reasons


def build_triage_context(result: TriageResult) -> str:
    """Build a provenance-labeled advisory preamble from triage results.

    High-altitude facts + strategic brief only — no static execution-order scripts.
    """
    inputs = result.inputs_used or ["wake", "skills-catalog"]
    inputs_line = " | ".join(inputs)

    lines = [
        "## ── TRIAGE RESULT (advisory) ──",
        "Source: **Triage node** (separate model from this cycle’s execution agent).",
        f"Inputs used: {inputs_line}",
        f"Not used by triage: {_NOT_USED_BY_TRIAGE}.",
        "Treat findings as **advisory** — not orders. "
        "The loadable skill catalog is already on your system prompt; load each recommended skill with the "
        "tool `agictl_load_skill` before the work it covers (it returns the whole skill). "
        "For protocol (messaging, tasks CLI, git), follow poise and skills — they have fuller context.",
        "",
        f"Classification: **{result.classification}** (confidence: {result.confidence:.2f})",
    ]
    if result.strategy_notes:
        lines.append(f"Advisory: {result.strategy_notes}")
    if result.correlations:
        lines.append(f"Correlations: {json.dumps(result.correlations)}")
    ack = result.ack_advice or {}
    if ack:
        posture = ack.get("posture") or ""
        note = ack.get("note") or ""
        cert = ack.get("certainty")
        cert_s = f" (certainty {cert})" if cert is not None else ""
        lines.append(f"Ack advice: {posture}{cert_s}" + (f" — {note}" if note else ""))
    if result.required_work_modality:
        lines.append(f"Work modality: **{result.required_work_modality}**")
    if result.recommended_model:
        lines.append(f"Routed model (ephemeral): **{result.recommended_model}**")
    if result.skills_to_inject:
        lines.append(f"Skills recommended (load each with agictl_load_skill): {', '.join(result.skills_to_inject)}")
    if result.has_attachments:
        lines.append(
            "⚠ Inbound attachment(s) are on disk under `.agent/attachments/` (see poise). "
            "Do not view or load them unless the PU or a Connection explicitly asked in this wake. "
            "If they asked, use `agictl_view_image` / `agictl_view_video` before describing the media. "
            "Do not invent paths or content."
        )
    if result.task_actions:
        lines.append(f"Task actions (labels): {json.dumps(result.task_actions)}")

    # ── Signal Summary (only truly adverse — see adverse_signals) ──
    adverse = adverse_signals(result.signal_results)
    if adverse:
        lines.append(f"Adverse signals: {', '.join(adverse)}")

    if result.classification == "informational":
        lines.append("")
        lines.append(
            "Suggested posture: if this is a **peer-agent** terminal ack / standing-by, "
            "silence is usually fine (avoid ack-of-ack). If the sender is a **human** "
            "(PU or connection): a plain ok / thanks / got it with no question and no new "
            "work gets no reply; a social check-in or an intro gets a brief warm reply."
        )

    if result.classification == "work_request":
        lines.append("")
        lines.append(
            "Suggested posture: a **person** asked for work. Reply to them first, before you "
            "start: one short message that you got it and what you will do. The results "
            "come in a later message."
        )

    if result.classification == "clarification_needed":
        lines.append("")
        lines.append(
            "Note: classification is clarification_needed — consider "
            "`requirements_elicitation` if injected before irreversible work."
        )

    return "\n".join(lines)
