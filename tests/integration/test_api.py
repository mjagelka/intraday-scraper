from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from energy_platform.api.main import create_app
from energy_platform.database.repository import MarketPriceRepository
from energy_platform.schemas import MarketPrice

T0 = datetime(2026, 11, 30, 10, 0, tzinfo=UTC)


def _p(i: int, **kw: object) -> MarketPrice:
    base: dict[str, object] = {
        "source": "ote",
        "market": "intraday_continuous",
        "delivery_start": T0 + timedelta(minutes=15 * i),
        "duration_minutes": 15,
        "price": Decimal("100") + i,
        "currency": "EUR",
        "traded_volume": Decimal("1.5"),
    }
    base.update(kw)
    return MarketPrice(**base)


@pytest_asyncio.fixture
async def client(session: AsyncSession) -> AsyncIterator[httpx.AsyncClient]:
    repo = MarketPriceRepository(session)
    await repo.insert_new(
        [_p(i) for i in range(10)]  # 10:00 .. 12:15, prices 100..109
        + [_p(0, market="intraday_auction_ida1", duration_minutes=60, price=Decimal("50"))]
        + [_p(1, source="other", traded_volume=None)]
    )
    await session.commit()
    assert session.bind is not None
    app = create_app(async_sessionmaker(session.bind, expire_on_commit=False))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c


async def _get(client: httpx.AsyncClient, query: str = "") -> list[dict[str, object]]:
    response = await client.get(f"/api/v1/prices?{query}")
    assert response.status_code == 200, response.text
    body: list[dict[str, object]] = response.json()
    return body


async def test_response_shape_and_exact_decimals(client: httpx.AsyncClient) -> None:
    rows = await _get(client, "source=ote&market=intraday_continuous&limit=1")
    assert set(rows[0]) == {
        "source", "market", "delivery_start", "duration_minutes", "price", "currency",
        "traded_volume", "retrieved_at",
    }  # fmt: skip
    assert rows[0]["price"] == "100"
    assert rows[0]["traded_volume"] == "1.5"
    assert rows[0]["currency"] == "EUR"
    assert str(rows[0]["delivery_start"]).startswith("2026-11-30T10:00:00")


async def test_default_order_is_ascending(client: httpx.AsyncClient) -> None:
    rows = await _get(client, "source=ote&market=intraday_continuous")
    starts = [str(r["delivery_start"]) for r in rows]
    assert starts == sorted(starts)
    assert len(rows) == 10


async def test_latest_record(client: httpx.AsyncClient) -> None:
    rows = await _get(client, "source=ote&market=intraday_continuous&order=desc&limit=1")
    assert len(rows) == 1
    assert rows[0]["price"] == "109"


async def test_filter_by_source_market_duration(client: httpx.AsyncClient) -> None:
    assert len(await _get(client, "source=other")) == 1
    assert len(await _get(client, "market=intraday_auction_ida1")) == 1
    assert len(await _get(client, "duration_minutes=60")) == 1
    assert (
        len(await _get(client, "duration_minutes=15&source=ote&market=intraday_continuous")) == 10
    )
    assert await _get(client, "source=nope") == []


async def test_null_volume_serialized_as_null(client: httpx.AsyncClient) -> None:
    rows = await _get(client, "source=other")
    assert rows[0]["traded_volume"] is None


async def test_from_to_are_inclusive(client: httpx.AsyncClient) -> None:
    rows = await _get(
        client,
        "source=ote&market=intraday_continuous&from=2026-11-30T10:15:00Z&to=2026-11-30T10:45:00Z",
    )
    assert [r["price"] for r in rows] == ["101", "102", "103"]


async def test_timezone_offsets_and_naive_as_utc(client: httpx.AsyncClient) -> None:
    base = "source=ote&market=intraday_continuous"
    # 11:15+01:00 == 10:15 UTC
    rows = await _get(client, f"{base}&from=2026-11-30T11:15:00%2B01:00&to=2026-11-30T10:30:00Z")
    assert [r["price"] for r in rows] == ["101", "102"]
    rows = await _get(client, f"{base}&from=2026-11-30T10:15:00&to=2026-11-30T10:30:00")
    assert [r["price"] for r in rows] == ["101", "102"]


async def test_limit_and_offset_page_without_overlap(client: httpx.AsyncClient) -> None:
    base = "source=ote&market=intraday_continuous"
    page1 = await _get(client, f"{base}&limit=4&offset=0")
    page2 = await _get(client, f"{base}&limit=4&offset=4")
    page3 = await _get(client, f"{base}&limit=4&offset=8")
    prices = [r["price"] for r in page1 + page2 + page3]
    assert prices == [str(100 + i) for i in range(10)]
    assert (len(page1), len(page2), len(page3)) == (4, 4, 2)
    assert await _get(client, f"{base}&limit=4&offset=10") == []


async def test_descending_order(client: httpx.AsyncClient) -> None:
    rows = await _get(client, "source=ote&market=intraday_continuous&order=desc&limit=3")
    assert [r["price"] for r in rows] == ["109", "108", "107"]


async def test_without_limit_all_matching_records_are_returned(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    repo = MarketPriceRepository(session)
    await repo.insert_new([_p(i, source="bulk") for i in range(1500)])
    await session.commit()
    assert len(await _get(client, "source=bulk")) == 1500
    assert len(await _get(client, "source=bulk&limit=100")) == 100


async def test_ready_ok_with_database(client: httpx.AsyncClient) -> None:
    response = await client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}
    assert (await client.get("/health")).status_code == 200
