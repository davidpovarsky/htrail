# Pureline cache and admission timing follow-up — 28 November 2026

## Change

This follow-up is based on queue commit `3a0b47efcf8524634305d81f65f797343babf7ab`.
The integration owner observed a 200-image sequential warm workload cycling
through the 128-entry parent verdict LRU. The entry limit now defaults to **512**.
The **16 MiB encoded-result byte limit**, **300-second lifetime**, content-and-MIME
identity, evidence-completion requirement, worker count, payload admission limits
and lack of input-image retention are unchanged. This is a bounded cache working
set adjustment; it does not expand the image payload queue.

Admission failure and cancellation now record elapsed monotonic time at the
exception boundary. `x-pureline-queue-ms` therefore includes a real timed-out or
cancelled wait instead of defaulting to zero. Placeholder creation time is not
counted as admission wait. Successful admission keeps the scheduler's existing
measurement.

## Exact focused evidence

Run on Oracle using the existing runtime account and
`/srv/pureline-poc/.venv/bin/python`. Test output was isolated in
`/mnt/development/projects/pureline-cache-tests-20261128`; no production service,
profile, key, model threshold, or quality sample was changed.

All **39 focused cases passed** at **2026-11-28 19:17 UTC**:

| Receipt under `tools/filter-quality/evidence` | Cases |
| --- | ---: |
| `cache-gallery-v8.json` | 5 |
| `queue-admission-v8-regression.json` | 11 |
| `process-bounds-v8-regression.json` | 12 |
| `runtime-http-bounds-v8-regression.json` | 11 |

The new receipt proves:

- 200 distinct inputs require 200 deterministic worker computations on first
  pass and produce **200 parent-cache hits / zero extra computations** on the
  second pass. Encoded cache use was 70,545 bytes.
- Crossing 512 distinct results evicts the oldest entry. Requesting that evicted
  input recomputes it; the entry count remains 512.
- Sixteen distinct fixture verdicts with 1 MiB replacement payloads trigger the
  byte limit before the entry limit: 11 retained entries, 15,383,113 encoded
  bytes, five evictions. Every insertion and the peak remain below 16,777,216
  bytes, and accounting equals the sum of retained serialized-result sizes.
- A 40 ms admission deadline produces a valid safe placeholder with **40.258 ms**
  queue time. The whole hook took 55.642 ms including replacement creation.
- Cancellation after a 30 ms queue hold completes the hook safely and records
  **30.256 ms** queue time. No waiter/reservation remains and original fixture
  bytes are not exposed.

Each receipt identifies exact source hashes. The earlier v7 receipts remain
unchanged and describe the earlier 128-entry implementation. The byte-pressure
worker payload is deliberately synthetic; no model inference or browsing
throughput is claimed by these fixture timings. The integration owner owns the
corrected real-model/browser workload and physical-device acceptance.
