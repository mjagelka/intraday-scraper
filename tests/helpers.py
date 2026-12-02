"""Shared test helpers: an OTE scraper backed by a recorded fixture instead of the network."""

from pathlib import Path

import httpx

from energy_platform.ingestion.sources.ote.client import OteClient
from energy_platform.ingestion.sources.ote.scraper import OteIntradayScraper

FIXTURES = Path(__file__).parent / "fixtures"
TWO_DAYS = "ote_im_2026-11-29_2026-11-30.xml"


class FixtureOte:
    """Serves a fixture file (or a status code) and records the requests it received."""

    def __init__(self, fixture: str = TWO_DAYS, status: int = 200) -> None:
        self.body = (FIXTURES / fixture).read_bytes()
        self.status = status
        self.headers: dict[str, str] = {}
        self.requests: list[httpx.Request] = []

    def _handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(self.status, content=self.body, headers=self.headers)

    def scraper(self, **kwargs: int) -> OteIntradayScraper:
        client = OteClient(
            "https://ote.test/service", 5, transport=httpx.MockTransport(self._handler)
        )
        return OteIntradayScraper(client, **kwargs)
