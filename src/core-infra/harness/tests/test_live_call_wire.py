"""The call session and its wire (state_live_voice_call.md §3.17, LVC-53).

The session keeps a call's clock, its queue of requests, its transcript and its waits, and
knows no voice service. What goes to the voice service and how that service's events read
belong to the wire. These tests run a session on a stand-in wire that speaks nothing of
GPT-Live, and hold the cut in the source. GPT-Live's own event names are held by
test_live_call.py.
"""

import inspect
import queue
import time
import unittest

from harness import live_call as lc


class Clock:
    def __init__(self):
        self.now = 5000.0

    def __call__(self):
        return self.now


class StandInWire:
    """A voice service of its own: plain tuples in, a list of what it was told out."""

    route = "stand-in"
    lag_seconds = 0.0

    def __init__(self):
        self.session = None
        self.told: list[tuple] = []
        self.inbox: queue.Queue = queue.Queue()
        self.lost = False
        self.shut_count = 0

    def instructions(self, text):
        self.told.append(("instructions", text))
        return True

    def thinking(self, request_id, text):
        self.told.append(("thinking", request_id, text))
        return True

    def commentary(self, request_id, text):
        self.told.append(("commentary", request_id, text))
        return True

    def close(self):
        self.told.append(("close",))

    def shut(self):
        self.shut_count += 1

    def receive(self, timeout):
        if self.lost:
            raise ConnectionError("the line dropped")
        try:
            return [self.inbox.get(timeout=0.02)]
        except queue.Empty:
            return []

    def handle_event(self, event):
        kind = event[0]
        if kind == "person":
            self.session.person_spoke(event[1])
        elif kind == "voice":
            self.session.voice_spoke(event[1])
        elif kind == "asked":
            self.session.asked(event[1])
        elif kind == "ended":
            self.session.used(event[2])
            self.session.ended(event[1])


def _session(wire, clock=None, max_minutes=15):
    return lc.LiveSession("call-on-a-stand-in", None, max_minutes=max_minutes,
                          clock=clock or time.monotonic, wire=wire)


def _wait_for(condition, seconds=2.0):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if condition():
            return True
        time.sleep(0.01)
    return False


class TestTheSessionOnAStandInWire(unittest.TestCase):
    def test_what_the_harness_says_goes_through_the_wire(self):
        wire = StandInWire()
        session = _session(wire)
        self.addCleanup(session.ended, "test_over")
        self.assertTrue(session.instructions("Say hello."))
        self.assertTrue(session.thinking("r1", "Looking at the calendar."))
        self.assertTrue(session.commentary("r1", "You are free at three."))
        self.assertEqual(wire.told, [("instructions", "Say hello."),
                                     ("thinking", "r1", "Looking at the calendar."),
                                     ("commentary", "r1", "You are free at three.")])

    def test_a_request_and_the_words_reach_the_harness(self):
        wire = StandInWire()
        session = _session(wire)
        self.addCleanup(session.ended, "test_over")
        wire.inbox.put(("person", "Am I free at three?"))
        wire.inbox.put(("asked", "r1"))
        kind, ids = session.wait_for_work(poll_seconds=0.05)
        self.assertEqual((kind, ids), ("delegation", ["r1"]))
        self.assertEqual([(s["speaker"], s["text"]) for s in session.transcript.all()],
                         [("pu", "Am I free at three?")])

    def test_close_is_asked_of_the_wire_once(self):
        wire = StandInWire()
        session = _session(wire)
        self.addCleanup(session.ended, "test_over")
        session.close()
        session.close()
        self.assertEqual(wire.told, [("close",)])

    def test_the_end_of_the_session_as_the_wire_reports_it(self):
        wire = StandInWire()
        session = _session(wire)
        wire.inbox.put(("ended", "close_requested", 61))
        self.assertTrue(_wait_for(session.closed.is_set))
        self.assertEqual(session.close_reason, "close_requested")
        self.assertEqual(session.voice_seconds, 61)
        self.assertEqual(wire.shut_count, 1)
        self.assertEqual(session.wait_for_work(poll_seconds=0.05), ("closed", []))

    def test_a_lost_wire_closes_the_session(self):
        wire = StandInWire()
        session = _session(wire)
        wire.lost = True
        self.assertTrue(_wait_for(session.closed.is_set))
        self.assertEqual(session.close_reason, "connection_lost")
        self.assertIn("the line dropped", session.errors)

    def test_the_five_minute_notice_and_the_wrap_up_go_through_the_wire(self):
        clock, wire = Clock(), StandInWire()
        session = _session(wire, clock=clock, max_minutes=15)
        self.addCleanup(session.ended, "test_over")
        clock.now = session.deadline - lc.TIME_LEFT_NOTICE_SECONDS
        session.enforce_duration()
        clock.now = session.deadline - lc.WRAP_UP_LEAD_SECONDS
        session.enforce_duration()
        said = [t[1] for t in wire.told if t[0] == "instructions"]
        self.assertEqual(len(said), 2)
        self.assertIn("five minutes", said[0])
        self.assertIn("a minute is left", said[1])

    def test_a_person_who_speaks_over_the_voice_is_noted(self):
        clock, wire = Clock(), StandInWire()
        session = _session(wire, clock=clock)
        self.addCleanup(session.ended, "test_over")
        session.voice_spoke("The backup finished at")
        clock.now += lc.HANGUP_QUIET_SECONDS / 2
        session.person_spoke("Wait.")
        self.assertEqual(session.barge_ins, [clock.now])


class TestTheCutInTheSource(unittest.TestCase):
    def test_with_no_wire_given_it_is_gpt_lives(self):
        class Socket:
            def recv(self, timeout=None):
                time.sleep(0.01)
                raise TimeoutError()

            def send(self, raw):
                pass

            def close(self):
                pass

        session = lc.LiveSession("live_abc", Socket(), max_minutes=5)
        self.addCleanup(session.ended, "test_over")
        self.assertIsInstance(session.wire, lc.OpenAIWire)
        self.assertEqual(session.wire.route, "openai")
        self.assertIs(session.wire.session, session)

    def test_the_session_names_no_event_of_a_voice_service(self):
        source = inspect.getsource(lc.LiveSession)
        self.assertNotIn('"session.', source)
        self.assertNotIn("'session.", source)
        self.assertNotIn("_ws", source)
        self.assertNotIn("json.", source)

    def test_gpt_lives_event_names_are_the_wires(self):
        source = inspect.getsource(lc.OpenAIWire)
        for name in ("session.instructions.append", "session.thinking.append",
                     "session.commentary.append", "session.close",
                     "session.input_transcript.delta", "session.output_transcript.delta",
                     "session.delegation.created", "session.usage.updated", "session.closed"):
            self.assertIn(f'"{name}"', source)


if __name__ == "__main__":
    unittest.main()
