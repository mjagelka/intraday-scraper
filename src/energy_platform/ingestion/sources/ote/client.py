"""HTTP client for the OTE public SOAP service. Network I/O only; no parsing."""

from datetime import date

import httpx

from energy_platform.ingestion.base import SourceRateLimited
from energy_platform.ingestion.sources.ote.parser import NAMESPACE

SOAP_ACTION = f"{NAMESPACE}/GetImPricePeriodE"

_ENVELOPE = """<?xml version="1.0" encoding="UTF-8"?>
<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" xmlns:pub="{ns}">
  <soapenv:Body>
    <pub:GetImPricePeriodE>
      <pub:StartDate>{start}</pub:StartDate>
      <pub:EndDate>{end}</pub:EndDate>
    </pub:GetImPricePeriodE>
  </soapenv:Body>
</soapenv:Envelope>
"""


class OteClientError(Exception):
    pass


class OteClient:
    ENDPOINT = "https://www.ote-cr.cz/pw-data/services/PublicDataService"
    TIMEOUT_SECONDS = 30.0

    def __init__(
        self,
        endpoint: str = ENDPOINT,
        timeout_seconds: float = TIMEOUT_SECONDS,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._endpoint = endpoint
        self._timeout = timeout_seconds
        self._transport = transport

    async def get_im_price_period(self, start_date: date, end_date: date) -> bytes:
        """Call ``GetImPricePeriodE`` for market-local delivery dates (inclusive)."""
        body = _ENVELOPE.format(
            ns=NAMESPACE, start=start_date.isoformat(), end=end_date.isoformat()
        )
        headers = {"Content-Type": "text/xml; charset=utf-8", "SOAPAction": f'"{SOAP_ACTION}"'}
        async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client:
            response = await client.post(self._endpoint, content=body.encode(), headers=headers)
        if response.status_code == 429:
            retry_after = response.headers.get("Retry-After", "")
            raise SourceRateLimited(int(retry_after) if retry_after.isdigit() else None)
        if response.status_code != 200:
            raise OteClientError(f"OTE returned HTTP {response.status_code}")
        return response.content
