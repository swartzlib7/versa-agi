"""Live voice call settings, call-capable catalog keys, and the call-tool gate.

Shared by the harness (tool exposure), agictl (``model live-call`` + call
plumbing), and agitop (System Settings → Live Call). Behavior contract:
``design/spec/state/state_live_voice_call.md`` §1.4 rules 14–16 and §1.7.
"""

from __future__ import annotations

import configparser
import json
import os
import time
from dataclasses import dataclass, field
from typing import Callable

import agent_paths
from model_catalog import (
    setup_ini_path,
    _read_raw_section,
    load_catalog,
    resolve_models_ini_path,
)

CALL_CAPABLE_SECTION = "catalog_live_call"
CALL_CAPABLE_SITE_SECTION = "catalog_live_call_custom"
LIVE_CALL_SECTION = "live_call"
FEATURE_KEY = "live_call"
VOICE_PROVIDER = "openai"
CALL_AGENT = "coa"

DEFAULT_VOICE_MODEL = "gpt-live-1.2"
# Voice models OpenAI has retired, each with the one that takes its place. A setup run
# writes the successor over a stored retired id (`agictl system reconcile-config`); any
# other value the owner wrote is kept. state_live_voice_call.md §3.16 (LVC-48):
# OpenAI shuts gpt-live-1 down on 2027-06-01.
RETIRED_VOICE_MODELS = {"gpt-live-1": "gpt-live-1.2"}
DEFAULT_MAX_MINUTES = 25
DEFAULT_JOIN_TIMEOUT_SECONDS = 45
DEFAULT_CALLS_PER_CYCLE = 5
# Reasoning level asked of the call model. The call model does the work the person asked
# for, so it reasons. `auto` uses the level shipped for that model in
# [catalog_live_call_reasoning]: the highest of low / medium at which a harder spoken
# request was still answered in about 10 seconds (measured 2026-11-16,
# state_live_voice_call.md §6). A model with no shipped level gets FALLBACK_CALL_REASONING.
# low / medium / high ask every call model for that level.
CALL_REASONING_AUTO = "auto"
DEFAULT_CALL_REASONING = CALL_REASONING_AUTO
FALLBACK_CALL_REASONING = "medium"
CALL_REASONING_LEVELS = ("low", "medium", "high")
CALL_REASONING_CHOICES = (CALL_REASONING_AUTO,) + CALL_REASONING_LEVELS
CALL_REASONING_SECTION = "catalog_live_call_reasoning"
_EFFORT_ORDER = ("none", "minimal", "low", "medium", "high", "xhigh", "max")
# Longest call (minutes). A choice, not a range. A call never runs past the end of
# COA's cycle: one placed with less time left than this is cut to the time left
# (agent_harness.py agictl_call_pu), so the longer choices need a Timeout that
# leaves room for them (default 90, agent_limits.py). 60 is the longest the voice
# service allows for one session (live_call.py VOICE_SESSION_LIMIT_SECONDS).
# state_live_chat.md D7.
MAX_MINUTES_CHOICES = (5, 10, 15, 25, 45, 60)
JOIN_TIMEOUT_RANGE = (15, 120)
CALLS_PER_CYCLE_RANGE = (1, 5)

# ── What a call's voice runs on (state_live_voice_call.md §3.17) ──
# `[live_call] voice_route` chooses the service, never a voice. `versavoice`: VersaVoice AI
# holds the voice session and the owner pays from the VersaVoice AI balance. `openai`:
# GPT-Live on the owner's own OpenAI key, the only route there was before this one.
OPENAI_ROUTE = "openai"
VERSAVOICE_ROUTE = "versavoice"
VOICE_ROUTES = (VERSAVOICE_ROUTE, OPENAI_ROUTE)
DEFAULT_VOICE_ROUTE = VERSAVOICE_ROUTE
# How much the voice thinks before it speaks, on VersaVoice AI's route. VersaVoice AI says
# which of these it takes (VoiceOffer.thinking_levels).
VOICE_THINKING_LEVELS = ("minimal", "low", "medium", "high")
DEFAULT_VOICE_THINKING = "medium"
# The names the screens show for OpenAI's voice models. One with no name here is shown by
# its id. VersaVoice AI sends the name of its own model.
VOICE_MODEL_NAMES = {"gpt-live-1": "GPT-Live 1", "gpt-live-1.2": "GPT-Live 1.2"}
# Why a route cannot be used, as the app is told (it has its own words for each).
VERSAVOICE_NOT_OFFERED = "not_offered"
OPENAI_NO_KEY = "no_key"
# The words agitop, setup and the gate use for the two routes.
ROUTE_WORDS = {
    VERSAVOICE_ROUTE: {
        "label": "VersaVoice AI",
        "in_use": "VersaVoice AI",
        "paid": "paid from your VersaVoice AI balance",
        "unusable": "not offered to this account yet",
        "gate": "VersaVoice AI is not offered to this account yet",
        "chosen_unusable": "VersaVoice AI is chosen and is not offered to this account yet.",
    },
    OPENAI_ROUTE: {
        "label": "Your own OpenAI key",
        "in_use": "your own OpenAI key",
        "paid": "paid on your OpenAI account",
        "unusable": "OpenAI provider has no API key",
        "gate": "OpenAI provider has no API key (GPT-Live)",
        "chosen_unusable": "Your own OpenAI key is chosen and the OpenAI provider has no API key.",
    },
}
# Why a call could not start on the owner's OpenAI key (D59, LVC-74): the code the
# machine names to VersaVoice AI, and our own words for the Primary User. OpenAI's own
# text is never passed on.
OPENAI_START_FAILURES = {
    "no_key": "no OpenAI key is set",
    "key_refused": "OpenAI did not accept the key",
    "over_limit": "the OpenAI account is out of credit or over its limit",
    "no_answer": "OpenAI did not answer",
    "refused": "OpenAI refused the request",
}
LIFELINE_LOG = "/var/log/versa-agi-lifeline.log"


