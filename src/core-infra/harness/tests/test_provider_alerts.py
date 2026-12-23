"""Tests for Provider 403 / quota classification and PU alert text."""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from provider_alerts import (  # noqa: E402
    KIND_FORBIDDEN,
    KIND_NONE,
    KIND_OVERLOAD,
    KIND_QUOTA,
    KIND_RATE_LIMIT,
    classify_text,
    format_pu_message,
)

WSL_403 = """
[2026-08-28 23:51:10] TRIAGE MODEL: grok-4.5
TRIAGE: LLM call failed — Error code: 403 - {'code': 'permission-denied', 'error': 'Your team 00000000-0000-4000-8000-000000000000 has either used all available credits or reached its monthly spending limit. To continue making API requests, please purchase more credits or raise your spending limit.'}. Defaulting to pass-through.
[2026-08-28 23:51:10] EXECUTION MODEL: grok-4.5 (assigned=grok-4.5, mode=none)
[2026-08-28 23:51:11] LLM ROUTE (execution/grok-4.5): catalog_provider=xai client=ChatOpenAI endpoint=https://api.x.ai/v1
[2026-08-28 23:51:11] FATAL EXCEPTION: Error code: 403 - {'code': 'permission-denied', 'error': 'Your team 00000000-0000-4000-8000-000000000000 has either used all available credits or reached its monthly spending limit. To continue making API requests, please purchase more credits or raise your spending limit.'}
The cycle crashed or hit recursion limit (1 steps).
"""


# A cycle that went well. A web page refused a read, and the agent wrote about
# money: none of it is a Provider's answer to a model call (PA-05).
SITE_403 = """
[2026-12-22 23:50:58] EXECUTION MODEL: example/model-1 (assigned=example/model-1, mode=none)
[2026-12-22 23:50:58] LLM ROUTE (execution/example/model-1): catalog_provider=openrouter client=ChatOpenAI endpoint=https://openrouter.example/v1
[2026-12-22 23:51:02]   STRATEGY: Look up the rate. Mind the rate limit of the site and the credit balance.
[2026-12-22 23:51:09] [STEP 9/500] AGENT → tool call: agictl_search
[2026-12-22 23:51:09] [STEP 10/500] TOOL  ← {"success": false, "error": "The site answered HTTP 403 (Forbidden) for https://rates.example/history"}
[2026-12-22 23:51:10] [STEP 11/500] AGENT → The page answered HTTP 403, Too Many Requests perhaps. The credit balance is 1,682.
[2026-12-22 23:51:20] [STEP 12/500] TOOL  ← {"status_code": 403, "body": "UNAVAILABLE"}
[2026-12-22 23:51:28]
--- CYCLE COMPLETE (13 steps) ---
Done. Notes:
  - Rate limit on the site: one read a minute
  - Error code: 403 was the site's answer, the spending limit is not touched
"""

FATAL_403 = """
[2026-12-22 23:52:00] FATAL EXCEPTION: Error code: 403 - {'error': 'Request not allowed'}
The cycle crashed or hit recursion limit (14 steps).
"""


def _crash(error: str) -> str:
    """The harness's line for a cycle that ended on a failed model call."""
    return (
        f"[2026-12-22 10:00:00] FATAL EXCEPTION: {error}\n"
        "The cycle crashed or hit recursion limit (1 steps).\n"
    )


