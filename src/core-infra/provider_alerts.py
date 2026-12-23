"""Classify harness result logs for Provider denials and format PU alerts.

Used by Lifeline after a cycle. Stdlib only — safe to run with system python3.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

KIND_NONE = "none"
KIND_FORBIDDEN = "forbidden"
KIND_QUOTA = "quota"
KIND_RATE_LIMIT = "rate_limit"
KIND_OVERLOAD = "overload"
KIND_REFUSAL = "refusal"

# Written by the harness when the model declined twice and the cycle was closed
# (harness/model_reply.REFUSAL_CLOSED_MARK). Not an error code: the cycle exits 0.
_REFUSAL_CLOSED = re.compile(r"REFUSAL CLOSED:\s*(.+)")

_HTTP_403 = re.compile(
    r"(Error code:\s*403|HTTP/?1\.1?\s*403|HTTP\s+403|\"status_code\":\s*403)",
    re.IGNORECASE,
)
_QUOTA = re.compile(
    r"(TerminalQuotaError|exhausted.{0,40}daily.{0,20}quota|"
    r"daily.{0,20}quota.{0,20}exhausted|free_tier_requests)",
    re.IGNORECASE,
)
_RATE = re.compile(
    r"(Error code:\s*429|HTTP/?1\.1?\s*429|RESOURCE_EXHAUSTED|"
    r"rate[\s._-]?limit|Too Many Requests)",
    re.IGNORECASE,
)
_OVERLOAD = re.compile(
    r"(Error code:\s*503|HTTP/?1\.1?\s*503|UNAVAILABLE|"
    r"high demand|model.{0,20}overloaded)",
    re.IGNORECASE,
)
_CREDITS = re.compile(
    r"(used all available credits|spending limit|insufficient[_ ]quota|"
    r"credit balance|permission-denied)",
    re.IGNORECASE,
)
_FATAL = re.compile(r"FATAL EXCEPTION:\s*(.+)")
_ERR403 = re.compile(r"Error code:\s*403\s*-\s*(.+)")
_ERROR_FIELD = re.compile(r"['\"]error['\"]\s*[:=]\s*['\"]([^'\"]+)['\"]")
# The lines the harness writes itself when a model call fails. Only these are
# classified. A tool result, the agent's own words, triage notes and the closing
# message are in the same log and can say "HTTP 403" or "rate limit" about
# something else, such as a web page that refused a read (PA-05).
_STAMP = re.compile(r"^\[\d{4}-\d\d-\d\d[^\]]*\]\s*")
_MODEL_CALL_LINE = re.compile(
    r"(FATAL EXCEPTION:|TRIAGE: LLM call failed|TRANSIENT API ERROR|"
    r"REFUSAL CLOSED:|COMPACTION: skipped|COMPACTION: model \S+ unavailable|"
    r"RESUME FRAME: the summary call failed)"
)
# An error's text can run over several lines; they follow its line without a stamp.
_ERROR_TEXT_LINES = 20
_EXEC_MODEL = re.compile(r"EXECUTION MODEL:\s*(\S+)")
_ROUTE = re.compile(
    r"LLM ROUTE \(execution/[^)]+\):\s*catalog_provider=(\S+)",
    re.IGNORECASE,
)


def model_call_lines(log: str) -> str:
    """The harness's own lines about a failed model call, with their error text."""
    kept: list[str] = []
    carry = 0
    for line in log.splitlines():
        stamp = _STAMP.match(line)
        body = line[stamp.end():] if stamp else line
        if _MODEL_CALL_LINE.match(body):
            kept.append(body)
            carry = _ERROR_TEXT_LINES
        elif carry and not stamp:
            kept.append(line)
            carry -= 1
        else:
            carry = 0
    return "\n".join(kept)


