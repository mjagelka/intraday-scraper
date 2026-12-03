# Decisions

Short records of decisions that shaped the design, with the reason and the cost.

## 1. PostgreSQL advisory lock per scraper (no CronJob, no scheduler service)
Mechanism in [architecture.md](architecture.md#high-availability). **Why:** no extra infrastructure and a
natural failover, one SOAP call per trigger. **Cost:** a worker that cannot reach the database cannot
run; retry state is per replica, so a late period can be polled by both (see architecture).
A Kubernetes CronJob was rejected: one-minute granularity cannot follow publication timing and its
failover is slower.

## 2. TimescaleDB image, plain table
The image is `timescale/timescaledb` (pinned PostgreSQL 17), but no hypertable or extension feature
is used: about 100 rows a day does not justify it. **Why keep the image:** the target domain
(forecasts, trades, order books) will need hypertables, and the primary key already contains the time
column so conversion stays possible. **Cost:** a heavier image than plain PostgreSQL.

## 3. Natural-key primary key, no UUID
`(source, market, delivery_start, duration_minutes)`. Deduplication is the key itself, and
unique indexes on a future hypertable must include the time column anyway.

## 4. OTE: SOAP polling instead of RSS triggering
The SOAP service is documented, typed and carries exact volumes. Polling at latest + 15 min + 60 s,
then every 60 s, is simple and tolerant of publication lag (3–4 min seen). RSS would cut latency
from about a minute to 15–20 s but depends on fragile title matching and a timezone-less date.

## 5. OTE: SOAP over the JSON chart feed
Same prices, but volume is rounded, one date per request and it is an undocumented website internal.

## 6. One scraper first, a second to prove extensibility
The platform started as a vertical slice with OTE IM only. OKTE (Slovak IDM) was then added as a
pure scraper PR: its own package, one registry line, tests, fixtures and a source doc, with no
change to the runner, worker, repository or API. It differs on purpose (JSON, UTC timestamps,
publication ahead of delivery), which is what validated the contract. OTE IDA remains the next
documented extension.

## 7. Bad items are skipped with a warning, not fatal
Policy in [architecture.md](architecture.md#parsing-policy). **Considered and rejected:** failing the whole run on any bad item. A
permanently bad item in the lookback window would then block all ingestion, including valid new
records, for up to two days. **Cost:** a systematic parsing bug shows only as warnings, so those
need watching.

## 8. Immutable records
Rows are never updated and `retrieved_at` is set once on first insert. **Cost:** later upstream
corrections are not reflected (documented limitation); a revision history was deferred.

## 9. Retry state in memory only
After any run a scraper waits `WORKER_RETRY_SECONDS` before the next attempt. This prevents tight
loops without a scheduler-state table; a restart loses it and causes at most one extra run.

## 10. Prices as JSON strings
`Decimal` values are serialized as strings to stay exact (OTE volumes have 3 decimals). Clients
must parse them.

## 11. Python and tooling
Python 3.13 (compatible with newer interpreters; uv fetches the pinned one), uv with a lockfile,
Ruff, mypy strict, pytest. Integration tests use a real PostgreSQL/TimescaleDB, never a mock.

## 12. Migration ordering via an init container
One `kubectl apply -k` deploys everything: API and worker pods wait until `alembic current`
reports `(head)`. A separate ordered apply step would be easy to get wrong.

## 13. Guardrails for agents and juniors are enforced in CI
Instructions (`CLAUDE.md`, skills) guide the agent; CI is the guarantee. Scrapers are isolated by
import-linter, every registered scraper is put under contract tests automatically (rate-limit floor,
fixture, source doc, trigger sanity), unit tests cannot use the network, coverage must be >= 80%
overall and on changed lines, and shared-core paths are code-owned. Scraper settings are class
constants so adding a scraper never touches Kubernetes or `Settings`.
