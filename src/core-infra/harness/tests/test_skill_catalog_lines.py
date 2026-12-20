"""What an agent is shown of the skills, and what is in every prompt.

- Every shipped skill's first line is the line its catalog entry shows: it says when to
  load the skill. An empty line, or the skill's name alone, gives an agent nothing to
  choose by.
- The list of texts "already in the prompt" is one list, read by triage and by the harness,
  and it names exactly the files the harness pastes.
- The command card names tools and skills that exist.

Run:  python -m unittest harness.tests.test_skill_catalog_lines   (from core-infra)
"""

import glob
import os
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)

from harness import skill_loader, triage  # noqa: E402

SKILLS = os.path.join(CORE_INFRA, "skills")


def _read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as handle:
        return handle.read()


def _shipped():
    return sorted(os.path.basename(p) for p in glob.glob(os.path.join(SKILLS, "*.md")))


def _first_line(name):
    return _read(SKILLS, name).split("\n", 1)[0].strip()


def _scopes():
    scopes = {}
    for line in _read(CORE_INFRA, "config", "skills_scope.ini").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            name, _, value = line.partition("=")
            scopes[name.strip()] = value.strip()
    return scopes


class TestCatalogLines(unittest.TestCase):
    def test_every_shipped_skill_says_when_to_load_it(self):
        for name in _shipped():
            line = _first_line(name)
            self.assertTrue(line.startswith("# "), f"{name}: the first line is not a '# ' line ({line[:40]!r})")
            said = re.sub(r"^Skill:\s*", "", line[2:].strip())
            words = re.findall(r"[A-Za-z][A-Za-z'-]*", said)
            stem_words = name[:-3].replace("_", " ").lower()
            self.assertNotEqual(said.lower().strip(" .:"), stem_words, f"{name}: the line is only the skill's name")
            self.assertGreaterEqual(len(words), 6, f"{name}: {said!r} does not say when to load the skill")

    def test_no_folder_page_is_shipped_as_a_skill(self):
        self.assertNotIn("README.md", _shipped())

    def test_no_skill_repeats_the_tool_call_paragraph(self):
        # It is in the command card and in the poise, which are in every prompt.
        for path in glob.glob(os.path.join(SKILLS, "**", "*.md"), recursive=True):
            self.assertNotIn("**Harness tools:**", _read(path), os.path.relpath(path, SKILLS))


class TestAlwaysInPrompt(unittest.TestCase):
    def test_the_list_names_shipped_files(self):
        for name in triage._ALWAYS_IN_PROMPT | triage._ALWAYS_IN_PROMPT_COA:
            self.assertIn(name, _shipped())

    def test_a_subagent_is_not_told_coas_card_is_loaded(self):
        self.assertEqual(triage.already_loaded_skill_names("web-dev"), set(triage._ALWAYS_IN_PROMPT))
        self.assertEqual(triage.already_loaded_skill_names("coa"),
                         set(triage._ALWAYS_IN_PROMPT | triage._ALWAYS_IN_PROMPT_COA))

    def test_the_harness_pastes_exactly_these_files(self):
        """Source check: the files read between the two markers are the listed ones."""
        source = _read(CORE_INFRA, "harness", "agent_harness.py")
        part = source[source.index("# ── Always-Inject skill blocks"):source.index("format_loadable_skills_block(args.agent)")]
        pasted = set(re.findall(r'os\.path\.join\(skills_dir, "([a-z_]+\.md)"\)', part))
        self.assertEqual(pasted, set(triage._ALWAYS_IN_PROMPT | triage._ALWAYS_IN_PROMPT_COA))
        coa_block = part[part.index('"cli_reference_coa.md"') - 200:part.index('"cli_reference_coa.md"')]
        self.assertIn('args.agent == "coa"', coa_block)
        self.assertIn("always_injected = already_loaded_skill_names(args.agent)", source)

    def test_coas_card_and_the_index_are_for_coa_only(self):
        scopes = _scopes()
        for name in ("cli_reference_coa", "cli_reference", "skill_authoring", "agent_management",
                     "self_introduction"):
            self.assertEqual(scopes.get(name), "coa_only", name)
        self.assertNotIn("cli_reference_agent", scopes)       # every agent

    def test_every_scope_line_names_a_shipped_skill(self):
        for name in _scopes():
            self.assertIn(f"{name}.md", _shipped())


