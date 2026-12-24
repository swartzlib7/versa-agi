"""Planned hours: the days and the time at which an agent is awake and listening
(state_live_chat.md P10, LCH-42).

The Primary User gives an agent days of the week and one time of day. Lifeline
wakes the agent 5 minutes before that time, once a day, and the cycle keeps
its chat window open for the chat listening time, counted from the planned
time. The time is local time of day, kept as typed and compared with the
machine's clock at each pass, so it stays right across a clock change.

Standard library only. The clock is passed in, so a test sets it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DAY_NAMES = {"mon": "Mon", "tue": "Tue", "wed": "Wed", "thu": "Thu", "fri": "Fri",
             "sat": "Sat", "sun": "Sun"}
# The agent is woken this long before the planned time.
LEAD_SECONDS = 300

_LONG = {"monday": "mon", "tuesday": "tue", "wednesday": "wed", "thursday": "thu",
         "friday": "fri", "saturday": "sat", "sunday": "sun"}
_GROUPS = {"weekdays": DAYS[:5], "weekend": DAYS[5:], "daily": DAYS, "every-day": DAYS}
_TIME = re.compile(r"^(\d{1,2}):(\d{2})$")

DAYS_HELP = ('days of the week as "mon-fri", "mon,wed,fri", "weekdays", "weekend" or "daily"')
TIME_HELP = 'a time of day on the 24-hour clock, for example "07:00" or "17:30"'


def local_now() -> datetime:
    """The machine's local time of day, with no zone: what a planned time is compared with."""
    return datetime.now()


def _day(word: str) -> str | None:
    word = word.strip().lower()
    word = _LONG.get(word, word)
    return word if word in DAYS else None


def parse_days(text) -> tuple[list[str], str]:
    """``(days in week order, "")``, or ``([], why not)``. Takes names, lists and ranges."""
    raw = str(text or "").strip().lower().replace(" ", "")
    if not raw:
        return [], f"Give the {DAYS_HELP}."
    found: set[str] = set()
    for part in raw.split(","):
        if not part:
            continue
        if part in _GROUPS:
            found.update(_GROUPS[part])
            continue
        if "-" in part:
            first, _, last = part.partition("-")
            start, end = _day(first), _day(last)
            if start is None or end is None:
                return [], f'"{part}" is not a range of days. Give the {DAYS_HELP}.'
            at, stop = DAYS.index(start), DAYS.index(end)
            span = DAYS[at:stop + 1] if at <= stop else DAYS[at:] + DAYS[:stop + 1]
            found.update(span)
            continue
        day = _day(part)
        if day is None:
            return [], f'"{part}" is not a day. Give the {DAYS_HELP}.'
        found.add(day)
    return [d for d in DAYS if d in found], ""


def parse_time(text) -> tuple[str, str]:
    """``("HH:MM", "")``, or ``("", why not)``."""
    match = _TIME.match(str(text or "").strip())
    if not match:
        return "", f"Give {TIME_HELP}."
    hour, minute = int(match.group(1)), int(match.group(2))
    if hour > 23 or minute > 59:
        return "", f"Give {TIME_HELP}."
    return f"{hour:02d}:{minute:02d}", ""


def stored_days(text) -> list[str]:
    """The days of a stored value (``"mon,tue"``), in week order; unknown words are left out."""
    held = {part.strip().lower() for part in str(text or "").split(",")}
    return [d for d in DAYS if d in held]


def show_days(days: list[str]) -> str:
    """``Mon to Fri``, ``Mon, Wed and Fri``, ``every day``."""
    days = [d for d in DAYS if d in set(days)]
    if not days:
        return ""
    if len(days) == 7:
        return "every day"
    at = DAYS.index(days[0])
    if len(days) > 2 and list(DAYS[at:at + len(days)]) == days:
        return f"{DAY_NAMES[days[0]]} to {DAY_NAMES[days[-1]]}"
    names = [DAY_NAMES[d] for d in days]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def entry_days(days: list[str]) -> str:
    """The days as a person types them: ``mon-fri``, ``mon,wed,fri``, ``daily``."""
    days = [d for d in DAYS if d in set(days)]
    if len(days) == 7:
        return "daily"
    if len(days) > 2:
        at = DAYS.index(days[0])
        if list(DAYS[at:at + len(days)]) == days:
            return f"{days[0]}-{days[-1]}"
    return ",".join(days)


