"""Planned hours: the days and the time at which an agent is awake and listening.

state_live_chat.md P10 "Planned hours: the design" (LCH-42 to LCH-44):

- the setting is days of the week, one local time of day and a greeting on or off;
- the wake is due from 5 minutes before the planned time until the chat
  listening time after it, once a day;
- an agent whose cycle ran through the planned time is not woken again;
- nothing is due while Live Chat is off;
- COA or the Primary User sets it; Lifeline asks whether a wake is due.
"""

from __future__ import annotations

import os
import sqlite3
import sys
import unittest
from datetime import datetime
from unittest import mock

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import planned_hours  # noqa: E402
from decision_case import DecisionCase, cli  # noqa: E402

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri"]
# 2026-03-02 is a Monday; 2026-03-07 a Saturday.
MON = (2026, 3, 2)
SAT = (2026, 3, 7)


def at(day, hour, minute, second=0):
    return datetime(day[0], day[1], day[2], hour, minute, second)


class TestDays(unittest.TestCase):
    def test_a_range(self):
        self.assertEqual(planned_hours.parse_days("mon-fri"), (WEEKDAYS, ""))
        self.assertEqual(planned_hours.parse_days("Monday - Friday"), (WEEKDAYS, ""))

    def test_a_list_comes_back_in_week_order(self):
        self.assertEqual(planned_hours.parse_days("fri, mon,wed"), (["mon", "wed", "fri"], ""))

    def test_a_range_may_run_over_the_weekend(self):
        self.assertEqual(planned_hours.parse_days("sat-mon"), (["mon", "sat", "sun"], ""))

    def test_the_group_words(self):
        self.assertEqual(planned_hours.parse_days("weekdays")[0], WEEKDAYS)
        self.assertEqual(planned_hours.parse_days("weekend")[0], ["sat", "sun"])
        self.assertEqual(planned_hours.parse_days("daily")[0], list(planned_hours.DAYS))
        self.assertEqual(planned_hours.parse_days("weekdays,sat")[0], WEEKDAYS + ["sat"])

    def test_a_word_that_is_no_day_is_refused_and_named(self):
        days, problem = planned_hours.parse_days("mon,funday")
        self.assertEqual(days, [])
        self.assertIn('"funday" is not a day', problem)
        days, problem = planned_hours.parse_days("mon-someday")
        self.assertEqual(days, [])
        self.assertIn("not a range of days", problem)

    def test_nothing_given_is_refused(self):
        self.assertEqual(planned_hours.parse_days("")[0], [])
        self.assertTrue(planned_hours.parse_days(None)[1])

    def test_a_stored_value_is_read_back(self):
        self.assertEqual(planned_hours.stored_days("mon,tue,wed,thu,fri"), WEEKDAYS)
        self.assertEqual(planned_hours.stored_days(None), [])
        self.assertEqual(planned_hours.stored_days("fri,xyz,mon"), ["mon", "fri"])


class TestTime(unittest.TestCase):
    def test_a_time_on_the_24_hour_clock(self):
        self.assertEqual(planned_hours.parse_time("07:00"), ("07:00", ""))
        self.assertEqual(planned_hours.parse_time("7:05"), ("07:05", ""))
        self.assertEqual(planned_hours.parse_time(" 17:30 "), ("17:30", ""))
        self.assertEqual(planned_hours.parse_time("0:00"), ("00:00", ""))

    def test_anything_else_is_refused(self):
        for bad in ("7", "7am", "24:00", "12:60", "07.00", "", None, "07:0"):
            clock, problem = planned_hours.parse_time(bad)
            self.assertEqual(clock, "", bad)
            self.assertIn("24-hour clock", problem)