class TestFallbackCatalog(unittest.TestCase):
    """Before Lifeline has written the catalog file, the lines come from the agent's own folder."""

    def _lines(self, folder):
        with patch.dict(os.environ, {"AGICTL_AGENT_DIR": os.path.dirname(folder)}):
            return triage._fallback_skills_catalog()

    def test_it_names_each_skill_in_the_folder_with_its_first_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = os.path.join(tmp, "skills")
            os.mkdir(folder)
            for name, text in (("git_operations.md", "# Git in a project: reach the repository\n\nbody"),
                               ("no_heading.md", "plain text\n"),
                               ("README.md", "# A folder page\n"),
                               ("notes.txt", "not a skill")):
                with open(os.path.join(folder, name), "w", encoding="utf-8") as out:
                    out.write(text)
            self.assertEqual(self._lines(folder), [
                '- "git_operations.md" — Git in a project: reach the repository',
                '- "no_heading.md" — no_heading',
            ])

    def test_no_folder_gives_no_lines(self):
        with patch.dict(os.environ, {"AGICTL_AGENT_DIR": ""}):
            self.assertEqual(triage._fallback_skills_catalog(), [])

    def test_over_the_shipped_folder_it_names_every_skill_once(self):
        lines = self._lines(SKILLS)
        self.assertEqual([re.match(r'- "([^"]+)"', line).group(1) for line in lines], _shipped())
        for line in lines:
            self.assertEqual(line.split(" — ", 1)[1], _first_line(re.match(r'- "([^"]+)"', line).group(1))[2:].strip())

    def test_the_catalog_built_from_it_leaves_out_what_is_in_the_prompt(self):
        env = {"AGICTL_AGENT_DIR": CORE_INFRA, "AGICTL_AGENTS_DB": "/nonexistent/agents.db",
               "AGICTL_SETUP_INI": "/nonexistent/setup.ini", "VERSA_DESKTOP_INSTALLED": "0"}
        with patch.dict(os.environ, env), patch.object(triage, "_SKILLS_CATALOG_PATH", "/nonexistent/catalog.md"):
            catalog = triage.loadable_skills_catalog("coa")
        for name in triage._ALWAYS_IN_PROMPT | triage._ALWAYS_IN_PROMPT_COA:
            self.assertNotIn(f'"{name}"', catalog)
        self.assertIn('"cli_reference.md"', catalog)          # loaded on demand, so it is offered
        self.assertIn('"skill_authoring.md"', catalog)
        self.assertIn('"git_operations.md"', catalog)


