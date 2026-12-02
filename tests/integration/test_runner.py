from datetime import UTC, datetime
from decimal import Decimal

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from tests.helpers import FixtureOte

from energy_platform.ingestion.runner import run_scraper
from energy_platform.ingestion.sources.ote.scraper import OteIntradayScraper

NOW = datetime(2026, 11, 30, 12, 20, tzinfo=UTC)


@pytest.fixture
def factory(session: AsyncSession) -> async_sessionmaker[AsyncSession]:
    assert session.bind is not None
    return async_sessionmaker(session.bind, expire_on_commit=False)


async def _count(session: AsyncSession) -> int:
    return int((await session.execute(text("SELECT count(*) FROM market_prices"))).scalar_one())


async def test_end_to_end_inserts_fixture_data(
    session: AsyncSession, factory: async_sessionmaker[AsyncSession]
) -> None:
    ote = FixtureOte()
    result = await run_scraper(ote.scraper(), factory, NOW)
    assert result.success
    assert (result.parsed, result.inserted, result.duplicates) == (151, 151, 0)
    assert await _count(session) == 151
    assert result.latest_delivery_start == datetime(2026, 11, 30, 12, 30, tzinfo=UTC)
    # The request covered yesterday..today in Prague dates.
    body = ote.requests[0].content.decode()
    assert "<pub:StartDate>2026-11-29</pub:StartDate>" in body
    assert "<pub:EndDate>2026-11-30</pub:EndDate>" in body
    first = (
        await session.execute(
            text(
                "SELECT price, traded_volume, currency FROM market_prices "
                "WHERE delivery_start = '2026-11-28T23:00:00Z'"
            )
        )
    ).one()
    assert (first.price, first.traded_volume, first.currency) == (
        Decimal("183.02"),
        Decimal("115.450"),
        "EUR",
    )


async def test_second_run_is_idempotent_and_preserves_retrieved_at(
    session: AsyncSession, factory: async_sessionmaker[AsyncSession]
) -> None:
    scraper = FixtureOte().scraper()
    await run_scraper(scraper, factory, NOW)
    before = (
        await session.execute(
            text("SELECT delivery_start, retrieved_at FROM market_prices ORDER BY delivery_start")
        )
    ).all()
    result = await run_scraper(scraper, factory, NOW)
    assert (result.success, result.inserted, result.duplicates) == (True, 0, 151)
    after = (
        await session.execute(
            text("SELECT delivery_start, retrieved_at FROM market_prices ORDER BY delivery_start")
        )
    ).all()
    assert after == before


async def test_outage_recovery_backfills_only_missing_periods(
    session: AsyncSession, factory: async_sessionmaker[AsyncSession]
) -> None:
    scraper = FixtureOte().scraper()
    await run_scraper(scraper, factory, NOW)
    await session.execute(
        text("DELETE FROM market_prices WHERE delivery_start >= '2026-11-30T11:00:00Z'")
    )
    await session.commit()
    remaining = await _count(session)
    assert remaining < 151
    result = await run_scraper(scraper, factory, NOW)
    assert result.inserted == 151 - remaining
    assert await _count(session) == 151


@pytest.mark.parametrize("status", [500, 404])
async def test_http_failure_writes_nothing_and_does_not_raise(
    session: AsyncSession, factory: async_sessionmaker[AsyncSession], status: int
) -> None:
    result = await run_scraper(FixtureOte(status=status).scraper(), factory, NOW)
    assert not result.success
    assert result.error is not None and str(status) in result.error
    assert await _count(session) == 0


async def test_unparseable_response_writes_nothing(
    session: AsyncSession, factory: async_sessionmaker[AsyncSession]
) -> None:
    ote = FixtureOte()
    ote.body = b"<html>maintenance</html>"
    result = await run_scraper(ote.scraper(), factory, NOW)
    assert not result.success
    assert await _count(session) == 0


async def test_missing_price_item_is_skipped_rest_saved(
    session: AsyncSession, factory: async_sessionmaker[AsyncSession]
) -> None:
    result = await run_scraper(FixtureOte("ote_im_missing_price.xml").scraper(), factory, NOW)
    assert (result.success, result.parsed, result.inserted) == (True, 150, 150)
    # ...and once OTE serves a valid item for that period, a later run fills only that gap.
    result = await run_scraper(FixtureOte().scraper(), factory, NOW)
    assert (result.inserted, result.duplicates) == (1, 150)
    assert await _count(session) == 151


async def test_wrong_source_in_output_is_rejected(
    session: AsyncSession, factory: async_sessionmaker[AsyncSession]
) -> None:
    class Misdeclared(OteIntradayScraper):
        market = "something_else"  # parser still emits intraday_continuous records

    base = FixtureOte().scraper()
    scraper = Misdeclared(base._client)
    result = await run_scraper(scraper, factory, NOW)
    assert not result.success
    assert await _count(session) == 0
