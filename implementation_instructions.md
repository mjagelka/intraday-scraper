# ČEZ Home Assignment — Implementation Brief

Decisions below were agreed with the user; do not re-open them during implementation without asking.

## 1. Objective and constraints

Build a small, end-to-end, reproducible, highly available data acquisition and processing platform for public intraday electricity market data. Implement **one source: OTE Czech continuous intraday market (IM)**.

The assignment is judged on (in order): agentic engineering, data engineering, devops, energy domain. The scope is **data scraping and processing only** — no forecasting, trading or reporting.

- **Time budget: ~2 person-days** (self-imposed; the assignment is an intro screening). Prefer a complete working vertical slice over breadth.
- **Extensibility is the central requirement:** a new deterministic scraper must be addable without changing shared ingestion, scheduling, persistence or API code.
- **Agentic engineering = AI-assisted development**, not agents in production. Agent instructions (`CLAUDE.md`, `docs/adding-a-scraper.md`) are written **after** this implementation and do not influence it. Production fetching/parsing/persistence is deterministic Python.
- The author is a backend developer with limited DevOps experience: keep infrastructure minimal and explainable; no showcase infra.

## 2. Scope

### Implement

- OTE IM scraper via the public SOAP service (`GetImPricePeriodE`).
- Reusable scraper base class (fetch, parse, scheduling) and a shared generic runner.
- Deterministic XML parsing, Pydantic validation and normalization.
- PostgreSQL persistence on a TimescaleDB image (plain table, see §6).
- Small FastAPI read API.
- Ingestion worker (2 replicas, per-scraper advisory lock, see §5).
- Docker Compose for local development.
- Kubernetes manifests with Kustomize (base + local overlay), deployable to single-node kind.
- Alembic initial migration + Kubernetes migration Job.
- Unit and integration tests, Ruff, mypy, GitHub Actions CI.
- Documentation per §14.

### Do not implement (document in `docs/extensions.md` where relevant)

- OTE intraday auctions (IDA) scraper — documented as the first extension and the future worked example for adding a scraper.
- RSS-triggered fetching — documented as a latency optimization (§3.3).
- Database replication/failover (CloudNativePG), backups/PITR.
- TimescaleDB hypertables/compression/retention — documented as the path for future high-volume data (forecasts, trades, order books).
- Backfill CLI for outages longer than the lookback.
- Kafka, Dagster, Redis, object storage, message brokers, separate scheduler service.
- LLM/probabilistic parsing in production.
- Prometheus/Grafana/ELK, authentication, public ingress, Terraform, multi-node kind.
- Separate ingestion-run / scheduler-state tables.
- Revision history / snapshots of prices.

## 3. Verified OTE source details (2026-11-30)

### 3.1 SOAP service

- Endpoint: `https://www.ote-cr.cz/pw-data/services/PublicDataService` (WSDL: same URL + `?wsdl`). The older `/services/PublicDataService/wsdl` URL returns 404.
- Namespace: `http://www.ote-cr.cz/schema/service/public`; SOAPAction: `http://www.ote-cr.cz/schema/service/public/GetImPricePeriodE`.
- No authentication; no documented rate limits.
- Request: `GetImPricePeriodE(StartDate: date, EndDate: date, StartPeriod?: int, EndPeriod?: int)`. Dates are Prague market-local delivery dates.
- Response: `Result/Item*`, each `Item{Date, PeriodResolution, PeriodIndex, Emerg?, Price?, Volume?}`.
  - Observed `PeriodResolution` only `PT15M`; parse ISO 8601 duration generically (support `PT60M`/`PT1H`).
  - `Price` = volume-weighted average price, **assumed EUR/MWh** (no currency field; documented assumption).
  - `Volume` = traded volume, MWh.
  - `Emerg` is undocumented; ignore it (documented).
  - `Price`/`Volume` are optional in the XSD. Items without `Price` are skipped (logged as skipped), never stored as artificial rows.
- Observed: no gaps; every item had a price.

Save a real response (e.g. two days) as a test fixture.

### 3.2 Publication timing (from OTE RSS feed, 340 events, 2026-11-27..30)

