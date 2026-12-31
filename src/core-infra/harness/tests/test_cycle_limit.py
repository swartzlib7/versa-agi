"""The cycle's time limit and how a person moves it (state_live_chat.md P11)."""

from __future__ import annotations

import os
import stat
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from harness.cycle_limit import CycleLimit, limit_line, read_limit  # noqa: E402
from harness.deadline import CLOSE_NOW, WRAP_UP, DeadlineWarnings  # noqa: E402
from harness.listening import ListeningWindow  # noqa: E402

START = 1_800_000_000          # the cycle's start
MIN = 60


class Clock:
    def __init__(self, now=START):
        self.now = now

    def __call__(self):
        return self.now


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = os.path.join(self.tmp.name, "limit")
        self.clock = Clock()

    def limit(self, minutes=90, ceiling=240, **kw):
        kw.setdefault("path", self.path)
        kw.setdefault("cycle_id", "coa-7")
        return CycleLimit(START + minutes * MIN, minutes, START + ceiling * MIN,
                          clock=self.clock, **kw)


class TestMove(Base):
    def test_a_person_moves_the_limit_to_now_plus_the_agents_time_limit(self):
        # Rule 2: 90 minutes; a message 40 minutes in puts the limit 130 minutes from the start.
        limit = self.limit()
        self.clock.now = START + 40 * MIN
        self.assertTrue(limit.move())
        self.assertEqual(limit.deadline, START + 130 * MIN)
        self.assertEqual(limit.first, START + 90 * MIN)

    def test_it_is_never_moved_back(self):
        limit = self.limit()
        self.clock.now = START + 40 * MIN
        limit.move()
        self.clock.now = START + 30 * MIN      # a clock set back
        self.assertFalse(limit.move())
        self.assertEqual(limit.deadline, START + 130 * MIN)

    def test_at_the_very_start_nothing_moves(self):
        limit = self.limit()
        self.assertFalse(limit.move())
        self.assertFalse(os.path.exists(self.path))

    def test_never_past_the_longest_cycle(self):
        # Rule 11: 240 minutes from the start, whatever comes in.
        limit = self.limit()
        self.clock.now = START + 200 * MIN
        self.assertTrue(limit.move())
        self.assertEqual(limit.deadline, START + 240 * MIN)
        self.assertTrue(limit.at_ceiling())
        self.clock.now = START + 230 * MIN
        self.assertFalse(limit.move())
        self.assertEqual(limit.deadline, START + 240 * MIN)

    def test_a_four_hour_agent_has_nothing_to_move(self):
        limit = self.limit(minutes=240)
        self.clock.now = START + 100 * MIN
        self.assertFalse(limit.move())
        self.assertEqual(limit.deadline, START + 240 * MIN)

    def test_without_what_lifeline_passes_the_limit_stays(self):
        # No time limit in minutes, no longest cycle, or no file: rule 4 holds for the cycle.
        self.clock.now = START + 40 * MIN
        for limit in (
            CycleLimit(START + 90 * MIN, clock=self.clock),
            CycleLimit(START + 90 * MIN, 90, None, path=self.path, clock=self.clock),
            CycleLimit(START + 90 * MIN, 0, START + 240 * MIN, path=self.path, clock=self.clock),
            CycleLimit(START + 90 * MIN, 90, START + 240 * MIN, path=None, clock=self.clock),
        ):
            self.assertFalse(limit.movable)
            self.assertFalse(limit.move())
            self.assertEqual(limit.deadline, START + 90 * MIN)
            self.assertEqual(limit.if_moved(), START + 90 * MIN)

    def test_no_limit_at_all(self):
        limit = CycleLimit(None, 90, None, path=self.path, clock=self.clock)
        self.assertIsNone(limit.deadline)
        self.assertIsNone(limit.minutes_left())
        self.assertFalse(limit.move())

    def test_minutes_left_now_and_as_if_a_person_came_in(self):
        limit = self.limit()
        self.clock.now = START + 83 * MIN
        self.assertEqual(limit.minutes_left(180), 4)                 # 7 min − 3 min margin
        self.assertEqual(limit.minutes_left(180, moved=True), 87)    # 90 min − 3 min margin
        self.assertEqual(limit.deadline, START + 90 * MIN)           # asking moves nothing


