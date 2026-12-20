"""The PROJECT SKILL part of the prompt (harness/project_skill_block.py).

An agent is given a project's project skill when its cycle is on that project:
a task of its own there is in progress or due now, or triage matched the
message to the project. At most two are pasted, after the live part of the
prompt, in every skill mode (state_project_skills.md §1.1, §3.1).
"""

from __future__ import annotations

import json
import os
import sys
import unittest

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)

from harness import project_skill_block as block  # noqa: E402

try:
    from harness import model_traits, prompt_cache
    HAVE_LANGCHAIN = True
except ImportError:  # the agictl interpreter has no LangChain
    HAVE_LANGCHAIN = False


def project(pid, name, task=None, status="due", rank=0, documents=True):
    """A registry row as `agictl task triage-registry` prints it."""
    return {"id": pid, "name": name, "description": "",
            "task_now": {"id": task, "status": status, "rank": rank} if task else None,
            "documents": documents}


def registry(*projects):
    return {"projects": list(projects), "tasks": []}


class Reader:
    """Stands in for `agictl project skill <id> --harness`."""

    def __init__(self, **answers):
        self.answers = {int(k.lstrip("p")): v for k, v in answers.items()}
        self.asked = []

    def __call__(self, project_id):
        self.asked.append(project_id)
        answer = self.answers.get(project_id)
        if answer is None:
            return json.dumps({"success": False, "missing": True,
                               "error": f"Project has no project skill yet (#{project_id})"})
        if isinstance(answer, str):
            answer = {"success": True, "project_id": project_id, "lead": "coa",
                      "file": f"/w/p{project_id}/docs/production/state/_project_skill.md",
                      "text": answer, "cut": False, "chars": len(answer)}
        return json.dumps(answer)


class TestWhichProjects(unittest.TestCase):
    def test_a_task_in_progress_or_due_puts_the_cycle_on_its_project(self):
        chosen = block.choose(registry(project(3, "Atlas", task=12, status="in_progress"),
                                       project(4, "Beta", task=15, status="due", rank=1),
                                       project(5, "Quiet")))
        self.assertEqual(chosen, [
            {"id": 3, "name": "Atlas", "reason": "task #12 is in progress"},
            {"id": 4, "name": "Beta", "reason": "task #15 is due"},
        ])

    def test_the_most_pressing_project_comes_first_whatever_the_list_order(self):
        chosen = block.choose(registry(project(3, "Atlas", task=12, rank=1), project(4, "Beta", task=15, rank=0)))
        self.assertEqual([c["id"] for c in chosen], [4, 3])

    def test_triages_match_comes_after_the_task_driven_projects(self):
        chosen = block.choose(registry(project(3, "Atlas", task=12), project(5, "Quiet")), triage_project_id=5)
        self.assertEqual(chosen[1], {"id": 5, "name": "Quiet",
                                     "reason": "triage matched this message to the project"})

    def test_triages_match_is_not_named_twice(self):
        chosen = block.choose(registry(project(3, "Atlas", task=12)), triage_project_id=3)
        self.assertEqual(len(chosen), 1)
        self.assertEqual(chosen[0]["reason"], "task #12 is due")

    def test_triages_id_is_used_as_it_is_returned(self):
        reg = registry(project(5, "Quiet"))
        for value in (5, "5", " 5 ", "#5"):
            self.assertEqual([c["id"] for c in block.choose(reg, value)], [5], value)
        for value in (None, "", "null", "five", 0, -5, 99, [5], {"id": 5}):
            self.assertEqual(block.choose(reg, value), [], value)

    def test_a_project_the_agent_does_not_see_is_never_chosen(self):
        self.assertEqual(block.choose(registry(project(3, "Atlas")), triage_project_id=7), [])

    def test_the_general_project_is_never_chosen(self):
        reg = registry(project(9, "General", task=40, documents=False))
        self.assertEqual(block.choose(reg), [])
        self.assertEqual(block.choose(reg, triage_project_id=9), [])

    def test_other_work_chooses_nothing(self):
        self.assertEqual(block.choose(registry(project(3, "Atlas"), project(4, "Beta"))), [])
        self.assertEqual(block.choose({"projects": [], "tasks": []}), [])
        self.assertEqual(block.choose(None), [])

    def test_a_registry_from_before_this_field_chooses_nothing_and_does_not_fail(self):
        old = {"projects": [{"id": 3, "name": "Atlas", "description": ""}], "tasks": []}
        self.assertEqual(block.choose(old), [])
        self.assertEqual([c["id"] for c in block.choose(old, 3)], [3])


