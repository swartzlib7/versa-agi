"""Requests from the VersaVoice app, applied on this machine (state_realtime_link.md §3.3).

The Primary User presses something in the app: approve an agent, disable one,
switch Lifeline off. The app writes a small request on this machine's record.
`agictl system sync-instance` fetches the open requests and hands them here.

The app never sends a command. A request has a kind, and each kind is one
fixed `agictl` command, the one agitop runs for the same button. Rules:

1. A kind this version does not know is answered `failed`. Nothing is guessed.
2. A request is applied once. Its id is kept before the command runs, so a
   report that was lost does not run it again.
3. A request older than an hour is not applied; it is answered `expired`.
4. The agent is one this machine has in its registry, by the name the machine
   itself sent up. A name that is not there is refused.
"""

import json
import os
import re

MAX_AGE_SECONDS = 3600
KEPT_IDS = 300
DONE_FILE = ".vv_requests_done"
# What the app was last told about this machine (RL-35): {"sent", "tried", "triedAt"}.
SHOWN_STATE_FILE = ".vv_instance_state"
# A changed state that could not be sent is tried again this often, not every minute.
SHOWN_STATE_RETRY_SECONDS = 300
# The agent states that stand until someone acts. Every other status is the
# agent at work or at rest (`active`, `idle`, or a word it wrote itself with
# `agent status set`) and changes cycle by cycle.
STANDING_STATUSES = frozenset({
    "pending_approval", "removal_requested", "circuit_breaker", "halted", "ide", "invalid_config",
})

AGENT_KINDS = {
    "agent_approve": [["agent", "approve"]],
    "agent_activate": [["agent", "activate"]],
    # Stop it now. `agent kill` also keeps Lifeline from starting it again.
    "agent_halt": [["agent", "kill"]],
    # Let the running cycle finish; Lifeline does not start it again.
    "agent_disable": [["agent", "deactivate"]],
    "agent_chat_close": [["agent", "chat-close"]],
    "agent_remove_confirm": [["agent", "confirm-remove"]],
    "agent_remove_cancel": [["agent", "cancel-remove"]],
}
LISTEN_MINUTES = (0, 5, 10, 15, 30, 45)  # agent_limits.LISTEN_MINUTES_CHOICES
SYNC_INTERVALS = ("off", "5min", "15min", "30min", "1hr", "3hr", "6hr", "12hr", "1d", "2d", "1w")
CALL_MINUTES = (5, 10, 15, 25, 45, 60)  # live_call_config.MAX_MINUTES_CHOICES
CALLS_PER_CYCLE = (1, 5)                # live_call_config.CALLS_PER_CYCLE_RANGE
VOICE_ROUTES = ("versavoice", "openai")  # live_call_config.VOICE_ROUTES
# The settings the app may change, and what a value must be.
SETTINGS = {
    "features.live_link": "bool",
    "features.live_call": "bool",
    "live_chat.idle_minutes": "minutes",
    # Longest Live Call and calls per cycle, as agitop offers them (System Settings, Live Call).
    "live_call.max_minutes": "call_minutes",
    "live_call.calls_per_cycle": "call_count",
    # What calls run on: VersaVoice AI, or the owner's own OpenAI key (agitop's "Calls run on").
    "live_call.voice_route": "voice_route",
    "versavoice.sync_interval": "interval",
}
# COA's name in the registry (agent_paths.COA), whatever its account is called.
COA_AGENT = "coa"
# `ide`: COA's IDE mode on or off (state_coa_ide_mode.md §3.3). What the app
# asks is the Primary User's own act, so it may turn the mode on as well as off.
# `agent_comms`: a subagent's External Comms on or off (`value`), RL-38. COA always has them.
KINDS = tuple(AGENT_KINDS) + ("agent_comms", "lifeline", "setting", "ide", "refresh")
# Seconds a command may take. Turning IDE mode on writes the session file
# through Lifeline (up to three minutes there) and tries the login.
COMMAND_SECONDS = 120
IDE_ON_SECONDS = 300
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")