- IM data is published ~every 15 min, aligned with delivery quarter-hours.
- Offset from quarter-hour boundary: median +16 s, p10 −11 s, p90 +53 s, max +198 s.
- Live check: at ~12:10 local, period 49 (12:00–12:15) was already available → the period starting at T is published around T+15 s.

### 3.3 RSS (not implemented)

- Feed: `https://www.ote-cr.cz/smart-folder-information/RSS` (RSS 1.0/RDF, ~650 items, ~3.5 days).
- Items carry only a title (e.g. `Intra-Day Market electricity data was published`) and `dc:date` (apparently Prague local, no TZ). No payload, mixed event types (block contracts, gas, day-ahead…).
- Documented option: poll RSS every ~5 s and trigger the SOAP fetch on a new matching item → latency ~15–20 s instead of ~1 min. Caveats: fragile title matching, no TZ, no SLA. Simpler alternative: SOAP at T+20 s with 15 s retries.

## 4. Architecture

One repository, one Python package, one Docker image, different commands:

1. **API Deployment** — FastAPI, **2 replicas**, ClusterIP Service.
2. **Worker Deployment** — **2 replicas**, coordinated by Postgres advisory locks.
3. **Database** — TimescaleDB image, one StatefulSet instance with PVC.
4. **Migration Job** — `alembic upgrade head`, run before rolling out API/worker.

```text
OTE SOAP -> OTE client -> deterministic parser -> Pydantic models
                                                     |
                     worker loop (per scraper: due? -> advisory lock -> runner)
                                                     |
                                              repository -> PostgreSQL
                                                     |
                                                FastAPI API -> internal consumers
```

## 5. Scraper abstraction, ingestion and scheduling

### 5.1 Contract

Each scraper is a subclass providing identity, acquisition, parsing and scheduling. Shared code owns orchestration, locking and persistence. Conceptually:

```python
class BaseScraper(ABC):
    source: ClassVar[str]          # e.g. "ote"
    market: ClassVar[str]          # e.g. "intraday_continuous"

    @abstractmethod
    async def fetch(self, window: FetchWindow) -> RawData: ...
    @abstractmethod
    def parse(self, raw: RawData) -> list[MarketPrice]: ...   # pure, deterministic, no I/O
    def fetch_window(self, now: datetime) -> FetchWindow: ...  # lookback
    def next_trigger(self, latest_delivery_start: datetime | None, now: datetime) -> datetime:
        ...  # default: fixed interval; subclasses override
```

- Scrapers are registered in one explicit registry (a list/dict in code); the worker iterates it.
- Scrapers must not touch the database, FastAPI or Kubernetes.
- `parse` is testable from saved XML fixtures without network.

### 5.2 Runner (shared, generic)

1. Compute the fetch window (lookback).
2. Fetch, parse, validate via shared Pydantic models.
3. Ask the repository which natural keys already exist in the window.
4. Insert only new records with `INSERT ... ON CONFLICT DO NOTHING` (constraint remains the final safeguard).
5. Emit one structured log line with counts and duration.

### 5.3 Idempotency

- Records are immutable; never updated. `retrieved_at` set on first insert only.
- Upstream corrections of stored values are not reflected (documented limitation).
- No artificial rows for missing intervals.

### 5.4 Lookback

- OTE accepts whole dates: request **yesterday..today (Prague dates)** — configurable `OTE_LOOKBACK_DAYS` (default 1). Covers ≥24 h; handles initial population and short outages.
- Outages beyond lookback: documented (increase lookback / future backfill CLI).

### 5.5 Scheduling

- Base class default `next_trigger`: fixed interval (config).
- **OTE IM override:** `next_trigger = latest_delivery_start + duration + offset`, offset default **60 s** (`OTE_PUBLICATION_OFFSET_SECONDS`). Empty DB → due immediately.
- **Retry / no new data:** after any run (failed or with no new rows), the scraper is not run again before `last_attempt + retry_interval` (default **60 s**, `WORKER_RETRY_SECONDS`). `last_attempt` lives in memory only; losing it on restart causes at most one immediate extra run. This prevents tight loops without a scheduler-state table.
- Timezones: store UTC; interpret delivery dates/period indices in `Europe/Prague`.
- Loop: for each registered scraper, if due → try lock → run; then sleep until the earliest next trigger (capped, e.g. ≤ 30 s, to stay responsive to SIGTERM and lock changes).
- Graceful SIGTERM: finish/abort current run, release locks, exit.

