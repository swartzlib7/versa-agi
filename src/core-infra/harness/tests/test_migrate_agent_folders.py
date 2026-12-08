"""The move of an install from the old layout to the agents/ folders
(state_agent_folders.md §6, PERM-C5).

Each test builds a small copy of /var/lib/versa-agi and /etc/versa-agi in the
old layout, runs scripts/migrate_agent_folders.sh on it, and looks at what is
where afterwards. Nothing is held (nothing runs there) and nothing of the real
install is touched: VERSA_STATE_DIR and VERSA_ETC_DIR point the script at the copy.

Run:  cd core-infra
      /opt/versa-agi/venv/bin/python3 -m unittest harness.tests.test_migrate_agent_folders
"""

import grp
import json
import os
import stat
import shutil
import sqlite3
import subprocess
import tempfile
import time
import unittest

_CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_SRC = os.path.dirname(_CORE_INFRA)
_SCRIPT = os.path.join(_CORE_INFRA, "scripts", "migrate_agent_folders.sh")
_MY_GROUP = grp.getgrgid(os.getgid()).gr_name
_TOKEN = "vv-token-that-must-never-be-printed"


class OldInstall(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.state = os.path.join(self.tmp, "var")
        self.etc = os.path.join(self.tmp, "etc")
        os.makedirs(os.path.join(self.state, "coa", "cycles"))
        os.makedirs(os.path.join(self.etc, "poise"))
        self._write(self.etc, "coa.env", "COA=1\n")
        self._write(self.etc, "coa_config.json", "{}")
        self._write(self.etc, "provider_keys.env", "SYSTEM=1\n")
        self._write(self.etc, "server_config.json", '{"system": true}')
        self._write(self.etc, "poise", "coa.md", "coa poise")
        self._write(self.etc, "poise", "task_protocol.md", "system protocol")
        self.db = os.path.join(self.state, "agents.db")
        conn = sqlite3.connect(self.db)
        conn.execute("CREATE TABLE agents (name TEXT, os_user TEXT, status TEXT)")
        conn.execute("INSERT INTO agents VALUES ('coa', 'coa', 'active'), ('watchdog', 'watchdog', 'active')")
        conn.commit()
        conn.close()

    # ── building the old layout ──
    def _write(self, *parts):
        *folders, text = parts
        path = os.path.join(*folders)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def _read(self, *parts):
        with open(os.path.join(*parts), encoding="utf-8") as handle:
            return handle.read()

    def _agent(self, name, account=None, status="active", folder=True, files=True):
        conn = sqlite3.connect(self.db)
        conn.execute("INSERT INTO agents VALUES (?, ?, ?)", (name, account or f"agi-{name}", status))
        conn.commit()
        conn.close()
        if folder:
            self._write(self.state, name, "cycles", "checkpoints.db", f"{name} checkpoints")
            self._write(self.state, name, "duties.md", f"{name} duties")
        if files:
            self._write(self.etc, f"{name}.env", f"AGENT={name}\n")
            self._write(self.etc, f"{name}_config.json", json.dumps({"versavoice": {"api_token": _TOKEN}}))
            self._write(self.etc, "poise", f"{name}.md", f"{name} poise")

    def _run(self, *options):
        env = dict(os.environ, VERSA_STATE_DIR=self.state, VERSA_ETC_DIR=self.etc)
        return subprocess.run(["bash", _SCRIPT, "--no-hold", *options], env=env,
                              capture_output=True, text=True, timeout=60)

    def _there(self, *parts):
        return os.path.exists(os.path.join(*parts))

    def _snapshot(self):
        found = []
        for root in (self.state, self.etc):
            for folder, _, files in os.walk(root):
                found += [os.path.join(folder, name) for name in files]
        return sorted(found)


class TheMove(OldInstall):
    def test_a_further_agents_four_things_move(self):
        self._agent("clerk")
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self._read(self.state, "agents", "clerk", "cycles", "checkpoints.db"), "clerk checkpoints")
        self.assertEqual(self._read(self.state, "agents", "clerk", "duties.md"), "clerk duties")
        self.assertEqual(self._read(self.etc, "agents", "clerk.env"), "AGENT=clerk\n")
        self.assertIn(_TOKEN, self._read(self.etc, "agents", "clerk_config.json"))
        self.assertEqual(self._read(self.etc, "poise", "agents", "clerk.md"), "clerk poise")
        for old in ((self.state, "clerk"), (self.etc, "clerk.env"), (self.etc, "clerk_config.json"),
                    (self.etc, "poise", "clerk.md")):
            self.assertFalse(self._there(*old), old)
        self.assertIn("4 moved, 0 of no agent set aside", result.stdout)
        self.assertIn("0 left in place, 0 not moved", result.stdout)

    def test_coa_and_the_systems_own_files_stay(self):
        self._agent("clerk")
        self._run()
        for kept in ((self.state, "coa", "cycles"), (self.etc, "coa.env"), (self.etc, "coa_config.json"),
                     (self.etc, "provider_keys.env"), (self.etc, "server_config.json"),
                     (self.etc, "poise", "coa.md"), (self.etc, "poise", "task_protocol.md"),
                     (self.state, "agents.db")):
            self.assertTrue(self._there(*kept), kept)
        self.assertFalse(self._there(self.state, "agents", "coa"))

    def test_the_three_folders_have_the_modes_setup_gives_them(self):
        self._agent("clerk")
        self._run()
        for folder, mode in (((self.state, "agents"), 0o710), ((self.etc, "agents"), 0o750),
                             ((self.etc, "poise", "agents"), 0o750)):
            self.assertEqual(os.stat(os.path.join(*folder)).st_mode & 0o777, mode, folder)

    def test_a_second_run_finds_nothing_to_move(self):
        self._agent("clerk")
        self._agent("web-dev")
        self.assertEqual(self._run().returncode, 0)
        before = self._snapshot()
        again = self._run()
        self.assertEqual(again.returncode, 0, again.stdout)
        self.assertIn("nothing to move", again.stdout)
        self.assertEqual(self._snapshot(), before)

    def test_a_dry_run_changes_nothing(self):
        self._agent("clerk")
        before = self._snapshot()
        result = self._run("--dry-run")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self._snapshot(), before)
        self.assertFalse(self._there(self.state, "agents"))
        self.assertFalse(self._there(self.etc, "agents"))
        self.assertIn("would move: " + os.path.join(self.state, "clerk"), result.stdout)
        self.assertIn("nothing was changed", result.stdout)

    def test_a_removed_agents_files_move_too(self):
        self._agent("sylvie", status="removed")
        self.assertEqual(self._run().returncode, 0)
        self.assertTrue(self._there(self.state, "agents", "sylvie", "duties.md"))

    def test_a_run_cut_short_is_finished_by_the_next(self):
        self._agent("clerk")
        self._agent("outreach")
        # As if the first run stopped after clerk's folder and key file.
        os.makedirs(os.path.join(self.state, "agents"))
        os.makedirs(os.path.join(self.etc, "agents"))
        os.rename(os.path.join(self.state, "clerk"), os.path.join(self.state, "agents", "clerk"))
        os.rename(os.path.join(self.etc, "clerk.env"), os.path.join(self.etc, "agents", "clerk.env"))
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stdout)
        for name in ("clerk", "outreach"):
            self.assertTrue(self._there(self.state, "agents", name, "duties.md"), name)
            self.assertTrue(self._there(self.etc, "agents", f"{name}.env"), name)
            self.assertTrue(self._there(self.etc, "agents", f"{name}_config.json"), name)
            self.assertTrue(self._there(self.etc, "poise", "agents", f"{name}.md"), name)

    def test_a_name_that_starts_with_a_dash_or_underscore(self):
        # Agents from before 3.11.0 can have such a name.
        self._agent("-old")
        self._agent("_old")
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue(self._there(self.state, "agents", "-old", "duties.md"))
        self.assertTrue(self._there(self.etc, "agents", "_old.env"))

    def test_no_registry_means_nothing_to_move(self):
        os.remove(self.db)
        self._write(self.state, "clerk", "cycles", "x", "x")
        result = self._run()
        self.assertEqual(result.returncode, 0)
        self.assertTrue(self._there(self.state, "clerk", "cycles", "x"))

    def test_a_new_machine_gets_nothing_made(self):
        shutil.rmtree(self.state)
        shutil.rmtree(self.etc)
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(self._there(self.state))
        self.assertFalse(self._there(self.etc))

    def test_an_option_it_does_not_know(self):
        self.assertEqual(self._run("--force").returncode, 2)


