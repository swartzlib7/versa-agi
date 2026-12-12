"""API Keys modal — credentials + optional COA first-login model picker."""

from __future__ import annotations

import json
import os
import subprocess

from textual.app import ComposeResult
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Input, Select, Static


def _mask_key(value: str) -> str:
    """Return masked key showing last 4 characters."""
    if not value or len(value) < 5:
        return "***"
    return f"***...{value[-4:]}"


def _read_gemini_key() -> str:
    """Read current Gemini API key from coa.env."""
    env_path = "/etc/versa-agi/coa.env"
    try:
        with open(env_path, "r") as f:
            for line in f:
                if line.startswith("GEMINI_API_KEY="):
                    return line.split("=", 1)[1].strip()
    except Exception:
        pass
    return ""


def _read_vv_token() -> str:
    """Read current VersaVoice API token from coa_config.json."""
    config_path = "/etc/versa-agi/coa_config.json"
    try:
        with open(config_path, "r") as f:
            cfg = json.load(f)
        return cfg.get("versavoice", {}).get("api_token", "")
    except Exception:
        return ""


def _read_env_key(env_var: str) -> str:
    """Read an API key from provider_keys.env by variable name."""
    env_path = "/etc/versa-agi/provider_keys.env"
    if not os.path.isfile(env_path):
        env_path = "/etc/versa-agi/inference_endpoint.env"
    try:
        with open(env_path, "r") as f:
            for line in f:
                if line.startswith(f"{env_var}="):
                    return line.split("=", 1)[1].strip()
    except Exception:
        pass
    return ""


def _read_search_key(ini_key: str, ini_path: str = "/etc/versa-agi/setup.ini") -> str:
    """Read a search API key from setup.ini [search] (state_web_access.md §1.2 rule 8)."""
    import configparser
    try:
        config = configparser.ConfigParser()
        config.read(ini_path)
        return config.get("search", ini_key, fallback="").strip()
    except Exception:
        return ""


def _read_hf_token(ini_path: str = "/etc/versa-agi/setup.ini") -> str:
    """Read the Hugging Face token from setup.ini [local_ai] (COA-MDL-11)."""
    import configparser
    try:
        config = configparser.ConfigParser()
        config.read(ini_path)
        return config.get("local_ai", "hf_token", fallback="").strip()
    except Exception:
        return ""


def hf_token_status(key: str) -> str:
    """Status line under the Hugging Face token field."""
    if key:
        return f"[green]✅ Set[/] — {_mask_key(key)}  [dim](type off to remove)[/]"
    return "[dim]Not set — optional. Needed to download gated models.[/]"


def search_key_status(key: str) -> str:
    """Status line under a search key field."""
    if key:
        return f"[green]✅ Set[/] — {_mask_key(key)}  [dim](type off to remove)[/]"
    return "[dim]Not set — optional. Search works without it.[/]"


# Seconds to wait for set-key. A search key refreshes SearXNG (image pull, container restart).
SEARCH_KEY_TYPES = ("brave_search", "exa")
SEARCH_KEY_TIMEOUT = 450


def _read_xai_key() -> str:
    return _read_env_key("XAI_API_KEY")


def _read_openai_key() -> str:
    return _read_env_key("OPENAI_API_KEY")


def _read_anthropic_key() -> str:
    return _read_env_key("ANTHROPIC_API_KEY")


def _read_openrouter_key() -> str:
    return _read_env_key("OPENROUTER_API_KEY")


def _read_management_keys() -> dict:
    """Provider → management key (balance only), from balance_keys.env (state_provider_balances.md)."""
    try:
        import provider_balances
        return provider_balances.read_keys()
    except Exception:  # noqa: BLE001
        return {}


def _read_balance_settings() -> dict:
    try:
        import provider_balances
        return provider_balances.read_settings()
    except Exception:  # noqa: BLE001
        return {"check_minutes": 60, "warn_usd": 10.0, "low_usd": 5.0, "problems": []}


