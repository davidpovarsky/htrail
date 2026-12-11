# Actual WireGuard cancellation, shutdown and load results

## Release conclusion

The single approved cancellation/reuse/shutdown control passed. The subsequently approved 10/25/50/100/200 load matrix **failed** its unchanged latency and completion gates and stopped during the 100-image phase when the shared-host memory guard fired. Count 200 and the 30-minute soak did not run. No automatic retry, model/policy change, production deployment or deadline adjustment followed these measurements.

Both runs used source `03050115a4730e51eed20892411cc8b66b26ea6e`, runtime identity `7dbb1d6c0f86bf8f37cd94c97ccf5970c0236af1314cc4d76bea648126d2db47`, and approved-plan SHA256 `27efa00a2b91edff75fa0f0a327369fd1fabf22e5c04661f083b7787cdfcb565`. All 30 staged runtime files matched. Actual FP32 models, original prompt bank, filtering policy, 18-second inspection clock, 54-second admission clock, two workers, eight queued places, 4 MiB input cap and CPU quota 150% remained unchanged.

The transport was the real native encrypted loopback UDP WireGuard path with verified TLS and HTTP/2. This is isolated integration evidence, not a physical iPad, WAN or public-site browsing result. The fixture oracle was independently bound to the actual qualified V5 output bytes; load correctness does not introduce another filtering-quality denominator.

## Cancellation and active shutdown: PASS

The control ran from 00:46:55.955 to 00:47:11.425 UTC on 29 November 2026. Both actual workers announced protocol 2 and cancellation-ACK support after warm-up. Two separately active jobs returned accepted terminal ACKs for their exact generation/request-ID pairs in **29.121 ms and 29.620 ms**. The next image returned its exact qualified blur output in 931.535 ms using the same worker generation/PID. No hard fallback, recovery attempt or worker restart occurred.

For identical content requested by two clients, cancelling one subscriber preserved the other's result. Exactly one actual inspection completed. The final verified health response remained ready. This proves aggregate ownership for the tested shared job, not a universal absence of races.

The supervisor then independently observed 10 admitted inspections, 2 active exchanges and 185,543 retained input bytes before stopping the owned unit. All 10 affected responses were recognized safe opaque placeholders with zero unverified/original bytes. They are expected shutdown safety responses, not successful completed gallery analyses.

At shutdown, pool and admission were closed, and active work, retained bytes, admissions, input reservations, waiters, pending jobs, drain leases, exchanges, in-flight jobs and inspection tasks were explicitly zero. The native lifecycle joined all four requested waits in 5 ms, closed two listeners and left no pending task or close/wait error. ExecStopPost bound parent PID 2555623, exact unit and runtime identity to `success`, `exited`, status `0`; all owned units became inactive with MainPID 0.

The image unit's memory peak was 1,069,146,112 bytes; all captured memory-event counters were zero. Minimum available host memory was 2,663,903,232 bytes. The host already had approximately 4.295 GB of swap in use and nonzero memory PSI, so this was not a pressure-free baseline. ACK receipt establishes interruption/termination of the owned exchange; it does not measure progress inside a particular native ORT kernel.

## Load matrix: FAIL, stopped by resource guard

The matrix ran from 00:51:28.026 to 00:56:24.911 UTC. The first repeat after an incomplete cold burst is explicitly not called warm: it still computes missing results. Only the second, fully primed repeat below has all actual parent-cache hits and zero new inspections.

| Distinct images | Frozen cold target | Actual cold elapsed | Qualified outputs | Safe placeholders | Fully primed repeat | Result |
| --- | --- | --- | --- | --- | --- | --- |
| 10 | 5.5 s | 7.421 s | 10/10 | 0 | 59.90 ms, 10/10 parent hits | Latency fail |
| 25 | 12 s | 39.059 s | 22/25 | 3 | 76.62 ms, 25/25 parent hits | Completion and latency fail |
| 50 | 25 s | 63.452 s | 45/50 | 5 | 193.24 ms, 50/50 parent hits | Completion and latency fail |
| 100 | 50 s | 64.404 s | 55/100 | 45 | Not completed | Cold completion/latency fail; later repeat aborted by host guard |
| 200 | 100 s | Not run | Not measured | Not measured | Not measured | Blocked after resource abort |

Every completed cold burst had zero transport errors, incorrect non-placeholder output bytes and uninspected originals. Those safety observations do not turn missing gallery output into a pass. The 25-image first repeat took 4.591 s and completed the three missing outputs; the 50-image first repeat took 9.749 s and completed five. Duplicate bursts at 10, 25 and 50 each required exactly one actual inspection; later duplicate requests used the verified parent cache.