class TestWords(unittest.TestCase):
    def test_days_are_said_the_short_way(self):
        self.assertEqual(planned_hours.show_days(WEEKDAYS), "Mon to Fri")
        self.assertEqual(planned_hours.show_days(["mon", "wed", "fri"]), "Mon, Wed and Fri")
        self.assertEqual(planned_hours.show_days(["sat", "sun"]), "Sat and Sun")
        self.assertEqual(planned_hours.show_days(["tue"]), "Tue")
        self.assertEqual(planned_hours.show_days(list(planned_hours.DAYS)), "every day")
        self.assertEqual(planned_hours.show_days([]), "")

    def test_the_setting_in_one_line(self):
        self.assertEqual(planned_hours.describe(WEEKDAYS, "07:00", True),
                         "Awake from 07:00 on Mon to Fri, with a greeting to the Primary User.")
        self.assertEqual(planned_hours.describe(["sat"], "09:30", False),
                         "Awake from 09:30 on Sat, with no greeting.")
        self.assertEqual(planned_hours.describe([], "", True), "No planned hours.")
        self.assertEqual(planned_hours.describe(WEEKDAYS, "", True), "No planned hours.")


class TestTypedSetting(unittest.TestCase):
    """What agitop's two fields hold, and what it does with them."""

    def test_days_are_shown_the_way_they_are_typed(self):
        self.assertEqual(planned_hours.entry_days(WEEKDAYS), "mon-fri")
        self.assertEqual(planned_hours.entry_days(["mon", "wed", "fri"]), "mon,wed,fri")
        self.assertEqual(planned_hours.entry_days(["sat", "sun"]), "sat,sun")
        self.assertEqual(planned_hours.entry_days(list(planned_hours.DAYS)), "daily")
        self.assertEqual(planned_hours.entry_days([]), "")

    def test_what_is_shown_reads_back_as_the_same_days(self):
        for days in (WEEKDAYS, ["mon", "wed", "fri"], ["sat", "sun"], list(planned_hours.DAYS), ["tue"]):
            self.assertEqual(planned_hours.parse_days(planned_hours.entry_days(days)), (days, ""))

    def test_a_whole_setting(self):
        self.assertEqual(planned_hours.check("mon-fri", "7:00"), (WEEKDAYS, "07:00", ""))

    def test_both_empty_is_no_planned_hours(self):
        self.assertEqual(planned_hours.check("", "  "), ([], "", ""))
        self.assertEqual(planned_hours.check(None, None), ([], "", ""))

    def test_one_without_the_other_is_refused(self):
        self.assertIn("need both", planned_hours.check("mon-fri", "")[2])
        self.assertIn("need both", planned_hours.check("", "07:00")[2])

    def test_a_wrong_part_is_refused(self):
        self.assertIn("is not a day", planned_hours.check("funday", "07:00")[2])
        self.assertIn("24-hour clock", planned_hours.check("mon", "7am")[2])


class TestDue(unittest.TestCase):
    def due(self, now, days=WEEKDAYS, time_of_day="07:00", last_day="", minutes=30, last_end=None):
        return planned_hours.due(days, time_of_day, last_day, minutes, now, last_end)

    def test_not_yet_six_minutes_before(self):
        self.assertIsNone(self.due(at(MON, 6, 54)))

    def test_due_from_five_minutes_before(self):
        found = self.due(at(MON, 6, 55))
        self.assertIsNotNone(found)
        self.assertEqual(found.day, "2026-03-02")
        self.assertEqual(found.time_of_day, "07:00")
        self.assertEqual(found.planned_epoch, int(at(MON, 7, 0).timestamp()))
        self.assertFalse(found.awake_already)

    def test_the_lead_is_five_minutes(self):
        self.assertEqual(planned_hours.LEAD_SECONDS, 300)

    def test_a_machine_that_comes_back_inside_the_listening_time_still_wakes_it(self):
        self.assertIsNotNone(self.due(at(MON, 7, 29)))

    def test_later_than_the_listening_time_the_day_is_skipped(self):
        self.assertIsNone(self.due(at(MON, 7, 30)))
        self.assertIsNone(self.due(at(MON, 12, 0)))
        self.assertIsNotNone(self.due(at(MON, 7, 44), minutes=45))

    def test_once_a_day(self):
        self.assertIsNone(self.due(at(MON, 6, 56), last_day="2026-03-02"))
        self.assertIsNotNone(self.due(at(MON, 6, 56), last_day="2026-03-01"))

    def test_not_on_a_day_that_was_not_chosen(self):
        self.assertIsNone(self.due(at(SAT, 7, 0)))
        self.assertIsNotNone(self.due(at(SAT, 7, 0), days=["sat"]))

    def test_nothing_is_due_while_live_chat_is_off(self):
        self.assertIsNone(self.due(at(MON, 7, 0), minutes=0))

    def test_nothing_is_due_without_days_or_a_time(self):
        self.assertIsNone(self.due(at(MON, 7, 0), days=[]))
        self.assertIsNone(self.due(at(MON, 7, 0), time_of_day=""))
        self.assertIsNone(self.due(at(MON, 7, 0), time_of_day="25:00"))

    def test_a_time_just_after_midnight_is_woken_the_evening_before(self):
        # Sunday 23:57 for Monday 00:02.
        found = self.due(datetime(2026, 3, 1, 23, 57), time_of_day="00:02")
        self.assertIsNotNone(found)
        self.assertEqual(found.day, "2026-03-02")
        # Friday 23:57: Saturday is not chosen.
        self.assertIsNone(self.due(datetime(2026, 3, 6, 23, 57), time_of_day="00:02"))

    def test_a_cycle_that_ran_through_the_planned_time_means_awake_already(self):
        ended = at(MON, 7, 10).timestamp()
        found = self.due(at(MON, 7, 11), last_end=ended)
        self.assertTrue(found.awake_already)

    def test_a_cycle_that_ended_before_the_planned_time_does_not(self):
        ended = at(MON, 6, 58).timestamp()
        self.assertFalse(self.due(at(MON, 6, 59), last_end=ended).awake_already)
        self.assertFalse(self.due(at(MON, 6, 59), last_end=None).awake_already)


