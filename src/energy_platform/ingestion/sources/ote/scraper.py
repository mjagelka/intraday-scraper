from datetime import datetime, timedelta

from energy_platform.ingestion.base import BaseScraper, FetchWindow, RawData
from energy_platform.ingestion.sources.ote.client import OteClient
from energy_platform.ingestion.sources.ote.parser import MARKET, SOURCE, parse_im_price_response
from energy_platform.schemas import MarketPrice

# Observed resolution is PT15M only (docs/ote-source.md). The trigger uses this as the period
# length; if OTE ever published a longer resolution the trigger would merely fire early and the
# worker's retry back-off would keep it from looping.
PERIOD_MINUTES = 15


class OteIntradayScraper(BaseScraper):
    source = SOURCE
    market = MARKET
    # No documented rate limit; the data changes once per quarter-hour (docs/ote-source.md).
    min_interval_seconds = 60

    def __init__(
        self, client: OteClient, lookback_days: int = 1, publication_offset_seconds: int = 60
    ) -> None:
        super().__init__(lookback_days)
        self._client = client
        self._publication_offset = timedelta(seconds=publication_offset_seconds)

    async def fetch(self, window: FetchWindow) -> RawData:
        return await self._client.get_im_price_period(window.start_date, window.end_date)

    def parse(self, raw: RawData) -> list[MarketPrice]:
        return parse_im_price_response(raw)

    def next_trigger(self, latest_delivery_start: datetime | None, now: datetime) -> datetime:
        """The period starting at T is published around T+15 s (median, p90 +53 s), so the next
        period (latest start + one period) is expected at latest + period + offset (default 60 s).
        Empty database: due immediately."""
        if latest_delivery_start is None:
            return now
        return latest_delivery_start + timedelta(minutes=PERIOD_MINUTES) + self._publication_offset