def management_key_status(key: str) -> str:
    """Status line under a management key field."""
    if key:
        return f"[green]✅ Set[/] — {_mask_key(key)}  [dim](balance only · type off to remove)[/]"
    return "[dim]Optional. Only to show the credit left; never given to an agent.[/]"


# Management key fields: set-key type → (input id, status id).
MANAGEMENT_FIELDS = {
    "openrouter_management": ("input-openrouter-mgmt-key", "status-openrouter-mgmt"),
    "xai_management": ("input-xai-mgmt-key", "status-xai-mgmt"),
}
# [balances] settings: key → input id.
BALANCE_FIELDS = {"warn_usd": "input-balance-warn", "low_usd": "input-balance-low",
                  "check_minutes": "input-balance-minutes"}


def balance_setting_changes(typed: dict, current: dict) -> tuple[list[tuple[str, str]], str]:
    """([(key, value)] in an order each one is valid when it is saved, error). Blank = unchanged."""
    import provider_balances as pb
    new = {k: (typed.get(k) or "").strip() for k in BALANCE_FIELDS}
    changes = {k: v for k, v in new.items() if v}
    merged = {k: current[k] for k in BALANCE_FIELDS}
    for key, value in changes.items():
        err = pb.setting_error(key, value)
        if err:
            return [], err
        merged[key] = int(value) if key == "check_minutes" else float(value)
    if merged["low_usd"] >= merged["warn_usd"]:
        return [], (f"Red ({pb.money(merged['low_usd'])}) must be less than yellow ({pb.money(merged['warn_usd'])}).")
    changes = {k: v for k, v in changes.items()
               if (int(v) if k == "check_minutes" else float(v)) != current[k]}
    # Raising yellow first lets red go above the old yellow; lowering red first lets yellow go below the old red.
    order = ["warn_usd", "low_usd"] if merged["warn_usd"] > current["warn_usd"] else ["low_usd", "warn_usd"]
    order.append("check_minutes")
    return [(k, changes[k]) for k in order if k in changes], ""


def _is_proxy_enabled() -> bool:
    env_path = "/etc/versa-agi/paths.env"
    try:
        with open(env_path, "r") as f:
            for line in f:
                if "VERSA_THIRD_PARTY_ENABLED" in line:
                    return "true" in line.lower()
    except Exception:
        pass
    return False


def search_key_change(typed: str, current: str):
    """What to send to set-key for a search key field: the new key, "off", or None for no change."""
    typed = (typed or "").strip()
    if not typed:
        return None
    if typed.lower() == "off":
        return "off" if current else None
    return typed if typed != current else None


def search_key_result_line(key_type: str, result: dict) -> str:
    """Feedback line after a search key was saved."""
    what = "saved" if result.get("key_set") else "removed"
    note = str(result.get("note") or "").strip()
    mark = "[green]✅" if result.get("applied") else "[yellow]⚠"
    return f"{mark} {key_type}[/] — key {what}. {note}".rstrip()