def openai_start_failure(status: int | None) -> str:
    """The code for what OpenAI answered when the voice session was asked for. ``None``:
    no answer came (a timeout, no connection)."""
    if status is None or status == 408 or status >= 500:
        return "no_answer"
    if status in (401, 403):
        return "key_refused"
    if status in (402, 429):
        return "over_limit"
    return "refused"


def calls_moved_message(code: str, connected: bool) -> str:
    """The one message the Primary User gets when the machine switches "Calls run on" to
    VersaVoice AI because a call could not start on the OpenAI key (D59). ``connected``:
    the same call ran on VersaVoice AI; otherwise it could not be connected at all."""
    reason = OPENAI_START_FAILURES[code]
    second = ("The call ran on VersaVoice AI's live calling instead, and your calls now run "
              "on VersaVoice AI." if connected else
              "The call could not be connected, and your calls now run on VersaVoice AI.")
    return (f"A live call could not start on your OpenAI key: {reason}. {second} A call there "
            "takes Neural Credits from your balance. To use your OpenAI key again, put the key "
            "right and choose it under \"Calls run on\", in agitop or in the app.")


def lifeline_note(text: str, log_file: str | None = None) -> None:
    """One `[LIVE CALL]` line in the Lifeline log, when this account may write it."""
    path = log_file or os.environ.get("VERSA_LIFELINE_LOG") or LIFELINE_LOG
    try:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(f"[{time.strftime('%Y-%m-%dT%H:%M:%S%z')}] [LIVE CALL] {text}\n")
    except OSError:
        pass


# ── A call the Primary User starts in the VersaVoice app (§3.17, LVC-59) ──
# The link service is told of it, writes this file in COA's state folder, and wakes COA or
# raises its mail signal. The harness reads the file and accepts the call. The file belongs
# to watchdog: COA's own process reads it and never writes it.
CALL_WAITING_NAME = "call_waiting"
# How long a call waits for COA: VersaVoice AI closes it as missed after this.
APP_CALL_ANSWER_SECONDS = 60
# A file older than this names no call that can still be answered.
CALL_WAITING_FRESH_SECONDS = 75
APP_CALL_REASON = "The Primary User called you from the VersaVoice app."
# What the voice starts the call with: there is no brief of COA's, because COA placed nothing.
APP_CALL_BRIEF = ("The Primary User started this call themselves, from the VersaVoice app. "
                  "Pick up with a warm, light hello by their first name and ask what they need.")
_CALL_ID_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-")


def plain_call_id(value) -> str:
    """The call id when it is one (1 to 64 letters, digits, - and _), else ""."""
    text = value if isinstance(value, str) else ""
    return text if 0 < len(text) <= 64 and set(text) <= _CALL_ID_CHARS else ""


def call_waiting_path(state_dir: str | None = None) -> str:
    """Where COA's waiting call is noted: the file the harness is given, or COA's state folder."""
    given = os.environ.get("VERSA_CALL_WAITING_FILE")
    if given and state_dir is None:
        return given
    folder = (agent_paths.state_dir(CALL_AGENT) if state_dir is None
              else agent_paths.state_dir(CALL_AGENT, state_dir))
    return os.path.join(folder, CALL_WAITING_NAME)