@unittest.skipIf(cli is None, "click not installed in this interpreter")
class TestSetHours(DecisionCase):
    def setUp(self):
        super().setUp()
        self.minutes = 30
        patcher = mock.patch.object(cli, "_listen_minutes_setting", lambda: self.minutes)
        patcher.start()
        self.addCleanup(patcher.stop)

    def stored(self, name):
        row = self.agents("SELECT ready_days, ready_time, ready_greeting, ready_last FROM agents WHERE name=?",
                          (name,))[0]
        return tuple(row)

    def test_an_agent_starts_with_no_planned_hours(self):
        self.assertEqual(self.stored("iris"), (None, None, 1, None))

    def test_the_primary_user_sets_them(self):
        answer = self.answer(["agent", "set-hours", "iris", "--days", "mon-fri", "--time", "7:00"])
        self.assertTrue(answer["success"], answer)
        self.assertEqual(answer["days"], WEEKDAYS)
        self.assertEqual(answer["time"], "07:00")
        self.assertTrue(answer["greeting"])
        self.assertEqual(answer["planned_hours"],
                         "Awake from 07:00 on Mon to Fri, with a greeting to the Primary User.")
        self.assertIn("5 minutes before 07:00", answer["applies"])
        self.assertIn("30 minutes", answer["applies"])
        self.assertEqual(self.stored("iris"), ("mon,tue,wed,thu,fri", "07:00", 1, None))

    def test_coa_sets_them(self):
        answer = self.answer(["agent", "set-hours", "coa", "--days", "daily", "--time", "08:30",
                              "--greeting", "off"], caller="coa")
        self.assertTrue(answer["success"], answer)
        self.assertEqual(self.stored("coa"), ("mon,tue,wed,thu,fri,sat,sun", "08:30", 0, None))

    def test_a_subagent_is_refused(self):
        result = self.invoke(["agent", "set-hours", "iris", "--days", "mon-fri", "--time", "07:00"],
                             caller="iris")
        self.assertEqual(result.exit_code, 1, result.stdout)
        self.assertIn("only COA or the Primary User can change an agent's planned hours", result.stdout)
        self.assertEqual(self.stored("iris"), (None, None, 1, None))

    def test_days_without_a_time_are_refused(self):
        result = self.invoke(["agent", "set-hours", "iris", "--days", "mon-fri"])
        self.assertEqual(result.exit_code, 1, result.stdout)
        self.assertIn("need both", result.stdout)
        self.assertEqual(self.stored("iris"), (None, None, 1, None))

    def test_a_wrong_day_or_time_is_refused(self):
        result = self.invoke(["agent", "set-hours", "iris", "--days", "funday", "--time", "07:00"])
        self.assertEqual(result.exit_code, 1, result.stdout)
        self.assertIn("is not a day", result.stdout)
        result = self.invoke(["agent", "set-hours", "iris", "--days", "mon", "--time", "7am"])
        self.assertEqual(result.exit_code, 1, result.stdout)
        self.assertIn("24-hour clock", result.stdout)
        self.assertEqual(self.stored("iris"), (None, None, 1, None))

    def test_one_part_is_changed_and_the_rest_kept(self):
        self.answer(["agent", "set-hours", "iris", "--days", "mon-fri", "--time", "07:00"])
        answer = self.answer(["agent", "set-hours", "iris", "--greeting", "off"])
        self.assertTrue(answer["success"], answer)
        self.assertEqual(self.stored("iris"), ("mon,tue,wed,thu,fri", "07:00", 0, None))
        answer = self.answer(["agent", "set-hours", "iris", "--time", "06:30"])
        self.assertEqual(self.stored("iris"), ("mon,tue,wed,thu,fri", "06:30", 0, None))

    def test_a_change_counts_from_now(self):
        self.answer(["agent", "set-hours", "iris", "--days", "mon-fri", "--time", "07:00"])
        self.agents("UPDATE agents SET ready_last='2026-03-02' WHERE name='iris'")
        self.answer(["agent", "set-hours", "iris", "--time", "09:00"])
        self.assertIsNone(self.stored("iris")[3])

    def test_off_ends_them(self):
        self.answer(["agent", "set-hours", "iris", "--days", "mon-fri", "--time", "07:00"])
        answer = self.answer(["agent", "set-hours", "iris", "--off"])
        self.assertTrue(answer["success"], answer)
        self.assertEqual(answer["planned_hours"], "No planned hours.")
        self.assertNotIn("applies", answer)
        self.assertEqual(self.stored("iris")[:2], (None, None))

    def test_off_takes_no_other_option(self):
        result = self.invoke(["agent", "set-hours", "iris", "--off", "--time", "07:00"])
        self.assertEqual(result.exit_code, 1, result.stdout)

    def test_nothing_given_is_refused(self):
        result = self.invoke(["agent", "set-hours", "iris"])
        self.assertEqual(result.exit_code, 1, result.stdout)
        self.assertIn("Nothing to set", result.stdout)

    def test_an_unknown_agent_is_refused(self):
        result = self.invoke(["agent", "set-hours", "nobody", "--days", "mon", "--time", "07:00"])
        self.assertEqual(result.exit_code, 1, result.stdout)
        self.assertIn("not found", result.stdout)

    def test_the_systems_own_row_has_no_hours(self):
        result = self.invoke(["agent", "set-hours", "watchdog", "--days", "mon", "--time", "07:00"])
        self.assertEqual(result.exit_code, 1, result.stdout)
        self.assertIn("not an agent", result.stdout)
        self.assertEqual(self.stored("watchdog")[:2], (None, None))

    def test_with_live_chat_off_the_answer_says_so(self):
        self.minutes = 0
        answer = self.answer(["agent", "set-hours", "iris", "--days", "mon-fri", "--time", "07:00"])
        self.assertTrue(answer["success"], answer)
        self.assertNotIn("applies", answer)
        self.assertIn("Live Chat is off", answer["note"])

    def test_agent_show_says_what_is_set(self):
        import json
        self.answer(["agent", "set-hours", "iris", "--days", "mon,wed", "--time", "07:00"])
        shown = json.loads(self.invoke(["agent", "show", "iris"]).stdout)
        self.assertEqual(shown["planned_hours"],
                         "Awake from 07:00 on Mon and Wed, with a greeting to the Primary User.")
        shown = json.loads(self.invoke(["agent", "show", "otto"]).stdout)
        self.assertEqual(shown["planned_hours"], "No planned hours.")


