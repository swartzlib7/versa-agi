"""Embeddings for knowledge collections (state_knowledge_search.md, KNOW-03, KNOW-04).

An embedding model turns a text into a list of numbers that stands for its
meaning. It is used when a passage is stored and when a question is asked,
with the same model both times. It never answers anything.

One provider today: OpenRouter's `/embeddings` endpoint (a local model is the
next one). Standard library only. The provider key is read here, as watchdog,
and never reaches an agent's process or an answer.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request

PROVIDERS = {"openrouter": "https://openrouter.ai/api/v1/embeddings"}
MODEL_LISTS = {"openrouter": "https://openrouter.ai/api/v1/embeddings/models"}
DEFAULT_PROVIDER = "openrouter"
# The model Versa AGi ships with: chosen because it is served under the
# strictest privacy settings a provider account can have (zero data retention),
# handles many languages and long passages, and also runs on a machine of one's
# own, so the same vectors can be made locally later. Any other model can be
# chosen; the account's own privacy settings decide which ones it may use.
SHIPPED_MODEL = "qwen/qwen3-embedding-8b"
BATCH = 32                    # passages per request
MAX_TEXT_CHARS = 24_000       # one passage sent; longer is cut (a PDF page is far shorter)
TIMEOUT_SECONDS = 60


class EmbedError(Exception):
    """A problem to tell the caller in plain words. Never holds a key."""


def provider_key(provider: str) -> str:
    """The provider's API key: environment, the provider keys file, then the settings file."""
    try:
        import provider_registry as registry
    except ImportError:                       # tests and odd layouts
        return ""
    env_var = registry._KEY_ENV_VAR.get(provider, "")
    if env_var and (os.environ.get(env_var) or "").strip():
        return os.environ[env_var].strip()
    if env_var:
        value = registry._read_env_file_key(registry.PROVIDER_KEYS_ENV, env_var)
        if value:
            return value
    section, option = registry._KEY_SETUP_INI.get(provider, ("", ""))
    if section:
        try:
            return (registry.read_setup_value(section, option, "") or "").strip()
        except Exception:
            return ""
    return ""


def _post(url: str, key: str, payload: dict, timeout: int):
    request = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(request, timeout=timeout) as reply:
        return json.loads(reply.read().decode("utf-8"))


def embed(model: str, texts: list[str], *, provider: str = DEFAULT_PROVIDER, key: str | None = None,
          post=_post, timeout: int = TIMEOUT_SECONDS) -> tuple[list[list[float]], int]:
    """(one vector per text, tokens the provider counted). Raises EmbedError."""
    url = PROVIDERS.get(provider)
    if not url:
        raise EmbedError(f"'{provider}' is not an embedding provider this version can use "
                         f"(it can use: {', '.join(sorted(PROVIDERS))}).")
    if not model:
        raise EmbedError("No embedding model is set.")
    key = provider_key(provider) if key is None else key
    if not key:
        raise EmbedError(f"There is no API key for {provider} on this machine. The Primary User sets it "
                         "in agitop under API Keys.")
    if not texts:
        return [], 0
    payload = {"model": model, "input": [str(text)[:MAX_TEXT_CHARS] or " " for text in texts]}
    try:
        data = post(url, key, payload, timeout)
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            body = json.loads(exc.read().decode("utf-8", "replace"))
            detail = " ".join(str((body.get("error") or {}).get("message") or body.get("message") or "").split())
        except Exception:
            pass
        if exc.code in (401, 403):
            raise EmbedError(f"{provider} refused the API key ({exc.code}).") from exc
        if exc.code == 402:
            raise EmbedError(f"The {provider} account has no credit left (402).") from exc
        if exc.code == 404 and any(word in detail.lower() for word in ("data policy", "guardrail", "zdr")):
            # The model exists; the account's own privacy settings rule out everyone who serves it.
            raise EmbedError(
                f"The {provider} account's privacy settings do not allow '{model}': no provider of that model "
                "meets them (for example a zero-data-retention rule). The Primary User can change this in the "
                f"{provider} account's privacy settings, or another embedding model can be chosen.") from exc
        if exc.code == 404:
            raise EmbedError(f"{provider} has no embedding model named '{model}' (404). {detail[:200]}".strip()) from exc
        if exc.code == 429:
            raise EmbedError(f"{provider} is limiting requests right now (429). Try again in a minute.") from exc
        raise EmbedError(f"{provider} answered {exc.code}. {detail[:200]}".strip()) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise EmbedError(f"{provider} could not be reached ({getattr(exc, 'reason', exc)}).") from exc
    except ValueError as exc:
        raise EmbedError(f"{provider} sent an answer that could not be read.") from exc
    if isinstance(data, dict) and data.get("error"):
        message = data["error"].get("message") if isinstance(data["error"], dict) else data["error"]
        raise EmbedError(f"{provider}: {str(message)[:200]}")
    rows = data.get("data") if isinstance(data, dict) else None
    if not isinstance(rows, list) or len(rows) != len(texts):
        raise EmbedError(f"{provider} returned {len(rows) if isinstance(rows, list) else 'no'} vectors "
                         f"for {len(texts)} texts.")
    rows = sorted(rows, key=lambda row: row.get("index", 0))
    vectors = [row.get("embedding") for row in rows]
    if not all(isinstance(vector, list) and vector for vector in vectors):
        raise EmbedError(f"{provider} returned an answer without vectors.")
    usage = data.get("usage") or {}
    return vectors, int(usage.get("total_tokens") or usage.get("prompt_tokens") or 0)


