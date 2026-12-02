---
name: add-scraper
description: Add a new data source scraper to the energy platform (investigate source, fixture, parser, tests, registry). Use when asked to add or implement a scraper for a new source or market.
---

Follow `docs/adding-a-scraper.md` exactly; it is the single source of truth. Also obey CLAUDE.md.

Order of work:
1. Ask the user for the source/market name if not given. Investigate the source and save a REAL
   response as a fixture; write verified facts and assumptions to `docs/<source>-source.md`
   (include the rate-limit justification). Do not guess endpoints or fields.
   Also measure the publication timing: when a period's value first appears relative to its
   start (it may appear before the period starts, right at the start, or minutes later) and how
   much that varies. Set `period_minutes` and `publication_offset_seconds` (negative if published
   early) from the measurements and record them in the source doc; do not copy OTE's values.
2. Implement only inside `ingestion/sources/<source>/`, plus one line in `ingestion/registry.py`.
3. Write tests while implementing; run only the relevant test file and ruff on changed files.
4. Run the full checks once at the end (ruff, mypy, lint-imports, pytest with coverage).
5. If a core change seems necessary (new field, schema, API), STOP and tell the user; do not edit core.
6. Finally invoke the `scraper-reviewer` agent on the diff and fix real findings.
