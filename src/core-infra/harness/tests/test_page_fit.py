"""A page reply longer than the tool output limit keeps the fields that say how to
read on (state_web_access.md §1.6).

Run:  python -m unittest harness.tests.test_page_fit   (from core-infra)
"""

from __future__ import annotations

import json
import os
import sys
import unittest

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)

from agictl import browser_script  # noqa: E402
from harness import page_fit  # noqa: E402

# What a new subagent gets (agictl agent add) and what Lifeline passes when none is set.
LIMITS = (5000, 6000)
PAGE = "".join(f"Line {n} of the page, with some words in it.\n" for n in range(1, 2000))


def reply_of(text, offset=0, max_chars=None, **more):
    """The reply the three commands print: page_slice with the command's own fields around it."""
    result = {"success": True, "url": "https://example.com/doc", "title": "A page", "source": "fetch"}
    result.update(browser_script.page_slice(
        text, offset, browser_script.DEFAULT_MAX_CHARS if max_chars is None else max_chars))
    result.update(more)
    return json.dumps(result) + "\n"


class TestADefaultRead(unittest.TestCase):
    def test_the_default_read_does_not_fit_the_default_limits(self):
        # The fault: 8,000 characters of text in a reply cut at 5,000 or 6,000.
        for limit in LIMITS:
            self.assertGreater(len(reply_of(PAGE)), limit)

    def test_the_reply_arrives_whole_with_the_fields_to_read_on(self):
        for limit in LIMITS:
            fitted = page_fit.fit(reply_of(PAGE), limit)
            self.assertIsNotNone(fitted)
            self.assertLessEqual(len(fitted), limit)
            reply = json.loads(fitted)
            self.assertTrue(reply["truncated"])
            self.assertEqual(reply["next_offset"], len(reply["content"]))
            self.assertEqual(reply["content"], PAGE[:reply["next_offset"]])
            self.assertEqual(reply["content_chars"], len(PAGE))
            self.assertEqual(reply["title"], "A page")
            # Nearly all of the limit is used for text.
            self.assertGreater(len(fitted), limit - 10)

    def test_reading_on_from_next_offset_gives_the_whole_page_once(self):
        limit, offset, parts = 5000, 0, []
        for _ in range(100):
            printed = reply_of(PAGE, offset)
            reply = json.loads(page_fit.fit(printed, limit) or printed)
            parts.append(reply["content"])
            if not reply.get("truncated"):
                break
            self.assertGreater(reply["next_offset"], offset)
            offset = reply["next_offset"]
        self.assertEqual("".join(parts), PAGE)

    def test_a_read_from_the_middle_counts_from_its_own_offset(self):
        fitted = json.loads(page_fit.fit(reply_of(PAGE, offset=12_000), 5000))
        self.assertEqual(fitted["offset"], 12_000)
        self.assertEqual(fitted["next_offset"], 12_000 + len(fitted["content"]))
        self.assertEqual(fitted["content"], PAGE[12_000:fitted["next_offset"]])

    def test_text_that_is_written_longer_than_it_is_still_fits(self):
        # json.dumps writes a non-Latin letter as six characters.
        page = "Страница документации. " * 2000
        fitted = page_fit.fit(reply_of(page), 5000)
        self.assertLessEqual(len(fitted), 5000)
        reply = json.loads(fitted)
        self.assertEqual(reply["content"], page[:reply["next_offset"]])
        self.assertLess(reply["next_offset"], 1500)

    def test_the_last_part_of_a_page_is_marked_when_it_is_shortened(self):
        # The command said "this is all"; after shortening it no longer is.
        printed = reply_of(PAGE, offset=len(PAGE) - 7000)
        self.assertNotIn("next_offset", json.loads(printed))
        reply = json.loads(page_fit.fit(printed, 5000))
        self.assertTrue(reply["truncated"])
        self.assertEqual(reply["next_offset"], reply["offset"] + len(reply["content"]))


class TestTheOtherFields(unittest.TestCase):
    def test_a_screenshot_path_and_picture_paths_arrive(self):
        printed = reply_of(PAGE, screenshot="/home/agi-jo/workspace/screenshots/goto_1.png",
                           images=["/home/agi-jo/workspace/screenshots/knowledge/handbook_p12.png"])
        reply = json.loads(page_fit.fit(printed, 5000))
        self.assertEqual(reply["screenshot"], "/home/agi-jo/workspace/screenshots/goto_1.png")
        self.assertEqual(reply["images"], ["/home/agi-jo/workspace/screenshots/knowledge/handbook_p12.png"])

    def test_a_short_list_of_links_arrives_whole(self):
        links = [{"text": f"Chapter {n}", "url": f"https://example.com/doc/{n}"} for n in range(10)]
        reply = json.loads(page_fit.fit(reply_of(PAGE, links=links), 5000))
        self.assertEqual(reply["links"], links)
        self.assertNotIn("links_total", reply)
        self.assertTrue(reply["truncated"])

    def test_a_list_of_links_longer_than_the_limit_gives_way_and_says_so(self):
        links = [{"text": f"A chapter with a long title, number {n}", "url": f"https://example.com/documentation/chapter/{n}"}
                 for n in range(100)]
        fitted = page_fit.fit(reply_of(PAGE, links=links), 5000)
        self.assertLessEqual(len(fitted), 5000)
        reply = json.loads(fitted)
        self.assertEqual(reply["links_total"], 100)
        self.assertEqual(reply["links"], links[:len(reply["links"])])
        self.assertGreater(len(reply["links"]), 10)
        self.assertGreaterEqual(len(reply["content"]), page_fit.MIN_CONTENT_CHARS)
        self.assertEqual(reply["next_offset"], len(reply["content"]))


