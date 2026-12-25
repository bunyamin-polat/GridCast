from datetime import date
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from gridcast.core.calendar import hours_in_days

NEW_YORK = ZoneInfo("America/New_York")


@pytest.mark.parametrize(
    ("day", "expected"),
    [(date(2025, 3, 9), 23), (date(2025, 6, 1), 24), (date(2025, 11, 2), 25)],
    ids=["clocks-forward", "normal", "clocks-back"],
)
def test_dst_days_have_23_or_25_hours(day: date, expected: int) -> None:
    hours = hours_in_days(day, day, NEW_YORK)

    assert len(hours) == expected
    assert hours.is_unique


def test_hours_start_at_local_midnight_in_utc() -> None:
    hours = hours_in_days(date(2025, 1, 1), date(2025, 1, 2), NEW_YORK)

    assert hours[0] == pd.Timestamp("2025-01-01 05:00", tz="UTC")
    assert hours[-1] == pd.Timestamp("2025-01-03 04:00", tz="UTC")
