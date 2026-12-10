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
LISTEN_MINUTES = (0, 5, 10, 15, 30)     # agent_limits.LISTEN_MINUTES_CHOICES
SYNC_INTERVALS = ("off", "5min", "15min", "30min", "1hr", "3hr", "6hr", "12hr", "1d", "2d", "1w")
# The settings the app may change, and what a value must be.
SETTINGS = {
    "features.live_link": "bool",
    "features.live_call": "bool",
    "live_chat.idle_minutes": "minutes",
    "versavoice.sync_interval": "interval",
}
KINDS = tuple(AGENT_KINDS) + ("lifeline", "setting", "refresh")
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
    return None


def commands_for(request: dict, agents: dict, live_call_blocked: str = ""):
    """([argv, …], "") for a request, or (None, why not).

    `agents` maps each registry name to {"protected": bool}. An argv is what
    follows `agictl` on the command line. `live_call_blocked` is why Live Call
    cannot run on this machine ("" when it can): it is then not switched on.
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
    if kind == "lifeline":
        value = request.get("value")
        if not isinstance(value, bool):
            return None, "Lifeline can be switched on or off only."
        return [["system", "lifeline", "on" if value else "off"]], ""
    key = request.get("setting")
    rule = SETTINGS.get(key) if isinstance(key, str) else None
    if rule is None:
        return None, "This setting cannot be changed from the app."
    text = _setting_value(rule, request.get("value"))
    if text is None:
        return None, "That value does not fit this setting."
    if key == "features.live_call" and text == "true" and live_call_blocked:
        return None, f"Live Call is not set up on this machine: {live_call_blocked}. Set it up in agitop."
    section, name = key.split(".", 1)
    return [["system", "config", "set-ini", section, name, text]], ""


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


def apply(requests, agents: dict, run, done_path: str, live_call_blocked: str = "") -> list:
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
            commands, why = commands_for(request, agents, live_call_blocked)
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

    `rows` are (name, status, inactive, protected). An agent waiting for approval
    has no VersaVoice account yet, so it is listed by name with an empty uid.
    """
    out = []
    for name, status, inactive, protected in rows:
        out.append({
            "name": name,
            "uid": name_to_uid.get(name, ""),
            "status": status or "",
            "inactive": bool(inactive),
            "protected": bool(protected),
            "pausedUntil": holds.get(name),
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