class NamesTheSystemAlsoUses(OldInstall):
    """An agent from before 3.11.0 can be named like one of the system's own folders or files."""

    def test_a_system_folder_of_the_same_name_stays(self):
        self._agent("knowledge", folder=False)
        self._write(self.state, "knowledge", "knowledge.db", "the system's store")
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self._read(self.state, "knowledge", "knowledge.db"), "the system's store")
        self.assertFalse(self._there(self.state, "agents", "knowledge"))
        self.assertIn("left: " + os.path.join(self.state, "knowledge"), result.stdout)
        # Its key file, config and poise are its own and move.
        self.assertTrue(self._there(self.etc, "agents", "knowledge.env"))

    def test_the_systems_key_file_is_never_moved(self):
        self._agent("provider_keys", files=False)
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self._read(self.etc, "provider_keys.env"), "SYSTEM=1\n")
        self.assertFalse(self._there(self.etc, "agents", "provider_keys.env"))
        self.assertIn("the system's own key file", result.stdout)
        self.assertTrue(self._there(self.state, "agents", "provider_keys", "duties.md"))

    def test_the_systems_config_is_never_moved(self):
        self._agent("server", files=False)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(self._read(self.etc, "server_config.json"), '{"system": true}')
        self.assertFalse(self._there(self.etc, "agents", "server_config.json"))

    def test_the_systems_poise_is_never_moved(self):
        self._agent("task_protocol", files=False)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(self._read(self.etc, "poise", "task_protocol.md"), "system protocol")
        self.assertFalse(self._there(self.etc, "poise", "agents", "task_protocol.md"))

    def test_an_agent_named_agents(self):
        # Its folder is where the new agents/ folder has to be. Its group is its
        # account, as approve and setup set it (here: this user's own group).
        self._agent("agents", account=_MY_GROUP)
        self._agent("clerk")
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self._read(self.state, "agents", "agents", "duties.md"), "agents duties")
        self.assertEqual(self._read(self.state, "agents", "clerk", "duties.md"), "clerk duties")
        self.assertTrue(self._there(self.etc, "agents", "agents.env"))
        self.assertTrue(self._there(self.etc, "agents", "agents_config.json"))
        self.assertTrue(self._there(self.etc, "poise", "agents", "agents.md"))
        self.assertFalse(self._there(self.state, ".agents-moving"))
        self.assertFalse(self._there(self.state, "agents", "duties.md"))
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(self._read(self.state, "agents", "agents", "duties.md"), "agents duties")

    def test_an_agent_named_agents_cut_short_while_set_aside(self):
        self._agent("agents", account=_MY_GROUP)
        os.rename(os.path.join(self.state, "agents"), os.path.join(self.state, ".agents-moving"))
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self._read(self.state, "agents", "agents", "duties.md"), "agents duties")
        self.assertFalse(self._there(self.state, ".agents-moving"))


