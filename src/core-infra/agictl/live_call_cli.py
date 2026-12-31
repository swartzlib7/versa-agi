"""agictl surfaces for the live voice call (state_live_voice_call.md).

- ``model live-call list|set|unset`` — call-capable catalog keys (set/unset: PU or root).
- ``message calls list|show`` — read-only call log (COA, PU, root).
- ``message calls language`` — keep the language a person chose on a call (COA, LVC-43).
- ``message call-bridge …`` — hidden plumbing for harness call mode only. Placing a
  call is a harness tool (D10); these commands refuse any caller that is not the
  COA harness in call mode (``VERSA_CALL_BRIDGE=harness``). Containment is by
  convention, like IDE mode: the harness never exports that variable to agent
  tool processes, and ``_run_agictl`` refuses ``call-bridge``.
"""

from __future__ import annotations

import json
import os
import re
import sys
import uuid

import click

import local_time

import call_log_store
import live_call_config

BRIDGE_ENV = "VERSA_CALL_BRIDGE"
BRIDGE_ENV_VALUE = "harness"
READ_ROLES = ("coa", "watchdog")
# VersaVoice statuses that still block a new call. Local final rows use the
# call-log set (ended / missed / declined / failed).
_CLOUD_OPEN = ("calling", "offered", "connecting", "live")
_LOCAL_FINAL = ("ended", "missed", "declined", "failed")
_STUCK_SCAN = 5
# The service that carries a call's voice (state_live_voice_call.md §3.17).
OPENAI_ROUTE = live_call_config.OPENAI_ROUTE
VERSAVOICE_ROUTE = live_call_config.VERSAVOICE_ROUTE
VOICE_ROUTES = (OPENAI_ROUTE, VERSAVOICE_ROUTE)
# VersaVoice AI's refusals of its own voice, passed on by name.
VOICE_REFUSALS = ("voice_not_offered", "voice_route")


def _caller() -> str:
    return os.getenv("AGICTL_AGENT_USER", "")


def _stdin_text() -> str:
    if sys.stdin is None or sys.stdin.isatty():
        return ""
    return sys.stdin.read()


