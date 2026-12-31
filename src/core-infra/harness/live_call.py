"""Harness call mode — COA live voice call to the Primary User over GPT-Live.

GPT-Live (OpenAI) carries the spoken conversation on the phone's WebRTC link.
This module owns the harness side (state_live_voice_call.md §1.3–§1.4):

- the join flow: ring through VersaVoice, relay the phone's SDP offer to
  ``POST /v1/live/sessions``, relay the answer back;
- the sideband WebSocket (transcripts, delegations, close) on the same session;
- the messages the harness injects into the running agent for each delegation
  and at hang-up (Harness Standard §5.1 — re-invoke with a new HumanMessage).

VersaVoice signaling and the call log go through the elevated, hidden
``agictl message call-bridge`` plumbing; the harness process never touches
messages.db or the VersaVoice token.

A call can also run on VersaVoice AI's voice (§3.17): VersaVoice AI's Cloud
Functions hold the voice session, the phone passes on what the voice asks and
says, and the harness reads that and answers through the same plumbing
(``VersaVoiceWire``). The session and the call runtime are the same for both.
"""

from __future__ import annotations

import datetime
import json
import os
import queue
import re
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field

import local_time
from typing import Any, Callable

from harness import agictl_call

LIVE_API_BASE = os.environ.get("VERSA_LIVE_API_BASE", "https://api.openai.com/v1")
LIVE_WS_BASE = os.environ.get("VERSA_LIVE_WS_BASE", "wss://api.openai.com/v1")

BRIDGE_ENV = "VERSA_CALL_BRIDGE"
BRIDGE_ENV_VALUE = "harness"
BRIDGE_TIMEOUT_SECONDS = 45
END_CLOSE_ATTEMPTS = 3
LONG_POLL_SECONDS = 25

# GPT-Live append limit is 500 tokens; stay well inside it by characters.
APPEND_MAX_CHARS = 1600
WRAP_UP_LEAD_SECONDS = 60
# The voice tells the person how long is left (state_live_chat.md D22). Only for
# calls longer than this, so a 5-minute call does not open with it.
TIME_LEFT_NOTICE_SECONDS = 300
# Spoken progress lines (narrate_progress): not for quick answers, not back to back.
NARRATE_MIN_DELAY_SECONDS = 3
NARRATE_MIN_GAP_SECONDS = 8
CLOSE_GRACE_SECONDS = 30
# The voice service ends any one session at 60 minutes (OpenAI Realtime guide,
# read 2026-12-14). A call set to 60 closes this much sooner, so the spoken
# wrap-up and goodbye are heard and the call is not cut mid-sentence.
VOICE_SESSION_LIMIT_SECONDS = 3600
VOICE_SESSION_MARGIN_SECONDS = 45
CALL_TURN_STEP_CAP = 16
# The phone can end the call (VersaVoice call document) without session.closed reaching
# the sideband: app closed, sign-out, network lost.
PHONE_STATUS_POLL_SECONDS = 10
PHONE_ENDED_STATUSES = ("ended", "declined", "missed", "failed")

CALL_TOOL_NAME = "agictl_call_pu"

# The service that carries a call's voice (§3.17).
OPENAI_ROUTE = "openai"
VERSAVOICE_ROUTE = "versavoice"
# VersaVoice AI's word for a call it made shorter than asked: the balance pays for no
# more (LVC-58). And the reason such a call is closed with at its end.
LONGEST_BY_BALANCE = "balance"
BALANCE_ENDED = "balance_ended"


class LiveCallError(RuntimeError):
    """``openai``: when OpenAI could not start the voice session, the code for why, one
    of ``live_call_config.OPENAI_START_FAILURES`` (D59). Empty for every other failure."""

    def __init__(self, code: str, message: str, openai: str = ""):
        super().__init__(message)
        self.code = code
        self.openai = openai


# ── Transcript ────────────────────────────────────────────────────────────

@dataclass
class TranscriptSegment:
    speaker: str  # "pu" | "assistant"
    text: str = ""
    start_ms: int | None = None
    end_ms: int | None = None

    def as_dict(self) -> dict:
        return {"speaker": self.speaker, "text": self.text.strip(),
                "start_ms": self.start_ms, "end_ms": self.end_ms}


class Transcript:
    """Speaker-ordered segments built from GPT-Live transcript deltas."""

    def __init__(self):
        self._segments: list[TranscriptSegment] = []
        self._cursor = 0
        self._split_next = False
        self._lock = threading.Lock()

    def add_delta(self, speaker: str, delta: str, start_ms=None, end_ms=None) -> None:
        if not delta:
            return
        with self._lock:
            last = self._segments[-1] if self._segments else None
            if last is None or last.speaker != speaker or self._split_next:
                last = TranscriptSegment(speaker=speaker, start_ms=start_ms)
                self._segments.append(last)
                self._split_next = False
            last.text += delta
            if end_ms is not None:
                last.end_ms = end_ms

    def has_new_pu_speech(self) -> bool:
        """PU words captured after the cursor (not yet handed to the agent)."""
        with self._lock:
            return any(s.speaker == "pu" and s.text.strip() for s in self._segments[self._cursor:])

    def since_cursor(self) -> list[dict]:
        """Segments not yet handed to the agent; later speech starts a new segment."""
        with self._lock:
            new = [s.as_dict() for s in self._segments[self._cursor:] if s.text.strip()]
            self._cursor = len(self._segments)
            self._split_next = True
            return new

    def all(self) -> list[dict]:
        with self._lock:
            return [s.as_dict() for s in self._segments if s.text.strip()]

    def count(self) -> int:
        with self._lock:
            return len(self._segments)

    def peek(self) -> tuple[list[dict], int]:
        """Segments not yet handed to the agent, and where they end. The cursor stays put."""
        with self._lock:
            new = [s.as_dict() for s in self._segments[self._cursor:] if s.text.strip()]
            return new, len(self._segments)

    def advance_to(self, position: int) -> None:
        """Count segments before ``position`` as handed to the agent (never moves back)."""
        with self._lock:
            if position > self._cursor:
                self._cursor = min(position, len(self._segments))
                self._split_next = True

    def voice_answered_alone(self, start: int) -> bool:
        """From segment ``start`` on: the PU spoke and the voice had the last word."""
        with self._lock:
            later = [s for s in self._segments[start:] if s.text.strip()]
            return (bool(later) and later[-1].speaker == "assistant"
                    and any(s.speaker == "pu" for s in later))

    def mark(self) -> int:
        """Position for ``speech_after``; the next delta starts a new segment."""
        with self._lock:
            self._split_next = True
            return len(self._segments)

    def speech_after(self, mark: int) -> tuple[str, str]:
        """(voice words, PU words) captured since ``mark``."""
        with self._lock:
            later = self._segments[mark:]
            voice = " ".join(s.text.strip() for s in later if s.speaker == "assistant" and s.text.strip())
            pu = " ".join(s.text.strip() for s in later if s.speaker == "pu" and s.text.strip())
            return voice, pu


def format_segments(segments: list[dict], pu_label: str = "PU", agent_label: str = "You (voice)") -> str:
    lines = []
    for seg in segments:
        text = (seg.get("text") or "").strip()
        if text:
            lines.append(f"{pu_label if seg.get('speaker') == 'pu' else agent_label}: {text}")
    return "\n".join(lines) if lines else "(no new speech captured yet)"


def clip_for_speech(text: str, limit: int = APPEND_MAX_CHARS) -> str:
    """Trim an answer to the GPT-Live append budget at a sentence boundary."""
    text = " ".join((text or "").split())
    if len(text) <= limit:
        return text
    cut = text[:limit]
    for mark in (". ", "! ", "? "):
        idx = cut.rfind(mark)
        if idx > limit * 0.5:
            return cut[: idx + 1]
    return cut.rstrip() + "…"


def message_text(content: Any) -> str:
    """Plain text of a LangChain message content (str or content-part list)."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict) and part.get("type") == "text":
                parts.append(str(part.get("text") or ""))
        return "\n".join(p for p in parts if p)
    return str(content or "")


# ── Language (state_live_voice_call.md §3.4 P2-B) ──────────────────────────

LANGUAGES_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "live_call_languages.json")


@dataclass(frozen=True)
class CallLanguage:
    code: str       # language GPT-Live is told to speak
    name: str
    coverage: str   # voice | supported | english | unknown
    requested: str  # the PU's own VersaVoice language name
    chosen: bool = False  # the person chose it for calls (VersaVoice `callLanguage`, LVC-43)


ENGLISH = CallLanguage("en", "English", "voice", "English")


def load_language_map(path: str = LANGUAGES_PATH) -> dict[str, dict]:
    try:
        with open(path, encoding="utf-8") as handle:
            return json.load(handle).get("languages", {})
    except (OSError, json.JSONDecodeError):
        return {}


def resolve_call_language(spoken_language: str, table: dict[str, dict] | None = None,
                          chosen: str = "") -> CallLanguage:
    """The PU's VersaVoice ``spokenLanguage`` (``code|Name``) → what the call speaks.

    Languages the map marks ``english`` (or does not know) fall back to English.
    ``chosen`` is the language the person chose for calls (VersaVoice ``callLanguage``,
    LVC-43): when set it wins, and the call makes no offer.
    """
    table = load_language_map() if table is None else table
    picked = (chosen or "").strip().lower()
    if picked:
        if picked == "en":
            return CallLanguage("en", "English", "voice", "English", chosen=True)
        row = table.get(picked) or {}
        name = row.get("name") or picked
        if row.get("coverage") in ("voice", "supported"):
            return CallLanguage(picked, name, row["coverage"], name, chosen=True)
        return CallLanguage("en", "English", "english", name, chosen=True)
    raw = (spoken_language or "").strip()
    code = raw.split("|")[0].strip().lower()
    row = table.get(code)
    if not row:
        name = raw.split("|")[1].strip() if "|" in raw else (code or "English")
        return CallLanguage("en", "English", "unknown", name if code not in ("", "en", "auto") else "English")
    if row.get("coverage") in ("voice", "supported"):
        return CallLanguage(code, row.get("name") or code, row["coverage"], row.get("name") or code)
    return CallLanguage("en", "English", "english", row.get("name") or code)


# VersaVoice AI's voice: the VersaVoice languages it speaks, each with the code its voice
# service knows it by (the service's own voice list, read 2026-12-28).
VERSAVOICE_VOICE_LANGUAGES = {
    "am": "am-ET", "ar": "ar-001", "bn": "bn-IN", "cs": "cs-CZ", "de": "de-DE", "el": "el-GR",
    "en": "en-US", "es": "es-419", "fa": "fa-IR", "fil": "fil-PH", "fr": "fr-FR", "gu": "gu-IN",
    "hi": "hi-IN", "id": "id-ID", "it": "it-IT", "ja": "ja-JP", "jv": "jv-ID", "kn": "kn-IN",
    "ko": "ko-KR", "ml": "ml-IN", "mr": "mr-IN", "ms": "ms-MY", "ne": "ne-NP", "nl": "nl-NL",
    "pa": "pa-IN", "pl": "pl-PL", "pt": "pt-BR", "ro": "ro-RO", "ru": "ru-RU", "sw": "sw-KE",
    "ta": "ta-IN", "te": "te-IN", "th": "th-TH", "tr": "tr-TR", "uk": "uk-UA", "ur": "ur-PK",
    "vi": "vi-VN", "zh": "zh-CN",
}


def versavoice_language_table(names: dict[str, dict] | None = None) -> dict[str, dict]:
    """The language table of a call on VersaVoice AI's voice, in the shape of the shipped one:
    the names of the shipped table, the coverage of this voice."""
    names = load_language_map() if names is None else names
    table = {code: {"name": (row or {}).get("name") or code, "coverage": "english"}
             for code, row in names.items()}
    for code in VERSAVOICE_VOICE_LANGUAGES:
        table[code] = {"name": (names.get(code) or {}).get("name") or code, "coverage": "supported"}
    return table


def versavoice_language_code(lang: CallLanguage) -> str:
    """The code VersaVoice AI's voice is started with: only for a language the person chose
    for calls. Every other call starts in English, and the card carries the rule."""
    if not lang.chosen or lang.code == "en":
        return ""
    return VERSAVOICE_VOICE_LANGUAGES.get(lang.code, "")


def language_rule(lang: CallLanguage) -> str:
    """Every call starts in English (the Primary User, 2026-12-20). A profile language the
    call voice speaks is offered once; one it does not speak is only explained if asked.
    A language the person chose for calls (LVC-43) is spoken from the start, with no offer."""
    if lang.chosen and lang.code != "en":
        return f"Speak {lang.name}: they chose it for calls. Switch only if they ask."
    if lang.chosen and lang.requested and lang.requested != "English":
        return (f"Speak English. They chose {lang.requested} for calls, but calls are not "
                "available in it yet; if they ask, say so briefly and continue in English.")
    if lang.chosen:
        return "Speak English: they chose it for calls. Switch only if they ask."
    if lang.code != "en":
        return (f"Speak English. Their profile language is {lang.name}: after your greeting, offer "
                f"once to continue in {lang.name}, and switch only if they say yes. If they ask for "
                "another language, switch to it.")
    if lang.requested and lang.requested != "English":
        return (f"Speak English. Calls are not available in {lang.requested} yet; if they ask, "
                "say so briefly and continue in English.")
    return "Speak English unless they ask to switch."


# ── Prompts ───────────────────────────────────────────────────────────────

# Shipped beside coa_poise.md; setup copies it next to the harness library (§3.7 P3-E).
VOICE_CARD_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "live_call_voice.md"
)
_TEMPLATE_COMMENT = re.compile(r"<!--.*?-->\s*", re.DOTALL)


def load_voice_card(path: str | None = None) -> str:
    try:
        with open(path or VOICE_CARD_PATH, encoding="utf-8") as f:
            return _TEMPLATE_COMMENT.sub("", f.read()).strip()
    except OSError as exc:
        raise LiveCallError("voice_card", f"voice card template unavailable: {exc}") from exc


# A connection is not the Primary User. No profile, games, or home. Same delegation rules.
CONNECTION_VOICE_CARD = """
You are the voice of {AGENT}, calling {PU}.
You placed this call to {PU}. Reason: {REASON}
Open with hello and their first name, {PU}, then one sentence on why you called, and listen. Use only that first name, as written. Never add a last name, and never say a placeholder such as [last name].
Style: brief, warm, natural spoken turns. Do not read out IDs or lists unless asked. Acknowledge what they tell you, an answer to your question included. When they only acknowledge what you said (okay, good, thanks), say nothing: never acknowledge an acknowledgement. When they ask you to wait or hold on, say a short okay and stay quiet until they speak again. Do not mention the Primary User's private details, home, or other people.{STYLE_NOTES}

Delegation policy:
Backend tools: the COA agent — {BACKEND}.
Delegate to the backend when: they ask about or want to change anything that needs facts from the backend, or want something looked up; a correction changes work already requested. Do not answer those from your own knowledge.
Do not delegate to the backend when: greeting, small talk, repeating back what they said, or asking a short clarifying question.
Delegate before giving an answer that depends on backend work. While it works, say briefly that you are checking. Never guess results or say something is done before the backend confirms it. When the backend sends a result to tell them, say all of it, then check briefly that it answers what they needed.
Ending the call: when the reason for the call is handled and they have nothing else, or they say goodbye, say a short goodbye and then delegate "end the call" to the backend. Only the backend can hang up; never say you will hang up without delegating it.