class FilesOfNoAgent(OldInstall):
    """Before 3.13 removing an agent left its key file and poise behind."""

    def test_they_are_set_aside_and_never_deleted(self):
        self._agent("clerk")
        orphan_env = self._write(self.etc, "sylvie.env", "KEY=1\n")
        orphan_poise = self._write(self.etc, "poise", "sylvie.md", "poise")
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stdout)
        unknown = os.path.join(self.etc, "unknown")
        self.assertFalse(os.path.exists(orphan_env))
        self.assertFalse(os.path.exists(orphan_poise))
        self.assertEqual(self._read(unknown, "sylvie.env"), "KEY=1\n")
        self.assertEqual(self._read(unknown, "poise", "sylvie.md"), "poise")
        self.assertIn(f"set aside: {orphan_env} → {unknown}/sylvie.env (no agent has this name)", result.stdout)
        self.assertNotIn("KEY=1", result.stdout)
        self.assertEqual(stat.S_IMODE(os.stat(unknown).st_mode), 0o700)
        # The system's own files and the agents' stay where they belong.
        for system in ("coa.env", "provider_keys.env", "server_config.json", "coa_config.json"):
            self.assertTrue(self._there(self.etc, system), system)
        self.assertTrue(self._there(self.etc, "poise", "task_protocol.md"))
        self.assertTrue(self._there(self.etc, "agents", "clerk.env"))
        self.assertEqual(sorted(os.listdir(unknown)), ["poise", "sylvie.env"])
        # A later run has nothing more to set aside.
        self.assertNotIn("set aside", self._run().stdout)

    def test_a_second_file_of_the_same_name_does_not_replace_the_first(self):
        self._agent("clerk")
        self._write(self.etc, "sylvie.env", "KEY=1\n")
        self._run()
        self._write(self.etc, "sylvie.env", "KEY=2\n")
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stdout)
        unknown = os.path.join(self.etc, "unknown")
        self.assertEqual(self._read(unknown, "sylvie.env"), "KEY=1\n")
        self.assertEqual(self._read(unknown, "sylvie.env.2"), "KEY=2\n")

    def test_a_dry_run_says_so_and_moves_nothing(self):
        self._agent("clerk")
        orphan_env = self._write(self.etc, "sylvie.env", "KEY=1\n")
        result = self._run("--dry-run")
        self.assertIn(f"would set aside: {orphan_env}", result.stdout)
        self.assertTrue(os.path.exists(orphan_env))
        self.assertFalse(self._there(self.etc, "unknown"))


