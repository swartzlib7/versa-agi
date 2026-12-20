"""A temp instance for the project command tests: real schemas, a workspace, three agents.

Not a test module. Every account is the one running the tests, so the
commands that agictl runs "as COA" or "as the lead" run without sudo.
"""

from __future__ import annotations

import getpass
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)
sys.path.insert(0, os.path.join(CORE_INFRA, "agictl"))

try:
    from click.testing import CliRunner
    import agictl.cli as cli  # noqa: E402
    from agitop.data.tasks_reader import TasksReader  # noqa: E402
except ImportError:  # the harness interpreter has no click
    cli = None

SCRIPTS = os.path.join(CORE_INFRA, "scripts")
TEMPLATES = os.path.join(CORE_INFRA, "skills", "production_statefold", "templates")
STATE = "docs/production/state/"


@unittest.skipIf(cli is None, "click not installed in this interpreter")
class ProjectCase(unittest.TestCase):
    AGENTS = ("coa", "iris", "otto")

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = self._tmp.name
        self.me = getpass.getuser()
        self.homes = {name: os.path.join(tmp, name) for name in self.AGENTS}
        self.workspace = os.path.join(self.homes["coa"], "workspace")
        os.makedirs(self.workspace)
        self.tasks_db = os.path.join(tmp, "tasks.db")
        self.agents_db = os.path.join(tmp, "agents.db")
        subprocess.run(["bash", os.path.join(SCRIPTS, "init_tasks_db.sh"), self.tasks_db],
                       check=True, capture_output=True)
        with sqlite3.connect(self.agents_db) as conn:
            conn.execute("CREATE TABLE agents (name TEXT PRIMARY KEY, os_user TEXT, workspace TEXT)")
            conn.executemany("INSERT INTO agents VALUES (?, ?, ?)",
                             [(name, self.me, home) for name, home in self.homes.items()])
        git = {"GIT_AUTHOR_NAME": "Jo", "GIT_AUTHOR_EMAIL": "jo@example.com",
               "GIT_COMMITTER_NAME": "Jo", "GIT_COMMITTER_EMAIL": "jo@example.com",
               "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
        for patcher in (
            mock.patch.dict(os.environ, git),
            mock.patch.object(cli, "tasks_db", self.tasks_db),
            mock.patch.object(cli, "agents_db", self.agents_db),
            mock.patch.object(cli, "tasks_reader", TasksReader(self.tasks_db)),
            mock.patch.object(cli, "COA_WORKSPACE_BASE", self.workspace),
            mock.patch.object(cli.system_accounts, "coa_user", return_value=self.me),
            mock.patch.object(cli.system_accounts, "as_coa", return_value=[]),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    # ── running agictl ──

    def invoke(self, args, caller=None):
        """Run an agictl command. caller None is the system or the Primary User."""
        env = dict(os.environ)
        env.pop("AGICTL_AGENT_USER", None)
        env.pop("VERSA_AGENT_NAME", None)
        if caller:
            env.update({"AGICTL_AGENT_USER": f"agi-{caller}", "VERSA_AGENT_NAME": caller})
        try:
            runner = CliRunner(mix_stderr=False)
        except TypeError:  # newer click always keeps the two apart
            runner = CliRunner()
        with (mock.patch.dict(os.environ, env, clear=True),
              mock.patch.object(cli, "get_agent_name", return_value=caller or "coa")):
            return runner.invoke(cli.cli, [str(a) for a in args])

    def answer(self, args, caller=None):
        """The JSON a command prints."""
        result = self.invoke(args, caller)
        try:
            return json.loads(result.stdout)
        except ValueError:
            self.fail(f"no JSON from {args}: {result.stdout!r} {result.stderr!r} {result.exception!r}")

    # ── the instance ──

    def sql(self, statement, params=()):
        with sqlite3.connect(self.tasks_db) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(statement, params).fetchall()
            conn.commit()
        return rows

    def add_project(self, name="Atlas", *options):
        out = self.answer(["project", "add", name, *options])
        self.assertTrue(out.get("success"), out)
        return out["project_id"], out["workspace_path"]

    def bare_project(self, name="Old one", directory="old-one"):
        """A project as it was made before the documents existed: a folder and a row."""
        path = os.path.join(self.workspace, directory)
        os.makedirs(path)
        with sqlite3.connect(self.tasks_db) as conn:
            cur = conn.execute("INSERT INTO projects (name, workspace_path) VALUES (?, ?)", (name, path))
            conn.execute(
                "INSERT INTO project_members (project_id, member_type, member_id, workspace_path, roles) "
                "VALUES (?, 'agent', 'coa', ?, 'owner')", (cur.lastrowid, path))
            return cur.lastrowid, path

    def member(self, project_id, agent, path=None, roles="contributor"):
        self.sql("INSERT INTO project_members (project_id, member_type, member_id, workspace_path, roles) "
                 "VALUES (?, 'agent', ?, ?, ?)", (project_id, agent, path, roles))

    def task(self, project_id, agent="coa", status="planned", due="+1 day", title="Do it"):
        with sqlite3.connect(self.tasks_db) as conn:
            cur = conn.execute(
                "INSERT INTO tasks (title, project_id, status, assigned_to, due_date) "
                "VALUES (?, ?, ?, ?, datetime('now', ?))", (title, project_id, status, agent, due))
            return cur.lastrowid

    @staticmethod
    def read(path):
        with open(path, encoding="utf-8") as handle:
            return handle.read()

    @staticmethod
    def put(path, text):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
