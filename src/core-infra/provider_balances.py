"""Provider balances: the credit left on the OpenRouter and xAI accounts (state_provider_balances.md).

Only these two providers report a balance through their API, and both need a
management key for it. Management keys can create and delete API keys, so they
are kept in their own file, `balance_keys.env` (watchdog, 600). Lifeline exports
every line of `provider_keys.env` into every agent's cycle; this file is never
exported, and a key read here never reaches an answer, an error or a log.

Standard library only. The network call is passed in (`get`) so tests use recorded answers.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

KEYS_FILE = os.environ.get("VERSA_BALANCE_KEYS_ENV", "/etc/versa-agi/balance_keys.env")
CACHE_FILE = os.environ.get("VERSA_BALANCE_CACHE", "/var/lib/versa-agi/provider-balances.json")
TIMEOUT_SECONDS = 15

# Provider → (management key variable, the name people know it by, where its balance is shown).
PROVIDERS = {
    "openrouter": ("OPENROUTER_MANAGEMENT_KEY", "OpenRouter", "openrouter.ai → Settings → Credits"),
    "xai": ("XAI_MANAGEMENT_KEY", "xAI", "console.x.ai → Billing"),
}
# `agictl system set-key <type>` → provider.
KEY_TYPES = {"openrouter_management": "openrouter", "xai_management": "xai"}

OPENROUTER_CREDITS = "https://openrouter.ai/api/v1/credits"
XAI_MANAGEMENT = "https://management-api.x.ai"

# setup.ini [balances]: key → (default, smallest, largest).
SETTINGS = {
    "check_minutes": (60, 5, 1440),
    "warn_usd": (10.0, 0.0, 100_000.0),
    "low_usd": (5.0, 0.0, 100_000.0),
}


class BalanceError(Exception):
    """A problem in plain words. Never holds a key. `refused`: the provider said the key is not good."""

    def __init__(self, message: str, refused: bool = False):
        super().__init__(message)
        self.refused = refused


# ── keys ──────────────────────────────────────────────────────────────────────
def read_keys(path: str = "") -> dict:
    """provider → management key, for the providers that have one in the keys file."""
    path = path or KEYS_FILE
    values = {}
    try:
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                name, _, value = line.strip().partition("=")
                if value.strip():
                    values[name.strip()] = value.strip().strip("'\"")
    except OSError:
        return {}
    return {provider: values[var] for provider, (var, _, _) in PROVIDERS.items() if values.get(var)}


def write_key(provider: str, value: str, path: str = "") -> None:
    """Set (or with an empty value remove) one management key. The file stays 600."""
    path = path or KEYS_FILE
    var = PROVIDERS[provider][0]
    lines = []
    try:
        with open(path, encoding="utf-8") as handle:
            lines = [line.rstrip("\n") for line in handle if not line.startswith(f"{var}=")]
    except FileNotFoundError:
        pass
    if value:
        lines.append(f"{var}={value}")
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    tmp = f"{path}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write("\n".join(line for line in lines if line.strip()) + "\n")
    os.replace(tmp, path)
    os.chmod(path, 0o600)


# ── settings ──────────────────────────────────────────────────────────────────
def setting_error(key: str, value: str, other: dict | None = None) -> str:
    """Why `value` cannot be [balances] `key`, or "". `other` holds the other settings, for low < warn."""
    if key not in SETTINGS:
        return f"[balances] has no setting '{key}' (it has: {', '.join(SETTINGS)})."
    default, low, high = SETTINGS[key]
    try:
        number = int(value) if isinstance(default, int) else float(value)
    except (TypeError, ValueError):
        kind = "a whole number of minutes" if isinstance(default, int) else "an amount in dollars"
        return f"{key} must be {kind}, not '{value}'."
    if not low <= number <= high:
        return f"{key} must be from {low:g} to {high:g}."
    other = other or {}
    if key == "low_usd" and "warn_usd" in other and number >= float(other["warn_usd"]):
        return f"low_usd (red) must be less than warn_usd (yellow, now {float(other['warn_usd']):g})."
    if key == "warn_usd" and "low_usd" in other and number <= float(other["low_usd"]):
        return f"warn_usd (yellow) must be more than low_usd (red, now {float(other['low_usd']):g})."
    return ""


def read_settings(read=None) -> dict:
    """[balances] as numbers. `read(section, key, default)` reads setup.ini. A stored value that is not
    valid is reported in `problems` and the default is used for it, so the fault is seen, not hidden."""
    if read is None:
        try:
            from model_catalog import read_setup_value as read
        except ImportError:
            read = lambda section, key, default: default  # noqa: E731
    out, problems = {}, []
    for key, (default, _, _) in SETTINGS.items():
        raw = str(read("balances", key, str(default)) or "").strip() or str(default)
        err = setting_error(key, raw)
        if err:
            problems.append(f"setup.ini [balances] {err} Using {default:g}.")
            out[key] = default
        else:
            out[key] = int(raw) if isinstance(default, int) else float(raw)
    if out["low_usd"] >= out["warn_usd"]:
        problems.append(f"setup.ini [balances] low_usd ({out['low_usd']:g}) is not less than warn_usd "
                        f"({out['warn_usd']:g}). Using 5 and 10.")
        out["low_usd"], out["warn_usd"] = SETTINGS["low_usd"][0], SETTINGS["warn_usd"][0]
    out["problems"] = problems
    return out


def level(balance, settings: dict) -> str:
    """"low" (red), "warn" (yellow), "ok" (green), or "" with no figure."""
    if not isinstance(balance, (int, float)):
        return ""
    if balance <= settings["low_usd"]:
        return "low"
    if balance <= settings["warn_usd"]:
        return "warn"
    return "ok"


# ── reading the providers ─────────────────────────────────────────────────────
def _get(url: str, key: str, timeout: int = TIMEOUT_SECONDS):
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {key}"}, method="GET")
    with urllib.request.urlopen(request, timeout=timeout) as reply:
        return json.loads(reply.read().decode("utf-8"))


def _call(get, url: str, key: str, name: str):
    get = get or _get   # looked up when called, so a test that replaces _get never reaches the network
    try:
        return get(url, key)
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise BalanceError(f"{name} refused the management key ({exc.code}). Check that it is a "
                               "management key, not an API key, and that it was not revoked.", refused=True) from exc
        if exc.code == 429:
            raise BalanceError(f"{name} is limiting requests right now (429).") from exc
        raise BalanceError(f"{name} answered {exc.code}.") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise BalanceError(f"{name} could not be reached ({getattr(exc, 'reason', exc)}).") from exc
    except ValueError as exc:
        raise BalanceError(f"{name} sent an answer that could not be read.") from exc


def read_openrouter(key: str, get=None) -> float:
    """Credit left in USD: total bought minus total used (GET /api/v1/credits, management key)."""
    data = _call(get, OPENROUTER_CREDITS, key, "OpenRouter")
    body = data.get("data") if isinstance(data, dict) else None
    try:
        return round(float(body["total_credits"]) - float(body["total_usage"]), 2)
    except (TypeError, KeyError, ValueError) as exc:
        raise BalanceError("OpenRouter's answer has no credit totals.") from exc


def read_xai(key: str, get=None) -> float:
    """Prepaid credit left in USD. The team comes from the key itself; the balance is in USD cents with
    credit negative (xAI's example: a $10 purchase is -1000)."""
    who = _call(get, f"{XAI_MANAGEMENT}/auth/management-keys/validation", key, "xAI")
    team = ""
    if isinstance(who, dict):
        team = who.get("scopeId") if who.get("scope") == "SCOPE_TEAM" else ""
        team = team or who.get("teamId") or ""
    if not team:
        raise BalanceError("xAI did not say which team this management key belongs to. Use a key made for a team.")
    data = _call(get, f"{XAI_MANAGEMENT}/v1/billing/teams/{team}/prepaid/balance", key, "xAI")
    try:
        cents = int(str(data["total"]["val"]))
    except (TypeError, KeyError, ValueError) as exc:
        raise BalanceError("xAI's answer has no prepaid total.") from exc
    return round(-cents / 100, 2)


READERS = {"openrouter": read_openrouter, "xai": read_xai}


def check_one(provider: str, key: str, get=None) -> float:
    """One provider's balance in USD. Raises BalanceError."""
    return READERS[provider](key, get=get)


# ── the cache ─────────────────────────────────────────────────────────────────
def load_cache(path: str = "") -> dict:
    try:
        with open(path or CACHE_FILE, encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_cache(data: dict, path: str = "") -> None:
    path = path or CACHE_FILE
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    tmp = f"{path}.tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)
    os.replace(tmp, path)
    os.chmod(path, 0o600)


def is_due(cache: dict, keys: dict, settings: dict, now: float | None = None) -> bool:
    """A check is due when the last one is older than check_minutes, or the set of keys changed."""
    now = time.time() if now is None else now
    if sorted(keys) != sorted((cache.get("providers") or {}).keys()):
        return True
    return now - float(cache.get("checked_at") or 0) >= settings["check_minutes"] * 60


def refresh(keys: dict, settings: dict, cache: dict | None = None, *, get=None, now: float | None = None) -> dict:
    """Read every provider that has a management key. A failed read keeps the last figure and its time."""
    now = time.time() if now is None else now
    before = (cache or {}).get("providers") or {}
    providers = {}
    for provider, key in keys.items():
        name = PROVIDERS[provider][1]
        entry = {"name": name, "balance_usd": None, "read_at": None, "error": ""}
        try:
            entry["balance_usd"] = check_one(provider, key, get=get)
            entry["read_at"] = now
        except BalanceError as exc:
            entry["error"] = str(exc)
            last = before.get(provider) or {}
            entry["balance_usd"], entry["read_at"] = last.get("balance_usd"), last.get("read_at")
        providers[provider] = entry
    return {"checked_at": now, "providers": providers}


def view(cache: dict, settings: dict) -> dict:
    """The cache with each provider's colour level, what agitop and `agictl provider balance` show."""
    providers = {}
    for provider, entry in (cache.get("providers") or {}).items():
        providers[provider] = {**entry, "level": level(entry.get("balance_usd"), settings),
                               "where": PROVIDERS.get(provider, ("", "", ""))[2]}
    return {"checked_at": cache.get("checked_at"), "providers": providers,
            "settings": {k: settings[k] for k in SETTINGS}, "problems": settings.get("problems", [])}


def money(value) -> str:
    return f"${value:,.2f}" if isinstance(value, (int, float)) else "—"
