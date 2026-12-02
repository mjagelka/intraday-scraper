## What
<!-- New scraper `<source>:<market>`, or a core change? Link the investigation/source docs. -->

## Checklist (new scraper)
- [ ] Changes confined to `sources/<source>/`, one line in `registry.py`, tests, fixtures, `docs/<source>-source.md`
- [ ] Real response saved as `tests/fixtures/<source>_*`; the parser tests use it (no network)
- [ ] `parse` is pure and deterministic; unusable items are skipped and logged, never invented
- [ ] `min_interval_seconds` set and justified in `docs/<source>-source.md` (source terms / observed behaviour)
- [ ] Timezones and DST handled; timestamps stored in UTC
- [ ] Assumptions (units, currency, undocumented fields) written down
- [ ] Coverage of the new code >= 80%

## Checklist (core change: model, API, migration, worker)
- [ ] Additive, nullable change with an Alembic migration; existing scrapers still pass the contract tests
- [ ] Model, schema, repository, API and tests updated together; docs updated
- [ ] Code owner review requested
