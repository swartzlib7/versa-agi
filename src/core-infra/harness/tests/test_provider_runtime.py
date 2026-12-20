"""Unit tests for TD-DRIVER-001 MD-1 catalog-driven Provider routing."""

from __future__ import annotations

import os
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

CORE_INFRA = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
sys.path.insert(0, CORE_INFRA)

from harness.model_params import detect_provider_family, to_native_kwargs  # noqa: E402
from model_catalog import load_catalog, load_providers  # noqa: E402
from provider_runtime import (  # noqa: E402
    ProviderRuntimeError,
    create_google_genai_client,
    create_langchain_client,
    create_openai_sdk_client,
    resolve_provider_api_key,
    resolve_provider_route,
)

REPOSITORY_MODELS_INI = os.path.join(os.path.dirname(CORE_INFRA), "models.ini")
MODELS_INI = REPOSITORY_MODELS_INI if os.path.isfile(REPOSITORY_MODELS_INI) else None


PROVIDERS = {
    "google": {"cls": "ChatGoogleGenerativeAI", "enabled": True},
    "openai": {"cls": "ChatOpenAI", "enabled": True},
    "anthropic": {"cls": "ChatAnthropic", "enabled": True},
    "xai": {"cls": "ChatOpenAI", "enabled": True},
    "openrouter": {"cls": "ChatOpenAI", "enabled": True},
    "ollama": {"cls": "ChatOllama", "enabled": True},
    "llamacpp": {"cls": "ChatOpenAI", "enabled": True},
}


def _catalog_row(provider: str) -> dict:
    return {
        "provider": provider,
        "enabled": True,
        "input_modalities": "text",
        "output_modalities": "text",
    }


class TestExactProviderRoutes(unittest.TestCase):
    def test_provider_slug_not_model_shape_selects_cloud_transport(self):
        cases = {
            "openai/gpt-looking-google-model": (
                "google",
                "ChatGoogleGenerativeAI",
                "google-generativeai",
            ),
            "gemini-looking-openai-model": (
                "openai",
                "ChatOpenAI",
                "https://api.openai.com/v1",
            ),
            "grok-looking-anthropic-model": (
                "anthropic",
                "ChatAnthropic",
                "https://api.anthropic.com",
            ),
            "claude-looking-xai-model": (
                "xai",
                "ChatOpenAI",
                "https://api.x.ai/v1",
            ),
            "plain-openrouter-model": (
                "openrouter",
                "ChatOpenAI",
                "https://openrouter.ai/api/v1",
            ),
        }
        catalog = {
            key: _catalog_row(expected[0])
            for key, expected in cases.items()
        }
        for key, (slug, client, endpoint) in cases.items():
            with self.subTest(key=key):
                route = resolve_provider_route(
                    key,
                    catalog=catalog,
                    providers=PROVIDERS,
                )
                self.assertEqual(route.provider_slug, slug)
                self.assertEqual(route.client_type, client)
                self.assertEqual(route.endpoint, endpoint)
                self.assertEqual(route.api_model, key)
                self.assertFalse(route.local)

    def test_openrouter_headers_are_route_metadata(self):
        route = resolve_provider_route(
            "plain",
            catalog={"plain": _catalog_row("openrouter")},
            providers=PROVIDERS,
        )
        self.assertEqual(route.default_headers["X-OpenRouter-Title"], "Versa AGi")
        import public_links
        self.assertEqual(route.default_headers["HTTP-Referer"], public_links.WEBSITE)
        self.assertEqual(
            route.default_headers["X-OpenRouter-Categories"], "personal-agent"
        )

    def test_unknown_catalog_model_fails_cleanly(self):
        with self.assertRaises(ProviderRuntimeError) as raised:
            resolve_provider_route(
                "missing",
                catalog={},
                providers=PROVIDERS,
            )
        self.assertEqual(raised.exception.code, "invalid_model")

    def test_absent_provider_fails_cleanly(self):
        with self.assertRaises(ProviderRuntimeError) as raised:
            resolve_provider_route(
                "model",
                catalog={"model": _catalog_row("absent")},
                providers=PROVIDERS,
            )
        self.assertEqual(raised.exception.code, "provider_missing")

    def test_provider_class_mismatch_is_rejected(self):
        providers = {**PROVIDERS, "openai": {"cls": "ChatAnthropic"}}
        with self.assertRaises(ProviderRuntimeError) as raised:
            resolve_provider_route(
                "model",
                catalog={"model": _catalog_row("openai")},
                providers=providers,
            )
        self.assertEqual(raised.exception.code, "provider_invalid")

    def test_unsupported_provider_is_rejected(self):
        providers = {**PROVIDERS, "custom": {"cls": "CustomClient"}}
        with self.assertRaises(ProviderRuntimeError) as raised:
            resolve_provider_route(
                "model",
                catalog={"model": _catalog_row("custom")},
                providers=providers,
            )
        self.assertEqual(raised.exception.code, "provider_unsupported")

    def test_local_routes_preserve_deployment_endpoint_and_sycl_api_id(self):
        with tempfile.NamedTemporaryFile("w", delete=False) as handle:
            handle.write("[sycl_models]\nlocal-model = model.gguf, served-model.gguf\n")
            ini_path = handle.name
        try:
            llama = resolve_provider_route(
                "local-model",
                catalog={"local-model": _catalog_row("llamacpp")},
                providers=PROVIDERS,
                gpu_backend="intel",
                inference_url="http://inference:8080/",
                models_ini_path=ini_path,
            )
            ollama = resolve_provider_route(
                "ollama-model",
                catalog={"ollama-model": _catalog_row("ollama")},
                providers=PROVIDERS,
                gpu_backend="standard",
                inference_url="http://ollama:11434/",
            )
        finally:
            os.unlink(ini_path)

        self.assertTrue(llama.local)
        self.assertEqual(llama.endpoint, "http://inference:8080/v1")
        self.assertEqual(llama.api_model, "served-model")
        self.assertEqual(llama.client_type, "ChatOpenAI")
        self.assertEqual(ollama.endpoint, "http://ollama:11434")
        self.assertEqual(ollama.api_model, "ollama-model")
        self.assertEqual(ollama.client_type, "ChatOllama")

    def test_sycl_api_id_survives_duplicate_ini_sections(self):
        """Live models.ini has a second [providers] header; strict parse used to drop the map."""
        with tempfile.NamedTemporaryFile("w", delete=False) as handle:
            handle.write(
                "[providers]\n"
                "llamacpp = true|Local|ChatOpenAI\n"
                "[providers]\n"
                "llamacpp = true|Local|ChatOpenAI\n"
                "[sycl_models]\n"
                "qwen3.8:27b = unsloth/Qwen3.8-27B-GGUF,Qwen3.8-27B-UD-Q6_K_XL.gguf,23\n"
            )
            ini_path = handle.name
        try:
            route = resolve_provider_route(
                "qwen3.8:27b",
                catalog={"qwen3.8:27b": _catalog_row("llamacpp")},
                providers=PROVIDERS,
                gpu_backend="intel",
                inference_url="http://localhost:8080",
                models_ini_path=ini_path,
            )
        finally:
            os.unlink(ini_path)
        self.assertEqual(route.api_model, "Qwen3.8-27B-UD-Q6_K_XL")


class TestShippedCatalogRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = load_catalog(MODELS_INI)
        cls.providers = load_providers(MODELS_INI)

    def test_each_cloud_provider_has_an_exact_executable_route(self):
        expected_clients = {
            "google": "ChatGoogleGenerativeAI",
            "openai": "ChatOpenAI",
            "anthropic": "ChatAnthropic",
            "xai": "ChatOpenAI",
            "openrouter": "ChatOpenAI",
        }
        for slug, client_type in expected_clients.items():
            keys = [
                key
                for key, model in self.catalog.items()
                if model.get("provider") == slug
            ]
            self.assertTrue(keys, f"no shipped catalog Model for Provider '{slug}'")
            with self.subTest(provider=slug, catalog_key=keys[0]):
                route = resolve_provider_route(
                    keys[0],
                    catalog=self.catalog,
                    providers=self.providers,
                )
                self.assertEqual(route.provider_slug, slug)
                self.assertEqual(route.client_type, client_type)

    def test_bound_input_models_use_their_exact_catalog_provider_routes(self):
        cases = {
            "gpt-5.5-2026-04-23": (
                "openai",
                "ChatOpenAI",
                "https://api.openai.com/v1",
            ),
            "gemini-3.1-flash-lite": (
                "google",
                "ChatGoogleGenerativeAI",
                "google-generativeai",
            ),
            "grok-4.5": (
                "xai",
                "ChatOpenAI",
                "https://api.x.ai/v1",
            ),
            "openai/gpt-5.6-luna": (
                "openrouter",
                "ChatOpenAI",
                "https://openrouter.ai/api/v1",
            ),
        }
        for catalog_key, expected in cases.items():
            with self.subTest(catalog_key=catalog_key):
                route = resolve_provider_route(
                    catalog_key,
                    catalog=self.catalog,
                    providers=self.providers,
                )
                self.assertEqual(
                    (route.provider_slug, route.client_type, route.endpoint),
                    expected,
                )
                self.assertEqual(route.api_model, catalog_key)


