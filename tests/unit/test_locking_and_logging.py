import json
import logging

from energy_platform.ingestion.locking import lock_key
from energy_platform.logging_config import JsonFormatter


def test_lock_key_is_stable_and_bigint() -> None:
    key = lock_key("ote", "intraday_continuous")
    assert key == lock_key("ote", "intraday_continuous")
    assert -(2**63) <= key < 2**63


def test_lock_keys_differ_per_scraper() -> None:
    assert lock_key("ote", "intraday_continuous") != lock_key("ote", "intraday_auction_ida1")
    assert lock_key("ote", "a") != lock_key("other", "a")


def test_json_formatter_includes_extra_fields() -> None:
    record = logging.LogRecord("x.y", logging.INFO, "f.py", 1, "run %s", ("done",), None)
    record.inserted = 5
    record.source = "ote"
    out = json.loads(JsonFormatter().format(record))
    assert out["message"] == "run done"
    assert out["level"] == "INFO"
    assert out["logger"] == "x.y"
    assert out["inserted"] == 5
    assert out["source"] == "ote"
    assert "ts" in out