class TestOrganizationGate(unittest.TestCase):
    def _blocked(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            ini = os.path.join(tmp, "setup.ini")
            if text is not None:
                with open(ini, "w", encoding="utf-8") as out:
                    out.write(text)
            with patch.dict(os.environ, {"AGICTL_SETUP_INI": ini}):
                return "organization.md" in triage._gated_skill_filenames()

    def test_on_offers_the_skill(self):
        self.assertFalse(self._blocked("[features]\norganization_ui = true\n"))
        self.assertFalse(self._blocked("[features]\norganization_ui=on\n"))

    def test_off_or_missing_does_not(self):
        self.assertTrue(self._blocked("[features]\norganization_ui = false\n"))
        self.assertTrue(self._blocked("[features]\nbusiness_admin = true\n"))     # the key is missing
        self.assertTrue(self._blocked("[other]\norganization_ui = true\n"))
        self.assertTrue(self._blocked(None))                                     # no settings file

    def test_the_tool_reads_the_same_switch(self):
        source = _read(CORE_INFRA, "harness", "agent_harness.py")
        self.assertIn('config.get("features", "organization_ui", fallback="false")', source)


class TestTheCommandCard(unittest.TestCase):
    def setUp(self):
        self.card = _read(SKILLS, "cli_reference_agent.md")
        self.coa_card = _read(SKILLS, "cli_reference_coa.md")
        self.index = _read(SKILLS, "cli_reference.md")
        self.harness = _read(CORE_INFRA, "harness", "agent_harness.py")

    def test_the_poise_points_at_a_section_that_exists(self):
        self.assertIn("## Harness tool invocation", self.card)
        for poise in ("coa_poise.md", os.path.join("roles", "agent_poise.md")):
            self.assertIn("**cli_reference_agent.md** (*Harness tool invocation*)", _read(CORE_INFRA, "config", poise))

    def test_every_tool_it_names_is_a_tool(self):
        groups = re.search(r"\| `task`, .*? \| The tool named after the group", self.card).group(0)
        for group in re.findall(r"`([a-z]+)`", groups):
            self.assertIn(f'@tool("agictl_{group}"', self.harness, group)
        for name in set(re.findall(r"agictl_[a-z_]+", self.card + self.coa_card)):
            self.assertIn(f'@tool("{name}"', self.harness, name)

    def test_a_group_without_a_tool_goes_through_the_system_tool(self):
        """Source check: agictl_system hands its command on unchanged, whatever the group."""
        body = self.harness[self.harness.index('@tool("agictl_system"'):]
        body = body[:body.index("# ═══")]
        self.assertTrue(body.rstrip().endswith("return _run_agictl(command)"))
        runner = self.harness[self.harness.index("def _run_agictl("):self.harness.index("# 1. SYSTEM")]
        self.assertIn("arguments = shlex.split(args_str)", runner)
        self.assertIn("agictl_call.run(arguments, timeout=timeout)", runner)
        for group in ("pkg", "skill", "provider"):
            self.assertIn(f"`{group}`", self.card)
            self.assertNotIn(f'@tool("agictl_{group}"', self.harness)

    def test_the_card_holds_nothing_for_coa_alone(self):
        for line in ("agent add", "agent activate", "agent deactivate", "request-remove", "toggle-comms",
                     "set-model", "game add", "skill new", "agictl_call_pu"):
            self.assertNotIn(line, self.card, line)

    def test_every_skill_and_part_the_cards_and_the_index_name_can_be_loaded(self):
        named = set()
        for text in (self.card, self.coa_card, self.index):
            named.update(re.findall(r"[Ll]oad `([a-z_/]+)`", text))
        for cell in re.findall(r"(?m)^\| `.*? \| (.*) \|$", self.index):       # the second column of the index
            named.update(re.findall(r"`([a-z_]+(?:/[a-z_]+)?)`", cell))
        self.assertIn("cli_reference/system", named)
        self.assertIn("agent_model_management/commands", named)
        for name in sorted(named):
            path, error = skill_loader.resolve(name, SKILLS)
            self.assertEqual(error, "", f"{name}: {error}")

    def test_the_sizes_stay_small(self):
        # Every character here is in every prompt of every agent.
        self.assertLess(len(self.card), 9000)
        self.assertLess(len(self.coa_card), 2500)


class TestSkillNewTemplate(unittest.TestCase):
    """Source check of the text `agictl skill new` writes (the command itself needs click)."""

    def setUp(self):
        source = _read(CORE_INFRA, "agictl", "cli.py")
        self.body = source[source.index("def skill_new("):source.index('@skill.command("status")')]

    def test_it_has_when_neighbours_and_a_size(self):
        for part in ('template = f"""# {description}', "## Load this when", "## Neighbours", "about 5,000 characters",
                     "{name}/<file>"):
            self.assertIn(part, self.body, part)
        self.assertNotIn("**Harness tools", self.body)
        self.assertNotIn("sub-agents alongside", self.body)

    def test_a_skill_without_a_description_is_refused(self):
        self.assertIn("if not description:", self.body)
        self.assertLess(self.body.index("if not description:"), self.body.index("skill_file = os.path.join"))


if __name__ == "__main__":
    unittest.main()
