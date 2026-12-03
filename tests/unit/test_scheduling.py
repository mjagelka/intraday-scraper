from datetime import UTC, datetime, timedelta

import pytest
from tests.helpers import FixtureOte

from energy_platform.ingestion.base import BaseScraper, FetchWindow
from energy_platform.ingestion.sources.okte.client import OkteClient
from energy_platform.ingestion.sources.okte.scraper import OkteIntradayScraper
from energy_platform.ingestion.sources.ote.scraper import OteIntradayScraper
from energy_platform.schemas import MarketPrice
from energy_platform.worker import compute_due_at, not_before_after_attempt

NOW = datetime(2026, 11, 30, 12, 20, tzinfo=UTC)
LATEST = datetime(2026, 11, 30, 12, 15, tzinfo=UTC)  # period 12:15-12:30 UTC stored


def test_ote_next_trigger_is_latest_plus_period_plus_offset() -> None:
    scraper = FixtureOte().scraper()
    assert scraper.next_trigger(LATEST, NOW) == datetime(2026, 11, 30, 12, 31, tzinfo=UTC)


def test_ote_offset_is_configurable(monkeypatch: pytest.MonkeyPatch) -> None:
    # The offset is a class constant, so a different value is a different class attribute.
    monkeypatch.setattr(OteIntradayScraper, "publication_offset_seconds", 20)
    scraper = FixtureOte().scraper()
    assert scraper.next_trigger(LATEST, NOW) == LATEST + timedelta(minutes=15, seconds=20)


def test_okte_next_trigger_is_the_start_of_the_next_period_plus_margin() -> None:
    scraper = OkteIntradayScraper(OkteClient())
    assert scraper.next_trigger(LATEST, NOW) == LATEST + timedelta(minutes=15, seconds=5)


def test_okte_empty_database_is_due_immediately() -> None:
    assert OkteIntradayScraper(OkteClient()).next_trigger(None, NOW) == NOW


def test_ote_empty_database_is_due_immediately() -> None:
    assert FixtureOte().scraper().next_trigger(None, NOW) == NOW


class _Dummy(BaseScraper):
    source = "dummy"
    market = "m"
    min_interval_seconds = 30

    async def fetch(self, window: FetchWindow) -> bytes:
        return b""

    def parse(self, raw: bytes) -> list[MarketPrice]:
        return []


def test_default_next_trigger_is_next_period_plus_offset() -> None:
    # Default: 15 min period, +60 s offset. Not "latest + 60 s": no minute-by-minute polling.
    assert _Dummy().next_trigger(LATEST, NOW) == LATEST + timedelta(minutes=15, seconds=60)


def test_default_next_trigger_allows_publication_before_period_start() -> None:
    class Early(_Dummy):
        publication_offset_seconds = -120

    assert Early().next_trigger(LATEST, NOW) == LATEST + timedelta(minutes=13)


def test_publication_offset_that_would_poll_too_fast_is_rejected() -> None:
    class TooFast(_Dummy):
        publication_offset_seconds = -(15 * 60) + 10

    with pytest.raises(TypeError, match="poll too fast"):
        TooFast()


def test_default_next_trigger_empty_database_is_due_immediately() -> None:
    assert _Dummy().next_trigger(None, NOW) == NOW


def test_fetch_window_uses_prague_dates_and_lookback() -> None:
    # 22:30 UTC on 11-29 is already 23:30 on 11-29 in Prague; 23:30 UTC is 00:30 on 11-30.
    scraper = _Dummy(lookback_days=1)
    w1 = scraper.fetch_window(datetime(2026, 11, 29, 22, 30, tzinfo=UTC))
    assert (w1.start_date.isoformat(), w1.end_date.isoformat()) == ("2026-11-28", "2026-11-29")
    w2 = scraper.fetch_window(datetime(2026, 11, 29, 23, 30, tzinfo=UTC))
    assert (w2.start_date.isoformat(), w2.end_date.isoformat()) == ("2026-11-29", "2026-11-30")


def test_fetch_window_lookback_zero() -> None:
    w = _Dummy(lookback_days=0).fetch_window(NOW)
    assert w.start_date == w.end_date


def test_retry_backoff_delays_due_time_after_a_run_without_new_data() -> None:
    # Data overdue (trigger in the past) but we just ran: must wait out the retry interval.
    trigger = NOW - timedelta(minutes=5)
    not_before = not_before_after_attempt(NOW, 60)
    assert not_before == NOW + timedelta(seconds=60)
    assert compute_due_at(trigger, not_before) == NOW + timedelta(seconds=60)


def test_backoff_does_not_delay_a_later_trigger() -> None:
    trigger = NOW + timedelta(minutes=10)
    assert compute_due_at(trigger, NOW + timedelta(seconds=60)) == trigger


def test_no_backoff_state_means_trigger_time() -> None:
    assert compute_due_at(NOW, None) == NOW
