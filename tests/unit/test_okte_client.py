from datetime import UTC, date, datetime

import httpx
import pytest
from tests.helpers import FIXTURES

from energy_platform.ingestion.base import SourceRateLimited
from energy_platform.ingestion.sources.okte.client import OkteClient, OkteClientError
from energy_platform.ingestion.sources.okte.parser import parse_idm_results
from energy_platform.ingestion.sources.okte.scraper import OkteIntradayScraper

BODY = (FIXTURES / "okte_idm15_2026-12-02.json").read_bytes()
DATE_HEADER = "Thu, 03 Dec 2026 07:59:44 GMT"


def _client(
    status: int = 200, headers: dict[str, str] | None = None
) -> tuple[OkteClient, list[httpx.Request]]:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, content=BODY, headers=headers)

    return OkteClient(transport=httpx.MockTransport(handler)), seen


async def test_requests_the_15_minute_product_for_the_delivery_days() -> None:
    client, seen = _client(headers={"Date": DATE_HEADER})
    raw = await client.get_results(date(2026, 12, 2), date(2026, 12, 3))
    assert dict(seen[0].url.params) == {
        "deliveryDayFrom": "2026-12-02",
        "deliveryDayTo": "2026-12-03",
        "productType": "15",
    }
    assert len(parse_idm_results(raw)) == 96  # all started before the server's Date


async def test_server_date_header_is_the_cutoff_for_started_periods() -> None:
    client, _ = _client(headers={"Date": "Wed, 02 Dec 2026 12:00:00 GMT"})
    prices = parse_idm_results(await client.get_results(date(2026, 12, 2), date(2026, 12, 2)))
    assert max(p.delivery_start for p in prices) == datetime(2026, 12, 2, 12, 0, tzinfo=UTC)


async def test_date_header_with_naive_zone_is_treated_as_utc() -> None:
    client, _ = _client(headers={"Date": "Wed, 02 Dec 2026 12:00:00 -0000"})
    prices = parse_idm_results(await client.get_results(date(2026, 12, 2), date(2026, 12, 2)))
    assert max(p.delivery_start for p in prices) == datetime(2026, 12, 2, 12, 0, tzinfo=UTC)


async def test_http_429_raises_source_rate_limited_with_retry_after() -> None:
    client, _ = _client(429, {"Retry-After": "120"})
    with pytest.raises(SourceRateLimited) as info:
        await client.get_results(date(2026, 12, 2), date(2026, 12, 2))
    assert info.value.retry_after_seconds == 120


async def test_http_429_without_retry_after() -> None:
    client, _ = _client(429)
    with pytest.raises(SourceRateLimited) as info:
        await client.get_results(date(2026, 12, 2), date(2026, 12, 2))
    assert info.value.retry_after_seconds is None


async def test_other_http_errors_raise() -> None:
    client, _ = _client(500, {"Date": DATE_HEADER})
    with pytest.raises(OkteClientError, match="500"):
        await client.get_results(date(2026, 12, 2), date(2026, 12, 2))


async def test_missing_date_header_raises() -> None:
    client, _ = _client()
    with pytest.raises(OkteClientError, match="Date"):
        await client.get_results(date(2026, 12, 2), date(2026, 12, 2))


async def test_scraper_fetches_the_rolling_window_and_parses() -> None:
    client, seen = _client(headers={"Date": DATE_HEADER})
    scraper = OkteIntradayScraper(client, lookback_days=1)
    window = scraper.fetch_window(datetime(2026, 12, 3, 8, 0, tzinfo=UTC))
    prices = scraper.parse(await scraper.fetch(window))
    assert seen[0].url.params["deliveryDayFrom"] == "2026-12-02"
    assert seen[0].url.params["deliveryDayTo"] == "2026-12-03"
    assert len(prices) == 96


def test_next_trigger_is_the_start_of_the_next_period() -> None:
    latest = datetime(2026, 12, 3, 7, 45, tzinfo=UTC)
    scraper = OkteIntradayScraper(OkteClient())
    assert scraper.next_trigger(latest, latest) == datetime(2026, 12, 3, 8, 0, 5, tzinfo=UTC)
    assert scraper.next_trigger(None, latest) == latest