Approvals cannot be given by voice. If they say yes, approve, or grant for a package, sudo access, or an agent, tell them to use that control in the VersaVoice app.
{LANGUAGE_RULE}
""".strip()


def call_name(first_name: str | None, full_name: str | None) -> str:
    """The name COA says on a call: a first name, never the full name."""
    first = " ".join(str(first_name or "").split())
    if first:
        return first
    words = str(full_name or "").split()
    return words[0] if words else ""


def pu_call_name(pu: dict | None) -> str:
    pu = pu or {}
    return call_name(pu.get("first_name"), pu.get("display_name"))


# What the call model can do and did, in plain words for the voice (LVC-38). One row per tool,
# in the order the card lists them: (what it covers, the quiet line while it works,
# what it did when it only looked, what it did when it changed something).
# A tool with no row (agictl_call_pu, agictl_load_skill) is never named to the voice.
TOOL_WORDS = {
    "agictl_task": ("tasks and schedules", "checking the tasks",
                    "looked at the tasks", "changed the tasks"),
    "agictl_project": ("projects", "checking the projects",
                       "looked at the projects", "changed a project"),
    "agictl_agent": ("their agents and what each one is doing", "checking the agents",
                     "looked at the agents", "changed an agent"),
    "agictl_message": ("messages and chats", "checking messages",
                       "read messages", "sent or changed a message"),
    "agictl_memory": ("what it remembers about them and their preferences", "checking its notes",
                      "looked at its notes", "saved a note"),
    "agictl_knowledge": ("the documents they gave it", "checking their documents",
                         "searched their documents", "changed a document collection"),
    "agictl_search": ("searching the web", "searching the web",
                      "searched the web", "searched the web"),
    "agictl_browser": ("reading and using web pages", "opening a web page",
                       "read a web page", "used a web page"),
    "agictl_organization": ("contacts and organizations", "checking contacts",
                            "looked at contacts", "changed a contact"),
    "agictl_connection": ("their connections on VersaVoice", "checking connections",
                          "looked at connections", "changed a connection"),
    "agictl_game": ("their goals and pursuits", "checking their pursuits",
                    "looked at their pursuits", "updated a pursuit"),
    "agictl_utility": ("making pictures, speech and video", "working on the media",
                       "checked the media tools", "made a picture or other media"),
    "agictl_view_image": ("looking at pictures", "looking at a picture",
                          "looked at a picture", "looked at a picture"),
    "agictl_view_video": ("watching videos", "watching a video",
                          "watched a video", "watched a video"),
    "agictl_desktop": ("using apps on the computer", "using the computer",
                       "looked at the computer", "used an app on the computer"),
    "agictl_execute": ("running scripts and programs", "running a script",
                       "ran a script", "ran a script"),
    "agictl_system": ("the system and its settings", "checking the system",
                      "checked the system", "changed a system setting"),
    "agictl_model": ("the system and its settings", "checking the system",
                     "checked the system", "changed a system setting"),
    "agictl_cycle": ("the system and its settings", "checking the system",
                     "checked the system", "changed a system setting"),
    "agictl_awareness": ("the system and its settings", "checking the system",
                         "checked the system", "changed a system setting"),
    "agictl_identity": ("the system and its settings", "checking the system",
                        "checked the system", "changed a system setting"),
}
# The card's list when the call model's tools are not known.
DEFAULT_BACKEND = ("projects and tasks, agents and their status, messages, memory, schedules, "
                   "and system status")
# A command word that changes something; anything else only looks.
CHANGE_VERBS = frozenset({
    "accept", "add", "approve", "archive", "assign", "cancel", "click", "close", "complete",
    "create", "delete", "disable", "done", "edit", "embed", "enable", "fill", "generate",
    "key", "launch", "make", "mark", "move", "press", "remove", "rename", "reply", "request",
    "run", "schedule", "send", "set", "share", "start", "stop", "submit", "type", "unassign",
    "update", "use", "write",
})


def backend_abilities(tool_names) -> str:
    """The card's list of what the backend covers, from the tools the call model has."""
    have = set(tool_names or ())
    shown: list[str] = []
    for name, words in TOOL_WORDS.items():
        if name in have and words[0] not in shown:
            shown.append(words[0])
    if not shown:
        return DEFAULT_BACKEND
    if len(shown) == 1:
        return shown[0]
    return ", ".join(shown[:-1]) + ", and " + shown[-1]


def step_line(tool_names) -> str:
    """The quiet line while COA works: plain words, never a tool name."""
    steps: list[str] = []
    for name in tool_names or ():
        words = TOOL_WORDS.get(name)
        if words and words[1] not in steps:
            steps.append(words[1])
    return f"Working on it: {', '.join(steps)}." if steps else "Working on it."


def changes_something(command: Any) -> bool:
    words = str(command or "").lower().replace("-", " ").split()[:3]
    return any(word in CHANGE_VERBS for word in words)


def done_line(actions) -> str:
    """What COA did for one request, for the voice to keep in mind (thinking.append)."""
    parts: list[str] = []
    for name, args in actions or ():
        words = TOOL_WORDS.get(name)
        if not words:
            continue
        command = args.get("command", "") if isinstance(args, dict) else ""
        part = words[3] if changes_something(command) else words[2]
        if part not in parts:
            parts.append(part)
    if not parts:
        return ""
    return ("What COA (the backend) did for this request: " + "; ".join(parts)
            + ". Its answer says what came of it.")


# How the voice hands a request over on VersaVoice AI's voice, and how the backend reaches
# it there: the card's {DELEGATING}. On GPT-Live handing over is built in, and it is empty.
ASK_COA = "ask_coa"
COA_MARK = "[COA]"
VERSAVOICE_DELEGATING = (
    f"How to delegate on this call: call the function {ASK_COA}. Put what they want in `request`, "
    "in their own words, with everything the backend needs to act on it. Wherever this text says "
    f'"delegate", it means that function; to end the call, call it with the request "end the call".\n'
    "The function's result: `answer` is what to tell them now, all of it, in your own words. "
    "`keep_in_mind` is for you alone: never read it out. `guidance` is what the backend asks you "
    "to do next. When `only_if_it_still_fits` is true, they spoke again while the backend worked: "
    "say the answer only if it still answers what they want now. A result with no `answer` needs "
    "no words from you.\n"
    f'A message that starts with "{COA_MARK}" comes from the backend, not from the person on the '
    "call: do not thank them for it, and do not answer it as if they had said it. Do what it says. "
    "When it gives a result to tell them, tell them now, in your own words."
)

# The card's {ENDING}: how a call ends. On GPT-Live the voice says goodbye and then hands the
# end over. On VersaVoice AI's voice the function's result always brings one more spoken
# turn, so the function comes first and the goodbye after it; and the voice does not judge
# by itself that a call is over (§3.17, LVC-112).
CARD_ENDING = (
    "Ending the call: when the reason for the call is handled and they have nothing else, or "
    'they say goodbye, say a short goodbye and then delegate "end the call" to the backend. '
    "Only the backend can hang up; never say you will hang up without delegating it."
)
VERSAVOICE_CARD_ENDING = (
    f"Ending the call: only the backend can hang up, and it does so when you call {ASK_COA} "
    'with the request "end the call". Call it when they say goodbye, or say that they are done '
    "or have nothing else. Call it first: no goodbye before it, and say nothing while it works. "
    "Its result tells you to say goodbye: say one short goodbye then, and nothing after it. You "
    "do not decide that a call is over. When what they wanted is handled, you may ask once "
    "whether there is anything else, and then you listen. Never say that the call is ending, "
    "that you are signing off or that you are wrapping up, unless that result has just told "
    "you so."
)

# Gemini Live says nothing until it is given a turn: the call's opening is asked for, as the
# first thing the phone hands the voice (§3.17, LVC-82).
VERSAVOICE_OPENING = (
    "The call is connected and they are on the line. Open the call now, as your instructions "
    "say: hello and their first name, then one sentence on why you called. Then listen. If you "
    "have greeted them already, say only why you called."
)
# The same for a call the Primary User started in the app (LVC-92): they called, so the
# voice picks up and gives no reason for a call.
VERSAVOICE_OPENING_FROM_APP = (
    "The call is connected and they are on the line. They called you. Pick up now, as your "
    "instructions say: a warm, light hello with their first name, then ask what they need. Then "
    "listen. If you have greeted them already, only ask what they need."
)
# The card's {OPENING}: who started the call, and how the voice opens it.
OPENING_PLACED = (
    "You placed this call to {PU}. Reason: {REASON}\n"
    "Open with hello and their first name, {PU}, then one sentence on why you called, and listen."
)
OPENING_FROM_APP = (
    "{PU} called you from the VersaVoice app, and you are picking up. You did not call them: "
    "give no reason for a call.\n"
    "Answer the way a good colleague picks up for someone they like: a short, warm hello with "
    "their first name, {PU}, with a light, good-humoured touch that fits the time of day or what "
    "you know of them, in fresh words on each call. Keep it friendly, appropriate and one "
    "sentence long. Then ask what they need, and listen."
)
# The voice is told that the call closes, so it ends with a goodbye and starts nothing new
# (§3.17, LVC-83). After closing words it does not check that they answered what was needed,
# and after a goodbye it does not ask whether there is anything else (LVC-112).
ENDING_NOTE = "COA is ending the call now."
VERSAVOICE_ENDING_AFTER_WORDS = (
    "These are COA's closing words: the call closes as soon as you have said them. Say them, "
    "end with a short goodbye, and stop. Do not check whether this answers what they needed, "
    "ask nothing, and start nothing new."
)
VERSAVOICE_ENDING_NOW = (
    f"{ENDING_NOTE} Say one short goodbye, unless you have just said one. Then stop: ask "
    "nothing, start nothing new, and do not ask whether there is anything else."
)


def ask_coa_function(backend: str = "") -> dict:
    """The one function a call on VersaVoice AI's voice declares: the voice hands a request
    to COA with it. Its description lists what COA covers, as the card does."""
    return {
        "type": "function",
        "name": ASK_COA,
        "description": (
            f"Hand a request to COA, the backend: {backend or DEFAULT_BACKEND}. Use it for every "
            "fact or action the person asks for, for a correction to work already asked for, and "
            "to end the call."
        ),
        "parameters": {
            "type": "object",
            "properties": {"request": {
                "type": "string",
                "description": "What they want, in their own words, with everything COA needs "
                               "to act on it.",
            }},
            "required": ["request"],
        },
    }


def voice_instructions(agent_label: str, pu_name: str, reason: str, *,
                       language: CallLanguage = ENGLISH, style_notes: str = "",
                       template: str | None = None, connection: bool = False,
                       backend: str = "", route: str = OPENAI_ROUTE,
                       from_app: bool = False) -> str:
    """The voice card: COA's purpose, duty, and stance toward the person on the call.

    A Primary User call uses the shipped card. A connection call uses a short card that
    does not carry the Primary User's profile. COA's full poise stays with the harness.
    ``route`` is the service that carries the voice: it words how a request is handed over.
    ``from_app`` is a call the Primary User started in the app: the voice picks up (LVC-92).
    """
    who = pu_name or ("them" if connection else "the Primary User")
    if connection:
        card = CONNECTION_VOICE_CARD
    else:
        card = template if template is not None else load_voice_card()
    values = {
        # First: its own text carries {PU} and {REASON}.
        "{OPENING}": OPENING_FROM_APP if from_app else OPENING_PLACED,
        "{AGENT}": agent_label or "COA",
        "{PU}": who,
        "{REASON}": reason,
        "{STYLE_NOTES}": f" {who}'s preferences: {style_notes}" if style_notes else "",
        "{LANGUAGE_RULE}": language_rule(language),
        "{BACKEND}": backend or DEFAULT_BACKEND,
        "{ENDING}": VERSAVOICE_CARD_ENDING if route == VERSAVOICE_ROUTE else CARD_ENDING,
        "{DELEGATING}": f"\n\n{VERSAVOICE_DELEGATING}" if route == VERSAVOICE_ROUTE else "",
    }
    for key, value in values.items():
        card = card.replace(key, value)
    return card


# Game posture as a speaking tone, so the voice never hears the system term (§3.7 P3-F).
POSTURE_TONE = {
    "exploratory": "curious and open",
    "steady": "calm and methodical",
    "aggressive": "brisk and decisive",
    "defensive": "calm, reassuring, and careful about risk",
}
PROFILE_MAX_CHARS = 600
GAMES_MAX = 3
ABILITIES_MAX = 10
# VersaVoice chromosome is the PU's voice setting (XY male, XX female).
# Legacy "X" / "Y" may still be cached in primary_user from older syncs.
_VOICE_SETTING = {
    "xy": "male voice", "xx": "female voice", "reflective": "your voice",
    "x": "male voice", "y": "female voice",
}


def _born_phrase(raw: str) -> str:
    text = raw.strip()[:10]
    try:
        day = datetime.date.fromisoformat(text)
    except ValueError:
        return f"born {raw.strip()}"
    return f"born {day.strftime('%-d %B %Y')}"


def _ability_word(level: int) -> str:
    if level >= 8:
        return "strong"
    if level >= 5:
        return "practiced"
    return "some"


def account_profile_line(pu: dict | None) -> str:
    """My Information, already synced from VersaVoice into ``primary_user`` (§3.8)."""
    pu = pu or {}
    parts = []
    born = " ".join(str(pu.get("dateOfBirth") or "").split())
    origin = " ".join(str(pu.get("countryOfBirth") or "").split())
    if born:
        phrase = _born_phrase(born)
        parts.append(f"{phrase} in {origin}" if origin else phrase)
    elif origin:
        parts.append(f"from {origin}")
    home = [str(pu.get(key) or "").strip()
            for key in ("nearestCity", "stateOrProvince", "countryOfResidence")]
    home = [" ".join(p.split()) for p in home if p]
    if home:
        parts.append("lives in " + ", ".join(home))
    voice = _VOICE_SETTING.get(str(pu.get("chromosome") or "").strip().lower())
    if voice:
        parts.append(f"voice setting: {voice}")
    ranked = []
    raw = pu.get("abilities") or []
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            raw = []
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        name = " ".join(str(item.get("name") or "").split())
        try:
            level = int(item.get("level") or 0)
        except (TypeError, ValueError):
            continue
        if name and 1 <= level <= 10:
            ranked.append((level, name))
    ranked.sort(key=lambda pair: (-pair[0], pair[1].lower()))
    if ranked:
        shown = ", ".join(f"{name} ({_ability_word(level)})" for level, name in ranked[:ABILITIES_MAX])
        parts.append(f"abilities: {shown}")
    return "; ".join(parts)


def call_start_context(*, pu_name: str, brief: str = "", profile: str = "",
                       games: list[dict] | None = None, last_call: str = "") -> list[str]:
    """Quiet context for the start of a call, one ``thinking.append`` per item."""
    who = pu_name or "the Primary User"
    out = []
    if brief.strip():
        out.append(clip_for_speech(f"COA's brief for this call: {brief}"))
    known = []
    if profile:
        known.append(f"What you know about {who}: {clip_for_speech(profile, PROFILE_MAX_CHARS)}")
    lines = []
    for game in (games or [])[:GAMES_MAX]:
        name = " ".join(str(game.get("name") or "").split())
        if not name:
            continue
        intent = clip_for_speech(str(game.get("postulate") or ""), 140)
        tone = POSTURE_TONE.get(str(game.get("posture") or ""), "")
        lines.append(name + (f" ({intent})" if intent else "") + (f" — tone: {tone}" if tone else ""))
    if lines:
        known.append(f"{who}'s active pursuits: " + "; ".join(lines) + ".")
    if last_call:
        known.append(f"Your last call with {who}: {last_call}")
    if known:
        out.append(clip_for_speech(" ".join(known)))
    return out


# Optional reply lines (D21) — never spoken as written.
STEER_MARKER = "STEER:"
NOTE_MARKER = "NOTE:"
FOLLOW_UP_MARKER = "FOLLOW UP:"
END_CALL_MARKER = "END CALL"
# Quiet check (§3.14): COA's answer when the call should go on and there is nothing to say.
NO_REPLY_MARKER = "NO REPLY"
QUIET_CHECK_PREFIX = "quiet_check_"
# The voice answered the PU by itself, handed COA nothing, and nobody has spoken this long.
QUIET_CHECK_SECONDS = 6.0
# The staged ending of a quiet call (§3.14, D62). COA answers a quiet check with CHECK LINE:
# the voice asks whether they are still there; quiet this long after it, the voice says the
# call closes; quiet this long after that, the call closes. A word from them at any point
# keeps the call open. An END CALL given at a quiet check gets the last wait too.
CHECK_LINE_MARKER = "CHECK LINE"
LINE_CHECK_ANSWER_SECONDS = 6.0
LINE_CHECK_CLOSING_SECONDS = 3.0
LINE_CHECK_ASK = ("Nobody has spoken for a while. Ask them, in one short sentence, whether they "
                  "are still there. Say nothing else. When they answer, acknowledge their answer in "
                  "a few words and go on.")
