"""Normalized market price record shared by all scrapers."""

from datetime import UTC, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class MarketPrice(BaseModel):
    """One price observation for one delivery period.

    The natural key is ``(source, market, delivery_start, duration_minutes)``.
    ``retrieved_at`` is deliberately absent: it is assigned by the database on first insert.
    """

    model_config = ConfigDict(frozen=True)

    source: str = Field(min_length=1, max_length=64)
    market: str = Field(min_length=1, max_length=64)
    delivery_start: datetime  # timezone-aware, UTC
    duration_minutes: int = Field(gt=0, le=1440)
    price: Decimal = Field(allow_inf_nan=False)
    currency: str = Field(min_length=3, max_length=3, pattern=r"^[A-Z]{3}$")
    traded_volume: Decimal | None = Field(default=None, ge=0, allow_inf_nan=False)

    @field_validator("delivery_start")
    @classmethod
    def _must_be_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("delivery_start must be timezone-aware")
        return value.astimezone(UTC)

    @property
    def natural_key(self) -> tuple[str, str, datetime, int]:
        return (self.source, self.market, self.delivery_start, self.duration_minutes)
