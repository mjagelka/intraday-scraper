"""The one explicit scraper registry: add a new scraper by adding a line here."""

from energy_platform.config import Settings
from energy_platform.ingestion.base import BaseScraper
from energy_platform.ingestion.sources.okte.client import OkteClient
from energy_platform.ingestion.sources.okte.scraper import OkteIntradayScraper
from energy_platform.ingestion.sources.ote.client import OteClient
from energy_platform.ingestion.sources.ote.scraper import OteIntradayScraper


def build_scrapers(settings: Settings) -> list[BaseScraper]:
    return [
        OteIntradayScraper(OteClient()),
        OkteIntradayScraper(OkteClient()),
    ]
