# Pureline two-worker CPU capacity qualification — 2 December 2026

## Outcome

The final-source Google lab candidate **failed the complete 18-second Pangea delivery requirement with two workers sharing 1.5 CPU**. In the prospectively reviewed attempt 02, **28 of 38 frames** completed before the client deadline. Every completed CLIP output matched the retained original FP32 output byte for byte, but the original GIF was not delivered. The overlapping known-positive GIF produced the expected policy BLUR and complete HTTP delivery in **2.646666 seconds**.

Performance qualification remains blocked. The public Wikipedia/WireGuard follow-up is stopped, and the candidate has not been activated in production. This result describes the measured x86_64 lab envelope; the actual production host is aarch64 Neoverse-N1. Original model files, bank, thresholds and input bytes remained unchanged. The integrated bank selector was explicitly pinned to `original` through the parent and worker startup check.

## Distinct stages

| Stage | Capacity | Observed result | Interpretation |
|---|---|---|---|
| Earlier managed HTTP, `0e6e9226` | 1 worker, 2 CPU, 1 GiB | Pangea 38/38 and unchanged GIF in 16.868031 s; positive BLUR in 0.901618 s; native cancellation passed | Valid bounded pass under a different capacity and concurrency configuration |
| Capacity 01, `636af9fe` | 2 workers, 1.5 CPU, 2 GiB, swap disabled, TasksMax 128 | The harness's 20 s readiness observation expired; both worker handshakes were validated by 20.314121 s; no image requests | Retained observer configuration failure; the 18 s image requirement was not exercised |
| Capacity 02, `29237e2b` | Same two-worker envelope; readiness observation 60 s | Startup ready in 11.790936 s; Pangea 28/38 with client timeout at 18.017369 s; positive BLUR in 2.646666 s | Actual complete-delivery acceptance failure |

The sole executable correction between attempts 01 and 02 changed the driver's readiness observation from 20 to 60 seconds. Source and AST checks bind the shipped pool's existing `warm_up(timeout=60.0)` contract and the addon's call without an override. The outer observer starts at proxy Popen before the product's later timer; these are different clocks, and the correction does not extend the product timer. The image deadline remained 18 seconds, the whole-unit limit remained 90 seconds, and every resource, input and model acceptance condition remained fixed. Attempt 01 remains a failure.

The earlier managed run used a different capacity and concurrency configuration. These results are not an isolated causal speed comparison, and each result remains limited to its recorded scope.

## Actual model accounting and content protection

Fixed role claims allowed slot 0 one Pangea request and slot 1 one already-consumed positive GIF. Each slot could initialize its three ORT models once. Construction, initialization and run attempts were observed at the actual native boundary. A separate observer guarded the unchanged OpenCV YuNet constructor and detect API: attempts were consumed before native calls, detections were bound to unique frames, and inputs and return objects were preserved.

Attempt 02 used **6 ORT constructors and initializations, and 96 C.run attempts: 6 warmups and 90 image calls**. All 96 calls completed. Pangea was cancelled between completed frames after the client deadline. YuNet used **2 constructors and 30 detects**.

The positive control completed its two-frame ALLOW → BLUR sequence with full policy evidence. It returned HTTP 200 and the exact 7,591-byte static PNG, SHA-256 `39e1705511f678467e7def1446b0ce163d000c39e7956f4f4dd1a5fa9ead7ecf`, with no-store and the required representation-header invalidation. Both worker requests overlapped, and the parent observed two active slots.

Across attempts 01 and 02, actual totals are **12 ORT constructors and initializations, 102 C.run attempts (12 warmups and 90 image calls), 4 YuNet constructors and 30 detects**. ORT and YuNet are separately accounted APIs. No independent quality corpus was consumed, no frame was skipped to obtain a pass, and no model, prompt, precision or threshold changed.

The proxy log contains an operational placeholder after the Pangea deadline. That placeholder does not count as a policy block or successful GIF delivery. The measured client received no complete Pangea response. Bytes buffered immediately before abort were not separately measured, so this report makes no zero-byte or packet-capture claim.

## Read-only timing evidence

