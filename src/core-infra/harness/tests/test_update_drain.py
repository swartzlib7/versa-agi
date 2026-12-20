"""An update asks every agent in a cycle to hand off before it stops anything.

setup.sh U3 (state_install_update.md IU-D8) does what the shutdown guard does:
`agictl agent chat-close <agent> --reason update --deadline-epoch …` for every
running harness, COA and subagents; an agictl older than 3.17.2 is asked with
"shutdown". Only a cycle still running when --grace is over is stopped.

The tests run setup.sh's own function with stand-ins for pgrep, pkill, sleep and
agictl.

Run:  python -m unittest harness.tests.test_update_drain   (from core-infra)
"""

import os
import re
import subprocess
import tempfile
import unittest

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.dirname(CORE_INFRA)

PYTHON = "/usr/local/lib/versa-agi/venv/bin/python"
COA = f"4101 {PYTHON} -m harness.agent_harness --agent coa --listen-minutes 15"
IRIS = f"4202 {PYTHON} -m harness.agent_harness --agent iris"
# Lines that carry the words but are not the harness: they must not count.
WRAPPER = ("4100 bash -c source '/x/env' && cd '/home/coa' && PYTHONUNBUFFERED=1 "
           f"{PYTHON} -m harness.agent_harness --agent 'coa'")
EDITOR = "4300 vim harness/agent_harness.py"


def _read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as handle:
        return handle.read()


def _drain_function():
    setup = _read(SRC, "setup.sh")
    start = setup.index("  drain_agents() {")
    return setup[start:setup.index("\n  }\n", start) + 4]


class TestUpdateDrain(unittest.TestCase):

    def _run(self, procs, grace=120, old_agictl=False, they_end=True):
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = os.path.join(tmp, "bin")
            os.makedirs(bin_dir)
            procs_file, log = os.path.join(tmp, "procs"), os.path.join(tmp, "log")
            with open(procs_file, "w", encoding="utf-8") as out:
                out.write("".join(line + "\n" for line in procs))
            scripts = {
                # pgrep matches the pattern against the command line, as the real one does.
                "pgrep": f'''#!/bin/bash
listing=false; pattern=""
for a in "$@"; do case "$a" in -af) listing=true ;; -f) ;; *) pattern="$a" ;; esac; done
found=1
while IFS= read -r line; do
  [ -n "$line" ] || continue
  cmd="${{line#* }}"
  if printf '%s\\n' "$cmd" | grep -qE "$pattern"; then
    found=0; $listing && printf '%s\\n' "$line"
  fi
done < "{procs_file}"
exit $found
''',
                "pkill": f'#!/bin/bash\necho "pkill $*" >> "{log}"\n: > "{procs_file}"\n',
                "sleep": (f'#!/bin/bash\n: > "{procs_file}"\n' if they_end else "#!/bin/bash\n:\n"),
                "agictl": (f'#!/bin/bash\necho "agictl $*" >> "{log}"\n'
                           + ('case "$*" in *"--reason update"*) exit 2 ;; esac\n' if old_agictl else "")),
            }
            for name, text in scripts.items():
                path = os.path.join(bin_dir, name)
                with open(path, "w", encoding="utf-8") as out:
                    out.write(text)
                os.chmod(path, 0o755)
            function = _drain_function().replace("/usr/local/bin/agictl", os.path.join(bin_dir, "agictl"))
            script = (f'set -euo pipefail\nexport PATH="{bin_dir}:$PATH"\nGRACE_PERIOD={grace}\n'
                      f'ok() {{ echo "OK $*" >> "{log}"; }}\ninfo() {{ echo "INFO $*" >> "{log}"; }}\n'
                      f'warn() {{ echo "WARN $*" >> "{log}"; }}\n' + function + "\ndrain_agents\n")
            done = subprocess.run(["bash", "-c", script], capture_output=True, text=True, timeout=30)
            self.assertEqual(done.returncode, 0, done.stderr)
            return _read(log).splitlines() if os.path.exists(log) else []

    def test_every_agent_is_asked_to_hand_off(self):
        log = self._run([WRAPPER, COA, IRIS, EDITOR])
        asked = [line for line in log if line.startswith("agictl ")]
        self.assertEqual(len(asked), 2, log)
        deadlines = set()
        for line, name in zip(asked, ("coa", "iris")):
            found = re.fullmatch(rf"agictl agent chat-close {name} --reason update --deadline-epoch (\d+)", line)
            self.assertTrue(found, line)
            deadlines.add(found.group(1))
        self.assertEqual(len(deadlines), 1)               # one deadline for all
        self.assertIn("OK Every agent ended its cycle", log)
        self.assertFalse([line for line in log if line.startswith("pkill")])

    def test_an_older_agictl_is_asked_with_shutdown(self):
        log = self._run([COA], old_agictl=True)
        asked = [line.rsplit(" ", 1)[0] for line in log if line.startswith("agictl ")]
        self.assertEqual(asked, ["agictl agent chat-close coa --reason update --deadline-epoch",
                                 "agictl agent chat-close coa --reason shutdown --deadline-epoch"])
        self.assertIn("INFO Asked coa to hand off and end its cycle", log)

    def test_a_cycle_still_running_at_the_end_is_stopped(self):
        log = self._run([COA], grace=0, they_end=False)
        stops = [line for line in log if line.startswith("pkill")]
        self.assertEqual(len(stops), 2, log)
        self.assertTrue(stops[0].startswith("pkill -TERM -f "))
        self.assertTrue(stops[1].startswith("pkill -9 -f "))
        self.assertIn("OK Agent processes stopped", log)

    def test_nothing_running(self):
        log = self._run([WRAPPER, EDITOR])
        self.assertEqual(log, ["OK No agent is in a cycle"])

    def test_the_pattern_is_the_shutdown_guards(self):
        guard = _read(CORE_INFRA, "scripts", "shutdown_guard.sh")
        pattern = re.search(r"^HARNESS_PATTERN='([^']+)'", guard, re.M).group(1)
        self.assertIn(f"local pattern='{pattern}'", _drain_function())

    def test_the_update_drains_through_this_function_only(self):
        setup = _read(SRC, "setup.sh")
        self.assertNotIn("drain_agent ", setup)
        self.assertNotIn('pkill -u "${user}" -f "harness.agent_harness"', setup)
        self.assertIn("    drain_agents\n", setup)
        self.assertRegex(setup, r"(?m)^GRACE_PERIOD=120$")


if __name__ == "__main__":
    unittest.main()