def read_call_waiting(path: str | None = None, now: float | None = None) -> dict | None:
    """The call that waits for COA: ``{"call_id", "at"}`` (``at`` in seconds), or None when
    there is none that can still be answered. The file is read as untrusted input."""
    path = path or call_waiting_path()
    try:
        if os.path.getsize(path) > 4096:
            return None
        with open(path, encoding="utf-8") as handle:
            record = json.load(handle)
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict):
        return None
    call_id = plain_call_id(record.get("call_id"))
    at = record.get("at")
    if not call_id or type(at) not in (int, float) or at <= 0:
        return None
    now = time.time() if now is None else now
    if now - at >= APP_CALL_ANSWER_SECONDS or at - now > 60:
        return None
    return {"call_id": call_id, "at": float(at)}


def app_call_notice(at: float, hung_up: bool = False) -> str:
    """What COA finds in its inbox after a call from the app that it did not take."""
    import local_time
    from datetime import datetime, timezone
    when = local_time.show(local_time.to_store(datetime.fromtimestamp(at, timezone.utc)))
    if hung_up:
        what = "and hung up before the call was answered."
    else:
        what = ("and the call was not answered in time. The app told them that you know they "
                "called and will call them back.")
    return (f"The Primary User called you from the VersaVoice app at {when} {what}\n"
            "Call them back with your call tool as soon as you can take a call, or write to them "
            "in chat when a call cannot be placed.")


# VersaVoice AI's answer on whether its live calling is offered to the owner's account. It
# comes down with every instance sync and with every call placed, and is kept here: a file
# the sync and the call bridge write (as watchdog or root) and COA's own process, agitop
# and setup read. It holds no secret.
VOICE_OFFER_FILE = ".vv_live_call_voice"
# An answer older than this counts as not known: the next call asks again.
VOICE_OFFER_KEPT_SECONDS = 24 * 3600


def _truthy(value: str | None) -> bool:
    return str(value or "").strip().lower() in ("1", "true", "yes", "on")


def _setup_paths(setup_ini: str | None) -> list[str]:
    if setup_ini:
        return [setup_ini]
    here = os.path.dirname(os.path.abspath(__file__))
    # setup_ini_path(): in an agent's own process the system file is closed
    # (it holds keys); the cycle's copy is read. Reading the system path
    # there returned nothing, so Live Call looked switched off and COA lost
    # its calling tool (found on the first live update, 2026-11-24).
    return [setup_ini_path(), os.path.join(os.path.dirname(here), "setup.ini")]


def _setup_value(section: str, key: str, default: str, setup_ini: str | None) -> str:
    for path in _setup_paths(setup_ini):
        if not os.path.isfile(path):
            continue
        cfg = configparser.ConfigParser(delimiters=("=",), strict=False, interpolation=None)
        try:
            cfg.read(path)
        except (configparser.Error, OSError):
            continue
        if cfg.has_option(section, key):
            return cfg.get(section, key, fallback=default).strip()
    return default


def snap_max_minutes(raw) -> int:
    """Nearest allowed call length (ties go to the shorter one); default when not a number.

    An older install may still carry a value from the former 1–55 range.
    """
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return DEFAULT_MAX_MINUTES
    return min(MAX_MINUTES_CHOICES, key=lambda c: (abs(c - value), c))


def _clamp_int(raw: str, default: int, bounds: tuple[int, int]) -> int:
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return default
    low, high = bounds
    return max(low, min(high, value))


def successor_voice_model(value: str) -> str:
    """The voice model a setup run stores in place of `value`: its successor when
    OpenAI has retired it (`RETIRED_VOICE_MODELS`), else `value` unchanged."""
    return RETIRED_VOICE_MODELS.get((value or "").strip(), value)


@dataclass(frozen=True)
class LiveCallSettings:
    enabled: bool
    call_model: str
    voice_model: str
    max_minutes: int
    join_timeout_seconds: int
    narrate_progress: bool = True
    calls_per_cycle: int = DEFAULT_CALLS_PER_CYCLE
    reasoning_effort: str = DEFAULT_CALL_REASONING
    voice_route: str = DEFAULT_VOICE_ROUTE
    voice_thinking: str = DEFAULT_VOICE_THINKING


