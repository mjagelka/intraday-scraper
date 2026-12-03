# Energy platform — intraday market data

A small, reproducible, highly available data acquisition platform for public electricity market
data. It scrapes the continuous intraday markets of two sources, stores the 15-minute
volume-weighted average prices in PostgreSQL and serves them over a read API.

| Source | Market | Service | Details |
|---|---|---|---|
| `ote` | Czech continuous intraday (IM) | SOAP | [docs/ote-source.md](docs/ote-source.md) |
| `okte` | Slovak continuous intraday (IDM) | JSON | [docs/okte-source.md](docs/okte-source.md) |

Scope is data scraping and processing only. A new scraper is added by writing a subclass of
`BaseScraper` and registering it in one list; ingestion, scheduling, locking, persistence and the API
are shared and do not change (see [docs/architecture.md](docs/architecture.md)).

| Component | What it is |
|---|---|
| API | FastAPI, 2 replicas, read-only (`/api/v1/prices`, `/health`, `/ready`) |
| Worker | 2 replicas; a PostgreSQL advisory lock per scraper lets one run each trigger |
| Database | PostgreSQL on a pinned TimescaleDB image, single instance (**not** HA) |
| Migration | Alembic, run as a Job (Kubernetes) / one-shot service (Compose) |

## Quick start — Docker Compose

Requires Docker with the Compose plugin.

```bash
docker compose up --build -d          # db -> migrate -> api + 2 workers
docker compose logs -f worker         # JSON logs; one worker runs, the other logs "lock busy"
curl 'localhost:8000/api/v1/prices?source=ote&market=intraday_continuous&order=desc&limit=3'
curl localhost:8000/ready
docker compose down -v                # stop and delete the data volume
```

The first run fetches yesterday and today from each source (a few hundred rows); after that each
new quarter-hour is picked up about a minute after it starts (OTE) or right when it starts (OKTE,
which publishes earlier but is only stored once the period has started; see its source doc).

## Quick start — Kubernetes (kind, single node)

Requires Docker, [kind](https://kind.sigs.k8s.io/) and kubectl.

```bash
./deploy/kubernetes/kind-up.sh        # cluster, image build + load, deploy, wait
kubectl -n energy-platform get pods
kubectl -n energy-platform port-forward svc/api 8080:80 &
curl 'localhost:8080/api/v1/prices?source=ote&order=desc&limit=3'
kind delete cluster --name energy     # tear down
```

**Failover demo** (workers hold the lock only while a run is in progress, so kill any worker and
watch the next trigger):

```bash
kubectl -n energy-platform get pods -l app.kubernetes.io/name=worker
kubectl -n energy-platform delete pod <one-worker-pod>
kubectl -n energy-platform logs -f <other-worker-pod>   # runs the next trigger
```

Compose equivalent: `docker kill energy-platform-worker-1`.

To deploy the image built by CI instead of the local one, change the `images:` entry in
`deploy/kubernetes/overlays/local/kustomization.yaml` to `ghcr.io/<owner>/<repo>` and a tag.

## Development and tests

Python 3.13 (pinned in `.python-version`; `uv` fetches it) and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run ruff check . && uv run ruff format --check . && uv run mypy src tests migrations
uv run pytest                          # unit tests; integration tests are skipped without a DB
```

Integration tests need a real PostgreSQL/TimescaleDB. `compose.test.yaml` starts a throwaway one
(port 55432, no persistence; separate from the dev stack). The tests truncate `market_prices`, so
never point `TEST_DATABASE_URL` at the dev database.

```bash
docker compose -f compose.test.yaml up -d --wait
TEST_DATABASE_URL=postgresql+psycopg://energy:energy@localhost:55432/energy \
  uv run pytest --cov=energy_platform --cov-report=term-missing
docker compose -f compose.test.yaml down
```

Live sources are a manual smoke test, never part of CI:
`DATABASE_URL=... uv run python -m energy_platform.worker`.

Settings are environment variables; see [.env.example](.env.example). CI is in
`.github/workflows/ci.yml` (lint, types, tests, image build, GHCR publish on `main`).

## API

`GET /api/v1/prices` — filters `source`, `market`, `from`, `to` (inclusive, on `delivery_start`;
naive timestamps are UTC), `duration_minutes`; paging `limit` (default: everything that matches, max 100000), `offset`;
`order=asc|desc`. Latest record: `order=desc&limit=1`. Prices and volumes are JSON **strings** to
stay exact. `traded_volume` is in MWh, but its meaning is source-specific: OKTE's figure may count
both sides of a trade (see [docs/okte-source.md](docs/okte-source.md)), so do not compare it
across sources. `GET /health` is liveness, `GET /ready` checks the database. The API is internal
(ClusterIP) and has no authentication.

## Documentation

- [docs/architecture.md](docs/architecture.md) — components, data flow, scheduling, HA model
- [docs/ote-source.md](docs/ote-source.md), [docs/okte-source.md](docs/okte-source.md) — verified
  source details, assumptions, timing evidence
- [docs/decisions.md](docs/decisions.md) — short decision records
- [docs/extensions.md](docs/extensions.md) — what is deliberately not implemented and how to add it
- [docs/adding-a-scraper.md](docs/adding-a-scraper.md) — how to add a source (also: `CLAUDE.md`, `.claude/`)
- [docs/ci.md](docs/ci.md) — CI stages, required checks, code owners

## Known limitations

The database is a single instance (no replication, no backups). Stored prices are never updated,
so later upstream corrections are not picked up. After an outage longer than the lookback
(default: yesterday + today) older gaps are not backfilled. Details in
[docs/extensions.md](docs/extensions.md).
