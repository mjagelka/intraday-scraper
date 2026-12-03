import itertools
import json
import logging
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from tests.helpers import FIXTURES

from energy_platform.ingestion.sources.okte.parser import (
    ParseError,
    envelope,
    parse_idm_results,
)

NORMAL = "okte_idm15_2026-12-02.json"
FALL_BACK = "okte_idm15_2026-10-25_fall_back.json"
SPRING_FORWARD = "okte_idm15_2026-03-29_spring_forward.json"
AFTER_ALL = datetime(2027, 1, 1, tzinfo=UTC)


def _rows(name: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = json.loads((FIXTURES / name).read_bytes())
    return rows


def _raw(rows: list[dict[str, Any]], server_time: datetime = AFTER_ALL) -> bytes:
    return envelope(server_time, json.dumps(rows).encode())


def test_normal_day_maps_every_period() -> None:
    prices = parse_idm_results(_raw(_rows(NORMAL)))
    assert len(prices) == 96
    first = prices[0]
    assert (first.source, first.market, first.currency) == ("okte", "intraday_continuous", "EUR")
    assert first.delivery_start == datetime(2026, 12, 1, 23, 0, tzinfo=UTC)
    assert first.duration_minutes == 15


def test_price_is_the_volume_weighted_average_and_volume_is_mwh() -> None:
    row = _rows(NORMAL)[0]
    price = parse_idm_results(_raw([row]))[0]
    assert price.price == Decimal(str(row["priceWeightedAverage"]))
    # OKTE reports MW over the period; a 15-minute period is a quarter of an hour.
    assert price.traded_volume == Decimal(str(row["successfulVolume"])) * Decimal("0.25")


@pytest.mark.parametrize(("fixture", "count"), [(SPRING_FORWARD, 92), (FALL_BACK, 100)])
def test_dst_days_have_92_and_100_distinct_consecutive_periods(fixture: str, count: int) -> None:
    prices = parse_idm_results(_raw(_rows(fixture)))
    assert len(prices) == count
    starts = [p.delivery_start for p in prices]
    assert all(b - a == timedelta(minutes=15) for a, b in itertools.pairwise(starts))


def test_periods_that_have_not_started_are_dropped() -> None:
    cutoff = datetime(2026, 12, 2, 12, 0, tzinfo=UTC)
    prices = parse_idm_results(_raw(_rows(NORMAL), cutoff))
    assert prices
    assert max(p.delivery_start for p in prices) == cutoff  # a period starting now is included
    assert len(prices) == 53  # 2026-12-01T23:00Z .. 2026-12-02T12:00Z inclusive


def test_period_without_trades_is_skipped_quietly(caplog: pytest.LogCaptureFixture) -> None:
    rows = _rows(NORMAL)[:3]
    rows[1] = {**rows[1], "priceWeightedAverage": None, "successfulVolume": 0.0}
    with caplog.at_level(logging.WARNING):
        prices = parse_idm_results(_raw(rows))
    assert [p.delivery_start for p in prices] == [
        datetime.fromisoformat(rows[0]["deliveryStart"]),
        datetime.fromisoformat(rows[2]["deliveryStart"]),
    ]
    assert not caplog.records  # not an anomaly: nothing traded, nothing to store


def test_missing_volume_is_stored_without_volume() -> None:
    rows = [{**_rows(NORMAL)[0], "successfulVolume": None}]
    assert parse_idm_results(_raw(rows))[0].traded_volume is None


def test_malformed_item_is_skipped_with_a_warning(caplog: pytest.LogCaptureFixture) -> None:
    rows = _rows(NORMAL)[:3]
    rows[1] = {**rows[1], "priceWeightedAverage": "n/a"}
    del rows[2]["deliveryStart"]
    with caplog.at_level(logging.WARNING):
        prices = parse_idm_results(_raw(rows))
    assert len(prices) == 1
    assert len([r for r in caplog.records if r.levelno == logging.WARNING]) == 2


def test_parse_is_deterministic() -> None:
    raw = _raw(_rows(NORMAL))
    assert parse_idm_results(raw) == parse_idm_results(raw)


@pytest.mark.parametrize(
    "raw",
    [b"not json", b'{"results": []}', b'{"server_time": "2026-12-02T00:00:00+00:00"}'],
)
def test_unusable_envelope_raises(raw: bytes) -> None:
    with pytest.raises(ParseError):
        parse_idm_results(raw)


def test_results_that_are_not_a_list_raise() -> None:
    raw = b'{"server_time": "2026-12-02T00:00:00+00:00", "results": {"error": "x"}}'
    with pytest.raises(ParseError):
        parse_idm_results(raw)


def test_server_time_without_offset_raises() -> None:
    raw = b'{"server_time": "2026-12-02T12:00:00", "results": []}'
    with pytest.raises(ParseError):
        parse_idm_results(raw)


def test_row_that_is_not_a_15_minute_period_is_skipped(caplog: pytest.LogCaptureFixture) -> None:
    rows = _rows(NORMAL)[:2]
    rows[1] = {**rows[1], "deliveryEnd": "2026-12-02T00:00:00Z"}  # a 60-minute row
    with caplog.at_level(logging.WARNING):
        prices = parse_idm_results(_raw(rows))
    assert len(prices) == 1
    assert len(caplog.records) == 1
