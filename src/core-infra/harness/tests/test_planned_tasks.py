"""Planned hours: a task that comes due while the chat is open and nobody is
chatting is handed to the agent (state_live_chat.md P10 rule 9).

No regression from planned hours: a window that stands open with nobody there
does not hold the agent's due work back.
"""

from __future__ import annotations

import os
import sys
import unittest

CORE_INFRA = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, CORE_INFRA)

from harness.planned_tasks import LOOK_EVERY_SECONDS, DueWatch, due_message, rows_from  # noqa: E402


class Clock:
    def __init__(self, now=1_000_000.0):
        self.now = now

    def __call__(self):
        return self.now


def task(task_id, status="planned", title="Send the report", due="2026-03-02 07:10 EST"):
    return {"id": task_id, "title": title, "status": status, "due_date": due}


class TestNews(unittest.TestCase):
    def test_what_is_due_at_the_wake_is_not_news(self):
        watch = DueWatch(clock=Clock())
        self.assertEqual(watch.news([task(1), task(2)]), [])

    def test_a_task_that_comes_due_later_is_news_once(self):
        watch = DueWatch(clock=Clock())
        watch.news([task(1)])
        self.assertEqual([t["id"] for t in watch.news([task(1), task(3)])], [3])
        self.assertEqual(watch.news([task(1), task(3)]), [])

    def test_nothing_due_at_the_wake_then_one(self):
        watch = DueWatch(clock=Clock())
        watch.news([])
        self.assertEqual([t["id"] for t in watch.news([task(5)])], [5])

    def test_a_task_that_went_away_and_is_due_again_is_news_again(self):
        watch = DueWatch(clock=Clock())
        watch.news([task(1)])
        watch.news([])                      # snoozed, or done
        self.assertEqual([t["id"] for t in watch.news([task(1)])], [1])

    def test_a_task_the_agent_is_working_on_is_never_news(self):
        watch = DueWatch(clock=Clock())
        watch.news([])
        self.assertEqual(watch.news([task(7, status="in_progress")]), [])

    def test_what_could_not_be_handed_over_is_news_at_the_next_look(self):
        clock = Clock()
        watch = DueWatch(clock=clock)
        watch.news([])
        self.assertTrue(watch.time_to_look())
        fresh = watch.news([task(4)])
        watch.forget(fresh)
        self.assertTrue(watch.time_to_look())       # no minute to wait
        self.assertEqual([t["id"] for t in watch.news([task(4)])], [4])


class TestPace(unittest.TestCase):
    def test_one_look_a_minute(self):
        clock = Clock()
        watch = DueWatch(clock=clock)
        self.assertEqual(LOOK_EVERY_SECONDS, 60)
        self.assertTrue(watch.time_to_look())
        clock.now += 59
        self.assertFalse(watch.time_to_look())
        clock.now += 1
        self.assertTrue(watch.time_to_look())


class TestRead(unittest.TestCase):
    def test_the_commands_rows(self):
        self.assertEqual(rows_from('[{"id": 3, "title": "x", "status": "planned"}]'),
                         [{"id": 3, "title": "x", "status": "planned"}])
        self.assertEqual(rows_from("[]"), [])

    def test_anything_else_is_a_failed_read_and_not_an_empty_list(self):
        # An empty list would make every due task news at the next good read.
        for bad in ("", "Permission denied", '{"success": false}', None):
            self.assertIsNone(rows_from(bad), bad)


class TestMessage(unittest.TestCase):
    """state_live_chat.md P11 rule 7 (the Primary User, 2026-12-30): the task is done
    without a word in the chat about it, whether or not a person is there."""

    def test_one_task(self):
        text = due_message([task(12)])
        self.assertIn("⏰ TASK DUE — A task came due while your chat is open:", text)
        self.assertIn("- #12 Send the report (due 2026-03-02 07:10 EST)", text)
        self.assertIn("Work on it now, as in any cycle (the task protocol).", text)

    def test_it_is_not_announced_and_its_outcome_is_not_reported_in_the_chat(self):
        text = due_message([task(12)])
        self.assertIn("Do not announce it in the chat and do not report the outcome there: tell a "
                      "person about it only when the task itself says to.", text)

    def test_a_person_still_comes_first_and_hears_of_it_only_when_kept_waiting(self):
        text = due_message([task(12)])
        self.assertIn("a message from a person still comes first: answer it.", text)
        self.assertIn("Only when the task then keeps that person waiting, tell them in one line, or "
                      "move the task's due time (`agictl task snooze <id> <minutes>`).", text)

    def test_several(self):
        text = due_message([task(12), task(13, title="Back up the books", due=None)])
        self.assertIn("2 tasks came due while your chat is open:", text)
        self.assertIn("- #13 Back up the books\n", text)
        self.assertIn("Work on them now", text)
        self.assertIn("Do not announce them in the chat", text)

    def test_there_is_one_message_for_a_chat_with_and_without_a_person(self):
        import inspect
        self.assertEqual(list(inspect.signature(due_message).parameters), ["rows"])


if __name__ == "__main__":
    unittest.main()
