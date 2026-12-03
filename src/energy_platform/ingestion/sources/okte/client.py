"""HTTP client for the OKTE public IDM results API. Network I/O only; no parsing."""

from datetime import UTC, date
from email.utils import parsedate_to_datetime

import httpx

from energy_platform.ingestion.base import SourceRateLimited
from energy_platform.ingestion.sources.okte.parser import PRODUCT_MINUTES, envelope


class OkteClientError(Exception):
    pass


class OkteClient:
    ENDPOINT = "https://isot.okte.sk/api/v1/idm/results"
    TIMEOUT_SECONDS = 30.0

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    async def get_results(self, start_date: date, end_date: date) -> bytes:
        """Results for delivery days (inclusive), wrapped with OKTE's response time."""
        params = {
            "deliveryDayFrom": start_date.isoformat(),
            "deliveryDayTo": end_date.isoformat(),
            "productType": str(PRODUCT_MINUTES),
        }
        async with httpx.AsyncClient(
            timeout=self.TIMEOUT_SECONDS, transport=self._transport
        ) as client:
            response = await client.get(self.ENDPOINT, params=params)
        if response.status_code == 429:
            retry_after = response.headers.get("Retry-After", "")
            raise SourceRateLimited(int(retry_after) if retry_after.isdigit() else None)
        if response.status_code != 200:
            raise OkteClientError(f"OKTE returned HTTP {response.status_code}")
        date_header = response.headers.get("Date")
        if date_header is None:
            raise OkteClientError("OKTE response has no Date header")
        server_time = parsedate_to_datetime(date_header)
        if server_time.tzinfo is None:  # a "-0000" zone parses as naive; HTTP dates are GMT
            server_time = server_time.replace(tzinfo=UTC)
        return envelope(server_time, response.content)