class TestLeftAlone(unittest.TestCase):
    def test_a_reply_that_fits_is_not_touched(self):
        self.assertIsNone(page_fit.fit(reply_of("A short page."), 5000))
        self.assertIsNone(page_fit.fit(reply_of(PAGE, max_chars=3000), 5000))

    def test_no_limit_means_no_change(self):
        self.assertIsNone(page_fit.fit(reply_of(PAGE), 0))

    def test_what_is_not_a_page_reply_is_left_to_the_plain_cut(self):
        long_list = json.dumps({"success": True, "tasks": [{"id": n, "title": "x" * 80} for n in range(200)]})
        self.assertIsNone(page_fit.fit(long_list, 5000))
        self.assertIsNone(page_fit.fit("plain text " * 2000, 5000))
        self.assertIsNone(page_fit.fit(json.dumps(["a"] * 5000), 5000))
        # `content` of another kind (a list of matches) is not page text.
        self.assertIsNone(page_fit.fit(json.dumps({"content": ["x" * 9000], "offset": 0}), 5000))

    def test_a_limit_too_small_for_the_other_fields_is_left_to_the_plain_cut(self):
        self.assertIsNone(page_fit.fit(reply_of(PAGE), 60))


class TestWiring(unittest.TestCase):
    """Source check: the harness fits a reply before it cuts one."""

    def test_the_tool_runner_fits_before_it_cuts(self):
        with open(os.path.join(CORE_INFRA, "harness", "agent_harness.py"), encoding="utf-8") as handle:
            source = handle.read()
        runner = source[source.index("def _run_agictl("):source.index("# 1. SYSTEM")]
        self.assertIn("from harness.page_fit import fit", runner)
        self.assertLess(runner.index("fit(output, cap - len(errors))"), runner.index("[OUTPUT TRUNCATED"))

    def test_the_tool_examples_name_next_offset_and_no_fixed_number(self):
        with open(os.path.join(CORE_INFRA, "harness", "agent_harness.py"), encoding="utf-8") as handle:
            source = handle.read()
        self.assertNotIn("--offset 8000", source)
        self.assertIn("--offset <next_offset>", source)


class TestThroughTheToolRunner(unittest.TestCase):
    """The real `_run_agictl`, with a stand-in for the command."""

    @classmethod
    def setUpClass(cls):
        import importlib.util
        if importlib.util.find_spec("langchain_core") is None:
            raise unittest.SkipTest("langchain_core is not installed in this interpreter; "
                                    "the harness interpreter runs this class")
        from harness import agent_harness
        cls.harness = agent_harness

    def run_with(self, stdout, stderr="", limit=5000, call_limit=None):
        from unittest import mock

        class Done:
            pass
        done = Done()
        done.stdout, done.stderr = stdout, stderr
        with mock.patch.object(self.harness.agictl_call, "run", return_value=done), \
                mock.patch.object(self.harness, "TOOL_OUTPUT_LIMIT", limit):
            return self.harness._run_agictl('search read "https://example.com/doc"', limit=call_limit)

    def test_a_page_read_arrives_as_json_with_next_offset(self):
        out = self.run_with(reply_of(PAGE))
        self.assertLessEqual(len(out), 5000)
        self.assertNotIn("OUTPUT TRUNCATED", out)
        reply = json.loads(out)
        self.assertEqual(reply["content"], PAGE[:reply["next_offset"]])

    def test_a_warning_on_standard_error_is_kept_and_counted(self):
        out = self.run_with(reply_of(PAGE), stderr="warning: slow page\n")
        self.assertLessEqual(len(out), 5000)
        body, _, errors = out.partition("\nSTDERR:\n")
        self.assertEqual(errors, "warning: slow page\n")
        self.assertIn("next_offset", json.loads(body))

    def test_other_output_is_cut_with_the_marker_as_before(self):
        out = self.run_with("x" * 9000)
        self.assertTrue(out.startswith("x" * 5000 + "\n\n[OUTPUT TRUNCATED: Exceeded 5000 chars."))

    def test_short_output_is_returned_as_it_is(self):
        self.assertEqual(self.run_with('{"success": true}\n', stderr="note\n"),
                         '{"success": true}\n\nSTDERR:\nnote\n')


if __name__ == "__main__":
    unittest.main()
