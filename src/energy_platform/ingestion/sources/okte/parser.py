"""Deterministic parser for the OKTE ``/api/v1/idm/results`` response. Pure: no I/O, no clock.

The client wraps the HTTP body with OKTE's own response time (``Date`` header) so this function
can tell which delivery periods have already started without reading a clock; see
``envelope`` and docs/okte-source.md.
"""

import json
import logging
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from energy_platform.schemas import MarketPrice

logger = logging.getLogger(__name__)

SOURCE = "okte"
MARKET = "intraday_continuous"
PRODUCT_MINUTES = 15  # the productType=15 results this scraper requests
CURRENCY = "EUR"  # documented by OKTE: prices are "in € per MWh"


class ParseError(Exception):
    """The response as a whole is unusable (as opposed to a single skippable item)."""


def envelope(server_time: datetime, body: bytes) -> bytes:
    """Bundle the HTTP body with the server's clock reading. Used by the client.

    ``parse`` takes bytes only (the shared contract), so the server time has to travel inside
    them. The body is spliced in as-is rather than re-encoded, so fixtures stay byte-exact.
    """
    return b'{"server_time":%s,"results":%s}' % (json.dumps(server_time.isoformat()).encode(), body)


def _decimal(value: Any, field: str) -> Decimal | None:
    if value is None:
        return None
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise ValueError(f"{field} is not a number: {value!r}") from None
    if not number.is_finite():
        raise ValueError(f"{field} is not finite: {value!r}")
    return number


def _parse_item(item: dict[str, Any]) -> MarketPrice | None:
    """One result row, or None when the slot had no trades (no price to store)."""
    start = datetime.fromisoformat(item["deliveryStart"])
    end = datetime.fromisoformat(item["deliveryEnd"])
    duration_minutes = int((end - start).total_seconds() // 60)
    if duration_minutes != PRODUCT_MINUTES:
        raise ValueError(f"expected a {PRODUCT_MINUTES}-minute period, got {duration_minutes}")
    price = _decimal(item.get("priceWeightedAverage"), "priceWeightedAverage")
    if price is None:
        return None
    volume_mw = _decimal(item.get("successfulVolume"), "successfulVolume")
    # OKTE volumes are MW averaged over the period; MWh = MW x hours (15 min -> x 0.25).
    volume_mwh = None if volume_mw is None else volume_mw * duration_minutes / Decimal(60)
    return MarketPrice(
        source=SOURCE,
        market=MARKET,
        delivery_start=start,
        duration_minutes=duration_minutes,
        price=price,
        currency=CURRENCY,
        traded_volume=volume_mwh,
    )


def parse_idm_results(raw: bytes) -> list[MarketPrice]:
    """Parse an enveloped response into normalized prices.

    Periods that have not started yet (per OKTE's own clock) are dropped without a warning: the
    next run picks them up. A period without a weighted-average price had no trades and is
    skipped quietly. A malformed row is skipped with a WARNING and never repaired.
    """
    try:
        document = json.loads(raw)
        server_time = datetime.fromisoformat(document["server_time"])
        rows = document["results"]
        if server_time.tzinfo is None:
            raise ValueError("server_time has no UTC offset")
    except (ValueError, KeyError, TypeError) as exc:
        raise ParseError(f"unexpected OKTE response envelope: {exc}") from exc
    if not isinstance(rows, list):
        raise ParseError("OKTE results are not a JSON array")

    prices: list[MarketPrice] = []
    for row in rows:
        try:
            price = _parse_item(row)
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            logger.warning("skipping unusable OKTE item %r: %s", row, exc)
            continue
        if price is not None and price.delivery_start <= server_time:
            prices.append(price)
    return prices
