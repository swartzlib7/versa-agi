"""Where an agent's files are: agent_paths.py and scripts/agent_paths.sh (state_agent_folders.md §4).

COA's files stay in the system's folders. A further agent's files are in
`agents/` folders, whatever its name, so an agent named `knowledge` or
`provider_keys` never shares a folder or a key file with the system. The
Python and the shell helper must give the same answer for every name.

Run:  cd core-infra
      /opt/versa-agi/venv/bin/python3 -m unittest harness.tests.test_agent_paths
"""

import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

_CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_SRC = os.path.dirname(_CORE_INFRA)
sys.path.insert(0, _CORE_INFRA)

import agent_paths  # noqa: E402

SHELL_HELPER = os.path.join(_CORE_INFRA, "scripts", "agent_paths.sh")

GOOD_NAMES = ["coa", "clerk", "web-dev", "a_b", "7up", "knowledge", "archive", "agents",
              "provider_keys", "balance_keys", "server", "client", "task_protocol", "watchdog",
              "a" * 28]
# Names an agent made before 3.11.0 can have: its files are found, a new agent cannot take one.
OLD_NAMES = ["-x", "_x", "--"]
BAD_NAMES = ["", "..", ".", "a/b", "a.b", "../coa", "Clerk", "a b", "a" * 29, "coa/", "*", "a\nb"]
SINGLE = [("state_dir", "agent_state_dir"), ("env_file", "agent_env_file"),
          ("config_file", "agent_config_file"), ("poise_file", "agent_poise_file")]
LISTS = [("config_files", "agent_config_files"), ("env_files", "agent_env_files"),
         ("state_dirs", "agent_state_dirs")]


def shell(call, env=None):
    """(exit code, output) of one helper call in bash."""
    run_env = {k: v for k, v in os.environ.items()
               if k not in ("VERSA_STATE_DIR", "VERSA_ETC_DIR")}
    run_env.update(env or {})
    done = subprocess.run(["bash", "-c", f'source "{SHELL_HELPER}"; {call}'],
                          capture_output=True, text=True, env=run_env)
    return done.returncode, done.stdout.strip()


def roots(state=None, etc=None):
    env = {}
    if state:
        env["VERSA_STATE_DIR"] = state
    if etc:
        env["VERSA_ETC_DIR"] = etc
    return env


