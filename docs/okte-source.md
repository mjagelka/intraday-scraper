# OKTE source: verified details and assumptions

Verified against the live API on 2026-12-02 / 2026-12-03 and OKTE's published documentation.
Where something is an assumption it says so.

## API

- `GET https://isot.okte.sk/api/v1/idm/results` (docs:
  <https://okte.sk/en/api-documentation/short-term-market/idm-results/>). HTTP 200 JSON, no
  authentication or API key.
- Parameters:
  - `deliveryDayFrom`, `deliveryDayTo`: both ends were included in an ad-hoc request (the docs do
    not say).
  - `productType`: `60` or `15`, default `60`. We request `15`, like the OTE scraper.
- Response: JSON array, one object per delivery period. Fields used: `deliveryStart` and
  `deliveryEnd` (**UTC**, ISO 8601), `priceWeightedAverage` (EUR/MWh, documented "in € per MWh"),
  `successfulVolume` (MW, per OKTE's field descriptions; the x 0.25 conversion depends on it).
  Others (`period`, `priceAverage`, `minimalPrice`, `maximalPrice`, `lastPrice`, purchase/sale
  volumes, `simpleOrders*`) are ignored.
- Per the docs, prices are `null` and volumes `0.0` for periods without trades. Not observed in
  any saved response.
- UTC timestamps mean DST needs no special handling. Real responses have 92 periods on
  2026-03-29 and 100 on 2026-10-25.
- Headers observed: `Cache-Control: max-age=60`, `ETag`, `Last-Modified`, `Date`.

## Mapping to `MarketPrice`

| Field | Source | Notes |
|---|---|---|
| `price` | `priceWeightedAverage` | Volume-weighted average, the same notion as OTE's `Price`. |
| `traded_volume` | `successfulVolume` x period hours | MW to MWh (15 min: x 0.25). **See caveat.** |
| `currency` | constant `EUR` | Documented by OKTE. |
| `delivery_start`, `duration_minutes` | `deliveryStart`, `deliveryEnd - deliveryStart` | |
| `market` | `intraday_continuous` | Same name as OTE; `source` differs, so keys stay unique. |

Not stored (the model holds one price per period): the other price fields and the purchase/sale
split. Storing them needs a core change.

A period with `priceWeightedAverage == null` (no trades) is skipped without a warning; nothing is
invented. A row that is not a 15-minute period is skipped with a warning.

### Volume caveat (assumption)

`successfulVolume` is documented as "Volume of all paired orders" and equals
`purchaseSuccessfulVolume + saleSuccessfulVolume` in all 288 saved rows (e.g. 53.5 + 34.9 = 88.4).
A trade between two OKTE participants therefore probably appears on both sides and is counted
twice, while a cross-border trade is counted once. OKTE does not say which, so this may be up to
twice the true traded volume.

It is stored deliberately: the owner wants volumes kept for future market-volume and shortage
prediction, and the figure is OKTE's own, not derived. The use case is not defined yet; revisit
when a consumer needs a netted figure. We also have not verified whether OTE's `Volume` counts one
side or both, so treat the value as "OKTE's own volume of the period", not as comparable across
sources.

## Publication timing

The results are not forecasts: OKTE's FAQ (<https://okte.sk/en/short-term-market/faq/>) says
continuous-market results are published "after the close of the trading period". The FAQ does
**not** give the continuous market's gate-closure time or say whether values are final.

Measured on 2026-12-02 by sampling `productType=15` and `60` every 30-60 s for about 70 minutes
(with a ~40 minute gap when the machine was suspended):

- A period appears **about 30 minutes before its delivery start** (the 23:00Z period was absent at
  22:29:46Z and present at 22:30:16Z). The hourly product behaves the same. Assumption: trading
  closes about 30 minutes before delivery; consistent with, not confirmed by, OKTE's text.
- **No value changed** across 97 quarter-hour and 25 hourly periods, watched up to about 45
  minutes after their start. Not shown: whether a period is corrected later, e.g. the next day.

The raw sampling logs are not in the repo (ad-hoc scripts with a `User-Agent` identifying a research
script). Re-measure before relying on these numbers.

## Scheduling decisions

- **Only periods that have already started are stored.** The store is immutable
  (`ON CONFLICT DO NOTHING`) and finality of a freshly published period is inferred, not
  documented. `fetch` wraps the HTTP body with OKTE's own `Date` header and the pure `parse` drops
  periods starting after it. Cost: none for historical data. It also keeps the default
  `next_trigger` valid: the newest stored period is never in the future.
- `period_minutes = 15`, `publication_offset_seconds = 5`: the next period is already published
  when it starts, so the scraper is due at newest stored start + 15 min, plus 5 s of clock-skew
  margin.
- `Date` may come from an intermediary cache; a stale `Date` only makes the filter more
  conservative. A `Date` without a zone is read as UTC.
- `min_interval_seconds = 60`: the normal cadence is one run per 15 minutes, so the floor only
  matters for retries. The API sends `Cache-Control: max-age=60` and data changes every 15 minutes.
  No rate limit is documented for this endpoint (the "Rate limit" page covers the trading API's
  WebSocket). HTTP 429 raises `SourceRateLimited` and the worker honours `Retry-After`.
- Delivery days are Slovak local days. Slovakia shares the Czech time zone, so the core's
  Prague-date `FetchWindow` is correct; a source in another zone would need a core change.

## Terms of use (unresolved)

OKTE sells data under licence types (A: internal use only; B and C allow redistribution), per its
FAQ. We did not find the terms covering this public endpoint. Fine for this assignment; check the
licence before a production deployment.

## Fixtures

Three real responses (normal day, spring-forward, fall-back); see
[tests/fixtures/FIXTURES.md](../tests/fixtures/FIXTURES.md).
