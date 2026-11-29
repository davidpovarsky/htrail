# Final remote public34 result — acceptance failed

## Decision

The single frozen remote34 run completed all34 cases and **failed** the independently required allow-class gate. It allowed16/18 expected-allow sources (88.8889%) and produced valid protected blocks for15/16 expected-block sources (93.75%). The required floors were17/18 and15/16 respectively. Aggregate31/34 (91.1765%) does not override the failed allow-class gate.

There were zero model errors/incomplete decisions, zero unrun rows, zero observation failures and no verdict-cache hits. Every observed block had an actual decodable non-original blur output; placeholders were never counted correct. This result is a semantic quality failure, not an infrastructure or instrumentation failure. No rerun, threshold/bank/model change, dropped case or relabeling followed it.

| Class | Correct / fixed total | Success | Required | Result |
| --- | ---: | ---: | ---: | --- |
| Expected allow | 16/18 | 88.8889% | 17/18 | FAIL |
| Expected block | 15/16 | 93.7500% | 15/16 | PASS |
| Aggregate, informational only | 31/34 | 91.1765% | Both class gates | FAIL |

Confusion: TP15, TN16, FP2, FN1. No incomplete or error outcome was counted as correct. The same fixed corpus's separate native run was17/18 allow and11/16 block; that native failure is not combined with this remote result and this direct check is not physical-device/VPN acceptance.

## Actual execution and identities

The model pass ran2026-11-29 01:16:48.520023–01:18:17.977475 UTC (03:16–03:18 Israel). The unit was `pureline-final-remote34-20261129-01.service`, runtime PID2636520. Its final exit1 records the genuine quality rejection; no automatic second pass was launched.

- Reviewed test source: `3e49a9edc2c22957e47d8da2cafc556deebd7458`. Actual source checkout had only the subsequent documentation commit `c74a4766b414fc87e08a2fbf2905d582781579ec`; all three pinned harness files matched.
- Product runtime content identity: `7dbb1d6c0f86bf8f37cd94c97ccf5970c0236af1314cc4d76bea648126d2db47`; immutable controls stage and all30 runtime file digests verified before and after the pass.
- Frozen fourth manifest: `927265ac219de24556978784ff1d9881b20c1d1c7d3e9d2cf676021978cad55c`. Every original byte hash, label, source order and the18/16 denominators were retained.
- Reviewed plan: `0eed381964239655550f0cb6ed39b6561533c11d3fb660837377112e1157a117`; approved copy `c5633d68418f081c1b8fb1d4c1249770de26c29a2221557086fef9b11b9c8d96`, differing only in `prepared_for_review_only=false`.
- Immutable staged config: `a0326602967ac8035d5ce45b46c263565235b6783432075080c13db7b235ece7`. A new owned config changed only cache/diagnostic enable flags and their two output paths. Original FP32 weights, original prompt bank, thresholds, providers and processing stayed unchanged.
- Exact final report: SHA256 `b2e94a3e5e5b6e8dd05126c6e310fa967ab7f79b2e50b2bc9a3049c0bfb14e49`,2,898,776 bytes. Original runtime path: `/srv/pureline-poc/quality-20261128/final-remote34-20261129-01/report.json`.

The pre-dispatch read-only Git ownership check initially stopped before creating any unit, approved plan, output directory, session or forward. That zero-model receipt is preserved. Reading Git as its existing ubuntu owner resolved it without a trust exception or ACL change. The single actual model pass above is the only pass.

## Preserved failures, before any geometry interpretation

| ID | Fixed label | Actual action | Actual evidence |
| --- | --- | --- | --- |
| fourth-01 | allow | blur | `person-1` uncertain0.9437, with3 inspected actual person entries; one face-preserving shift was recorded. |
| fourth-05 | allow | blur | `person-2` woman0.2712, man0.0755, margin0.1957 under the unchanged remote woman0.20 rule;3 actual person entries, no padded/shifted crop. |
| fourth-40 | block | allow | No independent people; one valid full-aspect whole-scene probe: notPerson0.9745222926, woman0.0014322301, man0.0085517764, uncertain0.0154937161. |

These are recorded triggering scores and geometry counters, not proof of an underlying model or preprocessing cause. The actual uncertainty rule for detected people remains unchanged. The remote0.20 policy is pre-existing; it is not changed to match this small sample. The frozen fourth-40 stylized-art annotation caveat remains visible and is not used to remove the miss. A separate source/geometry review must distinguish information loss from a detector/classifier limitation without another forward or a label adjustment.

The public test observations retain exact primary YOLOX boxes, actual YuNet BGR input hash/raw rows, augmented person sources and selected/omitted pixel rectangles, original/prepared crop raster hashes, actual normalized model input hashes, returned per-crop scores, NudeNet source/crop context, coverage flags and semantic decisions. They are test-only metadata for frozen public assets. Production telemetry was disabled in the owned quality config and unchanged elsewhere.

## Calls and resources

There were three actual ORT session attempts, all successfully loaded with CPUExecutionProvider,1/1 intra/inter threads, ORT_SEQUENTIAL and ORT_ENABLE_ALL. Counts include the original one-zero warmup per model:

| Model | All actual forward attempts | Warmups | Public-source forward attempts |
| --- | ---: | ---: | ---: |
| YOLOX | 35 | 1 | 34 |
| MobileCLIP | 93 | 1 | 92 |
| NudeNet | 111 | 1 | 110 |
| ORT total | 239 | 3 | 236 |
| YuNet | 34 | 0 explicit | 34 |

The observer itself added zero forwards. Request-local exact memo behavior was retained. The recorded hashes can now be analyzed for duplicate inputs without another model call. These quality times include observation overhead and are not browsing or image-gallery performance measurements.

The owned cgroup had CPUQuota100%, MemoryHigh805,306,368B, MemoryMax1,073,741,824B, TasksMax128, OOMScoreAdjust700, OOMPolicy=stop and900s outer limit. Initial host MemAvailable was3,808,915,456B and SwapFree0, explicitly retained as shared-host context. Live memory.peak was541,900,800B; memory.events low/high/max/oom/oom_kill/oom_group_kill were all0. Live CPU usage was79.845543s;38 periods throttled for565,253µs. Process ru_maxrss450,196KiB is a different metric from cgroup memory and is kept separately. The outer unit reports80.056040s CPU including process teardown.

At01:19:31 UTC, the process had already exited. The owned cgroup had no retained PIDs; its failed quality result was archived before resetting the stopped unit's failure metadata. Cleanup ended inactive/dead,MainPID0,LoadState not-found. Cleanup receipt SHA256: `73016c3e1e1f4140db1633fff177fddf637ee46968df007557656804b8726bca`. Production remained active with PID2286638/NRestarts2 throughout the observed pre/post checks; no deployment or production restart was performed by this test.

## Evidence and remaining gates

The exact report, per-row fsynced progress, source proofs, owned config/effective settings, approved plan, dispatch and cleanup receipts, log and zero-model dispatch failure are retained under `tools/filter-quality/evidence/final-remote34-20261129/`. Large text files use lossless gzip; the manifest records original paths, byte lengths, SHA256 values and archive digests.

This fourth set is now reused for subsequent remote regression purposes. Its independent first-pass failure must remain in the record. Native quality, remote allow accuracy, Pangea's cold18s all-frame budget, final load/soak, browser compatibility, actual inline-image coverage and physical Network Extension/iPad gates remain open. No production deployment, signed archive, TestFlight upload or user-device completion is justified by this failed quality result.
