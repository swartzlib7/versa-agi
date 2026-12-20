"""A temp instance for the tests of decisions and tasks: the three real schemas, COA and two subagents.

Not a test module. The databases are made by the product's own schema
scripts, so a test fails when a command and a schema stop fitting.
"""

from __future__ import annotations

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


@unittest.skipIf(cli is None, "click not installed in this interpreter")
class DecisionCase(unittest.TestCase):
    # name, status, inactive, protected
    AGENTS = (
        ("coa", "idle", 0, 1),
        ("watchdog", None, 0, 1),
        ("iris", "idle", 0, 0),
        ("otto", "idle", 0, 0),
    )

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = self._tmp.name
        self.tasks_db = os.path.join(tmp, "tasks.db")
        self.agents_db = os.path.join(tmp, "agents.db")
        self.messages_db = os.path.join(tmp, "messages.db")
        for script, path in (("init_tasks_db.sh", self.tasks_db),
                             ("init_agents_db.sh", self.agents_db),
                             ("init_messages_db.sh", self.messages_db)):
            subprocess.run(["bash", os.path.join(SCRIPTS, script), path], check=True, capture_output=True)
        with sqlite3.connect(self.agents_db) as conn:
            conn.execute("DELETE FROM agents")
            for name, status, inactive, protected in self.AGENTS:
                conn.execute(
                    "INSERT INTO agents (name, os_user, workspace, role, status, inactive, protected) "
                    "VALUES (?, ?, ?, 'Developer', ?, ?, ?)",
                    (name, name if protected else f"agi-{name}", os.path.join(tmp, name),
                     status, inactive, protected))
        with sqlite3.connect(self.tasks_db) as conn:
            conn.execute("INSERT INTO projects (name, workspace_path) VALUES ('General', ?)",
                         (os.path.join(tmp, "General"),))
        for patcher in (
            mock.patch.object(cli, "tasks_db", self.tasks_db),
            mock.patch.object(cli, "agents_db", self.agents_db),
            mock.patch.object(cli, "messages_db", self.messages_db),
            mock.patch.object(cli, "tasks_reader", TasksReader(self.tasks_db)),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    # ── running agictl ──

    def invoke(self, args, caller=None):
        """Run an agictl command. caller None is the system or the Primary User."""
        env = dict(os.environ)
        for key in ("AGICTL_AGENT_USER", "VERSA_AGENT_NAME", "AGICTL_CONFIG"):
            env.pop(key, None)
        env["AGICTL_AGENTS_DB"] = self.agents_db
        if caller:
            env.update({"AGICTL_AGENT_USER": "coa" if caller == "coa" else f"agi-{caller}",
                        "VERSA_AGENT_NAME": caller})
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

    def _rows(self, path, statement, params):
        with sqlite3.connect(path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(statement, params).fetchall()
            conn.commit()
        return rows

    def tasks(self, statement, params=()):
        return self._rows(self.tasks_db, statement, params)

    def agents(self, statement, params=()):
        return self._rows(self.agents_db, statement, params)

    def inbox(self, agent):
        """The notices from Lifeline that wait in an agent's inbox, oldest first."""
        return [row["text"] for row in self._rows(
            self.messages_db,
            "SELECT text FROM messages WHERE direction='received' AND from_user_id='lifeline' "
            "AND to_user_id=? AND status='unprocessed' AND channel='internal' ORDER BY id", (agent,))]

    def set_agent(self, name, status, inactive):
        self.agents("UPDATE agents SET status=?, inactive=? WHERE name=?", (status, inactive, name))
