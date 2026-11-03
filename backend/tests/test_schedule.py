from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from newsmachine.core.schedule import ScheduleSpec, due_slot, next_send

RIGA = ZoneInfo("Europe/Riga")
LEAD = timedelta(minutes=30)
CATCHUP = timedelta(hours=6)
LONG_AGO = datetime(2020, 1, 1, tzinfo=timezone.utc)


def riga(*args) -> datetime:
    return datetime(*args, tzinfo=RIGA)


def test_daily_slot_is_due_from_lead_time_onwards():
    spec = ScheduleSpec("daily", None, "09:00", "Europe/Riga")
    assert due_slot(spec, riga(2026, 11, 2, 8, 29), LEAD, CATCHUP, LONG_AGO) is None
    assert due_slot(spec, riga(2026, 11, 2, 8, 30), LEAD, CATCHUP, LONG_AGO) == riga(2026, 11, 2, 9, 0)
    # Still the same slot after the send time (runs may overrun; catch-up window).
    assert due_slot(spec, riga(2026, 11, 2, 14, 0), LEAD, CATCHUP, LONG_AGO) == riga(2026, 11, 2, 9, 0)


def test_slot_expires_after_catchup_window():
    spec = ScheduleSpec("daily", None, "09:00", "Europe/Riga")
    assert due_slot(spec, riga(2026, 11, 2, 15, 1), LEAD, CATCHUP, LONG_AGO) is None


def test_lead_crossing_midnight():
    spec = ScheduleSpec("daily", None, "00:10", "Europe/Riga")
    assert due_slot(spec, riga(2026, 11, 2, 23, 40), LEAD, CATCHUP, LONG_AGO) == riga(2026, 11, 3, 0, 10)


def test_weekly_only_on_its_weekday():
    spec = ScheduleSpec("weekly", 0, "09:00", "Europe/Riga")  # Mondays
    assert due_slot(spec, riga(2026, 11, 2, 8, 45), LEAD, CATCHUP, LONG_AGO) == riga(2026, 11, 2, 9, 0)
    assert due_slot(spec, riga(2026, 11, 3, 8, 45), LEAD, CATCHUP, LONG_AGO) is None


def test_slots_before_schedule_change_are_ignored():
    spec = ScheduleSpec("daily", None, "09:00", "Europe/Riga")
    now = riga(2026, 11, 2, 9, 10)
    assert due_slot(spec, now, LEAD, CATCHUP, not_before=riga(2026, 11, 2, 9, 5)) is None
    # Created inside the lead window: the slot still runs (immediately).
    assert due_slot(spec, now, LEAD, CATCHUP, not_before=riga(2026, 11, 2, 8, 50)) == riga(2026, 11, 2, 9, 0)


def test_next_send():
    spec = ScheduleSpec("weekly", 4, "18:30", "Europe/Riga")  # Fridays
    assert next_send(spec, riga(2026, 11, 2, 12, 0)) == riga(2026, 11, 6, 18, 30)
    assert next_send(spec, riga(2026, 11, 6, 18, 30)) == riga(2026, 11, 13, 18, 30)


def test_dst_change_keeps_local_wall_time():
    # Europe/Riga leaves summer time on 2026-10-25.
    spec = ScheduleSpec("daily", None, "09:00", "Europe/Riga")
    before = next_send(spec, riga(2026, 10, 24, 0, 0))
    after = next_send(spec, riga(2026, 10, 26, 0, 0))
    assert before.astimezone(RIGA).hour == 9 and after.astimezone(RIGA).hour == 9
    assert before.utcoffset() == after.utcoffset() == timedelta(0)  # both returned in UTC
    assert before.hour == 6 and after.hour == 7


def test_manual_topic_is_never_due():
    from datetime import datetime, timedelta, timezone

    from newsmachine.core.schedule import ScheduleSpec, due_slot, next_send

    spec = ScheduleSpec("manual", None, "08:00", "UTC")
    now = datetime(2026, 11, 3, 8, 0, tzinfo=timezone.utc)
    assert next_send(spec, now) is None
    assert due_slot(spec, now, timedelta(minutes=30), timedelta(hours=6), now - timedelta(days=2)) is None