class TestRuntimeKeysAndClients(unittest.TestCase):
    def test_key_resolution_prefers_environment(self):
        self.assertEqual(
            resolve_provider_api_key(
                "openai",
                environ={"OPENAI_API_KEY": "env-key"},
                key_files=[],
            ),
            "env-key",
        )

    def test_key_resolution_reads_exported_key_file(self):
        with tempfile.NamedTemporaryFile("w", delete=False) as handle:
            handle.write("export XAI_API_KEY='file-key'\n")
            path = handle.name
        try:
            value = resolve_provider_api_key(
                "xai",
                environ={},
                key_files=[path],
            )
        finally:
            os.unlink(path)
        self.assertEqual(value, "file-key")

    def test_langchain_openrouter_client_uses_resolved_route(self):
        route = resolve_provider_route(
            "plain-name",
            catalog={"plain-name": _catalog_row("openrouter")},
            providers=PROVIDERS,
        )
        fake_module = types.ModuleType("langchain_openai")

        class FakeChatOpenAI:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

        fake_module.ChatOpenAI = FakeChatOpenAI
        with patch.dict(sys.modules, {"langchain_openai": fake_module}):
            client = create_langchain_client(
                route,
                native_params={"temperature": 0.3},
                key_resolver=lambda slug: f"{slug}-key",
            )
        self.assertEqual(client.kwargs["model"], "plain-name")
        self.assertEqual(
            client.kwargs["base_url"],
            "https://openrouter.ai/api/v1",
        )
        self.assertEqual(client.kwargs["api_key"], "openrouter-key")
        self.assertEqual(client.kwargs["temperature"], 0.3)
        self.assertEqual(client.kwargs["default_headers"]["X-OpenRouter-Title"], "Versa AGi")

    def _fake_client(self, module_name, class_name):
        fake_module = types.ModuleType(module_name)

        class FakeClient:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

        setattr(fake_module, class_name, FakeClient)
        return fake_module

    def test_google_client_receives_the_thinking_level(self):
        """The level was computed and then dropped: Gemini 3+ ran at Google's default (N8)."""
        route = resolve_provider_route(
            "gemini-3.7-flash",
            catalog={"gemini-3.7-flash": _catalog_row("google")},
            providers=PROVIDERS,
        )
        fake = self._fake_client("langchain_google_genai", "ChatGoogleGenerativeAI")
        with patch.dict(sys.modules, {"langchain_google_genai": fake}):
            client = create_langchain_client(
                route,
                native_params={"thinking_level": "high", "streaming": True},
                key_resolver=lambda slug: f"{slug}-key",
            )
        self.assertEqual(client.kwargs["thinking_level"], "high")
        self.assertTrue(client.kwargs["streaming"])
        self.assertEqual(client.kwargs["google_api_key"], "google-key")
        self.assertNotIn("temperature", client.kwargs)

    def test_google_client_keeps_the_gemini_2_5_budget(self):
        route = resolve_provider_route(
            "gemini-2.5-flash",
            catalog={"gemini-2.5-flash": _catalog_row("google")},
            providers=PROVIDERS,
        )
        fake = self._fake_client("langchain_google_genai", "ChatGoogleGenerativeAI")
        with patch.dict(sys.modules, {"langchain_google_genai": fake}):
            client = create_langchain_client(
                route,
                native_params={"temperature": 0.2, "model_kwargs": {"thinking_budget": 4096}},
                key_resolver=lambda slug: "k",
            )
        self.assertEqual(client.kwargs["thinking_budget"], 4096)
        self.assertEqual(client.kwargs["temperature"], 0.2)

    def test_anthropic_client_receives_limit_stream_and_adaptive_thinking(self):
        route = resolve_provider_route(
            "claude-fable-5-2",
            catalog={"claude-fable-5-2": _catalog_row("anthropic")},
            providers=PROVIDERS,
        )
        fake = self._fake_client("harness.anthropic_chat", "HarnessChatAnthropic")
        beat = object()
        with patch.dict(sys.modules, {"harness.anthropic_chat": fake}):
            client = create_langchain_client(
                route,
                native_params={
                    "thinking": {"type": "adaptive", "display": "summarized"},
                    "output_config": {"effort": "high"},
                    "max_tokens": 64000,
                    "streaming": True,
                },
                key_resolver=lambda slug: f"{slug}-key",
                callbacks=[beat],
            )
        self.assertEqual(client.kwargs["max_tokens"], 64000)
        self.assertTrue(client.kwargs["streaming"])
        self.assertEqual(client.kwargs["thinking"]["type"], "adaptive")
        self.assertEqual(client.kwargs["output_config"], {"effort": "high"})
        self.assertEqual(client.kwargs["callbacks"], [beat])
        self.assertNotIn("temperature", client.kwargs)

    def test_anthropic_client_carries_the_cache_field_to_the_request(self):
        """§2.7 B16: the top-level field rides in model_kwargs, which the client spreads into each request."""
        route = resolve_provider_route(
            "claude-opus-5-5",
            catalog={"claude-opus-5-5": _catalog_row("anthropic")},
            providers=PROVIDERS,
        )
        fake = self._fake_client("harness.anthropic_chat", "HarnessChatAnthropic")
        with patch.dict(sys.modules, {"harness.anthropic_chat": fake}):
            marked = create_langchain_client(
                route, native_params={"max_tokens": 64000, "cache_control": {"type": "ephemeral"}},
                key_resolver=lambda slug: f"{slug}-key",
            )
            plain = create_langchain_client(
                route, native_params={"max_tokens": 64000}, key_resolver=lambda slug: f"{slug}-key",
            )
        self.assertEqual(marked.kwargs["model_kwargs"], {"cache_control": {"type": "ephemeral"}})
        self.assertNotIn("cache_control", marked.kwargs)
        self.assertNotIn("model_kwargs", plain.kwargs)

    def test_anthropic_client_still_takes_temperature_for_older_models(self):
        route = resolve_provider_route(
            "claude-sonnet-4-6",
            catalog={"claude-sonnet-4-6": _catalog_row("anthropic")},
            providers=PROVIDERS,
        )
        fake = self._fake_client("harness.anthropic_chat", "HarnessChatAnthropic")
        with patch.dict(sys.modules, {"harness.anthropic_chat": fake}):
            client = create_langchain_client(
                route,
                native_params={"temperature": 0.2, "streaming": True},
                key_resolver=lambda slug: "k",
            )
        self.assertEqual(client.kwargs["temperature"], 0.2)
        self.assertNotIn("callbacks", client.kwargs)

    def test_raw_openai_client_uses_provider_route(self):
        route = resolve_provider_route(
            "not-a-grok-name",
            catalog={"not-a-grok-name": _catalog_row("xai")},
            providers=PROVIDERS,
        )
        fake_module = types.ModuleType("openai")

        class FakeOpenAI:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

        fake_module.OpenAI = FakeOpenAI
        with patch.dict(sys.modules, {"openai": fake_module}):
            client = create_openai_sdk_client(
                route,
                key_resolver=lambda slug: f"{slug}-key",
            )
        self.assertEqual(client.kwargs["base_url"], "https://api.x.ai/v1")
        self.assertEqual(client.kwargs["api_key"], "xai-key")

    def test_missing_key_is_normalized(self):
        route = resolve_provider_route(
            "model",
            catalog={"model": _catalog_row("openai")},
            providers=PROVIDERS,
        )
        fake_module = types.ModuleType("langchain_openai")
        fake_module.ChatOpenAI = object
        with patch.dict(sys.modules, {"langchain_openai": fake_module}):
            with self.assertRaises(ProviderRuntimeError) as raised:
                create_langchain_client(route, key_resolver=lambda slug: "")
        self.assertEqual(raised.exception.code, "no_key")

    def test_google_genai_client_uses_resolved_key(self):
        route = resolve_provider_route(
            "gemini-image",
            catalog={"gemini-image": _catalog_row("google")},
            providers=PROVIDERS,
        )
        google_module = types.ModuleType("google")
        genai_module = types.ModuleType("google.genai")

        class FakeClient:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

        genai_module.Client = FakeClient
        google_module.genai = genai_module
        with patch.dict(
            sys.modules,
            {"google": google_module, "google.genai": genai_module},
        ):
            client = create_google_genai_client(
                route,
                key_resolver=lambda slug: f"{slug}-key",
            )
        self.assertEqual(client.kwargs["api_key"], "google-key")

    def test_non_google_transport_rejects_google_genai_client(self):
        route = resolve_provider_route(
            "model",
            catalog={"model": _catalog_row("openrouter")},
            providers=PROVIDERS,
        )
        with self.assertRaises(ProviderRuntimeError) as raised:
            create_google_genai_client(route, key_resolver=lambda slug: "key")
        self.assertEqual(raised.exception.code, "provider_unsupported")

    def test_non_openai_transport_rejects_raw_openai_client(self):
        route = resolve_provider_route(
            "model",
            catalog={"model": _catalog_row("google")},
            providers=PROVIDERS,
        )
        with self.assertRaises(ProviderRuntimeError) as raised:
            create_openai_sdk_client(route, key_resolver=lambda slug: "key")
        self.assertEqual(raised.exception.code, "provider_unsupported")