@unittest.skipIf(cli is None, "click not installed in this interpreter")
class TestHoursDue(DecisionCase):
    """What Lifeline asks at each pass."""

    def setUp(self):
        super().setUp()
        self.minutes = 30
        self.now = at(MON, 6, 56)
        self.cycles_db = os.path.join(self._tmp.name, "cycles.db")
        with sqlite3.connect(self.cycles_db) as conn:
            conn.execute("CREATE TABLE cycles (id TEXT PRIMARY KEY, started_at DATETIME, ended_at DATETIME)")
        for patcher in (
            mock.patch.object(cli, "_listen_minutes_setting", lambda: self.minutes),
            mock.patch.object(cli, "cycles_db", self.cycles_db),
            mock.patch.object(planned_hours, "local_now", lambda: self.now),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.answer(["agent", "set-hours", "iris", "--days", "mon-fri", "--time", "07:00"])

    def last(self, name="iris"):
        return self.agents("SELECT ready_last FROM agents WHERE name=?", (name,))[0][0]

    def cycle_ended(self, name, when: datetime):
        from datetime import timezone
        text = when.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
        with sqlite3.connect(self.cycles_db) as conn:
            conn.execute("INSERT INTO cycles (id, started_at, ended_at) VALUES (?, ?, ?)",
                         (f"{name}-7", text, text))

    def test_a_due_wake_is_one_line_for_lifeline(self):
        result = self.invoke(["agent", "hours-due", "iris"])
        self.assertEqual(result.exit_code, 0, result.stderr)
        self.assertEqual(result.stdout.split(),
                         [str(int(at(MON, 7, 0).timestamp())), "07:00", "1", "2026-03-02"])
        self.assertIsNone(self.last())  # asking does not store the day

    def test_the_greeting_setting_is_in_the_line(self):
        self.answer(["agent", "set-hours", "iris", "--greeting", "off"])
        self.assertEqual(self.invoke(["agent", "hours-due", "iris"]).stdout.split()[2], "0")

    def test_nothing_is_printed_when_nothing_is_due(self):
        self.now = at(MON, 6, 30)
        result = self.invoke(["agent", "hours-due", "iris"])
        self.assertEqual((result.exit_code, result.stdout), (0, ""))
        self.now = at(SAT, 7, 0)
        self.assertEqual(self.invoke(["agent", "hours-due", "iris"]).stdout, "")

    def test_nothing_for_an_agent_without_planned_hours(self):
        result = self.invoke(["agent", "hours-due", "otto"])
        self.assertEqual((result.exit_code, result.stdout), (0, ""))
        result = self.invoke(["agent", "hours-due", "nobody"])
        self.assertEqual((result.exit_code, result.stdout), (0, ""))

    def test_nothing_while_live_chat_is_off(self):
        self.minutes = 0
        self.assertEqual(self.invoke(["agent", "hours-due", "iris"]).stdout, "")

    def test_the_mark_stores_the_day_and_ends_it(self):
        result = self.invoke(["agent", "hours-due", "iris", "--mark", "2026-03-02"])
        self.assertEqual((result.exit_code, result.stdout), (0, ""))
        self.assertEqual(self.last(), "2026-03-02")
        self.assertEqual(self.invoke(["agent", "hours-due", "iris"]).stdout, "")
        # The next planned day is due again.
        self.now = datetime(2026, 3, 3, 6, 56)
        self.assertEqual(self.invoke(["agent", "hours-due", "iris"]).stdout.split()[3], "2026-03-03")

    def test_the_mark_takes_a_date_only(self):
        result = self.invoke(["agent", "hours-due", "iris", "--mark", "x'; DROP TABLE agents;--"])
        self.assertEqual(result.exit_code, 1)
        self.assertIsNone(self.last())

    def test_an_agent_whose_cycle_ran_through_the_time_is_stamped_and_not_woken(self):
        self.now = at(MON, 7, 12)
        self.cycle_ended("iris", at(MON, 7, 11))
        result = self.invoke(["agent", "hours-due", "iris"])
        self.assertEqual((result.exit_code, result.stdout), (0, ""))
        self.assertEqual(self.last(), "2026-03-02")

    def test_a_cycle_that_ended_before_the_time_does_not_count(self):
        self.now = at(MON, 6, 59)
        self.cycle_ended("iris", at(MON, 6, 58))
        self.assertTrue(self.invoke(["agent", "hours-due", "iris"]).stdout)
        self.assertIsNone(self.last())

    def test_another_agents_cycle_does_not_count(self):
        self.now = at(MON, 7, 12)
        self.cycle_ended("otto", at(MON, 7, 11))
        self.assertTrue(self.invoke(["agent", "hours-due", "iris"]).stdout)

    def test_no_cycle_record_still_wakes(self):
        with mock.patch.object(cli, "cycles_db", os.path.join(self._tmp.name, "missing", "cycles.db")):
            self.assertTrue(self.invoke(["agent", "hours-due", "iris"]).stdout)

    def test_an_agent_may_not_ask_or_mark(self):
        for caller in ("iris", "coa"):
            result = self.invoke(["agent", "hours-due", "iris", "--mark", "2026-03-02"], caller=caller)
            self.assertEqual(result.exit_code, 1, caller)
        self.assertIsNone(self.last())

    def test_the_command_is_not_listed(self):
        self.assertNotIn("hours-due", self.invoke(["agent", "--help"]).stdout)
        self.assertIn("set-hours", self.invoke(["agent", "--help"]).stdout)


@unittest.skipIf(cli is None, "the fixture needs click")
class TestAgitopSave(DecisionCase):
    """agitop's agent window, General tab: the Planned hours rows are saved together."""

    def setUp(self):
        super().setUp()
        from agitop.data.agent_reader import AgentReader
        self.reader = AgentReader(self.agents_db, os.path.join(self._tmp.name, "cycles.db"))

    def stored(self, name="iris"):
        return tuple(self.agents(
            "SELECT ready_days, ready_time, ready_greeting, ready_last FROM agents WHERE name=?", (name,))[0])

    def test_the_fields_are_stored(self):
        self.assertEqual(self.reader.set_planned_hours("iris", "mon-fri", "7:00", True), "")
        self.assertEqual(self.stored(), ("mon,tue,wed,thu,fri", "07:00", 1, None))

    def test_the_window_reads_them_back(self):
        self.reader.set_planned_hours("iris", "mon,wed", "07:00", False)
        agent = next(a for a in self.reader.get_all_agents() if a["name"] == "iris")
        self.assertEqual((agent["ready_days"], agent["ready_time"], agent["ready_greeting"]),
                         ("mon,wed", "07:00", 0))

    def test_both_fields_empty_ends_them(self):
        self.reader.set_planned_hours("iris", "mon-fri", "07:00", True)
        self.assertEqual(self.reader.set_planned_hours("iris", "", "", True), "")
        self.assertEqual(self.stored()[:2], (None, None))

    def test_a_wrong_entry_changes_nothing_and_says_why(self):
        self.reader.set_planned_hours("iris", "mon-fri", "07:00", True)
        self.assertIn("24-hour clock", self.reader.set_planned_hours("iris", "mon-fri", "7am", True))
        self.assertIn("need both", self.reader.set_planned_hours("iris", "", "07:00", True))
        self.assertEqual(self.stored(), ("mon,tue,wed,thu,fri", "07:00", 1, None))

    def test_a_save_that_changes_nothing_keeps_the_day_handled(self):
        self.reader.set_planned_hours("iris", "mon-fri", "07:00", True)
        self.agents("UPDATE agents SET ready_last='2026-03-02' WHERE name='iris'")
        self.assertEqual(self.reader.set_planned_hours("iris", "mon-fri", "07:00", True), "")
        self.assertEqual(self.stored()[3], "2026-03-02")
        # A change counts from now.
        self.reader.set_planned_hours("iris", "mon-fri", "08:00", True)
        self.assertIsNone(self.stored()[3])

    def test_an_agent_that_is_not_there(self):
        self.assertIn("not found", self.reader.set_planned_hours("nobody", "mon", "07:00", True))


@unittest.skipIf(cli is None, "click not installed in this interpreter")
class TestDueNow(DecisionCase):
    """What the harness asks while a planned window stands open with nobody chatting."""

    def add(self, title, status, due, agent="iris", kind=None):
        self.tasks("INSERT INTO tasks (title, status, due_date, assigned_to, task_kind, project_id) "
                   "VALUES (?, ?, datetime('now', ?), ?, ?, (SELECT id FROM projects LIMIT 1))",
                   (title, status, due, agent, kind))

    def due_now(self, caller="iris"):
        import json
        result = self.invoke(["task", "due-now"], caller=caller)
        self.assertEqual(result.exit_code, 0, result.stderr)
        return json.loads(result.stdout)

    def test_the_callers_due_tasks_and_no_others(self):
        self.add("due", "planned", "-1 minute")
        self.add("later", "planned", "+1 hour")
        self.add("otto's", "planned", "-1 minute", agent="otto")
        self.add("a script", "planned", "-1 minute", kind="script")
        with mock.patch.dict(os.environ, {"VERSA_AGENT_NAME": "iris"}):
            rows = self.due_now()
        self.assertEqual([row["title"] for row in rows], ["due"])
        self.assertEqual(rows[0]["status"], "planned")

    def test_it_is_the_count_lifeline_wakes_on(self):
        self.add("due", "planned", "-1 minute")
        self.add("working", "in_progress", "+1 hour")
        with mock.patch.dict(os.environ, {"VERSA_AGENT_NAME": "iris"}):
            rows = self.due_now()
        count = int(self.invoke(["task", "count-pending", "iris"]).stdout.strip())
        self.assertEqual(len(rows), count)

    def test_the_command_is_not_listed(self):
        self.assertNotIn("due-now", self.invoke(["task", "--help"]).stdout)


class TestAgitopWiring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with open(os.path.join(CORE_INFRA, "agitop", "panels", "agent_prompt_menu.py"), encoding="utf-8") as fh:
            cls.window = fh.read()
        with open(os.path.join(CORE_INFRA, "agitop", "panels", "agents.py"), encoding="utf-8") as fh:
            cls.save = fh.read()

    def test_the_rows_are_on_the_general_tab(self):
        general = self.window[self.window.index('TabPane("General", id="agent-general-tab")'):
                              self.window.index('TabPane("Technical", id="agent-tech-tab")')]
        for control in ('id="input-ready-days"', 'id="input-ready-time"', 'id="select-ready-greeting"'):
            self.assertIn(control, general)
        self.assertLess(general.index('id="select-ready-greeting"'), general.index('id="btn-agent-general-save"'))

    def test_each_field_shows_how_to_type_it(self):
        # The Primary User, 2026-12-23: a person does not know how several days are typed.
        general = self.window[self.window.index('TabPane("General", id="agent-general-tab")'):
                              self.window.index('TabPane("Technical", id="agent-tech-tab")')]
        self.assertLess(general.index('id="input-ready-days"'), general.index('id="planned-hours-days-tip"'))
        self.assertLess(general.index('id="planned-hours-days-tip"'), general.index('id="input-ready-time"'))
        self.assertLess(general.index('id="input-ready-time"'), general.index('id="planned-hours-time-tip"'))
        for typed in ("mon-fri", "mon,wed,fri", "weekdays", "weekend", "daily"):
            self.assertIn(typed, general)
            self.assertEqual(planned_hours.parse_days(typed)[1], "", typed)
        for typed in ("07:00", "17:30"):
            self.assertIn(typed, general)
            self.assertEqual(planned_hours.parse_time(typed), (typed, ""))

    def test_the_window_says_when_live_chat_is_off(self):
        self.assertIn("Live Chat is off, so planned hours do not wake the agent.", self.window)

    def test_the_general_save_stores_them(self):
        self.assertIn("hours_problem = reader.set_planned_hours(", self.save)
        self.assertIn('title="Planned hours", severity="error"', self.save)


class TestWiring(unittest.TestCase):
    """Where Lifeline and setup use the setting."""

    @classmethod
    def setUpClass(cls):
        with open(os.path.join(CORE_INFRA, "lifeline.sh"), encoding="utf-8") as fh:
            cls.lifeline = fh.read()
        with open(os.path.join(os.path.dirname(CORE_INFRA), "setup.sh"), encoding="utf-8") as fh:
            cls.setup = fh.read()
        with open(os.path.join(CORE_INFRA, "scripts", "init_agents_db.sh"), encoding="utf-8") as fh:
            cls.schema = fh.read()

    def test_lifeline_asks_after_the_holds_and_before_it_decides(self):
        ask = self.lifeline.index('agictl agent hours-due "${AGENT_NAME}" 2>&1')
        self.assertLess(self.lifeline.index("# ─── Work Detection"), ask)
        self.assertLess(self.lifeline.index("HOLD: ${AGENT_NAME} — IDE mode"), ask)
        self.assertLess(self.lifeline.index("BLOCKED: ${AGENT_NAME} — status"), ask)
        self.assertLess(ask, self.lifeline.index('log "IDLE: ${AGENT_NAME} — no work detected"'))

    def test_a_due_wake_is_a_reason_of_its_own_or_added_to_the_others(self):
        self.assertIn('WAKE_REASON="planned hours (${PLANNED_TIME})"', self.lifeline)
        self.assertIn('WAKE_REASON="${WAKE_REASON} + planned hours (${PLANNED_TIME})"', self.lifeline)

    def test_a_failed_read_is_logged(self):
        self.assertIn("planned hours not read:", self.lifeline)

    def _prompt_block(self):
        at = self.lifeline.index("## ── PLANNED HOURS ──")
        return self.lifeline[at - 900:at + 1300]

    def test_the_wake_prompt_says_why(self):
        block = self._prompt_block()
        self.assertIn("The Primary User set planned hours for you: you are to be awake and available "
                      "from ${PLANNED_TIME}. That is one reason this cycle started.", block)

    def test_the_wake_prompt_keeps_the_cycles_own_work(self):
        # No regression: a planned wake is a full work cycle, not a wait.
        block = self._prompt_block()
        self.assertIn("This is a full work cycle. Planned hours add to your work and replace none of it: "
                      "answer the messages in your inbox, work the tasks that are due, and follow your "
                      "duties and the task protocol, as in any cycle.", block)
        self.assertIn("Other mail is handed to you as it arrives, and so is a task that comes due while "
                      "nobody is chatting: handle each as in any cycle.", block)
        work = block.index("This is a full work cycle.")
        self.assertLess(work, block.index("${_planned_greeting}"))
        self.assertLess(work, block.index("When that work is done, your chat stays open"))

    def test_the_greeting_is_asked_for_once(self):
        block = self._prompt_block()
        self.assertIn("Greeting: send the Primary User one short message that you are here and ready", block)
        self.assertIn("once, before your other work.", block)

    def test_no_greeting_is_about_this_wakes_greeting_only(self):
        block = self._prompt_block()
        self.assertIn('if [ "${PLANNED_GREETING}" = "0" ]; then', block)
        self.assertIn("Greeting: the Primary User asked for no greeting at a planned wake, so send none "
                      "for this wake. That is about the greeting only: you still answer every message and "
                      "send whatever your work calls for.", block)
        # Nothing in the block tells the agent to send nothing, or only to wait.
        for wrong in ("Send no greeting: the Primary User asked for none.", "it sends nothing",
                      "send nothing", "only wait", "do no work"):
            self.assertNotIn(wrong, block)

    def test_the_day_is_stored_when_the_cycle_is_started(self):
        mark = self.lifeline.index('hours-due "${AGENT_NAME}" --mark "${PLANNED_DAY}"')
        launch = self.lifeline.index("-m harness.agent_harness --agent")
        self.assertLess(self.lifeline.index("LISTEN_MINUTES=$(_vv_activity start"), mark)
        self.assertLess(mark, launch)

    def test_the_harness_is_given_the_planned_time(self):
        self.assertIn("--listen-planned '${PLANNED_EPOCH:-0}'", self.lifeline)

    def test_agictl_can_load_the_module_on_a_machine(self):
        shared = self.setup[self.setup.index("_VERSA_LIB_SHARED_PY="):]
        shared = shared[:shared.index(")")]
        self.assertIn("planned_hours.py", shared)

    def test_agitop_reads_the_setting_with_the_agent(self):
        view = self.schema[self.schema.rindex("CREATE VIEW v_agent_registry AS"):]
        self.assertIn("ready_days, ready_time, ready_greeting,", view[:view.index("FROM agents")])

    def test_the_columns_are_added_to_an_install_that_has_none(self):
        for column in ("ready_days TEXT", "ready_time TEXT", "ready_greeting INTEGER DEFAULT 1",
                       "ready_last TEXT"):
            self.assertIn(f"ADD COLUMN {column}", self.schema)


if __name__ == "__main__":
    unittest.main()