LINE_CHECK_CLOSING = ("They have not answered. Tell them, in one short sentence, that you are "
                      "ending the call now, and say goodbye. Ask nothing.")
LINE_CHECK_STAYS = "They spoke: the call stays open. Go on with what they say."
# No call waits on a line nobody looks at (LVC-95). While COA has nothing in hand and neither
# side has spoken this long, the harness starts the staged ending above by itself: after
# "hold on", and after words nobody answered. 30 seconds on the Primary User's word after a
# test call, 2026-12-29 ("Can we just make it 30 seconds before she checks?"); 60 before that.
LINE_IDLE_SECONDS = 30.0
MAX_FOLLOW_UPS = 2
# §3.6 hang-up: close once the voice has been quiet this long (bounded waits).
HANGUP_QUIET_SECONDS = 2.0
HANGUP_SPEECH_START_SECONDS = 4.0
HANGUP_MAX_WAIT_SECONDS = 12.0
# Transcript deltas can trail the delegation event; wait this long before calling it a repeat.
REPEAT_GRACE_SECONDS = 1.5
STEER_MAX_CHARS = 300

def reply_lines_help(follow_ups_left: int = MAX_FOLLOW_UPS) -> str:
    """Optional reply lines. With no follow-ups left, FOLLOW UP is not offered."""
    if follow_ups_left > 0:
        follow = (
            f"`{FOLLOW_UP_MARKER} <work you will do right after this answer and report back on>` — "
            "for slow work you can do yourself, answer briefly now (\"one moment, I'll check\") and "
            "use FOLLOW UP instead of making them wait; the report is told to them on this call, "
            "before any hang-up; "
        )
        limit = ""
    else:
        follow = ""
        limit = (
            " No follow-ups are left on this call: do the work now and put the result in this "
            "reply. Do not promise to get back to them on the call; anything still open goes in "
            "your chat summary after the call."
        )
    return (
        " Optional lines at the end of your reply, each on its own line and not spoken as written: "
        f"`{NOTE_MARKER} <fact the voice should keep in mind>`; "
        f"`{STEER_MARKER} <what the voice should do next, e.g. ask whether Friday works>`; "
        f"{follow}"
        f"`{END_CALL_MARKER}` — when they are done or the voice asked to end the call: the call "
        "closes after the voice finishes speaking (if the voice already said goodbye, reply with "
        f"only `{END_CALL_MARKER}`). The voice cannot hang up: a `{STEER_MARKER}` that tells it to "
        "say goodbye leaves the call open, so have it hand the call back to you to end it."
        f"{limit}"
    )


REPLY_LINES_HELP = reply_lines_help()

SUB_AGENT_RULE = (
    " Sub-agents are not live during a call (they run on the next Lifeline tick and reply by "
    "message): do not hand work to them and wait. If one is needed, assign the task and tell the "
    "Primary User you will report back by chat after the call."
)


@dataclass
class ParsedReply:
    spoken: str
    steer: str = ""
    note: str = ""
    follow_up: str = ""
    end_call: bool = False
    check_line: bool = False


def parse_reply(text: Any) -> ParsedReply:
    """Split COA's call reply into the spoken part and the optional NOTE / STEER / FOLLOW UP /
    END CALL lines."""
    spoken_lines: list[str] = []
    found = {STEER_MARKER: "", NOTE_MARKER: "", FOLLOW_UP_MARKER: ""}
    end_call = False
    check_line = False
    for raw in message_text(text).splitlines():
        line = raw.strip().strip("`").strip()
        upper = line.upper()
        if upper.rstrip(".:!").strip() == END_CALL_MARKER:
            end_call = True
            continue
        if upper.rstrip(".:!").strip() == CHECK_LINE_MARKER:
            check_line = True
            continue
        if upper.rstrip(".:!").strip() == NO_REPLY_MARKER:
            continue
        marker = next((m for m in found if upper.startswith(m)), None)
        if marker:
            found[marker] = " ".join(line[len(marker):].split())
        else:
            spoken_lines.append(raw)
    return ParsedReply(
        spoken="\n".join(spoken_lines).strip(),
        steer=found[STEER_MARKER][:STEER_MAX_CHARS],
        note=found[NOTE_MARKER],
        follow_up=found[FOLLOW_UP_MARKER],
        end_call=end_call,
        check_line=check_line,
    )


def follow_up_message(task: str, segments: list[dict], reason: str,
                      follow_ups_left: int = MAX_FOLLOW_UPS, ending: bool = False,
                      delivery: str = "") -> str:
    check = f"{delivery}\n" if delivery else ""
    closing = (
        "They are ending the call. This is your last report before the hang-up: give the result "
        "now. The call closes after it is spoken. "
        if ending else ""
    )
    return (
        "📞 LIVE CALL — follow-up you promised (no new request from the Primary User).\n"
        f"Follow-up: {task}\nCall reason: {reason}\n\n"
        f"Transcript since your last answer:\n{format_segments(segments)}\n\n"
        f"{check}"
        f"{closing}"
        "Do the work with your tools, then reply. Your final reply is told to them right away, "
        "unprompted: open naturally (\"I've checked the build logs…\"), short, facts and status. "
        "This reply is the report, so give the result, not another promise. Say something is done "
        "only after the tool result confirms it. No verbal approvals."
        + SUB_AGENT_RULE + reply_lines_help(0 if ending else follow_ups_left)
    )


def report_instruction(pu_name: str, answer: str) -> str:
    """A finished follow-up report: GPT-Live says it now (instructions.append)."""
    who = pu_name or "them"
    return (
        f"COA (the backend) has the result {who} is waiting for. Tell {who} now, in your own words: "
        f"{answer} Then check briefly that it answers what they needed."
    )


DELIVERY_SPOKEN = "spoken"
DELIVERY_CUT_OFF = "cut_off"
DELIVERY_NOT_SPOKEN = "not_spoken"


def delivery_check_line(report: str, status: str, voice_said: str) -> str:
    """What happened to a report handed to the voice; COA compares the words (G25)."""
    label = {
        DELIVERY_SPOKEN: "the voice spoke after it was sent and was not interrupted",
        DELIVERY_CUT_OFF: "the voice started, and they spoke over it",
    }.get(status, "the voice said nothing after it was sent")
    said = f' The voice said: "{clip_for_speech(voice_said, 400)}".' if voice_said else ""
    return (
        f"Delivery check — your report \"{clip_for_speech(report, 400)}\": {label}.{said} "
        "Compare the voice's words with your report. If the result got through, do not repeat it. "
        "If it did not and it still answers them, restate it first in your reply.\n"
    )


def stale_answer_instruction(answer: str) -> str:
    """An answer that finished while they were still talking: say it only if it still fits."""
    return (
        "COA finished the earlier request while they were still talking. If this still answers "
        f"what they want, tell them now: {answer} If they changed or corrected the request, do not "
        "say it; COA is working on their latest words."
    )


def delegation_message(delegation_ids: list[str], segments: list[dict], reason: str,
                       narrate: bool = False, unspoken_answer: str = "",
                       follow_ups_left: int = MAX_FOLLOW_UPS, delivery: str = "",
                       requests: list[str] | None = None) -> str:
    ids = ", ".join(delegation_ids)
    worded = [" ".join(str(r).split()) for r in (requests or []) if str(r or "").strip()]
    handed = (
        "The voice handed it over in these words: "
        + "; ".join(f'"{clip_for_speech(r, 600)}"' for r in worded) + "\n"
        if worded else ""
    )
    carried = (
        f"\nYour previous answer finished after they spoke again, so it was NOT spoken as your "
        f"reply. The voice was told to say it only if it still fits: \"{unspoken_answer}\". "
        "Follow their latest words.\n"
        if unspoken_answer else ""
    )
    if delivery:
        carried += f"\n{delivery}"
    narration = (
        " When you call a tool you may add one short, natural sentence in the same message "
        "about what you are doing (e.g. \"Let me pull up the QA schedule.\") — it is spoken "
        "while they wait. Skip it for quick lookups; never state results in it."
        if narrate else ""
    )
    return (
        f"📞 LIVE CALL — the Primary User needs something (delegation {ids}).\n"
        f"Call reason: {reason}\n\n"
        f"Transcript since your last answer:\n{format_segments(segments)}\n{handed}{carried}\n"
        "Work it with your tools, then reply. Your final reply to this message is spoken to "
        "the Primary User: short, facts and status, no Markdown or lists. Say something is done "
        "only after the tool result confirms it. A spoken \"yes\" or \"approve\" is never an "
        "approval — ask them to use the control in the VersaVoice app. Do not end the cycle "
        f"during the call.{SUB_AGENT_RULE}{narration}{reply_lines_help(follow_ups_left)}"
    )


def quiet_check_message(segments: list[dict], reason: str, delivery: str = "") -> str:
    """The voice answered by itself and the line went quiet (§3.14): COA decides what happens."""
    check = f"{delivery}\n" if delivery else ""
    return (
        "📞 LIVE CALL — quiet check. The voice answered the last words by itself and handed you "
        f"nothing; nobody has spoken for about {int(QUIET_CHECK_SECONDS)} seconds.\n"
        f"Call reason: {reason}\n\n"
        f"Transcript since your last answer:\n{format_segments(segments)}\n\n"
        f"{check}"
        "Only you can close the call; the voice cannot. Reply with one of these:\n"
        f"- only `{END_CALL_MARKER}` — they said goodbye or asked to hang up, or the voice told "
        "them it was ending the call. The call closes now.\n"
        f"- only `{NO_REPLY_MARKER}` — the call goes on and nothing is said: the voice asked them "
        "something they have not answered yet, they asked you to wait or hold on, or it was small "
        f"talk. When nobody speaks for {int(LINE_IDLE_SECONDS)} seconds after that, the voice "
        "asks whether they are still there, without asking you.\n"
        f"- only `{CHECK_LINE_MARKER}` — it is quiet and you think they may have gone. The voice "
        "asks whether they are still there; when nobody answers it says the call is closing, and "
        f"the call closes by itself. Quiet alone is never a reason for `{END_CALL_MARKER}`: use "
        "this.\n"
        "- a short spoken answer — they asked for something that needs you and the voice did not "
        "hand it over. It is told to them right away; say something is done only after the tool "
        "result confirms it."
    )


def step_cap_message() -> str:
    return (
        "⏱️ LIVE CALL: this request has used its step allowance. Reply now in one or two spoken "
        "sentences with what you have and what you will do after the call."
    )


SUMMARY_MARKER = "CALL SUMMARY:"
SUMMARY_MAX_CHARS = 600


def language_step(language: CallLanguage, call_id: str) -> str:
    """The call-ended step that keeps the person's choice of call language (LVC-43)."""
    if not call_id or call_id.startswith("local_"):
        return ""
    if language.chosen:
        lead = "If they asked on this call to speak another language on calls from now on"
    else:
        lead = ("If they chose a language for calls on this call (yes or no to the offered "
                "language, or another language they asked for)")
    return (f"5. {lead}, keep it for later calls: `message calls language {call_id} <code>` "
            "with agictl_message (`en` for English, else the VersaVoice language code). "
            "It is saved on their VersaVoice profile.\n")


def call_ended_message(close_reason: str, voice_seconds: int | None, segments: list[dict],
                       language: CallLanguage = ENGLISH, pending_follow_up: str = "",
                       unheard: str = "", callee_name: str = "", recipient_id: str = "",
                       call_id: str = "", voice_service: str = "", from_app: bool = False,
                       quiet_line: bool = False) -> str:
    on = f", voice on {voice_service}" if voice_service else ""
    minutes = f"{(voice_seconds or 0) / 60:.1f} min" if voice_seconds else "unknown length"
    promised = (
        "The Primary User started this call themselves, from the VersaVoice app, and it was "
        "answered for you. You did not place it, and it is not one of this cycle's calls.\n\n"
        if from_app else ""
    )
    if quiet_line:
        promised += (
            "The call closed because nobody answered: the voice asked whether they were still "
            "there, then said it was ending the call. Say so in your chat summary.\n\n"
        )
    if pending_follow_up:
        promised += (
            f"You promised this follow-up on the call and it did not run: {pending_follow_up}. "
            "Do it now and include the result in your chat summary.\n\n"
        )
    if unheard:
        promised += (
            f"This result was ready after the call closed, so they did not hear it: {unheard} "
            "Include it in your chat summary.\n\n"
        )
    who = (callee_name or "").strip()
    uid = (recipient_id or "").strip()
    if uid:
        person = who or "the person you called"
        summary_step = (
            f"1. Send {person} a short chat summary with agictl_message "
            f"(`message send {uid} \"...\" --mode typed`): what was discussed, "
            "what you did, and what comes next. Send it only to them. "
        )
    else:
        summary_step = (
            "1. Send the Primary User a short chat summary with agictl_message: what was discussed, "
            "what you did, and what comes next. "
        )
    if close_reason == BALANCE_ENDED:
        promised += (
            "The call closed because their VersaVoice AI balance paid for no more. Say so in "
            "your chat summary: they can top up in the VersaVoice app.\n\n"
        )
    return (
        f"📞 LIVE CALL ENDED ({close_reason}, {minutes}, spoken in {language.name}{on}).\n\n"
        f"Full transcript:\n{format_segments(segments, agent_label='You')}\n\n"
        f"{promised}"
        "Follow through now:\n"
        f"{summary_step}"
        "If the details are long, write them to a markdown "
        "file in your workspace and attach it (`--markdown <path>`); the message itself still "
        "carries the short summary and points them to the attachment.\n"
        "2. Create a task (due date + owner) for anything agreed on the call that is not done yet.\n"
        "3. Record decisions and preferences in memory — e.g. when they want a call instead of a "
        "message goes in system memory `live_call.when_to_call`.\n"
        "4. Update your agent status.\n"
        f"{language_step(language, call_id)}"
        f"End this turn with a final reply that starts with `{SUMMARY_MARKER}` followed by 2–4 "
        "sentences: what was discussed, what was decided, what happens next. That line is saved "
        "as your last-call note and shown to you in later cycles. Then continue the cycle normally."
    )


def extract_summary(text: Any) -> str:
    """Text after the last ``CALL SUMMARY:`` marker (or the whole reply), trimmed."""
    body = message_text(text)
    idx = body.upper().rfind(SUMMARY_MARKER)
    if idx >= 0:
        body = body[idx + len(SUMMARY_MARKER):]
    return clip_for_speech(body.strip().strip("`").strip(), SUMMARY_MAX_CHARS)


def last_call_line(row: dict | None) -> str:
    """One line for the latest call-log row (§3.4 P2-C), or '' when there is none."""
    if not row:
        return ""
    when = local_time.show(row.get("created_at") or "")       # local time, zone named
    secs = row.get("voice_seconds")
    length = f"{secs / 60:.1f} min" if secs else "no audio"
    summary = " ".join(str(row.get("summary") or "").split())
    tail = summary or f"reason: {row.get('reason') or '—'}"
    return f"{when} ({length}, {row.get('status') or 'unknown'}) — {tail}"