The completed 10/25/50 phases all passed their actual shutdown checks. Their 36 archived HTML/CSS/JavaScript samples had P95 178.94 ms and maximum 183.36 ms. The frozen aggregate gate requires 60 samples across all five phases, so it remains incomplete. The 100-image cold client checkpoint is preserved even though the supervisor's final failure record did not embed it; later incomplete traffic is not represented as a finished four-burst result.

## Failure causes and timing boundaries

Cold reason counts are exact:

| Phase | Inspection timeout | Inspection queue full | Header admission timeout |
| --- | --- | --- | --- |
| 25 | 3 | 0 | 0 |
| 50 | 3 | 1 | 1 |
| 100 | 0 | 0 | 45 |

The 25-image inspection failures each consumed approximately 18 seconds after earlier header waits of 11.283, 17.067 and 20.936 seconds. In source, the current acquisition/inspection clock begins when the header permit is reserved, before origin headers, body acquisition and waiting for a worker. This is a known scheduling boundary; changing it was not part of this frozen run.

The 50-image `inspection-queue-full` response occurred after 42.948 seconds of header wait and only 0.073 ms in inspection. Source review identifies a concrete capacity gap: a timed-out/disconnected flow releases its fair header permit while the pool's cancellation drain still owns the corresponding charge until terminal ACK. A newly admitted body can therefore encounter a full pool. A narrow follow-up will retain the existing header permit through actual owned-charge release. It will not increase capacity, input limits or deadlines.

`x-pureline-queue-ms` combines header admission and the pool wait recorded for completed inspections; `x-pureline-inspection-ms` already includes pool waiting. These values must not be added. Failed requests do not currently provide a dispatched-worker duration, so their whole 18-second clock cannot be labelled inference time. The archived analysis retains nulls and this limitation.

Completed module telemetry, including repeats and the duplicate control, gave average MobileCLIP stage wall times of 1.114 s for phase 10, 2.221 s for phase 25 and 2.097 s for phase 50. These are measured stage wall times, not isolated CPU execution time or per-forward latency. Some images have multiple classified crops. No policy threshold or coverage was reduced to improve them.

## Shared-host contention and guarded stop

Per-phase cgroup CPU ledgers were collected from startup. The cumulative throttled counters were 0.260 s over 591 periods for phase 25, 0.808 s over 943 periods for phase 50, and 2.312 s over 1,088 periods for phase 100. CPU usage was respectively 36.49, 60.29 and 80.09 CPU-seconds across much longer phase walls. The quota is an upper bound, not a reservation of CPU service.

A separate read-only aggregate CPU/PSI sampler began at 00:54:48.928 UTC during phase 100. Its 48 two-second samples ended at 00:56:23.107. Host CPU `some` avg10 had median **78.47%**, P95 **83.57%**, maximum **84.81%**. This directly demonstrates heavy host scheduling contention in that measured interval. Earlier phases have no recorded host CPU PSI; their slowdown cannot retrospectively be assigned the same values or a specific other process.

At the guard event, available host memory fell to **1,605,840,896 bytes**, below the predeclared **1,610,612,736-byte** floor. The lab's memory peak was 1,036,812,288 bytes, with zero cgroup max/OOM events. The guard stopped only the owned client/lab. This is a shared-host availability failure, not an observed lab cgroup OOM. The guard and all timing gates were retained.

Cleanup after that failure was independently observed: PID 2576643 had exact-unit ExecStopPost `success/exited/0`; pool/admission ownership was all zero; the native server's one requested wait completed in 4 ms; supervisor, lab and CPU sampler were inactive/MainPID 0. The preserved final observer also records two hard-fallback/recovery-attempt counters during cancellation/cleanup. They are not omitted or treated as the earlier clean cancellation control.

## Archived evidence and limits

`tools/wireguard-lab/evidence/final-full-runtime-20261129/` contains 97 byte-exact raw receipts, 1,833,105 bytes, plus derived analysis. `archive-manifest.json` records original paths, sizes and SHA256 values; its SHA256 is `2d97216e1b17eb8af32f8ae3638dabe518afecf9fe6cdac2e2fc7ff8a1d96d46`. No model/fixture bytes, key material, private stderr or production configuration was copied.

Main summary hashes:

- Controls: `3c4eef5f455cee20fbe8b3ba61a6e930b7e632680da9f67870579d0ced13b0be`.
- Matrix: `efb470f400b5417afcc423d530e7963e532f635e463c142ce8de2bf5bc473726`.

The archive includes all partial client rows, worker event/module summaries, resource ledgers, actual lifecycle/exit proofs, staged runtime manifests/contracts and dispatch records. `derived-analysis.json` declares median and nearest-rank P95 methods. The previous failed attempts and 47 passing pure controls remain in their preceding commits. The 30-minute stability, large-gallery speed, shared-host capacity and physical iPad gates remain open.