class ApiKeysModal(ModalScreen):
    """Credentials manager; optional COA bootstrap picker when ``bootstrap=True``."""

    def __init__(self, bootstrap: bool = False) -> None:
        super().__init__()
        self._bootstrap = bootstrap
        self._selected_provider = ""
        self._selected_model = ""
        # The model COA is on when this opens, "" at a true first login.
        self._coa_current = ""
        self._original: dict[str, str] = {}

    def compose(self) -> ComposeResult:
        title = (
            "[bold]🔑 COA Setup — API Keys & Model[/]"
            if self._bootstrap
            else "[bold]🔑 API Keys & Credentials[/]"
        )
        with Vertical(id="api-keys-dialog"):
            yield Static(title, id="msg-dialog-header")
            yield Static("", id="api-keys-status")

            with VerticalScroll(id="api-keys-scroll"):
                with Container(id="api-keys-columns"):
                    with Vertical(classes="api-keys-col"):
                        yield Static("[b]Gemini API Key[/]  [dim](Google AI Studio / GCP)[/]")
                        yield Input(
                            placeholder="Enter Gemini API Key...",
                            password=True,
                            id="input-gemini-key",
                        )
                        yield Static("", id="status-gemini")
                        yield Static("[b]xAI API Key[/]  [dim](Grok)[/]")
                        yield Input(
                            placeholder="Enter xAI API Key...",
                            password=True,
                            id="input-xai-key",
                        )
                        yield Static("", id="status-xai")
                        yield Static("[b]xAI Management Key[/]  [dim](credit left — optional)[/]")
                        yield Input(
                            placeholder="Enter xAI Management Key...",
                            password=True,
                            id="input-xai-mgmt-key",
                        )
                        yield Static("", id="status-xai-mgmt")
                        yield Static("[b]Anthropic API Key[/]  [dim](Claude Models)[/]")
                        yield Input(
                            placeholder="Enter Anthropic API Key...",
                            password=True,
                            id="input-anthropic-key",
                        )
                        yield Static("", id="status-anthropic")
                        yield Static("[b]Brave Search API Key[/]  [dim](web search — optional)[/]")
                        yield Input(
                            placeholder="Enter Brave Search API Key...",
                            password=True,
                            id="input-brave-search-key",
                        )
                        yield Static("", id="status-brave-search")
                        yield Static("[b]Hugging Face Token[/]  [dim](local model downloads — optional)[/]")
                        yield Input(
                            placeholder="Enter Hugging Face Token...",
                            password=True,
                            id="input-hf-token",
                        )
                        yield Static("", id="status-hf")

                    with Vertical(classes="api-keys-col"):
                        yield Static("[b]VersaVoice API Token[/]  [dim](Sponsor Token)[/]")
                        yield Input(
                            placeholder="Enter VersaVoice API Token...",
                            password=True,
                            id="input-vv-token",
                        )
                        yield Static("", id="status-vv")
                        yield Static("[b]OpenAI API Key[/]  [dim](GPT Models)[/]")
                        yield Input(
                            placeholder="Enter OpenAI API Key...",
                            password=True,
                            id="input-openai-key",
                        )
                        yield Static("", id="status-openai")
                        yield Static("[b]OpenRouter API Key[/]  [dim](Multi-vendor aggregator)[/]")
                        yield Input(
                            placeholder="Enter OpenRouter API Key...",
                            password=True,
                            id="input-openrouter-key",
                        )
                        yield Static("", id="status-openrouter")
                        yield Static("[b]OpenRouter Management Key[/]  [dim](credit left — optional)[/]")
                        yield Input(
                            placeholder="Enter OpenRouter Management Key...",
                            password=True,
                            id="input-openrouter-mgmt-key",
                        )
                        yield Static("", id="status-openrouter-mgmt")
                        yield Static("[b]Exa API Key[/]  [dim](web search — optional)[/]")
                        yield Input(
                            placeholder="Enter Exa API Key...",
                            password=True,
                            id="input-exa-key",
                        )
                        yield Static("", id="status-exa")

                yield Static(
                    "[dim]Search keys add an official search API inside the local SearXNG. "
                    "Saving one refreshes SearXNG and can take a minute or two.[/]",
                    id="api-keys-search-note",
                )
                yield Static(
                    "[b]Credit left[/]  [dim]OpenRouter and xAI report the balance to a management key; the "
                    "footer shows it. A management key can manage your account's keys, so it is kept apart "
                    "and only used to read the balance.[/]",
                    id="api-keys-balance-note",
                )
                with Horizontal(id="api-keys-balance-row"):
                    with Vertical(classes="api-keys-balance-col"):
                        yield Static("[b]Yellow at or under ($)[/]")
                        yield Input(placeholder="10", id="input-balance-warn")
                    with Vertical(classes="api-keys-balance-col"):
                        yield Static("[b]Red at or under ($)[/]")
                        yield Input(placeholder="5", id="input-balance-low")
                    with Vertical(classes="api-keys-balance-col"):
                        yield Static("[b]Check every (minutes)[/]")
                        yield Input(placeholder="60", id="input-balance-minutes")
                yield Static("", id="api-keys-feedback")
                # Bootstrap COA picker mounts here after keys are usable
                yield Vertical(id="coa-bootstrap-section")

            with Horizontal(id="api-keys-footer"):
                if self._bootstrap:
                    yield Button("Remind later", id="btn-coa-remind", variant="default")
                    yield Button(
                        "Set COA model",
                        variant="primary",
                        id="btn-coa-set-model",
                    )
                else:
                    yield Button("💾 Save Changes", variant="success", id="btn-api-save")
                    yield Button(
                        "Close",
                        classes="dismiss-btn",
                        variant="default",
                        id="msg-dialog-close",
                    )

    async def on_mount(self) -> None:
        self._refresh_key_status()
        if self._bootstrap:
            await self._rebuild_coa_section()

    def _refresh_key_status(self) -> None:
        gemini_key = _read_gemini_key()
        vv_token = _read_vv_token()
        xai_key = _read_xai_key()
        openai_key = _read_openai_key()
        anthropic_key = _read_anthropic_key()
        openrouter_key = _read_openrouter_key()
        brave_search_key = _read_search_key("brave_api_key")
        exa_key = _read_search_key("exa_api_key")
        hf_token = _read_hf_token()
        proxy_enabled = _is_proxy_enabled()

        g_status = (
            f"[green]✅ Set[/] — {_mask_key(gemini_key)}"
            if gemini_key
            else "[red]❌ Not configured[/]"
        )
        v_status = (
            f"[green]✅ Set[/] — {_mask_key(vv_token)}"
            if vv_token
            else "[red]❌ Not configured[/]"
        )
        x_status_prefix = "[cyan]Enabled[/]" if proxy_enabled else "[dim]Disabled[/]"

        def _provider_status(key: str) -> str:
            if key:
                return f"[green]✅ Set[/] — {_mask_key(key)}  ({x_status_prefix})"
            return f"[red]❌ Not configured[/]  ({x_status_prefix})"

        self.query_one("#status-gemini", Static).update(f"   {g_status}")
        self.query_one("#status-vv", Static).update(f"   {v_status}")
        self.query_one("#status-xai", Static).update(f"   {_provider_status(xai_key)}")
        self.query_one("#status-openai", Static).update(f"   {_provider_status(openai_key)}")
        self.query_one("#status-anthropic", Static).update(
            f"   {_provider_status(anthropic_key)}"
        )
        self.query_one("#status-openrouter", Static).update(
            f"   {_provider_status(openrouter_key)}"
        )
        mgmt = _read_management_keys()
        for key_type, (_, status_id) in MANAGEMENT_FIELDS.items():
            provider = key_type.replace("_management", "")
            self.query_one(f"#{status_id}", Static).update(f"   {management_key_status(mgmt.get(provider, ''))}")
        balance = _read_balance_settings()
        self._balance = balance
        self.query_one("#input-balance-warn", Input).placeholder = f"{balance['warn_usd']:g}"
        self.query_one("#input-balance-low", Input).placeholder = f"{balance['low_usd']:g}"
        self.query_one("#input-balance-minutes", Input).placeholder = f"{balance['check_minutes']}"
        self.query_one("#status-brave-search", Static).update(f"   {search_key_status(brave_search_key)}")
        self.query_one("#status-exa", Static).update(f"   {search_key_status(exa_key)}")
        self.query_one("#status-hf", Static).update(f"   {hf_token_status(hf_token)}")

        if self._bootstrap:
            self.query_one("#api-keys-status", Static).update(
                "[dim]Connect at least one cloud provider, pick a Recommended COA model, then Set COA model. New keys are saved with that button.[/]"
            )
        else:
            self.query_one("#api-keys-status", Static).update(
                "[dim]Enter a new value to update. Leave blank to keep current.[/]"
            )

        self._original = {
            "gemini": gemini_key,
            "versavoice": vv_token,
            "xai": xai_key,
            "openai": openai_key,
            "anthropic": anthropic_key,
            "openrouter": openrouter_key,
            "brave_search": brave_search_key,
            "exa": exa_key,
            "huggingface": hf_token,
            "openrouter_management": mgmt.get("openrouter", ""),
            "xai_management": mgmt.get("xai", ""),
        }

    async def _rebuild_coa_section(self) -> None:
        from agitop.coa_bootstrap import (
            PROVIDER_LABELS,
            coa_setup_reason,
            recommended_options,
            usable_providers,
        )

        section = self.query_one("#coa-bootstrap-section", Vertical)
        await section.remove_children()

        # Say why this is shown. A COA that already has a model keeps it until
        # another one is chosen here (state_coa_first_login.md §11, COA-MDL-02).
        try:
            self._coa_current, reason = coa_setup_reason()
        except Exception:
            self._coa_current, reason = "", ""
        if self._coa_current:
            await section.mount(
                Static(
                    f"[yellow]{reason or 'COA is on ' + self._coa_current + '.'}[/]\n"
                    f"[dim]Nothing changes until you choose a model below and press Set COA model. "
                    f"Remind later keeps {self._coa_current}.[/]",
                    id="coa-bootstrap-reason",
                )
            )
        elif reason:
            await section.mount(Static(f"[yellow]{reason}[/]", id="coa-bootstrap-reason"))

        providers = usable_providers()
        if not providers:
            await section.mount(
                Static(
                    "[yellow]Save a provider API key above to unlock Recommended COA models.[/]",
                    id="coa-bootstrap-hint",
                )
            )
            return

        await section.mount(
            Static(
                "[b]COA model[/]  [dim]Recommended for your connected provider(s)[/]",
                id="coa-bootstrap-heading",
            )
        )

        if not self._selected_provider or self._selected_provider not in providers:
            self._selected_provider = providers[0]

        if len(providers) > 1:
            opts = [(PROVIDER_LABELS.get(p, p), p) for p in providers]
            await section.mount(
                Select(
                    opts,
                    value=self._selected_provider,
                    id="coa-provider-select",
                    allow_blank=False,
                )
            )
        else:
            await section.mount(
                Static(
                    f"Provider: [cyan]{PROVIDER_LABELS.get(self._selected_provider, self._selected_provider)}[/]",
                    id="coa-provider-label",
                )
            )

        rec = recommended_options(self._selected_provider)
        if not rec:
            await section.mount(
                Static("[red]No Recommended models for this provider.[/]")
            )
            return
        if self._selected_model not in [k for _, k in rec]:
            self._selected_model = ""
        if self._coa_current:
            # COA has a model: none is chosen for the person. Before 3.15.0 the
            # first Recommended model stood here, so the primary button replaced
            # COA's model with it (for an xAI key: Grok 4.7).
            chosen = {"value": self._selected_model} if self._selected_model else {}
            await section.mount(
                Select(
                    rec,
                    id="coa-model-select",
                    allow_blank=True,
                    prompt="Choose a model",
                    **chosen,
                )
            )
            return
        if not self._selected_model:
            self._selected_model = rec[0][1]
        await section.mount(
            Select(
                rec,
                value=self._selected_model,
                id="coa-model-select",
                allow_blank=False,
                prompt="Recommended COA models",
            )
        )

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id or ""
        if bid == "msg-dialog-close":
            self.app.pop_screen()
        elif bid == "btn-api-save":
            await self._save_keys()
        elif bid == "btn-coa-remind":
            from agitop.coa_bootstrap import mark_bootstrap_remind_later

            mark_bootstrap_remind_later()
            self.app.notify(
                "COA setup deferred — reopen with b or API Keys when ready.",
                severity="warning",
            )
            self.dismiss("remind")
        elif bid == "btn-coa-set-model":
            await self._complete_coa_setup()

    async def on_select_changed(self, event: Select.Changed) -> None:
        if not self._bootstrap:
            return
        sid = event.select.id or ""
        if sid == "coa-provider-select" and event.value != Select.BLANK:
            self._selected_provider = str(event.value)
            self._selected_model = ""
            await self._rebuild_coa_section()
        elif sid == "coa-model-select":
            # A select with nothing chosen holds a value that is not text.
            self._selected_model = event.value if isinstance(event.value, str) else ""

    def _pending_key_changes(self) -> list[tuple[str, str]]:
        new_gemini = self.query_one("#input-gemini-key", Input).value.strip()
        new_vv = self.query_one("#input-vv-token", Input).value.strip()
        new_xai = self.query_one("#input-xai-key", Input).value.strip()
        new_openai = self.query_one("#input-openai-key", Input).value.strip()
        new_anthropic = self.query_one("#input-anthropic-key", Input).value.strip()
        new_openrouter = self.query_one("#input-openrouter-key", Input).value.strip()

        changes: list[tuple[str, str]] = []
        if new_gemini and new_gemini != self._original.get("gemini", ""):
            changes.append(("gemini", new_gemini))
        if new_vv and new_vv != self._original.get("versavoice", ""):
            changes.append(("versavoice", new_vv))
        if new_xai and new_xai != self._original.get("xai", ""):
            changes.append(("xai", new_xai))
        if new_openai and new_openai != self._original.get("openai", ""):
            changes.append(("openai", new_openai))
        if new_anthropic and new_anthropic != self._original.get("anthropic", ""):
            changes.append(("anthropic", new_anthropic))
        if new_openrouter and new_openrouter != self._original.get("openrouter", ""):
            changes.append(("openrouter", new_openrouter))
        # Search keys (state_web_access.md §1.2 rule 8). `off` removes one that is set.
        # The Hugging Face token follows the same rule (COA-MDL-11).
        for key_type, field in (
            ("brave_search", "input-brave-search-key"),
            ("exa", "input-exa-key"),
            ("huggingface", "input-hf-token"),
        ):
            typed = self.query_one(f"#{field}", Input).value.strip()
            change = search_key_change(typed, self._original.get(key_type, ""))
            if change is not None:
                changes.append((key_type, change))
        # Management keys (state_provider_balances.md). `off` removes one that is set.
        for key_type, (field, _) in MANAGEMENT_FIELDS.items():
            typed = self.query_one(f"#{field}", Input).value.strip()
            change = search_key_change(typed, self._original.get(key_type, ""))
            if change is not None:
                changes.append((key_type, change))
        return changes

    def _persist_key_changes(
        self, changes: list[tuple[str, str]]
    ) -> tuple[list[str], list[str]]:
        results: list[str] = []
        errors: list[str] = []
        # VV / provider keys can take longer (live VV validation).
        # set-key may migrate + live-import the shipped COA set (8 OpenRouter rows).
        timeout = 90 if any(t == "versavoice" for t, _ in changes) else 75
        for key_type, value in changes:
            try:
                # The key goes on standard input: `sudo` records the command
                # line it runs, and an argument would stay in the journal.
                proc = subprocess.run(
                    ["sudo", "agictl", "system", "set-key", key_type, "--stdin"],
                    input=value + "\n",
                    capture_output=True,
                    text=True,
                    timeout=SEARCH_KEY_TIMEOUT if key_type in SEARCH_KEY_TYPES else timeout,
                )
                result = json.loads(proc.stdout) if proc.stdout else {}
                if result.get("success") and key_type in SEARCH_KEY_TYPES:
                    results.append(search_key_result_line(key_type, result))
                elif result.get("success") and (key_type in MANAGEMENT_FIELDS or key_type == "huggingface"):
                    results.append(f"[green]✅ {key_type}[/] — {result.get('note', '')}")
                elif result.get("success"):
                    count = result.get("files_updated", 0)
                    results.append(f"[green]✅ {key_type}[/] — {count} file(s) updated")
                else:
                    err = result.get("error", proc.stderr.strip() or "Unknown error")
                    errors.append(f"[red]❌ {key_type}[/] — {err}")
            except subprocess.TimeoutExpired:
                errors.append(f"[red]❌ {key_type}[/] — Command timed out")
            except Exception as e:
                errors.append(f"[red]❌ {key_type}[/] — {e}")
        return results, errors

    def _clear_key_inputs(self) -> None:
        for fid in (
            "input-gemini-key",
            "input-vv-token",
            "input-xai-key",
            "input-openai-key",
            "input-anthropic-key",
            "input-openrouter-key",
            "input-brave-search-key",
            "input-exa-key",
            "input-hf-token",
            "input-openrouter-mgmt-key",
            "input-xai-mgmt-key",
            *BALANCE_FIELDS.values(),
        ):
            self.query_one(f"#{fid}", Input).value = ""

    def _persist_balance_settings(self) -> tuple[list[str], list[str]]:
        """Save the [balances] settings typed on this page (`agictl system config set-ini balances …`)."""
        typed = {k: self.query_one(f"#{fid}", Input).value for k, fid in BALANCE_FIELDS.items()}
        changes, err = balance_setting_changes(typed, getattr(self, "_balance", _read_balance_settings()))
        if err:
            return [], [f"[red]❌ balances[/] — {err}"]
        results, errors = [], []
        for key, value in changes:
            try:
                proc = subprocess.run(["sudo", "agictl", "system", "config", "set-ini", "balances", key, value],
                                      capture_output=True, text=True, timeout=30)
                result = json.loads(proc.stdout) if proc.stdout else {}
            except Exception as e:  # noqa: BLE001
                result = {"success": False, "error": str(e)}
            if result.get("success"):
                results.append(f"[green]✅ balances {key}[/] — {value}")
            else:
                errors.append(f"[red]❌ balances {key}[/] — {result.get('error', 'not saved')}")
                break
        return results, errors

    async def _save_keys(self) -> None:
        """Save changed keys via agictl system set-key (non-bootstrap modal)."""
        changes = self._pending_key_changes()
        b_results, b_errors = self._persist_balance_settings()
        if not changes and not (b_results or b_errors):
            self.query_one("#api-keys-feedback", Static).update(
                "[yellow]No changes detected. Enter new values in the fields above.[/]"
            )
            return

        results, errors = self._persist_key_changes(changes)
        results, errors = results + b_results, errors + b_errors
        self.query_one("#api-keys-feedback", Static).update("\n".join(results + errors))

        if results and not errors:
            self.app.notify(
                f"✅ {len(results)} key(s) updated successfully",
                severity="information",
            )
            self._refresh_key_status()
            self._clear_key_inputs()

    async def _complete_coa_setup(self) -> None:
        """Save any typed keys, then assign the selected Recommended COA model."""
        changes = self._pending_key_changes()
        if changes:
            results, errors = self._persist_key_changes(changes)
            self.query_one("#api-keys-feedback", Static).update(
                "\n".join(results + errors)
            )
            if errors:
                return
            self._refresh_key_status()
            self._clear_key_inputs()
            await self._rebuild_coa_section()
        self._set_coa_model()

    def _set_coa_model(self) -> None:
        from agitop.coa_bootstrap import assign_coa_model

        feedback = self.query_one("#api-keys-feedback", Static)
        model = self._selected_model
        try:
            sel = self.query_one("#coa-model-select", Select)
            # Nothing chosen is a value that is not text: it must never become a model key.
            model = sel.value if isinstance(sel.value, str) else ""
        except Exception:
            pass
        if not model:
            feedback.update(
                f"[yellow]Choose a model first. COA stays on {self._coa_current}.[/]"
                if self._coa_current
                else "[yellow]Enter a provider key above, then Set COA model.[/]"
            )
            return
        ok, msg = assign_coa_model(model)
        if not ok:
            feedback.update(f"[red]{msg}[/]")
            return
        self.app.notify(msg, severity="information")
        try:
            self.app._refresh_all_data()
        except Exception:
            pass
        self.dismiss("done")
