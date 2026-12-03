"""``GET /api/v1/prices``: filtered, ordered, paged read of the stored prices."""

from collections.abc import Sequence
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from energy_platform.api.routes.deps import get_session
from energy_platform.database.models import MarketPriceRow
from energy_platform.database.repository import MarketPriceRepository

router = APIRouter(tags=["prices"])

# IM produces ~96 rows a day, so this is roughly three years of one market. Without an explicit
# `limit` the API returns everything that matches (up to this cap).
MAX_LIMIT = 100_000


class PriceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    source: str
    market: str
    delivery_start: datetime
    duration_minutes: int
    price: Decimal  # per MWh, in `currency`; serialized as a string to stay exact
    currency: str
    # MWh; meaning is source-specific (OKTE may count both sides), see docs/okte-source.md
    traded_volume: Decimal | None
    retrieved_at: datetime


def _as_utc(value: datetime | None) -> datetime | None:
    """Naive timestamps are interpreted as UTC."""
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


@router.get("/prices", response_model=list[PriceOut])
async def list_prices(
    session: Annotated[AsyncSession, Depends(get_session)],
    source: str | None = None,
    market: str | None = None,
    from_: Annotated[
        datetime | None, Query(alias="from", description="delivery_start >= (inclusive)")
    ] = None,
    to: Annotated[datetime | None, Query(description="delivery_start <= (inclusive)")] = None,
    duration_minutes: Annotated[int | None, Query(gt=0)] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = MAX_LIMIT,
    offset: Annotated[int, Query(ge=0)] = 0,
    order: Literal["asc", "desc"] = "asc",
) -> Sequence[MarketPriceRow]:
    """Stored prices ordered by ``delivery_start``. Latest record: ``order=desc&limit=1``."""
    start_from, start_to = _as_utc(from_), _as_utc(to)
    if start_from is not None and start_to is not None and start_from > start_to:
        raise HTTPException(status_code=422, detail="'from' must be <= 'to'")
    # FastAPI converts the ORM rows to `PriceOut` (response_model, from_attributes).
    return await MarketPriceRepository(session).list_prices(
        source=source,
        market=market,
        start_from=start_from,
        start_to=start_to,
        duration_minutes=duration_minutes,
        limit=limit,
        offset=offset,
        descending=order == "desc",
    )
