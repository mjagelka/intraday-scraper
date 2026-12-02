"""Scraper contract. A new source is a subclass of ``BaseScraper``; nothing else changes.

Scrapers must not touch the database, FastAPI or Kubernetes: they fetch, parse and say when they
are next due. Orchestration, locking and persistence live in the shared runner and worker.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import ClassVar

from energy_platform.schemas import MarketPrice
from energy_platform.timeutil import PRAGUE

RawData = bytes

# Politeness floor for every source. A scraper must declare its own, larger-or-equal
# ``min_interval_seconds`` and justify it in docs/<source>-source.md.
MIN_ALLOWED_INTERVAL_SECONDS = 30
MAX_RETRY_AFTER_SECONDS = 3600


class SourceRateLimited(Exception):
    """Raise from ``fetch`` when the source asks us to slow down (HTTP 429 / Retry-After)."""

    def __init__(self, retry_after_seconds: int | None = None) -> None:
        super().__init__(f"source rate limited us (retry after {retry_after_seconds}s)")
        self.retry_after_seconds = retry_after_seconds


@dataclass(frozen=True)
class FetchWindow:
    """Inclusive range of market-local (Europe/Prague) delivery dates to request."""

    start_date: date
    end_date: date


class BaseScraper(ABC):
    source: ClassVar[str]  # e.g. "ote"
    market: ClassVar[str]  # e.g. "intraday_continuous"
    poll_interval_seconds: ClassVar[int] = 60  # used by the default ``next_trigger``
    # Hard floor between two runs of this scraper, enforced by the worker whatever
    # ``next_trigger`` returns. No default on purpose: the author must choose and justify it.
    min_interval_seconds: ClassVar[int]

    def __init__(self, lookback_days: int = 1) -> None:
        floor = getattr(type(self), "min_interval_seconds", None)
        if floor is None or floor < MIN_ALLOWED_INTERVAL_SECONDS:
            raise TypeError(
                f"{type(self).__name__}.min_interval_seconds must be set to at least "
                f"{MIN_ALLOWED_INTERVAL_SECONDS} (rate-limit floor, document why)"
            )
        self.lookback_days = lookback_days

    @abstractmethod
    async def fetch(self, window: FetchWindow) -> RawData:
        """Acquire raw data for the window (network I/O only)."""

    @abstractmethod
    def parse(self, raw: RawData) -> list[MarketPrice]:
        """Pure, deterministic, no I/O. Skips and logs unusable items; never invents records."""

    def fetch_window(self, now: datetime) -> FetchWindow:
        """Rolling lookback: ``lookback_days`` before today (market-local) up to today."""
        today = now.astimezone(PRAGUE).date()
        return FetchWindow(today - timedelta(days=self.lookback_days), today)

    def next_trigger(self, latest_delivery_start: datetime | None, now: datetime) -> datetime:
        """When this scraper should next run, given the newest stored delivery period.

        Default: a fixed interval after the newest stored delivery start; due immediately if
        nothing is stored. Subclasses override this with source-specific timing.
        """
        if latest_delivery_start is None:
            return now
        return latest_delivery_start + timedelta(seconds=self.poll_interval_seconds)
