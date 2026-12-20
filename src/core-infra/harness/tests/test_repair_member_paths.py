"""Project folder paths from an old layout point into the agent's folder again (PM-D14).

Run:  python -m unittest harness.tests.test_repair_member_paths   (from core-infra)
"""

import importlib.util
import os
import sqlite3
import tempfile
import unittest

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.dirname(CORE_INFRA)


def _module():
    spec = importlib.util.spec_from_file_location(
        "repair_member_paths_under_test", os.path.join(CORE_INFRA, "scripts", "repair_member_paths.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestRepairMemberPaths(unittest.TestCase):

    def setUp(self):
        self.mod = _module()
        self.tmp = tempfile.TemporaryDirectory()
        t = self.tmp.name
        self.coa_root = os.path.join(t, "home", "coa", "coa-env")
        self.iris_root = os.path.join(t, "home", "agi-iris")
        for folder in ("studio", "AGi-Tools", "site"):
            os.makedirs(os.path.join(self.coa_root, "workspace", folder))
        os.makedirs(os.path.join(self.iris_root, "workspace", "site"))
        os.symlink(os.path.join(self.coa_root, "workspace", "AGi-Tools"),
                   os.path.join(self.iris_root, "workspace", "AGi-Tools"))
        self.old = os.path.join(t, "home", "watchdog", "coa-env", ".agent", "workspace")
        self.agents_db = os.path.join(t, "agents.db")
        with sqlite3.connect(self.agents_db) as conn:
            conn.execute("CREATE TABLE agents (name TEXT, workspace TEXT)")
            conn.executemany("INSERT INTO agents VALUES (?, ?)",
                             [("coa", self.coa_root), ("iris", self.iris_root), ("otto", "")])
        self.tasks_db = os.path.join(t, "tasks.db")
        with sqlite3.connect(self.tasks_db) as conn:
            conn.execute("CREATE TABLE projects (id INTEGER PRIMARY KEY, name TEXT, workspace_path TEXT)")
            conn.execute("CREATE TABLE project_members (project_id INTEGER, member_type TEXT, "
                         "member_id TEXT, workspace_path TEXT)")
            conn.executemany("INSERT INTO projects VALUES (?, ?, ?)", [
                (7, "Studio", os.path.join(self.old, "studio")),                        # stale
                (13, "AGi-Tools", os.path.join(self.coa_root, "workspace", "AGi-Tools")),
                (21, "Site", os.path.join(self.coa_root, "workspace", "site")),
                (36, "General", ""),
                (40, "Gone", os.path.join(self.old, "gone")),                           # no new place
            ])
            conn.executemany("INSERT INTO project_members VALUES (?, ?, ?, ?)", [
                (7, "agent", "coa", os.path.join(self.old, "studio")),                  # stale
                (13, "agent", "coa", os.path.join(self.coa_root, "workspace", "AGi-Tools")),
                (13, "agent", "iris", os.path.join(self.iris_root, "workspace", "AGi-Tools")),
                (21, "agent", "iris", os.path.join(self.iris_root, "workspace", "site")),
                (21, "agent", "otto", "/somewhere/site"),                               # no folder known
                (21, "connection", "uid-1", "/elsewhere/site"),                         # not an agent
            ])

    def tearDown(self):
        self.tmp.cleanup()

    def _paths(self):
        with sqlite3.connect(self.tasks_db) as conn:
            projects = dict(conn.execute("SELECT id, workspace_path FROM projects"))
            members = {(p, m): w for p, m, w in conn.execute(
                "SELECT project_id, member_id, workspace_path FROM project_members")}
        return projects, members

    def test_a_path_from_the_old_layout_moves_into_the_agents_folder(self):
        lines = self.mod.repair(self.tasks_db, self.agents_db)
        projects, members = self._paths()
        new = os.path.join(self.coa_root, "workspace", "studio")
        self.assertEqual(projects[7], new)
        self.assertEqual(members[(7, "coa")], new)
        self.assertIn(f"project 7 (Studio): {os.path.join(self.old, 'studio')} -> {new}", lines)
        self.assertIn(f"project 7, member coa: {os.path.join(self.old, 'studio')} -> {new}", lines)

    def test_paths_inside_the_agents_folder_stay(self):
        before_p, before_m = self._paths()
        self.mod.repair(self.tasks_db, self.agents_db)
        projects, members = self._paths()
        for pid in (13, 21, 36):
            self.assertEqual(projects[pid], before_p[pid])
        for key in ((13, "coa"), (13, "iris"), (21, "iris"), (21, "otto"), (21, "uid-1")):
            self.assertEqual(members[key], before_m[key], key)

    def test_a_path_whose_new_place_is_not_there_is_left_and_reported(self):
        lines = self.mod.repair(self.tasks_db, self.agents_db)
        projects, _ = self._paths()
        self.assertEqual(projects[40], os.path.join(self.old, "gone"))
        self.assertTrue(any(line.startswith("project 40 (Gone): left ") and "is not there" in line
                            for line in lines), lines)

    def test_a_second_run_changes_nothing(self):
        self.mod.repair(self.tasks_db, self.agents_db)
        before = self._paths()
        lines = self.mod.repair(self.tasks_db, self.agents_db)
        self.assertEqual(self._paths(), before)
        self.assertFalse([line for line in lines if " -> " in line], lines)

    def test_without_databases_it_does_nothing(self):
        missing = os.path.join(self.tmp.name, "none.db")
        self.assertEqual(self.mod.main(["--tasks-db", missing, "--agents-db", missing]), 0)
        self.assertFalse(os.path.exists(missing))

    def test_setup_runs_it_after_tasks_db_is_initialized(self):
        with open(os.path.join(SRC, "setup.sh"), encoding="utf-8") as handle:
            setup = handle.read()
        init = setup.index('bash "${TASKS_INIT}" "${TASKS_DB}"')
        run = setup.index('"${DEPLOYED_CORE_INFRA}/scripts/repair_member_paths.py"')
        self.assertLess(init, run)
        self.assertLess(run, setup.index("# -- 6d. cycles.db"))
        self.assertIn('--tasks-db "${TASKS_DB}" --agents-db "${AGENTS_DB}"', setup)


if __name__ == "__main__":
    unittest.main()