class TestProviderFamilyCompatibility(unittest.TestCase):
    def test_catalog_provider_precedes_model_name_fallback(self):
        self.assertEqual(
            detect_provider_family("gemini-looking", "openai"),
            "openai_compat",
        )
        self.assertEqual(
            detect_provider_family("gpt-looking", "google"),
            "google",
        )

    def test_openrouter_reasoning_shape_uses_provider_not_slash(self):
        native = to_native_kwargs(
            "openai_compat",
            "plain-name",
            {
                "temperature": 0.2,
                "reasoning_effort": "high",
                "extra": {},
            },
            provider_slug="openrouter",
        )
        self.assertEqual(native["temperature"], 0.2)
        self.assertEqual(native["extra_body"]["reasoning"]["effort"], "high")

    def test_direct_openai_reasoning_ignores_slash_in_catalog_key(self):
        native = to_native_kwargs(
            "openai_compat",
            "vendor/name",
            {
                "temperature": 0.2,
                "reasoning_effort": "high",
                "extra": {},
            },
            provider_slug="openai",
        )
        self.assertEqual(native["reasoning_effort"], "high")
        self.assertNotIn("extra_body", native)
        self.assertNotIn("temperature", native)

    def test_direct_openai_sends_explicit_none_reasoning_for_tools(self):
        # A model on Chat Completions (before GPT-5.6): the explicit none stays.
        native = to_native_kwargs(
            "openai_compat",
            "gpt-5.5",
            {
                "temperature": 0.2,
                "reasoning_effort": "none",
                "extra": {},
            },
            provider_slug="openai",
        )
        self.assertEqual(native["reasoning_effort"], "none")
        self.assertEqual(native["temperature"], 0.2)
        self.assertNotIn("extra_body", native)

    def test_direct_openai_gpt_56_uses_the_responses_endpoint(self):
        native = to_native_kwargs(
            "openai_compat",
            "gpt-5.6-terra",
            {
                "temperature": 0.2,
                "reasoning_effort": "none",
                "extra": {},
            },
            provider_slug="openai",
        )
        self.assertNotIn("reasoning_effort", native)
        self.assertTrue(native["use_responses_api"])
        self.assertEqual(native["reasoning"], {"effort": "none"})
        self.assertEqual(native["temperature"], 0.2)
        self.assertNotIn("extra_body", native)

    def test_openrouter_explicitly_disables_none_reasoning(self):
        native = to_native_kwargs(
            "openai_compat",
            "openai/gpt-5.6-terra",
            {
                "temperature": 0.2,
                "reasoning_effort": "none",
                "extra": {},
            },
            provider_slug="openrouter",
        )
        self.assertNotIn("reasoning_effort", native)
        self.assertEqual(native["extra_body"]["reasoning"], {"enabled": False})
        self.assertEqual(native["temperature"], 0.2)

    def test_openrouter_glm_53_flash_keeps_reasoning_on(self):
        native = to_native_kwargs(
            "openai_compat",
            "z-ai/glm-5.3-flash",
            {
                "temperature": 0.2,
                "reasoning_effort": "max",
                "extra": {},
            },
            provider_slug="openrouter",
        )
        self.assertEqual(native["extra_body"]["reasoning"], {"effort": "max"})
        self.assertNotEqual(native["extra_body"]["reasoning"].get("enabled"), False)

    def test_gemini_3_uses_thinking_level_without_sampling_or_budget(self):
        native = to_native_kwargs(
            "google",
            "gemini-3.7-flash",
            {
                "temperature": 0.2,
                "reasoning_effort": "medium",
                "extra": {},
            },
            provider_slug="google",
        )
        self.assertEqual(native, {"thinking_level": "medium"})

    def test_gemini_2_5_keeps_thinking_budget_shape(self):
        native = to_native_kwargs(
            "google",
            "gemini-2.5-flash",
            {
                "temperature": 0.2,
                "reasoning_effort": "low",
                "extra": {},
            },
            provider_slug="google",
        )
        self.assertEqual(native["temperature"], 0.2)
        self.assertEqual(native["model_kwargs"]["thinking_budget"], 4096)


if __name__ == "__main__":
    unittest.main()
