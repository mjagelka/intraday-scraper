# Fixtures

Real OTE `GetImPricePeriodE` responses, saved unmodified, except where noted.

- `ote_im_2026-11-29_2026-11-30.xml` — two normal days (2026-11-29 full, 2026-11-30 partial).
- `ote_im_2026-03-29_spring_forward.xml` — DST spring-forward day: 92 quarter-hours.
- `ote_im_2026-10-25_fall_back.xml` — DST fall-back day: 100 quarter-hours.
- `ote_im_missing_price.xml` — **hand-edited** copy of the first file: the `Price` element was
  removed from 2026-11-29 period 3 (the XSD allows it; OTE has not been observed to omit it).
- `ote_im_request_example.xml` — SOAP request envelope used to fetch the above.

## OKTE (`/api/v1/idm/results?productType=15`), saved unmodified

- `okte_idm15_2026-12-02.json` — one normal day: 96 quarter-hours (fetched 2026-12-03).
- `okte_idm15_2026-03-29_spring_forward.json` — DST spring-forward day: 92 periods.
- `okte_idm15_2026-10-25_fall_back.json` — DST fall-back day: 100 periods.

The tests wrap them with the server-time envelope the client builds. The "no trades" and
malformed-row cases are derived from these files inside the tests, not stored.
