"""
Agent reader — read-only composite access to agents.db and cycles.db.
Provides data for the Agents Panel and Footer Stats.
"""

import os
import sys
_CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _CORE_INFRA not in sys.path:
    sys.path.insert(0, _CORE_INFRA)
import agent_paths  # noqa: E402
import db_connect  # noqa: E402

import sqlite3
from typing import Optional

class AgentReader:
    def __init__(self, agents_db_path: str, cycles_db_path: str, messages_db_path: str = "", tasks_db_path: str = ""):
        self.agents_db_path = agents_db_path
        self.cycles_db_path = cycles_db_path
        self.messages_db_path = messages_db_path
        self.tasks_db_path = tasks_db_path

    def _query_agents(self, sql: str, params: tuple = ()) -> list[dict]:
        try:
            conn = db_connect.connect_compat(
                f"file:{self.agents_db_path}?mode=ro",
                uri=True,
                timeout=2,
            )
            conn.row_factory = sqlite3.Row
            cursor = conn.execute(sql, params)
            rows = [dict(row) for row in cursor.fetchall()]
            conn.close()
            return rows
        except Exception:
            return []

    def _query_cycles(self, sql: str, params: tuple = ()) -> list[dict]:
        try:
            conn = db_connect.connect_compat(
                f"file:{self.cycles_db_path}?mode=ro",
                uri=True,
                timeout=2,
            )
            conn.row_factory = sqlite3.Row
            cursor = conn.execute(sql, params)
            rows = [dict(row) for row in cursor.fetchall()]
            conn.close()
            return rows
        except Exception:
            return []

    def _query_messages(self, sql: str, params: tuple = ()) -> list[dict]:
        if not self.messages_db_path: return []
        try:
            conn = db_connect.connect_compat(
                f"file:{self.messages_db_path}?mode=ro",
                uri=True,
                timeout=2,
            )
            conn.row_factory = sqlite3.Row
            cursor = conn.execute(sql, params)
            rows = [dict(row) for row in cursor.fetchall()]
            conn.close()
            return rows
        except Exception:
            return []

    def _query_tasks(self, sql: str, params: tuple = ()) -> list[dict]:
        if not self.tasks_db_path: return []
        try:
            conn = db_connect.connect_compat(
                f"file:{self.tasks_db_path}?mode=ro",
                uri=True,
                timeout=2,
            )
            conn.row_factory = sqlite3.Row
            cursor = conn.execute(sql, params)
            rows = [dict(row) for row in cursor.fetchall()]
            conn.close()
            return rows
        except Exception:
            return []

    def _get_sub_account_id(self, agent_name: str) -> str:
        import os, json
        try:
            path = agent_paths.config_file(agent_name)
        except ValueError:
            return ""
        if os.path.exists(path):
            try:
                with open(path, 'r') as f:
                    data = json.load(f)
                    return data.get("versavoice", {}).get("sub_account_id", "")
            except Exception:
                pass
        return ""

    def build_uid_to_agent_map(self) -> dict[str, str]:
        """Build sub_account_id → agent_name lookup from all registered agents.
        Also maps agent_name → agent_name for internal message resolution."""
        agents = self.get_all_agents()
        uid_map = {}
        for agent in agents:
            name = agent.get("name", "")
            if name:
                # Map agent name to itself (for internal messages)
                uid_map[name] = name
                # Map VV sub_account_id to agent name (for VV messages)
                sub_id = self._get_sub_account_id(name)
                if sub_id:
                    uid_map[sub_id] = name
        return uid_map

    def get_agent_sub_account_uids(self) -> set[str]:
        """Return all VersaVoice sub_account_id values for registered agents."""
        uids: set[str] = set()
        for agent in self.get_all_agents():
            name = agent.get("name", "")
            if not name:
                continue
            sub_id = self._get_sub_account_id(name)
            if sub_id:
                uids.add(sub_id)
        return uids

    def get_active_agents(self) -> list[dict]:
        """Get active agents from agents.db."""
        return self._enrich_agent_table_fields(self._query_agents("SELECT * FROM v_active_agents"))

    def get_all_agents(self) -> list[dict]:
        """Get full registry from agents.db."""
        return self._enrich_agent_table_fields(self._query_agents("SELECT * FROM v_agent_registry"))

    def _enrich_agent_table_fields(self, agents: list[dict]) -> list[dict]:
        """Merge authoritative agents-table flags when views are stale."""
        if not agents or not self.agents_db_path:
            return agents
        try:
            conn = db_connect.connect_compat(self.agents_db_path, timeout=5)
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                """SELECT name, tool_output_token_budget, model_routing_enabled FROM agents"""
            ).fetchall()
            conn.close()
            by_name = {r["name"]: dict(r) for r in rows}
            for agent in agents:
                src = by_name.get(agent.get("name"))
                if not src:
                    continue
                for key in ("tool_output_token_budget", "model_routing_enabled"):
                    if src.get(key) is not None:
                        agent[key] = src[key]
        except Exception:
            pass
        return agents

    def update_agent_field(self, agent_name: str, field: str, value) -> bool:
        """Update a mutable field on an agent record."""
        allowed = {"timeout_minutes", "runaway_threshold", "runaway_size_threshold",
                   "inactive", "can_message_connections", "model", "context_injection_mode",
                   "status", "status_message", "token_budget",
                   "max_session_turns", "tool_output_token_budget",
                   "session_retention_enabled", "session_retention_max_age",
                   "session_retention_max_count", "anchor_style", "triage_model",
                   "num_ctx", "temperature", "reasoning_effort", "reasoning_max_tokens",
                   "model_params_extra", "conversation_depth", "resume_enabled",
                   "resume_max_messages", "skill_injection_mode", "browser_enabled",
                   "model_routing_enabled"}
        if field not in allowed:
            return False
        try:
            conn = db_connect.connect_compat(self.agents_db_path, timeout=5)
            old_model = None
            if field == "model":
                row = conn.execute("SELECT model FROM agents WHERE name = ?", (agent_name,)).fetchone()
                old_model = (row[0] or "") if row else ""
            conn.execute(
                f"UPDATE agents SET {field} = ?, updated_at = datetime('now') WHERE name = ?",
                (value, agent_name)
            )
            conn.commit()
            conn.close()
            if field == "model":
                # Every model assignment is recorded (state_coa_first_login.md §11, COA-MDL-04).
                try:
                    import model_change_log
                    model_change_log.note(agent_name, old_model or "", value or "", "agitop agent settings")
                except Exception:
                    pass
            return True
        except Exception:
            return False

    def set_planned_hours(self, agent_name: str, days_text, time_text, greeting: bool) -> str:
        """Store an agent's planned hours as typed (state_live_chat.md P10).

        Both fields empty ends them. Returns "" when stored or unchanged, else
        what to tell the person. An unchanged setting is not written, so the
        day already handled stays handled.
        """
        import planned_hours
        days, clock, problem = planned_hours.check(days_text, time_text)
        if problem:
            return problem
        try:
            conn = db_connect.connect_compat(self.agents_db_path, timeout=5)
            try:
                row = conn.execute(
                    "SELECT ready_days, ready_time, ready_greeting FROM agents WHERE name = ?",
                    (agent_name,)).fetchone()
                if row is None:
                    return f"Agent '{agent_name}' not found."
                held = (planned_hours.stored_days(row[0]), row[1] or "", row[2] != 0)
                if held != (days, clock, bool(greeting)):
                    planned_hours.store(conn, agent_name, days, clock, bool(greeting))
                    conn.commit()
            finally:
                conn.close()
        except Exception:
            return "Planned hours could not be saved — check DB permissions."
        return ""

    def list_frames(self, agent_name: str, text: str = "") -> list:
        """Compaction frames for one agent. Empty when the table is not there yet."""
        query = (
            "SELECT id, frame_start, frame_end, status, summary, thread_id "
            "FROM frames WHERE agent_name = ?"
        )
        args: tuple = (agent_name,)
        if text:
            query += " AND summary LIKE ?"
            args = (agent_name, f"%{text}%")
        query += " ORDER BY id"
        try:
            conn = db_connect.connect_compat(self.cycles_db_path, timeout=5)
            conn.row_factory = sqlite3.Row
            rows = [dict(r) for r in conn.execute(query, args).fetchall()]
            conn.close()
            return rows
        except Exception:
            return []

    def delete_frames(self, agent_name: str, thread_id: str = "") -> Optional[int]:
        """Delete an agent's frames of every status: one thread, or all when blank.

        Called when the PU drains a thread (state_spawn_context.md §1.8 rule 6).
        Returns the number deleted, 0 when there is no frames table, None on failure.
        """
        query = "DELETE FROM frames WHERE agent_name = ?"
        args: tuple = (agent_name,)
        if thread_id:
            query += " AND thread_id = ?"
            args = (agent_name, thread_id)
        try:
            conn = db_connect.connect_compat(self.cycles_db_path, timeout=5)
            try:
                deleted = conn.execute(query, args).rowcount
                conn.commit()
            except sqlite3.OperationalError as e:
                if "no such table" not in str(e):
                    raise
                deleted = 0
            finally:
                conn.close()
            return deleted
        except Exception:
            return None

    def get_last_cycle(self, agent_name: str = "") -> Optional[dict]:
        """Get the most recent cycle from cycles.db, optionally filtered by agent."""
        if agent_name:
            rows = self._query_cycles(
                "SELECT id, started_at, ended_at, exit_code, summary, "
                "messages_sent, messages_recv, tasks_done, "
                "COALESCE(tokens_input, 0) as tokens_input, "
                "COALESCE(tokens_output, 0) as tokens_output, "
                "COALESCE(tokens_thinking, 0) as tokens_thinking, "
                "COALESCE(tokens_cached, 0) as tokens_cached, "
                "COALESCE(tokens_total, 0) as tokens_total, "
                "json_output_path "
                "FROM cycles WHERE id GLOB ? ORDER BY started_at DESC LIMIT 1",
                (f"{agent_name}-[0-9]*",)
            )
        else:
            rows = self._query_cycles(
                "SELECT id, started_at, ended_at, exit_code, summary, "
                "messages_sent, messages_recv, tasks_done, "
                "COALESCE(tokens_input, 0) as tokens_input, "
                "COALESCE(tokens_output, 0) as tokens_output, "
                "COALESCE(tokens_thinking, 0) as tokens_thinking, "
                "COALESCE(tokens_cached, 0) as tokens_cached, "
                "COALESCE(tokens_total, 0) as tokens_total, "
                "json_output_path "
                "FROM cycles ORDER BY started_at DESC LIMIT 1"
            )
        return rows[0] if rows else None

    def get_agent_lifetime_stats(self, agent_name: str) -> dict:
        """Compose genuine lifetime metrics from the isolated data lakes."""
        stats = {"sent": 0, "received": 0, "tasks_done": 0}
        
        # Resolve identity mapping automatically
        sub_account_id = self._get_sub_account_id(agent_name)
        
        if self.messages_db_path and sub_account_id:
            s_rows = self._query_messages("SELECT COUNT(id) as c FROM messages WHERE direction='sent' AND from_user_id=?", (sub_account_id,))
            if s_rows: stats["sent"] = s_rows[0]["c"]
            
            r_rows = self._query_messages("SELECT COUNT(id) as c FROM messages WHERE direction='received' AND to_user_id=?", (sub_account_id,))
            if r_rows: stats["received"] = r_rows[0]["c"]

        if self.tasks_db_path:
            t_rows = self._query_tasks(
                "SELECT COUNT(id) as c FROM tasks WHERE status='done' AND assigned_to=?",
                (agent_name,)
            )
            if t_rows: stats["tasks_done"] = t_rows[0]["c"]
            
        return stats

    def get_monthly_token_totals(self) -> dict:
        """Get token totals for the current calendar month from cycles.db."""
        rows = self._query_cycles(
            "SELECT "
            "COALESCE(SUM(tokens_input), 0) as input, "
            "COALESCE(SUM(tokens_output), 0) as output, "
            "COALESCE(SUM(tokens_thinking), 0) as thinking, "
            "COALESCE(SUM(tokens_cached), 0) as cached, "
            "COALESCE(SUM(tokens_total), 0) as total "
            "FROM cycles "
            "WHERE started_at >= datetime(strftime('%Y-%m-01', 'now', 'localtime'), 'utc')"
        )
        return rows[0] if rows else {"input": 0, "output": 0, "thinking": 0, "cached": 0, "total": 0}

    def get_agent_monthly_tokens(self, agent_name: str) -> int:
        """Get total tokens for a specific agent in the current month."""
        rows = self._query_cycles(
            "SELECT COALESCE(SUM(tokens_total), 0) as total "
            "FROM cycles "
            "WHERE id GLOB ? AND started_at >= datetime(strftime('%Y-%m-01', 'now', 'localtime'), 'utc')",
            (f"{agent_name}-[0-9]*",)
        )
        return rows[0]["total"] if rows else 0

    def reset_monthly_cycles(self) -> bool:
        """Delete all cycle records in the current month. Returns True on success."""
        try:
            conn = db_connect.connect_compat(self.cycles_db_path, timeout=5)
            conn.execute(
                "DELETE FROM cycles WHERE started_at >= datetime(strftime('%Y-%m-01', 'now', 'localtime'), 'utc')"
            )
            conn.commit()
            conn.execute("VACUUM")
            conn.close()
            return True
        except Exception:
            return False

    def drain_all_cycles(self) -> bool:
        """Delete ALL cycle records (full history drain). Returns True on success."""
        try:
            conn = db_connect.connect_compat(self.cycles_db_path, timeout=5)
            conn.execute("DELETE FROM cycles")
            conn.commit()
            conn.execute("VACUUM")
            conn.close()
            return True
        except Exception:
            return False

    def delete_agent_cycles(self, agent_name: str, keep_running: bool = True) -> Optional[int]:
        """Delete one agent's cycle rows (state_spawn_context.md §1.5 rule 5).

        ``GLOB '<agent>-[0-9]*'`` so `web` never matches `web-dev`. With
        ``keep_running`` the newest open row stays when the agent's status is
        `active`: that row belongs to the cycle running now. Frames are not
        touched. Returns the number deleted, None on failure.
        """
        pattern = f"{agent_name}-[0-9]*"
        try:
            keep = None
            if keep_running:
                aconn = db_connect.connect_compat(f"file:{self.agents_db_path}?mode=ro", uri=True, timeout=5)
                try:
                    row = aconn.execute("SELECT status FROM agents WHERE name = ?", (agent_name,)).fetchone()
                finally:
                    aconn.close()
                running = bool(row) and (row[0] or "") == "active"
            else:
                running = False
            conn = db_connect.connect_compat(self.cycles_db_path, timeout=5)
            try:
                if running:
                    found = conn.execute(
                        "SELECT id FROM cycles WHERE id GLOB ? AND ended_at IS NULL "
                        "ORDER BY started_at DESC, id DESC LIMIT 1", (pattern,),
                    ).fetchone()
                    keep = found[0] if found else None
                if keep:
                    deleted = conn.execute(
                        "DELETE FROM cycles WHERE id GLOB ? AND id != ?", (pattern, keep),
                    ).rowcount
                else:
                    deleted = conn.execute("DELETE FROM cycles WHERE id GLOB ?", (pattern,)).rowcount
                conn.commit()
                conn.execute("VACUUM")
            finally:
                conn.close()
            return deleted
        except Exception:
            return None

    def get_total_cycles_count(self) -> int:
        """Count total executions historically."""
        rows = self._query_cycles("SELECT COUNT(id) as count FROM cycles")
        return rows[0]["count"] if rows else 0

    def get_agent_cycles_count(self, agent_name: str) -> int:
        """Count total executions historically for a specific agent."""
        rows = self._query_cycles("SELECT COUNT(id) as count FROM cycles WHERE id GLOB ?", (f"{agent_name}-[0-9]*",))
        return rows[0]["count"] if rows else 0

    def get_recent_cycle_summaries(self, agent_name: str, limit: int = 8) -> list[str]:
        """Get chronological summaries of recent cycles for context injection.

        Timestamps are rendered in the system's local timezone so they agree
        with the "System time" stated in CYCLE PARAMETERS (stored values are
        UTC). Consecutive identical summaries — the signature of a respawn
        loop — are collapsed into a single entry annotated with a repeat
        count, keeping the loop signal without wasting prompt tokens.
        Each line names what woke that cycle: ``ts [woke: reason]: summary``.
        """
        # Over-fetch so duplicate collapsing can still yield `limit` entries
        rows = self._query_cycles(
            "SELECT summary, wake_reason, ts FROM ("
            "  SELECT COALESCE(summary, '(no summary)') AS summary, wake_reason, "
            "         datetime(started_at, 'localtime') AS ts, started_at "
            "  FROM cycles WHERE id GLOB ? ORDER BY started_at DESC LIMIT ?"
            ") ORDER BY started_at ASC",
            (f"{agent_name}-[0-9]*", limit * 3)
        )
        collapsed: list[list] = []  # [ts, summary, reason, count]
        for r in rows:
            reason = r["wake_reason"] or ""
            if collapsed and collapsed[-1][1] == r["summary"] and collapsed[-1][2] == reason:
                collapsed[-1][0] = r["ts"]  # keep the most recent timestamp
                collapsed[-1][3] += 1
            else:
                collapsed.append([r["ts"], r["summary"], reason, 1])
        collapsed = collapsed[-limit:]
        return [
            f"{ts}" + (f" [woke: {reason}]" if reason else "") + f": {summary}"
            + (f" (repeated ×{count})" if count > 1 else "")
            for ts, summary, reason, count in collapsed
        ]

    # Summary Lifeline writes on a row the agent did not close (state_spawn_context.md §1.5).
    LIFELINE_CLOSE_NOTES = {
        "ok": "[Lifeline] The cycle ended without `cycle end`. No summary was written.",
        "timeout": "[Lifeline] Stopped at the time limit before the cycle was closed. No summary was written.",
        "runaway": "[Lifeline] Halted by the runaway monitor. No summary was written.",
        "step_limit": "[Lifeline] Step budget reached before the cycle was closed. No summary was written.",
        "crash": "[Lifeline] The cycle stopped on an error before it was closed. No summary was written.",
        "stall": "[Lifeline] Stopped by the stall timer: no model reply within the stall limit. No summary was written.",
        "loop": "[Lifeline] Stopped: the same tool call was repeated. No summary was written.",
        "shutdown": "[Lifeline] Stopped because the computer was shut down. No summary was written.",
    }

    # Summary on a row Lifeline closes for a cut cycle (state_host_services.md §1.6.3).
    CUT_EXIT_MACHINE_OFF = 98
    CUT_EXIT_LIFELINE_STOPPED = 96
    LIFELINE_CUT_NOTES = {
        98: "[Lifeline] The computer went off while this cycle was running. No summary was written.",
        96: "[Lifeline] Lifeline was stopped while this cycle was running. No summary was written.",
    }

    def close_cut_cycle(self, cycle_id: str, ended_epoch: int, exit_code: int) -> str:
        """Close the row of a cycle that was cut off (no end was ever recorded).

        Returns "closed" (the row was open: end time, exit code and a note are
        written), "already_ended" (the agent had closed it; nothing is changed),
        "missing" (no such row) or "error".
        """
        try:
            conn = db_connect.connect_compat(self.cycles_db_path, timeout=5)
            row = conn.execute("SELECT ended_at FROM cycles WHERE id=?", (cycle_id,)).fetchone()
            if row is None:
                conn.close()
                return "missing"
            if row[0]:
                conn.close()
                return "already_ended"
            note = self.LIFELINE_CUT_NOTES.get(exit_code, self.LIFELINE_CUT_NOTES[self.CUT_EXIT_LIFELINE_STOPPED])
            conn.execute(
                """UPDATE cycles SET ended_at=datetime(?, 'unixepoch'), exit_code=?,
                   summary=CASE WHEN summary IS NULL OR TRIM(summary)='' THEN ? ELSE summary END
                   WHERE id=? AND ended_at IS NULL""",
                (int(ended_epoch), int(exit_code), note, cycle_id),
            )
            conn.commit()
            conn.close()
            return "closed"
        except Exception:
            return "error"

    def update_last_cycle_tokens(self, agent_name: str, t_in: int, t_out: int, t_think: int, t_total: int, exit_code: int = None, t_cached: int = 0, session_path: str = None, cycle_id: str = None, outcome: str = None) -> bool:
        """Record tokens and exit code on one cycle row.

        ``cycle_id``: the spawn's own row. Without it, the agent's newest row.
        ``outcome``: Lifeline's outcome. When given and the row is still open,
        the row is closed; an empty summary becomes a Lifeline note.
        """
        try:
            conn = db_connect.connect_compat(self.cycles_db_path, timeout=5)
            conn.row_factory = sqlite3.Row
            row = None
            if cycle_id:
                row = conn.execute(
                    "SELECT id, execution_model FROM cycles WHERE id=?", (cycle_id,)
                ).fetchone()
            if row is None:
                row = conn.execute(
                    "SELECT id, execution_model FROM cycles WHERE id GLOB ? ORDER BY started_at DESC LIMIT 1",
                    (f"{agent_name}-[0-9]*",)
                ).fetchone()
            if row:
                cycle_id = row["id"]
                execution_model = row["execution_model"] or ""
                cost_usd = None
                pricing_source = None
                if execution_model:
                    try:
                        import sys as _sys
                        _lib = "/usr/local/lib/versa-agi"
                        if _lib not in _sys.path:
                            _sys.path.insert(0, _lib)
                        from model_catalog import estimate_cycle_cost_usd
                        cost_usd, pricing_source = estimate_cycle_cost_usd(
                            execution_model, t_in, t_out, tokens_thinking=t_think, tokens_cached=t_cached,
                        )
                    except Exception:
                        pass
                if exit_code is not None:
                    conn.execute(
                        """UPDATE cycles SET tokens_input=?, tokens_output=?, tokens_thinking=?,
                           tokens_cached=?, tokens_total=?, exit_code=?, json_output_path=?,
                           cost_usd_estimated=?, pricing_source=? WHERE id=?""",
                        (t_in, t_out, t_think, t_cached, t_total, exit_code, session_path,
                         cost_usd, pricing_source, cycle_id)
                    )
                else:
                    conn.execute(
                        """UPDATE cycles SET tokens_input=?, tokens_output=?, tokens_thinking=?,
                           tokens_cached=?, tokens_total=?, json_output_path=?,
                           cost_usd_estimated=?, pricing_source=? WHERE id=?""",
                        (t_in, t_out, t_think, t_cached, t_total, session_path,
                         cost_usd, pricing_source, cycle_id)
                    )
                if outcome:
                    note = self.LIFELINE_CLOSE_NOTES.get(outcome, self.LIFELINE_CLOSE_NOTES["crash"])
                    conn.execute(
                        """UPDATE cycles SET ended_at=datetime('now'),
                           summary=CASE WHEN summary IS NULL OR TRIM(summary)='' THEN ? ELSE summary END
                           WHERE id=? AND ended_at IS NULL""",
                        (note, cycle_id)
                    )
                conn.commit()
            conn.close()
            return True
        except Exception:
            return False