class ClassifyProviderResult(unittest.TestCase):
    def test_xai_403_credits(self):
        info = classify_text(WSL_403)
        self.assertEqual(info["kind"], KIND_FORBIDDEN)
        self.assertTrue(info["fatal"])
        self.assertEqual(info["model"], "grok-4.5")
        self.assertEqual(info["provider"], "xai")
        self.assertIn("used all available credits", info["detail"])
        self.assertIn("monthly spending limit", info["detail"])

    def test_bare_403_in_prompt_is_ignored(self):
        info = classify_text("Wake reason: user asked about HTTP status 403 in a doc.\n")
        self.assertEqual(info["kind"], KIND_NONE)

    def test_a_web_pages_403_is_not_a_provider_denial(self):
        info = classify_text(SITE_403)
        self.assertEqual(info["kind"], KIND_NONE)
        self.assertFalse(info["fatal"])
        self.assertEqual(format_pu_message("coa", info), "")

    def test_the_agents_words_do_not_set_the_crash_flag(self):
        log = "[2026-12-22 23:51:10] [STEP 3/500] AGENT → The script printed FATAL EXCEPTION: HTTP 403\n"
        info = classify_text(log)
        self.assertEqual(info["kind"], KIND_NONE)
        self.assertFalse(info["fatal"])

    def test_a_real_denial_in_the_same_log_is_still_found(self):
        info = classify_text(SITE_403 + FATAL_403)
        self.assertEqual(info["kind"], KIND_FORBIDDEN)
        self.assertTrue(info["fatal"])
        self.assertEqual(info["detail"], "Request not allowed")

    def test_triage_failure_alone_is_found(self):
        log = "TRIAGE: LLM call failed — Error code: 403 - {'error': 'Your credit balance is too low'}. Defaulting to pass-through.\n"
        info = classify_text(log)
        self.assertEqual(info["kind"], KIND_FORBIDDEN)
        self.assertFalse(info["fatal"])

    def test_error_text_on_the_lines_after_the_crash_line(self):
        log = (
            "[2026-12-22 10:00:00] FATAL EXCEPTION: the model call failed\n"
            "Error code: 403 - {'error': 'used all available credits'}\n"
            "The cycle crashed or hit recursion limit (4 steps).\n"
            "[2026-12-22 10:00:01] [STEP 4/500] TOOL  ← {\"status_code\": 429}\n"
        )
        info = classify_text(log)
        self.assertEqual(info["kind"], KIND_FORBIDDEN)
        self.assertIn("used all available credits", info["detail"])

    def test_daily_quota(self):
        info = classify_text(_crash("TerminalQuotaError: free_tier_requests exhausted daily quota"))
        self.assertEqual(info["kind"], KIND_QUOTA)

    def test_rate_limit_429(self):
        info = classify_text(_crash("Error code: 429 - Too Many Requests"))
        self.assertEqual(info["kind"], KIND_RATE_LIMIT)

    def test_overload_503(self):
        info = classify_text(
            "[2026-12-22 10:00:00] TRANSIENT API ERROR (attempt 1/3): InternalServerError: "
            "Error code: 503 — model is overloaded / UNAVAILABLE. Resuming from checkpoint in 2s.\n"
        )
        self.assertEqual(info["kind"], KIND_OVERLOAD)

    def test_a_bare_error_line_outside_the_harness_lines_is_ignored(self):
        self.assertEqual(classify_text("Error code: 429 - Too Many Requests\n")["kind"], KIND_NONE)

    def test_pu_message_includes_details(self):
        msg = format_pu_message("coa", classify_text(WSL_403))
        self.assertIn("403", msg)
        self.assertIn("Agent: coa", msg)
        self.assertIn("Model: grok-4.5", msg)
        self.assertIn("Provider: xai", msg)
        self.assertIn("used all available credits", msg)
        self.assertIn("1 hour", msg)

    def test_pu_message_without_a_wait_does_not_promise_one(self):
        info = classify_text(WSL_403)
        msg = format_pu_message("coa", info, hold=False)
        self.assertIn("Provider request denied", msg)
        self.assertIn("used all available credits", msg)
        self.assertNotIn("1 hour", msg)
        self.assertNotIn("back off", msg)

    def test_rate_limit_has_no_pu_message(self):
        self.assertEqual(
            format_pu_message("coa", classify_text(_crash("Error code: 429 - Too Many Requests"))),
            "",
        )


class LifelineWiring(unittest.TestCase):
    """Lifeline tells the notice whether it set a wait, and has one check only."""

    @classmethod
    def setUpClass(cls):
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        with open(os.path.join(root, "lifeline.sh"), encoding="utf-8") as fh:
            cls.source = fh.read()

    def test_the_notice_is_told_whether_a_wait_was_set(self):
        self.assertIn(
            'provider_alerts.py" message "${RESULT_FILE}" "${AGENT_NAME}" "${ALERT_HOLD}"',
            self.source,
        )
        self.assertIn('ALERT_HOLD="no-hold"', self.source)
        self.assertIn('ALERT_HOLD="hold"', self.source)

    def test_the_whole_log_is_not_searched_for_error_words(self):
        for line in self.source.splitlines():
            if "grep" in line and '"${RESULT_FILE}"' in line:
                self.assertNotRegex(line, r"429|503|rate.limit|UNAVAILABLE|quota")


if __name__ == "__main__":
    unittest.main()
