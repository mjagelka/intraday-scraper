"""Ingestion worker: loops over the registered scrapers; an advisory lock picks one replica."""

import asyncio
import contextlib
import logging
import signal
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from energy_platform.config import Settings, get_settings
from energy_platform.database.repository import MarketPriceRepository
from energy_platform.database.session import create_engine, create_session_factory
from energy_platform.ingestion.base import MAX_RETRY_AFTER_SECONDS, BaseScraper
from energy_platform.ingestion.locking import create_lock_engine, lock_key, try_advisory_lock
from energy_platform.ingestion.registry import build_scrapers
from energy_platform.ingestion.runner import run_scraper
from energy_platform.logging_config import configure_logging

logger = logging.getLogger(__name__)

LOCK_BUSY_BACKOFF_SECONDS = 5  # re-check soon: the lock holder may crash and release it


def utc_now() -> datetime:
    return datetime.now(UTC)


def not_before_after_attempt(attempted_at: datetime, retry_seconds: int) -> datetime:
    """After any run (failed, or with no new rows) wait at least ``retry_seconds``."""
    return attempted_at + timedelta(seconds=retry_seconds)


def compute_due_at(next_trigger: datetime, not_before: datetime | None) -> datetime:
    """A scraper is due at its own trigger time, but never before the retry back-off ends."""
    return next_trigger if not_before is None else max(next_trigger, not_before)


class Worker:
    """Runs every registered scraper when it is due.

    One pass (``run_once``), per scraper: ask the database when it is due; if due, try its advisory
    lock (only one replica gets it); re-check "still due" under the lock; run it; remember a
    back-off so a failed or empty run is not retried in a tight loop. ``run_forever`` repeats the
    pass and sleeps until the earliest due time.
    """

    def __init__(
        self,
        scrapers: list[BaseScraper],
        session_factory: async_sessionmaker[AsyncSession],
        lock_engine: AsyncEngine,
        settings: Settings,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._scrapers = scrapers
        self._sessions = session_factory
        self._lock_engine = lock_engine
        self._settings = settings
        self._clock = clock
        # "source:market" -> earliest time this replica may run the scraper again (retry back-off,
        # rate-limit floor, Retry-After, lock-busy delay). In memory only: losing it on restart
        # costs at most one extra immediate run.
        self._not_before: dict[str, datetime] = {}

    async def _due_at(self, scraper: BaseScraper) -> datetime:
        """Earliest run time: the scraper trigger (from stored data), after any back-off."""
        now = self._clock()
        async with self._sessions() as session:
            latest = await MarketPriceRepository(session).latest_delivery_start(
                scraper.source, scraper.market
            )
        trigger = scraper.next_trigger(latest, now)
        return compute_due_at(trigger, self._not_before.get(f"{scraper.source}:{scraper.market}"))

    async def _run_if_due(self, scraper: BaseScraper) -> None:
        name = f"{scraper.source}:{scraper.market}"
        fields = {"source": scraper.source, "market": scraper.market}
        async with try_advisory_lock(
            self._lock_engine, lock_key(scraper.source, scraper.market)
        ) as acquired:
            if not acquired:
                logger.info(
                    "lock busy, skipping", extra={"event": "lock", "acquired": False, **fields}
                )
                # Another replica is running it. Look again soon (it may crash and free the lock)
                # instead of waiting for the scraper's next trigger.
                self._not_before[name] = self._clock() + timedelta(
                    seconds=LOCK_BUSY_BACKOFF_SECONDS
                )
                return
            # The other replica may have just finished the run: re-check against the database.
            if await self._due_at(scraper) > self._clock():
                logger.info(
                    "no longer due, skipping",
                    extra={"event": "lock", "acquired": True, "due": False, **fields},
                )
                return
            logger.info(
                "lock acquired", extra={"event": "lock", "acquired": True, "due": True, **fields}
            )
            attempted_at = self._clock()
            # The scraper's own rate-limit floor applies whatever ``next_trigger`` says.
            floor = max(self._settings.worker_retry_seconds, scraper.min_interval_seconds)
            self._not_before[name] = not_before_after_attempt(attempted_at, floor)
            result = await run_scraper(scraper, self._sessions, attempted_at)
            # Set before the run so a crash mid-run still backs off; widened if the source
            # answered 429 with a longer Retry-After (capped).
            if result.retry_after_seconds is not None:  # the source asked us to slow down
                backoff = min(max(floor, result.retry_after_seconds), MAX_RETRY_AFTER_SECONDS)
                self._not_before[name] = not_before_after_attempt(self._clock(), backoff)

    async def run_once(self) -> datetime | None:
        """One pass over all scrapers. Returns the earliest next due time (None: no scrapers)."""
        earliest: datetime | None = None
        for scraper in self._scrapers:
            try:
                due = await self._due_at(scraper)
                if due <= self._clock():
                    await self._run_if_due(scraper)
                    due = await self._due_at(scraper)  # the run changed the data and the back-off
            except Exception:
                logger.exception(
                    "worker iteration failed",
                    extra={"source": scraper.source, "market": scraper.market},
                )
                due = self._clock() + timedelta(seconds=self._settings.worker_retry_seconds)
            earliest = due if earliest is None else min(earliest, due)
        return earliest

    def _heartbeat(self) -> None:
        Path(self._settings.worker_heartbeat_path).touch()

    async def run_forever(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            self._heartbeat()
            earliest = await self.run_once()
            self._heartbeat()
            delay: float = self._settings.worker_max_sleep_seconds
            if earliest is not None:
                delay = min(delay, max(0.0, (earliest - self._clock()).total_seconds()))
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=delay)


async def amain() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    engine = create_engine(settings.database_url)
    lock_engine = create_lock_engine(settings.database_url)
    worker = Worker(build_scrapers(settings), create_session_factory(engine), lock_engine, settings)

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)

    logger.info("worker started", extra={"event": "worker_start"})
    try:
        await worker.run_forever(stop)
    finally:
        await lock_engine.dispose()
        await engine.dispose()
        logger.info("worker stopped", extra={"event": "worker_stop"})


def main() -> None:
    asyncio.run(amain())


if __name__ == "__main__":
    main()