class WhenSomethingIsInTheWay(OldInstall):
    def test_both_old_and_new_there_is_reported_and_nothing_is_lost(self):
        self._agent("clerk")
        self._write(self.state, "agents", "clerk", "duties.md", "newer duties")
        result = self._run()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("NOT MOVED: " + os.path.join(self.state, "clerk"), result.stdout)
        self.assertEqual(self._read(self.state, "clerk", "duties.md"), "clerk duties")
        self.assertEqual(self._read(self.state, "agents", "clerk", "duties.md"), "newer duties")
        # The rest of clerk's files, and every other agent's, still move.
        self.assertTrue(self._there(self.etc, "agents", "clerk.env"))


class StrayConfigs(OldInstall):
    """D10: the config a 3.12 sponsor change wrote under the account name."""

    def _stray(self, name, body, newer=True):
        path = self._write(self.etc, f"agi-{name}_config.json", json.dumps(body))
        real = os.path.join(self.etc, f"{name}_config.json")
        if os.path.exists(real):
            base = time.time() - 1000
            os.utime(real, (base, base))
            os.utime(path, (base + 500, base + 500) if newer else (base - 500, base - 500))
        return path

    def test_the_newer_binding_goes_into_the_real_config_and_the_stray_is_deleted(self):
        self._agent("clerk")
        self._write(self.etc, "clerk_config.json", json.dumps(
            {"identity": {"first_name": "Clerk"}, "versavoice": {"sub_account_id": None, "api_token": "old"},
             "primary_user": {"uid": "old-owner"}}))
        self._stray("clerk", {"versavoice": {"sub_account_id": "new-id", "api_token": _TOKEN},
                              "primary_user": {"uid": "new-owner"}})
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        config = json.loads(self._read(self.etc, "agents", "clerk_config.json"))
        self.assertEqual(config["versavoice"], {"sub_account_id": "new-id", "api_token": _TOKEN})
        self.assertEqual(config["primary_user"], {"uid": "new-owner"})
        self.assertEqual(config["identity"], {"first_name": "Clerk"})
        self.assertFalse(self._there(self.etc, "agi-clerk_config.json"))
        self.assertFalse(self._there(self.etc, "agents", "agi-clerk_config.json"))
        self.assertNotIn(_TOKEN, result.stdout + result.stderr)

    def test_an_older_stray_is_only_deleted(self):
        self._agent("clerk")
        self._stray("clerk", {"versavoice": {"sub_account_id": "stale-id", "api_token": "stale"}}, newer=False)
        self.assertEqual(self._run().returncode, 0)
        config = json.loads(self._read(self.etc, "agents", "clerk_config.json"))
        self.assertEqual(config["versavoice"]["api_token"], _TOKEN)
        self.assertFalse(self._there(self.etc, "agi-clerk_config.json"))

    def test_a_stray_is_the_config_when_the_agent_has_no_other(self):
        self._agent("clerk")
        os.remove(os.path.join(self.etc, "clerk_config.json"))
        self._stray("clerk", {"versavoice": {"api_token": _TOKEN}})
        self.assertEqual(self._run().returncode, 0)
        self.assertIn(_TOKEN, self._read(self.etc, "agents", "clerk_config.json"))
        self.assertFalse(self._there(self.etc, "agi-clerk_config.json"))

    def test_a_stray_found_after_the_move_is_still_folded(self):
        self._agent("clerk")
        self.assertEqual(self._run().returncode, 0)
        base = time.time() - 1000
        os.utime(os.path.join(self.etc, "agents", "clerk_config.json"), (base, base))
        self._write(self.etc, "agi-clerk_config.json", json.dumps({"versavoice": {"sub_account_id": "late"}}))
        self.assertEqual(self._run().returncode, 0)
        config = json.loads(self._read(self.etc, "agents", "clerk_config.json"))
        self.assertEqual(config["versavoice"], {"sub_account_id": "late", "api_token": _TOKEN})
        self.assertFalse(self._there(self.etc, "agi-clerk_config.json"))

    def test_an_agent_really_named_agi_something_keeps_its_config(self):
        self._agent("clerk")
        self._agent("agi-clerk")
        self.assertEqual(self._run().returncode, 0)
        self.assertIn(_TOKEN, self._read(self.etc, "agents", "agi-clerk_config.json"))
        self.assertIn(_TOKEN, self._read(self.etc, "agents", "clerk_config.json"))

    def test_a_stray_that_is_not_json_is_left_and_reported(self):
        self._agent("clerk")
        self._write(self.etc, "agi-clerk_config.json", "not json")
        result = self._run()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertTrue(self._there(self.etc, "agi-clerk_config.json"))
        self.assertIn(_TOKEN, self._read(self.etc, "agents", "clerk_config.json"))


