"""Leave-day arithmetic: weekends and company holidays don't count."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta


def working_days(start: date, end: date, holidays: Iterable[date]) -> list[date]:
    """Days between `start` and `end` (inclusive) that are weekdays and not holidays."""
    off = set(holidays)
    days: list[date] = []
    day = start
    while day <= end:
        if day.weekday() < 5 and day not in off:
            days.append(day)
        day += timedelta(days=1)
    return days
