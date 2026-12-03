"""The one explicit scraper registry: add a new scraper by adding a line here."""

from energy_platform.config import Settings
from energy_platform.ingestion.base import BaseScraper
from energy_platform.ingestion.sources.okte.client import OkteClient
from energy_platform.ingestion.sources.okte.scraper import OkteIntradayScraper
from energy_platform.ingestion.sources.ote.client import OteClient
from energy_platform.ingestion.sources.ote.scraper import OteIntradayScraper


def build_scrapers(settings: Settings) -> list[BaseScraper]:
    return [
        OteIntradayScraper(
            OteClient(settings.ote_endpoint, settings.ote_http_timeout_seconds),
            lookback_days=settings.ote_lookback_days,
            publication_offset_seconds=settings.ote_publication_offset_seconds,
        ),
        OkteIntradayScraper(OkteClient()),
    ]