class TestFile(Base):
    def test_each_move_is_written_for_lifeline(self):
        # Rule 9: "<cycleId> <epoch>", readable by Lifeline's account.
        limit = self.limit()
        self.clock.now = START + 40 * MIN
        limit.move()
        with open(self.path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), f"coa-7 {START + 130 * MIN}\n")
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o644)
        self.clock.now = START + 60 * MIN
        limit.move()
        self.assertEqual(read_limit(self.path, "coa-7"), START + 150 * MIN)
        self.assertEqual(os.listdir(self.tmp.name), ["limit"])        # no half-written file left

    def test_a_file_of_another_cycle_is_not_read(self):
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write(limit_line("coa-6", START + 500 * MIN))
        self.assertIsNone(read_limit(self.path, "coa-7"))
        self.assertEqual(read_limit(self.path, "coa-6"), START + 500 * MIN)

    def test_a_cycle_without_an_id(self):
        self.assertEqual(limit_line("", 12.9), "- 12\n")
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write(limit_line(None, START))
        self.assertEqual(read_limit(self.path, None), START)
        self.assertIsNone(read_limit(self.path, "coa-7"))

    def test_anything_else_in_the_file_is_no_limit(self):
        for text in ("", "coa-7", "coa-7 soon", "coa-7 -5", "coa-7 1.5e9"):
            with open(self.path, "w", encoding="utf-8") as handle:
                handle.write(text)
            self.assertIsNone(read_limit(self.path, "coa-7"), text)
        self.assertIsNone(read_limit(os.path.join(self.tmp.name, "none"), "coa-7"))
        self.assertIsNone(read_limit(None, "coa-7"))

    def test_a_limit_that_cannot_be_written_is_not_moved(self):
        # Lifeline would stop the cycle at the earlier limit: the harness must close there too.
        limit = self.limit(path=os.path.join(self.tmp.name, "no-such-folder", "limit"))
        moved = []
        limit.on_move(moved.append)
        self.clock.now = START + 40 * MIN
        self.assertFalse(limit.move())
        self.assertTrue(limit.write_failed)
        self.assertEqual(limit.deadline, START + 90 * MIN)
        self.assertEqual(moved, [])


class TestWarningsFollow(Base):
    """Rule 3: the warnings start again, counted from the moved limit."""

    def setUp(self):
        super().setUp()
        self.limit_ = self.limit()
        self.warn = DeadlineWarnings(self.limit_.deadline, started_epoch=START, clock=self.clock)
        self.limit_.on_move(self.warn.move)

    def test_a_warning_already_sent_can_be_sent_again(self):
        self.clock.now = START + 76 * MIN
        self.assertEqual(self.warn.due()[0], WRAP_UP)
        self.warn.mark(WRAP_UP)
        self.clock.now = START + 83 * MIN
        self.assertEqual(self.warn.due()[0], CLOSE_NOW)
        self.warn.mark(CLOSE_NOW)
        self.clock.now = START + 84 * MIN
        self.assertTrue(self.limit_.move())               # a person writes: limit at 174 minutes
        self.assertIsNone(self.warn.due())
        self.assertFalse(self.warn.close_due())
        self.clock.now = START + 158 * MIN
        self.assertIsNone(self.warn.due())
        self.clock.now = START + 160 * MIN
        stage, text = self.warn.due()
        self.assertEqual(stage, WRAP_UP)
        self.assertIn("You have been running for 160 minutes", text)   # counted from the cycle's start
        self.warn.mark(WRAP_UP)
        self.clock.now = START + 167 * MIN
        self.assertEqual(self.warn.due()[0], CLOSE_NOW)

    def test_the_cycle_closes_at_the_moved_limit_not_the_first(self):
        self.clock.now = START + 60 * MIN
        self.limit_.move()                                # limit at 150 minutes
        self.clock.now = START + 91 * MIN
        self.assertFalse(self.warn.close_due())
        self.clock.now = START + 150 * MIN
        self.assertTrue(self.warn.close_due())

    def test_nothing_is_sent_in_the_first_half_after_a_move(self):
        # Near the longest cycle a move gains little: no warning at once, then the usual ones.
        limit = self.limit(ceiling=100)
        warn = DeadlineWarnings(limit.deadline, started_epoch=START, clock=self.clock)
        limit.on_move(warn.move)
        self.clock.now = START + 88 * MIN
        self.assertTrue(limit.move())                     # 12 minutes left, at the longest cycle
        self.assertIsNone(warn.due())
        self.clock.now = START + 95 * MIN
        self.assertEqual(warn.due()[0], CLOSE_NOW)

    def test_without_a_move_the_half_rule_is_the_old_one(self):
        warn = DeadlineWarnings(START + 90 * MIN, started_epoch=START, clock=self.clock)
        self.clock.now = START + 44 * MIN
        self.assertIsNone(warn.due())
        self.clock.now = START + 76 * MIN
        self.assertEqual(warn.due()[0], WRAP_UP)