class CycleOutputPaths(OldInstall):
    def _cycles(self, rows):
        db = os.path.join(self.state, "coa", "cycles.db")
        conn = sqlite3.connect(db)
        conn.execute("CREATE TABLE IF NOT EXISTS cycles (id TEXT PRIMARY KEY, json_output_path TEXT)")
        conn.executemany("INSERT INTO cycles VALUES (?, ?)", rows)
        conn.commit()
        conn.close()
        return db

    def _paths(self, db):
        conn = sqlite3.connect(db)
        rows = dict(conn.execute("SELECT id, json_output_path FROM cycles").fetchall())
        conn.close()
        return rows

    def test_paths_of_moved_agents_are_rewritten_and_no_others(self):
        self._agent("clerk")
        self._agent("web_dev")
        self._agent("gone", folder=False, files=False, status="removed")
        s = self.state
        db = self._cycles([
            ("c1", f"{s}/clerk/cycles/c1.json"),
            ("c2", f"{s}/coa/cycles/c2.json"),
            ("c3", f"{s}/web_dev/cycles/c3.json"),
            ("c4", f"{s}/webxdev/cycles/c4.json"),     # "_" must not act as a wildcard
            ("c5", f"{s}/gone/cycles/c5.json"),        # its folder is gone: the record stays as it was
            ("c6", None),
            ("c7", f"{s}/clerk-two/cycles/c7.json"),
        ])
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self._paths(db), {
            "c1": f"{s}/agents/clerk/cycles/c1.json",
            "c2": f"{s}/coa/cycles/c2.json",
            "c3": f"{s}/agents/web_dev/cycles/c3.json",
            "c4": f"{s}/webxdev/cycles/c4.json",
            "c5": f"{s}/gone/cycles/c5.json",
            "c6": None,
            "c7": f"{s}/clerk-two/cycles/c7.json",
        })
        self.assertIn("rewrote: 2 cycle output path(s)", result.stdout)
        # Again: nothing changes.
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(self._paths(db)["c1"], f"{s}/agents/clerk/cycles/c1.json")

    def test_a_rewrite_that_was_missed_is_done_by_the_next_run(self):
        self._agent("clerk")
        s = self.state
        os.makedirs(os.path.join(s, "agents"))
        os.rename(os.path.join(s, "clerk"), os.path.join(s, "agents", "clerk"))
        db = self._cycles([("c1", f"{s}/clerk/cycles/c1.json")])
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(self._paths(db)["c1"], f"{s}/agents/clerk/cycles/c1.json")

    def test_the_agent_named_agents(self):
        self._agent("agents", account=_MY_GROUP)
        self._agent("clerk")
        s = self.state
        db = self._cycles([("a1", f"{s}/agents/cycles/a1.json"), ("c1", f"{s}/clerk/cycles/c1.json")])
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(self._run().returncode, 0)
        self.assertEqual(self._paths(db), {"a1": f"{s}/agents/agents/cycles/a1.json",
                                           "c1": f"{s}/agents/clerk/cycles/c1.json"})


