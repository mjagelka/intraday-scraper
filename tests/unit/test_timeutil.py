import itertools
from datetime import UTC, date, datetime

import pytest

from energy_platform.timeutil import delivery_start_utc, parse_duration_minutes, periods_in_day


@pytest.mark.parametrize(
    ("value", "minutes"),
    [("PT15M", 15), ("PT60M", 60), ("PT1H", 60), ("PT1H30M", 90), ("PT30M", 30)],
)
def test_parse_duration(value: str, minutes: int) -> None:
    assert parse_duration_minutes(value) == minutes


@pytest.mark.parametrize("value", ["", "PT", "P1D", "15M", "PT0M", "PT-5M", "PT1.5H", "PT15S"])
def test_parse_duration_rejects(value: str) -> None:
    with pytest.raises(ValueError):
        parse_duration_minutes(value)


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        (date(2026, 11, 29), 96),  # normal
        (date(2026, 3, 29), 92),  # spring forward (23 h)
        (date(2026, 10, 25), 100),  # fall back (25 h)
    ],
)
def test_periods_in_day_15min(day: date, expected: int) -> None:
    assert periods_in_day(day, 15) == expected


def test_periods_in_day_hourly() -> None:
    assert periods_in_day(date(2026, 3, 29), 60) == 23
    assert periods_in_day(date(2026, 10, 25), 60) == 25


def test_normal_day_winter() -> None:
    # CET = UTC+1: local midnight is 23:00 UTC the day before.
    assert delivery_start_utc(date(2026, 11, 29), 1, 15) == datetime(
        2026, 11, 28, 23, 0, tzinfo=UTC
    )
    assert delivery_start_utc(date(2026, 11, 29), 49, 15) == datetime(
        2026, 11, 29, 11, 0, tzinfo=UTC
    )
    assert delivery_start_utc(date(2026, 11, 29), 96, 15) == datetime(
        2026, 11, 29, 22, 45, tzinfo=UTC
    )


def test_spring_forward() -> None:
    day = date(2026, 3, 29)  # 02:00 CET -> 03:00 CEST
    assert delivery_start_utc(day, 1, 15) == datetime(2026, 3, 28, 23, 0, tzinfo=UTC)
    # 01:45 CET is index 8, 03:00 CEST (= 01:00 UTC) is index 9: no local 02:xx periods.
    assert delivery_start_utc(day, 8, 15) == datetime(2026, 3, 29, 0, 45, tzinfo=UTC)
    assert delivery_start_utc(day, 9, 15) == datetime(2026, 3, 29, 1, 0, tzinfo=UTC)
    assert delivery_start_utc(day, 92, 15) == datetime(2026, 3, 29, 21, 45, tzinfo=UTC)


def test_fall_back() -> None:
    day = date(2026, 10, 25)  # 03:00 CEST -> 02:00 CET
    assert delivery_start_utc(day, 1, 15) == datetime(2026, 10, 24, 22, 0, tzinfo=UTC)
    # Local 02:00-03:00 occurs twice: indices 9..12 (CEST) and 13..16 (CET).
    assert delivery_start_utc(day, 12, 15) == datetime(2026, 10, 25, 0, 45, tzinfo=UTC)
    assert delivery_start_utc(day, 13, 15) == datetime(2026, 10, 25, 1, 0, tzinfo=UTC)
    assert delivery_start_utc(day, 100, 15) == datetime(2026, 10, 25, 22, 45, tzinfo=UTC)


@pytest.mark.parametrize(
    ("day", "index"),
    [
        (date(2026, 11, 29), 0),
        (date(2026, 11, 29), 97),
        (date(2026, 3, 29), 93),
        (date(2026, 10, 25), 101),
    ],
)
def test_index_out_of_range(day: date, index: int) -> None:
    with pytest.raises(ValueError, match="outside"):
        delivery_start_utc(day, index, 15)


def test_consecutive_periods_are_contiguous_on_dst_days() -> None:
    for day in (date(2026, 3, 29), date(2026, 10, 25)):
        starts = [delivery_start_utc(day, i, 15) for i in range(1, periods_in_day(day, 15) + 1)]
        assert all((b - a).total_seconds() == 900 for a, b in itertools.pairwise(starts))