### 5.6 High availability: advisory lock per scraper

- Both worker replicas run the same loop. Before running a scraper, acquire `pg_try_advisory_lock(<stable key derived from source+market>)` on a **dedicated DB connection** held for the run.
- **After acquiring the lock, re-check from the DB that the scraper is still due** (the other replica may have just finished the run); if not due, release and skip.
- Release in `finally`. If a pod dies, its connection drops and Postgres releases the lock automatically → the other replica takes over on its next check (~seconds).
- Result: one SOAP call per trigger, clean logs, no extra infrastructure; the unique constraint remains the safety net.
- DB down → nobody can run, but nothing could be written anyway.

## 6. Data model

One table `market_prices`, plain PostgreSQL table (no hypertable):

| Field | Type | Notes |
|---|---|---|
| `source` | VARCHAR | `ote` |
| `market` | VARCHAR | `intraday_continuous` (future: `intraday_auction_ida1`…) |
| `delivery_start` | TIMESTAMPTZ | UTC |
| `duration_minutes` | SMALLINT | from `PeriodResolution` |
| `price` | NUMERIC | EUR/MWh |
| `currency` | VARCHAR(3) | `EUR` |
| `traded_volume` | NUMERIC NULL | MWh |
| `retrieved_at` | TIMESTAMPTZ | first ingestion, UTC |

- **Primary key = natural key `(source, market, delivery_start, duration_minutes)`. No UUID.** This keeps the option to convert to a hypertable later (unique indexes must include the time column).
- Database image: `timescale/timescaledb` (pinned tag, PostgreSQL 17). Creating the extension is optional in the initial migration; no TimescaleDB features are used now.
- SQLAlchemy 2.x, Alembic with one initial migration.
- Expected volume ~100 rows/day for IM — plain table + PK index is sufficient.

### Time conversion

- UTC start = (Prague local midnight of `Date` converted to UTC) + (`PeriodIndex` − 1) × duration. Computing in absolute time handles DST days (92 / 100 quarter-hours) without ambiguous local times.
- Validate `PeriodIndex` against the number of periods in that local day.
- Unit tests: normal day, spring-forward, fall-back.

## 7. API

- `GET /api/v1/prices` — filters `source`, `market`, `from`, `to` (delivery_start), `duration_minutes`; `limit` (default 100, max 1000), `offset`, `order` (`asc`/`desc` by `delivery_start`). Validate `from <= to`. Latest record = `order=desc&limit=1`.
- `GET /health` — liveness. `GET /ready` — includes DB connectivity.
- Internal ClusterIP only; auth documented as a production concern.

## 8. Technology

Python **3.13**, uv (`pyproject.toml`, `uv.lock`, `.python-version`), FastAPI, Pydantic (+ pydantic-settings), SQLAlchemy 2.x, Alembic, async HTTP client (httpx), Ruff, mypy, pytest, Docker, Docker Compose, Kubernetes + Kustomize, kind (single node), GitHub Actions.

## 9. Kubernetes and local development

- Compose: DB + migration + API + worker (2 workers optional locally) for development.
- Kustomize `base/` + `overlays/local/` (kind). No elaborate templating.
- Resources: API Deployment (2 replicas, liveness/readiness probes, PDB `minAvailable: 1`, soft pod anti-affinity), worker Deployment (2 replicas, PDB, soft anti-affinity), DB StatefulSet + PVC + Service, ConfigMap, Secret (local overlay contains clearly marked dev-only credentials), migration Job.
- **Worker liveness:** loop touches a heartbeat file each iteration; `exec` liveness probe fails if older than ~3 min. No HTTP server in the worker.
- Single-node kind only. Document the failover demo: `kubectl delete pod <worker holding lock>` → the other replica runs the next trigger.
- DB HA documented only (CloudNativePG primary/standby, streaming replication, failover; replication ≠ backup; TimescaleDB requires a compatible image). Do not claim the DB is HA.

## 10. Configuration

