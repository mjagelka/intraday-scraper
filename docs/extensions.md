# Deliberately not implemented

Each item: why it was deferred and how to add it.

## OTE intraday auctions (IDA) scraper — first extension
**Why deferred:** scope; one source is enough for a vertical slice. **How:** subclass `BaseScraper`
with `market = "intraday_auction_ida1"` (and so on), implement `fetch` and a pure `parse`, override
`next_trigger` to the auction result times, add the instance to `ingestion/registry.py`, add fixtures
and parser tests. No change to the runner, worker, repository or API. The IDA service, fields and
publication times have **not** been investigated here and must be verified against OTE first.
The schema already separates auction markets by `market` and `duration_minutes`.

## RSS-triggered fetching
**Why deferred:** only latency (about a minute to 15–20 s); fragile title matching, no timezone, no
SLA. **How:** poll the feed about every 5 s and call the scraper when a new matching item appears;
keep the time-based trigger as fallback.

## Database replication, failover and backups
**Why deferred:** the platform's HA story is API + workers; do not claim the database is HA.
**How:** CloudNativePG (primary and standby with streaming replication, automatic failover) with a
TimescaleDB-compatible image, plus scheduled base backups and WAL archiving to object storage
(PITR). Replication is not a backup.

## Hypertables, compression, retention
**Why deferred:** about 100 rows a day for IM. **How:** `CREATE EXTENSION timescaledb` and
`create_hypertable('market_prices', 'delivery_start')` in a migration, then compression and
retention policies. The primary key already includes `delivery_start`. Do this for high-volume data
(forecasts, trades, order books).

## Backfill after long outages
**Why deferred:** the rolling lookback (`lookback_days`, default 1) covers short outages.
**How:** pass a larger `lookback_days` to the scraper for a one-off run, or add a CLI that walks a date range through
the same runner.

## Revision history for corrected prices
**Why deferred:** records are immutable and later upstream corrections are not picked up.
**How:** a history table or a `revision` column in the key, with a policy for which revision wins.

## Authentication, ingress, secrets
**Why deferred:** the API is internal (ClusterIP). **How:** an ingress with TLS and an auth layer
(OIDC or API keys); replace the dev-only Secret with a secret manager (External Secrets or sealed
secrets); point the overlay at the CI-built `ghcr.io` image.

## Monitoring and alerting
**Why deferred:** structured logs suffice for the slice. **How:** export metrics (runs, lag between
latest delivery start and now, skipped items) to Prometheus; alert on stale data and on parser
warnings. Parser warnings are the signal that OTE changed.

## Multi-node and production Kubernetes
**Why deferred:** single-node kind only. **How:** more nodes make the existing anti-affinity and PDBs
effective; add resource tuning, network policies and a real storage class.

## Not planned
Kafka, Dagster, Redis, object storage and message brokers, a separate scheduler service, LLM or
probabilistic parsing in production. Production fetching, parsing and persistence stay deterministic.

## Agent tooling assumptions (Claude Code)
**Assumption:** the whole team uses Claude Code. Agent guidance lives in `CLAUDE.md`,
`.claude/skills/` (`/add-scraper`, `/change-data-model`), `.claude/agents/scraper-reviewer.md`,
`.claude/settings.json` (format hook, status line with cost, ask-before-editing core paths) and
`docs/adding-a-scraper.md`. The hard guarantees are tool-independent and live in CI (import
boundaries, contract tests, coverage gates, CODEOWNERS). **If the team adopts another tool:** add an
`AGENTS.md` that points to `CLAUDE.md` / `docs/adding-a-scraper.md`, and port the skills as the
tool's equivalent; CI needs no change. Credit control is partly instruction-based (run targeted
tests, full suite once, `/clear` between tasks); hard spend limits are an organisation setting
outside the repository.