class TestWindowFollows(Base):
    def test_the_chat_window_closes_before_the_moved_limit(self):
        limit = self.limit()
        window = ListeningWindow(45, limit.deadline, pu_ids={"pu"}, clock=self.clock, env={})
        limit.on_move(window.move_deadline)
        window.note_rows([{"from_user_id": "pu", "channel": "vv"}])
        self.clock.now = START + 84 * MIN
        self.assertEqual(window.close_reason(), "deadline")
        limit.move()
        window.note_rows([{"from_user_id": "pu", "channel": "vv"}])
        self.assertIsNone(window.close_reason())
        self.clock.now = START + 120 * MIN
        window.note_activity()                            # the agent's own send keeps the chat open…
        self.assertIsNone(window.close_reason())
        self.assertEqual(limit.deadline, START + 174 * MIN)   # …and does not move the limit (rule 1)

    def test_who_is_a_person(self):
        window = ListeningWindow(45, START + 90 * MIN, pu_ids={"pu"}, agent_ids={"agent-2"},
                                 clock=self.clock, env={})
        self.assertTrue(window.has_person([{"from_user_id": "pu", "channel": "internal"}]))
        self.assertTrue(window.has_person([{"from_user_id": "someone", "channel": "vv"}]))
        self.assertFalse(window.has_person([{"from_user_id": "agent-2", "channel": "vv"}]))
        self.assertFalse(window.has_person([]))

    def test_a_person_is_here_once_they_wrote_or_called(self):
        window = ListeningWindow(45, START + 90 * MIN, pu_ids={"pu"}, clock=self.clock, env={})
        self.assertFalse(window.person_here())
        window.open_planned(START)
        self.assertFalse(window.person_here())            # planned hours, nobody chatting
        window.note_person_called()
        self.assertTrue(window.person_here())
        window.begin_closing("idle")
        self.assertFalse(window.person_here())


class TestHarnessWiring(unittest.TestCase):
    """Where the harness moves the limit (rule 1) and what follows it (rules 3, 5)."""

    @classmethod
    def setUpClass(cls):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "agent_harness.py"), encoding="utf-8") as handle:
            cls.text = handle.read()

    def _body(self, start, end):
        i = self.text.index(start)
        return self.text[i:self.text.index(end, i)]

    def test_the_limit_is_built_from_what_lifeline_passes(self):
        self.assertIn('parser.add_argument("--limit-minutes", type=int, default=0', self.text)
        self.assertIn('parser.add_argument("--ceiling-epoch", type=float, default=None', self.text)
        self.assertIn("args.deadline_epoch, args.limit_minutes, args.ceiling_epoch,", self.text)
        self.assertIn('path=os.environ.get("VERSA_LIMIT_FILE"), cycle_id=os.environ.get("VERSA_CYCLE_ID")',
                      self.text)

    def test_the_warnings_and_the_window_follow_a_move(self):
        body = self._body("def _limit_moved(new_limit: float) -> None:", "_CYCLE_LIMIT.on_move(_limit_moved)")
        self.assertIn("deadline_warnings.move(new_limit)", body)
        self.assertIn("listening.move_deadline(new_limit)", body)

    def test_a_message_from_a_person_moves_it_and_other_mail_does_not(self):
        body = self._body("def _inject_midcycle_mail() -> bool:", "# A call from the app that woke this cycle")
        self.assertIn("if listening.has_person(midcycle_inbox.last_rows):\n"
                      '            _person_in_cycle("a person wrote")', body)
        # Only once the mail is taken in: after the checkpoint was safe and the rows were committed.
        self.assertLess(body.index("midcycle_inbox.commit(new_ids)"), body.index("_person_in_cycle("))

    def test_a_call_from_the_app_moves_it_when_taken(self):
        body = self._body("def _inject_waiting_call(at_start: bool = False) -> bool:",
                          "def _inject_midcycle_mail() -> bool:")
        self.assertIn("left_min = _CYCLE_LIMIT.minutes_left(CALL_DEADLINE_MARGIN_SECONDS, moved=True)", body)
        self.assertLess(body.index("took the Primary User's call from the app"),
                        body.index('_person_in_cycle("the Primary User called")'))
        self.assertEqual(body.count("_person_in_cycle("), 1)

    def test_a_call_coa_places_moves_it_when_connected(self):
        body = self._body('@tool("agictl_call_pu"', "def _evaluate_live_call_gate():")
        self.assertIn("left_min = _CYCLE_LIMIT.minutes_left(CALL_DEADLINE_MARGIN_SECONDS, moved=True)", body)
        self.assertIn('if isinstance(placed, dict) and placed.get("status") == "connected":\n'
                      '            _person_in_cycle("a live call with a person began")', body)

    def test_the_end_of_a_call_moves_it(self):
        self.assertIn('next_text = live_runtime.next_injection(last_ai.content if last_ai else "")\n'
                      "                    if not live_runtime.live:\n"
                      '                        _person_in_cycle("a live call with a person ended")', self.text)

    def test_nothing_else_moves_it(self):
        # Rule 1: not the agent's own sends, not mail from another agent, not a task.
        self.assertEqual(self.text.count("_person_in_cycle("), 5)     # the four above and its definition
        body = self._body("def _inject_due_tasks() -> bool:", "def _inject_while_waiting() -> bool:")
        self.assertNotIn("_person_in_cycle", body)
        self.assertNotIn("_CYCLE_LIMIT", body)

    def test_a_limit_that_was_not_written_is_said_in_the_log(self):
        body = self._body("def _person_in_cycle(why: str) -> None:", "# Stall timer")
        self.assertIn("elif limit.write_failed:", body)
        self.assertIn("[TIME LIMIT] not moved — the limit file could not be written", body)


if __name__ == "__main__":
    unittest.main()