class Layout(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("VERSA_STATE_DIR", None)
        os.environ.pop("VERSA_ETC_DIR", None)

    def test_coa_stays_in_the_systems_folders(self):
        self.assertEqual(agent_paths.state_dir("coa"), "/var/lib/versa-agi/coa")
        self.assertEqual(agent_paths.env_file("coa"), "/etc/versa-agi/coa.env")
        self.assertEqual(agent_paths.config_file("coa"), "/etc/versa-agi/coa_config.json")
        self.assertEqual(agent_paths.poise_file("coa"), "/etc/versa-agi/poise/coa.md")

    def test_a_further_agent_is_under_agents(self):
        self.assertEqual(agent_paths.state_dir("clerk"), "/var/lib/versa-agi/agents/clerk")
        self.assertEqual(agent_paths.env_file("clerk"), "/etc/versa-agi/agents/clerk.env")
        self.assertEqual(agent_paths.config_file("web-dev"),
                         "/etc/versa-agi/agents/web-dev_config.json")
        self.assertEqual(agent_paths.poise_file("clerk"), "/etc/versa-agi/poise/agents/clerk.md")

    def test_no_name_reaches_a_system_folder_or_file(self):
        for name in GOOD_NAMES:
            if name == "coa":
                continue
            self.assertTrue(agent_paths.state_dir(name)
                            .startswith("/var/lib/versa-agi/agents/"), name)
            for path in (agent_paths.env_file(name), agent_paths.config_file(name)):
                self.assertTrue(path.startswith("/etc/versa-agi/agents/"), name)
            self.assertTrue(agent_paths.poise_file(name)
                            .startswith("/etc/versa-agi/poise/agents/"), name)

    def test_what_is_not_a_name_gives_no_path(self):
        for name in OLD_NAMES:
            self.assertFalse(agent_paths.name_ok(name), name)
            self.assertEqual(agent_paths.state_dir(name), "/var/lib/versa-agi/agents/" + name)
        for name in BAD_NAMES + [None, 7]:
            self.assertFalse(agent_paths.name_ok(name), repr(name))
            self.assertFalse(agent_paths.name_has_files(name), repr(name))
            for function, _ in SINGLE:
                with self.assertRaises(ValueError, msg=repr(name)):
                    getattr(agent_paths, function)(name)

    def test_the_roots_can_be_moved_for_tests(self):
        os.environ["VERSA_STATE_DIR"] = "/tmp/s"
        os.environ["VERSA_ETC_DIR"] = "/tmp/e"
        self.assertEqual(agent_paths.state_dir("coa"), "/tmp/s/coa")
        self.assertEqual(agent_paths.state_dir("clerk"), "/tmp/s/agents/clerk")
        self.assertEqual(agent_paths.config_file("clerk"), "/tmp/e/agents/clerk_config.json")
        self.assertEqual(agent_paths.poise_file("clerk"), "/tmp/e/poise/agents/clerk.md")

    def test_name_from_config(self):
        self.assertEqual(agent_paths.name_from_config("/etc/versa-agi/coa_config.json"), "coa")
        self.assertEqual(
            agent_paths.name_from_config("/etc/versa-agi/agents/web-dev_config.json"), "web-dev")
        self.assertEqual(agent_paths.name_from_config("/etc/versa-agi/setup.ini"), "")
        self.assertEqual(agent_paths.name_from_config(""), "")


class Listings(unittest.TestCase):
    """The lists hold COA's and the further agents' files, never the system's."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = os.path.join(self.tmp.name, "state")
        self.etc = os.path.join(self.tmp.name, "etc")
        for folder in ("coa", "knowledge", "archive", "agents/clerk", "agents/web-dev",
                       "agents/Not-A-Name"):
            os.makedirs(os.path.join(self.state, folder))
        for name in ("agents.db", "agents/stray-file"):
            open(os.path.join(self.state, name), "w").close()
        os.makedirs(os.path.join(self.etc, "agents"))
        for name in ("coa.env", "coa_config.json", "provider_keys.env", "balance_keys.env",
                     "paths.env", "server_config.json", "client_config.json",
                     "agents/clerk.env", "agents/clerk_config.json",
                     "agents/web-dev_config.json", "agents/coa_config.json", "agents/coa.env",
                     "agents/Bad_config.json"):
            open(os.path.join(self.etc, name), "w").close()
        os.makedirs(os.path.join(self.etc, "agents", "dir_config.json"))
        patcher = mock.patch.dict(os.environ, roots(self.state, self.etc))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_config_files(self):
        self.assertEqual(agent_paths.config_files(), [
            ("coa", os.path.join(self.etc, "coa_config.json")),
            ("clerk", os.path.join(self.etc, "agents", "clerk_config.json")),
            ("web-dev", os.path.join(self.etc, "agents", "web-dev_config.json")),
        ])

    def test_env_files(self):
        self.assertEqual(agent_paths.env_files(), [
            ("coa", os.path.join(self.etc, "coa.env")),
            ("clerk", os.path.join(self.etc, "agents", "clerk.env")),
        ])

    def test_state_dirs(self):
        self.assertEqual(agent_paths.state_dirs(), [
            ("coa", os.path.join(self.state, "coa")),
            ("clerk", os.path.join(self.state, "agents", "clerk")),
            ("web-dev", os.path.join(self.state, "agents", "web-dev")),
        ])

    def test_nothing_there_gives_empty_lists(self):
        empty = os.path.join(self.tmp.name, "empty")
        with mock.patch.dict(os.environ, roots(empty, empty)):
            for function, shell_function in LISTS:
                self.assertEqual(getattr(agent_paths, function)(), [])
                self.assertEqual(shell(shell_function, roots(empty, empty)), (0, ""))

    def test_the_shell_lists_are_the_same(self):
        for function, shell_function in LISTS:
            code, out = shell(shell_function, roots(self.state, self.etc))
            self.assertEqual(code, 0)
            self.assertEqual(out.splitlines(),
                             [path for _, path in getattr(agent_paths, function)()],
                             shell_function)


class ShellAndPythonAgree(unittest.TestCase):
    def check(self, env):
        with mock.patch.dict(os.environ, env):
            for key in ("VERSA_STATE_DIR", "VERSA_ETC_DIR"):
                if key not in env:
                    os.environ.pop(key, None)
            for function, shell_function in SINGLE:
                for name in GOOD_NAMES + OLD_NAMES:
                    self.assertEqual(shell(f"{shell_function} '{name}'", env),
                                     (0, getattr(agent_paths, function)(name)),
                                     f"{shell_function} {name}")
                for name in BAD_NAMES:
                    code, out = shell(f"{shell_function} '{name}'", env)
                    self.assertEqual((code, out), (1, ""), f"{shell_function} {name!r}")
            for function, shell_function in (("state_agents_dir", "agent_state_agents_dir"),
                                             ("etc_agents_dir", "agent_etc_agents_dir"),
                                             ("poise_agents_dir", "agent_poise_agents_dir")):
                self.assertEqual(shell(shell_function, env), (0, getattr(agent_paths, function)()))

    def test_on_the_real_roots(self):
        self.check({})

    def test_on_moved_roots(self):
        self.check(roots("/tmp/some state", "/tmp/some etc"))

    def test_names(self):
        for name in GOOD_NAMES:
            self.assertEqual(shell(f"agent_name_ok '{name}'")[0], 0, name)
            self.assertTrue(agent_paths.name_ok(name), name)
        for name in BAD_NAMES + OLD_NAMES:
            self.assertEqual(shell(f"agent_name_ok '{name}'")[0], 1, repr(name))
        for name in OLD_NAMES:
            self.assertEqual(shell(f"agent_name_has_files '{name}'")[0], 0, name)
        self.assertEqual(shell("LANG=en_US.UTF-8 agent_name_ok 'Clerk'")[0], 1)

    def test_name_from_config(self):
        for path in ("/etc/versa-agi/coa_config.json", "/etc/versa-agi/agents/web-dev_config.json",
                     "/etc/versa-agi/setup.ini", "/etc/versa-agi/agents/Bad_config.json"):
            code, out = shell(f"agent_name_from_config '{path}'")
            self.assertEqual(out, agent_paths.name_from_config(path), path)
            self.assertEqual(code == 0, bool(out), path)

    def test_the_helper_runs_under_strict_shell_settings(self):
        done = subprocess.run(
            ["bash", "-c", f'set -euo pipefail; source "{SHELL_HELPER}"; '
                           'agent_state_dir clerk; agent_config_files; agent_env_files; '
                           'agent_state_dirs; echo done'],
            capture_output=True, text=True,
            env={**os.environ, **roots("/nonexistent/s", "/nonexistent/e")})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.split(), ["/nonexistent/s/agents/clerk", "done"])


class AgentsCannotMoveTheRoots(unittest.TestCase):
    """sudo keeps only the variables named in env_keep when an agent runs agictl."""

    def test_sudo_does_not_keep_the_root_variables(self):
        with open(os.path.join(_SRC, "setup.sh"), encoding="utf-8") as handle:
            kept = [line for line in handle if "env_keep" in line]
        self.assertTrue(kept)
        for line in kept:
            self.assertNotIn("VERSA_STATE_DIR", line)
            self.assertNotIn("VERSA_ETC_DIR", line)


def _source(*parts):
    with open(os.path.join(_SRC, *parts), encoding="utf-8") as handle:
        return handle.read()


class FoldersForFurtherAgents(unittest.TestCase):
    """The three agents/ folders: one owner and mode, the same in setup, audit, restore and approve."""

    def test_setup_makes_them_and_asserts_them_again(self):
        setup = _source("setup.sh")
        self.assertIn('mkdir -p "$(agent_etc_agents_dir)" "$(agent_poise_agents_dir)"', setup)
        self.assertIn('chown "${WATCHDOG_USER}:${WATCHDOG_USER}" "${_agents_dir}" && chmod 750 "${_agents_dir}"',
                      setup)
        self.assertIn('chown "${WATCHDOG_USER}:agi_agents" "$(agent_state_agents_dir)" '
                      '&& chmod 710 "$(agent_state_agents_dir)"', setup)

    def test_audit_checks_the_same_owner_and_mode(self):
        audit = _source("audit_permissions.sh")
        for line in ('check "$(agent_etc_agents_dir)" "${WD_USER}:${WD_USER}" "750"',
                     'check "$(agent_poise_agents_dir)" "${WD_USER}:${WD_USER}" "750"',
                     'check "$(agent_state_agents_dir)" "${WD_USER}:agi_agents" "710"'):
            self.assertIn(line, " ".join(audit.split()), line)

    def test_restore_sets_the_same(self):
        restore = _source("restore.sh")
        self.assertIn('chown "${WATCHDOG_USER}:agi_agents" "$(agent_state_agents_dir)" '
                      '&& chmod 710 "$(agent_state_agents_dir)"', restore)
        self.assertIn('chown "${WATCHDOG_USER}:${WATCHDOG_USER}" "${_agents_dir}" && chmod 750 "${_agents_dir}"',
                      restore)

    def test_approve_makes_them_the_same_when_setup_has_not(self):
        cli = _source("core-infra", "agictl", "cli.py")
        for line in ('(agent_paths.state_agents_dir(), system_accounts.owned_by_watchdog(system_accounts.AGENTS_GROUP), "710")',
                     '(agent_paths.etc_agents_dir(), system_accounts.owned_by_watchdog(), "750")',
                     '(agent_paths.poise_agents_dir(), system_accounts.owned_by_watchdog(), "750")'):
            self.assertIn(line, cli)

    def test_configs_and_key_files_are_for_watchdog_alone(self):
        setup = " ".join(_source("setup.sh").split())
        self.assertIn('chown "${WATCHDOG_USER}:${WATCHDOG_USER}" "${env_file}" && chmod 600 "${env_file}" '
                      'done < <(agent_env_files)', setup)
        self.assertIn('chown "${WATCHDOG_USER}:${WATCHDOG_USER}" "${sa_config}" && chmod 600 "${sa_config}" '
                      'done < <(agent_config_files)', setup)
        # One rule: no step leaves a config readable by a group (it holds the VersaVoice API token).
        self.assertNotIn('chmod 640 "${agent_config}"', setup)


class AdminScriptsFindTheHelper(unittest.TestCase):
    def test_setup_installs_it_beside_rekey(self):
        self.assertIn('"${SRC_CORE_INFRA}/scripts/agent_paths.sh" "${LIB_DIR}/agent_paths.sh"',
                      _source("setup.sh"))

    def test_rekey_lists_only_agent_key_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "agents"))
            for name in ("coa.env", "provider_keys.env", "paths.env", "sdcpp.env", "agents/clerk.env"):
                with open(os.path.join(tmp, name), "w", encoding="utf-8") as handle:
                    handle.write("GEMINI_API_KEY=old\n")
            rekey = _source("rekey.sh")
            start = rekey.index("while IFS= read -r env_file; do\n  base=$(basename \"${env_file}\")\n\n")
            loop = rekey[start:rekey.index("done < <(agent_env_files)", start) + len("done < <(agent_env_files)")]
            script = (f'source "{SHELL_HELPER}"; DRY_RUN=false; NEW_KEY=new; UPDATED=0; '
                      'ok() { :; }; info() { :; }\n' + loop)
            done = subprocess.run(["bash", "-c", script], capture_output=True, text=True,
                                  env={**os.environ, "VERSA_ETC_DIR": tmp})
            self.assertEqual(done.returncode, 0, done.stderr)

            def key(name):
                with open(os.path.join(tmp, name), encoding="utf-8") as handle:
                    return handle.read().strip()
            self.assertEqual(key("coa.env"), "GEMINI_API_KEY=new")
            self.assertEqual(key("agents/clerk.env"), "GEMINI_API_KEY=new")
            for system in ("provider_keys.env", "paths.env", "sdcpp.env"):
                self.assertEqual(key(system), "GEMINI_API_KEY=old", system)

    def test_restore_reads_the_layout_from_the_code_it_restored(self):
        restore = _source("restore.sh")
        self.assertIn('AGENT_PATHS_LIB="/home/${WATCHDOG_USER}/core-infra/scripts/agent_paths.sh"', restore)
        self.assertIn('done < <([ "${HAVE_AGENT_PATHS}" = true ] && agent_state_dirs)', restore)


class Deployed(unittest.TestCase):
    def test_setup_copies_the_python_helper_next_to_the_harness(self):
        with open(os.path.join(_SRC, "setup.sh"), encoding="utf-8") as handle:
            setup = handle.read()
        shared = setup[setup.index("_VERSA_LIB_SHARED_PY=("):]
        self.assertIn("agent_paths.py", shared[:shared.index(")")])


if __name__ == "__main__":
    unittest.main()