def embed_pending(conn, index, model: str, *, name: str | None = None, provider: str = DEFAULT_PROVIDER,
                  budget_seconds: float = 80, embed_fn=embed) -> dict:
    """Make the vectors that are missing for ``model``, in batches, until done or out of time.

    Vectors made with another model are removed first: they cannot be compared.
    Returns {"embedded", "remaining", "tokens", "removed_from_another_model"}.
    """
    started = time.monotonic()
    report = {"embedded": 0, "remaining": 0, "tokens": 0,
              "removed_from_another_model": index.drop_other_models(conn, model)}
    rows = index.pending(conn, model, name)
    position = 0
    while position < len(rows):
        if time.monotonic() - started > budget_seconds:
            break
        batch = rows[position:position + BATCH]
        vectors, tokens = embed_fn(model, [row["body"] for row in batch], provider=provider)
        index.store_vectors(conn, model, batch, vectors)
        report["embedded"] += len(batch)
        report["tokens"] += tokens
        position += len(batch)
    report["remaining"] = len(rows) - position
    return report


def _get(url: str, timeout: int):
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as reply:
        return json.loads(reply.read().decode("utf-8"))


def available_models(provider: str = DEFAULT_PROVIDER, *, get=_get, timeout: int = 30) -> list[dict]:
    """The provider's embedding models: the shipped one first, then open-weight
    models (they can also run on this machine), each group cheapest first.

    This is what the provider offers. Whether an account may use one depends
    on that account's own privacy settings: `embedding set` tries the model and
    says so when it is refused for that reason.
    """
    url = MODEL_LISTS.get(provider)
    if not url:
        raise EmbedError(f"'{provider}' is not an embedding provider this version can use "
                         f"(it can use: {', '.join(sorted(MODEL_LISTS))}).")
    try:
        data = get(url, timeout)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise EmbedError(f"{provider} could not be reached ({getattr(exc, 'reason', exc)}).") from exc
    except ValueError as exc:
        raise EmbedError(f"{provider} sent a list that could not be read.") from exc
    rows = data.get("data") if isinstance(data, dict) else data
    models = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        try:
            price = round(float((row.get("pricing") or {}).get("prompt") or 0) * 1_000_000, 4)
        except (TypeError, ValueError):
            price = None
        inputs = (row.get("architecture") or {}).get("input_modalities") or row.get("input_modalities") or []
        # Open weights: the same model can also run on this machine (KNOW-08), so the
        # vectors made through the provider keep working without sending text out.
        weights = (row.get("hugging_face_id") or "").strip()
        open_weights = bool(row.get("is_open_weight")) or bool(weights)
        models.append({"model": row["id"], "name": row.get("name") or row["id"],
                       "usd_per_million_tokens": price, "longest_passage_tokens": row.get("context_length"),
                       "takes_images": "image" in inputs, "open_weights": open_weights,
                       "weights": weights if open_weights else "",
                       "shipped": row["id"] == SHIPPED_MODEL})
    models.sort(key=lambda m: (not m["shipped"], not m["open_weights"], m["usd_per_million_tokens"] is None,
                               m["usd_per_million_tokens"] or 0, m["model"]))
    return models


def question_vector(model: str, question: str, *, provider: str = DEFAULT_PROVIDER, embed_fn=embed):
    vectors, _ = embed_fn(model, [question], provider=provider)
    return vectors[0]
