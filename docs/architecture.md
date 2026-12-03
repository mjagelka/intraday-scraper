# Architecture

## Components

One repository, one Python package (`energy_platform`), one Docker image, different commands.

| Component | Command | Notes |
|---|---|---|
| API | `python -m energy_platform.api.main` | FastAPI; 2 replicas; read-only |
| Worker | `python -m energy_platform.worker` | 2 replicas; scrapes and stores |
| Migration | `alembic upgrade head` | Kubernetes Job / Compose one-shot |
| Database | `timescale/timescaledb:2.32.1-pg17` | single StatefulSet instance + PVC |

```text
OTE SOAP / OKTE JSON -> client -> parser -> MarketPrice (Pydantic)
                                        |
        worker loop: due? -> advisory lock -> still due? -> runner
                                        |
                              repository -> PostgreSQL
                                        |
                                  FastAPI -> internal consumers
```

Code layout and dependency direction: `ingestion/sources/*` depend on the contract
(`ingestion/base.py`) and `schemas/`; the runner depends on the contract and the repository; the
worker and the API use the shared services. Scrapers never touch the database, FastAPI or
Kubernetes.

## The scraper contract

A scraper is a `BaseScraper` subclass providing `source`, `market`, `fetch(window)` (network I/O
only), `parse(raw)` (pure, deterministic, no I/O), optionally `fetch_window(now)` and
`next_trigger(latest_delivery_start, now)`. Scrapers are listed in one explicit registry
(`ingestion/registry.py`); the worker iterates it. Adding a scraper requires no change to the runner,
worker, repository or API.

## Run (shared runner)

1. `fetch_window(now)`: a rolling lookback in market-local dates (default yesterday..today).
2. `fetch`, `parse`; records for another source/market than declared are rejected.
3. Insert with `INSERT ... ON CONFLICT DO NOTHING`: rows whose natural key exists are skipped by
   the database itself, so the primary key is the only deduplication mechanism.
4. Log one JSON line: success, duration, parsed / inserted / duplicates, latest delivery period, error.

Records are immutable: never updated, `retrieved_at` is set once by the database on first insert.
A failed run writes nothing. Because every run re-requests the lookback window and skips what is
stored, the first successful run after a gap (or after a period was skipped) fills every missing
period in the window; no artificial rows are ever written for missing data.

## Parsing policy

An item without `Price`, or any malformed item, is never stored: it is logged as a `WARNING` and
skipped, the remaining valid items are saved. A response that is unusable as a whole (not XML, SOAP
Fault, no `Result`) fails the run. OTE is not expected to send malformed items, so a warning means
the parser needs attention. OKTE follows the same policy; a period without trades (no price) is
skipped quietly. See [decisions.md](decisions.md).

## Scheduling

- Default trigger (`BaseScraper.next_trigger`): `latest stored delivery start + period_minutes +
  publication_offset_seconds`; empty database: due immediately. Both are class constants set per
  scraper from measurements:

  | Scraper | Offset | Why |
  |---|---|---|
  | OTE | +60 s | a period appears shortly after it starts, sometimes minutes late |
  | OKTE | +5 s | published ~30 min ahead, but only stored once started (clock-skew margin) |
- Retry / no new data: after any run (failed or with no new rows) a scraper is not run again
  before `last attempt + WORKER_RETRY_SECONDS` (default 60 s). The state is in worker memory only;
  losing it on restart causes at most one extra immediate run, and no scheduler-state table is needed.
- The loop sleeps until the earliest due time, at most `WORKER_MAX_SLEEP_SECONDS` (30 s), so it
  stays responsive to SIGTERM. SIGTERM lets the current run finish (bounded by the 30 s HTTP
  timeout; the pod grace period is 45 s).
- Times are stored in UTC. The fetch window is a range of `Europe/Prague` dates (Slovakia shares
  the time zone). OTE gives a local date plus a period index: start = Prague midnight (as UTC) +
  (index − 1) × duration, which handles the 92- and 100-period DST days without ambiguous local
  times. OKTE gives UTC timestamps directly. Both DST days are covered by real fixtures of both.

## High availability

- **API:** 2 replicas, readiness `/ready` (database reachable), liveness `/health`, PodDisruptionBudget
  `minAvailable: 1`, soft pod anti-affinity.
- **Worker:** 2 replicas run the same loop. Before running a scraper a worker takes
  `pg_try_advisory_lock(<key from source+market>)` on a dedicated, non-pooled connection, then
  **re-checks from the database that the scraper is still due** (the other replica may just have
  run it). The lock is released in a `finally`; if a pod dies its connection drops and Postgres
  releases the lock, so the other replica takes over at its next check. The result is one SOAP call
  per trigger without extra infrastructure. If a worker finds the lock busy it re-checks after 5 s.
  Liveness is an `exec` probe on a heartbeat file the loop touches every iteration.
- **Known side effect:** the retry back-off is per replica. While a period is late both replicas
  retry about once a minute, up to two SOAP calls a minute. The unique key keeps the data correct.
- **Database: not highly available.** A single instance with a PVC. If it is down nothing can be
  ingested or served, and nothing could be written anyway. Replication and backups are described in
  [extensions.md](extensions.md). Replication is not a backup.

## Data model

One plain table `market_prices`; the primary key is the natural key
`(source, market, delivery_start, duration_minutes)`; `price` is EUR/MWh, `traded_volume` MWh. The volume's meaning is source-specific (OKTE may count
both sides of a trade, see [okte-source.md](okte-source.md)), so it is not comparable across sources.
There is no surrogate id. Keeping the time column in the key leaves the option of converting
to a TimescaleDB hypertable later. The expected volume is about 100 rows a day for IM.

## Logging

Structured JSON to stdout (`ts`, `level`, `logger`, `message` plus event fields):
`scrape_run` (source, market, success, duration, parsed, inserted, duplicates, latest delivery
start, error), `lock` (acquired or skipped, due or not), parser warnings for skipped items, worker
start/stop. Errors carry the exception type and message; settings and credentials are not logged.

## Kubernetes

Kustomize `base/` + `overlays/local/` for single-node kind. API and worker pods wait for the
migration in an init container (`alembic current` must report `(head)`), so a single
`kubectl apply -k` deploys everything in order. Pods run non-root with dropped capabilities and a
read-only root filesystem, and with `enableServiceLinks: false` (the Service named `api` would
otherwise inject an `API_PORT` that clashes with our setting). The local overlay contains dev-only
credentials, clearly marked.
