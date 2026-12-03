"""The one explicit scraper registry: add a new scraper by adding a line here."""

from energy_platform.config import Settings
from energy_platform.ingestion.base import BaseScraper
from energy_platform.ingestion.sources.okte.client import OkteClient
from energy_platform.ingestion.sources.okte.scraper import OkteIntradayScraper
from energy_platform.ingestion.sources.ote.client import OteClient
from energy_platform.ingestion.sources.ote.scraper import OteIntradayScraper


def build_scrapers(settings: Settings) -> list[BaseScraper]:
    # ``settings`` is unused today (scraper settings are class constants); it is kept so a future
    # scraper that needs configuration does not change this signature.
    return [
        OteIntradayScraper(OteClient()),
        OkteIntradayScraper(OkteClient()),
    ]