def classify_text(log: str) -> dict[str, Any]:
    """Return kind / detail / model / provider for a harness result log."""
    text = model_call_lines(log)
    out: dict[str, Any] = {
        "kind": KIND_NONE,
        "detail": "",
        "model": "",
        "provider": "",
        "fatal": bool(_FATAL.search(text)),
    }
    m_model = _EXEC_MODEL.search(log)
    if m_model:
        out["model"] = m_model.group(1).split("(", 1)[0].strip()
    m_prov = _ROUTE.search(log)
    if m_prov:
        out["provider"] = m_prov.group(1).strip()

    m_refusal = _REFUSAL_CLOSED.search(text)
    if m_refusal:
        # The cycle ended on this, whatever else the log holds. Marked fatal so
        # Lifeline waits before the next cycle although the exit code is 0.
        out["kind"] = KIND_REFUSAL
        out["detail"] = m_refusal.group(1).strip()
        out["fatal"] = True
        return out
    if _HTTP_403.search(text) or _CREDITS.search(text):
        out["kind"] = KIND_FORBIDDEN
        out["detail"] = _detail_403(text)
        return out
    if _QUOTA.search(text):
        out["kind"] = KIND_QUOTA
        out["detail"] = _first_match_line(text, _QUOTA)
        return out
    if _RATE.search(text):
        out["kind"] = KIND_RATE_LIMIT
        out["detail"] = _first_match_line(text, _RATE)
        return out
    if _OVERLOAD.search(text):
        out["kind"] = KIND_OVERLOAD
        out["detail"] = _first_match_line(text, _OVERLOAD)
        return out
    return out


def classify_file(path: str | Path) -> dict[str, Any]:
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {
            "kind": KIND_NONE,
            "detail": "",
            "model": "",
            "provider": "",
            "fatal": False,
        }
    return classify_text(text)


def format_pu_message(agent: str, info: dict[str, Any], hold: bool = True) -> str:
    """The notice for the Primary User. ``hold``: Lifeline set the 1 hour wait."""
    kind = info.get("kind") or KIND_NONE
    if kind == KIND_FORBIDDEN:
        title = "⚠️ Provider request denied (403)"
        hint = (
            "Lifeline will back off for 1 hour. After you add credits or raise "
            "the spending limit, the next cycle will retry."
        ) if hold else (
            "The cycle went on without this request. Add credits or raise the "
            "spending limit with the Provider."
        )
    elif kind == KIND_QUOTA:
        title = "⚠️ Provider daily quota exhausted"
        hint = (
            "Lifeline will back off for 1 hour and retry after that."
            if hold else "The cycle went on without this request."
        )
    elif kind == KIND_REFUSAL:
        title = "⚠️ The model declined a request"
        hint = (
            "The agent was told and the model declined again, so the cycle was closed "
            "with nothing further done. The agent waits 15 minutes before its next cycle. "
            "Rephrase the request, or assign another model to the agent."
        )
    else:
        return ""
    lines = [title, "", f"Agent: {agent}"]
    if info.get("model"):
        lines.append(f"Model: {info['model']}")
    if info.get("provider"):
        lines.append(f"Provider: {info['provider']}")
    detail = (info.get("detail") or "").strip()
    if detail:
        lines.extend(["", detail])
    lines.extend(["", hint])
    return "\n".join(lines)


def _detail_403(text: str) -> str:
    raw = ""
    m = _FATAL.search(text)
    if m:
        raw = m.group(1).splitlines()[0].strip()
    if not raw:
        m = _ERR403.search(text)
        if m:
            raw = m.group(1).splitlines()[0].strip()
    em = _ERROR_FIELD.search(raw) or _ERROR_FIELD.search(text)
    if em:
        return em.group(1).strip()[:500]
    return raw[:500]


def _first_match_line(text: str, pattern: re.Pattern[str]) -> str:
    for line in text.splitlines():
        if pattern.search(line):
            return line.strip()[:500]
    return ""


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) < 2:
        print(
            "usage: provider_alerts.py classify|message <result_file> [agent] [hold|no-hold]",
            file=sys.stderr,
        )
        return 2
    cmd, path = args[0], args[1]
    info = classify_file(path)
    if cmd == "classify":
        print(json.dumps(info, ensure_ascii=False))
        return 0
    if cmd == "message":
        agent = args[2] if len(args) > 2 else "agent"
        hold = not (len(args) > 3 and args[3] == "no-hold")
        print(format_pu_message(agent, info, hold=hold), end="")
        return 0
    print(f"unknown command: {cmd}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
