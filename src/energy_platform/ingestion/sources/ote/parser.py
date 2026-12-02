"""Deterministic parser for the OTE ``GetImPricePeriodE`` SOAP response. Pure: no I/O."""

import logging
import xml.etree.ElementTree as ET
from datetime import date
from decimal import Decimal, InvalidOperation

from energy_platform.schemas import MarketPrice
from energy_platform.timeutil import delivery_start_utc, parse_duration_minutes

logger = logging.getLogger(__name__)

SOURCE = "ote"
MARKET = "intraday_continuous"
CURRENCY = "EUR"  # assumption: the service has no currency field (see docs/ote-source.md)

NAMESPACE = "http://www.ote-cr.cz/schema/service/public"
NS = f"{{{NAMESPACE}}}"
SOAP_NS = "{http://schemas.xmlsoap.org/soap/envelope/}"


class ParseError(Exception):
    """The response as a whole is unusable (not XML, SOAP fault, no ``Result`` element)."""


def _text(item: ET.Element, name: str) -> str | None:
    child = item.find(f"{NS}{name}")
    if child is None or child.text is None or not child.text.strip():
        return None
    return child.text.strip()


def _parse_item(item: ET.Element) -> MarketPrice:
    """Parse one ``Item``; raises ``ValueError`` (incl. pydantic errors) with the reason."""
    date_text = _text(item, "Date")
    resolution = _text(item, "PeriodResolution")
    index_text = _text(item, "PeriodIndex")
    price_text = _text(item, "Price")
    if date_text is None or resolution is None or index_text is None:
        raise ValueError("missing Date, PeriodResolution or PeriodIndex")
    if price_text is None:
        raise ValueError("missing Price")
    duration = parse_duration_minutes(resolution)
    start = delivery_start_utc(date.fromisoformat(date_text), int(index_text), duration)
    volume_text = _text(item, "Volume")
    try:
        return MarketPrice(
            source=SOURCE,
            market=MARKET,
            delivery_start=start,
            duration_minutes=duration,
            price=Decimal(price_text),
            currency=CURRENCY,
            traded_volume=Decimal(volume_text) if volume_text is not None else None,
        )
    except InvalidOperation as exc:
        raise ValueError(f"not a number: {exc}") from exc


def parse_im_price_response(xml: str | bytes) -> list[MarketPrice]:
    """Parse a SOAP response into normalized prices.

    An item without ``Price`` or a malformed item is never stored: it is logged as a WARNING
    and skipped, and the remaining valid items are returned. The skipped period is not in the
    database, so a later run (rolling lookback) inserts it once it is valid. Malformed items are
    not expected from OTE; the warning is the signal that the parser needs fixing.

    Raises ``ParseError`` only if the response as a whole is unusable.
    """
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise ParseError(f"response is not well-formed XML: {exc}") from exc

    if root.find(f"{SOAP_NS}Body/{SOAP_NS}Fault") is not None:
        raise ParseError("SOAP fault returned by service")
    result = root.find(f"{SOAP_NS}Body/{NS}GetImPricePeriodEResponse/{NS}Result")
    if result is None:
        raise ParseError("GetImPricePeriodEResponse/Result element not found")

    prices: list[MarketPrice] = []
    for item in result.findall(f"{NS}Item"):
        try:
            prices.append(_parse_item(item))
        except ValueError as exc:  # pydantic's ValidationError is a ValueError
            logger.warning(
                "skipping unusable OTE item: %s",
                exc,
                extra={"item_date": _text(item, "Date"), "item_period": _text(item, "PeriodIndex")},
            )
    return prices
