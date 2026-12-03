# Fixtures

Real upstream responses, saved unmodified unless marked **hand-edited**. Source details:
[docs/ote-source.md](../../docs/ote-source.md), [docs/okte-source.md](../../docs/okte-source.md).

## OTE (`GetImPricePeriodE`)

- `ote_im_2026-11-29_2026-11-30.xml`: two normal days (2026-11-29 full, 2026-11-30 partial), 151 items.
- `ote_im_2026-03-29_spring_forward.xml`: DST spring-forward day, 92 quarter-hours.
- `ote_im_2026-10-25_fall_back.xml`: DST fall-back day, 100 quarter-hours.
- `ote_im_missing_price.xml`: **hand-edited** copy of the first file with the `Price` element
  removed from 2026-11-29 period 3 (the XSD allows it; OTE has not been seen to omit it).
- `ote_im_request_example.xml`: the SOAP request envelope used to fetch the above.

## OKTE (`/api/v1/idm/results?productType=15`)

- `okte_idm15_2026-12-02.json`: one normal day, 96 periods (fetched 2026-12-03).
- `okte_idm15_2026-03-29_spring_forward.json`: DST spring-forward day, 92 periods.
- `okte_idm15_2026-10-25_fall_back.json`: DST fall-back day, 100 periods.

The tests wrap these with the server-time envelope the client builds. The "no trades" and
malformed-row cases are derived from these files inside the tests, not stored.