def read_settings(setup_ini: str | None = None) -> LiveCallSettings:
    """``[features] live_call`` + ``[live_call]`` from setup.ini."""
    return LiveCallSettings(
        enabled=_truthy(_setup_value("features", FEATURE_KEY, "false", setup_ini)),
        call_model=_setup_value(LIVE_CALL_SECTION, "call_model", "", setup_ini),
        voice_model=_setup_value(LIVE_CALL_SECTION, "voice_model", DEFAULT_VOICE_MODEL, setup_ini)
        or DEFAULT_VOICE_MODEL,
        max_minutes=snap_max_minutes(
            _setup_value(LIVE_CALL_SECTION, "max_minutes", str(DEFAULT_MAX_MINUTES), setup_ini),
        ),
        join_timeout_seconds=_clamp_int(
            _setup_value(
                LIVE_CALL_SECTION,
                "join_timeout_seconds",
                str(DEFAULT_JOIN_TIMEOUT_SECONDS),
                setup_ini,
            ),
            DEFAULT_JOIN_TIMEOUT_SECONDS,
            JOIN_TIMEOUT_RANGE,
        ),
        narrate_progress=_truthy(
            _setup_value(LIVE_CALL_SECTION, "narrate_progress", "true", setup_ini)
        ),
        calls_per_cycle=_clamp_int(
            _setup_value(
                LIVE_CALL_SECTION, "calls_per_cycle", str(DEFAULT_CALLS_PER_CYCLE), setup_ini
            ),
            DEFAULT_CALLS_PER_CYCLE,
            CALLS_PER_CYCLE_RANGE,
        ),
        reasoning_effort=snap_call_reasoning(
            _setup_value(LIVE_CALL_SECTION, "reasoning_effort", DEFAULT_CALL_REASONING, setup_ini),
        ),
        voice_route=snap_voice_route(
            _setup_value(LIVE_CALL_SECTION, "voice_route", DEFAULT_VOICE_ROUTE, setup_ini),
        ),
        voice_thinking=snap_voice_thinking(
            _setup_value(LIVE_CALL_SECTION, "voice_thinking", DEFAULT_VOICE_THINKING, setup_ini),
        ),
    )


def snap_voice_route(raw) -> str:
    """A stored route, or the stock one when it is not one of the two."""
    value = str(raw or "").strip().lower()
    return value if value in VOICE_ROUTES else DEFAULT_VOICE_ROUTE


def snap_voice_thinking(raw) -> str:
    """A stored thinking level of the voice, or the stock one when it is not a level."""
    value = str(raw or "").strip().lower()
    return value if value in VOICE_THINKING_LEVELS else DEFAULT_VOICE_THINKING


def snap_call_reasoning(raw) -> str:
    """A stored reasoning choice, or the default when it is not one of the choices."""
    value = str(raw or "").strip().lower()
    return value if value in CALL_REASONING_CHOICES else DEFAULT_CALL_REASONING


def shipped_call_reasoning(key: str, models_ini: str | None = None) -> str:
    """The level measured for a call model (``[catalog_live_call_reasoning]``), or ""."""
    path = models_ini or resolve_models_ini_path()
    level = str(_read_raw_section(path, CALL_REASONING_SECTION).get((key or "").strip(), "")).strip().lower()
    return level if level in CALL_REASONING_LEVELS else ""


def call_effort(allowed, wanted: str = DEFAULT_CALL_REASONING, shipped: str = "") -> str | None:
    """The reasoning level a call turn asks of a model that allows ``allowed``.

    The target is ``wanted``; with ``auto`` it is the model's shipped level (``shipped``), or
    FALLBACK_CALL_REASONING when it has none. The model gets the target when it has that level;
    else the nearest level below it; else the lowest reasoning level it has (a model that
    cannot reason answers ``none``). None when nothing is allowed.
    """
    allowed = {str(level).strip().lower() for level in (allowed or ())}
    ranked = [level for level in _EFFORT_ORDER if level in allowed]
    if not ranked:
        return None
    target = snap_call_reasoning(wanted)
    if target == CALL_REASONING_AUTO:
        target = shipped if shipped in CALL_REASONING_LEVELS else FALLBACK_CALL_REASONING
    at_or_below = [level for level in ranked if _EFFORT_ORDER.index(level) <= _EFFORT_ORDER.index(target)]
    reasoning = [level for level in at_or_below if level != "none"]
    if reasoning:
        return reasoning[-1]
    above = [level for level in ranked if level != "none"]
    return above[0] if above else ranked[0]


def call_effort_for(key: str, allowed, wanted: str = DEFAULT_CALL_REASONING,
                    models_ini: str | None = None) -> str | None:
    """call_effort for one catalog key, with its shipped level looked up."""
    return call_effort(allowed, wanted, shipped_call_reasoning(key, models_ini))


def call_capable_keys(models_ini: str | None = None) -> set[str]:
    """Shipped ``[catalog_live_call]`` keys, adjusted by the site layer.

    Site ``[catalog_live_call_custom]``: ``key = true`` adds, ``key = false``
    removes a shipped key.
    """
    path = models_ini or resolve_models_ini_path()
    keys = {k for k, v in _read_raw_section(path, CALL_CAPABLE_SECTION).items() if _truthy(v)}
    for key, raw in _read_raw_section(path, CALL_CAPABLE_SITE_SECTION).items():
        if _truthy(raw):
            keys.add(key)
        else:
            keys.discard(key)
    return keys


