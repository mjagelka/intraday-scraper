"""SQLAlchemy model of the single ``market_prices`` table (migration: ``migrations/versions``)."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, Numeric, SmallInteger, String, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class MarketPriceRow(Base):
    """One immutable price observation. The natural key is the primary key (no surrogate id).

    The time column is part of the key so the table can become a TimescaleDB hypertable later.
    """

    __tablename__ = "market_prices"

    source: Mapped[str] = mapped_column(String(64), primary_key=True)
    market: Mapped[str] = mapped_column(String(64), primary_key=True)
    delivery_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    duration_minutes: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    price: Mapped[Decimal] = mapped_column(Numeric, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    traded_volume: Mapped[Decimal | None] = mapped_column(Numeric, nullable=True)
    # Set once by the database on first insert; rows are never updated.
    retrieved_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
