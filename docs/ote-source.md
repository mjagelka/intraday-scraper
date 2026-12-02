# OTE source: verified details and assumptions

Verified against the live service on 2026-11-30 (and fixtures dated 2026-03-29, 2026-10-25,
2026-11-29/30). Nothing here is taken from memory of the service; where something is an
assumption it says so.

## SOAP service

- Endpoint `https://www.ote-cr.cz/pw-data/services/PublicDataService` (WSDL: same URL + `?wsdl`).
  The older `/services/PublicDataService/wsdl` URL returns 404.
- Namespace `http://www.ote-cr.cz/schema/service/public`; SOAPAction
  `http://www.ote-cr.cz/schema/service/public/GetImPricePeriodE`. No authentication; no
  documented rate limits.
- Request: `StartDate`, `EndDate` (dates in the Prague market-local calendar), optional
  `StartPeriod`, `EndPeriod`. We send whole dates only.
- Response: `Result/Item*`, each `Item{Date, PeriodResolution, PeriodIndex, Emerg?, Price?, Volume?}`.
- Only `PT15M` was observed; durations are parsed generically (`PT60M`, `PT1H` also work).
- `Price` is the volume-weighted average price. **Assumed EUR/MWh**: the response has no currency
  field; the OTE page chart for the same data is labelled "Weighted average of the prices (EUR/MWh)"
  and its values equal the SOAP prices. `Volume` is traded volume in MWh (3 decimals).
- `Emerg` is undocumented and ignored.
- `Price` and `Volume` are optional in the XSD. An item without `Price` is never stored; it is
  logged as a warning and skipped. This has not been observed: in every fixture, every item has a price.
- `PeriodIndex` is 1-based within the local day. Real responses for the DST days confirm the
  count: 92 items on 2026-03-29 and 100 on 2026-10-25. Indices are validated against the day's length.

## Fixtures (`tests/fixtures/`)

Real responses, saved unmodified: two normal days (151 items), the spring-forward day (92), the
fall-back day (100), and the request envelope. `ote_im_missing_price.xml` is the only edited
file: `Price` removed from one item of the first fixture (see `tests/fixtures/FIXTURES.md`).

## Publication timing

From the OTE RSS feed (340 events, 2026-11-27..30): data is published about every 15 minutes,
aligned to delivery quarter-hours. Offset from the boundary: median +16 s, p10 −11 s, p90 +53 s,
max +198 s.

Observed while running this implementation on 2026-11-30 (UTC), polling every 60 s:

| Delivery period (UTC) | Observation |
|---|---|
| 17:45 | already present at the first fetch, 17:51 |
| 18:00 | absent at 18:01, 18:02 and 18:03; present at 18:04 (published roughly 3–4 min after its start) |
| 18:15 | present at 18:16:00 |

So the 18:00 period was later than the median but in line with the RSS maximum. This is why the
trigger is `latest + 15 min + 60 s` followed by a 60 s retry, not a single precisely timed call.
Publication lag varies; a late period just costs a few extra retries.

## Alternatives not used

- **JSON chart feed** (`/pw-data/chart-data/27?report_date=…&time_resolution=PT15M&language=en`),
  used by the OTE web page. Prices match SOAP, but volume is rounded to 0.1 MWh (115.5 vs
  115.450), it is one date per request, series are identified by their display titles (which change
  with `language`) and it is an undocumented website internal. SOAP is the documented contract.
- **RSS** (`https://www.ote-cr.cz/smart-folder-information/RSS`, RSS 1.0/RDF, about 650 items,
  ~3.5 days): titles only (e.g. "Intra-Day Market electricity data was published") and
  `dc:date` (apparently Prague local, no timezone); mixed event types; no payload and no SLA. See
  [extensions.md](extensions.md).

## Rate-limit floor
No rate limit is documented. Data changes once per quarter-hour, so `min_interval_seconds = 60`
(also the default retry interval) is more than frequent enough and polite. HTTP 429 raises
`SourceRateLimited`; the worker honours `Retry-After` (capped at 1 h).
