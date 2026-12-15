"""CM-2 regressions for exact ModelDriver-backed VIEW INJECT."""

from __future__ import annotations

# This module needs langchain_core. An interpreter without it skips the whole module with that
# reason instead of failing to load; the harness interpreter has it and runs it. run_tests.py
# checks that every test passes on at least one interpreter.
import importlib.util as _importlib_util
import unittest as _unittest

if _importlib_util.find_spec("langchain_core") is None:
    raise _unittest.SkipTest("langchain_core is not installed in this interpreter; "
                             "the harness interpreter runs this module")

import os
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

CORE_INFRA = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
SRC_MODELS = os.path.join(os.path.dirname(CORE_INFRA), "models.ini")
sys.path.insert(0, CORE_INFRA)

from harness.agent_harness import _build_view_image_message  # noqa: E402
from model_catalog import load_catalog, load_providers  # noqa: E402
from model_drivers.libraries.chat_video_in_content_parts import (  # noqa: E402
    to_content_parts as video_to_content_parts,
)
from model_drivers.libraries.chat_video_in_google_media import (  # noqa: E402
    to_content_parts as video_to_google_media,
)
from model_drivers.message_adapters import (  # noqa: E402
    content_has_image_parts,
    trim_image_parts_from_message,
)
from model_drivers.view_paths import (  # noqa: E402
    ViewPathError,
    inspect_video_for_view,
    resolve_view_image_path,
    resolve_view_video_path,
    video_byte_limit_for_model,
)


def _src_catalog_patches():
    catalog = load_catalog(SRC_MODELS)
    providers = load_providers(SRC_MODELS)
    return (
        patch("model_drivers.registry.load_catalog", return_value=catalog),
        patch("model_drivers.registry.load_providers", return_value=providers),
    )


class TestViewImageDriverDispatch(unittest.TestCase):
    def _image(self):
        image = tempfile.NamedTemporaryFile(suffix=".png")
        image.write(b"\x89PNG\r\n")
        image.flush()
        return image

    def test_view_paths_imports_image_helpers_from_adapter_library(self) -> None:
        """Regression: helpers moved out of message_adapters; view_paths must follow."""
        with self._image() as image:
            resolved = resolve_view_image_path(image.name)
        self.assertEqual(resolved, os.path.realpath(image.name))

    def test_bound_model_invokes_resolved_adapter(self) -> None:
        parts = [
            {"type": "text", "text": "resolved"},
            {
                "type": "image_url",
                "image_url": {"url": "data:image/png;base64,AAAA"},
            },
        ]
        entrypoint = Mock(return_value=parts)
        resolved = SimpleNamespace(
            binding=SimpleNamespace(config={"detail": "high"}),
            adapter=SimpleNamespace(
                adapter_id="chat_image_in_content_parts",
                entrypoint=entrypoint,
            ),
        )

        with self._image() as image:
            payload = {
                "path": image.name,
                "execution_model": "gemini-2.5-pro",
                "bytes": 8,
            }
            with (
                patch(
                    "model_drivers.registry.resolve_model_driver",
                    return_value=resolved,
                ) as resolve,
                patch("harness.agent_harness.tlog") as log,
            ):
                message = _build_view_image_message(payload, "google")

        self.assertIsNotNone(message)
        assert message is not None
        self.assertEqual(message.content, parts)
        resolve.assert_called_once_with(
            "gemini-2.5-pro",
            "input",
            "image",
        )
        entrypoint.assert_called_once_with(
            path=payload["path"],
            caption=f"Agent requested view of image at {payload['path']}",
            config={"detail": "high"},
        )
        self.assertTrue(
            any("adapter=chat_image_in_content_parts" in str(call) for call in log.call_args_list)
        )

    def test_unbound_model_returns_no_driver(self) -> None:
        with self._image() as image:
            payload = {
                "path": image.name,
                "execution_model": "claude-sonnet-4-6",
            }
            with (
                patch(
                    "model_drivers.registry.resolve_model_driver",
                    return_value=None,
                ),
                patch("harness.agent_harness.tlog") as log,
            ):
                message = _build_view_image_message(payload, "anthropic")

        self.assertIsNone(message)
        self.assertTrue(
            any("no_driver" in str(call) for call in log.call_args_list)
        )

    def test_real_bound_model_returns_canonical_content_parts(self) -> None:
        with self._image() as image, _src_catalog_patches()[0], _src_catalog_patches()[1]:
            message = _build_view_image_message(
                {
                    "path": image.name,
                    "execution_model": "gemini-2.5-pro",
                },
                "google",
            )

        self.assertIsNotNone(message)
        assert message is not None
        self.assertTrue(
            message.content[1]["image_url"]["url"].startswith(
                "data:image/png;base64,"
            )
        )

    def test_promoted_active_openrouter_model_is_bound(self) -> None:
        with self._image() as image, _src_catalog_patches()[0], _src_catalog_patches()[1]:
            message = _build_view_image_message(
                {
                    "path": image.name,
                    "execution_model": "openai/gpt-5.6-luna",
                },
                "openai_compat",
            )

        self.assertIsNotNone(message)
        assert message is not None
        self.assertTrue(
            message.content[1]["image_url"]["url"].startswith(
                "data:image/png;base64,"
            )
        )