def _setting_value(rule: str, value):
    """The text set-ini gets for this value, or None when the value does not fit."""
    if rule == "bool":
        return {True: "true", False: "false"}.get(value) if isinstance(value, bool) else None
    if rule == "minutes":
        # The values agitop offers for Chat listening (0 = Off); nothing in between.
        ok = isinstance(value, int) and not isinstance(value, bool) and value in LISTEN_MINUTES
        return str(value) if ok else None
    if rule == "interval":
        return value if value in SYNC_INTERVALS else None
    if rule == "voice_route":
        return value if isinstance(value, str) and value in VOICE_ROUTES else None
    whole = isinstance(value, int) and not isinstance(value, bool)
    if rule == "call_minutes":
        return str(value) if whole and value in CALL_MINUTES else None
    if rule == "call_count":
        return str(value) if whole and CALLS_PER_CYCLE[0] <= value <= CALLS_PER_CYCLE[1] else None
    return None


def commands_for(request: dict, agents: dict, live_call_blocked: str = "", voice_routes=None):
    """([argv, …], "") for a request, or (None, why not).

    `agents` maps each registry name to {"protected": bool}. An argv is what
    follows `agictl` on the command line. `live_call_blocked` is why Live Call
    cannot run on this machine ("" when it can): it is then not switched on.
    `voice_routes` says for each thing calls can run on why it cannot be used
    here ("" when it can): one that cannot is not chosen.
    """
    kind = request.get("kind")
    if kind not in KINDS:
        return None, "This Versa AGi version does not know this request. Update Versa AGi."
    if kind == "refresh":
        return [], ""
    if kind in AGENT_KINDS:
        name = request.get("agent")
        if not isinstance(name, str) or name not in agents:
            return None, "There is no agent of that name on this machine."
        if kind == "agent_disable" and agents[name].get("protected"):
            return None, "This agent cannot be disabled. Switch Lifeline off to stop it."
        return [argv + [name] for argv in AGENT_KINDS[kind]], ""
    if kind == "agent_comms":
        name, value = request.get("agent"), request.get("value")
        if not isinstance(name, str) or name not in agents:
            return None, "There is no agent of that name on this machine."
        if agents[name].get("protected"):
            return None, "This agent always has External Comms."
        if not isinstance(value, bool):
            return None, "External Comms can be switched on or off only."
        return [["agent", "toggle-comms", name, "--on" if value else "--off"]], ""
    if kind == "lifeline":
        value = request.get("value")
        if not isinstance(value, bool):
            return None, "Lifeline can be switched on or off only."
        return [["system", "lifeline", "on" if value else "off"]], ""
    if kind == "ide":
        value = request.get("value")
        if not isinstance(value, bool):
            return None, "IDE mode can be turned on or off only."
        return [["agent", "ide", "on" if value else "off", COA_AGENT]], ""
    key = request.get("setting")
    rule = SETTINGS.get(key) if isinstance(key, str) else None
    if rule is None:
        return None, "This setting cannot be changed from the app."
    text = _setting_value(rule, request.get("value"))
    if text is None:
        return None, "That value does not fit this setting."
    if key == "features.live_call" and text == "true" and live_call_blocked:
        return None, f"Live Call is not set up on this machine: {live_call_blocked}. Set it up in agitop."
    if key == "live_call.voice_route" and (voice_routes or {}).get(text):
        return None, str(voice_routes[text])[:300]
    section, name = key.split(".", 1)
    return [["system", "config", "set-ini", section, name, text]], ""


def command_seconds(argv) -> int:
    """How long one command of a request may run."""
    return IDE_ON_SECONDS if list(argv[:3]) == ["agent", "ide", "on"] else COMMAND_SECONDS


def load_done(path: str) -> dict:
    """{request id: result or None}. None means it was started and no result was kept."""
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_done(path: str, done: dict) -> None:
    kept = dict(list(done.items())[-KEPT_IDS:])
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(kept, handle)
    os.replace(tmp, path)


