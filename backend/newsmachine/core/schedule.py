"""Pure schedule math: when is a topic's report due, and when must research start."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


@dataclass(frozen=True)
class ScheduleSpec:
    cadence: str  # "daily" | "weekly" | "manual" (only when started by hand: never due)
    weekday: int | None  # 0 = Monday
    send_time: str  # "HH:MM"
    timezone: str

    @classmethod
    def of(cls, topic) -> ScheduleSpec:
        return cls(topic.cadence, topic.weekday, topic.send_time, topic.timezone)


def parse_hhmm(value: str) -> time:
    hours, minutes = value.split(":")
    return time(int(hours), int(minutes))


def _send_times_between(spec: ScheduleSpec, start: datetime, end: datetime) -> Iterator[datetime]:
    """Yield the spec's send times (UTC) that fall in [start, end], in order."""
    if spec.cadence == "manual":
        return
    tz = ZoneInfo(spec.timezone)
    at = parse_hhmm(spec.send_time)
    day: date = start.astimezone(tz).date() - timedelta(days=1)
    last_day: date = end.astimezone(tz).date() + timedelta(days=1)
    while day <= last_day:
        if spec.cadence == "daily" or day.weekday() == spec.weekday:
            # zoneinfo resolves DST gaps/overlaps via fold=0; good enough for a news schedule.
            send = datetime.combine(day, at, tzinfo=tz).astimezone(timezone.utc)
            if start <= send <= end:
                yield send
        day += timedelta(days=1)


def due_slot(
    spec: ScheduleSpec,
    now: datetime,
    lead: timedelta,
    catchup: timedelta,
    not_before: datetime,
) -> datetime | None:
    """The most recent send time whose research window has opened and that is still worth running.

    A slot is due when ``send - lead <= now``. It stays due until ``send + catchup`` so a run
    missed while the server was down still happens. Slots before ``not_before`` (the moment the
    schedule was last edited) are ignored.
    """
    candidates = [
        send
        for send in _send_times_between(spec, now - catchup, now + lead)
        if send - lead <= now and send >= not_before
    ]
    return candidates[-1] if candidates else None


def next_send(spec: ScheduleSpec, now: datetime) -> datetime | None:
    """The next send time strictly after ``now`` (None for a manual topic)."""
    horizon = timedelta(days=8)
    return next((s for s in _send_times_between(spec, now, now + horizon) if s > now), None)
