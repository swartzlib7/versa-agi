"""agitop: the credit left on the OpenRouter and xAI accounts (state_provider_balances.md).

The footer shows `CREDIT  OpenRouter $12.40 · xAI $3.10`, coloured by the two
thresholds; clicking it opens the Balances window. agitop runs as root and reads
the last check from its cache file. When that check is older than [balances]
check_minutes, `agictl provider balance` is started in the background as
watchdog, which reads the providers and writes the cache; agitop never sends a
management key anywhere itself.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from datetime import datetime, timezone

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Static

_CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _CORE_INFRA not in sys.path:
    sys.path.insert(0, _CORE_INFRA)

import local_time  # noqa: E402
import system_accounts  # noqa: E402
import provider_balances as pb  # noqa: E402

AGICTL = system_accounts.agictl_as_watchdog()
COLOUR = {"low": "red", "warn": "yellow", "ok": "green", "": "dim"}
SPAWN_GAP_SECONDS = 120          # never start a second background check sooner than this
_last_spawn = 0.0


def snapshot() -> tuple[dict, dict, dict]:
    """(keys, settings, view of the last check). Reads files only."""
    keys = pb.read_keys()
    settings = pb.read_settings()
    cache = pb.load_cache() if keys else {}
    if cache and sorted((cache.get("providers") or {}).keys()) != sorted(keys):
        # A key was removed or added since the last check: show only the providers that have one.
        cache = {**cache, "providers": {p: e for p, e in (cache.get("providers") or {}).items() if p in keys}}
    return keys, settings, pb.view(cache or {}, settings)


def start_check_if_due(keys: dict, settings: dict, *, popen=subprocess.Popen, now: float | None = None) -> bool:
    """Start `agictl provider balance` in the background when a check is due. True when one was started."""
    global _last_spawn
    now = time.time() if now is None else now
    if not keys or not pb.is_due(pb.load_cache(), keys, settings, now):
        return False
    if now - _last_spawn < SPAWN_GAP_SECONDS:
        return False
    _last_spawn = now
    try:
        popen(AGICTL + ["provider", "balance"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
              start_new_session=True)
    except Exception:  # noqa: BLE001 — the footer keeps the last figure
        return False
    return True


def when(epoch) -> str:
    if not isinstance(epoch, (int, float)):
        return "never"
    return local_time.show(datetime.fromtimestamp(epoch, tz=timezone.utc))


def credit_text(view: dict) -> str:
    """`CREDIT  OpenRouter $12.40 · xAI $3.10` for the footer, or "" with no management key."""
    parts = []
    for entry in (view.get("providers") or {}).values():
        colour = COLOUR.get(entry.get("level", ""), "dim")
        figure = pb.money(entry.get("balance_usd"))
        mark = " ⚠" if entry.get("error") else ""
        parts.append(f"{entry.get('name')} [bold {colour}]{figure}[/]{mark}")
    return ("  │  CREDIT  " + " · ".join(parts)) if parts else ""


def balances_text(view: dict) -> str:
    """The Balances window's body."""
    s = view.get("settings") or {}
    lines = []
    for entry in (view.get("providers") or {}).values():
        colour = COLOUR.get(entry.get("level", ""), "dim")
        lines.append(f"[bold]{entry.get('name')}[/]  [bold {colour}]{pb.money(entry.get('balance_usd'))}[/]  "
                     f"[dim]read {when(entry.get('read_at'))}[/]")
        if entry.get("error"):
            lines.append(f"  [red]Last check: {entry['error']}[/]")
        lines.append(f"  [dim]The provider shows it at {entry.get('where')}.[/]")
        lines.append("")
    if not lines:
        lines = ["No management key is set, so no balance is checked.", ""]
    lines.append(f"[dim]Yellow at or under {pb.money(s.get('warn_usd'))}, red at or under {pb.money(s.get('low_usd'))}. "
                 f"Checked at most every {s.get('check_minutes')} minutes. Only OpenRouter and xAI report a "
                 "balance, each with a management key. Keys and these settings: API Keys & Credentials.[/]")
    for problem in view.get("problems") or []:
        lines.append(f"[yellow]{problem}[/]")
    return "\n".join(lines)


class BalancesModal(ModalScreen):
    """What is left on each account, when it was read, and why a check failed."""

    DEFAULT_CSS = """
    BalancesModal { align: center middle; }
    #balances-dialog { width: 84; height: auto; padding: 1 2; background: $surface; border: thick $success; }
    #balances-actions { height: auto; margin-top: 1; }
    #balances-actions Button { width: 1fr; margin: 0 1; }
    """

    def __init__(self, runner=None, **kwargs):
        super().__init__(**kwargs)
        self._run = runner or (lambda: subprocess.run(AGICTL + ["provider", "balance", "--refresh"],
                                                      capture_output=True, text=True, timeout=60))

    def compose(self) -> ComposeResult:
        _, _, view = snapshot()
        with Vertical(id="balances-dialog"):
            yield Static("[bold]💳 Provider balances[/]\n")
            yield Static(balances_text(view), id="balances-body")
            with Horizontal(id="balances-actions"):
                yield Button("Check now", variant="primary", id="btn-balances-check",
                             tooltip="Read the balance from each provider now")
                yield Button("Close", variant="default", id="btn-balances-close", classes="dismiss-btn")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        event.stop()
        if event.button.id == "btn-balances-close":
            self.app.pop_screen()
        elif event.button.id == "btn-balances-check":
            event.button.disabled = True
            self.query_one("#balances-body", Static).update("Reading the providers…")
            self.run_worker(self._check, thread=True, exclusive=True, group="balances")

    def _check(self) -> None:
        try:
            self._run()
        except Exception:  # noqa: BLE001 — the window shows the last figure and its error
            pass
        self.app.call_from_thread(self._shown_again)

    def _shown_again(self) -> None:
        _, _, view = snapshot()
        self.query_one("#balances-body", Static).update(balances_text(view))
        self.query_one("#btn-balances-check", Button).disabled = False
        try:
            from agitop.panels.footer_stats import FooterStatsPanel
            self.app.query_one(FooterStatsPanel).refresh_data()
        except Exception:  # noqa: BLE001
            pass


class CreditLink(Static):
    """The footer's CREDIT part. Opens the Balances window."""

    def on_click(self) -> None:
        if str(self.render()).strip():
            self.app.push_screen(BalancesModal())
