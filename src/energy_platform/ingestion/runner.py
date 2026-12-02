"""Shared, generic scraper runner: fetch -> parse -> insert (skipping stored) -> log."""

import logging
import time
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from energy_platform.database.repository import MarketPriceRepository
from energy_platform.ingestion.base import BaseScraper, SourceRateLimited

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RunResult:
    success: bool
    parsed: int = 0
    inserted: int = 0
    duplicates: int = 0
    latest_delivery_start: datetime | None = None
    duration_seconds: float = 0.0
    error: str | None = None
    retry_after_seconds: int | None = None  # the source asked us to back off


async def run_scraper(
    scraper: BaseScraper, session_factory: async_sessionmaker[AsyncSession], now: datetime
) -> RunResult:
    """Run one scraper once. Never raises: failures are logged and returned."""
    started = time.monotonic()
    log_fields: dict[str, object] = {
        "event": "scrape_run",
        "source": scraper.source,
        "market": scraper.market,
        "run_started": now.isoformat(),
    }
    try:
        window = scraper.fetch_window(now)
        raw = await scraper.fetch(window)
        prices = scraper.parse(raw)
        wrong = [p for p in prices if (p.source, p.market) != (scraper.source, scraper.market)]
        if wrong:
            raise ValueError(f"scraper emitted {len(wrong)} records for another source/market")

        inserted = 0
        if prices:
            async with session_factory() as session:
                repo = MarketPriceRepository(session)
                inserted = await repo.insert_new(prices)  # ON CONFLICT DO NOTHING skips stored rows
                await session.commit()
        result = RunResult(
            success=True,
            parsed=len(prices),
            inserted=inserted,
            duplicates=len(prices) - inserted,
            latest_delivery_start=max((p.delivery_start for p in prices), default=None),
            duration_seconds=round(time.monotonic() - started, 3),
        )
    except Exception as exc:
        result = RunResult(
            success=False,
            duration_seconds=round(time.monotonic() - started, 3),
            error=f"{type(exc).__name__}: {exc}",
            retry_after_seconds=exc.retry_after_seconds
            if isinstance(exc, SourceRateLimited)
            else None,
        )
    logger.log(
        logging.INFO if result.success else logging.ERROR,
        "scrape run succeeded" if result.success else "scrape run failed",
        extra={
            **log_fields,
            "success": result.success,
            "duration_seconds": result.duration_seconds,
            "parsed": result.parsed,
            "inserted": result.inserted,
            "duplicates": result.duplicates,
            "latest_delivery_start": (
                result.latest_delivery_start.isoformat() if result.latest_delivery_start else None
            ),
            "error": result.error,
            "retry_after_seconds": result.retry_after_seconds,
        },
    )
    return result
