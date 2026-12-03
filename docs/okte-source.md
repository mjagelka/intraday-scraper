# OKTE source: verified details and assumptions

Verified against the live API on 2026-12-02 / 2026-12-03 and against OKTE's published
documentation. Where something is an assumption it says so.

## API

- `GET https://isot.okte.sk/api/v1/idm/results`, documented at
  <https://okte.sk/en/api-documentation/short-term-market/idm-results/>. Answered HTTP 200 JSON
  without any authentication or API key.
- Parameters: `deliveryDayFrom`, `deliveryDayTo` (dates; both ends were included in an ad-hoc
  request for 2026-12-01..02, which returned both days; the docs do not say), `productType` (`60` or `15`, default `60`). We request `productType=15`, the same
  granularity as the OTE scraper. The 60-minute product exists too (not scraped).
- Response: JSON array, one object per delivery period: `deliveryDay`, `period` (1-based within
  the local day), `deliveryStart` / `deliveryEnd` (**UTC**, ISO 8601), prices in **EUR/MWh**
  (documented: "in € per MWh"), volumes in **MW** (stated in OKTE's field descriptions, e.g. "Purchased volume of energy in MW"; the x 0.25 conversion depends on it), and `priceAverage`, `priceWeightedAverage`,
  `minimalPrice`, `maximalPrice`, `lastPrice`, `purchaseTotalVolume`, `saleTotalVolume`,
  `purchaseSuccessfulVolume`, `saleSuccessfulVolume`, `successfulVolume`,
  `successfulVolumeDifference`, `simpleOrders*`. Per the docs, prices are `null` and volumes `0.0`
  for periods without trades; this was not observed in any real response we saved.
- Timestamps are UTC, so DST needs no special handling. Real responses confirm the day lengths:
  92 periods on 2026-03-29 and 100 on 2026-10-25 (fixtures below).
- Response headers observed: `Cache-Control: max-age=60`, `ETag`, `Last-Modified`, `Date`.

## Mapping to `MarketPrice`

| Field | Source | Notes |
|---|---|---|
| `price` | `priceWeightedAverage` | Volume-weighted average of traded prices, the same notion as OTE's `Price`. |
| `traded_volume` | `successfulVolume` x period hours | MW to MWh: 15 min means x 0.25. **Caveat below.** |
| `currency` | constant `EUR` | Documented by OKTE, not assumed. |
| `delivery_start`, `duration_minutes` | `deliveryStart`, `deliveryEnd - deliveryStart` | |
| `market` | `intraday_continuous` | Same market name as OTE; `source` differs, so keys stay unique. |

Not stored (the model holds one price per period): `priceAverage`, `minimalPrice`,
`maximalPrice`, `lastPrice`, and the purchase/sale split. Adding them needs a core change.

**Volume caveat (assumption).** `successfulVolume` is documented as "Volume of all paired orders"
and equals `purchaseSuccessfulVolume + saleSuccessfulVolume` in every row we looked at
(for example 53.5 + 34.9 = 88.4). A trade between two OKTE participants therefore probably
appears on both sides and is counted twice, while a cross-border trade is counted once. OKTE does
not say which, so this is not a netted traded volume and may be up to twice the true figure. In all 288 saved rows `successfulVolume` equals the sum of the
two sides, which fits over-counting more than it fits a netted figure. The value is stored
**deliberately**: the owner wants the volumes kept for possible future market-volume and shortage
prediction, and the figure is OKTE's own, not a derived or filled value. The exact use case is not
defined yet, so the semantics above are a known caveat rather than a defect; revisit them when a
consumer needs a netted or comparable figure.
We also have not verified whether OTE's `Volume` counts one side or both, so the two sources'
`traded_volume` may not be strictly comparable. Treat the figure as "OKTE's own volume of the
period", not as a cross-source-comparable quantity, until this is confirmed.

A period with `priceWeightedAverage == null` (no trades) is skipped without a warning:
there is no price to store and nothing is invented.

## What "published in advance" means

The results are not forecasts. OKTE's FAQ (<https://okte.sk/en/short-term-market/faq/>) says
results of the continuous market are published "after the close of the trading period",
separately for each 15- and 60-minute period. The FAQ does **not** state the gate-closure time
of the continuous market (it lists times only for the intraday auctions) and does not say
whether published values are final.

## Publication timing (measured)

Sampled `productType=15` and `60` once a minute, then every 30 s, on 2026-12-02 (about 70
minutes of samples in total, with a gap of about 40 minutes when the sampling machine was
suspended):

- A period appears **about 30 minutes before its delivery start**: the 23:00Z period was absent
  at 22:29:46Z and present at 22:30:16Z; the 22:45Z period appeared at 22:15Z. The hourly
  product behaves the same (the 23:00Z hour appeared at 22:30Z). Assumption: trading closes
  about 30 minutes before delivery, which is consistent with, but not confirmed by, OKTE's text.
- **No value ever changed** across 97 quarter-hour and 25 hourly periods, including periods
  watched from their appearance until after their delivery started (about 45 minutes).
  Not shown: whether a period is ever corrected later (for example the next day).
The raw sampling logs are not in the repo (ad-hoc scripts, one request per product per
30-60 s, `User-Agent` identifying a research script); treat these numbers as reported by the
author and re-measure before relying on them, for example with a short sampling run.

## Scheduling decisions

- **Only periods that have already started are stored.** `fetch` wraps the HTTP body with
  OKTE's own `Date` header, and the pure `parse` drops periods that start after it. Reason:
  the store is immutable (`ON CONFLICT DO NOTHING`), and finality of a freshly published
  period is inferred, not documented. The cost is nothing for historical data. It also keeps the
  default `next_trigger` valid: the newest stored period is never in the future.
- `period_minutes = 15`, `publication_offset_seconds = 5`: the next period is already published
  when it starts, so the scraper is due at the newest stored start + 15 min, plus 5 s of
  clock-skew margin between OKTE's clock and ours.
- `Date` can come from an intermediary cache; a stale `Date` only makes the started-period filter
  more conservative, so it is safe. A `Date` without a zone is read as UTC.
- Rows that are not 15-minute periods are skipped with a warning (the product is fixed).
- `min_interval_seconds = 60`: the worker's normal cadence is one run per 15 minutes, so the floor
  only matters for retries. The API answers with `Cache-Control: max-age=60`, and the data
  changes once per 15 minutes. No rate limit is documented for this endpoint (the "Rate limit"
  page covers the trading API's WebSocket); HTTP 429 raises `SourceRateLimited` and the worker
  honours `Retry-After`.
- Delivery days are Slovak local days; Slovakia is in the same time zone as the Czech Republic,
  so the core's Prague-date `FetchWindow` is correct. A source in another time zone could not use
  it without a core change.

## Terms of use (unresolved)

OKTE sells data under licence types (A: internal use only; B and C allow redistribution),
per its FAQ. I did not find the terms that cover this public endpoint. Fine for this
assignment; a production deployment should have the licence checked first.

## Fixtures (`tests/fixtures/`)

Real responses, saved unmodified (see `tests/fixtures/FIXTURES.md`): a normal day (96 periods),
the spring-forward day (92) and the fall-back day (100), all `productType=15`.