def apply(requests, agents: dict, run, done_path: str, live_call_blocked: str = "",
          voice_routes=None) -> list:
    """Apply each open request once. Returns [{id, status, message}] to report.

    `run(argv)` runs one agictl command and returns (ok, message).
    status is `done`, `failed` or `expired`.
    """
    done = load_done(done_path)
    results = []
    for request in requests or []:
        if not isinstance(request, dict):
            continue
        rid = request.get("id")
        if not isinstance(rid, str) or not _ID.fullmatch(rid):
            continue
        if rid in done:
            # Seen before: the report did not arrive, or the command was cut short.
            results.append({"id": rid, **(done[rid] or {
                "status": "failed",
                "message": "The machine was interrupted while applying this. Look at the state shown and ask again if needed."})})
            continue
        age = request.get("ageSeconds")
        if not isinstance(age, (int, float)) or isinstance(age, bool) or age > MAX_AGE_SECONDS or age < -300:
            result = {"status": "expired", "message": "The machine received this more than an hour after it was asked."}
        else:
            commands, why = commands_for(request, agents, live_call_blocked, voice_routes)
            if commands is None:
                result = {"status": "failed", "message": why}
            else:
                done[rid] = None
                try:
                    save_done(done_path, done)      # rule 2: kept before the command runs
                except OSError:
                    results.append({"id": rid, "status": "failed",
                                    "message": "The machine could not keep a record of this request, so it did not apply it."})
                    done.pop(rid, None)
                    continue
                result = {"status": "done", "message": ""}
                for argv in commands:
                    ok, message = run(argv)
                    if not ok:
                        result = {"status": "failed", "message": str(message or "The command failed.")[:300]}
                        break
        done[rid] = result
        try:
            save_done(done_path, done)
        except OSError:
            pass
        results.append({"id": rid, **result})
    return results


# ── What the machine sends up so the app can show it (RL-21) ─────────────────

LINK_STATE_FILE = "/var/lib/versa-agi/link_state"
LINK_FRESH_SECONDS = 120          # the limit lifeline.sh and agitop use
SPAWN_HOLD_DIR = "/tmp"
_HOLD_NAME = re.compile(r"versa_agi_([A-Za-z0-9][A-Za-z0-9_-]{0,63})\.cooldown")


def link_state(path: str = LINK_STATE_FILE, now=None) -> dict:
    """{state, detail} as the link service last reported it: up, down, off, or none."""
    import time
    now = int(time.time()) if now is None else now
    try:
        stamp = int(os.stat(path).st_mtime)
        with open(path, encoding="utf-8") as handle:
            words = handle.readline().strip().split(" ", 2)
    except (OSError, ValueError):
        return {"state": "none", "detail": ""}
    state = words[0] if words and words[0] in ("up", "down", "off") else "none"
    detail = words[2] if len(words) > 2 else ""
    if state == "up" and now - stamp > LINK_FRESH_SECONDS:
        return {"state": "down", "detail": f"no report for {(now - stamp) // 60} min"}
    return {"state": state, "detail": detail[:200]}


def spawn_holds(directory: str = SPAWN_HOLD_DIR, now=None) -> dict:
    """{agent name: epoch the pause ends} for pauses still running (quota or rate limit)."""
    import glob
    import time
    now = int(time.time()) if now is None else now
    holds = {}
    for path in glob.glob(os.path.join(directory, "versa_agi_*.cooldown")):
        match = _HOLD_NAME.fullmatch(os.path.basename(path))
        if not match:
            continue
        try:
            with open(path, encoding="utf-8") as handle:
                until = int(handle.read().strip())
        except (OSError, ValueError):
            continue
        if until > now:
            holds[match.group(1)] = until
    return holds


def agent_states(rows, name_to_uid: dict, holds: dict) -> list:
    """One entry per agent of the registry, for the app's agent cards.

    `rows` are (name, status, inactive, protected, can_message_connections). An
    agent waiting for approval has no VersaVoice account yet, so it is listed by
    name with an empty uid. A protected agent always has External Comms (RL-38).
    """
    out = []
    for name, status, inactive, protected, comms in rows:
        out.append({
            "name": name,
            "uid": name_to_uid.get(name, ""),
            "status": status or "",
            "inactive": bool(inactive),
            "protected": bool(protected),
            "pausedUntil": holds.get(name),
            "externalComms": bool(protected) or bool(comms),
        })
    return out


def live_call_blocked(reasons) -> str:
    """Why Live Call could not run if it were switched on; "" when it could.

    `reasons` are the Live Call gate's. "It is off" is not one: that is the
    switch itself.
    """
    kept = [r for r in reasons or [] if not str(r).startswith("Live Call is off")]
    return "; ".join(str(r) for r in kept)[:300]


def credit(view: dict) -> list:
    """Provider credit for the app: [{provider, balanceUsd, level, checkedAt}]. No key ever."""
    out = []
    for provider, entry in sorted((view.get("providers") or {}).items()):
        balance = entry.get("balance_usd")
        out.append({
            "provider": provider,
            "balanceUsd": balance if isinstance(balance, (int, float)) and not isinstance(balance, bool) else None,
            "level": str(entry.get("level") or ""),
            "name": str(entry.get("name") or provider),
            "checkedAt": entry.get("read_at"),
            "error": str(entry.get("error") or "")[:200],
        })
    return out