def _stdin_json() -> dict:
    raw = _stdin_text().strip()
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def register(
    message_group,
    model_group,
    *,
    json_response,
    get_config,
    messages_db_path,
    models_ini_write_targets,
    upsert_ini_entry,
    remove_ini_entry,
    load_catalog,
    write_setting=None,
):
    def _fail(error: str, **extra):
        json_response(False, error=error, **extra)
        sys.exit(1)

    def _require_reader():
        caller = _caller()
        if caller and caller not in READ_ROLES:
            _fail("The call log is available to COA only.")

    def _require_pu_or_root():
        if _caller():
            _fail("Permission denied. Only the Primary User can change call-capable models "
                  "(agitop → Model Manager, or sudo agictl model live-call …).")

    def _require_bridge():
        if os.getenv(BRIDGE_ENV) != BRIDGE_ENV_VALUE or _caller() != live_call_config.CALL_AGENT:
            _fail("Calls are placed only by the harness call tool (agictl_call_pu). "
                  "There is no terminal command for placing a call.")

    def _vv_identity():
        cfg = get_config()
        vv = cfg.get("versavoice", {}) or {}
        token = vv.get("api_token")
        sub = vv.get("sub_account_id")
        if not token or not sub:
            _fail("VersaVoice identity not configured")
        pu_uid = str((cfg.get("primary_user", {}) or {}).get("uid") or "")
        return token, sub, pu_uid

    # ── model live-call ────────────────────────────────────────────────
    @model_group.group("live-call")
    def live_call_models():
        """Call-capable catalog keys for live voice call turns."""

    @live_call_models.command("list")
    def live_call_list():
        """Shipped, site, and effective call-capable keys, plus the selectable set."""
        shipped = sorted(live_call_config.shipped_call_capable_keys())
        effective = sorted(live_call_config.call_capable_keys())
        extra = {}
        try:
            selectable = live_call_config.selectable_call_models()
        except Exception as exc:
            selectable = []
            extra["warning"] = str(exc)
        suggested = next((row["key"] for row in selectable if row.get("suggested")), "")
        json_response(True, shipped=shipped, effective=effective, selectable=selectable,
                      order=live_call_config.call_order(), suggested=suggested,
                      settings=_settings_payload(), **extra)

    def _settings_payload() -> dict:
        s = live_call_config.read_settings()
        return {
            "enabled": s.enabled,
            "call_model": s.call_model,
            "voice_model": s.voice_model,
            "max_minutes": s.max_minutes,
            "join_timeout_seconds": s.join_timeout_seconds,
            "calls_per_cycle": s.calls_per_cycle,
            "reasoning_effort": s.reasoning_effort,
            # What calls run on: the choice, and the one in use now ("" when neither can be).
            "voice_route": s.voice_route,
            "voice_thinking": s.voice_thinking,
            "calls_run_on": live_call_config.voice_routing(s).route,
        }

    def _write_site(key: str, enabled: bool):
        _require_pu_or_root()
        key = (key or "").strip()
        if not key:
            _fail("catalog key required")
        cat = load_catalog()
        if key not in cat:
            _fail(f"'{key}' is not in the live catalog")
        targets = models_ini_write_targets()
        if not targets:
            _fail("models.ini not found")
        shipped = live_call_config.shipped_call_capable_keys(targets[0])
        value = live_call_config.site_layer_value(key, enabled, shipped)
        for path in targets:
            if value is None:
                remove_ini_entry(path, live_call_config.CALL_CAPABLE_SITE_SECTION, key)
            else:
                upsert_ini_entry(path, live_call_config.CALL_CAPABLE_SITE_SECTION, key, value)
        json_response(True, key=key, call_capable=enabled,
                      effective=sorted(live_call_config.call_capable_keys(targets[0])))

    @live_call_models.command("set")
    @click.argument("key")
    def live_call_set(key):
        """Mark a catalog key call-capable (PU/root)."""
        _write_site(key, True)

    @live_call_models.command("unset")
    @click.argument("key")
    def live_call_unset(key):
        """Remove a catalog key from the call-capable set (PU/root)."""
        _write_site(key, False)

    @live_call_models.command("use")
    @click.argument("key", required=False, default="")
    @click.option("--reasoning", type=click.Choice(list(live_call_config.CALL_REASONING_CHOICES)), default=None,
                  help="Reasoning level asked of the call model on a call.")
    def live_call_use(key, reasoning):
        """Choose the call model, the reasoning level on a call, or both (Primary User, root, or COA).

        COA may do this when the Primary User asks. The key must be call-capable, enabled, and
        its provider must have a key. Marking a model call-capable stays with the Primary User.
        """
        caller = _caller()
        if caller and caller != live_call_config.CALL_AGENT:
            _fail("Permission denied. Only the Primary User or COA can change the call model.")
        key = (key or "").strip()
        if not key and not reasoning:
            _fail("Give a call model key, --reasoning, or both. See: agictl model live-call list")
        if write_setting is None:
            _fail("Settings cannot be written from here.")
        before = live_call_config.read_settings()
        changed = {}
        if key:
            choices = {row["key"]: row for row in live_call_config.selectable_call_models()}
            if key not in choices:
                ok, err, _value = live_call_config.validate_setting(
                    live_call_config.LIVE_CALL_SECTION, "call_model", key)
                _fail(err if not ok else
                      f"'{key}' cannot run a call here: its provider has no API key.",
                      selectable=sorted(choices))
            ok, err = write_setting(live_call_config.LIVE_CALL_SECTION, "call_model", key)
            if not ok:
                _fail(err or "Could not save the call model")
            changed["call_model"] = {"was": before.call_model, "now": key, "display": choices[key]["display"]}
        if reasoning:
            ok, err = write_setting(live_call_config.LIVE_CALL_SECTION, "reasoning_effort", reasoning)
            if not ok:
                _fail(err or "Could not save the reasoning level")
            changed["reasoning_effort"] = {"was": before.reasoning_effort, "now": reasoning}
        after = live_call_config.read_settings()
        gate = live_call_config.evaluate_gate(live_call_config.CALL_AGENT, settings=after)
        json_response(True, changed=changed, settings=_settings_payload(),
                      ready=gate.ok, not_ready=gate.reasons,
                      applies="From COA's next cycle. A cycle that is already running keeps the "
                              "call model it started with.")

    # ── message calls (read-only) ──────────────────────────────────────
    @message_group.group("calls")
    def calls_group():
        """Read the live voice call log (COA)."""

    @calls_group.command("list")
    @click.option("--limit", type=int, default=20, show_default=True)
    def calls_list(limit):
        """Recent calls: id, time, status, reason, voice seconds."""
        _require_reader()
        rows = call_log_store.list_calls(messages_db_path(), live_call_config.CALL_AGENT, limit=max(1, min(limit, 200)))
        print(json.dumps(local_time.localize(rows), indent=2, default=str))

    @calls_group.command("show")
    @click.argument("call_id")
    def calls_show(call_id):
        """One call with its transcript and what was done during it."""
        _require_reader()
        row = call_log_store.get_call(messages_db_path(), call_id)
        if not row:
            _fail(f"Call '{call_id}' not found")
        transcript = call_log_store.transcript_text(row.pop("transcript", []))
        delegations = row.pop("delegations", [])
        print(json.dumps({"call": local_time.localize(row), "transcript": transcript, "delegations": delegations},
                         indent=2, default=str, ensure_ascii=False))

    @calls_group.command("language")
    @click.argument("call_id")
    @click.argument("language")
    def calls_language(call_id, language):
        """Keep the language the person chose on this call for later calls (LVC-43).

        LANGUAGE is `en` for English or a VersaVoice language code (`af`, `pt`, …).
        It is saved on their VersaVoice profile, so every later call with them starts
        in it. Only for a call they were on.
        """
        _require_reader()
        code = (language or "").strip().lower()
        if not (2 <= len(code) <= 3 and code.isalpha() and code.isascii()):
            _fail("LANGUAGE is en or a VersaVoice language code, e.g. af or pt.")
        row = call_log_store.get_call(messages_db_path(), call_id)
        if not row:
            _fail(f"Call '{call_id}' not found")
        token, sub, _pu_uid = _vv_identity()
        from comms import call_language

        resp = call_language(token, sub, call_id, code, callee_uid=str(row.get("callee_uid") or ""))
        if not resp:
            _fail("VersaVoice call service unreachable", code="vv_unreachable")
        if not resp.get("success"):
            _fail(resp.get("message") or resp.get("error") or "VersaVoice refused it")
        json_response(True, call_id=call_id, call_language=code,
                      note="Saved on their VersaVoice profile. Later calls with them start in it; "
                           "they can change it on the app's Language screen.")

    # ── message app-call (hidden: the link service's part of a call from the app) ──
    @message_group.group("app-call", hidden=True)
    def app_call():
        """A call the Primary User started in the VersaVoice app (not an agent command)."""

    @app_call.command("settle")
    @click.argument("call_id")
    @click.option("--at", "at_seconds", type=float, required=True,
                  help="When the call was started, in seconds since 1970.")
    def app_call_settle(call_id, at_seconds):
        """What became of the call. One COA did not take becomes a notice from Lifeline in
        COA's inbox, once (§3.17, LVC-59). The link service runs this, as watchdog, when
        the call's 60 seconds are over."""
        if _caller() not in ("", "watchdog"):
            _fail("Not an agent command.")
        call_id = live_call_config.plain_call_id(call_id)
        if not call_id:
            _fail("Not a call id.", code="invalid")
        token, sub, _pu_uid = _vv_identity()
        from comms import call_status

        resp = call_status(token, sub, call_id)
        if not resp or not resp.get("success"):
            _fail((resp or {}).get("message") or "VersaVoice call service unreachable",
                  code="vv_unreachable")
        data = resp.get("data") or {}
        status = str(data.get("status") or "")
        if data.get("origin") != "pu" or data.get("accepted"):
            # Not such a call, or COA took it: nothing to tell.
            json_response(True, call_id=call_id, status=status, settled=True, told=False,
                          accepted=bool(data.get("accepted")))
            return
        if status == "waking":
            json_response(True, call_id=call_id, status=status, settled=False, told=False)
            return
        hung_up = str(data.get("closeReason") or "") == "pu_cancel"
        try:
            from agictl import decision_notices
        except ImportError:
            import decision_notices
        told = decision_notices.deliver(
            messages_db_path(), live_call_config.CALL_AGENT,
            live_call_config.app_call_notice(at_seconds, hung_up),
            message_id=f"int_call_{call_id}")
        live_call_config.lifeline_note(
            f"a call from the VersaVoice app was not taken ({'hung up' if hung_up else 'not answered'}) — "
            + ("COA is told in its inbox" if told else "the notice to COA could not be stored"))
        json_response(True, call_id=call_id, status=status, settled=True, told=told, hung_up=hung_up)

    # ── message call-bridge (hidden harness plumbing) ──────────────────
    @message_group.group("call-bridge", hidden=True)
    def bridge():
        """Harness call-mode plumbing (not an agent command)."""

    def _callee_uid(call_id: str) -> str:
        row = call_log_store.get_call(messages_db_path(), call_id)
        return str((row or {}).get("callee_uid") or "")

    @bridge.command("now")
    def bridge_now():
        """What holds for a call placed now: the service it runs on (and why none can run
        when none can), each service in words, the longest call, the ring time and the
        calls per cycle.

        Read here, from the settings file as it is now: the harness process that asks
        holds the copy made when its cycle began, so what was saved during the cycle is
        not in it (state_live_voice_call.md §3.17, LVC-80, LVC-81)."""
        _require_bridge()
        settings = live_call_config.read_settings()
        routing = live_call_config.voice_routing(settings)
        json_response(True, voice_route=routing.route, reasons=routing.reasons(),
                      services=routing.services_for_coa(),
                      max_minutes=settings.max_minutes,
                      join_timeout_seconds=settings.join_timeout_seconds,
                      calls_per_cycle=settings.calls_per_cycle)

    @bridge.command("open")
    @click.option("--reason", required=True)
    @click.option("--recipient", default="", help="Connection uid. Empty rings the sponsor.")
    @click.option("--voice-route", "voice_route", type=click.Choice(list(VOICE_ROUTES)),
                  default=OPENAI_ROUTE, help="The service that carries the call's voice.")
    def bridge_open(reason, recipient, voice_route):
        _require_bridge()
        gate = live_call_config.evaluate_gate(live_call_config.CALL_AGENT)
        if not gate.ok:
            _fail(f"Live Call unavailable: {gate.summary()}", code="gate")
        settings = gate.settings
        stale_after = settings.join_timeout_seconds + settings.max_minutes * 60 + 120
        call_log_store.expire_stale_open_calls(messages_db_path(), live_call_config.CALL_AGENT, stale_after)
        if call_log_store.has_open_call(messages_db_path(), live_call_config.CALL_AGENT):
            _fail("A call is already in progress.", code="busy")

        token, sub, pu_uid = _vv_identity()
        from comms import call_open

        # Named only for VersaVoice AI's voice: a call on OpenAI is asked for as it always was.
        on_versavoice = voice_route == VERSAVOICE_ROUTE
        route = {"voice_route": voice_route} if on_versavoice else {}
        resp = call_open(token, sub, reason, settings.join_timeout_seconds,
                         recipient_id=recipient.strip(), **route)
        if resp and not resp.get("success") and resp.get("error") == "busy":
            if _release_finished_cloud_call(token, sub):
                resp = call_open(token, sub, reason, settings.join_timeout_seconds,
                                 recipient_id=recipient.strip(), **route)
        if not resp:
            _fail("VersaVoice call service unreachable", code="vv_unreachable")
        if not resp.get("success"):
            error = str(resp.get("error") or "")
            code = error if error in ("busy", *VOICE_REFUSALS) else "vv_refused"
            if error == "voice_not_offered":
                # VersaVoice AI's answer, kept: the next call takes the other route.
                live_call_config.voice_offer_refused()
            _fail(resp.get("message") or resp.get("error") or "VersaVoice refused the call",
                  code=code)
        data = resp.get("data") or {}
        # Every call placed is told whether VersaVoice AI's voice is offered to the account.
        live_call_config.write_voice_offer(data.get("liveCallVoice"))
        status = str(data.get("status") or "calling")
        if status not in ("calling", "offline"):
            status = "failed"
        call_id = str(data.get("callId") or f"local_{uuid.uuid4().hex[:12]}")
        callee_uid = str(data.get("calleeUid") or "")
        call_log_store.insert_attempt(
            messages_db_path(),
            call_id=call_id,
            agent_name=live_call_config.CALL_AGENT,
            status=status,
            reason=reason,
            pu_uid=str(data.get("puUid") or pu_uid),
            callee_uid=callee_uid,
            channel_id=str(data.get("channelId") or ""),
            cycle_id=os.getenv("VERSA_CYCLE_ID", ""),
            call_model=gate.call_model,
            # On VersaVoice AI's voice the model is VersaVoice AI's: known at the voice session.
            voice_model="" if on_versavoice else settings.voice_model,
            close_reason="no_device" if status == "offline" else None,
        )
        json_response(True, call_id=call_id, status=status, callee_uid=callee_uid,
                      callee_name=str(data.get("calleeName") or ""),
                      callee_first_name=str(data.get("calleeFirstName") or ""),
                      callee_language=str(data.get("calleeLanguage") or ""),
                      callee_call_language=str(data.get("calleeCallLanguage") or ""),
                      voice_route=VERSAVOICE_ROUTE if on_versavoice else OPENAI_ROUTE)

    @bridge.command("wait-offer")
    @click.argument("call_id")
    @click.option("--wait", "wait_seconds", type=int, default=25)
    def bridge_wait_offer(call_id, wait_seconds):
        _require_bridge()
        token, sub, _ = _vv_identity()
        from comms import call_wait_offer

        resp = call_wait_offer(token, sub, call_id, max(1, min(wait_seconds, 30)),
                               callee_uid=_callee_uid(call_id))
        if not resp or not resp.get("success"):
            err = (resp or {}).get("message") or "VersaVoice call service unreachable"
            _fail(err, code="vv_unreachable")
        data = resp.get("data") or {}
        status = str(data.get("status") or "calling")
        if status in ("declined", "missed", "ended"):
            call_log_store.update_call(
                messages_db_path(), call_id,
                status="ended" if status == "ended" else status,
                close_reason=status,
                ended_at=call_log_store.utc_now(),
            )
        voices = data.get("appVoices")
        json_response(True, call_id=call_id, status=status, sdp_offer=data.get("sdpOffer") or "",
                      app_voices=[str(v) for v in voices] if isinstance(voices, list) else [])

    @bridge.command("accept")
    @click.argument("call_id")
    @click.option("--voice-route", "voice_route", type=click.Choice(list(VOICE_ROUTES)),
                  default=OPENAI_ROUTE, help="The service that carries the call's voice.")
    def bridge_accept(call_id, voice_route):
        """Take a call the Primary User started in the VersaVoice app (§3.17, LVC-59).
        The answer holds what `open` and `wait-offer` give for a call COA placed: who is
        on it, the phone's offer and the voices its app can carry."""
        _require_bridge()
        call_id = live_call_config.plain_call_id(call_id)
        if not call_id:
            _fail("Not a call id.", code="invalid")
        gate = live_call_config.evaluate_gate(live_call_config.CALL_AGENT)
        if not gate.ok:
            _fail(f"Live Call unavailable: {gate.summary()}", code="gate")
        settings = gate.settings
        stale_after = settings.join_timeout_seconds + settings.max_minutes * 60 + 120
        call_log_store.expire_stale_open_calls(messages_db_path(), live_call_config.CALL_AGENT, stale_after)
        if call_log_store.has_open_call(messages_db_path(), live_call_config.CALL_AGENT):
            _fail("A call is already in progress.", code="busy")

        token, sub, pu_uid = _vv_identity()
        from comms import call_accept

        resp = call_accept(token, sub, call_id, voice_route)
        if not resp:
            _fail("VersaVoice call service unreachable", code="vv_unreachable")
        if not resp.get("success"):
            error = str(resp.get("error") or "")
            if resp.get("liveCallVoice") is not None:
                live_call_config.write_voice_offer(resp.get("liveCallVoice"))
            if error == "voice_not_offered":
                # VersaVoice AI's answer, kept: the next call takes the other route.
                live_call_config.voice_offer_refused()
            known = ("voice_not_offered", "insufficient_balance", "not_found", "invalid_state")
            _fail(resp.get("message") or error or "VersaVoice refused the call",
                  code=error if error in known else "vv_refused",
                  status=str(resp.get("status") or ""))
        data = resp.get("data") or {}
        live_call_config.write_voice_offer(data.get("liveCallVoice"))
        on_versavoice = voice_route == VERSAVOICE_ROUTE
        callee_uid = str(data.get("calleeUid") or "")
        call_log_store.insert_attempt(
            messages_db_path(),
            call_id=call_id,
            agent_name=live_call_config.CALL_AGENT,
            status="calling",
            reason=live_call_config.APP_CALL_REASON,
            pu_uid=str(data.get("puUid") or pu_uid),
            callee_uid=callee_uid,
            channel_id=str(data.get("channelId") or ""),
            cycle_id=os.getenv("VERSA_CYCLE_ID", ""),
            call_model=gate.call_model,
            voice_model="" if on_versavoice else settings.voice_model,
        )
        voices = data.get("appVoices")
        json_response(True, call_id=call_id, status="offered", callee_uid=callee_uid,
                      sdp_offer=str(data.get("sdpOffer") or ""),
                      app_voices=[str(v) for v in voices] if isinstance(voices, list) else [],
                      callee_name=str(data.get("calleeName") or ""),
                      callee_first_name=str(data.get("calleeFirstName") or ""),
                      callee_language=str(data.get("calleeLanguage") or ""),
                      callee_call_language=str(data.get("calleeCallLanguage") or ""),
                      voice_route=VERSAVOICE_ROUTE if on_versavoice else OPENAI_ROUTE)

    @bridge.command("status")
    @click.argument("call_id")
    def bridge_status(call_id):
        """The call document's status in VersaVoice (the phone ends calls there)."""
        _require_bridge()
        token, sub, _ = _vv_identity()
        from comms import call_status

        resp = call_status(token, sub, call_id, callee_uid=_callee_uid(call_id))
        if not resp or not resp.get("success"):
            _fail((resp or {}).get("message") or "VersaVoice call service unreachable",
                  code="vv_unreachable")
        json_response(True, call_id=call_id, status=str((resp.get("data") or {}).get("status") or ""))

    @bridge.command("answer")
    @click.argument("call_id")
    @click.option("--session-id", required=True)
    def bridge_answer(call_id, session_id):
        """Relay the OpenAI SDP answer (stdin) to the phone."""
        _require_bridge()
        sdp_answer = _stdin_text()
        if not sdp_answer.strip():
            _fail("SDP answer required on stdin")
        token, sub, _ = _vv_identity()
        from comms import call_update

        resp = call_update(token, sub, call_id, callee_uid=_callee_uid(call_id),
                           sdpAnswer=sdp_answer, status="connecting")
        if not resp or not resp.get("success"):
            _fail((resp or {}).get("message") or "VersaVoice call service unreachable", code="vv_unreachable")
        call_log_store.update_call(
            messages_db_path(), call_id,
            status="connecting",
            openai_session_id=session_id,
            joined_at=call_log_store.utc_now(),
        )
        json_response(True, call_id=call_id, status="connecting")

    # A call on VersaVoice AI's voice (§3.17): Cloud Functions hold the voice session; the
    # phone passes on what the voice asks and says, and hands the voice what is sent here.
    def _switch_calls_to_versavoice(call_id: str, code: str, connected: bool,
                                    token: str, sub: str, pu_uid: str) -> dict:
        """D59 (LVC-74): a call could not start on the OpenAI key. "Calls run on" is
        switched to VersaVoice AI, the Primary User is told once, and the Lifeline log gets
        a line. Nothing when the setting is not the OpenAI key: there is nothing to switch
        and nothing new to tell."""
        nothing = {"switched": False, "told": False}
        if live_call_config.read_settings().voice_route != OPENAI_ROUTE or write_setting is None:
            return nothing
        ok, err = write_setting(live_call_config.LIVE_CALL_SECTION, "voice_route", VERSAVOICE_ROUTE)
        if not ok:
            live_call_config.lifeline_note(
                f"a call could not start on the OpenAI key ({code}); "
                f"\"Calls run on\" could not be switched to VersaVoice AI: {err}")
            return nothing
        row = call_log_store.get_call(messages_db_path(), call_id) or {}
        recipient = str(row.get("pu_uid") or pu_uid or "")
        told = False
        if recipient:
            from comms import send_message

            told = bool(send_message(token, sub, recipient,
                                     live_call_config.calls_moved_message(code, connected),
                                     "typed", messages_db_path()))
        live_call_config.lifeline_note(
            f"a call could not start on the OpenAI key ({code}): \"Calls run on\" switched to "
            f"VersaVoice AI; the Primary User was {'told' if told else 'not told: the message could not be sent'}")
        return {"switched": True, "told": told}

    @bridge.command("voice-session")
    @click.argument("call_id")
    @click.option("--thinking", default="")
    @click.option("--longest", type=int, default=0, help="The longest the call may run, in seconds.")
    @click.option("--language", default="")
    @click.option("--moved-for", default="",
                  help="The call could not start on the OpenAI key: the code for why (D59).")
    def bridge_voice_session(call_id, thinking, longest, language, moved_for):
        """Give the joined call its voice at VersaVoice AI. The instruction and the
        functions come as JSON on stdin, never on the command line."""
        _require_bridge()
        moved_for = moved_for.strip()
        if moved_for and moved_for not in live_call_config.OPENAI_START_FAILURES:
            _fail("--moved-for is not a known reason")
        data = _stdin_json()
        instruction = data.get("instruction")
        functions = data.get("functions")
        if not isinstance(instruction, str) or not instruction.strip() or not isinstance(functions, list):
            _fail("instruction and functions required on stdin")
        token, sub, pu_uid = _vv_identity()
        from comms import call_voice_session

        resp = call_voice_session(token, sub, call_id, instruction, functions,
                                  thinking=thinking.strip(), longest=longest,
                                  language=language.strip(), moved_for=moved_for)
        if not resp:
            _fail("VersaVoice call service unreachable", code="vv_unreachable")
        if not resp.get("success"):
            _fail(resp.get("message") or resp.get("error") or "VersaVoice AI refused the voice",
                  code=str(resp.get("error") or "vv_refused"))
        got = resp.get("data") or {}
        session_id = str(got.get("sessionId") or "")
        call_log_store.update_call(
            messages_db_path(), call_id,
            status="connecting",
            openai_session_id=session_id or None,
            voice_model=str(got.get("model") or "") or None,
            joined_at=call_log_store.utc_now(),
        )
        # D59: the session exists, so the setting is switched and the Primary User told.
        moved = (_switch_calls_to_versavoice(call_id, moved_for, True, token, sub, pu_uid)
                 if moved_for else {})
        json_response(True, call_id=call_id, status="connecting", session_id=session_id,
                      model=str(got.get("model") or ""), voice=str(got.get("voice") or ""),
                      thinking=str(got.get("thinking") or ""),
                      language=str(got.get("language") or ""),
                      longest_seconds=got.get("longestSeconds"),
                      longest_by=str(got.get("longestBy") or ""), **moved)

    @bridge.command("moved")
    @click.argument("call_id")
    @click.option("--moved-for", required=True)
    def bridge_moved(call_id, moved_for):
        """D59, the case with no call to move: the phone already held OpenAI's answer when
        the side connection failed. The call ended as failed; "Calls run on" is switched
        for the next one, when VersaVoice AI's live calling is offered to the account."""
        _require_bridge()
        if moved_for not in live_call_config.OPENAI_START_FAILURES:
            _fail("--moved-for is not a known reason")
        token, sub, pu_uid = _vv_identity()
        if live_call_config.read_voice_offer().offered is not True:
            json_response(True, call_id=call_id, switched=False, told=False)
            return
        json_response(True, call_id=call_id,
                      **_switch_calls_to_versavoice(call_id, moved_for, False, token, sub, pu_uid))

    @bridge.command("events")
    @click.argument("call_id")
    @click.option("--after", type=int, default=0, help="The number of the last event already read.")
    @click.option("--wait", "wait_seconds", type=int, default=25)
    def bridge_events(call_id, after, wait_seconds):
        """What the phone passed on since event AFTER; the request is held until there is
        something, or the wait ends."""
        _require_bridge()
        token, sub, _ = _vv_identity()
        from comms import call_events

        resp = call_events(token, sub, call_id, after=max(0, after),
                           wait_seconds=max(1, min(wait_seconds, 30)))
        if not resp:
            _fail("VersaVoice call service unreachable", code="vv_unreachable")
        if not resp.get("success"):
            _fail(resp.get("message") or resp.get("error") or "VersaVoice AI refused the read",
                  code=str(resp.get("error") or "vv_refused"))
        got = resp.get("data") or {}
        events = got.get("events")
        json_response(True, call_id=call_id, status=str(got.get("status") or ""),
                      events=events if isinstance(events, list) else [],
                      next=got.get("next") if isinstance(got.get("next"), int) else max(0, after))

    @bridge.command("commands")
    @click.argument("call_id")
    def bridge_commands(call_id):
        """Send the voice its answers, words to say, or the end (JSON on stdin)."""
        _require_bridge()
        sent = _stdin_json()
        commands = sent.get("commands")
        if not isinstance(commands, list) or not commands:
            _fail("commands required on stdin")
        # The batch's name: sent again under it, the batch is stored once.
        batch = sent.get("batch")
        if not isinstance(batch, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", batch):
            _fail("batch required on stdin")
        token, sub, _ = _vv_identity()
        from comms import call_commands

        resp = call_commands(token, sub, call_id, commands, batch)
        if not resp:
            _fail("VersaVoice call service unreachable", code="vv_unreachable")
        if not resp.get("success"):
            _fail(resp.get("message") or resp.get("error") or "VersaVoice AI refused it",
                  code=str(resp.get("error") or "vv_refused"))
        json_response(True, call_id=call_id, n=(resp.get("data") or {}).get("n"))

    @bridge.command("log")
    @click.argument("call_id")
    @click.option("--status", type=click.Choice(["connecting", "live"]), default=None)
    def bridge_log(call_id, status):
        """Snapshot transcript/delegations (stdin JSON) while the call runs."""
        _require_bridge()
        data = _stdin_json()
        if status == "live":
            token, sub, _ = _vv_identity()
            from comms import call_update

            call_update(token, sub, call_id, callee_uid=_callee_uid(call_id), status="live")
        call_log_store.update_call(
            messages_db_path(), call_id,
            status=status,
            transcript_json=data.get("transcript"),
            delegations_json=data.get("delegations"),
            voice_seconds=data.get("voice_seconds"),
        )
        json_response(True, call_id=call_id)

    @bridge.command("summary")
    @click.argument("call_id")
    def bridge_summary(call_id):
        """Save COA's post-call summary (stdin) as the call's last-call note."""
        _require_bridge()
        summary = " ".join(_stdin_text().split())[:600]
        if not summary:
            _fail("summary text required on stdin")
        if not call_log_store.update_call(messages_db_path(), call_id, summary=summary):
            _fail(f"Call '{call_id}' not found")
        json_response(True, call_id=call_id)

    @bridge.command("end")
    @click.argument("call_id")
    @click.option("--status", "final_status", type=click.Choice(["ended", "missed", "declined", "failed"]), required=True)
    @click.option("--close-reason", default="")
    @click.option("--voice-seconds", type=int, default=None)
    def bridge_end(call_id, final_status, close_reason, voice_seconds):
        """Finalize the call record in VersaVoice and the local log (stdin JSON transcript)."""
        _require_bridge()
        data = _stdin_json()
        token, sub, _ = _vv_identity()
        from comms import call_update

        updated = call_update(
            token, sub, call_id,
            callee_uid=_callee_uid(call_id),
            status=final_status,
            closeReason=close_reason or None,
            durationSeconds=voice_seconds,
        )
        call_log_store.update_call(
            messages_db_path(), call_id,
            status=final_status,
            close_reason=close_reason or None,
            voice_seconds=voice_seconds,
            ended_at=call_log_store.utc_now(),
            transcript_json=data.get("transcript"),
            delegations_json=data.get("delegations"),
        )
        if not updated or not updated.get("success"):
            _fail("VersaVoice did not close the call", code="vv_close_failed")
        json_response(True, call_id=call_id, status=final_status)

    def _release_finished_cloud_call(token: str, sub: str) -> bool:
        """Close one open VersaVoice document whose local row is already final.

        Returns True when that close landed, so the caller can POST once more.
        A local row that is still open is left alone. A failed close returns False.
        """
        from comms import call_status, call_update

        rows = call_log_store.list_calls(
            messages_db_path(), live_call_config.CALL_AGENT, limit=_STUCK_SCAN)
        for row in rows:
            if row.get("status") not in _LOCAL_FINAL:
                continue
            call_id = str(row.get("call_id") or "")
            if not call_id:
                continue
            callee = str(row.get("callee_uid") or "")
            current = call_status(token, sub, call_id, callee_uid=callee)
            if not current or not current.get("success"):
                continue
            cloud = str((current.get("data") or {}).get("status") or "")
            if cloud not in _CLOUD_OPEN:
                continue
            closed = call_update(
                token, sub, call_id,
                callee_uid=callee,
                status=row.get("status"),
                closeReason=row.get("close_reason") or None,
                durationSeconds=row.get("voice_seconds"),
            )
            return bool(closed and closed.get("success"))
        return False