def check(days_text, time_text) -> tuple[list[str], str, str]:
    """A whole setting as typed: ``(days, "HH:MM", "")``, or ``([], "", why not)``.
    Both empty is a setting too: no planned hours."""
    days_text, time_text = str(days_text or "").strip(), str(time_text or "").strip()
    if not days_text and not time_text:
        return [], "", ""
    if not days_text or not time_text:
        return [], "", "Planned hours need both the days and the time. Leave both empty for none."
    days, problem = parse_days(days_text)
    if problem:
        return [], "", problem
    clock, problem = parse_time(time_text)
    if problem:
        return [], "", problem
    return days, clock, ""


def store(conn, name: str, days: list[str], time_of_day: str, greeting: bool) -> bool:
    """Write an agent's planned hours on an open agents.db connection (the caller
    commits). A changed setting counts from now, so the day last handled is
    cleared. False when there is no such agent."""
    changed = conn.execute(
        "UPDATE agents SET ready_days=?, ready_time=?, ready_greeting=?, ready_last=NULL, "
        "updated_at=datetime('now') WHERE name=?",
        (",".join(days) or None, time_of_day or None, 1 if greeting else 0, name)).rowcount
    return changed > 0


def describe(days: list[str], time_of_day: str, greeting: bool) -> str:
    """One line for a person or an agent: what is set."""
    if not days or not time_of_day:
        return "No planned hours."
    said = "a greeting to the Primary User" if greeting else "no greeting"
    return f"Awake from {time_of_day} on {show_days(days)}, with {said}."


@dataclass(frozen=True)
class Due:
    """A planned wake that falls now."""
    planned_epoch: int      # the planned time, epoch seconds
    day: str                # its local date, YYYY-MM-DD: what is stored once it is handled
    time_of_day: str        # HH:MM as set
    awake_already: bool     # a cycle of this agent ran through the planned time: stamp the day, do not wake


def due(days: list[str], time_of_day: str, last_day: str, listen_minutes: int,
        now: datetime, last_cycle_end_epoch: float | None = None) -> Due | None:
    """The planned wake that is due at ``now`` (local time, no zone), else None.

    Due from ``LEAD_SECONDS`` before the planned time until the chat listening
    time after it has passed: a machine that was off at the time and is back
    inside that span still wakes the agent; later, the day is skipped. Once a
    day (``last_day`` is the date last handled). With chat listening off
    (0 minutes) nothing is due: the cycle would close at once.
    """
    if not days or not time_of_day or int(listen_minutes or 0) <= 0:
        return None
    clock, problem = parse_time(time_of_day)
    if problem:
        return None
    hour, minute = int(clock[:2]), int(clock[3:])
    chosen = set(days)
    # Today's time, and tomorrow's: a time just after midnight is woken for the evening before.
    for ahead in (0, 1):
        date = (now + timedelta(days=ahead)).date()
        if DAYS[date.weekday()] not in chosen:
            continue
        planned = datetime(date.year, date.month, date.day, hour, minute)
        opens = planned - timedelta(seconds=LEAD_SECONDS)
        closes = planned + timedelta(minutes=int(listen_minutes))
        if not (opens <= now < closes):
            continue
        day = date.isoformat()
        if str(last_day or "") == day:
            continue
        # A cycle that was still running at the planned time: the agent was awake then.
        awake = last_cycle_end_epoch is not None and last_cycle_end_epoch >= planned.timestamp()
        return Due(int(planned.timestamp()), day, clock, awake)
    return None