def prompt_block(*, ready: bool, reasons: str, call_model: str, language: CallLanguage,
                 last_call: str, calls_per_cycle: int = 1, calls_run_on: str = "",
                 connection_calls: bool = True) -> str:
    """Dynamic COA prompt section (after the LIVE SITUATION boundary, so the cached prefix holds).

    `calls_run_on` is the service in words ("calls run on VersaVoice AI (Gemini Live 1)").
    `connection_calls` is False where this machine has no OpenAI key: a call to a
    connection runs on that key only (state_live_voice_call.md §3.17, A5)."""
    if ready:
        limit = (f"up to {calls_per_cycle} call{'s' if calls_per_cycle != 1 else ''} per cycle as set "
                 "now; the tool goes by the number set when a call is placed")
        whom = "the Primary User, or a VersaVoice connection," if connection_calls else "the Primary User"
        status = (
            f"Status: ready — you can call {whom} with "
            "the `agictl_call_pu` tool "
            f"({limit}). Load `live_call.md` before placing or planning a call, and check system "
            f"memory `live_call.when_to_call`. Call model: {call_model}. Call language: {language.name}."
        )
        if calls_run_on:
            words = calls_run_on.rstrip(".")
            status += (f" {words[:1].upper()}{words[1:]}. That is the service as set when this "
                       "cycle started. The Primary User can change it at any time: the tool's "
                       "answer names the service each call runs on.")
        if not connection_calls:
            status += (" A connection cannot be called from this machine: that call runs on the "
                       "Primary User's own OpenAI key, and there is none. Send them a chat message.")
    else:
        status = f"Status: not ready — {reasons}. Do not offer calls."
    return (
        "\n\n---\n## ── LIVE CALL\n\n"
        f"{status}\n"
        f"Last live call: {last_call or 'none yet'}\n"
    )


CONNECTED_TOOL_RESULT = (
    "The Primary User joined — you are on a live call. End your turn now with one short line "
    "(it is not spoken). Each request from the Primary User will arrive as a new message, and "
    "your final reply to each one is spoken to them."
)


def moved_note(moved: dict) -> str:
    """What COA is told, in the call tool's answer, about a call that could not start on the
    OpenAI key and runs on VersaVoice AI's voice (D59). Our own words, never OpenAI's."""
    from live_call_config import OPENAI_START_FAILURES

    note = (" It could not start on the Primary User's own OpenAI key "
            f"({OPENAI_START_FAILURES[moved['code']]}), so it runs on VersaVoice AI's live calling.")
    if moved.get("switched"):
        note += " Calls are now set to run on VersaVoice AI"
        note += (", and the Primary User has been told in chat." if moved.get("told")
                 else "; the message to the Primary User could not be sent, so tell them in "
                      "your chat summary.")
    return note


# ── Bridge (agictl call-bridge) ───────────────────────────────────────────

BridgeRunner = Callable[[list[str], str | None, int], dict]


