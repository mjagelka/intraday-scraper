"""OKTE (Slovakia) continuous intraday scraper; facts and assumptions in docs/okte-source.md."""

from energy_platform.ingestion.base import BaseScraper, FetchWindow, RawData
from energy_platform.ingestion.sources.okte.client import OkteClient
from energy_platform.ingestion.sources.okte.parser import MARKET, SOURCE, parse_idm_results
from energy_platform.schemas import MarketPrice


class OkteIntradayScraper(BaseScraper):
    source = SOURCE
    market = MARKET
    # Cache-Control max-age=60 and a new 15-minute period only every 15 minutes; no rate limit is
    # documented for this endpoint (docs/okte-source.md).
    min_interval_seconds = 60
    # A period is stored once it has started, so the next one is due at its start (latest +
    # 15 min); the few seconds absorb clock skew between OKTE and us (docs/okte-source.md).
    period_minutes = 15
    publication_offset_seconds = 5

    def __init__(self, client: OkteClient, lookback_days: int = 1) -> None:
        super().__init__(lookback_days)
        self._client = client

    async def fetch(self, window: FetchWindow) -> RawData:
        # OKTE delivery days are Slovak local days; Slovakia shares Prague's time zone, so the
        # Prague dates of the window are the right ones.
        return await self._client.get_results(window.start_date, window.end_date)

    def parse(self, raw: RawData) -> list[MarketPrice]:
        return parse_idm_results(raw)
