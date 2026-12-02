from collections.abc import AsyncIterator

import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from energy_platform.ingestion.locking import create_lock_engine, lock_key, try_advisory_lock

KEY = lock_key("ote", "intraday_continuous")


@pytest_asyncio.fixture
async def lock_engine(database_url: str) -> AsyncIterator[AsyncEngine]:
    engine = create_lock_engine(database_url)
    yield engine
    await engine.dispose()


async def test_second_acquirer_refused_while_first_holds(lock_engine: AsyncEngine) -> None:
    async with try_advisory_lock(lock_engine, KEY) as first:
        assert first is True
        async with try_advisory_lock(lock_engine, KEY) as second:
            assert second is False
    async with try_advisory_lock(lock_engine, KEY) as again:
        assert again is True  # released on exit


async def test_different_scrapers_do_not_block_each_other(lock_engine: AsyncEngine) -> None:
    other = lock_key("ote", "intraday_auction_ida1")
    async with try_advisory_lock(lock_engine, KEY) as a, try_advisory_lock(lock_engine, other) as b:
        assert a and b


async def test_lock_released_when_holder_exception_propagates(lock_engine: AsyncEngine) -> None:
    with pytest.raises(RuntimeError):
        async with try_advisory_lock(lock_engine, KEY):
            raise RuntimeError("boom")
    async with try_advisory_lock(lock_engine, KEY) as acquired:
        assert acquired is True


async def test_lock_released_when_holder_connection_dies(
    database_url: str, lock_engine: AsyncEngine
) -> None:
    """Failover: a holder whose connection is terminated loses the lock; the other takes over."""
    admin = create_async_engine(database_url, isolation_level="AUTOCOMMIT")
    holder = create_lock_engine(database_url)
    try:
        async with holder.connect() as conn:
            await conn.execute(text("SELECT pg_advisory_lock(CAST(:k AS bigint))"), {"k": KEY})
            pid = (await conn.execute(text("SELECT pg_backend_pid()"))).scalar_one()
            async with try_advisory_lock(lock_engine, KEY) as blocked:
                assert blocked is False
            async with admin.connect() as a:
                await a.execute(text("SELECT pg_terminate_backend(:pid)"), {"pid": pid})
            async with try_advisory_lock(lock_engine, KEY) as taken_over:
                assert taken_over is True
    finally:
        await holder.dispose()
        await admin.dispose()
