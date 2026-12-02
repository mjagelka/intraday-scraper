"""API behaviour that needs no database: validation and the unreachable-DB readiness path."""

from collections.abc import AsyncIterator

import httpx
import pytest
import pytest_asyncio

from energy_platform.api.main import create_app
from energy_platform.database.session import create_engine, create_session_factory


@pytest_asyncio.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    # Nothing listens on this port; validation errors must be returned before any DB access.
    engine = create_engine("postgresql+psycopg://x:x@127.0.0.1:1/x")
    app = create_app(create_session_factory(engine))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c
    await engine.dispose()


async def test_health_needs_no_database(client: httpx.AsyncClient) -> None:
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_ready_is_503_when_database_unreachable(client: httpx.AsyncClient) -> None:
    assert (await client.get("/ready")).status_code == 503


@pytest.mark.parametrize(
    "query",
    [
        "from=2026-11-30T12:00:00Z&to=2026-11-30T11:00:00Z",  # from > to
        "limit=0",
        "limit=100001",
        "offset=-1",
        "order=sideways",
        "duration_minutes=0",
        "from=not-a-date",
    ],
)
async def test_invalid_query_is_422(client: httpx.AsyncClient, query: str) -> None:
    response = await client.get(f"/api/v1/prices?{query}")
    assert response.status_code == 422