class TestViewVideoDriverDispatch(unittest.TestCase):
    def _video(self):
        video = tempfile.NamedTemporaryFile(suffix=".mp4")
        video.write(b"\x00\x00\x00\x18ftypmp42")
        video.flush()
        return video

    def test_view_paths_accepts_mp4(self) -> None:
        with self._video() as video:
            resolved = resolve_view_video_path(video.name)
        self.assertEqual(resolved, os.path.realpath(video.name))

    def test_adapter_emits_video_url_data_uri(self) -> None:
        with self._video() as video:
            parts = video_to_content_parts(path=video.name, caption="clip")
        self.assertEqual(parts[0]["text"], "clip")
        self.assertEqual(parts[1]["type"], "video_url")
        self.assertTrue(
            parts[1]["video_url"]["url"].startswith("data:video/")
        )

    def test_bound_glm_flash_returns_video_parts(self) -> None:
        with self._video() as video, _src_catalog_patches()[0], _src_catalog_patches()[1]:
            message = _build_view_image_message(
                {
                    "path": video.name,
                    "execution_model": "z-ai/glm-5.3-flash",
                    "modality": "video",
                },
                "openai_compat",
            )

        self.assertIsNotNone(message)
        assert message is not None
        self.assertEqual(message.content[1]["type"], "video_url")
        self.assertTrue(
            message.content[1]["video_url"]["url"].startswith("data:video/")
        )

    def test_adapter_emits_google_media_parts(self) -> None:
        with self._video() as video:
            parts = video_to_google_media(path=video.name, caption="clip")
        self.assertEqual(parts[0]["text"], "clip")
        self.assertEqual(parts[1]["type"], "media")
        self.assertEqual(parts[1]["mime_type"], "video/mp4")
        self.assertEqual(parts[1]["data"], b"\x00\x00\x00\x18ftypmp42")

    def test_bound_gemini_37_google_returns_media_parts(self) -> None:
        with self._video() as video, _src_catalog_patches()[0], _src_catalog_patches()[1]:
            message = _build_view_image_message(
                {
                    "path": video.name,
                    "execution_model": "gemini-3.7-flash",
                    "modality": "video",
                },
                "google",
            )

        self.assertIsNotNone(message)
        assert message is not None
        self.assertEqual(message.content[1]["type"], "media")
        self.assertEqual(message.content[1]["mime_type"], "video/mp4")

    def test_bound_gemini_37_openrouter_returns_video_url(self) -> None:
        with self._video() as video, _src_catalog_patches()[0], _src_catalog_patches()[1]:
            message = _build_view_image_message(
                {
                    "path": video.name,
                    "execution_model": "google/gemini-3.7-flash",
                    "modality": "video",
                },
                "openai_compat",
            )

        self.assertIsNotNone(message)
        assert message is not None
        self.assertEqual(message.content[1]["type"], "video_url")
        self.assertTrue(
            message.content[1]["video_url"]["url"].startswith("data:video/")
        )

    def test_byte_limit_follows_bound_adapter(self) -> None:
        with _src_catalog_patches()[0], _src_catalog_patches()[1]:
            self.assertEqual(
                video_byte_limit_for_model("gemini-3.7-flash"),
                20 * 1024 * 1024,
            )
            self.assertEqual(
                video_byte_limit_for_model("z-ai/glm-5.3-flash"),
                200 * 1024 * 1024,
            )
            self.assertEqual(
                video_byte_limit_for_model("google/gemini-3.7-flash"),
                200 * 1024 * 1024,
            )
            self.assertEqual(video_byte_limit_for_model(None), 200 * 1024 * 1024)

    def test_inspect_refuses_over_native_google_limit(self) -> None:
        with self._video() as video:
            os.truncate(video.name, 21 * 1024 * 1024)
            with _src_catalog_patches()[0], _src_catalog_patches()[1]:
                with self.assertRaises(ViewPathError) as raised:
                    inspect_video_for_view(
                        video.name,
                        "",
                        execution_model="gemini-3.7-flash",
                    )
                self.assertEqual(raised.exception.code, "too_large")
                inspect_video_for_view(
                    video.name,
                    "",
                    execution_model="z-ai/glm-5.3-flash",
                )

    def test_trim_replaces_video_url_and_google_media(self) -> None:
        video_url = [
            {"type": "text", "text": "clip"},
            {"type": "video_url", "video_url": {"url": "data:video/mp4;base64,AAAA"}},
        ]
        google_media = [
            {"type": "text", "text": "clip"},
            {"type": "media", "mime_type": "video/mp4", "data": b"xx"},
        ]
        self.assertTrue(content_has_image_parts(video_url))
        self.assertTrue(content_has_image_parts(google_media))
        trimmed_url = trim_image_parts_from_message(video_url, "/tmp/clip.mp4")
        trimmed_media = trim_image_parts_from_message(google_media, "/tmp/clip.mp4")
        self.assertEqual(trimmed_url, [{"type": "text", "text": "clip"}])
        self.assertEqual(trimmed_media, [{"type": "text", "text": "clip"}])
        placeholder = trim_image_parts_from_message([], "/tmp/clip.mp4")
        self.assertIn("Viewed media", placeholder[0]["text"])


