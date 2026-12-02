---
name: change-data-model
description: Change the shared core - add trading fields to the data model, API, migrations, runner or worker. Use when a new field or table or API change is needed.
---

This is a core change: code-owner review is required (CODEOWNERS). Keep it a separate PR from any scraper.

Checklist:
1. State the change and why. Prefer **additive, nullable** columns so existing scrapers keep working.
2. Update together: `database/models.py`, an Alembic migration (`uv run alembic revision --autogenerate`,
   then review it by hand), `schemas/market_price.py`, `database/repository.py`, API routes/filters, tests.
3. The primary key is the natural key `(source, market, delivery_start, duration_minutes)`; do not
   change it without asking. Records stay immutable.
4. Verify: single Alembic head, `uv run alembic check` clean, existing scrapers still pass
   `tests/unit/test_scraper_contract.py`, integration tests (`TEST_DATABASE_URL`) pass, coverage >= 80%.
5. Update `docs/architecture.md` (and `docs/decisions.md` if it is a real decision).
6. Do not use `scraper-reviewer` (it is for scrapers). Tell the user which files need owner review.
