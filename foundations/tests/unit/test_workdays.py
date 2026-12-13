from datetime import date

from peopledesk.workdays import working_days


def test_weekends_and_holidays_are_not_charged() -> None:
    # Wed 23 Dec 2026 to Sun 27 Dec 2026; 25 Dec is a holiday.
    days = working_days(date(2026, 12, 23), date(2026, 12, 27), [date(2026, 12, 25)])
    assert days == [date(2026, 12, 23), date(2026, 12, 24)]


def test_single_weekend_day_charges_nothing() -> None:
    assert working_days(date(2026, 12, 26), date(2026, 12, 26), []) == []
