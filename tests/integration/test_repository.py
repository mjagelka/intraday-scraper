from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from energy_platform.database.repository import MarketPriceRepository
from energy_platform.schemas import MarketPrice

T0 = datetime(2026, 11, 29, 11, 0, tzinfo=UTC)


def _price(offset: int = 0, price: str = "100.5", **kw: object) -> MarketPrice:
    base: dict[str, object] = {
        "source": "ote",
        "market": "intraday_continuous",
        "delivery_start": T0 + timedelta(minutes=15 * offset),
        "duration_minutes": 15,
        "price": Decimal(price),
        "currency": "EUR",
        "traded_volume": Decimal("12.345"),
    }
    base.update(kw)
    return MarketPrice(**base)


async def test_insert_and_read_back_exactly(session: AsyncSession) -> None:
    repo = MarketPriceRepository(session)
    assert await repo.insert_new([_price(0), _price(1, traded_volume=None)]) == 2
    await session.commit()
    rows = (
        await session.execute(
            text(
                "SELECT price, traded_volume, currency, delivery_start, retrieved_at "
                "FROM market_prices ORDER BY delivery_start"
            )
        )
    ).all()
    assert rows[0].price == Decimal("100.5")
    assert rows[0].traded_volume == Decimal("12.345")
    assert rows[1].traded_volume is None
    assert rows[0].delivery_start == T0
    assert rows[0].delivery_start.utcoffset() == timedelta(0)
    assert rows[0].retrieved_at.tzinfo is not None


async def test_insert_empty_is_noop(session: AsyncSession) -> None:
    assert await MarketPriceRepository(session).insert_new([]) == 0


async def test_duplicates_ignored_and_existing_row_unchanged(session: AsyncSession) -> None:
    repo = MarketPriceRepository(session)
    assert await repo.insert_new([_price(0, "100.5")]) == 1
    await session.commit()
    first = (await session.execute(text("SELECT price, retrieved_at FROM market_prices"))).one()

    # Same key, different value + later insertion: must be ignored entirely.
    assert await repo.insert_new([_price(0, "999"), _price(1)]) == 1
    await session.commit()

    rows = (
        await session.execute(
            text("SELECT price, retrieved_at FROM market_prices ORDER BY delivery_start")
        )
    ).all()
    assert len(rows) == 2
    assert rows[0].price == first.price == Decimal("100.5")
    assert rows[0].retrieved_at == first.retrieved_at


async def test_duplicate_within_one_batch(session: AsyncSession) -> None:
    repo = MarketPriceRepository(session)
    assert await repo.insert_new([_price(0), _price(0)]) == 1


async def test_same_start_different_duration_or_market_are_distinct(
    session: AsyncSession,
) -> None:
    repo = MarketPriceRepository(session)
    inserted = await repo.insert_new(
        [_price(0), _price(0, duration_minutes=60), _price(0, market="intraday_auction_ida1")]
    )
    assert inserted == 3


async def test_latest_delivery_start(session: AsyncSession) -> None:
    repo = MarketPriceRepository(session)
    assert await repo.latest_delivery_start("ote", "intraday_continuous") is None
    await repo.insert_new([_price(2), _price(0), _price(5, market="other")])
    await session.commit()
    assert await repo.latest_delivery_start("ote", "intraday_continuous") == T0 + timedelta(
        minutes=30
    )
