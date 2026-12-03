# Adding a scraper

You add a scraper by writing one package and one registry line. Shared code (runner, worker,
repository, API, Kubernetes) does not change: the worker runs everything in the registry and the
advisory lock keeps one replica per scraper. If you think you need a core change (a new field,
a different table), stop and open a separate core PR (see `/change-data-model`).

## Steps
1. **Investigate the source** (agent may help, but verify): endpoint, auth, formats, units,
   time zone, publication timing, terms of use / rate limits. **Inspect the source's actual publication timing** (when does a period's value first appear relative to the period start: before, at, or minutes after? how does it vary?), do not assume the OTE pattern. Record evidence in
   `docs/<source>-source.md`; mark anything unverified as an assumption. Never invent behaviour.
   Optional fields the source really provides (e.g. volume) may be stored as published, even if
   their semantics are not fully confirmed, provided the caveat is documented; never derive or
   fill values the source does not give.
2. **Save a real response** as `tests/fixtures/<source>_<what>.<ext>` (include edge cases: missing
   values, DST days).
3. **Create `src/energy_platform/ingestion/sources/<source>/`** with `client.py` (network only),
   `parser.py` (pure), `scraper.py` (a `BaseScraper` subclass):
   - `source`, `market` (lowercase snake_case), `min_interval_seconds` (>= 30, justified in the doc);
   - `fetch` -> raw bytes; on HTTP 429 raise `SourceRateLimited(retry_after)`;
   - `parse` -> `list[MarketPrice]` (pure; skip and log unusable items);
   - scheduling: the default `next_trigger` expects a new period every `period_minutes` (15),
     `publication_offset_seconds` after the newest stored period's end (60 s; may be zero or
     negative if the source publishes before the period starts). Set both from what you
     measured in step 1; a late publication just costs a few retries at the rate-limit floor.
     Override `next_trigger` only for non-periodic schedules (e.g. auctions);
   - settings are class constants with defaults.
4. **Register** it: one entry in `ingestion/registry.py`.
5. **Test**: `tests/unit/test_<source>_parser.py` from the fixture, scheduling tests, client tests
   with `httpx.MockTransport`. The contract tests (`test_scraper_contract.py`) run automatically.
6. **Check** (once, at the end): `ruff`, `mypy`, `lint-imports`, `pytest` (coverage >= 80% on new code).
7. **Open a PR** with the template checklist. CI plus a review (`scraper-reviewer`) must pass.

## What CI rejects
Importing the database/API/worker from a scraper, a missing rate-limit floor or fixture or source
doc, non-deterministic parsing relying on the network, coverage under 80% on changed lines,
changes to core files without code-owner approval.

## Worked examples
Copy the shape of a real scraper:
- `sources/ote/` (SOAP/XML, local date + period index converted with `timeutil`, published after
  the period starts) and `docs/ote-source.md`.
- `sources/okte/` (JSON, UTC timestamps, published before delivery). It shows how a scraper needs
  the server clock without breaking `parse` purity: the client wraps the body with the response
  `Date` header (`envelope`), and `parse` drops periods that have not started. See
  `docs/okte-source.md`.

Next planned source: OTE intraday auctions (IDA), **not yet investigated** (step 1 first). It
would be its own package: scrapers must not import each other, so shared helpers would move into
the core in a separate PR.

## Rate limiting and the worker
- The worker enforces `max(WORKER_RETRY_SECONDS, min_interval_seconds)` between runs of a scraper,
  whatever `next_trigger` returns, and honours `Retry-After` (capped at 1 h).
- Adding a scraper needs no Kubernetes change. If the source is on a new host, note it in the PR
  (there is no egress policy today).