class TestTheBlock(unittest.TestCase):
    def test_given_on_a_cycle_with_a_due_task_on_the_project(self):
        read = Reader(p3="# Project skill: Atlas\n\nRun the tests first.\n")
        text, log = block.build(registry(project(3, "Atlas", task=12)), None, read)
        self.assertEqual(text, (
            "\n\n## ── PROJECT SKILL: Atlas (#3) ──\n"
            "Why: task #12 is due\n"
            "File: /w/p3/docs/production/state/_project_skill.md (the lead's copy; the lead is coa)\n\n"
            "# Project skill: Atlas\n\nRun the tests first.\n"))
        self.assertEqual(log, ['given "Atlas" (#3), task #12 is due, 45 chars'])
        self.assertEqual(read.asked, [3])

    def test_given_on_a_triage_match(self):
        text, log = block.build(registry(project(3, "Atlas")), "3", Reader(p3="How Atlas is worked.\n"))
        self.assertIn("## ── PROJECT SKILL: Atlas (#3) ──\nWhy: triage matched this message to the project\n", text)
        self.assertEqual(log, ['given "Atlas" (#3), triage matched this message to the project, 21 chars'])

    def test_absent_on_other_work_and_nothing_is_asked(self):
        read = Reader(p3="never read")
        text, log = block.build(registry(project(3, "Atlas"), project(9, "General", task=4, documents=False)),
                                None, read)
        self.assertEqual(text, "")
        self.assertEqual(log, ["none: no task in progress or due on a project, and no triage match"])
        self.assertEqual(read.asked, [])

    def test_at_most_two_are_pasted_and_the_rest_are_named_with_the_command(self):
        reg = registry(project(1, "One", task=11, rank=0), project(2, "Two", task=12, rank=1),
                       project(3, "Three", task=13, rank=2), project(4, "Four"))
        read = Reader(p1="one\n", p2="two\n", p3="three\n", p4="four\n")
        text, log = block.build(reg, 4, read)
        self.assertEqual(text.count("## ── PROJECT SKILL: "), 2)
        self.assertIn("## ── PROJECT SKILL: One (#1) ──", text)
        self.assertIn("## ── PROJECT SKILL: Two (#2) ──", text)
        self.assertNotIn("three\n", text)
        self.assertTrue(text.endswith(
            "\n\n## ── PROJECT SKILLS NOT PASTED ──\n"
            "At most 2 project skills are pasted in a cycle. Before you work on one of these projects, "
            "read its project skill with the tool `agictl_project`:\n"
            "- Three (#3), task #13 is due: `project skill 3`\n"
            "- Four (#4), triage matched this message to the project: `project skill 4`\n"))
        self.assertEqual(read.asked, [1, 2], "a project that is only named is not read")
        self.assertEqual(log[2:], ['named only "Three" (#3), task #13 is due (limit of 2)',
                                   'named only "Four" (#4), triage matched this message to the project (limit of 2)'])

    def test_a_project_without_a_file_takes_no_place_and_the_log_says_why(self):
        reg = registry(project(1, "One", task=11, rank=0), project(2, "Two", task=12, rank=1),
                       project(3, "Three", task=13, rank=2))
        text, log = block.build(reg, None, Reader(p2="two\n", p3="three\n"))
        self.assertNotIn("One", text)
        self.assertEqual(text.count("## ── PROJECT SKILL: "), 2)
        self.assertEqual(log[0], 'not given "One" (#1), task #11 is due: Project has no project skill yet (#1)')

    def test_a_refusal_gives_nothing_and_is_logged(self):
        read = Reader(p3={"success": False, "error": "Agent 'otto' is not a member of project 'Atlas'."})
        text, log = block.build(registry(project(3, "Atlas")), 3, read)
        self.assertEqual(text, "")
        self.assertEqual(log, ['not given "Atlas" (#3), triage matched this message to the project: '
                               "Agent 'otto' is not a member of project 'Atlas'."])

    def test_an_answer_that_is_not_json_or_an_empty_file_gives_nothing(self):
        for raw, why in (("", "no answer from agictl"), ("Usage: agictl …", "no answer from agictl"),
                         (json.dumps({"success": True, "text": "  \n"}), "the file is empty")):
            text, log = block.build(registry(project(3, "Atlas", task=12)), None, lambda _id, raw=raw: raw)
            self.assertEqual(text, "", raw)
            self.assertTrue(log[0].endswith(why), log)

    def test_a_cut_file_is_logged_as_cut(self):
        read = Reader(p3={"success": True, "lead": "coa", "file": "/f", "text": "a" * 8000 + "\n[Cut …]\n",
                          "cut": True})
        _, log = block.build(registry(project(3, "Atlas", task=12)), None, read)
        self.assertTrue(log[0].endswith("chars, cut"), log)

    def test_the_registry_could_not_be_read(self):
        self.assertEqual(block.build(None, 3, Reader(p3="x")), ("", ["registry not read; none given"]))

    def test_reads_are_bounded_in_one_cycle(self):
        reg = registry(*(project(n, f"P{n}", task=n + 10, rank=n) for n in range(1, 9)))
        read = Reader()   # no project has a file
        text, log = block.build(reg, None, read)
        self.assertEqual(len(read.asked), block.MAX_READS)
        self.assertEqual(text.count("`project skill "), block.MAX_NAMED - 1)

    def test_the_limits(self):
        self.assertEqual((block.MAX_PASTED, block.MAX_NAMED), (2, 5))


