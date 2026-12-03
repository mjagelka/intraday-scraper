# Energy platform - instructions for Claude Code

Scraping + processing of public intraday energy data. Production code is deterministic Python:
**no LLM calls in fetch/parse/persist.** Map: `docs/architecture.md`. Source facts: `docs/*-source.md`.

## Two kinds of task - pick one before editing
1. **Add a scraper** -> use `/add-scraper` (recipe: `docs/adding-a-scraper.md`). Touch ONLY
   `src/energy_platform/ingestion/sources/<source>/`, one line in `ingestion/registry.py`,
   `tests/**`, `docs/<source>-source.md`. Nothing else, no Kubernetes/worker/CI changes
   (the worker runs everything in the registry automatically).
2. **Change the core** (data model, API, migrations, runner, worker) -> use `/change-data-model`.
   Needs code-owner review. If a scraper task needs a core change, stop and say so: that is a
   separate PR.

## Hard rules (CI enforces most of them)
- Scrapers never import `database`, `api`, `worker`, `runner`, `registry`, `locking`, or other
  scrapers (`uv run lint-imports`).
- `parse` is pure: bytes in, `MarketPrice` list out. No I/O, no clock, no randomness. Skip and log
  unusable items; never invent or fill records. Optional fields the source really provides (for
  example volume) may be stored as-is when their meaning and caveats are written in the source doc.
- Never invent source behaviour. Save a real response as `tests/fixtures/<source>_*` and write
  what you verified (and what you assumed) in `docs/<source>-source.md`.
- Every scraper sets `min_interval_seconds` (>= 30) and justifies it in its source doc. Raise
  `SourceRateLimited` on HTTP 429. Do not poll faster than the source's data changes.
- Timestamps UTC; source-local time handled explicitly (see `timeutil.py`, test DST days).
- Records are immutable and idempotent (natural-key PK, `ON CONFLICT DO NOTHING`).
- Scraper settings are class constants with defaults, not new env vars.
- No secrets in the repo. Do not weaken tests, lint, mypy or coverage gates to get green.
- Do not edit `.github/`, `deploy/`, `migrations/`, `pyproject.toml`, `uv.lock` for a scraper task.

## Commands
- `uv run ruff check . && uv run ruff format .` / `uv run mypy src tests migrations` / `uv run lint-imports`
- Tests: `uv run pytest tests/unit/<file>` while iterating; integration tests need
  `TEST_DATABASE_URL` (see `compose.test.yaml`).
- Coverage gate: 80% total and on changed lines.

## Working economically (credits)
- Iterate with ruff on the changed file and the one relevant test file. Run the **full** suite
  (and mypy) once, when the work is done.
- Don't re-read files you just edited; don't spawn subagents for simple lookups; read only the
  parts of files you need.
- Suggest the user type `/clear` when a task is done and the next one is unrelated, or when the
  session has become long. Suggest `/usage` if the user asks about spend.

## Definition of done
Ruff, mypy, lint-imports, full pytest pass; coverage >= 80% on new code; docs updated; PR
checklist (`.github/pull_request_template.md`) filled; ask `scraper-reviewer` to review the diff.
