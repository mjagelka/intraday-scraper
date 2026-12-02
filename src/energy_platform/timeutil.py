"""Time helpers: ISO 8601 durations and market-local period index -> UTC conversion."""

import re
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

PRAGUE = ZoneInfo("Europe/Prague")

_DURATION_RE = re.compile(r"^PT(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?$")


def parse_duration_minutes(value: str) -> int:
    """Parse a time-only ISO 8601 duration (``PT15M``, ``PT60M``, ``PT1H``, ``PT1H30M``)."""
    match = _DURATION_RE.match(value.strip())
    if match is None or (match["hours"] is None and match["minutes"] is None):
        raise ValueError(f"unsupported ISO 8601 duration: {value!r}")
    minutes = int(match["hours"] or 0) * 60 + int(match["minutes"] or 0)
    if minutes <= 0:
        raise ValueError(f"duration must be positive: {value!r}")
    return minutes


def _local_midnight_utc(day: date, tz: ZoneInfo) -> datetime:
    # Midnight is never ambiguous or skipped in Europe/Prague (DST changes happen at 02:00/03:00),
    # but we convert to UTC straight away so all further arithmetic is in absolute time.
    return datetime.combine(day, time.min, tzinfo=tz).astimezone(UTC)


def periods_in_day(day: date, duration_minutes: int, tz: ZoneInfo = PRAGUE) -> int:
    """Number of delivery periods in a local day (15 min: 96, or 92/100 on DST days)."""
    length = _local_midnight_utc(day + timedelta(days=1), tz) - _local_midnight_utc(day, tz)
    total_minutes = int(length.total_seconds() // 60)
    if total_minutes % duration_minutes != 0:
        raise ValueError(f"{duration_minutes} min does not divide a {total_minutes} min day")
    return total_minutes // duration_minutes


def delivery_start_utc(
    day: date, period_index: int, duration_minutes: int, tz: ZoneInfo = PRAGUE
) -> datetime:
    """UTC start of the 1-based ``period_index`` of local delivery ``day``.

    Computed as (local midnight in UTC) + (index - 1) * duration, so DST days need no special case.
    Raises ``ValueError`` if the index is outside the day's range.
    """
    count = periods_in_day(day, duration_minutes, tz)
    if not 1 <= period_index <= count:
        raise ValueError(f"period index {period_index} outside 1..{count} for {day}")
    return _local_midnight_utc(day, tz) + timedelta(minutes=(period_index - 1) * duration_minutes)