class TestTheFixedBlockStaysTheSame(unittest.TestCase):
    PROMPT = ("Rules that never change.\n\n---\n\n"
              "## ── LIVE SITUATION — per-cycle data below ──\nThree tasks are due.")

    def tail(self):
        text, _ = block.build(registry(project(3, "Atlas", task=12)), None, Reader(p3="How Atlas is worked.\n"))
        return text

    def test_the_block_is_added_after_the_live_part(self):
        with_block = self.PROMPT + self.tail()
        boundary = with_block.index("## ── LIVE SITUATION")
        self.assertEqual(with_block[:boundary], self.PROMPT[:self.PROMPT.index("## ── LIVE SITUATION")])
        self.assertGreater(with_block.index("## ── PROJECT SKILL:"), boundary)

    @unittest.skipUnless(HAVE_LANGCHAIN, "LangChain is in the harness interpreter only")
    def test_the_cached_block_is_byte_identical_with_and_without(self):
        traits = model_traits.resolve_traits("anthropic", "anthropic", "claude-opus-5-5")
        without = prompt_cache.system_prompt(traits, self.PROMPT)
        with_block = prompt_cache.system_prompt(traits, self.PROMPT + self.tail())
        self.assertEqual(without.content[0], with_block.content[0])
        self.assertNotEqual(without.content[1], with_block.content[1])
        self.assertIn("PROJECT SKILL: Atlas", with_block.content[1]["text"])


class TestWiring(unittest.TestCase):
    """Source checks: the call needs a model and a cycle to run for real."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(CORE_INFRA, "harness", "agent_harness.py"), encoding="utf-8") as handle:
            cls.source = handle.read()

    def test_the_block_is_built_after_the_static_skills_went_in(self):
        static = self.source.index("STATIC SKILLS: Inserted at LIVE SITUATION boundary")
        call = self.source.index("project_skill_block.build(load_registry(args.agent), triage_result.project_id)")
        self.assertLess(static, call)
        self.assertIn("enhanced_prompt += _ps_text", self.source[call:call + 200])

    def test_it_is_in_the_prompt_that_is_saved_and_sent(self):
        call = self.source.index("project_skill_block.build(")
        self.assertLess(call, self.source.index('last_prompt_path = os.path.join(agent_paths.state_dir(args.agent), "last_prompt.txt")'))

    def test_it_does_not_depend_on_the_skill_mode(self):
        call = self.source.index("project_skill_block.build(")
        start = self.source.rindex("\n    # ── Project skills", 0, call)
        passage = self.source[start:self.source.index("# ── Live Call status", call)]
        self.assertNotIn("skill_mode", passage)
        self.assertTrue(passage.lstrip("\n").startswith("    # ── Project skills"), "not nested under a mode test")

    def test_every_cycle_logs_what_was_given(self):
        call = self.source.index("project_skill_block.build(")
        passage = self.source[call:self.source.index("# ── Live Call status", call)]
        self.assertIn('tlog(f"PROJECT SKILL: {_ps_line}")', passage)
        self.assertIn('tlog(f"PROJECT SKILL: skipped — {e}")', passage)

    def test_the_tool_does_not_cut_a_project_skill_at_the_default_limit(self):
        self.assertIn('PROJECT_SKILL_TOOL_LIMIT if command.strip().startswith("project skill ")', self.source)
        limit = int(self.source.split("PROJECT_SKILL_TOOL_LIMIT = ")[1].split("\n")[0].replace("_", ""))
        self.assertGreater(limit, 8000 + 200)

    def test_the_reader_asks_agictl_for_the_harness_form(self):
        with open(os.path.join(CORE_INFRA, "harness", "project_skill_block.py"), encoding="utf-8") as handle:
            self.assertIn('agictl_call.run(["project", "skill", str(project_id), "--harness"]', handle.read())


if __name__ == "__main__":
    unittest.main()
