"""No code writes the name of a system account (state_agent_folders.md D9, D12).

The watchdog account and the COA account are named once, in setup.ini [users].
Running code reads the names through system_accounts.py or
scripts/system_accounts.sh; install scripts read setup.ini (or, restore, the
backup's manifest) into WATCHDOG_USER and COA_USER. Code that writes `watchdog`
or `coa` where it means the account works only on an install that kept the
default names.

The other half of the same fault: COA is the agent named `coa` in agents.db,
whatever its account is called. Code that compares an agent's name with the
COA account name stops recognising COA on an install with another account name.

Run:  cd core-infra
      /opt/versa-agi/venv/bin/python3 -m unittest harness.tests.test_system_accounts_scan
"""

import os
import re
import unittest

from harness.tests.test_agent_paths_scan import _SRC, source_files

ALLOWED = {
    "core-infra/system_accounts.py",
    "core-infra/scripts/system_accounts.sh",
    # The scanner that lists every line this work has to look at: its patterns are those forms.
    "../design/ops/scan_agent_namespace.py",
}

# A line that has to write a default name carries this marker, with the reason beside it.
MARKER = "system-accounts: default name"

_ACCOUNT = r"(watchdog|coa)"
PATTERNS = [
    ("command run as a written-out account", re.compile(r"sudo (-n )?-u \"?" + _ACCOUNT + r"\b")),
    ("command run as a written-out account", re.compile(r"\"-u\", \"" + _ACCOUNT + r"\"")),
    ("owner written out", re.compile(r"[\"']" + _ACCOUNT + r":[A-Za-z_${]")),
    ("owner written out", re.compile(r"[\"'}]:" + _ACCOUNT + r"[\"']")),
    ("owner written out", re.compile(r"chown (-R )?" + _ACCOUNT + r"[: ]")),
    ("home folder written out", re.compile(r"/home/" + _ACCOUNT + r"\b")),
    ("account looked up by a written-out name",
     re.compile(r"(getpwnam|getgrnam)\(\s*[\"']" + _ACCOUNT + r"[\"']")),
    ("account looked up by a written-out name",
     re.compile(r"(getent (passwd|group)|id -[a-zA-Z]+|crontab -u|pgrep (-c )?-u|groups) \"?" + _ACCOUNT + r"\b")),
    ("caller compared with a written-out account",
     re.compile(r"(getuser\(\)|CALLER\}?\"?|AGICTL_AGENT_USER[^=!]*) *(==|!=|=) *\"" + _ACCOUNT + r"\"")),
    ("unit runs as a written-out account", re.compile(r"^(User|Group)=" + _ACCOUNT + r"\s*$")),
    ("agent name compared with an account name",
     re.compile(r"(AGENT_NAME|SUB_AGENT|agent_name|raw_name)\}?\"? *(==|!=|=) *\"?\$?\{?"
                r"(COA_USER|WATCHDOG_USER|coa_user|watchdog_user|coa_os)\b")),
    ("agent named by an account name",
     re.compile(r"(--agent|--name) \"?\$\{(COA_USER|WATCHDOG_USER)\}|name (NOT )?IN \([^)]*\$\{(COA_USER|WATCHDOG_USER)\}")),
]

# The unit file in the repo names the default account; setup.sh writes the
# configured one when it installs the unit (SentinelUnit below).
UNIT_FILES = {"core-infra/config/versa-agi-sentinel.service"}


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


class NoWrittenOutSystemAccounts(unittest.TestCase):
    def test_only_the_helpers_name_the_system_accounts(self):
        problems = []
        for path in sorted(source_files()):
            rel = os.path.relpath(path, _SRC)
            if rel in ALLOWED or rel in UNIT_FILES:
                continue
            problems += [f"{rel}:{n}: {what}: {text}" for n, what, text in violations(path)]
        self.assertFalse(problems, "use system_accounts (Python), system_accounts.sh (shell) or "
                         "${WATCHDOG_USER} / ${COA_USER} (install scripts):\n  " + "\n  ".join(problems))

    def test_the_scan_sees_the_forms_it_is_for(self):
        samples = [
            'exec sudo -u watchdog "${REAL_BINARY}" "$@"',
            'subprocess.run(["sudo", "-u", "coa", "git", "init"])',
            'subprocess.run(["chown", "watchdog:watchdog", path])',
            'subprocess.run(["chown", f"watchdog:{os_user}", d])',
            'check "/etc/versa-agi/paths.env" "watchdog:coa" "644"',
            'chown "${APP_OWNER}:coa" "$TARGET"',
            'chown -R coa:coa /home/x',
            'LIFELINE = Path("/home/watchdog/core-infra/lifeline.sh")',
            'rm -f /home/coa/AGENTS.md',
            'wd = pwd.getpwnam("watchdog").pw_uid',
            'WD_MEMBERS=$(getent group watchdog | cut -d: -f4)',
            'if getpass.getuser() == "coa":',
            'if [ "${CALLER}" = "watchdog" ]; then',
            'if os.environ.get("AGICTL_AGENT_USER", "") != "coa":',
            'User=watchdog',
            'if [ "${AGENT_NAME}" = "${COA_USER}" ]; then',
            '[ "${AGENT_NAME}" != "${WATCHDOG_USER}" ] && continue',
            'if raw_name == coa_user:',
            'agictl project assign 3 --agent "${COA_USER}"',
            "\"SELECT name FROM agents WHERE name NOT IN ('${COA_USER}','watchdog');\"",
        ]
        for sample in samples:
            self.assertTrue(any(p.search(sample) for _, p in PATTERNS), sample)
        allowed = [
            'exec sudo -u "${_WD_USER}" "${REAL_BINARY}" "$@"',
            'chown "${WATCHDOG_USER}:${COA_USER}" "${db}"',
            'check "/var/lib/versa-agi/coa" "${WD}:${COA}" "750"',
            'f = "/var/lib/versa-agi/coa/tasks.db"',
            'K = "/etc/versa-agi/coa.env"',
            "\"SELECT name FROM agents WHERE name NOT IN ('watchdog','coa')\"",
            'if [ "${AGENT_NAME}" = "${AGENT_COA_NAME}" ]; then',
            'if name == agent_paths.COA:',
            'WATCHDOG_USER="$(ini_get users watchdog watchdog)"',
            'export VERSA_AGENT_NAME=coa',
            'drain_agent "${COA_USER}"',
            'sudo -u "${AGENT_USER}" true',
        ]
        for sample in allowed:
            self.assertFalse(any(p.search(sample) for _, p in PATTERNS), sample)


class SentinelUnit(unittest.TestCase):
    def test_setup_writes_the_configured_account_into_the_unit(self):
        with open(os.path.join(_SRC, "setup.sh"), encoding="utf-8") as handle:
            setup = " ".join(handle.read().split())
        self.assertIn('sed -e "s|^User=.*|User=${WATCHDOG_USER}|" -e "s|^Group=.*|Group=${WATCHDOG_USER}|" \\ '
                      '-e "s|^ExecStart=.*|ExecStart=${DEPLOYED_CORE_INFRA}/sentinel.sh|" \\ '
                      '"${SENTINEL_UNIT_SRC}" > "${SENTINEL_UNIT_DEST}"', setup)
        self.assertNotIn('cp "${SENTINEL_UNIT_SRC}"', setup)


if __name__ == "__main__":
    unittest.main()
