"""Reads and writes of ``market_prices``. Insert-only: rows are never updated."""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from energy_platform.database.models import MarketPriceRow
from energy_platform.schemas import MarketPrice


class MarketPriceRepository:
    """Persistence for ``MarketPrice``. Records are immutable: there is no update path."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def insert_new(self, prices: Sequence[MarketPrice]) -> int:
        """Insert records, ignoring any whose natural key exists. Returns the number inserted.

        ``ON CONFLICT DO NOTHING`` keeps existing rows (and their ``retrieved_at``) untouched.
        The caller owns the transaction (commit).
        """
        if not prices:
            return 0
        stmt = (
            insert(MarketPriceRow)
            .values([p.model_dump() for p in prices])
            .on_conflict_do_nothing()
            .returning(MarketPriceRow.delivery_start)
        )
        result = await self._session.execute(stmt)
        return len(result.all())

    async def latest_delivery_start(self, source: str, market: str) -> datetime | None:
        """Latest stored ``delivery_start`` for a scraper, or ``None`` if nothing is stored."""
        stmt = (
            select(MarketPriceRow.delivery_start)
            .where(MarketPriceRow.source == source, MarketPriceRow.market == market)
            .order_by(MarketPriceRow.delivery_start.desc())
            .limit(1)
        )
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def list_prices(
        self,
        *,
        source: str | None = None,
        market: str | None = None,
        start_from: datetime | None = None,
        start_to: datetime | None = None,
        duration_minutes: int | None = None,
        limit: int,
        offset: int = 0,
        descending: bool = False,
    ) -> Sequence[MarketPriceRow]:
        """Filtered, ordered, paged read; ``start_from``/``start_to`` are inclusive bounds."""
        stmt = select(MarketPriceRow)
        if source is not None:
            stmt = stmt.where(MarketPriceRow.source == source)
        if market is not None:
            stmt = stmt.where(MarketPriceRow.market == market)
        if start_from is not None:
            stmt = stmt.where(MarketPriceRow.delivery_start >= start_from)
        if start_to is not None:
            stmt = stmt.where(MarketPriceRow.delivery_start <= start_to)
        if duration_minutes is not None:
            stmt = stmt.where(MarketPriceRow.duration_minutes == duration_minutes)
        direction = (
            MarketPriceRow.delivery_start.desc if descending else MarketPriceRow.delivery_start.asc
        )
        # Remaining key columns make the order total, so paging is stable across requests.
        stmt = stmt.order_by(
            direction(),
            MarketPriceRow.source,
            MarketPriceRow.market,
            MarketPriceRow.duration_minutes,
        )
        result = await self._session.execute(stmt.limit(limit).offset(offset))
        return result.scalars().all()
