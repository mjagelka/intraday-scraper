"""OTE (Czech Republic) continuous intraday scraper; facts and assumptions in docs/ote-source.md."""

from energy_platform.ingestion.base import BaseScraper, FetchWindow, RawData
from energy_platform.ingestion.sources.ote.client import OteClient
from energy_platform.ingestion.sources.ote.parser import MARKET, SOURCE, parse_im_price_response
from energy_platform.schemas import MarketPrice


class OteIntradayScraper(BaseScraper):
    source = SOURCE
    market = MARKET
    # No documented rate limit; the data changes once per quarter-hour (docs/ote-source.md).
    min_interval_seconds = 60
    # Observed resolution is PT15M only (docs/ote-source.md); the base class default
    # ``next_trigger`` (latest + period + offset) applies.
    period_minutes = 15
    publication_offset_seconds = 60

    def __init__(self, client: OteClient, lookback_days: int = 1) -> None:
        super().__init__(lookback_days)
        self._client = client

    async def fetch(self, window: FetchWindow) -> RawData:
        return await self._client.get_im_price_period(window.start_date, window.end_date)

    def parse(self, raw: RawData) -> list[MarketPrice]:
        return parse_im_price_response(raw)
