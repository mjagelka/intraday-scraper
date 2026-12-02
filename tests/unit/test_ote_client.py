from datetime import date

import httpx
import pytest

from energy_platform.ingestion.sources.ote.client import OteClient, OteClientError


async def test_request_shape_and_response_body() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=b"<xml/>")

    client = OteClient("https://ote.test/s", 5, transport=httpx.MockTransport(handler))
    body = await client.get_im_price_period(date(2026, 11, 29), date(2026, 11, 30))
    assert body == b"<xml/>"
    req = seen[0]
    assert req.method == "POST"
    assert str(req.url) == "https://ote.test/s"
    assert (
        req.headers["SOAPAction"]
        == '"http://www.ote-cr.cz/schema/service/public/GetImPricePeriodE"'
    )
    assert req.headers["Content-Type"].startswith("text/xml")
    text = req.content.decode()
    assert "<pub:StartDate>2026-11-29</pub:StartDate>" in text
    assert "<pub:EndDate>2026-11-30</pub:EndDate>" in text


@pytest.mark.parametrize("status", [404, 500, 503])
async def test_non_200_raises(status: int) -> None:
    client = OteClient(
        "https://ote.test/s", 5, transport=httpx.MockTransport(lambda r: httpx.Response(status))
    )
    with pytest.raises(OteClientError, match=str(status)):
        await client.get_im_price_period(date(2026, 11, 29), date(2026, 11, 29))