def call_order(models_ini: str | None = None) -> list[str]:
    """Call-capable keys, best first.

    The shipped ``[catalog_live_call]`` section is written in order of preference, and for each
    model the provider's own key comes before its OpenRouter alias. Keys a site added follow,
    by name.
    """
    path = models_ini or resolve_models_ini_path()
    effective = call_capable_keys(path)
    shipped = [k for k, v in _read_raw_section(path, CALL_CAPABLE_SECTION).items() if _truthy(v)]
    ordered = [k for k in shipped if k in effective]
    return ordered + sorted(effective - set(ordered))


def is_call_capable(key: str, models_ini: str | None = None) -> bool:
    return (key or "").strip() in call_capable_keys(models_ini)


def default_key_check(provider_slug: str) -> bool:
    """True when the provider has a usable API key.

    Runtime resolver first (harness env + provider_keys.env — the only one deployed
    next to the harness); then Model Manager's import test where it is installed
    (agictl / agitop), which also knows the Gemini credential stores.
    """
    try:
        from provider_runtime import resolve_provider_api_key

        if resolve_provider_api_key(provider_slug):
            return True
    except Exception:
        pass
    try:
        from provider_catalog import provider_configured
    except ImportError:
        return False
    try:
        return bool(provider_configured(provider_slug)[0])
    except Exception:
        return False


def provider_labels(models_ini: str | None = None) -> dict[str, str]:
    """Provider slug → display label, as Model Manager shows it."""
    try:
        from provider_registry import load_merged_providers

        return {slug: row.get("label") or slug
                for slug, row in load_merged_providers(models_ini).items()}
    except Exception:
        return {}


def model_display(key: str, entry: dict | None, labels: dict[str, str]) -> str:
    """``Provider — Model name`` (the catalog label up to its description)."""
    entry = entry or {}
    slug = entry.get("provider") or ""
    name = (entry.get("label") or key).split(" — ")[0].strip() or key
    provider = labels.get(slug) or slug
    return f"{provider} — {name}" if provider else name


def selectable_call_models(
    *,
    models_ini: str | None = None,
    catalog: dict | None = None,
    key_check: Callable[[str], bool] = default_key_check,
) -> list[dict]:
    """Call-capable catalog keys that are enabled and whose provider is keyed.

    Feeds the setup pick and the agitop call-model picker, ordered like Model
    Manager (provider, then model name).
    """
    cat = catalog if catalog is not None else load_catalog(models_ini)
    labels = provider_labels(models_ini)
    out: list[dict] = []
    keyed: dict[str, bool] = {}
    for key in call_order(models_ini):
        entry = cat.get(key)
        if not entry or not entry.get("enabled"):
            continue
        slug = entry.get("provider") or ""
        if slug not in keyed:
            keyed[slug] = key_check(slug)
        if keyed[slug]:
            out.append({
                "key": key,
                "label": entry.get("label") or key,
                "provider": slug,
                "display": model_display(key, entry, labels),
                # The first usable key in order of preference (call_order).
                "suggested": not out,
                # "" when no level is shipped for it (auto then asks for medium).
                "reasoning": shipped_call_reasoning(key, models_ini),
            })
    out.sort(key=lambda r: r["display"].casefold())
    return out


def suggested_call_model(
    *,
    models_ini: str | None = None,
    catalog: dict | None = None,
    key_check: Callable[[str], bool] = default_key_check,
) -> str:
    """The call model to offer first: the best call-capable key that can run here, or ""."""
    for row in selectable_call_models(models_ini=models_ini, catalog=catalog, key_check=key_check):
        if row["suggested"]:
            return row["key"]
    return ""


@dataclass(frozen=True)
class VoiceOffer:
    """VersaVoice AI's answer on its live calling for the owner's account.

    ``offered`` is None while there is no answer, or the answer kept is older than
    VOICE_OFFER_KEPT_SECONDS: the machine does not guess, the next call asks.
    """
    offered: bool | None = None
    reason: str = ""
    model: str = ""
    model_name: str = ""
    thinking_levels: tuple = ()
    at: int = 0
    # What a minute of a call takes from the balance, in Neural Credits. VersaVoice AI
    # sends it; the machine holds no figure of its own. None while it has not said.
    credits_per_minute: float | None = None


