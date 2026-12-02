# Fixtures

Real OTE `GetImPricePeriodE` responses, saved unmodified, except where noted.

- `ote_im_2026-11-29_2026-11-30.xml` — two normal days (2026-11-29 full, 2026-11-30 partial).
- `ote_im_2026-03-29_spring_forward.xml` — DST spring-forward day: 92 quarter-hours.
- `ote_im_2026-10-25_fall_back.xml` — DST fall-back day: 100 quarter-hours.
- `ote_im_missing_price.xml` — **hand-edited** copy of the first file: the `Price` element was
  removed from 2026-11-29 period 3 (the XSD allows it; OTE has not been observed to omit it).
- `ote_im_request_example.xml` — SOAP request envelope used to fetch the above.
