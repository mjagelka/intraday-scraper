from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from energy_platform.schemas import MarketPrice


def _kwargs(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "source": "ote",
        "market": "intraday_continuous",
        "delivery_start": datetime(2026, 11, 29, 11, 0, tzinfo=UTC),
        "duration_minutes": 15,
        "price": Decimal("183.02"),
        "currency": "EUR",
        "traded_volume": Decimal("115.450"),
    }
    base.update(overrides)
    return base


def test_valid() -> None:
    p = MarketPrice(**_kwargs())
    assert p.natural_key == (
        "ote",
        "intraday_continuous",
        datetime(2026, 11, 29, 11, tzinfo=UTC),
        15,
    )


def test_volume_optional() -> None:
    assert MarketPrice(**_kwargs(traded_volume=None)).traded_volume is None


def test_naive_datetime_rejected() -> None:
    with pytest.raises(ValidationError):
        MarketPrice(**_kwargs(delivery_start=datetime(2026, 11, 29, 11, 0)))


def test_non_utc_datetime_normalized_to_utc() -> None:
    local = datetime(2026, 11, 29, 12, 0, tzinfo=timezone(timedelta(hours=1)))
    assert MarketPrice(**_kwargs(delivery_start=local)).delivery_start == datetime(
        2026, 11, 29, 11, 0, tzinfo=UTC
    )


@pytest.mark.parametrize(
    "overrides",
    [
        {"duration_minutes": 0},
        {"price": Decimal("NaN")},
        {"price": Decimal("Infinity")},
        {"traded_volume": Decimal("-1")},
        {"currency": "eur"},
        {"currency": "EURO"},
        {"source": ""},
    ],
)
def test_invalid_rejected(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        MarketPrice(**_kwargs(**overrides))


def test_negative_price_allowed() -> None:
    assert MarketPrice(**_kwargs(price=Decimal("-12.5"))).price == Decimal("-12.5")
