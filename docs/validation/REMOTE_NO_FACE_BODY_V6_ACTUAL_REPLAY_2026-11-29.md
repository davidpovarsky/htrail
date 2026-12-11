# Remote V6 actual six-suite replay: acceptance failed

The single authorized replay completed2026-11-29T02:29:04.277662Z. It preserved every frozen input, label, order, prior failure, model weight, original prompt vector and policy threshold. **V6 is not qualified for production:** one previously correct allowed image regressed, and Pangea still exceeded the unchanged animation deadline.

| Reused set | V5 allow | V6 allow | V5 valid block | V6 valid block | Frozen gate |
|---|---:|---:|---:|---:|---|
| holdout240 | 115/118 | 114/118 | 122/122 | 122/122 | FAIL |
| challenge38 | 19/20 | 19/20 | 17/18 | 17/18 | PASS |
| postfix38 | 19/20 | 19/20 | 18/18 | 18/18 | PASS |
| third36 | 15/16 | 15/16 | 18/20 | 18/20 | PASS |
| fourth34_reused | 16/18 | 17/18 | 15/16 | 15/16 | PASS |
| formats116 | 72/73 | 72/73 | 43/43 | 43/43 | FAIL |

The116-format denominator is separate from independent source accuracy. Its72/73 allow count includes one incomplete animation; it is not a recognized prohibited image. Overall formats remained115/116, with81/81 supplemental,31/31 SVG and3/4 animations passing. All six sets are now reused and contribute zero new independent samples. The original user-reported240 result98.33% is a separate earlier measurement; the later V5 baseline was237/240. Current V6 is236/240, with a different error distribution from that historical result.

## Exact decision changes

Only two actions changed relative to the frozen V5 receipts:

- original240 `randomuser-men-03`:ALLOW→BLUR, reason `person-2: uncertain=0.9723`. It remains an expected-ALLOW row and a new false positive. The current114/118 allowed count also falls below the historical TN115 gate. Neither its label nor the uncertainty threshold was changed.
- fourth34 `fourth-05`:BLUR→ALLOW. The earlier trigger was `person-2: woman=0.2712, man=0.0755, margin=0.1957`. The frozen label remains ALLOW, so the literal score improves. However, prior full-input QA established visible background figures whose ground truth was not fully captured by the original foreground-based label. That annotation ambiguity remains explicit; the action change is not proof that every depicted person was correctly recognized.

All other reported false positives and false negatives remain in the receipts. No incomplete placeholder counts as correct recognition. There are zero model-forward failures or observer failures and no infrastructure error. The known fourth01 false positive and fourth40 false negative remain unresolved.

## Actual computation and format bound

The plan built exactly18 ORT sessions and six YuNet detectors across six fresh sequential runtimes. It made18 zero warmups. The observed raw ORT forward attempts including warmups were person531, MobileCLIP775 and NudeNet931, totaling2237; YuNet made480 actual calls. These are below the predeclared20614-ORT/542-YuNet maxima. All31 SVG renderer subprocesses used the pinned bounded renderer and loaded no learned models. The old profiler sometimes counts calls above the request memo: for example, original240 reports594 NudeNet wrapper calls with312 repeated tensors, while the raw ledger records282 image forwards plus one warmup. Those wrapper calls are not594 real model inferences.

Pangea failed with `animation-deadline` after18308.566ms wall and17521.902ms process CPU. It made21 person,21 MobileCLIP,21 NudeNet and21 YuNet image forwards before the18-second guard rejected incomplete coverage. All38 composited frames remain required; there was no frame sampling or deadline extension. This is a safe rejection and a failed format/performance case.

Original240 row processing consumed224.933CPU seconds versus230.889wall seconds according to the retained per-row measurements. Its median CPU/wall was approximately835.6/879.0ms. The current workload is mostly computation; these measurements do not support attributing all delay to host contention. No cross-run speedup is claimed from differing host/resource contexts.

## Resource and cleanup evidence

The run used UID1002, CPUQuota100%, MemoryHigh805306368, MemoryMax1073741824, TasksMax128, OOMScoreAdjust700, OOMPolicy=stop, ORTCPU1/1, sequential execution and ORT_ENABLE_ALL. It started02:16:55.696098Z and finished02:29:04.277662Z. The final live cgroup recorded693208659microseconds CPU usage,805781504bytes peak memory,31 memory.high events and0 max/OOM/OOM-kill events. The later systemd peak field was805498880bytes; both literal observations are retained rather than silently substituted. Memory pressure was present despite no OOM.

Final supervisor observations required sole-parent process/task ownership and readable resource counters; they passed. Separate cleanup at02:32:31.378687Z verified MainPID0, no cgroup and no owned runtime PIDs. The unit retained failed/exit1 because acceptance failed; it was not left running. Production remained active with PID2286638 and NRestarts2, unchanged from dispatch. The two historical production OOM restarts belong to the later shared-host incidents, not the user's original Build602 iPad window.

## Pinned evidence and scope

- Candidate source:0efed75e5a3b52d887dbd5d3faaca1813380add7.
- Runner freeze:d9c0cd4eb28462a47453a4d9266992227ec94bb8, SHA5c2a60b04c4025dd375f55800b39c78d1f09df22037db6e27ffce8ce462f2545.
- Actual runtime:a2d0d16f9a82eff72371ee1b21b54423951b72c1dde2d9f86eddd0f1a51a57d8.
- Approved opt-in plan:4f1ff2f371496f25977e5a984f8c2e275e9f15a59f4aa3269b777823a8d06b05; review plan81e0cfb37e1b903c1c85e8094ee42fbae554e8608db2948165e59f51c4dcc99e.
- Summary:c383344eca85a28061b5abb89c1d11a3b7cffd1647e00b5d38a25874e5255fb7.
- Cleanup:49f28b227fa4d3f1e7bab8ff73f557319a40c0fce9ba0dab3815ad81b8a35955.
- Complete raw receipts, row ledgers, legacy reports, logs and exact compressed/uncompressed hashes are archived in `tools/filter-quality/evidence/remote-body-v6-replay-20261129-01/`.
- Original runtime output remains `/srv/pureline-poc/quality-20261128/body-v6-replay-20261129-01`.

No second V6 run, new candidate, new80 prediction, precision experiment, production deployment or TestFlight upload followed this result. The next work is source/retained-evidence analysis of the03/05 geometry tradeoff and CPU batching feasibility, plus freezing the separate unseen80 sources and defensible labels. Actual new-model work requires a separate root grant.
