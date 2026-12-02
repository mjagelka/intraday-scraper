import asyncio
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from tests.helpers import FixtureOte

from energy_platform.config import Settings
from energy_platform.ingestion.locking import create_lock_engine, lock_key, try_advisory_lock
from energy_platform.worker import Worker

# Latest period in the fixture starts 12:30 UTC on 2026-11-30 -> next trigger 12:46:00 UTC.
T_EMPTY = datetime(2026, 11, 30, 12, 20, tzinfo=UTC)
T_BEFORE_NEXT = datetime(2026, 11, 30, 12, 40, tzinfo=UTC)
T_AFTER_NEXT = datetime(2026, 11, 30, 12, 47, tzinfo=UTC)


class Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


WorkerFactory = Callable[[FixtureOte, Clock], Worker]


@pytest_asyncio.fixture
async def make_worker(
    session: AsyncSession, database_url: str, tmp_path: Path
) -> AsyncIterator[WorkerFactory]:
    engines: list[AsyncEngine] = []

    def factory(ote: FixtureOte, clock: Clock) -> Worker:
        lock_engine = create_lock_engine(database_url)
        engines.append(lock_engine)
        settings = Settings(
            database_url=database_url,
            worker_retry_seconds=60,
            worker_heartbeat_path=str(tmp_path / "hb"),
        )
        assert session.bind is not None
        return Worker(
            [ote.scraper(publication_offset_seconds=60)],
            async_sessionmaker(session.bind, expire_on_commit=False),
            lock_engine,
            settings,
            clock,
        )

    yield factory
    for engine in engines:
        await engine.dispose()


async def test_empty_db_runs_now_then_waits_for_next_publication(
    make_worker: WorkerFactory,
) -> None:
    ote, clock = FixtureOte(), Clock(T_EMPTY)
    worker = make_worker(ote, clock)
    next_due = await worker.run_once()
    assert len(ote.requests) == 1
    assert next_due == datetime(2026, 11, 30, 12, 46, tzinfo=UTC)

    clock.now = T_BEFORE_NEXT
    await worker.run_once()
    assert len(ote.requests) == 1  # not due yet


async def test_due_after_publication_time(make_worker: WorkerFactory) -> None:
    ote, clock = FixtureOte(), Clock(T_EMPTY)
    worker = make_worker(ote, clock)
    await worker.run_once()
    clock.now = T_AFTER_NEXT
    await worker.run_once()
    assert len(ote.requests) == 2


async def test_no_tight_loop_when_no_new_data(make_worker: WorkerFactory) -> None:
    """Overdue scraper whose runs bring nothing new is retried only every retry interval."""
    ote, clock = FixtureOte(), Clock(T_EMPTY)
    worker = make_worker(ote, clock)
    await worker.run_once()
    clock.now = T_AFTER_NEXT
    await worker.run_once()  # runs, finds nothing new (fixture is static)
    assert len(ote.requests) == 2
    for seconds in (1, 30, 59):
        clock.now = T_AFTER_NEXT + timedelta(seconds=seconds)
        await worker.run_once()
        assert len(ote.requests) == 2
    clock.now = T_AFTER_NEXT + timedelta(seconds=61)
    await worker.run_once()
    assert len(ote.requests) == 3


async def test_failed_run_is_retried_after_retry_interval_only(make_worker: WorkerFactory) -> None:
    ote, clock = FixtureOte(status=503), Clock(T_EMPTY)
    worker = make_worker(ote, clock)
    await worker.run_once()
    clock.now = T_EMPTY + timedelta(seconds=30)
    await worker.run_once()
    assert len(ote.requests) == 1
    ote.status = 200
    clock.now = T_EMPTY + timedelta(seconds=61)
    await worker.run_once()
    assert len(ote.requests) == 2


async def test_source_retry_after_extends_back_off(make_worker: WorkerFactory) -> None:
    ote, clock = FixtureOte(status=429), Clock(T_EMPTY)
    ote.headers = {"Retry-After": "300"}
    worker = make_worker(ote, clock)
    await worker.run_once()
    ote.status = 200
    clock.now = T_EMPTY + timedelta(seconds=120)  # past the retry interval, within Retry-After
    await worker.run_once()
    assert len(ote.requests) == 1
    clock.now = T_EMPTY + timedelta(seconds=301)
    await worker.run_once()
    assert len(ote.requests) == 2


async def test_two_workers_one_scraper_run_per_trigger(make_worker: WorkerFactory) -> None:
    ote, clock = FixtureOte(), Clock(T_EMPTY)
    a, b = make_worker(ote, clock), make_worker(ote, clock)
    await asyncio.gather(a.run_once(), b.run_once())
    assert len(ote.requests) == 1


async def test_lock_held_elsewhere_skips_run_and_backs_off_briefly(
    make_worker: WorkerFactory, database_url: str
) -> None:
    ote, clock = FixtureOte(), Clock(T_EMPTY)
    worker = make_worker(ote, clock)
    holder = create_lock_engine(database_url)
    try:
        async with try_advisory_lock(holder, lock_key("ote", "intraday_continuous")) as held:
            assert held
            await worker.run_once()
            assert ote.requests == []
        clock.now = T_EMPTY + timedelta(seconds=6)  # past the short lock-busy back-off
        await worker.run_once()
        assert len(ote.requests) == 1
    finally:
        await holder.dispose()


async def test_run_forever_touches_heartbeat_and_stops_on_event(
    make_worker: WorkerFactory, tmp_path: Path
) -> None:
    ote, clock = FixtureOte(), Clock(T_EMPTY)
    worker = make_worker(ote, clock)
    stop = asyncio.Event()
    task = asyncio.create_task(worker.run_forever(stop))
    await asyncio.sleep(0.5)
    stop.set()
    await asyncio.wait_for(task, timeout=5)
    assert (tmp_path / "hb").exists()
    assert len(ote.requests) == 1