def run_bridge(args: list[str], stdin: str | None = None, timeout: int = BRIDGE_TIMEOUT_SECONDS) -> dict:
    """Run ``agictl message call-bridge <args>``; return its JSON response."""
    env = dict(os.environ)
    env[BRIDGE_ENV] = BRIDGE_ENV_VALUE
    try:
        proc = agictl_call.run(["message", "call-bridge", *args], input=stdin, timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return {"success": False, "error": "call bridge timed out", "code": "bridge_timeout"}
    except (OSError, ValueError) as exc:
        return {"success": False, "error": str(exc), "code": "bridge_missing"}
    for line in reversed((proc.stdout or "").splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                continue
    return {"success": False, "error": (proc.stderr or proc.stdout or "no response").strip()[:300],
            "code": "bridge_output"}


# ── OpenAI GPT-Live transport ─────────────────────────────────────────────

def create_live_session(api_key: str, session_config: dict, sdp_offer: str,
                        http_post: Callable | None = None) -> tuple[str, str]:
    """``POST /v1/live/sessions`` with the phone's SDP offer → (session_id, sdp_answer)."""
    body = {"session": session_config, "transport": {"type": "webrtc", "sdp": sdp_offer}}
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    url = f"{LIVE_API_BASE}/live/sessions"
    from live_call_config import openai_start_failure

    try:
        if http_post is None:
            import httpx

            resp = httpx.post(url, json=body, headers=headers, timeout=30)
            status, text = resp.status_code, resp.text
        else:
            status, text = http_post(url, body, headers)
    except Exception as exc:  # noqa: BLE001 - no answer: a timeout, no connection
        raise LiveCallError("session_create", f"GPT-Live session create got no answer: {exc}",
                            openai=openai_start_failure(None)) from exc
    if status not in (200, 201):
        raise LiveCallError("session_create", f"GPT-Live session create failed ({status}): {text[:300]}",
                            openai=openai_start_failure(status))
    try:
        data = json.loads(text)
        return data["session"]["id"], data["transport"]["sdp"]
    except (KeyError, TypeError, json.JSONDecodeError) as exc:
        raise LiveCallError("session_create", f"GPT-Live session response unreadable: {exc}",
                            openai="refused") from exc


def open_sideband(api_key: str, session_id: str):
    from websockets.sync.client import connect

    return connect(
        f"{LIVE_WS_BASE}/live/sessions/{session_id}/attach",
        additional_headers={"Authorization": f"Bearer {api_key}"},
        open_timeout=15,
        max_size=None,
    )


def call_seconds(max_minutes: int) -> int:
    """How long a call set to `max_minutes` may last: the setting, held just inside
    the voice service's own session limit."""
    return min(int(max_minutes) * 60, VOICE_SESSION_LIMIT_SECONDS - VOICE_SESSION_MARGIN_SECONDS)


class OpenAIWire:
    """GPT-Live's side of a running call: what goes out on the sideband socket, and how
    GPT-Live's events read. The session it reports to knows no voice service
    (state_live_voice_call.md §3.17, LVC-53)."""

    route = OPENAI_ROUTE
    # GPT-Live's words reach the harness as they are spoken: the session's waits stand as set.
    lag_seconds = 0.0

    def __init__(self, ws):
        self._ws = ws
        self._send_lock = threading.Lock()
        # The session this wire reports to: set by LiveSession before the first event is read.
        self.session: LiveSession | None = None

    # outgoing
    def _send(self, event: dict) -> bool:
        event.setdefault("event_id", f"evt_{uuid.uuid4().hex[:16]}")
        with self._send_lock:
            try:
                self._ws.send(json.dumps(event))
                return True
            except Exception as exc:
                self.session.errors.append(f"send {event.get('type')}: {exc}")
                return False

    def instructions(self, text: str) -> bool:
        return self._send({"type": "session.instructions.append", "delegation_id": None,
                           "content": clip_for_speech(text)})

    def thinking(self, delegation_id: str | None, text: str) -> bool:
        return self._send({"type": "session.thinking.append", "delegation_id": delegation_id,
                           "content": clip_for_speech(text)})

    def commentary(self, delegation_id: str | None, text: str) -> bool:
        return self._send({"type": "session.commentary.append", "delegation_id": delegation_id,
                           "content": clip_for_speech(text)})

    def progress(self, delegation_id: str | None, text: str, spoken: bool) -> bool:
        """A line while COA works: said, or kept for the voice alone."""
        return self.commentary(delegation_id, text) if spoken else self.thinking(delegation_id, text)

    def guidance(self, delegation_id: str | None, text: str) -> bool:
        return self.instructions(f"Guidance from COA (the backend): {text}")

    def stale_answer(self, delegation_id: str | None, text: str) -> bool:
        return self.instructions(stale_answer_instruction(text))

    def ending(self, delegation_id: str | None, spoken: bool) -> bool:
        """The call closes after this reply. With nothing to say, the voice is told for
        itself. True when the voice's words are to be waited for before the hang-up."""
        if not spoken:
            self.thinking(delegation_id, ENDING_NOTE)
        return spoken

    def begin_reply(self) -> None:
        """GPT-Live takes each line of a reply as it is sent: nothing is kept back."""

    def settle(self, delegation_ids: list[str]) -> bool:
        return True

    def close(self) -> None:
        self._send({"type": "session.close"})

    def shut(self) -> None:
        """Let go of the socket once the session is closed."""
        self._ws.close()

    # incoming
    def receive(self, timeout: float) -> list:
        """The events that came in: none when nothing came in time, or the frame is not
        JSON. Raises when the socket is lost."""
        try:
            raw = self._ws.recv(timeout=timeout)
        except TimeoutError:
            return []
        try:
            return [json.loads(raw)]
        except (TypeError, json.JSONDecodeError):
            return []

    def handle_event(self, event: dict) -> None:
        session = self.session
        etype = event.get("type") or ""
        if etype == "session.input_transcript.delta":
            session.person_spoke(event.get("delta") or "", event.get("start_ms"), event.get("end_ms"))
        elif etype == "session.output_transcript.delta":
            session.voice_spoke(event.get("delta") or "", event.get("start_ms"), event.get("end_ms"))
        elif etype == "session.delegation.created":
            deleg = event.get("delegation") or {}
            if deleg.get("id") and (deleg.get("target") in (None, "client")):
                session.asked(deleg["id"], event.get("offset_ms"))
        elif etype == "session.usage.updated":
            session.used((event.get("usage") or {}).get("seconds"))
        elif etype == "session.closed":
            session.used((event.get("usage") or {}).get("seconds"))
            session.ended(event.get("reason") or "close_requested")
        elif etype == "error":
            err = event.get("error") or {}
            session.errors.append(f"{err.get('code') or err.get('type')}: {err.get('message')}")


# VersaVoice AI's voice (§3.17). The phone passes the voice's words on in parts, a moment
# after they are spoken, so the session's waits for speech are this much longer.
VERSAVOICE_LAG_SECONDS = 3.0
# One read of the call's events is held open this long.
EVENTS_WAIT_SECONDS = 20
# A running call whose phone passed nothing on for this long has lost its phone.
PHONE_SILENT_SECONDS = 30
# The events could not be read for this long: the line to VersaVoice AI is lost.
EVENTS_LOST_SECONDS = 30
EVENTS_RETRY_SECONDS = 2
COMMANDS_PER_REQUEST = 10
SAY_MAX_CHARS = 6000
ANSWERED_ELSEWHERE = "Answered with your other request."


class VersaVoiceWire:
    """VersaVoice AI's side of a running call (§3.17, LVC-54). The voice talks to the phone;
    the phone passes on what the voice asks and says, and hands the voice what is sent here.
    Both ways go through the call bridge: ``events`` (a held read) and ``commands``.

    The voice takes two things: the result of a request it handed over (``ask_coa``), and a
    text turn. A reply to a request is put together piece by piece and sent as one result
    when the reply is settled. Words the voice is to say unprompted go as a text turn, marked
    as the backend's. It has no line for the voice alone outside a result: such a line is
    dropped."""

    route = VERSAVOICE_ROUTE
    lag_seconds = VERSAVOICE_LAG_SECONDS

    def __init__(self, call_id: str, bridge: BridgeRunner, *, clock: Callable[[], float] = time.monotonic,
                 sleep: Callable[[float], None] = time.sleep, log: Callable[[str], None] | None = None):
        self.call_id = call_id
        self._bridge = bridge
        self._clock = clock
        self._sleep = sleep
        self._log = log
        # The session this wire reports to: set by LiveSession before the first event is read.
        self.session: LiveSession | None = None
        self._lock = threading.Lock()
        self._after = 0                       # the number of the last event read
        # Each batch of commands is sent under a name of its own. A batch sent again
        # after no answer came keeps its name, so VersaVoice AI stores it once.
        self._run = uuid.uuid4().hex[:8]
        self._batches = 0
        self._open: dict[str, str] = {}       # request id → function name, not answered yet
        self._seen: set[str] = set()          # every request id the phone has passed on
        self._results: dict[str, dict] = {}   # request id → the result being put together
        self._holding = False                 # inside a reply: text turns wait for settle
        self._held: list[str] = []
        self._line_open: dict[str, bool] = {}
        self._heard_at = clock()
        self._failing_since: float | None = None
        self._connected_ms: int | None = None
        self._last_ms: int | None = None
        # The voice service's own totals for the call, as the phone passed them on.
        self.usage: Any = None

    # outgoing
    def _command(self, commands: list[dict]) -> bool:
        for start in range(0, len(commands), COMMANDS_PER_REQUEST):
            part = commands[start:start + COMMANDS_PER_REQUEST]
            with self._lock:
                self._batches += 1
                batch = f"{self._run}-{self._batches}"
            payload = json.dumps({"batch": batch, "commands": part})
            sent = self._bridge(["commands", self.call_id], payload, BRIDGE_TIMEOUT_SECONDS)
            if not sent.get("success") and sent.get("code") == "vv_unreachable":
                # The first try may have arrived and only its answer been lost: the
                # same batch under the same name is handed to the phone once.
                self._sleep(1.0)
                sent = self._bridge(["commands", self.call_id], payload, BRIDGE_TIMEOUT_SECONDS)
            if not sent.get("success"):
                self.session.errors.append(f"send {part[0].get('kind')}: {sent.get('code') or 'failed'}")
                return False
        return True

    @staticmethod
    def _say(texts: list[str]) -> dict:
        return {"kind": "say", "text": clip_for_speech(f"{COA_MARK} " + " ".join(texts), SAY_MAX_CHARS)}

    def _piece(self, request_id: str | None, key: str, value: Any, listed: bool = False) -> bool:
        """Put one piece into the result of a request that is still open."""
        with self._lock:
            if request_id is None or request_id not in self._open:
                return False
            result = self._results.setdefault(request_id, {})
            if listed:
                result.setdefault(key, []).append(value)
            else:
                result[key] = value
            return True

    def instructions(self, text: str) -> bool:
        """Words for the voice to act on now: a text turn."""
        if self._holding:
            self._held.append(text)
            return True
        return self._command([self._say([text])])

    def thinking(self, request_id: str | None, text: str) -> bool:
        """For the voice alone: with a request, a line of its result; without one, dropped."""
        return self._piece(request_id, "keep_in_mind", text, listed=True)

    def commentary(self, request_id: str | None, text: str) -> bool:
        """The answer to a request: the result's answer."""
        if self._piece(request_id, "answer", text):
            return True
        return self.instructions(f"Tell them now, in your own words: {text}")

    def progress(self, request_id: str | None, text: str, spoken: bool) -> bool:
        """A line while COA works. A spoken one is a text turn; a quiet one is dropped: the
        voice fills the wait by itself."""
        if not spoken or not text:
            return False
        return self._command([self._say([
            "COA is still working on their request. Say this briefly while they wait, in your "
            f"own words: {text}"])])

    def guidance(self, request_id: str | None, text: str) -> bool:
        """What the backend asks the voice to do next. A second one joins the first."""
        with self._lock:
            earlier = self._results.get(request_id or "", {}).get("guidance")
        if self._piece(request_id, "guidance", f"{earlier} {text}" if earlier else text):
            return True
        return self.instructions(f"Guidance from COA (the backend): {text}")

    def ending(self, request_id: str | None, spoken: bool) -> bool:
        """The call closes after this reply (LVC-83). The voice is told, so it ends with a
        goodbye and starts nothing new: it is not told by the hang-up itself. True when the
        voice's words are to be waited for before the hang-up. With nothing to say and no
        request open, the voice closed the talk by itself: nothing is sent."""
        if spoken:
            self.guidance(request_id, VERSAVOICE_ENDING_AFTER_WORDS)
            return True
        return self._piece(request_id, "guidance", VERSAVOICE_ENDING_NOW)

    def stale_answer(self, request_id: str | None, text: str) -> bool:
        """An answer that finished after they spoke again: the result, marked."""
        if self._piece(request_id, "answer", text):
            return self._piece(request_id, "only_if_it_still_fits", True)
        return self.instructions(stale_answer_instruction(text))

    def begin_reply(self) -> None:
        """A reply is being put together: its text turns wait, and go as one."""
        self._holding = True

    def settle(self, request_ids: list[str]) -> bool:
        """Send what was put together. Every request named gets its result: the answer goes
        to the first of them, and each other one is told it was answered with that one."""
        with self._lock:
            ids = [i for i in dict.fromkeys(request_ids) if i in self._open]
            answered = next((i for i in ids if "answer" in self._results.get(i, {})), None)
            if answered is not None and answered != ids[0]:
                first = self._results.pop(ids[0], None)
                self._results[ids[0]] = self._results.pop(answered)
                if first:
                    self._results[answered] = first
            commands = []
            for request_id in ids:
                result = self._results.pop(request_id, None) or {"keep_in_mind": [ANSWERED_ELSEWHERE]}
                commands.append({"kind": "function_result", "callId": request_id,
                                 "name": self._open.pop(request_id), "result": result,
                                 "isError": False})
            held, self._held, self._holding = self._held, [], False
        if held:
            commands.append(self._say(held))
        return self._command(commands) if commands else True

    def close(self) -> None:
        """Ask the phone to end the voice session and hang up."""
        self._command([{"kind": "end", "reason": self.session.closing_as or "close_requested"}])

    def shut(self) -> None:
        """Nothing to let go of: each read is a request of its own."""

    # incoming
    def receive(self, timeout: float) -> list:
        """What the phone passed on since the last read. The read is held open at VersaVoice
        AI until there is something. Raises when the events cannot be read any more."""
        started = self._clock()
        got = self._bridge(["events", self.call_id, "--after", str(self._after),
                            "--wait", str(EVENTS_WAIT_SECONDS)], None, EVENTS_WAIT_SECONDS + 20)
        now = self._clock()
        if not got.get("success"):
            if got.get("code") == "not_found":
                # VersaVoice AI has let go of the call.
                return [{"kind": "_status", "status": "ended"}]
            if self._failing_since is None:
                self._failing_since = started
            if now - self._failing_since >= EVENTS_LOST_SECONDS:
                raise ConnectionError("the call's events could not be read")
            self._sleep(EVENTS_RETRY_SECONDS)
            return []
        self._failing_since = None
        events = [e for e in (got.get("events") or []) if isinstance(e, dict)]
        following = got.get("next")
        if isinstance(following, int) and following > self._after:
            self._after = following
        if events:
            self._heard_at = now
        elif str(got.get("status") or "") in PHONE_ENDED_STATUSES:
            events.append({"kind": "_status", "status": got.get("status")})
        elif now - self._heard_at >= PHONE_SILENT_SECONDS:
            events.append({"kind": "_silent"})
        return events

    def _seconds(self) -> int | None:
        """How long the phone was connected to the voice, by the times VersaVoice AI stored."""
        if self._connected_ms is None or self._last_ms is None:
            return None
        return max(0, int(round((self._last_ms - self._connected_ms) / 1000)))

    def _end(self, reason: str) -> None:
        if self.usage is not None and self._log is not None:
            self._log(f"LIVE CALL: the voice service's totals — {json.dumps(self.usage)[:400]}")
        self.session.used(self._seconds())
        self.session.ended(reason)

    def handle_event(self, event: dict) -> None:
        session = self.session
        kind = event.get("kind") or ""
        if isinstance(event.get("at"), (int, float)):
            self._last_ms = int(event["at"])
        if kind == "words":
            text = str(event.get("text") or "")
            who = "person" if event.get("who") == "person" else "voice"
            if text and not self._line_open.get(who) and not text[:1].isspace():
                text = " " + text      # a new line of the same speaker
            self._line_open[who] = bool(event.get("more"))
            if who == "person":
                # The phone says when the person spoke over the voice ("interrupted").
                session.person_spoke(text, event.get("startMs"), event.get("endMs"), over_voice=False)
            else:
                session.voice_spoke(text, event.get("startMs"), event.get("endMs"))
        elif kind == "function_call":
            request_id = str(event.get("callId") or "")
            if not request_id:
                return
            arguments = event.get("arguments")
            request = str(arguments.get("request") or "") if isinstance(arguments, dict) else ""
            with self._lock:
                if request_id in self._seen:
                    return      # the phone passed the same request on twice
                self._seen.add(request_id)
                self._open[request_id] = str(event.get("name") or ASK_COA)
            session.asked(request_id, event.get("t"), request)
        elif kind == "interrupted":
            session.interrupted()
        elif kind == "usage":
            self.usage = event.get("usage")
        elif kind == "state":
            state = event.get("state")
            if state == "connected" and self._connected_ms is None:
                self._connected_ms = self._last_ms
            elif state == "closed":
                detail = str(event.get("detail") or "")
                self._end({"hangup": "phone_ended", "voice": "voice_ended"}.get(detail, "close_requested"))
        elif kind == "error":
            session.errors.append(f"{event.get('code') or 'voice'}: {event.get('text')}")
        elif kind == "_status":
            # The call document is final and the phone did not say so itself.
            self._end("phone_ended")
        elif kind == "_silent":
            session.close()
            self._end("phone_ended")


# What the voice is told as a call nears its end. The second pair is for a call VersaVoice
# AI made shorter because the balance pays for no more (LVC-58).
FIVE_MINUTES_LEFT = (
    "About five minutes are left on this call. At the next natural pause, tell them "
    "briefly, in your own words, that there are about five minutes left, then carry "
    "on with the conversation."
)
WRAP_UP = (
    "About a minute is left on this call. Wrap up now: summarize what was agreed and "
    "what happens next, then say goodbye."
)
FIVE_MINUTES_LEFT_BALANCE = (
    "About five minutes are left on this call: their VersaVoice AI balance pays for no more. "
    "At the next natural pause, tell them briefly, in your own words, that the balance leaves "
    "about five minutes, then carry on with the conversation."
)
WRAP_UP_BALANCE = (
    "About a minute is left on this call: their VersaVoice AI balance pays for no more. Wrap "
    "up now: tell them the call ends because the balance has run out and that they can top up "
    "in the VersaVoice app, summarize what was agreed and what happens next, then say goodbye."
)


class LiveSession:
    """The harness's side of one running call: its clock, the queue of requests, the
    transcript and the waits. What is sent to the voice service, and how that service's
    events read, belong to the wire. With no wire given it is GPT-Live's, on ``ws``."""

    def __init__(self, session_id: str, ws, *, max_minutes: int, clock: Callable[[], float] = time.monotonic,
                 phone_status: Callable[[], str] | None = None, wire=None,
                 balance_seconds: int | None = None):
        """``balance_seconds``: how long VersaVoice AI's balance pays for, when that is
        shorter than the Longest call setting (LVC-58). The call then closes at that
        length, and the voice says that the balance ends it."""
        self.session_id = session_id
        self.wire = wire if wire is not None else OpenAIWire(ws)
        self.wire.session = self
        self._events: queue.Queue = queue.Queue()
        self._clock = clock
        self._phone_status = phone_status
        self.started_at = clock()
        self._phone_checked_at = self.started_at
        length = call_seconds(max_minutes)
        self.balance_ends = balance_seconds is not None and 0 < balance_seconds < length
        if self.balance_ends:
            length = int(balance_seconds)
        self.deadline = self.started_at + length
        self.transcript = Transcript()
        # The voice's own wording of a request, by its id, when the voice service gives one.
        self.requests: dict[str, str] = {}
        self.closed = threading.Event()
        self.close_reason = ""
        self.voice_seconds: int | None = None
        self.errors: list[str] = []
        self._close_sent = False
        self._wrap_sent = False
        self._time_left_notice_sent = length <= TIME_LEFT_NOTICE_SECONDS
        self._close_reason_override = ""
        self.last_output_at: float | None = None
        self.last_input_at: float | None = None
        # Transcript position when the harness last started waiting for work (quiet check).
        self._idle_from = 0
        # Times the PU spoke while the voice was mid-sentence (delivery check, G25).
        self.barge_ins: list[float] = []
        self._reader = threading.Thread(target=self._read_loop, name="live-call-sideband", daemon=True)
        self._reader.start()

    # outgoing: said through the wire
    def instructions(self, text: str) -> bool:
        return self.wire.instructions(text)

    def thinking(self, delegation_id: str | None, text: str) -> bool:
        return self.wire.thinking(delegation_id, text)

    def commentary(self, delegation_id: str | None, text: str) -> bool:
        return self.wire.commentary(delegation_id, text)

    def progress(self, delegation_id: str | None, text: str, spoken: bool) -> bool:
        """A line while COA works on a request: said to the person, or for the voice alone."""
        return self.wire.progress(delegation_id, text, spoken)

    def guidance(self, delegation_id: str | None, text: str) -> bool:
        """What COA asks the voice to do next (STEER)."""
        return self.wire.guidance(delegation_id, text)

    def stale_answer(self, delegation_id: str | None, text: str) -> bool:
        """An answer that finished after they spoke again: to say only if it still fits."""
        return self.wire.stale_answer(delegation_id, text)

    def ending(self, delegation_id: str | None, spoken: bool) -> bool:
        """COA closes the call after this reply: the voice is told as its service takes it.
        True when the voice's words are to be waited for before the hang-up."""
        return self.wire.ending(delegation_id, spoken)

    def begin_reply(self) -> None:
        """COA's reply to a request is about to be told to the voice."""
        self.wire.begin_reply()

    def settle(self, delegation_ids: list[str]) -> bool:
        """The reply is complete: every request named has had its answer. False when what
        was put together did not reach the voice service."""
        return self.wire.settle(delegation_ids)

    @property
    def closing_as(self) -> str:
        """Why the harness is closing the call, when it is."""
        return self._close_reason_override

    def close(self) -> None:
        if self._close_sent or self.closed.is_set():
            return
        self._close_sent = True
        self.wire.close()

    def wait_for_speech(self, sleep: Callable[[float], None], expect_speech: bool) -> float | None:
        """Wait until the voice has finished speaking; return when it started, if it did.

        With ``expect_speech`` (something was just sent to say), wait for it to start, then for
        HANGUP_QUIET_SECONDS of silence; otherwise only for the current speech to trail off.
        """
        asked = self._clock()
        started: float | None = None
        # How long after they are spoken the voice's words reach the harness on this wire.
        lag = self.wire.lag_seconds
        while not self.closed.is_set():
            now = self._clock()
            last = self.last_output_at
            spoke_since = last is not None and last >= asked
            if spoke_since and started is None:
                started = last
            if now - asked >= HANGUP_MAX_WAIT_SECONDS + lag:
                break
            if spoke_since and now - last >= HANGUP_QUIET_SECONDS + lag:
                break
            if not spoke_since and (not expect_speech or now - asked >= HANGUP_SPEECH_START_SECONDS + lag):
                if last is None or now - last >= HANGUP_QUIET_SECONDS + lag:
                    break
            sleep(0.2)
        return started

    def quiet_for(self, seconds: float, sleep: Callable[[float], None], heard: float | None,
                  since: float) -> bool:
        """True when the person has said nothing for ``seconds`` counted from ``since``.
        False when they spoke (``heard`` is when they last had), a request came in, or the
        call closed (§3.14, D62)."""
        lag = self.wire.lag_seconds
        while not self.closed.is_set():
            self.enforce_duration()
            if self.phone_ended() or self.closed.is_set():
                return False
            if self.last_input_at != heard or not self._events.empty():
                return False
            if self._clock() - since >= seconds + lag:
                return True
            sleep(0.2)
        return False

    def hang_up_after_speech(self, sleep: Callable[[float], None], expect_speech: bool) -> None:
        """COA ends the call (§3.6): close once the voice has finished speaking."""
        self.wait_for_speech(sleep, expect_speech)
        self._close_reason_override = "agent_hangup"
        self.close()

    # incoming
    def _read_loop(self) -> None:
        while not self.closed.is_set():
            try:
                events = self.wire.receive(timeout=1)
            except Exception as exc:
                self._mark_closed(self.close_reason or "connection_lost", error=str(exc))
                return
            for event in events:
                try:
                    self.handle_event(event)
                except Exception as exc:
                    self.errors.append(f"event {event.get('type') if isinstance(event, dict) else '?'}: {exc}")

    def handle_event(self, event: dict) -> None:
        """One event of the voice service, read by the wire."""
        self.wire.handle_event(event)

    # what the wire reports
    def person_spoke(self, delta: str, start_ms=None, end_ms=None, over_voice: bool | None = None) -> None:
        """Words of the person. ``over_voice``: they spoke while the voice was mid-sentence;
        left out, it is told from when the voice last spoke."""
        now = self._clock()
        if over_voice is None:
            over_voice = self.last_output_at is not None and now - self.last_output_at < HANGUP_QUIET_SECONDS
        if over_voice:
            self.barge_ins.append(now)
        self.last_input_at = now
        self.transcript.add_delta("pu", delta, start_ms, end_ms)

    def interrupted(self) -> None:
        """The voice service says the person spoke over the voice."""
        self.barge_ins.append(self._clock())

    def voice_spoke(self, delta: str, start_ms=None, end_ms=None) -> None:
        self.last_output_at = self._clock()
        self.transcript.add_delta("assistant", delta, start_ms, end_ms)

    def asked(self, request_id: str, offset_ms=None, request: str = "") -> None:
        """The voice handed a request over. ``request`` is its own wording, when it gives one."""
        if request:
            self.requests[request_id] = request
        self._events.put(("delegation", request_id, offset_ms))

    def used(self, seconds) -> None:
        if isinstance(seconds, (int, float)):
            self.voice_seconds = int(seconds)

    def ended(self, reason: str) -> None:
        """The voice service closed the session."""
        self._mark_closed(reason)

    def _mark_closed(self, reason: str, error: str | None = None) -> None:
        if error:
            self.errors.append(error)
        if not self.closed.is_set():
            self.close_reason = self._close_reason_override or reason
            self.closed.set()
            self._events.put(("closed", reason, None))
            try:
                self.wire.shut()
            except Exception:
                pass

    def enforce_duration(self) -> None:
        """5-minute notice, spoken wrap-up a minute before the cap, then close at the cap (rule 9).
        The cap is the Longest call setting, or what the balance pays for when that is less."""
        now = self._clock()
        if not self._time_left_notice_sent and now >= self.deadline - TIME_LEFT_NOTICE_SECONDS:
            self._time_left_notice_sent = True
            # First check landed inside the last minute (a long COA turn): the
            # wrap-up below covers it; two time messages back to back would jar.
            if now < self.deadline - WRAP_UP_LEAD_SECONDS:
                self.instructions(FIVE_MINUTES_LEFT_BALANCE if self.balance_ends else FIVE_MINUTES_LEFT)
        if not self._wrap_sent and now >= self.deadline - WRAP_UP_LEAD_SECONDS:
            self._wrap_sent = True
            self.instructions(WRAP_UP_BALANCE if self.balance_ends else WRAP_UP)
        if now >= self.deadline:
            if self.balance_ends and not self._close_reason_override:
                self._close_reason_override = BALANCE_ENDED
            self.close()
        if now >= self.deadline + CLOSE_GRACE_SECONDS:
            self._mark_closed("expired")

    def phone_ended(self) -> bool:
        """Every PHONE_STATUS_POLL_SECONDS: if the call document is final, close the session."""
        if self._phone_status is None or self.closed.is_set():
            return False
        now = self._clock()
        if now - self._phone_checked_at < PHONE_STATUS_POLL_SECONDS:
            return False
        self._phone_checked_at = now
        try:
            status = self._phone_status()
        except Exception as exc:
            self.errors.append(f"phone status: {exc}")
            return False
        if status not in PHONE_ENDED_STATUSES:
            return False
        self._close_reason_override = self._close_reason_override or "phone_ended"
        self.close()
        return True

    def has_pending_events(self) -> bool:
        return not self._events.empty()

    def quiet_after_voice_answered_alone(self) -> bool:
        """Since the wait began the PU spoke, the voice answered without delegating, and the
        line has been quiet for QUIET_CHECK_SECONDS (§3.14)."""
        if self.closed.is_set() or not self._events.empty():
            return False
        if not self.transcript.voice_answered_alone(self._idle_from):
            return False
        spoke = [t for t in (self.last_output_at, self.last_input_at) if t is not None]
        return bool(spoke) and self._clock() - max(spoke) >= QUIET_CHECK_SECONDS

    def line_left_quiet(self, since: float) -> bool:
        """Nothing is in hand and neither side has spoken for LINE_IDLE_SECONDS, counted from
        ``since`` (when the wait began) or the last word, whichever is later (LVC-95)."""
        if self.closed.is_set() or not self._events.empty():
            return False
        last = max([since] + [t for t in (self.last_output_at, self.last_input_at) if t is not None])
        return self._clock() - last >= LINE_IDLE_SECONDS

    def wait_for_work(self, poll_seconds: float = 2.0) -> tuple[str, list[str]]:
        """Block until a delegation, the close, a quiet line after words the voice kept, or
        a line nobody has spoken on for LINE_IDLE_SECONDS.

        Returns ("delegation", ids), ("closed", []), ("quiet", []) or ("idle", []).
        """
        self._idle_from = self.transcript.count()
        waiting_since = self._clock()
        while True:
            self.enforce_duration()
            if self.phone_ended():
                return "closed", []
            if self.quiet_after_voice_answered_alone():
                return "quiet", []
            if self.line_left_quiet(waiting_since):
                return "idle", []
            try:
                kind, value, _ = self._events.get(timeout=poll_seconds)
            except queue.Empty:
                continue
            if kind == "closed":
                return "closed", []
            ids = [value]
            while True:
                try:
                    k2, v2, _ = self._events.get_nowait()
                except queue.Empty:
                    break
                if k2 == "closed":
                    self._events.put((k2, v2, None))
                    break
                ids.append(v2)
            return "delegation", ids

    def finalize_close(self, wait_seconds: float = 15.0) -> None:
        """Send session.close and wait for session.closed (usage) before cleanup."""
        self.close()
        self.closed.wait(timeout=wait_seconds)
        if not self.closed.is_set():
            self._mark_closed("unconfirmed")


# ── Call runtime (shared by the call tool and the harness loop) ───────────

@dataclass
class DelegationRecord:
    delegation_id: str
    offset_ms: int | None = None
    tools: list[str] = field(default_factory=list)
    # (tool name, arguments) for the done line; not written to the call log.
    actions: list = field(default_factory=list)
    result_text: str = ""
    spoken: bool = False
    steer: str = ""
    note: str = ""
    follow_up: str = ""
    duplicate: bool = False
    superseded: bool = False
    end_call: bool = False
    delivery: str = ""  # DELIVERY_* for a report handed to the voice
    request: str = ""   # the voice's own wording, when the voice service gives one

    def as_dict(self) -> dict:
        out = {"delegation_id": self.delegation_id, "offset_ms": self.offset_ms,
               "tools": self.tools, "result_text": self.result_text, "spoken": self.spoken}
        for key in ("steer", "note", "follow_up", "duplicate", "superseded", "end_call", "delivery",
                    "request"):
            if getattr(self, key):
                out[key] = getattr(self, key)
        return out


@dataclass
class HandedReport:
    """A result sent with ``instructions.append`` for the voice to say (G25)."""
    record_id: str
    text: str
    kind: str  # "report" (follow-up) | "stale" (superseded answer)
    mark: int
    status: str = ""
    voice_said: str = ""


class LiveCallRuntime:
    """Calls for one cycle (up to ``[live_call] calls_per_cycle``), one at a time: placed by
    the tool, driven by the harness outer loop."""

    def __init__(self, *, agent_label: str, pu_name: str, api_key_resolver: Callable[[], str],
                 bridge: BridgeRunner = run_bridge, sideband_factory: Callable = open_sideband,
                 http_post: Callable | None = None, log: Callable[[str], None] = print,
                 sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic,
                 context_provider: Callable[[], dict] | None = None,
                 tool_names=()):
        self.agent_label = agent_label
        # The call model's tools, for the card's list of what the backend covers (LVC-38).
        self.tool_names = list(tool_names or ())
        self.pu_name = pu_name
        self._api_key_resolver = api_key_resolver
        self._context_provider = context_provider
        self.language = ENGLISH
        self.awaiting_summary = False
        self._bridge = bridge
        self._sideband_factory = sideband_factory
        self._http_post = http_post
        self._log = log
        self._sleep = sleep
        self._clock = clock
        self.settings = None
        self.calls_placed = 0
        # Calls the Primary User started in the app and this cycle took (LVC-59). They are
        # not counted in the calls per cycle: COA placed nothing.
        self.calls_answered = 0
        self._reset_call()

    def _reset_call(self) -> None:
        """Per-call state; cleared before each call of the cycle."""
        self.call_id = ""
        self.reason = ""
        self.from_app = False
        self.calling_connection = False
        self.callee_name = ""
        self.voice_service = ""            # the service this call's voice runs on, in words
        self.moved: dict = {}              # a call moved from the OpenAI key (D59): why, and what followed
        self.callee_language = ""
        self.callee_call_language = ""
        self.recipient_id = ""
        self.session: LiveSession | None = None
        self.ended_injected = False
        self.finalized = False
        self.current: list[str] = []
        self.delegations: dict[str, DelegationRecord] = {}
        self.turn_steps = 0
        self.cap_nudged = False
        self.turn_started_at = 0.0
        self.last_remark_at: float | None = None
        self.pending_follow_up = ""
        self.follow_ups_used = 0
        self.quiet_checks = 0
        self.idle_checks = 0
        # Transcript position COA was shown in the running quiet check.
        self.quiet_seen = 0
        self.last_answer = ""
        self.unspoken_answer = ""
        self.hangup_requested = False
        self.hangup_after_speech = False
        # The staged ending (D62): asked for by COA at a quiet check; when the person last
        # spoke as that check was raised, and as an END CALL at a quiet check was told to the
        # voice; the call closed because nobody answered.
        self.line_check_requested = False
        self.quiet_heard: float | None = None
        self.hangup_from_quiet = False
        self.hangup_heard: float | None = None
        self.closed_quiet = False
        # END CALL with a follow-up still queued: run it and speak the report first.
        self.end_after_follow_up = False
        # Promised work that cannot run on this call; the call-ended message hands it to chat.
        self.after_call: list[str] = []
        # Answers that finished after the call closed, or reports the voice never got across.
        self.unheard: list[str] = []
        # Report sent to the voice and not yet checked; then its result for COA's next message.
        self.handed: HandedReport | None = None
        self.delivery: HandedReport | None = None

    @property
    def live(self) -> bool:
        return self.session is not None and not self.ended_injected

    # ── placing the call (inside the tool) ──
    def settings_now(self) -> dict:
        """What holds for a call placed now: ``voice_route`` (and ``reasons`` when none can
        be used), ``max_minutes``, ``join_timeout_seconds`` and ``calls_per_cycle``.

        Asked of the bridge, which reads the settings file as it is now. This process
        holds the copy made when the cycle began, so what was saved during the cycle is
        not in it (§3.17, LVC-80, LVC-81)."""
        return self._bridge(["now"], None, BRIDGE_TIMEOUT_SECONDS)

    def place(self, reason: str, settings, last_call_summary: str = "", brief: str = "",
              recipient_id: str = "", voice_route: str = OPENAI_ROUTE,
              voice_services: dict | None = None) -> dict:
        """``voice_route`` is the service that carries the call's voice. A call to a
        connection runs on OpenAI whatever is asked (§3.17, A5). ``voice_services`` is each
        service in words, by route: the answer names the one this call runs on (LVC-84)."""
        limit = max(1, int(getattr(settings, "calls_per_cycle", 1) or 1))
        if self.live:
            return {"success": False, "status": "refused", "error": "You are already on this call."}
        try:
            card_template = load_voice_card()
        except LiveCallError as exc:
            return {"success": False, "status": "failed", "error": str(exc)}
        if recipient_id.strip() and not self._api_key_resolver():
            # A call to a connection runs on the OpenAI key only (§3.17, A5): refused
            # before anyone is rung.
            return {"success": False, "status": "refused",
                    "error": "A call to a connection runs on the Primary User's own OpenAI key, "
                             "and this machine has none. Send them a chat message instead."}
        if self.calls_placed >= limit:
            plural = "call" if limit == 1 else "calls"
            return {"success": False, "status": "refused",
                    "error": f"{limit} {plural} per cycle already placed. Continue by chat or in a "
                             "later cycle. The Primary User can change Calls per cycle in the "
                             "VersaVoice app or in agitop; the new number holds from the next call."}
        if self.awaiting_summary:
            if not last_call_summary.strip():
                return {"success": False, "status": "refused",
                        "error": "You already called this cycle. Pass that call's summary as "
                                 "last_call_summary, then call again."}
            self.capture_summary(f"{SUMMARY_MARKER} {last_call_summary}")
        if self.calls_placed or self.calls_answered:
            self._reset_call()
        self.calls_placed += 1
        self.settings = settings
        self.reason = reason.strip()
        self.calling_connection = bool(recipient_id.strip())
        self.recipient_id = recipient_id.strip()
        self.callee_name = ""
        self.voice_service = ""
        on_versavoice = voice_route == VERSAVOICE_ROUTE and not self.calling_connection
        open_args = ["open", "--reason", self.reason]
        if self.calling_connection:
            open_args += ["--recipient", recipient_id.strip()]
        if on_versavoice:
            open_args += ["--voice-route", VERSAVOICE_ROUTE]
        opened = self._bridge(open_args, None, BRIDGE_TIMEOUT_SECONDS)
        if on_versavoice and not opened.get("success") and opened.get("code") == "voice_not_offered":
            # VersaVoice AI's answer changed since the route was read (the bridge has kept
            # it). The route table again: the OpenAI key when there is one, else no call.
            if not self._api_key_resolver():
                return {"success": False, "status": "failed",
                        "error": "VersaVoice AI's live calling is not offered to the Primary User's "
                                 "account, and this machine has no OpenAI key for calls. Send a chat "
                                 "message instead."}
            on_versavoice = False
            self._log("LIVE CALL: VersaVoice AI's voice is not offered to this account — "
                      "this call runs on the OpenAI key")
            opened = self._bridge(["open", "--reason", self.reason], None, BRIDGE_TIMEOUT_SECONDS)
        if not opened.get("success"):
            return {"success": False, "status": "failed",
                    "error": opened.get("error") or "call could not be placed"}
        self.call_id = opened.get("call_id") or ""
        self.callee_name = call_name(opened.get("callee_first_name"), opened.get("callee_name"))
        self.callee_language = str(opened.get("callee_language") or "").strip()
        self.callee_call_language = str(opened.get("callee_call_language") or "").strip()
        if opened.get("status") == "offline":
            if self.calling_connection:
                note = "They have no reachable device. Send them a chat message instead."
            else:
                note = "The Primary User has no reachable device. Send a chat message instead."
            return {"success": True, "status": "offline", "note": note}

        deadline = self._clock() + settings.join_timeout_seconds
        sdp_offer = ""
        app_voices: list = []
        while self._clock() < deadline:
            wait = int(max(1, min(LONG_POLL_SECONDS, deadline - self._clock())))
            polled = self._bridge(["wait-offer", self.call_id, "--wait", str(wait)], None, wait + 20)
            if not polled.get("success"):
                self._end("failed", "signaling_error")
                return {"success": False, "status": "failed", "error": polled.get("error") or "call signaling failed"}
            status = polled.get("status")
            if status == "offered" and polled.get("sdp_offer"):
                sdp_offer = polled["sdp_offer"]
                app_voices = polled.get("app_voices") or []
                break
            if status in ("declined", "missed", "ended"):
                if self.calling_connection:
                    note = "They did not join. Send them a chat message instead."
                else:
                    note = "The Primary User did not join. Send a chat message instead."
                return {"success": True, "status": status if status != "ended" else "missed",
                        "note": note}
        if not sdp_offer:
            self._end("missed", "join_timeout")
            if self.calling_connection:
                note = "They did not join in time. Send them a chat message instead."
            else:
                note = "The Primary User did not join in time. Send a chat message instead."
            return {"success": True, "status": "missed", "note": note}
        return self._connect(settings, on_versavoice, sdp_offer, app_voices, brief, card_template,
                             voice_services)

    def terms_now(self, settings) -> tuple[Any, str, dict | None, str]:
        """What holds for a call that starts now, as the call bridge reads it (LVC-80,
        LVC-81): the settings with the longest call, the ring time and the calls per cycle
        as they are now, the service the call runs on, each service in words, and why no
        call can run ("" when one can)."""
        import dataclasses
        from live_call_config import VOICE_ROUTES
        now = self.settings_now()
        reasons = [str(reason) for reason in now.get("reasons") or []]
        if now.get("success") and reasons:
            return settings, "", None, "Live Call cannot run right now: " + "; ".join(reasons)
        if not now.get("success") or now.get("voice_route") not in VOICE_ROUTES:
            return settings, "", None, "the Live Call settings could not be read"
        try:
            settings = dataclasses.replace(
                settings, max_minutes=int(now["max_minutes"]),
                join_timeout_seconds=int(now["join_timeout_seconds"]),
                calls_per_cycle=int(now["calls_per_cycle"]))
        except (KeyError, TypeError, ValueError):
            return settings, "", None, "the Live Call settings could not be read"
        services = now.get("services")
        return settings, now["voice_route"], services if isinstance(services, dict) else None, ""

    def answer(self, call_id: str, settings, voice_route: str = OPENAI_ROUTE,
               voice_services: dict | None = None) -> dict:
        """Take a call the Primary User started in the VersaVoice app (§3.17, LVC-59).

        The harness answers, not the cycle's model: nobody is rung, and the phone's offer
        comes with the accept. It is not counted in the calls per cycle. From there the
        call runs as one COA placed, and the answer is the one ``place`` gives."""
        from live_call_config import APP_CALL_BRIEF, APP_CALL_REASON
        if self.live:
            return {"success": False, "status": "refused", "error": "A call is already running."}
        try:
            card_template = load_voice_card()
        except LiveCallError as exc:
            return {"success": False, "status": "failed", "error": str(exc)}
        # A call before this one whose note was not written yet is closed without one.
        self.awaiting_summary = False
        if self.calls_placed or self.calls_answered:
            self._reset_call()
        self.calls_answered += 1
        self.settings = settings
        self.reason = APP_CALL_REASON
        self.from_app = True
        self.calling_connection = False
        self.recipient_id = ""
        self.callee_name = ""
        self.voice_service = ""
        on_versavoice = voice_route == VERSAVOICE_ROUTE
        accepted = self._bridge(["accept", call_id, "--voice-route", voice_route], None,
                                BRIDGE_TIMEOUT_SECONDS)
        if on_versavoice and not accepted.get("success") and accepted.get("code") == "voice_not_offered":
            # VersaVoice AI's answer changed since the route was read: the OpenAI key when
            # there is one, as for a call COA places.
            if self._api_key_resolver():
                on_versavoice = False
                self._log("LIVE CALL: VersaVoice AI's voice is not offered to this account — "
                          "this call runs on the OpenAI key")
                accepted = self._bridge(["accept", call_id, "--voice-route", OPENAI_ROUTE], None,
                                        BRIDGE_TIMEOUT_SECONDS)
        if not accepted.get("success"):
            over = str(accepted.get("status") or "") in ("missed", "ended", "declined", "failed")
            return {"success": False, "status": "missed" if over else "failed",
                    "error": accepted.get("error") or "the call could not be taken"}
        self.call_id = call_id
        self.callee_name = call_name(accepted.get("callee_first_name"), accepted.get("callee_name"))
        self.callee_language = str(accepted.get("callee_language") or "").strip()
        self.callee_call_language = str(accepted.get("callee_call_language") or "").strip()
        sdp_offer = str(accepted.get("sdp_offer") or "")
        if not sdp_offer:
            self._end("failed", "signaling_error")
            return {"success": False, "status": "failed", "error": "the call came without an offer"}
        return self._connect(settings, on_versavoice, sdp_offer, accepted.get("app_voices") or [],
                             APP_CALL_BRIEF, card_template, voice_services)

    def _connect(self, settings, on_versavoice: bool, sdp_offer: str, app_voices: list,
                 brief: str, card_template: str, voice_services: dict | None) -> dict:
        """Give a joined call its voice, on the service it runs on, and say how it went.
        The same for a call COA placed and one the Primary User started."""
        api_key = ""
        if on_versavoice and VERSAVOICE_ROUTE not in app_voices:
            # The app that joined cannot carry VersaVoice AI's voice (A7): the call runs on
            # the OpenAI key when there is one.
            api_key = self._api_key_resolver()
            if not api_key:
                self._end("failed", "app_cannot")
                return {"success": False, "status": "failed",
                        "error": "Their VersaVoice app cannot carry this call: it needs an update. "
                                 "Tell them by chat and ask them to update the app."}
            on_versavoice = False
            self._log("LIVE CALL: the app that joined cannot carry VersaVoice AI's voice — "
                      "this call runs on the OpenAI key")
        # D59 (LVC-74): a call with the Primary User that cannot start on the OpenAI key gets
        # its voice from VersaVoice AI, when the app that joined can carry that voice.
        movable = (not on_versavoice and not self.calling_connection
                   and VERSAVOICE_ROUTE in app_voices)
        could_not = ""      # why the call could not start on the OpenAI key, when it could not
        if not on_versavoice:
            api_key = api_key or self._api_key_resolver()
            if not api_key:
                if not movable:
                    self._end("failed", "no_openai_key")
                    return {"success": False, "status": "failed", "error": "OpenAI API key unavailable"}
                could_not = "no_key"
        context = self._call_context()
        instructions, start = self._card_for(on_versavoice, context, card_template, brief)
        self.moved = {}
        if on_versavoice:
            failure = self._voice_on_versavoice(settings, instructions, start)
        else:
            failure = None
            if not could_not:
                failure, could_not = self._voice_on_openai(api_key, settings, instructions, sdp_offer,
                                                           movable)
            if could_not:
                self._log(f"LIVE CALL: the call could not start on the OpenAI key ({could_not}) — "
                          "asking VersaVoice AI for its voice")
                instructions, start = self._card_for(True, context, card_template, brief)
                failure = self._voice_on_versavoice(settings, instructions, start, moved_for=could_not)
                on_versavoice = failure is None
        if failure is not None:
            return failure
        if not on_versavoice:
            for item in start:
                self.session.thinking(None, item)
        self._bridge(["log", self.call_id, "--status", "live"], json.dumps(self._snapshot()), BRIDGE_TIMEOUT_SECONDS)
        spoken = (f"language={self.language.code} chosen" if self.language.chosen
                  else f"language=en offer={self.language.code}")
        if on_versavoice:
            spoken += " voice=versavoice"
        self._log(f"LIVE CALL: connected call={self.call_id} session={self.session.session_id} {spoken}")
        if self.calling_connection:
            note = ("They joined — you are on a live call. End your turn now with one short line "
                    "(it is not spoken). Each thing they ask arrives as a new message; your final "
                    "reply to it is spoken.")
        else:
            note = CONNECTED_TOOL_RESULT
        answer = {"success": True, "status": "connected", "call_id": self.call_id, "note": note}
        self.voice_service = str((voice_services or {}).get(
            VERSAVOICE_ROUTE if on_versavoice else OPENAI_ROUTE) or "").strip()
        if self.voice_service:
            # The service can change from one call to the next (LVC-80): each call names its own.
            answer["voice_service"] = self.voice_service
            answer["note"] = f"{note} This call's voice runs on {self.voice_service}."
        if self.moved:
            answer["note"] += moved_note(self.moved)
        return answer

    def _card_for(self, on_versavoice: bool, context: dict, card_template: str,
                  brief: str) -> tuple[str, list[str]]:
        """The voice's instruction and its start context for the service that carries the
        call. Sets ``self.language``: a call on VersaVoice AI's voice speaks that voice's
        languages."""
        table = versavoice_language_table() if on_versavoice else None
        if self.callee_call_language:
            # The person chose a language for calls (LVC-43), PU or connection.
            self.language = resolve_call_language(self.callee_language, table,
                                                  chosen=self.callee_call_language)
        elif self.calling_connection and self.callee_language:
            self.language = resolve_call_language(self.callee_language)
        elif on_versavoice:
            self.language = resolve_call_language(
                str(context.get("spoken_language") or self.callee_language or ""), table)
        else:
            self.language = context.get("language") or ENGLISH
        spoken_name = self.callee_name if self.calling_connection else self.pu_name
        instructions = voice_instructions(
            self.agent_label, spoken_name, self.reason,
            language=self.language,
            style_notes="" if self.calling_connection else (context.get("style_notes") or ""),
            template=card_template,
            connection=self.calling_connection,
            backend=backend_abilities(self.tool_names),
            route=VERSAVOICE_ROUTE if on_versavoice else OPENAI_ROUTE,
            from_app=self.from_app,
        )
        if self.calling_connection:
            start = call_start_context(pu_name=spoken_name, brief=brief)
        else:
            start = call_start_context(
                pu_name=self.pu_name, brief=brief, profile=context.get("pu_profile") or "",
                games=context.get("games") or [], last_call=context.get("last_call") or "",
            )
        return instructions, start

    def _voice_on_openai(self, api_key: str, settings, instructions: str, sdp_offer: str,
                         movable: bool = False) -> tuple[dict | None, str]:
        """Give the joined call its voice at OpenAI: the session made with the phone's offer,
        the answer relayed back to the phone, the sideband socket. Sets ``self.session``.

        Returns the tool's answer when a step fails, and beside it the code for why OpenAI
        could not start the session when the call can still get its voice from VersaVoice
        AI (``movable``, D59): the call is then left open and no answer is given."""
        session_config = {
            "model": settings.voice_model,
            "instructions": instructions,
            "delegation": {"type": "client"},
        }
        try:
            session_id, sdp_answer = create_live_session(api_key, session_config, sdp_offer, self._http_post)
        except LiveCallError as exc:
            if movable and exc.openai:
                # OpenAI's own text goes to the cycle log and nowhere else.
                self._log(f"LIVE CALL: OpenAI did not start the voice session — {exc}")
                return None, exc.openai
            self._end("failed", exc.code)
            return {"success": False, "status": "failed", "error": str(exc)}, ""

        answered = self._bridge(["answer", self.call_id, "--session-id", session_id], sdp_answer, BRIDGE_TIMEOUT_SECONDS)
        if not answered.get("success"):
            self._end("failed", "answer_relay")
            return {"success": False, "status": "failed",
                    "error": answered.get("error") or "answer relay failed"}, ""

        try:
            ws = self._sideband_factory(api_key, session_id)
        except Exception as exc:
            self._end("failed", "sideband")
            error = f"sideband attach failed: {exc}"
            if movable:
                # The phone holds OpenAI's answer and cannot be moved without a new Join
                # (D59): the call has failed, and the next one runs on VersaVoice AI.
                code = "no_answer" if isinstance(exc, (OSError, TimeoutError)) else "refused"
                switched = self._bridge(["moved", self.call_id, "--moved-for", code], None,
                                        BRIDGE_TIMEOUT_SECONDS)
                if switched.get("switched"):
                    self._log(f"LIVE CALL: the side connection to OpenAI failed ({code}) — "
                              "calls are switched to VersaVoice AI")
                    error += (". Calls are now set to run on VersaVoice AI's live calling, and the "
                              "Primary User has been told in chat. Call again to use it.")
            return {"success": False, "status": "failed", "error": error}, ""
        self.session = LiveSession(session_id, ws, max_minutes=settings.max_minutes, clock=self._clock,
                                   phone_status=self._phone_status)
        return None, ""

    def _voice_on_versavoice(self, settings, instructions: str, start: list[str],
                             moved_for: str = "") -> dict | None:
        """Give the joined call its voice at VersaVoice AI (§3.17): its Cloud Functions make
        the voice session and answer the phone. The start context is part of the instruction:
        this voice has no line for the voice alone. Sets ``self.session``. Returns the tool's
        answer when it fails.

        ``moved_for``: the call was placed on the OpenAI key and could not start there; the
        code says why (D59). The bridge then switches "Calls run on" and tells the Primary
        User, once the session exists."""
        if start:
            instructions += "\n\nFor you alone, for this call:\n" + "\n".join(f"- {item}" for item in start)
        args = ["voice-session", self.call_id, "--longest", str(call_seconds(settings.max_minutes))]
        if moved_for:
            args += ["--moved-for", moved_for]
        thinking = str(getattr(settings, "voice_thinking", "") or "").strip()
        if thinking:
            args += ["--thinking", thinking]
        code = versavoice_language_code(self.language)
        if code:
            args += ["--language", code]
        payload = {"instruction": instructions,
                   "functions": [ask_coa_function(backend_abilities(self.tool_names))]}
        made = self._bridge(args, json.dumps(payload), BRIDGE_TIMEOUT_SECONDS)
        if not made.get("success"):
            why = made.get("error") or "VersaVoice AI's voice could not be started"
            if moved_for:
                # Neither service can carry the call: it fails as it did, with both reasons,
                # and nothing is switched (D59).
                from live_call_config import OPENAI_START_FAILURES

                self._end("failed", "no_openai_key" if moved_for == "no_key" else "session_create")
                return {"success": False, "status": "failed",
                        "error": "The call could not start on the Primary User's own OpenAI key "
                                 f"({OPENAI_START_FAILURES[moved_for]}), and VersaVoice AI's live "
                                 f"calling could not carry it either: {why} Send a chat message "
                                 "instead."}
            self._end("failed", str(made.get("code") or "voice_session"))
            return {"success": False, "status": "failed", "error": why}
        if moved_for:
            self.moved = {"code": moved_for, "switched": bool(made.get("switched")),
                          "told": bool(made.get("told"))}
            self._log(f"LIVE CALL: the call runs on VersaVoice AI's voice ({moved_for} on the OpenAI "
                      f"key); calls switched to VersaVoice AI: {self.moved['switched']}, the Primary "
                      f"User told: {self.moved['told']}")
        # The voice is VersaVoice AI's choice: the one paired with the agent's voice (§3.17).
        self._log(f"LIVE CALL: VersaVoice AI's voice — {made.get('model') or '?'}, "
                  f"voice {made.get('voice') or '?'}, thinking {made.get('thinking') or '?'}")
        wire = VersaVoiceWire(self.call_id, self._bridge, clock=self._clock, sleep=self._sleep,
                              log=self._log)
        balance_seconds = self._balance_seconds(made)
        if balance_seconds is not None:
            self._log(f"LIVE CALL: the VersaVoice AI balance pays for {balance_seconds}s — "
                      "the call closes then")
        self.session = LiveSession(str(made.get("session_id") or ""), None,
                                   max_minutes=settings.max_minutes, clock=self._clock,
                                   phone_status=self._phone_status, wire=wire,
                                   balance_seconds=balance_seconds)
        # This voice waits for a turn before it speaks. The phone keeps the turn until its
        # line to the voice is open, so it is the first thing the voice is handed (LVC-82).
        if not self.session.instructions(
                VERSAVOICE_OPENING_FROM_APP if self.from_app else VERSAVOICE_OPENING):
            self._log("LIVE CALL: the opening could not be sent — the voice speaks once they do")
        return None

    @staticmethod
    def _balance_seconds(made: dict) -> int | None:
        """How long the balance pays for, when VersaVoice AI made the call shorter than
        asked for that reason (LVC-58); None when the call runs as long as asked."""
        if made.get("longest_by") != LONGEST_BY_BALANCE:
            return None
        seconds = made.get("longest_seconds")
        if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or seconds <= 0:
            return None
        return int(seconds)

    # ── driving turns (harness outer loop) ──
    def next_injection(self, last_ai_text: str) -> str | None:
        """Called when the agent's turn ends. Speaks the answer, then waits for the next input.

        Returns the text of the next HumanMessage, or None when call mode is over.
        """
        if self.session is None or self.ended_injected:
            return None
        if self.current:
            self._deliver_reply(last_ai_text)
        if self.handed is not None:
            self._check_delivery()
        if self.line_check_requested and not self.session.closed.is_set():
            self.line_check_requested = False
            if self._line_check():
                self.session.hang_up_after_speech(self._sleep, expect_speech=False)
                return self._ended_injection()
        if self.hangup_requested and not self.session.closed.is_set():
            self._log("LIVE CALL: COA is ending the call")
            if not self.hangup_from_quiet or self._nobody_objects():
                self.session.hang_up_after_speech(self._sleep, expect_speech=self.hangup_after_speech)
                return self._ended_injection()

        while True:
            # A queued PU request runs first, unless they are ending the call.
            if (self.pending_follow_up and not self.session.closed.is_set()
                    and (self.end_after_follow_up or not self.session.has_pending_events())):
                self.follow_ups_used += 1
                fid = f"follow_up_{self.follow_ups_used}"
                self.delegations[fid] = DelegationRecord(delegation_id=fid)
                task, self.pending_follow_up = self.pending_follow_up, ""
                self._start_turn([fid])
                self._log(f"LIVE CALL: {fid} — {task[:80]}"
                          f"{' (report before hang-up)' if self.end_after_follow_up else ''}")
                return follow_up_message(
                    task, self.session.transcript.since_cursor(), self.reason,
                    follow_ups_left=MAX_FOLLOW_UPS - self.follow_ups_used,
                    ending=self.end_after_follow_up, delivery=self._take_delivery(),
                )

            kind, ids = ("closed", []) if self.session.closed.is_set() else self.session.wait_for_work()
            if kind == "quiet":
                self.quiet_checks += 1
                qid = f"{QUIET_CHECK_PREFIX}{self.quiet_checks}"
                self.delegations[qid] = DelegationRecord(delegation_id=qid)
                self._start_turn([qid])
                segments, self.quiet_seen = self.session.transcript.peek()
                self.quiet_heard = self.session.last_input_at
                self._log(f"LIVE CALL: {qid} — the voice answered by itself, then quiet")
                return quiet_check_message(segments, self.reason, delivery=self._take_delivery())
            if kind == "idle":
                # LVC-95: nobody has spoken for LINE_IDLE_SECONDS. The harness runs the
                # staged ending itself; a word from them keeps the call and the wait restarts.
                self.idle_checks += 1
                self.quiet_heard = self.session.last_input_at
                self._log(f"LIVE CALL: nobody has spoken for {int(LINE_IDLE_SECONDS)}s — "
                          "checking the line")
                if self._line_check():
                    self.session.hang_up_after_speech(self._sleep, expect_speech=False)
                    break
                continue
            if kind != "delegation":
                break
            for did in ids:
                self.delegations.setdefault(did, DelegationRecord(
                    delegation_id=did, request=self.session.requests.get(did, "")))
            if self._is_repeat(ids):
                continue
            self._start_turn(ids)
            segments = self.session.transcript.since_cursor()
            carried, self.unspoken_answer = self.unspoken_answer, ""
            self._log(f"LIVE CALL: delegation {', '.join(ids)}")
            return delegation_message(ids, segments, self.reason, narrate=self.narrate,
                                      unspoken_answer=carried,
                                      follow_ups_left=MAX_FOLLOW_UPS - self.follow_ups_used,
                                      delivery=self._take_delivery(),
                                      requests=[self.session.requests.get(did, "") for did in ids])
        if self.pending_follow_up:
            self._log("LIVE CALL: call ended before the follow-up ran — reported by chat")
        return self._ended_injection()

    def _is_repeat(self, ids: list[str]) -> bool:
        """Delegation(s) with no new PU words since the last answer — answer quietly, don't re-run."""
        if not self.last_answer or self.unspoken_answer:
            return False
        for _ in range(int(REPEAT_GRACE_SECONDS / 0.1)):
            if self.session.transcript.has_new_pu_speech():
                break
            self._sleep(0.1)
        if self.session.transcript.has_new_pu_speech():
            return False
        for did in ids:
            self.session.thinking(did, f"Same request as before — already answered: {self.last_answer}")
            rec = self.delegations.get(did)
            if rec:
                rec.duplicate = True
                rec.result_text = self.last_answer
        self.session.settle(ids)
        self._log(f"LIVE CALL: repeat delegation {', '.join(ids)} — answered quietly")
        return True

    @staticmethod
    def _wire_id(record_id: str) -> str | None:
        """GPT-Live delegation id for an append; follow-ups and quiet checks are unprompted (null)."""
        return None if record_id.startswith(("follow_up_", QUIET_CHECK_PREFIX)) else record_id

    def _start_turn(self, ids: list[str]) -> None:
        self.current = ids
        self.turn_steps = 0
        self.cap_nudged = False
        self.turn_started_at = self._clock()
        self.last_remark_at = None

    def _deliver_reply(self, last_ai_text: Any) -> None:
        """Speak the reply; apply NOTE / STEER; queue FOLLOW UP (D21, G24).

        A follow-up report goes out as ``instructions.append`` so the voice says it now.
        If the PU spoke again and a new delegation is waiting, the finished answer is handed
        to the voice to say only if it still fits, and carried into the next turn.
        ``END CALL`` with a follow-up queued waits for that report before the hang-up.
        """
        reply = parse_reply(last_ai_text)
        answer = clip_for_speech(reply.spoken)
        target = self.current[-1]
        wire = self._wire_id(target)
        is_follow_up = wire is None
        open_call = not self.session.closed.is_set()
        answered_before = self.last_answer
        if open_call:
            self.session.begin_reply()
        superseded = (open_call and self.session.has_pending_events()
                      and self.session.transcript.has_new_pu_speech())
        if superseded:
            if answer:
                mark = self.session.transcript.mark()
                if self.session.stale_answer(wire, answer):
                    self.handed = HandedReport(target, answer, "stale", mark)
            self.unspoken_answer = answer
            reply = ParsedReply(spoken=answer, note=reply.note)
            self.end_after_follow_up = False
            spoken = False
        elif not open_call:
            spoken = False
            if answer:
                self.unheard.append(answer)
        elif is_follow_up:
            spoken = False
            if answer:
                mark = self.session.transcript.mark()
                spoken = self.session.instructions(report_instruction(self.pu_name, answer))
                if spoken:
                    self.handed = HandedReport(target, answer, "report", mark)
                else:
                    self.unheard.append(answer)
        else:
            spoken = bool(answer) and self.session.commentary(wire, answer)
        if spoken:
            self.last_answer = answer
            if target.startswith(QUIET_CHECK_PREFIX):
                # COA answered words the voice kept: a late delegation for them is a repeat.
                self.session.transcript.advance_to(self.quiet_seen)

        if reply.follow_up:
            if self.end_after_follow_up:
                self.after_call.append(reply.follow_up)
                self._log("LIVE CALL: follow-up during the closing report — left for chat")
            elif self.follow_ups_used < MAX_FOLLOW_UPS:
                self.pending_follow_up = reply.follow_up
            else:
                self.after_call.append(reply.follow_up)
                self._log("LIVE CALL: follow-up limit reached — left for chat")

        closing_report = is_follow_up and self.end_after_follow_up
        if open_call and not superseded and (reply.end_call or closing_report):
            if self.pending_follow_up:
                self.end_after_follow_up = True
                self._log("LIVE CALL: end call after the follow-up report")
            else:
                self.end_after_follow_up = False
                self.hangup_requested = True
                self.hangup_from_quiet = target.startswith(QUIET_CHECK_PREFIX)
                self.hangup_heard = self.session.last_input_at
                self.hangup_after_speech = self.session.ending(wire, spoken)
        elif (open_call and not superseded and reply.check_line
              and target.startswith(QUIET_CHECK_PREFIX)):
            self.line_check_requested = True
        if open_call:
            actions = [a for did in self.current for a in getattr(self.delegations.get(did), "actions", [])]
            done = done_line(actions)
            if done:
                self.session.thinking(wire, done)
        if open_call and reply.note:
            self.session.thinking(wire, reply.note)
        if open_call and reply.steer:
            self.session.guidance(wire, reply.steer)
        asked = [w for w in (self._wire_id(did) for did in self.current) if w]
        if open_call and not self.session.settle(asked):
            # What was put together did not reach the voice service: they have not heard it.
            if answer and (spoken or self.handed is not None):
                self.unheard.append(answer)
            spoken = False
            self.handed = None
            self.last_answer = answered_before
            self.hangup_after_speech = False
        tools: list[str] = []
        for did in self.current:
            rec = self.delegations.get(did)
            if rec:
                rec.result_text = answer
                rec.spoken = spoken and did == target
                rec.superseded = superseded
                rec.steer, rec.note, rec.follow_up = reply.steer, reply.note, reply.follow_up
                rec.end_call = (self.hangup_requested or self.end_after_follow_up) and did == target
                tools.extend(rec.tools)
        self._log(
            f"LIVE CALL: answered {target} ({self.turn_steps} steps; tools: "
            f"{', '.join(sorted(set(tools))) or 'none'}; spoken={spoken}"
            f"{'; superseded' if superseded else ''}"
            f"{'; steer' if reply.steer else ''}{'; follow-up queued' if self.pending_follow_up else ''}"
            f"{'; end call after report' if self.end_after_follow_up else ''}"
            f"{'; end call' if self.hangup_requested else ''})"
        )
        self.current = []
        self._snapshot_async()

    def _line_check(self) -> bool:
        """The staged ending of a quiet call (§3.14, D62): the voice asks whether they are
        still there, then says the call closes. True when nobody answered and the call is to
        close; False when they spoke, a request came in, or the call closed by itself."""
        s = self.session
        heard = self.quiet_heard
        if s.last_input_at != heard:
            self._log("LIVE CALL: line check dropped — they spoke meanwhile")
            return False
        self._log("LIVE CALL: line check — the voice asks whether they are still there")
        asked = self._clock()
        if not s.instructions(LINE_CHECK_ASK):
            self._log("LIVE CALL: line check dropped — the question could not be sent")
            return False
        s.wait_for_speech(self._sleep, expect_speech=True)
        if not s.quiet_for(LINE_CHECK_ANSWER_SECONDS, self._sleep, heard,
                           max(s.last_output_at or 0.0, asked)):
            return self._line_answered(told_closing=False)
        self._log(f"LIVE CALL: line check — no answer in {int(LINE_CHECK_ANSWER_SECONDS)}s; "
                  "the voice says the call closes")
        asked = self._clock()
        s.instructions(LINE_CHECK_CLOSING)
        s.wait_for_speech(self._sleep, expect_speech=True)
        if not s.quiet_for(LINE_CHECK_CLOSING_SECONDS, self._sleep, heard,
                           max(s.last_output_at or 0.0, asked)):
            return self._line_answered(told_closing=True)
        self._log("LIVE CALL: line check — still no answer; closing the call")
        self.closed_quiet = True
        return True

    def _line_answered(self, told_closing: bool) -> bool:
        if not self.session.closed.is_set():
            self._log("LIVE CALL: line check — they are there; the call goes on")
            if told_closing:
                self.session.thinking(None, LINE_CHECK_STAYS)
        return False

    def _nobody_objects(self) -> bool:
        """COA ended the call at a quiet check: after the voice's goodbye the person has
        LINE_CHECK_CLOSING_SECONDS to speak (D62). True when the call is to close."""
        s = self.session
        asked = self._clock()
        s.wait_for_speech(self._sleep, expect_speech=self.hangup_after_speech)
        if s.quiet_for(LINE_CHECK_CLOSING_SECONDS, self._sleep, self.hangup_heard,
                       max(s.last_output_at or 0.0, asked)):
            self.hangup_after_speech = False
            return True
        self.hangup_requested = False
        self.hangup_from_quiet = False
        if not s.closed.is_set():
            self._log("LIVE CALL: they spoke as the call was closing — the call goes on")
            s.thinking(None, LINE_CHECK_STAYS)
        return False

    def _check_delivery(self) -> None:
        """Wait for the voice to say a handed report; mark it for COA's next message (G25).

        A follow-up report is sent once more when the voice said nothing and the PU is quiet,
        or when the call is ending. Unconfirmed reports at hang-up go to the chat summary.
        """
        h, self.handed = self.handed, None
        s = self.session
        ending = self.hangup_requested or self.end_after_follow_up
        started = s.wait_for_speech(self._sleep, expect_speech=True)
        status, voice, pu = self._delivery_status(h.mark, started)
        if (h.kind == "report" and status != DELIVERY_SPOKEN and not s.closed.is_set()
                and (ending or (status == DELIVERY_NOT_SPOKEN and not pu))):
            self._log(f"LIVE CALL: report {h.record_id} {status} — sent again")
            mark = s.transcript.mark()
            if s.instructions(report_instruction(self.pu_name, h.text)):
                started = s.wait_for_speech(self._sleep, expect_speech=True)
                status, again, _ = self._delivery_status(mark, started)
                voice = " ".join(v for v in (voice, again) if v)
        h.status, h.voice_said = status, voice
        rec = self.delegations.get(h.record_id)
        if rec:
            rec.delivery = status
        self._log(f"LIVE CALL: delivery check {h.record_id} ({h.kind}) — {status}")
        if self.hangup_requested:
            self.hangup_after_speech = False
            if status != DELIVERY_SPOKEN and h.kind == "report":
                self.unheard.append(h.text)
            return
        self.delivery = h

    def _delivery_status(self, mark: int, started: float | None) -> tuple[str, str, str]:
        voice, pu = self.session.transcript.speech_after(mark)
        if not voice:
            return DELIVERY_NOT_SPOKEN, voice, pu
        if started is not None and any(t >= started for t in self.session.barge_ins):
            return DELIVERY_CUT_OFF, voice, pu
        return DELIVERY_SPOKEN, voice, pu

    def _take_delivery(self) -> str:
        h, self.delivery = self.delivery, None
        return delivery_check_line(h.text, h.status, h.voice_said) if h else ""

    @property
    def narrate(self) -> bool:
        return bool(getattr(self.settings, "narrate_progress", False))

    def note_tool_calls(self, tool_names: list[str], remark: Any = "", calls=None) -> None:
        """Record a tool step; speak COA's progress line when narration and pacing allow.

        ``calls`` is ``[(tool name, arguments), …]`` for the done line after the answer.
        """
        if not self.current or self.session is None:
            return
        actions = list(calls) if calls else [(name, {}) for name in tool_names]
        for did in self.current:
            rec = self.delegations.get(did)
            if rec:
                rec.tools.extend(tool_names)
        rec = self.delegations.get(self.current[-1])
        if rec:
            rec.actions.extend(actions)
        target = self._wire_id(self.current[-1])
        line = clip_for_speech(message_text(remark), 240)
        now = self._clock()
        if (
            self.narrate and line
            and now - self.turn_started_at >= NARRATE_MIN_DELAY_SECONDS
            and (self.last_remark_at is None or now - self.last_remark_at >= NARRATE_MIN_GAP_SECONDS)
        ):
            self.last_remark_at = now
            self.session.progress(target, line, spoken=True)
            return
        self.session.progress(target, line or step_line(tool_names), spoken=False)

    def in_turn(self) -> bool:
        return bool(self.current) and self.session is not None

    def _ended_injection(self) -> str:
        session = self.session
        self.ended_injected = True
        if session is not None:
            session.finalize_close()
        self._finalize("ended")
        self.awaiting_summary = bool(self.call_id)
        reason = session.close_reason if session else "unknown"
        seconds = session.voice_seconds if session else None
        segments = session.transcript.all() if session else []
        self._log(f"LIVE CALL: ended ({reason}, {seconds}s)")
        work = [w for w in [self.pending_follow_up, *self.after_call] if w]
        last = self.delivery
        if last and last.kind == "report" and last.status != DELIVERY_SPOKEN:
            self.unheard.append(last.text)
        unheard = " ".join(self.unheard)
        self.pending_follow_up, self.after_call, self.unheard = "", [], []
        self.handed = self.delivery = None
        self.end_after_follow_up = False
        return call_ended_message(reason, seconds, segments, self.language,
                                  pending_follow_up="; ".join(work), unheard=unheard,
                                  callee_name=self.callee_name, recipient_id=self.recipient_id,
                                  call_id=self.call_id, voice_service=self.voice_service,
                                  from_app=self.from_app, quiet_line=self.closed_quiet)

    def capture_summary(self, last_ai_text: Any) -> None:
        """Save COA's reply to the call-ended message as the call's last-call note (G16)."""
        if not self.awaiting_summary:
            return
        self.awaiting_summary = False
        summary = extract_summary(last_ai_text)
        if summary:
            self._bridge(["summary", self.call_id], summary, BRIDGE_TIMEOUT_SECONDS)
            self._log(f"LIVE CALL: summary saved ({len(summary)} chars)")

    def _call_context(self) -> dict:
        if self._context_provider is None:
            return {}
        try:
            return self._context_provider() or {}
        except Exception as exc:
            self._log(f"LIVE CALL: call context unavailable — {exc}")
            return {}

    def shutdown(self, status: str = "ended") -> None:
        """Harness exit path: close any open call and write the final record."""
        if self.session is not None and not self.session.closed.is_set():
            self.session.instructions("The call has to end now. Say a brief goodbye.")
            self.session.finalize_close()
        if self.session is not None:
            self._finalize(status)

    # ── records ──
    def _snapshot(self) -> dict:
        return {
            "transcript": self.session.transcript.all() if self.session else [],
            "delegations": [r.as_dict() for r in self.delegations.values()],
            "voice_seconds": self.session.voice_seconds if self.session else None,
        }

    def _snapshot_async(self) -> None:
        payload = json.dumps(self._snapshot())
        threading.Thread(
            target=self._bridge, args=(["log", self.call_id], payload, BRIDGE_TIMEOUT_SECONDS),
            daemon=True,
        ).start()

    def _finalize(self, status: str) -> None:
        if self.finalized or not self.call_id:
            return
        self.finalized = True
        session = self.session
        close_reason = (session.close_reason if session else "") or "unconfirmed"
        final_status = status if status in ("ended", "failed") else "ended"
        args = ["end", self.call_id, "--status", final_status, "--close-reason", close_reason]
        if session and session.voice_seconds is not None:
            args += ["--voice-seconds", str(session.voice_seconds)]
        self._close_on_versavoice(args, json.dumps(self._snapshot()))

    def _phone_status(self) -> str:
        polled = self._bridge(["status", self.call_id], None, BRIDGE_TIMEOUT_SECONDS)
        return str(polled.get("status") or "") if polled.get("success") else ""

    def _end(self, status: str, reason: str) -> None:
        self.finalized = True
        if self.call_id:
            self._close_on_versavoice(
                ["end", self.call_id, "--status", status, "--close-reason", reason], None)

    def _close_on_versavoice(self, args: list[str], stdin: str | None) -> None:
        """PUT the final status. A failed update is unfinished (LVC-27)."""
        for _ in range(END_CLOSE_ATTEMPTS):
            result = self._bridge(args, stdin, BRIDGE_TIMEOUT_SECONDS)
            if result.get("success"):
                return
        self._log("LIVE CALL: VersaVoice close unfinished")


MEDIA_NOT_SHOWN = ("[a picture or other media from before this call: not shown to you now. "
                   "If you need it, view the file again with agictl_view_image.]")


def sanitize_for_call_model(messages: list, keep_ids: set | frozenset | None = None) -> list:
    """Text-only copies for the call model's LLM input (checkpoint untouched).

    The cycle and call models may be different providers; image parts and
    provider reasoning blocks from the cycle model do not carry across (§1.7).
    `keep_ids`: messages that hold media built for the call model itself (a
    picture viewed on this call); they go through unchanged.
    """
    keep = keep_ids or ()
    out = []
    for msg in messages:
        if keep and str(getattr(msg, "id", "") or "") in keep:
            out.append(msg)
            continue
        content = getattr(msg, "content", None)
        if isinstance(content, list):
            parts = []
            for part in content:
                if isinstance(part, str):
                    parts.append({"type": "text", "text": part})
                elif isinstance(part, dict):
                    ptype = part.get("type")
                    if ptype == "text":
                        parts.append({"type": "text", "text": str(part.get("text") or "")})
                    elif ptype in ("image_url", "image", "media", "video", "audio", "file"):
                        parts.append({"type": "text", "text": MEDIA_NOT_SHOWN})
            text = "\n".join(p["text"] for p in parts if p.get("text"))
            try:
                msg = msg.model_copy(update={"content": text})
            except AttributeError:
                pass
        out.append(msg)
    return out
