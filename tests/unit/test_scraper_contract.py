"""Contract every registered scraper must satisfy. Runs automatically for new scrapers.

Adding a scraper to ``ingestion/registry.py`` is enough to put it under these tests.
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from energy_platform.config import Settings
from energy_platform.ingestion.base import MIN_ALLOWED_INTERVAL_SECONDS, BaseScraper
from energy_platform.ingestion.registry import build_scrapers

ROOT = Path(__file__).resolve().parents[2]
NOW = datetime(2026, 11, 30, 12, 20, tzinfo=UTC)

SCRAPERS = build_scrapers(Settings())


def _id(scraper: BaseScraper) -> str:
    return f"{scraper.source}:{scraper.market}"


def test_registry_has_unique_source_market_pairs() -> None:
    ids = [_id(s) for s in SCRAPERS]
    assert len(ids) == len(set(ids))


@pytest.mark.parametrize("scraper", SCRAPERS, ids=_id)
def test_identity_is_lowercase_snake_case(scraper: BaseScraper) -> None:
    for value in (scraper.source, scraper.market):
        assert value.replace("_", "").isalnum() and value == value.lower()


@pytest.mark.parametrize("scraper", SCRAPERS, ids=_id)
def test_declares_rate_limit_floor(scraper: BaseScraper) -> None:
    assert scraper.min_interval_seconds >= MIN_ALLOWED_INTERVAL_SECONDS


@pytest.mark.parametrize("scraper", SCRAPERS, ids=_id)
def test_next_trigger_empty_db_is_due_now_and_never_in_the_past_otherwise(
    scraper: BaseScraper,
) -> None:
    assert scraper.next_trigger(None, NOW) <= NOW
    latest = NOW - timedelta(minutes=5)
    # Never sooner than the rate-limit floor after the newest data, and never in a tight loop.
    assert scraper.next_trigger(latest, NOW) >= latest + timedelta(
        seconds=scraper.min_interval_seconds
    )


@pytest.mark.parametrize("scraper", SCRAPERS, ids=_id)
def test_fetch_window_is_ordered(scraper: BaseScraper) -> None:
    window = scraper.fetch_window(NOW)
    assert window.start_date <= window.end_date


@pytest.mark.parametrize("scraper", SCRAPERS, ids=_id)
def test_has_saved_fixture_and_source_evidence_doc(scraper: BaseScraper) -> None:
    fixtures = list((ROOT / "tests" / "fixtures").glob(f"{scraper.source}_*"))
    assert fixtures, f"save a real response as tests/fixtures/{scraper.source}_*"
    doc = f"docs/{scraper.source}-source.md"
    assert (ROOT / doc).exists(), f"document source evidence and rate-limit justification in {doc}"


@pytest.mark.parametrize("scraper", SCRAPERS, ids=_id)
def test_has_parser_tests(scraper: BaseScraper) -> None:
    tests = list((ROOT / "tests" / "unit").glob(f"test_{scraper.source}_*parser*.py"))
    assert tests, f"add tests/unit/test_{scraper.source}_parser.py (fixture-based)"
