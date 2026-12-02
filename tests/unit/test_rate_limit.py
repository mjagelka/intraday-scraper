from datetime import UTC, datetime
from typing import cast

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from energy_platform.ingestion.base import BaseScraper, FetchWindow, SourceRateLimited
from energy_platform.ingestion.runner import run_scraper
from energy_platform.ingestion.sources.ote.client import OteClient
from energy_platform.schemas import MarketPrice

NOW = datetime(2026, 11, 30, 12, 20, tzinfo=UTC)


class _Limited(BaseScraper):
    source = "dummy"
    market = "m"
    min_interval_seconds = 30

    async def fetch(self, window: FetchWindow) -> bytes:
        raise SourceRateLimited(120)

    def parse(self, raw: bytes) -> list[MarketPrice]:
        return []


def test_scraper_without_floor_is_rejected() -> None:
    class NoFloor(BaseScraper):
        source = "dummy"
        market = "m"

        async def fetch(self, window: FetchWindow) -> bytes:
            return b""

        def parse(self, raw: bytes) -> list[MarketPrice]:
            return []

    with pytest.raises(TypeError, match="min_interval_seconds"):
        NoFloor()


def test_scraper_below_global_minimum_is_rejected() -> None:
    class TooFast(_Limited):
        min_interval_seconds = 5

    with pytest.raises(TypeError, match="at least 30"):
        TooFast()


async def test_runner_reports_retry_after_without_raising() -> None:
    factory = cast(async_sessionmaker[AsyncSession], None)  # never reached: fetch fails first
    result = await run_scraper(_Limited(), factory, NOW)
    assert not result.success
    assert result.retry_after_seconds == 120


@pytest.mark.parametrize(("header", "expected"), [("90", 90), ("soon", None), (None, None)])
async def test_ote_client_maps_429_to_rate_limited(
    header: str | None, expected: int | None
) -> None:
    headers = {"Retry-After": header} if header else {}
    transport = httpx.MockTransport(lambda request: httpx.Response(429, headers=headers))
    client = OteClient("https://ote.test/service", 5, transport=transport)
    with pytest.raises(SourceRateLimited) as exc:
        await client.get_im_price_period(NOW.date(), NOW.date())
    assert exc.value.retry_after_seconds == expected