def _credits_per_minute(value) -> float | None:
    """The figure VersaVoice AI sent, or None when it is not an amount."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if 0 < value < 100000 else None


def credits_text(amount: float) -> str:
    """An amount of Neural Credits as the screens write it: plain digits, two decimals."""
    return f"{amount:.2f}"


def voice_offer_path() -> str:
    return os.environ.get("AGICTL_VV_VOICE_OFFER") or os.path.join(
        agent_paths.state_dir(agent_paths.COA), VOICE_OFFER_FILE)


def voice_offer_from(raw, at: int) -> VoiceOffer | None:
    """What VersaVoice AI sent (`liveCallVoice`) as an offer, or None when it is not one."""
    if not isinstance(raw, dict) or not isinstance(raw.get("offered"), bool):
        return None
    levels = raw.get("thinkingLevels")
    levels = tuple(level for level in VOICE_THINKING_LEVELS
                   if isinstance(levels, list) and level in levels)
    model = str(raw.get("model") or "").strip()[:60]
    return VoiceOffer(
        offered=raw["offered"],
        reason=str(raw.get("reason") or "").strip()[:40],
        model=model,
        model_name=str(raw.get("modelName") or "").strip()[:60] or model,
        thinking_levels=levels,
        at=int(at),
        credits_per_minute=_credits_per_minute(raw.get("creditsPerMinute")),
    )


def write_voice_offer(raw, path: str | None = None, now: int | None = None) -> bool:
    """Keep VersaVoice AI's answer with the time it came. False when it is not an answer,
    or the file cannot be written. Written whole, through a new file beside it: the sync
    writes it as watchdog or root, and replacing a file needs the folder, not the old file."""
    offer = voice_offer_from(raw, int(time.time()) if now is None else now)
    if offer is None:
        return False
    path = path or voice_offer_path()
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump({"offered": offer.offered, "reason": offer.reason, "model": offer.model,
                       "modelName": offer.model_name, "thinkingLevels": list(offer.thinking_levels),
                       "creditsPerMinute": offer.credits_per_minute, "at": offer.at}, handle)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
        return True
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        return False


def voice_offer_refused(path: str | None = None, now: int | None = None) -> bool:
    """VersaVoice AI refused a call on its voice as not offered: keep that answer. What is
    known of its model, its thinking levels and what a minute takes stays."""
    path = path or voice_offer_path()
    kept = read_voice_offer(path, now)
    return write_voice_offer({"offered": False, "reason": "not_open", "model": kept.model,
                              "modelName": kept.model_name,
                              "thinkingLevels": list(kept.thinking_levels),
                              "creditsPerMinute": kept.credits_per_minute}, path, now)


def read_voice_offer(path: str | None = None, now: int | None = None) -> VoiceOffer:
    """The answer kept. Not known (``offered`` None) when there is none, it cannot be read,
    or it is older than VOICE_OFFER_KEPT_SECONDS."""
    try:
        with open(path or voice_offer_path(), encoding="utf-8") as handle:
            data = json.load(handle)
        at = int(data.get("at") or 0)
    except (OSError, ValueError, TypeError, AttributeError, OverflowError):
        # OverflowError: a damaged file whose time is not a finite number.
        return VoiceOffer()
    offer = voice_offer_from(data, at)
    if offer is None:
        return VoiceOffer()
    now = int(time.time()) if now is None else now
    if not 0 <= now - at <= VOICE_OFFER_KEPT_SECONDS:
        return VoiceOffer(None, "", offer.model, offer.model_name, offer.thinking_levels, at,
                          offer.credits_per_minute)
    return offer


def resolve_voice_route(chosen: str, offered: bool | None, openai_key: bool) -> str:
    """The route a call takes, or "" when neither can be used (§3.17, the route table).

    The chosen one when it can be used, else the other one. VersaVoice AI's route counts
    as usable until VersaVoice AI has said it is not offered: with no answer the call
    itself asks.
    """
    versavoice = offered is not False
    if snap_voice_route(chosen) == OPENAI_ROUTE:
        if openai_key:
            return OPENAI_ROUTE
        return VERSAVOICE_ROUTE if versavoice else ""
    if versavoice:
        return VERSAVOICE_ROUTE
    return OPENAI_ROUTE if openai_key else ""


@dataclass(frozen=True)
class VoiceRouteState:
    """One of the two routes on this machine."""
    route: str
    usable: bool
    reason: str = ""        # VERSAVOICE_NOT_OFFERED / OPENAI_NO_KEY, "" when usable
    model: str = ""         # the model's id; "" when VersaVoice AI has not named its own yet
    model_name: str = ""
    # Neural Credits a minute, as VersaVoice AI sent it; None where nothing is taken from
    # that balance, or it has not said.
    credits_per_minute: float | None = None

    def words(self, key: str) -> str:
        return ROUTE_WORDS[self.route][key]

    def beside(self) -> str:
        """The text beside this choice: its model, and how it is paid or why it cannot be
        used. With what a minute takes, when VersaVoice AI has sent it."""
        second = self.words("paid") if self.usable else "not available: " + self.words("unusable")
        if self.usable and self.credits_per_minute is not None:
            second += f", {credits_text(self.credits_per_minute)} Neural Credits a minute"
        return f"{self.model_name} · {second}" if self.model_name else second


@dataclass(frozen=True)
class VoiceRouting:
    """The choice, what each route can do here, and the one calls run on now."""
    chosen: str
    route: str              # "" when neither can be used
    versavoice: VoiceRouteState
    openai: VoiceRouteState
    confirmed: bool = True  # False while VersaVoice AI has not answered for this account
    thinking: str = DEFAULT_VOICE_THINKING
    thinking_levels: tuple = ()   # the levels VersaVoice AI takes; () while it has not said

    def state(self, route: str) -> VoiceRouteState:
        return self.versavoice if route == VERSAVOICE_ROUTE else self.openai

    def thinking_refused(self) -> str:
        """Why a call on VersaVoice AI's route cannot start with the stored Voice thinking;
        "" when it can. VersaVoice AI refuses a level it does not take, so the setting is
        to be changed: no other level is used in its place."""
        if not self.thinking_levels or self.thinking in self.thinking_levels:
            return ""
        return (f"Voice thinking '{self.thinking}' is not a level VersaVoice AI takes "
                f"({', '.join(self.thinking_levels)}): change it in agitop, Settings, Live Call")

    def reasons(self) -> list[str]:
        """Why no call can run; [] when one can. With neither route usable, one reason
        for each."""
        if not self.route:
            return [state.words("gate") for state in (self.versavoice, self.openai)]
        if self.route == VERSAVOICE_ROUTE and self.thinking_refused():
            return [self.thinking_refused()]
        return []

    def in_use(self) -> str:
        """`calls run on VersaVoice AI (Gemini Live 1)`, with why when that is not the
        chosen one; "" when neither can be used."""
        if not self.route:
            return ""
        state = self.state(self.route)
        text = "calls run on " + state.words("in_use")
        if state.model_name:
            text += f" ({state.model_name})"
        if self.route != self.chosen:
            text += ". " + self.state(self.chosen).words("chosen_unusable")
        elif self.route == VERSAVOICE_ROUTE and not self.confirmed:
            text += ". VersaVoice AI has not confirmed it for this account yet: the first call does"
        return text

    def services_for_coa(self) -> dict[str, str]:
        """Each service in words for COA, by route: the call tool's answer names the one a
        call runs on (LVC-84)."""
        named = {VERSAVOICE_ROUTE: "VersaVoice AI", OPENAI_ROUTE: "the Primary User's own OpenAI key"}
        out = {}
        for state in (self.versavoice, self.openai):
            out[state.route] = named[state.route] + (f" ({state.model_name})" if state.model_name else "")
        return out

    def app_view(self) -> dict:
        """What the app is told (the Machine section's "Calls run on")."""
        return {
            "route": self.route,
            "routes": {state.route: {"usable": state.usable, "reason": state.reason,
                                     "model": state.model, "modelName": state.model_name}
                       for state in (self.versavoice, self.openai)},
        }


def voice_model_name(model: str) -> str:
    """The name the screens show for an OpenAI voice model: its own, or the id."""
    model = (model or "").strip()
    return VOICE_MODEL_NAMES.get(model, model)


def voice_routing(
    settings: LiveCallSettings | None = None,
    *,
    offer: VoiceOffer | None = None,
    key_check: Callable[[str], bool] | None = None,
) -> VoiceRouting:
    """What calls run on here: the setting, VersaVoice AI's answer, and the OpenAI key."""
    settings = settings or read_settings()
    offer = offer if offer is not None else read_voice_offer()
    keyed = bool((key_check or default_key_check)(VOICE_PROVIDER))
    offered = offer.offered is not False
    return VoiceRouting(
        chosen=settings.voice_route,
        route=resolve_voice_route(settings.voice_route, offer.offered, keyed),
        versavoice=VoiceRouteState(VERSAVOICE_ROUTE, offered, "" if offered else VERSAVOICE_NOT_OFFERED,
                                   offer.model, offer.model_name, offer.credits_per_minute),
        openai=VoiceRouteState(OPENAI_ROUTE, keyed, "" if keyed else OPENAI_NO_KEY,
                               settings.voice_model, voice_model_name(settings.voice_model)),
        confirmed=offer.offered is not None,
        thinking=settings.voice_thinking,
        thinking_levels=offer.thinking_levels,
    )


@dataclass
class GateResult:
    ok: bool
    reasons: list[str] = field(default_factory=list)
    settings: LiveCallSettings | None = None
    call_model: str = ""
    call_provider: str = ""
    routing: VoiceRouting | None = None

    def summary(self) -> str:
        return "ready" if self.ok else "; ".join(self.reasons)

    @property
    def voice_route(self) -> str:
        """The route a call placed now takes; "" when neither can be used."""
        return self.routing.route if self.routing else ""


def evaluate_gate(
    agent_name: str,
    *,
    settings: LiveCallSettings | None = None,
    models_ini: str | None = None,
    catalog: dict | None = None,
    key_check: Callable[[str], bool] = default_key_check,
    offer: VoiceOffer | None = None,
) -> GateResult:
    """Every condition that must hold before the call tool is offered (rules 14 + 16).

    Rule 16: a voice route is ready (`voice_routing`). ``offer`` is VersaVoice AI's
    answer; the one kept on this machine when it is not given.
    """
    settings = settings or read_settings()
    reasons: list[str] = []
    if (agent_name or "").strip().lower() != CALL_AGENT:
        reasons.append("only COA can place calls")
    if not settings.enabled:
        reasons.append("Live Call is off ([features] live_call)")
    routing = voice_routing(settings, offer=offer, key_check=key_check)
    reasons.extend(routing.reasons())

    call_model = settings.call_model
    call_provider = ""
    if not call_model:
        reasons.append("no call model set ([live_call] call_model)")
    else:
        if not is_call_capable(call_model, models_ini):
            reasons.append(f"call model '{call_model}' is not call-capable")
        cat = catalog if catalog is not None else load_catalog(models_ini)
        entry = cat.get(call_model)
        if not entry:
            reasons.append(f"call model '{call_model}' is not in the catalog")
        elif not entry.get("enabled"):
            reasons.append(f"call model '{call_model}' is disabled")
        else:
            call_provider = entry.get("provider") or ""
            if not key_check(call_provider):
                reasons.append(f"call model provider '{call_provider}' has no API key")

    return GateResult(
        ok=not reasons,
        reasons=reasons,
        settings=settings,
        call_model=call_model,
        call_provider=call_provider,
        routing=routing,
    )


def validate_setting(section: str, key: str, value: str, *, models_ini: str | None = None,
                     catalog: dict | None = None) -> tuple[bool, str, str]:
    """Validate one Live Call setup.ini write → (ok, error, normalized value)."""
    section, key, value = section.strip().lower(), key.strip().lower(), str(value).strip()
    if section == "features" and key == FEATURE_KEY:
        if value.lower() not in ("true", "false"):
            return False, "features.live_call must be 'true' or 'false'", value
        return True, "", value.lower()
    if section != LIVE_CALL_SECTION:
        return True, "", value
    if key == "call_model":
        if not value:
            return True, "", ""
        if not is_call_capable(value, models_ini):
            return False, f"'{value}' is not a call-capable model (models.ini [catalog_live_call])", value
        cat = catalog if catalog is not None else load_catalog(models_ini)
        entry = cat.get(value)
        if not entry or not entry.get("enabled"):
            return False, f"'{value}' is not an enabled model in the live catalog", value
        return True, "", value
    if key == "voice_model":
        return (True, "", value) if value else (False, "voice_model cannot be empty", value)
    if key == "voice_route":
        if value.lower() not in VOICE_ROUTES:
            return False, "voice_route must be one of " + ", ".join(VOICE_ROUTES), value
        return True, "", value.lower()
    if key == "voice_thinking":
        if value.lower() not in VOICE_THINKING_LEVELS:
            return False, "voice_thinking must be one of " + ", ".join(VOICE_THINKING_LEVELS), value
        return True, "", value.lower()
    if key == "reasoning_effort":
        if value.lower() not in CALL_REASONING_CHOICES:
            return False, "reasoning_effort must be one of " + ", ".join(CALL_REASONING_CHOICES), value
        return True, "", value.lower()
    if key == "narrate_progress":
        if value.lower() not in ("true", "false"):
            return False, "narrate_progress must be 'true' or 'false'", value
        return True, "", value.lower()
    if key == "max_minutes":
        allowed = ", ".join(str(c) for c in MAX_MINUTES_CHOICES)
        try:
            number = int(value)
        except ValueError:
            return False, f"max_minutes must be one of {allowed}", value
        if number not in MAX_MINUTES_CHOICES:
            return False, f"max_minutes must be one of {allowed}", value
        return True, "", str(number)
    bounds = {"join_timeout_seconds": JOIN_TIMEOUT_RANGE,
              "calls_per_cycle": CALLS_PER_CYCLE_RANGE}.get(key)
    if bounds:
        try:
            number = int(value)
        except ValueError:
            return False, f"{key} must be a whole number", value
        if not bounds[0] <= number <= bounds[1]:
            return False, f"{key} must be between {bounds[0]} and {bounds[1]}", value
        return True, "", str(number)
    return False, f"unknown live_call key '{key}'", value


def site_layer_value(key: str, enabled: bool, shipped: set[str]) -> str | None:
    """Value to write in ``[catalog_live_call_custom]`` for a toggle, or None to clear.

    A key that matches the shipped state needs no site row.
    """
    if enabled == (key in shipped):
        return None
    return "true" if enabled else "false"


def shipped_call_capable_keys(models_ini: str | None = None) -> set[str]:
    path = models_ini or resolve_models_ini_path()
    return {k for k, v in _read_raw_section(path, CALL_CAPABLE_SECTION).items() if _truthy(v)}