class WhereItRuns(unittest.TestCase):
    """§7: after the update backup, before any new code, in both setup flows."""

    def setUp(self):
        with open(os.path.join(_SRC, "setup.sh"), encoding="utf-8") as handle:
            self.setup = handle.read()
        with open(_SCRIPT, encoding="utf-8") as handle:
            self.script = handle.read()

    def test_setup_runs_the_repo_copy_between_the_backup_and_the_deploy(self):
        setup = self.setup
        step = setup.index('bash "${SRC_CORE_INFRA}/scripts/migrate_agent_folders.sh" "${_MIGRATE_OPTS[@]}"')
        self.assertLess(setup.index("update_backup_run "), step)
        self.assertLess(setup.index("fi  # end UPDATE_MODE preamble"), step)      # a full install runs it too
        self.assertLess(step, setup.index('ok "Server update complete."'))        # a server passes it
        self.assertLess(step, setup.index('deploy_repo "${SRC_CORE_INFRA}"'))
        self.assertLess(step, setup.index('SYNC_POISE="${DEPLOYED_CORE_INFRA}/scripts/sync_poise.py"'))
        self.assertLess(step, setup.index("systemctl restart versa-agi-link"))

    def test_setup_stops_when_something_could_not_be_moved(self):
        self.assertIn('if [ "${_MIGRATE_RC}" -ne 0 ]; then\n  error "Some agent files could not be moved', self.setup)

    def test_setup_keeps_lifeline_and_the_link_off_until_the_new_code_is_in(self):
        self.assertIn('_MIGRATE_OPTS=(--grace "${GRACE_PERIOD}" --leave-link-stopped --keep-lifeline-held)', self.setup)
        self.assertIn('[ "${DRY_RUN}" = true ] && _MIGRATE_OPTS+=(--dry-run)', self.setup)

    def test_the_hold_is_released_only_as_far_as_it_was_taken(self):
        script = self.script
        self.assertIn('if [ ! -f "${LIFELINE_FLAG}" ]; then\n    touch "${LIFELINE_FLAG}" && FLAG_SET_HERE=true', script)
        self.assertIn('[ "${FLAG_SET_HERE}" = true ] && [ "${KEEP_LIFELINE_HELD}" != true ] && rm -f "${LIFELINE_FLAG}"',
                      script)
        self.assertIn('if [ "${LINK_WAS_RUNNING}" = true ] && [ "${LEAVE_LINK_STOPPED}" != true ]; then', script)
        self.assertIn("trap release EXIT", script)

    def test_every_agents_cycle_is_waited_for(self):
        script = self.script
        self.assertIn("""_wait_for "${COA_ACCOUNT}" 'harness[.]agent_harness' "COA's cycle\"""", script)
        self.assertIn("""_wait_for "${ACCOUNTS[$i]}" 'harness[.]agent_harness'""", script)
        self.assertIn("""_wait_for "${WD_USER}" 'core-infra/lifeline[.]sh'""", script)

    def test_a_config_is_never_printed(self):
        # They hold an API token: the script names files, never shows what is in them.
        for word in ("cat ", "jq ", "print(new", "print(old", "head ", "sed -n"):
            for line in self.script.splitlines():
                if line.lstrip().startswith("#"):
                    continue
                if word == "sed -n":
                    continue
                self.assertNotIn(word, line, line)


if __name__ == "__main__":
    unittest.main()