Pydantic Settings from env vars; `.env.example` committed, no secrets. Values: DB URL, OTE endpoint, HTTP timeout, `OTE_LOOKBACK_DAYS`, `OTE_PUBLICATION_OFFSET_SECONDS`, `WORKER_RETRY_SECONDS`, worker max sleep, heartbeat path, API host/port, log level.

## 11. Logging

Structured JSON to stdout: source, market, run start, duration, success/failure, counts (received, parsed, skipped-invalid, inserted, duplicates), latest delivery period, lock acquired/skipped, errors without secrets.

## 12. Testing and CI

Unit:
- Parser with real fixtures (incl. item without `Price`).
- Time conversion incl. both DST transitions.
- `next_trigger` (IM override, default, empty DB) and retry/no-new-data behaviour.
- Pydantic validation.

Integration (against a real PostgreSQL/TimescaleDB):
- Runner end-to-end with a fake/fixture client → repository → DB.
- Duplicate prevention; existing records unchanged (`retrieved_at` preserved).
- Advisory lock: second acquirer is refused while the first holds it.
- API filtering, ordering, limit/offset, health/ready.

Live OTE call = manual smoke test, not in CI.

GitHub Actions (`.github/workflows/ci.yml`, GitHub-hosted runners): install from `uv.lock`; Ruff lint + format check; mypy; pytest with a TimescaleDB service container; Docker build; publish image to GHCR on push to `main` using `GITHUB_TOKEN`.

## 13. Repository layout (guidance)

```text
src/energy_platform/
  api/            main.py, routes/
  ingestion/      base.py, runner.py, registry.py, locking.py, sources/ote/{client,parser,scraper}.py
  database/       models.py, repository.py, session.py
  schemas/        normalized Pydantic models
  config.py
  worker.py
tests/{unit,integration,fixtures}/
migrations/
deploy/kubernetes/{base,overlays/local}/
.github/workflows/ci.yml
Dockerfile, compose.yaml, pyproject.toml, uv.lock, .python-version, .env.example
README.md
docs/
```

Dependency direction: sources → base contract + schemas; runner → contract + repository; worker/API → shared services. No empty abstractions.

## 14. Documentation

- `README.md` — purpose, quick start (Compose, kind), tests, links into `docs/`.
- `docs/architecture.md` — components, data flow, HA model (2 API, 2 workers with advisory lock), DB setup and its HA limits.
- `docs/ote-source.md` — verified OTE details and evidence (§3), assumptions (EUR, `Emerg`), timing analysis.
- `docs/decisions.md` — lightweight ADRs: advisory lock, TimescaleDB image without hypertables, natural key PK, SOAP polling vs. RSS, single scraper (IM only), no CronJob.
- `docs/extensions.md` — IDA, RSS trigger, CloudNativePG + backups, hypertables/compression/retention, backfill CLI, auth/ingress, monitoring — each with why deferred and how to add.
- **Later, not now:** `CLAUDE.md` and `docs/adding-a-scraper.md` (IDA as worked example).

## 15. Acceptance criteria

1. System starts locally with documented commands (Compose and kind).
2. OTE adapter fetches and parses real IM data from the verified endpoint.
3. Parsing/normalization deterministic and fixture-tested, incl. DST.
4. Two worker replicas run; exactly one executes each scraper run (advisory lock); killing it lets the other continue.
5. Next trigger derived from persisted data + verified publication timing; no tight loop on empty results.
6. Initial ingestion and short-outage recovery via rolling lookback.
7. Records immutable; duplicates ignored; UTC timestamps; natural-key PK.
8. API returns filtered/ordered records; health/ready work.
9. Kustomize manifests deploy API (2), worker (2), DB and migration Job to kind.
10. CI committed: lint, types, tests, image build, GHCR publish on `main`.
11. Docs explain what is implemented vs. deferred.

## 16. Execution order

1. Project skeleton (uv, ruff, mypy, pytest), save real OTE fixture.
2. Schemas, time conversion, parser + unit tests.
3. DB model, migration, repository + integration tests.
4. Base scraper, runner, OTE scraper, scheduling, advisory lock, worker loop.
5. API + tests.
6. Dockerfile, Compose, end-to-end local run.
7. Kubernetes/Kustomize, kind deployment, failover check.
8. CI workflow.
9. Docs.

If something cannot be verified, choose a conservative configurable default and document it. Never invent OTE behaviour.