The following covers the 28 completed Pangea frames in attempt 02:

| Component | Calls | Wall seconds | Process CPU seconds |
|---|---:|---:|---:|
| Original FP32 MobileCLIP2 | 28 | 12.172586 | 16.832824 |
| NudeNet | 28 | 1.430001 | 2.101789 |
| Person detector | 28 | 1.276836 | 1.825663 |
| YuNet detect API | 28 | 0.143933 | Not separately timed |
| Remaining pipeline and observer work, including waits | — | 2.886619 | Not separately isolated |

The worker inspection interval was 17.909976 seconds before owned cancellation. Per-call wall time includes scheduling and cgroup throttling. The residual includes decoding, preprocessing, policy, hashing, diagnostic snapshots and untimed waits; this run cannot assign it to one cause. The unit recorded 7.121560 seconds of cumulative throttling and zero memory events. These observations are not extrapolated to the ten unprocessed frames.

Independent source review of attempt 01 counted 267,889,501 additional hash-read bytes per instrumented worker, separate from the ordinary shipped model-manifest checks. This inventory describes added observer work; it does not establish the cause of the startup cutoff. Nonzero host memory PSI before attempt 02 is retained alongside 14,245,892 kB MemAvailable and the absence of found owned Pureline model jobs. The evidence does not establish one host or code cause for the measured latency.

## Ownership, resources and remaining qualification

Attempt 02 retained `cpu.max=150000 100000`, CPUs 0–1 on separately reported physical cores, `memory.max=2147483648`, `memory.swap.max=0` and `pids.max=128`. Observed peak memory was **904,830,976 bytes**, swap peak was zero, pids peak was 16, and all memory-event deltas were zero. These observations concern the incomplete workload and do not qualify complete worst-case memory use.

A subsequent read-only production observation at 18:32:31 UTC (20:32:31 Israel time) recorded `memory.swap.max=max` and `memory.swap.current=65536` bytes, with the same 65,536-byte peak. The lab enforced `memory.swap.max=0`, a stricter condition. Matching the CPU quota, RAM ceiling and worker count does not reproduce the complete production environment: host architecture, scheduling, host pressure and swap policy differ. The separate liveness receipt is retained under `tools/filter-quality/evidence/production-liveness-20261202-convcab85`; it is not a performance acceptance result.

The timeout produced an owned cancel ACK and a drain time of 43.803 ms. Proxy exit was zero, pool ownership and caches were closed, and the external receipt at **18:03:59.081947 UTC (20:03:59 Israel time)** proves MainPID 0, unit and cgroup absence, and zero matching survivors. Default success fields returned by systemctl after unit collection do not mean that the test passed; the driver and launcher returned failure.

All model work and public stage 3 are stopped. The earlier 2 CPU pass does not qualify the actual 1.5 CPU production envelope. Physical iPad acceptance remains unavailable, and ARM production acceptance is separate. Root owns integration, publication and any future reviewed remediation. No production mutation, archive write or local deletion occurred in this stage. The separate exporter archive remains blocked by external Drive API 403; its source and both local copies remain pinned.

## Evidence

- Startup failure: `tools/filter-quality/evidence/capacity-http-20261202-convcab85-01`, commit `1e66113acfa0516945f0aebfbb81685cba3651f5`.
- Actual delivery failure: `tools/filter-quality/evidence/capacity-http-20261202-convcab85-02`.
- Frozen plan: `tools/filter-quality/capacity_http_candidate/plan.json`, SHA-256 `3800ba296cc13c1c2bcbfa60ecc290c04905ca0e1aa70fe98b065b87669a99c4`.
- Integrated runtime base: `e9d5cf55d26b743a44a2da9edfffd9900beade6d`; the capacity harness did not change product or Vendor source.
- Prior managed pass: `tools/filter-quality/evidence/managed-http-20261202-convcab85`, commit `0e6e92263c75a19fb4919036a34d1e14b2e8be5d`.

Raw event logs, complete scoped receipts, model and API attempt records, resource observations and external terminal proof are retained. Ephemeral proxy credentials are excluded. Each evidence directory has an exact SHA-256 inventory.
