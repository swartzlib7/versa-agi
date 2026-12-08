"""No code builds an agent's path by hand (state_agent_folders.md §4, PERM-C1).

Where an agent's files are is decided in two places only: agent_paths.py and
scripts/agent_paths.sh. Code that builds `/var/lib/versa-agi/<name>` or
`/etc/versa-agi/<name>.env` itself puts a further agent's files back among the
system's, and code that lists `/etc/versa-agi/*_config.json` reads the system's
own files as if they were agents'.

Run:  cd core-infra
      /opt/versa-agi/venv/bin/python3 -m unittest harness.tests.test_agent_paths_scan
"""

import os
import re
import unittest

_CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_SRC = os.path.dirname(_CORE_INFRA)
_REPO = os.path.dirname(_SRC)

# The two helpers, and the script that moves an install from the old layout
# (it has to name the old paths).
ALLOWED = {
    "core-infra/agent_paths.py",
    "core-infra/scripts/agent_paths.sh",
    "core-infra/scripts/migrate_agent_folders.sh",
    # The scanner that lists every line this work has to look at: its patterns are those forms.
    "../design/ops/scan_agent_namespace.py",
}

# Files still to be changed over to the helpers. The list only gets shorter:
# a file here that has become clean fails the test until it is taken out.
PENDING = set()

# A line that names one of the system's own files in a way the scan cannot tell
# from an agent's carries this marker, with the reason beside it.
MARKER = "agent-paths: system file"

_VAR = r"(\{|\$\{?[A-Za-z_])"          # an f-string field or a shell variable
_ROOT_VAR = r"\$\{(VERSA_STATE_DIR|STATE_DIR|DATA|ETC|VERSA_ETC)[^}]*\}\"?"
PATTERNS = [
    ("data folder built from a name", re.compile(r"/var/lib/versa-agi/" + _VAR)),
    ("key file or config built from a name",
     re.compile(r"/etc/versa-agi/" + _VAR + r"[^\"' ]*(\.env|_config\.json)")),
    ("poise built from a name", re.compile(r"/etc/versa-agi/poise/" + _VAR)),
    ("path built from a root variable and a name",
     re.compile(_ROOT_VAR + r"/\$\{?[A-Za-z_]*(agent|AGENT|name|NAME)")),
    ("path joined from a root and a name",
     re.compile(r"join\(\s*(STATE_DIR|state_dir|CHAT_CLOSE_DIR|CONFIG_DIR|config_dir|POISE_DIR)\s*,"
                r"(?!\s*[\"'])")),
    ("path joined from a root and a name",
     re.compile(r"join\(\s*(CONFIG_DIR|config_dir|POISE_DIR)\s*,\s*f[\"']\{")),
    ("every folder in the data root listed", re.compile(r"/var/lib/versa-agi/\*/")),
    ("every config or key file in the settings root listed",
     re.compile(r"(/etc/versa-agi|\$\{?(VERSA_ETC|ETC)\}?\"?)/\*(_config\.json|\.env)")),
]


def source_files():
    roots = [_SRC, os.path.join(_REPO, "design", "ops")]
    for root in roots:
        for folder, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in ("tests", "__pycache__", "node_modules", "venv")]
            for name in files:
                path = os.path.join(folder, name)
                is_bin = os.path.basename(folder) == "bin" and "." not in name
                if name.endswith((".py", ".sh", ".service")) or is_bin:
                    yield path


def violations(path):
    found = []
    try:
        with open(path, encoding="utf-8") as handle:
            lines = handle.readlines()
    except (OSError, UnicodeDecodeError):
        return found
    for number, line in enumerate(lines, 1):
        if line.lstrip().startswith("#") or MARKER in line:
            continue
        for what, pattern in PATTERNS:
            if pattern.search(line):
                found.append((number, what, line.strip()))
                break
    return found


class NoHandBuiltAgentPaths(unittest.TestCase):
    def test_only_the_helpers_build_agent_paths(self):
        problems, clean_but_pending = [], []
        for path in sorted(source_files()):
            rel = os.path.relpath(path, _SRC)
            if rel in ALLOWED:
                continue
            found = violations(path)
            if rel in PENDING:
                if not found:
                    clean_but_pending.append(rel)
                continue
            problems += [f"{rel}:{n}: {what}: {text}" for n, what, text in found]
        self.assertFalse(problems, "use agent_paths (Python) or agent_paths.sh (shell):\n  "
                         + "\n  ".join(problems))
        self.assertFalse(clean_but_pending, "take these out of PENDING: "
                         + ", ".join(clean_but_pending))

    def test_the_scan_sees_the_forms_it_is_for(self):
        samples = [
            'd = f"/var/lib/versa-agi/{name}/cycles"',
            'D="/var/lib/versa-agi/${AGENT_NAME}/run"',
            'c = f"/etc/versa-agi/{name}_config.json"',
            'E="/etc/versa-agi/${AGENT_NAME}.env"',
            'p = f"/etc/versa-agi/poise/{name}.md"',
            'm="${VERSA_STATE_DIR:-/var/lib/versa-agi}/${AGENT_NAME}/activity_open"',
            '[ -e "${STATE_DIR}/${agent}/activity_open" ]',
            'path = os.path.join(state_dir, agent.name, "mail_signal")',
            'open(os.path.join(config_dir, f"{name}_config.json"))',
            'dest = os.path.join(POISE_DIR, f"{name}.md")',
            'for d in /var/lib/versa-agi/*/; do',
            'glob.glob("/var/lib/versa-agi/*/cycles/checkpoints.db")',
            'for c in /etc/versa-agi/*_config.json; do',
            'for e in "${VERSA_ETC}"/*.env; do',
        ]
        for sample in samples:
            self.assertTrue(any(p.search(sample) for _, p in PATTERNS), sample)
        allowed = [
            'DB = "/var/lib/versa-agi/agents.db"',
            'f = "/var/lib/versa-agi/coa/tasks.db"',
            'STATE_FILE = os.path.join(STATE_DIR, "link_state")',
            'K = "/etc/versa-agi/provider_keys.env"',
            'for db in /var/lib/versa-agi/*.db; do',
            'roles_dest = os.path.join(POISE_DIR, "roles")',
            'dest = os.path.join(state_dir, "_project.yml")',
            'f="${DATA}/${db}"',
        ]
        for sample in allowed:
            self.assertFalse(any(p.search(sample) for _, p in PATTERNS), sample)


if __name__ == "__main__":
    unittest.main()
