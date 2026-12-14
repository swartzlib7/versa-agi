"""Lifeline's prompt text must not run as a command, and a pass that stops says so.

3.15.1 shipped a line of prompt text with backticks that were not escaped,
inside a double-quoted string. Bash ran the words between them as commands,
they did not exist, and `set -e` ended every Lifeline pass at that line, for
every agent, with nothing in the log (2026-12-13).
"""
import os
import re
import subprocess
import tempfile
import unittest

CORE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LIFELINE = os.path.join(CORE, "lifeline.sh")


def _lines():
    with open(LIFELINE, encoding="utf-8") as handle:
        return handle.read().split("\n")


class TestNoCommandInPromptText(unittest.TestCase):
    def test_every_backtick_is_escaped(self):
        bad = []
        for number, line in enumerate(_lines(), 1):
            if line.lstrip().startswith("#"):
                continue
            code = re.sub(r"\s#\s.*$", "", line)      # a comment after the code
            if re.search(r"(?<!\\)`", code):
                bad.append(f"{number}: {line.strip()[:90]}")
        self.assertEqual(bad, [], "a backtick in a double-quoted string runs as a command; write \\`")

    def test_the_cycle_parameters_block_is_only_text(self):
        lines = _lines()
        start = next(i for i, line in enumerate(lines) if line.strip().startswith('CYCLE_PARAMS_CONTENT="'))
        end = next(i for i in range(start + 1, len(lines)) if lines[i].rstrip().endswith('"')
                   and "HOST_CLASS" in lines[i])
        block = "\n".join(line.lstrip() if i == start else line for i, line in enumerate(lines[start:end + 1]))
        script = ("set -eo pipefail\nPATH=/nonexistent\n" + block + '\nprintf "%s" "${CYCLE_PARAMS_CONTENT}"\n')
        with tempfile.NamedTemporaryFile("w", suffix=".sh", delete=False) as handle:
            handle.write(script)
        try:
            # No `set -u`: the values are Lifeline's; unset here they are empty, which is fine for this check.
            result = subprocess.run(["/bin/bash", handle.name], capture_output=True, text=True, timeout=20)
        finally:
            os.unlink(handle.name)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")
        self.assertIn("(`translate`, `speak_translated`)", result.stdout)


class TestAStoppedPassIsLogged(unittest.TestCase):
    def test_lifeline_has_the_trap(self):
        text = "\n".join(_lines())
        self.assertRegex(text, r"trap '_lifeline_rc=\$\?; log \"ERROR: Lifeline stopped at line \$\{LINENO\}")
        self.assertLess(text.index("trap '_lifeline_rc"), text.index("Hard OFF gate"))

    def test_the_trap_names_the_line_and_only_real_stops(self):
        trap = next(line for line in _lines() if line.startswith("trap '_lifeline_rc"))
        script = "\n".join([
            "set -euo pipefail",
            'log() { echo "LOG: $*"; }',
            trap,
            "A=$(false) || true",
            "if ! grep -q zzz /dev/null; then :; fi",
            'X="text (`no_such_command_here`)"',
            "echo NOT-REACHED",
        ])
        result = subprocess.run(["/bin/bash", "-c", script], capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 127)
        self.assertEqual(result.stdout.count("LOG: ERROR: Lifeline stopped at line"), 1)
        self.assertIn("(exit 127)", result.stdout)
        self.assertNotIn("NOT-REACHED", result.stdout)


if __name__ == "__main__":
    unittest.main()