def _epoch(text):
    """A stored UTC time (`2026-12-14T10:00:00Z`) as seconds, or None."""
    from datetime import datetime, timezone
    try:
        moment = datetime.fromisoformat(str(text or "").strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return int(moment.timestamp())


def _count(value):
    """A positive whole number, or None."""
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def ide_state(status, state) -> dict:
    """COA's IDE mode for the app: on or off, since when, and its loop's terms.

    `status` is COA's status in the registry; `state` is what `agictl agent
    ide` keeps (ide_state.json). Every field is always there, None where there
    is nothing to say: the VersaVoice API merges what it is sent, so a field
    left out would keep the value of an earlier session. No path, no account
    name and no time of the last check (that changes with every check).
    """
    on = str(status or "").strip() == "ide"
    state = state if isinstance(state, dict) else {}
    loop = state.get("loop") if on and isinstance(state.get("loop"), dict) else {}
    ended = bool(loop.get("ended_at"))
    running = bool(loop) and not ended
    return {
        "mode": "on" if on else "off",
        "since": _epoch(state.get("last_on")) if on else None,
        "loop": {
            "armed": running,
            "ended": ended,
            "everyMinutes": _count(loop.get("every_minutes")) if running else None,
            "endsAt": _epoch(loop.get("ends_at")) if running else None,
            "idleLimit": _count(loop.get("max_idle")) if running else None,
        },
    }


# ── A change made on this machine reaches the app (RL-35) ──────────────────

def shown_state_fingerprint(system: dict, agents: list) -> str:
    """One short text for what the app shows about this machine and its agents.

    The sync sends the machine's state when this text differs from the one sent
    last, so a switch changed in agitop or with agictl shows in the app within a
    minute. Left out on purpose, because they change without anyone changing a
    setting: credit, the link's detail text, and an agent going from resting
    to working and back (only a status in STANDING_STATUSES counts). IDE mode
    is in: it and its loop change only when someone turns them on or off, or
    the loop runs out. So is each agent's External Comms (RL-38), and what
    calls run on with what each of the two can do here (`liveCallVoice`): that
    changes when the choice, the OpenAI key or VersaVoice AI's answer does.
    """
    import hashlib
    system = system if isinstance(system, dict) else {}
    link = system.get("link") if isinstance(system.get("link"), dict) else {}
    rows = []
    for agent in agents or []:
        if not isinstance(agent, dict):
            continue
        status = str(agent.get("status") or "")
        rows.append([
            str(agent.get("name") or ""),
            status if status in STANDING_STATUSES else "",
            bool(agent.get("inactive")),
            bool(agent.get("protected")),
            agent.get("pausedUntil"),
            bool(agent.get("externalComms")),
        ])
    shown = {
        "version": system.get("version"),
        "requests": list(system.get("requests") or []),
        "lifeline": system.get("lifeline"),
        "link": link.get("state"),
        "settings": system.get("settings"),
        "liveCallBlocked": system.get("liveCallBlocked"),
        "liveCallVoice": system.get("liveCallVoice"),
        "ide": system.get("ide"),
        "agents": sorted(rows, key=lambda row: row[0]),
    }
    text = json.dumps(shown, sort_keys=True, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:32]


def read_shown_state(path: str) -> dict:
    """{"sent", "tried", "triedAt"} as last written; {} when there is none or it cannot be read."""
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_shown_state(path: str, state: dict) -> bool:
    """Write the file whole, through a new file beside it.

    Lifeline and the link service write it as watchdog, a sync started by hand
    writes it as root. Replacing the file needs the folder, not the old file,
    so whoever wrote it last does not matter.
    """
    tmp = f"{path}.{os.getpid()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as handle:
            json.dump(state, handle)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
        return True
    except OSError:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        return False


def shown_state_due(fingerprint: str, state: dict, now: int,
                    retry_seconds: int = SHOWN_STATE_RETRY_SECONDS) -> str:
    """Whether the state is to be sent now: "same", "wait" or "send".

    "same": it is what the app was told last. "wait": it changed, sending it
    failed less than `retry_seconds` ago. "send": it changed and is due.
    """
    if fingerprint and fingerprint == state.get("sent"):
        return "same"
    try:
        tried_at = int(state.get("triedAt") or 0)
    except (TypeError, ValueError):
        tried_at = 0
    if fingerprint == state.get("tried") and 0 <= now - tried_at < retry_seconds:
        return "wait"
    return "send"
