import logging
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from energy_platform.ingestion.sources.ote.parser import ParseError, parse_im_price_response

FIXTURES = Path(__file__).parent.parent / "fixtures"
NS = 'xmlns="http://www.ote-cr.cz/schema/service/public"'


def _wrap(items: str) -> str:
    return (
        '<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/"><soap:Body>'
        f"<GetImPricePeriodEResponse {NS}><Result>{items}</Result></GetImPricePeriodEResponse>"
        "</soap:Body></soap:Envelope>"
    )


def _item(date: str = "2026-11-29", res: str = "PT15M", idx: str = "1", extra: str = "") -> str:
    return (
        f"<Item><Date>{date}</Date><PeriodResolution>{res}</PeriodResolution>"
        f"<PeriodIndex>{idx}</PeriodIndex>{extra}</Item>"
    )


def test_real_fixture_two_days() -> None:
    prices = parse_im_price_response((FIXTURES / "ote_im_2026-11-29_2026-11-30.xml").read_bytes())
    assert len(prices) == 151
    first = prices[0]
    assert first.source == "ote"
    assert first.market == "intraday_continuous"
    assert first.delivery_start == datetime(2026, 11, 28, 23, 0, tzinfo=UTC)
    assert first.duration_minutes == 15
    assert first.price == Decimal("183.02")
    assert first.traded_volume == Decimal("115.450")
    assert first.currency == "EUR"
    assert len({p.natural_key for p in prices}) == 151


def test_parsing_is_deterministic() -> None:
    raw = (FIXTURES / "ote_im_2026-11-29_2026-11-30.xml").read_bytes()
    assert parse_im_price_response(raw) == parse_im_price_response(raw)


def test_item_without_price_is_skipped_with_warning(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING):
        prices = parse_im_price_response((FIXTURES / "ote_im_missing_price.xml").read_bytes())
    assert len(prices) == 150
    assert datetime(2026, 11, 28, 23, 30, tzinfo=UTC) not in {p.delivery_start for p in prices}
    assert len(caplog.records) == 1
    record = caplog.records[0]
    assert record.levelno == logging.WARNING
    assert "missing Price" in record.getMessage()
    assert (record.item_date, record.item_period) == ("2026-11-29", "3")  # type: ignore[attr-defined]


@pytest.mark.parametrize(
    ("fixture", "count", "last_start"),
    [
        ("ote_im_2026-03-29_spring_forward.xml", 92, datetime(2026, 3, 29, 21, 45, tzinfo=UTC)),
        ("ote_im_2026-10-25_fall_back.xml", 100, datetime(2026, 10, 25, 22, 45, tzinfo=UTC)),
    ],
)
def test_real_dst_fixtures(fixture: str, count: int, last_start: datetime) -> None:
    prices = parse_im_price_response((FIXTURES / fixture).read_bytes())
    assert len(prices) == count
    starts = [p.delivery_start for p in prices]
    assert starts == sorted(starts)
    assert len(set(starts)) == count  # no collisions on the repeated/missing hour
    assert starts[-1] == last_start


def test_hourly_resolution_supported() -> None:
    prices = parse_im_price_response(
        _wrap(_item(res="PT60M", idx="2", extra="<Price>10.5</Price>"))
    )
    assert prices[0].duration_minutes == 60
    assert prices[0].delivery_start == datetime(2026, 11, 29, 0, 0, tzinfo=UTC)
    assert prices[0].traded_volume is None


def test_emerg_is_ignored() -> None:
    xml = _wrap(_item(extra="<Emerg>1</Emerg><Price>10.5</Price><Volume>2</Volume>"))
    assert len(parse_im_price_response(xml)) == 1


@pytest.mark.parametrize(
    "item",
    [
        _item(idx="97", extra="<Price>1</Price>"),  # outside day
        _item(idx="abc", extra="<Price>1</Price>"),
        _item(date="2026-13-45", extra="<Price>1</Price>"),
        _item(res="P1D", extra="<Price>1</Price>"),
        _item(extra="<Price>NaN</Price>"),
        _item(extra="<Price>not-a-number</Price>"),
        _item(extra="<Price>1</Price><Volume>-5</Volume>"),
    ],
)
def test_malformed_item_skipped_with_warning_rest_kept(
    item: str, caplog: pytest.LogCaptureFixture
) -> None:
    good = _item(idx="2", extra="<Price>2</Price>")
    with caplog.at_level(logging.WARNING):
        prices = parse_im_price_response(_wrap(item + good))
    assert [p.price for p in prices] == [Decimal(2)]
    assert len(caplog.records) == 1
    assert caplog.records[0].levelno == logging.WARNING


def test_empty_result_is_valid() -> None:
    assert parse_im_price_response(_wrap("")) == []


@pytest.mark.parametrize(
    "xml",
    [
        "not xml",
        "<a/>",
        '<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/"><soap:Body>'
        "<soap:Fault><faultstring>boom</faultstring></soap:Fault></soap:Body></soap:Envelope>",
    ],
)
def test_structural_errors_raise(xml: str) -> None:
    with pytest.raises(ParseError):
        parse_im_price_response(xml)