class TestViewModelOnACall(unittest.TestCase):
    """On a Live Call turn the picture is built for the call model
    (state_live_voice_call.md §1.7)."""

    def _patches(self, in_turn, call_model="call-model"):
        import harness.agent_harness as ah
        return (
            patch.object(ah, "_LIVE_CALL_RUNTIME", SimpleNamespace(in_turn=lambda: in_turn)),
            patch.object(ah, "_LIVE_CALL_GATE", SimpleNamespace(call_model=call_model)),
            patch.dict(ah._HARNESS_VIEW_CTX, {"execution_model": "cycle-model",
                                              "steps_remaining": 50, "agent_name": "coa"}),
        )

    def test_call_turn_uses_the_call_model(self):
        import harness.agent_harness as ah
        a, b, c = self._patches(True)
        with a, b, c:
            self.assertEqual(ah._view_model(), "call-model")

    def test_outside_a_call_turn_uses_the_cycle_model(self):
        import harness.agent_harness as ah
        a, b, c = self._patches(False)
        with a, b, c:
            self.assertEqual(ah._view_model(), "cycle-model")
        with patch.object(ah, "_LIVE_CALL_RUNTIME", None), c:
            self.assertEqual(ah._view_model(), "cycle-model")

    def test_the_tool_asks_for_the_call_models_driver(self):
        import json
        import harness.agent_harness as ah
        a, b, c = self._patches(True)
        asked = []

        def fake_resolve(model, direction, modality):
            asked.append(model)
            return object()

        with a, b, c, \
                patch("model_drivers.registry.resolve_model_driver", side_effect=fake_resolve), \
                patch("model_drivers.view_paths.inspect_image_for_view",
                      return_value={"success": True, "path": "/tmp/x.png", "modality": "image"}):
            out = json.loads(ah.agictl_view_image.invoke({"path": "/tmp/x.png"}))
        self.assertEqual(asked, ["call-model"])
        self.assertEqual(out["execution_model"], "call-model")
        self.assertTrue(out["inject"])

    def test_a_call_model_without_pictures_says_so(self):
        import json
        import harness.agent_harness as ah
        a, b, c = self._patches(True)
        with a, b, c, patch("model_drivers.registry.resolve_model_driver", return_value=None):
            out = json.loads(ah.agictl_view_image.invoke({"path": "/tmp/x.png"}))
        self.assertFalse(out["success"])
        self.assertEqual(out["code"], "no_driver")
        self.assertIn("Live Call model 'call-model'", out["error"])
        self.assertIn("after the call", out["error"])


if __name__ == "__main__":
    unittest.main()
